#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Package a staged 星流书阁 portable directory into a deterministic UTF-8 ZIP.

Usage:
  python scripts/package_release.py --root build/stage/星流书阁 --version V2.5.20261231.26 \
      --output dist/XingliuShuge-V2.5.20261231.26-windows-portable-unsigned.zip \      --sha256-file dist/SHA256SUMS.txt
  python scripts/package_release.py --find-root signed --version V2.5.20261231.26 \
      --output dist/XingliuShuge-V2.5.20261231.26-windows-portable-signed.zip --sha256-file dist/SHA256SUMS.txt
"""
import argparse
import hashlib
import os
import sys
import zipfile

EXCLUDE_NAMES = {"config.json", ".DS_Store", "Thumbs.db"}
EXCLUDE_DIRS = {"__pycache__", "data", ".git"}
# 绿色包只允许包含程序文件：出现以下用户数据/配置痕迹直接拒绝打包，防止误把个人书库打进发布包
FORBIDDEN_NAMES = {"config.json", "runtime.json", "assistant_token", "password_dict.txt"}
FORBIDDEN_DIRS = {"data", "backups", "_上传", "_已解压", "_书阁回收站", "_升级备份", "_upgrade_backups"}
FORBIDDEN_SUFFIXES = (".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm", ".db-journal", ".bak")
REQUIRED_FILES = ("server.py", "shuge_archive.py", "shuge_auth.py", "shuge_backupx.py",
                  "shuge_books.py", "shuge_engines.py", "shuge_errors.py", "shuge_exports.py",
                  "shuge_authors.py", "shuge_dict.py", "shuge_epub_render.py", "shuge_ext.py", "shuge_extapi.py", "shuge_formats.py", "shuge_fts.py", "shuge_gather.py",
                  "shuge_inbox.py", "shuge_iteration.py", "shuge_isbn.py", "shuge_lab.py", "shuge_maint.py",
                  "shuge_merge.py", "shuge_multidevice.py", "shuge_offline.py", "shuge_ops.py",
                  "shuge_overview.py", "shuge_purify.py", "shuge_qr.py", "shuge_readq.py",
                  "shuge_remote.py", "shuge_safety.py", "shuge_stella.py", "shuge_undo.py",
                  "shuge_vaccine.py", "shuge_versions.py", "seed/seed_vaccine_v1.json",
                  "web/index.html", "web/toolbox.js", "web/sw.js",
                  "启动星流书阁.bat", "星流书阁.exe", "升级星流书阁.bat", "upgrade_portable.py",
                  "vendor/7zip/win64/7z.exe", "vendor/7zip/win64/7z.dll",
                  "vendor/7zip/win32/7z.exe", "vendor/7zip/win32/7z.dll",
                  "vendor/eruditio/win64/eruditio-convert.exe", "vendor/eruditio/LICENSE",
                  "vendor/ebook-rs/win64/ebook-rs.exe", "vendor/ebook-rs/LICENSE")


def find_app_root(search_dir: str):
    """Find the staged 星流书阁 folder (the directory containing server.py and 星流书阁.exe)."""
    hits = []
    for dirpath, dirnames, filenames in os.walk(search_dir):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        if "server.py" in filenames and "星流书阁.exe" in filenames:
            hits.append(os.path.abspath(dirpath))
    if not hits:
        raise SystemExit("错误：在 %s 中找不到同时包含 server.py 与 星流书阁.exe 的目录" % search_dir)
    hits.sort(key=lambda p: (p.count(os.sep), len(p)))
    return hits[0]


def iter_files(root: str):
    root = os.path.abspath(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDE_DIRS)
        for name in sorted(filenames):
            if name in EXCLUDE_NAMES:
                continue
            full = os.path.join(dirpath, name)
            if not os.path.isfile(full):
                continue
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            yield full, rel


def validate_program_files(root: str):
    """发布前硬门禁：包内不得夹带任何用户数据/配置，且必须包含可启动的核心文件。"""
    files = list(iter_files(root))
    rels = {rel for _, rel in files}
    missing = [r for r in REQUIRED_FILES if r not in rels]
    if missing:
        raise SystemExit("错误：暂存目录缺少核心程序文件：%s" % ", ".join(missing))
    bad = []
    for _full, rel in files:
        parts = rel.replace("\\", "/").split("/")
        low = rel.lower()
        if parts[0] in FORBIDDEN_DIRS or any(p in FORBIDDEN_DIRS for p in parts[:-1]):
            bad.append(rel + "（用户数据目录）")
            continue
        name = parts[-1].lower()
        if name in FORBIDDEN_NAMES or low.endswith(FORBIDDEN_SUFFIXES):
            bad.append(rel + "（用户数据/配置文件）")
    if bad:
        raise SystemExit("错误：发布包中检测到用户数据或配置文件，已拒绝打包：\n  - " + "\n  - ".join(bad[:20]))
    return len(files)


def write_zip(root: str, output: str, top_name: str = "星流书阁") -> str:
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
    tmp = output + ".tmp"
    count = 0
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for full, rel in iter_files(root):
            arcname = top_name + "/" + rel
            zi = zipfile.ZipInfo(arcname, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (0o100644 & 0xFFFF) << 16
            if rel.lower().endswith((".exe", ".dll", ".pyd", ".png", ".ico")):
                zi.external_attr = (0o100755 & 0xFFFF) << 16
            with open(full, "rb") as f:
                zf.writestr(zi, f.read(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
            count += 1
    os.replace(tmp, output)
    return count


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", help="staged 星流书阁 directory")
    ap.add_argument("--find-root", help="search this directory for the 星流书阁 folder instead of --root")
    ap.add_argument("--version", required=True, help="version string, e.g. V2.5.20261231.26")
    ap.add_argument("--output", required=True, help="output zip path")
    ap.add_argument("--sha256-file", help="append 'SHA256  filename' line to this file")
    args = ap.parse_args()
    if not args.root and not args.find_root:
        ap.error("one of --root or --find-root is required")
    root = find_app_root(args.find_root) if args.find_root else os.path.abspath(args.root)
    if not os.path.isfile(os.path.join(root, "server.py")):
        raise SystemExit("错误：%s 中缺少 server.py" % root)
    if not os.path.isfile(os.path.join(root, "星流书阁.exe")):
        raise SystemExit("错误：%s 中缺少 星流书阁.exe" % root)
    validate_program_files(root)
    count = write_zip(root, args.output)
    with zipfile.ZipFile(args.output) as zf:
        bad_member = zf.testzip()
        if bad_member:
            raise SystemExit("错误：ZIP 完整性校验失败：%s" % bad_member)
    digest = sha256_file(args.output)
    fname = os.path.basename(args.output)
    print("ZIP %s" % args.output.encode("unicode_escape").decode("ascii"))
    print("FILES %d" % count)
    print("BYTES %d" % os.path.getsize(args.output))
    print("SHA256 %s" % digest)
    if args.sha256_file:
        os.makedirs(os.path.dirname(os.path.abspath(args.sha256_file)), exist_ok=True)
        line = "%s  %s\n" % (digest, fname)
        existing = ""
        if os.path.exists(args.sha256_file):
            with open(args.sha256_file, "r", encoding="utf-8") as f:
                existing = f.read()
        lines = [x for x in existing.splitlines() if x.strip() and not x.endswith("  " + fname)]
        lines.append(line.strip())
        with open(args.sha256_file, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()