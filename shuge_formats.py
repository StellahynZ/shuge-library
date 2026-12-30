# -*- coding: utf-8 -*-
"""星流书阁 · 多种电子书格式解析（纯标准库）

为「尽可能多的适配、极大程度包容」而生的文本提取层：
- 内置直接解析：txt / md / fb2 / html / xhtml / docx / docm / odt / rtf / umd /
  mobi / prc / pdb / azw / azw3（KF8 尽力） / doc（UTF-16 文本片段尽力提取）
- 可选外部转换：lit / lrf / tcr / snb / pml（以及解析失败时的任意格式），
  若本机装有 Calibre（ebook-convert）或 LibreOffice（soffice）则自动兜底转换
- 漫画：cbz / cbr / cb7 / cbt 由 server.py 负责逐页读取

所有函数不联网、不写用户书库，只读原文件（外部转换结果写到临时文件后读取并删除）。
"""
import os
import re
import io
import sys
import json
import gzip
import bz2
import lzma
import zlib
import shutil
import struct
import zipfile
import tarfile
import tempfile
import subprocess
import html as htmlmod
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from shuge_safety import xml_fromstring as _sx, xml_iterparse as _si

MAX_TEXT_CHARS = 15_000_000  # 解析结果字符上限，防止超大文件拖垮内存

TEXT_EXTS = {
    "txt", "md", "markdown",
    "fb2", "html", "htm", "xhtml",
    "docx", "docm", "odt", "rtf", "doc",
    "umd", "mobi", "prc", "pdb", "azw", "azw3",
    "lit", "lrf", "tcr", "snb", "pml",
}
COMIC_EXTS = {"cbz", "cbr", "cb7", "cbt"}
NATIVE_TEXT_EXTS = {
    "txt", "md", "markdown", "fb2", "html", "htm", "xhtml",
    "docx", "docm", "odt", "rtf", "doc", "umd", "mobi", "prc", "pdb", "azw", "azw3",
}
CONVERT_ONLY_EXTS = {"lit", "lrf", "tcr", "snb", "pml"}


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
    text = text.replace("\x00", "").replace("\ufeff", "")
    text = text.replace("\u00a0", " ")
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
    for ch in sample:
        o = ord(ch)
        if ch in "\n\r\t" or 0x20 <= o <= 0x7E:
            good += 1
        elif 0x4E00 <= o <= 0x9FFF or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF or 0x3400 <= o <= 0x4DBF:
            good += 2
        elif o == 0xFFFD:
            bad += 5
        elif o < 0x20 and ch not in "\n\r\t":
            bad += 3
        else:
            good += 0.2
    return (good - bad * 2.0) / max(1, len(sample))


def decode_bytes(raw, prefer=None):
    """尽量准确地识别字节串编码，返回 (text, encoding)。"""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace"), "utf-8-sig"
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16-le", "replace"), "utf-16-le"
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", "replace"), "utf-16-be"
    candidates = []
    if prefer:
        candidates.append(prefer)
    for enc in ("utf-8", "gb18030", "big5", "utf-16-le", "cp1252"):
        if enc not in candidates:
            candidates.append(enc)
    # 含大量 NUL 的 likely UTF-16
    sample_nul = raw[:4000].count(b"\x00")
    if sample_nul > len(raw[:4000]) * 0.25:
        order = ["utf-16-le", "utf-16-be"]
        candidates = order + [c for c in candidates if c not in order]
    best = None
    best_score = -1e9
    for enc in candidates:
        try:
            s = raw.decode(enc)
        except Exception:
            continue
        if enc == "utf-16-le" and len(raw) % 2:
            s = raw[:-1].decode(enc, "replace")
        sc = _score_text(s)
        if enc in ("utf-8", "gb18030", "utf-16-le", "utf-16-be") and s and "\ufffd" not in s[:2000]:
            sc += 0.35
        if sc > best_score:
            best_score = sc
            best = (s, enc)
    if best is None:
        return raw.decode("utf-8", "replace"), "utf-8"
    return best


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
        return _clean_text(htmlmod.unescape(re.sub(r"<[^>]+>", "", s)))
    return p.result(), p.title.strip()


def _html_text(path):
    with open(path, "rb") as f:
        raw = f.read(MAX_TEXT_CHARS * 4 + 1024 * 1024)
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
    text, title = html_to_text(s)
    if len(text) < 10:
        raise FormatError("HTML 中几乎没有可读正文")
    return {"text": text, "title": title, "warnings": []}


# ---------------------------------------------------------------------------
# FB2
# ---------------------------------------------------------------------------
def _fb2_text(path):
    with open(path, "rb") as f:
        raw = f.read()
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
                for event, el in _si(zf, events=("end",)):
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
                for event, el in _si(zf, events=("end",)):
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
        raise FormatError("MOBI 使用 HUFF/CDIC 压缩，暂不支持内置解析（可安装 Calibre 后自动转换）")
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
        raise FormatError("DOC（Word 97-2003 旧格式）文本提取失败：请用 WPS/Word 另存为 DOCX，或安装 LibreOffice / Calibre 后重试")
    return {
        "text": _cap(best),
        "warnings": ["DOC 为旧版二进制格式，已尽量提取正文（可能夹杂少量乱码或漏字）；建议另存为 DOCX 以获得最佳体验"],
    }


# ---------------------------------------------------------------------------
# 可选外部转换（Calibre / LibreOffice），完全离线本地调用
# ---------------------------------------------------------------------------
def _find_ebook_convert():
    env = os.environ.get("SHUGE_EBOOK_CONVERT", "").strip()
    if env and os.path.isfile(env):
        return env
    w = shutil.which("ebook-convert")
    if w:
        return w
    cands = [
        r"C:\Program Files\Calibre2\ebook-convert.exe",
        r"C:\Program Files (x86)\Calibre2\ebook-convert.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Calibre2\ebook-convert.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Calibre2\ebook-convert.exe"),
        "/Applications/calibre.app/Contents/MacOS/ebook-convert",
        os.path.expanduser("~/Applications/calibre.app/Contents/MacOS/ebook-convert"),
        "/usr/bin/ebook-convert",
        "/usr/local/bin/ebook-convert",
    ]
    for p in cands:
        if p and os.path.isfile(p):
            return p
    return ""


def _find_soffice():
    w = shutil.which("soffice") or shutil.which("libreoffice")
    if w:
        return w
    for p in (
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
        "/usr/bin/soffice",
    ):
        if os.path.isfile(p):
            return p
    return ""


def external_convert(path, ext, timeout=240):
    """尝试用 Calibre / LibreOffice 离线转换并读取纯文本；都没有则返回 None。"""
    conv = _find_ebook_convert()
    tmpdir = tempfile.mkdtemp(prefix="shuge_conv_")
    try:
        out_txt = os.path.join(tmpdir, "out.txt")
        if conv:
            try:
                kw = {}
                if os.name == "nt":
                    kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                r = subprocess.run([conv, path, out_txt], capture_output=True, timeout=timeout, **kw)
                if os.path.isfile(out_txt) and os.path.getsize(out_txt) > 20:
                    with open(out_txt, "rb") as f:
                        s, enc = decode_bytes(f.read(MAX_TEXT_CHARS * 4))
                    return _cap(_clean_text(s)), "Calibre（ebook-convert）"
            except Exception:
                pass
        soff = _find_soffice()
        if soff and ext in ("doc", "docx", "rtf", "odt", "html", "htm", "txt", "lit", "lrf", "pdb"):
            try:
                kw = {}
                if os.name == "nt":
                    kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                r = subprocess.run(
                    [soff, "--headless", "--norestore", "--convert-to", "txt:Text (encoded):UTF8",
                     "--outdir", tmpdir, path],
                    capture_output=True, timeout=timeout, **kw)
                for fn in os.listdir(tmpdir):
                    if fn.lower().endswith(".txt") and fn.lower() != "out.txt":
                        fp = os.path.join(tmpdir, fn)
                        if os.path.getsize(fp) > 20:
                            with open(fp, "rb") as f:
                                s, enc = decode_bytes(f.read(MAX_TEXT_CHARS * 4))
                            return _cap(_clean_text(s)), "LibreOffice"
            except Exception:
                pass
        return None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ---------------------------------------------------------------------------
# 统一入口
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
        elif ext in ("mobi", "prc", "pdb", "azw", "azw3"):
            res = _mobi_text(path)
        elif ext == "doc":
            res = _doc_text(path)
    except FormatError as e:
        err = str(e)
    except Exception as e:
        err = "解析 %s 时出错：%s" % (ext.upper(), str(e)[:120])

    if res is None:
        if converter:
            conv = external_convert(path, ext)
            if conv:
                text, engine = conv
                if len(text) >= 10:
                    res = {"text": text, "warnings": ["已通过 %s 自动转换" % engine], "engine": engine}
        if res is None:
            if err:
                raise FormatError(err)
            if ext in CONVERT_ONLY_EXTS:
                names = {"lit": "Microsoft Reader (LIT)", "lrf": "索尼 LRF（BBeB）", "tcr": "TCR",
                         "snb": "SNB 掌上书苑", "pml": "Palm Markup Language (PML)"}
                raise FormatError(
                    "星流书阁内置暂不支持直接解析 %s，本机也没有找到 Calibre（ebook-convert）或 LibreOffice："
                    "可安装免费的 Calibre 后重试（星流书阁会自动调用它离线转换），或先用其他软件转成 EPUB/TXT"
                    % names.get(ext, ext.upper()))
            raise FormatError("暂不支持直接阅读 .%s 格式：可安装 Calibre（ebook-convert）后由星流书阁自动转换，或用系统程序打开" % ext.upper())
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