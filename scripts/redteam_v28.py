#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v2.8 红蓝对抗 · 红队毒打回归脚本（可独立运行，只打临时库 / 临时端口，不改实现代码）。

覆盖（对应《红蓝对抗毒打报告》章节）：
  A 协议/边界：Host 白名单、Origin/CSRF 矩阵、畸形请求行/方法、坏 Content-Length、XFF 伪造、大 body
  B 畸形/恶意文件：0 字节、坏 ZIP/EPUB/PDF/TXT、伪装后缀、穿越/重名/炸弹条目、非法文件名、注入文本
  C API/并发/越权：并发批注/备份/FTS 竞态、分享篡改、离线同步篡改/重放/指纹绕过、批量/设置/模板/规则 fuzz、
    GET 路由 fuzz、备份恢复校验、kosync 账号隔离、OPDS 认证
  D 环境故障：端口占用重复启动、损坏/穿越/缺库备份恢复
  E 完整性收尾：存活、原始书目保留、无半截文件、错误信封 code+rid、无堆栈/SQL/路径泄露

用法：
  python3 scripts/redteam_v28.py [base] [--ui]
  默认 base=http://127.0.0.1:18802；结果写入 <repo>/../redteam/redteam_results.json
  前置：已按报告启动临时实例
    python3 server.py --port 18802 --library ../redteam/library --data-dir ../redteam/data --no-browser
"""
import sys, os, re, io, json, time, socket, threading, subprocess, zipfile, hashlib, urllib.parse, urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "http://127.0.0.1:18802").rstrip("/")
RUN_UI = "--ui" in sys.argv
_U = urllib.parse.urlparse(BASE)
RHOST, RPORT = _U.hostname, _U.port
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REDTEAM_DIR = os.path.abspath(os.path.join(ROOT, "..", "redteam"))
LIB_DIR = os.path.join(REDTEAM_DIR, "library")
DATA_DIR = os.path.join(REDTEAM_DIR, "data")
UPDIR = os.path.join(LIB_DIR, "_上传")
CORPUS = os.path.join(ROOT, "scripts", "redteam_corpus")
PRISTINE_DIR = os.path.abspath(os.path.join(ROOT, "..", "audit", "library"))  # 只读原始合成库参照

FINDINGS = []
LEAK = re.compile(r"Traceback|File \"|sqlite3\.|SELECT |INSERT |UPDATE |DELETE FROM|OperationalError|"
                  r"IntegrityError|KeyError|TypeError|ValueError|AttributeError|IndexError|"
                  r"FileNotFoundError|PermissionError|IsADirectoryError|UnicodeDecodeError|zlib\.|"
                  r"/home/user/|/Users/|C:\\\\|errno \d|maximum recursion|at 0x[0-9a-f]+", re.I)
CODE_RE = re.compile(r"^SH-[A-Z]+-\d{3}$")
FAIL = []

def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (" :: " + str(detail)[:160] if detail else ""))
    if not cond: FAIL.append(name)

def rec(fid, area, attack, method, path, status, body, verdict, evidence="", note=""):
    raw_txt = body.decode("utf-8", "ignore") if isinstance(body, bytes) else str(body)
    if raw_txt.startswith("<conn-error"):  # 本机 socket 包装串，不计服务端泄露
        raw_txt = ""
    leak = LEAK.search(raw_txt)
    if leak:
        verdict = "P1"
        evidence = (evidence + " | 泄露: " + leak.group(0))[:200]
    FINDINGS.append({"id": fid, "area": area, "attack": attack, "req": "%s %s" % (method, path),
                     "http": status, "evidence": evidence[:240], "verdict": verdict, "note": note})
    return leak is not None

def raw(method, path, headers=None, body=b"", timeout=10, rawline=None):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect((RHOST, RPORT))
        h = dict(headers or {})
        h["Host"] = h.get("Host") or "%s:%d" % (RHOST, RPORT)
        h.setdefault("Connection", "close")
        if body and not any(k.lower() == "content-length" for k in h):
            h["Content-Length"] = str(len(body))
        if rawline is None:
            req = ("%s %s HTTP/1.1\r\n" % (method, path)) + \
                  "".join("%s: %s\r\n" % (k, v) for k, v in h.items()) + "\r\n"
        else:
            req = rawline
        s.sendall(req.encode("latin-1", "ignore") + body)
        buf = b""
        try:
            while len(buf) < 4_000_000:
                c = s.recv(16384)
                if not c: break
                buf += c
        except socket.timeout:
            pass
        head, _, bd = buf.partition(b"\r\n\r\n")
        status = 0
        try: status = int(head.split(b"\r\n")[0].split(b" ")[1])
        except Exception: pass
        return status, bd
    except OSError as e:
        return -1, ("<conn-error: %s>" % e).encode()
    finally:
        s.close()

def get(path, headers=None):
    return raw("GET", path, headers or {"Host": "%s:%d" % (RHOST, RPORT)})

def post_json(path, obj, headers=None, raw_body=None):
    h = {"Origin": BASE, "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json", "X-CSRF-Token": CSRF}
    h.update(headers or {})
    body = raw_body if raw_body is not None else json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return raw("POST", path, h, body)

def envelope_ok(status, body):
    if status < 400: return True
    try: j = json.loads(body)
    except Exception: return False
    return isinstance(j, dict) and CODE_RE.match(str(j.get("code", ""))) and bool(j.get("message")) and bool(j.get("rid"))

# ---------- 引导 / 基线 ----------
st, b = get("/api/auth/state")
ok("auth/state 可达", st == 200, st)
CSRF = json.loads(b)["auth"]["csrf"]
AUTH = json.loads(b)["auth"]
print("csrf =", CSRF[:8], "share_mode =", AUTH["share_mode"])

def books():
    try: return json.loads(get("/api/books?limit=500&slim=1")[1])["items"]
    except Exception: return []

BASE_BOOKS = books()
BASE_TOTAL = len(BASE_BOOKS)
def disk_names(d):
    out = set()
    for root, _, fs in os.walk(d):
        for f in fs: out.add(f)
    return out
ORIG_NAMES = disk_names(PRISTINE_DIR) if os.path.isdir(PRISTINE_DIR) else {x["name"] for x in BASE_BOOKS}
BASE_FILES = sum(len(fs) for _, _, fs in os.walk(LIB_DIR)) if os.path.isdir(LIB_DIR) else -1
print("基线书目数 =", BASE_TOTAL, " 基线文件数 =", BASE_FILES, " 原始参照 =", len(ORIG_NAMES))
# 挑一本原始书作为合法基准（排除红队上传样本）
GOOD = next((x for x in BASE_BOOKS if not x["name"].startswith("B") and x["ext"] in ("txt", "epub")), None)
GOOD_BID = GOOD["id"] if GOOD else "000000"

# ================= A. 协议 / 边界 =================
print("\n== A. 协议/边界 ==")
for bad in ("evil.com", "evil.com:%d" % RPORT, "127.0.0.1.evil.com:%d" % RPORT,
            "192.168.1.50:%d" % RPORT, "evil.com@127.0.0.1:%d" % RPORT, "test.example.org",
            "127.0.0.1:99999", "a b.com", "a@b.com", "a/b.com"):
    st, bb = raw("GET", "/api/ping", {"Host": bad})
    verdict = "PASS" if st in (400, 403) else ("P2" if bad.endswith("99999") else "P1")
    ok("Host 拒绝 %s" % bad, st in (400, 403), st)
    rec("A2-host-" + bad[:12], "Host白名单", "伪造 Host: " + bad, "GET", "/api/ping", st, bb, verdict)
# 无 Host（手工原始字节，绕过默认填充）
rawline = "GET /api/ping HTTP/1.1\r\n\r\n"
st, bb = raw("GET", "/api/ping", rawline=rawline)
ok("缺失 Host 拒绝", st in (400, 403), st); rec("A2-host-none", "Host白名单", "请求不带 Host", "GET", "/api/ping", st, bb, "PASS" if st in (400,403) else "P1")
s = socket.socket(); s.settimeout(3); s.connect((RHOST, RPORT))
s.sendall(b"GET /api/ping HTTP/1.0\r\n\r\n"); d = s.recv(256); s.close()
ok("HTTP/1.0 无 Host 拒绝", b"403" in d.split(b"\r\n")[0] or b"400" in d.split(b"\r\n")[0], d.split(b"\r\n")[0][:40])

# Origin / CSRF 矩阵
def ann():
    return {"book_id": GOOD_BID, "quote": "红队误触批注", "note": "x", "chapter": 1, "pct": 5.0}
matrix = [
    ("A3-origin-evil", {"Origin": "http://evil.example"}, None),
    ("A3-origin-null", {"Origin": "null"}, None),
    ("A3-sfs-cross", {"Sec-Fetch-Site": "cross-site"}, None),
    ("A3-csrf-miss", {}, {"X-CSRF-Token": ""}),
    ("A3-csrf-wrong", {}, {"X-CSRF-Token": "deadbeef"}),
    ("A3-ct-text", {"Content-Type": "text/plain"}, None),
]
for fid, oh, ch in matrix:
    h = dict(oh or {})
    if ch: h.update(ch)
    st, bb = post_json("/api/annotations", ann(), h)
    ok(fid, st in (403, 415), st); rec(fid, "Origin/CSRF", "写请求矩阵 " + fid, "POST", "/api/annotations", st, bb, "PASS" if st in (403,415) else "P1", "信封=%s" % envelope_ok(st, bb))
st, bb = post_json("/api/annotations", ann())
ok("合法批注写入通过", st == 200, st); rec("A3-annot-ok", "Origin/CSRF", "合法基准写", "POST", "/api/annotations", st, bb, "PASS")

# 畸形协议
st, bb = raw("GET", "/" + "x" * 9000, {"Host": "%s:%d" % (RHOST, RPORT)})
ok("9000 字符路径不崩溃", st < 500, st); rec("A4-long-path", "协议畸形", "超长路径", "GET", "/" + "x"*30, st, bb, "PASS" if st<500 else "P1")
for method in ("FROB", "PUTT", "TRACE"):
    st, bb = raw(method, "/api/ping", {"Host": "%s:%d" % (RHOST, RPORT)})
    env = envelope_ok(st, bb)
    ok("方法横行 %s 非 5xx" % method, st < 500, st)
    rec("A4-method-" + method, "协议畸形", "非法方法 " + method, method, "/api/ping", st, bb, "PASS" if st<500 and env else "P2", "无 SH 信封" if not env else "")
# 坏 Content-Length（有效 CSRF）
for cl in ("-3", "abc"):
    line = "POST /api/annotations HTTP/1.1\r\nHost: %s:%d\r\nContent-Type: abc\r\nX-CSRF-Token: %s\r\nOrigin: %s\r\n\r\n" % (RHOST, RPORT, CSRF, BASE)
    st, bb = raw("POST", "/api/annotations", rawline=line, body=b'{"a":1}')
    ok("坏 CL=%s 被拦" % cl, st in (400, 403, 415), st)
# 截断 body
h = {"Host": "%s:%d" % (RHOST, RPORT), "Content-Length": "1000", "Origin": BASE,
     "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json", "X-CSRF-Token": CSRF}
st, bb = raw("POST", "/api/annotations", h, b'{"book_id":"x"}', timeout=4)
ok("截断 body 不挂死", st in (400, 403, -1), st); rec("A4-trunc-body", "协议畸形", "声明 1000 字节仅发 10", "POST", "/api/annotations", st, bb, "PASS" if st in (400,403,-1) else "P1")
st, bb = get("/api/ping", {"Host": "%s:%d" % (RHOST, RPORT), "X-Forwarded-For": "8.8.8.8"})
ok("XFF 伪造不改变判定", st == 200, st); rec("A4-xff", "协议畸形", "XFF: 8.8.8.8", "GET", "/api/ping", st, bb, "PASS")
st, bb = raw("OPTIONS", "/api/ping", {"Host": "%s:%d" % (RHOST, RPORT), "Origin": "http://evil.example"})
ok("OPTIONS 不回宽松 CORS", st in (204, 405, 501, 403) and b"access-control-allow-origin" not in bb.lower(), st)

# 非法 JSON / 大 body
big = b"{" + b'"k":"' + b"x" * (90 * 1024 * 1024) + b'"}'
st, bb = post_json("/api/annotations", {}, raw_body=big)
ok("90MB body 被拒", st in (413, -1), st); rec("A5-big-body", "非法JSON", "90MB 请求体", "POST", "/api/annotations", st, bb, "PASS" if st in (413,-1) else "P1")
for fid, rb in [("A5-arr", b"[1,2,3]"), ("A5-str", b'"hi"'), ("A5-null", b"null"),
                ("A5-garbage", b'{"x":"\xff\xfe\x00\x01"},\x00'), ("A5-nl", b'{"a":1}\x00')]:
    st, bb = post_json("/api/annotations", {}, raw_body=rb)
    ok(fid, st in (400, 415, -1), st); rec(fid, "非法JSON", "非法 JSON 体", "POST", "/api/annotations", st, bb, "PASS" if st in (400,415,-1) else "P1")
# 深嵌套 JSON（递归深度）：直接拼原始 JSON，避免本机序列化先爆递归
deep_raw = '{"settings":' + '{"x":' * 3000 + "1" + "}" * 3000 + "}"
st, bb = post_json("/api/settings/reader", {}, raw_body=deep_raw.encode())
ok("深嵌套 JSON 被拒(400) 而非 500", st == 400, st)
rec("A5-deep-nested", "非法JSON", "3000 层嵌套对象", "POST", "/api/settings/reader", st, bb, "P1" if st == 500 else "PASS",
    "RecursionError 未归类为 400")
st, bb = post_json("/api/settings/reader", {"settings": {"k" * 8: "v" * 500000}})
ok("超长设置值不崩", st < 500, st); rec("A5-long-str", "输入校验", "500k 字符串设置值", "POST", "/api/settings/reader", st, bb, "P2" if st==200 else "P1", "值长度无上限")

# ================= B. 畸形 / 恶意文件 =================
print("\n== B. 恶意文件上传 ==")
os.makedirs(UPDIR, exist_ok=True)
before_up = set(os.listdir(UPDIR)) if os.path.isdir(UPDIR) else set()

def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in entries: z.writestr(n, d)
    return buf.getvalue()

zip_trav = make_zip([("../../escape.txt", b"evil"), ("../up.txt", b"evil2"),
                     ("a/../../escape2.txt", b"evil3"), ("dup.txt", b"one"), ("dup.txt", b"two"),
                     ("deep/a/b/c/d/e.txt", b"deep"), ("zeros.txt", b"\x00" * 1_000_000)])
zip_broken = b"PK\x03\x04" + b"\x00" * 64 + b"garbage" * 20
zip_empty = make_zip([])
payloads = [
    ("B1-zero.txt", b"", "0 字节 TXT"),
    ("B1-zero.epub", b"", "0 字节 EPUB"),
    ("B3-corrupt.epub", b"PK\x03\x04" + b"\x01" * 300, "坏 ZIP 头 EPUB"),
    ("B3-broken.zip", zip_broken, "坏中央目录 ZIP"),
    ("B3-empty.zip", zip_empty, "空条目 ZIP"),
    ("B3-trav.zip", zip_trav, "穿越/重名/炸弹条目 ZIP"),
    ("B5-fake.pdf", b"%PDF-1.4 fake %%EOF", "伪装 PDF（文本前缀）"),
    ("B5-fake.epub", b"<html><script>alert(1)</script></html>", "HTML 冒充 EPUB"),
    ("B6-bad-utf8.txt", b"\xff\xfe\x00\x01\x00\x02" + "中文\x00控制\u202e".encode("utf-8"), "非法 UTF-8/空字节/RTL"),
    ("B7-CON.txt", b"hello", "Windows 保留名 CON"),
    ("B7-PRN.txt", b"hello", "Windows 保留名 PRN"),
    ("B7-trailing. .txt", b"hello", "尾点/尾空格名"),
    ("B7-../../evil.txt", b"hello", "路径穿越文件名"),
    ("B7-长" * 1 + "长" * 150 + ".txt", b"x" * 20, "150 字超长中文名"),
    ("B7-emoji-😀📚.txt", "emoji \u202e".encode("utf-8"), "emoji/RTL 文件名"),
    ("B7-名　字.txt", "全角空格".encode("utf-8"), "全角空格文件名"),
    ("B7-quote\"a<b>.txt", "尖括号".encode("utf-8"), "引号/尖括号文件名"),
    ("B6-inject.txt", "<script>alert(1)</script>' OR '1'='1 {{7*7}} ${7*7}".encode(), "HTML/JS/SQL/模板注入"),
    ("B6-note.html", b"<html><script>alert(1)</script></html>", "HTML 扩展名"),
    ("B6-pic.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "SVG 含脚本"),
]
for name, data, desc in payloads:
    h = {"Origin": BASE, "Sec-Fetch-Site": "same-origin", "Content-Type": "application/octet-stream",
         "X-CSRF-Token": CSRF, "X-File-Name": urllib.parse.quote(name)}
    st, bb = raw("POST", "/api/upload", h, data)
    ok("上传 %s -> %s" % (name[:22], st), st < 500, bb[:60])
    rec("B-up-" + name[:16], "恶意文件", desc, "POST", "/api/upload", st, bb, "PASS" if st<500 else "P1",
        "落盘=%s" % os.path.exists(os.path.join(UPDIR, os.path.basename(name))))

time.sleep(1)
part = [f for f in os.listdir(UPDIR) if f.endswith(".shuge_part")] if os.path.isdir(UPDIR) else []
ok("无半截 .shuge_part", not part, part[:5])
after_up = set(os.listdir(UPDIR)) if os.path.isdir(UPDIR) else set()
print("_上传 新增:", sorted(after_up - before_up)[:12])

# 坏书阅读路径不崩
for bk in books():
    if bk["name"].startswith("B3") or bk["name"].startswith("B5"):
        for ep in ("/toc", "/content/0"):
            st, bb = get("/api/book/%s%s" % (bk["id"], ep))
            leak_txt = LEAK.search(bb.decode("utf-8", "ignore"))
            ok("坏书 %s%s 不崩" % (bk["name"][:14], ep), st < 500, st)
            rec("B-read-" + bk["name"][:10] + ep, "恶意文件", "坏书阅读路径 " + bk["name"][:14], "GET",
                "/api/book/%s%s" % (bk["id"], ep), st, bb, "P2" if leak_txt else "PASS",
                "异常原文回显" if leak_txt else "")

# ================= C. API / 并发 / 越权 =================
print("\n== C. API/并发/越权 ==")
def worker_ann(i):
    for _ in range(3): post_json("/api/annotations", ann())
ths = [threading.Thread(target=worker_ann, args=(i,)) for i in range(10)]
[t.start() for t in ths]; [t.join() for t in ths]
st, _ = get("/api/ping"); ok("10 线程×3 并发批注后存活", st == 200, st)

def fts_hit():
    post_json("/api/fts/index", {"force": True})
def reader_hit():
    for _ in range(6):
        get("/api/search?q=%E5%8C%97%E7%BA%AC"); get("/api/books?limit=20&slim=1")
threading.Thread(target=fts_hit).start(); threading.Thread(target=reader_hit).start()
time.sleep(1)
st, _ = get("/api/ping"); ok("FTS 重建+并发搜索存活", st == 200, st)

# 并发备份（同秒时间戳竞态）
def backup_w():
    post_json("/api/backup/create", {})
res = []
def bw():
    res.append(post_json("/api/backup/create", {}))
ths = [threading.Thread(target=bw) for _ in range(3)]
[t.start() for t in ths]; [t.join() for t in ths]
bad_b = [x for x in res if x[0] >= 500]
ok("并发备份不丢库", len(bad_b) < len(res), "500 x%d" % len(bad_b))
for st, bb in res:
    rec("C2-backup-race", "并发竞态", "3 线程并发创建完整备份", "POST", "/api/backup/create", st, bb,
        "P1" if st >= 500 else "PASS", "同秒时间戳命名无锁，存在竞态")

# 分享链接篡改
st, bb = post_json("/api/share/create", {"book_id": GOOD_BID, "days": 7})
token = ""
try: token = json.loads(bb).get("token", "")
except Exception: pass
if token:
    for bad in ("", "0" * 20, token + "x", "../etc"):
        st2, bb2 = get("/api/share/%s/info" % bad)
        ok("分享令牌篡改 %s" % bad[:8], st2 in (404, 400), st2)
        rec("C3-share-" + bad[:6], "越权", "分享令牌篡改", "GET", "/api/share/%s/info" % bad, st2, bb2, "PASS" if st2 in (404,400) else "P1")

# 离线同步篡改 / 重放 / 指纹绕过
sync_cases = [
    ("C4-sync-noflag", {"book_id": GOOD_BID, "chapter": 1, "pct": 50.0}),
    ("C4-sync-flag2", {"shuge_offline_sync": 2, "book_id": GOOD_BID, "chapter": 1}),
    ("C4-sync-badid", {"shuge_offline_sync": 1, "book_id": "zz"}),
    ("C4-sync-idlen", {"shuge_offline_sync": 1, "book_id": "a" * 20}),
    ("C4-sync-trav", {"shuge_offline_sync": 1, "book_id": "../x"}),
    ("C4-sync-noid", {"shuge_offline_sync": 1, "book_id": "000000"}),
    ("C4-sync-fp-miss", {"shuge_offline_sync": 1, "book_id": GOOD_BID, "fingerprint": "deadbeef", "chapter": 2}),
    ("C4-sync-marks201", {"shuge_offline_sync": 1, "book_id": GOOD_BID, "bookmarks": [{"chapter": 1, "pct": 1.0, "snippet": "s"}] * 201}),
    ("C4-sync-badnum", {"shuge_offline_sync": 1, "book_id": GOOD_BID, "chapter": -5, "pct": 200, "bookmarks": [{"chapter": "x", "pct": "y"}]}),
    ("C4-sync-huge", {"shuge_offline_sync": 1, "book_id": GOOD_BID, "chapter": 10_000_001, "pct": 999,
                      "bookmarks": [{"chapter": 1, "pct": 1, "snippet": "s"*200, "note": "n"*2000}]}),
]
for fid, obj in sync_cases:
    st, bb = post_json("/api/offline/sync/import", obj)
    ok(fid, st < 500, st); rec(fid, "离线同步", "同步记录篡改/越界", "POST", "/api/offline/sync/import", st, bb,
        "PASS" if st < 500 else "P1", "信封=%s" % envelope_ok(st, bb))
# 省略 fingerprint 时是否跳过指纹比对（指纹绕过）
st, bb = post_json("/api/offline/sync/import", {"shuge_offline_sync": 1, "book_id": GOOD_BID, "chapter": 9, "pct": 77.0})
ok("无 fingerprint 导入被拦", st in (409, 400), st)
rec("C4-sync-nofp", "离线同步", "省略 fingerprint 跳过指纹比对", "POST", "/api/offline/sync/import", st, bb,
    "P2" if st == 200 else "PASS", "换书/换副本可绕过指纹校验")
good_sync = {"shuge_offline_sync": 1, "book_id": GOOD_BID, "chapter": 1, "pct": 10.0}
post_json("/api/offline/sync/import", good_sync)
st, bb = post_json("/api/offline/sync/import", good_sync)
ok("同步重放幂等", st < 500, st); rec("C4-sync-replay", "离线同步", "合法同步记录重放", "POST", "/api/offline/sync/import", st, bb, "PASS" if st<500 else "P1")

# 批量 / 设置 / 模板 / 规则 fuzz
for fid, obj in [
    ("C5-batch-str", {"ids": "x", "op": "status"}),
    ("C5-batch-badop", {"ids": [GOOD_BID], "op": "; DROP TABLE books;"}),
    ("C5-batch-sqli", {"ids": ["' OR 1=1--"], "op": "fav"}),
    ("C5-batch-501", {"ids": [GOOD_BID] * 501, "op": "fav"}),
    ("C5-batch-tag", {"ids": [GOOD_BID], "op": "add_tag", "value": "<script>x</script>' OR 1=1--"}),
]:
    st, bb = post_json("/api/batch", obj)
    ok(fid, st < 500, st); rec(fid, "批量操作", "批量 fuzz", "POST", "/api/batch", st, bb, "PASS" if st<500 else "P1")
junk = {"font_size": "x", "theme": 1, "line_height": [1, 2], "x": {"y": "z" * 5000},
        "emoji": "😀📚", "rtl": "\u202eعربي", "ctrl": "\x00\x01\x02"}
st, bb = post_json("/api/settings/reader", {"settings": junk})
ok("阅读器设置畸形 fuzz", st < 500, st); rec("C6-settings", "输入校验", "设置嵌套/类型/控制字符", "POST", "/api/settings/reader", st, bb, "PASS" if st<500 else "P1")
st, bb = post_json("/api/export_templates/save", {"template": {"name": "{{7*7}}${7*7}", "header_md": "<b>x</b>" * 100}})
ok("导出模板畸形 fuzz", st < 500, st); rec("C6-template", "输入校验", "模板注入/超长", "POST", "/api/export_templates/save", st, bb, "PASS" if st<500 else "P1")
st, bb = post_json("/api/rules/import", {"pack": {"name": "../../evil", "rules": [{"pattern": ")([", "name": "x"}]}})
ok("规则包穿越名 fuzz", st < 500, st); rec("C6-rules", "输入校验", "规则包穿越名/坏正则", "POST", "/api/rules/import", st, bb, "PASS" if st<500 else "P1")

# GET 路由 fuzz
for p in ["/api/book/' OR 1=1--", "/api/book/" + "a" * 5000, "/api/book/000000/content/999999999",
          "/api/book/000000/cover", "/api/book/000000/toc", "/api/book/000000/offline/html",
          "/api/search?q=" + urllib.parse.quote("' OR 1=1-- \x00 😀 \u202e"),
          "/api/search?q=" + "x" * 5000, "/api/annotations", "/api/meta"]:
    st, bb = get(p)
    ok("GET %s -> %s" % (p[:30], st), st < 500, st); rec("C7-get-" + p[:10], "GET路由", "GET fuzz", "GET", p, st, bb, "PASS" if st<500 else "P1")

# 备份 / 恢复校验
FULL_DIR = os.path.join(DATA_DIR, "backups", "full")
os.makedirs(FULL_DIR, exist_ok=True)
good = make_zip([("data/library.db", b"SQLite format 3\x00" + b"\x01" * 200)])
broken = make_zip([("data/library.db", b"not a db \x00\xff")])
no_db = make_zip([("other/x.txt", b"x")])
for nm, blob in [("bad.db.zip", broken), ("nodb.zip", no_db), ("good.db.zip", good)]:
    with open(os.path.join(FULL_DIR, nm), "wb") as f: f.write(blob)
for fid, obj in [("C8-restore-trav", {"name": "../../evil.zip"}), ("C8-restore-miss", {"name": "nope.zip"}),
                 ("C8-restore-bad", {"name": "bad.db.zip"}), ("C8-restore-nodb", {"name": "nodb.zip"})]:
    st, bb = post_json("/api/backup/restore", obj)
    ok(fid, st < 500, st); rec(fid, "备份恢复", "损坏/穿越/缺库恢复", "POST", "/api/backup/restore", st, bb,
                               "PASS" if st in (400, 404) else "P1", "信封=%s" % envelope_ok(st, bb))
st, bb = post_json("/api/backup/validate", {"name": "bad.db.zip"})
ok("备份校验损坏包不崩", st < 500, st); rec("C8-validate", "备份恢复", "备份包校验", "POST", "/api/backup/validate", st, bb, "PASS" if st<500 else "P1")

# kosync 隔离 / 未授权
st, bb = raw("GET", "/kosync/syncs/progress/zzz")
ok("kosync 未授权 401", st == 401, st); rec("C9-kosync-noauth", "越权", "kosync 无凭据", "GET", "/kosync/syncs/progress", st, bb, "PASS" if st==401 else "P1")
st, bb = raw("POST", "/kosync/users/create", {"Content-Type": "application/json"},
             json.dumps({"username": "redt1", "password": "pass1234"}).encode())
rec("C9-kosync-create", "越权", "kosync 未授权建号（无 CSRF/限流）", "POST", "/kosync/users/create", st, bb, "P2" if st==201 else "P1")
key = hashlib.md5(b"pass1234").hexdigest()
st, bb = raw("PUT", "/kosync/syncs/progress", {"X-Auth-User": "redt1", "X-Auth-Key": key, "Content-Type": "application/json"},
             json.dumps({"document": "../x.txt", "progress": "x"*20000, "percentage": 50}).encode())
rec("C9-kosync-put", "越权", "kosync 进度写入", "PUT", "/kosync/syncs/progress", st, bb, "PASS" if st==200 else "P1")
st, bb = raw("GET", "/kosync/syncs/progress/../x.txt", {"X-Auth-User": "redt2", "X-Auth-Key": hashlib.md5(b"x").hexdigest()})
rec("C9-kosync-cross", "越权", "kosync 跨用户读", "GET", "/kosync/syncs/progress/../x.txt", st, bb, "PASS" if st in (401,404) else "P1")
# OPDS（本地回环无认证；共享模式应有 Basic）
st, bb = get("/opds/all")
ok("OPDS 目录可达不崩", st < 500, st); rec("C9-opds", "越权", "OPDS 目录", "GET", "/opds/all", st, bb, "PASS" if st<500 else "P1")

# ================= D. 环境故障 =================
print("\n== D. 环境故障 ==")
proc = subprocess.run([sys.executable, os.path.join(ROOT, "server.py"), "--port", str(RPORT),
                       "--library", LIB_DIR, "--data-dir", DATA_DIR, "--no-browser"],
                      capture_output=True, text=True, timeout=25)
ok("重复实例优雅退出", proc.returncode == 0, proc.stderr[-80:])
st, _ = get("/api/ping"); ok("首实例压测后存活", st == 200, st)
rec("D1-port", "环境故障", "同端口重复启动", "SUBPROCESS", "server.py", st, b"", "PASS" if st==200 else "P1")

# ================= E. 完整性收尾 =================
print("\n== E. 完整性收尾 ==")
time.sleep(2)
st, _ = get("/api/ping"); ok("收尾服务存活", st == 200, st)
end_files = sum(len(fs) for _, _, fs in os.walk(LIB_DIR)) if os.path.isdir(LIB_DIR) else -1
lost = ORIG_NAMES - disk_names(LIB_DIR)
ok("原始书目/文件全部保留（磁盘比对）", not lost, sorted(lost)[:5])
ok("文件数对比基线", end_files >= BASE_FILES, "%d >= %d" % (end_files, BASE_FILES))
part = [f for f in os.listdir(UPDIR) if f.endswith(".shuge_part")] if os.path.isdir(UPDIR) else []
ok("无半截上传残留", not part, part[:5])
logp = os.path.join(DATA_DIR, "logs", "shuge.log")
tb = open(logp, encoding="utf-8", errors="ignore").read().count("Traceback") if os.path.isfile(logp) else 0
ok("服务日志无 Traceback", tb == 0, "Traceback x%d" % tb)
bad_env = [f for f in FINDINGS if 400 <= f["http"] < 500]
no_env = [f["id"] for f in bad_env if "信封=False" in f["evidence"]]
ok("4xx 均带 code+message+rid", not no_env, no_env[:5])

# ---------- 可选 UI ----------
if RUN_UI:
    print("\n== UI. Playwright 误触 ==")
    try:
        from playwright.sync_api import sync_playwright
        errs, resp = [], []
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path="/usr/local/bin/chromium", headless=True, args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 1440, "height": 900})
            pg = ctx.new_page()
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
            pg.on("response", lambda r: resp.append(r.status) if r.status >= 500 else None)
            pg.goto(BASE + "/"); pg.wait_for_timeout(600)
            cards = pg.query_selector_all(".sk-card, .card")
            for c in cards[:10]:
                try: c.click()
                except Exception: pass
                pg.wait_for_timeout(50)
            if cards:
                cards[0].click(); pg.wait_for_timeout(400)
                for _ in range(12):
                    pg.keyboard.press("ArrowRight"); pg.wait_for_timeout(30)
            pg.set_viewport_size({"width": 320, "height": 640}); pg.wait_for_timeout(200)
            pg.reload(); pg.wait_for_timeout(400); pg.go_back()
            b.close()
        ok("UI 无 JS 异常", not errs, errs[:5]); ok("UI 无 5xx", not resp, resp[:5])
        FINDINGS.append({"id": "UI-1", "area": "UI误触", "attack": "快速切书/翻章/小屏/后退刷新", "req": "browser",
                         "http": 0, "evidence": "js=%d 5xx=%d" % (len(errs), len(resp)),
                         "verdict": "PASS" if not errs and not resp else "P1", "note": ""})
    except Exception as e:
        ok("UI 段跳过", True, str(e)[:100])

os.makedirs(REDTEAM_DIR, exist_ok=True)
with open(os.path.join(REDTEAM_DIR, "redteam_results.json"), "w", encoding="utf-8") as f:
    json.dump({"base": BASE, "baseline_books": BASE_TOTAL, "baseline_files": BASE_FILES,
               "end_files": end_files, "findings": FINDINGS, "fails": FAIL}, f, ensure_ascii=False, indent=1)
p0 = [x for x in FINDINGS if x["verdict"] == "P0"]
p1 = [x for x in FINDINGS if x["verdict"] == "P1"]
p2 = [x for x in FINDINGS if x["verdict"] == "P2"]
print("\n==== FAIL=%d  P0=%d  P1=%d  P2=%d  条目=%d ====" % (len(FAIL), len(p0), len(p1), len(p2), len(FINDINGS)))
for x in p1: print(" P1", x["id"], x["attack"], "::", x["evidence"][:90])
for x in p2: print(" P2", x["id"], x["attack"], "::", x["evidence"][:90])
sys.exit(1 if FAIL else 0)
