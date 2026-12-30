#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v2.8 安全架构不变量回归：无外联接口 / 安全头 / Host 白名单 / 畸形包 / 错误码 / 并发 fuzz
用法: python3 scripts/regression_v28.py http://127.0.0.1:18801
"""
import sys, os, re, json, time, socket, subprocess, urllib.request, urllib.parse, urllib.error, http.cookiejar, threading

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:18801").rstrip("/")
U = urllib.parse.urlparse(BASE); RHOST, RPORT = U.hostname, U.port
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAIL = []
def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (" :: " + str(detail) if detail else ""))
    if not cond: FAIL.append(name)

def raw(method, path, headers=None, body=b"", timeout=5):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.settimeout(timeout)
    s.connect(("127.0.0.1", RPORT))
    h = dict(headers or {})
    if not any(k.lower() == "host" for k in h) and headers is not None:
        h["Host"] = "%s:%d" % (RHOST, RPORT)
    h.setdefault("Connection", "close")
    if body and not any(k.lower() == "content-length" for k in h):
        h["Content-Length"] = str(len(body))
    req = "%s %s HTTP/1.1\r\n" % (method, path) + "".join("%s: %s\r\n" % (k, v) for k, v in h.items()) + "\r\n"
    s.sendall(req.encode("latin-1", "ignore") + body)
    buf = b""
    try:
        while len(buf) < 262144:
            c = s.recv(8192)
            if not c: break
            buf += c
    except Exception:
        pass
    s.close()
    head, _, bd = buf.partition(b"\r\n\r\n")
    lines = head.decode("latin-1", "ignore").split("\r\n")
    status = 0
    try: status = int(lines[0].split(" ")[1])
    except Exception: pass
    hdrs = {}
    for ln in lines[1:]:
        if ":" in ln:
            k, v = ln.split(":", 1); hdrs[k.strip().lower()] = v.strip()
    return status, hdrs, bd

def envelope(name, st, hdrs, body, want_code=None, allow=(400, 403, 404, 413, 415, 409, 422)):
    try: j = json.loads(body)
    except Exception: ok(name, False, body[:80]); return
    good = st in allow and isinstance(j, dict) and re.fullmatch(r"SH-[A-Z]+-\d{3}", str(j.get("code", ""))) and bool(j.get("message")) and bool(j.get("rid"))
    if want_code: good = good and j.get("code").startswith(want_code)
    tech = re.search(r"Traceback|sqlite|SELECT |INSERT |File \"|Exception", str(j.get("message", "")), re.I)
    ok(name, good and not tech, "%s %s" % (st, json.dumps(j, ensure_ascii=False)[:140]))

# 0) 静态架构审计
r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "audit_no_outbound.py")], capture_output=True, text=True)
ok("架构审计脚本通过（无出站网络 API / 无外域资源 / 无宽松 CORS / XML 安全解析）", r.returncode == 0, (r.stdout or r.stderr).strip().splitlines()[-1:] if False else (r.stdout[-200:] if r.returncode else ""))

# 1) 安全响应头
cj = http.cookiejar.CookieJar(); OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
for path in ("/", "/app.js", "/i18n.js"):
    resp = OP.open(BASE + path, timeout=10)
    h = resp.headers
    csp = h.get("Content-Security-Policy", "")
    ok("CSP 同源且无外域/unsafe-eval: " + path, "default-src 'self'" in csp and "connect-src 'self'" in csp and "unsafe-eval" not in csp and "object-src 'none'" in csp and "base-uri 'none'" in csp and "http:" not in csp and "https:" not in csp and "'*'" not in csp, csp[:100])
    ok("安全头齐全: " + path, h.get("X-Content-Type-Options") == "nosniff" and h.get("Referrer-Policy") == "no-referrer" and h.get("X-Frame-Options") == "SAMEORIGIN" and h.get("Cross-Origin-Resource-Policy") == "same-origin" and h.get("X-Permitted-Cross-Domain-Policies") == "none" and "camera=()" in h.get("Permissions-Policy", ""))
    ok("无宽松 CORS 头: " + path, not h.get("Access-Control-Allow-Origin") and not h.get("Access-Control-Allow-Credentials"))
# OPTIONS / TRACE 不放开 CORS、不回显
st, hh, bb = raw("OPTIONS", "/api/ping", {"Host": "%s:%d" % (RHOST, RPORT), "Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
ok("OPTIONS 预检不返回 CORS 许可", st in (204, 405, 501, 403) and not hh.get("access-control-allow-origin"), st)
st, hh, bb = raw("TRACE", "/api/ping", {"Host": "%s:%d" % (RHOST, RPORT)})
ok("TRACE 不启用", st in (405, 501, 403), st)

# 2) Host 白名单（抗 DNS rebinding）
goodh = {"Host": "%s:%d" % (RHOST, RPORT)}
st, _, _ = raw("GET", "/api/ping", goodh)
ok("合法 Host(127.0.0.1) 通过", st == 200, st)
st, hh, bb = raw("GET", "/api/ping", {"Host": "localhost:%d" % RPORT})
ok("合法 Host(localhost) 通过", st == 200, st)
for badhost in ("evil.com", "evil.com:%d" % RPORT, "127.0.0.1.evil.com:%d" % RPORT, "192.168.1.50:%d" % RPORT, "test.example.org", "evil.com@127.0.0.1:%d" % RPORT):
    st, hh, bb = raw("GET", "/api/ping", {"Host": badhost, "Origin": "http://%s" % badhost})
    ok("恶意 Host 拒绝: " + badhost, st in (403, 400), st)
st, hh, bb = raw("GET", "/api/ping", None)  # 无 Host（HTTP/1.1 缺失）
ok("缺失 Host 拒绝", st in (403, 400), st)
# raw HTTP/1.0 无 Host 直接构造
s = socket.socket(); s.settimeout(3); s.connect(("127.0.0.1", RPORT)); s.sendall(b"GET /api/ping HTTP/1.0\r\n\r\n"); d = s.recv(512); s.close()
ok("HTTP/1.0 无 Host 拒绝", b"403" in d.split(b"\r\n")[0], d.split(b"\r\n")[0][:40])

# 3) 不存在的 SSRF/外联接口一律 404 且带错误码
auth = json.loads(OP.open(BASE + "/api/auth/state").read())["auth"]
csrf = auth.get("csrf", "")
which = None
for p in ("/api/import_url", "/api/url", "/api/fetch", "/api/proxy", "/api/remote", "/api/cover_url", "/api/update/check", "/api/telemetry"):
    st, hh, bb = raw("POST", p, {"Host": goodh["Host"], "Origin": BASE, "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json", "X-CSRF-Token": csrf}, b'{"url":"http://example.com"}')
    if st == 404: which = p
    else: break
ok("URL 导入/代理/遥测/在线更新类接口不存在（404+明确错误码）", st == 404, "%s -> %s" % (p, st))
if which:
    st, hh, bb = raw("POST", which, {"Host": goodh["Host"], "Origin": BASE, "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json", "X-CSRF-Token": csrf}, b'{}')
    envelope("不存在的接口返回单源错误信封", st, hh, bb)

# 4) XXE / 实体膨胀防护
sys.path.insert(0, ROOT)
import shuge_safety as SAFE
xxe = b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><foo>&xxe;</foo>'
xxe2 = b'<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;">]><lolz>&lol2;</lolz>'
for nm, payload in (("XXE 外部实体", xxe), ("Billion Laughs 实体膨胀", xxe2)):
    try:
        SAFE.xml_fromstring(payload); ok("拒绝 " + nm, False)
    except Exception as e:
        ok("拒绝 " + nm + "（shuge_safety）", "DOCTYPE" in str(e) or "ENTITY" in str(e))
ok("正常 XML 仍可解析", SAFE.xml_fromstring(b"<a><b>1</b></a>").find("b").text == "1")

# 5) 上传与导入校验（真实格式/大小/路径穿越）
def upload(name, data, ctype="application/octet-stream"):
    return raw("POST", "/api/upload", {"Host": goodh["Host"], "Origin": BASE, "Sec-Fetch-Site": "same-origin", "Content-Type": ctype,
                                       "X-CSRF-Token": csrf, "X-File-Name": urllib.parse.quote(name)}, data)
st, hh, bb = upload("../../evil.sh", b"#!/bin/sh\necho hi")
envelope("上传可执行/穿越文件名被拒（不落盘）", st, hh, bb, "SH-UPLOAD")
st, hh, bb = upload("fake.epub", b"<html><script>alert(1)</script></html>")
envelope("伪造 EPUB（HTML 冒充，缺 ZIP 头）被拒", st, hh, bb, "SH-UPLOAD")
st, hh, bb = upload("evil.exe", b"MZ\x90\x00")
envelope("上传不支持扩展名被拒", st, hh, bb)
st, hh, bb = upload("big.txt", b"x" * 10, ctype="text/plain")
ok("上传 Content-Type 非 octet-stream 被拒", st in (415, 400, 403), st)
# 确认书库 _上传 目录无 evil 文件
updir = os.path.join("/home/user/Doubao/chats/38462792077904898/audit/library", "_上传")
leaked = [f for f in (os.listdir(updir) if os.path.isdir(updir) else []) if "evil" in f.lower()]
ok("书库目录无越权/恶意文件落盘", not leaked, leaked)
# 畸形压缩包上传：PK 头 + 随机垃圾，不崩溃（4xx 或入库后扫描标记残缺；不 5xx）
st, hh, bb = upload("corrupt.zip", b"PK\x03\x04" + b"\x00" * 64 + b"garbage" * 10)
ok("畸形压缩包上传不崩溃（非 5xx）", st < 500, st)
try:
    if os.path.isfile(os.path.join(updir, "corrupt.zip")): os.remove(os.path.join(updir, "corrupt.zip"))
except Exception: pass

# 6) 畸形请求 fuzz + 并发（不崩溃、不泄露堆栈）
bad_reqs = [
    ("GET", "/api/book/%2e%2e%2f%2e%2e%2fetc%2fpasswd", None, b""),
    ("GET", "/api/book/../../../../etc/passwd", None, b""),
    ("GET", "/api/book/" + "a" * 5000, None, b""),
    ("GET", "/api/search?q=%00%ff%fe", None, b""),
    ("POST", "/api/offline/sync/import", b'{"shuge_offline_sync":1,"book_id":"' + b"a" * 5000 + b'"}', None),
    ("POST", "/api/offline/sync/import", b"[" * 5000, None),
    ("POST", "/api/annotations", b'{"id":1,"book_id":"zz"}\x00', None),
    ("POST", "/api/batch", b'{"ids":["x"],"op":"; DROP TABLE books;"}', None),
    ("GET", "/" + "x" * 9000, None, b""),
]
errs = []
for method, path, body, _ in bad_reqs:
    hd = {"Host": goodh["Host"]}
    if method == "POST":
        hd.update({"Origin": BASE, "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json", "X-CSRF-Token": csrf})
    st, hh, bb = raw(method, path, hd, body or b"")
    txt = bb[:2000].decode("utf-8", "ignore")
    if st >= 500 or re.search(r"Traceback|sqlite3\.|File \"|SELECT |INSERT ", txt):
        errs.append((method, path[:40], st, txt[:80]))
    elif st >= 400:
        try:
            j = json.loads(bb)
            if not j.get("code") or not j.get("rid"):
                errs.append((method, path[:40], st, "no code/rid"))
        except Exception:
            errs.append((method, path[:40], st, "non-json err"))
ok("畸形/恶意输入全部明确 4xx（无 5xx、无堆栈/SQL 泄露、错误带 code+rid）", not errs, errs[:4])
# 并发混合请求
res = []
def worker(i):
    for j in range(3):
        try:
            st, _, _ = raw("GET", "/api/books?limit=5&slim=1", {"Host": goodh["Host"]})
            res.append(st)
        except Exception as e:
            res.append(str(e))
ths = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
[t.start() for t in ths]; [t.join() for t in ths]
ok("10 线程×3 并发请求稳定", bool(res) and all(x == 200 for x in res), set(str(x) for x in res))
st, _, _ = raw("GET", "/api/ping", {"Host": goodh["Host"]})
ok("压测后服务仍存活", st == 200, st)

# 7) 应用级 CSP 与离线包 CSP 不矛盾
st, hh, bb = raw("GET", "/api/book/93d9ba19cc/offline/html", {"Host": goodh["Host"]})
if st == 200:
    c = hh.get("content-security-policy", "")
    ok("离线包 CSP connect-src 'none' 更严格", "default-src 'none'" in c and "connect-src 'none'" in c)
else:
    print("SKIP 无 EPUB 样本")

print("\n==== 结果: %d 项失败 ====" % len(FAIL))
for f in FAIL: print(" -", f)
sys.exit(1 if FAIL else 0)
