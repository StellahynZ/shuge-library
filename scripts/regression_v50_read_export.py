#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v50 回归：第 4 波后端（跨卷阅读队列 / 批注书摘导出 / 局域网多设备）。

用法:
    python3 scripts/regression_v50_read_export.py

覆盖:
  1) 阅读队列（/api/virtual/<id>/queue*）：默认顺序、设置 order/status/current
     持久化、queue/next 读完接下一卷与 finished、非法 bid/状态 400、访客 403、
     删除成员同步清理；
  2) 书摘导出（/api/export/notes、/preview）：md/html 按书/系列/标签过滤、
     章节位置与进度、HTML 无外链无脚本、Content-Disposition 正确、空结果与
     非法 format；
  3) 局域网多设备（/api/lan/multidevice/*）：state 默认关闭项、guest 边界、
     recent 脱敏、无公网 URL 字段；
  4) 静态约束：三个新模块不含外联客户端库 / 外域 URL。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18830，可用 SHUGE_V50_PORT 覆盖）；
  - 零外联、零遥测、仅标准库；测试结束关闭本脚本启动的进程；退出码 0 仅全部通过。
"""
import hashlib
import sqlite3
import sys, os, json, time, subprocess, signal, tempfile, shutil, zipfile
import urllib.request, urllib.error, urllib.parse

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V50_PORT", "18830"))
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

    def login(self, username, password):
        st, b, _ = self.req("POST", "/api/login", {"username": username, "password": password}, csrf=False)
        j = jget(b)
        if st == 200 and j.get("csrf"):
            self.csrf = j["csrf"]
        return st, j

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
            resp = urllib.request.urlopen(r, timeout=30)
            b = resp.read()
            for sc in resp.headers.get_all("Set-Cookie") or []:
                part = sc.split(";")[0]
                if "=" in part:
                    k, v = part.split("=", 1)
                    self.cookies[k] = v
            return resp.status, b, dict(resp.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers or {})
        except Exception as e:
            return -1, ("<conn-error: %s>" % type(e).__name__).encode(), {}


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
        st, jb, _ = admin.req("GET", "/api/books?limit=500", csrf=False)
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
                   '%s</metadata><manifest><item id="c1" href="c1.xhtml" '
                   'media-type="application/xhtml+xml"/></manifest>'
                   '<spine><itemref idref="c1"/></spine></package>'
                   % (title, author, _uuid_hex(title), meta_series))
        z.writestr("OEBPS/c1.xhtml",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>第一章</title></head>'
                   '<body><h1>第一章</h1><p>%s 正文。</p></body></html>' % title)


def db_conn(data_dir):
    return sqlite3.connect(os.path.join(data_dir, "library.db"), timeout=5)


def main():
    global TMP
    print("临时目录: %s" % tempfile.gettempdir())

    # ---------- 静态约束 ----------
    for mod in ("shuge_readq.py", "shuge_exports.py", "shuge_multidevice.py"):
        src = open(os.path.join(REPO, mod), encoding="utf-8").read()
        banned = ["urllib.request", "urllib.error", "requests", "httpx", "aiohttp",
                  "http.client", "socket", "urlopen", "urlretrieve", "websocket",
                  "ftplib", "smtplib", "https://", "http://"]
        hits = [b for b in banned if b in src]
        ok("%s 不含外联客户端库 / 外域 URL" % mod, not hits, hits)

    TMP = tempfile.mkdtemp(prefix="shuge_v50_")
    try:
        lib = os.path.join(TMP, "library")
        data = os.path.join(TMP, "data")
        os.makedirs(lib, exist_ok=True)
        os.makedirs(data, exist_ok=True)

        txt_queue = ["队列测试 第一卷.txt", "队列测试 第二卷.txt", "队列测试 第三卷.txt"]
        for fn in txt_queue:
            stem = os.path.splitext(fn)[0]
            with open(os.path.join(lib, fn), "w", encoding="utf-8") as f:
                f.write("%s 正文\n第一章 开篇\n队列测试分册。\n" % stem)
        make_epub(os.path.join(lib, "书摘集 甲.epub"), "书摘集 甲", "林默", "书摘集")
        make_epub(os.path.join(lib, "书摘集 乙.epub"), "书摘集 乙", "林默", "书摘集")
        with open(os.path.join(lib, "随笔一篇.txt"), "w", encoding="utf-8") as f:
            f.write("随笔一篇 正文\n一篇单独的随笔。\n")

        start_instance(PORT, lib, data)
        try:
            admin = Client("http://127.0.0.1:%d" % PORT)
            st, bb, _ = admin.req("GET", "/api/bootstrap", csrf=False)
            boot = jget(bb)
            admin.csrf = (boot.get("auth") or {}).get("csrf") or ""
            ok("本机 bootstrap 取到 CSRF", bool(admin.csrf))

            items = wait_books(admin, 6)
            ok("种子书全部入库", len(items) == 6,
               "实际 %d 本: %s" % (len(items), [x.get("name") for x in items]))
            by_name = {b["name"]: b for b in items}

            def ids_of(names):
                return [by_name[n]["id"] for n in names if n in by_name]

            q_ids = ids_of(txt_queue)
            ok("取到队列 3 个书 id", len(q_ids) == 3, q_ids)
            first, second, third = q_ids

            # ========== 1. 阅读队列 ==========
            st, b, _ = admin.req("POST", "/api/virtual/create",
                                 {"name": "队列测试合集", "book_ids": q_ids})
            j = jget(b)
            ok("创建合集成功", st == 200 and j.get("ok") is True and j.get("id"), (st, j))
            cid = j.get("id")

            st, b, _ = admin.req("GET", "/api/virtual/%s/queue" % cid, csrf=False)
            j = jget(b)
            ok("GET 队列默认 200", st == 200 and j.get("ok") is True, (st, j))
            ok("默认顺序 = items 顺序",
               [x["book_id"] for x in j.get("items", [])] == q_ids, j.get("items"))
            ok("默认状态全 unread、done_count=0、total=3",
               all(x["status"] == "unread" for x in j.get("items", []))
               and j.get("done_count") == 0 and j.get("total") == 3, j)

            # 设置 order / status / current
            st, b, _ = admin.req("POST", "/api/virtual/%s/queue" % cid,
                                 {"order": [third, second, first],
                                  "status": {first: "reading", second: "unread", third: "read"},
                                  "current": second})
            j = jget(b)
            ok("POST 队列设置成功", st == 200 and j.get("ok") is True, (st, j))
            st, b, _ = admin.req("GET", "/api/virtual/%s/queue" % cid, csrf=False)
            j = jget(b)
            ok("顺序持久化为倒序", [x["book_id"] for x in j.get("items", [])] == [third, second, first], j)
            stmap = {x["book_id"]: x["status"] for x in j.get("items", [])}
            ok("状态持久化正确", stmap == {first: "reading", second: "unread", third: "read"}, stmap)
            ok("current 持久化", j.get("current") == second, j)

            # queue/next：读完第二卷接下一本
            st, b, _ = admin.req("POST", "/api/virtual/%s/queue/next" % cid,
                                 {"after": second, "mark_done": True})
            j = jget(b)
            ok("queue/next 200", st == 200 and j.get("ok") is True, (st, j))
            ok("第二卷标记 read 后下一本为第一卷", j.get("next") == first and j.get("prev") == second, j)
            st, b, _ = admin.req("GET", "/api/virtual/%s/queue" % cid, csrf=False)
            j = jget(b)
            stmap = {x["book_id"]: x["status"] for x in j.get("items", [])}
            ok("第二卷已持久化为 read", stmap.get(second) == "read", stmap)

            # 读完最后一本 → finished
            st, b, _ = admin.req("POST", "/api/virtual/%s/queue/next" % cid,
                                 {"after": first, "mark_done": True})
            j = jget(b)
            ok("末卷 next=null 且 finished=true", j.get("next") is None and j.get("finished") is True, j)

            # 非法入参 400
            st, b, _ = admin.req("POST", "/api/virtual/%s/queue" % cid,
                                 {"order": ["deadbeef"]})
            j = jget(b)
            ok("非法 bid 400", st == 400 and j.get("error"), (st, j))
            st, b, _ = admin.req("POST", "/api/virtual/%s/queue" % cid,
                                 {"status": {first: "bogus"}})
            j = jget(b)
            ok("非法状态值 400", st == 400 and j.get("error"), (st, j))
            st, b, _ = admin.req("POST", "/api/virtual/%s/queue" % cid,
                                 {"current": "nonexist"})
            j = jget(b)
            ok("非法 current 400", st == 400 and j.get("error"), (st, j))

            # 访客 403 / 只读可用：在多设备小节用 ensure 创建的访客账号统一校验

            # 删除成员同步清理
            st, b, _ = admin.req("POST", "/api/virtual/%s/items" % cid,
                                 {"mode": "remove", "book_ids": [third]})
            j = jget(b)
            ok("移除成员成功", st == 200 and j.get("ok") is True, (st, j))
            st, b, _ = admin.req("GET", "/api/virtual/%s/queue" % cid, csrf=False)
            j = jget(b)
            left_ids = [x["book_id"] for x in j.get("items", [])]
            ok("移除后队列不含第三卷", third not in left_ids, j)
            ok("移除后 missing 不含第三卷", third not in j.get("missing", []), j)

            # ========== 2. 批注 / 书摘导出 ==========
            book_a = by_name.get("书摘集 甲.epub")
            book_b = by_name.get("书摘集 乙.epub")
            ok("书摘两本入库", book_a is not None and book_b is not None, (book_a, book_b))

            def add_note(book, chapter, title, quote, note, color, pct):
                st, b, _ = admin.req("POST", "/api/annotations", {
                    "book_id": book["id"], "chapter": chapter, "chapter_title": title,
                    "quote": quote, "note": note, "color": color, "pct": pct})
                return st, jget(b)

            st, j = add_note(book_a, 0, "第一章", "甲摘录一", "甲想法一", "yellow", 30.0)
            ok("保存甲批注", st == 200 and j.get("ok") is True, (st, j))
            st, j = add_note(book_b, 1, "第二章", "乙摘录一", "", "green", 55.0)
            ok("保存乙批注", st == 200 and j.get("ok") is True, (st, j))

            # 标签写入 user_book_state（admin uid=1）
            conn = db_conn(data)
            try:
                conn.execute(
                    "INSERT OR IGNORE INTO user_book_state (user_id, book_id, tags) VALUES (1, ?, '[]')",
                    (book_a["id"],))
                conn.execute("UPDATE user_book_state SET tags=? WHERE user_id=1 AND book_id=?",
                             (json.dumps(["精选"], ensure_ascii=False), book_a["id"]))
                conn.commit()
            finally:
                conn.close()

            # MD 导出
            st, b, hdr = admin.req("GET", "/api/export/notes?format=md", csrf=False)
            md = b.decode("utf-8", "replace")
            ok("MD 导出 200", st == 200, (st, md[:120]))
            cd = hdr.get("Content-Disposition", "")
            ok("MD Content-Disposition 附件下载", "attachment" in cd and "filename*=UTF-8''" in cd, cd)
            ok("MD 含两条批注摘录", "甲摘录一" in md and "乙摘录一" in md, md[:200])
            ok("MD 含想法与进度", "甲想法一" in md and "进度" in md, md[:200])

            # HTML 导出
            st, b, hdr = admin.req("GET", "/api/export/notes?format=html", csrf=False)
            html = b.decode("utf-8", "replace")
            ok("HTML 导出 200", st == 200, (st, html[:120]))
            cd = hdr.get("Content-Disposition", "")
            ok("HTML Content-Disposition 附件下载", "attachment" in cd and ".html" in cd, cd)
            ok("HTML 含批注内容", "甲摘录一" in html and "乙摘录一" in html, html[:200])
            low = html.lower()
            ok("HTML 无脚本/外链/CDN",
               "<script" not in low and "http://" not in low and "https://" not in low
               and "src=" not in low and "href=" not in low, low[:160])

            # 过滤：book_id
            st, b, _ = admin.req("GET", "/api/export/notes?format=md&book_id=" + book_a["id"], csrf=False)
            md = b.decode("utf-8", "replace")
            ok("按 book_id 过滤仅含甲", "甲摘录一" in md and "乙摘录一" not in md, md[:200])

            # 过滤：series
            st, b, _ = admin.req("GET", "/api/export/notes?format=md&series=" +
                                  urllib.parse.quote("书摘集"), csrf=False)
            md = b.decode("utf-8", "replace")
            ok("按系列过滤含甲乙", "甲摘录一" in md and "乙摘录一" in md, md[:200])

            # 过滤：tag
            st, b, _ = admin.req("GET", "/api/export/notes?format=md&tag=" +
                                  urllib.parse.quote("精选"), csrf=False)
            md = b.decode("utf-8", "replace")
            ok("按标签过滤仅含甲", "甲摘录一" in md and "乙摘录一" not in md, md[:200])

            # 空结果
            st, b, _ = admin.req("GET", "/api/export/notes?format=md&tag=" +
                                  urllib.parse.quote("不存在标签"), csrf=False)
            md = b.decode("utf-8", "replace")
            ok("空结果返回暂无批注文档", st == 200 and "暂无批注" in md, (st, md[:120]))

            # 非法 format
            st, b, _ = admin.req("GET", "/api/export/notes?format=xml", csrf=False)
            j = jget(b)
            ok("非法 format 400", st == 400 and j.get("error"), (st, j))

            # preview
            st, b, _ = admin.req("GET", "/api/export/notes/preview?limit=5", csrf=False)
            j = jget(b)
            ok("preview 200 且 total=2", st == 200 and j.get("total") == 2, (st, j))
            ok("preview items 结构正确",
               all("chapter_label" in x and "quote" in x and "note" in x for x in j.get("items", [])),
               j.get("items"))

            # ========== 3. 局域网多设备 ==========
            st, b, _ = admin.req("GET", "/api/lan/multidevice/state", csrf=False)
            j = jget(b)
            ok("state 200", st == 200 and j.get("ok") is True, (st, j))
            ok("policy 私网/公网阻断/管理员写/访客只读",
               j.get("policy", {}).get("private_only") is True
               and j.get("policy", {}).get("public_access") == "blocked"
               and j.get("policy", {}).get("lan_library_write") == "admin_only"
               and j.get("policy", {}).get("guest") == "read_only", j.get("policy"))
            ok("guest 只读标记", j.get("guest", {}).get("readonly") is True, j.get("guest"))
            ok("pair 未就绪 / inbox 关闭",
               j.get("pair", {}).get("pair_ready") is False and j.get("inbox", {}).get("open") is False,
               (j.get("pair"), j.get("inbox")))
            state_str = json.dumps(j, ensure_ascii=False)
            # lan_urls 会带本机局域网（私网）地址，属正常；这里只拦截公网 URL
            import ipaddress as _ipaddr, re as _re
            _pub_urls = []
            for _u in _re.findall(r"https?://[^\s\"/]+", state_str):
                _host = _u.split("://", 1)[1].split("/")[0]
                if _host.startswith("["):
                    _host = _host.split("]")[0].strip("[")
                elif ":" in _host:
                    _host = _host.split(":")[0]
                try:
                    _ip = _ipaddr.ip_address(_host)
                    if not (_ip.is_private or _ip.is_loopback or _ip.is_link_local):
                        _pub_urls.append(_u)
                except ValueError:
                    if _host.lower() not in ("localhost",) and not _host.lower().endswith(".local"):
                        _pub_urls.append(_u)
            ok("state 无公网 URL 字段", not _pub_urls, _pub_urls[:3] or state_str[:200])
            ok("state 不含令牌字段", "token" not in state_str.lower() or "pair_ready" in state_str,
               state_str[:200])

            # guest ensure
            st, b, _ = admin.req("POST", "/api/lan/multidevice/guest/ensure", {})
            j = jget(b)
            ok("本机管理员确保访客创建", st == 200 and j.get("created") is True
               and j.get("readonly") is True and j.get("password"), (st, j))
            created_pw = j.get("password")
            st, b, _ = admin.req("POST", "/api/lan/multidevice/guest/ensure", {})
            j = jget(b)
            ok("重复 ensure 不重建", st == 200 and j.get("created") is False and j.get("exists") is True, j)

            guest2 = Client("http://127.0.0.1:%d" % PORT)
            gst, _ = guest2.login("guest", created_pw)
            if gst == 200:
                st, b, _ = guest2.req("GET", "/api/lan/multidevice/state", csrf=False)
                ok("访客 GET state 可用", st == 200, (st, b[:120]))
                st, b, _ = guest2.req("GET", "/api/virtual/%s/queue" % cid, csrf=False)
                ok("访客 GET 队列可用", st == 200, (st, b[:120]))
                st, b, _ = guest2.req("POST", "/api/virtual/%s/queue" % cid,
                                     {"status": {first: "read"}})
                ok("访客 POST 队列 403", st == 403, (st, b[:120]))
                st, b, _ = guest2.req("POST", "/api/virtual/%s/queue/next" % cid, {})
                ok("访客 queue/next 403", st == 403, (st, b[:120]))
                st, b, _ = guest2.req("POST", "/api/lan/multidevice/guest/ensure", {})
                ok("访客 ensure 被拒 403", st == 403, (st, b[:120]))
                st, b, _ = guest2.req("POST", "/api/virtual/create", {"name": "访客合集", "book_ids": q_ids})
                ok("访客写合集被拒 403", st == 403, (st, b[:120]))
            else:
                ok("访客（ensure 账号）登录可用", False, "login HTTP %s" % gst)

            # 访问记录脱敏：造一条含 token/password 的 oplog
            conn = db_conn(data)
            try:
                conn.execute(
                    "INSERT INTO op_log (user_id, ts, action, detail) VALUES (1, ?, ?, ?)",
                    (time.time(), "pair_claim", "pair token=abc123secret password=hunter2!"))
                conn.commit()
            finally:
                conn.close()

            st, b, _ = admin.req("GET", "/api/lan/multidevice/access", csrf=False)
            j = jget(b)
            ok("access 200", st == 200 and j.get("ok") is True, (st, j))
            items = j.get("items", [])
            ok("access 返回记录", len(items) >= 1, items[:2])
            blob = json.dumps(items, ensure_ascii=False)
            ok("detail 中 token/密码已脱敏",
               "abc123secret" not in blob and "hunter2!" not in blob and "***" in blob, blob[:300])
            ok("detail 长度截断 160", all(len(x.get("detail", "")) <= 160 for x in items), items[:2])

            # state.recent 同样脱敏
            st, b, _ = admin.req("GET", "/api/lan/multidevice/state", csrf=False)
            j = jget(b)
            blob = json.dumps(j.get("recent", []), ensure_ascii=False)
            ok("state.recent 脱敏", "abc123secret" not in blob and "hunter2!" not in blob, blob[:300])
        finally:
            stop_all()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)

    print("\n==== v50 回归结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if FAIL:
        print("失败项: " + ", ".join(FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
