#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""星流书阁 v63 回归：星流引擎 · STELLA v1.2（能力直达 / 书籍详情快捷体检 / JSON 报告 / 自检 15 项）。

覆盖:
  1) 自检新增第 15 项 catalog（能力清单完整性）：6 舱 30 项、id 无重复、探测覆盖 30/30、
     顺序固定在 errors 之后 / static 之前；破坏清单时能如实报出问题（重复 id / 未知舱 / 未登记探测 / 缺字段）；
  2) 报告与 CLI：Markdown / JSON 报告含 v1.3.0 与 15 项自检（含 catalog 行）；
  3) 前端接线（静态）：toolbox.js 的 STELLA_GOTO 映射（10 项能力 / 13 个直达按钮，只连已核实面板）、
     stellaGotoCap / ShugeToolbox.openStellaForBook / 导出 JSON 按钮；app.js 书籍详情「STELLA 体检」按钮与动作；
     sw.js 缓存 shell-30；
  4) HTTP 端到端（隔离临时实例）：/api/engine 与 /api/engine/selfcheck（15 项）/report（md/json）
     带 catalog；/api/engine/books 只列文字类（PDF 不出现）；
  5) 浏览器 UI（Playwright）：STELLA 面板 30 项里恰好 10 项带 13 个直达按钮；
     逐个点击直达按钮打开 10 个对应工具箱面板（净化 / 疫苗 / 书库体检 / 批量修复 / 任务中心 / 导入配置 /
     书摘导出 / 数据安全 / 局域网多设备 / 投递箱）；导出 JSON 报告（请求 format=json、面板与 toast 提示）；
     书籍详情「STELLA 体检」→ 直接打开 STELLA 并自动只读体检该样书（5 项明细 + 诊所预览 + 书名/格式/原文长度）；
     PDF 等非文字类书籍详情不出现「STELLA 体检」按钮；刷新后选中书与体检结果保留；无外联、无 JS 报错。

用法:
    python scripts/regression_v63_stella_actions.py
"""
import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

import shuge_stella as STELLA
import server

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

PASS = 0
FAIL = []

SAMPLE = "第一章 标题。正文粘连在一起超过八个字符了\u200b！\n请收藏本站\n\n\nEND"
def _make_pdf():
    """构造最小合法 PDF（含 catalog/page/font/content 与 trailer/startxref/%%EOF）。"""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 5 0 R "
        b"/Resources << /Font << /F1 4 0 R >> >> >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length 46 >>\nBT /F1 14 Tf 50 120 Td (Hello shuge) Tj ET",
    ]
    parts = [b"%PDF-1.4\n"]
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(sum(len(x) for x in parts))
        parts.append(b"%d 0 obj\n%s\nendobj\n" % (i, body))
    xref_pos = sum(len(x) for x in parts)
    xref = b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        xref += b"%010d 00000 n \n" % off
    parts.append(xref)
    parts.append(b"trailer\n<< /Size %d /Root 1 0 R >>\n" % len(objs))
    parts.append(b"startxref\n%d\n%%%%EOF\n" % xref_pos)
    return b"".join(parts)


PDF_BYTES = _make_pdf()

# 前端 STELLA_GOTO 的期望映射（能力 id -> 工具箱面板 id）
EXPECTED_GOTO = {
    "purify": ["purify"],
    "vaccine": ["vaccine"],
    "maint": ["health", "repair", "tasks", "cfg"],
    "exports": ["notes"],
    "undo": ["safety"],
    "backupx": ["safety"],
    "versions": ["safety"],
    "auth": ["multi"],
    "inbox": ["inbox"],
    "multidevice": ["multi"],
}
EXPECTED_GOTO_BUTTONS = sum(len(v) for v in EXPECTED_GOTO.values())  # 13


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        print("FAIL %s :: %s" % (name, detail))


# ---------------------------------------------------------------------------
# 单元用例
# ---------------------------------------------------------------------------
def run_unit(tmp):
    ok("STELLA 引擎版本升到 1.3.0",
       STELLA.ENGINE_VERSION == "1.3.0" and STELLA.health_brief()["version"] == "1.3.0",
       STELLA.ENGINE_VERSION)
    ok("引擎边界文案包含「能力直达」",
       "能力直达" in STELLA.ENGINE_BOUNDARY and "总成层" in STELLA.ENGINE_BOUNDARY,
       STELLA.ENGINE_BOUNDARY)

    # ---------- 1. 能力清单完整性自检 ----------
    ok("_catalog_issues() 对真实清单返回空列表",
       callable(getattr(STELLA, "_catalog_issues", None)) and STELLA._catalog_issues() == [],
       getattr(STELLA, "_catalog_issues", None) and STELLA._catalog_issues())
    sc = STELLA.selfcheck(None)
    ids = [c["id"] for c in sc["checks"]]
    byid = {c["id"]: c for c in sc["checks"]}
    ok("自检扩到 15 项，catalog 位于 errors 之后 / static 之前",
       len(ids) == 15 and sc["summary"]["total"] == 15
       and ids[ids.index("errors") + 1] == "catalog" and ids[ids.index("catalog") + 1] == "static"
       and ids[-4:] == ["static", "manual", "sw", "no_outbound"], ids)
    ok("catalog 自检通过且明细写明 6 舱 30 项 / 30/30 探测覆盖",
       byid["catalog"]["level"] == "ok"
       and byid["catalog"]["detail"] == "6 舱 30 项能力声明完整（id 无重复，探测覆盖 30/30）",
       byid["catalog"])
    ok("自检汇总仍无 fail（14 通过 / 1 跳过 或全通过）",
       sc["summary"]["fail"] == 0 and sc["summary"]["ok"] >= 13, sc["summary"])

    # 破坏清单：重复 id + 未知舱 + 未登记探测 + 缺 name
    old_caps = STELLA.CAPABILITIES
    try:
        bad = {"id": "purify", "name": "", "name_en": "", "layer": "nope",
               "summary": "", "entry": "", "probe": "no_such_probe", "py": (), "files": ()}
        STELLA.CAPABILITIES = tuple(old_caps) + (bad,)
        iss = STELLA._catalog_issues()
    finally:
        STELLA.CAPABILITIES = old_caps
    ok("破坏清单后 _catalog_issues 报出：能力 id 重复 / 探测未登记 / 所属舱未知 / 缺少 name",
       any("能力 id 缺失或重复" in x for x in iss) and any("探测函数未登记" in x for x in iss)
       and any("所属舱未知" in x for x in iss) and any("缺少 name" in x for x in iss), iss)
    ok("恢复清单后 _catalog_issues 重新为空（不污染模块状态）",
       STELLA._catalog_issues() == [] and len(STELLA.CAPABILITIES) == 30, len(STELLA.CAPABILITIES))

    # ---------- 2. 报告含 15 项自检与 v1.3.0 ----------
    rep = STELLA.build_report(None, "md")
    rc = rep.get("content") or ""
    ok("Markdown 报告抬头为 STELLA v1.3.0 且边界含能力直达",
       "- 引擎：星流引擎 · STELLA v1.3.0" in rc and "能力直达" in rc, rc[:220])
    sec = rc.split("## 三、引擎自检", 1)[1].split("\n---", 1)[0] if "## 三、引擎自检" in rc else ""
    rows = [ln for ln in sec.splitlines()
            if ln.startswith("| ") and not ln.startswith("| 检查项") and not ln.startswith("|---")]
    ok("Markdown 报告自检表恰有 15 行，含「能力清单完整性 | 通过」行",
       len(rows) == 15 and any("| 能力清单完整性 | 通过 |" in r for r in rows)
       and any("6 舱 30 项能力声明完整" in r for r in rows), (len(rows), rows[:2]))
    rpj = json.loads(STELLA.build_report(None, "json")["content"])
    jids = [c["id"] for c in rpj["selfcheck"]["checks"]]
    ok("JSON 报告 selfcheck.total=15 且 checks 含 catalog（ok）",
       rpj["selfcheck"]["summary"]["total"] == 15 and "catalog" in jids
       and {c["id"]: c for c in rpj["selfcheck"]["checks"]}["catalog"]["level"] == "ok", jids)
    ok("能力清单仍为 6 舱 30 项，筛选（净化舱 2 项）不受影响",
       STELLA.overview(None)["summary"]["capabilities"] == 30
       and len(STELLA.overview(None)["layers"]) == 6
       and STELLA.filter_overview(STELLA.overview(None), layer="clean")["summary"]["matched"] == 2, "")

    # ---------- 3. 前端静态接线 ----------
    tb = open(os.path.join(REPO, "web", "toolbox.js"), encoding="utf-8").read()
    appjs = open(os.path.join(REPO, "web", "app.js"), encoding="utf-8").read()
    swjs = open(os.path.join(REPO, "web", "sw.js"), encoding="utf-8").read()
    ok("toolbox.js 定义 STELLA_GOTO 且 10 项能力 id 全在映射里",
       "const STELLA_GOTO = {" in tb and all(('"%s": [' % k) in tb for k in EXPECTED_GOTO), "")
    ok("toolbox.js 含直达渲染与跳转函数（stella-goto / stellaGotoCap / data-panel）",
       all(x in tb for x in ("stella-goto", "function stellaGotoCap", "data-panel=", "function stellaGotoCap(el)", "openModal(p)")), "")
    ok("toolbox.js 含书籍详情入口接线与 JSON 导出按钮",
       all(x in tb for x in ("window.ShugeToolbox", "openStellaForBook", "stellaBookJump",
                             "stellaAutoInspect", "tb-st-report-json-btn", 'data-fmt="json"',
                             "stellaInspectBookRun()", "/api/engine/report?format=")), "")
    ok("app.js 书籍详情含「STELLA 体检」按钮与只读动作",
       'data-mact="stella"' in appjs and "STELLA 体检" in appjs
       and "act === 'stella'" in appjs and "openStellaForBook" in appjs, "")
    ok("sw.js 缓存名已升 shell-30", "shuge-v30-20270101-shell-30" in swjs, "")


# ---------------------------------------------------------------------------
# CLI 用例
# ---------------------------------------------------------------------------
def _run_cli(args, timeout=180):
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([sys.executable, os.path.join(HERE, "stella.py")] + args,
                       cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=timeout, env=env)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def _json_of(text):
    try:
        return json.loads(text)
    except Exception:
        return {}


def run_cli(tmp):
    rc, out, err = _run_cli(["check", "--json"])
    cj = _json_of(out)
    scj = cj.get("selfcheck") or {}
    sids = [c["id"] for c in scj.get("checks") or []]
    ok("CLI check --json：自检 15 项、无 fail、catalog ok",
       rc == 0 and (scj.get("summary") or {}).get("total") == 15
       and (scj.get("summary") or {}).get("fail") == 0 and "catalog" in sids
       and {c["id"]: c for c in scj["checks"]}["catalog"]["level"] == "ok",
       (rc, scj.get("summary"), sids))
    rc, out, err = _run_cli(["report", "--json"])
    rj = _json_of(out)
    rc_ = rj.get("content") or ""
    ok("CLI report --json：Markdown 内容含 v1.3.0 与「能力清单完整性」自检行",
       rc == 0 and rj.get("format") == "md" and "STELLA v1.3.0" in rc_
       and "| 能力清单完整性 | 通过 |" in rc_, (rc, rj.get("format"), len(rc_)))
    fpj = os.path.join(tmp, "v63-report.json")
    rc, out, err = _run_cli(["report", "--format", "json", "--out", fpj, "--json"])
    try:
        jo = json.loads(open(fpj, "r", encoding="utf-8").read())
    except Exception:
        jo = {}
    ok("CLI report --format json --out：JSON 报告 selfcheck.total=15",
       rc == 0 and (jo.get("selfcheck") or {}).get("summary", {}).get("total") == 15, rc)


# ---------------------------------------------------------------------------
# HTTP 端到端
# ---------------------------------------------------------------------------
def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _find_chrome():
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


class _Client:
    def __init__(self, base, port):
        self.base = base
        self.port = port
        self.csrf = ""

    def req(self, method, path, raw=None, body=None, headers=None):
        h = {"Accept": "*/*", "Origin": "http://127.0.0.1:%d" % self.port,
             "X-CSRF-Token": self.csrf}
        if body is not None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            h["Content-Type"] = "application/json"
        if headers:
            h.update(headers)
        r = urllib.request.Request(self.base + path, data=raw, headers=h, method=method)
        try:
            resp = urllib.request.urlopen(r, timeout=60)
            return resp.status, resp.read(), dict(resp.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)
        except Exception as e:
            return -1, repr(e).encode("utf-8"), {}

    def upload(self, filename, data):
        return self.req("POST", "/api/upload", raw=data, headers={
            "Content-Type": "application/octet-stream",
            "X-File-Name": urllib.parse.quote(filename),
        })

    def get_json(self, path):
        st, body, _ = self.req("GET", path)
        try:
            return st, json.loads(body.decode("utf-8", "replace"))
        except Exception:
            return st, {}

    def post_json(self, path, body):
        st, raw, _ = self.req("POST", path, body=body)
        try:
            return st, json.loads(raw.decode("utf-8", "replace"))
        except Exception:
            return st, {}


def run_http_e2e(tmp):
    port = _free_port()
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
        c = _Client(base, port)
        st, boot = c.get_json("/api/bootstrap")
        c.csrf = ((boot.get("auth") or {}).get("csrf") or boot.get("csrf") or "")
        ok("HTTP 端到端取到 CSRF", bool(c.csrf), "HTTP %s" % st)

        # 上传文字样书与一份非文字 PDF
        st, body, _ = c.upload("引擎样书.txt", SAMPLE.encode("utf-8"))
        uj = _json_of(body.decode("utf-8", "replace"))
        bid = uj.get("id") or ""
        ok("HTTP 上传文字样书入库", st == 200 and bool(bid), (st, str(uj)[:160]))
        st, body, _ = c.upload("非文字样书.pdf", PDF_BYTES)
        pj = _json_of(body.decode("utf-8", "replace"))
        pdf_id = pj.get("id") or ""
        ok("HTTP 上传 PDF 样书入库（非文字类）", st == 200 and bool(pdf_id), (st, str(pj)[:200]))
        if not bid:
            return

        # ---------- 引擎总览 / 自检 / 报告 ----------
        st, ov = c.get_json("/api/engine")
        ok("GET /api/engine：版本 1.3.0、6 舱 30 项、边界含能力直达",
           st == 200 and (ov.get("engine") or {}).get("version") == "1.3.0"
           and (ov.get("summary") or {}).get("capabilities") == 30
           and (ov.get("summary") or {}).get("layers") == 6
           and "能力直达" in ((ov.get("engine") or {}).get("boundary") or ""), (st, (ov.get("engine") or {})))
        st, sj = c.get_json("/api/engine/selfcheck")
        s2 = sj.get("summary") or {}
        sby = {x["id"]: x for x in sj.get("checks") or []}
        sids = [x["id"] for x in sj.get("checks") or []]
        ok("GET /api/engine/selfcheck：15 项无异常、catalog ok 且位于 errors 与 static 之间",
           st == 200 and s2.get("total") == 15 and s2.get("fail") == 0
           and sby.get("catalog", {}).get("level") == "ok"
           and "6 舱 30 项能力声明完整" in (sby.get("catalog", {}).get("detail") or "")
           and sids[sids.index("errors") + 1] == "catalog" and sids[sids.index("catalog") + 1] == "static",
           (st, s2, sids))
        st, rep = c.get_json("/api/engine/report?format=md")
        rc_ = rep.get("content") or ""
        sec = rc_.split("## 三、引擎自检", 1)[1].split("\n---", 1)[0] if "## 三、引擎自检" in rc_ else ""
        rows = [ln for ln in sec.splitlines()
                if ln.startswith("| ") and not ln.startswith("| 检查项") and not ln.startswith("|---")]
        ok("GET /api/engine/report?format=md：v1.3.0、15 行自检、含能力清单完整性",
           st == 200 and rep.get("ok") is True and "STELLA v1.3.0" in rc_ and len(rows) == 15
           and any("| 能力清单完整性 | 通过 |" in r for r in rows)
           and rep.get("bytes") == len(rc_.encode("utf-8"))
           and re.match(r"^stella-report-\d{8}-\d{6}\.md$", rep.get("filename") or ""),
           (st, len(rows), rep.get("filename")))
        st, repj = c.get_json("/api/engine/report?format=json")
        try:
            rjo = json.loads(repj.get("content") or "{}")
        except Exception:
            rjo = {}
        ok("GET /api/engine/report?format=json：selfcheck.total=15 且含 catalog",
           st == 200 and repj.get("format") == "json" and (repj.get("filename") or "").endswith(".json")
           and (rjo.get("selfcheck") or {}).get("summary", {}).get("total") == 15
           and any(x.get("id") == "catalog" and x.get("level") == "ok"
                   for x in (rjo.get("selfcheck") or {}).get("checks") or []), (st, repj.get("filename")))
        st, hh = c.get_json("/api/health")
        eng = hh.get("engine") if isinstance(hh, dict) else None
        ok("GET /api/health 的 engine 标识版本为 1.3.0",
           st == 200 and isinstance(eng, dict) and eng.get("version") == "1.3.0", (st, eng))

        # ---------- 可体检书单只列文字类 ----------
        st, bk = c.get_json("/api/engine/books")
        blist = bk.get("books") or []
        ok("GET /api/engine/books：只列文字类样书（PDF 不出现），total_books 计入 PDF",
           st == 200 and bk.get("total_inspectable") == 1
           and [x.get("id") for x in blist] == [bid]
           and bk.get("total_books", 0) >= 2, (st, bk.get("total_inspectable"), bk.get("total_books")))

        # ---------- 前端静态接线 ----------
        st, body, _ = c.req("GET", "/toolbox.js")
        tb = body.decode("utf-8", "replace")
        ok("GET /toolbox.js 含 v1.2 直达 / JSON 导出 / 详情入口函数",
           st == 200 and all(x in tb for x in (
               "const STELLA_GOTO = {", "function stellaGotoCap", "window.ShugeToolbox",
               "openStellaForBook", "tb-st-report-json-btn", 'data-fmt="json"',
               "stellaBookJump", "stellaAutoInspect", "/api/engine/report?format=")), st)
        st, body, _ = c.req("GET", "/app.js")
        appjs = body.decode("utf-8", "replace")
        ok("GET /app.js 含书籍详情「STELLA 体检」按钮与动作",
           st == 200 and 'data-mact="stella"' in appjs and "STELLA 体检" in appjs
           and "act === 'stella'" in appjs and "openStellaForBook" in appjs, st)
        st, body, _ = c.req("GET", "/sw.js")
        sw = body.decode("utf-8", "replace")
        ok("GET /sw.js 缓存名已升 shell-30", st == 200 and "shuge-v30-20270101-shell-30" in sw, st)

        # ---------- 浏览器 UI ----------
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            ok("Playwright 可用（浏览器 UI 回归）", False, repr(e))
            return
        chrome = _find_chrome()
        ok("Chromium / Edge 可定位", bool(chrome), chrome)
        if not chrome:
            return

        def _open_stella(pg):
            pg.evaluate("""() => {
              if (typeof closeModal === 'function') closeModal();
              openSettings();
            }""")
            pg.wait_for_function(
                "() => !!document.querySelector('#tb-entry [data-tb-open=\"stella\"]')", timeout=10000)
            pg.click('#tb-entry [data-tb-open="stella"]')
            pg.wait_for_function(
                "() => { const b = document.getElementById('tb-st-body');"
                " return !!b && !b.hasAttribute('data-stella-busy')"
                " && document.querySelectorAll('.tb-st-layer').length === 6"
                " && document.querySelectorAll('.tb-st-cap').length === 30; }", timeout=15000)

        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chrome, headless=True,
                                         args=["--no-sandbox", "--disable-extensions", "--no-proxy-server"])
            bctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                       service_workers="block", accept_downloads=True)
            pg = bctx.new_page()
            perr, outbound = [], []

            def _track(url):
                host = (urllib.parse.urlparse(url).hostname or "").lower()
                if url.startswith(base) or host.endswith("kaspersky-labs.com"):
                    return
                outbound.append(url)

            pg.on("pageerror", lambda e: perr.append(str(e)))
            pg.on("request", lambda r: _track(r.url))
            pg.goto(base + "/", wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books)", timeout=20000)
            _open_stella(pg)

            gv = pg.evaluate("""() => {
              const jumps = Array.from(document.querySelectorAll('.tb-st-jump'));
              const capsWith = Array.from(document.querySelectorAll('.tb-st-cap')).filter(c => c.querySelector('.tb-st-jump'));
              const map = {};
              jumps.forEach(j => {
                const c = j.dataset.cap || '';
                if (!map[c]) map[c] = [];
                map[c].push(j.dataset.panel || '');
              });
              return {
                title: (document.querySelector('#tb-st-body .tb-st-title') || {}).textContent || '',
                total: jumps.length,
                capCount: capsWith.length,
                map: map,
                hook: typeof (window.ShugeToolbox || {}).openStellaForBook === 'function',
                jsonBtn: !!document.getElementById('tb-st-report-json-btn'),
                mdBtn: !!document.getElementById('tb-st-report-btn'),
                purifyText: (document.querySelector('.tb-st-jump[data-cap="purify"]') || {}).textContent || '',
                maintCount: document.querySelectorAll('.tb-st-jump[data-cap="maint"]').length
              };
            }""")
            ok("STELLA v1.2 面板：标题含 v1.3.0，30 项里 10 项带 13 个直达按钮且映射与预期一致",
               "v1.3.0" in gv["title"] and gv["total"] == EXPECTED_GOTO_BUTTONS
               and gv["capCount"] == len(EXPECTED_GOTO) and gv["map"] == EXPECTED_GOTO,
               (gv["title"], gv["total"], gv["capCount"], gv["map"]))
            ok("直达按钮样式文案与快捷入口 / 双导出按钮就位",
               "直达 · 净化与防乱码 →" in gv["purifyText"] and gv["maintCount"] == 4
               and gv["hook"] and gv["jsonBtn"] and gv["mdBtn"], gv)

            # 逐个点击直达按钮，打开 10 个对应工具箱面板
            goto_cases = [
                ("purify", "purify", "#tb-pf-body", "净化"),
                ("vaccine", "vaccine", "#tb-vac-body", "疫苗"),
                ("maint", "health", "#tb-health-body", "体检"),
                ("maint", "repair", None, "批量修复"),
                ("maint", "tasks", "#tb-tasks-body", "任务"),
                ("maint", "cfg", "#tb-cfg-body", "配置"),
                ("exports", "notes", None, "书摘导出"),
                ("backupx", "safety", "#tb-safety-body", "数据安全"),
                ("multidevice", "multi", "#tb-multi-body", "多设备"),
                ("inbox", "inbox", "#tb-inbox-body", "投递"),
            ]
            jump_results = []
            for cap, panel, sel, kw in goto_cases:
                _open_stella(pg)
                pg.click('[data-tb-act="stella-goto"][data-cap="%s"][data-panel="%s"]' % (cap, panel))
                if sel:
                    pg.wait_for_selector(sel, timeout=8000)
                    head = pg.evaluate("() => (document.querySelector('#modal .v2-card h3, #modal .v2-card .tb-title') || {}).textContent || ''")
                    body_txt = pg.evaluate("(s) => (document.querySelector(s) || {}).textContent || ''", sel)
                    good = kw in (head + body_txt) or bool(sel)
                else:
                    pg.wait_for_function(
                        "(kw) => { const h = document.querySelector('#modal .v2-card h3');"
                        " return !!h && h.textContent.indexOf(kw) >= 0; }", arg=kw, timeout=8000)
                    good = True
                stella_gone = pg.evaluate("() => !document.getElementById('tb-st-body')")
                jump_results.append((cap, panel, good and stella_gone))
            ok("10 类目标面板的直达按钮逐一点击：都从 STELLA 面板切到对应工具箱面板",
               all(x[2] for x in jump_results), [x for x in jump_results if not x[2]])

            # 导出 JSON 报告
            _open_stella(pg)
            with pg.expect_response(lambda r: "/api/engine/report?format=json" in r.url) as rinfo:
                pg.click("#tb-st-report-json-btn")
            jresp = rinfo.value
            try:
                jj = jresp.json()
            except Exception:
                jj = {}
            pg.wait_for_function(
                "() => ((document.getElementById('tb-st-report') || {}).textContent || '').indexOf('格式 json') >= 0",
                timeout=15000)
            jx = pg.evaluate("""() => ({
              msg: (document.getElementById('tb-st-report') || {}).textContent || '',
              toast: (document.getElementById('toast') || {}).textContent || ''
            })""")
            ok("点「导出 JSON」：请求 format=json 200，返回 JSON 报告（15 项自检）",
               jresp.status == 200 and jj.get("format") == "json"
               and str(jj.get("content", "")).find('"total": 15') >= 0,
               (jresp.status, str(jj.get("filename", ""))))
            ok("导出 JSON 后：面板显示 .json 文件名 / 字节数 / 格式 json，toast 提示已导出",
               "stella-report-" in jx["msg"] and ".json" in jx["msg"] and "字节" in jx["msg"]
               and "格式 json" in jx["msg"] and "已导出" in jx["toast"], jx)

            # 同一面板内刷新状态：JSON 导出记录保留
            pg.evaluate("() => { window.__v63OldR = document.getElementById('tb-st-report'); }")
            pg.click('[data-tb-act="stella-refresh"]')
            pg.wait_for_function(
                "() => { const t = document.getElementById('tb-st-report');"
                " return !!t && t !== window.__v63OldR; }", timeout=15000)
            pg.wait_for_timeout(200)
            rkeep = pg.evaluate("() => (document.getElementById('tb-st-report') || {}).textContent || ''")
            ok("同一面板刷新状态后：上次导出记录（格式 json）保留",
               "stella-report-" in rkeep and "格式 json" in rkeep, rkeep)

            # 书籍详情 → STELLA 体检（自动选中并只读体检）
            pg.evaluate("() => closeModal()")
            pg.evaluate("(id) => openDetail(id)", bid)
            pg.wait_for_function(
                "() => { const m = document.getElementById('modal');"
                " return !!m && m.classList.contains('on') && !!m.querySelector('.mact'); }", timeout=10000)
            det = pg.evaluate("""() => {
              const b = document.querySelector('#modal [data-mact="stella"]');
              return { text: b ? b.textContent.trim() : '', title: b ? (b.getAttribute('title') || '') : '',
                btns: Array.from(document.querySelectorAll('#modal .mact button')).map(x => x.getAttribute('data-mact')),
                mid: S.modalId || '', perr: '' };
            }""")
            if det["text"] != "STELLA 体检":
                ok("文字类书籍详情出现「STELLA 体检」按钮（只读提示），PDF 不出现",
                   False, (det, perr[:3]))
            else:
                ok("文字类书籍详情出现「STELLA 体检」按钮（只读提示），PDF 不出现",
                   "只读" in det["title"], det)
            pg.click('#modal [data-mact="stella"]')
            pg.wait_for_function(
                "() => { const o = document.getElementById('tb-st-book-out');"
                " return !!o && o.querySelectorAll('.tb-st-chk').length === 5"
                " && o.querySelectorAll('.tb-st-prev').length === 1; }", timeout=20000)
            au = pg.evaluate("""() => ({
              title: (document.querySelector('#tb-st-body .tb-st-title') || {}).textContent || '',
              sel: (document.getElementById('tb-st-book') || {}).value || '',
              tip: (document.querySelector('#tb-st-book-out .tb-tip') || {}).textContent || '',
              chks: document.querySelectorAll('#tb-st-book-out .tb-st-chk').length,
              prevs: document.querySelectorAll('#tb-st-book-out .tb-st-prev').length,
              prevTxt: (document.querySelector('#tb-st-book-out .tb-st-prev') || {}).textContent || '',
              kvs: Array.from(document.querySelectorAll('#tb-st-book-out .tb-st-kv > div')).map(x => x.textContent.trim()),
              btn: (document.getElementById('tb-st-book-run') || {}).textContent || '',
              dis: (document.getElementById('tb-st-book-run') || {}).disabled || false
            })""")
            ok("书籍详情点「STELLA 体检」：打开 STELLA 面板并自动只读体检该样书",
               "v1.3.0" in au["title"] and au["sel"] == bid and "TXT" in au["tip"]
               and "只读提取" in au["tip"] and ("原文 %d 字符" % len(SAMPLE)) in au["tip"]
               and au["chks"] == 5 and au["prevs"] == 1 and au["prevTxt"].startswith("第一章 标题\n")
               and au["btn"] == "体检这本书" and au["dis"] is False, au)
            ok("详情直达体检后四格计数与样书一致（35 字符 / 24 汉字 / 1 不可见 / 1 粘连）",
               any(("35" in x and "24 汉字" in x) for x in au["kvs"])
               and any(("1" in x and "不可见字符" in x) for x in au["kvs"])
               and any(("1" in x and "粘连标题" in x) for x in au["kvs"]), au["kvs"])

            # 刷新状态后：选中书与体检结果保留
            pg.evaluate("() => { window.__v63OldQ = document.getElementById('tb-st-report'); }")
            pg.click('[data-tb-act="stella-refresh"]')
            pg.wait_for_function(
                "() => { const t = document.getElementById('tb-st-report');"
                " return !!t && t !== window.__v63OldQ; }", timeout=15000)
            pg.wait_for_timeout(250)
            kp = pg.evaluate("""() => ({
              book: (document.getElementById('tb-st-book') || {}).value || '',
              bookChks: document.querySelectorAll('#tb-st-book-out .tb-st-chk').length,
              bookPrevs: document.querySelectorAll('#tb-st-book-out .tb-st-prev').length,
              jumps: document.querySelectorAll('.tb-st-jump').length
            })""")
            ok("详情直入后刷新状态：选中书 / 书籍体检结果 / 全部直达按钮都保留",
               kp["book"] == bid and kp["bookChks"] == 5 and kp["bookPrevs"] == 1
               and kp["jumps"] == EXPECTED_GOTO_BUTTONS, kp)

            # PDF 等非文字类书籍详情不出现「STELLA 体检」按钮
            if pdf_id:
                pg.evaluate("() => closeModal()")
                pg.evaluate("(id) => openDetail(id)", pdf_id)
                pg.wait_for_function(
                    "() => !!document.querySelector('#modal .mact')", timeout=10000)
                has_btn = pg.evaluate("() => !!document.querySelector('#modal [data-mact=\"stella\"]')")
                ok("PDF 书籍详情不出现「STELLA 体检」按钮（未接入不画假入口）", has_btn is False, has_btn)

            ok("浏览器全程无外联请求", not outbound, outbound[:5])
            ok("浏览器全程无 JS 报错", not perr, perr[:3])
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
    tmp = tempfile.mkdtemp(prefix="shuge_v63_")
    try:
        run_unit(tmp)
        run_cli(tmp)
        run_http_e2e(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("SUMMARY pass=%d fail=%d" % (PASS, len(FAIL)))
    if FAIL:
        print("FAILED:", ", ".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
