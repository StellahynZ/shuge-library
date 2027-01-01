# -*- coding: utf-8 -*-
"""星流书阁 · 星流引擎（STELLA Engine）——特色核心能力总成层。

定位（总成，不替代）：
  STELLA 不重复实现底层能力，而是把散落在各 shuge_*.py 里的特色核心能力
  总成到一处，对使用者与维护者提供同一份「事实」：

    1. 统一清单 CAPABILITIES：六大舱 · 三十项能力（解析 / 净化 / 检索 /
       整理 / 守护 / 联通），每项写清模块、入口、能力说明与边界；
    2. 如实自检 selfcheck：运行时检查 Python / SQLite FTS5 / 核心模块 /
       随包引擎 / 7-Zip / 数据目录 / 书库数据结构 / 安全 XML 入口 / 净化自测 /
       错误目录 / 能力清单完整性 / 静态资源 / 离线说明书 / 离线外壳 Service Worker / 零外联；
       探测不到就如实写 warn，不编造指标；
    3. 只读体检 inspect_text：把编码诊断、不可见字符清理计数、净化试算、
       乱码修复预览、TXT 排版诊所与文本统计串成一条管线，不改原文、不写库；
       也可用 inspect_book 直接对书库里的一本文字类书籍做只读体检；
    4. 目录检索 filter_overview：在不发新探测的前提下，按关键词 / 舱 / 状态
       对能力清单做即时筛选；
    5. 总成报告 build_report：把当前实测的总览与自检整理成可保存的
       Markdown / JSON 报告（内容全部来自当场实测，不编造指标）；
    6. 统一入口：GET /api/engine（可带 q / layer / state）、GET /api/engine/selfcheck、
       GET /api/engine/report、GET /api/engine/books、POST /api/engine/inspect、
       POST /api/engine/inspect_book，以及 scripts/stella.py 命令行诊断；
    7. 面板能力直达：工具箱 STELLA 面板对已核实落点的能力提供「直达」按钮
       （跳转到对应工具箱面板），书籍详情提供「STELLA 体检」只读快捷入口；
    8. 自由顺手的工作台：面板现场在当前标签页内保留（关闭重开 / 刷新不丢，
       仅 sessionStorage、本机、关标签即清）；可筛选书单、选中即体检、
       上一本 / 下一本连续只读体检并记住每次结果；Ctrl+Shift+E 随时进出
       STELLA，面板内 / 检索能力、Ctrl+Enter 体检；体检结果后直接给出
       通往已核实落点的「下一步」。

红线：
  - 纯标准库；零外联、零遥测；
  - 只读：本模块不修改书库文件、不写配置、不建表、不联网；
  - 不重复实现：探测与体检一律调用既有模块的公开函数；
  - 不编造：能力状态来自运行时探测，缺失 / 降级一律如实说明。
"""
import importlib
import json
import os
import pathlib
import platform
import re
import sqlite3
import sys
import time

CORE = None

ENGINE_ID = "stella"
ENGINE_CODE = "STELLA"
ENGINE_NAME = "星流引擎"
ENGINE_VERSION = "1.3.0"
ENGINE_TAGLINE = "解析 · 净化 · 检索 · 整理 · 守护 · 联通"
ENGINE_BOUNDARY = ("总成层：统一清单、如实自检、只读体检、目录检索、能力直达、工作现场延续、总成报告与统一入口；底层能力仍由各 shuge_* 模块实现，"
                   "不改原书、不改配置、不联网。")

MAX_INSPECT_RAW = 1_000_000       # 单次最多接收的字符数（超过直接 413）
MAX_INSPECT_CHARS = 120_000        # 单次实际体检的字符数（超过截断并如实 warning）
PREVIEW_CHARS = 480

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

STATE_READY = "ready"
STATE_DEGRADED = "degraded"
STATE_UNAVAILABLE = "unavailable"
STATE_TEXT = {STATE_READY: "就绪", STATE_DEGRADED: "部分可用", STATE_UNAVAILABLE: "不可用"}

_STELLA_ERRORS = [
    ("SH-STELLA-001", 400, "引擎体检：文本为空或不是字符串",
     "请粘贴要体检的文本（不能为空）", "粘贴一段正文后再点开始体检", False),
    ("SH-STELLA-002", 413, "引擎体检：文本超过单次接收上限（1,000,000 字符）",
     "文本太长，请分段粘贴后再体检", "把文本分成几段，或到 TXT 排版诊所按书处理", True),
    ("SH-STELLA-003", 400, "引擎报告：不支持的导出格式（仅 md / json）",
     "导出格式只支持 Markdown（md）或 JSON（json）", "改用 md 或 json 重新导出", False),
    ("SH-STELLA-004", 400, "引擎目录：不支持的筛选条件（layer 须为舱 id，state 须为 ready/degraded/unavailable）",
     "筛选条件无效，请重新选择舱或状态", "清除筛选条件后重试", False),
]


class BookInspectError(Exception):
    """书籍只读体检 / 书库列表的业务错误（带统一错误目录编码与 HTTP 状态）。"""

    def __init__(self, code, status, message):
        super().__init__(message)
        self.code = code
        self.status = int(status or 400)
        self.message = message


def core_init(core):
    global CORE
    CORE = core
    _register_errors()


def _register_errors():
    try:
        err_mod = getattr(CORE, "ERR", None)
        if err_mod is None:
            return
        existing = set(getattr(err_mod, "_BY_CODE", {}))
        for code, http, dev, msg, action, retryable in _STELLA_ERRORS:
            if code in existing:
                continue
            err_mod.C.append({"code": code, "http": http, "dev": dev, "message": msg,
                              "action": action, "retryable": bool(retryable), "log": False})
        err_mod._BY_CODE = {x["code"]: x for x in err_mod.C}
    except Exception:
        pass


# ===========================================================================
# 六大舱 · 三十项能力清单（声明式，单一来源）
# ===========================================================================
LAYERS = (
    {"id": "ingest", "name": "解析舱", "name_en": "Ingest", "badge": "解",
     "summary": "把电子书、旧格式文档、漫画合集与压缩包读成可读正文或逐页页面。"},
    {"id": "clean", "name": "净化舱", "name_en": "Clean", "badge": "净",
     "summary": "防乱码、清不可见字符、规则净化与本地疫苗；默认保守，原文通道始终保留。"},
    {"id": "index", "name": "检索舱", "name_en": "Index", "badge": "索",
     "summary": "全文检索、本地词典、ISBN 查重与文字版总览，全部在本机完成。"},
    {"id": "curate", "name": "整理舱", "name_en": "Curate", "badge": "整",
     "summary": "体检修复、合并、归拢、作者舱、虚拟合集、版本族、对账诊所与书摘导出。"},
    {"id": "guard", "name": "守护舱", "name_en": "Guard", "badge": "守",
     "summary": "安全解析、账号边界、备份校验、统一撤销、错误目录与瞬隐护读。"},
    {"id": "lan", "name": "联通舱", "name_en": "Link", "badge": "联",
     "summary": "只在同一 Wi-Fi 私网内：投递箱、遥控第二屏、离线包、多设备与 OPDS/KOSync。"},
)

# 每项：id / name / name_en / layer / py（可导入模块）/ files（静态文件）/
#       summary / entry / probe（探测函数名，见 _PROBES）
CAPABILITIES = (
    # ---------------- 解析舱 ----------------
    {
        "id": "formats", "name": "原生格式解析", "name_en": "Native Format Parser", "layer": "ingest",
        "py": ("shuge_formats",), "files": (),
        "summary": "纯标准库内置解析 TXT / MD / FB2 / HTML / DOCX / DOCM / ODT / RTF / UMD / MOBI / AZW3 / DOC，"
                   "以及 PML/PMLZ、TXTZ、HTMLZ、OEB、FBZ、LRS、TCR、XPS/OXPS、MHT、JAR、WPS 等冷门旧格式。",
        "entry": "扫描与阅读解析（shuge_formats.extract_book_text）", "probe": "formats",
    },
    {
        "id": "engines", "name": "随包双格式引擎", "name_en": "Bundled Format Engines", "layer": "ingest",
        "py": ("shuge_engines",), "files": (),
        "summary": "随包 Eruditio 与 ebook-rs 离线兜底：LIT / LRF / SNB / RB / CHM / DjVu 文字层 / PDB / KFX / AZW4 等旧格式，"
                   "不要求另装 Calibre / LibreOffice。",
        "entry": "shuge_engines.engine_info / convert_to_text", "probe": "engines",
    },
    {
        "id": "archive", "name": "内置压缩解压引擎", "name_en": "Archive Engine", "layer": "ingest",
        "py": ("shuge_archive",), "files": (),
        "summary": "随包 7-Zip 封装：RAR / RAR5 / 7Z / 加密 ZIP / CBR / CB7 与嵌套压缩包；拒绝目录穿越与符号链接。",
        "entry": "压缩包页解压入库 / shuge_archive.list_entries · extract", "probe": "archive",
    },
    {
        "id": "comics", "name": "漫画逐页与 CBC 合集", "name_en": "Comic Pages & CBC Collections", "layer": "ingest",
        "py": ("shuge_formats",), "files": (),
        "summary": "CBZ / CBT 纯标准库读取，CBR / CB7 走随包 7-Zip；CBC（Calibre 漫画合集）按 comics.txt 顺序展开多卷并给出"
                   "「标题 · 第 N 页」，坏条目如实 warning，不执行包内任何内容。",
        "entry": "GET /api/book/<id>/toc · /content/<n> · /cover", "probe": "comics",
    },
    {
        "id": "epub_render", "name": "EPUB 渲染净化", "name_en": "EPUB Render Guard", "layer": "ingest",
        "py": ("shuge_epub_render",), "files": (),
        "summary": "原书 CSS 作用域隔离、@import 展开、url() 本地化与危险声明过滤；安全内联 SVG / MathML；"
                   "脚本、外链与协议相对资源一律拦截。",
        "entry": "阅读器章节渲染（server.py 兼容别名导入）", "probe": "epub_render",
    },
    # ---------------- 净化舱 ----------------
    {
        "id": "purify", "name": "星流净化引擎", "name_en": "Purify Engine", "layer": "clean",
        "py": ("shuge_purify",), "files": (),
        "summary": "规则净化 + 防乱码 + 不可见字符清理：字面量 AC 自动机、包含 / 整词 / 白名单、跨内联标签、"
                   "红旗正则预检、试算 diff 与另存净化版（原书 sha256 不变）。",
        "entry": "/api/purify/* · /api/book/<id>/purify*", "probe": "purify",
    },
    {
        "id": "vaccine", "name": "本地疫苗", "name_en": "Local Vaccine", "layer": "clean",
        "py": ("shuge_vaccine",), "files": (),
        "summary": "净化规则的离线分发：.xlc 疫苗卡 / .xlv 疫苗包（manifest + 逐文件 sha256）；导入先预览、包默认停用、"
                   "可整包回滚；不联网、不订阅。",
        "entry": "/api/vaccine/*", "probe": "vaccine",
    },
    # ---------------- 检索舱 ----------------
    {
        "id": "fts", "name": "全文检索", "name_en": "Full-text Search", "layer": "index",
        "py": ("shuge_fts",), "files": (),
        "summary": "SQLite FTS5 trigram 索引；后台线程分批索引 EPUB 与文本文档；结果按书分组、高亮片段并可跳转。",
        "entry": "/api/fts/* · /api/search?full=1", "probe": "fts",
    },
    {
        "id": "dict", "name": "本地 StarDict 词典", "name_en": "Local Dictionary", "layer": "index",
        "py": ("shuge_dict",), "files": (),
        "summary": "划词查询 data/dicts 的本地 StarDict 词典（.ifo/.idx/.dict 或压缩 .idx.gz/.dict.dz）；精确优先、前缀补充，完全离线。",
        "entry": "/api/dict/list · /api/dict/lookup", "probe": "dict",
    },
    {
        "id": "isbn", "name": "ISBN 本地查重", "name_en": "Local ISBN Check", "layer": "index",
        "py": ("shuge_isbn",), "files": (),
        "summary": "在本地书库里比对 ISBN-10 / 13（元数据与 EPUB OPF 的 dc:identifier）；不联网查任何书目库。",
        "entry": "/api/isbn/lookup", "probe": "isbn",
    },
    {
        "id": "overview", "name": "文字版书库总览", "name_en": "Library Overview", "layer": "index",
        "py": ("shuge_overview",), "files": (),
        "summary": "把可提取正文的书汇总成可筛选、可搜索、可预览的总览表；分页 + 缓存，单请求即时计算有上限。",
        "entry": "/api/overview/*", "probe": "overview",
    },
    # ---------------- 整理舱 ----------------
    {
        "id": "maint", "name": "书库体检与修复", "name_en": "Library Maintenance", "layer": "curate",
        "py": ("shuge_maint",), "files": (),
        "summary": "书库体检、批量修复、任务中心与导入配置套用；修改前写快照可复原，任务由守护线程串行执行。",
        "entry": "/api/maint/*", "probe": "maint",
    },
    {
        "id": "merge", "name": "物理合并", "name_en": "Physical Merge", "layer": "curate",
        "py": ("shuge_merge",), "files": (),
        "summary": "EPUB / TXT / 漫画 CBZ 合并：先预览再执行，产物另存 _已转换/合集/，不覆盖原书、可撤销；合并版正文转义并剥离脚本。",
        "entry": "/api/merge/*", "probe": "merge",
    },
    {
        "id": "gather", "name": "多文件夹归拢", "name_en": "Folder Gather", "layer": "curate",
        "py": ("shuge_gather",), "files": (),
        "summary": "把散落在多个本机文件夹里的电子书归拢到书库根目录：先预览、同名不覆盖、可选含压缩包、跨盘先复制校验、可撤销。",
        "entry": "/api/gather/*", "probe": "gather",
    },
    {
        "id": "authors", "name": "作者水密舱", "name_en": "Author Vaults", "layer": "curate",
        "py": ("shuge_authors",), "files": (),
        "summary": "按作者归档到 书库/作者/<作者>/（可选首字分桶）：先预览再应用，保留书籍 ID 与进度，可撤销。",
        "entry": "/api/authors_org/*", "probe": "authors",
    },
    {
        "id": "virtual", "name": "虚拟合集与阅读队列", "name_en": "Virtual Collections & Queue", "layer": "curate",
        "py": ("shuge_books", "shuge_readq"), "files": (),
        "summary": "不动原文件把分卷逻辑归成整本（collections.json）；分卷按队列顺序读，状态 unread / reading / read，读完一卷接下一卷。",
        "entry": "/api/virtual/*", "probe": "virtual",
    },
    {
        "id": "versions", "name": "版本族", "name_en": "Version Families", "layer": "curate",
        "py": ("shuge_versions",), "files": (),
        "summary": "把同一作品的不同格式 / 副本 / 版本归族，指定主版本、合并或移出；不改 books 表，不物理删除副本。",
        "entry": "/api/versions/*", "probe": "versions",
    },
    {
        "id": "iteration", "name": "对账 · 诊所 · 随身包", "name_en": "Reconcile · Clinic · Portable", "layer": "curate",
        "py": ("shuge_iteration",), "files": (),
        "summary": "书库对账与手动重连、TXT 排版诊所、选书随身包、读后记与评分、作者别名、只读空间账本与可撤销清空回收站。",
        "entry": "/api/iteration/* · /api/book/<id>/clinic*", "probe": "iteration",
    },
    {
        "id": "exports", "name": "批注书摘导出", "name_en": "Notes Export", "layer": "curate",
        "py": ("shuge_exports",), "files": (),
        "summary": "跨书按书 / 系列 / 标签筛选，导出 Markdown 或自包含 HTML 书摘（无外链、无脚本），先预览再下载。",
        "entry": "/api/export/notes*", "probe": "exports",
    },
    # ---------------- 守护舱 ----------------
    {
        "id": "safety", "name": "安全解析基元", "name_en": "Safe Parsing Primitives", "layer": "guard",
        "py": ("shuge_safety",), "files": (),
        "summary": "所有 XML 统一经安全解析入口：拒绝 DOCTYPE / ENTITY（阻断 XXE 与实体膨胀），并限制 XML 体积。",
        "entry": "shuge_safety.xml_fromstring · xml_iterparse", "probe": "safety",
    },
    {
        "id": "auth", "name": "账号与局域网边界", "name_en": "Accounts & LAN Boundary", "layer": "guard",
        "py": ("shuge_auth",), "files": (),
        "summary": "本机免登录；开启局域网共享后 scrypt 密码哈希、HttpOnly 会话、CSRF 校验、登录限流与 Host / Origin / 私网来源校验，"
                   "管理员 / 普通用户 / 只读访客分级。",
        "entry": "/api/login · /api/users · /api/pair/*", "probe": "auth",
    },
    {
        "id": "backupx", "name": "备份校验与恢复", "name_en": "Backup Verify & Restore", "layer": "guard",
        "py": ("shuge_backupx",), "files": (),
        "summary": "恢复前校验 zip / manifest / SQLite integrity / 数据结构版本 / 必需表；恢复前快照、失败回滚，成功后只清可重建缓存。",
        "entry": "/api/backup/validate · /api/backup/restore", "probe": "backupx",
    },
    {
        "id": "undo", "name": "统一撤销中心", "name_en": "Unified Undo", "layer": "guard",
        "py": ("shuge_undo",), "files": (),
        "summary": "汇总 maint / meta / calibre / merge / pipeline / quarantine / collections 等可撤销记录，按来源执行既有撤销逻辑。",
        "entry": "/api/undo/list · /api/undo/apply", "probe": "undo",
    },
    {
        "id": "errors", "name": "统一错误目录", "name_en": "Error Catalog", "layer": "guard",
        "py": ("shuge_errors",), "files": (),
        "summary": "所有 SH- 错误码单源登记（含义、用户文案、下一步、是否可重试），错误响应统一带 code + 请求编号。",
        "entry": "/api/errors/catalog", "probe": "errors",
    },
    {
        "id": "guard_read", "name": "瞬隐护读", "name_en": "Privacy Reading Guard", "layer": "guard",
        "py": (), "files": ("web/enhance.js", "desktop/ShugeShell.cs"),
        "summary": "一键毛玻璃、失焦自动遮罩、桌面壳老板键、八扇区快捷轮盘、安全封面、无痕阅读、沉浸全屏与新手教程。",
        "entry": "顶栏「护读」/ Ctrl+Alt+B / Ctrl+Alt+H", "probe": "guard_read",
    },
    # ---------------- 联通舱 ----------------
    {
        "id": "inbox", "name": "局域网投递箱", "name_en": "LAN Inbox", "layer": "lan",
        "py": ("shuge_inbox",), "files": (),
        "summary": "电脑端开启后生成一次性短时令牌与离线二维码，手机同 Wi-Fi 扫码上传到待处理队列，电脑端先审后收；默认关闭。",
        "entry": "/api/inbox/* · /inbox", "probe": "inbox",
    },
    {
        "id": "remote", "name": "手机遥控第二屏", "name_en": "Phone Remote", "layer": "lan",
        "py": ("shuge_remote",), "files": (),
        "summary": "实验室开关开启后，手机同 Wi-Fi 只读查看当前书目录 / 书签 / 批注 / 进度，并可提交白名单遥控指令（翻页 / 跳章 / 朗读）；默认关闭。",
        "entry": "/api/remote/* · /remote", "probe": "remote",
    },
    {
        "id": "offline", "name": "手机离线阅读包", "name_en": "Offline Reading Pack", "layer": "lan",
        "py": ("shuge_offline",), "files": (),
        "summary": "把单本书导出为自包含 HTML 或标准 EPUB（带 CSP、不含任何令牌）；离线包从不发写请求，进度只走导出同步文件回流。",
        "entry": "/api/book/<id>/offline/(html|epub|info)", "probe": "offline",
    },
    {
        "id": "multidevice", "name": "局域网多设备", "name_en": "LAN Multi-device", "layer": "lan",
        "py": ("shuge_multidevice",), "files": (),
        "summary": "只读汇总同 Wi-Fi 多设备状态、访客保障与脱敏访问记录；仅私网同源，不开公网、不回传令牌 / 密码 / cookie。",
        "entry": "/api/lan/multidevice/*", "probe": "multidevice",
    },
    {
        "id": "ext", "name": "OPDS 与 KOSync", "name_en": "OPDS & KOSync", "layer": "lan",
        "py": ("shuge_ext",), "files": (),
        "summary": "OPDS 1.2 目录订阅（导航 / 全部 / 最近 / 作者 / 系列 / 搜索 / 下载）与 KOReader KOSync 进度同步，仅局域网可用。",
        "entry": "/opds · /kosync", "probe": "ext",
    },
)

_CAPS_BY_ID = {c["id"]: c for c in CAPABILITIES}


# ===========================================================================
# 基础工具
# ===========================================================================
def _short_err(e):
    msg = str(e)
    msg = re.sub(r"[A-Za-z]:\\[^\s，。；]+", "<路径>", msg)
    msg = msg.replace(BASE_DIR, "<程序目录>")
    return "%s: %s" % (type(e).__name__, msg[:120])


def _load(modname, attrs=()):
    m = importlib.import_module(modname)
    missing = [a for a in attrs if not hasattr(m, a)]
    if missing:
        raise RuntimeError("模块 %s 缺少 %s" % (modname, "、".join(missing)))
    return m


def _fts5_supported():
    """在内存库里建一张 FTS5 表验证当前 SQLite 是否编入 FTS5（不落盘）。"""
    conn = None
    try:
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        return True
    except Exception:
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _preview(text, limit=PREVIEW_CHARS):
    s = "" if text is None else str(text)
    if len(s) <= limit:
        return s, False
    return s[:limit] + "…", True


def _sum_counts(d):
    total = 0
    if isinstance(d, dict):
        for v in d.values():
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                total += int(v)
    return total


def _count_ifos(folder):
    if not os.path.isdir(folder):
        return 0
    try:
        return sum(1 for n in os.listdir(folder) if n.lower().endswith(".ifo"))
    except OSError:
        return 0


# ===========================================================================
# 运行时探测（每项能力一个探测函数，返回 (state, detail, facts)）
# ===========================================================================
def _p_formats(uid, ctx):
    m = _load("shuge_formats", ("extract_book_text", "TEXT_EXTS", "COMIC_EXTS", "EPUB_CONTAINER_EXTS"))
    composite = sorted((getattr(m, "COMPOSITE_BOOK_EXTS", {}) or {}).keys())
    facts = {
        "text_exts": len(m.TEXT_EXTS),
        "comic_exts": sorted(m.COMIC_EXTS),
        "epub_containers": sorted(m.EPUB_CONTAINER_EXTS),
        "composite_exts": composite,
    }
    detail = "登记文本格式 %d 个（含冷门旧格式）、漫画 %d 种、EPUB 容器变体 %d 个" % (
        facts["text_exts"], len(facts["comic_exts"]), len(facts["epub_containers"]))
    return STATE_READY, detail, facts


def _p_engines(uid, ctx):
    m = _load("shuge_engines", ("engine_info",))
    info = m.engine_info() or {}
    ok_names = [str(v.get("label") or k) for k, v in info.items() if v.get("available")]
    miss_names = [str(v.get("label") or k) for k, v in info.items() if not v.get("available")]
    facts = {"engines": {k: bool((v or {}).get("available")) for k, v in info.items()}}
    if ok_names and not miss_names:
        return STATE_READY, "随包引擎就位：" + " / ".join(ok_names), facts
    if ok_names:
        return STATE_DEGRADED, "可用：%s；缺失：%s" % (" / ".join(ok_names), " / ".join(miss_names)), facts
    return STATE_UNAVAILABLE, "随包 Eruditio / ebook-rs 引擎在当前平台不可用（可能未随包）", facts


def _p_archive(uid, ctx):
    m = _load("shuge_archive", ("engine_info",))
    info = m.engine_info() or {}
    facts = {"available": bool(info.get("available")), "bundled": bool(info.get("bundled")),
             "name": str(info.get("name") or "7-Zip"), "version": str(info.get("version") or "")}
    if facts["available"]:
        where = "随包" if facts["bundled"] else "系统命令"
        return STATE_READY, "7-Zip（%s）就位：RAR / 7Z / CBR / CB7 与嵌套压缩包可读" % where, facts
    return STATE_UNAVAILABLE, "未找到 7-Zip：RAR / 7Z / 加密 ZIP / CB7 等压缩与漫画格式不可用", facts


def _p_comics(uid, ctx):
    fm = _load("shuge_formats", ("COMIC_EXTS",))
    exts = sorted(fm.COMIC_EXTS)
    facts = {"comic_exts": exts}
    core = ctx.get("core")
    has_cbc = False
    if core is not None:
        has_cbc = callable(getattr(core, "_comic_list", None)) and callable(getattr(core, "_cbc_list_pages", None))
    else:
        try:
            with open(os.path.join(BASE_DIR, "server.py"), "r", encoding="utf-8", errors="replace") as f:
                src = f.read()
            has_cbc = ("def _comic_list(" in src) and ("def _cbc_list_pages(" in src)
        except OSError:
            has_cbc = False
    names = " / ".join(x.upper() for x in exts)
    if has_cbc:
        return STATE_READY, "漫画 %d 种（%s）；CBC 清单展开与嵌套读取已接入" % (len(exts), names), facts
    return STATE_DEGRADED, "漫画格式登记 %d 种（%s），但未找到服务端 CBC 展开实现" % (len(exts), names), facts


def _p_epub_render(uid, ctx):
    _load("shuge_epub_render", ("is_blocked_resource", "scope_epub_css", "Sanitizer"))
    return STATE_READY, "渲染净化接口就位（资源拦截 / CSS 作用域 / 章节净化）", {"module": "shuge_epub_render"}


def _p_purify(uid, ctx):
    p = _load("shuge_purify", ("build_ctx", "purify_text", "rules_hash", "load_config", "clean_invisible"))
    cfg = p.load_config(uid) or {}
    rules = cfg.get("rules") or []
    enabled_rules = sum(1 for r in rules if isinstance(r, dict) and r.get("enabled"))
    h = str(p.rules_hash(cfg) or "")
    facts = {"enabled": bool(cfg.get("enabled")), "rules": len(rules), "rules_enabled": enabled_rules,
             "whitelist": len(cfg.get("whitelist") or []), "rules_hash": h[:16]}
    detail = "净化总开关%s；规则 %d 条（启用 %d）、白名单 %d 条；规则集指纹 %s" % (
        "已开启" if facts["enabled"] else "关闭（默认）", facts["rules"], facts["rules_enabled"],
        facts["whitelist"], facts["rules_hash"][:12] if h else "—")
    return STATE_READY, detail, facts


def _p_vaccine(uid, ctx):
    _load("shuge_vaccine", ("handle", "PREFIX"))
    return STATE_READY, "本地疫苗接口就位（.xlc / .xlv 纯本地导入，安装后默认停用）", {"module": "shuge_vaccine"}


def _p_fts(uid, ctx):
    m = _load("shuge_fts", ("status", "search_multi"))
    fts5_ok = _fts5_supported()
    facts = {"fts5": bool(fts5_ok)}
    if not fts5_ok:
        return STATE_DEGRADED, "当前 Python 的 SQLite 未编入 FTS5，全文检索不可用", facts
    detail = "SQLite FTS5 接口就位"
    core = ctx.get("core")
    dbp = ""
    try:
        dbp = m._fts_path() if core is not None else ""
    except Exception:
        dbp = ""
    if dbp and os.path.isfile(dbp):
        try:
            uri = pathlib.Path(dbp).resolve().as_uri() + "?mode=ro"
            conn = sqlite3.connect(uri, uri=True)
            try:
                n = int(conn.execute("SELECT COUNT(*) AS c FROM fts_state").fetchone()[0])
            finally:
                conn.close()
            facts["indexed"] = n
            detail += "；已索引 %d 本" % n
        except Exception:
            pass
    return STATE_READY, detail, facts


def _p_dict(uid, ctx):
    _load("shuge_dict", ("handle",))
    core = ctx.get("core")
    data_dir = (getattr(core, "DATA_DIR", "") if core is not None else "") or os.path.join(BASE_DIR, "data")
    n = _count_ifos(os.path.join(data_dir, "dicts"))
    facts = {"dicts": n}
    if n:
        return STATE_READY, "查询接口就位；data/dicts 中发现 %d 本 StarDict 词典" % n, facts
    return STATE_READY, "查询接口就位；data/dicts 里暂无词典（放入 .ifo/.idx/.dict 后自动扫描）", facts


def _p_isbn(uid, ctx):
    _load("shuge_isbn", ("handle",))
    return STATE_READY, "ISBN-10 / ISBN-13 本地比对接口就位（不联网）", {"module": "shuge_isbn"}


def _p_overview(uid, ctx):
    _load("shuge_overview", ("handle",))
    return STATE_READY, "文字版总览接口就位（分页 + 缓存）", {"module": "shuge_overview"}


def _basic_probe(modname, detail, attrs=("handle",)):
    def _probe(uid, ctx):
        _load(modname, attrs)
        return STATE_READY, detail, {"module": modname}
    return _probe


_p_maint = _basic_probe("shuge_maint", "书库体检 / 批量修复 / 任务中心 / 导入配置接口就位")
_p_merge = _basic_probe("shuge_merge", "EPUB / TXT / 漫画 CBZ 合并接口就位（先预览、不覆盖原书、可撤销）")
_p_gather = _basic_probe("shuge_gather", "多文件夹归拢接口就位（先预览、同名不覆盖、可撤销）")
_p_authors = _basic_probe("shuge_authors", "作者水密舱接口就位（先预览、保留书籍 ID、可撤销）")
_p_versions = _basic_probe("shuge_versions", "版本族接口就位（只归组，不改 books 表、不删副本）")
_p_iteration = _basic_probe("shuge_iteration", "对账 / TXT 排版诊所 / 选书随身包 / 读后记 / 作者别名接口就位")
_p_backupx = _basic_probe("shuge_backupx", "备份校验与恢复前置拦截接口就位")
_p_undo = _basic_probe("shuge_undo", "统一撤销中心接口就位")
_p_inbox = _basic_probe("shuge_inbox", "投递箱接口就位（默认关闭，电脑端手动开启后才生成一次性令牌）")
_p_multidevice = _basic_probe("shuge_multidevice", "局域网多设备状态接口就位（仅私网、访问记录脱敏）")


def _p_offline(uid, ctx):
    _load("shuge_offline", ("build_html", "build_epub", "export_chapters"))
    return STATE_READY, "手机离线阅读包（自包含 HTML / 标准 EPUB）接口就位", {"module": "shuge_offline"}


def _p_ext(uid, ctx):
    _load("shuge_ext", ("opds_root", "opds_books", "ensure_kosync_tables"))
    return STATE_READY, "OPDS 1.2 与 KOSync 路由已登记（仅局域网共享模式可用）", {"module": "shuge_ext"}


def _p_virtual(uid, ctx):
    _load("shuge_books", ("handle",))
    _load("shuge_readq", ("handle",))
    return STATE_READY, "虚拟合集 + 跨卷阅读队列接口就位（只写 collections.json，不动原书）", {
        "modules": ["shuge_books", "shuge_readq"]}


def _p_exports(uid, ctx):
    m = _load("shuge_exports", ("handle", "FORMATS"))
    return STATE_READY, "批注书摘导出接口就位（%s）" % " / ".join(m.FORMATS), {"formats": list(m.FORMATS)}


def _p_safety(uid, ctx):
    m = _load("shuge_safety", ("xml_fromstring",))
    blocked = False
    try:
        m.xml_fromstring(b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>')
    except Exception:
        blocked = True
    if blocked:
        return STATE_READY, "安全 XML 入口生效：拒绝 DOCTYPE / ENTITY（XXE 与实体膨胀拦截）", {"xxe_blocked": True}
    return STATE_DEGRADED, "安全 XML 入口未拦截 DOCTYPE，请检查 shuge_safety", {"xxe_blocked": False}


def _p_auth(uid, ctx):
    _load("shuge_auth", ("hash_password", "verify_password", "create_session", "lan_candidates"))
    return STATE_READY, "账号 / 会话 / CSRF / 私网来源校验模块就位（scrypt 密码哈希）", {"module": "shuge_auth"}


def _p_errors(uid, ctx):
    m = _load("shuge_errors", ("all_codes",))
    n = len(m.all_codes())
    return STATE_READY, "统一错误目录登记 %d 个错误码" % n, {"codes": n}


def _p_guard_read(uid, ctx):
    need = ("web/enhance.js", "desktop/ShugeShell.cs")
    present = {f: os.path.isfile(os.path.join(BASE_DIR, f)) for f in need}
    missing = [f for f in need if not present[f]]
    if missing:
        return STATE_DEGRADED, "护读文件缺失：" + "、".join(missing), {"files": present}
    return STATE_READY, "web/enhance.js 与 desktop/ShugeShell.cs 就位（瞬隐遮罩 / 老板键 / 快捷轮盘 / 安全封面）", {"files": present}


def _p_remote(uid, ctx):
    _load("shuge_remote", ("handle",))
    enabled = None
    core = ctx.get("core")
    try:
        lab = importlib.import_module("shuge_lab")
        if core is not None and getattr(lab, "CORE", None) is not None:
            enabled = bool(lab.is_enabled("remote"))
    except Exception:
        enabled = None
    if enabled is True:
        detail = "接口就位；实验室开关已开启，可在电脑阅读器生成一次性手机接入码"
    elif enabled is False:
        detail = "接口就位；实验室开关关闭（默认关闭，需管理员在本机手动开启）"
    else:
        detail = "接口就位；默认关闭（需管理员在本机实验室手动开启）"
    return STATE_READY, detail, {"enabled": enabled}


_PROBES = {
    "formats": _p_formats,
    "engines": _p_engines,
    "archive": _p_archive,
    "comics": _p_comics,
    "epub_render": _p_epub_render,
    "purify": _p_purify,
    "vaccine": _p_vaccine,
    "fts": _p_fts,
    "dict": _p_dict,
    "isbn": _p_isbn,
    "overview": _p_overview,
    "maint": _p_maint,
    "merge": _p_merge,
    "gather": _p_gather,
    "authors": _p_authors,
    "virtual": _p_virtual,
    "versions": _p_versions,
    "iteration": _p_iteration,
    "exports": _p_exports,
    "safety": _p_safety,
    "auth": _p_auth,
    "backupx": _p_backupx,
    "undo": _p_undo,
    "errors": _p_errors,
    "guard_read": _p_guard_read,
    "inbox": _p_inbox,
    "remote": _p_remote,
    "offline": _p_offline,
    "multidevice": _p_multidevice,
    "ext": _p_ext,
}


def _catalog_issues():
    """自检用：校验声明式能力清单本身的完整性（id 唯一、所属舱合法、探测已登记、关键字段齐全）。"""
    issues = []
    lids = [str(ly.get("id") or "") for ly in LAYERS]
    if len(lids) != len(set(lids)) or not all(lids):
        issues.append("舱 id 缺失或重复")
    cids = [str(c.get("id") or "") for c in CAPABILITIES]
    if len(cids) != len(set(cids)) or not all(cids):
        issues.append("能力 id 缺失或重复")
    known = set(lids)
    for c in CAPABILITIES:
        cid = str(c.get("id") or "?")
        if c.get("layer") not in known:
            issues.append("%s 所属舱未知" % cid)
        if c.get("probe") not in _PROBES:
            issues.append("%s 探测函数未登记（%s）" % (cid, c.get("probe")))
        for k in ("name", "layer", "summary", "entry"):
            if not str(c.get(k) or "").strip():
                issues.append("%s 缺少 %s" % (cid, k))
    return issues


# ===========================================================================
# 总览 / 自检 / 体检
# ===========================================================================
def engine_info(core=None):
    c = core if core is not None else CORE
    app_version = str(getattr(c, "VERSION", "") or "") if c is not None else ""
    return {
        "id": ENGINE_ID, "code": ENGINE_CODE, "name": ENGINE_NAME, "version": ENGINE_VERSION,
        "display": "%s · %s" % (ENGINE_NAME, ENGINE_CODE),
        "tagline": ENGINE_TAGLINE, "boundary": ENGINE_BOUNDARY,
        "app_version": app_version,
        "layer_count": len(LAYERS), "capability_count": len(CAPABILITIES),
        "layers": [dict(l) for l in LAYERS],
    }


def health_brief():
    """挂在公开 /api/health 上的极简引擎标识（不含任何路径或运行数据）。"""
    return {"id": ENGINE_ID, "code": ENGINE_CODE, "name": ENGINE_NAME, "version": ENGINE_VERSION}


def _public_cap(cap):
    return {
        "id": cap["id"], "name": cap["name"], "name_en": cap["name_en"], "layer": cap["layer"],
        "summary": cap["summary"], "entry": cap["entry"],
        "modules": list(cap["py"]) + list(cap["files"]),
    }


def _probe_cap(cap, uid, ctx):
    fn = _PROBES.get(cap["probe"])
    started = time.time()
    if fn is None:
        state, detail, facts = STATE_UNAVAILABLE, "未登记的探测函数：%s" % cap["probe"], {}
    else:
        try:
            state, detail, facts = fn(uid, ctx)
        except Exception as e:
            state, detail, facts = STATE_UNAVAILABLE, "探测失败：%s" % _short_err(e), {}
    if state not in STATE_TEXT:
        state = STATE_DEGRADED
    out = _public_cap(cap)
    out.update({
        "state": state, "state_text": STATE_TEXT[state],
        "detail": str(detail or "")[:300], "facts": facts if isinstance(facts, dict) else {},
        "elapsed_ms": int(round((time.time() - started) * 1000)),
    })
    return out


def _norm_filter(q, layer, state):
    """校验并归一化目录筛选条件；非法舱 / 状态抛 ValueError。"""
    qs = str(q or "").strip()[:120]
    lf = str(layer or "").strip().lower()
    st = str(state or "").strip().lower()
    if lf and lf not in [ly["id"] for ly in LAYERS]:
        raise ValueError("未知的舱：%s（可选：%s）" % (lf, " / ".join(ly["id"] for ly in LAYERS)))
    if st and st not in STATE_TEXT:
        raise ValueError("未知的状态：%s（可选：ready / degraded / unavailable）" % st)
    tokens = [t for t in re.split(r"\s+", qs.lower()) if t]
    return qs, lf, st, tokens


def _cap_haystack(cap, layer):
    parts = [cap.get("id"), cap.get("name"), cap.get("name_en"), cap.get("summary"),
             cap.get("entry"), cap.get("detail"), cap.get("state_text"),
             (layer or {}).get("name"), (layer or {}).get("name_en"), (layer or {}).get("badge")]
    for m in (cap.get("modules") or []):
        parts.append(str(m))
    return " ".join(str(p) for p in parts if p).lower()


def filter_overview(ov, q=None, layer=None, state=None):
    """按关键词 / 舱 / 状态筛选 overview 的结果（纯函数，不修改入参）。

    - q：按空白拆成多个关键词（全部命中才算匹配，英文不区分大小写）；
    - layer：舱 id（ingest / clean / index / curate / guard / lan）；
    - state：ready / degraded / unavailable；
    - summary 的 ready / degraded / unavailable 始终是全部 30 项的全局计数，
      另附 matched（命中数）、matched_counts（命中项内计数）与 filter 条件本身。
    """
    qs, lf, st, tokens = _norm_filter(q, layer, state)
    layers_out = []
    matched = 0
    mcounts = {STATE_READY: 0, STATE_DEGRADED: 0, STATE_UNAVAILABLE: 0}
    for ly in (ov.get("layers") or []):
        if lf and ly.get("id") != lf:
            continue
        caps = []
        for cap in (ly.get("capabilities") or []):
            if st and cap.get("state") != st:
                continue
            if tokens and not all(t in _cap_haystack(cap, ly) for t in tokens):
                continue
            caps.append(cap)
        if not caps:
            continue
        lc = {STATE_READY: 0, STATE_DEGRADED: 0, STATE_UNAVAILABLE: 0}
        for it in caps:
            lc[it["state"]] = lc.get(it["state"], 0) + 1
        matched += len(caps)
        for k in lc:
            mcounts[k] += lc[k]
        row = dict(ly)
        row["capabilities"] = caps
        row["counts"] = lc
        layers_out.append(row)
    out = dict(ov)
    sm = dict(ov.get("summary") or {})
    sm["matched"] = matched
    sm["matched_counts"] = mcounts
    sm["filter"] = {"q": qs, "layer": lf, "state": st, "active": bool(tokens or lf or st)}
    out["summary"] = sm
    out["layers"] = layers_out
    return out


def overview(uid=None, q=None, layer=None, state=None):
    """GET /api/engine：引擎信息 + 六大舱能力清单 + 每项能力的实时探测状态。

    可选 q / layer / state 对结果做筛选（不额外发探测）；不传筛选条件时与全量结果一致，
    仅多出 summary.matched（=30）、summary.matched_counts 与 summary.filter 三个字段。
    """
    ctx = {"core": CORE}
    by_layer = {}
    counts = {STATE_READY: 0, STATE_DEGRADED: 0, STATE_UNAVAILABLE: 0}
    for cap in CAPABILITIES:
        item = _probe_cap(cap, uid, ctx)
        counts[item["state"]] = counts.get(item["state"], 0) + 1
        by_layer.setdefault(cap["layer"], []).append(item)
    layers_out = []
    for ly in LAYERS:
        items = by_layer.get(ly["id"], [])
        lc = {"ready": 0, "degraded": 0, "unavailable": 0}
        for it in items:
            lc[it["state"]] = lc.get(it["state"], 0) + 1
        row = dict(ly)
        row["capabilities"] = items
        row["counts"] = lc
        layers_out.append(row)
    full = {
        "ok": True,
        "engine": engine_info(),
        "generated_at": int(time.time()),
        "summary": {
            "capabilities": len(CAPABILITIES), "layers": len(LAYERS),
            "ready": counts[STATE_READY], "degraded": counts[STATE_DEGRADED],
            "unavailable": counts[STATE_UNAVAILABLE],
            "state_text": dict(STATE_TEXT),
        },
        "layers": layers_out,
    }
    return filter_overview(full, q=q, layer=layer, state=state)


def _check(cid, name, level, detail):
    return {"id": cid, "name": name, "level": level, "detail": str(detail or "")[:300]}


def selfcheck(uid=None):
    """GET /api/engine/selfcheck：只读运行时自检（每项给出 ok / warn / fail / skip）。"""
    core = CORE
    checks = []

    py_ok = sys.version_info[:2] >= (3, 10)
    checks.append(_check("runtime", "Python 运行时", "ok" if py_ok else "fail",
                         "Python %s（要求 3.10+）" % platform.python_version()))

    fts5_ok = _fts5_supported()
    checks.append(_check("sqlite", "SQLite / FTS5", "ok" if fts5_ok else "fail",
                         "SQLite %s · %s" % (sqlite3.sqlite_version, "FTS5 可用" if fts5_ok else "FTS5 不可用")))

    py_mods = sorted({m for c in CAPABILITIES for m in c["py"]})
    bad = []
    for name in py_mods:
        try:
            importlib.import_module(name)
        except Exception as e:
            bad.append("%s（%s）" % (name, type(e).__name__))
    if bad:
        checks.append(_check("modules", "核心模块", "fail",
                             "%d/%d 个核心模块可导入；失败：%s" % (len(py_mods) - len(bad), len(py_mods), "、".join(bad[:6]))))
    else:
        checks.append(_check("modules", "核心模块", "ok", "%d/%d 个核心模块可导入" % (len(py_mods), len(py_mods))))

    try:
        info = importlib.import_module("shuge_engines").engine_info() or {}
        ok_names = [str(v.get("label") or k) for k, v in info.items() if v.get("available")]
        miss_names = [str(v.get("label") or k) for k, v in info.items() if not v.get("available")]
        if not miss_names:
            checks.append(_check("engines", "随包解析引擎", "ok", " / ".join(ok_names) + " 随包就位"))
        elif ok_names:
            checks.append(_check("engines", "随包解析引擎", "warn",
                                 "可用：%s；缺失：%s" % (" / ".join(ok_names), " / ".join(miss_names))))
        else:
            checks.append(_check("engines", "随包解析引擎", "warn",
                                 "Eruditio / ebook-rs 在当前平台不可用（非 Windows 绿色包属正常）"))
    except Exception as e:
        checks.append(_check("engines", "随包解析引擎", "warn", "无法探测：%s" % _short_err(e)))

    try:
        ai = importlib.import_module("shuge_archive").engine_info() or {}
        if ai.get("available"):
            checks.append(_check("archive", "随包 7-Zip", "ok",
                                 "7-Zip 就位（%s）" % ("随包" if ai.get("bundled") else "系统命令")))
        else:
            checks.append(_check("archive", "随包 7-Zip", "warn", "未找到 7-Zip：RAR / 7Z / CB7 等压缩格式相关能力受限"))
    except Exception as e:
        checks.append(_check("archive", "随包 7-Zip", "warn", "无法探测：%s" % _short_err(e)))

    data_dir = (getattr(core, "DATA_DIR", "") if core is not None else "") or os.path.join(BASE_DIR, "data")
    if not os.path.isdir(data_dir):
        checks.append(_check("data_dir", "数据目录", "warn", "数据目录尚未创建（首次启动服务时生成）"))
    elif not os.access(data_dir, os.W_OK):
        checks.append(_check("data_dir", "数据目录", "fail", "数据目录不可写，书库数据可能无法保存"))
    else:
        checks.append(_check("data_dir", "数据目录", "ok", "数据目录存在且可写"))

    db_path = (getattr(core, "DB_PATH", "") if core is not None else "") or os.path.join(data_dir, "library.db")
    if not os.path.isfile(db_path):
        checks.append(_check("library", "书库数据库", "skip", "尚未初始化书库数据库（首次启动后生成）"))
    else:
        try:
            uri = pathlib.Path(db_path).resolve().as_uri() + "?mode=ro"
            conn = sqlite3.connect(uri, uri=True)
            try:
                ver = int(conn.execute("PRAGMA user_version").fetchone()[0] or 0)
                has_books = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='books'").fetchone() is not None
            finally:
                conn.close()
            support = int(getattr(core, "SCHEMA_VERSION", 0) or 0) if core is not None else 0
            if not has_books:
                checks.append(_check("library", "书库数据库", "fail", "数据库缺少 books 表，建议用备份校验与恢复检查"))
            elif support and ver == support:
                checks.append(_check("library", "书库数据库", "ok", "数据结构 v%d，与程序一致" % ver))
            elif support and ver < support:
                checks.append(_check("library", "书库数据库", "warn",
                                     "数据结构 v%d，低于程序 v%d（下次启动自动升级）" % (ver, support)))
            elif support and ver > support:
                checks.append(_check("library", "书库数据库", "fail",
                                     "数据结构 v%d 高于程序 v%d（请升级星流书阁）" % (ver, support)))
            else:
                checks.append(_check("library", "书库数据库", "ok", "数据结构 v%d" % ver))
        except Exception as e:
            checks.append(_check("library", "书库数据库", "warn", "无法读取数据库版本：%s" % _short_err(e)))

    try:
        safe = importlib.import_module("shuge_safety")
        blocked = False
        try:
            safe.xml_fromstring(b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>')
        except Exception:
            blocked = True
        checks.append(_check("safety", "安全 XML 入口", "ok" if blocked else "fail",
                             "拒绝 DOCTYPE / ENTITY（XXE 与实体膨胀拦截生效）" if blocked
                             else "未拦截 DOCTYPE，请检查 shuge_safety"))
    except Exception as e:
        checks.append(_check("safety", "安全 XML 入口", "fail", "无法导入 shuge_safety：%s" % _short_err(e)))

    try:
        p = importlib.import_module("shuge_purify")
        cleaned = (p.clean_invisible("a\u200bb") or {}).get("text")
        cfg = p.load_config(uid)
        h = str(p.rules_hash(cfg) or "")[:12]
        if cleaned == "ab":
            checks.append(_check("purify", "净化引擎自测", "ok", "不可见字符清理生效；当前规则集指纹 %s" % h))
        else:
            checks.append(_check("purify", "净化引擎自测", "fail", "零宽字符清理自测未通过"))
    except Exception as e:
        checks.append(_check("purify", "净化引擎自测", "fail", "自测失败：%s" % _short_err(e)))

    try:
        err = importlib.import_module("shuge_errors")
        n = len(err.all_codes())
        checks.append(_check("errors", "统一错误目录", "ok" if n > 0 else "warn", "登记 %d 个错误码" % n))
    except Exception as e:
        checks.append(_check("errors", "统一错误目录", "fail", "无法读取：%s" % _short_err(e)))

    cat_issues = _catalog_issues()
    if cat_issues:
        checks.append(_check("catalog", "能力清单完整性", "fail",
                             "能力清单自检未通过：%s" % "；".join(cat_issues[:4])))
    else:
        covered = sum(1 for c in CAPABILITIES if c.get("probe") in _PROBES)
        checks.append(_check("catalog", "能力清单完整性", "ok",
                             "%d 舱 %d 项能力声明完整（id 无重复，探测覆盖 %d/%d）" % (
                                 len(LAYERS), len(CAPABILITIES), covered, len(CAPABILITIES))))

    need = ("web/index.html", "web/app.js", "web/enhance.js", "web/toolbox.js", "web/sw.js", "web/help-data.js")
    missing = [f for f in need if not os.path.isfile(os.path.join(BASE_DIR, f))]
    if missing:
        checks.append(_check("static", "前端静态资源", "fail", "缺少：" + "、".join(missing)))
    else:
        checks.append(_check("static", "前端静态资源", "ok", "%d 个前端外壳文件齐全" % len(need)))

    try:
        help_path = os.path.join(BASE_DIR, "web", "help-data.js")
        with open(help_path, "r", encoding="utf-8", errors="replace") as f:
            help_src = f.read()
        key_i = help_src.find("window.SHUGE_HELP")
        eq_i = help_src.find("=", key_i) if key_i >= 0 else -1
        help_obj = None
        if eq_i >= 0:
            body = help_src[eq_i + 1:].strip()
            if body.endswith(";"):
                body = body[:-1].strip()
            try:
                help_obj = json.loads(body)
            except Exception:
                help_obj = None
        if isinstance(help_obj, dict):
            secs = help_obj.get("sections") or []
            srcs = help_obj.get("sources") or []
            if len(secs) >= 40:
                checks.append(_check("manual", "离线说明书", "ok",
                                     "离线说明书 %d 节 · %d 份来源（web/help-data.js 可离线检索）" % (len(secs), len(srcs))))
            else:
                checks.append(_check("manual", "离线说明书", "warn",
                                     "离线说明书仅 %d 节（少于 40 节，可运行 scripts/docs2help.py 重新生成）" % len(secs)))
        else:
            checks.append(_check("manual", "离线说明书", "warn",
                                 "web/help-data.js 无法解析出 SHUGE_HELP 数据（可运行 scripts/docs2help.py 重新生成）"))
    except OSError as e:
        checks.append(_check("manual", "离线说明书", "warn", "无法读取 web/help-data.js：%s" % _short_err(e)))

    try:
        with open(os.path.join(BASE_DIR, "web", "sw.js"), "r", encoding="utf-8", errors="replace") as f:
            sw_src = f.read()
        mm = re.search(r"const\s+CACHE\s*=\s*['\"]([^'\"]+)['\"]", sw_src)
        if mm:
            checks.append(_check("sw", "离线外壳 Service Worker", "ok",
                                 "离线外壳就绪（Service Worker 缓存 %s）" % mm.group(1)))
        else:
            checks.append(_check("sw", "离线外壳 Service Worker", "warn",
                                 "web/sw.js 未找到 CACHE 缓存名，离线外壳可能未启用"))
    except OSError as e:
        checks.append(_check("sw", "离线外壳 Service Worker", "warn", "无法读取 web/sw.js：%s" % _short_err(e)))

    try:
        with open(os.path.join(BASE_DIR, "web", "index.html"), "r", encoding="utf-8", errors="replace") as f:
            html = f.read()
        ext = re.findall(r'(?:src|href)\s*=\s*["\']https?://', html, flags=re.I)
        if ext:
            checks.append(_check("no_outbound", "静态入口零外联", "fail",
                                 "index.html 出现 %d 处外域 src/href" % len(ext)))
        else:
            checks.append(_check("no_outbound", "静态入口零外联", "ok", "index.html 无外域 src/href（完全离线）"))
    except OSError as e:
        checks.append(_check("no_outbound", "静态入口零外联", "warn", "无法读取 index.html：%s" % _short_err(e)))

    cnt = {"ok": 0, "warn": 0, "fail": 0, "skip": 0}
    for ck in checks:
        cnt[ck["level"]] = cnt.get(ck["level"], 0) + 1
    if cnt["fail"]:
        verdict, vtext = "fail", "有异常"
    elif cnt["warn"]:
        verdict, vtext = "warn", "需留意"
    else:
        verdict, vtext = "ok", "健康"
    return {
        "ok": True,
        "engine": engine_info(),
        "generated_at": int(time.time()),
        "checks": checks,
        "summary": {"total": len(checks), "ok": cnt["ok"], "warn": cnt["warn"], "fail": cnt["fail"],
                    "skip": cnt["skip"], "verdict": verdict, "verdict_text": vtext},
    }


def _compact_encoding(enc):
    out = {
        "level": str(enc.get("level") or "ok"),
        "kind": str(enc.get("kind") or "ok"),
        "ratio": float(enc.get("ratio") or 0.0),
        "message": str(enc.get("message") or "")[:240],
        "can_switch_encoding": bool(enc.get("can_switch_encoding", True)),
    }
    moji = enc.get("mojibake") if isinstance(enc.get("mojibake"), dict) else {}
    out["mojibake"] = {
        "count": int(moji.get("count") or 0),
        "types": [str(x)[:24] for x in (moji.get("types") or [])[:6]],
        "samples": [str(x)[:40] for x in (moji.get("samples") or [])[:5]],
    }
    return out


def _text_stats(text):
    chars = len(text)
    non_ws = 0
    cjk = 0
    replacement = 0
    for ch in text:
        if not ch.isspace():
            non_ws += 1
        if "\u4e00" <= ch <= "\u9fff":
            cjk += 1
        if ch == "\ufffd":
            replacement += 1
    lines = text.count("\n") + 1
    paragraphs = sum(1 for ln in text.split("\n") if ln.strip())
    return {"chars": chars, "chars_no_ws": non_ws, "lines": lines, "paragraphs": paragraphs,
            "cjk": cjk, "replacement": replacement}


def inspect_text(text, uid=None, book_id=None, clinic_opts=None):
    """只读总成体检：编码诊断 → 不可见字符 → 净化试算 → 乱码修复预览 → TXT 排版诊所 → 文本统计。

    不修改原文、不写书库、不落盘；调用方传入的文本只在内存里加工并以预览片段返回。
    """
    if text is None:
        raise ValueError("请提供要体检的文本")
    if not isinstance(text, str):
        text = str(text)
    if not text.strip():
        raise ValueError("文本为空，请粘贴一段正文后再体检")
    raw_chars = len(text)
    truncated = raw_chars > MAX_INSPECT_CHARS
    work = text[:MAX_INSPECT_CHARS] if truncated else text
    warnings = []
    if truncated:
        warnings.append("输入共 %d 字符，仅体检前 %d 字符（未改动原文本）" % (raw_chars, MAX_INSPECT_CHARS))

    P = importlib.import_module("shuge_purify")

    # 1) 编码 / 乱码诊断
    try:
        encoding = _compact_encoding(P.diagnose_encoding(work) or {})
    except Exception as e:
        encoding = {"level": "warn", "kind": "error", "ratio": 0.0, "message": "编码诊断失败：%s" % _short_err(e),
                    "can_switch_encoding": True, "mojibake": {"count": 0, "types": [], "samples": []}}
        warnings.append("编码诊断未完成")

    # 2) 不可见字符
    try:
        inv = P.clean_invisible(work) or {}
        st = inv.get("stats") or {}
        removed = st.get("removed") if isinstance(st.get("removed"), dict) else {}
        kept = st.get("kept") if isinstance(st.get("kept"), dict) else {}
        invisible = {"changed": bool(inv.get("text") != work),
                     "removed": removed, "kept": kept,
                     "removed_total": _sum_counts(removed), "kept_total": _sum_counts(kept)}
    except Exception as e:
        invisible = {"changed": False, "removed": {}, "kept": {}, "removed_total": 0, "kept_total": 0,
                     "error": _short_err(e)}

    # 3) 净化试算（按当前用户规则，只读）
    try:
        ctx = P.build_ctx(uid, book_id)
        pr = P.purify_text(work, ctx) or {}
        hits = pr.get("hits") or []
        hits_total = sum(int(h.get("count") or 0) for h in hits if isinstance(h, dict))
        prev, prev_tr = _preview(pr.get("text") or "")
        purify = {"active": bool(ctx.get("active")), "paused": bool(ctx.get("paused")),
                  "rules": len(ctx.get("rules") or []), "rules_hash": ctx.get("hash"),
                  "changed": bool(pr.get("changed")), "hits_total": hits_total,
                  "hits": hits[:20], "warnings": [str(w) for w in (pr.get("warnings") or [])][:10],
                  "preview": prev, "preview_truncated": prev_tr}
    except Exception as e:
        purify = {"active": False, "paused": False, "rules": 0, "rules_hash": None, "changed": False,
                  "hits_total": 0, "hits": [], "warnings": [], "preview": "", "preview_truncated": False,
                  "error": _short_err(e)}
        warnings.append("净化试算未完成")

    # 4) 乱码修复预览（只给候选，不改正文）
    try:
        mo = P.repair_mojibake_preview(work) or {}
        mp, mp_tr = _preview(mo.get("after") if mo.get("changed") else "")
        mojibake = {"changed": bool(mo.get("changed")), "steps": (mo.get("steps") or [])[:5],
                    "warnings": [str(w) for w in (mo.get("warnings") or [])][:10],
                    "preview": mp, "preview_truncated": mp_tr}
    except Exception as e:
        mojibake = {"changed": False, "steps": [], "warnings": [], "preview": "", "preview_truncated": False,
                    "error": _short_err(e)}

    # 5) TXT 排版诊所（只读试算）
    try:
        it = importlib.import_module("shuge_iteration")
        cl = it.clinic_analyze_text(work, clinic_opts if isinstance(clinic_opts, dict) else None) or {}
        cst = cl.get("stats") or {}
        cp, cp_tr = _preview(cl.get("text") if cst.get("changed") else "")
        clinic = {"options": cl.get("options") or {}, "changes": cst.get("changes") or {},
                  "stats": cst, "changed": bool(cst.get("changed")),
                  "preview": cp, "preview_truncated": cp_tr}
    except Exception as e:
        clinic = {"options": {}, "changes": {}, "stats": {}, "changed": False,
                  "preview": "", "preview_truncated": False, "error": _short_err(e)}
        warnings.append("TXT 排版诊所试算未完成")

    # 6) 文本统计
    text_stats = _text_stats(work)

    return {
        "ok": True,
        "engine": {"name": ENGINE_NAME, "code": ENGINE_CODE, "version": ENGINE_VERSION},
        "input": {"chars": raw_chars, "inspected_chars": len(work), "truncated": truncated,
                  "book_id": str(book_id or "") or None},
        "encoding": encoding,
        "invisible": invisible,
        "purify": purify,
        "mojibake": mojibake,
        "clinic": clinic,
        "text": text_stats,
        "warnings": warnings,
    }


# ===========================================================================
# 书籍只读体检 / 可体检书单 / 总成报告
# ===========================================================================
def _require_core_for_books():
    core = CORE
    if core is None or not hasattr(core, "db") or not hasattr(core, "get_book"):
        raise BookInspectError("SH-SYSTEM-003", 503, "星流书阁服务尚未就绪，暂时读不到书库")
    return core


def _inspectable_ext_check(core, ext):
    """返回 (是否可体检, 是否 EPUB 容器)；只认文字类格式，漫画 / PDF 等不走总成体检。"""
    ext = str(ext or "").lower()
    try:
        fm = importlib.import_module("shuge_formats")
        if fm.is_epub_container(ext):
            return True, True
    except Exception:
        pass
    text_exts = set(getattr(core, "TEXT_READ_EXTS", set()) or set())
    return (ext in text_exts), False


def list_inspectable_books(uid=None, limit=2000):
    """只读书库目录：列出可用于总成体检的文字类书籍（跳过加密 / 残缺 / 不可提取正文的格式）。"""
    core = _require_core_for_books()
    limit = max(1, min(int(limit or 2000), 5000))
    try:
        conn = core.db()
        try:
            sql = (getattr(core, "BOOK_SELECT", "") or "") + \
                "WHERE COALESCE(b.missing,0)=0 AND b.kind='book' " \
                "ORDER BY COALESCE(NULLIF(TRIM(b.title),''), b.name) COLLATE NOCASE, b.id"
            rows = conn.execute(sql, (uid if uid is not None else 1,)).fetchall()
        finally:
            conn.close()
    except Exception:
        raise BookInspectError("SH-SYSTEM-001", 500, "读取书库目录失败，请稍后重试")
    total_books = 0
    items = []
    for r in rows:
        total_books += 1
        b = core.row_to_book(r) if hasattr(core, "row_to_book") else dict(r)
        ext = str(b.get("ext") or "").lower()
        ok_ext, _is_epub = _inspectable_ext_check(core, ext)
        if not ok_ext or b.get("broken") or b.get("drm"):
            continue
        items.append({
            "id": str(b.get("id") or ""),
            "title": str(b.get("title") or b.get("name") or "").strip()[:200],
            "author": str(b.get("author") or "").strip()[:120],
            "format": ext,
            "size": int(b.get("size") or 0),
        })
    total_inspectable = len(items)
    return {"ok": True, "books": items[:limit], "total_inspectable": total_inspectable,
            "total_books": total_books, "limit": limit, "truncated": total_inspectable > limit}


def inspect_book(book_id, uid=None, clinic_opts=None):
    """只读体检书库里的一本文字类书籍（TXT / EPUB / FB2 / DOCX 等）；不改原书、不写库、不写进度。"""
    bid = str(book_id or "").strip()[:64]
    if not bid:
        raise BookInspectError("SH-VALIDATION-005", 400, "请先选择一本要体检的书")
    core = _require_core_for_books()
    try:
        conn = core.db()
        try:
            b = core.get_book(conn, bid, uid if uid is not None else 1)
        finally:
            conn.close()
    except Exception:
        raise BookInspectError("SH-SYSTEM-001", 500, "读取书库失败，请稍后重试")
    if not b:
        raise BookInspectError("SH-BOOK-001", 404, "书库里找不到这本书，可能已被移走或删除")
    if b.get("broken"):
        raise BookInspectError("SH-BOOK-003", 400, "这本书的文件不完整或已损坏，无法做总成体检")
    try:
        if hasattr(core, "_book_drm") and core._book_drm(b):
            raise BookInspectError("SH-BOOK-004", 400, "这本书带有版权保护（加密），不能读取正文做体检")
    except BookInspectError:
        raise
    except Exception:
        pass
    ext = str(b.get("ext") or "").lower()
    ok_ext, is_epub = _inspectable_ext_check(core, ext)
    if not ok_ext:
        raise BookInspectError("SH-BOOK-002", 400, "该格式不支持总成体检，请改选文字类书籍或把文本粘贴到体检框")
    lib_dir = getattr(core, "LIB_DIR", "") or ""
    full = os.path.join(lib_dir, str(b.get("relpath") or ""))
    if not os.path.isfile(full):
        raise BookInspectError("SH-BOOK-001", 404, "这本书的文件不在书库目录里了，请重新整理书库")
    try:
        if is_epub:
            text = core.epub_to_text(full) or ""
        else:
            item = core.txt_get(bid, full) or {}
            text = item.get("text") or ""
    except Exception:
        raise BookInspectError("SH-BOOK-003", 400, "这本书提取不出可读正文（文件可能已损坏或是纯图片）")
    if not str(text).strip():
        raise BookInspectError("SH-BOOK-003", 400, "这本书提取不出可读正文（可能是纯图片或空文件）")
    res = inspect_text(text, uid=uid, book_id=bid, clinic_opts=clinic_opts)
    res["input"]["book"] = {
        "id": bid,
        "title": str(b.get("title") or b.get("name") or "").strip()[:200],
        "author": str(b.get("author") or "").strip()[:120],
        "format": ext,
        "source_chars": len(text),
    }
    return res


def _md_cell(s):
    return str(s or "").replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def build_report(uid=None, fmt="md"):
    """生成只读总成报告（Markdown 或 JSON 文本）：总览 + 能力明细 + 自检。

    内容全部来自当场实测的 overview / selfcheck，不编造任何数字；不落盘、不联网。
    """
    fmt = str(fmt or "md").strip().lower()
    if fmt == "markdown":
        fmt = "md"
    if fmt not in ("md", "json"):
        raise ValueError("导出格式只支持 Markdown（md）或 JSON（json）")
    ov = overview(uid)
    sc = selfcheck(uid)
    ts = int(time.time())
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(ts))
    stem = "stella-report-" + stamp
    if fmt == "json":
        obj = {"ok": True, "engine": ov.get("engine"), "generated_at": ts, "overview": ov, "selfcheck": sc}
        content = json.dumps(obj, ensure_ascii=False, indent=2)
        mime = "application/json; charset=utf-8"
        filename = stem + ".json"
    else:
        info = ov.get("engine") or {}
        sm = ov.get("summary") or {}
        ss = sc.get("summary") or {}
        lvl_text = {"ok": "通过", "warn": "留意", "fail": "异常", "skip": "跳过"}
        lines = []
        lines.append("# 星流书阁 · 星流引擎 STELLA 总成报告")
        lines.append("")
        lines.append("- 引擎：%s · %s v%s" % (info.get("name") or ENGINE_NAME, info.get("code") or ENGINE_CODE,
                                             info.get("version") or ENGINE_VERSION))
        lines.append("- 星流书阁版本：%s" % (info.get("app_version") or "（未加载服务端上下文）"))
        lines.append("- 生成时间：%s（本机时间）" % time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)))
        lines.append("- 总成标签：%s" % (info.get("tagline") or ""))
        lines.append("- 引擎边界：%s" % (info.get("boundary") or ""))
        lines.append("")
        lines.append("## 一、能力总览")
        lines.append("")
        lines.append("%d 项能力 · %d 个舱：就绪 %d · 部分可用 %d · 不可用 %d" % (
            int(sm.get("capabilities") or 0), int(sm.get("layers") or 0),
            int(sm.get("ready") or 0), int(sm.get("degraded") or 0), int(sm.get("unavailable") or 0)))
        lines.append("")
        lines.append("| 舱 | 徽标 | 项数 | 就绪 | 部分可用 | 不可用 |")
        lines.append("|---|---|---:|---:|---:|---:|")
        for ly in (ov.get("layers") or []):
            cnt = ly.get("counts") or {}
            lines.append("| %s %s | %s | %d | %d | %d | %d |" % (
                _md_cell(ly.get("name")), _md_cell(ly.get("name_en")), _md_cell(ly.get("badge")),
                len(ly.get("capabilities") or []), int(cnt.get("ready") or 0),
                int(cnt.get("degraded") or 0), int(cnt.get("unavailable") or 0)))
        lines.append("")
        lines.append("## 二、能力明细")
        for ly in (ov.get("layers") or []):
            lines.append("")
            lines.append("### %s %s（%s）" % (ly.get("name") or "", ly.get("name_en") or "", ly.get("badge") or ""))
            lines.append("")
            lines.append("> %s" % str(ly.get("summary") or "").strip())
            lines.append("")
            lines.append("| 能力 | 状态 | 实测明细 | 入口 |")
            lines.append("|---|---|---|---|")
            for cap in (ly.get("capabilities") or []):
                lines.append("| %s %s | %s | %s | %s |" % (
                    _md_cell(cap.get("name")), _md_cell(cap.get("name_en")), _md_cell(cap.get("state_text")),
                    _md_cell(cap.get("detail")), _md_cell(cap.get("entry"))))
        lines.append("")
        lines.append("## 三、引擎自检")
        lines.append("")
        lines.append("结论：%s（通过 %d · 留意 %d · 异常 %d · 跳过 %d）" % (
            ss.get("verdict_text") or "", int(ss.get("ok") or 0), int(ss.get("warn") or 0),
            int(ss.get("fail") or 0), int(ss.get("skip") or 0)))
        lines.append("")
        lines.append("| 检查项 | 结果 | 明细 |")
        lines.append("|---|---|---|")
        for ck in (sc.get("checks") or []):
            lines.append("| %s | %s | %s |" % (
                _md_cell(ck.get("name")), lvl_text.get(ck.get("level"), str(ck.get("level") or "")),
                _md_cell(ck.get("detail"))))
        lines.append("")
        lines.append("---")
        lines.append("")
        lines.append("本报告由星流引擎 STELLA 在本机只读生成，完全离线，不含任何外发数据。")
        content = "\n".join(lines) + "\n"
        mime = "text/markdown; charset=utf-8"
        filename = stem + ".md"
    raw = content.encode("utf-8")
    return {"ok": True, "format": fmt, "generated_at": ts, "filename": filename, "mime": mime,
            "bytes": len(raw), "summary": dict(ov.get("summary") or {}),
            "selfcheck": dict(sc.get("summary") or {}), "content": content}


# ===========================================================================
# HTTP 入口（EXTAPI 分发）
# ===========================================================================
def _api_inspect(handler, body):
    raw = body.get("text") if isinstance(body, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        return handler.send_json({"code": "SH-STELLA-001", "error": "请粘贴要体检的文本（不能为空）"}, 400)
    if len(raw) > MAX_INSPECT_RAW:
        return handler.send_json({
            "code": "SH-STELLA-002",
            "error": "文本太长：单次最多接收 %d 字符（约 %d 万），当前 %d 字符，请分段粘贴"
                     % (MAX_INSPECT_RAW, MAX_INSPECT_RAW // 10000, len(raw)),
        }, 413)
    bid = str(body.get("book_id") or "").strip()[:32] or None
    uid = getattr(handler, "uid", None)
    opts = body.get("clinic_opts") if isinstance(body.get("clinic_opts"), dict) else None
    try:
        res = inspect_text(raw, uid=uid, book_id=bid, clinic_opts=opts)
    except ValueError as e:
        return handler.send_json({"code": "SH-STELLA-001", "error": str(e)}, 400)
    except Exception as e:
        try:
            if CORE is not None:
                CORE.log("stella inspect failed: %s" % _short_err(e))
        except Exception:
            pass
        return handler.send_json({"code": "SH-SYSTEM-001", "error": "星流引擎体检失败，已经记录下来"}, 500)
    return handler.send_json(res)


def _qs_get(qs, key, default=""):
    if not isinstance(qs, dict):
        return default
    v = qs.get(key)
    if isinstance(v, (list, tuple)):
        v = v[0] if v else default
    if v is None:
        return default
    return str(v)


def _log_err(msg):
    try:
        if CORE is not None and hasattr(CORE, "log"):
            CORE.log(msg)
    except Exception:
        pass


def _send_book_error(handler, e):
    # 带上自定义 message（人话短句）时 send_json 会保留它，同时沿用统一错误目录里的 code 与 HTTP 状态。
    return handler.send_json({"code": e.code, "error": e.message, "message": e.message}, e.status)


def _api_inspect_book(handler, body):
    bid = str((body or {}).get("book_id") or "").strip()[:64]
    uid = getattr(handler, "uid", None)
    try:
        res = inspect_book(bid, uid=uid)
    except BookInspectError as e:
        _send_book_error(handler, e)
        return
    except Exception as e:
        _log_err("stella inspect_book failed: %s" % _short_err(e))
        handler.send_json({"code": "SH-SYSTEM-001", "error": "星流引擎书籍体检失败，已经记录下来"}, 500)
        return
    handler.send_json(res)


def _api_books(handler):
    uid = getattr(handler, "uid", None)
    try:
        res = list_inspectable_books(uid)
    except BookInspectError as e:
        _send_book_error(handler, e)
        return
    except Exception as e:
        _log_err("stella books failed: %s" % _short_err(e))
        handler.send_json({"code": "SH-SYSTEM-001", "error": "读取可体检书单失败，已经记录下来"}, 500)
        return
    handler.send_json(res)


def _api_report(handler, qs):
    fmt = _qs_get(qs, "format", "md") or "md"
    try:
        rep = build_report(getattr(handler, "uid", None), fmt)
    except ValueError:
        handler.send_json({"code": "SH-STELLA-003", "error": "unsupported report format"}, 400)
        return
    except Exception as e:
        _log_err("stella report failed: %s" % _short_err(e))
        handler.send_json({"code": "SH-SYSTEM-001", "error": "生成引擎报告失败，已经记录下来"}, 500)
        return
    handler.send_json(rep)


def handle(handler, method, path, qs, body):
    # 约定：已发送响应必须返回 True，否则 EXTAPI 会继续落到主程序兜底路由，
    # 在同一条 keep-alive 连接上二次写响应导致浏览器 fetch 报 ERR_CONNECTION_RESET。
    uid = getattr(handler, "uid", None)
    if path == "/api/engine":
        if method != "GET":
            return False
        try:
            ov = overview(uid, q=_qs_get(qs, "q"), layer=_qs_get(qs, "layer"), state=_qs_get(qs, "state"))
        except ValueError as e:
            handler.send_json({"code": "SH-STELLA-004", "error": str(e)}, 400)
            return True
        handler.send_json(ov)
        return True
    if path == "/api/engine/selfcheck":
        if method != "GET":
            return False
        handler.send_json(selfcheck(uid))
        return True
    if path == "/api/engine/inspect":
        if method != "POST":
            return False
        _api_inspect(handler, body if isinstance(body, dict) else {})
        return True
    if path == "/api/engine/inspect_book":
        if method != "POST":
            return False
        _api_inspect_book(handler, body if isinstance(body, dict) else {})
        return True
    if path == "/api/engine/books":
        if method != "GET":
            return False
        _api_books(handler)
        return True
    if path == "/api/engine/report":
        if method != "GET":
            return False
        _api_report(handler, qs)
        return True
    return False
