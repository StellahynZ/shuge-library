# -*- coding: utf-8 -*-
"""星流书阁 · 多文件夹归拢（本地文件夹 → 书库根目录，移动/可撤销）。

由 shuge_extapi 在登录后分发到 /api/gather/**：
    POST /api/gather/preview  扫描多个本机文件夹，生成待归拢清单（只读，不改任何文件）
    POST /api/gather/apply    按预览清单把电子书移动到书库根目录并入库
    GET  /api/gather/jobs     最近归拢任务
    POST /api/gather/undo     按任务记录把文件移回原路径并从书库移除记录

硬约束：
  - 纯标准库、零外联；仅本机管理员可用；
  - 只移动受支持的电子书文件（可选包含压缩包），不碰其他文件；
  - 同名不覆盖：不同内容自动追加 (2)，相同内容跳过；
  - 不扫描当前书库自身、隐藏目录、符号链接、磁盘根目录；
  - 执行前先预览，执行后可在同页撤销；跨盘移动先复制校验再删源；
  - 任务记录放 DATA_DIR/gather/（可清理、不备份），绝不写源目录以外的非目标文件。
"""
import hashlib
import json
import os
import re
import shutil
import threading
import time
import uuid

import shuge_ops as OPS

CORE = None
_LOCK = threading.Lock()

MAX_DIRS = 50
MAX_FILES = 5000
PREVIEW_TTL = 30 * 60
KEEP_PREVIEWS = 20
KEEP_JOBS = 50
SKIP_DIRS = {".git", ".svn", ".hg", "__pycache__", "node_modules", "$RECYCLE.BIN", "System Volume Information"}
_TRACE_TABLES = (
    "bookmarks", "user_book_state", "annotations", "shelf_members",
    "book_layouts", "book_encoding", "book_rules", "reading_log",
)


def core_init(core):
    global CORE
    CORE = core


def _state_dir(*parts):
    d = os.path.join(CORE.DATA_DIR, "gather", *parts)
    os.makedirs(d, exist_ok=True)
    return d


def _err(handler, msg, code="SH-VALIDATION-003", http=400):
    return handler.send_json({"code": code, "error": msg, "message": msg}, http)


def _write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _norm_dir(p):
    s = str(p or "").strip().strip('"').strip("'")
    if not s:
        return ""
    s = os.path.expanduser(s)
    return os.path.abspath(s)


def _is_within(path, parent):
    try:
        a = os.path.normcase(os.path.abspath(path))
        b = os.path.normcase(os.path.abspath(parent))
        return os.path.commonpath([a, b]) == b
    except Exception:
        return False


def _same_file_content(a, b, cache):
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        if a not in cache:
            cache[a] = CORE.file_fingerprint(a)
        if b not in cache:
            cache[b] = CORE.file_fingerprint(b)
        return bool(cache[a]) and cache[a] == cache[b]
    except Exception:
        return False


def _next_name(lib_dir, name, taken):
    stem, ext = os.path.splitext(name)
    cand = name
    k = 2
    while cand in taken or os.path.exists(os.path.join(lib_dir, cand)):
        cand = "%s (%d)%s" % (stem, k, ext)
        k += 1
    return cand


_CN_NUM = "0-9０-９一二三四五六七八九十百千万零〇两"
_GENERIC_STEM_RES = [
    re.compile(r"^第[" + _CN_NUM + r"]+(?:集|册|卷|部|回|章|节|本|话|期|篇|弹|季|部分)?[上下中]?$"),
    re.compile(r"^[" + _CN_NUM + r"]{1,4}$"),
    re.compile(r"^[上下中]册?$"),
    re.compile(r"^卷[" + _CN_NUM + r"]+[上下中]?$"),
    re.compile(r"^(?:vol|volume|part|ep|episode|book|chapter)\.?\s*\d+[上下中]?$", re.I),
    re.compile(r"^(?:序章?|楔子|引子|尾声|后记|番外(?:篇)?)(?:[" + _CN_NUM + r"]+)?$"),
]
_GENERIC_FOLDER_NAMES = {
    "下载", "download", "downloads", "小说", "小说下载", "电子书", "电子书籍", "ebooks", "book", "books",
    "新建文件夹", "new folder", "newfolder", "合集", "整理", "待整理", "资料", "文档", "桌面", "desktop",
    "novels", "novel", "txt", "epub", "files", "file", "我的小说", "小说合集", "书籍",
}


def _norm_key(s):
    return re.sub(r"[\s_\-—·.．,，:：;；()（）\[\]【】《》<>「」\"']+", "", str(s or "")).lower()


def _is_generic_stem(stem):
    s = str(stem or "").strip()
    if not s:
        return True
    s2 = re.sub(r"[（(【\[].*?[)）\]】]", "", s).strip()
    for rx in _GENERIC_STEM_RES:
        if rx.match(s) or (s2 and rx.match(s2)):
            return True
    return False


def _folder_title_for(src, root):
    """为「第一集.txt / 第二本.epub」这类缺少书名的文件，从所在文件夹推断书名。"""
    root_abs = os.path.abspath(root)
    cur = os.path.dirname(os.path.abspath(src))
    try:
        while True:
            base = os.path.basename(cur).strip()
            if base and base not in (".", ".."):
                low = base.lower()
                if low not in _GENERIC_FOLDER_NAMES and not _is_generic_stem(base):
                    return base
            if os.path.normcase(cur) == os.path.normcase(root_abs):
                break
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent
    except Exception:
        pass
    return ""


def _cleanup_old(sub, keep, ttl=None):
    d = _state_dir(sub)
    now = time.time()
    files = []
    for fn in os.listdir(d):
        if not fn.endswith(".json"):
            continue
        p = os.path.join(d, fn)
        try:
            mt = os.path.getmtime(p)
        except OSError:
            continue
        if ttl is not None and now - mt > ttl:
            try:
                os.remove(p)
            except OSError:
                pass
            continue
        files.append((mt, p))
    files.sort(reverse=True)
    for _mt, p in files[keep:]:
        try:
            os.remove(p)
        except OSError:
            pass


def _collect_dirs(body):
    raw = body.get("dirs")
    if isinstance(raw, str):
        raw = raw.splitlines()
    if not isinstance(raw, list):
        raw = []
    dirs, seen = [], set()
    for x in raw[:MAX_DIRS * 2]:
        p = _norm_dir(x)
        if not p:
            continue
        key = os.path.normcase(p)
        if key in seen:
            continue
        seen.add(key)
        if not os.path.isdir(p):
            return None, "文件夹不存在：%s" % p
        if os.path.dirname(p) == p:
            return None, "请不要选择磁盘根目录，请选择具体的下载或小说文件夹：%s" % p
        lib = os.path.abspath(CORE.LIB_DIR)
        if _is_within(p, lib):
            return None, "不能选择当前书库文件夹本身或书库内的目录：%s" % p
        dirs.append(p)
        if len(dirs) >= MAX_DIRS:
            break
    if not dirs:
        return None, "请至少填写一个来源文件夹（每行一个路径）"
    return dirs, ""


def _preview(handler, body):
    if not handler._client_is_this_machine():
        return _err(handler, "文件夹归拢需要读取本机文件夹，只能在星流书阁所在的电脑上操作", "SH-AUTH-003", 403)
    if not CORE.lib_ready():
        return _err(handler, "请先选择书库文件夹")
    dirs, emsg = _collect_dirs(body)
    if emsg:
        return _err(handler, emsg)
    include_arc = bool(body.get("include_archives"))
    lib = os.path.abspath(CORE.LIB_DIR)
    book_exts = set(CORE.BOOK_EXTS)
    arc_exts = set(getattr(CORE, "ARCHIVE_EXTS", set()))
    warnings = []
    found = []
    seen_paths = set()
    for root in dirs:
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False, onerror=lambda e: warnings.append("读取失败：%s" % str(e)[:100])):
            # 跳过隐藏目录、符号链接目录、书库自身、系统/缓存目录
            keep = []
            for dn in sorted(dirnames):
                if dn.startswith(".") or dn in SKIP_DIRS:
                    continue
                full = os.path.join(dirpath, dn)
                if os.path.islink(full):
                    continue
                if _is_within(full, lib):
                    continue
                keep.append(dn)
            dirnames[:] = keep
            for fn in sorted(filenames):
                if fn.startswith(".") or fn.lower().endswith((".tmp", ".part", ".shuge_part")):
                    continue
                full = os.path.join(dirpath, fn)
                if os.path.islink(full) or not os.path.isfile(full):
                    continue
                if _is_within(full, lib):
                    continue
                ext = CORE.book_ext(fn)
                is_book = ext in book_exts
                is_arc = bool(CORE.is_archive_name(fn))
                if not is_book and not (include_arc and (is_arc or ext in arc_exts)):
                    continue
                key = os.path.normcase(os.path.abspath(full))
                if key in seen_paths:
                    continue
                seen_paths.add(key)
                try:
                    st = os.stat(full)
                except OSError as e:
                    warnings.append("无法读取：%s（%s）" % (fn, str(e)[:60]))
                    continue
                found.append({
                    "src": os.path.abspath(full), "name": fn, "ext": ext or CORE.file_ext(fn),
                    "size": st.st_size, "mtime": st.st_mtime,
                    "root": root, "rel": os.path.relpath(full, root).replace("\\", "/"),
                    "kind": "archive" if (is_arc and not is_book) else "book",
                })
                if len(found) >= MAX_FILES:
                    return _err(handler, "找到超过 %d 个可归拢文件，请分批选择文件夹，避免一次移动太多。" % MAX_FILES)
    if not found:
        return _err(handler, "这些文件夹里没有找到可归拢的电子书文件" + ("或压缩包" if include_arc else "（压缩包归拢未勾选）"))

    use_folder_title = bool(body.get("use_folder_title", True))
    items = []
    cache = {}
    taken = set(os.listdir(lib)) if os.path.isdir(lib) else set()
    planned = {}  # dst name -> src path (for batch duplicate check)
    mov_n = skip_n = rename_n = auto_titled_n = 0
    for x in found:
        orig_name = x["name"]
        stem0, ext0 = os.path.splitext(orig_name)
        work_name = orig_name
        auto_title = False
        folder_title = ""
        if use_folder_title and _is_generic_stem(stem0):
            folder_title = _folder_title_for(x["src"], x["root"])
            if folder_title and _norm_key(folder_title) not in _norm_key(stem0):
                work_name = folder_title + " - " + orig_name
                auto_title = True
                auto_titled_n += 1
        safe_name = OPS.safe_filename_part(work_name, 180)
        if safe_name and safe_name != work_name and os.path.splitext(safe_name)[1].lower() == os.path.splitext(work_name)[1].lower():
            work_name = safe_name
        name = work_name
        item = dict(x)
        item.update({"dst_name": name, "name": orig_name, "auto_title": auto_title, "folder_title": folder_title,
                     "renamed": name != orig_name, "conflict": False, "action": "move", "reason": "", "rename_reason": ""})
        if auto_title:
            item["rename_reason"] = "用文件夹名补全书名"
        existing = os.path.join(lib, name)
        if name in taken:
            item["conflict"] = True
            if os.path.isfile(existing) and _same_file_content(x["src"], existing, cache):
                item["action"] = "skip"; item["reason"] = "书库根目录已有相同内容"; skip_n += 1
                items.append(item); continue
            dup_src = planned.get(name)
            if dup_src and _same_file_content(x["src"], dup_src, cache):
                item["action"] = "skip"; item["reason"] = "批内已有相同内容"; skip_n += 1
                items.append(item); continue
            new_name = _next_name(lib, name, taken)
            item["dst_name"] = new_name; item["renamed"] = new_name != orig_name; rename_n += 1
            item["rename_reason"] = ("用文件夹名补全书名 + 同名避让" if auto_title else "同名避让")
            name = new_name
        taken.add(name)
        planned[name] = x["src"]
        item["dst_name"] = name
        item["dst"] = os.path.join(lib, name)
        mov_n += 1
        items.append(item)

    preview_id = "gp_" + time.strftime("%Y%m%d-%H%M%S") + "_" + uuid.uuid4().hex[:6]
    summary = {"dirs": len(dirs), "found": len(found), "movable": mov_n, "skipped": skip_n,
               "renamed": len([x for x in items if x.get("renamed") and x.get("action") == "move"]),
               "auto_titled": auto_titled_n,
               "total_size": sum(x["size"] for x in items if x["action"] == "move")}
    preview = {"id": preview_id, "created": time.time(), "dirs": dirs, "include_archives": include_arc,
               "use_folder_title": use_folder_title,
               "items": items, "summary": summary, "warnings": warnings[:80]}
    with _LOCK:
        _write_json(os.path.join(_state_dir("previews"), preview_id + ".json"), preview)
        _cleanup_old("previews", KEEP_PREVIEWS, PREVIEW_TTL)
    return handler.send_json({
        "ok": True, "preview_id": preview_id, "dirs": dirs, "summary": summary,
        "items": items[:600], "items_total": len(items),
        "warnings": warnings[:40], "target_dir": lib,
    })


def _transfer(src, dst):
    """移动文件：同盘 rename；跨盘先复制校验再删源。返回错误字符串或空串。"""
    if os.path.exists(dst):
        return "目标位置已存在同名文件，已跳过"
    parent = os.path.dirname(dst)
    os.makedirs(parent, exist_ok=True)
    try:
        os.rename(src, dst)
        return ""
    except OSError:
        pass
    tmp = dst + ".shuge_part"
    try:
        if os.path.exists(tmp):
            os.remove(tmp)
        shutil.copy2(src, tmp)
        if os.path.getsize(tmp) != os.path.getsize(src):
            raise IOError("复制后大小不一致")
        os.replace(tmp, dst)
        os.remove(src)
        return ""
    except Exception as e:
        for p in (tmp, dst):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except OSError:
                pass
        return "移动失败：%s" % str(e)[:100]


def _remove_book_record(handler, bid):
    if not bid:
        return
    conn = CORE.db()
    try:
        conn.execute("DELETE FROM books WHERE id=?", (bid,))
        for t in _TRACE_TABLES:
            try:
                conn.execute("DELETE FROM %s WHERE book_id=?" % t, (bid,))
            except Exception:
                pass
        conn.commit()
    finally:
        conn.close()
    try:
        CORE.FTS.invalidate_book(bid)
    except Exception:
        pass


def _apply(handler, body):
    if not handler._client_is_this_machine():
        return _err(handler, "文件夹归拢只能在星流书阁所在的电脑上操作", "SH-AUTH-003", 403)
    if not CORE.lib_ready():
        return _err(handler, "请先选择书库文件夹")
    pid = re.sub(r"[^A-Za-z0-9_\-]", "", str(body.get("preview_id") or ""))
    pfile = os.path.join(_state_dir("previews"), pid + ".json") if pid else ""
    preview = _read_json(pfile) if pfile and os.path.isfile(pfile) else None
    if not preview:
        return _err(handler, "预览已失效，请重新点「先预览」")
    if time.time() - float(preview.get("created") or 0) > PREVIEW_TTL:
        try: os.remove(pfile)
        except OSError: pass
        return _err(handler, "预览已超过 30 分钟，请重新预览后再应用")
    lib = os.path.abspath(CORE.LIB_DIR)
    job_id = "gj_" + time.strftime("%Y%m%d-%H%M%S") + "_" + uuid.uuid4().hex[:6]
    job = {"id": job_id, "created": time.time(), "status": "running", "dirs": preview.get("dirs") or [],
           "entries": [], "skipped": [], "errors": []}
    job_path = os.path.join(_state_dir("jobs"), job_id + ".json")
    with _LOCK:
        _write_json(job_path, job)
    moved = []
    skipped = []
    errors = []
    taken = set(os.listdir(lib)) if os.path.isdir(lib) else set()
    try:
        for item in preview.get("items") or []:
            if item.get("action") != "move":
                skipped.append({"src": item.get("src"), "name": item.get("name"), "reason": item.get("reason") or "已跳过"})
                continue
            src = item.get("src") or ""
            if not os.path.isfile(src):
                errors.append({"src": src, "error": "源文件已不存在"}); continue
            try:
                st = os.stat(src)
            except OSError as e:
                errors.append({"src": src, "error": "无法读取源文件：%s" % str(e)[:80]}); continue
            if item.get("size") is not None and st.st_size != item.get("size"):
                errors.append({"src": src, "error": "源文件在预览后发生变化，已跳过"}); continue
            name = item.get("dst_name") or os.path.basename(src)
            dst = os.path.join(lib, name)
            if os.path.exists(dst) or name in taken:
                # 防止预览后书库出现同名文件：同内容跳过，否则换名
                if os.path.isfile(dst) and _same_file_content(src, dst, {}):
                    skipped.append({"src": src, "name": os.path.basename(src), "reason": "书库根目录已有相同内容"}); continue
                name = _next_name(lib, name, taken)
                dst = os.path.join(lib, name)
            err = _transfer(src, dst)
            if err:
                errors.append({"src": src, "name": os.path.basename(src), "error": err}); continue
            taken.add(name)
            try:
                bid = handler._ingest_created_file(dst, name)
            except Exception as e:
                bid = ""
                errors.append({"src": src, "name": name, "error": "已移动但入库失败：%s" % str(e)[:80]})
            ent = {"src": src, "dst": dst, "name": name, "bid": bid, "size": st.st_size, "mtime": st.st_mtime, "undone": False}
            job["entries"].append(ent)
            moved.append({"name": name, "bid": bid, "src": src, "dst": dst})
            with _LOCK:
                _write_json(job_path, job)
        job["status"] = "done" if not errors else "partial"
        job["skipped"] = skipped[:500]
        job["errors"] = errors[:200]
        with _LOCK:
            _write_json(job_path, job)
            _cleanup_old("jobs", KEEP_JOBS)
        conn = CORE.db()
        try:
            CORE.add_oplog(conn, handler.uid, "gather_apply",
                           "多文件夹归拢：%d 个文件夹 → 移动 %d 本到书库根目录（跳过 %d，失败 %d）" % (
                               len(preview.get("dirs") or []), len(moved), len(skipped), len(errors)))
            conn.commit()
        finally:
            conn.close()
        try:
            os.remove(pfile)
        except OSError:
            pass
        return handler.send_json({"ok": True, "job_id": job_id, "moved": len(moved), "skipped": skipped[:100],
                                  "errors": errors[:100], "entries": moved[:100], "target_dir": lib,
                                  "status": job["status"]})
    except Exception as e:
        job["status"] = "partial"
        job["errors"] = (job.get("errors") or []) + [{"src": "", "error": str(e)[:120]}]
        with _LOCK:
            try: _write_json(job_path, job)
            except Exception: pass
        return handler.send_json({"ok": False, "error": "归拢中断：%s" % str(e)[:120], "message": "归拢中断：%s" % str(e)[:120],
                                  "code": "SH-VALIDATION-003", "job_id": job_id, "moved": len(moved)}, 400)


def _jobs(handler):
    d = _state_dir("jobs")
    out = []
    for fn in sorted(os.listdir(d), reverse=True):
        if not fn.endswith(".json"):
            continue
        j = _read_json(os.path.join(d, fn))
        if not isinstance(j, dict):
            continue
        entries = j.get("entries") or []
        out.append({
            "id": j.get("id"), "created": j.get("created"), "status": j.get("status"),
            "dirs": j.get("dirs") or [], "moved": len([e for e in entries if not e.get("undone")]),
            "total": len(entries), "skipped": len(j.get("skipped") or []), "errors": len(j.get("errors") or []),
            "can_undo": any(not e.get("undone") for e in entries) and j.get("status") in ("done", "partial", "partial_undo"),
        })
        if len(out) >= 20:
            break
    return handler.send_json({"items": out})


def _undo(handler, body):
    if not handler._client_is_this_machine():
        return _err(handler, "归拢撤销只能在星流书阁所在的电脑上操作", "SH-AUTH-003", 403)
    jid = re.sub(r"[^A-Za-z0-9_\-]", "", str(body.get("job_id") or ""))
    jpath = os.path.join(_state_dir("jobs"), jid + ".json") if jid else ""
    job = _read_json(jpath) if jpath and os.path.isfile(jpath) else None
    if not job:
        return _err(handler, "归拢任务不存在")
    if job.get("status") == "undone":
        return _err(handler, "这次归拢已经撤销过了")
    restored, failed = 0, []
    for ent in reversed(job.get("entries") or []):
        if ent.get("undone"):
            continue
        src, dst = ent.get("src") or "", ent.get("dst") or ""
        if not dst or not os.path.isfile(dst):
            failed.append({"name": ent.get("name"), "error": "目标文件已不存在"}); continue
        try:
            st = os.stat(dst)
            if ent.get("size") is not None and st.st_size != ent.get("size"):
                failed.append({"name": ent.get("name"), "error": "文件已被修改，未移回"}); continue
            if src and os.path.exists(src):
                failed.append({"name": ent.get("name"), "error": "原位置已有同名文件，未覆盖"}); continue
            if src:
                os.makedirs(os.path.dirname(src), exist_ok=True)
                err = _transfer(dst, src)
                if err:
                    failed.append({"name": ent.get("name"), "error": err}); continue
            try:
                _remove_book_record(handler, ent.get("bid"))
            except Exception as e:
                # 书库记录没删成功：把文件挪回书库原位，避免“文件已回原处、记录仍指向书库旧路径”的不一致
                rb = _transfer(src, dst) if src else ""
                failed.append({"name": ent.get("name"),
                               "error": "撤销未完成：书库记录移除失败%s（%s）" % ("，文件已放回书库" if not rb else "，且文件放回失败", str(e)[:80])})
                continue
            ent["undone"] = True
            restored += 1
        except Exception as e:
            failed.append({"name": ent.get("name"), "error": str(e)[:100]})
    remaining = [e for e in (job.get("entries") or []) if not e.get("undone")]
    job["status"] = "undone" if not remaining else "partial_undo"
    with _LOCK:
        _write_json(jpath, job)
    conn = CORE.db()
    try:
        CORE.add_oplog(conn, handler.uid, "gather_undo", "撤销多文件夹归拢：移回 %d 本，失败 %d" % (restored, len(failed)))
        conn.commit()
    finally:
        conn.close()
    return handler.send_json({"ok": True, "restored": restored, "failed": failed[:100],
                              "status": job["status"], "remaining": len(remaining)})


def handle(handler, method, path, qs, body):
    if not isinstance(path, str) or not path.startswith("/api/gather/"):
        return False
    if not handler._need_admin():
        return True
    try:
        if path == "/api/gather/preview" and method == "POST":
            _preview(handler, body if isinstance(body, dict) else {}); return True
        if path == "/api/gather/apply" and method == "POST":
            _apply(handler, body if isinstance(body, dict) else {}); return True
        if path == "/api/gather/jobs" and method == "GET":
            _jobs(handler); return True
        if path == "/api/gather/undo" and method == "POST":
            _undo(handler, body if isinstance(body, dict) else {}); return True
        _err(handler, "未知的归拢接口", "SH-SYSTEM-002", 404); return True
    except Exception as e:
        try:
            CORE.log("gather error: %s" % e)
        except Exception:
            pass
        _err(handler, "归拢操作出错：%s" % str(e)[:120], "SH-SYSTEM-001", 500)
        return True
