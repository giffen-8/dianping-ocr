import requests
import base64
import pandas as pd
import re
import os
from dotenv import load_dotenv
# >>>>>>>> 【需要你填写的信息 START】<<<<<<<<
# 请替换为你在百度智能云创建应用后获得的API Key和Secret Key
load_dotenv()  # 加载 .env 文件
API_KEY = os.getenv("BAIDU_API_KEY")
SECRET_KEY = os.getenv("BAIDU_SECRET_KEY")

# 常用便民元素关键词列表（用于拆分无空格的连续文本）
CONVENIENCE_KEYWORDS = [
    "免费停车", "付费停车", "有包厢", "有大桌", "小清新风格", "花园餐厅",
    "景观位", "可带宠物", "无烟区", "吸烟区", "宝宝椅", "充电宝", "Wi-Fi",
    "有景观位", "有宝宝椅", "包厢", "大桌", "停车"
]

# 支持的图片扩展名
IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.bmp')


def get_access_token(api_key, secret_key):
    """获取百度OCR访问令牌"""
    auth_url = f"https://aip.baidubce.com/oauth/2.0/token?grant_type=client_credentials&client_id={api_key}&client_secret={secret_key}"
    try:
        response = requests.get(auth_url)
        response.raise_for_status()
        result = response.json()
        return result.get('access_token')
    except Exception as e:
        print(f"获取Access Token异常: {e}")
        return None


def baidu_ocr(image_path, access_token):
    """调用百度OCR高精度版"""
    ocr_url = f"https://aip.baidubce.com/rest/2.0/ocr/v1/accurate_basic?access_token={access_token}"
    try:
        with open(image_path, 'rb') as f:
            image_data = base64.b64encode(f.read()).decode('utf-8')
    except Exception as e:
        print(f"读取图片失败 {image_path}: {e}")
        return None

    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    payload = {'image': image_data, 'language_type': 'CHN_ENG'}

    try:
        response = requests.post(ocr_url, data=payload, headers=headers)
        response.raise_for_status()
        result = response.json()
        if 'error_code' in result:
            print(f"OCR错误 {image_path}: {result.get('error_msg')}")
            return None
        return result
    except Exception as e:
        print(f"OCR调用异常 {image_path}: {e}")
        return None


def split_convenience(text):
    """
    将便民元素字符串拆分为独立元素列表
    1. 如果文本中有空格，直接按空格拆分
    2. 否则，使用关键词列表进行匹配（按出现顺序）
    """
    if not text:
        return []
    # 尝试按空格拆分
    parts = text.split()
    if len(parts) > 1:
        return parts
    # 无空格，使用关键词匹配
    sorted_kw = sorted(CONVENIENCE_KEYWORDS, key=len, reverse=True)
    pattern = '|'.join(re.escape(kw) for kw in sorted_kw)
    matches = re.finditer(pattern, text)
    result = [match.group() for match in matches]
    if not result:
        result = [text]
    return result


def parse_restaurant_text(ocr_result):
    """
    解析餐厅信息，提取：
    店名、总评分、评论数、人均价、营业时间、便民元素（数量及1-4）、地址1、地址2、是否团购、推荐菜数量
    """
    data = {
        "店名": "",
        "总评分": 0.0,
        "评论数": 0,
        "人均价": 0,
        "营业时间": "",
        "便民元素": 0,
        "便民元素_1": "",
        "便民元素_2": "",
        "便民元素_3": "",
        "便民元素_4": "",
        "地址1": "",
        "地址2": "",
        "是否团购": 0,
        "推荐菜数量": 0
    }

    if not ocr_result or 'words_result' not in ocr_result:
        return data

    lines = [item['words'].strip() for item in ocr_result['words_result'] if item['words'].strip()]
    print("OCR识别结果 (按行):")
    for i, line in enumerate(lines):
        print(f"行 {i}: {line}")

    # 1. 店名（通常第一行）
    if lines:
        data["店名"] = lines[0]

    # 2. 提取评分、评论数、人均价（可能在同一行）
    pattern = r'(\d\.\d)(\d+)条￥(\d+)/人'
    for line in lines:
        match = re.search(pattern, line)
        if match:
            data["总评分"] = float(match.group(1))
            data["评论数"] = int(match.group(2))
            data["人均价"] = int(match.group(3))
            print(f"找到总评分: {data['总评分']}, 评论数: {data['评论数']}, 人均价: {data['人均价']}")
            break
    else:
        # 备用方案
        for line in lines:
            if data["总评分"] == 0:
                score_match = re.search(r'^(\d\.\d)$', line)
                if score_match:
                    data["总评分"] = float(score_match.group(1))
            if data["评论数"] == 0:
                review_match = re.search(r'^(\d+)条$', line)
                if review_match:
                    data["评论数"] = int(review_match.group(1))
            if data["人均价"] == 0:
                price_match = re.search(r'￥(\d+)/人', line)
                if price_match:
                    data["人均价"] = int(price_match.group(1))

    # 3. 营业时间
    business_idx = -1
    for i, line in enumerate(lines):
        if '营业' in line:
            time_match = re.search(r'(\d{1,2}:\d{2}(?:\s*开始)?)', line)
            if time_match:
                data["营业时间"] = time_match.group(1)
            else:
                clean_line = re.sub(r'^(营业中|休息中)\s*', '', line)
                data["营业时间"] = clean_line
            print(f"找到营业时间: {data['营业时间']}")
            business_idx = i
            break

    # 4. 便民元素、地址1、地址2（基于位置关系）
    if business_idx != -1:
        addr1_found = False
        addr2_found = False
        convenience_raw = ""
        for j in range(business_idx + 1, len(lines)):
            line = lines[j]

            # 跳过纯符号行
            if re.match(r'^[>◎\s]+$', line):
                continue

            # 如果还没找到地址1，且行包含路/号/街特征且不含地铁/距，则作为地址1
            if not addr1_found and any(kw in line for kw in ['路', '号', '街']) and not any(kw in line for kw in ['地铁', '距']):
                data["地址1"] = line
                addr1_found = True
                print(f"找到地址1: {data['地址1']}")
                continue

            # 如果找到了地址1，还没找到地址2，且行包含地铁/距/步行，则作为地址2
            if addr1_found and not addr2_found and any(kw in line for kw in ['地铁', '距', '步行']):
                data["地址2"] = line
                addr2_found = True
                print(f"找到地址2: {data['地址2']}")
                break

            # 如果还没找到地址1，收集为便民元素
            if not addr1_found:
                if convenience_raw:
                    convenience_raw += " " + line
                else:
                    convenience_raw = line

        if convenience_raw:
            elements = split_convenience(convenience_raw)
            data["便民元素"] = len(elements)
            for idx, elem in enumerate(elements[:4]):
                data[f"便民元素_{idx+1}"] = elem
            print(f"便民元素: {elements}")

    # 如果基于位置的提取失败，回退到关键词扫描
    if not data["地址1"] or not data["地址2"]:
        for line in lines:
            if not data["地址1"] and any(kw in line for kw in ['路', '号', '街']) and not any(kw in line for kw in ['地铁', '距']):
                data["地址1"] = line
            if not data["地址2"] and any(kw in line for kw in ['地铁', '距', '步行']):
                data["地址2"] = line

    # 5. 是否团购
    for line in lines:
        if '团购套餐' in line or '团购' in line:
            data["是否团购"] = 1
            print("找到团购套餐")
            break

    # 6. 推荐菜数量
    for line in lines:
        if '网友推荐' in line:
            match = re.search(r'\((\d+)\)', line)
            if match:
                data["推荐菜数量"] = int(match.group(1))
                print(f"找到推荐菜数量: {data['推荐菜数量']}")
                break

    return data


def process_folder(folder_path, csv_path):
    """处理文件夹内所有图片，结果追加到CSV"""
    # 获取所有图片文件（按文件名排序）
    all_files = os.listdir(folder_path)
    image_files = [f for f in all_files if f.lower().endswith(IMAGE_EXTENSIONS)]
    image_files.sort()  # 按文件名排序，保证顺序

    if not image_files:
        print("文件夹中没有找到图片文件。")
        return 0, 0

    print(f"找到 {len(image_files)} 个图片文件，开始处理...")

    # 获取访问令牌（只需一次）
    print("正在获取百度OCR访问令牌...")
    access_token = get_access_token(API_KEY, SECRET_KEY)
    if not access_token:
        print("获取访问令牌失败，无法继续。")
        return 0, 0
    print("访问令牌获取成功！")

    # 定义CSV列顺序（与data字典一致）
    columns = [
        "店名", "总评分", "评论数", "人均价", "营业时间",
        "便民元素", "便民元素_1", "便民元素_2", "便民元素_3", "便民元素_4",
        "地址1", "地址2", "是否团购", "推荐菜数量"
    ]

    # 检查CSV是否存在，若不存在则先写入表头
    file_exists = os.path.isfile(csv_path)
    success_count = 0
    fail_count = 0

    for img_file in image_files:
        img_path = os.path.join(folder_path, img_file)
        print(f"\n处理图片: {img_file}")
        ocr_result = baidu_ocr(img_path, access_token)
        if not ocr_result:
            print(f"图片 {img_file} OCR识别失败，跳过。")
            fail_count += 1
            continue

        restaurant_data = parse_restaurant_text(ocr_result)
        # 转换为DataFrame（单行）
        df = pd.DataFrame([restaurant_data])[columns]  # 保证列顺序

        # 追加到CSV
        df.to_csv(csv_path, mode='a', header=not file_exists, index=False, encoding='utf-8-sig')
        if not file_exists:
            # 第一次写入后，文件已存在，后续不再写表头
            file_exists = True
        success_count += 1
        print(f"图片 {img_file} 处理成功，结果已追加。")

    return success_count, fail_count


def main():
    print("=== 大众点评餐厅截图批量信息提取 ===")
    folder = input("请输入图片文件夹路径: ").strip()
    if not os.path.isdir(folder):
        print("文件夹不存在，请检查路径。")
        return

    csv_name = input("请输入CSV文件名（如 result.csv）: ").strip()
    if not csv_name.endswith('.csv'):
        csv_name += '.csv'
    csv_path = os.path.join(folder, csv_name)  # 保存到同一文件夹下（也可自定义路径）
    # 也可以让用户指定完整路径，这里简单放在文件夹内

    print(f"\nCSV文件将保存为: {csv_path}")
    success, fail = process_folder(folder, csv_path)
    print(f"\n处理完成！成功: {success} 张，失败: {fail} 张。")
    if success > 0:
        print(f"结果已保存至 {csv_path}")


if __name__ == "__main__":
    main()