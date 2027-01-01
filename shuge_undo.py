# -*- coding: utf-8 -*-
"""星流书阁 第3波 · 统一撤销中心。

路由前缀 /api/undo/**，由 shuge_extapi 登录后分发：
    GET  /api/undo/list    汇总最近可撤销操作（已登录可读，最多 50 条，时间倒序）
    POST /api/undo/apply  按来源执行既有撤销逻辑（admin）

来源（只读收集，缺文件 / 缺表容错）：
    maint       DATA_DIR/maint_undo.json（批次快照，可复原元数据）
    meta        META_UNDO_PATH 批量元数据批次（status=="applied"）
    calibre     CALIBRE_UNDO_PATH 只读导入批次（status=="imported"）
    merge       shuge_merge 物理合并批次（undone==False）
    pipeline    pipeline_jobs 表 status=="applied" 的入库整理任务
    quarantine  quarantine 表最近移入记录（可恢复回书库）
    collections collections_undo.json 被删除的合集快照（可还原定义）

硬约束（见 wave3 契约 B 节）：
  - 复用既有 handler / 模块函数撤销，不重复实现、不破坏现有语义；
  - 所有 undo 只做「还原 / 恢复」，不物理删除用户数据；merge undo 仅移除合并产物；
  - 纯标准库、零外联；写操作 admin；源条目不存在 / 已撤销给 404 中文。
"""
import importlib
import json
import os
import sqlite3
import time
import uuid

CORE = None

LIST_LIMIT = 50
COL_UNDO_FILE = "collections_undo.json"
COL_UNDO_KEEP = 30


def core_init(core):
    global CORE
    CORE = core


# --------------------------------------------------------------------------
# 容错 JSON 读取
# --------------------------------------------------------------------------
def _load_json(path, default):
    try:
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return data
    except Exception:
        pass
    return default


def _db():
    return CORE.db()


# --------------------------------------------------------------------------
# 各来源条目收集
# --------------------------------------------------------------------------
def _collect_maint():
    out = []
    try:
        data = _load_json(os.path.join(CORE.DATA_DIR, "maint_undo.json"), {"batches": []})
        batches = data.get("batches") if isinstance(data, dict) else None
        if isinstance(batches, list):
            for b in batches:
                if not isinstance(b, dict):
                    continue
                bid = str(b.get("id") or "")
                if not bid:
                    continue
                changes = b.get("changes") or []
                out.append({
                    "id": bid,
                    "source": "maint",
                    "kind": str(b.get("kind") or "maint"),
                    "label": str(b.get("title") or "维护批次"),
                    "at": float(b.get("at") or 0),
                    "count": len(changes),
                    "can_undo": True,
                })
    except Exception:
        pass
    return out


def _collect_meta():
    out = []
    try:
        batches = CORE._meta_load_batches()
        for b in batches:
            if not isinstance(b, dict):
                continue
            token = str(b.get("token") or "")
            if not token:
                continue
            applied = b.get("status") == "applied"
            out.append({
                "id": token,
                "source": "meta",
                "kind": "meta",
                "label": "批量元数据修改（%d 本）" % len(b.get("books") or []),
                "at": float(b.get("ts") or 0),
                "count": len(b.get("books") or []),
                "can_undo": applied,
                "reason": "" if applied else "已撤销",
            })
    except Exception:
        pass
    return out


def _collect_calibre():
    out = []
    try:
        batches = CORE._calibre_load_batches()
        for b in batches:
            if not isinstance(b, dict):
                continue
            token = str(b.get("token") or "")
            if not token:
                continue
            imported = b.get("status") == "imported"
            out.append({
                "id": token,
                "source": "calibre",
                "kind": "calibre",
                "label": "Calibre 导入（%d 本）" % len(b.get("books") or []),
                "at": float(b.get("imported_at") or b.get("ts") or 0),
                "count": len(b.get("books") or []),
                "can_undo": imported,
                "reason": "" if imported else "已撤销",
            })
    except Exception:
        pass
    return out


def _collect_merge():
    out = []
    try:
        M = importlib.import_module("shuge_merge")
        for b in M._load_batches():
            if not isinstance(b, dict):
                continue
            bid = str(b.get("batch_id") or "")
            if not bid:
                continue
            undone = bool(b.get("undone"))
            label = "合并《%s》（%d 本）" % (b.get("title") or "未命名", len(b.get("sources") or []))
            out.append({
                "id": bid,
                "source": "merge",
                "kind": "merge",
                "label": label,
                "at": float(b.get("created_at") or 0),
                "count": len(b.get("sources") or []),
                "can_undo": not undone,
                "reason": "" if not undone else "已撤销",
            })
    except Exception:
        pass
    return out


def _collect_pipeline():
    out = []
    try:
        conn = _db()
        try:
            rows = conn.execute(
                "SELECT id, src_dir, applied_files, updated, created FROM pipeline_jobs "
                "WHERE status='applied' ORDER BY updated DESC LIMIT 50").fetchall()
        finally:
            conn.close()
        for r in rows:
            try:
                rels = json.loads(r["applied_files"] or "[]")
            except Exception:
                rels = []
            out.append({
                "id": r["id"],
                "source": "pipeline",
                "kind": "pipeline",
                "label": "入库整理：%s（%d 个文件）" % (r["src_dir"] or "未命名目录", len(rels)),
                "at": float(r["updated"] or r["created"] or 0),
                "count": len(rels),
                "can_undo": True,
            })
    except Exception:
        pass
    return out


def _collect_quarantine():
    out = []
    try:
        conn = _db()
        try:
            rows = conn.execute(
                "SELECT id, title, ts, reason FROM quarantine ORDER BY ts DESC LIMIT 50").fetchall()
        finally:
            conn.close()
        for r in rows:
            out.append({
                "id": str(r["id"]),
                "source": "quarantine",
                "kind": "quarantine",
                "label": "移入回收站：%s" % (r["title"] or "未命名"),
                "at": float(r["ts"] or 0),
                "count": 1,
                "can_undo": True,
            })
    except Exception:
        pass
    return out


def _col_undo_path():
    return os.path.join(CORE.DATA_DIR, COL_UNDO_FILE)


def _collect_collections():
    out = []
    try:
        data = _load_json(_col_undo_path(), {"batches": []})
        batches = data.get("batches") if isinstance(data, dict) else None
        if isinstance(batches, list):
            for b in batches:
                if not isinstance(b, dict):
                    continue
                cid = str(b.get("id") or "")
                if not cid:
                    continue
                coll = b.get("collection") or {}
                name = coll.get("name") or "未命名合集"
                items = coll.get("items") or []
                out.append({
                    "id": cid,
                    "source": "collections",
                    "kind": "collection",
                    "label": "删除合集：%s（%d 本）" % (name, len(items)),
                    "at": float(b.get("deleted_at") or 0),
                    "count": len(items),
                    "can_undo": True,
                })
    except Exception:
        pass
    return out


_COLLECTORS = (
    _collect_maint, _collect_meta, _collect_calibre, _collect_merge,
    _collect_pipeline, _collect_quarantine, _collect_collections,
)


def _handle_list(handler):
    items = []
    for fn in _COLLECTORS:
        try:
            items.extend(fn())
        except Exception:
            continue
    items.sort(key=lambda x: x.get("at") or 0, reverse=True)
    handler.send_json({"items": items[:LIST_LIMIT]})
    return True


# --------------------------------------------------------------------------
# 撤销执行
# --------------------------------------------------------------------------
def _err(handler, msg, http=404, code="SH-IO-001"):
    handler.send_json({"error": msg, "message": msg, "code": code}, http)
    return True


def _find_record(source, rid):
    """在对应来源里找原始批次记录；找不到返回 None。"""
    if source == "maint":
        data = _load_json(os.path.join(CORE.DATA_DIR, "maint_undo.json"), {"batches": []})
        for b in (data.get("batches") or []):
            if isinstance(b, dict) and str(b.get("id")) == rid:
                return b
    elif source == "meta":
        for b in CORE._meta_load_batches():
            if isinstance(b, dict) and str(b.get("token")) == rid:
                return b
    elif source == "calibre":
        for b in CORE._calibre_load_batches():
            if isinstance(b, dict) and str(b.get("token")) == rid:
                return b
    elif source == "merge":
        M = importlib.import_module("shuge_merge")
        for b in M._load_batches():
            if isinstance(b, dict) and str(b.get("batch_id")) == rid:
                return b
    elif source == "pipeline":
        conn = _db()
        try:
            return conn.execute("SELECT * FROM pipeline_jobs WHERE id=?", (rid,)).fetchone()
        finally:
            conn.close()
    elif source == "quarantine":
        conn = _db()
        try:
            return conn.execute("SELECT * FROM quarantine WHERE id=?", (rid,)).fetchone()
        finally:
            conn.close()
    elif source == "collections":
        data = _load_json(_col_undo_path(), {"batches": []})
        for b in (data.get("batches") or []):
            if isinstance(b, dict) and str(b.get("id")) == rid:
                return b
    return None


def _apply_collections(handler, rid):
    """还原被删合集定义：冲突时换新 id，避免覆盖现有合集。"""
    data = _load_json(_col_undo_path(), {"batches": []})
    batches = data.get("batches") or []
    rec = next((b for b in batches if isinstance(b, dict) and str(b.get("id")) == rid), None)
    if not rec:
        return _err(handler, "找不到要恢复的合集记录（可能已被清理）")
    coll = rec.get("collection") or {}
    if not isinstance(coll, dict):
        return _err(handler, "合集记录格式无效")

    B = importlib.import_module("shuge_books")
    cols = B._load_collections()
    existing_ids = {c.get("id") for c in cols}
    existing_names = {str(c.get("name") or "") for c in cols}
    new_coll = dict(coll)
    if new_coll.get("id") in existing_ids:
        new_coll["id"] = uuid.uuid4().hex[:12]
    if str(new_coll.get("name") or "") in existing_names:
        # 同名冲突：名字追加「（已恢复）」，保留原定义
        new_coll["name"] = str(new_coll.get("name") or "未命名") + "（已恢复）"
    new_coll["updated_at"] = time.time()
    cols.append(new_coll)
    B._save_collections(cols)
    handler.send_json({"ok": True, "restored": new_coll.get("name"), "id": new_coll["id"]})
    try:
        conn = _db()
        try:
            CORE.add_oplog(conn, handler.uid, "undo_center",
                            "撤销中心恢复合集《%s》" % new_coll.get("name"))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass
    return True


def _handle_apply(handler, body):
    if not handler._need_admin():
        return True
    source = str(body.get("source") or "").strip()
    rid = str(body.get("id") or "").strip()
    if not source or not rid:
        return _err(handler, "缺少撤销来源或编号", 400, "SH-VALIDATION-003")
    if source not in ("maint", "meta", "calibre", "merge", "pipeline", "quarantine", "collections"):
        return _err(handler, "不支持的撤销来源：%s" % source, 400, "SH-VALIDATION-003")

    record = _find_record(source, rid)
    if record is None:
        return _err(handler, "找不到要撤销的记录（可能已撤销或已被清理）")

    if source == "maint":
        M = importlib.import_module("shuge_maint")
        res, err = M._undo_apply(rid)
        if err:
            return _err(handler, err)
        try:
            conn = _db()
            try:
                CORE.add_oplog(conn, handler.uid, "undo_center", "撤销中心复原维护批次 %s" % rid)
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass
        handler.send_json({"ok": True, **(res or {})})
        return True

    if source == "meta":
        if record.get("status") != "applied":
            return _err(handler, "该批次已撤销过了")
        return handler.api_batch_meta_undo({"token": rid})

    if source == "calibre":
        if record.get("status") != "imported":
            return _err(handler, "该导入批次已撤销过了")
        return handler.api_calibre_undo({"token": rid})

    if source == "merge":
        if bool(record.get("undone")):
            return _err(handler, "该合并批次已撤销过了")
        M = importlib.import_module("shuge_merge")
        try:
            result = M._do_undo(handler, {"batch_id": rid})
        except M._MergeErr as e:
            return _err(handler, e.msg, e.status, e.code)
        try:
            conn = _db()
            try:
                CORE.add_oplog(conn, handler.uid, "undo_center", "撤销中心复原合并批次 %s" % rid)
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass
        handler.send_json(result)
        return True

    if source == "pipeline":
        if record["status"] != "applied":
            return _err(handler, "该任务当前状态为「%s」，无法撤销" % record["status"])
        return handler.api_pipeline_undo({"job_id": rid})

    if source == "quarantine":
        return handler.api_quarantine_restore({"ids": [int(rid)]})

    if source == "collections":
        return _apply_collections(handler, rid)

    return _err(handler, "不支持的撤销来源：%s" % source, 400, "SH-VALIDATION-003")


def handle(handler, method, path, qs, body):
    if not isinstance(path, str) or not path.startswith("/api/undo/"):
        return False
    body = body if isinstance(body, dict) else {}

    if method == "GET" and path == "/api/undo/list":
        return _handle_list(handler)
    if method == "POST" and path == "/api/undo/apply":
        return _handle_apply(handler, body)
    return False
