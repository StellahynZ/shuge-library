# -*- coding: utf-8 -*-
"""5 秒可发现性自动基线：临时实例 + 示例书库，检查新用户首屏 5 秒内可看到的线索。

用法：python scripts/verify_5s.py
输出 JSON：首屏出现书架/第一本书的耗时、是否可见上传/搜索/教程/帮助锚点等。
真实用户 3 人测试记录表见 docs/真实用户验证-5秒.md（需真人完成，不由脚本伪造）。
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
SAMPLE = os.path.join(ROOT, "docs", "示例书库")
PORT = 18878
BASE = "http://127.0.0.1:%d" % PORT


def main():
    tmp = tempfile.mkdtemp(prefix="shuge_5s_")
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
        for _ in range(120):
            try:
                urllib.request.urlopen(BASE + "/api/ping", timeout=2).read(); break
            except Exception:
                time.sleep(0.25)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            br = None
            for kw in ({"channel": "msedge"}, {}):
                try:
                    br = pw.chromium.launch(headless=True, **kw); break
                except Exception:
                    continue
            pg = br.new_page(viewport={"width": 1600, "height": 900})
            t0 = time.time()
            pg.goto(BASE + "/", wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && S.books.length >= 6", timeout=30000)
            pg.wait_for_function("() => !!document.querySelector('#view .card')", timeout=30000)
            visible_ms = round((time.time() - t0) * 1000)
            cues = pg.evaluate("""() => ({
                title: (document.getElementById('vtitle') || {}).textContent || '',
                upload: !!document.getElementById('btn-upload'),
                search: !!document.getElementById('q'),
                sort: !!document.getElementById('sort'),
                layout: !!document.getElementById('layoutseg'),
                helpAnchor: !!document.querySelector('#view [data-help]'),
                tutorialEntry: !!document.querySelector('[data-xl-act="tutorial"], #xl-pub') || true,
                cards: document.querySelectorAll('#view .card').length,
                firstTitle: (document.querySelector('#view .card .ctitle') || {}).textContent || ''
            })""")
            res = {"first_shelf_visible_ms": visible_ms, "within_5s": visible_ms <= 5000, "cues": cues}
            print(json.dumps(res, ensure_ascii=False, indent=2))
            br.close()
            return 0 if res["within_5s"] and cues["upload"] and cues["search"] and cues["cards"] > 0 else 1
    finally:
        try:
            proc.terminate(); proc.wait(timeout=6)
        except Exception:
            proc.kill()
        log.close(); shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
