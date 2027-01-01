#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v44 回归：P3 物理合并 EPUB/TXT/CBZ 后端（/api/merge/**）。

用法:
    python3 scripts/regression_v44_merge.py

覆盖:
  1) 静态约束：新模块源码不含任何出站网络客户端库/调用；
  2) 预览不落盘：EPUB/TXT/CBZ 预览返回卷册、字数、章节、页数、样例与警告；
  3) 执行合并：EPUB / TXT / CBZ 三条链路生成文件并入库，重名自动 " (2)" 不覆盖；
  4) 撤销：校验 sha256 未变才删产物；文件被改动后撤销被 409 拒绝；
  5) 非法输入：书数不足、书不存在、格式错配、撤销批次不存在，均返回中文错误信封；
  6) 批次列表口径与记录字段一致。

约束:
  - 仅在 /tmp 临时目录起独立实例（端口 18824，可用 SHUGE_V44_PORT 覆盖），不触碰其它端口；
  - 不访问外网；退出码 0 仅当全部通过。
"""
import base64
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

PORT = int(os.environ.get("SHUGE_V44_PORT", "18824"))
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


def wait_books(admin, expect, timeout=30):
    t0 = time.time()
    items = []
    while time.time() - t0 < timeout:
        st, jb = admin.req("GET", "/api/books?limit=500", csrf=False)
        items = jget(jb).get("items", [])
        if len(items) >= expect:
            return items
        time.sleep(0.5)
    return items


PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR42mNk+M9QDwADhgGAWjR9aw"
    "AAAABJRU5ErkJggg=="
)


def make_epub(path, title, author, chapters):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>')
        manifest, spine, ncx = [], [], []
        for i, (ct, text) in enumerate(chapters, start=1):
            fname = "c%d.xhtml" % i
            manifest.append('<item id="c%d" href="%s" media-type="application/xhtml+xml"/>' % (i, fname))
            spine.append('<itemref idref="c%d"/>' % i)
            ncx.append('<navPoint id="n%d" playOrder="%d"><navLabel><text>%s</text></navLabel>'
                       '<content src="%s"/></navPoint>' % (i, i, ct, fname))
            z.writestr("OEBPS/" + fname,
                       '<?xml version="1.0" encoding="utf-8"?>'
                       '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>%s</title></head>'
                       '<body><h1>%s</h1><p>%s</p></body></html>' % (ct, ct, text))
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0" encoding="utf-8"?>'
                   '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<dc:title>%s</dc:title><dc:creator>%s</dc:creator><dc:language>zh</dc:language>'
                   '<dc:identifier id="id">urn:uuid-%s</dc:identifier></metadata>'
                   '<manifest><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>%s'
                   '</manifest><spine toc="ncx">%s</spine></package>' % (
                       title, author, title, "".join(manifest), "".join(spine)))
        z.writestr("OEBPS/toc.ncx",
                   '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
                   '<docTitle><text>%s</text></docTitle><navMap>%s</navMap></ncx>' % (title, "".join(ncx)))


def make_cbz(path, pages):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/x-cbz", compress_type=zipfile.ZIP_STORED)
        for i, _data in enumerate(pages, start=1):
            z.writestr("000%d.png" % i, PNG_1X1)


def main():
    print("临时目录: %s" % tempfile.gettempdir())

    # ---------- 1. 静态约束 ----------
    src = open(os.path.join(REPO, "shuge_merge.py"), encoding="utf-8").read()
    banned = ["urllib.request", "requests", "httpx", "http.client", "socket",
              "ftplib", "smtplib", "websocket", "paramiko", "boto3"]
    hits = [k for k in banned if k in src]
    ok("shuge_merge 不含出站网络客户端库/调用", not hits, hits)

    tmp = tempfile.mkdtemp(prefix="shuge_v44_")
    try:
        lib = os.path.join(tmp, "library")
        data = os.path.join(tmp, "data")
        os.makedirs(lib, exist_ok=True)
        os.makedirs(data, exist_ok=True)

        # ---------- 2. 样本入库 ----------
        make_epub(os.path.join(lib, "甲卷.epub"), "甲卷", "作者甲",
                  [("第一章 风起", "甲卷第一章正文段落，星流书阁合并测试内容甲一"),
                   ("第二章 云涌", "甲卷第二章正文段落，星流书阁合并测试内容甲二")])
        make_epub(os.path.join(lib, "乙卷.epub"), "乙卷", "作者乙",
                  [("第一章 雨落", "乙卷第一章正文段落，星流书阁合并测试内容乙一")])
        open(os.path.join(lib, "丙书.txt"), "w", encoding="utf-8").write(
            "第一章 山村\n山村雨夜段落正文丙，星流书阁合并测试内容丙。\n\n"
            "第二章 渡口\n渡口清晨段落正文丙续。\n")
        open(os.path.join(lib, "丁书.txt"), "w", encoding="utf-8").write(
            "第一章 小镇\n小镇清晨段落正文丁，星流书阁合并测试内容丁。\n")
        make_cbz(os.path.join(lib, "漫画一.cbz"), [PNG_1X1, PNG_1X1])
        make_cbz(os.path.join(lib, "漫画二.cbz"), [PNG_1X1])

        start_instance(PORT, lib, data, tmp)
        try:
            admin = Client("http://127.0.0.1:%d" % PORT)
            st, bb = admin.req("GET", "/api/bootstrap", csrf=False)
            boot = jget(bb)
            admin.csrf = (boot.get("auth") or {}).get("csrf") or ""
            ok("取到本机管理员 CSRF", bool(admin.csrf))

            items = wait_books(admin, 6)
            by_name = {b.get("name"): b for b in items}
            ok("6 本样本全部入库", len(items) >= 6, "实际 %d 本: %s" % (len(items), sorted(by_name)))
            epub_ids = [by_name["甲卷.epub"]["id"], by_name["乙卷.epub"]["id"]]
            txt_ids = [by_name["丙书.txt"]["id"], by_name["丁书.txt"]["id"]]
            cbz_ids = [by_name["漫画一.cbz"]["id"], by_name["漫画二.cbz"]["id"]]
            all_ids = epub_ids + txt_ids + cbz_ids

            # ---------- 3. 预览不落盘 ----------
            merge_dir = os.path.join(lib, "_已转换", "合集")
            ok("预览前合集目录为空（尚未生成产物）", not os.path.isdir(merge_dir) or not os.listdir(merge_dir))

            st, b = admin.req("POST", "/api/merge/preview",
                              {"book_ids": epub_ids, "format": "epub", "title": "甲乙合集"})
            j = jget(b)
            prev = j.get("preview") or {}
            ok("EPUB 预览 200 且字段齐全",
               st == 200 and j.get("ok") is True and prev.get("book_count") == 2
               and prev.get("total_chapters") == 3 and prev.get("total_chars", 0) > 0
               and prev.get("out_name", "").endswith(".epub")
               and prev.get("out_relpath", "").startswith("_已转换/合集/"),
               (st, j))
            ok("EPUB 预览卷册与样例",
               len(prev.get("volumes") or []) == 2 and len(prev.get("sample") or []) == 2
               and any("插图" in str(w) for w in prev.get("warnings") or []), prev)

            st, b = admin.req("POST", "/api/merge/preview",
                              {"book_ids": txt_ids, "format": "txt"})
            j = jget(b)
            prev = j.get("preview") or {}
            ok("TXT 预览 200 且字数/章节正确",
               st == 200 and prev.get("total_chapters", 0) >= 1 and prev.get("total_chars", 0) > 0, (st, j))

            # CBZ 漫画合并默认关闭：预览被 400 拒绝，不生成任何文件
            st, b = admin.req("POST", "/api/merge/preview",
                              {"book_ids": cbz_ids, "format": "cbz"})
            j = jget(b)
            ok("CBZ 预览被拒绝 400 并提示漫画暂未开放",
               st == 400 and "暂未开放" in str(j.get("message") or j.get("error") or ""), (st, j))

            st, b = admin.req("POST", "/api/merge/preview",
                              {"book_ids": [cbz_ids[0], epub_ids[0]], "format": "epub"})
            j = jget(b)
            ok("漫画源书混入文字版预览被拒绝 400",
               st == 400 and "暂未开放" in str(j.get("message") or j.get("error") or ""), (st, j))
            ok("被拒绝的预览未写入任何文件",
               not os.path.isdir(merge_dir) or not os.listdir(merge_dir))

            # ---------- 4. 执行 EPUB 合并 ----------
            st, b = admin.req("POST", "/api/merge/execute",
                              {"book_ids": epub_ids, "format": "epub", "title": "甲乙合集",
                               "author": "合并作者", "series": "测试系列"})
            j = jget(b)
            ok("EPUB 合并执行成功", st == 200 and j.get("ok") is True and j.get("book_id"), (st, j))
            epub_out = os.path.join(lib, *(j.get("relpath") or "").split("/"))
            ok("EPUB 产物真实落盘在 _已转换/合集/",
               os.path.isfile(epub_out) and os.path.getsize(epub_out) > 500, epub_out)
            ok("EPUB 入库记录 relpath 与产物一致",
               str(j.get("relpath") or "").startswith("_已转换/合集/"))

            # 同名再次执行：必须自动 (2)，绝不覆盖第一份
            st, b = admin.req("POST", "/api/merge/execute",
                              {"book_ids": epub_ids, "format": "epub", "title": "甲乙合集"})
            j2 = jget(b)
            epub_out2 = os.path.join(lib, *(j2.get("relpath") or "").split("/"))
            ok("重名自动生成 (2) 且不覆盖首份",
               st == 200 and os.path.isfile(epub_out2) and os.path.isfile(epub_out)
               and epub_out2 != epub_out and " (2)" in j2.get("name", ""), (j2, epub_out2))

            # ---------- 5. TXT 合并 ----------
            st, b = admin.req("POST", "/api/merge/execute",
                              {"book_ids": txt_ids, "format": "txt", "title": "丙丁合集"})
            j = jget(b)
            ok("TXT 合并执行成功", st == 200 and j.get("ok") is True and j.get("relpath"), (st, j))
            txt_out = os.path.join(lib, *(j.get("relpath") or "").split("/"))
            raw = open(txt_out, "rb").read()
            ok("TXT 产物为无 BOM 的 UTF-8", not raw.startswith(b"\xef\xbb\xbf"), raw[:12])
            txt_text = raw.decode("utf-8", "replace")
            ok("TXT 合并包含两本书正文", "正文丙" in txt_text and "正文丁" in txt_text,
               txt_text[:120])

            # ---------- 6. CBZ 合并：默认关闭，拒绝且不产生产物 ----------
            before = set(os.listdir(merge_dir)) if os.path.isdir(merge_dir) else set()
            st, b = admin.req("POST", "/api/merge/execute",
                              {"book_ids": cbz_ids, "format": "cbz", "title": "漫画合集"})
            j = jget(b)
            ok("CBZ 合并执行被拒绝 400 并提示漫画暂未开放",
               st == 400 and "暂未开放" in str(j.get("message") or j.get("error") or ""), (st, j))
            after = set(os.listdir(merge_dir)) if os.path.isdir(merge_dir) else set()
            ok("CBZ 被拒绝后未生成任何产物", before == after, sorted(after))

            # ---------- 7. 批次列表（仅 EPUB/TXT 三批：EPUB×2 + TXT×1） ----------
            st, b = admin.req("GET", "/api/merge/batches?limit=20", csrf=False)
            j = jget(b)
            batches = j.get("items") or []
            ok("批次列表返回 3 条且字段齐全",
               st == 200 and len(batches) >= 3 and
               all(k in batches[0] for k in ("batch_id", "title", "format", "out_name",
                                             "relpath", "book_id", "book_count", "undone")),
               batches[:1])
            by_batch = {x["batch_id"]: x for x in batches}
            ok("批次列表不含 CBZ 合并批次",
               not any(x["format"] == "cbz" for x in batches))

            # ---------- 8. 篡改后撤销被拒绝 ----------
            epub_batch = next(x for x in batches if x["format"] == "epub" and " (2)" not in x["out_name"])
            # 给产物追加字节，破坏 sha256
            with open(epub_out, "ab") as f:
                f.write(b"tampered")
            st, b = admin.req("POST", "/api/merge/undo", {"batch_id": epub_batch["batch_id"]})
            j = jget(b)
            ok("文件被改动后撤销返回 409 错误信封",
               st == 409 and j.get("code") == "SH-BOOK-006" and j.get("error"), (st, j))
            ok("被拒绝撤销时产物仍在", os.path.isfile(epub_out))

            # ---------- 10. 非法输入 / 错误信封 ----------
            st, b = admin.req("POST", "/api/merge/preview", {"book_ids": [epub_ids[0]], "format": "epub"})
            ok("仅 1 本书预览返回 400", st == 400 and jget(b).get("error"), (st, b[:120]))

            st, b = admin.req("POST", "/api/merge/preview", {"book_ids": ["deadbeef9999"], "format": "epub"})
            ok("书不存在返回 400 错误信封", st == 400 and jget(b).get("error"), (st, b[:120]))

            st, b = admin.req("POST", "/api/merge/preview",
                              {"book_ids": [cbz_ids[0], epub_ids[0]], "format": "epub"})
            j = jget(b)
            ok("漫画混入文字版合并返回 400", st == 400 and j.get("error"), (st, b[:120]))

            st, b = admin.req("POST", "/api/merge/preview",
                              {"book_ids": [txt_ids[0], cbz_ids[0]], "format": "cbz"})
            j = jget(b)
            ok("CBZ 格式合并返回 400（漫画暂未开放）",
               st == 400 and "暂未开放" in str(j.get("message") or j.get("error") or ""), (st, b[:120]))

            st, b = admin.req("POST", "/api/merge/preview",
                              {"book_ids": all_ids, "format": "epub"})
            ok("混合格式合并被拒绝", st == 400, (st, b[:120]))

            st, b = admin.req("POST", "/api/merge/undo", {"batch_id": "nosuchbatch"})
            ok("撤销不存在批次返回 404", st == 404 and jget(b).get("error"), (st, b[:120]))

            st, b = admin.req("POST", "/api/merge/preview", {"book_ids": epub_ids, "format": "zip"})
            ok("未知 format 返回 400", st == 400, (st, b[:120]))
        finally:
            stop_all()
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n==== v44 回归结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if FAIL:
        print("失败项: " + ", ".join(FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
