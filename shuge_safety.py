# -*- coding: utf-8 -*-
"""星流书阁安全基元：架构不变量（无出站外联）+ 安全解析。
- 这里不引入任何网络库；仅做 XML 防 XXE/实体膨胀 与 主域名白名单辅助。
- 所有 XML 解析统一走 xml_fromstring / xml_iterparse：拒绝 DOCTYPE / ENTITY（阻断 XXE 与 Billion Laughs）。
"""
import io
import re
import xml.etree.ElementTree as ET

_DANGER = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.I)
XML_MAX_BYTES = 64 * 1024 * 1024


def _check_xml_bytes(b):
    if not isinstance(b, (bytes, bytearray)):
        b = str(b).encode("utf-8", "ignore")
    b = bytes(b)
    # 宽编码（UTF-16/UTF-32 BOM 或 NUL 交错）先归一为 UTF-8 再扫描，防止字节匹配被绕过
    if b[:2] in (b"\xff\xfe", b"\xfe\xff") or b[:4] in (b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00"):
        try:
            enc = "utf-32" if b[:4] in (b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00") else "utf-16"
            b = b.decode(enc, "replace").encode("utf-8")
        except Exception:
            raise ValueError("XML 编码异常（已按安全策略拒绝）")
    elif b[:200].count(b"\x00") > 40:
        encs = ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be")
        for enc in encs:
            try:
                dec = b.decode(enc)
            except Exception:
                continue
            if dec and dec.count("\ufffd") <= 2:
                b = dec.encode("utf-8")
                break
        else:
            raise ValueError("XML 编码异常（已按安全策略拒绝）")
    if len(b) > XML_MAX_BYTES:
        raise ValueError("XML 文档超过安全大小上限")
    if _DANGER.search(b[:65536]) or _DANGER.search(b[-65536:]):
        raise ValueError("XML 含不允许的 DOCTYPE/ENTITY（已按安全策略拒绝）")
    # 快速全文兜底（防止 DOCTYPE 藏在中间）
    if b"DOCTYPE" in b.upper() or b"<!ENTITY" in b.upper():
        raise ValueError("XML 含不允许的 DOCTYPE/ENTITY（已按安全策略拒绝）")
    return b


def xml_fromstring(data):
    b = data.encode("utf-8", "ignore") if isinstance(data, str) else bytes(data)
    return ET.fromstring(_check_xml_bytes(b))


def xml_iterparse(f, events=("end",)):
    try:
        b = f.read()
    except Exception:
        b = open(f, "rb").read()
    _check_xml_bytes(b)
    return ET.iterparse(io.BytesIO(b), events=events)


def is_loopback_host(host):
    h = (host or "").strip().lower().strip("[]")
    return h in ("127.0.0.1", "localhost", "::1")


def is_private_literal(host):
    import ipaddress
    try:
        ip = ipaddress.ip_address((host or "").strip().strip("[]"))
    except ValueError:
        return False
    return bool(ip.is_loopback or ip.is_private or ip.is_link_local)


_ABS_PATH_RE = None


def strip_abs_paths(text):
    """日志脱敏：把消息里的绝对路径替换为其文件名，只保留类型/相对名，不暴露主机目录结构。"""
    global _ABS_PATH_RE
    if text is None:
        return ""
    s = str(text)
    try:
        import re as _re
        if _ABS_PATH_RE is None:
            # Unix 绝对路径（含 ~/ 与 /home/user/...）与 Windows 盘符路径
            _ABS_PATH_RE = _re.compile(
                r"(?:[A-Za-z]:\\|~/|/)[^\s\"'<>|*?\[\]]*", _re.I)

        def _base(m):
            p = m.group(0)
            tail = p.replace("\\", "/").rstrip("/").split("/")[-1]
            return tail if tail else "<path>"

        s = _ABS_PATH_RE.sub(_base, s)
    except Exception:
        pass
    return s
