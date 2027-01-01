# 更新日志（CHANGELOG）

## 未发布（main）· EPUB 渲染层模块化 + 安全 SVG/MathML + 零第三方依赖

- **星流引擎 · STELLA v1.3.0（自由流：工作现场延续 / 全局快捷键 / 选书如鱼得水 / 下一步参考）**：在 v1.2.0 基础上专攻「顺手、不卡手」（仍只读、纯标准库、完全离线、不编造指标）：① **工作现场延续**（`web/toolbox.js`）：检索词、舱 / 状态筛选、书单筛选、选中书、粘贴草稿与体检结果、本次已体检的 20 本书缓存、导出记录与自检结果在当前标签页保留——关闭重开、从其他面板切回、刷新页面都能接着干；现场只写入 `sessionStorage` 的 `shuge_stella_ws_v1:<owner>`（本机 local 或分享模式用户隔离，关标签即清，零外发，超 2 万字符草稿只留内存；超 900KB 先舍弃缓存保住草稿与筛选），刷新后由 `maybeRestoreStella()` 等 `window.__SHUGE_READY__` 且应用就绪后自动回到 STELLA，收起过（Esc / ✕ / 切走）则不再自动弹出；② **快捷键**：`web/app.js` 全局 `Ctrl+Shift+E` / `⌘⇧E` 打开或收起 STELLA（在别的工具箱面板或书籍详情里按一下直接切回），`Ctrl+K` 快速操作新增「星流引擎 STELLA：打开总成与体检面板」与「星流引擎：体检当前正在读的书」（阅读中只读体检当前书），帮助面板同步；面板内 `/` 聚焦能力检索框、`Ctrl+Enter` / `⌘↩` 体检粘贴文本、`Esc` 关闭；刷新状态保留滚动位置与当前焦点，舱 / 状态 chip 用键盘切换后焦点留在原按钮；③ **选书如鱼得水**：书单筛选框（书名 / 作者 / 格式，空格多词，回车体检第一本匹配）；选中书即自动只读体检（不再多点一次「体检这本书」）；`‹ 上一本 / 下一本 ›` 按当前书单或筛选结果首尾循环并自动体检，筛选到单本时如实 toast；最多 20 本结果会话级缓存，下拉与选项标「已体检」，切回已体检书直接回看、不再请求后端，元信息显示「本次已体检 N 本」；④ **下一步参考**：书籍与粘贴文本的体检结果末尾直接给下一步——不可见字符 / 净化命中 / 乱码候选 / 编码需留意 →「去净化与防乱码 →」；TXT 排版可优化 →「打开这本书 →」「去书籍详情用排版诊所 →」（仅 TXT 且非访客；其余给「查看书籍详情」）；没问题显示「没有发现需要处理的问题」，粘贴文本不混入书籍按钮，所有动作只通往已核实真实入口；⑤ **重置面板两步确认**：首次点击只变文案并说明「不影响书库」，4 秒内再点一次才清空现场与本地会话快照；⑥ `closeModal` / `openDetail` / `modalCard` 通知工具箱维护现场开关（`onModalClose` / `onOtherModal`）；`ENGINE_VERSION` 升到 `1.3.0`、`ENGINE_BOUNDARY` 加入「工作现场延续」、模块文档补第 8 条定位；`web/sw.js` 缓存名升到 `shell-30`。
- **回归（v1.3）**：新增 `scripts/regression_v64_stella_flow.py` 61 项（版本 / 边界 / 报告与 CLI 1.3.0 / 静态接线 / 隔离实例 HTTP / Playwright 3 本文字样书 + 1 PDF：`Ctrl+Shift+E` 开合与聚焦检索框、书单筛选回车即检、选中即体检、干净书正向结论、问题书下一步直达真实书籍详情排版诊所与净化面板、切回已体检书 0 新增请求、上一本下一本循环、筛选单本提示、`Ctrl+K` 入口、`/` 检索、`Ctrl+Enter` 体检、Esc 重开现场保留、重置两步确认、刷新自动恢复现场与收起后不再弹窗，全程无外联无 JS 报错）；同步更新 `regression_v61_stella_engine.py`（1.3.0 / 15 项 / shell-30，仍 107 项）、`regression_v62_stella_evolution.py`（1.3.0 / 15 项 / shell-30，86 项）、`regression_v63_stella_actions.py`（1.3.0 / 15 项 / shell-30，47 项）与 `regression_v32.py`（shell-30）。
- **星流引擎 · STELLA v1.2.0（能力直达 / 书籍详情快捷体检 / JSON 导出 / 自检 15 项）**：在 v1.1.0 基础上继续进化（仍只读、纯标准库、完全离线、不编造指标）：① `selfcheck()` 新增第 15 项 `catalog`「能力清单完整性」（位于 `errors` 与 `static` 之间）：用 `_catalog_issues()` 校验 6 舱 30 项声明本身——舱 / 能力 id 无重复、所属舱合法、探测函数全部登记（30/30）、关键字段齐全，通过时明细为「6 舱 30 项能力声明完整（id 无重复，探测覆盖 30/30）」，清单有缺口时如实 `fail`；② 前端能力直达：`web/toolbox.js` 新增 `STELLA_GOTO` 映射，只登记已核实落点的 10 项能力 → 13 个「直达 · … →」按钮（净化、本地疫苗、书库体检 / 批量修复 / 任务中心 / 导入配置、书摘导出、撤销中心 / 备份校验与恢复 / 版本族、访客账号、投递箱、局域网多设备），点击由 `stellaGotoCap` 切换到对应工具箱面板，未接入的能力不画假按钮；③ 书籍详情快捷体检：`web/app.js` 文字类（TXT / EPUB / FB2 / DOCX…）且未损坏未残缺的书籍详情增加只读「STELLA 体检」按钮（访客可用，PDF / 漫画不出现），经 `window.ShugeToolbox.openStellaForBook` 打开 STELLA 面板、自动选中并只读体检该书，结果先显示书名 / 作者 / 格式 / 原文长度；`stellaBookJump` 保证即便该书不在可体检书单里也能如实展示或返回中文原因；④ 面板新增「导出 JSON」按钮，与 Markdown 导出并列（`data-fmt="json"`，`stellaReport(fmt)` 按格式请求 `/api/engine/report?format=…`），面板提示与 toast 显示 `.json` / 字节数 / 格式 json；刷新后选中书、书籍体检结果与导出记录继续保留；⑤ 版本标识 `ENGINE_VERSION` 升到 `1.2.0`、`ENGINE_BOUNDARY` 加入「能力直达」；`web/sw.js` 缓存名升到 `shell-29`。
- **回归（v1.2）**：新增 `scripts/regression_v63_stella_actions.py` 47 项（`catalog` 自检 / 破坏清单能报错并可恢复 / 报告与 CLI 15 项 / 静态接线 / 隔离实例 HTTP：`/api/engine`、`selfcheck`、`report` md+json、`/api/health`、可体检书单排除 PDF / Playwright UI：恰好 10 项 13 个直达按钮且映射一致、逐个点开 10 类目标面板、导出 JSON、书籍详情「STELLA 体检」自动只读体检、刷新保留、PDF 详情无该按钮，全程无外联无 JS 报错）；同步更新 `regression_v61_stella_engine.py`（1.2.0 / 15 项 / shell-29，仍 107 项）、`regression_v62_stella_evolution.py`（1.2.0 / 15 项 / shell-29，86 项）与 `regression_v32.py`（shell-29）。
- **星流引擎 · STELLA v1.1.0（目录检索 / 书籍一键体检 / 总成报告 / 自检扩到 14 项）**：在 v1.0.0 总成层上继续进化（仍只读、纯标准库、完全离线、不编造指标）：① `filter_overview(ov, q, layer, state)` 纯函数 + `overview(uid, q, layer, state)`：按关键词（空格分隔多词 AND、英文不区分大小写，检索名称/英文名/模块/说明/入口/明细）、舱（ingest/clean/index/curate/guard/lan）、状态（ready/degraded/unavailable）即时筛选，`summary` 全局计数不被筛选污染，另给 `matched` / `matched_counts` / `filter`；`GET /api/engine?q=&layer=&state=` 支持同一套筛选，非法舱/状态 400 `SH-STELLA-004`；② `selfcheck()` 由 12 项扩到 14 项：新增 `manual`（解析 `web/help-data.js` 的 `SHUGE_HELP`，节数 ≥ 40 且展示实测节数/来源数）与 `sw`（读取 `web/sw.js` 的 `CACHE` 版本，离线外壳就绪），顺序为 …static → manual → sw → no_outbound；③ 书籍只读体检 `inspect_book(book_id)` + `GET /api/engine/books` 可体检书单（最多 2000 本，只列文字类可提取正文且未加密未残缺的书籍）：TXT/文本文档走 `txt_get`、EPUB 容器走 `epub_to_text`，复用同一条只读体检管线并附 `input.book`（书名/作者/格式/原文长度），不改原书、不写 DB、不写进度；缺参 `SH-VALIDATION-005`、找不到 `SH-BOOK-001`、残缺/无正文 `SH-BOOK-003`、DRM `SH-BOOK-004`、不支持格式 `SH-BOOK-002`（沿用统一错误目录）；④ 总成报告 `build_report(uid, fmt)`：Markdown（抬头/一、能力总览/二、能力明细/三、引擎自检/页脚，表格转义）或 JSON，`GET /api/engine/report?format=md|json`（默认 md，非法格式 400 `SH-STELLA-003`）返回 `{format, filename, mime, bytes, summary, selfcheck, content}`，文件名 `stella-report-YYYYMMDD-HHMMSS.md|json`；⑤ CLI `scripts/stella.py`：`list`/`check` 支持 `--layer/--state/--q` 筛选（非法值退出码 2），新增 `report [--format md|json] [--out 文件] [--json]`；⑥ 前端 STELLA 面板（`web/toolbox.js`）：顶部检索框 + 7 个舱筛选 chips + 4 个状态筛选 chips + 实时「匹配 N / 30」+ 空态与「清除筛选」，输入时不重绘输入框；新增「导出总成报告（Markdown）」（Blob 下载并显示上次导出文件名/字节数）、「书籍一键体检」（下拉选可体检书籍 → 只读体检并渲染）、结果抬头显示书名/格式/原文长度；刷新状态保留检索词/筛选结果/选中书/书籍体检结果/导出记录；`web/sw.js` 缓存名升至 `shell-28`。
- **回归**：新增 `scripts/regression_v62_stella_evolution.py` 85 项（目录筛选纯函数与合成样例/14 项自检/`inspect_book` 与业务错误码 DummyCore/Markdown·JSON 报告/CLI `list --layer/--q`·`check` 筛选·`report --out`/隔离实例 HTTP 筛选·报告·书籍体检只读（原书 sha256 与进度不变）·keep-alive 同连接·错误目录 4 码/Playwright UI：舱筛选→关键词叠加不丢焦点→状态空态→清除筛选→书籍体检→导出报告→刷新后全部保留）；同步更新 `regression_v61_stella_engine.py`（版本 1.1.0、14 项自检、shell-28）与 `regression_v32.py`（shell-28）。
- **星流引擎 · STELLA 总成层（v1.0.0）**：新增纯标准库 `shuge_stella.py` 与命令行 `scripts/stella.py`，把散落在各 `shuge_*` 模块的特色能力总成到一层（只读、不重复实现、不编造指标）：① 声明式清单 `LAYERS` 六大舱（解析/净化/检索/整理/守护/联通）+ `CAPABILITIES` 30 项（id/名称/中英文/所属舱/模块/静态文件/摘要/入口/探测函数，单一来源）；② 运行时探测 `overview()`：逐项调 `_PROBES` 返回 `ready/degraded/unavailable` + 实测 `facts`（原生格式数、漫画扩展、净化开关与规则集指纹、引擎/7-Zip 是否就位、FTS5 等），探测异常如实降级；③ 只读自检 `selfcheck()`：12 项（runtime/sqlite/modules/engines/archive/data_dir/library/safety/purify/errors/static/no_outbound）给出 ok/warn/fail/skip 与 verdict，数据目录/书库未建时如实 skip/warn，不报假健康；④ 只读体检 `inspect_text()`：编码诊断 → 不可见字符统计 → 净化试算 → 乱码修复预览 → TXT 排版诊所 → 文本统计，只返回计数与 480 字符预览（超过 120,000 字符截断并 warning，超过 1,000,000 字符 413），不改原文、不写库、不动配置；⑤ 统一入口：`GET /api/engine`、`GET /api/engine/selfcheck`、`POST /api/engine/inspect`（错误码 `SH-STELLA-001` 400 / `SH-STELLA-002` 413 由 `core_init` 动态登记进统一错误目录），`/api/health` 增 `engine` 字段（纯静态标识，不泄路径与运行数据），`shuge_extapi.MODULES` 与 `package_release.REQUIRED_FILES` 已挂接；⑥ 前端：设置中心 → 书阁工具箱最前新增「星流引擎 · STELLA」面板（`web/toolbox.js`），展示 6 舱 30 项能力卡与状态徽标、真实探测明细、「运行引擎自检」12 项结果、总成体检输入/结果/预览，刷新状态保留草稿与结果、「清空结果」、空文本提示；`web/app.js` 设置页脚注提及 STELLA；`web/sw.js` 缓存名升至 `shell-27`。修复 `handle()` 已发响应须返回 True，避免 keep-alive 连接被兜底路由二次写响应导致浏览器 `ERR_CONNECTION_RESET`。
- **回归（v1.0.0）**：新增 `scripts/regression_v61_stella_engine.py`（初版 107 项；v1.1 已同步为版本 1.1.0 / 14 项自检 / shell-28）；`regression_v32.py` SW 断言同步为 `shell-27`（v1.1 再升 `shell-28`）。
- **渲染层独立模块**：新增纯标准库 `shuge_epub_render.py`，集中管理资源拦截、原书 CSS 还原（作用域、`@import`、`url()` 本地化、危险声明过滤）与章节 HTML 净化；`server.py` 仅保留兼容别名导入，便于单测与后续维护。
- **复杂 EPUB 排版**：章节支持安全内联 SVG（`svg/g/path/rect/text/linearGradient/image/use#id/...`，保留 `viewBox`、渐变、原书 class/CSS 命中与本地图片资源改写）与 MathML（`math/mrow/mi/mo/mfrac/...`，Chromium 原生排版）；`script/foreignObject/animate/set/use 外链/外域 href/javascript:` 等危险内容一并清除。
- **真正零第三方运行依赖**：`shuge_maint._placeholder_cover` 改为标准库 zlib/struct 生成 600×800 占位 PNG（不再可选 import Pillow）；`shuge_purify.detect_encoding_candidates` 改为纯标准库启发式评分（不再可选 import charset_normalizer），并增强日/韩编码候选排序。
- **工程守卫**：新增 `scripts/audit_dependencies.py`（运行时 import 白名单 + 前端入口外域资源检查），接入 Windows/Linux 两条 CI；`scripts/package_release.py` 必含清单补充 `shuge_epub_render.py` / `shuge_iteration.py`。
- **CI 稳定性**：Service Worker 只缓存成功响应并在回退时忽略 query；前端 GET 单次 6s 超时并对本机连接瞬时抖动重试（避免坏连接让首屏 fetch 永久挂起），可安全重放的幂等写入（整份独立排版 POST/DELETE）同样重试，普通写操作不重放；首屏启动与书架加载失败会自动重拉一次；v32/v56/v57/v58 测试屏蔽 SW 并等待首扫/初始化就绪（v32/v56 重载偶发中断会再刷新一次确认，v58 打开阅读器超时放宽到 30s；v56 新手教程启动自动弹出等待放宽并在再次启动时先等 XL 就绪）；v34 屏蔽 SW 并轮询等待独立排版落库；v57 回收站调用校验结果并在失败时重试。
- **阅读性能与排版兼容**：`EpubBook` 增加按文件签名（路径/mtime/ctime/大小）自动失效的 OPF 元数据缓存，以及章节 HTML/CSS 进程内有界热缓存（纯标准库 `TextLRU`，翻章/回看无需重复清洗与作用域化，不落盘）；CSS 作用域支持 `html body p` / `html > body > p` / `:root` 根链折叠并保留组合符；补充 `kbd/samp/var/dfn/address/bdo/menu/dir` 等语义标签与表格 `scope/border/cellpadding/cellspacing`、有序列表 `type`、列表项 `value` 属性保留。
- **EPUB 真实生态兼容补齐**：识别并还原规范定义的 IDPF（前 1040 字节 / SHA-1 书标识）与 Adobe（前 1024 字节 / UUID）字体混淆，不再误判为 DRM；其它 `encryption.xml` 内容加密算法、`EncryptedKey` 与未知结构仍抛出 `DRMError` 拒绝。章节 HTML 统一包进 `.shuge-epub-body` 容器，保留原书 html/body 的 class/id/lang/dir/style（Calibre 的 `.calibre`、電書協的 `vrtl/hltr`、`:lang()` 与 body 级排版规则真正生效），根选择器作用域折叠到该容器；`-epub-writing-mode`、`-epub-text-emphasis*`、`-epub-text-orientation`、`-epub-text-combine`、`-epub-line-break`、`-epub-word-break`、`-epub-hyphens`、`-epub-text-align-last`、`-epub-ruby-position` 等旧前缀声明映射为标准 CSS。`linear="no"` 的非线性 spine 辅助页不再丢弃：保留在 `aux_paths`，`resolve-link` 返回 `kind:"aux"`，新增只读 `/api/book/<id>/aux?p=...` 供阅读器浮层打开注释/附页；`/toc` 返回 `page_progression`、`layout`、`orientation`、`spread`、`writing_mode` 元数据，为竖排/RTL/固定版式后续适配做准备（本轮暂未改变分页/滚动模型）。
- **冷门格式第 6 波（原生解析）**：新增 Sony BBeB 源格式 `.lrs`、Kobo `.kepub` 容器扩展，以及 Kindle 同族别名 `.azw8`/`.kf8`/`.mobi8`（复用 MOBI 解析与 `ebook-rs` 兜底）。原先依赖随包引擎的 **PML/PMLZ/FBZ/TXTZ/HTMLZ/OEB** 改为纯标准库原生解析：PML 正确按 PML 规范处理 `\Uxxxx` Unicode、`\aNNN` Windows-1252 码位、`\x`/`\Xn` 章节、`\w` 分隔、`\q` 链接、`\Fn` 脚注、`\Sd` 侧栏、`\v` 隐藏注释，并把文末 `<footnote>/<sidebar>` 定义块提取为「注释」而非混入原始 XML；PMLZ/FBZ/TXTZ/HTMLZ/OEB 支持 ZIP 及各自可用的 GZIP/BZ2/ZLIB 变体，ZIP 条目读取统一加上解压大小上限与中文错误；OEB 按 OPF spine 顺序（含 URL 编码 href）提取并读取书名/作者，无 OPF 时跳过 nav 按自然顺序回退；`html_to_text` 异常路径固定返回元组。原生失败时若随包引擎在场仍回退兜底。`server.py` 的 `magic_check` 与解析器能力对齐（TXTZ/FBZ/PMLZ 的压缩变体与伪造样本拒绝）。同步更新前端文案、离线帮助数据与用户文档。
- **冷门格式第 7 波（Calibre CBC 漫画合集）**：新增 `.cbc` 原生支持。外层按 ZIP 读取，识别内嵌 CBZ/CBR/CBT/CB7/CBA 与 UTF-8 `comics.txt`（每行 `文件名:章节标题`，按清单顺序展开多卷）；目录/页面标签生成「标题 · 第 N 页」，单卷仅「第 N 页」；嵌套 CBZ/CBT 纯标准库逐页读取，嵌套 CBR/CB7（及 CBA）由随包 7-Zip 引擎解压到 `data/comic_cache/cbc_<key>/.nested_*`，不执行包内任何内容。容错与安全：缺 `comics.txt` 按嵌套漫画自然排序回退并 warning；不存在/越界/非漫画/加密 CBZ/损坏嵌套卷跳过并在 toc `warnings` 如实列出；清单全部失效时回退扫描全部嵌套漫画；外层条目数/单文件/总量/路径穿越/符号链接限制；缓存 manifest 校验复用并保护在用缓存目录不被清理；伪造字节魔数拦截；`COMIC_EXTS`、归档内单本识别、上传/投递箱/合并/OPDS MIME/桌面壳文件关联与选择框、前端格式分组/筛选/上传 accept 同步登记 `.cbc`。
- **回归**：新增 `scripts/regression_v60_cbc_comics.py` 33 项（多卷顺序与标签、真实 CBZ/CBT/CB7 嵌套、单卷/缺清单/坏条目/路径穿越/加密条目/全失效回退/无图页/非 ZIP/越界页、缓存复用、magic_check/OPDS MIME，以及隔离临时实例 HTTP 上传→toc→逐页→封面→分享页 toc/内容→伪造 CBC 400）；`regression_v59_cold_formats.py` 54 项、`regression_v33.py` 77 项、`regression_v58_epub_css.py` 39 项、`regression_v56_enhance.py` 11 项、依赖审计 3/0。
- **回归**：新增 `scripts/regression_v59_cold_formats.py` 54 项（PML 规范细节、压缩变体、损坏容器、ZIP 条目上限、magic_check 一致性，以及隔离实例上的 HTTP 上传→阅读→转 EPUB 端到端）；`regression_v58_epub_css.py` 39 项、`regression_v33.py` 77 项、依赖审计 3/0。

## V2.5.20270101.29（2027-01-01）· 新手教程 + Phase 1B–4 全量迭代 + 深度排障

> 版本号 `V2.5.20270101.29`（桌面壳 `2.5.0.29`、SW 缓存 `shuge-v29-20270101-shell-25`）；数据结构 SCHEMA v7（新增 `book_review`、`author_alias` 表，旧库自动迁移）；完全离线、零外联、不改原书、所有整理可撤销的口径不变。

### 新增
- **可选新手教程（`web/enhance.js`）**：5 步交互式引导——欢迎 / 放书 / 整理与找书 / 阅读器 / 护读与效率；进度圆点、上一步 / 下一步 / 跳过 / 完成，Esc 关闭、方向键翻页；入口在「护读」、阅读器设置与 Ctrl+K；「启动时自动显示」默认关闭，仅自动弹一次；偏好 `shuge_xl.tutorialOnStart` / `shuge_xl_tutorial_seen`。
- **Phase 1B 视觉收口**：书架筛选折叠（常用格式胶囊 + 更多筛选）、卡片去外框、继续阅读横向主卡与实心继续按钮、空态下一步按钮（上传/扫描/清空筛选/去书架）、章节标题细双线与星点、浮层统一圆角阴影、字阶与间距令牌、`:focus-visible` 焦点与点击目标。
- **Phase 2 阅读增强收尾**：7 个面板「这里怎么用」帮助锚点（书架/阅读器/TXT 整理/净化/作者舱/备份/护读）；返回栈支持脚注浮层与 PDF 页码，阅读器顶栏新增返回上一阅读位置按钮；沉浸全屏 1600×900 / 1920×1080 压测与截图；伴读小窗 Document PiP 只读镜像 POC 后于 .29 修订中移除（打开书不再额外弹出小窗）。
- **Phase 3 书库低成本项**：
  - 书库对账报告（扫描自动重连旧→新记录、歧义候选、失踪书与相似候选）；手动重连「我在别处找到了…」保留原 ID/进度/书签/批注，移除记录；均记任务可撤销；
  - 空间账本只读统计（书库可见书、内部目录、封面、全文索引、三类备份、日志、漫画缓存、规则、缓存等）；「空回收站（可撤销）」移到 `data/trash_hold` 暂存并支持一键恢复，不永久删除；
  - 读后记与评分（`book_review`，0–5 星 + 5000 字；按用户隔离；详情弹层编辑；列表按评分排序；随完整备份保存、随随身包导出）。
- **Phase 4 书库重项**：
  - TXT 排版诊所（粘连标题拆行、重复页眉页脚、空行堆积、可选硬换行合段与广告行；原文/修复预览；另存 `_已转换/*.整理版.txt` 新书，原书 sha256 不变，可撤销）；
  - 作者首字分桶（作者舱可选项 `作者/<首字>/<作者>/`；A–Z / 0-9 / 中文首字 / #）；
  - 作者别名合并（`author_alias`，只归一展示/作者视图/筛选/搜索，别名仍可搜，不改 `books.author` 与目录，可撤销）；
  - 选书随身包（manifest v1 + books + covers；导出进度/书签/批注/标签/读后记，可导出试读包；导入校验 zip-slip/符号链接/炸弹/超大/条目数；同 fp 取较新合并、批注书签去重、标签并集、新书新 ID；可撤销）。
- **后端模块**：`shuge_iteration.py`（纯标准库，挂入 EXTAPI 分发；`/api/iteration/*`、`/api/book/<id>/clinic*`）；`shuge_authors.py` 支持 `bucket` 预览参数；`server.py` 书籍/搜索/分面/详情接入评分与作者别名归一。
- **工程/资产**：`scripts/regression_v57_iteration.py`；`scripts/make_sample_library.py` 公版合成示例库；`scripts/bench_2000.py` 2000 本基准；`scripts/capture_screenshots.py` 与 `scripts/check_contrast.py`；`docs/真实用户验证-5秒.md`、`docs/WebView2壳评估spike.md`、`docs/独立决策-私密分舱与封面工坊.md`；CI 补 v26–v31、v57 与 Windows Playwright 浏览器回归。

### 变更 / 修复
- 版本串统一 `.29`：`server.py`、`web/index.html` / `inbox.html` / `remote.html` `?v=`、`web/enhance.js`、`sw.js`（`shuge-v29-20270101-shell-25`）、`desktop/ShugeShell.cs`（`2.5.0.29`）；`regression_v32.py` / `regression_v56_enhance.py` 断言同步。
- 深度排障：`boss_state` 严格校验 `hidden` 为布尔（畸形负载 400 不污染状态）；说明书数据坏条目回退内置指南；`regression_v56_enhance.py` 扩展到 52 项并新增畸形负载断言。
- `scripts/regression_v56_enhance.py` 新增新手教程用例；全量回归含 v33 72/0、v38 137/0、v49 77/0、v56 52/0、v57 及零外联审计。

## V2.5.20270101.28（2027-01-01）· 月夜护读增强收口 + 开源门面/AGPL

> 版本号 `V2.5.20270101.28`（桌面壳 `2.5.0.28`、SW 缓存 `shell-24`）；数据结构不变；完全离线、零外联、不改原书的口径不变。

### 新增
- **瞬隐护读套件（`web/enhance.js` + `desktop/ShugeShell.cs` + `server.py`）**：
  - 一键毛玻璃 `Ctrl+Alt+B`（再按或 Esc 还原）；失焦自动遮罩（**默认改为关闭**，可在护读设置打开，延迟 1–15 秒可调、小窗口默认不启用）；老板键 `Ctrl+Alt+H`（桌面壳全局热键；隐藏/恢复时 POST `/api/client/boss_state`，页面轮询 `/api/health.boss_hidden` 自动暂停/恢复朗读）；老板键遮蔽态点击遮罩不解除，需再按热键或 Esc。
  - 安全封面 4 档（原封面 / 毛玻璃 / 中性占位 / 自定义，仅存本设备 `localStorage`）；书架、继续阅读、详情、搜索、**编辑弹窗 `.ecover`** 统一生效。
  - 无痕阅读（修复后彻底不写 `localStorage['shuge_pos_*']`、不上送/排队进度、不自动改“在读”状态）；阅读尺；单段聚焦；净读（仅显示层过滤广告行，可切回原文）。
- **快捷轮盘**：阅读器内长按 `` ` `` 0.2 秒，屏幕中央八扇区（目录/书签/搜索/批注/返回上一处/原文净读/朗读/排版）；移动鼠标选择松手执行，可点击扇区，Esc 取消；轮盘开启时 `Ctrl+Alt+B/H` 会先收起轮盘再执行；录制新快捷键时轮盘允许单键，其他快捷键必须带 Ctrl/Alt/Meta 或 F1–F12。
- **返回栈**：目录、搜索命中、批注跳转自动记落点；`Alt+←` 回到上一处，保留 30 个，跨书清空（脚注浮层与 PDF 翻页的返回列为后续项）。
- **沉浸全屏**：阅读器顶栏新增「沉浸全屏」按钮（不依赖可能被浏览器保留的 F11），悬停边缘唤出工具条，2 秒无操作隐藏鼠标；`fullscreenchange` 同步清理。
- **离线说明书单一事实源**：新增 `scripts/docs2help.py`，从 `使用说明书.md`、`docs/星流书阁讲解稿.md`、`docs/护读增强说明.md` 生成 `web/help-data.js`（40 节，可搜索、离线可用）；`sw.js`/server 静态白名单同步加入 `/help-data.js`。
- **开源与治理门面**：许可证切换为 **GNU AGPL-3.0-only**（完整 `LICENSE`）；新增 `CLA.md`、`TRADEMARK.md`、`CODE_OF_CONDUCT.md`、`GOVERNANCE.md`、`LICENSING.md`、`ROADMAP.md`、`.github/ISSUE_TEMPLATE/`、`.github/PULL_REQUEST_TEMPLATE.md`、`docs/COMPARISON.md`、`docs/验收-16条.md`；README/README_EN/SECURITY/SIGNING_POLICY/THIRD_PARTY_NOTICES/CONTRIBUTING 全面同步，修正 README 与 7-Zip LGPL 事实矛盾的原表述。
- **测试**：新增 `scripts/regression_v56_enhance.py`（护读/轮盘/返回栈/安全封面/无痕/沉浸/快捷键/净读/说明书与 boss_hidden 契约）。

### 修复
- **D1 版本串统一**：`server.py` → `.28`；`web/index.html`、`inbox.html`、`remote.html` 全部 `?v=2.5.20270101.28`；与 `sw.js`（`shuge-v28-20270101-shell-24`）、`ShugeShell.cs`（`2.5.0.28`）一致；`build-windows.ps1` 新增版本一致性门禁。
- **D2**：`regression_v32.py:496` 断言更新为 `shuge-v28-20270101-shell-24`。
- **D3 无痕泄露**：`app.js` 新增 `incognitoReading()`，在 `readLocalPos / saveLocalPos / queueProgress / sendProgressKeepalive / saveProgress / markReading` 入口短路；无痕下进度只留内存。
- **D4 老板键无窗口反向弹窗**：改为仅托盘提示，不自动打开窗口。
- **D5 句柄捕获**：`ShugeShell.cs` 新增 `FindAppWindow()`（EnumWindows 按标题 + 进程名找 Edge/Chrome 应用窗口），已有 ReaderProfile 进程时也能拿到窗口并恢复/隐藏；托盘入口同样先查找。
- **D6 热键占用**：注册失败时状态面板标红提示 + 托盘气泡；护读中心文案注明桌面壳全局热键固定 `Ctrl+Alt+H`，改键只影响页内兜底。
- **D7**：通过 `/api/client/boss_state`（仅本机、登录 + CSRF、写请求校验）与 `/api/health.boss_hidden` 让页面感知壳隐藏，暂停/恢复朗读。
- **D8**：`autoMask` 默认值改为 `false`，帮助文案同步“默认关闭”。
- **D9**：`.xl-veil` 增加 `@supports not (backdrop-filter)` 兜底（94%–97% 不透明纯色），`.xl-mask` 同步加深。
- **D10**：新增顶栏沉浸全屏按钮（见上）；F11 保留为可选快捷键。
- **D11**：轮盘固定居中并在说明中写明；轮盘开启时不再吞掉遮罩/老板键组合键。
- **D12**：`boss` 态遮罩点击不解除。
- **D13**：安全封面补 `.ecover .imgwrap`；文案注明只存当前浏览器/本设备。
- **D13b**：桌面壳隐藏状态与页面朗读联动（D7）。
- **D14**：`GUIDE` 降级为离线说明书兜底；正常显示由 `SHUGE_HELP` 单一事实源渲染（40 节，带来源标签）。
- **D15**：录制非轮盘快捷键要求修饰键或 F1–F12；全局快捷键分支在输入框内跳过无修饰键触发。
- **其他**：修正 `README.md` 第十二节“未使用 GPL/AGPL/LGPL 组件”与随包 7-Zip（LGPL-2.1 + unRAR restriction）矛盾；`README.md` §十一 CI 说明更新为实际流程；`SECURITY.md` 支持版本更新为 `.28`、许可表述改为 AGPL-3.0；`SIGNING_POLICY.md` 许可段更新并记录 SignPath 条款对“商业双许可”的限制。

### 工程 / 构建
- `build-windows.ps1`：白名单加入 CLA/TRADEMARK/CODE_OF_CONDUCT/GOVERNANCE/LICENSING/ROADMAP/CLA 等文件；发布暂存目录排除内部 `docs/星流书阁交接文档.md`；新增版本一致性门禁（`server VERSION` / `index ?v=` / `sw.js` 缓存 / `ShugeShell.cs` 程序集版本）。
- `.github/workflows/ci.yml`：语法检查改为 `compileall` 全量；新增零外联审计、`docs2help.py` 生成物新鲜度检查、冒烟检查新增 `web/help-data.js` 与关键治理文档。
- `.github/workflows/ci-linux.yml`：语法检查改为全量；新增 `regression_v55_local_dict.py` 与 `regression_v56_enhance.py` 步骤。
- `scripts/regression_v32.py` 断言修正；新增 `scripts/docs2help.py`。

## V2.5.20270101.27（2027-01-01）· 全量深度 debug：词典弹窗交互 / 查询竞态修复 + 词典索引省内存

> 版本号 `V2.5.20270101.27`（桌面壳 `2.5.0.27`、SW 缓存 `shell-23`）；数据结构仍为 v6；完全离线、零外联、不改原书与词典原文件的口径不变。

### 修复
- **词典弹窗“点击页面收起”真正生效**（`web/app.js`）：阅读区 `#r-scroll` 的点击处理补上关闭词典弹窗分支——此前只有 Esc、关闭按钮、换书/关阅读器能关，与 CHANGELOG/使用说明写的“点击页面可收起”不一致；弹窗开着时点正文只收起弹窗，不再顺手把阅读工具条显隐掉。
- **词典查询竞态防护**（`web/app.js`）：`openDictLookup` 增加自增序号，连续点词/改词时迟到的旧响应会被丢弃，不再覆盖新查询结果；`closeDictLookup` 会作废在途请求；「重新扫描」的 900ms 按钮复位只作用于当前那次渲染出来的按钮节点。
- **多词选区查词回退**（`web/app.js`）：选中整句/词组没命中时，自动按选区第一个词再查一次，并在弹窗里注明“选区是多个词，已按「xxx」查询”，不再只回一句“没有找到”。
- **多文件夹归拢撤销的一致性**（`shuge_gather.py`）：撤销时若移除书库记录失败，会把已经移回原处的文件挪回书库原位并计入失败，不再静默出现“文件回了原处、记录仍指向书库旧路径”。

### 优化
- **本地词典索引省内存 + 二分查找**（`shuge_dict.py`）：去掉每本词典的整份 `exact` 字典和带重复字符串的 `(词头, 序号)` 元组表，改为“一份归一化小写词头 + 排序序号表”，精确查词与前缀补充都走 `bisect`。12 万词条空索引基准：常驻内存 49.6 MB → 31.0 MB（约 -37%），加载 1.01s → 0.85s；大小写不敏感、标点归一、前缀补充、中文词条、重复词条等边界结果与优化前逐项一致。4 本大词典 LRU 缓存可少占上百 MB。
- 清理源码目录里误留的运行时残留 `data\purify\t_u1.json`（`data/` 本就在 `.gitignore`，打包门禁也会拒绝，但不应出现在交付源码里）。

### 测试
- `scripts/regression_v50_read_export.py`：「state 无公网 URL 字段」改为只拦截公网 URL（放行 `lan_urls` 里本机私网地址），本机有局域网地址时不再误报。
- `scripts/regression_v51_formats.py`：投递箱 `/api/inbox/process` 响应是 bytes 时先用 `jget(j3)` 解析再断言，修复 `'bytes' object has no attribute 'get'` 崩溃。
- Windows 真机复跑：`v32` 163/0、`v55` 16/0、`v33` 72/0、`v38` 137/0、`v50` 61/0、`v51` 33/0、`gather_context` 12/0、`authors_org` 16/0、`curate_pipeline_archives` 9/0、`gather_folder_title` 14/0；`shelf3d` 32/1、`v34` 55/4、`v35` 129/1 的失败项与基线一致，均为本机卡巴斯基往 Edge 注入 `me.kis.v2.scr.kaspersky-labs.com` 导致的“无外联”误报；`audit_no_outbound.py` 0 失败，77 个 py 编译与全部前端 js `node --check` 通过。
- Windows 真机 Edge（Playwright）词典交互探针：划词「apple banana」→ 词典 → 回退命中 apple 并注明；点击正文 → 弹窗关闭；人为延迟制造乱序响应 → 最终显示新词 banana；Esc → 关闭；全程无 JS 报错。

## V2.5.20261231.26（2026-12-31）· 本地 StarDict 词典：阅读划词离线查词

> 版本号 `V2.5.20261231.26`（桌面壳 `2.5.0.26`、SW 缓存 `shell-22`）；完全离线、零外联、不改原书与词典原文件的口径不变。

### 新增
- **本地 StarDict 词典划词查询**（`shuge_dict.py` + 阅读器划词工具条）：选中文字/词句后点「词典」，在本机 `data/dicts/` 中查找；支持一本或多本 StarDict 词典、精确优先 + 前缀补充、英文大小写不敏感、查询自带标点归一、HTML/XDXF 类释义清洗为纯文本；单次最多返回 12 条词条，释义限长，不把大释义铺满界面。
- 支持标准 `.ifo + .idx/.idx.gz + .dict/.dict.dz`；`.dict.dz` 解压到 `data/cache/dicts/` 可重建缓存（不进备份），词典源文件只读不改。索引按文件修改时间做进程内 LRU 缓存（最多 4 本），不因查词反复解析。
- 词典弹窗显示词条、词典名与释义；未安装词典时给出中文指引与本地词典目录，可一键在本机打开词典文件夹（仅本机管理员），放入词典后点「重新扫描」即可。完全离线：无在线词典、无翻译服务、无外部请求。
- 沿用本地优先边界：只读取本地词典文件，不执行词典内任何内容；`Esc`/关闭按钮/点击页面均可收起弹窗，词典按钮只出现在阅读选中文字工具条，不占主界面。

### 测试
- 新增 `scripts/regression_v55_local_dict.py`（列表、精确/前缀、标点归一、HTML 清洗、压缩词典缓存、无词典指引、源文件哈希不变、前端弹窗冒烟，14+ 项全部通过）；`scripts/audit_no_outbound.py` 0 失败；`v32` 等旧回归复跑通过。

## V2.5.20261231.25（2026-12-31）· 作者水密舱：按作者归档到 书库\作者\<作者名>\

> 版本号 `V2.5.20261231.25`（桌面壳 `2.5.0.25`、SW 缓存 `shell-21`）；其它口径不变。

### 新增
- **按作者归档（作者水密舱）**（`shuge_authors.py` + 整理中心 → 入库整理）：先预览书库电子书将移动到 `作者/<作者名>/` 的计划，确认后应用内移动并更新 `books.relpath`，保留书籍 ID、阅读进度、书签、批注、标签和系列关系；同页可撤销（移回原路径并还原 `relpath`）。
- 作者文件夹名自动做 Windows 安全规范化：非法字符替换、保留设备名（CON/NUL/COM1 等）加前缀、去掉首尾点/空格、超长截断加短哈希；空白/未知作者归入 `未知作者/`；同名不覆盖自动追加 ` (2)`；已在正确作者目录的书跳过，重复执行不会反复搬动；压缩包、回收站与内部临时文件不参与。
- 预览显示作者舱数量、将移动/已归档/重名改名统计、作者分组与前 200 项移动明细；支持最近归档任务列表与一键撤销。
- 书籍 ID 保持不变，书库数据库和全文索引仍为单库；作者目录作为扫描、批量处理、备份/恢复的小隔离分区，不拆库。

### 测试
- 新增 `regression_authors_org.py`（预览/应用/撤销、未知作者、同名避让、ID 与进度保留、界面预览，16/0）；`regression_gather_context.py` 12/0、`regression_gather_folder_title.py` 13/0、`regression_curate_pipeline_archives.py` 9/0、`regression_shelf3d.py` 33/0；`v32` 163/0、`v33` 72/0、`v38` 142/0；零外联审计 0 失败。

## V2.5.20261231.24（2026-12-31）· 多文件夹归拢：缺书名时用所在文件夹名补全

> 版本号 `V2.5.20261231.24`（桌面壳 `2.5.0.24`、SW 缓存 `shell-20`）；其它口径不变。

### 修复 / 优化
- 多文件夹归拢在移动前识别“第一集 / 第二集 / 第三本 / 第四本 / 上册 / 1 / Vol.2 / 序章 / 番外”等缺书名的分集文件：默认用其所在文件夹名作为书名，重命名为 `书名 - 原文件名`（如 `斗破苍穹 - 第一集.txt`），避免散落移动到书库根目录后无法按书名查找。
- 文件夹名会跳过“下载 / 小说 / 电子书 / 合集 / 新建文件夹”等通用目录；若文件在子文件夹（如 `书名/第一卷/1.txt`）中，会向上找到最近的非通用文件夹作为书名；文件本身已包含书名（如 `斗破苍穹 番外.txt`）不重复加前缀；直接放在下载根目录的 `第一集.txt` 不会硬补成“下载 - 第一集”。
- 归拢面板新增「缺书名时用所在文件夹名补全」开关（默认开启），预览显示「补书名」标记、原文件名 → 新文件名和补全数量；关闭开关则保留原文件名。
- 预览/应用/撤销继续遵循不覆盖、可撤销：撤销会把文件恢复到原文件夹与原文件名。

### 测试
- 新增 `regression_gather_folder_title.py`（第一集/第二集/第三本/第四本/嵌套分卷/已含书名/通用根目录/开关关闭/应用/撤销，13/0）；`regression_gather_context.py` 12/0；`regression_curate_pipeline_archives.py` 9/0；`regression_shelf3d.py` 33/0；`v32` 163/0、`v33` 72/0、`v38` 142/0；零外联审计 0 失败。

## V2.5.20261231.23（2026-12-31）· 多文件夹归拢 / 自定义右键菜单 / 立体书架分屏与交互优化

> 版本号 `V2.5.20261231.23`（桌面壳 `2.5.0.23`、SW 缓存 `shell-19`）；数据结构仍为 v6；保持本地优先、零外联、原书不改写。

### 新增
- **多文件夹归拢**（`shuge_gather.py` + 整理中心 → 入库整理）：可添加多个本机来源文件夹（每行一个路径），递归扫描受支持的电子书（可选包含压缩包），先预览清单/改名/跳过项，再统一移动到书库根目录；同名不同内容自动 ` (2)`，同内容跳过；只移走电子书文件，源文件夹其他文件保留；显示扫描/移动状态与结果清单；同页可撤销（把文件移回原路径并移除书库记录），跨盘先复制校验再删源，不跟随符号链接、不扫描书库自身。
- **全局自定义右键菜单**：书架封面墙/列表/立体书架/压缩包页右键打开星流书阁菜单，替代浏览器默认菜单（输入框/路径框/文本框保留原生复制粘贴）；右键书籍可直接「选中此书」进入批量模式，支持「选中同作者全部」、打开阅读、查看详情、收藏/已读/在读、复制书名、在文件夹中显示、移入回收站；压缩包右键可查看内容/解压/复制文件名/移入回收站；空白处右键刷新/重新整理/切换视图；支持方向键、Enter、Esc、点击外部关闭。
- **立体书架性能与动效**：按屏固定渲染（行 × 列），底部上一屏/下一屏与页码/本屏数量，2000+ 本按屏翻页，切到立体书架时加载完整书单，切回网格/列表恢复分页；Ctrl+滚轮 1–4 行缩放保持当前书所在屏；悬停同作者书脊整组斜出、其余淡化、当前书弹出封面、邻近书脊让位平滑过渡、翻屏滑入/缩放过渡与减少动效支持；勾选/右键重渲染后保持当前屏。
- **便携版升级接管旧数据**：`upgrade_portable.py --takeover`，升级脚本默认使用：把旧版 `config.json` 与 `data`（跳过 `fulltext.db`、缓存、日志、runtime）复制到新版本目录，旧目录不改动，桌面快捷方式自动指向新版本，确认后可删除旧目录；保留原原地升级模式兼容。
- **交互链路修复**：压缩包页加载真实归档列表并与侧栏数量一致；提供直接「上传压缩包」入口与「读取中…」状态；入库整理选择书库目录时前端直接拦截并显示具体人话原因，预览按钮「正在预览…」防重复点击；后端错误保留具体提示不再被通用校验文案覆盖；搜索框占位文案随「全文」开关同步。

### 测试
- 新增 `regression_gather_context.py`（归拢预览/移动/入库/撤销、右键选中/菜单/Esc、页面无报错，12/0）、`regression_curate_pipeline_archives.py`（归档列表/入库错误提示，9/0）、`regression_shelf3d.py` 扩充 2000 本分屏检查（33/0）；`v32` 163/0、`v33` 72/0、`v38` 142/0；零外联审计 0 项失败。

## V2.5.20261231.22（2026-12-31）· 修复升级脚本误报旧版仍在运行

> 版本号 `V2.5.20261231.22`（桌面壳 `2.5.0.22`、SW 缓存 `shell-17`）；数据结构和其它口径不变。

### 修复
- `upgrade_portable.py` 的 `_pid_alive`：旧实现用 `OpenProcess` 失败且 `GetLastError()==5` 判断旧版仍在运行，但在 Windows 上进程已退出、`data/runtime.json` 仍保留旧 PID 时可能误报“旧版本仍在运行（PID xxx）”，导致明明关掉了程序升级脚本仍拒绝继续。
- 改为使用 `GetExitCodeProcess == STILL_ACTIVE(259)` 判断 PID 是否真实存活；`OpenProcess` 的 argtypes/restype 显式声明，已退出/不存在的 PID 返回 False。
- 其它用户数据保护逻辑不变：升级前备份关键文件、只复制程序文件、保留 `data/` 与 `config.json`、关键数据前后校验。

### 测试
- `regression_portable_upgrade.py` 复跑 0 失败。

## V2.5.20261231.21（2026-12-31）· 单本/批量「移入回收站」入口

> 版本号 `V2.5.20261231.21`（桌面壳 `2.5.0.21`、SW 缓存 `shell-16`）；数据结构和其它口径不变。

### 修复 / 新增入口
- 书籍详情弹窗新增「移入回收站」按钮：把上传错/不想要的书移到书库 `_书阁回收站`，从书架移除但不永久删除，可在「整理中心 → 回收站」恢复或彻底清理。
- 批量模式新增「移入回收站」按钮：勾选多本后一次移入回收站，同样可恢复。
- 操作前均为中文二次确认，说明不会直接永久删除；访客不显示该入口。
- 后端复用既有 `/api/ops/quarantine` 与回收站机制，不修改原书内容以外的任何数据。

### 测试
- `regression_v38.py` 新增详情/批量移入回收站静态断言并复跑通过；`v32` 等既有回归按新版本号同步。

## V2.5.20261231.20（2026-12-31）· 修复首次使用/更换书库「浏览…」文件夹弹窗不出现

> 版本号 `V2.5.20261231.20`（桌面壳 `2.5.0.20`、SW 缓存 `shell-15`）；数据结构和其它口径不变。

### 修复
- `server.py` 的 `api_pick_folder`：此前用位于 `(-3000, -3000)` 的屏幕外 TopMost owner 窗体强制前台，但 Windows `FolderBrowserDialog.ShowDialog(owner)` 会相对 owner 居中，导致对话框也被带到屏幕外，表现为点击「浏览…」后按钮一直停在“请在弹窗里选择…”、弹窗不出现。
- 改为将 owner 放到主屏工作区中央（1×1 不可见小窗体），FolderBrowserDialog 仍相对其居中但位于可见屏幕内，同时保持 TopMost 抢前台；子进程增加 `CREATE_NO_WINDOW`，避免 PowerShell 控制台闪窗。
- 保留防重入锁、600 秒超时、失败/取消中文提示与手动输入路径兜底。
- `regression_v38.py` 静态断言改为检查主屏居中 owner，并禁止再出现 `-3000` 屏幕外定位。

### 测试
- `regression_v38.py`：141 通过 / 0 失败。
- Python 编译、JS 语法、零外联审计通过。

## V2.5.20261231.19（2026-12-31）· 统一净化引擎 v0.3（误伤防护）/ 本地疫苗 MVP / 工具箱收尾

> 版本号 `V2.5.20261231.19`（桌面壳 `2.5.0.19`、SW 缓存 `shell-14`），数据结构仍为 v6；本地优先、零外联、原书只读、不改原文坐标、默认关闭、不破解 DRM 的口径不变。

### 统一净化引擎（`shuge_purify.py` + `server.py` / `shuge_overview.py` / `shuge_exports.py` / `shuge_formats.py`）
- **默认保守**：净化总开关默认关闭；字面量/整词优先；包含匹配、防绕过（忽略标点/压缩重复/leetspeak）、正则均需显式选择/开启；不做 fuzzy；正则与单字/超短词未试算确认自动禁用并强警告（`short_tokens` / `short_confirmed`）；包含匹配与防绕过命中会给出范围较宽警告。
- **误伤防护**：白名单按区间重叠最终优先（白名单比命中更长也能保护）；单本暂停；整行删除保留图片/表格/分节符/分隔线，整行与行内删除在原文字符坐标一次结算不错位；保留周围标点/空格/省略号/破折号；只做保守标点折叠与必要空行归并；HTML 跨内联标签同块匹配、空壳剪除、保留 img/table/a href。
- **全链路预览与审计**：`POST /api/purify/test` 返回 `spans`、`diff`、`hit_count`、`hits[].examples`、`stats`（字数/行数/删除比例/整行删除占比）、`warnings`（整行删除占比阈值、删除正文比例偏高、短词/包含/防绕过提醒）、耗时、`confirm_tokens`、`short_tokens`；新增 `GET /api/purify/hitlog`（最近 200 条命中摘要，不含正文全文）、`GET /api/purify/history`（最近 20 次配置快照）、`POST /api/purify/rollback`、`POST /api/purify/rule/toggle`；命中日志与历史回滚不影响个人词表/白名单；保存个人规则/回滚后自动重新物化本地疫苗规则；引擎异常回退原文。
- **既有能力保留**：AC 最长匹配、Unicode 安全 span 映射、防绕过三开关、delete/replace/remove_line/detection_only、target=body/title/toc/all、Legado 规则包预览导入（`@js:` 不支持、正则需预览且默认禁用）、候选扫描只建议、mojibake 仅手动预览、编码诊断仅警告、零宽脚本感知清理（保留 emoji ZWJ/ZWNJ）、净化版 EPUB 另存并结构校验（失败回滚不产出、原书 sha256 不变）、`filter=raw|purified`（默认 purified，原文通道可回退）。

### 本地疫苗 MVP（纯本地，无任何联网/订阅/外部 URL，`shuge_vaccine.py` + `seed/seed_vaccine_v1.json`）
- **单条疫苗卡**：`GET /api/vaccine/card?format=xlc|json` 导出/复制；`POST /api/vaccine/card/import {content, apply}` 先预览后确认（`.xlc` 与 `.json` 同义）。
- **`.xlv` 疫苗包**：ZIP 内含 `manifest.json / rules.json / allowlist.json / sha256.json`（许可文件可选）；`GET /api/vaccine/pack/export`、`POST /api/vaccine/pack/validate`、`POST /api/vaccine/pack/import {confirm}` 先预览新增/冲突/废弃再安装；逐文件 sha256 + 整包 total_sha256 防篡改。
- **严格校验**：ZIP/文件大小上限、schema、重复规则、超短危险词/单字拒绝、正则 ReDoS/语法预检、拒绝 `@js:`/脚本/网络字段/未知动作；不修改原书。
- **疫苗库与分层**：已安装包默认禁用；规则物化为 `vac:` 前缀并排在本地规则之后（本地规则优先，白名单最高，不改个人规则/白名单，不擅自开净化总开关）；支持包启停、分类开关、规则本地覆盖/临时停用、历史快照回滚（最近 20 条）与 `POST /api/vaccine/resync`；状态按 uid 存 `DATA_DIR/vaccine/`。
- **疫苗箱（本地文件夹）**：默认关闭（`DATA_DIR/疫苗箱`），拒绝系统盘根目录与书库目录；扫描 `.xlv/.xlc/.json` 只校验并列出待预览，**不自动导入/启用**、不改源文件。
- **内置种子疫苗包**：`seed/seed_vaccine_v1.json` 仅含 10 条通用广告/站点水印/章节排版字面句式（不含敏感词），默认关闭，需用户手动安装并启用；仅用高置信字面匹配。
- **工具箱界面**：书阁工具箱第 10 个「本地疫苗」面板（种子包、已安装包启停/分类/暂停/覆盖/导出、疫苗卡预览-复制-导出、.xlv 校验-预览-确认、疫苗箱扫描只预览、历史回滚）；净化面板新增删除比例/命中示例/警告展示、短词试算确认、命中日志、历史回滚、规则启停。

### 工具箱补齐（`web/toolbox.js`）
- 新增第 11 个「数据安全」面板：版本族（列表、设主版本、手动建组、移出成员，不物理删除）、统一撤销中心（分类筛选、二次确认撤销）、备份校验/恢复增强（校验项详情、二次确认恢复、快照与可重建缓存提示）。
- 修复旧前端测试按钮计数口径（8→9→10/11），保留既有离线直连、投递、维护、导出、多设备、净化入口。

### 测试与版本
- 新增 `scripts/regression_v52_purify.py`（85/0）、`scripts/regression_v53_vaccine.py`（60/0）、`scripts/regression_v54_purify_quality.py`（76/0，误伤专项黄金语料：角色名/常见词/同音形近/class/assassin 短英文/重叠词/标点分节符/HTML 图片表格链接与空壳/mojibake/ZWJ/零宽/单字短词/Legado/历史回滚/命中日志/原书 sha256 不变），全部接入 `.github/workflows/ci-linux.yml`。
- 版本统一：`server.py VERSION=V2.5.20261231.19`、`desktop/ShugeShell.cs`（2.5.0.19 / V2.5.20261231.19）、`web/sw.js shell-14`、`web/*.html` 脚本版本、`README.md` / `README_EN.md` / `scripts/package_release.py`；`REQUIRED_FILES` 补齐所有新增 `shuge_*.py`、`seed/seed_vaccine_v1.json` 与 web 文件，`scripts/build-windows.ps1` 自动收集 `shuge_*.py` 并复制 `seed/`；不夹带 `data/` 个人数据。
- 回归汇总：v32/v35/v36/v38/v39/v40/v41/v42/v43/v44/v45/v46/v47/v48/v49/v50/v51 全绿，`audit_no_outbound.py` 0 失败。

## V2.5.20261231.18（2026-12-31）· 阅读与多设备：跨卷阅读队列 / 书摘导出增强 / 局域网多设备

> 数据结构仍为 v6；本地优先、零外联、仅私网、默认关闭、访客只读的口径不变。

### 跨卷阅读队列（`shuge_readq.py` + `web/overview.js`）
- 逻辑合集新增阅读队列（数据仍在 `DATA_DIR/collections.json` 的 `reading_queue` 字段，旧合集无字段时按 items 顺序推断，不强制回写、不改阅读进度）：`GET /api/virtual/<id>/queue`、`POST /api/virtual/<id>/queue`（调整顺序/状态 unread/reading/read/当前卷）、`POST /api/virtual/<id>/queue/next`（读完一卷接下一卷，skips 已读，末尾 finished）。
- 书库总览 → 逻辑合集详情新增「阅读队列」区块：上移/下移、状态下拉、设为当前、进度统计、下一卷；连续阅读优先按队列顺序与状态（接口缺失时回退原 `/next`）。

### 书摘/批注导出增强（`shuge_exports.py` + `web/toolbox.js`）
- `GET /api/export/notes?format=md|html&book_id=&series=&tag=`（多条件 AND）与 `GET /api/export/notes/preview`：按书分组，包含书名/作者/系列、章节位置与进度（第 N 章 章节名 · xx%）、摘录、想法、颜色、时间；HTML 纯内联样式、无外链/无脚本、用户文本全转义；附件下载 UTF-8 文件名；空结果返回「暂无批注」；`raw=1`/`filter=raw|purified` 为后续净化预留。
- 书阁工具箱新增「书摘导出」面板：按全部/书/系列/标签，先预览条数与示例再下载 Markdown/HTML。

### 局域网多设备（`shuge_multidevice.py` + `web/toolbox.js`）
- 复用现有共享开关、访客账号、一次性配对令牌与投递箱（不新建令牌、不开放公网、不提供远程改库）：`GET /api/lan/multidevice/state` 展示共享/候选地址/策略/访客/配对/投递箱状态；`POST /api/lan/multidevice/guest/ensure`（管理员且本机）按需创建或复用 guest 只读账号（密码仅返回一次且不写日志）；`GET /api/lan/multidevice/access` 返回最近 30 条设备访问记录，token/password/cookie/secret/key 一律脱敏为 `***`。
- 书阁工具箱新增「局域网多设备」面板；回归：新增 `scripts/regression_v50_read_export.py`（61 项）；v43 79/0、v48 46/0 复跑通过。

## V2.5.20261231.17（2026-12-31）· 数据安全：版本族 / 统一撤销中心 / 备份恢复增强

> 数据结构仍为 v6；本地优先、零外联、不物理删除用户数据/原书的口径不变。

### 版本族（`shuge_versions.py`）
- 同一作品的多格式/多副本按规范化书名+作者自动归族（仅展示成员 ≥2 的族），支持手动建组、移出成员、选择主版本（持久化 `DATA_DIR/version_families.json`）；副本全部保留、不物理删除、不改 books 表与文件。接口 `GET /api/versions/families`、`POST /api/versions/set_primary|group|detach`。

### 统一撤销中心（`shuge_undo.py`）
- 汇总 maint（导入配置/系列）/ meta（批量元数据）/ calibre / merge / pipeline / quarantine（回收站移入）/ collections（删除合集快照）七类最近操作：`GET /api/undo/list`（最多 50 条，按时间倒序，含 can_undo）；`POST /api/undo/apply {source,id}`（管理员）复用既有撤销逻辑一键还原并写 oplog。
- 删除合集时先在 `DATA_DIR/collections_undo.json` 保存定义快照（`shuge_books.py` 仅此极小改动），撤销中心可还原。

### 备份恢复增强（`shuge_backupx.py`）
- 拦截增强 `/api/backup/validate` 与 `/api/backup/restore`（复用现有备份/快照底层）：校验 zip 完整性、manifest/schema 兼容（更新版本应用创建的备份拒绝、旧版本给迁移 warning）、临时解出 SQLite `integrity_check`、必需表存在、config.json 合法、书籍数量；
- 恢复前先校验（失败不触碰当前书库）→ 自动创建恢复前快照 → 注入故障回滚；成功后清理可重建缓存并明确返回 `rebuildable:["fts","overview","engines","books_cache"]`；失败回滚到快照并中文提示。
- 回归：新增 `scripts/regression_v49_safety.py`（77 项）；v35 279/0、v38 141/0、v48 46/0 复跑通过；v36 159/4 为基线既有（与本波无关，已做基线对比）。

## V2.5.20261231.16（2026-12-31）· 格式扩展：MHT/WebArchive/JAR/WPS/iBooks/FB2.ZIP/日韩编码/归档单本

> 版本号 `V2.5.20261231.16`，数据结构仍为 v6；离线本地优先、零外联、不执行归档内代码、不破解 DRM、原文件不改。

- **网页存档**：MHT / MHTML（multipart/related，支持 quoted-printable/base64、按声明 charset 解码）、WebArchive（XML/bplist plist，主资源为 HTML 时提取正文）；仅提取正文文字，外链图片与脚本不加载。
- **旧手机小说**：JAD 描述清单（KEY: VALUE 解析，同目录配对同名 JAR 一并读取；无配对 JAR 时给清单并提示）；JAR（ZIP 内 .txt/.html/.fb2 按 文本→网页→FB2 自然序合并，不读取/执行任何 .class/.dex 代码）。
- **旧版文档**：WPS（OOXML 包复用 DOCX 解析；OLE 复合文档尽力扫描可读文本并标注可能乱码）。
- **复合容器**：FB2.ZIP（包内单个 FB2 入包直读）；EPUB 容器变体 `.ibooks` / `.oebzip` 复用现有 EPUB 目录、封面、内链、离线包与转换链路。
- **编码识别**：TXT 自动识别补充 Shift_JIS / CP932 / EUC-JP / EUC-KR / CP949；日文假名、韩文谚文评分与占比门槛，优先保护中文 GBK/GB18030 不被误判为日韩；手动覆盖编码白名单同步补充新编码。
- **归档单本**：ZIP/TAR/RAR/7Z 清单探测，包内仅一本受支持电子书时标记 `inner_book`，投递箱「入库」直接取内层书入书库，不整包展开；多本归档不命中。
- **CBA / ACE**：随包 7-Zip 引擎可解时复用 CBR/7Z 漫画阅读路径；不支持 ACE 解码插件时给出明确中文原因，不新增外部程序。
- 回归脚本 `scripts/regression_v51_formats.py`（端口 18831）：覆盖 MHT/MHTML/WebArchive/JAD/JAR/WPS/FB2.ZIP/iBooks/OEBZip、三类编码、归档单本探测与 CBA 魔数拦截。

## V2.5.20261231.15（2026-12-31）· 书库体检 / 批量修复 / 导入配置 / 整理任务中心

> 版本号 `V2.5.20261231.15`，数据结构仍为 v6；本地优先、零外联、访客只读、原书不改的口径不变。

### 书库维护后端（`shuge_maint.py`，经 `shuge_extapi` 注册）
- **书库体检**：统一清单分类 `broken`（损坏/残缺）、`drm`（加密/DRM，仅识别不破解）、`empty`（空正文）、`no_cover`（缺封面）、`dup_chapters`（重复章节）、`unsupported`（不支持格式）、`convert_failed`（转换失败）；增量缓存按书籍签名失效，大库走后台任务 `health_scan`。接口 `GET /api/maint/health`、`POST /api/maint/health/scan`。
- **整理任务中心**：单 daemon 工作线程串行队列（持久化 `DATA_DIR/maint_tasks.json`，最多 40 条），统一任务类型：`health_scan / reparse / reextract / cover / to_epub / series / overview_refresh / merge / fts_rebuild / importcfg_apply`；支持查看进度与明细、排队/条目间取消、失败项重试（仅失败条目新建任务）、清理已结束记录。接口 `GET /api/maint/tasks`、`GET /api/maint/tasks/detail`、`POST /api/maint/tasks/cancel|retry|clear|create`、`POST /api/maint/repair`。
- **批量修复**：重新解析、重提取正文、补封面（优先提取文件封面，缺则生成占位，不写原书）、转 EPUB（复用现有转换，产物不覆盖，失败记录到 `maint_convert_fail.json` 供体检展示）、重识别系列（更新前值快照可撤销）。全部只改缓存/数据库元数据或新建产物，不覆盖原书。
- **导入配置**：按文件名规则批量识别书名/卷号/作者/系列（4 条内置常用中文规则可启停，支持自定义正则与命名组，含 `title` 命名组校验）；必须先预览后套用，空字段不覆盖，写 `maint_undo.json` 最近 30 批可撤销。接口 `GET /api/maint/importcfg`、`POST /api/maint/importcfg/rules|preview|apply`、`GET /api/maint/undo/list`、`POST /api/maint/undo/apply`。
- 权限：GET 已登录可读；所有写操作要求非访客且管理员（沿用现有范式，访客 403）；错误为中文 + 已有 `SH-*` 错误码。

### 书阁工具箱（`web/toolbox.js`）
- 设置弹窗「书阁工具」区块新增 4 个面板：书库体检（分类计数 + 问题清单 + 单条修复按钮）、批量修复（动作 + 范围）、导入配置（规则编辑 + 预览表格 + 二次确认套用）、整理任务中心（进度/明细/取消/重试/清理 + 快速新建重算总览、重建索引、健康体检）。保持第1波离线直连与 USB/文件夹投递入口不变。
- 回归：新增 `scripts/regression_v48_maint.py`（46 项）；v41 59/0、v43 79/0、v44 30/0、v46 16/0、v47 44/0 复跑通过；零外联审计 0 失败。

## V2.5.20261231.14（2026-12-31）· 离线直连向导 / USB 与文件夹投递 / 书阁工具箱

> 版本号 `V2.5.20261231.14`，数据结构仍为 v6；完全离线、零外联、仅私网、默认关闭、不覆盖原书的口径不变。Service Worker 缓存 `shuge-v25-20261231-shell-13`。

### 书阁工具箱入口（`web/toolbox.js`）
- 不新增侧栏入口：在「设置」弹窗底部注入「书阁工具」区块（`.sc-legacy` 风格，搜索设置时始终可见），后续各波扩展统一收在这里。
- 新增「离线直连向导」：展示 `/api/lan/info` 的电脑移动热点（优先）/ 手机热点 / Wi-Fi / 有线候选地址，推荐地址高亮与一键复制、刷新地址、生成扫码二维码（复用现有配对弹窗，含访客只读身份提示），给出三种连接方式、Windows 防火墙专用网络放行与热点下「无 Internet 时保持连接」提示。
- 新增「USB / 文件夹投递」：手机数据线连接电脑选「传输文件」后把书复制到指定文件夹即进入投递箱待处理队列，零网络依赖；支持开启/关闭文件夹监听、修改收件目录（可浏览本机目录）、复制路径、立即扫描一次并显示最近新增/被拒结果。

### USB 投递文件夹与文件夹监听（`shuge_inbox.py`）
- 新增 `DATA_DIR/inbox/watch.json` 配置（默认关闭），默认收件目录 `DATA_DIR/投递箱收件目录`，可自定义本机目录；拒绝位于书库目录内部或系统盘根的路径，避免重复入库。
- 后台守护线程轮询收件目录顶层新增的受支持电子书/归档文件：连续两次大小与 mtime 不变才接手（避免复制中途被抢）；sha256 去重、魔数校验，非法/重复记入投递箱拒绝诊断且不动源文件；合法文件移入 `DATA_DIR/inbox/files/` 并进入待处理队列，绝不覆盖原书；关闭开关立即停线程。
- 新增接口：`GET /api/inbox/folder/state`、`POST /api/inbox/folder/config`、`POST /api/inbox/folder/scan`（改配置要求管理员且本机；立即扫描在关闭监听时也可用）。
- 回归：新增 `scripts/regression_v47_inbox_folder.py`（44 项）。

## V2.5.20261231.13（2026-12-31）· 局域网投递箱 / 文字版书库总览 / 逻辑整本合集 / EPUB·TXT 物理合并 / 手机遥控第二屏（最小只读）

> 版本号 `V2.5.20261231.13`，数据结构仍为 v6；完全离线、零外联、绿色便携、不覆盖原书与用户数据、不破解 DRM 的口径不变。Service Worker 缓存升到 `shuge-v25-20261231-shell-12`。

### 发布包修复（2026-12-31）
- `scripts/build-windows.ps1` 改为自动纳入根目录全部 `shuge_*.py` 模块，修复 Windows 暂存包漏带 `shuge_archive.py` / `shuge_engines.py` / `shuge_extapi.py` / 扩展模块的问题；`package_release.py` 的必需文件清单同步覆盖全部模块。
- 桌面壳 `AssemblyInformationalVersion` 修正为 `V2.5.20261231.13`，与文件版本 `2.5.0.13`、产品版本一致；Windows CI 编译清单同步全部模块。

### 离线直连 / 热点适配（2026-12-31 补充）
- 新增 `AUTH.lan_candidates()`：Windows 下通过本机网卡枚举（含 Wi-Fi Direct / 移动热点虚拟网卡）识别私网 IPv4，按「电脑移动热点 → 手机热点/常见热点网段 → Wi-Fi/局域网 → 有线」排序；不发起任何网络请求。
- `/api/lan/info` 返回带标签的 `lan_candidates`；投递箱、手机遥控、扫码接入会优先使用电脑移动热点地址，也支持请求传入 `base_url` 选择其他本机私网地址。
- 局域网设置页显示地址类型标签，并补充“没有路由器时：电脑移动热点优先 / 手机热点备选 / 防火墙专用网络”的操作提示。

### 新增模块与扩展分发
- `shuge_extapi.py`：扩展模块统一注册与分发（`core_init / handle / handle_public`），`server.py` 只在 GET/POST/DELETE 与公开路径处接入一个分发钩子，模块缺失不影响主程序启动。
- 所有新功能数据都落在 `DATA_DIR` 或 `LIB_DIR` 内的独立文件/目录，带容量上限、可重建、不写死路径；所有错误为中文人话 + `SH-*` 错误码。
- 新增「书阁实验室」（`shuge_lab.py` + `web/lab.js`）：侧栏底部「实验室」入口，放置默认关闭的实验性扩展（独立开关、默认不占主界面）；当前仅登记「手机遥控第二屏」。

### P0 局域网投递箱（`shuge_inbox.py` + `web/inbox.js` / `web/inbox.html`）
- 电脑端侧栏「投递箱」：管理员在本机手动打开（默认关闭，不常驻），生成一次性短时令牌（默认 10 分钟，可设 1–120 分钟）与局域网地址/离线二维码；新开使旧令牌失效，关闭即失效，重启失效。
- 手机同 Wi-Fi 扫码进入 `/inbox` 页面：多选文件/拍照、逐个上传带进度与失败重试、3 秒轮询查看任务状态与处理结果（手机端只读状态，不能改书库）。
- 待处理队列（`DATA_DIR/inbox/`，保留最近 300 条）：电脑端逐项或批量处理——**入库为书 / 解压整理 / 转 EPUB / 忽略 / 丢弃**；入库到 `_上传`、解压到 `_已解压/<书名>`、转 EPUB 到 `_已转换/`，重名自动 ` (2)` 绝不覆盖原书；成功后写 oplog，失败保留源文件并给中文原因。
- 诊断：手机上传被拒（未知格式/魔数不符/超大/限流等）记录最近 20 条 `rejected` 诊断，在电脑投递箱队列下方与手机端条目内明确显示原因；不单独立项。
- 手机公开接口四重校验：仅私网来源 + 同源 Origin + 一次性令牌（constant-time）+ 限流（单令牌 200 文件、每分钟 30 次上传）。

### P1 文字版书库总览（`shuge_overview.py` + `web/overview.js`）
- 侧栏「书库总览」单入口，内置「文字总览 / 逻辑合集 / 合并成书」三个页签（不再单独占用多个侧栏入口）：KPI（总数/可提取/空正文/失败/待统计/总字数/总章节）、状态与格式筛选、搜索、排序、分页表格（书名/作者/格式/提取状态/章节/字数）。
- 书目详情：元数据、提取状态与中文备注、章节目录、正文预览（分段加载）、书内搜索高亮片段。
- 「重算本页」只重算当前页最多 30 本；列表首次只对关键词与格式命中的候选书做即时统计（默认最多 30 本），搜索/筛选不再把整库未缓存的书解析一遍；前端不再重复请求 `/summary`，首屏直接复用列表返回的汇总。接口不传 ids 时仍保留全量重算语义。
- 缓存 `DATA_DIR/overview_cache.json` 按 `mtime:size` 自动失效、可整库重建（`POST /api/overview/refresh`），单本读取上限 32MB、单请求最多即时统计 60 本，其余标待统计；缓存最多保留最近 500 本、章节明细最多 2000 条，避免大书库缓存文件无限膨胀。
- 问题书籍不再单独立项：书库筛选条新增「无法解析/损坏」状态筛选（`status=broken`，`meta.broken` 口径）。

### P2 逻辑整本 / 虚拟合集（`shuge_books.py` + `web/overview.js`）
- 书库总览 →「逻辑合集」页签：按系列或规范化基础书名自动给出分卷分组建议（覆盖 第X卷/册/部/集、卷X、Vol.N、Part N、（N）、上中下 等），卷序号 → 自然序 → 入库时间排序；作者不同不合并。
- 合集定义存 `DATA_DIR/collections.json`（不移动/改写原书，不改 books 表）：建合集、重命名、添加/移除成员、上移/下移排序、删除（只删合集定义）。
- 连续阅读：从当前进度/第一本开始，读完一本（末章下一章或关闭阅读器）按 `/api/virtual/<id>/next` 自动打开下一本；不破坏原阅读器流程。

### P3 物理合并（仅 EPUB / TXT，`shuge_merge.py` + `web/merge.js`）
- 书库总览 →「合并成书」页签：选可文本合并的书 → 有序列表 → 输出 EPUB 或 TXT → 预览（文件名、卷列表、字数/章节、样章、警告）→ 执行 → 写入 `LIB_DIR/_已转换/合集/` 并入库 → 最近合并记录可撤销。
- 安全：EPUB 正文剥脚本并转义后重建（含完整 nav/ncx），目录清晰；重名自动 ` (2)` 不覆盖；批次存 `DATA_DIR/merge_batches.json`（保留 30 批）；撤销校验产物 `sha256` 未变才删本次产物。
- **漫画整本物理合并按审计意见停止**：`ENABLE_COMIC_MERGE = False`，接口对 `cbz` 或漫画源书返回 400 中文提示，界面不再提供；原实现代码保留但默认关闭，不做進一步投入。

### 手机遥控第二屏（最小只读版，`shuge_remote.py` + `web/remote.js` / `web/remote.html`）
- 默认关闭：需管理员在本机「实验室」手动打开开关后，侧栏才出现「手机遥控」；管理员再手动生成一次性短时令牌（1–60 分钟，默认 15 分钟）与局域网二维码。
- 手机扫码进入 `/remote`：只读查看当前书名、当前章、进度、朗读状态、目录（当前章高亮、点击跳章）、书签、批注；底部遥控条仅支持 上一章 / 下一章 / 朗读 / 暂停 与跳章（白名单命令）。
- 电脑端阅读器 1.8s 轮询上报状态并消费命令，复用现有翻章与朗读能力；无 WebSocket/EventSource、无外域资源。
- 手机端强校验（私网 + 同源 + 一次性令牌 + 60 次/分钟限流），无任何改书库/删书/执行工具接口。

### ISBN 本地查重（`shuge_isbn.py` + `web/isbn.js`）
- 搜索框输入 ISBN-10 / ISBN-13（可带连字符）时在本地书库比对：书名/作者/系列/简介/文件名/元数据与 EPUB `dc:identifier`（按书缓存、可重建），命中可直接打开书籍详情；校验位错误与未收录给中文提示。完全离线，不做在线查询、不做愿望清单。

### 回归与测试
- 新增 `scripts/regression_v41_inbox.py`（59 项）、`v42_overview.py`（45 项）、`v43_virtual.py`（79 项）、`v44_merge.py`（30 项）、`v45_remote.py`（54 项）、`v46_lab_isbn.py`（16 项），覆盖正常流程、权限/非法输入、不覆盖已有文件、令牌失效、命令白名单、撤销校验与零外联静态约束；全部接入 Linux CI。
- 未实现/不建议实现（按审计意见停止）：投递驿站包裹动画、流水线配方卡/节点编辑、卡片目录抽屉、书库星图、文字 X 光、版本树、装订工坊视觉化、卷轴模式、星流日报、藏书票、书库电台、书架天气/四季、古书修复室拟物化、投递盲盒/独立鉴定台、漫画整本物理合并。

## V2.5.20261230.12（2026-12-30）· 冷门旧格式引擎随包接入（Eruditio + ebook-rs，一站式离线阅读）

> 版本号 `V2.5.20261230.12`，桌面壳程序集版本 `2.5.0.12`；数据结构仍为 v6；离线边界、零外联、绿色便携与旧数据兼容口径不变。Service Worker 缓存升到 `shuge-v25-20261230-shell-11`（并缓存 3D 书架模块 `shelf3d.js`）。

- **两个随包 Rust 引擎**：
  - `eruditio`（Apache-2.0，`vendor/eruditio/`）：负责 LRF / SNB / PML / PMLZ / CHM / DjVu 文字层 / PDB 子格式 / TXTZ / HTMLZ / OEB / FBZ 等。
  - `ebook-rs`（MIT，`vendor/ebook-rs/`）：负责 LIT / RB / KFX，以及 AZW4 内嵌 PDF 的文字提取。
  - 两个引擎都只在本机临时目录运行，输出 UTF-8 纯文本，不联网、不写书库、不要求用户安装 Calibre/LibreOffice；绿色包 Linux/Windows 均自带二进制，白板机离线可用。
- **合规裁剪**：已移除 Eruditio 对 LIT DRM Level 1/3 密钥推导与解密调用；带 DRM 的 LIT 不破解，返回“正文为空：可能是 DRM 加密或特殊变体；星流书阁不破解商业 DRM”的中文提示。`ebook-rs` 未启用其 server/MCP，也未改解析逻辑。
- **格式适配**：`shuge_formats.py` 新增 LIT / LRF / TCR / SNB / PML / PMLZ / RB / CHM / DjVu / TXTZ / HTMLZ / OEB / FBZ / KFX / AZW4 / XPS / OXPS；TCR 由内置 Python 解码器直接处理，XPS/OXPS 从 FixedPage 的 `Glyphs@UnicodeString` 提取文字，AZW4 切出内嵌 PDF 后交给 ebook-rs；LIT 同时尝试两个引擎并取正文更完整的结果。
- **前端与错误提示**：新格式进入格式筛选、图标、颜色、格式列表与上传 `accept`；非 EPUB/TXT/漫画的新支持格式会显示“转 EPUB”按钮；格式解析失败统一映射为 `SH-BOOK-002`，给出中文原因且不暴露堆栈。
- **打包与升级**：`package_release.py`、`build-windows.ps1`、CI 工作流与绿色升级脚本全部校验并携带新引擎；随包许可写入 `THIRD_PARTY_NOTICES.md`。
- **新增回归**：`scripts/regression_v40.py`（随包引擎、11 种冷门格式现场生成与提取、XPS、损坏/Drm LIT、HTTP 入库/正文/LRF→EPUB 联调），并接入 Linux CI。
- **说明**：本版同时包含 V2.5.20261230.11 的可选 3D 立体书架与本地壁纸（`web/shelf3d.js`、`scripts/regression_shelf3d.py`）。
- **已知边界**：DjVu 扫描图片版无文字层会明确报错，不做 OCR；XPS/OXPS 仅提取文字，保留版式/图片与 CBC 嵌套漫画容器、iSilo/TomeRaider 等更冷门格式后续再评估。

## V2.5.20261230.10（2026-12-30）· 全部工具随包自带（内置 7-Zip 26.07 + 纯内置解析器，白板机离线可跑）

> 版本号 `V2.5.20261230.10`，桌面壳程序集版本 `2.5.0.10`；数据结构仍为 v6；离线边界、零外联与旧数据兼容口径不变。Service Worker 缓存升到 `shuge-v25-20261230-shell-9`。

- **随包 7-Zip 引擎**：新增 `shuge_archive.py` 与 `vendor/7zip/`（Windows x64/x86 的 `7z.exe` + `7z.dll`、Linux x64 的 `7zz`，附官方 `License.txt`；来源 7-Zip 26.07 官方发布，未修改二进制）。RAR / RAR5 / 7Z / 加密 ZIP / CBR / CB7 全部由绿色包内置引擎处理，不再查找或调用本机 WinRAR / UnRAR / 7-Zip。
- **安全守卫**：统一限制压缩包条目数（4000）、解压总大小（512MB）、拒绝路径穿越/绝对路径/盘符相对路径/符号链接；实际写出后再核对文件数与体积。
- **格式转换全部内置**：移除对 `ebook-convert`（Calibre）与 `soffice`（LibreOffice）的所有调用；`convert_file_to_epub` 只使用内置解析器与 EPUB 生成器，结果仍另存 `_已转换/`、不动原文件。LIT/LRF/TCR/SNB/PML 等冷门旧格式明确提示内置暂不支持，不再冒充可自动外部转换，前端不显示其“转 EPUB / 章节体检”按钮。
- **错误提示修正**：冷门格式转 EPUB 返回 `SH-BOOK-002`（格式不支持），不再被误归类为“请求体不是合法 JSON”。
- **打包与升级**：Windows 构建脚本、发布打包门禁 `package_release.py`、CI 工作流都校验并携带 `vendor/7zip/`；绿色升级脚本会把新引擎复制到旧版本目录；随包声明写入 `THIRD_PARTY_NOTICES.md`（7-Zip：LGPL 2.1 + unRAR restriction）。
- **新增回归**：`scripts/regression_v39.py`（42 项）：RAR5 普通/加密、AES ZIP、头部加密 7z、CBR/CB7 逐页、路径穿越拦截、FB2→EPUB、LIT 提示、bootstrap 工具状态与归档解压 HTTP 联调；并已接入 Linux CI。
- **文档**：README / README_EN / 使用说明 / 使用说明书 / 功能全介绍 / 用户须知 / 隐私说明 / 第三方声明同步更新“白板机离线可用全部功能”的口径。

## V2.5.20261230.9（2026-12-30）· 首次使用「浏览…」前台修复 / 列表并发瓶颈根修 / 批量元数据编辑 / 1k 性能复测

> 版本号 `V2.5.20261230.9`，桌面壳程序集版本 `2.5.0.9`；数据结构仍为 v6（`books` 增加 `series_index` 列，启动时自动迁移）；离线边界、零外联与旧数据兼容口径不变。Service Worker 缓存升到 `shuge-v25-20261230-shell-8`。

### 主题配色由暗金改为中性墨灰（浅黑）
- 去掉原先偏暖的暗金/棕黄界面配色：深色主题使用中性炭黑底 + 浅灰银主题色，浅色主题使用中性纸白底 + 深墨灰主题色；侧栏、筛选胶囊、主按钮、焦点环、进度条、设置中心与分享页同步更新，阅读页纸张底色不受影响。
- 新增 `--on-accent` 文字色 token，确保主题色底上的文字在深浅主题都保持足够对比；`web/sw.js` 缓存名升级为 `shell-8`。

### 绿色便携版安全升级与打包门禁（2026-12-30）
- **新增 `升级星流书阁.bat` + `upgrade_portable.py`**：从新版本包目录安全升级旧版本目录，只复制程序文件；`data/`、`config.json`、书库原书和用户自定义文件永不删除/覆盖；动手前把旧版关键文件备份到旧目录 `_升级备份/pre_upgrade_时间/`；检测到程序仍在运行、旧目录无 `data/`、新旧目录相同或互相包含时直接中止；复制前后核对关键用户文件大小/mtime 未变化；支持 `--dry-run` 预览。
- **打包门禁**：`scripts/package_release.py` 打包前校验核心程序文件齐全（含升级脚本），并拒绝夹带 `.db`/`.sqlite`/`runtime.json`/`assistant_token`/密码字典等用户数据；ZIP 完整性 `testzip` 校验；打包后确认不含 `data/` 与 `config.json`。
- **升级回归 `scripts/regression_portable_upgrade.py`**：真实启动旧版 → 写入书库/进度/书签/偏好（含已移除的 `theme_switch` 旧键）→ 用升级脚本覆盖 → 再启动校验旧书/进度/书签/设置与旧数据字节级不变；并验证打包门禁；已接入 Linux CI。

### 按钮与入口去重（一个功能一个入口）
- **上传书籍**：删除顶栏重复「上传」按钮，只保留侧栏「上传书籍」；功能开关描述同步更新。
- **书库分类总览**：删除筛选条右下角重复的「全部分类统计」，只保留顶栏「总览」；空态提示与文档同步。
- **主题**：移除侧栏「夜间/日间模式」快捷按钮与对应「主题切换」功能开关（19 项）；主题统一在设置中心「外观主题」管理（浅色/深色/跟随系统），快速操作面板仍可输入「主题」执行切换。
- **批量模式**：顶栏「批量」只负责进入；进入后隐藏顶栏按钮，由底部批量条「退出批量」作为唯一退出入口，避免双出口。
- **阅读器**：手机端顶部只保留返回、添加书签、朗读，目录/书内搜索/阅读设置统一由底栏承担；面板打开时底栏自动让位（面板自带标签页），避免两套入口同屏；顶部书签按钮改为「添加书签」并配加号图标，与底栏「书签（列表）」区分；顶部与底栏共用 `toggleReaderPanel()`，同标签再点即收起；书签空态提示同步。
- **设置按钮文案**：侧栏「设置 / 局域网 / 备份」精简为「设置」，副标题移入按钮提示与设置内分类；快捷键帮助与语言入口说明修正（设置中心无语言项）。
- **顺手修复**：toast 容器不再拦截手机底栏点击（仅操作按钮可点）；`regression_v31.py` 增加去重、批量单出口、手机阅读器顶/底栏与底栏书签可点断言。

### 设置中心交互重做与触控尺寸优化
- **左侧分类改为真正的单页切换**：一次只显示当前分类，点左栏直接切页并回到顶部，不再把所有分类堆成长页滚动；搜索时跨分类显示命中分组与数量，清空后回到原分类。
- **搜索覆盖后端区块**：除设置项与功能开关外，「备份 / 回收站 / 索引 / 令牌 / 审计 / 局域网」等后端区块关键词也纳入命中索引；无结果时显示可一键清除的空态。
- **状态一眼可见**：左栏分类有改动时显示小圆点（悬停提示已修改/已关闭数量）；分组标题带一句说明和已修改计数，不靠亮色数字堆噪音。
- **修复设置中心内选项按钮与主题色板没有样式的问题**：阅读底色四个色块现在清晰可见、可点选。
- **按钮不再太小**：设置页主操作按钮 ≥42px，高选项按钮 ≥36px，主题色板 36px，阅读设置面板选项 34px、色板 32px，开关 48×28（扩大命中区到 64×44），弹窗关闭按钮 40×40，阅读器顶栏按钮 38px；手机端左栏横向滚动、控件自动换行、选项按钮 ≥40px。
- **精简首屏**：阅读/书架的次要选项（自动标记在读/已读、每页数量、启动默认视图、记住位置、显示系列）收进「更多选项」，并补上可展开箭头；阅读首屏从 12 项减到 10 项。
- **回归**：`regression_v31.py` 增加单分类切换、按钮触控尺寸、备份搜索与后端区块命中、搜索空态与清除断言，全部通过。
- **状态可信与反馈补齐（50+ 产品拆解后返修）**：
  - 对齐前后端默认口径（每页数量默认 100、显示标签默认开、主题默认跟随系统、启动自动扫描默认开、自动备份默认每次扫描前、备份保留默认 7 份），全新实例不再一打开就显示「已修改」。
  - 「跟随系统」主题真正保留 `system` 原始偏好并跟随系统深浅色变化，不再被解析成深/浅色写回；快速操作里的主题切换也会同步保存偏好。
  - 移除「本机豆包」里看似可点、实际不生效的假开关，只保留 `/api/assistant/settings` 驱动的真实按钮。
  - 设置页头部增加「已保存」即时反馈（1.5 秒淡出）；按 `/` 可聚焦设置搜索；无改动时「恢复默认 / 全部开启」置灰并说明原因。
  - 回归新增：全新实例无假已修改、主题默认跟随系统、无豆包假开关、保存反馈、`/` 聚焦搜索。

### 首次使用体验修复：Windows「浏览…」文件夹选择框被浏览器挡住
- **问题**：首次启动设置页点「浏览…」后，Windows 文件夹选择框从后台服务进程直接 `FolderBrowserDialog.ShowDialog()` 弹出，未抢前台，可能被浏览器挡在后台且没有任务栏按钮；前端按钮停在「请在弹窗里选择…」且失败被静默吞掉。
- **修复**：`api_pick_folder` 在 PowerShell 中创建屏幕外 TopMost owner 窗体（`ShowInTaskbar=$false`、`Location(-3000,-3000)`、`Size 1x1`，先 `Show()`/`Activate()`），再用 `$f.ShowDialog($owner)` 弹出，实测前台窗口正确切到「浏览文件夹」；新增 `_PICK_FOLDER_BUSY` + `_PICK_FOLDER_LOCK` 防止重复弹窗，超时/失败/重复点击返回人话提示。
- **前端**：设置页 `pickFolder()` 不再静默吞异常；已选择、取消、失败、已打开均在 `setup-msg` 显示可读提示，按钮 `finally` 恢复可点。
- **回归**：`regression_v38.py` 增加静态/接口约定断言（防重入锁、TopMost owner、`ShowDialog($owner)`、前端非静默提示）。

### 性能：1k 书库并发列表瓶颈根修
- **定位**：1k 书库单请求列表 p95 ~15ms，但 10 并发 50 请求 p95 ~1.4s、RPS ~10.7；逐段计时显示每次列表请求都做全表扫描 + 逐行构造对象，在 CPython 多线程 GIL 下形成队头阻塞（SQLite 逐行取数反复争抢 GIL），并非连接池死锁或磁盘 I/O（换 tmpfs/多进程对照确认）。
- **根修**：`api_books_list` 增加只读响应缓存（键 = `uid + 原始查询串`）；用独立只读连接读取 `PRAGMA data_version` 与 DB 文件 `(inode,size,mtime_ns)` 作为版本号，任何写入提交/恢复/替换后自动失效；仅缓存成功 JSON，≤64 条/条 ≤4MB，`new=1` 不缓存；不限制并发、不改变查询语义与安全校验。
- **实测对照（1k 同一脚本）**：单请求 p50/p95 13.68/15.49ms → **1.10/1.40ms**；10 并发 p50/p95 **889.22/1423.44ms → 22.83/44.80ms**；RPS **10.67 → 312.16**（热实例 10 并发 p50/p95 22.09/45.06ms、RPS 308.86）；搜索结果与冷启动耗时同量级；写入后列表立即失效更新。
- 详细报告：`docs/16-large-library-benchmark.md`；原始数据 `docs/perf_1000_v2.5.20261230.9.json`。

### 批量元数据编辑（管理员，可撤销）
- 书架批量选择工具栏新增「编辑元数据」；弹窗可对选中多本同时修改 **作者 / 系列 / 系列序号 / 出版社 / 标签**，未勾选字段不改，勾选后留空表示清空。
- 后端 `POST /api/books/batch_meta`（管理员 + 同源 CSRF + 本机来源）：ids 去重、单批 ≤500 本，字段白名单与长度/类型/非负数校验；单事务 `db_write_retry` 原子写入；不改阅读进度/书签/批注/收藏；`op_log` 记审计。
- 标签沿用按用户隔离模型（写入 `user_book_state.tags`）；`books` 增加 `series_index` 列并写入列表/搜索响应。
- 可撤销 `POST /api/books/batch_meta/undo {token}`：按字段级比对，若后续已被改动则保守跳过并报告 conflicts，不覆盖新编辑；未改动字段恢复旧值；记录保留最近 20 批。
- 新错误码 `SH-META-001`～`SH-META-005` 登记在 `shuge_errors.py` 单源目录；新回归 `scripts/regression_v38.py` **141 通过 / 0 失败**（权限/CSRF/跨源、18 项入参校验、多本/部分字段/清空、搜索与列表即时反映、进度不受影响、重启持久化、撤销与冲突跳过）。

### 文档与回归
- 版本统一 `V2.5.20261230.9`；README / README_EN / 功能全介绍 / 使用说明 / 使用说明书 / 用户须知 / 隐私说明更新；Linux CI 加入 v38。
- 回归：v26–v35 全量、v36（170/0）、v37（105/0）、v38（141/0）、`audit_no_outbound.py`、红队 R3 全通过（详见交付回执）。
- **签名口径不变**：当前发布包与 `星流书阁.exe` 仍为未签名；2026-12-30 SignPath 首申未获批，暂不提供签名包，仓库配置保留备用。


## V2.5.20261230.8（2026-12-30）· Calibre 只读导入 / 加密 MOBI 识别 / 可靠性深测 / 大书库性能基线

> 版本号 `V2.5.20261230.8`，桌面壳程序集版本 `2.5.0.8`，数据结构仍为 v6（自动迁移）；离线边界、零外联与旧数据兼容口径不变。Service Worker 缓存升到 `shuge-v25-20261230-shell-6`。

### Calibre 只读导入/迁移（整理中心 · 管理员）
- **入口**：整理中心 →「Calibre 导入」；仅管理员可见（普通用户/访客/分享模式不显示）。
- **流程**：填写本机 Calibre 书库文件夹 →「检查并生成导入计划（不改任何文件）」→ 查看新增/重复/无效清单 →「开始导入」→ 结果报告与「撤销本批导入」。
- **只读不改原库**：以 SQLite `mode=ro` + `PRAGMA query_only=ON` 读取 `metadata.db`，不写入、不建 journal/WAL、不移动/删除/修改 Calibre 书库里的任何文件；无需安装或调用 Calibre 程序。
- **导入内容**：每本选择一种最佳支持格式（EPUB 优先，其次 AZW3/MOBI/PDF/TXT 等），复制到书库 `_Calibre导入/<批次>/`；写入作者、系列与系列序号、标签、简介、出版社、出版日期等可用元数据；存在合法封面时复制并关联。
- **去重与报告**：内容指纹（含批内去重）+ 规范化「书名+作者」双重查重；缺文件、路径穿越、库外符号链接、超大/超量条目跳过并说明原因；单本失败不影响其余。
- **安全上限**：单批最多 500 本 / 总字节 2GB / 单文件 600MB / 封面 20MB（图片魔数校验）；路径 realpath + commonpath 校验；管理员 + 同源 CSRF + 本机来源；SQL 参数化；不联网。
- **可撤销**：撤销只删除本批新建的书籍记录、关联个人数据与复制文件/封面，绝不动导入前已有书或原 Calibre 目录；批次记录保留最近 20 批。
- 新错误码 `SH-CALIBRE-001`～`SH-CALIBRE-007` 登记在 `shuge_errors.py` 单源目录。

### 可靠性修复与深测（v36）
- **加密 MOBI/AZW3 识别（P2 根修）**：Palm 头 encryption 非 0/0xFFFF 的 MOBI/AZW/AZW3 在入库时标为 `broken` + `drm`，读路径统一返回 `SH-BOOK-004`（受 DRM 保护，不破解），不再误报成“文件损坏”；未加密 MOBI 解析正常。
- **恢复中 kill -9**：三个时序强杀恢复进程后重启，数据库均为完整旧库或完整恢复库（`integrity_check=ok`），pre-restore 快照保留且可再次恢复，无半截 `.part` 残留。
- **磁盘满/写受限**：`RLIMIT_FSIZE` + 只读目录模拟，备份/上传/恢复失败均返回明确 `SH-*` 信封，主库不坏、无残留。
- **KOSync 限流与长事务**：建号按 IP 10 次/10 分钟限流（伪造 `X-Forwarded-For` 不绕过）；外部长事务占写锁期间，进度/书签/批注等待重试后成功，无 500/挂死/丢行。
- **旧全局 prefs 迁移实测**：旧 `config.json` 偏好自动迁移到管理员 `uid=1`，补默认、不串新账号、用户修改后重启不被旧值覆盖。
- 新增 `scripts/regression_v36.py`（170 项断言，0 失败）。

### 性能基线（1k 合成书库）
- 新增 `scripts/perf_bench_library.py` 与 `docs/16-large-library-benchmark.md`：实测冷/热启动、列表、bootstrap、搜索、开书、目录、翻章、10 并发列表、RSS 与库体积；为不扩大产品范围，本轮未改核心查询逻辑，瓶颈与下一波建议见报告。

### 文档与回归
- 版本号统一 `V2.5.20261230.8`；新增 Calibre 只读导入说明、安全边界与撤销口径；README / README_EN / 功能全介绍 / 使用说明 / 使用说明书 / 用户须知更新。
- 回归：`regression_v36.py`（170/0）、`regression_v37.py`（105/0）；`perf_bench_library.py` 三档实测；`audit_no_outbound.py` 0 失败；v26–v35 全量通过；红队 R3 FAIL=0。
- **签名口径不变**：当前所有发布包与 `星流书阁.exe` 仍为未签名；2026-12-30 SignPath 首申未获批，暂不提供签名包，仓库配置保留备用。


## V2.5.20261230.7（2026-12-30）· 品牌图标与吉祥物 / 安全收口 / EPUB 内链脚注 / TXT 编码覆盖 / 备份快照 / Linux 回归进 CI

> 版本号 `V2.5.20261230.7`，桌面壳程序集版本 `2.5.0.7`，数据结构仍为 v5；离线边界、零外联与旧数据兼容口径不变。Service Worker 缓存升到 `shuge-v25-20261230-shell-5`。

### 品牌图标与吉祥物
- 应用图标改为淡紫主题：少女吉祥物「星流礼赞」读书插画，左上配「星流小印」藏书印；替换 `web/icons/icon-192.png`、`icon-512.png`、`icon-maskable-512.png` 与 `desktop/shuge.ico`（7 尺寸帧）。
- 文档与界面品牌名仍为「星流书阁」（英文显示名 Xingliu Shuge）；内部模块名、回收站目录 `_书阁回收站`、存储键与错误码前缀保持兼容。

### 安全收口（R3 四条 P2 根修 + 文件识别 + 隔离 + 存储加固）
- **协议相对 URL 边界**：resolver 拦截 `//`、`/\`、大小写/编码变体、`data:`、`javascript:`、`mailto:`、`file:` 等外部或危险资源，不加载不跳转。
- **进度保守冲突（SH-PROG-004）**：离线/回流记录缺 `last_read/ts` 或比本机旧、位置更低时，不静默覆盖本机进度，返回 409 保守拒绝。
- **缺 fingerprint 保守拒绝（SH-BOOK-009）**：同步/离线记录缺书籍指纹且本机已有该书进度/书签/批注时，409 拒绝覆盖，避免串书。
- **规则正则预检（SH-RULE-001）**：规则包正则保存前做可编译性与嵌套量词/回溯爆炸（ReDoS）预检，不安全的规则拒绝保存。
- **加密/DRM 识别不破解**：加密 EPUB（`META-INF/encryption.xml`）与加密 PDF（`/Encrypt` 字典）识别为 broken，不尝试破解、不泄露堆栈/路径。
- **偏好按账号隔离**：阅读偏好/本书排版等 `prefs` 按账号隔离；旧全局 prefs 自动迁移到管理员 `uid=1`。
- **SQLite 加固**：FUSE/冷启动写锁、`mmap=0`、IOERR 重试；旧 schema 自动迁移，迁移中途失败回滚、旧库不坏。

### 阅读
- **EPUB 安全内链 + 脚注/尾注浮层**：仅保留同书 `#` 锚点与包内相对路径；外链/`javascript:`/`data:` 一律置空，绝不跳转或加载；脚注/尾注点击就近弹层阅读，可返回原位，进度不丢；CSP 不放松。
- **TXT 编码手动覆盖**：阅读器可切换自动检测 / UTF-8 / GBK / GB18030 / Big5 / UTF-16，选择按本书保存；切错编码不改动原文件，失败回退原显示。
- **本书独立排版落库**：本书排版覆盖随用户数据落库并进入备份，清缓存/换浏览器/换设备不丢、不串书；本机无覆盖时从服务端还原。

### 备份与恢复
- **备份失败可见（SH-BACKUP-001）**：完整备份创建失败（磁盘满/占用/IO 异常）返回人话提示 + 错误码，细节记入日志，不再静默失败。
- **恢复前自动快照（SH-BACKUP-002）**：恢复前自动快照当前库（保留 5 份）；恢复失败/中断自动回滚到快照，主库未被破坏；损坏备份（非 zip/缺 DB/缺 manifest/DB 随机字节/manifest 错配）拒绝覆盖。

### 回归与 CI
- 新增回归脚本 `scripts/regression_v33.py`（R3 根修 + 短期功能后端契约）、`regression_v34.py`（EPUB 内链脚注 / TXT 编码 / 本书排版 / 备份快照，Playwright）、`regression_v35.py`（多账号隔离、加密样本拒绝、旧 schema 迁移回滚、故障注入、PDF.js 无外域核对）。
- Linux 核心回归接入 GitHub Actions（`.github/workflows/ci-linux.yml`）：Ubuntu + Python 3.12，跑零外联审计 `scripts/audit_no_outbound.py`、`py_compile` 与自包含核心回归；保留原 Windows 打包 CI。
- 新错误码 `SH-BOOK-009`、`SH-RULE-001`、`SH-BACKUP-001`、`SH-BACKUP-002` 在 `shuge_errors.py` 单源登记。

### 兼容性与验收
- 旧 schema 自动迁移；旧全局 prefs 迁移到管理员 `uid=1`；既有书库、进度、批注、书签、回收站无需手动处理。
- 本轮截图取自独立临时实例（端口 18808、`/tmp` 临时数据）合成样本书，见 `docs/screenshots/`；v26–v31 回归依赖本机 audit 数据，不在 CI 自动运行，本地全量清单见 README。
- Windows 实机验收（隔离目录、合成书库）确认 README 截图路径 `docs/screenshots/` 原未随绿色包复制，已把 `docs` 加入 `scripts/build-windows.ps1` 复制清单，便携包内 README 的 4 张真实截图不再缺图。

## V2.5.20261230.6（2026-12-30，同版本追加批次）· 设置中心 / 功能开关 / 阅读优化 / 安全根修 / 本机豆包收尾

> 同版本追加批次：版本号沿用 `V2.5.20261230.6`，数据结构仍为 v5；不改变既有离线边界与旧数据兼容口径。

### 设置中心与功能开关
- **设置中心**：分类导航（阅读 / 书架与界面 / 书库与备份 / 局域网与共享 / 本机豆包）、中英文搜索、逐项「恢复默认」、已修改项标记；设置可导出 / 导入 JSON（不含令牌与本机路径）；含界面缩放、主题、减少动效、启动自动扫描、自动备份时机与保留份数、端口、缓存清理、审计入口。
- **功能开关（20 项，默认全开）**：关闭后对应入口、按钮、快捷键与命令面板项立即隐藏，已有数据保留不删；核心阅读、书库基础管理、备份恢复与安全能力不可关闭。
- 阅读排版偏好支持单本书独立排版覆盖（仅存本机，不影响全局设置）。

### 阅读 4 项优化
- **多端进度乐观锁（SH-PROG-003）**：另一台设备已更新进度时不静默覆盖，返回当前进度，阅读器顶部冲突条提示，本地备份队列保留不丢。
- **离线陈旧记录防护（SH-PROG-004）**：比本机旧、或同一时刻进度更低的离线记录不会覆盖本机较新进度。
- **排版保锚点**：批注按章节内字符偏移 + 章节标题 + 前后文窗口定位，改字号 / 重排版 / 双页后仍尽量命中；定位失败提示「原文可能已改动」并可跳转章节。
- **阅读时长防虚高**：闲置 3 分钟暂停计时、后台 / 切出标签页不计入，单次上报时长设上限；文本 / 脚本 / 样式 / JSON 等静态资源在浏览器支持时做 gzip 压缩（>1KB 才压缩）。

### 安全根修
- WAL/FUSE IO 回退与坏连接重建（SH-IO-004）、漫画目录脱敏、resolver 反斜杠处理、OPF 不走正则回退、Host 白名单、非法方法 405 信封、KOSync 限流、设置项长度约束、端口占用处理、封面校验（SH-BOOK-008）、指纹校验、解压预算、PDF 结构校验、日志脱敏等。
- 红队 R1/R2 修复落地，R3 在测。

### 本机豆包控制收尾
- 设置页显式开启写操作、默认只读、令牌显示 / 重置、操作记录与审计入口；配套本机 CLI `scripts/shuge_ctl.py` 与 Doubao 技能 `integrations/doubao-skill/shuge-local/`；仅回环 + 专用本机令牌 + 按批撤销，令牌不出本机。

### 回归与签名状态
- 本轮回归通过（后端接口、畸形输入、边界文件与界面流程；具体计数以 `scripts/regression_v26.py`～`regression_v31.py` 为准）；零外联审计脚本通过，未发现新增出站网络客户端。
- **签名现状**：当前所有发布包与 `星流书阁.exe` 均为未签名（unsigned）。2026-12-30 SignPath Foundation 首次免费开源签名申请未获批（项目刚开源、公开可见度 / 声誉信号不足，非代码质量判断）；暂不提供签名包，积累公开使用与外部反馈后可重申，或改用付费代码签名证书订阅，仓库内 SignPath 政策 / 配置 / 工作流保留备用。

## V2.5.20261230.6（2026-12-30）· 品牌更名「星流书阁」（历史版本）

- 产品中文名由「书阁」统一更名为「星流书阁」，英文显示名采用「Xingliu Shuge」；界面标题、品牌标识、首次向导、设置页、导出页眉、帮助文档、桌面壳、托盘、启动脚本、发布包与签名配置同步更新。
- 桌面程序改为 `星流书阁.exe`，绿色包顶层目录改为 `星流书阁/`，启动/停止脚本改为 `启动星流书阁.bat`、`停止星流书阁.bat`，发布包命名改为 `XingliuShuge-<版本>-windows-portable-*.zip`。
- 重新绘制 192/512/maskable 应用图标与多尺寸 `desktop/shuge.ico`，图案改为「星流书阁」四字；Service Worker 缓存名升到 `shuge-v25-20261230-shell-4`，桌面壳版本号升到 `2.5.0.6`。
- 兼容性：旧数据目录、SQLite 库、`data/`、`_书阁回收站`、浏览器 localStorage/cookie、Python 模块 `shuge_*.py`、`SH-*` 错误码、`X-Shuge-*` 响应头、桌面 ProgID `Shuge.BookFile` 与备份文件名前缀保持不变，已有书库、进度、批注与回收站无需迁移。
- 修复打包脚本根文件白名单漏掉 `shuge_errors.py`、`shuge_offline.py`、`shuge_safety.py` 的问题，确保 v2.8/v2.9 新模块进入 Windows 绿色包。
- 说明：当前发布包与 `星流书阁.exe` 均为未签名（unsigned）；SignPath 首次申请未获批，仓库内的 SignPath 配置与 artifact 说明保留备用，未来重申申请或改用付费证书时再同步更新。

## V2.5.20261230.3（2026-12-30）· 首次启动体验 / 桌面壳品牌化 / 图标修复

> 只改善交付与首次打开体验，不改数据结构（v5）、不改书库与阅读功能、不增加任何联网行为；服务端版本号与 Service Worker 缓存名同步升到 `.3`。

### 0.0 开源与 SignPath Foundation 签名准备（不改变运行功能）
- 项目以 MIT License 公开开源；新增 `SIGNING_POLICY.md`（代码签名政策）、`THIRD_PARTY_NOTICES.md`、`CONTRIBUTING.md`、`SECURITY.md`、`config.example.json`、`.gitignore`、`.gitattributes`。
- 新增 `scripts/build-windows.ps1`（用系统 `csc.exe` 编译 `星流书阁.exe`、从 python.org 下载固定版本 Python 3.12.10 embeddable 运行时并组装白名单暂存目录）与 `scripts/package_release.py`（生成带顶层 `星流书阁/` 目录的确定性 ZIP 和 `SHA256SUMS.txt`）。
- 新增 GitHub Actions：`ci.yml`（语法检查、构建、临时打包）与 `release.yml`（标签 `v*` 自动构建；配置 SignPath 凭据后提交签名请求，仅对 `星流书阁/星流书阁.exe` 做 Authenticode 签名；未配置时明确发布 `unsigned` 包）。
- 新增 `signpath/artifact-configuration.xml` 与 `signpath/README.md`（申请、Slug、Secrets/Variables 与验证步骤）；签名只在 GitHub 托管 CI 中进行，应用运行时仍保持完全离线。
- 修复 `Dockerfile` 缺少 `COPY shuge_qr.py` 导致容器启动 `import shuge_qr` 失败的问题。
- 公开文档脱敏：移除个人书库规模、个人路径、内部报告与未公开文档的引用；补充开源、第三方许可和签名状态说明。

### 0.1 桌面壳更像个正常软件
- `星流书阁.exe` 从 19,968 字节增加到 54,272 字节：嵌入本地图标资源（16/24/32/48/64/128/256 多尺寸 ICO）、版本信息与应用程序清单（`asInvoker`，不请求管理员权限）。
- 资源管理器「属性 → 详细信息」现在能看到：文件说明「星流书阁」、产品名「星流书阁」、公司「星流书阁」、文件版本 `2.5.0.3`、产品版本 `V2.5.20261230.3`、版权信息；不再是空白版本 0.0.0.0 的“三无 exe”。
- 新增 `desktop/app.manifest`、`desktop/shuge.ico`，源码 `desktop/ShugeShell.cs` 同步加入程序集元数据；仍可用系统自带 `csc.exe` 离线重编译。
- 说明：当前发布尚未签名（unsigned；SignPath 免费签名申请于 2026-12-30 未获批，见顶部「同版本追加批次」条目）；嵌入图标与版本信息只能让文件更规范、减少“空白可疑 exe”观感，不能保证去掉下载来源的 SmartScreen 提示。真正的消除仍需代码签名证书并积累信誉。

### 0.2 首次启动文案与引导
- 新增根目录 `首次使用说明.txt`：一步一步写清「解压整个文件夹 → 双击星流书阁.exe → 遇提示点『更多信息 → 仍要运行』→ 首次向导『浏览…』选书库文件夹并点『开始整理我的书架』」，并给出 `启动星流书阁.bat` 备选与卸载方法。
- 全包文档统一为对普通用户更友好的口径：先给操作路径（点哪里），把「个人开发、尚未签名（unsigned；SignPath 申请未获批，见顶部条目）、不是病毒」说清楚；技术说明（.NET WinForms、未签名、源码可重编译）保留在文档后半的诚实边界里，不删不改事实。
- README/使用说明/使用说明书/功能全介绍/用户须知/隐私说明同步更新到 `V2.5.20261230.3`。

### 0.3 顺手修掉的视觉小 bug：应用图标被裁切
- 原 `web/icons/icon-192.png`、`icon-512.png` 里的「星流书阁」二字上下溢出被裁掉（图标本身有 bug，浏览器标签页/PWA 安装/旧桌面壳都受影响）。
- 重新绘制三张图标（深棕底、暖金细描边、上下居中「星流书阁」；`icon-maskable-512.png` 去掉外框并按安全区留白），尺寸严格为 192×192 / 512×512 / 512×512；新的 `desktop/shuge.ico` 也由同一套图形渲染。
- Service Worker 缓存名升为 `shuge-v25-20261230-shell-3`，确保浏览器重新拉取新图标与页面资源。

### 0.4 验收结果
- 新版 `星流书阁.exe` 在独立解压副本 + 独立数据目录 + 独立端口 18791 实跑：通过桌面壳成功拉起本机服务（`/api/health` 200）；读取 `/api/auth/state` 得到 `local_auto=true` 且带 CSRF；通过同源 + CSRF 的 `POST /api/shutdown` 正常退出并关闭端口。
- `readpe`/PowerShell 版本信息核对：FileDescription=星流书阁、ProductName=星流书阁、CompanyName=星流书阁、FileVersion=2.5.0.3、ProductVersion=V2.5.20261230.3、LegalCopyright=Copyright © 2026 星流书阁。
- 三张图标人工目视确认居中完整、无裁切；`desktop/shuge.ico` 含 7 个尺寸帧（16/24/32/48/64/128/256）。
- 全新解压正式包验收：干净配置进入首次向导；包内 `星流书阁.exe` 启动正常；`/api/health` 返回 `V2.5.20261230.3`；`/sw.js` 含 `shuge-v25-20261230-shell-3`；`/icons/icon-192.png` 等 200；临时书库扫描入库正常。
- 数据结构仍为 v5；服务端逻辑除版本号外未改动；旧版本可通过 Git 标签回看或从完整备份恢复。

---

## V2.5.20261230.2（2026-12-30）· 全量深度排障与对抗加固

> 纯加固 / 修 bug 版本，不改变使用方式与数据结构（v5）；历史修复清单与测试明细见本文件后续条目与 Git 提交记录。

### 0.1 安全与权限
- 修复 `_origin_ok()` 放行同主机任意端口 Origin 的绕过（严格 `Origin.netloc == Host`）；`Sec-Fetch-Site` 只允许 `same-origin` / `none`；`/api/local_recover` 不再可被本机其它端口网页跨源触发。
- 收紧备份下载/创建/校验、规则与密码字典、运行日志、入库流水线任务为管理员专用；`/api/setup` 补管理员校验；删除用户清理全部个人表；修改密码作废旧会话；首次运行加锁；登录字段限长；KOSync 比较改常量时间并夹紧数据。
- `read_json()` 只接受 JSON 对象，拒绝 `NaN/Infinity`、非对象、非法/负数 `Content-Length` 与 >80 MB 请求体（400/413 并断开）；递归清洗孤立 UTF-16 代理项；处理线程 120 秒超时；响应写入捕获断连。
- ZIP 解压修复 Windows 盘符相对路径越界（`C:/...`）并加 `commonpath` 校验（tar 同步）；HTML 类 `raw` 改为 `text/plain`；RAR 魔数校验收紧；`Range` 支持后缀范围与 416 正确响应。

### 0.2 接口健壮性
- 修复 `batch / quarantine / restore / rename / epub_merge / annotations / shelves / auto_tag_rules / users / shelves shelf_id / annotations offset` 等畸形 ID 或超大数字导致的 500；`/api/ops/restore` 非法 `ids` 不再落入“全部恢复”。
- 修复 `stats/reading` 对非数值 `goal` 的 500；阅读设置后端白名单清洗 + 完整序列化（避免 20000 字符截断写坏 JSON），前端安全解析 + 清洗（损坏的 `localStorage.shuge_reader` 不再让整页 JS 崩溃）。
- 进度/批注 `NaN` 不再变 100% 已读；批注/书签/转换/导出对不存在或损坏文件返回 400/404；`/api/facets` 与列表对作者/系列首尾空格口径一致。
- FTS 多关键词搜索把筛选后的 `book_ids` 下推到 SQL（≤800 用 `IN`，更多用连接级临时表），修复“先全局 LIMIT 240 再筛选”导致筛选结果漏搜；删除重复 `_like_escape`。

### 0.3 前端交互 / 竞态 / 可访问性
- 修复批注笔记导出按钮、取证报告导出按钮因 `data-fmt` 被筛选点击处理器劫持、切换成书架视图的真实 bug（筛选只匹配 `.chip[data-fmt]` / `.chip[data-status]`）。
- 侧栏/标签/自定义书架/作者系列/总览跳转统一重置格式、状态、批量选择与搜索定时器；不再残留旧筛选造成空列表或隐藏旧书选择。
- 修复 `reloadBooks()` 过期响应覆盖当前视图、`renderView()` 过期 `finally` 改滚动位置、总览关闭后慢响应重新弹窗、搜索/统计/批注/作者/整理中心失败分支覆盖新视图等竞态；总览/弹窗/配对二维码刷新加序号作废在途请求。
- 全局键盘处理增加 `isComposing / 229` 守卫，中文输入法选字回车不再触发 `Ctrl+K` 命令；命令面板加 Tab 焦点陷阱与延迟执行取消。
- 总览格式 pill / 标签等补转义；英文界面跳过用户书架/作者/标签等数据与属性，不再误译；畸形旧规则/空 meta 防御；`sheetAction` 异步错误统一 toast；非管理员整理中心备份/规则 403 降级。

### 0.4 验收结果
- 隔离后端接口对抗 **102/102**；全路由畸形输入 & 多角色权限 fuzz **101 项显式断言全过、3,139 次 HTTP 请求 0 个 5xx/异常**；边界文件与 ZIP 越界 **265/265**；无头 Edge CDP 界面 **48/48（0 控制台错误）**；访客界面流 **8/8**；全部 `.py` 编译通过。
- 版本号统一更新为 `V2.5.20261230.2`，Service Worker 缓存名 `shuge-v25-20261230-shell-2`；正式包与发布记录均已更新，旧版本可通过 Git 标签回看。

---

## V2.5.20261230.1（2026-12-30）· 全维度数字统计 / 体验与视觉打磨 / 性能内化

### 0.1 调研与内化
- 团队针对电子书库、阅读器、笔记批注、媒体库/目录社区/游戏库、启动器/文件管理、生产力/设计/创作等 131 款软件与 12 套设计规范做了体验调研，总结 10 条体验规律、12 项本轮内化与后续方向。
- 依据调研结论，在**不新增任何外网连接、不改变本地优先/绿色版路线**的前提下，重点改造书架的「数字可读性、筛选层级、视觉质感、键盘效率、首屏性能」。

### 0.2 书库所有大类 / 小类数字统计
- 后端 `GET /api/meta`（`_assemble_meta`）扩展计数：`counts` 增加 `notes / authors / series / tags_total / comics / words / ext_status`；`shelves` 每项带实时 `count`；自定义书架判定抽成 `shelf_rule_matches()`，列表与计数完全同源。
- 后端 `GET /api/books` 增加 `facets`：当前视图内「格式 × 状态」交叉分面计数（`fmt` / `fmt_all` / `status` / `status_all` / `base_total`），筛选条所有 chip 与「显示 X 本 / 共 Y 本」使用动态数字；新增 `sort=words`（按字数）。
- 前端侧栏：书架、在读、收藏、批注笔记、作者、系列、压缩包、每个自定义书架、每个标签全部显示真实数量。
- 前端筛选条：新增「格式」「状态」两行标签 + 每个 chip 数字 + 交叉计数 + 清除筛选 + 「全部分类统计」入口；筛选条吸顶（窄屏自动取消）。
- 新增「书库分类总览」弹窗（顶部「总览」按钮 / 筛选条 / `Ctrl+K` 可打开）：6 个 KPI（全部藏书含总字数、在读、已读、未读、收藏、批注）+ 格式比例条 + 4 大类（电子书 / PDF 文档 / 文档·文本 / 漫画）及每个格式小类数字 + 状态与收藏进度条 + 其他大类（作者 / 系列 / 标签 / 压缩包 / 整理中心）+ 作者 Top12 + 系列 Top10 + 全部标签（可滚动）+ 自定义书架；除少数占位项外全部可点击直接跳转对应筛选/视图。
- 作者/系列页增加「共 N 位/个 · 覆盖 X 本次藏书」汇总；我的书架管理列表显示每架藏书数；标签区与总览标签区带数量。

### 0.3 使用体验与视觉打磨（平面设计 / 产品经理视角）
- 视觉：新增统一设计 token（焦点色、阴影层级、骨架色、表面色）；书架背景加极轻的暖金/冷蓝径向环境光；侧栏激活态改为渐变底 + 左侧金线 + 胶囊计数徽标；卡片封面加书脊高光/内描边、悬停浮起与图片轻放大；完成标记/悬浮详情按钮层级重排；列表视图增加格式小标与进度百分比列。
- 首屏与空状态：加载改为 12 卡骨架屏（shimmer，尊重减弱动效）；空状态带图标与明确下一步说明；有筛选时提示清除筛选；toast/弹窗/按钮圆角与阴影统一。
- 键盘与效率：新增完全离线的 `Ctrl+K / ⌘K` 快速操作面板（同时搜操作与当前书架书籍；`↑↓` 选择、`Enter` 执行、`Esc` 关闭；顶部新增可见 `⌘` 按钮）；搜索框新增一键清空；快捷键帮助新增 Ctrl+K 与作者/标签/书架卡片键盘说明；所有新增交互元素补 `role/tabindex/focus-visible`；`prefers-reduced-motion` 关闭动效。

### 0.4 性能优化（可感知与可测量）
- `GET /api/bootstrap` 合并返回「继续阅读」`continue_books` 与 `speed_cpm`：首屏不再发第二次 `/api/continue_reading` 请求，也避免二次整页重渲染；同时补回 `auth.local_auto`，本机自动访问不再误显示退出登录。
- `GET /api/books` 仅对当前分页的 60 本书计算 `remaining_minutes`（原实现每页对全库遍历）；筛选分面一次遍历完成。
- `GET /api/facets` 从「读取全部行 + Python 聚合」改为 SQL `GROUP BY` 聚合（带作者/系列、计数、首个有封面 ID）。
- 图片 `loading=lazy decoding=async`；封面卡增加 `content-visibility:auto`；CSS 动效支持减弱动效。
- 在 2000+ 本规模的隔离测试书库上只读压测（127.0.0.1，单请求 min/avg）：`/api/bootstrap` 约 20–30 ms，`/api/meta` 约 15–25 ms，`/api/books?limit=60` 约 25–40 ms，`/api/facets?type=author` 约 5–20 ms，`/api/books` 首屏 60 本浏览器可交互约 0.8 s（含页面加载）。数据全部来自本机，无外部请求。

### 0.5 国际化与无障碍补全
- `web/i18n.js` 增加本轮统计/总览/快速操作/筛选/空状态/副标题的动态规则与词典，修复英文下副标题只翻译前半句的问题（把精确规则放在旧宽泛规则前）；总览、快速操作面板、筛选条、侧栏新标签均随语言切换。

### 0.6 验收
- 隔离环境（独立 config/data/library，18782 端口）：后端接口验收 **59/59** 项通过；无头浏览器 CDP 界面验收 **58/58** 项通过（0 控制台错误）；覆盖侧栏/筛选条/总览/作者系列/标签/自定义书架/压缩包/批注计数、格式×状态交叉分面、三种总览入口、总览下钻、`Ctrl+K` 搜索与键盘执行、打开书、搜索清空、按字数/作者排序、列表视图进度、批量模式、英文界面新组件、手机窄屏无横向溢出。
- 2000+ 本规模的隔离测试书库（只读 GET）：EPUB / TXT / PDF / MOBI / DOCX 各格式计数、作者/系列数与总字数口径一致，接口延迟见 0.4。

### 0.7 数据结构 / 安全边界
- 数据库结构不变（v5）；仍完全离线、零遥测、无外部请求；仅私网局域网扫码接入策略不变。
- 版本号统一为 `V2.5.20261230.1`（代码 `server.py`、`/api/health`、文档、包名、Service Worker 缓存名 `shuge-v25-20261230-shell-1`）；V2.4.20261230.1 可通过 Git 标签回看。

---

## V2.4.20261230.1（2026-12-30）· 阅读统计 / 搜索进阶 / 导出模板 / 入库流水线 / 书架体验 / 桌面壳 / 国际化无障碍 / PDF 批注与重排 / 扫码接入

### 版本号规则（统一）
- 版本号统一为四段 `大版本.小版本.年月日.小小版本`，当前版本 **`V2.5.20261230.1`**；启动窗口、设置→关于、`/api/health`、`/api/ping`、备份 manifest、文档标题与交付包全部使用同一字符串，不再使用旧写法。

### 0.1 局域网扫码接入（离线，仅私网）
- 新增纯标准库离线二维码模块 `shuge_qr.py`（QR Model 2 / Byte 模式 / 纠错 L / 版本 5 / 37×37 / 106 字节，含 Reed-Solomon 纠错、8 种掩码择优、格式信息 BCH），不调用任何在线二维码接口、不加载外部图片。
- 新增 `POST /api/pair/create`（仅本机管理员、要求已开启局域网共享且监听非 127.0.0.1、要求已检测到局域网 IP）：生成 5 分钟有效、一次性使用的扫码 token，返回局域网 `http://<私网IP>:<端口>/join?t=<token>` 与内嵌 SVG 二维码；`POST /api/pair/revoke` 立即作废；`GET /api/pair/status?t=` 供电脑端轮询接入状态。
- 新增手机打开页面 `GET /join?t=<token>`：只接受私网来源（入口 `_lan_guard`）；校验 token 未用/未过期/未撤销后创建本机会话（管理员=本机用户 id 1；访客=只读系统用户「扫码访客」），写入 `HttpOnly; SameSite=Lax` Cookie 并自动进入书架；重复使用返回 410、过期/撤销/无效返回 404/410，响应带 `Referrer-Policy: no-referrer`；不泄露 token，日志只记录角色与来源 IP。
- 设置 → 局域网诊断新增「手机扫码接入（二维码免密登录）」按钮；弹窗内可选择「我的设备（管理员）/ 访客（只读）」、选择局域网地址、显示二维码+倒计时+等待/已接入/过期状态、复制链接、刷新二维码；关闭弹窗或刷新时自动撤销未使用 token。二维码含一次性接入凭证，不经过互联网。
- 实测：`GET /api/lan/info` 返回 `bind=0.0.0.0`、`lan_urls`、`pair_ready=true`；生成二维码 → 手机 URL 打开 → 设置 Cookie、状态变为 claimed；二次使用 410、撤销后 404、无效 token 404；访客角色自动创建只读用户并可建立会话；界面 CDP 测试二维码弹窗、扫码回执、切换访客、关闭撤销全部通过。

### 0.2 登录输入修复复验
- CDP 真实点击登录页用户名输入框并键入 `admin` 成功（`login.input_editable`），CSS `pointer-events:auto!important; user-select:text!important` 与自动聚焦继续有效；本机访问仍自动免登录，只有局域网其他设备走登录页/扫码接入。

### 0.3 复审补强（本轮一并收口）
- **MOBI 真实样本转 EPUB 实测**：取本机真实 `糖果子弹.mobi`（1.1MB）复制到隔离书库，调用 `POST /api/book/<id>/to_epub` 走内置解析（本机未装 Calibre）成功生成 `_已转换/糖果子弹.epub`（约 92KB，标准 EPUB zip：mimetype/OPF/4 章目录/正文可读），接口返回 `converted_by=builtin` 与「MOBI/AZW3 已尽力转换为可读文本；复杂排版与图片不会保留」提示；AZW3/HUFF-CDIC 仍按原说明由本机 Calibre 兜底。
- **桌面壳文件关联实跑**：备份当前用户注册表扩展名默认值后运行 `星流书阁.exe --register-associations`，确认 `.epub/.txt` 默认值变为 `Shuge.BookFile`、命令为 `"…\星流书阁.exe" "%1"`；再运行 `--unregister-associations` 并恢复原注册表值（已恢复，无残留）。
- **英文界面覆盖审计**：用无头浏览器切到 English 逐页抓取残留中文，补齐阅读统计、快捷键弹窗、模板编辑弹窗、设置弹窗、书架管理、整理中心（概览/重复/体检/回收站/流水线/规则/记录）、扫码弹窗的离线英文文案；剩余中文仅限书名/用户标签/系统访客名示例/代码示例与「中文 / EN」语言按钮文字，属预期用户内容或语言标识；新增局部单位/术语替换规则（数字单位、状态词）并修复替换逻辑。
- **离线/局域网铁律复核**：仍无任何外部网络请求；`PAIR_TOKENS` 仅存内存、5 分钟过期、一次性；扫码页仅私网可达；文档同步更新扫码接入说明与安全须知。

### 0. 离线与局域网铁律
- 服务端只监听 `127.0.0.1`；开启局域网共享后也只接受私网来源（`10/8`、`172.16/12`、`192.168/16`、`127/8`、IPv6 `fc00::/7` / `fe80::/10`），公网 IP 与任何非私网来源一律返回 403；程序代码不发起任何外部网络请求，零遥测。
- 本机访问自动识别为本机管理员免登录（`local_auto`）；登录页增加「关闭局域网共享并回到本机模式」自救按钮与 `POST /api/local_recover`（仅本机同源 JSON 可调用）。修复「登录页无法输入」。
- 设置 → 局域网诊断实时显示本机地址、可用的局域网地址与复制按钮，并注明仅同一 Wi-Fi 可用、不经过互联网；新增 `GET /api/lan/info`（只读本机网卡信息，不联网）。
- 新增本机文件导入 `POST /api/local_import`（限本机、魔数校验），供桌面壳拖拽 / 文件关联 / 命令行导入使用。
- 局域网与本机事件处理沿用「本地闭环、边界校验、零外部依赖」的工程思路并已彻底脱敏，不含任何外部项目代码、名称或设定。

### 1. 阅读统计增强
- `reading_log` 新增 `chars` 字段，进度上报记录本次阅读字符增量；新增阅读速度估算（无记录按 350 字/分钟保守估算）与剩余阅读时间。
- `GET /api/stats/reading` 返回：近 7 天 / 近 30 天每日时长、近 8 周汇总、当前与最长连续阅读天数（streak，按本地自然日）、累计与平均速度、今日目标完成度、在读未读完书籍的预计剩余分钟。
- 新增侧栏「阅读统计」页：连续阅读卡片、每日目标进度与设置、周 / 月视图柱状图切换、最近 8 周摘要、按当前速度估算剩余阅读时间列表（点击卡片直接继续阅读）。
- 书籍详情与跨书列表补充 `remaining_minutes`；新增 `GET /api/continue_reading`。

### 2. 全文搜索进阶
- `shuge_fts.search_multi(include, exclude)`：空格分隔多关键词 AND、`-词` 排除；三个字及以上优先走 FTS5 `MATCH AND/NOT`，不满足或失败自动回退 LIKE AND/NOT 并保留摘要高亮。
- `GET /api/search` 支持 `author` / `tag` / `fmt` / `status` 筛选，返回 `include_terms` / `exclude_terms` 与带剩余时间的书籍结果。
- 搜索页新增作者 / 标签 / 格式 / 状态筛选下拉（作者来自 facets）、搜索历史 chips 与清除按钮、语法提示；暂不做中文近义词。

### 3. 批注导出模板与规则包分享
- 新增 `GET /api/export_templates`、`POST /api/export_templates/save|delete|active`；模板可自定义 Markdown 页眉、HTML 页眉/副标题/页脚、包含字段与六种高亮颜色的显示名，支持变量 `{{book_title}}` / `{{author}}` / `{{count}}` / `{{date}}` 等。
- 单本与跨书的 MD / HTML / CSV 书摘卡导出改用当前启用的模板；默认内置 `classic` 模板；规则包导入/导出支持 `export_templates` 字段，规则包页面可新建、编辑、启用、删除模板。
- 规则包分享为纯 JSON 文件交换：`GET /api/rules/export?name=...`（单个规则包）与 `GET /api/rules/export`（合并 TXT 规则、解压密码字典、非经典导出模板），无中心服务器、无账号。

### 4. 整理中心 · 入库整理流水线
- 新增 `pipeline_jobs` 表与 `GET /api/pipeline/jobs`、`POST /api/pipeline/preview|apply|undo`。
- 选一个来源文件夹（只读，不改原文件）→ 自动解压压缩包（含嵌套，自动尝试密码字典）→ TXT 净化 → TXT / MOBI / AZW3 等转 EPUB（优先本机 Calibre，未装走内置）→ 按模板规范重命名 → 与书库、批内查重并生成报告。
- 预览只写入 `data/pipeline/<job>/out`，不碰书库；应用后移入书库 `_入库整理/<job>/` 并入库；撤销时把入库文件移入书库回收站（可恢复），原文件夹始终不动。
- 修复流水线查重：批内查重改用「净化后正文内容指纹 / 原文件指纹」与标题规范化比对，跨格式（如两份同名 TXT 转成两份 EPUB 后字节不同）也能识别为同一本，并区分「完全相同」与「疑似同一本」。
- 整理中心新增「入库整理」页：来源路径浏览、各步骤开关、重命名模板、预览结果卡片与逐项步骤/查重标记、应用与撤销/放弃按钮、最近任务列表。

### 5. 书架体验与自动标签
- 首页新增「继续阅读」横排卡片（封面/格式、进度百分比、预计剩余时间，点击直达）；列表视图显示阅读进度条；卡片与列表行支持键盘聚焦与 Enter/空格打开。
- 自定义书架升级为多条件：`rules.conditions` 支持状态 / 格式 / 标签 / 作者 / 系列 / 关键词 / 进度 / 有无封面，`match: all|any`；旧单条件书架继续兼容；新建书架弹窗可动态增删条件。
- 新增 `auto_tag_rules` 表与 `GET /api/auto_tag_rules`、`POST /api/auto_tag_rules/save|delete|apply`；按格式或作者（支持通配符）自动加标签，只增不删；扫描结束后自动应用；规则与密码、模板可一起导出 JSON。

### 6. 桌面壳与系统集成（绿色便携，离线替代 Electron/Tauri）
- 新增绿色单文件 `星流书阁.exe`（.NET Framework 4 WinForms，约 20 KB，源码 `desktop/ShugeShell.cs`）：启动 / 复用本机星流书阁服务（隐藏启动 `runtime\python\python.exe server.py --no-browser`），托盘常驻与控制面板（关闭面板最小化到托盘，不占任务栏）；托盘菜单提供打开星流书阁、显示控制面板、导入文件、注册/取消双击文件关联、退出星流书阁（停止本地服务）。
- 支持命令行传入文件路径或拖拽文件到 `星流书阁.exe` 上，经本机 `/api/local_import` 导入；支持 `--register-associations` / `--unregister-associations` 写入当前用户 `HKCU\Software\Classes`（.epub/.txt/.pdf/.mobi/.azw3/.fb2/.cbz/.cbr 等，无需管理员，不改系统级关联）。
- 网页端支持把书籍文件或压缩包拖进窗口任意位置上传入库（`#dropzone` 覆盖层）。
- 说明：当前打包环境完全禁外网且无 Rust/Cargo，不能联网安装 Tauri / Electron 依赖；因此采用系统自带 .NET Framework 编译的绿色小壳，包体更小、不联网、无 Node 运行时。.NET 壳为未签名 exe，部分杀软可能启发式误报；源码随包附带，可自行审阅或用 `csc.exe` 重新编译。

### 7. 国际化与无障碍
- 新增 `web/i18n.js`（完全离线内嵌词典，无外部资源）：侧栏底部「中文 / EN」按钮与设置内语言切换；精确词典 + 正则规则翻译界面静态文案、按钮、placeholder/title/aria-label；跳过书籍正文、书名、引文、用户标签；不翻译书籍内容。
- 无障碍：新增「跳到主内容」跳转链接；侧栏导航、书架卡片、列表行、继续阅读卡片可键盘聚焦（Enter/空格触发）；弹窗具备 `role=dialog` / `aria-modal`、Tab 焦点循环与关闭后焦点恢复；Esc 关闭弹窗/侧栏；`Alt+1~9` 切换页面；`?` 打开快捷键说明；`aria-live` toast；主要按钮补 `aria-label`/`title`。
- 对比度复核并调整次要文字色：正文深色 15.0:1 / 浅色 15.1:1（高于 WCAG AAA 7:1），次要说明文字深色 ≥5.1:1 / 浅色 ≥4.7:1（高于 WCAG AA 4.5:1）；所有可聚焦元素增加 `:focus-visible` 轮廓。

### 8. PDF 批注与文本重排；CBR / MOBI / AZW3
- PDF 阅读器新增真实文本层（pdf.js `getTextContent` + viewport 变换），可直接拖选文字；选中后弹出高亮/下划线与想法工具条，批注 `meta` 记录 `{mode:'pdf_page', page, rects}`（归一化矩形，缩放/重排仍可定位）；页面叠加层绘制高亮与批注 chips，批注面板可跳转并编辑。
- PDF 工具栏新增「文本重排」：逐页抽取文本到 `#r-pdfreflow`（保留页码分隔），支持重排模式选字批注（`meta.mode='pdf_reflow'`）与本书 PDF 批注列表定位；无文本的扫描页明确提示。
- 格式转换：`TOOLS["calibre"]` 探测本机 `ebook-convert`；新增 `POST /api/book/<id>/to_epub`，优先调用本机 Calibre，未安装走内置抽取器（TXT 分章转 EPUB 等）；详情页为 TXT/MOBI/AZW3/PRC/PDB/FB2/DOCX/ODT/RTF/HTML/UMD/MD 等非 EPUB 格式提供「转成 EPUB（内置 / Calibre）」按钮；不捆绑 Calibre。
- CBR 支持已核验：依赖本机 WinRAR 自带 `UnRAR.exe`（自动探测 `C:\Program Files\WinRAR\UnRAR.exe` 与 x86 路径），实测创建 CBR 漫画后扫描、目录解析（2 页）与页面读取（`image/png`）正常；未安装 WinRAR 时目录/页面接口返回明确提示。

### 9. 测试与验收（最终版 V2.5.20261230.1）
- 隔离环境（`%TEMP%` 独立 config/data/library + 端口 18780）最终后端接口测试 **43/43 通过**：版本精确等于 `V2.5.20261230.1`、局域网模式/本机自动免登录、扫描（TXT/EPUB/PDF/MOBI/CBR）、CBR 目录与页面读取、阅读进度与统计 streak/剩余时间/继续阅读、多关键词与排除词搜索、筛选、批注 meta、模板保存启用与 MD/HTML 导出（含自定义页眉/字段/颜色名）、规则包含模板导入导出、自动标签、多条件书架、真实 `糖果子弹.mobi` 经接口内置转 EPUB 并读取目录、TXT 转 EPUB、本机导入、LAN 信息 `pair_ready`、扫码 token 生成/待接入/管理员接入/状态已接入/重复使用 410/访客接入/撤销 404/无效 404/Cookie 与 no-referrer 响应头、流水线预览/应用/撤销与批内查重、备份列表。
- 无头浏览器 CDP 最终界面端到端测试 **35/35 通过**：书架继续阅读、列表进度条、周/月统计、多条件搜索与筛选历史、流水线预览/应用/撤销、模板列表/新建保存、多条件书架、设置 LAN 诊断、扫码弹窗二维码 SVG（版本 5 / 路径尺寸正确）、模拟手机打开扫码 URL 后电脑端显示已接入、切换访客角色、关闭弹窗清理 token、中英切换（书架/设置/整理中心英文断言）、快捷键弹窗、登录页输入框真实点击键入 `admin` 成功、PDF 文本层选字批注/高亮/文本重排、拖拽区/跳过导航、全程 0 控制台错误与未处理异常。
- 另：二维码规范自检（格式信息 BCH、Reed-Solomon 伴随式为 0、反解 Byte 模式文本与输入 URL 完全一致）；文件关联注册/卸载实跑并恢复原注册表；桌面壳命令行导入实测。
- CBR 实机读取测试通过；桌面壳命令行 `--show-panel --import` 导入测试通过（星流书阁隔离库成功入库）。

## V2.3.0.0（2026-12-30）· P0 六项收口：批注锚点 / 查重核对 / 回收站治理 / 章节体检增强 / 每日备份

### 1. 批注定位鲁棒性与章节标题
- 数据库结构升 **v4**：`annotations` 新增 `anchor`（章节内字符偏移）、`anchor_end`、`chapter_title`；旧库启动自动 ALTER 迁移，旧批注保留并按「原文 + 前后文」回退定位。
- 新增/编辑批注时保存章节内字符偏移与章节标题；定位顺序改为：**字符偏移精确命中 → 锚点 ±300 字窗口 → 原文 + 前后文**，EPUB 改字号 / 重新排版 / 双页后仍能定位。
- 批注面板与跨书「批注笔记」优先显示章节标题（如「第一章 开端」），旧数据无标题时回退「第 N 章」；导出 MD / CSV / HTML 书摘卡同步使用章节标题。
- 当前章节中定位失败的批注卡片标出 **「原文可能已改动」**，点击仍可跳转到该批注所在章节；跨书定位携带锚点，失败时提示「原文可能已改动，已定位到该批注所在章节」。

### 2. 疑似重复的人工核对增强
- 新增 `GET /api/dupes/compare?ids=...` 与「逐本对比」弹窗：并排显示各本格式/大小/章节数/字数/状态/标签/目录（前 48 章）/首章摘要，标出建议保留项。
- 跨格式（如 EPUB vs TXT）内容指纹不同时，分组与对比弹窗明确提示 **「疑似同一本（跨格式）」**，只作提示、不判定「内容完全相同」。
- 「一键处理内容完全相同」改为 **二次预览确认弹窗**：逐组列出保留本与移入回收站的文件名/大小，勾选确认后才执行（仍走合并保护，可在回收站恢复）。

### 3. 回收站治理（重复文件不直接进文件系统垃圾）
- 回收站列表显示每项大小与磁盘文件是否仍存在；新增 **「查看所在位置」**（仅本机单机/回环可用，调用资源管理器定位）。
- 新增 **「彻底清理回收站」**：必须二次确认，并勾选「我已了解不可恢复」才执行；同时删除 `_书阁回收站` 文件、quarantine 记录及对应隐藏书目的进度/标签/批注/书签并清理空目录。默认仍不自动清空。

### 4. 章节体检增强
- **EPUB 目录与 spine 对照**：报告「目录有但文件缺失 / 不在正文中」和「有正文但目录漏掉的章节（≥100 字）」，列出标题、路径、章节位置与字数，并扣分/给修复建议。
- **TXT 分章规则自动推荐**：检测文首目录行密度、编号样式与正文命中数，给出预设建议与理由，体检弹窗支持 **「一键切换」**（保存规则并刷新章数；修复此前切换规则后书目章节数未同步更新的问题）。
- **常见乱码模式识别**：新增「锟斤拷」「烫烫烫」「Ã¤」「â€」「ï»¿」及连续 UTF-8 错当 GBK 解码特征字检测，体检显示处数、示例与类型并计入评分。

### 5. 自动备份定时化 + 恢复前校验
- 设置新增 **「每天首次启动自动完整备份」** 开关（配置项 `auto_backup_daily`，默认关）；当天首次启动生成 `data/backups/full/shuge-daily-日期.zip`，最多保留最近 14 份自动备份（手动备份不自动清理），同日重复启动不重复备份。
- 新增 `POST /api/backup/validate` 与恢复前强制校验：zip 合法性、`data/library.db` 存在、`manifest.app` 校验、临时库 `PRAGMA integrity_check`、数据结构版本不得高于当前程序（旧版本给兼容提示）；校验失败拒绝覆盖。
- 备份列表显示完整日期时间、大小，并标记「每日自动」；恢复按钮改为「先校验再恢复」，确认框展示 integrity_check 与版本兼容结果。

### 6. 版本与验证
- `VERSION = "V2.3.0.0"`，`SCHEMA_VERSION = 4`，Service Worker 缓存 `shuge-v230-shell-1`；文档同步为 V2.3.0.0。
- 测试：隔离数据目录下后端 API 27 项全部通过（批注锚点/旧数据回退、EPUB 目录对照、TXT 乱码与规则推荐/一键切换、查重对比与跨格式提示、回收站确认/清理、备份校验/坏包/高版本拒绝、每日自动备份同日只建一次）；无头浏览器 UI 冒烟通过（0 控制台错误、0 横向溢出，逐本对比/二次预览/回收站弹窗/批注标题与失败提示/设置自动备份均可见）。

## V2.2.0.0（2026-12-30）· 极大程度扩充格式支持（阅读 / 漫画 / 压缩包）

### 新增文本文档类格式（内置直接阅读，统一走 TXT 阅读通道，排版/批注/书签/朗读/书内搜索/章节体检全部可用）
- **MD / Markdown**：自动去掉标题 `#` 标记便于分章。
- **FB2**：解析 XML，提取书名/作者/系列/简介与章节正文。
- **HTML / HTM / XHTML**：自动识别 `<meta charset>`，跳过脚本/样式，按标题与段落提取正文与 `<title>`。
- **DOCX / DOCM**：解包读取 `word/document.xml`（标题样式、段落、换行、表格单元格）与 `docProps/core.xml`（书名/作者）。
- **ODT**：解析 `content.xml` 标题/段落与 `meta.xml` 元数据。
- **RTF**：解析控制字、`\uN` Unicode 与 `\'hh` 多编码转义（支持 `\ansicpg`，中文 GBK 等），跳过字体表/样式表/图片/域指令。
- **UMD**：读取文件头书名/作者，启发式扫描并 zlib 解压文本块（自动识别 UTF-8/GBK/UTF-16）。
- **MOBI / PRC / PDB / AZW / AZW3**：解析 PalmDB 记录表、PalmDOC 头、MOBI 头编码（UTF-8/CP1252）、EXTH 元数据（书名/作者/出版社/简介），支持未压缩与 PalmDOC 压缩文本；AZW3 支持 EXTH 121 指向的 KF8 边界主文本（尽力）；**DRM 加密文件明确拒绝并说明**，HUFF/CDIC 压缩可交本机 Calibre 兜底。
- **DOC（Word 97-2003）**：UTF-16LE 文本片段尽力提取（附提示：可能偶有乱码，建议转 DOCX）；本机有 LibreOffice/Calibre 时优先精准转换。
- **LIT / LRF / TCR / SNB / PML** 及解析失败的其他格式：若本机装有 Calibre（`ebook-convert`）或 LibreOffice（`soffice`）则自动离线转换后阅读；未安装时给出中文原因与安装建议，阅读器显示具体原因并保留「用系统程序打开 / 在文件夹中显示」。

### 新增漫画支持
- **CBZ / CBT**（内置）、**CBR**（本机 UnRAR，自动尝试文件名密码/密码字典/`123` 等，第一页作封面）、**CB7**（本机有 7-Zip 时解压到 `data/comic_cache` 后逐页读取；无则明确提示）；图片页自然排序（page2 在 page10 前），自动识别 jfif/avif/tif。

### 新增压缩包支持
- **TAR / TAR.GZ / TGZ / TAR.BZ2 / TBZ2 / TAR.XZ / TXZ / GZ / BZ2 / XZ** 全部使用 Python 标准库预览与解压（防目录穿越、防符号链接、带文件数/总大小安全上限）；单文件 GZ/BZ2/XZ 解出原文件；嵌套压缩包递归展开兼容 `foo.tar.gz` 等复合扩展名。

### 联动扩展（所有新格式真正接入各模块）
- 扫描：自动读取新格式内嵌书名/作者/出版社/语言/简介、统计章节与字数；**升级后重复整理书库会把旧版归入「其他」的新格式自动重新解析上架**。
- 阅读器：移除旧版 MOBI/AZW3 拦截；`/api/book/{id}/toc` 遇到无法解析格式返回 `kind:"ext"+message`，前端展示具体原因与建议；非 TXT 文本格式统一返回 `kind:"txt"` 复用阅读/批注/TTS。
- 全文检索（FTS）：索引与状态统计覆盖 EPUB 与全部文本文档类格式（`FTS_EXTS`）。
- 书内搜索 / 章节体检 / 导出 TXT / 重命名 / 上传 / 只读分享链接 / 去重格式优先分：同步支持全部新格式；分享页漫画复用 `kind:"cbz"`。
- 上传：扩展允许扩展名与魔数校验（DOCX/ODT/CBZ/PK 头、RAR/CBR、7Z/CB7、GZ/BZ2/XZ、PDF 等），坏文件拦截。
- 书架：格式筛选 chips **按书库实际存在的格式动态生成**；卡片副标题与格式标签扩展；漫画卡直接显示第一页封面；上传 `accept` 扩展。
- 新文件 `shuge_formats.py`（纯标准库解析层，不联网、不写用户书库）；版本号升为 **V2.2.0.0**，Service Worker 缓存名 `shuge-v220-shell-1`。
- 文档同步：`功能全介绍.md` 新增《格式支持总表》；`使用说明书.md`、`使用说明.md`、`README.md`、`README_EN.md`、`用户须知.md`、`隐私说明.md` 全部更新。
- 测试：解析器单元测试 12 项、API 集成测试 51 项、UI 冒烟 22 项全部通过（含 CBZ/CBT/CBR 逐页、TAR 系列与单文件压缩、嵌套 ZIP+TAR.GZ、新格式 FTS 命中、上传魔数、DOCX/CBR 分享）。

## V2.1.1.0（2026-12-30）· 版本号四段化 / 彻底离线 / 局域网共享安全收紧

### 版本号
- 版本号统一为四段式 **`V大.小.YYYYMMDD.修订`**：`VERSION = "V2.1.1.0"`；启动窗口、设置→关于、`/api/ping`、`/api/health`、备份 manifest、文档标题与全部文档统一为四段格式。

### 彻底离线（不发起任何外部网络请求）
- **移除「联网补全信息（Google Books）」**：删除 EPUB 编辑器里的联网查询区块与前端处理逻辑；`/api/book/{id}/scrape`、`/api/book/{id}/scrape_apply` 固定返回 403（星流书阁不联网），不再发起任何外部请求。
- **移除阅读器「查词」**：选中文字工具条去掉有道词典外链按钮。
- **移除外部 IP 探测**：`shuge_auth.lan_urls` 不再 `connect(("8.8.8.8", 80))`，改为只枚举本机网卡/主机名的私网 IPv4 地址，不发任何外部数据包。
- 代码审计：除本机 `127.0.0.1` 端口探测外，服务端与前端不再有任何 `http(s)` 外部请求 / 外部打开链接；PDF 阅读器 pdf.js 及全部图标本地加载。

### 局域网共享（替代原「共享模式」命名与说明）
- 界面/文档更名为「**局域网共享（手机 / 平板访问，仅限同一 Wi-Fi）**」；明确：只允许电脑 → 手机/平板/同一 Wi-Fi 下电脑的局域网访问；**不连互联网、不做端口映射、非常不推荐公网暴露**。
- **服务端入口硬限制**：共享模式下只接受本机回环与 RFC1918 私网来源 IP（10/8、172.16/12、192.168/16、169.254/16，IPv6 ULA/链路本地），公网 IP（含 100.64/10 运营商 NAT 段）一律 403；Host 校验同步收紧为同一套私网白名单（不再用宽泛的 `is_private`）。
- 侧栏「设置 / 共享 / 备份」→「设置 / 局域网 / 备份」；设置面板、登录页、分享弹窗文案全部改为局域网限定说明。
- 删除 `deploy/Caddyfile`（公网 HTTPS 反代示例）；`deploy/SHARE.md` 重写为纯局域网共享说明（明确不支持 Tailscale / frp / 反代等公网方案）。
- Docker：`docker-compose.yml` 默认端口只映射到宿主机 `127.0.0.1:8765:8765`；容器内绑定 `0.0.0.0` 时仍受私网来源白名单保护。
- Service Worker 缓存名更新为 `shuge-v211-shell-1`。

### 文档
- 同步更新 `README.md`、`README_EN.md`、`使用说明书.md`、`功能全介绍.md`、`用户须知.md`、`隐私说明.md`、`使用说明.md`、`deploy/SHARE.md`：完全离线声明、局域网共享使用与安全边界、版本号四段格式。

## V2.1.0.0（2026-12-30）· 批注笔记 / 全文搜索分组 / 整理中心 2.0 / 疑似重复方案 / 章节体检

### 新功能
- **批注笔记（跨书汇总）**：侧栏新增「批注笔记」页面——按书分组展示所有批注，统计条数/想法数/书数，支持搜索原文或想法、「只看有想法」、编辑想法与颜色、删除、定位原文、打开阅读。
- **书摘卡片 HTML 导出**：单本、阅读器批注面板、批注笔记页均可导出离线自包含的 HTML 书摘卡（纸张质感排版、颜色条、原文/想法/章节/进度/日期，可打印）；批注笔记页支持按当前搜索/筛选导出全部为 HTML / Markdown / CSV / JSON。
- **全文搜索分组**：`/api/search` 返回按书分组的命中（`groups`、`total_hit_books`），支持 `fmt` / `status` 过滤；搜索页按书展示命中次数与高亮片段，可切换「全部 / 书名作者 / 正文命中」。
- **整理中心 2.0**：重做为六个标签页——概览与统计、疑似重复、书库体检、回收站、规则与密码、整理记录；运行日志可查看最新 200 行。
- **疑似重复书籍处理方案**：多信号分组——`content`（内容指纹相同）、`exact`（同名/去符号）、`core`（去「精校/完整版/完结/精校版」等修饰后的核心书名）、`similar`（书名相似度 ≥90%，同作者 ≥84%；分桶限制防误报；不剥离上下册/卷号）；每组给出建议保留项与可读理由；支持单选任意本保留、按组忽略 / 恢复提示（新表 `dupe_ignore`）、一键处理内容完全相同的组。
- **重复合并保护数据**：保留时自动合并被清理本的标签（去重）、阅读状态/进度、批注（改挂保留本）、书签；被清理本进入 `_书阁回收站` 可恢复；整理记录写明合并数量。
- **章节体检**：TXT / EPUB 详情新增「章节体检」——重复标题、缺号、编号倒序、过短章节（<200 字）、空章节、乱码替换符、疑似广告/网址行；输出 0–100 健康分、等级、结论与处理建议（只读不改文件）。
- **书库体检**：`/api/curate/overview` 增加 health 统计（缺失/残缺/无封面/过小/无作者/回收站/索引等）与缺失文件、过小文件、无作者、无封面样本列表；界面在「整理中心 → 书库体检」展示并可跳转处理。
- **文档集**：新增 `使用说明书.md`（详细步骤）、`功能全介绍.md`（全功能清单）、`用户须知.md`（使用前必读）。

### 修复与改进
- **扫描稳定 ID 修复**：此前两份内容完全相同的文件并存时，第二份会被当作「改名后的旧记录」覆盖第一份的 relpath，导致书架只显示一份；现仅当原记录已不在当前文件集合中（文件被移动/改名/不见）时才继承内容指纹，相同内容的多份文件各自独立入库、可被查重识别。
- **重复合并**：`/api/dupes/merge` 增加数据迁移与更清晰的错误提示（保留本不存在时提示刷新）；操作日志记录合并标签/批注/书签数量。
- **重复判定误报防护**：去掉核心书名里的「上册/下册/第 N 卷」剥离，避免把同一系列不同卷误判为重复。
- 书籍详情批注导出与阅读器批注面板新增「书摘卡片 HTML」按钮。
- Service Worker 缓存名更新为 `shuge-v21-shell-1`，避免旧外壳缓存。
- 数据库结构升级到 v3（新增 `dupe_ignore` 表）；旧库自动迁移。
- 补全 API 测试：新增接口 58 项全 PASS（章节体检、批注全局/编辑/导出、搜索分组/过滤、疑似重复四类/忽略/恢复/合并数据迁移/回收站恢复、书库体检、CSRF/Content-Type 校验）；浏览器 UI 实测批注笔记（查看、编辑保存、搜索）、全文搜索分组、整理中心重复/体检页、章节体检弹窗、忽略/恢复、移动端无溢出。

## V2.0.0.0（2026-12-30）· 全面升级：给别人用 + 小说文件处理 + 阅读沉淀

### P0 产品化底座（报告 P0-1 ~ P0-8）
- **去个人化与配置外置**：移除写死的个人书库路径；新增 `--port / --library / --host / --data-dir / --config` 参数与环境变量；配置与数据、书库三者分离。
- **首次运行向导**：无书库时引导选文件夹并自动扫描；支持随时更换书库（旧索引先自动备份）。
- **免 Python 分发包**：继续内置 Python embeddable；`停止星流书阁.bat` 改为读取 `data/runtime.json` 的 PID/端口（不再写死 8765）；日志写到 `data/logs/shuge.log`。
- **数据防丢**：扫描软删除（`missing` 标记）；新增内容指纹（`fp`）实现**稳定 ID**——文件改名/移动后仍能继承进度、标签、书签、批注；删除/损坏不再硬删记录。
- **备份 / 恢复 / 迁移**：`PRAGMA user_version`（v2 schema 自动迁移，迁移前备份）；数据库自动备份；新增完整备份 zip（数据库+封面+配置+密码字典）创建/下载/恢复。
- **安全基线**：Host 校验（本机/共享模式私网地址）；POST 校验 Origin、Sec-Fetch-Site、Content-Type（application/json）、CSRF Token；安全响应头（nosniff、Referrer-Policy、X-Frame-Options、CSP）；`/api/shutdown`、`/api/open`、`/api/reveal` 仅本机单机模式可用；解压限制文件数（20000）与总大小（4GB）；日志文件。
- **健壮性与依赖降级**：支持 WinRAR / UnRAR / **7-Zip**；缺失时给出明确提示；端口自动顺延；`/api/health` 健康检查。
- **对外文档与合规**：新增 `README.md`、`隐私说明.md`、`CHANGELOG.md`、`LICENSE`（MIT）、`README_EN.md`、`规则包示例.json`；重写 `使用说明.md`。

### P1 日常好用（报告 P1-1 ~ P1-8）
- **数据模型 v2**：新增 `users / sessions / user_book_state / annotations / reader_settings / shelves / book_rules / reading_log / share_links / op_log / quarantine`；旧数据无损迁移到 user_id=1；阅读设置从 localStorage 升级为服务端同步。
- **账号与共享模式**：本机单机免登录；设置里显式开启共享模式（创建管理员、无默认口令、scrypt 哈希、HttpOnly 会话、登录限流、0.0.0.0 提示与局域网地址）；管理员可创建普通用户/访客（只读）/管理员并管理密码；访客只读。
- **批注与笔记**：阅读器选中文字 → 5 色高亮/下划线/写想法；按章保存（原文+前后文锚点+进度）；批注面板跳转原文、编辑想法、删除；导出 Markdown / CSV / JSON；书签支持备注。
- **阅读器升级**：书内搜索 + 全书搜索并定位原文；服务端阅读设置；触屏左右滑动翻章；**内置 pdf.js PDF 阅读器**（翻页、页码进度、缩放、夜间模式）；TXT 分章规则可视化编辑/预设/预览/保存/恢复默认；MOBI/AZW3 引导。
- **书库管理 2.0**：所有格式可编辑书架显示信息；EPUB 编辑器（元数据/封面/查找替换/检查修复/联网补全/备份恢复）；作者与系列浏览页；自定义「我的书架」（状态/格式/标签/关键词规则）；批量操作；重复合并移入回收站可恢复。
- **搜索与性能**：SQLite FTS5 trigram 全文索引（后台线程、可开关、进度显示、继续/重建/清空）；服务端分页（滚动自动加载，每页 60）、服务端筛选/排序/搜索；`/api/books`、`/api/search`、`/api/facets`、`/api/meta`；可支撑万本级别书库。
- **移动端 + PWA + 上传**：`manifest.webmanifest` + 图标 + Service Worker（应用外壳缓存）；移动端样式优化；浏览器上传（多文件、进度提示、扩展名与文件头校验、600MB 上限）。
- **OPDS 1.2**：`/opds` 导航/全部/最近/作者/系列/搜索/下载；共享模式用 Basic 认证；附 OpenSearch 描述。

### P2 生态与差异化（报告 P2-1 ~ P2-8）
1. **KOSync**：实现 `/kosync/users/create|auth`、`/kosync/syncs/progress`（PUT/POST/GET），可给 KOReader 同步进度。
2. **整理中心 2.0**：密码字典（可编辑）与规则包密码；压缩包嵌套树状预览；残缺 EPUB 取证报告（Markdown/CSV）；EPUB 体检与自动修复；重复合并永久化到回收站；批量规范化重命名（预览+应用）；回收站/隔离区可恢复；操作日志。
3. **规则包体系**：JSON 规则包（TXT 分章规则、密码、导出模板字段）导入/删除，可在「整理中心」管理。
4. **部署与远程**：`Dockerfile`、`docker-compose.yml`、`deploy/Caddyfile`、`deploy/SHARE.md`（Tailscale 远程访问指引）；`/api/health`；自动备份。
5. **阅读增强**：系统语音朗读（TTS，自动续章）；选中文字查词（跳有道词典，明示联网）；CBZ 漫画逐页阅读；双页模式；阅读统计与每日目标。
6. **协作与分享**：只读分享链接（单本书、有效期、可撤销、独立分享页）；共享库多账号（管理员/普通/访客）；家庭共享。
7. **桌面壳与商店**：按报告建议**继续后置**（便携 zip + 启动器已稳定，暂不做 Electron/Tauri 壳）。
8. **国际化与无障碍**：提供英文快速上手 `README_EN.md`；`focus-visible` 键盘焦点样式、键盘快捷键（← → 翻章、`/` 聚焦搜索、Esc 关闭）、必要 `title` 提示；**界面保持中文优先，未做全量英文 UI**（如实标注为未完成项）。

### 小说文件处理专项（新增）
- EPUB 体检 / 自动修复（mimetype、container、OPF、manifest 失效项、spine、nav/NCX 生成）
- EPUB 合并（多卷合一）/ 拆分（章节范围或每卷章数）
- TXT 净化（去网址/广告行、压缩空行、去连续重复段落，自动备份）
- TXT 转 EPUB（按分章规则生成标准 EPUB3）
- 批量替换正文（多本 EPUB / TXT，预览→应用→自动备份）
- 按模板规范化重命名文件（预览、冲突跳过）
- 残缺 EPUB 取证（可恢复条目与是否有正文判断，导出报告）
- 嵌套压缩包树状预览、密码字典、7-Zip 支持、解压安全上限
- 重复书合并到回收站、回收站恢复、操作记录

### V1.0.0.0（前序版本）
- 本地 EPUB/TXT/PDF 阅读器、书架/搜索/筛选、标签与书签、压缩包一键解压、整理中心（统计/重复/残缺/书单导出）、EPUB 编辑与标签管理、首次向导、便携 Python 分享包、安全 Host/Origin 校验。