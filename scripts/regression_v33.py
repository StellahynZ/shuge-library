#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v2.5.3 回归（独立临时库 + 独立端口，不改实现代码、不 commit）。

用法:
    python3 scripts/regression_v33.py [http://127.0.0.1:18805]

覆盖（对应本轮 R3 根修 + 短期功能）:
  A. 红队 R3 四条 P2:
     A1 协议相对/编码/空白/大小写变体 resolver 拦截，输出不含外部 URL/协议相对
     A2 进度缺 last_read/ts：已有进度且位置更旧/更低 → 409 SH-PROG-004；新书可接受
     A3 缺 fingerprint：本机已有进度/批注/书签 → 保守拒绝 SH-BOOK-009；不符 SH-BOOK-006
     A4 规则包正则 ReDoS 预检：(a+)+$ 拒绝 SH-RULE-001；正常章节正则通过
  B. 冷启动并发：20 线程×10 批注全部落库、无错误响应、行数精确
  C. 短期功能后端:
     C1 TXT 编码手动覆盖（enc 白名单 / 已保存值回退 / 非法 400 SH-VALIDATION）
     C2 本书独立排版持久化（白名单/类型校验/未知忽略/删除/按 uid 隔离）
     C3 备份失败可见 + 恢复前自动快照 + 失败回滚（损坏备份拒绝、快照存在、故障注入回滚一致）
  D. EPUB 安全内链：#anchor / 包内相对链接保留 data-epub-href；外链/javascript/data 丢弃；
     resolve-link 契约 anchor/external/missing；安全 id 保留
  E. 错误码单源登记校验
退出码: 全部通过 0；任一失败 1。
"""
import sys, os, re, json, time, glob, shutil, zipfile, sqlite3, subprocess, io
import urllib.request, urllib.error, urllib.parse, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = 18833
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:%d" % PORT).rstrip("/")
FAULT_PORT = 18873

PASS = 0
FAIL = []
EVIDENCE = []


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        EVIDENCE.append((name, str(detail)))
        print("FAIL %s :: %s" % (name, detail))


TMP = tempfile.mkdtemp(prefix="shuge_v33_")
LIB = os.path.join(TMP, "library")
DATA = os.path.join(TMP, "data")
CFG = os.path.join(TMP, "config.json")
os.makedirs(LIB, exist_ok=True)
os.makedirs(DATA, exist_ok=True)

# 种子 1：UTF-8 中文 TXT（进度/批注/排版用）
with open(os.path.join(LIB, "种子·归途.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join([
        "第一章 启程", "风从北面的旷野吹过来，带着雪后泥土与枯草混合的气味。",
        "他把帆布包往肩上提了提，顺着河沿往下走，脚步比平日慢了许多。",
        "第二章 旧信", "桌上摊着一封拆开的旧信，信纸边缘被反复摩挲得起了毛。",
        "第三章 归程", "长途汽车在盘山公路上绕了一圈又一圈，窗外的山脊连绵不绝。",
    ]) + "\n")

# 种子 2：GB18030 编码 TXT（编码覆盖用）
_gbk_text = "第一章 山城\n江水在夜色里慢慢流，吊脚楼的灯一盏一盏亮起来。\n第二章 渡口\n他背着竹篓站在岸边，等最后一班过江的船。\n"
with open(os.path.join(LIB, "种子·山城_gbk.txt"), "wb") as f:
    f.write(_gbk_text.encode("gb18030"))

# 种子 3：最小双章 EPUB（内链契约用）
def _epub_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        opf = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
               '<metadata><title>内链测试</title><creator>t</creator></metadata>'
               '<manifest><item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/>'
               '<item id="c2" href="ch2.xhtml" media-type="application/xhtml+xml"/>'
               '<item id="c3" href="notes.xhtml" media-type="application/xhtml+xml"/></manifest>'
               '<spine><itemref idref="c1"/><itemref idref="c2"/><itemref idref="c3" linear="no"/></spine></package>')
        z.writestr("OEBPS/content.opf", opf)
        ch1 = ('<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body>'
               '<p id="note1">本章注记一。</p>'
               '<p>跳转 <a href="#note1">本章锚点</a>，'
               '跨章 <a href="ch2.xhtml#note2">下一章</a>，'
               '辅助注释 <a href="notes.xhtml#note-aux">注释页</a>，'
               '外链 <a href="https://evil.example/x">evil</a>，'
               '脚本 <a href="javascript:alert(1)">js</a>，'
               'data <a href="data:text/html,<script>alert(1)</script>">d</a>。</p></body></html>')
        ch2 = ('<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body>'
               '<p id="note2">第二章注记二。</p><p><a href="ch1.xhtml">回第一章</a></p></body></html>')
        ch3 = ('<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body>'
               '<p id="note-aux" epub:type="footnote" xmlns:epub="http://www.idpf.org/2007/ops">辅助注释正文。</p>'
               '</body></html>')
        z.writestr("OEBPS/ch1.xhtml", ch1)
        z.writestr("OEBPS/ch2.xhtml", ch2)
        z.writestr("OEBPS/notes.xhtml", ch3)
    return buf.getvalue()

with open(os.path.join(LIB, "种子·内链.epub"), "wb") as f:
    f.write(_epub_bytes())

with open(CFG, "w", encoding="utf-8") as f:
    json.dump({"library_dir": LIB, "port": PORT, "share_mode": False,
               "fulltext": True, "auto_backup_daily": False}, f, ensure_ascii=False)

proc = None
FAULT_PROC = None
CSRF = ""


def _wait_ready(base, timeout=20.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            r = urllib.request.urlopen(base + "/api/ping", timeout=3)
            if r.status < 500:
                return True
        except urllib.error.HTTPError:
            return True
        except Exception:
            time.sleep(0.4)
    return False


def req(method, path, body=None, raw=None, ctype="application/json", headers=None, base=BASE):
    h = {"Accept": "*/*"}
    if ctype:
        h["Content-Type"] = ctype
    h["Origin"] = base
    h["X-CSRF-Token"] = CSRF
    if headers:
        h.update(headers)
    data = raw if raw is not None else (json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None)
    r = urllib.request.Request(base + path, data=data, headers=h, method=method)
    try:
        resp = urllib.request.urlopen(r, timeout=20)
        return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)
    except Exception as e:
        return -1, ("%r" % e).encode("utf-8"), {}


def jget(st, body):
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except Exception:
        return {}


def find_book(ext=None, name_contains=None, timeout=15):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st, body, _ = req("GET", "/api/books?limit=500")
        items = jget(st, body).get("items", [])
        t = next((x for x in items
                  if (ext is None or x.get("ext") == ext)
                  and (name_contains is None or name_contains in (x.get("name") or ""))), None)
        if t:
            return t["id"]
        time.sleep(0.6)
    return None


# ---------------------------------------------------------------------------
# A1. resolver 纯函数边界
# ---------------------------------------------------------------------------
def pure_resolver():
    import server as S
    blocked = [
        "//evil.example/a.jpg", "/\\evil/b.jpg", "http://evil/c", "HTTPS://evil/d",
        "  https://evil/f", "data:text/html,<script>alert(1)</script>",
        "data:image/svg+xml,<svg><script>alert(1)</script></svg>", "javascript:alert(1)",
        "file:///etc/passwd", "//%65vil/x", "%2F%2Fevil/y", "HtTp:/\\evil/z",
        "mailto:a@b.com", "chrome-extension://evil/x",
    ]
    ok("A1 外部/协议相对变体全部拦截", all(S._is_blocked_resource(h) for h in blocked),
       [h for h in blocked if not S._is_blocked_resource(h)])
    internal = ["/OEBPS/ch1.xhtml", "#fn1", "chapter2.xhtml", "img/cover.png", ""]
    ok("A1 包内相对/锚点不被误拦", not any(S._is_blocked_resource(h) for h in internal[:-1]))


# ---------------------------------------------------------------------------
# A2/A3. 离线进度与指纹语义
# ---------------------------------------------------------------------------
def sync_import(bid, fp=None, **kw):
    body = {"shuge_offline_sync": 1, "book_id": bid, "chapter": kw.get("chapter", 1),
            "pct": kw.get("pct", 10.0), "bookmarks": kw.get("bookmarks", [])}
    if fp is not None:
        body["fingerprint"] = fp
    if "last_read" in kw:
        body["last_read"] = kw["last_read"]
    return req("POST", "/api/offline/sync/import", body)


def run_progress_and_fp(txt_bid, gbk_bid, real_fp):
    # 基线进度
    st, _, _ = req("POST", "/api/book/%s/progress" % txt_bid, {"chapter": 5, "pct": 60.0})
    ok("A2 基线进度写入", st == 200, st)

    # 缺时间戳 + 位置更旧/更低 → 拒绝 SH-PROG-004（带匹配指纹，单独验证时间戳语义）
    st, body, _ = sync_import(txt_bid, fp=real_fp, chapter=1, pct=10.0)
    d = jget(st, body)
    ok("A2 缺时间戳更旧进度 409 SH-PROG-004", st == 409 and d.get("code") == "SH-PROG-004", (st, d.get("code")))
    ok("A2 冲突响应带 current", "current" in d, list(d.keys()))

    # 缺时间戳 + 位置不回退 → 接受
    st, body, _ = sync_import(txt_bid, fp=real_fp, chapter=6, pct=70.0)
    ok("A2 缺时间戳不回退可接受", st == 200, (st, body[:120]))

    # 新书无现有进度：缺时间戳可接受（不带指纹）
    st, body, _ = sync_import(gbk_bid, chapter=1, pct=20.0)
    ok("A2 新书缺时间戳可接受", st == 200, (st, body[:120]))

    # 指纹不符 → SH-BOOK-006
    st, body, _ = sync_import(txt_bid, fp="00000000000000000000000000000000")
    d = jget(st, body)
    ok("A3 指纹不符 SH-BOOK-006", st == 409 and d.get("code") == "SH-BOOK-006", (st, d.get("code")))

    # 缺指纹 + 本机已有进度/批注 → 保守拒绝 SH-BOOK-009
    st, body, _ = sync_import(txt_bid, fp="")
    d = jget(st, body)
    ok("A3 缺指纹已有记录 SH-BOOK-009", st == 409 and d.get("code") == "SH-BOOK-009", (st, d.get("code")))


# ---------------------------------------------------------------------------
# A4. 规则包 ReDoS 预检
# ---------------------------------------------------------------------------
def run_rule_pack():
    bad = {"name": "bad", "txt_rules": [{"name": "r", "regex": "(a+)+$"}]}
    st, body, _ = req("POST", "/api/rules/import", bad)
    d = jget(st, body)
    ok("A4 嵌套量词 ReDoS 拒绝 SH-RULE-001", st == 400 and d.get("code") == "SH-RULE-001", (st, d.get("code")))

    bad2 = {"name": "bad2", "txt_rules": [{"name": "r", "regex": "(.*)+"}]}
    st, body, _ = req("POST", "/api/rules/import", bad2)
    d = jget(st, body)
    ok("A4 (.*)+ 回溯风险拒绝", st == 400 and d.get("code") == "SH-RULE-001", (st, d.get("code")))

    good = {"name": "good", "txt_rules": [{"name": "章", "regex": "^第[0-9]+章"}]}
    st, body, _ = req("POST", "/api/rules/import", good)
    ok("A4 正常章节正则通过", st == 200, (st, body[:120]))

    # 单书分章规则端点同样预检
    # 先拿一本 txt
    bid = find_book(ext="txt")
    if bid:
        st, body, _ = req("POST", "/api/book/%s/txt_rule" % bid, {"regex": "(x+x+)+y"})
        d = jget(st, body)
        ok("A4 单书规则 ReDoS 拒绝 SH-RULE-001", st == 400 and d.get("code") == "SH-RULE-001", (st, d.get("code")))


# ---------------------------------------------------------------------------
# B. 冷启动并发批注
# ---------------------------------------------------------------------------
def run_concurrency(bid):
    import threading
    errors = []
    barrier = threading.Barrier(20)

    def worker(t):
        barrier.wait()
        for i in range(10):
            st, body, _ = req("POST", "/api/annotations",
                              {"book_id": bid, "chapter": 1, "pct": 5.0,
                               "quote": "并发批注 %d-%d" % (t, i), "note": "n", "color": "yellow"})
            if st != 200:
                errors.append((t, i, st, body[:120]))

    ths = [threading.Thread(target=worker, args=(t,)) for t in range(20)]
    for t in ths:
        t.start()
    for t in ths:
        t.join(timeout=60)
    ok("B 20×10 批注无错误响应", not errors, errors[:3])
    # 直接读临时库核对行数
    dbp = os.path.join(DATA, "library.db")
    con = sqlite3.connect(dbp)
    n = con.execute("SELECT COUNT(*) FROM annotations WHERE book_id=?", (bid,)).fetchone()[0]
    con.close()
    ok("B 批注行数精确（200）", n == 200, "n=%d" % n)


# ---------------------------------------------------------------------------
# C1. TXT 编码覆盖
# ---------------------------------------------------------------------------
def run_encoding(gbk_bid):
    # 非法编码 → 400 SH-VALIDATION-003
    st, body, _ = req("GET", "/api/book/%s/content/0?enc=utf-9" % gbk_bid)
    d = jget(st, body)
    ok("C1 非法编码 400 SH-VALIDATION-003", st == 400 and d.get("code") == "SH-VALIDATION-003", (st, d.get("code")))

    # 保存本书编码
    st, body, _ = req("POST", "/api/book/%s/encoding" % gbk_bid, {"enc": "gb18030"})
    d = jget(st, body)
    ok("C1 保存编码 gb18030", st == 200 and d.get("encoding") == "gb18030", (st, body[:120]))

    st, body, _ = req("GET", "/api/book/%s/encoding" % gbk_bid)
    d = jget(st, body)
    ok("C1 读取已保存编码", st == 200 and d.get("encoding") == "gb18030", d)

    # 按 gb18030 解码应得到正确中文（不含典型乱码替换符）
    st, body, _ = req("GET", "/api/book/%s/content/0?enc=gb18030" % gbk_bid)
    d = jget(st, body)
    txt = d.get("text", "")
    ok("C1 gb18030 解码出中文", st == 200 and "江" in txt and "吊脚楼" in txt, txt[:60])

    # 未显式 enc 时回退到已保存值（gb18030）
    st, body, _ = req("GET", "/api/book/%s/content/0" % gbk_bid)
    d = jget(st, body)
    ok("C1 未显式编码回退已保存值", st == 200 and "江" in d.get("text", ""), d.get("text", "")[:60])

    # 纯函数：UTF-8 / GBK 往返
    import server as S
    raw = "第二章 渡口".encode("gb18030")
    text, enc = S.decode_text_ex(raw, "gb18030")
    ok("C1 decode_text_ex gb18030 往返", "渡口" in text, text)
    try:
        S.normalize_encoding("utf-9")
        ok("C1 normalize_encoding 非法抛错", False)
    except ValueError:
        ok("C1 normalize_encoding 非法抛错", True)


# ---------------------------------------------------------------------------
# C2. 本书独立排版
# ---------------------------------------------------------------------------
def run_layout(bid):
    st, body, _ = req("GET", "/api/book/%s/layout" % bid)
    d = jget(st, body)
    ok("C2 默认排版为 null", st == 200 and d.get("layout") is None, d)

    st, body, _ = req("POST", "/api/book/%s/layout" % bid,
                      {"layout": {"fs": 22, "lh": 1.8, "ff": "kai", "unknown": 1}})
    d = jget(st, body)
    ok("C2 合法排版持久化", st == 200 and d.get("layout", {}).get("fs") == 22
       and "unknown" not in d.get("layout", {}), (st, body[:160]))

    st, body, _ = req("GET", "/api/book/%s/layout" % bid)
    d = jget(st, body)
    ok("C2 回读排版且未知字段忽略", d.get("layout", {}).get("fs") == 22 and "unknown" not in d.get("layout", {}), d)

    st, body, _ = req("POST", "/api/book/%s/layout" % bid, {"layout": {"fs": "big"}})
    d = jget(st, body)
    ok("C2 非法类型 400 SH-VALIDATION-003", st == 400 and d.get("code") == "SH-VALIDATION-003", (st, d.get("code")))

    st, body, _ = req("POST", "/api/book/%s/layout" % bid, {"layout": {"ff": "comic"}})
    d = jget(st, body)
    ok("C2 非法枚举 400 SH-VALIDATION-003", st == 400 and d.get("code") == "SH-VALIDATION-003", (st, d.get("code")))

    st, body, _ = req("DELETE", "/api/book/%s/layout" % bid)
    d = jget(st, body)
    ok("C2 删除排版返回 null", st == 200 and d.get("layout") is None, d)

    # 白名单纯函数：非法值拒绝、合法值夹紧
    import server as S
    clean, err = S.clean_book_layout({"fs": 20, "ff": "serif"})
    ok("C2 clean_book_layout 合法通过", err is None and clean["fs"] == 20, clean)
    clean, err = S.clean_book_layout({"fs": 999})
    ok("C2 clean_book_layout 越界拒绝", err is not None, err)


# ---------------------------------------------------------------------------
# C3. 备份 / 快照 / 回滚
# ---------------------------------------------------------------------------
def run_backup(bid):
    st, body, _ = req("POST", "/api/backup/create", {})
    d = jget(st, body)
    ok("C3 创建完整备份", st == 200 and d.get("name"), (st, body[:120]))
    bak = d.get("name")

    if bak:
        st, body, _ = req("POST", "/api/backup/validate", {"name": bak})
        d = jget(st, body)
        ok("C3 备份校验通过", st == 200 and d.get("ok"), d.get("error"))

        # 恢复前自动快照：恢复成功后 full 目录应存在 pre-restore- 快照
        st, body, _ = req("POST", "/api/backup/restore", {"name": bak})
        d = jget(st, body)
        ok("C3 正常恢复成功", st == 200 and d.get("ok"), (st, body[:120]))
        ok("C3 恢复返回快照名", bool(d.get("snapshot", "").startswith("pre-restore-")), d.get("snapshot"))

        st, body, _ = req("GET", "/api/backups")
        d = jget(st, body)
        snaps = [x["name"] for x in d.get("full", []) if x["name"].startswith("pre-restore-")]
        ok("C3 恢复前快照落盘", len(snaps) >= 1, snaps)

    # 损坏备份拒绝 + 原库不变
    before = sqlite3.connect(os.path.join(DATA, "library.db"))
    ann_before = before.execute("SELECT COUNT(*) FROM annotations WHERE book_id=?", (bid,)).fetchone()[0]
    before.close()
    st, body, _ = req("POST", "/api/backup/restore", {"name": "not-exist.zip"})
    ok("C3 不存在备份 404", st == 404, st)

    # 纯函数：损坏 zip 校验失败
    import server as S
    bad = os.path.join(TMP, "bad.zip")
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("data/library.db", b"not a sqlite db")
    res = S.validate_full_backup(bad)
    ok("C3 损坏备份校验拒绝", res.get("ok") is False, res.get("integrity"))

    after = sqlite3.connect(os.path.join(DATA, "library.db"))
    ann_after = after.execute("SELECT COUNT(*) FROM annotations WHERE book_id=?", (bid,)).fetchone()[0]
    after.close()
    ok("C3 损坏备份拒绝后主库批注不变", ann_before == ann_after, (ann_before, ann_after))


def run_fault_rollback():
    """第二临时实例：SHUGE_FAULT_RESTORE_FAIL=1 模拟恢复中途失败，验证自动回滚、数据一致。"""
    fdata = os.path.join(TMP, "fault_data")
    flib = os.path.join(TMP, "fault_lib")
    os.makedirs(fdata, exist_ok=True)
    os.makedirs(flib, exist_ok=True)
    with open(os.path.join(flib, "回滚测试.txt"), "w", encoding="utf-8") as f:
        f.write("第一章 山雨\n乌云压在镇子上头，风把檐下的灯笼吹得直晃。\n")
    fcfg = os.path.join(TMP, "fault_config.json")
    with open(fcfg, "w", encoding="utf-8") as f:
        json.dump({"library_dir": flib, "port": FAULT_PORT, "share_mode": False,
                    "fulltext": False, "auto_backup_daily": False}, f, ensure_ascii=False)
    env = dict(os.environ, SHUGE_FAULT_RESTORE_FAIL="1")
    global FAULT_PROC
    FAULT_PROC = subprocess.Popen(
        [sys.executable, "server.py", "--port", str(FAULT_PORT), "--library", flib,
         "--data-dir", fdata, "--config", fcfg, "--host", "127.0.0.1", "--no-browser"],
        cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    try:
        if not _wait_ready("http://127.0.0.1:%d" % FAULT_PORT):
            ok("C3 故障实例启动", False)
            return
        fst, fbody, _ = urllib.request.urlopen("http://127.0.0.1:%d/api/bootstrap" % FAULT_PORT, timeout=5).read(), None, None
        fcsrf = (json.loads(fst.decode("utf-8")).get("auth") or {}).get("csrf", "")

        def freq(method, path, body=None):
            h = {"Content-Type": "application/json", "Origin": "http://127.0.0.1:%d" % FAULT_PORT,
                 "X-CSRF-Token": fcsrf}
            data = json.dumps(body).encode() if body is not None else None
            r = urllib.request.Request("http://127.0.0.1:%d%s" % (FAULT_PORT, path), data=data, headers=h, method=method)
            try:
                rp = urllib.request.urlopen(r, timeout=15)
                return rp.status, rp.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()

        # 等书入库
        fid = None
        t0 = time.time()
        while time.time() - t0 < 15:
            st, b = freq("GET", "/api/books?limit=500")
            items = jget(st, b).get("items", [])
            if items:
                fid = items[0]["id"]
                break
            time.sleep(0.6)
        ok("C3 故障实例种子书入库", bool(fid), fid)
        if not fid:
            return

        # 写一条进度/批注作为回滚后应仍在的数据
        freq("POST", "/api/book/%s/progress" % fid, {"chapter": 1, "pct": 30.0})
        freq("POST", "/api/annotations", {"book_id": fid, "chapter": 1, "pct": 5.0, "quote": "回滚前批注"})

        st, b = freq("POST", "/api/backup/create", {})
        d = jget(st, b)
        ok("C3 故障实例先建备份", st == 200 and d.get("name"), (st, b[:100]))
        bak = d.get("name")
        if not bak:
            return

        st, b = freq("POST", "/api/backup/restore", {"name": bak})
        d = jget(st, b)
        ok("C3 注入失败返回 SH-BACKUP-002", st == 500 and d.get("code") == "SH-BACKUP-002", (st, d.get("code")))
        ok("C3 失败响应带快照名", bool(d.get("snapshot", "").startswith("pre-restore-")), d.get("snapshot"))

        # 回滚后数据一致：书仍在、批注仍在
        st, b = freq("GET", "/api/books?limit=500")
        items = jget(st, b).get("items", [])
        ok("C3 回滚后书籍仍在", any(x["id"] == fid for x in items), [x["id"] for x in items])
        con = sqlite3.connect(os.path.join(fdata, "library.db"))
        n = con.execute("SELECT COUNT(*) FROM annotations WHERE book_id=?", (fid,)).fetchone()[0]
        con.close()
        ok("C3 回滚后批注未丢", n == 1, "n=%d" % n)
    finally:
        if FAULT_PROC and FAULT_PROC.poll() is None:
            try:
                FAULT_PROC.terminate(); FAULT_PROC.wait(timeout=5)
            except Exception:
                FAULT_PROC.kill()


# ---------------------------------------------------------------------------
# D. EPUB 安全内链
# ---------------------------------------------------------------------------
def run_epub_links(epub_bid):
    st, body, _ = req("GET", "/api/book/%s/content/0" % epub_bid)
    d = jget(st, body)
    html = d.get("html", "")
    ok("D 外链不出现在 HTML", "evil.example" not in html and "javascript:" not in html
       and "data:text/html" not in html, html[:200])
    ok("D #anchor 保留 data-epub-href", 'data-epub-href="#note1"' in html, html[:200])
    ok("D 包内相对链接保留 data-epub-href", 'data-epub-href="ch2.xhtml#note2"' in html, html[:200])
    st, body, _ = req("GET", "/api/book/%s/content/1" % epub_bid)
    html2 = jget(st, body).get("html", "")
    ok("D 第二章回链保留", 'data-epub-href="ch1.xhtml"' in html2, html2[:200])
    ok("D 安全 id 保留", 'id="note1"' in html, html[:200])

    # resolve-link 契约
    st, body, _ = req("GET", "/api/book/%s/resolve-link?from=0&href=%s" %
                      (epub_bid, urllib.parse.quote("#note1")))
    d = jget(st, body)
    ok("D resolve 同章锚点", d.get("kind") == "anchor" and d.get("index") == 0 and d.get("anchor") == "note1", d)

    st, body, _ = req("GET", "/api/book/%s/resolve-link?from=0&href=%s" %
                      (epub_bid, urllib.parse.quote("ch2.xhtml#note2")))
    d = jget(st, body)
    ok("D resolve 跨章到 index=1", d.get("kind") == "anchor" and d.get("index") == 1
       and d.get("anchor") == "note2", d)

    st, body, _ = req("GET", "/api/book/%s/resolve-link?from=0&href=%s" %
                      (epub_bid, urllib.parse.quote("notes.xhtml#note-aux")))
    d = jget(st, body)
    ok("D resolve 非线性辅助注释返回 aux",
       d.get("kind") == "aux" and d.get("path") == "OEBPS/notes.xhtml"
       and d.get("anchor") == "note-aux", d)

    st, body, _ = req("GET", "/api/book/%s/aux?p=OEBPS/notes.xhtml" % epub_bid)
    d = jget(st, body)
    ok("D 辅助注释页可通过 aux 接口读取并带根容器",
       st == 200 and 'id="note-aux"' in d.get("html", "")
       and "辅助注释正文" in d.get("html", "") and "shuge-epub-body" in d.get("html", ""), d)
    st, body, _ = req("GET", "/api/book/%s/aux?p=OEBPS/ch1.xhtml" % epub_bid)
    ok("D aux 接口拒绝非辅助 spine 文档", st == 404, (st, body[:120]))

    st, body, _ = req("GET", "/api/book/%s/resolve-link?from=0&href=%s" %
                      (epub_bid, urllib.parse.quote("https://evil.example/x")))
    d = jget(st, body)
    ok("D resolve 外链 external blocked", d.get("kind") == "external" and d.get("blocked") is True, d)

    st, body, _ = req("GET", "/api/book/%s/resolve-link?from=0&href=%s" %
                      (epub_bid, urllib.parse.quote("nope.xhtml#x")))
    d = jget(st, body)
    ok("D resolve 缺页 missing", d.get("kind") == "missing", d)


# ---------------------------------------------------------------------------
# F. DRM / 加密 EPUB·PDF 识别
# ---------------------------------------------------------------------------
def run_drm():
    import zipfile as _zf
    import server as S

    # 普通 EPUB：可打开
    plain = io.BytesIO()
    with _zf.ZipFile(plain, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf"></package>')
    plain_path = os.path.join(TMP, "plain.epub")
    with open(plain_path, "wb") as f:
        f.write(plain.getvalue())
    try:
        eb = S.EpubBook(plain_path); eb.close()
        ok("F 普通 EPUB 不被误判 DRM", True)
    except Exception as e:
        ok("F 普通 EPUB 不被误判 DRM", False, repr(e))

    # 字体混淆（IDPF/Adobe 标准算法）：应正常打开，并在 asset() 中还原字体字节
    import hashlib
    ident = "urn:uuid:11111111-2222-3333-4444-555555555555"
    orig_font = b"FONT" + bytes(range(256)) * 12

    def _mangle(data, key, n):
        b = bytearray(data)
        for i in range(min(n, len(b))):
            b[i] ^= key[i % len(key)]
        return bytes(b)

    def _font_epub(name, algo, enc_data, key):
        buf = io.BytesIO()
        with _zf.ZipFile(buf, "w") as z:
            z.writestr("mimetype", "application/epub+zip")
            z.writestr("META-INF/container.xml",
                       '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                       '<rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
            z.writestr("META-INF/encryption.xml",
                       '<?xml version="1.0"?><encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
                       'xmlns:enc="http://www.w3.org/2001/04/xmlenc#"><enc:EncryptedData>'
                       '<enc:EncryptionMethod Algorithm="%s"/>'
                       '<enc:CipherData><enc:CipherReference URI="OEBPS/fonts/book.ttf"/></enc:CipherData>'
                       '</enc:EncryptedData></encryption>' % algo)
            z.writestr("OEBPS/content.opf",
                       '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" unique-identifier="bid">'
                       '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                       '<dc:identifier id="bid">%s</dc:identifier><dc:title>字体混淆</dc:title></metadata>'
                       '<manifest><item id="f" href="fonts/book.ttf" media-type="font/ttf"/></manifest><spine/></package>' % ident)
            z.writestr("OEBPS/fonts/book.ttf", _mangle(orig_font, key, enc_data))
        path = os.path.join(TMP, name)
        open(path, "wb").write(buf.getvalue())
        return path

    idpf_key = hashlib.sha1(ident.encode("utf-8")).digest()
    adobe_key = bytes.fromhex("11111111222233334444555555555555")
    for fname, algo, nbytes, key, kind in (
            ("font_idpf.epub", "http://www.idpf.org/2008/embedding", 1040, idpf_key, "idpf"),
            ("font_adobe.epub", "http://ns.adobe.com/pdf/enc#RC", 1024, adobe_key, "adobe")):
        fpath = _font_epub(fname, algo, nbytes, key)
        try:
            eb = S.EpubBook(fpath)
            data, mt = eb.asset("OEBPS/fonts/book.ttf")
            ok("F 字体混淆 %s 不误判 DRM 且还原字体" % kind,
               data == orig_font and mt == "font/ttf" and eb.identifier == ident
               and eb.obfuscated.get("oebps/fonts/book.ttf") == kind,
               (data[:8] if data else None, eb.obfuscated))
            eb.close()
        except Exception as e:
            ok("F 字体混淆 %s 不误判 DRM 且还原字体" % kind, False, repr(e))

    # 真正的内容加密（AES）仍必须抛 DRMError
    drm = io.BytesIO()
    with _zf.ZipFile(drm, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        z.writestr("META-INF/encryption.xml",
                   '<?xml version="1.0"?><encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
                   'xmlns:enc="http://www.w3.org/2001/04/xmlenc#"><enc:EncryptedData>'
                   '<enc:EncryptionMethod Algorithm="http://www.w3.org/2001/04/xmlenc#aes256-cbc"/>'
                   '<enc:CipherData><enc:CipherReference URI="OEBPS/ch1.xhtml"/></enc:CipherData>'
                   '</enc:EncryptedData></encryption>')
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf"></package>')
    drm_path = os.path.join(TMP, "drm.epub")
    with open(drm_path, "wb") as f:
        f.write(drm.getvalue())
    try:
        S.EpubBook(drm_path)
        ok("F 内容加密 EPUB 抛 DRMError", False, "未抛异常")
    except S.DRMError:
        ok("F 内容加密 EPUB 抛 DRMError", True)
    except Exception as e:
        ok("F 内容加密 EPUB 抛 DRMError", False, repr(e))

    # PDF 加密识别
    plain_pdf = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\nstartxref\n9\n%%EOF\n"
    enc_pdf = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n2 0 obj << /Type /Encrypt /Filter /Standard /V 1 >> endobj\ntrailer << /Root 1 0 R /Encrypt 2 0 R >>\nstartxref\n9\n%%EOF\n"
    pp = os.path.join(TMP, "plain.pdf"); ep = os.path.join(TMP, "enc.pdf")
    open(pp, "wb").write(plain_pdf); open(ep, "wb").write(enc_pdf)
    ok("F 普通 PDF 不判加密", not S._pdf_is_encrypted(pp))
    ok("F 加密 PDF 识别 /Encrypt", S._pdf_is_encrypted(ep))


# ---------------------------------------------------------------------------
# G. prefs 按 uid 隔离
# ---------------------------------------------------------------------------
def run_prefs_isolation():
    import server as S
    st, body, _ = req("GET", "/api/settings/prefs")
    d = jget(st, body)
    ok("G GET prefs 结构不变", st == 200 and "prefs" in d, d)

    st, body, _ = req("POST", "/api/settings/prefs", {"reading": {"fontSize": 22}})
    d = jget(st, body)
    ok("G 写入 prefs 成功", st == 200 and d.get("prefs", {}).get("reading", {}).get("fontSize") == 22, body[:120])

    st, body, _ = req("GET", "/api/settings/prefs")
    d = jget(st, body)
    ok("G prefs 回读持久化", d.get("prefs", {}).get("reading", {}).get("fontSize") == 22, d)

    # DB 层：uid=1 已存，uid=2 取默认，验证隔离
    con = sqlite3.connect(os.path.join(DATA, "library.db"))
    row = con.execute("SELECT json FROM user_prefs WHERE user_id=1").fetchone()
    ok("G 偏好落库到 uid=1", row and "fontSize" in row[0], row[0] if row else None)
    other = S._prefs_load_db(con, 2)
    ok("G 其他 uid 取默认偏好", other["reading"]["fontSize"] == 20, other["reading"])
    con.close()


# ---------------------------------------------------------------------------
# E. 错误码登记
# ---------------------------------------------------------------------------
def run_codes():
    import shuge_errors as ERR
    codes = set(ERR.all_codes())
    for c in ("SH-BOOK-009", "SH-RULE-001", "SH-BACKUP-001", "SH-BACKUP-002",
              "SH-PROG-004", "SH-BOOK-006", "SH-VALIDATION-003"):
        ok("E 错误码已登记 %s" % c, c in codes, c)
    ref = set(re.findall(r"SH-[A-Z]+-\d{3}", open(os.path.join(REPO, "server.py"), encoding="utf-8").read()))
    ok("E server.py 引用码全部登记", ref <= codes, sorted(ref - codes))


def main():
    global proc, CSRF
    proc = subprocess.Popen(
        [sys.executable, "server.py", "--port", str(PORT), "--library", LIB,
         "--data-dir", DATA, "--config", CFG, "--host", "127.0.0.1", "--no-browser"],
        cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if not _wait_ready(BASE):
        ok("临时实例启动", False, "超时未就绪")
        _cleanup()
        return report()

    st, body, _ = req("GET", "/api/bootstrap")
    CSRF = (jget(st, body).get("auth") or {}).get("csrf", "")
    ok("bootstrap 取到 CSRF", bool(CSRF))

    txt_bid = find_book(ext="txt", name_contains="归途")
    gbk_bid = find_book(ext="txt", name_contains="山城")
    epub_bid = find_book(ext="epub", name_contains="内链")
    ok("种子 TXT/GBK/EPUB 入库", bool(txt_bid and gbk_bid and epub_bid),
       (txt_bid, gbk_bid, epub_bid))

    real_fp = ""
    if txt_bid:
        st, body, _ = req("GET", "/api/book/%s" % txt_bid)
        real_fp = (jget(st, body).get("book") or {}).get("fp") or ""

    try:
        pure_resolver()
        if txt_bid:
            run_progress_and_fp(txt_bid, gbk_bid, real_fp)
        run_rule_pack()
        if txt_bid:
            run_concurrency(txt_bid)
        if gbk_bid:
            run_encoding(gbk_bid)
        if txt_bid:
            run_layout(txt_bid)
        if txt_bid:
            run_backup(txt_bid)
        run_fault_rollback()
        if epub_bid:
            run_epub_links(epub_bid)
        run_drm()
        run_prefs_isolation()
        run_codes()
    finally:
        _cleanup()
    report()


def _cleanup():
    global proc, FAULT_PROC
    for p in (proc, FAULT_PROC):
        if p and p.poll() is None:
            try:
                p.terminate(); p.wait(timeout=5)
            except Exception:
                p.kill()


def report():
    print("\n==== v33 结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if EVIDENCE:
        print("失败项与证据:")
        for name, detail in EVIDENCE:
            print("  - %s :: %s" % (name, detail))
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
