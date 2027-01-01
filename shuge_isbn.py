# -*- coding: utf-8 -*-
"""星流书阁 · ISBN 本地查重（完全离线，不联网查任何书目库）。

用途：在搜索框输入 ISBN-10 / ISBN-13（可带连字符/空格）时，只在本地书库里比对：
  1) 书名 / 作者 / 系列 / 文件名 / 简介 / 元数据 JSON 中是否出现同一 ISBN；
  2) EPUB 的 OPF 元数据中 dc:identifier 是否含同一 ISBN（结果按书缓存，文件变化自动失效）。
不做在线查询、不做愿望清单、不修改任何书籍数据。
"""
import os
import re
import json
import time
import zipfile
import threading

CORE = None
_LOCK = threading.Lock()
_CACHE = None
_ID_RE = re.compile(r"(?:urn:isbn:|isbn[:\s]*)?([0-9][0-9\-\s]{8,20}[0-9Xx])", re.I)


def core_init(core):
    global CORE, _CACHE
    CORE = core
    _CACHE = None


def _cache_path():
    return os.path.join(CORE.DATA_DIR, "isbn_index.json")


def _load_cache():
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    try:
        with open(_cache_path(), "r", encoding="utf-8") as f:
            obj = json.load(f)
        if isinstance(obj, dict) and isinstance(obj.get("books"), dict):
            _CACHE = obj
            return _CACHE
    except Exception:
        pass
    _CACHE = {"books": {}}
    return _CACHE


def _save_cache():
    cache = _CACHE
    if cache is None:
        return
    # 只保留最近 2000 本，避免缓存无限膨胀
    books = cache.get("books") or {}
    if len(books) > 2000:
        keep = sorted(books.items(), key=lambda kv: kv[1].get("at", 0), reverse=True)[:2000]
        cache["books"] = dict(keep)
    p = _cache_path()
    try:
        tmp = p + ".tmp-%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception:
        pass


def _digits(s):
    return re.sub(r"[^0-9Xx]", "", str(s or "")).upper()


def _valid_isbn10(s):
    if len(s) != 10 or not s[:9].isdigit() or (not s[9].isdigit() and s[9] != "X"):
        return False
    total = 0
    for i, ch in enumerate(s[:9]):
        total += (10 - i) * int(ch)
    check = (11 - (total % 11)) % 11
    return (10 if check == 10 else check) == (10 if s[9] == "X" else int(s[9]))


def _valid_isbn13(s):
    if len(s) != 13 or not s.isdigit() or not s.startswith(("978", "979")):
        return False
    total = 0
    for i, ch in enumerate(s[:12]):
        total += int(ch) * (1 if i % 2 == 0 else 3)
    check = (10 - (total % 10)) % 10
    return check == int(s[12])


def normalize(raw):
    d = _digits(raw)
    if d.endswith("X") and len(d) != 10:
        return None
    if len(d) == 13:
        return {"isbn13": d, "isbn10": None, "valid": _valid_isbn13(d), "fmt": "ISBN-13"}
    if len(d) == 10:
        if not _valid_isbn10(d):
            return {"isbn13": None, "isbn10": d, "valid": False, "fmt": "ISBN-10"}
        core12 = "978" + d[:9]
        total = 0
        for i, ch in enumerate(core12):
            total += int(ch) * (1 if i % 2 == 0 else 3)
        check = (10 - (total % 10)) % 10
        return {"isbn13": core12 + str(check), "isbn10": d, "valid": True, "fmt": "ISBN-10"}
    return None


def _all_forms(norm):
    out = set()
    for k in ("isbn13", "isbn10"):
        v = norm.get(k)
        if v:
            out.add(v)
            out.add(v.replace("-", ""))
    return out


def _epub_isbns(full_path):
    """只读 EPUB 的 OPF/NCX 等小体积 XML 元数据，找 dc:identifier 中的 ISBN。"""
    found = set()
    try:
        with zipfile.ZipFile(full_path) as z:
            infos = z.infolist()
            names = [i.filename for i in infos if i.filename.lower().endswith(".opf")][:4]
            for nm in names:
                info = z.getinfo(nm)
                if info.file_size > 2 * 1024 * 1024:
                    continue
                data = z.read(nm).decode("utf-8", "replace")
                for m in re.finditer(r"<dc:identifier[^>]*>(.*?)</dc:identifier>", data, re.I | re.S):
                    for mm in _ID_RE.finditer(m.group(1)):
                        d = _digits(mm.group(1))
                        if len(d) in (10, 13):
                            found.add(d)
    except Exception:
        return found
    return found


def _book_isbns_from_row(book, meta_raw):
    found = set()
    text = " ".join(str(book.get(k) or "") for k in ("title", "author", "series", "name", "description"))
    try:
        meta = json.loads(meta_raw or "{}") if isinstance(meta_raw, str) else (meta_raw or {})
        if isinstance(meta, dict):
            text += " " + json.dumps(meta, ensure_ascii=False)
    except Exception:
        text += " " + str(meta_raw or "")
    for m in _ID_RE.finditer(text):
        d = _digits(m.group(1))
        if len(d) in (10, 13):
            found.add(d)
    return found


def _lookup(handler, raw):
    norm = normalize(raw)
    if not norm:
        return {"ok": True, "valid": False, "input": str(raw)[:60], "matches": [], "count": 0,
                "message": "请输入 10 位或 13 位 ISBN（可带连字符）"}
    forms = _all_forms(norm)
    conn = CORE.db()
    try:
        rows = conn.execute(
            "SELECT b.id, b.title, b.name, b.author, b.series, b.description, b.ext, b.relpath, b.size, b.mtime, COALESCE(b.meta,'{}') AS meta "
            "FROM books b WHERE COALESCE(b.missing,0)=0 AND b.kind='book' ORDER BY b.added DESC").fetchall()
    finally:
        conn.close()
    matches = []
    scan_left = 60
    epub_scanned = 0
    cache = _load_cache()
    cache_dirty = False
    for r in rows:
        b = dict(r)
        hits = set()
        reason = ""
        for f in _book_isbns_from_row(b, b.get("meta")):
            ff = f
            if ff in forms:
                hits.add(ff)
        # 也用校验后的形式把 13 位/10 位互转后比较
        for ff in list(hits):
            n2 = normalize(ff)
            if n2 and n2.get("valid"):
                for alt in _all_forms(n2):
                    if alt in forms:
                        hits.add(ff)
        if hits:
            reason = "图书信息含该 ISBN"
        else:
            ext = (b.get("ext") or "").lower()
            if ext == "epub" and scan_left > 0 and (b.get("size") or 0) <= 80 * 1024 * 1024:
                sig = "%s:%s" % (b.get("mtime") or 0, b.get("size") or 0)
                rec = cache["books"].get(b["id"])
                if not rec or rec.get("sig") != sig:
                    full = os.path.join(CORE.LIB_DIR, *str(b.get("relpath") or "").split("/"))
                    vals = _epub_isbns(full) if os.path.isfile(full) else set()
                    rec = {"sig": sig, "isbns": sorted(vals)[:20], "at": time.time()}
                    cache["books"][b["id"]] = rec
                    cache_dirty = True
                    scan_left -= 1
                    epub_scanned += 1
                for f in rec.get("isbns") or []:
                    if f in forms:
                        hits.add(f)
                if hits:
                    reason = "EPUB 元数据（dc:identifier）含该 ISBN"
        if hits:
            matches.append({
                "id": b["id"], "title": b.get("title") or b.get("name") or "未命名",
                "author": b.get("author") or "", "ext": b.get("ext") or "",
                "relpath": b.get("relpath") or "", "reason": reason,
                "isbn": sorted(hits)[0],
            })
    if cache_dirty:
        with _LOCK:
            _save_cache()
    msg = ("本地书库已收录该 ISBN（%d 本）" % len(matches)) if matches else "本地书库未找到该 ISBN"
    if not norm["valid"]:
        msg = "ISBN 校验位不正确，请检查后重试" + ("（本地也未找到）" if not matches else "")
    return {"ok": True, "input": str(raw)[:60], "normalized": norm.get("isbn13") or norm.get("isbn10"),
            "isbn10": norm.get("isbn10"), "isbn13": norm.get("isbn13"), "valid": bool(norm["valid"]),
            "fmt": norm["fmt"], "matches": matches, "count": len(matches),
            "epub_scanned": epub_scanned, "message": msg}


def handle(handler, method, path, qs, body):
    if path == "/api/isbn/lookup" and method == "GET":
        raw = (qs.get("isbn", [""])[0] or "").strip()
        if not raw:
            handler.send_json({"error": "请输入 ISBN", "message": "请输入 ISBN", "code": "SH-VALIDATION-001"}, 400)
            return True
        if len(raw) > 60:
            handler.send_json({"error": "ISBN 太长了", "message": "ISBN 太长了", "code": "SH-VALIDATION-001"}, 400)
            return True
        try:
            handler.send_json(_lookup(handler, raw))
        except Exception as e:
            try:
                CORE.log("isbn lookup error: %s" % e)
            except Exception:
                pass
            handler.send_json({"error": "本地查重失败，请稍后再试", "message": "本地查重失败，请稍后再试",
                               "code": "SH-SYSTEM-001"}, 500)
        return True
    return False
