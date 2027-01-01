# -*- coding: utf-8 -*-
"""星流书阁 第3波 · 版本族（同一作品的不同格式 / 副本 / 版本归组）。

路由前缀 /api/versions/**，由 shuge_extapi 登录后分发：
    GET  /api/versions/families        版本族列表（已登录可读）
    POST /api/versions/set_primary     指定族内主版本（非访客）
    POST /api/versions/group           手动建组（强制合并，非访客）
    POST /api/versions/detach          移出手动组 / 隐藏自动族成员（非访客）

硬约束（见 wave3 契约 A 节）：
  - 纯标准库、零外联；覆盖数据落 CORE.DATA_DIR/version_families.json；
  - 自动族按「规范化书名 + 规范化作者」归并，内容指纹复用 CORE.file_fingerprint
    （大小 + 头/尾抽样，大文件不整读），请求内按 bid 缓存；
  - 绝不物理删除副本，不改 books 表与书库文件；手动组只记录 bid 列表；
  - 自动族仅展示成员数 ≥2 的族；已隐藏的族 / 成员不出现在列表。
"""
import hashlib
import json
import os
import re
import threading
import time
import uuid

CORE = None
_LOCK = threading.Lock()

STORAGE_FILE = "version_families.json"
MAX_FAMILIES = 200

# 括号内版本 / 宣传词（完结、精校、全本、番外 等），与 shuge_books 口径一致
_VERSION_BRACKET_RE = re.compile(
    r"[\(（\[【][^）)\]】]{0,24}(?:完结|连载中?|精校版?|校对版?|完整版?|全本|未删减版?|典藏版?|"
    r"修订版?|出版版?|新修版?|精排版?|含番外|番外篇|番外)[^）)\]】]*[）)\]】]")
_VERSION_WORD_RE = re.compile(
    r"(完结|精校版?|校对版?|完整版?|全本|未删减版?|典藏版?|修订版?|精排版?|最新章节|"
    r"番外篇|番外|小说|下载|txt|epub|mobi|azw3)", re.I)
_VOL_PATTERNS = [
    (re.compile(r"第\s*([0-9]+|[一二三四五六七八九十百]+)\s*[卷册部集篇]"), "num"),
    (re.compile(r"卷\s*([0-9]+|[一二三四五六七八九十百]+)"), "num"),
    (re.compile(r"Vol(?:ume)?\.?\s*([0-9]+)", re.I), "num"),
]
_NOISE_RE = re.compile(r"[\s\.\-_·—:：,，!！?？、（）()\[\]【】《》<>~～'\"“”/\\]+")
_COPY_RE = re.compile(r"(?:副本|copy|copy\s*\d*)", re.I)
_ID_RE = re.compile(r"^[0-9a-fA-F]{6,16}$")


def core_init(core):
    global CORE
    CORE = core


# --------------------------------------------------------------------------
# 规范化
# --------------------------------------------------------------------------
def _split_volume(title):
    t = title or ""
    for rx, _kind in _VOL_PATTERNS:
        m = rx.search(t)
        if m:
            t = rx.sub(" ", t)
            break
    return t


def _norm_title(title):
    """规范化书名：去版本词 / 卷册标记 / 标点空格 / 大小写，去尾部「(2)」「副本」噪声。"""
    t = _VERSION_BRACKET_RE.sub(" ", title or "")
    t = _split_volume(t)
    t = _VERSION_WORD_RE.sub(" ", t)
    t = _COPY_RE.sub(" ", t)
    t = _NOISE_RE.sub("", t)
    # 尾部残留的「2 / 二」之类副本序号
    t = re.sub(r"[0-9一二三四五六七八九十]+$", "", t)
    return t.lower().strip()


def _norm_author(author):
    return re.sub(r"\s+", "", author or "").lower()


def _auto_family_id(norm_t, norm_a):
    return "auto_" + hashlib.md5((norm_t + "|" + norm_a).encode("utf-8")).hexdigest()[:12]


# --------------------------------------------------------------------------
# 持久化（临时文件 + os.replace 原子替换）
# --------------------------------------------------------------------------
def _storage_path():
    return os.path.join(CORE.DATA_DIR, STORAGE_FILE)


def _load_storage():
    try:
        with open(_storage_path(), encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        out = {"primary": {}, "manual_groups": [], "hidden": []}
        prim = data.get("primary")
        if isinstance(prim, dict):
            out["primary"] = {str(k): str(v) for k, v in prim.items()}
        groups = data.get("manual_groups")
        if isinstance(groups, list):
            for g in groups:
                if isinstance(g, dict) and isinstance(g.get("bids"), list):
                    out["manual_groups"].append({
                        "id": str(g.get("id") or ""),
                        "title": str(g.get("title") or ""),
                        "bids": [str(x) for x in g["bids"] if str(x)],
                    })
        hidden = data.get("hidden")
        if isinstance(hidden, list):
            out["hidden"] = [str(x) for x in hidden if str(x)]
        return out
    except Exception:
        return {"primary": {}, "manual_groups": [], "hidden": []}


def _save_storage(storage):
    tmp = _storage_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(storage, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _storage_path())


# --------------------------------------------------------------------------
# 书库读取（只读）
# --------------------------------------------------------------------------
def _all_books():
    conn = CORE.db()
    try:
        rows = conn.execute(
            "SELECT id, relpath, name, ext, kind, size, title, author, missing "
            "FROM books WHERE kind='book'").fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []
    finally:
        conn.close()


def _book_full(b):
    rel = b.get("relpath") or ""
    if not rel:
        return ""
    return os.path.join(CORE.LIB_DIR, *rel.split("/"))


def _fingerprints(books):
    """按 bid 计算内容指纹（缺失文件返回 ""）；请求内缓存，避免重复读大文件。"""
    fp = {}
    for b in books:
        bid = b["id"]
        full = _book_full(b)
        if full and os.path.isfile(full):
            try:
                fp[bid] = CORE.file_fingerprint(full)
            except Exception:
                fp[bid] = ""
        else:
            fp[bid] = ""
    return fp


def _member_item(b, is_primary=False):
    return {
        "bid": b["id"],
        "title": b.get("title") or b.get("name") or "",
        "author": b.get("author") or "",
        "ext": b.get("ext") or "",
        "size": int(b.get("size") or 0),
        "relpath": b.get("relpath") or "",
        "missing": int(b.get("missing") or 0) == 1,
        "is_primary": bool(is_primary),
    }


# --------------------------------------------------------------------------
# 分组组装
# --------------------------------------------------------------------------
def _group_families(books, storage, fps):
    hidden = set(storage.get("hidden") or [])
    primary = storage.get("primary") or {}

    # 自动族：规范化书名 + 规范化作者
    auto_groups = {}
    for b in books:
        nt = _norm_title(b.get("title") or b.get("name") or "")
        na = _norm_author(b.get("author"))
        if not nt:
            continue
        fid = _auto_family_id(nt, na)
        auto_groups.setdefault(fid, []).append(b)

    families = []

    def _hidden_member(fid, bid):
        return fid in hidden or (fid + ":" + bid) in hidden

    # 自动族：仅成员 ≥2；隐藏族 / 成员剔除
    for fid, members in auto_groups.items():
        if fid in hidden:
            continue
        members = [b for b in members if not _hidden_member(fid, b["id"])]
        if len(members) < 2:
            continue
        members.sort(key=lambda x: (x.get("title") or x.get("name") or "", x.get("ext") or ""))
        prim_bid = primary.get(fid)
        if prim_bid not in {b["id"] for b in members}:
            prim_bid = members[0]["id"]
        title = next((b.get("title") or b.get("name") or "") for b in members)
        author = next(((b.get("author") or "") for b in members if b.get("author")), "")
        families.append({
            "id": fid,
            "title": title,
            "author": author,
            "auto": True,
            "primary_bid": prim_bid,
            "members": [_member_item(b, b["id"] == prim_bid) for b in members],
        })

    # 手动组：bid 可能已被移除/缺失，按现存书组装
    bmap = {b["id"]: b for b in books}
    for g in storage.get("manual_groups") or []:
        members = [bmap[bid] for bid in g["bids"] if bid in bmap]
        if len(members) < 2:
            continue
        fid = g["id"]
        prim_bid = primary.get(fid)
        if prim_bid not in {b["id"] for b in members}:
            prim_bid = members[0]["id"]
        families.append({
            "id": fid,
            "title": g.get("title") or (members[0].get("title") or members[0].get("name") or ""),
            "author": next(((b.get("author") or "") for b in members if b.get("author")), ""),
            "auto": False,
            "primary_bid": prim_bid,
            "members": [_member_item(b, b["id"] == prim_bid) for b in members],
        })

    families.sort(key=lambda x: (-len(x["members"]), x["title"]))
    return families[:MAX_FAMILIES]


def _find_family(storage, fid):
    """返回 (kind, group_dict)；kind ∈ auto/manual/none。"""
    if fid.startswith("auto_"):
        return "auto", None
    for g in storage.get("manual_groups") or []:
        if g["id"] == fid:
            return "manual", g
    return "none", None


# --------------------------------------------------------------------------
# 接口处理
# --------------------------------------------------------------------------
def _err(handler, msg, http=400, code="SH-VALIDATION-003"):
    handler.send_json({"error": msg, "message": msg, "code": code}, http)
    return True


def _handle_list(handler, qs):
    books = _all_books()
    fps = _fingerprints(books)
    storage = _load_storage()
    families = _group_families(books, storage, fps)
    handler.send_json({"families": families})
    return True


def _handle_set_primary(handler, body):
    fid = str(body.get("family_id") or "").strip()
    bid = str(body.get("bid") or "").strip()
    if not fid or not bid:
        return _err(handler, "缺少族编号或书籍编号", 400)
    if not _ID_RE.fullmatch(bid):
        return _err(handler, "书籍编号格式非法", 400)
    with _LOCK:
        storage = _load_storage()
        kind, group = _find_family(storage, fid)
        if kind == "none":
            return _err(handler, "版本族不存在", 404)
        books = {b["id"]: b for b in _all_books()}
        if bid not in books:
            return _err(handler, "要设为主版本的书不存在", 404)
        if kind == "manual":
            if bid not in group["bids"]:
                return _err(handler, "该书不在此手动组内", 400)
        else:
            # 自动族：bid 必须与族内其它成员同规范化书名 / 作者
            target = books[bid]
            nt = _norm_title(target.get("title") or target.get("name") or "")
            na = _norm_author(target.get("author"))
            if _auto_family_id(nt, na) != fid:
                return _err(handler, "该书不在此版本族内", 400)
        storage.setdefault("primary", {})[fid] = bid
        _save_storage(storage)
    try:
        conn = CORE.db()
        try:
            CORE.add_oplog(conn, handler.uid, "version_primary",
                           "版本族 %s 主版本设为 %s" % (fid, bid))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass
    handler.send_json({"ok": True, "family_id": fid, "primary_bid": bid})
    return True


def _handle_group(handler, body):
    title = str(body.get("title") or "").strip()[:100]
    raw_bids = body.get("bids")
    if not isinstance(raw_bids, list):
        return _err(handler, "bids 必须是书籍编号数组", 400)
    bids = []
    for x in raw_bids:
        x = str(x).strip()
        if x and _ID_RE.fullmatch(x) and x not in bids:
            bids.append(x)
    if len(bids) < 2:
        return _err(handler, "手动组至少需要收录 2 本书", 400)
    books = {b["id"]: b for b in _all_books()}
    missing = [b for b in bids if b not in books]
    if missing:
        return _err(handler, "书单里的书在书库中找不到：%s" % ", ".join(missing[:5]), 400)
    if not title:
        title = next((books[b].get("title") or books[b].get("name") or "") for b in bids)
    with _LOCK:
        storage = _load_storage()
        gid = "man_" + uuid.uuid4().hex[:12]
        storage["manual_groups"].append({"id": gid, "title": title, "bids": bids})
        _save_storage(storage)
    try:
        conn = CORE.db()
        try:
            CORE.add_oplog(conn, handler.uid, "version_group", "手动版本组《%s》（%d 本）" % (title, len(bids)))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass
    handler.send_json({"ok": True, "id": gid, "title": title, "bids": bids})
    return True


def _handle_detach(handler, body):
    fid = str(body.get("family_id") or "").strip()
    bid = str(body.get("bid") or "").strip()
    if not fid or not bid:
        return _err(handler, "缺少族编号或书籍编号", 400)
    with _LOCK:
        storage = _load_storage()
        kind, group = _find_family(storage, fid)
        if kind == "none":
            return _err(handler, "版本族不存在", 404)
        if kind == "manual":
            if bid not in group["bids"]:
                return _err(handler, "该书不在此手动组内", 400)
            group["bids"] = [x for x in group["bids"] if x != bid]
            # 空组直接移除（只删本地分组记录，不碰书库文件）
            storage["manual_groups"] = [g for g in storage["manual_groups"] if g["bids"]]
        else:
            entry = fid + ":" + bid
            if entry not in storage["hidden"]:
                storage["hidden"].append(entry)
        storage.get("primary", {}).pop(fid + ":" + bid, None)
        _save_storage(storage)
    handler.send_json({"ok": True, "family_id": fid, "bid": bid})
    return True


def handle(handler, method, path, qs, body):
    if not isinstance(path, str) or not path.startswith("/api/versions/"):
        return False
    body = body if isinstance(body, dict) else {}

    if method == "GET" and path == "/api/versions/families":
        return _handle_list(handler, qs)

    if method != "POST":
        return False

    # 写操作：访客只读（沿用库内写操作惯例）
    if getattr(handler, "role", "guest") == "guest":
        return _err(handler, "访客账号只能阅读，不能修改", 403, "SH-AUTH-004")

    if path == "/api/versions/set_primary":
        return _handle_set_primary(handler, body)
    if path == "/api/versions/group":
        return _handle_group(handler, body)
    if path == "/api/versions/detach":
        return _handle_detach(handler, body)
    return False
