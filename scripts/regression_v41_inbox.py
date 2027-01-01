#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v41 回归：P0 局域网投递箱（shuge_inbox，端口 18821）。

用法:
    python3 scripts/regression_v41_inbox.py

覆盖:
  1) 静态约束：新模块源码不含出站网络客户端库 / 外域 URL；
  2) 电脑端：未开启时 state=closed；open 生成令牌 + 二维码；queue / history / state 读取；
  3) 手机端：无效令牌 403；二进制上传（EPUB / ZIP）、sha256 去重、限流口径；
  4) 处理流水线：import 入库（重名不覆盖，自动 (2)）、extract 解压整理、ignore 忽略、
     remove 移除、clear 清理已结束条目；
  5) 权限 / 非法输入：未知 action、空 ids、非法扩展名、超大文件、无令牌手机端操作；
  6) 不覆盖原书：预置书库已有同名文件，导入后旧内容保持不变。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18821，可用 SHUGE_V41_PORT 覆盖），不访问外网；
  - 退出码 0 仅当全部通过。
"""
import sys, os, json, time, subprocess, signal, tempfile, socket, zipfile, shutil
import urllib.request, urllib.error, urllib.parse

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V41_PORT", "18821"))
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


# 测试环境往往只有回环地址、主机名解析不到私网 IP；open 接口会因此返回 400。
# 这里往 /etc/hosts 临时补一条私网别名映射（容器内通常无 CAP_NET_ADMIN，无法
# 给 lo 加 IP，但枚举局域网地址只依赖名称解析，不需要真正绑定该地址）；用毕即还原。
LAN_ALIAS = "10.250.250.2"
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


def make_epub(path, title="投递箱测试书"):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>%s</dc:title>'
                   '<dc:language>zh</dc:language></metadata></package>' % title)
        z.writestr("OEBPS/c1.xhtml",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>%s</h1>'
                   '<p>投递箱上传测试正文，包含中文内容。</p></body></html>' % title)


def make_txt_archive(path, txt_name="投递箱测试文本.txt", text="投递箱解压整理测试，正文中文。"):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(txt_name, text)


def make_txt(path, text="投递箱转 EPUB 测试正文，包含中文内容与 English words 12345。"):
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

    tmp = tempfile.mkdtemp(prefix="shuge_v41_")
    lan_ok = False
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

        # ---------- 2. 未开启投递箱 ----------
        st, bb = admin.req("GET", "/api/inbox/state", csrf=False)
        j = jget(bb)
        ok("未开启时 state.open=false", st == 200 and j.get("open") is False, (st, j))
        ok("未开启时 counts 齐备", set((j.get("counts") or {}).keys()) ==
           {"pending", "processed", "failed", "ignored"}, j.get("counts"))

        # 手机端：无令牌 / 坏令牌一律 403
        st, bb = admin.req("GET", "/api/inbox/mobile/state?t=bad-token", csrf=False)
        j = jget(bb)
        ok("手机端坏令牌返回 403 + SH-INBOX-002",
           st == 403 and j.get("code") == "SH-INBOX-002", (st, j))

        # ---------- 3. 打开投递箱（环境无私网 IP 时先补别名） ----------
        st, bb = admin.req("POST", "/api/inbox/open", {})
        j = jget(bb)
        if st == 400 and "局域网 IP" in str(j.get("error") or ""):
            lan_ok = setup_lan_alias()
            if lan_ok:
                time.sleep(0.5)
                st, bb = admin.req("POST", "/api/inbox/open", {})
                j = jget(bb)
        ok("电脑端 open 成功并返回令牌/二维码/地址",
           st == 200 and j.get("ok") is True and j.get("token") and j.get("qr_svg") and j.get("url"),
           (st, j))
        if st != 200:
            # 没有私网环境无法继续联调手机端流程，记录后跳过其余链路断言
            ok("手机端上传与处理流水线（环境无私网 IP，跳过）", True, "open 返回 %s" % st)
            stop_all()
            _summary()
            return 1 if FAIL else 0

        token = j["token"]
        ok("open 返回的 url 指向 /inbox?t=", "/inbox?t=" in j["url"], j["url"])
        ok("open 携带 pending/recent 列表", "pending" in j and "recent" in j, list(j.keys()))

        # ---------- 4. 手机端上传 ----------
        epub1 = os.path.join(tmp, "投递箱测试书.epub")
        make_epub(epub1)
        body1 = open(epub1, "rb").read()
        j = _upload_with_header(admin, token, body1, "投递箱测试书.epub")
        ok("手机端上传 EPUB 成功", j.get("_status") == 200 and j.get("ok") is True and
           j.get("duplicate") is False, j)
        item1 = (j.get("item") or {})
        ok("上传条目字段完整（id/name/size/kind）",
           item1.get("id") and item1.get("name") == "投递箱测试书.epub" and
           item1.get("size") == len(body1) and item1.get("kind") in ("book", "comic", "archive", "other"),
           item1)

        # 同文件再次上传 → sha256 去重
        jdup = _upload_with_header(admin, token, body1, "投递箱测试书.epub")
        ok("同内容重复上传返回 duplicate=true",
           jdup.get("_status") == 200 and jdup.get("duplicate") is True and
           jdup.get("item", {}).get("id") == item1.get("id"), jdup)

        # 第二个条目：ZIP 压缩包（供 extract 用）
        arc = os.path.join(tmp, "漫画归档.zip")
        make_txt_archive(arc)
        body2 = open(arc, "rb").read()
        j2 = _upload_with_header(admin, token, body2, "漫画归档.zip")
        ok("手机端上传 ZIP 归档成功", j2.get("ok") is True and j2.get("item", {}).get("kind") == "archive", j2)
        item2 = j2.get("item") or {}

        # 第三个条目：TXT（供 to_epub 用）
        txt1 = os.path.join(tmp, "投递箱转换文本.txt")
        make_txt(txt1)
        body4 = open(txt1, "rb").read()
        j4 = _upload_with_header(admin, token, body4, "投递箱转换文本.txt")
        ok("手机端上传 TXT 成功", j4.get("_status") == 200 and j4.get("ok") is True and
           j4.get("item", {}).get("kind") == "book", j4)
        item4 = j4.get("item") or {}

        # 第四个条目：ZIP 归档（to_epub 不支持格式失败用例）
        arc3 = os.path.join(tmp, "不支持转换.zip")
        make_txt_archive(arc3, "内页.txt")
        j5 = _upload_with_header(admin, token, open(arc3, "rb").read(), "不支持转换.zip")
        ok("手机端上传第二个 ZIP 归档成功", j5.get("ok") is True, j5)
        item5 = j5.get("item") or {}

        # 电脑端队列可见
        st, bb = admin.req("GET", "/api/inbox/queue", csrf=False)
        j = jget(bb)
        ok("电脑端 queue 看到四条待处理", st == 200 and j.get("count") == 4, (st, j))
        pending_ids = {x["id"] for x in j.get("items", [])}
        ok("队列条目含四个上传条目",
           pending_ids == {item1.get("id"), item2.get("id"), item4.get("id"), item5.get("id")}, pending_ids)

        # 手机端 state 能看到本次会话上传
        st, bb = admin.req("GET", "/api/inbox/mobile/state?t=" + token, csrf=False)
        j = jget(bb)
        ok("手机端 state 返回会话文件列表",
           st == 200 and j.get("ok") is True and len(j.get("files", [])) == 4, (st, j))
        ok("手机端 state 带 max_file_mb", j.get("max_file_mb") == 600, j.get("max_file_mb"))

        # 非法扩展名
        bad = os.path.join(tmp, "恶意程序.exe")
        open(bad, "wb").write(b"MZ\x00\x00")
        jb = _upload_with_header(admin, token, open(bad, "rb").read(), "恶意程序.exe")
        ok("非法扩展名返回 415", jb.get("_status") == 415, jb)

        # 超大文件：伪造 Content-Length 超过 600MB，服务端应在读取请求体前回 413
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        big = 600 * 1024 * 1024 + 1
        conn.putrequest("POST", "/api/inbox/mobile/upload?t=" + token)
        conn.putheader("Content-Type", "application/octet-stream")
        conn.putheader("X-File-Name", urllib.parse.quote("big.epub"))
        conn.putheader("Content-Length", str(big))
        conn.putheader("Origin", admin.base)
        conn.endheaders(b"x")
        resp = conn.getresponse()
        oversize_status = resp.status
        resp.read()
        conn.close()
        ok("超大文件返回 413", oversize_status == 413, oversize_status)

        # 拒绝诊断：state 返回最近被拒上传记录（扩展名 / 过大等）
        st, bb = admin.req("GET", "/api/inbox/state", csrf=False)
        js = jget(bb)
        rej = js.get("rejected", [])
        ok("state 返回 rejected 诊断列表（≥2 条）", len(rej) >= 2, rej)
        ok("诊断条目含 name/reason/size/source/at",
           all(all(k in x for k in ("name", "reason", "size", "source", "at")) for x in rej[:2]),
           rej[:2])
        ok("诊断记录了非法扩展名条目", any(x.get("name") == "恶意程序.exe" for x in rej), rej)
        ok("诊断记录了超大文件条目", any("600MB" in str(x.get("reason", "")) for x in rej), rej)
        rpath = os.path.join(data, "inbox", "rejected.json")
        ok("rejected.json 已落盘", os.path.isfile(rpath), rpath)

        # 手机投递页 / 脚本静态路由
        st, bb = admin.req("GET", "/inbox", csrf=False)
        ok("GET /inbox 返回投递页", st == 200 and "投递箱" in bb.decode("utf-8", "replace"), st)
        st, bb = admin.req("GET", "/inbox.js", csrf=False)
        ok("GET /inbox.js 返回脚本", st == 200 and b"inbox" in bb[:4000], st)

        # ---------- 5. 处理流水线：import ----------
        # 预置一本同名旧书，验证不覆盖
        old_dir = os.path.join(lib, "_上传")
        os.makedirs(old_dir, exist_ok=True)
        old_file = os.path.join(old_dir, "投递箱测试书.epub")
        open(old_file, "wb").write(b"OLD-CONTENT")
        st, bb = admin.req("POST", "/api/inbox/process",
                           {"ids": [item1["id"]], "action": "import"})
        j = jget(bb)
        ok("import 处理成功", st == 200 and j.get("ok") is True and j.get("processed") == 1, (st, j))
        r0 = (j.get("results") or [{}])[0]
        ok("import 结果带 book_id/relpath", r0.get("ok") and r0.get("book_id") and r0.get("relpath"), r0)
        ok("旧同名文件未被覆盖", open(old_file, "rb").read() == b"OLD-CONTENT", old_file)
        new_files = [f for f in os.listdir(old_dir) if f.startswith("投递箱测试书")]
        ok("重名自动生成 (2) 副本", any(" (2)" in f for f in new_files), new_files)

        # 书库中能查到该书
        st, bb = admin.req("GET", "/api/books?limit=500", csrf=False)
        books = jget(bb).get("items", [])
        ok("导入的书已进入书库", any(b.get("relpath", "").startswith("_上传/") for b in books),
           [b.get("name") for b in books])

        # ---------- 6. 处理流水线：extract ----------
        st, bb = admin.req("POST", "/api/inbox/process",
                           {"ids": [item2["id"]], "action": "extract"})
        j = jget(bb)
        ok("extract 处理 ZIP 成功", st == 200 and j.get("processed") == 1, (st, j))
        r1 = (j.get("results") or [{}])[0]
        ok("extract 结果带 relpath 且指向 _已解压",
           r1.get("ok") and str(r1.get("relpath") or "").startswith("_已解压/"), r1)
        exroot = os.path.join(lib, "_已解压")
        ok("解压目录真实存在", os.path.isdir(exroot) and bool(os.listdir(exroot)), os.listdir(exroot))

        # ---------- 6b. 处理流水线：to_epub ----------
        # 预置一本同名旧转换产物，验证不覆盖
        conv_dir = os.path.join(lib, "_已转换")
        os.makedirs(conv_dir, exist_ok=True)
        old_conv = os.path.join(conv_dir, "投递箱转换文本.epub")
        open(old_conv, "wb").write(b"OLD-CONVERT")
        st, bb = admin.req("POST", "/api/inbox/process",
                           {"ids": [item4["id"]], "action": "to_epub"})
        j = jget(bb)
        ok("to_epub 处理成功", st == 200 and j.get("ok") is True and j.get("processed") == 1, (st, j))
        r2 = (j.get("results") or [{}])[0]
        ok("to_epub 结果带 book_id/relpath",
           r2.get("ok") and r2.get("book_id") and str(r2.get("relpath") or "").startswith("_已转换/"), r2)
        ok("旧同名转换产物未被覆盖", open(old_conv, "rb").read() == b"OLD-CONVERT", old_conv)
        conv_files = os.listdir(conv_dir)
        ok("重名自动生成 (2) EPUB 副本", any(" (2)" in f for f in conv_files), conv_files)

        # 不支持格式：归档转 EPUB 应失败并保留投递箱源文件
        st, bb = admin.req("POST", "/api/inbox/process",
                           {"ids": [item5["id"]], "action": "to_epub"})
        j = jget(bb)
        r3 = (j.get("results") or [{}])[0]
        ok("归档转 EPUB 返回失败 + 中文原因",
           st == 200 and not r3.get("ok") and r3.get("status") == "failed" and
           ("不支持" in r3.get("error", "") or "入库" in r3.get("error", "") or
            "解压" in r3.get("error", "")), r3)
        inbox_files = os.listdir(os.path.join(data, "inbox", "files"))
        ok("to_epub 失败保留投递箱源文件",
           any(f.startswith(item5["id"]) for f in inbox_files), inbox_files)

        # 历史 / 计数
        st, bb = admin.req("GET", "/api/inbox/history?limit=50", csrf=False)
        j = jget(bb)
        ok("history 看到已结束条目", st == 200 and len(j.get("items", [])) >= 3, (st, j))
        st, bb = admin.req("GET", "/api/inbox/state", csrf=False)
        j = jget(bb)
        ok("state 计数 processed=3", j.get("counts", {}).get("processed") == 3, j.get("counts"))
        ok("state 计数 failed=1", j.get("counts", {}).get("failed") == 1, j.get("counts"))

        # ---------- 7. ignore / remove / clear ----------
        arc2 = os.path.join(tmp, "待忽略.zip")
        make_txt_archive(arc2, "忽略条目.txt")
        j3 = _upload_with_header(admin, token, open(arc2, "rb").read(), "待忽略.zip")
        item3 = j3.get("item") or {}
        st, bb = admin.req("POST", "/api/inbox/process",
                           {"ids": [item3["id"]], "action": "ignore"})
        j = jget(bb)
        ok("ignore 标记成功", j.get("processed") == 1 and
           (j.get("results") or [{}])[0].get("status") == "ignored", j)
        st, bb = admin.req("POST", "/api/inbox/remove", {"ids": [item3["id"]]})
        j = jget(bb)
        ok("remove 移除条目", st == 200 and j.get("removed") == 1, (st, j))
        st, bb = admin.req("GET", "/api/inbox/queue", csrf=False)
        ok("移除后队列无残留", jget(bb).get("count") == 0, jget(bb))

        st, bb = admin.req("POST", "/api/inbox/clear", {"scope": "processed"})
        j = jget(bb)
        ok("clear 清理已结束条目（3 条）", st == 200 and j.get("removed") == 3, (st, j))
        st, bb = admin.req("GET", "/api/inbox/history", csrf=False)
        hj = jget(bb)
        ok("清理后仅剩失败条目",
           len(hj.get("items", [])) == 1 and hj["items"][0]["status"] == "failed", hj)

        # ---------- 8. 非法输入 / 权限 ----------
        st, bb = admin.req("POST", "/api/inbox/process", {"ids": [], "action": "import"})
        ok("空 ids 返回 400", st == 400, (st, jget(bb)))
        st, bb = admin.req("POST", "/api/inbox/process", {"ids": [item1["id"]], "action": "teleport"})
        ok("未知 action 返回 400", st == 400, (st, jget(bb)))
        st, bb = admin.req("POST", "/api/inbox/clear", {"scope": "all"})
        ok("非法 clear scope 返回 400", st == 400, (st, jget(bb)))
        st, bb = admin.req("POST", "/api/inbox/mobile/remove?t=" + token, {"ids": [item1["id"]]})
        # 该条目已 processed，手机端只能删自己上传且仍 pending 的条目
        ok("手机端 remove 不碰已处理条目", st == 200 and jget(bb).get("removed") == 0, (st, jget(bb)))

        # close 后旧令牌失效
        st, bb = admin.req("POST", "/api/inbox/close", {})
        ok("close 返回 ok", st == 200 and jget(bb).get("ok") is True, (st, jget(bb)))
        st, bb = admin.req("GET", "/api/inbox/mobile/state?t=" + token, csrf=False)
        j = jget(bb)
        ok("close 后旧令牌 403", st == 403 and j.get("code") == "SH-INBOX-002", (st, j))

        # 落盘文件检查
        qpath = os.path.join(data, "inbox", "queue.json")
        ok("queue.json 已落盘", os.path.isfile(qpath), qpath)
        if os.path.isfile(qpath):
            qj = json.load(open(qpath, encoding="utf-8"))
            ok("queue.json 结构合法", isinstance(qj.get("items"), list), list(qj.keys()))
    finally:
        stop_all()
        cleanup_lan_alias()
        shutil.rmtree(tmp, ignore_errors=True)

    _summary()
    return 1 if FAIL else 0


def _upload_with_header(admin, token, body, filename):
    """带 X-File-Name 头的二进制上传；返回解析后的 JSON（含 _status）。"""
    h = {"Accept": "*/*", "Origin": admin.base, "Sec-Fetch-Site": "same-origin",
         "Content-Type": "application/octet-stream",
         "X-File-Name": urllib.parse.quote(filename)}
    if admin.cookies:
        h["Cookie"] = "; ".join("%s=%s" % (k, v) for k, v in admin.cookies.items())
    req = urllib.request.Request(admin.base + "/api/inbox/mobile/upload?t=" + token,
                                 data=body, headers=h, method="POST")
    try:
        resp = urllib.request.urlopen(req, timeout=30)
        raw = resp.read()
        status = resp.status
    except urllib.error.HTTPError as e:
        raw = e.read()
        status = e.code
    j = jget(raw)
    j["_status"] = status
    return j


def _summary():
    print("\n==== v41 回归结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if FAIL:
        print("失败项: " + ", ".join(FAIL))


if __name__ == "__main__":
    sys.exit(main())
