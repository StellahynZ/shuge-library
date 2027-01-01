#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 · 免依赖与离线资产审计（纯标准库）。

守住两条底线：
  1. 运行时 Python 代码（server.py / upgrade_portable.py / shuge_*.py）只导入标准库或仓库内模块，
     不把第三方 pip 包变成隐式运行依赖；
  2. 前端入口只引用仓库内的本地脚本/样式/图标，不引入 CDN、外域字体或远程脚本。

测试脚本可选用 Playwright 做浏览器回归，不在本审计范围。
"""
import ast
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FAIL = []
PASS = 0


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        print("FAIL %s :: %s" % (name, detail))


def core_python_files():
    names = ["server.py", "upgrade_portable.py"]
    names += sorted(n for n in os.listdir(ROOT)
                    if n.startswith("shuge_") and n.endswith(".py"))
    return names


def check_python_imports():
    local_mods = {os.path.splitext(n)[0] for n in os.listdir(ROOT) if n.endswith(".py")}
    stdlib = set(getattr(sys, "stdlib_module_names", set()))
    if not stdlib:
        # Python 3.9 兼容兜底：无法列出标准库时只跳过
        ok("标准库清单可用", False, "Python 版本过低，无法审计 import")
        return
    bad = []
    for name in core_python_files():
        path = os.path.join(ROOT, name)
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=name)
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue
                if node.module:
                    mods = [node.module.split(".")[0]]
            for m in mods:
                if m in stdlib or m in local_mods or m == "__future__":
                    continue
                bad.append("%s: %s" % (name, m))
    ok("运行时代码只依赖标准库与仓库内模块", not bad, bad[:12])


def check_frontend_assets():
    html_files = [n for n in os.listdir(os.path.join(ROOT, "web")) if n.endswith(".html")]
    bad = []
    attr_re = re.compile(r"""<(?:script|link|img)\b[^>]*?\b(?:src|href)\s*=\s*["']([^"']+)["']""", re.I | re.S)
    for name in html_files:
        path = os.path.join(ROOT, "web", name)
        with open(path, encoding="utf-8", errors="ignore") as f:
            text = f.read()
        for m in attr_re.finditer(text):
            url = m.group(1).strip()
            if not url or url.startswith("#") or url.startswith("data:"):
                continue
            if re.match(r"^(?:https?:)?//", url, re.I):
                bad.append("%s: %s" % (name, url))
            elif url.startswith("/") and not url.startswith("/api/") and not url.startswith("/share/"):
                # 本地绝对路径（如 /app.js）可以接受；外域已在上面拦截
                continue
    ok("前端入口不引用外域脚本/样式/图片", not bad, bad[:12])

    js_files = [n for n in os.listdir(os.path.join(ROOT, "web")) if n.endswith(".js")]
    bad_js = []
    for name in js_files:
        with open(os.path.join(ROOT, "web", name), encoding="utf-8", errors="ignore") as f:
            text = f.read()
        # 允许注释/字符串里出现 https 作为说明；只拦截真正的动态加载外域资源写法
        for pat in (r"""importScripts\s*\(\s*['"]https?:""", r"""import\s+[^;]*?from\s+['"]https?:"""):
            if re.search(pat, text, re.I):
                bad_js.append(name)
    ok("前端脚本无外域 import / importScripts", not bad_js, sorted(set(bad_js)))


def main():
    check_python_imports()
    check_frontend_assets()
    print("\n==== dependency audit: PASS=%d FAIL=%d ====" % (PASS, len(FAIL)))
    if FAIL:
        print("FAILED:", FAIL)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
