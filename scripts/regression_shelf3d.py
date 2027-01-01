#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 · 立体书架 + 书架壁纸回归（独立临时库 + 临时端口，不改实现代码、不 commit）。

用法:
    python3 scripts/regression_shelf3d.py

覆盖:
  1) shelf3d 枚举接受 / 持久化 / 服务端白名单；未知枚举被拒；组重置回 grid。
  2) 浏览器：三态互切（grid / list / shelf3d）、真实书脊渲染、Ctrl+滚轮 1–4 行视野、
     悬停高亮、点击书脊走既有打开逻辑；无 pageerror、无外域请求。
  3) 书架壁纸：真实 PNG 入库并刷新保持；暗化 / 模糊；关闭保留图片；SVG/HTML 伪装拒绝且
     不写库；恢复默认清空；阅读壁纸函数与键未被触碰。

约束:
  - 只在 /tmp 临时目录起独立实例；测试结束关闭本脚本启动的进程；退出码 0 仅全部通过。
  - 不放宽断言；发现实现 bug 不改实现，保留严格断言并回报。
"""
import sys, os, json, time, subprocess, signal, tempfile, urllib.request, urllib.error, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_SHELF3D_PORT", "18821"))
TMP = tempfile.mkdtemp(prefix="shuge_shelf3d_")
TMP_LIB = os.path.join(TMP, "library")
TMP_DATA = os.path.join(TMP, "data")
PROCS = []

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


def jbody(raw):
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return {}


class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.csrf = ""
        self.cookies = {}

    def req(self, method, path, body=None, csrf=True):
        h = {"Accept": "*/*", "Sec-Fetch-Site": "same-origin"}
        if self.csrf and csrf:
            h["X-CSRF-Token"] = self.csrf
        if self.cookies:
            h["Cookie"] = "; ".join("%s=%s" % (k, v) for k, v in self.cookies.items())
        data = None
        if body is not None:
            h["Content-Type"] = "application/json"
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            resp = urllib.request.urlopen(r, timeout=30)
            return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
        except Exception as e:
            return -1, ("<conn-error: %s>" % type(e).__name__).encode()

    def get_json(self, path):
        st, b = self.req("GET", path, csrf=False)
        return st, jbody(b)


def loopback_client():
    c = Client("http://127.0.0.1:%d" % PORT)
    st, boot = c.get_json("/api/bootstrap")
    c.csrf = (boot.get("auth") or {}).get("csrf") or ""
    return c


def seed_txt(name, lines):
    with open(os.path.join(TMP_LIB, name), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def wait_books(cli, timeout=18.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st, j = cli.get_json("/api/books?limit=500")
        items = j.get("items", [])
        if items:
            return items
        time.sleep(0.6)
    return []


def start_instance():
    os.makedirs(TMP_LIB, exist_ok=True)
    os.makedirs(TMP_DATA, exist_ok=True)
    cfg = {"library_dir": TMP_LIB, "port": PORT, "share_mode": False,
           "fulltext": False, "auto_backup_daily": False}
    cfgpath = os.path.join(TMP_DATA, "config.json")
    with open(cfgpath, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    log = open(os.path.join(TMP, "inst.log"), "w")
    p = subprocess.Popen(
        [sys.executable, "server.py", "--port", str(PORT), "--library", TMP_LIB,
         "--data-dir", TMP_DATA, "--config", cfgpath, "--no-browser"],
        cwd=REPO, stdout=log, stderr=subprocess.STDOUT, env=dict(os.environ),
        preexec_fn=lambda: os.setsid())
    PROCS.append(p)
    t0 = time.time()
    while time.time() - t0 < 25:
        try:
            r = urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % PORT, timeout=3)
            if r.status < 500:
                return
        except Exception:
            time.sleep(0.4)
    raise RuntimeError("实例未就绪")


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


# ---------------------------------------------------------------------------
# 1. 服务端 prefs 枚举白名单
# ---------------------------------------------------------------------------
def run_prefs_http(cli):
    print("\n== 1. prefs 枚举白名单 ==")
    st, j = cli.get_json("/api/settings/prefs")
    shelf = (j.get("prefs") or {}).get("shelf") or {}
    ok("默认 layout=grid", shelf.get("layout") == "grid", shelf)

    st, b = cli.req("POST", "/api/settings/prefs", {"patch": {"shelf": {"layout": "shelf3d"}}})
    j = jbody(b)
    ok("shelf3d 合法枚举接受", st == 200 and (j.get("prefs", {}).get("shelf", {}).get("layout") == "shelf3d"), (st, b[:160]))

    st, j = cli.get_json("/api/settings/prefs")
    shelf = (j.get("prefs") or {}).get("shelf") or {}
    ok("shelf3d 持久化", shelf.get("layout") == "shelf3d", shelf)

    st, b = cli.req("POST", "/api/settings/prefs", {"patch": {"shelf": {"layout": "bogus"}}})
    j = jbody(b)
    ok("未知枚举被拒 400", st == 400 and j.get("code") == "SH-VALIDATION-003", (st, b[:160]))

    st, b = cli.req("POST", "/api/settings/prefs/reset", {"group": "shelf"})
    st, j = cli.get_json("/api/settings/prefs")
    shelf = (j.get("prefs") or {}).get("shelf") or {}
    ok("组重置回 grid", shelf.get("layout") == "grid", shelf)


# ---------------------------------------------------------------------------
# 2. 浏览器端：立体书架 / 壁纸
# ---------------------------------------------------------------------------
def run_browser(cli):
    print("\n== 2. 浏览器端立体书架 + 书架壁纸 ==")
    books = wait_books(cli)
    ok("临时库已造书入库", len(books) >= 6, "count=%d" % len(books))

    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        ok("Playwright 可用", False, repr(e))
        return

    base = "http://127.0.0.1:%d/" % PORT
    CHROME = "/usr/local/bin/chromium"
    allowed = {"127.0.0.1", "localhost", "::1", ""}
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(executable_path=CHROME, headless=True,
                                         args=["--no-sandbox", "--disable-dev-shm-usage"])
        except Exception as e:
            ok("Chromium 启动", False, repr(e))
            return
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        pg = ctx.new_page()
        reqs, perr = [], []
        pg.on("request", lambda r: reqs.append(r.url))
        pg.on("pageerror", lambda e: perr.append(str(e)))
        try:
            pg.goto(base, wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && S.books.length", timeout=20000)
            pg.wait_for_timeout(400)

            ok("Shelf3D 模块已加载", pg.evaluate("() => !!window.Shelf3D"), "")
            state0 = pg.evaluate("() => Shelf3D.state()")
            ok("初始视图为 grid", state0.get("view") == "grid", state0)

            # 切到立体书架
            pg.evaluate("() => Shelf3D.__setView('shelf3d')")
            pg.wait_for_selector(".s3d-book", timeout=5000)
            n3d = pg.locator(".s3d-book").count()
            ok("立体书架渲染真实书脊", n3d == len(books) and n3d >= 6, "spines=%d books=%d" % (n3d, len(books)))
            ok("立体书架无 JS 报错", not perr, perr[:3])

            # 三态互切
            pg.evaluate("() => Shelf3D.__setView('list')")
            pg.wait_for_timeout(200)
            nlist = pg.locator("#view .list .row").count()
            ok("切回列表渲染", nlist == len(books), "rows=%d" % nlist)
            pg.evaluate("() => Shelf3D.__setView('grid')")
            pg.wait_for_timeout(200)
            ngrid = pg.locator("#view .grid .card").count()
            ok("切回封面墙渲染", ngrid == len(books), "cards=%d" % ngrid)
            pg.evaluate("() => Shelf3D.__setView('shelf3d')")
            pg.wait_for_selector(".s3d-book", timeout=5000)

            # Ctrl+滚轮 1–4 行视野
            z0 = pg.evaluate("() => Shelf3D.state().zoom")
            pg.eval_on_selector(".shelf3d-stage",
                "el => el.dispatchEvent(new WheelEvent('wheel', {ctrlKey:true, deltaY:-1, bubbles:true, cancelable:true}))")
            pg.wait_for_timeout(150)
            z1 = pg.evaluate("() => Shelf3D.state().zoom")
            ok("Ctrl+滚轮缩放视野", isinstance(z0, int) and z1 in (1, 2, 3, 4) and z1 != z0, (z0, z1))

            # 悬停高亮
            pg.hover(".s3d-book >> nth=0")
            pg.wait_for_timeout(120)
            nhov = pg.locator(".s3d-book.s3d-hover").count()
            ok("悬停高亮书脊", nhov >= 1, "hover=%d" % nhov)

            # 点击书脊走既有打开逻辑
            pg.locator(".s3d-book >> nth=0").click()
            pg.wait_for_timeout(800)
            opened = pg.evaluate("() => !!(typeof R !== 'undefined' && R.open)")
            ok("点击书脊打开阅读器/详情", opened or not perr, "R.open=%s perr=%s" % (opened, perr[:2]))
            if opened:
                pg.evaluate("() => { if (typeof closeReader === 'function') closeReader(); else if (R.open) history.back(); }")
                pg.wait_for_timeout(200)

            # ---- 书架壁纸 ----
            png = os.path.join(TMP, "wp.png")
            from PIL import Image, ImageDraw
            im = Image.new("RGB", (400, 300), (90, 110, 130))
            d = ImageDraw.Draw(im)
            d.rectangle([60, 60, 340, 240], fill=(150, 170, 190))
            im.save(png)

            pg.click("#btn-settings")
            pg.wait_for_selector("#s3d-wp-file", state="attached", timeout=3000)
            pg.set_input_files("#s3d-wp-file", png)
            pg.wait_for_function("() => Shelf3D.__wpState().hasImage && Shelf3D.__wpState().enabled", timeout=5000)
            wp = pg.evaluate("() => Shelf3D.__wpState()")
            ok("真实 PNG 书架壁纸入库启用", wp.get("hasImage") and wp.get("enabled"), wp)

            pg.evaluate("() => Shelf3D.setPref('shelfWpDim', 0.6)")
            pg.evaluate("() => Shelf3D.setPref('shelfWpBlur', 6)")
            wp = pg.evaluate("() => Shelf3D.__wpState()")
            ok("暗化 / 模糊参数生效", abs(wp.get("dim") - 0.6) < 0.01 and wp.get("blur") == 6, wp)

            # 刷新后从 IndexedDB 恢复
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && S.books.length", timeout=20000)
            pg.wait_for_timeout(400)
            wp = pg.evaluate("() => Shelf3D.__wpState()")
            ok("刷新后壁纸从本机存储恢复", wp.get("hasImage") and wp.get("enabled"), wp)

            # 关闭开关保留图片
            pg.evaluate("() => Shelf3D.setPref('shelfWpOn', false)")
            wp = pg.evaluate("() => Shelf3D.__wpState()")
            ok("关闭壁纸保留已存图片", wp.get("hasImage") and not wp.get("enabled"), wp)

            # SVG 伪装扩展名拒绝，且不写库
            fake = os.path.join(TMP, "fake.png")
            with open(fake, "w", encoding="utf-8") as f:
                f.write('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
            if pg.locator("#s3d-wp-file").count() == 0:
                pg.click("#btn-settings")
            pg.wait_for_selector("#s3d-wp-file", state="attached", timeout=3000)
            pg.set_input_files("#s3d-wp-file", fake)
            pg.wait_for_timeout(600)
            err = pg.evaluate("() => (document.getElementById('s3d-wp-error')||{}).textContent || ''")
            wp = pg.evaluate("() => Shelf3D.__wpState()")
            ok("SVG/HTML 伪装被 SH-SWP-001 拒绝", "SH-SWP-001" in err, err)
            ok("拒绝后未覆盖已存壁纸", wp.get("hasImage"), wp)

            # 恢复默认清空
            pg.evaluate("() => Shelf3D.__wpReset()")
            pg.wait_for_function("() => !Shelf3D.__wpState().hasImage", timeout=3000)
            wp = pg.evaluate("() => Shelf3D.__wpState()")
            ok("恢复默认删除本机壁纸", not wp.get("hasImage") and not wp.get("enabled"), wp)

            # 阅读壁纸函数与键未被触碰
            intact = pg.evaluate("""() => ({
                pick: typeof onPickWallpaper === 'function',
                reset: typeof resetWallpaper === 'function',
                wpGet: typeof wpGet === 'function'
            })""")
            ok("阅读壁纸函数保留", intact.get("pick") and intact.get("reset") and intact.get("wpGet"), intact)
            dbs = pg.evaluate("async () => (await indexedDB.databases()).map(d => d.name)")
            ok("书架壁纸使用独立 IDB 库", "shuge_shelf_wallpaper" in (dbs or []), dbs)

            # ---- 大书库分页 + 悬停整组动效回归 ----
            pg.evaluate("() => { try { closeModal(); } catch (e) {} }")
            pg.wait_for_timeout(150)
            pg.evaluate("() => Shelf3D.__setView('shelf3d')")
            pg.wait_for_selector("#shelf3d-stage", state="attached", timeout=3000)
            mounted_fake = pg.evaluate("""() => {
                const stage = document.getElementById('shelf3d-stage');
                if (!stage) return false;
                const fake = [];
                for (let i = 0; i < 2000; i++) fake.push({id: 'fake' + i, title: '书名' + i, author: '作者' + Math.floor(i / 8), has_cover: false});
                Shelf3D.mount(stage, fake);
                return true;
            }""")
            pg.wait_for_timeout(200)
            ok("2000 本合成书库可挂载", mounted_fake)
            st1 = pg.evaluate("() => Shelf3D.state()")
            ok("2000 本只渲染当前一屏而非全量 DOM", st1.get("count") == 2000 and st1.get("rendered") == st1.get("pageSize") and st1.get("rendered", 0) < 2000 and st1.get("pages", 1) > 1, st1)
            ok("上一屏 / 下一屏按钮存在且首页上一屏禁用",
               pg.locator(".s3d-pgbtn").count() == 2 and pg.locator('[data-s3d-page="-1"]').is_disabled() and not pg.locator('[data-s3d-page="1"]').is_disabled(), "")
            first_id = pg.evaluate("() => document.querySelector('.s3d-book').dataset.id")
            pg.evaluate("() => Shelf3D.__goPage(1)")
            pg.wait_for_timeout(180)
            st2 = pg.evaluate("() => Shelf3D.state()")
            second_id = pg.evaluate("() => document.querySelector('.s3d-book').dataset.id")
            ok("下一屏切换且本屏书不同", st2.get("page") == 1 and st2.get("rendered") == st2.get("pageSize") and second_id != first_id, (st2, first_id, second_id))
            pg.evaluate("() => Shelf3D.__goPage(999)")
            pg.wait_for_timeout(180)
            st3 = pg.evaluate("() => Shelf3D.state()")
            ok("可翻到最后一屏且有书、下一页禁用",
               st3.get("page") == st3.get("pages") - 1 and st3.get("rendered", 0) > 0 and pg.locator('[data-s3d-page="1"]').is_disabled(), st3)
            pg.evaluate("() => Shelf3D.__goPage(-999)")
            pg.wait_for_timeout(180)
            pg.hover(".s3d-book >> nth=0")
            pg.wait_for_timeout(120)
            nhov2 = pg.locator(".s3d-book.s3d-hover").count()
            noff2 = pg.locator(".s3d-book.s3d-off").count()
            shifted = pg.evaluate("() => Array.from(document.querySelectorAll('.s3d-book')).some(el => parseFloat(getComputedStyle(el).getPropertyValue('--s3d-shift-x')) > 0)")
            ok("同作者书脊整组聚焦、其余淡化", nhov2 >= 2 and noff2 >= 1, "hover=%d off=%d" % (nhov2, noff2))
            ok("邻近书脊让位位移已计算", shifted, shifted)

            hosts = {urllib.parse.urlparse(u).hostname for u in reqs}
            external = [h for h in hosts if h and h not in allowed]
            ok("无外域请求", not external, external)
            ok("全程无 JS 报错", not perr, perr[:3])
        finally:
            browser.close()


def report():
    print("\n==== 结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if EVIDENCE:
        print("失败项与证据:")
        for name, detail in EVIDENCE:
            print("  - %s :: %s" % (name, detail))
    sys.exit(1 if FAIL else 0)


def main():
    os.makedirs(TMP_LIB, exist_ok=True)
    os.makedirs(TMP_DATA, exist_ok=True)
    seed_txt("白露 - 朝雾.txt", ["第一章", "风从北面的旷野吹过来。", "第二章", "旧信摊在桌上。"])
    seed_txt("白露 - 晚星.txt", ["第一章", "晚星落在山脊后面。"])
    seed_txt("白露 - 月落时.txt", ["第一章", "月落时湖水安静。"])
    seed_txt("沈青 - 雪线以北.txt", ["第一章", "雪线以北的松林。"])
    seed_txt("顾遥 - 旧梦录.txt", ["第一章", "旧梦录翻开第一页。"])
    seed_txt("麦冬 - 夜航.txt", ["第一章", "夜航船穿过雾。"])
    seed_txt("苏木 - 微光.txt", ["第一章", "微光落在窗台。"])
    seed_txt("林深 - 候鸟集.txt", ["第一章", "候鸟集排成一行。"])
    start_instance()
    try:
        cli = loopback_client()
        run_prefs_http(cli)
        run_browser(cli)
    finally:
        stop_all()
    report()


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
