# -*- coding: utf-8 -*-
"""星流书阁 · 手机遥控第二屏（最小只读版，shuge_remote）。

电脑阅读器在实验室开关开启后，把当前阅读状态（书名 / 章节 / 进度 / 目录 /
书签 / 批注 / 朗读状态）节流覆盖到内存；同一 Wi-Fi 下手机凭一次性短时令牌
只读查看，并可提交白名单内的遥控指令（上一章 / 下一章 / 跳章 / 朗读 / 暂停）。

硬约束：
  - 默认关闭：实验室 remote 开关未开启时，电脑端与手机端接口一律 403 中文提示；
  - 仅标准库；令牌只存内存：关闭 / 过期 / 服务重启即失效，同一时刻只允许一个活跃令牌；
  - 手机端严格只读：白名单指令队列（最多 50 条），无任何改书库 / 删书 / 工具接口；
  - 令牌 constant-time 比对、仅私网、同源 Origin、60 次/分钟限流；
  - 零外联：本模块不引入任何出站网络客户端库。
"""
import json
import time
import secrets
import threading

CORE = None

# ---- 常量 ----
DEFAULT_TTL_MIN = 15          # 默认令牌有效期（分钟）
TTL_MIN, TTL_MAX = 1, 60      # ttl_minutes 允许范围（分钟）
RATE_PER_MIN = 60             # 单令牌限流：每分钟最多 60 次
MAX_COMMANDS = 50             # 遥控指令队列上限
MAX_CHAPTERS = 2000          # 目录条目上限
MAX_BOOKMARKS = 200          # 书签条目上限
MAX_ANNOTATIONS = 100         # 批注条目上限

COMMAND_WHITELIST = ("prev", "next", "chapter", "tts", "pause")

_tokens = {}                  # token -> 会话记录
_state = {                    # 最近一次电脑阅读器上报的状态（内存，覆盖式）
    "book_id": None, "title": "", "author": "", "cur_chapter": 0,
    "pct": 0, "status": "", "total_chapters": 0,
    "chapters": [], "bookmarks": [], "annotations": [],
    "tts_playing": False, "open": False, "updated": 0,
}
_commands = []                # 待电脑端消费的遥控指令队列
_TOKEN_LOCK = threading.Lock()
_STATE_LOCK = threading.Lock()


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------
def _lab_enabled():
    try:
        import shuge_lab
        return bool(shuge_lab.is_enabled("remote"))
    except Exception:
        return False


def _reply(handler, message, http=403, code="SH-REMOTE-001"):
    """直发 JSON 字节，避免 send_json 对未登记 SH- 码兜底成 500（与 shuge_inbox 一致）。"""
    payload = {"error": message, "message": message, "code": code}
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler._send_json_bytes(data, http)
    return True


def _lab_off(handler):
    """实验室开关未开启时的统一 403 守卫。"""
    if _lab_enabled():
        return False
    _reply(handler, "手机遥控未开启：请先在电脑左侧「实验室」里打开开关", 403, "SH-REMOTE-001")
    return True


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


def _str(v, limit=200):
    if v is None:
        return ""
    return str(v)[:limit]


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _num(v, default=0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _clean_chapter(c):
    if not isinstance(c, dict):
        return None
    return {"index": _int(c.get("index"), 0), "title": _str(c.get("title"), 120)}


def _clean_bookmark(m):
    if not isinstance(m, dict):
        return None
    return {
        "chapter": _int(m.get("chapter"), 0),
        "pct": _num(m.get("pct"), 0),
        "snippet": _str(m.get("snippet"), 160),
        "note": _str(m.get("note"), 160),
        "created": m.get("created") if m.get("created") is not None else 0,
    }


def _clean_annotation(a):
    if not isinstance(a, dict):
        return None
    return {
        "chapter": _int(a.get("chapter"), 0),
        "chapter_title": _str(a.get("chapter_title"), 120),
        "quote": _str(a.get("quote"), 300),
        "note": _str(a.get("note"), 160),
    }


def _clean_list(items, limit, cleaner):
    if not isinstance(items, list):
        return []
    out = []
    for it in items[:limit]:
        c = cleaner(it)
        if c is not None:
            out.append(c)
    return out


def _sweep_tokens(now=None):
    now = time.time() if now is None else now
    for tok, rec in list(_tokens.items()):
        if rec.get("closed") or now > float(rec.get("expires") or 0):
            _tokens.pop(tok, None)


def _active_token():
    with _TOKEN_LOCK:
        _sweep_tokens()
        return next(iter(_tokens.values()), None)


# --------------------------------------------------------------------------
# 电脑端 · 已登录接口
# --------------------------------------------------------------------------
def _api_open(handler, body):
    if _lab_off(handler):
        return True
    if not handler._client_is_this_machine():
        return _reply(handler, "手机遥控只允许在星流书阁所在的这台电脑上开启", 403, "SH-AUTH-002")
    if handler.role != "admin":
        return _reply(handler, "需要管理员权限", 403, "SH-AUTH-003")
    try:
        port = handler.server.server_address[1]
    except Exception:
        port = int(CORE.CFG.get("port") or 8765)
    try:
        bind_host = str(handler.server.server_address[0] or "")
    except Exception:
        bind_host = ""
    if bind_host in ("127.0.0.1", "::1", "localhost"):
        return _reply(handler, "当前星流书阁只监听本机地址（127.0.0.1），手机无法访问。"
                               "请重启星流书阁让局域网监听生效后再打开手机遥控。", 400)
    urls = CORE.AUTH.lan_urls(port)
    if not urls:
        return _reply(handler, "没有检测到局域网 IP。请确认这台电脑已开启移动热点（或连接同一 Wi-Fi/手机热点）后重试。", 400)
    want_base = str(body.get("base_url") or "").strip()
    if want_base and not want_base.endswith("/"):
        want_base += "/"
    if want_base and want_base not in urls:
        return _reply(handler, "所选地址不是这台电脑当前可用的局域网地址", 400)
    base_url = want_base or urls[0]
    try:
        ttl_min = int(body.get("ttl_minutes") or DEFAULT_TTL_MIN)
    except (TypeError, ValueError):
        ttl_min = DEFAULT_TTL_MIN
    ttl_min = max(TTL_MIN, min(TTL_MAX, ttl_min))
    ttl = ttl_min * 60
    token = secrets.token_urlsafe(18)
    base = base_url
    url = base + "remote?t=" + token
    if len(url.encode("utf-8")) > CORE.QR.MAX_BYTES:
        return _reply(handler, "局域网地址过长，超出离线二维码容量", 400)
    try:
        qr_svg = CORE.QR.make_svg(url)
    except Exception as e:
        return _reply(handler, "二维码生成失败：%s" % str(e)[:80], 500)
    now = time.time()
    with _TOKEN_LOCK:
        _tokens.clear()  # 只允许一个活跃令牌，新开使旧失效
        _tokens[token] = {
            "token": token, "created": now, "expires": now + ttl, "closed": False,
            "url": url, "qr_svg": qr_svg, "phone_seen": False, "stamps": [], "ttl": ttl,
        }
    return handler.send_json({"ok": True, "token": token, "url": url, "qr_svg": qr_svg,
                              "expires": now + ttl, "ttl": ttl, "base_url": base, "lan_urls": urls})


def _api_close(handler, _body):
    if _lab_off(handler):
        return True
    with _TOKEN_LOCK:
        _tokens.clear()
    with _STATE_LOCK:
        _commands.clear()
    return handler.send_json({"ok": True})


def _api_session(handler):
    if _lab_off(handler):
        return True
    rec = _active_token()
    if rec is None:
        return handler.send_json({"open": False, "expires": 0, "remaining": 0, "url": "",
                                  "qr_svg": "", "phone_seen": False})
    remaining = max(0, int(rec["expires"] - time.time()))
    return handler.send_json({"open": True, "expires": rec["expires"], "remaining": remaining,
                              "url": rec["url"], "qr_svg": rec["qr_svg"],
                              "phone_seen": bool(rec.get("phone_seen"))})


def _api_pc_state(handler, body):
    if _lab_off(handler):
        return True
    book_id = body.get("book_id")
    snap = {
        "book_id": book_id if book_id is not None else None,
        "title": _str(body.get("title")),
        "author": _str(body.get("author")),
        "cur_chapter": _int(body.get("cur_chapter"), 0),
        "pct": _num(body.get("pct"), 0),
        "status": _str(body.get("status")),
        "total_chapters": _int(body.get("total_chapters"), 0),
        "chapters": _clean_list(body.get("chapters"), MAX_CHAPTERS, _clean_chapter),
        "bookmarks": _clean_list(body.get("bookmarks"), MAX_BOOKMARKS, _clean_bookmark),
        "annotations": _clean_list(body.get("annotations"), MAX_ANNOTATIONS, _clean_annotation),
        "tts_playing": bool(body.get("tts_playing")),
        "open": bool(body.get("open")),
        "updated": time.time(),
    }
    with _STATE_LOCK:
        _state.update(snap)
        commands = _commands[:]
        _commands.clear()
    return handler.send_json({"ok": True, "commands": commands})


# --------------------------------------------------------------------------
# 手机公开端 · 免登录（令牌 + 私网 + 同源 + 限流）
# --------------------------------------------------------------------------
def _mobile_auth(handler, qs):
    """返回 (rec, handled)；handled=True 时已回响应，调用方直接返回。"""
    if _lab_off(handler):
        return None, True
    if not handler._client_in_lan():
        return None, _reply(handler, "为保护书库，只有同一 Wi-Fi / 局域网内的设备能访问", 403,
                            "SH-REMOTE-004")
    if not handler._origin_ok():
        return None, _reply(handler, "出于安全考虑，这个来源的请求被拦下了", 403,
                           "SH-ORIGIN-001")
    tok = (qs.get("t", [""])[0] or "").strip()
    rec = None
    with _TOKEN_LOCK:
        _sweep_tokens()
        if tok:
            cand = _tokens.get(tok)
            if cand is not None and secrets.compare_digest(cand["token"], tok):
                rec = cand
    if rec is None:
        return None, _reply(handler, "遥控码已失效，请在电脑上重新打开手机遥控", 403,
                            "SH-REMOTE-002")
    now = time.time()
    with _TOKEN_LOCK:
        stamps = [t for t in rec.get("stamps", []) if now - t < 60]
        if len(stamps) >= RATE_PER_MIN:
            return None, _reply(handler, "操作太频繁，稍等片刻再试", 429, "SH-REMOTE-003")
        stamps.append(now)
        rec["stamps"] = stamps
        rec["phone_seen"] = True
    return rec, None


def _api_mobile_state(handler, qs):
    rec, bad = _mobile_auth(handler, qs)
    if bad:
        return True
    with _STATE_LOCK:
        st = dict(_state)
    total = int(st.get("total_chapters") or 0) or len(st.get("chapters") or [])
    cur = int(st.get("cur_chapter") or 0)
    chapters = []
    for ch in st.get("chapters") or []:
        idx = ch.get("index")
        chapters.append({"index": idx, "title": ch.get("title", ""), "current": idx == cur})
    pc_online = bool(st.get("open")) and st.get("book_id") is not None
    book = {
        "book_id": st.get("book_id"),
        "title": st.get("title", ""),
        "author": st.get("author", ""),
        "cur_chapter": cur,
        "pct": st.get("pct", 0),
        "status": st.get("status", ""),
        "total_chapters": total,
        "tts_playing": bool(st.get("tts_playing")) and pc_online,
        "open": pc_online,
    }
    remaining = max(0, int(rec["expires"] - time.time()))
    return handler.send_json({
        "ok": True, "app": "星流书阁 · 手机遥控",
        "expires": rec["expires"], "remaining": remaining,
        "pc_online": pc_online,
        "book": book, "chapters": chapters,
        "bookmarks": st.get("bookmarks", []),
        "annotations": st.get("annotations", []),
        "progress": {"cur_chapter": cur, "pct": st.get("pct", 0), "status": st.get("status", "")},
    })


def _api_mobile_command(handler, qs, body):
    rec, bad = _mobile_auth(handler, qs)
    if bad:
        return True
    cmd = str(body.get("cmd") or "").strip()
    if cmd not in COMMAND_WHITELIST:
        return _reply(handler, "不支持的遥控指令：%s" % cmd, 400, "SH-REMOTE-005")
    value = None
    if cmd == "chapter":
        v = body.get("value")
        if isinstance(v, bool) or v is None:
            return _reply(handler, "跳章指令缺少有效的章节序号", 400, "SH-REMOTE-005")
        try:
            value = int(v)
        except (TypeError, ValueError):
            return _reply(handler, "跳章指令的章节序号必须是数字", 400, "SH-REMOTE-005")
        with _STATE_LOCK:
            total = int(_state.get("total_chapters") or 0) or len(_state.get("chapters") or [])
        if total > 0:
            value = max(0, min(total - 1, value))
        else:
            value = 0
    with _STATE_LOCK:
        if len(_commands) >= MAX_COMMANDS:
            return _reply(handler, "遥控指令队列已满，请稍后再试", 429, "SH-REMOTE-003")
        _commands.append({"cmd": cmd, "value": value, "at": time.time()})
    return handler.send_json({"ok": True, "queued": True})


# --------------------------------------------------------------------------
# 路由分发（由 shuge_extapi 调用）
# --------------------------------------------------------------------------
def handle(handler, method, path, qs, body):
    if not isinstance(path, str) or not path.startswith("/api/remote/"):
        return False
    if method == "POST" and path == "/api/remote/open":
        return _api_open(handler, body or {})
    if method == "POST" and path == "/api/remote/close":
        return _api_close(handler, body or {})
    if method == "GET" and path == "/api/remote/session":
        return _api_session(handler)
    if method == "POST" and path == "/api/remote/pc/state":
        return _api_pc_state(handler, body or {})
    return False


def handle_public(handler, method, path, qs, body):
    if not isinstance(path, str):
        return False
    if path == "/remote":
        return handler._serve_web_static("remote.html", "text/html; charset=utf-8")
    if path == "/remote.js":
        return handler._serve_web_static("remote.js", "application/javascript; charset=utf-8")
    if path == "/api/remote/mobile/state" and method == "GET":
        return _api_mobile_state(handler, qs)
    if path == "/api/remote/mobile/command" and method == "POST":
        return _api_mobile_command(handler, qs, _read_json_body(handler))
    return False


def force_close():
    """实验室关闭 remote 开关时由 shuge_lab 调用：立即失效令牌并清空指令队列。"""
    with _TOKEN_LOCK:
        _tokens.clear()
    with _STATE_LOCK:
        _commands.clear()


def core_init(core):
    global CORE
    CORE = core
