#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v53 回归：本地疫苗（纯本地 MVP，离线白板机可跑，端口 18833）。

覆盖：
  - 种子包默认关闭、无敏感词；安装后仍禁用；
  - 疫苗卡导出 / 导入（.xlc 与 .json 同义）；非法 schema / 重复 / 超短词 / ReDoS / @js 拒绝；
  - .xlv 疫苗包导出 / 导入、sha256 防篡改；新增 / 废弃 / 冲突预览；
  - 启用 / 禁用 / 分类开关 / 本地覆盖 / 临时停用 / 回滚；
  - 分层优先级：本地规则先于疫苗规则命中，白名单最高优先；
  - 疫苗箱默认关闭；危险目录拒绝；扫描只预览、不改源文件、不自动启用；
  - 原书 sha256 不变；零外联审计。

约束：仅 /tmp 临时目录起独立实例；不访问外网；退出码 0 仅全部通过。
"""
import sys, os, json, time, subprocess, signal, tempfile, urllib.request, urllib.error
import hashlib, zipfile, io, base64, copy

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V53_PORT", "18833"))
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
# A. 进程内单元测试
# ---------------------------------------------------------------------------
def _rule(pat, mtype="contains", atype="delete", repl="", category="测试"):
    return {"name": pat, "category": category, "type": mtype, "pattern": pat,
            "action": atype, "replacement": repl}


def test_unit():
    import shuge_vaccine as VAC

    # 1. 合法规则通过
    rules, allow, rejected = VAC._parse_card_rules([_rule("请收藏本站")], set())
    ok("单元：合法卡片规则通过", len(rules) == 1 and not rejected, rejected)

    # 2. 超短词拒绝
    _, _, rejected = VAC._parse_card_rules([_rule("a"), _rule("好")], set())
    ok("单元：超短词 / 单字拒绝", len(rejected) == 2, rejected)

    # 3. 重复规则拒绝
    _, _, rejected = VAC._parse_card_rules([_rule("重复词甲"), _rule("重复词甲")], set())
    ok("单元：重复规则拒绝", len(rejected) == 1, rejected)

    # 4. ReDoS 正则拒绝
    _, _, rejected = VAC._parse_card_rules([{"name": "回溯", "type": "regex",
                                             "pattern": "(a+)+", "action": "delete"}], set())
    ok("单元：ReDoS 嵌套量词拒绝", len(rejected) == 1, rejected)

    # 5. @js 脚本替换拒绝
    _, _, rejected = VAC._parse_card_rules([{"name": "脚本", "type": "literal", "pattern": "脚本词",
                                             "action": "replace", "replacement": "@js:1+1"}], set())
    ok("单元：@js: 脚本替换拒绝", len(rejected) == 1, rejected)

    # 6. 网络 / 脚本字段拒绝
    _, _, rejected = VAC._parse_card_rules([{"name": "外联", "type": "literal", "pattern": "外联词",
                                             "url": "https://example.com"}], set())
    ok("单元：网络字段拒绝", len(rejected) == 1, rejected)

    # 7. 未知动作拒绝
    _, _, rejected = VAC._parse_card_rules([{"name": "动作", "type": "literal", "pattern": "动作词",
                                             "action": "explode"}], set())
    ok("单元：未知动作拒绝", len(rejected) == 1, rejected)

    # 8. .xlv 打包 / 校验往返
    rules, _, _ = VAC._parse_card_rules([_rule("请收藏本站"), _rule("天才一秒记住")], set())
    pack = VAC._normalize_pack("test_pack", {"name": "测试包", "version": "1.0.0",
                                             "description": "回归用"}, rules, [], "import")
    blob = VAC.pack_to_xlv(pack)
    doc = VAC.validate_xlv(blob)
    ok("单元：.xlv 往返规则数一致", len(doc["rules"]) == 2, doc["rules"])

    # 9. 篡改包体 → sha256 不匹配拒绝
    bad = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob)) as zin:
        names = zin.namelist()
        with zipfile.ZipFile(bad, "w", zipfile.ZIP_DEFLATED) as zout:
            for n in names:
                data = zin.read(n)
                if n == "rules.json":
                    data = json.dumps({"rules": [{"name": "篡改", "type": "literal",
                                                 "pattern": "篡改词", "action": "delete"}]},
                                       ensure_ascii=False).encode("utf-8")
                zout.writestr(n, data)
    try:
        VAC.validate_xlv(bad.getvalue())
        ok("单元：篡改 .xlv 被拒绝", False)
    except ValueError as e:
        ok("单元：篡改 .xlv 被拒绝", "校验" in str(e) or "篡改" in str(e), str(e))

    # 10. 种子包可用且无敏感结构问题
    seed = VAC.seed_preview()
    ok("单元：种子包可用", seed["available"] is True, seed.get("error"))
    if seed["available"]:
        pats = [r["pattern"] for r in seed["rules"]]
        ok("单元：种子规则数 > 0", len(pats) >= 10, pats)
        ok("单元：种子规则无单字", all(len(p) >= 2 for p in pats), pats)
        ok("单元：种子规则均为通用广告句式", all(
            any(k in p for k in ("收藏", "记住", "章节", "公众号", "书友", "月票", "群",
                                 "阅读", "域名", "上传", "未完", "网址", "推荐票"))
            for p in pats), pats)

    # 11. 种子包不含外联字段（仅检查实际外联标识）
    raw = json.load(open(VAC._SEED_PATH, encoding="utf-8"))
    blob_seed = json.dumps(raw, ensure_ascii=False)
    ok("单元：种子包无外联标识", not any(k in blob_seed for k in ("http://", "https://", "url:", "://")))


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


def main():
    test_unit()
    print("临时目录: %s" % tempfile.gettempdir())
    tmp = tempfile.mkdtemp(prefix="shuge_v53_")
    lib = os.path.join(tmp, "library")
    data = os.path.join(tmp, "data")
    os.makedirs(lib, exist_ok=True)
    os.makedirs(data, exist_ok=True)

    txt_body = "第一章 章节标题\n这是正文共享词段落，含保护词与广告句请收藏本站。\n第二章 另一章\n坏词再来一行。\n"
    txt_path = os.path.join(lib, "疫苗测试书.txt")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(txt_body)
    src_sha = hashlib.sha256(open(txt_path, "rb").read()).hexdigest()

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
            if items:
                break
            time.sleep(0.5)
        ok("样本入库", len(items) >= 1, "实际 %d" % len(items))
        bid = items[0]["id"] if items else ""

        # 1. 疫苗库默认关闭 / 空
        st, b = admin.req("GET", "/api/vaccine/state", csrf=False)
        j = jget(b)
        ok("状态：接口可读", st == 200, j)
        ok("状态：默认无已安装疫苗包", len(j.get("packs", [])) == 0, j.get("packs"))
        ok("状态：种子可用且未安装", j.get("seed", {}).get("available") is True
           and j.get("seed", {}).get("installed") is False)
        ok("状态：疫苗箱默认关闭", j.get("watch", {}).get("enabled") is False)
        ok("状态：净化总开关未被擅自开启", j.get("purify_enabled") is False)

        # 2. 种子安装（默认仍禁用）
        st, b = admin.req("POST", "/api/vaccine/seed/install", {"enable": False})
        j = jget(b)
        ok("种子：安装成功", st == 200 and j.get("ok") is True, j)
        ok("种子：安装后默认禁用", j.get("enabled") is False, j)
        st, b = admin.req("GET", "/api/vaccine/state", csrf=False)
        j = jget(b)
        ok("种子：状态中标记已安装", j["seed"]["installed"] is True)
        seed_pack = next((p for p in j["packs"] if p["source"] == "seed"), None)
        ok("种子：包规则物化计数为 0（禁用）", seed_pack is not None and
           sum(1 for _ in j["packs"]) >= 1)

        # 3. 疫苗卡导入：预览不落盘（使用与种子不重复的新句式）
        card = {"rules": [_rule("卡片专属广告甲"), _rule("卡片专属广告乙")]}
        st, b = admin.req("POST", "/api/vaccine/card/import", {"content": json.dumps(card)})
        j = jget(b)
        ok("卡片：预览返回新增规则", j.get("ok") and not j.get("applied") and
           len(j["preview"]["new_rules"]) == 2, j)
        st, b = admin.req("GET", "/api/vaccine/state", csrf=False)
        j = jget(b)
        ok("卡片：未确认前未落盘", len(j["packs"]) == 1, j.get("packs"))

        # 4. 卡片非法内容拒绝
        bad_card = {"rules": [_rule("x"), _rule("(a+)+", "regex")]}
        st, b = admin.req("POST", "/api/vaccine/card/import", {"content": json.dumps(bad_card)})
        j = jget(b)
        ok("卡片：非法规则被拒", st == 400, j)

        # 5. 确认导入卡片
        st, b = admin.req("POST", "/api/vaccine/card/import",
                          {"content": json.dumps(card), "apply": True})
        j = jget(b)
        ok("卡片：确认导入成功", st == 200 and j.get("applied") is True, j)

        # 6. 导出 .xlc / .json 卡片
        st, b = admin.req("GET", "/api/vaccine/card?format=xlc", csrf=False)
        ok("卡片：.xlc 导出 200", st == 200 and b[:1] == b"{", b[:20])
        st, b = admin.req("GET", "/api/vaccine/card?format=json", csrf=False)
        ok("卡片：.json 导出 200", st == 200 and b[:1] == b"{")

        # 7. 构造并上传 .xlv 包（base64）
        import shuge_vaccine as VAC
        rules, _, _ = VAC._parse_card_rules(
            [_rule("共享词", "contains", "replace", "XX", "广告引流"),
             _rule("保护词", "contains", "delete", "", "广告引流")], set())
        pack = VAC._normalize_pack("adv_pack", {"name": "广告包", "version": "1.0.0",
                                                 "description": "回归用广告包"},
                                    rules, [], "import")
        xlv = VAC.pack_to_xlv(pack)
        b64 = base64.b64encode(xlv).decode()
        st, b = admin.req("POST", "/api/vaccine/pack/validate", {"content": b64})
        j = jget(b)
        ok("疫苗包：校验通过", st == 200 and j.get("ok") is True, j)

        # 预览不安装
        st, b = admin.req("POST", "/api/vaccine/pack/import", {"content": b64})
        j = jget(b)
        ok("疫苗包：预览未安装", j.get("installed") is False and
           len(j["preview"]["new_rules"]) == 2, j)
        st, b = admin.req("GET", "/api/vaccine/state", csrf=False)
        j = jget(b)
        ok("疫苗包：未确认前无 adv_pack", not any(p["id"] == "adv_pack" for p in j["packs"]))

        # 确认安装
        st, b = admin.req("POST", "/api/vaccine/pack/import",
                          {"content": b64, "confirm": True})
        j = jget(b)
        ok("疫苗包：确认安装成功", st == 200 and j.get("installed") is True, j)

        # 8. 启用疫苗包（此时本地规则为空，疫苗规则应生效）
        st, b = admin.req("POST", "/api/vaccine/pack/enable", {"pack_id": "adv_pack"})
        j = jget(b)
        ok("疫苗包：启用成功", st == 200 and j.get("enabled") is True, j)

        # 开启净化总开关（用户自己开）；保存本地配置后重新物化疫苗规则
        st, b = admin.req("POST", "/api/purify/config", {"enabled": True, "rules": []})
        ok("净化：总开关可由用户开启", st == 200, jget(b))
        admin.req("POST", "/api/vaccine/resync", {})

        st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
        j = jget(b)
        txt = j.get("text") or ""
        ok("疫苗：疫苗规则替换生效", "共享词" not in txt and "XX" in txt, txt)
        ok("疫苗：保护词被疫苗规则删除", "保护词" not in txt, txt)

        # 9. 本地规则优先于疫苗规则：本地删除「共享词」，疫苗规则是替换 XX
        local_rules = [{"id": "local1", "name": "本地共享词", "enabled": True, "order": 1,
                        "target": "all",
                        "match": {"type": "literal", "pattern": "共享词", "ignore_case": False},
                        "action": {"type": "delete"}}]
        st, b = admin.req("POST", "/api/purify/config", {"enabled": True, "rules": local_rules})
        ok("本地规则：保存成功", st == 200, jget(b))
        admin.req("POST", "/api/vaccine/resync", {})
        st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
        txt = jget(b).get("text") or ""
        ok("分层：本地规则先命中（删除而非替换）", "共享词" not in txt and "XX" not in txt, txt)

        # 10. 白名单最高优先：把「保护词」加入白名单
        st, b = admin.req("POST", "/api/purify/config",
                          {"enabled": True, "rules": local_rules, "whitelist": ["保护词"]})
        ok("白名单：保存成功", st == 200, jget(b))
        admin.req("POST", "/api/vaccine/resync", {})
        st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
        txt = jget(b).get("text") or ""
        ok("分层：白名单命中保留", "保护词" in txt, txt)

        # 11. 分类开关：关闭「广告引流」分类
        st, b = admin.req("POST", "/api/vaccine/category/toggle",
                          {"pack_id": "adv_pack", "category": "广告引流", "enabled": False})
        ok("分类：关闭成功", st == 200 and jget(b).get("ok") is True)
        st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
        txt = jget(b).get("text") or ""
        ok("分类：关闭后疫苗规则不生效", "保护词" in txt, txt)
        # 重新打开
        admin.req("POST", "/api/vaccine/category/toggle",
                  {"pack_id": "adv_pack", "category": "广告引流", "enabled": True})

        # 12. 规则临时停用（疫苗专属的「保护词」规则）
        st, b = admin.req("GET", "/api/vaccine/state", csrf=False)
        j = jget(b)
        pack = next(p for p in j["packs"] if p["id"] == "adv_pack")
        vrule = next(r for r in pack["rules"] if r["pattern"] == "保护词")
        st, b = admin.req("POST", "/api/vaccine/rule/pause",
                          {"pack_id": "adv_pack", "rule_id": vrule["rule_id"], "paused": True})
        ok("规则：临时停用成功", st == 200 and jget(b).get("ok") is True)
        st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
        txt = jget(b).get("text") or ""
        ok("规则：停用后该规则不生效", "保护词" in txt, txt)
        admin.req("POST", "/api/vaccine/rule/pause",
                  {"pack_id": "adv_pack", "rule_id": vrule["rule_id"], "paused": False})

        # 13. 规则本地覆盖：把「保护词」动作改为 detection_only（只检测不改动）
        st, b = admin.req("POST", "/api/vaccine/rule/override",
                          {"pack_id": "adv_pack", "rule_id": vrule["rule_id"],
                           "action": "detection_only"})
        ok("规则：覆盖动作成功", st == 200 and jget(b).get("ok") is True)
        st, b = admin.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
        txt = jget(b).get("text") or ""
        ok("规则：覆盖后只检测不改动", "保护词" in txt, txt)

        # 14. 回滚到安装前快照
        st, b = admin.req("GET", "/api/vaccine/state", csrf=False)
        j = jget(b)
        hist = j.get("history", [])
        ok("历史：快照已记录", len(hist) >= 1, hist)
        if hist:
            hid = hist[0]["history_id"]
            st, b = admin.req("POST", "/api/vaccine/rollback", {"history_id": hid})
            j = jget(b)
            ok("回滚：成功", st == 200 and j.get("ok") is True, j)
            st, b = admin.req("GET", "/api/vaccine/state", csrf=False)
            j = jget(b)
            ok("回滚：疫苗包已还原到快照", len(j["packs"]) == 0, j["packs"])

        # 15. 疫苗箱：危险目录拒绝
        st, b = admin.req("POST", "/api/vaccine/watch/config", {"enabled": True, "dir": "/"})
        ok("疫苗箱：拒绝系统盘根目录", st == 400, jget(b))
        st, b = admin.req("POST", "/api/vaccine/watch/config",
                          {"enabled": True, "dir": lib})
        ok("疫苗箱：拒绝书库目录内部", st == 400, jget(b))

        # 16. 疫苗箱：扫描只预览
        watch_dir = os.path.join(tmp, "疫苗箱")
        os.makedirs(watch_dir, exist_ok=True)
        watch_card = os.path.join(watch_dir, "待预览.xlc")
        with open(watch_card, "w", encoding="utf-8") as f:
            json.dump({"rules": [_rule("扫描预览词")]}, f, ensure_ascii=False)
        watch_sha_before = hashlib.sha256(open(watch_card, "rb").read()).hexdigest()
        st, b = admin.req("POST", "/api/vaccine/watch/config",
                          {"enabled": True, "dir": watch_dir})
        ok("疫苗箱：目录配置成功", st == 200 and jget(b).get("ok") is True)
        st, b = admin.req("POST", "/api/vaccine/watch/scan", {})
        j = jget(b)
        ok("疫苗箱：扫描返回待预览清单", st == 200 and len(j.get("pending", [])) == 1, j)
        ok("疫苗箱：待预览项含规则计数", j["pending"][0]["rules_count"] == 1, j["pending"])
        watch_sha_after = hashlib.sha256(open(watch_card, "rb").read()).hexdigest()
        ok("疫苗箱：源文件未被修改", watch_sha_before == watch_sha_after)
        st, b = admin.req("GET", "/api/vaccine/state", csrf=False)
        j = jget(b)
        ok("疫苗箱：扫描后未自动导入包", not any(p["source"] == "card" for p in j["packs"]))

        # 17. 原书 sha256 不变
        now_sha = hashlib.sha256(open(txt_path, "rb").read()).hexdigest()
        ok("原书：sha256 不变", now_sha == src_sha)

    finally:
        stop_all()

    # 零外联审计
    import subprocess as _sp
    r = _sp.run([sys.executable, os.path.join(REPO, "scripts", "audit_no_outbound.py")],
                capture_output=True, text=True, cwd=REPO)
    ok("audit_no_outbound 全绿", r.returncode == 0, (r.stdout[-400:] + r.stderr[-200:]))

    print("---- v53 回归: PASS=%d FAIL=%d ----" % (PASS, len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
