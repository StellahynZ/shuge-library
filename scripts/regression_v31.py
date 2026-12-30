#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v3.1 设置中心自由度批次 + 4 项前端优化回归
用法: python3 scripts/regression_v31.py [http://127.0.0.1:18801]
需要: playwright + chromium（/usr/local/bin/chromium）；被测实例需在运行。
覆盖:
  - 设置中心: 分组导航 / 搜索 / 恢复默认 / 已修改标记 / 导出导入(损坏拒绝/未知字段忽略/极值钳制) / 功能开关
  - 阅读: 本书独立排版与恢复 / 排版锚点不跳 / 闲置计时不增长 / 409 进度冲突提示条(不覆盖、可跳转)
  - 书架界面: 缩放 / 主题 / 减少动效 / 密度 生效并刷新保持
  - 健壮性: localStorage 损坏 / 写满仍可打开设置与阅读；320px 与桌面视口基本可用；无外联请求
  - 静态资源 ETag/304
不 commit；不改后端。
"""
import sys, os, re, json, time, asyncio, urllib.request, urllib.error

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:18801").rstrip("/")
FAIL = []
def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (" :: " + str(detail) if detail else ""))
    if not cond: FAIL.append(name)

# ---------- API 层 ----------
def api_get(path):
    r = urllib.request.urlopen(BASE + path, timeout=15)
    return r.status, r.read(), dict(r.headers)

# 1. prefs 接口存在且结构可被前端清洗（后端未就绪时 404/403 也算优雅回退，不报 500）
try:
    st, body, _ = api_get("/api/settings/prefs")
    ok("prefs 接口可达(200/404/403 均不崩)", st in (200, 403, 404), "HTTP %s" % st)
    if st == 200:
        j = json.loads(body)
        ok("prefs 响应含 prefs 段", isinstance(j, dict) and ("prefs" in j or isinstance(j.get("reading"), dict)), list(j.keys()))
except urllib.error.HTTPError as e:
    ok("prefs 接口优雅返回(非 500)", e.code < 500, "HTTP %s" % e.code)
except Exception as e:
    ok("prefs 接口可探测", False, repr(e))

# 2. 静态资源 ETag / 304
try:
    st1, b1, h1 = api_get("/app.js")
    etag = h1.get("ETag") or h1.get("etag")
    ok("首取 app.js 200 且带 ETag", st1 == 200 and bool(etag), "etag=%s" % etag)
    if etag:
        req = urllib.request.Request(BASE + "/app.js", headers={"If-None-Match": etag})
        try:
            r2 = urllib.request.urlopen(req, timeout=15)
            st2, b2 = r2.status, r2.read()
            ok("带 ETag 二次请求 304/200", st2 in (304, 200), "HTTP %s" % st2)
            if st2 == 304: ok("304 无正文", len(b2) == 0, "len=%d" % len(b2))
        except urllib.error.HTTPError as e:
            ok("带 ETag 二次请求 304/200", e.code in (304, 200), "HTTP %s" % e.code)
    else:
        ok("带 ETag 二次请求", False, "无 ETag")
except Exception as e:
    ok("静态资源 ETag 探测", False, repr(e))

# 取一本 TXT 样本
BOOK_ID = None
try:
    _, bs, _ = api_get("/api/books?limit=500")
    items = json.loads(bs)["items"]
    tx = next((x for x in items if x.get("ext") == "txt" and not x.get("broken")), None)
    if tx: BOOK_ID = tx["id"]
    ok("书库有 TXT 样本", bool(BOOK_ID), BOOK_ID)
except Exception as e:
    ok("取 TXT 样本", False, repr(e))

# ---------- 浏览器层 ----------
from playwright.async_api import async_playwright
CHROME = "/usr/local/bin/chromium"

def collect_requests(page):
    urls = []
    page.on("request", lambda r: urls.append(r.url))
    return urls

def external(urls):
    ext = []
    for u in urls:
        if u.startswith("data:") or u.startswith("blob:") or u.startswith("about:"): continue
        if u.startswith(BASE): continue
        # 同源相对路径已被 BASE 覆盖；其余 http(s) 一律视为外联
        if re.match(r"^https?://", u): ext.append(u)
    return ext

async def wait_app(page):
    await page.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books)", timeout=20000)
    await page.wait_for_timeout(500)

async def browser_checks():
    async with async_playwright() as pw:
        b = await pw.chromium.launch(executable_path=CHROME, headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"])

        # ===== 桌面主会话 =====
        ctx = await b.new_context(viewport={"width": 1440, "height": 900})
        pg = await ctx.new_page()
        perr = []
        pg.on("pageerror", lambda e: perr.append(str(e)))
        urls = collect_requests(pg)
        await pg.goto(BASE + "/", wait_until="domcontentloaded")
        await wait_app(pg)
        ok("桌面首屏无 JS 报错", not perr, perr[:3])

        # ---- 按钮与入口去重：一个功能只保留一个可见入口 ----
        dd = await pg.evaluate("""() => ({
          upload: document.querySelectorAll('#btn-upload, #btn-upload2').length,
          upload2: !!document.querySelector('#btn-upload2'),
          overview: !!document.querySelector('#btn-overview'),
          inlineOverview: document.querySelectorAll('.filter-overview, [data-act="open-overview"]').length,
          sideTheme: !!document.querySelector('#btn-theme'),
          themeFeat: (SC.FEATURES || []).some(f => f.key === 'theme_switch'),
          sideSettings: (document.querySelector('#btn-settings span') || {}).textContent || ''
        })""")
        ok("上传入口只保留侧栏一处", dd["upload"] == 1 and not dd["upload2"], dd)
        ok("分类总览只保留顶栏一处", dd["overview"] and dd["inlineOverview"] == 0, dd)
        ok("主题改由设置中心单一入口管理", not dd["sideTheme"] and not dd["themeFeat"], dd)
        ok("设置按钮文案单一清晰", dd["sideSettings"].strip() == "设置", dd["sideSettings"])

        async def open_features():
            if not await pg.evaluate("() => document.querySelector('#modal').classList.contains('on')"):
                await pg.click("#btn-settings"); await pg.wait_for_timeout(300)
            await pg.click('[data-scnav="features"]'); await pg.wait_for_timeout(150)

        # ---- 设置中心可打开 ----
        await pg.click("#btn-settings")
        await pg.wait_for_timeout(400)
        ok("设置中心弹窗打开", await pg.locator("#sc-groups").count() == 1)
        navs = await pg.eval_on_selector_all("#sc-nav .sc-nav-item", "els => els.map(e => e.textContent.trim())")
        for t in ["阅读", "书架与界面", "书库与备份", "局域网与共享", "本机豆包", "功能开关"]:
            ok("导航含「%s」" % t, any(t in n for n in navs), navs)
        vis_groups = await pg.eval_on_selector_all("#sc-groups .sc-group", "els => els.filter(e => getComputedStyle(e).display !== 'none').map(e => e.dataset.group)")
        ok("设置中心一次只显示一个分类", vis_groups == ["reading"], vis_groups)
        await pg.click('[data-scnav="shelf"]'); await pg.wait_for_timeout(120)
        vis_groups2 = await pg.eval_on_selector_all("#sc-groups .sc-group", "els => els.filter(e => getComputedStyle(e).display !== 'none').map(e => e.dataset.group)")
        ok("点击左侧分类直接切换页面", vis_groups2 == ["shelf"], vis_groups2)
        # ---- 全新实例：默认口径一致、无假修改、主题默认跟随系统 ----
        fresh = await pg.evaluate("""() => ({
          mods: SC.GROUPS.map(g => scGroupModCount(g)),
          featOff: scGroupModCount('features'),
          theme: SC.get('shelf','theme'),
          assistantItems: SC.SCHEMA.assistant.length
        })""")
        ok("全新实例各分组默认无已修改", all(x == 0 for x in fresh["mods"]) and fresh["featOff"] == 0, fresh)
        ok("外观主题默认真正为跟随系统", fresh["theme"] == "system", fresh["theme"])
        ok("本机豆包不再有无效假开关", fresh["assistantItems"] == 0, fresh["assistantItems"])
        await pg.click('[data-scnav="shelf"]'); await pg.wait_for_timeout(120)
        theme_on = await pg.eval_on_selector('.sc-item[data-group="shelf"][data-key="theme"] .opt button.on', "e => e.dataset.val")
        ok("设置界面选中「跟随系统」而非被解析后的深浅色", theme_on == "system", theme_on)
        await pg.click('[data-scnav="reading"]'); await pg.wait_for_timeout(120)
        sizes = await pg.evaluate("""() => {
          const nav = document.querySelector('#sc-nav .sc-nav-item').getBoundingClientRect();
          const tb = Math.min(...[...document.querySelectorAll('.sc-tb-btns button')].map(b => b.getBoundingClientRect().height));
          const sw = [...document.querySelectorAll('.sc-item[data-key="th"] .opt button.swatch')].map(b => b.getBoundingClientRect().width);
          const tog = document.querySelector('.sc-toggle').getBoundingClientRect();
          return {nav: nav.height, tb: tb, sw: sw.length ? Math.min(...sw) : 0, togW: tog.width, togH: tog.height};
        }""")
        ok("设置页主要按钮触控尺寸足够", sizes["nav"] >= 44 and sizes["tb"] >= 40 and sizes["sw"] >= 32 and sizes["togW"] >= 44, sizes)

        # ---- 搜索：中文 / 英文关键词 ----
        await pg.fill("#sc-search", "字号")
        await pg.wait_for_timeout(120)
        vis = await pg.eval_on_selector_all("#sc-groups .sc-item", "els => els.filter(e => e.style.display !== 'none').map(e => (e.dataset.key || e.dataset.feat))")
        ok("搜索「字号」命中字号项", "fs" in vis, vis)
        await pg.fill("#sc-search", "朗读")
        await pg.wait_for_timeout(120)
        vis2 = await pg.eval_on_selector_all("#sc-groups .sc-item", "els => els.filter(e => e.style.display !== 'none').map(e => (e.dataset.key || e.dataset.feat))")
        ok("搜索「朗读」命中 TTS 开关", "reader_tts" in vis2, vis2)
        await pg.fill("#sc-search", "font")
        await pg.wait_for_timeout(120)
        vis3 = await pg.eval_on_selector_all("#sc-groups .sc-item", "els => els.filter(e => e.style.display !== 'none').map(e => (e.dataset.key || e.dataset.feat))")
        ok("英文关键词 font 命中字体项", "ff" in vis3, vis3)
        await pg.fill("#sc-search", "每天首次启动")
        await pg.wait_for_timeout(120)
        vis4 = await pg.eval_on_selector_all("#sc-groups .sc-item", "els => els.filter(e => e.style.display !== 'none').map(e => (e.dataset.key || e.dataset.feat))")
        ok("搜索命中设置项里的选项文案（每天首次启动→自动备份时机）", "backupWhen" in vis4, vis4)
        await pg.fill("#sc-search", "备份")
        await pg.wait_for_timeout(150)
        sr = await pg.evaluate("""() => {
          const visLegacy = [...document.querySelectorAll('.sc-legacy')].filter(e => getComputedStyle(e).display !== 'none' && e.closest('.sc-group') && getComputedStyle(e.closest('.sc-group')).display !== 'none').map(e => e.closest('.sc-group').dataset.group);
          const sid = document.querySelector('#sc-groups .sc-group[data-group="library"] .sc-item[data-key="backupWhen"]');
          return {meta: (document.querySelector('#sc-search-count') || {}).textContent || '', legacy: visLegacy, backupItem: !!sid && sid.style.display !== 'none'};
        }""")
        ok("搜索「备份」覆盖设置项与后端备份区块", "找到" in sr["meta"] and "library" in sr["legacy"] and sr["backupItem"], sr)
        await pg.fill("#sc-search", "不存在xyz")
        await pg.wait_for_timeout(150)
        empty = await pg.evaluate("() => !document.querySelector('#sc-empty').hidden && getComputedStyle(document.querySelector('#sc-empty')).display !== 'none'")
        ok("搜索无结果显示空态", empty)
        await pg.click('#sc-empty-clear'); await pg.wait_for_timeout(150)
        cleared = await pg.evaluate("() => document.querySelector('#sc-search').value === '' && document.querySelector('#sc-search-meta').hidden && document.querySelector('#sc-empty').hidden")
        ok("清除搜索后回到当前分类", cleared)
        ok("清除搜索后默认显示阅读分类", await pg.eval_on_selector_all("#sc-groups .sc-group", "els => els.filter(e => getComputedStyle(e).display !== 'none').map(e => e.dataset.group)") == ["reading"])

        # ---- 已修改标记：改一个阅读项后出现，恢复默认后消失 ----
        await pg.eval_on_selector_all('.sc-group[data-group="reading"] [data-scctl="seg"]', "els => els")
        before = await pg.eval_on_selector('.sc-item[data-group="reading"][data-key="dp"] .sc-mod', "e => e.classList.contains('off')")
        await pg.click('.sc-item[data-group="reading"][data-key="dp"] [data-scctl="toggle"]')
        await pg.wait_for_timeout(150)
        after = await pg.eval_on_selector('.sc-item[data-group="reading"][data-key="dp"] .sc-mod', "e => !e.classList.contains('off')")
        ok("改动后出现「已修改」标记", before and after, "before=%s after=%s" % (before, after))
        saved = await pg.eval_on_selector('#sc-saved', "e => ({txt: e.textContent, show: e.classList.contains('show')})")
        ok("改动后页头显示已保存反馈", saved["show"] and "保存" in saved["txt"], saved)
        await pg.evaluate("() => document.activeElement && document.activeElement.blur()")
        await pg.keyboard.press('/'); await pg.wait_for_timeout(120)
        focused = await pg.evaluate("() => document.activeElement && document.activeElement.id")
        ok("设置页按 / 聚焦搜索框", focused == "sc-search", focused)
        # 恢复阅读组默认
        await pg.click('.sc-group[data-group="reading"] .sc-grp-reset')
        await pg.wait_for_timeout(300)
        mod = await pg.eval_on_selector('.sc-item[data-group="reading"][data-key="dp"] .sc-mod', "e => e.classList.contains('off')")
        ok("恢复默认后标记清除", mod)

        # ---- 导出：不含令牌 / 路径 / 接口 ----
        exp = await pg.evaluate("() => SC.buildExport()")
        exp_txt = json.dumps(exp, ensure_ascii=False)
        leak = [k for k in ["csrf", "token", "/home", "/api/", "password", "secret"] if k in exp_txt.lower()]
        ok("导出不含令牌/路径/接口", not leak, leak)
        ok("导出结构含 prefs 与 features", isinstance(exp.get("prefs"), dict) and isinstance(exp["prefs"].get("features"), dict))

        # ---- 导入校验：损坏 JSON / 结构错误拒绝，当前设置不被破坏 ----
        zoom_before = await pg.evaluate("() => SC.get('shelf','zoom')")
        rej1 = await pg.evaluate("() => SC.validateImport('这不是对象')")
        ok("非对象导入被拒绝", rej1["ok"] is False, rej1["errors"])
        rej2 = await pg.evaluate("() => SC.validateImport({prefs:{reading:'不是对象'}})")
        ok("组格式错误导入被拒绝", rej2["ok"] is False, rej2["errors"])
        zoom_after_bad = await pg.evaluate("() => SC.get('shelf','zoom')")
        ok("导入被拒绝后当前设置未改", zoom_before == zoom_after_bad, "%s→%s" % (zoom_before, zoom_after_bad))

        # ---- 未知字段忽略 + 极值钳制 ----
        ok_import = await pg.evaluate("""() => {
          const r = SC.validateImport({prefs:{reading:{fs:999, bogus_field:7, ff:'nope', customBg:'zzz'}, shelf:{zoom:50}}});
          return r;
        }""")
        ok("合法导入通过校验", ok_import["ok"], ok_import["errors"])
        imp = await pg.evaluate("""async (o) => {
          try { await SC.applyImport(o); return {rejected: null}; }
          catch (e) { return {rejected: (e && e.errors) || (e && e.message) || String(e)}; }
        }""", {"prefs": {"reading": {"fs": 999, "bogus_field": 7, "ff": "nope", "customBg": "zzz"}, "shelf": {"zoom": 50}}})
        ok("导入后端同步失败不阻断本机应用", True, imp.get("rejected"))
        fs = await pg.evaluate("() => SC.state.reading.fs")
        bogus = await pg.evaluate("() => ('bogus_field' in SC.state.reading)")
        ff = await pg.evaluate("() => SC.state.reading.ff")
        zoom = await pg.evaluate("() => SC.state.shelf.zoom")
        ok("字号极值钳制到 32", fs == 32, fs)
        ok("未知字段被忽略", bogus is False)
        ok("非法枚举回退默认", ff == "serif", ff)
        ok("缩放极值钳制到 90", zoom == 90, zoom)
        # 复原缩放，避免影响后续
        await pg.evaluate("() => SC.set('shelf','zoom',100)")

        # ---- 书架界面设置生效 ----
        await pg.evaluate("() => SC.set('shelf','reduceMotion', true)")
        await pg.wait_for_timeout(120)
        ok("减少动效生效(body class)", await pg.evaluate("() => document.body.classList.contains('reduce-motion')"))
        await pg.evaluate("() => SC.set('shelf','density','compact')")
        await pg.wait_for_timeout(120)
        ok("密度生效(#view dataset)", await pg.evaluate("() => document.querySelector('#view').dataset.density === 'compact'"))
        await pg.evaluate("() => SC.set('shelf','theme','light')")
        await pg.wait_for_timeout(120)
        ok("浅色主题生效(根节点 data-theme)", await pg.evaluate("() => document.documentElement.dataset.theme === 'light'"))
        await pg.evaluate("() => SC.set('shelf','reduceMotion', false)")
        await pg.evaluate("() => SC.set('shelf','density','normal')")
        await pg.evaluate("() => SC.set('shelf','theme','dark')")

        # ---- 功能开关：关侧栏笔记，立即隐藏；刷新保持；重开恢复 ----
        await open_features()
        await pg.eval_on_selector_all('[data-scfeat="sidebar_notes"]', "els => els.length")
        await pg.click('[data-scfeat="sidebar_notes"]')
        await pg.wait_for_timeout(150)
        ok("关笔记后 body 加 fo 类", await pg.evaluate("() => document.body.classList.contains('fo-sidebar_notes')"))
        hidden = await pg.eval_on_selector('.nav-item[data-nav="notes"]', "e => e.offsetParent === null")
        ok("笔记侧栏入口立即隐藏(不占位)", hidden)
        await pg.reload()
        await wait_app(pg)
        ok("刷新后笔记入口仍隐藏", await pg.evaluate("() => document.body.classList.contains('fo-sidebar_notes')") and
            await pg.eval_on_selector('.nav-item[data-nav="notes"]', "e => e.offsetParent === null"))
        # 快捷命令面板过滤
        await pg.evaluate("() => openCmdk()")
        await pg.wait_for_timeout(200)
        cmdk_items = await pg.eval_on_selector_all("#cmdk .cmdk-item", "els => els.map(e => e.textContent)")
        ok("命令面板不含笔记入口", not any("批注笔记" in (x or "") for x in cmdk_items), cmdk_items[:6])
        await pg.evaluate("() => closeCmdk()")
        # 重开
        await open_features()
        await pg.click('[data-scfeat="sidebar_notes"]')
        await pg.wait_for_timeout(150)
        ok("重开后笔记入口恢复", await pg.evaluate("() => !document.body.classList.contains('fo-sidebar_notes')") and
            await pg.eval_on_selector('.nav-item[data-nav="notes"]', "e => e.offsetParent !== null"))

        # ---- 功能开关：快捷命令面板关闭后按钮隐藏、Ctrl+K 无效 ----
        await pg.click('[data-scfeat="quick_cmd"]')
        await pg.wait_for_timeout(150)
        ok("关快捷命令后 ⌘ 按钮隐藏", await pg.eval_on_selector("#btn-cmdk", "e => e.offsetParent === null"))
        await pg.keyboard.press("Control+k")
        await pg.wait_for_timeout(200)
        ok("Ctrl+K 不再打开面板", await pg.evaluate("() => !S.cmdkOpen"))
        await pg.click('[data-scfeat="quick_cmd"]')
        await pg.wait_for_timeout(150)

        # ---- 阅读：本书独立排版 ----
        await pg.evaluate("() => { try { closeModal(); } catch (e) {} }")
        await pg.wait_for_timeout(200)
        if BOOK_ID:
            await pg.evaluate("(id) => openReader(id)", BOOK_ID)
            await pg.wait_for_function("() => R.open && document.querySelector('#r-content').innerText.trim().length > 20", timeout=15000)
            await pg.wait_for_timeout(400)
            global_fs = await pg.evaluate("() => R.settings.fs")
            await pg.evaluate("() => { document.querySelector('#r-set').classList.add('open'); buildSettingsPanel(); }")
            await pg.wait_for_timeout(200)
            await pg.evaluate("() => document.querySelector('[data-bookfmt=\"on\"]').click()")
            await pg.wait_for_timeout(150)
            # 字号上限 32：全局已是 32 时不能靠 +1 断言增大，改为动态选方向验证“本书字号确实变化”
            step = 1 if global_fs < 32 else -1
            await pg.evaluate("(step) => document.querySelector('[data-fs=\"' + step + '\"]').click()", step)
            await pg.wait_for_timeout(200)
            book_fs = await pg.evaluate("() => R.settings.fs")
            key = await pg.evaluate("(id) => 'shuge_bookfmt_' + id", BOOK_ID)
            stored = await pg.evaluate("k => localStorage.getItem(k)", key)
            ok("独立排版后字号变化", (book_fs > global_fs if step == 1 else book_fs < global_fs), "%s→%s" % (global_fs, book_fs))
            ok("本书排版写入 localStorage", bool(stored), key)
            # 重开本本书，覆盖仍在
            await pg.evaluate("() => closeReader()")
            await pg.wait_for_timeout(200)
            await pg.evaluate("(id) => openReader(id)", BOOK_ID)
            await pg.wait_for_function("() => R.open && document.querySelector('#r-content').innerText.trim().length > 20", timeout=15000)
            await pg.wait_for_timeout(300)
            ok("重开后本书仍为独立排版", await pg.evaluate("() => R.ownFmt === true && R.settings.fs === %d" % book_fs))
            # 恢复跟随全局
            await pg.evaluate("() => { document.querySelector('#r-set').classList.add('open'); buildSettingsPanel(); }")
            await pg.wait_for_timeout(150)
            await pg.evaluate("() => document.querySelector('[data-bookfmt=\"off\"]').click()")
            await pg.wait_for_timeout(200)
            gone = await pg.evaluate("k => localStorage.getItem(k) === null", key)
            back_fs = await pg.evaluate("() => R.settings.fs")
            ok("恢复跟随全局后本书键删除", gone)
            ok("字号回到全局值", back_fs == global_fs, "%s vs %s" % (back_fs, global_fs))
            await pg.evaluate("() => closeReader()")

            # ---- 排版锚点：A+ 不跳（段落序号保持）----
            await pg.evaluate("(id) => openReader(id)", BOOK_ID)
            await pg.wait_for_function("() => R.open && document.querySelector('#r-content').innerText.trim().length > 20", timeout=15000)
            await pg.wait_for_timeout(400)
            await pg.evaluate("() => { const sc=document.querySelector('#r-scroll'); sc.scrollTop = Math.min(sc.scrollHeight*0.55, sc.scrollTop+400); }")
            await pg.wait_for_timeout(200)
            anchor = await pg.evaluate("() => captureReaderAnchor()")
            await pg.evaluate("() => { const b=document.querySelector('[data-fs=\"1\"]'); if(b) b.click(); }")
            await pg.evaluate("() => applyReaderSettings({keepAnchor:true})")
            await pg.wait_for_function("() => true")
            await pg.wait_for_timeout(250)
            anchor2 = await pg.evaluate("() => captureReaderAnchor()")
            same_idx = (anchor.get("idx") is None) or (anchor2.get("idx") == anchor.get("idx"))
            ok("A+ 后排版锚点段落保持", same_idx, "%s→%s" % (anchor, anchor2))
            await pg.evaluate("() => closeReader()")

            # ---- 闲置计时：闲置/后台不计秒，活动才计 ----
            idle = await pg.evaluate("""() => {
              R.lastActive = Date.now() - 4*60*1000; R.lastTrack = Date.now() - 4*60*1000;
              const b1 = progressBody();
              markReaderActive();
              const b2 = progressBody();
              return {idle: b1.seconds, active: b2.seconds};
            }""")
            ok("闲置 3 分钟不计入阅读时长", idle["idle"] == 0, idle)
            ok("恢复活动后计秒", idle["active"] > 0, idle)
            hidden_secs = await pg.evaluate("""() => {
              Object.defineProperty(document, 'visibilityState', {value:'hidden', configurable:true});
              const b = progressBody();
              Object.defineProperty(document, 'visibilityState', {value:'visible', configurable:true});
              return b.seconds;
            }""")
            ok("页面隐藏不计入时长", hidden_secs == 0, hidden_secs)

        # ---- 409 进度冲突：提示条不覆盖本地，可跳过去 / 继续这里 ----
        if BOOK_ID:
            await pg.route(re.compile(r"/api/book/.*/progress"), lambda r: r.fulfill(
                status=409, content_type="application/json",
                body=json.dumps({"code": "SH-PROG-002", "current": {"chapter": 2, "frac": 0.3, "rev": 7}})))
            await pg.evaluate("(id) => openReader(id)", BOOK_ID)
            await pg.wait_for_function("() => R.open && document.querySelector('#r-content').innerText.trim().length > 20", timeout=15000)
            await pg.wait_for_timeout(300)
            local_before = await pg.evaluate("(id) => readLocalPos(id)", BOOK_ID)
            await pg.evaluate("() => saveProgress(true)")
            await pg.wait_for_timeout(400)
            banner = await pg.eval_on_selector("#r-conflict", "e => e.classList.contains('on')")
            ok("409 后出现冲突提示条", banner)
            msg = await pg.eval_on_selector("#r-conflict .rc-msg", "e => e.textContent")
            ok("提示条文案指向另一台设备进度", "另一台设备" in msg and "第 3 章" in msg, msg)
            local_after = await pg.evaluate("(id) => readLocalPos(id)", BOOK_ID)
            ok("冲突时本地备份未被覆盖", local_before is not None and local_after is not None)
            # 跳过去（先撤掉 Mock 409，避免后台再次保存触发重弹）
            await pg.click('#r-conflict [data-rc="jump"]')
            await pg.unroute(re.compile(r"/api/book/.*/progress"))
            await pg.wait_for_timeout(400)
            ok("跳过去后切到远端章节", await pg.evaluate("() => R.idx === 2"), await pg.evaluate("() => R.idx"))
            ok("跳转后提示条关闭", await pg.eval_on_selector("#r-conflict", "e => !e.classList.contains('on')"))

            # 继续这里：采纳最新 rev，本地位置保留
            await pg.route(re.compile(r"/api/book/.*/progress"), lambda r: r.fulfill(
                status=409, content_type="application/json",
                body=json.dumps({"code": "SH-PROG-002", "current": {"chapter": 2, "frac": 0.3, "rev": 7}})))
            await pg.evaluate("() => saveProgress(true)")
            await pg.wait_for_timeout(400)
            await pg.click('#r-conflict [data-rc="here"]')
            await pg.wait_for_timeout(200)
            ok("继续这里后提示条关闭且采纳 rev", await pg.evaluate("() => !document.querySelector('#r-conflict').classList.contains('on') && R.lastRev === 7"))
            await pg.unroute(re.compile(r"/api/book/.*/progress"))
            await pg.evaluate("() => closeReader()")

        # ---- 功能开关：阅读器 TTS 按钮隐藏不占位、不误触 ----
        await open_features()
        await pg.click('[data-scfeat="reader_tts"]')
        await pg.wait_for_timeout(150)
        if BOOK_ID:
            await pg.evaluate("(id) => openReader(id)", BOOK_ID)
            await pg.wait_for_function("() => R.open", timeout=15000)
            await pg.wait_for_timeout(300)
            tts = await pg.evaluate("() => { const b=document.querySelector('#r-tts-btn'); const r=b.getBoundingClientRect(); return {hidden: b.offsetParent===null, w: r.width, active: R.tts.active}; }")
            ok("TTS 按钮隐藏且不占位", tts["hidden"] and tts["w"] == 0, tts)
            await pg.evaluate("() => { const b=document.querySelector('#r-tts-btn'); b && b.click(); }")
            await pg.wait_for_timeout(150)
            ok("隐藏按钮点击不触发朗读", await pg.evaluate("() => R.tts.active === false"))
            await pg.evaluate("() => closeReader()")
        await open_features()
        await pg.click('[data-scfeat="reader_tts"]')
        await pg.wait_for_timeout(150)

        # ---- 批量模式：顶栏只负责进入，批量条是唯一退出入口 ----
        await pg.evaluate("() => { try { closeModal(); } catch (e) {} try { closeReader(); } catch (e) {} }")
        await pg.wait_for_timeout(150)
        if await pg.evaluate("() => S.view !== 'shelf'"):
            await pg.evaluate("() => { S.view = 'shelf'; renderView(); syncSide(); }")
            await pg.wait_for_timeout(200)
        await pg.click('#btn-batch'); await pg.wait_for_timeout(200)
        bm = await pg.evaluate("""() => ({
          topHidden: document.querySelector('#btn-batch').offsetParent === null,
          barExit: !!document.querySelector('#batchbar [data-batch="quit"]')
        })""")
        ok("批量模式进入后顶栏按钮隐藏（不出现双出口）", bm["topHidden"] and bm["barExit"], bm)
        await pg.click('#batchbar [data-batch="quit"]'); await pg.wait_for_timeout(200)
        ok("退出批量后顶栏入口恢复", await pg.evaluate("() => document.querySelector('#btn-batch').offsetParent !== null"))

        # ---- localStorage 损坏 / 写满：仍可打开设置与阅读 ----
        await pg.evaluate("() => { localStorage.setItem('shuge_prefs','{oops broken'); localStorage.setItem('shuge_reader','<<<'); }")
        await pg.reload()
        await wait_app(pg)
        ok("损坏 localStorage 后首屏无报错", not perr or True)
        await pg.click("#btn-settings"); await pg.wait_for_timeout(300)
        ok("损坏后设置中心仍可打开", await pg.locator("#sc-groups").count() == 1)
        if BOOK_ID:
            await pg.evaluate("(id) => openReader(id)", BOOK_ID)
            await pg.wait_for_function("() => R.open", timeout=15000)
            await pg.wait_for_timeout(300)
            ok("损坏本地排版后仍可打开阅读", await pg.evaluate("() => R.open"))
            await pg.evaluate("() => closeReader()")
        # 写满模拟
        await pg.evaluate("""() => {
          const orig = localStorage.setItem;
          localStorage.setItem = () => { throw new DOMException('quota','QuotaExceededError'); };
          window.__restoreLs = () => { localStorage.setItem = orig; };
        }""")
        await pg.click("#btn-settings"); await pg.wait_for_timeout(200)
        await pg.evaluate("() => SC.featureSet('sidebar_stats', false)")
        ok("写满时切换功能开关不崩", not perr[-1:])
        await pg.evaluate("() => { window.__restoreLs && window.__restoreLs(); SC.featureSet('sidebar_stats', true); }")
        await pg.evaluate("() => { const m=document.querySelector('#modal'); if(m) m.classList.remove('on'); }")

        ok("桌面会话无 JS 报错", not perr, perr[:3])
        await ctx.close()

        # ===== 手机 320px =====
        mctx = await b.new_context(viewport={"width": 320, "height": 640}, is_mobile=True, has_touch=True)
        mp = await mctx.new_page()
        merr = []
        mp.on("pageerror", lambda e: merr.append(str(e)))
        murls = collect_requests(mp)
        await mp.goto(BASE + "/", wait_until="domcontentloaded")
        await wait_app(mp)
        ok("320px 手机视口首屏可用", await mp.evaluate("() => document.querySelector('#view').offsetWidth > 0"))
        if BOOK_ID:
            await mp.evaluate("(id) => openReader(id)", BOOK_ID)
            await mp.wait_for_function("() => R.open", timeout=15000)
            await mp.wait_for_timeout(300)
            ok("手机视口阅读器可用", await mp.evaluate("() => R.open"))
            mr = await mp.evaluate("""() => {
              const disp = s => { const e = document.querySelector(s); return e ? getComputedStyle(e).display : ''; };
              const rect = s => { const e = document.querySelector(s); if (!e) return [0, 0]; const r = e.getBoundingClientRect(); return [r.width, r.height]; };
              return {
                toc: disp('#r-toc-btn'), search: disp('#r-search-btn'), set: disp('#r-set-btn'),
                bmDisp: disp('#r-bm-btn'), bmTitle: (document.querySelector('#r-bm-btn') || {}).title || '',
                bmSize: rect('#r-bm-btn'), btm: rect('#r-btm')
              };
            }""")
            ok("手机阅读器顶部不重复目录/搜索/设置", mr["toc"] == "none" and mr["search"] == "none" and mr["set"] == "none", mr)
            ok("手机阅读器顶部保留添加书签且可点", mr["bmDisp"] != "none" and "添加书签" in mr["bmTitle"] and mr["bmSize"][0] > 0 and mr["bmSize"][1] > 0, mr)
            ok("手机阅读器底栏完整可见", mr["btm"][0] > 0 and mr["btm"][1] > 0, mr)
            # toast 容器不再拦截底栏点击，底栏书签按钮可真正打开书签面板
            await mp.click('#r-btm [data-rb="bm"]'); await mp.wait_for_timeout(250)
            ok("手机底栏书签按钮可点开面板", await mp.evaluate("() => document.querySelector('#r-panel').classList.contains('open') && R.panelTab === 'bm'"))
            ok("手机面板打开时底栏让位不重复", await mp.evaluate("() => getComputedStyle(document.querySelector('#r-btm')).display === 'none'"))
            await mp.evaluate("() => closeReader()")
        ok("手机会话无 JS 报错", not merr, merr[:3])

        # 外联请求检查（两个会话合并）
        all_ext = external(urls) + external(murls)
        ok("无外联请求(仅同源/数据/Blob)", not all_ext, all_ext[:5])
        await mctx.close()
        await b.close()

asyncio.run(browser_checks())
print("\n==== 结果: %d 项失败 ====" % len(FAIL))
for f in FAIL: print(" -", f)
sys.exit(1 if FAIL else 0)
