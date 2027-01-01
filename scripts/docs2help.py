# -*- coding: utf-8 -*-
"""星流书阁 · 离线说明书数据生成器（单一事实源 → web/help-data.js）。

用法：
    python scripts/docs2help.py            # 在项目根目录运行，或从任意目录运行均可

输入（项目根目录，自动按脚本位置推导）：
    使用说明书.md
    docs/星流书阁讲解稿.md
输出：
    web/help-data.js   →  window.SHUGE_HELP = {generated, sources, sections:[{t, src, h:[...]}]}

约束：只用标准库；不改源文档；不联网；只把 Markdown 转成纯文本段落（页面端统一转义渲染）。
"""
import json
import os
import re
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "web", "help-data.js")
SOURCES = [
    ("使用说明书", os.path.join(ROOT, "使用说明书.md")),
    ("功能讲解稿", os.path.join(ROOT, "docs", "星流书阁讲解稿.md")),
    ("护读增强", os.path.join(ROOT, "docs", "护读增强说明.md")),
]
MAX_PARAS_PER_SECTION = 40
MAX_PARA_LEN = 1200


def _clean_inline(s):
    s = s.strip()
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)          # 图片
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)      # 链接 → 文本
    s = re.sub(r"`([^`]*)`", r"\1", s)                  # 行内代码
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)            # 粗体
    s = re.sub(r"__([^_]+)__", r"\1", s)
    s = re.sub(r"^\s*>\s?", "", s)                      # 引用
    s = re.sub(r"^\s*[-*+]\s+", "• ", s)                # 无序列表
    s = re.sub(r"^\s*(\d+)\.\s+", r"\1. ", s)           # 有序列表
    s = re.sub(r"<[^>]+>", "", s)                       # 简单 HTML 标签
    s = s.replace("\t", "  ").strip()
    return s


def _join_wrapped(lines):
    out = ""
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if out and re.search(r"[A-Za-z0-9,.;:!?]$", out) and re.match(r"^[A-Za-z0-9]", ln):
            out += " " + ln
        else:
            out += ln
    return out


def parse_markdown(text, src_name):
    sections = []
    cur = None
    buf = []
    in_code = False

    def flush_para():
        nonlocal buf
        if buf:
            para = _join_wrapped(buf)
            buf = []
            para = _clean_inline(para)
            if para and len(para) > 1:
                if len(para) > MAX_PARA_LEN:
                    para = para[:MAX_PARA_LEN].rstrip() + "…"
                if cur is not None and len(cur["h"]) < MAX_PARAS_PER_SECTION:
                    cur["h"].append(para)

    def flush_section():
        nonlocal cur
        flush_para()
        if cur and cur["h"]:
            sections.append(cur)
        cur = None

    for raw in text.splitlines():
        line = raw.rstrip()
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            # 代码块内容压缩为一行说明，最多保留少量
            if cur is not None and line.strip():
                s = line.strip()
                if len(s) <= 160 and not s.startswith("#") and len(cur["h"]) < MAX_PARAS_PER_SECTION:
                    # 只保留直接可读的命令行
                    if re.match(r"^(python|pip|git|bash|sh|curl|docker|chmod|\./|cd |npm|pnpm|yarn|pwsh|powershell|start )", s, re.I):
                        cur["h"].append(s)
            continue
        m2 = re.match(r"^##\s+(.+?)\s*$", line)
        m3 = re.match(r"^###\s+(.+?)\s*$", line)
        if m2:
            title = _clean_inline(m2.group(1))
            flush_section()
            # 跳过目录与历史更新条目
            if title in ("目录", "历史更新") or re.match(r"^V2\.5\.", title):
                cur = None
                continue
            cur = {"t": title, "src": src_name, "h": []}
            continue
        if m3:
            if cur is None:
                continue
            sub = _clean_inline(m3.group(1))
            flush_para()
            if len(cur["h"]) < MAX_PARAS_PER_SECTION:
                cur["h"].append("【" + sub + "】")
            continue
        if cur is None:
            continue
        if not line.strip():
            flush_para()
            continue
        # 跳过表格分隔线与纯分隔线
        if re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", line) and ("-" in line):
            continue
        # 表格转成 "单元格 · 单元格"
        if line.strip().startswith("|") and line.strip().endswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            cur_txt = " · ".join([_clean_inline(c) for c in cells if c.strip()])
            if cur_txt:
                flush_para()
                if len(cur_txt) > 1 and len(cur["h"]) < MAX_PARAS_PER_SECTION:
                    cur["h"].append(cur_txt[:MAX_PARA_LEN])
            continue
        buf.append(line)
        # 列表项 / 引用行单独成段
        if re.match(r"^\s*([-*+]|\d+\.)\s+", line):
            flush_para()
    flush_section()
    return sections


def main():
    all_secs = []
    used = []
    for name, path in SOURCES:
        if not os.path.isfile(path):
            continue
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        secs = parse_markdown(text, name)
        all_secs.extend(secs)
        used.append({"name": name, "file": os.path.relpath(path, ROOT).replace("\\", "/"), "sections": len(secs)})
    data = {
        # 不写时间戳：同一份源文档重复生成的结果逐字节一致，便于 CI 做“生成物是否过期”检查
        "generated": "scripts/docs2help.py",
        "sources": used,
        "sections": all_secs,
    }
    payload = "/* 自动生成：scripts/docs2help.py（源：使用说明书.md · docs/星流书阁讲解稿.md · docs/护读增强说明.md）——请勿手改 */\n" \
              "window.SHUGE_HELP = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(payload)
    print("help-data.js: %d sections, %d bytes" % (len(all_secs), len(payload.encode("utf-8"))))
    for u in used:
        print("  - %s: %d sections (%s)" % (u["name"], u["sections"], u["file"]))


if __name__ == "__main__":
    main()
