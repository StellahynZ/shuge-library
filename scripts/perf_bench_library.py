#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
perf_bench_library.py — 合成书库性能基线基准（只读、临时库、独立端口、结束清理）；当前基线只跑 1k（5k/10k 按用户决定不测）。

用途
----
在隔离的临时数据目录 / 临时书库上，对星流书阁服务端做规模基线测量，产出结构化 JSON：
  - 冷启动：空库扫描入库耗时（解析入库 / FTS 建索引分段计时）、就绪耗时；
  - 热启动：同库重启到列表就绪耗时；
  - 列表 / 首屏 bootstrap / 搜索（冷 / 暖，中文 + 英文）/ 开书详情 / 目录 / 翻章延迟；
  - 10 并发列表吞吐；
  - 服务端 RSS 峰值；library.db / fulltext.db 体积；gzip 后 app.js 体积；
  - 硬件 / OS / 日期 / commit / Python / SQLite 版本与测试口径。

约束（与产品代码解耦）
--------------------
  * 只新增本脚本，不修改 server.py / shuge_*.py / web/ / 文档 / 版本号；
  * 每个规模使用独立临时 data-dir、独立端口（默认 18811/18812）、临时书库目录；
  * 服务从仓库快照（git archive HEAD）启动，避免并行改码影响；
  * 不调用任何付费云工具；大文件临时目录测完即清理，仅保留汇总 JSON。

用法
----
    python3 scripts/perf_bench_library.py                      # 全量三档
    python3 scripts/perf_bench_library.py --scales 1000      # 只测 1k
    python3 scripts/perf_bench_library.py --repo /path/to/repo --out research/perf_16
    python3 scripts/perf_bench_library.py --keep              # 保留临时大目录便于排查
"""

import argparse
import concurrent.futures
import datetime
import gzip
import json
import os
import platform
import random
import re
import shutil
import signal
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

# --------------------------------------------------------------------------- #
# 基础路径
# --------------------------------------------------------------------------- #
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR_DEFAULT = os.path.dirname(SCRIPT_DIR)

PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

CN_AUTHORS = ["青崖客", "南屿", "沈照野", "林晚舟", "顾长庚", "苏叶白", "江叙", "温以凡"]
EN_AUTHORS = ["V. Hale", "M. Okafor", "L. Thorne", "R. Finch", "K. Marlowe"]
SERIES = ["星岚城纪事", "雾海拾遗", "旧日回声", "长夜行旅", "荒原灯火"]

CN_BODY = [
    "风从长街的尽头吹过来，卷起檐下悬着的铜铃，响声落进暮色里。",
    "他翻开书页，字迹被灯光晒得微微发暖，窗外的星岚城正慢慢亮起万家灯火。",
    "传闻星岚城的每一块青石底下，都埋着一段没有说出口的往事。",
    "脚步声在回廊里叠在一起，像潮水退去后留在沙上的纹路。",
    "夜色漫过窗棂，案头的灯花轻轻爆了一下，把影子投在墙上。",
    "她把信折好收进怀里，转身走进雾气尚未散尽的清晨。",
    "旧书架上的书排得满满当当，纸页间夹着往年留下的叶脉书签。",
    "雨打在青瓦上，声音疏疏落落，屋里的茶气氤氲成一团白雾。",
]
EN_BODY = [
    "The rain had not stopped for three days, and the narrow streets of the old town glinted like wet glass.",
    "She followed the river past the stone bridge, where starfall was said to burn above the eastern hills.",
    "The archive room smelled of dust and dried ink, its shelves crowded with unspoken histories.",
    "He turned the page slowly, letting the lamplight settle on the faded handwriting.",
    "A cold wind came off the moor, carrying the faint sound of a bell across the moorland.",
    "The letter was folded twice and tucked beneath the lining of her coat before she left.",
]
# 固定可检索关键词（保证冷 / 暖搜索都有命中；中文 3 字命中 trigram，英文整词命中）
KW_CN = "星岚城"
KW_EN = "starfall"

CHAPTER_TITLES_CN = ["启程", "风起", "旧事", "灯影", "归途", "潮汐", "长歌", "夜雨", "远山", "归舟"]
CHAPTER_TITLES_EN = ["Chapter One", "Chapter Two", "Chapter Three", "Chapter Four",
                     "Chapter Five", "Chapter Six", "Chapter Seven", "Chapter Eight"]


# --------------------------------------------------------------------------- #
# 环境信息采集
# --------------------------------------------------------------------------- #
def _read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def collect_env(repo_dir, commit):
    cpu_model = ""
    cpu_cores = 0
    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("model name"):
                    cpu_model = line.split(":", 1)[1].strip()
                elif line.startswith("processor"):
                    cpu_cores += 1
    except OSError:
        pass
    mem_total_kb = 0
    mem_avail_kb = 0
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal"):
                    mem_total_kb = int(line.split()[1])
                elif line.startswith("MemAvailable"):
                    mem_avail_kb = int(line.split()[1])
    except OSError:
        pass
    # 磁盘类型：读 /sys/block/*/queue/rotational；容器内多为 loop/overlay，标注未知
    import glob as _glob
    rotational = []
    for rp in _glob.glob("/sys/block/*/queue/rotational"):
        try:
            dev = rp.split("/")[3]
            rotational.append((dev, open(rp).read().strip()))
        except OSError:
            pass
    disk_kind = "unknown"
    rots = [v for _, v in rotational]
    if rots and all(v == "0" for v in rots):
        disk_kind = "non-rotational (SSD/NVMe-like, rotational=0)"
    elif rots:
        disk_kind = "rotational/loop/overlay (rotational=1; backing media unknown in container)"
    fs_root = os.statvfs("/")
    fs_home = os.statvfs("/home/user") if os.path.isdir("/home/user") else fs_root
    env = {
        "captured_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "os": platform.platform(),
        "kernel": platform.release(),
        "os_release": _read_text("/etc/os-release").split("\n")[0],
        "python": sys.version.split()[0],
        "python_executable": sys.executable,
        "sqlite": sqlite3.sqlite_version,
        "cpu_model": cpu_model,
        "cpu_vcores": cpu_cores,
        "mem_total_kb": mem_total_kb,
        "mem_available_kb": mem_avail_kb,
        "disk": disk_kind,
        "disk_rotational": rotational,
        "root_fs_avail_bytes": fs_root.f_bavail * fs_root.f_frsize,
        "home_fs_avail_bytes": fs_home.f_bavail * fs_home.f_frsize,
        "repo_dir": repo_dir,
        "commit": commit,
        "hostname": platform.node(),
        "machine": platform.machine(),
    }
    return env


def git_head(repo_dir, ref="HEAD"):
    try:
        out = subprocess.run(["git", "-C", repo_dir, "rev-parse", ref],
                             capture_output=True, text=True, check=True, timeout=10)
        return out.stdout.strip()
    except Exception:
        return "unknown"


# --------------------------------------------------------------------------- #
# 合成书生成
# --------------------------------------------------------------------------- #
def _cn_paragraph(rng, long_book):
    n = rng.randint(2, 4 if long_book else 2)
    parts = []
    for _ in range(n):
        s = rng.choice(CN_BODY)
        if rng.random() < 0.35:
            s = s.replace(KW_CN, KW_CN)  # 保留关键词
        parts.append(s)
    parts.append("他抬眼望向远方，记起星岚城的灯火与 starfall 般的夜色。")
    return "".join(parts)


def _en_paragraph(rng, long_book):
    n = rng.randint(2, 3 if long_book else 2)
    parts = [rng.choice(EN_BODY) for _ in range(n)]
    parts.append("She looked back toward the eastern hills, where starfall lit the ridge above the valley.")
    return " ".join(parts)


def _txt_body(rng, chapters, long_book):
    lines = []
    for ci, title in enumerate(chapters):
        lines.append("第%d章 %s" % (ci + 1, title))
        paras = rng.randint(3, 8 if long_book else 5)
        for _ in range(paras):
            if rng.random() < 0.5:
                lines.append(_cn_paragraph(rng, long_book))
            else:
                lines.append(_en_paragraph(rng, long_book))
        lines.append("")
    return "\n".join(lines)


def _epub_xhtml(title, body):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="zh">\n'
        "<head><title>%s</title></head>\n"
        "<body><h2>%s</h2><p>%s</p></body>\n</html>\n"
        % (title, title, body)
    )


def _write_epub(path, bid, title, author, chapters, rng, long_book):
    manifest_items = []
    spine_items = []
    chapter_files = []
    for ci, ct in enumerate(chapters):
        cid = "ch%d" % (ci + 1)
        href = "ch%d.xhtml" % (ci + 1)
        body = _cn_paragraph(rng, long_book) if rng.random() < 0.5 else _en_paragraph(rng, long_book)
        chapter_files.append((href, _epub_xhtml(ct, body)))
        manifest_items.append('    <item id="%s" href="%s" media-type="application/xhtml+xml"/>' % (cid, href))
        spine_items.append('    <itemref idref="%s"/>' % cid)

    container = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        "  <rootfiles>\n"
        '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
        "  </rootfiles>\n</container>\n"
    )
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" xml:lang="zh" unique-id="bid">\n'
        "  <metadata xmlns:dc=\"http://purl.org/dc/elements/1.1/\">\n"
        '    <dc:identifier id="bid">%s</dc:identifier>\n'
        "    <dc:title>%s</dc:title>\n"
        "    <dc:creator>%s</dc:creator>\n"
        "    <dc:language>zh</dc:language>\n"
        "  </metadata>\n"
        "  <manifest>\n%s\n  </manifest>\n"
        "  <spine>\n%s\n  </spine>\n"
        "</package>\n"
        % (bid, title, author, "\n".join(manifest_items), "\n".join(spine_items))
    )

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        # mimetype 必须是第一个条目且不压缩（EPUB 规范）
        zi = zipfile.ZipInfo("mimetype")
        zi.compress_type = zipfile.ZIP_STORED
        z.writestr(zi, "application/epub+zip")
        z.writestr("META-INF/container.xml", container)
        z.writestr("OEBPS/content.opf", opf)
        for href, content in chapter_files:
            z.writestr("OEBPS/" + href, content)


def generate_library(lib_dir, n, seed):
    """生成 n 本合成书（约 70% TXT / 30% EPUB，长短混合）。返回统计字典。"""
    rng = random.Random(seed)
    os.makedirs(lib_dir, exist_ok=True)
    counts = {"txt": 0, "epub": 0, "long": 0}
    total_bytes = 0
    t0 = time.time()
    for i in range(n):
        long_book = rng.random() < 0.06
        if long_book:
            counts["long"] += 1
        use_epub = (i % 10) >= 7  # 30% EPUB
        if long_book:
            n_ch = rng.randint(8, 13)
        elif use_epub:
            n_ch = rng.randint(2, 6)  # EPUB 至少 2 章，便于测中间章翻章
        else:
            n_ch = rng.randint(1, 6)
        cn = rng.random() < 0.5
        titles = CHAPTER_TITLES_CN if cn else CHAPTER_TITLES_EN
        chapters = [titles[c % len(titles)] for c in range(n_ch)]
        series = rng.choice(SERIES)
        title = "%s 第%05d" % (series, i + 1)
        author = rng.choice(CN_AUTHORS if cn else EN_AUTHORS)
        bid = "perf%010d" % i
        if use_epub:
            fname = "%s 作者：%s.epub" % (title, author)
            fpath = os.path.join(lib_dir, fname)
            _write_epub(fpath, bid, title, author, chapters, rng, long_book)
            counts["epub"] += 1
        else:
            fname = "%s 作者：%s.txt" % (title, author)
            fpath = os.path.join(lib_dir, fname)
            with open(fpath, "w", encoding="utf-8") as f:
                f.write(_txt_body(rng, chapters, long_book))
            counts["txt"] += 1
        total_bytes += os.path.getsize(fpath)
    counts["bytes"] = total_bytes
    counts["elapsed_s"] = round(time.time() - t0, 3)
    return counts


# --------------------------------------------------------------------------- #
# HTTP 工具
# --------------------------------------------------------------------------- #
def http_get(base, path, timeout=30):
    url = base + path
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with PROXY_OPENER.open(req, timeout=timeout) as resp:
            raw = resp.read()
            elapsed = (time.time() - t0) * 1000.0
            payload = json.loads(raw.decode("utf-8")) if raw else {}
            return elapsed, resp.status, payload, len(raw)
    except urllib.error.HTTPError as e:
        try:
            body = e.read()
        except Exception:
            body = b""
        return (time.time() - t0) * 1000.0, e.code, {"error": str(e)}, len(body)
    except Exception as e:
        return (time.time() - t0) * 1000.0, 0, {"error": repr(e)}, 0


def pct(samples, p):
    if not samples:
        return None
    s = sorted(samples)
    k = (len(s) - 1) * p / 100.0
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] if f == c else s[f] + (s[c] - s[f]) * (k - f)


def summarize(samples):
    if not samples:
        return {"n": 0, "mean_ms": None, "p50_ms": None, "p95_ms": None, "min_ms": None, "max_ms": None}
    return {
        "n": len(samples),
        "mean_ms": round(statistics.mean(samples), 2),
        "p50_ms": round(pct(samples, 50), 2),
        "p95_ms": round(pct(samples, 95), 2),
        "min_ms": round(min(samples), 2),
        "max_ms": round(max(samples), 2),
        "samples_ms": [round(x, 2) for x in samples],
    }


def bench_endpoint(base, path, warmup, repeats, timeout=30):
    for _ in range(warmup):
        http_get(base, path, timeout)
    samples = []
    statuses = []
    bytes_samples = []
    for _ in range(repeats):
        ms, code, _, nbytes = http_get(base, path, timeout)
        samples.append(ms)
        statuses.append(code)
        bytes_samples.append(nbytes)
    out = summarize(samples)
    out["statuses"] = sorted(set(statuses))
    if bytes_samples:
        out["resp_bytes_p50"] = int(pct(bytes_samples, 50))
        out["resp_bytes_max"] = max(bytes_samples)
    return out


def bench_concurrent(base, path, workers, total, timeout=30):
    def one(_):
        t0 = time.time()
        ms, code, payload, nbytes = http_get(base, path, timeout)
        return ms, code, payload, nbytes, (time.time() - t0)

    t0 = time.time()
    codes = []
    samples = []
    bytes_samples = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(one, i) for i in range(total)]
        for fu in concurrent.futures.as_completed(futs):
            ms, code, _, nbytes, _ = fu.result()
            samples.append(ms)
            codes.append(code)
            bytes_samples.append(nbytes)
    wall = time.time() - t0
    out = summarize(samples)
    out["workers"] = workers
    out["total"] = total
    out["wall_s"] = round(wall, 3)
    out["rps"] = round(total / wall, 2) if wall > 0 else None
    out["statuses"] = sorted(set(codes))
    if bytes_samples:
        out["resp_bytes_p50"] = int(pct(bytes_samples, 50))
    return out


# --------------------------------------------------------------------------- #
# 服务实例
# --------------------------------------------------------------------------- #
class Instance:
    def __init__(self, repo_dir, lib_dir, data_dir, port, log_path):
        self.repo_dir = repo_dir
        self.lib_dir = lib_dir
        self.data_dir = data_dir
        self.port = port
        self.log_path = log_path
        self.proc = None
        self.base = "http://127.0.0.1:%d" % port
        self._rss_stop = False
        self._rss_thread = None
        self.rss_peak_kb = 0
        self.rss_current_kb = 0

    def _write_config(self):
        os.makedirs(self.data_dir, exist_ok=True)
        cfg = {
            "library_dir": self.lib_dir,
            "port": self.port,
            "share_mode": False,
            "fulltext": True,
            "auto_backup_daily": False,
            "assistant_enabled": False,
            "prefs": {},
        }
        with open(os.path.join(self.data_dir, "config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)

    def _rss_sampler(self):
        while not self._rss_stop:
            try:
                with open("/proc/%d/status" % self.proc.pid, "r", encoding="utf-8") as f:
                    for line in f:
                        if line.startswith("VmHWM"):
                            self.rss_peak_kb = max(self.rss_peak_kb, int(line.split()[1]))
                        elif line.startswith("VmRSS"):
                            self.rss_current_kb = int(line.split()[1])
            except OSError:
                pass
            time.sleep(0.3)

    def launch(self):
        self._write_config()
        os.makedirs(self.data_dir, exist_ok=True)
        self._log = open(self.log_path, "wb")
        env = dict(os.environ)
        env["SHUGE_HOST"] = "127.0.0.1"
        env["SHUGE_NO_BROWSER"] = "1"
        cmd = [
            sys.executable, os.path.join(self.repo_dir, "server.py"),
            "--port", str(self.port),
            "--library", self.lib_dir,
            "--data-dir", self.data_dir,
            "--config", os.path.join(self.data_dir, "config.json"),
            "--no-browser",
        ]
        self.proc = subprocess.Popen(
            cmd, cwd=self.repo_dir, stdout=self._log, stderr=subprocess.STDOUT,
            env=env, preexec_fn=os.setsid)
        self._rss_stop = False
        self._rss_thread = __import__("threading").Thread(target=self._rss_sampler, daemon=True)
        self._rss_thread.start()

    def stop(self):
        self._rss_stop = True
        if self.proc and self.proc.poll() is None:
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
                self.proc.wait(timeout=6)
            except Exception:
                try:
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
                except Exception:
                    pass
        try:
            self._log.close()
        except Exception:
            pass
        if self._rss_thread:
            self._rss_thread.join(timeout=2)

    def get(self, path, timeout=30):
        return http_get(self.base, path, timeout)

    def wait_ping(self, timeout=120):
        t0 = time.time()
        while time.time() - t0 < timeout:
            _, code, _, _ = self.get("/api/ping", timeout=3)
            if code and code < 500:
                return True
            time.sleep(0.3)
        return False

    def health(self):
        _, code, payload, _ = self.get("/api/health", timeout=5)
        return payload if code == 200 else {}

    def fts_status(self):
        _, code, payload, _ = self.get("/api/fts/status", timeout=10)
        return payload if code == 200 else {}

    def scan_status(self):
        _, code, payload, _ = self.get("/api/scan", timeout=10)
        return payload if code == 200 else {}

    def wait_ready_cold(self, timeout=1800):
        """等待冷启动：扫描入库 + FTS 建索引全部完成。返回分段计时字典。"""
        t0 = time.time()
        scan_done_at = None
        fts_done_at = None
        last = {}
        while time.time() - t0 < timeout:
            h = self.health()
            sc = self.scan_status()
            fts = self.fts_status()
            last = {"health": h, "scan": sc, "fts": fts}
            scan_running = bool(h.get("scan_running"))
            fts_running = bool(h.get("fts_running"))
            scan_finished = float(sc.get("finished") or 0) > 0
            fts_finished = float(fts.get("finished") or 0) > 0
            pending = int(fts.get("pending_books") or 0)
            if scan_done_at is None and scan_finished and not scan_running:
                scan_done_at = time.time()
            if fts_done_at is None and fts_finished and not fts_running and pending == 0:
                fts_done_at = time.time()
            if scan_done_at and fts_done_at:
                break
            time.sleep(0.5)
        now = time.time()
        out = {
            "ready": bool(scan_done_at and fts_done_at),
            "server_up_s": None,
            "scan_db_s": round(scan_done_at - t0, 3) if scan_done_at else None,
            "fts_index_s": round(fts_done_at - scan_done_at, 3) if fts_done_at and scan_done_at else None,
            "cold_total_s": round(fts_done_at - t0, 3) if fts_done_at else None,
            "elapsed_s": round(now - t0, 3),
            "last": last,
        }
        return out

    def wait_ready_hot(self, n, timeout=300):
        """热启动：等到列表 total == n（库已存在，DB 立即可读）。"""
        t0 = time.time()
        ready_at = None
        rescan_done_at = None
        while time.time() - t0 < timeout:
            _, _, payload, _ = self.get("/api/books?limit=1", timeout=10)
            total = int(payload.get("total") or 0)
            if ready_at is None and total == n:
                ready_at = time.time()
            h = self.health()
            sc = self.scan_status()
            if rescan_done_at is None and float(sc.get("finished") or 0) > 0 and not h.get("scan_running"):
                rescan_done_at = time.time()
            if ready_at and rescan_done_at:
                break
            time.sleep(0.3)
        now = time.time()
        return {
            "ready": bool(ready_at),
            "ready_s": round(ready_at - t0, 3) if ready_at else None,
            "rescan_s": round(rescan_done_at - t0, 3) if rescan_done_at else None,
            "elapsed_s": round(now - t0, 3),
            "observed_total": total,
        }


def db_sizes(data_dir):
    def sz(name):
        p = os.path.join(data_dir, name)
        return os.path.getsize(p) if os.path.isfile(p) else 0

    covers = 0
    cdir = os.path.join(data_dir, "covers")
    if os.path.isdir(cdir):
        for root, _, files in os.walk(cdir):
            for fn in files:
                try:
                    covers += os.path.getsize(os.path.join(root, fn))
                except OSError:
                    pass
    lib_total = sz("library.db") + sz("library.db-wal") + sz("library.db-shm")
    fts_total = sz("fulltext.db") + sz("fulltext.db-wal") + sz("fulltext.db-shm")
    return {
        "library_db_bytes": sz("library.db"),
        "library_db_wal_bytes": sz("library.db-wal"),
        "library_db_shm_bytes": sz("library.db-shm"),
        "library_db_total_bytes": lib_total,
        "fulltext_db_bytes": sz("fulltext.db"),
        "fulltext_db_wal_bytes": sz("fulltext.db-wal"),
        "fulltext_db_shm_bytes": sz("fulltext.db-shm"),
        "fulltext_db_total_bytes": fts_total,
        "covers_bytes": covers,
    }


def collect_book_samples(base, n):
    """取一本 TXT 和一本 EPUB 作为开书 / 目录 / 翻章测量样本。"""
    _, _, payload, _ = http_get(base, "/api/books?limit=300", timeout=30)
    items = payload.get("items") or []
    txt = next((b for b in items if (b.get("ext") or "") == "txt"), None)
    epub = next((b for b in items if (b.get("ext") or "") == "epub"), None)
    return {"txt": txt, "epub": epub, "listed_total": len(items)}


def measure_reading_flow(base, book, label):
    out = {}
    if not book:
        return {label: {"error": "no sample book"}}
    bid = book["id"]
    out["detail"] = bench_endpoint(base, "/api/book/%s" % bid, WARMUP, REPEATS)
    _, _, detail, _ = http_get(base, "/api/book/%s" % bid, timeout=10)
    toc_book = detail.get("book") or book
    out["toc"] = bench_endpoint(base, "/api/book/%s/toc" % bid, WARMUP, REPEATS)
    _, _, toc, _ = http_get(base, "/api/book/%s/toc" % bid, timeout=10)
    chapters = toc.get("chapters") or []
    n_ch = len(chapters)
    out["toc_chapters"] = n_ch
    if n_ch >= 1:
        out["content_first"] = bench_endpoint(base, "/api/book/%s/content/0" % bid, WARMUP, REPEATS)
    mid = n_ch // 2 if n_ch > 1 else 0
    if n_ch > 1:
        out["content_mid"] = bench_endpoint(base, "/api/book/%s/content/%d" % (bid, mid), WARMUP, REPEATS)
    out["book_id"] = bid
    out["title"] = toc_book.get("title") or toc_book.get("name")
    return {label: out}


# --------------------------------------------------------------------------- #
# 单档基准
# --------------------------------------------------------------------------- #
def run_scale(n, args, work_root, env):
    scale_dir = os.path.join(work_root, "scale_%d" % n)
    lib_dir = os.path.join(scale_dir, "library")
    data_dir = os.path.join(scale_dir, "data")
    log_path = os.path.join(scale_dir, "server.log")
    os.makedirs(scale_dir, exist_ok=True)

    result = {"n": n, "scale_dir": scale_dir}

    # 1) 生成合成书
    gen = generate_library(lib_dir, n, seed=20261230 + n)
    result["generated"] = gen
    print("[perf] n=%d 生成完成: txt=%d epub=%d long=%d bytes=%d (%.1fs)"
          % (n, gen["txt"], gen["epub"], gen["long"], gen["bytes"], gen["elapsed_s"]), flush=True)

    inst = Instance(args.repo, lib_dir, data_dir, args.port_base, log_path)
    issues = []
    cold = {}
    hot = {}

    try:
        # 2) 冷启动实例
        t_launch = time.time()
        inst.launch()
        up_ok = inst.wait_ping(timeout=120)
        cold["server_up_s"] = round(time.time() - t_launch, 3) if up_ok else None
        if not up_ok:
            issues.append("冷启动服务未在超时内就绪（ping 失败）")
            result["cold"] = cold
            result["issues"] = issues
            return result

        ready = inst.wait_ready_cold(timeout=args.cold_timeout)
        cold["ready"] = ready["ready"]
        cold["server_up_s"] = cold["server_up_s"]
        cold["scan_db_s"] = ready["scan_db_s"]
        cold["fts_index_s"] = ready["fts_index_s"]
        cold["cold_total_s"] = ready["cold_total_s"]
        cold["wait_elapsed_s"] = ready["elapsed_s"]
        if not ready["ready"]:
            issues.append("冷启动未在超时内完成扫描 / FTS 索引（见 wait_ready_cold.last）")

        fts = inst.fts_status()
        cold["fts"] = {
            "indexed_books": fts.get("indexed_books"),
            "pending_books": fts.get("pending_books"),
            "total_books": fts.get("total_books"),
            "db_bytes": fts.get("db_bytes"),
            "running": fts.get("running"),
            "phase": fts.get("phase"),
        }
        cold["db"] = db_sizes(data_dir)
        cold["rss_peak_kb"] = inst.rss_peak_kb
        cold["rss_current_kb"] = inst.rss_current_kb

        # 3) 冷启动后测量各端点（暖身 + 重复）
        cold["endpoints"] = {}
        ep = cold["endpoints"]
        ep["bootstrap"] = bench_endpoint(inst.base, "/api/bootstrap", WARMUP, REPEATS)
        ep["list_limit200"] = bench_endpoint(inst.base, "/api/books?limit=200", WARMUP, REPEATS)
        ep["list_limit200_slim"] = bench_endpoint(inst.base, "/api/books?limit=200&slim=1", WARMUP, REPEATS)
        ep["list_offset200"] = bench_endpoint(inst.base, "/api/books?limit=200&offset=200", WARMUP, REPEATS)

        # 搜索：冷（首次）+ 暖（重复）；中文 / 英文
        def search_pair(kw):
            cold_ms, code, _, _ = http_get(inst.base, "/api/search?q=" + urllib.parse.quote(kw), timeout=20)
            warm = bench_endpoint(inst.base, "/api/search?q=" + urllib.parse.quote(kw), WARMUP, REPEATS)
            return {"cold_ms": round(cold_ms, 2), "cold_status": code, "warm": warm}

        ep["search_cn"] = search_pair(KW_CN)
        ep["search_en"] = search_pair(KW_EN)

        samples = collect_book_samples(inst.base, n)
        cold["samples"] = {"listed_total": samples["listed_total"],
                           "has_txt": bool(samples["txt"]), "has_epub": bool(samples["epub"])}
        if samples["txt"]:
            cold["endpoints"].update(measure_reading_flow(inst.base, samples["txt"], "txt"))
        if samples["epub"]:
            cold["endpoints"].update(measure_reading_flow(inst.base, samples["epub"], "epub"))

        # 10 并发列表吞吐
        cold["concurrent_list"] = bench_concurrent(
            inst.base, "/api/books?limit=200", args.concurrency, args.concurrency_requests)

        # 4) 热启动：同库重启
        inst.stop()
        hot_port = args.port_base + 1
        hot_log = os.path.join(scale_dir, "server_hot.log")
        inst_hot = Instance(args.repo, lib_dir, data_dir, hot_port, hot_log)
        t_hot = time.time()
        inst_hot.launch()
        up_ok = inst_hot.wait_ping(timeout=120)
        if not up_ok:
            issues.append("热启动服务未在超时内就绪（ping 失败）")
            result["cold"] = cold
            result["issues"] = issues
            inst.stop()
            return result
        hready = inst_hot.wait_ready_hot(n, timeout=args.hot_timeout)
        hot["ready"] = hready["ready"]
        hot["ready_s"] = hready["ready_s"]
        hot["rescan_s"] = hready["rescan_s"]
        hot["observed_total"] = hready["observed_total"]
        if not hready["ready"]:
            issues.append("热启动未在超时内读到完整书库")

        hot["endpoints"] = {}
        hep = hot["endpoints"]
        hep["bootstrap"] = bench_endpoint(inst_hot.base, "/api/bootstrap", WARMUP, REPEATS)
        hep["list_limit200"] = bench_endpoint(inst_hot.base, "/api/books?limit=200", WARMUP, REPEATS)
        hep["list_limit200_slim"] = bench_endpoint(inst_hot.base, "/api/books?limit=200&slim=1", WARMUP, REPEATS)
        hep["search_cn"] = search_pair_hot(inst_hot, KW_CN)
        hep["search_en"] = search_pair_hot(inst_hot, KW_EN)
        hsamples = collect_book_samples(inst_hot.base, n)
        if hsamples["txt"]:
            hep.update(measure_reading_flow(inst_hot.base, hsamples["txt"], "txt"))
        if hsamples["epub"]:
            hep.update(measure_reading_flow(inst_hot.base, hsamples["epub"], "epub"))
        hot["concurrent_list"] = bench_concurrent(
            inst_hot.base, "/api/books?limit=200", args.concurrency, args.concurrency_requests)
        hot["db"] = db_sizes(data_dir)
        hot["rss_peak_kb"] = inst_hot.rss_peak_kb
        hot["rss_current_kb"] = inst_hot.rss_current_kb

        inst_hot.stop()
    except Exception as e:
        issues.append("基准过程异常: %r" % e)
    finally:
        try:
            inst.stop()
        except Exception:
            pass

    result["cold"] = cold
    result["hot"] = hot
    result["issues"] = issues
    return result


def search_pair_hot(inst, kw):
    _, code, _, _ = http_get(inst.base, "/api/search?q=" + urllib.parse.quote(kw), timeout=20)
    warm = bench_endpoint(inst.base, "/api/search?q=" + urllib.parse.quote(kw), WARMUP, REPEATS)
    return {"cold_status": code, "warm": warm}


# --------------------------------------------------------------------------- #
# 仓库快照
# --------------------------------------------------------------------------- #
def make_snapshot(repo_dir, ref, snap_root):
    """git archive <ref> 解到快照目录；返回快照路径。失败则回退原仓库。"""
    snap = os.path.join(snap_root, "repo_snapshot")
    os.makedirs(snap, exist_ok=True)
    try:
        with open(os.path.join(snap, ".tar"), "wb") as f:
            subprocess.run(["git", "-C", repo_dir, "archive", ref], stdout=f, check=True, timeout=30)
        subprocess.run(["tar", "-x", "-f", os.path.join(snap, ".tar"), "-C", snap], check=True, timeout=30)
        os.remove(os.path.join(snap, ".tar"))
        return snap
    except Exception as e:
        print("[perf] 快照失败（ref=%s），回退原仓库: %r" % (ref, e), flush=True)
        return repo_dir


def app_js_metrics(repo_dir):
    p = os.path.join(repo_dir, "web", "app.js")
    if not os.path.isfile(p):
        return {}
    raw = open(p, "rb").read()
    return {
        "raw_bytes": len(raw),
        "gzip6_bytes": len(gzip.compress(raw, 6)),
        "gzip9_bytes": len(gzip.compress(raw, 9)),
    }


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
WARMUP = 3
REPEATS = 20


def main():
    global WARMUP, REPEATS
    ap = argparse.ArgumentParser(description="合成书库性能基线（默认 1k；5k/10k 按需显式指定）")
    ap.add_argument("--repo", default=REPO_DIR_DEFAULT, help="仓库路径（默认脚本所在仓库）")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(REPO_DIR_DEFAULT), "research", "perf_16"),
                    help="原始 JSON 输出目录")
    ap.add_argument("--scales", default="1000", help="逗号分隔的规模档")
    ap.add_argument("--work-root", default=None, help="临时工作目录（默认 /tmp/shuge_perf_<ts>）")
    ap.add_argument("--port-base", type=int, default=18811, help="冷启动端口，热启动 +1")
    ap.add_argument("--warmup", type=int, default=WARMUP, help="每端点暖身次数")
    ap.add_argument("--repeats", type=int, default=REPEATS, help="每端点重复采样次数")
    ap.add_argument("--concurrency", type=int, default=10, help="并发列表吞吐并发数")
    ap.add_argument("--concurrency-requests", type=int, default=50, help="并发列表吞吐总请求数")
    ap.add_argument("--cold-timeout", type=float, default=1800.0, help="冷启动就绪超时（秒）")
    ap.add_argument("--hot-timeout", type=float, default=300.0, help="热启动就绪超时（秒）")
    ap.add_argument("--keep", action="store_true", help="保留临时大目录（默认测完清理）")
    ap.add_argument("--no-snapshot", action="store_true", help="直接从 --repo 启动，不做 git archive 快照")
    ap.add_argument("--ref", default=None, help="被基准的提交/分支（git archive 快照来源，默认 HEAD）")
    args = ap.parse_args()

    WARMUP = args.warmup
    REPEATS = args.repeats
    os.makedirs(args.out, exist_ok=True)
    src_repo = os.path.abspath(args.repo)
    ref = args.ref or "HEAD"
    commit = git_head(src_repo, ref)
    env = collect_env(src_repo, commit)
    env["ref"] = ref
    env["repo_dir"] = src_repo
    env["methodology"] = {
        "warmup": args.warmup,
        "repeats": args.repeats,
        "stats": "mean / p50(中位数) / p95 / min / max，单位 ms；并发吞吐报告 RPS 与逐请求延迟分位",
        "concurrency": args.concurrency,
        "concurrency_requests": args.concurrency_requests,
        "search_keywords": {"cn": KW_CN, "en": KW_EN},
        "note": "冷搜索 = 该关键词在冷实例上的首次请求；暖搜索 = 暖身 + 重复采样。",
        "book_mix": "约 70% TXT / 30% EPUB，长短混合；文件真实落盘到临时书库目录。",
        "snapshot": "服务从 `git archive <ref>` 解出的隔离快照启动，不使用工作区未提交改动。",
    }

    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    work_root = args.work_root or os.path.join(tempfile.gettempdir(), "shuge_perf_%s" % ts)
    os.makedirs(work_root, exist_ok=True)

    if args.no_snapshot:
        args.repo = src_repo
    else:
        args.repo = make_snapshot(src_repo, ref, work_root)

    scales = [int(x) for x in args.scales.split(",") if x.strip()]
    all_results = []
    for n in scales:
        print("[perf] === 规模 %d ===" % n, flush=True)
        res = run_scale(n, args, work_root, env)
        all_results.append(res)
        # 每档落盘一份原始 JSON，避免中途丢失
        with open(os.path.join(args.out, "perf_%d.json" % n), "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=2)
        # 清理本档临时大目录（保留汇总 JSON）
        if not args.keep:
            shutil.rmtree(res["scale_dir"], ignore_errors=True)

    summary = {
        "env": env,
        "app_js": app_js_metrics(args.repo),
        "results": all_results,
    }
    with open(os.path.join(args.out, "perf_16_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    # 打印简明摘要
    print("\n[perf] 摘要：")
    for r in all_results:
        c, h = r.get("cold", {}), r.get("hot", {})
        print("  n=%d 冷启动总耗时=%s 扫描入库=%s FTS索引=%s | 热启动就绪=%s | 冷列表 p95=%sms | 冷搜索CN p95=%sms"
              % (r["n"], c.get("cold_total_s"), c.get("scan_db_s"), c.get("fts_index_s"),
                 h.get("ready_s"),
                 (c.get("endpoints", {}).get("list_limit200", {}) or {}).get("p95_ms"),
                 (c.get("endpoints", {}).get("search_cn", {}).get("warm", {}) or {}).get("p95_ms")))
    print("[perf] 原始 JSON 目录: %s" % args.out)
    if not args.keep:
        shutil.rmtree(work_root, ignore_errors=True)
        print("[perf] 临时工作目录已清理: %s" % work_root)
    else:
        print("[perf] 保留临时工作目录: %s" % work_root)


if __name__ == "__main__":
    main()
