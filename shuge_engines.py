# -*- coding: utf-8 -*-
"""星流书阁 · 随包冷门格式引擎封装（完全离线）

软件自带两个开源解析引擎的可执行文件，只在本地临时目录里调用，不联网、
不写书库、不要求用户安装任何外部程序：

- eruditio（Apache-2.0）：LRF / SNB / PML / PMLZ / CHM / DjVu 文本层 / PDB 子格式 /
  TXTZ / HTMLZ / OEB / FBZ 等。
- ebook-rs（MIT）：LIT / RB / KFX / PDF（用于 AZW4 内嵌 PDF）等，部分格式与
  eruditio 互为兜底。

两个引擎都只输出 UTF-8 纯文本到临时文件，由 shuge_formats 统一做清洗与截断。

优化说明：
- 转换结果按「引擎指纹 + 文件指纹 + 扩展名 + 参数」缓存到可删除的缓存目录，
  只缓存成功结果，有总容量与单条上限；缓存不参与备份、可随时清空重建。
- 子进程 stdout/stderr 写临时日志文件，避免大日志占内存或管道阻塞。
- Windows 超时使用 taskkill /T 结束进程树并重试清理临时目录，避免文件锁残留。
- AZW4 切内嵌 PDF 改为分块扫描，不再把整个最大 512MB 文件读进内存。
"""
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid

MAX_INPUT_BYTES = 512 * 1024 * 1024
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
DEFAULT_TIMEOUT = 180

# 缓存：默认关闭，由 server 启动时设置到 data/cache/engines；不会进入备份。
_CACHE_DIR = ""
_CACHE_LOCK = threading.Lock()
_CACHE_MAX_BYTES = 128 * 1024 * 1024
_CACHE_ITEM_MAX_COMPRESSED_BYTES = 16 * 1024 * 1024
_CACHE_MAX_TEXT_CHARS = 8 * 1024 * 1024
_EXE_FP_CACHE = {}

_ENGINE_META = {
    "eruditio": {
        "label": "Eruditio",
        "exe": "eruditio-convert",
        "dir": "eruditio",
        "env": "SHUGE_ERUDITIO_BIN",
    },
    "ebook-rs": {
        "label": "ebook-rs",
        "exe": "ebook-rs",
        "dir": "ebook-rs",
        "env": "SHUGE_EBOOK_RS_BIN",
    },
}


class EngineError(Exception):
    """引擎不可用或转换失败（中文原因）。"""


def _platform_dir():
    if sys.platform.startswith("win"):
        return "win64"
    if sys.platform == "darwin":
        return "macos-x64"
    return "linux-x64"


def _base_dir():
    return os.path.dirname(os.path.abspath(__file__))


def engine_path(engine):
    """返回随包引擎可执行文件路径；不存在返回空字符串。"""
    meta = _ENGINE_META.get(engine)
    if not meta:
        return ""
    override = (os.environ.get(meta["env"]) or "").strip()
    if override and os.path.isfile(override):
        return override
    exe = meta["exe"] + (".exe" if sys.platform.startswith("win") else "")
    candidates = [
        os.path.join(_base_dir(), "vendor", meta["dir"], _platform_dir(), exe),
        os.path.join(_base_dir(), "vendor", meta["dir"], exe),
    ]
    for p in candidates:
        if os.path.isfile(p):
            return p
    return ""


def engine_info():
    """启动自检 / 前端能力展示用：两个引擎是否随包可用。"""
    info = {}
    for name, meta in _ENGINE_META.items():
        p = engine_path(name)
        info[name] = {"label": meta["label"], "available": bool(p)}
    return info


# ---------------------------------------------------------------------------
# 可重建缓存（不进备份）
# ---------------------------------------------------------------------------
def set_cache_dir(path):
    """设置可重建缓存目录；传空字符串可关闭缓存。"""
    global _CACHE_DIR
    _CACHE_DIR = os.path.abspath(path) if path else ""
    _EXE_FP_CACHE.clear()


def cache_info():
    """返回缓存统计，供测试/自检使用。"""
    d = _CACHE_DIR
    files = 0
    size = 0
    if d and os.path.isdir(d):
        try:
            for fn in os.listdir(d):
                fp = os.path.join(d, fn)
                if os.path.isfile(fp):
                    files += 1
                    size += os.path.getsize(fp)
        except OSError:
            pass
    return {"dir": d, "files": files, "bytes": size, "max_bytes": _CACHE_MAX_BYTES}


def cache_clear():
    """清空缓存；失败静默，缓存本来就是可重建的。"""
    d = _CACHE_DIR
    if not d or not os.path.isdir(d):
        return 0
    removed = 0
    with _CACHE_LOCK:
        try:
            for fn in os.listdir(d):
                fp = os.path.join(d, fn)
                if not os.path.isfile(fp):
                    continue
                try:
                    os.remove(fp)
                    removed += 1
                except OSError:
                    pass
        except OSError:
            pass
    return removed


def _file_fingerprint(path, sample_bytes=65536):
    """文件指纹：路径 + 大小 + mtime + 首 64KB；足够区分本地文件且避免全量读大文件。"""
    st = os.stat(path)
    h = hashlib.sha256()
    h.update(os.path.abspath(path).encode("utf-8", "surrogatepass"))
    h.update(str(st.st_size).encode("ascii"))
    h.update(str(st.st_mtime_ns).encode("ascii"))
    if sample_bytes and st.st_size > 0:
        with open(path, "rb") as f:
            h.update(f.read(min(sample_bytes, st.st_size)))
    return h.hexdigest()


def _exe_fingerprint(exe):
    """引擎二进制指纹：路径 + 大小 + mtime；引擎升级后缓存自动失效。"""
    key = os.path.abspath(exe)
    try:
        st = os.stat(key)
    except OSError:
        return key
    sig = (st.st_size, st.st_mtime_ns)
    hit = _EXE_FP_CACHE.get(key)
    if hit and hit[0] == sig:
        return hit[1]
    h = hashlib.sha256()
    h.update(key.encode("utf-8", "surrogatepass"))
    h.update(str(st.st_size).encode("ascii"))
    h.update(str(st.st_mtime_ns).encode("ascii"))
    fp = h.hexdigest()
    _EXE_FP_CACHE[key] = (sig, fp)
    return fp


def _cache_key(engine, src, ext, extra_args, exe):
    h = hashlib.sha256()
    h.update(engine.encode("ascii"))
    h.update(b"\0")
    h.update((ext or "").encode("ascii", "replace"))
    h.update(b"\0")
    h.update(repr(extra_args or []).encode("utf-8", "replace"))
    h.update(b"\0")
    h.update(_exe_fingerprint(exe).encode("ascii"))
    h.update(b"\0")
    h.update(_file_fingerprint(src).encode("ascii"))
    return h.hexdigest()


def _cache_get(key):
    if not _CACHE_DIR:
        return None
    p = os.path.join(_CACHE_DIR, key + ".json.gz")
    try:
        with gzip.open(p, "rt", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not isinstance(data.get("text"), str):
            raise ValueError("bad cache payload")
        try:
            os.utime(p, None)
        except OSError:
            pass
        data["cache_hit"] = True
        return data
    except FileNotFoundError:
        return None
    except Exception:
        try:
            os.remove(p)
        except OSError:
            pass
        return None


def _cache_evict_locked(keep=None):
    d = _CACHE_DIR
    if not d or not os.path.isdir(d):
        return
    items = []
    total = 0
    try:
        for fn in os.listdir(d):
            if not fn.endswith(".json.gz"):
                continue
            fp = os.path.join(d, fn)
            try:
                st = os.stat(fp)
            except OSError:
                continue
            total += st.st_size
            items.append((st.st_mtime, st.st_size, fp))
    except OSError:
        return
    if total <= _CACHE_MAX_BYTES:
        return
    items.sort(key=lambda x: x[0])
    for _mt, size, fp in items:
        if total <= _CACHE_MAX_BYTES:
            break
        if keep and os.path.abspath(fp) == os.path.abspath(keep):
            continue
        try:
            os.remove(fp)
            total -= size
        except OSError:
            pass


def _cache_put(key, result):
    if not _CACHE_DIR:
        return
    text = result.get("text") or ""
    if not text or len(text) > _CACHE_MAX_TEXT_CHARS:
        return
    try:
        payload = json.dumps({
            "text": text,
            "truncated": bool(result.get("truncated")),
            "log": (result.get("log") or "")[:1000],
        }, ensure_ascii=False).encode("utf-8")
        comp = gzip.compress(payload, compresslevel=6)
        if len(comp) > _CACHE_ITEM_MAX_COMPRESSED_BYTES:
            return
        os.makedirs(_CACHE_DIR, exist_ok=True)
        p = os.path.join(_CACHE_DIR, key + ".json.gz")
        tmp = p + ".tmp-" + uuid.uuid4().hex[:8]
        with _CACHE_LOCK:
            with open(tmp, "wb") as f:
                f.write(comp)
            os.replace(tmp, p)
            _cache_evict_locked(keep=p)
    except OSError:
        try:
            if 'tmp' in locals() and os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# 错误、解码与进程执行
# ---------------------------------------------------------------------------
def _friendly_error(engine, text, ext):
    raw = text or ""
    low = raw.lower()
    # 只匹配明确的 DRM/授权短语，避免把普通 "license" 字样误判成 DRM。
    if re.search(r"(?:\bdrm\b|drmsealed|drmprotected|encrypted|encryption|passphrase|"
                 r"protected by drm|copyright protection|license key)", low):
        return "这本书带有 DRM 加密或授权保护，星流书阁不破解商业 DRM；请导入无 DRM 的版本"
    if any(k in low for k in ("no text layer", "no extractable text", "scanned")):
        return "这个文件没有可提取的文字层（多为扫描图片版），目前只能读取文字版"
    if any(k in low for k in ("timeout", "timed out")):
        return "转换超时：文件可能过大或结构异常"
    if any(k in low for k in ("unsupported or corrupted", "invalidformat", "invalid format",
                              "missing itolitls header", "file too short", "unexpected eof")):
        return "文件结构损坏，或属于该格式的加密/特殊变体，暂时无法解析"
    if "empty lit text" in low or "no readable" in low:
        return "没有提取到可读正文（文件可能已损坏或为特殊变体）"
    return "内置 %s 引擎无法解析这个 .%s 文件" % (_ENGINE_META.get(engine, {}).get("label", engine), (ext or "?").upper())


def _decode_engine_output(raw):
    """引擎输出默认 UTF-8；少数老书可能输出本地编码，尽量不丢字。"""
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    for enc in ("gb18030", "big5", "cp1252", "utf-16-le"):
        try:
            s = raw.decode(enc)
            if "\ufffd" not in s[:4000]:
                return s
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


def _read_capped_text(path, limit=128 * 1024):
    try:
        with open(path, "rb") as f:
            raw = f.read(limit)
    except OSError:
        return ""
    return _decode_engine_output(raw)


def _rmtree_quiet(path, attempts=6):
    """Windows 上刚结束的进程可能短暂持有临时文件；重试后再放弃，不把清理失败抛给用户。"""
    for i in range(attempts):
        try:
            shutil.rmtree(path)
            return
        except FileNotFoundError:
            return
        except OSError:
            if i + 1 < attempts:
                time.sleep(0.08 * (i + 1))
    shutil.rmtree(path, ignore_errors=True)


def _terminate_process(proc):
    """超时终止；Windows 优先 taskkill /T 结束整棵进程树，再兜底 kill。"""
    if proc is None:
        return
    if sys.platform.startswith("win"):
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            pass
    try:
        proc.wait(timeout=2)
        return
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass
    try:
        proc.wait(timeout=5)
    except Exception:
        pass


def _run_engine(cmd, cwd, timeout):
    """运行引擎并把 stdout/stderr 落临时日志，避免管道阻塞与大日志占内存。"""
    stdout_path = os.path.join(cwd, "engine_stdout.log")
    stderr_path = os.path.join(cwd, "engine_stderr.log")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0
    proc = None
    timed_out = False
    try:
        with open(stdout_path, "wb") as of, open(stderr_path, "wb") as ef:
            proc = subprocess.Popen(
                cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=of, stderr=ef,
                creationflags=creationflags,
            )
            try:
                proc.wait(timeout=max(5, int(timeout)))
            except subprocess.TimeoutExpired:
                timed_out = True
                _terminate_process(proc)
    except OSError as e:
        raise EngineError("无法启动随包引擎：%s" % str(e)[:100])
    out_text = _read_capped_text(stdout_path)
    err_text = _read_capped_text(stderr_path)
    return proc.returncode if proc is not None else -1, (out_text + "\n" + err_text).strip(), timed_out


def convert_to_text(engine, src, ext, timeout=DEFAULT_TIMEOUT, extra_args=None, use_cache=True):
    """调用随包引擎把 src 转为纯文本；失败抛 EngineError。"""
    meta = _ENGINE_META.get(engine)
    if not meta:
        raise EngineError("未知的转换引擎")
    exe = engine_path(engine)
    if not exe:
        raise EngineError("随包 %s 引擎缺失：请确认使用的是完整绿色包（vendor/%s 目录不能删）" % (meta["label"], meta["dir"]))
    try:
        st = os.stat(src)
    except OSError as e:
        raise EngineError("读取文件失败：%s" % str(e)[:80])
    if st.st_size <= 0:
        raise EngineError("文件是空的")
    if st.st_size > MAX_INPUT_BYTES:
        raise EngineError("文件超过 512MB 上限，暂不处理，避免内存被拖垮")

    key = ""
    if use_cache and _CACHE_DIR:
        try:
            key = _cache_key(engine, src, ext, extra_args, exe)
            cached = _cache_get(key)
            if cached is not None:
                return cached
        except Exception:
            key = ""

    td = tempfile.mkdtemp(prefix="shuge_engine_")
    try:
        out = os.path.join(td, "out.txt")
        if engine == "ebook-rs":
            cmd = [exe, "convert", os.path.abspath(src), out]
        else:
            cmd = [exe, os.path.abspath(src), out]
        if extra_args:
            cmd.extend([str(x) for x in extra_args])
        rc, merged, timed_out = _run_engine(cmd, td, timeout)
        if timed_out:
            raise EngineError("转换超时：文件可能过大或结构异常")
        if rc != 0 or not os.path.isfile(out) or os.path.getsize(out) <= 0:
            raise EngineError(_friendly_error(engine, merged, ext))
        size = os.path.getsize(out)
        if size > MAX_OUTPUT_BYTES:
            with open(out, "rb") as f:
                raw = f.read(MAX_OUTPUT_BYTES)
            truncated = True
        else:
            with open(out, "rb") as f:
                raw = f.read()
            truncated = False
        text = _decode_engine_output(raw)
        result = {"text": text, "truncated": truncated, "log": merged[:1000]}
        if key:
            _cache_put(key, result)
        return result
    finally:
        _rmtree_quiet(td)


def _find_forward(f, total, needle, chunk_size=4 * 1024 * 1024):
    """分块向后查找 needle，返回绝对偏移；找不到返回 -1。"""
    overlap = max(0, len(needle) - 1)
    offset = 0
    tail = b""
    while offset < total:
        chunk = f.read(min(chunk_size, total - offset))
        if not chunk:
            break
        buf = tail + chunk
        idx = buf.find(needle)
        if idx >= 0:
            return offset - len(tail) + idx
        offset += len(chunk)
        tail = buf[-overlap:] if overlap else b""
    return -1


def _find_backward(f, total, needle, chunk_size=4 * 1024 * 1024):
    """分块向前查找最后一次出现的 needle，返回绝对偏移；找不到返回 -1。"""
    overlap = max(0, len(needle) - 1)
    end = total
    tail = b""
    while end > 0:
        start = max(0, end - chunk_size)
        f.seek(start)
        chunk = f.read(end - start)
        buf = chunk + tail
        idx = buf.rfind(needle)
        if idx >= 0:
            return start + idx
        end = start
        tail = chunk[-overlap:] if overlap else b""
    return -1


def extract_azw4_pdf(src):
    """AZW4 是 Kindle 的 PDF 打印副本：流式切出内嵌 PDF，返回临时文件路径与临时目录。

    调用方负责删除返回的临时目录。找不到有效 PDF 时抛 EngineError。
    不把整个 AZW4 读入内存，避免 512MB 文件造成内存峰值。
    """
    td = ""
    try:
        st = os.stat(src)
        if st.st_size > MAX_INPUT_BYTES:
            raise EngineError("文件超过 512MB 上限，暂不处理")
        if st.st_size <= 0:
            raise EngineError("文件是空的")
        with open(src, "rb") as f:
            start = _find_forward(f, st.st_size, b"%PDF-")
            if start < 0:
                raise EngineError("这个 AZW4 里没有找到 PDF 数据，可能是特殊变体或已损坏")
            end = _find_backward(f, st.st_size, b"%%EOF")
            if end < 0 or end + 5 <= start:
                raise EngineError("AZW4 内嵌的 PDF 不完整，无法提取")
            td = tempfile.mkdtemp(prefix="shuge_azw4_")
            pdf_path = os.path.join(td, "azw4_inner.pdf")
            f.seek(start)
            remaining = end + 5 - start
            with open(pdf_path, "wb") as of:
                while remaining > 0:
                    chunk = f.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    of.write(chunk)
                    remaining -= len(chunk)
            if remaining != 0:
                raise EngineError("AZW4 内嵌的 PDF 不完整，无法提取")
            return pdf_path, td
    except EngineError:
        if td:
            _rmtree_quiet(td)
        raise
    except OSError:
        if td:
            _rmtree_quiet(td)
        raise
