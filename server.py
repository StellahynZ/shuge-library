#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
星流书阁 · 本地小说书库（Xingliu Shuge）
零依赖本地服务：索引/阅读本地 epub / txt / pdf / 漫画 / mobi / azw3 / fb2 / docx / rtf / html / umd 等多种格式与压缩包，提供书架、阅读器与管理界面。
运行：python server.py   （Windows 下双击「启动星流书阁.bat」即可）
"""
import os
import io
import sys
import re
import json
import time
import sqlite3
import math
import fnmatch
import tempfile
import threading
import zipfile
import tarfile
import gzip
import bz2
import lzma
import hashlib
import base64
import subprocess
import webbrowser
import posixpath
import shutil
import html as htmlmod
import urllib.parse
import mimetypes
import secrets
import socket
import ipaddress
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html.parser import HTMLParser
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if _BASE_DIR not in sys.path:
    sys.path.insert(0, _BASE_DIR)

import shuge_ops as OPS
import shuge_auth as AUTH
import shuge_fts as FTS
import shuge_ext as EXT
import shuge_formats as FORMATS
import shuge_engines as ENGINES
import shuge_qr as QR
import shuge_offline as OFF
import shuge_errors as ERR
import shuge_safety as SAFE
import shuge_archive as ARCHIVE
import shuge_extapi as EXTAPI
import shuge_stella as STELLA
import shuge_iteration as ITERATION
import shuge_purify as PURIFY
from shuge_epub_render import (
    DATA_BITMAP_RE as _DATA_BITMAP_RE,
    EPUB_CSS_MAX_BYTES as _EPUB_CSS_MAX_BYTES,
    _CSS_COMMENT_RE, _CSS_IMPORT_RE,
    Sanitizer as _Sanitizer,
    TextLRU as _TextLRU,
    build_epub_body_open as _build_epub_body_open,
    decode_css_bytes as _decode_css_bytes,
    html_tag_attrs as _html_tag_attrs,
    is_blocked_resource as _is_blocked_resource,
    rewrite_css_urls as _rewrite_css_urls,
    scope_epub_css as _scope_epub_css,
)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

APP = "shuge"
VERSION = "V2.5.20270101.29"
BASE = os.path.dirname(os.path.abspath(__file__))


def _cli(name, default=""):
    """读取 --name 值形式的命令行参数。"""
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--" + name and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith("--" + name + "="):
            return a.split("=", 1)[1]
    return default


HOST_ARG = _cli("host", os.environ.get("SHUGE_HOST", "")).strip()
_data_arg = _cli("data-dir", os.environ.get("SHUGE_DATA_DIR", "")).strip()
DATA_DIR = os.path.abspath(_data_arg) if _data_arg else os.path.join(BASE, "data")
ENGINES.set_cache_dir(os.path.join(DATA_DIR, "cache", "engines"))  # 可重建的引擎解析缓存；不进备份
COVERS_DIR = os.path.join(DATA_DIR, "covers")
DB_PATH = os.path.join(DATA_DIR, "library.db")
FTS_DB_PATH = os.path.join(DATA_DIR, "fulltext.db")
LOGS_DIR = os.path.join(DATA_DIR, "logs")
LOG_PATH = os.path.join(LOGS_DIR, "shuge.log")
RUNTIME_PATH = os.path.join(DATA_DIR, "runtime.json")
WEB_DIR = os.path.join(BASE, "web")
_cfg_arg = _cli("config", os.environ.get("SHUGE_CONFIG", "")).strip()
CONFIG_PATH = os.path.abspath(_cfg_arg) if _cfg_arg else os.path.join(BASE, "config.json")
DEFAULT_LIB = ""  # 书库目录由用户在首次启动向导里自行选择
EXTRACTED_DIRNAME = "_已解压"
UPLOAD_DIRNAME = "_上传"
QUARANTINE_DIRNAME = "_书阁回收站"
CONVERT_DIRNAME = "_已转换"
BACKUP_DIR = os.path.join(DATA_DIR, "backups")
FULL_BACKUP_DIR = os.path.join(BACKUP_DIR, "full")
EPUB_BACKUP_DIR = os.path.join(BACKUP_DIR, "epub")
TXT_BACKUP_DIR = os.path.join(BACKUP_DIR, "txt")
RULES_DIR = os.path.join(DATA_DIR, "rules")
PASSWORD_DICT_PATH = os.path.join(DATA_DIR, "password_dict.txt")
EXPORT_TEMPLATES_PATH = os.path.join(DATA_DIR, "export_templates.json")
PIPELINE_DIR = os.path.join(DATA_DIR, "pipeline")
# 本机豆包（自动化）控制接口：专用本地令牌 + 可撤销批次（详见 SECURITY.md「本机豆包控制接口」）
ASSISTANT_TOKEN_PATH = os.path.join(DATA_DIR, "assistant_token")
ASSISTANT_UNDO_PATH = os.path.join(DATA_DIR, "assistant_undo.json")
ASSISTANT_LOCK = threading.Lock()
ASSISTANT_MAX_BATCH = 200          # 单批写操作条目上限
ASSISTANT_MAX_BODY = 16 * 1024     # 自动化请求体上限 16KB
ASSISTANT_RATE_WINDOW = 60         # 限流窗口（秒）
ASSISTANT_RATE_LIMIT = 240         # 窗口内最大请求数（读取+CLI 正常使用留足余量）
_ASSISTANT_RATE_HITS = []          # 最近请求时间戳（内存滑动窗口）
_ASSISTANT_TOKEN_CACHE = None
_AI_WRITE_OPS = ["tag", "untag", "status-set", "shelf-add", "shelf-remove",
                 "bookmark-add", "note-add", "shelf-create", "undo"]
AI_TAG_MAX = 24
AI_TAGS_PER_BOOK = 30

# 书籍格式：EPUB/PDF + 所有文本文档类（txt/md/fb2/html/docx/odt/rtf/umd/mobi/azw3/…）+ 漫画（cbz/cbr/cb7/cbt）
# 第5波：EPUB 容器变体（ibooks/oebzip）、复合扩展名 .fb2.zip 一并纳入书籍格式。
BOOK_EXTS = ({"epub", "pdf"} | set(FORMATS.TEXT_EXTS) | set(FORMATS.COMIC_EXTS)
             | set(FORMATS.EPUB_CONTAINER_EXTS) | set(FORMATS.COMPOSITE_BOOK_EXTS.values()))
# 压缩包（含 tar/gz/bz2/xz 等标准库可直接解的类型）
ARCHIVE_EXTS = {"zip", "rar", "7z", "tar", "tgz", "tbz", "tbz2", "txz", "gz", "bz2", "xz"}
TEXT_READ_EXTS = {"txt"} | set(FORMATS.NATIVE_TEXT_EXTS) | set(FORMATS.COMPOSITE_BOOK_EXTS.values())
COMIC_EXTS = set(FORMATS.COMIC_EXTS)
FTS_EXTS = ("epub",) + tuple(sorted(FORMATS.NATIVE_TEXT_EXTS))
# 目录名黑名单：扫描 / 列表时忽略（回收站 / 内部目录由专门逻辑处理）
HIDDEN_LIB_DIRS = {EXTRACTED_DIRNAME, QUARANTINE_DIRNAME, UPLOAD_DIRNAME, CONVERT_DIRNAME, "_已合并", "_已拆分"}

# ---------- Calibre 只读导入 / 迁移（纯本地、只读源库、可撤销） ----------
CALIBRE_IMPORT_DIR = "_Calibre导入"
CALIBRE_UNDO_PATH = os.path.join(DATA_DIR, "calibre_imports.json")
CALIBRE_MAX_BOOKS = 500                # 单批最多导入书数
CALIBRE_MAX_BATCH_BYTES = 2 * 1024 * 1024 * 1024   # 单批总字节上限
CALIBRE_MAX_FILE_BYTES = 600 * 1024 * 1024         # 单文件上限
CALIBRE_MAX_COVER_BYTES = 20 * 1024 * 1024         # 单封面上限
CALIBRE_KEEP_BATCHES = 20              # 本地保留的可撤销批次数

# ---------- 批量元数据编辑（书架显示信息，可撤销） ----------
META_UNDO_PATH = os.path.join(DATA_DIR, "meta_edit_batches.json")
META_KEEP_BATCHES = 20                # 本地保留的可撤销批次数
META_BATCH_MAX = 500                  # 单批最多修改书数
META_TEXT_LIMITS = {"author": 100, "series": 120, "publisher": 120}
META_TAGS_MAX = 30
META_TAG_LEN = 40
META_ID_RE = re.compile(r"^[0-9a-fA-F]{6,16}$")
CALIBRE_FORMAT_RANK = {"epub": 0, "kepub": 0, "azw3": 1, "azw8": 1, "kf8": 1, "azw": 1, "mobi": 2, "mobi8": 2,
                       "pdf": 3, "txt": 4, "fb2": 5, "docx": 6, "rtf": 7, "html": 8, "htm": 8, "xhtml": 8, "umd": 9, "lrs": 9}
# 封面魔数（用于拒绝 HTML/脚本伪装的图片）
_COVER_MAGIC = ((b"\xff\xd8\xff", "jpg"), (b"\x89PNG\r\n\x1a\n", "png"),
                (b"GIF87a", "gif"), (b"GIF89a", "gif"),
                (b"RIFF", "webp"), (b"\x00\x00\x00", "bmp"))


CSRF_LOCAL = secrets.token_urlsafe(24)
# 桌面壳老板键隐藏状态（仅本机 POST 设置，/api/health 只读回传，页面据此暂停/恢复朗读）
BOSS_STATE = {"hidden": False, "ts": 0.0}
FIRST_RUN_LOCK = threading.Lock()
START_TIME = time.time()
# 局域网扫码接入：一次性短时 token（仅内存；重启即失效），5 分钟有效期
PAIR_TTL = 300
PAIR_TOKENS = {}
PAIR_LOCK = threading.Lock()
PAIR_GUEST_NAME = "扫码访客"

# 模块注入（供 shuge_auth / shuge_fts / shuge_ext 使用）
_SELF_MOD = sys.modules[__name__]
AUTH.CORE = _SELF_MOD
FTS.CORE = _SELF_MOD
EXT.CORE = _SELF_MOD
OFF.CORE = _SELF_MOD
EXTAPI.CORE = _SELF_MOD
ITERATION.core_init(_SELF_MOD)


def _safe_int(v, default=0, lo=None, hi=None):
    """把任意用户输入安全转成 int；非法 / 非有限数 / 超出范围返回默认值或夹紧，绝不抛异常。"""
    try:
        if isinstance(v, bool):
            n = int(v)
        elif isinstance(v, int):
            n = v
        elif isinstance(v, float):
            if not math.isfinite(v):
                return default
            n = int(v)
        else:
            s = str(v).strip()
            if not s:
                return default
            n = int(s)
    except Exception:
        return default
    if lo is not None and n < lo:
        return default if lo > 0 else lo
    if hi is not None and n > hi:
        return default if hi < 0 else hi
    return n


class _JsonLimitError(ValueError):
    pass


def _check_json_limits(root, max_depth=120, max_nodes=50000):
    """迭代校验 JSON 深度/节点数，防止深嵌套递归爆栈与超大结构耗尽资源。"""
    stack = [(root, 0)]
    nodes = 0
    while stack:
        v, d = stack.pop()
        nodes += 1
        if nodes > max_nodes or d > max_depth:
            raise _JsonLimitError()
        if isinstance(v, dict):
            for k, val in v.items():
                if not isinstance(k, str):
                    raise _JsonLimitError()
                stack.append((val, d + 1))
        elif isinstance(v, (list, tuple)):
            for val in v:
                stack.append((val, d + 1))


def _sanitize_json_value(v):
    """递归修复 JSON 中的孤立 UTF-16 代理项（如 "\\ud800"），避免写入 SQLite / 响应编码时抛 UnicodeEncodeError。"""
    if isinstance(v, str):
        try:
            v.encode("utf-8")
            return v
        except UnicodeEncodeError:
            return v.encode("utf-8", "replace").decode("utf-8")
    if isinstance(v, list):
        return [_sanitize_json_value(x) for x in v]
    if isinstance(v, dict):
        return {_sanitize_json_value(k): _sanitize_json_value(val) for k, val in v.items()}
    return v


def _safe_float(v, default=0.0, lo=None, hi=None):
    try:
        f = float(v)
    except Exception:
        return default
    if not math.isfinite(f):
        return default
    if lo is not None and f < lo:
        f = lo
    if hi is not None and f > hi:
        f = hi
    return f


def clean_reader_settings(s):
    """只保留阅读器已知设置并夹紧到合理范围，保证入库 JSON 永远合法且不会撑爆/破坏界面。"""
    if not isinstance(s, dict):
        return {}
    out = {}
    if "fs" in s:
        out["fs"] = _safe_int(s.get("fs"), 20, 14, 32)
    if "lh" in s:
        out["lh"] = round(_safe_float(s.get("lh"), 1.9, 1.2, 3.0), 2)
    if "w" in s:
        out["w"] = _safe_int(s.get("w"), 720, 480, 1400)
    if "th" in s:
        th = str(s.get("th") or "").strip()[:20]
        if th:
            out["th"] = th
    if "ff" in s:
        ff = str(s.get("ff") or "").strip()[:12]
        if ff in ("serif", "sans", "kai"):
            out["ff"] = ff
    if "dp" in s:
        out["dp"] = bool(s.get("dp"))
    if "goal" in s:
        out["goal"] = _safe_int(s.get("goal"), 30, 1, 1440)
    return out


def load_reader_settings(conn, uid):
    try:
        r = conn.execute("SELECT json FROM reader_settings WHERE user_id=?", (uid,)).fetchone()
        raw = json.loads(r["json"]) if r and r["json"] else {}
    except Exception:
        raw = {}
    return clean_reader_settings(raw)


def log(msg):
    try:
        msg = SAFE.strip_abs_paths(msg)
        os.makedirs(LOGS_DIR, exist_ok=True)
        try:
            if os.path.isfile(LOG_PATH) and os.path.getsize(LOG_PATH) > 2 * 1024 * 1024:
                os.replace(LOG_PATH, LOG_PATH + ".1")
        except OSError:
            pass
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), str(msg)[:2000]))
    except Exception:
        pass


# --------------------------------------------------------------------------
# 配置
# --------------------------------------------------------------------------
def load_config():
    cfg = {"library_dir": "", "port": 8765, "share_mode": False, "fulltext": True, "auto_backup_daily": False, "export_template": "classic", "host": "", "assistant_enabled": False, "prefs": {}}
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg.update(data)
                if not isinstance(cfg.get("prefs"), dict):
                    cfg["prefs"] = {}
        except Exception:
            pass
    # 命令行 / 环境变量覆盖
    lib_arg = _cli("library", os.environ.get("SHUGE_LIBRARY", "")).strip()
    if lib_arg:
        cfg["library_dir"] = lib_arg
    port_arg = _cli("port", os.environ.get("SHUGE_PORT", "")).strip()
    if port_arg:
        try:
            cfg["port"] = int(port_arg)
            cfg["_port_explicit"] = True
        except Exception:
            cfg["_port_explicit"] = False
    else:
        cfg["_port_explicit"] = False
    if not os.path.isdir(cfg.get("library_dir") or ""):
        cfg["library_dir"] = ""
    return cfg


def save_config():
    try:
        # 保留已有 config.json 里的非敏感字段，避免覆盖
        prev = {}
        if os.path.isfile(CONFIG_PATH):
            try:
                with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                    prev = json.load(f)
                if not isinstance(prev, dict):
                    prev = {}
            except Exception:
                prev = {}
        out = {
            "library_dir": LIB_DIR,
            "port": CFG.get("port", 8765),
            "share_mode": bool(CFG.get("share_mode")),
            "fulltext": bool(CFG.get("fulltext", True)),
            "auto_backup_daily": bool(CFG.get("auto_backup_daily", False)),
            "export_template": str(CFG.get("export_template") or "classic"),
            "assistant_enabled": bool(CFG.get("assistant_enabled", False)),
            "prefs": CFG.get("prefs", {}) if isinstance(CFG.get("prefs"), dict) else {},
        }
        if CFG.get("host"):
            out["host"] = CFG.get("host")
        for k in ("auto_backup_daily",):
            if k in prev and k not in out:
                out[k] = prev[k]
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log("save_config failed: %s" % e)


CFG = load_config()
LIB_DIR = CFG.get("library_dir") or ""


def share_mode():
    """是否处于局域网共享（需登录）模式：配置开启，或显式绑定了非回环地址。注意：仅允许同一局域网/私网访问，不提供任何公网互联。"""
    if CFG.get("share_mode"):
        return True
    if HOST_ARG and HOST_ARG not in ("127.0.0.1", "localhost", "::1"):
        return True
    return False


# --------------------------------------------------------------------------
# 设置中心 · prefs（阅读 / 书架 / 书库 / 网络）白名单 + 类型/范围校验
# --------------------------------------------------------------------------
FEATURE_KEYS = (
    "stats", "notes", "authors", "series", "archives", "organize", "continueCard",
    "homeStats", "batch", "upload", "commandPalette", "tts", "annotations",
    "bookmarks", "wallpaper", "reflow", "summary",
    # 设置中心“功能开关”前端键（与 SC.FEATURES 对齐；默认全开）
    "reader_tts", "reader_annot", "reader_bookmark", "reader_search", "reader_wallpaper",
    "reader_reflow", "sidebar_stats", "sidebar_notes", "sidebar_authors", "sidebar_series",
    "sidebar_archives", "organizer", "batch", "upload", "continue_card", "lan_share",
    "assistant", "auto_backup", "quick_cmd",
)
PREFS_GROUPS = ("reading", "shelf", "library", "network", "features")
PREFS_SCHEMA = {
    "reading": {
        "font": ("enum", ["song", "hei", "kai", "system"], "song"),
        "fontSize": ("int", 14, 36, 20),
        "lineHeight": ("float", 1.2, 2.4, 1.9),
        "paraSpacing": ("float", 0.0, 2.5, 0.5),
        "indent": ("enum", [0, 1, 2], 2),
        "pageWidth": ("int", 560, 1200, 720),
        "pageMargin": ("int", 8, 64, 24),
        "justify": ("bool", True),
        "dualPage": ("bool", False),
        "bgColor": ("color", "#f3ede0"),
        "wallpaperDim": ("int", 0, 80, 30),
        "wallpaperBlur": ("int", 0, 12, 4),
        "autoHideToolbar": ("bool", False),
        "autoMarkReading": ("bool", True),
        "autoMarkRead": ("bool", False),
        "edgeFlipSensitivity": ("enum", ["low", "mid", "high"], "mid"),
        "perBookOverride": ("bool", False),
    },
    "shelf": {
        "layout": ("enum", ["grid", "list", "shelf3d"], "grid"),
        "cardSize": ("float", 0.8, 1.4, 1.0),
        "density": ("enum", ["compact", "normal", "loose"], "normal"),
        "pageSize": ("enum", [60, 100, 200], 100),
        "defaultSort": ("enum", ["recent", "title", "author", "progress"], "recent"),
        "defaultView": ("enum", ["shelf", "reading", "all", "fav"], "shelf"),
        "rememberPosition": ("bool", True),
        "showContinue": ("bool", True),
        "showAuthor": ("bool", True),
        "showSeries": ("bool", True),
        "showProgress": ("bool", True),
        "showTags": ("bool", True),
        "uiScale": ("int", 90, 120, 100),
        "theme": ("enum", ["light", "dark", "system"], "system"),
        "reduceMotion": ("bool", False),
    },
    "library": {
        "autoScanOnStart": ("bool", True),
        "autoUnpack": ("bool", True),
        "autoAuthorFromFilename": ("bool", True),
        "autoPlaceholderCover": ("bool", True),
        "backupTiming": ("enum", ["never", "before_scan", "daily", "close"], "before_scan"),
        "backupKeep": ("int", 1, 30, 7),
        "ftsEnabled": ("bool", True),
    },
    "network": {
        "port": ("int_or_zero", 1024, 65535, 0),
        "assistantEnabled": ("bool", False),
    },
    "features": {k: ("bool", True) for k in FEATURE_KEYS},
}


def _prefs_defaults():
    return {g: {k: spec[-1] for k, spec in fields.items()} for g, fields in PREFS_SCHEMA.items()}


def _coerce_pref(spec, v):
    kind = spec[0]
    if kind == "bool":
        if not isinstance(v, bool):
            raise ValueError("需要 true/false")
        return v
    if kind in ("int", "int_or_zero"):
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError("需要整数")
        lo, hi, dfl = spec[1], spec[2], spec[3]
        if kind == "int_or_zero":
            if v != 0 and not (lo <= v <= hi):
                raise ValueError("端口需为 0 或 %d–%d" % (lo, hi))
        elif not (lo <= v <= hi):
            raise ValueError("超出范围 %d–%d" % (lo, hi))
        return v
    if kind == "float":
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
            raise ValueError("需要数字")
        lo, hi = spec[1], spec[2]
        return round(min(hi, max(lo, float(v))), 3)
    if kind == "enum":
        vals, dfl = spec[1], spec[2]
        if v not in vals:
            raise ValueError("取值不在允许范围")
        return v
    if kind == "color":
        if not isinstance(v, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            raise ValueError("颜色需为 #rrggbb")
        return v.lower()
    return spec[-1]


def _validate_prefs(patch, partial=True):
    """校验 prefs 片段。返回 (clean, errors)；未知字段忽略，类型/枚举非法进 errors，数值越界夹紧。"""
    clean = {}
    errors = []
    if not isinstance(patch, dict):
        return {}, ["设置内容必须是对象"]
    for group, fields in PREFS_SCHEMA.items():
        raw = patch.get(group)
        if raw is None:
            continue
        if not isinstance(raw, dict):
            errors.append("%s 设置必须是对象" % group)
            continue
        out = {}
        for key, spec in fields.items():
            if key not in raw:
                continue
            try:
                out[key] = _coerce_pref(spec, raw[key])
            except ValueError as e:
                errors.append("%s.%s：%s" % (group, key, e))
        # 组内未知字段忽略，不报错
        clean[group] = out
    if not partial:
        # 全量校验：缺的组补默认值，已有组保留校验后的值
        merged = _prefs_defaults()
        for g, vals in clean.items():
            merged[g].update(vals)
        clean = merged
    return clean, errors


def _prefs_load():
    defaults = _prefs_defaults()
    stored = CFG.get("prefs") if isinstance(CFG.get("prefs"), dict) else {}
    clean, _err = _validate_prefs(stored, partial=True)
    for g, vals in clean.items():
        defaults[g].update(vals)
    return defaults


def _prefs_load_db(conn, uid):
    """按 uid 读取本书库设置（阅读/书架/功能偏好按账号隔离；网络/书库开关回写全局 CFG）。"""
    defaults = _prefs_defaults()
    try:
        r = conn.execute("SELECT json FROM user_prefs WHERE user_id=?", (uid,)).fetchone()
        stored = json.loads(r["json"]) if r and r["json"] else {}
    except Exception:
        stored = {}
    clean, _err = _validate_prefs(stored, partial=True)
    for g, vals in clean.items():
        defaults[g].update(vals)
    return defaults


def _prefs_save_db(conn, uid, prefs):
    conn.execute("INSERT OR REPLACE INTO user_prefs (user_id, json, updated) VALUES (?,?,?)",
                 (uid, json.dumps(prefs, ensure_ascii=False), time.time()))
    _prefs_apply_to_cfg(prefs)


def _prefs_apply_to_cfg(prefs):
    """prefs 与现有 config 键同步（主题/书架等仅存 prefs；开关/端口回写 CFG，端口重启生效）。"""
    try:
        net = prefs.get("network", {})
        lib = prefs.get("library", {})
        if "assistantEnabled" in net:
            CFG["assistant_enabled"] = bool(net["assistantEnabled"])
        if "ftsEnabled" in lib:
            CFG["fulltext"] = bool(lib["ftsEnabled"])
        if "port" in net and isinstance(net["port"], int) and net["port"] != 0:
            CFG["port"] = int(net["port"])
    except Exception:
        pass


def _prefs_save(prefs):
    CFG["prefs"] = prefs
    _prefs_apply_to_cfg(prefs)
    save_config()


# ---------------- 本机豆包自动化控制（/api/assistant/*） ----------------
def _assistant_enabled():
    return bool(CFG.get("assistant_enabled", False))


def _assistant_token():
    """读取专用本地自动化令牌；首次自动生成 32+ 字节随机令牌，文件权限 600。令牌只在内存/文件中存在，绝不写日志与响应（除本机设置页显式 reveal）。"""
    global _ASSISTANT_TOKEN_CACHE
    if _ASSISTANT_TOKEN_CACHE:
        return _ASSISTANT_TOKEN_CACHE
    tok = ""
    try:
        if os.path.isfile(ASSISTANT_TOKEN_PATH):
            with open(ASSISTANT_TOKEN_PATH, "r", encoding="utf-8") as f:
                tok = f.read().strip()
    except Exception:
        tok = ""
    if not tok:
        tok = secrets.token_urlsafe(32)  # 32 字节熵，URL-safe
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(ASSISTANT_TOKEN_PATH, "w", encoding="utf-8") as f:
                f.write(tok)
            try:
                os.chmod(ASSISTANT_TOKEN_PATH, 0o600)
            except Exception:
                pass
        except Exception as e:
            log("assistant token write failed: %s" % type(e).__name__)
    _ASSISTANT_TOKEN_CACHE = tok
    return tok


def _assistant_reset_token():
    global _ASSISTANT_TOKEN_CACHE
    tok = secrets.token_urlsafe(32)
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = ASSISTANT_TOKEN_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(tok)
        try:
            os.chmod(tmp, 0o600)
        except Exception:
            pass
        os.replace(tmp, ASSISTANT_TOKEN_PATH)
    except Exception as e:
        log("assistant token reset failed: %s" % type(e).__name__)
    _ASSISTANT_TOKEN_CACHE = tok
    return tok


def _assistant_rate_ok():
    """滑动窗口限流：窗口内超过上限返回 False。"""
    now = time.time()
    window = ASSISTANT_RATE_WINDOW
    with ASSISTANT_LOCK:
        hits = [t for t in _ASSISTANT_RATE_HITS if now - t < window]
        if len(hits) >= ASSISTANT_RATE_LIMIT:
            _ASSISTANT_RATE_HITS[:] = hits
            return False
        hits.append(now)
        _ASSISTANT_RATE_HITS[:] = hits
    return True


# KOSync 建号按 IP 限流（防枚举/爆破）：10 分钟窗口内每 IP 最多 10 次
_KOSYNC_CREATE_HITS = {}
_KOSYNC_CREATE_LOCK = threading.Lock()
KOSYNC_CREATE_WINDOW = 600
KOSYNC_CREATE_LIMIT = 10


def _kosync_create_rate_ok(ip):
    now = time.time()
    with _KOSYNC_CREATE_LOCK:
        hits = [t for t in _KOSYNC_CREATE_HITS.get(ip, []) if now - t < KOSYNC_CREATE_WINDOW]
        if len(hits) >= KOSYNC_CREATE_LIMIT:
            _KOSYNC_CREATE_HITS[ip] = hits
            return False
        hits.append(now)
        _KOSYNC_CREATE_HITS[ip] = hits
    return True


def _assistant_load_undo():
    try:
        if os.path.isfile(ASSISTANT_UNDO_PATH):
            with open(ASSISTANT_UNDO_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("ops"), list):
                return data
    except Exception:
        pass
    return None


def _assistant_save_undo(batch):
    try:
        tmp = ASSISTANT_UNDO_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(batch, f, ensure_ascii=False)
        os.replace(tmp, ASSISTANT_UNDO_PATH)
    except Exception as e:
        log("assistant undo snapshot save failed: %s" % type(e).__name__)


def _assistant_clear_undo():
    global _ASSISTANT_TOKEN_CACHE
    try:
        if os.path.isfile(ASSISTANT_UNDO_PATH):
            os.remove(ASSISTANT_UNDO_PATH)
    except Exception:
        pass


_LAN_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


def _ip_is_lan(addr):
    """仅放行本机回环、RFC1918 私网、IPv4 链路本地与 IPv6 ULA/链路本地；公网 IP（含 100.64/10 等）一律拒绝。"""
    try:
        if isinstance(addr, str):
            s = addr.strip()
            if s.startswith("::ffff:"):
                s = s[7:]
            if s.startswith("[") and s.endswith("]"):
                s = s[1:-1]
            addr = ipaddress.ip_address(s)
        return any(addr in net for net in _LAN_NETS)
    except Exception:
        return False


def lib_ready():
    return bool(LIB_DIR) and os.path.isdir(LIB_DIR)


for _d in (COVERS_DIR, LOGS_DIR, BACKUP_DIR, EPUB_BACKUP_DIR, TXT_BACKUP_DIR, FULL_BACKUP_DIR, RULES_DIR):
    try:
        os.makedirs(_d, exist_ok=True)
    except Exception:
        pass


# 压缩/解压引擎：随绿色包分发 7-Zip，不依赖本机预装任何解压软件
TOOLS = {"archive": bool(ARCHIVE.available()), "7z": bool(ARCHIVE.available()),
         "bundled": bool(ARCHIVE.engine_info().get("bundled"))}


# --------------------------------------------------------------------------
# 数据库
# --------------------------------------------------------------------------
DB_LOCK = threading.RLock()
DB_WRITE_LOCK = threading.RLock()   # 写事务串行化：网络盘/FUSE 上避免并发写把 WAL 打坏

_DB_POOL = []
_DB_POOL_LOCK = threading.Lock()
_DB_POOL_MAX = 8

# 列表响应短缓存：列表接口每次都要扫全表并逐行转 dict；并发 HTTP 线程下 CPython GIL 与
# SQLite 逐行取数会形成队头阻塞（实测 1k 书库 10 并发 p95 >1.3s）。用独立只读连接读取
# PRAGMA data_version + 文件 inode 作为版本号，任何其它连接提交写入后自动失效，避免脏读。
_BOOKS_CACHE = {}
_BOOKS_CACHE_MAX = 64
_BOOKS_CACHE_LOCK = threading.Lock()
_BOOKS_CACHE_VERSION = None
_BOOKS_VER_CONN = None
_BOOKS_VER_INO = None
_BOOKS_VER_LOCK = threading.Lock()

# 文件夹选择框防重入：Windows 上 FolderBrowserDialog 若从后台服务进程直接弹出，可能被浏览器挡住；
# 用屏幕外 TopMost owner 抢前台，同时保证同一时间只弹一个框。
_PICK_FOLDER_BUSY = False
_PICK_FOLDER_LOCK = threading.Lock()


def _books_cache_state():
    """返回列表缓存版本键 (db 路径, inode, size, data_version)；失败返回 None（自动跳过缓存）。"""
    global _BOOKS_VER_CONN, _BOOKS_VER_INO
    if not DB_PATH or not os.path.isfile(DB_PATH):
        return None
    with _BOOKS_VER_LOCK:
        try:
            st = os.stat(DB_PATH)
            if _BOOKS_VER_CONN is None or _BOOKS_VER_INO != (DB_PATH, st.st_ino):
                try:
                    if _BOOKS_VER_CONN is not None:
                        _BOOKS_VER_CONN.close()
                except Exception:
                    pass
                c = sqlite3.connect(DB_PATH, timeout=5, check_same_thread=False)
                c.execute("PRAGMA query_only=ON")
                _BOOKS_VER_CONN = c
                _BOOKS_VER_INO = (DB_PATH, st.st_ino)
            dv = _BOOKS_VER_CONN.execute("PRAGMA data_version").fetchone()[0]
            return (DB_PATH, st.st_ino, st.st_size, st.st_mtime_ns, int(dv))
        except Exception:
            try:
                if _BOOKS_VER_CONN is not None:
                    _BOOKS_VER_CONN.close()
            except Exception:
                pass
            _BOOKS_VER_CONN = None
            _BOOKS_VER_INO = None
            return None


def _books_cache_reset():
    """数据库文件被替换/回滚/丢弃连接池时调用：关闭独立版本连接并清空缓存，
    避免旧连接继续持有已删除的 -wal/-shm 句柄导致新写入对其它连接不可见。"""
    global _BOOKS_VER_CONN, _BOOKS_VER_INO, _BOOKS_CACHE_VERSION
    with _BOOKS_VER_LOCK:
        if _BOOKS_VER_CONN is not None:
            try:
                _BOOKS_VER_CONN.close()
            except Exception:
                pass
        _BOOKS_VER_CONN = None
        _BOOKS_VER_INO = None
    with _BOOKS_CACHE_LOCK:
        _BOOKS_CACHE.clear()
        _BOOKS_CACHE_VERSION = None


def _books_cache_get(uid, raw_query, ver):
    if ver is None:
        return None
    global _BOOKS_CACHE_VERSION
    key = (uid, raw_query)
    with _BOOKS_CACHE_LOCK:
        if _BOOKS_CACHE_VERSION != ver:
            _BOOKS_CACHE.clear()
            _BOOKS_CACHE_VERSION = ver
        return _BOOKS_CACHE.get(key)


def _books_cache_put(uid, raw_query, ver, data):
    if ver is None or len(data) > 4 * 1024 * 1024:
        return
    global _BOOKS_CACHE_VERSION
    key = (uid, raw_query)
    with _BOOKS_CACHE_LOCK:
        if _BOOKS_CACHE_VERSION != ver:
            _BOOKS_CACHE.clear()
            _BOOKS_CACHE_VERSION = ver
        _BOOKS_CACHE[key] = data
        while len(_BOOKS_CACHE) > _BOOKS_CACHE_MAX:
            _BOOKS_CACHE.pop(next(iter(_BOOKS_CACHE)), None)
# WAL 在网络盘/FUSE 上依赖 -shm/-wal 共享内存与 mmap，可能不可靠；初始化 WAL 失败时全局回退 DELETE。
_JOURNAL_DELETE = False


def _apply_pragmas(conn):
    """连接级 PRAGMA：busy_timeout 兜底 + 同步级别；journal_mode 失败时回退 DELETE（不依赖共享内存）。"""
    global _JOURNAL_DELETE
    try:
        conn.execute("PRAGMA busy_timeout=15000")
    except Exception:
        pass
    try:
        conn.execute("PRAGMA synchronous=NORMAL")
    except Exception:
        pass
    try:
        # 关闭共享内存映射：FUSE/网络盘上 mmap 并发易触发 IOERR 短读/写
        conn.execute("PRAGMA mmap_size=0")
    except Exception:
        pass
    try:
        # 保持 WAL：只尝试启用，不因一次瞬时失败把全局切到 DELETE。
        # 实测在 FUSE 盘上 DELETE 模式遇 20 并发写会出现大面积 SQLITE_IOERR_SHORT_READ（503），
        # 而把一次瞬时 WAL PRAGMA 失败放大成永久 DELETE 正是 v30 偶发失败根因。
        # 若存储确实不支持 WAL，SQLite 会自动保持原日志模式，不影响读写。
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.OperationalError:
        pass
    except Exception:
        pass


class _NotFound(Exception):
    """写操作目标行不存在（区别于 sqlite 错误，不走重试/丢弃）。"""


def _is_db_ioerr(ex):
    """判断是否为 SQLite 磁盘 I/O / 损坏类错误（网络盘/FUSE 上常见 SQLITE_IOERR / BUSY 扩散）。"""
    if ex is None:
        return False
    if isinstance(ex, (sqlite3.OperationalError, sqlite3.DatabaseError, sqlite3.IntegrityError)):
        msg = str(ex).lower()
        if any(k in msg for k in ("i/o error", "disk i/o", "sqlite_ioerr", "sqlite_ioerr",
                                  "database disk image is malformed", "file is not a database",
                                  "unable to open database file")):
            return True
    return False


class _PooledConn(object):
    """连接池包装：close() 把连接还回池里，而不是每次请求重新打开 SQLite 文件。
    一次只被一个线程借出；归还和借出时都会清理残留事务。
    连接发生 I/O 错误后必须 discard()：坏连接不得再回池复用，避免错误状态扩散到其他访问。"""

    __slots__ = ("_conn", "_pool", "_dead")

    def __init__(self, conn, pool):
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_pool", pool)
        object.__setattr__(self, "_dead", False)

    def discard(self):
        """标记坏连接并物理关闭，不归还池。"""
        c = object.__getattribute__(self, "_conn")
        object.__setattr__(self, "_dead", True)
        object.__setattr__(self, "_conn", None)
        if c is not None:
            try:
                c.close()
            except Exception:
                pass

    def close(self):
        c = object.__getattribute__(self, "_conn")
        if c is None:
            return
        dead = object.__getattribute__(self, "_dead")
        object.__setattr__(self, "_conn", None)
        if dead:
            try:
                c.close()
            except Exception:
                pass
            return
        try:
            if c.in_transaction:
                c.rollback()
        except Exception:
            pass
        pool = object.__getattribute__(self, "_pool")
        with _DB_POOL_LOCK:
            if len(pool) < _DB_POOL_MAX:
                pool.append(c)
                return
        try:
            c.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, et, ev, tb):
        c = object.__getattribute__(self, "_conn")
        try:
            if c is not None:
                if et:
                    c.rollback()
                else:
                    c.commit()
        except Exception:
            pass
        self.close()
        return False

    def __getattr__(self, name):
        c = object.__getattribute__(self, "_conn")
        if c is None:
            raise sqlite3.ProgrammingError("connection already closed")
        return getattr(c, name)

    def __setattr__(self, name, value):
        setattr(object.__getattribute__(self, "_conn"), name, value)


def db():
    conn = None
    with _DB_POOL_LOCK:
        if _DB_POOL:
            conn = _DB_POOL.pop()
    if conn is None:
        conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        _apply_pragmas(conn)
    else:
        try:
            if conn.in_transaction:
                conn.rollback()
        except Exception:
            pass
    return _PooledConn(conn, _DB_POOL)


def _fallback_to_delete():
    """历史名称保留：I/O 错误后清空连接池、丢弃可能持有失效页缓存的连接，但不把日志模式切到 DELETE。
    WAL 仍是并发写唯一可靠模式；误切 DELETE 会放大 FUSE 上的并发 SHORT_READ（见 _apply_pragmas 注释）。"""
    try:
        _books_cache_reset()
    except Exception:
        pass
    with _DB_POOL_LOCK:
        for c in _DB_POOL:
            try:
                c.close()
            except Exception:
                pass
        _DB_POOL.clear()


def db_write_retry(write_fn):
    """写事务执行器：IOERR 时丢弃坏连接 → 回退 DELETE → 在新连接上退避重试（最多 2 次）；
    BUSY/LOCKED 短暂退避后重试；其余 sqlite 错误原样抛出。write_fn(conn) 内部完成 SQL 执行（提交由本函数统一处理）。"""
    last = None
    attempts = 5
    fallback_done = False
    for attempt in range(attempts):
        conn = db()
        try:
            write_fn(conn)
            conn.commit()
            return conn
        except sqlite3.OperationalError as e:
            last = e
            msg = str(e).lower()
            if _is_db_ioerr(e):
                conn.discard()
                if not fallback_done:
                    _fallback_to_delete()
                    fallback_done = True
                if attempt < attempts - 1:
                    time.sleep(0.08 * (attempt + 1))
                    continue
                raise
            if ("locked" in msg or "busy" in msg) and attempt < attempts - 1:
                # 写锁被后台扫描/其他事务占用：归还连接、退避后在新连接上重试，不丢弃连接
                conn.close()
                time.sleep(0.08 * (attempt + 1))
                continue
            conn.discard()
            raise
        except sqlite3.Error as e:
            last = e
            conn.discard()
            raise
        finally:
            conn.close()
    raise last


def _db_execute_retry(conn, sql, params=(), retries=4):
    """写/读操作在 SQLITE_BUSY 上短暂重试；I/O 错误直接抛出让上层丢弃坏连接。"""
    last = None
    for attempt in range(retries + 1):
        try:
            return conn.execute(sql, params)
        except sqlite3.OperationalError as e:
            last = e
            msg = str(e).lower()
            if "busy" in msg and attempt < retries:
                time.sleep(0.05 * (attempt + 1))
                continue
            raise
    raise last


SCHEMA_VERSION = 7


def init_db():
    DB_WRITE_LOCK.acquire()
    conn = db()
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS books (
                id TEXT PRIMARY KEY,
                relpath TEXT UNIQUE NOT NULL,
                name TEXT DEFAULT '',
                ext TEXT DEFAULT '',
                kind TEXT DEFAULT 'book',
                size INTEGER DEFAULT 0,
                mtime REAL DEFAULT 0,
                title TEXT DEFAULT '',
                author TEXT DEFAULT '',
                series TEXT DEFAULT '',
                chapters INTEGER DEFAULT 0,
                wc INTEGER DEFAULT 0,
                has_cover INTEGER DEFAULT 0,
                meta TEXT DEFAULT '{}',
                status TEXT DEFAULT 'unread',
                fav INTEGER DEFAULT 0,
                tags TEXT DEFAULT '[]',
                cur INTEGER DEFAULT 0,
                pct REAL DEFAULT 0,
                last_read REAL DEFAULT 0,
                added REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS bookmarks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id TEXT NOT NULL,
                chapter INTEGER DEFAULT 0,
                pct REAL DEFAULT 0,
                snippet TEXT DEFAULT '',
                created REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT DEFAULT '',
                role TEXT DEFAULT 'user',
                created REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS sessions (
                sid TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created REAL DEFAULT 0,
                expires REAL DEFAULT 0,
                csrf TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS user_book_state (
                user_id INTEGER NOT NULL,
                book_id TEXT NOT NULL,
                status TEXT DEFAULT 'unread',
                fav INTEGER DEFAULT 0,
                tags TEXT DEFAULT '[]',
                cur INTEGER DEFAULT 0,
                pct REAL DEFAULT 0,
                last_read REAL DEFAULT 0,
                rev INTEGER DEFAULT 0,
                PRIMARY KEY (user_id, book_id)
            );
            CREATE TABLE IF NOT EXISTS annotations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER DEFAULT 1,
                book_id TEXT NOT NULL,
                chapter INTEGER DEFAULT 0,
                quote TEXT DEFAULT '',
                prefix TEXT DEFAULT '',
                suffix TEXT DEFAULT '',
                note TEXT DEFAULT '',
                color TEXT DEFAULT 'yellow',
                pct REAL DEFAULT 0,
                anchor INTEGER DEFAULT -1,
                anchor_end INTEGER DEFAULT -1,
                chapter_title TEXT DEFAULT '',
                meta TEXT DEFAULT '',
                created REAL DEFAULT 0,
                updated REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS reader_settings (
                user_id INTEGER PRIMARY KEY,
                json TEXT DEFAULT '{}',
                updated REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS shelves (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER DEFAULT 1,
                name TEXT NOT NULL,
                rules TEXT DEFAULT '{}',
                created REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS shelf_members (
                user_id INTEGER DEFAULT 1,
                shelf_id INTEGER NOT NULL,
                book_id TEXT NOT NULL,
                added REAL DEFAULT 0,
                PRIMARY KEY (user_id, shelf_id, book_id)
            );
            CREATE TABLE IF NOT EXISTS op_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER DEFAULT 1,
                ts REAL DEFAULT 0,
                action TEXT DEFAULT '',
                detail TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS quarantine (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id TEXT DEFAULT '',
                title TEXT DEFAULT '',
                orig_relpath TEXT DEFAULT '',
                new_relpath TEXT DEFAULT '',
                ts REAL DEFAULT 0,
                reason TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS share_links (
                token TEXT PRIMARY KEY,
                book_id TEXT NOT NULL,
                user_id INTEGER DEFAULT 1,
                created REAL DEFAULT 0,
                expires REAL DEFAULT 0,
                revoked INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS book_rules (
                book_id TEXT PRIMARY KEY,
                rule TEXT DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS reading_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER DEFAULT 1,
                book_id TEXT DEFAULT '',
                ts REAL DEFAULT 0,
                seconds REAL DEFAULT 0,
                chars REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS auto_tag_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER DEFAULT 1,
                match_type TEXT DEFAULT 'format',
                pattern TEXT DEFAULT '',
                tag TEXT DEFAULT '',
                created REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS pipeline_jobs (
                id TEXT PRIMARY KEY,
                user_id INTEGER DEFAULT 1,
                created REAL DEFAULT 0,
                status TEXT DEFAULT 'preview',
                src_dir TEXT DEFAULT '',
                options TEXT DEFAULT '{}',
                report TEXT DEFAULT '{}',
                applied_files TEXT DEFAULT '[]',
                updated REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS dupe_ignore (
                sig TEXT PRIMARY KEY,
                ids TEXT DEFAULT '[]',
                titles TEXT DEFAULT '',
                created REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS book_layouts (
                user_id INTEGER NOT NULL,
                book_id TEXT NOT NULL,
                json TEXT DEFAULT '{}',
                updated REAL DEFAULT 0,
                PRIMARY KEY (user_id, book_id)
            );
            CREATE TABLE IF NOT EXISTS book_encoding (
                user_id INTEGER NOT NULL,
                book_id TEXT NOT NULL,
                enc TEXT DEFAULT 'auto',
                updated REAL DEFAULT 0,
                PRIMARY KEY (user_id, book_id)
            );
            CREATE TABLE IF NOT EXISTS user_prefs (
                user_id INTEGER PRIMARY KEY,
                json TEXT DEFAULT '{}',
                updated REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS book_review (
                user_id INTEGER NOT NULL,
                book_id TEXT NOT NULL,
                rating INTEGER DEFAULT 0,
                note TEXT DEFAULT '',
                updated REAL DEFAULT 0,
                PRIMARY KEY (user_id, book_id)
            );
            CREATE TABLE IF NOT EXISTS author_alias (
                alias_norm TEXT PRIMARY KEY,
                alias TEXT DEFAULT '',
                main_norm TEXT DEFAULT '',
                main TEXT DEFAULT '',
                created REAL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_review_book ON book_review(book_id);
            CREATE INDEX IF NOT EXISTS idx_state_user ON user_book_state(user_id);
            CREATE INDEX IF NOT EXISTS idx_annot_book ON annotations(user_id, book_id);
            CREATE INDEX IF NOT EXISTS idx_reading_ts ON reading_log(user_id, ts);
            CREATE INDEX IF NOT EXISTS idx_oplog_ts ON op_log(ts);
            """
        )
        # 旧库升级：补充新列
        cols = [r[1] for r in conn.execute("PRAGMA table_info(books)").fetchall()]
        for col, ddl in (("missing", "INTEGER DEFAULT 0"), ("fp", "TEXT DEFAULT ''"), ("description", "TEXT DEFAULT ''"),
                         ("publisher", "TEXT DEFAULT ''"), ("language", "TEXT DEFAULT ''"),
                         ("series_index", "TEXT DEFAULT ''")):
            if col not in cols:
                conn.execute("ALTER TABLE books ADD COLUMN %s %s" % (col, ddl))
        bcols = [r[1] for r in conn.execute("PRAGMA table_info(bookmarks)").fetchall()]
        if "user_id" not in bcols:
            conn.execute("ALTER TABLE bookmarks ADD COLUMN user_id INTEGER DEFAULT 1")
        if "note" not in bcols:
            conn.execute("ALTER TABLE bookmarks ADD COLUMN note TEXT DEFAULT ''")
        acols = [r[1] for r in conn.execute("PRAGMA table_info(annotations)").fetchall()]
        for col, ddl in (("anchor", "INTEGER DEFAULT -1"), ("anchor_end", "INTEGER DEFAULT -1"),
                         ("chapter_title", "TEXT DEFAULT ''"), ("meta", "TEXT DEFAULT ''")):
            if col not in acols:
                conn.execute("ALTER TABLE annotations ADD COLUMN %s %s" % (col, ddl))
        rcols = [r[1] for r in conn.execute("PRAGMA table_info(reading_log)").fetchall()]
        if "chars" not in rcols:
            conn.execute("ALTER TABLE reading_log ADD COLUMN chars REAL DEFAULT 0")
        scols = [r[1] for r in conn.execute("PRAGMA table_info(user_book_state)").fetchall()]
        if "rev" not in scols:
            conn.execute("ALTER TABLE user_book_state ADD COLUMN rev INTEGER DEFAULT 0")
        ver = conn.execute("PRAGMA user_version").fetchone()[0]
        if ver < SCHEMA_VERSION:
            if ver < 2:
                try:
                    backup_db()
                except Exception:
                    pass
                AUTH.ensure_default_user(conn)
                conn.execute(
                    "INSERT OR IGNORE INTO user_book_state (user_id, book_id, status, fav, tags, cur, pct, last_read) "
                    "SELECT 1, id, COALESCE(status,'unread'), COALESCE(fav,0), COALESCE(tags,'[]'), COALESCE(cur,0), "
                    "COALESCE(pct,0), COALESCE(last_read,0) FROM books")
                conn.execute("UPDATE bookmarks SET user_id=1 WHERE user_id IS NULL OR user_id=0")
            if ver < 3:
                # v2.1：新增 dupe_ignore 表（CREATE TABLE IF NOT EXISTS 已在上面执行）
                pass
            if ver < 4:
                # v2.3：批注新增 anchor/anchor_end/chapter_title（旧数据自动用 -1 / 空串，前端回退按原文定位与章序号显示）
                pass
            if ver < 5:
                # v2.4：批注 meta（PDF 定位信息等）、阅读速度 chars、自动标签规则、入库整理任务
                pass
            if ver < 6:
                # v2.5.3：本书独立排版 book_layouts、本书编码 book_encoding（IF NOT EXISTS 已建表）
                pass
            if ver < 7:
                # v2.5.20270101.29：读后记/评分 book_review、作者别名 author_alias（IF NOT EXISTS 已建表）
                pass
            conn.execute("PRAGMA user_version=%d" % SCHEMA_VERSION)
            log("database migrated to schema v%d" % SCHEMA_VERSION)
        AUTH.ensure_default_user(conn)
        ITERATION.ensure_tables(conn)
        EXT.ensure_kosync_tables(conn)
        # v2.5.3：旧全局 prefs 文件迁移为 uid=1 的账号默认，保证旧设置不丢
        try:
            if not conn.execute("SELECT 1 FROM user_prefs WHERE user_id=1").fetchone():
                old = CFG.get("prefs") if isinstance(CFG.get("prefs"), dict) else {}
                if old:
                    merged = _prefs_defaults()
                    clean, _e = _validate_prefs(old, partial=True)
                    for g, vals in clean.items():
                        merged[g].update(vals)
                    conn.execute("INSERT OR REPLACE INTO user_prefs (user_id, json, updated) VALUES (1,?,?)",
                                 (json.dumps(merged, ensure_ascii=False), time.time()))
        except Exception as e:
            log("prefs migration skipped: %s" % e)
        conn.commit()
        # v2.6：全文索引搬到独立 fulltext.db；老库里的全文表删除并 VACUUM，让库体积和备份立刻瘦下来
        try:
            legacy = conn.execute(
                "SELECT COUNT(*) AS c FROM sqlite_master WHERE type='table' AND name IN ('fulltext_fts','fts_state')").fetchone()["c"]
            if legacy:
                conn.execute("DROP TABLE IF EXISTS fulltext_fts")
                conn.execute("DROP TABLE IF EXISTS fts_state")
                conn.commit()
                try:
                    conn.execute("VACUUM")
                except Exception:
                    pass
                log("migrated fulltext index out of library.db (VACUUM done)")
        except Exception as e:
            log("fts migrate skipped: %s" % e)
    finally:
        conn.close()
        DB_WRITE_LOCK.release()
    try:
        FTS.ensure_tables()
    except Exception as e:
        log("fts ensure failed: %s" % e)


BOOK_SELECT = (
    "SELECT b.id, b.relpath, b.name, b.ext, b.kind, b.size, b.mtime, b.title, b.author, b.series, "
    "b.chapters, b.wc, b.has_cover, b.meta, b.added, COALESCE(b.missing,0) AS missing, "
    "COALESCE(b.fp,'') AS fp, COALESCE(b.description,'') AS description, COALESCE(b.publisher,'') AS publisher, "
    "COALESCE(b.language,'') AS language, COALESCE(b.series_index,'') AS series_index, "
    "COALESCE(s.status,'unread') AS status, COALESCE(s.fav,0) AS fav, COALESCE(s.tags,'[]') AS tags, "
    "COALESCE(s.cur,0) AS cur, COALESCE(s.pct,0) AS pct, COALESCE(s.last_read,0) AS last_read, "
    "COALESCE(s.rev,0) AS rev "
    "FROM books b LEFT JOIN user_book_state s ON s.book_id=b.id AND s.user_id=? "
)


def row_to_book(r):
    d = dict(r)
    tags = d.get("tags")
    if isinstance(tags, str):
        try:
            d["tags"] = json.loads(tags or "[]")
        except Exception:
            d["tags"] = []
    elif not isinstance(tags, list):
        d["tags"] = []
    d["fav"] = int(d.get("fav") or 0)
    d["has_cover"] = bool(d.get("has_cover"))
    try:
        meta = json.loads(d.pop("meta", None) or "{}")
    except Exception:
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    d["broken"] = bool(meta.get("broken"))
    # 保留 DRM 标记（epub/pdf）；meta 本身不向前端整包返回，但读路径门控必须能拿到它
    d["drm"] = meta.get("drm") or None
    return d


def shelf_rule_matches(b, rules):
    """判断一本书是否命中自定义书架规则（与 /api/books?view=custom 完全同源，供列表和计数共用）。"""
    if not isinstance(rules, dict):
        return True
    conds = rules.get("conditions")
    conds = [c for c in conds if isinstance(c, dict) and str(c.get("value") or "").strip()] if isinstance(conds, list) else []
    if conds:
        match_any = rules.get("match") == "any"

        def _cond_ok(c):
            k = str(c.get("field") or c.get("key") or "")
            v = str(c.get("value") or "").strip()
            if not v:
                return True
            if k == "status":
                return (b.get("status") or "unread") == v
            if k in ("fmt", "ext"):
                return (b.get("ext") or "").lower() == v.lower()
            if k == "tag":
                return v in (b.get("tags") or [])
            if k == "author":
                return v.lower() in (b.get("author") or "").lower()
            if k == "series":
                return v.lower() in (b.get("series") or "").lower()
            if k == "q":
                kw = v.lower()
                return kw in ((b.get("title") or "") + " " + (b.get("author") or "") + " " + (b.get("name") or "") + " " + " ".join(b.get("tags") or []) + " " + (b.get("description") or "")).lower()
            if k == "progress":
                pct = _safe_float(b.get("pct"), 0.0, 0.0, 100.0)
                if v == "unread":
                    return pct <= 0
                if v == "reading":
                    return 0 < pct < 99.5
                if v == "done":
                    return pct >= 99.5 or (b.get("status") or "") == "done"
                return True
            if k == "has_cover":
                return bool(b.get("has_cover")) == (v in ("1", "true", "yes"))
            return True

        return any(_cond_ok(c) for c in conds) if match_any else all(_cond_ok(c) for c in conds)
    if rules.get("status") and rules["status"] != "all" and (b.get("status") or "unread") != rules["status"]:
        return False
    if rules.get("fmt") and rules["fmt"] != "all" and (b.get("ext") or "").lower() != str(rules["fmt"]).lower():
        return False
    if rules.get("tag") and rules["tag"] not in (b.get("tags") or []):
        return False
    if rules.get("author") and str(rules["author"]).lower() not in (b.get("author") or "").lower():
        return False
    if rules.get("series") and str(rules["series"]).lower() not in (b.get("series") or "").lower():
        return False
    if rules.get("q"):
        kw = str(rules["q"]).lower()
        if kw not in ((b.get("title") or "") + " " + (b.get("author") or "") + " " + (b.get("name") or "")).lower():
            return False
    return True


def get_book(conn, bid, uid=1):
    r = conn.execute(BOOK_SELECT + "WHERE b.id=? AND COALESCE(b.missing,0)=0", (uid, bid)).fetchone()
    return row_to_book(r) if r else None


def _book_drm(b):
    """返回书的 DRM 标记（epub/pdf）；非加密返回 None。"""
    if not b:
        return None
    if b.get("drm"):
        return b.get("drm")
    try:
        m = json.loads(b.get("meta") or "{}")
        return m.get("drm")
    except Exception:
        return None


def _shelf_member_ids(conn, sid, uid=1):
    try:
        return {r["book_id"] for r in conn.execute(
            "SELECT book_id FROM shelf_members WHERE shelf_id=? AND user_id=?", (sid, uid))}
    except Exception:
        return set()


def state_get(conn, uid, bid):
    r = conn.execute("SELECT * FROM user_book_state WHERE user_id=? AND book_id=?", (uid, bid)).fetchone()
    if r:
        d = dict(r)
        d.setdefault("rev", 0)
        return d
    return {"user_id": uid, "book_id": bid, "status": "unread", "fav": 0, "tags": "[]",
            "cur": 0, "pct": 0, "last_read": 0, "rev": 0}


def state_update(conn, uid, bid, **fields):
    conn.execute("INSERT OR IGNORE INTO user_book_state (user_id, book_id) VALUES (?,?)", (uid, bid))
    if not fields:
        return
    keys = list(fields.keys())
    for k in keys:
        if k not in ("status", "fav", "tags", "cur", "pct", "last_read", "rev"):
            raise ValueError("bad state field: " + k)
    sets = ", ".join("%s=?" % k for k in keys)
    vals = [fields[k] for k in keys] + [uid, bid]
    conn.execute("UPDATE user_book_state SET %s WHERE user_id=? AND book_id=?" % sets, vals)


def state_bump_rev(conn, uid, bid):
    """进度类字段被接受写入后单调递增 rev，供多端乐观锁比对。"""
    try:
        conn.execute("UPDATE user_book_state SET rev=COALESCE(rev,0)+1 WHERE user_id=? AND book_id=?", (uid, bid))
    except Exception:
        pass


def add_oplog(conn, uid, action, detail=""):
    try:
        conn.execute("INSERT INTO op_log (user_id, ts, action, detail) VALUES (?,?,?,?)",
                     (uid or 1, time.time(), str(action)[:40], str(detail)[:500]))
        conn.execute("DELETE FROM op_log WHERE id NOT IN (SELECT id FROM op_log ORDER BY id DESC LIMIT 500)")
    except Exception:
        pass


def _pdf_looks_valid(path):
    """PDF 结构校验：除魔数 %PDF 外，尾部必须存在 trailer / startxref / %%EOF，拒绝仅魔数冒充的 PDF。"""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(1024)
            if not head.lstrip().startswith(b"%PDF"):
                return False
            if size > 4096:
                f.seek(max(0, size - 4096))
                tail = f.read(4096)
            else:
                tail = head + f.read()
        low = tail.lower()
        return (b"%%eof" in low and b"startxref" in low and b"trailer" in low)
    except OSError:
        return False


def _pdf_is_encrypted(path):
    """识别真正加密的 PDF（trailer/对象里带 /Encrypt 字典）；本程序不解密，按受保护文件拒绝。"""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(2048)
            f.seek(max(0, size - 4096))
            tail = f.read(4096)
        return re.search(rb"/Encrypt\b", head + tail) is not None
    except OSError:
        return False


def file_fingerprint(path):
    """内容指纹：大小 + 头 256KB + 尾 256KB 的 md5，改文件名/移动后仍能认出同一本书。"""
    try:
        st = os.stat(path)
        size = st.st_size
        h = hashlib.md5()
        h.update(str(size).encode())
        with open(path, "rb") as f:
            h.update(f.read(256 * 1024))
            if size > 256 * 1024:
                f.seek(max(0, size - 256 * 1024))
                h.update(f.read(256 * 1024))
        return h.hexdigest()
    except Exception:
        return ""


# --------------------------------------------------------------------------
# EPUB 解析
# --------------------------------------------------------------------------
def _lname(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _norm_zip_path(p):
    p = p.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    p = p.lstrip("/")
    return p


def _resolve(base_dir, href):
    href = urllib.parse.unquote((href or "").split("#")[0].split("?")[0]).replace("\\", "/")
    if not href:
        return ""
    if href.startswith("/"):
        return posixpath.normpath(href.lstrip("/"))
    p = posixpath.normpath(posixpath.join(base_dir, href)) if base_dir else posixpath.normpath(href)
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


def _decode_html_bytes(b):
    if b[:3] == b"\xef\xbb\xbf":
        return b[3:].decode("utf-8", "replace")
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        pass
    m = re.match(rb'\s*<\?xml[^>]+encoding=["\']([\w-]+)["\']', b[:300])
    if m:
        try:
            return b.decode(m.group(1).decode("ascii", "ignore"), "replace")
        except Exception:
            pass
    for enc in ("gb18030", "big5", "utf-16"):
        try:
            return b.decode(enc)
        except Exception:
            continue
    return b.decode("utf-8", "replace")


class DRMError(ValueError):
    """书籍受 DRM / 加密保护，本程序不破解、不解密，按 broken 明确拒绝。"""


class EpubBook:
    """轻量 EPUB 读取器（zip 内普通目录结构）。"""

    _META_CACHE = OrderedDict()
    _META_CACHE_MAX = 64
    _META_CACHE_LOCK = threading.Lock()
    # 章节清洗结果 / 处理后的 CSS 的进程内热缓存：翻章、回看、切书再回来免重复解析与作用域化。
    _RENDER_CACHE = _TextLRU(max_entries=96, max_chars=4_000_000, max_entry_chars=800_000)

    @staticmethod
    def _file_sig(path):
        try:
            st = os.stat(path)
            return (os.path.abspath(path), st.st_mtime_ns, st.st_ctime_ns, st.st_size)
        except OSError:
            return None

    def _snapshot_meta(self):
        return {
            "opf_path": self.opf_path, "opf_dir": self.opf_dir,
            "title": self.title, "author": self.author, "series": self.series,
            "publisher": self.publisher, "language": self.language,
            "description": self.description,
            "identifier": self.identifier,
            "obfuscated": dict(self.obfuscated),
            "manifest": {k: dict(v) for k, v in self.manifest.items()},
            "spine_paths": list(self.spine_paths),
            "aux_paths": list(self.aux_paths),
            "page_progression": self.page_progression,
            "rendition_layout": self.rendition_layout,
            "rendition_orientation": self.rendition_orientation,
            "rendition_spread": self.rendition_spread,
            "writing_mode": self.writing_mode,
            "nav_path": self.nav_path, "ncx_path": self.ncx_path,
            "cover_href": self.cover_href,
        }

    def _restore_meta(self, meta):
        for k, v in meta.items():
            if k in ("manifest", "obfuscated"):
                v = {kk: (dict(vv) if isinstance(vv, dict) else vv) for kk, vv in v.items()}
            elif k in ("spine_paths", "aux_paths"):
                v = list(v)
            setattr(self, k, v)
        # 兼容旧版缓存快照（升级前写入的进程内缓存不会带新字段）
        for k, v in (("identifier", ""), ("obfuscated", {}), ("aux_paths", []),
                     ("page_progression", "ltr"), ("rendition_layout", "reflowable"),
                     ("rendition_orientation", "auto"), ("rendition_spread", "auto"),
                     ("writing_mode", "")):
            if not hasattr(self, k):
                setattr(self, k, v)

    def __init__(self, path):
        self.path = path
        self.z = zipfile.ZipFile(path)
        names = self.z.namelist()
        self.namemap = {n: n for n in names}
        self.lowermap = {}
        for n in names:
            self.lowermap.setdefault(n.lower(), n)
        self.opf_path = ""
        self.opf_dir = ""
        self.title = ""
        self.author = ""
        self.series = ""
        self.publisher = ""
        self.language = ""
        self.description = ""
        self.identifier = ""
        self.obfuscated = {}
        self.manifest = {}
        self.spine_paths = []
        self.aux_paths = []
        self.page_progression = "ltr"
        self.rendition_layout = "reflowable"
        self.rendition_orientation = "auto"
        self.rendition_spread = "auto"
        self.writing_mode = ""
        self.nav_path = ""
        self.ncx_path = ""
        self.cover_href = ""
        self._sig = self._file_sig(path)
        cached = None
        if self._sig:
            with EpubBook._META_CACHE_LOCK:
                cached = EpubBook._META_CACHE.get(self._sig)
                if cached is not None:
                    EpubBook._META_CACHE.move_to_end(self._sig)
        if cached is not None:
            self._restore_meta(cached)
        else:
            self._load()
            if self._sig:
                snap = self._snapshot_meta()
                with EpubBook._META_CACHE_LOCK:
                    EpubBook._META_CACHE[self._sig] = snap
                    while len(EpubBook._META_CACHE) > EpubBook._META_CACHE_MAX:
                        EpubBook._META_CACHE.popitem(last=False)

    def close(self):
        try:
            self.z.close()
        except Exception:
            pass

    def find(self, p):
        p = _norm_zip_path(p)
        if p in self.namemap:
            return self.namemap[p]
        return self.lowermap.get(p.lower())

    def read(self, p):
        n = self.find(p)
        if not n:
            return None
        try:
            return self.z.read(n)
        except Exception:
            return None

    def resolve_link(self, from_idx, href):
        """阅读器内链解析：#anchor → 同章锚点；包内相对 .xhtml/.html → 目标 spine 序号；外链/脚本 → external blocked。"""
        if _is_blocked_resource(href):
            return {"kind": "external", "blocked": True}
        raw = urllib.parse.unquote(str(href or ""), errors="ignore")
        raw = re.sub(r"\s+", "", raw).replace("\\", "/")
        if not raw:
            return {"kind": "missing"}
        if raw.startswith("#"):
            frag = raw[1:]
            if not frag:
                return {"kind": "missing"}
            idx = int(from_idx) if from_idx is not None else 0
            if not (0 <= idx < len(self.spine_paths)):
                idx = 0
            return {"kind": "anchor", "index": idx, "anchor": frag}
        path, _, frag = raw.partition("#")
        path = path.split("?", 1)[0]
        try:
            fi = int(from_idx) if from_idx is not None else 0
        except (TypeError, ValueError):
            fi = 0
        base = posixpath.dirname(self.spine_paths[fi]) if 0 <= fi < len(self.spine_paths) else self.opf_dir
        target = _resolve(base, path) if path else ""
        if target:
            for i, sp in enumerate(self.spine_paths):
                if sp == target:
                    return {"kind": "anchor", "index": i, "anchor": frag}
            for ap in self.aux_paths:
                if ap == target:
                    return {"kind": "aux", "path": target, "anchor": frag}
        return {"kind": "missing"}

    _FONT_OBF_ALGOS = {
        "http://www.idpf.org/2008/embedding": "idpf",
        "http://ns.adobe.com/pdf/enc#rc": "adobe",
    }

    def _parse_encryption(self, data):
        """解析 META-INF/encryption.xml：
        仅放行规范定义的字体混淆（IDPF/Adobe，XOR 前若干字节，不是 DRM）；
        其它内容加密算法、EncryptedKey 或不受支持的 XML 结构一律按 DRM 拒绝。"""
        if not data or not data.strip():
            self.obfuscated = {}
            return
        try:
            root = SAFE.xml_fromstring(data)
        except Exception:
            raise DRMError("epub encryption.xml 无法解析，按受保护文件拒绝")
        obf = {}
        enc_data = []
        seen = set()
        for e in root.iter():
            ln = _lname(e.tag).lower()
            if ln == "encryptedkey":
                raise DRMError("epub 含加密密钥，受 DRM 保护")
            if ln == "encrypteddata":
                enc_data.append(e)
                for d in e.iter():
                    seen.add(id(d))
        for e in root.iter():
            ln = _lname(e.tag).lower()
            if ln in ("encryptionmethod", "cipherdata", "cipherreference") and id(e) not in seen:
                raise DRMError("epub encryption.xml 结构不受支持，按受保护文件拒绝")
        for ed in enc_data:
            algo, uri = "", ""
            for d in ed.iter():
                ln = _lname(d.tag).lower()
                if ln == "encryptionmethod":
                    algo = (d.get("Algorithm") or "").strip()
                elif ln == "cipherreference":
                    uri = (d.get("URI") or "").strip()
            kind = self._FONT_OBF_ALGOS.get(algo.lower())
            if not kind:
                raise DRMError("epub 内容受加密保护，本程序不破解 DRM")
            if uri:
                path = _norm_zip_path(urllib.parse.unquote(uri).lstrip("/"))
                if path:
                    obf[path.lower()] = kind
        self.obfuscated = obf

    def _load(self):
        import shuge_safety as SAFE
        # DRM / 字体混淆识别：标准 IDPF/Adobe 字体混淆是规范要求的可读特性，放行并去混淆；
        # 其它内容加密（encryption.xml 中未知算法、EncryptedKey 等）按 broken 明确拒绝。
        for n in self.z.namelist():
            if n.replace("\\", "/").lower() == "meta-inf/encryption.xml":
                self._parse_encryption(self.read(n) or b"")
                break
        opf = ""
        c = self.read("META-INF/container.xml")
        if c:
            try:
                # container.xml 同样走安全 XML 解析（拒 DOCTYPE/ENTITY），不再用正则宽松提取
                croot = SAFE.xml_fromstring(c)
                for rf in croot.iter():
                    if _lname(rf.tag) == "rootfile":
                        fp = rf.get("full-path") or ""
                        if fp:
                            opf = urllib.parse.unquote(fp)
                            break
            except Exception:
                opf = ""
        if not opf:
            opfs = [n for n in self.z.namelist() if n.lower().endswith(".opf")]
            if opfs:
                opf = opfs[0]
        if not opf:
            raise ValueError("epub 缺少 opf")
        self.opf_path = _norm_zip_path(opf)
        self.opf_dir = posixpath.dirname(self.opf_path)
        data = self.read(self.opf_path)
        if data is None:
            raise ValueError("epub opf 读取失败")
        # OPF 安全解析失败（含 DOCTYPE/ENTITY、宽编码异常或结构损坏）即判 broken，不回退正则宽松解析
        try:
            root = SAFE.xml_fromstring(data)
        except Exception:
            raise ValueError("epub opf 解析失败（已按安全策略拒绝或文件损坏）")
        self._parse_et(root)

    def _parse_et(self, root):
        meta = None
        manifest = None
        spine = None
        guide = None
        for c in root:
            ln = _lname(c.tag)
            if ln == "metadata":
                meta = c
            elif ln == "manifest":
                manifest = c
            elif ln == "spine":
                spine = c
            elif ln == "guide":
                guide = c
        cover_id = ""
        unique_id_attr = (root.get("unique-identifier") or "").strip()
        identifiers = []
        if meta is not None:
            titles, creators = [], []
            for e in meta:
                ln = _lname(e.tag)
                if ln == "title":
                    t = "".join(e.itertext()).strip()
                    if t:
                        titles.append(t)
                elif ln == "creator":
                    t = "".join(e.itertext()).strip()
                    if t:
                        creators.append(t)
                elif ln == "identifier":
                    t = "".join(e.itertext()).strip()
                    if t:
                        identifiers.append((str(e.get("id") or ""), t))
                elif ln == "publisher":
                    t = "".join(e.itertext()).strip()
                    if t:
                        self.publisher = t[:120]
                elif ln == "language":
                    t = "".join(e.itertext()).strip()
                    if t:
                        self.language = t[:30]
                elif ln == "description":
                    t = "".join(e.itertext()).strip()
                    if t:
                        self.description = t[:2000]
                elif ln == "meta":
                    nm = (e.get("name") or e.get("property") or "").strip().lower()
                    cont = (e.get("content") or "".join(e.itertext()).strip()).strip()
                    if "series" in nm and cont and not self.series:
                        self.series = cont[:120]
                    if nm == "cover" and e.get("content"):
                        cover_id = e.get("content")
                    elif nm == "rendition:layout" and cont:
                        self.rendition_layout = cont.lower()[:30]
                    elif nm == "rendition:orientation" and cont:
                        self.rendition_orientation = cont.lower()[:30]
                    elif nm == "rendition:spread" and cont:
                        self.rendition_spread = cont.lower()[:30]
                    elif nm == "primary-writing-mode" and cont:
                        self.writing_mode = cont.lower()[:30]
                elif ln == "collection":
                    pass
            self.title = " / ".join(dict.fromkeys(titles))[:200]
            self.author = " / ".join(dict.fromkeys(creators))[:160]
            if identifiers:
                chosen = next((t for i, t in identifiers if unique_id_attr and i == unique_id_attr),
                              identifiers[0][1])
                self.identifier = chosen[:500]
        if manifest is not None:
            for it in manifest:
                if _lname(it.tag) != "item":
                    continue
                iid = it.get("id", "")
                if not iid:
                    continue
                href = it.get("href", "") or ""
                self.manifest[iid] = {
                    "href": href,
                    "path": _resolve(self.opf_dir, href),
                    "mt": it.get("media-type", "") or "",
                    "props": it.get("properties", "") or "",
                }
                props = self.manifest[iid]["props"]
                if "nav" in props.split() and not self.nav_path:
                    self.nav_path = self.manifest[iid]["path"]
                if self.manifest[iid]["mt"] == "application/x-dtbncx+xml" and not self.ncx_path:
                    self.ncx_path = self.manifest[iid]["path"]
        if spine is not None:
            ppd = (spine.get("page-progression-direction") or "").strip().lower()
            self.page_progression = "rtl" if ppd == "rtl" else "ltr"
            for it in spine:
                if _lname(it.tag) != "itemref":
                    continue
                iid = it.get("idref") or ""
                m = self.manifest.get(iid)
                if not (m and m["path"]):
                    continue
                if (it.get("linear") or "yes").strip().lower() == "no":
                    self.aux_paths.append(m["path"])
                    continue
                self.spine_paths.append(m["path"])
        guide_cover = ""
        if guide is not None:
            for it in guide:
                if _lname(it.tag) == "reference" and (it.get("type") or "") == "cover":
                    guide_cover = _resolve(self.opf_dir, it.get("href") or "")
        # ---- 封面判定 ----
        cover = ""
        if cover_id and cover_id in self.manifest:
            cover = self.manifest[cover_id]["path"]
        if not cover:
            for m in self.manifest.values():
                if "cover-image" in (m["props"] or "").split():
                    cover = m["path"]
                    break
        if not cover:
            for m in self.manifest.values():
                if m["mt"].startswith("image/") and "cover" in m["path"].lower():
                    cover = m["path"]
                    break
        if not cover and guide_cover:
            cover = guide_cover
        self.cover_href = cover
        # 去掉 spine 里的 nav 文档；非线性的辅助文档保留在 aux_paths 供超链接/脚注访问，不进入顺读顺序
        navset = {self.nav_path} if self.nav_path else set()
        self.spine_paths = [p for p in self.spine_paths if p not in navset]
        spine_set = set(self.spine_paths)
        seen_aux = set()
        aux = []
        for p in self.aux_paths:
            if p and p not in navset and p not in spine_set and p not in seen_aux:
                seen_aux.add(p)
                aux.append(p)
        self.aux_paths = aux
        if not self.cover_href:
            self.cover_href = self._guess_cover()

    def _guess_cover(self):
        """没写 cover 的书：取正文前两页里的第一张图当封面。"""
        for p in self.spine_paths[:2]:
            data = self.read(p)
            if not data:
                continue
            txt = _decode_html_bytes(data[:40000])
            m = re.search(r"""<(?:img|image)[^>]*(?:src|xlink:href|href)\s*=\s*["']([^"']+)["']""", txt, re.I)
            if m:
                c = _resolve(posixpath.dirname(p), m.group(1))
                if self._looks_image(c) and self.find(c):
                    return c
        return ""

    def _parse_regex(self, text):
        m = re.search(r"<dc:title[^>]*>(.*?)</dc:title>", text, re.S | re.I)
        if m:
            self.title = htmlmod.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()[:200]
        creators = re.findall(r"<dc:creator[^>]*>(.*?)</dc:creator>", text, re.S | re.I)
        self.author = " / ".join(dict.fromkeys(htmlmod.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in creators if c.strip()))[:160]
        for im in re.finditer(r"<item\b([^>]*?)/?>", text, re.I):
            attrs = im.group(1)
            d = dict(re.findall(r'(\w[\w:-]*)\s*=\s*"([^"]*)"', attrs))
            d.update(dict(re.findall(r"(\w[\w:-]*)\s*=\s*'([^']*)'", attrs)))
            iid = d.get("id", "")
            href = htmlmod.unescape(d.get("href", ""))
            if not iid:
                continue
            self.manifest[iid] = {
                "href": href,
                "path": _resolve(self.opf_dir, href),
                "mt": d.get("media-type", ""),
                "props": d.get("properties", ""),
            }
            if "nav" in (d.get("properties") or "") and not self.nav_path:
                self.nav_path = self.manifest[iid]["path"]
            if d.get("media-type") == "application/x-dtbncx+xml" and not self.ncx_path:
                self.ncx_path = self.manifest[iid]["path"]
        sm = re.search(r"<spine[^>]*>(.*?)</spine>", text, re.S | re.I)
        if sm:
            for ir in re.finditer(r"<itemref\b([^>]*?)/?>", sm.group(1), re.I):
                attrs = ir.group(1)
                m2 = re.search(r'idref\s*=\s*"([^"]+)"', attrs) or re.search(r"idref\s*=\s*'([^']+)'", attrs)
                if not m2:
                    continue
                mm = self.manifest.get(m2.group(1))
                if mm and mm["path"]:
                    self.spine_paths.append(mm["path"])
        cm = re.search(r'<meta[^>]+name=["\']cover["\'][^>]+content=["\']([^"\']+)["\']', text, re.I)
        if cm and cm.group(1) in self.manifest:
            self.cover_href = self.manifest[cm.group(1)]["path"]
        if not self.cover_href:
            self.cover_href = self._guess_cover()

    # ---- 目录 ----
    def toc_entries(self):
        entries = []
        if self.nav_path:
            data = self.read(self.nav_path)
            if data:
                txt = _decode_html_bytes(data)
                entries = self._nav_entries(txt)
                base = posixpath.dirname(self.nav_path)
                entries = [(_resolve(base, h), t) for h, t in entries]
        if not entries and self.ncx_path:
            data = self.read(self.ncx_path)
            if data:
                entries = self._ncx_entries(data)
                base = posixpath.dirname(self.ncx_path)
                entries = [(_resolve(base, h), t) for h, t in entries]
        return entries

    @staticmethod
    def _nav_entries(txt):
        out = []
        m = re.search(r"<nav\b[^>]*(?:epub:type|type)\s*=\s*[\"'][^\"']*toc[^\"']*[\"'][^>]*>(.*?)</nav>", txt, re.S | re.I)
        seg = m.group(1) if m else txt
        for a in re.finditer(r"<a\b([^>]*)>(.*?)</a>", seg, re.S | re.I):
            attrs = a.group(1)
            hm = re.search(r'href\s*=\s*"([^"]*)"', attrs) or re.search(r"href\s*=\s*'([^']*)'", attrs)
            if not hm:
                continue
            title = re.sub(r"<[^>]+>", " ", a.group(2))
            title = re.sub(r"\s+", " ", htmlmod.unescape(title)).strip()
            if title:
                out.append((hm.group(1), title[:80]))
        return out

    @staticmethod
    def _ncx_entries(data):
        out = []
        try:
            import shuge_safety as SAFE
            root = SAFE.xml_fromstring(data)
        except Exception:
            txt = data.decode("utf-8", "ignore")
            for m in re.finditer(r"<navPoint\b.*?</navPoint>", txt, re.S):
                t = re.search(r"<text>(.*?)</text>", m.group(0), re.S)
                s = re.search(r'src="([^"]+)"', m.group(0))
                if t and s:
                    out.append((s.group(1), re.sub(r"\s+", " ", htmlmod.unescape(t.group(1))).strip()[:80]))
            return out

        def walk(el):
            for c in el:
                if _lname(c.tag) == "navPoint":
                    text, src = "", ""
                    for x in c.iter():
                        ln = _lname(x.tag)
                        if ln == "text" and not text:
                            text = re.sub(r"\s+", " ", "".join(x.itertext())).strip()
                        if ln == "content" and not src:
                            src = x.get("src", "")
                    if src:
                        out.append((src, (text or "")[:80]))
                    walk(c)

        walk(root)
        return out

    def chapters(self):
        spine = self.spine_paths
        idx_map = {}
        for i, p in enumerate(spine):
            idx_map.setdefault(p.lower(), i)
        titles = {}
        for path, title in self.toc_entries():
            i = idx_map.get(path.lower())
            if i is not None and i not in titles and title:
                titles[i] = title
        out = []
        for i, p in enumerate(spine):
            t = titles.get(i) or self._fallback_title(p) or ("第 %d 节" % (i + 1))
            out.append({"i": i, "t": t[:90]})
        return out

    def _fallback_title(self, p):
        data = self.read(p)
        if not data:
            return ""
        txt = _decode_html_bytes(data[:20000])
        m = re.search(r"<title[^>]*>(.*?)</title>", txt, re.S | re.I)
        if m:
            t = re.sub(r"\s+", " ", htmlmod.unescape(m.group(1))).strip()
            if t and t.lower() not in ("untitled", "unknown", "无标题"):
                return t
        for h in re.finditer(r"<h[1-3][^>]*>(.*?)</h[1-3]>", txt, re.S | re.I):
            t = re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", "", h.group(1)))).strip()
            if t:
                return t
        return ""

    # ---- 封面 ----
    def cover_bytes(self):
        href = self.cover_href
        if href and not self._looks_image(href):
            data = self.read(href)
            if data:
                txt = _decode_html_bytes(data)
                m = re.search(r"""<(?:img|image)[^>]*(?:src|xlink:href|href)\s*=\s*["']([^"']+)["']""", txt, re.I)
                if m:
                    href = _resolve(posixpath.dirname(href), m.group(1))
        if not href or not self._looks_image(href):
            cands = [m for m in self.manifest.values() if m["mt"].startswith("image/")]
            cands.sort(key=lambda m: (0 if "cover" in m["path"].lower() else 1, m["path"]))
            href = cands[0]["path"] if cands else ""
        if not href:
            return None, ""
        data = self.read(href)
        if not data:
            return None, ""
        ext = os.path.splitext(href)[1].lower().lstrip(".")
        if ext not in ("jpg", "jpeg", "png", "gif", "webp", "bmp"):
            ext = _sniff_image_ext(data)
        if not ext:
            return None, ""
        return data, ext

    @staticmethod
    def _looks_image(p):
        return os.path.splitext(p)[1].lower() in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")

    # ---- 章节正文 ----
    def chapter_html(self, idx, bid):
        spine = self.spine_paths
        if idx < 0 or idx >= len(spine):
            raise IndexError("章节越界")
        return self.chapter_html_path(spine[idx], bid)

    def chapter_html_path(self, p, bid):
        """读取并净化指定 spine/aux 文档；原书 html/body 根属性保留在包装容器上。"""
        cache_key = ("html", self._sig, str(bid), p.lower()) if self._sig else None
        if cache_key:
            hit = EpubBook._RENDER_CACHE.get(cache_key)
            if hit is not None:
                return hit
        ch_dir = posixpath.dirname(p)

        def resolver(src):
            # 外部/协议相对/脚本类资源在斜杠折叠前拦截，输出永远不含外部 URL 或协议相对路径
            if _is_blocked_resource(src):
                return ""
            raw = urllib.parse.unquote(str(src or ""), errors="ignore")
            raw = re.sub(r"\s+", "", raw).replace("\\", "/")
            if raw.lower().startswith("data:"):
                return raw if _DATA_BITMAP_RE.match(raw.lower()) else ""
            s = re.sub(r"/{2,}", "/", raw)
            fp = _resolve(ch_dir, s)
            return "/api/book/%s/asset?p=%s" % (bid, urllib.parse.quote(fp))

        data = self.read(p)
        if data is None:
            out = _build_epub_body_open("", "", resolver) + "<p>（本章内容为空）</p></div>"
        else:
            txt = _decode_html_bytes(data)
            hm = re.search(r"<html\b[^>]*>", txt, re.I)
            bm = re.search(r"<body\b[^>]*>", txt, re.I)
            body_m = re.search(r"<body[^>]*>(.*)</body>", txt, re.S | re.I)
            body = body_m.group(1) if body_m else txt
            body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
            body = re.sub(r"<script\b[^>]*>.*?</script>", "", body, flags=re.S | re.I)
            body = re.sub(r"<style\b[^>]*>.*?</style>", "", body, flags=re.S | re.I)
            body = re.sub(r"<noscript\b[^>]*>.*?</noscript>", "", body, flags=re.S | re.I)
            san = _Sanitizer(resolver)
            try:
                san.feed(body)
                san.close()
            except Exception:
                pass
            inner = "".join(san.out)
            if not inner.strip():
                inner = "<p>（本章内容为空）</p>"
            out = _build_epub_body_open(hm.group(0) if hm else "", bm.group(0) if bm else "", resolver) + inner + "</div>"
        if cache_key:
            EpubBook._RENDER_CACHE.put(cache_key, out)
        return out

    def _css_resolver(self, bid, base_dir):
        def resolver(href):
            if _is_blocked_resource(href):
                return ""
            raw = urllib.parse.unquote(str(href or ""), errors="ignore")
            raw = re.sub(r"\s+", "", raw).replace("\\", "/")
            if raw.lower().startswith("data:"):
                return raw if _DATA_BITMAP_RE.match(raw.lower()) else ""
            s = re.sub(r"/{2,}", "/", raw)
            fp = _resolve(base_dir, s)
            if not fp:
                return ""
            return "/api/book/%s/asset?p=%s" % (bid, urllib.parse.quote(fp))
        return resolver

    def _collect_css_imports(self, css, base_dir, bid, seen, resolver, depth):
        css = _CSS_COMMENT_RE.sub(" ", str(css or ""))
        if depth > 4:
            return _rewrite_css_urls(css, resolver)
        pieces, last = [], 0
        for m in _CSS_IMPORT_RE.finditer(css):
            pre = css[last:m.start()]
            if pre:
                pieces.append(_rewrite_css_urls(pre, resolver))
            href = next((g for g in m.groups() if g), "")
            href = urllib.parse.unquote(str(href or "").strip(), errors="ignore").replace("\\", "/")
            if href and not _is_blocked_resource(href) and len(seen) < 24:
                p = _resolve(base_dir, href)
                if p and p.lower() not in seen:
                    seen.add(p.lower())
                    cdata = self.read(p)
                    if cdata and len(cdata) <= _EPUB_CSS_MAX_BYTES:
                        child_base = posixpath.dirname(p)
                        child_res = self._css_resolver(bid, child_base)
                        child = self._collect_css_imports(
                            _decode_css_bytes(cdata), child_base, bid, seen, child_res, depth + 1)
                        if child:
                            pieces.append(child)
            last = m.end()
        tail = css[last:]
        if tail:
            pieces.append(_rewrite_css_urls(tail, resolver))
        return "\n".join(pieces)

    def chapter_css(self, idx, bid):
        """返回章节关联的原书 CSS（已做作用域隔离、URL 改写与安全过滤）。"""
        spine = self.spine_paths
        if idx < 0 or idx >= len(spine):
            return ""
        return self.chapter_css_path(spine[idx], bid)

    def chapter_css_path(self, p, bid):
        data = self.read(p)
        if not data:
            return ""
        txt = _decode_html_bytes(data)
        txt = re.sub(r"<script\b[^>]*>.*?</script>", "", txt, flags=re.S | re.I)
        ch_dir = posixpath.dirname(p)
        parts = []
        seen_links = set()
        # 按文档顺序收集 <style> 与 <link rel="stylesheet">，保持原书层叠顺序
        for m in re.finditer(r"<style\b[^>]*>(.*?)</style>|<link\b[^>]*>", txt, re.S | re.I):
            if m.group(1) is not None:
                parts.append((m.group(1), ch_dir, ("inline", p.lower(), m.start())))
                continue
            d = _html_tag_attrs(m.group(0))
            rel = str(d.get("rel") or "").lower().split()
            href = str(d.get("href") or "").strip()
            if "stylesheet" not in rel or not href or _is_blocked_resource(href):
                continue
            cp = _resolve(ch_dir, href)
            if not cp or cp.lower() in seen_links:
                continue
            seen_links.add(cp.lower())
            cd = self.read(cp)
            if cd and len(cd) <= _EPUB_CSS_MAX_BYTES:
                parts.append((_decode_css_bytes(cd), posixpath.dirname(cp), ("link", cp.lower())))
        if not parts:
            return ""
        # 同一份 EPUB 里多个章节常引用同一批 CSS：按来源签名复用作用域化结果，翻章无需重算
        css_key = ("css", self._sig, str(bid), tuple(src for _, _, src in parts)) if self._sig else None
        if css_key:
            hit = EpubBook._RENDER_CACHE.get(css_key)
            if hit is not None:
                return hit
        seen_imports = set()
        merged, total = [], 0
        for raw_css, base_dir, _src in parts:
            if len(raw_css) > _EPUB_CSS_MAX_BYTES:
                raw_css = raw_css[:_EPUB_CSS_MAX_BYTES]
            try:
                resolver = self._css_resolver(bid, base_dir)
                cleaned = self._collect_css_imports(raw_css, base_dir, bid, seen_imports, resolver, 0)
            except Exception:
                continue
            if cleaned:
                merged.append(cleaned)
                total += len(cleaned)
                if total > _EPUB_CSS_MAX_BYTES:
                    break
        if not merged:
            return ""
        scoped = _scope_epub_css("\n".join(merged), "#r-content")
        if len(scoped) > _EPUB_CSS_MAX_BYTES:
            scoped = scoped[:_EPUB_CSS_MAX_BYTES]
        if css_key:
            EpubBook._RENDER_CACHE.put(css_key, scoped)
        return scoped

    def _adobe_uuid_key(self):
        """Adobe 字体混淆密钥：dc:identifier 中的 UUID 16 字节。"""
        ident = re.sub(r"^urn:uuid:", "", (self.identifier or "").strip(), flags=re.I)
        m = re.search(
            r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
            ident)
        if m:
            hx = m.group(0).replace("-", "")
        else:
            hx = re.sub(r"[^0-9a-fA-F]", "", ident)[:32]
        if len(hx) != 32:
            return b""
        try:
            return bytes.fromhex(hx)
        except ValueError:
            return b""

    def _obf_key(self, kind):
        if kind == "idpf":
            if not self.identifier:
                return b""
            ident = re.sub(r"[\u0020\u0009\u000d\u000a]", "", self.identifier)
            return hashlib.sha1(ident.encode("utf-8")).digest()
        if kind == "adobe":
            return self._adobe_uuid_key()
        return b""

    def _deobfuscate(self, p, data):
        """按 OCF 规范还原 IDPF/Adobe 字体混淆前 1040/1024 字节；非字体混淆资源原样返回。"""
        if not data or not self.obfuscated:
            return data
        kind = self.obfuscated.get(_norm_zip_path(p).lower())
        if not kind:
            return data
        key = self._obf_key(kind)
        if not key:
            return data
        limit = 1040 if kind == "idpf" else 1024
        buf = bytearray(data)
        klen = len(key)
        for i in range(min(limit, len(buf))):
            buf[i] ^= key[i % klen]
        return bytes(buf)

    def asset(self, p):
        data = self.read(p)
        if data is None:
            return None, ""
        data = self._deobfuscate(p, data)
        ext = os.path.splitext(p)[1].lower().lstrip(".")
        mt = {
            "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif",
            "webp": "image/webp", "bmp": "image/bmp", "svg": "image/svg+xml", "css": "text/css",
            "ttf": "font/ttf", "otf": "font/otf", "woff": "font/woff", "woff2": "font/woff2",
        }.get(ext, "application/octet-stream")
        return data, mt


def _sniff_image_ext(data):
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:2] == b"BM":
        return "bmp"
    return ""


# --------------------------------------------------------------------------
# TXT 解析
# --------------------------------------------------------------------------
_TXT_CACHE = OrderedDict()
_TXT_LOCK = threading.Lock()
_TXT_CACHE_MAX = 3

CH_RE = re.compile(
    r"^[ \t\u3000]*("
    r"第[0-9０-９零〇一二三四五六七八九十百千万两]{1,10}[章节回卷部集话篇](?:[ \t\u3000：:、.．\-—][^\n]{0,30})?"
    r"|(?:序章|序言|楔子|引言|前言|尾声|后记|番外|终章|终曲|序)[^\n]{0,30}"
    r"|(?:Chapter|CHAPTER|chapter)\s*\d+[^\n]{0,30}"
    r"|卷[一二三四五六七八九十0-9]{1,3}[^\n]{0,20}"
    r")[ \t\u3000]*$",
    re.M,
)
TXT_CHUNK = 6000


def decode_text(b):
    if b[:3] == b"\xef\xbb\xbf":
        return b[3:].decode("utf-8", "replace"), "utf-8-sig"
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return b.decode("utf-16"), "utf-16"
        except Exception:
            pass
    if len(b) > 4 and b[:200].count(b"\x00") > 40:
        try:
            return b.decode("utf-16"), "utf-16"
        except Exception:
            pass
    # 第5波：复用 formats 的评分嗅探（含 Shift_JIS/EUC-JP/EUC-KR/CP932/CP949）
    return FORMATS.decode_bytes(b)


# ---------- TXT 编码白名单 ----------
TXT_ENCODINGS = ("auto", "utf-8", "gb18030", "big5", "utf-16",
                 "shift_jis", "cp932", "euc_jp", "euc_kr", "cp949")


def normalize_encoding(enc):
    """归一化并校验编码参数；非法值抛 ValueError。返回白名单内编码。"""
    e = str(enc or "auto").strip().lower().replace("-", "")
    alias = {"auto": "auto", "utf8": "utf-8", "gb18030": "gb18030", "gbk": "gb18030",
             "gb2312": "gb18030", "cp936": "gb18030", "big5": "big5", "utf16": "utf-16",
             "utf16le": "utf-16", "utf16be": "utf-16",
             "shiftjis": "shift_jis", "sjis": "shift_jis", "cp932": "cp932",
             "eucjp": "euc_jp", "eucjp": "euc_jp", "euckr": "euc_kr", "cp949": "cp949"}
    out = alias.get(e)
    if out is None:
        raise ValueError("不支持的文本编码：%s" % enc)
    return out


def decode_text_ex(b, enc="auto"):
    """按指定编码解码 TXT 原始字节；auto 走原自动嗅探。返回 (text, enc_used)。"""
    enc = normalize_encoding(enc)
    if enc == "auto":
        return decode_text(b)
    if enc == "utf-16":
        if b[:3] == b"\xef\xbb\xbf":
            return b[3:].decode("utf-8", "replace"), "utf-8-sig"
        try:
            return b.decode("utf-16"), "utf-16"
        except UnicodeDecodeError:
            return b.decode("utf-16", "replace"), "utf-16?"
    return b.decode(enc, "replace"), enc


# ---------- 规则正则：编译 + ReDoS 启发式预检 ----------
_RULE_REGEX_MAX_LEN = 200
_REDOX_GROUP_RE = re.compile(r"\([^()]*[*+?][^()]*\)\s*[*+?]")
_REDOX_DOUBLE_RE = re.compile(r"[*+?]\s*[*+?]")


def _regex_redos_risk(p):
    if len(p) > _RULE_REGEX_MAX_LEN:
        return True
    if _REDOX_GROUP_RE.search(p):
        return True
    if _REDOX_DOUBLE_RE.search(p):
        return True
    # 括号深度内再次出现量词嵌套：如 ((a+)+)
    depth = 0
    for ch in p:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch in "*+?" and depth >= 2:
            return True
    return False


def validate_rule_regex(pat):
    """编译 + ReDoS 启发式预检。通过返回编译后的正则；不合法/有风险抛 ValueError。"""
    p = str(pat or "").strip()
    if not p:
        raise ValueError("规则正则为空")
    if len(p) > _RULE_REGEX_MAX_LEN:
        raise ValueError("规则正则过长（≤%d 字符）" % _RULE_REGEX_MAX_LEN)
    try:
        rx = re.compile(p, re.M)
    except re.error:
        raise ValueError("规则正则无法编译")
    if _regex_redos_risk(p):
        raise ValueError("规则正则存在回溯风险（嵌套量词/回溯爆炸）")
    return rx



def get_book_rule(bid):
    try:
        conn = db()
        try:
            r = conn.execute("SELECT rule FROM book_rules WHERE book_id=?", (bid,)).fetchone()
            if r and r["rule"]:
                return json.loads(r["rule"])
        finally:
            conn.close()
    except Exception:
        pass
    return {}


def set_book_rule(bid, rule):
    conn = db()
    try:
        if rule:
            conn.execute("INSERT OR REPLACE INTO book_rules (book_id, rule) VALUES (?,?)",
                         (bid, json.dumps(rule, ensure_ascii=False)))
        else:
            conn.execute("DELETE FROM book_rules WHERE book_id=?", (bid,))
        conn.commit()
    finally:
        conn.close()
    with _TXT_LOCK:
        for k in [k for k in _TXT_CACHE if k[0] == bid]:
            _TXT_CACHE.pop(k, None)


# ---------- 本书编码 / 本书独立排版 持久化（按用户隔离，随 DB 备份带走） ----------
def get_book_encoding(conn, uid, bid):
    try:
        r = conn.execute("SELECT enc FROM book_encoding WHERE user_id=? AND book_id=?", (uid, bid)).fetchone()
        if r and r["enc"]:
            return normalize_encoding(r["enc"])
    except ValueError:
        pass
    return "auto"


def clean_book_layout(raw):
    """本书排版白名单校验：未知字段忽略，类型/范围非法返回 (None, 错误文案)。返回 (clean, err)。"""
    if not isinstance(raw, dict):
        return None, "排版设置必须是 JSON 对象"
    out = {}

    def _num(v, lo, hi):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        v = float(v)
        if v < lo or v > hi:
            return None
        return v

    if "fs" in raw:
        v = _num(raw["fs"], 12, 32)
        if v is None:
            return None, "字号 fs 必须是 12–32 的整数"
        out["fs"] = int(round(v))
    if "lh" in raw:
        v = _num(raw["lh"], 1.2, 3.0)
        if v is None:
            return None, "行高 lh 必须是 1.2–3.0 的数字"
        out["lh"] = round(v, 2)
    if "w" in raw:
        v = _num(raw["w"], 480, 1400)
        if v is None:
            return None, "正文宽度 w 必须是 480–1400 的整数"
        out["w"] = int(round(v))
    if "margin" in raw:
        v = _num(raw["margin"], 0, 80)
        if v is None:
            return None, "边距 margin 必须是 0–80 的整数"
        out["margin"] = int(round(v))
    for k in ("th", "theme", "fontFamily"):
        if k in raw:
            v = str(raw[k] or "").strip()[:20]
            if not v:
                return None, "排版字段 %s 不能为空" % k
            out[k] = v
    if "ff" in raw:
        v = str(raw["ff"] or "").strip()[:12]
        if v not in ("serif", "sans", "kai"):
            return None, "字体 ff 只能是 serif / sans / kai"
        out["ff"] = v
    for k in ("dp", "justify"):
        if k in raw:
            if not isinstance(raw[k], bool):
                return None, "排版字段 %s 必须是布尔值" % k
            out[k] = raw[k]
    return out, None


def txt_analyze(path, pattern=None, enc="auto"):
    """返回 (text, chapters[(pos,title)], encoding)。pattern 为空则用默认分章规则。"""
    with open(path, "rb") as f:
        raw = f.read()
    if len(raw) > 40 * 1024 * 1024:
        raw = raw[: 40 * 1024 * 1024]
    text, enc = decode_text_ex(raw, enc)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    chapters = OPS.analyze_txt(text, pattern=pattern or OPS.DEFAULT_TXT_PATTERN, chunk=TXT_CHUNK)
    return text, chapters, enc


def book_text_get(bid, path, pattern=None, ext=None, enc="auto"):
    """任意文本文档类格式（TXT/FB2/DOCX/RTF/HTML/UMD/MOBI/AZW3/ODT/MD/…）统一取全文+章节。
    返回 {"text", "chapters", "enc", "regex", "warnings", "meta"}；失败抛出异常（含中文原因）。"""
    ext = (ext or file_ext(path)).lower()
    rule = get_book_rule(bid) if pattern is None else {"regex": pattern}
    pat = (rule.get("regex") or "").strip() or None
    enc = normalize_encoding(enc)
    key = (bid, ext, pat or "", enc)
    with _TXT_LOCK:
        item = _TXT_CACHE.get(key)
        if item is not None:
            _TXT_CACHE.move_to_end(key)
            return item
    warnings = []
    meta = {}
    if ext == "txt":
        text, chapters, enc_used = txt_analyze(path, pattern=pat, enc=enc)
    else:
        res = FORMATS.extract_book_text(path, ext)
        text = res.get("text") or ""
        warnings = res.get("warnings") or []
        meta = {k: res.get(k) for k in ("title", "author", "series", "publisher", "language", "description") if res.get(k)}
        chapters = OPS.analyze_txt(text, pattern=pat or OPS.DEFAULT_TXT_PATTERN, chunk=TXT_CHUNK)
        enc_used = "utf-8"
    item = {"text": text, "chapters": chapters, "enc": enc_used, "regex": pat or "",
            "warnings": warnings, "meta": meta}
    with _TXT_LOCK:
        _TXT_CACHE[key] = item
        while len(_TXT_CACHE) > _TXT_CACHE_MAX + 2:
            _TXT_CACHE.popitem(last=False)
    return item


def txt_get(bid, path, pattern=None, enc="auto"):
    """兼容旧调用：TXT 走原逻辑，其余文本文档类格式自动走统一解析。"""
    return book_text_get(bid, path, pattern=pattern, ext=book_ext(path), enc=enc)


# --------------------------------------------------------------------------
# 扫描 / 索引
# --------------------------------------------------------------------------
SCAN = {
    "running": False, "phase": "", "total": 0, "done": 0,
    "added": 0, "removed": 0, "error": "", "started": 0, "finished": 0,
}
SCAN_LOCK = threading.Lock()


def make_id(relpath):
    return hashlib.md5(relpath.encode("utf-8")).hexdigest()[:10]


def file_ext(name):
    return os.path.splitext(name)[1].lower().lstrip(".")


def book_ext(name):
    """识别书籍扩展名：先匹配复合扩展名（.fb2.zip），再取最后一段扩展名。"""
    comp = FORMATS.composite_book_ext(name)
    if comp:
        return comp
    return file_ext(name)


def archive_ext(name):
    """识别归档类型，兼容 .tar.gz/.tar.bz2/.tar.xz 等复合扩展名；不是归档返回空串。"""
    if FORMATS.composite_book_ext(name):
        return ""  # .fb2.zip 等复合书籍包不当普通归档
    low = str(name or "").lower()
    if low.endswith((".tar.gz", ".tar.bz2", ".tar.xz")):
        return low[low.rfind(".tar") + 1:]
    if low.endswith(".tgz"):
        return "tar.gz"
    if low.endswith(".tbz2") or low.endswith(".tbz"):
        return "tar.bz2"
    if low.endswith(".txz"):
        return "tar.xz"
    e = file_ext(low)
    if e in ("zip", "rar", "7z", "tar", "gz", "bz2", "xz"):
        return e
    return ""


def is_archive_name(name):
    return bool(archive_ext(name))


def expected_kind(name):
    """文件在当前版本下应归入的类别（用于升级后自动把新支持格式重新归类）。"""
    ext = book_ext(name)
    if ext in BOOK_EXTS:
        return "book"
    if is_archive_name(name):
        return "archive"
    if ext == "apk":
        return "apk"
    return "other"


def _magic_zlib(first):
    """按 RFC 1950 头两字节判断 zlib 流（与 shuge_formats._looks_zlib 同口径）。"""
    if len(first) < 2:
        return False
    cmf, flg = first[0], first[1]
    return (cmf & 0x0F) == 8 and (cmf >> 4) <= 7 and ((cmf << 8) + flg) % 31 == 0


def magic_check(ext, first, path=""):
    """新增格式魔数/结构校验；通过返回 None，否则返回中文拒绝原因。"""
    ext = (ext or "").lower()
    if ext in ("epub", "zip", "docx", "docm", "odt", "cbz", "cbc", "ibooks", "oebzip", "kepub",
               "jar", "fb2.zip", "htmlz", "oeb"):
        if not first.startswith(b"PK"):
            return "不是有效的 %s 文件（缺少 ZIP 包文件头）" % ext.upper()
    elif ext in ("txtz", "fbz"):
        # TXTZ/FBZ 主流是 ZIP，但也兼容 gzip/BZ2/zlib 单层压缩变体（原生解析器同样支持）
        if not (first.startswith(b"PK") or first[:2] == b"\x1f\x8b"
                or first[:3] == b"BZh" or _magic_zlib(first)):
            return "不是有效的 %s 文件（缺少 ZIP/GZIP/BZ2/ZLIB 文件头）" % ext.upper()
    elif ext == "pmlz":
        if not (first.startswith(b"PK") or first[:2] == b"\x1f\x8b"
                or first[:3] == b"BZh" or _magic_zlib(first) or b"\\" in first[:512]):
            return "不是有效的 PMLZ 文件（缺少 ZIP/GZIP/BZ2/ZLIB 文件头或 PML 标记）"
    elif ext == "wps":
        if not (first.startswith(b"PK") or first[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
            return "不是有效的 WPS 文件（缺少 ZIP/OLE 文件头）"
    elif ext == "webarchive":
        head = first[:200]
        if not (head.startswith(b"bplist") or b"<plist" in head):
            return "不是有效的 WebArchive 文件（缺少 plist 头）"
    elif ext in ("mht", "mhtml"):
        head = first[:300].decode("latin-1", "ignore")
        if not ("MIME" in head or "Content-" in head or "From:" in head):
            return "不是有效的 MHT/MHTML 网页存档"
    elif ext == "jad":
        head = first[:300].decode("latin-1", "ignore")
        if ":" not in head:
            return "不是有效的 JAD 描述清单（缺少 KEY: VALUE）"
    elif ext == "cba":
        if not first.startswith(b"**ACE**"):
            return "不是有效的 CBA 漫画包（缺少 ACE 文件头）"
    return None


def strip_archive_suffix(name):
    """去掉最外层归档扩展名（含复合扩展名），用于解压目标命名。"""
    base = os.path.basename(str(name or ""))
    aext = archive_ext(base)
    if aext and base.lower().endswith("." + aext):
        return base[: -(len(aext) + 1)]
    for suf in (".tbz2", ".tbz", ".tgz", ".txz"):
        if base.lower().endswith(suf):
            return base[: -len(suf)]
    return os.path.splitext(base)[0]


_IMG_EXTS = {"jpg", "jpeg", "jfif", "png", "gif", "webp", "bmp", "avif", "tif", "tiff"}
_COMIC_CACHE = {}
_COMIC_LOCK = threading.Lock()
COMIC_CACHE_DIR = os.path.join(DATA_DIR, "comic_cache")


def _natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s or ""))]


def _img_mime(name):
    e = file_ext(name)
    return {"jpg": "image/jpeg", "jpeg": "image/jpeg", "jfif": "image/jpeg", "png": "image/png",
            "gif": "image/gif", "webp": "image/webp", "bmp": "image/bmp", "avif": "image/avif",
            "tif": "image/tiff", "tiff": "image/tiff"}.get(e, "image/jpeg")


# ---------------------------------------------------------------------------
# Calibre CBC（Comic Book Collection）：ZIP 里装多个 CBZ/CBR/CBT/CB7 + comics.txt
# comics.txt 为 UTF-8，每行「文件名:章节标题」；只读解压到漫画缓存，不执行任何内容。
# ---------------------------------------------------------------------------
_CBC_MAX_ENTRIES = 4000
_CBC_MAX_FILE_BYTES = 300 * 1024 * 1024
_CBC_MAX_TOTAL_BYTES = 512 * 1024 * 1024
_CBC_MANIFEST = ".shuge_cbc.json"
_CBC_NESTED_EXTS = {"cbz", "cbr", "cbt", "cb7", "cba"}
_CBC_LOCK = threading.Lock()


def _cbc_safe_name(name):
    """CBC 内部路径规范化：拒绝绝对路径、盘符、.. 与空路径，返回 / 分隔相对路径。"""
    n = str(name or "").replace("\\", "/")
    if not n or n.startswith("/") or re.match(r"^[A-Za-z]:", n):
        return ""
    parts = []
    for seg in n.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            return ""
        parts.append(seg)
    return "/".join(parts)


def _active_comic_cache_dirs():
    dirs = set()
    try:
        with _COMIC_LOCK:
            infos = [info for _, info in _COMIC_CACHE.values()]
    except Exception:
        infos = []
    for info in infos:
        try:
            cd = info.get("cache_dir") or ""
            if cd:
                dirs.add(os.path.abspath(cd))
            for pg in info.get("cbc_pages") or []:
                for k in ("cache_dir",):
                    v = pg.get(k) or ""
                    if v:
                        dirs.add(os.path.abspath(v))
        except Exception:
            pass
    return dirs


def _prune_comic_cache(keep=6):
    """清理漫画缓存旧目录，但不删除当前 _COMIC_CACHE 仍引用的目录。"""
    try:
        protect = _active_comic_cache_dirs()
        dirs = sorted((os.path.join(COMIC_CACHE_DIR, d) for d in os.listdir(COMIC_CACHE_DIR)
                       if os.path.isdir(os.path.join(COMIC_CACHE_DIR, d))),
                      key=lambda p: os.path.getmtime(p), reverse=True)
        kept = 0
        for old in dirs:
            ap = os.path.abspath(old)
            if ap in protect:
                continue
            if kept < keep:
                kept += 1
                continue
            shutil.rmtree(old, ignore_errors=True)
    except Exception:
        pass


def _cbc_read_entry(zf, info, limit):
    try:
        if info.file_size > limit:
            raise RuntimeError("CBC 内的文件过大，超过安全上限")
        with zf.open(info) as f:
            data = f.read(limit + 1)
    except RuntimeError:
        raise
    except Exception as e:
        msg = str(e)
        if "encrypted" in msg.lower():
            raise RuntimeError("CBC 漫画集含加密条目，无法读取")
        raise RuntimeError("CBC 条目损坏或无法读取：%s" % msg[:80])
    if len(data) > limit:
        raise RuntimeError("CBC 条目解压后超过安全上限")
    return data


def _cbc_parse_manifest_text(text):
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" in line:
            name, title = line.split(":", 1)
        else:
            name, title = line, ""
        name, title = name.strip(), title.strip()
        if name:
            out.append((name, title))
    return out


def _cbc_extract_to_cache(path):
    """把 CBC 外层的清单文件与嵌套漫画解到 data/comic_cache/cbc_<key>/。返回 (dir, err)。"""
    try:
        st = os.stat(path)
        key = hashlib.md5(("%s|%s|%s|%s" % (os.path.abspath(path), st.st_mtime, st.st_size, "cbc")).encode("utf-8", "ignore")).hexdigest()[:16]
    except OSError as e:
        return "", str(e)
    dest = os.path.join(COMIC_CACHE_DIR, "cbc_" + key)
    manifest_path = os.path.join(dest, _CBC_MANIFEST)

    def _manifest_ok():
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            entries = data.get("entries") or []
            if not entries:
                return None
            for e in entries:
                rel = _cbc_safe_name(e.get("path") or "")
                if not rel or not os.path.isfile(os.path.join(dest, *rel.split("/"))):
                    return None
            return data
        except Exception:
            return None

    cached = _manifest_ok()
    if cached is not None:
        return dest, ""
    if os.path.isdir(dest):
        shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(dest, exist_ok=True)
    try:
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
            if len(infos) > _CBC_MAX_ENTRIES:
                raise RuntimeError("CBC 漫画集条目过多，超过安全上限，暂不处理")
            members = {}
            for zi in infos:
                if zi.is_dir():
                    continue
                rel = _cbc_safe_name(zi.filename)
                if not rel:
                    continue
                members.setdefault(rel.lower(), (rel, zi))
            # 找 comics.txt（优先根目录，其次任意子目录里唯一的那个）
            txt_hit = members.get("comics.txt")
            if txt_hit is None:
                cands = [v for k, v in members.items() if k.rsplit("/", 1)[-1] == "comics.txt"]
                txt_hit = cands[0] if cands else None
            warnings = []
            listed = []
            if txt_hit is not None:
                raw_txt = _cbc_read_entry(zf, txt_hit[1], 2 * 1024 * 1024)
                listed = _cbc_parse_manifest_text(raw_txt.decode("utf-8-sig", "replace"))
            else:
                warnings.append("CBC 缺少 comics.txt，已按压缩包内漫画文件名顺序读取")
            jobs = []
            seen = set()
            for name, title in listed:
                rel = _cbc_safe_name(name)
                if not rel:
                    warnings.append("跳过不安全的 CBC 条目路径：%s" % name[:60])
                    continue
                hit = members.get(rel.lower())
                if hit is None:
                    base = rel.rsplit("/", 1)[-1].lower()
                    cands = [v for k, v in members.items() if k.rsplit("/", 1)[-1] == base]
                    if len(cands) == 1:
                        hit = cands[0]
                if hit is None:
                    warnings.append("comics.txt 列出的条目不存在：%s" % name[:60])
                    continue
                hit_rel, zi = hit
                if hit_rel.lower() in seen:
                    continue
                ext = file_ext(hit_rel)
                if ext not in _CBC_NESTED_EXTS:
                    warnings.append("跳过非漫画条目：%s" % hit_rel[:60])
                    continue
                seen.add(hit_rel.lower())
                jobs.append((hit_rel, zi, title))
            if not jobs:
                # 清单缺失/为空/全部失效：回退扫描 ZIP 内所有嵌套漫画（自然排序）
                if listed:
                    warnings.append("comics.txt 没有可用条目，已改为扫描压缩包内全部嵌套漫画")
                for k in sorted((v for v in members.values()
                                 if file_ext(v[0]) in _CBC_NESTED_EXTS), key=lambda v: _natural_key(v[0])):
                    rel, zi = k
                    if rel.lower() in seen:
                        continue
                    seen.add(rel.lower())
                    jobs.append((rel, zi, os.path.splitext(rel.rsplit("/", 1)[-1])[0]))
            if not jobs:
                raise RuntimeError("CBC 漫画集里没有找到 CBZ/CBR/CBT/CB7 嵌套漫画")
            entries = []
            total = 0
            for rel, zi, title in jobs:
                ext = file_ext(rel)
                mode = (zi.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    warnings.append("跳过符号链接条目：%s" % rel[:60])
                    continue
                if zi.file_size > _CBC_MAX_FILE_BYTES:
                    warnings.append("跳过过大的嵌套漫画：%s" % rel[:60])
                    continue
                target = os.path.join(dest, *rel.split("/"))
                ap_dest = os.path.abspath(dest)
                if not os.path.abspath(target).startswith(ap_dest + os.sep):
                    warnings.append("跳过越界的 CBC 条目：%s" % rel[:60])
                    continue
                try:
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                except Exception:
                    warnings.append("跳过无法落盘的 CBC 条目：%s" % rel[:60])
                    continue
                written = 0
                try:
                    with zf.open(zi) as src, open(target, "wb") as dst_f:
                        while True:
                            chunk = src.read(1024 * 1024)
                            if not chunk:
                                break
                            written += len(chunk)
                            total += len(chunk)
                            if written > _CBC_MAX_FILE_BYTES or total > _CBC_MAX_TOTAL_BYTES:
                                raise RuntimeError("CBC 漫画集体积超过安全上限，暂不处理")
                            dst_f.write(chunk)
                except RuntimeError:
                    raise
                except Exception as e:
                    warnings.append("跳过无法读取的嵌套漫画：%s" % rel[:60])
                    try:
                        os.remove(target)
                    except OSError:
                        pass
                    continue
                entries.append({"path": rel, "title": title or os.path.splitext(rel.rsplit("/", 1)[-1])[0],
                                "ext": ext})
            if not entries:
                raise RuntimeError("CBC 漫画集里没有可读取的嵌套漫画")
            manifest = {"entries": entries, "warnings": warnings}
            tmp = manifest_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(manifest, f, ensure_ascii=False)
            os.replace(tmp, manifest_path)
    except RuntimeError as e:
        shutil.rmtree(dest, ignore_errors=True)
        return "", str(e)
    except zipfile.BadZipFile:
        shutil.rmtree(dest, ignore_errors=True)
        return "", "CBC 漫画集不是有效的 ZIP 包"
    except Exception as e:
        shutil.rmtree(dest, ignore_errors=True)
        return "", "CBC 漫画集读取失败：%s" % str(e)[:100]
    _prune_comic_cache(6)
    return dest, ""


def _cbc_extract_nested(path, ext, subdir):
    """CBR/CB7 嵌套漫画解到 cbc 缓存子目录（不执行包内任何内容）。"""
    if not TOOLS["archive"]:
        raise RuntimeError("内置解压引擎缺失，无法读取 CBC 内的 %s" % ext.upper())
    os.makedirs(subdir, exist_ok=True)
    ok = False
    tried = set()
    for pw in [""] + password_candidates(path):
        if pw in tried:
            continue
        tried.add(pw)
        ok, _msg = ARCHIVE.extract(path, subdir, password=pw, timeout=600)
        if ok:
            break
        _clear_dir(subdir)
    if not ok:
        _clear_dir(subdir)
        raise RuntimeError("CBC 内嵌 %s 解压失败（密码不对或文件损坏）" % ext.upper())
    return subdir


def _cbc_list_pages(dest, manifest):
    """读取 CBC 缓存里的嵌套漫画，返回 (pages, info)。"""
    entries = manifest.get("entries") or []
    warnings = list(manifest.get("warnings") or [])
    pages = []
    cbc_pages = []
    labels = []
    multi = len(entries) > 1
    for idx, e in enumerate(entries):
        rel = _cbc_safe_name(e.get("path") or "")
        if not rel:
            continue
        full = os.path.join(dest, *rel.split("/"))
        ext = (e.get("ext") or file_ext(full)).lower()
        title = str(e.get("title") or os.path.splitext(rel.rsplit("/", 1)[-1])[0]).strip()
        try:
            if ext == "cbz":
                with zipfile.ZipFile(full) as z:
                    zinfos = [zi for zi in z.infolist()
                              if not zi.is_dir() and file_ext(zi.filename) in _IMG_EXTS]
                    if any(zi.flag_bits & 0x1 for zi in zinfos):
                        raise RuntimeError("内含加密图片条目")
                    names = sorted([zi.filename for zi in zinfos], key=_natural_key)
                page_meta = [{"ext": "cbz", "kind": "zip", "file": full, "name": n} for n in names]
            elif ext == "cbt":
                with tarfile.open(full, "r:*") as tf:
                    names = sorted([m.name for m in tf.getmembers()
                                    if m.isfile() and file_ext(m.name) in _IMG_EXTS], key=_natural_key)
                page_meta = [{"ext": "cbt", "kind": "tar", "file": full, "name": n} for n in names]
            elif ext in ("cbr", "cb7", "cba"):
                subdir = os.path.join(dest, ".nested_%s_%d" % (hashlib.md5(rel.encode("utf-8", "ignore")).hexdigest()[:10], idx))
                marker = os.path.join(subdir, ".shuge_cbc_ok")
                if not os.path.isfile(marker):
                    if os.path.isdir(subdir):
                        shutil.rmtree(subdir, ignore_errors=True)
                    _cbc_extract_nested(full, ext, subdir)
                    with open(marker, "w", encoding="utf-8") as f:
                        f.write("ok")
                names = []
                for root, _d, fs in os.walk(subdir):
                    for fn in fs:
                        if file_ext(fn) in _IMG_EXTS:
                            names.append(os.path.relpath(os.path.join(root, fn), subdir).replace("\\", "/"))
                names.sort(key=_natural_key)
                page_meta = [{"ext": ext, "kind": "cache", "cache_dir": subdir, "name": n} for n in names]
            else:
                continue
            if not page_meta:
                warnings.append("CBC 内《%s》没有图片页，已跳过" % title)
                continue
        except Exception as ex:
            warnings.append("CBC 内《%s》读取失败，已跳过：%s" % (title, str(ex)[:80]))
            continue
        for k, meta in enumerate(page_meta):
            pages.append("%d:%s" % (len(pages), meta.get("name") or ""))
            cbc_pages.append(meta)
            labels.append(("%s · 第 %d 页" % (title, k + 1)) if (multi and title) else ("第 %d 页" % (len(pages))))
    if not pages:
        raise RuntimeError("CBC 漫画集里没有可读取的图片页" + ("（%s）" % "；".join(warnings[:2]) if warnings else ""))
    return pages, {"cbc_pages": cbc_pages, "cbc_labels": labels, "warnings": warnings}


def _comic_archive_to_cache(path, ext):
    """CBR / CB7 用随包 7-Zip 解压到 data/comic_cache/<key>/ 后按图片页读取。返回 (cache_dir, err)。"""
    if not TOOLS["archive"]:
        return "", "内置解压引擎缺失，请重新下载完整绿色包"
    try:
        st = os.stat(path)
        key = hashlib.md5(("%s|%s|%s|%s" % (os.path.abspath(path), st.st_mtime, st.st_size, ext)).encode("utf-8", "ignore")).hexdigest()[:16]
    except OSError as e:
        return "", str(e)
    dest = os.path.join(COMIC_CACHE_DIR, key)
    if os.path.isdir(dest) and os.listdir(dest):
        return dest, ""
    os.makedirs(dest, exist_ok=True)
    ok = False
    tried = set()
    for pw in [""] + password_candidates(path):
        if pw in tried:
            continue
        tried.add(pw)
        ok, _msg = ARCHIVE.extract(path, dest, password=pw, timeout=600)
        if ok:
            break
        _clear_dir(dest)
    if not ok:
        _clear_dir(dest)
        try:
            os.rmdir(dest)
        except OSError:
            pass
        return "", "%s 解压失败（密码不对或文件损坏）" % ext.upper()
    # 只保留最近 4 个缓存
    _prune_comic_cache(4)
    return dest, ""


def _comic_list(path, ext=None):
    """返回 (pages, info)；pages 为页名字列表（cb7 为相对路径），info 含 pwd/cache_dir。失败抛异常。"""
    ext = (ext or file_ext(path)).lower()
    try:
        st = os.stat(path)
        ck = (os.path.abspath(path), st.st_mtime, st.st_size, ext)
    except OSError as e:
        raise RuntimeError(str(e))
    with _COMIC_LOCK:
        if ck in _COMIC_CACHE:
            return _COMIC_CACHE[ck]
    info = {"pwd": "", "cache_dir": "", "ext": ext}
    if ext == "cbz":
        try:
            with zipfile.ZipFile(path) as z:
                pages = sorted([n for n in z.namelist() if not n.endswith("/") and file_ext(n) in _IMG_EXTS], key=_natural_key)
        except Exception as e:
            raise RuntimeError("CBZ 漫画打不开：%s" % str(e)[:80])
    elif ext == "cbt":
        try:
            with tarfile.open(path, "r:*") as tf:
                pages = sorted([m.name for m in tf.getmembers() if m.isfile() and file_ext(m.name) in _IMG_EXTS], key=_natural_key)
        except Exception as e:
            raise RuntimeError("CBT 漫画打不开：%s" % str(e)[:80])
    elif ext in ("cbr", "cb7", "cba"):
        if ext == "cba":
            # ACE 能否解压取决于随包 7-Zip 是否附带 ACE 解码插件；先列条目探测，
            # 不支持时给出明确中文原因，不引入任何外部程序。
            _entries, ace_err = ARCHIVE.list_entries(path, "")
            if ace_err:
                raise RuntimeError("ACE 压缩包：随包 7-Zip 引擎未附带 ACE 解码插件，暂不支持 .cba（未引入外部程序）")
        dest, err = _comic_archive_to_cache(path, ext)
        if err:
            raise RuntimeError(err)
        pages = []
        for root, _d, fs in os.walk(dest):
            for fn in fs:
                if file_ext(fn) in _IMG_EXTS:
                    pages.append(os.path.relpath(os.path.join(root, fn), dest).replace("\\", "/"))
        pages.sort(key=_natural_key)
        info["cache_dir"] = dest
    elif ext == "cbc":
        with _CBC_LOCK:
            dest, err = _cbc_extract_to_cache(path)
            if err:
                raise RuntimeError(err)
            try:
                with open(os.path.join(dest, _CBC_MANIFEST), "r", encoding="utf-8") as f:
                    manifest = json.load(f)
            except Exception as e:
                raise RuntimeError("CBC 漫画集清单损坏：%s" % str(e)[:80])
            pages, cbc_info = _cbc_list_pages(dest, manifest)
        info.update(cbc_info)
        info["cache_dir"] = dest
    else:
        raise RuntimeError("不是漫画格式")
    if not pages:
        raise RuntimeError("漫画里没有图片（共 0 页）")
    with _COMIC_LOCK:
        _COMIC_CACHE[ck] = (pages, info)
        while len(_COMIC_CACHE) > 6:
            _COMIC_CACHE.pop(next(iter(_COMIC_CACHE)))
    return pages, info


def _comic_page(path, ext, idx):
    """返回漫画第 idx 页的 (bytes, mime)。"""
    pages, info = _comic_list(path, ext)
    if idx < 0 or idx >= len(pages):
        raise IndexError("页码越界")
    name = pages[idx]
    ext = info["ext"]
    if ext == "cbz":
        with zipfile.ZipFile(path) as z:
            data = z.read(name)
    elif ext == "cbt":
        with tarfile.open(path, "r:*") as tf:
            f = tf.extractfile(name)
            if f is None:
                raise RuntimeError("页面不存在")
            data = f.read()
    elif ext in ("cbr", "cb7", "cba"):
        fp = os.path.join(info["cache_dir"], *name.split("/"))
        with open(fp, "rb") as f:
            data = f.read()
    elif ext == "cbc":
        cbc_pages = info.get("cbc_pages") or []
        if idx < 0 or idx >= len(cbc_pages):
            raise IndexError("页码越界")
        pg = cbc_pages[idx]
        pkind = pg.get("kind")
        if pkind == "zip":
            with zipfile.ZipFile(pg["file"]) as z:
                data = z.read(pg["name"])
        elif pkind == "tar":
            with tarfile.open(pg["file"], "r:*") as tf:
                f = tf.extractfile(pg["name"])
                if f is None:
                    raise RuntimeError("页面不存在")
                data = f.read()
        elif pkind == "cache":
            fp = os.path.join(pg["cache_dir"], *pg["name"].split("/"))
            with open(fp, "rb") as f:
                data = f.read()
        else:
            raise RuntimeError("CBC 页面索引损坏")
        return data, _img_mime(pg.get("name") or "")
    else:
        raise RuntimeError("不是漫画格式")
    return data, _img_mime(name)


def _comic_toc_labels(pages, info):
    """漫画目录标题：CBC 用章节标题 + 页序号，其余用「第 N 页」。"""
    labels = info.get("cbc_labels") if isinstance(info, dict) else None
    if isinstance(labels, list) and len(labels) == len(pages):
        return labels
    return ["第 %d 页" % (i + 1) for i in range(len(pages))]


_FN_AUTHOR_RES = [
    re.compile(r"^(.+?)\s*作者\s*[:：]\s*(.+)$"),
    re.compile(r"^《(.+?)》\s*[-—–_]?\s*(?:作者\s*[:：]\s*)?(.*)$"),
    re.compile(r"^\[(?:作者)?\s*(.+?)\]\s*(.+)$"),
    re.compile(r"^(.+?)\s*[（(]\s*(?:作者\s*[:：]\s*)?([^（()）]{1,24})\s*[）)]\s*$"),
    re.compile(r"^(.+?)\s+[-—–]\s+(.{1,24})$"),
]


def parse_filename_meta(stem):
    """从文件名里认出「书名 + 作者」。只做保守解析：认不出就原样保留。返回 (title, author)。"""
    s = (stem or "").strip()
    if not s:
        return "", ""
    for i, rx in enumerate(_FN_AUTHOR_RES):
        m = rx.match(s)
        if not m:
            continue
        if i == 0:
            title, author = m.group(1).strip(), m.group(2).strip()
        elif i == 1:
            title, author = m.group(1).strip(), (m.group(2) or "").strip()
        elif i == 2:
            author, title = m.group(1).strip(), m.group(2).strip()
        elif i == 3:
            title, author = m.group(1).strip(), m.group(2).strip()
        else:
            title, author = m.group(1).strip(), m.group(2).strip()
        author = re.sub(r"\s+", " ", author).strip(" -—–_·")
        title = title.strip(" -—–_·")
        if title and len(author) <= 24 and author and not re.search(r"[\d]{4,}", author):
            return title[:200], author[:100]
        if i in (0, 1) and title:
            return title[:200], ""
    return s[:200], ""


def parse_book_item(bid, path, relpath, size, mtime):
    name = os.path.basename(path)
    ext = book_ext(name)
    info = {
        "id": bid, "relpath": relpath, "name": name, "ext": ext, "size": size, "mtime": mtime,
        "kind": expected_kind(name),
        "title": os.path.splitext(name)[0], "author": "", "series": "", "chapters": 0, "wc": 0,
        "has_cover": 0, "meta": "{}", "fp": file_fingerprint(path),
        "description": "", "publisher": "", "language": "",
    }
    try:
        if FORMATS.is_epub_container(ext):
            try:
                eb = EpubBook(path)
                try:
                    info["title"] = eb.title or info["title"]
                    info["author"] = eb.author
                    info["series"] = eb.series
                    info["publisher"] = (eb.publisher or "")[:120]
                    info["language"] = (eb.language or "")[:30]
                    info["description"] = (eb.description or "")[:2000]
                    info["chapters"] = len(eb.spine_paths)
                    info["has_cover"] = 1 if eb.cover_href else 0
                    info["meta"] = json.dumps({"cover": eb.cover_href})
                finally:
                    eb.close()
            except DRMError:
                info["meta"] = json.dumps({"broken": True, "drm": "epub"})
            except Exception:
                info["meta"] = json.dumps({"broken": True})
        elif ext == "txt":
            try:
                rule = get_book_rule(bid)
                pat = (rule.get("regex") or "").strip() or None
                text, chapters, enc = txt_analyze(path, pattern=pat)
                info["chapters"] = len(chapters)
                info["wc"] = len(text)
            except Exception:
                pass
        elif ext == "pdf":
            if _pdf_is_encrypted(path):
                info["meta"] = json.dumps({"broken": True, "drm": "pdf"})
            elif not _pdf_looks_valid(path):
                info["meta"] = json.dumps({"broken": True})
        elif ext in TEXT_READ_EXTS:
            # 新增文本文档格式：扫描时解析正文、统计章节与字数，并尝试读取内嵌标题/作者
            try:
                res = FORMATS.extract_book_text(path, ext)
                text = res.get("text") or ""
                chapters = OPS.analyze_txt(text, pattern=OPS.DEFAULT_TXT_PATTERN, chunk=TXT_CHUNK)
                info["chapters"] = len(chapters)
                info["wc"] = len(text)
                if res.get("title"):
                    info["title"] = res["title"][:200]
                if res.get("author"):
                    info["author"] = res["author"][:200]
                if res.get("series"):
                    info["series"] = res["series"][:120]
                if res.get("publisher"):
                    info["publisher"] = res["publisher"][:120]
                if res.get("language"):
                    info["language"] = res["language"][:30]
                if res.get("description"):
                    info["description"] = res["description"][:2000]
                meta = {}
                if res.get("warnings"):
                    meta["format_note"] = "；".join(res["warnings"])[:300]
                if meta:
                    info["meta"] = json.dumps(meta, ensure_ascii=False)
            except FORMATS.FormatError as e:
                msg = str(e)
                if "DRM" in msg or "加密" in msg:
                    # 加密 MOBI/AZW3 与 EPUB/PDF 同口径：标 broken + drm，读路径返回 SH-BOOK-004，
                    # 不能误报成“文件损坏”。
                    drm = "mobi" if ext in ("mobi", "prc", "pdb", "azw", "azw3") else ext
                    info["meta"] = json.dumps({"broken": True, "drm": drm, "format_error": msg[:300]}, ensure_ascii=False)
                else:
                    info["meta"] = json.dumps({"format_error": msg[:300]}, ensure_ascii=False)
            except Exception as e:
                info["meta"] = json.dumps({"format_error": str(e)[:300]}, ensure_ascii=False)
        elif ext in COMIC_EXTS:
            try:
                pages, _ci = _comic_list(path, ext)
                info["chapters"] = len(pages)
            except Exception as e:
                info["meta"] = json.dumps({"format_error": str(e)[:300]}, ensure_ascii=False)
    except Exception:
        pass
    # 文件名里常带「书名 作者：某某」：只补空着的字段，不覆盖格式内部读到的元数据
    try:
        stem = os.path.splitext(name)[0]
        cur_title = (info.get("title") or "").strip()
        if not (info.get("author") or "").strip():
            t2, a2 = parse_filename_meta(stem)
            if a2:
                info["author"] = a2
            if t2 and (not cur_title or cur_title == stem):
                info["title"] = t2
    except Exception:
        pass
    return info


def backup_db():
    """每次整理前自动备份一次数据库（保留最近 8 份），防止误删/换盘丢进度。"""
    try:
        if not os.path.isfile(DB_PATH) or os.path.getsize(DB_PATH) < 4096:
            return
        os.makedirs(BACKUP_DIR, exist_ok=True)
        dst = os.path.join(BACKUP_DIR, "library-%s.db" % time.strftime("%Y%m%d-%H%M%S"))
        if os.path.exists(dst):
            return
        src = sqlite3.connect(DB_PATH)
        out = sqlite3.connect(dst)
        try:
            src.backup(out)
        finally:
            out.close()
            src.close()
        files = sorted(f for f in os.listdir(BACKUP_DIR) if f.endswith(".db"))
        for old in files[:-8]:
            try:
                os.remove(os.path.join(BACKUP_DIR, old))
            except OSError:
                pass
    except Exception as e:
        log("SH-BACKUP-001 auto db backup failed: %s %s" % (type(e).__name__, SAFE.strip_abs_paths(str(e))))


def scan_library(force=False, started=False):
    if not lib_ready():
        return False
    if not started:
        with SCAN_LOCK:
            if SCAN["running"]:
                return False
            SCAN.update(running=True, phase="枚举文件", total=0, done=0, added=0, removed=0,
                        error="", started=time.time(), finished=0)
    try:
        backup_db()
        lib = LIB_DIR
        files = []
        for root, dirs, fs in os.walk(lib):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d != QUARANTINE_DIRNAME]
            for fn in fs:
                p = os.path.join(root, fn)
                rel = os.path.relpath(p, lib).replace("\\", "/")
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                files.append((rel, p, st.st_size, st.st_mtime))
        SCAN["total"] = len(files)
        SCAN["phase"] = "读取书目"
        conn = db()
        try:
            existing = {}
            fp_map = {}
            for r in conn.execute("SELECT relpath, id, size, mtime, COALESCE(missing,0) AS m, COALESCE(fp,'') AS fp, kind FROM books"):
                existing[r["relpath"]] = (r["id"], r["size"], r["mtime"], r["m"], r["kind"] or "")
                if r["fp"]:
                    fp_map.setdefault(r["fp"], []).append(r["id"])
            pending = []
            seen = set()
            reconnected_log = []
            ambiguous_log = []
            for rel, p, size, mtime in files:
                seen.add(rel)
                ex = existing.get(rel)
                bid = ex[0] if ex else make_id(rel)
                # 升级后新支持的格式（旧版归为 other）即使文件未变也要重新解析归类
                if ex and ex[1] == size and abs(ex[2] - mtime) < 1.0 and not force and ex[4] == expected_kind(rel):
                    if ex[3]:
                        conn.execute("UPDATE books SET missing=0 WHERE relpath=?", (rel,))
                    SCAN["done"] += 1
                    continue
                pending.append((bid, rel, p, size, mtime))
            removed = [r for r in existing if r not in seen and not existing[r][3]]
            for rel in removed:
                # 软删除：文件暂时不见了（拔盘/改名）只标记，不丢进度
                conn.execute("UPDATE books SET missing=1 WHERE relpath=? AND COALESCE(missing,0)=0", (rel,))
            SCAN["removed"] = len(removed)
            SCAN["phase"] = "解析书籍"
            results = []
            if pending:
                lock = threading.Lock()

                def work(item):
                    bid, rel, p, size, mtime = item
                    try:
                        r = parse_book_item(bid, p, rel, size, mtime)
                    except Exception:
                        r = None
                    with lock:
                        SCAN["done"] += 1
                        if SCAN["done"] % 50 == 0:
                            print("[星流书阁] 整理中 %d / %d" % (SCAN["done"], SCAN["total"]), flush=True)
                    return r

                workers = min(8, (os.cpu_count() or 4))
                with ThreadPoolExecutor(max_workers=workers) as ex:
                    for r in ex.map(work, pending):
                        if r:
                            results.append(r)
            now = time.time()
            fts_changed = []
            with DB_WRITE_LOCK:
                for r in results:
                    old = conn.execute("SELECT id FROM books WHERE id=?", (r["id"],)).fetchone()
                    if old:
                        conn.execute(
                            """UPDATE books SET relpath=?, name=?, ext=?, kind=?, size=?, mtime=?, title=?, author=?,
                               series=?, chapters=?, wc=?, has_cover=?, meta=?, missing=0, fp=?, description=?, publisher=?,
                               language=? WHERE id=?""",
                            (r["relpath"], r["name"], r["ext"], r["kind"], r["size"], r["mtime"], r["title"],
                             r["author"], r["series"], r["chapters"], r["wc"], r["has_cover"], r["meta"], r["fp"],
                             r["description"], r["publisher"], r["language"], r["id"]),
                        )
                        fts_changed.append(r["id"])
                        SCAN["added"] += 1
                        continue
                    # 稳定 ID：文件改了名 / 移动了位置，按内容指纹找回原来的记录（保留进度、标签、书签、批注）
                    # 仅当原记录的书已不在当前文件集合中（被移动/改名/暂时不见）时才继承，避免两份相同内容并存时互相覆盖
                    cand_id = None
                    if r.get("fp") and fp_map.get(r["fp"]):
                        avail = []
                        for cid in fp_map[r["fp"]]:
                            if cid != r["id"]:
                                oldr = conn.execute("SELECT relpath, title, name FROM books WHERE id=?", (cid,)).fetchone()
                                if oldr and oldr["relpath"] not in seen:
                                    avail.append((cid, oldr["relpath"], oldr["title"] or oldr["name"] or ""))
                        if avail:
                            cand_id, old_rel, old_title = avail[0]
                            if len(avail) > 1:
                                ambiguous_log.append({
                                    "id": cand_id, "title": old_title, "old": old_rel, "new": r["relpath"],
                                    "candidates": [{"id": a[0], "relpath": a[1], "title": a[2]} for a in avail[:5]],
                                    "reason": "同内容指纹有多个候选，已按第一条自动重连，请核对",
                                })
                            conn.execute(
                                """UPDATE books SET relpath=?, name=?, ext=?, kind=?, size=?, mtime=?, title=?, author=?,
                                   series=?, chapters=?, wc=?, has_cover=?, meta=?, missing=0, fp=?, description=?, publisher=?,
                                   language=? WHERE id=?""",
                                (r["relpath"], r["name"], r["ext"], r["kind"], r["size"], r["mtime"], r["title"],
                                 r["author"], r["series"], r["chapters"], r["wc"], r["has_cover"], r["meta"], r["fp"],
                                 r["description"], r["publisher"], r["language"], cand_id),
                            )
                            reconnected_log.append({"id": cand_id, "title": r["title"], "from": old_rel, "to": r["relpath"]})
                            fts_changed.append(cand_id)
                            SCAN["added"] += 1
                            continue
                    try:
                        conn.execute(
                            """INSERT INTO books (id, relpath, name, ext, kind, size, mtime, title, author, series,
                               chapters, wc, has_cover, meta, added, missing, fp, description, publisher, language)
                               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?,?,?)""",
                            (r["id"], r["relpath"], r["name"], r["ext"], r["kind"], r["size"], r["mtime"], r["title"],
                             r["author"], r["series"], r["chapters"], r["wc"], r["has_cover"], r["meta"], now,
                             r["fp"], r["description"], r["publisher"], r["language"]),
                        )
                        if r["fp"]:
                            fp_map.setdefault(r["fp"], []).append(r["id"])
                        fts_changed.append(r["id"])
                        SCAN["added"] += 1
                    except sqlite3.IntegrityError:
                        pass
                conn.commit()
        finally:
            conn.close()
        try:
            apply_auto_tag_rules_all(1)
        except Exception:
            pass
        ITERATION.record_scan_reconcile(reconnected_log, ambiguous_log, SCAN.get("removed") or 0)
        SCAN["phase"] = "完成"
        if CFG.get("fulltext", True):
            try:
                FTS.start_index(False)
            except Exception:
                pass
        return True
    except Exception as e:
        SCAN["error"] = str(e)
        SCAN["phase"] = "出错"
        log("scan error: %s" % e)
        return False
    finally:
        SCAN["running"] = False
        SCAN["finished"] = time.time()


def start_scan_async(force=False):
    if not lib_ready():
        return False
    with SCAN_LOCK:
        if SCAN["running"]:
            return False
        # 先同步占位，避免前端轮询时误以为扫描已结束（竞态）
        SCAN.update(running=True, phase="准备中", total=0, done=0, added=0, removed=0,
                    error="", started=time.time(), finished=0)
    t = threading.Thread(target=scan_library, args=(force, True), name="shuge-scan", daemon=True)
    t.start()
    return True


# --------------------------------------------------------------------------
# Calibre 只读导入 / 迁移（只读源库、不联网、可撤销；详见 SECURITY 约定）
# --------------------------------------------------------------------------
_CALIBRE_TABLES = {"books", "authors", "series", "tags", "publishers", "comments", "data",
                   "books_authors_link", "books_tags_link", "books_series_link",
                   "books_publishers_link"}


def _calibre_norm_text(s):
    return re.sub(r"[\s\-_—·.．,，:：;；()（）\[\]【】《》<>「\"'!！?？]+", "", str(s or "")).lower()


def _calibre_validate_root(raw):
    """校验 Calibre 库目录：绝对路径、真实目录、metadata.db 存在且不指向库外。返回 (root, err_code)。"""
    s = str(raw or "").strip().strip('"').strip("'")
    if not s or len(s) > 4096:
        return None, "SH-CALIBRE-001"
    if not os.path.isabs(s):
        return None, "SH-CALIBRE-001"
    try:
        root = os.path.realpath(os.path.abspath(os.path.expanduser(s)))
    except Exception:
        return None, "SH-CALIBRE-001"
    if not os.path.isdir(root):
        return None, "SH-CALIBRE-002"
    db = os.path.join(root, "metadata.db")
    if not os.path.isfile(db):
        return None, "SH-CALIBRE-002"
    try:
        db_real = os.path.realpath(db)
        if os.path.commonpath([root, db_real]) != root:
            return None, "SH-CALIBRE-002"
    except Exception:
        return None, "SH-CALIBRE-002"
    return root, None


def _calibre_open_ro(db_path):
    """只读打开 metadata.db：URI mode=ro + query_only，不写 journal/WAL/SHM，不改动源目录 mtime。"""
    uri = "file:" + urllib.parse.quote(os.path.abspath(db_path)) + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=10, check_same_thread=False)
    conn.execute("PRAGMA query_only=ON")
    conn.execute("PRAGMA temp_store=MEMORY")
    return conn


def _calibre_cols(conn, table):
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(" + table + ")").fetchall()}
    except sqlite3.Error:
        return set()


def _calibre_select(conn, table, wanted):
    """从固定 Calibre 表读取存在的列；表/列缺失时返回空列表。SQL 全部参数化，表名白名单。"""
    if table not in _CALIBRE_TABLES:
        return []
    have = _calibre_cols(conn, table)
    cols = [c for c in wanted if c in have]
    if not cols:
        return []
    sql = "SELECT " + ", ".join(cols) + " FROM " + table
    try:
        return [dict(zip(cols, r)) for r in conn.execute(sql).fetchall()]
    except sqlite3.Error:
        return []


def _calibre_join_map(link_rows, book_key, other_key, names):
    """link 表 → {book_id: [name, ...]}。"""
    out = {}
    for l in link_rows:
        bid = l.get(book_key)
        oid = l.get(other_key)
        if bid is None or oid is None:
            continue
        nm = names.get(oid)
        if nm:
            out.setdefault(bid, [])
            if nm not in out[bid]:
                out[bid].append(nm)
    return out


def _calibre_resolve_source(root, rel):
    """把 Calibre 记录里的相对路径限制在 root 内；返回 (abs, err)。拒绝绝对路径/穿越/出库符号链接。"""
    rel = str(rel or "").replace("\\", "/")
    if not rel or rel.startswith("/") or ":/" in rel:
        return None, "SH-CALIBRE-003"
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        return None, "SH-CALIBRE-003"
    cand = os.path.join(root, *parts)
    try:
        real = os.path.realpath(cand)
        if os.path.commonpath([root, real]) != root:
            return None, "SH-CALIBRE-003"
    except Exception:
        return None, "SH-CALIBRE-003"
    return real, None


def _calibre_cover_ext(data):
    """识别图片魔数；webp 额外校验 RIFF/WEBP 签名。返回扩展名或 None。"""
    if not data:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return "gif"
    if data.startswith(b"BM"):
        return "bmp"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _calibre_best_format(data_rows):
    """从同一本书的多个格式里挑一个最佳格式（epub > azw3 > mobi > pdf > txt …）。"""
    def rank(r):
        fmt = str((r.get("format") or "")).lower()
        name = str(r.get("name") or "")
        ext = file_ext(name) or fmt
        if ext not in BOOK_EXTS:
            return (99, 99)
        return (CALIBRE_FORMAT_RANK.get(ext, 20), 0)
    valid = [r for r in data_rows if file_ext(str(r.get("name") or "")) in BOOK_EXTS]
    if not valid:
        valid = list(data_rows)
    return sorted(valid, key=rank)[0]


def _calibre_read_plan(root, existing=None):
    """只读解析 metadata.db，返回 (items, total_books, err)。existing: 书库现有 [{fp,title,author}]。
    只做只读统计与查重，不复制、不写任何文件。"""
    existing = existing or []
    lib_fp = {e.get("fp") for e in existing if e.get("fp")}
    lib_key = {}
    for e in existing:
        k = _calibre_norm_text(e.get("title")) + "|" + _calibre_norm_text(e.get("author"))
        if k.strip("|"):
            lib_key.setdefault(k, e)
    batch_fp, batch_key = set(), set()

    db_path = os.path.join(root, "metadata.db")
    conn = _calibre_open_ro(db_path)
    try:
        books_rows = _calibre_select(conn, "books",
                                     ["id", "title", "series_index", "timestamp", "pubdate", "author_sort"])
        if not books_rows:
            return [], 0, "SH-CALIBRE-002"
        data_rows = _calibre_select(conn, "data", ["id", "book", "format", "name", "path", "uncompressed_size"])
        authors = {r["id"]: r.get("name") or "" for r in _calibre_select(conn, "authors", ["id", "name"])}
        series = {r["id"]: r.get("name") or "" for r in _calibre_select(conn, "series", ["id", "name"])}
        tags = {r["id"]: r.get("name") or "" for r in _calibre_select(conn, "tags", ["id", "name"])}
        pubs = {r["id"]: r.get("name") or "" for r in _calibre_select(conn, "publishers", ["id", "name"])}
        comments = {r.get("book"): OPS.strip_tags(str(r.get("text") or ""))[:2000]
                    for r in _calibre_select(conn, "comments", ["book", "text"])}
        au_link = _calibre_join_map(_calibre_select(conn, "books_authors_link", ["book", "author"]), "book", "author", authors)
        se_link = _calibre_join_map(_calibre_select(conn, "books_series_link", ["book", "series"]), "book", "series", series)
        tag_link = _calibre_join_map(_calibre_select(conn, "books_tags_link", ["book", "tag"]), "book", "tag", tags)
        pub_link = _calibre_join_map(_calibre_select(conn, "books_publishers_link", ["book", "publisher"]), "book", "publisher", pubs)

        data_by_book = {}
        for d in data_rows:
            bid = d.get("book")
            if bid is not None:
                data_by_book.setdefault(bid, []).append(d)

        items = []
        cover_names = ("cover.jpg", "cover.jpeg", "cover.png", "cover.gif", "cover.webp")
        for b in books_rows[:CALIBRE_MAX_BOOKS]:
            bid = b.get("id")
            title = str(b.get("title") or "").strip() or "未命名"
            author = " / ".join(au_link.get(bid, []))
            series_name = (se_link.get(bid, [""]) or [""])[0]
            ctags = tag_link.get(bid, [])[:30]
            publisher = (pub_link.get(bid, [""]) or [""])[0]
            description = comments.get(bid, "")
            pubdate = str(b.get("pubdate") or b.get("timestamp") or "").strip()
            series_index = b.get("series_index")
            d = _calibre_best_format(data_by_book.get(bid, []))
            item = {
                "calibre_id": bid, "title": title, "author": author, "series": series_name,
                "series_index": series_index, "tags": ctags, "description": description,
                "publisher": publisher, "pubdate": pubdate, "format": "", "size": 0,
                "source_name": "", "source_rel": "", "abs": "", "abs_cover": "",
                "action": "skip_invalid", "reason": "", "fp": "", "target_name": "", "cover_found": False,
            }
            if d is None:
                item["reason"] = "Calibre 记录里没有可用的电子书文件"
                items.append(item)
                continue
            fmt = str(d.get("format") or "").lower()
            src_name = str(d.get("name") or "").strip()
            ext = file_ext(src_name) or fmt
            item["format"] = ext
            if ext not in BOOK_EXTS:
                item["reason"] = "不支持的格式：%s" % (ext or "未知")
                items.append(item)
                continue
            sub = str(d.get("path") or "").strip()
            rel = posixpath.join(sub, src_name) if sub else src_name
            item["source_rel"] = rel
            abs_path, err = _calibre_resolve_source(root, rel)
            if err:
                item["reason"] = "文件路径不安全（穿越或指向库外），已跳过"
                items.append(item)
                continue
            if not os.path.isfile(abs_path):
                item["reason"] = "源文件缺失"
                items.append(item)
                continue
            try:
                size = int(d.get("uncompressed_size") or 0) or os.path.getsize(abs_path)
            except OSError:
                size = 0
            if size <= 0:
                item["reason"] = "文件大小为 0，已跳过"
                items.append(item)
                continue
            if size > CALIBRE_MAX_FILE_BYTES:
                item["reason"] = "单文件超过 600MB 上限，已跳过"
                items.append(item)
                continue
            fp = file_fingerprint(abs_path)
            item["size"] = size
            item["abs"] = abs_path
            item["fp"] = fp
            # 封面存在性（预览阶段只探测，不复制；魔数与大小在导入时再校验）
            cover_abs = ""
            book_dir = os.path.dirname(abs_path)
            for cn in cover_names:
                cp = os.path.join(book_dir, cn)
                rc, cerr = _calibre_resolve_source(root, os.path.relpath(cp, root))
                if cerr or not os.path.isfile(rc):
                    continue
                try:
                    if os.path.getsize(rc) > CALIBRE_MAX_COVER_BYTES:
                        continue
                    with open(rc, "rb") as f:
                        head = f.read(16)
                    if _calibre_cover_ext(head):
                        cover_abs = rc
                        break
                except OSError:
                    continue
            item["cover_found"] = bool(cover_abs)
            item["abs_cover"] = cover_abs
            # 目标文件名（安全字符，不含绝对路径）
            stem = OPS.safe_filename_part(title, 90) or "未命名"
            if author:
                stem = stem + " - " + OPS.safe_filename_part(author, 50)
            item["target_name"] = stem + "." + ext
            # 双重查重：内容指纹 + 规范化标题+作者；覆盖书库现有与本批内
            key = _calibre_norm_text(title) + "|" + _calibre_norm_text(author)
            dup = ""
            if fp and fp in lib_fp:
                dup = "书库已有相同内容"
            elif fp and fp in batch_fp:
                dup = "本批内重复（相同内容）"
            elif key.strip("|") and key in lib_key:
                dup = "书库已有同名同作者"
            elif key.strip("|") and key in batch_key:
                dup = "本批内重复（同名同作者）"
            if dup:
                item["action"] = "skip_duplicate"
                item["reason"] = dup
            else:
                item["action"] = "import"
                if fp:
                    batch_fp.add(fp)
                if key.strip("|"):
                    batch_key.add(key)
            items.append(item)
    finally:
        conn.close()
    return items, len(books_rows), None


def _calibre_load_batches():
    try:
        if os.path.isfile(CALIBRE_UNDO_PATH):
            with open(CALIBRE_UNDO_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
    except Exception:
        pass
    return []


def _calibre_save_batches(batches):
    batches = list(batches)[:CALIBRE_KEEP_BATCHES]
    os.makedirs(os.path.dirname(CALIBRE_UNDO_PATH), exist_ok=True)
    tmp = CALIBRE_UNDO_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(batches, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CALIBRE_UNDO_PATH)


# ---------- 批量元数据编辑辅助 ----------
def _meta_load_batches():
    try:
        if os.path.isfile(META_UNDO_PATH):
            with open(META_UNDO_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
    except Exception:
        pass
    return []


def _meta_save_batches(batches):
    batches = list(batches)[:META_KEEP_BATCHES]
    os.makedirs(os.path.dirname(META_UNDO_PATH), exist_ok=True)
    tmp = META_UNDO_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(batches, f, ensure_ascii=False, indent=2)
    os.replace(tmp, META_UNDO_PATH)


def _meta_parse_index(v):
    """解析系列序号：接受整数 / 一位小数 / 数字字符串；返回规范化字符串，非法返回 None；空值返回 ''。"""
    if isinstance(v, bool):
        return None
    if v is None:
        return ""
    if isinstance(v, (int, float)):
        fv = float(v)
    elif isinstance(v, str):
        s = v.strip()
        if not s:
            return ""
        try:
            fv = float(s)
        except Exception:
            return None
    else:
        return None
    if not math.isfinite(fv) or fv < 0:
        return None
    if abs(fv - round(fv, 1)) > 1e-9:
        return None
    return ("%g" % round(fv, 1))


def _meta_clean_fields(raw):
    """校验并规范化 fields。返回 (clean, err)；err 为 (code, message)。clean 仅含本次提供的键。"""
    if not isinstance(raw, dict):
        return None, ("SH-META-001", "fields 必须是对象")
    clean = {}
    allowed = set(META_TEXT_LIMITS) | {"series_index", "tags"}
    for k, v in raw.items():
        if k not in allowed:
            return None, ("SH-META-001", "不支持的字段：%s" % k)
        if k in META_TEXT_LIMITS:
            if v is None:
                clean[k] = ""
                continue
            if not isinstance(v, str):
                return None, ("SH-META-002", "%s 必须是文字" % k)
            s = v.strip()
            if len(s) > META_TEXT_LIMITS[k]:
                return None, ("SH-META-002", "%s 过长（最多 %d 字）" % (k, META_TEXT_LIMITS[k]))
            clean[k] = s
        elif k == "series_index":
            if v == "":
                clean[k] = ""
                continue
            idx = _meta_parse_index(v)
            if idx is None:
                return None, ("SH-META-002", "系列序号必须是不小于 0 的数字（可带一位小数）")
            clean[k] = idx
        else:  # tags
            if v is None:
                clean[k] = []
                continue
            if not isinstance(v, list):
                return None, ("SH-META-002", "tags 必须是数组")
            tags = []
            seen = set()
            for t in v:
                if not isinstance(t, str):
                    return None, ("SH-META-002", "标签必须是文字")
                t = t.strip()
                if not t or t in seen:
                    continue
                if len(t) > META_TAG_LEN:
                    return None, ("SH-META-002", "标签过长（最多 %d 字）" % META_TAG_LEN)
                seen.add(t)
                tags.append(t)
            if len(tags) > META_TAGS_MAX:
                return None, ("SH-META-002", "标签最多 %d 个" % META_TAGS_MAX)
            clean[k] = tags
    return clean, None


def _calibre_existing_books(conn):
    """书库现有书目（用于查重）：fp + 标题/作者。"""
    rows = conn.execute(
        "SELECT id, fp, title, author, relpath FROM books WHERE COALESCE(missing,0)=0").fetchall()
    return [{"id": r["id"], "fp": r["fp"] or "", "title": r["title"] or "",
             "author": r["author"] or "", "relpath": r["relpath"]} for r in rows]


def _calibre_public_item(it):
    """返回给前端的条目：剥离本机绝对路径与内部字段。"""
    return {
        "calibre_id": it.get("calibre_id"), "title": it.get("title"), "author": it.get("author"),
        "series": it.get("series"), "series_index": it.get("series_index"), "tags": it.get("tags"),
        "description": it.get("description"), "publisher": it.get("publisher"),
        "pubdate": it.get("pubdate"), "format": it.get("format"), "size": it.get("size"),
        "action": it.get("action"), "reason": it.get("reason"), "target_name": it.get("target_name"),
        "cover_found": bool(it.get("cover_found")),
    }


def _calibre_summary(items):
    new = [i for i in items if i["action"] == "import"]
    dup = [i for i in items if i["action"] == "skip_duplicate"]
    invalid = [i for i in items if i["action"] == "skip_invalid"]
    return {"total": len(items), "new": len(new), "dup": len(dup), "invalid": len(invalid),
            "bytes": sum(i["size"] for i in new)}

# --------------------------------------------------------------------------
def _safe_name(s):
    s = re.sub(r'[\\/:*?"<>|\r\n]+', "_", s).strip(" .")
    return s[:80] or "archive"


MAX_EXTRACT_BYTES = 512 * 1024 * 1024   # 解压实际写出字节上限（防头部失真/zip bomb）
MAX_EXTRACT_FILES = 4000


def _zip_limits_ok(infos):
    tot = 0
    cnt = 0
    for i in infos:
        if i.is_dir():
            continue
        cnt += 1
        tot += i.file_size
        if cnt > MAX_EXTRACT_FILES or tot > MAX_EXTRACT_BYTES:
            return False, tot, cnt
    return True, tot, cnt


def _dir_limits_ok(dest):
    total = 0
    count = 0
    for root, dirs, fs in os.walk(dest):
        for fn in fs:
            count += 1
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
            if count > MAX_EXTRACT_FILES or total > MAX_EXTRACT_BYTES:
                return False
    return True


def archive_list(path):
    ext = archive_ext(path)
    out = {"entries": [], "encrypted": False, "count": 0, "note": "", "tree": []}
    if ext == "zip":
        try:
            with zipfile.ZipFile(path) as z:
                infos = z.infolist()
                out["encrypted"] = any(i.flag_bits & 0x1 for i in infos)
                for i in infos:
                    out["entries"].append({"name": i.filename, "size": i.file_size, "dir": i.is_dir()})
                out["count"] = len(infos)
                # 嵌套树状预览（zip 内嵌 zip 递归展开，最多 2 层）
                tree = []

                def walk_zip(zf, prefix, depth):
                    if len(tree) >= 250 or depth > 2:
                        return
                    for i in zf.infolist():
                        if i.is_dir() or i.filename.endswith("/"):
                            continue
                        if len(tree) >= 250:
                            return
                        tree.append({"name": prefix + i.filename, "size": i.file_size, "depth": depth,
                                     "nested": is_archive_name(i.filename)})
                        if depth < 2 and file_ext(i.filename) == "zip" and i.file_size < 200 * 1024 * 1024:
                            try:
                                data = zf.read(i)
                                with zipfile.ZipFile(io.BytesIO(data)) as z2:
                                    walk_zip(z2, prefix + i.filename + " › ", depth + 1)
                            except Exception:
                                pass

                walk_zip(z, "", 0)
                out["tree"] = tree
        except Exception as e:
            out["note"] = str(e)
    elif ext in ("rar", "7z"):
        # RAR / 7Z 统一由随包 7-Zip 引擎读取（支持加密、固实、RAR5 等）
        if not TOOLS["archive"]:
            out["note"] = "内置解压引擎缺失，请重新下载完整绿色包"
        else:
            entries = []
            err = ""
            for pw in [""] + password_candidates(path):
                entries, err = ARCHIVE.list_entries(path, pw)
                if not err:
                    break
                entries = []
            if err:
                out["note"] = err
            else:
                out["entries"] = [{"name": e["name"], "size": e["size"], "dir": bool(e["dir"])}
                                  for e in entries[:2000]]
                out["count"] = len(entries)
                out["encrypted"] = any(bool(e.get("encrypted")) for e in entries)
                out["tree"] = [{"name": e["name"], "size": e["size"], "depth": 0,
                                "nested": (not e["dir"]) and is_archive_name(e["name"])}
                               for e in entries[:250] if not e["dir"]]
    elif ext in ("tar", "tar.gz", "tar.bz2", "tar.xz", "gz", "bz2", "xz"):
        # 标准库可直接读取 tar / tar.gz / tar.bz2 / tar.xz；单文件 gz/bz2/xz 显示为一条记录
        try:
            with tarfile.open(path, "r:*") as tf:
                members = tf.getmembers()
                for m in members[:2000]:
                    out["entries"].append({"name": m.name, "size": m.size, "dir": m.isdir()})
                out["count"] = len(members)
                out["tree"] = [{"name": m.name, "size": m.size, "depth": 0, "nested": is_archive_name(m.name)}
                               for m in members[:250] if not m.isdir()]
        except Exception:
            if ext in ("tar", "tar.gz", "tar.bz2", "tar.xz"):
                out["note"] = "tar 归档读取失败，文件可能损坏"
            else:
                name = strip_archive_suffix(path)
                out["entries"] = [{"name": name, "size": 0, "dir": False}]
                out["count"] = 1
                out["tree"] = [{"name": name, "size": 0, "depth": 0, "nested": is_archive_name(name)}]
    else:
        out["note"] = "不支持的压缩包类型"
    return out


def _bundle_extract(archive, dest, pwd=""):
    """调用随包 7-Zip 解压，并做解压后目录上限检查。"""
    ok, msg = ARCHIVE.extract(archive, dest, password=pwd, timeout=600)
    if not ok:
        return False, msg
    if not _dir_limits_ok(dest):
        _clear_dir(dest)
        return False, "超过解压安全上限（文件过多或过大）"
    return True, msg


def _zip_extract_py(archive, dest, pwd="123"):
    os.makedirs(dest, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        ok_lim, tot, cnt = _zip_limits_ok(infos)
        if not ok_lim:
            raise ValueError("压缩包超过解压安全上限（%d 个文件 / %.1f GB）" % (cnt, tot / 1073741824.0))
        encrypted = any(i.flag_bits & 0x1 for i in infos)
        pwb = pwd.encode("utf-8") if encrypted else None
        written = 0
        base_abs = os.path.abspath(dest)
        for i in infos:
            # 防目录穿越（含 Windows 盘符相对路径 C:evil 与符号链接逃逸路径）
            name = i.filename.replace("\\", "/")
            parts = [x for x in name.split("/") if x not in ("", ".")]
            if name.startswith("/") or not parts or ".." in parts or re.match(r"^[A-Za-z]:", parts[0]):
                continue
            target = os.path.abspath(os.path.join(base_abs, *parts))
            try:
                if os.path.commonpath([base_abs, target]) != base_abs:
                    continue
            except ValueError:
                continue
            if i.is_dir() or name.endswith("/"):
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            src = z.open(i, pwd=pwb) if pwb else z.open(i)
            tmp = target + ".shuge_part"
            try:
                with src, open(tmp, "wb") as out:
                    while True:
                        chunk = src.read(1024 * 256)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > MAX_EXTRACT_BYTES:
                            raise ValueError("解压超过安全上限（总大小）")
                        out.write(chunk)
                os.replace(tmp, target)
            except Exception:
                try:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                except OSError:
                    pass
                raise
    return True


def _tar_extract_py(archive, dest):
    """用标准库解压 tar / tar.gz / tar.bz2 / tar.xz，防目录穿越与解压炸弹。"""
    os.makedirs(dest, exist_ok=True)
    written = 0
    count = 0
    try:
        with tarfile.open(archive, "r:*") as tf:
            for m in tf.getmembers():
                if m.isdir():
                    continue
                if not m.isfile():
                    continue  # 跳过符号链接/设备等特殊条目
                name = m.name.replace("\\", "/")
                parts = [x for x in name.split("/") if x not in ("", ".")]
                if not parts or ".." in parts or name.startswith("/"):
                    continue
                if re.match(r"^[A-Za-z]:", parts[0]):
                    continue
                count += 1
                if count > MAX_EXTRACT_FILES:
                    raise ValueError("压缩包文件数超过安全上限（%d）" % MAX_EXTRACT_FILES)
                target = os.path.join(dest, *parts)
                base_abs = os.path.abspath(dest)
                target_abs = os.path.abspath(target)
                try:
                    if os.path.commonpath([base_abs, target_abs]) != base_abs:
                        continue
                except ValueError:
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                src = tf.extractfile(m)
                if src is None:
                    continue
                tmp = target + ".shuge_part"
                try:
                    with src, open(tmp, "wb") as out:
                        while True:
                            chunk = src.read(1024 * 256)
                            if not chunk:
                                break
                            written += len(chunk)
                            if written > MAX_EXTRACT_BYTES:
                                raise ValueError("解压超过安全上限（总大小）")
                            out.write(chunk)
                    os.replace(tmp, target)
                except Exception:
                    try:
                        if os.path.exists(tmp):
                            os.remove(tmp)
                    except OSError:
                        pass
                    raise
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("tar 解压失败：%s" % str(e)[:120])
    return True


def _single_decompress_py(archive, dest, ext):
    """解压单文件 .gz / .bz2 / .xz（输出到 dest/<去掉后缀的文件名>）。"""
    os.makedirs(dest, exist_ok=True)
    name = strip_archive_suffix(archive)
    if not name:
        name = "decompressed"
    target = os.path.join(dest, name)
    opener = {"gz": gzip.open, "bz2": bz2.open, "xz": lzma.open}.get(ext)
    if opener is None:
        raise ValueError("不支持的压缩类型：%s" % ext)
    written = 0
    tmp = target + ".shuge_part"
    try:
        with opener(archive, "rb") as src, open(tmp, "wb") as out:
            while True:
                chunk = src.read(1024 * 256)
                if not chunk:
                    break
                written += len(chunk)
                if written > MAX_EXTRACT_BYTES:
                    raise ValueError("解压超过安全上限（总大小）")
                out.write(chunk)
        os.replace(tmp, target)
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise
    return True


DEFAULT_EXPORT_TEMPLATE = {
    "id": "classic",
    "name": "经典书摘卡（默认）",
    "header_md": "# {{book_title}} · 批注笔记",
    "header_html": "{{book_title}}",
    "subtitle_html": "星流书阁 · 批注笔记 · 共 {{count}} 条 · 导出于 {{date}}",
    "footer_html": "由 星流书阁 本地书库 导出 · 仅保存在本机",
    "fields": ["book", "author", "chapter", "quote", "note", "color", "pct", "time"],
    "colors": {"yellow": "黄", "green": "绿", "blue": "蓝", "pink": "粉", "purple": "紫", "underline": "下划线"},
}
EXPORT_FIELDS = ["book", "author", "chapter", "quote", "note", "color", "pct", "time"]


def clean_export_template(tpl, index=0):
    """校验并规范化导出模板（规则包 / 用户自定义）。"""
    if not isinstance(tpl, dict):
        return None
    name = str(tpl.get("name") or ("导出模板 %d" % (index + 1))).strip()[:60] or "导出模板"
    tid = re.sub(r"[^A-Za-z0-9_\-]+", "_", str(tpl.get("id") or "")).strip("_")[:40]
    if not tid:
        tid = "tpl_" + hashlib.md5((name + str(tpl.get("header_md") or "")).encode("utf-8")).hexdigest()[:8]
    fields_in = tpl.get("fields")
    if isinstance(fields_in, list) and fields_in:
        fields = [f for f in EXPORT_FIELDS if f in fields_in]
    elif isinstance(fields_in, list):
        fields = []
    else:
        fields = list(EXPORT_FIELDS)
    colors = {"yellow": "黄", "green": "绿", "blue": "蓝", "pink": "粉", "purple": "紫", "underline": "下划线"}
    if isinstance(tpl.get("colors"), dict):
        for k in list(colors.keys()):
            v = str(tpl["colors"].get(k) or "").strip()[:12]
            if v:
                colors[k] = v
    out = {
        "id": tid, "name": name,
        "header_md": str(tpl.get("header_md") if tpl.get("header_md") is not None else "{{book_title}}")[:300],
        "header_html": str(tpl.get("header_html") if tpl.get("header_html") is not None else "{{book_title}}")[:300],
        "subtitle_html": str(tpl.get("subtitle_html") if tpl.get("subtitle_html") is not None else "共 {{count}} 条 · 导出于 {{date}}")[:300],
        "footer_html": str(tpl.get("footer_html") if tpl.get("footer_html") is not None else "由 星流书阁 本地书库 导出")[:300],
        "fields": fields, "colors": colors,
    }
    return out


def load_user_export_templates():
    out = []
    try:
        if os.path.isfile(EXPORT_TEMPLATES_PATH):
            data = json.load(open(EXPORT_TEMPLATES_PATH, "r", encoding="utf-8"))
            items = data if isinstance(data, list) else (data.get("templates") if isinstance(data, dict) else [])
            if isinstance(items, list):
                for i, x in enumerate(items[:30]):
                    c = clean_export_template(x, i)
                    if c:
                        out.append(c)
    except Exception:
        pass
    return out


def save_user_export_templates(templates):
    os.makedirs(DATA_DIR, exist_ok=True)
    clean = []
    for i, x in enumerate((templates or [])[:30]):
        c = clean_export_template(x, i)
        if c and c["id"] != "classic":
            clean.append(c)
    tmp = EXPORT_TEMPLATES_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"templates": clean}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, EXPORT_TEMPLATES_PATH)
    return clean


def all_export_templates():
    seen = {"classic"}
    out = [clean_export_template(DEFAULT_EXPORT_TEMPLATE)]
    for t in load_user_export_templates():
        if t["id"] not in seen:
            seen.add(t["id"]); out.append(t)
    for pack in load_rule_packs():
        et = pack.get("export_templates")
        lst = []
        if isinstance(et, list):
            lst = et
        elif isinstance(et, dict):
            for k, v in et.items():
                if isinstance(v, dict):
                    vv = dict(v); vv.setdefault("id", k); vv.setdefault("name", str(v.get("name") or k)); lst.append(vv)
                elif isinstance(v, str) and ("{{" in v or "#" in v):
                    lst.append({"id": k, "name": str(pack.get("name") or k) + " · " + k, "header_md": v})
                    if "html" in k.lower():
                        lst.append({"id": k + "_html", "name": str(pack.get("name") or k) + " · HTML", "header_html": v})
        for i, raw in enumerate(lst[:10]):
            c = clean_export_template(raw, i)
            if c and c["id"] not in seen:
                seen.add(c["id"]); out.append(c)
    return out


def get_active_export_template():
    try:
        want = str(CFG.get("export_template") or "classic")
        for t in all_export_templates():
            if t["id"] == want:
                return t
    except Exception:
        pass
    return clean_export_template(DEFAULT_EXPORT_TEMPLATE)


def _tpl_expand(s, ctx):
    out = str(s or "")
    for k, v in (ctx or {}).items():
        out = out.replace("{{" + k + "}}", str(v if v is not None else ""))
    return out


def _rule_matches_book(rule, book):
    """自动标签规则：match_type=format（支持逗号分隔、通配符 *）/ author（包含或通配符）。"""
    typ = str(rule.get("match_type") or "format").lower()
    pat = str(rule.get("pattern") or "").strip()
    if not pat:
        return False
    if typ == "format":
        ext = str(book.get("ext") or "").lower()
        for part in [p.strip().lower() for p in pat.replace("，", ",").split(",") if p.strip()]:
            if part == "*" or part == ext or fnmatch.fnmatchcase(ext, part):
                return True
        return False
    if typ == "author":
        author = str(book.get("author") or "").strip().lower()
        if not author:
            return False
        if any(ch in pat for ch in "*?["):
            return fnmatch.fnmatchcase(author, pat.lower())
        return pat.lower() in author
    return False


def convert_file_to_epub(src, outpath, ext, title, author="", pattern=None, prefer_calibre=None):
    """将 MOBI/AZW3/TXT 等内置可解析格式转换为标准 EPUB3。

    完全使用星流书阁内置解析器与 EPUB 生成器，不调用 Calibre / LibreOffice，
    白板机离线也能完成转换。返回 (converted_by, warnings)。"""
    ext = str(ext or "").lower()
    warnings = []
    if ext == "txt":
        text, chapters, enc = txt_analyze(src, pattern=pattern or None)
    elif ext in TEXT_READ_EXTS:
        try:
            res = FORMATS.extract_book_text(src, ext)
        except FORMATS.FormatError as e:
            raise ValueError(str(e))
        text = res.get("text") or ""
        warnings.extend(res.get("warnings") or [])
        if not text.strip():
            raise ValueError("没有提取到可转换的正文")
        title = title or (res.get("title") or "")
        if res.get("author") and not author:
            author = res.get("author") or ""
    else:
        raise ValueError("星流书阁内置转换器不支持 .%s 格式（无需安装外部软件；可先另存为 EPUB/TXT）" % ext.upper())
    if not str(text or "").strip():
        raise ValueError("正文为空，无法转换")
    OPS.txt_to_epub(text, outpath, title or "未命名", author or "", pattern=pattern or None)
    return "builtin", warnings


def apply_auto_tag_rules_all(uid=1):
    """按自动标签规则给书籍补标签；只增不删（不会移除用户手动标签）。"""
    try:
        conn = db()
        changed = 0
        try:
            rules = [dict(r) for r in conn.execute(
                "SELECT id, match_type, pattern, tag FROM auto_tag_rules WHERE user_id=? ORDER BY id", (uid,)).fetchall()]
            if not rules:
                return 0
            books = [dict(r) for r in conn.execute(
                "SELECT id, ext, author FROM books WHERE COALESCE(missing,0)=0 AND kind='book'").fetchall()]
            for b in books:
                add = []
                for r in rules:
                    tag = str(r.get("tag") or "").strip()
                    if tag and tag not in add and _rule_matches_book(r, b):
                        add.append(tag)
                if not add:
                    continue
                st = conn.execute("SELECT tags FROM user_book_state WHERE user_id=? AND book_id=?", (uid, b["id"])).fetchone()
                try:
                    tags = json.loads(st["tags"]) if st and st["tags"] else []
                except Exception:
                    tags = []
                if not isinstance(tags, list):
                    tags = []
                new_tags = list(tags)
                for t in add:
                    if t not in new_tags:
                        new_tags.append(t)
                if new_tags == tags:
                    continue
                if st:
                    conn.execute("UPDATE user_book_state SET tags=? WHERE user_id=? AND book_id=?",
                                 (json.dumps(new_tags, ensure_ascii=False), uid, b["id"]))
                else:
                    conn.execute("INSERT INTO user_book_state (user_id, book_id, status, fav, tags, cur, pct, last_read) VALUES (?,?,'unread',0,?,0,0,0)",
                                 (uid, b["id"], json.dumps(new_tags, ensure_ascii=False)))
                changed += 1
            conn.commit()
            return changed
        finally:
            conn.close()
    except Exception as e:
        log("apply_auto_tag_rules_all failed: %s" % e)
        return 0


def load_rule_packs():
    """规则包（data/rules/*.json）：可携带 TEXT 分章规则、解压密码、导出模板等。"""
    out = []
    try:
        if os.path.isdir(RULES_DIR):
            for fn in sorted(os.listdir(RULES_DIR)):
                if not fn.endswith(".json"):
                    continue
                try:
                    with open(os.path.join(RULES_DIR, fn), "r", encoding="utf-8") as f:
                        pack = json.load(f)
                    if isinstance(pack, dict):
                        pack["_id"] = fn[:-5]
                        out.append(pack)
                except Exception:
                    continue
    except Exception:
        pass
    return out


def save_rule_pack(pack):
    if not isinstance(pack, dict):
        raise ValueError("规则包必须是 JSON 对象")
    raw_name = str(pack.get("name") or ("rule_" + str(int(time.time()))))
    name = re.sub(r"[^A-Za-z0-9_\-]+", "_", raw_name).strip("_")
    if not name:
        name = "pack_" + hashlib.md5(raw_name.encode("utf-8")).hexdigest()[:8]
    name = name[:40] or ("rule_" + str(int(time.time())))
    clean = {"name": str(pack.get("name") or name)[:60]}
    if isinstance(pack.get("txt_rules"), list):
        rules = []
        for x in pack["txt_rules"]:
            if not isinstance(x, dict) or not x.get("regex"):
                continue
            rx = str(x.get("regex"))[:_RULE_REGEX_MAX_LEN]
            validate_rule_regex(rx)  # 编译 + ReDoS 预检，不合法/有风险直接抛 ValueError(SH-RULE-001)
            rules.append({"name": str(x.get("name") or "")[:40], "regex": rx})
            if len(rules) >= 20:
                break
        clean["txt_rules"] = rules
    if isinstance(pack.get("passwords"), list):
        clean["passwords"] = [str(x)[:60] for x in pack["passwords"] if str(x).strip()][:200]
    if "export_templates" in pack:
        raw_et = pack.get("export_templates")
        tpls = []
        if isinstance(raw_et, list):
            tpls = raw_et
        elif isinstance(raw_et, dict):
            for k, v in raw_et.items():
                if isinstance(v, dict):
                    vv = dict(v); vv.setdefault("id", k); tpls.append(vv)
                elif isinstance(v, str):
                    tpls.append({"id": k, "name": k, "header_md": v})
        cleaned_tpls = []
        for i, x in enumerate(tpls[:10]):
            c = clean_export_template(x, i)
            if c:
                cleaned_tpls.append(c)
        if cleaned_tpls:
            clean["export_templates"] = cleaned_tpls
    os.makedirs(RULES_DIR, exist_ok=True)
    with open(os.path.join(RULES_DIR, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(clean, f, ensure_ascii=False, indent=2)
    return name


def delete_rule_pack(pack_id):
    pid = re.sub(r"[^A-Za-z0-9_\-]+", "", str(pack_id or ""))
    p = os.path.join(RULES_DIR, pid + ".json")
    if pid and os.path.isfile(p):
        os.remove(p)
        return True
    return False


def all_txt_rule_presets():
    presets = list(OPS.TXT_RULE_PRESETS)
    seen = {p["id"] for p in presets}
    for pack in load_rule_packs():
        for x in (pack.get("txt_rules") or []):
            rx = str(x.get("regex") or "")
            nm = str(x.get("name") or "规则")
            if not rx:
                continue
            pid = "pack_" + hashlib.md5(rx.encode()).hexdigest()[:8]
            if pid not in seen:
                seen.add(pid)
                presets.append({"id": pid, "name": nm + "（规则包）", "regex": rx})
    return presets


def load_password_dict():
    """读取用户维护的密码字典（data/password_dict.txt，一行一个）+ 规则包里的 passwords。"""
    out = []
    try:
        if os.path.isfile(PASSWORD_DICT_PATH):
            with open(PASSWORD_DICT_PATH, "r", encoding="utf-8", errors="ignore") as f:
                for ln in f:
                    ln = ln.strip()
                    if ln and not ln.startswith("#") and len(ln) <= 60 and ln not in out:
                        out.append(ln)
    except Exception:
        pass
    try:
        for pack in load_rule_packs():
            for p in (pack.get("passwords") or []):
                p = str(p).strip()
                if p and len(p) <= 60 and p not in out:
                    out.append(p)
    except Exception:
        pass
    return out


def save_password_dict(lines):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(PASSWORD_DICT_PATH, "w", encoding="utf-8") as f:
        f.write("# 星流书阁解压密码字典：一行一个密码，以 # 开头是注释\n")
        for ln in lines:
            ln = str(ln).strip()
            if ln:
                f.write(ln + "\n")


def password_candidates(archive, extra=None):
    """从文件名里推断解压密码 + 密码字典 + 常见默认密码，按优先级去重返回。"""
    base = os.path.splitext(os.path.basename(archive))[0]
    cands = []
    for m in re.finditer(r"(?:解压码|解压密码|密码|密)\s*[:：]?\s*([^\s（）()\[\]【】]+)", base):
        seg = m.group(1).strip()
        if not seg:
            continue
        seg2 = re.split(r"需|获取|请", seg)[0].strip() or seg
        m2 = re.match(r"[0-9A-Za-z]+", seg2)
        if m2 and m2.group(0) != seg2 and len(seg2) > 14:
            cands.append(m2.group(0))
            cands.append(seg2)
        else:
            cands.append(seg2)
            if m2 and m2.group(0) != seg2:
                cands.append(m2.group(0))
    low = base.lower()
    for tok in ("yuri", "123", "1234", "12345", "123456"):
        if tok in low:
            cands.append(tok)
    if extra:
        cands.extend(extra)
    cands.extend(load_password_dict())
    cands.extend(["123", "yuri", "123456", "1234", "yuri123"])
    out = []
    for c in cands:
        c = (c or "").strip()
        if c and c != "-" and c not in out and len(c) <= 60:
            out.append(c)
    return out


def _clear_dir(dest):
    if os.path.isdir(dest):
        for nm in os.listdir(dest):
            p = os.path.join(dest, nm)
            try:
                if os.path.isdir(p):
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    os.remove(p)
            except OSError:
                pass


def _try_zip_py(archive, dest, pwds, log):
    try:
        _zip_extract_py(archive, dest, pwd="")
        log.append("zipfile 解压成功（无密码）")
        return True
    except Exception:
        _clear_dir(dest)
    for pw in pwds:
        try:
            _zip_extract_py(archive, dest, pwd=pw)
            log.append("zipfile 解压成功（密码：%s）" % pw)
            return True
        except Exception:
            _clear_dir(dest)
    return False


def _try_bundle(archive, dest, pwds, log):
    if not TOOLS["archive"]:
        return False
    seen = set()
    for pw in [""] + list(pwds):
        if pw in seen:
            continue
        seen.add(pw)
        ok, msg = _bundle_extract(archive, dest, pwd=pw)
        if ok:
            log.append("内置 7-Zip 解压成功" + ("（密码：%s）" % pw if pw else "（无密码）"))
            return True
        _clear_dir(dest)
    return False


def extract_archive_file(archive, dest, nested=True, log=None, depth=0, extra_pwds=None):
    """解压单个压缩包到 dest（自动尝试多个密码）；支持嵌套压缩包递归展开。返回解出的文件列表。"""
    if log is None:
        log = []
    ext = archive_ext(archive)
    os.makedirs(dest, exist_ok=True)
    name = os.path.basename(archive)
    pwds = password_candidates(archive, extra_pwds)
    ok = False
    if ext in ("tar", "tar.gz", "tar.bz2", "tar.xz"):
        try:
            ok = _tar_extract_py(archive, dest)
            if ok:
                log.append("tar 归档解压成功（同包内文件已展开）")
        except Exception as e:
            log.append("tar 解压失败：%s" % str(e)[:120])
            _clear_dir(dest)
        if not ok:
            ok = _try_bundle(archive, dest, pwds, log)
    elif ext in ("gz", "bz2", "xz"):
        # 可能是 tar.gz 之类被改了扩展名：先按 tar 尝试，再按单文件解压
        try:
            if tarfile.is_tarfile(archive):
                ok = _tar_extract_py(archive, dest)
                if ok:
                    log.append("tar 归档解压成功")
            else:
                ok = _single_decompress_py(archive, dest, ext)
                if ok:
                    log.append("%s 解压成功" % ext)
        except Exception as e:
            log.append("%s 解压失败：%s" % (ext, str(e)[:120]))
            _clear_dir(dest)
            ok = False
        if not ok:
            ok = _try_bundle(archive, dest, pwds, log)
    elif ext == "zip":
        is_enc = False
        try:
            with zipfile.ZipFile(archive) as zz:
                ok_lim, tot, cnt = _zip_limits_ok(zz.infolist())
                if not ok_lim:
                    log.append("拒绝解压 %s：超过安全上限（%d 个文件 / %.1f GB）" % (name[:50], cnt, tot / 1073741824.0))
                    return []
                is_enc = any(i.flag_bits & 0x1 for i in zz.infolist())
        except Exception:
            pass
        # 加密 ZIP（含 AES）优先用随包 7-Zip；普通 ZIP 先用标准库（快、纯 Python），失败再回退 7-Zip
        if is_enc:
            ok = _try_bundle(archive, dest, pwds, log)
            if not ok:
                ok = _try_zip_py(archive, dest, pwds, log)
        else:
            ok = _try_zip_py(archive, dest, pwds, log)
            if not ok:
                ok = _try_bundle(archive, dest, pwds, log)
    elif ext in ("rar", "7z"):
        ok = _try_bundle(archive, dest, pwds, log)
    if not ok:
        if not TOOLS["archive"]:
            log.append("解压失败：%s（内置解压引擎缺失，请重新下载完整绿色包）" % name[:70])
        else:
            log.append("解压失败：%s（已试密码：%s）" % (name[:70], " / ".join(pwds[:6])))
        return []
    files = []
    for root, dirs, fs in os.walk(dest):
        for fn in fs:
            files.append(os.path.join(root, fn))
    if nested and depth < 8:
        sub_archives = [f for f in files if is_archive_name(f)]
        for sa in sub_archives:
            sdest = os.path.join(os.path.dirname(sa), strip_archive_suffix(sa) + "_x")
            if os.path.isdir(sdest) and os.listdir(sdest):
                continue
            log.append("展开内层：%s" % os.path.basename(sa)[:60])
            more = extract_archive_file(sa, sdest, nested=True, log=log, depth=depth + 1, extra_pwds=pwds)
            if more:
                files.extend(more)
                # 内层压缩包是本次解压产生的中间产物，展开成功后删除以节省空间
                try:
                    os.remove(sa)
                    files = [f for f in files if f != sa]
                except OSError:
                    pass
    return files


EXTRACT_JOBS = {}
EXTRACT_LOCK = threading.Lock()


def run_extract_job(job_id, archive_path, dest):
    job = EXTRACT_JOBS[job_id]

    def put(state, msg="", extra=None):
        job["state"] = state
        if msg:
            job["message"] = msg
            job["log"].append(msg)
        if extra:
            job.update(extra)

    try:
        put("running", "开始解压：%s" % os.path.basename(archive_path)[:60])
        os.makedirs(dest, exist_ok=True)
        files = extract_archive_file(archive_path, dest, nested=True, log=job["log"])
        books = [f for f in files if file_ext(f) in BOOK_EXTS]
        job["files"] = len(files)
        job["books"] = len(books)
        put("running", "解压完成：%d 个文件，其中电子书 %d 本" % (len(files), len(books)))
        job["state"] = "scanning"
        job["message"] = "正在重新整理书库..."
        for _ in range(600):
            if not SCAN["running"]:
                break
            time.sleep(0.3)
        scan_library()
        job["state"] = "done"
        job["message"] = "完成：解出电子书 %d 本，已加入书架" % len(books)
        job["finished"] = time.time()
    except Exception as e:
        job["state"] = "error"
        job["message"] = "解压失败：%s" % str(e)[:100]
        job["log"].append(job["message"])


def start_extract_job(bid, archive_path, dest):
    with EXTRACT_LOCK:
        for j in EXTRACT_JOBS.values():
            if j.get("book") == bid and j.get("state") in ("running", "scanning"):
                return j["id"]
        job_id = hashlib.md5((bid + str(time.time())).encode()).hexdigest()[:12]
        EXTRACT_JOBS[job_id] = {
            "id": job_id, "book": bid, "state": "queued", "message": "排队中",
            "log": [], "started": time.time(), "finished": 0,
        }
    t = threading.Thread(target=run_extract_job, args=(job_id, archive_path, dest), daemon=True)
    t.start()
    return job_id


# --------------------------------------------------------------------------
# EPUB 编辑 / 处理
# --------------------------------------------------------------------------
EPUB_BACKUP_DIR = os.path.join(DATA_DIR, "backups", "epub")


def invalidate_cover(bid):
    for e in ("jpg", "jpeg", "png", "gif", "webp", "bmp"):
        p = os.path.join(COVERS_DIR, bid + "." + e)
        try:
            if os.path.exists(p):
                os.remove(p)
        except OSError:
            pass


def backup_epub(bid, path):
    """编辑 EPUB 前备份原文件到 data/backups/epub/（每本保留最近 5 份）。"""
    try:
        os.makedirs(EPUB_BACKUP_DIR, exist_ok=True)
        dst = os.path.join(EPUB_BACKUP_DIR, "%s-%s.epub" % (bid, time.strftime("%Y%m%d-%H%M%S")))
        if not os.path.exists(dst):
            shutil.copy2(path, dst)
        files = sorted(f for f in os.listdir(EPUB_BACKUP_DIR) if f.startswith(bid + "-") and f.endswith(".epub"))
        for old in files[:-5]:
            try:
                os.remove(os.path.join(EPUB_BACKUP_DIR, old))
            except OSError:
                pass
        return dst
    except Exception:
        return None


def list_epub_backups(bid):
    out = []
    if os.path.isdir(EPUB_BACKUP_DIR):
        for f in sorted(os.listdir(EPUB_BACKUP_DIR), reverse=True):
            if f.startswith(bid + "-") and f.endswith(".epub"):
                p = os.path.join(EPUB_BACKUP_DIR, f)
                out.append({"name": f, "size": os.path.getsize(p), "mtime": os.path.getmtime(p)})
    return out


def read_epub_entries(path):
    items = []
    with zipfile.ZipFile(path) as z:
        for i in z.infolist():
            try:
                data = z.read(i.filename)
            except Exception:
                continue
            items.append([i.filename, i.date_time, i.compress_type, data])
    return items


def write_epub_entries(path, items):
    # mimetype 必须第一个且不压缩
    items = sorted(items, key=lambda x: 0 if x[0] == "mimetype" else 1)
    tmp = path + ".shuge_tmp"
    with zipfile.ZipFile(tmp, "w") as z:
        for name, dt, ct, data in items:
            zi = zipfile.ZipInfo(name, date_time=tuple(dt) if dt else tuple(time.localtime()[:6]))
            zi.compress_type = zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, data)
    os.replace(tmp, path)


def _xml_escape(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def epub_set_metadata(path, fields):
    """把字段写回 EPUB 的 OPF：title / author / series / publisher / language / description。"""
    eb = EpubBook(path)
    try:
        opf_path = eb.opf_path
    finally:
        eb.close()
    items = read_epub_entries(path)
    idx = None
    for i, it in enumerate(items):
        if it[0].lower() == opf_path.lower():
            idx = i
            break
    if idx is None:
        raise ValueError("找不到 OPF 文件")
    txt = _decode_html_bytes(items[idx][3])

    def replace_first_tag(tag, value):
        nonlocal txt
        val = _xml_escape(value)
        pat = re.compile(r"(<dc:%s\b[^>]*>)(.*?)(</dc:%s>)" % (tag, tag), re.S)
        m = pat.search(txt)
        if m:
            head = txt[:m.start()] + m.group(1) + val + m.group(3)
            rest = txt[m.end():]
            rest = re.sub(r"\s*<dc:%s\b[^>]*>.*?</dc:%s>" % (tag, tag), "", rest, flags=re.S)
            txt = head + rest
        elif "</metadata>" in txt:
            txt = txt.replace("</metadata>", "<dc:%s>%s</dc:%s></metadata>" % (tag, val, tag), 1)

    if fields.get("title"):
        replace_first_tag("title", fields["title"])
    if fields.get("author") is not None:
        replace_first_tag("creator", fields["author"])
    if fields.get("publisher") is not None:
        replace_first_tag("publisher", fields["publisher"])
    if fields.get("language"):
        replace_first_tag("language", fields["language"])
    if fields.get("description") is not None:
        replace_first_tag("description", fields["description"])
    if fields.get("series") is not None:
        val = _xml_escape(fields["series"])
        m = re.search(r"<meta\b[^>]*name=[\"']calibre:series[\"'][^>]*>", txt)
        if m:
            txt = txt[:m.start()] + '<meta name="calibre:series" content="%s"/>' % val + txt[m.end():]
        elif "</metadata>" in txt:
            txt = txt.replace("</metadata>", '<meta name="calibre:series" content="%s"/></metadata>' % val, 1)
    items[idx][3] = txt.encode("utf-8")
    write_epub_entries(path, items)


def epub_set_cover(path, img_bytes):
    """把图片设为 EPUB 封面（自动识别 jpg/png/gif/webp/bmp）。"""
    ext = _sniff_image_ext(img_bytes)
    if not ext:
        raise ValueError("图片格式无法识别，请换一张 JPG / PNG 图片")
    eb = EpubBook(path)
    try:
        opf_path = eb.opf_path
        opf_dir = eb.opf_dir
        manifest = dict(eb.manifest)
        cover_href = eb.cover_href or ""
    finally:
        eb.close()
    items = read_epub_entries(path)

    def find_idx(p):
        pl = _norm_zip_path(p).lower()
        for i, it in enumerate(items):
            if it[0].lower() == pl:
                return i
        return None

    opf_idx = find_idx(opf_path)
    if opf_idx is None:
        raise ValueError("找不到 OPF 文件")
    opf_txt = _decode_html_bytes(items[opf_idx][3])

    old_cover_path = ""
    new_path = ""
    if cover_href and not cover_href.lower().endswith((".xhtml", ".html", ".htm")):
        old_cover_path = _norm_zip_path(cover_href)
        old_ext = os.path.splitext(old_cover_path)[1].lower().lstrip(".")
        if old_ext == ext or (old_ext == "jpeg" and ext == "jpg"):
            new_path = old_cover_path
    if not new_path:
        base = posixpath.dirname(old_cover_path) if old_cover_path else opf_dir
        new_path = _norm_zip_path(posixpath.join(base, "shuge_cover." + ext) if base else ("shuge_cover." + ext))

    src_idx = find_idx(new_path)
    if src_idx is not None:
        items[src_idx][3] = img_bytes
    else:
        items.append([new_path, tuple(time.localtime()[:6]), zipfile.ZIP_DEFLATED, img_bytes])

    if new_path != old_cover_path:
        mt = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif",
              "webp": "image/webp", "bmp": "image/bmp"}.get(ext, "image/jpeg")
        rel_href = posixpath.relpath(new_path, opf_dir) if opf_dir else new_path
        rel_href_q = urllib.parse.quote(rel_href)
        cover_id = ""
        if old_cover_path:
            for mid, m in manifest.items():
                if _norm_zip_path(m["path"]).lower() == old_cover_path.lower():
                    cover_id = mid
                    break
        if cover_id:
            pat = re.compile(r"<item\b[^>]*\bid=[\"']" + re.escape(cover_id) + r"[\"'][^>]*/?>")
            newtag = '<item id="%s" href="%s" media-type="%s" properties="cover-image"/>' % (cover_id, rel_href_q, mt)
            if pat.search(opf_txt):
                opf_txt = pat.sub(lambda _m: newtag, opf_txt, count=1)
            oi = find_idx(old_cover_path)
            if oi is not None and old_cover_path.lower() != new_path.lower():
                items.pop(oi)
        else:
            new_id = "shuge-cover"
            if re.search(r"\bid=[\"']%s[\"']" % new_id, opf_txt):
                new_id = "shuge-cover-2"
            newtag = '<item id="%s" href="%s" media-type="%s" properties="cover-image"/>' % (new_id, rel_href_q, mt)
            if "</manifest>" in opf_txt:
                opf_txt = opf_txt.replace("</manifest>", newtag + "</manifest>", 1)
            m_meta = re.search(r"<meta\b[^>]*name=[\"']cover[\"'][^>]*>", opf_txt)
            if m_meta:
                opf_txt = opf_txt[:m_meta.start()] + '<meta name="cover" content="%s"/>' % new_id + opf_txt[m_meta.end():]
            elif "</metadata>" in opf_txt:
                opf_txt = opf_txt.replace("</metadata>", '<meta name="cover" content="%s"/></metadata>' % new_id, 1)

    for i, it in enumerate(items):
        if it[0].lower() == opf_path.lower():
            items[i][3] = opf_txt.encode("utf-8")
            break
    write_epub_entries(path, items)


def epub_replace_text(path, find, repl, apply=False):
    find = str(find or "")
    repl = str(repl or "")
    if not find:
        return {"count": 0, "files": 0, "applied": False, "samples": []}
    eb = EpubBook(path)
    try:
        spine = list(eb.spine_paths)
    finally:
        eb.close()
    items = read_epub_entries(path)
    n2i = {it[0].lower(): i for i, it in enumerate(items)}
    total, files_hit, samples = 0, 0, []
    for sp in spine:
        i = n2i.get(sp.lower())
        if i is None:
            continue
        txt = _decode_html_bytes(items[i][3])
        parts = re.split(r"(<[^>]+>)", txt)
        cnt = 0
        for k, seg in enumerate(parts):
            if k % 2 == 1:
                continue
            if find in seg:
                cnt += seg.count(find)
                if len(samples) < 6:
                    pos = seg.find(find)
                    a = max(0, pos - 18)
                    b = min(len(seg), pos + len(find) + 18)
                    samples.append(re.sub(r"\s+", " ", seg[a:b]))
                if apply:
                    parts[k] = seg.replace(find, repl)
        if cnt:
            total += cnt
            files_hit += 1
            if apply:
                items[i][3] = "".join(parts).encode("utf-8")
    if apply and total:
        write_epub_entries(path, items)
    return {"count": total, "files": files_hit, "applied": bool(apply and total), "samples": samples}


def epub_to_text(path):
    eb = EpubBook(path)
    try:
        spine = list(eb.spine_paths)
        title_map = {c["i"]: c["t"] for c in eb.chapters()}
        out = []
        for i in range(len(spine)):
            try:
                html = eb.chapter_html(i, "_")
            except Exception:
                html = ""
            html = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", html, flags=re.S | re.I)
            html = re.sub(r"<br\s*/?>", "\n", html, flags=re.I)
            html = re.sub(r"</(p|div|h[1-6]|li|blockquote|tr)>", "\n", html, flags=re.I)
            text = re.sub(r"<[^>]+>", "", html)
            text = htmlmod.unescape(text)
            text = re.sub(r"[ \t\u00a0]+", " ", text)
            text = re.sub(r"\n{3,}", "\n\n", text).strip()
            if not text:
                continue
            t = title_map.get(i, "")
            if t and not text.lstrip().startswith(t[:6]):
                out.append("### " + t + "\n")
            out.append(text)
        return "\n\n".join(out)
    finally:
        eb.close()


def refresh_book_row(bid, uid=1):
    conn = db()
    try:
        row = conn.execute("SELECT relpath FROM books WHERE id=?", (bid,)).fetchone()
        if not row:
            return None
        full = os.path.join(LIB_DIR, row["relpath"])
        st = os.stat(full)
        info = parse_book_item(bid, full, row["relpath"], st.st_size, st.st_mtime)
        conn.execute(
            """UPDATE books SET size=?, mtime=?, title=?, author=?, series=?, chapters=?, wc=?,
               has_cover=?, meta=?, missing=0, fp=?, description=?, publisher=?, language=? WHERE id=?""",
            (info["size"], info["mtime"], info["title"], info["author"], info["series"],
             info["chapters"], info["wc"], info["has_cover"], info["meta"], info["fp"],
             info["description"], info["publisher"], info["language"], bid),
        )
        conn.commit()
        r = conn.execute(BOOK_SELECT + "WHERE b.id=?", (uid, bid)).fetchone()
        nb = row_to_book(r) if r else None
        try:
            FTS.invalidate_book(bid)
        except Exception:
            pass
        return nb
    finally:
        conn.close()


# --------------------------------------------------------------------------
# 阅读统计辅助
# --------------------------------------------------------------------------
DEFAULT_READ_SPEED = 350.0  # 字/分钟，无历史数据时的保守估算


def reading_speed_cpm(conn, uid):
    """根据有 chars 记录的阅读日志估算当前用户阅读速度（字/分钟）。"""
    try:
        r = conn.execute(
            "SELECT SUM(chars) AS sc, SUM(seconds) AS ss FROM reading_log WHERE user_id=? AND chars>0 AND seconds>=5",
            (uid,)).fetchone()
        sc = float(r["sc"] or 0); ss = float(r["ss"] or 0)
        if sc >= 200 and ss >= 20:
            cpm = sc / ss * 60.0
            if 60 <= cpm <= 2500:
                return round(cpm, 1)
    except Exception:
        pass
    return DEFAULT_READ_SPEED


def remaining_minutes_for(book, speed):
    """按当前阅读速度估算剩余阅读时间（分钟）；已读完返回 0，未知字数返回 None。"""
    try:
        pct = float(book.get("pct") or 0)
        wc = int(book.get("wc") or 0)
    except Exception:
        return None
    if pct >= 99.5:
        return 0
    if wc <= 0:
        return None
    remain_chars = max(0.0, wc * (1.0 - pct / 100.0))
    return int(math.ceil(remain_chars / max(60.0, float(speed or DEFAULT_READ_SPEED))))


def _local_day_key(ts):
    return time.strftime("%Y-%m-%d", time.localtime(float(ts or 0)))


# --------------------------------------------------------------------------
# 完整备份：创建 / 每日首次启动自动备份 / 恢复前校验
# --------------------------------------------------------------------------
_FULL_BACKUP_LOCK = threading.Lock()


def create_full_backup(prefix="shuge-backup", uid=1, note=""):
    """创建完整备份 zip（数据库 + 封面 + 配置 + 密码字典），返回 (name, dst, size)。"""
    if not lib_ready():
        raise ValueError("还没有选择书库")
    os.makedirs(FULL_BACKUP_DIR, exist_ok=True)
    # 串行化备份并给文件名加唯一后缀，根除并发创建同名 .part / rename 竞态
    with _FULL_BACKUP_LOCK:
        return _create_full_backup_locked(prefix=prefix, uid=uid, note=note)


def _create_full_backup_locked(prefix="shuge-backup", uid=1, note=""):
    name = "%s-%s-%s.zip" % (prefix, time.strftime("%Y%m%d-%H%M%S"), uuid.uuid4().hex[:8])
    dst = os.path.join(FULL_BACKUP_DIR, name)
    if os.path.exists(dst):
        raise ValueError("备份文件名冲突，请稍后再试")
    conn = db()
    try:
        conn.execute("PRAGMA wal_checkpoint(FULL)")
    finally:
        conn.close()
    tmp = dst + ".part"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            if os.path.isfile(DB_PATH):
                z.write(DB_PATH, "data/library.db")
            if os.path.isdir(COVERS_DIR):
                for fn in os.listdir(COVERS_DIR):
                    p = os.path.join(COVERS_DIR, fn)
                    if os.path.isfile(p):
                        z.write(p, "data/covers/" + fn)
            if os.path.isfile(CONFIG_PATH):
                z.write(CONFIG_PATH, "config.json")
            if os.path.isfile(PASSWORD_DICT_PATH):
                z.write(PASSWORD_DICT_PATH, "data/password_dict.txt")
            manifest = {
                "app": APP, "version": VERSION, "schema_version": SCHEMA_VERSION,
                "created": time.time(), "created_str": time.strftime("%Y-%m-%d %H:%M:%S"),
                "library_dir": LIB_DIR, "note": note,
            }
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
        os.replace(tmp, dst)
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise
    try:
        conn = db()
        try:
            add_oplog(conn, uid or 1, "backup", "创建完整备份 %s%s" % (name, ("（" + note + "）") if note else ""))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass
    return name, dst, os.path.getsize(dst)


_PRE_RESTORE_KEEP = 5


def _prune_pre_restore_snapshots():
    """恢复前快照只保留最近 N 份，避免占满磁盘。"""
    try:
        snaps = sorted(f for f in os.listdir(FULL_BACKUP_DIR)
                        if f.startswith("pre-restore-") and f.endswith(".zip"))
        for old in snaps[:-_PRE_RESTORE_KEEP]:
            os.remove(os.path.join(FULL_BACKUP_DIR, old))
    except OSError:
        pass


def _swap_db_from_zip(z):
    """从备份 zip 解压主库 / 封面 / 密码字典到当前位置；调用方负责关闭 zip。"""
    names = z.namelist()
    if "data/library.db" not in names:
        raise ValueError("备份包缺少数据库文件")
    try:
        _books_cache_reset()  # 先释放列表缓存的独立连接，避免其继续持有即将删除的 -wal/-shm
    except Exception:
        pass
    for ext in ("-wal", "-shm"):
        try:
            if os.path.exists(DB_PATH + ext):
                os.remove(DB_PATH + ext)
        except OSError:
            pass
    with open(DB_PATH, "wb") as f:
        f.write(z.read("data/library.db"))
    for fx in (FTS_DB_PATH, FTS_DB_PATH + "-wal", FTS_DB_PATH + "-shm"):
        try:
            if os.path.exists(fx):
                os.remove(fx)
        except OSError:
            pass
    for nm in names:
        if nm.startswith("data/covers/") and nm.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")) and ".." not in nm:
            with open(os.path.join(COVERS_DIR, os.path.basename(nm)), "wb") as f:
                f.write(z.read(nm))
    if "data/password_dict.txt" in names:
        with open(PASSWORD_DICT_PATH, "wb") as f:
            f.write(z.read("data/password_dict.txt"))


def _restore_snapshot(snap_path):
    """把主库回滚到恢复前快照；失败抛异常。"""
    with zipfile.ZipFile(snap_path) as z:
        _swap_db_from_zip(z)
    _fallback_to_delete()  # 丢弃池内旧连接，避免持有已被替换的 DB 句柄
    init_db()


def maybe_daily_full_backup():
    """设置开启「每天首次启动自动完整备份」时，当天首次启动自动创建一个完整备份。"""
    if not bool(CFG.get("auto_backup_daily")):
        return None
    if not lib_ready():
        return None
    try:
        os.makedirs(FULL_BACKUP_DIR, exist_ok=True)
        today = time.strftime("%Y-%m-%d")
        marker = os.path.join(FULL_BACKUP_DIR, ".last_daily_backup")
        if os.path.isfile(marker):
            try:
                with open(marker, "r", encoding="utf-8") as f:
                    if f.read().strip().splitlines()[0] == today:
                        return None
            except Exception:
                pass
        name, dst, size = create_full_backup(prefix="shuge-daily", uid=1, note="每日首次启动自动备份")
        with open(marker, "w", encoding="utf-8") as f:
            f.write(today + "\n" + name + "\n")
        # 自动备份最多保留最近 14 份，手动备份不自动清理
        try:
            dailies = sorted(f for f in os.listdir(FULL_BACKUP_DIR) if f.startswith("shuge-daily-") and f.endswith(".zip"))
            for old in dailies[:-14]:
                os.remove(os.path.join(FULL_BACKUP_DIR, old))
        except Exception:
            pass
        log("daily auto full backup created: %s (%d bytes)" % (name, size))
        return name
    except Exception as e:
        log("daily auto full backup failed: %s" % e)
        return None


def validate_full_backup(src):
    """恢复前校验：zip 是否有效、SQLite integrity_check、数据结构版本兼容性。
    返回 {ok, integrity, schema_version, app_version, compatible, warnings, error}。"""
    res = {"ok": False, "integrity": "", "schema_version": None, "app_version": "",
           "compatible": False, "warnings": [], "error": ""}
    try:
        with zipfile.ZipFile(src) as z:
            names = z.namelist()
            if "data/library.db" not in names:
                res["error"] = "备份包缺少数据库文件（data/library.db）"
                return res
            manifest = {}
            if "manifest.json" in names:
                try:
                    manifest = json.loads(z.read("manifest.json").decode("utf-8", "replace"))
                except Exception:
                    res["warnings"].append("manifest.json 无法解析，已跳过版本说明检查")
            if isinstance(manifest, dict) and manifest.get("app") and manifest.get("app") != APP:
                res["error"] = "这个备份不是星流书阁创建的（app=%s），拒绝恢复" % str(manifest.get("app"))[:30]
                return res
            db_bytes = z.read("data/library.db")
            tmpdir = tempfile.mkdtemp(prefix="shuge_bakchk_")
            try:
                tmpdb = os.path.join(tmpdir, "library.db")
                with open(tmpdb, "wb") as f:
                    f.write(db_bytes)
                c = sqlite3.connect(tmpdb)
                try:
                    chk = [str(r[0]) for r in c.execute("PRAGMA integrity_check").fetchall()]
                    res["integrity"] = "ok" if chk == ["ok"] else "; ".join(chk[:3])
                    try:
                        res["schema_version"] = int(c.execute("PRAGMA user_version").fetchone()[0] or 0)
                    except Exception:
                        res["schema_version"] = 0
                finally:
                    c.close()
            finally:
                shutil.rmtree(tmpdir, ignore_errors=True)
            res["app_version"] = str((manifest or {}).get("version") or "")
            if res["integrity"] != "ok":
                res["error"] = "备份数据库完整性检查失败（integrity_check：%s）" % res["integrity"][:100]
                return res
            sv = int(res["schema_version"] or 0)
            if sv > SCHEMA_VERSION:
                res["error"] = "备份来自更新版本的星流书阁（数据结构 v%d，当前程序只支持到 v%d），请先升级星流书阁再恢复" % (sv, SCHEMA_VERSION)
                return res
            if sv < 1:
                res["warnings"].append("备份的数据结构版本很旧（v%d），恢复后会自动升级补齐字段" % sv)
            elif sv < SCHEMA_VERSION:
                res["warnings"].append("备份数据结构为 v%d，当前程序为 v%d，恢复后会自动升级（兼容）" % (sv, SCHEMA_VERSION))
            res["compatible"] = True
            res["ok"] = True
            return res
    except zipfile.BadZipFile:
        res["error"] = "备份文件不是有效的 zip 压缩包"
        return res
    except Exception as e:
        res["error"] = "检查备份失败：%s" % str(e)[:140]
        return res


# --------------------------------------------------------------------------
# HTTP 服务
# --------------------------------------------------------------------------
def _json_default(o):
    return str(o)



class _ShugeHTTPServer(ThreadingHTTPServer):
    """并发批注/进度突发时默认 listen backlog=5 会丢连接（Connection reset by peer）；
    调大队列并让请求线程随主进程退出，避免客户端并发握手被内核重置。"""
    request_queue_size = 128
    daemon_threads = True
    allow_reuse_address = True

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "XingliuShuge/" + VERSION
    timeout = 120  # 防止局域网内半开连接 / 慢速请求永久占住线程

    def log_message(self, fmt, *args):
        pass

    # ---------------- 响应工具 ----------------
    def _sec_headers(self, override=()):
        over = set(k.lower() for k in (override or ()))
        if "x-content-type-options" not in over:
            self.send_header("X-Content-Type-Options", "nosniff")
        if "referrer-policy" not in over:
            self.send_header("Referrer-Policy", "no-referrer")
        if "x-frame-options" not in over:
            self.send_header("X-Frame-Options", "SAMEORIGIN")
        if "content-security-policy" not in over:
            # 严格同源 CSP：不允许任何外域 script/style/font/frame/connect；离线包使用更严格的 connect-src 'none'
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: blob:; font-src 'self' data:; media-src 'self' blob:; connect-src 'self'; "
                "worker-src 'self' blob:; frame-src 'self' blob: data:; manifest-src 'self'; object-src 'none'; base-uri 'none'; "
                "form-action 'self'; frame-ancestors 'self'")
        if "cross-origin-resource-policy" not in over:
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if "x-permitted-cross-domain-policies" not in over:
            self.send_header("X-Permitted-Cross-Domain-Policies", "none")
        if "permissions-policy" not in over:
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()")

    def send_json(self, obj, code=200):
        # 统一错误出口：所有 4xx/5xx 响应都带唯一错误码 + 用户人话 + 请求编号（rid）。
        # 老的接口只传了 {"error": "..."}，这里集中归类并脱敏：技术细节只写日志，不给用户看。
        if isinstance(obj, dict) and (code >= 400 or "code" in obj and str(obj.get("code", "")).startswith("SH-")):
            try:
                dev_msg = str(obj.get("error") or obj.get("message") or "")
                orig_code = str(obj.get("code", ""))
                ec = orig_code if orig_code.startswith("SH-") else ERR.classify(code, dev_msg, self.path)
                ent = ERR.lookup(ec) or ERR.lookup("SH-SYSTEM-001")
                if ent is None:
                    ent = {"code": "SH-SYSTEM-001", "message": "星流书阁遇到了一点小问题，已经记录下来", "dev": "", "http": 500, "log": True}
                ec = ent["code"]
                rid = getattr(self, "_rid", "") or ERR.new_rid()
                user_msg = ent["message"]
                obj = dict(obj)
                obj.pop("code", None)
                # 只有调用方明确给了 code 且附带了自定义 message 才保留（仍需人话）；否则一律用目录里的用户文案
                if dev_msg and obj.get("message") and not ERR.looks_technical(obj.get("message")) and orig_code.startswith("SH-"):
                    user_msg = str(obj.get("message"))[:160]
                obj["error"] = user_msg
                obj["message"] = user_msg
                obj["code"] = ec
                obj["rid"] = rid
                if ent.get("log", True) and code >= 500 or (ent.get("log", True) and code in (401, 403, 429)):
                    detail = dev_msg if dev_msg and dev_msg != user_msg else ent.get("dev", "")
                    try:
                        log("ERR %s rid=%s http=%s path=%s dev=%s" % (ec, rid, code, self.path.split("?")[0][:120], str(detail)[:300]))
                    except Exception:
                        pass
                code = int(ent.get("http") or code) if code >= 400 else code
                if code == 0:
                    code = 400
            except Exception:
                pass
        data = json.dumps(obj, ensure_ascii=False, default=_json_default).encode("utf-8")
        self._send_json_bytes(data, code)

    def _send_json_bytes(self, data, code=200):
        """发送已编码 JSON 字节（列表响应缓存复用，保持与 send_json 相同的安全响应头）。"""
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._sec_headers()
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            self.close_connection = True

    def send_bytes(self, data, ctype="application/octet-stream", code=200, cache="no-cache", extra_headers=None):
        extra_headers = extra_headers or {}
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self._sec_headers(extra_headers.keys())
        for k, v in extra_headers.items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            self.close_connection = True

    def send_404(self, msg="not found"):
        self.send_json({"error": msg}, 404)

    def _range_not_satisfiable(self, size):
        self.send_response(416)
        self.send_header("Content-Range", "bytes */%d" % size)
        self.send_header("Content-Length", "0")
        self._sec_headers()
        self.end_headers()

    @staticmethod
    def _gzip_eligible(ctype, size):
        if size <= 1024:
            return False
        ct = (ctype or "").lower()
        return (ct.startswith("text/") or "javascript" in ct or "css" in ct or "json" in ct
                or "manifest" in ct or "svg" in ct)

    def send_file(self, path, ctype=None, cache="no-cache", download_name=None):
        if not os.path.isfile(path):
            return self.send_404("文件不存在")
        size = os.path.getsize(path)
        if not ctype:
            ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        accept_enc = (self.headers.get("Accept-Encoding") or "").lower()
        gzip_ok = "gzip" in accept_enc and self._gzip_eligible(ctype, size) and not download_name
        rng = (self.headers.get("Range") or "").strip()
        start, end = 0, size - 1
        code = 200
        if rng and size >= 0 and not gzip_ok:
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng)
            if m and (m.group(1) or m.group(2)):
                try:
                    if not m.group(1):
                        # 后缀范围 bytes=-N：取末尾 N 字节
                        suffix = int(m.group(2))
                        if suffix <= 0:
                            return self._range_not_satisfiable(size)
                        start = max(0, size - suffix)
                        end = size - 1
                    else:
                        start = int(m.group(1))
                        end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
                    if size <= 0 or start >= size or end < start:
                        return self._range_not_satisfiable(size)
                    code = 206
                except (ValueError, OverflowError):
                    pass
        # 静态文件 ETag：基于文件 mtime+size；压缩表示与未压缩表示共用同一 ETag，Vary: Accept-Encoding 避免错配
        etag = None
        try:
            st = os.stat(path)
            etag = '"%x-%x"' % (int(st.st_mtime_ns), int(st.st_size))
        except OSError:
            etag = None
        inm = (self.headers.get("If-None-Match") or "").strip()
        if etag and code == 200 and inm and (inm == etag or etag in [x.strip() for x in inm.split(",")]):
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Content-Type", ctype)
            if gzip_ok:
                # 304 必须带上与 200 相同的编码元数据，否则浏览器会拿旧的压缩字节按未压缩处理
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Cache-Control", cache)
            self.send_header("Vary", "Accept-Encoding")
            # RFC 9110：304 不得带消息体，也不应发送 Content-Length: 0（部分 Chromium 会误判缓存条目为空）
            self._sec_headers()
            self.end_headers()
            return
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Vary", "Accept-Encoding")
        if etag:
            self.send_header("ETag", etag)
        if gzip_ok:
            try:
                with open(path, "rb") as f:
                    raw = f.read()
                comp = gzip.compress(raw, 6)
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(comp)))
                if download_name:
                    safe_name = str(download_name).replace("\r", " ").replace("\n", " ")
                    self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(safe_name, safe=""))
                self.send_header("Cache-Control", cache)
                self._sec_headers()
                self.end_headers()
                self.wfile.write(comp)
                return
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                self.close_connection = True
                return
        # (Range 支持)
        self.send_header("Content-Length", str(max(0, end - start + 1)))
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        if download_name:
            safe_name = str(download_name).replace("\r", " ").replace("\n", " ")
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(safe_name, safe=""))
        self.send_header("Cache-Control", cache)
        self._sec_headers()
        self.end_headers()
        try:
            with open(path, "rb") as f:
                f.seek(start)
                remain = end - start + 1
                while remain > 0:
                    chunk = f.read(min(1024 * 512, remain))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remain -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def read_json(self):
        """读取并校验 JSON 对象请求体。结果不是 dict / JSON 非法 / 长度非法时返回 {} 并记录 self._body_error。"""
        self._body_error = None
        raw_cl = self.headers.get("Content-Length")
        try:
            ln = int(raw_cl) if raw_cl not in (None, "") else 0
        except Exception:
            self.close_connection = True
            self._body_error = (400, "无效的 Content-Length")
            return {}
        if ln < 0:
            self.close_connection = True
            self._body_error = (400, "无效的 Content-Length")
            return {}
        if ln > 80 * 1024 * 1024:
            self.close_connection = True
            self._body_error = (413, "请求体过大")
            return {}
        if ln == 0:
            return {}
        try:
            raw = self.rfile.read(ln)
            if len(raw) < ln:
                raise ValueError("incomplete body")
            def _reject_const(_x):
                raise ValueError("invalid json constant")
            obj = json.loads(raw.decode("utf-8"), parse_constant=_reject_const)
            _check_json_limits(obj)
        except _JsonLimitError:
            self.close_connection = True
            self._body_error = (400, "JSON 嵌套层级过深或内容过大")
            return {}
        except Exception:
            self.close_connection = True
            self._body_error = (400, "JSON 格式无效")
            return {}
        if not isinstance(obj, dict):
            self._body_error = (400, "JSON 请求体必须是对象")
            return {}
        return _sanitize_json_value(obj)

    def _check_body_error(self):
        err = getattr(self, "_body_error", None)
        if err:
            self.send_json({"error": err[1]}, err[0])
            return True
        return False

    # ---------------- 认证 / 安全辅助 ----------------
    def _hostname_allowed(self, name):
        name = (name or "").strip().lower().strip("[]")
        if not name:
            return False
        if not re.fullmatch(r"[a-z0-9._:\-]+", name):
            return False  # 含空格/@/斜杠等畸形 Host 一律拒绝
        if name in ("127.0.0.1", "localhost", "::1"):
            return True
        if not share_mode():
            return False
        try:
            ipaddress.ip_address(name)
            # 只允许局域网/本机地址（公网 IP、100.64/10 等一律拒绝）
            return _ip_is_lan(name)
        except ValueError:
            pass
        try:
            hn = socket.gethostname().lower()
            return name == hn or name == (hn + ".local")
        except Exception:
            return False

    def _host_ok(self):
        """Host 头白名单：只接受 localhost/回环 IP/私网 IP 字面量/本机主机名/自身配置地址；防 DNS rebinding。"""
        host = (self.headers.get("Host") or "").strip().lower()
        if not host or len(host) > 255 or any(c in host for c in " /\\@?#"):
            return False
        if host.startswith("["):
            if "]" not in host:
                return False
            name, rest = host.split("]", 1)
            name = name + "]"
            if rest:
                mport = re.fullmatch(r":(\d{1,5})", rest)
                if not mport or not (1 <= int(mport.group(1)) <= 65535):
                    return False
        elif ":" in host:
            name, port = host.rsplit(":", 1)
            if not re.fullmatch(r"\d{1,5}", port) or not (1 <= int(port) <= 65535):
                return False
        else:
            name = host
        return self._hostname_allowed(name)

    def _client_is_loopback(self):
        try:
            ip = self.client_address[0]
            return ip in ("127.0.0.1", "::1") or ip.startswith("127.") or ip.startswith("::ffff:127.")
        except Exception:
            return False

    def _client_in_lan(self):
        """仅本机回环或同一局域网私网 IP 可以访问；公网来源请求一律拒绝（即使有端口映射也不放行）。"""
        try:
            return _ip_is_lan(self.client_address[0])
        except Exception:
            return False

    def _lan_guard(self):
        """仅本机回环 / 局域网私网来源可访问；非共享模式只允许本机（防止运行中关闭共享后 LAN 仍可达）。"""
        if not self._client_in_lan():
            self.close_connection = True
            try:
                self.send_json({"error": "星流书阁只允许本机或同一局域网（Wi-Fi）内的设备访问，已拒绝外部网络请求"}, 403)
            except Exception:
                pass
            return False
        if not share_mode() and not self._client_is_this_machine():
            self.close_connection = True
            try:
                self.send_json({"error": "当前是本机单机模式，只允许本机访问"}, 403)
            except Exception:
                pass
            return False
        return True

    def _client_is_this_machine(self):
        """请求是否来自本机（回环，或本机自己的局域网 IP）。用于本机免登录 / 关闭局域网共享恢复。"""
        if self._client_is_loopback():
            return True
        try:
            ip = self.client_address[0]
            port = self.server.server_address[1]
            for u in AUTH.lan_urls(port):
                if urllib.parse.urlparse(u).hostname == ip:
                    return True
        except Exception:
            pass
        return False

    def _build_auth(self):
        if not share_mode():
            user = {"id": 1, "username": "本机", "role": "admin"}
            return {"share_mode": False, "user": user, "csrf": CSRF_LOCAL, "need_login": False,
                    "first_run": False, "lan_urls": [], "local_auto": True}
        # 局域网共享模式下：同一台电脑（127.0.0.1 或本机局域网 IP）访问本机书库时自动作为本机管理员免登录；
        # 其他局域网设备仍必须登录（账号体系不变）。
        if self._client_is_this_machine():
            user = {"id": 1, "username": "本机", "role": "admin"}
            try:
                port = self.server.server_address[1]
            except Exception:
                port = 8765
            return {"share_mode": True, "user": user, "csrf": CSRF_LOCAL, "need_login": False,
                    "first_run": False, "lan_urls": AUTH.lan_urls(port), "local_auto": True}
        cookies = AUTH.parse_cookies(self.headers.get("Cookie"))
        sid = cookies.get("shuge_sid")
        user = None
        csrf = ""
        first = False
        conn = db()
        try:
            ses = AUTH.get_session(conn, sid) if sid else None
            try:
                first = AUTH.count_users(conn) == 0
            except Exception:
                first = False
        finally:
            conn.close()
        if ses:
            user = {"id": ses["user_id"], "username": ses["username"], "role": ses["role"]}
            csrf = ses["csrf"]
        try:
            port = self.server.server_address[1]
        except Exception:
            port = 8765
        return {"share_mode": True, "user": user, "csrf": csrf, "need_login": user is None,
                "first_run": first, "lan_urls": AUTH.lan_urls(port), "local_auto": False}

    def api_local_recover(self, body):
        """本机自救：关闭局域网共享回到纯本机模式（只允许本机发起的请求）。"""
        if not self._client_is_this_machine():
            return self.send_json({"error": "只有星流书阁所在的这台电脑才能关闭局域网共享并回到本机模式"}, 403)
        CFG["share_mode"] = False
        save_config()
        log("LAN share disabled from local recovery (client=%s)" % (self.client_address[0] if self.client_address else "?"))
        return self.send_json({"ok": True, "message": "已关闭局域网共享，回到本机模式；请刷新页面。重启星流书阁后将只监听 127.0.0.1。"})

    def _init_auth(self):
        self._auth = self._build_auth()
        u = self._auth.get("user")
        self.uid = u["id"] if u else None
        self.role = u["role"] if u else "anonymous"

    def _need_auth(self):
        if not self._auth.get("user"):
            self.close_connection = True
            self.send_json({"error": "需要登录", "need_login": True}, 401)
            return False
        return True

    def _need_admin(self):
        if not self._need_auth():
            return False
        if self.role != "admin":
            self.send_json({"error": "需要管理员权限"}, 403)
            return False
        return True

    def _need_write(self):
        if not self._need_auth():
            return False
        if self.role == "guest":
            self.send_json({"error": "访客账号只能阅读，不能修改"}, 403)
            return False
        return True

    def _origin_ok(self):
        origin = self.headers.get("Origin")
        if not origin:
            return True
        origin = origin.strip()
        if not origin or origin.lower() == "null":
            return False
        try:
            o = urllib.parse.urlparse(origin)
        except Exception:
            return False
        if o.scheme not in ("http", "https") or not o.hostname:
            return False
        if o.path not in ("", "/") or o.query or o.fragment:
            return False
        req_host = (self.headers.get("Host") or "").strip().lower()
        if not req_host:
            return False
        # 严格同源：Origin 的 host:port 必须与本请求 Host 完全一致（不能只比主机名，否则 localhost 其它端口可跨站发起写请求）
        return o.netloc.lower() == req_host

    def _csrf_ok(self):
        exp = self._auth.get("csrf") or ""
        if not exp:
            return False
        got = self.headers.get("X-CSRF-Token") or ""
        try:
            return secrets.compare_digest(got, exp)
        except Exception:
            return got == exp

    def _check_write_request(self, content_type="json"):
        """校验写请求：Origin / Sec-Fetch-Site / Content-Type / CSRF。失败会直接回 403 并返回 False。"""
        if not self._origin_ok():
            self.send_json({"code": "SH-ORIGIN-001", "error": "出于安全考虑，这个来源的请求被拦下了"}, 403)
            return False
        sfs = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sfs and sfs not in ("same-origin", "none"):
            self.send_json({"code": "SH-ORIGIN-002", "error": "请求来源不是星流书阁页面，已被拦截"}, 403)
            return False
        ct = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type == "json" and ct != "application/json":
            self.send_json({"error": "Content-Type 必须是 application/json"}, 415)
            return False
        if content_type == "binary" and ct not in ("application/octet-stream", ""):
            self.send_json({"error": "Content-Type 必须是 application/octet-stream"}, 415)
            return False
        if not self._csrf_ok():
            self.send_json({"error": "CSRF token 无效或缺失（请刷新页面重试）"}, 403)
            return False
        return True

    # ---------------- 本机豆包自动化控制（/api/assistant/*） ----------------
    # 边界：仅回环来源 + 专用本地令牌；读默认开放，写需设置开关；写操作白名单内、可撤销；不返回 CORS 头。
    AI_STATUSES = ("unread", "reading", "done")

    def _assistant_bearer(self):
        tok = (self.headers.get("X-Assistant-Token") or "").strip()
        if not tok:
            auth = self.headers.get("Authorization") or ""
            if auth[:7].lower() == "bearer ":
                tok = auth[7:].strip()
        return tok

    def _assistant_deny(self, code):
        ent = ERR.lookup(code) or ERR.lookup("SH-SYSTEM-001")
        self.send_json({"code": code}, int(ent.get("http") or 403))
        return False

    def _assistant_guard(self, write):
        # 1) 仅回环来源
        if not self._client_is_loopback():
            return self._assistant_deny("SH-AI-002")
        # 2) Origin：CLI 不带 Origin 放行；带 Origin 必须同源，null / 跨站一律拒
        origin = (self.headers.get("Origin") or "").strip()
        if origin and not self._origin_ok():
            return self._assistant_deny("SH-AI-010")
        # 3) 专用令牌
        tok = self._assistant_bearer()
        try:
            ok_tok = bool(tok) and secrets.compare_digest(tok, _assistant_token())
        except Exception:
            ok_tok = False
        if not ok_tok:
            return self._assistant_deny("SH-AI-001")
        # 4) 限流
        if not _assistant_rate_ok():
            return self._assistant_deny("SH-AI-005")
        # 5) 写开关默认关闭
        if write and not _assistant_enabled():
            return self._assistant_deny("SH-AI-004")
        return True

    def _assistant_read_body(self):
        self._ai_body_error = None
        try:
            ln = int(self.headers.get("Content-Length") or 0)
        except Exception:
            ln = 0
        if ln < 0 or ln > ASSISTANT_MAX_BODY:
            self._ai_body_error = "SH-AI-006"
            return {}
        if ln == 0:
            return {}
        try:
            raw = self.rfile.read(ln)
            if len(raw) < ln:
                raise ValueError("incomplete")
            def _reject_const(_x):
                raise ValueError("constant")
            obj = json.loads(raw.decode("utf-8"), parse_constant=_reject_const)
            _check_json_limits(obj)
        except Exception:
            self._ai_body_error = "SH-VALIDATION-001"
            return {}
        if not isinstance(obj, dict):
            self._ai_body_error = "SH-AI-007"
            return {}
        return _sanitize_json_value(obj)

    @staticmethod
    def _ai_clean_tags(raw):
        out = []
        for t in (raw or []):
            if not isinstance(t, (str, int)):
                continue
            t = str(t).strip()[:AI_TAG_MAX]
            if t and t not in out:
                out.append(t)
        return out[:AI_TAGS_PER_BOOK]

    def _ai_snapshot(self, conn, bid):
        st = state_get(conn, self.uid, bid)
        tags = st.get("tags")
        if isinstance(tags, str):
            try:
                tags = json.loads(tags or "[]")
            except Exception:
                tags = []
        if not isinstance(tags, list):
            tags = []
        return {"status": st.get("status") or "unread", "fav": int(st.get("fav") or 0),
                "tags": [str(x) for x in tags][:AI_TAGS_PER_BOOK],
                "cur": int(st.get("cur") or 0), "pct": float(st.get("pct") or 0),
                "last_read": float(st.get("last_read") or 0)}

    def _ai_book(self, conn, bid):
        if not isinstance(bid, str) or not re.fullmatch(r"[0-9a-fA-F]{6,16}", bid.strip()):
            return None
        return get_book(conn, bid.strip(), self.uid)

    def _ai_slim(self, b):
        if not b:
            return None
        keep = ("id", "title", "name", "author", "series", "ext", "status", "fav", "tags",
                "pct", "cur", "chapters", "wc", "last_read", "size", "broken")
        return {k: b.get(k) for k in keep if k in b}

    def handle_assistant_get(self, path, qs):
        if not self._assistant_guard(write=False):
            return
        conn = db()
        try:
            if path == "/api/assistant/status":
                total = conn.execute("SELECT COUNT(*) AS c FROM books WHERE COALESCE(missing,0)=0 AND kind='book'").fetchone()["c"]
                return self.send_json({"ok": True, "app": APP, "version": VERSION, "lib_ready": lib_ready(),
                                       "total": total, "assistant_enabled": _assistant_enabled(),
                                       "read_only": not _assistant_enabled(), "write_ops": _AI_WRITE_OPS})
            if path == "/api/assistant/search":
                q = (qs.get("q", [""])[0] or "").strip()
                tag = (qs.get("tag", [""])[0] or "").strip()
                status = (qs.get("status", [""])[0] or "").strip()
                author = (qs.get("author", [""])[0] or "").strip()
                try:
                    limit = min(100, max(1, _safe_int(qs.get("limit", ["50"])[0], 50, 1, 100)))
                except Exception:
                    limit = 50
                rows = conn.execute(BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0 AND b.kind='book' ORDER BY b.added DESC",
                                    (self.uid,)).fetchall()
                books = [row_to_book(r) for r in rows]
                if q:
                    ql = q.lower()
                    books = [b for b in books if ql in ((b.get("title") or "") + " " + (b.get("author") or "") + " " +
                             b.get("name", "") + " " + (b.get("series") or "") + " " + " ".join(b.get("tags") or [])).lower()]
                if tag:
                    books = [b for b in books if tag in (b.get("tags") or [])]
                if status in self.AI_STATUSES:
                    books = [b for b in books if (b.get("status") or "unread") == status]
                if author:
                    books = [b for b in books if (b.get("author") or "").strip() == author]
                return self.send_json({"items": [self._ai_slim(b) for b in books[:limit]], "total": len(books)})
            m = re.match(r"^/api/assistant/book/([0-9a-fA-F]{6,16})$", path)
            if m:
                b = self._ai_book(conn, m.group(1))
                if not b:
                    return self._assistant_deny("SH-AI-008")
                return self.send_json({"book": self._ai_slim(b)})
            m = re.match(r"^/api/assistant/book/([0-9a-fA-F]{6,16})/progress$", path)
            if m:
                b = self._ai_book(conn, m.group(1))
                if not b:
                    return self._assistant_deny("SH-AI-008")
                st = self._ai_snapshot(conn, b["id"])
                return self.send_json({"book_id": b["id"], "progress": st})
            m = re.match(r"^/api/assistant/book/([0-9a-fA-F]{6,16})/bookmarks$", path)
            if m:
                bid = m.group(1)
                if not self._ai_book(conn, bid):
                    return self._assistant_deny("SH-AI-008")
                bms = [dict(r) for r in conn.execute(
                    "SELECT id, chapter, pct, snippet, note, created FROM bookmarks WHERE book_id=? AND user_id=? ORDER BY created DESC",
                    (bid, self.uid))]
                return self.send_json({"items": bms})
            m = re.match(r"^/api/assistant/book/([0-9a-fA-F]{6,16})/annotations$", path)
            if m:
                bid = m.group(1)
                if not self._ai_book(conn, bid):
                    return self._assistant_deny("SH-AI-008")
                rows = [dict(r) for r in conn.execute(
                    "SELECT id, chapter, chapter_title, quote, note, color, pct, created, updated FROM annotations WHERE book_id=? AND user_id=? ORDER BY chapter, created",
                    (bid, self.uid))]
                return self.send_json({"items": rows})
            if path == "/api/assistant/shelves":
                return self.send_json({"items": self._shelves_rows(conn)})
            if path == "/api/assistant/stats":
                return self.send_json(self.build_stats())
            if path == "/api/assistant/continue":
                books, speed = self._continue_items(conn)
                return self.send_json({"items": [self._ai_slim(b) for b in books], "speed_cpm": speed})
            if path == "/api/assistant/notes":
                q = (qs.get("q", [""])[0] or "").strip()
                where = ["a.user_id=?"]
                args = [self.uid]
                if q:
                    where.append("(a.quote LIKE ? OR a.note LIKE ?)")
                    args.extend(["%" + q + "%", "%" + q + "%"])
                rows = [dict(r) for r in conn.execute(
                    "SELECT a.id, a.book_id, a.chapter, a.chapter_title, a.quote, a.note, a.color, a.pct, a.created, a.updated, "
                    "COALESCE(NULLIF(b.title,''), b.name, '未知书籍') AS book_title, COALESCE(b.author,'') AS book_author "
                    "FROM annotations a LEFT JOIN books b ON b.id=a.book_id WHERE " + " AND ".join(where) +
                    " ORDER BY a.updated DESC, a.id DESC LIMIT 300", tuple(args))]
                return self.send_json({"items": rows})
            if path == "/api/assistant/export/notes":
                return self.api_annotations_export_all(qs)
            return self._assistant_deny("SH-SYSTEM-002")
        finally:
            conn.close()

    def handle_assistant_post(self, path):
        is_undo = path == "/api/assistant/undo"
        if not self._assistant_guard(write=not is_undo):
            return
        body = self._assistant_read_body()
        if self._ai_body_error:
            return self._assistant_deny(self._ai_body_error)
        conn = db()
        batch = {"ts": time.time(), "source": "assistant", "ops": []}
        try:
            plan = self._ai_plan(path, body, conn)
            if isinstance(plan, dict) and plan.get("_deny"):
                return self._assistant_deny(plan["_deny"])
            if plan == {"op": "undo"}:
                plan = [plan]
            if not plan:
                return self._assistant_deny("SH-SYSTEM-002")
            if is_undo and not _assistant_load_undo():
                return self._assistant_deny("SH-AI-009")
            # 写前轻量快照（整库 SQLite 备份），失败不阻断（批次内仍有前后值可撤销）
            try:
                backup_db()
            except Exception:
                pass
            results = []
            for item in plan:
                rec = self._ai_exec(conn, item)
                batch["ops"].append(rec)
                results.append(rec)
            conn.commit()
            for rec in batch["ops"]:
                add_oplog(conn, self.uid, "assistant_" + rec["op"],
                          "%s %s" % (rec.get("book_id") or "", rec.get("shelf_id") or ""))
            conn.commit()
            if not any(r["op"] == "undo" for r in results):
                _assistant_save_undo(batch)
            return self.send_json({"ok": True, "applied": len(results), "batch": len(batch["ops"]),
                                   "undoable": True, "ops": results})
        finally:
            conn.close()

    def _ai_targets(self, body):
        """支持单 book_id 或 book_ids 列表（≤200）。返回去重后的 bid 列表。"""
        bids = body.get("book_ids")
        if isinstance(bids, list):
            if len(bids) > ASSISTANT_MAX_BATCH:
                return None
            out = []
            for x in bids:
                x = str(x or "").strip()
                if x and x not in out:
                    out.append(x)
            return out[:ASSISTANT_MAX_BATCH]
        bid = body.get("book_id")
        if bid is None:
            return []
        bid = str(bid).strip()
        return [bid] if bid else []

    def _ai_plan(self, path, body, conn):
        if path == "/api/assistant/tag":
            bids = self._ai_targets(body)
            tags = self._ai_clean_tags(body.get("tags"))
            if not bids or not tags:
                return {"_deny": "SH-AI-007"}
            return [{"op": "tag", "book_id": b, "add": tags} for b in bids]
        if path == "/api/assistant/untag":
            bids = self._ai_targets(body)
            tags = self._ai_clean_tags(body.get("tags"))
            if not bids or not tags:
                return {"_deny": "SH-AI-007"}
            return [{"op": "untag", "book_id": b, "remove": tags} for b in bids]
        if path == "/api/assistant/status-set":
            bids = self._ai_targets(body)
            status = str(body.get("status") or "").strip()
            if not bids or status not in self.AI_STATUSES:
                return {"_deny": "SH-AI-007"}
            return [{"op": "status", "book_id": b, "status": status} for b in bids]
        if path == "/api/assistant/shelf-add":
            sid = _safe_int(body.get("shelf_id"), 0, 1, 9223372036854775807)
            bids = self._ai_targets(body)
            if sid <= 0 or not bids:
                return {"_deny": "SH-AI-007"}
            if not conn.execute("SELECT id FROM shelves WHERE id=? AND user_id=?", (sid, self.uid)).fetchone():
                return {"_deny": "SH-AI-008"}
            return [{"op": "member-add", "shelf_id": sid, "book_id": b} for b in bids]
        if path == "/api/assistant/shelf-remove":
            sid = _safe_int(body.get("shelf_id"), 0, 1, 9223372036854775807)
            bids = self._ai_targets(body)
            if sid <= 0 or not bids:
                return {"_deny": "SH-AI-007"}
            if not conn.execute("SELECT id FROM shelves WHERE id=? AND user_id=?", (sid, self.uid)).fetchone():
                return {"_deny": "SH-AI-008"}
            return [{"op": "member-remove", "shelf_id": sid, "book_id": b} for b in bids]
        if path == "/api/assistant/bookmark-add":
            bid = str(body.get("book_id") or "").strip()
            if not self._ai_book(conn, bid):
                return {"_deny": "SH-AI-008"}
            return [{"op": "bookmark", "book_id": bid,
                     "chapter": _safe_int(body.get("chapter"), 0, 0, 10_000_000),
                     "pct": _safe_float(body.get("pct"), 0.0, 0.0, 100.0),
                     "snippet": str(body.get("snippet") or "")[:120],
                     "note": str(body.get("note") or "")[:300]}]
        if path == "/api/assistant/note-add":
            bid = str(body.get("book_id") or "").strip()
            if not self._ai_book(conn, bid):
                return {"_deny": "SH-AI-008"}
            note = str(body.get("note") or "").strip()
            quote = str(body.get("quote") or "").strip()
            if not note and not quote:
                return {"_deny": "SH-AI-007"}
            color = str(body.get("color") or "yellow")[:16]
            if color not in ("yellow", "green", "blue", "pink", "purple", "underline"):
                color = "yellow"
            return [{"op": "note", "book_id": bid, "quote": quote[:600], "note": note[:2000], "color": color,
                     "chapter": _safe_int(body.get("chapter"), 0, 0, 10_000_000),
                     "pct": _safe_float(body.get("pct"), 0.0, 0.0, 100.0),
                     "chapter_title": str(body.get("chapter_title") or "").strip()[:120]}]
        if path == "/api/assistant/shelf-create":
            name = str(body.get("name") or "").strip()[:40]
            if not name:
                return {"_deny": "SH-AI-007"}
            return [{"op": "shelf-create", "name": name}]
        if path == "/api/assistant/undo":
            return {"op": "undo"}
        return None

    def _ai_exec(self, conn, item):
        op = item["op"]
        if op == "undo":
            return self._ai_undo(conn)
        if op in ("tag", "untag", "status"):
            b = self._ai_book(conn, item["book_id"])
            if not b:
                return {"op": op, "book_id": item["book_id"], "skipped": "missing"}
            snap = self._ai_snapshot(conn, b["id"])
            cur = list(snap["tags"])
            if op == "tag":
                for t in item["add"]:
                    if t not in cur:
                        cur.append(t)
            elif op == "untag":
                cur = [t for t in cur if t not in item["remove"]]
            cur = cur[:AI_TAGS_PER_BOOK]
            fields = {"tags": json.dumps(cur, ensure_ascii=False)}
            if op == "status":
                fields["status"] = item["status"]
            state_update(conn, self.uid, b["id"], **fields)
            return {"op": op, "book_id": b["id"], "before": snap, "after_tags": cur,
                    "after_status": (item["status"] if op == "status" else snap["status"])}
        if op in ("member-add", "member-remove"):
            sid, bid = item["shelf_id"], item["book_id"]
            if not self._ai_book(conn, bid):
                return {"op": op, "shelf_id": sid, "book_id": bid, "skipped": "missing"}
            existed = bool(conn.execute(
                "SELECT 1 FROM shelf_members WHERE shelf_id=? AND book_id=? AND user_id=?",
                (sid, bid, self.uid)).fetchone())
            if op == "member-add" and not existed:
                conn.execute("INSERT INTO shelf_members (user_id, shelf_id, book_id, added) VALUES (?,?,?,?)",
                             (self.uid, sid, bid, time.time()))
            elif op == "member-remove" and existed:
                conn.execute("DELETE FROM shelf_members WHERE shelf_id=? AND book_id=? AND user_id=?",
                             (sid, bid, self.uid))
            return {"op": op, "shelf_id": sid, "book_id": bid, "before_member": existed}
        if op == "bookmark":
            cur = conn.execute(
                "INSERT INTO bookmarks (user_id, book_id, chapter, pct, snippet, note, created) VALUES (?,?,?,?,?,?,?)",
                (self.uid, item["book_id"], item["chapter"], item["pct"], item["snippet"], item["note"], time.time()))
            return {"op": op, "book_id": item["book_id"], "row_id": cur.lastrowid}
        if op == "note":
            now = time.time()
            cur = conn.execute(
                "INSERT INTO annotations (user_id, book_id, chapter, chapter_title, quote, note, color, pct, created, updated) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (self.uid, item["book_id"], item["chapter"], item["chapter_title"], item["quote"], item["note"],
                 item["color"], item["pct"], now, now))
            return {"op": op, "book_id": item["book_id"], "row_id": cur.lastrowid}
        if op == "shelf-create":
            cur = conn.execute(
                "INSERT INTO shelves (user_id, name, rules, created) VALUES (?,?,?,?)",
                (self.uid, item["name"], json.dumps({"manual": True}, ensure_ascii=False), time.time()))
            return {"op": op, "shelf_id": cur.lastrowid, "name": item["name"]}
        return {"op": op, "skipped": "unknown"}

    def _ai_undo(self, conn):
        batch = _assistant_load_undo()
        if not batch or not isinstance(batch.get("ops"), list) or not batch["ops"]:
            return {"op": "undo", "skipped": "empty"}
        for rec in reversed(batch["ops"]):
            op = rec.get("op")
            try:
                if op in ("tag", "untag", "status"):
                    before = rec.get("before") or {}
                    fields = {}
                    if "tags" in before:
                        fields["tags"] = json.dumps(before["tags"], ensure_ascii=False)
                    if "status" in before:
                        fields["status"] = before["status"]
                    if fields:
                        state_update(conn, self.uid, rec["book_id"], **fields)
                elif op == "member-add":
                    conn.execute("DELETE FROM shelf_members WHERE shelf_id=? AND book_id=? AND user_id=?",
                                 (rec["shelf_id"], rec["book_id"], self.uid))
                elif op == "member-remove":
                    conn.execute("INSERT OR IGNORE INTO shelf_members (user_id, shelf_id, book_id, added) VALUES (?,?,?,?)",
                                 (self.uid, rec["shelf_id"], rec["book_id"], time.time()))
                elif op == "bookmark":
                    conn.execute("DELETE FROM bookmarks WHERE id=? AND book_id=? AND user_id=?",
                                 (rec.get("row_id"), rec.get("book_id"), self.uid))
                elif op == "note":
                    conn.execute("DELETE FROM annotations WHERE id=? AND book_id=? AND user_id=?",
                                 (rec.get("row_id"), rec.get("book_id"), self.uid))
                elif op == "shelf-create":
                    conn.execute("DELETE FROM shelf_members WHERE shelf_id=? AND user_id=?", (rec["shelf_id"], self.uid))
                    conn.execute("DELETE FROM shelves WHERE id=? AND user_id=?", (rec["shelf_id"], self.uid))
            except Exception:
                continue
        _assistant_clear_undo()
        return {"op": "undo", "restored": len(batch["ops"])}

    # 本机设置页（走正常 Web 会话 + CSRF；不是自动化令牌入口）
    def api_assistant_settings_get(self, qs):
        reveal = (qs.get("reveal", [""])[0] or "").strip() in ("1", "true", "yes")
        out = {"enabled": _assistant_enabled(), "token_present": bool(os.path.isfile(ASSISTANT_TOKEN_PATH))}
        if reveal and self._client_is_loopback():
            out["token"] = _assistant_token()
        return self.send_json(out)

    def api_assistant_settings_set(self, body):
        enable = bool(body.get("enable"))
        if body.get("action") == "reset":
            _assistant_reset_token()
        CFG["assistant_enabled"] = enable
        save_config()
        log("assistant control %s by local user %s" % ("enabled" if enable else "disabled", self.uid))
        return self.send_json({"ok": True, "enabled": enable,
                               "token_present": bool(os.path.isfile(ASSISTANT_TOKEN_PATH))})

    # ---------------- GET ----------------
    def _serve_web_static(self, rel, ctype=None, cache="no-cache"):
        rel = rel.replace("\\", "/").lstrip("/")
        if ".." in rel.split("/") or rel.startswith("."):
            return self.send_404()
        full = os.path.join(WEB_DIR, *rel.split("/"))
        return self.send_file(full, ctype, cache=cache)

    def do_GET(self):
        self._rid = ERR.new_rid()
        u = urllib.parse.urlparse(self.path)
        path = u.path
        qs = urllib.parse.parse_qs(u.query)
        if not self._host_ok():
            return self.send_json({"error": "forbidden"}, 403)
        if not self._lan_guard():
            return
        self._init_auth()
        try:
            if path == "/join":
                return self._serve_join_page(qs)
            if path in ("/", "/index.html"):
                return self._serve_web_static("index.html", "text/html; charset=utf-8")
            if path == "/favicon.ico":
                icon = os.path.join(WEB_DIR, "icons", "icon-192.png")
                if os.path.isfile(icon):
                    return self.send_file(icon, "image/png", cache="max-age=86400")
                self.send_response(204)
                self.end_headers()
                return
            if path == "/manifest.webmanifest":
                return self._serve_web_static("manifest.webmanifest", "application/manifest+json; charset=utf-8")
            if path == "/sw.js":
                return self._serve_web_static("sw.js", "application/javascript; charset=utf-8", cache="no-cache")
            if path in ("/app.js", "/share.js", "/i18n.js", "/shelf3d.js", "/overview.js", "/merge.js", "/lab.js", "/isbn.js", "/toolbox.js", "/enhance.js", "/motion.js", "/help-data.js"):
                return self._serve_web_static(path.lstrip("/"), "application/javascript; charset=utf-8", cache="no-cache")
            if path == "/motion.css":
                return self._serve_web_static("motion.css", "text/css; charset=utf-8", cache="no-cache")
            if path.startswith("/icons/") or path.startswith("/pdfjs/"):
                return self._serve_web_static(path.lstrip("/"), None, cache="max-age=86400")
            if path.startswith("/share/"):
                return self._serve_share_page(path)
            if path.startswith("/opds"):
                return self.handle_opds(path, qs)
            if path.startswith("/kosync/"):
                return self.handle_kosync("GET", path, qs, {})
            if path == "/api/errors/catalog":
                return self.send_json({"items": ERR.public_catalog(), "version": VERSION})
            if path == "/api/ping":
                return self.send_json({"app": APP, "version": VERSION, "share_mode": share_mode()})
            if path == "/api/health":
                return self.send_json({
                    "ok": True, "app": APP, "version": VERSION, "uptime": round(time.time() - START_TIME, 1),
                    "lib_ready": lib_ready(), "scan_running": bool(SCAN.get("running")),
                    "fts_running": bool(FTS.FTS.get("running")), "share_mode": share_mode(),
                    "boss_hidden": bool(BOSS_STATE.get("hidden")),
                    "engine": STELLA.health_brief(),
                })
            if EXTAPI.dispatch_public(self, "GET", path, qs, None):
                return
            if path == "/api/auth/state":
                a = dict(self._auth)
                a.pop("csrf", None)
                if self._auth.get("user"):
                    a["csrf"] = self._auth.get("csrf")
                    a["user"] = dict(self._auth["user"])
                return self.send_json({"auth": a})
            if path == "/api/bootstrap":
                return self.send_json(self.build_bootstrap())
            if path.startswith("/api/assistant/") and path != "/api/assistant/settings":
                return self.handle_assistant_get(path, qs)
            m = re.match(r"^/api/share/([A-Za-z0-9_\-]+)/(info|toc|content/(\d+)|raw|cover|asset)$", path)
            if m:
                return self.api_share_public(m.group(1), m.group(2), m.group(3), qs)
            if path.startswith("/api/"):
                if not self._need_auth():
                    return
                if EXTAPI.dispatch(self, "GET", path, qs, None):
                    return
                if path == "/api/books":
                    return self.api_books_list(qs)
                if path == "/api/calibre/probe":
                    return self.api_calibre_probe(qs)
                if path == "/api/meta":
                    return self.send_json(self.build_meta())
                if path == "/api/facets":
                    return self.api_facets(qs)
                if path == "/api/search":
                    return self.api_search_books(qs)
                if path == "/api/scan":
                    return self.send_json(dict(SCAN))
                if path == "/api/dupes":
                    return self.send_json(self.build_dupes())
                if path == "/api/dupes/compare":
                    return self.api_dupes_compare(qs)
                if path == "/api/stats":
                    return self.send_json(self.build_stats())
                if path == "/api/stats/reading":
                    return self.api_reading_stats()
                if path == "/api/continue_reading":
                    return self.api_continue_reading()
                if path == "/api/curate/overview":
                    return self.api_curate_overview()
                if path == "/api/oplog":
                    return self.api_oplog(qs)
                if path == "/api/backups":
                    if not self._need_admin():
                        return
                    return self.api_backups_list()
                if path == "/api/backup/download":
                    if not self._need_admin():
                        return
                    return self.api_backup_download(qs)
                if path == "/api/shelves":
                    return self.api_shelves_list()
                if path == "/api/rules":
                    if not self._need_admin():
                        return
                    return self.api_rules_get()
                if path == "/api/rules/export":
                    if not self._need_admin():
                        return
                    return self.api_rules_export(qs)
                if path == "/api/export_templates":
                    return self.api_export_templates_get()
                if path == "/api/auto_tag_rules":
                    return self.api_auto_tag_rules_list()
                if path == "/api/pipeline/jobs":
                    if not self._need_admin():
                        return
                    return self.api_pipeline_jobs()
                if path == "/api/lan/info":
                    return self.api_lan_info()
                if path == "/api/pair/status":
                    return self.api_pair_status(qs)
                if path == "/api/fts/status":
                    return self.api_fts_status()
                if path == "/api/logs":
                    if not self._need_admin():
                        return
                    return self.api_logs(qs)
                if path == "/api/users":
                    if not self._need_admin():
                        return
                    return self.api_users_list()
                if path == "/api/share/list":
                    return self.api_share_list()
                if path == "/api/forensics":
                    return self.api_forensics(qs)
                if path == "/api/forensics/export":
                    return self.api_forensics_export(qs)
                if path == "/api/quarantine":
                    return self.api_quarantine_list()
                if path == "/api/export_list":
                    return self.api_export_list(qs)
                if path == "/api/tags":
                    return self.api_tags_list()
                if path == "/api/annotations":
                    return self.api_annotations_all(qs)
                if path == "/api/annotations/export":
                    return self.api_annotations_export_all(qs)
                if path == "/api/settings/reader":
                    return self.api_get_reader_settings()
                if path == "/api/settings/prefs":
                    return self.api_get_prefs()
                if path == "/api/settings/export":
                    return self.api_export_prefs()
                if path == "/api/assistant/settings":
                    return self.api_assistant_settings_get(qs)
                m = re.match(r"^/api/book/([0-9a-f]{6,16})$", path)
                if m:
                    return self.api_book_detail(m.group(1))
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/cover$", path)
                if m:
                    return self.api_book_cover(m.group(1))
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/offline/(html|epub|info)$", path)
                if m:
                    return self.api_book_offline(m.group(1), m.group(2), qs)
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/toc$", path)
                if m:
                    return self.api_book_toc(m.group(1), qs)
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/content/(\d+)$", path)
                if m:
                    return self.api_book_content(m.group(1), int(m.group(2)), qs)
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/aux$", path)
                if m:
                    return self.api_book_aux(m.group(1), qs)
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/asset$", path)
                if m:
                    return self.api_book_asset(m.group(1), qs.get("p", [""])[0])
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/raw$", path)
                if m:
                    return self.api_book_raw(m.group(1))
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/cbz/(\d+)$", path)
                if m:
                    return self.api_book_cbz_page(m.group(1), int(m.group(2)))
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/annotations$", path)
                if m:
                    return self.api_annotations_list(m.group(1), qs)
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/annotations/export$", path)
                if m:
                    return self.api_annotations_export(m.group(1), qs)
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/search$", path)
                if m:
                    return self.api_book_search(m.group(1), qs)
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/chapter_health$", path)
                if m:
                    return self.api_book_chapter_health(m.group(1))
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/encoding$", path)
                if m:
                    return self.api_book_encoding_get(m.group(1))
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/layout$", path)
                if m:
                    return self.api_book_layout_get(m.group(1))
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/resolve-link$", path)
                if m:
                    return self.api_book_resolve_link(m.group(1), qs)
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/txt_rule$", path)
                if m:
                    return self.api_txt_rule_info(m.group(1))
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/scrape$", path)
                if m:
                    return self.api_scrape_search(m.group(1), qs)
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/epub_edit$", path)
                if m:
                    return self.api_epub_edit_info(m.group(1))
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/epub_backups$", path)
                if m:
                    return self.send_json({"items": list_epub_backups(m.group(1))})
                m = re.match(r"^/api/book/([0-9a-f]{6,16})/export_txt$", path)
                if m:
                    return self.api_export_txt(m.group(1))
                m = re.match(r"^/api/archive/([0-9a-f]{6,16})$", path)
                if m:
                    return self.api_archive_info(m.group(1))
                m = re.match(r"^/api/archive/([0-9a-f]{6,16})/extract_status$", path)
                if m:
                    return self.api_extract_status(m.group(1))
            return self.send_404()
        except BrokenPipeError:
            pass
        except Exception as e:
            log("GET %s error: %s" % (path, e))
            try:
                self.send_json({"code": "SH-SYSTEM-001", "error": "星流书阁遇到了一点小问题，已经记录下来"}, 500)
            except Exception:
                pass

    # ---------------- POST ----------------
    def do_POST(self):
        self._rid = ERR.new_rid()
        u = urllib.parse.urlparse(self.path)
        path = u.path
        qs = urllib.parse.parse_qs(u.query)
        if not self._host_ok():
            return self.send_json({"error": "forbidden"}, 403)
        if not self._lan_guard():
            return
        self._init_auth()
        try:
            if EXTAPI.dispatch_public(self, "POST", path, qs, None):
                return
            if path.startswith("/kosync/"):
                body = self.read_json()
                if self._check_body_error():
                    return
                return self.handle_kosync("POST", path, qs, body)
            if path in ("/api/login", "/api/first_run", "/api/logout"):
                return self.handle_auth_post(path)
            if path == "/api/local_recover":
                # 未登录也可调用，但只允许本机来源 + 严格同源 JSON 请求
                if not self._client_is_this_machine():
                    return self.send_json({"error": "只有星流书阁所在的这台电脑才能关闭局域网共享并回到本机模式"}, 403)
                if not self._origin_ok():
                    return self.send_json({"error": "forbidden origin"}, 403)
                ct = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ct != "application/json":
                    return self.send_json({"error": "Content-Type 必须是 application/json"}, 415)
                body = self.read_json()
                if self._check_body_error():
                    return
                return self.api_local_recover(body)
            if path.startswith("/api/assistant/") and path != "/api/assistant/settings":
                return self.handle_assistant_post(path)
            if not self._need_auth():
                return
            if path == "/api/upload":
                if self.role == "guest":
                    return self.send_json({"error": "访客账号只能阅读，不能修改"}, 403)
                if not self._check_write_request("binary"):
                    return
                return self.api_upload()
            if path == "/api/iteration/portable/import":
                if self.role == "guest":
                    return self.send_json({"error": "访客账号只能阅读，不能修改"}, 403)
                if not self._check_write_request("binary"):
                    return
                self.close_connection = True
                return ITERATION.handle_portable_import(self)
            if not self._check_write_request("json"):
                return
            if self.role == "guest":
                return self.send_json({"error": "访客账号只能阅读，不能修改"}, 403)
            if path == "/api/offline/sync/import":
                try:
                    _cl = int(self.headers.get("Content-Length") or 0)
                except Exception:
                    _cl = 0
                if _cl > 64 * 1024:
                    self.close_connection = True
                    return self.send_json({"code": "SH-OFFLINE-013", "error": "阅读记录文件太大了"}, 413)
            body = self.read_json()
            if self._check_body_error():
                return
            if EXTAPI.dispatch(self, "POST", path, qs, body):
                return
            if path == "/api/client/boss_state":
                if not self._client_is_this_machine():
                    return self.send_json({"error": "只有星流书阁所在的这台电脑才能设置老板键状态"}, 403)
                hidden = body.get("hidden")
                if not isinstance(hidden, bool):
                    return self.send_json({"error": "请求格式不对：hidden 必须是 true 或 false"}, 400)
                BOSS_STATE["hidden"] = hidden
                BOSS_STATE["ts"] = time.time()
                return self.send_json({"ok": True, "boss_hidden": BOSS_STATE["hidden"]})
            if path == "/api/pair/create":
                if not self._need_admin(): return
                return self.api_pair_create(body)
            if path == "/api/pair/revoke":
                if not self._need_admin(): return
                return self.api_pair_revoke(body)
            if path == "/api/pick_folder":
                if not self._client_is_loopback():
                    return self.send_json({"error": "选择文件夹对话框只能在服务端本机使用，请手动填写路径"}, 400)
                return self.api_pick_folder()
            if path == "/api/setup":
                if not self._need_admin(): return
                return self.api_setup(body)
            if path == "/api/scan":
                start_scan_async(bool(body.get("force")))
                return self.send_json(dict(SCAN))
            if path == "/api/share_mode":
                return self.api_share_mode(body)
            if path == "/api/config":
                if not self._need_admin(): return
                return self.api_config_set(body)
            if path == "/api/assistant/settings":
                if not self._need_admin(): return
                return self.api_assistant_settings_set(body)
            if path == "/api/users/create":
                if not self._need_admin(): return
                return self.api_user_create(body)
            if path == "/api/users/update":
                if not self._need_admin(): return
                return self.api_user_update(body)
            if path == "/api/users/delete":
                if not self._need_admin(): return
                return self.api_user_delete(body)
            if path == "/api/password":
                return self.api_change_password(body)
            if path == "/api/settings/reader":
                return self.api_set_reader_settings(body)
            if path == "/api/settings/prefs":
                return self.api_set_prefs(body)
            if path == "/api/settings/prefs/reset":
                return self.api_reset_prefs(body)
            if path == "/api/settings/import":
                return self.api_import_prefs(body)
            if path == "/api/shelves":
                return self.api_shelves_save(body)
            if path == "/api/shelves/delete":
                return self.api_shelves_delete(body)
            if path == "/api/annotations":
                return self.api_annotations_save(body)
            if path == "/api/annotations/delete":
                return self.api_annotations_delete(body)
            if path == "/api/tags/rename":
                return self.api_tag_rename(body)
            if path == "/api/tags/delete":
                return self.api_tag_delete(body)
            if path == "/api/batch":
                return self.api_batch(body)
            if path == "/api/ops/batch_replace":
                return self.api_batch_replace(body)
            if path == "/api/ops/rename_preview":
                return self.api_rename_preview(body)
            if path == "/api/ops/rename_apply":
                return self.api_rename_apply(body)
            if path == "/api/ops/epub_merge":
                return self.api_epub_merge(body)
            if path == "/api/ops/epub_split":
                return self.api_epub_split(body)
            if path == "/api/ops/quarantine":
                return self.api_quarantine(body)
            if path == "/api/ops/restore":
                return self.api_quarantine_restore(body)
            if path == "/api/quarantine/reveal":
                return self.api_quarantine_reveal(body)
            if path == "/api/quarantine/purge":
                if not self._need_admin(): return
                return self.api_quarantine_purge(body)
            if path == "/api/dupes/merge":
                return self.api_dupes_merge(body)
            if path == "/api/dupes/ignore":
                return self.api_dupes_ignore(body)
            if path == "/api/dupes/unignore":
                return self.api_dupes_unignore(body)
            if path == "/api/offline/sync/import":
                return self.api_offline_sync_import(body)
            if path == "/api/fts/index":
                if not self._need_admin(): return
                ok = FTS.start_index(bool(body.get("force")))
                return self.send_json({"ok": ok, "status": FTS.status()})
            if path == "/api/fts/clear":
                if not self._need_admin(): return
                FTS.clear_index()
                return self.send_json({"ok": True})
            if path == "/api/backup/create":
                if not self._need_admin(): return
                return self.api_backup_create()
            if path == "/api/backup/restore":
                if not self._need_admin(): return
                return self.api_backup_restore(body)
            if path == "/api/backup/validate":
                if not self._need_admin(): return
                return self.api_backup_validate(body)
            if path == "/api/rules/import":
                if not self._need_admin(): return
                return self.api_rules_import(body)
            if path == "/api/rules/delete":
                if not self._need_admin(): return
                return self.api_rules_delete(body)
            if path == "/api/password_dict":
                if not self._need_admin(): return
                return self.api_password_dict_save(body)
            if path == "/api/export_templates/save":
                if not self._need_admin(): return
                return self.api_export_templates_save(body)
            if path == "/api/export_templates/delete":
                if not self._need_admin(): return
                return self.api_export_templates_delete(body)
            if path == "/api/export_templates/active":
                if not self._need_admin(): return
                return self.api_export_templates_active(body)
            if path == "/api/auto_tag_rules/save":
                return self.api_auto_tag_rules_save(body)
            if path == "/api/auto_tag_rules/delete":
                return self.api_auto_tag_rules_delete(body)
            if path == "/api/auto_tag_rules/apply":
                return self.api_auto_tag_rules_apply()
            if path == "/api/local_import":
                if not self._client_is_this_machine():
                    return self.send_json({"error": "本机导入只允许星流书阁所在的电脑调用"}, 403)
                return self.api_local_import(body)
            if path == "/api/pipeline/preview":
                if not self._need_admin(): return
                return self.api_pipeline_preview(body)
            if path == "/api/pipeline/apply":
                if not self._need_admin(): return
                return self.api_pipeline_apply(body)
            if path == "/api/pipeline/undo":
                if not self._need_admin(): return
                return self.api_pipeline_undo(body)
            if path == "/api/calibre/preview":
                return self.api_calibre_preview(body)
            if path == "/api/calibre/import":
                return self.api_calibre_import(body)
            if path == "/api/calibre/undo":
                return self.api_calibre_undo(body)
            if path == "/api/share/create":
                return self.api_share_create(body)
            if path == "/api/share/revoke":
                return self.api_share_revoke(body)
            if path == "/api/shutdown":
                if not self._client_is_loopback():
                    return self.send_json({"error": "只能在服务端本机关闭服务"}, 403)
                self.send_json({"ok": True})
                threading.Thread(target=lambda: (time.sleep(0.4), os._exit(0)), daemon=True).start()
                return
            if path == "/api/books/batch_meta":
                return self.api_batch_meta(body)
            if path == "/api/books/batch_meta/undo":
                return self.api_batch_meta_undo(body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/to_epub$", path)
            if m:
                return self.api_book_to_epub(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/progress$", path)
            if m:
                return self.api_update_progress(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/meta$", path)
            if m:
                return self.api_update_meta(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/meta_edit$", path)
            if m:
                return self.api_meta_edit(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/bookmark$", path)
            if m:
                return self.api_add_bookmark(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/bookmark_delete$", path)
            if m:
                return self.api_del_bookmark(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/open$", path)
            if m:
                return self.api_open_book(m.group(1), False)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/reveal$", path)
            if m:
                return self.api_open_book(m.group(1), True)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/epub_edit$", path)
            if m:
                return self.api_epub_edit_save(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/epub_cover$", path)
            if m:
                return self.api_epub_cover(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/epub_replace$", path)
            if m:
                return self.api_epub_replace(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/epub_restore$", path)
            if m:
                return self.api_epub_restore(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/epub_check$", path)
            if m:
                return self.api_epub_check(m.group(1))
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/epub_repair$", path)
            if m:
                return self.api_epub_repair(m.group(1))
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/txt_rule$", path)
            if m:
                return self.api_txt_rule_save(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/encoding$", path)
            if m:
                return self.api_book_encoding_save(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/layout$", path)
            if m:
                return self.api_book_layout_save(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/txt2epub$", path)
            if m:
                return self.api_txt2epub(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/clean_txt$", path)
            if m:
                return self.api_clean_txt(m.group(1), body)
            m = re.match(r"^/api/book/([0-9a-f]{6,16})/scrape_apply$", path)
            if m:
                return self.api_scrape_apply(m.group(1), body)
            m = re.match(r"^/api/archive/([0-9a-f]{6,16})/extract$", path)
            if m:
                return self.api_extract_start(m.group(1))
            return self.send_404()
        except BrokenPipeError:
            pass
        except Exception as e:
            log("POST %s error: %s" % (path, e))
            try:
                self.send_json({"code": "SH-SYSTEM-001", "error": "星流书阁遇到了一点小问题，已经记录下来"}, 500)
            except Exception:
                pass

    # ---------------- API 实现 ----------------
    # ---------- EPUB 编辑 ----------
    def _epub_book_guard(self, bid):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            self.send_404("书籍不存在")
            return None
        if b.get("broken"):
            self.send_json({"error": "这个 EPUB 是残缺文件（没下载完整），无法编辑"}, 400)
            return None
        if not FORMATS.is_epub_container(b["ext"]):
            self.send_json({"error": "目前只能编辑 EPUB 类文件（含 iBooks / OEB 容器）"}, 400)
            return None
        return b

    def api_epub_edit_info(self, bid):
        b = self._epub_book_guard(bid)
        if not b:
            return
        full = os.path.join(LIB_DIR, b["relpath"])
        try:
            eb = EpubBook(full)
            try:
                info = {
                    "title": eb.title or b.get("title") or "",
                    "author": eb.author or "", "series": eb.series or "",
                    "publisher": eb.publisher or "", "language": eb.language or "",
                    "description": eb.description or "",
                    "chapters": len(eb.spine_paths), "size": os.path.getsize(full),
                }
            finally:
                eb.close()
            info["backups"] = list_epub_backups(bid)
            return self.send_json({"book": b, "meta": info})
        except Exception as e:
            return self.send_json({"error": "读取 EPUB 失败：%s" % e}, 500)

    def api_epub_edit_save(self, bid, body):
        b = self._epub_book_guard(bid)
        if not b:
            return
        full = os.path.join(LIB_DIR, b["relpath"])
        keys = ("title", "author", "series", "publisher", "language", "description")
        fields = {}
        for k in keys:
            if k in body and body[k] is not None:
                fields[k] = str(body[k]).strip()
        if "title" in fields and not fields["title"]:
            return self.send_json({"error": "书名不能为空"}, 400)
        for k in fields:
            if len(fields[k]) > (2000 if k == "description" else 160):
                return self.send_json({"error": "内容太长：" + k}, 400)
        try:
            backup_epub(bid, full)
            epub_set_metadata(full, fields)
        except Exception as e:
            return self.send_json({"error": "写入 EPUB 失败：%s" % e}, 500)
        nb = refresh_book_row(bid, self.uid)
        msg = "已保存到 EPUB"
        if body.get("rename_file") and nb:
            t = nb.get("title") or nb.get("name") or "book"
            au = (nb.get("author") or "").split("/")[0].strip()
            base = (t + (" - " + au if au else "")).strip()
            base = re.sub(r'[\\/:*?"<>|\r\n]+', " ", base).strip(" .")
            base = base[:80] or "book"
            newname = base + ".epub"
            d = posixpath.dirname(b["relpath"])
            target_rel = (d + "/" + newname) if d else newname
            target_abs = os.path.join(LIB_DIR, *target_rel.split("/"))
            if os.path.normcase(target_abs) != os.path.normcase(full):
                if os.path.exists(target_abs):
                    msg = "元数据已保存；但已存在同名文件，未改文件名"
                else:
                    try:
                        os.rename(full, target_abs)
                        conn = db()
                        try:
                            conn.execute("UPDATE books SET relpath=?, name=? WHERE id=?", (target_rel, newname, bid))
                            conn.commit()
                            r = conn.execute(BOOK_SELECT + "WHERE b.id=?", (self.uid, bid)).fetchone()
                            nb = row_to_book(r) if r else nb
                        finally:
                            conn.close()
                        msg = "已保存，并重命名为 " + newname
                    except Exception as e:
                        msg = "元数据已保存；重命名失败：" + str(e)[:60]
        return self.send_json({"ok": True, "message": msg, "book": nb})

    def api_epub_cover(self, bid, body):
        b = self._epub_book_guard(bid)
        if not b:
            return
        data = str(body.get("data") or "")
        if data.strip().startswith("data:") and "," in data:
            data = data.split(",", 1)[1]
        try:
            img = base64.b64decode(data)
        except Exception:
            return self.send_json({"error": "图片数据无效"}, 400)
        if len(img) < 100 or len(img) > 10 * 1024 * 1024:
            return self.send_json({"error": "图片大小不合适（需小于 10MB）"}, 400)
        full = os.path.join(LIB_DIR, b["relpath"])
        try:
            backup_epub(bid, full)
            epub_set_cover(full, img)
        except Exception as e:
            return self.send_json({"error": "写入封面失败：%s" % e}, 500)
        invalidate_cover(bid)
        nb = refresh_book_row(bid, self.uid)
        return self.send_json({"ok": True, "book": nb})

    def api_epub_replace(self, bid, body):
        b = self._epub_book_guard(bid)
        if not b:
            return
        find = str(body.get("find") or "")
        repl = str(body.get("replace") or "")
        apply = bool(body.get("apply"))
        if not find.strip():
            return self.send_json({"error": "请输入要查找的文字"}, 400)
        if len(find) > 80 or len(repl) > 200:
            return self.send_json({"error": "查找/替换内容太长（查找≤80字，替换≤200字）"}, 400)
        full = os.path.join(LIB_DIR, b["relpath"])
        try:
            if apply:
                backup_epub(bid, full)
            res = epub_replace_text(full, find, repl, apply=apply)
            if apply and res["count"]:
                res["message"] = "已替换 %d 处（%d 个章节文件）" % (res["count"], res["files"])
            return self.send_json(res)
        except Exception as e:
            return self.send_json({"error": "处理失败：%s" % e}, 500)

    def api_epub_restore(self, bid, body):
        b = self._epub_book_guard(bid)
        if not b:
            return
        name = str(body.get("name") or "")
        if ("/" in name) or ("\\" in name) or (".." in name) or not name.startswith(bid + "-") or not name.endswith(".epub"):
            return self.send_json({"error": "备份名无效"}, 400)
        src = os.path.join(EPUB_BACKUP_DIR, name)
        if not os.path.isfile(src):
            return self.send_404("备份不存在")
        full = os.path.join(LIB_DIR, b["relpath"])
        try:
            backup_epub(bid, full)
            shutil.copy2(src, full)
        except Exception as e:
            return self.send_json({"error": "恢复失败：%s" % e}, 500)
        invalidate_cover(bid)
        nb = refresh_book_row(bid, self.uid)
        return self.send_json({"ok": True, "book": nb, "message": "已恢复备份"})

    def api_export_txt(self, bid):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            return self.send_404("书籍不存在")
        if b.get("broken"):
            return self.send_json({"error": "这本书的文件不完整或已损坏，无法导出 TXT"}, 400)
        full = os.path.join(LIB_DIR, b["relpath"])
        try:
            if FORMATS.is_epub_container(b["ext"]):
                text = epub_to_text(full)
            elif b["ext"] in TEXT_READ_EXTS:
                text = txt_get(bid, full)["text"]
            else:
                return self.send_json({"error": "目前支持把 EPUB 与文本文档类格式（TXT/FB2/DOCX/RTF/HTML/UMD/MOBI 等）导出为 TXT"}, 400)
        except Exception as e:
            return self.send_json({"error": "导出失败：%s" % e}, 500)
        title = (b.get("title") or os.path.splitext(b.get("name") or "book")[0]).strip()
        fname = re.sub(r'[\\/:*?"<>|\r\n]+', " ", title).strip(" .")[:80] or "book"
        data = ("\ufeff" + text + "\r\n").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(fname + ".txt"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    # ---------- 标签管理 ----------
    def api_tags_list(self):
        conn = db()
        try:
            rows = conn.execute(
                "SELECT s.tags AS tags FROM user_book_state s JOIN books b ON b.id=s.book_id "
                "WHERE s.user_id=? AND COALESCE(b.missing,0)=0", (self.uid,)).fetchall()
        finally:
            conn.close()
        m = {}
        for r in rows:
            try:
                tags = json.loads(r["tags"] or "[]")
            except Exception:
                tags = []
            for t in tags:
                m[t] = m.get(t, 0) + 1
        items = sorted(({"name": k, "count": v} for k, v in m.items()), key=lambda x: (-x["count"], x["name"]))
        return self.send_json({"tags": items})

    def _tag_update_all(self, fn):
        conn = db()
        try:
            rows = conn.execute("SELECT book_id, tags FROM user_book_state WHERE user_id=?", (self.uid,)).fetchall()
            changed = 0
            for r in rows:
                try:
                    tags = json.loads(r["tags"] or "[]")
                except Exception:
                    tags = []
                nt = fn(tags)
                if nt is not None and nt != tags:
                    conn.execute("UPDATE user_book_state SET tags=? WHERE user_id=? AND book_id=?",
                                 (json.dumps(nt, ensure_ascii=False), self.uid, r["book_id"]))
                    changed += 1
            conn.commit()
            return changed
        finally:
            conn.close()

    def api_tag_rename(self, body):
        src = str(body.get("from") or "").strip()
        dst = str(body.get("to") or "").strip()[:24]
        if not src or not dst:
            return self.send_json({"error": "标签名不能为空"}, 400)

        def f(tags):
            if src not in tags:
                return None
            out = []
            for t in tags:
                v = dst if t == src else t
                if v not in out:
                    out.append(v)
            return out

        n = self._tag_update_all(f)
        return self.send_json({"ok": True, "updated": n})

    def api_tag_delete(self, body):
        name = str(body.get("name") or "").strip()
        if not name:
            return self.send_json({"error": "缺少标签名"}, 400)

        def f(tags):
            if name not in tags:
                return None
            return [t for t in tags if t != name]

        n = self._tag_update_all(f)
        return self.send_json({"ok": True, "updated": n})

    def api_pick_folder(self):
        """弹 Windows 原生「选择文件夹」对话框，返回所选路径。
        隐藏服务进程直接 ShowDialog 不会抢前台，可能被浏览器挡在后台；这里在 PowerShell
        里建一个屏幕中央的 TopMost 小 owner 窗体先 Show()，再 $f.ShowDialog($owner)。
        owner 必须位于可见屏幕内：FolderBrowserDialog 会相对 owner 居中，放在屏幕外
        会把对话框也带到屏幕外（表现为点了「浏览…」后一直等待、弹窗不出现）。
        同一时间只允许一个弹窗。"""
        global _PICK_FOLDER_BUSY
        with _PICK_FOLDER_LOCK:
            if _PICK_FOLDER_BUSY:
                return self.send_json({"path": "", "error": "文件夹选择框已经打开了，请先完成或关闭当前弹窗，再点一次「浏览…」。"})
            _PICK_FOLDER_BUSY = True
        ps = (
            "Add-Type -AssemblyName System.Windows.Forms;"
            "Add-Type -AssemblyName System.Drawing;"
            "$wa = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea;"
            "$owner = New-Object System.Windows.Forms.Form;"
            "$owner.ShowInTaskbar = $false;"
            "$owner.StartPosition = 'Manual';"
            "$owner.Location = New-Object System.Drawing.Point([int]($wa.Left + $wa.Width / 2), [int]($wa.Top + $wa.Height / 2));"
            "$owner.Size = New-Object System.Drawing.Size(1, 1);"
            "$owner.FormBorderStyle = 'None';"
            "$owner.TopMost = $true;"
            "$owner.Show();"
            "$owner.Activate();"
            "$f = New-Object System.Windows.Forms.FolderBrowserDialog;"
            "$f.Description = '选择你的小说 / 电子书文件夹';"
            "$f.ShowNewFolderButton = $true;"
            "$r = $f.ShowDialog($owner);"
            "$owner.Close();"
            "if ($r -eq 'OK') { [Console]::OutputEncoding = [Text.Encoding]::UTF8; Write-Output $f.SelectedPath }"
        )
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps],
                               capture_output=True, timeout=600,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            out = r.stdout.decode("utf-8", "ignore").strip()
            if not out:
                out = r.stdout.decode("gbk", "ignore").strip()
            if not out and getattr(r, "returncode", 0) not in (0, None):
                return self.send_json({"path": "", "error": "打不开系统文件夹选择框，请手动填写或粘贴文件夹路径。"})
            return self.send_json({"path": out})
        except subprocess.TimeoutExpired:
            return self.send_json({"path": "", "error": "文件夹选择框等待超时，请再点一次「浏览…」重试。"})
        except Exception as e:
            log("pick_folder failed: %s %s" % (type(e).__name__, SAFE.strip_abs_paths(str(e))))
            return self.send_json({"path": "", "error": "打不开系统文件夹选择框，请手动填写或粘贴文件夹路径。"})
        finally:
            with _PICK_FOLDER_LOCK:
                _PICK_FOLDER_BUSY = False

    def api_setup(self, body):
        global LIB_DIR
        if not self._need_admin():
            return
        if not self._host_ok():
            return self.send_json({"error": "forbidden"}, 403)
        if SCAN["running"]:
            return self.send_json({"error": "正在整理书库，请稍等几秒再试"}, 400)
        raw = str(body.get("library_dir") or "").strip().strip('"').strip("'").strip()
        if not raw:
            return self.send_json({"error": "请填写或选择书库文件夹"}, 400)
        raw = os.path.expanduser(raw)
        if not os.path.isdir(raw):
            return self.send_json({"error": "找不到这个文件夹，请检查路径是否正确：" + raw}, 400)
        new_dir = os.path.abspath(raw)
        old_dir = LIB_DIR
        LIB_DIR = new_dir
        CFG["library_dir"] = new_dir
        save_config()
        if old_dir and os.path.normcase(old_dir) != os.path.normcase(new_dir):
            # 换了书库：清空旧索引与封面缓存，从头建立（旧库已由 backup_db 自动备份）
            try:
                conn = db()
                conn.execute("DELETE FROM books")
                conn.execute("DELETE FROM bookmarks")
                conn.execute("DELETE FROM user_book_state")
                conn.execute("DELETE FROM annotations")
                conn.execute("DELETE FROM quarantine")
                conn.commit()
                conn.close()
                FTS.clear_index()
            except Exception:
                pass
            try:
                for fn in os.listdir(COVERS_DIR):
                    p = os.path.join(COVERS_DIR, fn)
                    if os.path.isfile(p):
                        os.remove(p)
            except Exception:
                pass
        init_db()
        start_scan_async(True)
        return self.send_json({"ok": True, "library_dir": new_dir, "scan": dict(SCAN)})

    def build_bootstrap(self):
        a = self._auth
        base = {
            "app": APP, "version": VERSION, "setup": False, "lib_dir": "",
            "tools": {"archive": bool(TOOLS["archive"]), "bundled_7zip": bool(TOOLS["bundled"]),
                      "7z": bool(TOOLS["7z"])},
            "scan": dict(SCAN), "fts": FTS.status(),
            "auth": {"share_mode": a["share_mode"], "need_login": a["need_login"], "first_run": a["first_run"],
                     "user": a["user"], "csrf": a["csrf"], "lan_urls": a["lan_urls"],
                     "local_auto": bool(a.get("local_auto", False))},
            "config": {"fulltext": bool(CFG.get("fulltext", True)), "share_mode": bool(CFG.get("share_mode")),
                       "auto_backup_daily": bool(CFG.get("auto_backup_daily", False)),
                       "assistant_enabled": bool(CFG.get("assistant_enabled", False))},
            "books": [], "total": 0, "meta": {"counts": {}, "tags": [], "shelves": []}, "settings": {},
        }
        if a["need_login"]:
            base["setup"] = False
            return base
        if not lib_ready():
            base["setup"] = True
            return base
        conn = db()
        try:
            rows = conn.execute(
                BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0 AND b.kind='book' ORDER BY "
                "(COALESCE(s.last_read,0)>0) DESC, COALESCE(s.last_read,0) DESC, b.added DESC LIMIT 60",
                (self.uid,)).fetchall()
            books = [row_to_book(r) for r in rows]
            total = conn.execute("SELECT COUNT(*) AS c FROM books WHERE COALESCE(missing,0)=0 AND kind='book'").fetchone()["c"]
            meta = self._assemble_meta(conn)
            try:
                cont_books, cont_speed = self._continue_items(conn)
            except Exception:
                cont_books, cont_speed = [], 350
            try:
                settings = load_reader_settings(conn, self.uid)
            except Exception:
                settings = {}
        finally:
            conn.close()
        base.update(setup=False, lib_dir=LIB_DIR, books=books, total=total, meta=meta, settings=settings,
                    continue_books=cont_books, speed_cpm=cont_speed)
        return base

    def build_dupes(self):
        if not lib_ready():
            return {"groups": [], "total": 0, "ignored": [], "ignored_count": 0}
        conn = db()
        try:
            rows = conn.execute(BOOK_SELECT + "WHERE b.kind='book' AND COALESCE(b.missing,0)=0", (self.uid,)).fetchall()
            books = [row_to_book(r) for r in rows]
            ign_rows = [dict(r) for r in conn.execute(
                "SELECT sig, ids, titles, created FROM dupe_ignore ORDER BY created DESC").fetchall()]
        finally:
            conn.close()
        ignored_sigs = {r["sig"] for r in ign_rows}
        groups = build_dupe_groups(books, ignored_sigs)
        bset = {b["id"] for b in books}
        ignored = []
        for r in ign_rows:
            try:
                ids = json.loads(r["ids"] or "[]")
            except Exception:
                ids = []
            ignored.append({"sig": r["sig"], "ids": ids, "titles": r["titles"] or "", "created": r["created"] or 0,
                            "still_exists": any(i in bset for i in ids)})
        return {"groups": groups, "total": sum(g["count"] for g in groups), "ignored": ignored, "ignored_count": len(ignored)}

    def api_dupes_compare(self, qs):
        """逐本对比：章节数、字数、目录、首章摘要并排查看；跨格式不同指纹给「疑似同一本」提示。"""
        raw = (qs.get("ids", [""])[0] or "").strip()
        ids = [x.strip() for x in raw.split(",") if x.strip()][:6]
        if len(ids) < 2:
            return self.send_json({"error": "至少选择两本书进行对比"}, 400)
        conn = db()
        try:
            books = []
            for bid in ids:
                b = get_book(conn, bid, self.uid)
                if b:
                    books.append(b)
        finally:
            conn.close()
        if len(books) < 2:
            return self.send_json({"error": "书籍不存在或已被清理"}, 400)
        items = []
        for b in books:
            full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
            ext = b["ext"]
            toc = []
            summary = ""
            note = ""
            try:
                if FORMATS.is_epub_container(ext):
                    eb = EpubBook(full)
                    try:
                        toc = [c["t"] for c in eb.chapters()][:80]
                        for i in range(min(4, len(eb.spine_paths))):
                            try:
                                html = eb.chapter_html(i, "_")
                            except Exception:
                                continue
                            txt = htmlmod.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)))
                            txt = re.sub(r"\s+", " ", txt).strip()
                            if len(txt) >= 20:
                                summary = txt[:600]
                                break
                    finally:
                        eb.close()
                elif ext in TEXT_READ_EXTS:
                    item = txt_get(b["id"], full)
                    chs = item.get("chapters") or []
                    text = item.get("text") or ""
                    toc = [t for _, t in chs][:80]
                    if chs:
                        st = chs[0][0]
                        en = chs[1][0] if len(chs) > 1 else min(len(text), st + 2000)
                        summary = re.sub(r"\s+", " ", text[st:en]).strip()[:600]
                    else:
                        summary = re.sub(r"\s+", " ", text[:600]).strip()
                elif ext in COMIC_EXTS:
                    pages, _ci = _comic_list(full, ext)
                    toc = ["第 %d 页" % (i + 1) for i in range(min(len(pages), 30))]
                    summary = "（漫画，共 %d 页）" % len(pages)
                elif ext == "pdf":
                    toc = ["PDF 文档"]
                    summary = "（PDF 文件：用内置 PDF 阅读器阅读，暂不能直接提取首章文字摘要）"
            except Exception as e:
                note = str(e)[:160]
            items.append({
                "id": b["id"], "title": b.get("title") or b["name"], "name": b["name"],
                "author": b.get("author") or "", "ext": ext, "size": b.get("size") or 0,
                "chapters": b.get("chapters") or 0, "wc": b.get("wc") or 0,
                "status": b.get("status") or "unread", "pct": b.get("pct") or 0,
                "tags": b.get("tags") or [], "fp": b.get("fp") or "", "relpath": b.get("relpath") or "",
                "toc": toc, "toc_total": len(toc), "summary": summary[:600], "note": note,
            })
        fps = {x["fp"] for x in items if x.get("fp")}
        exts = []
        for x in items:
            if x["ext"] not in exts:
                exts.append(x["ext"])
        same_content = len(fps) == 1 and all(x.get("fp") for x in items)
        cross = len(exts) > 1
        hint = ""
        if cross and not same_content:
            hint = "这些书的格式不同（%s），文件内容指纹也不同，不能判定为「内容完全相同」；如果书名、章节数或正文相似，它们属于「疑似同一本」的不同版本，请并排核对后人工决定保留哪本。" % " / ".join(e.upper() for e in exts)
        elif same_content:
            hint = "这些文件的内容指纹完全一致（内容完全相同）。"
        return self.send_json({"items": items, "cross_format": cross, "same_content": same_content, "hint": hint})

    def build_stats(self):
        if not lib_ready():
            return {"total": 0, "book": 0, "archive": 0, "other": 0, "size": 0,
                    "unread": 0, "reading": 0, "done": 0, "fav": 0, "ext": {}, "quarantine": 0}
        conn = db()
        try:
            books = [row_to_book(r) for r in conn.execute(
                BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0", (self.uid,)).fetchall()]
            qn = conn.execute("SELECT COUNT(*) AS c FROM quarantine").fetchone()["c"]
        finally:
            conn.close()
        st = {"total": len(books), "book": 0, "archive": 0, "other": 0,
              "size": 0, "unread": 0, "reading": 0, "done": 0, "fav": 0, "ext": {}, "quarantine": qn}
        for b in books:
            st[b["kind"]] = st.get(b["kind"], 0) + 1
            st["size"] += b["size"]
            if b["kind"] == "book":
                st[b["status"]] = st.get(b["status"], 0) + 1
                if b["fav"]:
                    st["fav"] += 1
                st["ext"][b["ext"]] = st["ext"].get(b["ext"], 0) + 1
        return st

    def api_book_detail(self, bid):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            if not b:
                return self.send_404("书籍不存在")
            bms = [dict(r) for r in conn.execute(
                "SELECT id, chapter, pct, snippet, note, created FROM bookmarks WHERE book_id=? AND user_id=? ORDER BY created DESC",
                (bid, self.uid))]
            ann = conn.execute("SELECT COUNT(*) AS c FROM annotations WHERE book_id=? AND user_id=?", (bid, self.uid)).fetchone()["c"]
            rv = conn.execute("SELECT rating, note, updated FROM book_review WHERE user_id=? AND book_id=?",
                              (self.uid, bid)).fetchone()
            b["rating"] = int((rv["rating"] if rv else 0) or 0)
            b["review"] = ({"rating": int(rv["rating"] or 0), "note": str(rv["note"] or ""), "updated": float(rv["updated"] or 0)}
                           if rv else {"rating": 0, "note": "", "updated": 0})
            try:
                ITERATION.normalize_book_authors([b], ITERATION.alias_map(conn))
            except Exception:
                pass
            b["remaining_minutes"] = remaining_minutes_for(b, reading_speed_cpm(conn, self.uid))
            conn.close()
        except Exception:
            conn.close()
            raise
        # 书名/作者显示走 target=title 净化（仅展示，不写 DB；raw 可由配置/前端另行取原文）
        for _mf in ("title", "author", "series"):
            if b.get(_mf):
                b[_mf], _ = self._purify_text_safe(self.uid, bid, None, str(b[_mf]), target="title")
        return self.send_json({"book": b, "bookmarks": bms, "annotations_count": ann})

    def _send_cover_404(self):
        return self.send_json({"code": "SH-BOOK-008", "error": "这本书没有封面"}, 404)

    def api_book_cover(self, bid):
        conn = db()
        try:
            r = conn.execute("SELECT * FROM books WHERE id=? AND COALESCE(missing,0)=0", (bid,)).fetchone()
        finally:
            conn.close()
        if not r:
            return self.send_404()
        row = dict(r)
        cached = None
        for e in ("jpg", "jpeg", "png", "gif", "webp", "bmp"):
            fp = os.path.join(COVERS_DIR, bid + "." + e)
            if os.path.exists(fp):
                cached = fp
                break
        if cached:
            ctype = mimetypes.guess_type(cached)[0] or "image/jpeg"
            return self.send_file(cached, ctype, cache="max-age=86400")
        if row["ext"] in COMIC_EXTS:
            # 漫画用第一页当封面（缓存到 covers/，下次直接命中）
            try:
                data, ct = _comic_page(os.path.join(LIB_DIR, row["relpath"]), row["ext"], 0)
                e = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif",
                     "image/bmp": "bmp", "image/avif": "avif", "image/tiff": "tif"}.get(ct, "jpg")
                fp = os.path.join(COVERS_DIR, bid + "." + e)
                with open(fp, "wb") as f:
                    f.write(data)
                return self.send_file(fp, ct, cache="max-age=86400")
            except Exception:
                return self._send_cover_404()
        if not row["has_cover"] or not FORMATS.is_epub_container(row["ext"]):
            return self._send_cover_404()
        full = os.path.join(LIB_DIR, row["relpath"])
        try:
            eb = EpubBook(full)
            try:
                data, ext = eb.cover_bytes()
            finally:
                eb.close()
            if not data or not ext:
                return self._send_cover_404()
            fp = os.path.join(COVERS_DIR, bid + "." + ext)
            with open(fp, "wb") as f:
                f.write(data)
            ctype = mimetypes.guess_type(fp)[0] or "image/jpeg"
            return self.send_file(fp, ctype, cache="max-age=86400")
        except Exception:
            return self._send_cover_404()

    def _requested_encoding(self, conn, bid, qs):
        """解析请求编码：显式 enc 优先；未显式时用本书已保存编码；非法值返回 None。"""
        raw = (qs.get("enc", ["auto"])[0] if qs else "auto") or "auto"
        raw = str(raw).strip()
        if raw and raw.lower() != "auto":
            try:
                return normalize_encoding(raw)
            except ValueError:
                return None
        return get_book_encoding(conn, self.uid, bid)

    def api_book_toc(self, bid, qs=None):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            enc = self._requested_encoding(conn, bid, qs)
        finally:
            conn.close()
        if not b:
            return self.send_404("书籍不存在")
        if _book_drm(b):
            return self.send_json({"code": "SH-BOOK-004", "error": "这本书带有版权保护（加密），不能转换或缓存"}, 400)
        if enc is None:
            return self.send_json({"code": "SH-VALIDATION-003", "error": "不支持的文本编码（auto/utf-8/gb18030/big5/utf-16）"}, 400)
        full = os.path.join(LIB_DIR, b["relpath"])
        ext = b["ext"]
        if FORMATS.is_epub_container(ext):
            try:
                eb = EpubBook(full)
                try:
                    chs = eb.chapters()
                    ppd = getattr(eb, "page_progression", "ltr")
                    layout = getattr(eb, "rendition_layout", "reflowable")
                    orientation = getattr(eb, "rendition_orientation", "auto")
                    spread = getattr(eb, "rendition_spread", "auto")
                    writing_mode = getattr(eb, "writing_mode", "")
                finally:
                    eb.close()
                for c in chs:
                    if isinstance(c, dict) and c.get("t"):
                        c["t"], _m = self._purify_text_safe(self.uid, bid, enc, c["t"], target="toc", qs=qs)
                return self.send_json({"kind": "epub", "total": len(chs), "chapters": chs,
                                       "page_progression": ppd, "layout": layout,
                                       "orientation": orientation, "spread": spread,
                                       "writing_mode": writing_mode})
            except Exception as e:
                log("SH-BOOK-003 toc epub failed: %s" % type(e).__name__)
                return self.send_json({"kind": "error", "error": "这本书的文件不完整或已损坏", "code": "SH-BOOK-003", "total": 0, "chapters": []}, 400)
        if ext in TEXT_READ_EXTS:
            try:
                item = txt_get(bid, full, enc=enc)
                chs = []
                for i, (pos, t) in enumerate(item["chapters"]):
                    pt, _m = self._purify_text_safe(self.uid, bid, enc, t[:60], target="toc", qs=qs)
                    chs.append({"i": i, "t": pt})
                out = {"kind": "txt", "total": len(chs), "chapters": chs, "encoding": item.get("enc") or enc}
                if item.get("warnings"):
                    out["warnings"] = item["warnings"]
                return self.send_json(out)
            except Exception as e:
                log("SH-BOOK-003 toc format failed: %s" % type(e).__name__)
                return self.send_json({"kind": "ext", "total": 0, "chapters": [], "message": "这本书的文件不完整或已损坏", "code": "SH-BOOK-003"}, 400)
        if ext in COMIC_EXTS:
            try:
                imgs, ci = _comic_list(full, ext)
                chs = [{"i": i, "t": _comic_toc_labels(imgs, ci)[i]} for i in range(len(imgs))]
                out = {"kind": "cbz", "total": len(chs), "chapters": chs}
                if isinstance(ci, dict) and ci.get("warnings"):
                    out["warnings"] = list(ci["warnings"])[:20]
                return self.send_json(out)
            except Exception as e:
                log("SH-BOOK-003 toc comic failed: %s" % type(e).__name__)
                return self.send_json({"kind": "ext", "total": 0, "chapters": [],
                                       "message": "这本书的文件不完整或已损坏", "code": "SH-BOOK-003"}, 400)
        if ext == "pdf":
            return self.send_json({"kind": "pdf", "total": 1, "chapters": [{"i": 0, "t": "PDF 文档"}]})
        return self.send_json({"kind": "ext", "total": 0, "chapters": [],
                               "message": "暂不支持在星流书阁内直接阅读 .%s 格式，可用系统程序打开" % ext.upper()})

    # ---------- 净化接入（第6波；异常回退原文，不空白页） ----------
    def _purify_filter_raw(self, qs):
        return bool(qs and (qs.get("filter", ["purified"])[0] or "purified") == "raw")

    def _purify_text_safe(self, uid, bid, enc, text, target="body", qs=None):
        meta = {"applied": False, "rules_hash": None, "warning": None, "map": [], "hits": []}
        if text is None or self._purify_filter_raw(qs):
            return text, meta
        try:
            ctx = PURIFY.build_ctx(uid, bid, enc)
            res = PURIFY.purify_text(str(text), ctx, target=target)
            meta.update({"applied": bool(res.get("changed")), "rules_hash": ctx.get("hash"),
                         "map": res.get("map", []), "hits": res.get("hits", []),
                         "warnings": res.get("warnings", [])})
            if res.get("map"):
                try:
                    PURIFY.log_hits(uid, bid, target, res, source="read")
                except Exception:
                    pass
            return res["text"], meta
        except Exception as e:
            log("purify text fallback: %s" % type(e).__name__)
            meta["warning"] = "净化处理暂时失败，已显示原文"
            return text, meta

    def _purify_html_safe(self, uid, bid, enc, html, target="body", qs=None):
        meta = {"applied": False, "rules_hash": None, "warning": None, "map": [], "hits": []}
        if html is None or self._purify_filter_raw(qs):
            return html, meta
        try:
            ctx = PURIFY.build_ctx(uid, bid, enc)
            res = PURIFY.purify_html(str(html), ctx, target=target)
            meta.update({"applied": bool(res.get("changed")), "rules_hash": ctx.get("hash"),
                         "map": res.get("map", []), "hits": res.get("hits", []),
                         "warnings": res.get("warnings", [])})
            if res.get("map"):
                try:
                    PURIFY.log_hits(uid, bid, target, res, source="read")
                except Exception:
                    pass
            return res["html"], meta
        except Exception as e:
            log("purify html fallback: %s" % type(e).__name__)
            meta["warning"] = "净化处理暂时失败，已显示原文"
            return html, meta

    def _encoding_warning(self, text):
        try:
            diag = PURIFY.diagnose_encoding(text)
            if diag.get("level") == "warn":
                return diag
        except Exception:
            pass
        return None

    def api_book_content(self, bid, idx, qs=None):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            enc = self._requested_encoding(conn, bid, qs)
        finally:
            conn.close()
        if not b:
            return self.send_404("书籍不存在")
        if _book_drm(b):
            return self.send_json({"code": "SH-BOOK-004", "error": "这本书带有版权保护（加密），不能转换或缓存"}, 400)
        if enc is None:
            return self.send_json({"code": "SH-VALIDATION-003", "error": "不支持的文本编码（auto/utf-8/gb18030/big5/utf-16）"}, 400)
        full = os.path.join(LIB_DIR, b["relpath"])
        ext = b["ext"]
        if FORMATS.is_epub_container(ext):
            try:
                eb = EpubBook(full)
                try:
                    html_out = eb.chapter_html(idx, bid)
                    css_out = eb.chapter_css(idx, bid)
                    chs = None
                finally:
                    eb.close()
                html_out, fmeta = self._purify_html_safe(self.uid, bid, enc, html_out, target="body", qs=qs)
                resp = {"i": idx, "html": html_out, "filter": fmeta}
                if css_out:
                    resp["css"] = css_out
                warn = self._encoding_warning(html_out)
                if warn:
                    resp["text_warning"] = warn
                return self.send_json(resp)
            except Exception as e:
                log("SH-BOOK-003 content epub failed: %s" % type(e).__name__)
                return self.send_json({"i": idx, "error": "这本书的文件不完整或已损坏", "code": "SH-BOOK-003"}, 400)
        if ext in TEXT_READ_EXTS:
            try:
                item = txt_get(bid, full, enc=enc)
                chs = item["chapters"]
                if idx < 0 or idx >= len(chs):
                    return self.send_json({"error": "章节越界"}, 400)
                start = chs[idx][0]
                end = chs[idx + 1][0] if idx + 1 < len(chs) else len(item["text"])
                raw_seg = item["text"][start:end]
                seg, fmeta = self._purify_text_safe(self.uid, bid, enc, raw_seg, target="body", qs=qs)
                resp = {"i": idx, "text": seg, "encoding": item.get("enc") or enc, "filter": fmeta}
                warn = self._encoding_warning(raw_seg)
                if warn:
                    resp["text_warning"] = warn
                return self.send_json(resp)
            except Exception as e:
                log("SH-BOOK-003 content txt failed: %s" % type(e).__name__)
                return self.send_json({"i": idx, "error": "这本书的文件不完整或已损坏", "code": "SH-BOOK-003"}, 400)
        if ext in COMIC_EXTS:
            try:
                data, ct = _comic_page(full, ext, idx)
                return self.send_bytes(data, ct, cache="max-age=86400")
            except IndexError:
                return self.send_json({"error": "页码越界"}, 400)
            except Exception as e:
                log("SH-BOOK-003 content comic failed: %s" % type(e).__name__)
                return self.send_json({"error": "这本书的文件不完整或已损坏", "code": "SH-BOOK-003"}, 400)
        return self.send_404("不支持该格式")

    def api_book_cbz_page(self, bid, idx):
        return self.api_book_content(bid, idx)

    def api_book_asset(self, bid, p):
        conn = db()
        try:
            r = conn.execute("SELECT relpath FROM books WHERE id=? AND COALESCE(missing,0)=0", (bid,)).fetchone()
        finally:
            conn.close()
        if not r:
            return self.send_404()
        full = os.path.join(LIB_DIR, r["relpath"])
        enc = p or ""
        try:
            eb = EpubBook(full)
            try:
                data, mt = eb.asset(enc)
            finally:
                eb.close()
            if data is None:
                return self.send_404("资源不存在")
            return self.send_bytes(data, mt, cache="max-age=86400")
        except Exception:
            return self.send_404()

    def api_book_raw(self, bid):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            return self.send_404()
        full = os.path.join(LIB_DIR, b["relpath"])
        ctype = {
            "pdf": "application/pdf", "epub": "application/epub+zip", "txt": "text/plain; charset=utf-8",
            "mobi": "application/x-mobipocket-ebook", "azw3": "application/octet-stream",
            "fb2": "application/x-fictionbook+xml", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "doc": "application/msword", "rtf": "application/rtf",
            # HTML 类书籍的 raw 不按 text/html 返回，避免书籍内脚本在星流书阁同源下执行（阅读走清洗后的 content 接口）
            "html": "text/plain; charset=utf-8", "htm": "text/plain; charset=utf-8", "xhtml": "text/plain; charset=utf-8",
            "umd": "application/octet-stream", "cbz": "application/vnd.comicbook+zip", "cbc": "application/vnd.comicbook+zip",
            "cbr": "application/vnd.comicbook-rar",
        }.get(b["ext"]) or mimetypes.guess_type(full)[0] or "application/octet-stream"
        return self.send_file(full, ctype)

    # ---------- 本书编码（手动覆盖，不改动原文件） ----------
    def api_book_encoding_get(self, bid):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            if not b:
                return self.send_404("书籍不存在")
            return self.send_json({"encoding": get_book_encoding(conn, self.uid, bid)})
        finally:
            conn.close()

    def api_book_encoding_save(self, bid, body):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            if not b:
                return self.send_404("书籍不存在")
            raw = body.get("enc", body.get("encoding", "auto"))
            try:
                enc = normalize_encoding(raw)
            except ValueError:
                return self.send_json({"code": "SH-VALIDATION-003", "error": "不支持的文本编码（auto/utf-8/gb18030/big5/utf-16）"}, 400)
            with DB_WRITE_LOCK:
                conn.execute(
                    "INSERT OR REPLACE INTO book_encoding (user_id, book_id, enc, updated) VALUES (?,?,?,?)",
                    (self.uid, bid, enc, time.time()))
                conn.commit()
            return self.send_json({"encoding": enc})
        finally:
            conn.close()

    # ---------- 本书独立排版（按用户隔离，随 DB 备份带走） ----------
    def api_book_layout_get(self, bid):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            if not b:
                return self.send_404("书籍不存在")
            r = conn.execute("SELECT json FROM book_layouts WHERE user_id=? AND book_id=?",
                              (self.uid, bid)).fetchone()
            layout = None
            if r and r["json"]:
                try:
                    layout = json.loads(r["json"])
                except Exception:
                    layout = None
            return self.send_json({"layout": layout})
        finally:
            conn.close()

    def api_book_layout_save(self, bid, body):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            if not b:
                return self.send_404("书籍不存在")
            raw = body.get("layout", body)
            clean, err = clean_book_layout(raw)
            if err:
                return self.send_json({"code": "SH-VALIDATION-003", "error": err}, 400)
            with DB_WRITE_LOCK:
                conn.execute(
                    "INSERT OR REPLACE INTO book_layouts (user_id, book_id, json, updated) VALUES (?,?,?,?)",
                    (self.uid, bid, json.dumps(clean, ensure_ascii=False), time.time()))
                conn.commit()
            return self.send_json({"layout": clean})
        finally:
            conn.close()

    def api_book_layout_delete(self, bid):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            if not b:
                return self.send_404("书籍不存在")
            with DB_WRITE_LOCK:
                conn.execute("DELETE FROM book_layouts WHERE user_id=? AND book_id=?", (self.uid, bid))
                conn.commit()
            return self.send_json({"layout": None})
        finally:
            conn.close()

    def api_book_aux(self, bid, qs):
        """非线性 spine（linear=no）辅助页：仅允许读取本书 aux_paths 内文档，供脚注/尾注/附页浮层访问。"""
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            enc = self._requested_encoding(conn, bid, qs)
        finally:
            conn.close()
        if not b:
            return self.send_404("书籍不存在")
        if _book_drm(b):
            return self.send_json({"code": "SH-BOOK-004", "error": "这本书带有版权保护（加密），不能转换或缓存"}, 400)
        if enc is None:
            return self.send_json({"code": "SH-VALIDATION-003", "error": "不支持的文本编码（auto/utf-8/gb18030/big5/utf-16）"}, 400)
        p = (qs.get("p", [""])[0] if qs else "") or ""
        if not p:
            return self.send_json({"error": "缺少辅助页路径"}, 400)
        if not FORMATS.is_epub_container(b["ext"]):
            return self.send_json({"error": "不是 EPUB"}, 400)
        full = os.path.join(LIB_DIR, b["relpath"])
        try:
            target = _norm_zip_path(urllib.parse.unquote(p))
            eb = EpubBook(full)
            try:
                allowed = {_norm_zip_path(x).lower() for x in eb.aux_paths}
                if target.lower() not in allowed:
                    return self.send_json({"error": "辅助页不存在"}, 404)
                html_out = eb.chapter_html_path(target, bid)
                css_out = eb.chapter_css_path(target, bid)
            finally:
                eb.close()
            html_out, fmeta = self._purify_html_safe(self.uid, bid, enc, html_out, target="body", qs=qs)
            resp = {"path": target, "html": html_out, "filter": fmeta}
            if css_out:
                resp["css"] = css_out
            return self.send_json(resp)
        except Exception as e:
            log("SH-BOOK-003 aux epub failed: %s" % type(e).__name__)
            return self.send_json({"error": "辅助页读取失败", "code": "SH-BOOK-003"}, 400)

    # ---------- EPUB 阅读内链解析（供前端 B 消费，严格按契约） ----------
    def api_book_resolve_link(self, bid, qs):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            if not b:
                return self.send_404("书籍不存在")
            href = (qs.get("href", [""])[0] if qs else "") or ""
            frm = (qs.get("from", ["0"])[0] if qs else "0") or "0"
            if not FORMATS.is_epub_container(b["ext"]):
                return self.send_json({"kind": "missing"})
            full = os.path.join(LIB_DIR, b["relpath"])
            try:
                eb = EpubBook(full)
                try:
                    res = eb.resolve_link(frm, href)
                finally:
                    eb.close()
            except Exception as e:
                log("resolve-link failed: %s" % type(e).__name__)
                return self.send_json({"kind": "missing"})
            return self.send_json(res)
        finally:
            conn.close()

    def api_book_offline(self, bid, fmt, qs):
        """生成「缓存到手机」的离线包：html=自包含单文件（安卓主力），epub=标准电子书（苹果/跨平台兜底）。"""
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            if not b:
                return self.send_json({"code": "SH-OFFLINE-003", "error": "书籍不存在"}, 404)
            if fmt == "info":
                return self.send_json({
                    "book_id": bid, "title": b.get("title") or b.get("name") or "",
                    "html_bytes": OFF.estimate_bytes(b, "html"), "epub_bytes": OFF.estimate_bytes(b, "epub"),
                    "epub_original": FORMATS.is_epub_container(b.get("ext")),
                })
            ext = (b.get("ext") or "").lower()
            if not FORMATS.is_epub_container(ext) and ext not in TEXT_READ_EXTS:
                return self.send_json({"code": "SH-OFFLINE-001", "error": "这种格式暂时不能缓存到手机（支持 TXT、EPUB 等文字书）"}, 400)
            if b.get("broken"):
                return self.send_json({"code": "SH-OFFLINE-004", "error": "这本书的文件不完整或已损坏，无法缓存"}, 400)
            snapshot = OFF.snapshot_for(conn, bid, self.uid)
        finally:
            conn.close()
        try:
            chapters, total = OFF.export_chapters(b, self.uid)
        except Exception as e:
            log("offline package error: %s" % str(e)[:300])
            return self.send_json({"code": "SH-OFFLINE-004", "error": "生成离线包失败"}, 500)
        if not chapters and not (fmt == "epub" and FORMATS.is_epub_container(b.get("ext"))):
            return self.send_json({"code": "SH-OFFLINE-002", "error": "这本书没有可缓存的正文"}, 400)
        title = b.get("title") or os.path.splitext(b.get("name") or "")[0] or "未命名"
        if fmt == "html":
            data = OFF.build_html(b, chapters, snapshot)
            ctype = "text/html; charset=utf-8"
            fname = OFF.safe_download_name(title, ".html")
            headers = {"Content-Disposition": OFF.download_disposition(fname),
                       "Content-Security-Policy": OFF.PACK_CSP, "X-Content-Type-Options": "nosniff"}
        elif FORMATS.is_epub_container(b.get("ext")):
            # 原版 EPUB：直接回源文件字节（不重写、不注入进度/令牌/IP），哈希供用户核对
            src = os.path.realpath(os.path.join(LIB_DIR, b.get("relpath") or ""))
            root = os.path.realpath(LIB_DIR)
            if not (src == root or src.startswith(root + os.sep)) or not os.path.isfile(src):
                return self.send_json({"code": "SH-OFFLINE-014", "error": "原书文件找不到了，无法导出 EPUB"}, 404)
            if os.path.getsize(src) > 512 * 1024 * 1024:
                return self.send_json({"code": "SH-OFFLINE-015", "error": "这本书太大了（超过 512 MB），请在电脑上直接阅读"}, 400)
            try:
                with open(src, "rb") as f:
                    data = f.read()
            except OSError:
                return self.send_json({"code": "SH-OFFLINE-014", "error": "原书文件读不出来，无法导出 EPUB"}, 500)
            ctype = "application/epub+zip"
            fname = OFF.safe_download_name(title, ".epub")
            import hashlib as _hl
            headers = {"Content-Disposition": OFF.download_disposition(fname), "X-Content-Type-Options": "nosniff",
                       "X-Shuge-EPUB-SHA256": _hl.sha256(data).hexdigest(), "X-Shuge-EPUB-Source": "original"}
        else:
            data = OFF.build_epub(b, chapters, snapshot)
            ctype = "application/epub+zip"
            fname = OFF.safe_download_name(title, ".epub")
            headers = {"Content-Disposition": OFF.download_disposition(fname), "X-Content-Type-Options": "nosniff"}
        log("offline package %s for book %s (%d bytes)" % (fmt, bid, len(data)))
        return self.send_bytes(data, ctype, cache="no-store", extra_headers=headers)

    def api_offline_sync_import(self, body):
        """导入手机离线包里导出的阅读记录（同步文件或同步码）。严格校验，只认星流书阁自己的格式。"""
        if not isinstance(body, dict) or body.get("shuge_offline_sync") != 1:
            return self.send_json({"code": "SH-OFFLINE-010", "error": "这不是星流书阁导出的阅读记录文件"}, 400)
        bid = str(body.get("book_id") or "").strip()
        if not re.fullmatch(r"[0-9a-f]{6,16}", bid):
            return self.send_json({"code": "SH-OFFLINE-011", "error": "阅读记录里的书籍编号无效"}, 400)
        fp = str(body.get("fingerprint") or "")[:64]
        chapter = _safe_int(body.get("chapter"), 0, 0, 1_000_000)
        pct = _safe_float(body.get("pct"), 0.0, 0.0, 100.0)
        raw_marks = body.get("bookmarks")
        if raw_marks is None:
            raw_marks = []
        if not isinstance(raw_marks, list) or len(raw_marks) > 200:
            return self.send_json({"code": "SH-OFFLINE-012", "error": "阅读记录里的书签数量异常"}, 400)
        marks = []
        for m in raw_marks:
            if not isinstance(m, dict):
                continue
            marks.append({
                "chapter": _safe_int(m.get("chapter"), 0, 0, 1_000_000),
                "pct": _safe_float(m.get("pct"), 0.0, 0.0, 100.0),
                "snippet": str(m.get("snippet") or "")[:80],
                "note": str(m.get("note") or "")[:500],
                "created": _safe_float(m.get("created"), 0.0, 0.0, 4_000_000_000.0),
            })
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            if not b:
                return self.send_json({"code": "SH-OFFLINE-003", "error": "星流书阁里没有这本书（可能被移动或删除了）"}, 404)
            bfp = str(b.get("fp") or "")
            # 指纹比对：记录带了指纹但与本机不一致 → 拒绝（书已被替换）
            if bfp and fp and fp != bfp:
                return self.send_json({"code": "SH-BOOK-006", "error": "这本书在电脑上已经变过了"}, 409)
            now = time.time()
            st = state_get(conn, self.uid, bid)
            has_existing_state = bool(float(st.get("last_read") or 0) > 0
                                      or float(st.get("pct") or 0) > 0
                                      or int(st.get("cur") or 0) > 0)
            existing_marks = conn.execute(
                "SELECT COUNT(*) AS c FROM bookmarks WHERE book_id=? AND user_id=?",
                (bid, self.uid)).fetchone()["c"]
            existing_notes = conn.execute(
                "SELECT COUNT(*) AS c FROM annotations WHERE book_id=? AND user_id=?",
                (bid, self.uid)).fetchone()["c"]
            # 缺指纹保守校验：旧客户端不带 fingerprint 时，若本机已有进度/书签/批注，拒绝覆盖，避免串书回写
            if not fp and bfp and (has_existing_state or existing_marks or existing_notes):
                return self.send_json({"code": "SH-BOOK-009",
                                       "error": "这份记录缺少书籍校验信息，且电脑上已有阅读记录，没有覆盖",
                                       "current": self._progress_current(st)}, 409)
            rec_ts = _safe_float(body.get("last_read", body.get("ts", body.get("timestamp"))), 0.0, 0.0, 4_000_000_000.0)
            stale = False
            stale_parts = []
            if rec_ts > 0:
                # 带时间戳：记录比本机旧（或同一时刻进度更低）不静默覆盖，返回冲突与当前进度
                if st.get("last_read") and (rec_ts < float(st["last_read"])
                                            or (abs(rec_ts - float(st["last_read"])) < 1e-6 and pct <= float(st.get("pct") or 0))):
                    stale = True
                    stale_parts.append("progress")
            elif has_existing_state:
                # 缺时间戳：无法证明更新；若位置上比本机更旧/更低（章号更小，或同章进度更低）则拒绝回退
                old_ch = int(st.get("cur") or 0)
                old_pct = float(st.get("pct") or 0)
                if chapter < old_ch or (chapter == old_ch and pct < old_pct - 1e-6):
                    stale = True
                    stale_parts.append("progress")
            if marks:
                stale_parts.append("bookmarks")
            if stale:
                return self.send_json({"code": "SH-PROG-004", "error": "这份阅读记录比电脑上的进度更旧，没有覆盖",
                                       "current": self._progress_current(st),
                                       "stale": stale_parts}, 409)
            status = st.get("status") or "unread"
            if status == "unread" and (pct > 0.2 or chapter > 0):
                status = "reading"
            if pct >= 99.5:
                status = "done"
            with DB_WRITE_LOCK:
                state_update(conn, self.uid, bid, cur=chapter, pct=round(pct, 2), last_read=rec_ts or now, status=status)
                state_bump_rev(conn, self.uid, bid)
                added = 0
                for m in marks:
                    ex = conn.execute(
                        "SELECT 1 FROM bookmarks WHERE book_id=? AND user_id=? AND chapter=? AND COALESCE(snippet,'')=?",
                        (bid, self.uid, m["chapter"], m["snippet"])).fetchone()
                    if ex:
                        continue
                    conn.execute("INSERT INTO bookmarks (user_id, book_id, chapter, pct, snippet, note, created) VALUES (?,?,?,?,?,?,?)",
                                 (self.uid, bid, m["chapter"], round(m["pct"], 2), m["snippet"], m["note"], m["created"] or now))
                    added += 1
                conn.commit()
            add_oplog(conn, self.uid, "offline_import", "导入手机离线阅读记录：《%s》第 %d 章" % (b.get("title") or bid, chapter + 1))
            conn.commit()
            st = state_get(conn, self.uid, bid)
            return self.send_json({"ok": True, "title": b.get("title") or b.get("name") or "", "chapter": chapter,
                                   "pct": round(pct, 2), "rev": int(st.get("rev") or 0), "bookmarks_added": added,
                                   "message": "已导入：看到第 %d 章（%s%%）%s" % (
                                       chapter + 1, round(pct, 1), ("，新增 %d 个书签" % added) if added else "")})
        except sqlite3.Error as e:
            conn.discard()
            if _is_db_ioerr(e):
                _fallback_to_delete()
                log("SH-IO-004 offline import db ioerr: %s %s" % (type(e).__name__, SAFE.strip_abs_paths(str(e))))
                return self.send_json({"code": "SH-IO-004", "error": "存储盘暂时读写不稳定，这次保存没有成功"}, 503)
            raise
        finally:
            conn.close()

    def _progress_current(self, st):
        return {"chapter": int(st.get("cur") or 0), "pct": round(float(st.get("pct") or 0), 2),
                "frac": round(float(st.get("pct") or 0) / 100.0, 4),
                "last_read": float(st.get("last_read") or 0), "rev": int(st.get("rev") or 0)}

    def api_update_progress(self, bid, body):
        chapter = _safe_int(body.get("chapter"), 0, 0, 10_000_000)
        pct = _safe_float(body.get("pct"), 0.0, 0.0, 100.0)
        seconds = _safe_float(body.get("seconds"), 0.0, 0.0, 600.0)
        base_rev_raw = body.get("base_rev")
        base_rev = None if base_rev_raw in (None, "", []) else _safe_int(base_rev_raw, -1, -1, 9_000_000_000)
        conn = db()
        try:
            r = _db_execute_retry(conn, "SELECT id, wc FROM books WHERE id=? AND COALESCE(missing,0)=0", (bid,)).fetchone()
            if not r:
                return self.send_404("书籍不存在")
            st = state_get(conn, self.uid, bid)
            try:
                prev_pct = float(st.get("pct") or 0)
            except Exception:
                prev_pct = 0.0
            # 乐观锁：客户端带了 base_rev 且与服务端 rev 不一致 → 另一台设备已更新，不覆盖，返回当前进度
            if base_rev is not None and base_rev >= 0 and base_rev != int(st.get("rev") or 0):
                return self.send_json({"code": "SH-PROG-003", "error": "另一台设备已经更新了阅读进度",
                                       "current": self._progress_current(st)}, 409)
            status = st.get("status") or "unread"
            if status == "unread" and (pct > 0.2 or chapter > 0):
                status = "reading"
            if pct >= 99.5:
                status = "done"
            now = time.time()

            box = {}
            def write(c):
                state_update(c, self.uid, bid, cur=chapter, pct=round(pct, 2), last_read=now, status=status)
                state_bump_rev(c, self.uid, bid)
                if seconds > 0:
                    wc = int(r["wc"] or 0)
                    chars = max(0.0, (pct - prev_pct) / 100.0 * wc) if wc > 0 else 0.0
                    c.execute("INSERT INTO reading_log (user_id, book_id, ts, seconds, chars) VALUES (?,?,?,?,?)",
                              (self.uid, bid, now, seconds, round(chars, 1)))
                    c.execute("DELETE FROM reading_log WHERE id NOT IN (SELECT id FROM reading_log ORDER BY id DESC LIMIT 20000)")
                _st = state_get(c, self.uid, bid)
                box["rev"] = int(_st.get("rev") or 0)

            with DB_WRITE_LOCK:
                db_write_retry(write)
            return self.send_json({"ok": True, "status": status, "pct": round(pct, 2),
                                   "last_read": now, "rev": box.get("rev", 0)})
        except sqlite3.Error as e:
            conn.discard()
            if _is_db_ioerr(e):
                _fallback_to_delete()
                log("SH-IO-004 progress db ioerr: %s %s" % (type(e).__name__, SAFE.strip_abs_paths(str(e))))
                return self.send_json({"code": "SH-IO-004", "error": "存储盘暂时读写不稳定，这次保存没有成功"}, 503)
            raise
        finally:
            conn.close()

    def api_update_meta(self, bid, body):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            if not b:
                return self.send_404("书籍不存在")
            fields = {}
            if "status" in body:
                status = body.get("status")
                if status in ("unread", "reading", "done"):
                    fields["status"] = status
            if "fav" in body:
                fields["fav"] = int(bool(body.get("fav")))
            if "tags" in body and isinstance(body.get("tags"), list):
                tags = [str(t).strip()[:24] for t in body.get("tags") if str(t).strip()][:30]
                fields["tags"] = json.dumps(tags, ensure_ascii=False)
            state_update(conn, self.uid, bid, **fields)
            conn.commit()
            nb = get_book(conn, bid, self.uid)
            return self.send_json({"ok": True, "book": nb})
        finally:
            conn.close()

    def api_meta_edit(self, bid, body):
        """TXT / PDF 等非 EPUB 书籍：修改书架上显示的书名/作者/系列/简介等（不改原文件）。"""
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            if not b:
                return self.send_404("书籍不存在")
            if FORMATS.is_epub_container(b["ext"]):
                return self.send_json({"error": "EPUB 类文件请用「编辑 EPUB」修改元数据（会写回文件）"}, 400)
            fields = {}
            for k in ("title", "author", "series", "description", "publisher", "language"):
                if k in body and body[k] is not None:
                    v = str(body[k]).strip()
                    if len(v) > (2000 if k == "description" else 160):
                        return self.send_json({"error": "内容太长：" + k}, 400)
                    fields[k] = v
            if "title" in fields and not fields["title"]:
                return self.send_json({"error": "书名不能为空"}, 400)
            if fields:
                sets = ", ".join("%s=?" % k for k in fields)
                conn.execute("UPDATE books SET %s WHERE id=?" % sets, list(fields.values()) + [bid])
            if isinstance(body.get("tags"), list):
                tags = [str(t).strip()[:24] for t in body.get("tags") if str(t).strip()][:30]
                state_update(conn, self.uid, bid, tags=json.dumps(tags, ensure_ascii=False))
            conn.commit()
            nb = get_book(conn, bid, self.uid)
            add_oplog(conn, self.uid, "meta_edit", "修改《%s》信息" % (nb.get("title") or nb.get("name") if nb else bid))
            conn.commit()
            return self.send_json({"ok": True, "book": nb, "message": "已更新书架信息"})
        finally:
            conn.close()

    # ---------------- 批量元数据编辑（管理员，可撤销） ----------------
    def _meta_book_old(self, conn, bid, uid=None):
        """快照一本书可被本接口修改的字段旧值；tags 按用户隔离（与单本编辑口径一致）。"""
        row = conn.execute(
            "SELECT author, series, series_index, publisher FROM books WHERE id=? AND COALESCE(missing,0)=0",
            (bid,)).fetchone()
        if not row:
            return None
        old = {k: (row[k] or "") for k in ("author", "series", "series_index", "publisher")}
        st = state_get(conn, uid or self.uid, bid)
        try:
            old["tags"] = json.loads(st.get("tags") or "[]")
        except Exception:
            old["tags"] = []
        return old

    def api_batch_meta(self, body):
        if not self._need_admin():
            return
        raw_ids = body.get("ids")
        raw_fields = body.get("fields")
        if not isinstance(raw_ids, list) or not raw_ids:
            return self.send_json({"code": "SH-META-001", "error": "ids 不能为空数组"}, 400)
        if len(raw_ids) > META_BATCH_MAX:
            return self.send_json({"code": "SH-META-003", "error": "一次最多修改 %d 本书" % META_BATCH_MAX}, 413)
        ids = []
        for x in raw_ids:
            if isinstance(x, str) and META_ID_RE.fullmatch(x) and x not in ids:
                ids.append(x)
        if not ids:
            return self.send_json({"code": "SH-META-001", "error": "书籍编号格式非法"}, 400)
        clean, err = _meta_clean_fields(raw_fields)
        if err:
            return self.send_json({"code": err[0], "error": err[1]}, 400)
        if not clean:
            return self.send_json({"code": "SH-META-001", "error": "没有提供要修改的字段"}, 400)

        conn = db()
        try:
            existing, missing = {}, []
            for bid in ids:
                row = conn.execute("SELECT id FROM books WHERE id=? AND COALESCE(missing,0)=0", (bid,)).fetchone()
                if row:
                    existing[bid] = self._meta_book_old(conn, bid)
                else:
                    missing.append(bid)
            if not existing:
                return self.send_json({"code": "SH-META-004", "error": "找不到要修改的书", "missing": missing}, 404)
            if missing:
                # 整批原子口径：存在缺失编号时整批拒绝，列出缺失项，不部分落库
                return self.send_json({"code": "SH-META-004", "error": "有几本书找不到了", "missing": missing}, 404)

            snapshot = {}
            for bid, old in existing.items():
                new = dict(old)
                for k in ("author", "series", "series_index", "publisher"):
                    if k in clean:
                        new[k] = clean[k]
                if "tags" in clean:
                    new["tags"] = list(clean["tags"])
                snapshot[bid] = {"old": old, "new": new}

            def _write(c):
                for bid, rec in snapshot.items():
                    sets, vals = [], []
                    for k in ("author", "series", "series_index", "publisher"):
                        if k in clean:
                            sets.append("%s=?" % k)
                            vals.append(clean[k])
                    if sets:
                        c.execute("UPDATE books SET " + ", ".join(sets) + " WHERE id=?", vals + [bid])
                    if "tags" in clean:
                        state_update(c, self.uid, bid, tags=json.dumps(clean["tags"], ensure_ascii=False))
                add_oplog(c, self.uid, "batch_meta", "批量修改 %d 本书元数据" % len(snapshot))

            db_write_retry(_write)
        finally:
            conn.close()

        token = secrets.token_urlsafe(12)
        batches = _meta_load_batches()
        batches.append({
            "token": token, "uid": self.uid, "ts": time.time(), "status": "applied",
            "books": [{"id": bid, "old": r["old"], "new": r["new"]} for bid, r in snapshot.items()],
        })
        _meta_save_batches(batches)

        items = [{"id": bid, **rec["new"]} for bid, rec in snapshot.items()]
        return self.send_json({"ok": True, "token": token, "updated": len(snapshot),
                               "skipped": missing, "items": items})

    def api_batch_meta_undo(self, body):
        if not self._need_admin():
            return
        token = str(body.get("token") or "").strip()
        if not token:
            return self.send_json({"code": "SH-META-005", "error": "缺少撤销批次编号"}, 404)
        batches = _meta_load_batches()
        rec = next((b for b in batches if b.get("token") == token), None)
        if not rec or rec.get("status") != "applied":
            return self.send_json({"code": "SH-META-005",
                                   "error": "找不到要撤销的修改记录（可能已撤销或已清理）"}, 404)

        uid = rec.get("uid") or self.uid
        restore, conflicts = [], []
        conn = db()
        try:
            for item in rec.get("books", []):
                bid = item.get("id")
                old, new = item.get("old") or {}, item.get("new") or {}
                cur = self._meta_book_old(conn, bid, uid)
                if cur is None:
                    conflicts.append({"id": bid, "fields": ["_book"], "reason": "书已不存在"})
                    continue
                field_conflicts = []
                restore_fields = {}
                for k in ("author", "series", "series_index", "publisher"):
                    if k in new:
                        if str(cur.get(k) or "") != str(new.get(k) or ""):
                            field_conflicts.append(k)
                        else:
                            restore_fields[k] = old.get(k) or ""
                if "tags" in new:
                    if sorted(cur.get("tags") or []) != sorted(new.get("tags") or []):
                        field_conflicts.append("tags")
                    else:
                        restore_fields["tags"] = old.get("tags") or []
                if field_conflicts:
                    conflicts.append({"id": bid, "fields": field_conflicts, "reason": "后续已被改动"})
                if restore_fields:
                    restore.append({"id": bid, "fields": restore_fields})

            if restore:
                def _write(c):
                    for r in restore:
                        bid = r["id"]
                        sets, vals = [], []
                        for k in ("author", "series", "series_index", "publisher"):
                            if k in r["fields"]:
                                sets.append("%s=?" % k)
                                vals.append(r["fields"][k])
                        if sets:
                            c.execute("UPDATE books SET " + ", ".join(sets) + " WHERE id=?", vals + [bid])
                        if "tags" in r["fields"]:
                            state_update(c, uid, bid,
                                         tags=json.dumps(r["fields"]["tags"], ensure_ascii=False))
                    add_oplog(c, self.uid, "batch_meta_undo",
                              "撤销批量元数据批次 %s：%d 本" % (token, len(restore)))
                db_write_retry(_write)
        finally:
            conn.close()

        for b in batches:
            if b.get("token") == token:
                b["status"] = "undone"
        _meta_save_batches(batches)
        return self.send_json({"ok": True, "token": token, "restored": len(restore),
                               "skipped": len(conflicts), "conflicts": conflicts})

    def api_add_bookmark(self, bid, body):
        chapter = _safe_int(body.get("chapter"), 0, 0, 10_000_000)
        pct = _safe_float(body.get("pct"), 0.0, 0.0, 100.0)
        snippet = str(body.get("snippet") or "")[:120]
        note = str(body.get("note") or "")[:300]
        conn = db()
        try:
            if not _db_execute_retry(conn, "SELECT 1 FROM books WHERE id=? AND COALESCE(missing,0)=0", (bid,)).fetchone():
                return self.send_404("书籍不存在")

            box = {}
            def write(c):
                c.execute("INSERT INTO bookmarks (user_id, book_id, chapter, pct, snippet, note, created) VALUES (?,?,?,?,?,?,?)",
                          (self.uid, bid, chapter, pct, snippet, note, time.time()))
                box["bms"] = [dict(r) for r in c.execute(
                    "SELECT id, chapter, pct, snippet, note, created FROM bookmarks WHERE book_id=? AND user_id=? ORDER BY created DESC",
                    (bid, self.uid))]

            with DB_WRITE_LOCK:
                db_write_retry(write)
            return self.send_json({"ok": True, "bookmarks": box.get("bms", [])})
        except sqlite3.Error as e:
            conn.discard()
            if _is_db_ioerr(e):
                _fallback_to_delete()
                log("SH-IO-004 bookmark db ioerr: %s %s" % (type(e).__name__, SAFE.strip_abs_paths(str(e))))
                return self.send_json({"code": "SH-IO-004", "error": "存储盘暂时读写不稳定，这次保存没有成功"}, 503)
            raise
        finally:
            conn.close()

    def api_del_bookmark(self, bid, body):
        bmid = _safe_int(body.get("id"), 0, 0, 9223372036854775807)
        conn = db()
        try:
            conn.execute("DELETE FROM bookmarks WHERE id=? AND book_id=? AND user_id=?", (bmid, bid, self.uid))
            conn.commit()
            bms = [dict(r) for r in conn.execute(
                "SELECT id, chapter, pct, snippet, note, created FROM bookmarks WHERE book_id=? AND user_id=? ORDER BY created DESC",
                (bid, self.uid))]
            return self.send_json({"ok": True, "bookmarks": bms})
        finally:
            conn.close()

    def api_open_book(self, bid, reveal):
        if share_mode() or not self._client_is_loopback():
            return self.send_json({"error": "局域网共享模式下不支持在服务端本机打开程序"}, 403)
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            return self.send_404()
        full = os.path.join(LIB_DIR, b["relpath"])
        try:
            if reveal:
                subprocess.Popen(["explorer", "/select,", os.path.normpath(full)])
            else:
                os.startfile(full)  # noqa
            return self.send_json({"ok": True})
        except Exception as e:
            return self.send_json({"ok": False, "error": str(e)})

    def api_archive_info(self, bid):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            return self.send_404("不存在")
        full = os.path.join(LIB_DIR, b["relpath"])
        info = archive_list(full)
        aext = archive_ext(b["name"])
        stem = _safe_name(strip_archive_suffix(b["name"]))
        dest_rel = EXTRACTED_DIRNAME + "/" + stem
        dest = os.path.join(LIB_DIR, EXTRACTED_DIRNAME, stem)
        info["extracted"] = os.path.isdir(dest) and bool(os.listdir(dest))
        info["dest_rel"] = dest_rel
        info["has_tool"] = True  # 所有压缩包类型都由随包 7-Zip + 标准库内置处理
        return self.send_json(info)

    def api_extract_start(self, bid):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            return self.send_404("不存在")
        full = os.path.join(LIB_DIR, b["relpath"])
        stem = _safe_name(strip_archive_suffix(b["name"]))
        dest = os.path.join(LIB_DIR, EXTRACTED_DIRNAME, stem)
        job_id = start_extract_job(bid, full, dest)
        return self.send_json({"ok": True, "job": job_id})

    def api_extract_status(self, bid):
        job = None
        with EXTRACT_LOCK:
            for j in EXTRACT_JOBS.values():
                if j.get("book") == bid:
                    if job is None or j["started"] > job["started"]:
                        job = j
        if not job:
            return self.send_json({"state": "idle"})
        out = dict(job)
        out["log"] = job["log"][-30:]
        return self.send_json(out)


# ---------- 书库分页 / 元数据 / 搜索 ----------
    def _meta_book_briefs(self, conn):
        """轻量读取全部未丢失电子书，供自定义书架等聚合计数使用。"""
        rows = conn.execute(
            "SELECT b.id, COALESCE(b.title,'') AS title, COALESCE(b.name,'') AS name, "
            "COALESCE(b.author,'') AS author, COALESCE(b.series,'') AS series, COALESCE(b.description,'') AS description, "
            "COALESCE(b.ext,'') AS ext, COALESCE(b.has_cover,0) AS has_cover, COALESCE(b.wc,0) AS wc, "
            "COALESCE(s.status,'unread') AS status, COALESCE(s.fav,0) AS fav, COALESCE(s.pct,0) AS pct, s.tags AS tags "
            "FROM books b LEFT JOIN user_book_state s ON s.book_id=b.id AND s.user_id=? "
            "WHERE COALESCE(b.missing,0)=0 AND b.kind='book'", (self.uid,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                tags = json.loads(d.get("tags") or "[]")
            except Exception:
                tags = []
            d["tags"] = tags if isinstance(tags, list) else []
            d["has_cover"] = bool(d.get("has_cover"))
            d["fav"] = int(d.get("fav") or 0)
            out.append(d)
        return out

    def _assemble_meta(self, conn):
        counts = {"book": 0, "reading": 0, "fav": 0, "done": 0, "unread": 0, "broken": 0, "arch": 0, "apk": 0, "other": 0,
                  "ext": {}, "ext_status": {}, "notes": 0, "authors": 0, "series": 0, "tags_total": 0,
                  "comics": 0, "words": 0}
        rows = conn.execute(
            "SELECT b.kind, b.relpath, COALESCE(b.ext,'') AS ext, COALESCE(s.status,'unread') AS status, "
            "COALESCE(s.fav,0) AS fav, COALESCE(s.pct,0) AS pct, s.tags AS tags, "
            "COALESCE(b.title,'') AS title, COALESCE(b.name,'') AS name, COALESCE(b.author,'') AS author, "
            "COALESCE(b.series,'') AS series, COALESCE(b.description,'') AS description, "
            "COALESCE(b.has_cover,0) AS has_cover, COALESCE(b.wc,0) AS wc, COALESCE(b.meta,'{}') AS meta "
            "FROM books b LEFT JOIN user_book_state s ON s.book_id=b.id AND s.user_id=? WHERE COALESCE(b.missing,0)=0",
            (self.uid,)).fetchall()
        tm = {}
        authors, series_set = set(), set()
        book_briefs = []
        try:
            _amap = ITERATION.alias_map(conn)
        except Exception:
            _amap = {}
        for r in rows:
            k = r["kind"]
            if k == "book":
                counts["book"] += 1
                st = r["status"] if r["status"] in ("reading", "done", "unread") else "unread"
                counts[st] += 1
                if r["fav"]:
                    counts["fav"] += 1
                ex = (r["ext"] or "").lower()
                counts["ext"][ex] = counts["ext"].get(ex, 0) + 1
                es = counts["ext_status"].setdefault(ex, {"unread": 0, "reading": 0, "done": 0})
                es[st] += 1
                try:
                    if (json.loads(r["meta"] or "{}") or {}).get("broken"):
                        counts["broken"] += 1
                except Exception:
                    pass
                if ex in COMIC_EXTS:
                    counts["comics"] += 1
                try:
                    counts["words"] += int(float(r["wc"] or 0))
                except Exception:
                    pass
                author = ITERATION.resolve_author((r["author"] or "").strip(), _amap)
                if author:
                    authors.add(author)
                ser = (r["series"] or "").strip()
                if ser:
                    series_set.add(ser)
                try:
                    tags = json.loads(r["tags"] or "[]")
                except Exception:
                    tags = []
                if not isinstance(tags, list):
                    tags = []
                for t in tags:
                    if t:
                        tm[t] = tm.get(t, 0) + 1
                book_briefs.append({
                    "title": r["title"] or "", "name": r["name"] or "", "author": ITERATION.resolve_author(r["author"] or "", _amap),
                    "series": r["series"] or "", "description": r["description"] or "", "ext": ex,
                    "has_cover": bool(r["has_cover"]), "wc": r["wc"] or 0, "status": st,
                    "fav": int(r["fav"] or 0), "pct": r["pct"] or 0, "tags": tags,
                })
            elif k == "archive":
                if not (r["relpath"] or "").startswith(EXTRACTED_DIRNAME + "/"):
                    counts["arch"] += 1
            elif k == "apk":
                counts["apk"] += 1
            else:
                counts["other"] += 1
        counts["authors"] = len(authors)
        counts["series"] = len(series_set)
        counts["tags_total"] = len(tm)
        try:
            counts["notes"] = conn.execute(
                "SELECT COUNT(*) AS c FROM annotations a JOIN books b ON b.id=a.book_id "
                "WHERE a.user_id=? AND COALESCE(b.missing,0)=0", (self.uid,)).fetchone()["c"] or 0
        except Exception:
            counts["notes"] = 0
        tags = sorted(({"name": k, "count": v} for k, v in tm.items()), key=lambda x: (-x["count"], x["name"]))
        shelves = self._shelves_rows(conn, book_briefs)
        return {"counts": counts, "tags": tags, "shelves": shelves}

    def _shelves_rows(self, conn, book_briefs=None):
        if book_briefs is None:
            try:
                book_briefs = self._meta_book_briefs(conn)
            except Exception:
                book_briefs = []
        out = []
        for r in conn.execute("SELECT id, name, rules, created FROM shelves WHERE user_id=? ORDER BY id", (self.uid,)).fetchall():
            try:
                rules = json.loads(r["rules"] or "{}")
            except Exception:
                rules = {}
            if not isinstance(rules, dict):
                rules = {}
            try:
                if rules.get("manual"):
                    members = _shelf_member_ids(conn, r["id"], self.uid)
                    cnt = sum(1 for b in book_briefs if b["id"] in members)
                else:
                    cnt = sum(1 for b in book_briefs if shelf_rule_matches(b, rules))
            except Exception:
                cnt = 0
            out.append({"id": r["id"], "name": r["name"], "rules": rules, "created": r["created"], "count": cnt})
        return out

    def build_meta(self):
        if not lib_ready():
            return {"counts": {}, "tags": [], "shelves": []}
        conn = db()
        try:
            return self._assemble_meta(conn)
        finally:
            conn.close()

    def api_books_list(self, qs):
        def g(k, d=""):
            return (qs.get(k, [d])[0] or "").strip()
        view = g("view", "shelf")
        sort = g("sort", "recent")
        q = g("q").lower()
        fmt = g("fmt", "all")
        status = g("status", "all")
        tag = g("tag")
        author = g("author")
        series = g("series")
        kind = g("kind", "book")
        try:
            offset = max(0, int(g("offset", "0") or 0))
        except Exception:
            offset = 0
        try:
            limit = min(5000, max(1, int(g("limit", "120") or 120)))
        except Exception:
            limit = 120
        # 列表响应缓存：仅读、按 uid + 原始查询串 + DB data_version/inode 失效；new=1 依赖当前时间不缓存
        _cache_ver = _books_cache_state() if g("new") not in ("1", "true") else None
        _raw_query = (self.path.split("?", 1)[1] if "?" in self.path else "")[:2048]
        if _cache_ver is not None:
            _cached = _books_cache_get(self.uid, _raw_query, _cache_ver)
            if _cached is not None:
                return self._send_json_bytes(_cached, 200)
        conn = db()
        try:
            rows = conn.execute(BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0 AND b.kind=? ORDER BY b.added DESC",
                                (self.uid, kind)).fetchall()
            books = [row_to_book(r) for r in rows]
            rmap = ITERATION.reviews_map(_SELF_MOD, self.uid)
            for _b in books:
                _rv = rmap.get(_b["id"]) or {}
                _b["rating"] = int(_rv.get("rating") or 0)
            amap = ITERATION.alias_map(conn)
            ITERATION.normalize_book_authors(books, amap)
            _alias_by_main = {}
            for _ar in ITERATION.alias_rows(conn):
                if _ar.get("main_norm") and _ar.get("alias"):
                    _alias_by_main.setdefault(_ar["main_norm"], []).append(_ar["alias"])
            book_alias_text = {b["id"]: " ".join(_alias_by_main.get(ITERATION.author_norm(b.get("author")), [])) for b in books}
        finally:
            conn.close()
        if view == "custom":
            sid = _safe_int(g("shelf_id", "0"), 0, 0, 9223372036854775807)
            conn = db()
            try:
                r = conn.execute("SELECT rules FROM shelves WHERE id=? AND user_id=?", (sid, self.uid)).fetchone() if sid > 0 else None
            finally:
                conn.close()
            try:
                rules = json.loads(r["rules"]) if r else {}
            except Exception:
                rules = {}
            if isinstance(rules, dict):
                if rules.get("manual"):
                    members = _shelf_member_ids(conn, sid, self.uid)
                    books = [b for b in books if b["id"] in members]
                else:
                    books = [b for b in books if shelf_rule_matches(b, rules)]
        elif view == "reading":
            books = [b for b in books if b["status"] == "reading"]
        elif view == "fav":
            books = [b for b in books if b["fav"]]
        elif view == "done":
            books = [b for b in books if b["status"] == "done"]
        elif view == "tag":
            books = [b for b in books if tag in (b.get("tags") or [])]
        elif view == "author":
            want_author = ITERATION.resolve_author(author, amap)
            books = [b for b in books if (b.get("author") or "").strip() == want_author]
        elif view == "series":
            books = [b for b in books if (b.get("series") or "").strip() == series]
        # 分面计数：在当前视图范围内统计，格式 chip 受当前状态影响，状态 chip 受当前格式影响（互不污染的下钻数字）。
        facets = None
        if kind == "book":
            base_books = books
            fmt_src = base_books if status == "all" else [b for b in base_books if (bool(b.get("broken")) if status == "broken" else ((b.get("status") or "unread") == status))]
            fmt_counts = {}
            for b in fmt_src:
                ex = (b.get("ext") or "").lower()
                if ex:
                    fmt_counts[ex] = fmt_counts.get(ex, 0) + 1
            st_src = base_books if fmt == "all" else [b for b in base_books if (b.get("ext") or "").lower() == fmt.lower()]
            status_counts = {"unread": 0, "reading": 0, "done": 0, "broken": 0}
            for b in st_src:
                if b.get("broken"):
                    status_counts["broken"] += 1
                st = b.get("status") or "unread"
                if st not in status_counts or st == "broken":
                    st = "unread"
                status_counts[st] += 1
            facets = {"fmt": fmt_counts, "fmt_all": len(fmt_src),
                      "status": status_counts, "status_all": len(st_src), "base_total": len(base_books)}
        if kind == "book":
            if fmt != "all":
                books = [b for b in books if (b.get("ext") or "").lower() == fmt.lower()]
            if status == "broken":
                books = [b for b in books if b.get("broken")]
            elif status != "all":
                books = [b for b in books if (b.get("status") or "unread") == status]
        if g("new") in ("1", "true"):
            _cut = time.time() - 86400
            books = [b for b in books if (b.get("added") or 0) >= _cut]
        if q:
            books = [b for b in books if q in ((b.get("title") or "") + " " + (b.get("author") or "") + " " +
                                               b.get("name", "") + " " + (b.get("series") or "") + " " +
                                               " ".join(b.get("tags") or []) + " " + (b.get("description") or "") + " " +
                                               book_alias_text.get(b["id"], "")).lower()]
        sorters = {
            "recent": lambda b: (-(b.get("last_read") or 0), -(b.get("added") or 0)),
            "added": lambda b: -(b.get("added") or 0),
            "title": lambda b: (b.get("title") or b.get("name") or "").lower(),
            "size": lambda b: -(b.get("size") or 0),
            "progress": lambda b: -(b.get("pct") or 0),
            "rating": lambda b: (-(b.get("rating") or 0), -(b.get("last_read") or 0)),
            "author": lambda b: (b.get("author") or "").lower(),
            "words": lambda b: -(b.get("wc") or 0),
        }
        books.sort(key=sorters.get(sort, sorters["recent"]))
        total = len(books)
        page = books[offset:offset + limit]
        try:
            c2 = db()
            try:
                _spd = reading_speed_cpm(c2, self.uid)
            finally:
                c2.close()
            for b in page:
                b["remaining_minutes"] = remaining_minutes_for(b, _spd)
        except Exception:
            pass
        if g("slim") in ("1", "true"):
            # 列表只需要展示字段；简介/出版社等详情再取，减小首屏 JSON
            for b in page:
                for k in ("description", "publisher", "language", "relpath", "fp", "mtime"):
                    b.pop(k, None)
        payload = {"items": page, "total": total, "offset": offset, "limit": limit, "facets": facets}
        if _cache_ver is not None:
            try:
                _data = json.dumps(payload, ensure_ascii=False, default=_json_default).encode("utf-8")
                _books_cache_put(self.uid, _raw_query, _cache_ver, _data)
                return self._send_json_bytes(_data, 200)
            except Exception:
                pass
        return self.send_json(payload)

    def _continue_items(self, conn):
        rows = conn.execute(BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0 AND b.kind='book' AND COALESCE(s.last_read,0)>0 AND COALESCE(s.status,'unread')!='done' AND COALESCE(s.pct,0)<99.5 ORDER BY COALESCE(s.last_read,0) DESC LIMIT 16", (self.uid,)).fetchall()
        books = [row_to_book(r) for r in rows]
        speed = reading_speed_cpm(conn, self.uid)
        for b in books:
            b["remaining_minutes"] = remaining_minutes_for(b, speed)
        return books, speed

    def api_continue_reading(self):
        if not lib_ready():
            return self.send_json({"items": []})
        conn = db()
        try:
            books, speed = self._continue_items(conn)
        finally:
            conn.close()
        return self.send_json({"items": books, "speed_cpm": speed})

    def api_facets(self, qs):
        typ = (qs.get("type", ["author"])[0] or "author").strip()
        col = "author" if typ == "author" else ("series" if typ == "series" else "")
        if not col:
            return self.send_json({"items": []})
        conn = db()
        try:
            if typ == "author":
                rows = conn.execute(
                    "SELECT id, TRIM(COALESCE(author,'')) AS v, COALESCE(has_cover,0) AS has_cover FROM books "
                    "WHERE COALESCE(missing,0)=0 AND kind='book' AND TRIM(COALESCE(author,''))!=''").fetchall()
                amap = ITERATION.alias_map(conn)
                agg = {}
                for r in rows:
                    nm = ITERATION.resolve_author(r["v"], amap)
                    key = ITERATION.author_norm(nm)
                    ent = agg.setdefault(key, {"name": nm, "count": 0, "cover_id": ""})
                    ent["count"] += 1
                    if r["has_cover"] and not ent["cover_id"]:
                        ent["cover_id"] = r["id"]
                items = sorted(agg.values(), key=lambda x: (-x["count"], x["name"].lower()))
                return self.send_json({"items": items, "type": typ})
            rows = conn.execute(
                "SELECT MIN(CASE WHEN has_cover=1 THEN id END) AS cover_id, "
                "TRIM(COALESCE(%s,'')) AS v, COUNT(*) AS c "
                "FROM books WHERE COALESCE(missing,0)=0 AND kind='book' AND TRIM(COALESCE(%s,''))!='' "
                "GROUP BY TRIM(COALESCE(%s,'')) ORDER BY c DESC, v ASC" % (col, col, col)).fetchall()
        finally:
            conn.close()
        items = [{"name": r["v"], "count": int(r["c"] or 0), "cover_id": r["cover_id"] or ""} for r in rows]
        return self.send_json({"items": items, "type": typ})

    def api_search_books(self, qs):
        q = (qs.get("q", [""])[0] or "").strip()
        mode = (qs.get("mode", ["fulltext"])[0] or "fulltext").strip()
        ffmt = (qs.get("fmt", [""])[0] or "").strip().lower()
        fstatus = (qs.get("status", [""])[0] or "").strip().lower()
        fauthor = (qs.get("author", [""])[0] or "").strip()
        ftag = (qs.get("tag", [""])[0] or "").strip()
        try:
            offset = max(0, int(qs.get("offset", ["0"])[0] or 0))
        except Exception:
            offset = 0
        # 搜索语法：空格分词 = AND；-词 = 排除词
        tokens = [t for t in re.split(r"\s+", q) if t]
        inc_terms = [t for t in tokens if not (t.startswith("-") and len(t) > 1)]
        exc_terms = [t[1:] for t in tokens if t.startswith("-") and len(t) > 1]
        if not q and not (ffmt or fstatus or fauthor or ftag):
            return self.send_json({"meta": [], "hits": [], "groups": [], "indexed": True, "total_meta": 0,
                                   "total_hits": 0, "mode": mode, "include_terms": [], "exclude_terms": []})
        conn = db()
        try:
            rows = conn.execute(BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0 AND b.kind='book' ORDER BY b.added DESC", (self.uid,)).fetchall()
            books = [row_to_book(r) for r in rows]
            speed = reading_speed_cpm(conn, self.uid)
            rmap = ITERATION.reviews_map(_SELF_MOD, self.uid)
            for _b in books:
                _b["rating"] = int((rmap.get(_b["id"]) or {}).get("rating") or 0)
            amap = ITERATION.alias_map(conn)
            ITERATION.normalize_book_authors(books, amap)
            _alias_by_main = {}
            for _ar in ITERATION.alias_rows(conn):
                if _ar.get("main_norm") and _ar.get("alias"):
                    _alias_by_main.setdefault(_ar["main_norm"], []).append(_ar["alias"])
            book_alias_text = {b["id"]: " ".join(_alias_by_main.get(ITERATION.author_norm(b.get("author")), [])) for b in books}
        finally:
            conn.close()
        if ffmt and ffmt != "all":
            books = [b for b in books if (b.get("ext") or "").lower() == ffmt]
        if fstatus and fstatus != "all":
            books = [b for b in books if (b.get("status") or "unread") == fstatus]
        if fauthor:
            want_author = ITERATION.resolve_author(fauthor, amap)
            books = [b for b in books if (b.get("author") or "").strip() == want_author]
        if ftag:
            books = [b for b in books if ftag in (b.get("tags") or [])]
        for b in books:
            b["remaining_minutes"] = remaining_minutes_for(b, speed)
        bmap = {b["id"]: b for b in books}
        def meta_text(b):
            return ((b.get("title") or "") + " " + (b.get("author") or "") + " " + (b.get("name") or "") + " " +
                    (b.get("series") or "") + " " + " ".join(b.get("tags") or []) + " " +
                    (b.get("description") or "") + " " + book_alias_text.get(b["id"], "")).lower()
        if inc_terms:
            meta = [b for b in books if all(t.lower() in meta_text(b) for t in inc_terms) and
                    not any(x.lower() in meta_text(b) for x in exc_terms)]
        else:
            meta = [b for b in books if not any(x.lower() in meta_text(b) for x in exc_terms)]
        hits = []
        indexed = True
        if mode in ("fulltext", "all"):
            if inc_terms or exc_terms:
                res = FTS.search_multi(inc_terms, exc_terms, limit=240, book_ids=list(bmap.keys())) if inc_terms else {"hits": [], "indexed": True, "mode": "fts"}
                indexed = res.get("indexed", False)
                for h in res.get("hits", []):
                    b = bmap.get(h.get("book_id"))
                    if not b:
                        continue
                    snip, _m = self._purify_text_safe(self.uid, b["id"], None, h.get("snip") or "", target="body")
                    ctitle, _m2 = self._purify_text_safe(self.uid, b["id"], None, h.get("ctitle") or "", target="toc")
                    hits.append({"book": b, "chapter": h.get("chapter"), "ctitle": ctitle, "snip": snip})
        groups = []
        if hits:
            gmap = {}
            order = []
            for h in hits:
                bid = h["book"]["id"]
                if bid not in gmap:
                    gmap[bid] = {"book": h["book"], "count": 0, "hits": []}
                    order.append(bid)
                gmap[bid]["count"] += 1
                if len(gmap[bid]["hits"]) < 30:
                    gmap[bid]["hits"].append({"chapter": h["chapter"], "ctitle": h["ctitle"], "snip": h["snip"]})
            groups = [gmap[bid] for bid in order]
            groups.sort(key=lambda g: -g["count"])
        return self.send_json({"meta": meta[:120], "total_meta": len(meta), "hits": hits[offset:offset + 60],
                               "groups": groups[:40], "total_hit_books": len(groups),
                               "total_hits": len(hits), "indexed": indexed, "mode": mode, "offset": offset,
                               "include_terms": inc_terms, "exclude_terms": exc_terms})

    # ---------- 阅读设置 / 统计 ----------
    def api_get_reader_settings(self):
        conn = db()
        try:
            return self.send_json({"settings": load_reader_settings(conn, self.uid)})
        finally:
            conn.close()

    def api_set_reader_settings(self, body):
        s = body.get("settings") if isinstance(body.get("settings"), dict) else body
        clean = clean_reader_settings(s if isinstance(s, dict) else {})
        payload = json.dumps(clean, ensure_ascii=False)
        conn = db()
        try:
            conn.execute("INSERT INTO reader_settings (user_id, json, updated) VALUES (?,?,?) "
                         "ON CONFLICT(user_id) DO UPDATE SET json=excluded.json, updated=excluded.updated",
                         (self.uid, payload, time.time()))
            conn.commit()
            return self.send_json({"ok": True})
        finally:
            conn.close()

    # ---------- 设置中心 prefs ----------
    def api_get_prefs(self):
        conn = db()
        try:
            prefs = _prefs_load_db(conn, self.uid)
        finally:
            conn.close()
        return self.send_json({"prefs": prefs})

    def api_set_prefs(self, body):
        patch = body.get("patch") if isinstance(body.get("patch"), dict) else body
        clean, errors = _validate_prefs(patch, partial=True)
        if errors:
            return self.send_json({"code": "SH-VALIDATION-003", "error": "；".join(errors)}, 400)
        conn = db()
        try:
            prefs = _prefs_load_db(conn, self.uid)
            for g, vals in clean.items():
                prefs[g].update(vals)
            with DB_WRITE_LOCK:
                _prefs_save_db(conn, self.uid, prefs)
                conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True, "prefs": prefs})

    def api_reset_prefs(self, body):
        defaults = _prefs_defaults()
        if not isinstance(body, dict):
            body = {}
        group = body.get("group")
        scope = body.get("scope")
        conn = db()
        try:
            if scope == "all" or not group:
                prefs = defaults
            elif group in PREFS_SCHEMA:
                prefs = _prefs_load_db(conn, self.uid)
                prefs[group] = defaults[group]
            else:
                return self.send_json({"code": "SH-VALIDATION-003", "error": "未知设置组"}, 400)
            with DB_WRITE_LOCK:
                _prefs_save_db(conn, self.uid, prefs)
                conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True, "prefs": prefs})

    def api_export_prefs(self):
        conn = db()
        try:
            prefs = _prefs_load_db(conn, self.uid)
        finally:
            conn.close()
        # 仅导出非敏感开关项；令牌/密码/绝对路径一律不进响应
        settings = {
            "fulltext": bool(CFG.get("fulltext", True)),
            "share_mode": bool(CFG.get("share_mode")),
            "auto_backup_daily": bool(CFG.get("auto_backup_daily", False)),
            "export_template": str(CFG.get("export_template") or "classic"),
            "assistant_enabled": bool(CFG.get("assistant_enabled", False)),
        }
        return self.send_json({"format": "xingliu-settings", "version": 1, "prefs": prefs, "settings": settings})

    def api_import_prefs(self, body):
        if not isinstance(body, dict):
            return self.send_json({"code": "SH-VALIDATION-001", "error": "导入内容必须是对象"}, 400)
        data = body.get("data") if isinstance(body.get("data"), dict) else body
        if not isinstance(data, dict):
            return self.send_json({"code": "SH-VALIDATION-001", "error": "导入内容必须是对象"}, 400)
        incoming = data.get("prefs") if isinstance(data.get("prefs"), dict) else data
        # 严格 schema：全量校验通过后才一次性写入；任一字段非法都不改现有设置（原子）
        clean, errors = _validate_prefs(incoming, partial=False)
        if errors:
            return self.send_json({"code": "SH-VALIDATION-003", "error": "；".join(errors)}, 400)
        conn = db()
        try:
            with DB_WRITE_LOCK:
                _prefs_save_db(conn, self.uid, clean)
                conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True, "prefs": clean})

    def api_reading_stats(self):
        conn = db()
        try:
            now = time.time()
            rows = conn.execute("SELECT ts, seconds, chars, book_id FROM reading_log WHERE user_id=?", (self.uid,)).fetchall()
            done = conn.execute("SELECT COUNT(*) AS c FROM user_book_state WHERE user_id=? AND status='done'", (self.uid,)).fetchone()["c"]
            lt = time.localtime(now)
            day_start = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
            total = sum(float(r["seconds"] or 0) for r in rows)
            total_chars = sum(float(r["chars"] or 0) for r in rows)
            today = sum(float(r["seconds"] or 0) for r in rows if r["ts"] >= day_start)
            # 每天秒数/字数 map（按本地日期）
            day_map = {}
            for r in rows:
                k = _local_day_key(r["ts"])
                d = day_map.setdefault(k, {"seconds": 0.0, "chars": 0.0})
                d["seconds"] += float(r["seconds"] or 0)
                d["chars"] += float(r["chars"] or 0)
            days7 = []
            for i in range(6, -1, -1):
                d = day_start - i * 86400
                key = _local_day_key(d)
                dm = day_map.get(key) or {"seconds": 0, "chars": 0}
                days7.append({"date": time.strftime("%m-%d", time.localtime(d)), "full": key,
                              "seconds": int(dm["seconds"]), "chars": int(dm["chars"])})
            days30 = []
            for i in range(29, -1, -1):
                d = day_start - i * 86400
                key = _local_day_key(d)
                dm = day_map.get(key) or {"seconds": 0, "chars": 0}
                days30.append({"date": time.strftime("%m-%d", time.localtime(d)), "full": key,
                               "seconds": int(dm["seconds"]), "chars": int(dm["chars"])})
            # 周视图：最近 8 个自然周（周一起始）每日数据聚合
            weeks = []
            weekday = lt.tm_wday  # Monday=0
            monday = day_start - weekday * 86400
            for w in range(7, -1, -1):
                ws = monday - w * 7 * 86400
                sec = 0.0; ch = 0.0; wdays = 0
                for k in range(7):
                    key = _local_day_key(ws + k * 86400)
                    dm = day_map.get(key)
                    if dm:
                        sec += dm["seconds"]; ch += dm["chars"]
                        if dm["seconds"] > 0: wdays += 1
                weeks.append({"start": time.strftime("%m-%d", time.localtime(ws)), "seconds": int(sec),
                              "chars": int(ch), "days": wdays})
            # 连续阅读天数：当前 streak 从今天（今天未读则从昨天）往前数；最长 streak 遍历全部有记录日期
            read_dates = sorted(k for k, v in day_map.items() if v["seconds"] > 0)
            longest = 0; run = 0; prev_dt = None
            for k in read_dates:
                try:
                    dt = time.strptime(k, "%Y-%m-%d")
                except Exception:
                    continue
                if prev_dt is not None and (time.mktime(dt) - time.mktime(prev_dt)) == 86400:
                    run += 1
                else:
                    run = 1
                longest = max(longest, run)
                prev_dt = dt
            cur_streak = 0
            probe = day_start
            today_key = _local_day_key(now)
            if today_key not in read_dates and len(read_dates) >= 0:
                # 今天还没读：允许从昨天开始算（不打断连续记录）
                if (day_map.get(_local_day_key(day_start - 86400)) or {}).get("seconds", 0) > 0:
                    probe = day_start - 86400
                else:
                    probe = None
            if probe is not None:
                for i in range(0, 3660):
                    k = _local_day_key(probe - i * 86400)
                    if (day_map.get(k) or {}).get("seconds", 0) > 0:
                        cur_streak += 1
                    else:
                        break
            speed = reading_speed_cpm(conn, self.uid)
            # 正在读的书：按当前速度估算剩余时间
            brows = conn.execute(BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0 AND b.kind='book' AND (COALESCE(s.status,'unread')='reading' OR COALESCE(s.pct,0)>0) ORDER BY COALESCE(s.last_read,0) DESC LIMIT 60", (self.uid,)).fetchall()
            books_remaining = []
            for br in brows:
                try:
                    b = row_to_book(br)
                    bpct = _safe_float(b.get("pct"), 0.0, 0.0, 100.0)
                    if bpct >= 99.5:
                        continue
                    rm = remaining_minutes_for(b, speed)
                    books_remaining.append({"id": b["id"], "title": b.get("title") or b["name"],
                                            "pct": round(bpct, 1), "wc": _safe_int(b.get("wc"), 0, 0),
                                            "remaining_minutes": rm, "ext": b["ext"]})
                except Exception:
                    continue
            try:
                settings = load_reader_settings(conn, self.uid)
            except Exception:
                settings = {}
            goal = _safe_int(settings.get("goal"), 30, 1, 600)
        finally:
            conn.close()
        return self.send_json({
            "total_seconds": int(total), "today_seconds": int(today), "days": days7, "days30": days30,
            "weeks": weeks, "week_seconds": sum(d["seconds"] for d in days7),
            "month_seconds": sum(d["seconds"] for d in days30),
            "total_chars": int(total_chars), "avg_speed_cpm": speed,
            "streak_current": cur_streak, "streak_longest": longest,
            "finished": done, "goal_min": goal,
            "today_pct": min(100, round(today / max(1, goal * 60) * 100)),
            "books_remaining": books_remaining,
        })

    # ---------- 整理中心概览 / 日志 ----------
    def api_curate_overview(self):
        if not lib_ready():
            return self.send_json({"others": [], "broken": [], "apks": [], "archives": [], "quarantine": [], "logs": [],
                                   "health": {}, "missing": [], "no_cover_sample": [], "tiny_books": [], "no_author_sample": []})
        conn = db()
        try:
            rows = conn.execute(BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0 ORDER BY b.added DESC", (self.uid,)).fetchall()
            books = [row_to_book(r) for r in rows]
            miss_rows = conn.execute(BOOK_SELECT + "WHERE COALESCE(b.missing,0)=1 AND b.kind='book' ORDER BY b.added DESC LIMIT 100", (self.uid,)).fetchall()
            missing = [row_to_book(r) for r in miss_rows]
            qn = [dict(r) for r in conn.execute("SELECT * FROM quarantine ORDER BY ts DESC LIMIT 200").fetchall()]
            for q in qn:
                sz, ex = self._quarantine_size(q)
                q["size"] = sz
                q["exists"] = ex
            logs = [dict(r) for r in conn.execute("SELECT * FROM op_log ORDER BY id DESC LIMIT 80").fetchall()]
        finally:
            conn.close()
        book_only = [b for b in books if b["kind"] == "book"]
        broken = [b for b in book_only if b.get("broken")]
        no_cover = [b for b in book_only if not b.get("has_cover") and FORMATS.is_epub_container(b["ext"])]
        tiny = [b for b in book_only if (b.get("size") or 0) < 2048]
        no_author = [b for b in book_only if b["ext"] in ("epub", "txt") and not (b.get("author") or "").strip()]
        health = {
            "books": len(book_only),
            "archives": len([b for b in books if b["kind"] == "archive" and not b["relpath"].startswith(EXTRACTED_DIRNAME + "/")]),
            "total_size": sum((b.get("size") or 0) for b in books),
            "missing": len(missing),
            "broken": len(broken),
            "no_cover": len(no_cover),
            "tiny": len(tiny),
            "no_author": len(no_author),
            "quarantine": len(qn),
            "indexed_fts": 0,
        }
        try:
            c2 = db()
            try:
                health["indexed_fts"] = FTS.count_indexed()
            finally:
                c2.close()
        except Exception:
            health["indexed_fts"] = 0
        return self.send_json({
            "others": [b for b in books if b["kind"] == "other"][:300],
            "broken": broken[:300],
            "apks": [b for b in books if b["kind"] == "apk"][:300],
            "archives": [b for b in books if b["kind"] == "archive" and not b["relpath"].startswith(EXTRACTED_DIRNAME + "/")][:300],
            "quarantine": qn, "logs": logs,
            "health": health,
            "missing": missing[:100],
            "no_cover_sample": [{"id": b["id"], "title": b.get("title") or b["name"], "relpath": b["relpath"]} for b in no_cover[:40]],
            "tiny_books": [{"id": b["id"], "title": b.get("title") or b["name"], "name": b["name"], "size": b["size"], "relpath": b["relpath"]} for b in tiny[:60]],
            "no_author_sample": [{"id": b["id"], "title": b.get("title") or b["name"], "name": b["name"], "ext": b["ext"]} for b in no_author[:40]],
        })

    def api_oplog(self, qs):
        conn = db()
        try:
            rows = [dict(r) for r in conn.execute("SELECT * FROM op_log WHERE user_id=? ORDER BY id DESC LIMIT 200", (self.uid,)).fetchall()]
        finally:
            conn.close()
        return self.send_json({"items": rows})

    def api_logs(self, qs):
        try:
            n = min(500, max(10, int(qs.get("lines", ["150"])[0])))
        except Exception:
            n = 150
        lines = []
        try:
            if os.path.isfile(LOG_PATH):
                with open(LOG_PATH, "r", encoding="utf-8", errors="replace") as f:
                    lines = f.read().splitlines()[-n:]
        except Exception:
            pass
        return self.send_json({"lines": lines})

    def api_fts_status(self):
        st = FTS.status()
        try:
            fts_map = FTS.state_map()
            st["indexed_books"] = fts_map.get("__count__", 0)
            conn = db()
            try:
                _ph = ",".join("?" for _ in FTS_EXTS)
                rows = conn.execute("SELECT id, mtime, size FROM books WHERE COALESCE(missing,0)=0 AND kind='book' AND ext IN (%s)" % _ph, FTS_EXTS).fetchall()
                total = len(rows)
                pend = 0
                for r in rows:
                    if (r["size"] or 0) > 50 * 1024 * 1024:
                        continue
                    hit = fts_map.get(r["id"])
                    if not hit or abs((hit[0] or 0) - (r["mtime"] or 0)) >= 1.0 or hit[1] != r["size"]:
                        pend += 1
                st["total_books"] = total
                st["pending_books"] = pend
            finally:
                conn.close()
            st["db_bytes"] = FTS.db_size()
            st["main_db_bytes"] = os.path.getsize(DB_PATH) if os.path.isfile(DB_PATH) else 0
        except Exception:
            pass
        return self.send_json(st)

    # ---------- 自定义书架 ----------
    def api_shelves_list(self):
        conn = db()
        try:
            return self.send_json({"items": self._shelves_rows(conn)})
        finally:
            conn.close()

    def api_shelves_save(self, body):
        name = str(body.get("name") or "").strip()[:40]
        if not name:
            return self.send_json({"error": "书架名称不能为空"}, 400)
        rules = body.get("rules") if isinstance(body.get("rules"), dict) else {}
        clean = {}
        if isinstance(rules.get("conditions"), list):
            conds = []
            for c in rules["conditions"][:12]:
                if not isinstance(c, dict):
                    continue
                field = str(c.get("field") or c.get("key") or "").strip()
                val = str(c.get("value") or "").strip()[:60]
                if field in ("status", "fmt", "ext", "tag", "q", "author", "series", "progress", "has_cover") and val:
                    if field == "ext":
                        field = "fmt"
                    conds.append({"field": field, "value": val})
            if conds:
                clean["match"] = "any" if rules.get("match") == "any" else "all"
                clean["conditions"] = conds
        if not clean:
            for k in ("status", "fmt", "tag", "q", "author", "series"):
                if rules.get(k):
                    clean[k] = str(rules[k]).strip()[:60]
        sid_raw = body.get("id")
        if sid_raw in (None, "", 0, "0"):
            sid = 0
        else:
            sid = _safe_int(sid_raw, 0, 1, 9223372036854775807)
            if sid <= 0:
                return self.send_json({"error": "书架 ID 无效"}, 400)
        conn = db()
        try:
            if sid:
                conn.execute("UPDATE shelves SET name=?, rules=? WHERE id=? AND user_id=?",
                             (name, json.dumps(clean, ensure_ascii=False), sid, self.uid))
            else:
                cur = conn.execute("INSERT INTO shelves (user_id, name, rules, created) VALUES (?,?,?,?)",
                                   (self.uid, name, json.dumps(clean, ensure_ascii=False), time.time()))
                sid = cur.lastrowid
            conn.commit()
            return self.send_json({"ok": True, "id": sid, "shelves": self._shelves_rows(conn)})
        finally:
            conn.close()

    def api_shelves_delete(self, body):
        sid = _safe_int(body.get("id"), 0, 1, 9223372036854775807)
        if sid <= 0:
            return self.send_json({"error": "书架 ID 无效"}, 400)
        conn = db()
        try:
            conn.execute("DELETE FROM shelves WHERE id=? AND user_id=?", (sid, self.uid))
            conn.commit()
            return self.send_json({"ok": True, "shelves": self._shelves_rows(conn)})
        finally:
            conn.close()

    # ---------- 批注 ----------
    def _ann_filter_raw(self, qs):
        return bool(qs and (qs.get("filter", ["purified"])[0] or "purified") == "raw")

    def _purify_ann_row(self, bid, row, qs):
        if self._ann_filter_raw(qs):
            return row
        out = dict(row)
        for f in ("quote", "note", "prefix", "suffix", "chapter_title"):
            val = out.get(f)
            if val:
                pv, _m = self._purify_text_safe(self.uid, bid, None, str(val), target="body", qs=qs)
                out[f] = pv
        return out

    def api_annotations_list(self, bid, qs=None):
        conn = db()
        try:
            rows = [dict(r) for r in conn.execute(
                "SELECT * FROM annotations WHERE book_id=? AND user_id=? ORDER BY chapter, created", (bid, self.uid)).fetchall()]
        finally:
            conn.close()
        rows = [self._purify_ann_row(bid, r, qs) for r in rows]
        return self.send_json({"items": rows})

    def api_annotations_save(self, body):
        raw_bid = body.get("book_id")
        if not isinstance(raw_bid, (str, int)) or isinstance(raw_bid, bool):
            return self.send_json({"error": "缺少 book_id"}, 400)
        bid = str(raw_bid).strip()
        if not bid or not re.fullmatch(r"[0-9a-fA-F]{6,16}", bid):
            return self.send_json({"error": "book_id 无效"}, 400)
        quote = str(body.get("quote") or "")[:600]
        note = str(body.get("note") or "")[:2000]
        color = str(body.get("color") or "yellow")[:16]
        if color not in ("yellow", "green", "blue", "pink", "purple", "underline"):
            color = "yellow"
        chapter = _safe_int(body.get("chapter"), 0, 0, 10_000_000)
        pct = _safe_float(body.get("pct"), 0.0, 0.0, 100.0)
        prefix = str(body.get("prefix") or "")[:80]
        suffix = str(body.get("suffix") or "")[:80]
        chapter_title = str(body.get("chapter_title") or "").strip()[:120]
        anchor = _safe_int(body.get("anchor"), -1) if body.get("anchor") is not None else -1
        anchor_end = _safe_int(body.get("anchor_end"), -1) if body.get("anchor_end") is not None else -1
        if anchor < -1 or anchor > 20_000_000:
            anchor = -1
        if anchor_end < -1 or anchor_end > 20_000_000:
            anchor_end = -1
        if anchor >= 0 and anchor_end < anchor:
            anchor_end = anchor + len(quote)
        meta_in = body.get("meta")
        if isinstance(meta_in, (dict, list)):
            meta = json.dumps(meta_in, ensure_ascii=False)[:4000]
        else:
            meta = str(meta_in or "")[:4000]
        aid_raw = body.get("id")
        aid = 0
        if aid_raw not in (None, "", 0, "0"):
            aid = _safe_int(aid_raw, 0, 1, 9223372036854775807)
            if aid <= 0:
                return self.send_json({"error": "批注 ID 无效"}, 400)
        try:
            now = time.time()
            box = {"aid": aid}

            def write(c):
                # 读写都放在可重试事务内：FUSE 盘并发时初始 SELECT 也可能瞬时 SHORT_READ，
                # 在外层直接 503 会让用户丢一条批注；整段重试后成功即返回 200。
                if not get_book(c, bid, self.uid):
                    raise _NotFound("书籍不存在")
                if box["aid"]:
                    cur = _db_execute_retry(c, "UPDATE annotations SET chapter=?, chapter_title=?, anchor=?, anchor_end=?, quote=?, prefix=?, suffix=?, meta=?, note=?, color=?, pct=?, updated=? "
                                 "WHERE id=? AND user_id=? AND book_id=?",
                                 (chapter, chapter_title, anchor, anchor_end, quote, prefix, suffix, meta, note, color, pct, now, aid, self.uid, bid))
                    if not cur.rowcount:
                        raise _NotFound("批注不存在或已删除")
                else:
                    cur = _db_execute_retry(c, "INSERT INTO annotations (user_id, book_id, chapter, chapter_title, anchor, anchor_end, quote, prefix, suffix, meta, note, color, pct, created, updated) "
                                       "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                       (self.uid, bid, chapter, chapter_title, anchor, anchor_end, quote, prefix, suffix, meta, note, color, pct, now, now))
                    box["aid"] = cur.lastrowid
                row = c.execute("SELECT * FROM annotations WHERE id=? AND user_id=?", (box["aid"], self.uid)).fetchone()
                box["row"] = dict(row) if row else None

            with DB_WRITE_LOCK:
                db_write_retry(write)
            aid = box["aid"]
            return self.send_json({"ok": True, "annotation": box.get("row")})
        except _NotFound as nf:
            return self.send_404(str(nf))
        except sqlite3.Error as e:
            if _is_db_ioerr(e):
                _fallback_to_delete()
                log("SH-IO-004 annotation db ioerr: %s code=%s %s" % (type(e).__name__, getattr(e, "sqlite_errorcode", None), SAFE.strip_abs_paths(str(e))))
                return self.send_json({"code": "SH-IO-004", "error": "存储盘暂时读写不稳定，这次保存没有成功"}, 503)
            raise

    def api_annotations_delete(self, body):
        aid = _safe_int(body.get("id"), 0, 1, 9223372036854775807)
        if aid <= 0:
            return self.send_json({"error": "批注 ID 无效"}, 400)
        conn = db()
        try:
            conn.execute("DELETE FROM annotations WHERE id=? AND user_id=?", (aid, self.uid))
            conn.commit()
            return self.send_json({"ok": True})
        finally:
            conn.close()

    def api_annotations_export(self, bid, qs):
        fmt = (qs.get("fmt", ["md"])[0] or "md").lower()
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            if not b:
                return self.send_404("书籍不存在")
            rows = [dict(r) for r in conn.execute(
                "SELECT * FROM annotations WHERE book_id=? AND user_id=? ORDER BY chapter, created", (bid, self.uid)).fetchall()]
        finally:
            conn.close()
        if not self._ann_filter_raw(qs):
            rows = [self._purify_ann_row(bid, r, qs) for r in rows]
        title = b.get("title") or b.get("name") or "book"
        tpl = get_active_export_template()
        colors = tpl.get("colors") or ANN_COLOR_NAMES
        fields = set(tpl.get("fields") or EXPORT_FIELDS)
        for r in rows:
            r["chapter_label"] = ann_chapter_label(r)
        if fmt == "json":
            data = json.dumps({"book": title, "author": b.get("author") or "", "annotations": rows, "template": tpl.get("id")}, ensure_ascii=False, indent=2).encode("utf-8")
            return self.send_bytes(data, "application/json; charset=utf-8", extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''annotations.json"})
        if fmt == "html":
            data = build_annotations_html("《%s》批注笔记" % title, [{"title": title, "author": b.get("author") or "", "rows": rows}], tpl=tpl).encode("utf-8")
            return self.send_bytes(data, "text/html; charset=utf-8", extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''annotations.html"})
        if fmt == "csv":
            lines = ["章节,颜色,原文,想法,进度%,时间"]

            def q(v):
                return '"' + str(v or "").replace('"', '""') + '"'
            for r in rows:
                lines.append(",".join([q(r.get("chapter_label") or ("第 %d 章" % (r["chapter"] + 1))), q(colors.get(r["color"], r["color"])), q(r["quote"]), q(r["note"]),
                                        q(round(r["pct"] or 0, 1)), q(time.strftime("%Y-%m-%d %H:%M", time.localtime(r["created"] or 0)))]))
            data = ("\ufeff" + "\r\n".join(lines)).encode("utf-8")
            return self.send_bytes(data, "text/csv; charset=utf-8", extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''annotations.csv"})
        ctx = {"book_title": title, "title": title, "author": b.get("author") or "", "count": len(rows),
               "date": time.strftime("%Y-%m-%d %H:%M")}
        md = [_tpl_expand(tpl.get("header_md") or "# {{book_title}}", ctx), ""]
        if "author" in fields and (b.get("author") or ""):
            md.append("作者：" + (b.get("author") or ""))
            md.append("")
        cur_ch = None
        cur_label = None
        for r in rows:
            rl = r.get("chapter_label") or ("第 %d 章" % (int(r.get("chapter") or 0) + 1))
            if "chapter" in fields and (r["chapter"] != cur_ch or rl != cur_label):
                cur_ch = r["chapter"]
                cur_label = rl
                md.append("## %s" % rl)
            line_parts = []
            if "color" in fields:
                line_parts.append("[%s]" % colors.get(r["color"], r["color"]))
            if "quote" in fields:
                line_parts.append((r["quote"] or "").replace("\n", " "))
            if line_parts:
                md.append("- " + " ".join(line_parts))
            if "note" in fields and r["note"]:
                md.append("  - 想法：" + r["note"].replace("\n", " "))
            extra = []
            if "pct" in fields:
                extra.append("进度 %.0f%%" % float(r.get("pct") or 0))
            if "time" in fields and r.get("created"):
                extra.append(time.strftime("%Y-%m-%d", time.localtime(r["created"])))
            if extra:
                md.append("  - " + " · ".join(extra))
            md.append("")
        if not rows:
            md.append("（还没有批注）")
        foot = (tpl.get("footer_md") or "").strip()
        if foot:
            md += ["", _tpl_expand(foot, ctx)]
        data = ("\ufeff" + "\n".join(md)).encode("utf-8")
        return self.send_bytes(data, "text/markdown; charset=utf-8", extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''annotations.md"})

    # ---------- 全部批注（跨书） ----------
    def api_annotations_all(self, qs):
        q = (qs.get("q", [""])[0] or "").strip()
        bid = (qs.get("book_id", [""])[0] or "").strip()
        color = (qs.get("color", [""])[0] or "").strip()
        only_note = (qs.get("note", [""])[0] or "") in ("1", "true")
        limit = _safe_int(qs.get("limit", ["300"])[0], 300, 1, 500)
        offset = _safe_int(qs.get("offset", ["0"])[0], 0, 0, 9223372036854775807)
        where = ["a.user_id=?"]
        args = [self.uid]
        if bid:
            where.append("a.book_id=?")
            args.append(bid)
        if color:
            where.append("a.color=?")
            args.append(color)
        if only_note:
            where.append("COALESCE(a.note,'')!=''")
        if q:
            where.append("(a.quote LIKE ? OR a.note LIKE ?)")
            args.extend(["%" + q + "%", "%" + q + "%"])
        w = " AND ".join(where)
        conn = db()
        try:
            total = conn.execute("SELECT COUNT(*) AS c FROM annotations a WHERE " + w, tuple(args)).fetchone()["c"]
            rows = [dict(r) for r in conn.execute(
                "SELECT a.id, a.book_id, a.chapter, a.chapter_title, a.anchor, a.anchor_end, a.quote, a.prefix, a.suffix, a.meta, a.note, a.color, a.pct, a.created, a.updated, "
                "COALESCE(NULLIF(b.title,''), b.name, '未知书籍') AS book_title, COALESCE(b.author,'') AS book_author, "
                "COALESCE(b.ext,'') AS book_ext, COALESCE(b.relpath,'') AS book_relpath "
                "FROM annotations a LEFT JOIN books b ON b.id=a.book_id WHERE " + w +
                " ORDER BY a.updated DESC, a.id DESC LIMIT ? OFFSET ?",
                tuple(args + [limit, offset])).fetchall()]
            stats = {
                "total": conn.execute("SELECT COUNT(*) AS c FROM annotations WHERE user_id=?", (self.uid,)).fetchone()["c"],
                "with_note": conn.execute("SELECT COUNT(*) AS c FROM annotations WHERE user_id=? AND COALESCE(note,'')!=''", (self.uid,)).fetchone()["c"],
                "books": conn.execute("SELECT COUNT(DISTINCT book_id) AS c FROM annotations WHERE user_id=?", (self.uid,)).fetchone()["c"],
                "colors": {},
            }
            for r in conn.execute("SELECT color, COUNT(*) AS c FROM annotations WHERE user_id=? GROUP BY color", (self.uid,)).fetchall():
                stats["colors"][r["color"]] = r["c"]
        finally:
            conn.close()
        for r in rows:
            r["chapter_label"] = ann_chapter_label(r)
            if not self._ann_filter_raw(qs):
                bid_r = r.get("book_id") or ""
                for f in ("quote", "note", "prefix", "suffix", "chapter_title"):
                    val = r.get(f)
                    if val:
                        pv, _m = self._purify_text_safe(self.uid, bid_r, None, str(val), target="body", qs=qs)
                        r[f] = pv
        return self.send_json({"items": rows, "total": total, "stats": stats, "limit": limit, "offset": offset})

    def api_annotations_export_all(self, qs):
        fmt = (qs.get("fmt", ["md"])[0] or "md").lower()
        q = (qs.get("q", [""])[0] or "").strip()
        color = (qs.get("color", [""])[0] or "").strip()
        only_note = (qs.get("note", [""])[0] or "") in ("1", "true")
        conn = db()
        try:
            brows = conn.execute(
                "SELECT COALESCE(NULLIF(b.title,''), b.name, '未命名') AS title, COALESCE(b.author,'') AS author, b.id AS id "
                "FROM books b WHERE EXISTS (SELECT 1 FROM annotations a WHERE a.book_id=b.id AND a.user_id=?) "
                "ORDER BY COALESCE(NULLIF(b.title,''), b.name, '') COLLATE NOCASE", (self.uid,)).fetchall()
            sections = []
            for br in brows:
                where = ["user_id=?", "book_id=?"]
                args = [self.uid, br["id"]]
                if color:
                    where.append("color=?")
                    args.append(color)
                if only_note:
                    where.append("COALESCE(note,'')!=''")
                if q:
                    where.append("(quote LIKE ? OR note LIKE ?)")
                    args.extend(["%" + q + "%", "%" + q + "%"])
                rows = [dict(r) for r in conn.execute(
                    "SELECT * FROM annotations WHERE " + " AND ".join(where) + " ORDER BY chapter, created", tuple(args)).fetchall()]
                if rows:
                    if not self._ann_filter_raw(qs):
                        rows = [self._purify_ann_row(br["id"], r, qs) for r in rows]
                    sections.append({"title": br["title"], "author": br["author"], "book_id": br["id"], "rows": rows})
        finally:
            conn.close()
        all_rows = []
        for s in sections:
            for r in s["rows"]:
                rr = dict(r)
                rr["book_title"] = s["title"]
                rr["book_author"] = s["author"]
                all_rows.append(rr)
        tpl = get_active_export_template()
        colors = tpl.get("colors") or ANN_COLOR_NAMES
        fields = set(tpl.get("fields") or EXPORT_FIELDS)
        if fmt == "json":
            data = json.dumps({"exported_at": time.strftime("%Y-%m-%d %H:%M:%S"), "template": tpl.get("id"),
                               "books": [{"book": s["title"], "author": s["author"], "annotations": s["rows"]} for s in sections],
                               "items": all_rows}, ensure_ascii=False, indent=2).encode("utf-8")
            return self.send_bytes(data, "application/json; charset=utf-8",
                                   extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''all-annotations.json"})
        if fmt == "csv":
            lines = ["书名,作者,章节,颜色,原文,想法,进度%,时间"]

            def qq(v):
                return '"' + str(v or "").replace('"', '""') + '"'
            for s in sections:
                for r in s["rows"]:
                    lines.append(",".join([qq(s["title"]), qq(s["author"]), qq(ann_chapter_label(r)),
                                            qq(colors.get(r["color"], r["color"])), qq(r["quote"]), qq(r["note"]),
                                            qq(round(r["pct"] or 0, 1)),
                                            qq(time.strftime("%Y-%m-%d %H:%M", time.localtime(r["created"] or 0)))]))
            data = ("\ufeff" + "\r\n".join(lines)).encode("utf-8")
            return self.send_bytes(data, "text/csv; charset=utf-8",
                                   extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''all-annotations.csv"})
        if fmt == "html":
            data = build_annotations_html("星流书阁 · 全部批注笔记", sections, tpl=tpl).encode("utf-8")
            return self.send_bytes(data, "text/html; charset=utf-8",
                                   extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''all-annotations.html"})
        ctx = {"book_title": "星流书阁 · 全部批注笔记", "title": "星流书阁 · 全部批注笔记", "author": "",
               "count": len(all_rows), "books": len(sections), "date": time.strftime("%Y-%m-%d %H:%M")}
        md = [_tpl_expand(tpl.get("header_md") or "# {{book_title}}", ctx), ""]
        if "{{count}}" not in (tpl.get("header_md") or ""):
            md += ["共 %d 本、%d 条批注 · 导出于 %s" % (len(sections), len(all_rows), time.strftime("%Y-%m-%d %H:%M")), ""]
        for s in sections:
            if "book" in fields:
                md.append("## 《%s》%s" % (s["title"], (" · " + s["author"]) if ("author" in fields and s["author"]) else ""))
                md.append("")
            cur_ch = None
            cur_label = None
            for r in s["rows"]:
                rl = ann_chapter_label(r)
                if "chapter" in fields and (r["chapter"] != cur_ch or rl != cur_label):
                    cur_ch = r["chapter"]
                    cur_label = rl
                    md.append("### %s" % rl)
                line_parts = []
                if "color" in fields:
                    line_parts.append("[%s]" % colors.get(r["color"], r["color"]))
                if "quote" in fields:
                    line_parts.append((r["quote"] or "").replace("\n", " "))
                if line_parts:
                    md.append("- " + " ".join(line_parts))
                if "note" in fields and r["note"]:
                    md.append("  - 想法：" + r["note"].replace("\n", " "))
                extra = []
                if "pct" in fields:
                    extra.append("进度 %.0f%%" % float(r.get("pct") or 0))
                if "time" in fields and r.get("created"):
                    extra.append(time.strftime("%Y-%m-%d", time.localtime(r["created"])))
                if extra:
                    md.append("  - " + " · ".join(extra))
                md.append("")
        if not sections:
            md.append("（还没有批注）")
        foot = (tpl.get("footer_md") or "").strip()
        if foot:
            md += ["", _tpl_expand(foot, ctx)]
        data = ("\ufeff" + "\n".join(md)).encode("utf-8")
        return self.send_bytes(data, "text/markdown; charset=utf-8",
                               extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''all-annotations.md"})

    # ---------- 书内搜索 ----------
    def api_book_search(self, bid, qs):
        q = (qs.get("q", [""])[0] or "").strip()
        if not q:
            return self.send_json({"hits": [], "total": 0})
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            return self.send_404("书籍不存在")
        full = os.path.join(LIB_DIR, b["relpath"])
        hits = []
        ql = q.lower()
        if b["ext"] in TEXT_READ_EXTS:
            item = txt_get(bid, full)
            text = item["text"]
            chs = item["chapters"]
            for i, (pos, title) in enumerate(chs):
                if len(hits) >= 100:
                    break
                end = chs[i + 1][0] if i + 1 < len(chs) else len(text)
                seg = text[pos:end]
                low = seg.lower()
                start = 0
                while len(hits) < 100:
                    k = low.find(ql, start)
                    if k < 0:
                        break
                    a = max(0, k - 24)
                    c = min(len(seg), k + len(q) + 24)
                    snip, _m = self._purify_text_safe(self.uid, bid, None, re.sub(r"\s+", " ", seg[a:c]), target="body")
                    hits.append({"chapter": i, "ctitle": title, "snip": snip,
                                 "pct": round(((pos + k) / max(1, len(text))) * 100, 2)})
                    start = k + max(1, len(q))
        elif FORMATS.is_epub_container(b["ext"]):
            try:
                eb = EpubBook(full)
                try:
                    spine = list(eb.spine_paths)
                    tmap = {c["i"]: c["t"] for c in eb.chapters()}
                    for i in range(len(spine)):
                        if len(hits) >= 100:
                            break
                        try:
                            html = eb.chapter_html(i, "_")
                        except Exception:
                            continue
                        html = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", html, flags=re.S | re.I)
                        html = re.sub(r"<br\s*/?>", "\n", html, flags=re.I)
                        html = re.sub(r"</(p|div|h[1-6]|li|blockquote|tr)>", "\n", html, flags=re.I)
                        txt = htmlmod.unescape(re.sub(r"<[^>]+>", "", html))
                        txt = re.sub(r"[ \t\u00a0]+", " ", txt)
                        low = txt.lower()
                        start = 0
                        while len(hits) < 100:
                            k = low.find(ql, start)
                            if k < 0:
                                break
                            a = max(0, k - 24)
                            c = min(len(txt), k + len(q) + 24)
                            snip, _m = self._purify_text_safe(self.uid, bid, None, re.sub(r"\s+", " ", txt[a:c]), target="body")
                            hits.append({"chapter": i, "ctitle": tmap.get(i, ""), "snip": snip,
                                         "pct": round(((i + k / max(1, len(txt))) / max(1, len(spine))) * 100, 2)})
                            start = k + max(1, len(q))
                finally:
                    eb.close()
            except Exception as e:
                return self.send_json({"hits": [], "total": 0, "error": str(e)})
        return self.send_json({"hits": hits, "total": len(hits), "q": q})


# ---------- 章节体检 ----------
    def api_book_chapter_health(self, bid):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            return self.send_404("书籍不存在")
        if b.get("broken"):
            return self.send_json({"error": "这个文件是残缺的（没下载完整），无法做章节体检"}, 400)
        ext = b["ext"]
        if ext not in TEXT_READ_EXTS and not FORMATS.is_epub_container(ext):
            return self.send_json({"error": "章节体检支持 EPUB 与各类文本文档格式（TXT/FB2/DOCX/RTF/HTML/UMD/MOBI 等）"}, 400)
        full = os.path.join(LIB_DIR, b["relpath"])
        ad_rxs = []
        for p in OPS.AD_PATTERNS:
            try:
                ad_rxs.append(re.compile(p, re.I))
            except re.error:
                pass

        def ad_count(seg):
            n = 0
            for ln in seg.splitlines():
                s = ln.strip()
                if s and len(s) <= 120 and any(rx.search(s) for rx in ad_rxs):
                    n += 1
            return n

        epub_compare = None
        full_text = ""
        txt_item = None
        try:
            if ext in TEXT_READ_EXTS:
                item = txt_get(bid, full)
                txt_item = item
                text = item["text"]
                full_text = text
                chs = item["chapters"]
                chapters = []
                for i, (pos, title) in enumerate(chs):
                    end = chs[i + 1][0] if i + 1 < len(chs) else len(text)
                    seg = text[pos:end]
                    chapters.append({
                        "i": i, "title": title,
                        "chars": len(re.sub(r"\s+", "", seg)),
                        "garbled": seg.count("\ufffd"),
                        "ad_lines": ad_count(seg),
                    })
            else:
                eb = EpubBook(full)
                try:
                    spine = list(eb.spine_paths)
                    tmap = {c["i"]: c["t"] for c in eb.chapters()}
                    chapters = []
                    chapter_texts = []
                    for i in range(len(spine)):
                        try:
                            html = eb.chapter_html(i, "_")
                        except Exception:
                            chapters.append({"i": i, "title": tmap.get(i, ""), "chars": 0, "garbled": 0, "ad_lines": 0})
                            chapter_texts.append("")
                            continue
                        html = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", html, flags=re.S | re.I)
                        html = re.sub(r"<br\s*/?>", "\n", html, flags=re.I)
                        html = re.sub(r"</(p|div|h[1-6]|li|blockquote|tr)>", "\n", html, flags=re.I)
                        txt = htmlmod.unescape(re.sub(r"<[^>]+>", "", html))
                        txt = re.sub(r"[ \t\u00a0]+", " ", txt)
                        chapter_texts.append(txt)
                        chapters.append({
                            "i": i, "title": tmap.get(i, "") or ("第 %d 节" % (i + 1)),
                            "chars": len(re.sub(r"\s+", "", txt)),
                            "garbled": txt.count("\ufffd"),
                            "ad_lines": ad_count(txt),
                        })
                    full_text = "\n".join(chapter_texts)
                    # 目录与 spine 对照：哪些目录条目缺文件 / 哪些有正文的章节被目录漏掉
                    try:
                        spine_norm = {}
                        for i, p in enumerate(spine):
                            spine_norm.setdefault(p.lower(), i)
                        toc_entries = eb.toc_entries()
                        covered = set()
                        toc_missing = []
                        for tpath, ttitle in toc_entries:
                            if not tpath:
                                continue
                            lp = tpath.lower()
                            if eb.find(tpath) is None:
                                toc_missing.append({"title": (ttitle or "")[:80], "path": tpath, "reason": "文件缺失"})
                                continue
                            if lp not in spine_norm:
                                toc_missing.append({"title": (ttitle or "")[:80], "path": tpath, "reason": "不在正文 spine 中"})
                                continue
                            covered.add(lp)
                        spine_unlisted = []
                        for i, p in enumerate(spine):
                            if p.lower() in covered:
                                continue
                            # 有正文但目录没列到的章节（过滤封面/版权等超短页 <100 字）
                            if i < len(chapters) and chapters[i]["chars"] >= 100:
                                spine_unlisted.append({
                                    "i": i, "title": chapters[i]["title"], "path": p,
                                    "chars": chapters[i]["chars"],
                                })
                        epub_compare = {
                            "toc_total": len(toc_entries), "spine_total": len(spine),
                            "toc_missing_count": len(toc_missing), "spine_unlisted_count": len(spine_unlisted),
                            "toc_missing": toc_missing[:50], "spine_unlisted": spine_unlisted[:100],
                        }
                    except Exception:
                        epub_compare = None
                finally:
                    eb.close()
        except Exception as e:
            return self.send_json({"error": "体检失败：%s" % e}, 500)
        moji = OPS.detect_mojibake(full_text)
        rep = OPS.chapter_health(chapters, mojibake=moji)

        def add_issue(finding, suggestion=""):
            base = "没有发现明显的章节结构问题"
            if base in rep.get("findings", []):
                rep["findings"] = [x for x in rep["findings"] if x != base]
            rep["findings"].append(finding)
            if suggestion:
                rep["suggestions"].append(suggestion)

        if epub_compare and (epub_compare["toc_missing_count"] or epub_compare["spine_unlisted_count"]):
            dm = epub_compare["toc_missing_count"]
            du = epub_compare["spine_unlisted_count"]
            rep["score"] = max(0, rep["score"] - min(15, 3 * min(dm, 5) + 2 * min(du, 5)))
            rep["level"] = OPS.level_for_score(rep["score"])
            if dm:
                ex = epub_compare["toc_missing"][0]
                add_issue("EPUB 目录有 %d 个条目对应的文件缺失或不在正文中（如「%s」：%s）" % (
                    dm, ex.get("title") or ex.get("path"), ex.get("reason") or ""),
                    "可在详情里点「检查 / 修复」修复 EPUB 结构（目录/OPF），或重新获取完整版本。")
            if du:
                ex = epub_compare["spine_unlisted"][0]
                add_issue("EPUB 有 %d 个有正文的章节没有被目录列出（如第 %d 节「%s」）" % (
                    du, int(ex.get("i", 0)) + 1, ex.get("title") or ex.get("path")),
                    "这些章节仍可正常阅读；想补全目录可在详情里用「检查 / 修复」或手动编辑 EPUB 的 nav/NCX。")
        recommendation = None
        if ext == "txt":
            try:
                rule = get_book_rule(bid)
                saved = (rule.get("regex") or "").strip()
                recommendation = OPS.recommend_txt_rule(
                    full_text, current_regex=saved or None,
                    current_total=len(txt_item["chapters"]) if txt_item else len(chapters),
                    has_custom=bool(saved))
                if recommendation:
                    rep["suggestions"].append("分章规则建议：可一键切换为「%s」——%s" % (
                        recommendation["name"], recommendation["reason"]))
            except Exception:
                recommendation = None
        rep.update({"ok": True, "book_id": bid, "ext": ext, "title": b.get("title") or b.get("name"),
                    "epub_toc_spine": epub_compare, "rule_recommendation": recommendation})
        return self.send_json(rep)


# ---------- 小说文件处理工具 ----------
    def _ingest_created_file(self, abspath, relpath):
        bid = make_id(relpath)
        st = os.stat(abspath)
        info = parse_book_item(bid, abspath, relpath, st.st_size, st.st_mtime)
        conn = db()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO books (id, relpath, name, ext, kind, size, mtime, title, author, series, chapters, wc, "
                "has_cover, meta, added, missing, fp, description, publisher, language) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?,?,?)",
                (bid, relpath, info["name"], info["ext"], info["kind"], info["size"], info["mtime"], info["title"],
                 info["author"], info["series"], info["chapters"], info["wc"], info["has_cover"], info["meta"], time.time(),
                 info["fp"], info["description"], info["publisher"], info["language"]))
            conn.commit()
        finally:
            conn.close()
        try:
            FTS.invalidate_book(bid)
        except Exception:
            pass
        return bid

    def _backup_txt(self, bid, path):
        try:
            os.makedirs(TXT_BACKUP_DIR, exist_ok=True)
            dst = os.path.join(TXT_BACKUP_DIR, "%s-%s.txt" % (bid, time.strftime("%Y%m%d-%H%M%S")))
            if not os.path.exists(dst):
                shutil.copy2(path, dst)
            files = sorted(f for f in os.listdir(TXT_BACKUP_DIR) if f.startswith(bid + "-") and f.endswith(".txt"))
            for old in files[:-5]:
                try:
                    os.remove(os.path.join(TXT_BACKUP_DIR, old))
                except OSError:
                    pass
            return dst
        except Exception:
            return None

    def api_batch_replace(self, body):
        ids = body.get("ids") or []
        find = str(body.get("find") or "")
        repl = str(body.get("replace") or "")
        apply = bool(body.get("apply"))
        if not isinstance(ids, list) or not ids or not find.strip():
            return self.send_json({"error": "请选择书籍并填写要查找的内容"}, 400)
        if len(find) > 80 or len(repl) > 200:
            return self.send_json({"error": "查找≤80字，替换≤200字"}, 400)
        exts = body.get("exts") or ["epub", "txt"]
        conn = db()
        try:
            books = []
            for bid in ids[:200]:
                b = get_book(conn, bid, self.uid)
                if b and b["ext"] in exts and b["ext"] in ("epub", "txt") and not b.get("broken"):
                    books.append({"id": b["id"], "title": b.get("title") or b["name"], "ext": b["ext"], "relpath": b["relpath"]})
        finally:
            conn.close()
        results = []
        total = 0
        for b in books:
            full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
            try:
                if b["ext"] == "epub":
                    if apply:
                        backup_epub(b["id"], full)
                    r = epub_replace_text(full, find, repl, apply=apply)
                else:
                    if apply:
                        self._backup_txt(b["id"], full)
                    r = OPS.replace_txt_file(full, find, repl, apply=apply)
                if apply and r.get("count"):
                    try:
                        refresh_book_row(b["id"], self.uid)
                    except Exception:
                        pass
                total += r.get("count", 0)
                results.append({"id": b["id"], "title": b["title"], "count": r.get("count", 0),
                                "samples": (r.get("samples") or [])[:2]})
            except Exception as e:
                results.append({"id": b["id"], "title": b["title"], "error": str(e)[:80]})
        if apply and total:
            conn = db()
            try:
                add_oplog(conn, self.uid, "batch_replace", "批量替换「%s」→「%s」共 %d 处" % (find[:20], repl[:20], total))
                conn.commit()
            finally:
                conn.close()
        return self.send_json({"ok": True, "applied": apply, "total": total, "results": results})

    # ---------- 整理中心 · 入库整理流水线 ----------
    def _pipeline_job(self, jid):
        jid = re.sub(r"[^A-Za-z0-9_\-]+", "", str(jid or ""))
        conn = db()
        try:
            r = conn.execute("SELECT * FROM pipeline_jobs WHERE id=? AND user_id=?", (jid, self.uid)).fetchone()
            return jid, (dict(r) if r else None)
        finally:
            conn.close()

    def api_pipeline_jobs(self):
        conn = db()
        try:
            rows = [dict(r) for r in conn.execute(
                "SELECT id, created, status, src_dir, options, report, applied_files, updated FROM pipeline_jobs WHERE user_id=? ORDER BY created DESC LIMIT 30",
                (self.uid,)).fetchall()]
        finally:
            conn.close()
        out = []
        for r in rows:
            try:
                rep = json.loads(r.get("report") or "{}")
            except Exception:
                rep = {}
            out.append({"id": r["id"], "created": r["created"], "status": r["status"],
                        "src_dir": r["src_dir"], "summary": rep.get("summary") or {},
                        "applied_files": json.loads(r.get("applied_files") or "[]")})
        return self.send_json({"items": out})

    def api_pipeline_preview(self, body):
        def perr(msg, http=400, code="SH-VALIDATION-003"):
            return self.send_json({"error": msg, "message": msg, "code": code}, http)
        if not self._client_is_this_machine():
            return perr("入库整理需要读取本机文件夹，只能在星流书阁所在的电脑上操作", 403, "SH-AUTH-003")
        if not lib_ready():
            return perr("请先选择书库文件夹")
        src_dir = os.path.abspath(os.path.expanduser(str(body.get("dir") or "").strip().strip('"')))
        if not os.path.isdir(src_dir):
            return perr("文件夹不存在：" + src_dir)
        try:
            if os.path.commonpath([src_dir, os.path.abspath(LIB_DIR)]) == os.path.abspath(LIB_DIR):
                return perr("不能选择当前书库文件夹本身或书库内的目录。入库整理用于处理书库外的下载文件夹；书库里已有的书请用书架/整理中心的批量工具处理。")
        except Exception:
            pass
        raw_opts = body.get("options") if isinstance(body.get("options"), dict) else {}
        opts = {
            "extract": bool(raw_opts.get("extract", True)),
            "clean_txt": bool(raw_opts.get("clean_txt", True)),
            "txt2epub": bool(raw_opts.get("txt2epub", True)),
            "rename": bool(raw_opts.get("rename", True)),
            "dup_check": bool(raw_opts.get("dup_check", True)),
            "template": str(raw_opts.get("template") or "{title} - {author}")[:120],
        }
        job_id = "pl_" + time.strftime("%Y%m%d-%H%M%S") + "_" + secrets.token_hex(3)
        job_dir = os.path.join(PIPELINE_DIR, job_id)
        out_dir = os.path.join(job_dir, "out")
        work_dir = os.path.join(job_dir, "work")
        os.makedirs(out_dir, exist_ok=True)
        os.makedirs(work_dir, exist_ok=True)
        log_lines = []
        errors = []
        # 1) 列出文件夹文件（只读取源目录，不改动/删除原件）
        src_files = []
        try:
            for root, dirs, fs in os.walk(src_dir):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for fn in sorted(fs):
                    if fn.startswith(".") or fn.endswith((".tmp", ".part")):
                        continue
                    p = os.path.join(root, fn)
                    if os.path.isfile(p):
                        src_files.append((os.path.relpath(p, src_dir).replace("\\", "/"), p))
                    if len(src_files) >= 300:
                        break
                if len(src_files) >= 300:
                    break
        except Exception as e:
            return perr("读取文件夹失败：%s" % e)
        if not src_files:
            return perr("所选文件夹里没有可处理的文件")
        total_bytes = sum(os.path.getsize(p) for _, p in src_files if os.path.isfile(p))
        if total_bytes > 1500 * 1024 * 1024:
            return perr("文件夹总大小超过 1.5GB 安全上限，请分批整理")
        work_books = []  # (显示来源, 路径, ext, 来源类型)
        extracted_count = 0
        skipped = 0
        for rel, p in src_files:
            ext = file_ext(p)
            if opts["extract"] and is_archive_name(p):
                edest = os.path.join(job_dir, "extracted", "arc%02d_%s" % (len(log_lines) + 1, OPS.safe_filename_part(os.path.splitext(os.path.basename(p))[0], 30) or "archive"))
                before_logs = len(log_lines)
                log_lines.append("解压：%s" % rel[:80])
                more = extract_archive_file(p, edest, nested=True, log=log_lines)
                for f in more:
                    if file_ext(f) in BOOK_EXTS:
                        try:
                            r2 = os.path.relpath(f, job_dir).replace("\\", "/")
                        except Exception:
                            r2 = os.path.basename(f)
                        work_books.append((rel + " → " + r2, f, file_ext(f), "archive"))
                        extracted_count += 1
            elif ext in BOOK_EXTS:
                work_books.append((rel, p, ext, "source"))
            else:
                skipped += 1
        # 读取书库现有书目用于查重
        lib_books = []
        if opts["dup_check"]:
            conn = db()
            try:
                rows = conn.execute(BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0 AND b.kind='book'", (self.uid,)).fetchall()
                lib_books = [row_to_book(r) for r in rows]
            finally:
                conn.close()
        def norm_title(s):
            return re.sub(r"[\s\-_—·.．,，:：;；()（）\[\]【】《》<>「」\"'!！?？]+", "", str(s or "")).lower()
        lib_fp = {}
        lib_title = {}
        for lb in lib_books:
            fp = lb.get("fp") or ""
            if fp:
                lib_fp.setdefault(fp, []).append(lb)
            nt = norm_title(lb.get("title") or os.path.splitext(lb.get("name") or lb.get("name") or "")[0])
            if len(nt) >= 2:
                lib_title.setdefault(nt, []).append(lb)
        items = []
        cleaned_n = 0; converted_n = 0; renamed_n = 0; dup_hits = 0
        for idx, (display, path, ext, origin) in enumerate(work_books[:250]):
            item = {"src": display, "origin": origin, "steps": [], "output_name": "", "before_chars": None,
                    "after_chars": None, "converted_by": "", "error": "", "content_fp": "",
                    "dup": {"in_library": [], "similar_library": [], "in_batch": []}}
            cur_path, cur_ext = path, ext
            base_name = os.path.splitext(os.path.basename(path))[0]
            try:
                content_fp = file_fingerprint(path)
            except Exception:
                content_fp = ""
            try:
                info = parse_book_item("__pipeline__", path, os.path.basename(path), os.path.getsize(path), os.path.getmtime(path))
                title = info.get("title") or base_name
                author = info.get("author") or ""
                series = info.get("series") or ""
            except Exception:
                title, author, series = base_name, "", ""
            if ext == "txt" and opts["clean_txt"]:
                try:
                    raw = open(path, "rb").read()
                    text, enc = OPS.decode_text(raw)
                    new_text, stats = OPS.clean_txt_text(text)
                    item["before_chars"] = stats.get("before_chars")
                    item["after_chars"] = stats.get("after_chars")
                    cpath = os.path.join(work_dir, "m%03d_cleaned.txt" % idx)
                    with open(cpath, "w", encoding="utf-8") as f:
                        f.write(new_text)
                    cur_path, cur_ext = cpath, "txt"
                    try:
                        content_fp = "txt:" + hashlib.sha1(new_text.strip().encode("utf-8", "ignore")).hexdigest()
                    except Exception:
                        pass
                    item["steps"].append("净化 TXT（去广告 %d 行 / 去重 %d 段 / 压缩空行）" % (
                        stats.get("lines_removed", 0), stats.get("dup_removed", 0)))
                    cleaned_n += 1
                    if float(stats.get("after_chars") or 0) <= 0:
                        item["error"] = "净化后正文为空，已跳过"
                        items.append(item); errors.append("%s：净化后为空" % display); continue
                except Exception as e:
                    item["error"] = "TXT 净化失败：%s" % str(e)[:100]
                    errors.append("%s：%s" % (display, item["error"])); items.append(item); continue
            if opts["txt2epub"] and cur_ext in TEXT_READ_EXTS:
                target = os.path.join(work_dir, "m%03d.epub" % idx)
                try:
                    used, warns = convert_file_to_epub(cur_path, target, cur_ext, title, author)
                    if os.path.isfile(target) and os.path.getsize(target) > 0:
                        cur_path, cur_ext = target, "epub"
                        item["converted_by"] = used
                        item["steps"].append("转 EPUB（内置解析）")
                        if warns:
                            item["steps"].append("提示：" + "；".join(warns)[:120])
                        converted_n += 1
                except Exception as e:
                    item["steps"].append("转 EPUB 失败，保留原格式：%s" % str(e)[:80])
            try:
                st2 = os.stat(cur_path)
                info2 = parse_book_item("__pipeline_out__", cur_path, os.path.basename(cur_path), st2.st_size, st2.st_mtime)
                title2 = info2.get("title") or title
                author2 = info2.get("author") or author
                series2 = info2.get("series") or series
            except Exception:
                title2, author2, series2 = title, author, series
            if opts["rename"]:
                new_name = OPS.render_name_template(opts["template"] or "{title}", title2, author2, series2, cur_ext)
                if new_name != os.path.basename(cur_path):
                    item["steps"].append("重命名：%s → %s" % (os.path.basename(cur_path), new_name))
                    renamed_n += 1
            else:
                new_name = OPS.render_name_template("{title}", title2, author2, series2, cur_ext) if origin == "archive" else os.path.basename(cur_path)
                if not new_name.lower().endswith("." + cur_ext):
                    new_name += "." + cur_ext
            new_name = OPS.safe_filename_part(new_name, 140) or ("book_%03d.%s" % (idx, cur_ext))
            if not new_name.lower().endswith("." + cur_ext):
                new_name += "." + cur_ext
            # 输出目录内防重名
            cand = new_name; k = 2
            while os.path.exists(os.path.join(out_dir, cand)):
                stem, e2 = os.path.splitext(new_name)
                cand = "%s (%d)%s" % (stem, k, e2); k += 1
            dst = os.path.join(out_dir, cand)
            shutil.copy2(cur_path, dst)
            fp = file_fingerprint(dst); size = os.path.getsize(dst)
            item.update({"output_name": cand, "size": size, "title": title2, "author": author2, "fp": fp, "content_fp": content_fp})
            if opts["dup_check"]:
                exact = lib_fp.get(fp, [])[:5]
                item["dup"]["in_library"] = [{"id": lb["id"], "title": lb.get("title") or lb.get("name"), "relpath": lb.get("relpath"), "ext": lb.get("ext")} for lb in exact]
                nt = norm_title(title2)
                sim = []
                if len(nt) >= 2:
                    for kt, arr in lib_title.items():
                        if kt == nt or (len(nt) >= 4 and len(kt) >= 4 and (nt in kt or kt in nt)):
                            sim.extend(arr)
                sim_ids = {x["id"] for x in exact}
                item["dup"]["similar_library"] = [{"id": lb["id"], "title": lb.get("title") or lb.get("name"), "ext": lb.get("ext"), "size": lb.get("size")}
                                                  for lb in sim if lb["id"] not in sim_ids][:5]
                # 批内查重（与已处理项比对：内容指纹相同，或标题规范化后相同；跨格式也能识别）
                for prev_i, prev in enumerate(items):
                    same_content = bool((content_fp and prev.get("content_fp") == content_fp) or prev.get("fp") == fp)
                    if same_content or (nt and norm_title(prev.get("title")) == nt):
                        item["dup"]["in_batch"].append({"index": prev_i, "output_name": prev.get("output_name"), "same_content": same_content})
                if item["dup"]["in_library"] or item["dup"]["in_batch"]:
                    dup_hits += 1
            items.append(item)
        summary = {
            "source_files": len(src_files), "work_books": len(work_books), "output_files": len(items),
            "extracted": extracted_count, "cleaned": cleaned_n, "converted": converted_n, "renamed": renamed_n,
            "dup_count": dup_hits, "skipped": skipped, "errors": len(errors),
        }
        report = {"job_id": job_id, "source_dir": src_dir, "created": time.time(), "options": opts,
                  "summary": summary, "items": items, "log": log_lines[:300], "errors": errors[:100]}
        with open(os.path.join(job_dir, "report.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        conn = db()
        try:
            conn.execute("INSERT INTO pipeline_jobs (id, user_id, created, status, src_dir, options, report, applied_files, updated) VALUES (?,?,?,?,?,?,?,?,?)",
                         (job_id, self.uid, time.time(), "preview", src_dir, json.dumps(opts, ensure_ascii=False),
                          json.dumps(report, ensure_ascii=False), "[]", time.time()))
            add_oplog(conn, self.uid, "pipeline_preview", "入库整理预览：%s → %d 个文件（查重命中 %d）" % (src_dir, len(items), dup_hits))
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True, "job_id": job_id, "summary": summary, "items": items,
                               "log": log_lines[:120], "errors": errors[:40], "options": opts})

    def api_pipeline_apply(self, body):
        if not self._client_is_this_machine():
            return self.send_json({"error": "入库整理只能在星流书阁所在的电脑上操作"}, 403)
        jid, job = self._pipeline_job(body.get("job_id"))
        if not job:
            return self.send_404("整理任务不存在")
        if job["status"] != "preview":
            return self.send_json({"error": "该任务已%s，不能重复应用" % ("应用" if job["status"] == "applied" else "处理")}, 400)
        out_dir = os.path.join(PIPELINE_DIR, jid, "out")
        if not os.path.isdir(out_dir):
            return self.send_json({"error": "预览输出已丢失，请重新预览"}, 400)
        dst_dir = os.path.join(LIB_DIR, "_入库整理", jid)
        os.makedirs(dst_dir, exist_ok=True)
        moved = []
        try:
            for fn in sorted(os.listdir(out_dir)):
                sp = os.path.join(out_dir, fn)
                if not os.path.isfile(sp):
                    continue
                dp = os.path.join(dst_dir, fn)
                if os.path.exists(dp):
                    stem, e2 = os.path.splitext(fn); k = 2
                    while os.path.exists(dp):
                        dp = os.path.join(dst_dir, "%s (%d)%s" % (stem, k, e2)); k += 1
                shutil.move(sp, dp)
                rel = "_入库整理/%s/%s" % (jid, os.path.basename(dp))
                try:
                    self._ingest_created_file(dp, rel)
                except Exception as e:
                    log("pipeline ingest failed: %s" % e)
                moved.append(rel)
        except Exception as e:
            return self.send_json({"error": "应用失败：%s" % e}, 500)
        conn = db()
        try:
            conn.execute("UPDATE pipeline_jobs SET status='applied', applied_files=?, updated=? WHERE id=?",
                         (json.dumps(moved, ensure_ascii=False), time.time(), jid))
            add_oplog(conn, self.uid, "pipeline_apply", "入库整理应用：%d 个文件移入书库 _入库整理/%s" % (len(moved), jid))
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True, "job_id": jid, "moved": len(moved), "files": moved,
                               "message": "已应用：%d 个文件已入库（_入库整理/%s），可在同页撤销" % (len(moved), jid)})

    def api_pipeline_undo(self, body):
        if not self._client_is_this_machine():
            return self.send_json({"error": "入库整理只能在星流书阁所在的电脑上操作"}, 403)
        jid, job = self._pipeline_job(body.get("job_id"))
        if not job:
            return self.send_404("整理任务不存在")
        if job["status"] == "preview":
            shutil.rmtree(os.path.join(PIPELINE_DIR, jid), ignore_errors=True)
            conn = db()
            try:
                conn.execute("UPDATE pipeline_jobs SET status='discarded', updated=? WHERE id=?", (time.time(), jid))
                conn.commit()
            finally:
                conn.close()
            return self.send_json({"ok": True, "job_id": jid, "moved": 0, "message": "已放弃预览，源文件夹未被改动"})
        if job["status"] != "applied":
            return self.send_json({"error": "该任务当前状态为「%s」，无法撤销" % job["status"]}, 400)
        rels = []
        try:
            rels = json.loads(job.get("applied_files") or "[]")
        except Exception:
            rels = []
        conn = db()
        moved = []
        try:
            ids = []
            for rel in rels:
                row = conn.execute("SELECT id FROM books WHERE relpath=? AND COALESCE(missing,0)=0", (rel,)).fetchone()
                if row:
                    ids.append(row["id"])
            if ids:
                moved = self._quarantine_books(conn, ids[:300], "入库整理撤销")
            conn.execute("UPDATE pipeline_jobs SET status='undone', updated=? WHERE id=?", (time.time(), jid))
            add_oplog(conn, self.uid, "pipeline_undo", "入库整理撤销：%d 个文件移入书库回收站" % len(moved))
            conn.commit()
        finally:
            conn.close()
        for bid in moved:
            try:
                FTS.invalidate_book(bid)
            except Exception:
                pass
        return self.send_json({"ok": True, "job_id": jid, "moved": len(moved),
                               "message": "已撤销：%d 个入库文件已移入书库回收站（可恢复）" % len(moved)})

    # ---------- Calibre 只读导入 / 迁移 ----------
    def _calibre_admin_guard(self):
        if not self._need_admin():
            return False
        if not self._client_is_this_machine():
            self.send_json({"code": "SH-LAN-006", "error": "这个操作只能在星流书阁所在的电脑上做"}, 403)
            return False
        return True

    def api_calibre_probe(self, qs):
        if not self._calibre_admin_guard():
            return
        raw = qs.get("path", [""])[0] if qs else ""
        root, err = _calibre_validate_root(raw)
        if err:
            ent = ERR.lookup(err) or ERR.lookup("SH-CALIBRE-002")
            return self.send_json({"ok": False, "available": False, "code": err,
                                   "message": ent["message"]}, ent["http"])
        try:
            items, total, perr = _calibre_read_plan(root, [])
        except sqlite3.Error:
            return self.send_json({"code": "SH-CALIBRE-002",
                                   "error": "metadata.db 无法读取（可能损坏或不是 Calibre 书库）"}, 400)
        if perr:
            ent = ERR.lookup(perr) or ERR.lookup("SH-CALIBRE-002")
            return self.send_json({"ok": False, "available": False, "code": perr,
                                   "message": ent["message"]}, ent["http"])
        summary = _calibre_summary(items)
        return self.send_json({"ok": True, "available": True, "total": total,
                               "readable": len(items), "importable": summary["new"],
                               "message": "可读取到 Calibre 书库"})

    def api_calibre_preview(self, body):
        if not self._calibre_admin_guard():
            return
        if not lib_ready():
            return self.send_json({"error": "请先在书库设置里选择书库文件夹"}, 400)
        root, err = _calibre_validate_root(body.get("path"))
        if err:
            ent = ERR.lookup(err)
            return self.send_json({"code": err, "error": ent["message"]}, ent["http"])
        conn = db()
        try:
            existing = _calibre_existing_books(conn)
        finally:
            conn.close()
        try:
            items, total, perr = _calibre_read_plan(root, existing)
        except sqlite3.Error:
            return self.send_json({"code": "SH-CALIBRE-002",
                                   "error": "metadata.db 无法读取（可能损坏或不是 Calibre 书库）"}, 400)
        if perr:
            ent = ERR.lookup(perr)
            return self.send_json({"code": perr, "error": ent["message"]}, ent["http"])
        return self.send_json({"ok": True, "summary": _calibre_summary(items),
                               "items": [_calibre_public_item(i) for i in items[:CALIBRE_MAX_BOOKS]]})

    def api_calibre_import(self, body):
        if not self._calibre_admin_guard():
            return
        if not lib_ready():
            return self.send_json({"error": "请先在书库设置里选择书库文件夹"}, 400)
        root, err = _calibre_validate_root(body.get("path"))
        if err:
            ent = ERR.lookup(err)
            return self.send_json({"code": err, "error": ent["message"]}, ent["http"])
        raw_ids = body.get("ids") or body.get("tokens") or []
        wanted = {str(x).strip() for x in raw_ids} if isinstance(raw_ids, list) else set()
        wanted.discard("")

        conn = db()
        try:
            existing = _calibre_existing_books(conn)
        finally:
            conn.close()
        try:
            items, _total, perr = _calibre_read_plan(root, existing)
        except sqlite3.Error:
            return self.send_json({"code": "SH-CALIBRE-002",
                                   "error": "metadata.db 无法读取（可能损坏或不是 Calibre 书库）"}, 400)
        if perr:
            ent = ERR.lookup(perr)
            return self.send_json({"code": perr, "error": ent["message"]}, ent["http"])

        targets = [i for i in items if i["action"] == "import"]
        if wanted:
            targets = [i for i in targets if str(i["calibre_id"]) in wanted]
        if len(targets) > CALIBRE_MAX_BOOKS:
            return self.send_json({"code": "SH-CALIBRE-004",
                                   "error": "一次最多导入 %d 本，请分批处理" % CALIBRE_MAX_BOOKS}, 413)
        total_bytes = sum(i["size"] for i in targets)
        if total_bytes > CALIBRE_MAX_BATCH_BYTES:
            return self.send_json({"code": "SH-CALIBRE-004",
                                   "error": "这批文件总量超过 2GB 上限，请分批处理"}, 413)
        try:
            free = shutil.disk_usage(LIB_DIR).free
            if free < total_bytes + 64 * 1024 * 1024:
                return self.send_json({"code": "SH-STORAGE-001", "error": "书库所在磁盘空间不足"}, 507)
        except OSError:
            pass

        token = secrets.token_hex(8)
        batch_dir = CALIBRE_IMPORT_DIR + "/" + token
        batch_abs = os.path.join(LIB_DIR, *batch_dir.split("/"))

        records = []
        imported, skipped, errors = [], [], []
        for it in items:
            if it["action"] == "skip_duplicate":
                skipped.append({"title": it["title"], "reason": it["reason"]})
            elif it["action"] == "skip_invalid":
                errors.append({"title": it["title"], "reason": it["reason"]})
        if not targets:
            return self.send_json({"ok": True, "token": None, "imported": [], "imported_count": 0,
                                   "skipped": skipped, "errors": errors,
                                   "message": "没有可导入的新书（重复 / 无效已跳过）"})
        os.makedirs(batch_abs, exist_ok=True)
        for it in targets:
            dst_rel = ""
            bid = ""
            cover_name = ""
            cover_data = b""
            try:
                src = it["abs"]
                if not src or not os.path.isfile(src):
                    raise IOError("源文件缺失")
                name = it["target_name"]
                stem, ext = os.path.splitext(name)
                dst_rel = batch_dir + "/" + name
                dst = os.path.join(LIB_DIR, *dst_rel.split("/"))
                k = 2
                while os.path.exists(dst):
                    cand = "%s (%d)%s" % (stem, k, ext)
                    dst_rel = batch_dir + "/" + cand
                    dst = os.path.join(LIB_DIR, *dst_rel.split("/"))
                    k += 1
                shutil.copy2(src, dst)
                bid = make_id(dst_rel)
                st = os.stat(dst)
                info = parse_book_item(bid, dst, dst_rel, st.st_size, st.st_mtime)
                title = it["title"] or info["title"]
                author = it["author"] or info["author"]
                series = it["series"] or info["series"]
                tags = [str(t).strip() for t in it["tags"] if str(t).strip()][:30]
                meta = {"source": "calibre", "calibre_id": it["calibre_id"],
                        "series_index": it["series_index"], "pubdate": it["pubdate"]}

                has_cover = int(info.get("has_cover") or 0)
                if it["abs_cover"] and os.path.isfile(it["abs_cover"]):
                    cp = it["abs_cover"]
                    try:
                        if os.path.getsize(cp) <= CALIBRE_MAX_COVER_BYTES:
                            with open(cp, "rb") as f:
                                head = f.read(16)
                            cext = _calibre_cover_ext(head)
                            if cext:
                                with open(cp, "rb") as f:
                                    cover_data = f.read(CALIBRE_MAX_COVER_BYTES + 1)
                                if len(cover_data) <= CALIBRE_MAX_COVER_BYTES:
                                    cover_name = bid + "." + cext
                    except OSError:
                        cover_name = ""
                if cover_name:
                    with open(os.path.join(COVERS_DIR, cover_name), "wb") as f:
                        f.write(cover_data)
                    has_cover = 1

                conn = db()
                try:
                    conn.execute(
                        """INSERT INTO books (id, relpath, name, ext, kind, size, mtime, title, author, series,
                           chapters, wc, has_cover, meta, added, missing, fp, description, publisher, language)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?,?,?)""",
                        (bid, dst_rel, os.path.basename(dst_rel), info["ext"], info["kind"], st.st_size,
                         st.st_mtime, title, author, series, info["chapters"], info["wc"], has_cover,
                         json.dumps(meta, ensure_ascii=False), time.time(), info["fp"],
                         it["description"] or info["description"], it["publisher"] or info["publisher"],
                         info["language"]))
                    conn.execute(
                        "INSERT OR IGNORE INTO user_book_state (user_id, book_id, status, fav, tags) VALUES (?,?,?,?,?)",
                        (self.uid, bid, "unread", 0, json.dumps(tags, ensure_ascii=False)))
                    add_oplog(conn, self.uid, "calibre_import", "导入 Calibre：《%s》" % title)
                    conn.commit()
                finally:
                    conn.close()
                records.append({"bid": bid, "relpath": dst_rel, "cover": cover_name, "title": title})
                imported.append({"title": title, "format": it["format"], "size": it["size"]})
            except Exception as e:
                log("calibre import item failed: %s" % e)
                # 失败清理自己刚复制的临时文件与封面，不影响其他书
                if dst_rel:
                    p = os.path.join(LIB_DIR, *dst_rel.split("/"))
                    try:
                        if os.path.isfile(p):
                            os.remove(p)
                    except OSError:
                        pass
                if cover_name:
                    cp = os.path.join(COVERS_DIR, cover_name)
                    try:
                        if os.path.isfile(cp):
                            os.remove(cp)
                    except OSError:
                        pass
                if bid:
                    try:
                        invalidate_cover(bid)
                    except OSError:
                        pass
                errors.append({"title": it["title"], "reason": "单本导入失败，已跳过"})

        if records:
            batches = _calibre_load_batches()
            batches.insert(0, {"token": token, "created": time.time(), "user_id": self.uid,
                               "status": "imported", "batch_dir": batch_dir,
                               "books": [{"bid": r["bid"], "relpath": r["relpath"], "cover": r["cover"]}
                                         for r in records], "count": len(records)})
            _calibre_save_batches(batches)
            for r in records:
                try:
                    FTS.invalidate_book(r["bid"])
                except Exception:
                    pass
        else:
            shutil.rmtree(batch_abs, ignore_errors=True)
        return self.send_json({"ok": True, "token": token if records else None,
                               "imported": imported, "imported_count": len(records),
                               "skipped": skipped, "errors": errors,
                               "message": "导入完成：成功 %d 本，跳过 %d 本，失败 %d 本" % (
                                   len(records), len(skipped), len(errors))})

    def api_calibre_undo(self, body):
        if not self._calibre_admin_guard():
            return
        token = str(body.get("token") or "").strip()
        if not token:
            return self.send_json({"code": "SH-CALIBRE-005", "error": "缺少撤销批次编号"}, 404)
        batches = _calibre_load_batches()
        rec = next((b for b in batches if b.get("token") == token), None)
        if not rec or rec.get("status") != "imported":
            return self.send_json({"code": "SH-CALIBRE-005",
                                   "error": "找不到要撤销的导入批次（可能已撤销或已清理）"}, 404)
        bids = [r["bid"] for r in rec.get("books", [])]
        conn = db()
        try:
            for bid in bids:
                for t in ("bookmarks", "user_book_state", "annotations", "shelf_members",
                          "book_layouts", "book_encoding", "book_rules", "reading_log"):
                    conn.execute("DELETE FROM %s WHERE book_id=?" % t, (bid,))
                conn.execute("DELETE FROM books WHERE id=?", (bid,))
            add_oplog(conn, self.uid, "calibre_undo",
                      "撤销 Calibre 导入批次 %s：%d 本" % (token, len(bids)))
            conn.commit()
        finally:
            conn.close()

        deleted_files = deleted_covers = 0
        for r in rec.get("books", []):
            rel = str(r.get("relpath") or "")
            if rel.startswith(CALIBRE_IMPORT_DIR + "/"):
                p = os.path.join(LIB_DIR, *rel.split("/"))
                try:
                    if os.path.isfile(p):
                        os.remove(p)
                        deleted_files += 1
                except OSError:
                    pass
            cp = str(r.get("cover") or "")
            if cp:
                cfp = os.path.join(COVERS_DIR, cp)
                try:
                    if os.path.isfile(cfp):
                        os.remove(cfp)
                        deleted_covers += 1
                except OSError:
                    pass
        # 清理空目录（只删本批目录与 _Calibre导入 根目录）
        base_abs = os.path.join(LIB_DIR, *CALIBRE_IMPORT_DIR.split("/"))
        batch_abs = os.path.join(LIB_DIR, *rec["batch_dir"].split("/"))
        for d in (batch_abs, base_abs):
            try:
                if os.path.isdir(d) and not os.listdir(d):
                    os.rmdir(d)
            except OSError:
                pass
        for b in batches:
            if b.get("token") == token:
                b["status"] = "undone"
        _calibre_save_batches(batches)
        for bid in bids:
            try:
                FTS.invalidate_book(bid)
            except Exception:
                pass
        return self.send_json({"ok": True, "token": token, "deleted": len(bids),
                               "files": deleted_files, "covers": deleted_covers,
                               "message": "已撤销本批导入：%d 本书及其记录已删除，原有书与源 Calibre 库未受影响" % len(bids)})

    def api_rename_preview(self, body):
        raw_ids = body.get("ids") or []
        ids = [x for x in raw_ids[:300] if isinstance(x, str) and re.fullmatch(r"[0-9a-fA-F]{6,16}", x)] if isinstance(raw_ids, list) else []
        tpl = str(body.get("template") or "{title} - {author}")
        conn = db()
        try:
            books = [get_book(conn, i, self.uid) for i in ids]
        finally:
            conn.close()
        out = []
        for b in books:
            if not b:
                continue
            title = b.get("title") or os.path.splitext(b["name"])[0]
            author = (b.get("author") or "").split("/")[0].strip()
            new = OPS.render_name_template(tpl, title, author, b.get("series") or "", b["ext"])
            d = posixpath.dirname(b["relpath"])
            target_rel = (d + "/" + new) if d else new
            conflict = target_rel != b["relpath"] and os.path.exists(os.path.join(LIB_DIR, *target_rel.split("/")))
            out.append({"id": b["id"], "title": b.get("title") or b["name"], "old": b["name"], "new": new,
                        "old_rel": b["relpath"], "new_rel": target_rel, "conflict": conflict,
                        "changed": target_rel != b["relpath"]})
        return self.send_json({"items": out, "template": tpl})

    def api_rename_apply(self, body):
        tpl = str(body.get("template") or "{title} - {author}")
        raw_ids = body.get("ids") or []
        ids = [x for x in raw_ids[:300] if isinstance(x, str) and re.fullmatch(r"[0-9a-fA-F]{6,16}", x)] if isinstance(raw_ids, list) else []
        if not ids:
            return self.send_json({"error": "请选择要重命名的文件"}, 400)
        conn = db()
        done = 0
        skipped = 0
        errors = []
        try:
            for bid in ids:
                b = get_book(conn, bid, self.uid)
                if not b:
                    continue
                if b["ext"] not in BOOK_EXTS:
                    skipped += 1
                    continue
                title = b.get("title") or os.path.splitext(b["name"])[0]
                author = (b.get("author") or "").split("/")[0].strip()
                new = OPS.render_name_template(tpl, title, author, b.get("series") or "", b["ext"])
                d = posixpath.dirname(b["relpath"])
                target_rel = (d + "/" + new) if d else new
                if target_rel == b["relpath"]:
                    skipped += 1
                    continue
                full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
                target_abs = os.path.join(LIB_DIR, *target_rel.split("/"))
                if os.path.exists(target_abs):
                    skipped += 1
                    continue
                try:
                    os.rename(full, target_abs)
                    conn.execute("UPDATE books SET relpath=?, name=? WHERE id=?", (target_rel, new, bid))
                    invalidate_cover(bid)
                    done += 1
                except Exception as e:
                    errors.append({"id": bid, "error": str(e)[:80]})
            if done:
                add_oplog(conn, self.uid, "rename", "按模板「%s」重命名 %d 个文件" % (tpl, done))
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True, "renamed": done, "skipped": skipped, "errors": errors})

    def api_epub_merge(self, body):
        raw_ids = body.get("ids") or []
        title = str(body.get("title") or "").strip()[:100]
        author = str(body.get("author") or "").strip()[:80]
        ids = [x for x in raw_ids if isinstance(x, str) and re.fullmatch(r"[0-9a-fA-F]{6,16}", x)] if isinstance(raw_ids, list) else []
        if len(ids) < 2:
            return self.send_json({"error": "至少选择 2 本 EPUB 才能合并"}, 400)
        conn = db()
        try:
            books = []
            for i in ids[:50]:
                b = get_book(conn, i, self.uid)
                if not b:
                    return self.send_404("书籍不存在")
                if not FORMATS.is_epub_container(b["ext"]) or b.get("broken"):
                    return self.send_json({"error": "只能合并完整的 EPUB 类文件：%s" % b["name"]}, 400)
                books.append({"id": b["id"], "name": b["name"], "relpath": b["relpath"]})
        finally:
            conn.close()
        title = title or "合并卷"
        outdir = os.path.join(LIB_DIR, "_已合并")
        os.makedirs(outdir, exist_ok=True)
        safe = OPS.safe_filename_part(title) or "合并卷"
        outname = safe + ".epub"
        k = 2
        while os.path.exists(os.path.join(outdir, outname)):
            outname = "%s (%d).epub" % (safe, k)
            k += 1
        outpath = os.path.join(outdir, outname)
        paths = [os.path.join(LIB_DIR, *b["relpath"].split("/")) for b in books]
        try:
            OPS.epub_merge_simple(outpath, paths, title, author)
        except Exception as e:
            return self.send_json({"error": "合并失败：%s" % e}, 500)
        relpath = "_已合并/" + outname
        bid = self._ingest_created_file(outpath, relpath)
        conn = db()
        try:
            add_oplog(conn, self.uid, "epub_merge", "合并 %d 本为《%s》" % (len(books), title))
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True, "book_id": bid, "relpath": relpath, "message": "已合并为 " + relpath})

    def api_epub_split(self, body):
        bid = str(body.get("id") or "")
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            return self.send_404("书籍不存在")
        if not FORMATS.is_epub_container(b["ext"]) or b.get("broken"):
            return self.send_json({"error": "只能拆分完整的 EPUB 类文件"}, 400)
        full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
        try:
            eb = EpubBook(full)
            try:
                n = len(eb.spine_paths)
            finally:
                eb.close()
        except Exception as e:
            return self.send_json({"error": "读取 EPUB 失败：%s" % e}, 500)
        ranges = []
        rs = str(body.get("ranges") or "").strip()
        every = body.get("every")
        try:
            if rs:
                for part in re.split(r"[,，;；]+", rs):
                    part = part.strip()
                    if not part:
                        continue
                    if "-" in part:
                        a, c = part.split("-", 1)
                        a, c = int(a), int(c)
                    else:
                        a = c = int(part)
                    if a < 1 or c > n or a > c:
                        return self.send_json({"error": "范围 %s 超出章节数（共 %d 章）" % (part, n)}, 400)
                    ranges.append((a - 1, c - 1))
            elif every:
                k = max(1, min(n, int(every)))
                for a in range(0, n, k):
                    ranges.append((a, min(n - 1, a + k - 1)))
            else:
                return self.send_json({"error": "请填写拆分范围（如 1-10,11-20）或每卷章数"}, 400)
        except (ValueError, TypeError, OverflowError):
            return self.send_json({"error": "范围格式不对，应类似 1-10,11-20"}, 400)
        if not ranges:
            return self.send_json({"error": "没有有效范围"}, 400)
        outdir = os.path.join(LIB_DIR, "_已拆分")
        os.makedirs(outdir, exist_ok=True)
        base = OPS.safe_filename_part(b.get("title") or os.path.splitext(b["name"])[0]) or "book"
        outnames = []
        for i in range(len(ranges)):
            nm = "%s-卷%d.epub" % (base, i + 1)
            k = 2
            while os.path.exists(os.path.join(outdir, nm)):
                nm = "%s-卷%d (%d).epub" % (base, i + 1, k)
                k += 1
            outnames.append(nm)
        outpaths = [os.path.join(outdir, nm) for nm in outnames]
        try:
            OPS.epub_split(full, ranges, outpaths)
        except Exception as e:
            return self.send_json({"error": "拆分失败：%s" % e}, 500)
        created = []
        for nm, op in zip(outnames, outpaths):
            rel = "_已拆分/" + nm
            nbid = self._ingest_created_file(op, rel)
            created.append({"id": nbid, "name": nm, "relpath": rel})
        conn = db()
        try:
            add_oplog(conn, self.uid, "epub_split", "拆分《%s》为 %d 卷" % (b.get("title") or b["name"], len(created)))
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True, "created": created, "message": "已拆分为 %d 卷" % len(created)})

    def api_epub_check(self, bid):
        b = self._epub_book_guard(bid)
        if not b:
            return
        full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
        return self.send_json(OPS.epub_check(full))

    def api_epub_repair(self, bid):
        b = self._epub_book_guard(bid)
        if not b:
            return
        full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
        try:
            backup_epub(bid, full)
            rep = OPS.epub_repair(full)
        except Exception as e:
            return self.send_json({"error": "修复失败：%s" % e}, 500)
        invalidate_cover(bid)
        nb = refresh_book_row(bid, self.uid)
        conn = db()
        try:
            add_oplog(conn, self.uid, "epub_repair", "修复《%s》：%s" % (b.get("title") or b["name"], "；".join(rep["actions"])))
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": rep["ok"], "actions": rep["actions"], "report": rep["report"], "book": nb,
                               "message": "；".join(rep["actions"])})

    def api_txt_rule_info(self, bid):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            return self.send_404("书籍不存在")
        if b["ext"] != "txt":
            return self.send_json({"error": "只有 TXT 支持自定义分章规则"}, 400)
        full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
        rule = get_book_rule(bid)
        pat = (rule.get("regex") or "").strip() or None
        try:
            text, chapters, enc = txt_analyze(full, pattern=pat)
        except Exception as e:
            return self.send_json({"error": "读取 TXT 失败：%s" % e}, 500)
        return self.send_json({
            "regex": pat or OPS.DEFAULT_TXT_PATTERN, "custom": bool(pat), "presets": all_txt_rule_presets(),
            "encoding": enc, "chars": len(text), "total": len(chapters),
            "preview": [{"i": i, "t": t, "chars": (chapters[i + 1][0] if i + 1 < len(chapters) else len(text)) - pos}
                        for i, (pos, t) in enumerate(chapters[:80])],
        })

    def api_txt_rule_save(self, bid, body):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            return self.send_404("书籍不存在")
        if b["ext"] != "txt":
            return self.send_json({"error": "只有 TXT 支持自定义分章规则"}, 400)
        full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
        regex = str(body.get("regex") or "").strip()
        if len(regex) > _RULE_REGEX_MAX_LEN:
            return self.send_json({"code": "SH-RULE-001", "error": "正则表达式太长（≤%d 字符）" % _RULE_REGEX_MAX_LEN}, 400)
        if regex:
            try:
                validate_rule_regex(regex)
            except ValueError as e:
                return self.send_json({"code": "SH-RULE-001", "error": str(e)}, 400)
        try:
            text, chapters, enc = txt_analyze(full, pattern=regex or None)
        except Exception as e:
            return self.send_json({"error": "读取 TXT 失败：%s" % e}, 500)
        apply = bool(body.get("apply", True))
        if apply:
            set_book_rule(bid, {"regex": regex} if regex else {})
            try:
                refresh_book_row(bid, self.uid)
            except Exception:
                pass
            try:
                FTS.invalidate_book(bid)
            except Exception:
                pass
        return self.send_json({"ok": True, "applied": apply, "total": len(chapters), "encoding": enc, "chars": len(text),
                               "custom": bool(regex), "preview": [{"i": i, "t": t} for i, (_, t) in enumerate(chapters[:80])]})

    def api_txt2epub(self, bid, body):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            return self.send_404("书籍不存在")
        if b["ext"] != "txt":
            return self.send_json({"error": "只有 TXT 可以转成 EPUB"}, 400)
        full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
        rule = get_book_rule(bid)
        pat = (rule.get("regex") or "").strip() or None
        try:
            text, chapters, enc = txt_analyze(full, pattern=pat)
        except Exception as e:
            return self.send_json({"error": "读取 TXT 失败：%s" % e}, 500)
        title = str(body.get("title") or b.get("title") or os.path.splitext(b["name"])[0]).strip()[:100] or "未命名"
        author = str(body.get("author") or b.get("author") or "").strip()[:80]
        outdir = os.path.join(LIB_DIR, CONVERT_DIRNAME)
        os.makedirs(outdir, exist_ok=True)
        safe = OPS.safe_filename_part(title) or "book"
        outname = safe + ".epub"
        k = 2
        while os.path.exists(os.path.join(outdir, outname)):
            outname = "%s (%d).epub" % (safe, k)
            k += 1
        outpath = os.path.join(outdir, outname)
        try:
            OPS.txt_to_epub(text, outpath, title, author, pattern=pat)
        except Exception as e:
            return self.send_json({"error": "转换失败：%s" % e}, 500)
        relpath = CONVERT_DIRNAME + "/" + outname
        nbid = self._ingest_created_file(outpath, relpath)
        conn = db()
        try:
            add_oplog(conn, self.uid, "txt2epub", "TXT 转 EPUB：《%s》" % title)
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True, "book_id": nbid, "relpath": relpath, "message": "已生成 EPUB：" + relpath})

    def api_book_to_epub(self, bid, body):
        """MOBI/AZW3/PRC/AZW 等用星流书阁内置解析器转 EPUB（不调用外部软件）。"""
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            return self.send_404("书籍不存在")
        if b.get("broken"):
            return self.send_json({"error": "这本书的文件不完整或已损坏，无法转换"}, 400)
        ext = b["ext"]
        if FORMATS.is_epub_container(ext):
            return self.send_json({"error": "这本书已经是 EPUB 类文件，无需再转换"}, 400)
        full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
        title = str(body.get("title") or b.get("title") or os.path.splitext(b["name"])[0]).strip()[:100] or "未命名"
        author = str(body.get("author") or b.get("author") or "").strip()[:80]
        outdir = os.path.join(LIB_DIR, CONVERT_DIRNAME)
        os.makedirs(outdir, exist_ok=True)
        safe = OPS.safe_filename_part(title) or "book"
        outname = safe + ".epub"
        k = 2
        while os.path.exists(os.path.join(outdir, outname)):
            outname = "%s (%d).epub" % (safe, k)
            k += 1
        outpath = os.path.join(outdir, outname)
        rule = get_book_rule(bid) if ext == "txt" else {}
        pat = (rule.get("regex") or "").strip() or None
        try:
            used, warns = convert_file_to_epub(full, outpath, ext, title, author, pattern=pat)
        except ValueError as e:
            msg = str(e)
            # 格式本身不支持 / 文件损坏 / DRM / 无文字层，都属于“这本书转不了”，
            # 归到 SH-BOOK-002（不是用户把参数填错了的 SH-VALIDATION）。
            if any(k in msg for k in ("不支持", "无法解析", "损坏", "DRM", "文字层", "引擎缺失", "空白")):
                return self.send_json({"code": "SH-BOOK-002", "message": "转换失败：%s" % msg}, 400)
            return self.send_json({"code": "SH-VALIDATION-003", "message": "转换失败：%s" % msg}, 400)
        except Exception as e:
            return self.send_json({"error": "转换失败：%s" % e}, 500)
        relpath = CONVERT_DIRNAME + "/" + outname
        try:
            nbid = self._ingest_created_file(outpath, relpath)
        except Exception as e:
            return self.send_json({"error": "转换完成但入库失败：%s" % e}, 500)
        conn = db()
        try:
            add_oplog(conn, self.uid, "to_epub", "%s 转 EPUB（内置解析）：《%s》→ %s" % (
                ext.upper(), title, relpath))
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True, "book_id": nbid, "relpath": relpath, "converted_by": used,
                               "warnings": warns,
                               "message": "已生成 EPUB（内置解析）：%s%s" % (
                                   relpath, ("；" + "；".join(warns[:2])) if warns else "")})

    def api_clean_txt(self, bid, body):
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
        finally:
            conn.close()
        if not b:
            return self.send_404("书籍不存在")
        if b["ext"] != "txt":
            return self.send_json({"error": "只有 TXT 支持正文净化"}, 400)
        full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
        with open(full, "rb") as f:
            raw = f.read()
        text, enc = OPS.decode_text(raw)
        apply = bool(body.get("apply"))
        patterns = body.get("patterns") if isinstance(body.get("patterns"), list) else None
        new_text, stats = OPS.clean_txt_text(text, patterns=patterns, remove_dups=bool(body.get("remove_dups", True)))
        stats["applied"] = False
        if apply and stats["after_chars"] != stats["before_chars"]:
            self._backup_txt(bid, full)
            tmp = full + ".shuge_tmp"
            with open(tmp, "wb") as f:
                f.write(OPS.encode_like(new_text, enc))
            os.replace(tmp, full)
            try:
                refresh_book_row(bid, self.uid)
            except Exception:
                pass
            stats["applied"] = True
            conn = db()
            try:
                add_oplog(conn, self.uid, "clean_txt", "净化 TXT《%s》：去广告 %d 行 / 去重 %d 段" % (
                    b.get("title") or b["name"], stats["lines_removed"], stats["dup_removed"]))
                conn.commit()
            finally:
                conn.close()
        return self.send_json({"ok": True, **stats})

    def api_scrape_search(self, bid, qs):
        # 星流书阁已彻底禁用所有联网功能（包括元数据刮削），保留路由仅返回明确错误
        return self.send_json({"error": "星流书阁不联网：已禁用在线查询 / 元数据抓取功能，请手动编辑书籍信息"}, 403)

    def api_scrape_apply(self, bid, body):
        # 同上：不发起任何外部请求，也不接受外部封面 URL
        return self.send_json({"error": "星流书阁不联网：已禁用联网应用元数据功能，请手动编辑书籍信息"}, 403)

    def api_upload(self):
        self.close_connection = True  # 上传连接用完即关，避免未读完的请求体污染 keep-alive
        if not lib_ready():
            return self.send_json({"error": "还没有选择书库，请先完成首次向导"}, 400)
        try:
            ln = int(self.headers.get("Content-Length") or 0)
        except Exception:
            ln = 0
        if ln <= 0 or ln > 600 * 1024 * 1024:
            return self.send_json({"code": "SH-UPLOAD-001", "error": "文件为空或超过 600MB 上限"}, 413)
        raw_name = urllib.parse.unquote(self.headers.get("X-File-Name") or "upload.bin")
        base = OPS.safe_filename_part(os.path.basename(raw_name.replace("\\", "/")), 120)
        ext = book_ext(base)
        if ext not in BOOK_EXTS and not is_archive_name(base):
            return self.send_json({"code": "SH-UPLOAD-003", "error": "不支持的文件类型：." + ext}, 415)
        updir = os.path.join(LIB_DIR, UPLOAD_DIRNAME)
        os.makedirs(updir, exist_ok=True)
        stem, e = os.path.splitext(base)
        name = base
        k = 2
        while os.path.exists(os.path.join(updir, name)):
            name = "%s (%d)%s" % (stem, k, e)
            k += 1
        full = os.path.join(updir, name)
        tmp = full + ".shuge_part"
        first = b""
        try:
            with open(tmp, "wb") as f:
                remain = ln
                while remain > 0:
                    chunk = self.rfile.read(min(1024 * 512, remain))
                    if not chunk:
                        break
                    if len(first) < 512:
                        first += chunk[:512 - len(first)]
                    f.write(chunk)
                    remain -= len(chunk)
        except Exception as e:
            try:
                os.remove(tmp)
            except OSError:
                pass
            return self.send_json({"code": "SH-UPLOAD-004", "error": "上传中断：%s" % e}, 400)
        magic_err = None
        if ext in ("rar", "cbr") and not first.startswith(b"Rar!\x1a\x07"):
            magic_err = "不是有效的 %s 文件" % ext.upper()
        elif ext in ("7z", "cb7") and not first.startswith(b"7z\xbc\xaf\x27\x1c"):
            magic_err = "不是有效的 %s 文件" % ext.upper()
        elif (ext == "gz" or base.lower().endswith((".tgz", ".tar.gz"))) and not first.startswith(b"\x1f\x8b"):
            magic_err = "不是有效的 GZ 压缩包"
        elif ext in ("bz2", "tbz", "tbz2") and not first.startswith(b"BZh"):
            magic_err = "不是有效的 BZ2 压缩包"
        elif ext in ("xz", "txz") and not first.startswith(b"\xfd7zXZ\x00"):
            magic_err = "不是有效的 XZ 压缩包"
        elif ext == "pdf":
            if not first.startswith(b"%PDF"):
                magic_err = "不是有效的 PDF 文件"
            elif not _pdf_looks_valid(tmp):
                magic_err = "PDF 结构不完整（缺少 trailer/startxref/%%EOF），可能已损坏"
        if magic_err is None:
            magic_err = magic_check(ext, first, tmp)
        if magic_err:
            try:
                os.remove(tmp)
            except OSError:
                pass
            return self.send_json({"code": "SH-UPLOAD-006", "error": magic_err}, 400)
        os.replace(tmp, full)
        relpath = UPLOAD_DIRNAME + "/" + name
        bid = self._ingest_created_file(full, relpath)
        conn = db()
        try:
            add_oplog(conn, self.uid, "upload", "上传《%s》（%s）" % (name, ext))
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True, "id": bid, "name": name, "relpath": relpath, "ext": ext})

    def api_local_import(self, body):
        """桌面壳 / 本机拖拽导入：把本机路径的文件复制到书库 _上传 并入库（仅本机来源）。"""
        if not self._client_is_this_machine():
            return self.send_json({"error": "本机导入只允许星流书阁所在的电脑调用"}, 403)
        if not lib_ready():
            return self.send_json({"error": "还没有选择书库"}, 400)
        paths = body.get("paths") if isinstance(body.get("paths"), list) else ([body.get("path")] if body.get("path") else [])
        paths = [str(p).strip().strip('"') for p in paths[:100] if str(p).strip()]
        if not paths:
            return self.send_json({"error": "没有提供文件路径"}, 400)
        updir = os.path.join(LIB_DIR, UPLOAD_DIRNAME)
        os.makedirs(updir, exist_ok=True)
        imported, errors = [], []
        for src in paths:
            try:
                if not os.path.isfile(src):
                    errors.append({"path": src, "error": "文件不存在"})
                    continue
                base = OPS.safe_filename_part(os.path.basename(src), 120)
                ext = book_ext(base)
                if ext not in BOOK_EXTS and not is_archive_name(base):
                    errors.append({"path": src, "error": "不支持的文件类型：." + ext})
                    continue
                if os.path.getsize(src) > 600 * 1024 * 1024:
                    errors.append({"path": src, "error": "文件超过 600MB 上限"})
                    continue
                with open(src, "rb") as f:
                    first = f.read(512)
                if ext in ("rar", "cbr") and not first.startswith(b"Rar!"):
                    errors.append({"path": src, "error": "不是有效的 %s 文件" % ext.upper()}); continue
                if ext == "pdf" and not first.startswith(b"%PDF"):
                    errors.append({"path": src, "error": "不是有效的 PDF 文件"}); continue
                _me = magic_check(ext, first, src)
                if _me:
                    errors.append({"path": src, "error": _me}); continue
                stem, e = os.path.splitext(base)
                name = base; k = 2
                while os.path.exists(os.path.join(updir, name)):
                    name = "%s (%d)%s" % (stem, k, e); k += 1
                dst = os.path.join(updir, name)
                tmp = dst + ".shuge_part"
                shutil.copyfile(src, tmp)
                os.replace(tmp, dst)
                rel = UPLOAD_DIRNAME + "/" + name
                bid = self._ingest_created_file(dst, rel)
                conn = db()
                try:
                    add_oplog(conn, self.uid, "local_import", "本机导入《%s》（%s）" % (name, ext))
                    conn.commit()
                finally:
                    conn.close()
                imported.append({"id": bid, "name": name, "relpath": rel, "ext": ext})
            except Exception as e:
                errors.append({"path": src, "error": str(e)[:120]})
        return self.send_json({"ok": True, "imported": imported, "errors": errors})

    # ---------- 局域网扫码接入（一次性短时 token，不联网） ----------
    def _pair_sweep(self, now=None):
        """清理过期/已用较久的一次性扫码 token（调用方需持有 PAIR_LOCK）。"""
        now = time.time() if now is None else now
        for k in list(PAIR_TOKENS.keys()):
            rec = PAIR_TOKENS.get(k) or {}
            if now > float(rec.get("expires") or 0) + 180:
                PAIR_TOKENS.pop(k, None)
        # 极端情况下限制内存中的 token 数量
        if len(PAIR_TOKENS) > 80:
            for k in sorted(PAIR_TOKENS.keys(), key=lambda x: PAIR_TOKENS[x].get("created", 0))[:len(PAIR_TOKENS) - 80]:
                PAIR_TOKENS.pop(k, None)

    def _ensure_pair_guest(self, conn):
        row = conn.execute("SELECT id, username, role FROM users WHERE username=? AND role='guest' ORDER BY id LIMIT 1",
                           (PAIR_GUEST_NAME,)).fetchone()
        if row:
            return row
        cur = conn.execute("INSERT INTO users (username, password_hash, role, created) VALUES (?,?,?,?)",
                           (PAIR_GUEST_NAME, "", "guest", time.time()))
        conn.commit()
        return {"id": cur.lastrowid, "username": PAIR_GUEST_NAME, "role": "guest"}

    def api_pair_create(self, body):
        """本机管理员生成一次性扫码接入二维码（仅局域网私网地址，5 分钟有效，只能使用一次）。"""
        if not self._client_is_this_machine():
            return self.send_json({"error": "扫码接入二维码只允许在星流书阁所在的这台电脑上生成"}, 403)
        if self.role != "admin":
            return self.send_json({"error": "需要管理员权限"}, 403)
        if not share_mode():
            return self.send_json({"error": "当前未开启局域网共享。请先在 设置 → 局域网共享 开启并重启星流书阁，再来生成二维码。"}, 400)
        try:
            bind_host = str(self.server.server_address[0] or "")
        except Exception:
            bind_host = ""
        if bind_host in ("127.0.0.1", "::1", "localhost"):
            return self.send_json({"error": "当前星流书阁只监听本机地址（127.0.0.1），手机无法访问。请重启星流书阁让局域网监听生效后再生成二维码。"}, 400)
        try:
            port = self.server.server_address[1]
        except Exception:
            port = int(CFG.get("port") or 8765)
        urls = AUTH.lan_urls(port)
        if not urls:
            return self.send_json({"error": "没有检测到局域网 IP。请确认这台电脑已连接 Wi-Fi 或路由器（与手机在同一局域网）后重试。"}, 400)
        want_base = str(body.get("base_url") or "").strip().rstrip("/") + "/" if body.get("base_url") else ""
        if want_base and want_base not in urls:
            return self.send_json({"error": "所选地址不是本机可用的局域网地址"}, 400)
        base_url = want_base or urls[0]
        role = str(body.get("role") or "admin").strip().lower()
        if role not in ("admin", "guest"):
            role = "admin"
        conn = db()
        try:
            if role == "guest":
                u = self._ensure_pair_guest(conn)
            else:
                u = conn.execute("SELECT id, username, role FROM users WHERE id=1").fetchone()
                if not u:
                    return self.send_json({"error": "本机管理员账号尚未初始化，请刷新页面后重试"}, 400)
            uid = int(u["id"]); username = str(u["username"] or ""); urole = str(u["role"] or role)
        finally:
            conn.close()
        token = secrets.token_urlsafe(18)
        url = base_url + "join?t=" + token
        if len(url.encode("utf-8")) > QR.MAX_BYTES:
            return self.send_json({"error": "局域网地址过长，超出离线二维码容量"}, 400)
        try:
            qr_svg = QR.make_svg(url)
        except Exception as e:
            return self.send_json({"error": "二维码生成失败：%s" % str(e)[:100]}, 500)
        now = time.time(); expires = now + PAIR_TTL
        with PAIR_LOCK:
            self._pair_sweep(now)
            PAIR_TOKENS[token] = {"token": token, "role": role, "uid": uid, "username": username, "urole": urole,
                                  "created": now, "expires": expires, "used": False, "used_at": 0,
                                  "revoked": False, "base_url": base_url, "url": url,
                                  "client_ip": self.client_address[0] if self.client_address else ""}
        try:
            log("pair_create role=%s base=%s by=%s" % (role, base_url, self.uid))
        except Exception:
            pass
        return self.send_json({"ok": True, "token": token, "url": url, "base_url": base_url, "role": role,
                               "role_label": ("访客（只读）" if role == "guest" else "我的设备（管理员）"),
                               "target_user": username, "expires_in": PAIR_TTL, "expires_at": expires,
                               "qr_svg": qr_svg, "lan_urls": urls})

    def api_pair_status(self, qs):
        if not self._need_admin():
            return
        token = (qs.get("t", [""])[0] or "").strip()
        with PAIR_LOCK:
            rec = PAIR_TOKENS.get(token)
            if not rec:
                return self.send_json({"ok": True, "state": "missing"})
            now = time.time()
            if rec.get("revoked"):
                return self.send_json({"ok": True, "state": "revoked"})
            if rec.get("used"):
                return self.send_json({"ok": True, "state": "claimed", "claimed_at": rec.get("used_at") or now,
                                       "role": rec.get("role"), "username": rec.get("username")})
            if now > float(rec.get("expires") or 0):
                return self.send_json({"ok": True, "state": "expired"})
            return self.send_json({"ok": True, "state": "pending", "expires_in": max(0, int(rec.get("expires") - now)),
                                   "expires_at": rec.get("expires"), "role": rec.get("role"), "username": rec.get("username")})

    def api_pair_revoke(self, body):
        token = str(body.get("token") or "").strip()
        if not token:
            return self.send_json({"error": "缺少 token"}, 400)
        with PAIR_LOCK:
            rec = PAIR_TOKENS.get(token)
            if rec and not rec.get("used"):
                rec["revoked"] = True
            PAIR_TOKENS.pop(token, None)
        return self.send_json({"ok": True})

    def _join_page_html(self, title, message, ok=False, auto_redirect=False):
        color = "#e5c98d" if ok else "#f0967f"
        meta = '<meta http-equiv="refresh" content="0;url=/">' if auto_redirect else ""
        script = "<script>setTimeout(function(){location.replace('/');},120);</script>" if auto_redirect else ""
        link = '<p><a href="/" style="color:#e5c98d">进入星流书阁</a></p>' if ok else '<p style="color:#8a7a64">请回到星流书阁电脑上重新生成二维码。</p>'
        return ("<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
                "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">" + meta +
                "<title>星流书阁 · 扫码接入</title><style>"
                "html,body{margin:0;height:100%;background:#11100d;color:#ece4d3;font-family:'Microsoft YaHei UI','PingFang SC',sans-serif}"
                ".wrap{min-height:100%;display:flex;align-items:center;justify-content:center;padding:24px;box-sizing:border-box}"
                ".card{width:min(420px,100%);background:#1b1813;border:1px solid rgba(255,244,220,.16);border-radius:16px;padding:28px 24px;text-align:center}"
                ".brand{font-family:'Songti SC',serif;font-size:22px;color:#e5c98d;letter-spacing:4px;margin-bottom:10px}"
                "h1{font-size:20px;margin:10px 0 12px;color:" + color + "}"
                "p{font-size:13.5px;line-height:1.8;color:#a89b84;margin:8px 0}"
                "a{font-size:14px}"
                "</style></head><body><div class=\"wrap\"><div class=\"card\"><div class=\"brand\">星流书阁</div>"
                "<h1>" + htmlmod.escape(title) + "</h1><p>" + htmlmod.escape(message) + "</p>" + link +
                "</div></div>" + script + "</body></html>")

    def _serve_join_page(self, qs):
        """手机扫码打开的页面：校验一次性 token -> 绑定会话 cookie -> 自动进入星流书阁（仅私网局域网）。"""
        token = (qs.get("t", [""])[0] or "").strip()
        if not share_mode():
            return self.send_bytes(self._join_page_html("未开启局域网共享", "当前星流书阁处于本机单机模式，无法扫码接入。请在星流书阁电脑的「设置 → 局域网共享」开启共享并重启星流书阁。").encode("utf-8"),
                                   "text/html; charset=utf-8", 403, cache="no-store")
        if not token:
            return self.send_bytes(self._join_page_html("二维码无效", "缺少接入凭证，请重新扫描星流书阁电脑上显示的二维码。").encode("utf-8"),
                                   "text/html; charset=utf-8", 400, cache="no-store")
        now = time.time()
        rec = None
        with PAIR_LOCK:
            rec = PAIR_TOKENS.get(token)
            if not rec or rec.get("revoked"):
                rec = None
            elif rec.get("used"):
                err = "used"; rec = None
            elif now > float(rec.get("expires") or 0):
                err = "expired"; rec = None
            else:
                rec = dict(rec)
                rec["used"] = True; rec["used_at"] = now
                PAIR_TOKENS[token]["used"] = True; PAIR_TOKENS[token]["used_at"] = now
        if rec is None:
            state = locals().get("err", "invalid")
            if state == "used":
                title, msg = "二维码已使用", "这个二维码已经接入过一台设备，为安全起见只能使用一次。请在星流书阁电脑上重新生成二维码。"
            elif state == "expired":
                title, msg = "二维码已过期", "二维码有效期为 5 分钟，请回到星流书阁电脑上点击刷新后再扫描。"
            else:
                title, msg = "二维码无效", "没有找到对应的接入凭证，请在星流书阁电脑上重新生成二维码。"
            return self.send_bytes(self._join_page_html(title, msg).encode("utf-8"),
                                   "text/html; charset=utf-8", 410 if state in ("used", "expired") else 404, cache="no-store")
        # 确实有 token 才创建会话（单次使用；失败回滚 used 标记）
        try:
            conn = db()
            try:
                if rec.get("role") == "guest":
                    u = self._ensure_pair_guest(conn)
                else:
                    u = conn.execute("SELECT id, username, role FROM users WHERE id=1").fetchone()
                    if not u:
                        raise RuntimeError("默认管理员账号不存在")
                ses = AUTH.create_session(conn, int(u["id"]))
                uname = str(u["username"] or ""); urole = str(u["role"] or "admin")
            finally:
                conn.close()
        except Exception as e:
            with PAIR_LOCK:
                if token in PAIR_TOKENS:
                    PAIR_TOKENS[token]["used"] = False; PAIR_TOKENS[token]["used_at"] = 0
            log("pair_claim failed: %s" % str(e)[:150])
            return self.send_bytes(self._join_page_html("接入失败", "创建本机登录会话失败，请稍后重试或在星流书阁电脑上重新生成二维码。").encode("utf-8"),
                                   "text/html; charset=utf-8", 500, cache="no-store")
        with PAIR_LOCK:
            if token in PAIR_TOKENS:
                PAIR_TOKENS[token]["username"] = uname; PAIR_TOKENS[token]["urole"] = urole
        try:
            log("pair_claim role=%s user=%s ip=%s" % (rec.get("role"), uname, self.client_address[0] if self.client_address else "?"))
        except Exception:
            pass
        cookie = "shuge_sid=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d" % (ses["sid"], AUTH.SESSION_DAYS * 86400)
        page = self._join_page_html("扫码接入成功", "已通过本机局域网安全接入星流书阁（角色：" + ("访客只读" if urole == "guest" else "管理员") + "），正在进入书架…", ok=True, auto_redirect=True)
        return self.send_bytes(page.encode("utf-8"), "text/html; charset=utf-8", 200, cache="no-store",
                               extra_headers={"Set-Cookie": cookie, "Referrer-Policy": "no-referrer"})

    def api_lan_info(self):
        """局域网共享诊断信息（只显示本机地址与状态，不收集/不外传任何数据）。"""
        try:
            port = self.server.server_address[1]
        except Exception:
            port = int(CFG.get("port") or 8765)
        urls = AUTH.lan_urls(port) if share_mode() else []
        cands = AUTH.lan_candidates(port) if share_mode() else []
        bind_host = (self.server.server_address[0] if getattr(self, "server", None) else "127.0.0.1")
        return self.send_json({
            "share_mode": share_mode(), "port": port,
            "bind": bind_host,
            "lan_urls": urls, "lan_candidates": cands,
            "local_url": "http://127.0.0.1:%d/" % port,
            "opds_urls": [u + "opds" for u in urls], "kosync_urls": [u + "kosync" for u in urls],
            "pair_ready": bool(share_mode() and urls and str(bind_host) not in ("127.0.0.1", "::1", "localhost")),
            "pair_ttl": PAIR_TTL,
            "policy": "仅同一 Wi-Fi / 局域网私网来源可访问；公网 IP 一律 403 拒绝；不连互联网、不做端口映射",
            "notice": "首次开启/变更共享设置后需要重启星流书阁才会切换监听地址；本机访问始终免登录。" if share_mode() else "当前为本机单机模式：只监听 127.0.0.1，仅本机可访问，不连互联网。",
            "offline": True,
            "hotspot_hint": "没有路由器时：可在 Windows「移动热点」打开电脑热点让手机连接（优先），或让手机开热点、电脑连接手机热点；都属于同一私网局域网，不经过互联网。",
        })

    def api_export_list(self, qs):
        fmt = (qs.get("fmt", ["md"])[0] or "md").lower()
        conn = db()
        try:
            books = [row_to_book(r) for r in conn.execute(
                BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0 AND b.kind='book'", (self.uid,)).fetchall()]
        finally:
            conn.close()
        if fmt == "md":
            t = "# 星流书阁书单 · %s\n\n共 %d 本\n\n" % (time.strftime("%Y-%m-%d"), len(books))
            for b in sorted(books, key=lambda x: (x.get("title") or x["name"]).lower()):
                st = "已读" if b["status"] == "done" else ("在读 %d%%" % round(b.get("pct") or 0) if b["status"] == "reading" else "未读")
                t += "- 《%s》%s（%s，%s%s）\n" % (
                    b.get("title") or b["name"], (" — " + b["author"]) if b.get("author") else "", b["ext"].upper(), st,
                    ("，#" + " #".join(b.get("tags") or [])) if b.get("tags") else "")
            return self.send_bytes(t.encode("utf-8"), "text/markdown; charset=utf-8",
                                   extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''booklist.md"})
        rows = ["书名,作者,格式,大小(字节),状态,进度%,标签,文件名,相对路径"]
        for b in books:
            vals = [b.get("title") or b["name"], b.get("author") or "", b["ext"], b["size"], b["status"],
                    b.get("pct") or 0, " ".join(b.get("tags") or []), b["name"], b["relpath"]]
            rows.append(",".join('"' + str(v).replace('"', '""') + '"' for v in vals))
        data = ("\ufeff" + "\r\n".join(rows)).encode("utf-8")
        return self.send_bytes(data, "text/csv; charset=utf-8",
                               extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''booklist.csv"})

    def api_batch(self, body):
        ids = body.get("ids") or []
        op = str(body.get("op") or "")
        if not isinstance(ids, list) or not ids or op not in ("status", "fav", "add_tag", "remove_tag", "done"):
            return self.send_json({"error": "参数无效"}, 400)
        clean_ids = [x for x in ids[:500] if isinstance(x, str) and re.fullmatch(r"[0-9a-fA-F]{6,16}", x)]
        if not clean_ids:
            return self.send_json({"error": "参数无效：没有合法的书籍 ID"}, 400)
        conn = db()
        try:
            n = 0
            for bid in clean_ids:
                if not conn.execute("SELECT 1 FROM books WHERE id=? AND COALESCE(missing,0)=0", (bid,)).fetchone():
                    continue
                st = state_get(conn, self.uid, bid)
                if op == "status" and body.get("value") in ("unread", "reading", "done"):
                    state_update(conn, self.uid, bid, status=body["value"])
                elif op == "done":
                    state_update(conn, self.uid, bid, status="done", pct=100.0, last_read=time.time())
                elif op == "fav":
                    state_update(conn, self.uid, bid, fav=1 if body.get("value") else 0)
                elif op in ("add_tag", "remove_tag"):
                    tag = str(body.get("value") or "").strip()[:24]
                    if not tag:
                        continue
                    try:
                        tags = json.loads(st.get("tags") or "[]")
                    except Exception:
                        tags = []
                    if op == "add_tag":
                        if tag not in tags:
                            tags.append(tag)
                    else:
                        tags = [t for t in tags if t != tag]
                    state_update(conn, self.uid, bid, tags=json.dumps(tags[:30], ensure_ascii=False))
                n += 1
            add_oplog(conn, self.uid, "batch", "批量操作 %s（%d 本）" % (op, n))
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True, "updated": n})


# ---------- 备份 / 规则包 / 取证 / 回收站 ----------
    def api_backup_create(self):
        try:
            name, _dst, size = create_full_backup(prefix="shuge-backup", uid=self.uid, note="手动创建")
            return self.send_json({"ok": True, "name": name, "size": size})
        except ValueError as e:
            return self.send_json({"error": "备份失败：%s" % e, "code": "SH-VALIDATION-003"}, 400)
        except Exception as e:
            log("SH-BACKUP-001 backup create failed: %s %s" % (type(e).__name__, SAFE.strip_abs_paths(str(e))))
            return self.send_json({"code": "SH-BACKUP-001", "error": "备份没有创建成功，请检查磁盘空间或目录权限后重试"}, 500)

    def api_backups_list(self):
        out = {"full": [], "db": []}
        try:
            if os.path.isdir(FULL_BACKUP_DIR):
                for f in sorted(os.listdir(FULL_BACKUP_DIR), reverse=True):
                    if f.endswith(".zip"):
                        p = os.path.join(FULL_BACKUP_DIR, f)
                        mt = os.path.getmtime(p)
                        out["full"].append({"name": f, "size": os.path.getsize(p), "mtime": mt,
                                            "mtime_str": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(mt)),
                                            "daily": f.startswith("shuge-daily-")})
            if os.path.isdir(BACKUP_DIR):
                for f in sorted(os.listdir(BACKUP_DIR), reverse=True):
                    if f.startswith("library-") and f.endswith(".db"):
                        p = os.path.join(BACKUP_DIR, f)
                        mt = os.path.getmtime(p)
                        out["db"].append({"name": f, "size": os.path.getsize(p), "mtime": mt,
                                          "mtime_str": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(mt))})
        except Exception:
            pass
        return self.send_json(out)

    def api_backup_validate(self, body):
        name = os.path.basename(str(body.get("name") or ""))
        if not name.endswith(".zip"):
            return self.send_json({"ok": False, "error": "备份名无效"}, 400)
        src = os.path.join(FULL_BACKUP_DIR, name)
        if not os.path.isfile(src):
            return self.send_404("备份不存在")
        res = validate_full_backup(src)
        res["name"] = name
        return self.send_json(res, 200 if res.get("ok") else 400)

    def api_backup_download(self, qs):
        kind = (qs.get("kind", ["full"])[0] or "full").lower()
        name = os.path.basename(qs.get("name", [""])[0] or "")
        if not name:
            return self.send_404()
        base = FULL_BACKUP_DIR if kind == "full" else BACKUP_DIR
        p = os.path.join(base, name)
        if not os.path.isfile(p):
            return self.send_404("备份不存在")
        return self.send_file(p, None, download_name=name)

    def api_backup_restore(self, body):
        name = os.path.basename(str(body.get("name") or ""))
        if not name.endswith(".zip"):
            return self.send_json({"error": "备份名无效"}, 400)
        src = os.path.join(FULL_BACKUP_DIR, name)
        if not os.path.isfile(src):
            return self.send_404("备份不存在")
        if SCAN["running"]:
            return self.send_json({"error": "正在整理书库，请稍后再恢复"}, 400)
        check = validate_full_backup(src)
        if not check.get("ok"):
            return self.send_json({"error": "恢复前校验未通过：" + (check.get("error") or "备份不可用"), "check": check}, 400)
        # 覆盖前先把当前 DB + 封面 + 配置 + 密码字典打成恢复前快照，失败/中断可自动回滚
        snapshot_name = ""
        snapshot_path = ""
        try:
            snapshot_name, snapshot_path, _ = create_full_backup(prefix="pre-restore", uid=self.uid, note="恢复前自动快照")
            _prune_pre_restore_snapshots()
        except Exception as e:
            log("SH-BACKUP-001 pre-restore snapshot failed: %s %s" % (type(e).__name__, SAFE.strip_abs_paths(str(e))))
            return self.send_json({"code": "SH-BACKUP-001", "error": "恢复前自动快照失败，未改动当前书库；请检查磁盘空间后重试"}, 500)
        try:
            # QA 故障注入钩子：置 SHUGE_FAULT_RESTORE_FAIL=1 模拟恢复中途失败，验证自动回滚（不降低生产安全）
            if os.environ.get("SHUGE_FAULT_RESTORE_FAIL") == "1":
                raise RuntimeError("injected restore failure for rollback test")
            backup_db()
            with zipfile.ZipFile(src) as z:
                _swap_db_from_zip(z)
            _fallback_to_delete()
            init_db()
            log("restored backup %s by user %s (snapshot %s)" % (name, self.uid, snapshot_name))
            return self.send_json({"ok": True, "message": "已从备份恢复，请刷新页面", "snapshot": snapshot_name})
        except Exception as e:
            log("SH-BACKUP-002 restore failed, rolling back to snapshot %s: %s %s"
                % (snapshot_name, type(e).__name__, SAFE.strip_abs_paths(str(e))))
            try:
                _restore_snapshot(snapshot_path)
                log("rolled back to pre-restore snapshot %s" % snapshot_name)
            except Exception as re_e:
                log("SH-BACKUP-002 rollback failed: %s %s" % (type(re_e).__name__, SAFE.strip_abs_paths(str(re_e))))
                return self.send_json({"code": "SH-BACKUP-002", "error": "恢复失败，且自动回滚未成功，请查看日志", "snapshot": snapshot_name}, 500)
            return self.send_json({"code": "SH-BACKUP-002", "error": "恢复中途出了问题，已经还原到恢复前的状态", "snapshot": snapshot_name}, 500)

    def api_rules_get(self):
        pd = []
        try:
            if os.path.isfile(PASSWORD_DICT_PATH):
                with open(PASSWORD_DICT_PATH, "r", encoding="utf-8", errors="ignore") as f:
                    pd = [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]
        except Exception:
            pass
        return self.send_json({"presets": all_txt_rule_presets(), "packs": load_rule_packs(), "password_dict": pd})

    def api_rules_import(self, body):
        pack = body.get("pack") if isinstance(body.get("pack"), dict) else body
        if not isinstance(pack, dict):
            return self.send_json({"error": "规则包格式无效"}, 400)
        try:
            name = save_rule_pack(pack)
        except ValueError as e:
            return self.send_json({"code": "SH-RULE-001", "error": str(e)}, 400)
        except Exception as e:
            return self.send_json({"error": str(e)}, 400)
        return self.send_json({"ok": True, "id": name, "packs": load_rule_packs()})

    def api_rules_delete(self, body):
        ok = delete_rule_pack(body.get("id"))
        return self.send_json({"ok": ok, "packs": load_rule_packs()})

    def api_password_dict_save(self, body):
        lines = body.get("lines")
        if isinstance(lines, str):
            lines = lines.splitlines()
        if not isinstance(lines, list):
            return self.send_json({"error": "密码列表格式无效"}, 400)
        save_password_dict([str(x).strip()[:60] for x in lines if str(x).strip()][:500])
        return self.send_json({"ok": True})

    # ---------- 批注导出模板 ----------
    def api_export_templates_get(self):
        return self.send_json({"items": all_export_templates(),
                               "active": str(CFG.get("export_template") or "classic"),
                               "fields": EXPORT_FIELDS})

    def api_export_templates_save(self, body):
        tpl = body.get("template") if isinstance(body.get("template"), dict) else body
        c = clean_export_template(tpl)
        if not c:
            return self.send_json({"error": "模板格式无效"}, 400)
        if c["id"] == "classic":
            c["id"] = "tpl_" + hashlib.md5((c["name"] + c["header_md"] + str(time.time())).encode("utf-8")).hexdigest()[:8]
        user = [x for x in load_user_export_templates() if x.get("id") != c["id"]]
        user.append(c)
        save_user_export_templates(user)
        return self.send_json({"ok": True, "template": c, "items": all_export_templates(),
                               "active": str(CFG.get("export_template") or "classic")})

    def api_export_templates_delete(self, body):
        tid = str(body.get("id") or "").strip()
        if not tid or tid == "classic":
            return self.send_json({"error": "默认模板不能删除"}, 400)
        user = [x for x in load_user_export_templates() if x.get("id") != tid]
        save_user_export_templates(user)
        if CFG.get("export_template") == tid:
            CFG["export_template"] = "classic"
            save_config()
        return self.send_json({"ok": True, "items": all_export_templates(),
                               "active": str(CFG.get("export_template") or "classic")})

    def api_export_templates_active(self, body):
        tid = str(body.get("id") or "classic").strip() or "classic"
        if not any(t["id"] == tid for t in all_export_templates()):
            return self.send_json({"error": "模板不存在"}, 404)
        CFG["export_template"] = tid
        save_config()
        return self.send_json({"ok": True, "active": tid})

    # ---------- 规则包导出（纯 JSON 文件交换，无服务器/账号） ----------
    def api_rules_export(self, qs):
        want = (qs.get("name", [""])[0] or "").strip()
        packs = load_rule_packs()
        if want:
            for p in packs:
                if p.get("_id") == want:
                    out = {k: v for k, v in p.items() if not str(k).startswith("_")}
                    fn = "shuge-pack-%s.json" % re.sub(r"[^A-Za-z0-9_\-]+", "_", want)[:40]
                    data = json.dumps(out, ensure_ascii=False, indent=2).encode("utf-8")
                    return self.send_bytes(data, "application/json; charset=utf-8",
                                           extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''" + urllib.parse.quote(fn)})
            return self.send_404("规则包不存在")
        combined = {"name": "shuge-rule-pack", "version": VERSION,
                    "txt_rules": [], "passwords": [], "export_templates": []}
        for p in packs:
            for r in (p.get("txt_rules") or []):
                if isinstance(r, dict) and r.get("regex"):
                    combined["txt_rules"].append({"name": str(r.get("name") or "")[:40], "regex": str(r.get("regex"))[:500]})
            for pw in (p.get("passwords") or []):
                pw = str(pw).strip()
                if pw and pw not in combined["passwords"]:
                    combined["passwords"].append(pw[:60])
        for pw in load_password_dict():
            if pw not in combined["passwords"]:
                combined["passwords"].append(pw[:60])
        for t in all_export_templates():
            if t["id"] != "classic":
                combined["export_templates"].append(t)
        combined["passwords"] = combined["passwords"][:300]
        combined["txt_rules"] = combined["txt_rules"][:30]
        combined["export_templates"] = combined["export_templates"][:20]
        data = json.dumps(combined, ensure_ascii=False, indent=2).encode("utf-8")
        return self.send_bytes(data, "application/json; charset=utf-8",
                               extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''shuge-rule-pack.json"})

    # ---------- 自动标签规则 ----------
    def api_auto_tag_rules_list(self):
        conn = db()
        try:
            rows = [dict(r) for r in conn.execute(
                "SELECT id, match_type, pattern, tag, created FROM auto_tag_rules WHERE user_id=? ORDER BY id", (self.uid,)).fetchall()]
            n = conn.execute("SELECT COUNT(*) AS c FROM auto_tag_rules WHERE user_id=?", (self.uid,)).fetchone()["c"]
        finally:
            conn.close()
        return self.send_json({"items": rows, "total": n})

    def api_auto_tag_rules_save(self, body):
        typ = str(body.get("match_type") or "format").strip().lower()
        if typ not in ("format", "author"):
            return self.send_json({"error": "规则类型只能是 format 或 author"}, 400)
        pat = str(body.get("pattern") or "").strip()[:200]
        tag = str(body.get("tag") or "").strip()[:30]
        if not pat or not tag:
            return self.send_json({"error": "请填写匹配内容和标签名"}, 400)
        conn = db()
        try:
            rid = body.get("id")
            rid_int = 0
            if rid not in (None, "", 0, "0"):
                rid_int = _safe_int(rid, 0, 1, 9223372036854775807)
                if rid_int <= 0:
                    return self.send_json({"error": "规则 ID 无效"}, 400)
            if rid_int:
                conn.execute("UPDATE auto_tag_rules SET match_type=?, pattern=?, tag=? WHERE id=? AND user_id=?",
                             (typ, pat, tag, rid_int, self.uid))
                rid = rid_int
            else:
                cur = conn.execute("INSERT INTO auto_tag_rules (user_id, match_type, pattern, tag, created) VALUES (?,?,?,?,?)",
                                   (self.uid, typ, pat, tag, time.time()))
                rid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        changed = apply_auto_tag_rules_all(self.uid)
        return self.send_json({"ok": True, "id": rid, "changed": changed})

    def api_auto_tag_rules_delete(self, body):
        rid = _safe_int(body.get("id"), 0, 1, 9223372036854775807)
        if rid <= 0:
            return self.send_json({"error": "规则 ID 无效"}, 400)
        conn = db()
        try:
            conn.execute("DELETE FROM auto_tag_rules WHERE id=? AND user_id=?", (rid, self.uid))
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True})

    def api_auto_tag_rules_apply(self):
        changed = apply_auto_tag_rules_all(self.uid)
        return self.send_json({"ok": True, "changed": changed})

    def api_forensics(self, qs):
        if not lib_ready():
            return self.send_json({"items": [], "total": 0})
        conn = db()
        try:
            rows = conn.execute(BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0 AND b.kind='book' ORDER BY b.added DESC", (self.uid,)).fetchall()
            books = [row_to_book(r) for r in rows]
        finally:
            conn.close()
        out = []
        for b in books:
            if not b.get("broken"):
                continue
            full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
            fr = OPS.forensics(full)
            out.append({"id": b["id"], "name": b["name"], "title": b.get("title") or b["name"], "relpath": b["relpath"], **fr})
        return self.send_json({"items": out, "total": len(out)})

    def api_forensics_export(self, qs):
        fmt = (qs.get("fmt", ["md"])[0] or "md").lower()
        conn = db()
        try:
            rows = conn.execute(BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0 AND b.kind='book'", (self.uid,)).fetchall()
            books = [row_to_book(r) for r in rows if row_to_book(r).get("broken")]
        finally:
            conn.close()
        rows = []
        for b in books:
            full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
            fr = OPS.forensics(full)
            rows.append({"name": b["name"], "size": fr["size"], "entries": fr["entries"], "html_with_data": fr["html_with_data"], "verdict": fr["verdict"]})
        if fmt == "csv":
            lines = ["文件名,大小(字节),可恢复条目,带数据正文文件,判定"]
            for r in rows:
                lines.append(",".join('"' + str(v).replace('"', '""') + '"' for v in (r["name"], r["size"], len(r["entries"]), r["html_with_data"], r["verdict"])))
            data = ("\ufeff" + "\r\n".join(lines)).encode("utf-8")
            return self.send_bytes(data, "text/csv; charset=utf-8", extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''forensics.csv"})
        data = OPS.forensics_markdown(rows).encode("utf-8")
        return self.send_bytes(data, "text/markdown; charset=utf-8", extra_headers={"Content-Disposition": "attachment; filename*=UTF-8''forensics.md"})

    def _quarantine_books(self, conn, bids, reason=""):
        moved = []
        ts = time.strftime("%Y%m%d-%H%M%S")
        for bid in bids:
            row = conn.execute("SELECT id, relpath, name, title FROM books WHERE id=? AND COALESCE(missing,0)=0", (bid,)).fetchone()
            if not row:
                continue
            full = os.path.join(LIB_DIR, *row["relpath"].split("/"))
            if not os.path.isfile(full):
                conn.execute("UPDATE books SET missing=1 WHERE id=?", (bid,))
                continue
            new_rel = QUARANTINE_DIRNAME + "/" + ts + "/" + row["relpath"]
            dst = os.path.join(LIB_DIR, *new_rel.split("/"))
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.move(full, dst)
            except Exception:
                continue
            conn.execute("UPDATE books SET missing=1 WHERE id=?", (bid,))
            conn.execute("INSERT INTO quarantine (book_id, title, orig_relpath, new_relpath, ts, reason) VALUES (?,?,?,?,?,?)",
                         (bid, row["title"] or row["name"], row["relpath"], new_rel, time.time(), str(reason)[:80]))
            moved.append(bid)
            invalidate_cover(bid)
        return moved

    def api_quarantine(self, body):
        raw_ids = body.get("ids") or []
        ids = [x for x in raw_ids[:300] if isinstance(x, str) and re.fullmatch(r"[0-9a-fA-F]{6,16}", x)] if isinstance(raw_ids, list) else []
        if not ids:
            return self.send_json({"error": "请选择要移入回收站的书"}, 400)
        conn = db()
        try:
            moved = self._quarantine_books(conn, ids, str(body.get("reason") or "手动移入回收站"))
            add_oplog(conn, self.uid, "quarantine", "移入回收站 %d 个文件" % len(moved))
            conn.commit()
        finally:
            conn.close()
        for bid in moved:
            try:
                FTS.invalidate_book(bid)
            except Exception:
                pass
        return self.send_json({"ok": True, "moved": len(moved)})

    @staticmethod
    def _quarantine_size(q):
        """回收站条目对应文件的真实大小与是否还在磁盘上。"""
        try:
            p = os.path.join(LIB_DIR, *str(q.get("new_relpath") or "").split("/"))
            if os.path.isfile(p):
                return int(os.path.getsize(p)), True
        except Exception:
            pass
        return 0, False

    def api_quarantine_list(self):
        conn = db()
        try:
            items = [dict(r) for r in conn.execute("SELECT * FROM quarantine ORDER BY ts DESC LIMIT 300").fetchall()]
        finally:
            conn.close()
        for q in items:
            sz, ex = self._quarantine_size(q)
            q["size"] = sz
            q["exists"] = ex
        return self.send_json({"items": items})

    def api_quarantine_reveal(self, body):
        """在文件资源管理器中显示回收站里的文件（仅本机回环可用）。"""
        if share_mode() or not self._client_is_loopback():
            return self.send_json({"error": "局域网共享模式下不支持在服务端本机打开文件夹"}, 403)
        qid = _safe_int(body.get("id"), 0, 0, 9223372036854775807)
        conn = db()
        try:
            r = conn.execute("SELECT * FROM quarantine WHERE id=?", (qid,)).fetchone() if qid > 0 else None
        finally:
            conn.close()
        if not r:
            return self.send_404("回收站条目不存在")
        full = os.path.join(LIB_DIR, *str(r["new_relpath"]).split("/"))
        if not os.path.isfile(full):
            return self.send_json({"error": "回收站里的原文件已不存在（可能被手动删除）"}, 404)
        try:
            if os.name == "nt":
                subprocess.Popen(["explorer", "/select,", os.path.normpath(full)])
            else:
                opener = getattr(os, "startfile", None)
                if opener:
                    opener(os.path.dirname(full))
                else:
                    subprocess.Popen(["xdg-open", os.path.dirname(full)])
            return self.send_json({"ok": True})
        except Exception as e:
            return self.send_json({"ok": False, "error": str(e)}, 500)

    def api_quarantine_purge(self, body):
        """彻底清理回收站（不可恢复；需 confirm=true 二次确认）。默认不会自动清空。"""
        if body.get("confirm") is not True:
            return self.send_json({"error": "彻底清理不可恢复，需要二次确认（confirm=true）"}, 400)
        ids = body.get("ids")
        conn = db()
        deleted_files = 0
        deleted_rows = 0
        deleted_bytes = 0
        failed = []
        try:
            if isinstance(ids, list) and ids:
                rows = conn.execute("SELECT * FROM quarantine WHERE id IN (%s)" % ",".join("?" * len(ids)),
                                    tuple(int(x) for x in ids)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM quarantine").fetchall()
            book_ids = set()
            for r in rows:
                full = os.path.join(LIB_DIR, *str(r["new_relpath"]).split("/"))
                try:
                    if os.path.isfile(full):
                        deleted_bytes += os.path.getsize(full)
                        os.remove(full)
                        deleted_files += 1
                    conn.execute("DELETE FROM quarantine WHERE id=?", (r["id"],))
                    deleted_rows += 1
                    if r["book_id"]:
                        book_ids.add(r["book_id"])
                except Exception as e:
                    failed.append("%s: %s" % (os.path.basename(full), str(e)[:60]))
            for bid in book_ids:
                # 彻底清理后同时移除该书隐藏记录与个人数据（保留给其它回收站条目的除外）
                still = conn.execute("SELECT 1 FROM quarantine WHERE book_id=? LIMIT 1", (bid,)).fetchone()
                if still:
                    continue
                conn.execute("DELETE FROM books WHERE id=? AND COALESCE(missing,0)=1", (bid,))
                conn.execute("DELETE FROM user_book_state WHERE book_id=?", (bid,))
                conn.execute("DELETE FROM annotations WHERE book_id=?", (bid,))
                conn.execute("DELETE FROM bookmarks WHERE book_id=?", (bid,))
            # 清掉空目录（回收站的日期子目录与根目录内空文件夹）
            qroot = os.path.join(LIB_DIR, QUARANTINE_DIRNAME)
            if os.path.isdir(qroot):
                for root, dirs, fs in os.walk(qroot, topdown=False):
                    if root == qroot:
                        continue
                    try:
                        if not os.listdir(root):
                            os.rmdir(root)
                    except OSError:
                        pass
            add_oplog(conn, self.uid, "purge", "彻底清理回收站：删除 %d 个文件（%s），失败 %d 个" % (
                deleted_files, _fmt_size_short(deleted_bytes), len(failed)))
            conn.commit()
        finally:
            conn.close()
        for bid in book_ids:
            try:
                FTS.invalidate_book(bid)
            except Exception:
                pass
        return self.send_json({"ok": True, "deleted_files": deleted_files, "deleted_rows": deleted_rows,
                               "deleted_bytes": deleted_bytes, "failed": failed})

    def api_quarantine_restore(self, body):
        qid_raw = body.get("id")
        ids_raw = body.get("ids")
        qid = None
        if qid_raw not in (None, "", 0, "0"):
            qid = _safe_int(qid_raw, 0, 1, 9223372036854775807)
            if qid <= 0:
                return self.send_json({"error": "回收站条目 ID 无效"}, 400)
        ids = None
        if ids_raw is not None:
            if not isinstance(ids_raw, list) or not ids_raw:
                return self.send_json({"error": "回收站条目 ID 列表无效"}, 400)
            ids = [_safe_int(x, 0, 1, 9223372036854775807) for x in ids_raw[:500]]
            ids = [x for x in ids if x > 0]
            if not ids:
                return self.send_json({"error": "没有合法的回收站条目 ID"}, 400)
        conn = db()
        restored = 0
        try:
            if qid:
                rows = conn.execute("SELECT * FROM quarantine WHERE id=?", (qid,)).fetchall()
            elif ids:
                rows = conn.execute("SELECT * FROM quarantine WHERE id IN (%s)" % ",".join("?" * len(ids)), tuple(ids)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM quarantine").fetchall()
            for r in rows:
                src = os.path.join(LIB_DIR, *r["new_relpath"].split("/"))
                dst = os.path.join(LIB_DIR, *r["orig_relpath"].split("/"))
                if not os.path.isfile(src):
                    conn.execute("DELETE FROM quarantine WHERE id=?", (r["id"],))
                    continue
                if os.path.exists(dst):
                    stem, ext = os.path.splitext(dst)
                    k = 2
                    while os.path.exists(dst):
                        dst = "%s (%d)%s" % (stem, k, ext)
                        k += 1
                try:
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.move(src, dst)
                except Exception:
                    continue
                rel_new = os.path.relpath(dst, LIB_DIR).replace("\\", "/")
                conn.execute("UPDATE books SET missing=0, relpath=?, name=? WHERE id=?",
                             (rel_new, os.path.basename(dst), r["book_id"]))
                conn.execute("DELETE FROM quarantine WHERE id=?", (r["id"],))
                restored += 1
            add_oplog(conn, self.uid, "restore", "从回收站恢复 %d 个文件" % restored)
            conn.commit()
        finally:
            conn.close()
        if restored:
            start_scan_async(False)
        return self.send_json({"ok": True, "restored": restored})

    def api_dupes_merge(self, body):
        keep = str(body.get("keep_id") or "")
        remove = body.get("remove_ids") or []
        if not keep or not isinstance(remove, list) or not remove:
            return self.send_json({"error": "缺少要保留/清理的书"}, 400)
        remove = [str(x) for x in remove if str(x) != keep][:300]
        conn = db()
        try:
            keep_b = get_book(conn, keep, self.uid)
            if not keep_b or keep_b.get("missing"):
                return self.send_json({"error": "要保留的书不存在（可能已被清理，请刷新后再试）"}, 400)
            valid = []
            for rid in remove:
                rb = get_book(conn, rid, self.uid)
                if rb and not rb.get("missing"):
                    valid.append(rb)
            if not valid:
                return self.send_json({"error": "要清理的书不存在（可能已被清理，请刷新后再试）"}, 400)
            remove = [rb["id"] for rb in valid]
            ks = conn.execute("SELECT * FROM user_book_state WHERE user_id=? AND book_id=?", (self.uid, keep)).fetchone()
            k_status = ((ks["status"] if ks else keep_b.get("status")) or "unread")
            k_fav = int((ks["fav"] if ks else keep_b.get("fav")) or 0)
            k_pct = float((ks["pct"] if ks else keep_b.get("pct")) or 0)
            k_cur = int((ks["cur"] if ks else keep_b.get("cur")) or 0)
            k_last = float((ks["last_read"] if ks else keep_b.get("last_read")) or 0)
            try:
                k_tags = json.loads(((ks["tags"] if ks else None) or "[]"))
            except Exception:
                k_tags = []
            if not isinstance(k_tags, list):
                k_tags = []
            tags_added = moved_ann = moved_bm = 0
            for rb in valid:
                rid = rb["id"]
                rs = conn.execute("SELECT * FROM user_book_state WHERE user_id=? AND book_id=?", (self.uid, rid)).fetchone()
                if rs:
                    try:
                        rtags = json.loads(rs["tags"] or "[]")
                    except Exception:
                        rtags = []
                    for t in (rtags if isinstance(rtags, list) else []):
                        if t and t not in k_tags:
                            k_tags.append(t)
                            tags_added += 1
                    rpct = float(rs["pct"] or 0)
                    rst = rs["status"] or "unread"
                    if k_status == "unread" and (rst in ("reading", "done") or rpct > 0):
                        k_status = rst
                        k_pct = rpct
                        k_cur = int(rs["cur"] or 0)
                        k_last = max(k_last, float(rs["last_read"] or 0))
                    elif k_status != "done" and rst == "done":
                        k_status = "done"
                        k_pct = max(k_pct, rpct)
                    else:
                        if rpct > k_pct:
                            k_pct = rpct
                            k_cur = int(rs["cur"] or 0)
                        if rst == "reading" and k_status == "unread":
                            k_status = "reading"
                    if int(rs["fav"] or 0):
                        k_fav = 1
                cur = conn.execute("UPDATE annotations SET book_id=? WHERE user_id=? AND book_id=?", (keep, self.uid, rid))
                moved_ann += cur.rowcount or 0
                cur = conn.execute("UPDATE bookmarks SET book_id=? WHERE user_id=? AND book_id=?", (keep, self.uid, rid))
                moved_bm += cur.rowcount or 0
                conn.execute("DELETE FROM user_book_state WHERE user_id=? AND book_id=?", (self.uid, rid))
            conn.execute(
                "INSERT INTO user_book_state (user_id, book_id, status, fav, tags, cur, pct, last_read) VALUES (?,?,?,?,?,?,?,?) "
                "ON CONFLICT(user_id, book_id) DO UPDATE SET status=excluded.status, fav=excluded.fav, tags=excluded.tags, "
                "cur=excluded.cur, pct=excluded.pct, last_read=excluded.last_read",
                (self.uid, keep, k_status, k_fav, json.dumps(k_tags, ensure_ascii=False), k_cur, k_pct, k_last))
            moved = self._quarantine_books(conn, remove, "重复合并：保留 %s" % keep)
            add_oplog(conn, self.uid, "dupe_merge",
                      "重复合并：保留《%s》，清理 %d 本；合并标签 %d 个、批注 %d 条、书签 %d 个" % (
                          keep_b.get("title") or keep_b.get("name") or keep, len(moved), tags_added, moved_ann, moved_bm))
            conn.commit()
        finally:
            conn.close()
        for bid in moved:
            try:
                FTS.invalidate_book(bid)
            except Exception:
                pass
        return self.send_json({"ok": True, "moved": len(moved), "tags_added": tags_added,
                               "annotations_moved": moved_ann, "bookmarks_moved": moved_bm})

    def api_dupes_ignore(self, body):
        ids = body.get("ids") or []
        if not isinstance(ids, list) or len(ids) < 2:
            return self.send_json({"error": "缺少重复组的书籍"}, 400)
        ids = [str(x) for x in ids][:200]
        sig = dupe_sig(ids)
        conn = db()
        try:
            titles = []
            for bid in ids:
                r = conn.execute("SELECT COALESCE(NULLIF(title,''), name, '') AS t FROM books WHERE id=?", (bid,)).fetchone()
                if r and r["t"]:
                    titles.append(r["t"])
            label = " / ".join(titles)[:500]
            conn.execute("INSERT OR REPLACE INTO dupe_ignore (sig, ids, titles, created) VALUES (?,?,?,?)",
                         (sig, json.dumps(ids, ensure_ascii=False), label, time.time()))
            add_oplog(conn, self.uid, "dupe_ignore", "忽略疑似重复组：" + label[:80])
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True, "sig": sig})

    def api_dupes_unignore(self, body):
        sig = str(body.get("sig") or "").strip()
        if not sig:
            return self.send_json({"error": "缺少要恢复的组标记"}, 400)
        conn = db()
        try:
            conn.execute("DELETE FROM dupe_ignore WHERE sig=?", (sig,))
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True})

    # ---------- 账号 / 共享模式 ----------
    def handle_auth_post(self, path):
        if not self._origin_ok():
            return self.send_json({"code": "SH-ORIGIN-001", "error": "出于安全考虑，这个来源的请求被拦下了"}, 403)
        sfs = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sfs and sfs not in ("same-origin", "none"):
            return self.send_json({"code": "SH-ORIGIN-002", "error": "请求来源不是星流书阁页面，已被拦截"}, 403)
        ct = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ct != "application/json":
            return self.send_json({"error": "Content-Type 必须是 application/json"}, 415)
        body = self.read_json()
        if self._check_body_error():
            return
        if path == "/api/logout":
            cookies = AUTH.parse_cookies(self.headers.get("Cookie"))
            conn = db()
            try:
                AUTH.delete_session(conn, cookies.get("shuge_sid"))
            finally:
                conn.close()
            return self.send_bytes(json.dumps({"ok": True}).encode("utf-8"), "application/json; charset=utf-8",
                                   extra_headers={"Set-Cookie": "shuge_sid=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"})
        if not share_mode():
            return self.send_json({"ok": True, "auth": {"share_mode": False, "need_login": False,
                                                        "user": {"id": 1, "username": "本机", "role": "admin"}, "csrf": CSRF_LOCAL}})
        ip = self.client_address[0]
        if path == "/api/first_run":
            username = str(body.get("username") or "").strip()[:32] or "admin"
            password = str(body.get("password") or "")
            if len(password) > 256:
                return self.send_json({"error": "密码过长（最多 256 位）"}, 400)
            with FIRST_RUN_LOCK:
                conn = db()
                try:
                    if AUTH.count_users(conn) > 0:
                        return self.send_json({"error": "管理员已存在，请直接登录"}, 400)
                    try:
                        uid = AUTH.create_user(conn, username, password, "admin")
                    except ValueError as e:
                        return self.send_json({"error": str(e)}, 400)
                    ses = AUTH.create_session(conn, uid)
                finally:
                    conn.close()
            cookie = "shuge_sid=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d" % (ses["sid"], AUTH.SESSION_DAYS * 86400)
            payload = json.dumps({"ok": True, "user": {"id": uid, "username": username, "role": "admin"}, "csrf": ses["csrf"]}, ensure_ascii=False).encode("utf-8")
            return self.send_bytes(payload, "application/json; charset=utf-8", extra_headers={"Set-Cookie": cookie})
        username = str(body.get("username") or "").strip()[:128]
        password = str(body.get("password") or "")
        if len(password) > 512:
            return self.send_json({"error": "用户名或密码错误"}, 401)
        key = ip + "|" + username.lower()
        locked = AUTH.login_locked(key)
        if locked:
            return self.send_json({"error": "尝试次数过多，请 %d 秒后再试" % locked}, 429)
        conn = db()
        try:
            u = AUTH.get_user_by_name(conn, username)
            ok = bool(u and u["password_hash"] and AUTH.verify_password(password, u["password_hash"]))
            if not ok:
                AUTH.login_fail(key)
                return self.send_json({"error": "用户名或密码错误"}, 401)
            AUTH.login_ok(key)
            ses = AUTH.create_session(conn, u["id"])
        finally:
            conn.close()
        cookie = "shuge_sid=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d" % (ses["sid"], AUTH.SESSION_DAYS * 86400)
        payload = json.dumps({"ok": True, "user": {"id": u["id"], "username": u["username"], "role": u["role"]}, "csrf": ses["csrf"]}, ensure_ascii=False).encode("utf-8")
        return self.send_bytes(payload, "application/json; charset=utf-8", extra_headers={"Set-Cookie": cookie})

    def api_share_mode(self, body):
        if not self._need_admin():
            return
        enable = bool(body.get("enable"))
        if enable:
            username = str(body.get("username") or "").strip()[:32]
            password = str(body.get("password") or "")
            conn = db()
            try:
                u1 = conn.execute("SELECT * FROM users WHERE id=1").fetchone()
                if not u1 or not u1["password_hash"]:
                    if not username or len(password) < 4:
                        return self.send_json({"error": "开启局域网共享前，请先设置管理员用户名（≤32字）和密码（至少 4 位）"}, 400)
                    other = conn.execute("SELECT id FROM users WHERE username=? AND id!=1", (username,)).fetchone()
                    if other:
                        return self.send_json({"error": "用户名已被占用，请换一个"}, 400)
                    conn.execute("UPDATE users SET username=?, password_hash=?, role='admin' WHERE id=1",
                                 (username, AUTH.hash_password(password)))
                    conn.commit()
            finally:
                conn.close()
            CFG["share_mode"] = True
            save_config()
            log("share_mode enabled by user %s" % self.uid)
            return self.send_json({"ok": True, "share_mode": True, "restart_required": True,
                                   "lan_urls": AUTH.lan_urls(int(CFG.get("port") or 8765)),
                                   "message": "已开启局域网共享（仅限同一 Wi-Fi / 局域网内的设备访问，公网 IP 一律拒绝，不连互联网）：请关闭黑色窗口并重新双击「启动星流书阁.bat」，之后用刚才的管理员账号登录，同一 Wi-Fi 下的手机/电脑即可访问。"})
        CFG["share_mode"] = False
        save_config()
        log("share_mode disabled by user %s" % self.uid)
        return self.send_json({"ok": True, "share_mode": False, "restart_required": True,
                               "message": "已关闭局域网共享，重启星流书阁后恢复本机免登录。"})

    def api_config_set(self, body):
        if "fulltext" in body:
            CFG["fulltext"] = bool(body["fulltext"])
        if "auto_backup_daily" in body:
            CFG["auto_backup_daily"] = bool(body["auto_backup_daily"])
        save_config()
        return self.send_json({"ok": True, "fulltext": bool(CFG.get("fulltext", True)),
                               "auto_backup_daily": bool(CFG.get("auto_backup_daily", False))})

    def api_users_list(self):
        conn = db()
        try:
            users = [{"id": r["id"], "username": r["username"], "role": r["role"], "created": r["created"],
                      "has_password": bool(r["password_hash"])} for r in conn.execute("SELECT * FROM users ORDER BY id").fetchall()]
        finally:
            conn.close()
        return self.send_json({"users": users, "share_mode": share_mode(),
                               "lan_urls": AUTH.lan_urls(int(CFG.get("port") or 8765))})

    def api_user_create(self, body):
        conn = db()
        try:
            try:
                uid = AUTH.create_user(conn, body.get("username"), body.get("password"), body.get("role") or "user")
            except ValueError as e:
                return self.send_json({"error": str(e)}, 400)
        finally:
            conn.close()
        return self.send_json({"ok": True, "id": uid})

    def api_user_update(self, body):
        uid = _safe_int(body.get("id"), 0, 1, 9223372036854775807)
        if uid <= 0:
            return self.send_json({"error": "用户 ID 无效"}, 400)
        conn = db()
        try:
            if body.get("password"):
                try:
                    AUTH.set_user_password(conn, uid, body.get("password"))
                except ValueError as e:
                    return self.send_json({"error": str(e)}, 400)
            if body.get("role"):
                try:
                    AUTH.set_user_role(conn, uid, body.get("role"))
                except ValueError as e:
                    return self.send_json({"error": str(e)}, 400)
        finally:
            conn.close()
        return self.send_json({"ok": True})

    def api_user_delete(self, body):
        uid = _safe_int(body.get("id"), 0, 1, 9223372036854775807)
        if uid <= 0:
            return self.send_json({"error": "用户 ID 无效"}, 400)
        conn = db()
        try:
            try:
                AUTH.delete_user(conn, uid)
            except ValueError as e:
                return self.send_json({"error": str(e)}, 400)
        finally:
            conn.close()
        return self.send_json({"ok": True})

    def api_change_password(self, body):
        if not share_mode():
            return self.send_json({"error": "本机单机模式不需要密码"}, 400)
        old = str(body.get("old") or "")
        new = str(body.get("new") or "")
        conn = db()
        try:
            u = conn.execute("SELECT * FROM users WHERE id=?", (self.uid,)).fetchone()
            if not u or not AUTH.verify_password(old, u["password_hash"]):
                return self.send_json({"error": "原密码不正确"}, 400)
            try:
                AUTH.set_user_password(conn, self.uid, new)
            except ValueError as e:
                return self.send_json({"error": str(e)}, 400)
        finally:
            conn.close()
        return self.send_json({"ok": True, "message": "密码已修改"})

    # ---------- 只读分享链接 ----------
    def api_share_create(self, body):
        bid = str(body.get("book_id") or "")
        conn = db()
        try:
            b = get_book(conn, bid, self.uid)
            if not b:
                return self.send_404("书籍不存在")
            if b["ext"] not in BOOK_EXTS or b.get("broken"):
                return self.send_json({"error": "这种格式暂不支持生成分享链接"}, 400)
            try:
                days = int(body.get("days") or 7)
            except Exception:
                days = 7
            days = max(0, min(365, days))
            token = AUTH.create_share(conn, bid, self.uid, days)
            host = self.headers.get("Host") or ("127.0.0.1:%d" % self.server.server_address[1])
            url = "http://%s/share/%s" % (host, token)
            btitle = b.get("title") or b["name"]
        finally:
            conn.close()
        add_oplog_conn = db()
        try:
            add_oplog(add_oplog_conn, self.uid, "share", "为《%s》创建只读分享链接（%d 天）" % (btitle, days))
            add_oplog_conn.commit()
        finally:
            add_oplog_conn.close()
        return self.send_json({"ok": True, "token": token, "url": url, "days": days})

    def api_share_list(self):
        conn = db()
        try:
            rows = [dict(r) for r in conn.execute(
                "SELECT l.token, l.book_id, l.created, l.expires, l.revoked, b.title, b.name "
                "FROM share_links l LEFT JOIN books b ON b.id=l.book_id WHERE l.user_id=? ORDER BY l.created DESC", (self.uid,)).fetchall()]
        finally:
            conn.close()
        return self.send_json({"items": rows})

    def api_share_revoke(self, body):
        conn = db()
        try:
            conn.execute("UPDATE share_links SET revoked=1 WHERE token=? AND user_id=?", (str(body.get("token") or ""), self.uid))
            conn.commit()
        finally:
            conn.close()
        return self.send_json({"ok": True})

    def _serve_share_page(self, path):
        m = re.match(r"^/share/([A-Za-z0-9_\-]+)/?$", path)
        token = m.group(1) if m else ""
        conn = db()
        try:
            sh = AUTH.get_share(conn, token) if token else None
        finally:
            conn.close()
        if not sh:
            return self.send_bytes("<h3>分享链接已失效或不存在</h3>".encode("utf-8"), "text/html; charset=utf-8", code=404)
        with open(os.path.join(WEB_DIR, "share.html"), "rb") as f:
            return self.send_bytes(f.read(), "text/html; charset=utf-8")

    def api_share_public(self, token, action, idx, qs):
        conn = db()
        try:
            sh = AUTH.get_share(conn, token)
            if not sh:
                return self.send_404("分享链接已失效")
            b = get_book(conn, sh["book_id"], sh["user_id"])
        finally:
            conn.close()
        if not b:
            return self.send_404("书籍不存在")
        full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
        if action == "info":
            info = {k: b.get(k) for k in ("id", "title", "author", "ext", "series", "description", "chapters", "has_cover")}
            return self.send_json({"book": info, "total": b.get("chapters") or 0})
        if action == "cover":
            return self.api_book_cover(b["id"])
        if action == "raw":
            ct = {"pdf": "application/pdf", "epub": "application/epub+zip", "txt": "text/plain; charset=utf-8",
                  "cbz": "application/vnd.comicbook+zip", "cbc": "application/vnd.comicbook+zip",
            "cbr": "application/vnd.comicbook-rar"}.get(b["ext"]) \
                or mimetypes.guess_type(full)[0] or "application/octet-stream"
            return self.send_file(full, ct, download_name=(b.get("title") or b["name"]))
        if action == "toc":
            if FORMATS.is_epub_container(b["ext"]):
                try:
                    eb = EpubBook(full)
                    try:
                        chs = eb.chapters()
                    finally:
                        eb.close()
                    for c in chs:
                        if isinstance(c, dict) and c.get("t"):
                            c["t"], _m = self._purify_text_safe(sh["user_id"], b["id"], None, c["t"], target="toc")
                    return self.send_json({"kind": "epub", "total": len(chs), "chapters": chs})
                except Exception as e:
                    return self.send_json({"kind": "error", "error": str(e), "total": 0, "chapters": []})
            if b["ext"] in TEXT_READ_EXTS:
                try:
                    item = txt_get(b["id"], full)
                    chs = []
                    for i, (_, t) in enumerate(item["chapters"]):
                        pt, _m = self._purify_text_safe(sh["user_id"], b["id"], None, t[:60], target="toc")
                        chs.append({"i": i, "t": pt})
                    return self.send_json({"kind": "txt", "total": len(chs), "chapters": chs})
                except Exception as e:
                    return self.send_json({"kind": "ext", "total": 0, "chapters": [], "message": str(e)[:400]})
            if b["ext"] in COMIC_EXTS:
                try:
                    imgs, ci = _comic_list(full, b["ext"])
                    labels = _comic_toc_labels(imgs, ci)
                    chs = [{"i": i, "t": labels[i]} for i in range(len(imgs))]
                    return self.send_json({"kind": "cbz", "total": len(chs), "chapters": chs})
                except Exception as e:
                    return self.send_json({"kind": "ext", "total": 0, "chapters": [], "message": str(e)[:400]})
            if b["ext"] == "pdf":
                return self.send_json({"kind": "pdf", "total": 1, "chapters": [{"i": 0, "t": "PDF 文档"}]})
            return self.send_json({"kind": "ext", "total": 0, "chapters": [], "message": "这种格式暂不支持网页直接阅读"})
        if action.startswith("content/"):
            i = int(idx or 0)
            if FORMATS.is_epub_container(b["ext"]):
                try:
                    eb = EpubBook(full)
                    try:
                        html_out = eb.chapter_html(i, b["id"])
                        css_out = eb.chapter_css(i, b["id"])
                    finally:
                        eb.close()
                    html_out = html_out.replace("/api/book/%s/" % b["id"], "/api/share/%s/" % token)
                    if css_out:
                        css_out = css_out.replace("/api/book/%s/" % b["id"], "/api/share/%s/" % token)
                        # 分享阅读页正文容器为 #wrap；将主阅读器作用域改写过去
                        css_out = css_out.replace("#r-content", "#wrap")
                    html_out, fmeta = self._purify_html_safe(sh["user_id"], b["id"], None, html_out, target="body")
                    resp = {"i": i, "html": html_out, "filter": fmeta}
                    if css_out:
                        resp["css"] = css_out
                    return self.send_json(resp)
                except Exception as e:
                    return self.send_json({"i": i, "html": "<p>加载失败：%s</p>" % htmlmod.escape(str(e))})
            if b["ext"] in TEXT_READ_EXTS:
                try:
                    item = txt_get(b["id"], full)
                    chs = item["chapters"]
                    if i < 0 or i >= len(chs):
                        return self.send_json({"error": "章节越界"}, 400)
                    start = chs[i][0]
                    end = chs[i + 1][0] if i + 1 < len(chs) else len(item["text"])
                    raw_seg = item["text"][start:end]
                    seg, fmeta = self._purify_text_safe(sh["user_id"], b["id"], None, raw_seg, target="body")
                    return self.send_json({"i": i, "text": seg, "filter": fmeta})
                except Exception as e:
                    return self.send_json({"i": i, "text": "加载失败：%s" % e})
            if b["ext"] in COMIC_EXTS:
                try:
                    data, ct = _comic_page(full, b["ext"], i)
                    return self.send_bytes(data, ct, cache="max-age=86400")
                except Exception as e:
                    return self.send_json({"error": "加载失败：%s" % str(e)[:160]}, 500)
            return self.send_404("不支持的格式")
        if action == "asset":
            if not FORMATS.is_epub_container(b["ext"]):
                return self.send_404()
            try:
                eb = EpubBook(full)
                try:
                    data, mt = eb.asset(qs.get("p", [""])[0])
                finally:
                    eb.close()
                if data is None:
                    return self.send_404()
                return self.send_bytes(data, mt, cache="max-age=86400")
            except Exception:
                return self.send_404()
        return self.send_404()

    # ---------- OPDS ----------
    def handle_opds(self, path, qs):
        if share_mode():
            ok = False
            auth = self.headers.get("Authorization") or ""
            if auth.lower().startswith("basic "):
                try:
                    raw = base64.b64decode(auth.split(" ", 1)[1]).decode("utf-8", "ignore")
                    un, pw = raw.split(":", 1)
                    conn = db()
                    try:
                        u = AUTH.get_user_by_name(conn, un)
                        ok = bool(u and u["password_hash"] and AUTH.verify_password(pw, u["password_hash"]))
                    finally:
                        conn.close()
                except Exception:
                    ok = False
            if not ok:
                return self.send_bytes(b"Authentication required", "text/plain", code=401,
                                       extra_headers={"WWW-Authenticate": 'Basic realm="Xingliu Shuge"'})
        host = self.headers.get("Host") or ("127.0.0.1:%d" % self.server.server_address[1])
        base = "http://" + host
        uid = self.uid or 1
        if path in ("/opds", "/opds/"):
            return self.send_bytes(EXT.opds_root(base), EXT.OPDS_NAV)
        if path == "/opds/opensearch.xml":
            return self.send_bytes(EXT.opds_search_desc(base), "application/opensearchdescription+xml; charset=utf-8")
        conn = db()
        try:
            rows = conn.execute(BOOK_SELECT + "WHERE COALESCE(b.missing,0)=0 AND b.kind='book' ORDER BY b.added DESC", (uid,)).fetchall()
            books = [row_to_book(r) for r in rows]
        finally:
            conn.close()
        if path == "/opds/all":
            return self.send_bytes(EXT.opds_books(base, "全部书籍", books[:500], "/opds/all", "/opds"), EXT.OPDS_ACQ)
        if path == "/opds/recent":
            return self.send_bytes(EXT.opds_books(base, "最近添加", books[:60], "/opds/recent", "/opds"), EXT.OPDS_ACQ)
        if path == "/opds/authors":
            groups = {}
            for b in books:
                a = (b.get("author") or "").strip()
                if a:
                    groups[a] = groups.get(a, 0) + 1
            gl = [{"name": k, "count": v} for k, v in sorted(groups.items(), key=lambda x: (-x[1], x[0]))][:500]
            return self.send_bytes(EXT.opds_facets(base, "按作者浏览", gl, "author", "/opds/authors"), EXT.OPDS_NAV)
        if path == "/opds/series":
            groups = {}
            for b in books:
                sm = (b.get("series") or "").strip()
                if sm:
                    groups[sm] = groups.get(sm, 0) + 1
            gl = [{"name": k, "count": v} for k, v in sorted(groups.items(), key=lambda x: (-x[1], x[0]))][:500]
            return self.send_bytes(EXT.opds_facets(base, "按系列浏览", gl, "series", "/opds/series"), EXT.OPDS_NAV)
        if path in ("/opds/author", "/opds/series"):
            key = "author" if path.endswith("author") else "series"
            name = (qs.get("name", [""])[0] or "").strip()
            sel = [b for b in books if (b.get(key) or "").strip() == name]
            title = ("作者：" if key == "author" else "系列：") + name
            selfp = path + "?name=" + urllib.parse.quote(name)
            up = "/opds/" + ("authors" if key == "author" else "series")
            return self.send_bytes(EXT.opds_books(base, title, sel[:300], selfp, up), EXT.OPDS_ACQ)
        if path == "/opds/search":
            q = (qs.get("q", [""])[0] or "").strip().lower()
            sel = [b for b in books if q and q in ((b.get("title") or "") + " " + (b.get("author") or "") + " " + b["name"]).lower()]
            return self.send_bytes(EXT.opds_books(base, "搜索：" + q, sel[:300], "/opds/search?q=" + urllib.parse.quote(q), "/opds"), EXT.OPDS_ACQ)
        m = re.match(r"^/opds/download/([0-9a-f]{6,16})$", path)
        if m:
            conn = db()
            try:
                b = get_book(conn, m.group(1), uid)
            finally:
                conn.close()
            if not b:
                return self.send_404()
            full = os.path.join(LIB_DIR, *b["relpath"].split("/"))
            ct = EXT.MEDIA.get(b["ext"], "application/octet-stream")
            return self.send_file(full, ct, download_name=(b.get("title") or b["name"]) + "." + b["ext"])
        m = re.match(r"^/opds/cover/([0-9a-f]{6,16})$", path)
        if m:
            return self.api_book_cover(m.group(1))
        return self.send_404()

    # ---------- KOSync ----------
    def handle_kosync(self, method, path, qs, body):
        un = (self.headers.get("x-auth-user") or "").strip()
        key = (self.headers.get("x-auth-key") or "").strip().lower()
        if method == "POST" and path == "/kosync/users/create":
            ip = self.client_address[0] if self.client_address else ""
            if not _kosync_create_rate_ok(ip):
                return self.send_json({"code": "SH-RATE-001", "error": "操作太频繁了，休息一下再试"}, 429)
            code, obj = EXT.kosync_create(body.get("username"), body.get("password"))
            if code == 409:
                return self.send_json({"code": "SH-AUTH-009", "error": "这个同步账号已经有人用了"}, 409)
            if code == 400:
                return self.send_json({"code": "SH-AUTH-010", "error": "用户名或密码格式不符合要求"}, 400)
            return self.send_json(obj, code)
        if method == "GET" and path == "/kosync/users/auth":
            if EXT.kosync_auth(un, key):
                return self.send_json({"authorized": "OK"})
            return self.send_json({"message": "Unauthorized"}, 401)
        if not EXT.kosync_auth(un, key):
            return self.send_json({"message": "Unauthorized"}, 401)
        if path == "/kosync/syncs/progress" and method in ("PUT", "POST"):
            code, obj = EXT.kosync_put_progress(un, body)
            return self.send_json(obj, code)
        if path == "/kosync/syncs/progress" and method == "GET":
            return self.send_json({})
        m = re.match(r"^/kosync/syncs/progress/([^/]+)$", path)
        if m and method == "GET":
            code, obj = EXT.kosync_get_progress(un, urllib.parse.unquote(m.group(1)))
            return self.send_json(obj, code)
        return self.send_404()

    def do_PUT(self):
        return self.do_POST()

    def _method_not_allowed(self):
        # 未注册的 HTTP 方法（TRACE / FROB / DELETE / 未知动词等）：统一 SH 信封 JSON，不再返回内置 501 页
        return self.send_json({"code": "SH-SYSTEM-002", "error": "这个操作星流书阁不支持"}, 405)

    def do_DELETE(self):
        self._rid = ERR.new_rid()
        u = urllib.parse.urlparse(self.path)
        path = u.path
        if not self._host_ok():
            return self.send_json({"error": "forbidden"}, 403)
        if not self._lan_guard():
            return
        self._init_auth()
        if not self._need_auth():
            return
        if self.role == "guest":
            return self.send_json({"error": "访客账号只能阅读，不能修改"}, 403)
        if EXTAPI.dispatch(self, "DELETE", path, {}, None):
            return
        m = re.match(r"^/api/book/([0-9a-f]{6,16})/layout$", path)
        if m:
            return self.api_book_layout_delete(m.group(1))
        return self._method_not_allowed()

    def do_TRACE(self):
        return self._method_not_allowed()

    def do_OPTIONS(self):
        return self._method_not_allowed()

    def do_HEAD(self):
        return self._method_not_allowed()

    def __getattr__(self, name):
        if isinstance(name, str) and name.startswith("do_"):
            return self._method_not_allowed
        raise AttributeError(name)


DUP_BRACKET_RE = re.compile(r"[\(（\[【][^）)\]】]{0,20}(解压码|密码|限制级|机翻|z-library|zlibrary)[^）)\]】]*[）)\]】]")
DUP_VOLUME_RE = re.compile(
    r"[\(（\[【]\s*(?:完结|连载中?|精校版?|校对版?|完整版?|全本|未删减版?|典藏版?|修订版?|出版版?|新修版?|精排版?|含番外|番外)\s*[\)）\]】]")
DUP_WORD_RE = re.compile(
    r"(完结|精校版?|校对版?|完整版?|全本|未删减版?|典藏版?|修订版?|精排版?|最新章节|txt下载|epub|mobi|azw3|小说|下载)",
    re.I)


def _dup_raw_title(b):
    t = (b.get("title") or "").strip()
    if not t or len(t) < 2:
        t = os.path.splitext(b.get("name") or "")[0]
    return t


def _dup_key(b):
    t = _dup_raw_title(b)
    t = DUP_BRACKET_RE.sub("", t)
    t = re.sub(r"(解压码|密码|解压密码)\s*[:：]?\s*[\w]+", "", t)
    t = re.sub(r"[\s\.\-_·—:：,，!！?？、（）()\[\]【】《》<>~～'\"“”]", "", t).lower()
    return t


def _dup_core_key(b):
    t = _dup_raw_title(b)
    t = DUP_BRACKET_RE.sub("", t)
    t = DUP_VOLUME_RE.sub("", t)
    t = re.sub(r"(解压码|密码|解压密码)\s*[:：]?\s*[\w]+", "", t)
    t = DUP_WORD_RE.sub("", t)
    t = re.sub(r"[\s\.\-_·—:：,，!！?？、（）()\[\]【】《》<>~～'\"“”]", "", t).lower()
    return t


def _dup_norm_title(b):
    t = _dup_raw_title(b)
    t = DUP_BRACKET_RE.sub("", t)
    t = re.sub(r"[\s\.\-_·—:：,，!！?？、（）()\[\]【】《》<>~～'\"“”]", "", t).lower()
    return t


def _dup_author(b):
    return re.sub(r"\s+", "", (b.get("author") or "")).lower()


def _dup_ext_rank(ext):
    return {"epub": 12, "kepub": 12, "ibooks": 12, "oebzip": 12, "azw3": 11, "azw8": 11, "kf8": 11,
            "mobi": 10, "mobi8": 10, "fb2": 9, "docx": 9, "odt": 8, "txt": 8, "doc": 7,
            "html": 6, "htm": 6, "xhtml": 6, "rtf": 5, "md": 4, "markdown": 4, "umd": 4,
            "cbz": 4, "cbc": 4, "cbr": 4, "cb7": 4, "cbt": 4, "pdf": 2, "prc": 3, "pdb": 3, "azw": 3,
            "pml": 3, "pmlz": 3, "rb": 3, "lrf": 2, "lrs": 3, "tcr": 2, "snb": 2, "chm": 3, "djvu": 2, "djv": 2,
            "lit": 2, "kfx": 3, "azw4": 2, "txtz": 4, "htmlz": 5, "oeb": 5, "fbz": 6, "xps": 3, "oxps": 3}.get(ext or "", 1)


def _dup_score(b):
    s = 0.0
    st = b.get("status") or "unread"
    pct = _safe_float(b.get("pct"), 0.0, 0.0, 100.0)
    if st == "done":
        s += 30
    if st == "reading":
        s += 35
    s += min(40.0, pct * 0.4)
    s += _dup_ext_rank(b.get("ext"))
    if b.get("has_cover"):
        s += 6
    try:
        s += min(20.0, (float(b.get("size") or 0) / 1048576.0) * 1.5)
    except Exception:
        pass
    try:
        s += min(8.0, float(b.get("chapters") or 0) / 50.0)
    except Exception:
        pass
    try:
        s += min(6.0, float(b.get("wc") or 0) / 100000.0)
    except Exception:
        pass
    s += min(3.0, len(b.get("tags") or []) * 1.0)
    if b.get("fav"):
        s += 5
    return round(s, 2)


def _fmt_size_short(n):
    n = float(n or 0)
    if n < 1024:
        return "%d B" % int(n)
    if n < 1048576:
        return "%.0f KB" % (n / 1024.0)
    return "%.1f MB" % (n / 1048576.0)


def _dup_suggest_reason(keep, items):
    st = keep.get("status") or "unread"
    pct = float(keep.get("pct") or 0)
    if st == "reading" and pct > 0:
        return "正在读这本（进度 %.0f%%），保留可延续进度" % pct
    if st == "done":
        return "这本已读完，保留可保留阅读记录"
    if pct > 0:
        return "这本有阅读进度 %.0f%%" % pct
    if FORMATS.is_epub_container(keep.get("ext")) and keep.get("has_cover"):
        return "EPUB 类且带封面，阅读体验最好"
    if FORMATS.is_epub_container(keep.get("ext")):
        return "EPUB 类格式，排版/目录更完整"
    biggest = max(items, key=lambda x: x.get("size") or 0)
    if keep.get("id") == biggest.get("id") and len(items) > 1:
        return "文件最大（%s），内容最可能完整" % _fmt_size_short(keep.get("size"))
    if keep.get("has_cover"):
        return "带封面，信息更完整"
    return "格式/完整度综合评分最高"


def dupe_sig(ids):
    return hashlib.md5(",".join(sorted(str(x) for x in ids)).encode("utf-8")).hexdigest()[:16]


def build_dupe_groups(books, ignored_sigs=None):
    """多信号疑似重复分组：content（内容指纹）/ exact（同名）/ core（核心书名）/ similar（书名高度相似）。"""
    ignored_sigs = set(ignored_sigs or [])
    n = len(books)
    if n < 2:
        return []
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    reasons = {}

    def merge_with_reason(a, b, r):
        ra, rb = find(a), find(b)
        rs = set(reasons.get(ra, set())) | set(reasons.get(rb, set())) | {r}
        if ra != rb:
            parent[rb] = ra
        root = find(a)
        reasons[root] = rs

    by_exact, by_core, by_fp = {}, {}, {}
    keys_core = []
    for i, b in enumerate(books):
        k1 = _dup_key(b)
        k2 = _dup_core_key(b)
        fp = (b.get("fp") or "").strip()
        keys_core.append(k2)
        if len(k1) >= 2:
            by_exact.setdefault(k1, []).append(i)
        if len(k2) >= 2:
            by_core.setdefault(k2, []).append(i)
        if len(fp) >= 8:
            by_fp.setdefault(fp, []).append(i)
    for idxs in by_exact.values():
        if len(idxs) > 1:
            for j in idxs[1:]:
                merge_with_reason(idxs[0], j, "exact")
    for idxs in by_core.values():
        if len(idxs) > 1:
            for j in idxs[1:]:
                merge_with_reason(idxs[0], j, "core")
    for idxs in by_fp.values():
        if len(idxs) > 1:
            for j in idxs[1:]:
                merge_with_reason(idxs[0], j, "content")

    # 书名高度相似：按作者或首字分桶，控制每个桶的规模
    import difflib
    short_skip = {"番外", "序章", "楔子", "后记", "尾声", "未知", "未命名"}
    buckets = {}
    for i, b in enumerate(books):
        k2 = keys_core[i]
        if len(k2) < 3 or k2 in short_skip:
            continue
        au = _dup_author(b)
        buckets.setdefault(("a", au) if au else ("t", k2[:1]), []).append(i)
    for idxs in buckets.values():
        if len(idxs) < 2 or len(idxs) > 300:
            continue
        norm = {i: _dup_norm_title(books[i]) for i in idxs}
        for x in range(len(idxs)):
            i = idxs[x]
            si, ci = norm[i], keys_core[i]
            if len(ci) < 3:
                continue
            for y in range(x + 1, len(idxs)):
                j = idxs[y]
                sj, cj = norm[j], keys_core[j]
                if len(cj) < 3 or si == sj or ci == cj:
                    continue
                li, lj = len(ci), len(cj)
                if max(li, lj) / max(1, min(li, lj)) > 1.8:
                    continue
                same_author = bool(_dup_author(books[i])) and _dup_author(books[i]) == _dup_author(books[j])
                ratio = difflib.SequenceMatcher(None, ci, cj).ratio()
                if ratio >= (0.84 if same_author else 0.90):
                    merge_with_reason(i, j, "similar")

    comps = {}
    for i in range(n):
        comps.setdefault(find(i), []).append(i)
    final_reasons = {}
    for idx, rs in reasons.items():
        final_reasons.setdefault(find(idx), set()).update(rs)

    kind_prio = {"content": 0, "exact": 1, "core": 2, "similar": 3}
    kind_label = {"content": "内容完全相同", "exact": "同名/去符号后一致", "core": "核心书名一致", "similar": "书名高度相似"}
    out = []
    for root, idxs in comps.items():
        if len(idxs) < 2:
            continue
        items = [books[i] for i in idxs]
        ids = [b["id"] for b in items]
        sig = dupe_sig(ids)
        if sig in ignored_sigs:
            continue
        rs = {r for r in final_reasons.get(find(idxs[0]), set()) if r} or {"similar"}
        kind = min(rs, key=lambda r: kind_prio.get(r, 9))
        items.sort(key=_dup_score, reverse=True)
        keep = items[0]
        fps = {b.get("fp") or "" for b in items}
        sizes = {b.get("size") for b in items}
        exts = {b.get("ext") for b in items}
        sc = len([f for f in fps if f]) == 1 and "" not in fps
        cross = len(exts) > 1
        out.append({
            "sig": sig, "key": keys_core[idxs[0]],
            "kind": kind, "kind_label": kind_label.get(kind, "疑似重复"),
            "reasons": sorted(rs, key=lambda r: kind_prio.get(r, 9)),
            "label": _dup_raw_title(items[0]) or items[0].get("name") or "",
            "count": len(items),
            "same_ext": len(exts) == 1,
            "same_size": len(sizes) == 1,
            "same_content": sc,
            "cross_format": cross,
            "cross_format_hint": ("疑似同一本（跨格式，内容指纹不同）" if (cross and not sc) else ""),
            "suggest_keep": keep.get("id"),
            "suggest_reason": _dup_suggest_reason(keep, items),
            "items": items,
        })
    out.sort(key=lambda g: (kind_prio.get(g["kind"], 9), -g["count"], g["label"]))
    return out


ANN_COLOR_HEX = {"yellow": "#e1b64a", "green": "#65a965", "blue": "#5f95d0", "pink": "#de7aa7", "purple": "#9d7bd6", "underline": "#b08a4f"}
ANN_COLOR_NAMES = {"yellow": "黄", "green": "绿", "blue": "蓝", "pink": "粉", "purple": "紫", "underline": "下划线"}


def ann_chapter_label(r):
    """批注的章节显示名：优先保存的章节标题，旧数据回退为「第 N 章」。"""
    t = str((r or {}).get("chapter_title") or "").strip()
    if t:
        return t[:120]
    try:
        return "第 %d 章" % (int((r or {}).get("chapter") or 0) + 1)
    except Exception:
        return "第 1 章"


def build_annotations_html(title, sections, tpl=None):
    """生成可离线打开/打印的批注笔记 HTML（书摘卡样式）。支持导出模板自定义页眉/字段/颜色名。"""
    e = htmlmod.escape
    tpl = tpl or get_active_export_template()
    fields = set(tpl.get("fields") or EXPORT_FIELDS)
    tcolors = dict(ANN_COLOR_NAMES)
    if isinstance(tpl.get("colors"), dict):
        tcolors.update({k: str(v)[:12] for k, v in tpl["colors"].items() if str(v).strip()})
    total = sum(len(s.get("rows") or []) for s in sections)
    ctx = {"book_title": title, "title": title, "count": total, "books": len(sections),
           "date": time.strftime("%Y-%m-%d %H:%M")}
    parts = []
    for sec in sections:
        rows = sec.get("rows") or []
        if not rows:
            continue
        head = ''
        if "book" in fields:
            head += '<h2>《%s》</h2>' % e(sec.get("title") or "未命名")
        if "author" in fields and (sec.get("author") or "").strip():
            head += '<div class="author">%s</div>' % e(sec.get("author") or "")
        parts.append('<section class="book">%s' % head)
        cur_ch = object()
        cur_label = None
        for r in rows:
            ch = int(r.get("chapter") or 0)
            label = ann_chapter_label(r)
            if "chapter" in fields and (ch != cur_ch or label != cur_label):
                cur_ch = ch
                cur_label = label
                parts.append('<div class="ch">%s</div>' % e(label))
            color = r.get("color") or "yellow"
            cname = tcolors.get(color, color)
            hexc = ANN_COLOR_HEX.get(color, "#e1b64a")
            note = (r.get("note") or "").strip()
            ts = r.get("updated") or r.get("created") or 0
            tstr = time.strftime("%Y-%m-%d", time.localtime(ts)) if ts else ""
            card = ''
            if "quote" in fields:
                card += '<div class="quote">%s</div>' % e(r.get("quote") or "")
            if "note" in fields and note:
                card += '<div class="note"><span class="tag">想法</span>%s</div>' % e(note).replace("\n", "<br>")
            meta = []
            if "color" in fields:
                meta.append('<span class="dot" style="background:%s"></span>%s' % (hexc, e(cname)))
            if "pct" in fields:
                meta.append('进度 %.0f%%' % float(r.get("pct") or 0))
            if "time" in fields and tstr:
                meta.append(e(tstr))
            if meta:
                card += '<div class="meta">%s</div>' % " · ".join(meta)
            parts.append('<article class="card" style="border-left-color:%s">%s</article>' % (hexc, card))
        parts.append('</section>')
    body = "".join(parts) if parts else '<div class="empty">还没有批注。在星流书阁阅读器里选中文字，就能高亮、下划线和写想法。</div>'
    css = (
        "*{box-sizing:border-box}body{margin:0;background:#f3ede0;color:#2c251c;font-family:'Songti SC','Noto Serif SC',Georgia,serif;line-height:1.85}"
        ".page{max-width:820px;margin:0 auto;padding:42px 26px 70px}"
        "header{border-bottom:2px solid #b08a4f;padding-bottom:18px;margin-bottom:26px}"
        "header h1{margin:0 0 6px;font-size:26px;letter-spacing:.04em;font-weight:700}"
        "header .sub{font-size:12.5px;color:#7c6a52;font-family:sans-serif}"
        "section.book{margin:0 0 38px}h2{font-size:19px;margin:26px 0 2px;font-weight:700}"
        ".author{font-size:12.5px;color:#7c6a52;margin-bottom:14px;font-family:sans-serif}"
        ".ch{font-size:12px;color:#8b7659;letter-spacing:.12em;margin:18px 0 8px;font-family:sans-serif}"
        ".card{background:#fffdf8;border:1px solid #e5dccb;border-left:4px solid #e1b64a;border-radius:6px;padding:14px 18px;margin:0 0 12px;box-shadow:0 1px 3px rgba(60,45,20,.06);break-inside:avoid}"
        ".quote{font-size:15.5px;white-space:pre-wrap;word-break:break-word}"
        ".note{margin-top:10px;font-size:14px;background:#f7f1e3;border-radius:5px;padding:9px 12px;color:#4a3c2b;font-family:system-ui,sans-serif;line-height:1.75;word-break:break-word}"
        ".note .tag{display:inline-block;font-size:11px;background:#b08a4f;color:#fff;border-radius:3px;padding:0 6px;margin-right:7px;vertical-align:1px}"
        ".meta{margin-top:9px;font-size:11px;color:#9a8870;font-family:sans-serif;display:flex;align-items:center;gap:6px;flex-wrap:wrap}"
        ".dot{display:inline-block;width:8px;height:8px;border-radius:50%}"
        ".empty{color:#8b7659;font-size:14px;padding:30px 0;text-align:center;font-family:sans-serif}"
        ".foot{margin-top:40px;text-align:center;font-size:11px;color:#a08d73;font-family:sans-serif}"
        "@media print{body{background:#fff}.page{padding:0}.card{box-shadow:none}}"
        "@media (max-width:600px){.page{padding:24px 14px 50px}.quote{font-size:15px}}"
    )
    h1 = e(_tpl_expand(tpl.get("header_html") or "{{title}}", ctx)) if "{{" in str(tpl.get("header_html") or "") or tpl.get("header_html") else e(title)
    sub = e(_tpl_expand(tpl.get("subtitle_html") or "", ctx))
    foot = e(_tpl_expand(tpl.get("footer_html") or "", ctx))
    return (
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>%s · 星流书阁批注笔记</title><style>%s</style></head><body><div class="page">'
        '<header><h1>%s</h1><div class="sub">%s</div></header>'
        '%s<div class="foot">%s</div></div></body></html>'
    ) % (e(title), css, h1, sub, body, foot)


# --------------------------------------------------------------------------
# 启动
# --------------------------------------------------------------------------
def _port_has_shuge(port):
    """内部自检：只连回环 127.0.0.1，不引入任何通用 HTTP 外联客户端。"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(1.0)
        try:
            s.connect(("127.0.0.1", int(port)))
            s.sendall(b"GET /api/ping HTTP/1.0\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
            buf = b""
            while len(buf) < 8192:
                chunk = s.recv(4096)
                if not chunk:
                    break
                buf += chunk
        finally:
            try:
                s.close()
            except Exception:
                pass
        body = buf.split(b"\r\n\r\n", 1)[-1].decode("utf-8", "ignore")
        data = json.loads(body)
        return data.get("app") == APP
    except Exception:
        return False


def disable_reader_profile_mouse_gestures():
    """关闭星流书阁专用 Edge 阅读配置里的鼠标右键手势，避免和站内右键菜单冲突。

    仅修改 %LOCALAPPDATA%\\XingliuShuge\\ReaderProfile\\Default\\Preferences，
    不会影响用户日常使用的 Edge 配置；失败时静默忽略，不影响服务启动。
    """
    if os.name != "nt":
        return False
    try:
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        prof = os.path.join(base, "XingliuShuge", "ReaderProfile", "Default")
        os.makedirs(prof, exist_ok=True)
        path = os.path.join(prof, "Preferences")
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                return False
            if not isinstance(data, dict):
                return False
        else:
            data = {}
        g = data.get("edge_mouse_gesture")
        if not isinstance(g, dict):
            g = {}
        if g.get("engaged") is False:
            return True
        g["engaged"] = False
        data["edge_mouse_gesture"] = g
        tmp = path + ".shuge.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def _no_browser():
    return "--no-browser" in sys.argv or os.environ.get("SHUGE_NO_BROWSER") == "1"


def main():
    disable_reader_profile_mouse_gestures()
    init_db()
    # Docker / 无人值守部署：可用环境变量预置管理员账号（仅当还没有任何带密码的用户时生效）
    try:
        au = os.environ.get("SHUGE_ADMIN_USER", "").strip()
        ap = os.environ.get("SHUGE_ADMIN_PASSWORD", "").strip()
        if au and len(ap) >= 4:
            conn = db()
            try:
                if AUTH.count_users(conn) == 0:
                    u1 = conn.execute("SELECT id FROM users WHERE id=1").fetchone()
                    if u1:
                        conn.execute("UPDATE users SET username=?, password_hash=?, role='admin' WHERE id=1",
                                     (au[:32], AUTH.hash_password(ap)))
                    else:
                        AUTH.create_user(conn, au[:32], ap, "admin")
                    conn.commit()
                    log("admin account created from environment variables")
            finally:
                conn.close()
    except Exception as e:
        log("env admin setup failed: %s" % e)
    port = int(CFG.get("port") or 8765)
    if _port_has_shuge(port):
        print("[星流书阁] 服务已在运行：http://127.0.0.1:%d" % port)
        if not _no_browser():
            webbrowser.open("http://127.0.0.1:%d/" % port)
        return
    bind_host = HOST_ARG or ("0.0.0.0" if CFG.get("share_mode") else "127.0.0.1")
    server = None
    last_err = None
    explicit = bool(CFG.get("_port_explicit"))
    if not (1 <= int(port) <= 65535):
        log("start failed: invalid port %s" % port)
        print("[星流书阁] 无法启动服务：端口号必须在 1–65535 之间。（SH-PORT-001）")
        if not _no_browser():
            input("按回车退出...")
        return
    if explicit:
        # 用户显式指定 --port：不做 +1…+19 静默漂移，被占用即明确报错
        try:
            server = _ShugeHTTPServer((bind_host, port), Handler)
            server.daemon_threads = True
        except OSError as e:
            last_err = e
    else:
        for p in range(port, port + 20):
            try:
                server = _ShugeHTTPServer((bind_host, p), Handler)
                server.daemon_threads = True
                port = p
                break
            except OSError as e:
                last_err = e
                continue
    if server is None:
        log("start failed: %s" % SAFE.strip_abs_paths(str(last_err)))
        print("[星流书阁] 无法启动服务：端口被别的程序占用了，请关掉占用端口的程序或换个端口再试。（SH-PORT-001）")
        if not _no_browser():
            input("按回车退出...")
        return
    url = "http://127.0.0.1:%d/" % port
    try:
        with open(RUNTIME_PATH, "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "port": port, "host": bind_host, "url": url,
                       "version": VERSION, "started": time.time()}, f, ensure_ascii=False)
    except Exception:
        pass
    print("=" * 52)
    print("  星流书阁 · 本地小说书库  %s" % VERSION)
    if lib_ready():
        print("  书库目录：%s" % LIB_DIR)
    else:
        print("  尚未选择书库：请在打开的页面里选择你的书库文件夹")
    print("  访问地址：%s" % url)
    print("  离线模式：不连互联网、不上传任何数据（星流书阁不发起任何外部网络请求）")
    if share_mode():
        print("  局域网共享：已开启（仅同一 Wi-Fi / 局域网内可访问，需要登录；公网 IP 会被拒绝）")
        for lu in AUTH.lan_urls(port):
            print("  局域网地址：%s" % lu)
    print("  保持本窗口开启即服务运行中；关闭窗口即退出。")
    print("=" * 52, flush=True)
    if lib_ready():
        daily_name = maybe_daily_full_backup()
        if daily_name:
            print("  自动完整备份：已创建 %s" % daily_name, flush=True)
        start_scan_async()
    if not _no_browser():
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[星流书阁] 已退出")
    finally:
        try:
            if os.path.isfile(RUNTIME_PATH):
                os.remove(RUNTIME_PATH)
        except Exception:
            pass


if __name__ == "__main__":
    main()