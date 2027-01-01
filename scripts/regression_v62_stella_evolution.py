#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""星流书阁 v62 回归：星流引擎 · STELLA v1.1 演化（目录检索 / 书籍一键体检 / 总成报告 / 自检扩到 14→15 项）。

（当前被测版本随主线升级到 v1.2.0：自检 15 项（新增 catalog 能力清单完整性）、SW 缓存 shell-29，
版本号断言同步为 1.2.0；v1.2 新增的能力直达 / 书籍详情快捷入口 / JSON 导出由 v63 回归覆盖。）

覆盖:
  1) 目录检索 filter_overview：按关键词（多词 AND，英文不区分大小写）/ 舱 / 状态筛选，
     summary 全局计数不被筛选污染、matched 与 matched_counts 自洽、非法舱/状态报 ValueError；
  2) 自检新增两项：离线说明书（help-data.js 可解析且节数达标）与离线外壳 Service Worker（CACHE 版本）；
  3) 书籍只读体检 inspect_book：TXT / EPUB 分支、书单 list_inspectable_books、
     缺省/不存在/残缺/DRM/不支持格式/无正文/提取异常 的业务错误码；
  4) 总成报告 build_report：Markdown / JSON 两种格式、文件名 / 字节数 / 抬头 / 三章齐全、
     Markdown 表格转义、非法格式 ValueError；
  5) CLI scripts/stella.py：list --layer/--q、check --q/--state/--layer、report --format/--out，
     非法筛选退出码 2；
  6) HTTP 端到端（隔离临时实例）：/api/engine 筛选、/api/engine/books、/api/engine/inspect_book
     （只读：不改原书文件与阅读进度）、/api/engine/report（md/json/非法格式 400）、
     keep-alive 同连接连续访问新路由、错误目录含 SH-STELLA-003/004、toolbox.js 与 sw.js shell-28；
  7) 浏览器 UI（Playwright）：STELLA 面板 v1.1.0、舱筛选 / 关键词即时筛选（输入框不丢焦点）/
     状态筛选空态 / 一键清除、书籍一键体检渲染、导出总成报告提示与响应、
     刷新后检索词 / 筛选结果 / 选中书 / 书籍体检 / 导出记录全部保留；无外联、无 JS 报错。

用法:
    python scripts/regression_v62_stella_evolution.py
"""
import copy
import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

import shuge_stella as STELLA
import server

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

PASS = 0
FAIL = []

SAMPLE = "第一章 标题。正文粘连在一起超过八个字符了\u200b！\n请收藏本站\n\n\nEND"


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        print("FAIL %s :: %s" % (name, detail))


def _cjk(s):
    return sum(1 for ch in s if "\u4e00" <= ch <= "\u9fff")


# ---------------------------------------------------------------------------
# 单元用例
# ---------------------------------------------------------------------------
def run_unit(tmp):
    # ---------- 1. 版本与错误码定义 ----------
    ok("STELLA 引擎版本已到 1.2.0+（当前 1.2.0）",
       STELLA.ENGINE_VERSION == "1.2.0" and STELLA.health_brief()["version"] == "1.2.0",
       STELLA.ENGINE_VERSION)
    errs = {e[0]: e for e in STELLA._STELLA_ERRORS}
    ok("新增错误码 SH-STELLA-003(400) / SH-STELLA-004(400)",
       errs.get("SH-STELLA-003", [None, None])[1] == 400 and errs.get("SH-STELLA-004", [None, None])[1] == 400
       and "格式" in errs["SH-STELLA-003"][3] and "筛选" in errs["SH-STELLA-004"][3],
       sorted(errs))

    # ---------- 2. 目录检索 filter_overview ----------
    ov = STELLA.overview(None)
    ok("全量 overview 带 matched=30 与未激活 filter",
       ov["summary"].get("matched") == 30 and ov["summary"]["filter"] == {"q": "", "layer": "", "state": "", "active": False}
       and len(ov["layers"]) == 6, ov["summary"])
    ov_before = copy.deepcopy(ov)
    f1 = STELLA.filter_overview(ov, q="疫苗")
    ids1 = [c["id"] for ly in f1["layers"] for c in ly["capabilities"]]
    ok("关键词「疫苗」只命中本地疫苗（q 为纯函数，不改入参）",
       ids1 == ["vaccine"] and f1["summary"]["matched"] == 1
       and f1["summary"]["filter"]["active"] is True and f1["summary"]["filter"]["q"] == "疫苗"
       and f1["layers"][0]["id"] == "clean" and ov == ov_before, ids1)
    f2 = STELLA.filter_overview(ov, layer="clean")
    ids2 = [c["id"] for ly in f2["layers"] for c in ly["capabilities"]]
    ok("按净化舱筛选：2 项能力，且 summary 全局计数不被污染",
       ids2 == ["purify", "vaccine"] and f2["summary"]["matched"] == 2
       and f2["summary"]["capabilities"] == 30 and f2["summary"]["layers"] == 6
       and f2["summary"]["ready"] == ov["summary"]["ready"]
       and sum(f2["summary"]["matched_counts"].values()) == 2
       and len(f2["layers"]) == 1 and f2["layers"][0]["counts"]["ready"] == 2, f2["summary"])
    f3 = STELLA.filter_overview(ov, state="ready")
    ok("按 ready 状态筛选：命中数等于全量就绪数",
       f3["summary"]["matched"] == ov["summary"]["ready"]
       and sum(len(ly["capabilities"]) for ly in f3["layers"]) == ov["summary"]["ready"], f3["summary"])
    f4 = STELLA.filter_overview(ov, q="净化 疫苗")
    ids4 = [c["id"] for ly in f4["layers"] for c in ly["capabilities"]]
    ok("多关键词按 AND 匹配（净化 + 疫苗 → 命中 1 项）",
       ids4 == ["vaccine"] and f4["summary"]["matched"] == 1, ids4)
    f5 = STELLA.filter_overview(ov, q="绝对不存在的关键词xyz")
    ok("关键词无命中时 layers 为空且 matched=0",
       f5["layers"] == [] and f5["summary"]["matched"] == 0
       and f5["summary"]["filter"]["active"] is True, f5["summary"])
    f6 = STELLA.filter_overview(ov, layer="clean", q="疫苗", state="ready")
    ids6 = [c["id"] for ly in f6["layers"] for c in ly["capabilities"]]
    ok("舱 + 关键词 + 状态组合筛选生效", ids6 == ["vaccine"], ids6)
    bad = []
    for kw in ({"layer": "nope"}, {"state": "broken"}, {"layer": "CLEAN!"}):
        try:
            STELLA.filter_overview(ov, **kw)
            bad.append(kw)
        except ValueError:
            pass
    ok("非法舱 / 状态一律 ValueError（3 组）", not bad, bad)

    fake = {
        "summary": {"capabilities": 4, "layers": 2, "ready": 2, "degraded": 1, "unavailable": 1,
                    "state_text": dict(STELLA.STATE_TEXT)},
        "layers": [
            {"id": "ingest", "name": "解析舱", "name_en": "Ingest", "badge": "解", "summary": "s1",
             "counts": {"ready": 2, "degraded": 0, "unavailable": 0},
             "capabilities": [
                 {"id": "a", "name": "甲能力", "name_en": "Alpha", "layer": "ingest", "state": "ready",
                  "state_text": "就绪", "summary": "解析电子书", "entry": "/a", "detail": "ok",
                  "modules": ["m1.py"], "facts": {}},
                 {"id": "b", "name": "乙能力", "name_en": "Beta", "layer": "ingest", "state": "degraded",
                  "state_text": "部分可用", "summary": "半可用", "entry": "/b", "detail": "部分",
                  "modules": ["m2.py"], "facts": {}},
             ]},
            {"id": "lan", "name": "联通舱", "name_en": "Link", "badge": "联", "summary": "s2",
             "counts": {"ready": 0, "degraded": 0, "unavailable": 2},
             "capabilities": [
                 {"id": "c", "name": "丙能力", "name_en": "Gamma", "layer": "lan", "state": "unavailable",
                  "state_text": "不可用", "summary": "局域网", "entry": "/c", "detail": "缺失",
                  "modules": ["m3.py"], "facts": {}},
                 {"id": "d", "name": "丁能力", "name_en": "Delta", "layer": "lan", "state": "unavailable",
                  "state_text": "不可用", "summary": "离线", "entry": "/d", "detail": "缺失",
                  "modules": ["m4.py"], "facts": {}},
             ]},
        ],
    }
    fs = STELLA.filter_overview(fake, state="unavailable")
    ok("合成样例：按 unavailable 筛选命中 2 项且只留联通舱",
       fs["summary"]["matched"] == 2 and [ly["id"] for ly in fs["layers"]] == ["lan"]
       and fs["layers"][0]["counts"] == {"ready": 0, "degraded": 0, "unavailable": 2}
       and fs["summary"]["matched_counts"] == {"ready": 0, "degraded": 0, "unavailable": 2}
       and fs["summary"]["ready"] == 2, fs["summary"])
    fl = STELLA.filter_overview(fake, layer="ingest", state="degraded")
    ok("合成样例：舱 + 状态叠加只留乙能力，分舱计数按命中项重算",
       [c["id"] for ly in fl["layers"] for c in ly["capabilities"]] == ["b"]
       and fl["layers"][0]["counts"] == {"ready": 0, "degraded": 1, "unavailable": 0}, fl["summary"])
    fq = STELLA.filter_overview(fake, q="alpha")
    ok("合成样例：英文关键词不区分大小写命中 Alpha", [c["id"] for ly in fq["layers"] for c in ly["capabilities"]] == ["a"], "")
    fq2 = STELLA.filter_overview(fake, q="解析电子书 m1")
    ok("合成样例：多词 AND 命中（含模块名 m1.py）", [c["id"] for ly in fq2["layers"] for c in ly["capabilities"]] == ["a"], "")
    fc = STELLA.filter_overview(fake, layer="curate")
    ok("合成样例：合法舱无命中时返回空 layers", fc["layers"] == [] and fc["summary"]["matched"] == 0, fc["summary"])

    # ---------- 3. 自检 14 项（新增 manual / sw） ----------
    sc = STELLA.selfcheck(None)
    ids = [ck["id"] for ck in sc["checks"]]
    byid = {ck["id"]: ck for ck in sc["checks"]}
    ok("自检 15 项且顺序固定（errors 后为 catalog，static 后为 manual / sw / no_outbound）",
       len(ids) == 15 and sc["summary"]["total"] == 15
       and ids[-6:] == ["errors", "catalog", "static", "manual", "sw", "no_outbound"],
       ids)
    ok("catalog 自检：6 舱 30 项声明完整、探测覆盖 30/30（ok）",
       byid["catalog"]["level"] == "ok" and "6 舱 30 项" in byid["catalog"]["detail"]
       and "30/30" in byid["catalog"]["detail"], byid["catalog"])
    ok("manual 自检：离线说明书 43 节 · 3 份来源（ok）",
       byid["manual"]["level"] == "ok" and "43 节" in byid["manual"]["detail"]
       and "3 份来源" in byid["manual"]["detail"], byid["manual"])
    ok("sw 自检：离线外壳缓存 shell-29（ok）",
       byid["sw"]["level"] == "ok" and "shuge-v29-20270101-shell-29" in byid["sw"]["detail"], byid["sw"])
    ok("自检汇总无异常", sc["summary"]["fail"] == 0 and sc["summary"]["warn"] == 0, sc["summary"])

    # ---------- 4. 书籍只读体检 inspect_book（DummyCore） ----------
    lib = os.path.join(tmp, "dummy_lib")
    os.makedirs(lib, exist_ok=True)
    with open(os.path.join(lib, "a.txt"), "w", encoding="utf-8") as f:
        f.write(SAMPLE)
    with open(os.path.join(lib, "e.epub"), "wb") as f:
        f.write(b"PK\x03\x04dummy")
    with open(os.path.join(lib, "c.cbz"), "wb") as f:
        f.write(b"PK\x03\x04dummy")

    class _Conn:
        def close(self):
            pass

    class _DummyCore:
        DATA_DIR = os.path.join(tmp, "dummy_data")
        LIB_DIR = lib
        TEXT_READ_EXTS = {"txt"}
        VERSION = "V-TEST"

        def __init__(self):
            self.books = {
                "t1": {"id": "t1", "title": "测试样书", "author": "作者甲", "ext": "txt", "relpath": "a.txt",
                       "broken": False, "drm": None, "name": "a.txt"},
                "ep1": {"id": "ep1", "title": "EPUB样书", "author": "", "ext": "epub", "relpath": "e.epub",
                        "broken": False, "drm": None, "name": "e.epub"},
                "br1": {"id": "br1", "title": "残缺书", "ext": "txt", "relpath": "a.txt", "broken": True,
                        "drm": None, "name": "a.txt"},
                "dr1": {"id": "dr1", "title": "加密书", "ext": "txt", "relpath": "a.txt", "broken": False,
                        "drm": "encrypted", "name": "a.txt"},
                "cb1": {"id": "cb1", "title": "漫画书", "ext": "cbz", "relpath": "c.cbz", "broken": False,
                        "drm": None, "name": "c.cbz"},
                "boom": {"id": "boom", "title": "坏文件", "ext": "txt", "relpath": "a.txt", "broken": False,
                         "drm": None, "name": "a.txt"},
                "empty1": {"id": "empty1", "title": "空书", "ext": "txt", "relpath": "a.txt", "broken": False,
                           "drm": None, "name": "a.txt"},
            }

        def log(self, *a, **k):
            pass

        def db(self):
            return _Conn()

        def get_book(self, conn, bid, uid=1):
            return self.books.get(bid)

        def _book_drm(self, b):
            return bool(b.get("drm"))

        def txt_get(self, bid, full):
            if bid == "boom":
                raise RuntimeError("parse failed")
            if bid == "empty1":
                return {"text": "   \n  "}
            return {"text": SAMPLE}

        def epub_to_text(self, full):
            return "电子书第一段。\n\n\n电子书第二段。"

    old_core = STELLA.CORE
    STELLA.CORE = _DummyCore()
    try:
        r = STELLA.inspect_book("t1", uid=None)
        bk = r["input"].get("book") or {}
        ok("inspect_book TXT：只读体检样书并带书籍抬头",
           r.get("ok") is True and bk.get("id") == "t1" and bk.get("title") == "测试样书"
           and bk.get("author") == "作者甲" and bk.get("format") == "txt"
           and bk.get("source_chars") == len(SAMPLE) and r["input"]["chars"] == len(SAMPLE)
           and r["input"]["book_id"] == "t1" and r["text"]["cjk"] == _cjk(SAMPLE)
           and r["invisible"]["removed_total"] == 1 and r["clinic"]["changes"].get("glued") == 1,
           (bk, r.get("text")))
        re1 = STELLA.inspect_book("ep1")
        ok("inspect_book EPUB 容器走 epub_to_text 分支",
           re1["input"]["book"]["format"] == "epub"
           and re1["input"]["book"]["source_chars"] == len("电子书第一段。\n\n\n电子书第二段。")
           and re1["text"]["cjk"] == _cjk("电子书第一段。\n\n\n电子书第二段。"),
           re1["input"].get("book"))

        def _err_of(bid):
            try:
                STELLA.inspect_book(bid)
                return None
            except STELLA.BookInspectError as e:
                return (e.code, e.status, e.message)

        ok("inspect_book 缺书籍编号 → SH-VALIDATION-005 (400)",
           _err_of("")[:2] == ("SH-VALIDATION-005", 400), _err_of(""))
        ok("inspect_book 找不到书 → SH-BOOK-001 (404)",
           _err_of("nope")[:2] == ("SH-BOOK-001", 404), _err_of("nope"))
        ok("inspect_book 残缺书 → SH-BOOK-003 (400)",
           _err_of("br1")[:2] == ("SH-BOOK-003", 400), _err_of("br1"))
        ok("inspect_book DRM 加密书 → SH-BOOK-004 (400)",
           _err_of("dr1")[:2] == ("SH-BOOK-004", 400), _err_of("dr1"))
        ok("inspect_book 漫画等不支持格式 → SH-BOOK-002 (400)",
           _err_of("cb1")[:2] == ("SH-BOOK-002", 400), _err_of("cb1"))
        ok("inspect_book 提取异常 / 无正文 → SH-BOOK-003 (400)",
           _err_of("boom")[:2] == ("SH-BOOK-003", 400) and _err_of("empty1")[:2] == ("SH-BOOK-003", 400),
           (_err_of("boom"), _err_of("empty1")))
        ok("BookInspectError 带可读中文 message",
           "书" in (_err_of("nope") or ("", 0, ""))[2] and "加密" in (_err_of("dr1") or ("", 0, ""))[2],
           (_err_of("nope"), _err_of("dr1")))
    finally:
        STELLA.CORE = old_core

    # ---------- 5. 总成报告 build_report ----------
    rep = STELLA.build_report(None, "md")
    c = rep.get("content") or ""
    ok("Markdown 报告：格式 / 文件名 / mime / 字节数自洽",
       rep.get("ok") is True and rep.get("format") == "md"
       and re.match(r"^stella-report-\d{8}-\d{6}\.md$", rep.get("filename") or "")
       and rep.get("mime") == "text/markdown; charset=utf-8"
       and rep.get("bytes") == len(c.encode("utf-8")) and rep.get("bytes", 0) > 3000,
       (rep.get("filename"), rep.get("bytes")))
    ok("Markdown 报告抬头与三章齐全",
       c.startswith("# 星流书阁 · 星流引擎 STELLA 总成报告\n")
       and "- 引擎：星流引擎 · STELLA v1.2.0" in c
       and "## 一、能力总览" in c and "## 二、能力明细" in c and "## 三、引擎自检" in c
       and "30 项能力 · 6 个舱：" in c, c[:240])
    ok("Markdown 报告含六舱明细表与 15 项自检行",
       all(("### %s %s" % (ly["name"], ly["name_en"])) in c for ly in STELLA.LAYERS)
       and "| 能力 | 状态 | 实测明细 | 入口 |" in c
       and "| 检查项 | 结果 | 明细 |" in c
       and "离线说明书" in c and "离线外壳 Service Worker" in c
       and ("离线说明书 %d 节" % 43) in c
       and "本报告由星流引擎 STELLA 在本机只读生成，完全离线，不含任何外发数据。" in c, "")
    ok("Markdown 报告自检结论与汇总行存在",
       "结论：" in c and ("通过 %d" % rep["selfcheck"].get("ok", -1)) in c
       and "%-" not in c, rep.get("selfcheck"))
    rj = STELLA.build_report(None, "json")
    jo = json.loads(rj.get("content") or "{}")
    ok("JSON 报告：可解析且含 engine / overview / selfcheck",
       rj.get("format") == "json" and (rj.get("filename") or "").endswith(".json")
       and rj.get("mime") == "application/json; charset=utf-8"
       and rj.get("bytes") == len((rj.get("content") or "").encode("utf-8"))
       and jo.get("ok") is True and (jo.get("engine") or {}).get("version") == "1.2.0"
       and (jo.get("overview") or {}).get("summary", {}).get("capabilities") == 30
       and (jo.get("selfcheck") or {}).get("summary", {}).get("total") == 15, (rj.get("filename"), list(jo)))
    bad_fmt = False
    try:
        STELLA.build_report(None, "xml")
    except ValueError:
        bad_fmt = True
    ok("build_report 非法格式 ValueError", bad_fmt, "")
    ok("_md_cell 转义竖线与换行",
       STELLA._md_cell("a|b\nc") == "a\\|b c", STELLA._md_cell("a|b\nc"))


# ---------------------------------------------------------------------------
# CLI 用例
# ---------------------------------------------------------------------------
def _run_cli(args, timeout=180):
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([sys.executable, os.path.join(HERE, "stella.py")] + args,
                       cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=timeout, env=env)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def _json_of(text):
    try:
        return json.loads(text)
    except Exception:
        return {}


def run_cli(tmp):
    rc, out, err = _run_cli(["list", "--json", "--layer", "clean"])
    j = _json_of(out)
    ok("CLI list --layer clean：退出码 0，命中 2 项且只留净化舱",
       rc == 0 and j.get("capability_count") == 30 and j.get("matched") == 2
       and len(j.get("layers") or []) == 1 and j["layers"][0]["id"] == "clean"
       and [c["id"] for c in j["layers"][0]["capabilities"]] == ["purify", "vaccine"]
       and (j.get("filter") or {}).get("active") is True, (rc, out[:200], err[:200]))
    rc, out, err = _run_cli(["list", "--json", "--q", "疫苗"])
    j = _json_of(out)
    ok("CLI list --q 疫苗：命中且含 vaccine",
       rc == 0 and j.get("matched", 0) >= 1
       and any(c["id"] == "vaccine" for ly in j.get("layers") or [] for c in ly.get("capabilities") or []),
       (rc, out[:200], err[:200]))
    rc, out, err = _run_cli(["list", "--layer", "nope"])
    ok("CLI list 非法舱：退出码 2 并提示可选舱", rc == 2 and "未知的舱" in err, (rc, err[:160]))
    rc, out, err = _run_cli(["list", "--json", "--q", "绝对不存在的关键词xyz"])
    j = _json_of(out)
    ok("CLI list 无命中：退出码 0、layers 为空、matched=0",
       rc == 0 and j.get("layers") == [] and j.get("matched") == 0, (rc, out[:160]))

    rc, out, err = _run_cli(["check", "--json", "--q", "疫苗", "--state", "ready"])
    cj = _json_of(out)
    ovj = cj.get("overview") or {}
    ok("CLI check --q 疫苗 --state ready：筛选生效且自检 15 项",
       rc == 0 and (ovj.get("summary") or {}).get("matched") == 1
       and (ovj.get("summary") or {}).get("filter", {}).get("active") is True
       and ((ovj.get("layers") or [{}])[0].get("capabilities") or [{}])[0].get("id") == "vaccine"
       and (cj.get("selfcheck") or {}).get("summary", {}).get("total") == 15,
       (rc, str(ovj.get("summary"))[:200], err[:200]))
    rc, out, err = _run_cli(["check", "--state", "nope"])
    ok("CLI check 非法状态：退出码 2", rc == 2 and "未知的状态" in err, (rc, err[:160]))

    rc, out, err = _run_cli(["report", "--json"])
    rj = _json_of(out)
    ok("CLI report --json：返回 Markdown 报告信封",
       rc == 0 and rj.get("format") == "md" and rj.get("bytes", 0) > 3000
       and (rj.get("content") or "").startswith("# 星流书阁 · 星流引擎 STELLA 总成报告")
       and (rj.get("content") or "").find("v1.2.0") >= 0, (rc, out[:160], err[:200]))
    fp = os.path.join(tmp, "stella-report.md")
    rc, out, err = _run_cli(["report", "--out", fp])
    ok("CLI report --out：写出 Markdown 文件并打印字节数",
       rc == 0 and os.path.isfile(fp) and "已写出" in out and "字节" in out
       and open(fp, "r", encoding="utf-8").read().startswith("# 星流书阁 · 星流引擎 STELLA 总成报告"),
       (rc, out[:160], err[:200]))
    fpj = os.path.join(tmp, "stella-report.json")
    rc, out, err = _run_cli(["report", "--format", "json", "--out", fpj, "--json"])
    meta = _json_of(out)
    try:
        jo = json.loads(open(fpj, "r", encoding="utf-8").read())
    except Exception:
        jo = {}
    ok("CLI report --format json --out：写出可解析 JSON 报告且元信息含 out",
       rc == 0 and jo.get("ok") is True and (jo.get("overview") or {}).get("summary", {}).get("capabilities") == 30
       and meta.get("format") == "json" and meta.get("out", "").endswith("stella-report.json")
       and "content" not in meta, (rc, out[:160], err[:160]))
    rc, out, err = _run_cli(["report", "--format", "xml"])
    ok("CLI report 非法格式由 argparse 拒绝（退出码 2）", rc == 2, rc)


# ---------------------------------------------------------------------------
# HTTP 端到端
# ---------------------------------------------------------------------------
def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _find_chrome():
    cands = [
        os.environ.get("CHROME_PATH", ""),
        shutil.which("chromium") or "",
        "/usr/local/bin/chromium",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for p in cands:
        if p and os.path.exists(p):
            return p
    return ""


class _Client:
    def __init__(self, base, port):
        self.base = base
        self.port = port
        self.csrf = ""

    def req(self, method, path, raw=None, body=None, headers=None):
        h = {"Accept": "*/*", "Origin": "http://127.0.0.1:%d" % self.port,
             "X-CSRF-Token": self.csrf}
        if body is not None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            h["Content-Type"] = "application/json"
        if headers:
            h.update(headers)
        r = urllib.request.Request(self.base + path, data=raw, headers=h, method=method)
        try:
            resp = urllib.request.urlopen(r, timeout=60)
            return resp.status, resp.read(), dict(resp.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)
        except Exception as e:
            return -1, repr(e).encode("utf-8"), {}

    def upload(self, filename, data):
        return self.req("POST", "/api/upload", raw=data, headers={
            "Content-Type": "application/octet-stream",
            "X-File-Name": urllib.parse.quote(filename),
        })

    def get_json(self, path):
        st, body, _ = self.req("GET", path)
        try:
            return st, json.loads(body.decode("utf-8", "replace"))
        except Exception:
            return st, {}

    def post_json(self, path, body):
        st, raw, _ = self.req("POST", path, body=body)
        try:
            return st, json.loads(raw.decode("utf-8", "replace"))
        except Exception:
            return st, {}


def _book_item(booksj, bid):
    items = booksj.get("items") if isinstance(booksj, dict) else None
    if items is None and isinstance(booksj, dict):
        items = booksj.get("books")
    for it in (items or []):
        if isinstance(it, dict) and it.get("id") == bid:
            return it
    return None


def run_http_e2e(tmp):
    port = _free_port()
    inst = os.path.join(tmp, "e2e")
    lib = os.path.join(inst, "books")
    data = os.path.join(inst, "data")
    os.makedirs(lib)
    os.makedirs(data)
    cfg = os.path.join(inst, "config.json")
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump({"library_dir": lib, "port": port, "share_mode": False,
                   "fulltext": False, "auto_backup_daily": False}, f, ensure_ascii=False)
    proc = None
    try:
        proc = subprocess.Popen(
            [sys.executable, "server.py", "--port", str(port), "--library", lib,
             "--data-dir", data, "--config", cfg, "--host", "127.0.0.1", "--no-browser"],
            cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = "http://127.0.0.1:%d" % port
        ready = False
        t0 = time.time()
        while time.time() - t0 < 25:
            try:
                r = urllib.request.urlopen(base + "/api/ping", timeout=2)
                if r.status < 500:
                    ready = True
                    break
            except Exception:
                time.sleep(0.35)
        ok("HTTP 端到端临时实例就绪", ready, "port=%d" % port)
        if not ready:
            return
        c = _Client(base, port)
        st, boot = c.get_json("/api/bootstrap")
        c.csrf = ((boot.get("auth") or {}).get("csrf") or boot.get("csrf") or "")
        ok("HTTP 端到端取到 CSRF", bool(c.csrf), "HTTP %s" % st)

        # 上传一本样书（正文用 SAMPLE，含零宽空格与粘连标题/空行）
        st, body, _ = c.upload("引擎样书.txt", SAMPLE.encode("utf-8"))
        uj = _json_of(body.decode("utf-8", "replace"))
        bid = uj.get("id") or ""
        ok("HTTP 上传样书入库", st == 200 and bool(bid), (st, str(uj)[:160]))
        if not bid:
            return
        bpath = os.path.join(lib, uj.get("relpath") or uj.get("name") or "")
        if not os.path.isfile(bpath):
            # 上传接口可能把文件放在书库子目录，按文件名兜底查找
            for root, _dirs, files in os.walk(lib):
                for fn in files:
                    if fn.endswith(".txt"):
                        bpath = os.path.join(root, fn)
        sha_before = hashlib.sha256(open(bpath, "rb").read()).hexdigest() if os.path.isfile(bpath) else ""
        st, books_before = c.get_json("/api/books")
        it_before = _book_item(books_before, bid) or {}
        ok("样书初始阅读进度为 0（未读）",
           it_before.get("pct") in (0, 0.0) and it_before.get("last_read") in (0, None),
           it_before)

        # ---------- GET /api/engine 筛选 ----------
        st, f1 = c.get_json("/api/engine?layer=clean")
        ok("GET /api/engine?layer=clean：只留净化舱 2 项且全局计数不变",
           st == 200 and f1.get("summary", {}).get("matched") == 2
           and f1["summary"].get("capabilities") == 30 and len(f1.get("layers") or []) == 1
           and f1["layers"][0]["id"] == "clean" and f1["summary"]["filter"]["active"] is True
           and [x["id"] for x in f1["layers"][0]["capabilities"]] == ["purify", "vaccine"],
           (st, str(f1.get("summary"))[:160]))
        st, f2 = c.get_json("/api/engine?" + urllib.parse.urlencode({"q": "疫苗", "state": "ready"}))
        ok("GET /api/engine?q=疫苗&state=ready：命中本地疫苗",
           st == 200 and f2.get("summary", {}).get("matched") == 1
           and f2["layers"][0]["capabilities"][0]["id"] == "vaccine"
           and f2["summary"]["filter"]["q"] == "疫苗", (st, str(f2.get("summary"))[:160]))
        st, f3 = c.get_json("/api/engine?state=unavailable")
        ok("GET /api/engine?state=unavailable：命中数等于全局不可用数",
           st == 200 and f3.get("summary", {}).get("matched") == f3["summary"].get("unavailable", -1),
           (st, f3.get("summary")))
        st, j = c.get_json("/api/engine?layer=nope")
        ok("GET /api/engine?layer=nope → 400 + SH-STELLA-004", st == 400 and j.get("code") == "SH-STELLA-004", (st, j))
        st, j = c.get_json("/api/engine?state=broken")
        ok("GET /api/engine?state=broken → 400 + SH-STELLA-004", st == 400 and j.get("code") == "SH-STELLA-004", (st, j))

        # ---------- GET /api/engine/books ----------
        st, bk = c.get_json("/api/engine/books")
        blist = bk.get("books") or []
        ok("GET /api/engine/books：列出可体检文字类书籍（1 本样书）",
           st == 200 and bk.get("ok") is True and bk.get("total_inspectable") == 1
           and bk.get("total_books", 0) >= 1 and len(blist) == 1
           and blist[0]["id"] == bid and blist[0]["format"] == "txt" and blist[0]["title"],
           (st, str(bk)[:200]))
        ok("可体检书单不含本地绝对路径",
           lib not in json.dumps(bk, ensure_ascii=False) and REPO not in json.dumps(bk, ensure_ascii=False), "")

        # ---------- GET /api/engine/selfcheck 15 项 ----------
        st, sj = c.get_json("/api/engine/selfcheck")
        s2 = sj.get("summary") or {}
        sby = {x["id"]: x for x in sj.get("checks") or []}
        ok("GET /api/engine/selfcheck：15 项、无异常，manual / sw / catalog 通过",
           st == 200 and s2.get("total") == 15 and s2.get("fail") == 0
           and sby.get("manual", {}).get("level") == "ok" and sby.get("sw", {}).get("level") == "ok"
           and sby.get("catalog", {}).get("level") == "ok"
           and sby.get("library", {}).get("level") == "ok", (st, s2))

        # ---------- GET /api/engine/report ----------
        st, rep = c.get_json("/api/engine/report?format=md")
        rc_ = rep.get("content") or ""
        ok("GET /api/engine/report?format=md：200，抬头/v1.2.0/三章/字节数自洽",
           st == 200 and rep.get("ok") is True and rep.get("format") == "md"
           and rc_.startswith("# 星流书阁 · 星流引擎 STELLA 总成报告")
           and "STELLA v1.2.0" in rc_ and "## 一、能力总览" in rc_ and "## 二、能力明细" in rc_
           and "## 三、引擎自检" in rc_ and "离线说明书" in rc_
           and rep.get("bytes") == len(rc_.encode("utf-8"))
           and re.match(r"^stella-report-\d{8}-\d{6}\.md$", rep.get("filename") or ""),
           (st, rep.get("filename"), rep.get("bytes")))
        ok("报告抬头带星流书阁版本且不泄露实例路径",
           ("星流书阁版本：%s" % server.VERSION) in rc_
           and data not in rc_ and lib not in rc_, rc_[:160])
        st, rep_def = c.get_json("/api/engine/report")
        ok("GET /api/engine/report 默认格式为 md",
           st == 200 and rep_def.get("format") == "md" and (rep_def.get("filename") or "").endswith(".md"), st)
        st, repj = c.get_json("/api/engine/report?format=json")
        try:
            rjo = json.loads(repj.get("content") or "{}")
        except Exception:
            rjo = {}
        ok("GET /api/engine/report?format=json：content 为可解析 JSON 报告",
           st == 200 and repj.get("format") == "json" and (repj.get("filename") or "").endswith(".json")
           and rjo.get("ok") is True and (rjo.get("overview") or {}).get("summary", {}).get("capabilities") == 30
           and (rjo.get("selfcheck") or {}).get("summary", {}).get("total") == 15, (st, list(rjo)))
        st, j = c.get_json("/api/engine/report?format=xml")
        ok("GET /api/engine/report?format=xml → 400 + SH-STELLA-003", st == 400 and j.get("code") == "SH-STELLA-003", (st, j))

        # ---------- POST /api/engine/inspect_book ----------
        st, br = c.post_json("/api/engine/inspect_book", {"book_id": bid})
        bkin = (br.get("input") or {}).get("book") or {}
        ok("POST /api/engine/inspect_book：只读体检书库样书 200",
           st == 200 and br.get("ok") is True and bkin.get("id") == bid
           and bkin.get("format") == "txt" and bkin.get("source_chars") == len(SAMPLE)
           and br["input"]["chars"] == len(SAMPLE) and br["text"]["cjk"] == _cjk(SAMPLE)
           and br["invisible"]["removed_total"] == 1 and br["clinic"]["changes"].get("glued") == 1,
           (st, str(br)[:200]))
        sha_after = hashlib.sha256(open(bpath, "rb").read()).hexdigest() if os.path.isfile(bpath) else ""
        st, books_after = c.get_json("/api/books")
        it_after = _book_item(books_after, bid) or {}
        ok("书籍体检不改原书文件（sha256 不变）",
           bool(sha_before) and sha_before == sha_after, (sha_before[:12], sha_after[:12]))
        ok("书籍体检不写阅读进度（pct / last_read / cur 仍为 0）",
           it_after.get("pct") in (0, 0.0) and it_after.get("last_read") in (0, None)
           and it_after.get("cur") in (0, None), it_after)
        st, j = c.post_json("/api/engine/inspect_book", {})
        ok("POST /api/engine/inspect_book 缺 book_id → 400 + SH-VALIDATION-005",
           st == 400 and j.get("code") == "SH-VALIDATION-005" and "书" in (j.get("error") or ""), (st, j))
        st, j = c.post_json("/api/engine/inspect_book", {"book_id": "nope000"})
        ok("POST /api/engine/inspect_book 不存在的书 → 404 + SH-BOOK-001",
           st == 404 and j.get("code") == "SH-BOOK-001", (st, j))

        # ---------- keep-alive 同连接连续访问新老路由 ----------
        def _ka_pair(conn, method, path, body=None):
            h = {"Accept": "*/*"}
            payload = None
            if body is not None:
                payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
                h["Content-Type"] = "application/json"
                h["X-CSRF-Token"] = c.csrf
            conn.request(method, path, body=payload, headers=h)
            rr = conn.getresponse()
            return rr.status, rr.read()

        ka_ok = True
        ka_detail = []
        try:
            hc = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
            for method, path, body, minlen in (
                ("GET", "/api/engine?" + urllib.parse.urlencode({"q": "净化"}), None, 300),
                ("GET", "/api/engine/books", None, 100),
                ("GET", "/api/engine/report?format=md", None, 2000),
                ("POST", "/api/engine/inspect_book", {"book_id": bid}, 300),
                ("POST", "/api/engine/inspect_book", {}, 50),
            ):
                stx, rawx = _ka_pair(hc, method, path, body)
                exp = 200 if body != {} else 400
                if stx != exp or len(rawx) < minlen or _json_of(rawx.decode("utf-8", "replace")) == {}:
                    ka_ok = False
                    ka_detail.append((path, stx, len(rawx)))
            stp, rawp = _ka_pair(hc, "GET", "/api/ping")
            hc.close()
            if stp != 200 or _json_of(rawp.decode("utf-8", "replace")) == {}:
                ka_ok = False
                ka_detail.append(("ping", stp, rawp[:80]))
        except Exception as e:
            ka_ok = False
            ka_detail.append(repr(e))
        ok("keep-alive 同连接连续访问 /api/engine* 新旧路由后再 /api/ping 正常", ka_ok, ka_detail)

        # ---------- 错误目录 / 前端外壳 ----------
        st, cat = c.get_json("/api/errors/catalog")
        codes = {x.get("code") for x in (cat.get("items") or []) if isinstance(x, dict)}
        ok("GET /api/errors/catalog 可查到 SH-STELLA-003 / SH-STELLA-004",
           st == 200 and {"SH-STELLA-001", "SH-STELLA-002", "SH-STELLA-003", "SH-STELLA-004"} <= codes, (st, len(codes)))
        st, body, _ = c.req("GET", "/toolbox.js")
        tb = body.decode("utf-8", "replace")
        ok("GET /toolbox.js 含 v1.1 新函数与新接口",
           st == 200 and all(x in tb for x in (
               "function stellaFilterState", "function stellaApplyFilter", "function stellaInspectBookRun",
               "function stellaReport", "/api/engine/report?format=", "/api/engine/inspect_book",
               "/api/engine/books", "stella-filter-layer", "stella-filter-state", "stella-filter-reset",
               "stella-inspect-book", "stella-report")), st)
        st, body, _ = c.req("GET", "/sw.js")
        sw = body.decode("utf-8", "replace")
        ok("GET /sw.js 缓存名已升 shell-29", st == 200 and "shuge-v29-20270101-shell-29" in sw, st)

        # ---------- 浏览器 UI ----------
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            ok("Playwright 可用（浏览器 UI 回归）", False, repr(e))
            return
        chrome = _find_chrome()
        ok("Chromium / Edge 可定位", bool(chrome), chrome)
        if not chrome:
            return
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chrome, headless=True,
                                         args=["--no-sandbox", "--disable-extensions", "--no-proxy-server"])
            bctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                       service_workers="block", accept_downloads=True)
            pg = bctx.new_page()
            perr, outbound = [], []

            def _track(url):
                host = (urllib.parse.urlparse(url).hostname or "").lower()
                if url.startswith(base) or host.endswith("kaspersky-labs.com"):
                    return
                outbound.append(url)

            pg.on("pageerror", lambda e: perr.append(str(e)))
            pg.on("request", lambda r: _track(r.url))
            pg.goto(base + "/", wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books)", timeout=20000)
            pg.evaluate("() => openSettings()")
            pg.wait_for_function(
                "() => !!document.querySelector('#tb-entry [data-tb-open=\"stella\"]')", timeout=10000)
            pg.click('#tb-entry [data-tb-open="stella"]')
            pg.wait_for_function(
                "() => { const b = document.getElementById('tb-st-body');"
                " return !!b && document.querySelectorAll('.tb-st-layer').length === 6"
                " && document.querySelectorAll('.tb-st-cap').length === 30"
                " && document.querySelectorAll('#tb-st-book option').length >= 2; }", timeout=15000)
            v = pg.evaluate("""() => ({
              title: (document.querySelector('#tb-st-body .tb-st-title') || {}).textContent || '',
              q: !!document.getElementById('tb-st-q'),
              layerChips: Array.from(document.querySelectorAll('#tb-st-layer-chips .tb-chip')).map(x => x.textContent.trim()),
              stateChips: Array.from(document.querySelectorAll('#tb-st-state-chips .tb-chip')).map(x => x.textContent.trim()),
              match: (document.getElementById('tb-st-match') || {}).textContent || '',
              sel: Array.from(document.querySelectorAll('#tb-st-book option')).map(x => x.textContent.trim()),
              meta: (document.getElementById('tb-st-book-meta') || {}).textContent || '',
              reportBtn: !!document.querySelector('[data-tb-act="stella-report"]'),
              caps: document.querySelectorAll('.tb-st-cap').length
            })""")
            ok("STELLA v1.2 面板：标题含 v1.2.0，检索框 / 7 个舱筛选 / 4 个状态筛选 / 导出报告按钮就位",
               "v1.2.0" in v["title"] and v["q"] and len(v["layerChips"]) == 7
               and len(v["stateChips"]) == 4 and v["reportBtn"] and v["caps"] == 30
               and "共 30 项能力" in v["match"] and "6 个舱" in v["match"], v)
            ok("可体检书单：含样书且标明 TXT 格式，元信息写明可体检数量",
               any("引擎样书" in x and "TXT" in x for x in v["sel"])
               and "文字类书籍 1 本" in v["meta"] and "1 本" in v["meta"], (v["sel"], v["meta"]))

            # 舱筛选
            pg.click('[data-tb-act="stella-filter-layer"][data-layer="clean"]')
            pg.wait_for_function(
                "() => document.querySelectorAll('.tb-st-layer').length === 1"
                " && document.querySelectorAll('.tb-st-cap').length === 2", timeout=5000)
            lf = pg.evaluate("""() => ({
              layers: document.querySelectorAll('.tb-st-layer').length,
              caps: document.querySelectorAll('.tb-st-cap').length,
              names: Array.from(document.querySelectorAll('.tb-st-cap-n')).map(x => x.textContent.trim()),
              match: (document.getElementById('tb-st-match') || {}).textContent || '',
              on: (document.querySelector('#tb-st-layer-chips .tb-chip.on') || {}).textContent || '',
              resetShown: ((document.getElementById('tb-st-filter-reset') || {}).style || {}).display !== 'none'
            })""")
            ok("点「净化舱」筛选：只剩净化舱 2 项（星流净化引擎 / 本地疫苗），命中计数与选中态同步",
               lf["layers"] == 1 and lf["caps"] == 2 and "星流净化引擎" in lf["names"][0]
               and "本地疫苗" in lf["names"][1] and "匹配 2 / 30" in lf["match"]
               and "净化舱" in lf["on"] and lf["resetShown"], lf)

            # 关键词即时筛选 + 输入框不丢焦点
            pg.fill("#tb-st-q", "疫苗")
            pg.wait_for_function("() => document.querySelectorAll('.tb-st-cap').length === 1", timeout=5000)
            qf = pg.evaluate("""() => ({
              caps: document.querySelectorAll('.tb-st-cap').length,
              name: (document.querySelector('.tb-st-cap-n') || {}).textContent || '',
              match: (document.getElementById('tb-st-match') || {}).textContent || '',
              active: (document.activeElement || {}).id || '',
              val: (document.getElementById('tb-st-q') || {}).value || ''
            })""")
            ok("输入关键词「疫苗」与舱筛选叠加：命中 1 项本地疫苗，输入框不丢焦点",
               qf["caps"] == 1 and qf["name"] == "本地疫苗" and "匹配 1 / 30" in qf["match"]
               and "关键词「疫苗」" in qf["match"] and qf["active"] == "tb-st-q" and qf["val"] == "疫苗", qf)

            # 状态筛选空态
            pg.click('[data-tb-act="stella-filter-state"][data-state="unavailable"]')
            pg.wait_for_function(
                "() => document.querySelectorAll('.tb-st-cap').length === 0"
                " && document.querySelectorAll('.tb-st-layer').length === 0", timeout=5000)
            sf = pg.evaluate("""() => ({
              caps: document.querySelectorAll('.tb-st-cap').length,
              msg: (document.querySelector('#tb-st-layers .v2-msg') || {}).textContent || '',
              match: (document.getElementById('tb-st-match') || {}).textContent || '',
              hasReset: !!document.querySelector('#tb-st-layers [data-tb-act="stella-filter-reset"]')
            })""")
            ok("状态筛选无命中：出现空态提示与清除入口，命中计数为 0",
               sf["caps"] == 0 and "没有匹配的能力" in sf["msg"] and "匹配 0 / 30" in sf["match"]
               and sf["hasReset"], sf)

            # 一键清除筛选
            pg.click("#tb-st-filter-reset")
            pg.wait_for_function(
                "() => document.querySelectorAll('.tb-st-cap').length === 30"
                " && document.querySelectorAll('.tb-st-layer').length === 6"
                " && (document.getElementById('tb-st-q') || {}).value === ''", timeout=5000)
            rf = pg.evaluate("""() => ({
              match: (document.getElementById('tb-st-match') || {}).textContent || '',
              onLayers: Array.from(document.querySelectorAll('#tb-st-layer-chips .tb-chip.on')).map(x => x.textContent.trim()),
              onStates: Array.from(document.querySelectorAll('#tb-st-state-chips .tb-chip.on')).map(x => x.textContent.trim()),
              resetHidden: ((document.getElementById('tb-st-filter-reset') || {}).style || {}).display === 'none'
            })""")
            ok("「清除筛选」一键恢复 30 项 / 6 舱，舱与状态回到「全部」且按钮隐藏",
               "共 30 项能力" in rf["match"] and rf["onLayers"] == ["全部舱"]
               and len(rf["onStates"]) == 1 and rf["onStates"][0].startswith("全部状态")
               and rf["resetHidden"], rf)

            # 书籍一键体检
            pg.select_option("#tb-st-book", bid)
            pg.click("#tb-st-book-run")
            pg.wait_for_function(
                "() => { const o = document.getElementById('tb-st-book-out');"
                " return !!o && o.querySelectorAll('.tb-st-chk').length === 5"
                " && o.querySelectorAll('.tb-st-prev').length === 1; }", timeout=20000)
            bi = pg.evaluate("""() => ({
              tip: (document.querySelector('#tb-st-book-out .tb-tip') || {}).textContent || '',
              kvs: Array.from(document.querySelectorAll('#tb-st-book-out .tb-st-kv > div')).map(x => x.textContent.trim()),
              chks: document.querySelectorAll('#tb-st-book-out .tb-st-chk').length,
              prevs: document.querySelectorAll('#tb-st-book-out .tb-st-prev').length,
              prevTxt: (document.querySelector('#tb-st-book-out .tb-st-prev') || {}).textContent || '',
              btn: (document.getElementById('tb-st-book-run') || {}).textContent || '',
              dis: (document.getElementById('tb-st-book-run') || {}).disabled || false
            })""")
            ok("书籍一键体检：样书只读体检出 5 项明细 + 诊所预览，按钮恢复可点",
               "TXT" in bi["tip"] and "只读提取" in bi["tip"]
               and ("原文 %d 字符" % len(SAMPLE)) in bi["tip"]
               and bi["chks"] == 5 and bi["prevs"] == 1 and bi["prevTxt"].startswith("第一章 标题\n")
               and bi["btn"] == "体检这本书" and bi["dis"] is False, bi)
            ok("书籍体检四格计数与样书正文一致（35 字符 / 24 汉字 / 1 个不可见字符 / 1 处粘连）",
               any(("35" in x and "24 汉字" in x) for x in bi["kvs"])
               and any(("1" in x and "不可见字符" in x) for x in bi["kvs"])
               and any(("1" in x and "粘连标题" in x) for x in bi["kvs"]), bi["kvs"])

            # 导出总成报告
            with pg.expect_response(lambda r: "/api/engine/report" in r.url) as rinfo:
                pg.click('[data-tb-act="stella-report"]')
            rep_resp = rinfo.value
            try:
                rep_json = rep_resp.json()
            except Exception:
                rep_json = {}
            pg.wait_for_function(
                "() => ((document.getElementById('tb-st-report') || {}).textContent || '').indexOf('上次导出：stella-report-') >= 0",
                timeout=15000)
            rp = pg.evaluate("""() => ({
              msg: (document.getElementById('tb-st-report') || {}).textContent || '',
              toast: (document.getElementById('toast') || {}).textContent || ''
            })""")
            ok("点「导出总成报告」：请求 /api/engine/report 200 且报告内容含 v1.2.0 与自检章节",
               rep_resp.status == 200 and str(rep_json.get("content", "")).startswith("# 星流书阁 · 星流引擎 STELLA 总成报告")
               and "STELLA v1.2.0" in str(rep_json.get("content", "")) and "## 三、引擎自检" in str(rep_json.get("content", "")),
               (rep_resp.status, str(rep_json)[:160]))
            ok("导出后面板显示上次导出文件名 / 字节数 / 格式并弹出提示",
               "stella-report-" in rp["msg"] and "字节" in rp["msg"] and "格式 md" in rp["msg"]
               and "已导出" in rp["toast"], rp)

            # 刷新状态：检索词 / 筛选结果 / 选中书 / 书籍体检 / 导出记录都保留
            pg.fill("#tb-st-q", "疫苗")
            pg.wait_for_function("() => document.querySelectorAll('.tb-st-cap').length === 1", timeout=5000)
            pg.evaluate("() => { window.__stOldQ = document.getElementById('tb-st-q'); }")
            pg.click('[data-tb-act="stella-refresh"]')
            pg.wait_for_function(
                "() => { const q = document.getElementById('tb-st-q');"
                " return !!q && q !== window.__stOldQ && q.value === '疫苗'; }", timeout=15000)
            pg.wait_for_timeout(250)
            kp = pg.evaluate("""() => ({
              q: (document.getElementById('tb-st-q') || {}).value || '',
              caps: document.querySelectorAll('.tb-st-cap').length,
              layers: document.querySelectorAll('.tb-st-layer').length,
              book: (document.getElementById('tb-st-book') || {}).value || '',
              bookChks: document.querySelectorAll('#tb-st-book-out .tb-st-chk').length,
              bookPrevs: document.querySelectorAll('#tb-st-book-out .tb-st-prev').length,
              reportMsg: (document.getElementById('tb-st-report') || {}).textContent || ''
            })""")
            ok("刷新状态后：检索词与筛选结果、选中书籍与书籍体检结果、上次导出记录都保留",
               kp["q"] == "疫苗" and kp["caps"] == 1 and kp["layers"] == 1 and kp["book"] == bid
               and kp["bookChks"] == 5 and kp["bookPrevs"] == 1 and "stella-report-" in kp["reportMsg"], kp)

            ok("浏览器全程无外联请求", not outbound, outbound[:5])
            ok("浏览器全程无 JS 报错", not perr, perr[:3])
            browser.close()
    finally:
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


def main():
    tmp = tempfile.mkdtemp(prefix="shuge_v62_")
    try:
        run_unit(tmp)
        run_cli(tmp)
        run_http_e2e(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("SUMMARY pass=%d fail=%d" % (PASS, len(FAIL)))
    if FAIL:
        print("FAILED:", ", ".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
