# -*- coding: utf-8 -*-
"""星流书阁 · 账号 / 会话 / 分享链接（标准库哈希，无第三方依赖）。"""
import os
import time
import json
import hmac
import hashlib
import secrets
import threading
import socket
import sys
import ipaddress

CORE = None  # 由 server.py 注入（提供 db() 等）

LOGIN_FAILS = {}
LOGIN_LOCK = threading.Lock()
LOGIN_MAX_FAILS = 8
LOGIN_LOCK_SECONDS = 120
SESSION_DAYS = 30


def _db():
    return CORE.db()


# --------------------------------------------------------------------------
# 密码
# --------------------------------------------------------------------------
def hash_password(password, salt=None):
    pw = str(password or "")
    if salt is None:
        salt = secrets.token_hex(16)
    dk = hashlib.scrypt(pw.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1, dklen=32)
    return "scrypt$%s$%s" % (salt, dk.hex())


def verify_password(password, stored):
    stored = str(stored or "")
    if not stored.startswith("scrypt$"):
        return False
    try:
        _, salt, hexdk = stored.split("$", 2)
        dk = hashlib.scrypt(str(password or "").encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(dk.hex(), hexdk)
    except Exception:
        return False


# --------------------------------------------------------------------------
# 用户
# --------------------------------------------------------------------------
def ensure_default_user(conn):
    r = conn.execute("SELECT id FROM users WHERE id=1").fetchone()
    if not r:
        conn.execute("INSERT OR IGNORE INTO users (id, username, password_hash, role, created) VALUES (1, '本机', '', 'admin', ?)",
                     (time.time(),))
        conn.commit()


def get_user(conn, uid):
    r = conn.execute("SELECT id, username, role, password_hash, created FROM users WHERE id=?", (uid,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["has_password"] = bool(d.get("password_hash"))
    d.pop("password_hash", None)
    return d


def get_user_by_name(conn, username):
    return conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()


def count_users(conn):
    return conn.execute("SELECT COUNT(*) AS c FROM users WHERE password_hash IS NOT NULL AND password_hash != ''").fetchone()["c"]


def create_user(conn, username, password, role="user"):
    username = str(username or "").strip()
    if not username or len(username) > 32:
        raise ValueError("用户名不能为空且不超过 32 字")
    if len(str(password or "")) < 4:
        raise ValueError("密码至少 4 位")
    if role not in ("admin", "user", "guest"):
        raise ValueError("角色无效")
    if conn.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
        raise ValueError("用户名已存在")
    cur = conn.execute("INSERT INTO users (username, password_hash, role, created) VALUES (?,?,?,?)",
                       (username, hash_password(password), role, time.time()))
    conn.commit()
    return cur.lastrowid


def set_user_password(conn, uid, password):
    if len(str(password or "")) < 4:
        raise ValueError("密码至少 4 位")
    conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(password), uid))
    # 密码变更后作废该用户的旧会话，避免旧 Cookie / 已泄露会话继续有效
    conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    conn.commit()


def set_user_role(conn, uid, role):
    if role not in ("admin", "user", "guest"):
        raise ValueError("角色无效")
    if uid == 1:
        raise ValueError("默认本机用户不能改角色")
    conn.execute("UPDATE users SET role=? WHERE id=?", (role, uid))
    conn.commit()


def delete_user(conn, uid):
    if uid == 1:
        raise ValueError("默认本机用户不能删除")
    conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    conn.execute("DELETE FROM user_book_state WHERE user_id=?", (uid,))
    conn.execute("DELETE FROM bookmarks WHERE user_id=?", (uid,))
    conn.execute("DELETE FROM annotations WHERE user_id=?", (uid,))
    conn.execute("DELETE FROM shelves WHERE user_id=?", (uid,))
    for table in ("reading_log", "reader_settings", "auto_tag_rules"):
        try:
            conn.execute("DELETE FROM %s WHERE user_id=?" % table, (uid,))
        except Exception:
            pass
    try:
        conn.execute("DELETE FROM share_links WHERE user_id=?", (uid,))
    except Exception:
        pass
    conn.execute("DELETE FROM users WHERE id=?", (uid,))
    conn.commit()


# --------------------------------------------------------------------------
# 会话
# --------------------------------------------------------------------------
def create_session(conn, user_id):
    sid = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    now = time.time()
    expires = now + SESSION_DAYS * 86400
    conn.execute("INSERT INTO sessions (sid, user_id, created, expires, csrf) VALUES (?,?,?,?,?)",
                 (sid, user_id, now, expires, csrf))
    conn.commit()
    return {"sid": sid, "csrf": csrf, "expires": expires}


def get_session(conn, sid):
    if not sid:
        return None
    r = conn.execute(
        "SELECT s.sid, s.user_id, s.csrf, s.expires, u.username, u.role, u.password_hash "
        "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.sid=?", (sid,)).fetchone()
    if not r:
        return None
    if r["expires"] < time.time():
        try:
            conn.execute("DELETE FROM sessions WHERE sid=?", (sid,))
            conn.commit()
        except Exception:
            pass
        return None
    return {"sid": r["sid"], "user_id": r["user_id"], "csrf": r["csrf"], "username": r["username"],
            "role": r["role"], "has_password": bool(r["password_hash"])}


def delete_session(conn, sid):
    if sid:
        conn.execute("DELETE FROM sessions WHERE sid=?", (sid,))
        conn.commit()


def parse_cookies(header):
    out = {}
    for part in str(header or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


# --------------------------------------------------------------------------
# 登录限流
# --------------------------------------------------------------------------
def login_locked(key):
    with LOGIN_LOCK:
        rec = LOGIN_FAILS.get(key)
        if not rec:
            return 0
        until, count = rec
        if type(until) is float and until > time.time():
            return int(until - time.time()) + 1
        if count >= LOGIN_MAX_FAILS:
            LOGIN_FAILS.pop(key, None)
        return 0


def login_fail(key):
    with LOGIN_LOCK:
        until, count = LOGIN_FAILS.get(key, (0, 0))
        if isinstance(until, float) and until > time.time():
            return
        count += 1
        if count >= LOGIN_MAX_FAILS:
            LOGIN_FAILS[key] = (time.time() + LOGIN_LOCK_SECONDS, count)
        else:
            LOGIN_FAILS[key] = (time.time(), count)


def login_ok(key):
    with LOGIN_LOCK:
        LOGIN_FAILS.pop(key, None)


# --------------------------------------------------------------------------
# 分享链接
# --------------------------------------------------------------------------
def create_share(conn, book_id, user_id, days=7):
    token = secrets.token_urlsafe(18)
    now = time.time()
    expires = (now + days * 86400) if days and days > 0 else 0
    conn.execute("INSERT INTO share_links (token, book_id, user_id, created, expires, revoked) VALUES (?,?,?,?,?,0)",
                 (token, book_id, user_id, now, expires))
    conn.commit()
    return token


def get_share(conn, token):
    r = conn.execute("SELECT * FROM share_links WHERE token=?", (token,)).fetchone()
    if not r:
        return None
    d = dict(r)
    if d.get("revoked"):
        return None
    if d.get("expires") and d["expires"] < time.time():
        return None
    return d


# --------------------------------------------------------------------------
# 局域网地址
# --------------------------------------------------------------------------
def _is_lan_ipv4(ip):
    try:
        a = ipaddress.ip_address(ip)
        if not isinstance(a, ipaddress.IPv4Address):
            return False
        return any(a in net for net in (
            ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("172.16.0.0/12"),
            ipaddress.ip_network("192.168.0.0/16"), ipaddress.ip_network("169.254.0.0/16")))
    except Exception:
        return False


def _windows_adapter_ips():
    """纯本地读取 Windows 网卡 IPv4（含移动热点/Direct 虚拟网卡），不发起任何网络请求。"""
    if not sys.platform.startswith("win"):
        return []
    try:
        import ctypes
        from ctypes import wintypes

        class SOCKET_ADDRESS(ctypes.Structure):
            _fields_ = [("lpSockaddr", ctypes.c_void_p), ("iSockaddrLength", ctypes.c_int)]

        class SOCKADDR_IN(ctypes.Structure):
            _fields_ = [("sin_family", ctypes.c_ushort), ("sin_port", ctypes.c_ushort),
                        ("sin_addr", ctypes.c_ubyte * 4), ("sin_zero", ctypes.c_ubyte * 8)]

        class IP_ADAPTER_UNICAST_ADDRESS(ctypes.Structure):
            pass

        IP_ADAPTER_UNICAST_ADDRESS._fields_ = [
            ("Length", wintypes.ULONG), ("Flags", wintypes.DWORD),
            ("Next", ctypes.POINTER(IP_ADAPTER_UNICAST_ADDRESS)),
            ("Address", SOCKET_ADDRESS),
        ]

        class IP_ADAPTER_ADDRESSES(ctypes.Structure):
            pass

        IP_ADAPTER_ADDRESSES._fields_ = [
            ("Length", wintypes.ULONG), ("IfIndex", wintypes.DWORD),
            ("Next", ctypes.POINTER(IP_ADAPTER_ADDRESSES)),
            ("AdapterName", ctypes.c_char_p),
            ("FirstUnicastAddress", ctypes.POINTER(IP_ADAPTER_UNICAST_ADDRESS)),
            ("FirstAnycastAddress", ctypes.c_void_p),
            ("FirstMulticastAddress", ctypes.c_void_p),
            ("FirstDnsServerAddress", ctypes.c_void_p),
            ("DnsSuffix", ctypes.c_wchar_p),
            ("Description", ctypes.c_wchar_p),
            ("FriendlyName", ctypes.c_wchar_p),
            ("PhysicalAddress", ctypes.c_ubyte * 8),
            ("PhysicalAddressLength", wintypes.DWORD),
            ("Flags", wintypes.DWORD), ("Mtu", wintypes.DWORD),
            ("IfType", wintypes.DWORD), ("OperStatus", ctypes.c_int),
        ]

        af_inet = 2
        flags = 0x000E  # SKIP_ANYCAST | SKIP_MULTICAST | SKIP_DNS_SERVER
        size = wintypes.ULONG(15000)
        buf = None
        for _ in range(4):
            buf = ctypes.create_string_buffer(size.value)
            ret = ctypes.windll.iphlpapi.GetAdaptersAddresses(
                wintypes.ULONG(af_inet), wintypes.ULONG(flags), None, buf, ctypes.byref(size))
            if ret == 0:
                break
            if ret != 111:  # ERROR_BUFFER_OVERFLOW
                return []
        else:
            return []
        out = []
        cur = ctypes.cast(buf, ctypes.POINTER(IP_ADAPTER_ADDRESSES))
        while cur:
            a = cur.contents
            if int(a.OperStatus) == 1:  # IfOperStatusUp
                desc = " ".join([str(a.Description or ""), str(a.FriendlyName or "")]).strip()
                ua = a.FirstUnicastAddress
                while ua:
                    try:
                        sa = ctypes.cast(ua.contents.Address.lpSockaddr, ctypes.POINTER(SOCKADDR_IN)).contents
                        ip = socket.inet_ntoa(bytes(sa.sin_addr))
                        if _is_lan_ipv4(ip):
                            out.append((ip, desc))
                    except Exception:
                        pass
                    ua = ua.contents.Next
            cur = a.Next
        return out
    except Exception:
        return []


def _local_ip_details():
    """返回 {ip: 网卡描述}；只查本机接口与 hosts，不发任何外部请求。"""
    ips = {}
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and _is_lan_ipv4(ip):
                ips.setdefault(ip, "")
    except Exception:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if ip and _is_lan_ipv4(ip):
                ips.setdefault(ip, "")
    except Exception:
        pass
    for ip, desc in _windows_adapter_ips():
        ips[ip] = desc or ips.get(ip, "")
    return ips


def _classify_ip(ip, desc=""):
    """按常见地址/网卡名识别电脑移动热点与手机热点（只作排序和提示，不改变私网边界）。"""
    d = (desc or "").lower()
    if ip == "192.168.137.1" or ip.startswith("192.168.137.") or "wi-fi direct" in d or "mobile hotspot" in d or "移动热点" in d:
        return "hotspot_pc", "电脑移动热点"
    if ip.startswith("192.168.43.") or ip.startswith("172.20.10."):
        return "hotspot_phone", "手机热点"
    if ip.startswith("169.254."):
        return "linklocal", "链路本地"
    if "wi-fi" in d or "wlan" in d or "wireless" in d or "无线" in d:
        return "wifi", "Wi-Fi（可能是手机热点）"
    return "lan", "局域网 / 有线"


def lan_candidates(port):
    """返回本机可用的局域网地址，排序优先电脑移动热点、其次手机热点/Wi-Fi、普通局域网。"""
    details = _local_ip_details()
    out = []
    for ip, desc in details.items():
        kind, label = _classify_ip(ip, desc)
        out.append({"ip": ip, "url": "http://%s:%d/" % (ip, port),
                    "kind": kind, "label": label, "iface": desc or ""})
    rank = {"hotspot_pc": 0, "hotspot_phone": 1, "wifi": 2, "lan": 3, "linklocal": 4}
    out.sort(key=lambda x: (rank.get(x["kind"], 9), tuple(int(z) for z in x["ip"].split("."))))
    return out


def lan_urls(port):
    """仅枚举本机局域网 IPv4 地址；不向任何外部地址发包或建立连接。"""
    return [c["url"] for c in lan_candidates(port)]
