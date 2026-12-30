# -*- coding: utf-8 -*-
"""星流书阁 · 小说文件处理工具箱（纯标准库，不依赖第三方包）。

包含：EPUB 体检/修复、EPUB 合并/拆分、TXT 分章规则、TXT 转 EPUB、TXT 净化、
残缺 EPUB 取证、文件名规范化、TXT 替换等。所有函数只处理给定路径的文件。
"""
import os
import re
import io
import time
import uuid
import zipfile
import posixpath
import shutil
import html as htmlmod
import urllib.parse

# --------------------------------------------------------------------------
# 通用小工具
# --------------------------------------------------------------------------
def xml_escape(s):
    return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def strip_tags(s):
    s = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", s or "", flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</(p|div|h[1-6]|li|blockquote|tr)>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = htmlmod.unescape(s)
    return re.sub(r"[ \t\u00a0]+", " ", s).strip()


def decode_text(b):
    if b[:3] == b"\xef\xbb\xbf":
        return b[3:].decode("utf-8", "replace"), "utf-8-sig"
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return b.decode("utf-16"), "utf-16"
        except Exception:
            pass
    if len(b) > 4 and b[:200].count(b"\x00") > 40:
        try:
            return b.decode("utf-16"), "utf-16"
        except Exception:
            pass
    for enc in ("utf-8", "gb18030", "big5"):
        try:
            return b.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", "replace"), "utf-8?"


def encode_like(text, enc):
    if enc == "utf-8-sig":
        return b"\xef\xbb\xbf" + text.encode("utf-8")
    if enc in ("utf-16",):
        return text.encode("utf-16")
    if enc in ("gb18030", "big5", "utf-8"):
        try:
            return text.encode(enc)
        except Exception:
            return text.encode("utf-8")
    return text.encode("utf-8")


def xml_ok(data):
    try:
        import shuge_safety as _safe
        _safe.xml_fromstring(data)
        return True, ""
    except Exception as e:
        return False, str(e)[:120]


def _lname(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _norm(p):
    p = urllib.parse.unquote(p or "").replace("\\", "/")
    p = posixpath.normpath(p)
    return p.lstrip("/")


# --------------------------------------------------------------------------
# TXT 分章
# --------------------------------------------------------------------------
DEFAULT_TXT_PATTERN = (
    r"^[ \t\u3000]*("
    r"第[0-9０-９零〇一二三四五六七八九十百千万两]{1,10}[章节回卷部集话篇](?:[ \t\u3000：:、.．\-—][^\n]{0,30})?"
    r"|(?:序章|序言|楔子|引言|前言|尾声|后记|番外|终章|终曲|序)[^\n]{0,30}"
    r"|(?:Chapter|CHAPTER|chapter)\s*\d+[^\n]{0,30}"
    r"|卷[一二三四五六七八九十0-9]{1,3}[^\n]{0,20}"
    r")[ \t\u3000]*$"
)

TXT_RULE_PRESETS = [
    {"id": "default", "name": "默认（第X章 / 序章 / 番外 / Chapter）", "regex": DEFAULT_TXT_PATTERN},
    {"id": "cn_only", "name": "中文数字章（第一章 …）",
     "regex": r"^[ \t\u3000]*(第[零〇一二三四五六七八九十百千万两]{1,10}[章节回卷部集话篇](?:[ \t\u3000：:、.．\-—][^\n]{0,30})?)[ \t\u3000]*$"},
    {"id": "num_only", "name": "纯数字行（1. 标题 / 001 标题）",
     "regex": r"^[ \t\u3000]*(\d{1,4}(?:[\.、．:：\s]+[^\n]{0,30})?)[ \t\u3000]*$"},
    {"id": "chapter_en", "name": "英文 Chapter N",
     "regex": r"^[ \t\u3000]*((?:Chapter|CHAPTER|chapter)\s*\d+[^\n]{0,30})[ \t\u3000]*$"},
    {"id": "bracket", "name": "【标题】方括号行", "regex": r"^[ \t\u3000]*(【[^\n]{1,30}】)[ \t\u3000]*$"},
]


def compile_chapter_re(pattern):
    try:
        return re.compile(pattern, re.M)
    except re.error as e:
        raise ValueError("章节规则不是合法的正则表达式：%s" % e)


def analyze_txt(text, pattern=None, chunk=6000, min_gap=40):
    """按给定（或默认）规则把 TXT 分成章节；返回 [(pos, title)]。"""
    rx = compile_chapter_re(pattern or DEFAULT_TXT_PATTERN)
    matches = []
    for m in rx.finditer(text):
        raw_title = m.group(1) if rx.groups >= 1 and m.group(1) is not None else m.group(0)
        title = re.sub(r"[ \t\u3000]+", " ", raw_title).strip()[:46]
        matches.append((m.start(), title))
    filtered = []
    for i, (pos, title) in enumerate(matches):
        # 正文里重复出现的同一章标题（200 字内）不算新章节
        if filtered and title == filtered[-1][1] and pos - filtered[-1][0] < 200:
            continue
        nxt = matches[i + 1][0] if i + 1 < len(matches) else len(text)
        # 极短间距（<15 字）视为目录行噪声
        if nxt - pos < 15 and i + 1 < len(matches):
            continue
        filtered.append((pos, title))
    matches = filtered
    if len(matches) >= 3:
        chapters = [(0, matches[0][1])]
        for pos, title in matches[1:]:
            chapters.append((pos, title))
        return chapters
    chunk = max(500, int(chunk or 6000))
    return [(i, "第 %d 节" % (i // chunk + 1)) for i in range(0, max(1, len(text)), chunk)]


# --------------------------------------------------------------------------
# EPUB 基础读写
# --------------------------------------------------------------------------
def _zip_items(path):
    items = []
    with zipfile.ZipFile(path) as z:
        for i in z.infolist():
            if i.is_dir():
                continue
            try:
                data = z.read(i.filename)
            except Exception:
                continue
            items.append([i.filename, i.date_time, i.compress_type, data])
    return items


def _write_items(path, items):
    items = sorted(items, key=lambda x: 0 if x[0] == "mimetype" else 1)
    tmp = path + ".shuge_tmp"
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with zipfile.ZipFile(tmp, "w") as z:
        for name, dt, ct, data in items:
            zi = zipfile.ZipInfo(name, date_time=tuple(dt) if dt else tuple(time.localtime()[:6]))
            zi.compress_type = zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, data)
    os.replace(tmp, path)


def _parse_opf(opf_txt):
    """正则解析 OPF：返回 {opf_dir, manifest{id:{href,path,media,props}}, spine[idrefs], spine_toc, meta}"""
    out = {"manifest": {}, "spine": [], "spine_toc": "", "opf_dir": ""}
    mm = re.search(r"<manifest\b[^>]*>(.*?)</manifest>", opf_txt, re.S | re.I)
    if mm:
        out["manifest"] = {}
        for it in re.finditer(r"<item\b([^>]*?)/?>", mm.group(1), re.S | re.I):
            attrs = {}
            for k, q, v in re.findall(r"([\w:-]+)\s*=\s*([\"'])(.*?)\2", it.group(1)):
                attrs[k.lower()] = v
            if attrs.get("id"):
                out["manifest"][attrs["id"]] = {
                    "href": attrs.get("href", ""),
                    "media": attrs.get("media-type", ""),
                    "props": attrs.get("properties", ""),
                }
    ms = re.search(r"<spine\b([^>]*)>(.*?)</spine>", opf_txt, re.S | re.I)
    if ms:
        t = re.search(r"\btoc\s*=\s*[\"']([^\"']+)", ms.group(1))
        out["spine_toc"] = t.group(1) if t else ""
        out["spine"] = [x for x in re.findall(r"<itemref\b[^>]*\bidref\s*=\s*[\"']([^\"']+)[\"']", ms.group(2), re.S | re.I)]
    return out


def _find_opf(items):
    n2 = {it[0].lower(): it[0] for it in items}
    container = n2.get("meta-inf/container.xml")
    opf = None
    if container:
        idx = [it[0] for it in items].index([it[0] for it in items if it[0].lower() == "meta-inf/container.xml"][0])
        txt = items[idx][3].decode("utf-8", "replace")
        m = re.search(r"full-path\s*=\s*[\"']([^\"']+)[\"']", txt)
        if m:
            opf = _norm(m.group(1))
    if not opf or opf.lower() not in n2:
        for it in items:
            if it[0].lower().endswith(".opf"):
                opf = it[0]
                break
    return opf if opf and opf.lower() in n2 else None


def _first_heading(html_text, fallback=""):
    for pat in (r"<h1\b[^>]*>(.*?)</h1>", r"<h2\b[^>]*>(.*?)</h2>", r"<h3\b[^>]*>(.*?)</h3>", r"<title\b[^>]*>(.*?)</title>"):
        m = re.search(pat, html_text or "", re.S | re.I)
        if m:
            t = strip_tags(m.group(1))
            t = re.sub(r"\s+", " ", t).strip()[:60]
            if t:
                return t
    return fallback


# --------------------------------------------------------------------------
# EPUB 体检 / 修复
# --------------------------------------------------------------------------
def epub_check(path):
    issues = []
    stats = {"entries": 0, "spine": 0, "assets": 0, "size": 0}
    try:
        stats["size"] = os.path.getsize(path)
        items = _zip_items(path)
    except Exception as e:
        return {"ok": False, "issues": [{"code": "zip", "level": "error", "msg": "不是完整的 ZIP/EPUB（可能是下载没下完）：%s" % str(e)[:80], "fixable": False}], "stats": stats}
    stats["entries"] = len(items)
    names = {it[0].lower(): it for it in items}
    if "mimetype" not in names:
        issues.append({"code": "mimetype_missing", "level": "error", "msg": "缺少 mimetype 文件", "fixable": True})
    else:
        mt_it = names["mimetype"]
        if mt_it[3].decode("utf-8", "replace").strip() != "application/epub+zip":
            issues.append({"code": "mimetype_value", "level": "error", "msg": "mimetype 内容不是 application/epub+zip", "fixable": True})
        if items[0][0].lower() != "mimetype":
            issues.append({"code": "mimetype_order", "level": "warn", "msg": "mimetype 不是压缩包第一个文件（部分阅读器会报错）", "fixable": True})
        if mt_it[2] != zipfile.ZIP_STORED:
            issues.append({"code": "mimetype_compressed", "level": "warn", "msg": "mimetype 被压缩了（规范要求不压缩）", "fixable": True})
    if "meta-inf/container.xml" not in names:
        issues.append({"code": "container_missing", "level": "error", "msg": "缺少 META-INF/container.xml（无法定位 OPF）", "fixable": False})
    opf_path = _find_opf(items)
    opf_txt = ""
    parsed = None
    if not opf_path:
        issues.append({"code": "no_opf", "level": "error", "msg": "找不到 OPF 文件", "fixable": False})
    else:
        opf_txt = items[[it[0].lower() for it in items].index(opf_path.lower())][3].decode("utf-8", "replace")
        ok, err = xml_ok(opf_txt.encode("utf-8"))
        if not ok:
            issues.append({"code": "opf_xml", "level": "error", "msg": "OPF 不是合法 XML：%s" % err, "fixable": False})
        parsed = _parse_opf(opf_txt)
        opf_dir = posixpath.dirname(opf_path)
        # manifest 文件存在性
        missing = []
        for mid, it in parsed["manifest"].items():
            if it["href"].startswith(("http:", "https:", "data:")):
                continue
            p = _norm(posixpath.join(opf_dir, urllib.parse.unquote(it["href"].split("#")[0]))) if opf_dir else _norm(urllib.parse.unquote(it["href"].split("#")[0]))
            if p.lower() not in names:
                missing.append(it["href"])
        if missing:
            issues.append({"code": "missing_files", "level": "warn", "msg": "manifest 里有 %d 个文件在压缩包中不存在（如 %s）" % (len(missing), "、".join(missing[:3])), "fixable": True, "count": len(missing)})
        # spine
        spine_paths = []
        bad_spine = []
        for idref in parsed["spine"]:
            it = parsed["manifest"].get(idref)
            if not it:
                bad_spine.append(idref)
                continue
            p = _norm(posixpath.join(opf_dir, urllib.parse.unquote(it["href"].split("#")[0]))) if opf_dir else _norm(it["href"])
            if p.lower() in names:
                spine_paths.append(p)
            else:
                bad_spine.append(idref)
        stats["spine"] = len(spine_paths)
        if bad_spine:
            issues.append({"code": "bad_spine", "level": "error", "msg": "spine 里有 %d 个章节引用不存在（如 %s）" % (len(bad_spine), "、".join(bad_spine[:4])), "fixable": True})
        if not spine_paths:
            issues.append({"code": "no_spine", "level": "error", "msg": "没有可读的正文章节（spine 为空）", "fixable": True})
        # nav / ncx
        has_nav = any("nav" in (it.get("props") or "") for it in parsed["manifest"].values())
        has_ncx = any((it.get("media") or "") == "application/x-dtbncx+xml" for it in parsed["manifest"].values())
        if not has_nav and not has_ncx:
            issues.append({"code": "no_toc", "level": "warn", "msg": "缺少目录（既没有 EPUB3 nav 也没有 NCX）", "fixable": True})
        elif has_nav:
            navs = [it for it in parsed["manifest"].values() if "nav" in (it.get("props") or "")]
            np = _norm(posixpath.join(opf_dir, urllib.parse.unquote(navs[0]["href"]))) if opf_dir else _norm(navs[0]["href"])
            if np.lower() in names:
                ok2, err2 = xml_ok(names[np.lower()][3])
                if not ok2:
                    issues.append({"code": "nav_xml", "level": "warn", "msg": "nav 目录 XHTML 不是合法 XML：%s" % err2, "fixable": True})
            else:
                issues.append({"code": "nav_missing", "level": "warn", "msg": "nav 目录文件不存在", "fixable": True})
        # 正文内容是否为空
        if spine_paths:
            nonempty = 0
            for p in spine_paths[:50]:
                txt = strip_tags(names[p.lower()][3].decode("utf-8", "replace"))
                if len(txt) > 20:
                    nonempty += 1
            if nonempty == 0:
                issues.append({"code": "empty_content", "level": "error", "msg": "所有章节正文都是空的（可能文件不完整）", "fixable": False})
    has_err = any(i["level"] == "error" for i in issues)
    return {"ok": not has_err, "issues": issues, "stats": stats, "opf": opf_path or ""}


def _make_nav_xhtml(chapters):
    lis = "".join('<li><a href="%s">%s</a></li>' % (xml_escape(h), xml_escape(t)) for h, t in chapters)
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="zh-CN" xml:lang="zh-CN">\n'
            '<head><meta charset="utf-8"/><title>目录</title></head>\n<body><nav epub:type="toc" id="toc"><h1>目录</h1><ol>%s</ol></nav></body>\n</html>' % lis)


def _make_ncx(uid, title, chapters):
    pts = []
    seq = 0
    for h, t in chapters:
        seq += 1
        pts.append('<navPoint id="np%d" playOrder="%d"><navLabel><text>%s</text></navLabel><content src="%s"/></navPoint>'
                   % (seq, seq, xml_escape(t), xml_escape(h)))
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
            '<head><meta name="dtb:uid" content="%s"/><meta name="dtb:depth" content="1"/></head>\n'
            '<docTitle><text>%s</text></docTitle>\n<navMap>%s</navMap>\n</ncx>' % (xml_escape(uid), xml_escape(title), "".join(pts)))


def epub_repair(path):
    """修复常见 EPUB 结构问题（写回原文件前请自行备份）。返回 {ok, actions, report}。"""
    actions = []
    items = _zip_items(path)
    idx = {it[0].lower(): it for it in items}
    # 1) mimetype
    if "mimetype" not in idx:
        items.append(["mimetype", tuple(time.localtime()[:6]), zipfile.ZIP_STORED, b"application/epub+zip"])
        idx["mimetype"] = items[-1]
        actions.append("补齐 mimetype 文件")
    else:
        it = idx["mimetype"]
        if it[3].strip() != b"application/epub+zip":
            it[3] = b"application/epub+zip"
            actions.append("修正 mimetype 内容")
        it[2] = zipfile.ZIP_STORED
    # 2) container.xml
    opf_path = _find_opf(items)
    if "meta-inf/container.xml" not in idx:
        if not opf_path:
            raise ValueError("缺少 container.xml 且找不到 OPF，无法自动修复")
        cont = ('<?xml version="1.0" encoding="UTF-8"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
                '<rootfiles><rootfile full-path="%s" media-type="application/oebps-package+xml"/></rootfiles>\n</container>' % xml_escape(opf_path))
        items.append(["META-INF/container.xml", tuple(time.localtime()[:6]), zipfile.ZIP_DEFLATED, cont.encode("utf-8")])
        idx["meta-inf/container.xml"] = items[-1]
        actions.append("补齐 META-INF/container.xml")
    if not opf_path:
        raise ValueError("找不到 OPF 文件，无法自动修复")
    opf_item = idx[opf_path.lower()]
    opf_txt = opf_item[3].decode("utf-8", "replace")
    opf_dir = posixpath.dirname(opf_path)
    parsed = _parse_opf(opf_txt)
    allnames = set(idx.keys())
    # 3) 清理 manifest 里不存在的文件 + spine 里坏引用
    removed_items = 0
    removed_ids = set()
    for mid, it in list(parsed["manifest"].items()):
        href = it["href"]
        if href.startswith(("http:", "https:", "data:")):
            continue
        p = _norm(posixpath.join(opf_dir, urllib.parse.unquote(href.split("#")[0]))) if opf_dir else _norm(urllib.parse.unquote(href.split("#")[0]))
        if p.lower() not in allnames:
            pat = re.compile(r"<item\b[^>]*\bid\s*=\s*[\"']" + re.escape(mid) + r"[\"'][^>]*/?>", re.I)
            if pat.search(opf_txt):
                opf_txt = pat.sub("", opf_txt, count=1)
                removed_items += 1
                removed_ids.add(mid)
    if removed_items:
        actions.append("从 manifest 移除 %d 个不存在的文件条目" % removed_items)
    bad_refs = 0
    for idref in parsed["spine"]:
        if idref in removed_ids or idref not in parsed["manifest"]:
            pat = re.compile(r"<itemref\b[^>]*\bidref\s*=\s*[\"']" + re.escape(idref) + r"[\"'][^>]*/?>", re.I)
            if pat.search(opf_txt):
                opf_txt = pat.sub("", opf_txt, count=1)
                bad_refs += 1
    if bad_refs:
        actions.append("从 spine 移除 %d 个失效章节引用" % bad_refs)
    parsed = _parse_opf(opf_txt)
    # spine 为空：尝试把所有 html/xhtml 加进去
    spine_html = []
    for idref in parsed["spine"]:
        it = parsed["manifest"].get(idref)
        if not it:
            continue
        p = _norm(posixpath.join(opf_dir, urllib.parse.unquote(it["href"].split("#")[0]))) if opf_dir else _norm(it["href"])
        if p.lower() in allnames:
            spine_html.append((p, idref, it["href"]))
    if not spine_html:
        htmls = sorted(n for n in allnames if n.endswith((".xhtml", ".html", ".htm")) and not n.startswith("meta-inf/"))
        if htmls:
            add = []
            for k, p in enumerate(htmls):
                iid = "shuge-sp-%d" % k
                href = posixpath.relpath(p, opf_dir) if opf_dir else p
                add.append('<item id="%s" href="%s" media-type="application/xhtml+xml"/>' % (iid, xml_escape(href)))
                spine_html.append((p, iid, href))
            if "</manifest>" in opf_txt:
                opf_txt = opf_txt.replace("</manifest>", "".join(add) + "</manifest>", 1)
            refs = "".join('<itemref idref="%s"/>' % x[1] for x in spine_html)
            m = re.search(r"<spine\b[^>]*>.*?</spine>", opf_txt, re.S | re.I)
            if m:
                opf_txt = opf_txt[:m.start()] + '<spine>' + refs + '</spine>' + opf_txt[m.end():]
            actions.append("spine 为空：补回 %d 个正文章节" % len(spine_html))
    # 4) 目录（nav / ncx）
    has_nav = any("nav" in (it.get("props") or "") for it in parsed["manifest"].values())
    has_ncx = any((it.get("media") or "") == "application/x-dtbncx+xml" for it in parsed["manifest"].values())
    chapter_pairs = []
    for p, idref, href in spine_html:
        raw = idx[p.lower()][3].decode("utf-8", "replace")
        chapter_pairs.append((href, _first_heading(raw, "第 %d 章" % (len(chapter_pairs) + 1))))
    if not chapter_pairs:
        raise ValueError("没有可用的正文章节，无法修复")
    uid_m = re.search(r"<dc:identifier\b[^>]*>(.*?)</dc:identifier>", opf_txt, re.S)
    uid = (uid_m.group(1).strip() if uid_m else uuid.uuid4().hex)
    title_m = re.search(r"<dc:title\b[^>]*>(.*?)</dc:title>", opf_txt, re.S)
    book_title = strip_tags(title_m.group(1)) if title_m else "星流书阁"
    if not has_nav:
        nav_path = (opf_dir + "/shuge-nav.xhtml") if opf_dir else "shuge-nav.xhtml"
        nav_href = "shuge-nav.xhtml"
        items.append([nav_path, tuple(time.localtime()[:6]), zipfile.ZIP_DEFLATED, _make_nav_xhtml(chapter_pairs).encode("utf-8")])
        idx[nav_path.lower()] = items[-1]
        if "</manifest>" in opf_txt:
            opf_txt = opf_txt.replace("</manifest>", '<item id="shuge-nav" href="%s" media-type="application/xhtml+xml" properties="nav"/></manifest>' % nav_href, 1)
        actions.append("生成 EPUB3 目录（nav.xhtml）")
    if not has_ncx:
        ncx_path = (opf_dir + "/shuge-toc.ncx") if opf_dir else "shuge-toc.ncx"
        items.append([ncx_path, tuple(time.localtime()[:6]), zipfile.ZIP_DEFLATED, _make_ncx(uid, book_title, chapter_pairs).encode("utf-8")])
        idx[ncx_path.lower()] = items[-1]
        if "</manifest>" in opf_txt:
            opf_txt = opf_txt.replace("</manifest>", '<item id="shuge-ncx" href="shuge-toc.ncx" media-type="application/x-dtbncx+xml"/></manifest>', 1)
        if re.search(r"<spine\b[^>]*>", opf_txt) and "toc=" not in (re.search(r"<spine\b[^>]*>", opf_txt).group(0) or ""):
            opf_txt = re.sub(r"<spine\b([^>]*)>", lambda m: '<spine%s toc="shuge-ncx">' % m.group(1), opf_txt, count=1)
        actions.append("生成 NCX 目录（shuge-toc.ncx）")
    opf_item[3] = opf_txt.encode("utf-8")
    _write_items(path, items)
    rep = epub_check(path)
    actions.append("已重写 EPUB 文件")
    return {"ok": rep["ok"], "actions": actions, "report": rep}


# --------------------------------------------------------------------------
# EPUB 正文抽取 / 合并 / 拆分 / TXT→EPUB
# --------------------------------------------------------------------------
XHTML_HEAD = ('<?xml version="1.0" encoding="utf-8"?>\n'
              '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="zh-CN" xml:lang="zh-CN">\n'
              '<head><meta charset="utf-8"/><title>%s</title><link rel="stylesheet" type="text/css" href="../style.css"/></head>\n<body>\n%s\n</body>\n</html>')

DEFAULT_CSS = ("html,body{margin:0;padding:0;}body{line-height:1.8;font-family:serif;padding:1em 1.4em;}"
               "h1,h2,h3{line-height:1.4;}p{text-indent:2em;margin:0.5em 0;}img{max-width:100%;height:auto;}")


def _extract_epub_chapters(path):
    """返回 (chapters[{title, body, src}], assets{new_path: bytes})"""
    items = _zip_items(path)
    names = {it[0].lower(): it for it in items}
    opf_path = _find_opf(items)
    if not opf_path:
        raise ValueError("EPUB 缺少 OPF，无法处理")
    opf_txt = names[opf_path.lower()][3].decode("utf-8", "replace")
    parsed = _parse_opf(opf_txt)
    opf_dir = posixpath.dirname(opf_path)
    assets = {}
    chapters = []
    for idref in parsed["spine"]:
        it = parsed["manifest"].get(idref)
        if not it:
            continue
        src = _norm(posixpath.join(opf_dir, urllib.parse.unquote(it["href"].split("#")[0]))) if opf_dir else _norm(it["href"])
        if src.lower() not in names:
            continue
        raw = names[src.lower()][3].decode("utf-8", "replace")
        m = re.search(r"<body\b[^>]*>(.*?)</body>", raw, re.S | re.I)
        body = m.group(1) if m else strip_tags(raw)
        body = re.sub(r"<script\b[^>]*>.*?</script>", "", body, flags=re.S | re.I)
        # 改写资源引用：把相对图片/媒体拷进 assets
        base_dir = posixpath.dirname(src)

        def repl_url(mm):
            attr, q, val = mm.group(1), mm.group(2), mm.group(3)
            low = val.strip().lower()
            if not val.strip() or low.startswith(("http:", "https:", "data:", "mailto:", "javascript:", "#", "//")):
                return mm.group(0)
            path_part, sep, frag = val.partition("#")
            rp = _norm(posixpath.join(base_dir, urllib.parse.unquote(path_part))) if base_dir else _norm(urllib.parse.unquote(path_part))
            if rp.lower() not in names:
                return mm.group(0)
            newp = "assets/" + rp
            if newp not in assets:
                assets[newp] = names[rp.lower()][3]
            return "%s=%s\"../%s%s" % (attr, q, newp, (sep + frag) if sep else "")

        body = re.sub(r"\b(src|href|xlink:href)\s*=\s*([\"'])(.*?)\2", repl_url, body, flags=re.I)
        body = re.sub(r"<script\b[^>]*>.*?</script>", "", body, flags=re.S | re.I)
        body = re.sub(r"\son\w+\s*=\s*([\"']).*?\1", "", body, flags=re.I)
        title = _first_heading(raw, "第 %d 章" % (len(chapters) + 1))
        chapters.append({"title": title, "body": body, "src": src})
    if not chapters:
        raise ValueError("EPUB 没有可读取的章节（文件可能损坏）")
    return chapters, assets


def build_epub(out_path, title, author="", series="", lang="zh-CN", chapters=None, assets=None, css=DEFAULT_CSS):
    """用 (title, body_html) 列表生成标准 EPUB3 文件。"""
    chapters = chapters or []
    if not chapters:
        raise ValueError("没有章节内容")
    assets = assets or {}
    uid = "urn:uuid:" + str(uuid.uuid4())
    book_id = "shuge-" + uid[9:17]
    chap_files = []
    items = []  # [name, dt, ct, data]
    manifest = []
    spine = []
    nav_pairs = []
    now = tuple(time.localtime()[:6])
    for i, ch in enumerate(chapters):
        fname = "text/ch%04d.xhtml" % (i + 1)
        body = ch["body"] if "body" in ch else "".join("<p>%s</p>" % xml_escape(p.strip()) for p in str(ch.get("text", "")).split("\n") if p.strip())
        html_txt = XHTML_HEAD % (xml_escape(ch.get("title", "第 %d 章" % (i + 1))), body)
        items.append([fname, now, zipfile.ZIP_DEFLATED, html_txt.encode("utf-8")])
        manifest.append('<item id="ch%04d" href="%s" media-type="application/xhtml+xml"/>' % (i + 1, fname))
        spine.append('<itemref idref="ch%04d"/>' % (i + 1))
        nav_pairs.append((fname, ch.get("title", "第 %d 章" % (i + 1))))
        chap_files.append(fname)
    for ap, data in assets.items():
        items.append([ap, now, zipfile.ZIP_DEFLATED, data])
        mid = "as" + str(abs(hash(ap)) % 1000000)
        mt = {
            ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp",
            ".svg": "image/svg+xml", ".css": "text/css", ".ttf": "font/ttf", ".otf": "font/otf", ".woff": "font/woff",
            ".woff2": "font/woff2",
        }.get(os.path.splitext(ap)[1].lower(), "application/octet-stream")
        manifest.append('<item id="%s" href="%s" media-type="%s"/>' % (mid, xml_escape(ap), mt))
    items.append(["style.css", now, zipfile.ZIP_DEFLATED, (css or DEFAULT_CSS).encode("utf-8")])
    manifest.append('<item id="shuge-css" href="style.css" media-type="text/css"/>')
    items.append(["nav.xhtml", now, zipfile.ZIP_DEFLATED, _make_nav_xhtml(nav_pairs).encode("utf-8")])
    manifest.append('<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>')
    items.append(["toc.ncx", now, zipfile.ZIP_DEFLATED, _make_ncx(uid, title, nav_pairs).encode("utf-8")])
    manifest.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')
    opf = ('<?xml version="1.0" encoding="utf-8"?>\n'
           '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid" xml:lang="%s">\n'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
           '<dc:identifier id="bookid">%s</dc:identifier>\n'
           '<dc:title>%s</dc:title>\n'
           '<dc:creator>%s</dc:creator>\n'
           '<dc:language>%s</dc:language>\n'
           '%s'
           '</metadata>\n'
           '<manifest>\n%s\n</manifest>\n'
           '<spine toc="ncx">\n%s\n</spine>\n'
           '</package>' % (
               xml_escape(lang or "zh-CN"), xml_escape(uid), xml_escape(title or "未命名"), xml_escape(author or ""),
               xml_escape(lang or "zh-CN"),
               ('<meta name="calibre:series" content="%s"/>\n' % xml_escape(series)) if series else "",
               "\n".join(manifest), "\n".join(spine)))
    items.append(["content.opf", now, zipfile.ZIP_DEFLATED, opf.encode("utf-8")])
    container = ('<?xml version="1.0" encoding="UTF-8"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
                 '<rootfiles><rootfile full-path="content.opf" media-type="application/oebps-package+xml"/></rootfiles>\n</container>')
    items.append(["META-INF/container.xml", now, zipfile.ZIP_DEFLATED, container.encode("utf-8")])
    items.append(["mimetype", now, zipfile.ZIP_STORED, b"application/epub+zip"])
    _write_items(out_path, items)
    return out_path


def epub_merge(out_path, book_paths, title, author="", series="", titles=None):
    """把多本 EPUB 按顺序合并成一本。titles: 可选的每本章节标题表（与 book_paths 对应）。"""
    all_ch = []
    assets = {}
    for bi, p in enumerate(book_paths):
        chs, aset = _extract_epub_chapters(p)
        for c in chs:
            c["title"] = c.get("title") or "第 %d 章" % (len(all_ch) + 1)
            all_ch.append(c)
        # 前缀化资源避免撞名
        for k, data in aset.items():
            assets["assets/b%d/%s" % (bi + 1, k.split("/", 1)[1] if k.startswith("assets/") else k)] = data
    # 重新改写章节中引用路径 assets/... -> assets/b{bi}/...
    return build_epub(out_path, title, author, series, chapters=all_ch, assets=assets)


def epub_merge_simple(out_path, book_paths, title, author=""):
    """合并时把每本的 assets 路径隔离，避免不同书图片重名。"""
    all_ch = []
    assets = {}
    for bi, p in enumerate(book_paths):
        chs, aset = _extract_epub_chapters(p)
        prefix = "assets/b%d/" % (bi + 1)
        for c in chs:
            body = c["body"]
            for old in aset:
                body = body.replace('"../' + old + '"', '"../' + prefix + old.split("/", 1)[1] + '"')
            c["body"] = body
            c["title"] = c.get("title") or "第 %d 章" % (len(all_ch) + 1)
            all_ch.append(c)
        for k, data in aset.items():
            assets[prefix + (k.split("/", 1)[1] if k.startswith("assets/") else k)] = data
    return build_epub(out_path, title, author, chapters=all_ch, assets=assets)


def epub_split(path, ranges, out_paths):
    """ranges: [(start_idx, end_idx)]（0 基、含两端）；out_paths: 对应输出路径。"""
    chapters, assets = _extract_epub_chapters(path)
    out = []
    for (a, b), op in zip(ranges, out_paths):
        a = max(0, a)
        b = min(len(chapters) - 1, b)
        if a > b:
            continue
        build_epub(op, os.path.splitext(os.path.basename(op))[0], chapters=chapters[a:b + 1], assets=assets)
        out.append(op)
    return out


def txt_to_epub(text, out_path, title, author="", pattern=None, chunk=6000):
    """按规则把 TXT 转为 EPUB3。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    chap = analyze_txt(text, pattern=pattern, chunk=chunk)
    chapters = []
    for i, (pos, ct) in enumerate(chap):
        end = chap[i + 1][0] if i + 1 < len(chap) else len(text)
        seg = text[pos:end]
        paras = [re.sub(r"[ \t\u3000]+", " ", x).strip() for x in seg.split("\n")]
        body = "".join("<p>%s</p>\n" % xml_escape(x) for x in paras if x)
        chapters.append({"title": ct, "body": body})
    if not chapters:
        chapters = [{"title": title, "body": "<p>%s</p>" % xml_escape(text[:1000])}]
    build_epub(out_path, title or "未命名", author or "", chapters=chapters)
    return out_path


# --------------------------------------------------------------------------
# TXT 净化 / 替换
# --------------------------------------------------------------------------
AD_PATTERNS = [
    r"https?://", r"www\.[A-Za-z0-9\-]+\.[a-z]{2,}", r"[A-Za-z0-9\-]+\.(?:com|net|org|cc|la|info|me|top|xyz)\b",
    r"笔趣阁", r"请记住本站", r"记住本站", r"本站域名", r"最新章节", r"无弹窗", r"更新最快",
    r"手机(?:用户)?请?(?:浏览|阅读)", r"下载.*txt", r"加入书签", r"全文阅读", r"免费阅读", r"首发",
    r"本章未完.*下一页", r"点击下一页", r"天才一秒记住", r"一秒记住", r"好看的小说",
]


def clean_txt_text(text, patterns=None, remove_dups=True, max_blank=2):
    """净化 TXT 正文：去广告行、压缩空行、去除连续重复段落。返回 (new_text, stats)。"""
    pats = patterns or AD_PATTERNS
    rxs = []
    for p in pats:
        try:
            rxs.append(re.compile(p, re.I))
        except re.error:
            continue
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\ufeff", "").replace("\u200b", "").replace("\u3000", " ")
    lines = text.split("\n")
    before_chars = len(text)
    kept = []
    removed = 0
    for ln in lines:
        s = ln.strip()
        if s and any(r.search(s) for r in rxs) and len(s) <= 120:
            removed += 1
            continue
        kept.append(ln.rstrip())
    # 压缩空行
    out = []
    blanks = 0
    dp = None
    dup = 0
    for ln in kept:
        s = ln.strip()
        if not s:
            blanks += 1
            if blanks <= max_blank:
                out.append("")
            continue
        blanks = 0
        if remove_dups and s == dp and len(s) > 6:
            dup += 1
            continue
        dp = s
        out.append(ln)
    new_text = "\n".join(out).strip() + "\n"
    stats = {"lines_removed": removed, "dup_removed": dup, "before_chars": before_chars, "after_chars": len(new_text)}
    return new_text, stats


def replace_txt_file(path, find, repl, apply=False):
    with open(path, "rb") as f:
        raw = f.read()
    text, enc = decode_text(raw)
    cnt = text.count(find) if find else 0
    samples = []
    if find and cnt:
        start = 0
        for _ in range(min(5, cnt)):
            pos = text.find(find, start)
            if pos < 0:
                break
            a, b = max(0, pos - 15), min(len(text), pos + len(find) + 15)
            samples.append(re.sub(r"\s+", " ", text[a:b]))
            start = pos + len(find)
    if apply and cnt:
        tmp = path + ".shuge_tmp"
        with open(tmp, "wb") as f:
            f.write(encode_like(text.replace(find, repl), enc))
        os.replace(tmp, path)
    return {"count": cnt, "files": 1 if cnt else 0, "applied": bool(apply and cnt), "samples": samples}


# --------------------------------------------------------------------------
# 残缺 EPUB 取证
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# 章节体检（重复 / 缺号 / 乱序 / 过短 / 乱码 / 广告）
# --------------------------------------------------------------------------
_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}
_CHAPTER_NO_RX = re.compile(r"第\s*([0-9０-９零〇一二两三四五六七八九十百千万]+)\s*([章节回话篇])")


def _cn_to_int(s):
    s = (s or "").strip().translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    if not s:
        return None
    if s.isdigit():
        return int(s)
    total = 0
    section = 0
    number = 0
    for ch in s:
        if ch in _CN_DIGITS:
            number = _CN_DIGITS[ch]
        elif ch in _CN_UNITS:
            unit = _CN_UNITS[ch]
            if number == 0:
                number = 1
            section += number * unit
            number = 0
        elif ch == "万":
            section += number
            total += section * 10000
            section = 0
            number = 0
        else:
            return None
    return total + section + number


def chapter_number(title):
    for m in _CHAPTER_NO_RX.finditer(title or ""):
        n = _cn_to_int(m.group(1))
        if n is not None and n > 0:
            return n
    return None


# 典型乱码模式：UTF-8 被误当 GBK/Latin-1/CP1252 解码后的高频特征
_MOJIBAKE_STRONG = re.compile(
    r"锟斤拷|烫烫烫|屯屯屯|ï»¿|"
    r"[ÃÂ][\u0080-\u00BF\u00A0-\u00FF]|â€[\u0080-\u00BF\u2018-\u201D]?|ã€|"
    r"[åæçèé][\u0080-\u00BF]"
)
# UTF-8 中文被当成 GBK 解码后常见的「汉字连串」特征字（连续出现 2 个以上才判定，降低误报）
_MOJIBAKE_CJK_RUN = re.compile(
    r"[锛銆鈥鐨鏄鍦浜浣璇杩榛鍚瀹鎴鍙鍏姝绗涔鎵鏂绔鎬绉娴楠鍥浠]{2,}"
)


def detect_mojibake(text):
    """识别常见乱码模式（如「锟斤拷」「Ã¤」「銆」「鈥」连串等）。
    返回 {"count": 处数, "samples": [上下文片段], "types": [类型说明]}。"""
    t = str(text or "")
    if not t:
        return {"count": 0, "samples": [], "types": []}
    count = 0
    samples = []
    types = []

    def add_sample(pos, seg, kind):
        nonlocal count
        count += 1
        if kind not in types:
            types.append(kind)
        if len(samples) < 6:
            a = max(0, pos - 8)
            c = min(len(t), pos + len(seg) + 10)
            sn = re.sub(r"\s+", " ", t[a:c]).strip()
            if sn and sn not in samples:
                samples.append(sn)

    for m in _MOJIBAKE_STRONG.finditer(t[:2_000_000]):
        seg = m.group(0)
        kind = "UTF-8 被当作 Latin-1/CP1252 解码" if any(ord(ch) < 0x400 and ord(ch) > 0x7F for ch in seg) else "替换字符/经典乱码"
        add_sample(m.start(), seg, kind)
    for m in _MOJIBAKE_CJK_RUN.finditer(t[:2_000_000]):
        seg = m.group(0)
        # 连续 2 个以上特征字才计为一处并逐字计数；单字不算
        n = len(seg)
        pos = m.start()
        for k in range(n):
            add_sample(pos + k, seg[k], "UTF-8 中文被当作 GBK 解码")
    # 返回按处数统计（连续乱码串按字符数）
    return {"count": count, "samples": samples, "types": types}


def level_for_score(score):
    if score >= 90:
        return "良好"
    if score >= 75:
        return "基本正常"
    if score >= 55:
        return "需留意"
    return "问题较多"


def recommend_txt_rule(text, current_regex=None, current_total=0, has_custom=False):
    """分析正文的编号样式与文首目录行密度，给出 TXT 分章规则切换建议。
    返回 None 或 {preset_id, name, regex, reason, toc_density_pct, body_matched}。"""
    sample = str(text or "")[:800_000]
    if len(sample) < 50:
        return None
    cur_pat = (current_regex or "").strip() or DEFAULT_TXT_PATTERN
    try:
        cur_rx = re.compile(cur_pat, re.M)
    except re.error:
        cur_rx = compile_chapter_re(DEFAULT_TXT_PATTERN)

    def stats(rx):
        ms = list(rx.finditer(sample))
        body = sum(1 for m in ms if m.start() > len(sample) * 0.08)
        return ms, body

    cur_ms, cur_body = stats(cur_rx)
    # 文首目录行密度：前 1/8 内容（至少前 60 行）里短行像章节/带页码点的比例
    head = sample[: max(500, len(sample) // 8)]
    hlines = [ln.strip() for ln in head.splitlines() if ln.strip()]
    hlines = hlines[:800]
    toc_like = 0
    if hlines:
        cand_rxs = []
        for p in TXT_RULE_PRESETS:
            try:
                cand_rxs.append(re.compile(p["regex"], re.M))
            except re.error:
                pass
        for ln in hlines:
            if len(ln) > 46:
                continue
            if re.search(r"(?:\.{3,}|…{2,}|·{3,})\s*\d*\s*$", ln) or (re.search(r"\s\d{1,4}$", ln) and len(ln) <= 40):
                toc_like += 1
            elif any(rx.match(ln) for rx in cand_rxs):
                toc_like += 1
    toc_density = int(round(100.0 * toc_like / max(1, len(hlines))))
    toc_dense = toc_like >= 5 and toc_density >= 28

    # 当前规则是否已经失效（退化成按 6000 字分节）
    cur_ok = cur_body >= 3
    best = None
    for p in TXT_RULE_PRESETS:
        try:
            rx = re.compile(p["regex"], re.M)
        except re.error:
            continue
        ms, body = stats(rx)
        if best is None or body > best["body"] or (body == best["body"] and p["id"] == "cn_only" and best["id"] == "default"):
            best = {"id": p["id"], "name": p["name"], "regex": p["regex"], "body": body, "total": len(ms)}
    if not best or best["body"] < 3:
        return None
    same_as_current = (best["regex"].strip() == cur_pat.strip()) or (not has_custom and best["id"] == "default")
    need = False
    reason = ""
    if not cur_ok:
        need = True
        reason = "当前规则几乎没有匹配到章节标题（可能退化成按 6000 字分节），检测到正文的编号样式更接近「%s」（正文中匹配 %d 处）。" % (best["name"], best["body"])
    elif has_custom and best["body"] > max(3, cur_body * 1.25):
        need = True
        reason = "当前自定义规则只匹配到约 %d 处章节，检测到「%s」能匹配到 %d 处，可能更贴合本书的编号样式。" % (cur_body, best["name"], best["body"])
    if toc_dense:
        # 文首目录密集：如果当前是通用默认规则，推荐更严格的同类预设
        if not need and (not has_custom) and best["id"] == "default":
            cn = next((p for p in TXT_RULE_PRESETS if p["id"] == "cn_only"), None)
            if cn:
                try:
                    cn_rx = re.compile(cn["regex"], re.M)
                    _m, cn_body = stats(cn_rx)
                except re.error:
                    cn_body = 0
                if cn_body >= 3:
                    best = {"id": cn["id"], "name": cn["name"], "regex": cn["regex"], "body": cn_body, "total": 0}
                    same_as_current = False
                    need = True
                    reason = "检测到文首目录行较密（约 %d%% 的短行像目录/章节标题），通用规则容易把目录行也算成章节、产生重复标题；建议切换为更严格的「%s」。" % (toc_density, cn["name"])
        if not reason:
            reason = "检测到文首目录行较密（约 %d%%），目录行可能被算进章节；可用「TXT 整理」检查是否需要更严格的规则。" % toc_density
    if not need or same_as_current:
        return None
    return {
        "preset_id": best["id"], "name": best["name"], "regex": best["regex"],
        "reason": reason, "toc_density_pct": toc_density, "body_matched": best["body"],
        "current_body_matched": cur_body, "current_total": current_total,
    }


def chapter_health(chapters, mojibake=None):
    """chapters: [{i, title, chars, garbled?, ad_lines?}]；mojibake: detect_mojibake() 结果 -> 体检报告 dict"""
    chapters = list(chapters or [])
    mojibake = mojibake or {"count": 0, "samples": [], "types": []}
    total = len(chapters)
    total_chars = sum(int(c.get("chars") or 0) for c in chapters)
    empty = [c for c in chapters if int(c.get("chars") or 0) == 0]
    short = [c for c in chapters if 0 < int(c.get("chars") or 0) < 200]
    garbled = sum(int(c.get("garbled") or 0) for c in chapters)
    ad_lines = sum(int(c.get("ad_lines") or 0) for c in chapters)
    # 重复标题
    tmap = {}
    for c in chapters:
        t = re.sub(r"\s+", "", c.get("title") or "")
        if t:
            tmap.setdefault(t, []).append(c)
    dup_titles = []
    dup_idx = set()
    for t, arr in tmap.items():
        if len(arr) > 1:
            dup_titles.append({"title": arr[0].get("title") or t, "chapters": [a.get("i") for a in arr]})
            for a in arr:
                dup_idx.add(a.get("i"))
    dup_titles.sort(key=lambda x: -len(x["chapters"]))
    # 编号体检
    nums = []
    for c in chapters:
        n = chapter_number(c.get("title") or "")
        if n is not None:
            nums.append((c.get("i"), n, c.get("title") or ""))
    num_dups = []
    gaps = []
    out_of_order = []
    missing_total = 0
    prev = None
    prev_i = None
    seen = {}
    for idx, n, title in nums:
        if n in seen:
            first_i = seen[n]
            if (idx - first_i) < 300 or re.sub(r"\s+", "", title) in [re.sub(r"\s+", "", x[2]) for x in nums if x[1] == n]:
                num_dups.append({"num": n, "chapters": [first_i, idx]})
                continue
        else:
            seen[n] = idx
        if prev is not None:
            if n > prev + 1:
                miss = list(range(prev + 1, min(n, prev + 21)))
                missing_total += (n - prev - 1)
                gaps.append({"after": prev, "before": n, "missing": miss})
            elif n < prev:
                if n <= 2 and prev >= 10:
                    prev = n
                    prev_i = idx
                    continue
                out_of_order.append({"i": idx, "title": title[:40], "num": n, "prev": prev})
        prev = n
        prev_i = idx
    # 评分
    score = 100
    score -= min(30, len(empty) * 10)
    score -= min(15, len(short))
    score -= min(15, len(dup_titles) * 5)
    score -= min(15, missing_total * 2)
    score -= min(10, len(out_of_order) * 2)
    if garbled > 0:
        score -= min(20, 5 + garbled // 10)
    moji_count = int(mojibake.get("count") or 0)
    if moji_count > 0:
        score -= min(18, 5 + moji_count // 8)
    if ad_lines > 0:
        score -= min(10, 2 + ad_lines // 5)
    score = max(0, int(round(score)))
    level = level_for_score(score)
    findings = []
    suggestions = []
    if total == 0:
        findings.append("没有识别到任何章节（文件可能是空的，或需要的分章规则不一样）")
    if len(empty):
        findings.append("%d 个空章节（只有标题没有正文）" % len(empty))
        suggestions.append("空章节可能是分章规则切错，可到「TXT 整理」换一个规则或自定义正则。")
    if len(short):
        findings.append("%d 个章节正文不足 200 字（可能缺内容或只是引子/公告）" % len(short))
        suggestions.append("过短章节太多时，常见原因是文件混入目录行或分章过碎；可用「TXT 整理」检查分章规则。")
    if len(dup_titles):
        findings.append("%d 组章节标题重复（可能是重复粘贴/合并造成的重复章）" % len(dup_titles))
        suggestions.append("重复章节可先在详情里「编辑 EPUB / TXT 整理」搜索重复标题或批量替换清理；操作前系统会自动备份。")
    if gaps:
        findings.append("章节编号存在 %d 处跳号（共缺 %d 个编号，如第 %d 章后直接到第 %d 章）" % (
            len(gaps), missing_total, gaps[0]["after"], gaps[0]["before"]))
        suggestions.append("跳号常见于删减版或漏抓章节；如果缺得很多，建议换更完整的版本（星流书阁的疑似重复功能可以帮你对比多个版本的文件大小）。")
    if out_of_order:
        findings.append("%d 处章节编号倒序（可能章序错乱）" % len(out_of_order))
        suggestions.append("章序错乱的 EPUB 可用「拆分卷」或重新导入更整齐的版本。")
    if len(num_dups):
        findings.append("%d 处章节编号重复（不同章节用了同一个编号）" % len(num_dups))
    if garbled:
        findings.append("正文中有 %d 个乱码替换字符，可能有编码问题" % garbled)
        suggestions.append("TXT 可尝试在「TXT 整理」里重新判断编码，或换一个 UTF-8/GBK 版本。")
    if moji_count:
        ex = "、".join((mojibake.get("samples") or [])[:2])
        findings.append("检测到约 %d 处典型乱码模式（如「锟斤拷」「Ã¤」或 UTF-8 中文被当成 GBK 解码后的连串生僻字）%s" % (
            moji_count, ("，例：" + ex) if ex else ""))
        suggestions.append("这种乱码通常是文件原本的编码被错误解码（如 UTF-8 被当 GBK）或源文件本身已损坏：TXT 可换正确编码重新保存/另存后再入库，EPUB 建议从规范来源重新获取。")
    if ad_lines:
        findings.append("正文中检测到约 %d 行疑似广告/网址（如「最新网址」「请收藏」等）" % ad_lines)
        suggestions.append("TXT 可用「净化正文」一键去广告行、压缩空行（修改前自动备份）。")
    if not findings:
        findings.append("没有发现明显的章节结构问题")
    return {
        "total": total, "total_chars": total_chars, "score": score, "level": level,
        "empty_count": len(empty), "empty": [{"i": c.get("i"), "title": (c.get("title") or "")[:60]} for c in empty[:30]],
        "short_count": len(short), "short": [{"i": c.get("i"), "title": (c.get("title") or "")[:60], "chars": c.get("chars")} for c in short[:30]],
        "dup_count": len(dup_titles), "dup_titles": [{"title": d["title"][:60], "chapters": d["chapters"][:20]} for d in dup_titles[:20]],
        "numbered": len(nums),
        "number_dups": num_dups[:20],
        "gaps": [{"after": g["after"], "before": g["before"], "missing": g["missing"][:20]} for g in gaps[:20]],
        "out_of_order": out_of_order[:20],
        "missing_total": missing_total,
        "garbled": garbled, "mojibake_count": moji_count,
        "mojibake_samples": (mojibake.get("samples") or [])[:6],
        "mojibake_types": (mojibake.get("types") or [])[:4],
        "ad_lines": ad_lines,
        "findings": findings, "suggestions": suggestions,
    }


def forensics(path):
    """对残缺（截断）的 zip/epub 做只读取证：尽量恢复本地文件头列表，判断有没有正文。"""
    res = {"size": 0, "has_eocd": False, "entries": [], "html_files": 0, "html_with_data": 0, "verdict": ""}
    try:
        with open(path, "rb") as f:
            data = f.read(64 * 1024 * 1024 + 1)
        res["size"] = os.path.getsize(path)
    except Exception as e:
        res["verdict"] = "读取失败：%s" % e
        return res
    res["has_eocd"] = data.rfind(b"PK\x05\x06") >= 0
    pos = 0
    seen = set()
    n = len(data)
    while True:
        i = data.find(b"PK\x03\x04", pos)
        if i < 0 or i + 30 > n:
            break
        try:
            flags = int.from_bytes(data[i + 6:i + 8], "little")
            method = int.from_bytes(data[i + 8:i + 10], "little")
            csize = int.from_bytes(data[i + 18:i + 22], "little")
            usize = int.from_bytes(data[i + 22:i + 26], "little")
            fnlen = int.from_bytes(data[i + 26:i + 28], "little")
            extralen = int.from_bytes(data[i + 28:i + 30], "little")
            if fnlen <= 0 or fnlen > 1024 or i + 30 + fnlen > n:
                pos = i + 4
                continue
            name = data[i + 30:i + 30 + fnlen].decode("utf-8", "replace")
            if not name or "/" not in name and not name.lower().endswith((".xml", ".opf", ".ncx", ".html", ".xhtml")):
                pos = i + 4
                continue
            key = name
            if key not in seen:
                seen.add(key)
                res["entries"].append({"name": name, "usize": usize, "csize": csize, "flags": flags, "method": method})
            pos = i + 30 + fnlen + extralen + (csize if csize and not (flags & 0x08) else 1)
            if csize == 0:
                pos = i + 4
        except Exception:
            pos = i + 4
    res["entries"] = res["entries"][:200]
    for e in res["entries"]:
        low = e["name"].lower()
        if low.endswith((".html", ".xhtml", ".htm")):
            res["html_files"] += 1
            if e["usize"] > 200 and e["name"].lower() not in ("nav.xhtml", "nav.html", "toc.xhtml", "toc.html"):
                res["html_with_data"] += 1
    cover_like = any(e["name"].lower().endswith((".jpg", ".jpeg", ".png", ".gif")) for e in res["entries"])
    if not res["entries"]:
        res["verdict"] = "文件头全部损坏，无法恢复任何内容"
    elif res["html_with_data"] == 0:
        res["verdict"] = "只找到目录/字体/图片等结构文件，没有可读正文，无法修复，需重新下载"
    elif not res["has_eocd"]:
        res["verdict"] = "发现若干带数据的正文文件，可尝试用「修复 EPUB」抢救（可能缺章）"
    else:
        res["verdict"] = "结构完整，可直接用「修复 EPUB」检查"
    res["has_images"] = cover_like
    return res


def forensics_markdown(rows):
    lines = ["# 星流书阁 · 残缺 EPUB 取证报告", "", "生成时间：%s" % time.strftime("%Y-%m-%d %H:%M:%S"), "",
             "| 文件名 | 大小 | 可恢复条目 | 正文文件 | 判定 |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append("| %s | %.2f MB | %d | %d | %s |" % (
            (r.get("name") or "").replace("|", "\\|"), (r.get("size") or 0) / 1048576.0,
            len(r.get("entries") or []), r.get("html_with_data", 0), r.get("verdict", "")))
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# 文件名规范化
# --------------------------------------------------------------------------
def safe_filename_part(s, maxlen=80):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", str(s or ""))
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:maxlen] or ""


def render_name_template(tpl, title, author="", series="", ext="", index=""):
    t = tpl or "{title}"
    out = t.replace("{title}", title or "未命名").replace("{author}", author or "").replace("{series}", series or "")
    out = out.replace("{ext}", ("." + ext) if ext and not ext.startswith(".") else ext or "")
    out = out.replace("{index}", str(index or ""))
    out = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", out)
    out = re.sub(r"\s+", " ", out).strip(" .-_")
    return (out[:150] or "未命名") + (("." + ext.lstrip(".")) if ext and not out.lower().endswith("." + ext.lower().lstrip(".")) else "")