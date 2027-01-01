#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v46 回归：书阁实验室开关（默认关闭）+ ISBN 本地查重（离线）。

用法:
    python3 scripts/regression_v46_lab_isbn.py

覆盖:
  1) 实验室默认全部关闭；开关持久化；未知扩展 400；
  2) ISBN 校验（ISBN-13 / ISBN-10 互转、错误校验位）；本地 EPUB dc:identifier 命中；
     ISBN-10 查询命中同一本；未收录 / 非法输入的中文提示；无外联。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18826，可用 SHUGE_V46_PORT 覆盖）。
"""
import sys, os, json, time, subprocess, signal, tempfile, urllib.request, urllib.error, urllib.parse
import zipfile

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PORT = int(os.environ.get("SHUGE_V46_PORT", "18826"))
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
        if csrf and self.csrf:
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
            return -1, ("<err %s>" % type(e).__name__).encode()

    def auth(self):
        st, b = self.req("GET", "/api/auth/state", csrf=False)
        a = jget(b).get("auth") or {}
        self.csrf = a.get("csrf") or ""
        return a


PROCS = []


def start_instance(port, lib, data, tmp):
    cfg = {"library_dir": lib, "port": port, "share_mode": False,
           "fulltext": False, "auto_backup_daily": False}
    cfgpath = os.path.join(data, "config.json")
    with open(cfgpath, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    lf = open(os.path.join(tmp, "inst-%d.log" % port), "w")
    p = subprocess.Popen([sys.executable, "server.py", "--port", str(port), "--library", lib,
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
    raise RuntimeError("server not ready")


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


def make_epub(path, isbn="urn:isbn:9780306406157", title="ISBN 测试书"):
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
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<dc:title>%s</dc:title><dc:creator>测试作者</dc:creator>'
                   '<dc:language>zh</dc:language><dc:identifier id="id">%s</dc:identifier>'
                   '</metadata><manifest><item id="ncx" href="toc.ncx" '
                   'media-type="application/x-dtbncx+xml"/><item id="c1" href="c1.xhtml" '
                   'media-type="application/xhtml+xml"/></manifest>'
                   '<spine toc="ncx"><itemref idref="c1"/></spine></package>' % (title, isbn))
        z.writestr("OEBPS/toc.ncx",
                   '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
                   '<head><meta name="dtb:uid" content="%s"/></head>'
                   '<docTitle><text>%s</text></docTitle><navMap><navPoint id="n1" playOrder="1">'
                   '<navLabel><text>第一章</text></navLabel><content src="c1.xhtml"/></navPoint></navMap></ncx>' % (isbn, title))
        z.writestr("OEBPS/c1.xhtml",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>第一章</title></head>'
                   '<body><h1>第一章</h1><p>ISBN 本地查重回归样本正文。</p></body></html>')


def wait_books(c, expect, timeout=30):
    t0 = time.time()
    items = []
    while time.time() - t0 < timeout:
        st, jb = c.req("GET", "/api/books?limit=500", csrf=False)
        items = jget(jb).get("items", [])
        if len(items) >= expect:
            return items
        time.sleep(0.5)
    return items


def main():
    tmp = tempfile.mkdtemp(prefix="shuge_v46_")
    lib = os.path.join(tmp, "lib")
    data = os.path.join(tmp, "data")
    os.makedirs(lib); os.makedirs(data)
    make_epub(os.path.join(lib, "isbn_test.epub"))
    with open(os.path.join(lib, "普通文本.txt"), "w", encoding="utf-8") as f:
        f.write("第一章 开始\n这是一本普通的中文书，没有任何 ISBN。\n")
    try:
        start_instance(PORT, lib, data, tmp)
        c = Client("http://127.0.0.1:%d" % PORT)
        c.req("GET", "/api/auth/state", csrf=False)
        c.auth()
        c.req("POST", "/api/scan", {}, csrf=False)
        time.sleep(0.2)
        books = wait_books(c, 2)
        ok("书库入库 2 本样本", len(books) >= 2, len(books))

        # ---------- 实验室 ----------
        st, b = c.req("GET", "/api/lab/state")
        d = jget(b)
        ok("实验室状态可读", st == 200 and isinstance(d.get("items"), list), (st, b[:120]))
        remote = [x for x in d.get("items", []) if x.get("id") == "remote"]
        ok("手机遥控默认关闭", bool(remote) and remote[0].get("enabled") is False, remote)
        st, b = c.req("POST", "/api/lab/toggle", {"id": "remote", "enabled": True})
        d = jget(b)
        ok("开启 remote 开关成功并持久化",
           st == 200 and d.get("switches", {}).get("remote") is True and
           os.path.isfile(os.path.join(data, "lab.json")), (st, b[:120]))
        st, b = c.req("GET", "/api/lab/state")
        ok("重新读取仍为开启", jget(b).get("switches", {}).get("remote") is True)
        st, b = c.req("POST", "/api/lab/toggle", {"id": "remote", "enabled": False})
        ok("关闭 remote 开关成功", st == 200 and jget(b).get("switches", {}).get("remote") is False)
        st, b = c.req("POST", "/api/lab/toggle", {"id": "nope", "enabled": True})
        ok("未知扩展返回 400 中文错误", st == 400 and bool(jget(b).get("error")), (st, b[:120]))

        # ---------- ISBN ----------
        st, b = c.req("GET", "/api/isbn/lookup?isbn=" + urllib.parse.quote("978-0-306-40615-7"))
        d = jget(b)
        ok("ISBN-13 命中本地 EPUB", st == 200 and d.get("valid") is True and d.get("count", 0) >= 1
           and any("ISBN 测试书" in (m.get("title") or "") for m in d.get("matches", [])),
           (st, b[:200]))
        ok("命中项带中文结果文案", "已收录" in (d.get("message") or ""), d.get("message"))
        st, b = c.req("GET", "/api/isbn/lookup?isbn=0306406152")
        d = jget(b)
        ok("ISBN-10 查询归一并命中同一本", st == 200 and d.get("isbn13") == "9780306406157"
           and d.get("valid") is True and d.get("count", 0) >= 1, (st, b[:200]))
        st, b = c.req("GET", "/api/isbn/lookup?isbn=9780306406158")
        d = jget(b)
        ok("错误校验位返回 valid=false 且中文提示", st == 200 and d.get("valid") is False
           and "校验" in (d.get("message") or ""), (st, b[:200]))
        st, b = c.req("GET", "/api/isbn/lookup?isbn=9787123456789")
        d = jget(b)
        ok("本地未收录返回 0 命中与中文提示", st == 200 and d.get("count") == 0
           and "未找到" in (d.get("message") or ""), (st, b[:200]))
        st, b = c.req("GET", "/api/isbn/lookup?isbn=abc")
        d = jget(b)
        ok("非法 ISBN 输入返回 valid=false 提示", st == 200 and d.get("valid") is False, (st, b[:200]))
        st, b = c.req("GET", "/api/isbn/lookup")
        ok("空参数返回 400", st == 400, st)

        # ---------- 静态约束 ----------
        src = open(os.path.join(REPO, "shuge_isbn.py"), encoding="utf-8").read()
        lab = open(os.path.join(REPO, "shuge_lab.py"), encoding="utf-8").read()
        bad = [k for k in ("urllib.request", "requests", "http.client", "socket", "urlopen") if k in src or k in lab]
        ok("ISBN/实验室模块无外联客户端", not bad, bad)
        js = open(os.path.join(REPO, "web", "isbn.js"), encoding="utf-8").read()
        ok("isbn.js 无外域 URL / 无 WebSocket", "http://" not in js and "https://" not in js and "WebSocket" not in js)
    finally:
        stop_all()
    print("\n==== v46 结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
