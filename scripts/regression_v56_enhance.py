#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归 v56：月夜护读增强（.28）—— 护读遮罩 / 自动遮罩 / 老板键状态 / 轮盘 / 沉浸 / 返回栈 / 安全封面 / 无痕 / 离线说明书。

用法：python scripts/regression_v56_enhance.py
依赖：Python 3.12 标准库 + Playwright（浏览器可用 Chromium/Edge/Chrome）。
设计：临时库 + 独立端口（18828），不改动现有书库与数据；全部通过退出码 0，任一失败退出码 1。
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PORT = 18828
BASE = "http://127.0.0.1:%d" % PORT
VERSION = "V2.5.20270101.29"

PASS = 0
FAIL = []
SKIP = []


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        print("FAIL %s :: %s" % (name, detail))


def skip(name, why=""):
    SKIP.append(name)
    print("SKIP %s :: %s" % (name, why))


def http_json(path, method="GET", body=None, csrf=""):
    data = None
    headers = {"Accept": "*/*"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
        if csrf:
            headers["X-CSRF-Token"] = csrf
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read().decode("utf-8", "replace")
            try:
                return r.status, json.loads(raw)
            except Exception:
                return r.status, {"_raw": raw}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"_raw": raw}


def wait_ready(timeout=25.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(BASE + "/api/ping", timeout=3) as r:
                if r.status < 500:
                    return True
        except urllib.error.HTTPError:
            return True
        except Exception:
            time.sleep(0.3)
    return False


def launch_browser(pw):
    cands = [
        os.environ.get("CHROME_PATH", ""),
        "/usr/local/bin/chromium",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    last = None
    for p in cands:
        if p and os.path.exists(p):
            try:
                return pw.chromium.launch(executable_path=p, headless=True,
                                          args=["--no-sandbox", "--disable-dev-shm-usage"])
            except Exception as e:  # try next candidate
                last = e
    try:
        return pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
    except Exception as e:
        raise RuntimeError("no usable browser: %s / %s" % (last, e))


def main():
    tmp = tempfile.mkdtemp(prefix="shuge_v56_")
    lib = os.path.join(tmp, "library")
    data = os.path.join(tmp, "data")
    os.makedirs(lib)
    os.makedirs(data)
    chapters = [
        "第一章 启程",
        "风从北面的旷野吹过来，带着雪后泥土与枯草混合的气味。",
        "他把帆布包往肩上提了提，顺着河沿往下走，脚步比平日慢了许多。",
        "第二章 旧信",
        "桌上摊着一封拆开的旧信，信纸边缘被反复摩挲得起了毛。",
        "字迹已经有些淡了，却一笔一画都写得极认真，像写信的人怕对方读不清楚。",
        "第三章 归程",
        "长途汽车在盘山公路上绕了一圈又一圈，窗外的山脊连绵不绝。",
        "他靠着车窗，想着那些没能说出口的话，心里像被什么轻轻压着。",
    ]
    with open(os.path.join(lib, "护读测试书.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(chapters) + "\n")
    cfg_path = os.path.join(tmp, "config.json")
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump({"library_dir": lib, "port": PORT, "share_mode": False, "fulltext": False,
                   "auto_backup_daily": False}, f, ensure_ascii=False)

    proc = None
    log = open(os.path.join(tmp, "server.log"), "w", encoding="utf-8")
    try:
        proc = subprocess.Popen(
            [sys.executable, "server.py", "--port", str(PORT), "--library", lib,
             "--data-dir", data, "--config", cfg_path, "--host", "127.0.0.1", "--no-browser"],
            cwd=REPO, stdout=log, stderr=subprocess.STDOUT)
        if not wait_ready():
            ok("临时实例启动", False, "超时未就绪")
            return report()

        # ---------- API 契约 ----------
        st, health = http_json("/api/health")
        ok("health 版本为 .28", st == 200 and health.get("version") == VERSION, (st, health))
        ok("health 暴露 boss_hidden=false", health.get("boss_hidden") is False, health.get("boss_hidden"))
        st, r = http_json("/api/client/boss_state", "POST", {"hidden": True})
        ok("boss_state 无 CSRF 被拒（403）", st == 403, (st, r))
        st, boot = http_json("/api/bootstrap")
        csrf = (boot.get("auth") or {}).get("csrf", "")
        ok("bootstrap 取到 CSRF", bool(csrf), csrf[:6])
        st, r = http_json("/api/client/boss_state", "POST", {"hidden": True}, csrf)
        ok("boss_state 设置 hidden=true 成功", st == 200 and r.get("boss_hidden") is True, (st, r))
        st, health = http_json("/api/health")
        ok("health 回传 boss_hidden=true", health.get("boss_hidden") is True, health.get("boss_hidden"))
        st, r = http_json("/api/client/boss_state", "POST", {"hidden": False}, csrf)
        ok("boss_state 恢复 hidden=false", st == 200 and r.get("boss_hidden") is False, (st, r))
        bad_sts = []
        for bad in ({"hidden": "yes"}, {"hidden": 1}, {"hidden": None}, {}, [1, 2]):
            st_b, _ = http_json("/api/client/boss_state", "POST", bad, csrf)
            bad_sts.append(st_b)
        ok("boss_state 拒绝非布尔/畸形负载（400）", all(s == 400 for s in bad_sts), bad_sts)
        st, health = http_json("/api/health")
        ok("畸形负载未污染 boss_hidden", health.get("boss_hidden") is False, health.get("boss_hidden"))

        st, txt = http_json("/help-data.js")
        raw_help = txt.get("_raw", "")
        ok("help-data.js 可访问且为离线说明书", st == 200 and "window.SHUGE_HELP" in raw_help and "护读增强" in raw_help,
           (st, len(raw_help)))
        st, txt = http_json("/")
        ok("首页脚本版本统一为 .29", st == 200 and "?v=2.5.20270101.29" in txt.get("_raw", "")
           and "?v=2.5.20270101.27" not in txt.get("_raw", ""), st)

        # ---------- 浏览器 ----------
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            skip("Playwright 浏览器用例", "playwright 不可用: %r" % (e,))
            return report()

        with sync_playwright() as pw:
            try:
                br = launch_browser(pw)
            except Exception as e:
                skip("Playwright 浏览器用例", str(e)[:200])
                return report()

            ctx = br.new_context(viewport={"width": 1440, "height": 900}, service_workers="block")
            pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(BASE + "/", wait_until="domcontentloaded", timeout=25000)
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && S.books.length > 0", timeout=25000)
            pg.wait_for_timeout(300)
            ok("页面加载后 XL 就绪且版本一致",
               pg.evaluate("() => !!(window.XL && window.XL.version === '2.5.20270101.29')"))
            ok("离线说明书 SHUGE_HELP 已加载（≥30 节）",
               pg.evaluate("() => !!(window.SHUGE_HELP && SHUGE_HELP.sections && SHUGE_HELP.sections.length >= 30)"))

            # 0) 新手教程（可选）：默认不自动弹出；可手动打开、分步、键盘翻页、跳过
            ok("新手教程默认不自动弹出", pg.evaluate("() => !document.querySelector('#xl-tutorial.on') && XL.state().prefs.tutorialOnStart === false"))
            pg.evaluate("() => XL.openTutorial()")
            pg.wait_for_timeout(200)
            tut0 = pg.evaluate("() => ({open: XL.state().tutorialOpen, step: XL.state().tutorialStep, title: (document.querySelector('#xl-tut-body .xl-tut-title') || {}).textContent || '', count: (document.getElementById('xl-tut-count') || {}).textContent || '', prevDisabled: !!(document.querySelector('#xl-tutorial [data-xl-tut=prev]') || {}).disabled})")
            ok("打开新手教程显示第 1/5 步", tut0["open"] and tut0["step"] == 0 and "欢迎使用星流书阁" in tut0["title"] and "1 / 5" in tut0["count"] and tut0["prevDisabled"], tut0)
            pg.evaluate("() => document.querySelector('#xl-tutorial [data-xl-tut=next]').click()")
            pg.wait_for_timeout(120)
            ok("下一步进入第 2 步", pg.evaluate("() => XL.state().tutorialStep === 1 && document.querySelector('#xl-tut-body .xl-tut-title').textContent.indexOf('把书放进书阁') >= 0"))
            pg.keyboard.press("ArrowRight")
            pg.wait_for_timeout(120)
            ok("教程内方向键可翻页", pg.evaluate("() => XL.state().tutorialStep === 2"))
            pg.keyboard.press("ArrowLeft")
            pg.wait_for_timeout(120)
            ok("教程内左方向键返回上一步", pg.evaluate("() => XL.state().tutorialStep === 1"))
            pg.evaluate("() => document.querySelector('#xl-tutorial [data-xl-tut=dot][data-i=\"4\"]').click()")
            pg.wait_for_timeout(120)
            ok("点击圆点直达最后一步且按钮变完成", pg.evaluate("() => XL.state().tutorialStep === 4 && document.querySelector('#xl-tutorial [data-xl-tut=next]').textContent === '完成'"))
            pg.evaluate("() => document.querySelector('#xl-tutorial [data-xl-tut=skip]').click()")
            pg.wait_for_timeout(120)
            ok("跳过教程后关闭并记为已看", pg.evaluate("() => !document.querySelector('#xl-tutorial.on') && XL.state().tutorialSeen === true"))
            # 教程可从护读中心入口打开，且打开教程会收起护读弹层
            pg.evaluate("() => XL.openShield()")
            pg.wait_for_timeout(150)
            ok("护读中心存在新手教程入口与自动显示选项", pg.evaluate("() => !!document.querySelector('#xl-shield [data-xl-act=tutorial]') && !!document.querySelector('#xl-shield [data-xl-toggle=tutorialOnStart]')"))
            pg.evaluate("() => document.querySelector('#xl-shield [data-xl-act=tutorial]').click()")
            pg.wait_for_timeout(180)
            ok("从护读中心可打开教程并收起护读弹层", pg.evaluate("() => XL.state().tutorialOpen === true && !document.getElementById('xl-shield').classList.contains('on')"))
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(120)
            ok("Esc 可关闭新手教程", pg.evaluate("() => !document.querySelector('#xl-tutorial.on') && XL.state().tutorialOpen === false"))

            book_id = pg.evaluate("() => (S.books.find(b => b.ext === 'txt') || S.books[0]).id")
            pg.evaluate("(id) => openReader(id)", book_id)
            pg.wait_for_function("() => typeof R !== 'undefined' && R.open && document.querySelector('#r-content') && document.querySelector('#r-content').innerText.trim().length > 20",
                                 timeout=25000)
            pg.wait_for_timeout(300)

            # 1) 默认 autoMask 关闭 + 一键毛玻璃 / Esc
            ok("失焦自动遮罩默认关闭（D8）", pg.evaluate("() => XL.state().prefs.autoMask === false"))
            pg.evaluate("() => window.focus()")
            pg.keyboard.press("Control+Alt+B")
            pg.wait_for_timeout(200)
            ok("Ctrl+Alt+B 开启毛玻璃遮罩", pg.evaluate("() => document.getElementById('xl-veil').classList.contains('on') && XL.state().veil === 'manual'"))
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(200)
            ok("Esc 解除毛玻璃遮罩", pg.evaluate("() => !document.getElementById('xl-veil').classList.contains('on') && XL.state().veil === ''"))

            # 2) 老板键遮蔽：点击不解除（D12），Esc 可解除
            pg.evaluate("() => XL.veil('boss')")
            pg.wait_for_timeout(100)
            pg.evaluate("() => document.getElementById('xl-veil').click()")
            ok("boss 态点击遮罩不解除（D12）", pg.evaluate("() => XL.state().veil === 'boss' && document.getElementById('xl-veil').classList.contains('on')"))
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(150)
            ok("boss 态 Esc 可解除（D12）", pg.evaluate("() => XL.state().veil === ''"))

            # 3) 自动遮罩开启后可由失焦触发（__testAuto，绕过 webdriver 守卫）
            pg.evaluate("""() => { const p = JSON.parse(localStorage.getItem('shuge_xl') || '{}'); p.autoMask = true; p.maskDelay = 300; localStorage.setItem('shuge_xl', JSON.stringify(p)); }""")
            pg.reload(wait_until="domcontentloaded")
            try:
                pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && S.books.length > 0", timeout=16000)
            except Exception:
                # 浏览器偶发复用坏连接/首屏中断：再刷新一次确认启动稳定（不掩盖业务断言）
                pg.reload(wait_until="domcontentloaded")
                pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && S.books.length > 0", timeout=25000)
            pg.wait_for_function("() => !!(window.XL && typeof XL.__testAuto === 'function')", timeout=25000)
            pg.evaluate("(id) => openReader(id)", book_id)
            pg.wait_for_function("() => typeof R !== 'undefined' && R.open", timeout=25000)
            pg.wait_for_timeout(200)
            pg.evaluate("() => XL.__testAuto()")
            pg.wait_for_function("() => XL.state().veil === 'auto'", timeout=3000)
            ok("开启 autoMask 后失焦判定触发 auto 遮罩", pg.evaluate("() => XL.state().veil === 'auto'"))
            pg.evaluate("() => window.dispatchEvent(new Event('focus'))")
            pg.wait_for_timeout(150)
            ok("auto 遮罩回到窗口后解除", pg.evaluate("() => XL.state().veil === ''"))
            pg.evaluate("""() => { const p = JSON.parse(localStorage.getItem('shuge_xl') || '{}'); p.autoMask = false; localStorage.setItem('shuge_xl', JSON.stringify(p)); }""")

            # 4) 沉浸全屏按钮（D10）
            ok("阅读器顶栏出现沉浸全屏按钮", pg.evaluate("() => !!document.getElementById('xl-imm-btn')"))
            pg.evaluate("() => document.getElementById('xl-imm-btn').click()")
            pg.wait_for_timeout(150)
            ok("点击按钮进入沉浸全屏", pg.evaluate("() => document.getElementById('reader').classList.contains('xl-immersive')"))
            pg.evaluate("() => document.getElementById('xl-imm-btn').click()")
            pg.wait_for_timeout(100)
            ok("再次点击退出沉浸全屏", pg.evaluate("() => !document.getElementById('reader').classList.contains('xl-immersive')"))

            # 5) 轮盘：长按触发、松手执行前可取消、开启时 Ctrl+Alt+B 先收轮盘
            pg.evaluate("() => window.focus()")
            pg.keyboard.down("Backquote")
            pg.wait_for_timeout(320)
            ok("长按 ` 打开屏幕中央轮盘", pg.evaluate("() => XL.state().wheelOpen === true && !!document.querySelector('#xl-wheel.on')"))
            pg.keyboard.press("Control+Alt+B")
            pg.wait_for_timeout(180)
            ok("轮盘开启时 Ctrl+Alt+B 先收轮盘再遮罩（D11）",
               pg.evaluate("() => XL.state().wheelOpen === false && XL.state().veil === 'manual' && document.getElementById('xl-veil').classList.contains('on')"))
            pg.keyboard.up("Backquote")
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(120)
            ok("Esc 解除毛玻璃遮罩（接管后）", pg.evaluate("() => XL.state().veil === ''"))
            pg.evaluate("() => window.focus()")
            pg.keyboard.down("Backquote")
            pg.wait_for_timeout(320)
            pg.keyboard.press("Escape")
            pg.keyboard.up("Backquote")
            pg.wait_for_timeout(120)
            ok("轮盘 Esc 可关闭", pg.evaluate("() => XL.state().wheelOpen === false"))
            pg.evaluate("() => window.focus()")
            pg.keyboard.down("Backquote")
            pg.wait_for_timeout(320)
            has_seg = pg.locator("#xl-wheel [data-wi]").count()
            if has_seg >= 8:
                pg.evaluate("() => { const e = document.querySelector('#xl-wheel [data-wi=\"0\"]'); if (e) e.dispatchEvent(new MouseEvent('click', {bubbles: true})); }")
                pg.wait_for_timeout(150)
                ok("点击轮盘扇区执行并收起", pg.evaluate("() => XL.state().wheelOpen === false"))
                # 可能打开目录/书签面板，关掉以免影响后续
                pg.evaluate("() => { try { closeModal(); } catch(e){}; try { if (typeof closeDrawer === 'function') closeDrawer(); } catch(e){}; }")
            else:
                ok("轮盘渲染 8 个扇区", False, has_seg)
            pg.keyboard.up("Backquote")

            # 6) 返回栈：切换章节后用 back 回到上一落点并出栈
            base_idx = pg.evaluate("() => R.idx")
            next_idx = pg.evaluate("(i) => (i + 1) % R.total", base_idx)
            base_hist = pg.evaluate("() => XL.history().length")
            pg.evaluate("(i) => loadChapter(i, 0, false)", next_idx)
            pg.wait_for_function("(i) => R.idx === i", arg=next_idx, timeout=10000)
            pg.wait_for_timeout(120)
            ok("返回栈 pushPos 记录落点", pg.evaluate("(n) => XL.history().length === n + 1", base_hist))
            pg.evaluate("() => XL.back()")
            pg.wait_for_function("(i) => R.idx === i", arg=base_idx, timeout=10000)
            pg.wait_for_timeout(200)
            ok("返回栈 back 恢复上一落点并出栈", pg.evaluate("(n) => XL.history().length <= n", base_hist))

            # 7) 安全封面：neutral class + .ecover CSS；custom 无图回退 neutral
            pg.evaluate("""() => { const p = JSON.parse(localStorage.getItem('shuge_xl') || '{}'); p.coverMode = 'neutral'; localStorage.setItem('shuge_xl', JSON.stringify(p)); }""")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && S.books.length > 0", timeout=25000)
            pg.wait_for_function("() => !!(window.XL && typeof XL.toggleClean === 'function')", timeout=25000)
            pg.wait_for_timeout(150)
            ok("安全封面 neutral 生效", pg.evaluate("() => document.body.classList.contains('xl-cover-neutral')"))
            ok("样式已包含 .ecover 安全封面规则（D13）",
               pg.evaluate("() => document.head.innerHTML.indexOf('.ecover .imgwrap') >= 0"))
            pg.evaluate("""() => { const p = JSON.parse(localStorage.getItem('shuge_xl') || '{}'); p.coverMode = 'off'; localStorage.setItem('shuge_xl', JSON.stringify(p)); }""")

            # 8) 净读开关
            pg.evaluate("() => XL.toggleClean()")
            ok("净读开启加 body.xl-clean", pg.evaluate("() => document.body.classList.contains('xl-clean')"))
            pg.evaluate("() => XL.toggleClean()")
            ok("净读关闭移除 body.xl-clean", pg.evaluate("() => !document.body.classList.contains('xl-clean')"))

            # 9) 离线说明书弹窗渲染 SHUGE_HELP
            pg.evaluate("() => XL.openGuide()")
            pg.wait_for_timeout(250)
            gtxt = pg.evaluate("() => { const e = document.querySelector('#xl-guide'); return e ? e.innerText : ''; }")
            ok("离线说明书弹窗打开并显示新章节", "瞬隐护读" in gtxt and "快捷轮盘" in gtxt and "返回栈" in gtxt, len(gtxt))
            pg.evaluate("() => XL.closeGuide()")

            # 10) 无痕阅读：不写 localStorage、不上送 progress、不改状态（D3）
            pg.evaluate("""() => { const p = JSON.parse(localStorage.getItem('shuge_xl') || '{}'); p.incognito = true; localStorage.setItem('shuge_xl', JSON.stringify(p)); Object.keys(localStorage).filter(k => k.indexOf('shuge_pos_') === 0).forEach(k => localStorage.removeItem(k)); }""")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && S.books.length > 0", timeout=25000)
            pg.wait_for_function("() => !!(window.XL && typeof XL.toggleClean === 'function')", timeout=25000)
            reqs = []
            pg.on("request", lambda rq: reqs.append(rq.url) if "/progress" in rq.url else None)
            pg.evaluate("(id) => openReader(id)", book_id)
            pg.wait_for_function("() => typeof R !== 'undefined' && R.open", timeout=25000)
            pg.wait_for_timeout(250)
            status_before = pg.evaluate("() => R.book.status")
            pg.evaluate("() => { try { saveProgress(true); } catch(e){} try { sendProgressKeepalive(); } catch(e){} try { markReading(R.book); } catch(e){} }")
            pg.wait_for_timeout(500)
            has_pos = pg.evaluate("(id) => localStorage.getItem('shuge_pos_' + id) !== null", book_id)
            prog_reqs = [u for u in reqs if "/progress" in u]
            status_after = pg.evaluate("() => (S.books.find(b => b.id === R.book.id) || {}).status")
            ok("无痕阅读不写 localStorage 进度（D3）", not has_pos)
            ok("无痕阅读不发 /progress 请求（D3）", len(prog_reqs) == 0, prog_reqs[:3])
            ok("无痕阅读不自动改书籍状态（D3）", status_before == status_after, (status_before, status_after))
            pg.evaluate("""() => { const p = JSON.parse(localStorage.getItem('shuge_xl') || '{}'); p.incognito = false; localStorage.setItem('shuge_xl', JSON.stringify(p)); }""")

            # 11) 快捷键录制：非轮盘必须带修饰键（D15）。打开护读中心，点老板键录制按钮后按普通键应被拒绝
            pg.evaluate("() => XL.openShield()")
            pg.wait_for_timeout(250)
            rec_btn = pg.query_selector('#xl-shield [data-xl-record="boss"]')
            if rec_btn:
                rec_btn.click()
                pg.wait_for_timeout(100)
                before_key = pg.evaluate("() => XL.state().prefs.keys.boss")
                pg.keyboard.press("k")
                pg.wait_for_timeout(100)
                after_key = pg.evaluate("() => XL.state().prefs.keys.boss")
                still_rec = pg.evaluate("() => XL.state().recording === 'boss'")
                ok("录制非轮盘快捷键拒绝无修饰键（D15）", before_key == after_key and still_rec, (before_key, after_key, still_rec))
                pg.keyboard.press("Escape")
                pg.wait_for_timeout(100)
            else:
                skip("录制快捷键 D15 用例", "未找到录制按钮 [data-xl-record=boss]")
            pg.evaluate("() => XL.closeShield()")

            # 11b) 可选自动显示：打开开关后清空已看标记，下次启动自动弹一次；关闭/看完后不再弹
            pg.evaluate("() => XL.openShield()")
            pg.wait_for_timeout(150)
            pg.evaluate("() => document.querySelector('#xl-shield [data-xl-toggle=tutorialOnStart]').click()")
            pg.wait_for_timeout(150)
            ok("开启启动自动显示并重置已看标记", pg.evaluate("() => XL.state().prefs.tutorialOnStart === true && XL.state().tutorialSeen === false"))
            pg.evaluate("() => XL.closeShield()")
            pg.reload(wait_until="domcontentloaded")
            try:
                pg.wait_for_selector("#xl-tutorial.on", timeout=12000)
            except Exception:
                # CI 上首屏启动偶发偏慢：再刷新一次确认，不掩盖教程自动弹出断言
                pg.reload(wait_until="domcontentloaded")
                pg.wait_for_selector("#xl-tutorial.on", timeout=25000)
            ok("开启后启动时自动弹出新手教程", pg.evaluate("() => XL.state().tutorialOpen === true && XL.state().tutorialStep === 0"))
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(150)
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_function("() => !!(window.XL && typeof XL.state === 'function')", timeout=25000)
            pg.wait_for_timeout(1200)
            ok("看完/关闭后再次启动不再自动弹出", pg.evaluate("() => !document.querySelector('#xl-tutorial.on') && XL.state().tutorialSeen === true"))

            ok("页面无 JS 报错", len(errs) == 0, errs[:4])
            br.close()
        return report()
    finally:
        try:
            if proc is not None:
                if os.name == "nt":
                    proc.terminate()
                else:
                    proc.send_signal(signal.SIGTERM)
                try:
                    proc.wait(timeout=8)
                except Exception:
                    proc.kill()
        except Exception:
            pass
        try:
            log.close()
        except Exception:
            pass
        shutil.rmtree(tmp, ignore_errors=True)


def report():
    print("\n==== v56 summary: PASS=%d FAIL=%d SKIP=%d ====" % (PASS, len(FAIL), len(SKIP)))
    if FAIL:
        print("FAILED: " + " | ".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
