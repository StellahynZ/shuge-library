#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v47 回归：USB 投递文件夹 + 默认关闭的文件夹监听（shuge_inbox，端口 18827）。

用法:
    python3 scripts/regression_v47_inbox_folder.py

覆盖:
  1) 静态约束：模块源码不含出站网络客户端库 / 外域 URL / socket；
  2) 默认关闭：GET /api/inbox/folder/state 返回 enabled=false、running=false、默认目录；
  3) 配置：指定目录自动创建；拒绝书库内部目录 / 系统盘根目录；间隔秒夹紧；
  4) 权限：访客 / 非管理员 / 非本机修改配置被拒（进程内 FakeHandler 直测）；
  5) 手动扫描：两轮稳定性判定后 TXT 进入 pending、源文件离开收件目录；
     坏魔数 / 重复内容记 rejected 且源文件不动；
  6) 关闭监听后不再自动接手；手动扫描在关闭状态下仍可用；
  7) watch.json 落盘、recent_added 字段、不覆盖队列文件；
  8) 复跑 v41 不在本脚本内（由收尾流程统一执行）。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18827，可用 SHUGE_V47_PORT 覆盖），不访问外网；
  - 退出码 0 仅当全部通过。
"""
import sys, os, json, time, subprocess, tempfile, zipfile, shutil
import urllib.request, urllib.error

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V47_PORT", "18827"))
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


class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.cookies = {}
        self.csrf = ""

    def req(self, method, path, body=None, csrf=True, raw=None, ctype="application/json"):
        h = {"Accept": "*/*", "Sec-Fetch-Site": "same-origin", "Origin": self.base}
        if self.csrf and csrf:
            h["X-CSRF-Token"] = self.csrf
        if self.cookies:
            h["Cookie"] = "; ".join("%s=%s" % (k, v) for k, v in self.cookies.items())
        data = None
        if raw is not None:
            data = raw
            h["Content-Type"] = ctype
        elif body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            h["Content-Type"] = ctype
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
    import signal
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


def make_txt(path, text="文件夹监听同步测试正文，包含中文内容与 English 12345。"):
    with open(path, "wb") as f:
        f.write(text.encode("utf-8"))


def make_bad_epub(path, text="这不是有效的 EPUB，缺少 ZIP 包文件头"):
    with open(path, "wb") as f:
        f.write(text.encode("utf-8"))


def main():
    print("临时目录: %s" % tempfile.gettempdir())

    # ---------- 1. 静态约束 ----------
    src = open(os.path.join(REPO, "shuge_inbox.py"), encoding="utf-8").read()
    banned = ["urllib.request", "requests", "httpx", "aiohttp", "http.client",
              "urlopen", "urlretrieve", "ftplib", "smtplib", "websocket", "paramiko", "boto3"]
    hits = [b for b in banned if b in src]
    ok("投递箱模块无出站网络客户端库", not hits, hits)
    ext_url = [u for u in ("http://", "https://") if u in src]
    ok("投递箱模块无外域 URL 字面量", not ext_url, ext_url)
    ok("投递箱模块未引入 socket 模块", "import socket" not in src)

    tmp = tempfile.mkdtemp(prefix="shuge_v47_")
    try:
        lib = os.path.join(tmp, "library")
        data = os.path.join(tmp, "data")
        os.makedirs(lib, exist_ok=True)
        os.makedirs(data, exist_ok=True)
        start_instance(PORT, lib, data, tmp)
        admin = Client("http://127.0.0.1:%d" % PORT)
        st, bb = admin.req("GET", "/api/bootstrap", csrf=False)
        boot = jget(bb)
        admin.csrf = (boot.get("auth") or {}).get("csrf") or ""
        ok("取到本机管理员 CSRF", bool(admin.csrf))

        # ---------- 2. 默认关闭 ----------
        st, bb = admin.req("GET", "/api/inbox/folder/state", csrf=False)
        j = jget(bb)
        ok("默认监听关闭", st == 200 and j.get("enabled") is False, (st, j))
        ok("默认未运行后台线程", j.get("running") is False, j)
        ok("默认间隔 3 秒", j.get("interval_sec") == 3, j)
        ok("默认目录指向 data/投递箱收件目录",
           j.get("resolved_dir", "").endswith("投递箱收件目录"), j.get("resolved_dir"))
        ok("state 带 last_result / recent_added",
           isinstance(j.get("last_result"), dict) and isinstance(j.get("recent_added"), list), j)

        # ---------- 3. 配置：指定目录（自动创建） ----------
        inbox_dir = os.path.join(tmp, "收件目录")
        st, bb = admin.req("POST", "/api/inbox/folder/config",
                           {"enabled": False, "dir": inbox_dir, "interval_sec": 3})
        j = jget(bb)
        ok("保存收件目录配置成功", st == 200 and j.get("ok") is True, (st, j))
        ok("目录已自动创建", os.path.isdir(inbox_dir), inbox_dir)
        st, bb = admin.req("GET", "/api/inbox/folder/state", csrf=False)
        j = jget(bb)
        ok("state 解析到指定目录", j.get("resolved_dir") == inbox_dir, j)
        ok("state 仍为关闭", j.get("enabled") is False and j.get("running") is False, j)

        # 拒绝书库内部目录
        st, bb = admin.req("POST", "/api/inbox/folder/config", {"dir": lib})
        j = jget(bb)
        ok("拒绝书库内部目录（400）", st == 400 and "书库" in str(j.get("error") or ""), (st, j))

        # 拒绝系统盘根目录
        st, bb = admin.req("POST", "/api/inbox/folder/config", {"dir": "/"})
        j = jget(bb)
        ok("拒绝系统盘根目录（400）", st == 400 and "根目录" in str(j.get("error") or ""), (st, j))

        # 间隔秒夹紧到 1–30
        st, bb = admin.req("POST", "/api/inbox/folder/config",
                           {"dir": inbox_dir, "interval_sec": 999})
        j = jget(bb)
        ok("间隔秒夹紧到 30", st == 200 and j.get("state", {}).get("interval_sec") == 30, (st, j))
        st, bb = admin.req("POST", "/api/inbox/folder/config",
                           {"dir": inbox_dir, "interval_sec": -5})
        j = jget(bb)
        ok("间隔秒夹紧到 1", st == 200 and j.get("state", {}).get("interval_sec") == 1, (st, j))

        # ---------- 4. 权限：进程内 FakeHandler 直测 ----------
        _guard_tests(admin, lib, data)

        # ---------- 5. 手动扫描：两轮稳定性后接手 TXT ----------
        txt1 = os.path.join(inbox_dir, "手机同步小说.txt")
        make_txt(txt1)
        st, bb = admin.req("POST", "/api/inbox/folder/scan", {})
        j = jget(bb)
        ok("第一轮扫描：候选登记，暂不接手",
           st == 200 and j.get("result", {}).get("added") == 0, (st, j))
        ok("第一轮后源文件仍在", os.path.isfile(txt1), txt1)
        st, bb = admin.req("POST", "/api/inbox/folder/scan", {})
        j = jget(bb)
        ok("第二轮扫描：TXT 进入投递箱",
           st == 200 and j.get("result", {}).get("added") == 1, (st, j))
        ok("接手后源文件离开收件目录", not os.path.exists(txt1), txt1)

        st, bb = admin.req("GET", "/api/inbox/queue", csrf=False)
        q = jget(bb)
        ok("队列有 1 条文件夹来源待处理", q.get("count") == 1, q)
        it = (q.get("items") or [{}])[0]
        ok("条目 source=folder、pending、origin_name 保留",
           it.get("source") == "folder" and it.get("status") == "pending" and
           it.get("origin_name") == "手机同步小说.txt", it)
        ok("条目识别为 book 类型", it.get("kind") == "book", it)

        st, bb = admin.req("GET", "/api/inbox/folder/state", csrf=False)
        j = jget(bb)
        ra = j.get("recent_added", [])
        ok("recent_added 记录新接手条目",
           len(ra) == 1 and ra[0].get("name") and ra[0].get("item_id") and ra[0].get("at"), ra)

        # ---------- 6. 坏魔数：记 rejected，源文件不动 ----------
        bad = os.path.join(inbox_dir, "损坏.epub")
        make_bad_epub(bad)
        admin.req("POST", "/api/inbox/folder/scan", {})
        st, bb = admin.req("POST", "/api/inbox/folder/scan", {})
        j = jget(bb)
        ok("坏魔数 EPUB 被拒", j.get("result", {}).get("rejected") == 1, (st, j))
        ok("坏魔数源文件保留在收件目录", os.path.isfile(bad), bad)

        # 重复内容：与第一条 TXT 同内容，应判重，源文件不动
        dup = os.path.join(inbox_dir, "小说副本.txt")
        make_txt(dup)
        admin.req("POST", "/api/inbox/folder/scan", {})
        st, bb = admin.req("POST", "/api/inbox/folder/scan", {})
        j = jget(bb)
        ok("重复内容记为重复文件", j.get("result", {}).get("rejected") == 1, (st, j))
        ok("重复文件源文件保留在收件目录", os.path.isfile(dup), dup)

        st, bb = admin.req("GET", "/api/inbox/state", csrf=False)
        rej = jget(bb).get("rejected", [])
        ok("拒绝诊断含文件夹来源条目",
           any(x.get("source") == "folder" for x in rej), rej[:3])
        ok("拒绝诊断记录重复文件", any("重复文件" in str(x.get("reason", "")) for x in rej), rej)

        # ---------- 7. 关闭监听后不再自动接手 ----------
        st, bb = admin.req("POST", "/api/inbox/folder/config", {"enabled": False})
        j = jget(bb)
        ok("关闭监听成功", st == 200 and j.get("state", {}).get("enabled") is False, (st, j))
        st, bb = admin.req("GET", "/api/inbox/folder/state", csrf=False)
        j = jget(bb)
        ok("关闭后后台线程停止", j.get("running") is False, j)

        delayed = os.path.join(inbox_dir, "延迟接收.txt")
        make_txt(delayed, "关闭监听后延迟接手的唯一正文，编号 9527。")
        time.sleep(2.0)  # 等待一个以上轮询周期，线程应已停止
        ok("关闭后未自动接手新文件", os.path.isfile(delayed), delayed)

        # 关闭状态下手动扫描仍可用
        admin.req("POST", "/api/inbox/folder/scan", {})
        st, bb = admin.req("POST", "/api/inbox/folder/scan", {})
        j = jget(bb)
        ok("关闭状态手动扫描仍可接手", j.get("result", {}).get("added") == 1, (st, j))
        ok("手动扫描后源文件离开收件目录", not os.path.exists(delayed), delayed)

        # ---------- 8. 开启监听线程 ----------
        st, bb = admin.req("POST", "/api/inbox/folder/config",
                           {"enabled": True, "interval_sec": 1})
        j = jget(bb)
        ok("开启监听成功", st == 200 and j.get("state", {}).get("enabled") is True, (st, j))
        st, bb = admin.req("GET", "/api/inbox/folder/state", csrf=False)
        j = jget(bb)
        ok("开启后后台线程运行中", j.get("running") is True, j)

        # watch.json 落盘
        wpath = os.path.join(data, "inbox", "watch.json")
        ok("watch.json 已落盘", os.path.isfile(wpath), wpath)
        if os.path.isfile(wpath):
            wj = json.load(open(wpath, encoding="utf-8"))
            ok("watch.json 结构合法",
               isinstance(wj.get("enabled"), bool) and "interval_sec" in wj
               and "last_result" in wj, list(wj.keys()))

        # 队列文件不覆盖：第二条 TXT 接手后 files 目录存在两条队列文件
        files_dir = os.path.join(data, "inbox", "files")
        on_disk = [f for f in os.listdir(files_dir) if not f.endswith(".tmp")]
        ok("接手文件均落在投递箱 files 目录", len(on_disk) >= 2, on_disk)
    finally:
        stop_all()
        shutil.rmtree(tmp, ignore_errors=True)

    _summary()
    return 1 if FAIL else 0


def _guard_tests(admin, lib, data):
    """进程内直测：访客 / 非管理员 / 非本机改配置被拒。"""
    import shuge_inbox

    class FakeHandler:
        def __init__(self, role, local):
            self.role = role
            self._local = local
            self.sent = []

        def _client_is_this_machine(self):
            return self._local

        def send_bytes(self, data, ctype, code=200, **kw):
            self.sent.append((code, data))

        def send_json(self, obj, code=200):
            self.sent.append((code, obj))

    # 兜底一个最小 CORE（守卫在使用 CORE 前就应返回）
    class _Core:
        DATA_DIR = data
        LIB_DIR = lib
    shuge_inbox.CORE = _Core()

    cases = [
        ("guest", True, "访客不能修改"),
        ("member", True, "非管理员不能修改"),
        ("admin", False, "非本机不能修改"),
    ]
    for role, local, label in cases:
        h = FakeHandler(role, local)
        r = shuge_inbox._api_folder_config(h, {"enabled": True})
        code = h.sent[0][0] if h.sent else None
        ok("权限拒绝：%s" % label, r is True and code == 403, (role, local, code))


def _summary():
    print("\n==== v47 回归结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if FAIL:
        print("失败项: " + ", ".join(FAIL))


if __name__ == "__main__":
    sys.exit(main())
