#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归：多文件夹归拢（预览/移动/入库/撤销）+ 自定义右键菜单。"""
import os, sys, json, time, tempfile, subprocess, urllib.request, urllib.error, signal, shutil

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
PORT = 18887
TMP = tempfile.mkdtemp(prefix="shuge_gather_ctx_")
LIB = os.path.join(TMP, "lib"); DATA = os.path.join(TMP, "data")
SRC1 = os.path.join(TMP, "src1"); SRC2 = os.path.join(TMP, "src2")
PROC = None; FAIL = []

def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " :: %s" % (detail,)))
    if not cond: FAIL.append(name)

def get(url):
    return json.loads(urllib.request.urlopen(url, timeout=20).read().decode("utf-8", "replace"))

try:
    for d in (LIB, DATA, SRC1, os.path.join(SRC1, "nested"), SRC2):
        os.makedirs(d, exist_ok=True)
    open(os.path.join(SRC1, "a.txt"), "w", encoding="utf-8").write("a" * 100)
    open(os.path.join(SRC1, "nested", "a.txt"), "w", encoding="utf-8").write("a" * 99)
    open(os.path.join(SRC2, "b.txt"), "w", encoding="utf-8").write("b" * 80)
    open(os.path.join(SRC2, "c.zip"), "wb").write(b"PK\x03\x04dummy")
    open(os.path.join(LIB, "a.txt"), "w", encoding="utf-8").write("library version")
    open(os.path.join(LIB, "keep.txt"), "w", encoding="utf-8").write("第一章\n正文。\n")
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
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/usr/local/bin/chromium", headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        perr = []; pg.on("pageerror", lambda e: perr.append(str(e)))
        pg.on("dialog", lambda d: d.accept())
        pg.goto(base + "/", wait_until="domcontentloaded")
        pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && S.books.length > 0", timeout=25000)
        pg.wait_for_timeout(400)
        # 右键菜单：封面墙
        pg.locator(".card").first.click(button="right")
        pg.wait_for_selector("#ctx-menu:not([hidden])", timeout=3000)
        mtxt = pg.locator("#ctx-menu").inner_text()
        ok("右键书籍弹出星流书阁自定义菜单", "选中此书" in mtxt and "打开阅读" in mtxt and "移入回收站" in mtxt, mtxt[:120])
        pg.locator("#ctx-menu .ctx-item", has_text="选中此书").first.click()
        pg.wait_for_timeout(250)
        st = pg.evaluate("() => ({batch:S.batchMode, sel:Array.from(S.selected)})")
        ok("右键可直接选中书籍进入批量模式", st.get("batch") and len(st.get("sel") or []) == 1, st)
        pg.keyboard.press("Escape")
        # 右键空白关闭/菜单键盘
        pg.locator("#view").click(button="right", position={"x": 600, "y": 420})
        pg.wait_for_selector("#ctx-menu:not([hidden])", timeout=3000)
        ok("空白处右键有刷新/切换视图菜单", "刷新书库" in pg.locator("#ctx-menu").inner_text(), "")
        pg.keyboard.press("Escape"); pg.wait_for_timeout(100)
        ok("Esc 可关闭右键菜单", pg.locator("#ctx-menu").is_hidden(), "")
        # 归拢 UI
        pg.click('.nav-item[data-nav="curate"]')
        pg.wait_for_selector('[data-ctab="pipeline"]', timeout=6000)
        pg.click('[data-ctab="pipeline"]')
        pg.wait_for_selector("#gather-dirs", timeout=5000)
        pg.fill("#gather-dirs", SRC1 + "\n" + SRC2)
        pg.check("#gather-archives")
        pg.locator('[data-act="gather-preview"]').click()
        pg.wait_for_selector('[data-act="gather-apply"]', timeout=8000)
        ptxt = pg.locator("#gather-result").inner_text()
        ok("归拢预览显示待移动/改名信息", "归拢预览" in ptxt and "将移动" in ptxt and "a (2).txt" in ptxt, ptxt[:160])
        pg.locator('[data-act="gather-apply"]').click()
        pg.wait_for_function("() => !document.querySelector('[data-act=\"gather-apply\"]')", timeout=10000)
        pg.wait_for_timeout(500)
        lib_files = sorted(os.listdir(LIB))
        ok("归拢执行后电子书/压缩包移动到书库根目录", "a (2).txt" in lib_files and "a (3).txt" in lib_files and "b.txt" in lib_files and "c.zip" in lib_files, lib_files)
        ok("源文件夹只移走电子书（保留其他文件/目录）", sorted(os.listdir(SRC1)) == ["nested"] and sorted(os.listdir(SRC2)) == [], (os.listdir(SRC1), os.listdir(SRC2)))
        rt = pg.locator("#gather-result").inner_text()
        ok("归拢结果给出撤销入口", "撤销本次归拢" in rt, rt[:120])
        pg.locator('[data-act="gather-undo"]').first.click()
        pg.wait_for_timeout(1200)
        ok("撤销后文件移回原目录", os.path.isfile(os.path.join(SRC1, "a.txt")) and os.path.isfile(os.path.join(SRC1, "nested", "a.txt")) and os.path.isfile(os.path.join(SRC2, "b.txt")), (os.listdir(SRC1), os.listdir(SRC2)))
        ok("书库根目录恢复原文件、不残留归拢产物", sorted(os.listdir(LIB)) == ["a.txt", "keep.txt"], os.listdir(LIB))
        bj = get(base + "/api/books?limit=100&slim=1")
        bnames = [x.get("name") for x in bj.get("items", [])]
        ok("撤销同时移除书库里的归拢书籍记录", "a (2).txt" not in bnames and "a (3).txt" not in bnames and "b.txt" not in bnames and "c.zip" not in bnames, bnames)
        ok("页面无 JS 报错", not perr, perr[:3])
        b.close()
finally:
    if PROC:
        try: os.killpg(os.getpgid(PROC.pid), signal.SIGTERM); PROC.wait(timeout=5)
        except Exception: pass
    shutil.rmtree(TMP, ignore_errors=True)
print("\n==== 结果: %d 项失败 ====" % len(FAIL))
sys.exit(1 if FAIL else 0)
