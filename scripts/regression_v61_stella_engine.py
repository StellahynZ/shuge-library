#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""星流书阁 v61 回归：星流引擎 · STELLA 总成层（清单 / 如实自检 / 只读体检 / 统一入口）。

覆盖:
  1) 声明式清单：六大舱 · 三十项能力，id 唯一、归属舱合法、模块文件与探测函数均已登记，
     EXTAPI.MODULES / package_release.REQUIRED_FILES 已挂接；
  2) 运行时探测 overview：容量统计自洽、可判定能力就绪、facts 来自实测（格式数 / 净化开关 / 远控默认关闭）、
     不回传服务器绝对路径；
  3) 如实自检 selfcheck：15 项固定检查、级别合法、必需项全部通过、verdict 与计数一致、health_brief 无路径；
  4) 只读体检 inspect_text：编码诊断 / 不可见字符 / 净化试算（默认关闭 + 临时启用后命中 2 处）/
     乱码修复预览 / TXT 诊所 / 文本统计；空文本报错、超长截断并 warning、原文只读；
  5) 错误码：core_init 动态注册 SH-STELLA-001 / SH-STELLA-002 进统一错误目录；
  6) CLI scripts/stella.py：list / check / inspect 的 JSON 输出、纯文本输出与退出码；
  7) HTTP 端到端（隔离临时实例）：/api/health 引擎标识、/api/engine、/api/engine/selfcheck（书库与数据目录 ok）、
     /api/engine/inspect 只读体检不改书库与配置、/api/purify/config 开启后试算命中、空文本 400 / 超长 413、
     错误目录可查、前端入口与 SW 缓存名；
  8) 浏览器 UI（Playwright，Chromium/Edge）：设置中心 → 「星流引擎 · STELLA」入口 → 面板 6 舱 30 项 →
     运行引擎自检 15 项 → 粘贴文本体检（5 项明细 + 诊所预览）→ 刷新后草稿与结果保留 → 清空结果 →
     空文本提示；全程无 JS 报错、无外联请求。

用法:
    python scripts/regression_v61_stella_engine.py
"""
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

import shuge_extapi as EXTAPI
import shuge_formats as F
import shuge_purify as P
import shuge_stella as STELLA
import server

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

PASS = 0
FAIL = []

SAMPLE = "第一章 标题。正文粘连在一起超过八个字符了\u200b！\n请收藏本站\n\n\nEND"
TEST_WORD = "星流体检测试词"


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        print("FAIL %s :: %s" % (name, detail))


# ---------------------------------------------------------------------------
# 单元用例
# ---------------------------------------------------------------------------
def run_unit(tmp):
    # ---------- 1. 声明式清单 ----------
    ok("引擎标识常量一致（STELLA / 星流引擎 / 1.2.0）",
       STELLA.ENGINE_ID == "stella" and STELLA.ENGINE_CODE == "STELLA"
       and STELLA.ENGINE_NAME == "星流引擎" and STELLA.ENGINE_VERSION == "1.2.0",
       (STELLA.ENGINE_ID, STELLA.ENGINE_CODE, STELLA.ENGINE_NAME, STELLA.ENGINE_VERSION))
    layer_ids = [l["id"] for l in STELLA.LAYERS]
    ok("六大舱 id 与顺序固定（解析/净化/检索/整理/守护/联通）",
       layer_ids == ["ingest", "clean", "index", "curate", "guard", "lan"], layer_ids)
    ok("六大舱单字徽标与英文名齐全",
       [l["badge"] for l in STELLA.LAYERS] == list("解净索整守联")
       and all(l.get("name_en") and l.get("summary") for l in STELLA.LAYERS),
       [l["badge"] for l in STELLA.LAYERS])
    caps = list(STELLA.CAPABILITIES)
    ok("核心能力共 30 项", len(caps) == 30, len(caps))
    ids = [c["id"] for c in caps]
    ok("能力 id 唯一", len(set(ids)) == len(ids), len(ids) - len(set(ids)))
    expect_by_layer = {"ingest": 5, "clean": 2, "index": 4, "curate": 8, "guard": 6, "lan": 5}
    got = {lid: sum(1 for c in caps if c["layer"] == lid) for lid in layer_ids}
    ok("每舱能力数符合规划（5/2/4/8/6/5）", got == expect_by_layer, got)
    ok("能力归属舱全部合法", all(c["layer"] in layer_ids for c in caps), "")
    bad_fields = []
    for c in caps:
        for key in ("id", "name", "name_en", "layer", "py", "files", "summary", "entry", "probe"):
            if key not in c:
                bad_fields.append((c.get("id"), key))
        if not isinstance(c.get("py"), tuple) or not isinstance(c.get("files"), tuple):
            bad_fields.append((c.get("id"), "py/files 非 tuple"))
    ok("每项能力字段齐全（id/name/name_en/layer/py/files/summary/entry/probe）", not bad_fields, bad_fields[:5])
    ok("每项探测函数都在 _PROBES 登记",
       all(c["probe"] in STELLA._PROBES for c in caps),
       [c["id"] for c in caps if c["probe"] not in STELLA._PROBES])
    miss_py = [m for c in caps for m in c["py"] if not os.path.isfile(os.path.join(REPO, m + ".py"))]
    ok("能力声明的 Python 模块文件都存在", not miss_py, miss_py)
    miss_files = [f for c in caps for f in c["files"] if not os.path.isfile(os.path.join(REPO, f))]
    ok("能力声明的静态文件都存在", not miss_files, miss_files)
    ok("EXTAPI.MODULES 已登记 shuge_stella", "shuge_stella" in EXTAPI.MODULES, EXTAPI.MODULES[-3:])
    with open(os.path.join(HERE, "package_release.py"), "r", encoding="utf-8") as f:
        pkg_src = f.read()
    ok("package_release.REQUIRED_FILES 已加入 shuge_stella.py",
       '"shuge_stella.py"' in pkg_src and '"shuge_stella.py"' in pkg_src.split("REQUIRED_FILES")[1].split(")")[0],
       "")

    # ---------- 2. 运行时探测 overview ----------
    info = STELLA.engine_info()
    ok("engine_info 展示名与计数",
       info["display"] == "星流引擎 · STELLA" and info["layer_count"] == 6 and info["capability_count"] == 30
       and len(info["layers"]) == 6, (info.get("display"), info.get("layer_count"), info.get("capability_count")))
    ov = STELLA.overview(None)
    sm = ov["summary"]
    ok("overview ok 且 30 项能力 · 6 舱",
       ov.get("ok") is True and sm.get("capabilities") == 30 and sm.get("layers") == 6
       and len(ov.get("layers") or []) == 6, sm)
    ok("overview 状态合计等于 30",
       sm["ready"] + sm["degraded"] + sm["unavailable"] == 30, sm)
    all_caps = [c for ly in ov["layers"] for c in ly["capabilities"]]
    ok("每项能力都有合法状态与中文说明",
       len(all_caps) == 30 and all(c["state"] in STELLA.STATE_TEXT for c in all_caps)
       and all(c["state_text"] == STELLA.STATE_TEXT[c["state"]] for c in all_caps),
       sorted({c["state"] for c in all_caps}))
    ok("分舱计数与能力状态一致",
       all(ly["counts"]["ready"] + ly["counts"]["degraded"] + ly["counts"]["unavailable"] == len(ly["capabilities"])
           for ly in ov["layers"]), [ly["counts"] for ly in ov["layers"]])
    ok("每项能力都带探测耗时 elapsed_ms",
       all(isinstance(c.get("elapsed_ms"), int) and c["elapsed_ms"] >= 0 for c in all_caps), "")
    flat = {c["id"]: c for c in all_caps}
    ok("原生格式解析就绪且 facts 来自 shuge_formats 实测",
       flat["formats"]["state"] == "ready" and flat["formats"]["facts"].get("text_exts") == len(F.TEXT_EXTS),
       flat["formats"])
    ok("漫画能力就绪且含 cbc",
       flat["comics"]["state"] == "ready" and "cbc" in flat["comics"]["facts"].get("comic_exts", []),
       flat["comics"]["facts"])
    ok("安全 XML 能力就绪（XXE 拦截实测）",
       flat["safety"]["state"] == "ready" and flat["safety"]["facts"].get("xxe_blocked") is True,
       flat["safety"])
    ok("净化能力就绪且默认关闭",
       flat["purify"]["state"] == "ready" and flat["purify"]["facts"].get("enabled") is False,
       flat["purify"]["facts"])
    ok("遥控第二屏接口就绪且默认未开启",
       flat["remote"]["state"] == "ready" and flat["remote"]["facts"].get("enabled") is not True,
       flat["remote"]["facts"])
    ok("随包引擎探测带 engines 明细",
       flat["engines"]["state"] in ("ready", "degraded", "unavailable")
       and isinstance(flat["engines"]["facts"].get("engines"), dict) and flat["engines"]["facts"]["engines"],
       flat["engines"])
    ok("压缩引擎探测带 available/bundled",
       "available" in flat["archive"]["facts"] and "bundled" in flat["archive"]["facts"],
       flat["archive"]["facts"])
    raw_ov = json.dumps(ov, ensure_ascii=False)
    base_esc = json.dumps(STELLA.BASE_DIR, ensure_ascii=False)[1:-1]
    ok("overview 不回传程序目录绝对路径", base_esc not in raw_ov, base_esc)

    # ---------- 3. 如实自检 selfcheck ----------
    sc = STELLA.selfcheck(None)
    sm2 = sc["summary"]
    ok("selfcheck 15 项检查且汇总自洽",
       len(sc["checks"]) == 15 and sm2["total"] == len(sc["checks"])
       and sm2["ok"] + sm2["warn"] + sm2["fail"] + sm2["skip"] == sm2["total"], sm2)
    levels = {ck["level"] for ck in sc["checks"]}
    ok("自检级别只取 ok/warn/fail/skip", levels <= {"ok", "warn", "fail", "skip"}, levels)
    need_ids = ["runtime", "sqlite", "modules", "engines", "archive", "data_dir",
                "library", "safety", "purify", "errors", "catalog", "static", "manual", "sw", "no_outbound"]
    ok("自检覆盖全部 15 项固定检查（id 与顺序固定）",
       [ck["id"] for ck in sc["checks"]] == need_ids, [ck["id"] for ck in sc["checks"]])
    byid = {ck["id"]: ck for ck in sc["checks"]}
    must_ok = ("runtime", "sqlite", "modules", "safety", "purify", "errors", "catalog", "static", "manual", "sw", "no_outbound")
    ok("必需自检项全部通过",
       all(byid[k]["level"] == "ok" for k in must_ok),
       {k: byid[k]["level"] for k in must_ok})
    ok("随包引擎 / 7-Zip / 数据目录 / 书库不报异常",
       all(byid[k]["level"] in ("ok", "warn", "skip") for k in ("engines", "archive", "data_dir", "library")),
       {k: byid[k]["level"] for k in ("engines", "archive", "data_dir", "library")})
    ok("modules 自检如实写明核心模块数",
       byid["modules"]["level"] == "ok" and "个核心模块可导入" in byid["modules"]["detail"],
       byid["modules"]["detail"])
    exp_verdict = "fail" if sm2["fail"] else ("warn" if sm2["warn"] else "ok")
    ok("verdict 与计数一致且不报 fail",
       sm2["verdict"] == exp_verdict and sm2["verdict"] != "fail"
       and sm2["verdict_text"] in ("健康", "需留意", "有异常"), sm2)
    hb = STELLA.health_brief()
    ok("health_brief 只含标识不含路径",
       set(hb) == {"id", "code", "name", "version"} and hb["code"] == "STELLA"
       and not any("数据" in str(v) or "\\" in str(v) for v in hb.values()), hb)

    # ---------- 4. 只读体检 inspect_text ----------
    r = STELLA.inspect_text(SAMPLE)
    ok("体检返回 ok 与引擎标识",
       r.get("ok") is True and r["engine"]["code"] == "STELLA"
       and r["engine"]["version"] == STELLA.ENGINE_VERSION, r.get("engine"))
    ok("输入统计与截断标记正确",
       r["input"]["chars"] == len(SAMPLE) and r["input"]["inspected_chars"] == len(SAMPLE)
       and r["input"]["truncated"] is False and r["input"]["book_id"] is None, r["input"])
    ok("编码诊断正常（level=ok, kind=ok, 乱码数 0）",
       r["encoding"]["level"] == "ok" and r["encoding"]["kind"] == "ok"
       and r["encoding"]["mojibake"]["count"] == 0, r["encoding"])
    ok("不可见字符只计 1 个零宽并如实标出类型",
       r["invisible"]["changed"] is True and r["invisible"]["removed_total"] == 1
       and r["invisible"]["removed"].get("zwsp") == 1, r["invisible"])
    ok("净化默认未启用（原文不变、命中 0）",
       r["purify"]["active"] is False and r["purify"]["changed"] is False
       and r["purify"]["hits_total"] == 0 and r["purify"]["paused"] is False, r["purify"])
    ok("乱码修复默认无可信候选并给出中文提示",
       r["mojibake"]["changed"] is False and r["mojibake"]["preview"] == ""
       and any("未发现" in w for w in r["mojibake"].get("warnings", [])), r["mojibake"])
    ok("TXT 诊所发现粘连标题与多余空行",
       r["clinic"]["changed"] is True and r["clinic"]["changes"].get("glued") == 1
       and r["clinic"]["changes"].get("blank_lines") == 1, r["clinic"].get("changes"))
    ok("TXT 诊所预览只读修复（原样例文本不变）",
       r["clinic"]["preview"].startswith("第一章 标题\n") and SAMPLE.startswith("第一章 标题。"),
       r["clinic"]["preview"][:24])
    ok("文本统计精确（字符 35 / 汉字 24 / 段 3 / 行 5 / 替换字符 0）",
       r["text"]["chars"] == 35 and r["text"]["cjk"] == 24 and r["text"]["paragraphs"] == 3
       and r["text"]["lines"] == 5 and r["text"]["replacement"] == 0, r["text"])
    ok("正常样本文本无 warning", r["warnings"] == [], r["warnings"])

    bad_ok = True
    bad_detail = []
    for bad in ("", "   \n\t ", None):
        try:
            STELLA.inspect_text(bad)
            bad_ok = False
            bad_detail.append(repr(bad))
        except ValueError:
            pass
    ok("空文本 / 纯空白 / None 一律 ValueError", bad_ok, bad_detail)

    big = "甲" * (STELLA.MAX_INSPECT_CHARS + 37)
    rb = STELLA.inspect_text(big)
    ok("超长文本截断到 120000 字符并如实 warning",
       rb["input"]["truncated"] is True and rb["input"]["inspected_chars"] == STELLA.MAX_INSPECT_CHARS
       and rb["input"]["chars"] == len(big) and any("仅体检前" in w for w in rb["warnings"]),
       (rb["input"], rb["warnings"]))
    ok("超长截断按实际体检段统计",
       rb["text"]["chars"] == STELLA.MAX_INSPECT_CHARS and rb["text"]["cjk"] == STELLA.MAX_INSPECT_CHARS
       and rb["text"]["replacement"] == 0, rb["text"])

    # 净化试算：临时切到隔离 data 目录启用一条规则
    class _Dummy:
        DATA_DIR = os.path.join(tmp, "purify_data")
        VERSION = "V-TEST"

        def log(self, *a, **k):
            pass

    old_p = P.CORE
    P.CORE = _Dummy
    try:
        saved = P.save_config(None, {"enabled": True, "rules": [{
            "id": "st1", "name": "体检测试规则", "enabled": True, "order": 10, "target": "body",
            "match": {"type": "literal", "pattern": TEST_WORD}, "action": {"type": "delete"}}]})
        ok("临时净化规则保存成功",
           saved.get("enabled") is True and len(saved.get("rules") or []) == 1
           and saved["rules"][0]["id"] == "st1" and saved.get("warnings") == [], saved.get("warnings"))
        r2 = STELLA.inspect_text("这里有一个%s和另一个%s。" % (TEST_WORD, TEST_WORD), uid=None)
        pf = r2["purify"]
        ok("净化试算：启用后按规则命中 2 处并给出规则名与动作",
           pf["active"] is True and pf["changed"] is True and pf["hits_total"] == 2
           and pf["hits"] and pf["hits"][0].get("rule_id") == "st1"
           and pf["hits"][0].get("name") == "体检测试规则" and pf["hits"][0].get("count") == 2, pf)
        ok("净化试算预览已删去命中词且保留其余正文",
           TEST_WORD not in pf["preview"] and pf["preview"] == "这里有一个和另一个。", pf["preview"])
        ok("净化试算规则集指纹随配置变化（与默认不同）",
           isinstance(pf["rules_hash"], str) and len(pf["rules_hash"]) >= 8
           and pf["rules_hash"] != r["purify"]["rules_hash"],
           (r["purify"]["rules_hash"], pf["rules_hash"]))
    finally:
        P.CORE = old_p

    # ---------- 5. 错误码登记 ----------
    import shuge_errors as ERR
    err_mod = ERR

    class _ErrCore:
        ERR = err_mod

        def log(self, *a, **k):
            pass

    old_core = STELLA.CORE
    try:
        STELLA.core_init(_ErrCore)
        codes = ERR.all_codes()
        e1 = ERR.lookup("SH-STELLA-001")
        e2 = ERR.lookup("SH-STELLA-002")
        ok("core_init 动态注册 SH-STELLA-001(400) / SH-STELLA-002(413)",
           "SH-STELLA-001" in codes and "SH-STELLA-002" in codes
           and e1 is not None and e1["http"] == 400 and e2 is not None and e2["http"] == 413,
           (e1, e2))
    finally:
        STELLA.CORE = old_core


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
    rc, out, err = _run_cli(["list", "--json"])
    j = _json_of(out)
    ok("CLI list --json 退出码 0 且 6 舱 30 项",
       rc == 0 and j.get("capability_count") == 30 and len(j.get("layers") or []) == 6,
       (rc, out[:140], err[:200]))
    ok("CLI list 每项能力带 summary / entry / modules",
       len(j.get("layers") or []) == 6
       and all(c.get("summary") and c.get("entry") and isinstance(c.get("modules"), list)
               for ly in j.get("layers") or [] for c in ly.get("capabilities", [])), "")

    rc, out, err = _run_cli(["check", "--json"])
    cj = _json_of(out)
    ovj = cj.get("overview") or {}
    scj = cj.get("selfcheck") or {}
    ok("CLI check --json 退出码 0（自检无异常）",
       rc == 0 and (scj.get("summary") or {}).get("fail") == 0 and (scj.get("summary") or {}).get("total") == 15,
       (rc, scj.get("summary"), err[:200]))
    ok("CLI check --json 总览 30 项能力 · 6 舱",
       (ovj.get("summary") or {}).get("capabilities") == 30 and (ovj.get("summary") or {}).get("layers") == 6,
       ovj.get("summary"))
    ok("CLI 未加载服务上下文时 app_version 为空且引擎标识正确",
       (ovj.get("engine") or {}).get("code") == "STELLA" and (ovj.get("engine") or {}).get("app_version") == "",
       ovj.get("engine"))

    fp = os.path.join(tmp, "cli样本.txt")
    with open(fp, "w", encoding="utf-8") as f:
        f.write(SAMPLE)
    rc, out, err = _run_cli(["inspect", fp, "--json"])
    ij = _json_of(out)
    ok("CLI inspect --json 退出码 0 且体检结构正确",
       rc == 0 and ij.get("ok") is True and (ij.get("invisible") or {}).get("removed_total") == 1
       and ((ij.get("clinic") or {}).get("changes") or {}).get("glued") == 1,
       (rc, out[:160], err[:200]))
    src = ij.get("source") or {}
    ok("CLI inspect 带来源文件信息（文件名 / 编码 / 字节数）",
       src.get("file") == "cli样本.txt" and src.get("bytes") == os.path.getsize(fp) and bool(src.get("encoding")),
       src)
    rc, out, err = _run_cli(["inspect", os.path.join(tmp, "不存在.txt"), "--json"])
    ok("CLI inspect 缺文件返回退出码 2", rc == 2, rc)
    rc, out, err = _run_cli(["check"])
    ok("CLI check 纯文本输出引擎抬头 / 六大舱 / 自检汇总",
       rc == 0 and "星流引擎 · STELLA" in out and "解析舱" in out and "净化舱" in out
       and "引擎自检：" in out and "联通舱" in out, out[:200])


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


def _cfg_of(j):
    if isinstance(j, dict) and isinstance(j.get("config"), dict):
        return j["config"]
    return j if isinstance(j, dict) else {}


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

        # /api/health 引擎标识
        st, hj = c.get_json("/api/health")
        eng = hj.get("engine") or {}
        ok("GET /api/health 携带 STELLA 引擎标识",
           st == 200 and eng.get("code") == "STELLA" and eng.get("name") == "星流引擎"
           and eng.get("version") == STELLA.ENGINE_VERSION,
           (st, eng, str(hj)[:120]))

        # 上传一本样书，确保书库数据库已初始化
        st, body, _ = c.upload("引擎样书.txt", "标题\n正文一段。\n".encode("utf-8"))
        uj = _json_of(body.decode("utf-8", "replace"))
        ok("HTTP 上传样书入库（初始化书库）", st == 200 and bool(uj.get("id")), (st, str(uj)[:120]))

        # GET /api/engine
        st, ej = c.get_json("/api/engine")
        esm = ej.get("summary") or {}
        ok("GET /api/engine 200 且 30 项能力 · 6 舱",
           st == 200 and ej.get("ok") is True and esm.get("capabilities") == 30
           and esm.get("layers") == 6 and len(ej.get("layers") or []) == 6,
           (st, esm, str(ej)[:120]))
        ee = ej.get("engine") or {}
        ok("GET /api/engine 引擎抬头带星流书阁版本",
           ee.get("app_version") == server.VERSION and ee.get("code") == "STELLA"
           and ee.get("display") == "星流引擎 · STELLA", ee)
        eflat = {c2["id"]: c2 for ly in ej.get("layers") or [] for c2 in ly.get("capabilities") or []}
        ok("GET /api/engine 每项能力带状态 / 中文说明 / 明细 / 入口",
           len(eflat) == 30
           and all(x.get("state") in ("ready", "degraded", "unavailable") and x.get("state_text")
                   and x.get("detail") and isinstance(x.get("facts"), dict) and x.get("entry")
                   and isinstance(x.get("modules"), list) for x in eflat.values()),
           len(eflat))
        ok("GET /api/engine 状态合计 = 30",
           esm.get("ready", 0) + esm.get("degraded", 0) + esm.get("unavailable", 0) == 30, esm)
        ok("GET /api/engine 净化默认关闭且 facts 一致",
           eflat.get("purify", {}).get("state") == "ready"
           and eflat["purify"]["facts"].get("enabled") is False,
           eflat.get("purify", {}).get("facts"))
        raw_e = json.dumps(ej, ensure_ascii=False)
        ok("GET /api/engine 不回传实例数据目录 / 程序目录绝对路径",
           json.dumps(data, ensure_ascii=False)[1:-1] not in raw_e
           and json.dumps(REPO, ensure_ascii=False)[1:-1] not in raw_e, "")

        # keep-alive 同连接连续访问：/api/engine* 处理完必须返回 True，不能在同一条连接上二次写响应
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
                ("GET", "/api/engine", None, 1000),
                ("GET", "/api/engine/selfcheck", None, 200),
                ("POST", "/api/engine/inspect", {"text": SAMPLE}, 200),
            ):
                stx, rawx = _ka_pair(hc, method, path, body)
                if stx != 200 or len(rawx) < minlen or _json_of(rawx.decode("utf-8", "replace")) == {}:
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
        ok("keep-alive 同连接连续访问 /api/engine* 后再 /api/ping 正常（无二次写响应）", ka_ok, ka_detail)

        # GET /api/engine/selfcheck
        st, sj = c.get_json("/api/engine/selfcheck")
        s2 = sj.get("summary") or {}
        sby = {x["id"]: x for x in sj.get("checks") or []}
        ok("GET /api/engine/selfcheck 200 且 15 项无异常",
           st == 200 and sj.get("ok") is True and s2.get("fail") == 0
           and s2.get("total") == len(sj.get("checks") or []) == 15, (st, s2))
        ok("隔离实例自检：书库数据库与数据目录就绪",
           sby.get("library", {}).get("level") == "ok"
           and sby.get("data_dir", {}).get("level") == "ok",
           (sby.get("library"), sby.get("data_dir")))
        ok("隔离实例自检：核心模块 / 静态资源 / 零外联通过",
           sby.get("modules", {}).get("level") == "ok" and sby.get("static", {}).get("level") == "ok"
           and sby.get("no_outbound", {}).get("level") == "ok", "")
        ok("隔离实例自检：统一错误目录已计入 STELLA 错误码（errors ok）",
           sby.get("errors", {}).get("level") == "ok", sby.get("errors"))

        # POST /api/engine/inspect（默认配置：净化关闭）
        st, r = c.post_json("/api/engine/inspect", {"text": SAMPLE})
        ok("POST /api/engine/inspect 只读体检 200（默认净化关闭）",
           st == 200 and r.get("ok") is True and r["input"]["chars"] == len(SAMPLE)
           and r["invisible"]["removed_total"] == 1 and r["clinic"]["changes"].get("glued") == 1
           and r["purify"]["active"] is False and r["text"]["cjk"] == 24,
           (st, str(r)[:160]))
        st2, cfgj = c.get_json("/api/purify/config")
        cf0 = _cfg_of(cfgj)
        ok("只读体检不改净化配置（仍关闭、0 条规则）",
           st2 == 200 and cf0.get("enabled") is False and len(cf0.get("rules") or []) == 0,
           (st2, cf0.get("enabled"), len(cf0.get("rules") or [])))
        st3, booksj = c.get_json("/api/books")
        bitems = booksj.get("items") if isinstance(booksj, dict) else None
        if bitems is None and isinstance(booksj, dict):
            bitems = booksj.get("books")
        ok("只读体检不写入书库（仍 1 本样书）",
           st3 == 200 and isinstance(bitems, list) and len(bitems) == 1,
           (st3, str(booksj)[:160]))

        # 开启一条净化规则，验证总览 facts 与体检试算联动
        st, cfg_post = c.post_json("/api/purify/config", {"enabled": True, "rules": [{
            "id": "stella_http_1", "name": "体检测试规则", "enabled": True, "order": 10, "target": "body",
            "match": {"type": "literal", "pattern": TEST_WORD}, "action": {"type": "delete"}}]})
        ok("POST /api/purify/config 启用一条体检测试规则", st == 200, (st, str(cfg_post)[:160]))
        st, ej2 = c.get_json("/api/engine")
        eflat2 = {c2["id"]: c2 for ly in ej2.get("layers") or [] for c2 in ly.get("capabilities") or []}
        ok("开启净化后 /api/engine 如实反映 enabled=true 与 1 条规则",
           eflat2.get("purify", {}).get("facts", {}).get("enabled") is True
           and eflat2["purify"]["facts"].get("rules") == 1,
           eflat2.get("purify", {}).get("facts"))
        st, r2 = c.post_json("/api/engine/inspect", {"text": "这里有一个%s和另一个%s。" % (TEST_WORD, TEST_WORD)})
        pf2 = r2.get("purify") or {}
        ok("POST /api/engine/inspect 净化试算命中 2 处且预览已清理",
           st == 200 and pf2.get("active") is True and pf2.get("changed") is True
           and pf2.get("hits_total") == 2 and TEST_WORD not in (pf2.get("preview") or "")
           and pf2.get("preview") == "这里有一个和另一个。", (st, pf2))
        st, _ = c.post_json("/api/purify/config", {"enabled": False, "rules": []})
        ok("POST /api/purify/config 关闭净化恢复默认", st == 200, st)

        # 错误分支
        st, j = c.post_json("/api/engine/inspect", {})
        ok("POST /api/engine/inspect 缺文本返回 400 + SH-STELLA-001",
           st == 400 and j.get("code") == "SH-STELLA-001", (st, j))
        st, j = c.post_json("/api/engine/inspect", {"text": "   \n  "})
        ok("POST /api/engine/inspect 纯空白返回 400 + SH-STELLA-001",
           st == 400 and j.get("code") == "SH-STELLA-001", (st, j))
        st, j = c.post_json("/api/engine/inspect", {"text": "a" * (STELLA.MAX_INSPECT_RAW + 1)})
        ok("POST /api/engine/inspect 超过 1000000 字符返回 413 + SH-STELLA-002",
           st == 413 and j.get("code") == "SH-STELLA-002", (st, str(j)[:160]))
        st, j = c.post_json("/api/engine/inspect", {"text": "甲" * (STELLA.MAX_INSPECT_CHARS + 50)})
        ok("POST /api/engine/inspect 超过 120000 字符截断并 warning（200）",
           st == 200 and (j.get("input") or {}).get("truncated") is True
           and (j.get("input") or {}).get("inspected_chars") == STELLA.MAX_INSPECT_CHARS
           and bool(j.get("warnings")) and (j.get("text") or {}).get("chars") == STELLA.MAX_INSPECT_CHARS,
           (st, j.get("input"), j.get("warnings")))

        # 错误目录
        st, cat = c.get_json("/api/errors/catalog")
        codes = {x.get("code") for x in (cat.get("items") or []) if isinstance(x, dict)}
        ok("GET /api/errors/catalog 可查到 SH-STELLA-001 / SH-STELLA-002",
           st == 200 and {"SH-STELLA-001", "SH-STELLA-002"} <= codes, (st, len(codes)))

        # 前端外壳
        st, body, _ = c.req("GET", "/toolbox.js")
        tb = body.decode("utf-8", "replace")
        ok("GET /toolbox.js 含 STELLA 入口按钮与面板函数",
           st == 200 and "星流引擎 · STELLA" in tb and "data-tb-open=\"stella\"" in tb
           and "function openStellaModal" in tb and "function renderStella" in tb
           and "function stellaSelfcheck" in tb and "function stellaInspectRun" in tb
           and "/api/engine" in tb and "/api/engine/selfcheck" in tb and "/api/engine/inspect" in tb,
           st)
        ok("toolbox.js 四个 STELLA 动作分支与 openModal 路由齐全",
           all(x in tb for x in ("stella-refresh", "stella-selfcheck", "stella-inspect", "stella-clear"))
           and "which === 'stella'" in tb, "")
        st, body, _ = c.req("GET", "/sw.js")
        sw = body.decode("utf-8", "replace")
        ok("GET /sw.js 缓存名已升 shell-29",
           st == 200 and "shuge-v29-20270101-shell-29" in sw, st)
        st, body, _ = c.req("GET", "/index.html")
        idx = body.decode("utf-8", "replace")
        ok("GET /index.html 引用 toolbox.js 且无外域资源",
           st == 200 and "toolbox.js" in idx
           and not re.search(r'(?:src|href)\s*=\s*["\']https?://', idx, flags=re.I), st)

        # ---- 浏览器 UI：设置中心 → 星流引擎 · STELLA 面板 ----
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
            bctx = browser.new_context(viewport={"width": 1440, "height": 900}, service_workers="block")
            pg = bctx.new_page()
            perr, outbound = [], []

            def _track(url):
                # 本机杀毒软件可能向浏览器注入自身脚本；不属于应用外联
                host = (urllib.parse.urlparse(url).hostname or "").lower()
                if url.startswith(base) or host.endswith("kaspersky-labs.com"):
                    return
                outbound.append(url)

            pg.on("pageerror", lambda e: perr.append(str(e)))
            pg.on("request", lambda r: _track(r.url))
            pg.goto(base + "/", wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books)", timeout=20000)

            # 设置中心 → 工具箱入口
            pg.evaluate("() => openSettings()")
            pg.wait_for_function(
                "() => !!document.querySelector('#tb-entry [data-tb-open=\"stella\"]')", timeout=10000)
            ent = pg.evaluate(
                "() => { const b = document.querySelector('#tb-entry [data-tb-open=\"stella\"]');"
                " return b ? b.textContent.trim() : ''; }")
            ok("设置中心出现「星流引擎 · STELLA」入口按钮", ent == "星流引擎 · STELLA", ent)
            pg.click('#tb-entry [data-tb-open="stella"]')
            pg.wait_for_function(
                "() => { const b = document.getElementById('tb-st-body');"
                " return !!b && document.querySelectorAll('.tb-st-layer').length === 6 && document.querySelectorAll('.tb-st-cap').length === 30; }",
                timeout=15000)
            v = pg.evaluate("""() => ({
              card: !!document.querySelector('.v2-card.tb-st-card'),
              title: (document.querySelector('#tb-st-body .tb-st-title') || {}).textContent || '',
              layers: document.querySelectorAll('.tb-st-layer').length,
              caps: document.querySelectorAll('.tb-st-cap').length,
              kv: Array.from(document.querySelectorAll('#tb-st-body .tb-st-kv > div')).map(x => x.textContent.trim()),
              ta: !!document.getElementById('tb-st-text'),
              run: !!document.getElementById('tb-st-run'),
              layerHeads: Array.from(document.querySelectorAll('.tb-st-layer > summary')).map(x => x.textContent.replace(/\\s+/g, ' ').trim()),
              badges: Array.from(document.querySelectorAll('.tb-st-cap .tb-badge')).map(x => x.textContent.trim())
            })""")
            ok("STELLA 面板渲染：标题含 v1.2.0、6 舱展开、30 项能力卡片",
               v["card"] and "星流引擎 · STELLA" in v["title"] and "v1.2.0" in v["title"]
               and v["layers"] == 6 and v["caps"] == 30 and v["ta"] and v["run"], v)
            ok("六舱标题含徽标与舱名（解析/净化/检索/整理/守护/联通）",
               all(x.startswith(b + " ") or b in x for x, b in
                   zip(v["layerHeads"], list("解净索整守联")))
               and "解析舱" in v["layerHeads"][0] and "联通舱" in v["layerHeads"][-1], v["layerHeads"])
            ok("顶部四格计数显示 30 项 · 6 舱，且能力徽标为中文状态",
               any("30" in x and "6 个舱" in x for x in v["kv"])
               and all(b in ("就绪", "部分可用", "不可用") for b in v["badges"]), (v["kv"], set(v["badges"])))

            # 运行引擎自检
            pg.click('[data-tb-act="stella-selfcheck"]')
            pg.wait_for_function(
                "() => { const b = document.getElementById('tb-st-self');"
                " return !!b && b.querySelectorAll('.tb-st-chk').length === 15; }", timeout=15000)
            sc_ui = pg.evaluate("""() => ({
              title: (document.querySelector('#tb-st-self .tb-st-title') || {}).textContent || '',
              rows: document.querySelectorAll('#tb-st-self .tb-st-chk').length,
              okRows: document.querySelectorAll('#tb-st-self .tb-chk-ok, #tb-st-self .tb-badge.ok').length
            })""")
            ok("UI 点击「运行引擎自检」：15 项检查结果渲染进面板",
               sc_ui["rows"] == 15 and ("健康" in sc_ui["title"] or "需留意" in sc_ui["title"])
               and sc_ui["okRows"] >= 10, sc_ui)

            # 粘贴文本体检
            pg.fill("#tb-st-text", SAMPLE)
            pg.click("#tb-st-run")
            pg.wait_for_function(
                "() => { const o = document.getElementById('tb-st-inspect');"
                " return !!o && o.querySelectorAll('.tb-st-chk').length === 5 && o.querySelectorAll('.tb-st-prev').length === 1; }",
                timeout=15000)
            ins = pg.evaluate("""() => ({
              kvs: Array.from(document.querySelectorAll('#tb-st-inspect .tb-st-kv > div')).map(x => x.textContent.trim()),
              chks: document.querySelectorAll('#tb-st-inspect .tb-st-chk').length,
              prevs: document.querySelectorAll('#tb-st-inspect .tb-st-prev').length,
              prevTxt: (document.querySelector('#tb-st-inspect .tb-st-prev') || {}).textContent || '',
              btn: (document.getElementById('tb-st-run') || {}).textContent || '',
              dis: (document.getElementById('tb-st-run') || {}).disabled
            })""")
            ok("UI 点击「开始体检」：5 项明细 + 诊所修复预览，按钮恢复可点",
               ins["chks"] == 5 and ins["prevs"] == 1 and ins["prevTxt"].startswith("第一章 标题\n")
               and ins["btn"] == "开始体检" and ins["dis"] is False, ins)
            ok("体检四格计数：35 字符 / 1 个不可见字符 / 1 处粘连标题 / 净化未启用",
               any("35" in x and "24 汉字" in x for x in ins["kvs"])
               and any("1" in x and "不可见字符" in x for x in ins["kvs"])
               and any("1" in x and "粘连标题" in x for x in ins["kvs"])
               and any("0" in x and "净化未启用" in x for x in ins["kvs"]), ins["kvs"])

            # 刷新状态：草稿与结果保留（等新节点渲染出来再断言，避免读到旧 DOM）
            pg.evaluate("() => { window.__stOldTa = document.getElementById('tb-st-text'); }")
            pg.click('[data-tb-act="stella-refresh"]')
            pg.wait_for_function(
                "(s) => { const t = document.getElementById('tb-st-text');"
                " return !!t && t !== window.__stOldTa && t.value === s; }",
                arg=SAMPLE, timeout=15000)
            pg.wait_for_timeout(250)
            keep = pg.evaluate("""() => ({
              ta: (document.getElementById('tb-st-text') || {}).value || '',
              chks: document.querySelectorAll('#tb-st-inspect .tb-st-chk').length,
              prevs: document.querySelectorAll('#tb-st-inspect .tb-st-prev').length,
              selfRows: document.querySelectorAll('#tb-st-self .tb-st-chk').length,
              layers: document.querySelectorAll('.tb-st-layer').length
            })""")
            ok("刷新状态后：体检输入草稿、体检结果与自检结果都保留",
               keep["ta"] == SAMPLE and keep["chks"] == 5 and keep["prevs"] == 1
               and keep["selfRows"] == 15 and keep["layers"] == 6, keep)

            # 清空结果 + 空文本提示
            pg.click('[data-tb-act="stella-clear"]')
            pg.wait_for_timeout(150)
            cleared = pg.evaluate("() => (document.getElementById('tb-st-inspect') || {}).innerHTML.trim() === ''")
            ok("「清空结果」清掉体检输出", cleared, "")
            pg.fill("#tb-st-text", "   ")
            pg.click("#tb-st-run")
            pg.wait_for_timeout(200)
            blank = pg.evaluate("""() => ({
              toast: (document.getElementById('toast') || {}).textContent || '',
              out: (document.getElementById('tb-st-inspect') || {}).innerHTML.trim(),
              ta: (document.getElementById('tb-st-text') || {}).value || ''
            })""")
            ok("空文本点体检：提示「请先粘贴要体检的文本」且不产生结果",
               "请先粘贴要体检的文本" in blank["toast"] and blank["out"] == "" and blank["ta"] == "   ", blank)

            # 再次体检（走真实 HTTP）确认清空后可重复使用
            pg.fill("#tb-st-text", "这里有一个" + TEST_WORD + "和另一个" + TEST_WORD + "。")
            pg.click("#tb-st-run")
            pg.wait_for_function(
                "() => { const o = document.getElementById('tb-st-inspect');"
                " return !!o && o.querySelectorAll('.tb-st-chk').length === 5; }", timeout=15000)
            again = pg.evaluate("() => (document.querySelector('#tb-st-inspect .tb-st-kv') || {}).textContent || ''")
            ok("清空后可再次体检（净化关闭时命中 0）", "0净化命中" in again, again)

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
    tmp = tempfile.mkdtemp(prefix="shuge_v61_")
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
