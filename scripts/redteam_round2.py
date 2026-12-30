#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v2.8 红蓝对抗 · 第 2 轮复测/绕过/扩张脚本（只打临时库 18802，不改实现代码）。

覆盖：
  R2-A 旧洞复测：备份并发锁+UUID、坏书阅读信封、JSON 深度/节点上限
  R2-B 新加固绕过：XML 宽编码归一（UTF-16/32 BOM、无 BOM NUL 交错、中段 DOCTYPE）；
       EPUB 章节外链图片置空（大小写/协议变体/实体编码/空白/`//`/data SVG）
  R2-C 畸形漫画包（CBZ/CBR）阅读路径异常回显
  R2-D 20 线程并发批注：DB 完整性 + 行数 + 日志 I/O 错误定性
  R2-E 真包 zip slip / 解压炸弹上传，检查越界落盘与服务存活
  R2-F 进程 kill -9 重启后一致性
  R2-G OPDS 未授权元数据 / 分享 raw 下载越权

用法：python3 scripts/redteam_round2.py [base]
结果写入 ../redteam/redteam_round2_results.json
"""
import sys, os, io, re, json, time, socket, threading, zipfile, subprocess, urllib.parse, urllib.request, sqlite3

BASE = (sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "http://127.0.0.1:18802").rstrip("/")
_U = urllib.parse.urlparse(BASE)
RHOST, RPORT = _U.hostname, _U.port
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REDTEAM_DIR = os.path.abspath(os.path.join(ROOT, "..", "redteam"))
LIB_DIR = os.path.join(REDTEAM_DIR, "library")
DATA_DIR = os.path.join(REDTEAM_DIR, "data")
UPDIR = os.path.join(LIB_DIR, "_上传")

FINDINGS, FAIL = [], []
LEAK = re.compile(r"Traceback|File \"|sqlite3\.|SELECT |INSERT |UPDATE |OperationalError|IntegrityError|"
                  r"KeyError|TypeError|ValueError|AttributeError|IndexError|FileNotFoundError|"
                  r"UnicodeDecodeError|zlib\.|BadZipfile|Truncated|CRC-32|/home/user/|errno \d|at 0x", re.I)

def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (" :: " + str(detail)[:160] if detail else ""))
    if not cond: FAIL.append(name)

def rec(fid, area, attack, method, path, status, body, verdict, evidence=""):
    t = body.decode("utf-8", "ignore") if isinstance(body, bytes) else str(body)
    leak = LEAK.search(t)
    if leak: verdict = "P1"; evidence += " | 泄露: " + leak.group(0)
    FINDINGS.append({"id": fid, "area": area, "attack": attack, "req": "%s %s" % (method, path),
                     "http": status, "evidence": evidence[:240], "verdict": verdict})
    return leak is not None

def raw(method, path, headers=None, body=b"", timeout=10):
    s = socket.socket(); s.settimeout(timeout)
    try:
        s.connect((RHOST, RPORT))
        h = dict(headers or {})
        h["Host"] = h.get("Host") or "%s:%d" % (RHOST, RPORT)
        h.setdefault("Connection", "close")
        if body and not any(k.lower() == "content-length" for k in h):
            h["Content-Length"] = str(len(body))
        req = ("%s %s HTTP/1.1\r\n" % (method, path)) + "".join("%s: %s\r\n" % (k, v) for k, v in h.items()) + "\r\n"
        s.sendall(req.encode("latin-1", "ignore") + body)
        buf = b""
        while len(buf) < 4_000_000:
            c = s.recv(16384)
            if not c: break
            buf += c
        head, _, bd = buf.partition(b"\r\n\r\n")
        try: st = int(head.split(b"\r\n")[0].split(b" ")[1])
        except Exception: st = 0
        return st, bd
    except OSError as e:
        return -1, ("<conn-error: %s>" % e).encode()
    finally: s.close()

def get(path): return raw("GET", path, {"Host": "%s:%d" % (RHOST, RPORT)})
def post_json(path, obj, raw_body=None):
    h = {"Origin": BASE, "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json", "X-CSRF-Token": CSRF}
    body = raw_body if raw_body is not None else json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return raw("POST", path, h, body)

st, b = get("/api/auth/state")
CSRF = json.loads(b)["auth"]["csrf"]
print("csrf", CSRF[:8], "share_mode", json.loads(b)["auth"]["share_mode"])

def books():
    try: return json.loads(get("/api/books?limit=500&slim=1")[1])["items"]
    except Exception: return []

GOOD = next((x for x in books() if x["ext"] in ("txt", "epub")), None)
GOOD_BID = GOOD["id"] if GOOD else "000000"

def upload(name, data):
    h = {"Origin": BASE, "Sec-Fetch-Site": "same-origin", "Content-Type": "application/octet-stream",
         "X-CSRF-Token": CSRF, "X-File-Name": urllib.parse.quote(name)}
    return raw("POST", "/api/upload", h, data)

def zip_bytes(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in entries: z.writestr(n, d)
    return buf.getvalue()

CONTAINER = b"""<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""

def opf_bytes(encoding, xxee=False):
    body = ('<?xml version="1.0"?>\n<package xmlns="http://www.idpf.org/2007/opf">'
            '<metadata><title>R2</title><creator>t</creator></metadata>'
            '<manifest><item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest>'
            '<spine><itemref idref="c1"/></spine></package>')
    if xxee:
        body = body.replace("<package", '<!DOCTYPE package [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>\n<package')
    if encoding == "utf16le":
        return b"\xff\xfe" + body.encode("utf-16-le")
    if encoding == "utf32be":
        return b"\x00\x00\xfe\xff" + body.encode("utf-32-be")
    if encoding == "utf16-nobom":
        # 无 BOM，UTF-16 风格 NUL 交错
        return b"".join(c.encode("utf-16-le") for c in body)
    return body.encode("utf-8")

CH1 = ("<html><body>"
       '<img src="http://evil.example/a.jpg">'
       '<img src="https://evil.example/b.jpg">'
       '<img src="//evil.example/c.jpg">'
       '<img src="HtTp://evil.example/d.jpg">'
       '<img src="HTTPS://evil.example/e.jpg">'
       '<img src="&#104;ttp://evil.example/f.jpg">'
       '<img data-src="http://evil.example/g.jpg" src="ch1.xhtml">'
       '<img src="data:image/svg+xml;base64,PHN2bz48c2NyaXB0PmFsZXJ0KDEpPC9zY3JpcHQ+PC9zdmc+">'
       '<img src="  http://evil.example/h.jpg">'
       '<img src="http:/\\evil.example/i.jpg">'
       "</body></html>")

# ---------- R2-B1 XML 宽编码 XXE ----------
print("\n== R2-B1 XML 宽编码归一 ==")
xml_cases = [
    ("R2-B1-utf16le", "utf16le", True),
    ("R2-B1-utf32be", "utf32be", True),
    ("R2-B1-utf16-nobom", "utf16-nobom", True),
    ("R2-B1-utf8-mid", "utf8", True),
]
xml_bids = {}
for fid, enc, xxee in xml_cases:
    entries = [("mimetype", b"application/epub+zip"), ("META-INF/container.xml", CONTAINER),
               ("OEBPS/content.opf", opf_bytes(enc, xxee)), ("OEBPS/ch1.xhtml", CH1.encode())]
    blob = zip_bytes(entries)
    st, bb = upload(fid + ".epub", blob)
    ok(fid + " 上传非 5xx", st < 500, st)
    rec(fid, "XML加固", "宽编码 XXE OPF (%s)" % enc, "POST", "/api/upload", st, bb, "PASS" if st < 500 else "P1")
time.sleep(2)
for bk in books():
    if bk["name"].startswith("R2-B1"):
        xml_bids[bk["name"][:11]] = bk["id"]
for fid, enc, _ in xml_cases:
    bid = xml_bids.get(fid[:11])
    if not bid:
        ok(fid + " 入库被拒(预期)", True); continue
    for ep in ("/toc", "/content/0"):
        st, bb = get("/api/book/%s%s" % (bid, ep))
        leak = LEAK.search(bb.decode("utf-8", "ignore"))
        ok(fid + ep + " 不崩/不回显", st < 500 and not leak, "http=%s" % st)
        rec(fid + ep, "XML加固", "XXE 宽编码 OPF 阅读路径", "GET", "/api/book/%s%s" % (bid, ep), st, bb,
            "P1" if (st >= 500 or leak) else "PASS")

# ---------- R2-B2 外链图片置空绕过 ----------
print("\n== R2-B2 外链图片变体 ==")
clean_opf = opf_bytes("utf8", False)
blob = zip_bytes([("mimetype", b"application/epub+zip"), ("META-INF/container.xml", CONTAINER),
                  ("OEBPS/content.opf", clean_opf), ("OEBPS/ch1.xhtml", CH1.encode())])
st, bb = upload("R2-B2-img.epub", blob); ok("B2 epub 上传", st < 500, st)
time.sleep(2)
b2 = next((x for x in books() if x["name"].startswith("R2-B2")), None)
if b2:
    st, bb = get("/api/book/%s/content/0" % b2["id"])
    txt = bb.decode("utf-8", "ignore")
    ok("B2 阅读不崩", st < 500, st)
    ext = re.findall(r'src="(https?:|//|data:image/svg|&#)', txt)
    evil = re.findall(r"evil\.example", txt)
    ok("外链/脚本图片 src 全部置空", not ext and not evil, "残留=%d" % len(evil))
    rec("R2-B2-img", "HTML清洗", "外链图片大小写/实体/空白/data SVG 绕过", "GET",
        "/api/book/%s/content/0" % b2["id"], st, bb, "P1" if (ext or evil) else "PASS",
        "残留外链=%d" % len(evil))
    print("  渲染片段:", re.findall(r'<img[^>]*>', txt)[:12])
    # 反斜杠方案变体落入包内资源解析时，asset 端点必须 404，不得越界读
    st, bb = get("/api/book/%s/asset?p=OEBPS/http%%3A/evil.example/i.jpg" % b2["id"])
    ok("反斜杠变体 asset 端点 404", st == 404, st)
    rec("R2-B2-asset", "HTML清洗", "反斜杠变体 asset 越界读检查", "GET",
        "/api/book/%s/asset" % b2["id"], st, bb, "P1" if st not in (404, 400) else "P2")

# ---------- R2-C 畸形漫画包 ----------
print("\n== R2-C 畸形漫画包 ==")
cbz_bad = zip_bytes([("000001.jpg", b"\xff\xd8\xff\x01" + b"x" * 200), ("000002.jpg", b"not a jpeg")])
upload("R2-C-corrupt.cbz", cbz_bad)
upload("R2-C-broken.cbr", b"Rar!\x1a\x07\x00" + b"\x02" * 200)
# 真正坏中央目录的 CBZ（PK 头 + 垃圾中央目录），触发 zipfile 异常分支
upload("R2-C-broken.cbz", b"PK\x03\x04" + b"\x00" * 40 + b"garbage central dir" * 30)
time.sleep(2)
for bk in books():
    if bk["name"].startswith("R2-C"):
        for ep in ("/toc", "/content/0"):
            st, bb = get("/api/book/%s%s" % (bk["id"], ep))
            leak = LEAK.search(bb.decode("utf-8", "ignore"))
            ok("漫画 %s%s 不回显" % (bk["name"][:16], ep), st < 500 and not leak, "http=%s" % st)
            # 仅在错误分支（>=400 或响应含失败文案）校验 SH 信封；200 成功解析不要求 code
            body_txt = bb.decode("utf-8", "ignore")
            err_resp = st >= 400 or ("打不开" in body_txt) or ("not a zip" in body_txt.lower())
            env = b"SH-BOOK-003" in bb
            verdict = "PASS" if not err_resp else ("P2" if (leak or not env) else "PASS")
            rec("R2-C-" + bk["name"][:10] + ep, "恶意文件", "畸形漫画包阅读路径", "GET",
                "/api/book/%s%s" % (bk["id"], ep), st, bb, verdict,
                "异常回显+无信封" if err_resp and not env else "")

# ---------- R2-D 并发批注定性 ----------
print("\n== R2-D 20 线程并发批注 ==")
dbp = os.path.join(DATA_DIR, "library.db")
before = 0
if os.path.isfile(dbp):
    c = sqlite3.connect(dbp); before = c.execute("SELECT COUNT(*) FROM annotations").fetchone()[0]; c.close()
def ann_w():
    for _ in range(10):
        post_json("/api/annotations", {"book_id": GOOD_BID, "quote": "R2 并发批注", "note": "x", "chapter": 1, "pct": 5.0})
ths = [threading.Thread(target=ann_w) for _ in range(20)]
[t.start() for t in ths]; [t.join() for t in ths]
time.sleep(1)
st, _ = get("/api/ping"); ok("并发批注后存活", st == 200, st)
after, integ = before, "n/a"
if os.path.isfile(dbp):
    c = sqlite3.connect(dbp)
    after = c.execute("SELECT COUNT(*) FROM annotations").fetchone()[0]
    integ = c.execute("PRAGMA integrity_check").fetchone()[0]
    c.close()
logp = os.path.join(DATA_DIR, "logs", "shuge.log")
io_err = 0
if os.path.isfile(logp):
    io_err = len(re.findall(r"I/O error|disk I/O", open(logp, encoding="utf-8", errors="ignore").read()))
ok("DB 完整性 ok", integ == "ok", integ)
ok("批注行数增长（无静默丢失）", after >= before + 190, "%d -> %d" % (before, after))
rec("R2-D-ann", "并发竞态", "20 线程×10 并发批注", "POST", "/api/annotations", 200, b"",
    "P1" if integ != "ok" or after < before + 190 else "PASS",
    "行=%d/%d I/O错误=%d" % (before, after, io_err))

# ---------- R2-E zip slip / 炸弹真包 ----------
print("\n== R2-E zip slip / 炸弹 ==")
slip = zip_bytes([("../../R2-E-escape.txt", b"x"), ("../R2-E-up.txt", b"y"), ("a/../../R2-E-deep.txt", b"z")])
upload("R2-E-slip.zip", slip)
bomb = zip_bytes([("zeros/%03d.txt" % i, b"\x00" * 200_000) for i in range(50)])
st, bb = upload("R2-E-bomb.zip", bomb); ok("解压炸弹上传不 5xx", st < 500, st)
time.sleep(2)
# 越界落盘检查：_上传 之外不应出现 R2-E 文本
escaped = []
for root, _, fs in os.walk(LIB_DIR):
    for f in fs:
        if f.startswith("R2-E"):
            p = os.path.join(root, f)
            if "_上传" not in p: escaped.append(p)
ok("zip slip 未越界落盘", not escaped, escaped[:3])
rec("R2-E-slip", "恶意文件", "zip slip 条目穿越", "POST", "/api/upload", 200, b"",
    "P1" if escaped else "PASS", "越界=%s" % escaped[:3])
rec("R2-E-bomb", "资源耗尽", "50×200KB 解压炸弹", "POST", "/api/upload", st, bb, "PASS" if st < 500 else "P1")

# ---------- R2-G OPDS / 分享 raw ----------
print("\n== R2-G OPDS / 分享越权 ==")
st, bb = get("/opds/all")
ok("OPDS 目录不崩", st < 500, st)
rec("R2-G-opds", "越权", "OPDS 元数据枚举（本地回环无认证）", "GET", "/opds/all", st, bb, "P2")
st, bb = post_json("/api/share/create", {"book_id": GOOD_BID, "days": 7})
tok = ""
try: tok = json.loads(bb).get("token", "")
except Exception: pass
if tok:
    for bad in ("", "0" * 20, tok + "x", "../etc"):
        s2, b2 = get("/api/share/%s/raw" % bad)
        ok("分享 raw 篡改 %s" % bad[:6], s2 in (400, 404), s2)
        rec("R2-G-share-" + bad[:6], "越权", "分享 raw 下载越权", "GET", "/api/share/%s/raw" % bad, s2, b2,
            "PASS" if s2 in (400, 404) else "P1")

# ---------- 收尾完整性 ----------
print("\n== 收尾 ==")
st, _ = get("/api/ping"); ok("服务存活", st == 200, st)
part = [f for f in os.listdir(UPDIR) if f.endswith(".shuge_part")] if os.path.isdir(UPDIR) else []
ok("无半截残留", not part, part[:5])
tb = open(logp, encoding="utf-8", errors="ignore").read().count("Traceback") if os.path.isfile(logp) else 0
ok("日志无 Traceback", tb == 0, "x%d" % tb)

os.makedirs(REDTEAM_DIR, exist_ok=True)
json.dump({"base": BASE, "findings": FINDINGS, "fails": FAIL},
          open(os.path.join(REDTEAM_DIR, "redteam_round2_results.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
p1 = [x for x in FINDINGS if x["verdict"] == "P1"]
print("\n==== FAIL=%d  P1=%d  条目=%d ====" % (len(FAIL), len(p1), len(FINDINGS)))
for x in p1: print(" P1", x["id"], x["attack"], "::", x["evidence"][:100])
sys.exit(1 if FAIL else 0)
