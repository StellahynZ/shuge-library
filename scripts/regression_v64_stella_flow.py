#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""星流书阁 v64 回归：星流引擎 · STELLA v1.3（自由流：现场延续 / 快捷键 / 选书如鱼得水 / 下一步）。

覆盖:
  1) 版本与边界：ENGINE_VERSION 1.3.0，边界含「能力直达」「工作现场延续」，自检仍 15 项全通过，报告抬头 v1.3.0；
  2) 前端静态接线：toolbox.js 的会话现场（sessionStorage ws_v1）、选书筛选 / 选择即体检 / 上一本下一本 /
     体检结果缓存 / 下一步入口 / 重置两步确认 / 刷新恢复；app.js 的 Ctrl+Shift+E 全局进出、Ctrl+K 引擎入口、
     打开/关闭弹窗通知；sw.js 缓存 shell-30；
  3) HTTP 端到端（隔离临时实例）：版本 1.3.0、边界含「工作现场延续」、/api/health 版本同步；
  4) 浏览器 UI（Playwright，3 本文字样书 + 1 份 PDF）：
     - Ctrl+Shift+E 从书架直接打开 STELLA，快捷键提示与「重置面板」就位；
     - 书单筛选「贝塔」只剩匹配项，回车直接体检第一本（选择即体检，不点按钮）；
     - 选书自动体检，体检后书架下拉标「已体检」；切回已体检书直接回看结果、不再请求后端；
     - 上一本 / 下一本循环切换并自动体检，筛选为单本时如实提示；
     - 体检结果后的下一步：有问题的 TXT 书给「去书籍详情用排版诊所 →」「去净化与防乱码 →」，
       点击直达书籍详情（确有排版诊所按钮）与净化面板；干净书显示「没有发现需要处理的问题」；
     - 从书籍详情 / 净化面板按 Ctrl+Shift+E 一键切回 STELLA，工作现场（选书 + 体检结果）不丢；
       再按一次收起；Ctrl+K 搜「星流引擎」回车打开 STELLA；
     - 面板内 / 聚焦检索、Ctrl+Enter 体检粘贴文本；粘贴文本结果也给出下一步；无问题文本显示正向空态；
     - 关闭重开（Esc → Ctrl+Shift+E）保留检索词 / 舱筛选 / 选书 / 粘贴草稿 / 体检结果；
     - 重置面板两步确认：第一次只变文案与提示、不清数据；第二次清空筛选 / 草稿 / 缓存 / 选书 / 报告记录；
     - 刷新页面自动回到 STELLA 并恢复现场（检索 / 舱筛选 / 书单筛选 / 选书 / 书籍体检 / 草稿 / 文本体检 / 缓存）；
       收起后再刷新不再自动弹窗；
     - 全程无外联请求、无 JS 报错。

用法:
    python scripts/regression_v64_stella_flow.py
"""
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

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)

import shuge_stella as STELLA
import regression_v63_stella_actions as V63

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

PASS = 0
FAIL = []

SAMPLE = V63.SAMPLE
CLEAN = "第二章 干净文本。\n\n这一段没有粘连，也没有广告和多余空行。"
OTHER = "第三章 另一本样书。\n正文里有一个\u200b不可见字符，还有一句很长的粘连句子呀。\n请收藏本站\nEND"


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        print("FAIL %s :: %s" % (name, detail))


def _client():
    return V63._Client


# ---------------------------------------------------------------------------
# 1. 单元 / 静态
# ---------------------------------------------------------------------------
def run_unit(tmp):
    ok("STELLA 引擎版本升到 1.3.0（health_brief 同步）",
       STELLA.ENGINE_VERSION == "1.3.0" and STELLA.health_brief()["version"] == "1.3.0",
       (STELLA.ENGINE_VERSION, STELLA.health_brief()))
    ok("引擎边界含「能力直达」「工作现场延续」与只读总成定位",
       all(x in STELLA.ENGINE_BOUNDARY for x in ("总成层", "能力直达", "工作现场延续", "不联网"))
       and "不改原书" in STELLA.ENGINE_BOUNDARY, STELLA.ENGINE_BOUNDARY)
    doc = STELLA.__doc__ or ""
    ok("引擎模块文档补充第 8 条「自由顺手的工作台」定位",
       "自由顺手" in doc and "sessionStorage" in doc and "Ctrl+Shift+E" in doc, doc[-260:])

    sc = STELLA.selfcheck(None)
    ids = [c["id"] for c in sc["checks"]]
    byid = {c["id"]: c for c in sc["checks"]}
    ok("自检仍是 15 项且无 fail，catalog 仍位于 errors 与 static 之间",
       len(ids) == 15 and sc["summary"]["fail"] == 0 and byid["catalog"]["level"] == "ok"
       and ids[ids.index("errors") + 1] == "catalog" and ids[ids.index("catalog") + 1] == "static", ids)
    rep = STELLA.build_report(None, "md")
    rc = rep.get("content") or ""
    ok("总成报告抬头为 v1.3.0 且写明工作现场延续",
       "- 引擎：星流引擎 · STELLA v1.3.0" in rc and "工作现场延续" in rc, rc[:260])
    repj = STELLA.build_report(None, "json")
    try:
        rjo = json.loads(repj.get("content") or "{}")
    except Exception:
        rjo = {}
    ok("JSON 报告 engine.version 为 1.3.0 且自检 15 项",
       (rjo.get("engine") or {}).get("version") == "1.3.0"
       and (rjo.get("selfcheck") or {}).get("summary", {}).get("total") == 15,
       str(rjo)[:200])

    # ---------- 前端静态接线 ----------
    tb = open(os.path.join(REPO, "web", "toolbox.js"), encoding="utf-8").read()
    ok("toolbox.js：现场保存 / 恢复（按用户隔离的 sessionStorage 键，不落盘不联网）",
       all(x in tb for x in (
           "const STELLA_WS_KEY = 'shuge_stella_ws_v1'", "function stellaWsKey", "stellaOwnerKey",
           "function stellaSave(", "function stellaRestoreWorkspace", "sessionStorage.setItem(stellaWsKey()",
           "sessionStorage.getItem(stellaWsKey())", "return 'user-' +", "return 'local'")), "ws helper missing")
    ok("toolbox.js：选书自由（筛选 / 回车体检 / 选择即体检 / 上一本下一本 / 结果缓存 / 已体检标记）",
       all(x in tb for x in (
           "function stellaBookFilterTokens", "function stellaBookMatched", "function stellaBookOptionsInner",
           "function stellaPickBook", "function stellaBookStep", "function stellaBookFilterEnter",
           "function stellaCachePut", "选中即回看", "· 已体检", "第11波 v1.3：自由流",
           "stellaNeedsRestore")), "book free-flow missing")
    ok("toolbox.js：下一步动作与回读入口（只连通已核实落点）",
       all(x in tb for x in (
           "function stellaNextHtml", "下一步参考：", "没有发现需要处理的问题",
           'data-tb-act="stella-open-book"', "function stellaOpenBook", "去净化与防乱码 →",
           "去书籍详情用排版诊所 →", "function stellaIsGuest")), "next-step missing")
    ok("toolbox.js：快捷键与重置（/ 检索、Ctrl+Enter 体检、重置两步确认、焦点与滚动保留）",
       all(x in tb for x in (
           "快捷键：按 <b>/</b> 检索能力", "Ctrl+Shift+E", "e.key === 'Enter'", "tb-st-reset-btn",
           "再点一次确认重置", "function stellaResetWorkspace", "function stellaResetClick",
           "stellaFocusKey", "keepScroll", "data-stella-busy", "stellaIdle")), "keyboard/reset missing")
    ok("toolbox.js：关弹窗 / 换面板 / 详情时通知（onModalClose / onOtherModal）",
       all(x in tb for x in ("onModalClose: function", "onOtherModal: function",
                             "maybeRestoreStella", "window.__SHUGE_READY__")), "lifecycle hooks missing")

    app = open(os.path.join(REPO, "web", "app.js"), encoding="utf-8").read()
    ok("app.js：Ctrl+Shift+E 全局入口（打开 / 收起 STELLA，可从别的面板直接切回）",
       "(e.key === 'e' || e.key === 'E')" in app and "Ctrl+Shift+E / ⌘⇧E" in app
       and "const onStella = $('#modal').classList.contains('on') && !!document.getElementById('tb-st-body')" in app,
       "hotkey missing")
    ok("app.js：Ctrl+K 命令面板可搜到 STELLA（打开总成 / 体检当前在读的书）",
       "星流引擎 STELLA：打开总成与体检面板" in app and "星流引擎：体检当前正在读的书" in app
       and "window.ShugeToolbox.open('stella')" in app, "cmdk entries missing")
    ok("app.js：弹窗生命周期接线与就绪标记（onOtherModal / onModalClose / __SHUGE_READY__）",
       app.count("ShugeToolbox.onModalClose") >= 1 and app.count("ShugeToolbox.onOtherModal") >= 2
       and "window.__SHUGE_READY__ = Date.now()" in app, "app hooks missing")
    sw = open(os.path.join(REPO, "web", "sw.js"), encoding="utf-8").read()
    ok("sw.js 缓存名升到 shell-30",
       "shuge-v30-20270101-shell-30" in sw, sw[:120])


# ---------------------------------------------------------------------------
# 2. CLI
# ---------------------------------------------------------------------------
def run_cli(tmp):
    r = subprocess.run([sys.executable, os.path.join(REPO, "scripts", "stella.py"), "report", "--json"],
                       cwd=REPO, capture_output=True, timeout=120)
    try:
        txt = r.stdout.decode("utf-8", "replace")
        rj = json.loads(txt)
    except Exception:
        rj = {}
    rc_ = rj.get("content") or ""
    ok("CLI report --json：Markdown 报告含 STELLA v1.3.0 与「工作现场延续」",
       r.returncode == 0 and rj.get("format") == "md" and "STELLA v1.3.0" in rc_
       and "工作现场延续" in rc_, (r.returncode, rj.get("format"), len(rc_)))
    out = os.path.join(tmp, "rep.json")
    r2 = subprocess.run([sys.executable, os.path.join(REPO, "scripts", "stella.py"), "report",
                         "--format", "json", "--json", "--out", out],
                        cwd=REPO, capture_output=True, timeout=120)
    try:
        jo = json.loads(open(out, encoding="utf-8").read())
    except Exception:
        jo = {}
    ok("CLI report --format json --out：文件含 engine.version 1.3.0、自检 15 项与工作现场延续边界",
       r2.returncode == 0 and (jo.get("engine") or {}).get("version") == "1.3.0"
       and "工作现场延续" in ((jo.get("engine") or {}).get("boundary") or "")
       and (jo.get("selfcheck") or {}).get("summary", {}).get("total") == 15,
       (r2.returncode, (jo.get("engine") or {}).get("version")))


# ---------------------------------------------------------------------------
# 3. HTTP 端到端 + 浏览器
# ---------------------------------------------------------------------------
def run_e2e(tmp):
    port = V63._free_port()
    inst = os.path.join(tmp, "e2e")
    lib = os.path.join(inst, "books")
    data = os.path.join(inst, "data")
    os.makedirs(lib)
    os.makedirs(data)
    cfg = os.path.join(inst, "config.json")
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump({"library_dir": lib, "port": port, "share_mode": False,
                   "fulltext": False, "auto_backup_daily": False}, f, ensure_ascii=False)
    proc = None
    try:
        proc = subprocess.Popen(
            [sys.executable, "server.py", "--port", str(port), "--library", lib,
             "--data-dir", data, "--config", cfg, "--host", "127.0.0.1", "--no-browser"],
            cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = "http://127.0.0.1:%d" % port
        ready = False
        t0 = time.time()
        while time.time() - t0 < 25:
            try:
                r = urllib.request.urlopen(base + "/api/ping", timeout=2)
                if r.status < 500:
                    ready = True
                    break
            except Exception:
                time.sleep(0.35)
        ok("HTTP 端到端临时实例就绪", ready, "port=%d" % port)
        if not ready:
            return
        c = V63._Client(base, port)
        st, boot = c.get_json("/api/bootstrap")
        c.csrf = ((boot.get("auth") or {}).get("csrf") or boot.get("csrf") or "")
        ok("HTTP 端到端取到 CSRF", bool(c.csrf), st)

        ids = {}
        for key, label, text in (("alpha", "阿尔法样书.txt", SAMPLE),
                                 ("beta", "贝塔样书.txt", CLEAN),
                                 ("gamma", "伽马样书.txt", OTHER)):
            st, body, _ = c.upload(label, text.encode("utf-8"))
            try:
                uj = json.loads(body.decode("utf-8", "replace"))
            except Exception:
                uj = {}
            ids[key] = uj.get("id") or ""
        st, body, _ = c.upload("非文字样书.pdf", V63.PDF_BYTES)
        try:
            pj = json.loads(body.decode("utf-8", "replace"))
        except Exception:
            pj = {}
        ok("上传 3 本文字样书 + 1 份 PDF 成功",
           all(ids.values()) and bool(pj.get("id")), ids)
        if not all(ids.values()):
            return

        st, ov = c.get_json("/api/engine")
        eng = ov.get("engine") or {}
        ok("GET /api/engine：version 1.3.0，边界含「工作现场延续」与「能力直达」，6 舱 30 项不变",
           st == 200 and eng.get("version") == "1.3.0"
           and "工作现场延续" in (eng.get("boundary") or "") and "能力直达" in (eng.get("boundary") or "")
           and (ov.get("summary") or {}).get("capabilities") == 30
           and (ov.get("summary") or {}).get("layers") == 6, (st, eng))
        st, hh = c.get_json("/api/health")
        ok("GET /api/health 的 engine.version 同步为 1.3.0",
           st == 200 and ((hh.get("engine") or {}).get("version") == "1.3.0"), (st, hh.get("engine")))
        st, sc = c.get_json("/api/engine/selfcheck")
        ok("GET /api/engine/selfcheck：15 项、catalog ok、无 fail",
           st == 200 and (sc.get("summary") or {}).get("total") == 15
           and (sc.get("summary") or {}).get("fail") == 0
           and any(x.get("id") == "catalog" and x.get("level") == "ok" for x in sc.get("checks") or []),
           (st, sc.get("summary")))
        st, bk = c.get_json("/api/engine/books")
        blist = bk.get("books") or []
        order = [b.get("id") for b in blist]
        ok("GET /api/engine/books：3 本文字书全部可体检、PDF 不在列表",
           st == 200 and bk.get("total_inspectable") == 3 and len(order) == 3
           and not any(b.get("format") == "pdf" for b in blist), (st, bk.get("total_inspectable"), order))

        # ---------- 浏览器 UI ----------
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            ok("Playwright 可用（浏览器 UI 回归）", False, repr(e))
            return
        chrome = V63._find_chrome()
        ok("Chromium / Edge 可定位", bool(chrome), chrome)
        if not chrome:
            return

        alpha, beta, gamma = ids["alpha"], ids["beta"], ids["gamma"]
        pdf_id = pj.get("id") or ""
        title_of = {}
        for b in blist:
            title_of[b.get("id")] = b.get("title") or b.get("id") or ""

        def _wait_book(pg, needle, timeout=20000):
            pg.wait_for_function(
                """(needle) => {
                  const o = document.getElementById('tb-st-book-out');
                  const b = document.getElementById('tb-st-book-run');
                  return !!o && o.textContent.indexOf(needle) >= 0
                    && o.querySelectorAll('.tb-st-chk').length === 5
                    && !!b && b.disabled === false;
                }""", arg=needle, timeout=timeout)

        def _wait_ready_panel(pg, timeout=15000):
            pg.wait_for_function(
                """() => {
                  const b = document.getElementById('tb-st-body');
                  return document.getElementById('modal').classList.contains('on')
                    && !!b && b.hasAttribute('data-stella-busy') === false
                    && document.querySelectorAll('.tb-st-layer').length >= 1
                    && !!document.getElementById('tb-st-q')
                    && document.querySelectorAll('#tb-st-book option').length >= 2;
                }""", timeout=timeout)

        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chrome, headless=True,
                                         args=["--no-sandbox", "--disable-extensions", "--no-proxy-server"])
            bctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                       service_workers="block", accept_downloads=True)
            pg = bctx.new_page()
            perr, outbound = [], []
            inspect_calls, text_calls = [], []

            def _track(url):
                host = (urllib.parse.urlparse(url).hostname or "").lower()
                if url.startswith(base) or host.endswith("kaspersky-labs.com"):
                    return
                outbound.append(url)

            def _on_resp(r):
                try:
                    if "/api/engine/inspect_book" in r.url:
                        pd = r.request.post_data_json or {}
                        inspect_calls.append((r.status, pd.get("book_id", "")))
                    elif r.url.rstrip("/").endswith("/api/engine/inspect"):
                        text_calls.append(r.status)
                except Exception:
                    pass

            pg.on("pageerror", lambda e: perr.append(str(e)))
            pg.on("request", lambda r: _track(r.url))
            pg.on("response", _on_resp)
            pg.goto(base + "/", wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && !!window.__SHUGE_READY__", timeout=20000)

            # A. Ctrl+Shift+E 从书架直接打开 STELLA
            pg.keyboard.press("Control+Shift+E")
            _wait_ready_panel(pg)
            pg.wait_for_timeout(120)
            a = pg.evaluate("""() => {
              const b = document.getElementById('tb-st-body');
              return {
                modalOn: document.getElementById('modal').classList.contains('on'),
                title: (b.querySelector('.tb-st-title') || {}).textContent || '',
                keys: (b.querySelector('.tb-st-keys') || {}).textContent || '',
                tip: b.textContent.indexOf('工作现场延续') >= 0,
                active: (document.activeElement || {}).id || '',
                reset: !!document.getElementById('tb-st-reset-btn'),
                resetTxt: (document.getElementById('tb-st-reset-btn') || {}).textContent || '',
                bf: !!document.getElementById('tb-st-book-filter'),
                prev: !!document.getElementById('tb-st-prev-btn'),
                next: !!document.getElementById('tb-st-next-btn'),
                selVal: (document.getElementById('tb-st-book') || {}).value || '',
                opts: document.querySelectorAll('#tb-st-book option').length
              };
            }""")
            ok("Ctrl+Shift+E 从书架直接打开 STELLA v1.3.0（正常聚焦检索框）",
               a["modalOn"] and "v1.3.0" in a["title"] and a["active"] == "tb-st-q", a)
            ok("面板新增：快捷键提示 / 重置面板 / 书单筛选 / 上一本下一本就位，默认未选书",
               all(x in a["keys"] for x in ("检索能力", "Ctrl+Enter", "Ctrl+Shift+E", "Esc"))
               and a["tip"] and a["reset"] and a["resetTxt"] == "重置面板"
               and a["bf"] and a["prev"] and a["next"] and a["selVal"] == "" and a["opts"] >= 4, a)

            # B. 书单筛选 + 回车直接体检第一本匹配
            pg.fill("#tb-st-book-filter", "贝塔")
            pg.wait_for_function("() => document.querySelectorAll('#tb-st-book option').length === 2", timeout=5000)
            fv = pg.evaluate("""() => ({
              opts: Array.from(document.querySelectorAll('#tb-st-book option')).map(x => x.textContent),
              meta: (document.getElementById('tb-st-book-meta') || {}).textContent || ''
            })""")
            ok("筛选书单「贝塔」：只剩 1 本匹配（不含其它两本），元信息写明命中数",
               fv["opts"][0].startswith("筛选结果 1 本") and any("贝塔" in x for x in fv["opts"][1:])
               and not any(("阿尔法" in x or "伽马" in x) for x in fv["opts"])
               and "当前筛选命中 1 本" in fv["meta"], fv)
            pg.press("#tb-st-book-filter", "Enter")
            _wait_book(pg, "贝塔")
            bv = pg.evaluate("""() => ({
              sel: (document.getElementById('tb-st-book') || {}).value || '',
              out: document.getElementById('tb-st-book-out').textContent || '',
              nextOk: (document.querySelector('#tb-st-book-out .tb-st-next-ok') || {}).textContent || '',
              nextT: !!document.querySelector('#tb-st-book-out .tb-st-next-t'),
              btns: Array.from(document.querySelectorAll('#tb-st-book-out .tb-st-next-btns button')).map(x => x.textContent.trim()),
              optCur: Array.from(document.querySelectorAll('#tb-st-book option')).map(x => x.textContent),
              meta: (document.getElementById('tb-st-book-meta') || {}).textContent || '',
              toast: (document.getElementById('toast') || {}).textContent || ''
            })""")
            ok("书单回车 = 体检第一本匹配（贝塔，无需点体检按钮）",
               bv["sel"] == beta and "《贝塔" in bv["out"]
               and inspect_calls and inspect_calls[-1][1] == beta, (bv["sel"], inspect_calls))
            ok("干净书体检：显示「没有发现需要处理的问题」，只给打开这本书 / 查看详情",
               "没有发现需要处理的问题" in bv["nextOk"] and not bv["nextT"]
               and any("打开这本书" in x for x in bv["btns"]) and any("查看书籍详情" in x for x in bv["btns"])
               and not any("去净化与防乱码" in x for x in bv["btns"]), bv)
            ok("体检后下拉标「已体检」、元信息记已体检 1 本",
               any("贝塔" in x and "· 已体检" in x for x in bv["optCur"])
               and "本次已体检 1 本" in bv["meta"], (bv["optCur"], bv["meta"]))

            # C. 选书即体检：清空筛选后选阿尔法，自动出结果（含下一步）
            pg.fill("#tb-st-book-filter", "")
            pg.wait_for_function("() => document.querySelectorAll('#tb-st-book option').length >= 4", timeout=5000)
            pg.select_option("#tb-st-book", alpha)
            _wait_book(pg, "阿尔法")
            av = pg.evaluate("""() => ({
              sel: (document.getElementById('tb-st-book') || {}).value || '',
              nextT: (document.querySelector('#tb-st-book-out .tb-st-next-t') || {}).textContent || '',
              btns: Array.from(document.querySelectorAll('#tb-st-book-out .tb-st-next-btns button')).map(x => ({
                t: x.textContent.trim(), act: x.dataset.tbAct || '', mode: x.dataset.mode || '', panel: x.dataset.panel || ''
              })),
              meta: (document.getElementById('tb-st-book-meta') || {}).textContent || '',
              optAlpha: (Array.from(document.querySelectorAll('#tb-st-book option')).find(x => x.textContent.indexOf('阿尔法') >= 0) || {}).textContent || ''
            })""")
            ok("下拉选中即自动只读体检（阿尔法），无需再点「体检这本书」",
               av["sel"] == alpha and len(inspect_calls) >= 2 and inspect_calls[-1][1] == alpha
               and "只读提取" in (pg.inner_text("#tb-st-book-out")) and "原文 35 字符" in pg.inner_text("#tb-st-book-out"),
               (av["sel"], inspect_calls))
            ok("有问题的 TXT 书给下一步：可清理 1 个不可见字符 / 排版可优化 2 处，并给诊所 + 净化两个真实入口",
               "可清理 1 个不可见字符" in av["nextT"] and "TXT 排版可优化 2 处" in av["nextT"]
               and any(b["t"].startswith("打开这本书") and b["act"] == "stella-open-book" and b["mode"] == "read" for b in av["btns"])
               and any("去书籍详情用排版诊所" in b["t"] and b["mode"] == "detail" for b in av["btns"])
               and any("去净化与防乱码" in b["t"] and b["act"] == "stella-goto" and b["panel"] == "purify" for b in av["btns"]),
               av)
            ok("已体检 2 本，下拉标记同步",
               "本次已体检 2 本" in av["meta"] and "· 已体检" in av["optAlpha"], (av["meta"], av["optAlpha"]))

            # D. 切回已体检书 = 秒回看，不再请求后端
            n_before = len(inspect_calls)
            pg.select_option("#tb-st-book", beta)
            _wait_book(pg, "贝塔")
            pg.wait_for_timeout(250)
            ok("切回已体检的贝塔：直接回看缓存结果（5 项明细 + 正向结论），不重复请求后端",
               len(inspect_calls) == n_before and pg.evaluate(
                   "() => document.querySelector('#tb-st-book-out .tb-st-next-ok') !== null"), inspect_calls)

            # E. 第三本伽马：自动体检；上一本 / 下一本循环且全部命中缓存
            pg.select_option("#tb-st-book", gamma)
            _wait_book(pg, "伽马")
            ok("伽马自动体检并缓存（已体检 3 本）",
               len(inspect_calls) == 3 and "本次已体检 3 本" in (pg.inner_text("#tb-st-book-meta") or ""),
               inspect_calls)
            gi = order.index(gamma)
            next_id = order[(gi + 1) % 3]
            prev_id = order[(gi - 1) % 3]
            n_before = len(inspect_calls)
            pg.click("#tb-st-next-btn")
            _wait_book(pg, title_of[next_id][:2])
            ok("「下一本 ›」循环切到下一本（%s）并自动展示体检结果" % title_of[next_id][:2],
               pg.evaluate("() => document.getElementById('tb-st-book').value") == next_id, next_id)
            pg.click("#tb-st-prev-btn")
            _wait_book(pg, title_of[gamma][:2])
            pg.click("#tb-st-prev-btn")
            _wait_book(pg, title_of[prev_id][:2])
            pg.click("#tb-st-next-btn")
            _wait_book(pg, title_of[gamma][:2])
            pg.wait_for_timeout(300)
            ok("上一本 / 下一本首尾循环，且已体检过的书全部命中缓存（0 新增请求）",
               len(inspect_calls) == n_before
               and pg.evaluate("() => document.getElementById('tb-st-book').value") == gamma,
               (inspect_calls[n_before:], pg.evaluate("() => document.getElementById('tb-st-book').value")))

            # 筛选到单本：当前书不在筛选里时翻页切到唯一匹配；已在唯一匹配上时如实提示不换书
            pg.fill("#tb-st-book-filter", "阿尔法")
            pg.wait_for_function(
                "() => document.querySelectorAll('#tb-st-book option').length === 3"
                " && Array.from(document.querySelectorAll('#tb-st-book option')).some(x => x.textContent.indexOf('筛选结果 1 本') >= 0)",
                timeout=5000)
            pg.click("#tb-st-prev-btn")
            _wait_book(pg, "阿尔法")
            pg.wait_for_timeout(200)
            ok("筛选只剩 1 本且当前书不在其中：翻页切到唯一匹配的阿尔法（命中缓存，0 新增请求）",
               pg.evaluate("() => document.getElementById('tb-st-book').value") == alpha
               and len(inspect_calls) == n_before, inspect_calls[n_before:])
            pg.click("#tb-st-next-btn")
            pg.wait_for_timeout(200)
            ok("已在筛选唯一匹配上再翻页：不换书，toast 如实提示「筛选结果只有这一本」",
               "筛选结果只有这一本" in (pg.inner_text("#toast") or "")
               and pg.evaluate("() => document.getElementById('tb-st-book').value") == alpha
               and len(inspect_calls) == n_before, pg.inner_text("#toast"))
            pg.fill("#tb-st-book-filter", "")
            pg.wait_for_function("() => document.querySelectorAll('#tb-st-book option').length >= 4", timeout=5000)
            pg.fill("#tb-st-book-filter", "不存在的书")
            pg.press("#tb-st-book-filter", "Enter")
            pg.wait_for_timeout(200)
            ok("筛选无匹配时回车只提示不请求：「没有匹配的书」",
               "没有匹配的书" in (pg.inner_text("#toast") or "") and len(inspect_calls) == n_before,
               pg.inner_text("#toast"))
            pg.fill("#tb-st-book-filter", "")
            pg.wait_for_function("() => document.querySelectorAll('#tb-st-book option').length >= 4", timeout=5000)

            # F. 下一步 → 书籍详情（确有排版诊所按钮）→ Ctrl+Shift+E 切回 → 净化 → 切回 → 收起
            pg.select_option("#tb-st-book", alpha)
            _wait_book(pg, "阿尔法")
            pg.click('#tb-st-book-out .tb-st-next-btns [data-tb-act="stella-open-book"][data-mode="detail"]')
            pg.wait_for_function("() => !!document.querySelector('#modal [data-mact=\"clinic\"]')", timeout=10000)
            dv = pg.evaluate("""() => ({
              modalOn: document.getElementById('modal').classList.contains('on'),
              stellaGone: !document.getElementById('tb-st-body'),
              text: document.getElementById('modal').textContent || ''
            })""")
            ok("下一步「去书籍详情用排版诊所」落到真实书籍详情：有「排版诊所」按钮、阿尔法书名、STELLA 面板已让位",
               dv["modalOn"] and dv["stellaGone"] and "阿尔法" in dv["text"] and "排版诊所" in dv["text"], dv["text"][:200])
            pg.keyboard.press("Control+Shift+E")
            _wait_ready_panel(pg)
            fv2 = pg.evaluate("""() => ({
              sel: (document.getElementById('tb-st-book') || {}).value || '',
              out: document.getElementById('tb-st-book-out').textContent || '',
              next: !!document.querySelector('#tb-st-book-out .tb-st-next-btns')
            })""")
            ok("在书籍详情按 Ctrl+Shift+E：直接切回 STELLA，选中的阿尔法与其体检结果 / 下一步都还在",
               fv2["sel"] == alpha and "《阿尔法" in fv2["out"] and fv2["next"], fv2)
            pg.click('#tb-st-book-out .tb-st-next-btns [data-tb-act="stella-goto"][data-panel="purify"]')
            pg.wait_for_function("() => !!document.getElementById('tb-pf-body')", timeout=10000)
            ok("下一步「去净化与防乱码 →」切到真实净化面板",
               pg.evaluate("() => !document.getElementById('tb-st-body') && !!document.getElementById('tb-pf-body')"), "")
            pg.keyboard.press("Control+Shift+E")
            _wait_ready_panel(pg)
            ok("在别的工具箱面板按 Ctrl+Shift+E：一键切回 STELLA 且现场不丢（选书 / 结果还在）",
               pg.evaluate("() => document.getElementById('tb-st-book').value") == alpha
               and "《阿尔法" in (pg.inner_text("#tb-st-book-out") or ""), "")
            pg.keyboard.press("Control+Shift+E")
            pg.wait_for_function("() => !document.getElementById('modal').classList.contains('on')", timeout=5000)
            ok("再按一次 Ctrl+Shift+E 收起 STELLA（开 / 关切换）",
               not pg.evaluate("() => document.getElementById('modal').classList.contains('on')"), "")

            # G. Ctrl+K 命令面板搜星流引擎
            pg.keyboard.press("Control+k")
            pg.wait_for_function("() => document.getElementById('cmdk').classList.contains('on')", timeout=5000)
            pg.fill("#cmdk-input", "星流引擎")
            pg.wait_for_function(
                "() => Array.from(document.querySelectorAll('#cmdk-list .cmdk-item, #cmdk-list [data-cmdk-i], #cmdk-list > *'))"
                ".some(x => x.textContent.indexOf('星流引擎 STELLA：打开总成与体检面板') >= 0)", timeout=5000)
            cm = pg.evaluate("""() => ({
              items: Array.from(document.querySelectorAll('#cmdk-list > *')).map(x => x.textContent.trim()).slice(0, 6)
            })""")
            ok("Ctrl+K 命令面板可搜到「星流引擎 STELLA：打开总成与体检面板」",
               any("星流引擎 STELLA：打开总成与体检面板" in x for x in cm["items"]), cm)
            pg.keyboard.press("Enter")
            _wait_ready_panel(pg)
            ok("命令面板回车打开 STELLA，且选书现场仍在（阿尔法）",
               pg.evaluate("() => document.getElementById('modal').classList.contains('on') && document.getElementById('tb-st-book').value") == alpha,
               "")

            # H. 面板内 / 检索、Ctrl+Enter 体检粘贴文本、无问题正向空态
            pg.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
            pg.keyboard.press("/")
            ok("面板内按 / 直接聚焦能力检索框",
               pg.evaluate("() => (document.activeElement || {}).id") == "tb-st-q",
               pg.evaluate("() => (document.activeElement || {}).id"))
            pg.fill("#tb-st-q", "净化")
            pg.wait_for_function(
                "() => document.querySelectorAll('.tb-st-cap').length >= 1 && document.querySelectorAll('.tb-st-cap').length < 30",
                timeout=5000)
            # 用键盘按舱筛选，焦点留在被点的舱按钮上（不丢焦点）
            pg.evaluate("() => document.querySelector('#tb-st-layer-chips [data-layer=\"clean\"]').focus()")
            pg.keyboard.press("Enter")
            pg.wait_for_function(
                "() => { const a = document.activeElement || {}; return a.dataset && a.dataset.layer === 'clean'"
                " && (document.getElementById('tb-st-match') || {}).textContent.indexOf('舱=clean') >= 0; }", timeout=5000)
            ok("能力筛选：检索「净化」叠加净化舱，舱按钮用键盘按下后焦点仍留在原按钮",
               pg.evaluate("() => (document.activeElement || {}).dataset.layer") == "clean"
               and "关键词「净化」" in pg.inner_text("#tb-st-match"), pg.inner_text("#tb-st-match"))

            pg.fill("#tb-st-text", SAMPLE)
            with pg.expect_response(lambda r: r.url.rstrip("/").endswith("/api/engine/inspect") and r.status == 200):
                pg.press("#tb-st-text", "Control+Enter")
            pg.wait_for_function(
                "() => { const o = document.getElementById('tb-st-inspect');"
                " return !!o && o.querySelectorAll('.tb-st-chk').length === 5 && !!o.querySelector('.tb-st-next-t'); }",
                timeout=20000)
            tv = pg.evaluate("""() => ({
              nextT: (document.querySelector('#tb-st-inspect .tb-st-next-t') || {}).textContent || '',
              btns: Array.from(document.querySelectorAll('#tb-st-inspect .tb-st-next-btns button')).map(x => x.textContent.trim()),
              bookBtns: document.querySelectorAll('#tb-st-inspect .tb-st-next-btns [data-tb-act="stella-open-book"]').length,
              val: (document.getElementById('tb-st-text') || {}).value || '',
              chks: document.querySelectorAll('#tb-st-inspect .tb-st-chk').length
            })""")
            ok("Ctrl+Enter 直接体检粘贴文本：5 项明细 + 下一步参考（不可见字符 / 排版 / 去净化入口），不混入书籍按钮",
               "可清理 1 个不可见字符" in tv["nextT"] and "TXT 排版可优化 2 处" in tv["nextT"]
               and any("去净化与防乱码" in x for x in tv["btns"]) and tv["bookBtns"] == 0
               and tv["val"] == SAMPLE and tv["chks"] == 5, tv)
            pg.fill("#tb-st-text", CLEAN)
            with pg.expect_response(lambda r: r.url.rstrip("/").endswith("/api/engine/inspect") and r.status == 200):
                pg.click("#tb-st-run")
            pg.wait_for_function(
                "() => !!document.querySelector('#tb-st-inspect .tb-st-next-ok')"
                " && !document.querySelector('#tb-st-inspect .tb-st-next-t')", timeout=15000)
            ok("干净文本：给出正向结论「没有发现需要处理的问题」，不硬推修复入口",
               "没有发现需要处理的问题" in (pg.inner_text("#tb-st-inspect") or "")
               and pg.evaluate("() => document.querySelectorAll('#tb-st-inspect .tb-st-next-btns button').length") == 0,
               pg.inner_text("#tb-st-inspect .tb-st-next-ok"))
            pg.fill("#tb-st-text", SAMPLE)
            with pg.expect_response(lambda r: r.url.rstrip("/").endswith("/api/engine/inspect") and r.status == 200):
                pg.click("#tb-st-run")
            pg.wait_for_function(
                "() => { const o = document.getElementById('tb-st-inspect');"
                " return !!o && !!o.querySelector('.tb-st-next-t') && document.querySelectorAll('#tb-st-inspect .tb-st-chk').length === 5; }",
                timeout=15000)

            # I. 关闭重开（Esc → Ctrl+Shift+E）现场仍在
            pg.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
            pg.keyboard.press("Escape")
            pg.wait_for_function("() => !document.getElementById('modal').classList.contains('on')", timeout=5000)
            pg.keyboard.press("Control+Shift+E")
            _wait_ready_panel(pg)
            kv = pg.evaluate("""() => ({
              q: (document.getElementById('tb-st-q') || {}).value || '',
              onLayer: Array.from(document.querySelectorAll('#tb-st-layer-chips .tb-chip.on')).map(x => x.dataset.layer || ''),
              text: (document.getElementById('tb-st-text') || {}).value || '',
              chks: document.querySelectorAll('#tb-st-inspect .tb-st-chk').length,
              nextT: !!document.querySelector('#tb-st-inspect .tb-st-next-t'),
              book: (document.getElementById('tb-st-book') || {}).value || '',
              bookOut: (document.getElementById('tb-st-book-out') || {}).textContent || '',
              caps: document.querySelectorAll('.tb-st-cap').length
            })""")
            ok("Esc 关闭再按 Ctrl+Shift+E 重开：检索词 / 净化舱筛选 / 粘贴草稿 / 文本体检结果 / 选中书与书籍体检全部保留",
               kv["q"] == "净化" and "clean" in kv["onLayer"] and kv["text"] == SAMPLE and kv["chks"] == 5
               and kv["nextT"] and kv["book"] == alpha and "《阿尔法" in kv["bookOut"] and kv["caps"] < 30, kv)

            # J. 重置面板：两步确认
            pg.click("#tb-st-reset-btn")
            pg.wait_for_timeout(150)
            rz = pg.evaluate("""() => ({
              txt: (document.getElementById('tb-st-reset-btn') || {}).textContent || '',
              armed: (document.getElementById('tb-st-reset-btn') || {}).classList.contains('armed'),
              q: (document.getElementById('tb-st-q') || {}).value || '',
              chks: document.querySelectorAll('#tb-st-inspect .tb-st-chk').length,
              toast: (document.getElementById('toast') || {}).textContent || ''
            })""")
            ok("重置第一次点击只进入「再点一次确认重置」并解释影响范围，不清任何数据",
               rz["txt"] == "再点一次确认重置" and rz["armed"] and rz["q"] == "净化" and rz["chks"] == 5
               and "不影响书库" in rz["toast"], rz)
            pg.click("#tb-st-reset-btn")
            pg.wait_for_function(
                "() => { const b = document.getElementById('tb-st-body'); const q = document.getElementById('tb-st-q');"
                " return !!b && !b.hasAttribute('data-stella-busy') && !!q && q.value === ''"
                " && document.querySelectorAll('.tb-st-layer').length === 6"
                " && document.querySelectorAll('.tb-st-cap').length === 30; }", timeout=15000)
            pg.wait_for_timeout(150)
            rr = pg.evaluate("""() => ({
              txt: (document.getElementById('tb-st-reset-btn') || {}).textContent || '',
              text: (document.getElementById('tb-st-text') || {}).value || '',
              chks: document.querySelectorAll('#tb-st-inspect .tb-st-chk, #tb-st-book-out .tb-st-chk').length,
              sel: (document.getElementById('tb-st-book') || {}).value || '',
              bf: (document.getElementById('tb-st-book-filter') || {}).value || '',
              meta: (document.getElementById('tb-st-book-meta') || {}).textContent || '',
              onLayer: Array.from(document.querySelectorAll('#tb-st-layer-chips .tb-chip.on')).map(x => x.dataset.layer || ''),
              report: (document.getElementById('tb-st-report') || {}).textContent || '',
              selfTxt: (document.getElementById('tb-st-self') || {}).textContent || '',
              toast: (document.getElementById('toast') || {}).textContent || ''
            })""")
            ok("第二次点击真正重置：筛选 / 舱 / 草稿 / 文本体检 / 选书 / 体检缓存 / 导出记录 / 自检全清，书库未动",
               rr["txt"] == "重置面板" and rr["text"] == "" and rr["chks"] == 0 and rr["sel"] == ""
               and rr["bf"] == "" and "本次已体检" not in rr["meta"] and rr["onLayer"] == [""]
               and rr["report"] == "" and rr["selfTxt"] == "" and "已重置 STELLA 面板（书库未改动）" in rr["toast"],
               rr)

            # K. 刷新页面恢复现场
            pg.fill("#tb-st-q", "净化")
            pg.wait_for_function("() => document.querySelectorAll('.tb-st-cap').length < 30", timeout=5000)
            pg.evaluate("() => document.querySelector('#tb-st-layer-chips [data-layer=\"clean\"]').focus()")
            pg.keyboard.press("Enter")
            pg.wait_for_function("() => document.querySelectorAll('.tb-st-layer').length === 1", timeout=5000)
            pg.select_option("#tb-st-book", alpha)
            _wait_book(pg, "阿尔法")
            pg.fill("#tb-st-book-filter", "阿尔法")
            pg.wait_for_function("() => document.querySelectorAll('#tb-st-book option').length === 2", timeout=5000)
            pg.fill("#tb-st-text", SAMPLE)
            with pg.expect_response(lambda r: r.url.rstrip("/").endswith("/api/engine/inspect") and r.status == 200):
                pg.click("#tb-st-run")
            pg.wait_for_function(
                "() => { const o = document.getElementById('tb-st-inspect');"
                " return !!o && !!o.querySelector('.tb-st-next-t') && document.querySelectorAll('#tb-st-inspect .tb-st-chk').length === 5; }",
                timeout=15000)
            pg.wait_for_timeout(350)
            ws = pg.evaluate("""() => {
              const keys = Object.keys(sessionStorage).filter(k => k.indexOf('shuge_stella_ws_v1:') === 0);
              let snap = null; try { snap = JSON.parse(sessionStorage.getItem(keys[0]) || 'null'); } catch (e) {}
              return { keys, open: snap && snap.open, cacheKeys: snap && snap.cache ? Object.keys(snap.cache) : [],
                       hasText: snap && !!snap.text, q: snap && snap.q, layer: snap && snap.layer };
            }""")
            ok("现场写入当前标签页 sessionStorage（按 local 用户隔离），快照含 open / 检索 / 缓存 / 草稿",
               len(ws["keys"]) == 1 and ws["keys"][0].endswith(":local") and ws["open"] is True
               and alpha in ws["cacheKeys"] and ws["hasText"] and ws["q"] == "净化" and ws["layer"] == "clean",
               ws)

            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_function("() => !!window.__SHUGE_READY__", timeout=20000)
            pg.wait_for_function(
                """() => {
                  const b = document.getElementById('tb-st-body');
                  const q = document.getElementById('tb-st-q');
                  return document.getElementById('modal').classList.contains('on') && !!b
                    && !b.hasAttribute('data-stella-busy') && !!q && q.value === '净化'
                    && !!document.querySelector('#tb-st-inspect .tb-st-next-t');
                }""", timeout=20000)
            rl = pg.evaluate("""() => ({
              title: (document.querySelector('#tb-st-body .tb-st-title') || {}).textContent || '',
              q: (document.getElementById('tb-st-q') || {}).value || '',
              layer: Array.from(document.querySelectorAll('#tb-st-layer-chips .tb-chip.on')).map(x => x.dataset.layer || ''),
              bf: (document.getElementById('tb-st-book-filter') || {}).value || '',
              sel: (document.getElementById('tb-st-book') || {}).value || '',
              bookOut: (document.getElementById('tb-st-book-out') || {}).textContent || '',
              bookChks: document.querySelectorAll('#tb-st-book-out .tb-st-chk').length,
              bookPrev: document.querySelectorAll('#tb-st-book-out .tb-st-prev').length,
              bookNext: !!document.querySelector('#tb-st-book-out .tb-st-next-t'),
              text: (document.getElementById('tb-st-text') || {}).value || '',
              textChks: document.querySelectorAll('#tb-st-inspect .tb-st-chk').length,
              textNext: !!document.querySelector('#tb-st-inspect .tb-st-next-t'),
              meta: (document.getElementById('tb-st-book-meta') || {}).textContent || '',
              optAlpha: (Array.from(document.querySelectorAll('#tb-st-book option')).find(x => x.textContent.indexOf('阿尔法') >= 0) || {}).textContent || '',
              layers: document.querySelectorAll('.tb-st-layer').length,
              caps: document.querySelectorAll('.tb-st-cap').length
            })""")
            ok("刷新页面自动回到 STELLA（v1.3.0）并完整恢复现场：检索 / 净化舱 / 书单筛选 / 选书 / 书籍体检 / 草稿 / 文本体检 / 缓存",
               "v1.3.0" in rl["title"] and rl["q"] == "净化" and "clean" in rl["layer"]
               and rl["bf"] == "阿尔法" and rl["sel"] == alpha and "《阿尔法" in rl["bookOut"]
               and rl["bookChks"] == 5 and rl["bookPrev"] == 1 and rl["bookNext"]
               and rl["text"] == SAMPLE and rl["textChks"] == 5 and rl["textNext"]
               and "本次已体检 1 本" in rl["meta"] and "· 已体检" in rl["optAlpha"]
               and rl["layers"] == 1 and 1 <= rl["caps"] < 30, rl)

            # 收起后刷新不再自动弹出
            pg.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
            pg.keyboard.press("Escape")
            pg.wait_for_function("() => !document.getElementById('modal').classList.contains('on')", timeout=5000)
            pg.wait_for_timeout(300)
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_function("() => !!window.__SHUGE_READY__", timeout=20000)
            pg.wait_for_timeout(1100)
            ok("收起 STELLA 后再刷新：不再自动弹窗（尊重收起动作），工作现场仍留在本标签页存储里",
               pg.evaluate("() => !document.getElementById('modal').classList.contains('on')"), "")
            pg.keyboard.press("Control+Shift+E")
            _wait_ready_panel(pg)
            ok("收起刷新后按 Ctrl+Shift+E 重新打开：现场仍可恢复（检索 / 选书 / 文本结果）",
               pg.evaluate("() => document.getElementById('tb-st-q').value") == "净化"
               and pg.evaluate("() => document.getElementById('tb-st-book').value") == alpha
               and pg.evaluate("() => document.querySelectorAll('#tb-st-inspect .tb-st-chk').length") == 5, "")

            ok("浏览器全程无外联请求", not outbound, outbound[:5])
            ok("浏览器全程无 JS 报错", not perr, perr[:5])
            browser.close()
    finally:
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


def main():
    tmp = tempfile.mkdtemp(prefix="shuge_v64_")
    try:
        run_unit(tmp)
        run_cli(tmp)
        run_e2e(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("SUMMARY pass=%d fail=%d" % (PASS, len(FAIL)))
    if FAIL:
        print("FAILED:", ", ".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
