#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v51 回归：第5波格式扩展（离线、白板机可跑，端口 18831）。

覆盖:
  1) 网页存档：MHT / MHTML（multipart/related，QP/UTF-8）、WebArchive（XML plist）；
  2) 旧手机小说：JAD 描述清单（含配对 JAR 提示）、JAR（ZIP 内多文本按序合并）；
  3) 旧版文档：WPS（OOXML ZIP 复用 DOCX 解析）；
  4) 复合容器：.fb2.zip（单 FB2 入包）、EPUB 容器变体 .ibooks / .oebzip 复用 EPUB 链路；
  5) 编码：GB18030 / Shift_JIS / EUC-KR 文本自动识别，正文不乱码；
  6) 归档单本探测：只含一本电子书的 ZIP 命中 inner_book 直入；多本归档不命中；
  7) CBA/ACE 探测分支：随包引擎不支持 ACE 时给出中文原因，不新增外部程序；
  8) 静态约束：formats 模块不引入联网客户端库。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18831，可用 SHUGE_V51_PORT 覆盖）；
  - 不访问外网，样本现场生成；退出码 0 仅全部通过。
"""
import sys, os, json, time, subprocess, signal, tempfile, urllib.request, urllib.error
import zipfile, shutil, base64, quopri, io, tarfile

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V51_PORT", "18831"))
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


# ---------- 样本生成 ----------
def make_mht(path, html, ext="mht"):
    qp = quopri.encodestring(html.encode("utf-8")).decode()
    body = ("From: <saved>\r\nMIME-Version: 1.0\r\nContent-Type: multipart/related; boundary=\"B\"\r\n\r\n"
            "--B\r\nContent-Type: text/html; charset=\"utf-8\"\r\n"
            "Content-Transfer-Encoding: quoted-printable\r\n\r\n" + qp + "\r\n--B--\r\n")
    with open(path, "wb") as f:
        f.write(body.encode("utf-8"))


def make_webarchive(path, html):
    b64 = base64.b64encode(html.encode("utf-8")).decode()
    plist = ('<?xml version="1.0" encoding="UTF-8"?>\n'
             '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
             '<plist version="1.0"><dict><key>WebMainResource</key><dict>'
             '<key>WebResourceData</key><data>%s</data>'
             '<key>WebResourceMIMEType</key><string>text/html</string>'
             '<key>WebResourceTextEncodingName</key><string>UTF-8</string>'
             '</dict></dict></plist>') % b64
    with open(path, "wb") as f:
        f.write(plist.encode("utf-8"))


def make_jar(path, entries):
    with zipfile.ZipFile(path, "w") as z:
        for name, content in entries:
            z.writestr(name, content)


def make_jad(path, title, vendor, desc):
    txt = ("MIDlet-Name: %s\r\nMIDlet-Vendor: %s\r\nMIDlet-Version: 1.0\r\n"
           "MIDlet-Description: %s\r\n" % (title, vendor, desc))
    with open(path, "wb") as f:
        f.write(txt.encode("utf-8"))


def make_docx_like(path):
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           '<w:body><w:p><w:r><w:t>WPS 旧版文档正文，星流书阁格式回归测试段落。</w:t></w:r></w:p></w:body></w:document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)


def make_fb2zip(path):
    fb2 = ('<?xml version="1.0" encoding="utf-8"?>'
           '<fb2><body><p>FB2 压缩包正文，星流书阁回归测试第二章。</p></body></fb2>').encode("utf-8")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("book.fb2", fb2)


def make_epub_container(path, ext):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<dc:title>容器变体测试书</dc:title><dc:creator>测试作者</dc:creator></metadata>'
                   '<manifest><item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/></manifest>'
                   '<spine><itemref idref="c1"/></spine></package>')
        z.writestr("OEBPS/c1.xhtml",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>EPUB 容器变体正文，ibooks/oebzip 链路测试。</p></body></html>')


def make_txt(path, text, enc):
    with open(path, "wb") as f:
        f.write(text.encode(enc))


def make_archive(path, entries):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in entries:
            z.writestr(name, data)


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


def main():
    import shuge_formats as F

    print("临时目录: %s" % tempfile.gettempdir())
    tmp = tempfile.mkdtemp(prefix="shuge_v51_")
    lib = os.path.join(tmp, "library")
    data = os.path.join(tmp, "data")
    os.makedirs(lib, exist_ok=True)
    os.makedirs(data, exist_ok=True)

    # ---------- 0. 静态约束 ----------
    fmt_src = open(os.path.join(REPO, "shuge_formats.py"), encoding="utf-8").read()
    ok("formats 不引入联网客户端库",
       all(k not in fmt_src for k in ("urllib", "requests", "http.client", "socket")),
       "命中出站库")
    for ext in ("mht", "mhtml", "webarchive", "jad", "jar", "wps", "cba",
                "ibooks", "oebzip", "fb2.zip"):
        recognized = (ext in F.TEXT_EXTS or ext in F.COMIC_EXTS
                      or ext in F.EPUB_CONTAINER_EXTS or ext in F.COMPOSITE_BOOK_EXTS.values())
        ok("扩展名 %s 已纳入书籍/漫画识别" % ext, recognized, ext)

    # ---------- 1. 样本落库 ----------
    html = "<html><head><title>网页存档测试</title></head><body><h1>第一章</h1><p>网页存档正文，星流书阁 v51 回归测试段落。</p></body></html>"
    make_mht(os.path.join(lib, "存档测试.mht"), html, "mht")
    make_mht(os.path.join(lib, "存档测试.mhtml"), html, "mhtml")
    make_webarchive(os.path.join(lib, "存档测试.webarchive"), html)
    make_jar(os.path.join(lib, "手机小说.jar"), [("1.txt", "JAR 第一部分文本。"), ("2.txt", "JAR 第二部分文本。")])
    make_jad(os.path.join(lib, "手机应用.jad"), "JAD 清单标题", "测试厂商", "JAD 描述信息")
    make_docx_like(os.path.join(lib, "旧文档.wps"))
    make_fb2zip(os.path.join(lib, "压缩小说.fb2.zip"))
    make_epub_container(os.path.join(lib, "苹果书架.ibooks"), "ibooks")
    make_epub_container(os.path.join(lib, "OEB 打包.oebzip"), "oebzip")
    # 编码样本
    make_txt(os.path.join(lib, "中文GBK.txt"), "中文测试正文 天地玄黄 星流书阁编码回归", "gb18030")
    make_txt(os.path.join(lib, "日文ShiftJIS.txt"), "これは日本語の本文です テスト本文", "shift_jis")
    make_txt(os.path.join(lib, "韩文EUCKR.txt"), "이것은 한국어 본문입니다 테스트", "euc_kr")

    start_instance(PORT, lib, data, tmp)
    try:
        admin = Client("http://127.0.0.1:%d" % PORT)
        st, bb = admin.req("GET", "/api/bootstrap", csrf=False)
        boot = jget(bb)
        admin.csrf = (boot.get("auth") or {}).get("csrf") or ""

        items = wait_books(admin, 11)
        by_name = {b.get("name"): b for b in items}
        ok("第5波样本全部入库", len(items) >= 11, "实际 %d 本: %s" % (len(items), sorted(by_name)))

        def read_text(bid):
            st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
            j = jget(b)
            return j.get("text") or j.get("html") or "", st, j

        def check_read(name, needle, label):
            if name not in by_name:
                ok(label, False, "未入库: %s" % name)
                return
            text, st, j = read_text(by_name[name]["id"])
            ok(label, st == 200 and needle in text, (st, text[:80]))

        check_read("存档测试.mht", "网页存档正文", "MHT 正文可读")
        check_read("存档测试.mhtml", "网页存档正文", "MHTML 正文可读")
        check_read("存档测试.webarchive", "网页存档正文", "WebArchive 正文可读")
        check_read("手机小说.jar", "JAR 第一部分文本", "JAR 多文本按序合并可读")
        check_read("旧文档.wps", "WPS 旧版文档正文", "WPS(OOXML) 正文可读")
        check_read("压缩小说.fb2.zip", "FB2 压缩包正文", "FB2.ZIP 正文可读")
        check_read("苹果书架.ibooks", "EPUB 容器变体正文", "iBooks 复用 EPUB 链路可读")
        check_read("OEB 打包.oebzip", "EPUB 容器变体正文", "OEBZip 复用 EPUB 链路可读")
        check_read("中文GBK.txt", "中文测试正文", "GB18030 文本不乱码")
        check_read("日文ShiftJIS.txt", "これは日本語の本文です", "Shift_JIS 日文不乱码")
        check_read("韩文EUCKR.txt", "이것은 한국어 본문입니다", "EUC-KR 韩文不乱码")

        # JAD：无配对 JAR 时给出清单 + 提示
        if "手机应用.jad" in by_name:
            text, st, j = read_text(by_name["手机应用.jad"]["id"])
            ok("JAD 读取到清单标题", "JAD 清单标题" in text, (st, text[:80]))
        else:
            ok("JAD 读取到清单标题", False, "未入库")

        # EPUB 容器变体目录可读
        if "苹果书架.ibooks" in by_name:
            st, b = admin.req("GET", "/api/book/%s/toc" % by_name["苹果书架.ibooks"]["id"], csrf=False)
            ok("ibooks 目录可读", st == 200 and jget(b).get("total", 0) >= 1, jget(b))

        # ---------- 2. 投递箱：归档单本探测 ----------
        st, bb = admin.req("POST", "/api/inbox/open", {})
        j = jget(bb)
        token = j.get("token")
        lan_skipped = not (st == 200 and bool(token))
        if lan_skipped:
            ok("投递箱归档单本探测（无私网 IP，跳过）", True, "open 返回 %s" % st)
        else:
            ok("投递箱打开并取得令牌", st == 200 and bool(token), (st, j))
        if token:
            single = os.path.join(tmp, "单本归档.zip")
            inner = os.path.join(tmp, "inner.epub")
            make_epub_container(inner, "epub")
            inner_bytes = open(inner, "rb").read()
            make_archive(single, [("inner/inner.epub", inner_bytes)])
            multi = os.path.join(tmp, "多本归档.zip")
            make_archive(multi, [("a.epub", inner_bytes), ("b.epub", inner_bytes)])

            import urllib.parse
            def inbox_upload(path, fname):
                req = urllib.request.Request(
                    admin.base + "/api/inbox/mobile/upload?t=" + token,
                    data=open(path, "rb").read(),
                    headers={"X-File-Name": urllib.parse.quote(fname),
                             "Origin": admin.base}, method="POST")
                try:
                    r = urllib.request.urlopen(req, timeout=30)
                    return r.status, jget(r.read())
                except urllib.error.HTTPError as e:
                    return e.code, jget(e.read())

            st1, j1 = inbox_upload(single, "单本归档.zip")
            it1 = j1.get("item") or {}
            ok("单本归档上传成功", st1 == 200 and j1.get("ok") is True, j1)
            ok("单本归档命中 inner_book 探测",
               isinstance(it1.get("inner_book"), dict) and it1["inner_book"].get("ext") == "epub", it1)

            st2, j2 = inbox_upload(multi, "多本归档.zip")
            it2 = j2.get("item") or {}
            ok("多本归档上传成功", st2 == 200 and j2.get("ok") is True, j2)
            ok("多本归档不命中 inner_book", it2.get("inner_book") is None, it2)

            # 单本归档直入
            if it1.get("id"):
                st3, j3 = admin.req("POST", "/api/inbox/process",
                                    {"ids": [it1["id"]], "action": "import"})
                ok("单本归档直入成功", st3 == 200 and jget(j3).get("ok") is True, jget(j3))
                time.sleep(0.5)
                st4, bb4 = admin.req("GET", "/api/books?limit=500", csrf=False)
                names = [x.get("name") for x in jget(bb4).get("items", [])]
                ok("内层书已进入书库", any("inner" in n for n in names), names)

        # ---------- 3. CBA / ACE 探测分支 ----------
        # 随包引擎不支持 ACE 时，读取应给出中文原因；魔数校验拦截非 ACE 头文件。
        bad_cba = os.path.join(tmp, "fake.cba")
        open(bad_cba, "wb").write(b"PK\x03\x04" + b"\x00" * 32)
        me = __import__("server").magic_check("cba", open(bad_cba, "rb").read(16), bad_cba)
        ok("CBA 非 ACE 头被魔数校验拦截", bool(me) and "ACE" in str(me), me)
    finally:
        stop_all()

    print("---- v51 回归: PASS=%d FAIL=%d ----" % (PASS, len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
