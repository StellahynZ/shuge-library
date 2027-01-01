#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归：本地 StarDict 词典（列表/精确/前缀/HTML清洗/压缩格式/无词典提示/原文未改/零外联）。"""
import os, sys, json, time, tempfile, subprocess, urllib.request, urllib.error, signal, shutil, gzip, struct, hashlib

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
PORT = 18897
TMP = tempfile.mkdtemp(prefix="shuge_dict_")
LIB = os.path.join(TMP, "lib"); DATA = os.path.join(TMP, "data")
PROC = None; FAIL = []

def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " :: %s" % (detail,)))
    if not cond: FAIL.append(name)

def write_stardict(d, base, name, entries, html_mode=False, compress=False):
    """entries: [(word, definition)]，按 idx 要求排序。"""
    os.makedirs(d, exist_ok=True)
    words = []
    blob = bytearray()
    for w, definition in sorted(entries, key=lambda x: x[0]):
        b = definition.encode("utf-8")
        off = len(blob)
        blob.extend(b)
        words.append(w.encode("utf-8") + b"\x00" + struct.pack(">II", off, len(b)))
    idx = b"".join(words)
    dict_bytes = bytes(blob)
    if compress:
        with gzip.open(os.path.join(d, base + ".idx.gz"), "wb") as f: f.write(idx)
        with gzip.open(os.path.join(d, base + ".dict.dz"), "wb") as f: f.write(dict_bytes)
    else:
        with open(os.path.join(d, base + ".idx"), "wb") as f: f.write(idx)
        with open(os.path.join(d, base + ".dict"), "wb") as f: f.write(dict_bytes)
    ifo = ("StarDict's dict ifo file\nversion=2.4.2\nbookname=%s\nwordcount=%d\nidxfilesize=%d\nsametypesequence=%s\ndescription=测试词典\\n本地离线\n"
           % (name, len(entries), len(idx), "h" if html_mode else "m"))
    with open(os.path.join(d, base + ".ifo"), "w", encoding="utf-8") as f: f.write(ifo)
    return idx, dict_bytes

try:
    os.makedirs(LIB); os.makedirs(DATA)
    with open(os.path.join(LIB, "词典测试书.txt"), "w", encoding="utf-8") as f: f.write("第一章\napple banana 测试。\n")
    cfg = {"library_dir": LIB, "port": PORT, "share_mode": False, "fulltext": False, "auto_backup_daily": False}
    with open(os.path.join(DATA, "config.json"), "w", encoding="utf-8") as f: json.dump(cfg, f, ensure_ascii=False)
    ddir = os.path.join(DATA, "dicts", "sample")
    write_stardict(ddir, "en_zh", "测试英汉词典", [
        ("apple", "苹果\n常见水果"),
        ("apple pie", "苹果派"),
        ("banana", "香蕉"),
    ])
    idx2, dict2 = write_stardict(os.path.join(DATA, "dicts", "dz"), "hello", "测试压缩词典", [
        ("hello", "<b>你好</b><br>问候语"),
        ("help", "帮助"),
    ], html_mode=True, compress=True)
    hashes_before = {}
    for root, _ds, fs in os.walk(os.path.join(DATA, "dicts")):
        for fn in fs:
            p = os.path.join(root, fn)
            hashes_before[p] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    log = open(os.path.join(TMP, "log.txt"), "w")
    PROC = subprocess.Popen([sys.executable, "server.py", "--port", str(PORT), "--library", LIB,
                             "--data-dir", DATA, "--config", os.path.join(DATA, "config.json"), "--no-browser"],
                            cwd=REPO, stdout=log, stderr=subprocess.STDOUT, preexec_fn=os.setsid)
    base = "http://127.0.0.1:%d" % PORT
    for _ in range(120):
        try:
            if urllib.request.urlopen(base + "/api/ping", timeout=2).status < 500: break
        except Exception: time.sleep(0.3)
    time.sleep(0.5)
    st = json.loads(urllib.request.urlopen(base + "/api/bootstrap", timeout=10).read().decode())
    csrf = st["auth"]["csrf"]
    def get(path):
        try: return urllib.request.urlopen(base + path, timeout=20).status, json.loads(urllib.request.urlopen(base + path, timeout=20).read().decode())
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read().decode())
    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body, ensure_ascii=False).encode(),
                                     headers={"Content-Type": "application/json", "X-CSRF-Token": csrf}, method="POST")
        try:
            r = urllib.request.urlopen(req, timeout=30); return r.status, json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode())
    code, r = get("/api/dict/list")
    ok("词典列表接口成功", code == 200 and r.get("count") == 2, (code, r))
    names = {x["name"] for x in r.get("dicts", [])}
    ok("识别两本词典（含 .idx.gz/.dict.dz）", names == {"测试英汉词典", "测试压缩词典"}, names)
    code, r = post("/api/dict/lookup", {"q": "apple"})
    ok("精确查词成功", code == 200 and r.get("ok") and r["results"], r)
    first = (r.get("results") or [{}])[0]
    ok("精确结果优先且释义正确", first.get("word") == "apple" and "苹果" in first.get("definition", "") and "常见水果" in first.get("definition", ""), first)
    ok("前缀词条补充命中 apple pie", any(x.get("word") == "apple pie" and "苹果派" in x.get("definition", "") for x in r.get("results", [])), r.get("results"))
    code, r = post("/api/dict/lookup", {"q": "apple,"})
    ok("查询自带收尾标点归一", code == 200 and r.get("results") and r["results"][0].get("word") == "apple", r)
    code, r = post("/api/dict/lookup", {"q": "hello"})
    ok("压缩 HTML 词典可查且标签已清洗", code == 200 and r.get("results") and "你好" in r["results"][0]["definition"] and "<b>" not in r["results"][0]["definition"] and "问候语" in r["results"][0]["definition"], r)
    code, r = post("/api/dict/lookup", {"q": "help"})
    ok("第二本词典词条可查", code == 200 and r.get("results") and any("帮助" in x["definition"] for x in r["results"]), r)
    code, r = post("/api/dict/lookup", {"q": "zzzz_none"})
    ok("未命中返回空列表而非报错", code == 200 and r.get("ok") and r.get("results") == [], r)
    code, r = post("/api/dict/lookup", {"q": ""})
    ok("空查询被拒绝", code == 400 and not r.get("ok"), (code, r))
    code, r = post("/api/dict/open_folder", {})
    ok("本机打开词典目录接口可用（不报错）", code == 200 and (r.get("ok") or r.get("dir")), (code, r))
    hashes_after = {}
    for root, _ds, fs in os.walk(os.path.join(DATA, "dicts")):
        for fn in fs:
            p = os.path.join(root, fn)
            hashes_after[p] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    ok("词典源文件未被修改", hashes_before == hashes_after, "")
    cache_files = []
    cdir = os.path.join(DATA, "cache", "dicts")
    if os.path.isdir(cdir): cache_files = [x for x in os.listdir(cdir) if x.endswith(".dict")]
    ok("压缩词典解压缓存可重建生成", len(cache_files) >= 1, cache_files)
    # 前端冒烟：词典按钮在划词工具条里，弹窗可显示词条且无页面报错
    ui_skip = False
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            try:
                br = pw.chromium.launch(headless=True)
            except Exception as le:
                if "Executable doesn't exist" in str(le) or "Please run the following command" in str(le):
                    print("SKIP 前端词典冒烟（当前环境未安装 Playwright 浏览器）")
                    ui_skip = True
                    raise SystemExit(0)
                raise
            pg = br.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(base, wait_until="domcontentloaded", timeout=20000)
            pg.wait_for_timeout(1200)
            has_box = pg.locator("#r-dictbox").count() == 1
            bar_has = "词典" in (pg.evaluate("typeof selbarHtml === 'function' ? selbarHtml() : ''") or "")
            pg.evaluate("openDictLookup('apple')")
            pg.wait_for_selector("#r-dictbox.on .db-word", timeout=8000)
            txt = pg.locator("#r-dict-body").inner_text()
            ok("前端划词工具条含词典入口", has_box and bar_has, (has_box, bar_has))
            ok("前端词典弹窗显示本地释义", "苹果" in txt and "测试英汉词典" in txt, txt[:120])
            ok("词典页面无 JS 报错", len(errs) == 0, errs[:3])
            pg.evaluate("closeDictLookup()")
            br.close()
    except SystemExit:
        pass
    except Exception as e:
        ok("前端词典冒烟运行", False, repr(e)[:300])
    # 空词典目录提示
    shutil.rmtree(os.path.join(DATA, "dicts"))
    code, r = post("/api/dict/lookup", {"q": "apple"})
    ok("无词典时给出中文指引与目录", code == 200 and r.get("ok") and r.get("results") == [] and "还没有本地词典" in (r.get("message") or "") and r.get("dir"), r)
finally:
    try:
        if PROC: os.killpg(os.getpgid(PROC.pid), signal.SIGTERM)
    except Exception: pass
    try: shutil.rmtree(TMP, ignore_errors=True)
    except Exception: pass
print("\n%d failed" % len(FAIL))
sys.exit(1 if FAIL else 0)
