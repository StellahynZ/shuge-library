# -*- coding: utf-8 -*-
"""星流书阁 · 本地疫苗（纯本地 MVP，零外联）。

定位：在净化规则之上叠加「疫苗卡 / 疫苗包」分层规则，规则物化进 PURIFY 配置，
但只增删 `vac:` 前缀规则，绝不改动用户自有规则与白名单。

硬约束：
  - 纯标准库、纯本地；不发起任何 URL 拉取 / 订阅 / 网络请求；
  - 安装的包默认 disabled，启用后规则才参与净化；净化总开关仍由用户自己开；
  - 同步物化时本地规则 order 更低（优先命中），疫苗规则排在其后，白名单始终最高优先；
  - 不修改原书；所有响应中文；校验失败不落盘。

存储：``DATA_DIR/vaccine/<uid>.json``（已安装包 / 分类开关 / 覆盖 / 临时停用 / 历史快照）。
"""
import base64
import copy
import hashlib
import io
import json
import os
import re
import threading
import time
import zipfile

import shuge_purify as PURIFY

CORE = None

_LOCK = threading.RLock()

PREFIX = "vac:"
ORDER_BASE = 100000
HISTORY_LIMIT = 20
PENDING_LIMIT = 50
MAX_PACK_BYTES = 2 * 1024 * 1024
MAX_FILE_BYTES = 512 * 1024
CARD_PACK_ID = "card"
SCHEMA = "vaccine-pack/1"

SAFE_MATCH = ("literal", "word", "contains", "regex")
SAFE_ACTION = ("delete", "replace", "remove_line", "detection_only")
# 脚本 / 网络字段名（小写匹配），出现即拒绝
BANNED_KEYS = {"script", "isjs", "js", "url", "http_url", "host", "proxy",
               "fetch", "endpoint", "webhook", "subscribe", "source_url"}
VALID_EXT = (".xlv", ".xlc", ".json")

_SEED_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed",
                          "seed_vaccine_v1.json")


def core_init(core):
    global CORE
    CORE = core
    _register_errors()


def _register_errors():
    """登记本模块错误码（与 shuge_readq 相同的动态注册方式）。"""
    try:
        err_mod = getattr(CORE, "ERR", None)
        if err_mod is None:
            return
        existing = set(getattr(err_mod, "_BY_CODE", {}))
        entries = [
            ("SH-VAC-001", 400, "疫苗规则校验未通过", "疫苗规则校验未通过，请检查后重试"),
            ("SH-VAC-002", 403, "访客账号不能修改疫苗规则", "访客账号只能阅读，不能修改疫苗规则"),
            ("SH-VAC-003", 403, "疫苗箱设置仅限本机", "疫苗箱设置只能在书阁所在的这台电脑上修改"),
            ("SH-VAC-004", 404, "疫苗包或规则不存在", "疫苗包或规则不存在"),
        ]
        for code, http, dev, msg in entries:
            if code in existing:
                continue
            err_mod.C.append({"code": code, "http": http, "dev": dev, "message": msg,
                              "action": "", "retryable": False, "log": False})
        err_mod._BY_CODE = {x["code"]: x for x in err_mod.C}
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 存储
# ---------------------------------------------------------------------------
def _data_dir():
    if CORE is not None and getattr(CORE, "DATA_DIR", None):
        return os.path.join(CORE.DATA_DIR, "vaccine")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "vaccine")


def _state_path(uid):
    safe = re.sub(r"[^0-9A-Za-z_\-]", "_", str(uid if uid is not None else "default"))
    return os.path.join(_data_dir(), safe + ".json")


def _default_state():
    return {
        "packs": {},            # pid -> pack 定义（见 _normalize_pack）
        "watch": {"enabled": False, "dir": ""},
        "pending": [],          # 疫苗箱待预览项
        "history": [],          # 最近 20 次快照
    }


def _load_state(uid):
    st = _default_state()
    try:
        path = _state_path(uid)
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                for k in st:
                    if k in raw:
                        st[k] = raw[k]
        if not isinstance(st["packs"], dict):
            st["packs"] = {}
        if not isinstance(st["watch"], dict):
            st["watch"] = {"enabled": False, "dir": ""}
        if not isinstance(st["pending"], list):
            st["pending"] = []
        if not isinstance(st["history"], list):
            st["history"] = []
    except Exception:
        st = _default_state()
    return st


def _save_state_locked(uid, st):
    os.makedirs(_data_dir(), exist_ok=True)
    path = _state_path(uid)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _push_history_locked(uid, st, note):
    snap = {"packs": copy.deepcopy(st["packs"])}
    ts = time.time()
    hid = "%s-%03d" % (time.strftime("%Y%m%d%H%M%S", time.localtime(ts)),
                        len(st["history"]) % 1000)
    st["history"].append({"history_id": hid, "ts": ts, "note": note, "snapshot": snap})
    if len(st["history"]) > HISTORY_LIMIT:
        st["history"] = st["history"][-HISTORY_LIMIT:]


# ---------------------------------------------------------------------------
# 规则校验
# ---------------------------------------------------------------------------
_PUNCT_ONLY_RE = re.compile(r"^[\s，。、！？!?；;：:·…—\-–_/\\|,.;:()\[\]【】《》<>\"'“”‘’~～*☆★◇◆▪▸▶#]+$")


def _validate_pattern(mtype, pattern):
    p = str(pattern or "").strip()
    if not p:
        raise ValueError("匹配内容为空")
    if mtype == "regex":
        PURIFY.lint_regex(p)  # 复用净化引擎的 ReDoS / 语法预检
        return p
    if len(p) < 2:
        raise ValueError("匹配词过短（至少 2 个字符）：%s" % p)
    if _PUNCT_ONLY_RE.match(p):
        raise ValueError("匹配词不能只有标点或空白：%s" % p)
    return p


def _norm_rule(raw, idx, seen):
    """校验 / 归一化单条疫苗规则；非法抛 ValueError。返回干净规则 dict。"""
    if not isinstance(raw, dict):
        raise ValueError("第 %d 条规则不是对象" % (idx + 1))
    low_keys = {str(k).lower() for k in raw}
    bad = low_keys & BANNED_KEYS
    if bad:
        raise ValueError("规则含脚本 / 网络字段（%s），已拒绝" % "、".join(sorted(bad)))

    m_in = raw.get("match") if isinstance(raw.get("match"), dict) else {}
    mtype = str(raw.get("type") or m_in.get("type") or "literal").strip()
    if mtype not in SAFE_MATCH:
        raise ValueError("匹配类型非法：%s" % mtype)
    pat = str(raw.get("pattern") or m_in.get("pattern") or "").strip()
    pat = _validate_pattern(mtype, pat)

    a_in = raw.get("action")
    if isinstance(a_in, str):
        atype = a_in.strip()
    elif isinstance(a_in, dict):
        atype = str(a_in.get("type") or "delete").strip()
    else:
        atype = "delete"
    if atype not in SAFE_ACTION:
        raise ValueError("动作类型非法：%s" % atype)
    repl = str(raw.get("replacement") or (a_in.get("replacement") if isinstance(a_in, dict) else "") or "")
    if repl.lower().startswith("@js:"):
        raise ValueError("不支持 @js: 脚本替换：%s" % pat)

    key = (mtype, pat.lower())
    if key in seen:
        raise ValueError("重复规则：%s" % pat)
    seen.add(key)

    name = str(raw.get("name") or pat).strip()[:60] or pat
    category = str(raw.get("category") or "未分类").strip()[:20] or "未分类"
    return {
        "rule_id": "",
        "category": category,
        "name": name,
        "match": {"type": mtype, "pattern": pat,
                  "ignore_case": bool(raw.get("ignore_case", False)),
                  "match_mode": "standard",
                  "bypass": {"ignore_punct": False, "compress_repeat": False,
                             "leetspeak": False}},
        "action": {"type": atype, "replacement": repl},
    }


def _parse_card_rules(parsed, seen=None):
    """解析疫苗卡（单条规则对象 / 规则数组 / 含 rules 字段的对象）。
    返回 (rules, allowlist, rejected)。"""
    seen = seen or set()
    raw_rules = []
    allowlist = []
    if isinstance(parsed, list):
        raw_rules = parsed
    elif isinstance(parsed, dict):
        if isinstance(parsed.get("rules"), list):
            raw_rules = parsed["rules"]
        elif isinstance(parsed.get("allowlist"), list):
            allowlist = [str(x) for x in parsed["allowlist"] if str(x).strip()]
        if not raw_rules:
            raw_rules = [parsed]
        if isinstance(parsed.get("allowlist"), list):
            allowlist = [str(x) for x in parsed["allowlist"] if str(x).strip()]
    else:
        raise ValueError("疫苗卡格式非法：应为规则对象或规则数组")
    rules, rejected = [], []
    for i, item in enumerate(raw_rules):
        try:
            rules.append(_norm_rule(item, i, seen))
        except ValueError as e:
            rejected.append({"index": i, "error": str(e)})
    return rules, allowlist, rejected


# ---------------------------------------------------------------------------
# .xlv 疫苗包编解码
# ---------------------------------------------------------------------------
def _canon_sha(blob):
    return hashlib.sha256(blob).hexdigest()


def _pack_total_sha(rules, allowlist):
    canon = json.dumps({"rules": rules, "allowlist": allowlist},
                       sort_keys=True, ensure_ascii=False)
    return _canon_sha(canon.encode("utf-8"))


def _manifest_for(pack):
    return {
        "id": pack["id"], "name": pack["name"], "version": pack["version"],
        "schema": pack.get("schema") or SCHEMA,
        "description": pack.get("description", ""), "license": pack.get("license", ""),
        "categories": pack.get("categories", []),
        "created": pack.get("created", ""), "rules_count": len(pack["rules"]),
        "total_sha256": pack.get("total_sha256", ""),
    }


def pack_to_xlv(pack):
    """把已安装包定义打包为 .xlv（ZIP）字节。"""
    rules_blob = json.dumps({"rules": pack["rules"]}, ensure_ascii=False, indent=2)
    allow_blob = json.dumps({"allowlist": pack.get("allowlist", [])},
                            ensure_ascii=False, indent=2)
    manifest = _manifest_for(pack)
    files = {
        "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2),
        "rules.json": rules_blob,
        "allowlist.json": allow_blob,
    }
    if pack.get("license"):
        files["LICENSE"] = str(pack["license"])
    file_sha = {name: _canon_sha(blob.encode("utf-8")) for name, blob in files.items()}
    total = pack.get("total_sha256") or _pack_total_sha(pack["rules"],
                                                        pack.get("allowlist", []))
    files["sha256.json"] = json.dumps({"files": file_sha, "total_sha256": total},
                                       ensure_ascii=False, indent=2)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, blob in files.items():
            z.writestr(name, blob)
    return buf.getvalue()


def _decode_b64_content(content):
    """支持纯 base64 或 data URL；返回原始字节。"""
    if content is None:
        raise ValueError("内容为空")
    if isinstance(content, bytes):
        return content
    s = str(content)
    if s.startswith("data:"):
        if "," in s:
            s = s.split(",", 1)[1]
    return base64.b64decode(s)


def validate_xlv(data):
    """校验 .xlv 字节；返回 (manifest, rules, allowlist, file_sha)。非法抛 ValueError。"""
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("疫苗包内容不是二进制数据")
    if len(data) > MAX_PACK_BYTES:
        raise ValueError("疫苗包过大（≤%d 字节）" % MAX_PACK_BYTES)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            bad = z.testzip()
            if bad is not None:
                raise ValueError("压缩包损坏：%s" % bad)
            names = set(z.namelist())
            required = {"manifest.json", "rules.json", "allowlist.json", "sha256.json"}
            missing = required - names
            if missing:
                raise ValueError("疫苗包缺少文件：%s" % "、".join(sorted(missing)))

            blobs = {}
            for name in required:
                raw = z.read(name)
                if len(raw) > MAX_FILE_BYTES:
                    raise ValueError("包内文件过大：%s" % name)
                blobs[name] = raw.decode("utf-8", "replace")

            manifest = json.loads(blobs["manifest.json"])
            rules_doc = json.loads(blobs["rules.json"])
            allow_doc = json.loads(blobs["allowlist.json"])
            sha_doc = json.loads(blobs["sha256.json"])
            if not isinstance(manifest, dict) or not isinstance(rules_doc, dict):
                raise ValueError("疫苗包 JSON 结构非法")

            declared = sha_doc.get("files") if isinstance(sha_doc, dict) else {}
            if not isinstance(declared, dict):
                raise ValueError("sha256.json 结构非法")
            # sha256.json 自身是校验清单，不参与自哈希；其余文件逐一核对
            for name, blob in blobs.items():
                if name == "sha256.json":
                    continue
                want = declared.get(name)
                if not want:
                    raise ValueError("sha256.json 缺少文件校验：%s" % name)
                if want != _canon_sha(blob.encode("utf-8")):
                    raise ValueError("文件校验不一致（可能被篡改）：%s" % name)

            rules = rules_doc.get("rules")
            if not isinstance(rules, list):
                raise ValueError("rules.json 中 rules 必须是数组")
            allowlist = allow_doc.get("allowlist")
            if not isinstance(allowlist, list):
                allowlist = []
            allowlist = [str(x) for x in allowlist if str(x).strip()]

            seen = set()
            clean_rules, rejected = [], []
            for i, item in enumerate(rules):
                try:
                    clean_rules.append(_norm_rule(item, i, seen))
                except ValueError as e:
                    rejected.append({"index": i, "error": str(e)})
            if rejected:
                raise ValueError("规则校验未通过：%s" % "；".join(x["error"] for x in rejected[:3]))

            pid = str(manifest.get("id") or "").strip()
            if not re.fullmatch(r"[a-z0-9_\-]{1,32}", pid):
                raise ValueError("疫苗包编号非法：%s" % pid)
            total_declared = sha_doc.get("total_sha256")
            total_real = _pack_total_sha(clean_rules, allowlist)
            if total_declared and total_declared != total_real:
                raise ValueError("整包指纹校验不一致（可能被篡改）")

            return {
                "manifest": {
                    "id": pid, "name": str(manifest.get("name") or pid)[:60],
                    "version": str(manifest.get("version") or "1.0.0")[:20],
                    "schema": str(manifest.get("schema") or SCHEMA)[:30],
                    "description": str(manifest.get("description") or "")[:200],
                    "license": str(manifest.get("license") or "")[:80],
                    "categories": [str(c)[:20] for c in
                                   (manifest.get("categories") or [])][:10],
                    "created": str(manifest.get("created") or "")[:20],
                },
                "rules": clean_rules,
                "allowlist": allowlist,
                "rejected": rejected,
            }
    except zipfile.BadZipFile:
        raise ValueError("疫苗包不是有效的 zip 压缩包")
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("解析疫苗包失败：%s" % str(e)[:120])


# ---------------------------------------------------------------------------
# 物化到净化配置
# ---------------------------------------------------------------------------
def _rule_pattern_key(rule):
    m = rule.get("match") or {}
    return (str(m.get("type") or "literal"), str(m.get("pattern") or "").lower())


def _materialize(uid, st):
    """把疫苗规则物化进 PURIFY 配置；只增删 vac: 规则，不动用户规则 / 白名单。"""
    cfg = PURIFY.load_config(uid)
    kept = [r for r in cfg["rules"] if not str(r.get("id", "")).startswith(PREFIX)]
    order = ORDER_BASE
    for pid, pack in st["packs"].items():
        if not pack.get("enabled"):
            continue
        cat_on = pack.get("category_enabled") or {}
        for idx, vr in enumerate(pack["rules"]):
            if vr.get("paused"):
                continue
            ov = vr.get("override") or {}
            if ov.get("enabled") is False:
                continue
            if cat_on.get(vr.get("category") or "未分类") is False:
                continue
            match = copy.deepcopy(vr["match"])
            action = copy.deepcopy(vr["action"])
            if ov.get("action"):
                action["type"] = ov["action"]
            if "replacement" in ov:
                action["replacement"] = str(ov.get("replacement") or "")
            kept.append({
                "id": "%s%s:%d" % (PREFIX, pid, idx),
                "name": vr["name"],
                "group": "疫苗:%s/%s" % (pack["name"], vr.get("category") or "未分类"),
                "enabled": True,
                "order": order,
                "target": "all",
                "scope": {"type": PURIFY.SCOPE_GLOBAL, "book_id": ""},
                "match": match,
                "action": action,
            })
            order += 1
    cfg["rules"] = kept
    # 不擅自开启净化总开关；白名单原样保留
    PURIFY.save_config(uid, cfg)


def _pattern_index(st, cfg):
    """已有规则指纹索引：key -> 来源描述。"""
    idx = {}
    for r in cfg.get("rules") or []:
        if str(r.get("id", "")).startswith(PREFIX):
            continue
        idx[_rule_pattern_key(r)] = "本地规则"
    for pid, pack in st["packs"].items():
        for vr in pack["rules"]:
            idx[_rule_pattern_key(vr)] = "疫苗包：%s" % pack["name"]
    for w in cfg.get("whitelist") or []:
        idx[("literal", str(w).lower())] = "白名单"
    return idx


def _preview_rules(st, cfg, rules):
    """返回新增 / 冲突 / 废弃概览。"""
    existing = _pattern_index(st, cfg)
    new_rules, conflicts = [], []
    for vr in rules:
        key = _rule_pattern_key(vr)
        if key in existing:
            conflicts.append({"name": vr["name"], "pattern": vr["match"]["pattern"],
                              "source": existing[key]})
        else:
            new_rules.append(vr["name"])
    return {"new_rules": new_rules, "conflicts": conflicts, "rule_count": len(rules)}


def _normalize_pack(pid, manifest, rules, allowlist, source, note=""):
    categories = sorted({r["category"] for r in rules})
    total = _pack_total_sha(rules, allowlist)
    return {
        "id": pid, "name": manifest.get("name") or pid,
        "version": manifest.get("version") or "1.0.0",
        "schema": manifest.get("schema") or SCHEMA,
        "description": manifest.get("description") or "",
        "license": manifest.get("license") or "",
        "categories": categories,
        "created": manifest.get("created") or time.strftime("%Y-%m-%d"),
        "rules_count": len(rules),
        "total_sha256": total,
        "enabled": False,
        "category_enabled": {c: True for c in categories},
        "rules": rules,
        "allowlist": allowlist,
        "source": source,
        "note": note,
        "installed_at": time.time(),
    }


# ---------------------------------------------------------------------------
# 种子包
# ---------------------------------------------------------------------------
def seed_preview():
    info = {"available": False, "path": _SEED_PATH, "pack": None, "rules": []}
    try:
        if os.path.isfile(_SEED_PATH):
            with open(_SEED_PATH, "r", encoding="utf-8") as f:
                parsed = json.load(f)
            rules, allowlist, rejected = _parse_card_rules(parsed.get("rules") or [], set())
            info["available"] = True
            info["pack"] = {
                "id": parsed["manifest"]["id"], "name": parsed["manifest"]["name"],
                "version": parsed["manifest"]["version"],
                "description": parsed["manifest"]["description"],
                "categories": parsed["manifest"]["categories"],
                "rules_count": len(rules),
            }
            info["rules"] = [{"name": r["name"], "category": r["category"],
                              "pattern": r["match"]["pattern"]} for r in rules]
            info["rejected"] = rejected
    except Exception as e:
        info["error"] = str(e)[:120]
    return info


def _install_seed(uid, enable):
    st = _load_state(uid)
    seed = seed_preview()
    if not seed["available"]:
        raise ValueError("内置种子疫苗包不可用：%s" % seed.get("error", "文件缺失"))
    with open(_SEED_PATH, "r", encoding="utf-8") as f:
        parsed = json.load(f)
    rules, allowlist, rejected = _parse_card_rules(parsed.get("rules") or [], set())
    if rejected:
        raise ValueError("种子包规则校验未通过：%s" % rejected[0]["error"])
    with _LOCK:
        _push_history_locked(uid, st, "安装内置种子疫苗包")
        pack = _normalize_pack(parsed["manifest"]["id"], parsed["manifest"],
                               rules, allowlist, "seed")
        pack["enabled"] = bool(enable)
        st["packs"][pack["id"]] = pack
        _save_state_locked(uid, st)
        _materialize(uid, st)
    return pack


# ---------------------------------------------------------------------------
# 状态视图
# ---------------------------------------------------------------------------
def _pack_view(pack):
    return {
        "id": pack["id"], "name": pack["name"], "version": pack["version"],
        "description": pack.get("description", ""), "license": pack.get("license", ""),
        "categories": pack.get("categories", []),
        "enabled": bool(pack.get("enabled")),
        "category_enabled": pack.get("category_enabled", {}),
        "rules_count": len(pack["rules"]),
        "source": pack.get("source", ""),
        "installed_at": pack.get("installed_at", 0),
        "rules": [{
            "rule_id": "%s%s:%d" % (PREFIX, pack["id"], i),
            "idx": i, "name": r["name"], "category": r["category"],
            "pattern": r["match"]["pattern"], "match_type": r["match"]["type"],
            "action": r["action"]["type"], "paused": bool(r.get("paused")),
            "override": r.get("override"),
        } for i, r in enumerate(pack["rules"])],
    }


def _state_view(uid, st):
    cfg = PURIFY.load_config(uid)
    vac_rules = [r for r in cfg["rules"] if str(r.get("id", "")).startswith(PREFIX)]
    seed = seed_preview()
    installed_ids = set(st["packs"].keys())
    seed_installed = seed["pack"]["id"] in installed_ids if seed.get("pack") else False
    return {
        "packs": [_pack_view(p) for p in st["packs"].values()],
        "vaccine_rule_count": len(vac_rules),
        "purify_enabled": bool(cfg.get("enabled")),
        "seed": {"available": seed["available"], "installed": seed_installed,
                 "pack": seed.get("pack"), "rules": seed.get("rules", []),
                 "path": seed["path"]},
        "watch": {"enabled": bool(st["watch"].get("enabled")),
                  "dir": st["watch"].get("dir") or os.path.join(_data_dir(), "..", "疫苗箱")},
        "pending": st["pending"][-PENDING_LIMIT:],
        "history": [{"history_id": h["history_id"], "ts": h["ts"], "note": h["note"]}
                    for h in st["history"][-HISTORY_LIMIT:]],
    }


# ---------------------------------------------------------------------------
# 目录校验（疫苗箱）
# ---------------------------------------------------------------------------
def _resolve_watch_dir(raw):
    raw = (raw or "").strip()
    if not raw:
        p = os.path.join(CORE.DATA_DIR if CORE and CORE.DATA_DIR else
                         os.path.dirname(os.path.abspath(__file__)), "疫苗箱")
    else:
        p = os.path.expanduser(raw)
    if not p or "\x00" in p:
        return None, "目录路径不能为空，且不能包含非法字符"
    p = os.path.abspath(p)
    drive, rest = os.path.splitdrive(p)
    if p == os.sep or (drive and rest in ("/", "\\", "")):
        return None, "不能把系统盘根目录设为疫苗箱目录"
    lib = os.path.abspath(CORE.LIB_DIR or "") if CORE and CORE.LIB_DIR else ""
    if lib:
        try:
            if os.path.commonpath([p, lib]) == lib:
                return None, "疫苗箱目录不能位于书库目录内部"
        except ValueError:
            pass
    return p, None


# ---------------------------------------------------------------------------
# 接口处理
# ---------------------------------------------------------------------------
def _err(handler, msg, http=400, code="SH-VAC-001"):
    handler.send_json({"error": msg, "message": msg, "code": code}, http)
    return True


def _need_admin(handler):
    if handler.role == "guest":
        _err(handler, "访客账号只能阅读，不能修改疫苗规则", 403, "SH-VAC-002")
        return True
    if not handler._need_admin():
        return True
    return False


def _get_pack(st, pid):
    return st["packs"].get(pid)


def handle(handler, method, path, qs, body):
    if not isinstance(path, str) or not path.startswith("/api/vaccine/"):
        return False
    return _handle_inner(handler, method, path, qs, body)


def _handle_inner(handler, method, path, qs, body):
    uid = getattr(handler, "uid", None) or 1
    sub = path[len("/api/vaccine/"):].strip("/")
    parts = [p for p in sub.split("/") if p]
    body = body if isinstance(body, dict) else {}

    # GET：登录可读
    if method in ("GET", "HEAD"):
        if parts == ["state"]:
            return handler.send_json(_state_view(uid, _load_state(uid)))
        if parts == ["seed"]:
            return handler.send_json({"seed": seed_preview()})
        if parts == ["watch", "state"]:
            st = _load_state(uid)
            return handler.send_json({"watch": st["watch"], "pending": st["pending"][-PENDING_LIMIT:]})
        if parts == ["card"]:
            return _handle_card_export(handler, uid, qs)
        if parts == ["pack", "export"]:
            pid = (qs.get("pack_id", [""])[0] if qs else "") or ""
            return _handle_pack_export(handler, uid, pid)
        return False

    if method != "POST":
        return False

    if parts == ["card", "import"]:
        return _handle_card_import(handler, uid, body)
    if parts == ["pack", "validate"]:
        return _handle_pack_validate(handler, body)
    if parts == ["pack", "import"]:
        return _handle_pack_import(handler, uid, body)
    if parts == ["pack", "enable"]:
        return _handle_pack_toggle(handler, uid, body, True)
    if parts == ["pack", "disable"]:
        return _handle_pack_toggle(handler, uid, body, False)
    if parts == ["category", "toggle"]:
        return _handle_category_toggle(handler, uid, body)
    if parts == ["rule", "override"]:
        return _handle_rule_override(handler, uid, body)
    if parts == ["rule", "pause"]:
        return _handle_rule_pause(handler, uid, body)
    if parts == ["rollback"]:
        return _handle_rollback(handler, uid, body)
    if parts == ["watch", "config"]:
        return _handle_watch_config(handler, uid, body)
    if parts == ["watch", "scan"]:
        return _handle_watch_scan(handler, uid, body)
    if parts == ["seed", "install"]:
        return _handle_seed_install(handler, uid, body)
    if parts == ["resync"]:
        if _need_admin(handler):
            return True
        st = _load_state(uid)
        with _LOCK:
            _materialize(uid, st)
        return handler.send_json({"ok": True, "vaccine_rule_count": len(
            [r for r in PURIFY.load_config(uid)["rules"]
             if str(r.get("id", "")).startswith(PREFIX)])})
    return False


# ---------------------------------------------------------------------------
# 疫苗卡（单条 / 数组）
# ---------------------------------------------------------------------------
def _handle_card_export(handler, uid, qs):
    st = _load_state(uid)
    fmt = (qs.get("format", ["json"])[0] if qs else "json") or "json"
    rules = []
    for pack in st["packs"].values():
        for r in pack["rules"]:
            rules.append(copy.deepcopy(r))
    payload = {"schema": "vaccine-card/1", "version": "1.0.0",
               "name": "本地疫苗规则", "rules": rules}
    data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    fname = "vaccine-card.xlc" if fmt == "xlc" else "vaccine-card.json"
    return handler.send_bytes(data, "application/json; charset=utf-8", extra_headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + fname})


def _handle_card_import(handler, uid, body):
    if _need_admin(handler):
        return True
    content = body.get("content")
    apply = bool(body.get("apply", False))
    if isinstance(content, dict):
        parsed = content
    else:
        try:
            parsed = json.loads(str(content))
        except Exception:
            return _err(handler, "疫苗卡不是合法 JSON（.xlc 与 .json 格式相同）")
    seen = set()
    try:
        rules, allowlist, rejected = _parse_card_rules(parsed, seen)
    except ValueError as e:
        return _err(handler, str(e))
    if not rules:
        return _err(handler, "没有可导入的规则：%s" % "；".join(x["error"] for x in rejected[:3]))

    st = _load_state(uid)
    cfg = PURIFY.load_config(uid)
    preview = _preview_rules(st, cfg, rules)
    preview["rejected"] = rejected
    preview["allowlist"] = allowlist

    if not apply:
        return handler.send_json({"ok": True, "applied": False, "preview": preview})

    with _LOCK:
        _push_history_locked(uid, st, "导入疫苗卡")
        manifest = {"name": "单条疫苗卡", "version": "1.0.0",
                    "description": "通过疫苗卡导入的规则"}
        st["packs"][CARD_PACK_ID] = _normalize_pack(CARD_PACK_ID, manifest, rules,
                                                    allowlist, "card")
        _save_state_locked(uid, st)
        _materialize(uid, st)
    return handler.send_json({"ok": True, "applied": True, "preview": preview,
                              "pack": _pack_view(st["packs"][CARD_PACK_ID])})


# ---------------------------------------------------------------------------
# .xlv 疫苗包
# ---------------------------------------------------------------------------
def _handle_pack_export(handler, uid, pid):
    st = _load_state(uid)
    pack = _get_pack(st, pid)
    if not pack:
        return _err(handler, "疫苗包不存在：%s" % pid, 404)
    data = pack_to_xlv(pack)
    fname = "vaccine-%s.xlv" % pid
    return handler.send_bytes(data, "application/zip", extra_headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + fname})


def _handle_pack_validate(handler, body):
    if _need_admin(handler):
        return True
    try:
        data = _decode_b64_content(body.get("content"))
        doc = validate_xlv(data)
    except ValueError as e:
        return handler.send_json({"ok": False, "error": str(e), "report": None}, 400)
    return handler.send_json({"ok": True, "report": {
        "manifest": doc["manifest"], "rule_count": len(doc["rules"]),
        "categories": doc["manifest"]["categories"],
        "rules": [{"name": r["name"], "category": r["category"],
                   "pattern": r["match"]["pattern"]} for r in doc["rules"]],
        "rejected": doc["rejected"],
    }})


def _handle_pack_import(handler, uid, body):
    if _need_admin(handler):
        return True
    try:
        data = _decode_b64_content(body.get("content"))
        doc = validate_xlv(data)
    except ValueError as e:
        return handler.send_json({"ok": False, "error": str(e), "report": None}, 400)

    st = _load_state(uid)
    cfg = PURIFY.load_config(uid)
    pid = doc["manifest"]["id"]
    old = _get_pack(st, pid)
    deprecated = []
    if old:
        old_keys = {_rule_pattern_key(r) for r in old["rules"]}
        for r in doc["rules"]:
            if _rule_pattern_key(r) not in old_keys:
                deprecated.append(r["name"])
    preview = _preview_rules(st, cfg, doc["rules"])
    preview["deprecated_rules"] = deprecated
    preview["manifest"] = doc["manifest"]

    if not bool(body.get("confirm", False)):
        return handler.send_json({"ok": True, "installed": False, "preview": preview})

    with _LOCK:
        _push_history_locked(uid, st, "安装疫苗包：%s" % doc["manifest"]["name"])
        st["packs"][pid] = _normalize_pack(pid, doc["manifest"], doc["rules"],
                                            doc["allowlist"], "import")
        _save_state_locked(uid, st)
        _materialize(uid, st)
    return handler.send_json({"ok": True, "installed": True, "preview": preview,
                              "pack": _pack_view(st["packs"][pid])})


def _handle_pack_toggle(handler, uid, body, enable):
    if _need_admin(handler):
        return True
    pid = str(body.get("pack_id") or "").strip()
    st = _load_state(uid)
    pack = _get_pack(st, pid)
    if not pack:
        return _err(handler, "疫苗包不存在：%s" % pid, 404)
    with _LOCK:
        _push_history_locked(uid, st, "%s疫苗包：%s" % ("启用" if enable else "停用", pack["name"]))
        pack["enabled"] = enable
        _save_state_locked(uid, st)
        _materialize(uid, st)
    return handler.send_json({"ok": True, "enabled": enable, "pack": _pack_view(pack)})


def _handle_category_toggle(handler, uid, body):
    if _need_admin(handler):
        return True
    pid = str(body.get("pack_id") or "").strip()
    category = str(body.get("category") or "").strip()
    enabled = bool(body.get("enabled"))
    st = _load_state(uid)
    pack = _get_pack(st, pid)
    if not pack:
        return _err(handler, "疫苗包不存在：%s" % pid, 404)
    if category not in pack.get("categories", []):
        return _err(handler, "分类不存在：%s" % category)
    with _LOCK:
        _push_history_locked(uid, st, "分类开关：%s/%s" % (pack["name"], category))
        pack.setdefault("category_enabled", {})[category] = enabled
        _save_state_locked(uid, st)
        _materialize(uid, st)
    return handler.send_json({"ok": True, "pack": _pack_view(pack)})


def _find_rule(pack, rule_id):
    m = re.match(r"^vac:[^:]+:(\d+)$", str(rule_id or ""))
    if not m:
        return None
    idx = int(m.group(1))
    if 0 <= idx < len(pack["rules"]):
        return idx, pack["rules"][idx]
    return None


def _handle_rule_override(handler, uid, body):
    if _need_admin(handler):
        return True
    pid = str(body.get("pack_id") or "").strip()
    rule_id = str(body.get("rule_id") or "").strip()
    st = _load_state(uid)
    pack = _get_pack(st, pid)
    if not pack:
        return _err(handler, "疫苗包不存在：%s" % pid, 404)
    found = _find_rule(pack, rule_id)
    if not found:
        return _err(handler, "规则不存在：%s" % rule_id, 404)
    idx, rule = found
    ov = dict(rule.get("override") or {})
    if "enabled" in body:
        ov["enabled"] = bool(body.get("enabled"))
    if body.get("action"):
        if body["action"] not in SAFE_ACTION:
            return _err(handler, "动作类型非法：%s" % body["action"])
        ov["action"] = body["action"]
    if "replacement" in body:
        ov["replacement"] = str(body.get("replacement") or "")
    with _LOCK:
        _push_history_locked(uid, st, "规则覆盖：%s" % rule["name"])
        rule["override"] = ov or None
        _save_state_locked(uid, st)
        _materialize(uid, st)
    return handler.send_json({"ok": True, "pack": _pack_view(pack)})


def _handle_rule_pause(handler, uid, body):
    if _need_admin(handler):
        return True
    pid = str(body.get("pack_id") or "").strip()
    rule_id = str(body.get("rule_id") or "").strip()
    st = _load_state(uid)
    pack = _get_pack(st, pid)
    if not pack:
        return _err(handler, "疫苗包不存在：%s" % pid, 404)
    found = _find_rule(pack, rule_id)
    if not found:
        return _err(handler, "规则不存在：%s" % rule_id, 404)
    idx, rule = found
    with _LOCK:
        _push_history_locked(uid, st, "临时停用规则：%s" % rule["name"])
        rule["paused"] = bool(body.get("paused", False))
        _save_state_locked(uid, st)
        _materialize(uid, st)
    return handler.send_json({"ok": True, "pack": _pack_view(pack)})


def _handle_rollback(handler, uid, body):
    if _need_admin(handler):
        return True
    hid = str(body.get("history_id") or "").strip()
    st = _load_state(uid)
    snap = next((h for h in st["history"] if h["history_id"] == hid), None)
    if not snap:
        return _err(handler, "历史快照不存在：%s" % hid, 404)
    with _LOCK:
        st["packs"] = copy.deepcopy(snap["snapshot"]["packs"])
        _save_state_locked(uid, st)
        _materialize(uid, st)
    return handler.send_json({"ok": True, "history_id": hid, "packs": [_pack_view(p)
                             for p in st["packs"].values()]})


# ---------------------------------------------------------------------------
# 疫苗箱（本地文件夹，只预览不自动导入）
# ---------------------------------------------------------------------------
def _handle_watch_config(handler, uid, body):
    if _need_admin(handler):
        return True
    if not handler._client_is_this_machine():
        return _err(handler, "疫苗箱设置只能在书阁所在的这台电脑上修改", 403, "SH-VAC-003")
    st = _load_state(uid)
    if "enabled" in body:
        st["watch"]["enabled"] = bool(body.get("enabled"))
    if "dir" in body:
        p, err = _resolve_watch_dir(body.get("dir"))
        if err:
            return _err(handler, err)
        st["watch"]["dir"] = p
    with _LOCK:
        _save_state_locked(uid, st)
    return handler.send_json({"ok": True, "watch": st["watch"]})


def _scan_one(abs_path):
    name = os.path.basename(abs_path)
    low = name.lower()
    digest = hashlib.sha256()
    try:
        with open(abs_path, "rb") as f:
            while True:
                chunk = f.read(256 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError as e:
        return {"file": name, "sha256": "", "kind": "", "ok": False,
                "errors": ["读取失败：%s" % str(e)[:80]], "rules_count": 0}
    sha = digest.hexdigest()
    entry = {"file": name, "sha256": sha, "kind": "", "ok": False,
             "errors": [], "rules_count": 0}
    try:
        with open(abs_path, "rb") as f:
            raw = f.read(MAX_PACK_BYTES)
        if low.endswith(".xlv"):
            entry["kind"] = "xlv"
            doc = validate_xlv(raw)
            entry["rules_count"] = len(doc["rules"])
            entry["ok"] = True
        else:
            entry["kind"] = "card"
            parsed = json.loads(raw.decode("utf-8", "replace"))
            rules, _, rejected = _parse_card_rules(parsed, set())
            entry["rules_count"] = len(rules)
            entry["errors"] = [x["error"] for x in rejected]
            entry["ok"] = not rejected
    except ValueError as e:
        entry["errors"].append(str(e))
    except Exception as e:
        entry["errors"].append("解析失败：%s" % str(e)[:100])
    return entry


def _handle_watch_scan(handler, uid, body):
    if _need_admin(handler):
        return True
    st = _load_state(uid)
    p, err = _resolve_watch_dir(st["watch"].get("dir"))
    if err:
        return _err(handler, err)
    if not os.path.isdir(p):
        return handler.send_json({"ok": True, "pending": [], "note": "疫苗箱目录不存在，未扫描"})
    pending = []
    try:
        for name in sorted(os.listdir(p)):
            if not name.lower().endswith(VALID_EXT):
                continue
            abs_path = os.path.join(p, name)
            if not os.path.isfile(abs_path):
                continue
            pending.append(_scan_one(abs_path))
    except OSError as e:
        return _err(handler, "扫描疫苗箱失败：%s" % str(e)[:100])
    with _LOCK:
        # 仅记录待预览项；不自动导入、不启用、不修改源文件
        st["pending"] = pending[-PENDING_LIMIT:]
        _save_state_locked(uid, st)
    return handler.send_json({"ok": True, "pending": pending,
                              "note": "仅预览校验，请在确认后手动导入；未自动启用任何规则"})


def _handle_seed_install(handler, uid, body):
    if _need_admin(handler):
        return True
    enable = bool(body.get("enable", False))
    try:
        pack = _install_seed(uid, enable)
    except ValueError as e:
        return _err(handler, str(e))
    return handler.send_json({"ok": True, "enabled": pack["enabled"],
                              "pack": _pack_view(pack)})
