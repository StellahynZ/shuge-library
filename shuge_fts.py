# -*- coding: utf-8 -*-
"""星流书阁 · 全文检索（SQLite FTS5 trigram），后台线程索引 TXT / EPUB。"""
import os
import re
import time
import json
import threading
import sqlite3

CORE = None  # server 注入

FTS = {
    "running": False, "phase": "空闲", "total": 0, "done": 0, "current": "",
    "error": "", "indexed_books": 0, "started": 0, "finished": 0, "enabled": True,
}
_LOCK = threading.Lock()
_STOP = False


def ensure_tables(conn=None):
    own = conn is None
    if own:
        conn = _get_conn()
    try:
        _ensure_tables(conn)
    finally:
        if own:
            try:
                conn.close()
            except Exception:
                pass


def _ensure_tables(conn):
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except Exception:
        pass
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS fts_state (
            book_id TEXT PRIMARY KEY,
            mtime REAL DEFAULT 0,
            size INTEGER DEFAULT 0,
            chapters INTEGER DEFAULT 0,
            indexed_at REAL DEFAULT 0
        );
        """
    )
    try:
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS fulltext_fts USING fts5("
            "book_id UNINDEXED, chapter UNINDEXED, ctitle, text, tokenize='trigram')"
        )
    except Exception:
        try:
            conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS fulltext_fts USING fts5("
                "book_id UNINDEXED, chapter UNINDEXED, ctitle, text)"
            )
        except Exception:
            pass
    conn.commit()


def _fts_path():
    return getattr(CORE, "FTS_DB_PATH", os.path.join(os.path.dirname(getattr(CORE, "DB_PATH", "library.db")), "fulltext.db"))


def _get_conn():
    """全文索引独立库：不跟书库主库抢锁，删掉/重建都不影响进度、标签、备份体积。"""
    conn = sqlite3.connect(_fts_path(), timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        # 注意：不在每次连接时设 journal_mode=WAL（切档要独占锁，后台建索引时会互相 database is locked）
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA synchronous=NORMAL")
    except Exception:
        pass
    return conn


def db_size():
    total = 0
    base = _fts_path()
    for suffix in ("", "-wal", "-shm"):
        try:
            if os.path.isfile(base + suffix):
                total += os.path.getsize(base + suffix)
        except OSError:
            pass
    return total


def count_indexed():
    try:
        conn = _get_conn()
        try:
            return conn.execute("SELECT COUNT(*) AS c FROM fts_state").fetchone()["c"]
        finally:
            conn.close()
    except Exception:
        return 0


def state_map():
    """返回 {book_id: (mtime, size)}，并在 "__count__" 放已索引数量，供状态接口跨库比对。"""
    out = {"__count__": 0}
    try:
        conn = _get_conn()
        try:
            for r in conn.execute("SELECT book_id, mtime, size FROM fts_state").fetchall():
                out[r["book_id"]] = (r["mtime"] or 0, r["size"] or 0)
            out["__count__"] = max(0, len(out) - 1)
        finally:
            conn.close()
    except Exception:
        pass
    return out


def invalidate_book(bid):
    try:
        conn = _get_conn()
        try:
            conn.execute("DELETE FROM fts_state WHERE book_id=?", (bid,))
            conn.execute("DELETE FROM fulltext_fts WHERE book_id=?", (bid,))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


_VAC_LOCK = threading.Lock()


def _vacuum_bg():
    """清空后后台收缩文件，避免“一键释放”把请求卡几十秒。与建索引互斥，避免 database is locked。"""
    with _VAC_LOCK:
        if FTS.get("running") or FTS.get("clearing"):
            return  # 正在建索引/清空时不收缩，避免抢锁；下次清空再释放
        try:
            conn = _get_conn()
            try:
                conn.execute("VACUUM")
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except Exception:
                pass
            finally:
                conn.close()
        except Exception:
            pass


def clear_index():
    """请求清空全文索引：大库（数百 MB FTS 表）DELETE+checkpoint 可能耗时数十秒，
    不能阻塞 HTTP 请求（曾导致 /api/fts/clear 客户端超时）。这里只发出停止信号并快速返回，
    实际清空与空间收缩在后台完成；status 的 clearing 表示清空中。"""
    try:
        # 如果正在建索引，先让它停下来，避免清空和写入互相抢锁
        if FTS.get("running"):
            stop()
            for _ in range(100):
                if not FTS.get("running"):
                    break
                time.sleep(0.05)
        with _LOCK:
            if FTS.get("clearing"):
                return True
            FTS["clearing"] = True
            FTS["phase"] = "清空中"

        def _worker_clear():
            try:
                # 等正在停的索引线程退出（最多 30 秒）
                for _ in range(600):
                    if not FTS.get("running"):
                        break
                    time.sleep(0.05)
                with _VAC_LOCK:
                    # 索引是独立文件且可重建：直接删除 fulltext.db* 再建空表。
                    # 不能对数百 MB 的 FTS 表做 DELETE/DROP/VACUUM：实测在 FUSE 盘上 DROP 要 130+ 秒，
                    # 长事务重 I/O 还会拖累主库并发写（v30 20×10 批注出现 SQLITE_IOERR_SHORT_READ）。
                    base = _fts_path()
                    last_err = None
                    removed = False
                    for _try in range(20):
                        try:
                            for suffix in ("-wal", "-shm", ""):
                                fp = base + suffix
                                if os.path.isfile(fp):
                                    os.remove(fp)
                            removed = True
                            break
                        except Exception as ex:
                            last_err = ex
                            time.sleep(0.1)
                    if not removed:
                        raise RuntimeError("无法删除全文索引文件：%s" % last_err)
                    conn = _get_conn()
                    try:
                        _ensure_tables(conn)
                        FTS["indexed_books"] = 0
                    finally:
                        conn.close()
                FTS["phase"] = "空闲"
            except Exception as e:
                FTS["error"] = str(e)[:200]
                FTS["phase"] = "出错"
            finally:
                with _LOCK:
                    FTS["clearing"] = False

        import threading as _th
        _th.Thread(target=_worker_clear, name="shuge-fts-clear", daemon=True).start()
        return True
    except Exception:
        try:
            FTS["clearing"] = False
        except Exception:
            pass
        return False


def _extract_chapters(book):
    """返回 [(chapter_idx, ctitle, text)]"""
    path = os.path.join(CORE.LIB_DIR, book["relpath"])
    ext = book["ext"]
    out = []
    if ext == "txt":
        text, chapters, enc = CORE.txt_analyze(path)
        for i, (pos, title) in enumerate(chapters):
            end = chapters[i + 1][0] if i + 1 < len(chapters) else len(text)
            seg = text[pos:end].strip()
            if seg:
                out.append((i, title, seg[:400000]))
        return out
    if ext in getattr(CORE, "TEXT_READ_EXTS", set()):
        # FB2 / DOCX / RTF / HTML / UMD / MOBI / AZW3 / ODT / MD 等统一走 server 的文本解析与缓存
        item = CORE.txt_get(book["id"], path)
        text = item.get("text") or ""
        chapters = item.get("chapters") or []
        for i, (pos, title) in enumerate(chapters):
            end = chapters[i + 1][0] if i + 1 < len(chapters) else len(text)
            seg = text[pos:end].strip()
            if seg:
                out.append((i, title, seg[:400000]))
        return out
    if ext == "epub":
        eb = CORE.EpubBook(path)
        try:
            spine = list(eb.spine_paths)
            tmap = {}
            try:
                tmap = {c["i"]: c["t"] for c in eb.chapters()}
            except Exception:
                pass
            for i in range(len(spine)):
                try:
                    html = eb.chapter_html(i, "_")
                except Exception:
                    continue
                html = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", html, flags=re.S | re.I)
                html = re.sub(r"<br\s*/?>", "\n", html, flags=re.I)
                html = re.sub(r"</(p|div|h[1-6]|li|blockquote|tr)>", "\n", html, flags=re.I)
                txt = re.sub(r"<[^>]+>", "", html)
                import html as htmlmod
                txt = htmlmod.unescape(txt)
                txt = re.sub(r"[ \t\u00a0]+", " ", txt)
                txt = re.sub(r"\n\s*\n+", "\n", txt).strip()
                if txt:
                    out.append((i, tmap.get(i, ""), txt[:400000]))
        finally:
            eb.close()
        return out
    return out


def _index_one(conn, book, force=False, chunk=8):
    """按章分批提交，每批让出一点 CPU/IO 给前台请求，并可在章与章之间响应取消。"""
    st = conn.execute("SELECT mtime, size FROM fts_state WHERE book_id=?", (book["id"],)).fetchone()
    if st and not force and abs((st["mtime"] or 0) - (book["mtime"] or 0)) < 1.0 and st["size"] == book["size"]:
        return 0
    chapters = _extract_chapters(book)
    conn.execute("DELETE FROM fulltext_fts WHERE book_id=?", (book["id"],))
    conn.commit()
    n = 0
    pending = 0
    aborted = False
    for (ci, title, text) in chapters:
        if _STOP:
            aborted = True
            break
        if not text.strip():
            continue
        conn.execute("INSERT INTO fulltext_fts (book_id, chapter, ctitle, text) VALUES (?,?,?,?)",
                     (book["id"], ci, title or "", text))
        n += 1
        pending += 1
        if pending >= chunk:
            conn.commit()
            pending = 0
            time.sleep(0.002)
    if aborted:
        conn.rollback()
        return 0
    conn.execute("INSERT OR REPLACE INTO fts_state (book_id, mtime, size, chapters, indexed_at) VALUES (?,?,?,?,?)",
                 (book["id"], book["mtime"] or 0, book["size"] or 0, n, time.time()))
    conn.commit()
    return n


def _worker(force=False):
    conn = None
    mconn = None
    try:
        # 如果后台正在收缩空索引，先等它做完（最多 90 秒）
        _VAC_LOCK.acquire(timeout=90)
        conn = _get_conn()
        ensure_tables(conn)
        mconn = CORE.db()
        _ex = list(getattr(CORE, "FTS_EXTS", ("epub", "txt")))
        _ph = ",".join("?" for _ in _ex)
        rows = mconn.execute(
            "SELECT id, relpath, name, ext, size, mtime, kind FROM books "
            "WHERE COALESCE(missing,0)=0 AND kind='book' AND ext IN (%s) ORDER BY added DESC" % _ph, tuple(_ex)).fetchall()
        books = [dict(r) for r in rows]
        try:
            mconn.close()
        except Exception:
            pass
        mconn = None
        indexed = set(r["book_id"] for r in conn.execute("SELECT book_id FROM fts_state").fetchall())
        pending = []
        for b in books:
            if (b["size"] or 0) > 50 * 1024 * 1024:
                continue
            if force or b["id"] not in indexed:
                pending.append(b)
        # 也检查有状态记录但内容变化（mtime/size）
        st_map = {r["book_id"]: (r["mtime"], r["size"]) for r in conn.execute("SELECT book_id, mtime, size FROM fts_state").fetchall()}
        for b in books:
            sid = b["id"]
            if sid in st_map and sid not in [p["id"] for p in pending]:
                m, s = st_map[sid]
                if abs((m or 0) - (b["mtime"] or 0)) >= 1.0 or s != b["size"]:
                    pending.append(b)
        FTS.update(total=len(pending), done=0, phase="索引正文", current="", started=time.time(), error="")
        for b in pending:
            if _STOP:
                break
            FTS["current"] = b["name"]
            try:
                _index_one(conn, b, force=force)
            except Exception as e:
                try:
                    conn.rollback()
                except Exception:
                    pass
                FTS["error"] = (str(e)[:120])
            FTS["done"] += 1
            time.sleep(0.03)
        FTS["indexed_books"] = conn.execute("SELECT COUNT(*) AS c FROM fts_state").fetchone()["c"]
        FTS["phase"] = "完成"
    except Exception as e:
        FTS["phase"] = "出错"
        FTS["error"] = str(e)[:200]
    finally:
        # 先关闭 SQLite 连接，再释放 running=False：清空索引的后台线程依赖
        # “running=False 时 fulltext.db 已无本模块打开的句柄”才能安全删除文件重建。
        for _c in (conn, mconn):
            if _c is not None:
                try:
                    _c.close()
                except Exception:
                    pass
        FTS["finished"] = time.time()
        FTS["current"] = ""
        try:
            if _VAC_LOCK.locked():
                _VAC_LOCK.release()
        except Exception:
            pass
        FTS["running"] = False


def start_index(force=False):
    global _STOP
    with _LOCK:
        if FTS["running"] or FTS.get("clearing"):
            return False
        FTS.update(running=True, phase="准备中", total=0, done=0, current="", error="", started=time.time(), finished=0)
        _STOP = False
    t = threading.Thread(target=_worker, args=(force,), name="shuge-fts", daemon=True)
    t.start()
    return True


def stop():
    global _STOP
    _STOP = True


def status():
    out = dict(FTS)
    out["log"] = None
    return out


def _like_escape(s):
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search(q, limit=60):
    """兼容旧调用：返回 {hits:[{book_id, chapter, ctitle, snip}], indexed:bool, mode:'fts'|'like'}"""
    q = str(q or "").strip()
    if not q:
        return {"hits": [], "indexed": False, "mode": "fts"}
    res = search_multi([q], [], limit=limit)
    return {"hits": res["hits"], "indexed": res["indexed"], "mode": res["mode"]}


def _like_snippet(text, terms, width=36):
    """从 LIKE 命中的正文里截一小段并用 [[ ]] 标出命中词。"""
    t = str(text or "")
    low = t.lower()
    pos = -1; hit = ""
    for term in terms:
        if not term:
            continue
        k = low.find(term.lower())
        if k >= 0 and (pos < 0 or k < pos):
            pos = k; hit = term
    if pos < 0:
        pos = 0
    a = max(0, pos - width)
    b = min(len(t), pos + max(len(hit), 1) + width)
    seg = t[a:b].replace("\n", " ").replace("\r", " ")
    if hit:
        i = seg.lower().find(hit.lower())
        if i >= 0:
            seg = seg[:i] + "[[" + seg[i:i + len(hit)] + "]]" + seg[i + len(hit):]
    return ("…" if a > 0 else "") + seg + ("…" if b < len(t) else "")


def search_multi(include, exclude=None, limit=240, book_ids=None):
    """多关键词 AND（include 全部出现）+ 排除词（exclude 任一出现即排除）。
    include/exclude 为字符串列表；book_ids 可选，限定只在给定书籍 ID 内检索（先过滤再 LIMIT，避免筛选结果被全局前 N 条截断）。
    返回 {hits, indexed, mode:'fts'|'like'}。先尝试 FTS5 trigram（全部关键词 >=3 字时），零命中退回 LIKE AND 查询。
    """
    inc = []
    for t in (include or []):
        t = str(t or "").strip()
        if t and t not in inc:
            inc.append(t)
    exc = []
    for t in (exclude or []):
        t = str(t or "").strip().lstrip("-")
        if t and t not in exc and t not in inc:
            exc.append(t)
    if not inc and not exc:
        return {"hits": [], "indexed": False, "mode": "fts"}
    uid_filter = None
    if book_ids is not None:
        uid_filter = sorted({str(x) for x in book_ids if x})
    conn = _get_conn()
    try:
        cnt = conn.execute("SELECT COUNT(*) AS c FROM fts_state").fetchone()["c"]
        if cnt <= 0:
            return {"hits": [], "indexed": False, "mode": "fts"}
        if uid_filter is not None and not uid_filter:
            return {"hits": [], "indexed": True, "mode": "fts"}
        in_sql, in_args = "", []
        if uid_filter is not None:
            if len(uid_filter) <= 800:
                in_sql = " AND book_id IN (%s)" % ",".join("?" for _ in uid_filter)
                in_args = list(uid_filter)
            else:
                # 避免超过 SQLite 变量上限（32766）：用连接级临时表承载允许的书籍 ID
                conn.execute("CREATE TEMP TABLE IF NOT EXISTS _fts_allowed_ids (id TEXT PRIMARY KEY)")
                conn.execute("DELETE FROM _fts_allowed_ids")
                conn.executemany("INSERT OR IGNORE INTO _fts_allowed_ids(id) VALUES (?)", [(x,) for x in uid_filter])
                in_sql = " AND book_id IN (SELECT id FROM _fts_allowed_ids)"
        hits = []
        # 1) FTS5 MATCH：所有关键词都 >=3 字（trigram 索引可命中）
        if inc and all(len(t) >= 3 for t in inc):
            try:
                q = " AND ".join('"' + t.replace('"', '""') + '"' for t in inc)
                if exc:
                    q += " NOT (" + " OR ".join('"' + t.replace('"', '""') + '"' for t in exc) + ")"
                rows = conn.execute(
                    "SELECT book_id, chapter, ctitle, snippet(fulltext_fts, 3, '[[', ']]', '…', 30) AS snip, rank "
                    "FROM fulltext_fts WHERE fulltext_fts MATCH ?" + in_sql + " ORDER BY rank LIMIT ?",
                    tuple([q] + in_args + [int(limit)])).fetchall()
                hits = [dict(r) for r in rows]
            except Exception:
                hits = []
        # 2) LIKE AND 回退（支持 1~2 字中文关键词、特殊字符，语义稳定）
        if not hits:
            where = []
            args = []
            for t in inc:
                where.append("text LIKE ? ESCAPE '\\'")
                args.append("%" + _like_escape(t) + "%")
            for t in exc:
                where.append("text NOT LIKE ? ESCAPE '\\'")
                args.append("%" + _like_escape(t) + "%")
            if where:
                try:
                    rows = conn.execute(
                        "SELECT book_id, chapter, ctitle, text FROM fulltext_fts WHERE " + " AND ".join(where) + in_sql +
                        " LIMIT ?", tuple(args + in_args + [int(limit)])).fetchall()
                    for r in rows:
                        hits.append({"book_id": r["book_id"], "chapter": r["chapter"], "ctitle": r["ctitle"] or "",
                                     "snip": _like_snippet(r["text"], inc or [], 36)})
                except Exception:
                    hits = []
        return {"hits": hits, "indexed": True, "mode": "fts" if hits else "like"}
    finally:
        conn.close()