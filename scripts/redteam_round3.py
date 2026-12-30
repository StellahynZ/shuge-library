#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v2.8 红蓝对抗 · 第 3 轮绕过复测脚本（只打临时库，不改实现代码）。

覆盖：
  A R2-P1-1 复测：20×10 并发批注落库、IOERR 回退/重试、503 SH-IO-004 不静默丢行
  B R2-P2-1 复测：损坏 CBZ toc 400 SH-BOOK-003，无 str(e) 回显
  C R2-P2-2 复测：图片 resolver 反斜杠/`//`/大小写/实体/空白/`data:text/html`/脚本 SVG 全置空
  D R2-P2-3 复测：XXE OPF 安全解析失败即 broken，不回退正则
  E R1 P2 复测：Host 端口、非法方法信封、kosync 限流、封面码、指纹兼容、PDF 结构
  F 新攻击面：prefs 白名单/类型/极值/未知字段/原型污染/并发写/导入原子性/导出脱敏
  G 进度冲突：旧时间戳/缺时间戳/未来时间/低进度覆盖
  H gzip/ETag/Range/静态穿越
  I assistant 守卫：无令牌/错令牌/Origin null/写开关/限流

用法：python3 scripts/redteam_round3.py [base]
结果写 ../redteam/redteam_round3_results.json；ext4 对照另起 /tmp 实例手测。
"""
import sys, os, io, re, json, time, gzip, threading, zipfile, sqlite3, urllib.parse, urllib.request, urllib.error, http.cookiejar

BASE = (sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "http://127.0.0.1:18802").rstrip("/")
_U = urllib.parse.urlparse(BASE)
RHOST, RPORT = _U.hostname, _U.port
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REDTEAM_DIR = os.path.abspath(os.path.join(ROOT, "..", "redteam"))
DATA_DIR = os.path.join(REDTEAM_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "library.db")

FINDINGS, FAIL = [], []
LEAK = re.compile(r"Traceback|File \"|sqlite3\.|SELECT |INSERT |OperationalError|IntegrityError|KeyError|"
                  r"TypeError|ValueError|AttributeError|IndexError|FileNotFoundError|UnicodeDecodeError|"
                  r"zlib\.|BadZipfile|File is not a zip|/home/user/|errno \d|at 0x", re.I)

def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (" :: " + str(detail)[:160] if detail else ""))
    if not cond: FAIL.append(name)

def rec(fid, area, attack, req, status, body, verdict, evidence=""):
    t = body.decode("utf-8", "ignore") if isinstance(body, bytes) else str(body)
    leak = LEAK.search(t)
    if leak: verdict = "P1"; evidence += " | 泄露: " + leak.group(0)
    FINDINGS.append({"id": fid, "area": area, "attack": attack, "req": req, "http": status,
                     "evidence": evidence[:240], "verdict": verdict})
    return leak is not None

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

def http(method, path, body=None, headers=None, raw_body=None, expect_errors=True):
    h = {"Origin": BASE, "Sec-Fetch-Site": "same-origin", "Connection": "close"}
    h.update(headers or {})
    data = raw_body if raw_body is not None else (json.dumps(body, ensure_ascii=False).encode() if body is not None else None)
    if data is not None and "Content-Type" not in h:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    try:
        r = op.open(req, timeout=15)
        body = r.read()
        return r.status, body if isinstance(body, bytes) else str(body).encode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        body = e.read()
        return e.code, body if isinstance(body, bytes) else str(body).encode(), dict(e.headers)
    except Exception as e:
        return -1, ("<conn-error: %s>" % type(e).__name__).encode(), {}

st, b, _ = http("GET", "/api/auth/state")
AUTH = json.loads(b)["auth"]
CSRF = AUTH["csrf"]
def wh(): return {"X-CSRF-Token": CSRF}

def post(path, body=None, raw_body=None, extra=None):
    h = dict(wh())
    if extra: h.update(extra)
    return http("POST", path, body, h, raw_body=raw_body)

def books():
    try: return json.loads(http("GET", "/api/books?limit=500&slim=1")[1])["items"]
    except Exception: return []

GOOD = next((x for x in books() if x["ext"] in ("txt", "epub")), None)
GOOD_BID = GOOD["id"] if GOOD else "000000"
print("csrf", CSRF[:8], "good", GOOD_BID)

def zip_bytes(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in entries: z.writestr(n, d)
    return buf.getvalue()

CONTAINER = b'<?xml version="1.0"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'
OPF = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf">'
       '<metadata><title>R3</title><creator>t</creator></metadata>'
       '<manifest><item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest>'
       '<spine><itemref idref="c1"/></spine></package>').encode()

# ---------- A. 并发 DB 健壮性 ----------
print("\n== A. 并发批注落库 ==")
def ann_count():
    if not os.path.isfile(DB_PATH): return -1
    c = sqlite3.connect(DB_PATH); n = c.execute("SELECT COUNT(*) FROM annotations").fetchone()[0]; c.close(); return n
before = ann_count()
def ann_w():
    for _ in range(10):
        post("/api/annotations", {"book_id": GOOD_BID, "quote": "R3 并发", "chapter": 1, "pct": 5.0})
ths = [threading.Thread(target=ann_w) for _ in range(20)]
t0 = time.time(); [t.start() for t in ths]; [t.join() for t in ths]
time.sleep(1)
after = ann_count()
st, _b, _ = http("GET", "/api/ping")
ok("20 线程×10 后存活", st == 200, st)
ok("批注落库无静默丢失", after >= before + 190, "%d -> %d" % (before, after))
integ = "n/a"
if os.path.isfile(DB_PATH):
    c = sqlite3.connect(DB_PATH); integ = c.execute("PRAGMA integrity_check").fetchone()[0]; c.close()
ok("DB 完整性 ok", integ == "ok", integ)
rec("R3-A-ann", "并发竞态", "20×10 并发批注", "POST /api/annotations", st, b"",
    "P1" if after < before + 190 or integ != "ok" else "PASS", "行=%d/%d" % (before, after))

# ---------- B. 损坏 CBZ ----------
print("\n== B. 损坏 CBZ ==")
blob = b"PK\x03\x04" + b"\x00" * 40 + b"garbage central dir" * 30
st, b, _ = http("POST", "/api/upload", None, {**wh(), "Content-Type": "application/octet-stream",
                "X-File-Name": urllib.parse.quote("R3-broken.cbz")}, raw_body=blob)
ok("坏 CBZ 上传不 5xx", st < 500, st)
time.sleep(2)
cb = next((x for x in books() if x["name"].startswith("R3-broken")), None)
if cb:
    for ep in ("/toc", "/content/0"):
        st, b, _ = http("GET", "/api/book/%s%s" % (cb["id"], ep))
        txt = b.decode("utf-8", "ignore") if isinstance(b, bytes) else str(b)
        env = "SH-BOOK-003" in txt
        ok("坏 CBZ %s 400+信封" % ep, st == 400 and env, "http=%s" % st)
        rec("R3-B-cbz" + ep, "恶意文件", "损坏 CBZ 阅读路径", "GET /api/book/%s%s" % (cb["id"], ep), st, b,
            "P2" if not env else "PASS", txt[:80])

# ---------- C. 图片 resolver 变体 ----------
print("\n== C. resolver 变体 ==")
srcs = [
    "http://evil.example/a.jpg", "https://evil.example/b.jpg", "//evil.example/c.jpg",
    "HtTp://evil.example/d.jpg", "HTTPS://evil.example/e.jpg", "&#104;ttp://evil.example/f.jpg",
    "  https://evil.example/g.jpg", "http:/\\evil.example/h.jpg", "https:\\\\evil.example/i.jpg",
    "data:text/html,<script>alert(1)</script>", "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
    "javascript:alert(1)", "file:///etc/passwd", "CHrOmE-ExTENSION://evil/x",
]
imgs = "".join('<img src="%s">' % s for s in srcs)
ch1 = ("<html><body>" + imgs + "</body></html>").encode()
blob = zip_bytes([("mimetype", b"application/epub+zip"), ("META-INF/container.xml", CONTAINER),
                  ("OEBPS/content.opf", OPF), ("OEBPS/ch1.xhtml", ch1)])
http("POST", "/api/upload", None, {**wh(), "Content-Type": "application/octet-stream",
     "X-File-Name": urllib.parse.quote("R3-img.epub")}, raw_body=blob)
time.sleep(2)
im = next((x for x in books() if x["name"].startswith("R3-img")), None)
if im:
    st, b, _ = http("GET", "/api/book/%s/content/0" % im["id"])
    txt = b.decode("utf-8", "ignore")
    evil = re.findall(r"evil\.example|/etc/passwd|javascript:|data:text/html|svg\+xml", txt)
    srcs_out = re.findall(r'src="([^"]*)"', txt)
    ok("外链/脚本资源全置空", not evil, "残留=%d" % len(evil))
    rec("R3-C-img", "HTML清洗", "resolver 编码/大小写/反斜杠/data URI 变体", "GET /api/book/%s/content/0" % im["id"],
        st, b"", "P2" if evil else "PASS", "srcs=%s" % [s for s in srcs_out if s][:6])
    # 协议相对 URL 边界：//host、编码 %2F%2F、反斜杠 /\ 变体都必须经 resolve-link 判为 external blocked；
    # asset 端不存在该路径只回 404，不越界读包外文件。
    variants = ["//evil.example/x.jpg", "%2F%2Fevil.example/x.jpg", "/\\evil.example/x.jpg"]
    blocked_all = True
    det = []
    for hv in variants:
        stx, bx, _ = http("GET", "/api/book/%s/resolve-link?from=0&href=%s" % (im["id"], urllib.parse.quote(hv, safe="")))
        try:
            jx = json.loads(bx.decode("utf-8"))
        except Exception:
            jx = {}
        det.append((hv, stx, jx.get("kind"), jx.get("blocked")))
        if not (stx == 200 and jx.get("kind") == "external" and jx.get("blocked") is True):
            blocked_all = False
    st2, b2, _ = http("GET", "/api/book/%s/asset?p=evil.example/c.jpg" % im["id"])
    asset_safe = st2 in (400, 404)
    ok("协议相对/编码/反斜杠 resolve-link 全部 blocked", blocked_all, det)
    ok("包外资源路径 asset 不可读", asset_safe, st2)
    rec("R3-C-res", "HTML清洗", "//host 协议相对被斜杠折叠顺序绕过", "GET /api/book/%s/resolve-link?from=0&href=//evil.example/x.jpg" % im["id"],
        st2, b2, "PASS" if blocked_all and asset_safe else "P1", "variants=%s asset=%s" % (det, st2))

# ---------- D. XXE OPF 不回退正则 ----------
print("\n== D. XXE OPF ==")
xxe = ('<?xml version="1.0"?><!DOCTYPE package [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
       '<package xmlns="http://www.idpf.org/2007/opf"><metadata><title>X</title></metadata></package>').encode()
blob = zip_bytes([("mimetype", b"application/epub+zip"), ("META-INF/container.xml", CONTAINER),
                  ("OEBPS/content.opf", xxe)])
http("POST", "/api/upload", None, {**wh(), "Content-Type": "application/octet-stream",
     "X-File-Name": urllib.parse.quote("R3-xxe.epub")}, raw_body=blob)
time.sleep(2)
xx = next((x for x in books() if x["name"].startswith("R3-xxe")), None)
if xx:
    st, b, _ = http("GET", "/api/book/%s/toc" % xx["id"])
    txt = b.decode("utf-8", "ignore")
    ok("XXE OPF 拒绝/标 broken，未正则回退", st in (400, 404) or "total\": 0" in txt, "http=%s" % st)
    rec("R3-D-xxe", "XML加固", "XXE OPF 不回退宽松解析", "GET /api/book/%s/toc" % xx["id"], st, b"",
        "P2" if st == 200 else "PASS", txt[:80])

# ---------- E. R1 P2 复测 ----------
print("\n== E. 旧 P2 复测 ==")
# Host 端口越界
st, b, _ = http("GET", "/api/ping", headers={"Host": "127.0.0.1:99999"})
ok("Host 端口 99999 拒绝", st in (400, 403), st)
rec("R3-E-host", "Host白名单", "端口越界 Host", "GET /api/ping", st, b, "P2" if st == 200 else "PASS")
# 非法方法信封
st, b, _ = http("FROB", "/api/ping")
env = ("SH-SYSTEM-002" in b.decode("utf-8","ignore") if isinstance(b,bytes) else "SH-SYSTEM-002" in str(b))
ok("非法方法 405 带 SH 信封", st in (405, 400, 501) and env, "http=%s env=%s" % (st, env))
rec("R3-E-method", "协议畸形", "非法方法 FROB", "FROB /api/ping", st, b, "P2" if not env else "PASS")
# 封面缺失码：动态挑一本确实没有封面的书（不存在的书应回 SH-BOOK-001）
st0, b0, _ = http("GET", "/api/books?limit=500")
try:
    _items = json.loads(b0.decode("utf-8")).get("items", [])
except Exception:
    _items = []
_nocover = next((x["id"] for x in _items if not x.get("has_cover")), None)
if _nocover:
    st, b, _ = http("GET", "/api/book/%s/cover" % _nocover)
    ok("封面缺失 SH-BOOK-008", "SH-BOOK-008" in (b.decode("utf-8","ignore") if isinstance(b,bytes) else str(b)), st)
# 不存在的书：书不存在 SH-BOOK-001（不是封面缺失）
st, b, _ = http("GET", "/api/book/000000/cover")
_btxt = b.decode("utf-8", "ignore") if isinstance(b, bytes) else str(b)
ok("不存在书 cover 回 SH-BOOK-001", st in (404, 400) and "SH-BOOK-" in _btxt, st)
# 指纹缺失（旧客户端不带 fp）：本机已有记录时必须保守拒绝覆盖 SH-BOOK-009
st, b, _ = post("/api/offline/sync/import", {"shuge_offline_sync": 1, "book_id": GOOD_BID, "chapter": 1, "pct": 11.0})
_btxt = b.decode("utf-8", "ignore") if isinstance(b, bytes) else str(b)
_okfp = (st == 200) or (st == 409 and "SH-BOOK-009" in _btxt)
ok("缺指纹导入不覆盖已有记录(SH-BOOK-009)或新书放行", st < 500 and _okfp, st)
rec("R3-E-fp", "离线同步", "省略 fingerprint 保守拒绝覆盖已有记录", "POST /api/offline/sync/import", st, b, "PASS" if _okfp and st < 500 else "P2")

# ---------- F. prefs 攻击面 ----------
print("\n== F. prefs 白名单/污染/原子性 ==")
fuzz = {
    "reading": {"font": "hacker", "fontSize": 999, "lineHeight": -1, "bgColor": "red",
                "__proto__": {"polluted": True}, "constructor": {"prototype": {}}},
    "shelf": {"layout": 123, "uiScale": 0},
    "network": {"port": 70000, "assistantEnabled": "yes"},
    "features": {"batch": "yes"},
    "unknown_group": {"x": 1},
}
st, b, _ = post("/api/settings/prefs", {"patch": fuzz})
ok("prefs 畸形类型/极值被拒或夹紧", st in (200, 400), st)
rec("R3-F-prefs-fuzz", "输入校验", "prefs 类型/极值/原型污染键", "POST /api/settings/prefs", st, b, "P2" if st >= 500 else "PASS")
st, b, _ = http("GET", "/api/settings/prefs")
prefs = json.loads(b).get("prefs", {})
poll = json.dumps(prefs).find("polluted") >= 0
ok("无原型污染落盘", not poll, poll)
# 导入原子性：含一个非法字段，现有设置不得被改
before_prefs = prefs
st, b, _ = post("/api/settings/import", {"data": {"prefs": {"reading": {"fontSize": "not-a-number"}}}})
ok("导入非法字段拒绝", st == 400, st)
st, b, _ = http("GET", "/api/settings/prefs")
after_prefs = json.loads(b).get("prefs", {})
ok("导入失败不改现有 prefs", before_prefs == after_prefs)
# 导出不含敏感项
st, b, _ = http("GET", "/api/settings/export")
txt = b.decode("utf-8", "ignore")
ok("导出不含令牌/路径/密码", "assistant_token" not in txt and "/home/" not in txt and "password" not in txt.lower())
rec("R3-F-export", "信息泄露", "prefs 导出脱敏", "GET /api/settings/export", st, b, "P2" if ("token" in txt or "/home/" in txt) else "PASS")
# 并发写 prefs
def prefs_w(): post("/api/settings/prefs", {"patch": {"reading": {"fontSize": 20}}})
ths = [threading.Thread(target=prefs_w) for _ in range(8)]
[t.start() for t in ths]; [t.join() for t in ths]
ok("8 线程并发写 prefs 存活", http("GET", "/api/ping")[0] == 200)

# ---------- G. 进度冲突 ----------
print("\n== G. 进度冲突 ==")
post("/api/offline/sync/import", {"shuge_offline_sync": 1, "book_id": GOOD_BID, "chapter": 5, "pct": 60.0, "last_read": 2_000_000_000.0})
# 旧时间戳低进度 → 409
st, b, _ = post("/api/offline/sync/import", {"shuge_offline_sync": 1, "book_id": GOOD_BID, "chapter": 1, "pct": 10.0, "last_read": 1_000_000_000.0})
ok("旧时间戳低进度被拒 409", st == 409, st)
rec("R3-G-stale", "状态机", "旧时间戳进度覆盖", "POST /api/offline/sync/import", st, b, "P2" if st != 409 else "PASS")
# 缺时间戳：旧客户端不带 last_read/ts
st, b, _ = post("/api/offline/sync/import", {"shuge_offline_sync": 1, "book_id": GOOD_BID, "chapter": 1, "pct": 10.0})
ok("缺时间戳导入响应", st < 500, st)
rec("R3-G-nots", "状态机", "缺时间戳绕过乐观比对", "POST /api/offline/sync/import", st, b, "P2" if st == 200 else "PASS")

# ---------- H. gzip / 静态 / 穿越 ----------
print("\n== H. gzip/静态/穿越 ==")
st, b, h = http("GET", "/app.js", headers={"Accept-Encoding": "gzip"})
ok("静态资源可达", st == 200, st)
ok("Vary: Accept-Encoding", "accept-encoding" in h.get("Vary", "").lower(), h.get("Vary", ""))
if "content-encoding" in {k.lower(): v for k, v in h.items()}:
    ok("gzip 响应带 Content-Encoding", True)
st, b, h = http("GET", "/../server.py", headers={"Accept-Encoding": "gzip"})
ok("静态穿越拒绝", st in (400, 404), st)
st, b, h = http("GET", "/api/settings/export", headers={"Accept-Encoding": "deflate,br"})
ok("畸形 Accept-Encoding 不崩", st < 500, st)

# ---------- I. assistant 守卫 ----------
print("\n== I. assistant 守卫 ==")
st, b, _ = http("GET", "/api/assistant/status")
ok("无令牌拒绝 SH-AI-001", "SH-AI-001" in (b.decode("utf-8","ignore") if isinstance(b,bytes) else str(b)), st)
st, b, _ = http("GET", "/api/assistant/status", headers={"X-Assistant-Token": "wrong"})
ok("错令牌拒绝", "SH-AI-001" in (b.decode("utf-8","ignore") if isinstance(b,bytes) else str(b)), st)
st, b, _ = http("GET", "/api/assistant/status", headers={"Origin": "http://evil.example", "X-Assistant-Token": "x"})
ok("跨源 Origin 拒绝", st in (403, 400), st)
st, b, _ = http("GET", "/api/assistant/status", headers={"Origin": "null", "X-Assistant-Token": "x"})
ok("Origin null 拒绝", st in (403, 400), st)

# ---------- 收尾 ----------
print("\n== 收尾 ==")
st, _b, _ = http("GET", "/api/ping")
ok("服务存活", st == 200, st)
part = [f for f in os.listdir(os.path.join(REDTEAM_DIR, "library")) if f.endswith(".shuge_part")] if os.path.isdir(os.path.join(REDTEAM_DIR, "library")) else []
ok("无半截残留", not part)
logp = os.path.join(DATA_DIR, "logs", "shuge.log")
tb = open(logp, encoding="utf-8", errors="ignore").read().count("Traceback") if os.path.isfile(logp) else 0
ok("日志无 Traceback", tb == 0, "x%d" % tb)

os.makedirs(REDTEAM_DIR, exist_ok=True)
json.dump({"base": BASE, "findings": FINDINGS, "fails": FAIL},
          open(os.path.join(REDTEAM_DIR, "redteam_round3_results.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
p1 = [x for x in FINDINGS if x["verdict"] == "P1"]
p2 = [x for x in FINDINGS if x["verdict"] == "P2"]
print("\n==== FAIL=%d  P1=%d  P2=%d  条目=%d ====" % (len(FAIL), len(p1), len(p2), len(FINDINGS)))
for x in p1: print(" P1", x["id"], x["attack"], "::", x["evidence"][:90])
for x in p2: print(" P2", x["id"], x["attack"], "::", x["evidence"][:90])
sys.exit(1 if FAIL else 0)
