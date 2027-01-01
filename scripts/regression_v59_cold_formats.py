#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""星流书阁 v59 回归：冷门格式原生解析（纯标准库、无需随包引擎）。

覆盖:
  1) PML / PMLZ：PML 标记剥离、\Uxxxx Unicode、\v 隐藏注释、ZIP 容器；
  2) FBZ（ZIP / GZIP）、TXTZ、HTMLZ、OEB（OPF spine 顺序与元数据）；
  3) LRS（Sony BBeB Xylog XML）元数据与段落提取；
  4) 新增扩展名登记：.lrs / .kepub / .azw8 / .kf8 / .mobi8 与 magic_check；
  5) 损坏容器给出中文 FormatError，不退化为空书。

用法:
    python scripts/regression_v59_cold_formats.py
"""
import gzip
import os
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

import shuge_formats as F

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


def main():
    tmp = tempfile.mkdtemp(prefix="shuge_v59_")
    try:
        # ---------- 1. PML / PMLZ ----------
        pml = "\\x \\U7B2C\\U4E00\\U7AE0\\x\n\\i星流书阁\\i 冷门格式测试。\n\\v隐藏批注\\v第二段：\\U4E2D\\U6587正文。"
        pml_path = os.path.join(tmp, "book.pml")
        with open(pml_path, "wb") as f:
            f.write(pml.encode("utf-8"))
        r = F.extract_book_text(pml_path, "pml")
        ok("PML 原生解析 Unicode 与正文", "第一章" in r["text"] and "冷门格式测试" in r["text"] and "正文" in r["text"], r.get("text", "")[:80])
        ok("PML \\v 隐藏注释不进入正文", "隐藏批注" not in r["text"], r.get("text", ""))
        ok("PML 引擎标记为内置", r.get("engine") == "内置", r.get("engine"))

        pmlz_path = make_zip(os.path.join(tmp, "book.pmlz"), {"content.pml": pml.encode("utf-8")})
        r = F.extract_book_text(pmlz_path, "pmlz")
        ok("PMLZ 从 ZIP 取出 content.pml 并原生解析", "星流书阁" in r["text"] and "隐藏批注" not in r["text"], r.get("text", "")[:80])

        pmlz_pdb = make_zip(os.path.join(tmp, "only_pdb.pmlz"), {"content.pdb": b"\x00" * 128})
        try:
            F._pml_text(pmlz_pdb, "pmlz")
            ok("PMLZ 仅含 PDB 副本时明确报错", False, "未报错")
        except F.FormatError as e:
            ok("PMLZ 仅含 PDB 副本时明确报错", "pml" in str(e).lower(), str(e))

        # ---------- 2. FBZ / TXTZ / HTMLZ / OEB ----------
        fb2 = ('<?xml version="1.0" encoding="utf-8"?>'
               '<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0"><description><title-info>'
               '<book-title>FBZ冷门书</book-title><author><first-name>测试</first-name><last-name>作者</last-name></author>'
               '<lang>zh</lang></title-info></description><body><section><title><p>第一章</p></title>'
               '<p>FBZ 冷门格式正文，包含中文。</p></section></body></FictionBook>').encode("utf-8")
        fbz_path = make_zip(os.path.join(tmp, "book.fbz"), {"content.fb2": fb2})
        r = F.extract_book_text(fbz_path, "fbz")
        ok("FBZ（ZIP）原生解析书名/作者/正文",
           r.get("title") == "FBZ冷门书" and "测试 作者" in r.get("author", "") and "FBZ 冷门格式正文" in r["text"], r)
        fbz_gz = os.path.join(tmp, "book_gz.fbz")
        with open(fbz_gz, "wb") as f:
            f.write(gzip.compress(fb2))
        r = F.extract_book_text(fbz_gz, "fbz")
        ok("FBZ（GZIP 变体）也可解析", "FBZ 冷门格式正文" in r["text"], r.get("text", "")[:60])

        txtz_path = make_zip(os.path.join(tmp, "book.txtz"), {"content.txt": "TXTZ 冷门文本正文。\n第二段。".encode("utf-8")})
        r = F.extract_book_text(txtz_path, "txtz")
        ok("TXTZ 从 ZIP 取出文本并解析", "TXTZ 冷门文本正文" in r["text"] and r.get("engine") == "内置", r)

        htmlz_path = make_zip(os.path.join(tmp, "book.htmlz"), {
            "index.html": '<html><head><meta charset="UTF-8"><title>HTMLZ书名</title></head><body><h1>第一章</h1><p>HTMLZ 冷门网页正文。</p></body></html>'.encode("utf-8"),
            "metadata.opf": '<package><metadata><dc:title xmlns:dc="http://purl.org/dc/elements/1.1/">HTMLZ书名</dc:title><dc:creator xmlns:dc="http://purl.org/dc/elements/1.1/">网页作者</dc:creator></metadata></package>'.encode("utf-8"),
        })
        r = F.extract_book_text(htmlz_path, "htmlz")
        ok("HTMLZ 原生解析正文与 OPF 元数据",
           "HTMLZ 冷门网页正文" in r["text"] and r.get("title") == "HTMLZ书名" and r.get("author") == "网页作者", r)

        oeb_path = make_zip(os.path.join(tmp, "book.oeb"), {
            "content.opf": ('<package><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                            '<dc:title>OEB合集</dc:title><dc:creator>OEB作者</dc:creator></metadata>'
                            '<manifest><item id="c1" href="content/c1.xhtml"/><item id="c2" href="content/c2.xhtml"/></manifest>'
                            '<spine><itemref idref="c2"/><itemref idref="c1"/></spine></package>').encode("utf-8"),
            "content/c1.xhtml": '<html><body><p>OEB 第一顺序页面。</p></body></html>'.encode("utf-8"),
            "content/c2.xhtml": '<html><body><p>OEB 第二顺序页面。</p></body></html>'.encode("utf-8"),
        })
        r = F.extract_book_text(oeb_path, "oeb")
        p1, p2 = r["text"].find("第二顺序页面"), r["text"].find("第一顺序页面")
        ok("OEB 按 OPF spine 顺序提取正文", p1 >= 0 and p2 > p1, r.get("text", ""))
        ok("OEB 解析 OPF 书名/作者", r.get("title") == "OEB合集" and r.get("author") == "OEB作者", r)

        # ---------- 3. LRS ----------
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

        # ---------- 4. 新增扩展名与校验 ----------
        ok("新格式扩展名已登记",
           all(x in F.TEXT_EXTS for x in ("lrs", "azw8", "kf8", "mobi8"))
           and F.is_epub_container("kepub") and "lrs" in F._ARCHIVE_BOOK_EXTS,
           (sorted(F.TEXT_EXTS & {"lrs", "azw8", "kf8", "mobi8"}), F.is_epub_container("kepub")))
        import server
        ok("BOOK_EXTS/TEXT_READ_EXTS 自动纳入新格式",
           "lrs" in server.BOOK_EXTS and "kepub" in server.BOOK_EXTS and "azw8" in server.TEXT_READ_EXTS,
           (server.BOOK_EXTS & {"lrs", "kepub", "azw8", "kf8", "mobi8"}))
        ok("magic_check 接受合法冷门格式",
           server.magic_check("kepub", b"PK\x03\x04", "") is None
           and server.magic_check("txtz", b"PK\x03\x04", "") is None
           and server.magic_check("fbz", b"\x1f\x8b\x08", "") is None,
           "")
        ok("magic_check 拒绝伪造冷门格式",
           bool(server.magic_check("txtz", b"not a zip", ""))
           and bool(server.magic_check("fbz", b"not a book", "")), "")

        bad_fbz = os.path.join(tmp, "bad.fbz")
        with open(bad_fbz, "wb") as f:
            f.write(b"not a valid fbz")
        try:
            F._fbz_text(bad_fbz)
            ok("损坏 FBZ 抛出中文 FormatError", False, "未报错")
        except F.FormatError:
            ok("损坏 FBZ 抛出中文 FormatError", True)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    print("SUMMARY pass=%d fail=%d" % (PASS, len(FAIL)))
    if FAIL:
        print("FAILED:", ", ".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
