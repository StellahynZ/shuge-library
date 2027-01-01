# -*- coding: utf-8 -*-
"""星流书阁 · 跨卷阅读队列（shuge_readq，第 4 波后端）。

在 P2 逻辑合集（``DATA_DIR/collections.json``）之上叠加可选的阅读队列：
每本合集中的分卷按队列顺序阅读，状态 ``unread / reading / read``，支持
「读完一卷接下一卷」。

存储与并发约束（与 shuge_books 保持一致，不修改 shuge_books.py）：
  - 复用 ``shuge_books`` 的 ``_load_collections / _save_collections / _LOCK /
    _find / _book_map / _ID_RE`` 与 ``collections.json`` 临时文件 + os.replace
    原子写；
  - 队列字段 ``reading_queue`` 为合集上的可选字段，旧合集读取时默认按
    items 顺序、状态 unread，不强制写盘；
  - 不自动打开/改动阅读器进度；阅读状态只持久写到 collections.json；
  - 仅标准库；零外联、零遥测；错误中文人话 + SH- 错误码。

路由（/api/virtual/<id>/queue*，在 shuge_books 未匹配后由本模块承接）：
  - GET  /api/virtual/<id>/queue            读取队列视图（GET 访客只读可用）
  - POST /api/virtual/<id>/queue            设置 order / status / current
  - POST /api/virtual/<id>/queue/next       读完一卷接下一卷
"""
import time

import shuge_books as SB

CORE = None

STATUSES = ("unread", "reading", "read")
DEFAULT_STATUS = "unread"

_READQ_ERRORS = [
    ("SH-READQ-001", 400, "队列里的书在合集中不存在（已被移除/编号错误）", "队列里的书在合集中找不到，请调整后再保存"),
    ("SH-READQ-002", 400, "阅读状态值不合法（仅 unread/reading/read）", "阅读状态只能是未读/在读/已读"),
    ("SH-READQ-003", 400, "current 指向的书不在合集内", "当前在读的书不在这个合集里"),
    ("SH-READQ-004", 403, "访客（只读）账号尝试写阅读队列", "访客账号只能阅读，不能修改阅读队列"),
]


def core_init(core):
    """扩展分发入口：保存 server 模块对象引用，并挂接合集成员变更后的队列清理。"""
    global CORE
    CORE = core
    _register_errors()
    _wrap_books_items()


def _register_errors():
    """把本模块错误码动态登记进 server 错误目录（不改动其它模块文件）。"""
    try:
        err_mod = getattr(CORE, "ERR", None)
        if err_mod is None:
            return
        existing = set(getattr(err_mod, "_BY_CODE", {}))
        for code, http, dev, msg in _READQ_ERRORS:
            if code in existing:
                continue
            err_mod.C.append({"code": code, "http": http, "dev": dev, "message": msg,
                               "action": "", "retryable": False, "log": False})
        err_mod._BY_CODE = {x["code"]: x for x in err_mod.C}
    except Exception:
        pass


# --------------------------------------------------------------------------
# 队列规范化与持久化（复用 shuge_books 存储/锁）
# --------------------------------------------------------------------------
def _item_ids(c):
    return [it.get("book_id") for it in c.get("items", []) if it.get("book_id")]


def _raw_queue(c):
    q = c.get("reading_queue")
    return q if isinstance(q, dict) else {}


def _prune_collections(cols):
    """把 queue.order / status / current 中已不存在于合集的 bid 清掉。

    返回是否有字段被改动（调用方决定是否落盘）。不修改 status 白名单之外的值。
    """
    changed = False
    for c in cols:
        q = _raw_queue(c)
        if not q:
            continue
        ids = set(_item_ids(c))
        order = [b for b in (q.get("order") or []) if b in ids]
        status = {k: v for k, v in (q.get("status") or {}).items()
                  if k in ids and v in STATUSES}
        current = q.get("current") or ""
        if current not in ids:
            current = ""
        if order != (q.get("order") or []) or status != (q.get("status") or {}) \
                or current != (q.get("current") or ""):
            q["order"] = order
            q["status"] = status
            q["current"] = current
            q["updated"] = time.time()
            c["reading_queue"] = q
            changed = True
    return changed


def _wrap_books_items():
    """合集成员增删后，同步清理已落盘队列里的失效 bid。

    shuge_books._handle_items 处理成员调整；本模块在其执行完成后复用其存储
    做一次懒清理（不改动 shuge_books.py 源码）。
    """
    if getattr(SB, "_readq_items_wrapped", False):
        return
    original = getattr(SB, "_handle_items", None)
    if not callable(original):
        return

    def wrapped(handler, body, cid):
        original(handler, body, cid)
        try:
            with SB._LOCK:
                cols = SB._load_collections()
                if _prune_collections(cols):
                    SB._save_collections(cols)
        except Exception:
            pass

    SB._handle_items = wrapped
    SB._readq_items_wrapped = True


def _normalized(c, bmap):
    """返回规范化后的队列视图数据。

    order 以已落盘 queue.order 为准，合集中缺失的 bid 记入 missing 并忽略；
    order 未覆盖的合集成员按 items 顺序补齐到尾部。status 缺省 unread。
    """
    ids = _item_ids(c)
    q = _raw_queue(c)
    raw_order = [b for b in (q.get("order") or []) if b]
    valid_ids = [b for b in ids]
    seen = set()
    order = []
    missing = []
    for bid in raw_order:
        if bid in seen:
            continue
        seen.add(bid)
        if bid in valid_ids:
            order.append(bid)
        else:
            missing.append(bid)
    for bid in valid_ids:
        if bid not in seen:
            seen.add(bid)
            order.append(bid)
    raw_status = q.get("status") or {}
    status = {}
    for bid in order:
        st = raw_status.get(bid)
        status[bid] = st if st in STATUSES else DEFAULT_STATUS
    current = q.get("current") or ""
    if current not in order:
        current = ""
    return {"order": order, "status": status, "current": current, "missing": missing}


def _item_view(c, bmap, norm, bid, pos):
    b = bmap.get(bid) or {}
    items_ids = _item_ids(c)
    return {
        "book_id": bid,
        "title": b.get("title") or b.get("name") or "",
        "author": b.get("author") or "",
        "order": pos,
        "index": items_ids.index(bid) if bid in items_ids else pos,
        "status": norm["status"].get(bid, DEFAULT_STATUS),
    }


def _queue_view(uid, c, bmap=None):
    if bmap is None:
        bmap = SB._book_map(uid)
    norm = _normalized(c, bmap)
    items = [_item_view(c, bmap, norm, bid, i) for i, bid in enumerate(norm["order"])]
    done = sum(1 for bid in norm["order"] if norm["status"].get(bid) == "read")
    # 下一本：从 current（或第一本）往后找第一本未读；不循环
    anchor = norm["current"] if norm["current"] in norm["order"] else (norm["order"][0] if norm["order"] else "")
    nxt = None
    if anchor in norm["order"]:
        ai = norm["order"].index(anchor)
        for bid in norm["order"][ai + 1:]:
            if norm["status"].get(bid) != "read":
                nxt = bid
                break
    return {
        "ok": True,
        "id": c.get("id"),
        "name": c.get("name") or "",
        "items": items,
        "current": norm["current"],
        "next": nxt,
        "done_count": done,
        "total": len(norm["order"]),
        "missing": norm["missing"],
    }


# --------------------------------------------------------------------------
# 校验与写盘
# --------------------------------------------------------------------------
def _err(handler, code, msg, http=400):
    handler.send_json({"error": msg, "message": msg, "code": code}, http)
    return True


def _is_guest(handler):
    return SB._is_guest(handler)


def _validate_body(uid, c, body):
    """校验 POST /queue 入参；返回 (order, status, current, err_payload)。"""
    ids = set(_item_ids(c))
    raw_order = body.get("order")
    order = None
    if raw_order is not None:
        if not isinstance(raw_order, list):
            return None, None, None, ("SH-READQ-001", "队列顺序必须是书编号列表")
        seen = set()
        order = []
        for raw in raw_order:
            bid = str(raw or "").strip()
            if not bid or bid in seen:
                continue
            seen.add(bid)
            if bid not in ids:
                return None, None, None, ("SH-READQ-001", "队列里的书在合集中找不到，请调整后再保存")
            order.append(bid)
        for bid in ids:
            if bid not in seen:
                seen.add(bid)
                order.append(bid)

    status = None
    raw_status = body.get("status")
    if raw_status is not None:
        if not isinstance(raw_status, dict):
            return None, None, None, ("SH-READQ-002", "阅读状态必须是书编号到状态的映射")
        status = {}
        for raw_bid, raw_st in raw_status.items():
            bid = str(raw_bid or "").strip()
            if bid not in ids:
                return None, None, None, ("SH-READQ-001", "队列里的书在合集中找不到，请调整后再保存")
            st = str(raw_st or "").strip()
            if st not in STATUSES:
                return None, None, None, ("SH-READQ-002", "阅读状态只能是未读/在读/已读")
            status[bid] = st

    current = None
    if "current" in body:
        current = str(body.get("current") or "").strip()
        if current and current not in ids:
            return None, None, None, ("SH-READQ-003", "当前在读的书不在这个合集里")
    return order, status, current, None


def _save_queue(c, order, status, current):
    """把校验后的队列写入合集定义（调用方需持有 SB._LOCK）。"""
    q = _raw_queue(c)
    if order is not None:
        q["order"] = order
    if status is not None:
        merged = dict(q.get("status") or {})
        merged.update(status)
        ids = set(_item_ids(c))
        q["status"] = {k: v for k, v in merged.items() if k in ids and v in STATUSES}
    if current is not None:
        q["current"] = current
    q["updated"] = time.time()
    c["reading_queue"] = q


# --------------------------------------------------------------------------
# 接口处理
# --------------------------------------------------------------------------
def _find_collection(cols, cid):
    return SB._find(cols, cid)


def _handle_get_queue(handler, cid):
    if not SB._ID_RE.fullmatch(cid or ""):
        return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)
    cols = SB._load_collections()
    c = _find_collection(cols, cid)
    if not c:
        return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)
    handler.send_json(_queue_view(handler.uid, c))
    return True


def _handle_post_queue(handler, body, cid):
    if _is_guest(handler):
        return _err(handler, "SH-READQ-004", "访客账号只能阅读，不能修改阅读队列", 403)
    if not SB._ID_RE.fullmatch(cid or ""):
        return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)

    with SB._LOCK:
        cols = SB._load_collections()
        c = _find_collection(cols, cid)
        if not c:
            return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)
        order, status, current, err = _validate_body(handler.uid, c, body or {})
        if err:
            return _err(handler, err[0], err[1], 400)
        _save_queue(c, order, status, current)
        SB._save_collections(cols)

    view = _queue_view(handler.uid, c)
    handler.send_json(view)
    return True


def _handle_queue_next(handler, body, cid):
    if _is_guest(handler):
        return _err(handler, "SH-READQ-004", "访客账号只能阅读，不能修改阅读队列", 403)
    if not SB._ID_RE.fullmatch(cid or ""):
        return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)

    body = body or {}
    after = str(body.get("after") or "").strip()
    mark_done = body.get("mark_done", True)
    if isinstance(mark_done, str):
        mark_done = mark_done.lower() not in ("0", "false", "no", "off")
    elif isinstance(mark_done, bool):
        pass
    else:
        mark_done = bool(mark_done)

    with SB._LOCK:
        cols = SB._load_collections()
        c = _find_collection(cols, cid)
        if not c:
            return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)
        ids = set(_item_ids(c))
        if after and after not in ids:
            return _err(handler, "SH-READQ-001", "队列里的书在合集中找不到，请调整后再保存", 400)

        norm = _normalized(c, SB._book_map(handler.uid))
        order = norm["order"]
        status = norm["status"]

        if after and mark_done:
            status[after] = "read"

        if after and after in order:
            # prev = 刚读完的这一卷（after）；next = 其后第一本未读，不循环
            prev = after
            nxt = None
            ai = order.index(after)
            for bid in order[ai + 1:]:
                if status.get(bid) != "read":
                    nxt = bid
                    break
        else:
            anchor = norm["current"] if norm["current"] in order else (order[0] if order else "")
            prev = anchor or None
            nxt = None
            if anchor in order:
                ai = order.index(anchor)
                for bid in order[ai + 1:]:
                    if status.get(bid) != "read":
                        nxt = bid
                        break

        q = _raw_queue(c)
        q["order"] = order
        q["status"] = status
        q["current"] = nxt or (after or norm["current"] or "")
        q["updated"] = time.time()
        c["reading_queue"] = q
        SB._save_collections(cols)

    bmap = SB._book_map(handler.uid)
    items = [_item_view(c, bmap, norm, bid, i) for i, bid in enumerate(order)]
    handler.send_json({"ok": True, "next": nxt, "prev": prev,
                       "finished": nxt is None, "items": items})
    return True


def handle(handler, method, path, qs, body):
    """已登录请求分发；仅承接 /api/virtual/<id>/queue* 路径，其余返回 False。"""
    if not isinstance(path, str) or not path.startswith("/api/virtual/"):
        return False
    seg = path[len("/api/virtual/"):].strip("/")
    parts = [p for p in seg.split("/") if p]
    if len(parts) < 2:
        return False
    cid = parts[0]

    if method == "GET" and len(parts) == 2 and parts[1] == "queue":
        return _handle_get_queue(handler, cid)
    if method == "POST" and len(parts) == 2 and parts[1] == "queue":
        return _handle_post_queue(handler, body, cid)
    if method == "POST" and len(parts) == 3 and parts[1] == "queue" and parts[2] == "next":
        return _handle_queue_next(handler, body, cid)
    return False
