# -*- coding: utf-8 -*-
"""星流书阁 · 局域网多设备状态 / 访客 / 访问记录（shuge_multidevice，第 4 波后端）。

只复用现有账号 / 访客 / 一次性配对令牌 / 投递箱机制，默认关闭；严格仅私网同源，
不开放公网或远程改库；本模块不引入任何出站请求。

路由（已登录后由 EXTAPI 分发）：
  - GET  /api/lan/multidevice/state        多设备状态概览（访客只读可见）
  - POST /api/lan/multidevice/guest/ensure  本机管理员确保访客账号存在（只读）
  - GET  /api/lan/multidevice/access       最近局域网访问记录（脱敏）

安全约束：
  - 不新建配对令牌；pair / inbox 状态只读现有开关，响应中绝不回传令牌 / 密码 / cookie；
  - 访问记录 detail 中的 token / password / cookie 等字段一律替换为 ***，长度截断 160；
  - 状态中的 URL 仅为私网 / 回环候选地址，不含任何公网字段。
"""
import re
import secrets
import time

CORE = None

# 与局域网设备相关的 oplog 动作（按现有 action 实际值匹配）
LAN_ACTIONS = {
    "offline_import", "upload", "share",
    "inbox_import", "inbox_extract", "inbox_to_epub",
    "inbox_folder_scan", "inbox_folder_config",
}
LAN_PREFIXES = ("assistant_", "pair_", "inbox_")

RECENT_LIMIT = 30
DETAIL_MAX = 160

_SENS_RE = re.compile(
    r'(?i)(token|password|passwd|cookie|secret|api[_-]?key|access[_-]?key)\s*[=:]\s*[^\s;，,]+')

_LAN_ERRORS = [
    ("SH-LAN-001", 403, "需要本机管理员权限才能操作访客账号", "只有这台电脑上的管理员才能管理访客账号"),
    ("SH-LAN-002", 400, "访客账号创建失败", "访客账号创建失败，请稍后重试"),
]


def core_init(core):
    global CORE
    CORE = core
    _register_errors()


def _register_errors():
    try:
        err_mod = getattr(CORE, "ERR", None)
        if err_mod is None:
            return
        existing = set(getattr(err_mod, "_BY_CODE", {}))
        for code, http, dev, msg in _LAN_ERRORS:
            if code in existing:
                continue
            err_mod.C.append({"code": code, "http": http, "dev": dev, "message": msg,
                               "action": "", "retryable": False, "log": False})
        err_mod._BY_CODE = {x["code"]: x for x in err_mod.C}
    except Exception:
        pass


# --------------------------------------------------------------------------
# 状态汇总
# --------------------------------------------------------------------------
def _port_of(handler):
    try:
        return int(handler.server.server_address[1])
    except Exception:
        return int(CORE.CFG.get("port") or 8765)


def _bind_of(handler):
    try:
        return str(handler.server.server_address[0] or "")
    except Exception:
        return ""


def _guest_info():
    conn = CORE.db()
    try:
        row = conn.execute(
            "SELECT id, username FROM users WHERE role='guest' ORDER BY id LIMIT 1").fetchone()
        count = conn.execute("SELECT COUNT(*) AS c FROM users WHERE role='guest'").fetchone()["c"]
    finally:
        conn.close()
    return {"exists": bool(row), "count": int(count or 0), "readonly": True,
            "username": row["username"] if row else ""}


def _pair_info():
    """读取现有一次性配对令牌状态；不回传令牌本身。"""
    tokens = getattr(CORE, "PAIR_TOKENS", {}) or {}
    now = time.time()
    pending = []
    for rec in tokens.values():
        if not isinstance(rec, dict):
            continue
        if rec.get("used") or rec.get("revoked"):
            continue
        if now > float(rec.get("expires") or 0):
            continue
        pending.append(rec)
    ttl = 0
    for rec in pending:
        ttl = max(ttl, max(0, int(float(rec.get("expires") or 0) - now)))
    return {"pair_ready": bool(pending), "ttl": ttl}


def _inbox_info():
    """复用投递箱现有活跃令牌状态；不回传令牌 / 链接。"""
    try:
        import shuge_inbox as INBOX
        rec = INBOX._active_token()
    except Exception:
        rec = None
    if rec is None:
        return {"open": False, "ttl": 0}
    remaining = max(0, int(float(rec.get("expires") or 0) - time.time()))
    return {"open": True, "ttl": remaining}


def _mask_detail(detail):
    d = str(detail or "")
    d = _SENS_RE.sub(lambda m: "%s=***" % m.group(1), d)
    return d[:DETAIL_MAX]


def _is_lan_action(action):
    if action in LAN_ACTIONS:
        return True
    return any(action.startswith(p) for p in LAN_PREFIXES)


def _recent_records(limit=RECENT_LIMIT):
    conn = CORE.db()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT l.id, l.user_id, l.ts, l.action, l.detail, u.username "
            "FROM op_log l LEFT JOIN users u ON u.id=l.user_id "
            "ORDER BY l.id DESC LIMIT 120").fetchall()]
    finally:
        conn.close()
    items = []
    for r in rows:
        action = str(r.get("action") or "")
        if not _is_lan_action(action):
            continue
        items.append({
            "at": float(r.get("ts") or 0),
            "user": r.get("username") or "",
            "action": action,
            "detail": _mask_detail(r.get("detail")),
        })
        if len(items) >= limit:
            break
    return items


def _state(handler):
    share = bool(CORE.share_mode())
    bind = _bind_of(handler)
    port = _port_of(handler)
    loopback = bind in ("", "127.0.0.1", "::1", "localhost")
    try:
        urls = CORE.AUTH.lan_urls(port)
    except Exception:
        urls = []
    guest = _guest_info()
    pair = _pair_info()
    inbox = _inbox_info()
    recent = _recent_records()
    return {
        "ok": True,
        "share_mode": share,
        "bind": bind,
        "loopback_only": loopback,
        "port": port,
        "lan_urls": urls,
        "lan_candidates": urls,
        "policy": {
            "private_only": True,
            "public_access": "blocked",
            "lan_library_write": "admin_only",
            "guest": "read_only",
        },
        "guest": guest,
        "pair": pair,
        "inbox": inbox,
        "recent": recent,
        "note": "多设备仅允许本机或同一局域网（Wi-Fi）内访问；访客只读，写入需本机管理员。",
    }


# --------------------------------------------------------------------------
# 接口处理
# --------------------------------------------------------------------------
def _err(handler, code, msg, http=400):
    handler.send_json({"error": msg, "message": msg, "code": code}, http)
    return True


def _handle_state(handler):
    handler.send_json(_state(handler))
    return True


def _handle_access(handler):
    items = _recent_records()
    handler.send_json({"ok": True, "items": items, "total": len(items)})
    return True


def _handle_guest_ensure(handler, body):
    if handler.role != "admin":
        return _err(handler, "SH-LAN-001", "只有这台电脑上的管理员才能管理访客账号", 403)
    if not handler._client_is_this_machine():
        return _err(handler, "SH-LAN-001", "访客账号管理只允许在星流书阁所在的这台电脑上操作", 403)

    guest = _guest_info()
    if guest["exists"]:
        handler.send_json({"ok": True, "created": False, "exists": True,
                           "readonly": True, "username": guest["username"], "count": guest["count"]})
        return True

    password = secrets.token_urlsafe(12)
    conn = CORE.db()
    try:
        try:
            uid = CORE.AUTH.create_user(conn, "guest", password, "guest")
        except ValueError as e:
            # 用户名已被占用：回查是否已有访客账号，否则返回中文错误
            row = conn.execute(
                "SELECT id, username FROM users WHERE role='guest' ORDER BY id LIMIT 1").fetchone()
            if row:
                handler.send_json({"ok": True, "created": False, "exists": True,
                                   "readonly": True, "username": row["username"]})
                return True
            return _err(handler, "SH-LAN-002", str(e) or "访客账号创建失败", 400)
        CORE.add_oplog(conn, handler.uid, "guest_ensure", "创建访客账号（只读）")
        conn.commit()
    finally:
        conn.close()

    handler.send_json({"ok": True, "created": True, "exists": True, "readonly": True,
                       "username": "guest", "password": password, "uid": uid})
    return True


def handle(handler, method, path, qs, body):
    """已登录请求分发；仅承接 /api/lan/multidevice/* 路径，其余返回 False。"""
    if not isinstance(path, str) or not path.startswith("/api/lan/multidevice/"):
        return False
    if path == "/api/lan/multidevice/state" and method == "GET":
        return _handle_state(handler)
    if path == "/api/lan/multidevice/access" and method == "GET":
        return _handle_access(handler)
    if path == "/api/lan/multidevice/guest/ensure" and method == "POST":
        return _handle_guest_ensure(handler, body or {})
    return False
