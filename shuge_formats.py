# -*- coding: utf-8 -*-
"""星流书阁 · 多种电子书格式解析（纯标准库）

为「尽可能多的适配、极大程度包容」而生的文本提取层：
- 全部内置纯标准库解析：txt / md / fb2 / html / xhtml / docx / docm / odt / rtf / umd /
  mobi / prc / pdb / azw / azw3（KF8 尽力） / doc（UTF-16 文本片段尽力提取）
- 不调用 Calibre / LibreOffice 等任何外部程序；不支持的内置格式会明确说明，不要求用户另装软件
- 漫画：cbz / cbc / cbr / cb7 / cbt / cba 由 server.py + 随包 7-Zip 引擎负责逐页读取

所有函数不联网、不写用户书库、只读原文件。
"""
import os
import re
import io
import sys
import json
import posixpath
import gzip
import bz2
import lzma
import zlib
import struct
import base64
import quopri
import zipfile
import tarfile
import shutil
import email
import plistlib
import html as htmlmod
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from email import policy as _email_policy
from urllib.parse import unquote
from shuge_safety import xml_fromstring as _sx, xml_iterparse as _si
import shuge_engines as ENGINES

MAX_TEXT_CHARS = 15_000_000  # 解析结果字符上限，防止超大文件拖垮内存

TEXT_EXTS = {
    "txt", "md", "markdown",
    "fb2", "fbz", "html", "htm", "xhtml", "htmlz", "txtz",
    "docx", "docm", "odt", "rtf", "doc",
    "umd", "mobi", "prc", "pdb", "azw", "azw3", "azw4", "kfx",
    "lit", "lrf", "tcr", "snb", "pml", "pmlz", "rb", "oeb", "lrs",
    "chm", "djvu", "djv", "xps", "oxps",
    # 第5波格式扩展：网页存档 / 旧手机小说 / WPS / 旧 JAR 小说
    "mht", "mhtml", "webarchive", "jad", "wps", "jar",
    # 第6波：Kindle 常见同族别名（KF8/MOBI8 实际结构仍按 MOBI 解析）
    "azw8", "kf8", "mobi8",
}
COMIC_EXTS = {"cbz", "cbr", "cb7", "cbt", "cba", "cbc"}
# EPUB 容器变体：结构与 EPUB 一致（ZIP + container.xml/OPF），仅扩展名不同。
# ibooks（Apple iBooks）、oebzip（OEB 打包）、kepub（Kobo 常见扩展名，通常为 .kepub.epub）复用现有 EPUB 阅读/封面/转换链路。
EPUB_CONTAINER_EXTS = {"ibooks", "oebzip", "kepub"}
# 复合扩展名（点号多级）：文件名以这些结尾时按书籍格式识别，不当普通归档。
COMPOSITE_BOOK_EXTS = {"fb2.zip": "fb2.zip"}
NATIVE_TEXT_EXTS = set(TEXT_EXTS) - {"txt"}
# 这些旧格式过去只能提示“请先转换”；现在全部由随包引擎直接解析。
# 保留变量名以兼容旧脚本/旧配置，不再有“只能转换不能读”的格式。
CONVERT_ONLY_EXTS = set()

# 归档单本识别时认可的电子书扩展名（不含归档自身）
_ARCHIVE_BOOK_EXTS = {
    "txt", "md", "markdown", "fb2", "fbz", "html", "htm", "xhtml", "htmlz", "txtz",
    "docx", "docm", "odt", "rtf", "doc", "umd", "mobi", "prc", "pdb", "azw", "azw3",
    "azw4", "kfx", "lit", "lrf", "tcr", "snb", "pml", "pmlz", "rb", "oeb", "lrs",
    "chm", "djvu", "djv", "xps", "oxps", "mht", "mhtml", "webarchive", "jad", "wps",
    "azw8", "kf8", "mobi8", "kepub", "cbc",
    "epub", "ibooks", "oebzip", "fb2.zip",
}
# 归档内需要忽略的说明/系统文件
_ARCHIVE_IGNORE_NAMES = {"__MACOSX", ".DS_Store", "Thumbs.db", "desktop.ini", "ehthumbs.db"}
# 归档解压/读取安全上限
ARCHIVE_MAX_BYTES = 400 * 1024 * 1024
ARCHIVE_MAX_ENTRIES = 5000


def is_epub_container(ext):
    """扩展名是否为 EPUB 容器变体（ibooks / oebzip / epub）。"""
    return (ext or "").lower() in EPUB_CONTAINER_EXTS or (ext or "").lower() == "epub"


def composite_book_ext(name):
    """识别复合书籍扩展名（如 .fb2.zip）；返回归一化扩展名，否则空串。"""
    low = str(name or "").lower()
    for suf in COMPOSITE_BOOK_EXTS:
        if low.endswith("." + suf):
            return suf
    return ""


def _natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s or ""))]


class FormatError(Exception):
    """可展示给用户的中文解析失败原因（含建议）。"""


def _ln(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _cap(text, limit=MAX_TEXT_CHARS):
    if len(text) > limit:
        return text[:limit]
    return text


def _clean_text(text):
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\x00", "")
    # 不可见字符清理收敛到 shuge_purify.clean_invisible（脚本感知：保护 emoji ZWJ、
    # 阿拉伯/印度连接符 ZWJ/ZWNJ、emoji VS16；其余 ZWSP/BOM/bidi/PUA/孤立 VS 清理）。
    try:
        import shuge_purify as _PUR
        text = _PUR.clean_invisible(text).get("text", text)
    except Exception:
        # 净化模块不可用时退化为保守清理，保证格式解析不中断
        for _zw in ("\u200b", "\u200c", "\u200d", "\u2060", "\ufeff"):
            text = text.replace(_zw, "")
    text = text.replace("\u00a0", " ")
    # 去掉旧格式偶尔夹带的非换行/制表控制字符，避免 EPUB/前端出现方块。
    text = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ---------------------------------------------------------------------------
# 编码识别
# ---------------------------------------------------------------------------
def _score_text(s):
    """粗略评估解码结果是否像正常中文/英文文本（用于在候选编码中选择）。"""
    if not s:
        return -1.0
    sample = s[:4000]
    good = 0
    bad = 0
    kana = 0
    hangul = 0
    for ch in sample:
        o = ord(ch)
        if ch in "\n\r\t" or 0x20 <= o <= 0x7E:
            good += 1
        elif 0x4E00 <= o <= 0x9FFF or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF or 0x3400 <= o <= 0x4DBF:
            good += 2
        elif 0x3040 <= o <= 0x30FF:  # 平假名 / 片假名
            good += 2
            kana += 1
        elif (0x1100 <= o <= 0x11FF or 0x3130 <= o <= 0x318F or 0xAC00 <= o <= 0xD7AF):
            good += 2
            hangul += 1
        elif o == 0xFFFD:
            bad += 5
        elif o < 0x20 and ch not in "\n\r\t":
            bad += 3
        else:
            good += 0.2
    score = (good - bad * 2.0) / max(1, len(sample))
    # 含成片假名/谚文时，对相应编码给加成；反之避免中文 GBK 被误判成日韩编码。
    if kana >= 3:
        score += 0.25
    if hangul >= 3:
        score += 0.25
    return score


# 日韩编码候选（按典型顺序；解码失败会被跳过）
_JAPAN_KOREA_ENCS = ("shift_jis", "cp932", "euc_jp", "euc_kr", "cp949")
_JAPAN_ENCS = ("shift_jis", "cp932", "euc_jp")
_KOREA_ENCS = ("euc_kr", "cp949")


def _count_kana(s):
    return sum(1 for c in s[:800] if 0x3040 <= ord(c) <= 0x30FF)


def _count_hangul(s):
    return sum(1 for c in s[:800] if _is_hangul(c))


def _char_ratio(s, pred):
    nonspace = [c for c in s[:800] if not c.isspace()]
    if not nonspace:
        return 0.0
    return sum(1 for c in nonspace if pred(c)) / len(nonspace)


def _is_kana(c):
    return 0x3040 <= ord(c) <= 0x30FF


def _is_hangul(c):
    # 只统计谚文音节（排除独立 jamo，避免繁体中文误判成韩文）
    return 0xAC00 <= ord(c) <= 0xD7AF


def decode_bytes(raw, prefer=None):
    """尽量准确地识别字节串编码，返回 (text, encoding)。"""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace"), "utf-8-sig"
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16-le", "replace"), "utf-16-le"
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", "replace"), "utf-16-be"
    # UTF-8 严格解码成功即直接采用（保护中文/英文 UTF-8 文本不被 GBK 乱码压过）
    try:
        strict = raw.decode("utf-8")
        if "\ufffd" not in strict[:2000]:
            return strict, "utf-8"
    except UnicodeDecodeError:
        pass
    candidates = []
    if prefer:
        candidates.append(prefer)
    for enc in ("gb18030", "big5") + _JAPAN_KOREA_ENCS + ("utf-16-le", "cp1252"):
        if enc not in candidates:
            candidates.append(enc)
    scored = []
    has_nul = raw[:4000].count(b"\x00") > max(1, len(raw[:4000])) * 0.25
    for enc in candidates:
        try:
            s = raw.decode(enc)
        except Exception:
            continue
        if enc == "utf-16-le" and len(raw) % 2:
            s = raw[:-1].decode(enc, "replace")
        sc = _score_text(s)
        if enc in ("gb18030", "utf-16-le", "utf-16-be") and s and "\ufffd" not in s[:2000]:
            sc += 0.35
        if enc in ("utf-16-le", "utf-16-be") and not has_nul:
            sc -= 1.0  # 无 NUL 信号时不允许 UTF-16 压过普通字节编码
        if enc in _JAPAN_ENCS and not any(0x3040 <= ord(c) <= 0x30FF for c in s[:500]):
            sc -= 0.15
        if enc in _KOREA_ENCS and not any(0xAC00 <= ord(c) <= 0xD7AF for c in s[:500]):
            sc -= 0.15
        scored.append((sc, s, enc))
    if not scored:
        return raw.decode("utf-8", "replace"), "utf-8"
    # 干净的繁体/UTF-16 编码优先于日韩乱码；gb18030 本身是兜底候选，不作为压制日韩的基线
    clean = [c for c in scored if c[2] in ("big5", "utf-16-le", "utf-16-be")]
    clean_best = max(clean, key=lambda c: c[0]) if clean else None
    # 假名 / 谚文强信号：对应编码解出成片假名或谚文（且占比达标）时优先采用。
    jp = [c for c in scored if c[2] in _JAPAN_ENCS and _count_kana(c[1]) >= 3
          and _char_ratio(c[1], _is_kana) >= 0.10]
    kr = [c for c in scored if c[2] in _KOREA_ENCS and _count_hangul(c[1]) >= 10
          and _char_ratio(c[1], _is_hangul) >= 0.70]
    if jp and (clean_best is None or max(jp, key=lambda c: c[0])[0] > clean_best[0] + 0.15):
        sc, s, enc = max(jp, key=lambda c: c[0])
        return s, enc
    if kr and (clean_best is None or max(kr, key=lambda c: c[0])[0] > clean_best[0] + 0.15):
        sc, s, enc = max(kr, key=lambda c: c[0])
        return s, enc
    sc, s, enc = max(scored, key=lambda c: c[0])
    return s, enc


# ---------------------------------------------------------------------------
# HTML 提取（HTML/XHTML/MOBI 正文共用）
# ---------------------------------------------------------------------------
_BLOCK_TAGS = {
    "p", "div", "section", "article", "blockquote", "li", "tr", "dt", "dd",
    "pre", "table", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "title",
    "br", "hr", "figure", "figcaption", "header", "footer", "main",
}
_SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "head"}


class _HTMLTextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines = []
        self.buf = []
        self.skip_depth = 0
        self.in_title = False
        self.title = ""

    def _flush(self):
        if self.buf:
            s = "".join(self.buf)
            self.buf = []
            if not self.skip_depth:
                self.lines.append(s)

    def handle_starttag(self, tag, attrs):
        tag = (tag or "").lower()
        if tag == "title":
            self.in_title = True
            return
        if tag in _SKIP_TAGS:
            if tag != "head":
                self.skip_depth += 1
            return
        if tag == "body":
            self.skip_depth = max(0, self.skip_depth)
            return
        if "pagebreak" in tag:
            self._flush()
            self.lines.append("\n")
            return
        if tag in _BLOCK_TAGS:
            self._flush()
            if tag == "br":
                self.lines.append("\n")
            elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                self.lines.append("\n")
            elif tag in ("p", "div", "li", "tr", "blockquote", "title"):
                self.lines.append("\n")
        elif tag in ("td", "th"):
            self._flush()
            self.lines.append("\t")

    def handle_endtag(self, tag):
        tag = (tag or "").lower()
        if tag == "title":
            self.in_title = False
            return
        if tag in _SKIP_TAGS and tag != "head":
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if tag in _BLOCK_TAGS:
            self._flush()
            if tag in ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr", "blockquote", "title", "pre"):
                self.lines.append("\n")
        elif tag in ("td", "th"):
            self._flush()
            self.lines.append("\t")

    def handle_data(self, data):
        if not data:
            return
        if self.in_title:
            self.title += data
            return
        if self.skip_depth > 0:
            return
        self.buf.append(data)

    def result(self):
        self._flush()
        text = "".join(self.lines)
        # 中文段落之间换行，段落内多余空白压缩
        out = []
        for ln in text.split("\n"):
            ln = re.sub(r"[ \t]+", " ", ln).strip()
            out.append(ln)
        return _clean_text("\n".join(out))


def html_to_text(s):
    p = _HTMLTextParser()
    try:
        p.feed(s)
        p.close()
    except Exception:
        return _clean_text(htmlmod.unescape(re.sub(r"<[^>]+>", "", s))), ""
    return p.result(), p.title.strip()


def _html_bytes_text(raw):
    """把 HTML/XHTML 字节串解码为 (正文, 标题)；HTML 文档与 HTMLZ/OEB 容器共用。"""
    # 从 meta charset 里嗅探编码
    prefer = None
    head = raw[:4096].decode("latin-1", "ignore").lower()
    m = re.search(r"charset\s*=\s*['\"]?\s*([a-z0-9_\-]+)", head)
    if m:
        cand = m.group(1)
        if cand in ("gb2312", "gbk"):
            cand = "gb18030"
        if cand in ("utf-8", "utf8"):
            cand = "utf-8"
        prefer = cand
    s = None
    if prefer:
        try:
            cand_s = raw.decode(prefer)
            if _score_text(cand_s) > -0.5:
                s = cand_s
        except Exception:
            s = None
    if s is None:
        s, enc = decode_bytes(raw)
    return html_to_text(s)


def _html_text(path):
    with open(path, "rb") as f:
        raw = f.read(MAX_TEXT_CHARS * 4 + 1024 * 1024)
    text, title = _html_bytes_text(raw)
    if len(text) < 10:
        raise FormatError("HTML 中几乎没有可读正文")
    return {"text": text, "title": title, "warnings": []}


# ---------------------------------------------------------------------------
# FB2
# ---------------------------------------------------------------------------
def _fb2_result(raw):
    title = ""
    author = ""
    series = ""
    lang = ""
    publisher = ""
    desc = ""
    lines = []
    try:
        root = _sx(raw)
    except Exception:
        s, enc = decode_bytes(raw)
        text, t = html_to_text(s)
        if len(text) < 10:
            raise FormatError("FB2（XML）解析失败：文件可能损坏或不是有效的 FB2")
        return {"text": text, "title": t, "warnings": ["FB2 XML 不规范，已按网页文本方式提取"]}
    for el in root.iter():
        tag = _ln(el.tag)
        if tag == "title-info":
            for c in el:
                ct = _ln(c.tag)
                if ct == "book-title":
                    title = " ".join((c.text or "").split())
                elif ct == "author":
                    nm = []
                    for a in c:
                        at = _ln(a.tag)
                        if at in ("first-name", "middle-name", "last-name"):
                            nm.append((a.text or "").strip())
                        elif at == "nickname" and not nm:
                            nm.append((a.text or "").strip())
                    a_name = " ".join(x for x in nm if x)
                    if a_name and a_name not in author:
                        author = (author + " / " + a_name).strip(" /")
                elif ct == "annotation":
                    desc = " ".join("".join(c.itertext()).split())[:2000]
                elif ct == "lang":
                    lang = (c.text or "").strip()[:30]
                elif ct == "sequence":
                    series = c.attrib.get("name", "") or series
        elif tag == "publisher":
            publisher = (el.text or "").strip()[:120]

    def walk(el):
        tag = _ln(el.tag)
        if tag in ("script", "style"):
            return
        if tag == "image":
            return
        if tag == "title":
            t = " ".join("".join(el.itertext()).split())
            if t:
                lines.append("")
                lines.append(t)
                lines.append("")
            return
        if tag == "empty-line":
            lines.append("")
            return
        if tag in ("p", "v", "subtitle", "text-author", "td", "th", "date"):
            t = " ".join("".join(el.itertext()).split())
            if t:
                lines.append(t)
            return
        for c in el:
            walk(c)

    for el in root:
        if _ln(el.tag) == "body":
            walk(el)
    text = _clean_text("\n".join(lines))
    if len(text) < 10:
        raise FormatError("FB2 中没有找到正文内容")
    return {"text": text, "title": title, "author": author, "series": series,
            "language": lang, "publisher": publisher, "description": desc, "warnings": []}


def _fb2_text(path):
    with open(path, "rb") as f:
        raw = f.read()
    return _fb2_result(raw)


# ---------------------------------------------------------------------------
# DOCX / DOCM / ODT
# ---------------------------------------------------------------------------
def _docx_text(path):
    title = ""
    author = ""
    lines = []
    try:
        zf = zipfile.ZipFile(path)
    except Exception:
        raise FormatError("DOCX 文件打不开：不是有效的 Office 文档包")
    with zf:
        names = zf.namelist()
        doc_xml = "word/document.xml"
        if doc_xml not in names:
            cands = [n for n in names if n.lower().endswith("document.xml")]
            if not cands:
                raise FormatError("DOCX 中缺少 word/document.xml（可能是旧版 DOC 改名或文件损坏）")
            doc_xml = cands[0]
        # 核心属性
        try:
            if "docProps/core.xml" in names:
                core = _sx(zf.read("docProps/core.xml"))
                for el in core:
                    t = _ln(el.tag)
                    if t == "title" and not title:
                        title = (el.text or "").strip()
                    elif t in ("creator", "lastModifiedBy") and not author:
                        author = (el.text or "").strip()
        except Exception:
            pass
        try:
            with zf.open(doc_xml) as f:
                for event, el in _si(f, events=("end",)):
                    if _ln(el.tag) != "p":
                        continue
                    parts = []
                    is_heading = False

                    def collect(e, depth=0):
                        nonlocal is_heading
                        if depth > 30:
                            return
                        et = _ln(e.tag)
                        if et == "t":
                            parts.append(e.text or "")
                            return
                        if et == "tab":
                            parts.append("\t")
                            return
                        if et in ("br", "cr"):
                            parts.append("\n")
                            return
                        if et == "pStyle":
                            v = (e.attrib.get("{%s}val" % e.tag.split("}")[0][1:]) if "}" in e.tag else e.attrib.get("val")) or ""
                            vl = v.lower()
                            if ("heading" in vl) or ("title" in vl) or ("标题" in v) or v in ("1", "2", "3"):
                                is_heading = True
                            return
                        if et == "outlineLvl":
                            is_heading = True
                            return
                        for c in e:
                            collect(c, depth + 1)

                    collect(el)
                    txt = "".join(parts).strip()
                    if txt:
                        if is_heading:
                            lines.append("")
                            lines.append(txt)
                            lines.append("")
                        else:
                            lines.append(txt)
                    el.clear()
        except Exception as e:
            raise FormatError("DOCX 正文解析失败：%s" % str(e)[:80])
    text = _clean_text("\n".join(lines))
    if len(text) < 10:
        raise FormatError("DOCX 中没有可读正文（可能是纯图片 Word）")
    return {"text": text, "title": title, "author": author, "warnings": []}


def _odt_text(path):
    title = ""
    author = ""
    lines = []
    try:
        zf = zipfile.ZipFile(path)
    except Exception:
        raise FormatError("ODT 文件打不开：不是有效的 OpenDocument 文档")
    with zf:
        names = zf.namelist()
        if "content.xml" not in names:
            raise FormatError("ODT 中缺少 content.xml")
        try:
            if "meta.xml" in names:
                meta = _sx(zf.read("meta.xml"))
                for el in meta.iter():
                    t = _ln(el.tag)
                    if t == "title" and not title and el.text:
                        title = el.text.strip()
                    elif t in ("creator", "initial-creator") and not author and el.text:
                        author = el.text.strip()
        except Exception:
            pass
        try:
            with zf.open("content.xml") as f:
                for event, el in _si(f, events=("end",)):
                    t = _ln(el.tag)
                    if t in ("p", "h"):
                        parts = []
                        for node in el.iter():
                            nt = _ln(node.tag)
                            if nt == "s":
                                parts.append(" ")
                            elif nt == "tab":
                                parts.append("\t")
                            elif nt == "line-break":
                                parts.append("\n")
                            elif node.text:
                                parts.append(node.text)
                        txt = "".join(parts).strip()
                        if txt:
                            if t == "h":
                                lines.append("")
                                lines.append(txt)
                                lines.append("")
                            else:
                                lines.append(txt)
                        el.clear()
        except Exception as e:
            raise FormatError("ODT 正文解析失败：%s" % str(e)[:80])
    text = _clean_text("\n".join(lines))
    if len(text) < 10:
        raise FormatError("ODT 中没有可读正文")
    return {"text": text, "title": title, "author": author, "warnings": []}


# ---------------------------------------------------------------------------
# RTF
# ---------------------------------------------------------------------------
_RTF_SKIP_DESTS = {
    "fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "header", "headerl",
    "headerr", "headerf", "footer", "footerl", "footerr", "footerf", "footnote",
    "listtable", "listoverridetable", "listtext", "rsidtbl", "generator", "xmlnstbl",
    "datastore", "themedata", "colorschememapping", "latentstyles", "pgdsctbl",
    "shpinst", "shprslt", "fldinst", "bkmkstart", "bkmkend", "filetbl", "revtbl",
}
_RTF_SYMBOLS = {
    "emdash": "\u2014", "endash": "\u2013", "lquote": "\u2018", "rquote": "\u2019",
    "ldblquote": "\u201c", "rdblquote": "\u201d", "bullet": "\u2022", "emspace": " ",
    "enspace": " ", "qmspace": " ",
}


def _cp_codec(cp):
    m = {936: "gbk", 950: "big5", 1252: "cp1252", 1250: "cp1250", 1251: "cp1251",
         932: "cp932", 949: "cp949", 65001: "utf-8", 437: "cp437", 850: "cp850", 9360: "gbk"}
    if cp in m:
        return m[cp]
    if cp == 54936:
        return "gb18030"
    return "cp%d" % cp if cp else None


def _decode_legacy(bs, codec):
    if not bs:
        return ""
    order = []
    if codec:
        order.append(codec)
    for c in ("utf-8", "gb18030", "big5", "cp1252"):
        if c not in order:
            order.append(c)
    best = None
    best_sc = -1e9
    for c in order:
        try:
            s = bs.decode(c)
        except Exception:
            continue
        sc = _score_text(s)
        if c == codec:
            sc += 0.6
        if sc > best_sc:
            best_sc = sc
            best = s
    if best is None:
        return bs.decode("utf-8", "replace")
    return best


def _rtf_text(path):
    with open(path, "rb") as f:
        raw = f.read(MAX_TEXT_CHARS * 4 + 1024 * 1024)
    if len(raw) < 5 or not raw.lstrip()[:5].startswith(b"{\\rtf"):
        # 有些文件开头有 BOM/空白
        if b"\\rtf" not in raw[:100]:
            raise FormatError("不是有效的 RTF 文件（缺少 {\\rtf 文件头）")
    m = re.search(rb"\\ansicpg(\d+)", raw[:8192])
    cp = int(m.group(1)) if m else None
    codec = _cp_codec(cp) if cp else None
    n = len(raw)
    i = 0
    stack = []
    cur = {"skip": False, "star": False, "uc": 1}
    out = []
    bytebuf = bytearray()
    pending_skip = 0

    def flush():
        if bytebuf:
            out.append(_decode_legacy(bytes(bytebuf), codec))
            bytebuf.clear()

    while i < n:
        b = raw[i]
        if b == 0x7B:  # {
            flush()
            stack.append(dict(cur))
            i += 1
            continue
        if b == 0x7D:  # }
            flush()
            if stack:
                cur = stack.pop()
            i += 1
            continue
        if b == 0x5C:  # backslash
            i += 1
            if i >= n:
                break
            nb = raw[i]
            if (65 <= nb <= 90) or (97 <= nb <= 122):
                j = i
                while j < n and ((65 <= raw[j] <= 90) or (97 <= raw[j] <= 122)):
                    j += 1
                word = raw[i:j].decode("ascii", "ignore").lower()
                i = j
                sign = 1
                if i < n and raw[i] == 0x2D:
                    sign = -1
                    i += 1
                d0 = i
                while i < n and 48 <= raw[i] <= 57:
                    i += 1
                param = sign * int(raw[d0:i]) if i > d0 else None
                if i < n and raw[i] == 0x20:
                    i += 1
                if word in _RTF_SKIP_DESTS:
                    flush()
                    cur["skip"] = True
                    cur["star"] = False
                elif word == "uc":
                    cur["uc"] = param if param is not None and param >= 0 else 1
                elif word == "u":
                    if cur["star"]:
                        cur["skip"] = True
                        cur["star"] = False
                        continue
                    flush()
                    if not cur["skip"]:
                        val = param if param is not None else 63
                        if val < 0:
                            val += 65536
                        val = val % 65536
                        out.append(chr(val))
                    pending_skip = max(0, cur["uc"])
                elif word in ("par", "line", "sect", "page", "row"):
                    flush()
                    if not cur["skip"]:
                        out.append("\n")
                elif word == "tab":
                    flush()
                    if not cur["skip"]:
                        out.append("\t")
                elif word in _RTF_SYMBOLS:
                    flush()
                    if not cur["skip"]:
                        out.append(_RTF_SYMBOLS[word])
                else:
                    if cur["star"]:
                        flush()
                        cur["skip"] = True
                        cur["star"] = False
                continue
            if nb == 0x27:  # \'hh
                if i + 2 < n:
                    try:
                        val = int(raw[i + 1:i + 3].decode("ascii"), 16)
                    except Exception:
                        i += 1
                        continue
                    i += 3
                    if pending_skip > 0:
                        pending_skip -= 1
                    elif not cur["skip"]:
                        bytebuf.append(val)
                else:
                    i += 1
                continue
            if nb in (0x5C, 0x7B, 0x7D):  # \\ \{ \}
                if pending_skip > 0:
                    pending_skip -= 1
                elif not cur["skip"]:
                    flush()
                    out.append(chr(nb))
                i += 1
                continue
            if nb == 0x2A:  # \*
                cur["star"] = True
                i += 1
                continue
            if nb == 0x7E:  # \~
                if pending_skip > 0:
                    pending_skip -= 1
                elif not cur["skip"]:
                    flush()
                    out.append(" ")
                i += 1
                continue
            if nb in (0x2D, 0x5F):  # \- \_ 不输出
                i += 1
                continue
            if nb in (0x0D, 0x0A):
                i += 1
                continue
            # 其它控制符号：忽略
            i += 1
            continue
        if b in (0x0A, 0x0D, 0x00):
            i += 1
            continue
        if pending_skip > 0:
            pending_skip -= 1
            i += 1
            continue
        if cur["skip"]:
            i += 1
            continue
        if b < 0x80:
            flush()
            out.append(chr(b))
        else:
            bytebuf.append(b)
        i += 1
    flush()
    text = _clean_text("".join(out))
    text = re.sub(r"\n{3,}", "\n\n", text)
    if len(text) < 10:
        raise FormatError("RTF 中没有提取到可读正文（可能是图片型 RTF 或特殊编码）")
    return {"text": text, "warnings": []}


# ---------------------------------------------------------------------------
# UMD（中国手机小说常见格式）
# ---------------------------------------------------------------------------
def _umd_section_str(raw, marker, maxlen=400):
    pos = raw.find(marker)
    if pos < 0:
        return ""
    base = pos + len(marker)
    # 常见：'#' + type(2) + 0x00 + 长度字节（长度 = 数据字节数 + 5）+ UTF-16LE 数据
    if base + 2 <= len(raw):
        ln = raw[base + 1]
        if 5 <= ln <= 250:
            data = raw[base + 2: base + 2 + (ln - 5)]
            if len(data) >= 2:
                try:
                    s = data.decode("utf-16-le", "ignore").strip("\x00 ")
                    if s and len(s) <= maxlen and _score_text(s) > 0.3:
                        return s
                except Exception:
                    pass
    return ""


def _umd_try_decompress(raw, start, max_out=4_000_000):
    """从 start 处的 0x78 头尝试 zlib 解压，返回 (data, consumed) 或 (None, 0)。"""
    if start + 6 > len(raw) or raw[start] != 0x78 or raw[start + 1] not in (0x01, 0x5E, 0x9C, 0xDA):
        return None, 0
    chunk = raw[start:start + max_out * 2 + 1024 * 1024]
    try:
        d = zlib.decompressobj()
        out = d.decompress(chunk, max_out)
        if not d.eof and len(out) >= max_out:
            try:
                out += d.flush()
            except Exception:
                pass
        consumed = len(chunk) - len(d.unused_data)
        if not out:
            return None, 0
        return out, consumed
    except Exception:
        return None, 0


def _umd_text(path):
    with open(path, "rb") as f:
        raw = f.read(MAX_TEXT_CHARS * 4 + 4 * 1024 * 1024)
    if raw[:4] not in (b"\x89\x9b\x9a\xde", b"\xde\x9a\x9b\x89", b"\x89UMD"):
        raise FormatError("不是有效的 UMD 文件（缺少 UMD 文件头）")
    title = _umd_section_str(raw, b"#\x02\x00") or _umd_section_str(raw, b"#\x02\x00".replace(b"\x00", b"\x00"))
    author = _umd_section_str(raw, b"#\x03\x00")
    blocks = []
    total_chars = 0
    i = 4
    n = len(raw)
    while i < n - 8 and total_chars < MAX_TEXT_CHARS:
        if raw[i] == 0x78 and raw[i + 1] in (0x01, 0x5E, 0x9C, 0xDA):
            out, consumed = _umd_try_decompress(raw, i)
            if out and consumed >= 6:
                # 评估解压内容是否像文本（排除图片/音频等二进制）
                try:
                    dec, enc = decode_bytes(out)
                except Exception:
                    dec = ""
                if dec and len(dec) >= 20:
                    good = sum(1 for ch in dec[:800] if ch in "\n\r\t" or 0x20 <= ord(ch) <= 0x7E
                               or 0x4E00 <= ord(ch) <= 0x9FFF or 0x3000 <= ord(ch) <= 0x303F
                               or 0xFF00 <= ord(ch) <= 0xFFEF or 0x2010 <= ord(ch) <= 0x2027)
                    ratio = good / max(1, len(dec[:800]))
                    nul_ratio = dec[:400].count("\x00") / 400.0
                    if ratio > 0.85 and nul_ratio < 0.05:
                        d = _clean_text(dec)
                        if d:
                            blocks.append(d)
                            total_chars += len(d)
                i += max(6, consumed)
                continue
            i += 1
        else:
            i += 1
    if not blocks:
        raise FormatError("UMD 解析失败：未找到可解压的文本块（可能是漫画型 UMD 或文件损坏）")
    text = _clean_text("\n\n".join(blocks))
    if "<p" in text[:2000].lower() or "<br" in text[:2000].lower():
        text, _ = html_to_text(text)
    if len(text) < 10:
        raise FormatError("UMD 中没有读到正文")
    return {"text": _cap(text), "title": title, "author": author,
            "warnings": ["UMD 为启发式解压提取，章节以「第 X 章」等行自动划分"]}


# ---------------------------------------------------------------------------
# MOBI / AZW / AZW3 / PRC / PDB（PalmDB + PalmDOC 文本）
# ---------------------------------------------------------------------------
def _palmdoc_decompress(data, limit=MAX_TEXT_CHARS * 2):
    out = bytearray()
    i = 0
    n = len(data)
    while i < n and len(out) < limit:
        c = data[i]
        i += 1
        if c == 0:
            out.append(0)
        elif c <= 8:
            out += data[i:i + c]
            i += c
        elif c <= 0x7F:
            out.append(c)
        elif c <= 0xBF:
            if i >= n:
                break
            c2 = data[i]
            i += 1
            pair = ((c << 8) | c2) & 0x3FFF
            dist = pair >> 3
            ln = (pair & 7) + 3
            if dist <= 0 or dist > len(out):
                continue
            for _ in range(ln):
                out.append(out[-dist])
        else:
            out.append(0x20)
            out.append(c ^ 0x80)
    return bytes(out)


def _palmdoc_read_section(rec0, text_recs, start_idx=0):
    """解析一个 MOBI/PalmDOC 段的 header 并解压正文，返回 dict。"""
    if len(rec0) < 16:
        raise FormatError("Palm 文档头过短")
    compression, _u, text_len, rec_count, _rsize, encryption, _unk = struct.unpack(">HHIHHHH", rec0[:16])
    info = {
        "compression": compression, "text_len": text_len, "rec_count": rec_count,
        "encryption": encryption, "encoding": 1252, "version": 0,
        "title": "", "author": "", "publisher": "", "description": "",
        "exth": {}, "mobi": False, "boundary": None, "text": b"",
    }
    if rec0[16:20] == b"MOBI":
        info["mobi"] = True
        try:
            mobi_len = struct.unpack(">I", rec0[20:24])[0]
            info["version"] = struct.unpack(">I", rec0[16 + 20:16 + 24])[0] if len(rec0) >= 44 else 0
            info["encoding"] = struct.unpack(">I", rec0[28:32])[0]
            # 尝试解析 EXTH（不依赖固定 flags 偏移，直接在 MOBI 头后面找）
            exth_pos = rec0.find(b"EXTH", 16 + 24)
            if exth_pos > 0:
                try:
                    exth_len, exth_cnt = struct.unpack(">II", rec0[exth_pos + 4:exth_pos + 12])
                    p = exth_pos + 12
                    for _ in range(min(exth_cnt, 512)):
                        if p + 8 > len(rec0):
                            break
                        rtype, rlen = struct.unpack(">II", rec0[p:p + 8])
                        if rlen < 8 or p + rlen > len(rec0):
                            break
                        val = rec0[p + 8:p + rlen]
                        info["exth"].setdefault(rtype, []).append(val)
                        p += rlen
                except Exception:
                    pass
        except Exception:
            pass
        ex = info["exth"]
        if ex.get(121):
            try:
                info["boundary"] = struct.unpack(">I", ex[121][0][:4])[0]
            except Exception:
                pass

        def _exth_str(t):
            vals = ex.get(t) or []
            out = []
            for v in vals:
                try:
                    s = v.decode("utf-8", "ignore").strip("\x00 ").strip()
                except Exception:
                    s = ""
                if s and s not in out:
                    out.append(s)
            return " / ".join(out)

        info["title"] = _exth_str(503) or _exth_str(99)
        info["author"] = _exth_str(100)
        info["publisher"] = _exth_str(101)[:120]
        info["description"] = _exth_str(103)[:2000]
    if encryption not in (0, 0xFFFF):
        raise FormatError("MOBI/AZW 受 DRM 加密保护，星流书阁不破解 DRM，无法直接解析（可用已授权的阅读器打开后转成 EPUB/TXT）")
    # 解压正文记录
    parts = []
    total = 0
    if compression == 1:  # 未压缩
        for blk in text_recs[:rec_count or len(text_recs)]:
            parts.append(blk)
            total += len(blk)
            if total > MAX_TEXT_CHARS * 2:
                break
        raw_text = b"".join(parts)
    elif compression == 2:  # PalmDOC
        for blk in text_recs[:rec_count or len(text_recs)]:
            d = _palmdoc_decompress(blk)
            parts.append(d)
            total += len(d)
            if total > MAX_TEXT_CHARS * 2:
                break
        raw_text = b"".join(parts)
    elif compression == 17480:
        raise FormatError("MOBI 使用 HUFF/CDIC 压缩，星流书阁内置解析器暂不支持；请先用其他工具转成 EPUB 后再放入书库")
    else:
        raise FormatError("不支持的文字压缩类型：%s" % compression)
    if text_len and len(raw_text) > text_len:
        raw_text = raw_text[:text_len]
    info["text"] = raw_text
    return info


def _mobi_load(path):
    with open(path, "rb") as f:
        data = f.read(MAX_TEXT_CHARS * 4 + 8 * 1024 * 1024)
    if len(data) < 86:
        raise FormatError("文件过短，不是有效的 MOBI/PRC/PDB")
    magic = data[60:68]
    if magic not in (b"BOOKMOBI", b"TEXtREAd"):
        # 一些 AZW 仍是 BOOKMOBI；其它类型 pdb 不强制拒绝，继续尝试
        pass
    nrec = struct.unpack(">H", data[76:78])[0]
    if nrec <= 0 or 78 + 8 * nrec > len(data):
        raise FormatError("PalmDB 记录表损坏，无法解析")
    offs = []
    for k in range(nrec):
        off = struct.unpack(">I", data[78 + 8 * k:82 + 8 * k])[0]
        offs.append(off)
    offs.append(len(data))
    offs = [min(max(0, o), len(data)) for o in offs]
    for k in range(len(offs) - 1):
        if offs[k] > offs[k + 1]:
            offs[k + 1] = offs[k]

    def rec(idx):
        if idx < 0 or idx >= nrec:
            return b""
        return data[offs[idx]:offs[idx + 1]]

    def section_at(start_idx):
        r0 = rec(start_idx)
        if r0[:8] == b"BOUNDARY":
            start_idx += 1
            r0 = rec(start_idx)
        # 段头记录里 text_len 和 rec_count
        try:
            _c, _u, _tl, cnt = struct.unpack(">HHIH", r0[:10])
        except Exception:
            cnt = 0
        cnt = cnt if 0 < cnt <= nrec - start_idx - 1 else max(0, nrec - start_idx - 1)
        recs = [rec(start_idx + 1 + j) for j in range(cnt)]
        return _palmdoc_read_section(r0, recs)

    info = section_at(0)
    if info.get("boundary") and info["boundary"] < nrec - 1:
        if len(info["text"]) < 2000:
            # KF8（AZW3）主文本在 EXTH 121 指向的边界后
            try:
                b = info["boundary"]
                kf = section_at(b)
                if len(kf["text"]) > len(info["text"]):
                    for k in ("title", "author", "publisher", "description"):
                        if not kf.get(k) and info.get(k):
                            kf[k] = info[k]
                    if not kf.get("encoding"):
                        kf["encoding"] = info.get("encoding", 65001)
                    info = kf
            except Exception:
                pass
    return info


def _mobi_text(path):
    info = _mobi_load(path)
    raw_text = info["text"]
    if not raw_text:
        raise FormatError("MOBI/AZW3 中没有找到正文（可能是仅图片、未下载完整文件，或 KF8 结构特殊）")
    enc = info.get("encoding") or 1252
    if enc == 65001:
        s = raw_text.decode("utf-8", "replace")
    else:
        # 有些中文书声明 cp1252 实际是 UTF-8 / GBK，用评分选择
        s, _enc_used = decode_bytes(raw_text)
    text, html_title = html_to_text(s) if ("<" in s[:4000] or "&" in s[:4000]) else (_clean_text(s), "")
    text = _clean_text(text)
    if len(text) < 10:
        raise FormatError("MOBI/AZW3 正文为空或无法解码")
    return {
        "text": _cap(text),
        "title": info.get("title") or html_title,
        "author": info.get("author") or "",
        "publisher": info.get("publisher") or "",
        "description": info.get("description") or "",
        "language": "zh" if enc == 65001 else "",
        "warnings": ["MOBI/AZW3 已尽力转换为可读文本；复杂排版与图片不会保留"],
    }


# ---------------------------------------------------------------------------
# DOC（Word 97-2003 二进制）最佳努力提取
# ---------------------------------------------------------------------------
def _doc_char_ok(code):
    if code in (0x09, 0x0A, 0x0D, 0x20) or 0x21 <= code <= 0x7E:
        return True
    if 0xA0 <= code <= 0xFF:
        return True
    if 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF:
        return True
    if 0x3000 <= code <= 0x303F or 0xFF01 <= code <= 0xFF5E:
        return True
    if 0x2010 <= code <= 0x2027 or code in (0x00B7, 0x2026, 0x00D7):
        return True
    return False


def _doc_text(path):
    with open(path, "rb") as f:
        raw = f.read(80 * 1024 * 1024)
    if len(raw) >= 8 and raw[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        pass
    elif raw[:5] == b"{\\rtf":
        return _rtf_text(path)
    elif raw[:2] == b"PK":
        return _docx_text(path)
    best = ""
    for parity in (0, 1):
        runs = []
        run = []
        for i in range(parity, len(raw) - 1, 2):
            code = raw[i] | (raw[i + 1] << 8)
            if _doc_char_ok(code):
                run.append(chr(code))
            else:
                if len(run) >= 10:
                    s = "".join(run).strip()
                    if s:
                        runs.append(s)
                run = []
        if len(run) >= 10:
            runs.append("".join(run).strip())
        txt = _clean_text("\n".join(runs))
        if len(txt) > len(best):
            best = txt
    if len(best) < 20:
        raise FormatError("DOC（Word 97-2003 旧格式）文本提取失败：请用 WPS/Word 另存为 DOCX，再把 DOCX 放进书库；星流书阁不依赖外部转换软件")
    return {
        "text": _cap(best),
        "warnings": ["DOC 为旧版二进制格式，已尽量提取正文（可能夹杂少量乱码或漏字）；建议另存为 DOCX 以获得最佳体验"],
    }


# ---------------------------------------------------------------------------
# 随包开源引擎（eruditio / ebook-rs）与旧格式直读
# ---------------------------------------------------------------------------
def _tcr_text(path):
    """TCR 是 256 项字典 + 8 位码流；自己解压后再走 decode_bytes，避免把俄文/中文老书解成乱码。"""
    with open(path, "rb") as f:
        raw = f.read(64 * 1024 * 1024)
    if len(raw) < 10 or raw[:9] != b"!!8-Bit!!":
        raise FormatError("TCR 文件头不正确，可能不是标准 TCR 或文件已损坏")
    pos = 9
    table = []
    for _ in range(256):
        if pos >= len(raw):
            raise FormatError("TCR 字典不完整，文件可能已损坏")
        n = raw[pos]
        pos += 1
        if pos + n > len(raw):
            raise FormatError("TCR 字典越界，文件可能已损坏")
        table.append(raw[pos:pos + n])
        pos += n
    out = bytearray()
    limit = 64 * 1024 * 1024
    chunk_size = 1024 * 1024
    for off in range(pos, len(raw), chunk_size):
        chunk = raw[off:off + chunk_size]
        piece = b"".join(table[code] for code in chunk)
        if len(out) + len(piece) > limit:
            raise FormatError("TCR 解压后超过 64MB 上限，暂不处理")
        out.extend(piece)
    data = bytes(out)
    if not data:
        raise FormatError("TCR 解压后没有正文")
    text, enc = decode_bytes(data)
    # decode_bytes 的 cp1252 会把俄文西里尔字母显示成 "Ñåêðåòíàÿ" 这样的拉丁乱码；
    # 若 cp1251 能解出成片西里尔字母，优先采用。
    if enc == "cp1252":
        try:
            ru = data.decode("cp1251")
            cyr = sum(1 for ch in ru if 0x0400 <= ord(ch) <= 0x04FF)
            if cyr >= max(8, int(len(ru) * 0.18)):
                text, enc = ru, "cp1251"
        except Exception:
            pass
    return {"text": text, "warnings": [], "engine": "内置", "encoding": enc}


def _strip_lit_engine_header(text):
    """ebook-rs 的 LIT 输出会在正文前打两行通用元数据（标题 + Unknown Author）。"""
    lines = text.splitlines()
    if len(lines) >= 2 and lines[1].strip().lower() in ("unknown author", "unknown"):
        lines = lines[2:]
        while lines and not lines[0].strip():
            lines = lines[1:]
    text = "\n".join(lines)
    # 少数 LIT 变体会把占位作者 "Unknown" 直接粘在正文最前面
    if text.startswith("Unknown") and len(text) > 8 and text[7].isupper():
        text = text[7:]
    m = re.match(r"^(.{4,80}?)\1", text, re.S)
    if m:
        text = m.group(1) + text[2 * len(m.group(1)):]
    return text


def _lit_text_quality(text):
    """LIT 双引擎择优：长度为主，惩罚乱码/控制字符/重复开头，避免只看字数选到残缺结果。"""
    if not text:
        return -1.0
    compact = re.sub(r"\s+", "", text)
    if not compact:
        return -1.0
    sample = compact[:20000]
    bad = sample.count("\ufffd") + sum(1 for ch in sample if ord(ch) < 32)
    dup = 0
    m = re.match(r"^(.{2,80}?)\1", text.lstrip(), re.S)
    if m:
        chunk = m.group(1).strip()
        if len(chunk) >= 2:
            dup = len(chunk)
    meaningful = sum(1 for ch in sample if ch.isalnum() or "\u4e00" <= ch <= "\u9fff")
    score = len(compact) - bad * 20 - dup * 3
    if meaningful < max(4, int(len(sample) * 0.15)):
        score *= 0.5
    return score


def _text_with_engines(path, ext, engines, strip_ebook_header=False, timeout=180, pick_longest=False):
    """按顺序尝试随包引擎；默认第一个成功即返回，pick_longest 时取质量最高的引擎结果。"""
    available = [e for e in engines if ENGINES.engine_path(e)]
    labels = {"eruditio": "Eruditio", "ebook-rs": "ebook-rs"}
    if not available:
        need = "、".join(labels.get(e, e) for e in engines)
        raise FormatError(
            "随包 %s 引擎缺失，暂时无法解析 .%s：请确认绿色包里的 vendor 目录完整（不要只复制 exe）"
            % (need, ext.upper()))
    errors = []
    best = None
    for eng in available:
        try:
            r = ENGINES.convert_to_text(eng, path, ext, timeout=timeout)
        except ENGINES.EngineError as e:
            errors.append(str(e))
            continue
        text = r.get("text") or ""
        if strip_ebook_header and eng == "ebook-rs":
            text = _strip_lit_engine_header(text)
        if not text.strip():
            if ext == "lit":
                errors.append("LIT 正文为空：可能是 DRM 加密或特殊变体；星流书阁不破解商业 DRM，请导入无 DRM 的 LIT")
            else:
                errors.append("内置 %s 引擎没有提取到可读正文" % labels.get(eng, eng))
            continue
        warns = []
        if r.get("truncated"):
            warns.append("正文超过 64MB 上限，已截断；建议先拆分或转成 EPUB")
        if pick_longest:
            score = _lit_text_quality(text) if ext == "lit" else len(text)
            if best is None or (score, len(text)) > (best[0], len(best[1])):
                best = (score, text, eng, warns)
            continue
        return {"text": text, "warnings": warns, "engine": "内置引擎 · " + labels.get(eng, eng)}
    if best is not None:
        _score, text, eng, warns = best
        return {"text": text, "warnings": warns, "engine": "内置引擎 · " + labels.get(eng, eng)}
    # 优先展示“DRM/扫描版”等明确原因，否则展示第一条
    for msg in errors:
        if "DRM" in msg or "文字层" in msg:
            raise FormatError(msg)
    raise FormatError(errors[0] if errors else "内置引擎无法解析 .%s" % ext.upper())


def _azw4_text(path):
    """AZW4 是 Kindle 的 PDF 打印副本：切出内嵌 PDF，再用随包 ebook-rs（unpdf）提文字。"""
    pdf_path, td = ENGINES.extract_azw4_pdf(path)
    try:
        try:
            r = ENGINES.convert_to_text("ebook-rs", pdf_path, "pdf", timeout=240, use_cache=False)
        except ENGINES.EngineError as e:
            raise FormatError(str(e))
        text = r.get("text") or ""
        if not text.strip():
            raise FormatError("AZW4 内嵌 PDF 没有可提取的文字（可能是扫描图片版）")
        return {"text": text, "warnings": ["AZW4 已按内嵌 PDF 提取文字；复杂版式可能丢失，建议保留原书"], "engine": "内置引擎 · ebook-rs"}
    finally:
        shutil.rmtree(td, ignore_errors=True)


def _xps_text(path):
    """XPS/OXPS 是 OPC ZIP 包：从 FixedPage 的 Glyphs@UnicodeString 里按页提取文字。"""
    try:
        z = zipfile.ZipFile(path)
    except Exception as e:
        raise FormatError("XPS/OXPS 打不开：%s" % str(e)[:80])
    with z:
        pages = sorted([n for n in z.namelist()
                        if not n.endswith("/") and n.lower().endswith(".fpage")])
        if not pages:
            raise FormatError("XPS/OXPS 里没有找到页面（FixedPage），文件可能已损坏")
        out_pages = []
        for name in pages[:600]:
            try:
                root = _sx(z.read(name))
            except Exception:
                continue
            parts = []
            for el in root.iter():
                if _ln(el.tag) != "Glyphs":
                    continue
                for k, v in el.attrib.items():
                    if _ln(k) == "UnicodeString" and v:
                        parts.append(v)
            page_text = "".join(parts).strip()
            if page_text:
                out_pages.append(page_text)
        text = "\n\n".join(out_pages)
        if not text.strip():
            raise FormatError("XPS/OXPS 没有可提取的文字（可能是纯图片页）")
        return {"text": text, "warnings": ["XPS/OXPS 目前只提取文字，版式与图片不保留；可转 EPUB 后阅读"], "engine": "内置"}


# ---------------------------------------------------------------------------
# 第5波格式扩展：MHT/MHTML、WebArchive、JAD/JAR、WPS、FB2.ZIP、归档单本探测
# ---------------------------------------------------------------------------
def _decode_html_bytes(raw, charset=None):
    """按声明编码解码 HTML/文本字节；缺失或失败时走评分嗅探。返回 (text, encoding)。"""
    if charset:
        try:
            return raw.decode(charset), charset
        except Exception:
            pass
    return decode_bytes(raw)


def _payload_bytes(part):
    """按 CTE 把邮件部分载荷解码为字节（避开 email 库 str/bytes 边界问题）。"""
    cte = (part.get("Content-Transfer-Encoding") or "").lower().strip()
    raw = part.get_payload()
    if isinstance(raw, list) or raw is None:
        return b""
    if cte == "base64":
        try:
            return base64.b64decode(raw + "==")
        except Exception:
            return b""
    if cte in ("quoted-printable", "quoted_printable"):
        try:
            return quopri.decodestring(raw.encode("utf-8", "replace"))
        except Exception:
            return raw.encode("utf-8", "replace")
    if isinstance(raw, str):
        return raw.encode("utf-8", "replace")
    return raw


def _mht_text(path):
    with open(path, "rb") as f:
        raw = f.read(MAX_TEXT_CHARS * 4 + 1024 * 1024)
    try:
        msg = email.message_from_bytes(raw, policy=_email_policy.default)
    except Exception as e:
        raise FormatError("MHT/MHTML 网页存档解析失败：%s" % str(e)[:80])
    if not isinstance(msg, email.message.Message):
        raise FormatError("MHT/MHTML 不是有效的多部分邮件存档")
    html_part = None
    text_part = None
    for part in msg.walk():
        if part.is_multipart():
            continue
        ct = part.get_content_type()
        if ct == "text/html" and html_part is None:
            html_part = part
        elif ct == "text/plain" and text_part is None:
            text_part = part
    part = html_part or text_part
    if part is None:
        raise FormatError("MHT/MHTML 中没有找到 HTML 或纯文本正文（可能只含图片/样式资源）")
    body = _payload_bytes(part)
    if not body.strip():
        raise FormatError("MHT/MHTML 正文为空")
    s, enc = _decode_html_bytes(body, part.get_content_charset())
    text, title = html_to_text(s)
    if len(text) < 10:
        raise FormatError("MHT/MHTML 中几乎没有可读正文")
    return {"text": text, "title": title, "warnings": ["MHT/MHTML 仅提取正文文字；外链图片与脚本不会加载"]}


def _webarchive_text(path):
    with open(path, "rb") as f:
        raw = f.read(MAX_TEXT_CHARS * 4 + 1024 * 1024)
    try:
        root = plistlib.loads(raw)
    except Exception as e:
        raise FormatError("WebArchive 解析失败：不是有效的 plist（XML/bplist），%s" % str(e)[:60])
    if not isinstance(root, dict):
        raise FormatError("WebArchive 结构不完整：缺少根字典")
    main = root.get("WebMainResource")
    if not isinstance(main, dict):
        raise FormatError("WebArchive 缺少 WebMainResource 主资源记录")
    body = main.get("WebResourceData")
    if body is None:
        raise FormatError("WebArchive 主资源缺少 WebResourceData 数据")
    if isinstance(body, str):
        body = body.encode("utf-8", "replace")
    mime = str(main.get("WebResourceMIMEType") or "").lower()
    if mime and ("html" not in mime and "text" not in mime and "xhtml" not in mime):
        raise FormatError("WebArchive 主资源类型为 %s，不是 HTML 网页，暂不能作为书籍阅读" % mime)
    enc_name = main.get("WebResourceTextEncodingName")
    s, enc = _decode_html_bytes(body, enc_name)
    text, title = html_to_text(s)
    if len(text) < 10:
        raise FormatError("WebArchive 中几乎没有可读正文（可能是纯图片页）")
    return {"text": text, "title": title, "warnings": ["WebArchive 仅提取正文文字；外链资源不会加载"]}


def _jad_meta(raw):
    s, enc = decode_bytes(raw)
    meta = {}
    for ln in s.splitlines():
        if ":" in ln:
            k, _, v = ln.partition(":")
            meta[k.strip().lower()] = v.strip()
    return meta


def _jad_text(path):
    with open(path, "rb") as f:
        raw = f.read(2 * 1024 * 1024)
    if not raw.strip():
        raise FormatError("JAD 文件为空")
    meta = _jad_meta(raw)
    title = meta.get("midlet-name") or meta.get("name") or os.path.splitext(os.path.basename(path))[0]
    author = meta.get("midlet-vendor") or meta.get("vendor") or ""
    desc = meta.get("midlet-description") or meta.get("description") or ""
    warnings = []
    # 同目录配对 .jar：找到则一并读取（jar 内文本），找不到则明确提示
    base = os.path.splitext(path)[0]
    jar_path = base + ".jar"
    text = ""
    if os.path.isfile(jar_path):
        try:
            jar_res = _jar_text(jar_path)
            text = jar_res.get("text") or ""
            warnings.extend(jar_res.get("warnings") or [])
            warnings.append("已在同目录找到配对的 .jar，正文取自该 JAR")
        except FormatError as e:
            warnings.append("配对 .jar 读取失败：%s" % str(e)[:80])
    else:
        # 没有配对 jar：JAD 本身只是描述清单，可读信息有限
        info_lines = []
        for k in ("midlet-name", "midlet-vendor", "midlet-version", "midlet-description",
                  "midlet-info-url", "midlet-icon"):
            if meta.get(k):
                info_lines.append("%s：%s" % (k, meta[k]))
        text = "\n".join(info_lines) or title
        warnings.append("同目录未找到配对的 .jar，仅按 JAD 描述清单读取；请把同名 .jar 放在一起后再阅读正文")
    if len(text.strip()) < 1:
        raise FormatError("JAD 中没有可读信息")
    return {"text": text, "title": title, "author": author, "description": desc, "warnings": warnings}


def _zip_entries(path):
    """安全列出 ZIP 内条目（只读文件名与大小，不解压）。返回 [(name, size)]。"""
    out = []
    with zipfile.ZipFile(path) as z:
        for i in z.infolist():
            if i.is_dir() or i.filename.endswith("/"):
                continue
            out.append((i.filename.replace("\\", "/"), i.file_size))
    return out


def _inner_text_from_bytes(name, body):
    """按内层条目扩展名把字节转成纯文本。"""
    ext = composite_book_ext(name) or os.path.splitext(name)[1].lower().lstrip(".")
    if ext in ("html", "htm", "xhtml"):
        s, _enc = decode_bytes(body)
        text, _t = html_to_text(s)
        return text
    if ext == "fb2":
        res = _fb2_result(body)
        return res.get("text") or ""
    s, _enc = decode_bytes(body)
    return s.replace("\r\n", "\n").replace("\r", "\n")


def _jar_text(path):
    try:
        zf = zipfile.ZipFile(path)
    except Exception:
        raise FormatError(".jar 不是有效的 ZIP 包（旧手机小说 JAR 本质为 ZIP）；不会执行包内任何代码")
    with zf:
        names = zf.namelist()
        if len(names) > ARCHIVE_MAX_ENTRIES:
            raise FormatError("JAR 内条目过多，超过安全上限，暂不处理")
        # 只读取文本类条目；.class/.dex 等代码一律不读取、不执行
        text_exts = ("txt", "html", "htm", "xhtml", "fb2")
        def rank(n):
            e = os.path.splitext(n)[1].lower().lstrip(".")
            order = {"txt": 0, "html": 1, "htm": 1, "xhtml": 1, "fb2": 2}
            return order.get(e, 9)
        entries = [n for n in names if not n.endswith("/")
                   and os.path.splitext(n)[1].lower().lstrip(".") in text_exts
                   and not any(seg in ("__MACOSX",) for seg in n.split("/"))]
        entries.sort(key=lambda n: (rank(n), _natural_key(n)))
        if not entries:
            raise FormatError("JAR 内没有找到可读取的文本文件（.txt/.html/.fb2）；包内代码不会被执行")
        blocks = []
        total = 0
        warnings = []
        if len(entries) > 1:
            warnings.append("检测到多个文本文件：按顺序合并为第 1/%d… 部分" % len(entries))
        for idx, name in enumerate(entries, 1):
            try:
                body = zf.read(name)
            except Exception:
                continue
            if len(body) > MAX_TEXT_CHARS * 4:
                body = body[:MAX_TEXT_CHARS * 4]
            block = _inner_text_from_bytes(name, body)
            block = _clean_text(block)
            if not block:
                continue
            if len(entries) > 1:
                blocks.append("—— 第 %d/%d 部分（%s）——" % (idx, len(entries), os.path.basename(name)))
            blocks.append(block)
            total += len(block)
            if total >= MAX_TEXT_CHARS:
                break
    text = "\n\n".join(blocks)
    if len(text.strip()) < 1:
        raise FormatError("JAR 内文本提取为空")
    return {"text": text, "warnings": warnings}


def _wps_text(path):
    with open(path, "rb") as f:
        raw = f.read(80 * 1024 * 1024)
    if len(raw) < 4:
        raise FormatError("WPS 文件过短，无法识别")
    if raw[:2] == b"PK":
        # 新格式 WPS 本质为 OOXML，复用 DOCX 解析
        return _docx_text(path)
    if raw[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        # 旧版 WPS 为 OLE 复合文档：尽力扫描可读文本片段，不做任何执行/宏展开
        best = _scan_ole_text(raw)
        if len(best) < 20:
            raise FormatError("旧版 WPS 文本提取失败：文件可能是纯图片、加密或特殊变体")
        return {"text": _cap(best),
                "warnings": ["旧版 WPS 为尽力提取，可能有乱码或顺序误差；可在阅读器手动切换编码，或另存为 DOCX/TXT"]}
    raise FormatError("不是有效的 WPS 文件（缺少 ZIP/OLE 文件头）")


def _scan_ole_text(raw):
    """在 OLE 复合文档字节流中尽力扫描 UTF-16LE / GBK / UTF-8 可读片段。"""
    runs = []
    for parity in (0, 1):
        run = []
        for i in range(parity, len(raw) - 1, 2):
            code = raw[i] | (raw[i + 1] << 8)
            if _doc_char_ok(code):
                run.append(chr(code))
            else:
                if len(run) < 10:
                    pass
                if len(run) >= 10:
                    runs.append("".join(run).strip())
                run = []
        if len(run) >= 10:
            runs.append("".join(run).strip())
    txt16 = _clean_text("\n".join(runs))
    best = txt16
    for enc in ("gb18030", "utf-8"):
        try:
            s = raw.decode(enc, "replace")
            s = _clean_text(s)
            if len(s) > len(best):
                best = s
        except Exception:
            continue
    return best


def _fb2zip_text(path):
    try:
        zf = zipfile.ZipFile(path)
    except Exception:
        raise FormatError(".fb2.zip 不是有效的 ZIP 包")
    with zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        fb2 = [n for n in names if n.lower().endswith(".fb2")]
        if not fb2:
            raise FormatError(".fb2.zip 内没有找到 .fb2 正文文件")
        body = zf.read(fb2[0])
    res = _fb2_result(body)
    return res


# ---------------------------------------------------------------------------
# 第6波：冷门格式原生解析（PML/PMLZ/FBZ/TXTZ/HTMLZ/OEB/LRS）
# 全部纯标准库；PMLZ 若只含 PDB 副本等特殊变体，仍可回退随包引擎。
# ---------------------------------------------------------------------------
_COLD_RAW_LIMIT = MAX_TEXT_CHARS * 4 + 16 * 1024 * 1024
_PML_QUOTED_RE = re.compile(r'\\(Fn|Sd|[CmqQTwWF][0-4]?)="[^"]*"')
_PML_NOTE_START_RE = re.compile(r"(?im)^[ \t]*<(?:footnote|sidebar)\b")
_PML_NOTE_BLOCK_RE = re.compile(r"(?is)<(footnote|sidebar)\b[^>]*>(.*?)</\1\s*>")


def _looks_zlib(raw):
    """按 RFC 1950 头两字节判断是否为 zlib 流（CMF/FLG 校验）。"""
    if len(raw) < 2:
        return False
    cmf, flg = raw[0], raw[1]
    return (cmf & 0x0F) == 8 and (cmf >> 4) <= 7 and ((cmf << 8) + flg) % 31 == 0


def _decompress_maybe(raw, limit=MAX_TEXT_CHARS * 4):
    """解 gzip/BZ2/zlib 单层压缩字节；解压结果超过上限时截断。"""
    if raw[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
            data = f.read(limit + 1)
    elif raw[:3] == b"BZh":
        data = bz2.BZ2Decompressor().decompress(raw, max_length=limit + 1)
    else:
        data = zlib.decompressobj().decompress(raw, limit + 1)
    return data[:limit] if len(data) > limit else data


def _zip_open_cold(path, label):
    """打开冷门 ZIP 容器；失败统一转为中文 FormatError。"""
    try:
        return zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise FormatError("%s 不是有效的 ZIP 包" % label)
    except Exception as e:
        raise FormatError("%s 无法打开：%s" % (label, str(e)[:80]))


def _zip_read_limited(zf, name, limit=_COLD_RAW_LIMIT):
    """有上限地读取 ZIP 条目，避免解压炸弹或加密条目把整本书拖垮。"""
    try:
        info = zf.getinfo(name)
        if info.file_size > limit:
            raise FormatError("压缩包条目过大，超过安全上限，暂不处理")
        with zf.open(info) as f:
            data = f.read(limit + 1)
    except FormatError:
        raise
    except RuntimeError as e:
        msg = str(e)
        if "encrypted" in msg.lower():
            raise FormatError("压缩包条目已加密，内置解析器无法读取")
        raise FormatError("压缩包条目读取失败：%s" % msg[:80])
    except Exception as e:
        raise FormatError("压缩包条目损坏或无法读取：%s" % str(e)[:80])
    if len(data) > limit:
        raise FormatError("压缩包条目解压后过大，超过安全上限，暂不处理")
    return data


def _zip_pick(names, preferred=(), suffixes=()):
    """从 ZIP 条目里挑一个正文：先按文件名（basename 精确）再按后缀。"""
    clean = []
    for n in names:
        norm = n.replace("\\", "/")
        if norm.endswith("/"):
            continue
        parts = norm.split("/")
        if any(seg in _ARCHIVE_IGNORE_NAMES for seg in parts):
            continue
        clean.append(n)
    for want in preferred:
        w = want.lower()
        for n in clean:
            if n.replace("\\", "/").rsplit("/", 1)[-1].lower() == w:
                return n
    for suf in suffixes:
        for n in sorted(clean, key=_natural_key):
            if n.lower().endswith(suf):
                return n
    return ""


def _pml_scan(s):
    """扫描 PML 标记并输出纯文本（不处理文末 footnote/sidebar 定义块）。"""
    out = []
    i = 0
    n = len(s)
    hidden = False
    while i < n:
        ch = s[i]
        if ch != "\\":
            if not hidden:
                out.append(ch)
            i += 1
            continue
        if i + 1 >= n:
            break
        m = _PML_QUOTED_RE.match(s, i)
        if m:
            # \w="..." 是水平分隔线，前后应换行；链接/图片/章节标题/脚注引用只保留可见文字
            if m.group(1) in ("w", "W") and not hidden:
                out.append("\n")
            i = m.end()
            continue
        nxt = s[i + 1]
        if nxt == "U":
            m = re.match(r"000[0-9A-Fa-f]{5}|[0-9A-Fa-f]{4}", s[i + 2:])
            if m:
                try:
                    cp = int(m.group(0), 16)
                    if 0 <= cp <= 0x10FFFF and not (0xD800 <= cp <= 0xDFFF) and not hidden:
                        out.append(chr(cp))
                except ValueError:
                    pass
                i += 2 + len(m.group(0))
                continue
            i += 2
            continue
        if nxt == "a":
            m = re.match(r"\d{1,3}", s[i + 2:])
            if m:
                try:
                    code = int(m.group(0))
                    if not hidden:
                        if 0 <= code <= 255:
                            try:
                                ch2 = bytes([code]).decode("cp1252")
                            except UnicodeDecodeError:
                                ch2 = chr(code)
                        else:
                            ch2 = ""
                        if ch2:
                            out.append(ch2)
                except (ValueError, OverflowError):
                    pass
                i += 2 + len(m.group(0))
                continue
            i += 2
            continue
        if nxt in ("x", "p"):
            if not hidden:
                out.append("\n\n")
            i += 2
            continue
        if nxt == "X":
            m = re.match(r"[0-4]?", s[i + 2:])
            if not hidden:
                out.append("\n\n")
            i += 2 + (len(m.group(0)) if m else 0)
            continue
        if nxt == "v":
            hidden = not hidden
            i += 2
            continue
        if s[i + 1:i + 3] in ("Sp", "Sb", "Fn", "Sd"):
            # 上标/下标/脚注或侧栏链接（闭合标签同样两字母）
            i += 3
            continue
        if nxt == "-":
            i += 2
            continue
        if nxt == "\\":
            if not hidden:
                out.append("\\")
            i += 2
            continue
        if nxt.isalpha():
            # 其余字体/对齐/缩进/索引/链接命令只影响样式：\b \B \i \u \o \c \r \t \n \s \l \k \I ...
            i += 2
            continue
        if not hidden:
            out.append(nxt)
        i += 2
    return "".join(out)


def _pml_to_text(s):
    """把 Palm Markup Language 文本转成可读纯文本。

    PML 是 Peanut Press / eReader 的标记语言：\\p 分页，\\x / \\Xn 章节，\\Uxxxx 为
    Unicode 码点，\\aNNN 为 Windows-1252 码位，\\v...\\v 为不可见注释，其余字体、
    对齐、链接、图片命令只影响样式。文末 <footnote>/<sidebar> 定义块不属于正文流，
    这里单独提取为「注释」附在末尾，避免原始 XML 标签混进正文。
    """
    m = _PML_NOTE_START_RE.search(s)
    main, note_part = (s[:m.start()], s[m.start():]) if m else (s, "")
    combined = _pml_scan(main)
    if note_part:
        notes = []
        for nm in _PML_NOTE_BLOCK_RE.finditer(note_part):
            inner = _pml_scan(nm.group(2))
            inner = _clean_text(re.sub(r"<[^>]+>", "", inner))
            if inner:
                notes.append(inner)
        if notes:
            combined += "\n\n【注释】\n" + "\n\n".join(notes)
    return _clean_text(htmlmod.unescape(combined))


def _pml_result(raw):
    s, _enc = decode_bytes(raw)
    text = _pml_to_text(s)
    if len(text) < 1:
        raise FormatError("PML 中没有找到可读正文")
    return {"text": _cap(text), "warnings": ["PML 为旧版 Palm 标记语言，已由内置解析器提取纯文本；图片与精细版式不保留"],
            "engine": "内置"}


def _pml_text(path, ext="pml"):
    with open(path, "rb") as f:
        raw = f.read(64 * 1024 * 1024)
    if raw[:2] == b"PK":
        with _zip_open_cold(path, "PMLZ") as zf:
            names = zf.namelist()
            if len(names) > ARCHIVE_MAX_ENTRIES:
                raise FormatError("PMLZ 内条目过多，超过安全上限，暂不处理")
            entry = _zip_pick(names, ("content.pml", "index.pml"), (".pml",))
            if not entry:
                raise FormatError("PMLZ 压缩包内没有 .pml 正文（可能是只含 PDB 副本的变体）")
            raw = _zip_read_limited(zf, entry)
    elif ext == "pmlz":
        if raw[:2] == b"\x1f\x8b" or raw[:3] == b"BZh" or _looks_zlib(raw):
            try:
                raw = _decompress_maybe(raw)
            except Exception:
                raise FormatError("PMLZ 压缩数据损坏，无法解压")
        else:
            # 少数 PMLZ 实际是未压缩 PML 文本；拒绝明显二进制乱码，避免把损坏文件读成乱文
            s, _enc = decode_bytes(raw)
            sample = s[:2000]
            printable = sum(1 for ch in sample if ch.isprintable() or ch in "\r\n\t")
            if not sample.strip() or "\x00" in sample or printable / max(1, len(sample)) < 0.85:
                raise FormatError("PMLZ 不是有效的 ZIP/GZIP/BZ2/ZLIB 压缩包，也不是 PML 文本")
    return _pml_result(raw)


def _fbz_text(path):
    """FBZ 通常是 ZIP 压缩的 FB2；兼容 gzip/bz2/zlib 与误用扩展名的裸 FB2。"""
    with open(path, "rb") as f:
        raw = f.read(_COLD_RAW_LIMIT + 1)
    if len(raw) > _COLD_RAW_LIMIT:
        raise FormatError("FBZ 文件过大，超过安全上限，暂不处理")
    if raw[:2] == b"PK":
        with _zip_open_cold(path, "FBZ") as zf:
            names = zf.namelist()
            if len(names) > ARCHIVE_MAX_ENTRIES:
                raise FormatError("FBZ 内条目过多，超过安全上限，暂不处理")
            entry = _zip_pick(names, (), (".fb2",))
            if not entry:
                raise FormatError("FBZ 内没有找到 .fb2 正文文件")
            body = _zip_read_limited(zf, entry)
    elif raw[:2] == b"\x1f\x8b" or raw[:3] == b"BZh" or _looks_zlib(raw):
        try:
            body = _decompress_maybe(raw)
        except Exception:
            raise FormatError("FBZ 压缩数据损坏，无法解压")
    else:
        if b"<fictionbook" not in raw[:4096].lower():
            raise FormatError("FBZ 不是有效的 ZIP/GZIP/BZ2/ZLIB 压缩包，也不是 FB2 XML")
        body = raw
    return _fb2_result(body)


def _txtz_text(path):
    with open(path, "rb") as f:
        raw = f.read(_COLD_RAW_LIMIT + 1)
    if len(raw) > _COLD_RAW_LIMIT:
        raise FormatError("TXTZ 文件过大，超过安全上限，暂不处理")
    if raw[:2] == b"PK":
        with _zip_open_cold(path, "TXTZ") as zf:
            names = zf.namelist()
            if len(names) > ARCHIVE_MAX_ENTRIES:
                raise FormatError("TXTZ 内条目过多，超过安全上限，暂不处理")
            entry = _zip_pick(names, ("content.txt", "index.txt", "txtz.txt"), (".txt",))
            if not entry:
                raise FormatError("TXTZ 压缩包内没有 .txt 正文")
            body = _zip_read_limited(zf, entry)
    elif raw[:2] == b"\x1f\x8b" or raw[:3] == b"BZh" or _looks_zlib(raw):
        try:
            body = _decompress_maybe(raw)
        except Exception:
            raise FormatError("TXTZ 压缩数据损坏，无法解压（支持 ZIP/GZIP/BZ2/ZLIB）")
    else:
        raise FormatError("TXTZ 不是有效的 ZIP/GZIP/BZ2/ZLIB 压缩包")
    text, enc = decode_bytes(body)
    text = _clean_text(text.replace("\r\n", "\n").replace("\r", "\n"))
    if len(text) < 1:
        raise FormatError("TXTZ 中没有可读正文")
    return {"text": _cap(text), "warnings": [], "encoding": enc, "engine": "内置"}


def _opf_info(raw):
    """解析 OEB/OPF 的书名、作者、manifest 与 spine（只取所需字段）。"""
    info = {"title": "", "author": "", "manifest": {}, "spine": []}
    try:
        root = _sx(raw)
    except Exception:
        return info
    for el in root.iter():
        tag = _ln(el.tag).lower()
        if tag == "title" and not info["title"]:
            info["title"] = " ".join("".join(el.itertext()).split())
        elif tag == "creator" and not info["author"]:
            info["author"] = " ".join("".join(el.itertext()).split())
        elif tag == "item":
            mid = (el.attrib.get("id") or "").strip()
            href = (el.attrib.get("href") or "").strip().split("#", 1)[0]
            if mid and href:
                info["manifest"][mid] = href
        elif tag == "itemref":
            idref = (el.attrib.get("idref") or "").strip()
            if idref:
                info["spine"].append(idref)
    return info


def _norm_zip_path(name):
    p = (name or "").replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return posixpath.normpath(p)


def _htmlz_text(path):
    with _zip_open_cold(path, "HTMLZ") as zf:
        names = zf.namelist()
        if len(names) > ARCHIVE_MAX_ENTRIES:
            raise FormatError("HTMLZ 内条目过多，超过安全上限，暂不处理")
        entry = _zip_pick(names, ("index.html", "index.htm"), (".html", ".htm", ".xhtml"))
        if not entry:
            raise FormatError("HTMLZ 压缩包内没有 .html 正文")
        body = _zip_read_limited(zf, entry)
        title = author = ""
        meta_entry = _zip_pick(names, ("metadata.opf",), (".opf",))
        if meta_entry:
            try:
                info = _opf_info(_zip_read_limited(zf, meta_entry))
                title, author = info["title"], info["author"]
            except FormatError:
                pass
    text, html_title = _html_bytes_text(body)
    if len(text) < 10:
        raise FormatError("HTMLZ 中几乎没有可读正文")
    return {"text": _cap(text), "title": title or html_title, "author": author, "warnings": [], "engine": "内置"}


def _oeb_text(path):
    warnings = []
    with _zip_open_cold(path, "OEB") as zf:
        names = zf.namelist()
        if len(names) > ARCHIVE_MAX_ENTRIES:
            raise FormatError("OEB 内条目过多，超过安全上限，暂不处理")
        lookup = {}
        lower = {}
        for n in names:
            if n.endswith("/"):
                continue
            key = _norm_zip_path(n)
            lookup[key] = n
            lower[key.lower()] = n
        opf_entry = ""
        for n in names:
            if n.replace("\\", "/").rsplit("/", 1)[-1].lower() == "content.opf":
                opf_entry = n
                break
        if not opf_entry:
            opf_entry = _zip_pick(names, (), (".opf",))
        title = author = ""
        pages = []
        if opf_entry:
            info = {"title": "", "author": "", "manifest": {}, "spine": []}
            try:
                info = _opf_info(_zip_read_limited(zf, opf_entry))
            except FormatError:
                warnings.append("OEB 的 OPF 清单无法读取，已按文件名顺序提取 HTML 正文")
            title, author = info["title"], info["author"]
            base = posixpath.dirname(_norm_zip_path(opf_entry))
            for idref in info["spine"]:
                href = info["manifest"].get(idref) or ""
                if not href:
                    continue
                key = posixpath.normpath(posixpath.join(base, unquote(href)))
                orig = lookup.get(key) or lower.get(key.lower())
                if orig and orig not in pages:
                    pages.append(orig)
        if not pages:
            pages = sorted([n for n in names if not n.endswith("/")
                            and n.lower().endswith((".html", ".htm", ".xhtml"))
                            and n.replace("\\", "/").rsplit("/", 1)[-1].lower()
                            not in ("nav.xhtml", "toc.html", "toc.xhtml")],
                           key=_natural_key)
            if not any("OPF 清单无法读取" in w for w in warnings):
                warnings.append("OEB 未找到可用的 OPF spine 顺序，已按文件名顺序提取 HTML 正文")
        blocks = []
        failed_pages = 0
        total = 0
        for n in pages:
            if total >= MAX_TEXT_CHARS:
                break
            try:
                body = _zip_read_limited(zf, n)
            except FormatError:
                failed_pages += 1
                continue
            text, _t = _html_bytes_text(body)
            text = _clean_text(text)
            if text:
                blocks.append(text)
                total += len(text)
        if failed_pages:
            warnings.append("OEB 有 %d 个页面条目无法读取，已跳过" % failed_pages)
    text = "\n\n".join(blocks)
    if len(text.strip()) < 10:
        raise FormatError("OEB 中没有找到可读的 HTML/XHTML 正文")
    return {"text": _cap(text), "title": title, "author": author, "warnings": warnings, "engine": "内置"}


def _lrs_text(path):
    """Sony BBeB Xylog XML（.lrs）源格式：提取 BookInformation 元数据与段落文本。"""
    with open(path, "rb") as f:
        raw = f.read(40 * 1024 * 1024)
    title = author = ""
    lines = []
    skip = {"bookinformation", "metadata", "head", "style", "booksetting"}
    para_tags = {"paragraph", "par", "p", "line", "subtitle", "title", "author", "date",
                 "verse", "text-author", "td", "blockquote", "li"}
    try:
        root = _sx(raw)
        for el in root.iter():
            tag = _ln(el.tag).lower()
            if tag in ("title", "book-title", "booktitle", "book_title") and not title:
                title = " ".join("".join(el.itertext()).split())
            elif tag in ("author", "creator") and not author:
                author = " ".join("".join(el.itertext()).split())

        def walk(el):
            tag = _ln(el.tag).lower()
            if tag in skip:
                return
            if tag in para_tags:
                t = " ".join("".join(el.itertext()).split())
                if t:
                    lines.append(t)
                return
            for c in el:
                walk(c)

        walk(root)
        text = _clean_text("\n".join(lines))
        if len(text) < 10:
            # 结构特殊的 LRS 兜底：按标签剥离方式读取全部文本
            s, _enc = decode_bytes(raw)
            text, t = html_to_text(s)
            if not title and t:
                title = t
            if len(text) < 10:
                raise FormatError("LRS 中没有找到可读正文")
            return {"text": _cap(text), "title": title, "author": author,
                    "warnings": ["LRS 结构特殊，已按通用 XML 文本方式提取；版式不保留"], "engine": "内置"}
    except FormatError:
        raise
    except Exception as e:
        raise FormatError("LRS（BBeB Xylog XML）解析失败：%s" % str(e)[:80])
    return {"text": _cap(text), "title": title, "author": author,
            "warnings": ["LRS 为索尼 BBeB 源格式，已由内置解析器提取纯文本；版式与图片不保留"], "engine": "内置"}


def _prefer_native(native, path, ext, engines=("eruditio",)):
    """优先走原生解析；原生失败且随包引擎在场时用引擎兜底，避免误伤特殊变体。"""
    try:
        return native()
    except FormatError as first_err:
        if not any(ENGINES.engine_path(e) for e in engines):
            raise
        try:
            return _text_with_engines(path, ext, list(engines))
        except FormatError:
            raise first_err


def _archive_inner_ext(name):
    n = name.replace("\\", "/")
    ext = composite_book_ext(n)
    if ext:
        return ext
    return os.path.splitext(n)[1].lower().lstrip(".")


def _is_archive_book_entry(name):
    n = name.replace("\\", "/")
    parts = n.split("/")
    if any(seg in _ARCHIVE_IGNORE_NAMES for seg in parts):
        return False
    ext = _archive_inner_ext(n)
    return ext in _ARCHIVE_BOOK_EXTS


def probe_archive_single_book(path, ext):
    """归档内若只含一本受支持电子书，返回 {"name": 内部相对路径, "ext": 扩展名}；否则 None。

    只做清单探测，不解压、不写盘；忽略 __MACOSX/.DS_Store/Thumbs.db/目录/说明文件。
    """
    ext = (ext or "").lower()
    entries = []
    try:
        if ext == "zip" or ext == "jar":
            entries = [n for n, _sz in _zip_entries(path)]
        elif ext in ("tar", "tar.gz", "tar.bz2", "tar.xz", "tgz", "tbz", "tbz2", "txz", "gz", "bz2", "xz"):
            with tarfile.open(path, "r:*") as tf:
                entries = [m.name for m in tf.getmembers() if not m.isdir()]
        elif ext in ("rar", "7z"):
            try:
                import shuge_archive as _ARCH
                listing, err = _ARCH.list_entries(path, "")
                if err:
                    return None
                entries = [e["name"] for e in listing if not e.get("dir")]
            except Exception:
                return None
        else:
            return None
    except Exception:
        return None
    books = [n for n in entries if _is_archive_book_entry(n)]
    if len(books) != 1:
        return None
    name = books[0]
    return {"name": name, "ext": _archive_inner_ext(name)}


# ---------------------------------------------------------------------------
# 统一入口（全部内置解析；不调用任何外部程序）
# ---------------------------------------------------------------------------
def extract_book_text(path, ext=None, converter=True):
    """把任意受支持的文本文档格式提取为纯文本。

    返回 dict：text / title / author / series / publisher / language / description / warnings / engine
    失败时抛出 FormatError（中文原因 + 建议）。
    """
    ext = (ext or os.path.splitext(path)[1].lstrip(".")).lower()
    if ext == "txt":
        with open(path, "rb") as f:
            raw = f.read(40 * 1024 * 1024)
        text, enc = decode_bytes(raw)
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        return {"text": _cap(text), "warnings": [], "engine": "内置", "encoding": enc}

    res = None
    err = None
    try:
        if ext in ("md", "markdown"):
            with open(path, "rb") as f:
                raw = f.read(MAX_TEXT_CHARS * 4)
            text, enc = decode_bytes(raw)
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            # Markdown 标题的 # 标记去掉，便于章节规则识别「第一章 …」
            text = re.sub(r"^[ \t]{0,3}#{1,6}[ \t]+", "", text, flags=re.M)
            text = re.sub(r"[ \t]+#+[ \t]*$", "", text, flags=re.M)
            res = {"text": _cap(text), "warnings": [], "engine": "内置"}
        elif ext == "fb2":
            res = _fb2_text(path)
        elif ext in ("html", "htm", "xhtml"):
            res = _html_text(path)
        elif ext in ("docx", "docm"):
            res = _docx_text(path)
        elif ext == "odt":
            res = _odt_text(path)
        elif ext == "rtf":
            res = _rtf_text(path)
        elif ext == "umd":
            res = _umd_text(path)
        elif ext in ("mobi", "prc", "pdb", "azw", "azw3", "azw8", "kf8", "mobi8"):
            try:
                res = _mobi_text(path)
            except FormatError:
                # 内置 MOBI/PDB 解析器只覆盖最常见的 PalmDOC/KF8 子集；
                # Palm 系 eReader/Plucker/Haodoo/zTXT 等子格式由 eruditio 兜底。
                res = _text_with_engines(path, ext, ["eruditio"] if ext == "pdb" else ["ebook-rs"])
        elif ext == "doc":
            res = _doc_text(path)
        elif ext == "tcr":
            res = _tcr_text(path)
        elif ext == "rb":
            res = _text_with_engines(path, ext, ["ebook-rs", "eruditio"])
        elif ext == "lit":
            res = _text_with_engines(path, ext, ["ebook-rs", "eruditio"], strip_ebook_header=True, pick_longest=True)
        elif ext in ("pml", "pmlz"):
            res = _prefer_native(lambda: _pml_text(path, ext), path, ext)
        elif ext == "fbz":
            res = _prefer_native(lambda: _fbz_text(path), path, ext)
        elif ext == "txtz":
            res = _prefer_native(lambda: _txtz_text(path), path, ext)
        elif ext == "htmlz":
            res = _prefer_native(lambda: _htmlz_text(path), path, ext)
        elif ext == "oeb":
            res = _prefer_native(lambda: _oeb_text(path), path, ext)
        elif ext == "lrs":
            res = _lrs_text(path)
        elif ext in ("lrf", "snb", "chm", "djvu", "djv"):
            res = _text_with_engines(path, ext, ["eruditio"], timeout=240 if ext in ("chm", "djvu", "djv") else 180)
        elif ext == "kfx":
            res = _text_with_engines(path, ext, ["ebook-rs"])
        elif ext == "azw4":
            res = _azw4_text(path)
        elif ext in ("xps", "oxps"):
            res = _xps_text(path)
        elif ext in ("mht", "mhtml"):
            res = _mht_text(path)
        elif ext == "webarchive":
            res = _webarchive_text(path)
        elif ext == "jad":
            res = _jad_text(path)
        elif ext == "jar":
            res = _jar_text(path)
        elif ext == "wps":
            res = _wps_text(path)
        elif ext == "fb2.zip":
            res = _fb2zip_text(path)
    except FormatError as e:
        err = str(e)
    except Exception as e:
        err = "解析 %s 时出错：%s" % (ext.upper(), str(e)[:120])

    if res is None:
        if err:
            raise FormatError(err)
        if ext in CONVERT_ONLY_EXTS:
            names = {"lit": "Microsoft Reader (LIT)", "lrf": "索尼 LRF（BBeB）", "tcr": "TCR",
                     "snb": "SNB 掌上书苑", "pml": "Palm Markup Language (PML)"}
            raise FormatError(
                "星流书阁内置解析器暂不支持 %s：软件不依赖外部转换程序，不会要求你安装 Calibre/LibreOffice；"
                "请先把这本书转成 EPUB 或 TXT 再放进书库"
                % names.get(ext, ext.upper()))
        raise FormatError("暂不支持直接解析 .%s 格式：星流书阁不依赖外部程序，请先转成 EPUB/TXT 再放进书库" % ext.upper())
    res.setdefault("title", "")
    res.setdefault("author", "")
    res.setdefault("series", "")
    res.setdefault("publisher", "")
    res.setdefault("language", "")
    res.setdefault("description", "")
    res.setdefault("warnings", [])
    res.setdefault("engine", "内置")
    res["text"] = _cap(_clean_text(res.get("text") or ""))
    if len(res["text"]) < 1:
        raise FormatError("没有提取到可读正文（文件可能是纯图片或已损坏）")
    return res


def quick_meta(path, ext):
    """扫描阶段用于取标题/作者：解析全文后提取，失败返回 None（不抛出）。"""
    try:
        res = extract_book_text(path, ext)
        return {
            "title": (res.get("title") or "").strip(),
            "author": (res.get("author") or "").strip(),
            "series": (res.get("series") or "").strip(),
            "publisher": (res.get("publisher") or "").strip(),
            "language": (res.get("language") or "").strip(),
            "description": (res.get("description") or "").strip()[:2000],
            "text": res["text"],
            "warnings": res.get("warnings") or [],
            "engine": res.get("engine") or "内置",
        }
    except Exception:
        return None