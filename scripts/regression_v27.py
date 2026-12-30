#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v2.7 第二轮回归：阅读手感 / 误触防护 / 进度不丢 / 原版 EPUB / 壁纸 / 错误目录
用法: python3 scripts/regression_v27.py http://127.0.0.1:18801 [library_dir]
需要: playwright + chromium（/usr/local/bin/chromium）
"""
import sys, os, re, json, time, hashlib, base64, tempfile, urllib.request, urllib.parse, urllib.error, http.cookiejar, zipfile, io

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:18801").rstrip("/")
LIB = sys.argv[2] if len(sys.argv) > 2 else "/home/user/Doubao/chats/38462792077904898/audit/library"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FAIL = []
def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (" :: " + str(detail) if detail else ""))
    if not cond: FAIL.append(name)

cj = http.cookiejar.CookieJar(); OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
def get(path):
    r = OP.open(BASE + path, timeout=60); return r.status, r.read(), r.headers
def post(path, obj=None, raw=None):
    data = raw if raw is not None else json.dumps(obj or {}).encode()
    st = json.loads(OP.open(BASE + "/api/auth/state").read())["auth"]
    h = {"Content-Type": "application/json", "X-CSRF-Token": st["csrf"], "Origin": BASE, "Sec-Fetch-Site": "same-origin"}
    req = urllib.request.Request(BASE + path, data=data, method="POST", headers=h)
    try:
        r = OP.open(req, timeout=60); return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

# ---------- 1. 错误目录 ----------
import shuge_errors as E
codes = set(E.all_codes())
need = {"SH-WALL-001", "SH-WALL-002", "SH-WALL-003", "SH-PROG-001", "SH-PROG-002", "SH-OFFLINE-014", "SH-OFFLINE-015", "SH-PORT-001"}
ok("新增错误码全部登记", need <= codes, sorted(need - codes))
ref = set()
for f in ("server.py", "shuge_fts.py", "shuge_offline.py", "web/app.js", "web/index.html"):
    ref |= set(re.findall(r"SH-[A-Z]+-\d{3}", open(os.path.join(ROOT, f), encoding="utf-8", errors="ignore").read()))
ok("代码引用错误码全部在目录", ref <= codes, sorted(ref - codes))
import shuge_errors as EE
bad = [c for c in codes if not (EE.lookup(c) and EE.lookup(c).get("message") and EE.lookup(c).get("dev") and EE.lookup(c).get("action"))]
ok("目录条目字段完整", not bad, bad[:5])

# ---------- 2. 原版 EPUB 字节一致 ----------
books = json.loads(get("/api/books?limit=500&slim=0")[1])["items"]
ep = next((b for b in books if b.get("ext") == "epub" and not b.get("broken")), None)
tx = next((b for b in books if b.get("ext") == "txt" and not b.get("broken")), None)
ok("书库有 EPUB/TXT 样本", bool(ep and tx))
if ep:
    s, data, h = get("/api/book/%s/offline/epub" % ep["id"])
    src = os.path.join(LIB, ep.get("relpath") or "")
    orig = open(src, "rb").read() if os.path.isfile(src) else b""
    ok("EPUB 导出=原文件字节一致", s == 200 and data == orig and len(orig) > 0, "%d vs %d" % (len(data), len(orig)))
    ok("EPUB 原版响应头标记 original+哈希", h.get("X-Shuge-EPUB-Source") == "original" and h.get("X-Shuge-EPUB-SHA256") == hashlib.sha256(data).hexdigest())
    # 原版 EPUB 不含任何令牌/进度注入（字节一致已保证，再查响应头不带 token/csrf）
    hdrs = " ".join("%s:%s" % (k, v) for k, v in h.items()).lower()
    ok("EPUB 响应不泄露令牌", "csrf" not in hdrs and "token" not in hdrs and "password" not in hdrs)
    s2, info, _ = get("/api/book/%s/offline/info" % ep["id"])
    ij = json.loads(info)
    ok("原版 EPUB 体积预估=原文件大小", ij.get("epub_original") is True and ij.get("epub_bytes") == len(orig), ij)
if tx:
    s, data, h = get("/api/book/%s/offline/epub" % tx["id"])
    ok("非 EPUB 来源生成新 EPUB", s == 200 and data[:2] == b"PK")
    zt = data.decode("latin-1", "ignore")
    ok("生成 EPUB 不写 token/csrf", "csrf" not in zt.lower() and (json.loads(get("/api/auth/state")[1])["auth"]["csrf"] not in zt))
    s, html, h = get("/api/book/%s/offline/html" % tx["id"])
    csp = h.get("Content-Security-Policy", "")
    ht = html.decode("utf-8", "ignore")
    ok("离线 HTML CSP 禁网 & 无敏感信息", "default-src 'none'" in csp and "connect-src 'none'" in csp and not re.search(r"https?://|fetch\s*\(|XMLHttpRequest|csrf|token", ht, re.I))
    ok("离线 HTML 无内网 IP", not re.search(r"\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+\b", ht))

# ---------- 3. 浏览器实测 ----------
import asyncio
from playwright.async_api import async_playwright
CHROME = "/usr/local/bin/chromium"

async def browser_checks():
    async with async_playwright() as pw:
        args = ["--no-sandbox"]
        b = await pw.chromium.launch(executable_path=CHROME, headless=True, args=args)
        # ---- 手机 ----
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
        page = await ctx.new_page()
        perr = []
        page.on("pageerror", lambda e: perr.append(str(e)))
        await page.goto(BASE + "/", wait_until="domcontentloaded")
        await page.wait_for_function("() => typeof S !== 'undefined' && S.books && S.books.length > 0", timeout=20000)
        bid = tx["id"]
        await page.evaluate("(id) => openReader(id)", bid)
        await page.wait_for_function("() => R.open && document.querySelector('#r-content').innerText.trim().length > 20", timeout=15000)
        await page.wait_for_timeout(400)
        ok("手机底部工具栏可见", await page.evaluate("() => getComputedStyle(document.querySelector('#r-btm')).display !== 'none'"))
        ok("底部工具栏含 目录/搜索/书签/批注/排版+进度条", await page.evaluate("() => ['toc','search','bm','ann','set'].every(k => document.querySelector('#r-btm [data-rb=\"'+k+'\"]')) && !!document.querySelector('#r-prog')"))
        # 轻触正文显隐工具条（不翻章）
        idx0 = await page.evaluate("() => R.idx")
        await page.touchscreen.tap(195, 420)
        await page.wait_for_timeout(150)
        off1 = await page.evaluate("() => document.querySelector('#reader').classList.contains('chrome-off')")
        idx1 = await page.evaluate("() => R.idx")
        ok("轻触正文只显隐工具条，不翻章", off1 and idx1 == idx0, "off=%s idx=%s" % (off1, idx1))
        await page.touchscreen.tap(195, 420); await page.wait_for_timeout(120)
        ok("再轻触恢复工具条", not await page.evaluate("() => document.querySelector('#reader').classList.contains('chrome-off')"))
        # 触控目标尺寸
        sizes = await page.evaluate("() => Array.from(document.querySelectorAll('#r-btm [data-rb]')).map(x => { const r = x.getBoundingClientRect(); return [r.width, r.height]; })")
        ok("底部按钮触控目标 ≥44px", all(w >= 44 and h_ >= 44 for w, h_ in sizes), sizes)
        # 触摸事件派发：模拟边缘滑动与中央滑动、轻滑
        await page.evaluate("""() => {
          window.__touch = (type, x, y, id=1) => {
            const el = document.querySelector('#r-scroll');
            const t = new Touch({identifier: id, target: el, clientX: x, clientY: y});
            const ev = new TouchEvent(type, {bubbles: true, cancelable: true, touches: type==='touchend'?[]:[t], targetTouches: type==='touchend'?[]:[t], changedTouches: [t]});
            el.dispatchEvent(ev);
          };
          window.__swipe = async (x0, y0, x1, y1, ms) => {
            window.__touch('touchstart', x0, y0); await new Promise(r => setTimeout(r, ms || 80));
            window.__touch('touchmove', (x0+x1)/2, (y0+y1)/2); await new Promise(r => setTimeout(r, 30));
            window.__touch('touchend', x1, y1);
          };
        }""")
        await page.evaluate("() => gotoChapter(1, 0)"); await page.wait_for_timeout(500)
        cur = await page.evaluate("() => R.idx")
        await page.evaluate("() => __swipe(195, 400, 90, 405, 80)")  # 屏幕中间横滑：不应翻章
        await page.wait_for_timeout(250)
        ok("屏幕中间横滑不翻章（防误触）", await page.evaluate("() => R.idx") == cur)
        await page.evaluate("() => __swipe(380, 400, 380 - 40, 400, 60)")  # 边缘位移不足 90：不翻章
        await page.wait_for_timeout(250)
        ok("边缘滑动位移不足不翻章", await page.evaluate("() => R.idx") == cur)
        await page.evaluate("() => __swipe(380, 400, 240, 404, 90)")  # 右边缘向左 140px：下一章
        await page.wait_for_timeout(350)
        after = await page.evaluate("() => R.idx")
        ok("右边缘大位移滑动翻到下一章", after == cur + 1, "%s→%s" % (cur, after))
        # 去抖：立即再次滑动同一方向不连续翻两章
        await page.evaluate("() => __swipe(380, 400, 240, 404, 60)")
        await page.wait_for_timeout(200)
        ok("翻章去抖（900ms 内不连翻）", await page.evaluate("() => R.idx") == after)
        # 桌面快捷键 / 目录 / 搜索
        await page.evaluate("() => { closeReader(); }")
        # ---- 桌面 ----
        ctx2 = await b.new_context(viewport={"width": 1440, "height": 900})
        p2 = await ctx2.new_page(); perr2 = []
        p2.on("pageerror", lambda e: perr2.append(str(e)))
        await p2.goto(BASE + "/", wait_until="domcontentloaded")
        await p2.wait_for_function("() => typeof S !== 'undefined' && S.books && S.books.length > 0", timeout=20000)
        await p2.evaluate("(id) => openReader(id)", bid)
        await p2.wait_for_function("() => R.open && document.querySelector('#r-content').innerText.trim().length > 20", timeout=15000)
        await p2.wait_for_timeout(400)
        await p2.evaluate("() => document.dispatchEvent(new KeyboardEvent('keydown', {key: 'f', ctrlKey: true, bubbles: true, cancelable: true}))"); await p2.wait_for_timeout(300)
        ok("Ctrl+F 打开书内搜索（不再报未定义）", await p2.evaluate("() => document.querySelector('#r-panel').classList.contains('open') && R.panelTab === 'search'") and not perr2, perr2[:2])
        await p2.keyboard.press("Escape"); await p2.wait_for_timeout(100)
        await p2.evaluate("() => document.dispatchEvent(new KeyboardEvent('keydown', {key: 't', ctrlKey: true, bubbles: true, cancelable: true}))"); await p2.wait_for_timeout(350)
        toc_ok = await p2.evaluate("() => document.querySelector('#r-panel').classList.contains('open') && R.panelTab === 'toc' && !!document.querySelector('#p-list .toc-i.on')")
        centered = await p2.evaluate("() => { const a = document.querySelector('#p-list .toc-i.on'); if (!a) return false; const l = document.querySelector('#p-list'); const ar = a.getBoundingClientRect(), lr = l.getBoundingClientRect(); return ar.top >= lr.top - 4 && ar.bottom <= lr.bottom + 40; }")
        ok("Ctrl+T 打开目录并自动定位/高亮当前章", toc_ok and centered, "toc=%s centered=%s" % (toc_ok, centered))
        await p2.keyboard.press("Escape")
        # 搜索上一条/下一条/回到原位
        await p2.evaluate("() => { gotoChapter(0, 0); }"); await p2.wait_for_timeout(600)
        await p2.evaluate("() => { R.searchReturn = null; }")
        origin_idx = await p2.evaluate("() => R.idx")
        await p2.evaluate("() => openSearchPanel()"); await p2.wait_for_timeout(200)
        q = await p2.evaluate("() => document.querySelector('#r-content').innerText.trim().slice(0, 2) || '的'")
        await p2.fill("#r-search-input", q if len(q.strip()) >= 1 else "的")
        await p2.keyboard.press("Enter"); await p2.wait_for_timeout(900)
        hits = await p2.evaluate("() => (R.searchHits||[]).length")
        if hits:
            await p2.click('.hit-item[data-rhit="0"]'); await p2.wait_for_timeout(900)
            nav_ok = await p2.evaluate("() => !!document.querySelector('[data-shit=\"next\"]') && !!document.querySelector('[data-shit=\"back\"]')")
            await p2.click('[data-shit="next"]') if await p2.evaluate("() => R.searchHits.length > 1") else None
            await p2.wait_for_timeout(700)
            await p2.click('[data-shit="back"]'); await p2.wait_for_timeout(800)
            back_ok = await p2.evaluate("(o) => R.idx === o && R.searchReturn === null", origin_idx)
            ok("书内搜索：上/下一条 + 回到原位置", nav_ok and back_ok, "hits=%d nav=%s origin=%s back=%s" % (hits, nav_ok, origin_idx, back_ok))
        else:
            print("SKIP 搜索无命中样本")
        # 选字 -> 菜单含复制/批注 -> 内联浮层保存（不走 prompt）
        sel_ok = await p2.evaluate("""async () => {
          const p = document.querySelector('#r-content p') || document.querySelector('#r-content');
          const tn = p.firstChild && p.firstChild.nodeType === 3 ? p.firstChild : null;
          if (!tn || tn.nodeValue.length < 2) return {skip: true};
          const r = document.createRange(); r.setStart(tn, 0); r.setEnd(tn, Math.min(8, tn.nodeValue.length));
          const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
          document.querySelector('#r-content').dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));
          await new Promise(z => setTimeout(z, 200));
          const bar = document.querySelector('#r-selbar');
          const has = !!(bar.querySelector('[data-sact="copy"]') && bar.querySelector('[data-sact="note"]'));
          bar.querySelector('[data-sact="note"]').click();
          await new Promise(z => setTimeout(z, 150));
          const nb = document.querySelector('#r-notebox');
          const open = nb.classList.contains('on');
          document.querySelector('#nb-text').value = '测试批注';
          document.querySelector('#nb-save').click();
          await new Promise(z => setTimeout(z, 900));
          return {has, open, saved: (R.annotations||[]).some(a => a.note === '测试批注')};
        }""")
        ok("选字菜单含复制/批注 + 批注用阅读器内浮层保存", sel_ok.get("skip") or (sel_ok.get("has") and sel_ok.get("open") and sel_ok.get("saved")), sel_ok)
        # 壁纸：SVG 伪造拒绝 / 合法 PNG 接受 / 恢复默认
        wp = await p2.evaluate("""async () => {
          const mk = (bytes, name, type) => new File([new Uint8Array(bytes)], name, {type});
          const svg = '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>';
          await onPickWallpaper(new File([svg], 'x.png', {type: 'image/png'}));
          const t1 = (document.querySelector('#toast')||{}).textContent || '';
          const stored1 = await wpGet();
          let html = '<html><body>x</body></html>';
          await onPickWallpaper(new File([html], 'y.jpg', {type: 'image/jpeg'}));
          const t2 = (document.querySelector('#toast')||{}).textContent || '';
          const stored2 = await wpGet();
          const png = Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='), c => c.charCodeAt(0));
          await onPickWallpaper(mk(png, 'ok.png', 'image/png'));
          await new Promise(r => setTimeout(r, 300));
          const on = R.settings.wpOn && document.querySelector('#reader').classList.contains('has-wp');
          const stored3 = await wpGet();
          await resetWallpaper(); await new Promise(r => setTimeout(r, 200));
          const off = !R.settings.wpOn && !document.querySelector('#reader').classList.contains('has-wp') && !(await wpGet());
          return {t1, t2, s1: !!stored1, s2: !!stored2, on, st3: typeof stored3 === 'string' && stored3.startsWith('data:image/jpeg;'), off};
        }""")
        ok("壁纸拒绝 SVG/HTML 伪装（SH-WALL-001，不落库）", "SH-WALL-001" in wp.get("t1", "") and "SH-WALL-001" in wp.get("t2", "") and not wp.get("s1") and not wp.get("s2"), wp)
        ok("壁纸合法图片压缩后本地应用且可恢复默认", wp.get("on") and wp.get("st3") and wp.get("off"), wp)
        ok("桌面页面无 JS 报错", not perr2, perr2[:3])
        await ctx2.close(); await ctx.close()

        # ---- 进度永不丢：断网 + 关页（模拟强杀）+ 重开恢复 ----
        ctx3 = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        pg = await ctx3.new_page()
        await pg.goto(BASE + "/", wait_until="domcontentloaded")
        await pg.wait_for_function("() => typeof S !== 'undefined' && S.books && S.books.length > 0", timeout=20000)
        await pg.evaluate("(id) => openReader(id)", bid)
        await pg.wait_for_function("() => R.open && document.querySelector('#r-content').innerText.trim().length > 20", timeout=15000)
        await pg.wait_for_timeout(300)
        await pg.evaluate("() => { gotoChapter(1, 0); }"); await pg.wait_for_timeout(900)
        await pg.evaluate("() => { saveProgress(true); }"); await pg.wait_for_timeout(500)
        srv_before = await pg.evaluate("async (id) => { const d = await (await fetch('/api/book/' + id)).json(); return d.book ? d.book.cur : d.cur; }", bid)
        await ctx3.set_offline(True)
        await pg.evaluate("() => { gotoChapter(2, 0.3); }"); await pg.wait_for_timeout(800)
        local_pos = await pg.evaluate("(id) => readLocalPos(id)", bid)
        ok("断网时进度立即写入本地备份", local_pos and local_pos.get("chapter") == 2, local_pos)
        # 关掉页面（模拟强杀），不触发正常关闭流程
        await pg.close()
        await ctx3.set_offline(False)
        pg2 = await ctx3.new_page()
        perr3 = []
        pg2.on("pageerror", lambda e: perr3.append(str(e)))
        await pg2.goto(BASE + "/", wait_until="domcontentloaded")
        await pg2.wait_for_function("() => typeof S !== 'undefined' && S.books && S.books.length > 0", timeout=20000)
        await pg2.evaluate("(id) => openReader(id)", bid)
        await pg2.wait_for_function("() => R.open && document.querySelector('#r-content').innerText.trim().length > 20", timeout=15000)
        await pg2.wait_for_timeout(500)
        idx_after = await pg2.evaluate("() => R.idx")
        pct_after = await pg2.evaluate("() => R.pct")
        ok("断网+强杀后重开：回到本地最新进度（第 3 章），不跳回旧进度/第一章", idx_after == 2 and srv_before != 2, "idx=%s server_before=%s pct=%s" % (idx_after, srv_before, pct_after))
        # 联网后队列自动补传
        await pg2.wait_for_timeout(2600)
        srv_after = await pg2.evaluate("async (id) => { const d = await (await fetch('/api/book/' + id)).json(); return d.book ? d.book.cur : d.cur; }", bid)
        ok("恢复网络后本地进度自动补传到服务器", srv_after == 2, "server_cur=%s" % (srv_after,))
        qleft = await pg2.evaluate("() => Object.keys(progQueueRead()).length")
        ok("补传成功后重试队列清空", qleft == 0, qleft)
        ok("进度场景页面无 JS 报错", not perr3, perr3[:2])
        await ctx3.close(); await b.close()

asyncio.run(browser_checks())
print("\n==== 结果: %d 项失败 ====" % len(FAIL))
for f in FAIL: print(" -", f)
sys.exit(1 if FAIL else 0)
