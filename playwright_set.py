from playwright.sync_api import sync_playwright
import time
import json
import os
import random
from playwright._impl._errors import TimeoutError as PlaywrightTimeoutError
import pandas as pd
import re
import pymongo
from pypinyin import pinyin, Style  # 正确导入  # pip install pinyin
from pymongo.errors import DuplicateKeyError


# 第一次扫码登录
def first_browser_login(page):
    # 点击位置
    # page.mouse.click(x=100, y=200)
    # print("已点击空白处坐标：(100, 200)")
    # page.wait_for_timeout(2000)#等待

    # 定位元素
    # search_input = page.locator(".search__input.fl")
    # search_input.type("高新区", delay=300)  # delay=500每个字符延迟输入
    time.sleep(1)

    # 点击
    area_btn = page.locator('//div[@class="fr"]//div[@class="typeShowUser "]//span//span[@class="reg"]')
    area_btn.click()
    page.wait_for_timeout(1000)

    # 扫码登录
    area_btn = page.locator('//*[@id="loginModel"]/div[2]/div[2]/div[4]/div[1]/ul/li[1]')
    area_btn.click()

    page.wait_for_timeout(1000)
    print("请在30秒内扫码")
    page.wait_for_timeout(30000)
    try:
        text_element = page.locator('//div[@class="fr"]//div//span[@class="welcome"]//a//span[@class="reg"]')
        text_element.wait_for(state="visible")  # 等待元素可见
        text_login = text_element.inner_text()  # 获取可见文本
        if text_login == "登录":
            print("请重新扫码")
            page.reload()
            return False
    except PlaywrightTimeoutError:
        print("登录成功")
        return True


# cookie的存写
def save_cookies(context):
    with open("cookies.json", "w") as f:
        f.write(json.dumps(context.cookies()))


def load_cookies(context):
    try:
        with open("cookies.json", "r") as f:
            context.add_cookies(json.loads(f.read()))  # 加载并添加 Cookie
        print("添加成功")
        return True
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"加载Cookie失败: {str(e)}")
        return False


# 后续登录
def second_browser_login(page, context, browser, playwright):
    if not os.path.exists("cookies.json"):
        page.goto('https://cd.ke.com/', wait_until="domcontentloaded")  # 只保证dom加载完全不管图片这些
        # # 全部加载：
        # page.goto("https://cd.ke.com/")
        # page.wait_for_load_state("load")  # 确保页面加载完成
        # page.wait_for_timeout(2000)
        while True:
            if first_browser_login(page):
                break
        save_cookies(context)
        print("登录成功，Cookie已保存")
        browser.close()
        return True

    else:
        time.sleep(1)
        load_cookies(context)
        page.goto('https://cd.ke.com/', wait_until="domcontentloaded")
        page.wait_for_load_state("networkidle")
        try:
            ele_exit = page.locator('//div[@class="fr"]//div//span[@class="welcome"]//a[text()="退出"]')
            ele_exit.wait_for(state="visible")  # 等待元素可见
            text_ele_exit = ele_exit.inner_text()  # 获取可见文本
            if text_ele_exit == "退出":
                print("Cookie有效，已免密登录")
                return False
        except PlaywrightTimeoutError:  # 超时异常
            try:
                ele_login = page.locator('//div[@class="fr"]//div//span[@class="welcome"]//a//span[@class="reg"]')
                ele_login.wait_for(state="visible")  # 等待元素可见
                text_ele_login = ele_login.inner_text()  # 获取可见文本
                if text_ele_login == "登录":
                    print("Cookie已过期，需要重新登录...")
                    browser.close()
                    # 创建新浏览器实例
                    headless = False
                    pg, cont, bwr = login_set(headless, playwright)
                    pg.goto('https://cd.ke.com/', wait_until="domcontentloaded")
                    while True:
                        if first_browser_login(pg):
                            break
                    save_cookies(cont)
                    print("已更新Cookie")
                    bwr.close()
                    return True
            except PlaywrightTimeoutError:
                # 第三步：两种元素都未出现 → 页面异常
                print("页面状态异常，未找到登录/退出按钮")
                print("重新启动程序！")
                browser.close()
                return True
        time.sleep(1)
    # 关键修正：返回更新后的对象


# 登录设置
def login_set(headless, playwright):
    # 启动浏览器
    browser = playwright.chromium.launch(headless=headless, slow_mo=500,
                                         args=["--window-size=1280,720"])  # 设置浏览器进程的物理窗口大小,「虚拟画布」大小
    # 建立cookie对象，绑定在上下文上,创建上下文时设置视口
    context = browser.new_context(
        viewport={"width": 1280, "height": 720},  # 设置页面可视区域的大小
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36"
    )
    # 建立对象
    page = context.new_page()
    return page, context, browser


# 模拟垂直滚动
def simulate_scroll(page):
    try:
        # 初始位置（顶部）
        last_scroll_position = 0  # 记录当前滚动到的垂直位置（初始在顶部，即0px）
        page_height = page.evaluate("document.body.scrollHeight")  # 获取页面总高度（含滚动区域）
        print(f"页面总高度: {page_height}px，开始滚动...")

        # 模拟人类滚动（分段滚动+随机停顿）
        while True:
            # 每次滚动的距离（模拟人类随意滚动，500-800px不等）
            scroll_distance = random.randint(2300, 3900)
            last_scroll_position += scroll_distance

            # 滚动到当前位置
            page.evaluate(f"window.scrollTo(0, {last_scroll_position})")
            print(f"滚动到: {last_scroll_position}px")

            # 随机停顿（模拟阅读内容，1-3秒）
            pause_time = random.uniform(1, 1.5)
            time.sleep(pause_time)

            # 检查是否到达底部（允许100px误差）
            current_height = page.evaluate("document.body.scrollHeight")  # 再次获取页面总高度（可能已加载新内容）
            if last_scroll_position >= current_height - 100:
                print("已滚动到底部")
                break

            # 动态页面可能加载新内容，更新总高度
            page_height = current_height

        # 4. 到达底部后停留2-3秒
        time.sleep(random.uniform(2, 3))
        print("操作完成")

    except Exception as e:
        print(f"操作出错: {str(e)}")


# 数据处理
def clean_rent_data(page):
    list_info = page.locator('//div[@class="content__list--item"]')
    info_total = list_info.count()  # 获取元素总数(这个获取的只能是元素对象，而不是内容对象)
    print(f"共找到 {info_total} 个列表项")

    data_list = []
    # 用整数索引遍历（i是0,1,2...total-1）要通过索引查询
    for i in range(info_total):
        # 通过整数索引i获取第i个元素
        rent_info = list_info.nth(i)
        # 初始化变量（关键：确保所有变量在任何分支都有定义）
        title = "未知标题"
        district = "未知区域"
        street = ""
        community = "未知小区"
        link = ""

        try:
            # 在当前元素内用相对路径查找子元素
            title = rent_info.locator('xpath=.//div//p[@class="content__list--item--title"]').inner_text(
                timeout=5000).strip()

            # 新增：提取房源链接（唯一标识）
            title_link = rent_info.locator('xpath=.//a[@class="twoline"]')
            link = title_link.get_attribute("href")  # 获取a标签的href属性（链接）

            # 2. 提取区域信息（锦江、东大路）和小区名称（中粮鸿云）
            # 区域和小区都在des下的a标签中，按顺序取前3个
            des_links = rent_info.locator('xpath=.//p[@class="content__list--item--des"]/a')
            des_count = des_links.count()
            if des_count >= 1:
                district = des_links.nth(0).inner_text().strip()  # 锦江
            if des_count >= 2:
                street = des_links.nth(1).inner_text().strip()  # 东大路
            if des_count >= 3:
                community = des_links.nth(2).inner_text().strip()  # 中粮鸿云
        except PlaywrightTimeoutError:  # 超时异常
            target = rent_info.locator('xpath=.//p[@class="content__list--item--title twoline"]/a').inner_text(
                timeout=1000).strip()
            title = re.search(r"(\S+)", target).group(1)
            district = re.findall(r"(\S+)", target)[1]
            street = ""
            community = re.search(r"·(\S+)", target).group(1)
            # 新增：提取房源链接（唯一标识）
            title_link = rent_info.locator('xpath=.//a[@class="link"]')
            link = title_link.get_attribute("href")  # 获取a标签的href属性（链接）



        finally:
            # 3. 提取面积（75.15㎡）、户型（3室2厅1卫）
            des_text = rent_info.locator('xpath=.//p[@class="content__list--item--des"]').inner_text().strip()
            # 从des文本中提取面积（正则匹配xx.xx㎡或xx㎡）
            area_match = re.search(r'(\d+\.?\d*㎡)', des_text)
            area = area_match.group(1) if area_match else "未知"

            # 提取户型（匹配“x室x厅x卫”）
            layout_match = re.search(r'(\d+室\d+厅\d+卫)', des_text)
            layout = layout_match.group(1) if layout_match else "未知"

            # 4. 提取标签（权属核验、自营等）
            tags = rent_info.locator('xpath=.//p[@class="content__list--item--bottom oneline"]/i')
            tag_list = [tags.nth(j).inner_text().strip() for j in range(tags.count())]

            # 5. 提取价格（3900元/月）
            price = rent_info.locator('xpath=.//span[@class="content__list--item-price"]').inner_text().strip()

            # 打印提取结果
            print(f"第{i + 1}条：")
            print(f"标题：{title}")
            if street:  # 如果street非空（主逻辑可能有值）
                print(f"区域：{district}-{street} | 小区：{community}")
            else:  # 如果street为空（备选逻辑或主逻辑无street）
                print(f"区域：{district} | 小区：{community}")
            print(f"面积：{area} | 户型：{layout}")
            print(f"标签：{','.join(tag_list)}")
            print(f"价格：{price}\n")

            # 收集单条数据到字典
            item_data = {
                "title": title,
                "district": district,
                "street": street,
                "community": community,
                "area": area,
                "layout": layout,
                "tags": tag_list,
                "price": price,
                "link": link,  # 关键：添加唯一标识字段
                "crawl_time": time.strftime("%Y-%m-%d %H:%M:%S")  # 新增：采集时间，便于追踪更新
            }
            data_list.append(item_data)
    return data_list
    # # 转换为DataFrame
    # if data_list:
    #     df = pd.DataFrame(data_list)  # 格式[{},{},{}]
    #     print(f"成功创建DataFrame，共{len(df)}条数据")
    #     return df
    # else:
    #     print("没有可处理的数据")
    #     return pd.DataFrame()


if __name__ == '__main__':
    try:
        with sync_playwright() as playwright:
            a = True
            while a:
                if not os.path.exists("cookies.json"):
                    headless = False
                else:
                    headless = True
                page, context, browser = login_set(headless, playwright)
                a = second_browser_login(page, context, browser, playwright)

            zf_but = page.locator('//div[@class="header"]//ul//li[3]/a').first
            zf_but.click()

            data_list = []
            a = True

            for i in range(100):
                if a:
                    page.mouse.click(x=100, y=200)  # 点击一下
                    a = False
                simulate_scroll(page)
                page_data = clean_rent_data(page)
                data_list.extend(page_data)
                print(f"第{i + 1}页提取 {len(page_data)} 条\n")
                try:
                    page_numb = page.locator(
                        '//*[@id="content"]/div[@class="content__article"]/div[@class="content__pg"]//a[@class="next"]')
                    page_numb.click()
                except PlaywrightTimeoutError:
                    print("已完成读取，停止翻页")
                    break
            time.sleep(random.uniform(1, 2))
            # 转换为DataFrame
            if data_list:
                df = pd.DataFrame(data_list)  # 格式[{},{},{}]
                print(f"成功创建DataFrame，共{len(df)}条数据")
                if not df.empty:  # 判断当前 DataFrame 是否为空

                    # 数据清洗：删除面积<20㎡的异常数据
                    try:
                        # 转换面积为数值（去除“㎡”）批量处理数据
                        df["area_numb"] = df["area"].str.replace("㎡", "").astype(float)
                        # 过滤面积>=20㎡的数据
                        df = df[df["area_numb"] >= 20]  # df["area_numb"] >= 20先判断在存储在新的df数据框中
                        df = df[df["layout"] != "未知"]
                        df = df[df["street"] != ""]
                        df["price_numb"] = df["price"].str.replace(" ", "").str.replace("元/月", "").astype(int)
                        print(f"清洗后剩余{len(df)}条数据")
                        # df = df.drop(columns=["area_numb"], axis=1)
                        # 只替换 street 列的空值为“无”
                        # df["street"] = df["street"].replace("", "无")

                        # 查看数据概览（可选）
                        print("\n数据概览：")
                        print(df[["title", "district", "area", "price"]].head())
                    except Exception as e:
                        print(f"数据清洗过程中出现异常: {str(e)}")
                # 保存为CSV（可选）
                df.to_csv("rent_data_cleaned.csv", index=False, encoding="utf-8-sig")
                print("数据已保存至rent_data_cleaned.csv")
            else:
                print("没有可处理的数据")

            # 连接MongoDB并按区县分集合存储（需提前安装pymongo）
            client = pymongo.MongoClient(host='localhost', port=27017)
            db = client["rental_db"]  # 创建数据库


            def get_collection_name(district):
                # 1. 获取嵌套拼音列表（如 [['jin'], ['jiang']]）
                pinyin_nested = pinyin(district, style=Style.NORMAL)
                # 2. 提取每个子列表的第一个元素（拼音字符串），得到 ['jin', 'jiang']
                pinyin_list = [item[0] for item in pinyin_nested]
                # 3. 拼接为完整拼音字符串（如 "jinjiang"）
                pinyin_name = "".join(pinyin_list)
                # 4. 生成集合名
                return f"zufang_{pinyin_name}"


            # index：当前行的索引（行号，通常是 0,1,2... 或自定义索引）；
            # row：当前行的数据，是一个 pandas.Series 对象，可以通过 row["列名"] 访问具体字段的值。

            for index, row in df.iterrows():  # 逐行遍历 DataFrame 的方法,每次迭代会产生一个元组 (index, row)
                # 从当前行获取区县名
                district = row["district"]  # row是Series，通过列名访问值
                # 生成集合名
                collection_name = get_collection_name(district)
                # 获取集合
                collection = db[collection_name]

                # # 将当前行数据转为字典并插入集合，row 是一个 pandas.Series是带标签的一维数组，也是键值对
                # collection.insert_one(row.to_dict())

                # 关键：为每个集合的"link"字段创建唯一索引（仅首次执行时创建，后续不重复创建）(先创建，后续添加）
                collection.create_index("link", unique=True, background=True)
                # 关键：使用update_one而非insert_one，实现“存在则更新，不存在则插入”
                try:
                    collection.update_one(
                        {"link": row["link"]},  # 条件：通过link匹配已有记录，查询"link"是否与row["link"一致
                        {"$set": row.to_dict()},  # 操作：更新匹配到的记录字段
                        upsert=True  # 若不存在则插入新记录
                    )
                except pymongo.errors.DuplicateKeyError:
                    # 极端情况：唯一索引冲突（理论上不会触发，此处仅为保险）
                    print(f"重复数据（已跳过）：{row['title']}，链接：{row['link']}")

            print(f"数据已按区县存入MongoDB，共{len(df)}条")
            client.close()
            time.sleep(1)
            browser.close()

    except PlaywrightTimeoutError as e:
        print(e)
