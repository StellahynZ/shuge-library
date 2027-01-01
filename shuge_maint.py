# -*- coding: utf-8 -*-
"""星流书阁 · 书库维护（shuge_maint）。

第 2 波后端：书库体检、批量修复、任务中心、导入配置套用、可撤销快照。

硬约束（与全书库一致）：
  - 仅标准库 + 现有内置解析器；零外联、零遥测、不主动联网；
  - 绝不覆盖原书、绝不物理删除原书；所有生成物另存（封面缓存 / _已转换 / 合集目录）；
  - 元数据修改先写 before 快照到 maint_undo.json，可一键复原；
  - 任务由单条守护线程串行执行，重启后残留 running 标记为可重试失败；
  - 仅标准库；并发写盘加模块级锁，落盘用临时文件 + os.replace 原子替换。
"""
import os
import re
import json
import time
import html as htmlmod
import hashlib
import threading
import uuid
import zipfile

CORE = None

# ---- 持久化文件（DATA_DIR 下，均可重建） ----
HEALTH_FILE = "maint_health.json"
HEALTH_CACHE_FILE = "maint_health_cache.json"
TASKS_FILE = "maint_tasks.json"
UNDO_FILE = "maint_undo.json"
FAIL_FILE = "maint_convert_fail.json"
RULES_FILE = "import_rules.json"

MAX_TASKS = 40
MAX_UNDO_BATCHES = 30
HEALTH_BUDGET = 300          # 超过该数量分批让出，便于大库异步体检
ITEM_TEXT_LIMIT = 200000

STATE_PENDING = []
_STATE_LOCK = threading.Lock()
_WAKE = threading.Event()

_tasks = []                 # 任务中心记录
_health_report = {"ready": False, "summary": {}, "issues": []}
_health_cache = {}          # bid -> {sig, record}
_undo = {"batches": []}
_convert_fail = {}          # bid -> {at, error, title}
_rules = {"rules": [], "updated": 0}

# 任务类型白名单
TASK_TYPES = {
    "health_scan", "reparse", "reextract", "cover", "to_epub", "series",
    "overview_refresh", "merge", "fts_rebuild", "importcfg_apply",
}

# 内置导入文件名规则（可启停、不可删）
BUILTIN_RULES = [
    {"id": "builtin-1", "name": "[作者]《书名》卷号", "builtin": True,
     "pattern": r"^(?:\[(?P<author>[^\]]+)\]\s*)?《(?P<title>[^》]+)》\s*(?:第?(?P<index>\d+)[卷册部])?"},
    {"id": "builtin-2", "name": "作者-书名-卷号", "builtin": True,
     "pattern": r"^(?P<author>[^\-—_]+?)\s*[\-—_]\s*(?P<title>.+?)(?:\s*[\-_ ]\s*第?(?P<index>\d+)[卷册部]?)?$"},
    {"id": "builtin-3", "name": "书名 第N卷", "builtin": True,
     "pattern": r"^(?P<title>.+?)\s*第(?P<index>\d+)[卷册部]"},
    {"id": "builtin-4", "name": "书名 (N)", "builtin": True,
     "pattern": r"^(?P<title>.+?)\s*[\(（\[【](?P<index>\d+)[\)）\]】]"},
]

# 可转 EPUB 的文本类来源（EPUB/PDF 不在其列）
def _convertible_exts():
    return set(CORE.FORMATS.TEXT_EXTS) - {"epub", "pdf"}


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------
def _ext(name):
    return os.path.splitext(name or "")[1].lower().lstrip(".")


def _log(msg):
    try:
        CORE.log("shuge_maint: %s" % msg)
    except Exception:
        pass


def _load_json(path, default):
    try:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, type(default)):
                return data
    except Exception:
        pass
    return default


def _save_json_atomic(path, obj):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception as e:
        _log("save %s failed: %s" % (os.path.basename(path), e))


def _data_path(name):
    return os.path.join(CORE.DATA_DIR, name)


def _all_books():
    conn = CORE.db()
    try:
        rows = conn.execute(
            CORE.BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0", (1,)).fetchall()
    finally:
        conn.close()
    return [CORE.row_to_book(r) for r in rows]


def _book_full(b):
    return os.path.join(CORE.LIB_DIR, (b.get("relpath") or "").replace("/", os.sep))


def _reply_error(handler, code, message, http=400):
    payload = {"error": message, "message": message, "code": code}
    handler.send_json(payload, http)
    return True


def _write_guard(handler):
    """写操作权限：访客只读（沿用现有库内写操作惯例）。"""
    if getattr(handler, "role", "guest") == "guest":
        return _reply_error(handler, "SH-AUTH-004", "访客账号只能阅读，不能修改", 403)
    return None


# --------------------------------------------------------------------------
# 元数据读写（快照可撤销）
# --------------------------------------------------------------------------
META_FIELDS = ("title", "author", "series", "series_index")


def _read_meta(bid):
    conn = CORE.db()
    try:
        row = conn.execute(
            "SELECT title, author, series, series_index FROM books WHERE id=?",
            (bid,)).fetchone()
        if not row:
            return None
        return {k: (row[k] or "") for k in META_FIELDS}
    finally:
        conn.close()


def _write_meta(bid, fields):
    """只写给定字段；返回 (before, after)。fields 为子集 META_FIELDS。"""
    before = _read_meta(bid)
    if before is None:
        raise LookupError("书籍不存在")
    after = dict(before)
    for k, v in fields.items():
        if k in META_FIELDS and v is not None:
            after[k] = str(v)
    sets = ", ".join("%s=?" % k for k in fields)
    vals = [after[k] for k in fields] + [bid]
    conn = CORE.db()
    try:
        conn.execute("UPDATE books SET " + sets + " WHERE id=?", vals)
        conn.commit()
    finally:
        conn.close()
    return before, after


def _add_undo(kind, title, changes):
    """写一条撤销批次；changes: [{bid, before, after}]；保留最近 30 批。"""
    changes = [c for c in changes if c.get("before") != c.get("after")]
    if not changes:
        return None
    batch = {
        "id": uuid.uuid4().hex[:12],
        "kind": kind,
        "at": time.time(),
        "title": title,
        "changes": changes,
    }
    with _STATE_LOCK:
        _undo.setdefault("batches", []).append(batch)
        _undo["batches"] = _undo["batches"][-MAX_UNDO_BATCHES:]
        _save_json_atomic(_data_path(UNDO_FILE), _undo)
    return batch["id"]


# --------------------------------------------------------------------------
# 导入文件名规则（C）
# --------------------------------------------------------------------------
_CLEAN_CHARS = " \t\r\n《》〈〉「」『』“”‘’\"'【】[]()（）"


def _clean_text(s):
    if s is None:
        return ""
    s = str(s).strip().strip(_CLEAN_CHARS).strip()
    return re.sub(r"\s+", " ", s)


def _cn_index(raw):
    """卷号：全角转半角，中文数字转 1–99；非法返回空串。"""
    if raw is None:
        return ""
    s = str(raw).strip().translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    if not s:
        return ""
    try:
        n = CORE.OPS._cn_to_int(s)
    except Exception:
        n = None
    if n is None:
        # 兜底：纯数字串
        if s.isdigit():
            n = int(s)
        else:
            return ""
    if 1 <= n <= 99:
        return str(n)
    return ""


def _compile_rule(rule):
    """校验规则；返回 (rx, 错误原因)。"""
    pattern = str(rule.get("pattern") or "")
    if len(pattern) > 300:
        return None, "规则正则长度不能超过 300 字符"
    if "(?P<title>" not in pattern:
        return None, "规则必须包含命名组 (?P<title>...) 以识别书名"
    try:
        rx = re.compile(pattern)
    except re.error as e:
        return None, "正则表达式不合法：%s" % str(e)[:60]
    return rx, None


def _active_rules():
    out = []
    for r in _rules.get("rules", []):
        if not r.get("enabled", True):
            continue
        rx, err = _compile_rule(r)
        if err is None:
            out.append((r, rx))
    return out


def _parse_stem(stem, rule, rx):
    """按规则解析文件名（去扩展名）；返回 parsed dict 或 None。"""
    m = rx.match(stem or "")
    if not m:
        return None
    gd = m.groupdict() or {}
    title = _clean_text(gd.get("title"))
    if not title:
        return None
    author = _clean_text(gd.get("author"))
    series = _clean_text(gd.get("series"))
    index = _cn_index(gd.get("index"))
    return {
        "title": title[:200],
        "author": author[:100],
        "series": series[:120],
        "series_index": index,
    }


def _match_stem(stem):
    """按顺序匹配启用规则；返回 (rule_id, parsed) 或 (None, None)。"""
    for rule, rx in _active_rules():
        parsed = _parse_stem(stem, rule, rx)
        if parsed is not None:
            return rule.get("id"), parsed
    return None, None


def _preview_one(b):
    stem = os.path.splitext(b.get("name") or "")[0]
    rule_id, parsed = _match_stem(stem)
    before = {k: (b.get(k) or "") for k in META_FIELDS}
    changed = False
    if parsed is not None:
        for k in ("title", "author", "series", "series_index"):
            nv = parsed[k]
            if k in ("author", "series") and not nv:
                continue  # 空作者/系列不覆盖
            if nv and nv != (before.get(k) or ""):
                changed = True
    return {
        "bid": b["id"],
        "filename": b.get("name") or "",
        "matched_rule": rule_id,
        "parsed": parsed or {},
        "before": before,
        "changed": changed,
    }


def _resolve_ids(params, all_books):
    """解析任务目标书目；返回 [bid] 与错误原因。"""
    ids = params.get("ids")
    if isinstance(ids, list) and ids:
        want = [str(x) for x in ids if str(x).strip()]
        valid = {b["id"]: b for b in all_books}
        return [i for i in want if i in valid], None
    if params.get("all"):
        return [b["id"] for b in all_books], None
    return [], "请提供 ids 或 all=true"


# --------------------------------------------------------------------------
# 正文 / 章节读取（体检复用，只读不写原书）
# --------------------------------------------------------------------------
def _strip_html_text(html):
    html = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", html, flags=re.S | re.I)
    html = re.sub(r"<br\s*/?>", "\n", html, flags=re.I)
    html = re.sub(r"</(p|div|h[1-6]|li|blockquote|tr)>", "\n", html, flags=re.I)
    txt = re.sub(r"<[^>]+>", "", html)
    return htmlmod.unescape(re.sub(r"[ \t\u00a0]+", " ", txt))


def _book_chapters(b):
    """返回 (全文, [(章节标题, 正文)])；失败抛异常。"""
    ext = (b.get("ext") or "").lower()
    full = _book_full(b)
    if ext == "epub":
        eb = CORE.EpubBook(full)
        try:
            spine = list(eb.spine_paths)
            tmap = {}
            try:
                tmap = {c["i"]: c["t"] for c in eb.chapters()}
            except Exception:
                tmap = {}
            parts = []
            for i in range(len(spine)):
                try:
                    html = eb.chapter_html(i, "_")
                except Exception:
                    html = ""
                parts.append((tmap.get(i, "") or "", _strip_html_text(html)))
            return "\n".join(t for _, t in parts), parts
        finally:
            eb.close()
    item = CORE.book_text_get(b["id"], full, ext=ext)
    text = item.get("text") or ""
    chs = item.get("chapters") or []
    parts = []
    for i, (pos, title) in enumerate(chs):
        end = chs[i + 1][0] if i + 1 < len(chs) else len(text)
        parts.append((str(title or ""), text[pos:end]))
    return text, parts


def _norm_title(t):
    return re.sub(r"\s+", "", str(t or "")).lower()


def _cover_cache_exists(bid):
    for e in ("jpg", "jpeg", "png", "gif", "webp", "bmp", "avif"):
        if os.path.isfile(os.path.join(CORE.COVERS_DIR, bid + "." + e)):
            return True
    return False


# --------------------------------------------------------------------------
# 书库体检（A）
# --------------------------------------------------------------------------
def _health_signature(b):
    return "%s|%s|%s|%s|%s" % (
        b.get("mtime"), b.get("size"), b.get("title"), b.get("series"),
        b.get("series_index"))


def _classify_book(b):
    """对单本书分类；返回 record dict（categories 为空即无问题）。"""
    ext = (b.get("ext") or "").lower()
    record = {
        "bid": b["id"], "title": b.get("title") or b.get("name") or "",
        "author": b.get("author") or "", "ext": ext,
        "relpath": b.get("relpath") or "", "categories": [],
        "detail": {}, "fixable": [],
    }
    categories = {}
    full = _book_full(b)

    # broken：行内损坏标记 / 文件缺失 / 大小为 0 / 解析抛异常
    broken = bool(b.get("broken"))
    broken_reason = ""
    if not broken:
        if not os.path.isfile(full):
            broken = True
            broken_reason = "文件不存在或已被移动"
        elif (b.get("size") or 0) <= 0:
            broken = True
            broken_reason = "文件大小为 0"
    if broken:
        categories["broken"] = {"detail": broken_reason or "文件解析失败或已被标记损坏",
                                "fixable": ["reparse", "reextract"]}

    # drm：加密 / DRM（不破解）
    drm = CORE._book_drm(b)
    if drm:
        categories["drm"] = {"detail": "书籍受加密保护（%s），本程序不破解加密" % drm,
                             "fixable": []}

    # unsupported：扩展名不在可读 / 可转格式集合内
    if ext not in CORE.BOOK_EXTS and ext not in CORE.ARCHIVE_EXTS:
        categories["unsupported"] = {"detail": "格式 .%s 暂不在可读 / 可转范围内" % (ext or "?"),
                                     "fixable": []}

    # convert_failed：转入失败记录
    if b["id"] in _convert_fail:
        categories["convert_failed"] = {"detail": "此前转 EPUB 失败：%s" %
                                       str(_convert_fail[b["id"]].get("error") or "")[:60],
                                       "fixable": ["to_epub"]}

    # 正文类检查（损坏 / DRM / 不支持时不再深挖）
    if not broken and not drm and ext in CORE.BOOK_EXTS:
        empty = dup = False
        empty_reason = dup_reason = ""
        try:
            if ext in CORE.COMIC_EXTS:
                pages, _info = CORE._comic_list(full, ext)
                if len(pages) == 0:
                    empty = True
                    empty_reason = "漫画没有可读取的图片页"
            else:
                text, parts = _book_chapters(b)
                if len(re.sub(r"\s+", "", text)) < 10:
                    empty = True
                    empty_reason = "正文去空白后不足 10 字"
                # 章节标题归一化重复 ≥2，或相邻章节正文指纹完全一致
                titles = [_norm_title(t) for t, _ in parts if t]
                if titles and len(titles) != len(set(titles)):
                    dup = True
                    dup_reason = "存在重复的章节标题"
                else:
                    fps = [hashlib.md5(re.sub(r"\s+", "", body).encode("utf-8")).hexdigest()
                           for _, body in parts if body.strip()]
                    for i in range(1, len(fps)):
                        if fps[i] and fps[i] == fps[i - 1]:
                            dup = True
                            dup_reason = "相邻章节正文完全相同"
                            break
        except Exception as e:
            broken = True
            categories["broken"] = {"detail": "解析失败：%s" % str(e)[:60],
                                   "fixable": ["reparse", "reextract"]}
        if empty:
            categories["empty"] = {"detail": empty_reason or "正文为空",
                                   "fixable": ["reextract", "to_epub"]}
        if dup:
            categories["dup_chapters"] = {"detail": dup_reason or "章节重复",
                                         "fixable": ["reextract"]}

    # no_cover：漫画首页图视为封面；其余看封面缓存 / has_cover 标记
    if ext not in CORE.COMIC_EXTS and not _cover_cache_exists(b["id"]) and not b.get("has_cover"):
        categories["no_cover"] = {"detail": "缺少封面，可从文件内提取或生成朴素占位封面",
                                  "fixable": ["cover"]}

    record["detail"] = {k: v["detail"] for k, v in categories.items()}
    record["categories"] = sorted(categories.keys())
    fixable = []
    for v in categories.values():
        for x in v["fixable"]:
            if x not in fixable:
                fixable.append(x)
    record["fixable"] = fixable
    return record


def _run_health_scan(task=None):
    """执行一轮体检；增量缓存；返回 summary。"""
    global _health_report
    books = _all_books()
    summary = {"broken": 0, "drm": 0, "empty": 0, "no_cover": 0,
               "dup_chapters": 0, "unsupported": 0, "convert_failed": 0,
               "total": len(books)}
    issues = []
    seen = set()
    for idx, b in enumerate(books):
        if task is not None and task.get("cancel_requested"):
            break
        if task is not None and idx and idx % 50 == 0:
            time.sleep(0)  # 分批让出，避免大库长时间占线程
        seen.add(b["id"])
        sig = _health_signature(b)
        cached = _health_cache.get(b["id"])
        if cached and cached.get("sig") == sig:
            record = cached["record"]
        else:
            record = _classify_book(b)
            _health_cache[b["id"]] = {"sig": sig, "record": record}
        if record["categories"]:
            issues.append(record)
            for c in record["categories"]:
                if c in summary:
                    summary[c] += 1
    # 清理已移除书籍的缓存
    for bid in [k for k in _health_cache if k not in seen]:
        _health_cache.pop(bid, None)

    report = {"ready": True, "at": time.time(), "summary": summary, "issues": issues}
    with _STATE_LOCK:
        _health_report = report
        _save_json_atomic(_data_path(HEALTH_FILE), report)
        _save_json_atomic(_data_path(HEALTH_CACHE_FILE), _health_cache)
    return report


def _health_report_get():
    with _STATE_LOCK:
        return dict(_health_report)


# --------------------------------------------------------------------------
# 任务中心（B）
# --------------------------------------------------------------------------
def _new_task_id():
    return uuid.uuid4().hex[:10]


def _make_task(ttype, params, title=""):
    now = time.time()
    return {
        "id": _new_task_id(),
        "type": ttype,
        "title": title or ttype,
        "status": "queued",
        "created": now, "started": 0, "finished": 0,
        "total": 0, "done": 0, "failed": 0,
        "cancel_requested": False,
        "params": params or {},
        "result": {},
        "items": [],
        "undo_id": None,
    }


def _persist_tasks():
    with _STATE_LOCK:
        _tasks[:] = _tasks[-MAX_TASKS:]
        _save_json_atomic(_data_path(TASKS_FILE), {"tasks": _tasks})


def _find_task(tid):
    for t in _tasks:
        if t.get("id") == tid:
            return t
    return None


def _queue_task(task):
    with _STATE_LOCK:
        _tasks.append(task)
    _persist_tasks()
    _WAKE.set()
    return task


def _task_summary_list():
    with _STATE_LOCK:
        out = []
        for t in reversed(_tasks):
            out.append({k: t.get(k) for k in
                        ("id", "type", "title", "status", "created", "started",
                         "finished", "total", "done", "failed")})
        return out


def _worker_loop():
    while True:
        task = None
        with _STATE_LOCK:
            for t in _tasks:
                if t["status"] == "queued":
                    task = t
                    break
        if task is None:
            _WAKE.wait(timeout=1)
            _WAKE.clear()
            continue
        try:
            _execute_task(task)
        except Exception as e:
            _log("task %s crashed: %s" % (task.get("id"), e))
            task["status"] = "failed"
            task["finished"] = time.time()
            task["result"] = {"error": "任务执行中断：%s" % str(e)[:80]}
            _persist_tasks()


def _execute_task(task):
    ttype = task["type"]
    task["status"] = "running"
    task["started"] = time.time()
    _persist_tasks()
    try:
        executor = {
            "health_scan": _exec_health_scan,
            "reparse": _exec_reparse,
            "reextract": _exec_reextract,
            "cover": _exec_cover,
            "to_epub": _exec_to_epub,
            "series": _exec_series,
            "overview_refresh": _exec_overview_refresh,
            "merge": _exec_merge,
            "fts_rebuild": _exec_fts_rebuild,
            "importcfg_apply": _exec_importcfg_apply,
        }.get(ttype)
        if executor is None:
            raise ValueError("未知任务类型：%s" % ttype)
        executor(task)
    except Exception as e:
        task["status"] = "failed"
        task["result"] = {"error": str(e)[:120]}
    finally:
        if task["status"] == "running":
            task["status"] = "partial" if task["failed"] and task["done"] else "done"
        task["finished"] = time.time()
        _persist_tasks()


def _item_done(task, bid, status="done", error="", retryable=False, out=None):
    task["items"].append({"bid": bid, "status": status, "error": error,
                          "retryable": retryable, "out": out})
    if status == "done":
        task["done"] += 1
    else:
        task["failed"] += 1
    _persist_tasks()


def _task_cancelled(task):
    return bool(task.get("cancel_requested"))


# ---- 任务执行器 ----
def _target_books(task):
    books = _all_books()
    ids, err = _resolve_ids(task["params"], books)
    if err:
        raise ValueError(err)
    return books, ids


def _invalidate_overview():
    """失效总览缓存（可重建）。"""
    try:
        import shuge_overview as ov
        p = os.path.join(CORE.DATA_DIR, ov.CACHE_FILE)
        try:
            if os.path.isfile(p):
                os.remove(p)
        except OSError:
            pass
        with ov._lock:
            ov._cache.clear()
            ov._loaded = False
    except Exception as e:
        _log("overview invalidate: %s" % e)


def _invalidate_txt_cache(bid):
    try:
        with CORE._TXT_LOCK:
            for k in [k for k in CORE._TXT_CACHE if k[0] == bid]:
                CORE._TXT_CACHE.pop(k, None)
    except Exception:
        pass


def _exec_health_scan(task):
    report = _run_health_scan(task)
    task["total"] = report["summary"]["total"]
    task["done"] = report["summary"]["total"]
    task["result"] = {"summary": report["summary"], "issues": len(report["issues"])}


def _exec_reparse(task):
    books, ids = _target_books(task)
    task["total"] = len(ids)
    for bid in ids:
        if _task_cancelled(task):
            task["status"] = "cancelled"
            break
        try:
            CORE.refresh_book_row(bid, 1)
            _invalidate_overview()
            _item_done(task, bid, "done")
        except Exception as e:
            _item_done(task, bid, "failed", str(e)[:100], retryable=True)


def _exec_reextract(task):
    books, ids = _target_books(task)
    task["total"] = len(ids)
    for bid in ids:
        if _task_cancelled(task):
            task["status"] = "cancelled"
            break
        try:
            _invalidate_txt_cache(bid)
            CORE.refresh_book_row(bid, 1)
            try:
                CORE.FTS.invalidate_book(bid)
            except Exception:
                pass
            _invalidate_overview()
            _item_done(task, bid, "done")
        except Exception as e:
            _item_done(task, bid, "failed", str(e)[:100], retryable=True)


def _extract_cover_to_cache(b):
    """从文件内提取封面到封面缓存；返回 (ok, ext)。无内嵌封面返回 (False, "")。"""
    bid = b["id"]
    ext = (b.get("ext") or "").lower()
    full = _book_full(b)
    try:
        if ext == "epub":
            eb = CORE.EpubBook(full)
            try:
                data, cext = eb.cover_bytes()
            finally:
                eb.close()
            if data and cext:
                with open(os.path.join(CORE.COVERS_DIR, bid + "." + cext), "wb") as f:
                    f.write(data)
                return True, cext
            return False, ""
        if ext in CORE.COMIC_EXTS:
            data, ct = CORE._comic_page(full, ext, 0)
            cext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
                    "image/gif": "gif", "image/bmp": "bmp"}.get(ct, "jpg")
            with open(os.path.join(CORE.COVERS_DIR, bid + "." + cext), "wb") as f:
                f.write(data)
            return True, cext
    except Exception:
        return False, ""
    return False, ""


def _write_placeholder_png(path):
    """用标准库 zlib/struct 写一张 600×800 的浅紫占位封面（不依赖 Pillow/字体）。"""
    import struct
    import zlib
    w, h = 600, 800
    bg = bytes((238, 230, 250))
    border = bytes((180, 160, 220))
    accent = bytes((199, 181, 255))
    raw = bytearray()
    for y in range(h):
        raw.append(0)  # PNG 过滤类型：None
        if y < 40 or y >= h - 40:
            raw.extend(border * w)
            continue
        row = bytearray(bg * w)
        row[0:40 * 3] = border * 40
        row[(w - 40) * 3:w * 3] = border * 40
        if 320 <= y < 480:
            row[260 * 3:340 * 3] = accent * 80
        raw.extend(row)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(png)
    os.replace(tmp, path)
    return path


def _placeholder_cover(bid, title):
    """生成朴素占位封面（纯标准库、不联网）；返回路径或 None。"""
    try:
        os.makedirs(CORE.COVERS_DIR, exist_ok=True)
        fp = os.path.join(CORE.COVERS_DIR, bid + ".png")
        return _write_placeholder_png(fp)
    except Exception:
        return None


def _exec_cover(task):
    books, ids = _target_books(task)
    bmap = {b["id"]: b for b in books}
    need = [bid for bid in ids if not _cover_cache_exists(bid)
            and not bmap[bid].get("has_cover")]
    task["total"] = len(need)
    for bid in need:
        if _task_cancelled(task):
            task["status"] = "cancelled"
            break
        b = bmap[bid]
        ok, _cext = _extract_cover_to_cache(b)
        if not ok:
            ph = _placeholder_cover(bid, b.get("title") or b.get("name") or "")
            if not ph:
                _item_done(task, bid, "failed", "无法生成占位封面", retryable=True)
                continue
        _item_done(task, bid, "done", out="cover")


def _ingest_file(abspath, relpath):
    """产物入库（与 handler._ingest_created_file 同口径），不碰原书。"""
    bid = CORE.make_id(relpath)
    st = os.stat(abspath)
    info = CORE.parse_book_item(bid, abspath, relpath, st.st_size, st.st_mtime)
    conn = CORE.db()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO books (id, relpath, name, ext, kind, size, mtime, title, author, "
            "series, chapters, wc, has_cover, meta, added, missing, fp, description, publisher, language) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?,?,?)",
            (bid, relpath, info["name"], info["ext"], info["kind"], info["size"], info["mtime"],
             info["title"], info["author"], info["series"], info["chapters"], info["wc"],
             info["has_cover"], info["meta"], time.time(), info["fp"], info["description"],
             info["publisher"], info["language"]))
        conn.commit()
    finally:
        conn.close()
    try:
        CORE.FTS.invalidate_book(bid)
    except Exception:
        pass
    return bid


def _exec_to_epub(task):
    books, ids = _target_books(task)
    bmap = {b["id"]: b for b in books}
    task["total"] = len(ids)
    outdir = os.path.join(CORE.LIB_DIR, CORE.CONVERT_DIRNAME)
    os.makedirs(outdir, exist_ok=True)
    for bid in ids:
        if _task_cancelled(task):
            task["status"] = "cancelled"
            break
        b = bmap[bid]
        ext = (b.get("ext") or "").lower()
        if b.get("broken"):
            _item_done(task, bid, "failed", "文件损坏，无法转换", retryable=True)
            continue
        if ext == "epub":
            _item_done(task, bid, "skipped", "已是 EPUB，无需转换")
            continue
        if ext not in _convertible_exts():
            _item_done(task, bid, "skipped", "该格式暂不支持转 EPUB")
            continue
        full = _book_full(b)
        title = str(b.get("title") or os.path.splitext(b.get("name") or "")[0]).strip()[:100] or "未命名"
        author = str(b.get("author") or "").strip()[:80]
        safe = CORE.OPS.safe_filename_part(title) or "book"
        out_name = safe + ".epub"
        k = 2
        while os.path.exists(os.path.join(outdir, out_name)):
            out_name = "%s (%d).epub" % (safe, k)
            k += 1
        out_abs = os.path.join(outdir, out_name)
        try:
            rule = CORE.get_book_rule(bid) if ext == "txt" else {}
            pat = (rule.get("regex") or "").strip() or None
            CORE.convert_file_to_epub(full, out_abs, ext, title, author, pattern=pat)
            relpath = CORE.CONVERT_DIRNAME + "/" + out_name
            nbid = _ingest_file(out_abs, relpath)
            _convert_fail.pop(bid, None)
            _save_json_atomic(_data_path(FAIL_FILE), _convert_fail)
            _item_done(task, bid, "done", out=relpath)
        except Exception as e:
            try:
                if os.path.isfile(out_abs):
                    os.remove(out_abs)
            except OSError:
                pass
            msg = "转换 EPUB 失败：%s" % str(e)[:100]
            _convert_fail[bid] = {"at": time.time(), "error": msg, "title": b.get("title") or ""}
            _save_json_atomic(_data_path(FAIL_FILE), _convert_fail)
            _item_done(task, bid, "failed", msg, retryable=True)


def _exec_series(task):
    books, ids = _target_books(task)
    bmap = {b["id"]: b for b in books}
    task["total"] = len(ids)
    changes = []
    for bid in ids:
        if _task_cancelled(task):
            task["status"] = "cancelled"
            break
        b = bmap[bid]
        stem = os.path.splitext(b.get("name") or "")[0]
        _rule_id, parsed = _match_stem(stem)
        if parsed is None:
            _item_done(task, bid, "skipped", "文件名未命中可识别规则")
            continue
        fields = {}
        if parsed["series"]:
            fields["series"] = parsed["series"]
        if parsed["series_index"]:
            fields["series_index"] = parsed["series_index"]
        if not fields:
            _item_done(task, bid, "skipped", "未识别到系列 / 卷号")
            continue
        try:
            before, after = _write_meta(bid, fields)
            changes.append({"bid": bid, "before": before, "after": after})
            _item_done(task, bid, "done")
        except Exception as e:
            _item_done(task, bid, "failed", str(e)[:100], retryable=True)
    if changes:
        task["undo_id"] = _add_undo("series", "批量重识别系列 / 卷号", changes)


def _exec_overview_refresh(task):
    _invalidate_overview()
    task["done"] = 1
    task["result"] = {"refreshed": True}


def _exec_merge(task):
    books, ids = _target_books(task)
    bmap = {b["id"]: b for b in books}
    params = task["params"]
    fmt = str(params.get("format") or "epub").lower()
    if fmt not in ("epub", "txt", "cbz"):
        fmt = "epub"
    task["total"] = min(len(ids), 1)
    if len(ids) < 2:
        _item_done(task, ids[0] if ids else "", "failed", "合并至少需要选择 2 本书", retryable=True)
        return
    body = {
        "book_ids": ids,
        "format": fmt,
        "title": str(params.get("title") or "合集").strip() or "合集",
        "author": str(params.get("author") or "").strip(),
        "series": str(params.get("series") or "").strip(),
    }

    class _Adaptor:
        uid = 1
        def _ingest_created_file(self, abspath, relpath):
            return _ingest_file(abspath, relpath)

    try:
        import shuge_merge as mg
        res = mg._do_execute(_Adaptor(), body)
        task["result"] = {"batch_id": res.get("batch_id"), "book_id": res.get("book_id"),
                          "relpath": res.get("relpath")}
        _item_done(task, res.get("book_id") or ids[0], "done", out=res.get("relpath"))
    except Exception as e:
        _item_done(task, ids[0], "failed", str(e)[:100], retryable=True)


def _exec_fts_rebuild(task):
    try:
        CORE.FTS.start_index(True)
    except Exception as e:
        _item_done(task, "", "failed", "索引重建启动失败：%s" % str(e)[:80], retryable=True)
        return
    task["result"] = {"note": "索引重建不可中途取消，需等待结束"}
    # 轮询直到结束（取消仅在开始前生效）
    while True:
        if _task_cancelled(task):
            task["result"]["cancel"] = "已标记取消，但索引重建进行中不可中断，将在结束后收尾"
        st = CORE.FTS.status()
        if not st.get("running"):
            break
        time.sleep(0.3)
    task["done"] = 1


def _exec_importcfg_apply(task):
    books, ids = _target_books(task)
    task["total"] = len(ids)
    changes = []
    skipped = 0
    for bid in ids:
        if _task_cancelled(task):
            task["status"] = "cancelled"
            break
        b = next((x for x in books if x["id"] == bid), None)
        if b is None:
            continue
        prev = _preview_one(b)
        if not prev["changed"]:
            skipped += 1
            _item_done(task, bid, "skipped", "字段无变化")
            continue
        parsed = prev["parsed"]
        fields = {}
        if parsed["title"]:
            fields["title"] = parsed["title"]
        if parsed["author"]:
            fields["author"] = parsed["author"]
        if parsed["series"]:
            fields["series"] = parsed["series"]
        if parsed["series_index"]:
            fields["series_index"] = parsed["series_index"]
        try:
            before, after = _write_meta(bid, fields)
            changes.append({"bid": bid, "before": before, "after": after})
            _item_done(task, bid, "done")
        except Exception as e:
            _item_done(task, bid, "failed", str(e)[:100], retryable=True)
    task["result"] = {"changed": len(changes), "skipped": skipped}
    if changes:
        task["undo_id"] = _add_undo("importcfg", "导入配置套用文件名规则", changes)


# --------------------------------------------------------------------------
# 撤销（B 末尾）
# --------------------------------------------------------------------------
def _undo_apply(batch_id):
    batch = next((x for x in _undo.get("batches", []) if x.get("id") == batch_id), None)
    if batch is None:
        return None, "撤销批次不存在或已被清理"
    restored = []
    for ch in batch.get("changes", []):
        bid = ch.get("bid")
        before = ch.get("before") or {}
        try:
            fields = {k: before.get(k, "") for k in META_FIELDS if k in before}
            _write_meta(bid, fields)
            restored.append(bid)
        except Exception:
            pass
    return {"batch_id": batch_id, "restored": restored}, None


# --------------------------------------------------------------------------
# 路由分发
# --------------------------------------------------------------------------
def _api_health(handler, qs):
    refresh = (qs.get("refresh", [""])[0] or "").strip() == "1"
    if refresh:
        _run_health_scan()
    rep = _health_report_get()
    rep.setdefault("ready", bool(rep.get("at")))
    return handler.send_json(rep)


def _api_health_scan(handler, _body):
    guard = _write_guard(handler)
    if guard:
        return guard
    task = _make_task("health_scan", {}, "书库体检")
    _queue_task(task)
    return handler.send_json({"ok": True, "task_id": task["id"]})


def _api_tasks(handler, _qs):
    return handler.send_json({"tasks": _task_summary_list()})


def _api_task_detail(handler, qs):
    tid = (qs.get("id", [""])[0] or "").strip()
    task = _find_task(tid)
    if task is None:
        return _reply_error(handler, "SH-IO-001", "任务不存在或已被清理", 404)
    with _STATE_LOCK:
        return handler.send_json({"task": dict(task)})


def _api_task_cancel(handler, body):
    guard = _write_guard(handler)
    if guard:
        return guard
    tid = str(body.get("id") or "").strip()
    task = _find_task(tid)
    if task is None:
        return _reply_error(handler, "SH-IO-001", "任务不存在或已被清理", 404)
    if task["status"] in ("done", "failed", "partial", "cancelled"):
        return handler.send_json({"ok": True, "status": task["status"]})
    task["cancel_requested"] = True
    if task["status"] == "queued":
        task["status"] = "cancelled"
        task["finished"] = time.time()
    _persist_tasks()
    return handler.send_json({"ok": True, "status": task["status"]})


def _api_task_retry(handler, body):
    guard = _write_guard(handler)
    if guard:
        return guard
    tid = str(body.get("id") or "").strip()
    task = _find_task(tid)
    if task is None:
        return _reply_error(handler, "SH-IO-001", "任务不存在或已被清理", 404)
    failed_ids = [it["bid"] for it in task.get("items", [])
                  if it.get("status") == "failed" and it.get("bid")]
    if not failed_ids:
        return _reply_error(handler, "SH-VALIDATION-003", "该任务没有可重试的失败条目", 400)
    params = dict(task.get("params") or {})
    params["ids"] = failed_ids
    new = _make_task(task["type"], params, "重试：" + task.get("title") or task["type"])
    _queue_task(new)
    return handler.send_json({"ok": True, "task_id": new["id"], "retried": len(failed_ids)})


def _api_task_clear(handler, _body):
    guard = _write_guard(handler)
    if guard:
        return guard
    ended = {"done", "failed", "partial", "cancelled"}
    with _STATE_LOCK:
        before = len(_tasks)
        _tasks[:] = [t for t in _tasks if t["status"] not in ended]
        removed = before - len(_tasks)
        _save_json_atomic(_data_path(TASKS_FILE), {"tasks": _tasks})
    return handler.send_json({"ok": True, "removed": removed})


_REPAIR_ACTIONS = {"reparse", "reextract", "cover", "to_epub", "series"}


def _api_repair(handler, body):
    guard = _write_guard(handler)
    if guard:
        return guard
    action = str(body.get("action") or "").strip()
    if action not in _REPAIR_ACTIONS:
        return _reply_error(handler, "SH-VALIDATION-003", "不支持的修复方式：%s" % action, 400)
    params = {"ids": body.get("ids") if isinstance(body.get("ids"), list) else None,
              "all": bool(body.get("all")),
              "category": body.get("category")}
    if isinstance(body.get("params"), dict):
        params.update(body["params"])
    task = _make_task(action, params, "批量修复：" + action)
    _queue_task(task)
    return handler.send_json({"ok": True, "task_id": task["id"]})


def _api_task_create(handler, body):
    guard = _write_guard(handler)
    if guard:
        return guard
    ttype = str(body.get("type") or "").strip()
    if ttype not in TASK_TYPES:
        return _reply_error(handler, "SH-VALIDATION-003", "未知任务类型：%s" % ttype, 400)
    params = body.get("params") if isinstance(body.get("params"), dict) else {}
    task = _make_task(ttype, params, ttype)
    _queue_task(task)
    return handler.send_json({"ok": True, "task_id": task["id"]})


def _api_undo_list(handler, _qs):
    with _STATE_LOCK:
        batches = [{"id": b.get("id"), "kind": b.get("kind"), "at": b.get("at"),
                    "title": b.get("title"), "changes": len(b.get("changes", []))}
                   for b in reversed(_undo.get("batches", []))]
    return handler.send_json({"batches": batches})


def _api_undo_apply(handler, body):
    guard = _write_guard(handler)
    if guard:
        return guard
    bid = str(body.get("id") or "").strip()
    res, err = _undo_apply(bid)
    if err:
        return _reply_error(handler, "SH-IO-001", err, 404)
    return handler.send_json({"ok": True, **res})


# ---- 导入配置（C） ----
def _api_importcfg_get(handler, _qs):
    rules = list(_rules.get("rules", []))
    return handler.send_json({
        "rules": rules,
        "defaults": {"builtins": BUILTIN_RULES},
    })


def _api_importcfg_rules(handler, body):
    guard = _write_guard(handler)
    if guard:
        return guard
    raw = body.get("rules")
    if not isinstance(raw, list):
        return _reply_error(handler, "SH-VALIDATION-003", "rules 必须是数组", 400)
    builtins = {r["id"]: r for r in BUILTIN_RULES}
    payload_by_id = {}
    cleaned = []
    for i, r in enumerate(raw):
        if not isinstance(r, dict):
            return _reply_error(handler, "SH-VALIDATION-003", "第 %d 条规则格式非法" % (i + 1), 400)
        rid = str(r.get("id") or "").strip()
        if rid in builtins:
            # 内置规则：只允许启停，不可改 pattern / 不可删
            payload_by_id[rid] = bool(r.get("enabled", True))
            continue
        name = str(r.get("name") or "").strip()[:60]
        pattern = str(r.get("pattern") or "")
        rx, err = _compile_rule({"pattern": pattern})
        if err:
            return _reply_error(handler, "SH-VALIDATION-003", "第 %d 条规则：%s" % (i + 1, err), 400)
        cleaned.append({"id": rid or uuid.uuid4().hex[:8], "name": name,
                        "pattern": pattern, "enabled": bool(r.get("enabled", True))})
    # 内置规则始终保留在列表前部（可启停，不可删 / 不可改 pattern）
    kept = [dict(b, enabled=payload_by_id.get(b["id"], True)) for b in BUILTIN_RULES]
    _rules["rules"] = kept + cleaned
    _rules["updated"] = time.time()
    _save_json_atomic(_data_path(RULES_FILE), _rules)
    return handler.send_json({"ok": True, "rules": _rules["rules"]})


def _books_for_cfg(params):
    books = _all_books()
    ids, err = _resolve_ids(params, books)
    if err:
        return None, err
    bmap = {b["id"]: b for b in books}
    return [bmap[i] for i in ids], None


def _api_importcfg_preview(handler, body):
    guard = _write_guard(handler)
    if guard:
        return guard
    books, err = _books_for_cfg(body)
    if err:
        return _reply_error(handler, "SH-VALIDATION-003", err, 400)
    items = [_preview_one(b) for b in books]
    return handler.send_json({"items": items})


def _api_importcfg_apply(handler, body):
    guard = _write_guard(handler)
    if guard:
        return guard
    books, err = _books_for_cfg(body)
    if err:
        return _reply_error(handler, "SH-VALIDATION-003", err, 400)
    changes = []
    skipped = 0
    for b in books:
        prev = _preview_one(b)
        if not prev["changed"]:
            skipped += 1
            continue
        parsed = prev["parsed"]
        fields = {}
        if parsed["title"]:
            fields["title"] = parsed["title"]
        if parsed["author"]:
            fields["author"] = parsed["author"]
        if parsed["series"]:
            fields["series"] = parsed["series"]
        if parsed["series_index"]:
            fields["series_index"] = parsed["series_index"]
        try:
            before, after = _write_meta(b["id"], fields)
            changes.append({"bid": b["id"], "before": before, "after": after})
        except Exception:
            skipped += 1
    undo_id = None
    if changes:
        undo_id = _add_undo("importcfg", "导入配置套用文件名规则", changes)
    return handler.send_json({"ok": True, "changed": len(changes),
                              "undo_id": undo_id, "skipped": skipped})


# --------------------------------------------------------------------------
# 路由分发
# --------------------------------------------------------------------------
def handle(handler, method, path, qs, body):
    if not isinstance(path, str) or not path.startswith("/api/maint/"):
        return False
    return _dispatch(handler, method, path, qs, body)


def _dispatch(handler, method, path, qs, body):

    if method == "GET" and path == "/api/maint/health":
        return _api_health(handler, qs)
    if method == "GET" and path == "/api/maint/tasks":
        return _api_tasks(handler, qs)
    if method == "GET" and path == "/api/maint/tasks/detail":
        return _api_task_detail(handler, qs)
    if method == "GET" and path == "/api/maint/undo/list":
        return _api_undo_list(handler, qs)
    if method == "GET" and path == "/api/maint/importcfg":
        return _api_importcfg_get(handler, qs)

    body = body if isinstance(body, dict) else {}

    if method == "POST" and path == "/api/maint/health/scan":
        return _api_health_scan(handler, body)
    if method == "POST" and path == "/api/maint/tasks/create":
        return _api_task_create(handler, body)
    if method == "POST" and path == "/api/maint/tasks/cancel":
        return _api_task_cancel(handler, body)
    if method == "POST" and path == "/api/maint/tasks/retry":
        return _api_task_retry(handler, body)
    if method == "POST" and path == "/api/maint/tasks/clear":
        return _api_task_clear(handler, body)
    if method == "POST" and path == "/api/maint/repair":
        return _api_repair(handler, body)
    if method == "POST" and path == "/api/maint/undo/apply":
        return _api_undo_apply(handler, body)
    if method == "POST" and path == "/api/maint/importcfg/rules":
        return _api_importcfg_rules(handler, body)
    if method == "POST" and path == "/api/maint/importcfg/preview":
        return _api_importcfg_preview(handler, body)
    if method == "POST" and path == "/api/maint/importcfg/apply":
        return _api_importcfg_apply(handler, body)
    return False


def core_init(core):
    global CORE, _health_report, _health_cache, _undo, _convert_fail, _rules
    CORE = core
    try:
        os.makedirs(CORE.DATA_DIR, exist_ok=True)
        os.makedirs(CORE.COVERS_DIR, exist_ok=True)
    except Exception:
        pass
    _loaded_report = _load_json(_data_path(HEALTH_FILE), None)
    if isinstance(_loaded_report, dict) and "issues" in _loaded_report:
        _health_report = _loaded_report
        _health_report["ready"] = True
    else:
        _health_report = {"ready": False, "summary": {}, "issues": []}
    _health_cache = _load_json(_data_path(HEALTH_CACHE_FILE), {})
    _undo = _load_json(_data_path(UNDO_FILE), {"batches": []})
    _convert_fail = _load_json(_data_path(FAIL_FILE), {})
    _rules = _load_json(_data_path(RULES_FILE), {"rules": [], "updated": 0})

    # 合并内置规则（未自定义过的规则表补齐内置项；已存在的只同步启停）
    existing = {r.get("id"): r for r in _rules.get("rules", []) if isinstance(r, dict)}
    merged = []
    for b in BUILTIN_RULES:
        cur = existing.get(b["id"])
        r = dict(b)
        if cur and isinstance(cur.get("enabled"), bool):
            r["enabled"] = cur["enabled"]
        merged.append(r)
    for r in _rules.get("rules", []):
        if isinstance(r, dict) and not r.get("builtin"):
            merged.append(r)
    _rules["rules"] = merged
    _save_json_atomic(_data_path(RULES_FILE), _rules)

    # 载入任务；重启后残留 running 标记为可重试失败
    persisted = _load_json(_data_path(TASKS_FILE), {"tasks": []})
    _tasks = persisted.get("tasks", []) if isinstance(persisted, dict) else []
    for t in _tasks:
        if t.get("status") == "running":
            t["status"] = "failed"
            t["finished"] = time.time()
            t["result"] = {"error": "服务中断，可重试"}
            for it in t.get("items", []):
                if it.get("status") == "pending":
                    it["status"] = "failed"
                    it["retryable"] = True
    _save_json_atomic(_data_path(TASKS_FILE), {"tasks": _tasks})

    # 守护工作线程（串行）
    t = threading.Thread(target=_worker_loop, name="shuge-maint", daemon=True)
    t.start()
