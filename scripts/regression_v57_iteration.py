#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归 v57：V2.5.20270101.29 全量迭代（教程/视觉/对账/空间账本/读后记/诊所/作者分桶与别名/随身包）。

用法：python scripts/regression_v57_iteration.py
依赖：Python 3.12 标准库；浏览器用例需要 Playwright（可用 Chromium/Edge/Chrome）。
设计：临时库 + 独立端口（18829），不改动现有书库与数据；全部通过退出码 0，任一失败退出码 1。
"""
import hashlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PORT = 18829
BASE = "http://127.0.0.1:%d" % PORT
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
        print("FAIL %s :: %s" % (name, str(detail)[:300]))


def skip(name, why=""):
    SKIP.append(name)
    print("SKIP %s :: %s" % (name, why))


def http_raw(path, method="GET", data=None, headers=None, timeout=30):
    h = {"Accept": "*/*"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers or {})


def http_json(path, method="GET", body=None, csrf=""):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if csrf:
        headers["X-CSRF-Token"] = csrf
    st, raw, _ = http_raw(path, method, data, headers)
    try:
        return st, json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return st, {"_raw": raw.decode("utf-8", "replace")[:300]}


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


def wait_scan():
    for _ in range(120):
        st, s = http_json("/api/scan")
        if st == 200 and not s.get("running") and s.get("finished"):
            return
        time.sleep(0.25)


def upload_binary(path, raw, filename, csrf):
    return http_json_raw(path, raw, csrf, filename)


def http_json_raw(path, raw, csrf, filename):
    headers = {"Content-Type": "application/octet-stream", "X-CSRF-Token": csrf, "X-File-Name": filename}
    st, b, _ = http_raw(path, "POST", raw, headers)
    try:
        return st, json.loads(b.decode("utf-8", "replace"))
    except Exception:
        return st, {"_raw": b.decode("utf-8", "replace")[:200]}


def launch_browser(pw):
    cands = [os.environ.get("CHROME_PATH", ""), "/usr/local/bin/chromium",
             r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
             r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
             r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
    last = None
    for p in cands:
        if p and os.path.exists(p):
            try:
                return pw.chromium.launch(executable_path=p, headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            except Exception as e:
                last = e
    try:
        return pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
    except Exception as e:
        raise RuntimeError("no usable browser: %s / %s" % (last, e))


def zip_bytes(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            z.writestr(name, data)
    return buf.getvalue()


def main():
    tmp = tempfile.mkdtemp(prefix="shuge_v57_")
    lib = os.path.join(tmp, "library"); data = os.path.join(tmp, "data")
    os.makedirs(lib); os.makedirs(data)
    with open(os.path.join(lib, "甲.txt"), "w", encoding="utf-8") as f:
        f.write("第一章 初遇。她走进书店，看见窗外的雨。\n" + ("正文内容测试，用于排版诊所。" * 20 + "\n") * 10)
    with open(os.path.join(lib, "乙.txt"), "w", encoding="utf-8") as f:
        f.write("第一章 开端\n内容甲。\n\n\n\n第二章 继续\n内容乙。\n")
    cfg_path = os.path.join(tmp, "config.json")
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump({"library_dir": lib, "port": PORT, "share_mode": False, "fulltext": False, "auto_backup_daily": False}, f, ensure_ascii=False)
    proc = None
    log = open(os.path.join(tmp, "server.log"), "w", encoding="utf-8")
    try:
        proc = subprocess.Popen([sys.executable, "server.py", "--port", str(PORT), "--library", lib,
                                 "--data-dir", data, "--config", cfg_path, "--host", "127.0.0.1", "--no-browser"],
                                cwd=REPO, stdout=log, stderr=subprocess.STDOUT)
        if not wait_ready():
            ok("临时实例启动", False, "超时未就绪")
            return 1
        st, boot = http_json("/api/bootstrap")
        csrf = (boot.get("auth") or {}).get("csrf", "")
        ok("bootstrap 取到 CSRF", bool(csrf))
        st, bl = http_json("/api/books?limit=50")
        items = bl.get("items") or []
        # 首扫可能异步完成：短暂轮询等待两本样书入库
        deadline = time.time() + 20
        while len(items) < 2 and time.time() < deadline:
            time.sleep(0.3)
            st, bl = http_json("/api/books?limit=50")
            items = bl.get("items") or []
        ok("临时实例两本书入库", st == 200 and len(items) == 2, len(items))
        if len(items) < 2:
            return 1
        a = next(x for x in items if x["name"].startswith("甲"))
        b = next(x for x in items if x["name"].startswith("乙"))
        http_json("/api/book/%s/meta_edit" % a["id"], "POST", {"author": "甲作者", "title": "甲书"}, csrf)
        http_json("/api/book/%s/meta_edit" % b["id"], "POST", {"author": "乙作者", "title": "乙书"}, csrf)
        # ---------- 读后记 ----------
        st, r = http_json("/api/iteration/review?book_id=" + a["id"])
        ok("读后记默认 0 星", st == 200 and r["review"]["rating"] == 0, r)
        st, r = http_json("/api/iteration/review", "POST", {"book_id": a["id"], "rating": 5, "note": "很好看"}, csrf)
        ok("保存读后记与评分", st == 200 and r["review"]["rating"] == 5 and r["review"]["note"] == "很好看", r)
        st, r = http_json("/api/iteration/review", "POST", {"book_id": a["id"], "rating": 9, "note": "x"}, csrf)
        ok("评分越界被拒（400）", st == 400, (st, r))
        st, bl2 = http_json("/api/books?sort=rating&limit=50")
        ok("按我的评分排序生效", bl2["items"][0]["id"] == a["id"] and bl2["items"][0]["rating"] == 5, bl2["items"][0].get("rating"))
        # ---------- 作者别名 ----------
        st, r = http_json("/api/iteration/aliases", "POST", {"alias": "甲笔名", "main": "甲作者"}, csrf)
        ok("添加作者别名", st == 200, r)
        st, fa = http_json("/api/facets?type=author")
        names = [x["name"] for x in fa.get("items", [])]
        ok("作者视图合并为同一主作者", "甲作者" in names and "甲笔名" not in names, names)
        st, bl3 = http_json("/api/books?limit=50&q=" + urllib.parse.quote("甲笔名"))
        hit = next((x for x in bl3.get("items", []) if x["id"] == a["id"]), None)
        ok("别名搜索命中主作者并归一展示", hit is not None and hit.get("author") == "甲作者", hit and hit.get("author"))
        st, r = http_json("/api/iteration/aliases/delete", "POST", {"alias": "甲笔名"}, csrf)
        ok("撤销作者别名", st == 200 and r.get("deleted") == 1, r)
        # ---------- 对账 / 重连 / 移除 ----------
        os.rename(os.path.join(lib, "乙.txt"), os.path.join(lib, "乙改名.txt"))
        http_json("/api/scan", "POST", {"force": False}, csrf); wait_scan()
        st, rep = http_json("/api/iteration/reconcile")
        ok("对账记录自动重连旧→新", any(x.get("to") == "乙改名.txt" for x in rep.get("auto_reconnected", [])), rep.get("auto_reconnected"))
        os.remove(os.path.join(lib, "乙改名.txt"))
        http_json("/api/scan", "POST", {"force": False}, csrf); wait_scan()
        st, rep = http_json("/api/iteration/reconcile")
        ok("对账列出失踪书", any(x["id"] == b["id"] for x in rep.get("missing", [])), [x.get("id") for x in rep.get("missing", [])])
        ext = os.path.join(tmp, "找回的乙.txt")
        with open(ext, "w", encoding="utf-8") as f:
            f.write("第一章 开端\n找回的内容。\n")
        st, r = http_json("/api/iteration/reconcile/relink", "POST", {"book_id": b["id"], "path": ext}, csrf)
        ok("手动重连保留原 ID", st == 200 and r.get("book_id") == b["id"], r)
        st, d = http_json("/api/book/" + b["id"])
        ok("重连后原书详情可读", st == 200 and d["book"]["title"], st)
        st, jobs = http_json("/api/iteration/jobs")
        rj = next((j for j in jobs.get("items", []) if j["kind"] == "reconcile_relink" and not j["undone"]), None)
        st, r = http_json("/api/iteration/reconcile/undo", "POST", {"job_id": rj["id"] if rj else ""}, csrf)
        ok("撤销手动重连", st == 200 and r.get("ok"), r)
        st, r = http_json("/api/iteration/reconcile/remove", "POST", {"book_id": b["id"]}, csrf)
        ok("移除失踪书记录", st == 200 and r.get("ok"), r)
        st, r2 = http_json("/api/iteration/reconcile/undo", "POST", {"job_id": r.get("job_id")}, csrf) if r.get("job_id") else (0, {})
        ok("撤销移除记录", st == 200 and r2.get("ok"), r2)
        # 恢复乙书文件，便于后续随身包合并测试
        with open(os.path.join(lib, "乙.txt"), "w", encoding="utf-8") as f:
            f.write("第一章 开端\n找回的内容。\n")
        http_json("/api/scan", "POST", {"force": False}, csrf); wait_scan()
        st, bl4 = http_json("/api/books?limit=50")
        ok("乙书恢复在架", any(x["id"] == b["id"] for x in bl4.get("items", [])), [x.get("name") for x in bl4.get("items", [])])
        # ---------- 空间账本 / 可撤销空回收站 ----------
        st, led = http_json("/api/iteration/storage/ledger")
        ok("空间账本返回分类与总数", st == 200 and led.get("total_bytes", 0) > 0 and any(x["key"] == "library_visible" for x in led.get("items", [])), [x.get("key") for x in led.get("items", [])])
        st, q = http_json("/api/ops/quarantine", "POST", {"ids": [a["id"]], "reason": "测试"}, csrf)
        ok("移入回收站（测试夹具）", st == 200 and q.get("moved") == 1, q)
        st, r = http_json("/api/iteration/storage/trash/empty", "POST", {"confirm": False}, csrf)
        ok("清空回收站缺少二次确认被拒", st == 400, r)
        st, r = http_json("/api/iteration/storage/trash/empty", "POST", {"confirm": True}, csrf)
        ok("可撤销清空回收站成功", st == 200 and r.get("moved") == 1 and r.get("job_id"), r)
        st, r = http_json("/api/iteration/storage/trash/undo", "POST", {"job_id": r.get("job_id")}, csrf)
        ok("撤销清空回收站恢复条目", st == 200 and r.get("restored") == 1, r)
        st, ql = http_json("/api/quarantine")
        if ql.get("items"):
            http_json("/api/ops/restore", "POST", {"id": ql["items"][0]["id"]}, csrf); wait_scan()
        # ---------- TXT 排版诊所 ----------
        st, cl = http_json("/api/book/%s/clinic" % a["id"])
        ok("TXT 诊所诊断出粘连标题", st == 200 and cl["stats"]["changes"]["glued"] >= 1, cl.get("stats"))
        sha_before = hashlib.sha256(open(os.path.join(lib, "甲.txt"), "rb").read()).hexdigest()
        st, r = http_json("/api/book/%s/clinic/apply" % a["id"], "POST", {"options": {"glued": True, "hardwrap": False, "repeat_headers": True, "blank_lines": True}}, csrf)
        ok("TXT 诊所另存新书", st == 200 and r.get("book_id") and r["book_id"] != a["id"], r)
        ok("原书 sha256 不变", hashlib.sha256(open(os.path.join(lib, "甲.txt"), "rb").read()).hexdigest() == sha_before)
        st, r = http_json("/api/iteration/clinic/undo", "POST", {"job_id": r.get("job_id")}, csrf)
        ok("撤销 TXT 诊所另存", st == 200 and r.get("ok"), r)
        # ---------- 作者首字分桶 ----------
        st, pv = http_json("/api/authors_org/preview", "POST", {"bucket": True}, csrf)
        ok("作者首字分桶预览", st == 200 and pv.get("bucket_mode") is True and any((it.get("dst_rel") or "").startswith("作者/") and (it.get("dst_rel") or "").count("/") >= 3 for it in pv.get("items", [])), pv.get("summary"))
        st, ap = http_json("/api/authors_org/apply", "POST", {"preview_id": pv.get("preview_id")}, csrf)
        ok("应用首字分桶归档", st == 200 and ap.get("moved", 0) >= 1, ap)
        st, un = http_json("/api/authors_org/undo", "POST", {"job_id": ap.get("job_id")}, csrf) if ap.get("job_id") else (0, {})
        ok("撤销首字分桶归档", st == 200 and un.get("restored", 0) >= 1, un)
        # ---------- 选书随身包 ----------
        st, zbytes, _ = http_raw("/api/iteration/portable/export?ids=" + a["id"] + "," + b["id"])
        ok("随身包导出 zip", st == 200 and zbytes[:2] == b"PK", (st, len(zbytes)))
        zf = zipfile.ZipFile(io.BytesIO(zbytes)); mf = json.loads(zf.read("manifest.json"))
        ok("随身包 manifest 含读后记与格式", mf.get("format") == "shuge-portable" and any((x.get("review") or {}).get("rating") == 5 for x in mf["books"]), mf.get("options"))
        st, ir = http_json_raw("/api/iteration/portable/import", zbytes, csrf, "pack.zip")
        ok("随身包导入合并同 fp 书", st == 200 and ir.get("merged", 0) >= 2, ir)
        st, ur = http_json("/api/iteration/portable/undo", "POST", {"job_id": ir.get("job_id")}, csrf)
        ok("撤销随身包导入", st == 200 and ur.get("ok"), ur)
        # 新书导入：先导出 b，再把 b 移入回收站，再导入应新书入库
        st, zb, _ = http_raw("/api/iteration/portable/export?ids=" + b["id"])
        qr = {}
        for _ in range(3):
            st, qr = http_json("/api/ops/quarantine", "POST", {"ids": [b["id"]], "reason": "测试"}, csrf)
            if qr.get("moved", 0) >= 1:
                break
            time.sleep(0.4)
        ok("随身包测试书已移入回收站", qr.get("moved", 0) >= 1, qr)
        st, ir2 = http_json_raw("/api/iteration/portable/import", zb, csrf, "pack2.zip")
        ok("随身包导入失踪书为新书", st == 200 and ir2.get("imported", 0) >= 1, ir2)
        if ir2.get("job_id"):
            http_json("/api/iteration/portable/undo", "POST", {"job_id": ir2.get("job_id")}, csrf)
        bad = zip_bytes([("manifest.json", "{}"), ("../evil.txt", "x")])
        st, br = http_json_raw("/api/iteration/portable/import", bad, csrf, "bad.zip")
        ok("随身包拒绝 zip-slip", st == 400, br)
        bomb = zip_bytes([("manifest.json", json.dumps({"app": "shuge", "format": "shuge-portable", "version": 1, "books": [{"id": "x", "relpath": "a.txt", "fp": "x"}]})), ("books/a.txt", "0" * (12 * 1024 * 1024))])
        st, br = http_json_raw("/api/iteration/portable/import", bomb, csrf, "bomb.zip")
        ok("随身包拒绝高压缩比解压炸弹", st == 400 and ("炸弹" in str(br) or "过大" in str(br) or "上限" in str(br)), br)
        # ---------- 浏览器 UI ----------
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            skip("浏览器用例", "Playwright 不可用: %r" % (e,)); return report()
        with sync_playwright() as pw:
            try:
                brw = launch_browser(pw)
            except Exception as e:
                skip("浏览器用例", str(e)[:180]); return report()
            ctx = brw.new_context(viewport={"width": 1440, "height": 900}, service_workers="block"); pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("dialog", lambda d: d.accept())
            pg.goto(BASE + "/", wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && S.books.length >= 1", timeout=25000)
            pg.wait_for_timeout(400)
            ok("书架页存在帮助锚点", pg.evaluate("() => !!document.querySelector('#view [data-help]')"))
            pg.evaluate("() => document.querySelector('#view [data-help]').click()"); pg.wait_for_timeout(200)
            ok("帮助锚点打开说明书并带检索词", pg.evaluate("() => { const g=document.getElementById('xl-guide'); const q=document.getElementById('xl-guide-q'); return !!(g&&g.classList.contains('on')&&q&&q.value==='书架'); }"))
            pg.evaluate("() => XL.closeGuide()")
            pg.evaluate("(id) => openDetail(id)", a["id"])
            pg.wait_for_selector("#modal.on #review-box", timeout=10000)
            ok("详情弹层读后记与 5 星控件", pg.evaluate("() => document.querySelectorAll('#review-box .rstar').length === 5"))
            pg.evaluate("() => document.querySelectorAll('#review-box .rstar')[2].click()"); pg.wait_for_timeout(120)
            pg.fill("#review-note", "浏览器读后记")
            pg.evaluate("() => document.querySelector('[data-mact=review-save]').click()"); pg.wait_for_timeout(400)
            st, rv = http_json("/api/iteration/review?book_id=" + a["id"])
            ok("UI 保存读后记评分", rv.get("review", {}).get("rating") == 3 and rv["review"].get("note") == "浏览器读后记", rv)
            pg.evaluate("() => closeModal()")
            pg.evaluate("(id) => { openTxtClinic(id); }", a["id"])
            pg.wait_for_function("() => { const e=document.getElementById('clinic-preview'); return e && e.innerText.indexOf('诊断结果') >= 0; }", timeout=15000)
            ok("UI 排版诊所显示预览", "粘连标题拆行" in pg.evaluate("() => document.getElementById('clinic-preview').innerText"))
            pg.evaluate("() => closeModal()")
            pg.evaluate("() => { S.view='curate'; S.curateTab='reconcile'; S.curate=null; renderView(); }")
            pg.wait_for_function("() => { const e=document.getElementById('reconcile-box'); return e && e.innerText.indexOf('书库对账报告') >= 0; }", timeout=20000)
            ok("UI 对账报告页渲染", "失踪书处理" in pg.evaluate("() => document.getElementById('reconcile-box').innerText"))
            pg.evaluate("() => openSettings()")
            pg.wait_for_function("() => { const e=document.getElementById('set-ledger'); return e && e.innerText.indexOf('总计占用') >= 0; }", timeout=15000)
            ok("UI 设置中心空间账本渲染", "书库原书（可见书架）" in pg.evaluate("() => document.getElementById('set-ledger-list').innerText"))
            ok("UI 返回上一位置按钮已注入", pg.evaluate("() => !!document.getElementById('xl-prevpos-btn')"))
            ok("页面无 JS 报错", len(errs) == 0, errs[:3])
            brw.close()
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
    print("\n==== v57 summary: PASS=%d FAIL=%d SKIP=%d ====" % (PASS, len(FAIL), len(SKIP)))
    if FAIL:
        print("失败项：" + "；".join(FAIL))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
