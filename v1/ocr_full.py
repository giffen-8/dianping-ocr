import requests
import base64
import pandas as pd
import re
import os
from dotenv import load_dotenv

# >>>>>>>> 【需要你填写的信息 START】<<<<<<<<
load_dotenv()  # 加载 .env 文件
API_KEY = os.getenv("BAIDU_API_KEY")
SECRET_KEY = os.getenv("BAIDU_SECRET_KEY")
# >>>>>>>> 【需要你填写的信息 END】<<<<<<<<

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

def parse_restaurant_text(ocr_result):
    """解析餐厅信息，提取详细字段"""
    data = {
        "店名": "",
        "地址": "",
        "总评分": 0.0,
        "人均消费": 0,
        "口味评分": 0.0,
        "环境评分": 0.0,
        "服务评分": 0.0,
        "评价总数": 0,
        "营业特征": "",
        "团购套餐": 0,
        "网友推荐数量": 0,
        "评价标签_1": "",
        "评价标签_2": "",
        "评价标签_3": "",
        "评价标签_4": "",
        "评价标签_5": "",
        "评价标签_6": "",
        "评价标签_7": "",
        "评价标签_8": "",
        "评价标签_9": "",
        "评价标签_10": "",
        "推荐菜1": "",
        "推荐数1": 0,
        "推荐菜2": "",
        "推荐数2": 0,
        "推荐菜3": "",
        "推荐数3": 0,
        "推荐菜4": "",
        "推荐数4": 0,
        "推荐菜5": "",
        "推荐数5": 0
    }

    if not ocr_result or 'words_result' not in ocr_result:
        return data

    # 将所有识别结果合并为一个字符串用于分析
    all_text = "\n".join([item['words'] for item in ocr_result['words_result']])
    lines = all_text.split('\n')
    lines = [line.strip() for line in lines if line.strip()]

    print("OCR识别结果 (按行):")
    for i, line in enumerate(lines):
        print(f"行 {i}: {line}")

    # 提取店名 - 通常在第一行
    if lines:
        data["店名"] = lines[0]

    # 提取总评分 - 从第0到5行中寻找一位小数的浮点数
    for i in range(min(6, len(lines))):
        line = lines[i]
        score_match = re.search(r'\b(\d+\.\d)\b', line)
        if score_match:
            data["总评分"] = float(score_match.group(1))
            print(f"找到总评分: {score_match.group(1)}")
            break

    # 提取人均消费 - 从第0到5行中寻找'条'，条之后的'￥'和'/'之间的数字
    for i in range(min(6, len(lines))):
        line = lines[i]
        if '条' in line and '￥' in line and '/人' in line:
            after_tiao = line.split('条', 1)[1]
            price_match = re.search(r'￥(\d+)/', after_tiao)
            if price_match:
                data["人均消费"] = int(price_match.group(1))
                print(f"找到人均消费: {price_match.group(1)}")
                break

    # 提取分项评分
    for line in lines:
        if '口味' in line or '环境' in line or '服务' in line:
            scores = re.findall(r'(\d+\.\d+)', line)
            if len(scores) >= 3:
                data["口味评分"] = float(scores[0])
                data["环境评分"] = float(scores[1])
                data["服务评分"] = float(scores[2])
                print(f"找到分项评分: 口味={scores[0]}, 环境={scores[1]}, 服务={scores[2]}")

    # 提取评价总数
    for i, line in enumerate(lines):
        if '评价(' in line:
            review_match = re.search(r'评价\((\d+)\)', line)
            if review_match:
                data["评价总数"] = int(review_match.group(1))
                print(f"从评价行找到评价总数: {review_match.group(1)}")

    # 提取地址
    for line in lines:
        if any(keyword in line for keyword in ['号', '路', '街', '酒店', '楼']):
            if len(line) > 5 and data["店名"] not in line:
                data["地址"] = line
                break

    # 提取营业特征
    address_line_index = -1
    for i, line in enumerate(lines):
        if data["地址"] and line == data["地址"]:
            address_line_index = i
            break

    if address_line_index != -1:
        for i in range(3, min(11, len(lines))):
            if '营业' in lines[i]:
                features = []
                for j in range(i + 1, address_line_index):
                    if j < len(lines) and lines[j] and len(lines[j]) > 1:
                        if not re.match(r'^[>◎]$', lines[j]):
                            features.append(lines[j])
                data["营业特征"] = ' '.join(features)
                print(f"找到营业特征: {data['营业特征']}")
                break

    # 检查团购信息
    for line in lines:
        if any(keyword in line for keyword in ['团购', '预售', '优惠', '点评预售']):
            data["团购套餐"] = 1
            break

    # 提取推荐菜数量
    for line in lines:
        if '网友推荐' in line:
            match = re.search(r'\((\d+)\)', line)
            if match:
                data["网友推荐数量"] = int(match.group(1))
                print(f"找到推荐菜数量: {match.group(1)}")
                break

    # 提取评价标签
    review_tags = {}
    for i, line in enumerate(lines):
        if '评价(' in line:
            for j in range(i + 1, min(i + 20, len(lines))):
                tag_line = lines[j]
                match = re.search(r'^(.+?)(\d+)$', tag_line)
                if match:
                    tag_name = match.group(1)
                    tag_count = int(match.group(2))
                    review_tags[tag_name] = tag_count
                    print(f"找到评价标签: {tag_name} {tag_count}")
                elif any(keyword in tag_line for keyword in ['推荐菜', '菜单']):
                    break
            break

    sorted_tags = sorted(review_tags.items(), key=lambda x: x[1], reverse=True)
    for i, (tag, count) in enumerate(sorted_tags[:10]):
        data[f"评价标签_{i + 1}"] = f"{tag} {count}"

    # 提取推荐菜和推荐数
    recommend_counts = []
    recommend_dishes = []

    for i, line in enumerate(lines):
        count_match = re.match(r'^(\d+)人推荐$', line)
        if count_match:
            count = int(count_match.group(1))
            recommend_counts.append(count)
            print(f"找到推荐数: {count} (行 {i})")

    recommend_counts_end_index = -1
    for i, line in enumerate(lines):
        count_match = re.match(r'^(\d+)人推荐$', line)
        if count_match:
            recommend_counts_end_index = i

    if recommend_counts_end_index != -1 and len(recommend_counts) > 0:
        start_index = recommend_counts_end_index + 1
        end_index = start_index + len(recommend_counts)
        if end_index <= len(lines):
            for i in range(start_index, end_index):
                dish_line = lines[i]
                if (len(dish_line) > 1 and
                        not re.match(r'^\d+', dish_line) and
                        not any(keyword in dish_line for keyword in
                                ['人推荐', '推荐菜', '查看更多', '网友推荐', '去大众点评App查看'])):
                    recommend_dishes.append(dish_line)
                    print(f"找到推荐菜: {dish_line} (行 {i})")

    if len(recommend_dishes) < len(recommend_counts):
        recommend_section_start = -1
        for i, line in enumerate(lines):
            if '推荐菜' in line:
                recommend_section_start = i
                break

        if recommend_section_start != -1:
            for i in range(recommend_section_start + 1, min(recommend_section_start + 50, len(lines))):
                line = lines[i]
                if '去大众点评App查看' in line:
                    break
                if (len(line) > 1 and
                        not re.match(r'^\d+', line) and
                        not any(keyword in line for keyword in ['人推荐', '推荐菜', '查看更多', '网友推荐'])):
                    if line not in recommend_dishes:
                        recommend_dishes.append(line)
                        print(f"找到推荐菜(备选): {line} (行 {i})")
                if len(recommend_dishes) >= len(recommend_counts):
                    break

    for i, (dish, count) in enumerate(zip(recommend_dishes[:5], recommend_counts[:5])):
        data[f"推荐菜{i + 1}"] = dish
        data[f"推荐数{i + 1}"] = count
        print(f"配对推荐菜: {dish} ({count}人推荐)")

    return data

def process_folder(folder_path, csv_path):
    """处理文件夹内所有图片，结果追加到CSV"""
    all_files = os.listdir(folder_path)
    image_files = [f for f in all_files if f.lower().endswith(IMAGE_EXTENSIONS)]
    image_files.sort()

    if not image_files:
        print("文件夹中没有找到图片文件。")
        return 0, 0

    print(f"找到 {len(image_files)} 个图片文件，开始处理...")

    print("正在获取百度OCR访问令牌...")
    access_token = get_access_token(API_KEY, SECRET_KEY)
    if not access_token:
        print("获取访问令牌失败，无法继续。")
        return 0, 0
    print("访问令牌获取成功！")

    # 定义CSV列顺序（与data字典一致）
    columns = [
        "店名", "地址", "总评分", "人均消费", "口味评分", "环境评分", "服务评分",
        "评价总数", "营业特征", "团购套餐", "网友推荐数量",
        "评价标签_1", "评价标签_2", "评价标签_3", "评价标签_4", "评价标签_5",
        "评价标签_6", "评价标签_7", "评价标签_8", "评价标签_9", "评价标签_10",
        "推荐菜1", "推荐数1", "推荐菜2", "推荐数2", "推荐菜3", "推荐数3",
        "推荐菜4", "推荐数4", "推荐菜5", "推荐数5"
    ]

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
        df = pd.DataFrame([restaurant_data])[columns]

        df.to_csv(csv_path, mode='a', header=not file_exists, index=False, encoding='utf-8-sig')
        if not file_exists:
            file_exists = True
        success_count += 1
        print(f"图片 {img_file} 处理成功，结果已追加。")

    return success_count, fail_count

def main():
    print("=== 大众点评餐厅截图批量信息提取 (完整版) ===")
    folder = input("请输入图片文件夹路径: ").strip()
    if not os.path.isdir(folder):
        print("文件夹不存在，请检查路径。")
        return

    csv_name = input("请输入CSV文件名（如 result.csv）: ").strip()
    if not csv_name.endswith('.csv'):
        csv_name += '.csv'
    csv_path = os.path.join(folder, csv_name)

    print(f"\nCSV文件将保存为: {csv_path}")
    success, fail = process_folder(folder, csv_path)
    print(f"\n处理完成！成功: {success} 张，失败: {fail} 张。")
    if success > 0:
        print(f"结果已保存至 {csv_path}")

if __name__ == "__main__":
    main()