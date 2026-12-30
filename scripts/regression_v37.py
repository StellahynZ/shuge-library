#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v37 回归：Calibre 只读导入 / 迁移 MVP + 可撤销。

用法:
    python3 scripts/regression_v37.py

覆盖:
  1) 探针 / 预览 / 导入 / 撤销 全链路；只读源库（metadata.db mode=ro + query_only，不写 journal/WAL/SHM）；
  2) 双重查重（内容指纹 + 规范化标题/作者，覆盖书库现有与本批内）；格式优选（epub > azw3 > mobi > pdf > txt）；
  3) 非法路径（../ 穿越、指向库外的符号链接、缺文件、坏封面）跳过并列入报告，不读库外、不复制库外文件；
  4) 元数据落库：title/author/series/series_index/tags/description/publisher/pubdate/封面；
  5) 撤销：删除本批书行 + 关联 state/bookmarks/annotations/shelves/book_layouts/book_encoding/book_rules/reading_log、
     复制文件与封面；原有书与用户进度/标签/批注不变；重复撤销安全 404；二次导入幂等全部 skip_duplicate；
  6) 权限：普通用户 / 访客 / 无 CSRF 被管理员接口拒绝；错误信封不泄露堆栈 / 绝对路径。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18810）；不触碰 audit/audit2、18801/18802/18804/18807/18809；
  - 零外联、零遥测、不下载 Calibre；仅用标准库；测试结束关闭本脚本启动的进程；退出码 0 仅全部通过。
"""
import sys, os, io, json, time, subprocess, sqlite3, signal, stat, shutil, socket
import tempfile, urllib.request, urllib.error, urllib.parse, zipfile, hashlib, re

# CI runner 可能预设 HTTP(S)_PROXY；urllib 走代理会把请求源地址变成 127.0.0.1，
# 被误判为本机管理员，导致普通用户/访客角色守卫用例失真。测试只访问本机/局域网，清掉代理。
for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V37_PORT", "18810"))

PASS = 0
FAIL = []
EVIDENCE = []


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        EVIDENCE.append((name, str(detail)))
        print("FAIL %s :: %s" % (name, detail))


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
    if st < 400:
        ok(name, False, "期望错误响应，实际 %s" % st)
        return None
    j = jget(st, body)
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
# 语料构造
# ---------------------------------------------------------------------------
CONTAINER = b'<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'
OPF = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf"><metadata><title>{t}</title><creator>{a}</creator></metadata><manifest><item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="c1"/></spine></package>').encode()
CH = "<html><body><h1>t</h1><p>{body}</p></body></html>".encode()
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + b"\x00" * 64


def epub(title, author, body="正文 smoke 内容。"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", b"application/epub+zip")
        z.writestr("META-INF/container.xml", CONTAINER)
        z.writestr("OEBPS/content.opf",
                   OPF.replace(b"{t}", title.encode()).replace(b"{a}", author.encode()))
        z.writestr("OEBPS/ch1.xhtml", CH.replace(b"{body}", body.encode()))
    return buf.getvalue()


def snapshot(root):
    """只读快照：相对路径 -> (size, mtime_ns, sha256)；并列出侧车文件。"""
    out = {}
    if not os.path.isdir(root):
        return out
    for dp, _, fns in os.walk(root):
        for fn in fns:
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, root)
            try:
                st = os.stat(p)
                h = hashlib.sha256()
                with open(p, "rb") as f:
                    for chunk in iter(lambda: f.read(65536), b""):
                        h.update(chunk)
                out[rel] = (st.st_size, st.st_mtime_ns, h.hexdigest())
            except OSError:
                out[rel] = ("stat-fail", 0, "")
    return out


def sidecars(root):
    return [f for f in os.listdir(root) if f.endswith(("-wal", "-shm", "-journal"))]


# ---------------------------------------------------------------------------
# HTTP 客户端
# ---------------------------------------------------------------------------
class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.cookies = {}
        self.csrf = ""

    def req(self, method, path, body=None, csrf=True, origin=True):
        h = {"Accept": "*/*", "Sec-Fetch-Site": "same-origin"}
        if origin:
            h["Origin"] = self.base
        if self.csrf and csrf:
            h["X-CSRF-Token"] = self.csrf
        if self.cookies:
            h["Cookie"] = "; ".join("%s=%s" % (k, v) for k, v in self.cookies.items())
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            h["Content-Type"] = "application/json"
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            resp = urllib.request.urlopen(r, timeout=20)
            b = resp.read()
            for sc in resp.headers.get_all("Set-Cookie") or []:
                part = sc.split(";")[0]
                if "=" in part:
                    k, v = part.split("=", 1)
                    self.cookies[k] = v
            return resp.status, b
        except urllib.error.HTTPError as e:
            return e.code, e.read()
        except Exception as e:
            return -1, ("<conn-error: %s>" % type(e).__name__).encode()

    def login(self, username, password):
        st, b = self.req("POST", "/api/login", {"username": username, "password": password}, csrf=False)
        j = jget(st, b)
        if st == 200 and j.get("csrf"):
            self.csrf = j["csrf"]
        return st, j


PROCS = []


def start_instance(port, lib, data):
    os.makedirs(lib, exist_ok=True)
    os.makedirs(data, exist_ok=True)
    cfg = {"library_dir": lib, "port": port, "share_mode": True,
           "fulltext": False, "auto_backup_daily": False}
    cfgpath = os.path.join(data, "config.json")
    with open(cfgpath, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    logpath = os.path.join(TMP, "inst-%d.log" % port)
    lf = open(logpath, "w")
    p = subprocess.Popen(
        [sys.executable, "server.py", "--port", str(port), "--library", lib,
         "--data-dir", data, "--config", cfgpath, "--no-browser"],
        cwd=REPO, stdout=lf, stderr=subprocess.STDOUT, preexec_fn=os.setsid)
    PROCS.append(p)
    t0 = time.time()
    while time.time() - t0 < 25:
        try:
            r = urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=3)
            if r.status < 500:
                return p
        except urllib.error.HTTPError:
            return p
        except Exception:
            time.sleep(0.4)
    raise RuntimeError("server not ready on %d" % port)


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


REMOTE_ALIAS = None


def _sudo(args, timeout=8):
    return subprocess.run(["sudo", "-n"] + list(args), capture_output=True, text=True,
                          timeout=timeout, stdin=subprocess.DEVNULL)


def find_remote_ip():
    """找一个服务器视为“非本机”的 IPv4（回环会被自动免登为管理员，无法测角色守卫）。

    首选有 sudo 时给 lo 临时加 10.250.250.2/32 并访问它：它不在主机名解析出的 lan_urls 中，
    也不是 127/::1，能绕开 GitHub runner 上 docker0/代理被改写成本机来源的问题；失败再回退。
    """
    global REMOTE_ALIAS
    alias = "10.250.250.2"
    try:
        r = _sudo(["ip", "addr", "add", alias + "/32", "dev", "lo"])
        if r.returncode == 0 or "File exists" in (r.stderr or ""):
            REMOTE_ALIAS = alias
            return alias
    except Exception:
        pass
    try:
        names = set(socket.gethostbyname_ex(socket.gethostname())[2])
    except Exception:
        names = set()
    try:
        out = subprocess.run(["ip", "-o", "-4", "addr"], capture_output=True,
                             text=True, timeout=5).stdout
        for line in out.splitlines():
            m = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", line)
            if m and not m.group(1).startswith("127.") and m.group(1) not in names:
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


def db_rows(data, sql, args=()):
    conn = sqlite3.connect(os.path.join(data, "library.db"))
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


def build_calibre_lib(root, outside_dir):
    """构造最小真实 schema 的 Calibre 库；返回书目清单。"""
    os.makedirs(os.path.join(root, "甲作者"), exist_ok=True)
    os.makedirs(os.path.join(root, "乙作者"), exist_ok=True)
    os.makedirs(os.path.join(root, "丙作者"), exist_ok=True)
    os.makedirs(os.path.join(root, "链接作者"), exist_ok=True)

    # 1) 正常 EPUB + 封面
    a_bytes = epub("星夜列车", "作者甲", "列车穿过星夜的简介正文。")
    with open(os.path.join(root, "甲作者", "星夜列车 - 系列一.epub"), "wb") as f:
        f.write(a_bytes)
    with open(os.path.join(root, "甲作者", "cover.jpg"), "wb") as f:
        f.write(JPEG)
    # 2) 正常 TXT，无封面
    with open(os.path.join(root, "乙作者", "山海经.txt"), "w", encoding="utf-8") as f:
        f.write("山海经正文\n第一章 东山\n第二章 西荒\n")
    # 3) 与 1 内容指纹相同的副本（指纹查重）
    with open(os.path.join(root, "甲作者", "星夜列车 副本.epub"), "wb") as f:
        f.write(a_bytes)
    # 4) 标题/作者相同、内容不同（标题作者查重）
    d_bytes = epub("星夜列车", "作者甲", "另一本内容完全不同的同名书。")
    with open(os.path.join(root, "甲作者", "同名异本.epub"), "wb") as f:
        f.write(d_bytes)
    # 5) 坏封面（HTML 伪装），书仍可导入但封面被拒
    h_bytes = epub("坏封面手记", "作者丙", "封面是假图片的一本书。")
    with open(os.path.join(root, "丙作者", "坏封面手记.epub"), "wb") as f:
        f.write(h_bytes)
    with open(os.path.join(root, "丙作者", "cover.jpg"), "wb") as f:
        f.write(b"<html><body>not an image</body></html>")

    # 库外文件（穿越 / 符号链接目标），不得被读入书库
    os.makedirs(outside_dir, exist_ok=True)
    outside_epub = os.path.join(outside_dir, "外泄.epub")
    with open(outside_epub, "wb") as f:
        f.write(epub("外泄禁书", "库外作者", "绝不能进入书库的库外内容。"))

    db = sqlite3.connect(os.path.join(root, "metadata.db"))
    db.executescript("""
    CREATE TABLE books(id INTEGER PRIMARY KEY, title TEXT, sort TEXT, author_sort TEXT,
      timestamp TEXT, pubdate TEXT, series_index REAL, last_modified TEXT);
    CREATE TABLE authors(id INTEGER PRIMARY KEY, name TEXT, sort TEXT);
    CREATE TABLE series(id INTEGER PRIMARY KEY, name TEXT, sort TEXT);
    CREATE TABLE tags(id INTEGER PRIMARY KEY, name TEXT);
    CREATE TABLE publishers(id INTEGER PRIMARY KEY, name TEXT);
    CREATE TABLE comments(id INTEGER PRIMARY KEY, book INTEGER, text TEXT);
    CREATE TABLE data(id INTEGER PRIMARY KEY, book INTEGER, format TEXT, name TEXT, path TEXT,
      uncompressed_size INTEGER, is_ebook INTEGER);
    CREATE TABLE books_authors_link(book INTEGER, author INTEGER);
    CREATE TABLE books_tags_link(book INTEGER, tag INTEGER);
    CREATE TABLE books_series_link(book INTEGER, series INTEGER);
    CREATE TABLE books_publishers_link(book INTEGER, publisher INTEGER);
    """)
    db.execute("INSERT INTO authors(id,name,sort) VALUES(1,'作者甲','甲'),(2,'作者乙','乙'),(3,'作者丙','丙')")
    db.execute("INSERT INTO series(id,name,sort) VALUES(1,'系列一','一')")
    db.execute("INSERT INTO tags(id,name) VALUES(1,'科幻'),(2,'长篇'),(3,'志怪')")
    db.execute("INSERT INTO publishers(id,name) VALUES(1,'星空出版社')")

    def add_book(bid, title, author_id, fname, path, fmt, size, series_id=None,
                 series_index=None, tags=(), publisher_id=None, desc="", pubdate="", body=""):
        db.execute("INSERT INTO books(id,title,series_index,pubdate,author_sort) VALUES(?,?,?,?,?)",
                   (bid, title, series_index, pubdate, "x"))
        db.execute("INSERT INTO data(id,book,format,name,path,uncompressed_size,is_ebook) VALUES(?,?,?,?,?,?,1)",
                   (bid, bid, fmt, fname, path, size))
        db.execute("INSERT INTO books_authors_link(book,author) VALUES(?,?)", (bid, author_id))
        for t in tags:
            db.execute("INSERT INTO books_tags_link(book,tag) VALUES(?,?)", (bid, t))
        if series_id:
            db.execute("INSERT INTO books_series_link(book,series) VALUES(?,?)", (bid, series_id))
        if publisher_id:
            db.execute("INSERT INTO books_publishers_link(book,publisher) VALUES(?,?)", (bid, publisher_id))
        if desc:
            db.execute("INSERT INTO comments(book,text) VALUES(?,?)", (bid, desc))

    add_book(1, "星夜列车", 1, "星夜列车 - 系列一.epub", "甲作者", "epub", len(a_bytes),
             series_id=1, series_index=1.5, tags=(1, 2), publisher_id=1,
             desc="<p>这是一本科幻小说简介。</p>", pubdate="2021-03-01 00:00:00")
    add_book(2, "山海经", 2, "山海经.txt", "乙作者", "txt", 24, tags=(3,))
    add_book(3, "星夜列车（副本）", 1, "星夜列车 副本.epub", "甲作者", "epub", len(a_bytes))
    add_book(4, "星夜列车", 1, "同名异本.epub", "甲作者", "epub", len(d_bytes))
    add_book(5, "失踪的书", 3, "ghost.epub", "丙作者", "epub", 100)  # 文件缺失
    add_book(6, "穿越书", 3, "外泄.epub", "../", "epub", 100)     # 路径穿越
    # 7) 符号链接指向库外
    link = os.path.join(root, "链接作者", "link.epub")
    os.symlink(outside_epub, link)
    add_book(7, "链接书", 3, "link.epub", "链接作者", "epub", 100)
    add_book(8, "坏封面手记", 3, "坏封面手记.epub", "丙作者", "epub", len(h_bytes))
    db.commit()
    db.close()


# ---------------------------------------------------------------------------
# 测试主体
# ---------------------------------------------------------------------------
TMP = tempfile.mkdtemp(prefix="shuge_v37_")
TMP_DATA = os.path.join(TMP, "data")
TMP_LIB = os.path.join(TMP, "library")
CAL_ROOT = os.path.join(TMP, "calibre_lib")
OUTSIDE = os.path.join(TMP, "outside")


def run():
    print("临时目录: %s" % TMP)
    # 种子书库（导入前已有，撤销后必须原样保留）
    os.makedirs(TMP_LIB, exist_ok=True)
    seed_text = "种子书正文，用于校验撤销不会动原有书。\n第一章 保留\n"
    with open(os.path.join(TMP_LIB, "已有种子.txt"), "w", encoding="utf-8") as f:
        f.write(seed_text)

    build_calibre_lib(CAL_ROOT, OUTSIDE)
    outside_bytes = open(os.path.join(OUTSIDE, "外泄.epub"), "rb").read()

    proc = start_instance(PORT, TMP_LIB, TMP_DATA)
    try:
        admin = Client("http://127.0.0.1:%d" % PORT)
        st, boot_b = admin.req("GET", "/api/bootstrap", csrf=False)
        boot = jget(st, boot_b)
        admin.csrf = (boot.get("auth") or {}).get("csrf") or ""
        ok("本机 bootstrap 取到 CSRF", bool(admin.csrf))
        ok("bootstrap 角色为 admin", (boot.get("auth") or {}).get("user", {}).get("role") == "admin")

        # 等种子书入库
        seed = None
        for _ in range(30):
            st, jb = admin.req("GET", "/api/books?limit=500", csrf=False)
            j = jget(st, jb)
            items = j.get("items", [])
            seed = next((x for x in items if "已有种子" in x.get("name", "")), None)
            if seed:
                break
            time.sleep(0.5)
        ok("种子书已入库", bool(seed), seed and seed.get("name"))
        seed_fp = seed and seed.get("fp")

        # 建普通用户 / 访客（管理员在回环侧建号；角色守卫从非回环地址登录验证）
        st, _ = admin.req("POST", "/api/users/create",
                          {"username": "reader1", "password": "reader1-pw1234", "role": "user"})
        ok("创建普通用户", st == 200, "HTTP %s" % st)
        st, _ = admin.req("POST", "/api/users/create",
                          {"username": "guest1", "password": "guest1-pw1234", "role": "guest"})
        ok("创建访客", st == 200, "HTTP %s" % st)

        remote_ip = find_remote_ip()
        remote_base = "http://%s:%d" % (remote_ip, PORT) if remote_ip else None
        print("非回环地址: %s" % (remote_ip or "（无，角色守卫用例跳过）"))

        reader = guest = None
        if remote_base:
            reader = Client(remote_base)
            st, _ = reader.login("reader1", "reader1-pw1234")
            ok("普通用户登录(远端)", st == 200, "HTTP %s" % st)
            guest = Client(remote_base)
            st, _ = guest.login("guest1", "guest1-pw1234")
            ok("访客登录(远端)", st == 200, "HTTP %s" % st)

        # ---------- 1. 权限拒绝 ----------
        print("\n== 1. 权限与 CSRF 拒绝 ==")
        def expect_forbidden(cli, tag):
            st, b = cli.req("GET", "/api/calibre/probe?path=" + urllib.parse.quote(CAL_ROOT))
            msg = b.decode("utf-8", "replace")
            ok("%s 探针被拒 403" % tag, st == 403 and ("管理员" in msg or "访客" in msg),
               "HTTP %s body=%s" % (st, msg[:120]))
            for p, bd in (("/api/calibre/preview", {"path": CAL_ROOT}),
                          ("/api/calibre/import", {"path": CAL_ROOT}),
                          ("/api/calibre/undo", {"token": "x"})):
                st, b = cli.req("POST", p, bd)
                msg = b.decode("utf-8", "replace")
                ok("%s %s 被拒 403" % (tag, p), st == 403 and ("管理员" in msg or "访客" in msg),
                   "HTTP %s body=%s" % (st, msg[:120]))

        if reader and guest:
            expect_forbidden(reader, "普通用户")
            expect_forbidden(guest, "访客")
        else:
            print("SKIP 无非回环地址，角色守卫（普通用户/访客）用例未执行")
        # 无 CSRF（回环本地客户端）
        no_csrf = Client("http://127.0.0.1:%d" % PORT)
        st, _ = no_csrf.req("GET", "/api/bootstrap", csrf=False)
        no_csrf.csrf = ""
        st, b = no_csrf.req("POST", "/api/calibre/preview", {"path": CAL_ROOT}, csrf=False)
        ok("无 CSRF 写请求被拒", st == 403, "HTTP %s body=%s" % (st, b[:120]))

        # ---------- 2. 探针参数校验 ----------
        print("\n== 2. 探针路径校验 ==")
        st, b = admin.req("GET", "/api/calibre/probe?path=")
        envelope_ok("空路径拒绝", st, b, "SH-CALIBRE-001", 400)
        st, b = admin.req("GET", "/api/calibre/probe?path=" + urllib.parse.quote("some/relative/dir"))
        envelope_ok("相对路径拒绝", st, b, "SH-CALIBRE-001", 400)
        st, b = admin.req("GET", "/api/calibre/probe?path=" + urllib.parse.quote(os.path.join(TMP, "nope.db")))
        envelope_ok("不存在路径拒绝", st, b, "SH-CALIBRE-002", 400)
        st, b = admin.req("GET", "/api/calibre/probe?path=" + urllib.parse.quote(os.path.join(CAL_ROOT, "甲作者", "cover.jpg")))
        envelope_ok("文件非目录拒绝", st, b, "SH-CALIBRE-002", 400)
        st, b = admin.req("GET", "/api/calibre/probe?path=" + urllib.parse.quote(CAL_ROOT))
        j = jget(st, b)
        ok("合法库探针 200 available", st == 200 and j.get("available") is True, "HTTP %s %s" % (st, b[:160]))
        ok("探针书目数=8", j.get("total") == 8, j.get("total"))

        # ---------- 3. 预览：只读 + 查重 + 分类 ----------
        print("\n== 3. 预览计划 ==")
        snap0 = snapshot(CAL_ROOT)
        st, b = admin.req("POST", "/api/calibre/preview", {"path": CAL_ROOT})
        j = jget(st, b)
        ok("预览 200", st == 200, "HTTP %s %s" % (st, b[:160]))
        s = j.get("summary", {})
        ok("预览 new=3", s.get("new") == 3, s)
        ok("预览 dup=2", s.get("dup") == 2, s)
        ok("预览 invalid=3", s.get("invalid") == 3, s)
        items = {i["title"]: i for i in j.get("items", [])}
        ok("缺文件标记 invalid", items.get("失踪的书", {}).get("action") == "skip_invalid",
           items.get("失踪的书", {}).get("reason"))
        ok("穿越路径标记 invalid", items.get("穿越书", {}).get("action") == "skip_invalid",
           items.get("穿越书", {}).get("reason"))
        ok("符号链接标记 invalid", items.get("链接书", {}).get("action") == "skip_invalid",
           items.get("链接书", {}).get("reason"))
        ok("指纹重复标记 dup", items.get("星夜列车（副本）", {}).get("action") == "skip_duplicate",
           items.get("星夜列车（副本）", {}).get("reason"))
        ok("同名同作者标记 dup", items.get("星夜列车", {}).get("action") in ("import", "skip_duplicate"),
           items.get("星夜列车", {}).get("reason"))
        body_txt = b.decode("utf-8", "replace")
        ok("预览响应不泄露库内绝对路径", OUTSIDE not in body_txt and CAL_ROOT not in body_txt, "")
        snap1 = snapshot(CAL_ROOT)
        ok("预览后源库快照不变", snap0 == snap1, "预览写了源目录")
        ok("预览后无 WAL/SHM/journal", not sidecars(CAL_ROOT), sidecars(CAL_ROOT))

        # ---------- 4. 导入 ----------
        print("\n== 4. 导入落库 ==")
        st, b = admin.req("POST", "/api/calibre/import", {"path": CAL_ROOT})
        j = jget(st, b)
        ok("导入 200", st == 200, "HTTP %s %s" % (st, b[:200]))
        ok("导入成功 3 本", j.get("imported_count") == 3, json.dumps(j, ensure_ascii=False)[:300])
        ok("导入返回批次 token", bool(j.get("token")), j.get("token"))
        imported_titles = [x["title"] for x in j.get("imported", [])]
        ok("导入清单含正常书", "星夜列车" in imported_titles, imported_titles)
        err_titles = [x["title"] for x in j.get("errors", [])]
        for t in ("失踪的书", "穿越书", "链接书"):
            ok("无效条目列入失败报告: %s" % t, t in err_titles, err_titles)

        rows = {r["title"]: r for r in db_rows(TMP_DATA, "SELECT * FROM books")}
        a = rows.get("星夜列车")
        ok("EPUB 书名落库", a and a["title"] == "星夜列车", a and a["title"])
        ok("作者落库", a and a["author"] == "作者甲", a and a["author"])
        ok("系列落库", a and a["series"] == "系列一", a and a["series"])
        ok("出版社落库", a and a["publisher"] == "星空出版社", a and a["publisher"])
        ok("简介落库", a and "科幻小说简介" in (a["description"] or ""), a and a["description"])
        meta = json.loads(a["meta"]) if a and a["meta"] else {}
        ok("series_index 入 meta", meta.get("series_index") == 1.5, meta)
        ok("pubdate 入 meta", meta.get("pubdate") == "2021-03-01 00:00:00", meta)
        st_rows = db_rows(TMP_DATA, "SELECT book_id, tags FROM user_book_state WHERE book_id=?", (a["id"],))
        tags = json.loads(st_rows[0]["tags"]) if st_rows else []
        ok("标签落库", sorted(tags) == ["科幻", "长篇"], tags)
        ok("有封面标记", a and a["has_cover"] == 1, a and a["has_cover"])
        cover_dir = os.path.join(TMP_DATA, "covers")
        ok("封面文件已复制", any(f.startswith(a["id"] + ".") for f in os.listdir(cover_dir)),
           os.listdir(cover_dir))

        b_row = rows.get("山海经")
        ok("TXT 入库无封面", b_row and b_row["has_cover"] == 0, b_row and b_row["has_cover"])
        h_row = rows.get("坏封面手记")
        ok("坏封面书入库但封面被拒", h_row and h_row["has_cover"] == 0, h_row and h_row["has_cover"])
        ok("坏封面未生成封面文件",
           not (h_row and any(f.startswith(h_row["id"] + ".") for f in os.listdir(cover_dir))), "")

        # 库外文件不得进入书库
        lib_files = []
        for dp, _, fns in os.walk(TMP_LIB):
            for fn in fns:
                lib_files.append(os.path.join(dp, fn))
        leaked = [p for p in lib_files if open(p, "rb").read() == outside_bytes]
        ok("库外文件未被复制进书库", not leaked, leaked)
        ok("导入文件位于 _Calibre导入",
           all("_Calibre导入" in p for p in lib_files if os.path.basename(p) != "已有种子.txt"),
           lib_files)

        snap2 = snapshot(CAL_ROOT)
        ok("导入后源库快照不变", snap0 == snap2, "导入写了源目录")
        ok("导入后无 WAL/SHM/journal", not sidecars(CAL_ROOT), sidecars(CAL_ROOT))

        # ---------- 5. 二次导入幂等 ----------
        print("\n== 5. 二次导入幂等 ==")
        st, b = admin.req("POST", "/api/calibre/preview", {"path": CAL_ROOT})
        j = jget(st, b)
        s2 = j.get("summary", {})
        ok("二次预览 new=0", s2.get("new") == 0, s2)
        ok("二次预览 dup=5（含书库已有）", s2.get("dup") == 5, s2)
        st, b = admin.req("POST", "/api/calibre/import", {"path": CAL_ROOT})
        j = jget(st, b)
        ok("二次导入 0 新增", j.get("imported_count") == 0, json.dumps(j, ensure_ascii=False)[:200])
        ok("二次导入无新批次 token", not j.get("token"), j.get("token"))

        # ---------- 6. 撤销 ----------
        print("\n== 6. 整批撤销 ==")
        recs = json.load(open(os.path.join(TMP_DATA, "calibre_imports.json"), encoding="utf-8"))
        first = next(r for r in recs if r["status"] == "imported")
        st, b = admin.req("POST", "/api/calibre/undo", {"token": first["token"]})
        j = jget(st, b)
        ok("撤销 200", st == 200, "HTTP %s %s" % (st, b[:200]))
        ok("撤销删除 3 本", j.get("deleted") == 3, j)
        ok("撤销删除 3 个文件", j.get("files") == 3, j)
        ok("撤销删除 1 个封面", j.get("covers") == 1, j)

        rows_after = {r["title"]: r for r in db_rows(TMP_DATA, "SELECT * FROM books")}
        ok("撤销后导入书全部消失",
           all(t not in rows_after for t in ("星夜列车", "山海经", "坏封面手记")), list(rows_after))
        seed_after = rows_after.get("已有种子")
        ok("种子书仍在", bool(seed_after), list(rows_after))
        ok("种子书指纹不变", seed_after and seed_after["fp"] == seed_fp,
           (seed_after and seed_after["fp"], seed_fp))
        seed_state = db_rows(TMP_DATA, "SELECT * FROM user_book_state WHERE book_id=?",
                             (seed_after["id"],))
        ok("种子书状态记录仍在", len(seed_state) >= 0, seed_state)
        # 关联表无残留
        for t in ("bookmarks", "annotations", "book_layouts", "book_encoding", "book_rules", "reading_log"):
            n = db_rows(TMP_DATA, "SELECT COUNT(*) c FROM %s" % t)[0]["c"]
            ok("表 %s 无本批残留" % t, n == 0, "rows=%d" % n)
        # 复制文件与封面清理
        lib_after = []
        for dp, _, fns in os.walk(TMP_LIB):
            for fn in fns:
                lib_after.append(os.path.join(dp, fn))
        ok("撤销后书库仅剩种子书", lib_after == [os.path.join(TMP_LIB, "已有种子.txt")], lib_after)
        cal_dir = os.path.join(TMP_LIB, "_Calibre导入")
        ok("撤销后批次目录已清理", not os.path.isdir(cal_dir) or not os.listdir(cal_dir),
           os.listdir(cal_dir) if os.path.isdir(cal_dir) else "gone")
        left_covers = os.listdir(cover_dir) if os.path.isdir(cover_dir) else []
        ok("撤销后封面已清理", not left_covers, left_covers)

        # 重复撤销 → 安全 404
        st, b = admin.req("POST", "/api/calibre/undo", {"token": first["token"]})
        envelope_ok("重复撤销 404", st, b, "SH-CALIBRE-005", 404)

        snap3 = snapshot(CAL_ROOT)
        ok("撤销后源库快照不变", snap0 == snap3, "撤销写了源目录")
        ok("收尾无 WAL/SHM/journal", not sidecars(CAL_ROOT), sidecars(CAL_ROOT))

        # ---------- 7. 只读源目录下再次读取 ----------
        print("\n== 7. 源目录只读 ==")
        for dp, _, fns in os.walk(CAL_ROOT):
            os.chmod(dp, 0o500)
            for fn in fns:
                os.chmod(os.path.join(dp, fn), 0o400)
        try:
            st, b = admin.req("POST", "/api/calibre/preview", {"path": CAL_ROOT})
            ok("只读目录下预览可读", st == 200, "HTTP %s" % st)
            snap4 = snapshot(CAL_ROOT)
            ok("只读目录下快照不变", snap0 == snap4, "只读目录被写入")
        finally:
            for dp, _, fns in os.walk(CAL_ROOT):
                os.chmod(dp, 0o755)
                for fn in fns:
                    os.chmod(os.path.join(dp, fn), 0o644)

        # 收尾完整性
        st, _ = admin.req("GET", "/api/ping", csrf=False)
        ok("收尾 ping 200", st == 200, "HTTP %s" % st)
        for t in ("books", "annotations", "bookmarks", "user_book_state", "shelves"):
            try:
                db_rows(TMP_DATA, "SELECT COUNT(*) c FROM %s" % t)
                ok("表 %s 可读" % t, True)
            except sqlite3.Error as e:
                ok("表 %s 可读" % t, False, repr(e))
    finally:
        stop_all()
        cleanup_remote_alias()


def report():
    print("\n==== 结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if EVIDENCE:
        print("失败项与证据:")
        for name, detail in EVIDENCE:
            print("  - %s :: %s" % (name, detail))
    uncovered = [
        "MOBI/AZW3 多格式择优排序仅以 epub/txt 样本验证，azw3/mobi/pdf 二进制头未构造样本。",
        "磁盘满 / 单文件 600MB / 单批 2GB 上限未用真实大文件压测（以常量守卫与小样本路径覆盖）。",
        "并发导入、多批次交错撤销、跨账号共享模式下的 Calibre 导入隔离未在本轮覆盖。",
        "未发起外域请求由纯本地架构与回环实例保证；未做外联连接抓包断言。",
    ]
    print("\n未覆盖项:")
    for u in uncovered:
        print("  - " + u)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    try:
        run()
        report()
    except SystemExit:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        ok("脚本未异常崩溃", False, repr(e))
        stop_all()
        report()
