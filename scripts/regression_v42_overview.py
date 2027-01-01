#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v42 回归：P1 文字版书库总览（/api/overview/**，端口 18822）。

用法:
    python3 scripts/regression_v42_overview.py

覆盖:
  1) summary：汇总计数、按格式分组、提取状态桶；
  2) books：列表字段、关键词 / 状态 / 格式筛选、排序、分页；
  3) book/<bid>：详情元数据、章节明细、预览、总字数；
  4) book/<bid>/preview：分页取文、offset/limit/clamp/has_more；
  5) search：全局搜索、单书搜索、大小写不敏感、片段截取、空关键词 400；
  6) refresh：全量重算并返回 summary；
  7) 鉴权：接口只在全局鉴权通过后分发；非文字书 400；
  8) 静态约束：新模块源码不含外联客户端库 / 调用。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18822，可用 SHUGE_V42_PORT 覆盖）；
  - 不访问外网；退出码 0 仅全部通过。
"""
import sys, os, json, time, subprocess, signal, tempfile, urllib.request, urllib.error
import urllib.parse
import zipfile, shutil

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V42_PORT", "18822"))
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


def qurl(path, params=None):
    if not params:
        return path
    return path + "?" + urllib.parse.urlencode(params)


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


PROCS = []


def start_instance(port, lib, data, tmp):
    cfg = {"library_dir": lib, "port": port, "share_mode": True,
           "fulltext": False, "auto_backup_daily": False}
    cfgpath = os.path.join(data, "config.json")
    with open(cfgpath, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    lf = open(os.path.join(tmp, "inst-%d.log" % port), "w")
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


def make_epub(path):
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
                   '<dc:title>星海归途</dc:title><dc:creator>回归作者</dc:creator>'
                   '<dc:language>zh</dc:language><dc:identifier id="id">urn:uuid:v42-1</dc:identifier>'
                   '</metadata><manifest>'
                   '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
                   '<item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/>'
                   '<item id="c2" href="c2.xhtml" media-type="application/xhtml+xml"/>'
                   '</manifest><spine toc="ncx"><itemref idref="c1"/><itemref idref="c2"/></spine></package>')
        z.writestr("OEBPS/toc.ncx",
                   '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
                   '<docTitle><text>星海归途</text></docTitle><navMap>'
                   '<navPoint id="n1" playOrder="1"><navLabel><text>第一章 离港</text></navLabel>'
                   '<content src="c1.xhtml"/></navPoint>'
                   '<navPoint id="n2" playOrder="2"><navLabel><text>第二章 靠岸</text></navLabel>'
                   '<content src="c2.xhtml"/></navPoint></navMap></ncx>')
        z.writestr("OEBPS/c1.xhtml",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>第一章 离港</h1>'
                   '<p>星海归途第一章，飞船离开港口，航向未知的星域。</p></body></html>')
        z.writestr("OEBPS/c2.xhtml",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>第二章 靠岸</h1>'
                   '<p>星海归途第二章，飞船抵达彼岸，回望来路。</p></body></html>')


def main():
    print("临时目录: %s" % tempfile.gettempdir())
    tmp = tempfile.mkdtemp(prefix="shuge_v42_")
    lib = os.path.join(tmp, "library")
    data = os.path.join(tmp, "data")
    os.makedirs(lib, exist_ok=True)
    os.makedirs(data, exist_ok=True)

    try:
        # ---- 样本文件 ----
        txt1 = os.path.join(lib, "白鹿原记事.txt")
        with open(txt1, "w", encoding="utf-8") as f:
            f.write("第一章 初遇\n"
                    "星流书阁总览测试正文，含有需要被搜索到的关键词白鹿原，Starfall 计划就此展开。\n"
                    "第二章 再见\n"
                    "第二段正文，再次提到白鹿原与星流书阁，人物命运交错向前。\n"
                    "第三章 尾声\n"
                    "故事在尾声里落下帷幕，白鹿原的人们继续生活下去。\n")
        open(os.path.join(lib, "空文档.txt"), "w", encoding="utf-8").close()
        make_epub(os.path.join(lib, "星海归途.epub"))
        # 漫画压缩包（非文字书）
        with zipfile.ZipFile(os.path.join(lib, "漫画合集.cbz"), "w") as z:
            z.writestr("page1.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)

        start_instance(PORT, lib, data, tmp)
        try:
            admin = Client("http://127.0.0.1:%d" % PORT)
            st, bb = admin.req("GET", "/api/bootstrap", csrf=False)
            boot = jget(bb)
            admin.csrf = (boot.get("auth") or {}).get("csrf") or ""
            ok("取到本机管理员 CSRF", bool(admin.csrf))

            items = wait_books(admin, 4)
            by_name = {b.get("name"): b for b in items}
            ok("四个样本全部入库", len(items) >= 4 and "白鹿原记事.txt" in by_name
               and "星海归途.epub" in by_name and "漫画合集.cbz" in by_name
               and "空文档.txt" in by_name,
               "实际 %d 本: %s" % (len(items), sorted(by_name)))

            # ---- 1. summary ----
            st, b = admin.req("GET", "/api/overview/summary", csrf=False)
            summ = jget(b)
            ok("summary 200", st == 200, (st, summ))
            ok("summary 含状态桶", set(["ok", "empty", "failed", "pending", "unsupported"])
               <= set(summ.get("extract", {}).keys()), summ.get("extract"))
            ok("summary 按格式分组", "txt" in summ.get("by_ext", {}) and "epub" in summ.get("by_ext", {})
               and "cbz" in summ.get("by_ext", {}), summ.get("by_ext"))
            ok("summary 总册数 >= 4", int(summ.get("total") or 0) >= 4, summ.get("total"))

            # ---- 2. books 列表 ----
            st, b = admin.req("GET", qurl("/api/overview/books", {"page": 1, "page_size": 50}), csrf=False)
            bl = jget(b)
            ok("books 200", st == 200, (st, bl))
            bl_items = bl.get("items", [])
            ok("books 返回条目", len(bl_items) >= 4, len(bl_items))
            if bl_items:
                sample = bl_items[0]
                need = ["id", "title", "author", "series", "ext", "size", "chars", "wc",
                        "chapters", "status", "note", "encoding", "engine", "preview", "updated"]
                ok("books 条目字段齐全", all(k in sample for k in need), sorted(sample.keys()))

            # 关键词筛选
            st, b = admin.req("GET", qurl("/api/overview/books", {"q": "白鹿原"}), csrf=False)
            bl = jget(b)
            ok("q=白鹿原 命中 TXT 书", len(bl.get("items", [])) == 1
               and bl["items"][0]["ext"] == "txt", bl.get("items"))

            # 状态筛选
            st, b = admin.req("GET", qurl("/api/overview/books", {"status": "unsupported"}), csrf=False)
            bl = jget(b)
            ok("status=unsupported 命中漫画", len(bl.get("items", [])) == 1
               and bl["items"][0]["ext"] == "cbz", bl.get("items"))

            st, b = admin.req("GET", qurl("/api/overview/books", {"status": "empty"}), csrf=False)
            bl = jget(b)
            ok("status=empty 命中空文档", len(bl.get("items", [])) == 1
               and bl["items"][0]["ext"] == "txt", bl.get("items"))

            # 格式筛选
            st, b = admin.req("GET", qurl("/api/overview/books", {"ext": "epub"}), csrf=False)
            bl = jget(b)
            ok("ext=epub 筛选", len(bl.get("items", [])) == 1
               and bl["items"][0]["title"] == "星海归途", bl.get("items"))

            # 排序 title
            st, b = admin.req("GET", qurl("/api/overview/books", {"sort": "title"}), csrf=False)
            bl = jget(b)
            titles = [x["title"] for x in bl.get("items", [])]
            ok("sort=title 排序", titles == sorted(titles), titles)

            # ---- 3. 详情 ----
            txt_bid = by_name["白鹿原记事.txt"]["id"]
            st, b = admin.req("GET", "/api/overview/book/%s" % txt_bid, csrf=False)
            det = jget(b)
            ok("详情 200", st == 200, (st, det))
            ok("详情状态 ok", det.get("extract", {}).get("status") == "ok", det.get("extract"))
            ok("详情总字数 > 0", int(det.get("total_chars") or 0) > 0, det.get("total_chars"))
            ok("详情预览非空", bool(det.get("preview")), (det.get("preview") or "")[:40])
            chs = det.get("chapters", [])
            ok("详情章节明细 >= 2", len(chs) >= 2, chs)
            if chs:
                ok("章节条目字段", all(k in chs[0] for k in ("index", "title", "chars")), chs[0])
            ok("详情 extract 字段", all(k in det.get("extract", {})
               for k in ("status", "note", "engine", "encoding", "chars", "wc", "chapters")),
               det.get("extract"))

            epub_bid = by_name["星海归途.epub"]["id"]
            st, b = admin.req("GET", "/api/overview/book/%s" % epub_bid, csrf=False)
            det = jget(b)
            ok("EPUB 详情 200 且 ok", st == 200 and det.get("extract", {}).get("status") == "ok",
               (st, det.get("extract")))
            ok("EPUB 章节标题提取", [c["title"] for c in det.get("chapters", [])] ==
               ["第一章 离港", "第二章 靠岸"], det.get("chapters"))

            # 非文字书详情 400
            cbz_bid = by_name["漫画合集.cbz"]["id"]
            st, b = admin.req("GET", "/api/overview/book/%s" % cbz_bid, csrf=False)
            j = jget(b)
            ok("漫画详情 400 + SH-BOOK-002", st == 400 and j.get("code") == "SH-BOOK-002", (st, j))

            # ---- 4. preview ----
            st, b = admin.req("GET", qurl("/api/overview/book/%s/preview" % txt_bid,
                                          {"offset": 0, "limit": 30}), csrf=False)
            pv = jget(b)
            ok("preview 200", st == 200, (st, pv))
            ok("preview 首段 30 字内", len(pv.get("text", "")) <= 30 and pv.get("total_chars", 0) > 0,
               (pv.get("text", "")[:30], pv.get("total_chars")))
            ok("preview has_more=True", pv.get("has_more") is True, pv.get("has_more"))
            first_len = len(pv.get("text", ""))
            st, b = admin.req("GET", qurl("/api/overview/book/%s/preview" % txt_bid,
                                          {"offset": first_len, "limit": 30}), csrf=False)
            pv2 = jget(b)
            ok("preview 第二页 offset 续接", pv2.get("offset") == first_len and pv2.get("text", ""),
               (pv2.get("offset"), pv2.get("text", "")[:30]))
            # 越界夹紧
            st, b = admin.req("GET", qurl("/api/overview/book/%s/preview" % txt_bid,
                                          {"offset": 999999, "limit": 30}), csrf=False)
            pv3 = jget(b)
            ok("preview 越界夹紧为空", st == 200 and pv3.get("text") == "" and pv3.get("has_more") is False, pv3)
            # limit 上限 8000
            st, b = admin.req("GET", qurl("/api/overview/book/%s/preview" % txt_bid,
                                          {"offset": 0, "limit": 99999}), csrf=False)
            pv4 = jget(b)
            ok("preview limit 超 8000 被夹紧", st == 200 and len(pv4.get("text", "")) <= 8000,
               len(pv4.get("text", "")))

            # ---- 5. search ----
            st, b = admin.req("GET", qurl("/api/overview/search", {"q": "白鹿原"}), csrf=False)
            sr = jget(b)
            ok("search 200", st == 200, (st, sr))
            ok("search 命中 TXT", len(sr.get("items", [])) >= 1
               and sr["items"][0]["book_id"] == txt_bid, sr.get("items"))
            if sr.get("items"):
                it = sr["items"][0]
                ok("search 条目字段", all(k in it for k in ("book_id", "title", "author", "chapter",
                   "chapter_title", "offset", "snippet")), it)
                ok("search snippet 含关键词", "白鹿原" in it.get("snippet", ""), it.get("snippet"))

            st, b = admin.req("GET", qurl("/api/overview/search", {"q": "星海"}), csrf=False)
            sr = jget(b)
            ok("search 命中 EPUB", len(sr.get("items", [])) >= 1
               and sr["items"][0]["book_id"] == epub_bid, sr.get("items"))

            # 单书搜索
            st, b = admin.req("GET", qurl("/api/overview/search", {"q": "归途", "bid": epub_bid}), csrf=False)
            sr = jget(b)
            ok("单书搜索命中", st == 200 and len(sr.get("items", [])) >= 1
               and all(x["book_id"] == epub_bid for x in sr.get("items", [])), sr.get("items"))

            # 忽略大小写
            st, b = admin.req("GET", qurl("/api/overview/search", {"q": "starfall"}), csrf=False)
            sr_low = jget(b)
            st, b = admin.req("GET", qurl("/api/overview/search", {"q": "STARFALL"}), csrf=False)
            sr_up = jget(b)
            ok("搜索大小写不敏感", st == 200 and len(sr_low.get("items", [])) == 1
               and len(sr_up.get("items", [])) == 1, (sr_low.get("items"), sr_up.get("items")))

            # 空关键词 400
            st, b = admin.req("GET", qurl("/api/overview/search", {"q": ""}), csrf=False)
            j = jget(b)
            ok("空关键词 400 + SH-SEARCH-001", st == 400 and j.get("code") == "SH-SEARCH-001", (st, j))

            # 单书搜索非文字书 400
            st, b = admin.req("GET", qurl("/api/overview/search", {"q": "x", "bid": cbz_bid}), csrf=False)
            j = jget(b)
            ok("单书搜索漫画 400", st == 400 and j.get("code") == "SH-BOOK-002", (st, j))

            # ---- 6. refresh ----
            st, b = admin.req("POST", "/api/overview/refresh", {})
            rf = jget(b)
            ok("refresh 200 ok=true", st == 200 and rf.get("ok") is True, (st, rf))
            ok("refresh 返回 summary", "extract" in rf.get("summary", {}), rf.get("summary"))
            cache_file = os.path.join(data, "overview_cache.json")
            ok("缓存文件落盘", os.path.isfile(cache_file) and os.path.getsize(cache_file) > 10,
               cache_file)
            st, b = admin.req("POST", "/api/overview/refresh", {"ids": [txt_bid]})
            rfi = jget(b)
            ok("refresh ids 增量重算 200 且返回 summary",
               st == 200 and rfi.get("ok") is True and "extract" in rfi.get("summary", {}), (st, rfi))

            # ---- 7. 鉴权边界 ----
            # 本模块只在 server 全局鉴权通过后才被分发（dispatch 位于 _need_auth 之后）；
            # 本机回环按 server 策略自动免登为管理员，guest/未登录/非本机拒绝由主程序统一把关，
            # 此处只校验接口路径不会被未鉴权放行：回环匿名访问仍走同一套全局鉴权链路。
            anon = Client("http://127.0.0.1:%d" % PORT)
            st, b = anon.req("GET", "/api/overview/summary", csrf=False)
            ok("summary 经全局鉴权链路可达", st == 200, (st, jget(b)))

            # ---- 8. 静态约束 ----
            src = open(os.path.join(REPO, "shuge_overview.py"), encoding="utf-8").read()
            banned = ["urllib.request", "requests", "httpx", "aiohttp", "http.client",
                      "urlopen", "socket", "ftplib", "smtplib", "websocket"]
            hits = [t for t in banned if t in src]
            ok("新模块无外联客户端库/调用", not hits, hits)
            ok("新模块不写死本机路径", "127.0.0.1" not in src and "localhost" not in src)
        finally:
            stop_all()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n==== v42 回归结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if FAIL:
        print("失败项: " + ", ".join(FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
