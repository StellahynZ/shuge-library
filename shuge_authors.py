# -*- coding: utf-8 -*-
"""星流书阁 · 作者水密舱（按作者归档到 书库/作者/<作者>/，可预览/撤销）。

接口（登录后、本机管理员）：
    POST /api/authors_org/preview   扫描书库电子书，计算作者分区目标（只读）
    POST /api/authors_org/apply     按预览移动到 作者/<作者名>/，只更新 relpath，保留书籍 ID/进度/书签/标签
    GET  /api/authors_org/jobs      最近归档任务
    POST /api/authors_org/undo      撤销：移回原路径并还原 relpath

设计：
  - 只移动 kind='book' 的电子书，不碰压缩包、回收站和内部临时文件；
  - 未知作者归入 未知作者/；
  - 作者文件夹名做 Windows 安全规范化（非法字符、保留设备名、过长截断+哈希）；
  - 同名不覆盖，自动追加 (2)；已处于正确作者目录的书跳过；
  - 目录是整理/容错/备份边界的“水密舱”，不拆 library.db / fulltext.db，书籍 ID 保持不变。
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

ROOT_NAME = "作者"
UNKNOWN_AUTHOR = "未知作者"
PREVIEW_TTL = 30 * 60
KEEP_PREVIEWS = 10
KEEP_JOBS = 30
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {"COM%d" % i for i in range(1, 10)} | {"LPT%d" % i for i in range(1, 10)}


def core_init(core):
    global CORE
    CORE = core


def _state_dir(*parts):
    d = os.path.join(CORE.DATA_DIR, "authors_org", *parts)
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


def safe_author_dir(author):
    """把作者名转成安全的文件夹名；未知/空白归入 未知作者。"""
    raw = str(author or "").strip()
    if not raw or raw.lower() in ("unknown", "未知", "佚名", "无名", "匿名", "n/a", "none"):
        raw = UNKNOWN_AUTHOR
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", raw)
    name = re.sub(r"\s+", " ", name).strip(" .")
    name = re.sub(r"^[. ]+", "", name)
    if not name:
        name = UNKNOWN_AUTHOR
    if name.upper() in _RESERVED:
        name = "_" + name
    if len(name) > 48:
        name = name[:38].rstrip(" .") + "_" + hashlib.md5(raw.encode("utf-8", "ignore")).hexdigest()[:6]
    return name or UNKNOWN_AUTHOR


def _safe_book_name(name, ext, bid):
    """保留扩展名的安全文件名；极端长名截断并加短哈希。"""
    base = str(name or "").strip().replace("\\", "/").split("/")[-1]
    stem, e = os.path.splitext(base)
    if not e and ext:
        e = "." + str(ext).lstrip(".")
    stem = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    if not stem:
        stem = "book_" + str(bid or "")[:6]
    if len(stem) > 96:
        stem = stem[:88].rstrip(" .") + "_" + hashlib.md5(stem.encode("utf-8", "ignore")).hexdigest()[:6]
    return stem + e


def _bucket_name(folder):
    """作者首字分桶：ASCII 字母按大写 A-Z，数字归 0-9，中文等按首字本身，其余归 #。"""
    s = str(folder or "").strip()
    if not s:
        return "#"
    ch = s[0]
    if ch.isascii() and ch.isalpha():
        return ch.upper()
    if ch.isdigit():
        return "0-9"
    if ch.isalnum():
        return ch
    return "#"


def _next_rel(lib, folder, name, taken):
    stem, ext = os.path.splitext(name)
    cand = name
    k = 2
    while True:
        rel = ROOT_NAME + "/" + folder + "/" + cand
        key = os.path.normcase(rel)
        if key not in taken and not os.path.exists(os.path.join(lib, *rel.split("/"))):
            taken.add(key)
            return rel
        cand = "%s (%s)%s" % (stem, k, ext)
        k += 1


def _transfer(src, dst):
    if os.path.exists(dst):
        return "目标位置已存在同名文件，已跳过"
    os.makedirs(os.path.dirname(dst), exist_ok=True)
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


def _is_trace_skip(rel):
    rel = str(rel or "").replace("\\", "/")
    if rel.startswith("_书阁回收站/"):
        return True
    return False


def _preview(handler, body):
    if not handler._client_is_this_machine():
        return _err(handler, "按作者归档需要读取本机书库文件夹，只能在星流书阁所在的电脑上操作", "SH-AUTH-003", 403)
    if not CORE.lib_ready():
        return _err(handler, "请先选择书库文件夹")
    bucket_mode = bool(body.get("bucket")) if isinstance(body, dict) else False
    lib = os.path.abspath(CORE.LIB_DIR)
    conn = CORE.db()
    try:
        rows = conn.execute(
            "SELECT id, relpath, name, ext, author, title, size, mtime, COALESCE(missing,0) AS missing "
            "FROM books WHERE COALESCE(missing,0)=0 AND kind='book' ORDER BY COALESCE(author,''), relpath"
        ).fetchall()
    finally:
        conn.close()
    taken = set()
    # 先占住书库里现有全部相对路径，防止目标撞到已有文件（包括内部目录）
    for dirpath, _dirs, files in os.walk(lib):
        for fn in files:
            rel = os.path.relpath(os.path.join(dirpath, fn), lib).replace("\\", "/")
            taken.add(os.path.normcase(rel))

    items = []
    groups = {}
    already = skipped = renamed = missing = 0
    for r in rows:
        relpath = str(r["relpath"] or "").replace("\\", "/")
        if _is_trace_skip(relpath):
            skipped += 1
            continue
        src_abs = os.path.join(lib, *relpath.split("/"))
        if not os.path.isfile(src_abs):
            missing += 1
            continue
        author = str(r["author"] or "").strip()
        folder = safe_author_dir(author)
        bucket = _bucket_name(folder)
        rel_folder = (bucket + "/" + folder) if bucket_mode else folder
        name = _safe_book_name(r["name"] or os.path.basename(relpath), r["ext"], r["id"])
        target_rel = ROOT_NAME + "/" + rel_folder + "/" + name
        if os.path.normcase(target_rel) == os.path.normcase(relpath):
            already += 1
            continue
        # 如果已位于同一作者目录但文件名需要规范化/避让，保留原文件也不强改？
        # 目标路径若被同名文件占用（且不是自己）则改名，不覆盖。
        if os.path.normcase(target_rel) in taken and os.path.normcase(target_rel) != os.path.normcase(relpath):
            new_rel = _next_rel(lib, rel_folder, name, taken)
            if new_rel != target_rel:
                renamed += 1
            target_rel = new_rel
        else:
            taken.add(os.path.normcase(target_rel))
        item = {
            "id": r["id"], "name": os.path.basename(relpath), "title": r["title"] or r["name"] or "",
            "author": author, "author_dir": folder, "bucket": (bucket if bucket_mode else ""),
            "src_rel": relpath, "dst_rel": target_rel,
            "dst_name": target_rel.split("/")[-1], "size": r["size"], "mtime": r["mtime"],
            "renamed": target_rel.split("/")[-1] != os.path.basename(relpath),
        }
        items.append(item)
        g = groups.setdefault(rel_folder, {"author_dir": rel_folder, "authors": set(), "count": 0, "sample": []})
        if author:
            g["authors"].add(author)
        g["count"] += 1
        if len(g["sample"]) < 3:
            g["sample"].append(item["title"] or item["name"])

    preview_id = "ap_" + time.strftime("%Y%m%d-%H%M%S") + "_" + uuid.uuid4().hex[:6]
    group_list = []
    for folder, g in groups.items():
        group_list.append({"author_dir": folder, "authors": sorted(g["authors"])[:3], "count": g["count"], "sample": g["sample"]})
    group_list.sort(key=lambda x: (-x["count"], x["author_dir"]))
    summary = {"authors_total": len(group_list), "books_total": len(rows), "to_move": len(items),
               "already": already, "skipped": skipped, "renamed": renamed, "missing": missing,
               "bucket_mode": bucket_mode}
    preview = {"id": preview_id, "created": time.time(), "items": items, "summary": summary, "groups": group_list,
               "bucket_mode": bucket_mode}
    with _LOCK:
        _write_json(os.path.join(_state_dir("previews"), preview_id + ".json"), preview)
        _cleanup_old("previews", KEEP_PREVIEWS, PREVIEW_TTL)
    return handler.send_json({"ok": True, "preview_id": preview_id, "summary": summary,
                              "groups": group_list[:200], "groups_total": len(group_list),
                              "items": items[:400], "items_total": len(items), "target_root": ROOT_NAME,
                              "bucket_mode": bucket_mode})


def _apply(handler, body):
    if not handler._client_is_this_machine():
        return _err(handler, "按作者归档只能在星流书阁所在的电脑上操作", "SH-AUTH-003", 403)
    if not CORE.lib_ready():
        return _err(handler, "请先选择书库文件夹")
    pid = re.sub(r"[^A-Za-z0-9_\-]", "", str(body.get("preview_id") or ""))
    pfile = os.path.join(_state_dir("previews"), pid + ".json") if pid else ""
    preview = _read_json(pfile) if pfile and os.path.isfile(pfile) else None
    if not preview:
        return _err(handler, "预览已失效，请重新点「预览按作者归档」")
    if time.time() - float(preview.get("created") or 0) > PREVIEW_TTL:
        try: os.remove(pfile)
        except OSError: pass
        return _err(handler, "预览已超过 30 分钟，请重新预览后再应用")
    lib = os.path.abspath(CORE.LIB_DIR)
    job_id = "aj_" + time.strftime("%Y%m%d-%H%M%S") + "_" + uuid.uuid4().hex[:6]
    job = {"id": job_id, "created": time.time(), "status": "running", "entries": [], "errors": []}
    jpath = os.path.join(_state_dir("jobs"), job_id + ".json")
    with _LOCK:
        _write_json(jpath, job)
    moved, errors = [], []
    try:
        for it in preview.get("items") or []:
            src_rel, dst_rel = it.get("src_rel") or "", it.get("dst_rel") or ""
            bid = it.get("id") or ""
            src = os.path.join(lib, *src_rel.split("/")) if src_rel else ""
            dst = os.path.join(lib, *dst_rel.split("/")) if dst_rel else ""
            if not bid or not src or not dst:
                continue
            if not os.path.isfile(src):
                errors.append({"id": bid, "name": it.get("name"), "error": "源文件已不存在"}); continue
            try:
                st = os.stat(src)
            except OSError as e:
                errors.append({"id": bid, "name": it.get("name"), "error": "无法读取源文件：%s" % str(e)[:80]}); continue
            if it.get("size") is not None and st.st_size != it.get("size"):
                errors.append({"id": bid, "name": it.get("name"), "error": "源文件在预览后发生变化，已跳过"}); continue
            if os.path.exists(dst):
                errors.append({"id": bid, "name": it.get("name"), "error": "目标路径已存在同名文件，已跳过"}); continue
            err = _transfer(src, dst)
            if err:
                errors.append({"id": bid, "name": it.get("name"), "error": err}); continue
            conn = CORE.db()
            try:
                conn.execute("UPDATE books SET relpath=?, name=? WHERE id=?", (dst_rel, dst_rel.split("/")[-1], bid))
                conn.commit()
            except Exception as e:
                # 数据库更新失败：把文件挪回去，避免书库记录找不到文件
                try:
                    _transfer(dst, src)
                except Exception:
                    pass
                errors.append({"id": bid, "name": it.get("name"), "error": "更新书库记录失败：%s" % str(e)[:80]}); continue
            finally:
                conn.close()
            ent = {"id": bid, "name": dst_rel.split("/")[-1], "src_rel": src_rel, "dst_rel": dst_rel, "undone": False}
            job["entries"].append(ent)
            moved.append({"id": bid, "name": ent["name"], "author_dir": it.get("author_dir"), "dst_rel": dst_rel})
            with _LOCK:
                _write_json(jpath, job)
        job["status"] = "done" if not errors else "partial"
        job["errors"] = errors[:200]
        with _LOCK:
            _write_json(jpath, job)
            _cleanup_old("jobs", KEEP_JOBS)
        conn = CORE.db()
        try:
            CORE.add_oplog(conn, handler.uid, "author_org",
                           "按作者归档（作者水密舱）：移动 %d 本，失败 %d" % (len(moved), len(errors)))
            conn.commit()
        finally:
            conn.close()
        try: os.remove(pfile)
        except OSError: pass
        return handler.send_json({"ok": True, "job_id": job_id, "moved": len(moved), "errors": errors[:100],
                                  "entries": moved[:120], "status": job["status"], "target_root": ROOT_NAME})
    except Exception as e:
        job["status"] = "partial"
        job["errors"] = (job.get("errors") or []) + [{"name": "", "error": str(e)[:120]}]
        with _LOCK:
            try: _write_json(jpath, job)
            except Exception: pass
        return handler.send_json({"ok": False, "error": "归档中断：%s" % str(e)[:120], "message": "归档中断：%s" % str(e)[:120],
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
        out.append({"id": j.get("id"), "created": j.get("created"), "status": j.get("status"),
                    "moved": len([e for e in entries if not e.get("undone")]), "total": len(entries),
                    "errors": len(j.get("errors") or []),
                    "can_undo": any(not e.get("undone") for e in entries) and j.get("status") in ("done", "partial", "partial_undo")})
        if len(out) >= 20:
            break
    return handler.send_json({"items": out})


def _undo(handler, body):
    if not handler._client_is_this_machine():
        return _err(handler, "撤销按作者归档只能在星流书阁所在的电脑上操作", "SH-AUTH-003", 403)
    jid = re.sub(r"[^A-Za-z0-9_\-]", "", str(body.get("job_id") or ""))
    jpath = os.path.join(_state_dir("jobs"), jid + ".json") if jid else ""
    job = _read_json(jpath) if jpath and os.path.isfile(jpath) else None
    if not job:
        return _err(handler, "归档任务不存在")
    if job.get("status") == "undone":
        return _err(handler, "这次归档已经撤销过了")
    lib = os.path.abspath(CORE.LIB_DIR)
    restored, failed = 0, []
    for ent in reversed(job.get("entries") or []):
        if ent.get("undone"):
            continue
        src_rel, dst_rel, bid = ent.get("src_rel") or "", ent.get("dst_rel") or "", ent.get("id") or ""
        src = os.path.join(lib, *src_rel.split("/")) if src_rel else ""
        dst = os.path.join(lib, *dst_rel.split("/")) if dst_rel else ""
        if not dst or not os.path.isfile(dst):
            failed.append({"name": ent.get("name"), "error": "目标文件已不存在"}); continue
        if not src or os.path.exists(src):
            failed.append({"name": ent.get("name"), "error": "原位置已有同名文件，未覆盖"}); continue
        err = _transfer(dst, src)
        if err:
            failed.append({"name": ent.get("name"), "error": err}); continue
        conn = CORE.db()
        try:
            conn.execute("UPDATE books SET relpath=?, name=? WHERE id=?", (src_rel, src_rel.split("/")[-1], bid))
            conn.commit()
        except Exception as e:
            try:
                _transfer(src, dst)
            except Exception:
                pass
            failed.append({"name": ent.get("name"), "error": "还原书库记录失败：%s" % str(e)[:80]}); continue
        finally:
            conn.close()
        ent["undone"] = True
        restored += 1
    remaining = [e for e in (job.get("entries") or []) if not e.get("undone")]
    job["status"] = "undone" if not remaining else "partial_undo"
    with _LOCK:
        _write_json(jpath, job)
    conn = CORE.db()
    try:
        CORE.add_oplog(conn, handler.uid, "author_org_undo",
                       "撤销按作者归档：移回 %d 本，失败 %d" % (restored, len(failed)))
        conn.commit()
    finally:
        conn.close()
    return handler.send_json({"ok": True, "restored": restored, "failed": failed[:100],
                              "status": job["status"], "remaining": len(remaining)})


def handle(handler, method, path, qs, body):
    if not isinstance(path, str) or not path.startswith("/api/authors_org/"):
        return False
    if not handler._need_admin():
        return True
    try:
        if path == "/api/authors_org/preview" and method == "POST":
            _preview(handler, body if isinstance(body, dict) else {}); return True
        if path == "/api/authors_org/apply" and method == "POST":
            _apply(handler, body if isinstance(body, dict) else {}); return True
        if path == "/api/authors_org/jobs" and method == "GET":
            _jobs(handler); return True
        if path == "/api/authors_org/undo" and method == "POST":
            _undo(handler, body if isinstance(body, dict) else {}); return True
        _err(handler, "未知的作者归档接口", "SH-SYSTEM-002", 404); return True
    except Exception as e:
        try:
            CORE.log("authors_org error: %s" % e)
        except Exception:
            pass
        _err(handler, "作者归档出错：%s" % str(e)[:120], "SH-SYSTEM-001", 500)
        return True
