# -*- coding: utf-8 -*-
"""星流书阁 P3 · 物理合并（EPUB / TXT / 漫画 CBZ）后端扩展模块。

由 shuge_extapi 在登录后分发到 /api/merge/**：
    POST /api/merge/preview   预览（不落盘，不写任何文件）
    POST /api/merge/execute   校验后生成合并文件并入库
    POST /api/merge/undo      撤销本次产物（校验 sha256 未变后才删除）
    GET  /api/merge/batches   历史批次列表

硬约束（见 p0-p4 契约 第 0 / 1 / 5 / 7 节）：
  - 纯标准库、零外联；数据落 CORE.DATA_DIR，生成物落 CORE.LIB_DIR/_已转换/合集/；
  - 绝不覆盖已有文件，重名自动追加 " (2)"；
  - 合并版正文一律转义，剥除 <script> / 事件处理器，杜绝 EPUB 内脚本注入；
  - 撤销只删本次生成的 book_id（且 books 表 relpath 与记录一致），不碰源书；
  - 并发写 JSON 加模块级锁，写盘用临时文件 + os.replace 原子替换。
"""
import hashlib
import json
import os
import re
import threading
import time
import uuid
import zipfile

import shuge_ops as OPS

CORE = None

_LOCK = threading.Lock()

BATCH_FILE_NAME = "merge_batches.json"
CONVERT_DIR = "_已转换"
MERGE_SUBDIR = "合集"
MERGE_REL_PREFIX = CONVERT_DIR + "/" + MERGE_SUBDIR

MIN_BOOKS = 2
MAX_BOOKS = 200
MAX_INPUT_BYTES = 1500 * 1024 ** 3    # 1.5GB 输入总量
MAX_OUTPUT_BYTES = 1500 * 1024 ** 3   # 1.5GB 输出体积
MAX_PAGES = 20000                     # 漫画合并总页数上限
MAX_PAGE_BYTES = 30 * 1024 ** 2      # 单页图片 30MB 上限
KEEP_BATCHES = 30

# 漫画整本物理合并：默认关闭（已列入停止清单）。现有 CBZ 构建/预览实现保留在代码内，
# 不删除，便于未来重新评估；启用时把开关置 True 即可。
ENABLE_COMIC_MERGE = False
COMIC_DISABLED_MSG = "漫画整本合并暂未开放，目前仅支持 EPUB / TXT 文本合并"

TEXT_EXTS = set()
COMIC_EXTS = set()

_SUPPORTED_FORMATS = ("epub", "txt", "cbz")

# 撤销时清理的阅读痕迹表（与 server.py 既有删书口径一致）
_TRACE_TABLES = (
    "bookmarks", "user_book_state", "annotations", "shelf_members",
    "book_layouts", "book_encoding", "book_rules", "reading_log",
)

_IMG_MAGIC = (
    (b"\xff\xd8\xff", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
    (b"BM", "bmp"),
)


class _MergeErr(Exception):
    """业务错误：带 HTTP 状态码、SH- 错误码与中文人话。

    raw=True 时绕过 send_json 的目录文案兜底，把自定义中文提示原样返回客户端。
    """

    def __init__(self, status, code, msg, raw=False):
        super().__init__(msg)
        self.status = status
        self.code = code
        self.msg = msg
        self.raw = raw


# --------------------------------------------------------------------------
# 基础路径 / 持久化
# --------------------------------------------------------------------------
def _batch_path():
    return os.path.join(CORE.DATA_DIR, BATCH_FILE_NAME)


def _merge_dir():
    return os.path.join(CORE.LIB_DIR, CONVERT_DIR, MERGE_SUBDIR)


def _abs_path(relpath):
    return os.path.join(CORE.LIB_DIR, *str(relpath).split("/"))


def _load_batches():
    try:
        p = _batch_path()
        if os.path.isfile(p):
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("batches"), list):
                return data["batches"]
            if isinstance(data, list):
                return data
    except Exception:
        pass
    return []


def _save_batches(batches):
    batches = list(batches)[:KEEP_BATCHES]
    os.makedirs(CORE.DATA_DIR, exist_ok=True)
    p = _batch_path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"batches": batches}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------
# 源书解析
# --------------------------------------------------------------------------
def _title_of(book):
    return str(book.get("title") or book.get("name") or "").strip()


def _resolve_sources(handler, body, fmt):
    """校验入参并解析源书列表；返回 sources（含绝对路径/元数据/体积）。"""
    raw_ids = body.get("book_ids")
    if not isinstance(raw_ids, list) or not raw_ids:
        raise _MergeErr(400, "SH-VALIDATION-003", "请先选择要合并的书籍")
    ids = []
    for x in raw_ids:
        if isinstance(x, str) and x and x not in ids:
            ids.append(x)
    if len(ids) < MIN_BOOKS:
        raise _MergeErr(400, "SH-VALIDATION-003", "合并至少需要选择 2 本书")
    if len(ids) > MAX_BOOKS:
        raise _MergeErr(413, "SH-VALIDATION-004", "单次最多合并 %d 本书" % MAX_BOOKS)
    if not ENABLE_COMIC_MERGE and fmt == "cbz":
        raise _MergeErr(400, "SH-BOOK-002", COMIC_DISABLED_MSG, raw=True)

    conn = CORE.db()
    sources = []
    total_size = 0
    try:
        for bid in ids:
            book = CORE.get_book(conn, bid, handler.uid)
            if not book:
                raise _MergeErr(400, "SH-BOOK-002",
                                 "找不到所选书籍（%s），可能已被移除出书库" % bid)
            if book.get("broken"):
                raise _MergeErr(400, "SH-BOOK-003",
                                 "《%s》文件损坏，无法合并" % _title_of(book))
            if book.get("drm"):
                raise _MergeErr(400, "SH-BOOK-004",
                                 "《%s》受加密保护，本程序不破解 DRM" % _title_of(book))
            ext = str(book.get("ext") or "").lower()
            if not ENABLE_COMIC_MERGE and ext in COMIC_EXTS:
                raise _MergeErr(400, "SH-BOOK-002", COMIC_DISABLED_MSG, raw=True)
            if fmt == "cbz":
                if ext not in COMIC_EXTS:
                    raise _MergeErr(400, "SH-BOOK-002",
                                     "《%s》不是漫画，不能合并为 CBZ" % _title_of(book))
            else:
                if ext in COMIC_EXTS:
                    raise _MergeErr(400, "SH-BOOK-002",
                                     "《%s》是漫画，不能合并进文字版" % _title_of(book))
                if ext not in TEXT_EXTS:
                    raise _MergeErr(400, "SH-BOOK-002",
                                     "《%s》格式暂不支持合并为 %s" % (_title_of(book), fmt.upper()))
            full = _abs_path(book["relpath"])
            if not os.path.isfile(full):
                raise _MergeErr(400, "SH-BOOK-002",
                                 "《%s》在书库中缺失，无法合并" % _title_of(book))
            size = os.path.getsize(full)
            total_size += size
            if total_size > MAX_INPUT_BYTES:
                raise _MergeErr(413, "SH-VALIDATION-004",
                                 "待合并书籍总体积超过 1.5GB，请拆分后再合并")
            sources.append({
                "book_id": bid,
                "title": _title_of(book),
                "author": str(book.get("author") or ""),
                "series": str(book.get("series") or ""),
                "ext": ext,
                "relpath": book["relpath"],
                "full": full,
                "size": size,
            })
    finally:
        conn.close()
    return sources


def _sanitize_html_body(body):
    """剥除脚本/样式/事件处理器，再交给纯文本提取；不保留原始 HTML 进合并版。"""
    body = re.sub(r"<script\b[^>]*>.*?</script>", "", body or "", flags=re.S | re.I)
    body = re.sub(r"<style\b[^>]*>.*?</style>", "", body, flags=re.S | re.I)
    body = re.sub(r"\son\w+\s*=\s*([\"']).*?\1", "", body, flags=re.I)
    body = re.sub(r"<iframe\b[^>]*>.*?</iframe>", "", body, flags=re.S | re.I)
    body = re.sub(r"<\s*script[^>]*>", "", body, flags=re.I)
    return body


def _text_source_chapters(src):
    """返回 [(章节标题, 纯文本), ...] 与源书 warnings。EPUB 走 OPS，其余走 book_text_get。"""
    if src["ext"] == "epub":
        try:
            chapters, _assets = OPS._extract_epub_chapters(src["full"])
        except Exception as e:
            raise _MergeErr(400, "SH-BOOK-002",
                             "《%s》EPUB 读取失败：%s" % (src["title"], str(e)[:80]))
        out = []
        for ch in chapters:
            plain = OPS.strip_tags(_sanitize_html_body(ch.get("body", "")))
            out.append((ch.get("title") or "第 %d 章" % (len(out) + 1), plain))
        if not out:
            raise _MergeErr(400, "SH-BOOK-002", "《%s》没有可读取的章节" % src["title"])
        return out, []
    try:
        res = CORE.book_text_get(src["book_id"], src["full"], ext=src["ext"])
    except Exception as e:
        raise _MergeErr(400, "SH-BOOK-002",
                         "《%s》正文提取失败：%s" % (src["title"], str(e)[:80]))
    text = res.get("text") or ""
    chapters = res.get("chapters") or []
    out = []
    for i, (pos, title) in enumerate(chapters):
        end = chapters[i + 1][0] if i + 1 < len(chapters) else len(text)
        out.append((str(title or "第 %d 节" % (i + 1)), text[pos:end]))
    if not out:
        out.append(("正文", text))
    return out, res.get("warnings") or []


def _comic_pages(src):
    try:
        pages, info = CORE._comic_list(src["full"], src["ext"])
    except Exception as e:
        raise _MergeErr(400, "SH-BOOK-002",
                         "《%s》漫画打不开：%s" % (src["title"], str(e)[:80]))
    return pages, info


def _image_ext(data, name):
    for magic, ext in _IMG_MAGIC:
        if data[:len(magic)] == magic:
            return ext
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    if ext in ("jpg", "jpeg", "png", "gif", "webp", "bmp"):
        return "jpg" if ext == "jpeg" else ext
    return ""


# --------------------------------------------------------------------------
# 输出名（重名自动 " (2)"，绝不覆盖）
# --------------------------------------------------------------------------
def _resolve_output(title, fmt):
    d = _merge_dir()
    os.makedirs(d, exist_ok=True)
    ext = fmt
    stem = OPS.safe_filename_part(title, 100) or "合集"
    existing = set(os.listdir(d))
    candidate = "%s.%s" % (stem, ext)
    n = 2
    while candidate in existing:
        candidate = "%s (%d).%s" % (stem, n, ext)
        n += 1
    return candidate, MERGE_REL_PREFIX + "/" + candidate


# --------------------------------------------------------------------------
# 预览
# --------------------------------------------------------------------------
def _build_preview(sources, fmt, title, author, series):
    warnings = []
    if fmt in ("epub", "txt"):
        warnings.append("合并版不含原书插图（图片未带入合并文件）")
    volumes = []
    sample = []
    total_chars = 0
    total_chapters = 0
    total_pages = 0

    for src in sources:
        if fmt == "cbz":
            pages, _info = _comic_pages(src)
            total_pages += len(pages)
            if total_pages > MAX_PAGES:
                raise _MergeErr(413, "SH-VALIDATION-004", "漫画合并总页数超过 %d 页" % MAX_PAGES)
            volumes.append({
                "book_id": src["book_id"], "title": src["title"], "author": src["author"],
                "ext": src["ext"], "chars": 0, "chapters": 0, "pages": len(pages),
            })
            sample.append({"title": src["title"], "preview": "共 %d 页" % len(pages)})
        else:
            chapters, src_warnings = _text_source_chapters(src)
            chars = sum(len(t) for _, t in chapters)
            total_chars += chars
            total_chapters += len(chapters)
            volumes.append({
                "book_id": src["book_id"], "title": src["title"], "author": src["author"],
                "ext": src["ext"], "chars": chars, "chapters": len(chapters), "pages": None,
            })
            preview = next((t.strip()[:200] for _, t in chapters if t.strip()), "")
            sample.append({"title": src["title"], "preview": preview})
            for w in src_warnings:
                if w and w not in warnings:
                    warnings.append(str(w))

    out_name, relpath = _resolve_output(title, fmt)
    return {
        "format": fmt,
        "title": title,
        "author": author,
        "series": series,
        "out_name": out_name,
        "out_relpath": relpath,
        "book_count": len(sources),
        "total_chars": total_chars,
        "total_chapters": total_chapters,
        "total_pages": total_pages,
        "volumes": volumes,
        "sample": sample,
        "warnings": warnings,
        "supported": True,
    }


# --------------------------------------------------------------------------
# 生成物构建
# --------------------------------------------------------------------------
def _paragraphs(plain):
    return [x.strip() for x in (plain or "").replace("\r\n", "\n").replace("\r", "\n").split("\n") if x.strip()]


def _build_epub(sources, title, author, series, out_full):
    merged = []
    for src in sources:
        chapters, _ = _text_source_chapters(src)
        merged.append({
            "title": src["title"],
            "body": "<h1>%s</h1>" % OPS.xml_escape(src["title"]),
        })
        for ct, plain in chapters:
            body = "".join("<p>%s</p>" % OPS.xml_escape(p) for p in _paragraphs(plain))
            merged.append({"title": ct, "body": body or "<p></p>"})
    OPS.build_epub(out_full, title, author or "", series or "", chapters=merged)


def _build_txt(sources, out_full):
    lines = []
    for src in sources:
        chapters, _ = _text_source_chapters(src)
        lines.append(src["title"])
        lines.append("")
        for ct, plain in chapters:
            lines.append(ct)
            lines.append("")
            lines.append(plain.rstrip())
            lines.append("")
    data = "\n".join(lines).encode("utf-8")  # 不带 BOM
    tmp = out_full + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, out_full)


def _build_cbz(sources, out_full):
    total = 0
    with zipfile.ZipFile(out_full, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/x-cbz", compress_type=zipfile.ZIP_STORED)
        for src in sources:
            pages, info = _comic_pages(src)
            for idx, name in enumerate(pages):
                data, _mime = CORE._comic_page(src["full"], src["ext"], idx)
                if len(data) > MAX_PAGE_BYTES:
                    raise _MergeErr(413, "SH-VALIDATION-004",
                                     "《%s》第 %d 页超过 30MB" % (src["title"], idx + 1))
                ext = _image_ext(data, name)
                if not ext:
                    raise _MergeErr(400, "SH-BOOK-002",
                                     "《%s》第 %d 页不是受支持的图片" % (src["title"], idx + 1))
                total += 1
                if total > MAX_PAGES:
                    raise _MergeErr(413, "SH-VALIDATION-004", "漫画合并总页数超过 %d 页" % MAX_PAGES)
                stem = OPS.safe_filename_part(os.path.splitext(os.path.basename(name))[0], 60) or "page"
                arc = "%04d_%s.%s" % (total, stem, ext)
                z.writestr(arc, data)
    if os.path.getsize(out_full) > MAX_OUTPUT_BYTES:
        raise _MergeErr(413, "SH-VALIDATION-004", "合并后的漫画体积超过 1.5GB")


# --------------------------------------------------------------------------
# 业务动作
# --------------------------------------------------------------------------
def _do_preview(handler, body):
    fmt = str(body.get("format") or "").lower()
    if fmt not in _SUPPORTED_FORMATS:
        raise _MergeErr(400, "SH-VALIDATION-003", "format 必须是 epub / txt / cbz 之一")
    sources = _resolve_sources(handler, body, fmt)
    title = str(body.get("title") or "").strip() or "合集"
    author = str(body.get("author") or "").strip()
    series = str(body.get("series") or "").strip()
    preview = _build_preview(sources, fmt, title, author, series)
    return {"ok": True, "preview": preview}


def _do_execute(handler, body):
    fmt = str(body.get("format") or "").lower()
    if fmt not in _SUPPORTED_FORMATS:
        raise _MergeErr(400, "SH-VALIDATION-003", "format 必须是 epub / txt / cbz 之一")
    sources = _resolve_sources(handler, body, fmt)
    title = str(body.get("title") or "").strip() or "合集"
    author = str(body.get("author") or "").strip()
    series = str(body.get("series") or "").strip()

    preview = _build_preview(sources, fmt, title, author, series)
    out_name = preview["out_name"]
    relpath = preview["out_relpath"]
    out_full = _abs_path(relpath)
    if os.path.exists(out_full):
        # 预览阶段已查重；双保险：绝不覆盖已有文件
        raise _MergeErr(409, "SH-BOOK-006", "目标文件已存在，请换个书名后重试")

    if fmt == "epub":
        _build_epub(sources, title, author, series, out_full)
    elif fmt == "txt":
        _build_txt(sources, out_full)
    else:
        _build_cbz(sources, out_full)

    size = os.path.getsize(out_full)
    if size > MAX_OUTPUT_BYTES:
        try:
            os.remove(out_full)
        except OSError:
            pass
        raise _MergeErr(413, "SH-VALIDATION-004", "合并后的文件体积超过 1.5GB")
    sha = _sha256_file(out_full)

    bid = handler._ingest_created_file(out_full, relpath)
    batch = {
        "batch_id": uuid.uuid4().hex[:12],
        "created_at": time.time(),
        "title": title,
        "format": fmt,
        "out_name": out_name,
        "relpath": relpath,
        "book_id": bid,
        "size": size,
        "sha256": sha,
        "sources": [s["book_id"] for s in sources],
        "undone": False,
        "undone_at": None,
    }
    with _LOCK:
        batches = _load_batches()
        batches.append(batch)
        _save_batches(batches)

    conn = CORE.db()
    try:
        CORE.add_oplog(conn, handler.uid, "merge_execute",
                        "合并 %d 本为《%s》（.%s）" % (len(sources), title, fmt))
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "batch_id": batch["batch_id"],
        "book_id": bid,
        "relpath": relpath,
        "name": out_name,
        "size": size,
        "message": "已合并 %d 本书，生成《%s》" % (len(sources), title),
    }


def _remove_cover(bid):
    try:
        covers_dir = CORE.COVERS_DIR
        if not os.path.isdir(covers_dir):
            return
        for fn in os.listdir(covers_dir):
            if fn.startswith(bid + "."):
                try:
                    os.remove(os.path.join(covers_dir, fn))
                except OSError:
                    pass
    except Exception:
        pass


def _do_undo(handler, body):
    batches = _load_batches()
    bid_arg = str(body.get("batch_id") or "").strip()
    rec = None
    if bid_arg:
        rec = next((b for b in batches if b.get("batch_id") == bid_arg), None)
        if not rec:
            raise _MergeErr(404, "SH-IO-001", "找不到要撤销的合并批次（%s）" % bid_arg)
    else:
        rec = next((b for b in reversed(batches) if not b.get("undone")), None)
        if not rec:
            raise _MergeErr(404, "SH-IO-001", "暂没有可撤销的合并批次")

    if rec.get("undone"):
        raise _MergeErr(409, "SH-BOOK-006", "该批次已经撤销过了")

    full = _abs_path(rec["relpath"])
    if not os.path.isfile(full):
        raise _MergeErr(409, "SH-BOOK-006", "合并文件已不存在，无法撤销（可能已被手动删除）")
    cur_sha = _sha256_file(full)
    if cur_sha != rec.get("sha256"):
        raise _MergeErr(409, "SH-BOOK-006", "合并文件已被改动，为避免误删，已拒绝撤销")

    removed_book_id = None
    conn = CORE.db()
    try:
        row = conn.execute("SELECT id, relpath FROM books WHERE id=?", (rec["book_id"],)).fetchone()
        if row and row["relpath"] == rec["relpath"]:
            for table in _TRACE_TABLES:
                conn.execute("DELETE FROM %s WHERE book_id=?" % table, (rec["book_id"],))
            conn.execute("DELETE FROM books WHERE id=?", (rec["book_id"],))
            removed_book_id = rec["book_id"]
        CORE.add_oplog(conn, handler.uid, "merge_undo",
                        "撤销合并批次 %s（《%s》）" % (rec["batch_id"], rec.get("title") or ""))
        conn.commit()
    finally:
        conn.close()

    _remove_cover(rec["book_id"])
    try:
        os.remove(full)
    except OSError:
        pass

    # 清理空目录：只删本次输出所在的「合集」目录与空的「_已转换」目录
    try:
        merge_dir = _merge_dir()
        if os.path.isdir(merge_dir) and not os.listdir(merge_dir):
            os.rmdir(merge_dir)
        convert_dir = os.path.join(CORE.LIB_DIR, CONVERT_DIR)
        if os.path.isdir(convert_dir) and not os.listdir(convert_dir):
            os.rmdir(convert_dir)
    except OSError:
        pass

    rec["undone"] = True
    rec["undone_at"] = time.time()
    with _LOCK:
        _save_batches(batches)
    try:
        CORE.FTS.invalidate_book(rec["book_id"])
    except Exception:
        pass

    return {
        "ok": True,
        "batch_id": rec["batch_id"],
        "removed_book_id": removed_book_id,
        "message": "已撤销合并批次《%s》，本次生成的文件与记录已删除" % (rec.get("title") or ""),
    }


def _list_batches(handler, qs):
    try:
        limit = int((qs.get("limit") or ["20"])[0])
    except (TypeError, ValueError):
        limit = 20
    limit = max(1, min(200, limit))
    batches = _load_batches()
    items = []
    for b in list(reversed(batches))[:limit]:
        items.append({
            "batch_id": b.get("batch_id"),
            "created_at": b.get("created_at"),
            "title": b.get("title"),
            "format": b.get("format"),
            "out_name": b.get("out_name"),
            "relpath": b.get("relpath"),
            "book_id": b.get("book_id"),
            "book_count": len(b.get("sources") or []),
            "undone": bool(b.get("undone")),
            "undone_at": b.get("undone_at"),
        })
    handler.send_json({"items": items})
    return True


# --------------------------------------------------------------------------
# 扩展分发入口
# --------------------------------------------------------------------------
def core_init(core):
    global CORE, TEXT_EXTS, COMIC_EXTS
    CORE = core
    TEXT_EXTS = set(core.FORMATS.TEXT_EXTS) | {"epub"}
    COMIC_EXTS = set(core.FORMATS.COMIC_EXTS)


def _reply_err(handler, err):
    if getattr(err, "raw", False):
        # 自定义中文提示原样下发，绕过 send_json 的目录文案兜底
        payload = {"code": err.code, "error": err.msg, "message": err.msg}
        rid = getattr(handler, "_rid", "")
        if rid:
            payload["rid"] = rid
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        handler._send_json_bytes(data, err.status)
        return True
    handler.send_json({"code": err.code, "error": err.msg, "message": err.msg}, err.status)
    return True


def handle(handler, method, path, qs, body):
    if not isinstance(path, str) or not path.startswith("/api/merge/"):
        return False
    body = body if isinstance(body, dict) else {}

    if method == "GET":
        if path == "/api/merge/batches":
            try:
                return _list_batches(handler, qs)
            except _MergeErr as e:
                return _reply_err(handler, e)
        return False

    if method != "POST":
        return False

    try:
        if path == "/api/merge/preview":
            result = _do_preview(handler, body)
        elif path == "/api/merge/execute":
            result = _do_execute(handler, body)
        elif path == "/api/merge/undo":
            result = _do_undo(handler, body)
        else:
            return False
    except _MergeErr as e:
        return _reply_err(handler, e)
    handler.send_json(result)
    return True
