# -*- coding: utf-8 -*-
"""星流书阁 第3波 · 备份恢复增强（校验 / 恢复前置拦截）。

拦截 POST /api/backup/validate 与 /api/backup/restore（extapi 分发早于 server 主路由）：
  - 增强校验：zip 完整性 / manifest / 数据结构版本兼容 / SQLite integrity /
    必需表 / books 计数 / config.json 合法性；
  - 增强恢复：先校验 → 复用既有恢复前快照 + 失败回滚（SHUGE_FAULT_RESTORE_FAIL 注入点）
    → 成功后清理可重建缓存（FTS / 总览 / 引擎缓存 / 书籍列表缓存），不删用户数据。

硬约束（见 wave3 契约 C 节）：
  - 复用 CORE 现有备份 / 快照 / 换库函数，不重写底层 swap 逻辑；
  - 纯标准库、零外联；validate / restore 均要求 admin；
  - 校验失败不触碰现有书库；恢复失败回滚成功后明确中文提示「已还原到恢复前状态」。
"""
import importlib
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile

CORE = None

REBUILDABLE = ["fts", "overview", "engines", "books_cache"]
REQUIRED_TABLES = ("books", "annotations", "op_log")


def core_init(core):
    global CORE
    CORE = core


# --------------------------------------------------------------------------
# 增强校验
# --------------------------------------------------------------------------
def _validate_backup(src):
    res = {
        "ok": False,
        "name": os.path.basename(src),
        "checks": {
            "zip_integrity": "",
            "manifest": "",
            "schema": {"backup": None, "current": CORE.SCHEMA_VERSION, "compatible": False},
            "sqlite_integrity": "",
            "tables": "",
            "config": "",
            "books_count": None,
        },
        "warnings": [],
        "error": "",
    }
    checks = res["checks"]
    try:
        with zipfile.ZipFile(src) as z:
            bad = z.testzip()
            checks["zip_integrity"] = "ok" if bad is None else "损坏条目：%s" % bad
            names = z.namelist()

            manifest = {}
            if "manifest.json" in names:
                try:
                    manifest = json.loads(z.read("manifest.json").decode("utf-8", "replace"))
                    if not isinstance(manifest, dict):
                        manifest = {}
                except Exception:
                    res["warnings"].append("manifest.json 无法解析，已跳过版本说明检查")
            else:
                res["warnings"].append("备份缺少 manifest.json，版本信息按容错处理")

            app = manifest.get("app")
            version = manifest.get("version")
            schema_v = manifest.get("schema_version")
            if app and version is not None and schema_v is not None:
                checks["manifest"] = "ok"
            else:
                checks["manifest"] = "部分字段缺失"
                res["warnings"].append("manifest 缺少 app / version / schema_version 字段")

            if app and app != CORE.APP:
                res["error"] = "这个备份不是星流书阁创建的（app=%s），拒绝恢复" % str(app)[:30]
                return res

            try:
                sv = int(schema_v) if schema_v is not None else 0
            except (TypeError, ValueError):
                sv = 0
                res["warnings"].append("manifest schema_version 非法，按 0 处理")
            checks["schema"]["backup"] = sv
            checks["schema"]["compatible"] = sv <= CORE.SCHEMA_VERSION
            if sv > CORE.SCHEMA_VERSION:
                res["error"] = ("备份来自更新版本的星流书阁（数据结构 v%d，当前程序只支持到 v%d），"
                                 "请先升级星流书阁再恢复" % (sv, CORE.SCHEMA_VERSION))
                return res
            if sv < 1:
                res["warnings"].append("备份的数据结构版本很旧（v%d），恢复后会自动升级补齐字段" % sv)
            elif sv < CORE.SCHEMA_VERSION:
                res["warnings"].append("备份数据结构为 v%d，当前程序为 v%d，恢复后会自动升级（兼容）"
                                       % (sv, CORE.SCHEMA_VERSION))

            if "data/library.db" not in names:
                res["error"] = "备份包缺少数据库文件（data/library.db）"
                return res

            db_bytes = z.read("data/library.db")
            tmpdir = tempfile.mkdtemp(prefix="shuge_bakx_")
            missing_t = []
            try:
                tmpdb = os.path.join(tmpdir, "library.db")
                with open(tmpdb, "wb") as f:
                    f.write(db_bytes)
                c = sqlite3.connect(tmpdb)
                try:
                    chk = [str(r[0]) for r in c.execute("PRAGMA integrity_check").fetchall()]
                    checks["sqlite_integrity"] = "ok" if chk == ["ok"] else "; ".join(chk[:3])
                    tables = {r[0] for r in c.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
                    missing_t = [t for t in REQUIRED_TABLES if t not in tables]
                    checks["tables"] = "ok" if not missing_t else "缺少表：%s" % ", ".join(missing_t)
                    try:
                        checks["books_count"] = int(c.execute("SELECT COUNT(*) FROM books").fetchone()[0])
                    except Exception:
                        checks["books_count"] = None
                finally:
                    c.close()
            finally:
                shutil.rmtree(tmpdir, ignore_errors=True)

            if checks["sqlite_integrity"] != "ok":
                res["error"] = "备份数据库完整性检查失败（integrity_check：%s）" % str(checks["sqlite_integrity"])[:100]
                return res
            if missing_t:
                res["error"] = "备份数据库缺少必需表：%s" % ", ".join(missing_t)
                return res

            if "config.json" in names:
                try:
                    json.loads(z.read("config.json").decode("utf-8", "replace"))
                    checks["config"] = "ok"
                except Exception:
                    checks["config"] = "非法 JSON"
                    res["error"] = "备份内 config.json 不是合法 JSON"
                    return res
            else:
                checks["config"] = "未包含（按当前配置恢复）"

            res["ok"] = True
            return res
    except zipfile.BadZipFile:
        res["error"] = "备份文件不是有效的 zip 压缩包"
        return res
    except Exception as e:
        res["error"] = "检查备份失败：%s" % str(e)[:140]
        return res


# --------------------------------------------------------------------------
# 可重建缓存清理
# --------------------------------------------------------------------------
def _clear_rebuildable_caches():
    cleared = []
    try:
        CORE.FTS.clear_index()
        cleared.append("fts")
    except Exception:
        pass
    try:
        if CORE.ENGINES.cache_clear():
            cleared.append("engines")
    except Exception:
        pass
    try:
        ov = importlib.import_module("shuge_overview")
        p = ov._cache_path()
        if os.path.isfile(p):
            os.remove(p)
        ov._cache.clear()
        ov._loaded = False
        cleared.append("overview")
    except Exception:
        pass
    try:
        CORE._books_cache_reset()
        cleared.append("books_cache")
    except Exception:
        pass
    return cleared


def _resolve_src(body):
    name = os.path.basename(str(body.get("name") or ""))
    if not name.endswith(".zip"):
        return None, "备份名无效"
    src = os.path.join(CORE.FULL_BACKUP_DIR, name)
    if not os.path.isfile(src):
        return None, "备份不存在"
    return src, ""


# --------------------------------------------------------------------------
# 接口处理
# --------------------------------------------------------------------------
def _handle_validate(handler, body):
    if not handler._need_admin():
        return True
    src, err = _resolve_src(body)
    if err:
        handler.send_json({"error": err, "message": err}, 404 if err == "备份不存在" else 400)
        return True
    res = _validate_backup(src)
    res["rebuildable_caches"] = REBUILDABLE
    handler.send_json(res, 200 if res["ok"] else 400)
    return True


def _handle_restore(handler, body):
    if not handler._need_admin():
        return True
    src, err = _resolve_src(body)
    if err:
        handler.send_json({"error": err, "message": err}, 404 if err == "备份不存在" else 400)
        return True

    check = _validate_backup(src)
    if not check.get("ok"):
        handler.send_json({
            "error": "恢复前校验未通过：" + (check.get("error") or "备份不可用"),
            "message": "恢复前校验未通过：" + (check.get("error") or "备份不可用"),
            "check": check,
        }, 400)
        return True

    if CORE.SCAN.get("running"):
        handler.send_json({"error": "正在整理书库，请稍后再恢复", "message": "正在整理书库，请稍后再恢复"}, 400)
        return True

    # 覆盖前先把当前 DB + 封面 + 配置 + 密码字典打成恢复前快照，失败/中断可自动回滚
    snapshot_name = ""
    snapshot_path = ""
    try:
        snapshot_name, snapshot_path, _ = CORE.create_full_backup(
            prefix="pre-restore", uid=handler.uid, note="恢复前自动快照")
        CORE._prune_pre_restore_snapshots()
    except Exception as e:
        CORE.log("SH-BACKUP-001 pre-restore snapshot failed: %s" % CORE.SAFE.strip_abs_paths(str(e)))
        handler.send_json({
            "code": "SH-BACKUP-001",
            "error": "恢复前自动快照失败，未改动当前书库；请检查磁盘空间后重试",
            "message": "恢复前自动快照失败，未改动当前书库；请检查磁盘空间后重试",
        }, 500)
        return True

    try:
        # QA 故障注入钩子：置 SHUGE_FAULT_RESTORE_FAIL=1 模拟恢复中途失败，验证自动回滚
        if os.environ.get("SHUGE_FAULT_RESTORE_FAIL") == "1":
            raise RuntimeError("injected restore failure for rollback test")
        CORE.backup_db()
        with zipfile.ZipFile(src) as z:
            CORE._swap_db_from_zip(z)
        CORE._fallback_to_delete()
        CORE.init_db()
        cleared = _clear_rebuildable_caches()
        try:
            conn = CORE.db()
            try:
                CORE.add_oplog(conn, handler.uid, "backup_restore_x",
                               "增强恢复备份 %s（快照 %s）" % (os.path.basename(src), snapshot_name))
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass
        CORE.log("restored backup %s by user %s (snapshot %s)" % (os.path.basename(src), handler.uid, snapshot_name))
        handler.send_json({
            "ok": True,
            "message": "已从备份恢复，请刷新页面",
            "snapshot": snapshot_name,
            "rebuildable": REBUILDABLE,
            "cleared": cleared,
            "warnings": check.get("warnings") or [],
        })
        return True
    except Exception as e:
        CORE.log("SH-BACKUP-002 restore failed, rolling back to snapshot %s: %s"
                 % (snapshot_name, CORE.SAFE.strip_abs_paths(str(e))))
        rollback_ok = False
        try:
            CORE._restore_snapshot(snapshot_path)
            rollback_ok = True
            CORE.log("rolled back to pre-restore snapshot %s" % snapshot_name)
        except Exception as re_e:
            CORE.log("SH-BACKUP-002 rollback failed: %s" % CORE.SAFE.strip_abs_paths(str(re_e)))
        if rollback_ok:
            handler.send_json({
                "code": "SH-BACKUP-002",
                "error": "恢复中途出了问题，已经还原到恢复前的状态",
                "message": "恢复中途出了问题，已经还原到恢复前的状态",
                "snapshot": snapshot_name,
            }, 500)
            return True
        handler.send_json({
            "code": "SH-BACKUP-002",
            "error": "恢复失败，且自动回滚未成功，请查看日志",
            "message": "恢复失败，且自动回滚未成功，请查看日志",
            "snapshot": snapshot_name,
        }, 500)
        return True


def handle(handler, method, path, qs, body):
    if method != "POST":
        return False
    if path == "/api/backup/validate":
        return _handle_validate(handler, body or {})
    if path == "/api/backup/restore":
        return _handle_restore(handler, body or {})
    return False
