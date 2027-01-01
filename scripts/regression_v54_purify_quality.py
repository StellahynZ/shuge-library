#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v54 回归：净化质量与误伤防护专项（端口 18834，纯本地）。

覆盖：默认保守匹配 / 单字短词需试算确认 / 包含与防绕过强警告 / 白名单区间最终优先 /
整行删除密度与删除比例警告 / 试算 spans+diff+删除比例+耗时 / 命中示例 / 配置历史·回滚·单条启停 /
命中日志 / 每本暂停 / 黄金语料误伤（角色名、常见词、同音形近、class/assassin 等短英文）/
重叠词 / 标点空格与分节符保留 / HTML 图片表格链接与跨内联标签 / 空壳剪除 / mojibake / ZWJ /
零宽 / Legado @js 与正则 / 原书 sha256 不变 / 关闭后原文恢复 / 零外联。
"""
import sys, os, json, time, subprocess, signal, tempfile, urllib.request, urllib.error, hashlib, zipfile, io

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
PORT = int(os.environ.get("SHUGE_V54_PORT", "18834"))
PASS = 0
FAIL = []


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        print("FAIL %s :: %s" % (name, detail))


def jget(body):
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except Exception:
        return {}


def _cfg(rules, enabled=True, whitelist=None, per_book=None):
    return {"enabled": enabled, "rules": rules, "whitelist": whitelist or [], "per_book": per_book or {}}


def _rule(pat, atype="delete", mtype="literal", **kw):
    return {"id": kw.get("rid", "r1"), "name": kw.get("name", pat), "enabled": True,
            "order": kw.get("order", 1), "target": kw.get("target", "all"),
            "match": {"type": mtype, "pattern": pat, "ignore_case": kw.get("ic", False),
                      "match_mode": kw.get("mode", "standard"),
                      "bypass": kw.get("bypass", {"ignore_punct": False, "compress_repeat": False, "leetspeak": False})},
            "action": {"type": atype, "replacement": kw.get("repl", "")}}


class DummyCore:
    def __init__(self, data_dir):
        self.DATA_DIR = data_dir


def test_engine_safety(tmp):
    import shuge_purify as P
    P._purge_cache(); P._purge_ruleset()
    old_core = P.CORE
    P.core_init(DummyCore(os.path.join(tmp, "unit_data")))
    try:
        # 1) 默认关闭 / 单本暂停 / 规则停用 → 原文恢复
        cfg = _cfg([_rule("坏词", rid="r1")])
        original = "这是坏词段落，还有普通正文。"
        ok("默认关闭：原文不变", P.purify_text(original, P.build_ctx(1, "b1", cfg=_cfg([_rule("坏词")], enabled=False)))["text"] == original)
        ok("规则停用：原文不变", P.purify_text(original, P.build_ctx(1, "b1", cfg=_cfg([_rule("坏词")], per_book={"b1": {"paused": True}})))["text"] == original)
        ok("启用规则：命中删除", "坏词" not in P.purify_text(original, P.build_ctx(1, "b1", cfg=cfg))["text"])

        # 2) 单字/超短词：未试算确认自动禁用 + 强警告
        saved = P.save_config(9, {"enabled": True, "rules": [_rule("的", rid="s1"), _rule("坏词", rid="s2")]})
        s1 = next(r for r in saved["rules"] if r["id"] == "s1")
        ok("单字规则未确认被禁用", s1["enabled"] is False)
        ok("单字规则强警告", any("单字/超短词" in w for w in saved["warnings"]), saved["warnings"])
        prev = P.test_preview(9, {"text": "我的书里有坏词", "rules": [_rule("的", rid="s1"), _rule("坏词", rid="s2")]})
        ok("试算返回 short_tokens", "s1" in (prev.get("short_tokens") or {}), prev.get("short_tokens"))
        ok("试算对单字规则警告", any("单字/超短词" in w for w in prev.get("warnings", [])), prev.get("warnings"))
        saved2 = P.save_config(9, {"enabled": True,
                                   "rules": [_rule("的", rid="s1"), _rule("坏词", rid="s2")],
                                   "short_confirmed": {"s1": prev["short_tokens"]["s1"]}})
        s1b = next(r for r in saved2["rules"] if r["id"] == "s1")
        ok("单字规则经试算确认才启用", s1b["enabled"] is True)
        ok("确认后仍给短词警告", any("已由试算确认" in w or "仍可能误伤" in w for w in saved2["warnings"]), saved2["warnings"])

        # 3) 包含匹配 / 防绕过 强警告但不静默禁用
        savedc = P.save_config(10, {"enabled": True, "rules": [
            _rule("AB", "replace", "contains", rid="c1", repl="X"),
            _rule("badword", mode="anti_bypass", rid="c2")]})
        ok("包含匹配给警告", any("包含匹配" in w for w in savedc["warnings"]), savedc["warnings"])
        ok("防绕过给警告", any("防绕过" in w for w in savedc["warnings"]), savedc["warnings"])
        # 正则未确认仍自动禁用
        savedr = P.save_config(10, {"enabled": True, "rules": [
            {"id": "rx1", "name": "正则", "enabled": True,
             "match": {"type": "regex", "pattern": "坏.*词"}, "action": {"type": "delete"}}]})
        ok("正则未试算确认仍禁用", next(r for r in savedr["rules"] if r["id"] == "rx1")["enabled"] is False)

        # 4) 整行删除密度 / 删除比例 / 命中示例
        lines = "\n".join(["普通正文一", "AD 广告行一", "普通正文二", "AD 广告行二", "AD 广告行三", "普通正文三"])
        prev2 = P.test_preview(10, {"text": lines, "rules": [_rule("AD", "remove_line", rid="rl1")]})
        ok("试算返回 spans", isinstance(prev2.get("spans"), list) and len(prev2["spans"]) == 3, prev2.get("spans"))
        ok("试算返回 stats/删除比例", isinstance(prev2.get("stats"), dict) and prev2.get("delete_ratio", 0) > 0, prev2.get("stats"))
        ok("试算返回耗时", isinstance(prev2.get("elapsed_ms"), (int, float)))
        ok("整行删除密度警告", any("整行删除占比" in w for w in prev2.get("warnings", [])), prev2.get("warnings"))
        ok("命中示例回传", any(h.get("examples") for h in prev2.get("hits", [])), prev2.get("hits"))
        out_lines = [x for x in prev2["output"].splitlines() if x.strip()]
        ok("整行删除只删命中行", len(out_lines) == 3 and all(x.startswith("普通") for x in out_lines), out_lines)

        # 5) 误伤：真实中文正文干扰词 + 通用广告规则
        ads = [_rule(p, rid="ad%d" % i) for i, p in enumerate(
            ["请收藏本站", "天才一秒记住", "最新章节", "请记住本书首发域名", "本章未完，请点击下一页继续阅读"])]
        prose = ("林墨推开教室门，老师正在讲《出师表》。他想起早上在广告牌前看见的通知，"
                 "心里默默记住时间。本站台上摆着一本旧书，收藏夹里还有几篇章节笔记。"
                 "云澈和苏晚在楼下等他，窗外下着细雨，走廊里很安静。")
        res = P.purify_text(prose, P.build_ctx(1, "b2", cfg=_cfg(ads)))
        ok("普通正文零误伤（角色名/常见词）", res["text"] == prose and not res["changed"], res["text"])
        ad_text = prose + "\n请收藏本站，天才一秒记住最新章节！\n本章未完，请点击下一页继续阅读"
        res2 = P.purify_text(ad_text, P.build_ctx(1, "b2", cfg=_cfg(ads)))
        ok("通用广告命中删除", "请收藏本站" not in res2["text"] and "天才一秒记住" not in res2["text"], res2["text"])
        ok("广告删除保留正文与换行", prose in res2["text"] and "林墨" in res2["text"], res2["text"][:120])

        # 6) 短英文：整词不误伤 class/assassin；同音形近不命中
        eng = "classic classroom pass assassin mass class; 刷单 待购 刷旦"
        cfgw = _cfg([_rule("ass", "delete", "word", rid="w1"), _rule("class", "delete", "word", rid="w2"),
                     _rule("刷单", rid="w3"), _rule("代购", rid="w4")])
        ro = P.purify_text(eng, P.build_ctx(1, "b3", cfg=cfgw))["text"]
        ok("短英文整词：classroom/assassin 不被误删", "classic classroom pass assassin mass" in ro, ro)
        ok("短英文整词：独立 class 命中", "class;" not in ro and "class " not in ro, ro)
        ok("同音形近不命中", "刷旦" in ro and "待购" in ro, ro)

        # 7) 白名单区间最终优先（白名单比命中更长也保护）
        cfgwl = _cfg([_rule("会员", rid="m1")], whitelist=["会员卡", "高级会员"])
        rw = P.purify_text("普通会员与会员卡及高级会员。", P.build_ctx(1, "b4", cfg=cfgwl))["text"]
        ok("白名单：普通会员被删", "普通会员" not in rw, rw)
        ok("白名单：会员卡/高级会员保留", "会员卡" in rw and "高级会员" in rw, rw)

        # 8) 重叠词 / 最长匹配不破坏正文
        cfgo = _cfg([_rule("坏词词", rid="o1", order=1), _rule("坏词", rid="o2", order=2)])
        ro2 = P.purify_text("前后坏词词中间", P.build_ctx(1, "b5", cfg=cfgo))
        ok("重叠词：只删一次不吞相邻", ro2["text"] == "前后中间", ro2["text"])
        ok("重叠词：计数为 1", len(ro2["map"]) == 1, ro2["map"])

        # 9) 保留周围标点/空格/分节符/破折号；分节符行不被整行删除
        cfgs = _cfg([_rule("坏词", rid="p1"), _rule("AD", "remove_line", rid="p2")])
        rp = P.purify_text("你好，坏词，世界……——结束。\n***\nAD 分隔行\n---\nAD 行", P.build_ctx(1, "b6", cfg=cfgs))["text"]
        ok("标点与省略号/破折号保留", "你好，世界……——结束。" in rp, rp)
        ok("分节符 *** 保留", "***" in rp, rp)
        ok("分节符 --- 保留", "---" in rp, rp)

        # 10) HTML：跨内联标签、保留图片/表格/链接、空壳剪除
        html = ('<div><p>林墨说：<em>请收</em>藏本站！</p>'
                '<p><img src="a.jpg" alt="图"/></p>'
                '<table><tr><td>普通数据 请收藏本站</td></tr></table>'
                '<p><a href="https://example.com/x">链接文字</a></p>'
                '<p>坏词</p><p>前后坏词中间</p></div>')
        rh = P.purify_html(html, P.build_ctx(1, "b7", cfg=_cfg([_rule("请收藏本站", rid="h1"), _rule("坏词", rid="h2")])))
        out_html = rh["html"]
        ok("HTML 跨内联标签命中", "请收" not in out_html and "藏本站" not in out_html, out_html)
        ok("HTML 保留图片", "<img" in out_html and "a.jpg" in out_html)
        ok("HTML 保留表格与正文", "<table" in out_html and "普通数据" in out_html)
        ok("HTML 保留链接 href", 'href="https://example.com/x"' in out_html and "链接文字" in out_html)
        ok("HTML 空壳段落剪除", "<p></p>" not in out_html and "<p>坏词</p>" not in out_html, out_html)
        ok("HTML 普通句只删命中词", "前后中间" in out_html, out_html)
        ok("HTML 标签基本成对", out_html.count("<p") == out_html.count("</p>"), out_html)

        # 11) mojibake 预览不误改正常中文；零宽清理保留 ZWJ
        moj = P.repair_mojibake_preview("正常的中文正文，不应被修改。")
        ok("mojibake：正常文本不变", moj.get("changed") is False and moj.get("after") == "正常的中文正文，不应被修改。", moj)
        garb = "æ­¤æ–‡å­—è£‚äº†"
        moj2 = P.repair_mojibake_preview(garb)
        ok("mojibake：乱码候选可预览", isinstance(moj2.get("steps"), list) and "before" in moj2 and "after" in moj2, moj2)
        inv = P.clean_invisible("普通\u200b正文👨‍👩‍👧‍👦保留")
        ok("零宽清理保留 emoji ZWJ", "\u200b" not in inv["text"] and "👨‍👩‍👧‍👦" in inv["text"], inv["text"])
        ok("编码诊断：正常中文不报警", P.diagnose_encoding("这是一段正常的中文小说正文，没有乱码。")["level"] == "ok")

        # 12) 配置历史 / 回滚 / 单规则启停不丢个人词表
        P.save_config(11, {"enabled": True, "rules": [_rule("词A", rid="a1"), _rule("词B", rid="a2")], "whitelist": ["保护词"]})
        P.save_config(11, {"enabled": True, "rules": [_rule("词A", rid="a1")], "whitelist": ["保护词"]})
        hist = P.list_history(11)
        ok("配置历史记录非空", len(hist) >= 1, hist)
        toggled = P.toggle_rule(11, "a1", False)
        ok("单条规则可停用", toggled and next(r for r in toggled["rules"] if r["id"] == "a1")["enabled"] is False)
        rb = P.rollback_config(11, hist[0]["id"])
        ok("回滚恢复规则且不丢白名单", rb and any(r["id"] == "a2" for r in rb["rules"]) and "保护词" in rb["whitelist"], rb)
        # 命中日志
        P.log_hits(11, "b1", "body", {"hits": [{"rule_id": "a1", "name": "词A", "count": 1, "action": "delete"}],
                                      "map": [{"start": 0}], "rules_hash": "x"}, source="test")
        ok("命中日志可读", len(P.get_hitlog(11)) >= 1)
    finally:
        P.core_init(old_core)


class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.cookies = {}
        self.csrf = ""

    def req(self, method, path, body=None, csrf=True):
        h = {"Accept": "*/*", "Sec-Fetch-Site": "same-origin", "Origin": self.base}
        if self.csrf and csrf:
            h["X-CSRF-Token"] = self.csrf
        if self.cookies:
            h["Cookie"] = "; ".join("%s=%s" % (k, v) for k, v in self.cookies.items())
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            h["Content-Type"] = "application/json"
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            resp = urllib.request.urlopen(r, timeout=30)
            b = resp.read()
            for sc in resp.headers.get_all("Set-Cookie") or []:
                part = sc.split(";")[0]
                if "=" in part:
                    k, v = part.split("=", 1)
                    self.cookies[k] = v
            return resp.status, b
        except urllib.error.HTTPError as e:
            return e.code, e.read()
        except Exception as e:
            return -1, ("<conn-error: %s>" % type(e).__name__).encode()


PROCS = []


def start_instance(port, lib, data, tmp):
    cfg = {"library_dir": lib, "port": port, "share_mode": True, "fulltext": False, "auto_backup_daily": False}
    cfgpath = os.path.join(data, "config.json")
    with open(cfgpath, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    lf = open(os.path.join(tmp, "inst-%d.log" % port), "w")
    p = subprocess.Popen(
        [sys.executable, "server.py", "--port", str(port), "--library", lib,
         "--data-dir", data, "--config", cfgpath, "--no-browser"],
        cwd=REPO, stdout=lf, stderr=subprocess.STDOUT, preexec_fn=os.setsid)
    PROCS.append(p)
    t0 = time.time()
    while time.time() - t0 < 25:
        try:
            r = urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=3)
            if r.status < 500:
                return p
        except urllib.error.HTTPError:
            return p
        except Exception:
            time.sleep(0.4)
    raise RuntimeError("server not ready on %d" % port)


def stop_all():
    for p in PROCS:
        try:
            if p.poll() is None:
                os.killpg(os.getpgid(p.pid), signal.SIGTERM)
                p.wait(timeout=5)
        except Exception:
            try:
                os.killpg(os.getpgid(p.pid), signal.SIGKILL)
            except Exception:
                pass
    PROCS[:] = []


def make_epub(path, body_inner):
    xhtml = ('<?xml version="1.0" encoding="utf-8"?>'
             '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
             '<p>第一章 标题</p>' + body_inner + '</body></html>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<dc:title>质量测试书</dc:title><dc:creator>测试</dc:creator></metadata>'
                   '<manifest><item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/></manifest>'
                   '<spine><itemref idref="c1"/></spine></package>')
        z.writestr("OEBPS/c1.xhtml", xhtml)


def main():
    tmp = tempfile.mkdtemp(prefix="shuge_v54_")
    test_engine_safety(tmp)
    lib = os.path.join(tmp, "library"); data = os.path.join(tmp, "data")
    os.makedirs(lib, exist_ok=True); os.makedirs(data, exist_ok=True)
    txt_path = os.path.join(lib, "质量样本.txt")
    body = ("第一章 开端\n林墨走进教室，老师说：请收藏本站。\n普通正文第二行。\n"
            "AD 广告行一\nAD 广告行二\n林墨想起会员卡和高级会员，普通会员站在门口。\n")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(body)
    txt_sha = hashlib.sha256(open(txt_path, "rb").read()).hexdigest()
    epub_path = os.path.join(lib, "质量样本.epub")
    make_epub(epub_path, "<p>林墨说：请收<em>藏</em>本站！坏词。</p><p><img src='x.jpg'/></p><p>普通正文。</p>")
    epub_sha = hashlib.sha256(open(epub_path, "rb").read()).hexdigest()

    start_instance(PORT, lib, data, tmp)
    try:
        admin = Client("http://127.0.0.1:%d" % PORT)
        st, bb = admin.req("GET", "/api/bootstrap", csrf=False)
        admin.csrf = (jget(bb).get("auth") or {}).get("csrf") or ""
        items = []
        t0 = time.time()
        while time.time() - t0 < 30:
            st, b = admin.req("GET", "/api/books?limit=500", csrf=False)
            items = jget(b).get("items", [])
            if len(items) >= 2:
                break
            time.sleep(0.5)
        ok("样本入库（TXT+EPUB）", len(items) >= 2, len(items))
        tb = next((x for x in items if x["name"].endswith(".txt")), None)
        eb = next((x for x in items if x["name"].endswith(".epub")), None)

        # 保存含单字+包含+整行的规则
        rules = [
            {"id": "q1", "name": "广告", "enabled": True, "order": 10, "target": "body",
             "match": {"type": "literal", "pattern": "请收藏本站"}, "action": {"type": "delete"}},
            {"id": "q2", "name": "整行AD", "enabled": True, "order": 20, "target": "body",
             "match": {"type": "literal", "pattern": "AD "}, "action": {"type": "remove_line"}},
            {"id": "q3", "name": "会员", "enabled": True, "order": 30, "target": "body",
             "match": {"type": "word", "pattern": "会员"}, "action": {"type": "delete"}},
            {"id": "q4", "name": "单字", "enabled": True, "order": 40, "target": "body",
             "match": {"type": "literal", "pattern": "的"}, "action": {"type": "delete"}},
        ]
        st, b = admin.req("POST", "/api/purify/config", {"enabled": True, "rules": rules, "whitelist": ["会员卡", "高级会员"]})
        j = jget(b)
        ok("HTTP 保存规则成功", st == 200 and j.get("ok") is True, j)
        cfg = (j.get("config") or {})
        q4 = next((r for r in cfg.get("rules", []) if r.get("id") == "q4"), {})
        ok("HTTP 单字规则未确认禁用", q4.get("enabled") is False)
        ok("HTTP 保存警告含短词", any("单字/超短词" in w for w in (cfg.get("warnings") or [])), cfg.get("warnings"))

        st, b = admin.req("POST", "/api/purify/test", {"text": "老师说请收藏本站。\nAD 广告行一\n林墨的会员卡和会员。"})
        j = jget(b)
        ok("HTTP 试算返回 spans", isinstance(j.get("spans"), list) and len(j.get("spans", [])) >= 3, j.get("spans"))
        ok("HTTP 试算返回统计与删除比例", isinstance(j.get("stats"), dict) and j.get("delete_ratio", 0) > 0, j.get("stats"))
        ok("HTTP 试算返回 warnings/耗时/命中示例", isinstance(j.get("warnings"), list) and "elapsed_ms" in j and any(h.get("examples") for h in j.get("hits", [])), j)
        ok("HTTP 试算含整行密度警告", any("整行删除" in w for w in j.get("warnings", [])), j.get("warnings"))
        short_tok = (j.get("short_tokens") or {}).get("q4")
        ok("HTTP 试算返回单字确认令牌", bool(short_tok), j.get("short_tokens"))

        # 用令牌确认保存单字规则
        rules_c = json.loads(json.dumps(rules))
        for r in rules_c:
            if r["id"] == "q4":
                r["enabled"] = True
        st, b = admin.req("POST", "/api/purify/config", {"enabled": True, "rules": rules_c,
                                                        "whitelist": ["会员卡", "高级会员"],
                                                        "short_confirmed": {"q4": short_tok}})
        j = jget(b)
        q4b = next((r for r in (j.get("config") or {}).get("rules", []) if r.get("id") == "q4"), {})
        ok("HTTP 单字经试算确认启用", st == 200 and q4b.get("enabled") is True, q4b)

        if tb:
            bid = tb["id"]
            st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
            j = jget(b)
            txt = j.get("text") or ""
            ok("HTTP 正文净化：广告删除+白名单生效", "请收藏本站" not in txt and "会员卡" in txt and "高级会员" in txt, txt)
            ok("HTTP 正文净化：整行 AD 删除", "AD 广告行一" not in txt and "AD 广告行二" not in txt, txt)
            ok("HTTP 正文：分节符与普通句保留", "林墨走进教室" in txt and "普通正文第二行" in txt, txt)
            st, b = admin.req("GET", "/api/purify/hitlog", csrf=False)
            j = jget(b)
            ok("HTTP 命中日志有记录", j.get("ok") and len(j.get("items", [])) >= 1, j)
            # 历史 + 回滚
            st, b = admin.req("GET", "/api/purify/history", csrf=False)
            hist = jget(b).get("snapshots") or []
            ok("HTTP 历史快照非空", len(hist) >= 1, hist)
            # 单条停用
            st, b = admin.req("POST", "/api/purify/rule/toggle", {"rule_id": "q1", "enabled": False})
            j = jget(b)
            ok("HTTP 单条规则停用", st == 200 and next((r for r in j.get("config", {}).get("rules", []) if r.get("id") == "q1"), {}).get("enabled") is False, j)
            st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
            ok("HTTP 停用后广告恢复原文", "请收藏本站" in (jget(b).get("text") or ""))
            # 回滚
            if hist:
                st, b = admin.req("POST", "/api/purify/rollback", {"history_id": hist[0]["id"]})
                j = jget(b)
                ok("HTTP 回滚成功且白名单不丢", st == 200 and "会员卡" in (j.get("config", {}).get("whitelist") or []), j)
                ok("HTTP 回滚恢复停用规则", any(r.get("id") == "q1" and r.get("enabled") for r in j.get("config", {}).get("rules", [])), j)
            # 单本临时关闭
            st, b = admin.req("POST", "/api/purify/book", {"book_id": bid, "paused": True})
            ok("HTTP 单本临时关闭", st == 200 and jget(b).get("ok") is True)
            st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
            ok("HTTP 单本关闭后原文", "请收藏本站" in (jget(b).get("text") or ""))
            admin.req("POST", "/api/purify/book", {"book_id": bid, "paused": False})

        if eb:
            bid = eb["id"]
            st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
            j = jget(b)
            html = j.get("html") or ""
            ok("HTTP EPUB 跨内联标签净化", "请收" not in html and "藏本站" not in html, html[:300])
            ok("HTTP EPUB 图片保留", "<img" in html and "x.jpg" in html, html[:300])
            ok("HTTP EPUB 普通正文保留", "普通正文" in html and "林墨说" in html, html[:300])
            st, b = admin.req("GET", "/api/book/%s/content/0?filter=raw" % bid, csrf=False)
            ok("HTTP EPUB raw 通道原文", "请收" in (jget(b).get("html") or ""))
            ok("原书 sha256 不变（TXT/EPUB）",
               hashlib.sha256(open(txt_path, "rb").read()).hexdigest() == txt_sha and
               hashlib.sha256(open(epub_path, "rb").read()).hexdigest() == epub_sha)

        # Legado 导入：@js 不支持、正则需预览且默认禁用
        leg = {"purifyContent": [
            {"name": "字面", "isRegex": False, "pattern": "导入广告语", "replacement": ""},
            {"name": "正则", "isRegex": True, "pattern": "求.*月票", "replacement": ""},
            {"name": "脚本", "isRegex": False, "pattern": "脚本词", "replacement": "@js:1+1"}]}
        st, b = admin.req("POST", "/api/purify/import", {"format": "legado-json", "content": json.dumps(leg, ensure_ascii=False)})
        j = jget(b)
        rep = j.get("report") or {}
        ok("Legado：@js 列 unsupported", len(rep.get("unsupported") or []) >= 1, rep)
        ok("Legado：正则需预览", len(rep.get("needs_preview") or []) >= 1, rep)

        # 总关闭 → 原文
        admin.req("POST", "/api/purify/config", {"enabled": False, "rules": rules_c, "whitelist": ["会员卡", "高级会员"]})
        if tb:
            st, b = admin.req("GET", "/api/book/%s/content/0" % tb["id"], csrf=False)
            ok("HTTP 总开关关闭恢复原文", "请收藏本站" in (jget(b).get("text") or ""))
    finally:
        stop_all()

    r = subprocess.run([sys.executable, os.path.join(REPO, "scripts", "audit_no_outbound.py")],
                       capture_output=True, text=True, cwd=REPO)
    ok("audit_no_outbound 全绿", r.returncode == 0, (r.stdout[-400:] + r.stderr[-200:]))
    print("---- v54 回归: PASS=%d FAIL=%d ----" % (PASS, len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
