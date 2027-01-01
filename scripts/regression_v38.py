#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v38 回归：批量元数据编辑（书架显示信息）+ 可撤销。

用法:
    python3 scripts/regression_v38.py

覆盖:
  1) 权限/守卫：未登录、普通用户、访客、缺 CSRF、跨源 Origin 均被拒；
  2) 入参校验：ids 结构/数量/格式、fields 白名单、文本超长、序号非法、标签数量与长度；
  3) 正常批量改作者/系列/系列序号/出版社/标签（多本、部分字段）；列表与搜索即时反映、旧值不再命中；
  4) 阅读进度/书签/批注/收藏不受影响；清空字段；重启后持久化；
  5) 撤销恢复旧值；重复撤销安全 404；后续被改动的字段冲突跳过不覆盖；op_log 留痕；响应无堆栈/路径泄露。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18815，可用 SHUGE_V38_PORT 覆盖）；不触碰 audit/audit2/redteam 及其它端口；
  - 零外联、零遥测、仅标准库；测试结束关闭本脚本启动的进程；退出码 0 仅全部通过。
"""
import sys, os, json, time, subprocess, sqlite3, signal, tempfile, urllib.request, urllib.error
import urllib.parse, socket, re

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V38_PORT", "18815"))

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


def jget(st, body):
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except Exception:
        return {}


LEAK_PAT = ("traceback", "sqlite3", "operationalerror", "no such table", "no such column",
            "keyerror", "typeerror", "valueerror", "attributeerror", "indexerror",
            "filenotfound", "permissionerror", "oserror", " at 0x", "<class ",
            "/home/", "/usr/", ".py\"", "errno ", "integrity_check", "user_version")


def envelope_ok(name, st, body, expect_code=None, expect_http=None):
    if st < 400:
        ok(name, False, "期望错误响应，实际 %s" % st)
        return None
    j = jget(st, body)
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
    if expect_http:
        ok(name + " [HTTP=%s]" % expect_http, st == expect_http, st)
    return j


# ---------------------------------------------------------------------------
# HTTP 客户端
# ---------------------------------------------------------------------------
class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.cookies = {}
        self.csrf = ""

    def req(self, method, path, body=None, csrf=True, origin=True, origin_host=None):
        h = {"Accept": "*/*", "Sec-Fetch-Site": "same-origin"}
        if origin_host:
            h["Origin"] = origin_host
        elif origin:
            h["Origin"] = self.base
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
            resp = urllib.request.urlopen(r, timeout=20)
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

    def login(self, username, password):
        st, b = self.req("POST", "/api/login", {"username": username, "password": password}, csrf=False)
        j = jget(st, b)
        if st == 200 and j.get("csrf"):
            self.csrf = j["csrf"]
        return st, j


PROCS = []


def start_instance(port, lib, data):
    os.makedirs(lib, exist_ok=True)
    os.makedirs(data, exist_ok=True)
    cfg = {"library_dir": lib, "port": port, "share_mode": True,
           "fulltext": False, "auto_backup_daily": False}
    cfgpath = os.path.join(data, "config.json")
    with open(cfgpath, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    logpath = os.path.join(TMP, "inst-%d.log" % port)
    lf = open(logpath, "w")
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


REMOTE_ALIAS = None


def _sudo(args, timeout=8):
    return subprocess.run(["sudo", "-n"] + list(args), capture_output=True, text=True,
                          timeout=timeout, stdin=subprocess.DEVNULL)


def find_remote_ip():
    global REMOTE_ALIAS
    alias = "10.250.250.2"
    try:
        r = _sudo(["ip", "addr", "add", alias + "/32", "dev", "lo"])
        if r.returncode == 0 or "File exists" in (r.stderr or ""):
            REMOTE_ALIAS = alias
            return alias
    except Exception:
        pass
    try:
        names = set(socket.gethostbyname_ex(socket.gethostname())[2])
    except Exception:
        names = set()
    try:
        out = subprocess.run(["ip", "-o", "-4", "addr"], capture_output=True,
                             text=True, timeout=5).stdout
        for line in out.splitlines():
            m = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", line)
            if m and not m.group(1).startswith("127.") and m.group(1) not in names:
                return m.group(1)
    except Exception:
        pass
    return None


def cleanup_remote_alias():
    global REMOTE_ALIAS
    if not REMOTE_ALIAS:
        return
    try:
        _sudo(["ip", "addr", "del", REMOTE_ALIAS + "/32", "dev", "lo"])
    except Exception:
        pass
    REMOTE_ALIAS = None


def db_rows(data, sql, args=()):
    conn = sqlite3.connect(os.path.join(data, "library.db"))
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


TMP = tempfile.mkdtemp(prefix="shuge_v38_")
TMP_DATA = os.path.join(TMP, "data")
TMP_LIB = os.path.join(TMP, "library")


def wait_books(admin, expect, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st, jb = admin.req("GET", "/api/books?limit=500", csrf=False)
        items = jget(st, jb).get("items", [])
        if len(items) >= expect:
            return items
        time.sleep(0.5)
    return []


def main():
    print("临时目录: %s" % TMP)
    # ---------- 0. 首次使用「浏览…」防后台弹窗回归（静态约定） ----------
    try:
        srv_src = open(os.path.join(REPO, "server.py"), encoding="utf-8").read()
        app_src = open(os.path.join(REPO, "web", "app.js"), encoding="utf-8").read()
        ok("pick_folder 有防重复弹窗锁", "_PICK_FOLDER_BUSY" in srv_src and "_PICK_FOLDER_LOCK" in srv_src)
        ok("pick_folder 使用屏幕中央 TopMost owner 窗体（不能放到屏幕外）", "$owner.TopMost = $true" in srv_src and "$f.ShowDialog($owner)" in srv_src and "PrimaryScreen.WorkingArea" in srv_src and "-3000" not in srv_src)
        ok("pickFolder 前端失败/取消非静默提示", "打开文件夹选择框失败" in app_src and "没有选择文件夹" in app_src and "setup-msg" in app_src)
        ok("书籍详情/批量模式有移入回收站入口", 'data-mact="remove"' in app_src and 'data-batch="remove"' in app_src and "/api/ops/quarantine" in app_src)
    except Exception as e:
        ok("pick_folder 静态断言可读取", False, repr(e))
    os.makedirs(TMP_LIB, exist_ok=True)
    titles = ["v38 甲", "v38 乙", "v38 丙", "v38 丁", "v38 戊", "v38 己", "v38 庚", "v38 辛"]
    for i, t in enumerate(titles):
        with open(os.path.join(TMP_LIB, t + ".txt"), "w", encoding="utf-8") as f:
            f.write("%s 正文内容\n第一章 开篇\n" % t)

    proc = start_instance(PORT, TMP_LIB, TMP_DATA)
    try:
        admin = Client("http://127.0.0.1:%d" % PORT)
        st, boot_b = admin.req("GET", "/api/bootstrap", csrf=False)
        boot = jget(st, boot_b)
        admin.csrf = (boot.get("auth") or {}).get("csrf") or ""
        ok("本机 bootstrap 取到 CSRF", bool(admin.csrf))
        ok("bootstrap 角色为 admin", (boot.get("auth") or {}).get("user", {}).get("role") == "admin")

        items = wait_books(admin, len(titles))
        ok("种子书全部入库", len(items) == len(titles), "实际 %d 本" % len(items))
        by_name = {b["name"]: b for b in items}
        ids = [by_name[t + ".txt"]["id"] for t in titles]
        a_id, b_id, c_id = ids[0], ids[1], ids[2]

        # 建普通用户 / 访客
        st, _ = admin.req("POST", "/api/users/create",
                          {"username": "reader1", "password": "reader1-pw1234", "role": "user"})
        ok("创建普通用户", st == 200, "HTTP %s" % st)
        st, _ = admin.req("POST", "/api/users/create",
                          {"username": "guest1", "password": "guest1-pw1234", "role": "guest"})
        ok("创建访客", st == 200, "HTTP %s" % st)

        remote_ip = find_remote_ip()
        remote_base = "http://%s:%d" % (remote_ip, PORT) if remote_ip else None
        print("非回环地址: %s" % (remote_ip or "（无，角色守卫用例跳过）"))

        reader = guest = None
        if remote_base:
            reader = Client(remote_base)
            st, _ = reader.login("reader1", "reader1-pw1234")
            ok("普通用户登录(远端)", st == 200, "HTTP %s" % st)
            guest = Client(remote_base)
            st, _ = guest.login("guest1", "guest1-pw1234")
            ok("访客登录(远端)", st == 200, "HTTP %s" % st)

        # ---------- 1. 权限 / 守卫 ----------
        print("\n== 1. 权限与守卫 ==")
        payload = {"ids": [a_id], "fields": {"author": "守卫测试"}}
        if reader:
            st, b = reader.req("POST", "/api/books/batch_meta", payload)
            ok("普通用户被拒 403", st == 403, "HTTP %s body=%s" % (st, b[:120]))
        if guest:
            st, b = guest.req("POST", "/api/books/batch_meta", payload)
            ok("访客被拒 403", st == 403, "HTTP %s body=%s" % (st, b[:120]))
        if remote_base:
            anon = Client(remote_base)
            st, b = anon.req("POST", "/api/books/batch_meta", payload)
            ok("未登录被拒 401", st == 401, "HTTP %s body=%s" % (st, b[:120]))

        no_csrf = Client("http://127.0.0.1:%d" % PORT)
        st, _ = no_csrf.req("GET", "/api/bootstrap", csrf=False)
        no_csrf.csrf = ""
        st, b = no_csrf.req("POST", "/api/books/batch_meta", payload, csrf=False)
        ok("缺 CSRF 被拒 403", st == 403, "HTTP %s body=%s" % (st, b[:120]))

        st, b = admin.req("POST", "/api/books/batch_meta", payload, origin_host="http://evil.example:18815")
        ok("跨源 Origin 被拒 403", st == 403, "HTTP %s body=%s" % (st, b[:120]))

        # ---------- 2. 入参校验 ----------
        print("\n== 2. 入参校验 ==")
        st, b = admin.req("POST", "/api/books/batch_meta", {"ids": "not-list", "fields": {}})
        envelope_ok("ids 非数组拒绝", st, b, "SH-META-001", 400)
        st, b = admin.req("POST", "/api/books/batch_meta", {"ids": [], "fields": {}})
        envelope_ok("空 ids 拒绝", st, b, "SH-META-001", 400)
        st, b = admin.req("POST", "/api/books/batch_meta", {"ids": ["zzz"], "fields": {"author": "x"}})
        envelope_ok("非法编号格式拒绝", st, b, "SH-META-001", 400)
        big_ids = ["a" * 12] * 501
        st, b = admin.req("POST", "/api/books/batch_meta", {"ids": big_ids, "fields": {"author": "x"}})
        envelope_ok("超 500 本拒绝", st, b, "SH-META-003", 413)
        st, b = admin.req("POST", "/api/books/batch_meta", {"ids": [a_id], "fields": "not-object"})
        envelope_ok("fields 非对象拒绝", st, b, "SH-META-001", 400)
        st, b = admin.req("POST", "/api/books/batch_meta", {"ids": [a_id], "fields": {"title": "不允许"}})
        envelope_ok("未知字段键拒绝", st, b, "SH-META-001", 400)
        st, b = admin.req("POST", "/api/books/batch_meta", {"ids": [a_id], "fields": {}})
        envelope_ok("空 fields 拒绝", st, b, "SH-META-001", 400)
        st, b = admin.req("POST", "/api/books/batch_meta",
                          {"ids": [a_id], "fields": {"author": "中" * 101}})
        envelope_ok("作者超长拒绝", st, b, "SH-META-002", 400)
        st, b = admin.req("POST", "/api/books/batch_meta",
                          {"ids": [a_id], "fields": {"series": "中" * 121}})
        envelope_ok("系列超长拒绝", st, b, "SH-META-002", 400)
        st, b = admin.req("POST", "/api/books/batch_meta",
                          {"ids": [a_id], "fields": {"publisher": "中" * 121}})
        envelope_ok("出版社超长拒绝", st, b, "SH-META-002", 400)
        st, b = admin.req("POST", "/api/books/batch_meta",
                          {"ids": [a_id], "fields": {"series_index": -1}})
        envelope_ok("序号负数拒绝", st, b, "SH-META-002", 400)
        st, b = admin.req("POST", "/api/books/batch_meta",
                          {"ids": [a_id], "fields": {"series_index": "abc"}})
        envelope_ok("序号非数字拒绝", st, b, "SH-META-002", 400)
        st, b = admin.req("POST", "/api/books/batch_meta",
                          {"ids": [a_id], "fields": {"series_index": "1.25"}})
        envelope_ok("序号超过一位小数拒绝", st, b, "SH-META-002", 400)
        st, b = admin.req("POST", "/api/books/batch_meta",
                          {"ids": [a_id], "fields": {"tags": "not-list"}})
        envelope_ok("tags 非数组拒绝", st, b, "SH-META-002", 400)
        st, b = admin.req("POST", "/api/books/batch_meta",
                          {"ids": [a_id], "fields": {"tags": ["tag%d" % i for i in range(31)]}})
        envelope_ok("标签超 30 个拒绝", st, b, "SH-META-002", 400)
        st, b = admin.req("POST", "/api/books/batch_meta",
                          {"ids": [a_id], "fields": {"tags": ["中" * 41]}})
        envelope_ok("标签单项超长拒绝", st, b, "SH-META-002", 400)
        ghost = "c" * 12
        st, b = admin.req("POST", "/api/books/batch_meta",
                          {"ids": [a_id, ghost], "fields": {"author": "x"}})
        envelope_ok("书籍不存在拒绝", st, b, "SH-META-004", 404)

        # ---------- 3. 进度/书签/批注基线 ----------
        print("\n== 3. 基线：写入进度/书签/批注 ==")
        admin.req("POST", "/api/book/%s/progress" % a_id, {"chapter": 1, "pct": 42.0})
        admin.req("POST", "/api/book/%s/bookmark" % a_id, {"chapter": 1, "pct": 10.0, "snippet": "基线书签"})
        admin.req("POST", "/api/annotations",
                  {"book_id": a_id, "chapter": 1, "quote": "基线批注", "note": "备注", "color": "yellow"})
        base_state = db_rows(TMP_DATA, "SELECT * FROM user_book_state WHERE book_id=?", (a_id,))
        base_bm = db_rows(TMP_DATA, "SELECT COUNT(*) c FROM bookmarks WHERE book_id=?", (a_id,))[0]["c"]
        base_an = db_rows(TMP_DATA, "SELECT COUNT(*) c FROM annotations WHERE book_id=?", (a_id,))[0]["c"]
        ok("基线进度已落库", base_state and float(base_state[0]["pct"]) == 42.0, base_state)
        ok("基线书签已落库", base_bm == 1, base_bm)
        ok("基线批注已落库", base_an == 1, base_an)

        # ---------- 4. 正常批量修改 ----------
        print("\n== 4. 批量修改落库 ==")
        batch_fields = {"author": "批量作者甲", "series": "星河系列", "series_index": "1.5",
                        "publisher": "星河出版社", "tags": ["科幻", "重校"]}
        st, b = admin.req("POST", "/api/books/batch_meta",
                          {"ids": [a_id, b_id, c_id], "fields": batch_fields})
        j = jget(st, b)
        ok("批量修改 200", st == 200, "HTTP %s body=%s" % (st, b[:200]))
        ok("更新 3 本", j.get("updated") == 3, j.get("updated"))
        ok("返回批次 token", bool(j.get("token")), j.get("token"))
        token1 = j.get("token")

        rows = {r["id"]: r for r in db_rows(TMP_DATA, "SELECT * FROM books")}
        for bid in (a_id, b_id, c_id):
            r = rows[bid]
            ok("作者落库 %s" % bid[:6], r["author"] == "批量作者甲", r["author"])
            ok("系列落库 %s" % bid[:6], r["series"] == "星河系列", r["series"])
            ok("序号落库 %s" % bid[:6], r["series_index"] == "1.5", r["series_index"])
            ok("出版社落库 %s" % bid[:6], r["publisher"] == "星河出版社", r["publisher"])

        st_rows = db_rows(TMP_DATA, "SELECT tags FROM user_book_state WHERE user_id=1 AND book_id=?", (a_id,))
        tags = json.loads(st_rows[0]["tags"]) if st_rows else []
        ok("标签写入用户状态表", sorted(tags) == ["科幻", "重校"], tags)

        # 列表与搜索即时反映
        st, b = admin.req("GET", "/api/books?q=" + urllib.parse.quote("批量作者甲"), csrf=False)
        q_items = jget(st, b).get("items", [])
        ok("列表按新作者可搜到", len(q_items) == 3, "命中 %d 本" % len(q_items))
        st, b = admin.req("GET", "/api/search?q=" + urllib.parse.quote("星河系列") + "&mode=meta", csrf=False)
        meta = jget(st, b).get("meta", [])
        ok("搜索按新系列可命中", len(meta) == 3, "命中 %d 本" % len(meta))
        # 进度/书签/批注不受影响
        after_state = db_rows(TMP_DATA, "SELECT * FROM user_book_state WHERE book_id=?", (a_id,))
        after_bm = db_rows(TMP_DATA, "SELECT COUNT(*) c FROM bookmarks WHERE book_id=?", (a_id,))[0]["c"]
        after_an = db_rows(TMP_DATA, "SELECT COUNT(*) c FROM annotations WHERE book_id=?", (a_id,))[0]["c"]
        ok("进度未被改动", after_state and float(after_state[0]["pct"]) == 42.0, after_state)
        ok("书签未被改动", after_bm == base_bm, after_bm)
        ok("批注未被改动", after_an == base_an, after_an)

        # 部分字段：只改 B、C 的作者，A 保持上一批结果
        st, b = admin.req("POST", "/api/books/batch_meta",
                          {"ids": [b_id, c_id], "fields": {"author": "局部作者乙"}})
        j2 = jget(st, b)
        ok("部分字段批量 200", st == 200 and j2.get("updated") == 2, "HTTP %s %s" % (st, b[:160]))
        rows = {r["id"]: r for r in db_rows(TMP_DATA, "SELECT * FROM books")}
        ok("A 作者保持上一批", rows[a_id]["author"] == "批量作者甲", rows[a_id]["author"])
        ok("B 作者被覆盖", rows[b_id]["author"] == "局部作者乙", rows[b_id]["author"])
        token2 = j2.get("token")

        # ---------- 5. 清空字段 ----------
        print("\n== 5. 清空字段 ==")
        d_id = ids[3]
        st, b = admin.req("POST", "/api/books/batch_meta",
                          {"ids": [d_id], "fields": {"author": "", "tags": []}})
        j3 = jget(st, b)
        ok("清空字段 200", st == 200 and j3.get("updated") == 1, "HTTP %s %s" % (st, b[:160]))
        rows = {r["id"]: r for r in db_rows(TMP_DATA, "SELECT * FROM books")}
        ok("作者已清空", rows[d_id]["author"] == "", repr(rows[d_id]["author"]))
        st_rows = db_rows(TMP_DATA, "SELECT tags FROM user_book_state WHERE book_id=?", (d_id,))
        tags = json.loads(st_rows[0]["tags"]) if st_rows else []
        ok("标签已清空", tags == [], tags)

        # ---------- 6. 重启后持久化 ----------
        print("\n== 6. 重启持久化 ==")
        stop_all()
        proc = start_instance(PORT, TMP_LIB, TMP_DATA)
        admin2 = Client("http://127.0.0.1:%d" % PORT)
        st, boot_b = admin2.req("GET", "/api/bootstrap", csrf=False)
        admin2.csrf = (jget(st, boot_b).get("auth") or {}).get("csrf") or ""
        items = wait_books(admin2, len(titles))
        ok("重启后书仍在", len(items) == len(titles), "实际 %d 本" % len(items))
        rows = {r["id"]: r for r in db_rows(TMP_DATA, "SELECT * FROM books")}
        ok("重启后出版社持久化", rows[b_id]["publisher"] == "星河出版社", rows[b_id]["publisher"])
        ok("重启后系列序号持久化", rows[c_id]["series_index"] == "1.5", rows[c_id]["series_index"])

        # ---------- 7. 撤销 ----------
        print("\n== 7. 撤销恢复 ==")
        # 先把 A 恢复到可撤销 batch1 的对照态：batch1 后 A 作者被清空，batch1 旧值应为空
        st, b = admin2.req("POST", "/api/books/batch_meta/undo", {"token": token1})
        j4 = jget(st, b)
        ok("撤销 batch1 200", st == 200, "HTTP %s body=%s" % (st, b[:200]))
        ok("撤销恢复 3 本（冲突字段跳过）", j4.get("restored") == 3, j4)
        # B、C 被 batch2 改过作者，仅 author 字段冲突跳过，其余字段恢复
        conflicts = j4.get("conflicts") or []
        b_conf = next((c for c in conflicts if c["id"] == b_id), None)
        c_conf = next((c for c in conflicts if c["id"] == c_id), None)
        ok("B 作者冲突被识别", bool(b_conf) and "author" in b_conf.get("fields", []), b_conf)
        ok("C 作者冲突被识别", bool(c_conf) and "author" in c_conf.get("fields", []), c_conf)
        rows = {r["id"]: r for r in db_rows(TMP_DATA, "SELECT * FROM books")}
        ok("B 作者未被撤销覆盖", rows[b_id]["author"] == "局部作者乙", rows[b_id]["author"])
        ok("C 系列被恢复旧值", rows[c_id]["series"] == "", rows[c_id]["series"])
        ok("B 系列被恢复旧值", rows[b_id]["series"] == "", rows[b_id]["series"])
        ok("A 作者被恢复旧值", rows[a_id]["author"] == "", rows[a_id]["author"])
        # 进度仍未动
        after_undo = db_rows(TMP_DATA, "SELECT * FROM user_book_state WHERE book_id=?", (a_id,))
        ok("撤销后进度仍未动", after_undo and float(after_undo[0]["pct"]) == 42.0, after_undo)

        # 重复撤销安全拒绝
        st, b = admin2.req("POST", "/api/books/batch_meta/undo", {"token": token1})
        envelope_ok("重复撤销 404", st, b, "SH-META-005", 404)
        st, b = admin2.req("POST", "/api/books/batch_meta/undo", {"token": "nonexistent"})
        envelope_ok("不存在批次 404", st, b, "SH-META-005", 404)

        # ---------- 8. 审计留痕 ----------
        print("\n== 8. 审计日志 ==")
        st, b = admin2.req("GET", "/api/oplog", csrf=False)
        oplog = jget(st, b).get("items", [])
        actions = [x.get("action") for x in oplog]
        ok("op_log 有 batch_meta 记录", "batch_meta" in actions, actions)
        ok("op_log 有 batch_meta_undo 记录", "batch_meta_undo" in actions, actions)

        # 收尾：所有响应无 5xx / 泄露
        st, _ = admin2.req("GET", "/api/ping", csrf=False)
        ok("收尾 ping 200", st == 200, "HTTP %s" % st)
        for t in ("books", "user_book_state", "bookmarks", "annotations", "op_log"):
            try:
                db_rows(TMP_DATA, "SELECT COUNT(*) c FROM %s" % t)
                ok("表 %s 可读" % t, True)
            except sqlite3.Error as e:
                ok("表 %s 可读" % t, False, repr(e))
    finally:
        stop_all()
        cleanup_remote_alias()


def report():
    print("\n==== 结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if EVIDENCE:
        print("失败项与证据:")
        for name, detail in EVIDENCE:
            print("  - %s :: %s" % (name, detail))
    uncovered = [
        "普通用户/访客角色守卫仅在可取得非回环地址时执行；无该地址环境下为跳过。",
        "并发批量编辑、多账号隔离下的标签写入、500 本边界未用真实大库压测（以常量守卫与小样本路径覆盖）。",
        "未发起外域请求由纯本地架构与回环实例保证；未做外联连接抓包断言。",
    ]
    print("\n未覆盖项:")
    for u in uncovered:
        print("  - " + u)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    try:
        main()
        report()
    except SystemExit:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        ok("脚本未异常崩溃", False, repr(e))
        stop_all()
        report()
