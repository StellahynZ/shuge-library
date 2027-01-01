# -*- coding: utf-8 -*-
"""星流书阁 · 全量迭代模块（Phase 2–4 后端能力，纯标准库、零外联）。

覆盖：
  - 私人读后记与评分（book_review，按用户隔离）
  - 作者别名合并（author_alias，只影响展示/筛选/搜索/作者视图，不改 books.author）
  - 书库对账报告 / 手动重连 / 记录移除（可撤销）
  - 空间账本（只读）与可撤销的“空回收站”（移动到暂存区，不永久删除）
  - TXT 排版诊所（结构诊断 + 预览 + 另存新文件，不改原书）
  - 选书随身包（zip 导出 / 安全导入 / 合并进度 / 撤销）
"""
import hashlib
import json
import os
import re
import shutil
import threading
import time
import uuid
import zipfile

CORE = None
_LOCK = threading.Lock()
MAX_PORTABLE_UNCOMP = 512 * 1024 * 1024
MAX_PORTABLE_FILE = 300 * 1024 * 1024
MAX_PORTABLE_ENTRIES = 3000
MAX_CLINIC_BYTES = 32 * 1024 * 1024
JOB_KEEP = 60


def core_init(core):
    global CORE
    CORE = core


def ensure_tables(conn):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS book_review (
            user_id INTEGER NOT NULL,
            book_id TEXT NOT NULL,
            rating INTEGER DEFAULT 0,
            note TEXT DEFAULT '',
            updated REAL DEFAULT 0,
            PRIMARY KEY (user_id, book_id)
        );
        CREATE TABLE IF NOT EXISTS author_alias (
            alias_norm TEXT PRIMARY KEY,
            alias TEXT DEFAULT '',
            main_norm TEXT DEFAULT '',
            main TEXT DEFAULT '',
            created REAL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_review_book ON book_review(book_id);
        """
    )


def _send(handler, obj, code=200):
    try:
        handler.send_json(obj, code)
    except Exception:
        pass


def _err(handler, msg, code=400, ec="SH-VALIDATION-003"):
    return handler.send_json({"error": msg, "message": msg, "code": ec}, code)


def _iter_jobs_path():
    d = os.path.join(CORE.DATA_DIR, "iteration")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "jobs.json")


def _jobs_load():
    try:
        with open(_iter_jobs_path(), "r", encoding="utf-8") as f:
            arr = json.load(f)
        return arr if isinstance(arr, list) else []
    except Exception:
        return []


def _jobs_save(arr):
    p = _iter_jobs_path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(arr[:JOB_KEEP], f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def _job_add(kind, summary, data, undoable=True):
    jid = "it_" + time.strftime("%Y%m%d-%H%M%S") + "_" + uuid.uuid4().hex[:6]
    arr = _jobs_load()
    job = {"id": jid, "ts": time.time(), "kind": kind, "summary": summary, "undoable": bool(undoable),
           "undone": False, "data": data}
    arr.insert(0, job)
    with _LOCK:
        _jobs_save(arr)
    return jid


def _job_get(jid):
    for j in _jobs_load():
        if j.get("id") == jid:
            return j
    return None


def _job_mark(jid, undone=True):
    arr = _jobs_load()
    for j in arr:
        if j.get("id") == jid:
            j["undone"] = bool(undone)
    with _LOCK:
        _jobs_save(arr)


def _recent_jobs(kinds=None, n=12):
    out = []
    for j in _jobs_load():
        if kinds and j.get("kind") not in kinds:
            continue
        out.append({k: j.get(k) for k in ("id", "ts", "kind", "summary", "undoable", "undone")})
        if len(out) >= n:
            break
    return out


# ==========================================================================
# 读后记与评分
# ==========================================================================
def get_review(core, uid, bid):
    conn = core.db()
    try:
        r = conn.execute("SELECT rating, note, updated FROM book_review WHERE user_id=? AND book_id=?",
                         (uid, bid)).fetchone()
        if not r:
            return {"rating": 0, "note": "", "updated": 0}
        return {"rating": int(r["rating"] or 0), "note": str(r["note"] or ""), "updated": float(r["updated"] or 0)}
    except Exception:
        return {"rating": 0, "note": "", "updated": 0}
    finally:
        conn.close()


def reviews_map(core, uid):
    conn = core.db()
    try:
        return {r["book_id"]: {"rating": int(r["rating"] or 0), "note": str(r["note"] or ""),
                               "updated": float(r["updated"] or 0)}
                for r in conn.execute("SELECT book_id, rating, note, updated FROM book_review WHERE user_id=?", (uid,))}
    except Exception:
        return {}
    finally:
        conn.close()


def _api_review_get(handler, qs):
    bid = (qs.get("book_id", [""])[0] or "").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{6,16}", bid):
        return _err(handler, "书籍 ID 无效")
    conn = CORE.db()
    try:
        ok = conn.execute("SELECT 1 FROM books WHERE id=? AND COALESCE(missing,0)=0", (bid,)).fetchone()
    finally:
        conn.close()
    if not ok:
        return _err(handler, "书籍不存在", 404, "SH-BOOK-001")
    return handler.send_json({"ok": True, "review": get_review(CORE, handler.uid, bid)})


def _api_review_save(handler, body):
    if handler.role == "guest":
        return _err(handler, "访客只能阅读，不能写读后记", 403, "SH-AUTH-001")
    bid = str(body.get("book_id") or "").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{6,16}", bid):
        return _err(handler, "书籍 ID 无效")
    try:
        rating = int(body.get("rating") or 0)
    except Exception:
        rating = -1
    if rating < 0 or rating > 5:
        return _err(handler, "评分需要是 0–5 星")
    note = body.get("note")
    note = str(note if note is not None else "").strip()
    if len(note) > 5000:
        return _err(handler, "读后记太长了（最多 5000 字）")
    conn = CORE.db()
    try:
        if not conn.execute("SELECT 1 FROM books WHERE id=? AND COALESCE(missing,0)=0", (bid,)).fetchone():
            return _err(handler, "书籍不存在", 404, "SH-BOOK-001")
        now = time.time()
        if rating == 0 and not note:
            conn.execute("DELETE FROM book_review WHERE user_id=? AND book_id=?", (handler.uid, bid))
        else:
            conn.execute(
                "INSERT INTO book_review (user_id, book_id, rating, note, updated) VALUES (?,?,?,?,?) "
                "ON CONFLICT(user_id, book_id) DO UPDATE SET rating=excluded.rating, note=excluded.note, updated=excluded.updated",
                (handler.uid, bid, rating, note, now))
        CORE.add_oplog(conn, handler.uid, "review", "保存读后记/评分：%s（%d 星）" % (bid, rating))
        conn.commit()
    finally:
        conn.close()
    return handler.send_json({"ok": True, "review": get_review(CORE, handler.uid, bid)})


# ==========================================================================
# 作者别名合并
# ==========================================================================
def author_norm(name):
    return re.sub(r"\s+", " ", str(name or "").strip()).casefold()


def alias_rows(conn):
    try:
        rows = conn.execute("SELECT alias_norm, alias, main_norm, main, created FROM author_alias ORDER BY created DESC").fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


def alias_map(conn):
    out = {}
    for r in alias_rows(conn):
        if r.get("alias_norm") and r.get("main_norm"):
            out[r["alias_norm"]] = r
    return out


def resolve_author(name, amap):
    raw = re.sub(r"\s+", " ", str(name or "").strip())
    if not raw or not amap:
        return raw
    key = author_norm(raw)
    seen = set()
    cur = raw
    changed = False
    while key in amap and key not in seen:
        seen.add(key)
        r = amap[key]
        cur = str(r.get("main") or "").strip() or cur
        changed = True
        key = str(r.get("main_norm") or author_norm(cur))
    return cur if changed else raw


def normalize_book_authors(books, amap):
    if not amap:
        return books
    for b in books:
        raw = b.get("author") or ""
        if raw:
            main = resolve_author(raw, amap)
            if main != raw:
                b["author_raw"] = raw
                b["author"] = main
    return books


def aliases_for_main(conn, main):
    key = author_norm(main)
    out = set()
    for r in alias_rows(conn):
        if r.get("main_norm") == key and r.get("alias"):
            out.add(r["alias"])
    return out


def _api_alias_list(handler):
    conn = CORE.db()
    try:
        items = alias_rows(conn)
    finally:
        conn.close()
    return handler.send_json({"ok": True, "items": items})


def _api_alias_save(handler, body):
    if not handler._need_admin():
        return
    alias = re.sub(r"\s+", " ", str(body.get("alias") or "").strip())
    main = re.sub(r"\s+", " ", str(body.get("main") or "").strip())
    if not alias or not main:
        return _err(handler, "请填写别名和要合并到的作者名")
    if len(alias) > 80 or len(main) > 80:
        return _err(handler, "作者名太长了（最多 80 字）")
    an, mn = author_norm(alias), author_norm(main)
    if an == mn:
        return _err(handler, "别名不能和主作者名相同")
    conn = CORE.db()
    try:
        amap = alias_map(conn)
        # 目标若本身是别名，归一到最终主作者
        final_main = resolve_author(main, amap)
        final_norm = author_norm(final_main)
        if final_norm == an:
            return _err(handler, "这会把作者合并到自己，已拒绝")
        # 防止环形映射：沿 main 链走一遍
        seen = {an}
        k = final_norm
        while k in amap and k not in seen:
            seen.add(k)
            k = str(amap[k].get("main_norm") or "")
        if k in seen and k != final_norm:
            return _err(handler, "别名映射存在循环，已拒绝")
        conn.execute(
            "INSERT INTO author_alias (alias_norm, alias, main_norm, main, created) VALUES (?,?,?,?,?) "
            "ON CONFLICT(alias_norm) DO UPDATE SET alias=excluded.alias, main_norm=excluded.main_norm, main=excluded.main, created=excluded.created",
            (an, alias, final_norm, final_main, time.time()))
        CORE.add_oplog(conn, handler.uid, "author_alias", "作者别名合并：%s → %s" % (alias, final_main))
        conn.commit()
    finally:
        conn.close()
    return handler.send_json({"ok": True, "alias": alias, "main": final_main})


def _api_alias_delete(handler, body):
    if not handler._need_admin():
        return
    raw = str(body.get("alias") or body.get("alias_norm") or "").strip()
    if not raw:
        return _err(handler, "缺少要删除的别名")
    an = author_norm(raw)
    conn = CORE.db()
    try:
        cur = conn.execute("DELETE FROM author_alias WHERE alias_norm=?", (an,))
        CORE.add_oplog(conn, handler.uid, "author_alias_del", "撤销作者别名合并：%s" % raw)
        conn.commit()
        deleted = cur.rowcount
    finally:
        conn.close()
    return handler.send_json({"ok": True, "deleted": deleted})


# ==========================================================================
# 书库对账 / 手动重连 / 记录移除
# ==========================================================================
def _reconcile_path():
    return os.path.join(CORE.DATA_DIR, "reconcile_report.json")


def record_scan_reconcile(reconnected=None, ambiguous=None, removed=0):
    try:
        obj = {"ts": time.time(), "auto_reconnected": reconnected or [], "ambiguous": ambiguous or [],
               "removed_marked": int(removed or 0)}
        p = _reconcile_path()
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    except Exception:
        pass


def _last_reconcile():
    try:
        with open(_reconcile_path(), "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _title_similar(a, b):
    a = re.sub(r"\s+|[\-_:：·,，。.!！?？()（）《》\[\]【】]", "", str(a or "")).lower()
    b = re.sub(r"\s+|[\-_:：·,，。.!！?？()（）《》\[\]【】]", "", str(b or "")).lower()
    if not a or not b:
        return False
    if a == b:
        return True
    if len(a) >= 4 and len(b) >= 4 and (a[:4] == b[:4] or a[:4] in b or b[:4] in a):
        return True
    return False


def _api_reconcile_report(handler):
    conn = CORE.db()
    try:
        missing_rows = conn.execute(
            "SELECT id, relpath, name, ext, title, author, size, mtime, COALESCE(fp,'') AS fp, "
            "COALESCE(description,'') AS description FROM books WHERE COALESCE(missing,0)=1 ORDER BY added DESC").fetchall()
        active_rows = conn.execute(
            "SELECT id, relpath, name, ext, title, author, size, COALESCE(fp,'') AS fp FROM books "
            "WHERE COALESCE(missing,0)=0 AND kind='book'").fetchall()
    finally:
        conn.close()
    missing = []
    for r in missing_rows:
        missing.append({"id": r["id"], "title": r["title"] or r["name"] or "", "author": r["author"] or "",
                        "ext": r["ext"] or "", "relpath": r["relpath"] or "", "size": int(r["size"] or 0),
                        "fp": r["fp"] or ""})
    active = [dict(r) for r in active_rows]
    cands = []
    for m in missing:
        best = []
        for a in active:
            reasons = []
            if m["fp"] and a.get("fp") and m["fp"] == a["fp"]:
                reasons.append("内容指纹相同")
            elif m["size"] and a.get("size") and int(m["size"]) == int(a["size"]) and _title_similar(m["title"], a.get("title") or a.get("name")):
                reasons.append("大小相同且书名相似")
            if reasons:
                best.append({"book_id": a["id"], "title": a.get("title") or a.get("name") or "",
                             "relpath": a.get("relpath") or "", "reasons": reasons,
                             "confidence": 0.95 if "内容指纹相同" in reasons else 0.6})
        if best:
            best.sort(key=lambda x: -x["confidence"])
            cands.append({"missing_id": m["id"], "missing_title": m["title"], "candidates": best[:3]})
    last = _last_reconcile()
    return handler.send_json({"ok": True, "generated_at": time.time(), "last_scan": last,
                              "auto_reconnected": last.get("auto_reconnected") or [],
                              "ambiguous": last.get("ambiguous") or [],
                              "missing": missing, "candidates": cands,
                              "jobs": _recent_jobs(("reconcile_relink", "reconcile_remove"))})


def _safe_rel_for_copy(handler, src):
    lib = os.path.abspath(CORE.LIB_DIR)
    src_abs = os.path.abspath(src)
    try:
        common = os.path.commonpath([lib, src_abs])
    except Exception:
        common = ""
    if common == lib and os.path.isfile(src_abs):
        rel = os.path.relpath(src_abs, lib).replace("\\", "/")
        if rel and not rel.startswith("..") and "/" not in rel.split("/")[0][:1] or rel:
            # 已位于书库内：直接登记（内部目录也可以，只要是普通文件）
            parts = rel.split("/")
            if ".." not in parts and not rel.startswith("/") and ":" not in rel.split("/")[0]:
                return rel, None, True
    if not os.path.isfile(src_abs):
        return None, "找不到这个文件", False
    if os.path.getsize(src_abs) > 600 * 1024 * 1024:
        return None, "文件超过 600MB 上限", False
    base = os.path.basename(src_abs)
    ext_ = os.path.splitext(base)[1].lstrip(".").lower()
    if ext_ not in [str(x).lower() for x in CORE.BOOK_EXTS]:
        return None, "不支持的文件类型：.%s" % ext_, False
    updir = os.path.join(CORE.LIB_DIR, CORE.UPLOAD_DIRNAME)
    os.makedirs(updir, exist_ok=True)
    stem, ext = os.path.splitext(base)
    name = base
    k = 2
    while os.path.exists(os.path.join(updir, name)):
        name = "%s (%d)%s" % (stem, k, ext)
        k += 1
    dst = os.path.join(updir, name)
    tmp = dst + ".shuge_part"
    try:
        shutil.copyfile(src_abs, tmp)
        os.replace(tmp, dst)
    except Exception as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return None, "复制文件失败：%s" % str(e)[:100], False
    return CORE.UPLOAD_DIRNAME + "/" + name, None, False


def _api_reconcile_relink(handler, body):
    if not handler._need_admin():
        return
    if not handler._client_is_this_machine():
        return _err(handler, "手动重连需要读取本机文件，只能在星流书阁所在的电脑上操作", 403, "SH-AUTH-003")
    bid = str(body.get("book_id") or "").strip()
    src = str(body.get("path") or "").strip().strip('"')
    if not re.fullmatch(r"[0-9a-fA-F]{6,16}", bid) or not src:
        return _err(handler, "请选择一本失踪的书并填写它的新位置")
    conn = CORE.db()
    try:
        old = conn.execute("SELECT * FROM books WHERE id=? AND COALESCE(missing,0)=1", (bid,)).fetchone()
    finally:
        conn.close()
    if not old:
        return _err(handler, "这本书不在失踪列表里（可能已恢复或已处理）", 404, "SH-BOOK-001")
    if not os.path.isabs(src):
        return _err(handler, "请填写文件的绝对路径（例如 D:\\备份\\小说.txt）")
    rel, err, in_lib = _safe_rel_for_copy(handler, src)
    if err:
        return _err(handler, err)
    full = os.path.join(CORE.LIB_DIR, *rel.split("/"))
    try:
        st = os.stat(full)
        r = CORE.parse_book_item(bid, full, rel, st.st_size, st.st_mtime)
    except Exception:
        r = None
    conn = CORE.db()
    try:
        if r:
            conn.execute(
                """UPDATE books SET relpath=?, name=?, ext=?, kind=?, size=?, mtime=?, title=?, author=?,
                   series=?, chapters=?, wc=?, has_cover=?, meta=?, missing=0, fp=?, description=?, publisher=?,
                   language=? WHERE id=?""",
                (r["relpath"], r["name"], r["ext"], r["kind"], r["size"], r["mtime"], r["title"], r["author"],
                 r["series"], r["chapters"], r["wc"], r["has_cover"], r["meta"], r["fp"], r["description"],
                 r["publisher"], r["language"], bid))
        else:
            fp = CORE.file_fingerprint(full)
            conn.execute("UPDATE books SET relpath=?, name=?, missing=0, fp=?, size=?, mtime=? WHERE id=?",
                         (rel, os.path.basename(full), fp, st.st_size, st.st_mtime, bid))
        job_id = _job_add("reconcile_relink", "找回《%s》：%s → %s" % (old["title"] or old["name"], old["relpath"], rel),
                          {"book_id": bid, "old_relpath": old["relpath"], "old_name": old["name"],
                           "new_relpath": rel, "copied": not in_lib, "abs": full})
        CORE.add_oplog(conn, handler.uid, "reconcile_relink", "手动重连《%s》→ %s" % (old["title"] or old["name"], rel))
        conn.commit()
    finally:
        conn.close()
    try:
        CORE.FTS.invalidate_book(bid)
    except Exception:
        pass
    return handler.send_json({"ok": True, "job_id": job_id, "book_id": bid, "relpath": rel,
                              "message": "已找回并保留原来的书籍 ID、进度、书签与批注"})


def _api_reconcile_remove(handler, body):
    if not handler._need_admin():
        return
    bid = str(body.get("book_id") or "").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{6,16}", bid):
        return _err(handler, "书籍 ID 无效")
    conn = CORE.db()
    try:
        old = conn.execute("SELECT id, title, name, relpath FROM books WHERE id=? AND COALESCE(missing,0)=1", (bid,)).fetchone()
        if not old:
            return _err(handler, "这本书不在失踪列表里", 404, "SH-BOOK-001")
        conn.execute("UPDATE books SET missing=2 WHERE id=? AND COALESCE(missing,0)=1", (bid,))
        job_id = _job_add("reconcile_remove", "移除失踪书记录：《%s》" % (old["title"] or old["name"]),
                          {"book_id": bid})
        CORE.add_oplog(conn, handler.uid, "reconcile_remove", "移除失踪书记录：%s" % (old["title"] or old["name"]))
        conn.commit()
    finally:
        conn.close()
    return handler.send_json({"ok": True, "job_id": job_id, "book_id": bid})


def _api_reconcile_undo(handler, body):
    if not handler._need_admin():
        return
    jid = str(body.get("job_id") or "").strip()
    job = _job_get(jid)
    if not job or job.get("kind") not in ("reconcile_relink", "reconcile_remove"):
        return _err(handler, "找不到可撤销的对账操作", 404, "SH-SYSTEM-002")
    if job.get("undone"):
        return _err(handler, "这次操作已经撤销过了")
    d = job.get("data") or {}
    conn = CORE.db()
    try:
        if job["kind"] == "reconcile_relink":
            bid = d.get("book_id") or ""
            if d.get("copied"):
                try:
                    if os.path.isfile(d.get("abs") or ""):
                        os.remove(d["abs"])
                except OSError:
                    pass
            old_rel = d.get("old_relpath") or ""
            conflict = conn.execute("SELECT id FROM books WHERE relpath=? AND id!=?", (old_rel, bid)).fetchone()
            if not conflict:
                conn.execute("UPDATE books SET relpath=?, name=?, missing=1 WHERE id=?",
                             (old_rel, d.get("old_name") or os.path.basename(old_rel), bid))
            else:
                conn.execute("UPDATE books SET missing=1 WHERE id=?", (bid,))
        else:
            conn.execute("UPDATE books SET missing=1 WHERE id=? AND COALESCE(missing,0)=2", (d.get("book_id") or "",))
        CORE.add_oplog(conn, handler.uid, "reconcile_undo", "撤销对账操作：%s" % job.get("summary"))
        conn.commit()
    finally:
        conn.close()
    _job_mark(jid, True)
    return handler.send_json({"ok": True, "job_id": jid})


# ==========================================================================
# 空间账本 / 可撤销清空回收站
# ==========================================================================
def _path_size(path):
    total = 0
    files = 0
    if os.path.isfile(path):
        try:
            return os.path.getsize(path), 1
        except OSError:
            return 0, 0
    if not os.path.isdir(path):
        return 0, 0
    for root, dirs, fs in os.walk(path, followlinks=False):
        dirs[:] = [x for x in dirs if not os.path.islink(os.path.join(root, x))]
        for fn in fs:
            p = os.path.join(root, fn)
            try:
                if os.path.islink(p):
                    continue
                total += os.path.getsize(p)
                files += 1
            except OSError:
                pass
    return total, files


def _api_storage_ledger(handler):
    data = CORE.DATA_DIR
    lib = CORE.LIB_DIR
    items = []

    def add(key, label, path, note="", protected=False, clearable=False):
        b, n = _path_size(path)
        items.append({"key": key, "label": label, "bytes": int(b), "files": int(n), "note": note,
                      "protected": bool(protected), "clearable": bool(clearable), "path": os.path.basename(path) if path else ""})

    # 书库
    lib_visible = 0
    lib_files = 0
    hidden_dirs = []
    if lib and os.path.isdir(lib):
        for ent in os.scandir(lib):
            if ent.is_dir(follow_symlinks=False):
                nm = ent.name
                if nm == CORE.QUARANTINE_DIRNAME:
                    add("trash", "书阁回收站", ent.path, "可安全清空并撤销（文件暂移到 data/trash_hold）", protected=True, clearable=True)
                elif nm.startswith("_") or nm.startswith("."):
                    b, n = _path_size(ent.path)
                    hidden_dirs.append((nm, b, n))
                else:
                    b, n = _path_size(ent.path)
                    lib_visible += b; lib_files += n
            elif ent.is_file(follow_symlinks=False):
                try:
                    lib_visible += ent.stat(follow_symlinks=False).st_size; lib_files += 1
                except OSError:
                    pass
    items.insert(0, {"key": "library_visible", "label": "书库原书（可见书架）", "bytes": lib_visible, "files": lib_files,
                     "note": "原始电子书留在你的书库目录", "protected": True, "clearable": False, "path": ""})
    for nm, b, n in sorted(hidden_dirs, key=lambda x: -x[1]):
        add("lib_" + nm, "书库内部目录：" + nm, os.path.join(lib, nm), "由导入/转换自动生成", protected=True)
    # data 子目录
    data_specs = [
        ("covers", "封面缓存", os.path.join(data, "covers"), "删掉后会按需重新生成", False),
        ("backups_full", "完整备份", CORE.FULL_BACKUP_DIR, "包含数据库/配置，清理前请确认", True),
        ("backups_epub", "EPUB 备份", CORE.EPUB_BACKUP_DIR, "EPUB 编辑前自动备份", True),
        ("backups_txt", "TXT 备份", CORE.TXT_BACKUP_DIR, "TXT 整理前自动备份", True),
        ("logs", "日志", os.path.join(data, "logs"), "排障用日志", False),
        ("comic_cache", "漫画解压缓存", os.path.join(data, "comic_cache"), "可重新解压生成", False),
        ("rules", "规则与密码字典", os.path.join(data, "rules"), "用户配置，受保护", True),
        ("cache", "引擎缓存", os.path.join(data, "cache"), "可重建缓存", False),
    ]
    ft_b = 0; ft_n = 0
    for fn in ("fulltext.db", "fulltext.db-wal", "fulltext.db-shm"):
        p = os.path.join(data, fn)
        b, n = _path_size(p)
        ft_b += b; ft_n += n
    items.append({"key": "fulltext", "label": "全文索引库", "bytes": int(ft_b), "files": int(ft_n),
                  "note": "可重建（整理中心 → 全文搜索索引）", "protected": False, "clearable": False, "path": "fulltext.db"})
    for key, label, path, note, protected in data_specs:
        add(key, label, path, note, protected=protected)
    # 其余 data 文件（不包含上面列出的和迭代临时目录）
    known = {os.path.abspath(os.path.join(data, x)) for x in ("covers", "backups", "logs", "comic_cache", "rules", "cache", "fulltext.db", "fulltext.db-wal", "fulltext.db-shm", "library.db", "library.db-wal", "library.db-shm", "trash_hold", "iteration", "portable_tmp", "authors_org")}
    other_b = 0; other_n = 0
    if os.path.isdir(data):
        for ent in os.scandir(data):
            ap = os.path.abspath(ent.path)
            if ap in known:
                continue
            b, n = _path_size(ent.path)
            other_b += b; other_n += n
    items.append({"key": "data_other", "label": "其他数据（数据库等）", "bytes": int(other_b), "files": int(other_n),
                  "note": "包含 library.db、偏好等，请勿手动删除", "protected": True, "clearable": False, "path": ""})
    total = sum(x["bytes"] for x in items)
    return handler.send_json({"ok": True, "total_bytes": total, "items": items,
                              "jobs": _recent_jobs(("trash_empty",))})


def _api_trash_empty(handler, body):
    if not handler._need_admin():
        return
    if body.get("confirm") is not True:
        return _err(handler, "清空回收站需要二次确认（confirm=true）")
    scope = str(body.get("scope") or "all")
    days = 0
    if scope == "30d":
        days = 30
    hold_root = os.path.join(CORE.DATA_DIR, "trash_hold")
    job_id = "th_" + time.strftime("%Y%m%d-%H%M%S") + "_" + uuid.uuid4().hex[:6]
    jdir = os.path.join(hold_root, job_id)
    os.makedirs(jdir, exist_ok=True)
    conn = CORE.db()
    rows_saved = []
    moved = []
    total_bytes = 0
    try:
        rows = conn.execute("SELECT * FROM quarantine ORDER BY id").fetchall()
        cutoff = time.time() - days * 86400 if days else 0
        for r in rows:
            if cutoff and float(r["ts"] or 0) > cutoff:
                continue
            rowd = dict(r)
            src = os.path.join(CORE.LIB_DIR, *str(r["new_relpath"] or "").split("/"))
            hold_rel = "%d_%s" % (r["id"], os.path.basename(src))
            hold_abs = os.path.join(jdir, hold_rel)
            try:
                if os.path.isfile(src):
                    total_bytes += os.path.getsize(src)
                    shutil.move(src, hold_abs)
                conn.execute("DELETE FROM quarantine WHERE id=?", (r["id"],))
            except Exception:
                # 移动失败则不动这条记录
                try:
                    if os.path.isfile(hold_abs) and not os.path.isfile(src):
                        shutil.move(hold_abs, src)
                except Exception:
                    pass
                continue
            rows_saved.append(rowd)
            moved.append({"id": r["id"], "hold_rel": hold_rel, "new_relpath": r["new_relpath"]})
        job = {"id": job_id, "ts": time.time(), "scope": scope, "rows": rows_saved, "moved": moved}
        with open(os.path.join(jdir, "job.json"), "w", encoding="utf-8") as f:
            json.dump(job, f, ensure_ascii=False, indent=2)
        CORE.add_oplog(conn, handler.uid, "trash_empty", "可撤销清空回收站：%d 个文件（%s）" % (len(moved), _fmt_b(total_bytes)))
        conn.commit()
    finally:
        conn.close()
    it_job_id = _job_add("trash_empty", "清空回收站（可撤销）：%d 个文件" % len(moved),
                         {"hold_dir": jdir, "count": len(moved), "bytes": total_bytes})
    return handler.send_json({"ok": True, "job_id": it_job_id, "hold_id": job_id, "moved": len(moved), "bytes": total_bytes,
                              "message": "已暂存 %d 个文件，可在整理记录/空间账本里撤销恢复" % len(moved)})


def _api_trash_undo(handler, body):
    if not handler._need_admin():
        return
    jid = str(body.get("job_id") or "").strip()
    job = _job_get(jid)
    if not job or job.get("kind") != "trash_empty":
        return _err(handler, "找不到可撤销的清空回收站操作", 404, "SH-SYSTEM-002")
    if job.get("undone"):
        return _err(handler, "这次清空已经撤销过了")
    d = job.get("data") or {}
    jdir = d.get("hold_dir") or ""
    jp = os.path.join(jdir, "job.json")
    try:
        with open(jp, "r", encoding="utf-8") as f:
            hold = json.load(f)
    except Exception:
        return _err(handler, "暂存区记录丢失，无法自动撤销", 404, "SH-SYSTEM-002")
    hold_by_id = {int(x.get("id")): x for x in hold.get("moved") or []}
    conn = CORE.db()
    restored = 0
    failed = []
    try:
        for row in hold.get("rows") or []:
            qid = int(row["id"])
            mv = hold_by_id.get(qid) or {}
            hold_abs = os.path.join(jdir, mv.get("hold_rel") or "")
            dst = os.path.join(CORE.LIB_DIR, *str(row.get("new_relpath") or "").split("/"))
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                if os.path.isfile(hold_abs):
                    if os.path.exists(dst):
                        raise IOError("原位置已有同名文件")
                    shutil.move(hold_abs, dst)
                conn.execute(
                    "INSERT OR REPLACE INTO quarantine (id, book_id, title, orig_relpath, new_relpath, ts, reason) VALUES (?,?,?,?,?,?,?)",
                    (qid, row.get("book_id") or "", row.get("title") or "", row.get("orig_relpath") or "",
                     row.get("new_relpath") or "", row.get("ts") or 0, row.get("reason") or ""))
                restored += 1
            except Exception as e:
                failed.append({"id": qid, "error": str(e)[:80]})
        CORE.add_oplog(conn, handler.uid, "trash_undo", "撤销清空回收站：恢复 %d 个文件，失败 %d" % (restored, len(failed)))
        conn.commit()
    finally:
        conn.close()
    _job_mark(jid, True)
    return handler.send_json({"ok": True, "restored": restored, "failed": failed[:40]})


def _fmt_b(n):
    n = float(n or 0)
    if n >= 1073741824:
        return "%.2f GB" % (n / 1073741824)
    if n >= 1048576:
        return "%.1f MB" % (n / 1048576)
    if n >= 1024:
        return "%.1f KB" % (n / 1024)
    return "%.0f B" % n


# ==========================================================================
# TXT 排版诊所
# ==========================================================================
CLINIC_DEFAULT = {"glued": True, "hardwrap": False, "repeat_headers": True, "blank_lines": True, "ads": False}
_HEAD_RE = re.compile(r"^\s*第\s*[0-9零〇一二两三四五六七八九十百千万]+\s*[章节回卷部篇集](?:\s|$|[：:、.．])")
_GLUED_RE = re.compile(r"^(\s*第\s*[0-9零〇一二两三四五六七八九十百千万]+\s*[章节回卷部篇集][^。！？!?]{0,24}?)[。！？!?]\s*(\S.{7,})$")
_AD_RE = re.compile(r"(请收藏本站|最新章节|无弹窗|笔趣阁|www\.|https?://|手机阅读|更新最快|加入书签|推荐本书)")


def _clean_opts(raw):
    out = dict(CLINIC_DEFAULT)
    if isinstance(raw, dict):
        for k in out:
            if k in raw:
                out[k] = bool(raw[k])
    return out


def _is_heading_line(st):
    if not _HEAD_RE.match(st) or len(st) > 60:
        return False
    # 像“第一章 标题。正文……”这种粘连行不是纯标题
    return not any(ch in st for ch in "。！？!?")


def clinic_analyze_text(text, opts=None):
    o = _clean_opts(opts)
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    before_chars = len(text)
    before_lines = text.count("\n") + 1
    lines = text.split("\n")
    changes = {"glued": 0, "hardwrap": 0, "repeat_headers": 0, "blank_lines": 0, "ads": 0}
    if o["ads"]:
        nl = []
        for ln in lines:
            if ln.strip() and len(ln.strip()) <= 120 and _AD_RE.search(ln.strip()):
                changes["ads"] += 1
            else:
                nl.append(ln)
        lines = nl
    if o["glued"]:
        nl = []
        for ln in lines:
            m = _GLUED_RE.match(ln)
            if m and not _is_heading_line(ln):
                title = m.group(1).strip().rstrip("：:、 ")
                body = m.group(2).strip()
                nl.append(title)
                nl.append(body)
                changes["glued"] += 1
            else:
                nl.append(ln)
        lines = nl
    if o["repeat_headers"]:
        counts = {}
        for ln in lines:
            st = ln.strip()
            if 1 <= len(st) <= 40:
                counts[st] = counts.get(st, 0) + 1
        repeated = {s for s, c in counts.items() if c >= 5}
        seen = set()
        nl = []
        for ln in lines:
            st = ln.strip()
            if st in repeated:
                if st in seen:
                    changes["repeat_headers"] += 1
                    continue
                seen.add(st)
            nl.append(ln)
        lines = nl
    if o["hardwrap"]:
        nl = []
        buf = ""

        def flush():
            nonlocal buf
            if buf:
                nl.append(buf)
                buf = ""
        for ln in lines:
            st = ln.strip()
            if not st:
                flush(); nl.append(""); continue
            if _is_heading_line(st):
                flush(); nl.append(st); continue
            buf += st
            if re.search(r"[。！？!?…”」』）)]$", st) or len(buf) >= 180:
                flush()
        flush()
        before_n = len(lines)
        after_n = len([x for x in nl if x.strip()])
        changes["hardwrap"] = max(0, before_n - len(nl)) if before_n > len(nl) else 0
        lines = nl
    if o["blank_lines"]:
        nl = []
        blank = False
        for ln in lines:
            if not ln.strip():
                if blank:
                    changes["blank_lines"] += 1
                    continue
                blank = True
                nl.append("")
            else:
                blank = False
                nl.append(ln)
        lines = nl
    new_text = "\n".join(lines)
    if text.endswith("\n") and not new_text.endswith("\n"):
        new_text += "\n"
    stats = {"before_chars": before_chars, "after_chars": len(new_text),
             "before_lines": before_lines, "after_lines": new_text.count("\n") + 1,
             "changes": changes, "changed": new_text != text}
    return {"text": new_text, "stats": stats, "options": o}


def _clinic_read(handler, bid, body):
    conn = CORE.db()
    try:
        b = CORE.get_book(conn, bid, handler.uid)
    finally:
        conn.close()
    if not b:
        return None, None, _err(handler, "书籍不存在", 404, "SH-BOOK-001")
    if b["ext"] != "txt":
        return None, None, _err(handler, "TXT 排版诊所只支持 TXT 文件")
    full = os.path.join(CORE.LIB_DIR, *b["relpath"].split("/"))
    if not os.path.isfile(full):
        return None, None, _err(handler, "原文件不存在，请先重新整理书库", 404, "SH-BOOK-001")
    if os.path.getsize(full) > MAX_CLINIC_BYTES:
        return None, None, _err(handler, "TXT 太大了（诊所预览最多支持 32MB）")
    try:
        raw = open(full, "rb").read()
        text, enc = CORE.OPS.decode_text(raw)
    except Exception as e:
        return None, None, _err(handler, "读取 TXT 失败：%s" % str(e)[:80], 500)
    return b, (text, enc, full), None


def _api_clinic_preview(handler, bid, body):
    b, data, err = _clinic_read(handler, bid, body)
    if err:
        return
    text, enc, full = data
    opts = _clean_opts(body.get("options"))
    try:
        res = clinic_analyze_text(text, opts)
    except Exception as e:
        return _err(handler, "分析失败：%s" % str(e)[:80], 500)
    return handler.send_json({
        "ok": True, "book_id": bid, "encoding": enc,
        "options": res["options"], "stats": res["stats"],
        "preview": {"before": text[:3200], "after": res["text"][:3200],
                    "before_total": len(text), "after_total": len(res["text"])},
    })


def _api_clinic_apply(handler, bid, body):
    if handler.role == "guest":
        return _err(handler, "访客只能阅读，不能修改 TXT", 403, "SH-AUTH-001")
    b, data, err = _clinic_read(handler, bid, body)
    if err:
        return
    text, enc, full = data
    opts = _clean_opts(body.get("options"))
    res = clinic_analyze_text(text, opts)
    if not res["stats"]["changed"]:
        return _err(handler, "当前选项没有检测到需要修复的结构问题，未生成新文件")
    outdir = os.path.join(CORE.LIB_DIR, CORE.CONVERT_DIRNAME)
    os.makedirs(outdir, exist_ok=True)
    title = str(b.get("title") or os.path.splitext(b["name"])[0]).strip()[:70] or "book"
    safe = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", title).strip(" .") or "book"
    outname = safe + ".整理版.txt"
    k = 2
    while os.path.exists(os.path.join(outdir, outname)):
        outname = "%s.整理版 (%d).txt" % (safe, k)
        k += 1
    outpath = os.path.join(outdir, outname)
    try:
        data_bytes = CORE.OPS.encode_like(res["text"], enc)
        tmp = outpath + ".shuge_part"
        with open(tmp, "wb") as f:
            f.write(data_bytes)
        os.replace(tmp, outpath)
    except Exception as e:
        return _err(handler, "写入新文件失败：%s" % str(e)[:80], 500)
    relpath = CORE.CONVERT_DIRNAME + "/" + outname
    try:
        new_id = handler._ingest_created_file(outpath, relpath)
    except Exception as e:
        try:
            os.remove(outpath)
        except OSError:
            pass
        return _err(handler, "新文件入库失败：%s" % str(e)[:80], 500)
    orig_sha = hashlib.sha256(open(full, "rb").read()).hexdigest()
    job_id = _job_add("clinic_apply", "TXT 排版诊所：《%s》→ %s" % (title, relpath),
                      {"orig_id": bid, "new_id": new_id, "relpath": relpath, "orig_sha256": orig_sha})
    conn = CORE.db()
    try:
        CORE.add_oplog(conn, handler.uid, "txt_clinic", "TXT 排版诊所另存：《%s》→ %s" % (title, relpath))
        conn.commit()
    finally:
        conn.close()
    return handler.send_json({"ok": True, "job_id": job_id, "book_id": new_id, "relpath": relpath,
                              "stats": res["stats"], "orig_sha256": orig_sha,
                              "message": "已另存为《%s》（原书未改动，可撤销）" % outname})


def _api_clinic_undo(handler, body):
    if not handler._need_admin():
        return
    jid = str(body.get("job_id") or "").strip()
    job = _job_get(jid)
    if not job or job.get("kind") != "clinic_apply":
        return _err(handler, "找不到可撤销的诊所操作", 404, "SH-SYSTEM-002")
    if job.get("undone"):
        return _err(handler, "这次操作已经撤销过了")
    d = job.get("data") or {}
    nid = d.get("new_id") or ""
    conn = CORE.db()
    try:
        if nid and conn.execute("SELECT 1 FROM books WHERE id=? AND COALESCE(missing,0)=0", (nid,)).fetchone():
            try:
                handler._quarantine_books(conn, [nid], "撤销 TXT 排版诊所")
            except Exception:
                fp = os.path.join(CORE.LIB_DIR, *str(d.get("relpath") or "").split("/"))
                try:
                    if os.path.isfile(fp):
                        os.remove(fp)
                except OSError:
                    pass
                conn.execute("DELETE FROM books WHERE id=?", (nid,))
        CORE.add_oplog(conn, handler.uid, "txt_clinic_undo", "撤销 TXT 排版诊所：%s" % d.get("relpath"))
        conn.commit()
    finally:
        conn.close()
    _job_mark(jid, True)
    return handler.send_json({"ok": True, "job_id": jid})


# ==========================================================================
# 选书随身包
# ==========================================================================
def _safe_zip_name(name):
    n = str(name or "").replace("\\", "/")
    if not n or n.startswith("/") or ":" in n.split("/")[0]:
        return None
    parts = [p for p in n.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        return None
    return "/".join(parts)


def _validate_zip(zf):
    infos = zf.infolist()
    if len(infos) > MAX_PORTABLE_ENTRIES:
        return "压缩包条目太多（最多 %d 个）" % MAX_PORTABLE_ENTRIES
    total_uncomp = 0
    total_comp = 0
    for info in infos:
        if info.is_dir():
            continue
        if info.flag_bits & 0x1:
            return "压缩包包含加密条目，拒绝导入"
        mode = (info.external_attr >> 16) & 0o170000
        if mode == 0o120000:
            return "压缩包包含符号链接，拒绝导入"
        nm = _safe_zip_name(info.filename)
        if not nm:
            return "压缩包包含不安全的路径：%s" % str(info.filename)[:60]
        if nm != "manifest.json" and not nm.startswith("books/") and not nm.startswith("covers/"):
            return "压缩包包含未知文件：%s" % nm[:60]
        if info.file_size > MAX_PORTABLE_FILE:
            return "压缩包内单个文件超过 300MB 上限：%s" % nm[:60]
        total_uncomp += int(info.file_size or 0)
        total_comp += int(info.compress_size or 0)
    if total_uncomp > MAX_PORTABLE_UNCOMP:
        return "压缩包解压后超过 512MB 上限"
    if total_uncomp > 10 * 1024 * 1024 and total_comp > 0 and total_uncomp / max(1, total_comp) > 200:
        return "压缩包压缩比异常（疑似解压炸弹），拒绝导入"
    return ""


def _extract_portable(zf, dest, limit_total=MAX_PORTABLE_UNCOMP):
    os.makedirs(dest, exist_ok=True)
    real_dest = os.path.realpath(dest)
    total = 0
    for info in zf.infolist():
        if info.is_dir():
            continue
        nm = _safe_zip_name(info.filename)
        if not nm:
            raise ValueError("bad path")
        outp = os.path.realpath(os.path.join(dest, *nm.split("/")))
        if os.path.commonpath([real_dest, outp]) != real_dest:
            raise ValueError("zip slip")
        os.makedirs(os.path.dirname(outp), exist_ok=True)
        with zf.open(info, "r") as src, open(outp, "wb") as dst:
            while True:
                chunk = src.read(256 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit_total:
                    raise ValueError("too large")
                dst.write(chunk)
    return dest


def _portable_export(handler, qs):
    ids_raw = (qs.get("ids", [""])[0] or "").strip()
    ids = [x.strip() for x in ids_raw.split(",") if re.fullmatch(r"[0-9a-fA-F]{6,16}", x.strip())][:200]
    if not ids:
        return _err(handler, "请选择要装进随身包的书")
    no_progress = (qs.get("no_progress", ["0"])[0] or "0") in ("1", "true")
    no_notes = (qs.get("no_notes", ["0"])[0] or "0") in ("1", "true")
    conn = CORE.db()
    try:
        books = []
        for bid in ids:
            r = conn.execute(CORE.BOOK_SELECT + "WHERE b.id=? AND COALESCE(b.missing,0)=0", (handler.uid, bid)).fetchone()
            if not r:
                continue
            b = CORE.row_to_book(r)
            item = {"id": b["id"], "relpath": b["relpath"], "name": b["name"], "title": b.get("title") or "",
                    "author": b.get("author") or "", "ext": b.get("ext") or "", "kind": b.get("kind") or "book",
                    "size": b.get("size") or 0, "mtime": b.get("mtime") or 0, "fp": b.get("fp") or ""}
            if not no_progress:
                item["progress"] = {"status": b.get("status") or "unread", "cur": b.get("cur") or 0,
                                    "pct": b.get("pct") or 0, "last_read": b.get("last_read") or 0,
                                    "fav": 1 if b.get("fav") else 0, "tags": b.get("tags") or []}
            else:
                item["progress"] = None
            if not no_notes:
                item["bookmarks"] = [dict(x) for x in conn.execute(
                    "SELECT chapter, pct, snippet, note, created FROM bookmarks WHERE book_id=? AND user_id=? ORDER BY created",
                    (bid, handler.uid)).fetchall()]
                item["annotations"] = [dict(x) for x in conn.execute(
                    "SELECT chapter, quote, prefix, suffix, note, color, pct, anchor, anchor_end, chapter_title, meta, created, updated "
                    "FROM annotations WHERE book_id=? AND user_id=? ORDER BY id", (bid, handler.uid)).fetchall()]
                rv = conn.execute("SELECT rating, note, updated FROM book_review WHERE user_id=? AND book_id=?",
                                  (handler.uid, bid)).fetchone()
                item["review"] = dict(rv) if rv else None
            else:
                item["bookmarks"] = []
                item["annotations"] = []
                item["review"] = None
            books.append(item)
    finally:
        conn.close()
    if not books:
        return _err(handler, "选中的书不存在（可能已被移除）", 404, "SH-BOOK-001")
    tmpdir = os.path.join(CORE.DATA_DIR, "portable_tmp")
    os.makedirs(tmpdir, exist_ok=True)
    tmpzip = os.path.join(tmpdir, "export_" + uuid.uuid4().hex[:10] + ".zip")
    try:
        with zipfile.ZipFile(tmpzip, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            manifest = {"app": CORE.APP, "format": "shuge-portable", "version": 1,
                        "exported_at": time.time(), "app_version": CORE.VERSION,
                        "options": {"no_progress": no_progress, "no_notes": no_notes},
                        "books": books}
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8"))
            total = 0
            for item in books:
                rel = str(item["relpath"] or "")
                if not rel or ".." in rel.replace("\\", "/").split("/"):
                    continue
                full = os.path.join(CORE.LIB_DIR, *rel.split("/"))
                if not os.path.isfile(full):
                    continue
                if os.path.getsize(full) > MAX_PORTABLE_FILE:
                    continue
                arc = "books/" + rel
                zf.write(full, arc)
                total += os.path.getsize(full)
                # 封面（缓存目录里存在就带）
                for e in ("jpg", "jpeg", "png", "webp", "gif", "bmp"):
                    cp = os.path.join(CORE.COVERS_DIR, item["id"] + "." + e)
                    if os.path.isfile(cp):
                        zf.write(cp, "covers/" + item["id"] + "." + e)
                        break
                if total > 480 * 1024 * 1024:
                    raise ValueError("选中的书总大小超过 480MB 上限，请分几次打包")
    except Exception as e:
        try:
            os.remove(tmpzip)
        except OSError:
            pass
        return _err(handler, "生成随身包失败：%s" % str(e)[:100], 400)
    name = "XingliuShuge-Portable-%s.zip" % time.strftime("%Y%m%d-%H%M%S")
    try:
        handler.send_file(tmpzip, "application/zip", download_name=name)
    finally:
        try:
            os.remove(tmpzip)
        except OSError:
            pass
    return True


def handle_portable_import(handler):
    """在 do_POST 的 binary 分支调用（已登录、非访客、已过 CSRF 校验）。"""
    if handler.role == "guest":
        return _err(handler, "访客账号不能导入随身包", 403, "SH-AUTH-001")
    try:
        ln = int(handler.headers.get("Content-Length") or 0)
    except Exception:
        ln = 0
    if ln <= 0 or ln > 600 * 1024 * 1024:
        return _err(handler, "随身包为空或超过 600MB 上限", 413, "SH-UPLOAD-001")
    tmpdir = os.path.join(CORE.DATA_DIR, "portable_tmp")
    os.makedirs(tmpdir, exist_ok=True)
    upzip = os.path.join(tmpdir, "import_" + uuid.uuid4().hex[:10] + ".zip")
    extdir = os.path.join(tmpdir, "extract_" + uuid.uuid4().hex[:10])
    try:
        remain = ln
        with open(upzip, "wb") as f:
            while remain > 0:
                chunk = handler.rfile.read(min(512 * 1024, remain))
                if not chunk:
                    break
                f.write(chunk)
                remain -= len(chunk)
        try:
            zf = zipfile.ZipFile(upzip, "r")
        except Exception:
            return _err(handler, "随身包不是有效的 zip 文件")
        with zf:
            if zf.testzip() is not None:
                return _err(handler, "随身包 zip 校验失败（文件损坏）")
            bad = _validate_zip(zf)
            if bad:
                return _err(handler, bad)
            try:
                raw_manifest = zf.read("manifest.json")
            except Exception:
                return _err(handler, "随身包缺少 manifest.json")
            try:
                manifest = json.loads(raw_manifest.decode("utf-8"))
            except Exception:
                return _err(handler, "随身包 manifest.json 不是合法 JSON")
            if not isinstance(manifest, dict) or manifest.get("app") != CORE.APP or manifest.get("format") != "shuge-portable":
                return _err(handler, "这不是星流书阁的选书随身包")
            if int(manifest.get("version") or 0) > 1:
                return _err(handler, "随身包来自更新版本，请先升级星流书阁")
            books_meta = manifest.get("books")
            if not isinstance(books_meta, list) or not books_meta or len(books_meta) > 500:
                return _err(handler, "随身包里没有可导入的书籍")
            opts = manifest.get("options") if isinstance(manifest.get("options"), dict) else {}
            no_progress = bool(opts.get("no_progress"))
            no_notes = bool(opts.get("no_notes"))
            _extract_portable(zf, extdir)
        summary = {"imported": 0, "merged": 0, "skipped": 0, "errors": []}
        new_ids = []
        merged_records = []
        added_ann = []
        added_bm = []
        conn = CORE.db()
        try:
            for meta in books_meta:
                try:
                    rel0 = str(meta.get("relpath") or "").replace("\\", "/")
                    zrel = _safe_zip_name("books/" + rel0)
                    if not zrel:
                        summary["errors"].append("跳过非法路径")
                        continue
                    src = os.path.join(extdir, *zrel.split("/"))
                    if not os.path.isfile(src):
                        summary["errors"].append("缺少文件：%s" % rel0[:60])
                        continue
                    fp = CORE.file_fingerprint(src)
                    existing = conn.execute("SELECT id FROM books WHERE fp=? AND COALESCE(missing,0)=0 AND kind='book' LIMIT 1", (fp,)).fetchone() if fp else None
                    if existing:
                        bid = existing["id"]
                        summary["merged"] += 1
                        merged_records.append(_merge_portable_into_existing(conn, handler.uid, bid, meta, no_progress, no_notes))
                    else:
                        # 新书：复制到 _上传，保留原相对目录中的安全文件名
                        base = os.path.basename(rel0) or "book.bin"
                        base = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", base).strip(" .")[:120] or "book.bin"
                        updir = os.path.join(CORE.LIB_DIR, CORE.UPLOAD_DIRNAME)
                        os.makedirs(updir, exist_ok=True)
                        stem, ext = os.path.splitext(base)
                        name = base
                        k = 2
                        while os.path.exists(os.path.join(updir, name)):
                            name = "%s (%d)%s" % (stem, k, ext)
                            k += 1
                        dst = os.path.join(updir, name)
                        shutil.copyfile(src, dst)
                        rel = CORE.UPLOAD_DIRNAME + "/" + name
                        bid = handler._ingest_created_file(dst, rel)
                        new_ids.append(bid)
                        summary["imported"] += 1
                        # 封面
                        for e in ("jpg", "jpeg", "png", "webp", "gif", "bmp"):
                            csrc = os.path.join(extdir, "covers", meta.get("id", "") + "." + e)
                            if os.path.isfile(csrc):
                                try:
                                    shutil.copyfile(csrc, os.path.join(CORE.COVERS_DIR, bid + "." + e))
                                    conn.execute("UPDATE books SET has_cover=1 WHERE id=?", (bid,))
                                except Exception:
                                    pass
                                break
                        _apply_portable_meta(conn, handler.uid, bid, meta, no_progress, no_notes, added_ann, added_bm, new_book=True)
                    conn.commit()
                except Exception as e:
                    summary["errors"].append("%s: %s" % (str(meta.get("title") or meta.get("name") or "")[:40], str(e)[:100]))
            summary["skipped"] = len(summary["errors"])
            job_id = _job_add("portable_import",
                              "导入选书随身包：新书 %d，合并 %d，失败 %d" % (summary["imported"], summary["merged"], len(summary["errors"])),
                              {"new_ids": new_ids, "merged": merged_records, "added_annotations": added_ann,
                               "added_bookmarks": added_bm, "summary": summary})
            CORE.add_oplog(conn, handler.uid, "portable_import",
                           "随身包导入：新书 %d，合并 %d，失败 %d" % (summary["imported"], summary["merged"], len(summary["errors"])))
            conn.commit()
        finally:
            conn.close()
        try:
            CORE.start_scan_async(False)
        except Exception:
            pass
        return handler.send_json({"ok": True, "job_id": job_id, **summary,
                                  "message": "随身包导入完成：新书 %d 本，已存在合并 %d 本" % (summary["imported"], summary["merged"])})
    except Exception as e:
        return _err(handler, "导入随身包失败：%s" % str(e)[:120], 500)
    finally:
        for p in (upzip, extdir):
            try:
                if os.path.isdir(p):
                    shutil.rmtree(p, ignore_errors=True)
                elif os.path.isfile(p):
                    os.remove(p)
            except OSError:
                pass


def _merge_portable_into_existing(conn, uid, bid, meta, no_progress, no_notes):
    rec = {"book_id": bid, "old_state": None, "old_review": None, "old_tags": None}
    row = conn.execute("SELECT status, fav, tags, cur, pct, last_read, rev FROM user_book_state WHERE user_id=? AND book_id=?",
                       (uid, bid)).fetchone()
    rec["old_state"] = dict(row) if row else None
    prog = meta.get("progress") if isinstance(meta.get("progress"), dict) else None
    if prog and not no_progress:
        old_lr = float((row["last_read"] if row else 0) or 0)
        new_lr = float(prog.get("last_read") or 0)
        old_tags = []
        try:
            old_tags = json.loads((row["tags"] if row else "[]") or "[]")
        except Exception:
            old_tags = []
        rec["old_tags"] = old_tags[:]
        new_tags = prog.get("tags") if isinstance(prog.get("tags"), list) else []
        tags = sorted(set(old_tags) | set(str(x) for x in new_tags), key=lambda x: str(x))
        conn.execute("INSERT OR IGNORE INTO user_book_state (user_id, book_id) VALUES (?,?)", (uid, bid))
        if new_lr > old_lr:
            conn.execute("UPDATE user_book_state SET status=?, cur=?, pct=?, last_read=?, tags=?, rev=COALESCE(rev,0)+1 WHERE user_id=? AND book_id=?",
                         (prog.get("status") or "unread", prog.get("cur") or 0, prog.get("pct") or 0, new_lr,
                          json.dumps(tags, ensure_ascii=False), uid, bid))
        elif tags != old_tags:
            conn.execute("UPDATE user_book_state SET tags=? WHERE user_id=? AND book_id=?",
                         (json.dumps(tags, ensure_ascii=False), uid, bid))
    _merge_notes_and_review(conn, uid, bid, meta, no_notes, rec)
    return rec


def _apply_portable_meta(conn, uid, bid, meta, no_progress, no_notes, added_ann, added_bm, new_book=False):
    prog = meta.get("progress") if isinstance(meta.get("progress"), dict) else None
    if prog and not no_progress:
        tags = [str(x) for x in (prog.get("tags") or []) if str(x).strip()][:100]
        conn.execute(
            "INSERT INTO user_book_state (user_id, book_id, status, fav, tags, cur, pct, last_read, rev) VALUES (?,?,?,?,?,?,?,?,1) "
            "ON CONFLICT(user_id, book_id) DO UPDATE SET status=excluded.status, fav=excluded.fav, tags=excluded.tags, cur=excluded.cur, pct=excluded.pct, last_read=excluded.last_read, rev=COALESCE(user_book_state.rev,0)+1",
            (uid, bid, prog.get("status") or "unread", 1 if prog.get("fav") else 0,
             json.dumps(tags, ensure_ascii=False), prog.get("cur") or 0, prog.get("pct") or 0, prog.get("last_read") or 0))
    _merge_notes_and_review(conn, uid, bid, meta, no_notes, {"added_annotations": added_ann, "added_bookmarks": added_bm})


def _merge_notes_and_review(conn, uid, bid, meta, no_notes, rec):
    if no_notes:
        return
    # 书签
    for bm in meta.get("bookmarks") or []:
        if not isinstance(bm, dict):
            continue
        chapter = int(bm.get("chapter") or 0); pct = float(bm.get("pct") or 0)
        snip = str(bm.get("snippet") or "")[:500]; note = str(bm.get("note") or "")[:1000]
        exists = conn.execute("SELECT 1 FROM bookmarks WHERE book_id=? AND user_id=? AND chapter=? AND snippet=? AND note=? LIMIT 1",
                              (bid, uid, chapter, snip, note)).fetchone()
        if not exists:
            cur = conn.execute("INSERT INTO bookmarks (book_id, user_id, chapter, pct, snippet, note, created) VALUES (?,?,?,?,?,?,?)",
                               (bid, uid, chapter, pct, snip, note, float(bm.get("created") or time.time())))
            if "added_bookmarks" in rec:
                rec["added_bookmarks"].append(cur.lastrowid)
    # 批注
    for an in meta.get("annotations") or []:
        if not isinstance(an, dict):
            continue
        chapter = int(an.get("chapter") or 0); quote = str(an.get("quote") or "")[:2000]
        note = str(an.get("note") or "")[:4000]
        exists = conn.execute("SELECT 1 FROM annotations WHERE book_id=? AND user_id=? AND chapter=? AND quote=? AND note=? LIMIT 1",
                              (bid, uid, chapter, quote, note)).fetchone()
        if not exists:
            cur = conn.execute(
                "INSERT INTO annotations (user_id, book_id, chapter, quote, prefix, suffix, note, color, pct, anchor, anchor_end, chapter_title, meta, created, updated) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (uid, bid, chapter, quote, str(an.get("prefix") or "")[:200], str(an.get("suffix") or "")[:200],
                 note, str(an.get("color") or "yellow")[:20], float(an.get("pct") or 0),
                 int(an.get("anchor") if an.get("anchor") is not None else -1),
                 int(an.get("anchor_end") if an.get("anchor_end") is not None else -1),
                 str(an.get("chapter_title") or "")[:200], str(an.get("meta") or "")[:2000],
                 float(an.get("created") or time.time()), float(an.get("updated") or time.time())))
            if "added_annotations" in rec:
                rec["added_annotations"].append(cur.lastrowid)
    # 读后记
    rv = meta.get("review")
    if isinstance(rv, dict):
        old = conn.execute("SELECT rating, note, updated FROM book_review WHERE user_id=? AND book_id=?", (uid, bid)).fetchone()
        rec["old_review"] = dict(old) if old else None
        new_up = float(rv.get("updated") or 0)
        old_up = float(old["updated"] or 0) if old else -1
        if new_up >= old_up:
            rating = max(0, min(5, int(rv.get("rating") or 0)))
            note = str(rv.get("note") or "")[:5000]
            if rating == 0 and not note:
                conn.execute("DELETE FROM book_review WHERE user_id=? AND book_id=?", (uid, bid))
            else:
                conn.execute(
                    "INSERT INTO book_review (user_id, book_id, rating, note, updated) VALUES (?,?,?,?,?) "
                    "ON CONFLICT(user_id, book_id) DO UPDATE SET rating=excluded.rating, note=excluded.note, updated=excluded.updated",
                    (uid, bid, rating, note, new_up or time.time()))


def _api_portable_undo(handler, body):
    if not handler._need_admin():
        return
    jid = str(body.get("job_id") or "").strip()
    job = _job_get(jid)
    if not job or job.get("kind") != "portable_import":
        return _err(handler, "找不到可撤销的随身包导入记录", 404, "SH-SYSTEM-002")
    if job.get("undone"):
        return _err(handler, "这次导入已经撤销过了")
    d = job.get("data") or {}
    conn = CORE.db()
    try:
        for aid in d.get("added_annotations") or []:
            conn.execute("DELETE FROM annotations WHERE id=? AND user_id=?", (int(aid), handler.uid))
        for bmid in d.get("added_bookmarks") or []:
            conn.execute("DELETE FROM bookmarks WHERE id=? AND user_id=?", (int(bmid), handler.uid))
        for rec in d.get("merged") or []:
            bid = rec.get("book_id") or ""
            old = rec.get("old_state")
            if old:
                conn.execute("UPDATE user_book_state SET status=?, fav=?, tags=?, cur=?, pct=?, last_read=?, rev=COALESCE(rev,0)+1 WHERE user_id=? AND book_id=?",
                             (old.get("status") or "unread", old.get("fav") or 0, old.get("tags") or "[]",
                              old.get("cur") or 0, old.get("pct") or 0, old.get("last_read") or 0, handler.uid, bid))
            old_rv = rec.get("old_review")
            if old_rv:
                conn.execute("INSERT INTO book_review (user_id, book_id, rating, note, updated) VALUES (?,?,?,?,?) "
                             "ON CONFLICT(user_id,book_id) DO UPDATE SET rating=excluded.rating, note=excluded.note, updated=excluded.updated",
                             (handler.uid, bid, old_rv.get("rating") or 0, old_rv.get("note") or "", old_rv.get("updated") or 0))
            else:
                conn.execute("DELETE FROM book_review WHERE user_id=? AND book_id=?", (handler.uid, bid))
        for nid in d.get("new_ids") or []:
            if conn.execute("SELECT 1 FROM books WHERE id=? AND COALESCE(missing,0)=0", (nid,)).fetchone():
                try:
                    handler._quarantine_books(conn, [nid], "撤销随身包导入")
                except Exception:
                    conn.execute("DELETE FROM books WHERE id=?", (nid,))
        CORE.add_oplog(conn, handler.uid, "portable_undo", "撤销随身包导入：%s" % job.get("summary"))
        conn.commit()
    finally:
        conn.close()
    _job_mark(jid, True)
    return handler.send_json({"ok": True, "job_id": jid})


def _api_jobs(handler):
    kinds = ("portable_import", "clinic_apply", "trash_empty", "reconcile_relink", "reconcile_remove")
    return handler.send_json({"ok": True, "items": _recent_jobs(kinds, 30)})


# ==========================================================================
# 入口
# ==========================================================================
def handle(handler, method, path, qs, body):
    if not isinstance(path, str):
        return False
    if not path.startswith("/api/iteration/") and not re.match(r"^/api/book/[0-9a-fA-F]{6,16}/clinic(?:/preview|/apply)?$", path):
        return False
    if method == "GET":
        if path == "/api/iteration/review":
            _api_review_get(handler, qs); return True
        if path == "/api/iteration/aliases":
            _api_alias_list(handler); return True
        if path == "/api/iteration/reconcile":
            if not handler._need_admin():
                return True
            _api_reconcile_report(handler); return True
        if path == "/api/iteration/storage/ledger":
            if not handler._need_admin():
                return True
            _api_storage_ledger(handler); return True
        if path == "/api/iteration/portable/export":
            _portable_export(handler, qs); return True
        if path == "/api/iteration/jobs":
            _api_jobs(handler); return True
        m = re.match(r"^/api/book/([0-9a-fA-F]{6,16})/clinic$", path)
        if m:
            _api_clinic_preview(handler, m.group(1), {}); return True
        _err(handler, "未知的迭代接口", 404, "SH-SYSTEM-002"); return True
    if method == "POST":
        body = body if isinstance(body, dict) else {}
        if path == "/api/iteration/review":
            _api_review_save(handler, body); return True
        if path == "/api/iteration/aliases":
            _api_alias_save(handler, body); return True
        if path == "/api/iteration/aliases/delete":
            _api_alias_delete(handler, body); return True
        if path == "/api/iteration/reconcile/relink":
            _api_reconcile_relink(handler, body); return True
        if path == "/api/iteration/reconcile/remove":
            _api_reconcile_remove(handler, body); return True
        if path == "/api/iteration/reconcile/undo":
            _api_reconcile_undo(handler, body); return True
        if path == "/api/iteration/storage/trash/empty":
            _api_trash_empty(handler, body); return True
        if path == "/api/iteration/storage/trash/undo":
            _api_trash_undo(handler, body); return True
        if path == "/api/iteration/clinic/undo":
            _api_clinic_undo(handler, body); return True
        if path == "/api/iteration/portable/undo":
            _api_portable_undo(handler, body); return True
        m = re.match(r"^/api/book/([0-9a-fA-F]{6,16})/clinic/(preview|apply)$", path)
        if m:
            if m.group(2) == "preview":
                _api_clinic_preview(handler, m.group(1), body)
            else:
                _api_clinic_apply(handler, m.group(1), body)
            return True
        _err(handler, "未知的迭代接口", 404, "SH-SYSTEM-002"); return True
    return False
