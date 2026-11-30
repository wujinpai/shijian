#!/usr/bin/env python3
"""导出 live Turso works 表到本地 sqlite（api_sync.py plan 用）。
替代 tools/api_dump.py：后者读 .secrets/turso-v2-full 文件，那个文件已不在；
这里走 custom.turso 连接器（安全存储取 token，只在内存里用）。
用法：python3 tools/dump_api_v2.py   （写 ~/workspace/work/shijian/build/consist/api.db，
并把 /tmp/api.db 软链过去，因为 api_sync.py 写死了 /tmp/api.db）
"""
import json, os, sqlite3, sys, urllib.request, urllib.error

sys.path.insert(0, "/home/hatch/workspace/custom-connectors/custom.turso/bin")
from turso import get_db_client, NoRedirect, read_json_response

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "build", "consist", "api.db")
LINK = "/tmp/api.db"


def fetch(host, tok, sql):
    payload = {"requests": [{"type": "execute", "stmt": {"sql": sql}}]}
    req = urllib.request.Request(f"https://{host}/v3/pipeline",
                                 data=json.dumps(payload).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", f"Bearer {tok}")
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=120) as resp:
        body = read_json_response(resp)
    res = body["results"][0]
    if res.get("type") == "error":
        raise RuntimeError(res["error"])
    result = res["response"]["result"]

    def val(c):
        if c is None:
            return None
        t = c.get("type")
        if t == "null":
            return None
        if t == "integer":
            return int(c["value"])
        if t == "float":
            return float(c["value"])
        return c.get("value")

    return [tuple(val(c) for c in row) for row in result.get("rows", [])]


def main():
    host, tok = get_db_client("jisu", "shijian-v2")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    if os.path.exists(OUT):
        os.remove(OUT)
    db = sqlite3.connect(OUT)
    db.execute("CREATE TABLE w(id INTEGER PRIMARY KEY, title, author, author_id, dynasty, famous, content)")
    last = -1
    total = 0
    while True:
        rows = fetch(host, tok,
                     "select id,title,author,author_id,dynasty,famous,content from works "
                     f"where id>{last} order by id limit 8000")
        if not rows:
            break
        db.executemany("insert into w values (?,?,?,?,?,?,?)", rows)
        db.commit()
        last = int(rows[-1][0])
        total += len(rows)
        print(last, flush=True)
    print("done", total)
    db.close()
    if os.path.islink(LINK) or os.path.exists(LINK):
        os.remove(LINK)
    os.symlink(OUT, LINK)
    print("linked", LINK, "->", OUT)


if __name__ == "__main__":
    main()
