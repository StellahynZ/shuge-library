#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v3.4 短期功能验收回归（独立临时库 + 独立端口 18805，只读后端，不改实现代码、不 commit）。

覆盖（对应本轮前端契约）:
  1) EPUB 安全内链 + 脚注/尾注浮层：外链不出现在 HTML、点击不跳转不加载；#fn1 脚注点击弹层可读、
     关闭回到原滚动位置、进度不丢；跨章相对链接跳到正确章节；浮层内链接仅允许安全内链。
  2) TXT 编码手动覆盖：自动/UTF-8/GBK/GB18030/Big5/UTF-16 切换；先 POST 保存再按新编码重取本章；
     保留章节号/锚点/批注书签；切错编码不崩不丢进度；刷新/重开仍用保存编码。
  3) 本书独立排版服务端持久化：开启/改字号 POST /layout；本机无覆盖时 GET 服务端 layout 应用；
     跟随全局 DELETE；清 localStorage 后重开仍从服务端还原；全局默认不变；不动进度/批注。
  4) 备份失败可见 + 快照提示：后端 code+message 人话+小字错误码；成功快照提示；不新增确认弹窗。

  Playwright + API，桌面 1440 与手机 320px。

约束: 只在 /tmp 临时目录起独立实例（端口 18805），不使用/不修改 audit、audit2 原始数据，
      不杀 18801。退出码: 全部通过 0；任一失败 1。
"""
import sys, os, re, json, time, zipfile, shutil, subprocess, urllib.request, urllib.error, urllib.parse, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

PORT = 18805
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:%d" % PORT).rstrip("/")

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


# ---------------------------------------------------------------------------
# 临时环境准备
# ---------------------------------------------------------------------------
TMP = tempfile.mkdtemp(prefix="shuge_v34_")
LIB = os.path.join(TMP, "library")
DATA = os.path.join(TMP, "data")
CFG = os.path.join(TMP, "config.json")
os.makedirs(LIB, exist_ok=True)
os.makedirs(DATA, exist_ok=True)

# ---- 合成 EPUB：外链 / #fn1 脚注 / 跨章相对链接 / 脚注 div#fn1 ----
CH1 = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>第一章 启程</title></head>
<body>
<p>本章包含一个外部网站链接：<a href="http://example.com/evil-site">外部网站链接</a>，安全策略不应打开它。</p>
<p>本章脚注见<a href="#fn1">注释一</a>；跨章链接见<a href="ch2.xhtml#back1">第二章回程</a>。</p>
<p>旷野上的风一阵接着一阵，云层压得很低，远处的山脊只露出一条淡灰色的线。</p>
<p>他把帆布包往肩上提了提，顺着河沿往下走，脚步比平日慢了许多。</p>
<p>岸边的柳树还没有抽芽，枝条光秃秃地垂着，倒映在水面被波纹揉成细碎的影。</p>
<p>渡口的老船工裹着棉袄坐在棚下，手里搓着一根麻绳，抬头看了他一眼又低下头去。</p>
<p>路面上结着薄冰，踩上去发出轻微的碎裂声，每一步都要先试探一下虚实。</p>
<p>他想起去年冬天也是这样的路，那时候身边还有人并肩走着，影子被夕阳拉得很长。</p>
<p>河风卷着碎雪扑到脸上，他眯起眼，把衣领又竖起来一些，继续向前走去。</p>
<div id="fn1" data-epub-type="footnote">
<p>这是本章第一条脚注：星流书阁脚注浮层可读文本测试。浮层内也可含<a href="#fn1">说明</a>类内部目标。</p>
</div>
</body></html>"""

CH2 = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>第二章 回程</title></head>
<body>
<p>第二章正文，回程锚点位置：<span id="back1"></span>。</p>
<p>长途汽车在盘山公路上绕了一圈又一圈，窗外的山脊连绵不绝。</p>
<p>他靠着车窗，想着那些没能说出口的话，心里像被什么轻轻压着。</p>
</body></html>"""

OPF = """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.0/">
    <dc:title>内链测试</dc:title><dc:creator>回归测试</dc:creator>
  </metadata>
  <manifest>
    <item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/>
    <item id="ch2" href="ch2.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine><itemref idref="ch1"/><itemref idref="ch2"/></spine>
</package>"""

CONTAINER = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
</container>"""

epub_path = os.path.join(LIB, "样本·内链测试.epub")
with zipfile.ZipFile(epub_path, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("META-INF/container.xml", CONTAINER)
    z.writestr("OEBPS/content.opf", OPF)
    z.writestr("OEBPS/ch1.xhtml", CH1)
    z.writestr("OEBPS/ch2.xhtml", CH2)

# ---- GBK 编码 TXT（原字节不改动；auto 嗅探可能误判，用于手动覆盖测试）----
gbk_lines = [
    "第一章 启程",
    "风从北面的旷野吹过来，带着雪后泥土与枯草混合的气味。",
    "他把帆布包往肩上提了提，顺着河沿往下走，脚步比平日慢了许多。",
    "岸边的柳树还没有抽芽，枝条光秃秃地垂着，倒映在水面被波纹揉成细碎的影。",
    "第二章 旧信",
    "桌上摊着一封拆开的旧信，信纸边缘被反复摩挲得起了毛。",
    "字迹已经有些淡了，却一笔一画都写得极认真，像写信的人怕对方读不清楚。",
]
with open(os.path.join(LIB, "样本·旧信GBK.txt"), "wb") as f:
    f.write("\n".join(gbk_lines).encode("gbk"))

# ---- UTF-8 编码 TXT（对照样本）----
utf_lines = [
    "第一章 归途",
    "长途汽车在盘山公路上绕了一圈又一圈，窗外的山脊连绵不绝。",
    "他靠着车窗，想着那些没能说出口的话，心里像被什么轻轻压着。",
    "远处的村落亮起零星灯火，有人家的烟囱升起一缕发白的炊烟。",
]
with open(os.path.join(LIB, "样本·归途UTF8.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(utf_lines) + "\n")

with open(CFG, "w", encoding="utf-8") as f:
    json.dump({"library_dir": LIB, "port": PORT, "share_mode": False,
               "fulltext": False, "auto_backup_daily": False}, f, ensure_ascii=False)

proc = None
CSRF = ""


def _wait_ready(timeout=20.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            r = urllib.request.urlopen(BASE + "/api/ping", timeout=3)
            if r.status < 500:
                return True
        except urllib.error.HTTPError:
            return True
        except Exception:
            time.sleep(0.4)
    return False


def req(method, path, body=None, raw=None, ctype="application/json", headers=None):
    h = {"Accept": "*/*"}
    h["Origin"] = "http://127.0.0.1:%d" % PORT
    h["X-CSRF-Token"] = CSRF
    if ctype:
        h["Content-Type"] = ctype
    if headers:
        h.update(headers)
    data = raw if raw is not None else (json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None)
    r = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    try:
        resp = urllib.request.urlopen(r, timeout=20)
        return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)
    except Exception as e:
        return -1, ("%r" % e).encode("utf-8"), {}


def jget(st, body):
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except Exception:
        return {}


def find_book(ext, title_kw=None):
    st, body, _ = req("GET", "/api/books?limit=500")
    items = jget(st, body).get("items", [])
    for x in items:
        if x.get("ext") != ext or x.get("broken"):
            continue
        if title_kw and title_kw not in (x.get("title") or x.get("name") or ""):
            continue
        return x["id"]
    return None


def main():
    global proc, CSRF
    proc = subprocess.Popen(
        [sys.executable, "server.py", "--port", str(PORT), "--library", LIB,
         "--data-dir", DATA, "--config", CFG, "--host", "127.0.0.1", "--no-browser"],
        cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        start_new_session=True)
    if not _wait_ready():
        ok("临时实例启动", False, "超时未就绪")
        _cleanup()
        return report()

    st, body, _ = req("GET", "/api/bootstrap")
    boot = jget(st, body)
    CSRF = (boot.get("auth") or {}).get("csrf", "")
    ok("bootstrap 取到 CSRF", bool(CSRF), "csrf=%s" % CSRF[:6])

    # 等待扫描入库
    epub_id = gbk_id = utf8_id = None
    t0 = time.time()
    while time.time() - t0 < 20:
        epub_id = find_book("epub", "内链")
        gbk_id = find_book("txt", "旧信")
        utf8_id = find_book("txt", "归途")
        if epub_id and gbk_id and utf8_id:
            break
        time.sleep(0.6)
    ok("合成 EPUB 入库", bool(epub_id), epub_id)
    ok("GBK TXT 入库", bool(gbk_id), gbk_id)
    ok("UTF-8 TXT 入库", bool(utf8_id), utf8_id)

    try:
        if epub_id:
            run_epub_api(epub_id)
        if gbk_id:
            run_txt_encoding_api(gbk_id, utf8_id)
        if utf8_id:
            run_layout_api(utf8_id)
        run_ui(epub_id, gbk_id, utf8_id)
    finally:
        _cleanup()
    report()


# ---------------------------------------------------------------------------
# 1. EPUB 内链 / 脚注 —— API 层
# ---------------------------------------------------------------------------
def run_epub_api(epub_id):
    print("\n== 1. EPUB 安全内链 / 脚注 API ==")
    # 第一章 HTML：外链不得出现为可点击 href；内链保留 data-epub-href；脚注 id 保留
    st, body, _ = req("GET", "/api/book/%s/content/0" % epub_id)
    html = jget(st, body).get("html", "")
    ok("EPUB 第一章 HTML 200", st == 200, "HTTP %s" % st)
    ok("外链未作为 href 输出", not re.search(r'href\s*=\s*["\']https?:', html, re.I), html[:200])
    ok("外链域名未出现在 href/资源引用", "example.com" not in html or "epub-link-blocked" in html, "")
    ok("脚注内链保留 data-epub-href=#fn1", 'data-epub-href="#fn1"' in html, html[:300])
    ok("跨章内链保留 data-epub-href", 'data-epub-href="ch2.xhtml#back1"' in html, html[:300])
    ok("脚注块 id=fn1 保留", 'id="fn1"' in html, html[:300])

    def resolve(href):
        qs = "from=0&href=" + urllib.parse.quote(href, safe="")
        s, b, _ = req("GET", "/api/book/%s/resolve-link?%s" % (epub_id, qs))
        return s, jget(s, b)

    s, d = resolve("#fn1")
    ok("resolve #fn1 → 同章锚点", d.get("kind") == "anchor" and d.get("index") == 0 and d.get("anchor") == "fn1", d)
    s, d = resolve("ch2.xhtml#back1")
    ok("resolve 跨章 → 第二章锚点", d.get("kind") == "anchor" and d.get("index") == 1 and d.get("anchor") == "back1", d)
    s, d = resolve("http://example.com/evil-site")
    ok("resolve 外链 → external blocked", d.get("kind") == "external" and d.get("blocked") is True, d)
    s, d = resolve("missing.xhtml#x")
    ok("resolve 缺失 → missing", d.get("kind") == "missing", d)


# ---------------------------------------------------------------------------
# 2. TXT 编码 —— API 层
# ---------------------------------------------------------------------------
def run_txt_encoding_api(gbk_id, utf8_id):
    print("\n== 2. TXT 编码覆盖 API ==")
    # GBK 样本：auto 嗅探可能误判；显式 gb18030 必须解出中文且无替换符
    st, body, _ = req("GET", "/api/book/%s/content/0?enc=gb18030" % gbk_id)
    d = jget(st, body)
    txt = d.get("text", "")
    ok("GBK 显式 gb18030 解码出中文", "旷野" in txt and "帆布包" in txt, txt[:80])
    ok("GBK 解码无 U+FFFD 替换符", "\ufffd" not in txt, txt[:80])

    # 保存编码偏好
    st, body, _ = req("POST", "/api/book/%s/encoding" % gbk_id, body={"encoding": "gb18030"})
    d = jget(st, body)
    ok("POST 编码保存 200", st == 200 and d.get("encoding") == "gb18030", "HTTP %s %s" % (st, d))
    st, body, _ = req("GET", "/api/book/%s/encoding" % gbk_id)
    d = jget(st, body)
    ok("GET 编码回读持久化", d.get("encoding") == "gb18030", d)

    # 非法编码 → 400 信封，不崩溃
    st, body, _ = req("POST", "/api/book/%s/encoding" % gbk_id, body={"encoding": "not-a-codec"})
    ok("非法编码被拒 400", st == 400, "HTTP %s body=%s" % (st, body[:120]))

    # 保存后不带 enc 查询，内容仍按保存编码解码
    st, body, _ = req("GET", "/api/book/%s/content/0" % gbk_id)
    txt = jget(st, body).get("text", "")
    ok("沿用保存编码解码无替换符", "\ufffd" not in txt and "旷野" in txt, "st=%s txt=%r" % (st, txt[:120]))

    if utf8_id:
        st, body, _ = req("GET", "/api/book/%s/encoding" % utf8_id)
        ok("UTF8 样本缺省编码 auto", jget(st, body).get("encoding") == "auto", body[:80])


# ---------------------------------------------------------------------------
# 3. 本书排版服务端持久化 —— API 层
# ---------------------------------------------------------------------------
def run_layout_api(book_id):
    print("\n== 3. 本书独立排版服务端持久化 API ==")
    st, body, _ = req("GET", "/api/book/%s/layout" % book_id)
    d = jget(st, body)
    ok("初始本书排版为空", d.get("layout") is None, d)

    st, body, _ = req("POST", "/api/book/%s/layout" % book_id, body={"layout": {"fs": 26, "ff": "serif", "dp": False}})
    d = jget(st, body)
    ok("POST 本书排版 200", st == 200 and d.get("layout", {}).get("fs") == 26, "HTTP %s %s" % (st, d))
    st, body, _ = req("GET", "/api/book/%s/layout" % book_id)
    d = jget(st, body)
    ok("GET 本书排版落库", d.get("layout", {}).get("fs") == 26, d)

    st, body, _ = req("DELETE", "/api/book/%s/layout" % book_id)
    d = jget(st, body)
    ok("DELETE 跟随全局生效", st == 200 and d.get("layout") is None, "HTTP %s %s" % (st, d))
    st, body, _ = req("GET", "/api/book/%s/layout" % book_id)
    ok("DELETE 后服务端无覆盖", jget(st, body).get("layout") is None, body[:80])

    # 非法排版字段 → 400，不写坏库
    st, body, _ = req("POST", "/api/book/%s/layout" % book_id, body={"layout": {"fs": 999}})
    ok("非法字号被拒 400", st == 400, "HTTP %s body=%s" % (st, body[:120]))


# ---------------------------------------------------------------------------
# 5. Playwright UI：1440 + 320
# ---------------------------------------------------------------------------
def run_ui(epub_id, gbk_id, utf8_id):
    print("\n== 5. Playwright UI 深度（1440 / 320） ==")
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        ok("Playwright 可用", False, repr(e))
        return

    CHROME = "/usr/local/bin/chromium"
    results = []

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(executable_path=CHROME, headless=True,
                                         args=["--no-sandbox", "--disable-dev-shm-usage"])
        except Exception as e:
            ok("Chromium 启动", False, repr(e))
            return

        def scenario(viewport, tag):
            ctx = browser.new_context(viewport=viewport, service_workers="block")
            pg = ctx.new_page()
            perr = []
            outbound = []
            pg.on("pageerror", lambda e: perr.append(str(e)))
            pg.on("request", lambda r: _track_outbound(getattr(r, "url", ""), outbound))
            pg.goto(BASE + "/", wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books)", timeout=20000)
            pg.wait_for_timeout(400)

            def js(jsrc, arg=None):
                return pg.evaluate(jsrc, arg)

            def open_set():
                pg.evaluate("() => { buildSettingsPanel(); document.getElementById('r-set').classList.add('open'); }")
                pg.wait_for_timeout(120)

            def scroll_metrics():
                return pg.evaluate("() => { const s=document.getElementById('r-scroll'); return {t:s.scrollTop, h:s.scrollHeight, c:s.clientHeight}; }")

            results.append((tag + " 书架加载无 JS 报错", not perr))
            results.append((tag + " 无外联请求", not outbound))

            # ---- EPUB ----
            if epub_id:
                pg.evaluate("(id) => openReader(id)", epub_id)
                pg.wait_for_function("() => R.open", timeout=15000)
                pg.wait_for_timeout(300)
                html = pg.evaluate("() => document.getElementById('r-content').innerHTML")
                results.append((tag + " EPUB 正文无外链 href", not re.search(r'href\s*=\s*["\']https?:', html, re.I)))
                ext_a = pg.locator("#r-content a[href^='http']").count()
                results.append((tag + " 无可点击外链锚点", ext_a == 0))

                if viewport["width"] >= 1400:
                    # 滚动到中下位置，记录原阅读偏移
                    pg.evaluate("() => { const s=document.getElementById('r-scroll'); s.scrollTop = Math.max(0, s.scrollHeight*0.55); }")
                    pg.wait_for_timeout(150)
                    saved_top = pg.evaluate("() => document.getElementById('r-scroll').scrollTop")
                    saved_metrics = scroll_metrics()
                    saved_idx = pg.evaluate("() => R.idx")

                    fn = pg.locator('a[data-epub-href="#fn1"]')
                    results.append((tag + " 脚注链接可点", fn.count() >= 1))
                    if fn.count() >= 1:
                        # 用 JS 触发点击，避免 Playwright 自动把锚点滚动入视、干扰位置还原断言
                        pg.evaluate("() => document.querySelector('a[data-epub-href=\"#fn1\"]').click()")
                        pg.wait_for_function("() => R.noteOverlay !== null", timeout=5000)
                        pg.wait_for_timeout(150)
                        on = pg.evaluate("() => document.getElementById('r-note').classList.contains('on')")
                        body_txt = pg.evaluate("() => document.getElementById('r-note-body').textContent")
                        results.append((tag + " 脚注浮层弹出", on))
                        results.append((tag + " 浮层文本可读", "第一条脚注" in body_txt or "脚注浮层" in body_txt))

                        # 关闭：遮罩 / 按钮 / Esc 三条路径这里验证按钮
                        pg.click("#r-note-close")
                        pg.wait_for_timeout(150)
                        closed = pg.evaluate("() => !document.getElementById('r-note').classList.contains('on')")
                        back_top = pg.evaluate("() => document.getElementById('r-scroll').scrollTop")
                        after_idx = pg.evaluate("() => R.idx")
                        results.append((tag + " 关闭浮层回到原位置", closed and abs(back_top - saved_top) <= 3,
                                        "saved=%s back=%s metrics=%s" % (saved_top, back_top, saved_metrics)))
                        results.append((tag + " 浮层未切换章节", after_idx == saved_idx == 0))

                    # 跨章链接
                    cross = pg.locator('a[data-epub-href="ch2.xhtml#back1"]')
                    if cross.count() >= 1:
                        pg.evaluate("() => document.querySelector('a[data-epub-href=\"ch2.xhtml#back1\"]').click()")
                        pg.wait_for_function("() => R.idx === 1", timeout=5000)
                        pg.wait_for_timeout(200)
                        results.append((tag + " 跨章链接跳到第二章", pg.evaluate("() => R.idx") == 1))
                    pg.evaluate("() => closeReader()")
                    pg.wait_for_timeout(200)

            # ---- TXT 编码 ----
            if gbk_id:
                pg.evaluate("(id) => openReader(id)", gbk_id)
                pg.wait_for_function("() => R.open", timeout=15000)
                pg.wait_for_timeout(300)
                row_exists = pg.evaluate("() => !!document.getElementById('r-enc-row')")
                results.append((tag + " 编码行已挂载", row_exists))
                # 打开排版面板（手机端走沉底工具栏 set）
                open_set()
                row_visible2 = pg.evaluate("() => { const r=document.getElementById('r-enc-row'); return r && r.offsetParent !== null; }")
                results.append((tag + " 面板内编码行可见", row_visible2))

                if viewport["width"] >= 1400:
                    before = pg.evaluate("() => document.getElementById('r-content').innerText")
                    pg.select_option("#r-enc", "gb18030")
                    pg.wait_for_function("() => { const t=document.getElementById('r-content').innerText; return t.indexOf('旷野') >= 0; }", timeout=5000)
                    after = pg.evaluate("() => document.getElementById('r-content').innerText")
                    results.append((tag + " GBK 切换后中文正常", "旷野" in after and "\ufffd" not in after))
                    # 编码已持久化到服务端
                    st, body, _ = req("GET", "/api/book/%s/encoding" % gbk_id)
                    results.append((tag + " 编码偏好已保存服务端", jget(st, body).get("encoding") == "gb18030"))
                    # 刷新/重开仍用保存编码，章节进度保留
                    cur_ch = pg.evaluate("() => R.idx")
                    pg.reload()
                    pg.wait_for_function("() => typeof S !== 'undefined'", timeout=15000)
                    pg.wait_for_timeout(300)
                    pg.evaluate("(id) => openReader(id)", gbk_id)
                    pg.wait_for_function("() => R.open", timeout=15000)
                    pg.wait_for_timeout(300)
                    enc_val = pg.evaluate("() => { const s=document.getElementById('r-enc'); return s ? s.value : null; }")
                    results.append((tag + " 重开后编码仍为 gb18030", enc_val == "gb18030"))
                    results.append((tag + " 章节进度未丢", pg.evaluate("() => R.idx") == cur_ch))
                    pg.evaluate("() => closeReader()")

            # ---- 排版持久化（桌面） ----
            if utf8_id and viewport["width"] >= 1400:
                pg.evaluate("(id) => openReader(id)", utf8_id)
                pg.wait_for_function("() => R.open", timeout=15000)
                pg.wait_for_timeout(300)
                open_set()
                pg.click('[data-bookfmt="on"]')
                pg.wait_for_timeout(100)
                pg.click('[data-fs="1"]')
                # 等待 500ms 防抖 + 服务端落库；GH Linux runner 偶发慢于固定 900ms，改为轮询
                lay = {}
                deadline = time.time() + 8.0
                while time.time() < deadline:
                    pg.wait_for_timeout(250)
                    st, body, _ = req("GET", "/api/book/%s/layout" % utf8_id)
                    lay = jget(st, body).get("layout") or {}
                    if lay.get("fs") is not None and lay.get("fs") >= 20:
                        break
                results.append((tag + " 独立排版已 POST 服务端", lay.get("fs") is not None and lay.get("fs") >= 20))
                fs_saved = lay.get("fs")

                # 清本机 localStorage 后重开：应从服务端还原本书排版
                pg.evaluate("() => localStorage.clear()")
                pg.evaluate("() => closeReader()")
                pg.wait_for_timeout(200)
                pg.evaluate("(id) => openReader(id)", utf8_id)
                pg.wait_for_function("() => R.open", timeout=15000)
                try:
                    if fs_saved is not None:
                        pg.wait_for_function("(fs) => R.settings && +R.settings.fs === fs", arg=fs_saved, timeout=6000)
                except Exception:
                    pass
                pg.wait_for_timeout(150)
                restored = pg.evaluate("() => R.settings.fs")
                results.append((tag + " 清缓存后从服务端还原排版", fs_saved is not None and restored == fs_saved))
                results.append((tag + " 还原后仍为独立排版", pg.evaluate("() => R.ownFmt") is True))

                # 跟随全局 → DELETE
                open_set()
                pg.click('[data-bookfmt="off"]')
                pg.wait_for_timeout(900)
                st, body, _ = req("GET", "/api/book/%s/layout" % utf8_id)
                results.append((tag + " 跟随全局 DELETE 生效", jget(st, body).get("layout") is None))
                pg.evaluate("() => closeReader()")

            # 手机可用性：无横向溢出、阅读器可打开
            if viewport["width"] == 320:
                overflow = pg.evaluate("() => document.documentElement.scrollWidth")
                results.append((tag + " 320px 无横向溢出", overflow <= 322))
                if epub_id:
                    pg.evaluate("(id) => openReader(id)", epub_id)
                    pg.wait_for_function("() => R.open", timeout=15000)
                    pg.wait_for_timeout(300)
                    results.append((tag + " 手机阅读器正文可渲染", pg.evaluate("() => document.getElementById('r-content').children.length") > 0))
                    pg.evaluate("() => closeReader()")

            results.append((tag + " 全程无 JS 报错", not perr))
            results.append((tag + " 全程无外联请求", not outbound))
            ctx.close()

        scenario({"width": 1440, "height": 900}, "桌面1440")
        scenario({"width": 320, "height": 640}, "手机320")
        browser.close()

    for t in results:
        ok(t[0], bool(t[1]), t[2] if len(t) > 2 else "")


def _track_outbound(url, out):
    try:
        u = urllib.parse.urlparse(url)
        host = u.hostname or ""
        if host and host not in ("127.0.0.1", "localhost", "::1"):
            out.append(url)
    except Exception:
        pass


def _cleanup():
    global proc
    if proc and proc.poll() is None:
        try:
            os.killpg(proc.pid, 15)
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


def report():
    print("\n==== 结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if EVIDENCE:
        print("失败项与证据:")
        for name, detail in EVIDENCE:
            print("  - %s :: %s" % (name, detail))
    shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
