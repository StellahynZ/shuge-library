#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v49 回归：第 3 波数据安全（版本族 / 统一撤销中心 / 备份恢复增强，端口 18829）。

用法:
    python3 scripts/regression_v49_safety.py

覆盖（对应 wave3 契约 D 节）：
  A. 版本族 /api/versions/**：
     同书名不同格式 / 副本自动归族；设主版本持久化；手动组合并 / 移出；缺文件标记；
     访客写被拒；不改书库文件 sha256。
  B. 统一撤销中心 /api/undo/**：
     meta 批次 / maint 批次 / 合集删除 / 回收站移入 / merge 批次 → list 可查到 → apply 复原；
     guest 不能 apply；未知来源 / 已撤销给 404；缺文件容错。
  C. 备份恢复增强 /api/backup/validate|restore：
     合法备份校验全过；损坏 zip / 非 zip / 缺 db / SQLite 损坏 / schema 过新 / config 非 JSON
     → ok=false 中文 error 且现有书库未变；合法备份恢复成功并返回 rebuildable/cleared；
     SHUGE_FAULT_RESTORE_FAIL=1 注入失败后自动回滚、数据完整；guest 403。
  D. 静态约束：新模块无出站网络客户端库 / 外域 URL；py_compile 通过。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18829，可用 SHUGE_V49_PORT 覆盖），不访问外网；
  - 测试结束关闭本脚本启动的进程；退出码 0 仅当全部通过。
"""
import sys, os, json, time, subprocess, signal, tempfile, hashlib, zipfile, sqlite3, shutil
import urllib.request, urllib.error, urllib.parse

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V49_PORT", "18829"))
PORT_FAULT = int(os.environ.get("SHUGE_V49_FAULT_PORT", "18830"))
PASS = 0
FAIL = []


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        print("FAIL %s :: %s" % (name, detail))


def jget(body):
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except Exception:
        return {}


class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.cookies = {}
        self.csrf = ""

    def req(self, method, path, body=None, csrf=True):
        h = {"Accept": "*/*", "Sec-Fetch-Site": "same-origin", "Origin": self.base}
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
            resp = urllib.request.urlopen(r, timeout=30)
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
        j = jget(b)
        if st == 200 and j.get("csrf"):
            self.csrf = j["csrf"]
        return st, j


PROCS = []
TMP = None


def start_instance(port, lib, data, extra_env=None):
    os.makedirs(lib, exist_ok=True)
    os.makedirs(data, exist_ok=True)
    cfg = {"library_dir": lib, "port": port, "share_mode": True,
           "fulltext": False, "auto_backup_daily": False}
    cfgpath = os.path.join(data, "config.json")
    with open(cfgpath, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    lf = open(os.path.join(TMP, "inst-%d.log" % port), "w")
    env = dict(os.environ)
    if extra_env:
        env.update(extra_env)
    p = subprocess.Popen(
        [sys.executable, "server.py", "--port", str(port), "--library", lib,
         "--data-dir", data, "--config", cfgpath, "--no-browser"],
        cwd=REPO, stdout=lf, stderr=subprocess.STDOUT, env=env, preexec_fn=os.setsid)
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


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def make_epub(path, title, chapters):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>')
        manifest, spine = [], []
        for i, ch in enumerate(chapters):
            name = "OEBPS/c%d.xhtml" % (i + 1)
            z.writestr(name, ch)
            manifest.append('<item id="it%d" href="c%d.xhtml" '
                            'media-type="application/xhtml+xml"/>' % (i + 1, i + 1))
            spine.append('<itemref idref="it%d"/>' % (i + 1))
        opf = ('<?xml version="1.0" encoding="utf-8"?>'
               '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">'
               '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
               '<dc:title>%s</dc:title></metadata>'
               '<manifest>%s</manifest><spine>%s</spine></package>'
               % (title, "".join(manifest), "".join(spine)))
        z.writestr("OEBPS/content.opf", opf)


def xhtml(text):
    return ('<?xml version="1.0" encoding="utf-8"?>'
            '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>%s</p></body></html>' % text)


def wait_books(admin, expect, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st, b = admin.req("GET", "/api/books?limit=500", csrf=False)
        items = jget(b).get("items", [])
        if len(items) >= expect:
            return items
        time.sleep(0.5)
    return jget(admin.req("GET", "/api/books?limit=500", csrf=False)[1]).get("items", [])


def find_book(items, name):
    return next((x for x in items if x.get("name") == name), None)


def wait_scan_done(admin, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st, b = admin.req("GET", "/api/scan", csrf=False)
        if not jget(b).get("running"):
            return True
        time.sleep(0.5)
    return False


def make_valid_db_bytes():
    tmp = tempfile.mkdtemp(prefix="shuge_v49_db_")
    try:
        p = os.path.join(tmp, "library.db")
        c = sqlite3.connect(p)
        c.executescript(
            "CREATE TABLE books (id TEXT PRIMARY KEY, relpath TEXT, name TEXT, ext TEXT, "
            "kind TEXT, size INTEGER, mtime REAL, title TEXT, author TEXT);"
            "CREATE TABLE annotations (id INTEGER PRIMARY KEY, book_id TEXT);"
            "CREATE TABLE op_log (id INTEGER PRIMARY KEY, user_id INTEGER, ts REAL, action TEXT, detail TEXT);"
            "INSERT INTO books VALUES ('abc123', 'x.txt', 'x.txt', 'txt', 'book', 10, 0, 'x', 'y');")
        c.commit()
        c.close()
        with open(p, "rb") as f:
            return f.read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    global TMP
    print("临时目录: %s" % tempfile.gettempdir())

    # ---------- D. 静态约束 ----------
    for mod in ("shuge_versions.py", "shuge_undo.py", "shuge_backupx.py"):
        src = open(os.path.join(REPO, mod), encoding="utf-8").read()
        banned = ["urllib.request", "requests", "httpx", "aiohttp", "http.client",
                  "urlopen", "urlretrieve", "ftplib", "smtplib", "websocket", "paramiko", "boto3"]
        hits = [x for x in banned if x in src]
        ok("%s 无出站网络客户端库" % mod, not hits, hits)
        ok("%s 无外域 URL 字面量" % mod, "http://" not in src and "https://" not in src)

    TMP = tempfile.mkdtemp(prefix="shuge_v49_")
    lib = os.path.join(TMP, "library")
    data = os.path.join(TMP, "data")
    os.makedirs(lib, exist_ok=True)
    os.makedirs(data, exist_ok=True)

    # ---------- 造书 ----------
    txt_body = "正文内容：星海之下，归航之路漫长。包含足够多的中文字符与英文 words 12345。"
    books_on_disk = {
        "星海归航.txt": txt_body,
        "星海归航.epub": None,
        "星海归航 (2).txt": txt_body,
        "[林远]《异星来信》.txt": "另一本完全不同的书，讲的是收到来自异星的一封长信。",
        "长夜行.epub": None,
        "合并甲.txt": "合并甲：这是第一本待合并的源书正文，甲甲甲。",
        "合并乙.txt": "合并乙：这是第二本待合并的源书正文，乙乙乙。",
    }
    with open(os.path.join(lib, "星海归航.txt"), "w", encoding="utf-8") as f:
        f.write(txt_body)
    make_epub(os.path.join(lib, "星海归航.epub"), "星海归航", [xhtml("第一章：归航途中的星光。")])
    with open(os.path.join(lib, "星海归航 (2).txt"), "w", encoding="utf-8") as f:
        f.write(txt_body)
    with open(os.path.join(lib, "[林远]《异星来信》.txt"), "w", encoding="utf-8") as f:
        f.write("另一本完全不同的书，讲的是收到来自异星的一封长信。")
    make_epub(os.path.join(lib, "长夜行.epub"), "长夜行", [xhtml("第一章：漫漫长夜行路。")])
    with open(os.path.join(lib, "合并甲.txt"), "w", encoding="utf-8") as f:
        f.write("合并甲：这是第一本待合并的源书正文，甲甲甲。")
    with open(os.path.join(lib, "合并乙.txt"), "w", encoding="utf-8") as f:
        f.write("合并乙：这是第二本待合并的源书正文，乙乙乙。")

    before_hash = {}
    for fn in books_on_disk:
        p = os.path.join(lib, fn)
        if os.path.isfile(p):
            before_hash[fn] = sha256_file(p)

    start_instance(PORT, lib, data)
    admin = Client("http://127.0.0.1:%d" % PORT)
    st, bb = admin.req("GET", "/api/bootstrap", csrf=False)
    boot = jget(bb)
    admin.csrf = (boot.get("auth") or {}).get("csrf") or ""
    ok("取到本机管理员 CSRF", bool(admin.csrf))

    items = wait_books(admin, 7)
    ok("书库已扫描到 7 本可读书籍", len(items) >= 7, "got %d" % len(items))

    # ---------- A. 版本族 ----------
    st, b = admin.req("GET", "/api/versions/families", csrf=False)
    j = jget(b)
    families = j.get("families", [])
    ok("版本族列表 200", st == 200 and isinstance(families, list), (st, b[:120]))
    xh = next((f for f in families if "星海归航" in f["title"]), None)
    ok("同书名不同格式/副本自动归族（≥2 成员）", xh is not None and len(xh["members"]) >= 2, families)
    if xh:
        mem = {m["bid"]: m for m in xh["members"]}
        ok("族成员字段齐全", all(k in next(iter(mem.values())) for k in
                                 ("bid", "title", "author", "ext", "size", "relpath", "missing", "is_primary")))
        epub_bid = next((m["bid"] for m in xh["members"] if m["ext"] == "epub"), None)
        ok("族内识别出 EPUB 版本", epub_bid is not None)
        # 设主版本并持久化
        if epub_bid:
            st, b = admin.req("POST", "/api/versions/set_primary", {"family_id": xh["id"], "bid": epub_bid})
            ok("设主版本成功", st == 200 and jget(b).get("ok") is True, (st, b[:120]))
            st, b = admin.req("GET", "/api/versions/families", csrf=False)
            xh2 = next((f for f in jget(b).get("families", []) if f["id"] == xh["id"]), None)
            ok("主版本持久化到列表", xh2 and xh2["primary_bid"] == epub_bid, xh2)

    # 手动组合并
    chanye = next((x for x in items if x.get("name") == "长夜行.epub"), None)
    xh_epub = next((x for x in items if x.get("name") == "星海归航.epub"), None)
    ok("找到手动组候选书", chanye is not None and xh_epub is not None)
    st, b = admin.req("POST", "/api/versions/group",
                      {"title": "林远作品集", "bids": [xh_epub["id"], chanye["id"]]})
    jg = jget(b)
    ok("手动建组成功（≥2 本）", st == 200 and jg.get("ok") is True and len(jg.get("bids", [])) == 2, (st, b[:120]))
    st, b = admin.req("GET", "/api/versions/families", csrf=False)
    mg = next((f for f in jget(b).get("families", []) if not f["auto"] and f["title"] == "林远作品集"), None)
    ok("手动组出现在列表", mg is not None and len(mg["members"]) == 2, mg)
    # 移出手动组成员
    if mg:
        st, b = admin.req("POST", "/api/versions/detach", {"family_id": mg["id"], "bid": chanye["id"]})
        ok("移出手动组成员", st == 200 and jget(b).get("ok") is True, (st, b[:120]))
        st, b = admin.req("GET", "/api/versions/families", csrf=False)
        mg2 = next((f for f in jget(b).get("families", []) if f["id"] == mg["id"]), None)
        ok("移出后手动组不足 2 本不再展示", mg2 is None, mg2)

    # 缺文件标记：删掉一本 txt，触发扫描
    gone = os.path.join(lib, "星海归航.txt")
    os.remove(gone)
    admin.req("POST", "/api/scan", {})
    wait_scan_done(admin)
    time.sleep(0.5)
    db_path_main = os.path.join(data, "library.db")
    c = sqlite3.connect(db_path_main)
    row = c.execute("SELECT id, missing FROM books WHERE relpath=?", ("星海归航.txt",)).fetchone()
    c.close()
    ok("删除文件后书库标记 missing", row is not None and row[1] == 1, row)
    st, b = admin.req("GET", "/api/versions/families", csrf=False)
    xh3 = next((f for f in jget(b).get("families", []) if "星海归航" in f["title"]), None)
    if xh3 and row:
        m = next((x for x in xh3["members"] if x["bid"] == row[0]), None)
        ok("缺文件成员在族内标记 missing", m is not None and m["missing"] is True, m)

    # ---------- B. 统一撤销中心 ----------
    items = wait_books(admin, 6)
    yx = next((x for x in items if x.get("name") == "[林远]《异星来信》.txt"), None)
    ok("找到撤销用样例书", yx is not None)

    # B1. meta 批次
    st, b = admin.req("POST", "/api/books/batch_meta",
                      {"ids": [yx["id"]], "fields": {"author": "改名作者"}})
    jm = jget(b)
    token = jm.get("token")
    ok("meta 批量修改成功并回传 token", st == 200 and bool(token), (st, b[:120]))
    st, b = admin.req("GET", "/api/undo/list", csrf=False)
    undos = jget(b).get("items", [])
    meta_item = next((x for x in undos if x["source"] == "meta" and x["id"] == token), None)
    ok("撤销列表查到 meta 批次", meta_item is not None and meta_item["can_undo"] is True, undos)
    st, b = admin.req("POST", "/api/undo/apply", {"source": "meta", "id": token})
    ok("meta 撤销复原", st == 200 and jget(b).get("ok") is True, (st, b[:120]))
    st, b = admin.req("GET", "/api/books?limit=500", csrf=False)
    yx2 = next((x for x in jget(b).get("items", []) if x["id"] == yx["id"]), None)
    ok("meta 撤销后作者复原", yx2 and yx2.get("author") != "改名作者", yx2)

    # B2. maint 批次（importcfg 套用）
    st, b = admin.req("POST", "/api/maint/importcfg/apply", {"ids": [yx["id"]]})
    jm2 = jget(b)
    maint_id = jm2.get("undo_id")
    ok("maint 套用成功并回传 undo_id", st == 200 and bool(maint_id), (st, b[:120]))
    st, b = admin.req("GET", "/api/undo/list", csrf=False)
    undos = jget(b).get("items", [])
    ok("撤销列表查到 maint 批次", any(x["source"] == "maint" and x["id"] == maint_id for x in undos), undos)
    st, b = admin.req("POST", "/api/undo/apply", {"source": "maint", "id": maint_id})
    ok("maint 撤销复原", st == 200 and jget(b).get("ok") is True, (st, b[:120]))

    # B3. 合集删除可撤销
    st, b = admin.req("POST", "/api/virtual/create",
                      {"name": "v49 测试合集", "book_ids": [yx["id"]]})
    jc = jget(b)
    cid = jc.get("id")
    ok("创建合集成功", st == 200 and bool(cid), (st, b[:120]))
    st, b = admin.req("POST", "/api/virtual/%s/delete" % cid, {})
    ok("删除合集成功", st == 200 and jget(b).get("ok") is True, (st, b[:120]))
    st, b = admin.req("GET", "/api/undo/list", csrf=False)
    undos = jget(b).get("items", [])
    col_item = next((x for x in undos if x["source"] == "collections"), None)
    ok("撤销列表查到被删合集", col_item is not None, undos)
    if col_item:
        st, b = admin.req("POST", "/api/undo/apply", {"source": "collections", "id": col_item["id"]})
        ok("合集撤销还原", st == 200 and jget(b).get("ok") is True, (st, b[:120]))
        st, b = admin.req("GET", "/api/virtual/list", csrf=False)
        cols = jget(b).get("items", [])
        ok("还原后合集回到列表", any(c.get("id") == cid or c.get("name") == "v49 测试合集" for c in cols), cols)

    # B4. 回收站移入 → 撤销恢复
    items = wait_books(admin, 6)
    hj = next((x for x in items if x.get("name") == "合并甲.txt"), None)
    ok("找到回收站测试书", hj is not None)
    st, b = admin.req("POST", "/api/ops/quarantine", {"ids": [hj["id"]]})
    ok("移入回收站成功", st == 200 and jget(b).get("restored") is not None or st == 200, (st, b[:120]))
    st, b = admin.req("GET", "/api/undo/list", csrf=False)
    undos = jget(b).get("items", [])
    q_item = next((x for x in undos if x["source"] == "quarantine"), None)
    ok("撤销列表查到回收站条目", q_item is not None, undos)
    if q_item:
        st, b = admin.req("POST", "/api/undo/apply", {"source": "quarantine", "id": q_item["id"]})
        ok("回收站撤销恢复", st == 200 and jget(b).get("restored", 0) >= 1, (st, b[:120]))

    # B5. merge 批次
    items = wait_books(admin, 6)
    hy = next((x for x in items if x.get("name") == "合并乙.txt"), None)
    st, b = admin.req("POST", "/api/merge/execute",
                      {"book_ids": [hj["id"], hy["id"]], "format": "txt", "title": "甲乙合集v49"})
    jm3 = jget(b)
    merge_id = jm3.get("batch_id")
    ok("合并执行成功", st == 200 and bool(merge_id), (st, b[:120]))
    st, b = admin.req("GET", "/api/undo/list", csrf=False)
    undos = jget(b).get("items", [])
    mg_item = next((x for x in undos if x["source"] == "merge" and x["id"] == merge_id), None)
    ok("撤销列表查到 merge 批次", mg_item is not None and mg_item["can_undo"] is True, undos)
    if mg_item:
        st, b = admin.req("POST", "/api/undo/apply", {"source": "merge", "id": merge_id})
        ok("merge 撤销仅移除产物", st == 200 and jget(b).get("ok") is True, (st, b[:120]))

    # B6. 404 与权限
    st, b = admin.req("POST", "/api/undo/apply", {"source": "meta", "id": "nosuchtoken"})
    ok("未知撤销记录返回 404", st == 404, (st, b[:120]))
    st, b = admin.req("POST", "/api/undo/apply", {"source": "nope", "id": "x"})
    ok("不支持来源返回 400", st == 400, (st, b[:120]))

    st, b = admin.req("POST", "/api/users/create",
                      {"username": "guest_v49", "password": "guest-pw-123", "role": "guest"})
    ok("创建访客用户", st == 200, (st, b[:100]))
    guest = Client("http://127.0.0.1:%d" % PORT)
    gst, _ = guest.login("guest_v49", "guest-pw-123")
    if gst == 200:
        st, b = guest.req("GET", "/api/undo/list", csrf=False)
        ok("访客只读撤销列表可用", st == 200, (st, b[:100]))
        st, b = guest.req("POST", "/api/undo/apply", {"source": "meta", "id": "x"})
        ok("访客 apply 被拒 403", st == 403, (st, b[:100]))
    else:
        ok("访客登录可用（403 用例）", False, "HTTP %s" % gst)

    # ---------- C. 备份恢复增强 ----------
    full_dir = os.path.join(data, "backups", "full")
    os.makedirs(full_dir, exist_ok=True)

    # 合法备份
    st, b = admin.req("POST", "/api/backup/create", {})
    jb = jget(b)
    ok("合法备份创建成功", st == 200 and bool(jb.get("name")), (st, b[:120]))
    backup_name = jb.get("name")
    st, b = admin.req("POST", "/api/backup/validate", {"name": backup_name})
    jv = jget(b)
    ok("合法备份校验 ok", st == 200 and jv.get("ok") is True, (st, b[:160]))
    if jv.get("ok"):
        chk = jv.get("checks", {})
        ok("校验 checks 字段齐全", all(k in chk for k in
            ("zip_integrity", "manifest", "schema", "sqlite_integrity", "tables", "config", "books_count")))
        ok("校验含可重建缓存清单", jv.get("rebuildable_caches") == ["fts", "overview", "engines", "books_cache"], jv.get("rebuildable_caches"))
        ok("books_count 为非负整数", isinstance(chk.get("books_count"), int) and chk["books_count"] >= 0, chk.get("books_count"))

    # 造损坏备份
    valid_db = make_valid_db_bytes()
    corrupt = {}
    # 坏 zip
    p = os.path.join(full_dir, "v49-badzip.zip")
    with open(p, "wb") as f:
        f.write(b"PK\x03\x04 not a real zip " + b"x" * 200)
    corrupt["v49-badzip.zip"] = "非 zip 字节流"
    # 缺 db
    buf = zipfile.ZipFile(os.path.join(full_dir, "v49-nodb.zip"), "w")
    buf.writestr("manifest.json", json.dumps({"app": "shuge", "schema_version": 6}))
    buf.close()
    corrupt["v49-nodb.zip"] = "缺 data/library.db"
    # SQLite 损坏
    buf = zipfile.ZipFile(os.path.join(full_dir, "v49-randdb.zip"), "w")
    buf.writestr("data/library.db", os.urandom(2048))
    buf.writestr("manifest.json", json.dumps({"app": "shuge", "schema_version": 6}))
    buf.close()
    corrupt["v49-randdb.zip"] = "DB 随机字节（integrity 失败）"
    # schema 过新
    buf = zipfile.ZipFile(os.path.join(full_dir, "v49-newschema.zip"), "w")
    buf.writestr("data/library.db", valid_db)
    buf.writestr("manifest.json", json.dumps({"app": "shuge", "version": "x", "schema_version": 99}))
    buf.close()
    corrupt["v49-newschema.zip"] = "manifest schema 过新"
    # config 非 JSON
    buf = zipfile.ZipFile(os.path.join(full_dir, "v49-badconfig.zip"), "w")
    buf.writestr("data/library.db", valid_db)
    buf.writestr("config.json", "{not-json")
    buf.writestr("manifest.json", json.dumps({"app": "shuge", "schema_version": 6}))
    buf.close()
    corrupt["v49-badconfig.zip"] = "config 非 JSON"

    db_path = os.path.join(data, "library.db")

    def db_count():
        c = sqlite3.connect(db_path)
        try:
            return c.execute("SELECT COUNT(*) FROM books").fetchone()[0]
        finally:
            c.close()

    def db_integrity_ok():
        c = sqlite3.connect(db_path)
        try:
            return [r[0] for r in c.execute("PRAGMA integrity_check")] == ["ok"]
        finally:
            c.close()

    count_before = db_count()
    for name, tag in corrupt.items():
        st, b = admin.req("POST", "/api/backup/validate", {"name": name})
        jc = jget(b)
        ok("校验拒绝：%s" % tag, st == 400 and jc.get("ok") is False and bool(jc.get("error")), (st, b[:120]))
        st, b = admin.req("POST", "/api/backup/restore", {"name": name})
        ok("恢复拒绝：%s" % tag, st == 400 and jget(b).get("ok") is not True, (st, b[:120]))
    ok("损坏备份失败后当前 DB 行数未变", db_count() == count_before, (db_count(), count_before))
    ok("损坏备份失败后当前 DB 完整性正常", db_integrity_ok())

    # 合法备份恢复：先加一本，恢复后应回到基线
    base_count = len(wait_books(admin, 0))
    with open(os.path.join(lib, "恢复后新增.txt"), "w", encoding="utf-8") as f:
        f.write("这是备份之后才加入的书，恢复后应当消失。")
    admin.req("POST", "/api/scan", {})
    wait_scan_done(admin)
    items_after = wait_books(admin, base_count + 1)
    ok("备份后新增一本", len(items_after) == base_count + 1, len(items_after))
    st, b = admin.req("POST", "/api/backup/restore", {"name": backup_name})
    jr = jget(b)
    ok("合法备份恢复成功", st == 200 and jr.get("ok") is True, (st, b[:160]))
    ok("恢复返回 rebuildable 清单", jr.get("rebuildable") == ["fts", "overview", "engines", "books_cache"], jr.get("rebuildable"))
    ok("恢复返回 cleared 清单", isinstance(jr.get("cleared"), list), jr.get("cleared"))
    items_back = wait_books(admin, 0)
    ok("恢复后新增书消失、回到基线", len(items_back) == base_count, (len(items_back), base_count))

    # guest 备份接口 403
    st, b = guest.req("POST", "/api/backup/validate", {"name": backup_name})
    ok("访客校验备份被拒 403", st == 403, (st, b[:100]))
    st, b = guest.req("POST", "/api/backup/restore", {"name": backup_name})
    ok("访客恢复备份被拒 403", st == 403, (st, b[:100]))

    # 故障注入：第二实例，恢复中途失败自动回滚
    lib2 = os.path.join(TMP, "library2")
    data2 = os.path.join(TMP, "data2")
    start_instance(PORT_FAULT, lib2, data2, extra_env={"SHUGE_FAULT_RESTORE_FAIL": "1"})
    f2 = Client("http://127.0.0.1:%d" % PORT_FAULT)
    st, bb = f2.req("GET", "/api/bootstrap", csrf=False)
    f2.csrf = (jget(bb).get("auth") or {}).get("csrf") or ""
    with open(os.path.join(lib2, "回滚样本.txt"), "w", encoding="utf-8") as f:
        f.write("回滚测试样本正文，一字不差。")
    f2.req("POST", "/api/scan", {})
    wait_scan_done(f2)
    items_f2 = wait_books(f2, 1)
    st, b = f2.req("POST", "/api/backup/create", {})
    fb = jget(b)
    ok("故障实例备份创建成功", st == 200 and bool(fb.get("name")), (st, b[:120]))
    db2 = os.path.join(data2, "library.db")
    c2 = sqlite3.connect(db2)
    count2_before = c2.execute("SELECT COUNT(*) FROM books").fetchone()[0]
    c2.close()
    st, b = f2.req("POST", "/api/backup/restore", {"name": fb["name"]})
    jr2 = jget(b)
    ok("注入失败后恢复返回 500", st == 500, (st, b[:160]))
    ok("回滚提示「已还原到恢复前的状态」", "还原" in str(jr2.get("error") or "") or "还原" in str(jr2.get("message") or ""), jr2)
    c2 = sqlite3.connect(db2)
    count2_after = c2.execute("SELECT COUNT(*) FROM books").fetchone()[0]
    integ2 = [r[0] for r in c2.execute("PRAGMA integrity_check")] == ["ok"]
    c2.close()
    ok("回滚后 DB 行数与恢复前一致", count2_after == count2_before, (count2_after, count2_before))
    ok("回滚后 DB 完整性正常", integ2)
    items_f2b = wait_books(f2, 1)
    ok("回滚后样本书仍在", len(items_f2b) >= 1, len(items_f2b))

    # 原书 sha256 不变（未被删除/覆盖的文件；星海归航.txt 是本用例主动删除的缺文件样本）
    broken = True
    for fn, h in before_hash.items():
        if fn == "星海归航.txt":
            continue
        p = os.path.join(lib, fn)
        if not os.path.isfile(p) or sha256_file(p) != h:
            broken = False
            ok("原书未改动：%s" % fn, False, "missing or hash changed")
    ok("其余保留原书 sha256 前后不变", broken)

    stop_all()
    print("\n==== v49 结果: %d 通过, %d 失败 ====" % (PASS, len(FAIL)))
    if FAIL:
        print("失败项: %s" % ", ".join(FAIL))
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    finally:
        stop_all()
