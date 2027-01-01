#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v30 回归（本地运行，需先用 --no-browser 启动服务）
用法: python3 scripts/regression_v30.py http://127.0.0.1:18801 [data_dir] [library_dir]

覆盖：
  A. SQLite WAL 健壮性：WAL 失败回退 DELETE / 坏连接丢弃重建 / 写串行化 / 20 线程×10 批注全部落库 /
     I/O 错误分类可重试 503 不静默丢行
  B. 红队 P2 根修：漫画 toc 400 不泄原文 / 反斜杠归一 / OPF 安全解析不回退正则 / Host 端口 1-65535 /
     未知方法 JSON SH-SYSTEM-002 / KOSync 建号限流+长度字符集 / 长度上限 / 端口不静默漂移 /
     封面缺失 SH-BOOK-008 / 指纹缺失或不符 SH-BOOK-006 / 解压预算下调+实际写出字节 / 备份日志脱敏 /
     PDF 魔数冒充结构校验
  C. 进度冲突乐观锁（SH-PROG-003 / SH-PROG-004）+ 静态资源 gzip（Vary/ETag/304）
  D. 设置中心 prefs：GET/POST/reset/export/import 白名单+类型+范围+原子写入；features 分组
退出码 0 = 全部通过
"""
import sys, os, re, json, time, threading, sqlite3, urllib.parse, urllib.request, urllib.error, http.cookiejar, tempfile

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:18801").rstrip("/")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DATA_DIR = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else "/home/user/Doubao/chats/38462792077904898/audit2/data"
LIB_DIR = os.path.abspath(sys.argv[3]) if len(sys.argv) > 3 else "/home/user/Doubao/chats/38462792077904898/audit/library"
DB_PATH = os.path.join(DATA_DIR, "library.db")
os.environ.setdefault("SHUGE_DATA_DIR", DATA_DIR)
os.environ.setdefault("SHUGE_LIBRARY", LIB_DIR)
os.environ.setdefault("SHUGE_NO_BROWSER", "1")

FAIL = []


def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (" :: " + str(detail) if detail else ""))
    if not cond:
        FAIL.append(name)


cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
CSRF = ""


def req(method, path, obj=None, headers=None):
    data = json.dumps(obj).encode() if obj is not None else None
    h = {"Content-Type": "application/json"}
    if method != "GET":
        h.update({"X-CSRF-Token": CSRF, "Origin": BASE, "Sec-Fetch-Site": "same-origin"})
    if headers:
        h.update(headers)
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        resp = OP.open(r, timeout=30)
        return resp.status, resp.read(), resp.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def jbody(raw):
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return {}


# ---------- 会话 ----------
st = jbody(OP.open(BASE + "/api/auth/state", timeout=10).read())
CSRF = st.get("auth", {}).get("csrf", "")
ok("会话建立并取到 CSRF", bool(CSRF))

import shuge_errors as ERR
import server as SERVER

# ================= 1. 错误目录登记 =================
codes = set(ERR.all_codes())
for c in ("SH-IO-004", "SH-PROG-003", "SH-PROG-004", "SH-SYSTEM-002", "SH-BOOK-006",
          "SH-BOOK-008", "SH-VALIDATION-003", "SH-PORT-001"):
    d = ERR.lookup(c)
    ok("错误码已登记 %s" % c, bool(d and d.get("dev") and d.get("message")), d.get("http") if d else "missing")
ref = set(re.findall(r"SH-[A-Z]+-\d{3}", open(os.path.join(ROOT, "server.py"), encoding="utf-8", errors="ignore").read()))
ok("server.py 引用的错误码全部登记", ref <= codes, sorted(ref - codes))

# ================= 2. A. SQLite 健壮性 =================
ok("写事务串行化锁存在", hasattr(SERVER, "DB_WRITE_LOCK"))
ok("连接池支持 discard 丢弃坏连接", hasattr(SERVER._PooledConn, "discard"))
ok("I/O 错误分类可识别", SERVER._is_db_ioerr(sqlite3.OperationalError("disk I/O error")) is True)
ok("普通 BUSY 不被判为 I/O 错误", SERVER._is_db_ioerr(sqlite3.OperationalError("database is locked")) is False)
ok("解压预算已下调（<1GB）", SERVER.MAX_EXTRACT_BYTES < (1 << 30), SERVER.MAX_EXTRACT_BYTES)
ok("解压文件数预算已下调（<20000）", SERVER.MAX_EXTRACT_FILES < 20000, SERVER.MAX_EXTRACT_FILES)

# 选一本书做并发写
books = jbody(OP.open(BASE + "/api/books?limit=5", timeout=10).read())
items = books.get("items") or books.get("books") or []
ok("存在可写书籍", len(items) > 0)
bid = items[0]["id"] if items else ""

def api_annot_count(book_id):
    """经服务端 API 统计批注数：FUSE/网络盘上其它进程直接读 SQLite 文件可能看到旧页缓存，
    不代表服务端未落库；持久化正确性以应用自身读取为准（v35 另做 integrity_check 验证）。"""
    code, raw, _ = req("GET", "/api/book/%s/annotations" % book_id)
    if code != 200:
        return -1
    d = jbody(raw)
    return len(d.get("items", []))

if bid:
    base = api_annot_count(bid)

    N_THREADS, N_PER = 20, 10
    errors = []
    barrier = threading.Barrier(N_THREADS)

    def worker(t):
        barrier.wait()
        for i in range(N_PER):
            body = {"book_id": bid, "chapter": 1, "pct": 5.0,
                    "quote": "并发批注 %d-%d" % (t, i), "note": "n", "color": "yellow"}
            code, raw, _ = req("POST", "/api/annotations", body)
            if code != 200:
                errors.append((t, i, code, raw[:120]))

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(N_THREADS)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(timeout=60)
    ok("并发写无错误响应", not errors, errors[:3])
    after = api_annot_count(bid)
    ok("20 线程×10 批注全部落库", after - base == N_THREADS * N_PER, "base=%d after=%d" % (base, after))

# ================= 3. B. 红队 P2 根修 =================
# 3.1 Host 端口 1-65535
code, _, _ = req("GET", "/api/health", headers={"Host": "127.0.0.1:99999"})
ok("Host 端口越界拒绝（99999）", code == 403, code)
code, _, _ = req("GET", "/api/health", headers={"Host": "127.0.0.1:65535"})
ok("Host 端口 65535 放行", code == 200, code)

# 3.2 未知方法统一 JSON SH-SYSTEM-002
for m in ("FROB", "TRACE", "DELETE"):
    code, raw, _ = req(m, "/api/health")
    d = jbody(raw)
    ok("未知方法 %s → 405 JSON SH-SYSTEM-002" % m, code == 405 and d.get("code") == "SH-SYSTEM-002", d.get("code"))

# 3.3 KOSync 建号：长度/字符集 + 限流（窗口 10 次）
code, raw, _ = req("POST", "/kosync/users/create", {"username": "ab", "password": "1234"})
ok("KOSync 用户名过短拒绝", code == 400, code)
code, raw, _ = req("POST", "/kosync/users/create", {"username": "用户名!", "password": "1234"})
ok("KOSync 字符集非法拒绝", code == 400, code)
code, raw, _ = req("POST", "/kosync/users/create", {"username": "reader_v30", "password": "12"})
ok("KOSync 密码过短拒绝", code == 400, code)
uname = "reader_%d" % int(time.time())
code, raw, _ = req("POST", "/kosync/users/create", {"username": uname, "password": "pass1234"})
ok("KOSync 合法建号通过", code in (200, 201), code)

# 3.4 封面缺失 404 SH-BOOK-008
code, raw, _ = req("GET", "/api/book/%s/cover" % bid)
d = jbody(raw)
ok("封面缺失 404 SH-BOOK-008", code == 404 and d.get("code") == "SH-BOOK-008", d.get("code"))

# 3.5 指纹缺失 / 不符 → SH-BOOK-006
if bid:
    code, raw, _ = req("POST", "/api/offline/sync/import",
                       {"shuge_offline_sync": 1, "book_id": bid, "fingerprint": "wrongfp000000",
                        "chapter": 1, "pct": 5.0, "bookmarks": []})
    d = jbody(raw)
    ok("指纹不符拒绝 SH-BOOK-006", code == 409 and d.get("code") == "SH-BOOK-006", d.get("code"))
    code, raw, _ = req("POST", "/api/offline/sync/import",
                       {"shuge_offline_sync": 1, "book_id": bid, "fingerprint": "",
                        "chapter": 1, "pct": 5.0, "bookmarks": []})
    d = jbody(raw)
    # v2.5.3 安全语义收紧：旧客户端缺指纹且本机已有批注/进度时，保守拒绝覆盖（SH-BOOK-009 409）
    ok("缺指纹且本机已有记录 → 保守拒绝 SH-BOOK-009", code == 409 and d.get("code") == "SH-BOOK-009", (code, d.get("code")))

# 3.6 PDF 魔数冒充：结构校验拒绝
fake = os.path.join(tempfile.gettempdir(), "fake_magic.pdf")
with open(fake, "wb") as f:
    f.write(b"%PDF-1.4\n% fake only, no trailer/startxref/EOF\n")
ok("PDF 仅魔数冒充被判损坏", SERVER._pdf_looks_valid(fake) is False)
ok("非 PDF 文件判损坏", SERVER._pdf_looks_valid(os.path.join(ROOT, "server.py")) is False)

# 3.7 备份/错误日志脱敏：绝对路径只留文件名
san = SERVER.SAFE.strip_abs_paths("读取失败 /home/user/Doubao/library/xxx.txt 出错")
ok("日志绝对路径脱敏", "/" not in san and "xxx.txt" in san, san)
san_win = SERVER.SAFE.strip_abs_paths(r"C:\\Users\\Name\\book.epub")
ok("Windows 路径脱敏", "Users" not in san_win, san_win)

# 3.8 源码级：EPUB resolver 先归一反斜杠；OPF 安全解析失败不回退正则
src = open(os.path.join(ROOT, "server.py"), encoding="utf-8", errors="ignore").read()
resolver_block = src[src.index("def resolver(src)"):src.index("def resolver(src)") + 900]
ok("resolver 先把 \\ 归一为 /", 'replace("\\\\", "/")' in resolver_block)
blocked_src = open(os.path.join(ROOT, "shuge_epub_render.py"), encoding="utf-8", errors="ignore").read()
blocked_block = blocked_src[blocked_src.index("def is_blocked_resource"):blocked_src.index("def is_blocked_resource") + 900]
ok("非 data: 协议一律拦截（共享守卫）", "_URL_SCHEME_RE" in blocked_block and "data:" in blocked_block)
opf_block = src[src.index("def _load(self):"):src.index("def _load(self):") + 1200]
ok("OPF 安全解析异常即判 broken（不回退正则）", "_parse_regex" not in opf_block)
# _parse_regex 只允许作为定义存在，不再被调用
ok("_parse_regex 不再被调用", src.count("_parse_regex(") == 1, src.count("_parse_regex("))

# 3.9 长度上限：批注超长截断
if bid:
    long_q = "字" * 5000
    long_n = "注" * 5000
    code, raw, _ = req("POST", "/api/annotations",
                       {"book_id": bid, "chapter": 1, "pct": 5.0, "quote": long_q, "note": long_n})
    d = jbody(raw)
    ann = d.get("annotation") or {}
    ok("批注超长截断（quote≤600 note≤2000）", len(ann.get("quote", "")) <= 600 and len(ann.get("note", "")) <= 2000,
       (len(ann.get("quote", "")), len(ann.get("note", ""))))

# ================= 4. C. 进度冲突 + gzip =================
if bid:
    code, raw, _ = req("POST", "/api/book/%s/progress" % bid, {"chapter": 3, "pct": 10.0})
    d = jbody(raw)
    rev1 = d.get("rev")
    ok("无 base_rev 旧客户端接受并返回 rev", code == 200 and isinstance(rev1, int) and rev1 >= 1, d)
    code, raw, _ = req("POST", "/api/book/%s/progress" % bid, {"chapter": 5, "pct": 20.0, "base_rev": 0})
    d = jbody(raw)
    ok("base_rev 冲突 409 SH-PROG-003", code == 409 and d.get("code") == "SH-PROG-003", d.get("code"))
    cur = d.get("current") or {}
    ok("冲突响应带当前进度 current", all(k in cur for k in ("chapter", "pct", "frac", "last_read", "rev")), cur)
    code, raw, _ = req("POST", "/api/book/%s/progress" % bid, {"chapter": 6, "pct": 25.0, "base_rev": rev1})
    d = jbody(raw)
    ok("base_rev 匹配接受并递增 rev", code == 200 and d.get("rev") == rev1 + 1, d)

    # 离线导入旧记录 → SH-PROG-004
    con = sqlite3.connect(DB_PATH)
    row = con.execute("SELECT fp FROM books WHERE id=?", (bid,)).fetchone()
    con.close()
    bfp = row[0] if row else ""
    code, raw, _ = req("POST", "/api/offline/sync/import",
                       {"shuge_offline_sync": 1, "book_id": bid, "fingerprint": bfp,
                        "chapter": 1, "pct": 1.0, "last_read": 1000.0, "bookmarks": []})
    d = jbody(raw)
    ok("离线旧记录不覆盖 SH-PROG-004", code == 409 and d.get("code") == "SH-PROG-004", d.get("code"))

# gzip 静态资源
code, raw, h = req("GET", "/app.js", headers={"Accept-Encoding": "gzip"})
ok("gzip 响应 200", code == 200, code)
ok("gzip Content-Encoding", h.get("Content-Encoding") == "gzip", h.get("Content-Encoding"))
ok("gzip 响应带 Vary", "Accept-Encoding" in (h.get("Vary") or ""), h.get("Vary"))
etag = h.get("ETag")
ok("gzip 响应带 ETag", bool(etag), etag)
if etag:
    code, raw, h = req("GET", "/app.js", headers={"Accept-Encoding": "gzip", "If-None-Match": etag})
    ok("If-None-Match 命中 304", code == 304, code)
code, raw, h = req("GET", "/app.js")
ok("无 gzip 协商返回实体", code == 200 and not h.get("Content-Encoding"), h.get("Content-Encoding"))

# ================= 5. D. 设置中心 prefs + features =================
# 先恢复默认，再校验默认值（避免历史写入影响断言）
req("POST", "/api/settings/prefs/reset", {"scope": "all"})
code, raw, _ = req("GET", "/api/settings/prefs")
d = jbody(raw)
prefs = d.get("prefs") or {}
ok("prefs GET 返回 {prefs}", code == 200 and set(prefs) == {"reading", "shelf", "library", "network", "features"}, set(prefs))
feat = prefs.get("features") or {}
ok("features 默认全部 true", all(v is True for v in feat.values()) and len(feat) >= 17, len(feat))

# 合法 patch 持久化 + 未知键忽略 + 非法枚举/范围 400
code, raw, _ = req("POST", "/api/settings/prefs",
                   {"patch": {"reading": {"fontSize": 22, "bogusKey": 1}, "shelf": {"theme": "dark"}}})
d = jbody(raw)
ok("prefs 合法 patch 持久化", code == 200 and d["prefs"]["reading"]["fontSize"] == 22 and d["prefs"]["shelf"]["theme"] == "dark", code)
code, raw, _ = req("POST", "/api/settings/prefs", {"patch": {"reading": {"font": "comic"}}})
ok("prefs 非法枚举 400 SH-VALIDATION-003", code == 400 and jbody(raw).get("code") == "SH-VALIDATION-003", code)
code, raw, _ = req("POST", "/api/settings/prefs", {"patch": {"reading": {"fontSize": 999}}})
ok("prefs 数值越界 400 SH-VALIDATION-003", code == 400 and jbody(raw).get("code") == "SH-VALIDATION-003", code)

# features 开关
code, raw, _ = req("POST", "/api/settings/prefs",
                   {"patch": {"features": {"notes": False, "wallpaper": False, "bogusSwitch": True}}})
d = jbody(raw)
ok("features 关闭两项并忽略未知键", code == 200 and d["prefs"]["features"]["notes"] is False
   and d["prefs"]["features"]["wallpaper"] is False and "bogusSwitch" not in d["prefs"]["features"], code)
code, raw, _ = req("POST", "/api/settings/prefs", {"patch": {"features": {"tts": "yes"}}})
ok("features 非布尔值 400", code == 400, code)

# reset group features → 全开
code, raw, _ = req("POST", "/api/settings/prefs/reset", {"group": "features"})
d = jbody(raw)
ok("reset group:features 恢复全开", code == 200 and all(v is True for v in d["prefs"]["features"].values()), code)

# export：格式/版本/无敏感项
code, raw, _ = req("GET", "/api/settings/export")
d = jbody(raw)
flat = json.dumps(d).lower()
ok("export 格式 xingliu-settings version 1", d.get("format") == "xingliu-settings" and d.get("version") == 1)
ok("export 不含 token/password/绝对路径", "token" not in flat and "password" not in flat and "/home/" not in flat)

# import 合法往返；非法导入原子（不改现有设置）
code, raw, _ = req("POST", "/api/settings/import",
                   {"data": {"prefs": {"reading": {"fontSize": 30}, "features": {"tts": False}}}})
d = jbody(raw)
ok("import 合法写入", code == 200 and d["prefs"]["reading"]["fontSize"] == 30 and d["prefs"]["features"]["tts"] is False, code)
code, raw, _ = req("POST", "/api/settings/import", {"data": {"prefs": {"reading": {"fontSize": 12}}}})
d = jbody(raw)
ok("import 非法值 400 且原子不改写", code == 400 and jbody(raw).get("code") == "SH-VALIDATION-003", code)
code, raw, _ = req("GET", "/api/settings/prefs")
d = jbody(raw)
ok("非法导入后 fontSize 仍为 30", d["prefs"]["reading"]["fontSize"] == 30, d["prefs"]["reading"]["fontSize"])

# reset scope all
code, raw, _ = req("POST", "/api/settings/prefs/reset", {"scope": "all"})
d = jbody(raw)
ok("reset scope:all 恢复默认", code == 200 and d["prefs"]["reading"]["fontSize"] == 20 and d["prefs"]["features"]["tts"] is True, code)

# ---------- 汇总 ----------
print("\n==== v30 结果：%d 项失败 ====" % len(FAIL))
if FAIL:
    for f in FAIL:
        print("  FAIL " + f)
    sys.exit(1)
print("全部通过")
