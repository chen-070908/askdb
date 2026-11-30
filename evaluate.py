import json
import random
from core import read_schema, execute_sql, generate_sql, check_sql, fix_sql, generate_sql_with_retry

#路径常量
SPIDER_ROOT = "D:/askdb/data/benchmark/spider_data"
DB_ROOT = f"{SPIDER_ROOT}/database"


with open(f"{SPIDER_ROOT}/dev.json", "r", encoding="utf-8") as f:
    # 把文件里的 JSON 文本变成 Python 的列表/字典
    #cases 里面一共有1000多个样本
    cases = json.load(f)

def evaluate_one(case):
    # 打印第一个测试用例，用于查看测试用例的结构
    # print(cases[0])
    # SQL语句，用于执行标准答案
    gold_sql = cases[case]["query"]
    # 数据库名，用于连接数据库
    db_id = cases[case]["db_id"]
    # 问题
    question = cases[case]["question"]
    # 获取结果
    stand_rows = execute_sql(db_id, gold_sql)

    # 打印标准结果
    # print("标准结果：", stand_rows)

    # 信息
    schema = read_schema(db_id)
    # 生成SQL并测试
    sql, columns,result_rows, attempts = generate_sql_with_retry(schema, question, db_id)

    #彻底失败的情况
    if result_rows is None:
        return False,attempts
    #成功的情况
    if sorted(stand_rows) == sorted(result_rows):
        return True, attempts
    #失败的情况
    return False, attempts

#随机种子
random.seed(44)

#在cases里随机抽200题来做测试
picked = random.sample(range(len(cases)), 200)

first_try = 0      # 一次就成功
after_retry = 0    # 重试才成功（自纠救回来的）
failed = 0         # 两次都没救回来
# 主循环
for i in picked:
    ok,attempt = evaluate_one(i)

    if ok and attempt == 0:
        first_try += 1
    elif  ok and attempt > 0:
        after_retry += 1
    else:
        failed += 1

#输出
print(f"一次成功：{first_try} 题")
print(f"自纠救回：{after_retry} 题")
print(f"最终失败：{failed} 题")
print(f"准确率：{(first_try + after_retry) / 200 * 100:.1f}%")
