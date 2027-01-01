#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁架构不变量审计：工程本身不存在任何主动/被动连接外网的能力。
扫描 Python / JS / HTML：
  1) 禁止出站网络客户端库与调用（requests/httpx/aiohttp/urllib.request/urlopen/http.client/websocket/ftp/smtp/paramiko/boto3…）
  2) socket 连接只允许显式回环/私网字面量（当前仅 127.0.0.1 自检）
  3) 禁止 URL 导入/代理/转发/遥测/在线更新类 API 路由
  4) 前端禁止外域 URL、WebSocket/EventSource/importScripts/外域 fetch
  5) 禁止宽松 CORS（Access-Control-Allow-Origin）与不安全的 CSP（unsafe-eval、* 通配）
  6) 所有 XML 解析统一走 shuge_safety（拒绝 DOCTYPE/ENTITY，防 XXE）
退出码 0 = 通过
"""
import os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
FAIL = []
def chk(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (" :: " + str(detail) if detail else ""))
    if not cond: FAIL.append(name)

py_files = ["server.py"] + sorted(f for f in os.listdir(".") if f.startswith("shuge_") and f.endswith(".py"))
# 白名单：本机回环 CLI（scripts/shuge_ctl.py）允许使用 http.client / urllib.parse 连接 127.0.0.1，
# 但必须通过下方专门规则校验“只连回环、不引用任何非回环主机”。
CTL_FILE = os.path.join("scripts", "shuge_ctl.py")
BANNED_PY = [
    r"\bimport\s+requests\b", r"\bfrom\s+requests\b", r"\bimport\s+httpx\b", r"\bimport\s+aiohttp\b",
    r"\bimport\s+urllib\.request\b", r"\bfrom\s+urllib\.request\b", r"\bfrom\s+urllib\s+import\s+request\b",
    r"\burllib\.request\b", r"\burlopen\s*\(", r"\burlretrieve\s*\(", r"\bhttp\.client\b", r"\bHTTPSConnection\b",
    r"\bftplib\b", r"\bsmtplib\b", r"\btelnetlib\b", r"\bwebsockets?\b", r"\bparamiko\b", r"\bboto3\b",
    r"\bimport\s+urllib3\b", r"\brequests\.(get|post|put|delete|Session|request)\b",
]
hits = []
for f in py_files:
    src = open(f, encoding="utf-8", errors="ignore").read()
    for pat in BANNED_PY:
        for m in re.finditer(pat, src):
            line = src.count("\n", 0, m.start()) + 1
            hits.append("%s:%d %s" % (f, line, m.group(0)))
chk("Python 无出站网络客户端库/调用（requests/httpx/aiohttp/urllib.request/urlopen…）", not hits, hits[:8])

# 回环 CLI 白名单专项：shuge_ctl.py 只允许 http.client 连接回环，禁止 urllib.request/urlopen 与任何非回环主机
if os.path.isfile(CTL_FILE):
    ctl = open(CTL_FILE, encoding="utf-8", errors="ignore").read()
    ctl_banned = []
    for pat in (r"\bimport\s+requests\b", r"\bimport\s+httpx\b", r"\bimport\s+aiohttp\b",
                r"\burllib\.request\b", r"\burlopen\s*\(", r"\burlretrieve\s*\(",
                r"\bHTTPSConnection\b", r"\bftplib\b", r"\bsmtplib\b", r"\bwebsockets?\b"):
        for m in re.finditer(pat, ctl):
            ctl_banned.append("%d %s" % (ctl.count("\n", 0, m.start()) + 1, m.group(0)))
    chk("回环 CLI 不使用请求库/外联协议（仅 http.client 连回环）", not ctl_banned, ctl_banned[:5])
    # 主机字面量：出现的 IP/主机名必须全部是回环；禁止 http(s):// 外域字面量
    ctl_hosts = re.findall(r"['\"]((?:\d{1,3}\.){3}\d{1,3}|localhost|::1)['\"]", ctl)
    bad_hosts = [h for h in ctl_hosts if h not in ("127.0.0.1", "localhost", "::1")]
    ext_url = re.findall(r"https?://([A-Za-z0-9.\-]+)", ctl)
    ext_url = [h for h in ext_url if h not in ("127.0.0.1", "localhost")]
    chk("回环 CLI 只引用回环地址字面量（127.0.0.1/localhost/::1）", not bad_hosts and not ext_url, (bad_hosts + ext_url)[:5])
    # HTTPConnection 目标必须是回环变量/字面量
    conn_targets = re.findall(r"HTTPConnection\s*\(\s*([^,)]+)", ctl)
    bad_conn = [t.strip() for t in conn_targets if not re.search(r"host|127\.0\.0\.1|localhost|::1", t)]
    chk("回环 CLI 的 HTTPConnection 目标为回环变量", not bad_conn, bad_conn[:5])
else:
    chk("回环 CLI 文件存在（scripts/shuge_ctl.py）", False, "missing")

# socket connect 仅允许显式 loopback/私网字面量
badconn = []
for f in py_files:
    src = open(f, encoding="utf-8", errors="ignore").read()
    for m in re.finditer(r"\.connect\s*\(\s*\(([^)]*)\)", src):
        args = m.group(1)
        if not re.search(r"['\"](127\.0\.0\.1|localhost|::1|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)", args):
            badconn.append("%s: %s" % (f, args[:60]))
    for m in re.finditer(r"create_connection\s*\(\s*\(([^)]*)\)", src):
        args = m.group(1)
        if not re.search(r"['\"](127\.0\.0\.1|localhost|::1|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)", args):
            badconn.append("%s: create_connection(%s)" % (f, args[:60]))
chk("socket 连接仅限显式回环/私网字面量", not badconn, badconn[:5])

# 路由审计
src = open("server.py", encoding="utf-8", errors="ignore").read()
routes = set(re.findall(r'["\'](/api/[a-zA-Z0-9_/\-{}<>]+)["\']', src))
bad_routes = [r for r in routes if re.search(r"(url|proxy|remote|fetch|scrape|webhook|telemetry|report|online|upstream|forward|ssrf|import_url|cover_url|update_url)", r, re.I) and r != "/api/users/update"]
chk("无可被利用做 SSRF/外联的路由（URL 导入/代理/转发/遥测/在线更新）", not bad_routes, bad_routes)
chk("不返回宽松 CORS（无 Access-Control-Allow-Origin）", "Access-Control-Allow-Origin" not in src)

# CSP
m = re.search(r'"Content-Security-Policy",\s*([^)]+)\)', src, re.S)
csp = m.group(1) if m else ""
chk("主页面 CSP：default-src 'self' + connect-src 'self'", "default-src 'self'" in csp and "connect-src 'self'" in csp)
chk("主页面 CSP：无 unsafe-eval、无 * 通配、object-src 'none'、base-uri 'none'", "unsafe-eval" not in csp and "'*'" not in csp and "object-src 'none'" in csp and "base-uri 'none'" in csp, csp[:80])
chk("主页面 CSP：script/style/font/frame/img 均不含外域或通配", all(("script-src 'self'" in csp or "script-src" not in csp) for _ in [0]) and "http:" not in csp and "https:" not in csp and " * " not in csp)

# XML 解析
raw_xml = []
for f in py_files:
    if f == "shuge_safety.py": continue
    s = open(f, encoding="utf-8", errors="ignore").read()
    for pat in (r"ET\.fromstring\s*\(", r"ET\.parse\s*\(", r"ET\.iterparse\s*\(", r"xml\.dom\.minidom", r"lxml"):
        for m in re.finditer(pat, s):
            raw_xml.append("%s:%d %s" % (f, s.count("\n", 0, m.start()) + 1, m.group(0)))
chk("XML 解析统一走 shuge_safety（禁 DOCTYPE/ENTITY，防 XXE）", not raw_xml, raw_xml[:6])

# 前端
fe = ["web/app.js", "web/index.html", "web/i18n.js", "web/shelf3d.js"]
bad_fe = []
for f in fe:
    if not os.path.exists(f): continue
    t = open(f, encoding="utf-8", errors="ignore").read()
    for pat in (r"fetch\s*\(\s*['\"`]https?:", r"new\s+WebSocket\s*\(", r"new\s+EventSource\s*\(", r"importScripts\s*\(",
                r"sendBeacon\s*\(", r"(?:src|href)\s*=\s*['\"]https?:", r"@import\s+url\(\s*['\"]?https?:",
                r"url\(\s*['\"]?https?:"):
        for m in re.finditer(pat, t, re.I):
            bad_fe.append("%s: %s" % (f, m.group(0)[:60]))
    # 外域 http(s) 字面量（允许注释中的 w3.org XML 命名空间）
    for m in re.finditer(r"https?://([A-Za-z0-9.\-]+)", t):
        host = m.group(1).lower()
        if host not in ("www.w3.org", "127.0.0.1", "localhost"):
            bad_fe.append("%s: %s" % (f, m.group(0)[:60]))
chk("前端无外域 URL / 外链资源 / WebSocket / EventSource / 外域 fetch", not bad_fe, bad_fe[:8])

# 内联脚本/外链脚本检查
idx = open("web/index.html", encoding="utf-8", errors="ignore").read()
ext_tags = re.findall(r"<(?:script|link|img|iframe)[^>]+(?:src|href)\s*=\s*['\"]([^'\"]+)['\"]", idx, re.I)
ext_bad = [u for u in ext_tags if re.match(r"^(https?:)?//", u)]
chk("index.html 资源全部同源相对路径（无 CDN/外链字体脚本）", not ext_bad, ext_bad)
chk("index.html 无 <base> 或外域 frame", "<base" not in idx.lower())

print("\n==== 审计结果: %d 项失败 ====" % len(FAIL))
sys.exit(1 if FAIL else 0)
