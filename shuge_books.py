# -*- coding: utf-8 -*-
"""星流书阁 · P2 逻辑整本 / 虚拟合集（路由前缀 /api/virtual/**）。

把分卷 / 分册的多本书在逻辑上归成一个“整本”（虚拟合集）：
不移动、不改写原书文件，合集定义只落盘到 ``DATA_DIR/collections.json``，
books 表与原书文件一律不动。

能力：
  - 自动分组建议：按 series 优先、否则按规范化基础书名归组，作者不同不合并；
  - 合集的创建 / 改名 / 成员调整（set / add / remove / reorder）/ 删除；
  - 详情、阅读进度汇总、连续阅读（上一本 / 下一本）。

硬约束：零外联；并发写加模块级锁 + 临时文件原子替换；错误中文人话 + SH- 错误码。
"""
import json
import os
import re
import threading
import time
import uuid

CORE = None

_LOCK = threading.Lock()

MAX_COLLECTIONS = 200
MAX_ITEMS = 500
MAX_GROUPS = 200
MAX_NAME_LEN = 80
MAX_DESC_LEN = 500
MAX_AUTHOR_LEN = 100
# 估算阅读时长：按中文 400 字 / 分钟（仅用于前端展示，不写库）
WC_PER_MIN = 400

# 括号内版本 / 宣传词（完结、精校、全本、番外 等）
_VERSION_BRACKET_RE = re.compile(
    r"[\(（\[【][^）)\]】]{0,24}(?:完结|连载中?|精校版?|校对版?|完整版?|全本|未删减版?|典藏版?|"
    r"修订版?|出版版?|新修版?|精排版?|含番外|番外篇|番外)[^）)\]】]*[）)\]】]")
_VERSION_WORD_RE = re.compile(
    r"(完结|精校版?|校对版?|完整版?|全本|未删减版?|典藏版?|修订版?|精排版?|最新章节|"
    r"番外篇|番外|小说|下载|txt|epub|mobi|azw3)", re.I)

# 卷册标记：(正则, 类型)，按顺序抽取，命中第一条后剥离
_VOL_PATTERNS = [
    (re.compile(r"第\s*([0-9]+|[一二三四五六七八九十百]+)\s*[卷册部集篇]"), "num"),
    (re.compile(r"卷\s*([0-9]+|[一二三四五六七八九十百]+)"), "num"),
    (re.compile(r"Vol(?:ume)?\.?\s*([0-9]+)", re.I), "num"),
    (re.compile(r"Part\s*([0-9]+)", re.I), "num"),
    (re.compile(r"[（(]\s*([0-9]{1,2})\s*[）)]"), "num"),
    (re.compile(r"(上卷|中卷|下卷|上册|中册|下册)"), "cn"),
]
_STANDALONE_SD_RE = re.compile(r"(?:^|[\s\-—·])(上|中|下)(?:[\s\-—·]|$)")
_CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_SD_MAP = {"上": 1, "中": 2, "下": 3}

_ID_RE = re.compile(r"[0-9a-f]{6,32}")


# --------------------------------------------------------------------------
# 工具函数
# --------------------------------------------------------------------------
_VIRTUAL_ERRORS = [
    ("SH-VIRTUAL-001", 400, "合集名称为空或超过 80 字", "合集名称需要 1–80 个字"),
    ("SH-VIRTUAL-002", 400, "书单为空，至少需要收录一本书", "至少需要收录一本书"),
    ("SH-VIRTUAL-003", 400, "书单里有书在书库中不存在（已删除/被移动/编号错误）", "书单里的书在书库中找不到，无法收录"),
    ("SH-VIRTUAL-004", 404, "虚拟合集不存在或已被删除", "合集不存在或已被删除"),
    ("SH-VIRTUAL-005", 400, "合集数量或成员数量超过上限（200 个合集 / 每个 500 本）", "合集数量或成员数量超过上限"),
    ("SH-VIRTUAL-006", 400, "reorder 必须给出当前全部成员的一个排列", "重新排序必须给出当前全部成员的一个排列"),
    ("SH-VIRTUAL-007", 400, "指定作为封面的书不存在", "指定的封面书不存在"),
    ("SH-VIRTUAL-008", 400, "未知的成员调整方式", "未知的成员调整方式（set/add/remove/reorder）"),
    ("SH-VIRTUAL-009", 403, "访客（只读）账号尝试写合集", "访客账号只能阅读，不能修改合集"),
]


def _register_errors():
    """把本模块的错误码动态登记进 server 错误目录（不改动其它模块文件）。"""
    try:
        err_mod = getattr(CORE, "ERR", None)
        if err_mod is None:
            return
        existing = set(getattr(err_mod, "_BY_CODE", {}))
        for code, http, dev, msg in _VIRTUAL_ERRORS:
            if code in existing:
                continue
            err_mod.C.append({"code": code, "http": http, "dev": dev, "message": msg,
                               "action": "", "retryable": False, "log": False})
        err_mod._BY_CODE = {x["code"]: x for x in err_mod.C}
    except Exception:
        pass


def core_init(core):
    """扩展分发入口：保存 server 模块对象引用。"""
    global CORE
    CORE = core
    _register_errors()


def _col_path():
    return os.path.join(CORE.DATA_DIR, "collections.json")


def _cn_to_int(s):
    """中文 / 阿拉伯数字卷号转 int；无法解析返回 None。"""
    if s.isdigit():
        return int(s)
    if s in _CN_NUM:
        return _CN_NUM[s]
    if s == "十":
        return 10
    if s.startswith("十") and s[1:] in _CN_NUM:
        return 10 + _CN_NUM[s[1:]]
    if "十" in s:
        a, b = s.split("十", 1)
        tens = _CN_NUM.get(a, 1) if a else 1
        ones = _CN_NUM.get(b, 0) if b else 0
        return tens * 10 + ones
    return None


def _split_volume(title):
    """从标题中抽取卷序号，并返回剥离卷册标记后的标题。

    返回 (volume: int|None, cleaned_title: str)。
    """
    t = title or ""
    vol = None
    for rx, kind in _VOL_PATTERNS:
        m = rx.search(t)
        if not m:
            continue
        g = m.group(1) if kind == "num" else m.group(1)
        if kind == "cn":
            vol = _SD_MAP.get(g[0])
        else:
            vol = _cn_to_int(g)
        t = rx.sub(" ", t)
        break
    if vol is None:
        m = _STANDALONE_SD_RE.search(t)
        if m:
            vol = _SD_MAP[m.group(1)]
            t = t[:m.start()] + " " + t[m.end():]
    return vol, t


def _norm_base(title):
    """规范化基础书名（去版本词、去卷册标记、去标点空格、小写）。"""
    t = _VERSION_BRACKET_RE.sub(" ", title or "")
    _, t = _split_volume(t)
    t = _VERSION_WORD_RE.sub(" ", t)
    t = re.sub(r"[\s\.\-_·—:：,，!！?？、（）()\[\]【】《》<>~～'\"“”/\\]+", "", t)
    return t.lower()


def _norm_author(a):
    return re.sub(r"\s+", "", a or "").lower()


def _natural_key(s):
    """自然排序键：数字按数值比较，其余按文本比较。"""
    parts = re.split(r"(\d+)", (s or "").lower())
    return [int(p) if p.isdigit() else p for p in parts]


def _load_collections():
    """读取合集定义；损坏 / 缺失时返回空列表（不抛 500）。"""
    try:
        with open(_col_path(), encoding="utf-8") as f:
            data = json.load(f)
        cols = data.get("collections")
        if not isinstance(cols, list):
            return []
        out = []
        for c in cols:
            if not isinstance(c, dict):
                continue
            items = c.get("items")
            if not isinstance(items, list):
                continue
            c.setdefault("name", "")
            c.setdefault("author", "")
            c.setdefault("desc", "")
            c.setdefault("cover_bid", "")
            c.setdefault("created_at", 0)
            c.setdefault("updated_at", 0)
            out.append(c)
    except Exception:
        return []
    return out


def _save_collections(cols):
    """临时文件 + os.replace 原子替换落盘。"""
    tmp = _col_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"collections": cols}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _col_path())


# 第3波（数据安全）：合集删除前快照文件，供统一撤销中心（shuge_undo）还原；只记录定义，不复制书籍文件。
_COL_UNDO_FILE = "collections_undo.json"
_COL_UNDO_KEEP = 30


def _col_undo_path():
    return os.path.join(CORE.DATA_DIR, _COL_UNDO_FILE)


def _snapshot_deleted_collection(c):
    """删除前把合集对象追加到 collections_undo.json（保留最近 30 条）；失败静默，不阻断删除。"""
    try:
        path = _col_undo_path()
        batches = []
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("batches"), list):
                batches = data["batches"]
        except Exception:
            batches = []
        batches.append({
            "id": uuid.uuid4().hex[:12],
            "deleted_at": time.time(),
            "collection": dict(c),
        })
        batches = batches[-_COL_UNDO_KEEP:]
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"batches": batches}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        pass


def _all_books(uid):
    conn = CORE.db()
    try:
        rows = conn.execute(
            CORE.BOOK_SELECT + " WHERE COALESCE(b.missing,0)=0 AND b.kind='book'",
            (uid,)).fetchall()
        return [CORE.row_to_book(r) for r in rows]
    finally:
        conn.close()


def _book_map(uid):
    return {b["id"]: b for b in _all_books(uid)}


def _find(cols, cid):
    for c in cols:
        if c.get("id") == cid:
            return c
    return None


def _valid_ids(raw_ids, bmap):
    """去重并核对书存在；返回 (有效 id 顺序列表, 无效 id 列表)。"""
    valid, invalid, seen = [], [], set()
    for bid in raw_ids:
        bid = str(bid or "").strip()
        if not bid or bid in seen:
            continue
        seen.add(bid)
        if bid in bmap:
            valid.append(bid)
        else:
            invalid.append(bid)
    return valid, invalid


def _book_summary(b, order, label=""):
    wc = int(b.get("wc") or 0)
    return {
        "order": order,
        "book_id": b["id"],
        "label": label or "",
        "title": b.get("title") or b.get("name") or "",
        "author": b.get("author") or "",
        "ext": b.get("ext") or "",
        "wc": wc,
        "chapters": int(b.get("chapters") or 0),
        "status": b.get("status") or "unread",
        "pct": round(float(b.get("pct") or 0), 1),
        "has_cover": bool(b.get("has_cover")),
        "reading_time": int(round(wc / WC_PER_MIN)),
    }


def _missing_summary(order, bid, label=""):
    return {
        "order": order,
        "book_id": bid,
        "label": label or "",
        "title": "",
        "author": "",
        "ext": "",
        "wc": 0,
        "chapters": 0,
        "status": "missing",
        "pct": 0,
        "has_cover": False,
        "reading_time": 0,
    }


def _progress(items):
    done = reading = unread = 0
    pct_sum = 0.0
    for it in items:
        st = it.get("status") or "unread"
        if st == "done":
            done += 1
        elif st == "reading":
            reading += 1
        else:
            unread += 1
        pct_sum += float(it.get("pct") or 0)
    total = len(items)
    return {
        "done": done,
        "reading": reading,
        "unread": unread,
        "pct": round(pct_sum / total, 1) if total else 0.0,
    }


def _progress_list(p):
    return {"read": p["done"], "reading": p["reading"], "unread": p["unread"], "pct": p["pct"]}


def _detail(uid, c, bmap=None):
    if bmap is None:
        bmap = _book_map(uid)
    items = []
    for i, it in enumerate(c.get("items", [])):
        bid = it.get("book_id")
        b = bmap.get(bid)
        if b:
            items.append(_book_summary(b, i, it.get("label", "")))
        else:
            items.append(_missing_summary(i, bid, it.get("label", "")))
    return {
        "collection": {
            "id": c.get("id"),
            "name": c.get("name") or "",
            "author": c.get("author") or "",
            "desc": c.get("desc") or "",
            "cover_bid": c.get("cover_bid") or "",
            "created_at": c.get("created_at") or 0,
            "updated_at": c.get("updated_at") or 0,
        },
        "items": items,
        "total_wc": sum(x["wc"] for x in items),
        "total_chapters": sum(x["chapters"] for x in items),
        "progress": _progress(items),
    }


def _oplog(uid, action, detail):
    conn = CORE.db()
    try:
        CORE.add_oplog(conn, uid, action, detail)
        conn.commit()
    finally:
        conn.close()


def _err(handler, code, msg, http=400):
    handler.send_json({"error": msg, "message": msg, "code": code}, http)
    return True


def _is_guest(handler):
    return getattr(handler, "role", "anonymous") == "guest"


# --------------------------------------------------------------------------
# 自动分组建议
# --------------------------------------------------------------------------
def _build_groups(books, existing_ids, q=""):
    groups = {}
    for b in books:
        title = b.get("title") or b.get("name") or ""
        author = _norm_author(b.get("author"))
        series = (b.get("series") or "").strip()
        base = _norm_base(title)
        if series:
            key = ("S", author, series.lower())
            disp_name = series
        else:
            if not base:
                continue
            key = ("T", author, base)
            disp_name = base
        groups.setdefault(key, {"name": disp_name, "author": (b.get("author") or "").strip(),
                                "series": series, "members": []})["members"].append(b)

    q = q.lower().strip()
    out = []
    for key, g in groups.items():
        members = g["members"]
        if len(members) < 2:
            continue
        members.sort(key=lambda b: (
            (_split_volume(b.get("title") or b.get("name") or "")[0] or 9999),
            _natural_key(b.get("title") or b.get("name") or ""),
            b.get("added") or 0,
        ))
        if q:
            hay = (g["name"] + " " + g["author"] + " " +
                   " ".join((m.get("title") or m.get("name") or "") for m in members)).lower()
            if q not in hay:
                continue
        items = []
        for i, b in enumerate(members):
            vol, _ = _split_volume(b.get("title") or b.get("name") or "")
            items.append({
                "id": b["id"],
                "title": b.get("title") or b.get("name") or "",
                "volume": vol,
                "order": i,
                "ext": b.get("ext") or "",
                "wc": int(b.get("wc") or 0),
                "chapters": int(b.get("chapters") or 0),
                "has_cover": bool(b.get("has_cover")),
            })
        out.append({
            "key": "%s:%s" % (key[0], key[2]),
            "name": g["name"],
            "author": g["author"],
            "series": g["series"],
            "items": items,
            "total_wc": sum(x["wc"] for x in items),
            "total_chapters": sum(x["chapters"] for x in items),
            "reading_count": sum(1 for b in members if b["id"] in existing_ids),
        })
        if len(out) >= MAX_GROUPS:
            break
    out.sort(key=lambda x: x["name"])
    return out


# --------------------------------------------------------------------------
# 接口处理
# --------------------------------------------------------------------------
def _handle_suggest(handler, qs):
    q = (qs.get("q", [""])[0] or "").strip()
    cols = _load_collections()
    existing = set()
    for c in cols:
        for it in c.get("items", []):
            if it.get("book_id"):
                existing.add(it["book_id"])
    groups = _build_groups(_all_books(handler.uid), existing, q)
    handler.send_json({"groups": groups})
    return True


def _handle_list(handler):
    cols = _load_collections()
    bmap = _book_map(handler.uid)
    out = []
    for c in cols:
        items = []
        for i, it in enumerate(c.get("items", [])):
            b = bmap.get(it.get("book_id"))
            if b:
                items.append(_book_summary(b, i, it.get("label", "")))
        prog = _progress(items)
        out.append({
            "id": c.get("id"),
            "name": c.get("name") or "",
            "author": c.get("author") or "",
            "desc": c.get("desc") or "",
            "count": len(c.get("items", [])),
            "total_wc": sum(x["wc"] for x in items),
            "total_chapters": sum(x["chapters"] for x in items),
            "cover_bid": c.get("cover_bid") or "",
            "updated_at": c.get("updated_at") or c.get("created_at") or 0,
            "progress": _progress_list(prog),
        })
    out.sort(key=lambda x: x["updated_at"] or 0, reverse=True)
    handler.send_json({"items": out})
    return True


def _handle_create(handler, body):
    if _is_guest(handler):
        return _err(handler, "SH-VIRTUAL-009", "访客账号只能阅读，不能修改合集", 403)

    name = str(body.get("name") or "").strip()
    if not name or len(name) > MAX_NAME_LEN:
        return _err(handler, "SH-VIRTUAL-001", "合集名称需要 1–80 个字", 400)

    labels = {}
    raw_items = body.get("items")
    if isinstance(raw_items, list) and raw_items:
        raw_ids = []
        for it in raw_items:
            if isinstance(it, dict) and it.get("book_id"):
                bid = str(it["book_id"]).strip()
                labels[bid] = str(it.get("label") or "")
                raw_ids.append(bid)
    elif isinstance(body.get("book_ids"), list):
        raw_ids = [str(x) for x in body["book_ids"]]
    else:
        raw_ids = []

    if not raw_ids:
        return _err(handler, "SH-VIRTUAL-002", "至少需要收录一本书", 400)

    bmap = _book_map(handler.uid)
    valid, invalid = _valid_ids(raw_ids, bmap)
    if not valid:
        return _err(handler, "SH-VIRTUAL-003", "书单里的书在书库中找不到，无法收录", 400)
    if len(valid) > MAX_ITEMS:
        return _err(handler, "SH-VIRTUAL-005", "单个合集最多收录 500 本书", 400)

    author = str(body.get("author") or "").strip()[:MAX_AUTHOR_LEN]
    desc = str(body.get("desc") or "").strip()[:MAX_DESC_LEN]
    cover_bid = str(body.get("cover_bid") or "").strip()
    if cover_bid and cover_bid not in bmap:
        return _err(handler, "SH-VIRTUAL-007", "指定的封面书不存在", 400)

    now = time.time()
    with _LOCK:
        cols = _load_collections()
        if len(cols) >= MAX_COLLECTIONS:
            return _err(handler, "SH-VIRTUAL-005", "合集数量已达上限 200 个，请先整理旧合集", 400)
        cid = uuid.uuid4().hex[:10]
        collection = {
            "id": cid,
            "name": name,
            "author": author,
            "desc": desc,
            "cover_bid": cover_bid,
            "created_at": now,
            "updated_at": now,
            "items": [{"book_id": bid, "label": labels.get(bid, "")} for bid in valid],
        }
        cols.append(collection)
        _save_collections(cols)

    _oplog(handler.uid, "virtual_create", "%s（%d 本）" % (name, len(valid)))
    handler.send_json({"ok": True, "id": cid, "collection": _detail(handler.uid, collection, bmap),
                       "invalid": invalid})
    return True


def _handle_detail(handler, cid):
    if not _ID_RE.fullmatch(cid or ""):
        return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)
    cols = _load_collections()
    c = _find(cols, cid)
    if not c:
        return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)
    handler.send_json(_detail(handler.uid, c))
    return True


def _handle_update(handler, body, cid):
    if _is_guest(handler):
        return _err(handler, "SH-VIRTUAL-009", "访客账号只能阅读，不能修改合集", 403)
    if not _ID_RE.fullmatch(cid or ""):
        return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)

    bmap = _book_map(handler.uid)
    with _LOCK:
        cols = _load_collections()
        c = _find(cols, cid)
        if not c:
            return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)

        if "name" in body:
            name = str(body.get("name") or "").strip()
            if not name or len(name) > MAX_NAME_LEN:
                return _err(handler, "SH-VIRTUAL-001", "合集名称需要 1–80 个字", 400)
            c["name"] = name
        if "author" in body:
            c["author"] = str(body.get("author") or "").strip()[:MAX_AUTHOR_LEN]
        if "desc" in body:
            c["desc"] = str(body.get("desc") or "").strip()[:MAX_DESC_LEN]
        if "cover_bid" in body:
            cover_bid = str(body.get("cover_bid") or "").strip()
            if cover_bid and cover_bid not in bmap:
                return _err(handler, "SH-VIRTUAL-007", "指定的封面书不存在", 400)
            c["cover_bid"] = cover_bid
        c["updated_at"] = time.time()
        _save_collections(cols)

    _oplog(handler.uid, "virtual_update", c.get("name") or cid)
    handler.send_json({"ok": True, "collection": _detail(handler.uid, c, bmap)})
    return True


def _handle_items(handler, body, cid):
    if _is_guest(handler):
        return _err(handler, "SH-VIRTUAL-009", "访客账号只能阅读，不能修改合集", 403)
    if not _ID_RE.fullmatch(cid or ""):
        return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)

    mode = str(body.get("mode") or "").strip()
    if mode not in ("set", "add", "remove", "reorder"):
        return _err(handler, "SH-VIRTUAL-008", "未知的成员调整方式（set/add/remove/reorder）", 400)

    raw_ids = body.get("book_ids")
    if not isinstance(raw_ids, list):
        raw_ids = []
    raw_ids = [str(x) for x in raw_ids]
    order = body.get("order")
    if not isinstance(order, list):
        order = []
    order = [str(x) for x in order]

    bmap = _book_map(handler.uid)
    invalid = []
    with _LOCK:
        cols = _load_collections()
        c = _find(cols, cid)
        if not c:
            return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)

        current = [it.get("book_id") for it in c.get("items", [])]

        if mode == "set":
            valid, invalid = _valid_ids(raw_ids, bmap)
            if not valid:
                return _err(handler, "SH-VIRTUAL-002", "至少需要保留一本书", 400)
            if len(valid) > MAX_ITEMS:
                return _err(handler, "SH-VIRTUAL-005", "单个合集最多收录 500 本书", 400)
            c["items"] = [{"book_id": bid, "label": ""} for bid in valid]
        elif mode == "add":
            valid, invalid = _valid_ids(raw_ids, bmap)
            existing = set(current)
            new_items = [{"book_id": bid, "label": ""} for bid in valid if bid not in existing]
            if len(c["items"]) + len(new_items) > MAX_ITEMS:
                return _err(handler, "SH-VIRTUAL-005", "单个合集最多收录 500 本书", 400)
            c["items"].extend(new_items)
        elif mode == "remove":
            rm = set(raw_ids)
            c["items"] = [it for it in c.get("items", []) if it.get("book_id") not in rm]
        elif mode == "reorder":
            if len(order) != len(current) or set(order) != set(current):
                return _err(handler, "SH-VIRTUAL-006", "重新排序必须给出当前全部成员的一个排列", 400)
            by = {it.get("book_id"): it for it in c["items"]}
            c["items"] = [by[bid] for bid in order]

        c["updated_at"] = time.time()
        _save_collections(cols)

    _oplog(handler.uid, "virtual_items", "%s mode=%s" % (c.get("name") or cid, mode))
    handler.send_json({"ok": True, "invalid": invalid, **_detail(handler.uid, c, bmap)})
    return True


def _handle_delete(handler, cid):
    if _is_guest(handler):
        return _err(handler, "SH-VIRTUAL-009", "访客账号只能阅读，不能修改合集", 403)
    if not _ID_RE.fullmatch(cid or ""):
        return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)
    with _LOCK:
        cols = _load_collections()
        c = _find(cols, cid)
        if not c:
            return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)
        _snapshot_deleted_collection(c)  # 第3波：删除前快照，供撤销中心还原
        cols = [x for x in cols if x.get("id") != cid]
        _save_collections(cols)
    _oplog(handler.uid, "virtual_delete", c.get("name") or cid)
    handler.send_json({"ok": True})
    return True


def _handle_next(handler, qs, cid):
    if not _ID_RE.fullmatch(cid or ""):
        return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)
    cols = _load_collections()
    c = _find(cols, cid)
    if not c:
        return _err(handler, "SH-VIRTUAL-004", "合集不存在或已被删除", 404)

    ids = [it.get("book_id") for it in c.get("items", [])]
    bmap = _book_map(handler.uid)
    bid = (qs.get("book_id", [""])[0] or "").strip()
    try:
        index = ids.index(bid)
    except ValueError:
        index = -1
    total = len(ids)
    if index >= 0:
        prev = ids[index - 1] if index > 0 else None
        nxt = ids[index + 1] if index < total - 1 else None
    else:
        prev = None
        nxt = ids[0] if total > 0 else None
    items = [{"book_id": b, "title": (bmap.get(b) or {}).get("title") or "", "order": i}
             for i, b in enumerate(ids)]
    handler.send_json({"ok": True, "index": index, "total": total,
                       "prev": prev, "next": nxt, "items": items})
    return True


def handle(handler, method, path, qs, body):
    """已登录请求分发；非 /api/virtual/** 路径一律返回 False。"""
    if not isinstance(path, str) or not path.startswith("/api/virtual/"):
        return False
    seg = path[len("/api/virtual/"):].strip("/")
    parts = [p for p in seg.split("/") if p]

    if method == "GET":
        if parts == ["suggest"]:
            return _handle_suggest(handler, qs)
        if parts == ["list"]:
            return _handle_list(handler)
        if len(parts) == 1:
            return _handle_detail(handler, parts[0])
        if len(parts) == 2 and parts[1] == "next":
            return _handle_next(handler, qs, parts[0])
        return False

    if method == "POST":
        if parts == ["create"]:
            return _handle_create(handler, body or {})
        if len(parts) == 2 and parts[1] == "update":
            return _handle_update(handler, body or {}, parts[0])
        if len(parts) == 2 and parts[1] == "items":
            return _handle_items(handler, body or {}, parts[0])
        if len(parts) == 2 and parts[1] == "delete":
            return _handle_delete(handler, parts[0])
        return False

    return False
