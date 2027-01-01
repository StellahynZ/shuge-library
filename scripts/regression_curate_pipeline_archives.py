#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归：压缩包页面读取真实归档列表 + 入库整理选择书库目录时给出具体提示。"""
import os, sys, json, time, tempfile, subprocess, urllib.request, urllib.error, zipfile, signal, shutil

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
PORT = 18883
TMP = tempfile.mkdtemp(prefix="shuge_curate_fix_")
LIB = os.path.join(TMP, "lib"); DATA = os.path.join(TMP, "data")
os.makedirs(LIB); os.makedirs(DATA)
PROC = None
FAIL = []

def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " :: %s" % (detail,)))
    if not cond: FAIL.append(name)

def req(method, path, body=None, csrf=""):
    headers = {"Content-Type": "application/json", "X-CSRF-Token": csrf}
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    r = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path), data=data, headers=headers, method=method)
    try:
        resp = urllib.request.urlopen(r, timeout=20)
        return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")

try:
    for i in range(4):
        with zipfile.ZipFile(os.path.join(LIB, "合集%d.zip" % (i + 1)), "w") as z:
            z.writestr("第%d本/第一章.txt" % (i + 1), "第一章\n内容。\n")
    for i in range(3):
        with open(os.path.join(LIB, "普通%d.txt" % i), "w", encoding="utf-8") as f:
            f.write("第一章\n正文。\n")
    cfg = {"library_dir": LIB, "port": PORT, "share_mode": False, "fulltext": False, "auto_backup_daily": False}
    with open(os.path.join(DATA, "config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False)
    log = open(os.path.join(TMP, "log.txt"), "w")
    PROC = subprocess.Popen([sys.executable, "server.py", "--port", str(PORT), "--library", LIB,
                             "--data-dir", DATA, "--config", os.path.join(DATA, "config.json"), "--no-browser"],
                            cwd=REPO, stdout=log, stderr=subprocess.STDOUT, preexec_fn=os.setsid)
    for _ in range(100):
        try:
            if urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % PORT, timeout=2).status < 500: break
        except Exception: time.sleep(0.3)
    st, raw = req("GET", "/api/books?kind=archive&view=shelf&limit=500&offset=0&sort=added&slim=1")
    d = json.loads(raw) if raw else {}
    ok("归档接口返回 4 个压缩包", st == 200 and len(d.get("items", [])) == 4, (st, len(d.get("items", []))))
    st, raw = req("GET", "/api/bootstrap")
    csrf = (json.loads(raw).get("auth") or {}).get("csrf", "")
    st, raw = req("POST", "/api/pipeline/preview", {"dir": LIB, "options": {}}, csrf)
    j = json.loads(raw) if raw else {}
    ok("入库整理选择书库本身时拒绝", st == 400, (st, raw[:120]))
    ok("错误提示具体指出不能选择书库文件夹", "不能选择当前书库文件夹本身" in (j.get("message") or ""), j.get("message"))
    ok("不再退化成通用校验文案", "填写的内容不符合要求" not in (j.get("message") or ""), j.get("message"))
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path="/usr/local/bin/chromium", headless=True,
                                   args=["--no-sandbox", "--disable-dev-shm-usage"])
            pg = b.new_page(viewport={"width": 1440, "height": 900})
            perr = []; pg.on("pageerror", lambda e: perr.append(str(e)))
            pg.goto("http://127.0.0.1:%d/" % PORT, wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && S.books.length > 0", timeout=20000)
            pg.wait_for_timeout(400)
            pg.click('.nav-item[data-nav="archives"]')
            pg.wait_for_selector(".arc", timeout=6000)
            ok("压缩包页面展示 4 个压缩包", pg.locator(".arc").count() == 4, pg.locator(".arc").count())
            ok("压缩包页面不再显示空状态", pg.locator("#view .empty").count() == 0, "")
            ok("压缩包页面提供直接上传入口", pg.locator('[data-act="arc-upload"]').count() == 1, pg.locator('[data-act="arc-upload"]').count())
            pg.click('.nav-item[data-nav="curate"]')
            pg.wait_for_selector('[data-ctab="pipeline"]', timeout=6000)
            pg.click('[data-ctab="pipeline"]')
            pg.wait_for_selector('#pipe-dir', timeout=5000)
            pg.fill('#pipe-dir', LIB)
            pg.click('[data-act="pipe-preview"]')
            pg.wait_for_timeout(500)
            box = pg.locator('#pipe-result').inner_text()
            ok("前端预检直接拦截书库目录并说明原因", "不能选择当前书库文件夹本身" in box, box[:120])
            ok("页面无 JS 报错", not perr, perr[:2])
            b.close()
    except Exception as e:
        ok("Playwright 压缩包页面检查", False, repr(e))
finally:
    if PROC:
        try: os.killpg(os.getpgid(PROC.pid), signal.SIGTERM); PROC.wait(timeout=5)
        except Exception: pass
    shutil.rmtree(TMP, ignore_errors=True)
print("\n==== 结果: %d 项失败 ====" % len(FAIL))
sys.exit(1 if FAIL else 0)
