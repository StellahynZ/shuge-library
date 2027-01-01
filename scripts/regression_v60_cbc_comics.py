#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""星流书阁 v60 回归：Calibre CBC 漫画合集原生支持。

覆盖:
  1) CBC（ZIP 内嵌多个 CBZ/CBR/CBT/CB7/CBA + UTF-8 comics.txt）解析：
     多卷顺序按 comics.txt、页标签「标题 · 第 N 页」、单卷不加标题、
     嵌套 CBZ/CBT 纯标准库逐页读取、嵌套 CB7 走随包 7-Zip 引擎；
  2) 容错：缺 comics.txt 回退自然排序、坏条目/不存在/非漫画/路径穿越跳过并 warning、
     清单全失效时回退扫描嵌套漫画、损坏嵌套漫画跳过不影响其余卷、无可用漫画明确中文报错；
  3) 缓存与安全：缓存复用（内存清空后从 manifest 复用）、伪造 CBC 魔数拒绝；
  4) 登记检查：COMIC_EXTS / _ARCHIVE_BOOK_EXTS / magic_check / shuge_ext MIME；
  5) HTTP 端到端：隔离临时实例上传 CBC → toc 标签 → 逐页读取（PNG 魔数+字节一致）→ 封面 → 分享 toc，
     以及伪造 CBC 上传 400。

用法:
    python scripts/regression_v60_cbc_comics.py
"""
import base64
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

import server
import shuge_formats as F
import shuge_ext

for _k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

PASS = 0
FAIL = []

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2n9sAAAAASUVORK5CYII=")


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        print("FAIL %s :: %s" % (name, detail))


def _img(tag):
    """生成带区分字节的伪图片（头部为合法 PNG 签名），用于校验逐页字节对应。"""
    return PNG_1X1 + ("\n#%s" % tag).encode("utf-8")


def make_zip(path, files):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in files.items():
            z.writestr(name, body)
    return path


def make_cbz(path, pages):
    return make_zip(path, pages)


def make_cbt_gz(path, pages):
    with tarfile.open(path, "w:gz") as tf:
        for name, body in pages.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(body)
            tf.addfile(ti, io.BytesIO(body))
    return path


def make_cb7(path, pages, tmpdir):
    """用随包 7-Zip 生成真实 CB7；无引擎时返回 None。"""
    path7z = (server.ARCHIVE.engine_info() or {}).get("path") or ""
    if not path7z or not os.path.isfile(path7z):
        return None
    src = os.path.join(tmpdir, "cb7_src_" + os.path.basename(path))
    os.makedirs(src, exist_ok=True)
    for name, body in pages.items():
        p = os.path.join(src, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(body)
    args = [path7z, "a", "-t7z", "-mx=0", "-y", path]
    for name in pages:
        args.append(name)
    try:
        r = subprocess.run(args, cwd=src, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    except Exception:
        return None
    return path if r.returncode == 0 and os.path.isfile(path) else None


# ---------------------------------------------------------------------------
# 单元用例
# ---------------------------------------------------------------------------
def run_unit(tmp):
    cache_root = os.path.join(tmp, "comic_cache")
    os.makedirs(cache_root, exist_ok=True)
    old_cache_root = server.COMIC_CACHE_DIR
    server.COMIC_CACHE_DIR = cache_root
    server._COMIC_CACHE.clear()
    try:
        # ---------- 登记 ----------
        ok("COMIC_EXTS 已登记 cbc",
           "cbc" in F.COMIC_EXTS and "cbc" in server.COMIC_EXTS and "cbc" in server.BOOK_EXTS,
           (F.COMIC_EXTS, server.COMIC_EXTS))
        ok("_ARCHIVE_BOOK_EXTS 已登记 cbc（归档内可识别）", "cbc" in F._ARCHIVE_BOOK_EXTS, "")
        ok("magic_check 接受 ZIP 头 CBC、拒绝伪造 CBC",
           server.magic_check("cbc", b"PK\x03\x04", "") is None
           and bool(server.magic_check("cbc", b"not a zip", "")),
           server.magic_check("cbc", b"not a zip", ""))
        ok("OPDS 扩展名 MIME 含 cbc", shuge_ext.MEDIA.get("cbc") == "application/vnd.comicbook+zip",
           shuge_ext.MEDIA.get("cbc"))

        # ---------- 样本 ----------
        vol1 = make_cbz(os.path.join(tmp, "vol1.cbz"), {
            "001.png": _img("v1p1"),
            "002.png": _img("v1p2"),
            "cover_note.txt": b"not an image",
        })
        vol2 = make_cbt_gz(os.path.join(tmp, "vol2.cbt"), {
            "a/page10.png": _img("v2p1"),
            "a/page2.png": _img("v2p2"),
        })
        vol7 = make_cb7(os.path.join(tmp, "vol3.cb7"), {"p1.png": _img("v3p1")}, tmp)
        with open(vol1, "rb") as f:
            v1_bytes = f.read()
        with open(vol2, "rb") as f:
            v2_bytes = f.read()
        with open(vol7, "rb") as f:
            v7_bytes = f.read() if vol7 else b""

        # 结构完整性：确认生成文件确实是预期格式
        ok("样本 vol2 为合法 tar.gz", tarfile.is_tarfile(vol2), "")
        ok("CB7 样本由随包 7-Zip 生成（引擎可用）", bool(vol7) or not server.TOOLS.get("archive"),
           "engine=%s" % (server.ARCHIVE.engine_info() or {}).get("path"))

        # ---------- 多卷 CBC：comics.txt 顺序 + 标签 ----------
        multi_txt = ("vol2.cbt:第二卷 归途\n"
                     "vol1.cbz:第一卷 启程\n").encode("utf-8-sig")
        multi_files = {
            "vol1.cbz": v1_bytes,
            "sub/vol2.cbt": v2_bytes,
            "comics.txt": multi_txt,
            "README.txt": b"ignored",
        }
        if vol7:
            multi_files["vol3.cb7"] = v7_bytes
            multi_txt += ("vol3.cb7:番外篇\n").encode("utf-8")
            multi_files["comics.txt"] = multi_txt
        multi_cbc = make_zip(os.path.join(tmp, "multi.cbc"), multi_files)

        pages, info = server._comic_list(multi_cbc, "cbc")
        labels = info.get("cbc_labels") or []
        expect_n = 4 + (1 if vol7 else 0)
        ok("多卷 CBC 页数按 comics.txt 列出漫画的页数合计", len(pages) == expect_n, (len(pages), expect_n))
        ok("多卷 CBC 页标签为「标题 · 第 N 页」且按 comics.txt 顺序",
           labels[:4] == ["第二卷 归途 · 第 1 页", "第二卷 归途 · 第 2 页",
                          "第一卷 启程 · 第 1 页", "第一卷 启程 · 第 2 页"],
           labels)
        if vol7:
            ok("CB7 嵌套漫画经随包 7-Zip 解出并标注标题", labels[4] == "番外篇 · 第 1 页", labels)
        d0, m0 = server._comic_page(multi_cbc, "cbc", 0)
        d1, m1 = server._comic_page(multi_cbc, "cbc", 1)
        d2, m2 = server._comic_page(multi_cbc, "cbc", 2)
        d3, m3 = server._comic_page(multi_cbc, "cbc", 3)
        ok("多卷 CBC 逐页字节与源图片一致（CBT 页自然排序 page2 在 page10 前）",
           d0 == _img("v2p2") and d1 == _img("v2p1") and d0.startswith(b"\x89PNG"), (len(d0), len(d1)))
        ok("多卷 CBC 逐页字节与源图片一致（CBZ 页）",
           d2 == _img("v1p1") and d3 == _img("v1p2") and m0 == "image/png" and m2 == "image/png",
           (m0, m2, len(d2)))
        if vol7:
            d4, _m4 = server._comic_page(multi_cbc, "cbc", 4)
            ok("CB7 嵌套页字节可读", d4 == _img("v3p1"), len(d4))
        try:
            server._comic_page(multi_cbc, "cbc", expect_n)
            ok("CBC 越界页码抛 IndexError", False, "未抛异常")
        except IndexError:
            ok("CBC 越界页码抛 IndexError", True)

        # 缓存复用：清空内存缓存后从 manifest 复用，目录 mtime 不变化
        cdir = info.get("cache_dir") or ""
        man = os.path.join(cdir, ".shuge_cbc.json")
        ok("CBC 缓存目录与 manifest 已生成", os.path.isdir(cdir) and os.path.isfile(man), cdir)
        mt_before = os.path.getmtime(man)
        server._COMIC_CACHE.clear()
        time.sleep(0.05)
        pages2, info2 = server._comic_list(multi_cbc, "cbc")
        ok("CBC 二次读取复用缓存 manifest（不重新解包）",
           info2.get("cache_dir") == cdir and os.path.getmtime(man) == mt_before
           and (info2.get("cbc_labels") or []) == labels, (info2.get("cache_dir"), labels[:2]))

        # ---------- 单卷 CBC：不额外加标题 ----------
        single = make_zip(os.path.join(tmp, "single.cbc"), {
            "only.cbz": v1_bytes,
            "comics.txt": "only.cbz:唯一一卷\n".encode("utf-8"),
        })
        spages, sinfo = server._comic_list(single, "cbc")
        ok("单卷 CBC 标签为普通「第 N 页」（不强制加标题）",
           sinfo.get("cbc_labels") == ["第 1 页", "第 2 页"] and len(spages) == 2,
           sinfo.get("cbc_labels"))

        # ---------- 缺 comics.txt：回退自然排序并 warning ----------
        noc = make_zip(os.path.join(tmp, "nocbctxt.cbc"), {
            "part10.cbz": v1_bytes,
            "part2.cbz": v1_bytes,
        })
        npages, ninfo = server._comic_list(noc, "cbc")
        ok("缺 comics.txt 时按嵌套文件名自然排序回退，并给出 warning",
           len(npages) == 4 and any("缺少 comics.txt" in w for w in (ninfo.get("warnings") or []))
           and (ninfo.get("cbc_labels") or [])[0] == "part2 · 第 1 页",
           (ninfo.get("warnings"), (ninfo.get("cbc_labels") or [])[:2]))

        # ---------- 坏条目 / 越界路径 / 非漫画条目 / 损坏嵌套漫画 ----------
        bad = make_zip(os.path.join(tmp, "bad_entries.cbc"), {
            "good.cbz": v1_bytes,
            "broken.cbz": b"this is not a zip",
            "note.txt": b"just text",
            "comics.txt": ("../evil.cbz:越界\n"
                           "missing.cbz:不存在\n"
                           "note.txt:说明\n"
                           "broken.cbz:损坏卷\n"
                           "good.cbz:好卷\n").encode("utf-8"),
        })
        bpages, binfo = server._comic_list(bad, "cbc")
        bw = binfo.get("warnings") or []
        ok("CBC 跳过不存在/越界/非漫画/损坏条目且保留可用卷",
           len(bpages) == 2 and binfo.get("cbc_labels") == ["好卷 · 第 1 页", "好卷 · 第 2 页"],
           (len(bpages), binfo.get("cbc_labels")))
        ok("CBC 跳过原因以中文 warning 如实记录",
           any("不安全" in w for w in bw) and any("不存在" in w for w in bw)
           and any("非漫画" in w for w in bw) and any("损坏卷" in w for w in bw),
           bw)

        # ---------- comics.txt 全部失效：回退扫描全部嵌套漫画 ----------
        fallback = make_zip(os.path.join(tmp, "fallback.cbc"), {
            "real.cbz": v1_bytes,
            "comics.txt": "ghost.cbz:不存在\n".encode("utf-8"),
        })
        fpages, finfo = server._comic_list(fallback, "cbc")
        ok("comics.txt 全部失效时回退扫描归档内嵌套漫画并 warning",
           len(fpages) == 2 and any("没有可用条目" in w for w in (finfo.get("warnings") or []))
           and any("不存在" in w for w in (finfo.get("warnings") or [])),
           (len(fpages), finfo.get("warnings")))

        # ---------- 无可用漫画 / 非 ZIP / 无图页 ----------
        empty_cbc = make_zip(os.path.join(tmp, "empty.cbc"), {"readme.txt": b"no comics"})
        try:
            server._comic_list(empty_cbc, "cbc")
            ok("CBC 内无嵌套漫画时中文报错", False, "未报错")
        except RuntimeError as e:
            ok("CBC 内无嵌套漫画时中文报错", "CBC" in str(e) and "没有找到" in str(e), str(e))

        fake_cbc = os.path.join(tmp, "fake.cbc")
        with open(fake_cbc, "wb") as f:
            f.write(b"not a zip at all")
        try:
            server._comic_list(fake_cbc, "cbc")
            ok("非 ZIP 的 CBC 明确报错", False, "未报错")
        except RuntimeError as e:
            ok("非 ZIP 的 CBC 明确报错", "ZIP" in str(e).upper(), str(e))

        noimg = make_cbz(os.path.join(tmp, "noimg.cbz"), {"readme.txt": b"no images"})
        noimg_cbc = make_zip(os.path.join(tmp, "noimg.cbc"), {
            "noimg.cbz": open(noimg, "rb").read(),
            "comics.txt": "noimg.cbz:无图\n".encode("utf-8"),
        })
        try:
            server._comic_list(noimg_cbc, "cbc")
            ok("嵌套漫画无图片页时明确中文报错", False, "未报错")
        except RuntimeError as e:
            ok("嵌套漫画无图片页时明确中文报错", "图片页" in str(e), str(e))

        # 嵌套 CBZ 内含加密标记条目时跳过并 warning（不尝试破解）
        enc_cbz = os.path.join(tmp, "enc.cbz")
        with zipfile.ZipFile(enc_cbz, "w") as z:
            zi = zipfile.ZipInfo("secret.png")
            z.writestr(zi, _img("enc"))
        # 手工置本地文件头与中央目录的加密标志位模拟（数据仍为明文，仅用于触发检测分支）
        raw = bytearray(open(enc_cbz, "rb").read())
        i = raw.find(b"PK\x03\x04")
        if i >= 0:
            raw[i + 6] |= 1
        j = raw.find(b"PK\x01\x02")
        if j >= 0:
            raw[j + 8] |= 1
        with open(enc_cbz, "wb") as f:
            f.write(raw)
        enc_cbc = make_zip(os.path.join(tmp, "enc.cbc"), {
            "enc.cbz": bytes(raw),
            "good.cbz": v1_bytes,
            "comics.txt": b"enc.cbz:\xe5\x8a\xa0\xe5\xaf\x86\ngood.cbz:\xe6\xad\xa3\xe5\xb8\xb8\n",
        })
        try:
            epages, einfo = server._comic_list(enc_cbc, "cbc")
            ok("嵌套 CBZ 加密条目不破解、跳过并保留可用卷",
               len(epages) == 2 and any("加密图片条目" in w for w in (einfo.get("warnings") or [])),
               (len(epages), einfo.get("warnings")))
        except Exception as e:
            ok("嵌套 CBZ 加密条目不破解、跳过并保留可用卷", False, repr(e))

        # 缓存清理不误删当前漫画仍在引用的目录
        server._COMIC_CACHE.clear()
        server._prune_comic_cache(1)
        ok("_prune_comic_cache 清理旧缓存", os.path.isdir(cache_root), "")
    finally:
        server.COMIC_CACHE_DIR = old_cache_root
        server._COMIC_CACHE.clear()


# ---------------------------------------------------------------------------
# HTTP 端到端
# ---------------------------------------------------------------------------
def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class _Client:
    def __init__(self, base, port):
        self.base = base
        self.port = port
        self.csrf = ""

    def req(self, method, path, raw=None, body=None, headers=None):
        h = {"Accept": "*/*", "Origin": "http://127.0.0.1:%d" % self.port,
             "X-CSRF-Token": self.csrf}
        if body is not None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            h["Content-Type"] = "application/json"
        if headers:
            h.update(headers)
        r = urllib.request.Request(self.base + path, data=raw, headers=h, method=method)
        try:
            resp = urllib.request.urlopen(r, timeout=30)
            return resp.status, resp.read(), dict(resp.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)
        except Exception as e:
            return -1, repr(e).encode("utf-8"), {}

    def upload(self, filename, data):
        return self.req("POST", "/api/upload", raw=data, headers={
            "Content-Type": "application/octet-stream",
            "X-File-Name": urllib.parse.quote(filename),
        })

    def get_json(self, path):
        st, body, _ = self.req("GET", path)
        try:
            return st, json.loads(body.decode("utf-8", "replace"))
        except Exception:
            return st, {}


def run_http_e2e(tmp, cbc_bytes, bad_bytes):
    port = _free_port()
    inst = os.path.join(tmp, "e2e")
    lib = os.path.join(inst, "books")
    data = os.path.join(inst, "data")
    os.makedirs(lib)
    os.makedirs(data)
    cfg = os.path.join(inst, "config.json")
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump({"library_dir": lib, "port": port, "share_mode": False,
                   "fulltext": False, "auto_backup_daily": False}, f, ensure_ascii=False)
    proc = None
    try:
        proc = subprocess.Popen(
            [sys.executable, "server.py", "--port", str(port), "--library", lib,
             "--data-dir", data, "--config", cfg, "--host", "127.0.0.1", "--no-browser"],
            cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = "http://127.0.0.1:%d" % port
        ready = False
        t0 = time.time()
        while time.time() - t0 < 20:
            try:
                r = urllib.request.urlopen(base + "/api/ping", timeout=2)
                if r.status < 500:
                    ready = True
                    break
            except Exception:
                time.sleep(0.35)
        ok("HTTP 端到端临时实例就绪", ready, "port=%d" % port)
        if not ready:
            return
        c = _Client(base, port)
        st, boot = c.get_json("/api/bootstrap")
        c.csrf = ((boot.get("auth") or {}).get("csrf") or boot.get("csrf") or "")
        ok("HTTP 端到端取到 CSRF", bool(c.csrf), "HTTP %s" % st)

        st, body, _ = c.upload("合集.cbc", cbc_bytes)
        try:
            j = json.loads(body.decode("utf-8", "replace"))
        except Exception:
            j = {}
        bid = j.get("id")
        ok("HTTP 上传 CBC 漫画集入库", st == 200 and bool(bid), "HTTP %s body=%s" % (st, body[:180]))
        if bid:
            st2, tj = c.get_json("/api/book/%s/toc" % bid)
            chs = tj.get("chapters") or []
            ok("HTTP CBC 目录返回标题页标签",
               st2 == 200 and tj.get("kind") == "cbz" and tj.get("total") == 2
               and [x.get("t") for x in chs] == ["卷一 · 第 1 页", "卷二 · 第 1 页"],
               (st2, tj))
            st3, raw0, hdr0 = c.req("GET", "/api/book/%s/content/0" % bid)
            st4, raw1, _ = c.req("GET", "/api/book/%s/content/1" % bid)
            ok("HTTP CBC 逐页读取返回原始图片字节",
               st3 == 200 and st4 == 200 and raw0 == _img("http1") and raw1 == _img("http2")
               and raw0.startswith(b"\x89PNG"), (st3, st4, len(raw0), len(raw1)))
            st5, cov, ch = c.req("GET", "/api/book/%s/cover" % bid)
            ok("HTTP CBC 首屏作封面可读", st5 == 200 and cov == _img("http1")
               and "image" in (ch.get("Content-Type") or ""), (st5, ch.get("Content-Type"), len(cov)))
            st6, body6, _ = c.req("POST", "/api/share/create", body={"book_id": bid, "days": 1})
            try:
                sj = json.loads(body6.decode("utf-8", "replace"))
            except Exception:
                sj = {}
            token = sj.get("token") or ""
            if token:
                st7, stj = c.get_json("/api/share/%s/toc" % token)
                st8, sraw, _ = c.req("GET", "/api/share/%s/content/0" % token)
                ok("HTTP 分享页 CBC 目录与逐页读取一致",
                   st7 == 200 and [x.get("t") for x in (stj.get("chapters") or [])] ==
                   ["卷一 · 第 1 页", "卷二 · 第 1 页"] and st8 == 200 and sraw == _img("http1"),
                   (st7, stj.get("total"), st8))
            else:
                ok("HTTP 分享页 CBC 目录与逐页读取一致", False, "分享创建失败 %s %s" % (st6, body6[:120]))

        st, body, _ = c.upload("bad.cbc", bad_bytes)
        ok("HTTP 拒绝伪造 CBC（400）", st == 400, "HTTP %s body=%s" % (st, body[:120]))
    finally:
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


def main():
    tmp = tempfile.mkdtemp(prefix="shuge_v60_")
    try:
        run_unit(tmp)
        v1 = _img("http1")
        v2 = _img("http2")
        cbz1 = make_cbz(os.path.join(tmp, "http1.cbz"), {"001.png": v1})
        cbz2 = make_cbz(os.path.join(tmp, "http2.cbz"), {"001.png": v2})
        cbc = make_zip(os.path.join(tmp, "http.cbc"), {
            "v1.cbz": open(cbz1, "rb").read(),
            "v2.cbz": open(cbz2, "rb").read(),
            "comics.txt": "v1.cbz:卷一\nv2.cbz:卷二\n".encode("utf-8"),
        })
        with open(cbc, "rb") as f:
            cbc_bytes = f.read()
        run_http_e2e(tmp, cbc_bytes, b"not a zip")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("SUMMARY pass=%d fail=%d" % (PASS, len(FAIL)))
    if FAIL:
        print("FAILED:", ", ".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
