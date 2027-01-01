# -*- coding: utf-8 -*-
"""星流书阁 · 统一净化引擎（第6波 · 收敛版 v1 + v0.3 增补：屏蔽词 + 防乱码 + 防绕过）。

分层设计（与 wave6 契约一致，不混层）：
  A. 文本预处理/编码：不可见字符脚本感知清理（clean_invisible）、乱码检测警告
     （diagnose_encoding）；mojibake 修复仅提供手动预览（repair_mojibake_preview），
     绝不自动改正文。
  B. 净化规则：屏蔽词 / 替换 / 整行删除 / 仅检测 的统一匹配执行。
     - match_mode：standard（默认：零宽/全半角/空白归一）；anti_bypass（高级默认关，
       三个独立开关：忽略标点分隔 / 压缩重复字符 / leetspeak；不做 fuzzy）。
     - target：body / title / toc / all；跨内联标签仅同一块内。
     - 字面量 AC 自动机 + 正则编译结果按 ruleset_hash 做模块级缓存，不每请求重建；
       章节结果走进程内 LRU。
  C. 导出：净化版另存（EPUB/TXT），结构快照校验（标签平衡 / mimetype 顺序 / XML 可解析），
     失败回滚、原书 sha256 不变。

红线：纯标准库（XML 校验复用 shuge_safety）、零外联、不写原书/原文/旧书签批注进度；
默认关闭、按 uid 隔离、规则随 DATA_DIR 备份；接口失败回退原文，绝不空白页。

稳定 Python API（阅读器 / 搜索片段 / 总览预览 / 批注书摘 / 导出 / 格式解析统一调用）：
  build_ctx(uid, book_id=None, encoding=None) -> ctx
  purify_text(text, ctx, target="body") -> {text, hits, warnings, rules_hash, map, changed}
  purify_html(html, ctx, target="body") -> {html, hits, warnings, rules_hash, map, changed}
  clean_invisible(text, enabled=True) -> {text, stats}
  diagnose_encoding(text, data=None) -> {level, kind, ratio, message, can_switch_encoding, ...}
  repair_mojibake_preview(text) -> {changed, before, after, steps, warnings}
  scan_candidates(uid, bid) -> {candidates, ...}
  export_purified(uid, bid, fmt) -> {ok, bytes, report, source_sha256}
  load_config(uid) / save_config(uid, cfg) / rules_hash(cfg)
"""
import os
import re
import json
import time
import copy
import hashlib
import threading
import unicodedata
from collections import OrderedDict

CORE = None

_LOCK = threading.RLock()
_CACHE = OrderedDict()       # 章节结果 LRU（key: uid/bid/chapter/rules_hash/encoding）
_CACHE_MAX = 64
_RULESETS = OrderedDict()    # ruleset_hash -> 编译后的自动机/正则（模块级缓存）
_RULESETS_MAX = 32

# ---------------------------------------------------------------------------
# 配置模型
# ---------------------------------------------------------------------------
DEFAULTS = {
    "enabled": False,
    "rules": [],          # [{id,name,group,enabled,order,target,scope,match,action}]
    "whitelist": [],      # 白名单词（literal/contains，命中区间最终优先，不处理）
    "groups": [],
    "per_book": {},       # {bid: {paused:false, extra_rules:[], whitelist:[]}}
    "regex_confirmed": {},  # {rule_id: confirm_token}
    "short_confirmed": {},  # {rule_id: confirm_token} 单字/超短词试算确认
}

VALID_MATCH = ("literal", "word", "contains", "regex")
VALID_ACTION = ("delete", "replace", "remove_line", "detection_only")
VALID_TARGET = ("body", "title", "toc", "all")
SCOPE_GLOBAL = "global"
SCOPE_BOOK = "book"

RULE_PATTERN_MAX = 64
RULE_PATTERN_TOTAL_MAX = 5000
REGEX_MAX_LEN = 200
_REGEX_BACKREF_RE = re.compile(r"\\[1-9]")
_REGEX_GROUP_QTY_RE = re.compile(r"\([^()]*[*+?][^()]*\)\s*[*+?]")
_REGEX_DOUBLE_QTY_RE = re.compile(r"[*+?]\s*[*+?]")

PUNCT_COLLAPSE_RE = re.compile(r"([，。、！？!?；;：:])\1{1,}")
_TAG_TOKEN_RE = re.compile(r"([^<]+)|(<[^>]+>)")
_BLOCK_OPEN_RE = re.compile(r"^\s*<(p|div|h[1-6]|li|blockquote|tr|ul|ol|section|article|header|footer|aside|body)\b", re.I)
_BLOCK_TAGS = ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "tr", "section", "article", "header", "footer", "aside")
_REMOVABLE_SHELL = ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "span", "a")

_LEET_MAP = {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t",
              "@": "a", "$": "s", "8": "b", "|": "l", "€": "e"}
_PUNCT_CLASS = re.compile(r"[\s，。、！？!?；;：:·…—\-–_·/\\|,.;:()\[\]【】《》<>\"'“”‘’~～*☆★◇◆▪▸▶#]")


def core_init(core):
    """扩展分发入口：保存 server 模块对象引用。"""
    global CORE
    CORE = core


# ---------------------------------------------------------------------------
# 存储（按 uid 隔离；DATA_DIR/purify/<uid>.json，随现有 DATA_DIR 备份）
# ---------------------------------------------------------------------------
def _data_dir():
    if CORE is not None and getattr(CORE, "DATA_DIR", None):
        return os.path.join(CORE.DATA_DIR, "purify")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "purify")


def _cfg_path(uid):
    safe = re.sub(r"[^0-9A-Za-z_\-]", "_", str(uid if uid is not None else "default"))
    return os.path.join(_data_dir(), safe + ".json")


def _deep_defaults():
    return copy.deepcopy(DEFAULTS)


def _norm_whitelist(raw):
    out = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        s = str(item or "").strip()
        if s and s not in out:
            out.append(s)
    return out


def lint_regex(pattern):
    """正则 ReDoS + 语法预检：长度 / 嵌套量词 / 反向引用 / 可编译。不通过抛 ValueError。"""
    p = str(pattern or "")
    if not p.strip():
        raise ValueError("正则为空")
    if len(p) > REGEX_MAX_LEN:
        raise ValueError("正则过长（≤%d 字符）" % REGEX_MAX_LEN)
    if _REGEX_BACKREF_RE.search(p):
        raise ValueError("正则不允许反向引用")
    if _REGEX_GROUP_QTY_RE.search(p) or _REGEX_DOUBLE_QTY_RE.search(p):
        raise ValueError("正则存在回溯风险（嵌套量词）")
    depth = 0
    for ch in p:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch in "*+?" and depth >= 2:
            raise ValueError("正则存在回溯风险（深层量词嵌套）")
    try:
        re.compile(p, re.M)
    except re.error:
        raise ValueError("正则无法编译")


def _validate_rule(rule, idx):
    """校验/归一化单条规则；非法时抛 ValueError。返回清洗后的规则 dict。"""
    if not isinstance(rule, dict):
        raise ValueError("第 %d 条规则不是对象" % (idx + 1))
    rid = str(rule.get("id") or "").strip() or ("rule_%d" % (int(time.time() * 1000) % 1000000))
    name = str(rule.get("name") or "").strip()[:80] or rid
    group = str(rule.get("group") or "").strip()[:40]
    enabled = bool(rule.get("enabled", rule.get("isEnabled", True)))
    try:
        order = int(rule.get("order", idx))
    except Exception:
        order = idx
    target = str(rule.get("target") or "all").strip()
    if target not in VALID_TARGET:
        target = "all"
    scope_in = rule.get("scope") or {}
    if not isinstance(scope_in, dict):
        scope_in = {}
    stype = str(scope_in.get("type") or SCOPE_GLOBAL).strip()
    if stype not in (SCOPE_GLOBAL, SCOPE_BOOK):
        stype = SCOPE_GLOBAL
    book_id = str(scope_in.get("book_id") or "").strip()
    if stype == SCOPE_BOOK and not book_id:
        stype = SCOPE_GLOBAL

    match_in = rule.get("match") or {}
    if not isinstance(match_in, dict):
        match_in = {}
    mtype = str(match_in.get("type") or "literal").strip()
    if mtype not in VALID_MATCH:
        raise ValueError("规则「%s」匹配类型非法：%s" % (name, mtype))
    pattern = str(match_in.get("pattern") or "")
    if not pattern.strip():
        raise ValueError("规则「%s」匹配为空" % name)
    ignore_case = bool(match_in.get("ignore_case", False))
    match_mode = str(match_in.get("match_mode") or "standard").strip()
    if match_mode not in ("standard", "anti_bypass"):
        match_mode = "standard"
    bypass_in = match_in.get("bypass") or {}
    if not isinstance(bypass_in, dict):
        bypass_in = {}
    bypass = {
        "ignore_punct": bool(bypass_in.get("ignore_punct", False)),
        "compress_repeat": bool(bypass_in.get("compress_repeat", False)),
        "leetspeak": bool(bypass_in.get("leetspeak", False)),
    }

    action_in = rule.get("action") or {}
    if not isinstance(action_in, dict):
        action_in = {}
    atype = str(action_in.get("type") or "delete").strip()
    if atype not in VALID_ACTION:
        raise ValueError("规则「%s」动作类型非法：%s" % (name, atype))
    replacement = str(action_in.get("replacement") or "")

    if mtype != "regex":
        if len(pattern) > RULE_PATTERN_MAX:
            raise ValueError("规则「%s」词过长（≤%d 字）" % (name, RULE_PATTERN_MAX))
    else:
        lint_regex(pattern)

    return {
        "id": rid, "name": name, "group": group, "enabled": enabled, "order": order,
        "target": target,
        "scope": {"type": stype, "book_id": book_id},
        "match": {"type": mtype, "pattern": pattern, "ignore_case": ignore_case,
                  "match_mode": match_mode, "bypass": bypass},
        "action": {"type": atype, "replacement": replacement},
    }


def normalize_config(raw):
    """把任意输入归一化为合法配置；未知字段忽略；非法规则抛 ValueError。"""
    cfg = _deep_defaults()
    if not isinstance(raw, dict):
        return cfg
    if isinstance(raw.get("enabled"), bool):
        cfg["enabled"] = raw["enabled"]
    cfg["whitelist"] = _norm_whitelist(raw.get("whitelist"))
    if isinstance(raw.get("groups"), list):
        cfg["groups"] = [str(g or "")[:60] for g in raw["groups"]][:200]
    rules = []
    raw_rules = raw.get("rules") if isinstance(raw.get("rules"), list) else []
    total = 0
    for i, r in enumerate(raw_rules):
        clean = _validate_rule(r, i)
        if clean["match"]["type"] != "regex":
            total += 1
        rules.append(clean)
    if total > RULE_PATTERN_TOTAL_MAX:
        raise ValueError("屏蔽词表超过上限 %d 条" % RULE_PATTERN_TOTAL_MAX)
    rules.sort(key=lambda x: x["order"])
    cfg["rules"] = rules
    pb = raw.get("per_book") if isinstance(raw.get("per_book"), dict) else {}
    per_book = {}
    for bid, val in pb.items():
        bid = str(bid).strip()
        if not bid or not isinstance(val, dict):
            continue
        extra = []
        for i, r in enumerate(val.get("extra_rules") or []):
            extra.append(_validate_rule(r, i))
        per_book[bid] = {
            "paused": bool(val.get("paused", False)),
            "extra_rules": extra,
            "whitelist": _norm_whitelist(val.get("whitelist")),
        }
    cfg["per_book"] = per_book
    rc = raw.get("regex_confirmed") if isinstance(raw.get("regex_confirmed"), dict) else {}
    cfg["regex_confirmed"] = {str(k): str(v) for k, v in rc.items()}
    sc = raw.get("short_confirmed") if isinstance(raw.get("short_confirmed"), dict) else {}
    cfg["short_confirmed"] = {str(k): str(v) for k, v in sc.items()}
    return cfg


def rules_hash(cfg):
    """配置指纹：规则/白名单/单本覆盖/启停任一变化即变；用于缓存 key 与接口回传。"""
    if not isinstance(cfg, dict):
        cfg = _deep_defaults()
    digest = {
        "enabled": bool(cfg.get("enabled")),
        "whitelist": cfg.get("whitelist") or [],
        "rules": [
            {"id": r.get("id"), "order": r.get("order"), "enabled": r.get("enabled"),
             "target": r.get("target"), "scope": r.get("scope"), "match": r.get("match"),
             "action": r.get("action")}
            for r in (cfg.get("rules") or [])
        ],
        "per_book": cfg.get("per_book") or {},
    }
    blob = json.dumps(digest, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:12]


def load_config(uid):
    cfg = _deep_defaults()
    try:
        path = _cfg_path(uid)
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                stored = json.load(f)
            if isinstance(stored, dict):
                merged = copy.deepcopy(cfg)
                for k in DEFAULTS:
                    if k in stored:
                        merged[k] = stored[k]
                cfg = normalize_config(merged)
    except Exception:
        cfg = _deep_defaults()
    cfg["rules_hash"] = rules_hash(cfg)
    return cfg



def short_risk(pattern, mtype):
    """短词误伤风险：high=单字（未试算确认则禁用）；warn=中文 2 字/英文数字 1-2 位（强警告）。"""
    if mtype == "regex":
        return None
    p = re.sub(r"\s+", "", str(pattern or ""))
    if not p:
        return None
    cjk = bool(re.search(r"[\u3400-\u9fff]", p))
    if len(p) <= 1:
        return "high"
    if cjk and len(p) <= 2:
        return "warn"
    if len(p) <= 2 and re.fullmatch(r"[A-Za-z0-9]+", p):
        return "warn"
    return None


def _short_token(pattern):
    return hashlib.sha1(("short::" + str(pattern or "")).encode("utf-8")).hexdigest()[:12]


def _history_path(uid):
    return os.path.join(_data_dir(), "history_%s.json" % _safe_uid(uid))


def _safe_uid(uid):
    return re.sub(r"[^0-9A-Za-z_\-]", "_", str(uid if uid is not None else "default"))


def list_history(uid, limit=20):
    try:
        with open(_history_path(uid), "r", encoding="utf-8") as f:
            snap = json.load(f)
        items = snap.get("snapshots") if isinstance(snap, dict) else []
    except Exception:
        items = []
    out = []
    for it in (items or [])[:max(1, min(int(limit or 20), 50))]:
        cfg = it.get("config") or {}
        out.append({"id": it.get("id"), "at": it.get("at"), "rules_hash": it.get("rules_hash"),
                    "rule_count": len(cfg.get("rules") or []), "whitelist_count": len(cfg.get("whitelist") or []),
                    "enabled": bool(cfg.get("enabled")), "note": it.get("note") or ""})
    return out


def _push_history(uid, old_cfg, note=""):
    try:
        path = _history_path(uid)
        items = []
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    obj = json.load(f)
                items = obj.get("snapshots") if isinstance(obj, dict) else []
            except Exception:
                items = []
        old_clean = normalize_config(old_cfg)
        items.insert(0, {"id": "hs_%d_%d" % (int(time.time() * 1000), len(items)),
                         "at": int(time.time()), "rules_hash": rules_hash(old_clean),
                         "note": note, "config": old_clean})
        items = items[:20]
        os.makedirs(_data_dir(), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"snapshots": items}, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass


def rollback_config(uid, history_id):
    """回滚到历史快照（仅替换自身配置，不动原书；回滚前当前配置也进历史）。"""
    try:
        with open(_history_path(uid), "r", encoding="utf-8") as f:
            obj = json.load(f)
        items = obj.get("snapshots") if isinstance(obj, dict) else []
    except Exception:
        items = []
    hit = next((it for it in items if str(it.get("id")) == str(history_id)), None)
    if not hit:
        return None
    saved = save_config(uid, hit.get("config") or {}, _note="回滚到 %s" % history_id)
    return saved


def toggle_rule(uid, rule_id, enabled):
    cfg = load_config(uid)
    found = False
    for r in cfg.get("rules") or []:
        if str(r.get("id")) == str(rule_id):
            r["enabled"] = bool(enabled)
            found = True
    if not found:
        return None
    return save_config(uid, cfg, _note="规则 %s %s" % (rule_id, "启用" if enabled else "停用"))


def _hitlog_path(uid):
    return os.path.join(_data_dir(), "hitlog_%s.json" % _safe_uid(uid))


def log_hits(uid, book_id, target, res, source="read"):
    """命中审计日志（最近 200 条，纯本地，不含正文全文；失败静默不影响阅读）。"""
    try:
        hits = res.get("hits") or []
        if not hits:
            return
        path = _hitlog_path(uid)
        items = []
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    obj = json.load(f)
                items = obj if isinstance(obj, list) else []
            except Exception:
                items = []
        items.insert(0, {"at": int(time.time()), "book_id": book_id or "", "target": target or "body",
                         "source": source, "rules_hash": res.get("rules_hash") or "",
                         "hit_count": len(res.get("map") or []) or sum(int(h.get("count") or 0) for h in hits),
                         "hits": [{"rule_id": h.get("rule_id"), "name": h.get("name"),
                                   "count": h.get("count"), "action": h.get("action"),
                                   "examples": (h.get("examples") or [])[:3]} for h in hits][:20]})
        items = items[:200]
        os.makedirs(_data_dir(), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass


def get_hitlog(uid, limit=50):
    try:
        with open(_hitlog_path(uid), "r", encoding="utf-8") as f:
            items = json.load(f)
        return items[:max(1, min(int(limit or 50), 200))] if isinstance(items, list) else []
    except Exception:
        return []


def save_config(uid, cfg, _note=""):
    """归一化并原子落盘；清掉本 uid 的进程内缓存。返回新配置（含 rules_hash）。"""
    clean = normalize_config(cfg)
    old = None
    try:
        old = load_config(uid)
    except Exception:
        old = None
    warnings = []
    confirmed = clean.get("regex_confirmed") or {}
    short_conf = clean.get("short_confirmed") or {}
    for r in clean["rules"]:
        if r["match"]["type"] == "regex" and r["enabled"]:
            token = _regex_token(r["match"]["pattern"])
            if confirmed.get(r["id"]) != token:
                r["enabled"] = False
                warnings.append("正则规则「%s」未经试算确认，已保持禁用" % r["name"])
        risk = short_risk(r["match"]["pattern"], r["match"]["type"])
        if risk == "high":
            tok = _short_token(r["match"]["pattern"])
            if short_conf.get(r["id"]) != tok:
                if r["enabled"]:
                    warnings.append("规则「%s」为单字/超短词，未经试算确认，已保持禁用（易误伤，建议用整词并配白名单）" % r["name"])
                r["enabled"] = False
            else:
                warnings.append("规则「%s」为单字/超短词，已由试算确认启用；仍可能误伤，建议配合白名单/整词" % r["name"])
        elif risk == "warn":
            warnings.append("规则「%s」较短（中文 1-2 字或英文 1-2 位），易误伤，建议整词匹配并先试算预览" % r["name"])
        if r["match"]["type"] == "contains" and r["enabled"]:
            warnings.append("规则「%s」使用包含匹配（范围较宽），建议先试算预览或改用整词" % r["name"])
        if r["match"].get("match_mode") == "anti_bypass" and r["enabled"]:
            warnings.append("规则「%s」已开启防绕过归一化，可能扩大命中范围，请确认预览" % r["name"])
    with _LOCK:
        os.makedirs(_data_dir(), exist_ok=True)
        path = _cfg_path(uid)
        if old is not None and old.get("rules_hash") != rules_hash(clean) and (old.get("rules") or old.get("whitelist") or old.get("per_book")):
            _push_history(uid, old, note=_note or "保存前快照")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(clean, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        _purge_cache(uid)
        _purge_ruleset(rules_hash(clean))
    clean["rules_hash"] = rules_hash(clean)
    clean["warnings"] = warnings
    return clean


def _regex_token(pattern):
    return hashlib.sha1(("regex::" + pattern).encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------------------
# 上下文与缓存
# ---------------------------------------------------------------------------
def build_ctx(uid, book_id=None, encoding=None, cfg=None):
    if cfg is None:
        cfg = load_config(uid)
    bid = str(book_id or "").strip() or None
    active_cfg = copy.deepcopy(cfg)
    pb = (active_cfg.get("per_book") or {}).get(bid) if bid else None
    paused = bool(pb and pb.get("paused"))
    rules = []
    wl = list(active_cfg.get("whitelist") or [])
    if active_cfg.get("enabled") and not paused:
        for r in active_cfg.get("rules") or []:
            if not r.get("enabled"):
                continue
            sc = r.get("scope") or {}
            if sc.get("type") == SCOPE_BOOK and sc.get("book_id") != bid:
                continue
            rules.append(r)
        if pb:
            for r in pb.get("extra_rules") or []:
                if r.get("enabled"):
                    rules.append(copy.deepcopy(r))
            wl.extend(pb.get("whitelist") or [])
    rules.sort(key=lambda x: x.get("order", 0))
    return {
        "uid": uid, "book_id": bid, "encoding": encoding,
        "cfg": active_cfg, "rules": rules, "whitelist": _norm_whitelist(wl),
        "hash": rules_hash(active_cfg), "active": bool(rules) and active_cfg.get("enabled"),
        "paused": paused, "warnings": [],
    }


def _cache_key(ctx, chapter_idx):
    return (ctx.get("uid"), ctx.get("book_id"), chapter_idx, ctx.get("hash"), ctx.get("encoding"))


def cache_get(ctx, chapter_idx):
    key = _cache_key(ctx, chapter_idx)
    with _LOCK:
        item = _CACHE.get(key)
        if item is not None:
            _CACHE.move_to_end(key)
            return copy.deepcopy(item)
    return None


def cache_put(ctx, chapter_idx, result):
    key = _cache_key(ctx, chapter_idx)
    with _LOCK:
        _CACHE[key] = copy.deepcopy(result)
        _CACHE.move_to_end(key)
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)


def _purge_cache(uid=None):
    with _LOCK:
        if uid is None:
            _CACHE.clear()
        else:
            for k in [k for k in _CACHE if k[0] == uid]:
                _CACHE.pop(k, None)


def _purge_ruleset(ruleset_hash=None):
    with _LOCK:
        if ruleset_hash is None:
            _RULESETS.clear()
        else:
            _RULESETS.pop(ruleset_hash, None)


# ---------------------------------------------------------------------------
# 不可见字符清理（脚本感知：保护 emoji ZWJ / 阿拉伯·印度连接符 / emoji VS16）
# ---------------------------------------------------------------------------
_ZWSP = "\u200b"
_ZWJ = "\u200d"
_ZWNJ = "\u200c"
_BOM = "\ufeff"
_BIDI = ("\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
         "\u2066", "\u2067", "\u2068", "\u2069", "\u200e", "\u200f")
_VS_RANGE = [(0xfe00, 0xfe0f), (0xe0100, 0xe01ef)]
_PUA_RANGES = [(0xe000, 0xf8ff), (0xf0000, 0xffffd), (0x100000, 0x10fffd)]
_ARABIC = [(0x0600, 0x06ff), (0x0750, 0x077f), (0xfb50, 0xfdff), (0xfe70, 0xfeff)]
_INDIC = [(0x0900, 0x097f), (0x0980, 0x09ff), (0x0a00, 0x0a7f), (0x0a80, 0x0aff),
          (0x0b00, 0x0b7f), (0x0b80, 0x0bff), (0x0c00, 0x0c7f), (0x0c80, 0x0cff),
          (0x0d00, 0x0d7f), (0x0d80, 0x0dff), (0x1b00, 0x1b7f), (0xa800, 0xa82f)]
_EMOJI_RANGES = [(0x1f300, 0x1faff), (0x2600, 0x27bf), (0x2190, 0x21ff), (0x2b00, 0x2bff)]


def _in_ranges(ch, ranges):
    o = ord(ch)
    for lo, hi in ranges:
        if lo <= o <= hi:
            return True
    return False


def _is_emoji(ch):
    if _in_ranges(ch, _EMOJI_RANGES):
        return True
    return unicodedata.category(ch) in ("Sk", "So") and ord(ch) >= 0x1F000


def _is_connect_script(ch):
    return _in_ranges(ch, _ARABIC) or _in_ranges(ch, _INDIC)


def _is_vs(ch):
    return _in_ranges(ch, _VS_RANGE)


def clean_invisible(text, enabled=True):
    """脚本感知的不可见字符清理。返回 {"text", "stats": {"removed":..., "kept":...}}。"""
    if text is None:
        return {"text": "", "stats": {"removed": {}, "kept": {}}}
    if not enabled:
        return {"text": str(text), "stats": {"removed": {}, "kept": {}}}
    t = str(text)
    removed = {"zwsp": 0, "bom": 0, "bidi": 0, "pua": 0, "vs": 0, "other": 0}
    kept = {"zwj": 0, "zwnj": 0, "vs": 0}
    out = []
    n = len(t)
    for i, ch in enumerate(t):
        o = ord(ch)
        if ch == _ZWSP:
            removed["zwsp"] += 1
            continue
        if ch == _BOM:
            removed["bom"] += 1
            continue
        if ch in _BIDI:
            removed["bidi"] += 1
            continue
        if _in_ranges(ch, _PUA_RANGES):
            removed["pua"] += 1
            continue
        if ch == _ZWJ:
            prev = t[i - 1] if i > 0 else ""
            nxt = t[i + 1] if i + 1 < n else ""
            if _is_emoji(prev) or _is_emoji(nxt) or _is_connect_script(prev) or _is_connect_script(nxt):
                kept["zwj"] += 1
                out.append(ch)
            else:
                removed["other"] += 1
            continue
        if ch == _ZWNJ:
            prev = t[i - 1] if i > 0 else ""
            nxt = t[i + 1] if i + 1 < n else ""
            if _is_connect_script(prev) or _is_connect_script(nxt):
                kept["zwnj"] += 1
                out.append(ch)
            else:
                removed["other"] += 1
            continue
        if _is_vs(ch):
            prev = t[i - 1] if i > 0 else ""
            if ch == "\ufe0f" and (_is_emoji(prev) or _in_ranges(prev, _EMOJI_RANGES)):
                kept["vs"] += 1
                out.append(ch)
            elif ch != "\ufe0f":
                removed["vs"] += 1
            else:
                kept["vs"] += 1
                out.append(ch)
            continue
        if o in (0x2060, 0x2061, 0x2062, 0x2063, 0x2064):
            removed["other"] += 1
            continue
        out.append(ch)
    return {"text": "".join(out), "stats": {"removed": removed, "kept": kept}}


# ---------------------------------------------------------------------------
# 乱码检测 / 手动预览修复（只警告，不自动改正文）
# ---------------------------------------------------------------------------
def _load_ops():
    try:
        import shuge_ops as OPS
        return OPS
    except Exception:
        return None


_COMMON_CJK = set(
    "的一是在不了有和人这中大为上个国我以要他时来用们生到作地于出就分对成会可主发年动同工也能下过子说产种面而方后多定行学法所民得经十三之进着等部度家电力里如水化高自二理起小物现实加量都两体制机当使点从业本去把性好应开它合还因由其些然前外天政四日那社义事平形相全表间样与关各重新线内数正心反你明看原又么利比或但质气第向道命此变条只没结解问意建月公无系军很情者最立代想已通并提直题党程展五果料象员革位入常文总次品式活设及管特件长求老头基资边流路级少图山统接知较将组见计别她手角期根论运农指几九区强放决西被干做必战先回则任取据处队南给色光门即保治北造百规热领七海口东导器压志世金增争济阶油思术极交受联什认六共权收证改清己美再采转更单风切打白教速花带安场身车例真务具万每目至达走积示议声报斗完类八离华名确才科张信马节话米整空元况今集温传土许步群广石记需段研界拉林律叫且究观越织装影算低持音众书布复容儿须际商非验连断深难近矿千周委素技备半办青省列习响约支般史感劳便团往酸历市克何除消构府称太准精值号率族维划选标写存候毛亲快效斯院查江型眼王按格养易置派层片始却专状育厂京识适属圆包火住调满县局照参红细引听该铁价严龙飞"
)


def _encoding_score(text, enc):
    """对一次严格解码结果打分：替换符/控制符越少、常用字与目标文字越匹配越高。"""
    if not text:
        return 0.1
    n = float(len(text))
    bad = sum(1 for ch in text if ch == "\ufffd" or (ord(ch) < 32 and ch not in "\n\r\t"))
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    common = sum(1 for ch in text if ch in _COMMON_CJK)
    kana = sum(1 for ch in text if "\u3040" <= ch <= "\u30ff")
    hangul = sum(1 for ch in text if "\uac00" <= ch <= "\ud7af")
    latin = sum(1 for ch in text if " " <= ch <= "~")
    if enc in ("shift_jis", "euc_jp", "cp932"):
        good = kana * 1.2 + cjk * 0.1 + latin * 0.25
    elif enc in ("euc_kr", "cp949"):
        good = hangul * 1.2 + cjk * 0.08 + latin * 0.2
    elif enc in ("gb18030", "big5"):
        good = common * 1.0 + cjk * 0.08 + latin * 0.2
    else:
        good = latin + common + cjk * 0.5
    return round(max(0.0, min(0.99, (good / n) - (bad / n) * 5.0)), 3)


def detect_encoding_candidates(data):
    """纯标准库编码候选评分：BOM 优先，其余按严格解码 + 语言字符分布打分；不依赖第三方库。"""
    candidates = []
    raw = data if isinstance(data, (bytes, bytearray)) else None
    if raw:
        raw = bytes(raw[:200000])
        if raw[:3] == b"\xef\xbb\xbf":
            candidates = [{"encoding": "utf-8-sig", "confidence": 0.99}]
        elif raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
            candidates = [{"encoding": "utf-16", "confidence": 0.95}]
        else:
            for enc in ("utf-8", "gb18030", "big5", "shift_jis", "euc_jp", "euc_kr", "cp949", "cp932"):
                try:
                    text = raw.decode(enc)
                except (UnicodeDecodeError, LookupError):
                    continue
                candidates.append({"encoding": enc, "confidence": _encoding_score(text, enc)})
            candidates.sort(key=lambda c: -c["confidence"])
            # UTF-8 成功且无替换符时优先保留；其余仅留前 4 个候选
            candidates = candidates[:4]
    return {"engine": "heuristic", "candidates": candidates}


def diagnose_encoding(text, data=None):
    """统计替换字符 / 控制符 / 私用区 / 可疑 mojibake 比例，返回警告级别。只警告不改正文。"""
    t = str(text or "")
    if not t:
        return {"level": "ok", "kind": "empty", "ratio": 0.0, "message": "", "can_switch_encoding": True}
    total = len(t)
    fffd = t.count("\ufffd") / total
    ctrl = sum(1 for ch in t if ord(ch) < 32 and ch not in "\n\r\t") / total
    pua = sum(1 for ch in t if _in_ranges(ch, _PUA_RANGES)) / total
    moji = {"count": 0, "samples": [], "types": []}
    ops = _load_ops()
    if ops is not None:
        try:
            moji = ops.detect_mojibake(t)
        except Exception:
            moji = {"count": 0, "samples": [], "types": []}
    moji_ratio = min(1.0, moji.get("count", 0) / max(1, total / 20))
    warn = fffd > 0.005 or ctrl > 0.02 or moji.get("count", 0) > 0 or pua > 0.02
    level = "warn" if warn else "ok"
    kind = "mojibake" if moji.get("count") else ("replacement_char" if fffd > 0.005 else "ok")
    msg = ""
    if warn:
        parts = []
        if fffd > 0.005:
            parts.append("替换字符占比 %.1f%%" % (fffd * 100))
        if moji.get("count"):
            parts.append("检测到常见乱码特征（%s）" % "、".join(moji.get("types") or ["未知"]))
        if pua > 0.02:
            parts.append("私用区字符偏多")
        msg = "正文可能存在乱码，可在阅读界面手动切换编码；原文不会被自动改写。" + "（" + "，".join(parts) + "）"
    res = {
        "level": level, "kind": kind, "ratio": round(max(fffd, moji_ratio, pua), 4),
        "message": msg, "can_switch_encoding": True,
        "fffd_ratio": round(fffd, 4), "ctrl_ratio": round(ctrl, 4), "pua_ratio": round(pua, 4),
        "mojibake": moji,
    }
    if data is not None:
        res["candidates"] = detect_encoding_candidates(data)
    return res


def _score_repair(s):
    if not s:
        return -1.0
    score = 0.0
    n = len(s)
    score -= s.count("\ufffd") * 20
    printable = sum(1 for ch in s if ch.isprintable() or ch in "\n\r\t ")
    score += printable / n * 10
    score += sum(1 for ch in s if "\u4e00" <= ch <= "\u9fff") * 0.5
    ops = _load_ops()
    if ops is not None:
        try:
            score -= ops.detect_mojibake(s).get("count", 0) * 3
        except Exception:
            pass
    return score


def repair_mojibake_preview(text):
    """手动修复预览：常见多层 mojibake 回环解码；高置信且评分明显提高才给候选。"""
    t = str(text or "")
    before = t
    if not t.strip():
        return {"changed": False, "before": t, "after": t, "steps": [], "warnings": ["文本为空"]}
    best = t
    best_score = _score_repair(t)
    encoders = ("latin-1", "cp1252")
    decoders = ("utf-8", "gb18030", "big5", "shift_jis", "euc_kr", "euc_jp")
    layered = []
    for enc in encoders:
        try:
            raw = t.encode(enc, "replace")
        except Exception:
            continue
        for dec in decoders:
            try:
                cand = raw.decode(dec, "strict")
            except Exception:
                continue
            layered.append((_score_repair(cand), enc, dec, cand))
    layered.sort(key=lambda x: -x[0])
    warnings = []
    steps = []
    if layered and layered[0][0] > best_score + 2.0:
        sc, enc, dec, cand = layered[0]
        best = cand
        steps = [{"from": enc, "to": dec, "confidence": round(min(0.95, sc / 50), 2),
                  "note": "字节按 %s 误解为 %s，回环解码" % (enc, dec)}]
        for enc2 in encoders:
            try:
                raw2 = cand.encode(enc2, "replace")
            except Exception:
                continue
            for dec2 in decoders:
                try:
                    cand2 = raw2.decode(dec2, "strict")
                except Exception:
                    continue
                sc2 = _score_repair(cand2)
                if sc2 > sc + 2.0:
                    layered.append((sc2, enc2, dec2, cand2))
        layered.sort(key=lambda x: -x[0])
        if layered[0][0] > sc + 2.0:
            sc, enc2, dec2, best = layered[0]
            steps.append({"from": enc2, "to": dec2, "confidence": round(min(0.95, sc / 50), 2),
                          "note": "第二层回环解码"})
    changed = best != t and _score_repair(best) > best_score + 2.0
    if not changed:
        warnings.append("未发现高置信乱码修复候选，已保留原文")
    return {"changed": changed, "before": before, "after": best if changed else before,
            "steps": steps if changed else [], "warnings": warnings}


# ---------------------------------------------------------------------------
# 防绕过归一化（shadow 文本 + 原文索引映射，Unicode 安全）
# ---------------------------------------------------------------------------
def _normalize_char(ch, bypass, ignore_case):
    out = ch
    if ignore_case:
        out = out.lower()
    if bypass.get("leetspeak") and out in _LEET_MAP:
        out = _LEET_MAP[out]
    return out


def _shadow(text, bypass, ignore_case):
    """生成 shadow 匹配串与索引映射 map[i]=原文下标。压缩重复字符在映射层折叠。"""
    if not bypass.get("ignore_punct") and not bypass.get("compress_repeat") and not bypass.get("leetspeak"):
        if ignore_case:
            return text.lower(), list(range(len(text)))
        return text, list(range(len(text)))
    shadow = []
    idx_map = []
    prev_sh = None
    for i, ch in enumerate(text):
        if bypass.get("ignore_punct") and _PUNCT_CLASS.match(ch):
            continue
        sh = _normalize_char(ch, bypass, ignore_case)
        if bypass.get("compress_repeat") and prev_sh == sh:
            continue
        prev_sh = sh
        shadow.append(sh)
        idx_map.append(i)
    return "".join(shadow), idx_map


def _map_shadow_interval(idx_map, s, e):
    if not idx_map:
        return s, e
    os_ = idx_map[s] if s < len(idx_map) else idx_map[-1]
    oe = idx_map[e - 1] + 1 if e - 1 < len(idx_map) else (idx_map[-1] + 1)
    return os_, max(os_ + 1, oe)


# ---------------------------------------------------------------------------
# AC 自动机
# ---------------------------------------------------------------------------
class _Node:
    __slots__ = ("children", "fail", "out")

    def __init__(self):
        self.children = {}
        self.fail = None
        self.out = []


class _Automaton:
    def __init__(self, patterns, ignore_case):
        self.root = _Node()
        self.ic = ignore_case
        for pat, rule in patterns:
            key = pat.lower() if ignore_case else pat
            node = self.root
            for ch in key:
                node = node.children.setdefault(ch, _Node())
            node.out.append((pat, rule))
        queue = []
        for child in self.root.children.values():
            child.fail = self.root
            queue.append(child)
        while queue:
            node = queue.pop(0)
            for ch, child in node.children.items():
                f = node.fail
                while f is not None and ch not in f.children:
                    f = f.fail
                child.fail = f.children[ch] if f and ch in f.children else self.root
                child.out.extend(child.fail.out)
                queue.append(child)

    def scan(self, text):
        hits = []
        if not text:
            return hits
        key = text.lower() if self.ic else text
        node = self.root
        i = 0
        n = len(text)
        while i < n:
            ch = key[i]
            while node is not None and ch not in node.children:
                node = node.fail
            if node is None:
                node = self.root
                i += 1
                continue
            node = node.children[ch]
            if node.out:
                pat, rule = max(node.out, key=lambda o: len(o[0]))
                start = i + 1 - len(pat)
                hits.append((max(0, start), i + 1, pat, rule))
            i += 1
        return hits


def _is_word_char(ch):
    if not ch:
        return False
    o = ord(ch)
    if ch.isalnum() or ch == "_":
        return True
    return 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF


def _is_ascii_word_char(ch):
    return bool(ch) and ch.isascii() and (ch.isalnum() or ch == "_")


def _word_boundary(text, start, end, pat=""):
    """整词边界：仅约束英文/数字整词（CJK 相邻不阻挡，中文整词按命中+白名单/预览控制）。"""
    left = text[start - 1] if start > 0 else ""
    right = text[end] if end < len(text) else ""
    if pat:
        if pat[0] and _is_ascii_word_char(pat[0]) and _is_ascii_word_char(left):
            return False
        if pat[-1] and _is_ascii_word_char(pat[-1]) and _is_ascii_word_char(right):
            return False
        return True
    if _is_ascii_word_char(left) or _is_ascii_word_char(right):
        return False
    return True


# ---------------------------------------------------------------------------
# 规则集编译缓存（按 ruleset_hash；同一 hash 第二次请求不重建）
# ---------------------------------------------------------------------------
def _compile_ruleset(ctx, target):
    """返回 (standard_rules, anti_rules, compiled_regex, cache_hit)。结果按 hash 缓存。"""
    rh = ctx["hash"] + "|" + target
    with _LOCK:
        cached = _RULESETS.get(rh)
        if cached is not None:
            _RULESETS.move_to_end(rh)
            return cached["standard"], cached["anti"], cached["compiled"], True
    standard, anti, compiled = [], [], []
    for r in ctx["rules"]:
        if not _target_ok(r, target):
            continue
        mt = r["match"].get("type", "literal")
        if mt == "regex":
            try:
                compiled.append((r, re.compile(r["match"].get("pattern", ""), re.M)))
            except Exception:
                ctx["warnings"].append("正则规则「%s」编译失败，已跳过" % r["name"])
        elif r["match"].get("match_mode") == "anti_bypass":
            anti.append(r)
        else:
            standard.append(r)
    with _LOCK:
        _RULESETS[rh] = {"standard": standard, "anti": anti, "compiled": compiled}
        while len(_RULESETS) > _RULESETS_MAX:
            _RULESETS.popitem(last=False)
    return standard, anti, compiled, False


def _target_ok(rule, target):
    t = rule.get("target") or "all"
    return t == "all" or t == target


# ---------------------------------------------------------------------------
# 命中收集（白名单最终优先；Unicode 安全 span 映射回原文）
# ---------------------------------------------------------------------------
def _whitelist_spans(text, wl):
    """预计算白名单词在原文中的所有区间；与命中区间重叠即最终优先不处理。"""
    spans = []
    low = text.lower()
    for w in wl or []:
        if not w:
            continue
        start = 0
        while True:
            k = text.find(w, start)
            if k < 0:
                break
            spans.append((k, k + len(w)))
            start = k + max(1, len(w))
        if w.lower() != w:
            start = 0
            lw = w.lower()
            while True:
                k = low.find(lw, start)
                if k < 0:
                    break
                spans.append((k, k + len(lw)))
                start = k + max(1, len(lw))
    return spans


def _in_whitelist(text, s, e, wl, wl_spans=None):
    seg = text[s:e]
    seg_l = seg.lower()
    for w in wl:
        if not w:
            continue
        if w in seg or w.lower() in seg_l:
            return True
    for ws, we in (wl_spans or []):
        if not (e <= ws or s >= we):
            return True
    return False


def _select_hits(text, ctx, target):
    standard, anti, compiled, _hit = _compile_ruleset(ctx, target)
    wl = ctx["whitelist"]
    hits = []

    # standard：AC 单遍最长匹配
    if standard:
        ic = any(r["match"].get("ignore_case", False) for r in standard)
        auto = _Automaton([(r["match"]["pattern"], r) for r in standard], ic)
        for s, e, pat, rule in auto.scan(text):
            if rule["match"]["type"] == "word" and not _word_boundary(text, s, e, pat):
                continue
            hits.append({"rule": rule, "start": s, "end": e, "pat": pat})

    # anti_bypass：shadow 归一化匹配，再映射回原文区间
    for r in anti:
        bypass = r["match"].get("bypass") or {}
        ic = r["match"].get("ignore_case", False)
        shadow, idx_map = _shadow(text, bypass, ic)
        pat_sh, _ = _shadow(r["match"].get("pattern", ""), bypass, ic)
        if not pat_sh:
            continue
        low_sh = shadow.lower() if ic else shadow
        low_pat = pat_sh.lower() if ic else pat_sh
        start = 0
        while True:
            k = low_sh.find(low_pat, start)
            if k < 0:
                break
            os_, oe_ = _map_shadow_interval(idx_map, k, k + len(pat_sh))
            hits.append({"rule": r, "start": os_, "end": oe_, "pat": text[os_:oe_]})
            start = k + max(1, len(low_pat))

    # 正则规则：独立小批量顺序处理，单规则报错隔离
    for r, rx in compiled:
        if not _target_ok(r, target):
            continue
        try:
            for m in rx.finditer(text):
                s, e = m.start(), m.end()
                if e > s:
                    hits.append({"rule": r, "start": s, "end": e, "pat": m.group(0)})
        except Exception:
            ctx["warnings"].append("正则规则「%s」执行出错，已隔离跳过" % r["name"])

    # 白名单最终优先：命中区间与白名单词任意出现区间重叠即丢弃（含白名单比命中更长的情况）
    wl_spans = _whitelist_spans(text, wl)
    hits = [h for h in hits if not _in_whitelist(text, h["start"], h["end"], wl, wl_spans)]
    # 互不重叠：按规则顺序 + 起点排序
    hits.sort(key=lambda h: (h["rule"].get("order", 0), h["start"]))
    occupied = []
    selected = []
    for h in hits:
        if any(not (h["end"] <= os_ or h["start"] >= oe) for os_, oe in occupied):
            continue
        occupied.append((h["start"], h["end"]))
        selected.append(h)
    return selected


def _summarize_hits(hits):
    by = {}
    for h in hits:
        r = h["rule"]
        rid = r.get("id", "")
        by.setdefault(rid, {"rule": r, "count": 0, "examples": []})
        by[rid]["count"] += 1
        pat = str(h.get("pat") or "")[:60]
        if pat and pat not in by[rid]["examples"] and len(by[rid]["examples"]) < 5:
            by[rid]["examples"].append(pat)
    return [{"rule_id": r.get("id", ""), "name": r.get("name", ""), "count": v["count"],
             "examples": v["examples"],
             "action": (r.get("action") or {}).get("type", "delete"), "target": r.get("target", "all")}
            for r, v in [(x["rule"], x) for x in by.values()]]


# ---------------------------------------------------------------------------
# 文本净化
# ---------------------------------------------------------------------------
def _apply_hits(text, hits, ctx):
    """按原文区间 delete/replace/remove_line；detection_only 不改文本。返回 (new_text, map)。
    所有操作先在原文字符坐标上结算，再逆序一次性应用，避免整行删除与行内删除互相错位。"""
    if not hits:
        return text, []
    def _act_type(r):
        return (r.get("action") or {}).get("type", "delete")
    # 1) 整行删除：合并到行区间；保护图片/分节符/表格等分隔行
    line_ops = {}
    for h in hits:
        if _act_type(h["rule"]) != "remove_line":
            continue
        ls = text.rfind("\n", 0, h["start"]) + 1
        le = text.find("\n", h["end"])
        if le < 0:
            le = len(text)
        line_text = text[ls:le]
        if re.search(r"<img|<table|===|---|\*\*\*", line_text, re.I):
            continue
        line_ops.setdefault((ls, le), h["rule"])
    # 2) 行内 delete/replace：若落入被整行删除的范围则由整行删除接管
    ops = []
    for (ls, le), rule in line_ops.items():
        ops.append({"kind": "line", "s": ls, "e": le, "repl": "", "rule": rule})
    for h in hits:
        act = _act_type(h["rule"])
        if act in ("remove_line", "detection_only"):
            continue
        hs, he = h["start"], h["end"]
        if any(ls <= hs and he <= le for (ls, le) in line_ops):
            continue
        repl = (h["rule"].get("action") or {}).get("replacement", "") if act == "replace" else ""
        ops.append({"kind": "edit", "s": hs, "e": he, "repl": repl, "rule": h["rule"], "act": act})
    ops.sort(key=lambda o: (o["s"], o["e"]), reverse=True)
    # 防止跨区间重叠（理论上 hits 已不重叠；整行与行内可能部分重叠）
    filtered = []
    for o in ops:
        if any(not (o["e"] <= f["s"] or o["s"] >= f["e"]) for f in filtered):
            continue
        filtered.append(o)
    out = text
    map_entries = []
    for o in filtered:
        s, e = o["s"], o["e"]
        out = out[:s] + o["repl"] + out[e:]
        r = o["rule"]
        act = "remove_line" if o["kind"] == "line" else o["act"]
        map_entries.append({
            "rule_id": r.get("id", ""), "rule_name": r.get("name", ""), "action": act,
            "target": r.get("target", "all"), "start": s, "end": e,
            "orig_len": e - s, "out_len": len(o["repl"]),
            "matched": text[s:e][:80],
            "para": text.count("\n", 0, s),
        })
    # detection_only 命中也进 map（span / 计数），但不动文本
    for h in hits:
        if _act_type(h["rule"]) == "detection_only":
            r = h["rule"]
            map_entries.append({
                "rule_id": r.get("id", ""), "rule_name": r.get("name", ""), "action": "detection_only",
                "target": r.get("target", "all"), "start": h["start"], "end": h["end"],
                "orig_len": h["end"] - h["start"], "out_len": 0,
                "matched": text[h["start"]:h["end"]][:80],
                "para": text.count("\n", 0, h["start"]),
            })
    out = PUNCT_COLLAPSE_RE.sub(r"\1", out)
    if line_ops:
        out = re.sub(r"\n{3,}", "\n\n", out)
    map_entries.sort(key=lambda m: m["start"])
    return out, map_entries


def purify_text(text, ctx=None, target="body"):
    """纯文本净化（展示用；原文不改）。返回 {text, hits, warnings, rules_hash, map, changed}。"""
    t = "" if text is None else str(text)
    if ctx is None:
        ctx = build_ctx(None)
    base = {"rules_hash": ctx.get("hash"), "hits": [], "warnings": list(ctx.get("warnings") or []),
            "map": [], "changed": False, "target": target}
    if not ctx.get("active") or not t:
        base["text"] = t
        return base
    hits = _select_hits(t, ctx, target)
    if not hits:
        base["text"] = t
        return base
    out, map_entries = _apply_hits(t, hits, ctx)
    base.update({"text": out, "map": map_entries, "changed": out != t, "hits": _summarize_hits(hits)})
    return base


# ---------------------------------------------------------------------------
# HTML 净化（同一段落内跨内联标签匹配；保留标签/图片/表格/href；空壳段移除）
# ---------------------------------------------------------------------------
def _tokenize(html):
    return [(m.group(1) or "", m.group(2) or "") for m in _TAG_TOKEN_RE.finditer(html or "")]


def _block_kind(tag):
    m = re.match(r"<\s*/?(\w+)", tag or "", re.I)
    return m.group(1).lower() if m else ""


def _inner_text(tokens):
    return "".join(t for t, _tag in tokens)


def _rebuild_inner(tokens, removed_intervals):
    if not removed_intervals:
        return "".join(tok + tag for tok, tag in tokens)
    spans = []
    pos = 0
    for tok, tag in tokens:
        spans.append([pos, pos + len(tok), tok, tag])
        pos += len(tok)
    for s, e, repl in sorted(removed_intervals, key=lambda x: x[0], reverse=True):
        new_spans = []
        for sp, ep, tok, tag in spans:
            if ep <= s or sp >= e:
                new_spans.append([sp, ep, tok, tag])
                continue
            left = tok[:max(0, s - sp)]
            right = tok[max(0, e - sp):]
            new_spans.append([sp, sp + len(left), left, tag])
            if repl:
                new_spans.append([sp + len(left), sp + len(left) + len(repl), repl, ""])
            if right:
                new_spans.append([ep - len(right), ep, right, tag])
        spans = new_spans
    return "".join(tok + tag for _, _, tok, tag in spans)


def _strip_tags_text(html):
    return re.sub(r"<[^>]+>", "", html or "")


def _group_blocks(tokens):
    """把 token 流按块级标签成对分组：(kind, tag, open_tag, inner_tokens, close_tag)。"""
    groups = []
    i = 0
    n = len(tokens)
    while i < n:
        tok, tag = tokens[i]
        if tag:
            kind = _block_kind(tag)
            if kind in _BLOCK_TAGS and not tag.startswith("</"):
                depth = 1
                j = i + 1
                inner = []
                close_tag = ""
                while j < n and depth > 0:
                    t2, g2 = tokens[j]
                    if g2:
                        k2 = _block_kind(g2)
                        if k2 == kind and g2.startswith("</"):
                            depth -= 1
                            if depth == 0:
                                close_tag = g2
                                j += 1
                                break
                        elif k2 == kind:
                            depth += 1
                    if depth > 0:
                        inner.append((t2, g2))
                    j += 1
                groups.append(("block", kind, tag, inner, close_tag))
                i = j
                continue
        groups.append(("raw", "", "", [(tok, tag)], ""))
        i += 1
    return groups


def purify_html(html, ctx=None, target="body"):
    """HTML 片段净化：块内跨内联标签匹配；删除命中后清理变空的段落外壳。"""
    h = "" if html is None else str(html)
    if ctx is None:
        ctx = build_ctx(None)
    base = {"html": h, "hits": [], "warnings": list(ctx.get("warnings") or []),
            "rules_hash": ctx.get("hash"), "map": [], "changed": False, "target": target}
    if not ctx.get("active") or not h:
        return base

    tokens = _tokenize(h)
    groups = _group_blocks(tokens)
    out_parts = []
    all_map = []

    def _process_inner(toks):
        plain = _inner_text(toks)
        if not plain.strip():
            return "".join(t + g for t, g in toks), [], plain
        hits = _select_hits(plain, ctx, target)
        if not hits:
            return "".join(t + g for t, g in toks), [], plain
        removals = []
        local_map = []
        for hh in hits:
            act = hh["rule"]["action"]["type"]
            repl = hh["rule"]["action"].get("replacement", "") if act == "replace" else ""
            if act != "detection_only":
                removals.append((hh["start"], hh["end"], repl))
            local_map.append({
                "rule_id": hh["rule"].get("id", ""), "rule_name": hh["rule"].get("name", ""), "action": act,
                "target": hh["rule"].get("target", "all"), "start": hh["start"], "end": hh["end"],
                "orig_len": hh["end"] - hh["start"], "out_len": len(repl),
            })
        return _rebuild_inner(toks, removals), local_map, plain

    for kind, btag, open_tag, inner, close_tag in groups:
        if kind == "raw":
            out_parts.append("".join(t + g for t, g in inner))
            continue
        rebuilt, local_map, plain = _process_inner(inner)
        all_map.extend(local_map)
        visible = _strip_tags_text(rebuilt).strip()
        if not visible:
            # 空壳段落外壳整体移除；图片/表格/链接块保留
            if re.search(r"<img|<table|<a\b", rebuilt, re.I):
                out_parts.append(open_tag + rebuilt + close_tag)
            continue
        out_parts.append(open_tag + rebuilt + close_tag)

    result = "".join(out_parts)
    # 嵌套块内的空壳也清理（保留带图片/表格/链接的容器）
    for _ in range(3):
        result = re.sub(r"<(p|div|span|em|strong|b|i|u|a)(\b[^>]*)>\s*</\1>", "", result, flags=re.I)
    result = re.sub(r"(<p[^>]*>\s*</p>\s*){2,}", "", result, flags=re.I)
    result = re.sub(r"(<br\s*/?>\s*){3,}", "<br/>", result, flags=re.I)
    by = {}
    for m in all_map:
        by.setdefault(m["rule_id"], {"rule_id": m["rule_id"], "name": m["rule_name"],
                                      "count": 0, "action": m["action"], "target": m.get("target", "all")})
        by[m["rule_id"]]["count"] += 1
    base.update({"html": result, "map": all_map, "hits": list(by.values()), "changed": result != h})
    return base


# ---------------------------------------------------------------------------
# 常见污染候选扫描（只建议 + 示例 + 命中数；默认不启用、不自动加规则）
# ---------------------------------------------------------------------------
_CANDIDATE_PATTERNS = [
    {"kind": "url_line", "target": "body", "label": "网址行",
     "rx": re.compile(r"https?://|www\.|ftp://", re.I)},
    {"kind": "email_line", "target": "body", "label": "邮箱行",
     "rx": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}")},
    {"kind": "symbol_sep", "target": "body", "label": "纯符号分隔行",
     "rx": re.compile(r"^\s*[_—\-=·*☆★◇◆▪▸▶|#~]{3,}\s*$")},
    {"kind": "promo_line", "target": "body", "label": "章末求收藏/月票/催更类残句",
     "rx": re.compile(r"求收藏|求月票|求订阅|求推荐|求点击|催更|加更|收藏本书|本章未完|未完待续|后续在|作者的话|新书求|票票|打赏")},
    {"kind": "fullwidth_title", "target": "title", "label": "含全角数字的标题",
     "rx": re.compile(r"[０-９]")},
]


def scan_candidates(uid, bid):
    """扫描原书正文/标题，返回候选模板（不含预置敏感词）。不写入配置。"""
    text = _book_chapter_text(uid, bid, 0) if CORE else ""
    title = ""
    if CORE is not None and bid:
        try:
            conn = CORE.db()
            try:
                b = CORE.get_book(conn, bid, uid)
            finally:
                conn.close()
            if b:
                title = str(b.get("title") or b.get("name") or "")
        except Exception:
            title = ""
    candidates = []
    body_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for spec in _CANDIDATE_PATTERNS:
        examples = []
        count = 0
        pool = [title] if spec["target"] == "title" else body_lines
        for ln in pool:
            if spec["rx"].search(ln):
                count += 1
                if len(examples) < 5:
                    examples.append(ln[:60])
        if count:
            candidates.append({
                "kind": spec["kind"], "label": spec["label"], "target": spec["target"],
                "count": count, "examples": examples,
                "suggested_rule": {"name": spec["label"], "target": spec["target"],
                                    "match": {"type": "contains", "pattern": examples[0] if examples else "",
                                              "ignore_case": False, "match_mode": "standard",
                                              "bypass": {"ignore_punct": False, "compress_repeat": False, "leetspeak": False}},
                                    "action": {"type": "delete", "replacement": ""}},
            })
    return {"book_id": bid, "candidates": candidates, "note": "候选仅为建议，需预览确认后一键加入，不会自动生效。"}


# ---------------------------------------------------------------------------
# 试算 / 导入 / 导出
# ---------------------------------------------------------------------------
def test_preview(uid, body):
    """POST /api/purify/test：试算预览，返回 diff / 命中数 / 耗时 / 正则确认令牌。"""
    body = body if isinstance(body, dict) else {}
    text = body.get("text")
    bid = str(body.get("book_id") or "").strip() or None
    chapter = body.get("chapter")
    target = str(body.get("target") or "body").strip()
    if target not in VALID_TARGET:
        target = "body"
    rules_override = body.get("rules")
    cfg = load_config(uid)
    if isinstance(rules_override, list):
        cfg = normalize_config({"enabled": True, "rules": rules_override,
                                "whitelist": cfg.get("whitelist"), "per_book": cfg.get("per_book")})
    t0 = time.time()
    ctx = build_ctx(uid, bid, cfg=cfg)
    if text is None and bid:
        text = _book_chapter_text(uid, bid, chapter) or ""
    text = str(text or "")
    res = purify_text(text, ctx, target=target)
    elapsed = round((time.time() - t0) * 1000, 1)
    diff = _diff_lines(text, res["text"])
    confirm_tokens = {}
    short_tokens = {}
    warnings = list(res["warnings"])
    seen_warn = set(warnings)
    def _w(msg):
        if msg not in seen_warn:
            seen_warn.add(msg); warnings.append(msg)
    for r in cfg.get("rules") or []:
        if r["match"]["type"] == "regex":
            confirm_tokens[r["id"]] = _regex_token(r["match"]["pattern"])
        risk = short_risk(r["match"]["pattern"], r["match"]["type"])
        if risk:
            short_tokens[r["id"]] = _short_token(r["match"]["pattern"])
            if risk == "high" and r.get("enabled"):
                _w("规则「%s」为单字/超短词，易误伤普通正文，请确认预览或改用整词/白名单" % r.get("name"))
            elif risk == "warn" and r.get("enabled"):
                _w("规则「%s」较短，易误伤，请检查命中示例并配合白名单" % r.get("name"))
    before_len = len(text)
    after_len = len(res["text"])
    removed_chars = max(0, before_len - after_len)
    delete_ratio = round((removed_chars / before_len), 4) if before_len else 0.0
    before_lines = max(1, len(text.splitlines()))
    after_lines = max(1, len(res["text"].splitlines()))
    spans = res["map"]
    remove_line_map = [m for m in spans if m.get("action") == "remove_line"]
    removed_lines = max(0, before_lines - after_lines, len(remove_line_map))
    line_ratio = round(removed_lines / before_lines, 4)
    if remove_line_map:
        ex = "；".join((m.get("matched") or "").strip()[:30] for m in remove_line_map[:3])
        if line_ratio >= 0.2:
            _w("整行删除占比 %.1f%%（%d/%d 行），比例偏高，请确认命中示例：%s" % (line_ratio * 100, removed_lines, before_lines, ex))
        else:
            _w("含整行删除 %d 处（%d/%d 行，占 %.1f%%），示例：%s" % (len(remove_line_map), removed_lines, before_lines, line_ratio * 100, ex))
    if before_len and delete_ratio >= 0.3:
        _w("预计删除正文 %.1f%%（%d/%d 字），比例偏高，请检查规则是否过宽" % (delete_ratio * 100, removed_chars, before_len))
    # 短词/包含/防绕过提示（即使规则来自覆盖或尚未保存）
    for h in res["hits"]:
        r = next((x for x in (cfg.get("rules") or []) if x.get("id") == h.get("rule_id")), None)
        if r and r["match"]["type"] == "contains":
            _w("包含匹配「%s」命中 %d 次，范围较宽，建议确认示例或改整词" % (h.get("name") or h.get("rule_id"), h.get("count") or 0))
        elif r and r["match"].get("match_mode") == "anti_bypass":
            _w("防绕过规则「%s」命中 %d 次，请确认未误伤普通标点/重复" % (h.get("name") or h.get("rule_id"), h.get("count") or 0))
    stats = {"before_chars": before_len, "after_chars": after_len, "removed_chars": removed_chars,
             "delete_ratio": delete_ratio, "before_lines": before_lines, "after_lines": after_lines,
             "removed_lines": removed_lines, "line_delete_ratio": line_ratio,
             "hit_count": len(spans)}
    try:
        log_hits(uid, bid or "", target, res, source="test")
    except Exception:
        pass
    return {
        "ok": True, "output": res["text"], "diff": diff,
        "spans": spans, "stats": stats,
        "delete_ratio": delete_ratio, "removed_chars": removed_chars,
        "hit_count": len(spans), "hits": res["hits"],
        "warnings": warnings, "elapsed_ms": elapsed, "rules_hash": ctx["hash"],
        "confirm_tokens": confirm_tokens, "short_tokens": short_tokens,
    }


def _diff_lines(before, after):
    import difflib
    bl = before.splitlines() or [""]
    al = after.splitlines() or [""]
    diff = []
    for line in difflib.unified_diff(bl, al, lineterm="", n=1):
        if line.startswith("+++") or line.startswith("---") or line.startswith("@@"):
            continue
        if line.startswith("-"):
            diff.append({"type": "del", "text": line[1:]})
        elif line.startswith("+"):
            diff.append({"type": "ins", "text": line[1:]})
        else:
            diff.append({"type": "eq", "text": line[1:]})
    return diff[:200]


def _book_chapter_text(uid, bid, chapter):
    if CORE is None:
        return ""
    try:
        conn = CORE.db()
        try:
            b = CORE.get_book(conn, bid, uid)
        finally:
            conn.close()
        if not b:
            return ""
        full = os.path.join(CORE.LIB_DIR, *b["relpath"].split("/"))
        item = CORE.txt_get(bid, full)
        chs = item.get("chapters") or []
        idx = int(chapter) if chapter is not None else 0
        if idx < 0 or idx >= len(chs):
            return ""
        start = chs[idx][0]
        end = chs[idx + 1][0] if idx + 1 < len(chs) else len(item["text"])
        return item["text"][start:end]
    except Exception:
        return ""


def import_rules(uid, body):
    """POST /api/purify/import：自有 JSON/TXT + Legado purify JSON/TXT；报告 importable/needs_preview/unsupported。"""
    body = body if isinstance(body, dict) else {}
    fmt = str(body.get("format") or "auto").strip().lower()
    content = body.get("content")
    report = {"importable": [], "needs_preview": [], "unsupported": []}
    try:
        if isinstance(content, str):
            text = content
        else:
            text = json.dumps(content, ensure_ascii=False) if content is not None else ""
        parsed = None
        if fmt in ("auto", "json", "legado-json"):
            try:
                parsed = json.loads(text)
            except Exception:
                parsed = None
        if parsed is not None:
            added, report = _import_json(parsed, fmt)
        else:
            added, report = _import_txt(text, fmt)
    except ValueError as e:
        return {"ok": False, "report": report, "added": [], "error": str(e)}
    except Exception as e:
        return {"ok": False, "report": report, "added": [], "error": "解析失败：%s" % str(e)[:120]}
    return {"ok": True, "report": report, "added": len(added), "rules": added}


def _import_json(parsed, fmt):
    report = {"importable": [], "needs_preview": [], "unsupported": []}
    added = []
    raw_rules = []
    if isinstance(parsed, list):
        raw_rules = parsed
    elif isinstance(parsed, dict):
        for k in ("rules", "purifyRule", "purifyChapterName", "purifyContent", "rule", "purifyRules"):
            v = parsed.get(k)
            if isinstance(v, list):
                raw_rules.extend(v)
    for item in raw_rules:
        rule, note = _coerce_import_rule(item)
        if rule is None:
            report["unsupported"].append(note)
            continue
        if rule["match"]["type"] == "regex" or rule["action"]["type"] == "remove_line":
            rule["enabled"] = False
            report["needs_preview"].append(rule["name"])
        else:
            report["importable"].append(rule["name"])
        added.append(rule)
    return added, report


def _coerce_import_rule(item):
    if isinstance(item, str):
        return {"id": "", "name": item[:60], "group": "import", "enabled": True, "order": 0,
                "target": "all", "scope": {"type": SCOPE_GLOBAL, "book_id": ""},
                "match": {"type": "literal", "pattern": item, "ignore_case": False,
                          "match_mode": "standard", "bypass": {"ignore_punct": False, "compress_repeat": False, "leetspeak": False}},
                "action": {"type": "delete", "replacement": ""}}, None
    if not isinstance(item, dict):
        return None, "非对象条目已跳过"
    pat = str(item.get("pattern") or item.get("rule") or item.get("replacePattern") or "").strip()
    if not pat:
        return None, "缺少匹配规则"
    repl = str(item.get("replacement") or item.get("replaceTo") or item.get("replacementTo") or "")
    # Legado @js: 替换：不执行，列 unsupported
    if repl.lower().startswith("@js:") or str(item.get("replace")).lower().startswith("@js:"):
        return None, "「%s」为 @js: 脚本替换，不执行已跳过" % pat[:20]
    if item.get("script") or item.get("isJs"):
        return None, "脚本类规则不支持导入"
    atype = str(item.get("action") or item.get("actionType") or "delete").strip().lower()
    if atype in ("0", "del", "delete", "remove"):
        atype = "delete"
    elif atype in ("1", "replace"):
        atype = "replace"
    elif atype in ("remove_line", "line"):
        atype = "remove_line"
    else:
        atype = "delete"
    is_regex = bool(item.get("isRegex")) or item.get("type") == "regex"
    if not is_regex and any(c in pat for c in "\\[]()|+*?^$"):
        is_regex = True
    mtype = "regex" if is_regex else "literal"
    if mtype == "regex":
        try:
            lint_regex(pat)
        except ValueError as e:
            return None, "正则「%s」被预检拒绝：%s" % (pat[:20], e)
    # Legado scopeContent / scopeTitle -> target
    target = "all"
    if item.get("scopeTitle"):
        target = "title"
    elif item.get("scopeContent") is not False and not item.get("scopeTitle"):
        target = "body"
    if item.get("target") in VALID_TARGET:
        target = item["target"]
    return {"id": "", "name": str(item.get("name") or pat[:60])[:60],
            "group": str(item.get("group") or "import")[:40],
            "enabled": bool(item.get("isEnabled", True)), "order": int(item.get("order") or 0),
            "target": target, "scope": {"type": SCOPE_GLOBAL, "book_id": ""},
            "match": {"type": mtype, "pattern": pat, "ignore_case": bool(item.get("ignore_case")),
                      "match_mode": "standard",
                      "bypass": {"ignore_punct": False, "compress_repeat": False, "leetspeak": False}},
            "action": {"type": atype, "replacement": repl}}, None


def _import_txt(text, fmt):
    report = {"importable": [], "needs_preview": [], "unsupported": []}
    added = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("wl:") or line.lower().startswith("whitelist:"):
            report["importable"].append("白名单：" + line.split(":", 1)[1].strip())
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 2:
            atype, mtype, pat = parts[0], parts[1], parts[2]
            repl = parts[3] if len(parts) > 3 else ""
        else:
            atype, mtype, pat, repl = "delete", "literal", line, ""
        if mtype == "regex":
            try:
                lint_regex(pat)
            except ValueError as e:
                report["unsupported"].append("正则「%s」被拒绝：%s" % (pat[:20], e))
                continue
            added.append({"id": "", "name": pat[:60], "group": "import", "enabled": False, "order": 0,
                          "target": "all", "scope": {"type": SCOPE_GLOBAL, "book_id": ""},
                          "match": {"type": "regex", "pattern": pat, "ignore_case": False,
                                    "match_mode": "standard", "bypass": {"ignore_punct": False, "compress_repeat": False, "leetspeak": False}},
                          "action": {"type": atype, "replacement": repl}})
            report["needs_preview"].append(pat[:60])
        else:
            added.append({"id": "", "name": pat[:60], "group": "import", "enabled": True, "order": 0,
                          "target": "all", "scope": {"type": SCOPE_GLOBAL, "book_id": ""},
                          "match": {"type": mtype, "pattern": pat, "ignore_case": False,
                                    "match_mode": "standard", "bypass": {"ignore_punct": False, "compress_repeat": False, "leetspeak": False}},
                          "action": {"type": atype, "replacement": repl}})
            report["importable"].append(pat[:60])
    return added, report


def export_config(uid, fmt="json"):
    cfg = load_config(uid)
    if fmt == "txt":
        lines = ["# 星流书阁净化规则导出", "# 格式：action | match.type | pattern | replacement"]
        for r in cfg["rules"]:
            a = r["action"]["type"]
            m = r["match"]["type"]
            repl = r["action"].get("replacement", "")
            lines.append("%s | %s | %s | %s" % (a, m, r["match"]["pattern"], repl))
        for w in cfg["whitelist"]:
            lines.append("wl: %s" % w)
        return "\n".join(lines).encode("utf-8")
    payload = {"enabled": cfg["enabled"], "rules": cfg["rules"], "whitelist": cfg["whitelist"],
               "groups": cfg["groups"], "per_book": cfg["per_book"],
               "regex_confirmed": cfg.get("regex_confirmed") or {},
               "short_confirmed": cfg.get("short_confirmed") or {}}
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


# ---------------------------------------------------------------------------
# 净化版导出另存（EPUB/TXT）；结构校验失败回滚，原书 sha256 不变
# ---------------------------------------------------------------------------
def _sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def _validate_epub_zip(zbytes):
    """校验 EPUB 结构：mimetype 首项且未压缩、XML 可解析、标签平衡。返回 (ok, report)。"""
    import zipfile
    report = {"mimetype_ok": False, "xml_ok": True, "tag_balance_ok": True, "errors": []}
    try:
        zf = zipfile.ZipFile(__import__("io").BytesIO(zbytes))
    except Exception as e:
        report["errors"].append("ZIP 无法打开：%s" % str(e)[:80])
        return False, report
    names = zf.namelist()
    if names and names[0] == "mimetype":
        try:
            mt = zf.read("mimetype").decode("utf-8", "replace").strip()
            if mt == "application/epub+zip":
                report["mimetype_ok"] = True
        except Exception:
            pass
    else:
        report["errors"].append("mimetype 不是首项")
    try:
        import shuge_safety as SAFE
        xml_parts = [n for n in names if n.lower().endswith((".xhtml", ".html", ".htm", ".opf", ".ncx", ".xml"))]
        for n in xml_parts[:200]:
            data = zf.read(n)
            try:
                SAFE.xml_fromstring(data)
            except Exception as e:
                report["xml_ok"] = False
                report["errors"].append("XML 不可解析：%s（%s）" % (n, str(e)[:40]))
            # 标签平衡：本地名开闭计数（先剔除自闭合标签）
            text = data.decode("utf-8", "replace")
            no_self = re.sub(r"<[a-zA-Z][\w:-]*[^>]*/>", "", text)
            opens = re.findall(r"<([a-zA-Z][\w:-]*)", no_self)
            closes = re.findall(r"</([a-zA-Z][\w:-]*)>", no_self)
            from collections import Counter
            co, cc = Counter(x.lower() for x in opens), Counter(x.lower() for x in closes)
            for tag in set(co) | set(cc):
                if co[tag] != cc[tag] and tag not in ("br", "img", "meta", "link", "hr", "input", "col"):
                    report["tag_balance_ok"] = False
                    report["errors"].append("标签不平衡：%s（%s 开 / %s 闭）" % (tag, co[tag], cc[tag]))
    except Exception as e:
        report["errors"].append("校验异常：%s" % str(e)[:80])
    ok = report["mimetype_ok"] and report["xml_ok"] and report["tag_balance_ok"]
    return ok, report


def export_purified(uid, bid, fmt="epub"):
    """生成净化版另存字节；只读原书，不写回。校验失败返回 ok=False，原书不变。"""
    if CORE is None:
        return {"ok": False, "error": "引擎未初始化", "data": b"", "report": {}}
    conn = CORE.db()
    try:
        b = CORE.get_book(conn, bid, uid)
    finally:
        conn.close()
    if not b:
        return {"ok": False, "error": "书籍不存在", "data": b"", "report": {}}
    full = os.path.join(CORE.LIB_DIR, *b["relpath"].split("/"))
    with open(full, "rb") as f:
        src = f.read()
    source_sha = _sha256_bytes(src)
    ctx = build_ctx(uid, bid)

    ext = (b.get("ext") or "").lower()
    if ext in ("epub", "ibooks", "oebzip") or fmt == "epub":
        return _export_purified_epub(src, ctx, source_sha, b)
    # TXT / 纯文本类：净化正文后另存 UTF-8
    raw_text = src.decode("utf-8", "replace")
    res = purify_text(raw_text, ctx, target="body")
    data = res["text"].encode("utf-8")
    return {"ok": True, "data": data, "report": {"format": "txt", "changed": res["changed"],
            "hits": res["hits"], "source_sha256": source_sha}, "source_sha256": source_sha}


def _export_purified_epub(src, ctx, source_sha, book):
    import zipfile
    import io
    try:
        zin = zipfile.ZipFile(io.BytesIO(src))
    except Exception as e:
        return {"ok": False, "error": "原书 EPUB 无法打开：%s" % str(e)[:80], "data": b"",
                "report": {"source_sha256": source_sha}}
    buf = io.BytesIO()
    purify_count = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename.lower().endswith((".xhtml", ".html", ".htm")):
                try:
                    text = data.decode("utf-8", "replace")
                    res = purify_html(text, ctx, target="body")
                    if res["changed"]:
                        purify_count += 1
                    data = res["html"].encode("utf-8")
                except Exception:
                    pass
            if info.filename == "mimetype":
                zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
            else:
                zout.writestr(info, data)
    zbytes = buf.getvalue()
    ok, report = _validate_epub_zip(zbytes)
    if not ok:
        # 校验失败回滚：不输出净化版，原书字节未被触碰
        return {"ok": False, "error": "结构校验未通过，已回滚未导出", "data": b"",
                "report": report, "source_sha256": source_sha}
    report["format"] = "epub"
    report["purified_parts"] = purify_count
    report["source_sha256"] = source_sha
    return {"ok": True, "data": zbytes, "report": report, "source_sha256": source_sha}


# ---------------------------------------------------------------------------
# extapi 路由分发
# ---------------------------------------------------------------------------
def _is_guest(handler):
    return getattr(handler, "role", "") == "guest"


def _resync_vaccine_rules(uid):
    """若本地疫苗库有已安装包，保存个人规则后自动重新物化疫苗规则（只增删 vac: 规则）。"""
    try:
        import shuge_vaccine as VAC
        st = VAC._load_state(uid)
        if st.get("packs"):
            with VAC._LOCK:
                VAC._materialize(uid, st)
            return True
    except Exception:
        pass
    return False


def _err(handler, msg, http=400, code="SH-PURIFY-001"):
    handler.send_json({"error": msg, "message": msg, "code": code}, http)
    return True


def handle(handler, method, path, qs, body):
    if not isinstance(path, str) or not path.startswith("/api/purify/"):
        return False
    uid = getattr(handler, "uid", None) or 1
    sub = path[len("/api/purify/"):]

    if sub == "config":
        if method in ("GET", "HEAD"):
            cfg = load_config(uid)
            return handler.send_json({"config": cfg, "rules_hash": cfg["rules_hash"],
                                      "defaults": {"enabled": False}})
        if method in ("POST", "PUT"):
            if _is_guest(handler):
                return _err(handler, "访客账号只能阅读，不能修改净化规则", 403, "SH-PURIFY-002")
            try:
                saved = save_config(uid, body if isinstance(body, dict) else {})
                if _resync_vaccine_rules(uid):
                    resynced = load_config(uid)
                    resynced["warnings"] = (saved.get("warnings") or []) + [
                        "已自动重新应用本地疫苗库规则（优先级低于本地规则）"]
                    saved = resynced
            except ValueError as e:
                return _err(handler, str(e), 400)
            _oplog(uid, "purify_config", "净化规则配置已保存（%d 条规则）" % len(saved["rules"]))
            return handler.send_json({"ok": True, "config": saved, "rules_hash": saved["rules_hash"]})
        return _err(handler, "不支持的方法", 405)

    if sub == "test":
        if method != "POST":
            return _err(handler, "仅支持 POST", 405)
        return handler.send_json(test_preview(uid, body if isinstance(body, dict) else {}))

    if sub == "import":
        if method != "POST":
            return _err(handler, "仅支持 POST", 405)
        if _is_guest(handler):
            return _err(handler, "访客账号不能导入规则", 403, "SH-PURIFY-002")
        return handler.send_json(import_rules(uid, body if isinstance(body, dict) else {}))

    if sub == "export":
        fmt = (qs.get("format", ["json"])[0] if qs else "json") or "json"
        data = export_config(uid, str(fmt).lower())
        ctype = "text/plain; charset=utf-8" if fmt == "txt" else "application/json; charset=utf-8"
        fname = "purify-rules.txt" if fmt == "txt" else "purify-rules.json"
        return handler.send_bytes(data, ctype, extra_headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + fname})

    if sub == "mojibake-test":
        if method != "POST":
            return _err(handler, "仅支持 POST", 405)
        text = str((body or {}).get("text") or "")
        return handler.send_json(repair_mojibake_preview(text))

    if sub == "encoding":
        bid = (qs.get("id", [""])[0] if qs else "") or ""
        return _handle_encoding(handler, uid, bid)

    if sub == "candidates":
        bid = ""
        if method == "POST" and isinstance(body, dict):
            bid = str(body.get("book_id") or "").strip()
        elif qs:
            bid = (qs.get("book_id", [""])[0] or qs.get("id", [""])[0] or "").strip()
        return handler.send_json(scan_candidates(uid, bid))

    if sub == "export-epub":
        bid = (qs.get("book_id", [""])[0] if qs else "") or ""
        if not bid and isinstance(body, dict):
            bid = str(body.get("book_id") or "").strip()
        if not bid:
            return _err(handler, "缺少 book_id")
        res = export_purified(uid, bid, fmt="epub")
        if not res.get("ok"):
            return handler.send_json({"ok": False, "error": res.get("error"), "report": res.get("report")}, 400)
        ctype = "application/epub+zip"
        fname = "purified-%s.epub" % bid
        return handler.send_bytes(res["data"], ctype, extra_headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + fname,
            "X-Purify-Report": json.dumps(res.get("report", {}), ensure_ascii=False)[:300]})

    if sub == "book":
        if method != "POST":
            return _err(handler, "仅支持 POST", 405)
        if _is_guest(handler):
            return _err(handler, "访客账号不能修改单本净化设置", 403, "SH-PURIFY-002")
        return _handle_book(handler, uid, body if isinstance(body, dict) else {})

    if sub == "history":
        limit = 20
        if qs:
            try:
                limit = int((qs.get("limit", ["20"])[0]) or 20)
            except Exception:
                limit = 20
        return handler.send_json({"ok": True, "snapshots": list_history(uid, limit),
                                  "note": "最近 20 次配置快照；回滚不会丢个人词表/白名单，原书不改"})

    if sub == "rollback":
        if method != "POST":
            return _err(handler, "仅支持 POST", 405)
        if _is_guest(handler):
            return _err(handler, "访客账号不能回滚规则", 403, "SH-PURIFY-002")
        hid = str((body or {}).get("history_id") or (body or {}).get("id") or "").strip()
        if not hid:
            return _err(handler, "缺少 history_id")
        saved = rollback_config(uid, hid)
        if saved is None:
            return _err(handler, "历史快照不存在或已过期", 404)
        if _resync_vaccine_rules(uid):
            saved = load_config(uid)
        _oplog(uid, "purify_rollback", "净化规则回滚到 %s" % hid)
        return handler.send_json({"ok": True, "config": saved, "rules_hash": saved["rules_hash"]})

    if sub == "rule/toggle":
        if method != "POST":
            return _err(handler, "仅支持 POST", 405)
        if _is_guest(handler):
            return _err(handler, "访客账号不能启用/停用规则", 403, "SH-PURIFY-002")
        rid = str((body or {}).get("rule_id") or (body or {}).get("id") or "").strip()
        if not rid:
            return _err(handler, "缺少 rule_id")
        saved = toggle_rule(uid, rid, bool((body or {}).get("enabled", False)))
        if saved is None:
            return _err(handler, "规则不存在", 404)
        _oplog(uid, "purify_rule_toggle", "净化规则 %s 已%s" % (rid, "启用" if (body or {}).get("enabled") else "停用"))
        return handler.send_json({"ok": True, "config": saved, "rules_hash": saved["rules_hash"],
                                  "warnings": saved.get("warnings") or []})

    if sub == "hitlog":
        limit = 50
        if qs:
            try:
                limit = int((qs.get("limit", ["50"])[0]) or 50)
            except Exception:
                limit = 50
        return handler.send_json({"ok": True, "items": get_hitlog(uid, limit),
                                  "note": "最近命中的规则摘要（最多 200 条，不含正文全文）"})

    return False


def _oplog(uid, action, detail):
    if CORE is None:
        return
    try:
        conn = CORE.db()
        try:
            CORE.add_oplog(conn, uid, action, detail)
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


def _handle_encoding(handler, uid, bid):
    if not bid or CORE is None:
        return handler.send_json({"diagnosis": diagnose_encoding(""), "encoding_override": None})
    text = _book_chapter_text(uid, bid, 0)
    diag = diagnose_encoding(text)
    override = None
    try:
        override = CORE.get_book_encoding(CORE.db(), uid, bid)
    except Exception:
        override = None
    return handler.send_json({"diagnosis": diag, "encoding_override": override, "book_id": bid})


def _handle_book(handler, uid, body):
    bid = str(body.get("book_id") or "").strip()
    if not bid:
        return _err(handler, "缺少 book_id")
    cfg = load_config(uid)
    pb = cfg["per_book"].setdefault(bid, {"paused": False, "extra_rules": [], "whitelist": []})
    if "paused" in body:
        pb["paused"] = bool(body.get("paused"))
    if isinstance(body.get("whitelist"), list):
        pb["whitelist"] = _norm_whitelist(body["whitelist"])
    if isinstance(body.get("extra_rules"), list):
        extra = []
        for i, r in enumerate(body["extra_rules"]):
            extra.append(_validate_rule(r, i))
        pb["extra_rules"] = extra
    saved = save_config(uid, cfg)
    _oplog(uid, "purify_book", "单本净化设置已更新：%s" % bid)
    return handler.send_json({"ok": True, "config": saved, "rules_hash": saved["rules_hash"]})
