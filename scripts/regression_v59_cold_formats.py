#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""星流书阁 v59 回归：冷门格式原生解析 + HTTP 上传/阅读/转 EPUB 端到端。

覆盖:
  1) PML / PMLZ：章节、Unicode \Uxxxx、Windows-1252 \aNNN、\w 分隔、\Fn/\Sd 引用、
     \v 隐藏注释、文末 footnote/sidebar、ZIP/GZIP/BZ2/ZLIB/裸文本容器；
  2) FBZ（ZIP/GZIP/BZ2/ZLIB）、TXTZ（ZIP/GZIP/BZ2/ZLIB）、HTMLZ、OEB（OPF spine 顺序与元数据）；
  3) LRS（Sony BBeB Xylog XML）元数据与段落提取；
  4) 新增扩展名登记：.lrs / .kepub / .azw8 / .kf8 / .mobi8 与 magic_check 一致性；
  5) 损坏容器、超限 ZIP 条目给出中文 FormatError，不退化为空书；
  6) 隔离临时实例上的 HTTP 上传→阅读→转 EPUB 端到端路径。

用法:
    python scripts/regression_v59_cold_formats.py
"""
import bz2
import gzip
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

import shuge_formats as F
import server

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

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


def make_zip(path, files):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in files.items():
            z.writestr(name, body)
    return path


def make_epub_zip(path, title="KEPUB测试书", body="KEPUB 冷门容器正文。"):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">v59-kepub</dc:identifier>'
                   '<dc:title>%s</dc:title><dc:language>zh-CN</dc:language></metadata>'
                   '<manifest><item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/></manifest>'
                   '<spine><itemref idref="c1"/></spine></package>' % title)
        z.writestr("OEBPS/c1.xhtml",
                   '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>正文</title></head>'
                   '<body><h1>第一章</h1><p>%s</p></body></html>' % body)
    return path


# ---------------------------------------------------------------------------
# 单元/解析器用例
# ---------------------------------------------------------------------------
def run_unit(tmp):
    pml = ("\\x\\U7B2C\\U4E00\\U7AE0\\x\n\\i星流书阁\\i 冷门格式测试。\n"
           "\\a151引号\\w=\"80%\"分隔\\q=\"#anchor\"链接文字\\q\n"
           "\\Fn=\"note1\"1\\Fn 脚注引用\\Sd=\"side1\"侧栏引用\\Sd\n"
           "\\v隐藏批注\\v第二段：\\U4E2D\\U6587正文。\n"
           "\\X1第二章正文。\n"
           "<footnote id=\"note1\">这是脚注正文\\U3002</footnote>\n"
           "<sidebar id=\"side1\">这是侧栏正文。</sidebar>")
    pml_path = os.path.join(tmp, "book.pml")
    with open(pml_path, "wb") as f:
        f.write(pml.encode("utf-8"))
    r = F.extract_book_text(pml_path, "pml")
    text = r.get("text", "")
    ok("PML 原生解析 Unicode 与正文",
       "第一章" in text and "冷门格式测试" in text and "正文" in text, text[:120])
    ok("PML \\v 隐藏注释不进入正文", "隐藏批注" not in text, text)
    ok("PML 引擎标记为内置", r.get("engine") == "内置", r.get("engine"))
    ok("PML \\aNNN 按 Windows-1252 映射（\\a151 → 破折号）", "—引号" in text, text)
    ok("PML \\w 分隔与链接/引用命令不残留命令名",
       "分隔" in text and "链接文字" in text and "note1" not in text and "side1" not in text
       and "Fn" not in text and "Sd" not in text and "#anchor" not in text, text)
    ok("PML \\Xn 章节与脚注/侧栏正文保留",
       "第二章正文" in text and "这是脚注正文。" in text and "这是侧栏正文。" in text
       and "<footnote" not in text and "<sidebar" not in text, text)

    pmlz_path = make_zip(os.path.join(tmp, "book.pmlz"), {"content.pml": pml.encode("utf-8")})
    r = F.extract_book_text(pmlz_path, "pmlz")
    ok("PMLZ 从 ZIP 取出 content.pml 并原生解析",
       "星流书阁" in r["text"] and "隐藏批注" not in r["text"], r.get("text", "")[:80])
    for tag, body in (("GZIP", gzip.compress(pml.encode("utf-8"))),
                      ("BZ2", bz2.compress(pml.encode("utf-8"))),
                      ("ZLIB", zlib.compress(pml.encode("utf-8"))),
                      ("裸文本", pml.encode("utf-8"))):
        p = os.path.join(tmp, "pmlz_%s.pmlz" % tag)
        with open(p, "wb") as f:
            f.write(body)
        try:
            r = F.extract_book_text(p, "pmlz")
            ok("PMLZ（%s 变体）可解析" % tag, "第一章" in r["text"], r.get("text", "")[:60])
        except Exception as e:
            ok("PMLZ（%s 变体）可解析" % tag, False, repr(e))
    bad_pmlz = os.path.join(tmp, "bad.pmlz")
    with open(bad_pmlz, "wb") as f:
        f.write(b"\x00\x01\x02not pml at all")
    try:
        F._pml_text(bad_pmlz, "pmlz")
        ok("PMLZ 明显二进制乱码明确报错", False, "未报错")
    except F.FormatError as e:
        ok("PMLZ 明显二进制乱码明确报错", "PML" in str(e), str(e))

    pmlz_pdb = make_zip(os.path.join(tmp, "only_pdb.pmlz"), {"content.pdb": b"\x00" * 128})
    try:
        F._pml_text(pmlz_pdb, "pmlz")
        ok("PMLZ 仅含 PDB 副本时明确报错", False, "未报错")
    except F.FormatError as e:
        ok("PMLZ 仅含 PDB 副本时明确报错", "pml" in str(e).lower(), str(e))

    # ---------- FBZ / TXTZ / HTMLZ / OEB ----------
    fb2 = ('<?xml version="1.0" encoding="utf-8"?>'
           '<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0"><description><title-info>'
           '<book-title>FBZ冷门书</book-title><author><first-name>测试</first-name><last-name>作者</last-name></author>'
           '<lang>zh</lang></title-info></description><body><section><title><p>第一章</p></title>'
           '<p>FBZ 冷门格式正文，包含中文。</p></section></body></FictionBook>').encode("utf-8")
    fbz_path = make_zip(os.path.join(tmp, "book.fbz"), {"content.fb2": fb2})
    r = F.extract_book_text(fbz_path, "fbz")
    ok("FBZ（ZIP）原生解析书名/作者/正文",
       r.get("title") == "FBZ冷门书" and "测试 作者" in r.get("author", "") and "FBZ 冷门格式正文" in r["text"], r)
    for tag, body in (("GZIP", gzip.compress(fb2)), ("BZ2", bz2.compress(fb2)), ("ZLIB", zlib.compress(fb2))):
        p = os.path.join(tmp, "fbz_%s.fbz" % tag)
        with open(p, "wb") as f:
            f.write(body)
        try:
            r = F.extract_book_text(p, "fbz")
            ok("FBZ（%s 变体）也可解析" % tag, "FBZ 冷门格式正文" in r["text"], r.get("text", "")[:60])
        except Exception as e:
            ok("FBZ（%s 变体）也可解析" % tag, False, repr(e))

    txt_body = "TXTZ 冷门文本正文。\n第二段。".encode("utf-8")
    txtz_path = make_zip(os.path.join(tmp, "book.txtz"), {"content.txt": txt_body})
    r = F.extract_book_text(txtz_path, "txtz")
    ok("TXTZ 从 ZIP 取出文本并解析", "TXTZ 冷门文本正文" in r["text"] and r.get("engine") == "内置", r)
    for tag, body in (("GZIP", gzip.compress(txt_body)), ("BZ2", bz2.compress(txt_body)), ("ZLIB", zlib.compress(txt_body))):
        p = os.path.join(tmp, "txtz_%s.txtz" % tag)
        with open(p, "wb") as f:
            f.write(body)
        try:
            r = F.extract_book_text(p, "txtz")
            ok("TXTZ（%s 变体）可解析" % tag, "TXTZ 冷门文本正文" in r["text"], r.get("text", "")[:60])
        except Exception as e:
            ok("TXTZ（%s 变体）可解析" % tag, False, repr(e))

    htmlz_path = make_zip(os.path.join(tmp, "book.htmlz"), {
        "OEBPS/index.html": '<html><head><meta charset="UTF-8"><title>HTMLZ书名</title></head><body><h1>第一章</h1><p>HTMLZ 冷门网页正文。</p></body></html>'.encode("utf-8"),
        "OEBPS/metadata.opf": '<package><metadata><dc:title xmlns:dc="http://purl.org/dc/elements/1.1/">HTMLZ书名</dc:title><dc:creator xmlns:dc="http://purl.org/dc/elements/1.1/">网页作者</dc:creator></metadata></package>'.encode("utf-8"),
    })
    r = F.extract_book_text(htmlz_path, "htmlz")
    ok("HTMLZ 原生解析正文与 OPF 元数据",
       "HTMLZ 冷门网页正文" in r["text"] and r.get("title") == "HTMLZ书名" and r.get("author") == "网页作者", r)

    oeb_path = make_zip(os.path.join(tmp, "book.oeb"), {
        "content.opf": ('<package><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                        '<dc:title>OEB合集</dc:title><dc:creator>OEB作者</dc:creator></metadata>'
                        '<manifest><item id="c1" href="content/c1.xhtml"/><item id="c2" href="content/chapter%202.xhtml"/></manifest>'
                        '<spine><itemref idref="c2"/><itemref idref="missing"/><itemref idref="c1"/></spine></package>').encode("utf-8"),
        "content/c1.xhtml": '<html><body><p>OEB 第一顺序页面。</p></body></html>'.encode("utf-8"),
        "content/chapter 2.xhtml": '<html><body><p>OEB 第二顺序页面。</p></body></html>'.encode("utf-8"),
    })
    r = F.extract_book_text(oeb_path, "oeb")
    p1, p2 = r["text"].find("第二顺序页面"), r["text"].find("第一顺序页面")
    ok("OEB 按 OPF spine 顺序提取正文（含 URL 编码 href）", p1 >= 0 and p2 > p1, r.get("text", ""))
    ok("OEB 解析 OPF 书名/作者", r.get("title") == "OEB合集" and r.get("author") == "OEB作者", r)

    oeb_fallback = make_zip(os.path.join(tmp, "fallback.oeb"), {
        "nav.xhtml": '<html><body><p>导航目录不应进入正文。</p></body></html>'.encode("utf-8"),
        "b.xhtml": '<html><body><p>OEB 回退第二页。</p></body></html>'.encode("utf-8"),
        "a.xhtml": '<html><body><p>OEB 回退第一页。</p></body></html>'.encode("utf-8"),
    })
    r = F.extract_book_text(oeb_fallback, "oeb")
    q1, q2 = r["text"].find("回退第一页"), r["text"].find("回退第二页")
    ok("OEB 无 OPF 时按自然顺序提取且跳过 nav",
       q1 >= 0 and q2 > q1 and "导航目录" not in r["text"] and any("spine" in w for w in r.get("warnings", [])),
       (r.get("text", ""), r.get("warnings")))

    # ---------- LRS ----------
    lrs = ('<?xml version="1.0" encoding="utf-8"?>'
           '<BBeBXylog><BookInformation><Title>LRS测试书</Title><Author>索尼作者</Author></BookInformation>'
           '<Main><TextBlock><Paragraph>LRS 第一段正文，包含中文。</Paragraph>'
           '<Paragraph>LRS 第二段正文。</Paragraph></TextBlock></Main></BBeBXylog>').encode("utf-8")
    lrs_path = os.path.join(tmp, "book.lrs")
    with open(lrs_path, "wb") as f:
        f.write(lrs)
    r = F.extract_book_text(lrs_path, "lrs")
    ok("LRS（BBeB Xylog XML）提取标题/作者/段落",
       r.get("title") == "LRS测试书" and r.get("author") == "索尼作者"
       and "LRS 第一段正文" in r["text"] and "LRS 第二段正文" in r["text"], r)

    # ---------- 扩展名 / magic_check ----------
    ok("新格式扩展名已登记",
       all(x in F.TEXT_EXTS for x in ("lrs", "azw8", "kf8", "mobi8"))
       and F.is_epub_container("kepub") and "lrs" in F._ARCHIVE_BOOK_EXTS,
       (sorted(F.TEXT_EXTS & {"lrs", "azw8", "kf8", "mobi8"}), F.is_epub_container("kepub")))
    ok("BOOK_EXTS/TEXT_READ_EXTS 自动纳入新格式",
       "lrs" in server.BOOK_EXTS and "kepub" in server.BOOK_EXTS and "azw8" in server.TEXT_READ_EXTS,
       (server.BOOK_EXTS & {"lrs", "kepub", "azw8", "kf8", "mobi8"}))
    ok("magic_check 接受合法冷门格式（含压缩变体）",
       server.magic_check("kepub", b"PK\x03\x04", "") is None
       and server.magic_check("txtz", b"PK\x03\x04", "") is None
       and server.magic_check("txtz", b"\x1f\x8b\x08", "") is None
       and server.magic_check("txtz", b"BZh9", "") is None
       and server.magic_check("txtz", zlib.compress(b"hello"), "") is None
       and server.magic_check("fbz", b"\x1f\x8b\x08", "") is None
       and server.magic_check("fbz", zlib.compress(b"hello"), "") is None
       and server.magic_check("pmlz", b"\x1f\x8b\x08", "") is None
       and server.magic_check("pmlz", b"\\x\\U7B2C", "") is None,
       "")
    ok("magic_check 拒绝伪造冷门格式",
       bool(server.magic_check("txtz", b"not a zip", ""))
       and bool(server.magic_check("fbz", b"not a book", ""))
       and bool(server.magic_check("pmlz", b"not a pml or zip", ""))
       and bool(server.magic_check("pmlz", b"\x00\x01\x02bin", "")), "")

    bad_fbz = os.path.join(tmp, "bad.fbz")
    with open(bad_fbz, "wb") as f:
        f.write(b"not a valid fbz")
    try:
        F._fbz_text(bad_fbz)
        ok("损坏 FBZ 抛出中文 FormatError", False, "未报错")
    except F.FormatError:
        ok("损坏 FBZ 抛出中文 FormatError", True)
    bad_txtz = os.path.join(tmp, "bad.txtz")
    with open(bad_txtz, "wb") as f:
        f.write(b"not a valid txtz")
    try:
        F._txtz_text(bad_txtz)
        ok("损坏 TXTZ 抛出中文 FormatError", False, "未报错")
    except F.FormatError:
        ok("损坏 TXTZ 抛出中文 FormatError", True)

    big_zip = make_zip(os.path.join(tmp, "limit.zip"), {"big.txt": b"x" * 200})
    with zipfile.ZipFile(big_zip) as zf:
        try:
            F._zip_read_limited(zf, "big.txt", limit=50)
            ok("ZIP 条目读取上限生效", False, "未报错")
        except F.FormatError as e:
            ok("ZIP 条目读取上限生效", "上限" in str(e), str(e))


# ---------------------------------------------------------------------------
# HTTP 端到端：隔离临时实例
# ---------------------------------------------------------------------------
def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class _Client:
    def __init__(self, base, port):
        self.base = base
        self.port = port
        self.csrf = ""

    def req(self, method, path, raw=None, body=None, headers=None):
        h = {"Accept": "*/*", "Origin": "http://127.0.0.1:%d" % self.port,
             "X-CSRF-Token": self.csrf}
        if body is not None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            h["Content-Type"] = "application/json"
        if headers:
            h.update(headers)
        r = urllib.request.Request(self.base + path, data=raw, headers=h, method=method)
        try:
            resp = urllib.request.urlopen(r, timeout=30)
            return resp.status, resp.read(), dict(resp.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)
        except Exception as e:
            return -1, repr(e).encode("utf-8"), {}

    def upload(self, filename, data):
        return self.req("POST", "/api/upload", raw=data, headers={
            "Content-Type": "application/octet-stream",
            "X-File-Name": urllib.parse.quote(filename),
        })

    def get_json(self, path):
        st, body, _ = self.req("GET", path)
        try:
            return st, json.loads(body.decode("utf-8", "replace"))
        except Exception:
            return st, {}


def run_http_e2e(tmp, pml_body, htmlz_bytes, oeb_bytes, lrs_bytes):
    port = _free_port()
    inst = os.path.join(tmp, "e2e")
    lib = os.path.join(inst, "books")
    data = os.path.join(inst, "data")
    os.makedirs(lib)
    os.makedirs(data)
    cfg = os.path.join(inst, "config.json")
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump({"library_dir": lib, "port": port, "share_mode": False,
                   "fulltext": False, "auto_backup_daily": False}, f, ensure_ascii=False)
    proc = None
    try:
        proc = subprocess.Popen(
            [sys.executable, "server.py", "--port", str(port), "--library", lib,
             "--data-dir", data, "--config", cfg, "--host", "127.0.0.1", "--no-browser"],
            cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = "http://127.0.0.1:%d" % port
        ready = False
        t0 = time.time()
        while time.time() - t0 < 20:
            try:
                r = urllib.request.urlopen(base + "/api/ping", timeout=2)
                if r.status < 500:
                    ready = True
                    break
            except Exception:
                time.sleep(0.35)
        ok("HTTP 端到端临时实例就绪", ready, "port=%d" % port)
        if not ready:
            return
        c = _Client(base, port)
        st, boot = c.get_json("/api/bootstrap")
        c.csrf = ((boot.get("auth") or {}).get("csrf") or boot.get("csrf") or "")
        ok("HTTP 端到端取到 CSRF", bool(c.csrf), "HTTP %s" % st)

        # 构造上传样本
        f_pmlz = os.path.join(inst, "upload.pmlz")
        with open(f_pmlz, "wb") as f:
            f.write(gzip.compress(pml_body.encode("utf-8")))
        f_txtz = os.path.join(inst, "upload.txtz")
        with open(f_txtz, "wb") as f:
            f.write(zlib.compress("TXTZ 端到端正文。".encode("utf-8")))
        f_fbz = os.path.join(inst, "upload.fbz")
        fb2 = ('<?xml version="1.0" encoding="utf-8"?><FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">'
               '<description><title-info><book-title>FBZ端到端</book-title><author><first-name>端</first-name><last-name>作者</last-name></author>'
               '</title-info></description><body><section><p>FBZ 端到端正文。</p></section></body></FictionBook>').encode("utf-8")
        with open(f_fbz, "wb") as f:
            f.write(zlib.compress(fb2))
        f_htmlz = os.path.join(inst, "upload.htmlz")
        with open(f_htmlz, "wb") as f:
            f.write(htmlz_bytes)
        f_oeb = os.path.join(inst, "upload.oeb")
        with open(f_oeb, "wb") as f:
            f.write(oeb_bytes)
        f_lrs = os.path.join(inst, "upload.lrs")
        with open(f_lrs, "wb") as f:
            f.write(lrs_bytes)
        f_kepub = make_epub_zip(os.path.join(inst, "upload.kepub"))

        cases = [
            ("pmlz-gzip", "upload.pmlz", f_pmlz, "text", "第一章"),
            ("txtz-zlib", "upload.txtz", f_txtz, "text", "TXTZ 端到端正文"),
            ("fbz-zlib", "upload.fbz", f_fbz, "text", "FBZ 端到端正文"),
            ("htmlz", "upload.htmlz", f_htmlz, "text", "HTMLZ 端到端正文"),
            ("oeb", "upload.oeb", f_oeb, "text", "OEB 端到端第二页"),
            ("lrs", "upload.lrs", f_lrs, "text", "LRS 端到端正文"),
            ("kepub", "upload.kepub", f_kepub, "html", "KEPUB 冷门容器正文"),
        ]
        ids = {}
        for tag, fname, path, field, needle in cases:
            with open(path, "rb") as f:
                raw = f.read()
            st, body, _ = c.upload(fname, raw)
            try:
                j = json.loads(body.decode("utf-8", "replace"))
            except Exception:
                j = {}
            bid = j.get("id")
            ok("HTTP 上传 %s 入库" % tag, st == 200 and bool(bid), "HTTP %s body=%s" % (st, body[:180]))
            if not bid:
                continue
            ids[tag] = bid
            st2, cj = c.get_json("/api/book/%s/content/0" % bid)
            content = str(cj.get(field, "")) if st2 == 200 else ""
            ok("HTTP 阅读 %s 正文" % tag, st2 == 200 and needle in content,
               "HTTP %s content=%s" % (st2, content[:120]))

        # PMLZ → EPUB 转换
        if "pmlz-gzip" in ids:
            st, j = c.get_json("/api/book/%s" % ids["pmlz-gzip"])
            title = ((j.get("book") or {}).get("title")) or ""
            ok("HTTP PMLZ 入库元数据可读", st == 200 and bool(title), "title=%s" % title)
            st, body, _ = c.req("POST", "/api/book/%s/to_epub" % ids["pmlz-gzip"], body={})
            try:
                rj = json.loads(body.decode("utf-8", "replace"))
            except Exception:
                rj = {}
            ok("HTTP PMLZ 转 EPUB 成功", st == 200 and bool(rj.get("book_id")) and rj.get("converted_by") in ("builtin", "内置"),
               "HTTP %s body=%s" % (st, body[:180]))
            if rj.get("book_id"):
                st3, cj = c.get_json("/api/book/%s/content/0" % rj["book_id"])
                ok("HTTP PMLZ 转换后的 EPUB 可读", st3 == 200 and "第一章" in str(cj.get("html", "")),
                   "HTTP %s" % st3)

        # 伪造的压缩变体在 HTTP 层也被拒绝
        st, body, _ = c.upload("bad.txtz", b"plain text not txtz")
        ok("HTTP 拒绝伪造 TXTZ（400）", st == 400, "HTTP %s body=%s" % (st, body[:120]))
        st, body, _ = c.upload("bad.pmlz", b"plain text not pmlz")
        ok("HTTP 拒绝伪造 PMLZ（400）", st == 400, "HTTP %s body=%s" % (st, body[:120]))
    finally:
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


def main():
    tmp = tempfile.mkdtemp(prefix="shuge_v59_")
    try:
        run_unit(tmp)

        # 复用样本做 HTTP 端到端
        pml_body = "\\x\\U7B2C\\U4E00\\U7AE0\\x\nPML 端到端正文。"
        htmlz_path = make_zip(os.path.join(tmp, "e2e.htmlz"), {
            "index.html": '<html><body><p>HTMLZ 端到端正文。</p></body></html>'.encode("utf-8")})
        with open(htmlz_path, "rb") as f:
            htmlz_bytes = f.read()
        oeb_path = make_zip(os.path.join(tmp, "e2e.oeb"), {
            "content.opf": ('<package><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>OEB端到端</dc:title></metadata>'
                            '<manifest><item id="c1" href="c1.xhtml"/><item id="c2" href="c2.xhtml"/></manifest>'
                            '<spine><itemref idref="c2"/><itemref idref="c1"/></spine></package>').encode("utf-8"),
            "c1.xhtml": '<html><body><p>OEB 端到端第一页。</p></body></html>'.encode("utf-8"),
            "c2.xhtml": '<html><body><p>OEB 端到端第二页。</p></body></html>'.encode("utf-8"),
        })
        with open(oeb_path, "rb") as f:
            oeb_bytes = f.read()
        lrs_bytes = ('<?xml version="1.0" encoding="utf-8"?><BBeBXylog><BookInformation><Title>LRS端到端</Title></BookInformation>'
                     '<Main><TextBlock><Paragraph>LRS 端到端正文。</Paragraph></TextBlock></Main></BBeBXylog>').encode("utf-8")
        run_http_e2e(tmp, pml_body, htmlz_bytes, oeb_bytes, lrs_bytes)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("SUMMARY pass=%d fail=%d" % (PASS, len(FAIL)))
    if FAIL:
        print("FAILED:", ", ".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
