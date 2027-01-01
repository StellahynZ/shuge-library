# -*- coding: utf-8 -*-
"""星流书阁 · 内置压缩/解压引擎封装（随包 7-Zip，不依赖本机安装任何软件）

用途：
- 统一处理 RAR / 7Z / 加密 ZIP / CBR / CB7 等压缩包与漫画；
- 只调用随绿色包分发的 `vendor/7zip/` 二进制（Windows x64/x86、Linux x64），
  不下载、不联网、不要求用户预装 WinRAR / 7-Zip / UnRAR；
- 所有解压都先校验条目路径与数量/体积上限，拒绝目录穿越与符号链接。

对外接口：
    engine_info() -> dict
    list_entries(path, password="") -> (entries, error)
    extract(path, dest, password="", timeout=600) -> (ok, message)
    read_entry(path, name, password="", timeout=120) -> (bytes, error)
"""
import os
import sys
import shutil
import tempfile
import subprocess

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MAX_ENTRIES = 4000
MAX_TOTAL_BYTES = 512 * 1024 * 1024
VERSION = "26.07"

_ENGINE_CACHE = None


def _candidates():
    env = (os.environ.get("SHUGE_7Z") or "").strip().strip('"')
    if env:
        yield env, False
    if sys.platform.startswith("win"):
        if sys.maxsize > 2 ** 32:
            yield os.path.join(BASE_DIR, "vendor", "7zip", "win64", "7z.exe"), True
        yield os.path.join(BASE_DIR, "vendor", "7zip", "win32", "7z.exe"), True
        if sys.maxsize <= 2 ** 32:
            yield os.path.join(BASE_DIR, "vendor", "7zip", "win64", "7z.exe"), True
    elif sys.platform == "darwin":
        yield os.path.join(BASE_DIR, "vendor", "7zip", "macos", "7zz"), True
    else:
        yield os.path.join(BASE_DIR, "vendor", "7zip", "linux-x64", "7zz"), True
    for name in ("7zz", "7z", "7za"):
        p = shutil.which(name)
        if p:
            yield p, False


def engine_info():
    """返回当前可用引擎信息；优先随包内置，找不到才回退系统命令。"""
    global _ENGINE_CACHE
    if _ENGINE_CACHE is not None:
        return dict(_ENGINE_CACHE)
    for path, bundled in _candidates():
        try:
            if path and os.path.isfile(path) and os.path.getsize(path) > 100000:
                _ENGINE_CACHE = {"available": True, "path": path, "bundled": bool(bundled),
                                 "name": "7-Zip", "version": VERSION}
                return dict(_ENGINE_CACHE)
        except OSError:
            continue
    _ENGINE_CACHE = {"available": False, "path": "", "bundled": False, "name": "7-Zip", "version": VERSION}
    return dict(_ENGINE_CACHE)


def available():
    return bool(engine_info().get("available"))


def _short_err(raw, fallback="压缩包处理失败"):
    s = (raw or b"").decode("utf-8", "ignore").strip()
    if not s:
        return fallback
    lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
    keep = [ln for ln in lines if not ln.startswith("7-Zip ") and not ln.startswith("Copyright")]
    return (keep[-1] if keep else lines[-1])[:180]


def _valid_entry_name(name):
    if not name or "\x00" in name:
        return False
    s = name.replace("\\", "/")
    if s.startswith("/") or (len(s) >= 2 and s[1] == ":"):
        return False
    parts = [p for p in s.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        return False
    return True


def _is_symlink_attr(attrs):
    """7-Zip -slt 的 Attributes 形如 `A -rw-r--r--` 或 `A ...A....`；Unix 符号链接模式以 l 开头。"""
    s = (attrs or "").strip()
    if not s:
        return False
    toks = s.split()
    if len(toks) >= 2 and toks[1].startswith("l"):
        return True
    return s.startswith("l")


def list_entries(path, password=""):
    """列出压缩包条目。返回 (entries, error)。

    entry: {"name", "size", "dir", "encrypted", "symlink"}
    """
    info = engine_info()
    if not info.get("available"):
        return [], "内置解压引擎缺失，请重新下载完整绿色包"
    args = [info["path"], "l", "-slt", "-ba", "-sccUTF-8",
            "-p" + (password if password else "-"), "--", path]
    try:
        rc, out, err = _run_rc(args, timeout=60)
    except Exception as e:
        return [], "读取压缩包失败：%s" % str(e)[:120]
    if rc != 0:
        return [], _short_err(err or out, "无法读取压缩包（可能已损坏或需要密码）")
    text = out.decode("utf-8", "ignore")
    entries = []
    cur = None
    for line in text.splitlines():
        if line.startswith("Path = "):
            if cur and cur.get("name"):
                entries.append(cur)
            cur = {"name": line[7:], "size": 0, "dir": False, "encrypted": False,
                   "symlink": False, "_attrs": "", "_folder": False}
        elif cur is not None and " = " in line:
            k, v = line.split(" = ", 1)
            if k == "Size":
                try:
                    cur["size"] = int(v.strip() or 0)
                except ValueError:
                    cur["size"] = 0
            elif k == "Attributes":
                cur["_attrs"] = v.strip()
            elif k == "Folder":
                cur["_folder"] = (v.strip() == "+")
            elif k == "Encrypted":
                cur["encrypted"] = (v.strip() == "+")
    if cur and cur.get("name"):
        entries.append(cur)
    out_entries = []
    for e in entries:
        attrs = e.pop("_attrs", "")
        folder = e.pop("_folder", False)
        e["dir"] = bool(folder or attrs.startswith("D") or e["name"].endswith(("/", "\\")))
        e["symlink"] = _is_symlink_attr(attrs)
        out_entries.append(e)
    return out_entries, ""


def _run_rc(args, timeout=600):
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, **kw)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        out, err = p.communicate()
        return 124, out, err + b"\nTimed out"
    return p.returncode, out, err


def _check_entries(entries):
    if not entries:
        return False, "压缩包为空"
    total = 0
    cnt = 0
    for e in entries:
        if not _valid_entry_name(e.get("name") or ""):
            return False, "压缩包包含不安全路径，已拒绝解压"
        if e.get("symlink"):
            return False, "压缩包包含符号链接，已拒绝解压"
        if not e.get("dir"):
            cnt += 1
            total += int(e.get("size") or 0)
            if cnt > MAX_ENTRIES or total > MAX_TOTAL_BYTES:
                return False, "压缩包超过解压安全上限（%d 个文件 / %.1f GB）" % (
                    MAX_ENTRIES, MAX_TOTAL_BYTES / 1073741824.0)
    return True, ""


def extract(path, dest, password="", timeout=600):
    """用内置 7-Zip 解压到 dest；先校验路径/数量/体积。返回 (ok, message)。"""
    info = engine_info()
    if not info.get("available"):
        return False, "内置解压引擎缺失，请重新下载完整绿色包"
    entries, err = list_entries(path, password=password)
    if err:
        return False, err
    ok, msg = _check_entries(entries)
    if not ok:
        return False, msg
    os.makedirs(dest, exist_ok=True)
    args = [info["path"], "x", "-y", "-bd", "-bso0", "-bsp0", "-sccUTF-8",
            "-o" + os.path.abspath(dest), ("-p" + password) if password else "-p-", "--", path]
    try:
        rc, out, errb = _run_rc(args, timeout=timeout)
    except Exception as e:
        return False, "解压失败：%s" % str(e)[:120]
    if rc != 0:
        return False, _short_err(errb or out, "解压失败（密码不对或文件损坏）")
    return True, "7-Zip 退出码 0"


def read_entry(path, name, password="", timeout=120):
    """读取单个条目的原始字节（解压到临时目录后读出，兼容所有 7-Zip 支持的格式）。"""
    if not _valid_entry_name(name):
        return None, "条目不安全"
    info = engine_info()
    if not info.get("available"):
        return None, "内置解压引擎缺失，请重新下载完整绿色包"
    tmp = tempfile.mkdtemp(prefix="shuge_7z_")
    try:
        args = [info["path"], "e", "-y", "-bd", "-bso0", "-bsp0", "-sccUTF-8",
                "-o" + tmp, ("-p" + password) if password else "-p-", "--", path, name]
        rc, out, errb = _run_rc(args, timeout=timeout)
        if rc != 0:
            return None, _short_err(errb or out, "读取压缩包条目失败")
        # 7-Zip 会保留或不保留目录前缀，按相对路径找，找不到再取唯一文件
        rel = name.replace("\\", "/").lstrip("/")
        cand = os.path.join(tmp, *[p for p in rel.split("/") if p not in ("", ".")])
        if os.path.isfile(cand):
            with open(cand, "rb") as f:
                return f.read(), ""
        for root, _dirs, fs in os.walk(tmp):
            for fn in fs:
                with open(os.path.join(root, fn), "rb") as f:
                    return f.read(), ""
        return None, "压缩包内找不到该条目"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
