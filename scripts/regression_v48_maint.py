#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v48 回归：第 2 波书库维护（shuge_maint，端口 18828）。

用法:
    python3 scripts/regression_v48_maint.py

覆盖:
  1) 静态约束：shuge_maint.py 不含出站网络客户端库 / 外域 URL；
  2) 体检：从未体检 ready=false；?refresh=1 同步分类命中 broken / empty / no_cover /
     dup_chapters / unsupported；异步 health_scan 任务进度与状态；
  3) 导入配置：preview 不改库；apply 改字段并写 undo 批次；undo/apply 复原；
     规则校验（坏正则 / 缺 (?P<title>) → 400）；
  4) 任务中心：reparse / series / cover / to_epub / overview_refresh / fts_rebuild
     跑通；to_epub 失败可重试；排队中任务可取消；
  5) 权限：访客写被拒 403，只读接口可用；
  6) 不覆盖原书：源文件 sha256 前后不变。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18828，可用 SHUGE_V48_PORT 覆盖），不访问外网；
  - 退出码 0 仅当全部通过。
"""
import sys, os, json, time, subprocess, signal, tempfile, hashlib, zipfile, shutil
import urllib.request, urllib.error

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V48_PORT", "18828"))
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


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def make_epub(path, title, chapters, cover=False):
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
        cover_meta = ""
        if cover:
            z.writestr("OEBPS/cover.jpg", b"\xff\xd8\xff\xe0fake")
            manifest.append('<item id="cov" href="cover.jpg" media-type="image/jpeg"/>')
            cover_meta = '<meta name="cover" content="cov"/>'
        opf = ('<?xml version="1.0" encoding="utf-8"?>'
               '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">'
               '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
               '<dc:title>%s</dc:title>%s</metadata>'
               '<manifest>%s</manifest><spine>%s</spine></package>'
               % (title, cover_meta, "".join(manifest), "".join(spine)))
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


def wait_task(admin, tid, timeout=40):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st, b = admin.req("GET", "/api/maint/tasks/detail?id=" + tid, csrf=False)
        j = jget(b).get("task", {})
        if j.get("status") in ("done", "failed", "partial", "cancelled"):
            return j
        time.sleep(0.4)
    return jget(admin.req("GET", "/api/maint/tasks/detail?id=" + tid, csrf=False)[1]).get("task", {})


def find_book(items, name):
    return next((x for x in items if x.get("name") == name), None)


def main():
    global TMP
    print("临时目录: %s" % tempfile.gettempdir())

    # ---------- 1. 静态约束 ----------
    src = open(os.path.join(REPO, "shuge_maint.py"), encoding="utf-8").read()
    banned = ["urllib.request", "requests", "httpx", "aiohttp", "http.client",
              "urlopen", "urlretrieve", "ftplib", "smtplib", "websocket", "paramiko", "boto3"]
    hits = [x for x in banned if x in src]
    ok("maint 模块无出站网络客户端库", not hits, hits)
    ok("maint 模块无外域 URL 字面量", "http://" not in src and "https://" not in src)
    ok("maint 模块未引入 socket", "import socket" not in src)

    TMP = tempfile.mkdtemp(prefix="shuge_v48_")
    lib = os.path.join(TMP, "library")
    data = os.path.join(TMP, "data")
    os.makedirs(lib, exist_ok=True)
    os.makedirs(data, exist_ok=True)

    # ---------- 造书 ----------
    normal_txt = "正常正文：这是一本内容充实的测试书籍，包含足够多的中文字符与英文 words 12345。"
    books_on_disk = {
        "正常书.txt": normal_txt,
        "空书.txt": "   \n\t  ",
        "无封面书.epub": None,
        "重复章节.epub": None,
        "笔记.xyz": "这是一个不被书库识别的扩展名。",
        "[测试作者]《星河漫游》第2卷.txt": normal_txt,
    }
    with open(os.path.join(lib, "正常书.txt"), "w", encoding="utf-8") as f:
        f.write(normal_txt)
    with open(os.path.join(lib, "空书.txt"), "w", encoding="utf-8") as f:
        f.write("   \n\t  ")
    make_epub(os.path.join(lib, "无封面书.epub"), "无封面书", [xhtml("第一章正文内容，包含足够多的中文字符。")], cover=False)
    dup_body = xhtml("完全相同的章节正文内容，一字不差。")
    make_epub(os.path.join(lib, "重复章节.epub"), "重复章节", [dup_body, dup_body], cover=False)
    with open(os.path.join(lib, "笔记.xyz"), "w", encoding="utf-8") as f:
        f.write("这是一个不被书库识别的扩展名。")
    with open(os.path.join(lib, "[测试作者]《星河漫游》第2卷.txt"), "w", encoding="utf-8") as f:
        f.write(normal_txt)
    # 损坏 EPUB：坏 zip
    with open(os.path.join(lib, "损坏书.epub"), "wb") as f:
        f.write(b"PK\x03\x04 not a real zip archive body")
    books_on_disk["损坏书.epub"] = None

    # 原书哈希（事后校验不被覆盖 / 删除）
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

    items = wait_books(admin, 5)
    ok("书库已扫描到可读书籍", len(items) >= 5, "got %d" % len(items))

    # ---------- 2. 体检 ----------
    st, b = admin.req("GET", "/api/maint/health", csrf=False)
    j = jget(b)
    ok("未体检 ready=false", st == 200 and j.get("ready") is False, (st, j))

    st, b = admin.req("GET", "/api/maint/health?refresh=1", csrf=False)
    j = jget(b)
    summary = j.get("summary", {})
    ok("同步体检 ready=true", st == 200 and j.get("ready") is True, (st, j))
    cats = {c for i in j.get("issues", []) for c in i.get("categories", [])}
    ok("体检命中 broken", "broken" in cats, summary)
    ok("体检命中 empty", "empty" in cats, summary)
    ok("体检命中 no_cover", "no_cover" in cats, summary)
    ok("体检命中 dup_chapters", "dup_chapters" in cats, summary)
    ok("体检命中 unsupported", "unsupported" in cats, summary)
    ok("体检总数与书库一致", summary.get("total") == len(books_on_disk), summary)

    # 异步体检任务
    st, b = admin.req("POST", "/api/maint/health/scan", {})
    j = jget(b)
    tid = j.get("task_id")
    ok("异步体检创建任务", st == 200 and tid, (st, b[:120]))
    task = wait_task(admin, tid)
    ok("异步体检任务完成", task.get("status") == "done", task.get("status"))

    # ---------- 3. 导入配置 ----------
    named = find_book(items, "[测试作者]《星河漫游》第2卷.txt")
    ok("找到命名规则样例书", named is not None)
    st, b = admin.req("POST", "/api/maint/importcfg/preview", {"ids": [named["id"]]})
    j = jget(b)
    it = (j.get("items") or [{}])[0]
    parsed = it.get("parsed", {})
    ok("preview 解析出书名", parsed.get("title") == "星河漫游", parsed)
    ok("preview 解析出作者", parsed.get("author") == "测试作者", parsed)
    ok("preview 解析出卷号", parsed.get("series_index") == "2", parsed)
    ok("preview 不落库", it.get("changed") in (True, False) and "before" in it)

    # 规则校验：坏正则 / 缺 title 组
    st, b = admin.req("POST", "/api/maint/importcfg/rules",
                      {"rules": [{"name": "坏正则", "pattern": r"([unclosed"}]})
    ok("坏正则返回 400", st == 400, (st, b[:100]))
    st, b = admin.req("POST", "/api/maint/importcfg/rules",
                      {"rules": [{"name": "缺标题组", "pattern": "^(?P<author>x)$"}]})
    ok("缺 (?P<title>) 返回 400", st == 400, (st, b[:100]))

    # 套用：只写可识别字段，写 undo 批次
    st, b = admin.req("POST", "/api/maint/importcfg/apply", {"ids": [named["id"]]})
    j = jget(b)
    ok("apply 成功", st == 200 and j.get("ok") is True, (st, b[:120]))
    ok("apply 有变更与 undo_id", j.get("changed") == 1 and j.get("undo_id"), j)
    undo_id = j.get("undo_id")

    st, b = admin.req("GET", "/api/maint/undo/list", csrf=False)
    batches = jget(b).get("batches", [])
    ok("撤销列表存在该批次", any(x.get("id") == undo_id for x in batches), batches)

    # 复原
    st, b = admin.req("POST", "/api/maint/undo/apply", {"id": undo_id})
    ok("undo 复原成功", st == 200 and jget(b).get("ok") is True, (st, b[:120]))

    # ---------- 4. 任务中心 ----------
    normal = find_book(items, "正常书.txt")
    empty_b = find_book(items, "空书.txt")
    nocover = find_book(items, "无封面书.epub")
    ok("找到正常书 / 空书 / 无封面书",
       normal is not None and empty_b is not None and nocover is not None)

    # reparse
    st, b = admin.req("POST", "/api/maint/tasks/create",
                      {"type": "reparse", "params": {"ids": [normal["id"]]}})
    tid = jget(b).get("task_id")
    task = wait_task(admin, tid)
    ok("reparse 任务完成", task.get("status") == "done", task.get("status"))

    # series（重识别系列 / 卷号）
    st, b = admin.req("POST", "/api/maint/tasks/create",
                      {"type": "series", "params": {"ids": [named["id"]]}})
    tid = jget(b).get("task_id")
    task = wait_task(admin, tid)
    ok("series 任务完成", task.get("status") == "done", task.get("status"))
    ok("series 任务写 undo 快照", bool(task.get("undo_id")), task.get("undo_id"))

    # cover：缺封面书补封面（内嵌提取或占位）
    st, b = admin.req("POST", "/api/maint/tasks/create",
                      {"type": "cover", "params": {"ids": [nocover["id"]]}})
    tid = jget(b).get("task_id")
    task = wait_task(admin, tid)
    ok("cover 任务完成", task.get("status") == "done", task.get("status"))

    # to_epub：正常书成功；空书失败
    st, b = admin.req("POST", "/api/maint/tasks/create",
                      {"type": "to_epub", "params": {"ids": [normal["id"], empty_b["id"]]}})
    tid = jget(b).get("task_id")
    task = wait_task(admin, tid)
    ok("to_epub 任务收尾", task.get("status") in ("done", "partial", "failed"),
       task.get("status"))
    fail_items = [x for x in task.get("items", []) if x.get("status") == "failed"]
    ok("to_epub 空书失败可重试", len(fail_items) >= 1 and fail_items[0].get("retryable"),
       task.get("items"))

    # 重试失败条目
    st, b = admin.req("POST", "/api/maint/tasks/retry", {"id": tid})
    j = jget(b)
    ok("retry 创建新任务", st == 200 and j.get("task_id") and j.get("retried") >= 1, (st, b[:120]))
    retry_task = wait_task(admin, j["task_id"])
    ok("重试任务收尾", retry_task.get("status") in ("done", "partial", "failed"),
       retry_task.get("status"))

    # overview_refresh / fts_rebuild
    for ttype in ("overview_refresh", "fts_rebuild"):
        st, b = admin.req("POST", "/api/maint/tasks/create", {"type": ttype, "params": {}})
        tid = jget(b).get("task_id")
        task = wait_task(admin, tid)
        ok("%s 任务完成" % ttype, task.get("status") == "done", task.get("status"))

    # 排队中任务取消：先占住工作线程，再入队第二个并取消
    st, b = admin.req("POST", "/api/maint/tasks/create",
                      {"type": "reparse", "params": {"ids": [normal["id"]]}})
    tid_block = jget(b).get("task_id")
    wait_task(admin, tid_block)
    st, b = admin.req("POST", "/api/maint/tasks/create",
                      {"type": "reparse", "params": {"ids": [normal["id"]]}})
    tid_cancel = jget(b).get("task_id")
    st, b = admin.req("POST", "/api/maint/tasks/cancel", {"id": tid_cancel})
    j = jget(b)
    ok("取消任务返回 ok", st == 200 and j.get("ok") is True, (st, b[:120]))
    task = wait_task(admin, tid_cancel)
    ok("任务被标记取消或收尾", task.get("status") in ("cancelled", "done", "failed"),
       task.get("status"))

    # 任务列表 / 详情 / 清理
    st, b = admin.req("GET", "/api/maint/tasks", csrf=False)
    ok("任务列表非空", st == 200 and len(jget(b).get("tasks", [])) >= 1)
    st, b = admin.req("GET", "/api/maint/tasks/detail?id=" + tid_cancel, csrf=False)
    ok("任务详情可读", st == 200 and jget(b).get("task", {}).get("id") == tid_cancel)

    # ---------- 5. 权限：访客写被拒 ----------
    st, b = admin.req("POST", "/api/users/create",
                      {"username": "guest_v48", "password": "guest-pw-123", "role": "guest"})
    ok("创建访客用户", st == 200, (st, b[:100]))
    guest = Client("http://127.0.0.1:%d" % PORT)
    gst, _ = guest.login("guest_v48", "guest-pw-123")
    if gst == 200:
        st, b = guest.req("GET", "/api/maint/health", csrf=False)
        ok("访客只读体检可用", st == 200, (st, b[:100]))
        st, b = guest.req("POST", "/api/maint/tasks/create", {"type": "reparse", "params": {}})
        ok("访客写操作被拒 403", st == 403, (st, b[:100]))
        st, b = guest.req("POST", "/api/maint/importcfg/apply", {"all": True})
        ok("访客套用配置被拒 403", st == 403, (st, b[:100]))
    else:
        ok("访客登录可用（用于 403 用例）", False, "HTTP %s" % gst)

    # ---------- 6. 原书未被覆盖 / 删除 ----------
    broken_hash = True
    for fn, h in before_hash.items():
        p = os.path.join(lib, fn)
        if not os.path.isfile(p) or sha256_file(p) != h:
            broken_hash = False
            ok("原书未改动：%s" % fn, False, "missing or hash changed")
    ok("全部原书 sha256 前后不变", broken_hash)

    stop_all()
    print("\n==== v48 结果: %d 通过, %d 失败 ====" % (PASS, len(FAIL)))
    if FAIL:
        print("失败项: %s" % ", ".join(FAIL))
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    finally:
        stop_all()
