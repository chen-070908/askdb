from fastapi import FastAPI
from pydantic import BaseModel
from pathlib import Path
from fastapi.responses import HTMLResponse
from core import read_schema, generate_sql_with_retry,choose_database


BASE_DIR = Path(__file__).parent
#创建实例对象
app = FastAPI()

#定义请求模型
class QueryRequest(BaseModel):
    question : str


#定义请求接口
@app.post("/query")
def query(qr : QueryRequest):
    #让大模型来选择库
    db_id = choose_database(qr.question)
    #再来做一个判断
    if db_id is None:
        return {"ok":False,"error":"没有找到合适的数据库"}
    #先获取表结构
    schema = read_schema(db_id)
    #开始测试
    sql,columns, rows, attempts = generate_sql_with_retry(schema, qr.question, db_id)
    if rows is None:
        return {"ok": False, "db_id": db_id, "sql": sql, "error": "查询失败"}
    if rows == []:
        return {
            "ok": True, "db_id": db_id, "sql": sql,
            "columns": columns,  # ← 加
            "rows": rows,
            "message": "没有查到数据。可能是数据库里确实没有这类记录，也可能是查询条件太严格。"
        }
    return {
        "ok": True, "db_id": db_id, "sql": sql,
        "columns": columns,  # ← 加
        "rows": rows, "attempts": attempts
    }


@app.get("/", response_class=HTMLResponse)
def index():
    return (BASE_DIR / "index.html").read_text(encoding="utf-8")