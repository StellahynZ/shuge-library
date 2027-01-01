#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v43 回归：P2 逻辑整本 / 虚拟合集（/api/virtual/**）。

用法:
    python3 scripts/regression_v43_virtual.py

覆盖:
  1) 静态约束：shuge_books.py 不含外联客户端库 / 外域 URL；
  2) 自动分组建议：按书名 / 系列归组，卷号抽取与自然排序，作者隔离，关键词过滤；
  3) 正常流程：创建合集（book_ids 与 items 两种入参）、详情、改名改描述、
     成员 set/add/remove/reorder、连续阅读上一本/下一本、删除合集；
  4) 入参校验：空名、空书单、不存在的书、超限、reorder 非排列、封面书不存在；
  5) 权限拒绝：未登录 401、访客 403；
  6) 不破坏原书：删除合集后原书仍在书库；合集定义落盘 collections.json；
     错误信封中文人话 + SH- 码 + rid，无堆栈 / 路径泄露。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18823，可用 SHUGE_V43_PORT 覆盖）；
  - 零外联、零遥测、仅标准库；测试结束关闭本脚本启动的进程；退出码 0 仅全部通过。
"""
import hashlib
import sys, os, json, time, subprocess, signal, tempfile, shutil
import urllib.request, urllib.error, urllib.parse, zipfile

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V43_PORT", "18823"))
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


LEAK_PAT = ("traceback", "sqlite3", "operationalerror", "no such table", "no such column",
            "keyerror", "typeerror", "valueerror", "attributeerror", "indexerror",
            "filenotfound", "permissionerror", "oserror", " at 0x", "<class ",
            "/home/", "/usr/", ".py\"", "errno ", "integrity_check", "user_version")


def envelope_ok(name, st, body, expect_code=None, expect_http=None):
    if st < 400:
        ok(name, False, "期望错误响应，实际 %s" % st)
        return None
    j = jget(body)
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
        j = jget(b)
        if st == 200 and j.get("csrf"):
            self.csrf = j["csrf"]
        return st, j


PROCS = []
TMP = None


def start_instance(port, lib, data):
    os.makedirs(lib, exist_ok=True)
    os.makedirs(data, exist_ok=True)
    cfg = {"library_dir": lib, "port": port, "share_mode": True,
           "fulltext": False, "auto_backup_daily": False}
    cfgpath = os.path.join(data, "config.json")
    with open(cfgpath, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    lf = open(os.path.join(TMP, "inst-%d.log" % port), "w")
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


def wait_books(admin, expect, timeout=30):
    t0 = time.time()
    items = []
    while time.time() - t0 < timeout:
        st, jb = admin.req("GET", "/api/books?limit=500", csrf=False)
        items = jget(jb).get("items", [])
        if len(items) >= expect:
            return items
        time.sleep(0.5)
    return items


def _uuid_hex(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()[:12]


def make_epub(path, title, author, series=""):
    meta_series = ('<meta name="series" content="%s"/>' % series) if series else ""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<dc:title>%s</dc:title><dc:creator>%s</dc:creator>'
                   '<dc:language>zh</dc:language><dc:identifier id="id">urn:uuid:%s</dc:identifier>'
                   '%s</metadata><manifest><item id="ncx" href="toc.ncx" '
                   'media-type="application/x-dtbncx+xml"/><item id="c1" href="c1.xhtml" '
                   'media-type="application/xhtml+xml"/></manifest>'
                   '<spine toc="ncx"><itemref idref="c1"/></spine></package>'
                   % (title, author, _uuid_hex(title), meta_series))
        z.writestr("OEBPS/toc.ncx",
                   '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
                   '<head><meta name="dtb:uid" content="urn:uuid:1"/></head>'
                   '<docTitle><text>%s</text></docTitle>'
                   '<navMap><navPoint id="n1" playOrder="1">'
                   '<navLabel><text>第一章</text></navLabel><content src="c1.xhtml"/></navPoint></navMap></ncx>'
                   % title)
        z.writestr("OEBPS/c1.xhtml",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>第一章</title></head>'
                   '<body><h1>第一章</h1><p>%s 正文内容，用于虚拟合集回归测试。</p></body></html>' % title)


def main():
    global TMP
    print("临时目录: %s" % tempfile.gettempdir())

    # ---------- 1. 静态约束 ----------
    src = open(os.path.join(REPO, "shuge_books.py"), encoding="utf-8").read()
    banned = ["urllib.request", "urllib.error", "requests", "httpx", "aiohttp",
              "http.client", "socket", "urlopen", "urlretrieve", "websocket", "ftplib", "smtplib"]
    hits = [b for b in banned if b in src]
    ok("shuge_books.py 不含外联客户端库", not hits, hits)
    ok("shuge_books.py 不含外域 http(s) 字面量", "http://" not in src and "https://" not in src)
    ok("shuge_books.py 模块级写锁存在", "threading.Lock()" in src)
    ok("shuge_books.py 原子替换落盘", "os.replace" in src and ".tmp" in src)

    TMP = tempfile.mkdtemp(prefix="shuge_v43_")
    try:
        lib = os.path.join(TMP, "library")
        data = os.path.join(TMP, "data")
        os.makedirs(lib, exist_ok=True)
        os.makedirs(data, exist_ok=True)

        # 种子书：A 组按书名归组（星海传说，4 种卷册写法）；B 组按系列归组（旧案集）；外加孤本
        txt_a = [
            "星海传说 第1卷.txt", "星海传说 第2卷.txt",
            "星海传说 Vol.3.txt", "星海传说 第四卷.txt",
        ]
        for fn in txt_a:
            stem = os.path.splitext(fn)[0]
            with open(os.path.join(lib, fn), "w", encoding="utf-8") as f:
                f.write("%s 正文\n第一章 开篇\n这是星海传说的一个分册，用于分组排序测试。\n" % stem)
        make_epub(os.path.join(lib, "旧案集 第1册.epub"), "旧案集 第1册", "林默", "旧案集")
        make_epub(os.path.join(lib, "旧案集 第2册.epub"), "旧案集 第2册", "林默", "旧案集")
        with open(os.path.join(lib, "孤本见闻.txt"), "w", encoding="utf-8") as f:
            f.write("孤本见闻 正文\n一篇单独成书的故事。\n")

        start_instance(PORT, lib, data)
        try:
            admin = Client("http://127.0.0.1:%d" % PORT)
            st, bb = admin.req("GET", "/api/bootstrap", csrf=False)
            boot = jget(bb)
            admin.csrf = (boot.get("auth") or {}).get("csrf") or ""
            ok("本机 bootstrap 取到 CSRF", bool(admin.csrf))

            items = wait_books(admin, 7)
            ok("种子书全部入库", len(items) == 7,
               "实际 %d 本: %s" % (len(items), [x.get("name") for x in items]))
            by_name = {b["name"]: b for b in items}

            def ids_of(names):
                return [by_name[n]["id"] for n in names if n in by_name]

            # ---------- 2. 自动分组建议 ----------
            st, b = admin.req("GET", "/api/virtual/list", csrf=False)
            j = jget(b)
            ok("空合集列表返回 200", st == 200 and j.get("items") == [], (st, j))

            st, b = admin.req("GET", "/api/virtual/suggest", csrf=False)
            j = jget(b)
            ok("suggest 返回 200", st == 200, (st, j))
            groups = j.get("groups", [])
            ok("建议分组 ≥2 组", len(groups) >= 2, [g.get("name") for g in groups])

            ga = next((g for g in groups if g["name"] == "星海传说"), None)
            gb = next((g for g in groups if g.get("series") == "旧案集"), None)
            ok("书名归组得到「星海传说」", ga is not None, [g.get("name") for g in groups])
            ok("系列归组得到「旧案集」", gb is not None, [g.get("series") for g in groups])
            if ga:
                vols = [x["volume"] for x in ga["items"]]
                ok("星海传说 4 册且卷号按 1/2/3/4 排序", len(ga["items"]) == 4 and vols == [1, 2, 3, 4], vols)
                ok("分组汇总字数/章节数", ga["total_wc"] > 0 and ga["total_chapters"] >= 1, ga)
                ok("未建合集时 reading_count=0", ga["reading_count"] == 0, ga["reading_count"])
            if gb:
                ok("旧案集 2 册作者一致", len(gb["items"]) == 2 and gb["author"] == "林默", gb)

            st, b = admin.req("GET", "/api/virtual/suggest?q=" + urllib.parse.quote("旧案"), csrf=False)
            j = jget(b)
            ok("suggest 关键词过滤命中旧案集", any(g.get("series") == "旧案集" for g in j.get("groups", [])), j)
            st, b = admin.req("GET", "/api/virtual/suggest?q=" + urllib.parse.quote("不存在"), csrf=False)
            j = jget(b)
            ok("suggest 无命中关键词返回空组", j.get("groups") == [], j)

            # ---------- 3. 创建合集 ----------
            a_ids = ids_of(txt_a)
            ok("取到 A 组 4 个书 id", len(a_ids) == 4, a_ids)

            st, b = admin.req("POST", "/api/virtual/create",
                              {"name": "星海传说（合集）", "author": "佚名", "desc": "分卷合订",
                               "book_ids": a_ids})
            j = jget(b)
            ok("创建合集成功", st == 200 and j.get("ok") is True and j.get("id"), (st, j))
            cid = j.get("id")
            ok("创建合集返回 4 成员且 invalid 为空",
               len(j.get("collection", {}).get("items", [])) == 4 and j.get("invalid") == [], j)

            gb_ids = [x["id"] for x in gb["items"]] if gb else []
            st, b = admin.req("POST", "/api/virtual/create",
                              {"name": "旧案集合集", "items": [{"book_id": x, "label": "第%d册" % (i + 1)}
                                                              for i, x in enumerate(gb_ids)]})
            j = jget(b)
            ok("items 入参创建合集成功", st == 200 and j.get("ok") is True, (st, j))
            cid2 = j.get("id")

            # ---------- 4. 详情 ----------
            st, b = admin.req("GET", "/api/virtual/%s" % cid, csrf=False)
            j = jget(b)
            ok("GET 详情 200", st == 200, (st, j))
            det = j.get("collection", {})
            ok("详情元数据正确", det.get("name") == "星海传说（合集）" and det.get("author") == "佚名"
               and det.get("desc") == "分卷合订", det)
            ditems = j.get("items", [])
            ok("详情成员顺序与 order 字段", [x["order"] for x in ditems] == [0, 1, 2, 3], ditems)
            ok("详情成员含进度/字数/章节/阅读时长",
               all("status" in x and "pct" in x and "wc" in x and "chapters" in x and "reading_time" in x
                   for x in ditems), ditems[:1])
            ok("详情进度汇总存在", "progress" in j and j["progress"].get("unread") == 4, j.get("progress"))

            st, b = admin.req("GET", "/api/virtual/0000000000", csrf=False)
            envelope_ok("不存在的合集 404", st, b, "SH-VIRTUAL-004", 404)

            # ---------- 5. 更新合集 ----------
            st, b = admin.req("POST", "/api/virtual/%s/update" % cid,
                              {"name": "星海传说·合订本", "desc": "更新后的说明"})
            j = jget(b)
            ok("更新合集成功", st == 200 and j.get("ok") is True, (st, j))
            st, b = admin.req("GET", "/api/virtual/%s" % cid, csrf=False)
            j = jget(b)
            ok("更新后详情反映新名称/说明", j["collection"]["name"] == "星海传说·合订本"
               and j["collection"]["desc"] == "更新后的说明", j["collection"])

            st, b = admin.req("POST", "/api/virtual/%s/update" % cid, {"cover_bid": "deadbeef"})
            envelope_ok("封面书不存在拒绝", st, b, "SH-VIRTUAL-007", 400)

            # ---------- 6. 成员调整 ----------
            lone = by_name.get("孤本见闻.txt")
            lone_id = lone["id"] if lone else None
            st, b = admin.req("POST", "/api/virtual/%s/items" % cid,
                              {"mode": "add", "book_ids": [lone_id]})
            j = jget(b)
            ok("add 成员成功", st == 200 and j.get("ok") is True and len(j.get("items", [])) == 5, (st, j))

            st, b = admin.req("POST", "/api/virtual/%s/items" % cid,
                              {"mode": "remove", "book_ids": [lone_id]})
            j = jget(b)
            ok("remove 成员成功且原书未删", st == 200 and len(j.get("items", [])) == 4, (st, j))

            cur_ids = [x["book_id"] for x in j.get("items", [])]
            st, b = admin.req("POST", "/api/virtual/%s/items" % cid,
                              {"mode": "reorder", "order": list(reversed(cur_ids))})
            j = jget(b)
            ok("reorder 完整排列成功", st == 200 and j.get("ok") is True, (st, j))
            ok("reorder 后顺序倒序", [x["book_id"] for x in j.get("items", [])] == list(reversed(cur_ids)), j)

            st, b = admin.req("POST", "/api/virtual/%s/items" % cid,
                              {"mode": "reorder", "order": cur_ids[:2]})
            envelope_ok("reorder 非完整排列拒绝", st, b, "SH-VIRTUAL-006", 400)

            st, b = admin.req("POST", "/api/virtual/%s/items" % cid,
                              {"mode": "set", "book_ids": a_ids})
            j = jget(b)
            ok("set 替换成员成功", st == 200 and len(j.get("items", [])) == 4, (st, j))

            # ---------- 7. 连续阅读 next/prev ----------
            first, second, third, fourth = a_ids
            st, b = admin.req("GET", "/api/virtual/%s/next?book_id=%s" % (cid, second), csrf=False)
            j = jget(b)
            ok("next 中间册返回 prev/next", st == 200 and j.get("prev") == first and j.get("next") == third, j)
            st, b = admin.req("GET", "/api/virtual/%s/next?book_id=%s" % (cid, first), csrf=False)
            j = jget(b)
            ok("next 首册 prev=null", j.get("index") == 0 and j.get("prev") is None and j.get("next") == second, j)
            st, b = admin.req("GET", "/api/virtual/%s/next?book_id=%s" % (cid, fourth), csrf=False)
            j = jget(b)
            ok("next 末册 next=null", j.get("index") == 3 and j.get("next") is None and j.get("prev") == third, j)
            st, b = admin.req("GET", "/api/virtual/%s/next?book_id=nonexist" % cid, csrf=False)
            j = jget(b)
            ok("next 书不在合集时 index=-1 且从头开始",
               j.get("index") == -1 and j.get("prev") is None and j.get("next") == first, j)

            # ---------- 8. 入参校验 ----------
            st, b = admin.req("POST", "/api/virtual/create", {"name": "", "book_ids": a_ids})
            envelope_ok("空合集名拒绝", st, b, "SH-VIRTUAL-001", 400)
            st, b = admin.req("POST", "/api/virtual/create", {"name": "无名书单"})
            envelope_ok("空书单拒绝", st, b, "SH-VIRTUAL-002", 400)
            st, b = admin.req("POST", "/api/virtual/create", {"name": "含不存在书", "book_ids": ["deadbeef"]})
            envelope_ok("不存在的书拒绝", st, b, "SH-VIRTUAL-003", 400)
            st, b = admin.req("POST", "/api/virtual/%s/items" % cid, {"mode": "fuzzy"})
            envelope_ok("未知 mode 拒绝", st, b, "SH-VIRTUAL-008", 400)

            # ---------- 9. 权限拒绝 ----------
            anon = Client("http://127.0.0.1:%d" % PORT)
            st, b = anon.req("POST", "/api/virtual/create", {"name": "匿名", "book_ids": a_ids}, csrf=False)
            j = jget(b)
            ok("未登录创建被拒（401/403）", st in (401, 403) and j.get("error"), "HTTP %s body=%s" % (st, b[:120]))

            admin.req("POST", "/api/users/create",
                      {"username": "guest1", "password": "guest1-pw1234", "role": "guest"})
            guest = Client("http://127.0.0.1:%d" % PORT)
            gst, _ = guest.login("guest1", "guest1-pw1234")
            if gst == 200:
                st, b = guest.req("POST", "/api/virtual/create", {"name": "访客合集", "book_ids": a_ids})
                envelope_ok("访客创建被拒 403", st, b, None, 403)
                st, b = guest.req("POST", "/api/virtual/%s/items" % cid, {"mode": "add", "book_ids": []})
                ok("访客改成员被拒 403", st == 403, (st, b[:120]))
            else:
                ok("访客登录可用（用于 403 用例）", False, "login HTTP %s" % gst)

            # ---------- 10. 删除合集，原书保留 ----------
            st, b = admin.req("POST", "/api/virtual/%s/delete" % cid, {})
            j = jget(b)
            ok("删除合集成功", st == 200 and j.get("ok") is True, (st, j))
            st, b = admin.req("GET", "/api/virtual/%s" % cid, csrf=False)
            envelope_ok("删除后详情 404", st, b, "SH-VIRTUAL-004", 404)

            st, jb = admin.req("GET", "/api/books?limit=500", csrf=False)
            left = jget(jb).get("items", [])
            ok("删除合集后原书仍在书库", len(left) == 7, "剩余 %d 本" % len(left))

            admin.req("POST", "/api/virtual/%s/delete" % cid2, {})
            coll_path = os.path.join(data, "collections.json")
            ok("collections.json 已落盘", os.path.isfile(coll_path), coll_path)
            if os.path.isfile(coll_path):
                on_disk = json.load(open(coll_path, encoding="utf-8"))
                ok("删除后落盘合集为空", on_disk.get("collections") == [], on_disk)

            st, jb = admin.req("GET", "/api/books?limit=500", csrf=False)
            ok("回归结束书库数量保持 7", len(jget(jb).get("items", [])) == 7)
        finally:
            stop_all()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)

    print("\n==== v43 回归结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if FAIL:
        print("失败项: " + ", ".join(FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
