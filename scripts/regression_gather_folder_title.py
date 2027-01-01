#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归：多文件夹归拢在缺书名时用所在文件夹名补全（第一集/第二本 等）。"""
import os, sys, json, time, tempfile, subprocess, urllib.request, urllib.error, signal, shutil

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
PORT = 18888
TMP = tempfile.mkdtemp(prefix="shuge_gather_title_")
LIB = os.path.join(TMP, "lib"); DATA = os.path.join(TMP, "data"); SRC = os.path.join(TMP, "下载")
PROC = None; FAIL = []

def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " :: %s" % (detail,)))
    if not cond: FAIL.append(name)

try:
    os.makedirs(LIB); os.makedirs(DATA)
    book = os.path.join(SRC, "斗破苍穹"); os.makedirs(book)
    for i, n in enumerate(["第一集.txt", "第二集.txt", "第三本.txt", "第四本.txt", "斗破苍穹 番外.txt"], 1):
        with open(os.path.join(book, n), "w", encoding="utf-8") as f: f.write("第%d本内容" % i)
    san = os.path.join(SRC, "三体", "第一卷"); os.makedirs(san)
    with open(os.path.join(san, "1.txt"), "w", encoding="utf-8") as f: f.write("三体内容")
    with open(os.path.join(SRC, "孤立.txt"), "w", encoding="utf-8") as f: f.write("普通文件")
    with open(os.path.join(SRC, "第一集.txt"), "w", encoding="utf-8") as f: f.write("根目录无书名")
    cfg = {"library_dir": LIB, "port": PORT, "share_mode": False, "fulltext": False, "auto_backup_daily": False}
    with open(os.path.join(DATA, "config.json"), "w", encoding="utf-8") as f: json.dump(cfg, f, ensure_ascii=False)
    log = open(os.path.join(TMP, "log.txt"), "w")
    PROC = subprocess.Popen([sys.executable, "server.py", "--port", str(PORT), "--library", LIB,
                             "--data-dir", DATA, "--config", os.path.join(DATA, "config.json"), "--no-browser"],
                            cwd=REPO, stdout=log, stderr=subprocess.STDOUT, preexec_fn=os.setsid)
    base = "http://127.0.0.1:%d" % PORT
    for _ in range(120):
        try:
            if urllib.request.urlopen(base + "/api/ping", timeout=2).status < 500: break
        except Exception: time.sleep(0.3)
    st = json.loads(urllib.request.urlopen(base + "/api/bootstrap").read().decode())
    csrf = st["auth"]["csrf"]
    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body, ensure_ascii=False).encode(),
                                     headers={"Content-Type": "application/json", "X-CSRF-Token": csrf}, method="POST")
        try:
            r = urllib.request.urlopen(req, timeout=30); return r.status, json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode())
    code, r = post("/api/gather/preview", {"dirs": [SRC], "use_folder_title": True})
    ok("带文件夹补书名的预览成功", code == 200 and r.get("ok"), r.get("error"))
    items = {x["name"] + "|" + os.path.dirname(x["src"]).split(os.sep)[-1]: x for x in r.get("items", [])}
    def dest(path_suffix):
        for x in r.get("items", []):
            if x["src"].replace("\\", "/").endswith(path_suffix):
                return x
        return {}
    ok("斗破苍穹/第一集 → 斗破苍穹 - 第一集.txt", dest("斗破苍穹/第一集.txt").get("dst_name") == "斗破苍穹 - 第一集.txt", dest("斗破苍穹/第一集.txt"))
    ok("斗破苍穹/第二集 → 斗破苍穹 - 第二集.txt", dest("斗破苍穹/第二集.txt").get("dst_name") == "斗破苍穹 - 第二集.txt", dest("斗破苍穹/第二集.txt"))
    ok("斗破苍穹/第三本 → 斗破苍穹 - 第三本.txt", dest("斗破苍穹/第三本.txt").get("dst_name") == "斗破苍穹 - 第三本.txt", dest("斗破苍穹/第三本.txt"))
    ok("斗破苍穹/第四本 → 斗破苍穹 - 第四本.txt", dest("斗破苍穹/第四本.txt").get("dst_name") == "斗破苍穹 - 第四本.txt", dest("斗破苍穹/第四本.txt"))
    ok("嵌套分卷 三体/第一卷/1.txt → 三体 - 1.txt", dest("三体/第一卷/1.txt").get("dst_name") == "三体 - 1.txt", dest("三体/第一卷/1.txt"))
    ok("已带书名的 斗破苍穹 番外.txt 不重复加前缀", dest("斗破苍穹/斗破苍穹 番外.txt").get("dst_name") == "斗破苍穹 番外.txt", dest("斗破苍穹/斗破苍穹 番外.txt"))
    ok("普通文件名保持不变", dest("下载/孤立.txt").get("dst_name") == "孤立.txt", dest("下载/孤立.txt"))
    ok("直接放在通用下载根目录的第一集不硬补成“下载 - 第一集”", dest("下载/第一集.txt").get("dst_name") == "第一集.txt", dest("下载/第一集.txt"))
    ok("预览统计补书名数量", (r.get("summary") or {}).get("auto_titled") == 5, r.get("summary"))
    code2, r2 = post("/api/gather/preview", {"dirs": [SRC], "use_folder_title": False})
    d2 = [x for x in r2.get("items", []) if x["src"].replace("\\", "/").endswith("斗破苍穹/第二集.txt")]
    ok("关闭补书名开关后保留原文件名", d2 and d2[0].get("dst_name") == "第二集.txt", d2)
    code3, a = post("/api/gather/apply", {"preview_id": r["preview_id"]})
    ok("应用补书名后的归拢", code3 == 200 and a.get("ok"), a)
    ok("书库根目录出现带书名的文件", os.path.isfile(os.path.join(LIB, "斗破苍穹 - 第一集.txt")) and os.path.isfile(os.path.join(LIB, "斗破苍穹 - 第四本.txt")) and os.path.isfile(os.path.join(LIB, "三体 - 1.txt")), sorted(os.listdir(LIB)))
    code4, u = post("/api/gather/undo", {"job_id": a["job_id"]})
    ok("撤销后恢复原路径原文件名", code4 == 200 and os.path.isfile(os.path.join(book, "第一集.txt")) and os.path.isfile(os.path.join(san, "1.txt")), u)
finally:
    if PROC:
        try: os.killpg(os.getpgid(PROC.pid), signal.SIGTERM); PROC.wait(timeout=5)
        except Exception: pass
    shutil.rmtree(TMP, ignore_errors=True)
print("\n==== 结果: %d 项失败 ====" % len(FAIL))
sys.exit(1 if FAIL else 0)
