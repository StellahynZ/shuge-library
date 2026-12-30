# -*- coding: utf-8 -*-
"""星流书阁 · 统一错误目录（单源）。

规范：
- 每个错误码唯一：SH-<领域>-<3位序号>。
- 每条包含：code / http / dev（给开发者：含义与触发条件） / message（给普通读者：短文案） /
  action（用户下一步） / retryable（是否可重试） / log（是否记日志）。
- 服务端响应统一附带 code + message + rid（请求编号），日志用 code + rid 定位；不向用户泄露堆栈/SQL/异常原文。
- 前端用 /api/errors/catalog 或内置兜底表，把 code 以小字附在人话后面，可复制给开发者。
"""
import time
import uuid

# 领域前缀：AUTH 登录与会话 / LAN 局域网边界 / ORIGIN 来源 / CSRF / RATE 限流 / BOOK 书籍 / UPLOAD 上传 /
# OFFLINE 手机离线 / NET 网络 / IO 文件 / SEARCH 搜索 / VALIDATION 输入校验 / TASK 后台任务 / STORAGE 存储 / PORT 端口 / SYSTEM 系统
C = []


def _add(code, http, dev, message, action, retryable=False, log=True):
    C.append({"code": code, "http": http, "dev": dev, "message": message,
              "action": action, "retryable": bool(retryable), "log": bool(log)})


# ---------- AUTH ----------
_add("SH-AUTH-001", 401, "未登录 / 会话 Cookie 缺失或失效", "登录状态已过期，请重新登录", "点“确定”回到登录页重新输入账号密码", False, True)
_add("SH-AUTH-002", 401, "用户名或密码错误（登录接口）", "账号或密码不对，请再试一次", "检查用户名和密码是否输错（注意大小写）", False, True)
_add("SH-AUTH-003", 403, "权限不足：当前角色不是管理员", "这个操作需要管理员账号", "请用管理员账号登录后再操作", False, True)
_add("SH-AUTH-004", 403, "访客（只读）账号尝试写操作", "访客账号只能看书，不能修改", "如需修改，请换成管理员或普通用户账号", False, False)
_add("SH-AUTH-005", 401, "需要登录才能访问该接口", "请先登录星流书阁", "在登录页输入账号密码", False, True)
_add("SH-AUTH-006", 400, "首次创建管理员：用户名/密码不符合规则", "用户名或密码不符合要求（至少 4 位）", "换一个更长的用户名或密码", False, False)
_add("SH-AUTH-007", 409, "首次创建管理员：管理员已存在", "星流书阁已经创建过管理员账号", "直接登录即可", False, False)
_add("SH-AUTH-008", 400, "修改密码：旧密码错误或新密码过短", "原密码不对，或新密码太短（至少 4 位）", "重新输入原密码和新密码", False, False)
_add("SH-AUTH-009", 409, "KOSync 同步账号用户名已存在", "这个同步账号已经有人用了", "换一个用户名再试", False, False)
_add("SH-AUTH-010", 400, "KOSync 建号参数非法（用户名/密码长度或字符集不符）", "用户名或密码格式不符合要求", "用户名用 4–40 位字母/数字/._-，密码至少 4 位", False, False)

# ---------- LAN ----------
_add("SH-LAN-001", 403, "_lan_guard 拒绝：来源 IP 不是私网/回环（公网地址被拒）", "为保护你的书库，只有同一 Wi-Fi / 家庭网络里的设备能访问", "把手机和电脑连到同一个 Wi-Fi，不要用流量访问", False, True)
_add("SH-LAN-002", 403, "_host_ok 拒绝：Host 头不在允许列表（DNS 重绑定防护）", "这个网址不被星流书阁信任", "请用星流书阁窗口里显示的地址访问", False, True)
_add("SH-LAN-003", 403, "局域网共享未开启时从非本机访问", "电脑上没有开启“手机访问”", "在电脑上的星流书阁窗口里打开“手机访问”，或扫码接入", False, True)
_add("SH-LAN-004", 403, "扫码 token 无效/过期/已用（pair token 校验失败）", "这个二维码已过期或已经用过了", "在电脑上重新点“手机扫码接入”刷新二维码再扫", False, False)
_add("SH-LAN-005", 403, "配对会话已撤销或重启失效", "手机接入已失效", "重新扫一次电脑上的二维码", False, False)
_add("SH-LAN-006", 403, "仅允许本机执行的操作被远程调用（选择文件夹/本机自救等）", "这个操作只能在星流书阁所在的电脑上做", "请到电脑上操作", False, True)

# ---------- ORIGIN / CSRF ----------
_add("SH-ORIGIN-001", 403, "_origin_ok 拒绝：Origin 为 null（file:///content:// 页面直连）或非法", "出于安全考虑，这个来源的请求被拦下了", "请通过星流书阁的正常网址操作，不要用保存到本地的页面直接写数据", False, True)
_add("SH-ORIGIN-002", 403, "跨站请求：Sec-Fetch-Site 不是 same-origin/none", "请求来源不是星流书阁页面，已被拦截", "刷新星流书阁页面后再试", False, True)
_add("SH-CSRF-001", 403, "缺少或错误的 X-CSRF-Token", "页面已过期，请刷新后再试", "按 F5（手机下拉刷新）后重试", True, True)
_add("SH-CSRF-002", 415, "Content-Type 不是 application/json（写接口要求 JSON）", "请求格式不正确", "刷新页面后重试", False, False)
_add("SH-RATE-001", 429, "请求频率超限（限流中间件）", "操作太频繁了，休息一下再试", "等几秒钟再点一次", True, True)

# ---------- AI / 本机豆包自动化控制 ----------
_add("SH-AI-001", 401, "/api/assistant/* 缺少 X-Assistant-Token / Bearer 令牌，或令牌与 data/assistant_token 不一致", "本机自动化令牌不正确或已缺失", "在星流书阁设置里查看本机豆包控制开关与令牌；令牌重置后请同步更新到自动化工具", False, True)
_add("SH-AI-002", 403, "/api/assistant/* 来源 IP 不是回环地址（127.0.0.1/::1），被拒绝", "这个接口只允许在星流书阁所在的本机调用", "请在运行星流书阁的这台电脑上调用，不要从手机或别的电脑连接", False, True)
_add("SH-AI-003", 403, "本机豆包控制功能整体未启用（assistant_enabled 关闭）", "本机豆包整理书库的功能没有打开", "到星流书阁设置里开启「允许本机豆包整理书库」", False, False)
_add("SH-AI-004", 403, "只读模式下尝试写操作（开关未打开，写权限默认关闭）", "当前是只读模式，不能修改书库", "到星流书阁设置里显式开启「允许本机豆包整理书库」后再做修改类操作", False, False)
_add("SH-AI-005", 429, "本机豆包接口调用频率超限（默认 60 次/分钟）", "自动化调用太频繁了，休息一下再试", "放慢调用节奏，等几秒后再继续", True, True)
_add("SH-AI-006", 400, "本机豆包请求体过大或批量条目超过上限（单批 ≤200 项 / 请求体 ≤16KB）", "一次要处理的内容太多了", "拆成更小的批次，每批不超过 200 项", False, False)
_add("SH-AI-007", 400, "本机豆包写操作参数非法（book_id / 标签 / 状态 / 书架名等校验失败）", "操作参数不符合要求", "检查书籍编号、标签和状态取值后重试", False, False)
_add("SH-AI-008", 404, "本机豆包操作目标书籍或书架不存在（已删除/被移动/编号错误）", "找不到要操作的书或书架", "先搜索确认书还在书架上，书架编号以列表返回为准", False, False)
_add("SH-AI-009", 409, "撤销失败：没有可撤销的最近批次，或批次已被清理/失效", "没有可以撤销的修改记录", "新建一批修改后再撤销；重启后仅保留最近一批可撤销", False, False)
_add("SH-AI-010", 403, "/api/assistant/* 携带了非法 / null 跨站 Origin，被拒绝", "请求来源不是星流书阁本机页面，已被拦截", "自动化工具不要带浏览器 Origin 头；浏览器页面请走正常星流书阁界面", False, True)

# ---------- VALIDATION ----------
_add("SH-VALIDATION-001", 400, "请求体不是合法 JSON 对象或 JSON 常量非法", "发过来的内容看不懂，请求已取消", "刷新页面后重试", False, False)
_add("SH-VALIDATION-002", 400, "Content-Length 非法 / 负数", "请求内容长度不对", "刷新页面后重试", False, False)
_add("SH-VALIDATION-003", 400, "数值/时间/枚举等字段校验失败", "填写的内容不符合要求，请检查一下", "按提示修正后重试", False, False)
_add("SH-VALIDATION-004", 413, "请求体超过接口上限", "文件或内容太大了", "换小一点的文件或分成几步操作", False, False)
_add("SH-VALIDATION-005", 400, "缺少必填参数", "缺少必要的信息", "回到上一步重新填写", False, False)

# ---------- CALIBRE（Calibre 只读导入 / 迁移） ----------
_add("SH-CALIBRE-001", 400, "Calibre 库路径为空 / 相对路径 / 超长 / 不是绝对路径", "请填写 Calibre 书库的完整文件夹路径", "把 Calibre 库在电脑上的完整目录地址复制到输入框（从盘符或 / 开始）", False, True)
_add("SH-CALIBRE-002", 400, "路径不是真实目录，或 metadata.db 不存在 / 不可读（损坏 / 被符号链接指向库外）", "这个文件夹不是有效的 Calibre 书库", "确认打开的是 Calibre 书库目录（里面有 metadata.db）；文件未被移动或加密", False, True)
_add("SH-CALIBRE-003", 400, "源文件 / 封面 / 中间目录存在路径穿越、绝对路径或指向库外的符号链接，已跳过", "这本书的文件路径不安全，已跳过", "检查 Calibre 库里是否有软链或改名异常的条目；其余书不受影响", False, True)
_add("SH-CALIBRE-004", 413, "导入批次超限：书数 / 总字节 / 单文件 / 封面大小超过安全上限", "这批书太大了，一次导入不了", "分批缩小数量或先去掉过大的文件后再试；单本 ≤600MB，单批 ≤500 本 / 2GB", False, False)
_add("SH-CALIBRE-005", 404, "撤销批次不存在 / 已撤销 / 记录已被清理", "找不到要撤销的导入批次", "批次可能已撤销或已被清理；重启后仅保留最近若干批", False, False)
_add("SH-CALIBRE-006", 500, "导入单本失败（复制 / 入库 / 封面读取异常），不影响其他书；临时文件已清理", "有一本书没能导入，其余已完成", "查看结果报告里的失败原因；必要时重新导入这一本", True, True)
_add("SH-CALIBRE-007", 400, "封面文件不是合法图片（魔数不符）或超过 20MB，已跳过封面", "这本书的封面无法使用，已跳过封面导入", "不影响正文导入；可在书库里单独补封面", False, True)

# ---------- RULE（分章规则 / 规则包） ----------
_add("SH-RULE-001", 400, "规则包内正则无法编译，或存在嵌套量词/回溯爆炸等 ReDoS 风险，已拒绝保存", "这条分章规则写法不安全，没有保存", "把规则改成普通的章节匹配（如 ^第[0-9]+章）后再试", False, True)

# ---------- BOOK ----------
_add("SH-BOOK-001", 404, "按 id 找不到书（不存在/已删除/已移动/不属于当前用户）", "星流书阁里找不到这本书了", "回到书架重新选择；如果刚移动过文件，点“重新整理书库”", False, False)
_add("SH-BOOK-002", 400, "书籍格式不支持直接阅读（如不支持的扩展名/漫画页越界）", "这种格式暂时不能在星流书阁里直接打开", "可以用系统自带的程序打开，或先转换成 EPUB", False, False)
_add("SH-BOOK-003", 400, "书籍文件损坏 / 残缺（broken）", "这本书的文件不完整或已损坏", "重新下载或换一个来源的副本放进书库", False, False)
_add("SH-BOOK-004", 400, "文件受 DRM 加密，无法解析正文", "这本书带有版权保护（加密），不能转换或缓存", "请用购买它的官方阅读器打开", False, False)
_add("SH-BOOK-005", 400, "章节/页码越界", "要打开的位置超出了这本书的范围", "回到目录重新选择一章", False, False)
_add("SH-BOOK-006", 409, "书籍内容指纹与导入记录不一致（书被修改/替换过）", "这本书在电脑上已经变过了", "重新点“缓存到本机”，再导入阅读记录", False, False)
_add("SH-BOOK-007", 400, "阅读进度/书签/批注内容校验失败", "阅读记录里的内容不符合要求", "重新导出阅读记录再导入", False, False)
_add("SH-BOOK-008", 404, "书籍封面不存在或生成失败", "这本书没有封面", "忽略即可，不影响阅读", False, False)
_add("SH-BOOK-009", 409, "同步导入/离线进度缺少书籍 fingerprint，且本机已有该书记录（进度/书签/批注），保守拒绝覆盖", "这份记录缺少书籍校验信息，且电脑上已有阅读记录，没有覆盖", "用当前版本重新缓存这本书后再导入阅读记录", False, True)

# ---------- META（批量元数据编辑 / 撤销） ----------
_add("SH-META-001", 400, "批量元数据请求体结构非法：ids 不是数组/为空，或 fields 不是对象，或包含不允许的字段键", "批量修改的内容格式不对", "检查勾选的书籍与填写的字段后重试", False, False)
_add("SH-META-002", 400, "批量元数据字段值校验失败：类型错误 / 超长 / 序号为负 / 标签数量或单项长度超限", "填写的内容不符合要求", "按提示修正作者、系列、序号、出版社或标签后重试", False, False)
_add("SH-META-003", 413, "一次批量修改的书籍数量超过上限（≤500 本）", "一次要修改的书太多了", "分成更小的批次，每批不超过 500 本", False, False)
_add("SH-META-004", 404, "批量元数据：请求里有书籍编号在书库中不存在（已删除/被移动/编号错误）", "有几本找不到了", "回到书架重新勾选书籍后再试", False, False)
_add("SH-META-005", 404, "批量元数据撤销：批次不存在 / 已撤销 / 记录已被清理", "找不到要撤销的修改记录", "重新发起一批修改后再撤销；记录只保留最近若干批", False, False)

# ---------- UPLOAD ----------
_add("SH-UPLOAD-001", 413, "上传文件超过单文件大小上限", "这个文件太大了，上传不了", "请压缩或换一个更小的文件", False, False)
_add("SH-UPLOAD-002", 400, "上传文件名非法/为空/包含危险路径", "文件名有问题，上传被取消", "把文件名改成普通的名字（去掉特殊符号）后重试", False, False)
_add("SH-UPLOAD-003", 415, "上传的文件类型不在支持列表", "星流书阁不认识这种文件类型", "支持的格式：EPUB、TXT、PDF、MOBI、AZW3、漫画、压缩包等", False, False)
_add("SH-UPLOAD-004", 500, "保存上传文件失败（磁盘/权限/IO）", "文件没能保存进书库", "检查书库文件夹是否可写、磁盘是否还有空间后重试", True, True)
_add("SH-UPLOAD-006", 400, "上传文件头（魔数）与扩展名不符或文件损坏（如 HTML 冒充 EPUB、PDF 头缺失）", "这个文件看起来不是真的这种格式，可能已损坏或是改名的", "换一个正常的原文件再上传", False, True)
_add("SH-UPLOAD-005", 500, "上传后解析入库失败（parse_book_item 异常）", "文件已保存，但读取内容时出了问题", "在整理中心对这本书点一次“重新解析”，仍失败就检查文件是否完整", True, True)

# ---------- OFFLINE ----------
_add("SH-OFFLINE-001", 400, "离线包导出的书籍格式不支持（非 EPUB/文本类）", "这种格式暂时不能缓存到手机（支持 TXT、EPUB 等文字书）", "选择 TXT 或 EPUB 的书缓存；PDF、漫画可以导出 EPUB 后再试", False, False)
_add("SH-OFFLINE-002", 400, "书籍损坏或缺少可导出的正文", "这本书没有可以缓存的正文", "先确认电脑上这本书能正常打开", False, False)
_add("SH-OFFLINE-003", 404, "缓存请求的书籍不存在", "找不到要缓存的书", "回到书架重新选择", False, False)
_add("SH-OFFLINE-004", 500, "离线包生成过程异常（打包/内存/临时文件失败）", "生成离线包时出了点问题", "稍后重试；如果一直失败，改用 EPUB 格式下载", True, True)
_add("SH-OFFLINE-005", 413, "离线包超过单本大小上限（30MB 正文 / 20000 章）", "这本书太大了，超出一个离线包的容量", "联系开发者或先把书拆分成上下册再缓存", False, True)
_add("SH-OFFLINE-006", 400, "离线包过期：包版本号与当前星流书阁不一致", "这个离线包是旧版本的，可能和现在不一样", "重新点“缓存到本机”下载新包", False, False)
_add("SH-OFFLINE-010", 400, "导入同步记录：不是星流书阁导出的 JSON（shuge_offline_sync != 1）", "这不是星流书阁导出的阅读记录文件", "请在离线阅读页点“复制同步码”或“导出阅读记录文件”重新生成", False, False)
_add("SH-OFFLINE-011", 400, "导入同步记录：book_id 格式非法", "阅读记录里的书籍编号不对", "重新导出阅读记录再导入", False, False)
_add("SH-OFFLINE-012", 400, "导入同步记录：书签数组过多或格式非法", "阅读记录里的书签数量异常", "删除部分书签或重新导出", False, False)
_add("SH-OFFLINE-013", 413, "导入同步记录：请求体超过 64KB", "阅读记录文件太大了（最多 64 KB）", "重新点“导出阅读记录文件”，不要手工修改", False, False)
_add("SH-OFFLINE-014", 409, "导入同步记录：书指纹不匹配（书已变）", "这本书在电脑上已经变了（被修改或替换过）", "重新缓存这本书后再导入阅读记录", False, False)
_add("SH-OFFLINE-015", 400, "导入同步记录：字段类型/范围非法（章节/进度）", "阅读记录里的进度数字不对", "重新导出阅读记录再导入", False, False)

# ---------- SEARCH / TASK / STORAGE / IO / NET / SYSTEM ----------
_add("SH-SEARCH-001", 400, "搜索关键词为空或过长/非法", "搜索内容不太对", "输入更短、更简单的关键词再搜", False, False)
_add("SH-SEARCH-002", 500, "全文索引异常（FTS 表缺失/损坏）", "搜索正文时出了点问题", "到“整理中心 → 全文搜索索引”点一次“重建索引”", True, True)
_add("SH-TASK-001", 409, "已有扫描/整理任务在运行，不能重复启动", "星流书阁正在整理书库，请稍等", "等当前整理完成后再操作", True, False)
_add("SH-TASK-002", 500, "后台任务执行失败（扫描/批量/转换/重建索引）", "任务没有成功完成", "稍后重试；如果反复失败，查看整理中心里的失败清单", True, True)
_add("SH-STORAGE-001", 507, "磁盘空间不足（备份/缓存/保存失败）", "电脑磁盘空间不够了", "清理磁盘空间后重试", True, True)
_add("SH-STORAGE-002", 400, "备份文件缺失/校验未通过/无法恢复", "这个备份不能用或已经损坏", "换一个更早的备份试试", False, True)
_add("SH-BACKUP-001", 500, "完整备份创建失败（磁盘满/权限占用/IO 异常），细节已记入日志", "备份没有创建成功", "检查书库所在磁盘剩余空间与目录权限后重试", True, True)
_add("SH-BACKUP-002", 500, "恢复备份过程中失败/中断，已自动回滚到恢复前快照，主库未被破坏", "恢复中途出了问题，已经还原到恢复前的状态", "换一个完好的备份再试；如反复失败请查看日志", False, True)
_add("SH-IO-001", 404, "请求的文件/资源不存在", "找不到这个文件", "确认文件还在原来的位置", False, False)
_add("SH-IO-002", 400, "文件路径非法（路径穿越 / 非法字符 / 不在书库内）", "这个文件路径不被允许", "请通过星流书阁界面选择书库里的文件", False, True)
_add("SH-IO-003", 500, "文件读写失败（权限/占用/IO 错误）", "读写文件时出错了", "检查文件是否被其他程序占用，或稍后重试", True, True)
_add("SH-IO-004", 503, "SQLite 磁盘 I/O 错误（网络盘/FUSE 上 WAL 共享内存不可靠），坏连接已丢弃并重建，写事务未落库", "存储盘暂时读写不稳定，这次保存没有成功", "稍后重试；如果书库放在网络盘/挂载盘上，建议改成本地磁盘", True, True)
_add("SH-WALL-001", 400, "阅读壁纸：文件真实格式不是 PNG/JPG/WebP/GIF（含伪造扩展名、SVG、HTML 等可执行内容）", "这张图片不能用，请换一张 JPG 或 PNG 图片", "在相册里选一张普通照片（不要选网页或矢量图）", False, True)
_add("SH-WALL-002", 400, "阅读壁纸：压缩前超过 20MB 或压缩后仍超过本地存储预算", "这张图片太大了，换一张小一点的照片试试", "选一张手机相册里的普通照片", False, True)
_add("SH-WALL-003", 400, "阅读壁纸：本地存储写入失败（IndexedDB/localStorage 满或被禁用）", "手机或浏览器不允许保存这张壁纸", "清理一些浏览器空间，或恢复默认背景", True, True)
_add("SH-PROG-001", 0, "阅读进度：上送失败已写入本地重试队列（断网/服务不可达）", "阅读进度已先存在本机，联网后会自动补传", "无需操作", True, False)
_add("SH-PROG-002", 0, "阅读进度：本地备份写入失败（隐私模式或存储已满）", "阅读进度可能无法保存，请检查浏览器是否禁用了本地存储", "退出无痕模式或清理浏览器空间", True, False)
_add("SH-PROG-003", 409, "阅读进度冲突：客户端带 base_rev 提交，与服务端当前 rev 不一致（另一台设备已更新进度）", "另一台设备已经更新了阅读进度，本机这次进度没有覆盖", "以本机最新进度为准重新打开书籍，或先同步其他设备的进度", False, True)
_add("SH-PROG-004", 409, "离线导入的阅读记录时间戳/版本比本机旧，未静默覆盖本机进度", "这份阅读记录比电脑上的进度更旧，没有覆盖", "确认要导入的是最新记录；如确需覆盖，请先清除本机进度", False, True)
_add("SH-NET-001", 0, "前端 fetch 失败：服务不可达/断网/超时（客户端本地码）", "连不上星流书阁了，可能是电脑关掉了或 Wi-Fi 断了", "确认电脑上的星流书阁还在运行、手机和电脑在同一个 Wi-Fi，然后点重试", True, False)
_add("SH-NET-002", 0, "前端：请求被浏览器拦截（混合内容/CORS）", "浏览器拦住了这次请求", "请用星流书阁窗口里显示的网址打开", True, False)
_add("SH-PORT-001", 409, "端口被占用，服务无法监听", "星流书阁要用的端口被别的程序占了", "关闭占用端口的程序，或让星流书阁换一个端口启动", True, True)
_add("SH-SYSTEM-001", 500, "未归类的服务端内部异常（兜底，必须看日志排查）", "星流书阁遇到了一点小问题，已经记录下来", "刷新页面重试；如果反复出现，把下面的编号发给开发者", True, True)
_add("SH-SYSTEM-002", 405, "HTTP 方法不允许 / 路径未注册", "这个操作星流书阁不支持", "回到书架刷新页面", False, False)
_add("SH-SYSTEM-003", 503, "服务正在启动/书库未就绪", "星流书阁还在准备中，请稍等几秒", "等几秒后刷新页面", True, False)

_BY_CODE = {x["code"]: x for x in C}


def lookup(code):
    return _BY_CODE.get(code)


def all_codes():
    return list(_BY_CODE.keys())


def user_message(code):
    e = _BY_CODE.get(code)
    return e["message"] if e else "星流书阁遇到了一点小问题，已经记录下来"


def new_rid():
    return time.strftime("%m%d") + "-" + uuid.uuid4().hex[:10]


_LEAK_PAT = ("traceback", "sqlite", "errno", "exception", "stack", "no such ", "operationalerror", "keyerror", "typeerror", "valueerror", "attributeerror", "indexerror", "filenotfound", "permissionerror", "oserror", "内存", "<class", " at 0x")


def looks_technical(msg):
    m = str(msg or "").lower()
    return any(k in m for k in _LEAK_PAT)


def classify(status, msg="", path=""):
    """给老代码里的 send_json({"error": ...}) 兜底归类：优先按状态码+关键字映射到唯一错误码。
    新代码请直接调用指定 code；这里只用于存量接口，避免出现没有 code 的错误返回。"""
    m = str(msg or "")
    p = str(path or "")
    s = int(status or 0)
    if s == 401:
        if "登录" in m or "need_login" in m:
            return "SH-AUTH-005" if "需要登录" in m or "登录" in m else "SH-AUTH-001"
        if "密码" in m or "账号" in m or "用户名" in m:
            return "SH-AUTH-002"
        return "SH-AUTH-001"
    if s == 403:
        if "管理员" in m:
            return "SH-AUTH-003"
        if "访客" in m:
            return "SH-AUTH-004"
        if "origin" in m.lower() or "来源" in m:
            return "SH-ORIGIN-001"
        if "csrf" in m.lower() or "校验" in m and "页" in m:
            return "SH-CSRF-001"
        if "本机" in m:
            return "SH-LAN-006"
        if "同源" in m or "跨站" in m:
            return "SH-ORIGIN-002"
        if "局域网" in m or "私网" in m or "wifi" in m.lower() or "wi-fi" in m.lower():
            return "SH-LAN-001"
        if "二维码" in m or "扫码" in m or "token" in m.lower() or "配对" in m:
            return "SH-LAN-004"
        return "SH-LAN-001"
    if s == 404:
        if "/api/book/" in p or "书籍" in m or "书不存在" in m:
            return "SH-BOOK-001"
        return "SH-IO-001"
    if s == 413:
        if "离线" in p or "offline" in p:
            return "SH-OFFLINE-013"
        if "上传" in p or "upload" in p:
            return "SH-UPLOAD-001"
        return "SH-VALIDATION-004"
    if s == 415:
        return "SH-CSRF-002"
    if s == 429:
        return "SH-RATE-001"
    if s == 405:
        return "SH-SYSTEM-002"
    if s == 507:
        return "SH-STORAGE-001"
    if s == 503:
        return "SH-SYSTEM-003"
    if s == 409:
        if "整理" in m or "扫描" in m:
            return "SH-TASK-001"
        return "SH-BOOK-006"
    if s == 400:
        if "json" in m.lower() or "格式" in m or "内容看不懂" in m:
            return "SH-VALIDATION-001"
        if "content-length" in m.lower():
            return "SH-VALIDATION-002"
        if "损坏" in m or "残缺" in m:
            return "SH-BOOK-003"
        if "不支持" in m or "格式" in m or "越界" in m:
            return "SH-BOOK-002"
        if "备份" in m:
            return "SH-STORAGE-002"
        if "路径" in m or "穿越" in m:
            return "SH-IO-002"
        return "SH-VALIDATION-003"
    return "SH-SYSTEM-001"


def to_payload(code, rid=None, **extra):
    e = _BY_CODE.get(code) or _BY_CODE["SH-SYSTEM-001"]
    out = {"error": e["message"], "message": e["message"], "code": e["code"]}
    if rid:
        out["rid"] = rid
    out.update(extra)
    return out


def public_catalog():
    """给前端/文档用的精简目录（不含内部实现细节超出 dev 文案）。"""
    return [{"code": x["code"], "http": x["http"], "dev": x["dev"], "message": x["message"],
             "action": x["action"], "retryable": x["retryable"]} for x in C]