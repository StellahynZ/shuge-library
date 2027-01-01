#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归：作者水密舱（按作者归档预览/应用/撤销，保留 ID/进度；未知作者；同名避让；UI 预览）。"""
import os, sys, json, time, tempfile, subprocess, urllib.request, urllib.error, signal, shutil, sqlite3

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
PORT = 18889
TMP = tempfile.mkdtemp(prefix="shuge_authors_org_")
LIB = os.path.join(TMP, "lib"); DATA = os.path.join(TMP, "data")
PROC = None; FAIL = []

def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " :: %s" % (detail,)))
    if not cond: FAIL.append(name)

def jget(url):
    return json.loads(urllib.request.urlopen(url, timeout=20).read().decode("utf-8", "replace"))

try:
    os.makedirs(LIB); os.makedirs(DATA)
    for fn, text in (("三体.txt", "第一章 三体\n正文。\n"), ("球状闪电.txt", "第一章 球闪\n正文。\n"),
                     ("未知书.txt", "第一章 未知\n正文。\n"), ("root2.txt", "root2 content\n")):
        with open(os.path.join(LIB, fn), "w", encoding="utf-8") as f: f.write(text)
    # 制造目标同名冲突：已存在 作者/刘慈欣/root2.txt
    os.makedirs(os.path.join(LIB, "作者", "刘慈欣"))
    with open(os.path.join(LIB, "作者", "刘慈欣", "root2.txt"), "w", encoding="utf-8") as f: f.write("existing target content\n")
    cfg = {"library_dir": LIB, "port": PORT, "share_mode": False, "fulltext": False, "auto_backup_daily": False}
    with open(os.path.join(DATA, "config.json"), "w", encoding="utf-8") as f: json.dump(cfg, f, ensure_ascii=False)
    log = open(os.path.join(TMP, "log.txt"), "w")
    PROC = subprocess.Popen([sys.executable, "server.py", "--port", str(PORT), "--library", LIB,
                             "--data-dir", DATA, "--config", os.path.join(DATA, "config.json"), "--no-browser"],
                            cwd=REPO, stdout=log, stderr=subprocess.STDOUT, preexec_fn=os.setsid)
    base = "http://127.0.0.1:%d" % PORT
    for _ in range(120):
        try:
            if urllib.request.urlopen(base + "/api/ping", timeout=2).status < 500: break
        except Exception: time.sleep(0.3)
    # 等待扫描入库
    items = []
    for _ in range(80):
        try:
            j = jget(base + "/api/books?limit=100&slim=1"); items = j.get("items", [])
            if len(items) >= 4: break
        except Exception: pass
        time.sleep(0.25)
    ok("测试书已入库", len(items) >= 4, [x.get("name") for x in items])
    # 直接设置作者元数据（模拟已有元数据）
    con = sqlite3.connect(os.path.join(DATA, "library.db"), timeout=10)
    con.execute("UPDATE books SET author=? WHERE name=?", ("刘慈欣", "三体.txt"))
    con.execute("UPDATE books SET author=? WHERE name=?", ("刘慈欣", "球状闪电.txt"))
    con.execute("UPDATE books SET author=? WHERE name=?", ("刘慈欣", "root2.txt"))
    con.execute("UPDATE books SET author=? WHERE name=?", ("", "未知书.txt"))
    con.commit(); con.close()
    # 设置阅读进度（验证归档后按书籍 ID 仍能读到）
    st = jget(base + "/api/bootstrap"); csrf = st["auth"]["csrf"]
    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body, ensure_ascii=False).encode(),
                                     headers={"Content-Type": "application/json", "X-CSRF-Token": csrf}, method="POST")
        try:
            r = urllib.request.urlopen(req, timeout=30); return r.status, json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode())
    bid_santi = [x for x in items if x["name"] == "三体.txt"][0]["id"]
    code, _ = post("/api/book/%s/progress" % bid_santi, {"chapter": 0, "pct": 42.0, "seconds": 3})
    ok("归档前写入阅读进度", code == 200, code)
    code, r = post("/api/authors_org/preview", {})
    ok("作者归档预览成功", code == 200 and r.get("ok"), r.get("error"))
    s = r.get("summary") or {}
    ok("统计作者舱与待移动数量", s.get("authors_total") == 2 and s.get("to_move") == 4, s)
    dsts = {x["name"]: x["dst_rel"] for x in r.get("items", [])}
    ok("刘慈欣的书目标在 作者/刘慈欣/", dsts.get("三体.txt") == "作者/刘慈欣/三体.txt" and dsts.get("球状闪电.txt") == "作者/刘慈欣/球状闪电.txt", dsts)
    ok("空白作者归入 未知作者/", dsts.get("未知书.txt") == "作者/未知作者/未知书.txt", dsts)
    ok("目标同名冲突自动避让为 (2)", dsts.get("root2.txt") == "作者/刘慈欣/root2 (2).txt", dsts)
    code, a = post("/api/authors_org/apply", {"preview_id": r["preview_id"]})
    ok("应用按作者归档成功", code == 200 and a.get("ok") and a.get("moved") == 4, a)
    ok("文件已移动到作者子文件夹", os.path.isfile(os.path.join(LIB, "作者", "刘慈欣", "三体.txt")) and
       os.path.isfile(os.path.join(LIB, "作者", "刘慈欣", "球状闪电.txt")) and os.path.isfile(os.path.join(LIB, "作者", "刘慈欣", "root2 (2).txt")) and
       os.path.isfile(os.path.join(LIB, "作者", "未知作者", "未知书.txt")), sorted(os.listdir(LIB)))
    ok("原有同名文件未被覆盖", open(os.path.join(LIB, "作者", "刘慈欣", "root2.txt"), encoding="utf-8").read() == "existing target content\n", "")
    # 书籍 ID 与进度保留
    try:
        d = jget(base + "/api/book/%s" % bid_santi)
        detail = json.dumps(d, ensure_ascii=False)
        ok("归档后书籍 ID 不变且阅读进度保留", ("42" in detail or "42.0" in detail) and "三体" in detail, detail[:200])
    except Exception as e:
        ok("归档后书籍 ID 不变且阅读进度保留", False, repr(e))
    code, u = post("/api/authors_org/undo", {"job_id": a["job_id"]})
    ok("撤销作者归档", code == 200 and u.get("restored") == 4, u)
    ok("撤销后文件回原路径", os.path.isfile(os.path.join(LIB, "三体.txt")) and os.path.isfile(os.path.join(LIB, "未知书.txt")) and os.path.isfile(os.path.join(LIB, "root2.txt")), sorted(os.listdir(LIB)))
    ok("撤销后原有作者目录文件还在", os.path.isfile(os.path.join(LIB, "作者", "刘慈欣", "root2.txt")), "")
    # UI 预览入口（不实际二次应用）
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/usr/local/bin/chromium", headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        pg = b.new_page(viewport={"width": 1440, "height": 900}); perr = []; pg.on("pageerror", lambda e: perr.append(str(e)))
        pg.goto(base + "/", wait_until="domcontentloaded")
        pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books)", timeout=20000)
        pg.wait_for_timeout(400)
        pg.click('.nav-item[data-nav="curate"]'); pg.wait_for_selector('[data-ctab="pipeline"]', timeout=6000)
        pg.click('[data-ctab="pipeline"]'); pg.wait_for_selector('[data-act="author-org-preview"]', timeout=5000)
        pg.click('[data-act="author-org-preview"]'); pg.wait_for_selector('[data-act="author-org-apply"]', timeout=8000)
        txt = pg.locator('#author-org-result').inner_text()
        ok("界面显示作者归档预览与确认按钮", "作者归档预览" in txt and "确认按作者归档" in txt, txt[:150])
        ok("界面无 JS 报错", not perr, perr[:2])
        b.close()
finally:
    if PROC:
        try: os.killpg(os.getpgid(PROC.pid), signal.SIGTERM); PROC.wait(timeout=5)
        except Exception: pass
    shutil.rmtree(TMP, ignore_errors=True)
print("\n==== 结果: %d 项失败 ====" % len(FAIL))
sys.exit(1 if FAIL else 0)
