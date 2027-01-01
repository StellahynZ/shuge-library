# -*- coding: utf-8 -*-
"""星流书阁 · P1 文字版书库总览（`/api/overview/**`）。

把书库里“文字版”书籍（EPUB / TXT / 各类可提取正文的文本文档格式）汇总成一张
可筛选、可搜索、可预览的总览表：元数据、提取状态、章节数 / 字数、正文预览与搜索。

设计约束（对应施工契约第 0、3 节）：
- 零外联：只用标准库，不引入任何网络客户端；不写死本机路径，数据落在 CORE.DATA_DIR。
- 大书库不卡死：分页 + 内存/磁盘缓存 + 单请求即时计算上限（默认 60 本），其余标 pending。
- 错误全部中文人话 + 错误码（复用 shuge_errors 目录已登记条目），不泄露堆栈 / 绝对路径。
- 复用 server 既有解析：CORE.book_text_get / CORE.txt_analyze / CORE.EpubBook /
  CORE.FORMATS / CORE.OPS，不重写解析逻辑。
"""
import html as htmlmod
import json
import os
import re
import threading
import time

CORE = None

# ---- 常量 ------------------------------------------------------------------
CACHE_FILE = "overview_cache.json"
MAX_TEXT_CHARS = 32 * 1024 * 1024        # 单本统计读到文本后的截断上限（32MB）
MAX_COMPUTE_PER_REQ = 30                # 单请求最多即时计算的未缓存本数（首屏不长时间阻塞）
MAX_SCAN_BOOKS = 300                    # 搜索单次最多扫描本数
MAX_HITS_PER_BOOK = 5                   # 每本书最多返回命中条数
MAX_SEARCH_LIMIT = 100                  # 搜索总条数上限
PREVIEW_PREVIEW_CHARS = 1200            # 详情接口预览截断字数
PREVIEW_LIMIT_MAX = 8000                 # 预览单次取文上限
MAX_CHAPTER_DETAIL = 2000               # 章节明细缓存条数上限
MAX_CACHE_BOOKS = 500                   # 总览缓存最多保留 500 本，防止大书库把缓存文件撑大

# 文字版扩展名集合（core_init 后填充）
TEXT_EXTS = set()

_cache = {}          # book_id -> 缓存条目
_lock = threading.Lock()
_loaded = False


# ---- 基础工具 ---------------------------------------------------------------
def _g(qs, k, d=""):
    try:
        return (qs.get(k, [d])[0] or d)
    except Exception:
        return d


def _safe_int(v, d=0, lo=None, hi=None):
    try:
        if isinstance(v, bool):
            n = d
        elif isinstance(v, int):
            n = v
        elif isinstance(v, float):
            n = int(v)
        else:
            n = int(str(v).strip())
    except Exception:
        return d
    if lo is not None:
        n = max(lo, n)
    if hi is not None:
        n = min(hi, n)
    return n


def _sig(book):
    return "%d:%d" % (int(book.get("mtime") or 0), int(book.get("size") or 0))


def _trim_cache_locked():
    """只保留最近扫描的 500 本；缓存可重建，不进入备份，也不无限膨胀。"""
    if len(_cache) <= MAX_CACHE_BOOKS:
        return
    items = sorted(_cache.items(), key=lambda kv: float((kv[1] or {}).get("scanned_at") or 0))
    for k, _v in items[:max(0, len(_cache) - MAX_CACHE_BOOKS)]:
        _cache.pop(k, None)


def _friendly_err(e):
    """把异常文案整理成可展示的短中文说明，剔除本机路径与过长堆栈。"""
    msg = str(e) or ""
    lib = CORE.LIB_DIR if CORE is not None else ""
    if lib:
        msg = msg.replace(lib, "")
    msg = re.sub(r"/[^\s/]+", "", msg).strip() if msg.startswith("/") else msg.strip()
    if len(msg) > 120:
        msg = msg[-120:]
    if not msg:
        msg = "解析时遇到未知错误"
    return msg


# ---- 缓存读写 ---------------------------------------------------------------
def _cache_path():
    return os.path.join(CORE.DATA_DIR, CACHE_FILE)


def _load():
    global _loaded
    if _loaded:
        return
    with _lock:
        if _loaded:
            return
        try:
            p = _cache_path()
            if os.path.isfile(p):
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    for k, v in data.items():
                        if isinstance(v, dict):
                            _cache[str(k)] = v
                    _trim_cache_locked()
        except Exception:
            _cache.clear()
        _loaded = True


def _save():
    """原子替换写盘：临时文件 + os.replace；并发写由锁保护。"""
    try:
        os.makedirs(CORE.DATA_DIR, exist_ok=True)
        p = _cache_path()
        tmp = p + ".tmp"
        with _lock:
            _trim_cache_locked()
            data = dict(_cache)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception:
        pass


# ---- 书籍枚举 ---------------------------------------------------------------
def _all_books(uid):
    conn = CORE.db()
    try:
        rows = conn.execute(
            CORE.BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0 AND b.kind='book'",
            (uid,)).fetchall()
    finally:
        conn.close()
    return [CORE.row_to_book(r) for r in rows]


def _get_book(uid, bid):
    conn = CORE.db()
    try:
        return CORE.get_book(conn, bid, uid)
    finally:
        conn.close()


# ---- 正文提取（复用既有解析） ----------------------------------------------
def _strip_html(html):
    html = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", html, flags=re.S | re.I)
    html = re.sub(r"<br\s*/?>", "\n", html, flags=re.I)
    html = re.sub(r"</(p|div|h[1-6]|li|blockquote|tr)>", "\n", html, flags=re.I)
    txt = re.sub(r"<[^>]+>", "", html)
    txt = htmlmod.unescape(txt)
    txt = re.sub(r"[ \t\u00a0]+", " ", txt)
    txt = re.sub(r"\n\s*\n+", "\n", txt).strip()
    return txt


def _extract(book):
    """提取单本书正文。

    返回 {"text", "chapters": [(pos, title), ...], "enc", "engine"}；
    失败抛出异常（异常文案为中文人话）。
    """
    ext = (book.get("ext") or "").lower()
    path = os.path.join(CORE.LIB_DIR, book.get("relpath") or "")
    if ext == "epub":
        eb = CORE.EpubBook(path)
        try:
            spine = list(eb.spine_paths)
            tmap = {}
            try:
                tmap = {c["i"]: c["t"] for c in eb.chapters()}
            except Exception:
                tmap = {}
            parts = []
            titles = []
            for i in range(len(spine)):
                try:
                    h = eb.chapter_html(i, "_")
                except Exception:
                    h = ""
                txt = _strip_html(h)
                if txt:
                    parts.append(txt)
                    titles.append(tmap.get(i, "") or ("第 %d 节" % (i + 1)))
            text = "\n\n".join(parts)
            chapters = []
            pos = 0
            for seg, t in zip(parts, titles):
                chapters.append((pos, t))
                pos += len(seg) + 2
            return {"text": text, "chapters": chapters, "enc": "utf-8", "engine": "epub"}
        finally:
            eb.close()
    item = CORE.book_text_get(book["id"], path, ext=ext)
    text = item.get("text") or ""
    chapters = item.get("chapters") or []
    return {"text": text, "chapters": chapters,
            "enc": item.get("enc") or "utf-8", "engine": "内置"}


# ---- 单本统计 ---------------------------------------------------------------
def _pending_entry(book):
    return {
        "sig": _sig(book), "ext": (book.get("ext") or "").lower(),
        "chars": 0, "wc": 0, "chapters": 0, "enc": "", "engine": "",
        "status": "pending", "note": "尚未统计，下次打开或手动刷新后生成",
        "preview": "", "chapter_titles": [], "chapters_detail": [],
        "scanned_at": 0,
    }


def _compute(book):
    """统计单本书并生成缓存条目；任何异常都收敛为中文 note，绝不抛 500。"""
    ext = (book.get("ext") or "").lower()
    entry = {
        "sig": _sig(book), "ext": ext, "chars": 0, "wc": 0, "chapters": 0,
        "enc": "", "engine": "", "status": "pending", "note": "",
        "preview": "", "chapter_titles": [], "chapters_detail": [],
        "scanned_at": time.time(),
    }
    if ext not in TEXT_EXTS:
        entry["status"] = "unsupported"
        entry["note"] = "非文字版书籍（漫画 / 压缩包 / PDF 等），不纳入文字总览"
        return entry
    drm = CORE._book_drm(book)
    if drm:
        entry["status"] = "failed"
        entry["note"] = "书籍受加密保护（DRM），本程序不破解加密，无法读取正文"
        return entry
    if book.get("broken"):
        entry["status"] = "failed"
        entry["note"] = "文件损坏或无法打开，可尝试重新导入"
        return entry
    try:
        res = _extract(book)
        text = (res["text"] or "")[:MAX_TEXT_CHARS]
        chapters = res["chapters"] or []
        if not text.strip():
            entry["status"] = "empty"
            entry["note"] = "正文为空：可能是扫描版图片书、空文档，或编码无法识别"
            return entry
        entry["status"] = "ok"
        entry["chars"] = len(text)
        entry["wc"] = len(text)
        entry["enc"] = res["enc"]
        entry["engine"] = res["engine"]
        detail = []
        n = len(chapters)
        for i, (pos, title) in enumerate(chapters):
            end = chapters[i + 1][0] if i + 1 < n else len(text)
            seg = text[pos:end] if 0 <= pos <= len(text) else ""
            detail.append({"index": i, "title": (title or "").strip()[:90],
                           "chars": len(seg.strip())})
        entry["chapters"] = min(len(detail), MAX_CHAPTER_DETAIL)
        entry["chapter_titles"] = [d["title"] for d in detail][:200]
        entry["chapters_detail"] = detail[:MAX_CHAPTER_DETAIL]
        entry["preview"] = text[:PREVIEW_PREVIEW_CHARS]
        return entry
    except Exception as e:
        entry["status"] = "failed"
        entry["note"] = "正文提取失败：%s" % _friendly_err(e)
        return entry


def _ensure(book, budget):
    """返回缓存条目；缓存命中直接用，未命中且预算耗尽则返回 pending 占位。

    budget: list[int] 或 None；None 表示单本直达，不受预算限制。
    """
    bid = book["id"]
    with _lock:
        e = _cache.get(bid)
        if e and e.get("sig") == _sig(book):
            return e
    ext = (book.get("ext") or "").lower()
    if ext not in TEXT_EXTS:
        e = _compute(book)
        with _lock:
            _cache[bid] = e
            _trim_cache_locked()
        return e
    if budget is not None and budget[0] <= 0:
        return _pending_entry(book)
    if budget is not None:
        budget[0] -= 1
    e = _compute(book)
    with _lock:
        _cache[bid] = e
        _trim_cache_locked()
    return e


# ---- 汇总 -------------------------------------------------------------------
def _build_summary(books, entries):
    by_ext = {}
    buckets = {"ok": 0, "empty": 0, "failed": 0, "pending": 0, "unsupported": 0}
    total_chars = 0
    total_chapters = 0
    for b in books:
        ext = (b.get("ext") or "").lower() or "?"
        by_ext[ext] = by_ext.get(ext, 0) + 1
        e = entries.get(b["id"]) or {}
        st = e.get("status") or "pending"
        buckets[st] = buckets.get(st, 0) + 1
        if st == "ok":
            total_chars += int(e.get("chars") or 0)
            total_chapters += int(e.get("chapters") or 0)
    return {
        "total": len(books),
        "by_ext": by_ext,
        "extract": buckets,
        "total_chars": total_chars,
        "total_chapters": total_chapters,
        "generated_at": time.time(),
    }



# 第6波：总览预览/搜索/列表读时净化（不污染原文缓存；引擎缺失或关闭时原样返回）。
def _purify_display(uid, book_id, text, target="body"):
    try:
        import shuge_purify as PURIFY
        if not text:
            return "", None
        cfg = PURIFY.load_config(uid)
        if not cfg.get("enabled"):
            return text, None
        ctx = PURIFY.build_ctx(uid, book_id, cfg=cfg)
        if not ctx.get("rules"):
            return text, None
        res = PURIFY.purify_text(text, ctx, target=target)
        return res.get("text", text), (res.get("rules_hash") or ctx.get("hash"))
    except Exception:
        return text, None

def _item(book, e, uid=None):
    title = book.get("title") or ""
    author = book.get("author") or ""
    preview = e.get("preview") or ""
    fh = None
    if uid is not None:
        title, fh = _purify_display(uid, book.get("id"), title, "title")
        author, _ = _purify_display(uid, book.get("id"), author, "title")
        preview, _ = _purify_display(uid, book.get("id"), preview, "body")
    item = {
        "id": book["id"],
        "title": title,
        "author": author,
        "series": book.get("series") or "",
        "ext": (book.get("ext") or "").lower(),
        "size": int(book.get("size") or 0),
        "chars": int(e.get("chars") or 0),
        "wc": int(e.get("wc") or 0),
        "chapters": int(e.get("chapters") or 0),
        "status": e.get("status") or "pending",
        "note": e.get("note") or "",
        "encoding": e.get("enc") or "",
        "engine": e.get("engine") or "",
        "preview": preview,
        "updated": book.get("added") or book.get("mtime") or 0,
    }
    if fh:
        item["filter"] = {"applied": True, "rules_hash": fh}
    return item


# ---- HTTP 响应 --------------------------------------------------------------
def _err(handler, code, message, http=400):
    # 错误码复用 shuge_errors 目录已登记条目（未登记码会被 send_json 回退成 500）；
    # error + message 同时带上，自定义中文人话才能被保留。
    handler.send_json({"error": message, "message": message, "code": code}, http)
    return True


# ---- 接口处理 ---------------------------------------------------------------
def _h_summary(handler):
    books = _all_books(handler.uid)
    budget = [MAX_COMPUTE_PER_REQ]
    entries = {}
    for b in books:
        entries[b["id"]] = _ensure(b, budget)
    _save()
    handler.send_json(_build_summary(books, entries), 200)
    return True


def _h_books(handler, qs):
    q = _g(qs, "q").lower()
    fstatus = _g(qs, "status")
    fext = _g(qs, "ext").lower()
    sort = _g(qs, "sort", "chars")
    page = _safe_int(_g(qs, "page", "1"), 1, 1, 10 ** 9)
    page_size = _safe_int(_g(qs, "page_size", "50"), 50, 1, 200)

    books = _all_books(handler.uid)
    budget = [MAX_COMPUTE_PER_REQ]
    entries = {}
    # 先用缓存/占位填满，只对关键词与格式命中的候选书做即时统计；
    # 避免搜索一本书时把整库未缓存的书都解析一遍。
    for b in books:
        bid = b["id"]
        with _lock:
            e = _cache.get(bid)
            e = e if (e and e.get("sig") == _sig(b)) else None
        entries[bid] = e if e else _pending_entry(b)
    candidates = []
    for b in books:
        if q:
            hay = " ".join([b.get("title") or "", b.get("author") or "",
                            b.get("series") or "", b.get("name") or ""]).lower()
            if q not in hay:
                continue
        if fext and (b.get("ext") or "").lower() != fext:
            continue
        candidates.append(b)
    for b in candidates:
        entries[b["id"]] = _ensure(b, budget)
    _save()

    matched = []
    for b in books:
        if q:
            hay = " ".join([b.get("title") or "", b.get("author") or "",
                            b.get("series") or "", b.get("name") or ""]).lower()
            if q not in hay:
                continue
        if fext and (b.get("ext") or "").lower() != fext:
            continue
        e = entries[b["id"]]
        if fstatus and e.get("status") != fstatus:
            continue
        matched.append((b, e))

    if sort == "title":
        matched.sort(key=lambda x: (x[0].get("title") or "").lower())
    elif sort == "recent":
        matched.sort(key=lambda x: -(x[0].get("added") or 0))
    else:
        matched.sort(key=lambda x: -int(x[1].get("chars") or 0))

    total = len(matched)
    start = (page - 1) * page_size
    sliced = matched[start:start + page_size]
    payload = {
        "items": [_item(b, e, handler.uid) for b, e in sliced],
        "total": total,
        "page": page,
        "page_size": page_size,
        "summary": _build_summary(books, entries),
    }
    handler.send_json(payload, 200)
    return True


def _h_detail(handler, bid):
    book = _get_book(handler.uid, bid)
    if not book:
        return _err(handler, "SH-BOOK-001", "找不到这本书，可能已被移除或编号有误", 404)
    if (book.get("ext") or "").lower() not in TEXT_EXTS:
        return _err(handler, "SH-BOOK-002", "这不是文字版书籍（漫画 / 压缩包 / PDF 等），没有可预览的正文", 400)
    e = _ensure(book, None)
    _save()

    book_payload = {
        "id": book["id"],
        "title": book.get("title") or "",
        "author": book.get("author") or "",
        "series": book.get("series") or "",
        "ext": (book.get("ext") or "").lower(),
        "size": int(book.get("size") or 0),
        "added": book.get("added") or 0,
        "status": e.get("status") or "pending",
        "chapters": int(e.get("chapters") or 0),
        "wc": int(e.get("wc") or 0),
    }
    extract = {
        "status": e.get("status") or "pending",
        "note": e.get("note") or "",
        "engine": e.get("engine") or "",
        "encoding": e.get("enc") or "",
        "chars": int(e.get("chars") or 0),
        "wc": int(e.get("wc") or 0),
        "chapters": int(e.get("chapters") or 0),
    }
    payload = {
        "book": book_payload,
        "extract": extract,
        "chapters": e.get("chapters_detail") or [],
        "preview": e.get("preview") or "",
        "total_chars": int(e.get("chars") or 0),
    }
    handler.send_json(payload, 200)
    return True


def _h_preview(handler, bid, qs):
    book = _get_book(handler.uid, bid)
    if not book:
        return _err(handler, "SH-BOOK-001", "找不到这本书，可能已被移除或编号有误", 404)
    if (book.get("ext") or "").lower() not in TEXT_EXTS:
        return _err(handler, "SH-BOOK-002", "这不是文字版书籍（漫画 / 压缩包 / PDF 等），没有可预览的正文", 400)
    offset = _safe_int(_g(qs, "offset", "0"), 0, 0, 10 ** 9)
    limit = _safe_int(_g(qs, "limit", "4000"), 4000, 1, PREVIEW_LIMIT_MAX)
    try:
        res = _extract(book)
        text = (res["text"] or "")[:MAX_TEXT_CHARS]
    except Exception as e:
        return _err(handler, "SH-BOOK-003", "正文读取失败：%s" % _friendly_err(e), 400)
    total = len(text)
    if offset > total:
        offset = total
    end = min(total, offset + limit)
    raw_flag = (_g(qs, "raw", "0") or "").strip() in ("1", "true", "yes")
    piece = text[offset:end]
    out = {"text": piece, "offset": offset, "total_chars": total, "has_more": end < total}
    if not raw_flag:
        ptext, fh = _purify_display(handler.uid, bid, piece, "body")
        out["text"] = ptext
        if fh:
            out["filter"] = {"applied": True, "rules_hash": fh}
    handler.send_json(out, 200)
    return True


def _h_search(handler, qs):
    q = _g(qs, "q").strip()
    if not q:
        return _err(handler, "SH-SEARCH-001", "搜索关键词不能为空", 400)
    bid = _g(qs, "bid").strip()
    limit = _safe_int(_g(qs, "limit", "50"), 50, 1, MAX_SEARCH_LIMIT)
    t0 = time.time()

    books = _all_books(handler.uid)
    if bid:
        book = next((x for x in books if x["id"] == bid), None)
        if not book:
            return _err(handler, "SH-BOOK-001", "找不到这本书，可能已被移除或编号有误", 404)
        if (book.get("ext") or "").lower() not in TEXT_EXTS:
            return _err(handler, "SH-BOOK-002", "这不是文字版书籍（漫画 / 压缩包 / PDF 等），没有可搜索的正文", 400)
        candidates = [book]
    else:
        candidates = [b for b in books
                       if (b.get("ext") or "").lower() in TEXT_EXTS][:MAX_SCAN_BOOKS]

    key = q.lower()
    items = []
    total = 0
    for b in candidates:
        if len(items) >= limit:
            break
        try:
            res = _extract(b)
        except Exception:
            continue
        text = res["text"] or ""
        if not text:
            continue
        chapters = res["chapters"] or []
        low = text.lower()
        start = 0
        hits = 0
        while True:
            idx = low.find(key, start)
            if idx < 0:
                break
            total += 1
            if hits < MAX_HITS_PER_BOOK and len(items) < limit:
                ci = 0
                for i, (pos, _title) in enumerate(chapters):
                    if pos <= idx:
                        ci = i
                    else:
                        break
                ctitle = chapters[ci][1] if chapters else ""
                lo = max(0, idx - 40)
                hi = min(len(text), idx + len(q) + 40)
                snippet = re.sub(r"\s+", " ", text[lo:hi]).strip()
                raw_flag = (_g(qs, "raw", "0") or "").strip() in ("1", "true", "yes")
                if not raw_flag:
                    snippet, _ = _purify_display(handler.uid, b["id"], snippet, "body")
                    ctitle, _ = _purify_display(handler.uid, b["id"], ctitle, "toc")
                items.append({
                    "book_id": b["id"],
                    "title": b.get("title") or "",
                    "author": b.get("author") or "",
                    "chapter": ci,
                    "chapter_title": ctitle or "",
                    "offset": idx,
                    "snippet": snippet,
                })
                hits += 1
            start = idx + len(key)
            if hits >= MAX_HITS_PER_BOOK:
                break

    handler.send_json({
        "items": items,
        "total": total,
        "truncated": total > len(items),
        "took_ms": round((time.time() - t0) * 1000, 1),
    }, 200)
    return True


def _h_refresh(handler, body):
    books = _all_books(handler.uid)
    ids = {b["id"] for b in books}
    entries = {}
    # 前端「重算本页」传 ids，只重算当前可见的少量书，避免 2000 本书同步全量解析；
    # 不传 ids 时保留旧接口语义（全量重算，供小书库/回归/管理调用）。
    want = body.get("ids") if isinstance(body, dict) else None
    if isinstance(want, list):
        wanted = {str(x) for x in want if isinstance(x, (str, int))}
        targets = [b for b in books if str(b["id"]) in wanted][:MAX_COMPUTE_PER_REQ]
    else:
        targets = books
    for b in targets:
        entries[b["id"]] = _compute(b)
    with _lock:
        for k in list(_cache.keys()):
            if k not in ids:
                _cache.pop(k, None)
        _cache.update(entries)
    _save()

    conn = CORE.db()
    try:
        CORE.add_oplog(conn, handler.uid, "overview_refresh", "重算书库总览缓存")
        conn.commit()
    except Exception:
        pass
    finally:
        conn.close()

    handler.send_json({"ok": True, "summary": _build_summary(books, entries)}, 200)
    return True


# ---- 模块注册 ---------------------------------------------------------------
def core_init(core):
    global CORE, TEXT_EXTS
    CORE = core
    TEXT_EXTS = {"txt", "epub"} | set(core.FORMATS.TEXT_EXTS)
    _load()


def handle(handler, method, path, qs, body):
    if not isinstance(path, str) or not path.startswith("/api/overview/"):
        return False
    if method == "GET":
        if path == "/api/overview/summary":
            return _h_summary(handler)
        if path == "/api/overview/books":
            return _h_books(handler, qs)
        if path == "/api/overview/search":
            return _h_search(handler, qs)
        m = re.match(r"^/api/overview/book/([0-9a-zA-Z_\-]{1,32})(/preview)?$", path)
        if m:
            bid = m.group(1)
            if m.group(2):
                return _h_preview(handler, bid, qs)
            return _h_detail(handler, bid)
        return False
    if method == "POST":
        if path == "/api/overview/refresh":
            return _h_refresh(handler, body)
        return False
    return False
