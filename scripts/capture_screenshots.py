# -*- coding: utf-8 -*-
"""重新拍摄星流书阁关键页面截图（临时实例 + 公版合成示例书库，不触碰真实书库）。

用法：python scripts/capture_screenshots.py
前置：pip install playwright && playwright install chromium（或本机 Edge）；输出 docs/screenshots/。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "screenshots")
SAMPLE = os.path.join(ROOT, "docs", "示例书库")
PORT = 18877
BASE = "http://127.0.0.1:%d" % PORT


def wait_ready():
    for _ in range(120):
        try:
            urllib.request.urlopen(BASE + "/api/ping", timeout=2).read(); return True
        except Exception:
            time.sleep(0.25)
    return False


def main():
    os.makedirs(OUT, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="shuge_shots_")
    lib = os.path.join(tmp, "lib"); data = os.path.join(tmp, "data"); os.makedirs(lib); os.makedirs(data)
    for fn in os.listdir(SAMPLE):
        if fn.lower().endswith((".txt", ".epub")):
            shutil.copyfile(os.path.join(SAMPLE, fn), os.path.join(lib, fn))
    cfg = os.path.join(tmp, "config.json")
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump({"library_dir": lib, "port": PORT, "share_mode": False, "fulltext": False, "auto_backup_daily": False}, f)
    log = open(os.path.join(tmp, "server.log"), "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "server.py", "--port", str(PORT), "--library", lib,
                             "--data-dir", data, "--config", cfg, "--host", "127.0.0.1", "--no-browser"],
                            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    try:
        if not wait_ready():
            raise RuntimeError("临时实例未就绪，见 " + os.path.join(tmp, "server.log"))
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            br = None
            for kw in ({"channel": "msedge"}, {}):
                try:
                    br = pw.chromium.launch(headless=True, **kw); break
                except Exception:
                    continue
            if br is None:
                raise RuntimeError("找不到可用浏览器（请安装 Edge/Chrome 或 playwright chromium）")
            ctx = br.new_context(viewport={"width": 1600, "height": 900}, device_scale_factor=1)
            pg = ctx.new_page()
            pg.set_default_timeout(15000)
            pg.on("dialog", lambda d: d.accept())
            pg.goto(BASE + "/", wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && S.books.length >= 6", timeout=30000)
            pg.wait_for_timeout(900)
            pg.screenshot(path=os.path.join(OUT, "01-shelf.png"))
            # 1920
            pg.set_viewport_size({"width": 1920, "height": 1080}); pg.wait_for_timeout(400)
            pg.screenshot(path=os.path.join(OUT, "05-shelf-1920.png"))
            pg.set_viewport_size({"width": 1600, "height": 900}); pg.wait_for_timeout(300)
            # 教程
            pg.evaluate("() => XL.openTutorial(0)"); pg.wait_for_timeout(350)
            pg.screenshot(path=os.path.join(OUT, "03-tutorial.png"))
            pg.evaluate("() => XL.closeTutorial()"); pg.wait_for_timeout(200)
            # 阅读器
            bid = pg.evaluate("() => (S.books.find(b => b.ext === 'txt') || S.books[0]).id")
            pg.evaluate("(id) => openReader(id)", bid)
            pg.wait_for_timeout(1200)
            pg.screenshot(path=os.path.join(OUT, "02-reader-txt.png"))
            # 沉浸 1600 / 1920
            pg.evaluate("() => XL.toggleImmersive(true)"); pg.wait_for_timeout(700)
            pg.screenshot(path=os.path.join(OUT, "08-immersive-1600.png"))
            pg.set_viewport_size({"width": 1920, "height": 1080}); pg.wait_for_timeout(500)
            pg.screenshot(path=os.path.join(OUT, "09-immersive-1920.png"))
            pg.evaluate("() => { try { XL.toggleImmersive(false); } catch(e) {} }")
            pg.set_viewport_size({"width": 1600, "height": 900}); pg.wait_for_timeout(300)
            # 重新加载回到干净书架，再拍 TXT 诊所
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && S.books.length >= 6", timeout=30000)
            pg.wait_for_timeout(700)
            bid = pg.evaluate("() => (S.books.find(b => b.ext === 'txt') || S.books[0]).id")
            pg.evaluate("(id) => { openTxtClinic(id); }", bid)
            pg.wait_for_function("() => { const e=document.getElementById('clinic-preview'); return e && e.innerText.indexOf('诊断结果') >= 0; }", timeout=15000)
            pg.wait_for_timeout(250)
            pg.screenshot(path=os.path.join(OUT, "04-txt-clinic.png"))
            pg.evaluate("() => closeModal()")
            # 对账
            pg.evaluate("() => { S.view='curate'; S.curateTab='reconcile'; S.curate=null; renderView(); }")
            pg.wait_for_function("() => { const e=document.getElementById('reconcile-box'); return e && e.innerText.indexOf('书库对账报告') >= 0; }", timeout=20000)
            pg.wait_for_timeout(300)
            pg.screenshot(path=os.path.join(OUT, "07-reconcile.png"))
            # 设置 → 空间账本
            pg.evaluate("() => openSettings()")
            pg.wait_for_function("() => { const e=document.getElementById('set-ledger'); return e && e.innerText.indexOf('总计占用') >= 0; }", timeout=15000)
            pg.wait_for_timeout(300)
            pg.screenshot(path=os.path.join(OUT, "06-settings-ledger.png"))
            ctx.close(); br.close()
        print("截图已更新到 %s" % OUT)
    finally:
        try:
            proc.terminate(); proc.wait(timeout=6)
        except Exception:
            proc.kill()
        log.close(); shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
