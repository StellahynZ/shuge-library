#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星流书阁绿色版安全升级脚本（只复制程序文件，永不删除/覆盖用户数据）。

设计原则：
1. 以旧版本目录为升级目标，保留其 data/、config.json、书库目录和用户自己放的文件；
2. 只从新版本目录复制程序文件过去，任何名为 data 的目录和 config.json 一律跳过；
3. 动手前先把旧版 config.json / library.db / fulltext.db 备份到旧目录下的 _升级备份/；
4. 复制程序文件前后核对关键用户文件大小与修改时间未变；
5. 检测到旧版服务仍在运行、路径互相包含或备份失败时直接中止，不带风险继续。

用法（一般由「升级星流书阁.bat」调用）：
  python upgrade_portable.py --new "新版本目录" --takeover
  python upgrade_portable.py --new "..." --old "旧版本目录" --yes --takeover
  python upgrade_portable.py --new "..." --old "..." --dry-run
  python upgrade_portable.py --new "..." --old "..." --yes          # 旧模式：原地覆盖旧目录
"""
import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time

SKIP_DIRS = {"data", "backups", "__pycache__", ".git", "_升级备份", "_upgrade_backups", "_上传", "_已解压", "_书阁回收站"}
SKIP_FILES = {"config.json", "runtime.json", "assistant_token", "password_dict.txt", ".DS_Store", "Thumbs.db"}
SKIP_SUFFIXES = (".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm", ".db-journal")
CRITICAL_FILES = (
    "config.json",
    "data/library.db",
    "data/fulltext.db",
    "data/password_dict.txt",
    "data/export_templates.json",
    "data/assistant_token",
)


def _print(msg=""):
    print(msg, flush=True)


def _normalize_dir(raw):
    s = (raw or "").strip().strip('"').strip("'")
    if not s:
        return ""
    p = os.path.abspath(os.path.expanduser(s))
    if os.path.isfile(p):
        p = os.path.dirname(p)
    return p


def _is_new_root(path):
    return (
        os.path.isdir(path)
        and os.path.isfile(os.path.join(path, "server.py"))
        and os.path.isfile(os.path.join(path, "web", "index.html"))
    )


def _is_old_root(path):
    return (
        os.path.isdir(path)
        and os.path.isdir(os.path.join(path, "data"))
        and (
            os.path.isfile(os.path.join(path, "server.py"))
            or os.path.isfile(os.path.join(path, "星流书阁.exe"))
            or os.path.isfile(os.path.join(path, "config.json"))
        )
    )


def _pid_alive(pid):
    """判断 PID 是否真的仍在运行。

    注意：旧实现把 OpenProcess 失败且 GetLastError()==5 当成“存在”，但没有设置
    argtypes/restype 并依赖进程退出后残留的 runtime.json；对已退出但仍有句柄残留的
    PID 会误报“仍在运行”。这里用 GetExitCodeProcess == STILL_ACTIVE 判断真实存活。
    """
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        if os.name == "nt":
            import ctypes.wintypes as wt
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
            k32.OpenProcess.restype = wt.HANDLE
            k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
            k32.GetExitCodeProcess.restype = wt.BOOL
            k32.CloseHandle.argtypes = [wt.HANDLE]
            k32.CloseHandle.restype = wt.BOOL
            h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not h:
                # 只有明确 ACCESS_DENIED 才按“存在但无权查询”处理；其余（不存在/参数错误）都返回 False
                return ctypes.get_last_error() == 5
            try:
                code = wt.DWORD()
                if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                    return False
                return code.value == STILL_ACTIVE
            finally:
                k32.CloseHandle(h)
        os.kill(pid, 0)
        return True
    except Exception:
        return False

def _running_pid(old_root):
    rt = os.path.join(old_root, "data", "runtime.json")
    if not os.path.isfile(rt):
        return None
    try:
        with open(rt, "r", encoding="utf-8") as f:
            d = json.load(f)
        pid = int(d.get("pid") or 0)
        return pid if _pid_alive(pid) else None
    except Exception:
        return None


def _critical_snapshot(old_root):
    snap = {}
    for rel in CRITICAL_FILES:
        p = os.path.join(old_root, rel)
        if os.path.isfile(p):
            st = os.stat(p)
            snap[rel] = (st.st_size, st.st_mtime_ns)
        elif os.path.isdir(p):
            snap[rel] = ("dir",)
    return snap


def _copy_one_file(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + ".升级临时"
    try:
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except Exception:
                pass


def _backup_file(src, dst):
    """纯只读文件复制备份；不打开 SQLite，避免触碰用户数据库的 WAL/SHM。"""
    try:
        shutil.copy2(src, dst)
        return True
    except Exception:
        return False


def _update_desktop_shortcut(old_root):
    """Windows：如果桌面已有「星流书阁.lnk」，升级成功后把目标/工作目录/图标指向新版程序。"""
    if os.name != "nt":
        return ""
    try:
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        lnk = os.path.join(desktop, "星流书阁.lnk")
        exe = os.path.join(os.path.abspath(old_root), "星流书阁.exe")
        if not (os.path.isfile(lnk) and os.path.isfile(exe)):
            return ""
        ps = (
            "$sh = New-Object -ComObject WScript.Shell;"
            "$s = $sh.CreateShortcut($env:SHUGE_LNK);"
            "$s.TargetPath = $env:SHUGE_EXE;"
            "$s.WorkingDirectory = $env:SHUGE_DIR;"
            "$s.IconLocation = $env:SHUGE_EXE + ',0';"
            "$s.Save();"
        )
        env = dict(os.environ)
        env.update({"SHUGE_LNK": lnk, "SHUGE_EXE": exe, "SHUGE_DIR": os.path.dirname(exe)})
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                           capture_output=True, timeout=30, env=env,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return lnk if r.returncode == 0 else ""
    except Exception:
        return ""


def _backup_critical(old_root):
    dst_root = os.path.join(old_root, "_升级备份", "pre_upgrade_" + time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(dst_root, exist_ok=True)
    copied = []
    for rel in CRITICAL_FILES:
        src = os.path.join(old_root, rel)
        if not os.path.isfile(src):
            continue
        dst = os.path.join(dst_root, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        ok = _backup_file(src, dst)
        if not ok:
            raise RuntimeError("备份用户文件失败：%s" % rel)
        copied.append(rel)
        # 附带 WAL / SHM，便于旧版本完整回滚
        for suffix in ("-wal", "-shm"):
            extra = src + suffix
            if os.path.isfile(extra):
                try:
                    shutil.copy2(extra, dst + suffix)
                except Exception:
                    pass
    return dst_root, copied


def _iter_program_files(new_root):
    new_root = os.path.abspath(new_root)
    for dirpath, dirnames, filenames in os.walk(new_root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if name in SKIP_FILES or name.lower().endswith((".pyc", ".pyo") + SKIP_SUFFIXES):
                continue
            full = os.path.join(dirpath, name)
            if not os.path.isfile(full):
                continue
            rel = os.path.relpath(full, new_root)
            first = rel.split(os.sep)[0]
            if first in SKIP_DIRS or first == "data":
                continue
            yield full, rel


def upgrade(new_root, old_root, assume_yes=False, dry_run=False):
    new_root = os.path.abspath(new_root)
    old_root = os.path.abspath(old_root)
    if not _is_new_root(new_root):
        raise RuntimeError("这不是完整的新版本目录：%s（缺少 server.py 或 web/index.html）" % new_root)
    if not _is_old_root(old_root):
        raise RuntimeError("这不是可升级的旧版本目录：%s（没有找到 data/ 文件夹）" % old_root)
    if os.path.normcase(new_root) == os.path.normcase(old_root):
        raise RuntimeError("新旧版本是同一个文件夹。若要原地覆盖，请直接解压新包覆盖程序文件；本脚本用于新包目录 → 旧版目录的安全升级。")
    try:
        common = os.path.normcase(os.path.commonpath([new_root, old_root]))
    except ValueError:
        common = ""
    if common in (os.path.normcase(new_root), os.path.normcase(old_root)):
        raise RuntimeError("新旧版本文件夹不能互相包含，请把新版本解压到独立文件夹后再运行。")

    pid = _running_pid(old_root)
    if pid:
        raise RuntimeError("旧版本的星流书阁仍在运行（PID %s）。请先完全退出程序（包括右下角托盘图标），再重新运行本升级脚本。" % pid)

    files = list(_iter_program_files(new_root))
    if not files:
        raise RuntimeError("新版本目录里没有可复制的程序文件。")

    _print("")
    _print("星流书阁 · 绿色版安全升级")
    _print("新版本目录：%s" % new_root)
    _print("旧版本目录：%s" % old_root)
    _print("")
    _print("将要升级的程序文件：%d 个" % len(files))
    _print("以下用户数据绝不会被删除或覆盖：")
    _print("  · data/（书架数据库、进度、批注、书签、备份、日志等）")
    _print("  · config.json（你的书库路径与配置）")
    _print("  · 书库文件夹里的所有原书")
    _print("  · 旧目录里你自己放的其他文件")
    if dry_run:
        _print("")
        _print("[预览模式] 仅列出将复制的顶层文件/目录，不实际写入：")
        tops = sorted({rel.split(os.sep)[0] for _, rel in files})
        for t in tops[:40]:
            _print("  - " + t)
        return 0

    if not assume_yes:
        _print("")
        try:
            ans = input("确认开始升级？输入 y 后回车继续，其他任意键取消：").strip().lower()
        except EOFError:
            ans = ""
        if ans not in ("y", "yes", "是"):
            _print("已取消，未做任何修改。")
            return 2

    data_was_dir = os.path.isdir(os.path.join(old_root, "data"))
    snap_before = _critical_snapshot(old_root)
    backup_dir, copied_critical = _backup_critical(old_root)
    _print("")
    _print("已备份关键用户文件 %d 个到：%s" % (len(copied_critical), backup_dir))

    copied = 0
    skipped = 0
    for src, rel in files:
        dst = os.path.join(old_root, rel)
        try:
            _copy_one_file(src, dst)
            copied += 1
        except Exception as e:
            raise RuntimeError("复制程序文件失败：%s（%s）。用户数据未被改动；请关闭占用文件的程序后重试。" % (rel, e))

    # 防御性核对：程序复制前后，旧版关键用户文件必须完全没变
    snap_after = _critical_snapshot(old_root)
    if snap_before != snap_after:
        changed = [k for k in snap_before if snap_before.get(k) != snap_after.get(k)]
        raise RuntimeError("检测到关键用户文件发生变化：%s。请立即停止并检查；备份位于 %s" % (", ".join(changed), backup_dir))
    if not os.path.isfile(os.path.join(old_root, "server.py")):
        raise RuntimeError("升级后未找到 server.py，请检查新版本包是否完整。")
    if data_was_dir and not os.path.isdir(os.path.join(old_root, "data")):
        raise RuntimeError("升级后 data/ 目录缺失，请从备份目录恢复。")

    shortcut = _update_desktop_shortcut(old_root)
    _print("")
    _print("升级完成：已复制程序文件 %d 个，旧版用户数据保持原样。" % copied)
    _print("升级前关键备份：%s" % backup_dir)
    if shortcut:
        _print("已自动更新桌面快捷方式：%s" % shortcut)
    _print("现在可以双击桌面「星流书阁」快捷方式，或旧目录里的「星流书阁.exe」/「启动星流书阁.bat」启动新版本；")
    _print("首次启动会自动检查/迁移数据结构，并在需要时再次备份数据库。")
    return 0


TAKEOVER_SKIP_NAMES = {
    "fulltext.db", "fulltext.db-wal", "fulltext.db-shm",
    "overview_cache.json", "runtime.json",
}
TAKEOVER_SKIP_DIRS = {"cache", "logs"}


def _iter_takeover_files(old_data):
    """遍历旧版 data，跳过可重建的全文索引/缓存/日志（其余尽量完整迁移）。"""
    for dirpath, dirnames, filenames in os.walk(old_data):
        dirnames[:] = sorted(d for d in dirnames if d not in TAKEOVER_SKIP_DIRS)
        for name in sorted(filenames):
            if name in TAKEOVER_SKIP_NAMES:
                continue
            full = os.path.join(dirpath, name)
            if not os.path.isfile(full):
                continue
            rel = os.path.relpath(full, old_data)
            yield full, rel


def takeover(new_root, old_root, assume_yes=False, dry_run=False):
    """新版接管旧数据：旧目录原样保留，把 config.json 与 data（跳过可重建缓存）复制到新目录。"""
    new_root = os.path.abspath(new_root)
    old_root = os.path.abspath(old_root)
    if not _is_new_root(new_root):
        raise RuntimeError("这不是完整的新版本目录：%s（缺少 server.py 或 web/index.html）" % new_root)
    if not _is_old_root(old_root):
        raise RuntimeError("这不是可升级的旧版本目录：%s（没有找到 data/ 文件夹）" % old_root)
    if os.path.normcase(new_root) == os.path.normcase(old_root):
        raise RuntimeError("新旧版本是同一个文件夹。")
    try:
        common = os.path.normcase(os.path.commonpath([new_root, old_root]))
    except ValueError:
        common = ""
    if common in (os.path.normcase(new_root), os.path.normcase(old_root)):
        raise RuntimeError("新旧版本文件夹不能互相包含，请把新版本解压到独立文件夹后再运行。")
    pid = _running_pid(old_root)
    if pid:
        raise RuntimeError("旧版本的星流书阁仍在运行（PID %s）。请先完全退出程序（包括右下角托盘图标），再重新运行本升级脚本。" % pid)
    if os.path.exists(os.path.join(new_root, "data")) or os.path.exists(os.path.join(new_root, "config.json")):
        raise RuntimeError("新版本目录里已经存在 data/ 或 config.json。请解压一份全新的新版本目录，不要覆盖已有数据。")

    old_data = os.path.join(old_root, "data")
    if not os.path.isdir(old_data):
        raise RuntimeError("旧版本目录缺少 data/ 文件夹。")
    files = list(_iter_takeover_files(old_data))
    old_cfg = os.path.join(old_root, "config.json")
    has_cfg = os.path.isfile(old_cfg)

    _print("")
    _print("星流书阁 · 新版接管旧数据")
    _print("新版本目录：%s" % new_root)
    _print("旧版本目录：%s" % old_root)
    _print("")
    _print("将复制旧版用户数据到新版本目录（%d 个文件 + config.json）：" % len(files))
    _print("  · data/ 中的书库数据库、进度、书签、批注、标签、规则、疫苗、封面等")
    _print("  · 跳过可重建缓存：fulltext.db、overview_cache.json、cache/、logs/、runtime.json")
    _print("旧版本目录不会被修改；确认新版正常后，旧目录可以直接删除。")
    if dry_run:
        tops = sorted({rel.split(os.sep)[0] for _, rel in files})
        _print("")
        _print("[预览模式] 将迁移的顶层项目：")
        for t in tops[:60]:
            _print("  - " + t)
        _print("  - config.json" if has_cfg else "  （旧目录没有 config.json，将跳过）")
        return 0

    if not assume_yes:
        _print("")
        try:
            ans = input("确认开始升级？输入 y 后回车继续，其他任意键取消：").strip().lower()
        except EOFError:
            ans = ""
        if ans not in ("y", "yes", "是"):
            _print("已取消，未做任何修改。")
            return 2

    tmp_data = os.path.join(new_root, "data.__takeover_tmp")
    tmp_cfg = os.path.join(new_root, "config.json.__takeover_tmp")
    try:
        if os.path.exists(tmp_data):
            shutil.rmtree(tmp_data)
        os.makedirs(tmp_data)
        copied = 0
        for src, rel in files:
            dst = os.path.join(tmp_data, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            copied += 1
        if has_cfg:
            shutil.copy2(old_cfg, tmp_cfg)
        if os.path.exists(os.path.join(new_root, "data")):
            raise RuntimeError("新版本目录 data/ 已被占用")
        os.replace(tmp_data, os.path.join(new_root, "data"))
        if has_cfg:
            if os.path.exists(os.path.join(new_root, "config.json")):
                raise RuntimeError("新版本目录 config.json 已被占用")
            os.replace(tmp_cfg, os.path.join(new_root, "config.json"))
    except Exception as e:
        for p in (tmp_data, tmp_cfg):
            try:
                if os.path.isdir(p):
                    shutil.rmtree(p)
                elif os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass
        raise RuntimeError("迁移旧数据失败：%s。旧版本目录未被改动。" % e)

    if not os.path.isfile(os.path.join(new_root, "data", "library.db")):
        _print("提示：旧版 data/ 里没有 library.db，首次启动会重新建库。")
    shortcut = _update_desktop_shortcut(new_root)
    _print("")
    _print("接管完成：已复制 %d 个数据文件，旧版本目录保持原样。" % copied)
    if shortcut:
        _print("已自动更新桌面快捷方式：%s" % shortcut)
    _print("现在请启动新版本目录里的「星流书阁.exe」或「启动星流书阁.bat」验证。")
    _print("确认书架、进度、书签都正常后，旧版本目录可以直接删除。")
    return 0


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="星流书阁绿色版安全升级（只复制程序文件，保留 data/ 与 config.json）")
    ap.add_argument("--new", required=True, help="新版本程序目录")
    ap.add_argument("--old", help="旧版本程序目录；不填则交互输入")
    ap.add_argument("--yes", action="store_true", help="跳过确认直接执行")
    ap.add_argument("--dry-run", action="store_true", help="只预览，不写入")
    ap.add_argument("--takeover", action="store_true", help="新版接管旧数据：复制旧 data/config 到新目录，旧目录保留不改")
    args = ap.parse_args()
    new_root = _normalize_dir(args.new)
    old_raw = args.old
    if not old_raw:
        _print("请把旧版「星流书阁」文件夹拖进本窗口（或粘贴路径），然后按回车：")
        try:
            old_raw = input("> ")
        except EOFError:
            old_raw = ""
    old_root = _normalize_dir(old_raw)
    if not old_root:
        _print("未输入旧版本目录，已取消。")
        return 1
    try:
        if args.takeover:
            return takeover(new_root, old_root, assume_yes=args.yes, dry_run=args.dry_run)
        return upgrade(new_root, old_root, assume_yes=args.yes, dry_run=args.dry_run)
    except RuntimeError as e:
        _print("")
        _print("升级中止：" + str(e))
        _print("没有删除或覆盖任何用户数据。")
        return 1
    except Exception as e:
        _print("")
        _print("升级异常中止：%s" % e)
        _print("没有删除或覆盖任何用户数据。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
