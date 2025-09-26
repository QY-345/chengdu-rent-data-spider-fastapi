import pymongo

from pydantic import BaseModel
from typing import List, Optional

from pypinyin import pinyin, Style  # 正确导入  # pip install pinyin
from fastapi import FastAPI, Query, Request, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse

import pandas as pd
from io import StringIO  # 导入StringIO类
from io import BytesIO  # 导入StringIO类
import csv
import datetime

# 1. 初始化FastAPI应用
app = FastAPI(
    title="租房数据API",
    description="提供租房数据的查询、统计和导出功能",
    version="1.0.0"
)
# 连接本地MongoDB
client = pymongo.MongoClient(host='localhost', port=27017)
db = client["rental_db"]  # 数据库名：租房数据

# collection = db['zufang_jinjiang']
# one_data = collection.find_one()
# print(one_data)

pinyin_to_district = {
    "chenghua": "成华区",
    "chongzhou": "崇州市",
    "dujiangyan": "都江堰市",
    "gaoxin": "高新区",
    "gaoxinxi": "高新西区",
    "jianyang": "简阳市",
    "jinjiang": "锦江区",
    "jinniu": "金牛区",
    "jintang": "金堂县",
    "longquanyi": "龙泉驿区",
    "pengzhou": "彭州市",
    "pidouqu": "郫都区",
    "qingbaijiang": "青白江区",
    "qingyang": "青羊区",
    "shuangliu": "双流区",
    "tianfuxinqu": "天府新区",
    "wenjiang": "温江区",
    "wuhou": "武侯区",
    "xindou": "新都区",
    "xinjinqu": "新津区"
}


# 全局异常处理
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    import traceback
    error_detail = traceback.format_exc()
    print(f"接口错误详情：\n{error_detail}")
    return JSONResponse(
        status_code=500,
        content={"detail": "服务器内部错误", "error": str(exc)}
    )


# 定义数据模型（Pydantic）
class RentItem(BaseModel):
    id: Optional[str]  # 对应转换后的_id字符串
    district: str
    title: str
    street: Optional[str] = None  # 允许为空，设默认值None
    area: str
    area_numb: float  # 新增：数值型面积
    layout: str  # 新增：户型
    price: str  # 保留原始价格字符串（如"3900元/月"）
    price_numb: float  # 新增：数值型价格（用于筛选）
    crawl_time: str

    class Config:
        extra = "ignore"  # 忽略模型中未定义的字段（如不需要的字段）
        from_attributes = True


class AvgRentResult(BaseModel):
    """各区县平均租金结果模型"""
    district: str
    avg_price: float  # 平均租金
    count: int  # 房源数量

    class Config:
        extra = "ignore"  # 忽略模型中未定义的字段（如不需要的字段）
        from_attributes = True


# 1. 接口1：按区县+租金筛选
@app.get("/api/rent/list", response_model=List[RentItem], tags=["租房数据"])
def get_rent_list(
        # district：参数名（前端传递时需要用这个名字）
        # Optional[str]：类型注解，表示这个参数是 “可选的字符串”（可以传也可以不传）
        # Query(...)：FastAPI 的查询参数工具，用于定义参数的默认值、描述、验证规则等，设置规则
        # Query(None)：默认值为None（即不筛选区县）
        # description：在接口文档中显示的说明文字（前端开发者能看到
        district: Optional[str] = Query(None, description="区县名称，如：锦江区"),
        min_price: Optional[float] = Query(None, description="最低租金，如：2000"),
        max_price: Optional[float] = Query(None, description="最高租金，如：5000"),
        skip: int = Query(0, ge=0, description="跳过的记录数，用于分页"),
        limit: int = Query(20, ge=1, le=100, description="返回的最大记录数")
        # 默认每次返回 20 条记录，验证规则（必须≥1 且≤100，防止传递 0 或过大的数字）相当于前端传入数据要看第几页的数据，通过skip控制，默认每页20，可以通过前端传参改变）
):
    """
    按条件筛选租房信息

    - 支持按区县筛选（如：锦江区）
    - 支持按租金范围筛选（min_price ~ max_price）
    - 支持分页查询（skip/limit）
    """
    # 1. 动态确定要查询的集合
    if district:
        # 集合命名规则：zufang_+区域名小写（例如：district=锦江区 → 集合名=zufang_jinjiang）
        pinyin_nested = pinyin(district, style=Style.NORMAL)
        pinyin_list = [item[0] for item in pinyin_nested]
        pinyin_name = "".join(pinyin_list)
        collection_name = f"zufang_{pinyin_name}"
        # 检查集合是否存在
        if collection_name not in db.list_collection_names():  # list_collection_names()查询所有集合
            raise HTTPException(
                status_code=404,
                detail=f"没有找到 {district} 的数据（集合 {collection_name} 不存在）"
            )
        collections_to_query = [db[collection_name]]  # 指定区域的集合
        # [db[collection_name]]：将集合对象放在列表中（因为后面的代码会统一处理 “单集合” 和 “多集合” 的查询逻辑，用列表统一格式）。
    else:
        # 不指定区域时，查询所有租房相关集合（筛选以zufang_开头的集合）
        collections_to_query = [
            db[col_name]
            for col_name in db.list_collection_names()
            if col_name.startswith("zufang_")
        ]

        if not collections_to_query:
            raise HTTPException(status_code=404, detail="没有找到任何租房数据集合")

    # 2. 构建查询条件（MongoDB查询语法）
    query = {}  # query格式{"price_numb": {"$gte": 2000,  # 大于等于2000"$lte": 5000   # 小于等于5000}}
    # 方式一
    if min_price is not None:
        query.setdefault("price_numb", {})["$gte"] = min_price  # 价格≥min_price，字典内置方法setdefault()
    if max_price is not None:
        query.setdefault("price_numb", {})["$lte"] = max_price  # 价格≤max_price
    # 方式二
    # 价格条件构建方式修改
    # if min_price is not None:
    #     query["price_numb"] = {"$gte": min_price}
    # if max_price is not None:
    #     query["price_numb"]["$lte"] = max_price

    # 3. 从多个集合查询数据并合并结果
    all_results = []
    # collection=db.["集合名"]
    for collection in collections_to_query:
        try:
            count = collection.count_documents(query)
            print(f"集合 {collection.name} 匹配 {count} 条数据")  # collection.name是MongoDB的内置属性查集合名的
            # 执行查询（带分页）
            cursor = collection.find(query).skip(skip).limit(limit)  # 前面形参由前端控制，或者这里形参的默认设置，一页20条
            # 处理每条数据（转换ObjectId为字符串，移除_id）
            for item in cursor:
                item["id"] = str(item["_id"])  # MongoDB的_id转换为字符串
                item.pop("_id", None)  # 移除原始_id字段
                all_results.append(item)
                # 控制总返回数量不超过limit
                if len(all_results) >= limit:
                    break
            if len(all_results) >= limit:
                break
        except Exception as e:  # 单个集合查询失败不影响整体
            print(f"查询集合 {collection.name} 时出错: {str(e)}")
            continue

    return all_results


# 2. 接口2：各区县平均租金
@app.get("/api/rent/avg", response_model=List[AvgRentResult], tags=["租房数据"])
def get_avg_rent():
    """
    统计各区县的平均租金

    - 返回每个区县的平均租金、
    """
    avg_results = []
    for collection_name in db.list_collection_names():
        if collection_name.startswith("zufang_"):
            pinyin_name = collection_name.replace("zufang_", "")

            district = pinyin_to_district.get(pinyin_name, pinyin_name)  # 找不到时用拼音

            # 3. 聚合查询计算平均租金和数量
            pipeline = [
                {
                    "$group": {
                        "_id": None,
                        # 不分组，计算整个集合的平均值，如果需要按其他字段分组（比如按户型 layout 分组），可以写成 {"_id": "$layout"}，这样会按不同户型分别计算平均值
                        "avg_price": {"$avg": "$price_numb"},
                        # 计算平均租金，$avg 是 MongoDB 的聚合运算符，用于计算平均值，$price_numb" 表示引用文档中的 price_numb 字段
                        "count": {"$sum": 1}  # 统计房源总数
                    }
                }
            ]

            # pipeline = [
            #     {"$match": {"price_numb": {"$gt": 5000}}},  # 先筛选价格>5000的文档
            #     {
            #         "$group": {
            #             "_id": None,
            #             "high_price_count": {"$sum": 1}  # 统计筛选后的数量
            #         }
            #     }
            # ]

            # 执行聚合查询
            result = list(db[collection_name].aggregate(pipeline))  # aggregate()是执行单位，pipeline是命令制定
            print(result)

            if result and result[0]["count"] > 0:
                # 4. 构造结果对象
                avg_results.append({
                    "district": district,
                    "avg_price": round(result[0]["avg_price"], 2),  # 保留两位小数
                    "count": result[0]["count"]
                })

                # 按平均租金从高到低排序（可选）
            avg_results.sort(key=lambda x: x["avg_price"], reverse=True)

    return avg_results


# 3. 接口3：导出CSV数据
@app.get("/api/rent/export", tags=["数据导出"])
def export_rent_data(
        district: Optional[str] = Query(None, description="区县筛选条件"),
        min_price: Optional[float] = Query(None, description="最低租金筛选"),
        max_price: Optional[float] = Query(None, description="最高租金筛选")
):
    """
    导出符合条件的租房数据为CSV文件

    - 筛选条件与/api/rent/list一致
    - 导出后可用Excel打开查看
    """
    # 1. 筛选数据（复用list接口的查询逻辑）

    # 1. 动态确定要查询的集合
    if district:
        # 集合命名规则：zufang_+区域名小写（例如：district=锦江区 → 集合名=zufang_jinjiang）
        pinyin_nested = pinyin(district, style=Style.NORMAL)
        pinyin_list = [item[0] for item in pinyin_nested]
        pinyin_name = "".join(pinyin_list)
        collection_name = f"zufang_{pinyin_name}"
        # 检查集合是否存在
        if collection_name not in db.list_collection_names():  # list_collection_names()查询所有集合
            raise HTTPException(
                status_code=404,
                detail=f"没有找到 {district} 的数据（集合 {collection_name} 不存在）"
            )
        collections_to_query = [db[collection_name]]  # 指定区域的集合
        # [db[collection_name]]：将集合对象放在列表中（因为后面的代码会统一处理 “单集合” 和 “多集合” 的查询逻辑，用列表统一格式）。
    else:
        # 不指定区域时，查询所有租房相关集合（筛选以zufang_开头的集合）
        collections_to_query = [
            db[col_name]
            for col_name in db.list_collection_names()
            if col_name.startswith("zufang_")
        ]

        if not collections_to_query:
            raise HTTPException(status_code=404, detail="没有找到任何租房数据集合")

    # 2. 构建查询条件（MongoDB查询语法）
    query = {}  # query格式{"price_numb": {"$gte": 2000,  # 大于等于2000"$lte": 5000   # 小于等于5000}}
    # 方式一
    if min_price is not None:
        query.setdefault("price_numb", {})["$gte"] = min_price  # 价格≥min_price，字典内置方法setdefault()
    if max_price is not None:
        query.setdefault("price_numb", {})["$lte"] = max_price  # 价格≤max_price
    # 方式二
    # 价格条件构建方式修改
    # if min_price is not None:
    #     query["price_numb"] = {"$gte": min_price}
    # if max_price is not None:
    #     query["price_numb"]["$lte"] = max_price

    # 3. 从多个集合查询数据并合并结果
    all_results = []
    # collection=db.["集合名"]
    for collection in collections_to_query:
        try:
            count = collection.count_documents(query)
            print(f"集合 {collection.name} 匹配 {count} 条数据")  # collection.name是MongoDB的内置属性查集合名的
            # 执行查询（带分页）
            cursor = collection.find(query)  # 前面形参由前端控制，或者这里形参的默认设置，一页20条
            # 处理每条数据（转换ObjectId为字符串，移除_id）
            for item in cursor:
                item["id"] = str(item["_id"])  # MongoDB的_id转换为字符串
                item.pop("_id", None)  # 移除原始_id字段
                all_results.append(item)
                # 控制总返回数量不超过limit
        except Exception as e:  # 单个集合查询失败不影响整体
            print(f"查询集合 {collection.name} 时出错: {str(e)}")
            continue
    # print(all_results)

    # 方式一
    # 保存为CSV（无索引）
    # 生成 Excel 并返回（如果需要 CSV 则用 to_csv）
    # output = BytesIO()  # 二进制内存流（Excel 是二进制文件）
    # df = pd.DataFrame(all_results)
    # df.to_excel(output, index=False, engine="openpyxl")  # 需要安装 openpyxl 库
    # output.seek(0)  # 指针移到开头
    #
    # return StreamingResponse(
    #     output,
    #     media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    #     headers={"Content-Disposition": "attachment; filename=result.xlsx"}
    # )

    # 4. 生成CSV文件（相当于开辟新的内存空间来数据创建新表）
    output = StringIO()  # 内存中的文件对象,创建一个 “内存中的空文件”
    # 从数据中获取表头（字段名）
    fieldnames = list(all_results[0].keys())  # 转换成列表保证其他库兼容性
    writer = csv.DictWriter(output,
                            fieldnames=fieldnames)  # csv.DictWriter 是 Python 内置的 CSV 字典写入工具，通过 fieldnames 指定表头顺序,来命名表头格式

    # 写入 CSV 内容（表头 + 数据）
    writer.writeheader()  # 写入表头
    writer.writerows(all_results)  # 写入所有数据,遍历 all_results 列表，将每个字典数据转换为一行 CSV 记录，自动匹配表头对应的字段值。

    # 5. 返回CSV流
    output.seek(0)  # 移动到文件开头，为前面写入数据时，“光标” 停在了文件末尾，这一步是把光标移回开头，否则用户会下载到空文件
    return StreamingResponse(
        output,
        media_type="text/csv",  # 告诉浏览器 “这是一个 CSV 文件”
        headers={
            "Content-Disposition": f"attachment; filename=rent_export_{datetime.datetime.now().strftime('%Y%m%d')}.csv"
        }  # attachment将内容作为附件处理”，浏览器会触发下载行为，而不是直接在页面中打开文件。如果写成 inline，则表示 “在页面内打开”
    )  # StreamingResponse是 astAPI 的流式响应工具，负责把内存中的 CSV 文件以 “流” 的形式发送给用户（适合大文件，避免占用太多内存）


# 方式一
# 终口启动 uvicorn fast_api:app --reload
# 方式二
if __name__ == "__main__":
    import uvicorn

    # 注意：替换"你的文件名"为实际的Python文件名（不含.py后缀）
    uvicorn.run("fast_api:app", host="127.0.0.1", port=8888, reload=True)
