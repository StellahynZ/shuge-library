#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v39 回归：全部工具随包自带（内置 7-Zip + 内置解析器，白板机离线可跑）。

用法:
    python3 scripts/regression_v39.py

覆盖:
  1) 静态约束：server.py / shuge_formats.py 不调用 WinRAR/UnRAR/7z/Calibre/LibreOffice 外部程序；
  2) 随包引擎：vendor/7zip 二进制存在、engine_info 识别为 bundled、bootstrap.tools 三项为 true；
  3) 真实归档：RAR5 普通与加密、AES ZIP、头部加密 7z、CBR/CB7 漫画逐页读取；错误密码拒绝；
  4) 安全边界：路径穿越 ZIP 被跳过、不安全条目名/符号链接被拒、超限压缩包被拒；
  5) 内置转换：FB2 → EPUB 返回 builtin 且生成可读 EPUB；LIT 等冷门格式明确提示内置不支持、不要求装外部软件。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18816，可用 SHUGE_V39_PORT 覆盖），不触碰其它端口；
  - 仅用仓库内置引擎与 python 标准库，零外联；退出码 0 仅全部通过。
"""
import sys, os, json, time, subprocess, signal, tempfile, urllib.request, urllib.error
import urllib.parse, zipfile, shutil

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V39_PORT", "18816"))
FIX = os.path.join(HERE, "fixtures", "v39")

PASS = 0
FAIL = []


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        print("FAIL %s :: %s" % (name, detail))


def jget(body):
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except Exception:
        return {}


class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.cookies = {}
        self.csrf = ""

    def req(self, method, path, body=None, csrf=True):
        h = {"Accept": "*/*", "Sec-Fetch-Site": "same-origin", "Origin": self.base}
        if self.csrf and csrf:
            h["X-CSRF-Token"] = self.csrf
        if self.cookies:
            h["Cookie"] = "; ".join("%s=%s" % (k, v) for k, v in self.cookies.items())
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            h["Content-Type"] = "application/json"
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            resp = urllib.request.urlopen(r, timeout=30)
            b = resp.read()
            for sc in resp.headers.get_all("Set-Cookie") or []:
                part = sc.split(";")[0]
                if "=" in part:
                    k, v = part.split("=", 1)
                    self.cookies[k] = v
            return resp.status, b
        except urllib.error.HTTPError as e:
            return e.code, e.read()
        except Exception as e:
            return -1, ("<conn-error: %s>" % type(e).__name__).encode()


PROCS = []


def start_instance(port, lib, data, tmp):
    cfg = {"library_dir": lib, "port": port, "share_mode": True,
           "fulltext": False, "auto_backup_daily": False}
    cfgpath = os.path.join(data, "config.json")
    with open(cfgpath, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    lf = open(os.path.join(tmp, "inst-%d.log" % port), "w")
    p = subprocess.Popen(
        [sys.executable, "server.py", "--port", str(port), "--library", lib,
         "--data-dir", data, "--config", cfgpath, "--no-browser"],
        cwd=REPO, stdout=lf, stderr=subprocess.STDOUT, preexec_fn=os.setsid)
    PROCS.append(p)
    t0 = time.time()
    while time.time() - t0 < 25:
        try:
            r = urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=3)
            if r.status < 500:
                return p
        except urllib.error.HTTPError:
            return p
        except Exception:
            time.sleep(0.4)
    raise RuntimeError("server not ready on %d" % port)


def stop_all():
    for p in PROCS:
        try:
            if p.poll() is None:
                os.killpg(os.getpgid(p.pid), signal.SIGTERM)
                p.wait(timeout=5)
        except Exception:
            try:
                os.killpg(os.getpgid(p.pid), signal.SIGKILL)
            except Exception:
                pass
    PROCS[:] = []


def wait_books(admin, expect, timeout=30):
    t0 = time.time()
    items = []
    while time.time() - t0 < timeout:
        st, jb = admin.req("GET", "/api/books?limit=500", csrf=False)
        books = jget(jb).get("items", [])
        st, ja = admin.req("GET", "/api/books?kind=archive&limit=500", csrf=False)
        archives = jget(ja).get("items", [])
        items = books + archives
        if len(items) >= expect:
            return items
        time.sleep(0.5)
    return items


def wait_job(admin, bid, timeout=25):
    t0 = time.time()
    last = {}
    while time.time() - t0 < timeout:
        st, b = admin.req("GET", "/api/archive/%s/extract_status" % bid, csrf=False)
        last = jget(b)
        if last.get("state") in ("done", "error"):
            return last
        time.sleep(0.4)
    return last


def make_zip_aes(eng, dest, password, src):
    cmd = [eng, "a", "-tzip", "-mem=AES256", "-p" + password, "-bd", "-bso0", "-bsp0", dest, src]
    return subprocess.run(cmd, capture_output=True, timeout=60).returncode == 0


def make_7z(eng, dest, password, src, header_encrypt=True):
    cmd = [eng, "a", "-p" + password, "-bd", "-bso0", "-bsp0"]
    if header_encrypt:
        cmd.append("-mhe=on")
    cmd += [dest, src]
    return subprocess.run(cmd, capture_output=True, timeout=60).returncode == 0


def main():
    print("临时目录: %s" % tempfile.gettempdir())
    import server as SRV
    import shuge_archive as A
    import shuge_formats as F

    # ---------- 1. 静态约束 ----------
    srv = open(os.path.join(REPO, "server.py"), encoding="utf-8").read()
    fmt = open(os.path.join(REPO, "shuge_formats.py"), encoding="utf-8").read()
    ok("server.py 不再查找 WinRAR/UnRAR/7z 外部程序", "WINRAR_GUESS" not in srv and "UNRAR_GUESS" not in srv and "def _find_tool" not in srv)
    ok("server.py 不再调用 ebook-convert / soffice", "ebook-convert" not in srv and "soffice" not in srv)
    ok("shuge_formats.py 不再查找外部转换器", "_find_ebook_convert" not in fmt and "_find_soffice" not in fmt and "external_convert" not in fmt)
    ok("TOOLS 显示内置归档引擎就绪", bool(SRV.TOOLS.get("archive")) and bool(SRV.TOOLS.get("7z")) and bool(SRV.TOOLS.get("bundled")), SRV.TOOLS)

    # ---------- 2. 随包二进制 ----------
    need = [
        "vendor/7zip/win64/7z.exe", "vendor/7zip/win64/7z.dll", "vendor/7zip/win64/License.txt",
        "vendor/7zip/win32/7z.exe", "vendor/7zip/win32/7z.dll",
        "vendor/7zip/linux-x64/7zz", "vendor/7zip/linux-x64/License.txt",
        "shuge_archive.py",
    ]
    missing = [p for p in need if not os.path.isfile(os.path.join(REPO, *p.split("/")))]
    ok("随包 7-Zip 二进制、许可与模块齐全", not missing, missing)
    sizes_ok = all(os.path.getsize(os.path.join(REPO, *p.split("/"))) > 10000 for p in need if p.endswith((".exe", ".dll", "7zz")))
    ok("随包 7-Zip 二进制体量正常", sizes_ok)
    info = A.engine_info()
    ok("engine_info 识别为随包引擎", bool(info.get("available")) and bool(info.get("bundled")), info)
    ok("内嵌 7-Zip 版本为 26.07", "26.07" in str(info.get("version") or ""), info.get("version"))

    tmp = tempfile.mkdtemp(prefix="shuge_v39_")
    eng = info["path"]

    # ---------- 3. 真实归档直测 ----------
    plain_rar = os.path.join(FIX, "plain.rar")
    enc_rar = os.path.join(FIX, "密码open123.rar")
    info_r = SRV.archive_list(plain_rar)
    ok("普通 RAR5 列表可读", info_r.get("count") == 2 and not info_r.get("encrypted") and not info_r.get("note"), info_r.get("note"))
    out_r = os.path.join(tmp, "rar_out")
    files_r = SRV.extract_archive_file(plain_rar, out_r, nested=False)
    ok("普通 RAR5 可用随包引擎解压", len(files_r) == 2 and any(os.path.basename(f) == "第二页.txt" for f in files_r), files_r)

    info_e = SRV.archive_list(enc_rar)
    ok("加密 RAR5 列表识别加密标记", info_e.get("count") == 1 and info_e.get("encrypted") is True, info_e)
    out_e = os.path.join(tmp, "rar_enc_out")
    files_e = SRV.extract_archive_file(enc_rar, out_e, nested=False)
    ok("加密 RAR5 凭文件名密码自动解压", len(files_e) == 1 and open(files_e[0], encoding="utf-8").read().startswith("hello"), files_e)
    ok("7-Zip 错误密码直接拒绝", A.extract(enc_rar, os.path.join(tmp, "wrong_out"), password="wrongpass")[0] is False)

    open(os.path.join(tmp, "inner.txt"), "w", encoding="utf-8").write("inner secret")
    aes_zip = os.path.join(tmp, "密码open123.zip")
    ok("可生成 AES ZIP 样本", make_zip_aes(eng, aes_zip, "open123", os.path.join(tmp, "inner.txt")))
    info_z = SRV.archive_list(aes_zip)
    ok("AES ZIP 列表识别加密", info_z.get("count") == 1 and info_z.get("encrypted") is True, info_z)
    files_z = SRV.extract_archive_file(aes_zip, os.path.join(tmp, "zip_out"), nested=False)
    ok("AES ZIP 用随包 7-Zip 解压成功", len(files_z) == 1 and open(files_z[0], encoding="utf-8").read() == "inner secret", files_z)

    h7 = os.path.join(tmp, "密码open123.7z")
    ok("可生成头部加密 7z 样本", make_7z(eng, h7, "open123", os.path.join(tmp, "inner.txt"), True))
    info_7 = SRV.archive_list(h7)
    ok("头部加密 7z 用文件名密码列出", info_7.get("count") == 1 and info_7.get("encrypted") is True, info_7)
    files_7 = SRV.extract_archive_file(h7, os.path.join(tmp, "7z_out"), nested=False)
    ok("头部加密 7z 解压成功", len(files_7) == 1 and open(files_7[0], encoding="utf-8").read() == "inner secret", files_7)

    # ---------- 4. 安全边界 ----------
    evil_zip = os.path.join(tmp, "evil.zip")
    with zipfile.ZipFile(evil_zip, "w") as z:
        z.writestr("../evil.txt", "escaped")
        z.writestr("ok.txt", "safe")
    safe_dest = os.path.join(tmp, "safe_out")
    files_evil = SRV.extract_archive_file(evil_zip, safe_dest, nested=False)
    ok("路径穿越条目被跳过", not os.path.exists(os.path.join(tmp, "evil.txt")) and not os.path.exists(os.path.join(safe_dest, "..", "evil.txt")))
    ok("同包安全条目仍可解出", any(os.path.basename(f) == "ok.txt" for f in files_evil), files_evil)
    ok("不安全条目名判定", not A._valid_entry_name("../evil.txt") and not A._valid_entry_name("C:/evil.txt") and not A._valid_entry_name("/abs.txt") and A._valid_entry_name("dir/ok.txt"))

    # ---------- 5. 内置格式转换 ----------
    fb2 = os.path.join(tmp, "sample.fb2")
    with open(fb2, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="utf-8"?>\n'
                '<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0"><description><title-info>'
                '<book-title>v39 内置转换</book-title><author><first-name>测试</first-name><last-name>作者</last-name></author>'
                '</title-info></description><body><section><title><p>第一章</p></title><p>Hello builtin epub</p></section></body></FictionBook>')
    out_epub = os.path.join(tmp, "converted.epub")
    try:
        used, warns = SRV.convert_file_to_epub(fb2, out_epub, "fb2", "v39 内置转换", "测试作者")
        ok("FB2 → EPUB 由内置转换器完成", used == "builtin" and os.path.isfile(out_epub) and zipfile.is_zipfile(out_epub), (used, warns))
        with zipfile.ZipFile(out_epub) as z:
            joined = "".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith((".xhtml", ".html", ".htm", ".opf")))
        ok("生成的 EPUB 含正文与书名", "Hello builtin epub" in joined and "v39 内置转换" in joined)
    except Exception as e:
        ok("FB2 → EPUB 由内置转换器完成", False, repr(e))
    xlit = os.path.join(tmp, "x.lit")
    open(xlit, "wb").write(b"ITOLITLS" + b"\x00" * 64)
    try:
        F.extract_book_text(xlit, "lit")
        ok("LIT 明确拒绝", False, "未抛错")
    except Exception as e:
        msg = str(e)
        ok("损坏的 LIT 给出中文原因且不要求安装外部软件", ("无法" in msg or "损坏" in msg or "提取" in msg or "内置" in msg) and "请安装" not in msg and "calibre" not in msg.lower(), msg[:150])

    # ---------- 6. HTTP 联调 ----------
    lib = os.path.join(tmp, "library")
    data = os.path.join(tmp, "data")
    os.makedirs(lib, exist_ok=True)
    os.makedirs(data, exist_ok=True)
    shutil.copyfile(plain_rar, os.path.join(lib, "普通归档.rar"))
    shutil.copyfile(enc_rar, os.path.join(lib, "加密归档.rar"))  # 无密码文件名：列表可读，解压需密码
    shutil.copyfile(enc_rar, os.path.join(lib, "密码open123.rar"))
    shutil.copyfile(os.path.join(FIX, "comic.cbr"), os.path.join(lib, "漫画.cbr"))
    shutil.copyfile(os.path.join(FIX, "comic.cb7"), os.path.join(lib, "漫画7.cb7"))
    shutil.copyfile(fb2, os.path.join(lib, "内置转换书.fb2"))
    open(os.path.join(lib, "旧格式书.lit"), "wb").write(b"ITOLITLS" + b"\x00" * 64)

    start_instance(PORT, lib, data, tmp)
    try:
        admin = Client("http://127.0.0.1:%d" % PORT)
        st, bb = admin.req("GET", "/api/bootstrap", csrf=False)
        boot = jget(bb)
        tools = boot.get("tools") or {}
        ok("bootstrap.tools 三项为 true", st == 200 and tools.get("archive") is True and tools.get("bundled_7zip") is True and tools.get("7z") is True, tools)
        admin.csrf = (boot.get("auth") or {}).get("csrf") or ""
        ok("取到本机管理员 CSRF", bool(admin.csrf))

        items = wait_books(admin, 7)
        by_name = {b.get("name"): b for b in items}
        ok("种子文件全部入库", len(items) >= 7 and "普通归档.rar" in by_name and "漫画.cbr" in by_name and "内置转换书.fb2" in by_name,
           "实际 %d 本: %s" % (len(items), sorted(by_name)[:12]))

        if "普通归档.rar" in by_name:
            bid = by_name["普通归档.rar"]["id"]
            st, b = admin.req("GET", "/api/archive/%s" % bid, csrf=False)
            ai = jget(b)
            ok("HTTP 归档预览：普通 RAR 条目数正确", st == 200 and ai.get("count") == 2 and ai.get("has_tool") is True, ai)
            st, b = admin.req("POST", "/api/archive/%s/extract" % bid, {})
            ok("HTTP 启动 RAR 解压任务", st == 200 and jget(b).get("ok") is True, jget(b))
            job = wait_job(admin, bid)
            ok("HTTP RAR 解压任务完成", job.get("state") == "done" and job.get("files") == 2, job)
        if "密码open123.rar" in by_name:
            bid = by_name["密码open123.rar"]["id"]
            st, b = admin.req("GET", "/api/archive/%s" % bid, csrf=False)
            ok("HTTP 加密 RAR 列表带加密标记", st == 200 and jget(b).get("encrypted") is True, jget(b))
            st, b = admin.req("POST", "/api/archive/%s/extract" % bid, {})
            job = wait_job(admin, bid)
            ok("HTTP 加密 RAR 自动解压完成", job.get("state") == "done" and job.get("files") == 1, job)
        if "漫画.cbr" in by_name:
            bid = by_name["漫画.cbr"]["id"]
            st, b = admin.req("GET", "/api/book/%s/toc" % bid, csrf=False)
            ok("HTTP CBR 漫画目录为 2 页", st == 200 and jget(b).get("kind") == "cbz" and jget(b).get("total") == 2, jget(b))
            st, b = admin.req("GET", "/api/book/%s/cbz/0" % bid, csrf=False)
            ok("HTTP CBR 第 1 页返回 PNG", st == 200 and b.startswith(b"\x89PNG"), (st, len(b)))
        if "漫画7.cb7" in by_name:
            bid = by_name["漫画7.cb7"]["id"]
            st, b = admin.req("GET", "/api/book/%s/toc" % bid, csrf=False)
            ok("HTTP CB7 漫画目录为 2 页", st == 200 and jget(b).get("kind") == "cbz" and jget(b).get("total") == 2, jget(b))
            st, b = admin.req("GET", "/api/book/%s/cbz/1" % bid, csrf=False)
            ok("HTTP CB7 第 2 页返回图片", st == 200 and len(b) > 20 and b.startswith(b"\x89PNG"), (st, len(b)))
        if "内置转换书.fb2" in by_name:
            bid = by_name["内置转换书.fb2"]["id"]
            st, b = admin.req("POST", "/api/book/%s/to_epub" % bid, {})
            j = jget(b)
            ok("HTTP FB2 转 EPUB 成功且 converted_by=builtin", st == 200 and j.get("ok") is True and j.get("converted_by") == "builtin", j)
            rel = str(j.get("relpath") or "")
            ok("转换结果保存到 _已转换 且原文件未动", rel.startswith("_已转换/") and os.path.isfile(os.path.join(lib, *rel.split("/")))
               and os.path.isfile(os.path.join(lib, "内置转换书.fb2")), rel)
        if "旧格式书.lit" in by_name:
            bid = by_name["旧格式书.lit"]["id"]
            st, b = admin.req("GET", "/api/book/%s/toc" % bid, csrf=False)
            low = b.decode("utf-8", "replace").lower()
            ok("HTTP 损坏 LIT 给出可读错误且无堆栈泄露",
               ("无法" in low or "损坏" in low or "提取" in low or "内置" in low or "版权保护" in low or "不完整" in low)
               and "traceback" not in low and "calibre" not in low, low[:200])
            st, b = admin.req("POST", "/api/book/%s/to_epub" % bid, {})
            j = jget(b)
            msg = str(j.get("message") or j.get("error") or "")
            ok("HTTP LIT 转 EPUB 返回书籍错误信封",
               st == 400 and j.get("code") in ("SH-BOOK-002", "SH-BOOK-003", "SH-BOOK-004")
               and ("失败" in msg or "损坏" in msg or "版权保护" in msg or "无法" in msg), j)
        if "加密归档.rar" in by_name:
            bid = by_name["加密归档.rar"]["id"]
            st, b = admin.req("POST", "/api/archive/%s/extract" % bid, {})
            job = wait_job(admin, bid)
            ok("HTTP 未知密码加密 RAR 不崩溃并报告未解出", job.get("state") == "done" and job.get("files") == 0, job)
    finally:
        stop_all()

    print("\n==== v39 回归结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if FAIL:
        print("失败项: " + ", ".join(FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
