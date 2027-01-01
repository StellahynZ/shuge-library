#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流引擎 · STELLA 命令行诊断入口（纯标准库、只读、离线）。

用法：
    python scripts/stella.py check [--json] [--layer 舱] [--state 状态] [--q 关键词]
                                             # 能力清单实时状态 + 运行引擎自检（可筛选总览）
    python scripts/stella.py list [--json] [--layer 舱] [--q 关键词]
                                             # 只列六大舱 · 三十项能力清单（不发探测，可筛舱/关键词）
    python scripts/stella.py inspect <文本文件> [--json] [--book-id ID]
                                             # 对文本文件跑一遍只读总成体检
    python scripts/stella.py report [--format md|json] [--out 文件] [--json]
                                             # 生成只读总成报告（总览 + 能力明细 + 自检）

说明：
  - 不启动服务、不联网、不写书库、不改配置；未加载服务端上下文时，
    数据目录 / 书库数据库等检查按源码目录的 data/ 如实探测或跳过；
  - check 在自检出现 fail 时返回退出码 1，便于本地或 CI 当门禁用；
  - 舱 id：ingest / clean / index / curate / guard / lan；状态：ready / degraded / unavailable。
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import shuge_stella as STELLA  # noqa: E402

_MARK = {"ready": "[就绪]", "degraded": "[部分]", "unavailable": "[缺失]"}


def _print_json(obj):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _static_layers():
    layers = []
    for ly in STELLA.LAYERS:
        caps = [STELLA._public_cap(c) for c in STELLA.CAPABILITIES if c["layer"] == ly["id"]]
        row = dict(ly)
        row["capabilities"] = caps
        layers.append(row)
    return layers


def cmd_list(args):
    info = STELLA.engine_info()
    layer_ids = [ly["id"] for ly in STELLA.LAYERS]
    lf = str(getattr(args, "layer", "") or "").strip().lower()
    qs = str(getattr(args, "q", "") or "").strip()
    if lf and lf not in layer_ids:
        print("未知的舱：%s（可选：%s）" % (lf, " / ".join(layer_ids)), file=sys.stderr)
        return 2
    tokens = [t for t in qs.lower().split() if t]
    layers = []
    matched = 0
    for ly in _static_layers():
        if lf and ly["id"] != lf:
            continue
        if tokens:
            caps = []
            for c in ly["capabilities"]:
                hay = " ".join([c["id"], c["name"], c["name_en"], c["summary"], c["entry"],
                                " ".join(c["modules"]), ly["name"], ly["name_en"], ly["badge"]]).lower()
                if all(t in hay for t in tokens):
                    caps.append(c)
            ly = dict(ly)
            ly["capabilities"] = caps
        if not ly["capabilities"]:
            continue
        matched += len(ly["capabilities"])
        layers.append(ly)
    active = bool(lf or tokens)
    data = {"engine": info, "layers": layers, "capability_count": len(STELLA.CAPABILITIES),
            "matched": matched, "filter": {"layer": lf, "q": qs, "active": active}}
    if args.json:
        return _print_json(data)
    print("%s · %s v%s（%d 个舱 · %d 项核心能力）%s" % (
        info["name"], info["code"], info["version"], info["layer_count"], info["capability_count"],
        ("；当前筛选命中 %d 项" % matched) if active else ""))
    print(info["tagline"])
    print(info["boundary"])
    if not layers:
        print("\n没有匹配的能力（可去掉 --layer / --q 重试）。")
        return 0
    for ly in layers:
        print("\n[%s] %s %s（%d 项）— %s" % (ly["badge"], ly["name"], ly["name_en"],
                                             len(ly["capabilities"]), ly["summary"]))
        for c in ly["capabilities"]:
            print("  - %s %s — %s" % (c["name"], c["name_en"], c["summary"]))
            print("      入口：%s" % c["entry"])
    return 0


def cmd_check(args):
    try:
        ov = STELLA.overview(None, q=getattr(args, "q", ""), layer=getattr(args, "layer", ""),
                             state=getattr(args, "state", ""))
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    sc = STELLA.selfcheck(None)
    if args.json:
        _print_json({"overview": ov, "selfcheck": sc})
    else:
        info = ov["engine"]
        sm = ov["summary"]
        print("%s · %s v%s%s" % (
            info["name"], info["code"], info["version"],
            ("（星流书阁 %s）" % info["app_version"]) if info.get("app_version") else ""))
        print("%s" % info["tagline"])
        print("能力：%d 项 · %d 舱；就绪 %d · 部分 %d · 缺失 %d" % (
            sm["capabilities"], sm["layers"], sm["ready"], sm["degraded"], sm["unavailable"]))
        flt = sm.get("filter") or {}
        if flt.get("active"):
            print("筛选：q=%s layer=%s state=%s → 命中 %d 项" % (
                flt.get("q") or "-", flt.get("layer") or "-", flt.get("state") or "-", sm.get("matched", 0)))
        if not ov["layers"]:
            print("\n没有匹配的能力（可去掉 --layer / --state / --q 重试）。")
        for ly in ov["layers"]:
            print("\n[%s] %s %s  (就绪 %d / 部分 %d / 缺失 %d)" % (
                ly["badge"], ly["name"], ly["name_en"], ly["counts"]["ready"],
                ly["counts"]["degraded"], ly["counts"]["unavailable"]))
            for c in ly["capabilities"]:
                print("  %s %s — %s" % (_MARK.get(c["state"], c["state"]), c["name"], c["detail"]))
        ss = sc["summary"]
        print("\n引擎自检：%s（通过 %d · 留意 %d · 异常 %d · 跳过 %d）" % (
            ss["verdict_text"], ss["ok"], ss["warn"], ss["fail"], ss["skip"]))
        mark = {"ok": "[通过]", "warn": "[留意]", "fail": "[异常]", "skip": "[跳过]"}
        for ck in sc["checks"]:
            print("  %s %s — %s" % (mark.get(ck["level"], ck["level"]), ck["name"], ck["detail"]))
    return 1 if sc["summary"]["fail"] else 0


def cmd_report(args):
    try:
        res = STELLA.build_report(None, fmt=args.format)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    if args.out:
        out = os.path.abspath(args.out)
        parent = os.path.dirname(out)
        if parent and not os.path.isdir(parent):
            print("目标目录不存在：%s" % parent, file=sys.stderr)
            return 2
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(res["content"])
        if args.json:
            meta = {k: v for k, v in res.items() if k != "content"}
            meta["out"] = out
            _print_json(meta)
        else:
            print("已写出 %s（%d 字节，格式 %s）" % (os.path.basename(out), res["bytes"], res["format"]))
        return 0
    if args.json:
        _print_json(res)
        return 0
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.stdout.write(res["content"])
    return 0


def cmd_inspect(args):
    path = args.path
    if not os.path.isfile(path):
        print("找不到文本文件：%s" % path, file=sys.stderr)
        return 2
    with open(path, "rb") as f:
        raw = f.read()
    text, enc = "", "utf-8"
    try:
        import shuge_ops
        text, enc = shuge_ops.decode_text(raw)
    except Exception:
        text = raw.decode("utf-8", "replace")
    res = STELLA.inspect_text(text, book_id=args.book_id)
    res["source"] = {"file": os.path.basename(path), "encoding": enc, "bytes": len(raw)}
    if args.json:
        _print_json(res)
        return 0
    inp = res["input"]
    print("星流引擎总成体检（只读）：%s" % res["source"]["file"])
    print("输入：%d 字符（实际体检 %d，截断=%s，解码=%s）" % (
        inp["chars"], inp["inspected_chars"], "是" if inp["truncated"] else "否", enc))
    e = res["encoding"]
    print("编码诊断：%s（kind=%s, ratio=%s）%s" % (
        "需留意" if e["level"] == "warn" else "正常", e["kind"], e["ratio"],
        ("；" + e["message"]) if e["message"] else ""))
    inv = res["invisible"]
    print("不可见字符：可清理 %d 个，保护保留 %d 个" % (inv["removed_total"], inv["kept_total"]))
    p = res["purify"]
    if p["active"]:
        print("净化试算：命中 %d 处（%d 条规则），changed=%s" % (p["hits_total"], p["rules"], p["changed"]))
        for h in p["hits"][:6]:
            print("  - %s ×%d（%s）" % (h.get("name") or h.get("rule_id"), h.get("count") or 0, h.get("action") or ""))
    else:
        print("净化试算：未启用（原文不变；规则集指纹 %s）" % (str(p.get("rules_hash") or "")[:12] or "—"))
    m = res["mojibake"]
    print("乱码修复预览：%s" % ("有高置信候选" if m["changed"] else "无高置信候选（不改原文）"))
    for w in m["warnings"]:
        print("  · %s" % w)
    c = res["clinic"]
    ch = c["changes"]
    print("TXT 排版诊所：changed=%s；粘连 %d / 重复页眉 %d / 空行压缩 %d / 硬换行 %d" % (
        c["changed"], ch.get("glued", 0), ch.get("repeat_headers", 0), ch.get("blank_lines", 0), ch.get("hardwrap", 0)))
    t = res["text"]
    print("文本统计：%d 字符，%d 非空白，%d 汉字，%d 行，%d 段，替换字符 %d" % (
        t["chars"], t["chars_no_ws"], t["cjk"], t["lines"], t["paragraphs"], t["replacement"]))
    for w in res.get("warnings") or []:
        print("提示：%s" % w)
    return 0


def build_parser():
    ap = argparse.ArgumentParser(prog="stella", description="星流引擎 · STELLA 命令行诊断（只读、离线）")
    sub = ap.add_subparsers(dest="cmd")
    p1 = sub.add_parser("check", help="能力清单实时状态 + 运行引擎自检（可筛选总览）")
    p1.add_argument("--json", action="store_true", help="输出 JSON")
    p1.add_argument("--layer", default="", help="可选：只看某个舱（ingest/clean/index/curate/guard/lan）")
    p1.add_argument("--state", default="", help="可选：只看某种状态（ready/degraded/unavailable）")
    p1.add_argument("--q", default="", help="可选：关键词筛选（空格分隔多个词）")
    p1.set_defaults(func=cmd_check)
    p2 = sub.add_parser("list", help="只列能力清单（不发探测，可筛舱/关键词）")
    p2.add_argument("--json", action="store_true", help="输出 JSON")
    p2.add_argument("--layer", default="", help="可选：只看某个舱（ingest/clean/index/curate/guard/lan）")
    p2.add_argument("--q", default="", help="可选：关键词筛选（空格分隔多个词）")
    p2.set_defaults(func=cmd_list)
    p3 = sub.add_parser("inspect", help="对文本文件跑只读总成体检")
    p3.add_argument("path", help="文本文件路径")
    p3.add_argument("--book-id", default="", help="可选：按指定书 ID 应用每本净化设置")
    p3.add_argument("--json", action="store_true", help="输出 JSON")
    p3.set_defaults(func=cmd_inspect)
    p4 = sub.add_parser("report", help="生成只读总成报告（总览 + 能力明细 + 自检）")
    p4.add_argument("--format", default="md", choices=["md", "json"], help="报告格式：md（默认）或 json")
    p4.add_argument("--out", default="", help="写入指定文件；不传则输出到标准输出")
    p4.add_argument("--json", action="store_true", help="以 JSON 结构输出（配合 --out 时只输出元信息）")
    p4.set_defaults(func=cmd_report)
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if not getattr(args, "cmd", None):
        ap.print_help()
        return 0
    return int(args.func(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
