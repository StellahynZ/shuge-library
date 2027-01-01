# -*- coding: utf-8 -*-
"""星流书阁 · 批注 / 书摘导出增强（shuge_exports，第 4 波后端）。

在现有 ``/api/annotations/export`` 之外提供跨书、可按书 / 系列 / 标签过滤的
书摘导出：

  - GET /api/export/notes            附件下载（md / html）
  - GET /api/export/notes/preview     JSON 预览（便于前端 / 回归测试）

约束：
  - 仅标准库；零外联、零遥测；HTML 独立内联样式，无外链 / 无 CDN / 无脚本；
  - 所有用户文本在 HTML 中转义；Markdown 保留结构并做基础转义；
  - 按 ``handler.uid`` 过滤；未登录由主路由拦截；访客只读可用；
  - ``raw=1`` 为预留参数：本波默认输出原文；第 6 波屏蔽词净化将接入
    ``_render_note_item`` 这一集中拼装点，请勿在别处重复拼装批注文本。
"""
import html as htmlmod
import json
import time
import urllib.parse

CORE = None

_EXPORT_ERRORS = [
    ("SH-EXPORT-001", 400, "导出格式不支持（仅 md / html）", "导出格式不支持，仅支持 md / html"),
]

FORMATS = ("md", "html")
MAX_PREVIEW_LIMIT = 200
MAX_NAME_LEN = 80

# 颜色中文名（与 server.ANN_COLOR_NAMES 对齐；CORE 未注入时兜底）
_FALLBACK_COLORS = {"yellow": "黄", "green": "绿", "blue": "蓝", "pink": "粉",
                     "purple": "紫", "underline": "下划线"}


def core_init(core):
    global CORE
    CORE = core
    _register_errors()


def _register_errors():
    try:
        err_mod = getattr(CORE, "ERR", None)
        if err_mod is None:
            return
        existing = set(getattr(err_mod, "_BY_CODE", {}))
        for code, http, dev, msg in _EXPORT_ERRORS:
            if code in existing:
                continue
            err_mod.C.append({"code": code, "http": http, "dev": dev, "message": msg,
                               "action": "", "retryable": False, "log": False})
        err_mod._BY_CODE = {x["code"]: x for x in err_mod.C}
    except Exception:
        pass


def _colors():
    tpl = getattr(CORE, "ANN_COLOR_NAMES", None)
    return dict(_FALLBACK_COLORS) if not isinstance(tpl, dict) else dict(tpl)


def _chapter_label(row):
    """章节显示名：优先保存的章节标题，旧数据回退「第 N 章」。与现有导出口径一致。"""
    t = str((row or {}).get("chapter_title") or "").strip()
    if t:
        return t[:120]
    try:
        return "第 %d 章" % (int((row or {}).get("chapter") or 0) + 1)
    except Exception:
        return "第 1 章"


def _render_note_item(row, book=None, uid=None, filter_mode="purified"):
    """集中拼装单条批注的展示字段（第6波：读时净化，filter=raw 输出原文）。"""
    book = book or {}
    color = row.get("color") or "yellow"
    cname = _colors().get(color, color)
    ts = row.get("updated") or row.get("created") or 0
    try:
        time_str = time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else ""
    except Exception:
        time_str = ""
    bid = row.get("book_id") or book.get("id") or ""
    title = book.get("title") or book.get("name") or ""
    author = book.get("author") or ""
    chapter_label = _chapter_label(row)
    quote = str(row.get("quote") or "")
    note = str(row.get("note") or "")
    if uid is not None and filter_mode != "raw":
        title = _pf(uid, bid, title, "title", filter_mode)
        author = _pf(uid, bid, author, "title", filter_mode)
        chapter_label = _pf(uid, bid, chapter_label, "toc", filter_mode)
        quote = _pf(uid, bid, quote, "body", filter_mode)
        note = _pf(uid, bid, note, "body", filter_mode)
    return {
        "book_id": bid,
        "title": title,
        "author": author,
        "series": book.get("series") or "",
        "chapter_label": chapter_label,
        "color_name": cname,
        "quote": quote,
        "note": note,
        "pct": round(float(row.get("pct") or 0), 1),
        "time_str": time_str,
    }


# --------------------------------------------------------------------------
# 数据查询
# --------------------------------------------------------------------------
def _state_tag_book_ids(uid, tag):
    """当前用户带指定标签（user_book_state.tags JSON 数组）的书编号集合。"""
    if not tag:
        return None
    conn = CORE.db()
    try:
        rows = conn.execute(
            "SELECT book_id, tags FROM user_book_state WHERE user_id=?", (uid,)).fetchall()
    finally:
        conn.close()
    out = set()
    for r in rows:
        try:
            tags = json.loads(r["tags"] or "[]")
        except Exception:
            tags = []
        if isinstance(tags, list) and tag in [str(x) for x in tags]:
            out.add(r["book_id"])
    return out


def _query_notes(uid, filters):
    """按过滤条件查询批注，返回 sections: [{book_id, title, author, series, rows:[row]}]。"""
    where = ["a.user_id=?"]
    args = [uid]
    if filters.get("book_id"):
        where.append("a.book_id=?")
        args.append(filters["book_id"])
    if filters.get("series"):
        where.append("COALESCE(b.series,'')=?")
        args.append(filters["series"])
    if filters.get("tag"):
        tagged = _state_tag_book_ids(uid, filters["tag"])
        if not tagged:
            return []
        where.append("a.book_id IN (%s)" % ",".join("?" for _ in tagged))
        args.extend(sorted(tagged))

    conn = CORE.db()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT a.id, a.book_id, a.chapter, a.chapter_title, a.quote, a.note, "
            "a.color, a.pct, a.created, a.updated, "
            "COALESCE(NULLIF(b.title,''), b.name, '未命名') AS book_title, "
            "COALESCE(b.author,'') AS book_author, COALESCE(b.series,'') AS book_series "
            "FROM annotations a LEFT JOIN books b ON b.id=a.book_id "
            "WHERE " + " AND ".join(where) +
            " ORDER BY b.title, a.chapter, a.created", tuple(args)).fetchall()]
    finally:
        conn.close()

    sections = {}
    for r in rows:
        bid = r["book_id"]
        sec = sections.setdefault(bid, {
            "book_id": bid,
            "title": r.get("book_title") or "未命名",
            "author": r.get("book_author") or "",
            "series": r.get("book_series") or "",
            "rows": [],
        })
        sec["rows"].append(r)
    return list(sections.values())


# --------------------------------------------------------------------------
# 导出渲染
# --------------------------------------------------------------------------
def _md_escape(text):
    """Markdown 基础转义：去控制字符，规避行首标记打断结构。"""
    t = str(text or "").replace("\r", " ").replace("\n", " ").strip()
    t = t.replace("|", "\\|")
    return t


def _build_md(sections, title, filters, uid=None):
    lines = ["# %s" % title, ""]
    lines.append("导出时间：%s" % time.strftime("%Y-%m-%d %H:%M"))
    flt = []
    if filters.get("book_id"):
        flt.append("书籍：%s" % filters["book_id"])
    if filters.get("series"):
        flt.append("系列：%s" % filters["series"])
    if filters.get("tag"):
        flt.append("标签：%s" % filters["tag"])
    if flt:
        lines.append("筛选：" + "；".join(flt))
    if (filters.get("filter") or "purified") == "purified":
        lines.append("版本：净化版（仅导出时净化，原书未改动；可用 filter=raw 导出原文）")
    lines.append("")

    if not sections:
        lines.append("（暂无批注）")
        return "\n".join(lines)

    for sec in sections:
        head = "## 《%s》" % _md_escape(sec["title"])
        if sec["author"]:
            head += "  作者：%s" % _md_escape(sec["author"])
        lines.append(head)
        if sec["series"]:
            lines.append("系列：%s" % _md_escape(sec["series"]))
        lines.append("")
        for r in sec["rows"]:
            item = _render_note_item(r, sec, uid=uid, filter_mode=filters.get("filter") or "purified")
            meta = []
            meta.append("进度 %.0f%%" % item["pct"])
            if item["time_str"]:
                meta.append(item["time_str"])
            lines.append("- [%s] %s" % (item["color_name"], _md_escape(item["quote"])))
            if item["note"]:
                lines.append("  - 想法：%s" % _md_escape(item["note"]))
            lines.append("  - %s" % " · ".join(meta))
            lines.append("")
    return "\n".join(lines)


_HTML_CSS = (
    "*{box-sizing:border-box}body{margin:0;background:#f3ede0;color:#2c251c;"
    "font-family:'Songti SC','Noto Serif SC',Georgia,serif;line-height:1.85}"
    ".page{max-width:820px;margin:0 auto;padding:42px 26px 70px}"
    "header{border-bottom:2px solid #b08a4f;padding-bottom:18px;margin-bottom:26px}"
    "header h1{margin:0 0 6px;font-size:26px;letter-spacing:.04em;font-weight:700}"
    "header .sub{font-size:12.5px;color:#7c6a52;font-family:sans-serif}"
    "section.book{margin:0 0 38px}h2{font-size:19px;margin:26px 0 2px;font-weight:700}"
    ".author{font-size:12.5px;color:#7c6a52;margin-bottom:14px;font-family:sans-serif}"
    ".series{font-size:12px;color:#8b7659;margin-bottom:10px;font-family:sans-serif}"
    ".ch{font-size:12px;color:#8b7659;letter-spacing:.12em;margin:18px 0 8px;font-family:sans-serif}"
    ".card{background:#fffdf8;border:1px solid #e5dccb;border-left:4px solid #e1b64a;"
    "border-radius:6px;padding:14px 18px;margin:0 0 12px;break-inside:avoid}"
    ".quote{font-size:15.5px;white-space:pre-wrap;word-break:break-word}"
    ".note{margin-top:10px;font-size:14px;background:#f7f1e3;border-radius:5px;"
    "padding:9px 12px;color:#4a3c2b;font-family:system-ui,sans-serif;line-height:1.75;word-break:break-word}"
    ".note .tag{display:inline-block;font-size:11px;background:#b08a4f;color:#fff;"
    "border-radius:3px;padding:0 6px;margin-right:7px;vertical-align:1px}"
    ".meta{margin-top:9px;font-size:11px;color:#9a8870;font-family:sans-serif}"
    ".empty{color:#8b7659;font-size:14px;padding:30px 0;text-align:center;font-family:sans-serif}"
)


def _build_html(sections, title, filters, uid=None):
    e = htmlmod.escape
    sub_parts = ["导出时间：%s" % time.strftime("%Y-%m-%d %H:%M")]
    if filters.get("series"):
        sub_parts.append("系列：%s" % e(filters["series"]))
    if filters.get("tag"):
        sub_parts.append("标签：%s" % e(filters["tag"]))
    if (filters.get("filter") or "purified") == "purified":
        sub_parts.append("净化版（仅导出时净化，原书未改动）")

    body = []
    if not sections:
        body.append('<div class="empty">暂无批注。在阅读器里选中文字，就能高亮、下划线和写想法。</div>')
    for sec in sections:
        head = '<h2>《%s》</h2>' % e(sec["title"])
        if sec["author"]:
            head += '<div class="author">%s</div>' % e(sec["author"])
        if sec["series"]:
            head += '<div class="series">系列：%s</div>' % e(sec["series"])
        body.append('<section class="book">%s' % head)
        cur_ch = object()
        for r in sec["rows"]:
            item = _render_note_item(r, sec, uid=uid, filter_mode=filters.get("filter") or "purified")
            if item["chapter_label"] != cur_ch:
                cur_ch = item["chapter_label"]
                body.append('<div class="ch">%s</div>' % e(item["chapter_label"]))
            card = '<div class="quote">%s</div>' % e(item["quote"])
            if item["note"]:
                card += '<div class="note"><span class="tag">想法</span>%s</div>' % e(item["note"]).replace("\n", "<br>")
            meta = ["%s" % e(item["color_name"]), "进度 %.0f%%" % item["pct"]]
            if item["time_str"]:
                meta.append(e(item["time_str"]))
            card += '<div class="meta">%s</div>' % " · ".join(meta)
            body.append('<article class="card">%s</article>' % card)
        body.append("</section>")

    return (
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>%s · 星流书阁书摘</title><style>%s</style></head><body><div class=\"page\">"
        "<header><h1>%s</h1><div class=\"sub\">%s</div></header>%s"
        "</div></body></html>"
        % (e(title), _HTML_CSS, e(title), e("；".join(sub_parts)), "".join(body))
    )


# --------------------------------------------------------------------------
# 文件名 / 响应头
# --------------------------------------------------------------------------
def _safe_name(name):
    safe = "".join(ch for ch in str(name or "") if ord(ch) >= 32 and ch != "\x7f")
    safe = safe[:MAX_NAME_LEN].strip()
    ascii_fb = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in safe) or "book"
    return safe, ascii_fb


def _disposition(fname):
    safe, ascii_fb = _safe_name(fname)
    return "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (
        ascii_fb, urllib.parse.quote(safe, safe=""))


def _filter_label(filters, sections):
    if filters.get("book_id"):
        for sec in sections:
            if sec["book_id"] == filters["book_id"]:
                return sec["title"]
        return filters["book_id"]
    if filters.get("series"):
        return filters["series"]
    if filters.get("tag"):
        return "标签-" + filters["tag"]
    return "全部"


# --------------------------------------------------------------------------
# 接口处理
# --------------------------------------------------------------------------
def _parse_filters(qs):
    def one(k):
        return (qs.get(k, [""])[0] or "").strip()
    raw = one("raw").lower() in ("1", "true", "yes")
    fmode = one("filter").lower()
    if fmode not in ("raw", "purified"):
        fmode = "raw" if raw else "purified"
    return {
        "book_id": one("book_id"),
        "series": one("series"),
        "tag": one("tag"),
        "filter": fmode,
    }


def _pf(uid, book_id, text, target="body", mode="purified"):
    """第6波：读时净化（raw 原样返回；引擎缺失/关闭回退原文）。"""
    t = "" if text is None else str(text)
    if mode == "raw" or not t:
        return t
    try:
        import shuge_purify as PURIFY
        cfg = PURIFY.load_config(uid)
        if not cfg.get("enabled"):
            return t
        ctx = PURIFY.build_ctx(uid, book_id, cfg=cfg)
        if not ctx.get("rules"):
            return t
        return PURIFY.purify_text(t, ctx, target=target).get("text", t)
    except Exception:
        return t



def _purify_sections(uid, sections, filter_mode):
    if filter_mode == "raw":
        return sections
    out = []
    for sec in sections:
        s2 = dict(sec)
        bid = s2.get("book_id")
        s2["title"] = _pf(uid, bid, s2.get("title") or "", "title", filter_mode)
        s2["author"] = _pf(uid, bid, s2.get("author") or "", "title", filter_mode)
        s2["series"] = _pf(uid, bid, s2.get("series") or "", "title", filter_mode)
        out.append(s2)
    return out

def _handle_notes(handler, qs):
    fmt = (qs.get("format", ["md"])[0] or "md").strip().lower()
    if fmt not in FORMATS:
        handler.send_json({"error": "导出格式不支持，仅支持 md / html",
                           "message": "导出格式不支持，仅支持 md / html",
                           "code": "SH-EXPORT-001"}, 400)
        return True
    filters = _parse_filters(qs)
    sections = _purify_sections(handler.uid, _query_notes(handler.uid, filters), filters.get("filter") or "purified")
    label = _filter_label(filters, sections)
    title = "书摘 · %s" % label

    if fmt == "html":
        body = _build_html(sections, title, filters, uid=handler.uid)
        ctype = "text/html; charset=utf-8"
        fname = "书摘-%s.html" % label
    else:
        body = _build_md(sections, title, filters, uid=handler.uid)
        ctype = "text/markdown; charset=utf-8"
        fname = "书摘-%s.md" % label

    data = ("\ufeff" + body).encode("utf-8") if fmt == "md" else body.encode("utf-8")
    handler.send_bytes(data, ctype, extra_headers={"Content-Disposition": _disposition(fname)})
    return True


def _handle_preview(handler, qs):
    fmt = (qs.get("format", ["md"])[0] or "md").strip().lower()
    if fmt not in FORMATS:
        handler.send_json({"error": "导出格式不支持，仅支持 md / html",
                           "message": "导出格式不支持，仅支持 md / html",
                           "code": "SH-EXPORT-001"}, 400)
        return True
    try:
        limit = int(qs.get("limit", ["5"])[0] or 5)
    except (TypeError, ValueError):
        limit = 5
    limit = max(1, min(MAX_PREVIEW_LIMIT, limit))

    filters = _parse_filters(qs)
    sections = _purify_sections(handler.uid, _query_notes(handler.uid, filters), filters.get("filter") or "purified")
    items = []
    books = []
    for sec in sections:
        books.append({"book_id": sec["book_id"], "title": sec["title"],
                      "author": sec["author"], "series": sec["series"],
                      "count": len(sec["rows"])})
        for r in sec["rows"]:
            item = _render_note_item(r, sec, uid=handler.uid, filter_mode=filters.get("filter") or "purified")
            items.append({
                "book_id": item["book_id"],
                "title": item["title"],
                "chapter_label": item["chapter_label"],
                "quote": item["quote"],
                "note": item["note"],
            })
    items = items[:limit]
    handler.send_json({"ok": True, "total": sum(b["count"] for b in books),
                       "books": books, "items": items})
    return True


def handle(handler, method, path, qs, body):
    """已登录请求分发；仅承接 /api/export/notes* 路径，其余返回 False。"""
    if not isinstance(path, str) or not path.startswith("/api/export/notes"):
        return False
    if method != "GET":
        return False
    if path == "/api/export/notes/preview":
        return _handle_preview(handler, qs)
    if path == "/api/export/notes":
        return _handle_notes(handler, qs)
    return False
