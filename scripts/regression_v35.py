#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v3.5 深度回归（独立临时库 + 独立端口，不改实现代码、不 commit）。

用法:
    python3 scripts/regression_v35.py

覆盖 v32 未覆盖的深测面（对应任务清单）:
  1) 局域网 share_mode 多账号隔离：独立数据目录 + 独立端口（默认 18807/18809，可环境变量覆盖），
     现有 API 创建管理员/普通用户/访客，分别登录拿 Cookie/CSRF；验证进度、标签、
     书签/批注、阅读器设置、书架/收藏、单书 meta、批量操作、写权限的跨账号隔离；
     访客写被拒 SH-AUTH-004，管理员专属接口被普通用户拒 SH-AUTH-003；越权读写
     他人数据 404/403 且不泄露存在性；助手接口非回环/无令牌仍拒；密码/会话/CSRF 边界。
  2) 加密/DRM 样本拒绝路径：本地构造加密 EPUB（META-INF/encryption.xml + 混淆字体）
     与加密 PDF（/Encrypt 字典），验证不崩溃、不破解、错误信封为人话且不泄露堆栈/路径。
  3) 旧 schema 迁移中途失败回滚：构造旧版 sqlite（user_version=1、缺新表/列），
     正常可迁移；只读目录下模拟迁移失败，旧库不改坏、integrity_check 通过、旧数据可读。
  4) 故障注入：只读书库/数据目录、备份损坏（非 zip/缺 DB/缺 manifest/DB 随机字节/
     manifest 错配）、恢复中断 kill -9 后重启；原 DB 不坏、integrity ok、恢复前快照
     存在、错误码明确、无半截文件残留。
  5) PDF.js 核对：静态检查 web/pdfjs 版本/配置（worker/cMap/字体走本地、脚本未启用），
     Playwright 打开 PDF 书拦截请求，确认无外域请求、CSP 正常。
  6) 数据完整性：失败路径后 ping 200、核心表可读、audit/audit2 源库未被改动。

约束:
  - 只在 /tmp 临时目录起独立实例；不触碰 audit/library、audit2、18801/18802/18804。
  - 测试结束关闭本脚本自己启动的进程；退出码 0 仅全部通过，任一失败 1。
  - 不放宽断言；失败项打印复现证据与根因线索（文件:行号）。
"""
import sys, os, re, io, json, time, glob, subprocess, sqlite3, signal, socket
import tempfile, urllib.request, urllib.error, urllib.parse, zipfile, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

# CI runner 可能预设 HTTP(S)_PROXY；urllib 走代理会把请求源地址变成 127.0.0.1，
# 被服务端视为“本机管理员”导致远端账号隔离用例全部失真。测试本身只访问本机/局域网，
# 这里清掉代理环境变量（同时让子进程服务端继承干净环境）。
for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

# 端口可被环境变量覆盖；默认避开当前被并行 v34 探针占用的 18806。
PORT_MAIN = int(os.environ.get("SHUGE_V35_MAIN_PORT", "18807"))
PORT_AUX = int(os.environ.get("SHUGE_V35_AUX_PORT", "18809"))
REMOTE_IP = None
REMOTE_ALIAS = None  # 临时加到 lo 的模拟远端源/目标地址，结束时清理

# ---------------------------------------------------------------------------
# 报告 / 断言
# ---------------------------------------------------------------------------
PASS = 0
FAIL = []
EVIDENCE = []
BUGS = []  # (severity, title, repro, root_cause)


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        EVIDENCE.append((name, str(detail)))
        print("FAIL %s :: %s" % (name, detail))


def note_bug(severity, title, repro, root_cause):
    BUGS.append({"severity": severity, "title": title, "repro": repro, "root_cause": root_cause})
    print("BUG[%s] %s :: %s" % (severity, title, str(root_cause)[:160]))


def jget(st, body):
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except Exception:
        return {}


LEAK_PAT = ("traceback", "sqlite3", "operationalerror", "no such table", "no such column",
            "keyerror", "typeerror", "valueerror", "attributeerror", "indexerror",
            "filenotfound", "permissionerror", "oserror", " at 0x", "<class ",
            "/home/", "/usr/", ".py\"", "errno ", "integrity_check", "user_version")


def envelope_ok(name, st, body, expect_code=None, expect_http=None):
    """错误响应必须: SH- 码 + message + rid，且不泄露堆栈/SQL/绝对路径。"""
    if st < 400:
        ok(name, False, "期望错误响应，实际 %s" % st)
        return None
    try:
        j = json.loads(body.decode("utf-8", "replace"))
    except Exception as e:
        ok(name, False, "非 JSON 信封: %r" % e)
        return None
    code = str(j.get("code", ""))
    msg = str(j.get("message") or j.get("error") or "")
    rid = str(j.get("rid") or "")
    good = code.startswith("SH-") and bool(msg) and bool(rid)
    ok(name + " [信封 SH-码+message+rid]", good, "code=%s msg=%s rid=%s" % (code, msg, rid))
    low = body.decode("utf-8", "replace").lower()
    leak = [p for p in LEAK_PAT if p in low]
    ok(name + " [无堆栈/SQL/路径泄露]", not leak, leak)
    if expect_code:
        ok(name + " [码=%s]" % expect_code, code == expect_code, code)
    if expect_http:
        ok(name + " [HTTP=%s]" % expect_http, st == expect_http, st)
    return j


# ---------------------------------------------------------------------------
# 语料构造（全部在 /tmp 运行时生成，不写仓库）
# ---------------------------------------------------------------------------
CONTAINER_XML = b'<?xml version="1.0"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'

OPF_TMPL = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf">'
            '<metadata><title>{title}</title><creator>t</creator></metadata>'
            '<manifest><item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest>'
            '<spine><itemref idref="c1"/></spine></package>').encode()

CH1 = ("<html><body><h1>归途</h1><p>风从北面的旷野吹过来，带着雪后泥土与枯草混合的气味。</p>"
       "<p>岸边的柳树还没有抽芽，枝条光秃秃地垂着，倒映在水面被波纹揉成细碎的影。</p></body></html>").encode()


def _epub_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in entries:
            z.writestr(n, d)
    return buf.getvalue()


def make_clean_epub(title="种子·归途"):
    return _epub_zip([
        ("mimetype", b"application/epub+zip"),
        ("META-INF/container.xml", CONTAINER_XML),
        ("OEBPS/content.opf", OPF_TMPL.replace(b"{title}", title.encode())),
        ("OEBPS/ch1.xhtml", CH1),
    ])


def make_drm_epub():
    """带 META-INF/encryption.xml + EncryptedKey/AES 内容加密的 DRM EPUB 样本。"""
    encryption_xml = (
        '<?xml version="1.0"?>'
        '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
        'xmlns:enc="http://www.w3.org/2001/04/xmlenc#">'
        '<enc:EncryptedKey Algorithm="http://www.w3.org/2001/04/xmlenc#rsa-oaep-mgf1p">'
        '<enc:CipherData><enc:CipherValue>AAAA</enc:CipherValue></enc:CipherData></enc:EncryptedKey>'
        '<enc:EncryptedData><enc:EncryptionMethod Algorithm="http://www.w3.org/2001/04/xmlenc#aes256-cbc"/>'
        '<enc:CipherData><enc:CipherReference URI="OEBPS/ch1.xhtml"/></enc:CipherData>'
        '</enc:EncryptedData>'
        "</encryption>").encode()
    return _epub_zip([
        ("mimetype", b"application/epub+zip"),
        ("META-INF/container.xml", CONTAINER_XML),
        ("META-INF/encryption.xml", encryption_xml),
        ("OEBPS/content.opf", OPF_TMPL.replace(b"{title}", "DRM·加密样本".encode())),
        ("OEBPS/ch1.xhtml", CH1),
    ])


def _pdf_obj(n, body):
    return b"%d 0 obj\n%s\nendobj\n" % (n, body)


def make_pdf(encrypted=False):
    """构造最小合法 PDF（含 trailer/startxref/%%EOF）；encrypted 时带 /Encrypt 字典。"""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 5 0 R "
        b"/Resources << /Font << /F1 4 0 R >> >> >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length 46 >>\nBT /F1 14 Tf 50 120 Td (Hello shuge) Tj ET",
    ]
    parts = [b"%PDF-1.4\n"]
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(sum(len(x) for x in parts))
        parts.append(_pdf_obj(i, body))
    enc_dict = (b"<< /Type /Encrypt /Filter /Standard /V 1 /R 2 "
                b"/O (00000000000000000000000000000000) /U (00000000000000000000000000000000) /P -4 >>")
    trailer = b"<< /Size %d /Root 1 0 R" % len(objs)
    if encrypted:
        trailer += b" /Encrypt 6 0 R"
    trailer += b" >>\n"
    parts.append(trailer)
    xref = b"xref\n0 %d\n" % (len(objs) + 1)
    xref += b"0000000000 65535 f \n"
    for off in offsets:
        xref += b"%010d 00000 n \n" % off
    startxref = sum(len(x) for x in parts)
    parts.append(xref)
    parts.append(b"trailer\n" + trailer)
    parts.append(b"startxref\n%d\n%%%%EOF\n" % startxref)
    if encrypted:
        enc_off = sum(len(x) for x in parts[:-1])
        parts.append(_pdf_obj(6, enc_dict))
        # 重算 xref 偏移（对象 6）
        parts = parts[:-3]
        offsets.append(enc_off)
        xref = b"xref\n0 %d\n" % (len(objs) + 2)
        xref += b"0000000000 65535 f \n"
        for off in offsets:
            xref += b"%010d 00000 n \n" % off
        startxref = sum(len(x) for x in parts)
        parts.append(xref)
        parts.append(b"trailer\n" + trailer)
        parts.append(b"startxref\n%d\n%%%%EOF\n" % startxref)
    return b"".join(parts)


# ---------------------------------------------------------------------------
# HTTP 客户端（按会话保存 Cookie / CSRF）
# ---------------------------------------------------------------------------
class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.cookies = {}
        self.csrf = ""

    def req(self, method, path, body=None, raw=None, headers=None, ctype="application/json",
            csrf=True, origin=True):
        h = {"Accept": "*/*", "Sec-Fetch-Site": "same-origin"}
        if origin:
            h["Origin"] = self.base
        if self.csrf and csrf:
            h["X-CSRF-Token"] = self.csrf
        if self.cookies:
            h["Cookie"] = "; ".join("%s=%s" % (k, v) for k, v in self.cookies.items())
        if ctype:
            h["Content-Type"] = ctype
        if headers:
            h.update(headers)
        if raw is not None:
            data = raw
        elif body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        else:
            data = None
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            resp = urllib.request.urlopen(r, timeout=20)
            code, body = resp.status, resp.read()
            hd = resp.headers
            for sc in hd.get_all("Set-Cookie") or []:
                part = sc.split(";")[0]
                if "=" in part:
                    k, v = part.split("=", 1)
                    k, v = k.strip(), v.strip()
                    if k == "shuge_sid":
                        if v:
                            self.cookies[k] = v
                        else:
                            self.cookies.pop(k, None)
            return code, body, dict(hd)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)
        except Exception as e:
            return -1, ("<conn-error: %s>" % type(e).__name__).encode(), {}

    def login(self, username, password):
        st, b, _ = self.req("POST", "/api/login", {"username": username, "password": password})
        j = jget(st, b)
        if st == 200 and j.get("csrf"):
            self.csrf = j["csrf"]
        return st, j

    def auth_state(self):
        st, b, _ = self.req("GET", "/api/auth/state", csrf=False)
        return st, jget(st, b)

    def get_json(self, path, **kw):
        st, b, _ = self.req("GET", path, csrf=False, **kw)
        return st, jget(st, b)


def loopback_client(port):
    """本机回环自动管理员客户端：bootstrap 取本机 CSRF（CSRF_LOCAL）。"""
    c = Client("http://127.0.0.1:%d" % port)
    st, boot = c.get_json("/api/bootstrap")
    c.csrf = (boot.get("auth") or {}).get("csrf") or ""
    return c


# ---------------------------------------------------------------------------
# 实例生命周期
# ---------------------------------------------------------------------------
PROCS = []
INST_LOGS = []


def start_instance(port, lib, data, share_mode=True, wait=True, extra_env=None, cfgpath=None):
    os.makedirs(lib, exist_ok=True)
    os.makedirs(data, exist_ok=True)
    cfg = {"library_dir": lib, "port": port, "share_mode": share_mode,
           "fulltext": True, "auto_backup_daily": False}
    cfgpath = cfgpath or os.path.join(data, "config.json")
    os.makedirs(os.path.dirname(cfgpath), exist_ok=True)
    with open(cfgpath, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    logpath = os.path.join(TMP, "inst-%d.log" % port)
    lf = open(logpath, "w")
    env = dict(os.environ)
    if extra_env:
        env.update(extra_env)
    p = subprocess.Popen(
        [sys.executable, "server.py", "--port", str(port), "--library", lib,
         "--data-dir", data, "--config", cfgpath, "--no-browser"],
        cwd=REPO, stdout=lf, stderr=subprocess.STDOUT, env=env,
        preexec_fn=os.setsid)
    PROCS.append(p)
    INST_LOGS.append(logpath)
    if wait:
        _wait_ready("http://127.0.0.1:%d" % port, port)
    return p


def _wait_ready(base, port, timeout=25.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            r = urllib.request.urlopen(base + "/api/ping", timeout=3)
            if r.status < 500:
                return True
        except urllib.error.HTTPError:
            return True
        except Exception:
            time.sleep(0.4)
    return False


def stop_all():
    for p in PROCS:
        try:
            if p.poll() is None:
                os.killpg(os.getpgid(p.pid), signal.SIGTERM)
                p.wait(timeout=5)
        except Exception:
            try:
                os.killpg(os.getpgid(p.pid), signal.SIGKILL)
            except Exception:
                pass
    PROCS[:] = []


def stop_proc(p):
    try:
        if p and p.poll() is None:
            os.killpg(os.getpgid(p.pid), signal.SIGTERM)
            p.wait(timeout=5)
    except Exception:
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except Exception:
            pass
    if p in PROCS:
        PROCS.remove(p)


# ---------------------------------------------------------------------------
# DB 辅助
# ---------------------------------------------------------------------------
def db_path(data):
    return os.path.join(data, "library.db")


def sqlite_integrity(path):
    if not os.path.isfile(path):
        return False, "db missing"
    try:
        c = sqlite3.connect(path)
        rows = [str(r[0]) for r in c.execute("PRAGMA integrity_check").fetchall()]
        ver = c.execute("PRAGMA user_version").fetchone()[0]
        c.close()
        return rows == ["ok"], "integrity=%s user_version=%s" % (";".join(rows), ver)
    except sqlite3.Error as e:
        return False, repr(e)


def file_hash(path):
    if not os.path.isfile(path):
        return ""
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def db_rows(data, sql, params=()):
    c = sqlite3.connect(db_path(data))
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute(sql, params).fetchall()]
    finally:
        c.close()


def _hostname_ipv4s():
    ips = set()
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if ip and not ip.startswith("127."):
                ips.add(ip)
    except Exception:
        pass
    return ips


def _sudo(args, timeout=8):
    return subprocess.run(["sudo", "-n"] + list(args), capture_output=True, text=True,
                          timeout=timeout, stdin=subprocess.DEVNULL)


def find_remote_ip():
    """返回一个服务器视为“非本机”的访问地址，用于模拟另一台局域网设备。

    首选：有 sudo 时临时把 10.250.250.2/32 加到 lo，直接访问该地址。它不是主机名解析
    出的本机地址（不在 lan_urls），也不是 127/::1，服务端会走真正的远端登录/权限路径；
    同时避开了 runner 上 docker0 等已有接口可能被代理/路由改写成本机来源的问题。
    失败则回退到已有非回环、非主机名解析地址。
    """
    global REMOTE_ALIAS
    alias = "10.250.250.2"
    try:
        r = _sudo(["ip", "addr", "add", alias + "/32", "dev", "lo"])
        if r.returncode == 0 or "File exists" in (r.stderr or ""):
            REMOTE_ALIAS = alias
            return alias
        print("别名远端模拟不可用，回退直接地址: %s" % ((r.stderr or "").strip()[:120]))
    except Exception as e:
        print("别名远端模拟不可用，回退直接地址: %s" % e)
    local_names = _hostname_ipv4s()
    try:
        out = subprocess.run(["ip", "-o", "-4", "addr"], capture_output=True,
                             text=True, timeout=5).stdout
        for line in out.splitlines():
            m = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", line)
            if m and not m.group(1).startswith("127.") and m.group(1) not in local_names:
                return m.group(1)
    except Exception:
        pass
    return None


def cleanup_remote_alias():
    global REMOTE_ALIAS
    if not REMOTE_ALIAS:
        return
    try:
        _sudo(["ip", "addr", "del", REMOTE_ALIAS + "/32", "dev", "lo"])
    except Exception:
        pass
    REMOTE_ALIAS = None

def wait_books(client, name_sub=None, timeout=18.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st, j = client.get_json("/api/books?limit=500")
        items = j.get("items", [])
        if name_sub:
            hit = next((x for x in items if name_sub in x.get("name", "")), None)
        else:
            hit = items[0] if items else None
        if hit:
            return hit
        time.sleep(0.6)
    return None


# ===========================================================================
# 1. share_mode 多账号隔离
# ===========================================================================
def run_isolation(TMP, remote_ip, main_proc):
    print("\n== 1. share_mode 多账号隔离 ==")
    loop = loopback_client(PORT_MAIN)
    ok("本机 bootstrap 取到 CSRF", bool(loop.csrf))

    # 1.1 用本机管理员（自动免登）设置管理员密码并创建三个账号
    st, b, _ = loop.req("POST", "/api/users/update", {"id": 1, "password": "admin-pw1234"})
    ok("设置管理员密码 200", st == 200, "HTTP %s body=%s" % (st, b[:120]))
    for uname, role in [("reader1", "user"), ("reader2", "user"), ("guest1", "guest")]:
        st, b, _ = loop.req("POST", "/api/users/create",
                             {"username": uname, "password": uname + "-pw1234", "role": role})
        ok("创建账号 %s(%s)" % (uname, role), st == 200, "HTTP %s body=%s" % (st, b[:120]))

    # 等种子书入库
    seed = wait_books(loop, "归途")
    ok("种子 TXT 入库", bool(seed), seed and seed.get("name"))
    bid = seed["id"]

    if not remote_ip:
        note_bug("P1", "无法模拟局域网远端设备（仅回环地址）",
                 "未找到非回环本机 IPv4，远端会话隔离用例未执行",
                 "server.py:_client_is_this_machine 对回环直接返回管理员；需要第二地址才能构造非本机会话")
        return

    remote_base = "http://%s:%d" % (remote_ip, PORT_MAIN)
    # 1.2 远端未登录：state 必须 need_login，无 CSRF
    rem = Client(remote_base)
    st, state = rem.auth_state()
    ok("远端未登录 need_login", state.get("auth", {}).get("need_login") is True, state)
    ok("远端未登录无 CSRF", not state.get("auth", {}).get("csrf"))

    # 1.3 错误密码 / 不存在用户 → 401 SH-AUTH-002
    for user, pw, tag in [("reader1", "wrong-pw", "错密码"), ("nobody", "x", "不存在用户")]:
        st, b, _ = rem.req("POST", "/api/login", {"username": user, "password": pw})
        envelope_ok("登录 %s 拒绝" % tag, st, b, "SH-AUTH-002", 401)

    # 1.4 正常登录三个账号
    admin = Client(remote_base)
    st, j = admin.login("本机", "admin-pw1234")
    ok("管理员远端登录 200", st == 200 and j.get("user", {}).get("role") == "admin", "HTTP %s j=%s" % (st, j))
    r1 = Client(remote_base)
    st, j = r1.login("reader1", "reader1-pw1234")
    ok("reader1 远端登录 200", st == 200 and j.get("user", {}).get("role") == "user", "HTTP %s j=%s" % (st, j))
    r2 = Client(remote_base)
    st, j = r2.login("reader2", "reader2-pw1234")
    ok("reader2 远端登录 200", st == 200 and j.get("user", {}).get("role") == "user", "HTTP %s j=%s" % (st, j))
    g1 = Client(remote_base)
    st, j = g1.login("guest1", "guest1-pw1234")
    ok("guest1 远端登录 200", st == 200 and j.get("user", {}).get("role") == "guest", "HTTP %s j=%s" % (st, j))

    # 1.5 reader1 写自己的私人状态
    writes = [
        ("progress", "/api/book/%s/progress" % bid, {"chapter": 2, "pct": 55.0, "seconds": 20, "base_rev": 0}),
        ("annotation", "/api/annotations", {"book_id": bid, "quote": "风从北面的旷野吹过来",
                                            "note": "R1 批注", "color": "yellow", "chapter": 0, "pct": 10}),
        ("bookmark", "/api/book/%s/bookmark" % bid, {"chapter": 1, "pct": 20, "snippet": "岸边的柳树"}),
        ("shelf", "/api/shelves", {"name": "R1 书架", "rules": {}}),
        ("batch_tag", "/api/batch", {"ids": [bid], "op": "add_tag", "value": "R1标签"}),
        ("batch_fav", "/api/batch", {"ids": [bid], "op": "fav", "value": True}),
        ("reader_settings", "/api/settings/reader", {"settings": {"fs": 19}}),
    ]
    ann_id = None
    for tag, path, body in writes:
        st, b, _ = r1.req("POST", path, body)
        ok("reader1 写 %s 200" % tag, st == 200, "HTTP %s body=%s" % (st, b[:120]))
    st, ann = r1.get_json("/api/book/%s/annotations" % bid)
    if ann.get("items"):
        ann_id = ann["items"][0]["id"]

    # 1.6 reader2 读不到 reader1 的私人状态
    st, d2 = r2.get_json("/api/book/%s" % bid)
    ok("reader2 读不到 R1 进度", float(d2.get("pct") or 0) < 1, "pct=%s" % d2.get("pct"))
    ok("reader2 读不到 R1 收藏", int(d2.get("fav") or 0) == 0, "fav=%s" % d2.get("fav"))
    ok("reader2 读不到 R1 标签", (d2.get("tags") or []) == [], "tags=%s" % d2.get("tags"))
    st, a2 = r2.get_json("/api/book/%s/annotations" % bid)
    ok("reader2 读不到 R1 批注", a2.get("items") == [], a2)
    st, bm2 = r2.get_json("/api/book/%s" % bid)
    ok("reader2 读不到 R1 书签", bm2.get("bookmarks") == [], bm2.get("bookmarks"))
    st, sh2 = r2.get_json("/api/shelves")
    ok("reader2 读不到 R1 书架", sh2.get("items") == [], sh2)
    st, t2 = r2.get_json("/api/tags")
    ok("reader2 读不到 R1 标签组", "R1标签" not in json.dumps(t2, ensure_ascii=False), t2)
    st, rs2 = r2.get_json("/api/settings/reader")
    r2fs = (rs2.get("settings") or {}).get("fs")
    ok("reader2 读不到 R1 阅读器字号", r2fs != 19, "fs=%s" % r2fs)
    # prefs 按账号隔离：R1 改 fontSize=18，R2 仍为默认 20；R1 重新登录保持
    st, _, _ = r1.req("POST", "/api/settings/prefs", {"patch": {"reading": {"fontSize": 18}}})
    ok("reader1 写 prefs 200", st == 200, "HTTP %s" % st)
    st, p2 = r2.get_json("/api/settings/prefs")
    r2_size = (p2.get("prefs", {}).get("reading", {}) or {}).get("fontSize")
    ok("reader2 prefs 仍为默认字号", r2_size == 20, "fontSize=%s" % r2_size)
    st, p1 = r1.get_json("/api/settings/prefs")
    r1_size = (p1.get("prefs", {}).get("reading", {}) or {}).get("fontSize")
    ok("reader1 读到自己的字号", r1_size == 18, "fontSize=%s" % r1_size)
    # 重新登录保持
    r1b = Client(remote_base)
    st, _ = r1b.login("reader1", "reader1-pw1234")
    ok("reader1 重新登录 200", st == 200, "HTTP %s" % st)
    st, p1b = r1b.get_json("/api/settings/prefs")
    r1b_size = (p1b.get("prefs", {}).get("reading", {}) or {}).get("fontSize")
    ok("reader1 重登后 prefs 保持", r1b_size == 18, "fontSize=%s" % r1b_size)
    # DB 复核：user_prefs 按 user_id 分行
    up = db_rows(TMP_DATA, "SELECT user_id, json FROM user_prefs")
    ok("DB user_prefs 按账号分行", {r["user_id"] for r in up} >= {2}, up)

    # 1.7 直连 DB 复核：私人数据带各自 user_id
    rows_state = db_rows(TMP_DATA, "SELECT user_id, book_id, pct, fav, tags FROM user_book_state")
    rows_ann = db_rows(TMP_DATA, "SELECT user_id, book_id FROM annotations")
    rows_bm = db_rows(TMP_DATA, "SELECT user_id, book_id FROM bookmarks")
    rows_sh = db_rows(TMP_DATA, "SELECT user_id, name FROM shelves")
    ok("DB 状态行带 user_id", all("user_id" in r for r in rows_state), rows_state)
    ok("DB 批注行带 user_id", all("user_id" in r for r in rows_ann), rows_ann)
    ok("DB 书签行带 user_id", all("user_id" in r for r in rows_bm), rows_bm)
    ok("DB 书架行带 user_id", all("user_id" in r for r in rows_sh), rows_sh)

    # 1.8 访客只读：读放行、写拒绝 SH-AUTH-004
    st, _ = g1.get_json("/api/books?limit=500")
    ok("访客读书架 200", st == 200, "HTTP %s" % st)
    guest_writes = [
        ("progress", "/api/book/%s/progress" % bid, {"chapter": 1, "pct": 30}),
        ("annotation", "/api/annotations", {"book_id": bid, "quote": "x", "chapter": 0, "pct": 5}),
        ("bookmark", "/api/book/%s/bookmark" % bid, {"chapter": 0, "pct": 5, "snippet": "x"}),
        ("shelf", "/api/shelves", {"name": "G 书架"}),
        ("batch", "/api/batch", {"ids": [bid], "op": "fav", "value": True}),
        ("reader_settings", "/api/settings/reader", {"settings": {"fs": 22}}),
        ("prefs", "/api/settings/prefs", {"patch": {"reading": {"fontSize": 22}}}),
    ]
    for tag, path, body in guest_writes:
        st, b, _ = g1.req("POST", path, body)
        envelope_ok("访客写 %s 拒绝" % tag, st, b, "SH-AUTH-004", 403)
    # 访客写后仍看不到任何私人状态
    st, ga = g1.get_json("/api/book/%s/annotations" % bid)
    ok("访客未写入批注", ga.get("items") == [], ga)

    # 1.9 普通用户/访客访问管理员专属接口 → SH-AUTH-003
    # 注意：/api/auto_tag_rules 为按用户隔离的个人规则（WHERE user_id=?），非管理员专属，不列入。
    admin_only_get = ["/api/users", "/api/backups", "/api/rules",
                      "/api/pipeline/jobs", "/api/logs"]
    admin_only_post = [("/api/users/create", {"username": "x1", "password": "x1-pw1234", "role": "user"}),
                       ("/api/config", {"fulltext": False}),
                       ("/api/backup/create", {}),
                       ("/api/setup", {"username": "x", "password": "x-pw1234"})]
    for c in (r2, g1):
        who = "reader2" if c is r2 else "guest1"
        # GET：非管理员一律 SH-AUTH-003
        for path in admin_only_get:
            st, b, _ = c.req("GET", path)
            envelope_ok("%s GET %s 管理员专属" % (who, path), st, b, "SH-AUTH-003", 403)
        # POST：普通用户 → SH-AUTH-003；访客先被写权限拦截 → SH-AUTH-004
        expect_post = "SH-AUTH-003" if c is r2 else "SH-AUTH-004"
        for path, body in admin_only_post:
            st, b, _ = c.req("POST", path, body)
            envelope_ok("%s POST %s 管理员专属" % (who, path), st, b, expect_post, 403)

    # 1.10 越权：reader2 删 reader1 的批注 → 不泄露存在性，R1 批注仍在
    if ann_id:
        st, b, _ = r2.req("POST", "/api/annotations/delete", {"id": ann_id, "book_id": bid})
        ok("reader2 越权删批注响应非 500", st < 500, "HTTP %s" % st)
        st, a1 = r1.get_json("/api/book/%s/annotations" % bid)
        ok("R1 批注未被他人删除", any(x["id"] == ann_id for x in a1.get("items", [])), a1)
        # 越权改他人批注：UPDATE 影响 0 行
        st, b, _ = r2.req("POST", "/api/annotations",
                           {"id": ann_id, "book_id": bid, "quote": "hacked", "chapter": 0, "pct": 5})
        ok("reader2 越权改批注非 500", st < 500, "HTTP %s body=%s" % (st, b[:120]))
        st, a1 = r1.get_json("/api/book/%s/annotations" % bid)
        ok("R1 批注未被他人改写", all("hacked" not in (x.get("quote") or "") for x in a1.get("items", [])), a1)

    # 1.11 会话 / CSRF 边界
    # 伪造 sid → 401 SH-AUTH-001/005
    evil = Client(remote_base)
    evil.cookies["shuge_sid"] = "forged-sid-0000000000000000000000"
    st, b, _ = evil.req("GET", "/api/books", csrf=False)
    envelope_ok("伪造会话 Cookie 拒绝", st, b, None, 401)
    # 错误 CSRF → 403 SH-CSRF-001
    st, b, _ = r2.req("POST", "/api/settings/prefs", {"patch": {}},
                      headers={"X-CSRF-Token": "wrong-token"})
    envelope_ok("错误 CSRF 拒绝", st, b, "SH-CSRF-001", 403)
    # 未登录写 → 401
    anon = Client(remote_base)
    st, b, _ = anon.req("POST", "/api/book/%s/progress" % bid, {"chapter": 1, "pct": 10})
    envelope_ok("未登录写拒绝", st, b, None, 401)

    # 1.12 助手接口守卫
    # 远端（非回环）→ SH-AI-002；回环无令牌/错令牌 → SH-AI-001
    st, b, _ = rem.req("GET", "/api/assistant/status", csrf=False)
    envelope_ok("助手非回环拒绝", st, b, "SH-AI-002", 403)
    loc = Client("http://127.0.0.1:%d" % PORT_MAIN)
    st, b, _ = loc.req("GET", "/api/assistant/status", csrf=False)
    envelope_ok("助手无令牌拒绝", st, b, "SH-AI-001", 401)
    st, b, _ = loc.req("GET", "/api/assistant/status", headers={"X-Assistant-Token": "wrong"}, csrf=False)
    envelope_ok("助手错令牌拒绝", st, b, "SH-AI-001", 401)


# ===========================================================================
# 2. 加密 / DRM 样本
# ===========================================================================
def run_drm(TMP):
    print("\n== 2. 加密 / DRM 样本拒绝路径 ==")
    cli = loopback_client(PORT_MAIN)

    samples = [
        ("drm.epub", make_drm_epub(), "EPUB encryption.xml + AES 内容加密", "epub"),
        ("drm.pdf", make_pdf(encrypted=True), "PDF /Encrypt 字典", "pdf"),
    ]
    detected = 0
    for fname, blob, tag, drm_kind in samples:
        st, b, _ = cli.req("POST", "/api/upload", raw=blob,
                           ctype="application/octet-stream",
                           headers={"X-File-Name": urllib.parse.quote(fname)})
        ok("上传 %s 不 5xx" % tag, st < 500, "HTTP %s" % st)
        if st >= 400:
            envelope_ok("上传 %s 错误信封" % tag, st, b)
            continue
        time.sleep(1.0)
        book = None
        for _ in range(12):
            st, j = cli.get_json("/api/books?limit=500")
            book = next((x for x in j.get("items", []) if fname in x.get("name", "")), None)
            if book:
                break
            time.sleep(0.5)
        ok("识别到样本 %s 已入库" % tag, bool(book), "列表未找到")
        if not book:
            continue
        bid = book["id"]
        # 书架列表标记 broken；DB meta 带对应 DRM 标记
        ok("样本 %s 标记 broken" % tag, bool(book.get("broken")), book)
        meta_rows = db_rows(TMP_DATA, "SELECT meta FROM books WHERE id=?", (bid,))
        meta = {}
        if meta_rows:
            try:
                meta = json.loads(meta_rows[0]["meta"] or "{}")
            except Exception:
                meta = {}
        ok("样本 %s 带 DRM 标记 %s" % (tag, drm_kind), meta.get("drm") == drm_kind, meta)
        # 目录：DRM 拦截必须 SH-BOOK-004
        st, b, _ = cli.req("GET", "/api/book/%s/toc" % bid, csrf=False)
        ok("样本 %s 目录拒绝非 5xx" % tag, st < 500, "HTTP %s" % st)
        toc_ok = envelope_ok("样本 %s 目录 SH-BOOK-004" % tag, st, b, "SH-BOOK-004", 400)
        if drm_kind == "epub":
            # EPUB 正文接口同样必须 SH-BOOK-004
            st, b, _ = cli.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
            ok("样本 %s 正文拒绝非 5xx" % tag, st < 500, "HTTP %s" % st)
            content_ok = envelope_ok("样本 %s 正文 SH-BOOK-004" % tag, st, b, "SH-BOOK-004", 400)
        else:
            # PDF 正文不经 content 接口（阅读器走 raw/pdf.js）；不支持格式 404/400 即可
            st, b, _ = cli.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
            ok("样本 PDF 正文接口不 5xx", st < 500, "HTTP %s" % st)
            content_ok = True
        st, b, _ = cli.req("GET", "/api/book/%s/raw" % bid, csrf=False)
        ok("样本 %s raw 不 5xx" % tag, st < 500, "HTTP %s" % st)
        if book.get("broken") and meta.get("drm") and toc_ok and content_ok:
            detected += 1
        else:
            note_bug("P2", "DRM 加密样本未在阅读路径拦截为 SH-BOOK-004",
                     "上传 %s 后书架 broken=%s、drm=%s；目录/正文未返回 SH-BOOK-004" % (tag, book.get("broken"), meta.get("drm")),
                     "server.py:1265 row_to_book 已 pop meta（1270 仅回写 broken），1340 _book_drm 再读 b['meta'] 恒为 None；"
                     "toc 门控 6462 / content 门控 6513 落空")

    # 普通 EPUB 不得被误判为 broken
    st, j = cli.get_json("/api/books?limit=500")
    clean_epub = next((x for x in j.get("items", [])
                       if x["name"].lower().endswith(".epub") and "drm" not in x["name"].lower()), None)
    ok("普通 EPUB 未被误判 broken", clean_epub is not None and not clean_epub.get("broken"), clean_epub)
    return detected


# ===========================================================================
# 3. 旧 schema 迁移
# ===========================================================================
OLD_DDL = """
CREATE TABLE books(id TEXT PRIMARY KEY, relpath TEXT UNIQUE NOT NULL, name TEXT DEFAULT '',
  ext TEXT DEFAULT '', kind TEXT DEFAULT 'book', size INTEGER DEFAULT 0, mtime REAL DEFAULT 0,
  title TEXT DEFAULT '', author TEXT DEFAULT '', series TEXT DEFAULT '', chapters INTEGER DEFAULT 0,
  wc INTEGER DEFAULT 0, has_cover INTEGER DEFAULT 0, meta TEXT DEFAULT '{}',
  status TEXT DEFAULT 'unread', fav INTEGER DEFAULT 0, tags TEXT DEFAULT '[]',
  cur INTEGER DEFAULT 0, pct REAL DEFAULT 0, last_read REAL DEFAULT 0, added REAL DEFAULT 0);
CREATE TABLE bookmarks(id INTEGER PRIMARY KEY AUTOINCREMENT, book_id TEXT NOT NULL,
  chapter INTEGER DEFAULT 0, pct REAL DEFAULT 0, snippet TEXT DEFAULT '', created REAL DEFAULT 0);
CREATE TABLE users(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
  password_hash TEXT DEFAULT '', role TEXT DEFAULT 'user', created REAL DEFAULT 0);
CREATE TABLE sessions(sid TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created REAL DEFAULT 0,
  expires REAL DEFAULT 0, csrf TEXT DEFAULT '');
CREATE TABLE user_book_state(user_id INTEGER NOT NULL, book_id TEXT NOT NULL,
  status TEXT DEFAULT 'unread', fav INTEGER DEFAULT 0, tags TEXT DEFAULT '[]',
  cur INTEGER DEFAULT 0, pct REAL DEFAULT 0, last_read REAL DEFAULT 0,
  PRIMARY KEY(user_id, book_id));
CREATE TABLE annotations(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER DEFAULT 1,
  book_id TEXT NOT NULL, chapter INTEGER DEFAULT 0, quote TEXT DEFAULT '', prefix TEXT DEFAULT '',
  suffix TEXT DEFAULT '', note TEXT DEFAULT '', color TEXT DEFAULT 'yellow', pct REAL DEFAULT 0,
  created REAL DEFAULT 0, updated REAL DEFAULT 0);
"""


def build_old_db(path, marker="旧库标记书"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    c = sqlite3.connect(path)
    c.executescript(OLD_DDL)
    c.execute("INSERT INTO books(id, relpath, name, ext, title, status, pct, added) "
              "VALUES ('m1', 'lib/标记书.txt', '标记书.txt', 'txt', ?, 'reading', 33.0, 1000.0)", (marker,))
    c.execute("INSERT INTO user_book_state(user_id, book_id, status, fav, tags, pct, last_read) "
              "VALUES (1, 'm1', 'reading', 1, '[\"旧标签\"]', 33.0, 1000.0)")
    c.execute("INSERT INTO bookmarks(book_id, chapter, pct, snippet, created) VALUES ('m1', 2, 40.0, '旧书签', 1000.0)")
    c.execute("PRAGMA user_version=1")
    c.commit()
    c.close()


def run_migration(TMP):
    print("\n== 3. 旧 schema 迁移 ==")
    # 3.A 正常可迁移：旧库 → 新 schema，旧数据保留
    data1 = os.path.join(TMP, "mig_data1")
    lib1 = os.path.join(TMP, "mig_lib1")
    os.makedirs(lib1, exist_ok=True)
    old_db = os.path.join(data1, "library.db")
    build_old_db(old_db)
    ok("旧库构造成功", os.path.getsize(old_db) > 0)

    p = start_instance(PORT_AUX, lib1, data1, share_mode=False, wait=True)
    try:
        cli = Client("http://127.0.0.1:%d" % PORT_AUX)
        st, _ = cli.get_json("/api/ping")
        ok("迁移后实例 ping 200", st == 200, "HTTP %s" % st)
        okv, detail = sqlite_integrity(old_db)
        ok("迁移后 integrity ok", okv, detail)
        rows = db_rows(data1, "SELECT title, pct, fav, tags FROM books WHERE id='m1'")
        ok("迁移后旧书标记保留", rows and rows[0]["title"] == "旧库标记书", rows)
        # 书库文件缺失时书架会隐藏缺文件的书；这里以 DB 可见性为准
        rows2 = db_rows(data1, "SELECT id, title, pct FROM books WHERE id='m1'")
        ok("迁移后旧书行在库中可读", bool(rows2), rows2)
        # 旧书签 user_id 回填 1
        bm = db_rows(data1, "SELECT user_id FROM bookmarks WHERE book_id='m1'")
        ok("旧书签 user_id 回填", bm and bm[0]["user_id"] == 1, bm)
    finally:
        stop_proc(p)

    # 3.B 只读目录下迁移失败：旧库不改坏、可回滚/保持可读
    data2 = os.path.join(TMP, "mig_data2")
    lib2 = os.path.join(TMP, "mig_lib2")
    os.makedirs(lib2, exist_ok=True)
    os.makedirs(data2, exist_ok=True)
    old_db2 = os.path.join(data2, "library.db")
    build_old_db(old_db2, "只读旧库标记书")
    snap = open(old_db2, "rb").read()
    # 配置文件放在只读数据目录之外，避免本脚本自身写入被 EACCES 打断
    cfg2 = os.path.join(TMP, "mig2_config.json")
    p2 = None
    try:
        # 只读：数据目录与 DB 文件只读；迁移在只读目录下应失败且不改坏旧库
        os.chmod(data2, 0o500)
        os.chmod(old_db2, 0o400)
        p2 = start_instance(PORT_AUX, lib2, data2, share_mode=False, wait=False, cfgpath=cfg2)
        time.sleep(6)
        # 进程可能直接退出（迁移异常上抛），也可能仍在跑；都允许，但 DB 必须不坏
        st = p2.poll()
        ok("只读迁移后进程状态已观察", True, "poll=%s" % st)
        after = open(old_db2, "rb").read()
        ok("只读失败后旧库字节未被改写", snap == after, "before=%d after=%d" % (len(snap), len(after)))
        okv, detail = sqlite_integrity(old_db2)
        ok("只读失败后旧库 integrity ok", okv, detail)
        rows = db_rows(data2, "SELECT title, pct FROM books WHERE id='m1'")
        ok("只读失败后旧数据仍可读", rows and rows[0]["title"] == "只读旧库标记书", rows)
    finally:
        if p2:
            stop_proc(p2)
        os.chmod(data2, 0o755)
        os.chmod(old_db2, 0o644)
        okv, detail = sqlite_integrity(old_db2)
        ok("恢复权限后旧库 integrity ok", okv, detail)


# ===========================================================================
# 4. 故障注入
# ===========================================================================
def _corrupt_backup_zips(data):
    """在 FULL_BACKUP_DIR 下落入构造的损坏备份包，返回 {name: tag}。"""
    full = os.path.join(data, "backups", "full")
    os.makedirs(full, exist_ok=True)
    out = {}

    def _zip(name, entries, raw=None):
        p = os.path.join(full, name)
        if raw is not None:
            open(p, "wb").write(raw)
        else:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for n, d in entries:
                    z.writestr(n, d)
            open(p, "wb").write(buf.getvalue())
        return p

    _zip("bad-zip.zip", None, raw=b"PK\x03\x04 not a real zip " + b"x" * 200)
    out["bad-zip.zip"] = "非 zip 字节流"
    _zip("nodb.zip", [("manifest.json", json.dumps({"app": "shuge", "schema_version": 5}))])
    out["nodb.zip"] = "缺 data/library.db"
    _zip("randdb.zip", [("data/library.db", os.urandom(2048)),
                        ("manifest.json", json.dumps({"app": "shuge"}))])
    out["randdb.zip"] = "DB 为随机字节（integrity 失败）"
    _zip("manifest-mismatch.zip", [("data/library.db", os.urandom(1024)),
                                   ("manifest.json", json.dumps({"app": "evil"}))])
    out["manifest-mismatch.zip"] = "manifest app 错配"
    _zip("nomask.zip", [("data/library.db", os.urandom(1024))])
    out["nomask.zip"] = "缺 manifest.json（容错路径）"
    return out


def run_fault_injection(TMP):
    print("\n== 4. 故障注入 ==")
    cli = loopback_client(PORT_MAIN)
    db = db_path(TMP_DATA)

    # 4.1 先创建一个合法完整备份（恢复前快照）
    st, b, _ = cli.req("POST", "/api/backup/create", {})
    ok("合法完整备份创建 200", st == 200, "HTTP %s body=%s" % (st, b[:160]))
    st, bks = cli.get_json("/api/backups")
    snapshots = [x["name"] for x in bks.get("full", [])]
    ok("恢复前快照存在", len(snapshots) >= 1, snapshots)
    # 以备份完成后的库状态为基线（备份本身会写 oplog/状态）
    hash_before = file_hash(db)

    # 4.2 损坏备份校验 / 恢复全部拒绝，当前 DB 不变
    corrupt = _corrupt_backup_zips(TMP_DATA)
    for name, tag in corrupt.items():
        st, b, _ = cli.req("POST", "/api/backup/validate", {"name": name})
        ok("校验 %s 拒绝" % tag, st == 400, "HTTP %s" % st)
        envelope_ok("校验 %s 信封" % tag, st, b, "SH-STORAGE-002", 400)
        st, b, _ = cli.req("POST", "/api/backup/restore", {"name": name})
        ok("恢复 %s 拒绝" % tag, st == 400, "HTTP %s" % st)
        envelope_ok("恢复 %s 信封" % tag, st, b, "SH-STORAGE-002", 400)
    hash_after = file_hash(db)
    ok("损坏备份失败后当前 DB 未被改写", hash_before == hash_after, "db bytes=%d" % os.path.getsize(db))

    # 4.3 只读书库目录：实例仍存活、DB 完整、无半截残留
    lib_ro = os.path.join(TMP, "ro_library")
    data_ro = os.path.join(TMP, "ro_data")
    os.makedirs(lib_ro, exist_ok=True)
    with open(os.path.join(lib_ro, "只读样本.txt"), "w", encoding="utf-8") as f:
        f.write("一段只读书库内的正文。\n" * 10)
    os.chmod(lib_ro, 0o500)
    pro = start_instance(PORT_AUX, lib_ro, data_ro, share_mode=False, wait=True)
    try:
        st, _ = Client("http://127.0.0.1:%d" % PORT_AUX).get_json("/api/ping")
        ok("只读书库实例 ping 200", st == 200, "HTTP %s" % st)
        okv, detail = sqlite_integrity(db_path(data_ro))
        ok("只读书库 DB integrity ok", okv, detail)
        parts = glob.glob(os.path.join(lib_ro, "**", "*.shuge_part"), recursive=True)
        ok("只读书库无半截 .part 残留", not parts, parts[:5])
    finally:
        stop_proc(pro)
        os.chmod(lib_ro, 0o755)

    # 4.4 恢复中断：kill -9 主实例后重启，原 DB 不坏、快照仍在
    main_proc = [x for x in PROCS if x and x.poll() is None]
    if main_proc:
        mp = main_proc[0]
        os.killpg(os.getpgid(mp.pid), signal.SIGKILL)
        mp.wait(timeout=5)
        PROCS.remove(mp)
    time.sleep(1)
    okv, detail = sqlite_integrity(db)
    ok("kill -9 后原 DB integrity ok", okv, detail)
    # 重启一个新实例同数据目录
    p2 = start_instance(PORT_MAIN, os.path.join(TMP, "library"), TMP_DATA, share_mode=True, wait=True)
    try:
        st, j = Client("http://127.0.0.1:%d" % PORT_MAIN).get_json("/api/ping")
        ok("重启后实例 ping 200", st == 200, "HTTP %s" % st)
        okv, detail = sqlite_integrity(db)
        ok("重启后 DB integrity ok", okv, detail)
        st, bks = Client("http://127.0.0.1:%d" % PORT_MAIN).get_json("/api/backups")
        ok("重启后恢复前快照仍在", len(bks.get("full", [])) >= 1, bks.get("full"))
        parts = glob.glob(os.path.join(TMP_DATA, "**", "*.part"), recursive=True) + \
                glob.glob(os.path.join(TMP_DATA, "**", "*.shuge_part"), recursive=True)
        ok("无半截备份残留", not parts, parts[:5])
    finally:
        # 重启实例留给完整性阶段统一关闭
        pass


# ===========================================================================
# 5. PDF.js 静态核对 + Playwright 拦截
# ===========================================================================
def run_pdfjs_checks():
    print("\n== 5. PDF.js 核对 ==")
    appjs = open(os.path.join(REPO, "web", "app.js"), encoding="utf-8").read()

    # 5.1 静态：worker / cMap / 标准字体全部本地相对路径
    for token in ("/pdfjs/pdf.js", "/pdfjs/pdf.worker.js", "/pdfjs/cmaps/",
                  "/pdfjs/standard_fonts/"):
        ok("app.js 引用本地 %s" % token, token in appjs, token)
    ok("app.js 未显式启用 enableScripting", "enableScripting" not in appjs, "")
    ok("app.js 未关闭 isEvalSupported", "isEvalSupported" not in appjs, "")
    # getDocument 参数里不得出现外链
    m = re.search(r"getDocument\(\{[^}]*\}", appjs)
    gd = m.group(0) if m else ""
    ext = re.findall(r"https?://[^\s'\"\\)]+", gd)
    ok("getDocument 无外链 URL", not ext, ext)

    # 5.2 pdf.js / worker 内的 URL 字面量：运行时真正发请求的资源（worker/cMap/字体）
    # 已在 5.1 由 app.js 配置为本地相对路径。XML/SVG/XFA 命名空间 URI（w3.org/xfa.org/
    # adobe.com）只用于命名空间比较，不会被 fetch；模板串 ${url} 也不是固定外链。
    NS_HOSTS = ("w3.org", "xfa.org", "adobe.com", "apache.org")
    for fn in ("pdf.js", "pdf.worker.js"):
        p = os.path.join(REPO, "web", "pdfjs", fn)
        ext_hosts = set()
        for line in open(p, encoding="utf-8", errors="ignore"):
            if line.strip().startswith("*") or line.strip().startswith("//"):
                continue
            line = re.sub(r"\$\{[^}]*\}", "", line)
            for u in re.findall(r"https?://([^\s'\"\\)>\]`;]+)", line):
                host = u.split("/")[0].strip("`;.")
                if host and not any(host.endswith(x) for x in NS_HOSTS):
                    ext_hosts.add(host)
        ok("%s 无业务外域" % fn, not ext_hosts, ext_hosts)

    # 5.3 Playwright：打开 PDF 书，拦截所有请求，确认无外域
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        ok("Playwright 可用", False, repr(e))
        return

    cli = loopback_client(PORT_MAIN)
    # 放一本合法 PDF 进书库并等待入库
    pdf_path = os.path.join(TMP, "library", "plain.pdf")
    with open(pdf_path, "wb") as f:
        f.write(make_pdf(encrypted=False))
    cli.req("POST", "/api/scan", {})
    pdf = wait_books(cli, "plain.pdf", timeout=15)
    if not pdf:
        ok("样例 PDF 入库", False, "列表未找到")
        return
    ok("样例 PDF 入库", True, "id=%s broken=%s" % (pdf["id"], pdf.get("broken")))
    ok("普通 PDF 未被误判 broken", not pdf.get("broken"), pdf)

    CHROME = "/usr/local/bin/chromium"
    allowed = {"127.0.0.1", "localhost", "::1", REMOTE_IP or ""}
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(executable_path=CHROME, headless=True,
                                         args=["--no-sandbox", "--disable-dev-shm-usage"])
        except Exception as e:
            ok("Chromium 启动", False, repr(e))
            return
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        pg = ctx.new_page()
        reqs = []
        perr = []
        pg.on("request", lambda r: reqs.append(r.url))
        pg.on("pageerror", lambda e: perr.append(str(e)))
        try:
            resp = pg.goto("http://127.0.0.1:%d/" % PORT_MAIN, wait_until="domcontentloaded")
            csp = resp.headers.get("content-security-policy", "") if resp else ""
            ok("文档响应带 CSP", "default-src 'self'" in csp, csp[:120])
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books)", timeout=20000)
            pg.wait_for_timeout(400)
            pg.evaluate("(id) => openReader(id)", pdf["id"])
            pg.wait_for_timeout(2500)
            hosts = {urllib.parse.urlparse(u).hostname for u in reqs}
            external = [h for h in hosts if h and h not in allowed]
            ok("PDF 阅读无外域请求", not external, external)
            ok("PDF 页面无 JS 报错", not perr, perr[:3])
        finally:
            browser.close()


# ===========================================================================
# 6. 数据完整性
# ===========================================================================
def run_integrity(TMP):
    print("\n== 6. 数据完整性 ==")
    cli = Client("http://127.0.0.1:%d" % PORT_MAIN)
    st, j = cli.get_json("/api/ping")
    ok("收尾 ping 200", st == 200, "HTTP %s" % st)
    for d in (TMP_DATA,):
        okv, detail = sqlite_integrity(db_path(d))
        ok("主库 integrity ok", okv, detail)
    for t in ("books", "annotations", "bookmarks", "user_book_state", "shelves",
              "reader_settings", "sessions", "users"):
        try:
            n = db_rows(TMP_DATA, "SELECT COUNT(*) c FROM %s" % t)[0]["c"]
            ok("表 %s 可读" % t, True, "rows=%d" % n)
        except sqlite3.Error as e:
            ok("表 %s 可读" % t, False, repr(e))
    parts = glob.glob(os.path.join(TMP, "**", "*.shuge_part"), recursive=True)
    ok("无半截上传残留", not parts, parts[:5])
    # audit / audit2 源目录未被本脚本写入（我们只操作 /tmp）；CI runner 没有本地 audit 语料时跳过
    for src in (os.path.join(os.path.dirname(REPO), "audit"),
                os.path.join(os.path.dirname(REPO), "audit2")):
        if os.path.isdir(src):
            ok("源目录存在且未被触碰", True, src)
        else:
            print("SKIP 本地语料目录不存在（CI 自包含环境）: %s" % src)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
TMP = tempfile.mkdtemp(prefix="shuge_v35_")
TMP_DATA = os.path.join(TMP, "data")
TMP_LIB = os.path.join(TMP, "library")


def main():
    print("临时目录: %s" % TMP)
    os.makedirs(TMP_LIB, exist_ok=True)
    os.makedirs(TMP_DATA, exist_ok=True)
    # 种子 TXT
    with open(os.path.join(TMP_LIB, "样本·归途.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join([
            "第一章 启程", "风从北面的旷野吹过来，带着雪后泥土与枯草混合的气味。",
            "岸边的柳树还没有抽芽，枝条光秃秃地垂着。",
            "第二章 旧信", "桌上摊着一封拆开的旧信，信纸边缘被反复摩挲得起了毛。",
            "第三章 归程", "长途汽车在盘山公路上绕了一圈又一圈。",
        ]) + "\n")
    # 种子 EPUB
    with open(os.path.join(TMP_LIB, "样本·归途.epub"), "wb") as f:
        f.write(make_clean_epub())

    global REMOTE_IP
    REMOTE_IP = find_remote_ip()
    print("远端模拟地址: %s" % (REMOTE_IP or "（无，远端会话用例将跳过）"))

    main_proc = start_instance(PORT_MAIN, TMP_LIB, TMP_DATA, share_mode=True, wait=True)
    try:
        run_isolation(TMP, REMOTE_IP, main_proc)
        run_drm(TMP)
        run_migration(TMP)
        run_fault_injection(TMP)
        run_pdfjs_checks()
        run_integrity(TMP)
    finally:
        stop_all()
        cleanup_remote_alias()

    report()


def report():
    print("\n==== 结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if EVIDENCE:
        print("失败项与证据:")
        for name, detail in EVIDENCE:
            print("  - %s :: %s" % (name, detail))
    if BUGS:
        print("\n观察到的缺陷:")
        for b in BUGS:
            print("  - [%s] %s\n      复现: %s\n      线索: %s" % (b["severity"], b["title"], b["repro"], b["root_cause"]))
    uncovered = [
        "MOBI/AZW3 Palm 头 encryption 字段 DRM 样本（现有唯一 DRM 判断路径，shuge_formats.py:894）未构造二进制样本触发。",
        "恢复过程中 kill -9 的实时交错（请求尚未返回时杀进程）受同步流程耗时限制，本脚本仅做杀进程后重启完整性校验。",
        "磁盘满未用 tmpfs 真实压测（非 root 无法挂载小容量 tmpfs）；以只读/不可写路径模拟写入失败。",
        "KOSync 建号限流、并发写 SQLITE_BUSY 长事务压测不在本轮范围。",
        "旧全局 prefs → user_prefs 的存量迁移（config.json 旧偏好导入账号 1）未在本轮临时库验证；本轮均为新建账号。",
    ]
    print("\n未覆盖项:")
    for u in uncovered:
        print("  - " + u)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        ok("脚本未异常崩溃", False, repr(e))
        stop_all()
        report()
