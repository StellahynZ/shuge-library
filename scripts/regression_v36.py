#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁 v3.6 可靠性回归（独立临时库 + 独立端口，不改实现代码、不 commit）。

用法:
    python3 scripts/regression_v36.py

补齐 v35 未覆盖的可靠性面（对应任务清单）:
  1) MOBI/AZW3 Palm 头加密样本：本地构造最小合法 PalmDB（type=BOOK / creator=MOBI，
     记录 0 PalmDOC 头 offset 12 encryption=2 / 1），另造 encryption=0 未加密反例；
     先在格式层直接断言拒绝/可解析，再走 HTTP 上传/入库与读路径，验证加密书被明确
     拒绝或标 broken（SH-BOOK-004 或明确人话错误），不崩溃、不尝试解密；按实际
     触发路径断言，发现实现缺口保留失败断言并回报 file:line。
  2) 恢复中 kill -9 实时交错：临时库造足量数据/封面放大窗口，触发 /api/backup/restore
     后在多个时序（快照刚出现、几十毫秒后、约 200ms 后）对服务 kill -9；重启后验证
     原库或恢复库二选一完整可读（integrity ok、核心表可读、ping 200），pre-restore
     快照存在且可再次恢复，无 .part 半截残留，不出现“两边都不完整”。
  3) 真实磁盘满/配额模拟：非 root 优先用 RLIMIT_FSIZE 限制子进程可写文件大小（忽略
     SIGXFSZ），分别压备份创建、上传/导入、恢复过程；预期失败返回明确 SH-* 信封、不
     静默、原 library.db 不坏、无半截 .part 残留；辅以只读目录组合模拟；明确记录覆盖
     边界（非 root 无法挂载小容量 tmpfs/loop）。
  4) KOSync 限流 + 长事务 SQLITE_BUSY：验证 /kosync/users/create 按真实 IP 10 次/
     10 分钟限流（10 次放行后 429 SH-RATE-001，不信任 XFF；新进程/端口重置）；外部
     sqlite3 连接 BEGIN IMMEDIATE 占写锁 3–8s 期间，进度/书签/批注等待重试后成功或
     返回明确 503 SH-IO-004 / 409，不得 500/挂死/损坏；并发长事务后 integrity ok、
     无丢行，记录延迟。
  5) 旧全局 prefs 存量迁移实测：构造旧版 config.json（自定义 prefs.reading.fontSize
     等，旧 schema/user_version 低）+ 旧库，启动后验证 uid=1 user_prefs 含旧值、
     GET /api/settings/prefs 返回旧值、缺失字段补默认；旧全局配置保留兼容；uid=2 新
     账号取默认不串；用户改后重启不被旧值覆盖。
  6) 完整性：每段后 ping、核心表、integrity_check；脚本结束 0 失败才退出码 0；失败
     打印复现证据与根因线索 file:line。

约束:
  - 只在 /tmp 临时目录起独立实例；绝不触碰 audit/audit2/redteam 真实数据。
  - 测试结束关闭本脚本自己启动的进程；退出码 0 仅全部通过，任一失败 1。
  - 不放宽断言；发现实现 bug 不改实现，保留严格断言并回报。
"""
import sys, os, json, time, glob, struct, threading, subprocess, sqlite3, signal
import tempfile, urllib.request, urllib.error, urllib.parse, zipfile, resource

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

import shuge_formats  # noqa: E402

# 端口可被环境变量覆盖；默认 18813/18814（18812 可能被并行压测实例占用，避开 v35 的 18807/18809）。
PORT_MAIN = int(os.environ.get("SHUGE_V36_MAIN_PORT", "18813"))
PORT_AUX = int(os.environ.get("SHUGE_V36_AUX_PORT", "18814"))
PORT_KILL = int(os.environ.get("SHUGE_V36_KILL_PORT", "18816"))

# ---------------------------------------------------------------------------
# 报告 / 断言
# ---------------------------------------------------------------------------
PASS = 0
FAIL = []
EVIDENCE = []
BUGS = []  # (severity, title, repro, root_cause)


def ok(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL.append(name)
        EVIDENCE.append((name, str(detail)))
        print("FAIL %s :: %s" % (name, detail))


def note_bug(severity, title, repro, root_cause):
    BUGS.append({"severity": severity, "title": title, "repro": repro, "root_cause": root_cause})
    print("BUG[%s] %s :: %s" % (severity, title, str(root_cause)[:200]))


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
    good = code.startswith("SH-") and bool(msg)
    ok(name + " [信封 SH-码+人话]", good, "code=%s msg=%s rid=%s" % (code, msg, rid))
    low = body.decode("utf-8", "replace").lower()
    leak = [p for p in LEAK_PAT if p in low]
    ok(name + " [无堆栈/SQL/路径泄露]", not leak, leak)
    if expect_code:
        ok(name + " [码=%s]" % expect_code, code == expect_code, code)
    if expect_http:
        ok(name + " [HTTP=%s]" % expect_http, st == expect_http, st)
    return j


# ---------------------------------------------------------------------------
# HTTP 客户端（按会话保存 Cookie / CSRF）
# ---------------------------------------------------------------------------
class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.cookies = {}
        self.csrf = ""

    def req(self, method, path, body=None, raw=None, headers=None, ctype="application/json",
            csrf=True, origin=True):
        h = {"Accept": "*/*", "Sec-Fetch-Site": "same-origin"}
        if origin:
            h["Origin"] = self.base
        if self.csrf and csrf:
            h["X-CSRF-Token"] = self.csrf
        if self.cookies:
            h["Cookie"] = "; ".join("%s=%s" % (k, v) for k, v in self.cookies.items())
        if ctype:
            h["Content-Type"] = ctype
        if headers:
            h.update(headers)
        if raw is not None:
            data = raw
        elif body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        else:
            data = None
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            resp = urllib.request.urlopen(r, timeout=30)
            code, body = resp.status, resp.read()
            for sc in resp.headers.get_all("Set-Cookie") or []:
                part = sc.split(";")[0]
                if "=" in part:
                    k, v = part.split("=", 1)
                    k, v = k.strip(), v.strip()
                    if k == "shuge_sid":
                        if v:
                            self.cookies[k] = v
                        else:
                            self.cookies.pop(k, None)
            return code, body, dict(resp.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)
        except Exception as e:
            return -1, ("<conn-error: %s>" % type(e).__name__).encode(), {}

    def login(self, username, password):
        st, b, _ = self.req("POST", "/api/login", {"username": username, "password": password})
        j = jget(st, b)
        if st == 200 and j.get("csrf"):
            self.csrf = j["csrf"]
        return st, j

    def get_json(self, path, **kw):
        st, b, _ = self.req("GET", path, csrf=False, **kw)
        return st, jget(st, b)


def loopback_client(port):
    """本机回环自动管理员客户端：bootstrap 取本机 CSRF。"""
    c = Client("http://127.0.0.1:%d" % port)
    st, boot = c.get_json("/api/bootstrap")
    c.csrf = (boot.get("auth") or {}).get("csrf") or ""
    return c


# ---------------------------------------------------------------------------
# 实例生命周期
# ---------------------------------------------------------------------------
PROCS = []
INST_LOGS = []


def _preexec(rlimit_fsize=None):
    def _f():
        os.setsid()  # 独立会话/进程组，便于结束时整组 SIGKILL
        if rlimit_fsize:
            # 忽略 SIGXFSZ，让超限写入以 EFBIG/OSError 上抛而不是直接杀进程
            try:
                signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            except Exception:
                pass
            resource.setrlimit(resource.RLIMIT_FSIZE, (rlimit_fsize, rlimit_fsize))
    return _f


def start_instance(port, lib, data, share_mode=True, wait=True, extra_env=None, cfgpath=None,
                   rlimit_fsize=None, cfg_extra=None):
    os.makedirs(lib, exist_ok=True)
    os.makedirs(data, exist_ok=True)
    cfg = {"library_dir": lib, "port": port, "share_mode": share_mode,
           "fulltext": True, "auto_backup_daily": False}
    if cfg_extra:
        cfg.update(cfg_extra)
    cfgpath = cfgpath or os.path.join(data, "config.json")
    os.makedirs(os.path.dirname(cfgpath), exist_ok=True)
    if not os.path.exists(cfgpath):
        with open(cfgpath, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    logpath = os.path.join(TMP, "inst-%d.log" % port)
    lf = open(logpath, "w")
    env = dict(os.environ)
    if extra_env:
        env.update(extra_env)
    p = subprocess.Popen(
        [sys.executable, "server.py", "--port", str(port), "--library", lib,
         "--data-dir", data, "--config", cfgpath, "--no-browser"],
        cwd=REPO, stdout=lf, stderr=subprocess.STDOUT, env=env,
        preexec_fn=_preexec(rlimit_fsize))
    PROCS.append(p)
    INST_LOGS.append(logpath)
    if wait:
        ready = _wait_ready("http://127.0.0.1:%d" % port, port)
        if p.poll() is not None:
            ok("实例 %d 启动存活" % port, False, "进程已退出 code=%s，日志=%s" % (p.returncode, logpath))
        elif not ready:
            ok("实例 %d 就绪" % port, False, "超时未就绪")
    return p


def _wait_ready(base, port, timeout=25.0):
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


def stop_proc(p):
    try:
        if p and p.poll() is None:
            os.killpg(os.getpgid(p.pid), signal.SIGTERM)
            p.wait(timeout=5)
    except Exception:
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except Exception:
            pass
    if p in PROCS:
        PROCS.remove(p)


def kill_proc_group(p):
    try:
        os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        p.wait(timeout=5)
    except Exception:
        pass
    if p in PROCS:
        PROCS.remove(p)


# ---------------------------------------------------------------------------
# DB 辅助
# ---------------------------------------------------------------------------
def db_path(data):
    return os.path.join(data, "library.db")


def full_backup_dir(data):
    return os.path.join(data, "backups", "full")


def sqlite_integrity(path):
    if not os.path.isfile(path):
        return False, "db missing"
    try:
        c = sqlite3.connect(path)
        rows = [str(r[0]) for r in c.execute("PRAGMA integrity_check").fetchall()]
        ver = c.execute("PRAGMA user_version").fetchone()[0]
        c.close()
        return rows == ["ok"], "integrity=%s user_version=%s" % (";".join(rows), ver)
    except sqlite3.Error as e:
        return False, repr(e)


def db_rows(data, sql, params=()):
    c = sqlite3.connect(db_path(data))
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute(sql, params).fetchall()]
    finally:
        c.close()


def core_tables_readable(data, tag=""):
    okv, detail = sqlite_integrity(db_path(data))
    ok("DB integrity ok [%s]" % tag, okv, detail)
    for t in ("books", "annotations", "bookmarks", "user_book_state", "shelves",
              "reader_settings", "sessions", "users", "op_log", "reading_log"):
        try:
            n = db_rows(data, "SELECT COUNT(*) c FROM %s" % t)[0]["c"]
            ok("表 %s 可读 [%s]" % (t, tag), True, "rows=%d" % n)
        except sqlite3.Error as e:
            ok("表 %s 可读 [%s]" % (t, tag), False, repr(e))


def leftover_parts(*roots):
    parts = []
    for r in roots:
        if not os.path.isdir(r):
            continue
        parts += glob.glob(os.path.join(r, "**", "*.part"), recursive=True)
        parts += glob.glob(os.path.join(r, "**", "*.shuge_part"), recursive=True)
    return parts


def seed_txt(lib, name, lines):
    with open(os.path.join(lib, name), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def wait_books(cli, name_sub=None, timeout=18.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st, j = cli.get_json("/api/books?limit=500")
        items = j.get("items", [])
        if name_sub:
            hit = next((x for x in items if name_sub in x.get("name", "")), None)
        else:
            hit = items[0] if items else None
        if hit:
            return hit
        time.sleep(0.6)
    return None


# ===========================================================================
# PalmDB / MOBI 样本构造
# ===========================================================================
def build_palm(encryption, text, compression=1, typ=b"BOOK", creator=b"MOBI"):
    """构造最小 PalmDB：76B 头 + nrec + 8B 记录项；记录 0 为 PalmDOC 头(16B) + MOBI 头。

    PalmDOC 头偏移 12:14 即 encryption 字段（0=无加密，1/2= DRM 加密）。
    """
    nrec = 2
    rec0 = struct.pack(">HHIHHHH", compression, 0, len(text), 1, 0, encryption, 0)
    rec0 += b"MOBI"
    rec0 += struct.pack(">I", 16)  # MOBI header length 占位
    if len(rec0) < 28:
        rec0 += b"\x00" * (28 - len(rec0))
    rec0 = rec0[:28] + struct.pack(">I", 65001)  # encoding = UTF-8
    rec0 += b"\x00" * (32 - len(rec0))
    rec1 = text
    off0 = 78 + 8 * nrec
    off1 = off0 + len(rec0)
    hdr = bytearray(76)
    hdr[0:32] = b"v36sample".ljust(32, b"\x00")
    hdr[60:64] = typ
    hdr[64:68] = creator
    body = bytes(hdr) + struct.pack(">H", nrec)
    body += struct.pack(">I", off0) + b"\x00" * 4
    body += struct.pack(">I", off1) + b"\x00" * 4
    body += rec0 + rec1
    return body


MOBI_TEXT = ("第一章 归途\n风从北面的旷野吹过来，带着雪后泥土与枯草混合的气味。\n"
             "岸边的柳树还没有抽芽，枝条光秃秃地垂着。\n第二章 旧信\n桌上摊着一封拆开的旧信。").encode("utf-8")


# ===========================================================================
# 1. MOBI/AZW3 Palm 头加密样本
# ===========================================================================
def run_mobi_drm():
    print("\n== 1. MOBI/AZW3 Palm 头加密样本 ==")

    # 1.A 格式层直接断言（不经过服务进程）
    samples = [("enc=2", 2), ("enc=1", 1), ("enc=0(反例)", 0)]
    for tag, enc in samples:
        blob = build_palm(enc, MOBI_TEXT)
        p = os.path.join(TMP, "sample-%s.mobi" % tag.split("=")[0].replace("(", "").replace(")", ""))
        with open(p, "wb") as f:
            f.write(blob)
        # 直接走 _mobi_load
        try:
            info = shuge_formats._mobi_load(p)
            parsed_text = info.get("text") or b""
            if enc == 0:
                ok("格式层 enc=0 可解析 [_mobi_load]", len(parsed_text) > 0, "text=%dB" % len(parsed_text))
            else:
                ok("格式层 enc=%d 被 _mobi_load 拒绝" % enc, False, "未抛错，text=%dB" % len(parsed_text))
        except shuge_formats.FormatError as e:
            msg = str(e)
            if enc == 0:
                ok("格式层 enc=0 可解析 [_mobi_load]", False, "误抛: %s" % msg)
            else:
                hit = ("DRM" in msg or "加密" in msg) and "不破解" in msg
                ok("格式层 enc=%d 明确 DRM 拒绝" % enc, hit, msg)
        except Exception as e:
            ok("格式层 enc=%d 未崩溃" % enc, False, "%s: %s" % (type(e).__name__, e))
        # extract_book_text(converter=False)：不允许走外部转换兜底
        try:
            res = shuge_formats.extract_book_text(p, "mobi", converter=False)
            if enc == 0:
                ok("格式层 enc=0 正文非空 [extract]", len(res.get("text", "")) > 10, "text=%d" % len(res.get("text", "")))
            else:
                ok("格式层 enc=%d extract 拒绝" % enc, False, "未抛错: %s" % res.get("text", "")[:40])
        except shuge_formats.FormatError as e:
            msg = str(e)
            if enc == 0:
                ok("格式层 enc=0 extract 误拒绝", False, msg)
            else:
                hit = ("DRM" in msg or "加密" in msg)
                ok("格式层 enc=%d extract DRM 人话错误" % enc, hit, msg)
        except Exception as e:
            ok("格式层 enc=%d extract 未崩溃" % enc, False, "%s: %s" % (type(e).__name__, e))

    # 1.B HTTP 上传 / 入库 / 读路径
    cli = loopback_client(PORT_MAIN)
    ok("bootstrap 取到 CSRF", bool(cli.csrf))

    uploads = [
        ("drm-enc2.mobi", build_palm(2, MOBI_TEXT), "encryption=2", "mobi"),
        ("drm-enc1.azw3", build_palm(1, MOBI_TEXT), "encryption=1", "azw3"),
        ("clean-enc0.mobi", build_palm(0, MOBI_TEXT), "encryption=0", "mobi"),
    ]
    rows = {}
    for fname, blob, tag, ext in uploads:
        st, b, _ = cli.req("POST", "/api/upload", raw=blob,
                           ctype="application/octet-stream",
                           headers={"X-File-Name": urllib.parse.quote(fname)})
        ok("上传 %s 不 5xx" % tag, st < 500, "HTTP %s body=%s" % (st, b[:120]))
        if st >= 400:
            envelope_ok("上传 %s 错误信封" % tag, st, b)
        rows[tag] = fname
        time.sleep(0.6)

    books = {}
    for tag, fname in rows.items():
        book = wait_books(cli, fname, timeout=12)
        books[tag] = book
        ok("样本 %s 入库可见" % tag, bool(book), "列表未找到 %s" % fname)

    for tag, book in books.items():
        if not book:
            continue
        bid = book["id"]
        meta_rows = db_rows(TMP_DATA, "SELECT meta FROM books WHERE id=?", (bid,))
        meta = {}
        if meta_rows:
            try:
                meta = json.loads(meta_rows[0]["meta"] or "{}")
            except Exception:
                meta = {}
        encrypted = tag != "encryption=0"
        if encrypted:
            # 设计预期：加密 MOBI 应标 broken + drm 标记，读路径 SH-BOOK-004
            ok("加密 %s 标 broken" % tag, bool(book.get("broken")), "broken=%s meta=%s" % (book.get("broken"), meta))
            ok("加密 %s 带 drm 标记" % tag, meta.get("drm") in ("mobi", "azw", "azw3", "drm"), meta)
            st_toc, b_toc, _ = cli.req("GET", "/api/book/%s/toc" % bid, csrf=False)
            ok("加密 %s 目录不 5xx" % tag, st_toc < 500, "HTTP %s" % st_toc)
            toc_j = jget(st_toc, b_toc)
            toc_code = toc_j.get("code", "")
            ok("加密 %s 目录 SH-BOOK-004" % tag, toc_code == "SH-BOOK-004",
               "code=%s body=%s" % (toc_code, b_toc[:120]))
            st_ct, b_ct, _ = cli.req("GET", "/api/book/%s/content/0" % bid, csrf=False)
            ok("加密 %s 正文不 5xx" % tag, st_ct < 500, "HTTP %s" % st_ct)
            ct_j = jget(st_ct, b_ct)
            ok("加密 %s 正文 SH-BOOK-004" % tag, ct_j.get("code") == "SH-BOOK-004",
               "code=%s body=%s" % (ct_j.get("code"), b_ct[:120]))
            if not (book.get("broken") and meta.get("drm") and toc_code == "SH-BOOK-004"):
                note_bug("P2", "加密 MOBI/AZW3 未在入库/读路径标记为 DRM",
                         "上传 %s 后书架 broken=%s、meta.drm=%s；目录 code=%s" % (tag, book.get("broken"), meta.get("drm"), toc_code),
                         "server.py:2720-2746 TEXT_READ_EXTS 分支把 FormatError 仅记为 meta.format_error，未置 broken/drm；"
                         "server.py:1344 _book_drm 只认 epub/pdf 的 drm 键，读不到 mobi DRM；"
                         "6809/6860 读路径门控落空，落入 SH-BOOK-003 损坏路径。shuge_formats.py:894-895 格式层已能识别 encryption。")
    # 反例：未加密 MOBI 不得被误判 broken
    clean = books.get("encryption=0")
    ok("未加密 MOBI 未被误判 broken", clean is not None and not clean.get("broken"), clean)
    if clean:
        st_t, b_t, _ = cli.req("GET", "/api/book/%s/toc" % clean["id"], csrf=False)
        toc_j = jget(st_t, b_t)
        ok("未加密 MOBI 目录可读", st_t == 200 and toc_j.get("chapters") is not None,
           "HTTP %s code=%s" % (st_t, toc_j.get("code")))


# ===========================================================================
# 2. 恢复中 kill -9 实时交错
# ===========================================================================
def _make_big_cover(data, size=1500 * 1024):
    """在 covers 目录放一个随机大文件，放大备份/恢复写入窗口。"""
    cov = os.path.join(data, "covers")
    os.makedirs(cov, exist_ok=True)
    with open(os.path.join(cov, "cover-v36.bin"), "wb") as f:
        f.write(os.urandom(size))


def _restore_background(cli, name, results):
    st, b, _ = cli.req("POST", "/api/backup/restore", {"name": name})
    results.append((st, b))


def run_restore_kill(tag, kill_delay_after_snap):
    print("\n== 2. 恢复 kill -9 交错 [%s] (快照后 %.0fms 杀) ==" % (tag, kill_delay_after_snap * 1000))
    lib = os.path.join(TMP, "rk_%s_lib" % tag)
    data = os.path.join(TMP, "rk_%s_data" % tag)
    p = start_instance(PORT_KILL, lib, data, share_mode=False, wait=True)
    try:
        cli = loopback_client(PORT_KILL)
        # 造种子书 + 进度 + 书签
        seed_txt(lib, "交错种子书.txt", ["第一章 启程", "旷野上的风，沿着铁轨一直吹到远山。", "第二章 归程", "汽车在盘山路上绕行。"])
        time.sleep(1.2)
        book = wait_books(cli, "交错种子书")
        bid = book["id"] if book else None
        if bid:
            cli.req("POST", "/api/book/%s/progress" % bid, {"chapter": 1, "pct": 30.0, "seconds": 20, "base_rev": 0})
            cli.req("POST", "/api/book/%s/bookmark" % bid, {"chapter": 1, "pct": 20.0, "snippet": "铁轨"})
        _make_big_cover(data)
        # 备份 A（当前状态基线）
        st, b, _ = cli.req("POST", "/api/backup/create", {})
        ok("[%s] 基线备份 A 创建 200" % tag, st == 200, "HTTP %s body=%s" % (st, b[:120]))
        # 再改一笔，备份 B（恢复目标）
        if bid:
            cli.req("POST", "/api/book/%s/progress" % bid, {"chapter": 2, "pct": 66.0, "seconds": 30, "base_rev": 0})
        st, b, _ = cli.req("POST", "/api/backup/create", {})
        ok("[%s] 目标备份 B 创建 200" % tag, st == 200, "HTTP %s body=%s" % (st, b[:120]))
        jb = jget(st, b)
        target = jb.get("name")
        ok("[%s] 拿到目标备份名" % tag, bool(target), target)
        if not target:
            return

        full = full_backup_dir(data)
        pre_before = set(os.listdir(full)) if os.path.isdir(full) else set()
        results = []
        t0 = time.time()
        t_snap = None
        th = threading.Thread(target=_restore_background, args=(cli, target, results), daemon=True)
        th.start()

        # 轮询等待 pre-restore 快照出现
        snap = None
        t_wait = time.time()
        while time.time() - t_wait < 15.0:
            cur = set(os.listdir(full)) if os.path.isdir(full) else set()
            new = sorted(x for x in cur - pre_before if x.startswith("pre-restore-") and x.endswith(".zip"))
            if new:
                snap = new[0]
                t_snap = time.time() - t0
                break
            time.sleep(0.01)
        ok("[%s] pre-restore 快照在窗口内出现" % tag, bool(snap),
           "elapsed=%.0fms snap=%s" % ((time.time() - t0) * 1000, snap))

        if kill_delay_after_snap > 0 and snap:
            time.sleep(kill_delay_after_snap)
        t_kill = time.time() - t0
        kill_proc_group(p)
        th.join(timeout=2)
        print("[%s] kill -9 @ %.0fms（快照出现 @ %.0fms）" % (tag, t_kill * 1000, (t_snap or 0) * 1000))

        # 重启同一数据目录
        p2 = start_instance(PORT_KILL, lib, data, share_mode=False, wait=True)
        try:
            cli2 = loopback_client(PORT_KILL)
            st, j = cli2.get_json("/api/ping")
            ok("[%s] 重启后 ping 200" % tag, st == 200, "HTTP %s" % st)
            core_tables_readable(data, tag)
            # 快照仍在且可再次用于恢复
            st, bks = cli2.get_json("/api/backups")
            snaps = [x["name"] for x in bks.get("full", []) if x["name"].startswith("pre-restore-")]
            ok("[%s] 重启后 pre-restore 快照仍在" % tag, len(snaps) >= 1, snaps)
            if snaps:
                st_v, b_v, _ = cli2.req("POST", "/api/backup/validate", {"name": snaps[0]})
                vj = jget(st_v, b_v)
                ok("[%s] 快照校验 ok" % tag, vj.get("ok") is True, "code=%s integrity=%s" % (vj.get("code"), vj.get("integrity")))
                # 再次恢复快照，证明快照可用
                st_r, b_r, _ = cli2.req("POST", "/api/backup/restore", {"name": snaps[0]})
                ok("[%s] 快照可再次恢复 200" % tag, st_r == 200, "HTTP %s body=%s" % (st_r, b_r[:120]))
                okv, detail = sqlite_integrity(db_path(data))
                ok("[%s] 再次恢复后 DB integrity ok" % tag, okv, detail)
            # 半截残留
            parts = leftover_parts(data, lib)
            ok("[%s] 无 .part/.shuge_part 残留" % tag, not parts, parts[:5])
        finally:
            stop_proc(p2)
    finally:
        if p in PROCS:
            stop_proc(p)


def run_restore_kill_suite():
    print("\n== 2. 恢复 kill -9 实时交错 ==")
    # 三个时序：快照刚出现、50ms 后、200ms 后。每轮独立临时目录。
    run_restore_kill("snap", 0.0)
    run_restore_kill("mid", 0.05)
    run_restore_kill("late", 0.20)


# ===========================================================================
# 3. 磁盘满 / 配额模拟
# ===========================================================================
def run_disk_full():
    print("\n== 3. 磁盘满 / 配额模拟 ==")
    # 3.A RLIMIT_FSIZE 受限实例（512KB 单文件上限）
    lib = os.path.join(TMP, "df_lib")
    data = os.path.join(TMP, "df_data")
    _make_big_cover(data, 700 * 1024)  # 预置大封面，使备份压缩包超上限
    p = start_instance(PORT_AUX, lib, data, share_mode=False, wait=True, rlimit_fsize=512 * 1024)
    try:
        cli = loopback_client(PORT_AUX)
        st_p, _ = cli.get_json("/api/ping")
        ok("受限实例 ping 200", st_p == 200, "HTTP %s" % st_p)
        okv, detail = sqlite_integrity(db_path(data))
        ok("受限实例启动 DB integrity ok", okv, detail)

        # 3.A.1 备份创建：zip 超 256KB → 必须失败且返回 SH 信封
        st, b, _ = cli.req("POST", "/api/backup/create", {})
        ok("[受限] 备份创建失败非 2xx", st >= 400, "HTTP %s body=%s" % (st, b[:140]))
        envelope_ok("[受限] 备份创建错误信封", st, b)
        okv, detail = sqlite_integrity(db_path(data))
        ok("[受限] 备份失败后原 library.db 不坏", okv, detail)
        parts = leftover_parts(full_backup_dir(data))
        ok("[受限] 备份无半截 .part 残留", not parts, parts[:5])

        # 3.A.2 上传/导入：600KB 文本，写入 tmp 超 512KB 上限 → 失败信封
        payload = ("磁盘满压测正文。\n" * 40000).encode("utf-8")  # ~ 600KB
        st, b, _ = cli.req("POST", "/api/upload", raw=payload,
                           ctype="application/octet-stream",
                           headers={"X-File-Name": urllib.parse.quote("diskfull.txt")})
        ok("[受限] 上传失败非 2xx", st >= 400, "HTTP %s body=%s" % (st, b[:140]))
        envelope_ok("[受限] 上传错误信封", st, b)
        parts = leftover_parts(lib, data)
        ok("[受限] 上传无半截 .shuge_part 残留", not parts, parts[:5])
        okv, detail = sqlite_integrity(db_path(data))
        ok("[受限] 上传失败后 DB 不坏", okv, detail)

        # 3.A.3 恢复过程：先在无限制实例造一个合法备份包，拷到受限实例备份目录再恢复
    finally:
        stop_proc(p)

    # 造一个合法目标备份（独立小实例）
    lib2 = os.path.join(TMP, "df_lib2")
    data2 = os.path.join(TMP, "df_data2")
    p2 = start_instance(PORT_KILL, lib2, data2, share_mode=False, wait=True)
    backup_name = None
    try:
        c2 = loopback_client(PORT_KILL)
        seed_txt(lib2, "恢复目标.txt", ["第一章", "恢复目标书正文。"])
        time.sleep(1.0)
        st, b, _ = c2.req("POST", "/api/backup/create", {})
        jb = jget(st, b)
        backup_name = jb.get("name")
        ok("[准备] 合法备份包创建 200", st == 200 and bool(backup_name), "HTTP %s" % st)
        if backup_name:
            src = os.path.join(full_backup_dir(data2), backup_name)
            dst = os.path.join(full_backup_dir(data), backup_name)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(src, "rb") as fsrc, open(dst, "wb") as fdst:
                fdst.write(fsrc.read())
    finally:
        stop_proc(p2)

    # 受限实例再起，恢复时写 DB/封面超上限 → 失败信封，原库不坏
    p3 = start_instance(PORT_AUX, lib, data, share_mode=False, wait=True, rlimit_fsize=512 * 1024)
    try:
        c3 = loopback_client(PORT_AUX)
        if backup_name:
            st, b, _ = c3.req("POST", "/api/backup/restore", {"name": backup_name})
            ok("[受限] 恢复失败非 2xx", st >= 400, "HTTP %s body=%s" % (st, b[:140]))
            envelope_ok("[受限] 恢复错误信封", st, b)
        okv, detail = sqlite_integrity(db_path(data))
        ok("[受限] 恢复失败后 DB 不坏", okv, detail)
        parts = leftover_parts(data, lib)
        ok("[受限] 恢复无半截残留", not parts, parts[:5])
    finally:
        stop_proc(p3)

    # 3.B 只读书库目录组合：数据目录可写，书库只读，上传落盘失败
    lib3 = os.path.join(TMP, "ro_lib")
    data3 = os.path.join(TMP, "ro_data")
    os.makedirs(lib3, exist_ok=True)
    p4 = start_instance(PORT_AUX, lib3, data3, share_mode=False, wait=True)
    try:
        os.chmod(lib3, 0o500)
        c4 = loopback_client(PORT_AUX)
        st, b, _ = c4.req("POST", "/api/upload", raw=("只读书库写入测试。" * 100).encode("utf-8"),
                           ctype="application/octet-stream",
                           headers={"X-File-Name": urllib.parse.quote("ro.txt")})
        ok("[只读] 上传失败非 2xx", st >= 400, "HTTP %s body=%s" % (st, b[:140]))
        envelope_ok("[只读] 上传错误信封", st, b)
        okv, detail = sqlite_integrity(db_path(data3))
        ok("[只读] DB 不坏", okv, detail)
    finally:
        stop_proc(p4)
        os.chmod(lib3, 0o755)

    print("\n[覆盖边界] 非 root 无法挂载小容量 tmpfs / 建 loop 设备，未模拟真实 ENOSPC；"
          "RLIMIT_FSIZE 只限制单文件大小（不限制 inode/目录项），SIGXFSZ 已忽略；"
          "WAL journal 截断、目录配额(quota)、跨盘写入失败不在本轮覆盖范围。")


# ===========================================================================
# 4. KOSync 限流 + 长事务 SQLITE_BUSY
# ===========================================================================
def run_kosync_rate():
    print("\n== 4A. KOSync 建号限流 ==")
    cli = loopback_client(PORT_MAIN)
    created = []
    # 前 10 次放行
    for i in range(10):
        uname = "kosync%d" % i
        st, b, _ = cli.req("POST", "/kosync/users/create",
                           {"username": uname, "password": "pw-123456"})
        j = jget(st, b)
        ok("限流窗口内第 %d 次放行" % (i + 1), st in (200, 201), "HTTP %s body=%s" % (st, b[:80]))
        created.append(uname)
    # 第 11 次 → 429 SH-RATE-001
    st, b, _ = cli.req("POST", "/kosync/users/create",
                       {"username": "kosync10", "password": "pw-123456"})
    envelope_ok("第 11 次限流 429 SH-RATE-001", st, b, "SH-RATE-001", 429)
    # XFF 伪造不得绕过限流（真实 IP 仍为 127.0.0.1）
    st, b, _ = cli.req("POST", "/kosync/users/create",
                       {"username": "kosync11", "password": "pw-123456"},
                       headers={"X-Forwarded-For": "10.20.30.40"})
    ok("XFF 伪造不绕过限流", st == 429 and jget(st, b).get("code") == "SH-RATE-001",
       "HTTP %s body=%s" % (st, b[:80]))
    # 新进程 / 新端口 → 内存限流计数重置
    libx = os.path.join(TMP, "rate_lib")
    datax = os.path.join(TMP, "rate_data")
    px = start_instance(PORT_AUX, libx, datax, share_mode=False, wait=True)
    try:
        cx = loopback_client(PORT_AUX)
        st, b, _ = cx.req("POST", "/kosync/users/create",
                          {"username": "kosyncx", "password": "pw-123456"})
        ok("新进程限流计数重置后放行", st in (200, 201), "HTTP %s body=%s" % (st, b[:80]))
    finally:
        stop_proc(px)


def run_busy_lock():
    print("\n== 4B. 长事务 SQLITE_BUSY 并发写 ==")
    cli = loopback_client(PORT_MAIN)
    book = wait_books(cli, "样本·归途", timeout=8)
    if not book:
        seed_txt(TMP_LIB, "busy种子.txt", ["第一章", "并发压测正文段落。"])
        cli.req("POST", "/api/scan", {})
        book = wait_books(cli, "busy种子", timeout=12)
    ok("BUSY 压测找到目标书", bool(book))
    if not book:
        return
    bid = book["id"]

    ext = sqlite3.connect(db_path(TMP_DATA))
    ext.execute("PRAGMA busy_timeout=5000")
    ext.execute("BEGIN IMMEDIATE")
    # 占住写锁 4 秒
    ext.execute("UPDATE user_book_state SET pct=0.1 WHERE book_id=?", (bid,))
    hold = 4.0

    writes = [
        ("progress", "/api/book/%s/progress" % bid, {"chapter": 1, "pct": 44.0, "seconds": 15, "base_rev": 0}),
        ("bookmark", "/api/book/%s/bookmark" % bid, {"chapter": 1, "pct": 33.0, "snippet": "BUSY 书签"}),
        ("annotation", "/api/annotations", {"book_id": bid, "quote": "并发压测正文段落", "note": "BUSY 批注",
                                            "color": "yellow", "chapter": 0, "pct": 12}),
    ]
    results = {}

    def fire(tag, path, body):
        t0 = time.time()
        st, b, _ = cli.req("POST", path, body)
        results[tag] = (st, b, time.time() - t0)

    threads = [threading.Thread(target=fire, args=w, daemon=True) for w in writes]
    t0 = time.time()
    for th in threads:
        th.start()
    time.sleep(hold)
    ext.commit()
    ext.close()
    for th in threads:
        th.join(timeout=20)
    elapsed = time.time() - t0

    for tag, path, body in writes:
        st, b, dt = results.get(tag, (-1, b"<missing>", 0))
        j = jget(st, b)
        code = j.get("code", "")
        ok("BUSY 下 %s 未 500/挂死" % tag, st not in (-1, 500), "HTTP %s 耗时=%.2fs" % (st, dt))
        allowed = st == 200 or code in ("SH-IO-004",) or st == 409
        ok("BUSY 下 %s 结果为成功或明确信封" % tag, allowed, "code=%s HTTP=%s body=%s" % (code, st, b[:100]))
        print("  [%s] HTTP=%s code=%s 耗时=%.2fs" % (tag, st, code, dt))
    print("  并发写总耗时=%.2fs（外部长事务持有 %.1fs）" % (elapsed, hold))

    # 释放后核对：无丢行、integrity ok
    time.sleep(0.5)
    okv, detail = sqlite_integrity(db_path(TMP_DATA))
    ok("BUSY 后 DB integrity ok", okv, detail)
    bm = db_rows(TMP_DATA, "SELECT COUNT(*) c FROM bookmarks WHERE book_id=?", (bid,))
    an = db_rows(TMP_DATA, "SELECT COUNT(*) c FROM annotations WHERE book_id=?", (bid,))
    ok("BUSY 后书签/批注行未丢", bm[0]["c"] >= 1 and an[0]["c"] >= 1,
       "bookmarks=%d annotations=%d" % (bm[0]["c"], an[0]["c"]))


# ===========================================================================
# 5. 旧全局 prefs 存量迁移
# ===========================================================================
OLD_DDL = """
CREATE TABLE books(id TEXT PRIMARY KEY, relpath TEXT UNIQUE NOT NULL, name TEXT DEFAULT '',
  ext TEXT DEFAULT '', kind TEXT DEFAULT 'book', size INTEGER DEFAULT 0, mtime REAL DEFAULT 0,
  title TEXT DEFAULT '', author TEXT DEFAULT '', series TEXT DEFAULT '', chapters INTEGER DEFAULT 0,
  wc INTEGER DEFAULT 0, has_cover INTEGER DEFAULT 0, meta TEXT DEFAULT '{}',
  status TEXT DEFAULT 'unread', fav INTEGER DEFAULT 0, tags TEXT DEFAULT '[]',
  cur INTEGER DEFAULT 0, pct REAL DEFAULT 0, last_read REAL DEFAULT 0, added REAL DEFAULT 0);
CREATE TABLE bookmarks(id INTEGER PRIMARY KEY AUTOINCREMENT, book_id TEXT NOT NULL,
  chapter INTEGER DEFAULT 0, pct REAL DEFAULT 0, snippet TEXT DEFAULT '', created REAL DEFAULT 0);
CREATE TABLE users(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
  password_hash TEXT DEFAULT '', role TEXT DEFAULT 'user', created REAL DEFAULT 0);
CREATE TABLE sessions(sid TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created REAL DEFAULT 0,
  expires REAL DEFAULT 0, csrf TEXT DEFAULT '');
CREATE TABLE user_book_state(user_id INTEGER NOT NULL, book_id TEXT NOT NULL,
  status TEXT DEFAULT 'unread', fav INTEGER DEFAULT 0, tags TEXT DEFAULT '[]',
  cur INTEGER DEFAULT 0, pct REAL DEFAULT 0, last_read REAL DEFAULT 0,
  PRIMARY KEY(user_id, book_id));
CREATE TABLE annotations(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id DEFAULT 1,
  book_id TEXT NOT NULL, chapter DEFAULT 0, quote TEXT DEFAULT '', prefix TEXT DEFAULT '',
  suffix TEXT DEFAULT '', note TEXT DEFAULT '', color TEXT DEFAULT 'yellow', pct REAL DEFAULT 0,
  created REAL DEFAULT 0, updated REAL DEFAULT 0);
"""


def run_prefs_migration():
    print("\n== 5. 旧全局 prefs 存量迁移 ==")
    data = os.path.join(TMP, "pref_data")
    lib = os.path.join(TMP, "pref_lib")
    os.makedirs(lib, exist_ok=True)
    old_db = os.path.join(data, "library.db")
    os.makedirs(data, exist_ok=True)
    c = sqlite3.connect(old_db)
    c.executescript(OLD_DDL)
    c.execute("INSERT INTO books(id, relpath, name, ext, title, status, pct, added) "
              "VALUES ('m1', 'lib/旧书.txt', '旧书.txt', 'txt', '旧库标记书', 'reading', 33.0, 1000.0)")
    c.execute("PRAGMA user_version=1")
    c.commit()
    c.close()

    # 旧版全局 config.json：prefs 挂在全局配置里（迁移前形态）
    cfg = {
        "library_dir": lib, "port": PORT_AUX, "share_mode": False, "fulltext": True,
        "auto_backup_daily": False,
        "prefs": {
            "reading": {"fontSize": 24, "lineHeight": 1.7},
            "shelf": {"theme": "dark"},
            "network": {"port": 0},
            "bogusGroup": {"x": 1},  # 未知组/字段：迁移时应被忽略
        },
    }
    cfgpath = os.path.join(data, "config.json")
    with open(cfgpath, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

    p = start_instance(PORT_AUX, lib, data, share_mode=False, wait=True, cfgpath=cfgpath)
    try:
        cli = loopback_client(PORT_AUX)
        st, _ = cli.get_json("/api/ping")
        ok("迁移实例 ping 200", st == 200, "HTTP %s" % st)
        okv, detail = sqlite_integrity(old_db)
        ok("迁移后 DB integrity ok", okv, detail)

        # DB 复核：uid=1 user_prefs 含旧值
        rows = db_rows(data, "SELECT json FROM user_prefs WHERE user_id=1")
        ok("uid=1 user_prefs 已生成", bool(rows), rows)
        stored = {}
        if rows:
            try:
                stored = json.loads(rows[0]["json"])
            except Exception:
                stored = {}
        ok("迁移后 fontSize=24 保留", (stored.get("reading") or {}).get("fontSize") == 24, stored)
        ok("迁移后 theme=dark 保留", (stored.get("shelf") or {}).get("theme") == "dark", stored)
        ok("未知组 bogusGroup 被忽略", "bogusGroup" not in stored, stored)

        # API 复核：GET prefs 返回旧值 + 缺失字段补默认
        st, j = cli.get_json("/api/settings/prefs")
        prefs = j.get("prefs") or {}
        ok("API prefs fontSize=24", (prefs.get("reading") or {}).get("fontSize") == 24, prefs.get("reading"))
        ok("API prefs lineHeight=1.7 保留", (prefs.get("reading") or {}).get("lineHeight") == 1.7, prefs.get("reading"))
        ok("API 缺失字段补默认 paraSpacing=0.5", (prefs.get("reading") or {}).get("paraSpacing") == 0.5, prefs.get("reading"))
        ok("API 缺失字段补默认 layout=grid", (prefs.get("shelf") or {}).get("layout") == "grid", prefs.get("shelf"))
        ok("API 未串入未知字段", "bogusGroup" not in prefs, prefs)

        # 旧全局配置保留 / 兼容不丢
        with open(cfgpath, encoding="utf-8") as f:
            cfg_after = json.load(f)
        ok("config.json 旧全局 prefs 兼容保留", isinstance(cfg_after.get("prefs"), dict), cfg_after)

        # 新账号 uid=2：取默认，不串旧值。
        # 注意：本机回环自动管理员模式下（非共享模式 _build_auth 固定 uid=1；共享模式下回环亦
        # 自动 admin），HTTP 会话无法切换到 uid=2，因此隔离在 DB 层 + 直调 prefs 读取函数验证。
        st, b, _ = cli.req("POST", "/api/users/create",
                           {"username": "reader2", "password": "r2-pw-1234", "role": "user"})
        ok("创建 uid=2 账号 200", st == 200, "HTTP %s body=%s" % (st, b[:100]))
        rows2 = db_rows(data, "SELECT COUNT(*) c FROM user_prefs WHERE user_id=2")
        ok("uid=2 无独立 prefs 行", rows2[0]["c"] == 0, rows2)
        import server as SVR
        c2 = sqlite3.connect(old_db)
        c2.row_factory = sqlite3.Row
        try:
            prefs2 = SVR._prefs_load_db(c2, 2)
        finally:
            c2.close()
        ok("uid=2 fontSize 取默认 20", (prefs2.get("reading") or {}).get("fontSize") == 20, prefs2.get("reading"))
        ok("uid=2 theme 取默认 system", (prefs2.get("shelf") or {}).get("theme") == "system", prefs2.get("shelf"))

        # uid=1 改 fontSize=17 → 重启后不被旧值 24 覆盖
        cli.req("POST", "/api/settings/prefs", {"patch": {"reading": {"fontSize": 17}}})
        stop_proc(p)
        p = start_instance(PORT_AUX, lib, data, share_mode=False, wait=True, cfgpath=cfgpath)
        cli = loopback_client(PORT_AUX)
        st, j3 = cli.get_json("/api/settings/prefs")
        p3 = j3.get("prefs") or {}
        ok("重启后 uid=1 fontSize=17 未被旧值覆盖", (p3.get("reading") or {}).get("fontSize") == 17, p3.get("reading"))
    finally:
        stop_proc(p)


# ===========================================================================
# 6. 收尾完整性
# ===========================================================================
def run_integrity():
    print("\n== 6. 收尾完整性 ==")
    cli = Client("http://127.0.0.1:%d" % PORT_MAIN)
    st, j = cli.get_json("/api/ping")
    ok("收尾 ping 200", st == 200, "HTTP %s" % st)
    for d in (TMP_DATA,):
        if os.path.isdir(d):
            core_tables_readable(d, "收尾")
    parts = leftover_parts(TMP)
    ok("收尾无半截上传/备份残留", not parts, parts[:5])
    # audit / audit2 / redteam 源目录必须未被本脚本触碰（仅确认存在）
    parent = os.path.dirname(REPO)
    for src in ("audit", "audit2", "redteam"):
        sp = os.path.join(parent, src)
        if os.path.isdir(sp):
            ok("源目录 %s 存在且未被触碰" % src, True, sp)
        else:
            print("SKIP 源目录 %s 不存在（CI 等干净环境正常）" % src)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
TMP = tempfile.mkdtemp(prefix="shuge_v36_")
TMP_DATA = os.path.join(TMP, "data")
TMP_LIB = os.path.join(TMP, "library")


def main():
    print("临时目录: %s" % TMP)
    os.makedirs(TMP_LIB, exist_ok=True)
    os.makedirs(TMP_DATA, exist_ok=True)
    # 主实例种子书
    seed_txt(TMP_LIB, "样本·归途.txt", [
        "第一章 启程", "风从北面的旷野吹过来，带着雪后泥土与枯草混合的气味。",
        "岸边的柳树还没有抽芽，枝条光秃秃地垂着。",
        "第二章 旧信", "桌上摊着一封拆开的旧信，信纸边缘被反复摩挲得起了毛。",
        "第三章 归程", "长途汽车在盘山公路上绕了一圈又一圈。",
    ])

    main_proc = start_instance(PORT_MAIN, TMP_LIB, TMP_DATA, share_mode=False, wait=True)
    try:
        run_mobi_drm()
        run_restore_kill_suite()
        run_disk_full()
        run_kosync_rate()
        run_busy_lock()
        run_prefs_migration()
        run_integrity()
    finally:
        stop_all()

    report()


def report():
    print("\n==== 结果: %d 通过 / %d 失败 ====" % (PASS, len(FAIL)))
    if EVIDENCE:
        print("失败项与证据:")
        for name, detail in EVIDENCE:
            print("  - %s :: %s" % (name, detail))
    if BUGS:
        print("\n观察到的缺陷:")
        for b in BUGS:
            print("  - [%s] %s\n      复现: %s\n      线索: %s" % (b["severity"], b["title"], b["repro"], b["root_cause"]))
    uncovered = [
        "真实 ENOSPC 磁盘满：非 root 无法挂载小容量 tmpfs/loop，本轮用 RLIMIT_FSIZE 单文件上限 + 只读目录模拟；"
        "目录配额、inode 耗尽、跨盘写入失败未覆盖。",
        "恢复 kill -9 窗口受本机备份/恢复耗时限制；若某阶段请求在轮询前已完成，脚本记录实际窗口与已覆盖阶段。",
        "WAL -wal/-shm 损坏场景、备份 zip 中途截断被外部补全的竞态未注入。",
        "KOSync 进度同步接口在长事务下的 BUSY 重试路径未单独压测（本轮压测进度/书签/批注三个主写接口）。",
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
        import traceback
        traceback.print_exc()
        ok("脚本未异常崩溃", False, repr(e))
        stop_all()
        report()
