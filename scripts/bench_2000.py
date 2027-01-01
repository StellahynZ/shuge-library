# -*- coding: utf-8 -*-
"""星流书阁 · 2000 本合成书库基准（离线、临时目录、不改真实书库）。

用法：python scripts/bench_2000.py [--count 2000] [--out docs/benchmark-2000.md]
记录：临时实例启动/首次扫描耗时、/api/books 冷/热延迟、/api/facets、/api/search?mode=meta 延迟、进程内存峰值（若可读）。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COUNT = 2000
OUT = os.path.join(ROOT, "docs", "benchmark-2000.md")
for i, a in enumerate(sys.argv):
    if a == "--count" and i + 1 < len(sys.argv):
        COUNT = max(10, int(sys.argv[i + 1]))
    if a == "--out" and i + 1 < len(sys.argv):
        OUT = sys.argv[i + 1]
PORT = 18876
BASE = "http://127.0.0.1:%d" % PORT


def http(path, method="GET"):
    r = urllib.request.Request(BASE + path, method=method)
    with urllib.request.urlopen(r, timeout=30) as x:
        return json.loads(x.read().decode("utf-8"))


def rss_mb(pid):
    try:
        if os.name == "nt":
            out = subprocess.check_output(["tasklist", "/FI", "PID eq %d" % pid, "/FO", "CSV", "/NH"], timeout=10).decode("gbk", "ignore")
            parts = [x.strip('"') for x in out.strip().split(",")]
            if len(parts) >= 5:
                return round(int(parts[4].replace(",", "").replace("\u00a0", "").replace("K", "")) / 1024.0, 1)
        else:
            with open("/proc/%d/status" % pid) as f:
                for ln in f:
                    if ln.startswith("VmRSS:"):
                        return round(int(ln.split()[1]) / 1024.0, 1)
    except Exception:
        pass
    return None


def main():
    tmp = tempfile.mkdtemp(prefix="shuge_bench2000_")
    lib = os.path.join(tmp, "lib"); data = os.path.join(tmp, "data")
    os.makedirs(lib); os.makedirs(data)
    body = "第一章 测试章节\n" + ("这是一段用于性能测试的合成正文，不包含任何真实作品内容。" * 12 + "\n") * 2
    for i in range(COUNT):
        with open(os.path.join(lib, "合成测试书 %04d.txt" % i), "w", encoding="utf-8") as f:
            f.write(body)
    cfg = os.path.join(tmp, "config.json")
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump({"library_dir": lib, "port": PORT, "share_mode": False, "fulltext": False, "auto_backup_daily": False}, f)
    log = open(os.path.join(tmp, "server.log"), "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "server.py", "--port", str(PORT), "--library", lib,
                             "--data-dir", data, "--config", cfg, "--host", "127.0.0.1", "--no-browser"],
                            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    res = {"count": COUNT, "platform": sys.platform, "python": sys.version.split()[0], "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    try:
        t0 = time.time()
        ready = False
        for _ in range(200):
            try:
                http("/api/ping"); ready = True; break
            except Exception:
                time.sleep(0.1)
        res["startup_ready_s"] = round(time.time() - t0, 2) if ready else None
        # 等待首轮扫描（启动时自动扫描或异步）
        scan_start = time.time()
        for _ in range(600):
            st = http("/api/scan")
            if not st.get("running") and st.get("finished"):
                break
            time.sleep(0.2)
        res["scan_s"] = round(time.time() - scan_start, 2)
        st = http("/api/scan")
        res["scan_state"] = {k: st.get(k) for k in ("added", "removed", "total", "done", "error")}
        def timed(path, n=5):
            vals = []
            for _ in range(n):
                t = time.time(); d = http(path); vals.append((time.time() - t) * 1000.0)
            return round(min(vals), 1), round(sum(vals) / len(vals), 1), d
        cold_min, cold_avg, dbooks = timed("/api/books?limit=100&slim=1", 1)
        warm_min, warm_avg, _ = timed("/api/books?limit=100&slim=1", 5)
        f_min, f_avg, dfa = timed("/api/facets?type=author", 3)
        s_min, s_avg, ds = timed("/api/search?q=%E6%B5%8B%E8%AF%95&mode=meta", 3)
        res.update(books_total=dbooks.get("total"), books_first_cold_ms=cold_min, books_warm_min_ms=warm_min,
                   books_warm_avg_ms=warm_avg, facets_min_ms=f_min, facets_avg_ms=f_avg,
                   search_meta_min_ms=s_min, search_meta_avg_ms=s_avg,
                   rss_mb=rss_mb(proc.pid))
    finally:
        try:
            proc.terminate(); proc.wait(timeout=6)
        except Exception:
            proc.kill()
        log.close(); shutil.rmtree(tmp, ignore_errors=True)
    lines = [
        "# 星流书阁 · 2000 本合成书库基准", "",
        "> 生成时间：%s；环境：%s / Python %s；临时实例端口 %d；纯离线合成 TXT（约 0.9 KB/本），不含真实作品。" % (res["time"], "Windows" if os.name == "nt" else res["platform"], res["python"], PORT),
        "> 复现：`python scripts/bench_2000.py --count 2000`。", "",
        "| 指标 | 结果 |", "|---|---:|",
        "| 书库册数 | %d |" % res["count"],
        "| 实例就绪（/api/ping） | %s s |" % res.get("startup_ready_s"),
        "| 首次完整扫描 | %s s |" % res.get("scan_s"),
        "| 扫描结果 | added=%s / total=%s / error=%s |" % (res.get("scan_state", {}).get("added"), res.get("scan_state", {}).get("total"), res.get("scan_state", {}).get("error") or "无"),
        "| /api/books?limit=100 冷请求 | %s ms |" % res.get("books_first_cold_ms"),
        "| /api/books?limit=100 热请求（5 次最小/平均） | %s / %s ms |" % (res.get("books_warm_min_ms"), res.get("books_warm_avg_ms")),
        "| /api/facets?type=author（3 次最小/平均） | %s / %s ms |" % (res.get("facets_min_ms"), res.get("facets_avg_ms")),
        "| /api/search?mode=meta（3 次最小/平均） | %s / %s ms |" % (res.get("search_meta_min_ms"), res.get("search_meta_avg_ms")),
        "| 服务进程常驻内存（近似 RSS） | %s MB |" % (res.get("rss_mb") if res.get("rss_mb") is not None else "未取到"),
        "", "说明：此基准覆盖列表首屏、分面与元数据搜索热路径；全文索引默认不在本脚本开启（避免把 FTS 构建时间混入书架基准）。真实机器/磁盘/杀毒软件会影响绝对值，但可用于版本间回归对比。",
    ]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines[:12]))


if __name__ == "__main__":
    main()
