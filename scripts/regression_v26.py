#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v2.6 打磨回归（本地运行，需先用 --no-browser 启动服务）
用法: python3 scripts/regression_v26.py http://127.0.0.1:18801
检查：错误目录完整性 / 错误响应信封 / 离线包安全（CSP、无外链、无令牌、无电脑IP）/ 离线包可独立阅读 /
      阅读记录导入校验与大小限制 / ETag 304 / 并发 / FTS 重建期间 /api/books 延迟
退出码 0 = 全部通过
"""
import sys, os, re, json, time, glob, threading, urllib.parse, urllib.request, urllib.error, http.cookiejar

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:18801").rstrip("/")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FAIL = []

def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (" :: " + str(detail) if detail else ""))
    if not cond:
        FAIL.append(name)

def req(op, path, method="GET", obj=None, raw=None, headers=None, ctimeout=60):
    data = raw if raw is not None else (json.dumps(obj).encode() if obj is not None else None)
    h = {"Content-Type": "application/json"}
    if method != "GET":
        h.update({"X-CSRF-Token": CSRF, "Origin": BASE, "Sec-Fetch-Site": "same-origin"})
    if headers is not None:
        h = headers
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    t = time.time()
    try:
        resp = op.open(r, timeout=ctimeout)
        return resp.status, resp.read(), resp.headers, time.time() - t
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers, time.time() - t

cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
CSRF = ""

# ---------- 1. 错误目录 ----------
import shuge_errors as E
codes = set(E.all_codes())
bad = []
for c in codes:
    d = E.lookup(c)
    if not (d and d.get("dev") and d.get("message") and d.get("action") and re.search(r"[\u4e00-\u9fff]", d["message"]) and isinstance(d.get("http"), int)):
        bad.append(c)
ok("错误目录条目完整（code/http/dev/中文文案/动作）", not bad, bad[:5])
ref = set()
for f in ("server.py", "shuge_fts.py", "shuge_offline.py", "web/app.js", "web/index.html"):
    ref |= set(re.findall(r"SH-[A-Z]+-\d{3}", open(os.path.join(ROOT, f), encoding="utf-8", errors="ignore").read()))
ok("代码中引用的错误码全部登记", ref <= codes, sorted(ref - codes))
ok("错误码格式统一 SH-领域-3位", all(re.fullmatch(r"SH-[A-Z]+-\d{3}", c) for c in codes))

# ---------- 2. 会话 ----------
st = json.loads(OP.open(BASE + "/api/auth/state").read())
CSRF = st["auth"]["csrf"]
cat = json.loads(OP.open(BASE + "/api/errors/catalog").read())
ok("错误目录接口可用", len(cat.get("items", [])) == len(codes), len(cat.get("items", [])))

def envelope(name, status, body, want_code=None):
    try:
        j = json.loads(body)
    except Exception:
        ok(name, False, body[:80]); return
    good = ("code" in j and "message" in j and "rid" in j and re.fullmatch(r"SH-[A-Z]+-\d{3}", j.get("code", ""))
            and re.search(r"[\u4e00-\u9fff]", j.get("message", ""))
            and not re.search(r"Traceback|sqlite|SQL|Exception|File \"", j.get("message", ""), re.I))
    if want_code:
        good = good and j.get("code") == want_code
    ok(name, good, j)

s, b, h, _ = req(OP, "/api/book/ffffffffff")
envelope("书不存在 → code+人话+rid", s, b, "SH-BOOK-001")
req(OP, "/api/offline/sync/import", "POST", raw=b'{"book_id":"x"}')
s, b, h, _ = req(OP, "/api/offline/sync/import", "POST", raw=b'{"book_id":"x"}')
envelope("导入同步码缺标记 → SH-OFFLINE-010", s, b, "SH-OFFLINE-010")
s2, b2, _, _ = req(OP, "/api/offline/sync/import", "POST", raw=json.dumps({"shuge_offline_sync": 1, "book_id": "zzzz"}).encode())
envelope("导入同步码 book_id 非法 → SH-VALIDATION/SH-OFFLINE", s2, b2)
ok("非法 book_id 被拒 4xx", 400 <= s2 < 500, s2)
s3, b3, _, _ = req(OP, "/api/offline/sync/import", "POST", headers={"Content-Type": "application/json", "Origin": "null"})
envelope("Origin:null 写接口被拒 → SH-ORIGIN-001", s3, b3, "SH-ORIGIN-001")
s4, b4, _, _ = req(OP, "/api/offline/sync/import", "POST", raw=b'x')
ok("非 JSON 请求被拒 4xx", 400 <= s4 < 500, s4)
s5, b5, _, _ = req(OP, "/api/books?limit=5&slim=1")
items = json.loads(b5)["items"]
ok("列表 slim 字段裁剪", "description" not in items[0] and "relpath" not in items[0], list(items[0].keys())[:8])
bid = items[0]["id"]
s6, b6, _, _ = req(OP, "/api/books?limit=200&new=1")
ok("新入库筛选可用", s6 == 200)

# ---------- 3. 离线包 ----------
s, html, h, _ = req(OP, "/api/book/%s/offline/html" % bid)
ok("离线 HTML 200", s == 200 and len(html) > 1000, len(html))
txt = html.decode("utf-8", "ignore")
csp = h.get("Content-Security-Policy", "")
ok("离线包 CSP 禁网", "default-src 'none'" in csp and "connect-src 'none'" in csp and "script-src 'unsafe-inline'" in csp, csp[:90])
ok("离线包带 nosniff", h.get("X-Content-Type-Options") == "nosniff")
cd = h.get("Content-Disposition", "")
ok("下载头安全（attachment + UTF-8 filename）", cd.startswith("attachment;") and "filename*=UTF-8''" in cd, cd[:80])
ok("离线包不引用任何网络地址", not re.search(r"https?://|//cdn|fetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon", txt, re.I))
low = txt.lower()
leak = [w for w in ("csrf", "password", "passwd", "token", "secret") if w in low]
ok("离线包不嵌令牌/口令字段", not leak, leak)
ip = [x for x in re.findall(r"\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+\b", txt) if x != "192.168.0.0"]
ok("离线包不硬编码内网 IP", not ip, ip[:3])
ok("离线包有目录/书签/字号/底色能力", all(k in txt for k in ("目录", "书签", "字号", "Aa")))
ok("离线包内容已转义（无裸 script 注入）", "<script>alert" not in low and "onerror=alert" not in low)
s, info, _, _ = req(OP, "/api/book/%s/offline/info" % bid)
ok("离线包体积预估接口", s == 200 and json.loads(info).get("html_bytes", 0) > 0, info[:100])
# EPUB：找一本 epub
epid = None
for it in items:
    if it.get("ext") == "epub":
        epid = it["id"]; break
if epid:
    s, ep, h, _ = req(OP, "/api/book/%s/offline/epub" % epid)
    ok("EPUB 导出 200 且为 zip", s == 200 and ep[:2] == b"PK", len(ep))
    ztxt = ep.decode("latin-1", "ignore")
    ok("EPUB 不写令牌/CSRF", ("csrf" not in ztxt.lower()) and (CSRF not in ztxt))
else:
    print("SKIP 书库无 epub，跳过 EPUB 检查")

# ---------- 4. 同步导入正例 + 越权/过大 ----------
s, toc, _, _ = req(OP, "/api/book/%s/toc" % bid)
# 安全语义（v2.5.3）：正例携带与本机一致的 fingerprint + 新鲜时间戳，验证导入路径本身；
# 缺指纹/缺时间戳覆盖已有记录的保守拒绝由 v33 回归覆盖。
bdet = json.loads(req(OP, "/api/book/%s" % bid)[1])
_real_fp = (bdet.get("book") or {}).get("fp") or ""
sync = {"shuge_offline_sync": 1, "book_id": bid, "fingerprint": _real_fp,
        "last_read": time.time(), "chapter": 1, "pct": 12.5,
        "bookmarks": [{"chapter": 0, "pct": 3, "snippet": "测试书签", "note": "regression"}]}
s, b, _, _ = req(OP, "/api/offline/sync/import", "POST", obj=sync)
ok("离线阅读记录导入成功", s == 200 and json.loads(b).get("ok"), b[:120])
big = {"shuge_offline_sync": 1, "book_id": bid, "chapter": 1, "pct": 1,
       "bookmarks": [{"chapter": 1, "pct": 1, "note": "x" * 500} for _ in range(300)]}
s, b, _, _ = req(OP, "/api/offline/sync/import", "POST", obj=big)
envelope("超大数据导入被拒 → SH-OFFLINE-013", s, b, "SH-OFFLINE-013")
s, b, _, _ = req(OP, "/api/offline/sync/import", "POST", raw=json.dumps({"shuge_offline_sync": 1, "book_id": "../../etc/passwd"}).encode())
ok("路径穿越样式 book_id 被拒", 400 <= s < 500, s)

# ---------- 5. ETag / 304 ----------
s, b, h, _ = req(OP, "/app.js")
et = h.get("ETag")
s304, b304, _, _ = req(OP, "/app.js", headers={"If-None-Match": et or ""})
ok("静态资源 ETag/304", s == 200 and bool(et) and s304 == 304 and len(b304) == 0, et)
s2, b2, h2, _ = req(OP, "/")
ok("首页 200 带 ETag", s2 == 200 and bool(h2.get("ETag")))

# ---------- 6. FTS 重建期间 /api/books 延迟 + 并发 ----------
def books_lat():
    st_, b_, _, dt = req(OP, "/api/books?limit=30&slim=1")
    return st_, dt
base_lat = sorted(books_lat()[1] for _ in range(3))[1]
req(OP, "/api/fts/index", "POST", obj={})
lats = []
for _ in range(10):
    lats.append(books_lat()[1]); time.sleep(0.05)
mx = max(lats)
ok("FTS 重建期间 /api/books 不卡（最大 %.0f ms）" % (mx * 1000), mx < 0.5, "baseline %.0f ms" % (base_lat * 1000))
ex = []
def w():
    ex.append(books_lat()[0])
ths = [threading.Thread(target=w) for _ in range(12)]
[t.start() for t in ths]; [t.join() for t in ths]
ok("12 并发 /api/books 全部 200", set(ex) == {200}, set(ex))

# ---------- 7. 备份排除 FTS ----------
req(OP, "/api/fts/clear", "POST", obj={})
time.sleep(0.5)
s, b, _, _ = req(OP, "/api/backup/create", "POST", obj={})
ok("备份创建成功", s == 200 and json.loads(b).get("ok"), b[:120])
name = json.loads(b).get("name") if s == 200 else ""
import zipfile, tempfile
if name:
    bdir = os.path.join(ROOT, "data", "backups")
    cand = glob.glob(os.path.join(bdir, "**", name), recursive=True) or glob.glob("/home/user/Doubao/chats/38462792077904898/audit2/data/backups/*%s" % name)
    if cand:
        with zipfile.ZipFile(cand[0]) as z:
            names = z.namelist()
        ok("备份包不含 FTS 索引文件", not any("fulltext" in n or "fts" in n.lower() for n in names), names)

print("\n==== 结果: %d 项失败 ====" % len(FAIL))
for f in FAIL:
    print(" -", f)
sys.exit(1 if FAIL else 0)
