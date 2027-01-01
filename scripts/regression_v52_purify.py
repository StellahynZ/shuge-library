#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v52 回归：第6波统一净化引擎（离线白板机可跑，端口 18832）。

覆盖（对应 wave6 契约 + v0.3 增补）：
  - match_mode：standard / anti_bypass 三开关（忽略标点 / 压缩重复 / leetspeak），不做 fuzzy；
  - action：delete / replace / remove_line / detection_only（span + 计数，不隐藏）；
  - target：body / title / toc / all；白名单最终优先；删除保留周围标点空格；
  - 字面量 AC + 正则编译按 ruleset_hash 模块级缓存；章节结果进程内 LRU；
  - Legado purify JSON 字段映射 / @js: 跳过列 unsupported / 正则 ReDoS+语法预检 needs_preview；
  - 常见污染候选只建议不自动；跨标签同块命中 / 空壳移除 / 图片表格 href 保留 / ZWJ 保留 / 坐标映射；
  - 编码诊断警告、mojibake 仅手动预览；净化版 EPUB 另存 + 结构校验失败回滚、原书 sha256 不变；
  - raw 通道返回原文；引擎异常回退原文；默认关闭回到原文；零外联审计。

约束：仅 /tmp 临时目录起独立实例；不访问外网；退出码 0 仅全部通过。
"""
import sys, os, json, time, subprocess, signal, tempfile, urllib.request, urllib.error, hashlib, zipfile, io

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V52_PORT", "18832"))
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


# ---------------------------------------------------------------------------
# A. 引擎单元级测试（进程内）
# ---------------------------------------------------------------------------
def _cfg(rules, enabled=True, whitelist=None, per_book=None):
    return {"enabled": enabled, "rules": rules, "whitelist": whitelist or [],
            "per_book": per_book or {}}


def _rule(pat, atype="delete", mtype="literal", **kw):
    r = {"id": kw.get("rid", "r1"), "name": kw.get("name", pat), "enabled": True,
         "order": kw.get("order", 1), "target": kw.get("target", "all"),
         "match": {"type": mtype, "pattern": pat, "ignore_case": kw.get("ic", False),
                   "match_mode": kw.get("mode", "standard"),
                   "bypass": kw.get("bypass", {"ignore_punct": False, "compress_repeat": False, "leetspeak": False})},
         "action": {"type": atype, "replacement": kw.get("repl", "")}}
    return r


def test_engine():
    import shuge_purify as P
    P._purge_cache(); P._purge_ruleset()

    # 1. 不可见字符脚本感知
    r = P.clean_invisible("你好\u200b世界\u200d🙂\u200d👍 ﷲ\u200cبل\u200cب \ufeff")
    ok("不可见：ZWSP/BOM 清理", "\u200b" not in r["text"] and "\ufeff" not in r["text"])
    ok("不可见：emoji ZWJ 保留", r["text"].count("\u200d") == 2, r["stats"])
    ok("不可见：阿拉伯/印度 ZWNJ 保留", r["text"].count("\u200c") == 2)
    ok("不可见：统计准确", r["stats"]["removed"]["zwsp"] == 1 and r["stats"]["removed"]["bom"] == 1, r["stats"])

    # 2. standard literal 删除 / contains 替换
    cfg = _cfg([_rule("坏词", "delete", rid="r1"),
                _rule("AB", "replace", "contains", rid="r2", repl="XX")])
    ctx = P.build_ctx(1, "b1", cfg=cfg)
    res = P.purify_text("这是坏词与保护，含AB和内容。坏词再来。", ctx)
    ok("standard：删除无痕", "坏词" not in res["text"], res["text"])
    ok("standard：替换生效", "XX" in res["text"] and "AB" not in res["text"], res["text"])

    # 3. 词边界
    cfgw = _cfg([_rule("apple", "delete", "word")])
    ctxw = P.build_ctx(1, "b", cfg=cfgw)
    ok("word：整词命中", "apple" not in P.purify_text("apple pie", ctxw)["text"])
    ok("word：子串不命中", "pineapple" in P.purify_text("pineapple", ctxw)["text"])

    # 4. 最长匹配
    cfgl = _cfg([_rule("bad", delete := "delete"), _rule("badword", "delete")])
    # 顺序按 order；构造最长词优先
    cfgl["rules"] = [_rule("badword", "delete", rid="a2", order=1), _rule("bad", "delete", rid="a1", order=2)]
    ctxl = P.build_ctx(1, "b", cfg=cfgl)
    rl = P.purify_text("badword", ctxl)
    ok("最长匹配：整词删除", rl["text"] == "", rl["text"])

    # 5. 白名单最终优先
    cfgwl = _cfg([_rule("保护词", "delete")], whitelist=["保护词"])
    ctxwl = P.build_ctx(1, "b", cfg=cfgwl)
    ok("白名单：命中区间不处理", P.purify_text("保护词坏词", ctxwl)["text"] == "保护词坏词" or
       "保护词" in P.purify_text("保护词坏词", ctxwl)["text"], P.purify_text("保护词坏词", ctxwl)["text"])

    # 6. 删除保留周围标点空格；连续标点折叠；不碰省略号/破折号
    cfgp = _cfg([_rule("坏词", "delete")])
    ctxp = P.build_ctx(1, "b", cfg=cfgp)
    rp = P.purify_text("你好，坏词，世界……——结束。", ctxp)
    ok("保留标点：逗号未被吞", "你好，世界" in rp["text"], rp["text"])
    ok("保留标点：省略号/破折号保留", "……" in rp["text"] and "——" in rp["text"], rp["text"])
    rpc = P.purify_text("坏词，，两个", P.build_ctx(1, "b", cfg=cfgp))
    ok("连续标点折叠", "，，" not in rpc["text"], rpc["text"])

    # 7. anti_bypass 三开关
    bypass = {"ignore_punct": True, "compress_repeat": True, "leetspeak": True}
    cfga = _cfg([_rule("badword", "delete", mode="anti_bypass", bypass=bypass, ic=True)])
    for sample in ("b-a-d.w-o-r-d", "bbaaddwoord", "b4dw0rd", "BADWORD"):
        ctxa = P.build_ctx(1, "b", cfg=cfga)
        ra = P.purify_text(sample + " 尾巴", ctxa)
        ok("防绕过：%s 命中" % sample, "badword" not in ra["text"].lower() and sample not in ra["text"], ra["text"])
    # 开关独立：关闭 ignore_punct 时带标点不命中
    cfgo = _cfg([_rule("badword", "delete", mode="anti_bypass",
                       bypass={"ignore_punct": False, "compress_repeat": False, "leetspeak": False})])
    ok("防绕过：standard 模式标点分隔不命中", "b-a-d" in P.purify_text("b-a-d", P.build_ctx(1, "b", cfg=cfgo))["text"])

    # 8. detection_only：文本不变，span/计数返回
    cfgd = _cfg([_rule("检测词", "detection_only")])
    ctxd = P.build_ctx(1, "b", cfg=cfgd)
    rd = P.purify_text("这里有检测词和检测词。", ctxd)
    ok("detection_only：文本不变", rd["text"] == "这里有检测词和检测词。")
    ok("detection_only：span 计数=2", len(rd["map"]) == 2 and rd["hits"][0]["count"] == 2, rd["map"])

    # 9. target 路由
    cfg_t = _cfg([_rule("标题词", "delete", target="title"),
                  _rule("正文词", "delete", target="body")])
    ctx_t = P.build_ctx(1, "b", cfg=cfg_t)
    ok("target：title 规则作用于 title", "标题词" not in P.purify_text("标题词", ctx_t, target="title")["text"])
    ok("target：title 规则不作用于 body", "标题词" in P.purify_text("标题词", ctx_t, target="body")["text"])
    ok("target：body 规则作用于 body", "正文词" not in P.purify_text("正文词", ctx_t, target="body")["text"])
    ok("target：body 规则不作用于 title", "正文词" in P.purify_text("正文词", ctx_t, target="title")["text"])
    ok("target：all 规则双向", "正文词" not in P.purify_text("正文词", P.build_ctx(1, "b",
        cfg=_cfg([_rule("正文词", "delete", target="all")])), target="title")["text"])

    # 10. 坐标映射
    cfxc = _cfg([_rule("坏词", "delete")])
    ctxc = P.build_ctx(1, "b", cfg=cfxc)
    rxc = P.purify_text("前缀坏词后缀", ctxc)
    m = rxc["map"][0]
    ok("坐标：区间对应原文", m["start"] == 2 and m["end"] == 4 and m["orig_len"] == 2, m)

    # 11. HTML：跨标签同块命中 / 空壳移除 / 跨段不合并 / 图片表格 href 保留
    cfgh = _cfg([_rule("坏词", "delete"), _rule("AB", "replace", "contains", repl="XX")])
    ctxh = P.build_ctx(1, "b", cfg=cfgh)
    html = ('<p>一段坏词<span>内嵌AB</span></p><p><span>坏词</span></p>'
            '<p>保留<a href="/x/y">坏词链接</a></p><img src="/z.png"/><table><tr><td>坏词表格</td></tr></table>')
    rh = P.purify_html(html, ctxh)
    ok("HTML：跨标签替换", "内嵌XX" in rh["html"], rh["html"])
    ok("HTML：空壳段落移除", "<p><span></span></p>" not in rh["html"], rh["html"])
    ok("HTML：链接 href 保留", 'href="/x/y"' in rh["html"])
    ok("HTML：图片保留", 'src="/z.png"' in rh["html"])
    ok("HTML：表格保留", "<table>" in rh["html"])
    ok("HTML：跨段不合并", rh["html"].count("<p>") == 2, rh["html"])

    # 12. 编译缓存命中（同一 ruleset_hash 第二次不重建）
    P._purge_ruleset()
    c1 = P._compile_ruleset(ctxh, "body")
    c2 = P._compile_ruleset(ctxh, "body")
    ok("编译缓存：首次未命中、二次命中", c1[3] is False and c2[3] is True, (c1[3], c2[3]))

    # 13. 章节 LRU
    P.cache_put(ctxh, 0, {"text": "x"})
    ok("章节 LRU：命中返回", P.cache_get(ctxh, 0)["text"] == "x")
    P.cache_put(ctxh, 1, {"text": "y"})
    ok("章节 LRU：另一章独立", P.cache_get(ctxh, 1)["text"] == "y")

    # 14. 编码诊断
    ok("诊断：正常文本 ok", P.diagnose_encoding("正常中文段落，没有替换字符。")["level"] == "ok")
    mojibake = "Ã¤Â¸Â­Ã¦â€“Â‡Ã©Â¡Â·"
    ok("诊断：乱码样本 warn", P.diagnose_encoding(mojibake)["level"] == "warn")

    # 15. mojibake 手动预览：正常文本不改；高置信候选给出
    rp = P.repair_mojibake_preview("正常文本，不做改动。")
    ok("预览：正常文本不改", rp["changed"] is False and rp["after"] == rp["before"])

    # 16. 正则预检：危险模式拒绝
    try:
        P.normalize_config({"enabled": True, "rules": [{"id": "x", "match": {"type": "regex", "pattern": "(a+)+"},
                                                        "action": {"type": "delete"}}]})
        ok("正则预检：嵌套量词拒绝", False)
    except ValueError:
        ok("正则预检：嵌套量词拒绝", True)
    # 未确认正则保存后禁用
    saved = P.save_config("t_u1", {"enabled": True, "rules": [
        {"id": "rx1", "name": "正则", "match": {"type": "regex", "pattern": "abc\\d+"}, "action": {"type": "delete"}}]})
    rx = [r for r in saved["rules"] if r["id"] == "rx1"][0]
    ok("正则：未确认自动禁用", rx["enabled"] is False, saved["warnings"])

    # 17. Legado 导入审计
    legado = {"purifyContent": [
        {"name": "书名号", "isEnabled": True, "isRegex": False, "pattern": "某某", "replacement": "", "scopeContent": True},
        {"name": "正则条", "isRegex": True, "pattern": "求.*月票", "replacement": ""},
        {"name": "脚本条", "pattern": "abc", "replacement": "@js:1+1"},
    ]}
    imp = P.import_rules("t_u1", {"format": "legado-json", "content": json.dumps(legado, ensure_ascii=False)})
    rep = imp["report"]
    ok("Legado：字面量 importable", "书名号" in rep["importable"], rep)
    ok("Legado：正则 needs_preview", "正则条" in rep["needs_preview"], rep)
    ok("Legado：@js: 列 unsupported", any("脚本" in x or "@js" in x for x in rep["unsupported"]), rep)

    # 18. 候选扫描：只建议不自动
    cands = P.scan_candidates("t_u1", "")
    ok("候选：返回结构", "candidates" in cands and "note" in cands)

    # 19. 零外联：引擎源码不引入出站库
    src = open(os.path.join(REPO, "shuge_purify.py"), encoding="utf-8").read()
    ok("零外联：无请求库/套接字", not any(k in src for k in
        ("urllib.request", "requests", "http.client", "socket", "urlopen", "smtplib", "ftplib")))


def test_golden():
    """黄金语料：真实中文广告/水印、mojibake、日韩字节、emoji ZWJ、零宽、
    误伤、性能/缓存命中、导出结构回滚负例。"""
    import shuge_purify as P
    P._purge_cache(); P._purge_ruleset()

    # 1. 真实中文 TXT 广告/水印：正文叙事段不误伤，广告行可被规则清除
    narrative = "夜色深沉，主角推门而入，心中百感交集，脚步没有半分迟疑。"
    ad_lines = ("【广告】请关注公众号某某书阁，加群号码幺二三四五。\n"
                "求月票！求收藏！新书求推荐票！\n"
                "联系邮箱 email@example.com\n"
                "https://example.com/page/123")
    golden = narrative + "\n" + ad_lines
    cfg = _cfg([_rule("求月票！求收藏！新书求推荐票！", "delete", rid="g1"),
                _rule("email@example.com", "delete", rid="g2"),
                _rule("https://example.com/page/123", "delete", rid="g3")])
    ctx = P.build_ctx(1, "golden", cfg=cfg)
    res = P.purify_text(golden, ctx)
    ok("黄金：叙事段零误伤", narrative in res["text"], res["text"])
    ok("黄金：广告残句清除", "求月票" not in res["text"] and "email@example.com" not in res["text"], res["text"])
    # 白名单最终优先：即使规则命中也保留
    cfgw = _cfg([_rule("保护", "delete")], whitelist=["保护"])
    rw = P.purify_text("这里是保护与普通段落。", P.build_ctx(1, "g", cfg=cfgw))
    ok("黄金：白名单命中保留", "保护" in rw["text"], rw["text"])
    # 无规则时正常文本逐字不变（hash 比对）
    r0 = P.purify_text(narrative, P.build_ctx(1, "g", cfg=_cfg([])))
    ok("黄金：空规则集文本不改", hashlib.sha256(r0["text"].encode()).hexdigest() ==
       hashlib.sha256(narrative.encode()).hexdigest())

    # 2. mojibake：诊断 warn；预览正常文本不改；日韩字节候选非空
    moj = "Ã¤Â¸Â­Ã¦â€“Â‡"
    ok("黄金：乱码样本诊断 warn", P.diagnose_encoding(moj)["level"] == "warn")
    pr = P.repair_mojibake_preview(narrative)
    ok("黄金：预览不改正常文本", pr["changed"] is False and pr["after"] == narrative)
    jp = "これは日本語の本文です".encode("shift_jis")
    kr = "한국어 본문".encode("euc-kr")
    cj = P.detect_encoding_candidates(jp)["candidates"]
    ck = P.detect_encoding_candidates(kr)["candidates"]
    ok("黄金：日韩字节候选非空", len(cj) >= 1 and len(ck) >= 1, (cj, ck))

    # 3. emoji ZWJ / 零宽字符：ZWSP/BOM 清理，emoji 序列与连接符保留
    em = "家庭👨\u200d👩\u200d👧，阿拉伯 س\u200cب 连接，包裹\u200b零宽\u200b段"
    ce = P.clean_invisible(em)
    ok("黄金：emoji ZWJ 序列保留", "👨\u200d👩\u200d👧" in ce["text"], ce["text"])
    ok("黄金：ZWNJ 保留", "س\u200cب" in ce["text"])
    ok("黄金：ZWSP 已清理", "\u200b" not in ce["text"])

    # 4. 性能与编译/章节缓存：大文本二次读取走 LRU，编译二次命中
    big = "这段正常叙事，重复填充以测性能。" * 200  # 约 5000+ 字
    rules = [_rule("坏词%d" % i, "delete", rid="g%d" % i) for i in range(20)]
    ctxp = P.build_ctx(1, "perf", cfg=_cfg(rules))
    t0 = time.time()
    P.purify_text(big, ctxp)
    t1 = time.time()
    P.cache_put(ctxp, 0, {"text": big})
    t2 = time.time()
    P.purify_text(big, ctxp)
    t3 = time.time()
    ok("黄金：首次净化耗时 < 1.0s", (t1 - t0) < 1.0, "%.3fs" % (t1 - t0))
    ok("黄金：LRU 命中二次读取更快/可复用", (t3 - t2) < (t1 - t0) + 0.05)
    P._purge_ruleset()
    c1 = P._compile_ruleset(ctxp, "body"); c2 = P._compile_ruleset(ctxp, "body")
    ok("黄金：编译缓存二次命中", c1[3] is False and c2[3] is True)

    # 5. 导出结构回滚负例：损坏 XML 的 epub 校验不通过（不产出净化版）
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("OEBPS/bad.xhtml", "<html><body><p>未闭合段落<div>坏结构")
    ok("黄金：损坏 EPUB 校验失败", P._validate_epub_zip(bad.getvalue())[0] is False)

    # 6. Legado 规则包审计：@js 跳过列 unsupported，正则 needs_preview，字面量可导入
    legado = {"purifyContent": [
        {"name": "字面", "isEnabled": True, "isRegex": False, "pattern": "某某", "replacement": ""},
        {"name": "正则", "isRegex": True, "pattern": "求.*月票", "replacement": ""},
        {"name": "脚本", "pattern": "x", "replacement": "@js:1+1"},
    ]}
    rep = P.import_rules("t_g", {"format": "legado-json", "content":
                                 json.dumps(legado, ensure_ascii=False)})["report"]
    ok("黄金：Legado 字面量可导入", "字面" in rep["importable"])
    ok("黄金：Legado 正则需预览", "正则" in rep["needs_preview"])
    ok("黄金：Legado @js 列 unsupported", any("@js" in x for x in rep["unsupported"]))


# ---------------------------------------------------------------------------
# B. HTTP 集成测试
# ---------------------------------------------------------------------------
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
    cfg = {"library_dir": lib, "port": port, "share_mode": True,
           "fulltext": False, "auto_backup_daily": False}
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


def make_minimal_epub(path, body_text):
    xhtml = ('<?xml version="1.0" encoding="utf-8"?>'
             '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
             '<p>第一章 标题词</p><p>正文里的坏词段落，还有AB占位。</p></body></html>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<dc:title>净化测试书</dc:title><dc:creator>测试作者</dc:creator></metadata>'
                   '<manifest><item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/></manifest>'
                   '<spine><itemref idref="c1"/></spine></package>')
        z.writestr("OEBPS/c1.xhtml", xhtml)


def main():
    test_engine()
    test_golden()
    print("临时目录: %s" % tempfile.gettempdir())
    tmp = tempfile.mkdtemp(prefix="shuge_v52_")
    lib = os.path.join(tmp, "library")
    data = os.path.join(tmp, "data")
    os.makedirs(lib, exist_ok=True)
    os.makedirs(data, exist_ok=True)

    # 文本样本
    txt_body = "第一章 章节标题\n这是正文坏词段落，包含AB占位。\n第二章 第二章内容\n坏词再来一行。\n"
    with open(os.path.join(lib, "净化测试书.txt"), "w", encoding="utf-8") as f:
        f.write(txt_body)
    epub_path = os.path.join(lib, "净化测试书.epub")
    make_minimal_epub(epub_path, "第一章 标题词\n<p>正文坏词与AB占位。</p>")
    epub_src_sha = hashlib.sha256(open(epub_path, "rb").read()).hexdigest()

    start_instance(PORT, lib, data, tmp)
    try:
        admin = Client("http://127.0.0.1:%d" % PORT)
        st, bb = admin.req("GET", "/api/bootstrap", csrf=False)
        boot = jget(bb)
        admin.csrf = (boot.get("auth") or {}).get("csrf") or ""

        # 等书入库
        items = []
        t0 = time.time()
        while time.time() - t0 < 30:
            st, b = admin.req("GET", "/api/books?limit=500", csrf=False)
            items = jget(b).get("items", [])
            if len(items) >= 2:
                break
            time.sleep(0.5)
        ok("样本入库", len(items) >= 2, "实际 %d" % len(items))
        by_name = {b.get("name"): b for b in items}
        txt_book = next((b for b in items if b["name"].endswith(".txt")), None)
        epub_book = next((b for b in items if b["name"].endswith(".epub")), None)
        ok("TXT/EPUB 均在库", txt_book is not None and epub_book is not None, list(by_name))

        # 默认关闭：原文返回
        st, b = admin.req("GET", "/api/purify/config", csrf=False)
        j = jget(b)
        ok("配置：默认 enabled=false", j.get("config", {}).get("enabled") is False, j)

        if txt_book:
            bid = txt_book["id"]
            st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
            j = jget(b)
            ok("默认关闭：正文原文", "坏词" in (j.get("text") or ""), j.get("text"))

            # 保存规则
            rules = [
                {"id": "p1", "name": "坏词", "enabled": True, "order": 1, "target": "body",
                 "match": {"type": "literal", "pattern": "坏词", "ignore_case": False},
                 "action": {"type": "delete"}},
                {"id": "p2", "name": "AB", "enabled": True, "order": 2, "target": "body",
                 "match": {"type": "contains", "pattern": "AB"}, "action": {"type": "replace", "replacement": "XX"}},
            ]
            st, b = admin.req("POST", "/api/purify/config", {"enabled": True, "rules": rules})
            j = jget(b)
            ok("配置：保存成功", st == 200 and j.get("ok") is True, j)

            st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
            j = jget(b)
            txt = j.get("text") or ""
            ok("正文：净化后无痕删除", "坏词" not in txt, txt)
            ok("正文：替换生效", "XX" in txt and "AB" not in txt, txt)
            fmeta = j.get("filter") or {}
            ok("正文：filter 元数据回传", fmeta.get("rules_hash") and fmeta.get("hits") is not None, fmeta)

            # raw 通道返回原文
            st, b = admin.req("GET", "/api/book/%s/content/0?filter=raw" % bid, csrf=False)
            j = jget(b)
            ok("raw：通道返回原文", "坏词" in (j.get("text") or ""), j.get("text"))

            # 试算接口
            st, b = admin.req("POST", "/api/purify/test", {"text": "坏词和AB占位", "target": "body"})
            j = jget(b)
            ok("试算：输出 + 命中数", j.get("ok") and j.get("hit_count", 0) >= 1, j)
            ok("试算：diff 结构", isinstance(j.get("diff"), list))

            # 目录标题净化
            st, b = admin.req("GET", "/api/book/%s/toc" % bid, csrf=False)
            j = jget(b)
            ok("目录：接口可读", j.get("total", 0) >= 1, j)

            # 批注：写入一条再读取净化 / raw
            st, b = admin.req("POST", "/api/annotations", {
                "book_id": bid, "chapter": 0, "quote": "这里有坏词摘录", "note": "坏词笔记"})
            j = jget(b)
            ok("批注：保存成功", st == 200 and j.get("ok") is True, j)
            st, b = admin.req("GET", "/api/book/%s/annotations" % bid, csrf=False)
            j = jget(b)
            items_a = j.get("items", [])
            ok("批注：列表净化显示", items_a and "坏词" not in (items_a[0].get("quote") or ""), items_a[:1])
            st, b = admin.req("GET", "/api/book/%s/annotations?filter=raw" % bid, csrf=False)
            j = jget(b)
            items_a = j.get("items", [])
            ok("批注：raw 原文", items_a and "坏词" in (items_a[0].get("quote") or ""), items_a[:1])

            # 候选扫描
            st, b = admin.req("GET", "/api/purify/candidates?book_id=%s" % bid, csrf=False)
            j = jget(b)
            ok("候选：接口返回清单", "candidates" in j, j)

        if epub_book:
            bid = epub_book["id"]
            # 净化版 EPUB 另存
            st, b = admin.req("GET", "/api/purify/export-epub?book_id=%s" % bid, csrf=False)
            ok("导出：EPUB 另存 200", st == 200, st)
            if st == 200:
                ok("导出：字节为合法 zip", b[:2] == b"PK")
                # 原书 sha256 不变
                now_sha = hashlib.sha256(open(epub_path, "rb").read()).hexdigest()
                ok("导出：原书 sha256 不变", now_sha == epub_src_sha)
            # EPUB 正文净化
            st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
            j = jget(b)
            ok("EPUB 正文：净化返回", "html" in j, j)

        # 导入接口（Legado JSON）
        legado = {"purifyContent": [{"name": "导入词", "isRegex": False, "pattern": "导入屏蔽", "replacement": ""}]}
        st, b = admin.req("POST", "/api/purify/import", {"format": "legado-json", "content": json.dumps(legado, ensure_ascii=False)})
        j = jget(b)
        ok("导入：接口报告", j.get("ok") and "importable" in j.get("report", {}), j)

        # 关闭规则 → 回到原文（回退开关）
        if txt_book:
            admin.req("POST", "/api/purify/config", {"enabled": False, "rules": []})
            st, b = admin.req("GET", "/api/book/%s/content/0" % txt_book["id"], csrf=False)
            j = jget(b)
            ok("回退：disabled 回到原文", "坏词" in (j.get("text") or ""), j.get("text"))

    finally:
        stop_all()

    # 零外联审计（进程内源码扫描）
    import subprocess as _sp
    r = _sp.run([sys.executable, os.path.join(REPO, "scripts", "audit_no_outbound.py")],
                capture_output=True, text=True, cwd=REPO)
    ok("audit_no_outbound 全绿", r.returncode == 0, (r.stdout[-400:] + r.stderr[-200:]))

    print("---- v52 回归: PASS=%d FAIL=%d ----" % (PASS, len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
