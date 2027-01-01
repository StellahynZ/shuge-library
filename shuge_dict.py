# -*- coding: utf-8 -*-
"""星流书阁 · 本地 StarDict 词典划词查询（纯离线，不联网）。

接口（登录后）：
    GET  /api/dict/list          列出 DATA_DIR/dicts 下可用的 StarDict 词典
    POST /api/dict/lookup {q}    划词查询（精确优先，前缀补充，最多返回 12 条）
    POST /api/dict/open_folder   本机管理员打开词典文件夹（Windows 资源管理器）

支持 StarDict 标准文件：*.ifo + *.idx（或 *.idx.gz）+ *.dict（或 *.dict.dz）。
.dict.dz 会解压到 DATA_DIR/cache/dicts/（可重建缓存，不进备份）；词典原文件不会被修改。
"""
import bisect
import gzip
import hashlib
import html
import os
import re
import struct
import subprocess
import threading

CORE = None
_LOCK = threading.Lock()
_CACHE = {}          # idx_path -> {"mtime":..., "entries": [(word, offset, size)], "lower": [归一化小写词头], "order": [按词头排序的序号], "sorted_lower": [...]}
_CACHE_LIMIT = 4     # 最多同时缓存 4 本大词典的索引


def core_init(core):
    global CORE
    CORE = core


def _dict_dir():
    d = os.path.join(CORE.DATA_DIR, "dicts")
    os.makedirs(d, exist_ok=True)
    return d


def _cache_dir():
    d = os.path.join(CORE.DATA_DIR, "cache", "dicts")
    os.makedirs(d, exist_ok=True)
    return d


def _read_ifo(path):
    info = {"path": path, "name": os.path.splitext(os.path.basename(path))[0], "wordcount": 0,
            "idxfilesize": 0, "sametypesequence": "", "description": "", "dir": os.path.dirname(path)}
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                line = line.rstrip("\r\n")
                if "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip().lower()
                if k == "bookname":
                    info["name"] = v.strip() or info["name"]
                elif k == "wordcount":
                    try: info["wordcount"] = int(v.strip())
                    except Exception: pass
                elif k == "idxfilesize":
                    try: info["idxfilesize"] = int(v.strip())
                    except Exception: pass
                elif k == "sametypesequence":
                    info["sametypesequence"] = v.strip()
                elif k == "description":
                    info["description"] = v.strip().replace("\\n", " ")
    except OSError:
        return None
    return info


def _scan():
    root = _dict_dir()
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for fn in sorted(filenames):
            if not fn.lower().endswith(".ifo"):
                continue
            p = os.path.join(dirpath, fn)
            info = _read_ifo(p)
            if not info:
                continue
            base = p[:-4]
            idx = base + ".idx"
            if not os.path.isfile(idx):
                idx = base + ".idx.gz"
                if not os.path.isfile(idx):
                    continue
            dct = base + ".dict"
            dz = base + ".dict.dz"
            if not os.path.isfile(dct) and not os.path.isfile(dz):
                continue
            info["idx"] = idx
            info["dict"] = dct if os.path.isfile(dct) else ""
            info["dict_dz"] = dz if os.path.isfile(dz) else ""
            out.append(info)
    out.sort(key=lambda x: x["name"].lower())
    return out


def _load_index(info):
    """解析 .idx/.idx.gz 为有序索引，按文件 mtime 缓存。"""
    idx_path = info["idx"]
    try:
        mt = os.path.getmtime(idx_path)
    except OSError:
        return None
    key = idx_path
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and hit.get("mtime") == mt:
            return hit
    try:
        if idx_path.lower().endswith(".gz"):
            with gzip.open(idx_path, "rb") as f:
                raw = f.read()
        else:
            with open(idx_path, "rb") as f:
                raw = f.read()
    except Exception:
        return None
    entries = []
    pos, n = 0, len(raw)
    while pos < n:
        j = raw.find(b"\x00", pos)
        if j < 0 or j + 9 > n:
            break
        wb = raw[pos:j]
        try:
            word = wb.decode("utf-8")
        except UnicodeDecodeError:
            word = wb.decode("gb18030", "replace")
        offset, size = struct.unpack(">II", raw[j + 1:j + 9])
        entries.append((word, offset, size))
        pos = j + 9
    # 内存友好的索引：只保留一份归一化小写词头 + 排序序号表；
    # 精确查词与前缀补充都用二分（bisect）定位，不再为每本词典多建一份 {词头: 序号} 字典和一份 (词头, 序号) 元组表。
    lower = [w.strip().lower() for w, _o, _s in entries]
    order = sorted(range(len(entries)), key=lower.__getitem__)
    sorted_lower = [lower[i] for i in order]
    rec = {"mtime": mt, "entries": entries, "order": order, "sorted_lower": sorted_lower}
    with _LOCK:
        if len(_CACHE) >= _CACHE_LIMIT and key not in _CACHE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = rec
    return rec


def _dict_path(info):
    if info.get("dict") and os.path.isfile(info["dict"]):
        return info["dict"]
    dz = info.get("dict_dz") or ""
    if not dz or not os.path.isfile(dz):
        return ""
    # dictzip 是 gzip 兼容格式；解压到可重建缓存，按源文件 mtime/size 失效
    try:
        st = os.stat(dz)
    except OSError:
        return ""
    key = hashlib.sha1((os.path.abspath(dz) + "|%s|%s" % (st.st_mtime, st.st_size)).encode("utf-8", "ignore")).hexdigest()[:16]
    out = os.path.join(_cache_dir(), key + ".dict")
    if os.path.isfile(out):
        return out
    tmp = out + ".tmp"
    try:
        with gzip.open(dz, "rb") as src, open(tmp, "wb") as dst:
            while True:
                chunk = src.read(1024 * 256)
                if not chunk:
                    break
                dst.write(chunk)
        os.replace(tmp, out)
        return out
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return ""


def _clean_definition(raw, seq):
    if not raw:
        return ""
    # 有 sametypesequence 时类型由 ifo 给出；否则首字节是类型
    typ = ""
    if seq:
        typ = seq[0]
        data = raw
    else:
        typ = chr(raw[0]) if raw[0] < 128 else "m"
        data = raw[1:]
    text = data.decode("utf-8", "replace")
    if typ in ("m", "l", "t"):
        text = text
    else:
        text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text)
        text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</tr>", "\n", text)
        text = re.sub(r"<[^>]+>", "", text)
        text = html.unescape(text)
        # XDXF 常见标签被去掉后保留文字；清除残留控制字符
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:1500]


def _lookup_one(info, q, limit=6):
    rec = _load_index(info)
    if not rec:
        return []
    entries = rec["entries"]
    sorted_lower = rec["sorted_lower"]
    order = rec["order"]
    ql = re.sub(r"^[\s，。、“”‘’\"'（）()\[\]{}<>《》!?！？,.;:：;]+|[\s，。、“”‘’\"'（）()\[\]{}<>《》!?！？,.;:：;]+$", "", q.strip()).lower()
    if not ql:
        return []
    idxs = []
    n = len(sorted_lower)
    pos = bisect.bisect_left(sorted_lower, ql)
    if pos < n and sorted_lower[pos] == ql:
        idxs.append(order[pos])
    # 前缀补充（小词典/单词查词场景；避免大词典一次命中太多）：从二分落点向后扫连续前缀区间
    j = pos
    while j < n and len(idxs) < limit:
        wl = sorted_lower[j]
        if not wl.startswith(ql):
            break
        i = order[j]
        if wl != ql and i not in idxs:
            idxs.append(i)
        j += 1
    dpath = _dict_path(info)
    if not dpath:
        return []
    seq = info.get("sametypesequence") or ""
    out = []
    try:
        with open(dpath, "rb") as f:
            for i in idxs[:limit]:
                word, off, size = entries[i]
                if size <= 0 or size > 2 * 1024 * 1024:
                    continue
                f.seek(off)
                raw = f.read(size)
                definition = _clean_definition(raw, seq[0] if len(seq) == 1 else seq)
                if definition:
                    out.append({"dict": info["name"], "word": word, "definition": definition})
    except OSError:
        return []
    return out


def _list(handler):
    dicts = _scan()
    return handler.send_json({"ok": True, "dir": _dict_dir(), "count": len(dicts),
                              "dicts": [{"name": d["name"], "wordcount": d["wordcount"], "description": d["description"]} for d in dicts]})


def _lookup(handler, body):
    q = str((body or {}).get("q") or "").strip()
    if not q:
        return handler.send_json({"ok": False, "error": "没有要查询的词", "results": []}, 400)
    if len(q) > 80:
        q = q[:80]
    dicts = _scan()
    if not dicts:
        return handler.send_json({"ok": True, "results": [], "dicts": 0, "dir": _dict_dir(),
                                  "message": "还没有本地词典。请把 StarDict 词典文件（.ifo/.idx/.dict 或 .idx.gz/.dict.dz）放进下面的词典文件夹，然后重试。"})
    results = []
    for info in dicts:
        for r in _lookup_one(info, q, limit=5):
            results.append(r)
            if len(results) >= 12:
                break
        if len(results) >= 12:
            break
    return handler.send_json({"ok": True, "results": results, "dicts": len(dicts), "dir": _dict_dir()})


def _open_folder(handler):
    if not handler._client_is_this_machine():
        return handler.send_json({"ok": False, "error": "只能在星流书阁所在的电脑上打开词典文件夹", "dir": _dict_dir()}, 403)
    d = _dict_dir()
    try:
        if os.name == "nt":
            os.startfile(d)  # type: ignore[attr-defined]
        elif sys_platform_has_display():
            subprocess.Popen(["xdg-open", d])
        return handler.send_json({"ok": True, "dir": d})
    except Exception as e:
        return handler.send_json({"ok": False, "error": "打开文件夹失败：%s" % str(e)[:80], "dir": d}, 400)


def sys_platform_has_display():
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def handle(handler, method, path, qs, body):
    if not isinstance(path, str) or not path.startswith("/api/dict/"):
        return False
    try:
        if path == "/api/dict/list" and method == "GET":
            _list(handler); return True
        if path == "/api/dict/lookup" and method == "POST":
            _lookup(handler, body if isinstance(body, dict) else {}); return True
        if path == "/api/dict/open_folder" and method == "POST":
            if not handler._need_admin():
                return True
            _open_folder(handler); return True
        handler.send_json({"code": "SH-SYSTEM-002", "error": "未知的词典接口", "message": "未知的词典接口"}, 404)
        return True
    except Exception as e:
        try: CORE.log("dict error: %s" % e)
        except Exception: pass
        handler.send_json({"code": "SH-SYSTEM-001", "error": "词典查询出错：%s" % str(e)[:120], "message": "词典查询出错：%s" % str(e)[:120]}, 500)
        return True
