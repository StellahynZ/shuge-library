#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v40 回归：随包 Eruditio / ebook-rs 冷门格式引擎（离线、白板机可跑）。

用法:
    python3 scripts/regression_v40.py

覆盖:
  1) 随包文件：两个引擎的 Linux/Windows 二进制、许可与源码说明存在；engine_info 识别可用；
  2) 冷门格式闭环：用随包 Eruditio 从自建 EPUB 现场生成 LIT/LRF/SNB/TCR/PML/PMLZ/RB/
     TXTZ/HTMLZ/OEB/FBZ，再用 shuge_formats 提取正文并核对中文内容；
  3) 特殊容器：XPS 的 Glyphs@UnicodeString 文字提取；损坏 LIT 给出中文原因且不要求装外部软件；
  4) HTTP 联调：LIT/LRF 入库后可读目录与正文；LRF 通过 /to_epub 转成 EPUB 且内容可读；
  5) 静态约束：shuge_formats 不再走外部转换器，引擎调用不联网。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18817，可用 SHUGE_V40_PORT 覆盖），不触碰其它端口；
  - 不访问外网，样本由仓库自带引擎现场生成；退出码 0 仅全部通过。
"""
import sys, os, json, time, subprocess, signal, tempfile, urllib.request, urllib.error
import zipfile, shutil

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V40_PORT", "18817"))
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
        items = jget(jb).get("items", [])
        if len(items) >= expect:
            return items
        time.sleep(0.5)
    return items


def make_epub(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<dc:title>格式测试书</dc:title><dc:creator>测试作者</dc:creator>'
                   '<dc:language>zh</dc:language><dc:identifier id="id">urn:uuid:12345</dc:identifier>'
                   '</metadata><manifest><item id="ncx" href="toc.ncx" '
                   'media-type="application/x-dtbncx+xml"/><item id="c1" href="c1.xhtml" '
                   'media-type="application/xhtml+xml"/></manifest>'
                   '<spine toc="ncx"><itemref idref="c1"/></spine></package>')
        z.writestr("OEBPS/toc.ncx",
                   '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
                   '<head><meta name="dtb:uid" content="urn:uuid:12345"/></head>'
                   '<docTitle><text>格式测试书</text></docTitle><navMap><navPoint id="n1" playOrder="1">'
                   '<navLabel><text>第一章</text></navLabel><content src="c1.xhtml"/></navPoint></navMap></ncx>')
        z.writestr("OEBPS/c1.xhtml",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>第一章</title></head>'
                   '<body><h1>第一章</h1><p>星流书阁格式测试正文，包含中文与 English words 12345。</p>'
                   '<p>第二段用于确认冷门格式转换后文字仍然可以提取。</p></body></html>')


def main():
    print("临时目录: %s" % tempfile.gettempdir())
    import shuge_engines as ENG
    import shuge_formats as F

    # ---------- 1. 随包文件与静态约束 ----------
    fmt = open(os.path.join(REPO, "shuge_formats.py"), encoding="utf-8").read()
    eng_src = open(os.path.join(REPO, "shuge_engines.py"), encoding="utf-8").read()
    ok("shuge_formats 不再查找外部转换器", "ebook-convert" not in fmt and "soffice" not in fmt and "external_convert" not in fmt)
    ok("shuge_engines 不引入联网客户端", all(k not in eng_src for k in ("urllib", "requests", "http.client", "socket")))
    need = [
        "shuge_engines.py",
        "vendor/eruditio/LICENSE", "vendor/eruditio/README.txt",
        "vendor/eruditio/linux-x64/eruditio-convert", "vendor/eruditio/win64/eruditio-convert.exe",
        "vendor/ebook-rs/LICENSE", "vendor/ebook-rs/README.txt",
        "vendor/ebook-rs/linux-x64/ebook-rs", "vendor/ebook-rs/win64/ebook-rs.exe",
    ]
    missing = [p for p in need if not os.path.isfile(os.path.join(REPO, *p.split("/")))]
    ok("两个随包引擎的 Linux/Windows 二进制与许可齐全", not missing, missing)
    if not missing:
        sizes_ok = all(os.path.getsize(os.path.join(REPO, *p.split("/"))) > 100000
                       for p in need if p.endswith(("eruditio-convert", "eruditio-convert.exe", "ebook-rs", "ebook-rs.exe")))
        ok("随包引擎二进制体量正常", sizes_ok)
    info = ENG.engine_info()
    ok("engine_info 识别两个引擎可用", info.get("eruditio", {}).get("available") and info.get("ebook-rs", {}).get("available"), info)

    tmp = tempfile.mkdtemp(prefix="shuge_v40_")
    try:
        eruditio = ENG.engine_path("eruditio")
        src = os.path.join(tmp, "src.epub")
        make_epub(src)

        # ---------- 2. 冷门格式闭环 ----------
        exts = ["lit", "lrf", "snb", "tcr", "pml", "pmlz", "rb", "txtz", "htmlz", "oeb", "fbz"]
        made = {}
        for ext in exts:
            out = os.path.join(tmp, "out." + ext)
            try:
                r = subprocess.run([eruditio, src, out], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=60)
                if r.returncode == 0 and os.path.isfile(out) and os.path.getsize(out) > 50:
                    made[ext] = out
            except Exception:
                pass
        ok("随包引擎可现场生成 11 种冷门格式样本", len(made) == len(exts), "缺少 %s" % [e for e in exts if e not in made])

        # 可重建抽取缓存：第二次同文件应命中，缓存不写书库/不进备份
        cache_dir = os.path.join(tmp, "engine_cache")
        try:
            ENG.set_cache_dir(cache_dir)
            if "lrf" in made:
                r1 = ENG.convert_to_text("eruditio", made["lrf"], "lrf")
                r2 = ENG.convert_to_text("eruditio", made["lrf"], "lrf")
                cinfo = ENG.cache_info()
                ok("引擎抽取缓存命中且生成缓存文件",
                   r1.get("cache_hit") is not True and r2.get("cache_hit") is True and
                   cinfo.get("files", 0) >= 1 and cinfo.get("bytes", 0) > 0, (r1.get("cache_hit"), r2.get("cache_hit"), cinfo))
                ok("引擎缓存可清空重建", ENG.cache_clear() >= 1 and ENG.cache_info().get("files") == 0, ENG.cache_info())
        finally:
            ENG.set_cache_dir("")

        # AZW4 分块切 PDF：前后垃圾不进入 PDF，且不整文件读入
        azw4 = os.path.join(tmp, "test.azw4")
        with open(azw4, "wb") as f:
            f.write(b"HEADER" * 20000 + b"%PDF-1.4\n" + b"x" * 20000 + b"\n%%EOF" + b"TAIL" * 20000)
        try:
            pdf_path, pdf_td = ENG.extract_azw4_pdf(azw4)
            try:
                pdata = open(pdf_path, "rb").read()
                ok("AZW4 流式切出内嵌 PDF 且不含前后垃圾",
                   pdata.startswith(b"%PDF-1.4") and pdata.endswith(b"%%EOF") and b"HEADER" not in pdata and b"TAIL" not in pdata,
                   (len(pdata), pdata[:10], pdata[-8:]))
            finally:
                shutil.rmtree(pdf_td, ignore_errors=True)
        except Exception as e:
            ok("AZW4 流式切出内嵌 PDF 且不含前后垃圾", False, str(e)[:160])

        for ext, path in made.items():
            try:
                res = F.extract_book_text(path, ext)
                text = res.get("text") or ""
                ok("提取 .%s 正文并保留中文内容" % ext,
                   "星流书阁格式测试正文" in text and res.get("engine", "").startswith("内置"),
                   "%s | %r" % (res.get("engine"), text[:80]))
            except Exception as e:
                ok("提取 .%s 正文并保留中文内容" % ext, False, str(e)[:160])

        # 真实 DMG 样本不在仓库时跳过；存在则验证 DRM 拒绝口径
        beauty = "/tmp/realsamples/beauty.lit"
        if os.path.isfile(beauty):
            try:
                F.extract_book_text(beauty, "lit")
                ok("带 DRM 的 LIT 不破解", False, "未拒绝")
            except Exception as e:
                msg = str(e)
                ok("带 DRM 的 LIT 明确拒绝且提示不破解", "DRM" in msg and "不破解" in msg, msg[:150])

        # ---------- 3. 特殊容器与坏文件 ----------
        xps = os.path.join(tmp, "page.xps")
        with zipfile.ZipFile(xps, "w") as z:
            z.writestr("FixedDocumentSequence.fdseq", "<FixedDocumentSequence/>")
            z.writestr("Documents/1/Pages/1.fpage",
                       '<FixedPage xmlns="http://schemas.microsoft.com/xps/2005/06">'
                       '<Glyphs UnicodeString="XPS 中文文字提取测试" /></FixedPage>')
            z.writestr("Documents/1/Pages/2.fpage",
                       '<FixedPage xmlns="http://schemas.microsoft.com/xps/2005/06">'
                       '<Glyphs UnicodeString="第二页内容" /></FixedPage>')
        try:
            xr = F.extract_book_text(xps, "xps")
            ok("XPS Glyphs 文字提取两页中文", "XPS 中文文字提取测试" in xr["text"] and "第二页内容" in xr["text"], xr)
        except Exception as e:
            ok("XPS Glyphs 文字提取两页中文", False, str(e)[:160])

        bad = os.path.join(tmp, "bad.lit")
        open(bad, "wb").write(b"ITOLITLS" + b"\x00" * 64)
        try:
            F.extract_book_text(bad, "lit")
            ok("损坏 LIT 明确拒绝", False, "未抛错")
        except Exception as e:
            msg = str(e)
            ok("损坏 LIT 给出中文原因且不要求安装外部软件",
               any(k in msg for k in ("无法", "损坏", "提取", "内置", "空")) and
               "请安装" not in msg and "calibre" not in msg.lower(), msg[:150])

        # ---------- 4. HTTP 联调 ----------
        lib = os.path.join(tmp, "library")
        data = os.path.join(tmp, "data")
        os.makedirs(lib, exist_ok=True)
        os.makedirs(data, exist_ok=True)
        if "lit" in made:
            shutil.copyfile(made["lit"], os.path.join(lib, "冷门格式书.lit"))
        if "lrf" in made:
            shutil.copyfile(made["lrf"], os.path.join(lib, "待转EPUB.lrf"))
        open(os.path.join(lib, "损坏格式书.lit"), "wb").write(b"ITOLITLS" + b"\x00" * 64)
        start_instance(PORT, lib, data, tmp)
        try:
            admin = Client("http://127.0.0.1:%d" % PORT)
            st, bb = admin.req("GET", "/api/bootstrap", csrf=False)
            boot = jget(bb)
            admin.csrf = (boot.get("auth") or {}).get("csrf") or ""
            ok("取到本机管理员 CSRF", bool(admin.csrf))
            items = wait_books(admin, 3)
            by_name = {b.get("name"): b for b in items}
            ok("冷门格式文件全部入库", len(items) >= 3 and "冷门格式书.lit" in by_name and "待转EPUB.lrf" in by_name,
               "实际 %d 本: %s" % (len(items), sorted(by_name)[:10]))

            if "冷门格式书.lit" in by_name:
                bid = by_name["冷门格式书.lit"]["id"]
                ok("LIT 入库后未被标为损坏", by_name["冷门格式书.lit"].get("broken") is False, by_name["冷门格式书.lit"])
                st, b = admin.req("GET", "/api/book/%s/toc" % bid, csrf=False)
                ok("HTTP LIT 目录可读", st == 200 and jget(b).get("total") == 1, jget(b))
                st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
                ok("HTTP LIT 正文可读且含中文", st == 200 and "星流书阁格式测试正文" in (jget(b).get("text") or ""), (st, jget(b)))
                cdir = os.path.join(data, "cache", "engines")
                ok("HTTP 解析结果落入 data/cache/engines 可重建缓存",
                   os.path.isdir(cdir) and len(os.listdir(cdir)) >= 1, cdir)

            if "待转EPUB.lrf" in by_name:
                bid = by_name["待转EPUB.lrf"]["id"]
                st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
                ok("HTTP LRF 正文可读", st == 200 and "星流书阁格式测试正文" in (jget(b).get("text") or ""), (st, jget(b)))
                st, b = admin.req("POST", "/api/book/%s/to_epub" % bid, {})
                j = jget(b)
                ok("HTTP LRF 转 EPUB 成功并返回相对路径", st == 200 and j.get("ok") is True and str(j.get("relpath") or "").startswith("_已转换/"), j)
                epub_out = os.path.join(lib, *str(j.get("relpath") or "").split("/"))
                ok("HTTP LRF 转出的 EPUB 文件真实存在", os.path.isfile(epub_out) and os.path.getsize(epub_out) > 500, epub_out)
                if os.path.isfile(epub_out):
                    try:
                        with zipfile.ZipFile(epub_out) as ez:
                            joined = b"".join(ez.read(n) for n in ez.namelist()
                                              if n.lower().endswith((".xhtml", ".html", ".htm")))
                        html_text = joined.decode("utf-8", "ignore")
                        ok("HTTP 转出的 EPUB 含中文正文", "星流书阁格式测试正文" in html_text, html_text[:120])
                    except Exception as e:
                        ok("HTTP 转出的 EPUB 含中文正文", False, repr(e))

            if "损坏格式书.lit" in by_name:
                bid = by_name["损坏格式书.lit"]["id"]
                st, b = admin.req("POST", "/api/book/%s/to_epub" % bid, {})
                j = jget(b)
                ok("HTTP 损坏 LIT 转 EPUB 返回书籍错误信封", st == 400 and j.get("code") in ("SH-BOOK-002", "SH-BOOK-003"), j)
                msg = str(j.get("message") or j.get("error") or "")
                ok("HTTP 转换错误信封带中文原因且无堆栈", ("失败" in msg or "无法" in msg or "损坏" in msg) and "traceback" not in msg.lower(), msg[:150])
        finally:
            stop_all()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n==== v40 回归结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if FAIL:
        print("失败项: " + ", ".join(FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
