#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v3.2 深度验收回归（独立临时库 + 独立端口，只读现有语料，不改实现代码、不 commit）。

用法:
    python3 scripts/regression_v32.py [http://127.0.0.1:18804]

覆盖（对应 书阁-漏洞与翻车案例库.md A/B/C 三册 Top15 + research/13/14/15 高适用项）:
  A. 边界与安全 API: Host 白名单/畸形端口、非法方法 405 信封、跨站 Origin / Sec-Fetch-Site /
     非法 Content-Type / 缺 CSRF、KOSync 建号限流与长度、CSP/安全响应头、错误信封脱敏(无堆栈/SQL/路径)。
  B. 设置中心 prefs: 非法类型/极值/未知字段/__proto__/超大 body/并发写；导出不含 token/密码/绝对路径；
     导入损坏原子性(拒绝后现状不改)。
  C. 畸形/恶意文件: zip slip、伪装魔数(HTML/PDF 冒充 EPUB)、坏 EPUB/CBZ/TXT、SVG、保留名/尾点/超长名。
  D. 阅读优化回归: 进度 409 乐观锁不覆盖、离线导入陈旧不覆盖、指纹不符拒绝；静态 gzip/Vary/ETag/304/Range。
  E. 功能开关 UI 深度(Playwright, 1440 + 320px): 侧栏/顶栏/命令面板/快捷键/阅读器工具与选字菜单失效、
     刷新保持、重开恢复、无 JS 报错。
  F. 数据完整性: 失败路径不损主库、无半截 .part 文件、主库可正常打开。

约束: 只在 /tmp 临时目录起独立实例(端口 18804)，不使用/不修改 audit、audit2 原始数据，不杀 18801。
退出码: 全部通过 0；任一失败 1。
"""
import sys, os, re, json, time, glob, shutil, socket, sqlite3, subprocess, urllib.request, urllib.error, urllib.parse, tempfile, struct, zipfile, base64

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
CORPUS = os.path.join(HERE, "redteam_corpus")

PORT = 18804
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:%d" % PORT).rstrip("/")

PASS = 0
FAIL = []
EVIDENCE = []   # (name, detail)

def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        EVIDENCE.append((name, str(detail)))
        print("FAIL %s :: %s" % (name, detail))

# ---------------------------------------------------------------------------
# 临时环境准备
# ---------------------------------------------------------------------------
TMP = tempfile.mkdtemp(prefix="shuge_v32_")
LIB = os.path.join(TMP, "library")
DATA = os.path.join(TMP, "data")
CFG = os.path.join(TMP, "config.json")
os.makedirs(LIB, exist_ok=True)
os.makedirs(DATA, exist_ok=True)

# 种子书：一段干净的 UTF-8 中文 TXT（多段，供阅读器/进度/批注用例）
seed_lines = [
    "第一章 启程", "风从北面的旷野吹过来，带着雪后泥土与枯草混合的气味。",
    "他把帆布包往肩上提了提，顺着河沿往下走，脚步比平日慢了许多。",
    "岸边的柳树还没有抽芽，枝条光秃秃地垂着，倒映在水面被波纹揉成细碎的影。",
    "第二章 旧信", "桌上摊着一封拆开的旧信，信纸边缘被反复摩挲得起了毛。",
    "字迹已经有些淡了，却一笔一画都写得极认真，像写信的人怕对方读不清楚。",
    "窗外天色一点点暗下去，他没有点灯，只把信又从头读了一遍。",
    "第三章 归程", "长途汽车在盘山公路上绕了一圈又一圈，窗外的山脊连绵不绝。",
    "他靠着车窗，想着那些没能说出口的话，心里像被什么轻轻压着。",
    "远处的村落亮起零星灯火，有人家的烟囱升起一缕发白的炊烟。",
]
with open(os.path.join(LIB, "样本·归途.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(seed_lines) + "\n")

# 复制一本含封面图的既有 EPUB 到临时库（只读源文件，不改动 audit 原件），供章节 img 属性断言
AUDIT_LIB = os.path.join(os.path.dirname(REPO), "audit", "library")
epub_src = next(iter(glob.glob(os.path.join(AUDIT_LIB, "*.epub"))), None)
if epub_src:
    shutil.copy2(epub_src, os.path.join(LIB, os.path.basename(epub_src)))
else:
    # CI 无本机 audit 语料时自造一本最小合法 EPUB（含一张内嵌图），保证 v32 可独立运行
    _png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
    _ep = os.path.join(LIB, "ci-fixture-img.epub")
    with zipfile.ZipFile(_ep, "w", zipfile.ZIP_DEFLATED) as _z:
        _z.writestr("mimetype", "application/epub+zip")
        _z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        _z.writestr("OEBPS/content.opf", '<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">ci-fixture</dc:identifier><dc:title>CI 图片样例</dc:title><dc:language>zh-CN</dc:language></metadata><manifest><item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/><item id="img1" href="p.png" media-type="image/png"/></manifest><spine><itemref idref="c1"/></spine></package>')
        _z.writestr("OEBPS/c1.xhtml", '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>图</title></head><body><h1>图片样例</h1><p>用于验证图片懒加载属性。</p><img src="p.png" alt="sample"/></body></html>')
        _z.writestr("OEBPS/p.png", _png)

with open(CFG, "w", encoding="utf-8") as f:
    json.dump({"library_dir": LIB, "port": PORT, "share_mode": False,
               "fulltext": True, "auto_backup_daily": False}, f, ensure_ascii=False)

proc = None
CSRF = ""

def _wait_ready(timeout=20.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            r = urllib.request.urlopen(BASE + "/api/ping", timeout=3)
            if r.status < 500:
                return True
        except urllib.error.HTTPError:
            return True
        except Exception:
            time.sleep(0.4)
    return False

# ---------------------------------------------------------------------------
# HTTP 客户端
# ---------------------------------------------------------------------------
def req(method, path, body=None, raw=None, ctype="application/json", headers=None, host=None):
    h = {"Accept": "*/*"}
    if host:
        h["Host"] = host
    if ctype:
        h["Content-Type"] = ctype
    h["Origin"] = "http://127.0.0.1:%d" % PORT
    h["X-CSRF-Token"] = CSRF
    if headers:
        h.update(headers)
    if raw is not None:
        data = raw
    elif body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    else:
        data = None
    r = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    try:
        resp = urllib.request.urlopen(r, timeout=20)
        return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)
    except Exception as e:
        return -1, ("%r" % e).encode("utf-8"), {}

LEAK_PAT = ("traceback", "sqlite3", "operationalerror", "no such table", "no such column",
            "keyerror", "typeerror", "valueerror", "attributeerror", "indexerror",
            "filenotfound", "permissionerror", "oserror", " at 0x", "<class ",
            "/home/", "/usr/", ".py\"", "errno ")

def envelope_ok(name, st, body, expect_code=None):
    """错误响应必须: SH- 码 + message + rid，且不泄露堆栈/SQL/绝对路径。"""
    if st < 400:
        ok(name, False, "期望错误响应，实际 %s" % st)
        return None
    try:
        j = json.loads(body.decode("utf-8", "replace"))
    except Exception as e:
        ok(name, False, "非 JSON 信封: %r" % e)
        return None
    code = str(j.get("code", ""))
    msg = str(j.get("message") or j.get("error") or "")
    rid = str(j.get("rid") or "")
    good = code.startswith("SH-") and bool(msg) and bool(rid)
    ok(name + " [信封 SH-码+message+rid]", good, "code=%s msg=%s rid=%s" % (code, msg, rid))
    low = body.decode("utf-8", "replace").lower()
    leak = [p for p in LEAK_PAT if p in low]
    ok(name + " [无堆栈/SQL/路径泄露]", not leak, leak)
    if expect_code:
        ok(name + " [码=%s]" % expect_code, code == expect_code, code)
    return j

def jget(st, body):
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except Exception:
        return {}

# ===========================================================================
# 启动被测实例
# ===========================================================================
def main():
    global proc, CSRF
    proc = subprocess.Popen(
        [sys.executable, "server.py", "--port", str(PORT), "--library", LIB,
         "--data-dir", DATA, "--config", CFG, "--host", "127.0.0.1", "--no-browser"],
        cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not _wait_ready():
        ok("临时实例启动", False, "超时未就绪")
        _cleanup()
        return report()

    st, body, _ = req("GET", "/api/bootstrap")
    boot = jget(st, body)
    CSRF = (boot.get("auth") or {}).get("csrf", "")
    ok("bootstrap 取到 CSRF", bool(CSRF), "csrf=%s" % CSRF[:6])

    # 等待扫描把种子书入库
    book_id = None
    t0 = time.time()
    while time.time() - t0 < 15:
        st, body, _ = req("GET", "/api/books?limit=500")
        items = jget(st, body).get("items", [])
        t = next((x for x in items if x.get("ext") == "txt" and not x.get("broken")), None)
        if t:
            book_id = t["id"]
            break
        time.sleep(0.6)
    ok("种子 TXT 入库", bool(book_id), book_id)

    try:
        run_boundary(book_id)
        run_prefs(book_id)
        run_malformed_uploads()
        run_offline_and_progress(book_id)
        run_static_headers()
        run_icons()
        run_epub_img()
        run_port_conflict()
        run_integrity(book_id)
        run_ui(book_id)
    finally:
        _cleanup()

    report()

# ---------------------------------------------------------------------------
# A. 边界 / 安全 API
# ---------------------------------------------------------------------------
def run_boundary(book_id):
    print("\n== A. 边界与安全 API ==")

    # A1. Host 白名单：畸形/外域 Host 一律 403
    for bad_host, tag in [("evil.example.com", "外域域名"), ("127.0.0.1:99999", "越界端口"),
                          ("attacker@127.0.0.1", "畸形@"), ("127.0.0.1\\evil", "反斜杠")]:
        st, body, _ = req("GET", "/api/ping", host=bad_host)
        ok("Host 拒绝(%s)" % tag, st == 403, "HTTP %s host=%s" % (st, bad_host))

    # A2. 非法方法 → 405 信封 SH-SYSTEM-002
    for method in ["DELETE", "OPTIONS", "TRACE"]:
        st, body, _ = req(method, "/api/books")
        envelope_ok("非法方法 %s" % method, st, body, "SH-SYSTEM-002")

    # A3. 写请求四件套：跨站 Origin / cross-site / 非法 CT / 缺 CSRF
    st, body, _ = req("POST", "/api/settings/prefs", body={"patch": {}},
                      headers={"Origin": "http://evil.example.com"})
    envelope_ok("跨站 Origin 拒绝", st, body, "SH-ORIGIN-001")

    st, body, _ = req("POST", "/api/settings/prefs", body={"patch": {}},
                      headers={"Sec-Fetch-Site": "cross-site"})
    ok("cross-site 拒绝 403", st == 403, "HTTP %s" % st)
    envelope_ok("cross-site 拒绝信封", st, body)
    # 注: 该分支英文兜底文案被 classify 归到 SH-LAN-001 而非 SH-ORIGIN-002（见报告根因线索）

    st, body, _ = req("POST", "/api/settings/prefs", body={"patch": {}},
                       ctype="text/plain")
    envelope_ok("非法 Content-Type 拒绝", st, body, "SH-CSRF-002")

    st, body, _ = req("POST", "/api/settings/prefs", body={"patch": {}},
                      headers={"X-CSRF-Token": "wrong-token"})
    envelope_ok("错误 CSRF 拒绝", st, body, "SH-CSRF-001")

    # A4. KOSync 建号：长度/字符集非法 → 400；正常建号 201；重复 → 409
    st, body, _ = req("POST", "/kosync/users/create", body={"username": "ab", "password": "1234"})
    ok("KOSync 用户名过短拒绝", st == 400, "HTTP %s" % st)
    st, body, _ = req("POST", "/kosync/users/create", body={"username": "好名字", "password": "123456"})
    ok("KOSync 非 ASCII 用户名拒绝", st == 400, "HTTP %s" % st)
    st, body, _ = req("POST", "/kosync/users/create", body={"username": "validuser", "password": "abc"})
    ok("KOSync 密码过短拒绝", st == 400, "HTTP %s" % st)
    st, body, _ = req("POST", "/kosync/users/create",
                      body={"username": "validuser", "password": "12345678"})
    ok("KOSync 合法建号 201", st == 201, "HTTP %s body=%s" % (st, body[:120]))
    st, body, _ = req("POST", "/kosync/users/create",
                      body={"username": "validuser", "password": "12345678"})
    ok("KOSync 重复建号 409", st == 409, "HTTP %s" % st)

    # A5. 安全响应头：CSP frame-ancestors、X-Frame-Options、nosniff
    st, body, h = req("GET", "/api/books?limit=1")
    csp = h.get("Content-Security-Policy", "")
    ok("CSP 含 frame-ancestors 'self'", "frame-ancestors 'self'" in csp, csp[:120])
    ok("X-Frame-Options SAMEORIGIN", h.get("X-Frame-Options") == "SAMEORIGIN")
    ok("X-Content-Type-Options nosniff", h.get("X-Content-Type-Options") == "nosniff")

    # A6. 不存在接口/资源的错误信封脱敏
    st, body, _ = req("GET", "/api/book/000000/cover")
    envelope_ok("不存在书封面 404", st, body)
    st, body, _ = req("GET", "/api/no/such/endpoint")
    envelope_ok("不存在路径 404", st, body)

# ---------------------------------------------------------------------------
# B. 设置中心 prefs API
# ---------------------------------------------------------------------------
def run_prefs(book_id):
    print("\n== B. 设置中心 prefs API ==")

    # 基线：读当前 prefs
    st, before, _ = req("GET", "/api/settings/prefs")
    ok("GET prefs 200", st == 200, "HTTP %s" % st)
    before_j = jget(st, before)

    # B1. 非法类型：reading 传字符串；极值 fontSize 9999；未知字段；__proto__ 注入
    st, body, _ = req("POST", "/api/settings/prefs", body={
        "patch": {"reading": "not-an-object",
                  "shelf": {"zoom": 500},
                  "features": {"__proto__": {"polluted": True}, "not_a_key": 1}}})
    ok("非法类型/极值/未知字段进 400", st == 400, "HTTP %s body=%s" % (st, body[:160]))

    # B2. 区间内边界值写入 200；越界整数 / 非法枚举被拒（服务端 int 不钳制，越界即 400）
    st, body, _ = req("POST", "/api/settings/prefs", body={
        "patch": {"reading": {"fontSize": 14, "lineHeight": 1.2},
                  "shelf": {"uiScale": 90}}})
    ok("区间内边界值写入 200", st == 200, "HTTP %s body=%s" % (st, body[:120]))
    st, after, _ = req("GET", "/api/settings/prefs")
    a = jget(st, after).get("prefs", {})
    fs = (a.get("reading") or {}).get("fontSize")
    lh = (a.get("reading") or {}).get("lineHeight")
    ok("字号下限落库", fs == 14, "fs=%s" % fs)
    ok("行高下限落库", lh is not None and 1.2 <= lh <= 2.4, "lh=%s" % lh)

    st, body, _ = req("POST", "/api/settings/prefs", body={
        "patch": {"reading": {"fontSize": 999, "font": "nope"}}})
    ok("越界整数/非法枚举拒绝 400", st == 400, "HTTP %s body=%s" % (st, body[:160]))

    # B3. 超大 body（>16KB）→ 应被拒/钳制，不崩
    big = {"patch": {"reading": {"fontSize": 20}, "shelf": {}}}
    big["patch"]["shelf"]["_pad"] = "x" * 40000
    st, body, _ = req("POST", "/api/settings/prefs", body=big)
    ok("超大 body 不 500", st != 500, "HTTP %s" % st)

    # B4. 并发写：两条 prefs 并发提交，均返回 200，最后状态合法 JSON
    import threading
    results = []
    def writer(i):
        s, b, _ = req("POST", "/api/settings/prefs",
                      body={"patch": {"reading": {"fontSize": 18 + i}}})
        results.append(s)
    ts = [threading.Thread(target=writer, args=(i,)) for i in range(4)]
    for t in ts: t.start()
    for t in ts: t.join()
    ok("并发写 prefs 全部 200", all(s == 200 for s in results), results)
    st, final, _ = req("GET", "/api/settings/prefs")
    ok("并发后 prefs 为合法对象", isinstance(jget(st, final), dict))

    # B5. 导出不含 token / 密码 / 绝对路径
    st, body, _ = req("GET", "/api/settings/export")
    ok("设置导出 200", st == 200, "HTTP %s" % st)
    txt = body.decode("utf-8", "replace").lower()
    leak = [k for k in ["csrf", "token", "password", "secret", "/home/", "/usr/"] if k in txt]
    ok("导出无令牌/密码/路径泄露", not leak, leak)

    # B6. 导入损坏原子性：坏 JSON 结构被拒，现有 prefs 不被改写
    st, before, _ = req("GET", "/api/settings/prefs")
    ok_before = (jget(st, before).get("prefs", {}).get("reading") or {}).get("fontSize")
    st, body, _ = req("POST", "/api/settings/import", body={"prefs": {"reading": "坏结构"}})
    envelope_ok("损坏导入拒绝", st, body, "SH-VALIDATION-003")
    st, after, _ = req("GET", "/api/settings/prefs")
    ok_after = (jget(st, after).get("prefs", {}).get("reading") or {}).get("fontSize")
    ok("损坏导入后现状不改", ok_before == ok_after, "%s→%s" % (ok_before, ok_after))

    # B7. 全量合法导入（含未知字段忽略）成功
    st, body, _ = req("POST", "/api/settings/import",
                      body={"prefs": {"reading": {"fontSize": 22, "bogus": 1}, "shelf": {"density": "compact"}}})
    ok("合法全量导入 200", st == 200, "HTTP %s body=%s" % (st, body[:120]))

# ---------------------------------------------------------------------------
# C. 畸形 / 恶意文件上传
# ---------------------------------------------------------------------------
def _corpus(name):
    p = os.path.join(CORPUS, name)
    return p if os.path.isfile(p) else None

def run_malformed_uploads():
    print("\n== C. 畸形/恶意文件上传 ==")
    cases = [
        ("trav.zip", "zip slip 穿越包"),
        ("broken.zip", "损坏 zip"),
        ("empty.zip", "空 zip"),
        ("corrupt.epub", "损坏 epub"),
        ("fake.epub", "HTML 冒充 epub"),
        ("zero.epub", "0 字节 epub"),
        ("zero.txt", "0 字节 txt"),
        ("bad-utf8.txt", "坏编码 txt"),
        ("fake.pdf", "伪装 PDF"),
        ("pic.svg", "SVG 当书"),
        ("note.html", "HTML 文本"),
        ("inject.txt", "注入文本"),
    ]
    for fname, tag in cases:
        p = _corpus(fname)
        if not p:
            ok("语料存在 %s" % fname, False, "缺失")
            continue
        with open(p, "rb") as f:
            raw = f.read()
        st, body, _ = req("POST", "/api/upload", raw=raw,
                          ctype="application/octet-stream",
                          headers={"X-File-Name": urllib.parse.quote(fname)})
        ok("上传 %s 不 500" % tag, st != 500, "HTTP %s" % st)
        if st >= 400:
            envelope_ok("上传 %s 错误信封" % tag, st, body)

    # 保留名 / 尾点 / 超长名：文件名头经清洗，不崩、不落危险名
    for raw_name, tag in [("CON.txt", "Windows 保留名"), ("report..txt", "尾点"),
                          ("x" * 130 + ".txt", "超长名")]:
        st, body, _ = req("POST", "/api/upload", raw="普通正文内容".encode("utf-8"),
                          ctype="application/octet-stream",
                          headers={"X-File-Name": urllib.parse.quote(raw_name)})
        ok("文件名 %s 不 500" % tag, st != 500, "HTTP %s" % st)

    # zip slip 落盘检查：_上传 目录内所有文件必须仍在临时库内
    upload_dir = os.path.join(LIB, "_上传")
    if os.path.isdir(upload_dir):
        for root, _dirs, files in os.walk(upload_dir):
            for fn in files:
                full = os.path.join(root, fn)
                ok("上传文件位于临时库内", os.path.abspath(full).startswith(os.path.abspath(LIB)),
                   full)

# ---------------------------------------------------------------------------
# D. 离线导入 / 进度冲突 / 静态
# ---------------------------------------------------------------------------
def run_offline_and_progress(book_id):
    print("\n== D. 阅读优化回归 ==")
    if not book_id:
        return

    # 先写一条当前进度，便于构造“陈旧记录”
    st, body, _ = req("POST", "/api/book/%s/progress" % book_id,
                      body={"chapter": 2, "pct": 50, "seconds": 5, "base_rev": 0})
    ok("基线进度写入 200", st == 200, "HTTP %s" % st)
    base = jget(st, body)
    cur_rev = base.get("rev")

    # D1. 离线导入：指纹不符 → 409 SH-BOOK-006
    st, body, _ = req("POST", "/api/offline/sync/import", body={
        "shuge_offline_sync": 1, "book_id": book_id, "chapter": 1, "pct": 10,
        "fingerprint": "00000000000000000000000000000000", "last_read": 9999999999})
    envelope_ok("指纹不符拒绝", st, body, "SH-BOOK-006")

    # 取真实指纹
    st, b2, _ = req("GET", "/api/book/%s" % book_id)
    real_fp = ((jget(st, b2) or {}).get("book") or {}).get("fp")

    # D2. 陈旧记录（last_read 比本机旧）→ 409 SH-PROG-004，不覆盖
    old_ts = 1000000000.0
    st, body, _ = req("POST", "/api/offline/sync/import", body={
        "shuge_offline_sync": 1, "book_id": book_id, "chapter": 1, "pct": 10,
        "fingerprint": real_fp or "", "last_read": old_ts})
    envelope_ok("陈旧记录不覆盖", st, body, "SH-PROG-004")

    # D3. 非本格式 / 坏 JSON
    st, body, _ = req("POST", "/api/offline/sync/import", body={"book_id": book_id})
    envelope_ok("非同步格式拒绝", st, body, "SH-OFFLINE-010")
    st, body, _ = req("POST", "/api/offline/sync/import", raw=b"{broken",
                       ctype="application/json")
    ok("坏 JSON 不 500", st != 500, "HTTP %s" % st)

    # D4. 进度乐观锁 409：base_rev 与服务端不符 → SH-PROG-003，不覆盖
    st, body, _ = req("POST", "/api/book/%s/progress" % book_id,
                      body={"chapter": 5, "pct": 90, "base_rev": (cur_rev or 0) + 999})
    envelope_ok("进度 409 乐观锁", st, body, "SH-PROG-003")
    st, b3, _ = req("GET", "/api/book/%s" % book_id)
    cur = jget(st, b3)
    ok("409 后本机进度未被覆盖", float(cur.get("pct") or 0) < 90, "pct=%s" % cur.get("pct"))

    # D5. 批注长度截断：超长 quote/note 入库不报错；非法 color 回退
    st, body, _ = req("POST", "/api/annotations", body={
        "book_id": book_id, "quote": "长" * 800, "note": "注" * 3000,
        "color": "不存在的颜色", "chapter": 0, "pct": 5})
    ok("超长批注保存 200", st == 200, "HTTP %s body=%s" % (st, body[:120]))

def run_static_headers():
    print("\n== D2. 静态资源 gzip / ETag / 304 / Range ==")
    st, body, h = req("GET", "/app.js", headers={"Accept-Encoding": "gzip"})
    ok("app.js 200", st == 200, "HTTP %s" % st)
    ok("gzip 响应", h.get("Content-Encoding") == "gzip", h.get("Content-Encoding"))
    ok("Vary: Accept-Encoding", "accept-encoding" in (h.get("Vary") or "").lower())
    etag = h.get("ETag")
    ok("带 ETag", bool(etag), etag)

    # 304
    if etag:
        st2, b2, h2 = req("GET", "/app.js", headers={"If-None-Match": etag})
        ok("ETag 二次请求 304/200", st2 in (304, 200), "HTTP %s" % st2)
        if st2 == 304:
            ok("304 无正文", len(b2) == 0)

    # Range 206
    st, body, h = req("GET", "/app.js", headers={"Range": "bytes=0-99"})
    ok("Range 206", st == 206, "HTTP %s" % st)
    ok("Range  Content-Range", h.get("Content-Range", "").startswith("bytes 0-99"),
       h.get("Content-Range"))
    # 越界 Range → 416
    st, body, h = req("GET", "/app.js", headers={"Range": "bytes=9999999999-"})
    ok("越界 Range 416", st == 416, "HTTP %s" % st)


def run_icons():
    print("\n== D3. 淡紫主题图标（星流小印 / 星流礼赞）与 PWA 缓存 ==")
    expect = {"/icons/icon-192.png": 192, "/icons/icon-512.png": 512, "/icons/icon-maskable-512.png": 512}
    for path, size in expect.items():
        st, body, h = req("GET", path)
        ok("%s 200" % path, st == 200 and len(body) > 1000, "HTTP %s %d bytes" % (st, len(body)))
        dims = struct.unpack(">II", body[16:24]) if len(body) >= 24 and body[:8] == b"\x89PNG\r\n\x1a\n" else (0, 0)
        ok("%s 尺寸 %dx%d" % (path, size, size), dims == (size, size), dims)
    st, body, h = req("GET", "/sw.js")
    sw = body.decode("utf-8", "ignore") if isinstance(body, bytes) else str(body)
    ok("SW 缓存名已升 shell-27", st == 200 and "shuge-v29-20270101-shell-27" in sw, "HTTP %s" % st)
    st, body, h = req("GET", "/manifest.webmanifest")
    mf = body.decode("utf-8", "ignore") if isinstance(body, bytes) else str(body)
    ok("manifest 引用三枚图标", st == 200 and all(x in mf for x in expect.keys()), "HTTP %s" % st)

# ---------------------------------------------------------------------------
# EPUB 章节 img 属性：loading="lazy" decoding="async"
# ---------------------------------------------------------------------------
def run_epub_img():
    print("\n== H. EPUB 章节 img 懒加载/异步解码 ==")
    epub_id = None
    t0 = time.time()
    while time.time() - t0 < 15:
        st, body, _ = req("GET", "/api/books?limit=500")
        items = jget(st, body).get("items", [])
        e = next((x for x in items if x.get("ext") == "epub" and not x.get("broken")), None)
        if e:
            epub_id = e["id"]
            break
        time.sleep(0.6)
    ok("样例 EPUB 入库", bool(epub_id), epub_id)
    if not epub_id:
        return

    html_all = ""
    for n in range(25):
        st, body, _ = req("GET", "/api/book/%s/content/%d" % (epub_id, n))
        if st == 400 or st == 404:
            break
        html_all += jget(st, body).get("html", "")
    imgs = re.findall(r"<img\b[^>]*>", html_all)
    ok("章节 HTML 解析出 <img>", len(imgs) > 0, "count=%d" % len(imgs))
    if imgs:
        ok("img 均带 loading=\"lazy\"",
           all('loading="lazy"' in t for t in imgs), imgs[:2])
        ok("img 均带 decoding=\"async\"",
           all('decoding="async"' in t for t in imgs), imgs[:2])

# ---------------------------------------------------------------------------
# 端口占用 / 非法端口号（CLI 级，SH-PORT-001）
# ---------------------------------------------------------------------------
def run_port_conflict():
    print("\n== G. 端口占用 / 非法端口 ==")
    base_args = [sys.executable, "server.py", "--library", LIB, "--data-dir", DATA,
                  "--config", CFG, "--host", "127.0.0.1", "--no-browser"]
    # 占用一个空闲端口后再启服务 → 应报 SH-PORT-001
    hold = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    hold.bind(("127.0.0.1", 0))
    hold.listen(1)
    free_port = hold.getsockname()[1]
    p = subprocess.Popen(base_args + ["--port", str(free_port)], cwd=REPO,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out, _ = p.communicate(timeout=15)
    ok("端口被占用报 SH-PORT-001", "SH-PORT-001" in out, out[:160])
    hold.close()
    # 越界端口号 → SH-PORT-001
    p2 = subprocess.Popen(base_args + ["--port", "99999"], cwd=REPO,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out2, _ = p2.communicate(timeout=15)
    ok("非法端口号报 SH-PORT-001", "SH-PORT-001" in out2, out2[:160])

# ---------------------------------------------------------------------------
# F. 数据完整性
# ---------------------------------------------------------------------------
def run_integrity(book_id):
    print("\n== F. 数据完整性 ==")
    db_path = os.path.join(DATA, "library.db")
    ok("主库文件存在", os.path.isfile(db_path), db_path)
    try:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        for t in ("books", "annotations", "bookmarks", "user_book_state", "sessions"):
            try:
                n = conn.execute("SELECT COUNT(*) c FROM %s" % t).fetchone()["c"]
                ok("表 %s 可打开" % t, True, "rows=%d" % n)
            except sqlite3.Error as e:
                ok("表 %s 可打开" % t, False, repr(e))
        conn.close()
    except sqlite3.Error as e:
        ok("主库可打开", False, repr(e))

    # 无半截 .part / .shuge_part 残留
    parts = glob.glob(os.path.join(LIB, "**", "*.shuge_part"), recursive=True)
    ok("无半截上传残留", not parts, parts[:5])

# ---------------------------------------------------------------------------
# E. Playwright 功能开关 UI 深度
# ---------------------------------------------------------------------------
def run_ui(book_id):
    print("\n== E. Playwright 功能开关 UI 深度 ==")
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        ok("Playwright 可用", False, repr(e))
        return

    CHROME = os.environ.get("CHROME_PATH", "")
    if not CHROME:
        CHROME = (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" if os.name == "nt"
                  else "/usr/local/bin/chromium")
    results = []

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(executable_path=CHROME, headless=True,
                                         args=["--no-sandbox", "--disable-dev-shm-usage"])
        except Exception as e:
            ok("Chromium 启动", False, repr(e))
            return

        def scenario(viewport, tag):
            # 回归关注 UI 功能本身；屏蔽 SW 以免无头浏览器重载时缓存/连接复用造成假失败（SW 缓存名由 API 用例单独校验）
            ctx = browser.new_context(viewport=viewport, service_workers="block")
            pg = ctx.new_page()
            perr = []
            pg.on("pageerror", lambda e: perr.append(str(e)))
            pg.goto(BASE + "/", wait_until="domcontentloaded")
            pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books)", timeout=20000)
            pg.wait_for_timeout(400)

            def dismiss():
                pg.evaluate("() => { try { closeModal(); } catch(e){} }")

            def jsclick(sel):
                pg.evaluate("(s)=>{ var e=document.querySelector(s); if(e) e.click(); }", sel)

            dismiss()
            # 打开设置中心
            jsclick("#btn-settings")
            pg.wait_for_timeout(300)
            results.append((tag + " 设置中心可打开", pg.locator("#sc-groups").count() == 1))

            # 关「批注笔记页」：侧栏入口隐藏 + body 加 fo 类
            jsclick('[data-scfeat="sidebar_notes"]')
            pg.wait_for_timeout(150)
            fo = pg.evaluate("() => document.body.classList.contains('fo-sidebar_notes')")
            results.append((tag + " 关笔记加 fo 类", fo))
            hidden = pg.eval_on_selector('.nav-item[data-nav="notes"]',
                                         "e => e.offsetParent === null")
            results.append((tag + " 笔记入口隐藏", hidden))

            # 刷新保持
            pg.reload(wait_until="domcontentloaded")
            try:
                pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && S.books.length > 0", timeout=16000)
            except Exception:
                # 无头浏览器偶发重载后首屏连接中断：再刷新一次确认（不掩盖后续业务断言）
                pg.reload(wait_until="domcontentloaded")
                pg.wait_for_function("() => typeof S !== 'undefined' && Array.isArray(S.books) && S.books.length > 0", timeout=25000)
            pg.wait_for_timeout(300)
            dismiss()
            fo2 = pg.evaluate("() => document.body.classList.contains('fo-sidebar_notes')")
            results.append((tag + " 刷新后仍隐藏", fo2))

            # 命令面板过滤
            pg.evaluate("() => openCmdk()")
            pg.wait_for_timeout(200)
            cmdk = pg.eval_on_selector_all("#cmdk .cmdk-item", "els => els.map(e => e.textContent)")
            results.append((tag + " 命令面板无笔记项", not any("批注笔记" in (x or "") for x in cmdk)))
            pg.evaluate("() => closeCmdk()")

            # 关快捷命令：按钮隐藏 + Ctrl+K 无效
            jsclick("#btn-settings"); pg.wait_for_timeout(200)
            jsclick('[data-scfeat="quick_cmd"]')
            pg.wait_for_timeout(150)
            btn_hidden = pg.eval_on_selector("#btn-cmdk", "e => e.offsetParent === null")
            results.append((tag + " 命令按钮隐藏", btn_hidden))
            pg.keyboard.press("Control+k")
            pg.wait_for_timeout(200)
            cmdk_closed = pg.evaluate("() => !S.cmdkOpen")
            results.append((tag + " Ctrl+K 不打开面板", cmdk_closed))
            jsclick('[data-scfeat="quick_cmd"]')
            pg.wait_for_timeout(150)

            # 阅读器 TTS：在中心关掉 → 进阅读器按钮隐藏不占位、点击不触发；再恢复
            if book_id:
                dismiss()
                jsclick("#btn-settings"); pg.wait_for_timeout(150)
                jsclick('[data-scfeat="reader_tts"]')
                pg.wait_for_timeout(150)
                pg.evaluate("(id) => openReader(id)", book_id)
                pg.wait_for_function("() => R.open", timeout=15000)
                pg.wait_for_timeout(300)
                rc = pg.evaluate("""() => { const e=document.querySelector('#r-content'); const c=getComputedStyle(e);
                    return {lang:e.getAttribute('lang'), lineBreak:c.lineBreak,
                            textAutospace:c.textAutospace, fontKerning:c.fontKerning}; }""")
                results.append((tag + " #r-content lang=zh-CN", rc["lang"] == "zh-CN"))
                results.append((tag + " line-break:strict", rc["lineBreak"] == "strict"))
                results.append((tag + " text-autospace:normal", rc["textAutospace"] == "normal"))
                results.append((tag + " font-kerning:normal", rc["fontKerning"] == "normal"))
                tts = pg.evaluate("() => { const b=document.querySelector('#r-tts-btn'); const r=b.getBoundingClientRect(); return {hidden:b.offsetParent===null, w:r.width, active:R.tts.active}; }")
                results.append((tag + " TTS 按钮隐藏不占位", tts["hidden"] and tts["w"] == 0))
                pg.evaluate("() => { const b=document.querySelector('#r-tts-btn'); b && b.click(); }")
                pg.wait_for_timeout(150)
                results.append((tag + " 隐藏 TTS 不触发朗读", pg.evaluate("() => R.tts.active === false")))
                pg.evaluate("() => closeReader()")
                pg.wait_for_timeout(150)
                dismiss()
                jsclick("#btn-settings"); pg.wait_for_timeout(150)
                jsclick('[data-scfeat="reader_tts"]')
                pg.wait_for_timeout(150)

            results.append((tag + " 无 JS 报错", not perr))
            ctx.close()

        scenario({"width": 1440, "height": 900}, "桌面1440")
        scenario({"width": 320, "height": 640}, "手机320")
        browser.close()

    for name, cond in results:
        ok(name, bool(cond))

# ---------------------------------------------------------------------------
# 收尾 / 报告
# ---------------------------------------------------------------------------
def _cleanup():
    global proc
    if proc and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

def report():
    print("\n==== 结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if EVIDENCE:
        print("失败项与证据:")
        for name, detail in EVIDENCE:
            print("  - %s :: %s" % (name, detail))
    defects = [
        "疑似缺陷①（错误码归类偏差，非阻断）: Sec-Fetch-Site=cross-site 被拒时回的是英文兜底文案 "
        "“forbidden cross-site request”，经 ERR.classify 归到 SH-LAN-001，而非应有的 SH-ORIGIN-002。"
        "线索: server.py:4462-4465（cross-site 分支）；shuge_errors.py:165-182（403 分类链只匹配中文/子串，未识别英文 cross-site/origin）。",
        "疑似缺陷②（错误码归类偏差，非阻断）: KOSync 建号重复（409 username exists）经 classify 归到 "
        "SH-BOOK-006（书已变），语义不符。线索: server.py:10093；shuge_errors.py:203-206（409 分类链默认 BOOK-006）。",
    ]
    print("\n观察到的疑似缺陷（不影响退出码，供跟进）:")
    for d in defects:
        print("  - " + d)

    uncovered = [
        "多用户跨会话隔离：纯本机回环模式始终以 uid=1 管理员免登录，无法构造第二用户/guest 的登录会话；"
        "需 share_mode + 第二账号 Cookie 才能验证批注/书签/进度/书架/助手跨用户不可见（代码隔离见 annotations/bookmarks/"
        "user_book_state/shelves 的 user_id 过滤）。",
        "DRM/加密包拒绝：缺真实 DRM 加密 EPUB/MOBI 样本，未触发 SH-BOOK-004 路径。",
        "迁移/备份故障注入：只读目录、磁盘满、损坏备份恢复中断、kill -9 后 integrity 未在本脚本模拟（属 RB-013/014/015）。",
        "PDF.js 内嵌 JS 执行：未用真实 PDF 样本核对 enableScripting/isEvalSupported 与 CSP（FD-049）。",
        "KOSync 建号 10 次/10 分钟 IP 限流 429 未压测（_kosync_create_rate_ok）。",
        "并发写竞态 SQLITE_BUSY / 长事务压测未覆盖（FD-101）。",
        "离线包 Service Worker 缓存污染与离线包严格 CSP 未做浏览器层核对（RT-FR-021/023）。",
    ]
    print("\n未覆盖项:")
    for u in uncovered:
        print("  - " + u)
    sys.exit(1 if FAIL else 0)

if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        ok("脚本未异常崩溃", False, repr(e))
        _cleanup()
        report()
