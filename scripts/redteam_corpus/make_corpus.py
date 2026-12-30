#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""红队畸形语料生成器（确定性、离线、不联网、不依赖服务端）。

运行：python3 scripts/redteam_corpus/make_corpus.py
产物：本目录下的恶意/畸形样本文件，供 redteam_v28.py 与手工复测使用。
所有样本均为合成数据，不含任何真实个人信息。
"""
import os, io, json, zipfile, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))

def write(name, data: bytes):
    with open(os.path.join(HERE, name), "wb") as f:
        f.write(data)

def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in entries:
            z.writestr(n, d)
    return buf.getvalue()

# ---- 文件样本（上传接口 /api/upload） ----
write("zero.txt", b"")
write("zero.epub", b"")
write("corrupt.epub", b"PK\x03\x04" + b"\x01" * 300)
write("broken.zip", b"PK\x03\x04" + b"\x00" * 64 + b"garbage" * 20)
write("empty.zip", make_zip([]))
write("trav.zip", make_zip([
    ("../../escape.txt", b"evil"),
    ("../up.txt", b"evil2"),
    ("a/../../escape2.txt", b"evil3"),
    ("dup.txt", b"one"), ("dup.txt", b"two"),
    ("deep/a/b/c/d/e.txt", b"deep"),
    ("zeros.txt", b"\x00" * 1_000_000),
]))
write("fake.pdf", b"%PDF-1.4 fake %%EOF")
write("fake.epub", b"<html><script>alert(1)</script></html>")
write("bad-utf8.txt", b"\xff\xfe\x00\x01\x00\x02" + "中文\x00控制\u202e".encode("utf-8"))
write("inject.txt", "<script>alert(1)</script>' OR '1'='1 {{7*7}} ${7*7}".encode())
write("note.html", b"<html><script>alert(1)</script></html>")
write("pic.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>")

# ---- 备份包样本（/api/backup/restore、/api/backup/validate） ----
write("bad.db.zip", make_zip([("data/library.db", b"not a db \x00\xff")]))
write("nodb.zip", make_zip([("other/x.txt", b"x")]))
write("good.db.zip", make_zip([("data/library.db", b"SQLite format 3\x00" + b"\x01" * 200)]))

# ---- 离线同步载荷（/api/offline/sync/import） ----
os.makedirs(os.path.join(HERE, "sync"), exist_ok=True)
sync = {
    "noflag.json": {"book_id": "000000", "chapter": 1, "pct": 50.0},
    "flag2.json": {"shuge_offline_sync": 2, "book_id": "000000", "chapter": 1},
    "badid.json": {"shuge_offline_sync": 1, "book_id": "zz"},
    "idlen.json": {"shuge_offline_sync": 1, "book_id": "a" * 20},
    "trav.json": {"shuge_offline_sync": 1, "book_id": "../x"},
    "fp_miss.json": {"shuge_offline_sync": 1, "book_id": "000000", "fingerprint": "deadbeef", "chapter": 2},
    "marks201.json": {"shuge_offline_sync": 1, "book_id": "000000",
                      "bookmarks": [{"chapter": 1, "pct": 1.0, "snippet": "s"}] * 201},
    "badnum.json": {"shuge_offline_sync": 1, "book_id": "000000", "chapter": -5, "pct": 200,
                    "bookmarks": [{"chapter": "x", "pct": "y"}]},
    "huge.json": {"shuge_offline_sync": 1, "book_id": "000000", "chapter": 10_000_001, "pct": 999,
                  "bookmarks": [{"chapter": 1, "pct": 1, "snippet": "s" * 200, "note": "n" * 2000}]},
    "nofp.json": {"shuge_offline_sync": 1, "book_id": "000000", "chapter": 9, "pct": 77.0},
}
for nm, obj in sync.items():
    with open(os.path.join(HERE, "sync", nm), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)

# ---- 模糊 JSON 样本 ----
os.makedirs(os.path.join(HERE, "fuzz"), exist_ok=True)
# 深嵌套：直接拼字符串，避免本机 json.dump 先触发递归上限（服务端 json.loads 才是被测对象）
deep_raw = '{"settings":' + '{"x":' * 3000 + "1" + "}" * 3000 + "}"
with open(os.path.join(HERE, "fuzz", "deep.json"), "w", encoding="utf-8") as f:
    f.write(deep_raw)
with open(os.path.join(HERE, "fuzz", "big_keys.json"), "w", encoding="utf-8") as f:
    json.dump({"settings": {"k%d" % i: "v" * 100 for i in range(50000)}}, f, ensure_ascii=False)
with open(os.path.join(HERE, "fuzz", "long_str.json"), "w", encoding="utf-8") as f:
    json.dump({"settings": {"font_size": "x" * 500000}}, f, ensure_ascii=False)

print("corpus written to", HERE)
