/* 星流书阁 · 界面语言与无障碍增强（完全离线，无外部资源）
   中文界面默认；点左下角 English 切换后，通过精确词典 + 模式规则翻译界面文字（不翻译书籍正文/书名）。 */
(function () {
  const STORE = 'shuge_lang';
  let lang = localStorage.getItem(STORE) === 'en' ? 'en' : 'zh';
  const MAP = {
    // 导航 / 顶栏 / 侧栏
    '书架': 'Library', '在读': 'Reading', '收藏': 'Favorites', '批注笔记': 'Notes', '阅读统计': 'Reading Stats',
    '作者': 'Authors', '系列': 'Series', '我的书架': 'My Shelves', '管理': 'Manage', '压缩包': 'Archives',
    '整理中心': 'Curate', '标 签': 'TAGS', '上传书籍': 'Upload Books', '设置 / 局域网 / 备份': 'Settings / LAN / Backup',
    '重新整理书库': 'Rescan Library', '更换书库文件夹': 'Change Library Folder', '夜间模式': 'Night Mode',
    '日间模式': 'Day Mode', '退出登录': 'Log Out', 'English': '中文', '批量': 'Batch', '上传': 'Upload',
    '全部': 'All', '全部格式': 'All formats', '最近阅读': 'Recently Read', '按书名': 'By Title', '按大小': 'By Size',
    '按进度': 'By Progress', '最近入库': 'Recently Added', '搜索书名、作者或正文…': 'Search title, author or text…',
    '同时用全文索引搜索正文': 'Also search full text', '全文': 'Full text', '菜单': 'Menu', '目录': 'Contents',
    '书签': 'Bookmarks', '批注': 'Annotations', '搜索': 'Search', '收起': 'Close', '返回书架': 'Back',
    '阅读设置': 'Reading Settings', '朗读 / 暂停': 'Read Aloud / Pause', '书内搜索': 'Search in Book',
    // 通用
    '保存': 'Save', '取消': 'Cancel', '关闭': 'Close', '删除': 'Delete', '恢复': 'Restore', '导出': 'Export',
    '下载': 'Download', '搜索…': 'Search…', '清空': 'Clear', '全部恢复': 'Restore All', '加载更多': 'Load More',
    '详情': 'Details', '开始阅读': 'Start Reading', '继续阅读': 'Continue Reading', '编辑': 'Edit',
    '收藏书籍': 'Favorite', '取消收藏': 'Unfavorite', '已收藏': 'Favorited', '未读': 'Unread', '在读': 'Reading',
    '已读': 'Finished', '只读': 'Read-only', '确定': 'OK', '确认': 'Confirm', '刷新': 'Refresh',
    '复制': 'Copy', '已复制': 'Copied', '是': 'Yes', '否': 'No', '重置': 'Reset', '导入': 'Import',
    // 书架 / 搜索
    '这里还空空如也': 'Your library is empty', '换个筛选条件，或点击左下角「重新整理书库」/「上传书籍」。': 'Try another filter, or use "Rescan Library" / "Upload Books" on the left.',
    '正在整理书库…': 'Scanning library…', '封面墙': 'Grid', '列表': 'List', '已选': 'Selected',
    '立体书架': '3D Shelf', '外观': 'Appearance', '书架壁纸': 'Shelf Wallpaper',
    '切换书架视图（封面墙 / 列表 / 立体书架）': 'Cycle Shelf View (Grid / List / 3D)',
    '全选本页': 'Select Page', '退出批量': 'Exit Batch', '设为已读': 'Mark Finished', '设为在读': 'Mark Reading',
    '编辑元数据': 'Edit Metadata', '批量编辑元数据': 'Batch Edit Metadata',
    '加标签': 'Add Tag', '去标签': 'Remove Tag', '批量替换': 'Batch Replace', '规范重命名': 'Normalize Names',
    '合并 EPUB': 'Merge EPUB', 'TXT→EPUB': 'TXT → EPUB', '继续阅读': 'Continue Reading', '继续': 'Continue',
    '搜索历史': 'Search History', '清除历史': 'Clear History', '按作者': 'By Author', '按标签': 'By Tag',
    '按格式': 'By Format', '按状态': 'By Status', '全部作者': 'All Authors', '全部标签': 'All Tags',
    '全部状态': 'All Status', '不限': 'Any', '多关键词用空格分隔（AND），排除词用 -词': 'Space = AND, -word = exclude',
    '书名 / 作者': 'Title / Author', '正文命中': 'Text Hits', '没有找到匹配的书籍或正文': 'No matching books or text',
    '换个关键词试试。': 'Try different keywords.', '正在搜索…': 'Searching…',
    // 整理中心
    '整理中心': 'Curate', '概览与统计': 'Overview', '疑似重复': 'Duplicates', '书库体检': 'Health Check',
    '回收站': 'Recycle Bin', '规则与密码': 'Rules & Passwords', '整理记录': 'Activity Log', '入库整理': 'Import Pipeline',
    '电子书': 'Books', '压缩包': 'Archives', '总占用': 'Total Size', '已读 / 在读': 'Finished / Reading',
    '疑似重复书籍处理': 'Duplicate Books', '一键处理内容完全相同': 'Process Identical Groups', '逐本对比': 'Compare',
    '不是重复，忽略本组': 'Not a Duplicate — Ignore', '逐本对比': 'Compare', '建议保留': 'Suggested Keep',
    '首章摘要': 'First Chapter Excerpt', '目录': 'Contents', '内容完全相同': 'Identical Content', '跨格式': 'Cross-format',
    '疑似同一本（跨格式）': 'Possibly the Same Book (Cross-format)', '查看所在位置': 'Show in Folder',
    '彻底清理回收站（不可恢复，需二次确认）': 'Purge Recycle Bin (Irreversible)', '彻底清理回收站（二次确认）': 'Purge Recycle Bin (Confirm)',
    '确认彻底清理': 'Confirm Purge', '我已了解彻底清理后不可恢复，确认永久删除以上回收站文件': 'I understand this is irreversible and confirm permanent deletion',
    '章节体检': 'Chapter Health Check', '标准体检': 'Health Check', '修复': 'Repair', '检查 / 修复': 'Check / Repair',
    '导出 TXT': 'Export TXT', 'TXT 整理': 'TXT Tools', '净化正文': 'Clean Text', '转成 EPUB': 'Convert to EPUB',
    '转 EPUB（内置）': 'Convert to EPUB (Built-in)', '转 EPUB（内置/Calibre）': 'Convert to EPUB (Built-in)', '拆分卷': 'Split Volumes', '编辑信息': 'Edit Info',
    '编辑 EPUB': 'Edit EPUB', '换封面': 'Change Cover', '恢复备份': 'Restore Backup', '打开 EPUB 编辑器': 'Open EPUB Editor',
    '规则包': 'Rule Packs', '导入规则包': 'Import Rule Pack', '导出规则包（JSON）': 'Export Rule Pack (JSON)',
    '导出全部规则包与模板': 'Export All Packs & Templates', '解压密码字典': 'Archive Password Dictionary', '保存密码字典': 'Save Passwords',
    '删除规则包': 'Delete Pack', '解析规则预览': 'Rule Preview', '自定义导出模板': 'Custom Export Templates',
    '设为当前导出模板': 'Use for Export', '当前使用': 'Active', '新建模板': 'New Template', '编辑模板': 'Edit Template',
    '删除模板': 'Delete Template', '导出模板': 'Export Template', '字段': 'Fields', '颜色名': 'Color Names',
    '页眉 Markdown': 'Markdown Header', '页眉 HTML': 'HTML Header', '副标题 HTML': 'HTML Subtitle', '页脚 HTML': 'HTML Footer',
    '自动标签规则': 'Auto-tag Rules', '新增规则': 'Add Rule', '应用规则到全部书籍': 'Apply Rules to All Books',
    '规则类型': 'Rule Type', '匹配内容': 'Pattern', '标签名': 'Tag Name', '按格式': 'By Format', '按作者': 'By Author',
    '格式（如 epub,txt 或 *）': 'Format (e.g. epub,txt or *)', '作者包含（支持通配符）': 'Author contains / wildcard',
    '入库整理流水线': 'Import Pipeline', '来源文件夹': 'Source Folder', '浏览…': 'Browse…',
    '先预览（不改任何文件）': 'Preview (no changes)', '应用入库': 'Apply to Library', '撤销（移入回收站）': 'Undo (to Recycle Bin)',
    '解压压缩包': 'Extract Archives', '净化 TXT': 'Clean TXT', 'TXT 转 EPUB / 电子书转 EPUB': 'TXT/eBooks → EPUB',
    '规范重命名': 'Normalize Filenames', '查重并生成报告': 'Duplicate Check & Report',
    '重命名模板': 'Rename Template', '最近任务': 'Recent Jobs', '处理结果预览': 'Preview Result',
    '当前没有入库整理任务': 'No import pipeline jobs yet', '正在分析…': 'Analyzing…',
    // 书籍详情 / 阅读器
    '状态': 'Status', '标签': 'Tags', '路径': 'Path', '文件': 'File', '大小': 'Size', '章节数': 'Chapters',
    '字数': 'Words', '阅读进度': 'Progress', '预计还需': 'Est. remaining', '分钟': 'min', '小时': 'hr',
    '导出批注': 'Export Annotations', '分享链接': 'Share Link', '用系统阅读器打开': 'Open with System App',
    '在文件夹中显示': 'Show in Folder', '书摘卡片 HTML': 'Quote Cards HTML', 'Markdown': 'Markdown', 'CSV': 'CSV', 'JSON': 'JSON',
    '上一章': 'Previous Chapter', '下一章': 'Next Chapter', '上一页': 'Previous Page', '下一页': 'Next Page',
    '夜间': 'Night', '文本重排': 'Text Reflow', '重排文本': 'Reflow Text', '页面模式': 'Page Mode',
    '字号': 'Font Size', '行距': 'Line Height', '版心': 'Page Width', '字体': 'Font', '底色': 'Theme',
    '双页': 'Two Pages', '单页': 'Single Page', '紧': 'Tight', '标准': 'Normal', '松': 'Loose', '窄': 'Narrow',
    '中': 'Medium', '宽': 'Wide', '宋体': 'Serif', '黑体': 'Sans', '楷体': 'Kai',
    '写下你的想法：': 'Write your note:', '修改想法（留空 = 只保留标记，点取消不改）：': 'Edit note (empty = highlight only):',
    '原文可能已改动': 'Original text may have changed', '定位原文': 'Locate in Book', '打开阅读': 'Open Book',
    '只看有想法': 'With Notes Only', '导出全部': 'Export All', '还没有批注。在星流书阁阅读器里选中文字，就能高亮、下划线和写想法。': 'No annotations yet. Select text in the reader to highlight or add notes.',
    // 阅读统计
    '阅读统计与每日目标': 'Reading Stats & Daily Goal', '今日': 'Today', '目标': 'Goal', '累计': 'Total', '已读完': 'Finished',
    '连续阅读': 'Current Streak', '最长连续': 'Longest Streak', '天': 'days', '天（当前）': 'days (current)',
    '周视图': 'Week', '月视图': 'Month', '按当前速度估算剩余阅读时间': 'Estimated Remaining Time', '平均阅读速度': 'Avg Reading Speed',
    '字 / 分钟': 'chars/min', '剩余': 'Remaining', '设置每日目标': 'Set Daily Goal', '还没有开始阅读': 'No reading data yet',
    '小时 ': 'h ', ' 分钟': ' min', ' 秒': ' s',
    // 设置
    '设置': 'Settings', '账号': 'Account', '局域网共享（手机 / 平板访问，仅限同一 Wi-Fi）': 'LAN Sharing (Phone/Tablet on Same Wi-Fi)',
    '开启局域网共享': 'Enable LAN Sharing', '关闭局域网共享': 'Disable LAN Sharing', '管理员': 'Admin',
    '用户名': 'Username', '密码': 'Password', '用户名（≤32字）': 'Username (≤32 chars)', '密码（至少4位）': 'Password (min 4 chars)',
    '修改密码': 'Change Password', '用户管理': 'User Management', '添加用户': 'Add User', '重置密码': 'Reset Password',
    '备份': 'Backup', '立即创建完整备份': 'Create Full Backup Now', '每天首次启动自动完整备份：已开启（点击关闭）': 'Daily Full Backup on First Launch: On (click to disable)',
    '每天首次启动自动完整备份：已关闭（点击开启）': 'Daily Full Backup on First Launch: Off (click to enable)',
    '恢复前会先做 SQLite integrity_check 完整性检查与版本兼容检查。': 'Restores run SQLite integrity_check and schema compatibility checks first.',
    '先校验再恢复': 'Validate & Restore', '每日自动': 'Daily Auto', '自动全文索引': 'Auto Full-text Index', '开关': 'Toggle',
    '服务端只接受本机或同一局域网私网来源，公网 IP 一律 403。': 'Only loopback/private LAN clients are accepted; public IPs get 403.',
    '局域网诊断信息': 'LAN Diagnostics', '当前为本机单机模式': 'Local-only mode', '局域网地址': 'LAN URLs',
    '本机访问地址': 'Local URL', '界面语言': 'Interface Language', '无障碍': 'Accessibility',
    // 关键提示
    '正在打开…': 'Opening…', '加载失败': 'Load failed', '保存批注失败': 'Failed to save annotation', '已保存批注': 'Annotation saved',
    '已添加标记': 'Highlight added', '已更新': 'Updated', '已删除': 'Deleted', '还没有选择书库': 'No library selected',
    '请先选择书库文件夹': 'Please choose a library folder first', '请勾选书籍': 'Please select books', '处理完成': 'Done',
    '暂无目录': 'No contents', '还没有书签。': 'No bookmarks yet.', '全部章节': 'All chapters', '目录为空': 'Contents is empty',
    '个文件': 'files', '项': 'items', '本': 'books', '组': 'groups', '条批注': 'annotations', '章': 'chapters',
    // 登录
    '登录星流书阁': 'Sign in to Xingliu Shuge', '创建管理员账号': 'Create Admin Account', '登录': 'Sign In',
    '创建并登录': 'Create & Sign In', '请填写用户名和密码': 'Enter username and password',
    '两次密码不一致': 'Passwords do not match', '这是本机电脑？关闭局域网共享并回到本机模式': 'On this PC? Disable LAN sharing and return to local-only mode',
    // 阅读器设置
    '阅读设置': 'Reading Settings', '翻页': 'Page', '自动': 'Auto',
    // 其他
    '作品信息': 'Book Info', '简介': 'Description', '出版社': 'Publisher', '语言': 'Language', '系列名': 'Series',
    '保存修改': 'Save Changes', '恢复默认': 'Restore Defaults', '预览': 'Preview', '应用': 'Apply',
    '文件缺失': 'Missing File', '残缺': 'Broken', '无封面': 'No Cover', '重复组': 'Duplicate Groups',
    '检查': 'Check', '修复 EPUB': 'Repair EPUB', '生成 EPUB': 'Generate EPUB',
    // V2.4 扩展
    '电子书': 'Book', '文档': 'Document', '文本': 'Text', '图片': 'Image', '漫画': 'Comic', '继续阅读': 'Continue Reading',
    '上次读到哪里 · 按当前速度估算剩余时间': 'Pick up where you left off · Est. remaining time at your reading speed',
    '连续阅读（当前）': 'Current Streak', '最长连续阅读': 'Longest Streak', '今日阅读': 'Today', '累计阅读': 'Total Read',
    '平均阅读速度': 'Avg Speed', '阅读建议': 'Reading Tips', '周 / 月阅读时长': 'Weekly / Monthly Reading Time',
    '按当前速度估算剩余阅读时间': 'Estimated Remaining Time at Current Speed',
    '还没有在读的书。开始阅读一本后，这里会显示每本书预计还要读多久。': 'No books in progress yet. Start reading and estimated remaining time will appear here.',
    '字数未知': 'word count unknown', '已读': 'Finished', '在读': 'Reading', '未读': 'Unread',
    '共': 'Total', '本电子书': 'books',
    '规则包与解压密码字典': 'Rule Packs & Archive Passwords', '规则包格式': 'Rule Pack Format', '批注导出模板': 'Annotation Export Templates',
    '模板名称': 'Template Name', '模板 ID（可留空自动生成）': 'Template ID (auto if empty)', '页眉 HTML': 'HTML Header',
    '副标题 HTML': 'HTML Subtitle', '页脚 HTML': 'HTML Footer', '包含字段': 'Included Fields', '颜色显示名': 'Color Labels',
    '保存模板': 'Save Template', '模板已保存': 'Template saved', '删除模板': 'Delete Template',
    '规则类型': 'Rule Type', '匹配内容': 'Pattern', '标签名': 'Tag Name', '保存并应用': 'Save & Apply',
    '新增自动标签规则': 'Add Auto-tag Rule', '按格式': 'By Format', '格式匹配「': 'Format matches "', '作者包含「': 'Author contains "',
    '来源文件夹（可以是杂乱的下载目录）': 'Source Folder (can be a messy downloads folder)',
    '例如 D:\\待整理小说（只读取，不会改动原文件夹）': 'e.g. D:\\books-to-sort (read-only, originals untouched)',
    '解压压缩包': 'Extract Archives', '净化 TXT': 'Clean TXT', 'TXT / MOBI / AZW3 转 EPUB': 'TXT/MOBI/AZW3 → EPUB',
    '规范重命名': 'Normalize Filenames', '查重并生成报告': 'Duplicate Check & Report', '重命名模板': 'Rename Template',
    '先预览（不改任何文件）': 'Preview (no changes yet)', '应用入库': 'Apply to Library', '放弃预览（清理临时文件）': 'Discard Preview (clean temp files)',
    '撤销（把入库文件移入回收站）': 'Undo (move imported files to Recycle Bin)', '最近入库整理任务': 'Recent Import Jobs',
    '处理结果预览': 'Preview Result', '识别到电子书': 'Books Found', '从压缩包解出': 'Extracted from Archives',
    '转成 EPUB': 'Converted to EPUB', '重命名': 'Renamed', '查重命中': 'Duplicate Hits', '预览完成（尚未改动书库）': 'Preview complete (library untouched)',
    '已应用入库': 'Applied to Library', '已撤销（文件在回收站）': 'Undone (files in Recycle Bin)', '已放弃': 'Discarded',
    '当前没有入库整理任务。': 'No import jobs yet.',
    '编辑导出模板': 'Edit Export Template', '新建导出模板': 'New Export Template',
    '界面语言与无障碍': 'Language & Accessibility', '切换到中文界面': 'Switch to Chinese', 'Switch to English': 'Switch to English',
    '当前为本机单机模式': 'Local-only mode', '本机': 'This PC', '局域网': 'LAN',
    '未检测到局域网 IP：请确认这台电脑连着 Wi-Fi / 路由器；同一 Wi-Fi 下的手机或平板可用上面的局域网地址访问（需开启共享并登录）。': 'No LAN IP detected. Make sure this PC is on Wi-Fi / a router; phones or tablets on the same Wi-Fi can use the LAN address above (sharing enabled + sign-in required).',
    '阅读器': 'Reader', '跳到主内容': 'Skip to main content',
    '连续阅读天数以本地自然日计算：今天读了算今天，今天还没读但昨天读了则从昨天往前连续计数。': 'Streaks use local calendar days: reading today counts today; if you have not read today but did yesterday, counting continues from yesterday.',
    '阅读速度来自阅读器上报的阅读时长与进度变化（无记录时按 350 字/分钟保守估算）；切换字号/设备不会改变已记进度。': 'Reading speed comes from time and progress reported by the reader (falls back to 350 chars/min); changing font size or device does not change recorded progress.',
    '周/月视图只展示在你电脑本机，不上传任何地方。': 'Weekly/monthly views are shown only on this computer; nothing is uploaded anywhere.',
    '键盘快捷键与无障碍': 'Keyboard Shortcuts & Accessibility',
    // V2.5 扫码接入与完整英文界面补充
    '手机扫码接入星流书阁': 'Scan to Connect to Xingliu Shuge', '手机扫码接入（二维码免密登录）': 'Phone QR Login (password-free on LAN)',
    '手机扫码接入（免密登录）': 'Phone QR Login (password-free on LAN)',
    '手机和电脑连接': 'Connect your phone and PC to', '同一个 Wi-Fi / 局域网': 'the same Wi-Fi / LAN',
    '，用手机相机或浏览器扫描下方二维码即可自动登录并打开星流书阁，不需要在手机上输入地址和密码。': ' then scan the QR code below with the phone camera or browser to sign in and open Xingliu Shuge automatically — no URL or password typing needed on the phone.',
    '不经过互联网': 'No internet connection is used', '；二维码含一次性接入凭证，5 分钟内有效、只能使用一次，请勿截图发给别人。': '. The QR code contains a one-time credential valid for 5 minutes and usable once — do not share screenshots.',
    '接入身份': 'Join As', '我的设备（管理员）': 'My Device (Admin)', '访客（只读）': 'Guest (Read-only)',
    '局域网地址': 'LAN Address', '等待生成…': 'Waiting to generate…', '请稍候…': 'Please wait…',
    '正在生成二维码…': 'Generating QR code…', '无法生成二维码': 'Unable to generate QR code', '未生成': 'Not generated',
    '刷新二维码': 'Refresh QR Code', '复制链接': 'Copy Link', '等待手机扫码': 'Waiting for phone scan',
    '手机扫码后，星流书阁只在本机为这台设备创建登录会话；访客只能阅读，不能修改书库。二维码过期或接入成功后会自动失效。': 'After scanning, Xingliu Shuge creates a local sign-in session for this device on this PC; guests can read but cannot modify the library. The QR code expires or becomes invalid after use.',
    '手机已接入成功！': 'Phone connected successfully!', '已为手机创建登录会话；如果手机还没进入书架，重新扫刷新后的二维码即可。': 'A sign-in session was created for the phone. If the phone has not opened the shelf yet, refresh the QR code and scan again.',
    '已复制接入链接（请勿发给别人）': 'Join link copied (do not share it)',
    '当前未开启局域网共享。请先开启共享并重启星流书阁。': 'LAN sharing is off. Enable sharing and restart Xingliu Shuge first.',
    '局域网监听尚未生效：请重启星流书阁后再来生成二维码。': 'LAN listening is not active yet. Restart Xingliu Shuge, then generate the QR code.',
    '未检测到局域网 IP：请确认电脑已连接 Wi-Fi / 路由器。': 'No LAN IP detected. Make sure this PC is connected to Wi-Fi / a router.',
    '返回设置': 'Back to Settings', '当前未开启局域网共享。请先在 设置 → 局域网共享 开启并重启星流书阁，再来生成二维码。': 'LAN sharing is off. Enable it in Settings → LAN Sharing, restart Xingliu Shuge, then generate the QR code.',
    '每日阅读目标': 'Daily Reading Goal', '周视图（7 天）': 'Week (7 days)', '月视图（30 天）': 'Month (30 days)',
    '字/分': 'chars/min', '最近 8 周：': 'Last 8 weeks: ',
    '· 连续阅读天数以本地自然日计算：今天读了算今天，今天还没读但昨天读了则从昨天往前连续计数。': '· Streaks use local calendar days: reading today counts today; if you have not read today but did yesterday, counting continues from yesterday.',
    '· 阅读速度来自阅读器上报的阅读时长与进度变化（无记录时按 350 字/分钟保守估算）；切换字号/设备不会改变已记进度。': '· Reading speed comes from time and progress reported by the reader (falls back to 350 chars/min); changing font size or device does not change recorded progress.',
    '· 周/月视图只展示在你电脑本机，不上传任何地方。': '· Weekly/monthly views are shown only on this computer; nothing is uploaded anywhere.',
    '还没有批注笔记': 'No annotations yet', '导出全部：': 'Export all:',
    '打开任意一本 EPUB 或文本文档（TXT/FB2/DOCX 等），选中一段文字，就能用 5 色高亮 / 下划线 / 写想法；批注会自动汇总到这里，还能一键导出成书摘卡片（HTML）。': 'Open any EPUB or text document (TXT/FB2/DOCX, etc.), select text, then highlight in 5 colors, underline or add notes; annotations collect here automatically and can be exported as printable HTML quote cards.',
    '书单导出': 'Booklist Export', '导出 Markdown 书单': 'Export Markdown Booklist', '导出 CSV 表格': 'Export CSV',
    '查看未解压压缩包': 'View Unextracted Archives', '全文搜索索引': 'Full-text Search Index', '继续索引': 'Continue Indexing',
    '全部重建': 'Rebuild All', '清空索引': 'Clear Index', '全文索引与备份': 'Full-text Index & Backup',
    '批量整理与小说文件处理': 'Batch Tools & Novel File Processing',
    '批量替换 · 重命名规范化 · 合并 EPUB · TXT 转 EPUB': 'Batch Replace · Normalize Names · Merge EPUB · TXT to EPUB',
    '去书架勾选书籍批量处理': 'Select books on the shelf for batch actions',
    '单本处理在书籍详情里：章节体检 / TXT 分章规则 / 净化正文 / 转 EPUB / 检查修复 EPUB / 合并拆分': 'Single-book tools live in book details: Chapter Health / TXT Rules / Clean Text / Convert to EPUB / Check & Repair EPUB / Split & Merge',
    '星流书阁全部工具随包自带：EPUB / KEPUB / TXT / TXTZ / PDF / 漫画（CBZ/CBC/CBR/CB7/CBT，含加密压缩包）/ FB2 / FBZ / DOCX / ODT / RTF / HTML / HTMLZ / UMD / MOBI / AZW3 / AZW8 / KF8 等由内置解析器与随包 7-Zip 引擎直接处理；PML / PMLZ / OEB / LRS / TCR / XPS / OXPS 及部分旧格式由内置标准库原生解析；LIT / LRF / SNB / RB / CHM / DjVu 文字层 / PDB 等冷门旧格式由随包 Eruditio、ebook-rs 引擎解析（源码级开源，离线运行）。不依赖本机安装 WinRAR、7-Zip、Calibre 或 LibreOffice。': 'All Xingliu Shuge tools are bundled: EPUB / KEPUB / TXT / TXTZ / PDF / comics (CBZ/CBC/CBR/CB7/CBT, including encrypted archives) / FB2 / FBZ / DOCX / ODT / RTF / HTML / HTMLZ / UMD / MOBI / AZW3 / AZW8 / KF8 are handled by built-in parsers and the bundled 7-Zip engine; PML / PMLZ / OEB / LRS / TCR / XPS / OXPS and some legacy formats are parsed natively with the standard library; legacy LIT / LRF / SNB / RB / CHM / DjVu text layers / PDB are parsed by the bundled Eruditio and ebook-rs engines (open source, offline). No local WinRAR, 7-Zip, Calibre or LibreOffice installation is required.',
    '使用提示': 'Tips', '重复处理': 'Duplicate handling',
    '疑似重复': 'Duplicates', '书库体检': 'Health Check', '整理记录': 'Activity Log', '概览与统计': 'Overview',
    '书库回收站': 'Library Recycle Bin', '回收站是空的。去重合并 / 手动清理的文件会先放到这里，不会直接删掉，也不会进入系统回收站。': 'The Recycle Bin is empty. Files from duplicate merges or manual cleanup arrive here first — they are never deleted directly and never go to the system trash.',
    '按内容指纹 / 书名 / 核心书名 / 书名相似度自动分组；保留哪本由你选，清理 = 移入回收站可恢复': 'Grouped by content fingerprint / title / core title / title similarity; you choose which copy to keep, and cleanup moves others to the recoverable Recycle Bin',
    '判定方式：': 'How groups are matched:', '没有发现疑似重复的书。': 'No suspected duplicate books found.',
    '数字标红的项目建议点下面的入口去处理；原本就正常的书不受影响': 'Red numbers suggest handling them via the shortcuts below; healthy books are unaffected.',
    '电子书总数': 'Total Books', '文件缺失（软删除）': 'Missing Files (soft-deleted)', '残缺 / 损坏': 'Broken / Corrupt',
    'EPUB 无封面': 'EPUB without Cover', '过小文件 < 2KB': 'Tiny Files < 2KB', '缺作者信息': 'Missing Author',
    '疑似重复组': 'Suspected Duplicate Groups', '已建全文索引': 'Full-text Indexed', '回收站文件': 'Recycle Bin Files',
    '未解压压缩包': 'Unextracted Archives', '去处理疑似重复': 'Review Duplicates', '打开回收站': 'Open Recycle Bin',
    '残缺 EPUB 取证': 'Broken EPUB Forensics', '没有残缺的 EPUB。': 'No broken EPUBs.', '去编辑': 'Edit',
    '选一个文件夹 → 自动解压 → TXT 净化 → 转 EPUB → 规范重命名 → 查重生成报告；全程只读原文件夹，预览满意再应用': 'Pick a folder → auto extract → clean TXT → convert to EPUB → normalize filenames → duplicate report; the source folder is read-only and nothing changes until you apply the preview',
    '变量：{title} {author} {series} {ext}': 'Variables: {title} {author} {series} {ext}',
    '预览会在 data/pipeline 临时目录生成处理结果并查重；此时原文件夹和书库都完全不变': 'Preview generates results and duplicate checks in the temporary data/pipeline folder; your source folder and library remain untouched.',
    '还没有预览任务。选好文件夹后点「先预览」。': 'No preview yet. Choose a folder and click Preview first.',
    '自定义 TXT 分章规则 / 解压密码 / 导出模板，纯 JSON 文件交换（无中心服务器、无账号）': 'Custom TXT chapter rules / archive passwords / export templates, shared as plain JSON files (no central server, no account)',
    '还没有导入规则包（点上方「导入规则包 JSON」可粘贴一个含 name / passwords / txt_rules / export_templates 的 JSON）。': 'No rule packs imported yet. Click Import Rule Pack JSON above and paste JSON containing name / passwords / txt_rules / export_templates.',
    '自定义 Markdown / HTML 书摘卡的页眉、字段与颜色名': 'Customize Markdown / HTML quote card headers, fields and color labels',
    '模板随「导出全部规则包与模板」一起导出 JSON，发给别人导入即可复用': 'Templates are included in Export All Rule Packs & Templates as JSON; send the file to others to import and reuse',
    '经典书摘卡（默认）': 'Classic Quote Card (default)', '按作者 / 格式自动给书打标签（只增不删，不会摘掉手动标签）': 'Auto-tag books by author / format (add-only; manual tags are kept)',
    '还没有自动标签规则。例：格式匹配 `epub,txt` → 标签「电子书」；作者包含 `刘慈欣` → 标签「科幻」。': 'No auto-tag rules yet. Example: format pattern epub,txt → tag "Book"; author contains * → tag "Author".',
    '查看运行日志（最新 200 行）': 'View Runtime Log (latest 200 lines)', '还没有整理记录。': 'No activity yet.',
    '开启后只允许同一 Wi-Fi / 局域网内的手机、平板、电脑访问本机书库（需要登录，支持多账号、访客只读）。星流书阁不连互联网、不做端口映射，来自公网 IP 的请求一律拒绝；不放心就保持关闭。需要重启星流书阁生效。': 'When enabled, only phones, tablets and PCs on the same Wi-Fi / LAN can access this library (sign-in required, multiple accounts, read-only guests supported). Xingliu Shuge never connects to the internet, does no port mapping, and rejects all public IP requests. Keep it off if unsure. Restart Xingliu Shuge to take effect.',
    '局域网共享运行中（仅同一 Wi-Fi 可访问；公网 IP 会被拒绝，不连互联网）。手机/平板浏览器打开：': 'LAN sharing is running (same Wi-Fi only; public IPs are rejected; no internet). Open in a phone/tablet browser:',
    '未检测到局域网 IP：请确认这台电脑连着 Wi-Fi / 路由器；同一 Wi-Fi 下的手机或平板可用上面的局域网地址访问（需开启共享并登录）。': 'No LAN IP detected. Make sure this PC is on Wi-Fi / a router; phones or tablets on the same Wi-Fi can use the LAN address above (sharing + sign-in required).',
    '手机/平板与电脑连同一个 Wi-Fi 后，在浏览器打开上面的「局域网」地址即可；也可以点下方按钮生成二维码，手机扫码直接接入。完全离线，不经过互联网。若打不开，请在 Windows 防火墙允许「专用网络」访问星流书阁。': 'Connect the phone/tablet and PC to the same Wi-Fi, then open the LAN address above in a browser — or click the QR button below to let the phone scan and join directly. Fully offline. If it will not open, allow Xingliu Shuge on Windows Firewall for Private networks.',
    '局域网共享': 'LAN Sharing', '手机扫码': 'Phone QR Login', '扫码接入': 'QR Join',
    '已接入': 'Connected', '接口': 'API', '二维码': 'QR Code',
    // 审计补充：笔记 / 整理中心 / 弹窗字段 / 快捷键
    ' 条写了想法': ' with notes', '条写了想法': 'with notes',
    '：在「疑似重复」页里每个分组都可以勾选保留哪本；保留时会自动把被清理那本的标签、阅读进度、批注、书签合并到保留的书上，被清理的文件进回收站可恢复。': ': In Duplicates, choose which copy to keep in each group; when cleaned, tags, progress, annotations and bookmarks from removed copies are merged into the kept copy, and removed files go to the Recycle Bin where they can be restored.',
    '：查看缺失文件、残缺 EPUB、过小文件、无作者/无封面、未建索引的数量，并可从那里直达处理。': ': Check counts of missing files, broken EPUBs, tiny files, missing authors/covers and unindexed books, and jump straight to fixes from there.',
    '：导入 JSON 规则包可批量复用 TXT 分章规则与解压密码；解压密码字典一行一个。': ': Import a JSON rule pack to reuse TXT chapter rules and archive passwords; the password dictionary takes one password per line.',
    '：设置 → 立即创建完整备份（数据库 + 封面 + 配置 + 密码字典），可下载到 U 盘或另一台电脑恢复。': ': Settings → Create Full Backup Now (database + covers + config + password dictionary); download it to a USB drive or restore on another PC.',
    '内容完全相同': 'Identical Content', '同名/去符号': 'Same Title (Normalized)', '核心书名': 'Core Title', '书名相似': 'Similar Title',
    '= 文件内容指纹一致；': '= identical file fingerprint;', '= 去掉括号、标点、常见标注后书名一致；': '= same title after removing brackets, punctuation and common tags;',
    '= 再去掉「上册 / 全文 / 精校 / 番外」等修饰后一致；': '= same after removing volume/full/clean/extra qualifiers;',
    '= 书名 84%~90% 相似（可能不是同一本，请点「详情」核对）。合并时标签、进度、批注、书签都会保留到选中的那本上。': '= titles 84%-90% similar (may not be the same book — check Details). Merging keeps tags, progress, annotations and bookmarks on the selected copy.',
    '编辑解压密码字典': 'Edit Archive Password Dictionary', '导入规则包 JSON': 'Import Rule Pack JSON',
    '一个 JSON 对象：': 'A JSON object: ',
    '。导入后，TXT 整理里可以选用其中的分章规则，解压时会多尝试里面的密码，导出模板会自动出现。': '. After importing, TXT Tools can use its chapter rules, archive extraction tries its passwords, and its export templates appear automatically.',
    '书名': 'Title', '章节': 'Chapter', '原文': 'Quote', '想法': 'Note', '颜色': 'Color', '进度': 'Progress', '时间': 'Time',
    '黄': 'Yellow', '绿': 'Green', '蓝': 'Blue', '粉': 'Pink', '紫': 'Purple', '下划线': 'Underline',
    '黄 (yellow)': 'Yellow (yellow)', '绿 (green)': 'Green (green)', '蓝 (blue)': 'Blue (blue)', '粉 (pink)': 'Pink (pink)', '紫 (purple)': 'Purple (purple)', '下划线 (underline)': 'Underline (underline)',
    '星流书阁界面完全本地运行，支持键盘操作与屏幕阅读器语义；弹窗带焦点循环，Esc 关闭。': 'Xingliu Shuge runs entirely locally, with full keyboard operation and screen-reader semantics; dialogs trap focus and close with Esc.',
    '聚焦顶部搜索框': 'Focus the top search box', '切换侧栏页面（书架 / 在读 / 收藏 / 批注笔记 / 阅读统计 / 作者 / 系列 / 整理中心 / 压缩包）': 'Switch sidebar pages (Library / Reading / Favorites / Notes / Reading Stats / Authors / Series / Curate / Archives)',
    '在按钮、输入框、书架卡片间移动焦点（弹窗内循环）': 'Move focus between buttons, inputs and shelf cards (cycles inside dialogs)',
    'Enter / 空格': 'Enter / Space', '在侧栏导航、「继续阅读」卡片、书架卡片上触发打开': 'Activate sidebar items, Continue Reading cards and shelf cards',
    '关闭弹窗 / 收起阅读器侧栏 / 隐藏选中文工具栏': 'Close dialog / collapse reader panel / hide selection toolbar',
    '阅读器内上一章 / 下一章（PDF 上一页 / 下一页）': 'Reader: previous / next chapter (PDF: previous / next page)',
    '打开本快捷键说明': 'Open this shortcut guide', '拖拽文件': 'Drag and drop files',
    '把 EPUB / TXT / PDF / 压缩包拖进窗口任意位置即可上传入库': 'Drop EPUB / TXT / PDF / archives anywhere in the window to upload them into the library',
    '对比度：正文与背景对比度已实测复核（深色模式 15.0:1、浅色模式 15.1:1，均高于 WCAG AAA 7:1；次要说明文字 ≥4.7:1，高于 WCAG AA 4.5:1）。界面语言可在左下角「中文 / EN」或设置里切换。': 'Contrast: body text was measured against the background (Dark 15.0:1, Light 15.1:1 — above WCAG AAA 7:1; secondary text ≥4.7:1 — above WCAG AA 4.5:1). Switch UI language via 中文 / EN at the bottom left or in Settings.',
    '知道了': 'Got it',
    '这是局域网共享的第一次使用（仅同一 Wi-Fi 下的设备可访问）。请创建管理员用户名和密码（至少 4 位）。': 'First use of LAN sharing (same Wi-Fi devices only). Create an admin username and password (at least 4 characters).',
    '这是开启了局域网共享的书库（仅同一 Wi-Fi / 局域网内可访问），请输入账号密码。': 'This library has LAN sharing enabled (same Wi-Fi / LAN only). Enter your username and password.',
    '用户名': 'Username', '密码': 'Password', '再输一次密码': 'Repeat Password', '登录失败': 'Sign-in failed', '操作失败': 'Operation failed',
    '关闭局域网共享并回到纯本机模式吗？（只会关闭共享，不会删除任何书籍/进度/账号；重启星流书阁后只监听 127.0.0.1）': 'Disable LAN sharing and return to local-only mode? (No books, progress or accounts are deleted; after restart Xingliu Shuge listens on 127.0.0.1 only.)',
    '当前登录：': 'Signed in: ', '当前本机访问（自动免登录的本机管理员）：': 'Local access (automatic local admin): ',
    '（管理员）': ' (Admin)', '（普通用户）': ' (User)', '局域网共享已开启': 'LAN sharing On', '仅同一 Wi-Fi / 局域网可访问，公网 IP 自动拒绝': 'same Wi-Fi / LAN only; public IPs rejected',
    '关闭局域网共享（重启后生效）': 'Disable LAN Sharing (restart required)', '立即关闭共享并回到本机模式': 'Disable Sharing & Return to Local Mode',
    '修改密码': 'Change Password', '改密码': 'Change Password', '修改': 'Save',
    '网络策略：仅同一 Wi-Fi / 局域网私网来源可访问；公网 IP 一律 403 拒绝；不连互联网、不做端口映射': 'Network policy: same Wi-Fi / private LAN sources only; public IPs get 403; no internet, no port mapping',
    '手机和电脑连同一个 Wi-Fi，扫一下二维码即可打开星流书阁；5 分钟有效、仅能使用一次': 'Phone and PC on the same Wi-Fi; scan the QR code to open Xingliu Shuge — valid 5 min, single use',
    '扫码访客': 'QR Guest', '新增用户': 'Add User', '添加': 'Add', '重置密码': 'Reset Password',
    '全文检索': 'Full-text Search', '关闭自动全文索引': 'Disable Auto Full-text Index', '开启自动全文索引': 'Enable Auto Full-text Index',
    '索引 EPUB 与各类文本文档（TXT/MD/FB2/HTML/DOCX/ODT/RTF/UMD/MOBI/AZW3 等）正文，供书架顶部「全文」搜索使用。当前配置：': 'Index the text of EPUB and text documents (TXT/MD/FB2/HTML/DOCX/ODT/RTF/UMD/MOBI/AZW3, etc.) for the top Full-text search. Current setting: ',
    '备份包含：书库数据库（进度/标签/批注/设置/用户）、封面缓存、配置、密码字典。书籍原文件不包含在备份包内。': 'Backups include: library database (progress/tags/annotations/settings/users), cover cache, config and password dictionary. Original book files are not included.',
    '开启后每天第一次启动星流书阁会自动创建完整备份（文件名 shuge-daily-日期.zip，最多保留最近 14 份，手动备份不会被自动清理）。恢复前会先做 SQLite integrity_check 完整性检查与版本兼容检查。': 'When enabled, the first launch each day creates a full backup (shuge-daily-date.zip, keeping the latest 14 automatic backups; manual backups are never auto-removed). Restores run SQLite integrity_check and version compatibility checks first.',
    '还没有完整备份（点上方「立即创建完整备份」）': 'No full backup yet (click Create Full Backup Now above)',
    '界面支持中文 / English 一键切换（侧栏底部也有「中文 / EN」按钮）；侧栏、书架卡片、弹窗和阅读器支持键盘操作，按': 'Switch UI between Chinese / English (also the 中文 / EN button at the bottom of the sidebar). Sidebar, shelf cards, dialogs and reader support keyboard operation; press',
    '查看快捷键，按': 'for shortcuts, press', '切换页面，弹窗内': 'to switch pages, and inside dialogs press', '关闭，': 'to close; press', '依次聚焦。正文与次要文字对比度按 WCAG AA 调整。': 'to move focus in order. Body and secondary text contrast is tuned to WCAG AA.',
    '当前语言：': 'Language: ', '关于': 'About',
    '服务只在本机（127.0.0.1）或你主动开启的局域网共享（仅同一 Wi-Fi / 局域网）下运行；所有数据保存在程序的 data 文件夹里。': 'The service listens only on this PC (127.0.0.1) or, after you enable LAN sharing, on private LAN addresses (same Wi-Fi / LAN). All data lives in the program data folder.',
    '局域网互联策略：仅私网地址（10/8、172.16/12、192.168/16、127/8、fc00::/7、fe80::/10）可访问；任何公网来源请求返回 403；不主动向外发起连接。': 'LAN policy: only private addresses (10/8, 172.16/12, 192.168/16, 127/8, fc00::/7, fe80::/10) are accepted; public sources get 403; no outbound connections are initiated.',
    '自定义书架按多条件自动收书：可加多条条件（状态 / 格式 / 标签 / 作者 / 系列 / 关键词 / 进度 / 有无封面），并选择「全部满足」或「任一满足」。新书入库后满足条件会自动出现。': 'Smart shelves collect books automatically by multiple conditions (status / format / tag / author / series / keyword / progress / cover): add several conditions and choose ALL or ANY. New matching books appear automatically.',
    '还没有自定义书架': 'No custom shelves yet', '新建书架': 'New Shelf', '名称': 'Name', '条件组合': 'Condition Match', '移除': 'Remove', '+ 添加条件': '+ Add Condition', '创建书架': 'Create Shelf',
    // V2.5 书库分类总览 / 计数 / 快速操作面板
    '总览': 'Overview', '全部分类统计': 'All Categories', '书库分类总览': 'Library Overview', '全部藏书': 'All Books',
    '格式': 'Format', '状态': 'Status', '清除筛选': 'Clear Filters', '显示': 'Showing',
    '正在整理书架…': 'Loading your shelf…', '没有符合当前筛选的书': 'No books match these filters',
    '试试切回「全部」格式或状态，或点筛选条里的「清除筛选」；也可以打开「全部分类统计」看看每一类的藏书数量。': 'Try switching Format or Status back to All, or click Clear Filters. You can also open All Categories to see every count.',
    '点左下角「重新整理书库」或「上传书籍」，把小说文件夹交给星流书阁。': 'Use Rescan Library or Upload Books to add your book folder.',
    'PDF 文档': 'PDF Documents', '文档 / 文本': 'Documents / Text', '其他格式': 'Other Formats', '暂无藏书': 'No books yet',
    '按状态与收藏': 'Status & Favorites', '其他大类': 'Other Categories', '全部可点击': 'All clickable', '实时': 'Live',
    '按作者': 'By Authors', '按系列': 'By Series', '按标签': 'By Tags',
    '还没有作者信息；可在书籍详情里补全作者。': 'No author info yet — add authors in book details.',
    '还没有系列信息；可在书籍详情里补全系列。': 'No series info yet — add a series in book details.',
    '还没有标签；在书籍详情里添加后，这里会自动统计每个标签的藏书数。': 'No tags yet — add tags in book details and counts appear here automatically.',
    '还没有自定义书架；点侧栏「我的书架 → 管理」可以按状态 / 格式 / 标签 / 作者 / 系列自动收书并实时计数。': 'No custom shelves yet — use My Shelves → Manage in the sidebar to collect books by status / format / tag / author / series with live counts.',
    '书架上每一个大类、小类都在这里列数字：点任意一项就能直接跳转筛选。全部数据来自本机数据库实时统计，不联网、不上传。': 'Every category and subcategory is counted here — click any item to filter the shelf. All numbers come from the local database in real time; nothing is sent online.',
    '统计口径：电子书按未隐藏的文件计数；格式大类 = 电子书 / PDF 文档 / 文档·文本 / 漫画；收藏、批注、在读等按当前账号状态计。所有数字与筛选条、侧栏完全同源，切换筛选后筛选条会显示当前视图的交叉数量。': 'Counting: visible ebooks only; format groups = Books / PDF / Documents & Text / Comics; favorites, notes and reading status follow the current account. Counts share the same source as the filter bar and sidebar; the filter bar shows cross-filtered counts after filtering.',
    '还没有作者信息': 'No author info yet', '还没有系列信息': 'No series info yet',
    '快速操作': 'Quick Actions', '操作与导航': 'Actions & Navigation', '书籍': 'Books', '输入操作或书名…': 'Type an action or book title…',
    '没有找到匹配的操作或书籍，换个关键词试试。': 'No matching actions or books. Try another keyword.',
    '打开书库分类总览': 'Open Library Overview', '聚焦顶部搜索框': 'Focus Search', '切换封面墙 / 列表视图': 'Toggle Grid / List View',
    '切换到日间模式': 'Switch to Day Mode', '切换到夜间模式': 'Switch to Night Mode', '切换到中文界面': 'Switch to Chinese',
    '打开设置 / 局域网 / 备份': 'Open Settings / LAN / Backup', '重新整理书库': 'Rescan Library', '上传书籍': 'Upload Books',
    '前往：书架': 'Go to: Library', '前往：在读': 'Go to: Reading', '前往：收藏': 'Go to: Favorites', '前往：批注笔记': 'Go to: Notes',
    '前往：阅读统计': 'Go to: Reading Stats', '前往：作者': 'Go to: Authors', '前往：系列': 'Go to: Series', '前往：整理中心': 'Go to: Curate', '前往：压缩包': 'Go to: Archives',
    '星流书阁 · 本地快速操作': 'Xingliu Shuge · Local Quick Actions', '选择': 'Select', '执行': 'Run', '快速操作（Ctrl+K）': 'Quick Actions (Ctrl+K)',
    '条': 'notes', '体检 · 去重 · 修复': 'Health · Duplicates · Repair',
    '全部': 'All'
  };
  const RES = [
    // V2.5 统计 / 总览 / 快速操作（必须放在旧版宽泛规则之前，避免只翻译前半句）
    [/^共\s*([\d,]+)\s*本电子书\s*·\s*在读\s*([\d,]+)\s*·\s*已读\s*([\d,]+)\s*·\s*收藏\s*([\d,]+)\s*·\s*(\d+)\s*种格式$/,'$1 books · $2 reading · $3 finished · $4 favorites · $5 formats'],
    [/^([\d,]+)\s*本正在读\s*·\s*共\s*([\d,]+)\s*本藏书$/,'$1 reading · $2 books total'],
    [/^([\d,]+)\s*本已收藏$/,'$1 favorites'],
    [/^按作者浏览\s*·\s*共\s*([\d,]+)\s*位作者$/,'Browse by author · $1 authors'],
    [/^按系列浏览\s*·\s*共\s*([\d,]+)\s*个系列$/,'Browse by series · $1 series'],
    [/^共\s*([\d,]+)\s*条批注\s*·\s*可搜索、编辑、导出书摘卡$/,'$1 annotations · searchable, editable and exportable'],
    [/^共\s*([\d,]+)\s*本\s*·\s*按条件自动收书$/,'$1 books · auto-collected by rules'],
    [/^共\s*([\d,]+)\s*本\s*·\s*([\d,]+)\s*种格式$/,'$1 books · $2 formats'],
    [/^共\s*([\d,]+)\s*位\s*·\s*显示前\s*(\d+)\s*位$/,'$1 authors · showing top $2'],
    [/^共\s*([\d,]+)\s*个\s*·\s*显示前\s*(\d+)\s*个$/,'$1 series · showing top $2'],
    [/^共\s*([\d,]+)\s*个标签$/,'$1 tags'],
    [/^按条件自动收书\s*·\s*(\d+)\s*个$/,'Auto-collected · $1 shelves'],
    [/^查看全部\s*([\d,]+)\s*位作者\s*→$/,'View all $1 authors →'],
    [/^查看全部\s*([\d,]+)\s*个系列\s*→$/,'View all $1 series →'],
    [/^共\s*([\d,]+)\s*位作者\s*·\s*覆盖\s*([\d,]+)\s*本次藏书$/,'$1 authors · covering $2 book entries'],
    [/^共\s*([\d,]+)\s*个系列\s*·\s*覆盖\s*([\d,]+)\s*本次藏书$/,'$1 series · covering $2 book entries'],
    [/^共\s*([\d,]+)\s*本$/,'$1 books'], [/^共\s*([\d,]+)\s*位$/,'$1 authors'], [/^共\s*([\d,]+)\s*个$/,'$1 series'], [/^共\s*([\d,]+)\s*条$/,'$1 annotations'],
    [/^打开《(.+)》$/,'Open: $1'], [/^([\d,]+)\s*本$/,'$1 books'], [/^([\d,]+)\s*位$/,'$1 authors'], [/^([\d,]+)\s*个$/,'$1'], [/^([\d,]+)\s*条$/,'$1 annotations'],
    [/^(\d+)\s*种格式$/,'$1 formats'], [/^本\s*·\s*约\s*([\d.]+)\s*亿字$/,'books · ~$1 ×100M chars'], [/^本\s*·\s*约\s*([\d.]+)\s*万字$/,'books · ~$1 ×10k chars'],
    [/^共\s*(\d+)\s*本电子书\s*·\s*已读\s*(\d+)\s*·\s*在读\s*(\d+)$/, '$1 books · $2 finished · $3 reading'],
    [/^(\d+)\s*本电子书$/, '$1 books'], [/^(\d+)\s*本$/, '$1 books'],
    [/^(\d+)\s*个合集压缩包$/, '$1 archives'], [/^(\d+)\s*天$/, '$1 days'],
    [/^已读\s*(\d+)%\s*·\s*(.+)$/, '$1% read · $2'], [/^还需\s*(.+)$/, '$1 left'],
    [/^近\s*(\d+)\s*天共\s*(.+)$/, 'Last $1 days: $2'], [/^今日\s*(.+?)\s*\/\s*目标\s*(\d+)\s*分钟$/, 'Today $1 / Goal $2 min'],
    [/^设置每日目标（当前\s*(\d+)\s*分钟）$/, 'Set Daily Goal (currently $1 min)'],
    [/^最近\s*(\d+)\s*条（(.+)）$/, 'Latest $1 ($2)'], [/^规则包：(.+?)（分章\s*(\d+)\s*·\s*密码\s*(\d+)\s*·\s*模板\s*(\d+)）$/, 'Rule pack: $1 (rules $2 · passwords $3 · templates $4)'],
    [/^(\d+)\s*本正在读$/, '$1 reading'], [/^(\d+)\s*本已收藏$/, '$1 favorites'],
    [/^共\s*(\d+)\s*组$/, '$1 groups'], [/^共\s*(\d+)\s*项/, '$1 items'],
    [/^(.+?)\s*·\s*共\s*(\d+)\s*条批注/, '$1 · $2 annotations'],
    [/^第\s*(\d+)\s*\/\s*(\d+)\s*页/, 'Page $1 / $2'], [/^第\s*(\d+)\s*章$/, 'Chapter $1'], [/^第\s*(\d+)\s*页$/, 'Page $1'],
    [/^共\s*(\d+)\s*本电子书/, '$1 books'], [/^共\s*(\d+)\s*本/, '$1 books'],
    [/预计还需\s*(.+)$/, 'Est. $1 left'],
    [/^(EPUB|TXT|PDF|MOBI|AZW3|FB2|DOCX|CBZ|CBC|CBR|CB7|CBT)\s*文档$/i, '$1 Document'],
    [/^(EPUB|TXT|PDF|MOBI|AZW3|FB2|DOCX|CBZ|CBC|CBR|CB7|CBT)\s*电子书$/i, '$1 Book'],
    [/^(EPUB|TXT|PDF|MOBI|AZW3|FB2|DOCX|CBZ|CBC|CBR|CB7|CBT)\s*文本$/i, '$1 Text'],
    [/^已复制：(.+)$/, 'Copied: $1'], [/^共\s*(\d+)\s*条批注$/, '$1 annotations'],
    [/^第\s*(\d+)\s*章$/, 'Chapter $1'], [/^第\s*(\d+)\s*节$/, 'Section $1'],
    [/^共\s*(\d+)\s*本电子书/,'$1 books'], [/^共\s*(\d+)\s*本$/,'$1 books'],
    [/^(.+?)\s*·\s*共\s*(\d+)\s*条批注/,'$1 · $2 annotations'],
    [/^共\s*(\d+)\s*组$/,'$1 groups'], [/^共\s*(\d+)\s*项/,'$1 items'],
    [/^(\d+)\s*本正在读$/,'$1 reading'], [/^(\d+)\s*本已收藏$/,'$1 favorites'],
    [/^(\d+)\s*本电子书$/,'$1 books'], [/^(\d+)\s*个合集压缩包/,'$1 archives'],
    [/^(\d+)\s*个文件/,'$1 files'], [/^(\d+)\s*项/,'$1 items'],
    [/^今日\s*(.+?)\s*\/\s*目标\s*(\d+)\s*分钟/,'Today $1 / Goal $2 min'],
    [/^已选\s*(\d+)\s*本$/,'Selected $1'], [/^命中\s*(\d+)\s*处$/,'$1 hits'],
    [/^(\d+)\s*处命中$/,'$1 hits'], [/^(\d+)\s*章$/,'$1 ch'],
    [/^(\d+)\s*\/\s*(\d+)\s*页$/,'$1 / $2 pages'], [/^(\d+)\s*\/\s*(\d+)\s*章$/,'$1 / $2 chapters'],
    [/^(.+?)\s*·\s*(\d+)\s*%\s*$/,'$1 · $2%'],
    [/^第\s*(\d+)\s*\/\s*(\d+)\s*页/,'Page $1 / $2'],
    [/^正在索引：\s*(\d+)\s*\/\s*(\d+)/,'Indexing: $1 / $2'],
    [/^已索引\s*(\d+)\s*\/\s*(\d+)\s*本/,'Indexed $1 / $2 books'],
    [/^预计还需\s*(.+)$/,'Est. remaining $1'],
    [/^(.+?)\s*分钟$/,'$1 min'], [/^(.+?)\s*小时\s*(.+?)\s*分$/,'$1 h $2 min'],
    [/^(\d+)\s*条写了想法$/,'$1 with notes'], [/^本书$/,'books'],
    [/^全部\s*(\d+)$/,'All $1'], [/^内容完全相同\s*(\d+)$/,'Identical Content $1'], [/^同名\/去符号\s*(\d+)$/,'Same Title $1'],
    [/^核心书名\s*(\d+)$/,'Core Title $1'], [/^书名相似\s*(\d+)$/,'Similar Title $1'],
    [/^(\d+)\s*项\s*·\s*(.+?)\s*·\s*文件都在书库 _书阁回收站 里，可随时恢复；默认不会自动清空$/,'$1 items · $2 · files live in the library Recycle Bin and can be restored anytime; never auto-emptied'],
    [/^(\d+)\s*个 · 未下载完整，多数无法修复，建议重新下载$/,'$1 · incomplete download, usually unrepairable — re-download recommended'],
    [/^(\d+)\s*个 · 可能是空文件或占位文件$/,'$1 · may be empty or a placeholder file'],
    [/^(\d+)\s*本 · 编辑后能按作者浏览$/,'$1 · edit metadata to browse by author'],
    [/^查看未解压压缩包（(\d+)）$/,'View Unextracted Archives ($1)'],
    [/^(\d+)\s*items?\s*·\s*(.+?)\s*·\s*文件都在书库 _书阁回收站 里，可随时恢复；默认不会自动清空$/,'$1 items · $2 · files live in the library Recycle Bin and can be restored anytime; never auto-emptied'],
    [/^速度按你最近的阅读记录估算（(.+?)）；字符进度越读越准$/,'Estimated from your recent reading records ($1); character progress makes it more accurate'],
    [/^(.+?) 起 (.+)$/,'$1: $2'],
    [/^当前语言：(.+)$/,'Language: $1'],
    [/^（管理员）\s*·\s*局域网共享已开启（仅同一 Wi-Fi \/ 局域网可访问，公网 IP 自动拒绝）$/,'(Admin) · LAN sharing On (same Wi-Fi / LAN only; public IPs rejected)'],
    [/^（普通用户）\s*·\s*局域网共享已开启（仅同一 Wi-Fi \/ 局域网可访问，公网 IP 自动拒绝）$/,'(User) · LAN sharing On (same Wi-Fi / LAN only; public IPs rejected)'],
    [/^索引 EPUB 与各类文本文档（TXT\/MD\/FB2\/HTML\/DOCX\/ODT\/RTF\/UMD\/MOBI\/AZW3 等）正文，供书架顶部「全文」搜索使用。当前配置：已开启$/,'Index the text of EPUB and text documents (TXT/MD/FB2/HTML/DOCX/ODT/RTF/UMD/MOBI/AZW3, etc.) for the top Full-text search. Current setting: On'],
    [/^索引 EPUB 与各类文本文档（TXT\/MD\/FB2\/HTML\/DOCX\/ODT\/RTF\/UMD\/MOBI\/AZW3 等）正文，供书架顶部「全文」搜索使用。当前配置：已关闭$/,'Index the text of EPUB and text documents (TXT/MD/FB2/HTML/DOCX/ODT/RTF/UMD/MOBI/AZW3, etc.) for the top Full-text search. Current setting: Off'],
    [/^星流书阁\s+(V\S+)\s+·\s+本地优先 · 完全离线 · 零遥测 · 不发起任何外部网络请求。$/,'Xingliu Shuge $1 · Local-first · Fully offline · Zero telemetry · No external network requests.']
  ];
  // 已有英文骨架但残留中文单位/术语的句子，做安全的局部替换
  const PHRASES = [
    ['字/分钟', 'chars/min'], ['字/分', 'chars/min'], ['累计', 'Total'], ['已读完', 'Finished'],
    ['待索引', 'to index'], ['自动索引', 'auto indexing'], ['已关闭自动索引', 'auto indexing off'], ['已开启自动索引', 'auto indexing on'],
    ['当前配置：', 'Current setting: '], ['已关闭', 'Off'], ['已开启', 'On'],
    ['书库 _书阁回收站 里，', 'the library Recycle Bin; '], ['文件都在', 'Files live in '], ['页眉：', 'Header: '], ['字段：', 'Fields: '],
    [' · 批注笔记 · ', ' · Annotations · '],
    ['网络策略：', 'Network policy: '], ['仅同一 Wi-Fi / 局域网私网来源可访问；公网 IP 一律 403 拒绝；不连互联网、不做端口映射', 'private LAN sources only; public IPs get 403; no internet, no port mapping'],
    ['疑似重复', 'Duplicates'], ['书库体检', 'Health Check'], ['回收站', 'Recycle Bin'], ['整理记录', 'Activity Log'],
    ['最近 8 周：', 'Last 8 weeks: '], [' 起 ', ': '],
    ['重复合并', 'duplicate merges'], ['忽略组', 'ignored groups'], ['规则等操作', 'rules and more'],
    ['文件都在书库', 'Files live in library folder'], ['可随时恢复；默认不会自动清空', 'can be restored anytime; never auto-emptied'],
    ['预览会在', 'Preview generates results in'], ['临时目录生成处理结果并查重', 'temporary folder; source folder and library stay untouched'],
    ['还没有预览任务。选好文件夹后点「先预览」。', 'No preview yet. Choose a folder and click Preview first.'],
    ['页眉 Markdown（单本导出时）', 'Markdown Header (single-book export)'], ['颜色显示名（导出时替代 yellow/green/...）', 'Color Labels (replace yellow/green/... on export)'],
    ['可用变量：', 'Available variables: '], ['。修改只影响之后导出的 Markdown / HTML 书摘卡。', '. Changes affect future Markdown / HTML quote card exports only.'],
    ['手机和电脑连接', 'Connect your phone and PC to'], ['同一个 Wi-Fi / 局域网', 'the same Wi-Fi / LAN'],
    ['，用手机相机或浏览器扫描下方二维码即可自动登录并打开星流书阁，不需要在手机上输入地址和密码。', ' then scan the QR code below to sign in and open Xingliu Shuge automatically — no URL or password typing on the phone.'],
    ['不经过互联网', 'No internet'], ['；二维码含一次性接入凭证，5 分钟内有效、只能使用一次，请勿截图发给别人。', '. One-time credential valid for 5 minutes; do not share screenshots.'],
    ['手机扫码后，星流书阁只在本机为这台设备创建登录会话；访客只能阅读，不能修改书库。二维码过期或接入成功后会自动失效。', 'Scanning creates a local session for this device on this PC; guests are read-only. The QR code expires or is invalidated after use.'],
    ['有效期 ', 'Valid for '], ['（仅本机 / 同一 Wi-Fi）', ' (local PC / same Wi-Fi only)'], ['等待手机扫码（管理员）…', 'Waiting for phone scan (Admin)…'], ['等待手机扫码（访客只读）…', 'Waiting for phone scan (Guest read-only)…'],
    ['查看运行日志（最新 200 行）', 'View Runtime Log (latest 200 lines)']
  ];
  const PARTIAL_UNITS = [
    [/(\d+(?:\.\d+)?)\s*亿字/g, '$1 ×100M chars'], [/(\d+(?:\.\d+)?)\s*万字/g, '$1 ×10k chars'],
    [/(\d+(?:\.\d+)?)\s*小时\s*(\d+)\s*分/g, '$1 hr $2 min'], [/(\d+(?:\.\d+)?)\s*秒/g, '$1 sec'], [/(\d+(?:\.\d+)?)\s*分钟/g, '$1 min'],
    [/(\d+)\s*字\/分钟/g, '$1 chars/min'], [/(\d+)\s*字/g, '$1 chars'], [/(\d+)\s*本/g, '$1 books'],
    [/(\d+)\s*组/g, '$1 groups'], [/(\d+)\s*项/g, '$1 items'], [/(\d+)\s*个/g, '$1'], [/(\d+)\s*条/g, '$1'],
    [/(\d+)\s*章/g, '$1 ch'], [/(\d+)\s*页/g, '$1 pages'], [/(\d+)\s*天/g, '$1 days'], [/(\d+)\s*周/g, '$1 weeks'],
    [/(\d+)\s*行/g, '$1 lines'], [/(\d+)\s*次/g, '$1 times'], [/共\s*(\d+)\s*本/g, '$1 books']
  ];
  function translatePartial(s) {
    let out = s;
    for (const [from, to] of PHRASES) { if (out.indexOf(from) >= 0) out = out.split(from).join(to); }
    for (const [rx, rep] of PARTIAL_UNITS) out = out.replace(rx, rep);
    return out;
  }
  function translateText(raw) {
    if (lang !== 'en') return raw;
    const m = /^(\s*)([\s\S]*?)(\s*)$/.exec(String(raw == null ? '' : raw));
    if (!m) return raw;
    const core = m[2];
    if (!core) return raw;
    if (MAP[core]) return m[1] + MAP[core] + m[3];
    let out = core;
    for (const [rx, rep] of RES) { if (rx.test(out)) { out = out.replace(rx, rep); break; } }
    if (/[\u4e00-\u9fff]/.test(out)) out = translatePartial(out);
    return out === core ? raw : (m[1] + out + m[3]);
  }
  const SKIP_TAGS = { SCRIPT: 1, STYLE: 1, NOSCRIPT: 1, TEXTAREA: 1, CODE: 1, PRE: 1 };
  const SKIP_SEL = '#r-content, #r-pdfreflow, #r-pdftextlayer, .quote, .aq, .note-quote, .toc-i .tt, .hit-item .hs, .card .cover .ph, .card .ctitle, .list .rtitle, .continue-card .cc-title, .book-title, .title, .series-name, .minfo h2, .r-title, .mcover .ph, .facet-card .fn, .note-book .nt, .note-book .na, .ov-tags .ov-pill span, .ov-shelf .nm';
  function walk(root) {
    if (lang !== 'en' || !root) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(n) {
        const p = n.parentElement;
        if (!p || SKIP_TAGS[p.tagName]) return NodeFilter.FILTER_REJECT;
        if (p.closest && p.closest(SKIP_SEL)) return NodeFilter.FILTER_REJECT;
        if (!n.nodeValue || !/[\u4e00-\u9fff]/.test(n.nodeValue)) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    const nodes = []; let n;
    while ((n = walker.nextNode())) nodes.push(n);
    for (const node of nodes) {
      const t = translateText(node.nodeValue);
      if (t !== node.nodeValue) node.nodeValue = t;
    }
    const attrs = ['placeholder', 'title', 'aria-label'];
    if (root.querySelectorAll) {
      for (const el of root.querySelectorAll('[placeholder],[title],[aria-label]')) {
        if (el.closest && el.closest(SKIP_SEL)) continue;
        // 带用户数据（书名/作者/标签/书架名）的元素不翻译 title / aria-label，避免用户内容恰好等于词典词时被误译
        if (el.closest && el.closest('[data-id],[data-book],[data-name],[data-tag],[data-shelf]')) continue;
        for (const a of attrs) {
          const v = el.getAttribute(a);
          if (v && /[\u4e00-\u9fff]/.test(v)) { const tv = translateText(v); if (tv !== v) el.setAttribute(a, tv); }
        }
      }
    }
  }
  let pending = false;
  function schedule() {
    if (lang !== 'en' || pending) return;
    pending = true;
    setTimeout(() => {
      pending = false;
      walk(document.body);
      enhanceA11y();
    }, 60);
  }
  function enhanceA11y() {
    // 侧栏导航键盘可达 + 语义
    document.querySelectorAll('.nav-item').forEach(el => {
      if (!el.hasAttribute('role')) el.setAttribute('role', 'link');
      if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '0');
      if (!el.hasAttribute('aria-label')) {
        const sp = el.querySelector('span'); const txt = sp ? sp.textContent.trim() : '';
        if (txt) el.setAttribute('aria-label', translateText(txt));
      }
    });
    document.querySelectorAll('button').forEach(b => {
      if (!b.hasAttribute('aria-label') && !b.getAttribute('title')) {
        const t = (b.textContent || '').trim(); if (t) b.setAttribute('title', t);
      }
    });
    const modal = document.querySelector('#modal');
    if (modal) { if (!modal.hasAttribute('role')) modal.setAttribute('role', 'dialog'); modal.setAttribute('aria-modal', 'true'); }
    const side = document.querySelector('#side'); if (side) { side.setAttribute('aria-label', lang === 'en' ? 'Main navigation' : '主导航'); }
    const main = document.querySelector('#main'); if (main) { main.setAttribute('role', 'main'); }
    const rd = document.querySelector('#reader'); if (rd) { rd.setAttribute('role', 'dialog'); rd.setAttribute('aria-label', lang === 'en' ? 'Reader' : '阅读器'); }
  }
  window.I18N = {
    get lang() { return lang; },
    t: translateText,
    translate: translateText,
    setLang(v) { lang = v === 'en' ? 'en' : 'zh'; localStorage.setItem(STORE, lang); document.documentElement.lang = lang === 'en' ? 'en' : 'zh-CN'; },
    toggle() { this.setLang(lang === 'en' ? 'zh' : 'en'); location.reload(); },
    refresh: schedule,
    enhanceA11y
  };
  document.documentElement.lang = lang === 'en' ? 'en' : 'zh-CN';
  function boot() {
    enhanceA11y();
    const btn = document.querySelector('#btn-lang');
    if (btn) {
      const lbl = btn.querySelector('#lang-label'); if (lbl) lbl.textContent = lang === 'en' ? '中文' : 'English';
      btn.addEventListener('click', () => window.I18N.toggle());
    }
    const mainv = document.querySelector('#view');
    if (mainv) new MutationObserver(schedule).observe(mainv, { childList: true, subtree: true, characterData: true });
    const modal = document.querySelector('#modal');
    if (modal) new MutationObserver(schedule).observe(modal, { childList: true, subtree: true, characterData: true });
    const reader = document.querySelector('#reader');
    if (reader) new MutationObserver(schedule).observe(reader, { childList: true, subtree: true, characterData: true });
    const toast = document.querySelector('#toast');
    if (toast) new MutationObserver(schedule).observe(toast, { childList: true, subtree: true, characterData: true });
    const side = document.querySelector('#side');
    if (side) new MutationObserver(schedule).observe(side, { childList: true, subtree: true, characterData: true });
    if (lang === 'en') setTimeout(schedule, 100);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();