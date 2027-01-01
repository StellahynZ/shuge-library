#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""绿色便携版安全升级回归（只操作 /tmp 临时目录，不碰用户真实书库）。

覆盖：
A. 旧版目录（带 data/config/书库/进度/书签/偏好/旧 theme_switch 键）→ 用 upgrade_portable.py 覆盖新程序：
   - 只复制程序文件，data/、config.json、书库原书、用户自定义文件字节级不变；
   - 新包目录里即使夹带 data/ 或 config.json 也不会被复制到旧目录；
   - 关键文件先备份到旧目录 _升级备份/；
   - 升级后服务可启动，旧书、进度、书签、设置仍可读取；
   - 已移除的旧功能键 theme_switch 被安全忽略，不清空整份设置；
   - 同目录/缺 data/ 等危险情况拒绝执行，--dry-run 不写入。
B. 发布打包门禁：package_release.py 只打程序文件，拒绝夹带 .db 用户数据，缺核心文件拒绝打包。
"""
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
UPGRADE = os.path.join(REPO, "upgrade_portable.py")
PACKAGE = os.path.join(REPO, "scripts", "package_release.py")
FAIL = []


def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (" :: " + str(detail) if detail else ""))
    if not cond:
        FAIL.append(name)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_hashes(root, skip_rel=()):
    out = {}
    if not os.path.isdir(root):
        return out
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if d not in ("__pycache__", ".git"))
        for fn in sorted(fns):
            full = os.path.join(dp, fn)
            rel = os.path.relpath(full, root)
            if any(rel == s or rel.startswith(s + os.sep) for s in skip_rel):
                continue
            out[rel] = sha_file(full)
    return out


def copy_program(dst, with_exe=False):
    os.makedirs(dst, exist_ok=True)
    for name in os.listdir(REPO):
        if name.endswith(".py") or name in (
            "启动星流书阁.bat", "停止星流书阁.bat", "升级星流书阁.bat",
            "安装文件关联.bat", "卸载文件关联.bat", "config.example.json",
        ):
            src = os.path.join(REPO, name)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(dst, name))
    shutil.copytree(os.path.join(REPO, "web"), os.path.join(dst, "web"), dirs_exist_ok=True)
    shutil.copytree(os.path.join(REPO, "vendor"), os.path.join(dst, "vendor"), dirs_exist_ok=True)
    seed_src = os.path.join(REPO, "seed")
    if os.path.isdir(seed_src):
        shutil.copytree(seed_src, os.path.join(dst, "seed"), dirs_exist_ok=True)
    if with_exe:
        with open(os.path.join(dst, "星流书阁.exe"), "wb") as f:
            f.write(b"dummy-exe-for-packaging-test")


def http(base, method, path, body=None, csrf="", opener=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if method != "GET":
        headers.update({"X-CSRF-Token": csrf, "Origin": base, "Sec-Fetch-Site": "same-origin"})
    req = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    try:
        resp = (opener or urllib.request.build_opener()).open(req, timeout=30)
        return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def start_server(app_dir, port, wait=15):
    cfg = os.path.join(app_dir, "config.json")
    data = os.path.join(app_dir, "data")
    log = open(os.path.join(app_dir, "_server_test.log"), "wb")
    proc = subprocess.Popen(
        [sys.executable, "server.py", "--port", str(port), "--config", cfg,
         "--data-dir", data, "--host", "127.0.0.1", "--no-browser"],
        cwd=app_dir, stdout=log, stderr=subprocess.STDOUT,
    )
    base = "http://127.0.0.1:%d" % port
    deadline = time.time() + wait
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=2) as r:
                if r.status == 200:
                    return proc, base, log
        except Exception:
            time.sleep(0.25)
    proc.terminate()
    raise RuntimeError("测试服务未能启动，退出码=%s" % proc.poll())


def stop_server(proc, log):
    try:
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=6)
            except Exception:
                proc.kill()
                proc.wait(timeout=4)
    finally:
        try:
            log.close()
        except Exception:
            pass


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    tmp = tempfile.mkdtemp(prefix="shuge_upgrade_test_")
    proc = None
    log = None
    try:
        old = os.path.join(tmp, "旧版", "星流书阁")
        new = os.path.join(tmp, "新版", "星流书阁")
        os.makedirs(old)
        os.makedirs(os.path.join(old, "books"))
        os.makedirs(os.path.join(old, "data", "backups"))
        copy_program(old)
        copy_program(new)
        # 新版目录故意夹带“诱饵”数据，升级时必须跳过
        os.makedirs(os.path.join(new, "data"))
        with open(os.path.join(new, "data", "decoy.txt"), "w", encoding="utf-8") as f:
            f.write("DO NOT COPY DECOY")
        with open(os.path.join(new, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"port": 9999, "library_dir": "C:/decoy"}, f)
        with open(os.path.join(new, "decoy_personal.db"), "wb") as f:
            f.write(b"DO NOT COPY DB")
        # 新版程序标识（测试升级是否真的换了程序）
        with open(os.path.join(new, "旧版标记.txt"), "w", encoding="utf-8") as f:
            f.write("new-program-marker")

        # 旧书 + 旧版配置
        book_txt = os.path.join(old, "books", "归途.txt")
        with open(book_txt, "w", encoding="utf-8") as f:
            f.write("第一章 启程\n风从北面吹来，带着雪后泥土的气味。\n第二章 旧信\n桌上摊着一封拆开的旧信。\n第三章 归程\n长途汽车绕了一圈又一圈。\n")
        port = free_port()
        with open(os.path.join(old, "config.json"), "w", encoding="utf-8") as f:
            json.dump({
                "library_dir": os.path.join(old, "books"),
                "port": port, "share_mode": False, "fulltext": False,
                "auto_backup_daily": False, "custom_keep": "old-config-value",
            }, f, ensure_ascii=False)
        with open(os.path.join(old, "data", "backups", "old-keep.txt"), "w", encoding="utf-8") as f:
            f.write("old backup keep")
        with open(os.path.join(old, "我的说明.txt"), "w", encoding="utf-8") as f:
            f.write("user own file")

        # 在旧版目录真实启动一次，写入书/进度/书签/设置
        proc, base, log = start_server(old, port)
        st, raw = http(base, "GET", "/api/auth/state")
        auth = json.loads(raw.decode("utf-8")).get("auth", {})
        csrf = auth.get("csrf", "")
        ok("升级前旧版服务可启动并取得 CSRF", st == 200 and bool(csrf))
        http(base, "POST", "/api/scan", {}, csrf)
        bid = ""
        for _ in range(60):
            st, raw = http(base, "GET", "/api/books?pageSize=100")
            try:
                books = json.loads(raw.decode("utf-8")).get("items", [])
            except Exception:
                books = []
            if books:
                bid = books[0]["id"]
                break
            time.sleep(0.25)
        ok("升级前书库扫描入库", bool(bid), bid)
        st1, _ = http(base, "POST", "/api/book/%s/progress" % bid, {"chapter": 1, "pct": 33.3, "seconds": 5}, csrf)
        st2, _ = http(base, "POST", "/api/book/%s/bookmark" % bid, {"chapter": 1, "pct": 33.3, "snippet": "升级前书签", "note": "keep"}, csrf)
        st3, _ = http(base, "POST", "/api/settings/prefs", {
            "reading": {"fontSize": 26, "lineHeight": 2.1},
            "shelf": {"theme": "dark", "density": "compact"},
            "library": {"backupKeep": 9},
            "features": {"reader_tts": False},
        }, csrf)
        ok("升级前写入进度/书签/设置", st1 == 200 and st2 == 200 and st3 == 200, (st1, st2, st3))
        stop_server(proc, log)
        proc, log = None, None
        time.sleep(0.2)

        # 模拟旧客户端遗留的 theme_switch 键（新版已移除该功能开关）
        con = sqlite3.connect(os.path.join(old, "data", "library.db"))
        row = con.execute("SELECT json FROM user_prefs WHERE user_id=1").fetchone()
        prefs_obj = json.loads(row[0]) if row else {}
        prefs_obj.setdefault("features", {})["theme_switch"] = False
        con.execute("INSERT OR REPLACE INTO user_prefs(user_id,json,updated) VALUES(1,?,?)",
                    (json.dumps(prefs_obj, ensure_ascii=False), time.time()))
        con.commit()
        con.close()

        data_before = tree_hashes(os.path.join(old, "data"))
        books_before = tree_hashes(os.path.join(old, "books"))
        cfg_before = sha_file(os.path.join(old, "config.json"))
        user_before = sha_file(os.path.join(old, "我的说明.txt"))
        old_server_before = sha_file(os.path.join(old, "server.py"))
        new_server_hash = sha_file(os.path.join(new, "server.py"))

        # 危险操作先拒绝：同目录 / 缺 data
        r_same = subprocess.run([sys.executable, UPGRADE, "--new", old, "--old", old, "--yes"],
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok("新旧同目录升级被拒绝", r_same.returncode != 0 and "同一个文件夹" in (r_same.stdout + r_same.stderr), r_same.stdout[-120:])
        no_data = os.path.join(tmp, "无数据目录")
        copy_program(no_data)
        r_nodata = subprocess.run([sys.executable, UPGRADE, "--new", new, "--old", no_data, "--yes"],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok("旧目录没有 data/ 时拒绝升级", r_nodata.returncode != 0, r_nodata.stdout[-120:])
        r_dry = subprocess.run([sys.executable, UPGRADE, "--new", new, "--old", old, "--dry-run"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok("--dry-run 可预览且不写入", r_dry.returncode == 0 and sha_file(os.path.join(old, "server.py")) == old_server_before, r_dry.stdout[-120:])

        # 真正升级
        r = subprocess.run([sys.executable, UPGRADE, "--new", new, "--old", old, "--yes"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        out = r.stdout + r.stderr
        ok("安全升级脚本执行成功", r.returncode == 0 and "升级完成" in out, out[-200:])
        ok("旧程序文件已被新版替换", sha_file(os.path.join(old, "server.py")) == new_server_hash)
        ok("升级脚本自身也随包进入旧目录", os.path.isfile(os.path.join(old, "升级星流书阁.bat")) and os.path.isfile(os.path.join(old, "upgrade_portable.py")))
        ok("升级后随包引擎进入旧目录", os.path.isfile(os.path.join(old, "vendor", "7zip", "win64", "7z.exe")) and os.path.isfile(os.path.join(old, "shuge_archive.py")) and os.path.isfile(os.path.join(old, "shuge_engines.py")))
        ok("新版目录的诱饵 data/ 未被复制", not os.path.exists(os.path.join(old, "data", "decoy.txt")))
        ok("新版目录的诱饵 config.json 未覆盖旧配置", sha_file(os.path.join(old, "config.json")) == cfg_before)
        ok("新版目录的诱饵 .db 用户文件未被复制", not os.path.exists(os.path.join(old, "decoy_personal.db")))
        ok("旧 data/ 全部文件字节级不变", tree_hashes(os.path.join(old, "data")) == data_before)
        ok("书库原书字节级不变", tree_hashes(os.path.join(old, "books")) == books_before)
        ok("用户自定义文件保留", sha_file(os.path.join(old, "我的说明.txt")) == user_before)
        backups = []
        bdir = os.path.join(old, "_升级备份")
        if os.path.isdir(bdir):
            for name in os.listdir(bdir):
                d = os.path.join(bdir, name)
                if os.path.isdir(d):
                    backups.append(d)
        ok("动手前已生成关键数据备份", bool(backups) and os.path.isfile(os.path.join(backups[0], "data", "library.db")) and os.path.isfile(os.path.join(backups[0], "config.json")), backups)

        # 升级后真实启动：旧书/进度/书签/设置都应读得到
        proc, base, log = start_server(old, port)
        st, raw = http(base, "GET", "/api/books?pageSize=100")
        books = json.loads(raw.decode("utf-8")).get("items", [])
        ok("升级后服务启动且旧书仍在", st == 200 and any(b["id"] == bid for b in books), len(books))
        st, raw = http(base, "GET", "/api/auth/state")
        csrf2 = json.loads(raw.decode("utf-8")).get("auth", {}).get("csrf", "")
        st, raw = http(base, "GET", "/api/book/%s" % bid)
        detail_txt = raw.decode("utf-8", errors="replace")
        ok("升级后书签与进度仍在", st == 200 and "升级前书签" in detail_txt and ("33.3" in detail_txt or "1" in detail_txt), detail_txt[:120])
        st, raw = http(base, "GET", "/api/settings/prefs")
        prefs = json.loads(raw.decode("utf-8")).get("prefs", {})
        ok("升级后旧设置保留(阅读/主题/备份/功能开关)",
           st == 200 and prefs.get("reading", {}).get("fontSize") == 26
           and prefs.get("reading", {}).get("lineHeight") == 2.1
           and prefs.get("shelf", {}).get("theme") == "dark"
           and prefs.get("library", {}).get("backupKeep") == 9
           and prefs.get("features", {}).get("reader_tts") is False, prefs)
        ok("旧 theme_switch 键被安全忽略且不清空设置",
           "theme_switch" not in (prefs.get("features") or {}) and prefs.get("reading", {}).get("fontSize") == 26, prefs.get("features"))
        # 再保存一次设置，其他旧值仍不丢
        st4, _ = http(base, "POST", "/api/settings/prefs", {"shelf": {"density": "loose"}}, csrf2)
        st, raw = http(base, "GET", "/api/settings/prefs")
        prefs2 = json.loads(raw.decode("utf-8")).get("prefs", {})
        ok("升级后再次保存设置不影响旧偏好", st4 == 200 and prefs2.get("reading", {}).get("fontSize") == 26 and prefs2.get("shelf", {}).get("density") == "loose" and prefs2.get("library", {}).get("backupKeep") == 9, prefs2)
        stop_server(proc, log)
        proc, log = None, None

        # ---------- A2. 新版接管旧数据（旧目录保留，可删除） ----------
        old2 = os.path.join(tmp, "接管旧版", "星流书阁")
        new2 = os.path.join(tmp, "接管新版", "星流书阁")
        copy_program(old2); copy_program(new2)
        os.makedirs(os.path.join(old2, "data", "covers"))
        os.makedirs(os.path.join(old2, "data", "cache", "engines"))
        with open(os.path.join(old2, "data", "library.db"), "wb") as f:
            f.write(b"SQLITE-FAKE-DB")
        with open(os.path.join(old2, "data", "fulltext.db"), "wb") as f:
            f.write(b"BIG-FTS-CACHE")
        with open(os.path.join(old2, "data", "overview_cache.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        with open(os.path.join(old2, "data", "covers", "c.jpg"), "wb") as f:
            f.write(b"cover")
        with open(os.path.join(old2, "data", "cache", "engines", "x"), "wb") as f:
            f.write(b"cache")
        with open(os.path.join(old2, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"library_dir": os.path.join(old2, "books"), "port": 8765}, f, ensure_ascii=False)
        with open(os.path.join(old2, "server.py"), "a", encoding="utf-8") as f:
            f.write("\n# OLD-ONLY\n")
        old2_server_before = sha_file(os.path.join(old2, "server.py"))
        old2_data_before = tree_hashes(os.path.join(old2, "data"))
        r_take = subprocess.run([sys.executable, UPGRADE, "--new", new2, "--old", old2, "--yes", "--takeover"],
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
        tout = r_take.stdout + r_take.stderr
        ok("新版接管旧数据执行成功", r_take.returncode == 0 and "接管完成" in tout, tout[-200:])
        ok("接管模式不改动旧目录", sha_file(os.path.join(old2, "server.py")) == old2_server_before and tree_hashes(os.path.join(old2, "data")) == old2_data_before)
        ok("接管后新目录有 data/config", os.path.isfile(os.path.join(new2, "data", "library.db")) and os.path.isfile(os.path.join(new2, "config.json")) and os.path.isfile(os.path.join(new2, "data", "covers", "c.jpg")))
        ok("接管模式跳过可重建全文索引/缓存", not os.path.exists(os.path.join(new2, "data", "fulltext.db")) and not os.path.exists(os.path.join(new2, "data", "cache")) and not os.path.exists(os.path.join(new2, "data", "overview_cache.json")))
        r_take2 = subprocess.run([sys.executable, UPGRADE, "--new", new2, "--old", old2, "--yes", "--takeover"],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok("新目录已有 data 时接管模式拒绝覆盖", r_take2.returncode != 0, (r_take2.stdout + r_take2.stderr)[-140:])

        # ---------- B. 打包门禁 ----------
        stage = os.path.join(tmp, "stage", "星流书阁")
        copy_program(stage, with_exe=True)
        # 暂存目录里的个人数据应该被排除，不能进 zip
        os.makedirs(os.path.join(stage, "data"))
        with open(os.path.join(stage, "data", "library.db"), "wb") as f:
            f.write(b"fake personal db")
        with open(os.path.join(stage, "config.json"), "w", encoding="utf-8") as f:
            f.write('{"library_dir":"D:/my/private/books"}')
        out_zip = os.path.join(tmp, "dist", "clean.zip")
        rp = subprocess.run([sys.executable, PACKAGE, "--root", stage, "--version", "V-TEST", "--output", out_zip],
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok("干净暂存目录可打包", rp.returncode == 0 and os.path.isfile(out_zip), rp.stdout[-100:] + rp.stderr[-100:])
        if os.path.isfile(out_zip):
            with zipfile.ZipFile(out_zip) as zf:
                names = zf.namelist()
            ok("发布 ZIP 不含 data/ 或 config.json", not any("/data/" in n or n.endswith("/config.json") for n in names), names[:10])
            ok("发布 ZIP 含升级脚本", any(n.endswith("/升级星流书阁.bat") for n in names) and any(n.endswith("/upgrade_portable.py") for n in names))
        # 根目录混入 .db 用户文件 -> 拒绝
        with open(os.path.join(stage, "my_notes.db"), "wb") as f:
            f.write(b"personal db")
        bad_zip = os.path.join(tmp, "dist", "bad.zip")
        rp2 = subprocess.run([sys.executable, PACKAGE, "--root", stage, "--version", "V-TEST", "--output", bad_zip],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok("夹带 .db 个人数据时拒绝打包", rp2.returncode != 0 and "拒绝打包" in (rp2.stdout + rp2.stderr) and not os.path.exists(bad_zip), (rp2.stdout + rp2.stderr)[-160:])
        os.remove(os.path.join(stage, "my_notes.db"))
        os.remove(os.path.join(stage, "星流书阁.exe"))
        rp3 = subprocess.run([sys.executable, PACKAGE, "--root", stage, "--version", "V-TEST", "--output", os.path.join(tmp, "dist", "missing.zip")],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok("缺核心程序文件时拒绝打包", rp3.returncode != 0 and ("缺少" in (rp3.stdout + rp3.stderr) or "中缺少" in (rp3.stdout + rp3.stderr)), (rp3.stdout + rp3.stderr)[-160:])
    finally:
        if proc:
            stop_server(proc, log)
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n==== 结果: %d 项失败 ====" % len(FAIL))
    for f in FAIL:
        print(" - " + f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
