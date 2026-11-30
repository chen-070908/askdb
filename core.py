import sqlite3
from dotenv import load_dotenv
import os
from openai import OpenAI

#路径常量
SPIDER_ROOT = "D:/askdb/data/benchmark/spider_data"
DB_ROOT = f"{SPIDER_ROOT}/database"

# 打开文件，将 .env 文件装进环境变量
load_dotenv("D:/askdb/.env", override=True)
# 获取API_key
api_key = os.getenv("DEEPSEEK_API_KEY")
# 获取模型
model = os.getenv("DEEPSEEK_MODEL")
# 开始创建客户端
# 第一步，拿着证件和地址来创建客户端，这个客户端可以理解成一个快递员，这个快递员拿着你的证件和地址，就可以去取快递
client = OpenAI(
    api_key=api_key,
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1"
)

# 读取表结构
def read_schema(db_id):
    # 第二次创建连接--- 用于让大模型 获取表结构，并生成sql语句
    conn = sqlite3.connect(f"{DB_ROOT}/{db_id}/{db_id}.sqlite")
    # 执行SQL  --  查 sqlite_master 表（这是第二步的关键步骤，用于获取表结构）
    cursors = conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'")
    # 获取结果
    schema_rows = cursors.fetchall()
    # 关闭连接
    conn.close()
    # 创建一个空列表，用于存储表结构
    ddl_list = []
    for row in schema_rows:
        ddl_list.append(row[1])  # 因为row[0]是表名，row[1]才是建表的sql语句

    return "\n\n".join(ddl_list)

# 生成SQL
def generate_sql(schema, question):
    # 写提示词 prompt
    prompt = f""" 你是SQL专家，根据下面表结构回答下面的问题
        表结构
        {schema}
        问题
        {question}
        只输出SQL即可
    """
    # 第二步 -- 把问题发给大模型
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "user", "content": prompt}
        ],
        # 温度参数，用于控制生成结果的随机性，0表示完全确定，不随机，1表示完全随机
        temperature=0
    )
    # 获取结果并清洗
    generated_sql = response.choices[0].message.content
    wash_generated_sql = wash(generated_sql)
    # 返回结果
    return wash_generated_sql

#获取字段的列名
def execute_sql_full(db_id, sql):
    conn = sqlite3.connect(f"{DB_ROOT}/{db_id}/{db_id}.sqlite")
    cursors = conn.execute(sql)
    #获取列名
    columns = [d[0] for d in cursors.description] if cursors.description else []
    result_rows = cursors.fetchall()
    conn.close()
    #返回列名列表, 数据行列表
    return columns, result_rows



# 执行SQL
def execute_sql(db_id, sql):
    #_ 是什么意思：Python 的约定——"这个值我拿到了但不用"。这里我们只要数据行，列名丢掉
    _, rows = execute_sql_full(db_id, sql)
    return rows


#清洗SQL
def wash(sql):
    return sql.replace("```sql", "").replace("```", "").strip()

#检查函数 闸门 只是检查语法是否正确，不是检查SQL是否能执行成功
def check_sql(sql):
    #先把sql转成大写
    sql = sql.upper()
    # 第 1 道：开头必须是 SELECT 或 WITH，否则直接拒绝
    if not (sql.startswith("SELECT") or sql.startswith("WITH")):
        return False
    # 第 2 道：出现危险关键字，直接拒绝
    if "DROP" in sql or "DELETE" in sql or "UPDATE" in sql or "INSERT" in sql or "CREATE" in sql or "ALTER" in sql or "TRUNCATE" in sql or "REPLACE" in sql:
        return False
    # 第 3 道：分号后面还有内容，说明是多条语句，拒绝
    #split(";") 按分号切开，strip() 去空白，过滤掉空的，剩下几段就是几条语句。多于 1 段 = 多条语句 = 拒绝。
    parts = [p.strip() for p in sql.split(";") if p.strip()]
    if len(parts) > 1:
        return False
    # 三道都过了，才放行
    return True


# 修改SQL
def fix_sql(schema, question,bad_sql,error):
    #重新编写提示词
    prompt = f"""你之前写的 SQL 执行时报错了。
    【表结构】
    {schema}
    【问题】
    {question}
    【你上次写的 SQL】
    {bad_sql}
    【错误】
    {error}
    请修正这条 SQL，只输出修正后的 SQL，不要解释。
"""
    #重新把提示词发给大模型
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "user", "content": prompt}
        ],
        temperature=0
    )
    #获取结果并清洗
    fixed_sql = response.choices[0].message.content
    wash_fixed_sql = wash(fixed_sql)
    #返回结果
    return wash_fixed_sql


#出错后重新生成SQL语句
def generate_sql_with_retry(schema,question,db_id,max_retries=2):
    #先生成SQL  -- 在循环之外
    sql = generate_sql(schema, question)
    for attempt in range(max_retries + 1):
        #先过闸门：check_sql(sql)  --闸门 只是检查语法是否正确，不是检查SQL是否能执行成功
        if not check_sql(sql):
            return sql, None, attempt

        #执行到这里，说明第一次生成的sql，通过了闸门，要开始第一次测试
        try:
            columns, rows = execute_sql_full(db_id, sql)  #执行到这里说明测试成功
            return sql, columns, rows, attempt
        except Exception as e:
            #抛异常了，说明这条SQL行不通，要进行修改
            #如果是最后一次修改的结果，直接返回
            if attempt == max_retries:
                return sql,[], None, attempt
            sql = fix_sql(schema, question, sql, str(e))   #异常信息转字符串：str(e)

#列出所有数据库
def list_databases():
    #只留文件夹
    databases =  sorted([d for d in os.listdir(DB_ROOT) if os.path.isdir(os.path.join(DB_ROOT, d))])
    return databases

#返回某个库的所有表名（一个列表）
def get_table_names(db_id):
    conn = sqlite3.connect(f"{DB_ROOT}/{db_id}/{db_id}.sqlite")
    cursors = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    table_names = [row[0] for row in cursors.fetchall()]
    conn.close()
    return table_names

# 给大模型库名清单
def build_catalog():
    #先拿到每一个数据库名
    databases = list_databases()
    #循环每个库，用 get_table_names() 拿表名
    lines = []
    for db_id in databases:
        table_names = get_table_names(db_id)
        # 拼成 f"{库名}: {', '.join(表名列表)}"
        lines.append(f"{db_id}: {', '.join(table_names)}")
    # 拼接成一个字符串，每行一个库
    return "\n".join(lines)


# 选择数据库
def choose_database(question):
    # 先生成库名清单
    catalog = build_catalog()
    #写提示词
    prompt = f"""下面是所有可用的数据库，以及每个库包含的表：
    
    {catalog}
    
    用户的问题：{question}
    
    请判断这个问题应该在哪个数据库中查询。
    只输出数据库名，不要任何解释。
"""
    # 第二步 -- 把问题发给大模型
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "user", "content": prompt}
        ],
        temperature=0
    )
    # 获取结果
    generated_db_id = response.choices[0].message.content
    #清洗结果  去掉引号，去掉反引号，去掉换行
    washed_db_id = generated_db_id.strip(" \n\t`'\"").strip()
    #验证
    #将数据库列表转换成集合，查找速度更快
    valid_dbs = set(list_databases())
    if washed_db_id in valid_dbs:
        return washed_db_id
    return None


print(execute_sql("concert_singer", "SELECT * FROM singer")[:1])