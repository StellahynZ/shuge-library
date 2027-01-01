#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v5.8 回归：EPUB 原书 CSS / 语义标签 / 内嵌字体还原（离线、零外联）。

覆盖:
  API: 章节 HTML 保留语义标签/class/style/colspan/start/epub:type；脚本、外链、危险样式被清洗；
       CSS 接口返回正确作用域、@import 本地展开、相对 url() 改写为本地 asset、@font-face/@media 保留、
       外链与 expression()/fixed 被处理；字体 asset 可读取。
  UI : 阅读器注入 #r-epub-css；原书 p.big 字体/字号/缩进/背景、ruby、表格、aside 规则实际生效；
       用户字号设置仍能覆盖容器字号并联动 em 子元素；翻章后样式仍存在；无外联请求、无 JS 报错。
"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)
import shuge_epub_render as ER
PORT = 18859
BASE = "http://127.0.0.1:%d" % PORT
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


def find_chrome():
    cands = [
        os.environ.get("CHROME_PATH", ""),
        shutil.which("chromium") or "",
        "/usr/local/bin/chromium",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for p in cands:
        if p and os.path.exists(p):
            return p
    return ""


def main():
    tmp = tempfile.mkdtemp(prefix="shuge_v58_")
    lib = os.path.join(tmp, "library")
    data = os.path.join(tmp, "data")
    cfg = os.path.join(tmp, "config.json")
    os.makedirs(lib)
    os.makedirs(data)
    # ---- 渲染层纯标准库单测（不依赖服务/浏览器）----
    scoped_chain = ER.scope_epub_css(
        'html body section.x{color:red}html > body > p{margin:0}html body{margin:1px}'
        'html body.dark p{color:#111}html.vrtl body.book{-epub-writing-mode:vertical-rl}'
        '.vt{-epub-text-emphasis:dot;-epub-text-combine:horizontal}', '#r-content')
    ok("CSS html/body 根链折叠到包装容器并映射 -epub-*",
       '#r-content .shuge-epub-body section.x' in scoped_chain
       and '#r-content .shuge-epub-body > p' in scoped_chain
       and '#r-content .shuge-epub-body{margin:1px' in scoped_chain
       and '#r-content .shuge-epub-body.dark p' in scoped_chain
       and '#r-content .shuge-epub-body.vrtl.book{writing-mode:vertical-rl' in scoped_chain
       and '#r-content .vt{text-emphasis:dot;text-combine-upright:all' in scoped_chain,
       scoped_chain)
    body_open = ER.build_epub_body_open(
        '<html class="vrtl" lang="ja" dir="rtl">',
        '<body class="calibre" id="bd" style="--body-style-hit:1">',
        lambda u: "/local")
    ok("包装容器保留 html/body 根属性",
       'class="shuge-epub-body vrtl calibre"' in body_open and 'id="bd"' in body_open
       and 'lang="ja"' in body_open and 'dir="rtl"' in body_open
       and '--body-style-hit:1' in body_open, body_open)
    lru = ER.TextLRU(max_entries=2, max_chars=100, max_entry_chars=60)
    lru.put("a", "x" * 40); lru.put("b", "y" * 40); lru.put("c", "z" * 40)
    ok("TextLRU 字符预算淘汰", lru.get("a") is None and lru.get("b") == "y" * 40
       and lru.get("c") == "z" * 40, len(lru))

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMB/6X8ZQAAAABJRU5ErkJggg==")
    css_main = (
        '@import url("extra.css");'
        'body{background:url("https://evil.example/x.png");color:#222;margin:0;padding:0}'
        'p{text-indent:2em;margin:0.2em 0}'
        'p.big{font-size:1.1em;font-family:"Book Serif",serif;color:#333}'
        'section.chapter h1{letter-spacing:0.1em}'
        'section.chapter > h1:first-child{color:rgb(12, 34, 56)}'
        'ruby rt{font-size:0.6em}'
        'table td{border:1px solid #999;padding:4px}'
        '.hero{background:url("../images/pic.png") no-repeat}'
        '.danger{background:url(https://evil.example/x.png);width:expression(alert(1));position:fixed}'
        '@font-face{font-family:"Book Serif";src:url("../fonts/book.woff2") format("woff2")}'
        '@media (max-width: 600px){p.big{font-size:1.0em}}'
        '.dropcap-path{stroke:rgb(10, 20, 30)}'
        'html body .chain-a{color:rgb(1, 2, 3)}'
        'html > body > section.chapter .chain-b{color:rgb(4, 5, 6)}'
        '.book-body{--body-class-hit:1}'
        'html.vrtl body.book-body{--root-chain-hit:1}'
        '.vt{-epub-writing-mode:vertical-rl}'
    )
    css_extra = (
        'aside.epub-note{border-left:3px solid #999;padding-left:0.6em}'
        '@keyframes fade{from{opacity:0}to{opacity:1}}'
    )
    ch_html = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" class="vrtl" lang="zh-CN">'
        '<head><title>第一章</title>'
        '<link rel="stylesheet" type="text/css" href="../styles/main.css"/>'
        '<style>.inline-class{color:red}</style></head>'
        '<body class="book-body" style="--body-style-hit:1"><section class="chapter">'
        '<h1 id="top">第一章</h1>'
        '<p class="big" style="background-color:#f5f5dc">正文段落 '
        '<ruby>汉字<rt>hàn zì</rt></ruby> <a class="footnote" href="#note1">[1]</a></p>'
        '<div class="vt" id="vt-probe">竖排</div>'
        '<ol start="3" type="a"><li value="5">第三项</li></ol>'
        '<table border="1"><tr><th scope="col">头</th><td colspan="2">表格</td></tr></table>'
        '<p><span class="chain-a">链式A</span><span class="chain-b">链式B</span>'
        '<kbd>Ctrl</kbd><samp>out</samp><var>x</var><dfn>dfn</dfn><address>addr</address></p>'
        '<aside class="epub-note" id="note1" epub:type="footnote">注释</aside>'
        '<img src="../images/pic.png" alt="图" style="width:60%">'
        '<img src="https://evil.example/a.png" alt="bad">'
        '<svg xmlns="http://www.w3.org/2000/svg" class="front-svg" viewBox="0 0 120 40">'
        '<defs><linearGradient id="g" x1="0" y1="0" x2="120" y2="0">'
        '<stop offset="0" stop-color="#111"/><stop offset="1" stop-color="#eee"/>'
        '</linearGradient></defs>'
        '<path class="dropcap-path" d="M2 2H40V38H2Z" fill="url(#g)" stroke="rgb(10, 20, 30)"/>'
        '<image xlink:href="../images/pic.png" x="80" y="5" width="30" height="30"/>'
        '<text x="8" y="24" font-size="12">SVG</text></svg>'
        '<math><mrow><mi>x</mi><mo>=</mo><mfrac><mn>1</mn><mn>2</mn></mfrac></mrow></math>'
        '<svg><script>window.__svxxss=1</script><foreignObject><div>bad</div></foreignObject>'
        '<a xlink:href="javascript:alert(1)"><text>badlink</text></a>'
        '<image href="https://evil.example/x.png"/><use href="https://evil.example/s.svg#x"/>'
        '<animate attributeName="href" to="javascript:alert(1)"/></svg>'
        '<a class="outside" href="https://evil.example/link">外链</a>'
        '<p><a href="ch2.xhtml#anchor">第二章</a></p>'
        '<script>window.__xss=1</script></section></body></html>'
    )
    ch2_html = ch_html.replace("第一章", "第二章")

    epub = os.path.join(lib, "排版测试.epub")
    with zipfile.ZipFile(epub, "w") as z:
        zi = zipfile.ZipInfo("mimetype")
        zi.compress_type = zipfile.ZIP_STORED
        z.writestr(zi, "application/epub+zip")
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0" encoding="UTF-8"?>'
                   '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bid">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<dc:identifier id="bid">urn:uuid:22222222-2222-5222-8222-222222222222</dc:identifier>'
                   '<dc:title>排版测试</dc:title><dc:creator>回归测试</dc:creator>'
                   '<dc:language>zh-CN</dc:language>'
                   '<meta property="dcterms:modified">2027-01-01T00:00:00Z</meta></metadata>'
                   '<manifest>'
                   '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
                   '<item id="ch1" href="text/ch1.xhtml" media-type="application/xhtml+xml"/>'
                   '<item id="ch2" href="text/ch2.xhtml" media-type="application/xhtml+xml"/>'
                   '<item id="css1" href="styles/main.css" media-type="text/css"/>'
                   '</manifest><spine><itemref idref="ch1"/><itemref idref="ch2"/></spine></package>')
        z.writestr("OEBPS/nav.xhtml",
                   '<?xml version="1.0" encoding="UTF-8"?>'
                   '<html xmlns="http://www.w3.org/1999/xhtml" '
                   'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>目录</title></head>'
                   '<body><nav epub:type="toc"><ol>'
                   '<li><a href="text/ch1.xhtml">第一章</a></li>'
                   '<li><a href="text/ch2.xhtml">第二章</a></li>'
                   '</ol></nav></body></html>')
        z.writestr("OEBPS/styles/main.css", css_main)
        z.writestr("OEBPS/styles/extra.css", css_extra)
        z.writestr("OEBPS/text/ch1.xhtml", ch_html)
        z.writestr("OEBPS/text/ch2.xhtml", ch2_html)
        z.writestr("OEBPS/images/pic.png", png)
        font_orig = b"wOF2" + bytes(range(20))
        _fk = hashlib.sha1(b"urn:uuid:22222222-2222-5222-8222-222222222222").digest()
        _fb = bytearray(font_orig)
        for _i in range(len(_fb)):
            _fb[_i] ^= _fk[_i % len(_fk)]
        z.writestr("META-INF/encryption.xml",
                   '<?xml version="1.0"?><encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
                   'xmlns:enc="http://www.w3.org/2001/04/xmlenc#"><enc:EncryptedData>'
                   '<enc:EncryptionMethod Algorithm="http://www.idpf.org/2008/embedding"/>'
                   '<enc:CipherData><enc:CipherReference URI="OEBPS/fonts/book.woff2"/></enc:CipherData>'
                   '</enc:EncryptedData></encryption>')
        z.writestr("OEBPS/fonts/book.woff2", bytes(_fb))
    with open(os.path.join(lib, "切换测试.txt"), "w", encoding="utf-8") as f:
        f.write("第一章 切换\n这是用于确认 EPUB 样式在切换 TXT 后已移除的正文段落。\n")

    proc = subprocess.Popen(
        [sys.executable, "server.py", "--port", str(PORT), "--library", lib,
         "--data-dir", data, "--config", cfg, "--host", "127.0.0.1", "--no-browser"],
        cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        boot = None
        for _ in range(80):
            try:
                boot = json.load(urllib.request.urlopen(BASE + "/api/bootstrap", timeout=2))
                break
            except Exception:
                time.sleep(0.25)
        ok("临时实例启动", bool(boot))
        if not boot:
            return
        csrf = (boot.get("auth") or {}).get("csrf", "")

        def req(path):
            r = urllib.request.Request(BASE + path, headers={"Accept": "*/*"})
            try:
                resp = urllib.request.urlopen(r, timeout=15)
                return resp.status, resp.read()
            except Exception as e:
                return -1, str(e).encode()

        bid = None
        txt_id = None
        for _ in range(80):
            st, body = req("/api/books?limit=100")
            try:
                items = json.loads(body.decode()).get("items", [])
            except Exception:
                items = []
            for it in items:
                if it.get("ext") == "epub" and not it.get("broken") and not bid:
                    bid = it["id"]
                if it.get("ext") == "txt" and not it.get("broken") and not txt_id:
                    txt_id = it["id"]
            if bid and txt_id:
                break
            time.sleep(0.25)
        ok("EPUB/TXT 入库", bool(bid) and bool(txt_id), (bid, txt_id))
        if not bid:
            return

        st, body = req("/api/book/%s/content/0" % bid)
        d = json.loads(body.decode())
        html = d.get("html", "")
        css = d.get("css", "")
        ok("content 接口返回 css 字段", st == 200 and isinstance(css, str) and bool(css))
        ok("HTML 保留 section/class/id", '<section class="chapter">' in html and 'id="top"' in html, html[:200])
        ok("HTML 包装容器保留 html/body 类名、语言与内联样式",
           'class="shuge-epub-body vrtl book-body"' in html
           and 'lang="zh-CN"' in html and '--body-style-hit:1' in html, html[:300])
        ok("HTML 保留内联 style", 'background-color:#f5f5dc' in html, html[:400])
        ok("HTML 保留 ruby/rt 与 colspan/start",
           '<ruby>' in html and '<rt>' in html and 'colspan="2"' in html
           and 'start="3"' in html and 'type="a"' in html and 'value="5"' in html, html[:500])
        ok("HTML 保留语义标签与表格语义属性",
           all(t in html for t in ('<kbd>', '<samp>', '<var>', '<dfn>', '<address>'))
           and 'scope="col"' in html, html[:500])
        ok("HTML 保留 epub:type→data-epub-type", 'data-epub-type="footnote"' in html, html[:500])
        ok("HTML 保留内部链接 data-epub-href", 'data-epub-href="ch2.xhtml#anchor"' in html, html[:700])
        ok("HTML 无 script / 外链 / xss", '<script' not in html and 'evil.example' not in html
           and 'window.__xss' not in html and 'window.__svxxss' not in html
           and 'javascript:' not in html, html[:500])
        ok("HTML 保留安全内联 SVG 与本地图片",
           '<svg' in html and 'viewBox="0 0 120 40"' in html
           and '<linearGradient' in html and 'fill="url(#g)"' in html
           and ('<image href="/api/book/%s/asset?p=OEBPS/images/pic.png"' % bid) in html, html[:900])
        ok("HTML 清除 SVG 危险元素/外链",
           'foreignobject' not in html.lower() and '<animate' not in html.lower()
           and '<use' not in html.lower() and 'badlink' in html, html[:900])
        ok("HTML 保留 MathML 结构",
           '<math>' in html and '<mfrac>' in html and '<mi>x</mi>' in html, html[:900])
        ok("CSS 选择器作用域化",
           '#r-content section.chapter h1' in css and '#r-content p.big' in css
           and '#r-content .shuge-epub-body .chain-a' in css
           and '#r-content .shuge-epub-body > section.chapter .chain-b' in css, css[:400])
        st2, body2 = req("/api/book/%s/content/0" % bid)
        d2 = json.loads(body2.decode())
        ok("重复章节请求命中缓存且结果一致",
           st2 == 200 and d2.get("html") == html and d2.get("css") == css, (st2, len(body2)))
        ok("CSS @import 本地展开", '#r-content aside.epub-note' in css and '@import' not in css, css[:400])
        ok("CSS 字体/背景 url 改写为本地 asset",
           '/api/book/%s/asset?p=OEBPS/fonts/book.woff2' % bid in css
           and '/api/book/%s/asset?p=OEBPS/images/pic.png' % bid in css, css[:600])
        ok("CSS 保留 @font-face/@media/@keyframes",
           '@font-face' in css and '@media (max-width: 600px)' in css and '@keyframes fade' in css, css[:600])
        ok("CSS 拦截外链/expression/fixed",
           'evil.example' not in css and 'expression' not in css and 'position:fixed' not in css, css[:800])
        ok("CSS 保持 link 在 style 之前的层叠顺序",
           css.find('#r-content aside.epub-note') < css.find('#r-content .inline-class'), css[:600])
        st, raw = req("/api/book/%s/asset?p=OEBPS/fonts/book.woff2" % bid)
        ok("字体混淆 EPUB 不被误判且本地字体 asset 已还原", st == 200 and raw == font_orig, (st, raw[:8]))

        # ---- 浏览器渲染 ----
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            ok("Playwright 可用", False, repr(e))
            return
        chrome = find_chrome()
        ok("Chromium/Edge 可定位", bool(chrome), chrome)
        if not chrome:
            return
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chrome, headless=True,
                                         args=["--no-sandbox", "--disable-extensions", "--no-proxy-server"])
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, service_workers="block")
            pg = ctx.new_page()
            perr, outbound = [], []

            def _track(url):
                # 本机杀毒软件（如 Kaspersky）可能向浏览器注入自身脚本；不属于应用外联
                host = (urllib.parse.urlparse(url).hostname or "").lower()
                if url.startswith(BASE) or host.endswith("kaspersky-labs.com"):
                    return
                outbound.append(url)

            pg.on("pageerror", lambda e: perr.append(str(e)))
            pg.on("request", lambda r: _track(r.url))
            pg.goto(BASE + "/", wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books)", timeout=20000)
            pg.evaluate("(id) => openReader(id)", bid)
            pg.wait_for_function("() => R.open && document.querySelector('#r-epub-css')", timeout=30000)
            pg.wait_for_timeout(300)
            try:
                pg.wait_for_function(
                    "() => { const im = document.querySelector('#r-content img[alt=\"图\"]'); return im && im.complete; }",
                    timeout=5000)
            except Exception:
                pass
            vals = pg.evaluate("""() => {
              const rc = document.getElementById('r-content');
              const wrap = rc.querySelector(':scope > .shuge-epub-body');
              const p = rc.querySelector('p.big'); const h1 = rc.querySelector('h1');
              const vt = document.getElementById('vt-probe');
              const rt = rc.querySelector('rt'); const td = rc.querySelector('td');
              const note = rc.querySelector('aside.epub-note');
              const img = rc.querySelector('img[alt="图"]');
              return {
                hasStyle: !!document.getElementById('r-epub-css'),
                wrapOk: !!wrap,
                wrapClasses: wrap ? wrap.className : '',
                wrapLang: wrap ? wrap.getAttribute('lang') : '',
                bodyClassHit: wrap ? getComputedStyle(wrap).getPropertyValue('--body-class-hit').trim() : '',
                rootChainHit: wrap ? getComputedStyle(wrap).getPropertyValue('--root-chain-hit').trim() : '',
                bodyStyleHit: wrap ? getComputedStyle(wrap).getPropertyValue('--body-style-hit').trim() : '',
                vtMode: vt ? getComputedStyle(vt).writingMode : '',
                fs: getComputedStyle(rc).fontSize,
                pfs: getComputedStyle(p).fontSize,
                pff: getComputedStyle(p).fontFamily,
                pti: getComputedStyle(p).textIndent,
                pbg: getComputedStyle(p).backgroundColor,
                hls: getComputedStyle(h1).letterSpacing,
                h1c: getComputedStyle(h1).color,
                rtfs: getComputedStyle(rt).fontSize,
                tdb: getComputedStyle(td).borderTopWidth,
                nbl: getComputedStyle(note).borderLeftWidth,
                chainA: getComputedStyle(rc.querySelector('.chain-a')).color,
                chainB: getComputedStyle(rc.querySelector('.chain-b')).color,
                dtp: note.getAttribute('data-epub-type'),
                imgOk: img ? img.complete && img.naturalWidth > 0 : false,
                extImgs: rc.querySelectorAll('img[src*="evil"], a[href^="http"], svg image[href*="evil"]').length,
                svgOk: !!rc.querySelector('svg.front-svg path.dropcap-path'),
                svgVb: (rc.querySelector('svg.front-svg') || {}).getAttribute
                  ? rc.querySelector('svg.front-svg').getAttribute('viewBox') : '',
                svgStroke: rc.querySelector('svg.front-svg path')
                  ? getComputedStyle(rc.querySelector('svg.front-svg path')).stroke : '',
                svgImg: (rc.querySelector('svg.front-svg image') || {}).getAttribute
                  ? rc.querySelector('svg.front-svg image').getAttribute('href') : '',
                mathOk: !!rc.querySelector('math mfrac') && !!rc.querySelector('math mi'),
                mathTxt: rc.querySelector('math mi') ? rc.querySelector('math mi').textContent : '',
                badVectors: rc.querySelectorAll('script, foreignObject, animate, svg use').length
              };
            }""")
            ok("阅读器注入 #r-epub-css", vals["hasStyle"], vals)
            ok("原书 html/body 根属性与 -epub-writing-mode 实际生效",
               vals["wrapOk"] and "vrtl" in vals["wrapClasses"] and "book-body" in vals["wrapClasses"]
               and vals["wrapLang"] == "zh-CN"
               and vals["bodyClassHit"] == "1" and vals["rootChainHit"] == "1"
               and vals["bodyStyleHit"] == "1" and vals["vtMode"] == "vertical-rl", vals)
            ok("原书正文规则生效（字号/字体/缩进/背景）",
               vals["pfs"] == "22px" and "Book Serif" in vals["pff"]
               and vals["pti"] == "44px" and vals["pbg"] == "rgb(245, 245, 220)", vals)
            ok("原书标题/注音/表格/旁注规则生效",
               vals["hls"] == "2.2px" and vals["h1c"] == "rgb(12, 34, 56)"
               and vals["rtfs"] == "13.2px" and vals["tdb"] == "1px" and vals["nbl"] == "3px", vals)
            ok("原书 html/body 链式选择器实际生效",
               vals["chainA"] == "rgb(1, 2, 3)" and vals["chainB"] == "rgb(4, 5, 6)", vals)
            ok("脚注属性与本地图片正常", vals["dtp"] == "footnote" and vals["imgOk"] and vals["extImgs"] == 0, vals)
            ok("内联 SVG 渲染且原书 CSS 可命中",
               vals["svgOk"] and vals["svgVb"] == "0 0 120 40"
               and vals["svgStroke"] == "rgb(10, 20, 30)"
               and ("/api/book/%s/asset?p=OEBPS/images/pic.png" % bid) == vals["svgImg"], vals)
            ok("MathML 章节结构保留并渲染", vals["mathOk"] and vals["mathTxt"] == "x"
               and vals["badVectors"] == 0, vals)
            ok("未产生外联请求", not outbound, outbound[:5])
            ok("无 JS 报错", not perr, perr[:3])

            # 用户字号设置仍应覆盖阅读容器，并联动 em 子元素
            pg.evaluate("() => { R.settings.fs = 28; applyReaderSettings(); }")
            pg.wait_for_timeout(120)
            fs2, pfs2 = pg.evaluate(
                "() => [getComputedStyle(document.getElementById('r-content')).fontSize,"
                "getComputedStyle(document.querySelector('#r-content p.big')).fontSize]")
            ok("用户字号设置仍生效并联动子元素", fs2 == "28px" and pfs2 == "30.8px", (fs2, pfs2))
            # 翻章后样式仍在
            pg.evaluate("() => loadChapter(1)")
            pg.wait_for_timeout(400)
            chk = pg.evaluate("""() => ({
              has: !!document.getElementById('r-epub-css'),
              txt: document.getElementById('r-content').innerText,
              pfs: getComputedStyle(document.querySelector('#r-content p.big')).fontSize
            })""")
            ok("翻章后注入样式仍存在且生效", chk["has"] and "第二章" in chk["txt"]
               and chk["pfs"] == "30.8px", chk)
            # 切到 TXT 书后应移除 EPUB 注入样式，避免污染其它格式
            pg.evaluate("(id) => openReader(id)", txt_id)
            pg.wait_for_function("() => R.open && R.kind === 'txt' && document.querySelector('#r-content').innerText.trim().length > 5", timeout=15000)
            pg.wait_for_timeout(250)
            ok("切换 TXT 后移除 EPUB 样式", pg.evaluate("() => !document.getElementById('r-epub-css')"))
            browser.close()
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        shutil.rmtree(tmp, ignore_errors=True)


main()
print("\n==== v58 EPUB CSS: PASS=%d FAIL=%d ====" % (PASS, len(FAIL)))
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
