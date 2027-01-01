# -*- coding: utf-8 -*-
"""星流书阁 P0 · 局域网投递箱（shuge_inbox）。

电脑端打开投递箱，生成一次性短时令牌与离线二维码；手机在同一局域网扫码进入 /inbox，
把文件传到待处理队列（不直接入库）；电脑端逐项 / 批量处理：入库为书 / 解压整理 / 忽略 / 丢弃。

硬约束：
  - 仅同 Wi-Fi 局域网 / 本机，零外联（本模块不引入任何出站网络客户端库）；
  - 不覆盖原书、不删改用户已有数据；生成物另存到 `_上传` / `_已解压`，重名自动加 ` (2)`；
  - 仅标准库；并发写 queue.json 加模块级锁，写盘用临时文件 + os.replace 原子替换；
  - 令牌只存内存：关闭 / 过期 / 服务重启即失效，只允许一个活跃令牌。
"""
import os
import json
import time
import shutil
import tempfile
import hashlib
import secrets
import threading
import urllib.parse

CORE = None

# ---- 常量 ----
DEFAULT_TTL = 600            # 默认令牌有效期（秒）
TTL_MIN, TTL_MAX = 1, 120    # ttl_minutes 允许范围（分钟）
MAX_FILE_BYTES = 600 * 1024 * 1024
MAX_FILES_PER_TOKEN = 200
MAX_UPLOAD_PER_MIN = 30       # 单令牌限流：每分钟最多 30 次上传
HISTORY_LIMIT = 300
STATE_PENDING_LIMIT = 200
RECENT_LIMIT = 50
REJECTED_LIMIT = 20          # 最近保留的上传拒绝诊断条数

# ---- 文件夹监听（默认关闭） ----
WATCH_DIRNAME = "投递箱收件目录"
WATCH_INTERVAL_MIN, WATCH_INTERVAL_MAX = 1, 30
WATCH_DEFAULT_INTERVAL = 3
WATCH_RECENT_LIMIT = 10
WATCH_TEMP_SUFFIXES = (".part", ".tmp", ".crdownload")

INBOX_DIR = ""
FILES_DIR = ""
QUEUE_PATH = ""
REJECTED_PATH = ""
WATCH_PATH = ""

_queue = {"items": []}
_rejected = []
_tokens = {}
_QUEUE_LOCK = threading.Lock()
_TOKEN_LOCK = threading.Lock()

# 文件夹监听配置 / 线程状态（仅 core_init 注入 CORE 后才会启动线程，模块 import 时不启动）
watch_cfg = {"enabled": False, "dir": "", "interval_sec": WATCH_DEFAULT_INTERVAL,
             "last_scan": 0, "last_result": {"added": 0, "rejected": 0, "ignored": 0,
                                              "added_names": []}}
_watch_thread = None
_watch_stop = None
_watch_lock = threading.Lock()
_seen_stable = {}   # 上一轮扫描见到的候选 (size, mtime)，用于稳定性判定
_bad_cache = {}     # 已被拒/重复的源文件路径，避免每轮重复上报
_recent_added = []  # 最近由文件夹接手的条目 [{name, item_id, at}]


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------
def _ext(name):
    comp = CORE.FORMATS.composite_book_ext(name)
    if comp:
        return comp
    return os.path.splitext(name)[1].lower().lstrip(".")


def _comic_exts():
    return set(getattr(CORE.FORMATS, "COMIC_EXTS", set()))


def _convertible_exts():
    """可转 EPUB 的文本类来源（EPUB/PDF/归档/漫画不在其列）。"""
    return set(getattr(CORE.FORMATS, "TEXT_EXTS", set())) - {"epub", "pdf"}


def _kind(name):
    e = _ext(name)
    if e in _comic_exts():
        return "comic"
    if e in CORE.BOOK_EXTS:
        return "book"
    if e in CORE.ARCHIVE_EXTS:
        return "archive"
    return "other"


def _file_path(it):
    return os.path.join(FILES_DIR, it["id"] + "__" + it["name"])


def _safe_remove(path):
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass


def _find_item(iid):
    for it in _queue["items"]:
        if it.get("id") == iid:
            return it
    return None


def _public_item(it):
    return {k: it.get(k) for k in ("id", "name", "ext", "size", "kind", "status",
                                   "action", "book_id", "message", "error", "inner_book")}


# --------------------------------------------------------------------------
# 队列持久化（原子写盘 + 历史截断）
# --------------------------------------------------------------------------
def _load_queue():
    global _queue
    try:
        if os.path.isfile(QUEUE_PATH):
            with open(QUEUE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                _queue = data
                return
    except Exception:
        pass
    _queue = {"items": []}


def _save_queue_locked():
    tmp = QUEUE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_queue, f, ensure_ascii=False)
    os.replace(tmp, QUEUE_PATH)


def _trim_history():
    items = _queue["items"]
    if len(items) <= HISTORY_LIMIT:
        return
    pending = [x for x in items if x["status"] == "pending"]
    ended = sorted(
        (x for x in items if x["status"] != "pending"),
        key=lambda x: x.get("processed_at") or x.get("added_at") or 0,
        reverse=True)
    _queue["items"] = pending + ended[:HISTORY_LIMIT - len(pending)]


def _split_items():
    items = _queue["items"]
    pending = [x for x in items if x["status"] == "pending"]
    ended = [x for x in items if x["status"] != "pending"]
    ended.sort(key=lambda x: x.get("processed_at") or x.get("added_at") or 0, reverse=True)
    counts = {"pending": 0, "processed": 0, "failed": 0, "ignored": 0}
    for x in items:
        s = x.get("status")
        if s in counts:
            counts[s] += 1
    return pending, ended[:RECENT_LIMIT], counts


# --------------------------------------------------------------------------
# 上传拒绝诊断（内存 + 可选落盘，最近 REJECTED_LIMIT 条）
# --------------------------------------------------------------------------
def _load_rejected():
    global _rejected
    try:
        if os.path.isfile(REJECTED_PATH):
            with open(REJECTED_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                _rejected = data[-REJECTED_LIMIT:]
                return
    except Exception:
        pass
    _rejected = []


def _save_rejected_locked():
    tmp = REJECTED_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_rejected, f, ensure_ascii=False)
    os.replace(tmp, REJECTED_PATH)


def _record_rejected(name, reason, size, source="phone"):
    """记录一条被手机端拒绝的上传事件（不落书库、不留临时文件）。"""
    global _rejected
    with _QUEUE_LOCK:
        _rejected.append({"name": name, "reason": reason, "size": int(size or 0),
                          "at": time.time(), "source": source})
        _rejected = _rejected[-REJECTED_LIMIT:]
        try:
            _save_rejected_locked()
        except Exception:
            pass


# --------------------------------------------------------------------------
# 文件夹监听配置（DATA_DIR/inbox/watch.json，默认关闭）
# --------------------------------------------------------------------------
def _default_watch_dir():
    return os.path.join(CORE.DATA_DIR, WATCH_DIRNAME)


def _resolved_watch_dir(raw):
    """解析并校验收件目录。返回 (绝对路径, 错误原因)；合法时错误原因为 None。"""
    raw = (raw or "").strip()
    if not raw:
        p = _default_watch_dir()
    else:
        p = os.path.expanduser(raw)
    if not p or "\x00" in p:
        return None, "目录路径不能为空，且不能包含非法字符"
    p = os.path.abspath(p)
    drive, rest = os.path.splitdrive(p)
    if p == os.sep or (drive and rest in ("/", "\\", "")):
        return None, "不能把系统盘根目录设为收件目录"
    lib = os.path.abspath(CORE.LIB_DIR or "")
    if lib:
        try:
            if os.path.commonpath([p, lib]) == lib:
                return None, "收件目录不能位于书库目录内部（否则会被书库扫描重复入库）"
        except ValueError:
            pass
    return p, None


def _load_watch():
    global watch_cfg
    try:
        if os.path.isfile(WATCH_PATH):
            with open(WATCH_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg = dict(watch_cfg)
                for k in watch_cfg:
                    if k in data:
                        cfg[k] = data[k]
                iv = cfg.get("interval_sec", WATCH_DEFAULT_INTERVAL)
                try:
                    iv = int(iv)
                except (TypeError, ValueError):
                    iv = WATCH_DEFAULT_INTERVAL
                cfg["interval_sec"] = max(WATCH_INTERVAL_MIN, min(WATCH_INTERVAL_MAX, iv))
                if not isinstance(cfg.get("last_result"), dict):
                    cfg["last_result"] = {"added": 0, "rejected": 0, "ignored": 0,
                                          "added_names": []}
                watch_cfg = cfg
    except Exception:
        pass


def _save_watch_locked():
    tmp = WATCH_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(watch_cfg, f, ensure_ascii=False)
    os.replace(tmp, WATCH_PATH)


def _watch_running():
    return _watch_thread is not None and _watch_thread.is_alive()


def _sync_watch_thread():
    """按配置启动/停止后台守护线程；线程只在 enabled 时运行。"""
    global _watch_thread, _watch_stop
    with _watch_lock:
        want = bool(watch_cfg.get("enabled"))
        running = _watch_running()
        if want and not running:
            _watch_stop = threading.Event()
            t = threading.Thread(target=_watch_loop, name="shuge-watch", daemon=True)
            _watch_thread = t
            t.start()
        elif not want and running:
            _watch_stop.set()


def _watch_loop():
    stop = _watch_stop
    while not stop.is_set():
        try:
            iv = int(watch_cfg.get("interval_sec") or WATCH_DEFAULT_INTERVAL)
        except (TypeError, ValueError):
            iv = WATCH_DEFAULT_INTERVAL
        iv = max(WATCH_INTERVAL_MIN, min(WATCH_INTERVAL_MAX, iv))
        if stop.wait(timeout=iv):
            break
        try:
            _scan_folder()
        except Exception:
            pass


def _is_temp_name(name):
    if name.startswith("~$"):
        return True
    low = name.lower()
    return any(low.endswith(s) for s in WATCH_TEMP_SUFFIXES)


def _adopt_one(abs_path, name, size):
    """把一个稳定候选文件接入投递箱。返回 "added" / "dup" / "rejected"。"""
    ext = _ext(name)
    digest = hashlib.sha256()
    first = b""
    try:
        with open(abs_path, "rb") as f:
            while True:
                chunk = f.read(512 * 1024)
                if not chunk:
                    break
                if len(first) < 512:
                    first += chunk[:512 - len(first)]
                digest.update(chunk)
        hexd = digest.hexdigest()
    except OSError as e:
        _record_rejected(name, "读取失败：%s" % str(e)[:80], size, source="folder")
        _bad_cache[abs_path] = "read"
        return "rejected"

    with _QUEUE_LOCK:
        dup = next((x for x in _queue["items"]
                    if x.get("status") == "pending" and x.get("sha256") == hexd), None)
    if dup is not None:
        _record_rejected(name, "重复文件（已在待处理队列）", size, source="folder")
        _bad_cache[abs_path] = "dup"
        return "dup"
    magic_err = _magic_err(ext, name, first, abs_path)
    if magic_err:
        _record_rejected(name, magic_err, size, source="folder")
        _bad_cache[abs_path] = magic_err
        return "rejected"

    safe = CORE.OPS.safe_filename_part(os.path.splitext(name)[0], 100)
    base = safe + ("." + ext if ext else "")
    iid = secrets.token_hex(6)
    final = os.path.join(FILES_DIR, iid + "__" + base)
    k = 2
    stem, e = os.path.splitext(base)
    while os.path.exists(final):  # 绝不覆盖已有队列文件
        final = os.path.join(FILES_DIR, iid + "__%s (%d)%s" % (stem, k, e))
        k += 1
    try:
        shutil.move(abs_path, final)
    except OSError as e:
        _record_rejected(name, "移入投递箱失败：%s" % str(e)[:80], size, source="folder")
        _bad_cache[abs_path] = "move"
        return "rejected"
    now = time.time()
    inner = None
    if _kind(base) == "archive":
        try:
            inner = CORE.FORMATS.probe_archive_single_book(final, CORE.archive_ext(base))
        except Exception:
            inner = None
    it = {"id": iid, "name": base, "ext": ext, "kind": _kind(base), "size": size,
          "sha256": hexd, "added_at": now, "source": "folder", "origin_name": name,
          "status": "pending", "processed_at": 0, "action": "", "book_id": None,
          "relpath": "", "message": "", "error": "", "inner_book": inner}
    with _QUEUE_LOCK:
        _queue["items"].append(it)
        _trim_history()
        _save_queue_locked()
    _recent_added.append({"name": base, "item_id": iid, "at": now})
    del _recent_added[:max(0, len(_recent_added) - WATCH_RECENT_LIMIT)]
    return "added"


def _scan_folder():
    """扫描收件目录顶层一轮；连续两轮大小/mtime 不变才接手。返回本轮统计。"""
    res = {"added": 0, "rejected": 0, "ignored": 0, "added_names": []}
    rdir, err = _resolved_watch_dir(watch_cfg.get("dir", ""))
    if err or not rdir:
        watch_cfg["last_scan"] = time.time()
        watch_cfg["last_result"] = res
        return res
    try:
        os.makedirs(rdir, exist_ok=True)
    except OSError:
        watch_cfg["last_scan"] = time.time()
        watch_cfg["last_result"] = res
        return res
    if not os.path.isdir(rdir):
        watch_cfg["last_scan"] = time.time()
        watch_cfg["last_result"] = res
        return res
    try:
        entries = os.listdir(rdir)
    except OSError:
        watch_cfg["last_scan"] = time.time()
        watch_cfg["last_result"] = res
        return res

    current = {}
    for name in entries:
        if name.startswith(".") or _is_temp_name(name):
            continue
        ap = os.path.join(rdir, name)
        if not os.path.isfile(ap):
            continue
        try:
            st = os.stat(ap)
        except OSError:
            continue
        if st.st_size <= 0:
            continue
        ext = _ext(name)
        if ext not in CORE.BOOK_EXTS and ext not in CORE.ARCHIVE_EXTS:
            res["ignored"] += 1
            continue
        current[name] = (st.st_size, st.st_mtime, ap)

    stable = []
    for name, (size, mtime, ap) in current.items():
        prev = _seen_stable.get(name)
        if prev == (size, mtime):
            stable.append((name, size, ap))
        else:
            _seen_stable[name] = (size, mtime)
    for name in list(_seen_stable):
        if name not in current:
            _seen_stable.pop(name, None)

    for name, size, ap in stable:
        if ap in _bad_cache:  # 已被拒/重复的文件不再重复上报
            continue
        outcome = _adopt_one(ap, name, size)
        if outcome == "added":
            res["added"] += 1
            res["added_names"].append(name)
        else:
            # rejected / dup 都属于未接手（重复内容也记一条拒绝诊断）
            res["rejected"] += 1

    watch_cfg["last_scan"] = time.time()
    watch_cfg["last_result"] = res
    with _QUEUE_LOCK:
        _save_watch_locked()
    return res


def _folder_state():
    rdir, _ = _resolved_watch_dir(watch_cfg.get("dir", ""))
    return {
        "enabled": bool(watch_cfg.get("enabled")),
        "dir": watch_cfg.get("dir", "") or "",
        "resolved_dir": rdir or "",
        "exists": os.path.isdir(rdir) if rdir else False,
        "interval_sec": int(watch_cfg.get("interval_sec") or WATCH_DEFAULT_INTERVAL),
        "running": _watch_running(),
        "last_scan": watch_cfg.get("last_scan", 0),
        "last_result": watch_cfg.get("last_result", {}),
        "recent_added": list(_recent_added[-WATCH_RECENT_LIMIT:]),
    }


# --------------------------------------------------------------------------
# 令牌（内存态）
# --------------------------------------------------------------------------
def _sweep_tokens(now=None):
    now = time.time() if now is None else now
    for tok, rec in list(_tokens.items()):
        if rec.get("closed") or now > float(rec.get("expires") or 0):
            _tokens.pop(tok, None)


def _active_token():
    with _TOKEN_LOCK:
        _sweep_tokens()
        return next(iter(_tokens.values()), None)


def _reply_error(handler, code, message, http=400):
    payload = {"error": message, "message": message, "code": code}
    handler.send_bytes(json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8", code=http)
    return True


def _mobile_auth(handler, qs):
    """手机公开端统一校验：私网来源 + 同源 Origin + 一次性令牌。返回 (rec, None) 或 (None, True)。"""
    if not handler._client_in_lan():
        _reply_error(handler, "SH-INBOX-003",
                     "为保护书库，只有同一 Wi-Fi / 局域网内的设备能访问", 403)
        return None, True
    if not handler._origin_ok():
        _reply_error(handler, "SH-INBOX-004",
                     "出于安全考虑，这个来源的请求被拦下了", 403)
        return None, True
    tok = (qs.get("t", [""])[0] or "").strip()
    rec = None
    with _TOKEN_LOCK:
        _sweep_tokens()
        if tok:
            rec = _tokens.get(tok)
            if rec is not None and not secrets.compare_digest(rec["token"], tok):
                rec = None
    if rec is None:
        _reply_error(handler, "SH-INBOX-002",
                     "投递码已失效，请在电脑上重新打开投递箱", 403)
        return None, True
    return rec, None


def _read_json_body(handler):
    try:
        ln = int(handler.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        ln = 0
    if ln <= 0:
        return {}
    try:
        raw = handler.rfile.read(ln)
        obj = json.loads(raw.decode("utf-8"))
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _oplog(handler, action, detail):
    try:
        conn = CORE.db()
        try:
            CORE.add_oplog(conn, handler.uid, action, detail)
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


def _magic_err(ext, base, first, path):
    """魔数校验（与桌面端上传口径一致），返回中文错误原因；通过返回 None。"""
    if ext in ("epub", "zip", "docx", "docm", "odt", "cbz", "cbc", "ibooks", "oebzip", "jar", "fb2.zip") \
            and not first.startswith(b"PK"):
        return "不是有效的 %s 文件（缺少 ZIP 包文件头）" % ext.upper()
    if ext in ("rar", "cbr") and not first.startswith(b"Rar!\x1a\x07"):
        return "不是有效的 %s 文件" % ext.upper()
    if ext in ("7z", "cb7") and not first.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "不是有效的 %s 文件" % ext.upper()
    if ext == "gz" and not first.startswith(b"\x1f\x8b"):
        return "不是有效的 GZ 压缩包"
    if ext in ("bz2", "tbz", "tbz2") and not first.startswith(b"BZh"):
        return "不是有效的 BZ2 压缩包"
    if ext in ("xz", "txz") and not first.startswith(b"\xfd7zXZ\x00"):
        return "不是有效的 XZ 压缩包"
    if ext == "pdf":
        if not first.startswith(b"%PDF"):
            return "不是有效的 PDF 文件"
        if hasattr(CORE, "_pdf_looks_valid") and not CORE._pdf_looks_valid(path):
            return "PDF 结构不完整（缺少 trailer/startxref/%%EOF），可能已损坏"
    # 第5波新增格式（wps/webarchive/mht/mhtml/jad/cba 等）走统一魔数校验
    checker = getattr(CORE, "magic_check", None)
    if checker:
        try:
            return checker(ext, first, path)
        except Exception:
            return None
    return None


# --------------------------------------------------------------------------
# 电脑端 · 已登录接口
# --------------------------------------------------------------------------
def _api_open(handler, body):
    if not handler._client_is_this_machine():
        return _reply_error(handler, "SH-INBOX-009",
                            "投递箱二维码只允许在星流书阁所在的这台电脑上生成", 403)
    if handler.role != "admin":
        return _reply_error(handler, "SH-AUTH-003", "需要管理员权限", 403)
    if not CORE.share_mode():
        return _reply_error(handler, "SH-INBOX-001",
                            "当前未开启局域网共享。请先在 设置 → 局域网共享 开启并重启星流书阁，再来打开投递箱。", 400)
    try:
        bind_host = str(handler.server.server_address[0] or "")
    except Exception:
        bind_host = ""
    if bind_host in ("127.0.0.1", "::1", "localhost"):
        return _reply_error(handler, "SH-INBOX-001",
                            "当前星流书阁只监听本机地址（127.0.0.1），手机无法访问。"
                            "请重启星流书阁让局域网监听生效后再打开投递箱。", 400)
    try:
        port = handler.server.server_address[1]
    except Exception:
        port = int(CORE.CFG.get("port") or 8765)
    urls = CORE.AUTH.lan_urls(port)
    if not urls:
        return _reply_error(handler, "SH-INBOX-001",
                            "没有检测到局域网 IP。请确认这台电脑已开启移动热点（或连接同一 Wi-Fi/手机热点）后重试。", 400)
    want_base = str(body.get("base_url") or "").strip()
    if want_base and not want_base.endswith("/"):
        want_base += "/"
    if want_base and want_base not in urls:
        return _reply_error(handler, "SH-INBOX-001", "所选地址不是这台电脑当前可用的局域网地址", 400)
    base_url = want_base or urls[0]
    try:
        ttl_min = int(body.get("ttl_minutes") or TTL_MIN)
    except (TypeError, ValueError):
        ttl_min = TTL_MIN
    ttl_min = max(TTL_MIN, min(TTL_MAX, ttl_min))
    ttl = ttl_min * 60
    token = secrets.token_urlsafe(18)
    base = base_url
    url = base + "inbox?t=" + token
    if len(url.encode("utf-8")) > CORE.QR.MAX_BYTES:
        return _reply_error(handler, "SH-INBOX-001", "局域网地址过长，超出离线二维码容量", 400)
    try:
        qr_svg = CORE.QR.make_svg(url)
    except Exception as e:
        return _reply_error(handler, "SH-INBOX-001", "二维码生成失败：%s" % str(e)[:80], 500)
    now = time.time()
    with _TOKEN_LOCK:
        _tokens.clear()  # 只允许一个活跃令牌，新开使旧失效
        _tokens[token] = {
            "token": token, "created": now, "expires": now + ttl, "closed": False,
            "uploads": [], "stamps": [], "url": url, "qr_svg": qr_svg,
            "ip": handler.client_address[0] if handler.client_address else "", "ttl": ttl,
        }
    pending, recent, counts = _split_items()
    return handler.send_json({"ok": True, "token": token, "url": url, "qr_svg": qr_svg,
                              "expires": now + ttl, "ttl": ttl,
                              "base_url": base, "lan_urls": urls,
                              "pending": pending, "recent": recent})


def _api_close(handler, _body):
    with _TOKEN_LOCK:
        _tokens.clear()
    return handler.send_json({"ok": True})


def _api_state(handler):
    rec = _active_token()
    pending, recent, counts = _split_items()
    rejected = list(reversed(_rejected))  # 最新在前
    if rec is None:
        return handler.send_json({"open": False, "expires": 0, "remaining": 0, "url": "",
                                  "qr_svg": "", "pending": [], "recent": [], "counts": counts,
                                  "rejected": rejected})
    remaining = max(0, int(rec["expires"] - time.time()))
    return handler.send_json({"open": True, "expires": rec["expires"], "remaining": remaining,
                              "url": rec["url"], "qr_svg": rec["qr_svg"],
                              "pending": pending[:STATE_PENDING_LIMIT], "recent": recent,
                              "counts": counts, "rejected": rejected})


def _api_queue(handler):
    pending, _, _ = _split_items()
    return handler.send_json({"items": pending, "count": len(pending)})


def _api_history(handler, qs):
    try:
        limit = int(qs.get("limit", ["50"])[0])
    except (TypeError, ValueError):
        limit = 50
    limit = max(1, min(200, limit))
    _, ended, _ = _split_items()
    return handler.send_json({"items": ended[:limit]})


def _api_process(handler, body):
    ids = body.get("ids")
    action = str(body.get("action") or "").strip()
    if not isinstance(ids, list) or not ids:
        return _reply_error(handler, "SH-INBOX-008", "请先勾选要处理的条目", 400)
    if action not in ("import", "extract", "ignore", "to_epub"):
        return _reply_error(handler, "SH-INBOX-008", "不支持的处理方式：%s" % action, 400)
    if handler.role == "guest":
        return _reply_error(handler, "SH-AUTH-004", "访客账号只能阅读，不能修改", 403)
    options = body.get("options") if isinstance(body.get("options"), dict) else {}
    results = []
    processed = failed = 0
    with _QUEUE_LOCK:
        for iid in ids[:200]:
            it = _find_item(str(iid))
            if it is None:
                results.append({"id": iid, "ok": False, "status": "failed",
                                "error": "条目不存在或已被移除"})
                failed += 1
                continue
            r = _process_one(handler, it, action, options)
            results.append(r)
            if r.get("ok"):
                processed += 1
            else:
                failed += 1
        _trim_history()
        _save_queue_locked()
    return handler.send_json({"ok": True, "results": results,
                               "processed": processed, "failed": failed})


def _process_one(handler, it, action, _options):
    iid = it["id"]
    if action == "ignore":
        it["status"] = "ignored"
        it["processed_at"] = time.time()
        it["action"] = "ignore"
        return {"id": iid, "ok": True, "status": "ignored"}
    if action == "import":
        return _do_import(handler, it)
    if action == "extract":
        return _do_extract(handler, it)
    return _do_to_epub(handler, it)


def _do_import(handler, it):
    full = _file_path(it)
    if not os.path.isfile(full):
        it["status"] = "failed"
        it["error"] = "投递箱文件已丢失"
        return {"id": it["id"], "ok": False, "status": "failed", "error": "投递箱文件已丢失"}
    updir = os.path.join(CORE.LIB_DIR, CORE.UPLOAD_DIRNAME)
    os.makedirs(updir, exist_ok=True)

    # 归档单本直入：包内只含一本受支持电子书时，解压内层书直接入库，不整包展开。
    inner = it.get("inner_book")
    if inner and isinstance(inner, dict) and inner.get("name"):
        tmpdir = tempfile.mkdtemp(prefix="shuge_inbox_", dir=CORE.LIB_DIR)
        try:
            files = CORE.extract_archive_file(full, tmpdir, nested=False, log=[])
            target = None
            want = inner["name"].replace("\\", "/")
            for f in files:
                if f.replace("\\", "/").endswith(want) or os.path.basename(f) == os.path.basename(want):
                    target = f
                    break
            if not target or not os.path.isfile(target):
                raise OSError("内层书未找到：%s" % os.path.basename(want))
            stem = CORE.OPS.safe_filename_part(os.path.splitext(os.path.basename(want))[0], 100)
            ext = os.path.splitext(want)[1]
            name = stem + ext
            k = 2
            while os.path.exists(os.path.join(updir, name)):
                name = "%s (%d)%s" % (stem, k, ext)
                k += 1
            dst = os.path.join(updir, name)
            shutil.copyfile(target, dst)
            relpath = CORE.UPLOAD_DIRNAME + "/" + name
            bid = handler._ingest_created_file(dst, relpath)
        except Exception as e:
            it["status"] = "failed"
            it["error"] = "内层书入库失败：%s" % str(e)[:100]
            return {"id": it["id"], "ok": False, "status": "failed",
                    "error": "内层书入库失败：%s" % str(e)[:80]}
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
        _safe_remove(full)
        it.update(status="processed", processed_at=time.time(), action="import",
                  book_id=bid, relpath=relpath, message="已入库（单本直入）", error="")
        _oplog(handler, "inbox_import", "入库《%s》（单本直入）" % name)
        return {"id": it["id"], "ok": True, "status": "processed",
                "book_id": bid, "relpath": relpath, "message": "已入库（单本直入）"}

    stem, ext = os.path.splitext(it["name"])
    name = it["name"]
    k = 2
    while os.path.exists(os.path.join(updir, name)):
        name = "%s (%d)%s" % (stem, k, ext)
        k += 1
    dst = os.path.join(updir, name)
    tmp = dst + ".shuge_part"
    try:
        shutil.copyfile(full, tmp)
        os.replace(tmp, dst)
        relpath = CORE.UPLOAD_DIRNAME + "/" + name
        bid = handler._ingest_created_file(dst, relpath)
    except Exception as e:
        _safe_remove(tmp)
        it["status"] = "failed"
        it["error"] = "入库失败：%s" % str(e)[:100]
        return {"id": it["id"], "ok": False, "status": "failed",
                "error": "入库失败：%s" % str(e)[:80]}
    _safe_remove(full)
    it.update(status="processed", processed_at=time.time(), action="import",
              book_id=bid, relpath=relpath, message="已入库", error="")
    _oplog(handler, "inbox_import", "入库《%s》" % it["name"])
    return {"id": it["id"], "ok": True, "status": "processed",
            "book_id": bid, "relpath": relpath, "message": "已入库"}


def _do_extract(handler, it):
    full = _file_path(it)
    e = _ext(it["name"])
    if e not in CORE.ARCHIVE_EXTS and e not in _comic_exts():
        it["status"] = "failed"
        it["error"] = "该文件不是压缩包或漫画归档，无法解压"
        return {"id": it["id"], "ok": False, "status": "failed",
                "error": "该文件不是压缩包或漫画归档，无法解压"}
    if not os.path.isfile(full):
        it["status"] = "failed"
        it["error"] = "投递箱文件已丢失"
        return {"id": it["id"], "ok": False, "status": "failed", "error": "投递箱文件已丢失"}
    stem = CORE.OPS.safe_filename_part(os.path.splitext(it["name"])[0], 80) or "archive"
    base_name = stem
    dest_dir = stem
    k = 2
    exroot = os.path.join(CORE.LIB_DIR, CORE.EXTRACTED_DIRNAME)
    os.makedirs(exroot, exist_ok=True)
    while os.path.isdir(os.path.join(exroot, dest_dir)):
        dest_dir = "%s (%d)" % (base_name, k)
        k += 1
    dest = os.path.join(exroot, dest_dir)
    try:
        files = CORE.extract_archive_file(full, dest, nested=True, log=[])
    except Exception as e:
        it["status"] = "failed"
        it["error"] = "解压失败：%s" % str(e)[:100]
        return {"id": it["id"], "ok": False, "status": "failed",
                "error": "解压失败：%s" % str(e)[:80]}
    if not files:
        it["status"] = "failed"
        it["error"] = "解压后没有得到任何文件，压缩包可能已损坏或有密码"
        return {"id": it["id"], "ok": False, "status": "failed",
                "error": "解压后没有得到任何文件，压缩包可能已损坏或有密码"}
    books = [f for f in files if _ext(f) in CORE.BOOK_EXTS]
    try:
        CORE.scan_library()
    except Exception:
        pass
    relpath = CORE.EXTRACTED_DIRNAME + "/" + dest_dir
    _safe_remove(full)
    msg = "已解压 %d 个文件（电子书 %d 本）" % (len(files), len(books))
    it.update(status="processed", processed_at=time.time(), action="extract",
              relpath=relpath, message=msg, error="")
    _oplog(handler, "inbox_extract", "解压《%s》→ %s" % (it["name"], relpath))
    return {"id": it["id"], "ok": True, "status": "processed",
            "relpath": relpath, "message": msg}


def _do_to_epub(handler, it):
    full = _file_path(it)
    e = _ext(it["name"])
    if e not in _convertible_exts():
        reason = "该格式暂不支持转 EPUB，可改用「入库为书」或「解压整理」"
        it["status"] = "failed"
        it["error"] = reason
        return {"id": it["id"], "ok": False, "status": "failed", "error": reason}
    if not os.path.isfile(full):
        it["status"] = "failed"
        it["error"] = "投递箱文件已丢失"
        return {"id": it["id"], "ok": False, "status": "failed", "error": "投递箱文件已丢失"}
    outdir = os.path.join(CORE.LIB_DIR, CORE.CONVERT_DIRNAME)
    os.makedirs(outdir, exist_ok=True)
    title = CORE.OPS.safe_filename_part(os.path.splitext(it["name"])[0], 100) or "未命名"
    stem = title
    out_name = title + ".epub"
    k = 2
    while os.path.exists(os.path.join(outdir, out_name)):
        out_name = "%s (%d).epub" % (stem, k)
        k += 1
    out_abs = os.path.join(outdir, out_name)
    try:
        CORE.convert_file_to_epub(full, out_abs, e, title, "")
    except Exception as ex:
        _safe_remove(out_abs)  # 转换失败不留半成品；投递箱源文件保留
        reason = "转换 EPUB 失败：%s" % str(ex)[:100]
        it["status"] = "failed"
        it["error"] = reason
        return {"id": it["id"], "ok": False, "status": "failed", "error": reason}
    relpath = CORE.CONVERT_DIRNAME + "/" + out_name
    try:
        bid = handler._ingest_created_file(out_abs, relpath)
    except Exception as ex:
        # 产物保留在 _已转换，投递箱源文件也保留，待用户重试
        reason = "转换完成但入库失败：%s" % str(ex)[:100]
        it["status"] = "failed"
        it["error"] = reason
        return {"id": it["id"], "ok": False, "status": "failed", "error": reason}
    _safe_remove(full)  # 仅成功后删除投递箱副本
    msg = "已转换为 EPUB"
    it.update(status="processed", processed_at=time.time(), action="to_epub",
              book_id=bid, relpath=relpath, message=msg, error="")
    _oplog(handler, "inbox_to_epub", "转 EPUB《%s》→ %s" % (it["name"], relpath))
    return {"id": it["id"], "ok": True, "status": "processed",
            "book_id": bid, "relpath": relpath, "message": msg}


def _remove_file(it):
    _safe_remove(_file_path(it))


def _api_remove(handler, body):
    ids = body.get("ids")
    if not isinstance(ids, list) or not ids:
        return _reply_error(handler, "SH-INBOX-008", "请先勾选要移除的条目", 400)
    wanted = {str(i) for i in ids[:200]}
    removed = 0
    with _QUEUE_LOCK:
        keep = []
        for it in _queue["items"]:
            if str(it["id"]) in wanted:
                _remove_file(it)
                removed += 1
            else:
                keep.append(it)
        _queue["items"] = keep
        _save_queue_locked()
    return handler.send_json({"ok": True, "removed": removed})


def _api_clear(handler, body):
    scope = str(body.get("scope") or "").strip()
    if scope not in ("processed", "ignored", "failed"):
        return _reply_error(handler, "SH-INBOX-008", "清理范围不合法", 400)
    removed = 0
    with _QUEUE_LOCK:
        keep = []
        for it in _queue["items"]:
            if it.get("status") == scope:
                _remove_file(it)
                removed += 1
            else:
                keep.append(it)
        _queue["items"] = keep
        _save_queue_locked()
    return handler.send_json({"ok": True, "removed": removed})


def _folder_write_guard(handler):
    """配置/手动扫描的写权限：非访客、管理员、且来自本机。"""
    if handler.role == "guest":
        return _reply_error(handler, "SH-AUTH-004", "访客账号只能阅读，不能修改", 403)
    if handler.role != "admin":
        return _reply_error(handler, "SH-AUTH-003", "需要管理员权限", 403)
    if not handler._client_is_this_machine():
        return _reply_error(handler, "SH-INBOX-009",
                            "只有星流书阁所在的这台电脑能修改收件目录设置", 403)
    return None


def _api_folder_state(handler):
    return handler.send_json(_folder_state())


def _api_folder_config(handler, body):
    guard = _folder_write_guard(handler)
    if guard:
        return guard
    new_dir = str(body.get("dir") or "") if "dir" in body else watch_cfg.get("dir", "")
    new_enabled = bool(body.get("enabled")) if "enabled" in body else bool(watch_cfg.get("enabled"))
    iv = watch_cfg.get("interval_sec", WATCH_DEFAULT_INTERVAL)
    if "interval_sec" in body:
        try:
            iv = int(body["interval_sec"])
        except (TypeError, ValueError):
            iv = WATCH_DEFAULT_INTERVAL
    iv = max(WATCH_INTERVAL_MIN, min(WATCH_INTERVAL_MAX, iv))
    rdir, err = _resolved_watch_dir(new_dir)
    if err:
        return _reply_error(handler, "SH-INBOX-010", err, 400)
    try:
        os.makedirs(rdir, exist_ok=True)
    except OSError as e:
        return _reply_error(handler, "SH-INBOX-010", "收件目录创建失败：%s" % str(e)[:80], 400)
    with _QUEUE_LOCK:
        watch_cfg["enabled"] = new_enabled
        watch_cfg["dir"] = new_dir
        watch_cfg["interval_sec"] = iv
        _save_watch_locked()
    _sync_watch_thread()
    _oplog(handler, "inbox_folder_config",
           "文件夹监听 %s，目录 %s，间隔 %ds" %
           ("开启" if new_enabled else "关闭", rdir, iv))
    return handler.send_json({"ok": True, "state": _folder_state()})


def _api_folder_scan(handler, _body):
    guard = _folder_write_guard(handler)
    if guard:
        return guard
    res = _scan_folder()
    if res.get("added"):
        _oplog(handler, "inbox_folder_scan",
               "手动扫描收件目录：新增 %d 本" % res["added"])
    return handler.send_json({"ok": True, "result": res, "state": _folder_state()})


# --------------------------------------------------------------------------
# 手机公开端 · 免登录（令牌 + 私网 + 同源 + 限流）
# --------------------------------------------------------------------------
def _api_mobile_state(handler, qs):
    rec, bad = _mobile_auth(handler, qs)
    if bad:
        return True
    files = []
    for iid in rec.get("uploads", []):
        it = _find_item(iid)
        if it is None:
            continue
        files.append({k: it.get(k) for k in ("id", "name", "size", "status",
                                             "action", "book_id", "message", "error")})
    _, _, counts = _split_items()
    remaining = max(0, int(rec["expires"] - time.time()))
    return handler.send_json({"ok": True, "app": "星流书阁 · 投递箱",
                              "expires": rec["expires"], "remaining": remaining,
                              "max_file_mb": 600, "files": files, "counts": counts})


def _api_mobile_upload(handler, qs):
    handler.close_connection = True  # 上传连接用完即关，避免未读完的请求体污染 keep-alive
    rec, bad = _mobile_auth(handler, qs)
    if bad:
        return True
    now = time.time()
    raw_name = urllib.parse.unquote(handler.headers.get("X-File-Name") or "未命名文件")
    raw_base = os.path.basename(raw_name.replace("\\", "/")) or "未命名文件"
    with _TOKEN_LOCK:
        stamps = [t for t in rec.get("stamps", []) if now - t < 60]
        if len(stamps) >= MAX_UPLOAD_PER_MIN or len(rec.get("uploads", [])) >= MAX_FILES_PER_TOKEN:
            _record_rejected(raw_base, "上传太频繁，已被限流（每分钟 %d 次 / 单令牌 %d 个文件）"
                             % (MAX_UPLOAD_PER_MIN, MAX_FILES_PER_TOKEN), 0)
            _reply_error(handler, "SH-INBOX-005", "上传太频繁了，稍等几秒再试", 429)
            return True
        rec["stamps"] = stamps
    try:
        ln = int(handler.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        ln = 0
    if ln <= 0:
        _record_rejected(raw_base, "文件为空或请求内容长度缺失", 0)
        return _reply_error(handler, "SH-INBOX-007", "文件为空或请求内容长度缺失", 413)
    if ln > MAX_FILE_BYTES:
        _record_rejected(raw_base, "文件超过 600MB 上限", ln)
        return _reply_error(handler, "SH-INBOX-007", "文件超过 600MB 上限", 413)
    base = CORE.OPS.safe_filename_part(raw_base, 120)
    ext = _ext(base)
    if ext not in CORE.BOOK_EXTS and ext not in CORE.ARCHIVE_EXTS:
        _record_rejected(raw_base, "不支持的文件类型：." + ext, ln)
        return _reply_error(handler, "SH-INBOX-006", "不支持的文件类型：." + ext, 415)

    tmp = os.path.join(FILES_DIR, "upload-%s.part" % secrets.token_hex(8))
    h = hashlib.sha256()
    first = b""
    try:
        with open(tmp, "wb") as f:
            remain = ln
            while remain > 0:
                chunk = handler.rfile.read(min(512 * 1024, remain))
                if not chunk:
                    break
                if len(first) < 512:
                    first += chunk[:512 - len(first)]
                h.update(chunk)
                f.write(chunk)
                remain -= len(chunk)
    except Exception as e:
        _safe_remove(tmp)
        _record_rejected(raw_base, "上传中断：%s" % str(e)[:80], ln)
        return _reply_error(handler, "SH-INBOX-007", "上传中断：%s" % str(e)[:80], 400)
    magic_err = _magic_err(ext, base, first, tmp)
    if magic_err:
        _safe_remove(tmp)
        _record_rejected(raw_base, magic_err, ln)
        return _reply_error(handler, "SH-INBOX-006", magic_err, 400)
    digest = h.hexdigest()
    with _QUEUE_LOCK:
        dup = next((x for x in _queue["items"]
                    if x.get("status") == "pending" and x.get("sha256") == digest), None)
        if dup is not None:
            _safe_remove(tmp)
            return handler.send_json({"ok": True, "duplicate": True, "item": _public_item(dup)})
        iid = secrets.token_hex(6)
        final = os.path.join(FILES_DIR, iid + "__" + base)
        os.replace(tmp, final)
        inner = None
        if _kind(base) == "archive":
            try:
                inner = CORE.FORMATS.probe_archive_single_book(final, CORE.archive_ext(base))
            except Exception:
                inner = None
        it = {"id": iid, "name": base, "ext": ext, "kind": _kind(base), "size": ln,
              "sha256": digest, "added_at": now, "source": "phone", "status": "pending",
              "processed_at": 0, "action": "", "book_id": None, "relpath": "",
              "message": "", "error": "", "inner_book": inner}
        _queue["items"].append(it)
        _trim_history()
        _save_queue_locked()
    with _TOKEN_LOCK:
        rec["uploads"].append(iid)
        rec["stamps"].append(now)
    return handler.send_json({"ok": True, "item": _public_item(it), "duplicate": False})


def _api_mobile_remove(handler, qs, body):
    rec, bad = _mobile_auth(handler, qs)
    if bad:
        return True
    ids = body.get("ids") if isinstance(body.get("ids"), list) else []
    wanted = {str(i) for i in ids[:200]}
    mine = set(rec.get("uploads", []))
    removed = 0
    with _QUEUE_LOCK:
        keep = []
        for it in _queue["items"]:
            if (str(it["id"]) in wanted and it["id"] in mine
                    and it.get("status") == "pending"):
                _remove_file(it)
                rec["uploads"] = [u for u in rec["uploads"] if u != it["id"]]
                removed += 1
            else:
                keep.append(it)
        _queue["items"] = keep
        _save_queue_locked()
    return handler.send_json({"ok": True, "removed": removed})


# --------------------------------------------------------------------------
# 路由分发（由 shuge_extapi 调用）
# --------------------------------------------------------------------------
def handle(handler, method, path, qs, body):
    if not isinstance(path, str) or not path.startswith("/api/inbox/"):
        return False
    if method == "POST" and path == "/api/inbox/open":
        return _api_open(handler, body or {})
    if method == "POST" and path == "/api/inbox/close":
        return _api_close(handler, body or {})
    if method == "GET" and path == "/api/inbox/state":
        return _api_state(handler)
    if method == "GET" and path == "/api/inbox/queue":
        return _api_queue(handler)
    if method == "GET" and path == "/api/inbox/history":
        return _api_history(handler, qs)
    if method == "POST" and path == "/api/inbox/process":
        return _api_process(handler, body or {})
    if method == "POST" and path == "/api/inbox/remove":
        return _api_remove(handler, body or {})
    if method == "POST" and path == "/api/inbox/clear":
        return _api_clear(handler, body or {})
    if method == "GET" and path == "/api/inbox/folder/state":
        return _api_folder_state(handler)
    if method == "POST" and path == "/api/inbox/folder/config":
        return _api_folder_config(handler, body or {})
    if method == "POST" and path == "/api/inbox/folder/scan":
        return _api_folder_scan(handler, body or {})
    return False


def handle_public(handler, method, path, qs, body):
    if not isinstance(path, str):
        return False
    if path == "/inbox":
        return handler._serve_web_static("inbox.html", "text/html; charset=utf-8")
    if path == "/inbox.js":
        return handler._serve_web_static("inbox.js", "application/javascript; charset=utf-8")
    if path == "/api/inbox/mobile/state" and method == "GET":
        return _api_mobile_state(handler, qs)
    if path == "/api/inbox/mobile/upload" and method == "POST":
        return _api_mobile_upload(handler, qs)
    if path == "/api/inbox/mobile/remove" and method == "POST":
        return _api_mobile_remove(handler, qs, _read_json_body(handler))
    return False


def core_init(core):
    global CORE, INBOX_DIR, FILES_DIR, QUEUE_PATH, REJECTED_PATH, WATCH_PATH
    CORE = core
    INBOX_DIR = os.path.join(CORE.DATA_DIR, "inbox")
    FILES_DIR = os.path.join(INBOX_DIR, "files")
    QUEUE_PATH = os.path.join(INBOX_DIR, "queue.json")
    REJECTED_PATH = os.path.join(INBOX_DIR, "rejected.json")
    WATCH_PATH = os.path.join(INBOX_DIR, "watch.json")
    try:
        os.makedirs(FILES_DIR, exist_ok=True)
    except Exception:
        pass
    _load_queue()
    _load_rejected()
    _load_watch()
    _sync_watch_thread()
