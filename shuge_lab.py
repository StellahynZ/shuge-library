# -*- coding: utf-8 -*-
"""星流书阁 · 书阁实验室（扩展功能开关中心，默认全部关闭）。

只有管理员在本机手动打开开关后，对应扩展才可用；主界面默认不出现扩展入口。
当前仅登记一项：remote（手机遥控第二屏，最小只读版）。
"""
import os
import json
import time
import threading

CORE = None
_LOCK = threading.Lock()

CATALOG = [
    {
        "id": "remote",
        "name": "手机遥控第二屏",
        "desc": "同一 Wi-Fi 下用手机扫码，只读查看当前书的目录、书签、进度和批注，并可让电脑阅读器翻页/跳章/朗读。默认关闭；仅管理员在本机手动开启，一次性短时令牌，手机不能改书库。",
        "experimental": True,
    },
]


def core_init(core):
    global CORE
    CORE = core


def _path():
    return os.path.join(CORE.DATA_DIR, "lab.json")


def _load():
    try:
        with open(_path(), "r", encoding="utf-8") as f:
            obj = json.load(f)
        sw = obj.get("switches") if isinstance(obj, dict) else {}
        if not isinstance(sw, dict):
            sw = {}
    except Exception:
        sw = {}
    out = {}
    for it in CATALOG:
        out[it["id"]] = bool(sw.get(it["id"], False))
    return {"switches": out}


def _save(obj):
    p = _path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
    except Exception:
        pass
    tmp = p + ".tmp-%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def is_enabled(ext_id):
    return bool(_load()["switches"].get(ext_id))


def _state():
    sw = _load()["switches"]
    items = []
    for it in CATALOG:
        items.append({
            "id": it["id"], "name": it["name"], "desc": it["desc"],
            "experimental": bool(it.get("experimental")),
            "enabled": bool(sw.get(it["id"], False)),
        })
    return {"switches": sw, "items": items}


def _err(handler, msg, code=400, err_code="SH-VALIDATION-001"):
    return handler.send_json({"error": msg, "message": msg, "code": err_code}, code)


def handle(handler, method, path, qs, body):
    if path == "/api/lab/state" and method == "GET":
        handler.send_json(_state())
        return True
    if path == "/api/lab/toggle" and method == "POST":
        if handler.role != "admin":
            _err(handler, "只有管理员可以打开或关闭实验室扩展", 403, "SH-AUTH-002")
            return True
        if not handler._client_is_this_machine():
            _err(handler, "实验室扩展开关只允许在星流书阁所在的这台电脑上操作", 403, "SH-AUTH-002")
            return True
        body = body if isinstance(body, dict) else {}
        ext_id = str(body.get("id") or "").strip()
        valid = {it["id"] for it in CATALOG}
        if ext_id not in valid:
            _err(handler, "没有这个扩展", 400)
            return True
        enabled = bool(body.get("enabled"))
        with _LOCK:
            cur = _load()
            cur["switches"][ext_id] = enabled
            _save(cur)
        if ext_id == "remote" and not enabled:
            try:
                import shuge_remote
                fn = getattr(shuge_remote, "force_close", None)
                if callable(fn):
                    fn()
            except Exception:
                pass
        try:
            conn = CORE.db()
            try:
                CORE.add_oplog(conn, handler.uid, "lab_toggle",
                               "实验室扩展 %s -> %s" % (ext_id, "开启" if enabled else "关闭"))
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass
        out = _state()
        out["ok"] = True
        out["at"] = time.time()
        handler.send_json(out)
        return True
    return False
