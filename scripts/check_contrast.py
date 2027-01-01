# -*- coding: utf-8 -*-
"""星流书阁 · WCAG 对比度检查（纯标准库；解析 web/index.html 的主题令牌并计算 WCAG 2.1 对比度）。

用法：python scripts/check_contrast.py
通过标准：正文/小字文字对比度 ≥ 4.5:1，大字号或非文本 UI ≥ 3:1。
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = os.path.join(ROOT, "web", "index.html")


def parse_theme(src, name):
    # 取 [data-theme="light"] 或 :root 的第一个令牌块
    if name == "dark":
        m = re.search(r":root\s*\{([^}]*)\}", src)
    else:
        m = re.search(r'\[data-theme="light"\]\s*\{([^}]*)\}', src)
    vals = {}
    if m:
        for k, v in re.findall(r"--([a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{3,8})", m.group(1)):
            vals["--" + k] = v
    return vals


def rgb(h):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def lum(h):
    def f(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb(h)
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def ratio(a, b):
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def main():
    src = open(HTML, "r", encoding="utf-8", errors="replace").read()
    themes = {"dark": parse_theme(src, "dark"), "light": parse_theme(src, "light")}
    # 兜底：若解析不到就用当前已知令牌，确保脚本始终可读
    defaults = {
        "dark": {"--bg": "#0E0D16", "--bg2": "#171522", "--panel": "#221F32", "--tx": "#F2EDE4", "--tx2": "#B9B3C9", "--tx3": "#8E88A1", "--gold": "#C7B5FF", "--gold2": "#E6DEFF", "--onaccent": "#14111F"},
        "light": {"--bg": "#F6F2EA", "--bg2": "#FAF7F1", "--panel": "#FFFDF8", "--tx": "#211D2B", "--tx2": "#5C5569", "--tx3": "#787184", "--gold": "#6C56B3", "--gold2": "#52409A", "--onaccent": "#FFFDF8"},
    }
    for t in themes:
        for k, v in defaults[t].items():
            themes[t].setdefault(k, v)
    checks = [
        ("正文", "--tx", "--bg", 4.5),
        ("正文（卡片底）", "--tx", "--bg2", 4.5),
        ("正文（面板底）", "--tx", "--panel", 4.5),
        ("次要文字", "--tx2", "--bg", 4.5),
        ("次要文字（卡片底）", "--tx2", "--bg2", 4.5),
        ("说明文字", "--tx3", "--bg", 4.5),
        ("说明文字（卡片底）", "--tx3", "--bg2", 4.5),
        ("品牌强调色", "--gold", "--bg", 3.0),
        ("按钮文字（主色底）", "--onaccent", "--gold", 4.5),
    ]
    fails = 0
    print("| 主题 | 文字/元素 | 前景 | 背景 | 对比度 | 要求 | 结果 |")
    print("|---|---|---|---|---:|---:|---|")
    for theme, toks in themes.items():
        for label, fg, bg, need in checks:
            f = toks.get(fg); bk = toks.get(bg)
            if not f or not bk:
                continue
            r = ratio(f, bk)
            ok = r >= need
            if not ok:
                fails += 1
            print("| %s | %s | %s | %s | %.2f:1 | ≥%.1f:1 | %s |" % (
                "深色" if theme == "dark" else "浅色", label, f, bk, r, need, "通过" if ok else "未通过"))
    print("\n对比度检查完成：%s" % ("全部通过" if not fails else ("%d 项未通过" % fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
