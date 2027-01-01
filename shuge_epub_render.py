#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 · EPUB 渲染净化模块（纯标准库、零外联）。

职责边界：
  1. 判断引用是否为外部 / 协议相对 / 脚本类 URL（is_blocked_resource）；
  2. 原书 CSS 的读取、作用域隔离、@import 展开、url() 本地化与危险声明过滤；
  3. 章节 HTML 净化：保留语义标签、原书 class/style 与内嵌字体引用，
     并支持安全的 SVG 内联矢量图与 MathML 公式，全部沿用离线资源改写。

本模块不依赖 server.py，可单独导入做单元测试；server.py 只做兼容别名导入。
"""
import html as htmlmod
import re
import threading
import urllib.parse
from collections import OrderedDict
from html.parser import HTMLParser


class TextLRU:
    """线程安全的有界字符串缓存：按条目数与总字符预算淘汰，供渲染层热路径复用。"""

    def __init__(self, max_entries=128, max_chars=4_000_000, max_entry_chars=800_000):
        self.max_entries = int(max_entries)
        self.max_chars = int(max_chars)
        self.max_entry_chars = int(max_entry_chars)
        self._data = OrderedDict()
        self._chars = 0
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            val = self._data.get(key)
            if val is not None:
                self._data.move_to_end(key)
            return val

    def put(self, key, value):
        if not isinstance(value, str):
            return
        size = len(value)
        if size > self.max_entry_chars:
            return
        with self._lock:
            old = self._data.pop(key, None)
            if old is not None:
                self._chars -= len(old)
            self._data[key] = value
            self._chars += size
            while self._data and (len(self._data) > self.max_entries
                                  or (self._chars > self.max_chars and len(self._data) > 1)):
                _, dropped = self._data.popitem(last=False)
                self._chars -= len(dropped)

    def clear(self):
        with self._lock:
            self._data.clear()
            self._chars = 0

    def __len__(self):
        with self._lock:
            return len(self._data)

# --------------------------------------------------------------------------
# 资源引用安全判定
# --------------------------------------------------------------------------
URL_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
DATA_BITMAP_RE = re.compile(r"^data:image/(png|jpe?g|gif|webp)\b", re.I)


def is_blocked_resource(href):
    """判断图片/链接引用是否为外部、协议相对或脚本类 URL。
    必须在斜杠折叠/归一之前完成拦截：先解百分号编码、去空白、反斜杠归一再判定。"""
    raw = urllib.parse.unquote(str(href or ""), errors="ignore")
    raw = re.sub(r"\s+", "", raw).replace("\\", "/")
    if not raw:
        return True
    if raw.startswith("//"):  # 协议相对 //host/...（含 /\host、%2F%2Fhost 变体）
        return True
    if URL_SCHEME_RE.match(raw):
        low = raw.lower()
        if low.startswith("data:"):
            return not bool(DATA_BITMAP_RE.match(low))  # 仅放行位图，脚本 SVG/HTML data: 拦截
        return True  # http/https/mailto/javascript/file/chrome-extension 等一律拦截
    return False


# --------------------------------------------------------------------------
# 原书 CSS 还原
# --------------------------------------------------------------------------
EPUB_CSS_MAX_BYTES = 2 * 1024 * 1024
_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_CSS_URL_RE = re.compile(r"url\(\s*(?:\"([^\"]*)\"|'([^']*)'|([^)]*?))\s*\)", re.I | re.S)
_CSS_IMPORT_RE = re.compile(
    r"@import\s+(?:url\(\s*(?:\"([^\"]*)\"|'([^']*)'|([^)]*?))\s*\)|[\"']([^\"']+)[\"'])[^;{}]*;?",
    re.I | re.S)
_CSS_DANGER_RE = re.compile(r"expression\s*\(|javascript\s*:|vbscript\s*:|behavior\s*:|-moz-binding|@import", re.I)
_CSS_ATTR_RE = re.compile(r"""([A-Za-z_:][-A-Za-z0-9_:.]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""")
_SAFE_FRAGMENT_RE = re.compile(r"^[A-Za-z0-9_\-.]{1,120}$")


def decode_css_bytes(b):
    """CSS 默认 UTF-8；否则尊重 @charset，最后按 Latin-1 无损回退。"""
    if b[:3] == b"\xef\xbb\xbf":
        return b[3:].decode("utf-8", "replace")
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        pass
    m = re.match(rb'\s*@charset\s+["\']([\w-]+)["\']', b[:300])
    if m:
        try:
            return b.decode(m.group(1).decode("ascii", "ignore"), "replace")
        except Exception:
            pass
    return b.decode("latin-1", "replace")


def html_tag_attrs(tag_text):
    d = {}
    for m in _CSS_ATTR_RE.finditer(tag_text or ""):
        val = next((g for g in m.groups()[1:] if g is not None), "")
        d[m.group(1).lower()] = htmlmod.unescape(val)
    return d


def _split_top_level_css(text, sep):
    parts, buf = [], []
    depth = 0
    quote = ""
    i = 0
    n = len(text or "")
    while i < n:
        ch = text[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                buf.append(text[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = ""
        elif ch in ("\"", "'"):
            quote = ch
            buf.append(ch)
        elif ch in "([{":
            depth += 1
            buf.append(ch)
        elif ch in ")]}":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == sep and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return parts


def _find_matching_css_brace(s, open_idx):
    depth = 0
    quote = ""
    i = open_idx
    n = len(s)
    while i < n:
        ch = s[i]
        if quote:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                quote = ""
        elif ch in ("\"", "'"):
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _safe_css_url(raw, resolver):
    u = str(raw or "").strip()
    if not u:
        return 'url("data:,")'
    if u.startswith("#"):
        frag = re.sub(r"[^A-Za-z0-9_\-.]", "", u[1:])
        return ('url("#' + frag + '")') if frag else 'url("data:,")'
    low = u.lower()
    if low.startswith("data:"):
        return ('url("' + u.replace('"', "%22") + '")') if DATA_BITMAP_RE.match(low) else 'url("data:,")'
    if is_blocked_resource(u):
        return 'url("data:,")'
    out = resolver(u)
    if not out:
        return 'url("data:,")'
    return 'url("' + str(out).replace('"', "%22") + '")'


def rewrite_css_urls(css, resolver):
    def repl(m):
        raw = next((g for g in m.groups() if g is not None), "")
        return _safe_css_url(raw, resolver)
    return _CSS_URL_RE.sub(repl, str(css or ""))


def _sanitize_css_declarations(text):
    out = []
    for part in _split_top_level_css(str(text or ""), ";"):
        p = part.strip()
        if not p:
            continue
        if _CSS_DANGER_RE.search(p):
            continue
        p = re.sub(r"(?i)(position\s*:\s*)(fixed|sticky)\b", r"\1static", p)
        out.append(p)
    return ";".join(out) + (";" if out else "")


def _scope_one_css_selector(sel, scope):
    s = re.sub(r"\s+", " ", str(sel or "").strip())
    if not s:
        return ""
    # 原书常见 html body p / html > body > p / :root 链：折叠成单一阅读容器作用域，
    # 保留最后一个组合符（body > p → #r-content > p），避免出现 "#r-content body p" 失效。
    rest = s
    matched_root = False
    last_sep = " "
    while rest:
        m = re.match(r"^(?:html|body|:root)(?=$|[\s>+~])", rest, re.I)
        if not m:
            break
        matched_root = True
        tail = rest[m.end():]
        if not tail.strip():
            rest = ""
            break
        if tail[0].isspace() or tail[0] in ">+~":
            lead = tail.lstrip()
            if lead and lead[0] in ">+~":
                op = lead[0]
                rest = lead[1:].lstrip()
                last_sep = " " + op + " "
            else:
                rest = lead
                last_sep = " "
        else:
            break
    if matched_root:
        if not rest:
            return scope
        # html body.foo p → #r-content.foo p（保留 body 限定，行为与旧版一致）
        mq = re.match(r"^body(?=[.#\[:])", rest, re.I)
        if mq:
            return scope + rest[4:]
        return scope + last_sep + rest
    # 兼容 html/body/:root 带限定或伪类开头的旧行为
    s = re.sub(r"^(?:html\s+)?(?:html|body|:root)(?=$|[\s>+~.#\[:])", scope, s, flags=re.I)
    if not s.startswith(scope):
        s = scope + " " + s
    return s


def scope_epub_css(css, scope="#r-content"):
    """给书籍 CSS 的每个选择器加上阅读容器作用域，避免污染应用界面。
    支持 @media / @supports / @layer / @font-face / @keyframes；丢弃 @import、@page 等不适用规则。"""
    s = _CSS_COMMENT_RE.sub(" ", str(css or "")).replace("<!--", " ").replace("-->", " ")
    out = []
    i = 0
    n = len(s)
    while i < n:
        while i < n and s[i].isspace():
            i += 1
        if i >= n:
            break
        j = i
        quote = ""
        paren = 0
        bracket = 0
        while j < n:
            ch = s[j]
            if quote:
                if ch == "\\" and j + 1 < n:
                    j += 2
                    continue
                if ch == quote:
                    quote = ""
            elif ch in ("\"", "'"):
                quote = ch
            elif ch == "(":
                paren += 1
            elif ch == ")":
                paren = max(0, paren - 1)
            elif ch == "[":
                bracket += 1
            elif ch == "]":
                bracket = max(0, bracket - 1)
            elif paren == 0 and bracket == 0 and ch in "{;":
                break
            j += 1
        if j >= n:
            break
        prelude = s[i:j].strip()
        if s[j] == ";":
            i = j + 1
            continue
        end = _find_matching_css_brace(s, j)
        if end < 0:
            break
        block = s[j + 1:end]
        i = end + 1
        if not prelude:
            continue
        if prelude.startswith("@"):
            m = re.match(r"@([-\w]+)\s*(.*)$", prelude, re.S)
            if not m:
                continue
            name = m.group(1).lower()
            rest = m.group(2).strip()
            if name in ("media", "supports", "layer", "container"):
                inner = scope_epub_css(block, scope)
                if inner.strip():
                    out.append("@" + name + ((" " + rest) if rest else "") + "{" + inner + "}")
            elif name == "font-face" or name.endswith("keyframes"):
                body = _sanitize_css_declarations(block)
                if body:
                    out.append("@" + name + ((" " + rest) if rest else "") + "{" + body + "}")
            # 其它 at-rule（@page、@charset、@namespace 等）不注入阅读页
            continue
        body = _sanitize_css_declarations(block)
        if not body:
            continue
        sels = []
        for part in _split_top_level_css(prelude, ","):
            sc = _scope_one_css_selector(part, scope)
            if sc and sc not in sels:
                sels.append(sc)
        if sels:
            out.append(", ".join(sels) + "{" + body + "}")
    res = "".join(out)
    # 防止样式文本提前闭合 <style> 标签
    return res.replace("</", "<\\/")


def sanitize_inline_style(style, resolver):
    s = _CSS_COMMENT_RE.sub(" ", str(style or ""))
    if not s.strip():
        return ""
    s = rewrite_css_urls(s, resolver)
    out = _sanitize_css_declarations(s).replace("</", "<\\/")
    return out[:4000]


# --------------------------------------------------------------------------
# 章节 HTML / SVG / MathML 净化
# --------------------------------------------------------------------------
_SVG_TAG_CANON = {
    "svg": "svg", "g": "g", "defs": "defs", "symbol": "symbol", "use": "use",
    "title": "title", "desc": "desc", "view": "view",
    "path": "path", "rect": "rect", "circle": "circle", "ellipse": "ellipse",
    "line": "line", "polyline": "polyline", "polygon": "polygon",
    "text": "text", "tspan": "tspan", "textpath": "textPath",
    "marker": "marker", "lineargradient": "linearGradient",
    "radialgradient": "radialGradient", "stop": "stop",
    "clippath": "clipPath", "mask": "mask", "pattern": "pattern", "image": "image",
}
_SVG_ELEMENTS = set(_SVG_TAG_CANON)

_SVG_ATTR_CANON = {
    "viewbox": "viewBox", "preserveaspectratio": "preserveAspectRatio",
    "d": "d", "points": "points", "x": "x", "y": "y", "x1": "x1", "y1": "y1",
    "x2": "x2", "y2": "y2", "cx": "cx", "cy": "cy", "r": "r", "rx": "rx",
    "ry": "ry", "fx": "fx", "fy": "fy", "fr": "fr", "width": "width",
    "height": "height", "offset": "offset", "transform": "transform",
    "gradienttransform": "gradientTransform", "gradientunits": "gradientUnits",
    "spreadmethod": "spreadMethod", "patternunits": "patternUnits",
    "patterncontentunits": "patternContentUnits", "patterntransform": "patternTransform",
    "clippathunits": "clipPathUnits", "maskunits": "maskUnits",
    "maskcontentunits": "maskContentUnits", "markerwidth": "markerWidth",
    "markerheight": "markerHeight", "refx": "refX", "refy": "refY",
    "orient": "orient", "markerunits": "markerUnits", "textlength": "textLength",
    "lengthadjust": "lengthAdjust", "startoffset": "startOffset", "method": "method",
    "spacing": "spacing", "side": "side", "fill": "fill", "fill-opacity": "fill-opacity",
    "fill-rule": "fill-rule", "stroke": "stroke", "stroke-width": "stroke-width",
    "stroke-linecap": "stroke-linecap", "stroke-linejoin": "stroke-linejoin",
    "stroke-miterlimit": "stroke-miterlimit", "stroke-dasharray": "stroke-dasharray",
    "stroke-dashoffset": "stroke-dashoffset", "stroke-opacity": "stroke-opacity",
    "opacity": "opacity", "color": "color", "stop-color": "stop-color",
    "stop-opacity": "stop-opacity", "font-family": "font-family", "font-size": "font-size",
    "font-weight": "font-weight", "font-style": "font-style", "font-variant": "font-variant",
    "text-anchor": "text-anchor", "dominant-baseline": "dominant-baseline",
    "alignment-baseline": "alignment-baseline", "baseline-shift": "baseline-shift",
    "letter-spacing": "letter-spacing", "word-spacing": "word-spacing",
    "dx": "dx", "dy": "dy", "rotate": "rotate", "visibility": "visibility",
    "display": "display", "overflow": "overflow", "vector-effect": "vector-effect",
    "paint-order": "paint-order", "shape-rendering": "shape-rendering",
    "text-rendering": "text-rendering", "image-rendering": "image-rendering",
    "clip-path": "clip-path", "clip-rule": "clip-rule", "mask": "mask",
    "marker-start": "marker-start", "marker-mid": "marker-mid", "marker-end": "marker-end",
    "role": "role", "aria-label": "aria-label", "aria-hidden": "aria-hidden",
    "focusable": "focusable",
}

_MATH_ELEMENTS = {
    "math", "mrow", "mi", "mn", "mo", "ms", "mtext", "mspace", "mfrac",
    "msqrt", "mroot", "msup", "msub", "msubsup", "munder", "mover",
    "munderover", "mtable", "mtr", "mtd", "mstyle", "mpadded", "mphantom",
    "menclose", "mfenced", "mmultiscripts", "mprescripts", "none", "semantics",
}
_MATH_ATTRS = {
    "display", "displaystyle", "scriptlevel", "mathvariant", "mathsize",
    "mathcolor", "mathbackground", "linethickness", "numalign", "denomalign",
    "bevelled", "stretchy", "symmetric", "maxsize", "minsize", "largeop",
    "movablelimits", "accent", "accentunder", "columnalign", "columnspacing",
    "columnspan", "rowalign", "rowspacing", "rowspan", "frame", "framespacing",
    "equalrows", "equalcolumns", "side", "minlabelspacing", "width", "height",
    "depth", "lspace", "rspace", "voffset", "open", "close", "separators",
    "form", "fence", "separator", "alttext", "intent",
}
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class Sanitizer(HTMLParser):
    """把 EPUB 章节 HTML 清洗成安全、统一的阅读器 HTML。"""

    ALLOWED = {
        "p", "div", "span", "br", "hr", "h1", "h2", "h3", "h4", "h5", "h6",
        "b", "strong", "i", "em", "u", "s", "del", "ins", "blockquote", "img",
        "sub", "sup", "ruby", "rt", "rp", "ol", "ul", "li", "pre", "code",
        "table", "thead", "tbody", "tfoot", "tr", "td", "th", "caption", "figure",
        "figcaption", "small", "big", "center", "dl", "dt", "dd",
        "section", "article", "aside", "header", "footer", "nav", "main",
        "details", "summary", "mark", "q", "cite", "abbr", "time", "wbr",
        "colgroup", "col", "hgroup", "address", "kbd", "samp", "var", "dfn",
        "bdo", "menu", "dir",
    }
    VOID = {"br", "hr", "img", "wbr", "col"}
    # 这些标签连同内部文本整段跳过：脚本、样式、嵌入文档、SVG 主动画与事件处理器
    SKIP = {
        "script", "style", "noscript", "head",
        "foreignobject", "iframe", "object", "embed", "applet", "template",
        "animate", "animatemotion", "animatetransform", "set", "discard",
        "handler", "listener", "cursor",
        "annotation", "annotation-xml",
    }
    SAFE_ID_RE = re.compile(r"^[\w\u4e00-\u9fff.\-:]{1,120}$")
    INTERNAL_LINK_EXT = (".xhtml", ".html", ".htm", ".xht")

    def __init__(self, resolver):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0
        self.resolver = resolver
        self._stack = []  # 记录已开标签（用于闭合 a/span、svg/math 等）
        self.svg_depth = 0
        self.math_depth = 0

    # ---- HTML 属性 ----
    def _safe_id(self, d):
        v = str(d.get("id") or "").strip()
        return v if self.SAFE_ID_RE.match(v) else ""

    @staticmethod
    def _safe_class(v):
        s = re.sub(r"[^\w\-\u4e00-\u9fff]+", " ", str(v or "")).strip()
        parts = s.split()[:12]
        return " ".join(parts)[:160]

    def _open_attrs(self, tag, d):
        """输出允许元素上的安全属性：id/class、清洗后的内联样式及少量无脚本语义属性。"""
        out = []
        sid = self._safe_id(d)
        if sid:
            out.append(' id="%s"' % htmlmod.escape(sid, quote=True))
        cls = self._safe_class(d.get("class"))
        if cls:
            out.append(' class="%s"' % htmlmod.escape(cls, quote=True))
        st = sanitize_inline_style(d.get("style"), self.resolver)
        if st:
            out.append(' style="%s"' % htmlmod.escape(st, quote=True))
        lang = re.sub(r"[^\w\s\-]", "", str(d.get("lang") or d.get("xml:lang") or "")).strip()[:40]
        if lang:
            out.append(' lang="%s"' % htmlmod.escape(lang, quote=True))
        title = str(d.get("title") or "").strip()
        if title:
            out.append(' title="%s"' % htmlmod.escape(title[:160], quote=True))
        dr = str(d.get("dir") or "").lower()
        if dr in ("ltr", "rtl", "auto"):
            out.append(' dir="%s"' % dr)
        ep = re.sub(r"[^\w\-\s]", " ", str(d.get("epub:type") or d.get("data-epub-type") or "")).strip()[:80]
        if ep:
            out.append(' data-epub-type="%s"' % htmlmod.escape(ep, quote=True))
        role = re.sub(r"[^\w\-\s]", " ", str(d.get("role") or "")).strip()[:60]
        if role:
            out.append(' role="%s"' % htmlmod.escape(role, quote=True))
        if tag in ("td", "th"):
            for k in ("colspan", "rowspan"):
                v = str(d.get(k) or "").strip()
                if re.match(r"^\d{1,3}$", v):
                    out.append(' %s="%s"' % (k, v))
            sc = str(d.get("scope") or "").strip().lower()
            if sc in ("row", "col", "rowgroup", "colgroup"):
                out.append(' scope="%s"' % sc)
        if tag in ("img", "table", "td", "th", "col", "colgroup"):
            for k in ("width", "height"):
                v = str(d.get(k) or "").strip()
                if re.match(r"^\d{1,4}%?$", v):
                    out.append(' %s="%s"' % (k, v))
        if tag == "table":
            for k in ("border", "cellpadding", "cellspacing"):
                v = str(d.get(k) or "").strip()
                if re.match(r"^\d{1,3}%?$", v):
                    out.append(' %s="%s"' % (k, v))
        if tag == "ol":
            v = str(d.get("start") or "").strip()
            if re.match(r"^-?\d{1,6}$", v):
                out.append(' start="%s"' % v)
            tp = str(d.get("type") or "").strip()
            if tp in ("1", "a", "A", "i", "I"):
                out.append(' type="%s"' % tp)
        if tag == "li":
            v = str(d.get("value") or "").strip()
            if re.match(r"^-?\d{1,6}$", v):
                out.append(' value="%s"' % v)
        if tag in ("p", "div", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6"):
            al = str(d.get("align") or "").lower()
            if al in ("left", "right", "center", "justify"):
                out.append(' align="%s"' % al)
        return "".join(out)

    # ---- SVG / MathML 属性 ----
    def _svg_common_attrs(self, d):
        out = []
        sid = self._safe_id(d)
        if sid:
            out.append(' id="%s"' % htmlmod.escape(sid, quote=True))
        cls = self._safe_class(d.get("class"))
        if cls:
            out.append(' class="%s"' % htmlmod.escape(cls, quote=True))
        st = sanitize_inline_style(d.get("style"), self.resolver)
        if st:
            out.append(' style="%s"' % htmlmod.escape(st, quote=True))
        return "".join(out)

    @staticmethod
    def _safe_markup_value(name, value, limit=2048):
        v = str(value or "").strip()
        if not v:
            return ""
        v = _CTRL_RE.sub("", v)
        if name == "d":
            if not re.match(r"^[MmZzLlHhVvCcSsQqTtAa0-9eE.,+\-\s]*$", v):
                return ""
            return v[:16000]
        if "url(" in v.lower():
            def repl(m):
                raw = next((g for g in m.groups() if g is not None), "").strip()
                if raw.startswith("#") and _SAFE_FRAGMENT_RE.match(raw[1:]):
                    return "url(#%s)" % raw[1:]
                return "none"
            v = _CSS_URL_RE.sub(repl, v)
            if re.search(r"(?i)url\(\s*(?!#)", v):
                return ""
        if re.search(r"(?i)javascript\s*:|vbscript\s*:|expression\s*\(|@import|</", v):
            return ""
        return v[:limit]

    def _svg_attrs(self, tag, d):
        out = [self._svg_common_attrs(d)]
        for low, canon in _SVG_ATTR_CANON.items():
            if low not in d:
                continue
            v = self._safe_markup_value(low, d.get(low), 16000 if low == "d" else 2048)
            if v:
                out.append(' %s="%s"' % (canon, htmlmod.escape(v, quote=True)))
        return "".join(out)

    def _math_attrs(self, d):
        out = []
        for k in ("id", "class", "dir", "title", "lang"):
            v = str(d.get(k) or "").strip()
            if not v:
                continue
            if k == "id" and not Sanitizer.SAFE_ID_RE.match(v):
                continue
            if k == "class":
                v = Sanitizer._safe_class(v)
            elif k != "title":
                v = re.sub(r"[^\w\s\-]", "", v)[:40]
            else:
                v = _CTRL_RE.sub("", v)[:160]
            if v:
                out.append(' %s="%s"' % (k, htmlmod.escape(v, quote=True)))
        st = sanitize_inline_style(d.get("style"), self.resolver)
        if st:
            out.append(' style="%s"' % htmlmod.escape(st, quote=True))
        for k in _MATH_ATTRS:
            if k not in d:
                continue
            v = Sanitizer._safe_markup_value(k, d.get(k), 2048)
            if v:
                out.append(' %s="%s"' % (k, htmlmod.escape(v, quote=True)))
        return "".join(out)

    def _emit_img(self, src, d):
        url = self.resolver(src)
        if not url:
            return
        alt = str(d.get("alt") or "")
        self.out.append('<img src="%s" alt="%s" loading="lazy" decoding="async"%s>'
                        % (htmlmod.escape(url, quote=True),
                           htmlmod.escape(alt, quote=True),
                           self._open_attrs("img", d)))

    # ---- SVG ----
    def _svg_start(self, tag, d, selfclosing):
        if tag not in _SVG_ELEMENTS:
            return
        if tag == "image":
            href = d.get("xlink:href") or d.get("href") or ""
            url = self.resolver(href) if href else ""
            if not url:
                return
            attrs = self._svg_attrs("image", d)
            self.out.append('<image href="%s"%s/>' % (htmlmod.escape(url, quote=True), attrs))
            return
        if tag == "use":
            href = str(d.get("xlink:href") or d.get("href") or "").strip()
            if not (href.startswith("#") and _SAFE_FRAGMENT_RE.match(href[1:])):
                return
        canon = _SVG_TAG_CANON.get(tag, tag)
        attrs = self._svg_attrs(tag, d)
        if tag != "svg":
            href = str(d.get("xlink:href") or d.get("href") or "").strip()
            if tag == "textpath":
                if not href.startswith("#"):
                    return
            elif tag == "use":
                attrs += ' href="%s"' % htmlmod.escape(href, quote=True)
        if selfclosing:
            self.out.append("<%s%s/>" % (canon, attrs))
            return
        self.out.append("<%s%s>" % (canon, attrs))
        if tag == "svg":
            self.svg_depth += 1
        self._stack.append(tag)

    # ---- MathML ----
    def _math_start(self, tag, d, selfclosing):
        if tag not in _MATH_ELEMENTS:
            return
        attrs = self._math_attrs(d)
        if selfclosing:
            self.out.append("<%s%s/>" % (tag, attrs))
            return
        self.out.append("<%s%s>" % (tag, attrs))
        if tag == "math":
            self.math_depth += 1
        self._stack.append(tag)

    # ---- 分派 ----
    def _start(self, tag, attrs, selfclosing):
        tag = (tag or "").lower()
        if tag in self.SKIP:
            if not selfclosing:
                self.skip += 1
            return
        if self.skip:
            return
        d = {}
        for k, v in (attrs or []):
            d[(k or "").lower()] = v
        if tag == "svg" or self.svg_depth:
            self._svg_start(tag, d, selfclosing)
            return
        if tag == "math" or self.math_depth:
            self._math_start(tag, d, selfclosing)
            return
        if tag == "image":  # SVG 图片（非 svg 上下文时的兼容写法）
            href = d.get("xlink:href") or d.get("href") or d.get("src")
            if href:
                self._emit_img(href, d)
            return
        if tag == "img":
            src = d.get("src") or d.get("data-src") or ""
            if src:
                self._emit_img(src, d)
            return
        if tag == "a":
            if selfclosing:
                return
            self._handle_anchor(d)
            return
        if tag in self.ALLOWED:
            self.out.append("<" + tag + self._open_attrs(tag, d) + ">")
            if tag not in self.VOID:
                if selfclosing:
                    self.out.append("</" + tag + ">")
                else:
                    self._stack.append(tag)

    def _handle_anchor(self, d):
        href = str(d.get("href") or "").strip()
        if not href:
            # 无链接目标：退化为普通 span，不保留任何 href
            self.out.append("<span%s>" % self._open_attrs("span", d))
            self._stack.append("span")
            return
        if is_blocked_resource(href):
            # 外链/脚本/协议相对：不可点击 span，不输出外部 href
            self.out.append('<span class="epub-link-blocked">')
            self._stack.append("span")
            return
        # 包内链接：#anchor 或相对 .xhtml/.html；原相对路径放进 data-epub-href，前端走 resolve-link
        clean = urllib.parse.unquote(href, errors="ignore")
        clean = re.sub(r"\s+", "", clean).replace("\\", "/")
        dd = dict(d)
        orig_cls = self._safe_class(dd.pop("class", ""))
        cls = "epub-link" + ((" " + orig_cls) if orig_cls else "")
        self.out.append('<a class="%s" data-epub-href="%s" href="#"%s>'
                        % (htmlmod.escape(cls, quote=True),
                           htmlmod.escape(clean, quote=True),
                           self._open_attrs("a", dd)))
        self._stack.append("a")

    def handle_starttag(self, tag, attrs):
        self._start(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        # 自闭合标签：不压栈（a/span 即使写成 /> 也不产生待闭合标签）
        self._start(tag, attrs, True)

    def handle_endtag(self, tag):
        tag = (tag or "").lower()
        if tag in self.SKIP:
            if self.skip:
                self.skip -= 1
            return
        if self.skip:
            return
        if self.svg_depth:
            if tag in _SVG_ELEMENTS and tag != "image":
                if tag in self._stack:
                    while self._stack and self._stack[-1] != tag:
                        self._stack.pop()
                    self._stack.pop()
                    if tag == "svg" and self.svg_depth:
                        self.svg_depth -= 1
                    self.out.append("</%s>" % _SVG_TAG_CANON.get(tag, tag))
            return
        if self.math_depth:
            if tag in _MATH_ELEMENTS:
                if tag in self._stack:
                    while self._stack and self._stack[-1] != tag:
                        self._stack.pop()
                    self._stack.pop()
                    if tag == "math" and self.math_depth:
                        self.math_depth -= 1
                    self.out.append("</%s>" % tag)
            return
        if tag == "a":
            if self._stack and self._stack[-1] == "a":
                self._stack.pop()
                self.out.append("</a>")
                return
            if self._stack and self._stack[-1] == "span":
                # 外链被退化为不可点击 span，源里的 </a> 负责闭合这个 span
                self._stack.pop()
                self.out.append("</span>")
            return
        if tag == "span":
            if self._stack and self._stack[-1] == "span":
                self._stack.pop()
                self.out.append("</span>")
            return
        if tag in self.ALLOWED and tag not in self.VOID:
            if self._stack and self._stack[-1] == tag:
                self._stack.pop()
            self.out.append("</" + tag + ">")

    def handle_data(self, data):
        if not self.skip and data:
            self.out.append(htmlmod.escape(data, quote=False))
