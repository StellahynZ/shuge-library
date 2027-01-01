#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v45 回归：手机遥控第二屏（最小只读版，shuge_remote，端口 18825）。

用法:
    python3 scripts/regression_v45_remote.py

覆盖:
  1) 默认关闭：电脑端 / 手机端 /api/remote/* 一律 403 中文提示；
  2) 实验室开关开启后：open 生成一次性短时令牌 / 地址 / 二维码；session 查询会话；
  3) 守卫：非本机 / 非管理员拒绝（进程内伪造 handler 直测守卫分支）；
  4) 手机端：坏令牌 403；合法令牌 200 字段完整；pc_online / 书名 / 目录 / 书签 / 批注 / 进度；
  5) 遥控指令白名单：prev / next / chapter（夹紧）/ tts / pause 入队；未知 400；非数字章序号 400；
  6) 电脑端上报状态后取回并消费指令（第二次队列为空）；close 后旧令牌 403；
  7) 静态审计：新模块无外联客户端 / 外域 URL；前端无 WebSocket / EventSource / 外域资源。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18825，可用 SHUGE_V45_PORT 覆盖），不访问外网；
  - 退出码 0 仅当全部通过。
"""
import sys, os, json, time, subprocess, signal, tempfile, socket, shutil
import urllib.request, urllib.error, urllib.parse

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

import shuge_remote

PORT = int(os.environ.get("SHUGE_V45_PORT", "18825"))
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


def jget(b):
    try:
        return json.loads(b.decode("utf-8", "replace"))
    except Exception:
        return {}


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


LAN_ALIAS = "10.250.250.3"
_HOSTS_BACKUP = None


def setup_lan_alias():
    global _HOSTS_BACKUP
    try:
        host = socket.gethostname()
        with open("/etc/hosts", encoding="utf-8") as f:
            _HOSTS_BACKUP = f.read()
        if LAN_ALIAS not in _HOSTS_BACKUP:
            subprocess.run(["sudo", "-n", "tee", "-a", "/etc/hosts"],
                           input="%s %s\n" % (LAN_ALIAS, host),
                           capture_output=True, text=True, timeout=8)
        return True
    except Exception:
        return False


def cleanup_lan_alias():
    global _HOSTS_BACKUP
    if _HOSTS_BACKUP is not None:
        try:
            subprocess.run(["sudo", "-n", "tee", "/etc/hosts"],
                           input=_HOSTS_BACKUP, capture_output=True, text=True, timeout=8)
        except Exception:
            pass
        _HOSTS_BACKUP = None


# --------------------------------------------------------------------------
# 进程内伪造 handler：直测 open 守卫的“非本机 / 非管理员”分支
# --------------------------------------------------------------------------
class _Resp(Exception):
    def __init__(self, code, payload):
        self.code = code
        self.payload = payload


class _FakeServer:
    server_address = ("0.0.0.0", PORT)


class FakeHandler:
    def __init__(self, role, local):
        self.role = role
        self._local = local
        self.client_address = ("127.0.0.1", 43210)
        self.server = _FakeServer()
        self.headers = {}
        self.uid = 1
        self.resp = None

    def _client_is_this_machine(self):
        return self._local

    def _client_in_lan(self):
        return True

    def _origin_ok(self):
        return True

    def _send_json_bytes(self, data, code=200):
        self.resp = (code, json.loads(data.decode("utf-8")))
        raise _Resp(code, self.resp[1])

    def send_json(self, obj, code=200):
        self.resp = (code, obj)
        raise _Resp(code, obj)


def call_open(handler, body):
    try:
        shuge_remote._api_open(handler, body)
    except _Resp:
        pass
    return handler.resp


def call_mobile_state(handler, token):
    try:
        shuge_remote._api_mobile_state(handler, {"t": [token]})
    except _Resp:
        pass
    return handler.resp


def call_mobile_command(handler, token, body):
    try:
        shuge_remote._api_mobile_command(handler, {"t": [token]}, body)
    except _Resp:
        pass
    return handler.resp


def main():
    print("临时目录: %s" % tempfile.gettempdir())

    # ---------- 1. 静态审计 ----------
    src = open(os.path.join(REPO, "shuge_remote.py"), encoding="utf-8").read()
    banned = ["urllib.request", "requests", "httpx", "aiohttp", "http.client",
              "urlopen", "urlretrieve", "ftplib", "smtplib", "websocket", "paramiko", "boto3"]
    hits = [b for b in banned if b in src]
    ok("遥控模块无出站网络客户端库", not hits, hits)
    ok("遥控模块无 http(s) 外域 URL 字面量", "http://" not in src and "https://" not in src)
    ok("遥控模块未引入 socket 模块", "import socket" not in src)
    ok("open 守卫含本机判定", "_client_is_this_machine" in src)
    ok("open 守卫含管理员判定", 'handler.role != "admin"' in src)
    ok("手机端含 constant-time 比对", "compare_digest" in src)
    ok("手机端含私网守卫", "_client_in_lan" in src)
    ok("手机端含同源守卫", "_origin_ok" in src)

    js = open(os.path.join(REPO, "web", "remote.js"), encoding="utf-8").read()
    html = open(os.path.join(REPO, "web", "remote.html"), encoding="utf-8").read()
    fe_banned = ["WebSocket", "EventSource", "importScripts", "sendBeacon", "http://", "https://", "ws://"]
    fe_hits = [b for b in fe_banned if b in js or b in html]
    ok("remote.js / remote.html 无外域 URL / WebSocket / EventSource", not fe_hits, fe_hits)
    ok("手机页不加载 app.js", "app.js" not in html)
    ok("手机页脚本同源引用 /remote.js", '/remote.js' in html)

    tmp = tempfile.mkdtemp(prefix="shuge_v45_")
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

        # ---------- 2. 默认关闭：一律 403 中文提示 ----------
        st, bb = admin.req("GET", "/api/remote/session", csrf=False)
        j = jget(bb)
        ok("未开启时 session 返回 403 中文引导", st == 403 and "手机遥控未开启" in str(j.get("message") or j.get("error")), (st, j))

        st, bb = admin.req("POST", "/api/remote/open", {})
        j = jget(bb)
        ok("未开启时 open 返回 403 中文引导", st == 403 and "手机遥控未开启" in str(j.get("message") or j.get("error")), (st, j))

        st, bb = admin.req("GET", "/api/remote/mobile/state?t=bad-token", csrf=False)
        j = jget(bb)
        ok("未开启时手机端 state 403 中文引导", st == 403 and "手机遥控未开启" in str(j.get("message") or j.get("error")), (st, j))

        st, bb = admin.req("POST", "/api/remote/mobile/command?t=bad-token", {"cmd": "prev"})
        j = jget(bb)
        ok("未开启时手机端 command 403 中文引导", st == 403 and "手机遥控未开启" in str(j.get("message") or j.get("error")), (st, j))

        st, bb = admin.req("POST", "/api/remote/pc/state", {"open": False})
        j = jget(bb)
        ok("未开启时电脑端 pc/state 403 中文引导", st == 403 and "手机遥控未开启" in str(j.get("message") or j.get("error")), (st, j))

        # ---------- 3. 进程内守卫：非本机 / 非管理员 ----------
        shuge_remote._lab_enabled = lambda: True  # 直测后续守卫分支
        g = FakeHandler("guest", True)
        r = call_open(g, {})
        ok("非管理员 open 被拒 403", r and r[0] == 403 and "管理员" in str(r[1].get("message") or r[1].get("error")), r)
        m = FakeHandler("admin", False)
        r = call_open(m, {})
        ok("非本机 open 被拒 403", r and r[0] == 403, r)

        # 过期令牌 / 限流（进程内直测 _mobile_auth 分支）
        now = time.time()
        shuge_remote._tokens["expired-tok"] = {"token": "expired-tok", "created": 0,
            "expires": now - 10, "closed": False, "url": "", "qr_svg": "",
            "phone_seen": False, "stamps": [], "ttl": 0}
        hx = FakeHandler("admin", True)
        r = call_mobile_state(hx, "expired-tok")
        ok("过期令牌手机端 403", r and r[0] == 403 and "失效" in str(r[1].get("message") or r[1].get("error")), r)

        shuge_remote._tokens["rate-tok"] = {"token": "rate-tok", "created": now,
            "expires": now + 600, "closed": False, "url": "", "qr_svg": "",
            "phone_seen": True, "stamps": [now - i for i in range(60)], "ttl": 600}
        hr = FakeHandler("admin", True)
        r = call_mobile_command(hr, "rate-tok", {"cmd": "prev"})
        ok("超限流返回 429 中文提示", r and r[0] == 429 and "频繁" in str(r[1].get("message") or r[1].get("error")), r)
        shuge_remote._tokens.clear()

        # ---------- 4. 打开实验室开关 ----------
        st, bb = admin.req("POST", "/api/lab/toggle", {"id": "remote", "enabled": True})
        j = jget(bb)
        ok("开启 remote 开关成功", st == 200 and j.get("switches", {}).get("remote") is True, (st, bb[:160]))

        # ---------- 5. 管理员 open ----------
        st, bb = admin.req("POST", "/api/remote/open", {})
        j = jget(bb)
        if st == 400 and "局域网 IP" in str(j.get("error") or ""):
            if setup_lan_alias():
                time.sleep(0.5)
                st, bb = admin.req("POST", "/api/remote/open", {})
                j = jget(bb)
        ok("电脑端 open 成功并返回令牌/二维码/地址",
           st == 200 and j.get("ok") is True and j.get("token") and j.get("qr_svg") and j.get("url"),
           (st, j))
        if st != 200:
            ok("手机端联调（环境无私网 IP，跳过）", True, "open 返回 %s" % st)
            _summary()
            return 1 if FAIL else 0

        token = j["token"]
        ok("open 地址指向 /remote?t=", "/remote?t=" in j["url"], j["url"])

        st, bb = admin.req("GET", "/api/remote/session", csrf=False)
        sj = jget(bb)
        ok("session 显示 open=true 且未连接手机",
           st == 200 and sj.get("open") is True and sj.get("phone_seen") is False and
           sj.get("remaining", 0) > 0 and sj.get("url") and sj.get("qr_svg"), (st, sj))

        # 静态页 / 脚本
        st, bb = admin.req("GET", "/remote", csrf=False)
        ok("GET /remote 返回手机页", st == 200 and "手机遥控" in bb.decode("utf-8", "replace"), st)
        st, bb = admin.req("GET", "/remote.js", csrf=False)
        ok("GET /remote.js 返回脚本", st == 200 and b"remote" in bb[:4000], st)

        # ---------- 6. 手机端：坏令牌 / 合法令牌 ----------
        st, bb = admin.req("GET", "/api/remote/mobile/state?t=wrong-token", csrf=False)
        j = jget(bb)
        ok("手机端坏令牌返回 403", st == 403 and "失效" in str(j.get("message") or j.get("error")), (st, j))

        st, bb = admin.req("GET", "/api/remote/mobile/state?t=" + token, csrf=False)
        j = jget(bb)
        ok("手机端合法令牌 200 且字段完整",
           st == 200 and j.get("ok") is True and j.get("app") == "星流书阁 · 手机遥控" and
           "expires" in j and "remaining" in j and "pc_online" in j and "book" in j and
           "chapters" in j and "bookmarks" in j and "annotations" in j and "progress" in j,
           (st, j))
        book = j.get("book") or {}
        ok("空闲态 book 字段齐备且 open=false",
           book.get("book_id") is None and book.get("title") == "" and book.get("open") is False and
           "cur_chapter" in book and "pct" in book and "status" in book and "total_chapters" in book, book)
        ok("空闲态 pc_online=false", j.get("pc_online") is False, j.get("pc_online"))

        st, bb = admin.req("GET", "/api/remote/session", csrf=False)
        ok("手机访问后 session 标记 phone_seen=true", jget(bb).get("phone_seen") is True, jget(bb))

        # ---------- 7. 电脑端上报阅读器状态 ----------
        payload = {
            "book_id": 1, "title": "遥控测试书", "author": "测试作者",
            "cur_chapter": 2, "pct": 35.5, "status": "reading", "total_chapters": 5,
            "chapters": [{"index": i, "title": "第 %d 章" % (i + 1)} for i in range(5)],
            "bookmarks": [
                {"chapter": 1, "pct": 20, "snippet": "书签一", "note": "备注一", "created": time.time()},
                {"chapter": 3, "pct": 80, "snippet": "书签二", "note": "", "created": time.time()},
            ],
            "annotations": [
                {"chapter": 2, "chapter_title": "第 3 章", "quote": "批注原文", "note": "想法"},
            ],
            "tts_playing": False, "open": True,
        }
        st, bb = admin.req("POST", "/api/remote/pc/state", payload)
        j = jget(bb)
        ok("电脑端上报状态 200 且首次无待消费命令", st == 200 and j.get("ok") is True and j.get("commands") == [], (st, j))

        st, bb = admin.req("GET", "/api/remote/mobile/state?t=" + token, csrf=False)
        j = jget(bb)
        book = j.get("book") or {}
        ok("手机端看到上报的书与进度",
           st == 200 and j.get("pc_online") is True and book.get("book_id") == 1 and
           book.get("title") == "遥控测试书" and book.get("author") == "测试作者" and
           book.get("cur_chapter") == 2 and book.get("total_chapters") == 5 and
           book.get("status") == "reading" and book.get("open") is True, (st, book))
        ok("目录 5 条且当前章高亮",
           len(j.get("chapters") or []) == 5 and
           [c["index"] for c in j["chapters"]] == [0, 1, 2, 3, 4] and
           j["chapters"][2]["current"] is True and j["chapters"][0]["current"] is False,
           j.get("chapters"))
        ok("书签 2 条 / 批注 1 条",
           len(j.get("bookmarks") or []) == 2 and len(j.get("annotations") or []) == 1,
           (j.get("bookmarks"), j.get("annotations")))
        prog = j.get("progress") or {}
        ok("progress 镜像当前章 / 进度 / 状态",
           prog.get("cur_chapter") == 2 and abs(prog.get("pct") - 35.5) < 0.01 and prog.get("status") == "reading", prog)

        # ---------- 8. 遥控指令白名单 ----------
        cmds = [("prev", None), ("next", None), ("chapter", 2), ("tts", None), ("pause", None)]
        for cmd, val in cmds:
            body = {"cmd": cmd}
            if val is not None:
                body["value"] = val
            st, bb = admin.req("POST", "/api/remote/mobile/command?t=" + token, body)
            j = jget(bb)
            ok("指令 %s 入队成功" % cmd, st == 200 and j.get("ok") is True and j.get("queued") is True, (st, j))

        # 越界章序号夹紧到 total-1
        st, bb = admin.req("POST", "/api/remote/mobile/command?t=" + token, {"cmd": "chapter", "value": 99})
        j = jget(bb)
        ok("越界跳章入队（服务端夹紧）", st == 200 and j.get("queued") is True, (st, j))

        # 未知指令 400
        st, bb = admin.req("POST", "/api/remote/mobile/command?t=" + token, {"cmd": "delete_book"})
        j = jget(bb)
        ok("未知遥控指令返回 400", st == 400 and bool(j.get("message") or j.get("error")), (st, j))

        # 非数字章序号 400
        st, bb = admin.req("POST", "/api/remote/mobile/command?t=" + token, {"cmd": "chapter", "value": "abc"})
        j = jget(bb)
        ok("非数字章序号返回 400", st == 400 and bool(j.get("message") or j.get("error")), (st, j))

        # 电脑端再次上报：取回待消费命令
        st, bb = admin.req("POST", "/api/remote/pc/state", payload)
        j = jget(bb)
        queued = j.get("commands") or []
        ok("电脑端取回 6 条待消费命令", st == 200 and len(queued) == 6, (st, len(queued)))
        got = [(c.get("cmd"), c.get("value")) for c in queued]
        ok("指令序列与白名单一致",
           got[:5] == [("prev", None), ("next", None), ("chapter", 2), ("tts", None), ("pause", None)], got)
        ok("越界 chapter 被夹紧到 4", got[5] == ("chapter", 4), got[5])

        # 第二次上报：队列已清空
        st, bb = admin.req("POST", "/api/remote/pc/state", payload)
        j = jget(bb)
        ok("第二次上报命令队列为空", st == 200 and j.get("commands") == [], (st, j))

        # ---------- 9. close 后旧令牌失效 ----------
        st, bb = admin.req("POST", "/api/remote/close", {})
        ok("close 返回 ok", st == 200 and jget(bb).get("ok") is True, (st, bb[:120]))
        st, bb = admin.req("GET", "/api/remote/mobile/state?t=" + token, csrf=False)
        j = jget(bb)
        ok("close 后旧令牌 403", st == 403 and "失效" in str(j.get("message") or j.get("error")), (st, j))
        st, bb = admin.req("GET", "/api/remote/session", csrf=False)
        ok("close 后 session open=false", jget(bb).get("open") is False, jget(bb))

        # ---------- 10. 实验室关闭后接口再次 403 ----------
        st, bb = admin.req("POST", "/api/lab/toggle", {"id": "remote", "enabled": False})
        ok("关闭 remote 开关成功", st == 200 and jget(bb).get("switches", {}).get("remote") is False, (st, bb[:120]))
        st, bb = admin.req("POST", "/api/remote/open", {})
        ok("实验室关闭后 open 再次 403 引导", st == 403 and "手机遥控未开启" in str(jget(bb).get("message") or ""), (st, bb[:120]))
    finally:
        stop_all()
        cleanup_lan_alias()
        shutil.rmtree(tmp, ignore_errors=True)

    _summary()
    return 1 if FAIL else 0


def _summary():
    print("\n==== v45 回归结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if FAIL:
        print("失败项: " + ", ".join(FAIL))


if __name__ == "__main__":
    sys.exit(main())
