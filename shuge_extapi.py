# -*- coding: utf-8 -*-
"""星流书阁 · 扩展功能模块注册与分发（P0 投递箱 / P1 书库总览 / P2 虚拟合集 / P3 物理合并）。

设计目的：新功能各自放在独立模块（shuge_inbox / shuge_overview / shuge_books / shuge_merge）里，
server.py 只保留一个统一分发入口，减少对主文件的侵入，也方便单独测试与回归。

模块约定：
    def core_init(core) -> None            # 可选：拿到 server 模块对象（用于调用已有函数）
    def handle(handler, method, path, qs, body) -> bool
        返回 True 表示已经发送响应；返回 False 表示未处理，交回主程序继续查找。
    def handle_public(handler, method, path, qs, body) -> bool
        登录前也可访问的路径（手机投递页 / 一次性投递令牌接口），模块内部自行校验令牌与私网来源。
"""
import importlib
import traceback

CORE = None

# 按顺序分发；模块缺失时静默跳过（开发期/精简发布不影响主程序启动）
MODULES = ("shuge_lab", "shuge_isbn", "shuge_remote", "shuge_inbox", "shuge_overview", "shuge_books", "shuge_readq", "shuge_merge", "shuge_maint", "shuge_versions", "shuge_undo", "shuge_backupx", "shuge_exports", "shuge_multidevice", "shuge_gather", "shuge_authors", "shuge_dict", "shuge_purify", "shuge_vaccine", "shuge_iteration", "shuge_stella")

_LOADED = None


def _load():
    global _LOADED
    if _LOADED is not None:
        return _LOADED
    mods = []
    for name in MODULES:
        try:
            m = importlib.import_module(name)
        except ImportError:
            continue
        except Exception:
            try:
                if CORE is not None:
                    CORE.log("ext module load failed: %s" % name)
            except Exception:
                pass
            continue
        init = getattr(m, "core_init", None)
        if callable(init) and CORE is not None:
            try:
                init(CORE)
            except Exception:
                try:
                    CORE.log("ext module init failed: %s" % name)
                except Exception:
                    pass
        mods.append((name, m))
    _LOADED = mods
    return _LOADED


def reset_for_tests():
    global _LOADED
    _LOADED = None


def _run(handler, method, path, qs, body, fn_name):
    for name, m in _load():
        fn = getattr(m, fn_name, None)
        if not callable(fn):
            continue
        try:
            r = fn(handler, method, path, qs, body)
        except BrokenPipeError:
            return True
        except Exception:
            try:
                _log("%s %s error in %s:\n%s" % (method, path, name, traceback.format_exc(limit=4)))
            except Exception:
                pass
            try:
                handler.send_json({"code": "SH-SYSTEM-001", "error": "星流书阁遇到了一点问题，已经记录下来"}, 500)
            except Exception:
                pass
            return True
        if r:
            return True
    return False


def _log(msg):
    if CORE is not None:
        try:
            CORE.log(msg)
        except Exception:
            pass


def dispatch(handler, method, path, qs, body=None):
    """已登录请求的分发（/api/inbox/、/api/overview/、/api/virtual/、/api/merge/ 等）。"""
    if not isinstance(path, str) or not path.startswith("/api/"):
        return False
    return _run(handler, method, path, qs, body, "handle")


def dispatch_public(handler, method, path, qs, body=None):
    """登录前也可访问的路径分发（手机投递页 /inbox 与 /api/inbox/mobile/*）。"""
    if not isinstance(path, str):
        return False
    if (path not in ("/inbox", "/remote") and not path.startswith("/inbox.") and not path.startswith("/remote.")
            and not path.startswith("/api/inbox/mobile/") and not path.startswith("/api/remote/mobile/")):
        return False
    return _run(handler, method, path, qs, body, "handle_public")
