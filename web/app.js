/* ============================================================
   星流书阁 · 设置中心（v3.1）
   本地优先：设置先落本机 localStorage，再尽力同步 /api/settings/prefs；
   后端未就绪或请求失败时，本机设置仍然可用，页面不报错、不堵塞。
   本文件不引入任何外链 / eval / 任意 CSS / JS 注入。
============================================================ */
(function () {
  'use strict';

  var esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };

  var LS_KEY = 'shuge_prefs';
  var EXPORT_MARK = 'shuge-prefs';
  var EXPORT_VERSION = 1;

  /* ---------- 字段清洗与默认值（未知字段忽略，极值钳制） ---------- */
  var num = function (v, d, lo, hi) {
    v = +v;
    if (!isFinite(v)) return d;
    return Math.max(lo, Math.min(hi, v));
  };
  var int = function (v, d, lo, hi) { return Math.round(num(v, d, lo, hi)); };
  var str = function (v, d, ok) {
    v = String(v == null ? '' : v).trim();
    if (!v) return d;
    return ok.indexOf(v) >= 0 ? v : d;
  };
  var bool = function (v, d) { return typeof v === 'boolean' ? v : (v == null ? d : !!v); };
  var hexColor = function (v, d) {
    v = String(v == null ? '' : v).trim();
    if (/^#[0-9a-fA-F]{6}$/.test(v)) return v.toLowerCase();
    if (/^#[0-9a-fA-F]{3}$/.test(v)) return v.toLowerCase();
    return d;
  };

  /* schema: type 决定控件；clean 负责把外部值夹紧到合法范围 */
  var SCHEMA = {
    reading: [
      { key: 'ff', label: '字体', desc: '正文字体：宋体 / 黑体 / 楷体 / 系统默认', keywords: 'font 字体 song hei kai system 宋体 黑体 楷体', type: 'seg', options: [['serif', '宋体'], ['sans', '黑体'], ['kai', '楷体'], ['system', '系统默认']], def: 'serif', clean: function (v) { return str(v, 'serif', ['serif', 'sans', 'kai', 'system']); } },
      { key: 'fs', label: '字号', desc: '正文字号（14–32 px）', keywords: 'font size 字号 大小 A+ A-', type: 'slider', min: 14, max: 32, step: 1, def: 20, clean: function (v) { return int(v, 20, 14, 32); } },
      { key: 'lh', label: '行距', desc: '行与行之间的松紧', keywords: 'line height 行距 行间距', type: 'slider', min: 1.2, max: 3.0, step: 0.05, def: 1.9, clean: function (v) { return Math.round(num(v, 1.9, 1.2, 3.0) * 100) / 100; } },
      { key: 'ds', label: '段距', desc: '段落之间的间距（em）', keywords: 'paragraph spacing 段距 段落', type: 'slider', min: 0.4, max: 1.8, step: 0.05, def: 0.95, clean: function (v) { return Math.round(num(v, 0.95, 0.4, 1.8) * 100) / 100; } },
      { key: 'ind', label: '首行缩进', desc: '每段开头缩进两字', keywords: 'indent 缩进 首行', type: 'toggle', def: 1, clean: function (v) { return bool(v, true) ? 1 : 0; } },
      { key: 'w', label: '版心宽度', desc: '正文一行最大宽度（480–1400 px）', keywords: 'measure width 版心 宽度 一行', type: 'slider', min: 480, max: 1400, step: 20, def: 720, clean: function (v) { return int(v, 720, 480, 1400); } },
      { key: 'margin', label: '左右页边距', desc: '正文到屏幕两侧的留白（12–60 px）', keywords: 'margin 边距 留白 padding', type: 'number', min: 12, max: 60, step: 1, def: 34, advanced: true, clean: function (v) { return int(v, 34, 12, 60); } },
      { key: 'align', label: '对齐方式', desc: '两端对齐或靠左对齐', keywords: 'align justify left 对齐 两端 靠左', type: 'seg', options: [['justify', '两端对齐'], ['left', '靠左对齐']], def: 'justify', advanced: true, clean: function (v) { return str(v, 'justify', ['justify', 'left']); } },
      { key: 'dp', label: '双页排版', desc: '宽屏上左右两栏并排显示', keywords: 'double page 双页 两栏 并排', type: 'toggle', def: false, clean: function (v) { return bool(v, false); } },
      { key: 'th', label: '阅读底色', desc: '纸张 / 护眼 / 夜黑等阅读背景', keywords: 'theme background color 底色 背景 护眼 夜间', type: 'theme', def: 'paper', clean: function (v) { return str(v, 'paper', ['paper', 'green', 'night', 'sepia']); } },
      { key: 'customBg', label: '自定义背景色', desc: '覆盖阅读底色的自定义颜色（留空跟随底色）', keywords: 'custom background color 自定义 背景色 颜色', type: 'color', def: '', advanced: true, clean: function (v) { return hexColor(v, ''); } },
      { key: 'wpDim', label: '壁纸暗化', desc: '阅读壁纸压暗程度（0.15–0.8）', keywords: 'wallpaper dim 壁纸 暗化 压暗', type: 'slider', min: 0.15, max: 0.8, step: 0.05, def: 0.45, advanced: true, clean: function (v) { return Math.round(num(v, 0.45, 0.15, 0.8) * 100) / 100; } },
      { key: 'wpBlur', label: '壁纸模糊强度', desc: '阅读壁纸高斯模糊强度（0–12 px）', keywords: 'wallpaper blur 壁纸 模糊', type: 'slider', min: 0, max: 12, step: 1, def: 0, advanced: true, clean: function (v) { return int(v, 0, 0, 12); } },
      { key: 'autoHideChrome', label: '沉浸时自动显隐工具栏', desc: '沉浸全屏时轻点正文隐藏工具栏，再点恢复；普通阅读顶栏常驻', keywords: 'auto hide toolbar chrome 工具栏 自动 显隐 隐藏', type: 'toggle', def: true, clean: function (v) { return bool(v, true); } },
      { key: 'autoMarkReading', label: '打开书自动标在读', desc: '打开一本书时自动把状态标为在读', keywords: 'auto mark reading 在读 自动 标记', type: 'toggle', def: true, advanced: true, clean: function (v) { return bool(v, true); } },
      { key: 'autoMarkDone', label: '读完自动标已读', desc: '进度到末尾时自动标为已读', keywords: 'auto mark done 已读 读完 自动', type: 'toggle', def: true, advanced: true, clean: function (v) { return bool(v, true); } },
      { key: 'swipe', label: '翻章防误触灵敏度', desc: '低：更容易翻章；高：更不容易误触（不弱于默认安全阈值）', keywords: 'swipe sensitivity touch 翻章 滑动 误触 灵敏度', type: 'seg', options: [['low', '低'], ['mid', '中'], ['high', '高']], def: 'mid', clean: function (v) { return str(v, 'mid', ['low', 'mid', 'high']); } }
    ],
    shelf: [
      { key: 'layout', label: '书架视图', desc: '封面墙网格、列表行或立体书架', keywords: 'layout grid list shelf3d 3d 视图 网格 列表 立体', type: 'seg', options: [['grid', '网格'], ['list', '列表'], ['shelf3d', '立体书架']], def: 'grid', clean: function (v) { return str(v, 'grid', ['grid', 'list', 'shelf3d']); } },
      { key: 'cardSize', label: '卡片尺寸', desc: '书架卡片封面大小', keywords: 'card size cover 卡片 尺寸 封面 大小', type: 'seg', options: [['small', '小'], ['normal', '标准'], ['large', '大']], def: 'normal', clean: function (v) { return str(v, 'normal', ['small', 'normal', 'large']); } },
      { key: 'density', label: '卡片密度', desc: '卡片之间的疏密程度', keywords: 'density compact loose 密度 紧凑 疏松', type: 'seg', options: [['compact', '紧凑'], ['normal', '标准'], ['loose', '疏松']], def: 'normal', clean: function (v) { return str(v, 'normal', ['compact', 'normal', 'loose']); } },
      { key: 'pageSize', label: '每页数量', desc: '书架一次加载显示的册数（60 / 100 / 200）', keywords: 'page size limit per page 每页 数量 加载', type: 'select', options: [['60', '60 本'], ['100', '100 本'], ['200', '200 本']], def: 100, advanced: true, clean: function (v) { return int(v, 100, 60, 200); } },
      { key: 'sort', label: '默认排序', desc: '书架默认按什么排序', keywords: 'sort order 默认排序 最近 书名 大小 进度', type: 'select', options: [['recent', '最近阅读'], ['added', '最近入库'], ['title', '书名'], ['size', '大小'], ['progress', '进度'], ['author', '作者'], ['words', '字数']], def: 'recent', clean: function (v) { return str(v, 'recent', ['recent', 'added', 'title', 'size', 'progress', 'author', 'words']); } },
      { key: 'view', label: '启动默认视图', desc: '打开星流书阁时进入的页面', keywords: 'default view home startup 启动 默认 页面 视图', type: 'select', options: [['shelf', '书架'], ['reading', '在读'], ['fav', '收藏'], ['notes', '批注笔记']], def: 'shelf', advanced: true, clean: function (v) { return str(v, 'shelf', ['shelf', 'reading', 'fav', 'notes']); } },
      { key: 'rememberPos', label: '记住上次位置', desc: '返回书架时恢复上次滚动位置', keywords: 'remember scroll position 记住 位置 滚动', type: 'toggle', def: true, advanced: true, clean: function (v) { return bool(v, true); } },
      { key: 'continueCard', label: '继续阅读卡片', desc: '书架顶部显示「继续阅读」横条', keywords: 'continue reading card 继续阅读 卡片 横条', type: 'toggle', def: true, clean: function (v) { return bool(v, true); } },
      { key: 'showAuthor', label: '显示作者', desc: '卡片上显示作者名', keywords: 'show author 作者 显示', type: 'toggle', def: true, clean: function (v) { return bool(v, true); } },
      { key: 'showSeries', label: '显示系列', desc: '卡片上显示所属系列', keywords: 'show series 系列 显示', type: 'toggle', def: true, advanced: true, clean: function (v) { return bool(v, true); } },
      { key: 'showProgress', label: '显示进度', desc: '卡片上显示阅读进度', keywords: 'show progress 进度 显示', type: 'toggle', def: true, clean: function (v) { return bool(v, true); } },
      { key: 'showTags', label: '显示标签', desc: '卡片上显示标签', keywords: 'show tags 标签 显示', type: 'toggle', def: true, advanced: true, clean: function (v) { return bool(v, true); } },
      { key: 'zoom', label: '界面缩放', desc: '整体界面大小（90%–120%）', keywords: 'zoom scale font size 缩放 界面 大小', type: 'slider', min: 90, max: 120, step: 5, def: 100, clean: function (v) { return int(v, 100, 90, 120); } },
      { key: 'theme', label: '外观主题', desc: '浅色 / 深色 / 跟随系统', keywords: 'theme light dark system 主题 浅色 深色 跟随系统', type: 'seg', options: [['dark', '深色'], ['light', '浅色'], ['system', '跟随系统']], def: 'system', clean: function (v) { return str(v, 'system', ['dark', 'light', 'system']); } },
      { key: 'reduceMotion', label: '减少动效', desc: '尽量关闭界面过渡动画', keywords: 'reduce motion animation 动效 动画 减少', type: 'toggle', def: false, clean: function (v) { return bool(v, false); } },
      { key: 'shelfWpOn', label: '书架壁纸', desc: '把本机图片铺在书架背景；仅保存在本机浏览器，不上传、不联网', keywords: 'shelf wallpaper 书架 壁纸 背景图 图片', type: 'toggle', def: false, clean: function (v) { return bool(v, false); } },
      { key: 'shelfWpDim', label: '书架壁纸暗化', desc: '书架壁纸压暗程度（0.15–0.8）', keywords: 'shelf wallpaper dim 书架 壁纸 暗化 压暗', type: 'slider', min: 0.15, max: 0.8, step: 0.05, def: 0.45, advanced: true, clean: function (v) { return Math.round(num(v, 0.45, 0.15, 0.8) * 100) / 100; } },
      { key: 'shelfWpBlur', label: '书架壁纸模糊强度', desc: '书架壁纸高斯模糊强度（0–12 px）', keywords: 'shelf wallpaper blur 书架 壁纸 模糊', type: 'slider', min: 0, max: 12, step: 1, def: 0, advanced: true, clean: function (v) { return int(v, 0, 0, 12); } }
    ],
    library: [
      { key: 'autoScan', label: '启动自动扫描', desc: '打开程序时自动整理书库文件夹', keywords: 'auto scan startup 启动 扫描 整理', type: 'toggle', def: true, clean: function (v) { return bool(v, true); } },
      { key: 'autoExtract', label: '导入自动解压', desc: '导入压缩包时自动解压并入库', keywords: 'auto extract archive 解压 压缩包 导入', type: 'toggle', def: true, clean: function (v) { return bool(v, true); } },
      { key: 'authorFromName', label: '按文件名补作者', desc: '文件名含「书名 - 作者」时自动拆分作者', keywords: 'author filename 作者 文件名 拆分 补全', type: 'toggle', def: true, clean: function (v) { return bool(v, true); } },
      { key: 'coverPlaceholder', label: '自动生成封面占位', desc: '没有封面时用书名生成渐变占位封面', keywords: 'cover placeholder 封面 占位 生成', type: 'toggle', def: true, clean: function (v) { return bool(v, true); } },
      { key: 'backupWhen', label: '自动备份时机', desc: '什么时候自动创建完整备份', keywords: 'backup auto when 备份 时机 自动 每日 关闭', type: 'seg', options: [['scan', '每次扫描前'], ['daily', '每天首次启动'], ['close', '关闭程序时']], def: 'scan', clean: function (v) { return str(v, 'scan', ['scan', 'daily', 'close']); } },
      { key: 'backupKeep', label: '备份保留份数', desc: '自动备份最多保留份数（1–30）', keywords: 'backup keep copies 备份 保留 份数', type: 'number', min: 1, max: 30, step: 1, def: 7, clean: function (v) { return int(v, 7, 1, 30); } },
      { key: 'fts', label: '自动全文索引', desc: '扫描后后台建立正文索引，供顶部「全文」搜索', keywords: 'fulltext index fts 全文 索引 搜索', type: 'toggle', def: true, clean: function (v) { return bool(v, true); } }
    ],
    network: [
      { key: 'port', label: '服务端口', desc: '局域网访问端口（1024–65535），改后需重启程序生效', keywords: 'port 端口 局域网 访问', type: 'number', min: 1024, max: 65535, step: 1, def: 8765, clean: function (v) { return int(v, 8765, 1024, 65535); } }
    ],
    /* 本机豆包没有前端 prefs 项：开关由 /api/assistant/settings 专用接口驱动，
       避免出现「界面能点、后端没动」的假开关；本组只渲染 scLegacyHtml 的真实控制区。 */
    assistant: []
  };

  var GROUP_ORDER = ['reading', 'shelf', 'library', 'network', 'assistant'];
  var GROUP_TITLES = {
    reading: '阅读',
    shelf: '外观',
    library: '书库与备份',
    network: '局域网与共享',
    assistant: '本机豆包'
  };

  /* 功能开关：默认全开；核心阅读 / 书库基础管理 / 备份恢复 / 安全能力不可关 */
  var FEATURE_SECS = ['阅读', '书库与整理', '局域网与自动化', '外观与辅助'];
  var FEATURES = [
    { key: 'reader_tts', sec: '阅读', label: '朗读（TTS）', desc: '关闭后阅读器顶部朗读按钮、选字朗读项与相关快捷键停用；书本文字与批注保留。', keywords: 'tts read aloud 朗读 语音 播放' },
    { key: 'reader_annot', sec: '阅读', label: '批注与想法', desc: '关闭后批注按钮、批注标签页、选字批注项与写想法弹窗隐藏；已有批注仍在笔记页可查。', keywords: 'annot note highlight 批注 想法 高亮 选字' },
    { key: 'reader_bookmark', sec: '阅读', label: '书签', desc: '关闭后书签按钮与书签标签页隐藏；已存书签保留。', keywords: 'bookmark 书签' },
    { key: 'reader_search', sec: '阅读', label: '书内搜索', desc: '关闭后阅读器搜索按钮与搜索标签页隐藏；不影响书架搜索。', keywords: 'search in book 书内 搜索 查找' },
    { key: 'reader_wallpaper', sec: '阅读', label: '阅读壁纸', desc: '关闭后阅读设置里的壁纸选项隐藏；已存壁纸保留在本机。', keywords: 'wallpaper 壁纸 背景图' },
    { key: 'reader_reflow', sec: '阅读', label: 'PDF 文本重排', desc: '关闭后 PDF 重排按钮隐藏；原书页面阅读不受影响。', keywords: 'pdf reflow 重排 排版' },
    { key: 'sidebar_stats', sec: '书库与整理', label: '阅读统计', desc: '关闭后侧栏「阅读统计」入口与快捷命令消失；统计数据保留。', keywords: 'stats chart 统计 图表' },
    { key: 'sidebar_notes', sec: '书库与整理', label: '批注笔记页', desc: '关闭后侧栏「批注笔记」入口消失；批注内容不删除。', keywords: 'notes 笔记 批注' },
    { key: 'sidebar_authors', sec: '书库与整理', label: '作者浏览', desc: '关闭后侧栏「作者」入口消失；作者信息保留。', keywords: 'authors 作者' },
    { key: 'sidebar_series', sec: '书库与整理', label: '系列浏览', desc: '关闭后侧栏「系列」入口消失；系列信息保留。', keywords: 'series 系列' },
    { key: 'sidebar_archives', sec: '书库与整理', label: '压缩包', desc: '关闭后侧栏「压缩包」入口消失；压缩文件保留在书库目录。', keywords: 'archives zip 压缩包 归档' },
    { key: 'organizer', sec: '书库与整理', label: '整理中心', desc: '关闭后侧栏「整理中心」入口与顶栏「总览」按钮消失；整理规则保留。', keywords: 'organizer curate overview 整理 中心 总览' },
    { key: 'batch', sec: '书库与整理', label: '批量管理', desc: '关闭后顶栏「批量」按钮与批量操作条隐藏；仍可单本管理。', keywords: 'batch select 批量 选择' },
    { key: 'upload', sec: '书库与整理', label: '上传书籍', desc: '关闭后侧栏上传按钮隐藏；仍可通过扫描书库目录导入。', keywords: 'upload import 上传 导入' },
    { key: 'continue_card', sec: '书库与整理', label: '首页继续阅读卡', desc: '关闭后书架顶部继续阅读横条隐藏；阅读进度保留。', keywords: 'continue card 继续阅读 卡片 首页' },
    { key: 'lan_share', sec: '局域网与自动化', label: '局域网共享', desc: '复用原共享开关；关闭后回到本机模式，其它设备不可访问。书库数据不删。', keywords: 'lan share 局域网 共享 设备' },
    { key: 'assistant', sec: '局域网与自动化', label: '本机豆包自动化', desc: '复用原只读/整理开关；关闭后只读，不做写操作。令牌与记录保留。', keywords: 'assistant 本机豆包 自动化 整理' },
    { key: 'auto_backup', sec: '局域网与自动化', label: '自动备份', desc: '复用原自动备份开关；关闭后不再自动备份，可手动创建；备份文件保留。', keywords: 'backup auto 自动备份' },
    { key: 'quick_cmd', sec: '外观与辅助', label: '快捷命令面板', desc: '关闭后 ⌘ 按钮与 Ctrl+K 面板停用，对应快捷键不触发。', keywords: 'command palette quick cmd 快捷 命令 面板 ctrl k' }
  ];
  var FEATURE_KEYS = FEATURES.map(function (f) { return f.key; });
  function cleanFeatures(raw) {
    var out = {};
    FEATURE_KEYS.forEach(function (k) { out[k] = true; });
    if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
      FEATURE_KEYS.forEach(function (k) {
        if (Object.prototype.hasOwnProperty.call(raw, k)) out[k] = !!raw[k];
      });
    }
    return out;
  }

  var bridge = null;   // 由 app.js 注入：对接既有状态 / 后端动作
  var state = null;    // 本机权威 prefs（已清洗）

  function defaults() {
    var out = {};
    GROUP_ORDER.forEach(function (g) {
      out[g] = {};
      SCHEMA[g].forEach(function (f) { out[g][f.key] = f.def; });
    });
    out.features = cleanFeatures(null);
    return out;
  }

  function cleanGroup(group, raw) {
    var out = {};
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return out;
    SCHEMA[group].forEach(function (f) {
      if (Object.prototype.hasOwnProperty.call(raw, f.key)) out[f.key] = f.clean(raw[f.key]);
    });
    // 未知字段一律忽略，不保留、不下发
    return out;
  }

  function cleanAll(raw) {
    var out = defaults();
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return out;
    GROUP_ORDER.forEach(function (g) {
      out[g] = Object.assign(out[g], cleanGroup(g, raw[g]));
    });
    out.features = cleanFeatures(raw.features);
    return out;
  }

  function readLocal() {
    try {
      var s = localStorage.getItem(LS_KEY);
      if (!s) return null;
      var j = JSON.parse(s);
      if (!j || typeof j !== 'object') return null;
      return cleanAll(j.prefs || j);
    } catch (e) { return null; }
  }
  function writeLocal(prefs) {
    try { localStorage.setItem(LS_KEY, JSON.stringify({ app: EXPORT_MARK, version: EXPORT_VERSION, prefs: prefs })); } catch (e) {}
  }

  function get(group, key) {
    if (bridge && typeof bridge.get === 'function') {
      var v = bridge.get(group, key);
      if (v !== undefined) return v;
    }
    return state && state[group] ? state[group][key] : undefined;
  }
  function def(group, key) {
    var f = SCHEMA[group] ? SCHEMA[group].find(function (x) { return x.key === key; }) : null;
    return f ? f.def : undefined;
  }
  function isModified(group, key) {
    if (!SCHEMA[group]) return false;
    var cur = get(group, key), d = def(group, key);
    if (typeof d === 'boolean') return !!cur !== !!d;
    return String(cur) !== String(d);
  }

  /* ---------- 服务端规范字段（camelCase）与本机短键互转，兼容 /api/settings/prefs ---------- */
  function toServerGroup(group, vals) {
    vals = vals || {};
    if (group === 'reading') {
      var bgMap = { paper: '#f3ede0', green: '#e6efe0', night: '#1a1a1a', sepia: '#f0e6d2' };
      return {
        font: ({ serif: 'song', sans: 'hei', kai: 'kai', system: 'system' })[vals.ff] || 'song',
        fontSize: vals.fs, lineHeight: vals.lh, paraSpacing: vals.ds, indent: vals.ind,
        pageWidth: vals.w, pageMargin: vals.margin, justify: vals.align === 'justify', dualPage: !!vals.dp,
        bgColor: (/^#[0-9a-fA-F]{6}$/.test(vals.customBg || '') ? vals.customBg : (bgMap[vals.th] || '#f3ede0')),
        wallpaperDim: Math.max(0, Math.min(80, Math.round((+vals.wpDim || 0.45) * 100))),
        wallpaperBlur: vals.wpBlur, autoHideToolbar: !!vals.autoHideChrome,
        autoMarkReading: !!vals.autoMarkReading, autoMarkRead: !!vals.autoMarkDone,
        edgeFlipSensitivity: vals.swipe || 'mid', perBookOverride: !!vals.perBookOverride
      };
    }
    if (group === 'shelf') {
      return {
        layout: vals.layout, cardSize: ({ small: 0.8, normal: 1.0, large: 1.25 })[vals.cardSize] || 1.0,
        density: vals.density || 'normal', pageSize: vals.pageSize,
        defaultSort: ({ recent: 'recent', title: 'title', author: 'author', progress: 'progress' })[vals.sort] || 'recent',
        defaultView: ({ shelf: 'shelf', reading: 'reading', fav: 'fav', notes: 'shelf' })[vals.view] || 'shelf',
        rememberPosition: !!vals.rememberPos, showContinue: !!vals.continueCard,
        showAuthor: !!vals.showAuthor, showSeries: !!vals.showSeries, showProgress: !!vals.showProgress,
        showTags: !!vals.showTags, uiScale: vals.zoom, theme: vals.theme, reduceMotion: !!vals.reduceMotion
      };
    }
    if (group === 'library') {
      return {
        autoScanOnStart: !!vals.autoScan, autoUnpack: !!vals.autoExtract,
        autoAuthorFromFilename: !!vals.authorFromName, autoPlaceholderCover: !!vals.coverPlaceholder,
        backupTiming: ({ scan: 'before_scan', daily: 'daily', close: 'close' })[vals.backupWhen] || 'daily',
        backupKeep: vals.backupKeep, ftsEnabled: !!vals.fts
      };
    }
    if (group === 'network') return { port: vals.port === 8765 ? 0 : vals.port };
    if (group === 'assistant') return null;
    return vals;
  }
  function fromServerPrefs(sp) {
    sp = sp && typeof sp === 'object' ? sp : {};
    var out = {};
    if (sp.reading && typeof sp.reading === 'object') {
      var r = sp.reading;
      var th = ({ '#f3ede0': 'paper', '#e6efe0': 'green', '#1a1a1a': 'night', '#f0e6d2': 'sepia' })[String(r.bgColor || '').toLowerCase()] || 'paper';
      out.reading = {
        ff: ({ song: 'serif', hei: 'sans', kai: 'kai', system: 'system' })[r.font] || 'serif',
        fs: r.fontSize, lh: r.lineHeight, ds: r.paraSpacing, ind: r.indent, w: r.pageWidth, margin: r.pageMargin,
        align: r.justify === false ? 'left' : 'justify', dp: !!r.dualPage, th: th, customBg: '',
        wpDim: r.wallpaperDim != null ? Math.max(0.15, Math.min(0.8, r.wallpaperDim / 100)) : undefined,
        wpBlur: r.wallpaperBlur, autoHideChrome: r.autoHideToolbar, autoMarkReading: r.autoMarkReading,
        autoMarkDone: r.autoMarkRead, swipe: r.edgeFlipSensitivity, perBookOverride: !!r.perBookOverride
      };
    }
    if (sp.shelf && typeof sp.shelf === 'object') {
      var sh = sp.shelf;
      out.shelf = {
        layout: sh.layout, cardSize: sh.cardSize <= 0.9 ? 'small' : (sh.cardSize >= 1.15 ? 'large' : 'normal'),
        density: sh.density || 'normal', pageSize: sh.pageSize, sort: sh.defaultSort, view: sh.defaultView,
        rememberPos: sh.rememberPosition, continueCard: sh.showContinue, showAuthor: sh.showAuthor,
        showSeries: sh.showSeries, showProgress: sh.showProgress, showTags: sh.showTags,
        zoom: sh.uiScale, theme: sh.theme, reduceMotion: sh.reduceMotion
      };
    }
    if (sp.library && typeof sp.library === 'object') {
      var l = sp.library;
      out.library = {
        autoScan: l.autoScanOnStart, autoExtract: l.autoUnpack, authorFromName: l.autoAuthorFromFilename,
        coverPlaceholder: l.autoPlaceholderCover,
        backupWhen: ({ before_scan: 'scan', daily: 'daily', close: 'close', never: 'close' })[l.backupTiming] || 'daily',
        backupKeep: l.backupKeep, fts: l.ftsEnabled
      };
    }
    if (sp.network && typeof sp.network === 'object') {
      out.network = { port: sp.network.port ? sp.network.port : 8765 };
      if (sp.network.assistantEnabled != null) out.assistant = { allowWrite: !!sp.network.assistantEnabled };
    }
    return out;
  }
  function toServerPrefs() {
    state = state || defaults();
    return {
      reading: toServerGroup('reading', state.reading),
      shelf: toServerGroup('shelf', state.shelf),
      library: toServerGroup('library', state.library),
      network: { port: (state.network && state.network.port === 8765 ? 0 : (state.network && state.network.port)) || 0,
                 assistantEnabled: !!(typeof S !== 'undefined' && S.config ? S.config.assistant_enabled : (state.assistant && state.assistant.allowWrite)) },
      features: cleanFeatures(state.features)
    };
  }

  var SC = {
    SCHEMA: SCHEMA,
    GROUPS: GROUP_ORDER,
    GROUP_TITLES: GROUP_TITLES,

    /* 由 app.js 注册既有状态桥接：get(group,key) / set(group,key,value) / apply(group) */
    setBridge: function (b) { bridge = b || null; },

    init: function () {
      state = cleanAll(readLocal());
      // 尽力从后端拉取；失败则保留本机默认 / 本地缓存，不报错堵塞
      this.fetchFromServer().catch(function () {});
    },

    fetchFromServer: function () {
      var self = this;
      return fetch('/api/settings/prefs', { headers: { 'Accept': 'application/json' } })
        .then(function (r) { if (!r.ok) throw new Error('http ' + r.status); return r.json(); })
        .then(function (j) {
          var server = cleanAll(Object.assign(defaults(), fromServerPrefs((j && j.prefs) || j)));
          var base = state || cleanAll(readLocal());
          var hadLocal = false;
          try { hadLocal = !!localStorage.getItem(LS_KEY); } catch (e) {}
          Object.keys(server).forEach(function (g) {
            if (typeof server[g] !== 'object' || server[g] == null) return;
            if (g === 'features') {
              base.features = Object.assign({}, server.features, hadLocal ? (base.features || {}) : {});
              return;
            }
            // 本机已有显式设置时本地优先；首次无本机缓存则采纳服务端
            base[g] = hadLocal ? Object.assign({}, server[g], base[g]) : server[g];
          });
          state = cleanAll(base);
          writeLocal(state);
          if (bridge && typeof bridge.applyAll === 'function') bridge.applyAll();
        });
    },

    /* 读取当前有效 prefs（深拷贝，供导出 / 回归断言） */
    snapshot: function () {
      var out = {};
      GROUP_ORDER.forEach(function (g) {
        out[g] = {};
        SCHEMA[g].forEach(function (f) { out[g][f.key] = get(g, f.key); });
      });
      out.features = cleanFeatures(state && state.features);
      return out;
    },
    featureOn: function (key) {
      if (!state || !state.features) return true;
      return state.features[key] !== false;
    },
    featureSet: function (key, on) {
      if (FEATURE_KEYS.indexOf(key) < 0) return;
      if (!state.features) state.features = cleanFeatures(null);
      state.features[key] = !!on;
      writeLocal(state);
      var patch = { features: cleanFeatures(state.features) };
      this.pushPatch(patch, null).catch(function () {});
      if (bridge && typeof bridge.applyFeatures === 'function') bridge.applyFeatures();
    },
    resetFeatures: function () {
      state.features = cleanFeatures(null);
      writeLocal(state);
      this.pushPatch({ features: state.features }, null).catch(function () {});
      if (bridge && typeof bridge.applyFeatures === 'function') bridge.applyFeatures();
    },
    FEATURES: FEATURES,
    FEATURE_SECS: FEATURE_SECS,

    set: function (group, key, value) {
      var f = SCHEMA[group].find(function (x) { return x.key === key; });
      if (!f) return;
      var clean = f.clean(value);
      if (state && state[group]) state[group][key] = clean;
      if (bridge && typeof bridge.set === 'function') bridge.set(group, key, clean);
      // 本地先落盘，再尽力同步后端
      writeLocal(state);
      var mapped = toServerGroup(group, state[group]);
      if (mapped) {
        if (group === 'network') {
          // 端口属于 config，服务端 prefs 亦接收 network；assistant 写开关走既有专用接口
          this.pushPatch(mapped, group).catch(function () {});
        } else {
          this.pushPatch(mapped, group).catch(function () {});
        }
      }
      if (bridge && typeof bridge.apply === 'function') bridge.apply(group);
    },

    pushPatch: function (patch, group) {
      var body = { patch: {} };
      if (group) body.patch[group] = patch; else body.patch = patch;
      return fetch('/api/settings/prefs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': (typeof S !== 'undefined' ? S.csrf : '') || '' },
        body: JSON.stringify(body)
      }).then(function (r) { if (!r.ok) throw new Error('http ' + r.status); return r.json(); }).catch(function () {});
    },

    resetGroup: function (group) {
      var self = this;
      var d = defaults();
      if (state && state[group]) state[group] = Object.assign({}, d[group]);
      if (bridge && typeof bridge.resetGroup === 'function') bridge.resetGroup(group);
      writeLocal(state);
      if (group === 'assistant') return Promise.resolve();
      // 后端重置；失败时本机已回退默认，不破坏当前其它设置
      return fetch('/api/settings/prefs/reset', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': (typeof S !== 'undefined' ? S.csrf : '') || '' },
        body: JSON.stringify({ group: group })
      }).then(function (r) { if (!r.ok) throw new Error('http ' + r.status); return r.json(); }).catch(function () {})
        .then(function () { if (bridge && typeof bridge.apply === 'function') bridge.apply(group); });
    },

    resetAll: function () {
      var self = this;
      state = defaults();
      if (bridge && typeof bridge.applyFeatures === 'function') bridge.applyFeatures();
      if (bridge && typeof bridge.resetAll === 'function') bridge.resetAll();
      writeLocal(state);
      return fetch('/api/settings/prefs/reset', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': (typeof S !== 'undefined' ? S.csrf : '') || '' },
        body: JSON.stringify({ scope: 'all' })
      }).then(function (r) { if (!r.ok) throw new Error('http ' + r.status); return r.json(); }).catch(function () {})
        .then(function () { if (bridge && typeof bridge.applyAll === 'function') bridge.applyAll(); });
    },

    /* 导出：不含令牌、路径、用户等敏感信息 */
    buildExport: function () {
      return { app: EXPORT_MARK, version: EXPORT_VERSION, prefs: this.snapshot() };
    },

    /* 导入校验：返回 { ok, prefs, errors:[] }；损坏 / 结构错误一律拒绝，不覆盖当前设置 */
    validateImport: function (obj) {
      var errors = [];
      if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return { ok: false, prefs: null, errors: ['数据不是有效的 JSON 对象'] };
      var raw = obj.prefs && typeof obj.prefs === 'object' ? obj.prefs : obj;
      if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return { ok: false, prefs: null, errors: ['缺少 prefs 设置段'] };
      if (!raw.reading && !raw.shelf && !raw.library && !raw.network) return { ok: false, prefs: null, errors: ['缺少设置分组'] };
      if ((raw.reading && (raw.reading.font || raw.reading.fontSize)) || (raw.shelf && raw.shelf.uiScale)) {
        var conv = fromServerPrefs(raw);
        var baseImp = defaults();
        Object.keys(conv).forEach(function (g) { if (conv[g] && typeof conv[g] === 'object') baseImp[g] = Object.assign(baseImp[g], conv[g]); });
        if (raw.features && typeof raw.features === 'object') baseImp.features = cleanFeatures(raw.features);
        raw = baseImp;
      }
      var prefs = defaults();
      GROUP_ORDER.forEach(function (g) {
        if (raw[g] == null) return;
        if (typeof raw[g] !== 'object' || Array.isArray(raw[g])) { errors.push(GROUP_TITLES[g] + '段格式不正确，已忽略'); return; }
        prefs[g] = Object.assign(prefs[g], cleanGroup(g, raw[g]));
      });
      prefs.features = cleanFeatures(raw.features);
      if (errors.length) return { ok: false, prefs: null, errors: errors };
      return { ok: true, prefs: prefs, errors: [] };
    },

    applyImport: function (obj) {
      var v = this.validateImport(obj);
      if (!v.ok) return Promise.reject({ errors: v.errors });
      state = v.prefs;
      writeLocal(state);
      if (bridge && typeof bridge.applyAll === 'function') bridge.applyAll();
      var srvPrefs = toServerPrefs();
      return fetch('/api/settings/import', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': (typeof S !== 'undefined' ? S.csrf : '') || '' },
        body: JSON.stringify({ data: { format: 'xingliu-settings', version: 1, prefs: srvPrefs } })
      }).then(function (r) {
        if (!r.ok) {
          return r.json().catch(function () { return {}; }).then(function (j) {
            throw { errors: [j.message || j.error || ('导入失败（HTTP ' + r.status + '）')], code: j.code || '' };
          });
        }
        return r.json();
      });
    },

    /* 搜索：返回 [{group, items:[...]}]，关键词命中标题 / 说明 / 英文关键词 */
    search: function (q) {
      q = String(q || '').trim().toLowerCase();
      if (!q) return GROUP_ORDER.map(function (g) { return { group: g, items: SCHEMA[g].slice() }; });
      return GROUP_ORDER.map(function (g) {
        var items = SCHEMA[g].filter(function (f) {
          var extra = (f.options || []).map(function (o) { return Array.isArray(o) ? o[1] : o; }).join(' ');
          var hay = (f.label + ' ' + f.desc + ' ' + (f.keywords || '') + ' ' + extra).toLowerCase();
          return hay.indexOf(q) >= 0;
        });
        return { group: g, items: items };
      });
    },

    isModified: isModified,
    get: get,
    esc: esc
  };
  Object.defineProperty(SC, 'state', { configurable: true, get: function () { return state; } });

  window.SC = SC;
})();

/* ============================================================
   星流书阁 · 前端（书架 / 阅读器 / 批注 / 整理中心 / 局域网共享）
============================================================ */
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmtSize = n => { n = +n || 0; if (n < 1024) return n + ' B'; if (n < 1048576) return (n / 1024).toFixed(n < 10240 ? 1 : 0) + ' KB'; if (n < 1073741824) return (n / 1048576).toFixed(1) + ' MB'; return (n / 1073741824).toFixed(2) + ' GB'; };
const fmtNum = n => (+n || 0).toLocaleString('zh-CN');
const fmtDate = ts => { if (!ts) return '—'; const d = new Date(ts * 1000); return (d.getMonth() + 1) + '/' + d.getDate(); };
const fmtFullDate = ts => { if (!ts) return '—'; const d = new Date(ts * 1000); const p = n => String(n).padStart(2, '0'); return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()); };
const relTime = ts => { if (!ts) return ''; const diff = Date.now() / 1000 - ts; if (diff < 3600) return '刚刚'; if (diff < 86400) return Math.floor(diff / 3600) + ' 小时前'; if (diff < 86400 * 2) return '昨天'; if (diff < 86400 * 30) return Math.floor(diff / 86400) + ' 天前'; return fmtDate(ts); };
const short = (s, n) => { s = String(s || ''); return s.length > n ? s.slice(0, n) + '…' : s; };
const today = () => { const d = new Date(); const p = n => String(n).padStart(2, '0'); return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()); };
const fmtDur = s => { s = Math.round(+s || 0); if (s < 60) return s + ' 秒'; const m = Math.floor(s / 60); if (m < 60) return m + ' 分钟'; return Math.floor(m / 60) + ' 小时 ' + (m % 60) + ' 分'; };
const roleLabel = r => ({admin: '管理员', user: '普通用户', guest: '访客（只读）'}[r] || r || '—');
function helpAnchor(query, label) {
  return '<button type="button" class="btn ghost help-anchor" data-help="' + esc(query) + '" title="打开离线说明书对应章节">' + esc(label || '这里怎么用') + '</button>';
}
function applyHelpAnchor(e) {
  const t = e.target;
  if (!t || !t.closest) return false;
  const h = t.closest('[data-help]');
  if (!h) return false;
  e.preventDefault(); e.stopPropagation();
  if (window.XL && typeof window.XL.openGuide === 'function') window.XL.openGuide(h.getAttribute('data-help') || '');
  else toast('帮助还没有准备好，请刷新页面');
  return true;
}
document.addEventListener('click', applyHelpAnchor, true);

/* ---------- 请求 ---------- */
const THEME_PREF_KEY = 'shuge_theme_pref';
let themePref = (function () {
  try {
    const raw = localStorage.getItem(THEME_PREF_KEY);
    if (raw === 'dark' || raw === 'light' || raw === 'system') return raw;
    const cur = localStorage.getItem('shuge_theme');
    if (cur === 'light' || cur === 'dark') return cur;
  } catch (e) {}
  return 'system';
})();
const S = {
  books: [], total: 0, loading: false, view: 'shelf', tag: null, author: '', series: '', shelfId: null,
  q: '', fmt: 'all', status: 'all', sort: 'recent',
  ftsSearch: localStorage.getItem('shuge_fts_search') === '1',
  layout: (['grid', 'list', 'shelf3d'].indexOf(localStorage.getItem('shuge_layout')) >= 0 ? localStorage.getItem('shuge_layout') : 'grid'),
  theme: resolveThemePref(themePref),
  scan: null, arc: {}, curate: null,
  meta: {counts: {}, tags: [], shelves: []}, auth: {}, config: {}, settings: {},
  csrf: '', setup: false, lib_dir: '', tools: {}, version: '',
  batchMode: false, selected: new Set(),
  modalId: null, modalData: null, modalTool: null, editor: null, metaEditing: null, shelvediting: null,
  tagMgr: null, searchRes: null,
  bookFacets: null, cmdkOpen: false, cmdkIndex: 0, cmdkItems: [], cmdkPrevFocus: null,
  notes: null, notesQ: '', notesBook: '', notesOnlyNote: false,
  curateTab: 'overview', dupeFilter: 'all', searchFilter: 'all',
  continueBooks: [],
  searchAuthor: '', searchTag: '', searchFmt: 'all', searchStatus: 'all',
  searchHistory: (() => { try { const h = JSON.parse(localStorage.getItem('shuge_search_hist') || '[]'); return Array.isArray(h) ? h.filter(x => typeof x === 'string' && x.trim()).slice(0, 20) : []; } catch (e) { return []; } })(),
  pipelineJob: null, pipelineJobs: null, exportTemplates: null,
  gatherPreview: null, gatherResult: null, gatherJobs: null, gatherDirs: '',
  authorOrgPreview: null, authorOrgResult: null, authorOrgJobs: null,
  calibre: null,
  statsRange: localStorage.getItem('shuge_stats_range') || 'week',
  pdfReflow: false, pdfTextPages: null,
  lang: (typeof localStorage !== 'undefined' && localStorage.getItem('shuge_lang')) || 'zh',
  pair: null, pairTimer: null, pairPoll: null, pairUi: false,
};

function setCsrf(v) { S.csrf = v || ''; }

function mkErr(code, msg, rid, extra) {
  // 统一错误对象：message 是人话，code 供用户复制给开发者（界面以小字/括号附后）
  const e = new Error((msg || '星流书阁遇到了一点小问题') + (code ? '（' + code + '）' : ''));
  e.code = code || ''; e.rid = rid || ''; e.human = msg || ''; e.extra = extra || null;
  return e;
}
async function api(path, opt) {
  opt = opt || {};
  const headers = Object.assign({}, opt.headers || {});
  if (opt.method && opt.method !== 'GET' && S.csrf) headers['X-CSRF-Token'] = S.csrf;
  opt.headers = headers;
  const isGet = !opt.method || opt.method === 'GET';
  const retryWrites = Math.max(0, Math.min(2, +opt.retry || 0));
  delete opt.retry;
  const maxAttempts = isGet ? 2 : (1 + retryWrites);
  let r = null, netErr = null;
  // GET 与显式标记可安全重放的幂等写入（如整份排版覆盖）遇到本机连接瞬时抖动时自动重试；普通写操作绝不重放
  // GET 单次 12s 超时：避免浏览器复用坏连接时 fetch 永久挂起，超时后换新连接重试一次
  const GET_TIMEOUT_MS = 6000;
  for (let attempt = 0; attempt < maxAttempts; attempt++) {
    let timer = null, fopt = opt;
    if (isGet && !opt.signal && typeof AbortController !== 'undefined') {
      const ac = new AbortController();
      fopt = Object.assign({}, opt, { signal: ac.signal });
      timer = setTimeout(() => { try { ac.abort(); } catch (e) {} }, GET_TIMEOUT_MS);
    }
    try { r = await fetch(path, fopt); netErr = null; break; }
    catch (e) {
      netErr = e;
      if (attempt < maxAttempts - 1 && !(opt.signal && opt.signal.aborted)) {
        await new Promise(res => setTimeout(res, 180));
      } else break;
    } finally {
      if (timer) clearTimeout(timer);
    }
  }
  if (!r) {
    // 断网/电脑关机/服务没起来：本地错误码 SH-NET-001
    throw mkErr('SH-NET-001', '连不上星流书阁了，可能是电脑关掉了或 Wi-Fi 断了', '', null);
  }
  if (r.status === 401) {
    let j = {}; try { j = await r.json(); } catch (e) {}
    if (j.need_login) { showLogin(S.auth || {share_mode: true, need_login: true}); }
    throw mkErr(j.code || 'SH-AUTH-001', j.message || '登录状态已过期，请重新登录', j.rid);
  }
  if (!r.ok) {
    let j = {}; try { j = await r.json(); } catch (e) {}
    throw mkErr(j.code || ('SH-SYSTEM-002'), j.message || ('请求没有成功（HTTP ' + r.status + '）'), j.rid);
  }
  return r.json();
}
function errToast(e, prefix) {
  const msg = (e && e.human) ? e.human : ((e && e.message) || '出了点问题');
  const code = (e && e.code) ? ('（' + e.code + '）') : '';
  toast((prefix || '') + msg + code);
}
const post = (path, body) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });

/* ============================================================
   自定义右键菜单（全局：书籍 / 压缩包 / 空白区）
============================================================ */
const CTX = { open: false, items: [], idx: -1 };
function ctxMenuEl() { return document.getElementById('ctx-menu'); }
function closeCtxMenu() {
  const m = ctxMenuEl(); if (!m) return;
  m.hidden = true; m.classList.remove('on'); m.innerHTML = '';
  CTX.open = false; CTX.items = []; CTX.idx = -1;
}
function openCtxMenu(x, y, items, head) {
  const m = ctxMenuEl(); if (!m) return;
  CTX.items = [];
  m.innerHTML = '';
  if (head) { const h = document.createElement('div'); h.className = 'ctx-head'; h.textContent = head; m.appendChild(h); }
  items.forEach(function (it) {
    if (!it) return;
    if (it.sep) { const sp = document.createElement('div'); sp.className = 'ctx-sep'; m.appendChild(sp); return; }
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'ctx-item' + (it.danger ? ' ctx-danger' : ''); b.setAttribute('role', 'menuitem');
    b.textContent = it.label; b.disabled = !!it.disabled;
    b.addEventListener('click', function (e) {
      e.preventDefault(); e.stopPropagation();
      closeCtxMenu();
      if (typeof it.run === 'function') { try { const r = it.run(); if (r && r.catch) r.catch(err => toast(err.message || '操作失败')); } catch (err) { toast(err.message || '操作失败'); } }
    });
    if (!it.disabled) CTX.items.push(b);
    m.appendChild(b);
  });
  m.hidden = false; m.classList.add('on');
  m.style.left = '0px'; m.style.top = '0px';
  const r = m.getBoundingClientRect();
  const vw = window.innerWidth || document.documentElement.clientWidth || 1200;
  const vh = window.innerHeight || document.documentElement.clientHeight || 800;
  let left = Math.max(6, Math.min(x, vw - r.width - 6));
  let top = Math.max(6, Math.min(y, vh - r.height - 6));
  m.style.left = left + 'px'; m.style.top = top + 'px';
  CTX.open = true; CTX.idx = -1;
  if (CTX.items[0]) { try { CTX.items[0].focus({ preventScroll: true }); } catch (e) { CTX.items[0].focus(); } }
}
function ctxMove(dir) {
  if (!CTX.open || !CTX.items.length) return;
  CTX.idx = (CTX.idx + dir + CTX.items.length) % CTX.items.length;
  CTX.items.forEach((b, i) => b.classList.toggle('ctx-focus', i === CTX.idx));
  try { CTX.items[CTX.idx].focus({ preventScroll: true }); } catch (e) {}
}
function ctxCopyText(text, label) {
  const okMsg = '已复制' + (label || '');
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(String(text || '')).then(() => toast(okMsg)).catch(() => ctxCopyFallback(text, okMsg));
      return;
    }
  } catch (e) {}
  ctxCopyFallback(text, okMsg);
}
function ctxCopyFallback(text, okMsg) {
  try {
    const ta = document.createElement('textarea'); ta.value = String(text || ''); ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove(); toast(okMsg);
  } catch (e) { toast('复制失败，请手动复制'); }
}
function ctxSelectBook(id, on) {
  if (!S.batchMode) S.batchMode = true;
  if (on) S.selected.add(id); else S.selected.delete(id);
  if (!S.selected.size) S.batchMode = false;
  syncSide();
  if (S.view === 'archives') { renderArchives($('#view')); return; }
  renderBooks($('#view'));
  toast(on ? '已选中《' + ((S.books.find(x => x.id === id) || {}).title || '') + '》，可继续右键选择其他书' : '已取消选中');
}
function ctxSelectAuthor(id) {
  const b = S.books.find(x => x.id === id);
  const au = b && (b.author || '').trim();
  if (!au) { toast('这本书没有作者信息'); return; }
  S.batchMode = true;
  let n = 0;
  S.books.forEach(x => { if ((x.author || '').trim() === au) { S.selected.add(x.id); n++; } });
  syncSide(); renderBooks($('#view'));
  toast('已选中「' + au + '」的 ' + n + ' 本书');
}
async function ctxBookState(id, op, value, msg) {
  try {
    await post('/api/batch', { ids: [id], op: op, value: value });
    toast(msg); await refreshData(true);
  } catch (e) { errToast(e, '操作失败：'); }
}
async function ctxRevealBook(id) {
  try {
    const r = await post('/api/book/' + id + '/reveal', {});
    if (r && r.error) toast(r.error);
  } catch (e) { toast(e.message || '打开位置失败'); }
}
async function ctxRemoveBook(id, title) {
  if (!confirm('把《' + (title || '这本书') + '》移入书库回收站？\n文件会从书架移除并放到 _书阁回收站，可在「整理中心 → 回收站」恢复；不会直接永久删除。')) return;
  try {
    const r = await post('/api/ops/quarantine', { ids: [id], reason: '右键移入回收站' });
    if (r && r.error) { toast(r.error); return; }
    S.selected.delete(id);
    if (!S.selected.size) S.batchMode = false;
    toast('已移入回收站 1 本，可在整理中心 → 回收站恢复');
    await refreshData(true);
  } catch (e) { errToast(e, '移入回收站失败：'); }
}
function ctxMenuForBook(id) {
  const b = S.books.find(x => x.id === id) || {};
  const title = b.title || b.name || '未命名';
  const selected = S.selected.has(id);
  const items = [
    { label: selected ? '取消选中此书' : '选中此书', run: () => ctxSelectBook(id, !selected) },
    { label: '选中同作者全部', disabled: !(b.author || '').trim(), run: () => ctxSelectAuthor(id) },
    { sep: true },
    { label: '打开阅读', run: () => openReader(id) },
    { label: '查看详情', run: () => openDetail(id) },
    { sep: true },
    { label: '收藏', run: () => ctxBookState(id, 'fav', 1, '已收藏') },
    { label: '设为已读', run: () => ctxBookState(id, 'done', 1, '已设为已读') },
    { label: '设为在读', run: () => ctxBookState(id, 'status', 'reading', '已设为在读') },
    { sep: true },
    { label: '复制书名', run: () => ctxCopyText(title, '书名') },
    { label: '在文件夹中显示', run: () => ctxRevealBook(id) },
    { sep: true },
    { label: '移入回收站…', danger: true, run: () => ctxRemoveBook(id, title) }
  ];
  return { items, head: title };
}
function ctxMenuForArchive(id) {
  const b = S.books.find(x => x.id === id) || {};
  const title = b.name || b.title || '压缩包';
  return {
    head: title,
    items: [
      { label: '查看内容 / 收起', run: () => toggleArchive(id) },
      { label: '解压入库', run: () => extractArchive(id) },
      { sep: true },
      { label: '复制文件名', run: () => ctxCopyText(title, '文件名') },
      { label: '在文件夹中显示', run: () => ctxRevealBook(id) },
      { sep: true },
      { label: '移入回收站…', danger: true, run: () => ctxRemoveBook(id, title) }
    ]
  };
}
function ctxMenuBlank() {
  const bookViews = ['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'];
  const items = [
    { label: '刷新书库', run: () => refreshData(true) },
    { label: '重新整理书库', run: () => doScan() }
  ];
  if (bookViews.includes(S.view) && !S.q) {
    items.push({ sep: true });
    items.push({ label: '切换到封面墙', run: () => switchLayout('grid') });
    items.push({ label: '切换到列表', run: () => switchLayout('list') });
    items.push({ label: '切换到立体书架', run: () => switchLayout('shelf3d') });
  }
  return { items, head: '' };
}
function bindContextMenu() {
  const rmbDrag = { down: false, x: 0, y: 0, dragged: false };
  document.addEventListener('contextmenu', function (e) {
    if (window.XL && typeof XL.consumeWheelContext === 'function' && XL.consumeWheelContext()) {
      rmbDrag.dragged = false; e.preventDefault(); closeCtxMenu(); return;
    }
    const t = e.target;
    if (!t || !t.closest) return;
    if (rmbDrag.dragged) { rmbDrag.dragged = false; e.preventDefault(); closeCtxMenu(); return; }
    if (t.closest('input, textarea, select, [contenteditable="true"]')) return; // 输入框保留原生复制/粘贴
    if (t.closest('#ctx-menu')) { e.preventDefault(); return; }
    e.preventDefault();
    closeCtxMenu();
    const bookEl = t.closest('#view .s3d-book[data-id], #view .card[data-id], #view .row[data-id]');
    if (bookEl && !bookEl.closest('.arc')) {
      const id = bookEl.dataset.id;
      if (id && S.books && S.books.find(x => x.id === id)) {
        const m = ctxMenuForBook(id); openCtxMenu(e.clientX, e.clientY, m.items, m.head); return;
      }
    }
    const arcEl = t.closest('#view .arc[data-arc]');
    if (arcEl) {
      const id = arcEl.dataset.arc;
      if (id) { const m = ctxMenuForArchive(id); openCtxMenu(e.clientX, e.clientY, m.items, m.head); return; }
    }
    const m = ctxMenuBlank(); openCtxMenu(e.clientX, e.clientY, m.items, m.head);
  });
  document.addEventListener('pointerdown', function (e) {
    if (e.button === 2) { rmbDrag.down = true; rmbDrag.dragged = false; rmbDrag.x = e.clientX; rmbDrag.y = e.clientY; }
    if (!CTX.open) return;
    const menu = ctxMenuEl();
    if (menu && menu.contains(e.target)) return;
    closeCtxMenu();
  }, true);
  document.addEventListener('pointermove', function (e) {
    if (!rmbDrag.down || rmbDrag.dragged) return;
    if (Math.abs(e.clientX - rmbDrag.x) > 6 || Math.abs(e.clientY - rmbDrag.y) > 6) rmbDrag.dragged = true;
  }, true);
  document.addEventListener('pointerup', function (e) { if (e.button === 2) rmbDrag.down = false; }, true);
  document.addEventListener('pointercancel', function () { rmbDrag.down = false; rmbDrag.dragged = false; }, true);
  document.addEventListener('keydown', function (e) {
    if (!CTX.open) return;
    if (e.key === 'Escape') { e.preventDefault(); closeCtxMenu(); return; }
    if (e.key === 'ArrowDown') { e.preventDefault(); ctxMove(1); return; }
    if (e.key === 'ArrowUp') { e.preventDefault(); ctxMove(-1); return; }
    if (e.key === 'Tab') { closeCtxMenu(); return; }
  }, true);
  window.addEventListener('resize', closeCtxMenu);
  document.addEventListener('scroll', function () { if (CTX.open) closeCtxMenu(); }, true);
  window.addEventListener('blur', closeCtxMenu);
}

let toastTimer = null;
let qSearchTimer = null;
let overviewSeq = 0;
function clearSearchTimer() { if (qSearchTimer) { clearTimeout(qSearchTimer); qSearchTimer = null; } }
function resetBrowseState() {
  clearSearchTimer();
  S.fmt = 'all'; S.status = 'all'; S.batchMode = false; S.selected.clear();
  S.q = ''; S.searchRes = null;
  S.searchAuthor = ''; S.searchTag = ''; S.searchFmt = 'all'; S.searchStatus = 'all';
  const qi = $('#q'); if (qi) qi.value = '';
  const qc = $('#q-clear'); if (qc) qc.style.display = 'none';
}
function toast(msg, opt) {
  const el = $('#toast'); if (!el) return;
  clearTimeout(toastTimer);
  const o = (opt && typeof opt === 'object') ? opt : null;
  el.textContent = msg;
  if (o && o.act) {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'toast-act'; b.textContent = o.act;
    b.onclick = () => { el.classList.remove('on'); try { if (o.fn) o.fn(); } catch (e) {} };
    el.appendChild(b);
  }
  el.classList.add('on');
  toastTimer = setTimeout(() => el.classList.remove('on'), o && o.ms ? o.ms : (o && o.act ? 8000 : 2400));
}
function downloadUrl(url) { const a = document.createElement('a'); a.href = url; a.download = ''; document.body.appendChild(a); a.click(); a.remove(); }

/* ---------- 登录 ---------- */
function showLogin(auth) {
  S.auth = Object.assign({}, S.auth, auth || {});
  const app = $('#app'); if (app) app.style.display = 'none';
  const l = $('#login'); if (!l) return;
  l.classList.add('on');
  const first = !!S.auth.first_run;
  $('#login-card').innerHTML =
    '<div class="setup-brand" style="text-align:center">星流书阁</div>' +
    '<h2>' + (first ? '创建管理员账号' : '登录星流书阁') + '</h2>' +
    '<p>' + (first ? '这是局域网共享的第一次使用（仅同一 Wi-Fi 下的设备可访问）。请创建管理员用户名和密码（至少 4 位）。' : '这是开启了局域网共享的书库（仅同一 Wi-Fi / 局域网内可访问），请输入账号密码。') + '</p>' +
    '<input id="lg-user" placeholder="用户名" autocomplete="username" value="' + (first ? 'admin' : '') + '">' +
    '<input id="lg-pass" type="password" placeholder="密码" autocomplete="current-password">' +
    (first ? '<input id="lg-pass2" type="password" placeholder="再输一次密码">' : '') +
    '<button class="btn gold" id="lg-btn">' + (first ? '创建并登录' : '登录') + '</button>' +
    '<div class="login-msg" id="lg-msg"></div>' +
    '<button class="btn ghost" id="lg-local" style="width:100%;justify-content:center;margin-top:10px;font-size:12px">这是本机电脑？关闭局域网共享并回到本机模式</button>';
  $('#lg-btn').onclick = doLogin;
  $('#lg-pass').addEventListener('keydown', e => { if (e.key === 'Enter') doLogin(); });
  const p2 = $('#lg-pass2'); if (p2) p2.addEventListener('keydown', e => { if (e.key === 'Enter') doLogin(); });
  const lb = $('#lg-local');
  if (lb) lb.onclick = async () => {
    if (!confirm('关闭局域网共享并回到纯本机模式吗？\n（只会关闭共享，不会删除任何书籍/进度/账号；重启星流书阁后只监听 127.0.0.1）')) return;
    try {
      const r = await fetch('/api/local_recover', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) { $('#lg-msg').style.color = 'var(--red)'; $('#lg-msg').textContent = d.error || '操作失败'; return; }
      location.reload();
    } catch (e) { $('#lg-msg').textContent = '操作失败：' + e.message; }
  };
  try { const u = $('#lg-user'); if (u) setTimeout(() => u.focus(), 60); } catch (e) {}
}
async function doLogin() {
  const first = !!S.auth.first_run;
  const u = ($('#lg-user').value || '').trim(), p = $('#lg-pass').value || '';
  const msg = $('#lg-msg');
  if (!u || !p) { msg.textContent = '请填写用户名和密码'; return; }
  if (first) { const p2 = $('#lg-pass2').value || ''; if (p !== p2) { msg.textContent = '两次密码不一致'; return; } }
  msg.style.color = 'var(--tx2)'; msg.textContent = '请稍候…';
  try {
    const r = await fetch(first ? '/api/first_run' : '/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: u, password: p }) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { msg.style.color = 'var(--red)'; msg.textContent = d.error || '登录失败'; return; }
    location.reload();
  } catch (e) { msg.style.color = 'var(--red)'; msg.textContent = '登录失败：' + e.message; }
}
function hideLogin() { const l = $('#login'); if (l) l.classList.remove('on'); const app = $('#app'); if (app) app.style.display = ''; }
async function logout() {
  try { await fetch('/api/logout', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }); } catch (e) {}
  location.reload();
}

/* ============================================================
   启动 / 数据刷新
============================================================ */
function buildBooksQuery(append, viewOpt) {
  const qs = new URLSearchParams();
  let view = viewOpt || S.view;
  if (view === 'authors' || view === 'seriesidx') view = 'shelf';
  qs.set('view', view);
  if (view === 'tag') qs.set('tag', S.tag || '');
  if (view === 'author') qs.set('author', S.author || '');
  if (view === 'series') qs.set('series', S.series || '');
  if (view === 'custom') qs.set('shelf_id', S.shelfId || '');
  if (S.fmt !== 'all') qs.set('fmt', S.fmt);
  if (S.status !== 'all') qs.set('status', S.status);
  if (S.newOnly) qs.set('new', '1');
  qs.set('sort', S.sort);
  qs.set('offset', append ? S.books.length : 0);
  const pg = (SC.state && SC.state.shelf) ? SC.state.shelf.pageSize : 60;
  // 立体书架按屏分页渲染，但需要完整书单才能翻到全部书；普通网格/列表仍按设置每页加载。
  qs.set('limit', S.layout === 'shelf3d' ? '5000' : String(Math.max(60, Math.min(200, +pg || 60))));
  qs.set('slim', '1');
  return qs.toString();
}
function saveUiState() {
  try {
    const st = { view: S.view, tag: S.tag, author: S.author, series: S.series, shelfId: S.shelfId,
      fmt: S.fmt, status: S.status, sort: S.sort, newOnly: !!S.newOnly };
    localStorage.setItem('shuge_ui', JSON.stringify(st));
  } catch (e) {}
}
function restoreUiState() {
  try {
    const u = JSON.parse(localStorage.getItem('shuge_ui') || '{}');
    if (!u || typeof u !== 'object') return;
    const okViews = ['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'];
    if (okViews.includes(u.view)) {
      if (u.view === 'tag' && u.tag) { S.view = 'tag'; S.tag = String(u.tag); }
      else if (u.view === 'author' && u.author) { S.view = 'author'; S.author = String(u.author); }
      else if (u.view === 'series' && u.series) { S.view = 'series'; S.series = String(u.series); }
      else if (u.view === 'custom' && u.shelfId) { S.view = 'custom'; S.shelfId = +u.shelfId; }
      else if (['shelf', 'reading', 'fav'].includes(u.view)) { S.view = u.view; }
    }
    if (u.fmt && typeof u.fmt === 'string') S.fmt = u.fmt;
    if (u.status && ['all', 'unread', 'reading', 'done', 'broken'].includes(u.status)) S.status = u.status;
    if (u.sort && ['recent', 'added', 'title', 'size', 'progress', 'rating', 'author', 'words'].includes(u.sort)) S.sort = u.sort;
    S.newOnly = !!u.newOnly;
    const se = $('#sort'); if (se) se.value = S.sort;
  } catch (e) {}
}
async function refreshData(keepScroll) {
  // 首屏并发：bootstrap 与第一页书籍同时发出，省掉一次串行等待
  let preBooks = null;
  if (!S.q && !S.batchMode && ['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'].includes(S.view)) {
    preBooks = api('/api/books?' + buildBooksQuery(false, S.view)).catch(() => null);
  }
  const d = await api('/api/bootstrap');
  S.auth = d.auth || {}; setCsrf(S.auth.csrf); S.config = d.config || {}; S.version = d.version || '';
  S.lib_dir = d.lib_dir || ''; S.tools = d.tools || {}; S.scan = d.scan || {}; S.settings = d.settings || {};
  if (S.auth.share_mode && S.auth.need_login) { showLogin(S.auth); return; }
  hideLogin();
  if (d.setup) { S.setup = true; S.books = []; S.total = 0; S.meta = {counts: {}, tags: [], shelves: []}; S.continueBooks = []; renderSetup(false); return; }
  S.setup = false;
  document.body.classList.remove('setup-mode');
  S.meta = d.meta || { counts: {}, tags: [], shelves: [] };
  if (!S.meta.counts) S.meta.counts = {};
  if (!S.meta.tags) S.meta.tags = [];
  if (!S.meta.shelves) S.meta.shelves = [];
  if (Array.isArray(d.continue_books)) S.continueBooks = d.continue_books;
  applyServerSettings();
  const lp = $('#libpath'); if (lp) { lp.textContent = S.lib_dir + (S.auth.share_mode && S.auth.user ? ' · ' + S.auth.user.username : ''); lp.title = S.lib_dir; }
  updateAuthUi();
  syncSide();
  await renderView(keepScroll, preBooks);
  // 新版后端已把「继续阅读」并入 bootstrap，首屏只渲染一次；旧缓存/旧后端仍可回退单独请求。
  if (d.continue_books === undefined && S.view === 'shelf' && !S.q) {
    api('/api/continue_reading').then(d2 => { S.continueBooks = d2.items || []; if (S.view === 'shelf' && !S.q && !S.batchMode) renderBooks($('#view')); }).catch(() => {});
  }
  showScanState();
}
function syncSearchClear() {
  const sb = $('#searchbox'), q = $('#q');
  if (sb && q) sb.classList.toggle('has', !!q.value);
}
function updateAuthUi() {
  const lo = $('#btn-logout');
  if (lo) lo.style.display = (S.auth.share_mode && S.auth.user && !S.auth.local_auto) ? '' : 'none';
  const canModify = !(S.auth.share_mode && S.auth.user && S.auth.user.role === 'guest');
  document.body.classList.toggle('readonly', !canModify);
}

function applyServerSettings() {
  const ss = S.settings || {};
  if (ss && Object.keys(ss).length) {
    R.settings = cleanReaderSettings(Object.assign({}, R.settings, ss));
    try { localStorage.setItem('shuge_reader', JSON.stringify(R.settings)); } catch (e) {}
    applyReaderSettings();
  }
}

/* ---------- 首次启动向导 / 更换书库 ---------- */
let setupChanging = false;
function renderSetup(changing) {
  setupChanging = !!changing;
  const cur = changing ? S.lib_dir : '';
  document.body.classList.add('setup-mode');
  $('#view').innerHTML = '<div class="setup-card">' +
    '<div class="setup-brand">星流书阁</div><div class="setup-brand-sub">LOCAL LIBRARY</div>' +
    '<h2>' + (changing ? '更换书库文件夹' : '把你的小说文件夹交给我') + '</h2>' +
    '<p>' + (changing ? '选择新的书库文件夹后，星流书阁会为新文件夹重新建立索引（旧索引会先自动备份到 data/backups，不会删你的书）。' : '星流书阁是一个只在你电脑上运行的本地书库：不联网、不上传，也不会改动或移动你的原书。选一个存放小说 / 电子书的文件夹，它会自动扫描出书名、封面并生成书架。') + '</p>' +
    '<div class="setup-row"><input id="setup-path" placeholder="例如：D:\\小说" value="' + esc(cur) + '" autocomplete="off"><button class="setup-btn" data-act="pick-folder">浏览…</button></div>' +
    '<div class="setup-row"><button class="setup-btn primary" data-act="do-setup" style="flex:1">' + (changing ? '使用这个文件夹' : '开始整理我的书架') + '</button></div>' +
    '<div class="setup-msg" id="setup-msg"></div>' +
    '<div class="setup-tips"><b>支持</b>：EPUB · KEPUB · PDF · TXT/TXTZ/MD · FB2/FBZ · HTML/HTMLZ · DOCX · ODT · RTF · UMD · MOBI/AZW/AZW3/AZW8/KF8/KFX · LIT · LRF · TCR · SNB · PML/PMLZ · RB · CHM · DjVu · PDB · OEB · LRS · XPS/OXPS · 漫画 CBZ/CBC/CBR/CB7/CBT，以及 ZIP/RAR/7Z/TAR/GZ/BZ2/XZ 压缩包（解压入库）<br><b>整理</b>：解压、修复 EPUB、TXT 转 EPUB、合并/拆分、去重、批量替换、全文搜索<br><b>隐私</b>：默认只监听本机 127.0.0.1，不联网；进度、标签、书签、批注都存在 data\\library.db</div>' +
    '</div>';
  const el = $('#setup-path'); if (el) el.focus();
}
async function pickFolder() {
  const btn = document.querySelector('[data-act="pick-folder"]');
  const msg = $('#setup-msg');
  if (btn) { btn.disabled = true; btn.textContent = '请在弹窗里选择…'; }
  try {
    const r = await post('/api/pick_folder', {});
    if (r && r.path) {
      const inp = $('#setup-path'); if (inp) { inp.value = r.path; inp.focus(); }
      if (msg) { msg.style.color = 'var(--tx2)'; msg.textContent = '已选择文件夹：' + r.path; }
    } else if (r && r.error) {
      if (msg) { msg.style.color = 'var(--red)'; msg.textContent = r.error; }
    } else if (msg) {
      msg.style.color = 'var(--tx2)'; msg.textContent = '没有选择文件夹，可以再点一次「浏览…」，或直接填写路径。';
    }
  } catch (e) {
    if (msg) { msg.style.color = 'var(--red)'; msg.textContent = '打开文件夹选择框失败：' + ((e && e.message) ? e.message : '请手动填写或粘贴路径') + '。也可以直接填写路径。'; }
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '浏览…'; }
  }
}
async function submitSetup() {
  const inp = $('#setup-path'); const msg = $('#setup-msg');
  if (!inp || !msg) return;
  const p = (inp.value || '').trim();
  if (!p) { msg.style.color = 'var(--red)'; msg.textContent = '请填写文件夹路径，或点「浏览…」选择一个文件夹'; return; }
  msg.style.color = 'var(--tx2)'; msg.textContent = '正在检查文件夹并建立索引，请稍候…';
  try {
    const r = await post('/api/setup', { library_dir: p });
    if (r && r.error) { msg.style.color = 'var(--red)'; msg.textContent = r.error; return; }
    location.reload();
  } catch (e) { msg.style.color = 'var(--red)'; msg.textContent = '失败：' + e.message; }
}

/* ============================================================
   侧栏 / 顶部
============================================================ */
function syncSide() {
  const c = S.meta.counts || {};
  const setN = (id, v) => { const el = $(id); if (el) el.textContent = fmtNum(v); };
  setN('#n-all', c.book || 0);
  setN('#n-reading', c.reading || 0);
  setN('#n-fav', c.fav || 0);
  setN('#n-notes', c.notes || 0);
  setN('#n-authors', c.authors || 0);
  setN('#n-series', c.series || 0);
  setN('#n-arch', c.arch || 0);
  const tags = (S.meta.tags || []).slice();
  const tl = $('#taglist');
  tl.innerHTML = tags.length ? tags.map(t => '<div class="tag-link' + (S.view === 'tag' && S.tag === t.name ? ' on' : '') + '" data-tag="' + esc(t.name) + '" role="button" tabindex="0" title="#' + esc(t.name) + ' · ' + t.count + ' 本"><span>#' + esc(t.name) + '</span><span class="n">' + fmtNum(t.count) + '</span></div>').join('') : '<div class="tag-empty">还没有标签。<br>在书籍详情里添加。</div>';
  const shelves = S.meta.shelves || [];
  const sl = $('#shelflist');
  if (sl) sl.innerHTML = shelves.length ? shelves.map(s => '<div class="shelf-link' + (S.view === 'custom' && S.shelfId === s.id ? ' on' : '') + '" data-shelf="' + s.id + '" role="button" tabindex="0" title="' + esc(rulesText(s.rules)) + '"><span>' + esc(s.name) + '</span><span class="n">' + (s.count != null ? fmtNum(s.count) : '▸') + '</span></div>').join('') : '<div class="tag-empty" style="padding:4px 10px">点「管理」新建自定义书架</div>';
  const navmap = { seriesidx: 'series' };
  $$('#side .nav-item').forEach(el => el.classList.toggle('on', (navmap[S.view] || S.view) === el.dataset.nav));
  $$('#layoutseg button').forEach(el => el.classList.toggle('on', el.dataset.layout === S.layout));
  const bs = $('#btn-scan'); if (bs) bs.classList.toggle('spin', !!(S.scan && S.scan.running));
  const bb = $('#btn-batch'); if (bb) {
    bb.classList.toggle('on', S.batchMode);
    const batchBook = ['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'].includes(S.view);
    bb.style.display = (batchBook && !S.q && !S.batchMode) ? '' : 'none';
  }
  const qf = $('#qfull'); if (qf) qf.classList.toggle('on', S.ftsSearch);
  const qi = $('#q');
  if (qi) qi.placeholder = S.ftsSearch ? '搜索书名、作者或正文…' : '搜索书名、作者或标签…';
  syncSearchClear();
}

const VIEW_TITLES = { shelf: '书架', reading: '在读', fav: '收藏', notes: '批注笔记', stats: '阅读统计', archives: '压缩包', curate: '整理中心', authors: '作者', seriesidx: '系列', tag: '标签', custom: '我的书架', author: '作者', series: '系列' };

function updateTop() {
  const c = S.meta.counts || {};
  let title = '书架', sub = '';
  const v = S.view;
  if (v === 'shelf') sub = '共 ' + fmtNum(c.book || 0) + ' 本电子书 · 在读 ' + fmtNum(c.reading || 0) + ' · 已读 ' + fmtNum(c.done || 0) + ' · 收藏 ' + fmtNum(c.fav || 0) + ' · ' + Object.keys(c.ext || {}).length + ' 种格式';
  else if (v === 'reading') { title = '在读'; sub = fmtNum(c.reading || 0) + ' 本正在读 · 共 ' + fmtNum(c.book || 0) + ' 本藏书'; }
  else if (v === 'fav') { title = '收藏'; sub = fmtNum(c.fav || 0) + ' 本已收藏'; }
  else if (v === 'tag') { const tg = (S.meta.tags || []).find(t => t.name === S.tag); title = '#' + (S.tag || ''); sub = tg ? (fmtNum(tg.count) + ' 本藏书') : '标签下的藏书'; }
  else if (v === 'custom') { const sh = (S.meta.shelves || []).find(x => x.id === S.shelfId); title = sh ? sh.name : '我的书架'; sub = sh && sh.count != null ? (fmtNum(sh.count) + ' 本 · 按条件自动收书') : '自定义书架（自动按条件收书）'; }
  else if (v === 'author') { title = '作者：' + S.author; sub = '该作者的藏书'; }
  else if (v === 'series') { title = '系列：' + S.series; sub = '该系列的藏书'; }
  else if (v === 'authors') { title = '作者'; sub = '按作者浏览 · 共 ' + fmtNum(c.authors || 0) + ' 位作者'; }
  else if (v === 'seriesidx') { title = '系列'; sub = '按系列浏览 · 共 ' + fmtNum(c.series || 0) + ' 个系列'; }
  else if (v === 'archives') { title = '压缩包'; sub = fmtNum(c.arch || 0) + ' 个合集压缩包 · 解压后自动入库'; }
  else if (v === 'notes') { title = '批注笔记'; sub = '共 ' + fmtNum(c.notes || 0) + ' 条批注 · 可搜索、编辑、导出书摘卡'; }
  else if (v === 'stats') { title = '阅读统计'; sub = '连续阅读天数 · 周 / 月阅读时长 · 按当前速度估算剩余时间'; }
  else if (v === 'curate') { title = '整理中心'; sub = '体检 · 去重 · 修复 · 回收站 · 入库整理 · 索引 · 备份'; }
  if (S.q) {
    title = '搜索：' + S.q;
    if (S.searchRes) sub = '书名/作者 ' + (S.searchRes.total_meta || 0) + ' 本 · 正文 ' + (S.searchRes.indexed ? ((S.searchRes.total_hits || 0) + ' 处 / ' + (S.searchRes.total_hit_books || 0) + ' 本') : '索引未建立');
    else sub = '正在搜索…';
  }
  $('#vtitle').textContent = title || '书架';
  $('#vsub').textContent = sub;
  const isBook = ['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'].includes(v);
  $('#searchbox').style.display = '';
  $('#sort').style.display = (isBook && !S.q) ? '' : 'none';
  $('#layoutseg').style.display = (isBook && !S.q) ? '' : 'none';
  $('#btn-batch').style.display = (isBook && !S.q && !S.batchMode) ? '' : 'none';
  const ov = $('#btn-overview'); if (ov) ov.style.display = (isBook && !S.q) ? '' : 'none';
  if (window.I18N && window.I18N.lang === 'en' && window.I18N.refresh) window.I18N.refresh();
}

/* ============================================================
   视图渲染
============================================================ */
let renderToken = 0;
let booksSeq = 0;
async function renderView(keepScroll, preBooks) {
  const v = $('#view');
  const st = keepScroll === true ? v.scrollTop : (S._restoreScroll != null ? S._restoreScroll : 0);
  S._restoreScroll = null;
  const token = ++renderToken;
  booksSeq++;
  saveUiState();
  updateTop();
  try {
    if (S.q) { await renderSearch(v, token); }
    else if (['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'].includes(S.view)) { await reloadBooks(false, token, preBooks); }
    else if (S.view === 'archives') await loadArchives(v, token);
    else if (S.view === 'notes') await renderNotes(v, token);
    else if (S.view === 'stats') await renderStats(v, token);
    else if (S.view === 'curate') await renderCurate(v, token);
    else if (S.view === 'authors' || S.view === 'seriesidx') await renderFacets(v, token, S.view === 'authors' ? 'author' : 'series');
  } finally { if (token === renderToken) v.scrollTop = st; }
}

function skeletonHtml() {
  return '<div class="grid sk-grid" aria-hidden="true">' +
    Array.from({ length: 12 }).map(() => '<div class="sk-card"><div class="sk-cover"></div><div class="sk-line"></div><div class="sk-line short"></div></div>').join('') +
    '</div><div class="hint" style="text-align:center">正在整理书架…</div>';
}
function switchLayout(v) {
  if (!v || S.layout === v) return;
  S.layout = v;
  try { localStorage.setItem('shuge_layout', v); } catch (e) {}
  syncSide();
  const bookViews = ['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'];
  if (!S.q && bookViews.includes(S.view)) reloadBooks(false, renderToken);
  else renderBooks($('#view'));
}

async function reloadBooks(append, token, preBooks) {
  const seq = ++booksSeq;
  const reqToken = (token === undefined || token === null) ? renderToken : token;
  const viewAtStart = S.view;
  if (!append) {
    if (reqToken !== renderToken) return;
    S.books = []; S.total = 0; S.bookFacets = null; $('#view').innerHTML = skeletonHtml();
  }
  try {
    const query = buildBooksQuery(append, viewAtStart);
    let d = append ? null : (preBooks ? await preBooks : null);
    if (!d) d = await api('/api/books?' + query);
    if (seq !== booksSeq || reqToken !== renderToken || S.view !== viewAtStart || S.q) return;
    S.books = append ? S.books.concat(d.items || []) : (d.items || []);
    S.total = d.total || 0;
    S._booksBootRetry = false;
    if (d.facets) S.bookFacets = d.facets;
    renderBooks($('#view'));
  } catch (e) {
    if (seq === booksSeq && reqToken === renderToken && S.view === viewAtStart && !S.q) {
      if (!append && !S._booksBootRetry) {
        // 刷新后首屏请求偶发被中断：短延迟自动重拉一次，不把用户留在“加载失败”
        S._booksBootRetry = true;
        setTimeout(() => { if (S.view === viewAtStart && !S.q) reloadBooks(false, reqToken); }, 500);
        return;
      }
      $('#view').innerHTML = '<div class="empty"><div class="empty-ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/></svg></div><b>加载失败</b>' + esc(e.message) + '</div>';
    }
  }
}

const FMT_LABELS = {
  all: '全部', epub: 'EPUB', txt: 'TXT', pdf: 'PDF', mobi: 'MOBI', azw: 'AZW', azw3: 'AZW3',
  prc: 'PRC', pdb: 'PDB', fb2: 'FB2', html: 'HTML', htm: 'HTML', xhtml: 'XHTML',
  docx: 'DOCX', docm: 'DOCM', odt: 'ODT', rtf: 'RTF', doc: 'DOC', md: 'MD', markdown: 'MD',
  umd: 'UMD', lit: 'LIT', lrf: 'LRF', tcr: 'TCR', snb: 'SNB', pml: 'PML', pmlz: 'PMLZ',
  rb: 'RB', chm: 'CHM', djvu: 'DJVU', djv: 'DJVU', txtz: 'TXTZ', htmlz: 'HTMLZ', oeb: 'OEB',
  fbz: 'FBZ', kfx: 'KFX', azw4: 'AZW4', xps: 'XPS', oxps: 'OXPS',
  lrs: 'LRS', kepub: 'KEPUB', azw8: 'AZW8', kf8: 'KF8', mobi8: 'MOBI8', ibooks: 'IBOOKS', oebzip: 'OEBZIP',
  cbz: 'CBZ', cbc: 'CBC', cbr: 'CBR', cb7: 'CB7', cbt: 'CBT',
};
const COMIC_EXT_LIST = ['cbz', 'cbc', 'cbr', 'cb7', 'cbt'];
const TEXT_EXT_LIST = ['txt', 'fb2', 'fbz', 'html', 'htm', 'xhtml', 'htmlz', 'txtz', 'docx', 'docm', 'odt', 'rtf', 'md', 'markdown', 'umd', 'mobi', 'prc', 'pdb', 'azw', 'azw3', 'azw8', 'kf8', 'mobi8', 'azw4', 'kfx', 'doc', 'lit', 'lrf', 'tcr', 'snb', 'pml', 'pmlz', 'rb', 'oeb', 'lrs', 'chm', 'djvu', 'djv', 'xps', 'oxps'];
// 冷门文档格式（PML/PMLZ、FBZ、TXTZ、HTMLZ、OEB、LRS、TCR 等）由内置标准库解析；保留空列表兼容旧逻辑。
const UNSUPPORTED_TEXT_EXT_LIST = [];
function fmtLabel(f) { return FMT_LABELS[f] || String(f || '').toUpperCase(); }

// 大类 → 小类（格式）关系：书库分类总览与筛选共用，避免数字口径不一致。
const FMT_GROUP_DEFS = [
  { key: 'ebook', label: '电子书', exts: ['epub', 'ibooks', 'oebzip', 'kepub', 'mobi', 'azw', 'azw3', 'azw4', 'azw8', 'kf8', 'mobi8', 'kfx', 'prc', 'pdb', 'fb2', 'fbz', 'umd', 'lit', 'lrf', 'lrs', 'tcr', 'snb', 'pml', 'pmlz', 'rb', 'oeb', 'chm', 'djvu', 'djv'] },
  { key: 'pdf', label: 'PDF 文档', exts: ['pdf'] },
  { key: 'doc', label: '文档 / 文本', exts: ['txt', 'txtz', 'md', 'markdown', 'html', 'htm', 'xhtml', 'htmlz', 'docx', 'docm', 'odt', 'rtf', 'doc', 'xps', 'oxps'] },
  { key: 'comic', label: '漫画', exts: ['cbz', 'cbc', 'cbr', 'cb7', 'cbt'] },
];
const FMT_COLORS = {
  epub: '#c9a15f', mobi: '#d5b273', azw: '#b88f57', azw3: '#c49a5e', pdf: '#c9715c',
  txt: '#7f9bb3', docx: '#93aac2', doc: '#93aac2', odt: '#93aac2', rtf: '#93aac2',
  html: '#86a7be', htm: '#86a7be', xhtml: '#86a7be', md: '#9fb3c6', markdown: '#9fb3c6',
  fb2: '#b08fb0', fbz: '#b08fb0', umd: '#a58bb8', lit: '#a58bb8', lrf: '#a58bb8', lrs: '#a58bb8', snb: '#a58bb8', pml: '#a58bb8', pmlz: '#a58bb8', rb: '#a58bb8', chm: '#b08fb0', djvu: '#b08fb0', djv: '#b08fb0', cbz: '#8aa791', cbc: '#8aa791', cbr: '#79a08a', cb7: '#88a58f', cbt: '#88a58f',
  kepub: '#c9a15f', ibooks: '#c9a15f', oebzip: '#c9a15f', azw8: '#c49a5e', kf8: '#c49a5e', mobi8: '#d5b273',
};
function fmtColor(f) { return FMT_COLORS[String(f || '').toLowerCase()] || '#a89b84'; }
function fmtPriority(a, b, counts) {
  const priority = ['epub', 'kepub', 'ibooks', 'oebzip', 'txt', 'pdf', 'mobi', 'azw3', 'azw8', 'kf8', 'mobi8', 'azw', 'kfx', 'azw4', 'fb2', 'fbz', 'docx', 'doc', 'umd', 'html', 'rtf', 'md', 'lit', 'lrf', 'lrs', 'snb', 'pml', 'pmlz', 'rb', 'chm', 'djvu', 'djv', 'cbz', 'cbc', 'cbr', 'cb7', 'cbt', 'txtz', 'htmlz', 'oeb', 'xps', 'oxps'];
  const ia = priority.indexOf(a), ib = priority.indexOf(b);
  if (ia !== ib) return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  return (counts[b] || 0) - (counts[a] || 0);
}

function filtersHtml(list) {
  const c = S.meta.counts || {};
  const globalExt = c.ext || {};
  const fac = S.bookFacets;
  const fmtCounts = (fac && fac.fmt) ? fac.fmt : globalExt;
  const keySet = new Set(Object.keys(fmtCounts));
  if (!fac) Object.keys(globalExt).forEach(f => keySet.add(f));
  if (S.fmt !== 'all') keySet.add(S.fmt);
  const keys = Array.from(keySet).filter(f => ((fmtCounts[f] || 0) > 0 || S.fmt === f));
  keys.sort((a, b) => fmtPriority(a, b, fmtCounts));
  const fmts = ['all'].concat(keys);
  const fmtAll = (fac && fac.fmt_all != null) ? fac.fmt_all : (c.book || 0);
  const stCounts = (fac && fac.status) ? fac.status : { unread: c.unread || 0, reading: c.reading || 0, done: c.done || 0, broken: c.broken || 0 };
  const stAll = (fac && fac.status_all != null) ? fac.status_all : (c.book || 0);
  const stLabels = { all: '全部', unread: '未读', reading: '在读', done: '已读', broken: '无法解析/损坏' };
  const chipFor = f => {
    const n = f === 'all' ? fmtAll : (fmtCounts[f] || 0);
    return '<button class="chip' + (S.fmt === f ? ' on' : '') + '" data-fmt="' + esc(f) + '" title="' + esc(fmtLabel(f) + ' · ' + n + ' 本') + '">' + esc(fmtLabel(f)) + '<span class="chip-n">' + fmtNum(n) + '</span></button>';
  };
  let mainFmts = fmts.slice(0, 4);
  if (!mainFmts.includes(S.fmt)) mainFmts = mainFmts.slice(0, Math.max(1, mainFmts.length - 1)).concat([S.fmt]);
  const restFmts = fmts.filter(f => !mainFmts.includes(f));
  const fmtChips = mainFmts.map(chipFor).join('');
  const moreChips = restFmts.map(chipFor).join('');
  const stChips = Object.keys(stLabels).map(st => {
    const n = st === 'all' ? stAll : (stCounts[st] || 0);
    if (st === 'broken' && !n && S.status !== 'broken') return '';
    return '<button class="chip' + (S.status === st ? ' on' : '') + '" data-status="' + st + '" title="' + esc(stLabels[st] + ' · ' + n + ' 本') + '">' + stLabels[st] + '<span class="chip-n">' + fmtNum(n) + '</span></button>';
  }).join('');
  const active = S.fmt !== 'all' || S.status !== 'all';
  const baseTotal = (fac && fac.base_total != null) ? fac.base_total : null;
  const cntHtml = baseTotal != null && baseTotal > S.total
    ? '显示 <b>' + fmtNum(S.total) + '</b> 本 <span class="cnt-more">共 ' + fmtNum(baseTotal) + ' 本</span>'
    : '显示 <b>' + fmtNum(S.total) + '</b> 本';
  const toggleHtml = restFmts.length ? '<button class="chip filter-toggle' + (S.filtersOpen ? ' on' : '') + '" data-act="toggle-filters" aria-expanded="' + (S.filtersOpen ? 'true' : 'false') + '">' + (S.filtersOpen ? '收起筛选' : '更多筛选') + '<span class="chip-n">' + restFmts.length + '</span></button>' : '';
  return '<div class="filters' + (S.filtersOpen ? ' open' : '') + '" role="region" aria-label="书架筛选与统计">' +
    '<div class="filter-row"><span class="filter-label">格式</span><div class="chips">' + fmtChips + toggleHtml + '</div></div>' +
    '<div class="filter-more"><div class="filter-row"><span class="filter-label">更多格式</span><div class="chips">' + moreChips + '</div></div>' +
    '<div class="filter-row"><span class="filter-label">状态</span><div class="chips">' + stChips + '</div></div></div>' +
    '<div class="filters-foot"><span class="cnt">' + cntHtml + '</span>' +
    (active ? '<button class="reset-filters" data-act="clear-filters">清除筛选</button>' : '') +
    helpAnchor('书架') +
    '</div></div>';
}

function cardSubLabel(b) {
  if (b.author) return b.author;
  if (COMIC_EXT_LIST.includes(b.ext)) return '漫画 · ' + fmtLabel(b.ext);
  if (b.ext === 'txt') return 'TXT 文本';
  if (b.ext === 'pdf') return 'PDF 文档';
  if (b.ext === 'epub') return 'EPUB 电子书';
  if (FMT_LABELS[b.ext]) return fmtLabel(b.ext) + ' 文档';
  return '';
}

function shelfPref(k) { const p = SC.state && SC.state.shelf; return p ? p[k] : undefined; }
function fmtOnlyLabel(b) {
  if (COMIC_EXT_LIST.includes(b.ext)) return '漫画 · ' + fmtLabel(b.ext);
  if (b.ext === 'txt') return 'TXT 文本';
  if (b.ext === 'pdf') return 'PDF 文档';
  if (b.ext === 'epub') return 'EPUB 电子书';
  return FMT_LABELS[b.ext] || fmtLabel(b.ext) || '';
}
function cardHtml(b) {
  const pct = Math.max(0, Math.min(100, +b.pct || 0));
  const title = b.title || b.name;
  const showA = shelfPref('showAuthor') !== false, showP = shelfPref('showProgress') !== false;
  let sub = cardSubLabel(b);
  if (!showA && b.author) sub = fmtOnlyLabel(b);
  const sel = S.batchMode && S.selected.has(b.id);
  const aria = title + (sub ? ' · ' + sub : '') + (b.status === 'done' ? ' · 已读' : (b.status === 'reading' ? ' · 在读' + (pct > 0.5 ? ' ' + Math.round(pct) + '%' : '') : ' · 未读'));
  return '<article class="card' + (sel ? ' sel' : '') + '" data-id="' + b.id + '" title="' + esc(title) + '" role="button" tabindex="0" aria-label="' + esc(aria) + '">' +
    (S.batchMode ? '<span class="selchk" data-sel="' + b.id + '">' + (sel ? '✓' : '') + '</span>' : '') +
    '<div class="cover">' + phHtml(b) +
    (b.has_cover || COMIC_EXT_LIST.includes(b.ext) ? '<img loading="lazy" decoding="async" src="/api/book/' + b.id + '/cover" alt="" onerror="this.remove()">' : '') +
    '<span class="badge">' + esc(b.ext) + '</span>' +
    (S.batchMode ? '' : '<button class="more" data-act="detail" data-id="' + b.id + '" title="详情" aria-label="详情"><svg viewBox="0 0 24 24"><circle cx="5" cy="12" r="1.6" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.6" fill="currentColor" stroke="none"/><circle cx="19" cy="12" r="1.6" fill="currentColor" stroke="none"/></svg></button>') +
    (b.status === 'done' ? '<span class="done-chip">已读</span>' : '') +
    (b.broken ? '<span class="broken-chip">残缺</span>' : '') +
    (showP && pct > 0.5 ? '<div class="prog"><i style="width:' + pct + '%"></i></div>' : '') +
    '</div>' +
    '<div class="ctitle">' + esc(title) + '</div>' +
    '<div class="cmeta">' + esc(sub || '—') + '</div>' +
    '</article>';
}

function rowHtml(b) {
  const title = b.title || b.name;
  const showA = shelfPref('showAuthor') !== false, showP = shelfPref('showProgress') !== false;
  const st = b.status === 'done' ? '已读' : (b.status === 'reading' ? '在读' + (b.pct > 0 ? ' ' + Math.round(b.pct) + '%' : '') : '未读');
  const sub = [showA ? (b.author || '') : '', b.chapters ? b.chapters + ' 章' : '', (b.remaining_minutes != null && !(b.status === 'done')) ? ('预计还需 ' + (b.remaining_minutes >= 60 ? (Math.floor(b.remaining_minutes / 60) + ' 小时 ' + (b.remaining_minutes % 60) + ' 分') : (b.remaining_minutes + ' 分钟'))) : '', b.last_read ? relTime(b.last_read) : ''].filter(Boolean).join(' · ');
  const sel = S.batchMode && S.selected.has(b.id);
  const bpct = Math.max(0, Math.min(100, +b.pct || 0));
  return '<div class="row' + (sel ? ' sel' : '') + '" data-id="' + b.id + '" role="button" tabindex="0" aria-label="' + esc(title + ' · ' + st) + '">' +
    (S.batchMode ? '<input type="checkbox" class="selchk" data-sel="' + b.id + '"' + (sel ? ' checked' : '') + ' aria-label="选择 ' + esc(title) + '">' : '') +
    '<div class="rcover">' + (b.has_cover ? '<img loading="lazy" decoding="async" src="/api/book/' + b.id + '/cover" alt="" onerror="this.remove()">' : esc(b.ext)) + '</div>' +
    '<div class="rmain"><div class="rtitle">' + esc(title) + '<span class="rext">' + esc((b.ext || '').toUpperCase()) + '</span></div><div class="rsub">' + esc(sub) + '</div>' +
    (showP && bpct > 0.5 ? '<div class="rprog" title="阅读进度 ' + Math.round(bpct) + '%"><i style="width:' + bpct + '%"></i></div>' : '') + '</div>' +
    '<div class="rmeta">' + fmtSize(b.size) + '</div>' +
    (bpct > 0.5 && b.status !== 'done' ? '<div class="rmeta rpct">' + Math.round(bpct) + '%</div>' : '') +
    '<div class="rmeta">' + esc(st) + '</div>' +
    (S.batchMode ? '' : '<button class="icon-btn" data-act="detail" data-id="' + b.id + '" title="详情" aria-label="详情"><svg viewBox="0 0 24 24"><circle cx="5" cy="12" r="1.6" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.6" fill="currentColor" stroke="none"/><circle cx="19" cy="12" r="1.6" fill="currentColor" stroke="none"/></svg></button>') +
    '</div>';
}

/* 藏书票占位封面色板：按书名稳定取色（月夜低饱和十色，不随书名/文件名切换而漂移） */
const PH = [
  ['#3a3357', '#1b1830'], ['#2e3f4f', '#141e28'], ['#4a3a52', '#211826'], ['#33443c', '#141f1b'],
  ['#4b3b2b', '#1e1710'], ['#2f3a58', '#151a2b'], ['#453049', '#1d1421'], ['#2a4444', '#111e1e'],
  ['#4c3440', '#1e131a'], ['#3c3a5e', '#17162a'],
];
function phGrad(seed) { const s = String(seed || ''); let h = 0; for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0; return PH[h % PH.length]; }
function phHtml(b, big) {
  const t = b.title && b.title !== b.name ? b.title : String(b.name || '').replace(/\.[^.]+$/, '');
  const g = phGrad(t || b.id);
  return '<div class="ph" style="background:linear-gradient(155deg,' + g[0] + ',' + g[1] + ')"><i class="ph-star" aria-hidden="true">✦</i><span class="ph-t" style="' + (big ? 'font-size:24px' : '') + '">' + esc(short(t, big ? 40 : 30)) + '</span><span class="ph-a">' + esc((b.author || '').slice(0, 20)) + '</span></div>';
}

function batchBarHtml() {
  const n = S.selected.size;
  const isAdmin = !!(S.auth && S.auth.user && S.auth.user.role === 'admin');
  return '<div class="batchbar" id="batchbar">' +
    '<span class="cnt">已选 ' + n + ' 本</span>' +
    '<button class="btn ghost" data-batch="selectall">全选本页</button>' +
    '<button class="btn ghost" data-batch="invert">反选</button>' +
    '<button class="btn ghost" data-batch="clear">清空</button>' +
    '<input id="batch-tag-in" placeholder="标签名" aria-label="批量标签名" style="width:96px;min-height:36px;padding:5px 8px;font-size:13px;border-radius:8px;border:1px solid var(--line2);background:var(--panel);color:var(--tx)">' +
    '<button class="btn" data-batch="done">设为已读</button>' +
    '<button class="btn" data-batch="reading">设为在读</button>' +
    '<button class="btn" data-batch="fav">收藏</button>' +
    '<button class="btn" data-batch="tagadd">加标签</button>' +
    '<button class="btn" data-batch="tagdel">去标签</button>' +
    (isAdmin ? '<button class="btn" data-batch="meta">编辑元数据</button>' : '') +
    (isAdmin ? '<button class="btn danger" data-batch="remove">移入回收站</button>' : '') +
    '<button class="btn" data-batch="replace">批量替换</button>' +
    '<button class="btn" data-batch="rename">规范重命名</button>' +
    '<button class="btn" data-batch="merge">合并 EPUB</button>' +
    '<button class="btn" data-batch="txt2epub">TXT→EPUB</button>' +
    '<button class="btn ghost" data-batch="quit">退出批量</button>' +
    '</div>';
}

function continueHtml() {
  if (!SC.featureOn('continue_card')) return '';
  if (shelfPref('continueCard') === false) return '';
  if (S.view !== 'shelf' || S.q || S.batchMode) return '';
  const list = S.continueBooks || [];
  if (!list.length) return '';
  return '<section class="continue-sec" aria-label="继续阅读"><div class="continue-head"><b>继续阅读</b><span>上次读到哪里 · 按当前速度估算剩余时间</span></div>' +
    '<div class="continue-row">' + list.map(b => {
      const pct = Math.max(0, Math.min(100, +b.pct || 0));
      const rem = (b.remaining_minutes != null) ? ('预计还需 ' + (b.remaining_minutes >= 60 ? (Math.floor(b.remaining_minutes / 60) + ' 小时 ' + (b.remaining_minutes % 60) + ' 分') : (b.remaining_minutes + ' 分钟'))) : '';
      return '<div class="continue-card" role="button" tabindex="0" data-act="continue-read" data-id="' + b.id + '" aria-label="继续阅读 ' + esc(b.title || b.name) + '">' +
        '<div class="cc-cover">' + (b.has_cover ? '<img loading="lazy" src="/api/book/' + b.id + '/cover" alt="" onerror="this.remove()">' : esc((b.ext || '').toUpperCase())) + '</div>' +
        '<div class="cc-main"><div class="cc-title">' + esc(b.title || b.name) + '</div>' +
        '<div class="cc-meta">' + Math.round(pct) + '%' + (rem ? ' · ' + rem : '') + '</div>' +
        '<div class="cc-bar"><i style="width:' + pct + '%"></i></div></div><span class="cc-go">继续 →</span></div>';
    }).join('') + '</div></section>';
}
function renderBooks(el) {
  const list = S.books;
  if (window.Shelf3D && S.layout !== 'shelf3d') Shelf3D.destroy();
  let s3dPageStart = null;
  if (S.layout === 'shelf3d' && window.Shelf3D && el && el.querySelector('#shelf3d-stage')) {
    try { s3dPageStart = Shelf3D.state().pageStart; } catch (e) {}
  }
  const filters = filtersHtml(list);
  const cont = continueHtml();
  if (!list.length) {
    const scanning = S.scan && S.scan.running;
    const filtered = S.fmt !== 'all' || S.status !== 'all';
    el.innerHTML = cont + filters + '<div class="empty"><div class="empty-ico"><svg viewBox="0 0 24 24"><path d="M2 4h7a3 3 0 0 1 3 3v13a2 2 0 0 0-2-2H2z"/><path d="M22 4h-7a3 3 0 0 0-3 3v13a2 2 0 0 1 2-2h8z"/></svg></div><b>' +
      (scanning ? '正在整理书库…' : (filtered ? '没有符合当前筛选的书' : '这里还空空如也')) + '</b>' +
      (scanning ? '首次打开需要几秒钟扫描全部文件，请稍候。' : (filtered ? '试试切回「全部」格式或状态，或点筛选条里的「清除筛选」；也可以打开顶栏「总览」看看每一类的藏书数量。' : '点左下角「重新整理书库」或「上传书籍」，把小说文件夹交给星流书阁。')) +
      (scanning ? '' : '<div class="mrow empty-actions">' +
        (filtered ? '<button class="btn gold" data-act="clear-filters">清除筛选</button>' : '<button class="btn gold" data-act="empty-upload">上传第一本书</button><button class="btn ghost" data-act="empty-scan">扫描书库文件夹</button>') +
        '</div>') +
      '</div>' + (S.batchMode ? batchBarHtml() : '');
    return;
  }
  let html = cont + filters;
  if (S.layout === 'list') html += '<div class="list">' + list.map(rowHtml).join('') + '</div>';
  else if (S.layout === 'shelf3d') html += '<div id="shelf3d-stage" class="shelf3d-stage"></div>';
  else html += '<div class="grid">' + list.map(cardHtml).join('') + '</div>';
  if (list.length < S.total) html += '<div class="load-more"><button class="btn" data-act="load-more">加载更多（已显示 ' + list.length + ' / ' + S.total + '）</button></div>';
  if (S.batchMode) html += batchBarHtml();
  el.innerHTML = html;
  if (S.layout === 'shelf3d' && window.Shelf3D) Shelf3D.mount(el, list, s3dPageStart != null ? { pageStart: s3dPageStart } : null);
}

async function batchAction(kind) {
  if (kind === 'quit') { S.batchMode = false; S.selected.clear(); syncSide(); renderBooks($('#view')); return; }
  if (kind === 'selectall') { S.books.forEach(b => S.selected.add(b.id)); renderBooks($('#view')); return; }
  if (kind === 'invert') { S.books.forEach(b => { if (S.selected.has(b.id)) S.selected.delete(b.id); else S.selected.add(b.id); }); renderBooks($('#view')); return; }
  if (kind === 'clear') { S.selected.clear(); renderBooks($('#view')); return; }
  const ids = Array.from(S.selected);
  if (!ids.length) { toast('请先勾选书籍'); return; }
  if (['done', 'reading', 'fav', 'tagadd', 'tagdel'].includes(kind)) {
    const body = { ids };
    let undoBody = null, undoMsg = '';
    if (kind === 'done') { body.op = 'done'; }
    if (kind === 'reading') { body.op = 'status'; body.value = 'reading'; }
    if (kind === 'fav') { body.op = 'fav'; body.value = 1; }
    if (kind === 'tagadd' || kind === 'tagdel') {
      const tin = $('#batch-tag-in');
      const t = tin ? String(tin.value || '').trim().slice(0, 24) : '';
      if (!t) { toast('先在框里填标签名'); if (tin) tin.focus(); return; }
      body.op = kind === 'tagadd' ? 'add_tag' : 'remove_tag'; body.value = t;
      undoBody = { ids: ids, op: kind === 'tagadd' ? 'remove_tag' : 'add_tag', value: t };
      undoMsg = '撤销';
    }
    try {
      const r = await post('/api/batch', body);
      const n = r.updated || 0;
      if (undoBody) {
        toast('已' + (kind === 'tagadd' ? '加' : '去') + '标签「' + body.value + '」：' + n + ' 本', { act: undoMsg, fn: async () => {
          try { await post('/api/batch', undoBody); toast('已撤销'); S.selected.clear(); await refreshData(true); } catch (e2) { errToast(e2, '撤销失败：'); }
        } });
      } else { toast('已更新 ' + n + ' 本'); }
      await refreshData(true);
    } catch (e) { errToast(e, '批量操作失败：'); }
    return;
  }
  if (kind === 'remove') {
    if (!confirm('把选中的 ' + ids.length + ' 本书移入书库回收站？\n文件会从书架移除并放到 _书阁回收站，可在「整理中心 → 回收站」恢复；不会直接永久删除。')) return;
    try {
      const r = await post('/api/ops/quarantine', { ids, reason: '批量手动移入回收站' });
      if (r && r.error) return toast(r.error);
      toast('已移入回收站 ' + ((r && r.moved) || 0) + ' 本，可在整理中心 → 回收站恢复或彻底清理');
      S.batchMode = false; S.selected.clear();
      await refreshData(true);
    } catch (e) { errToast(e, '移入回收站失败：'); }
    return;
  }
  if (kind === 'replace') return openBatchTool('replace');
  if (kind === 'rename') return openBatchTool('rename');
  if (kind === 'merge') return openBatchTool('merge');
  if (kind === 'txt2epub') return openBatchTool('txt2epub');
  if (kind === 'meta') return openBatchMeta();
}

/* ---------- 全局搜索 ---------- */
async function renderSearch(el, token) {
  el.innerHTML = '<div class="empty">正在搜索…</div>';
  const mode = S.ftsSearch ? 'all' : 'meta';
  const qs = new URLSearchParams();
  qs.set('q', S.q); qs.set('mode', mode);
  if (S.searchAuthor) qs.set('author', S.searchAuthor);
  if (S.searchTag) qs.set('tag', S.searchTag);
  if (S.searchFmt && S.searchFmt !== 'all') qs.set('fmt', S.searchFmt);
  if (S.searchStatus && S.searchStatus !== 'all') qs.set('status', S.searchStatus);
  let d, authors = [];
  try {
    const [dd, aa] = await Promise.all([
      api('/api/search?' + qs.toString()),
      api('/api/facets?type=author').then(x => x.items || []).catch(() => [])
    ]);
    d = dd; authors = aa;
  } catch (e) { if (token === renderToken) el.innerHTML = '<div class="empty">搜索失败：' + esc(e.message) + '</div>'; return; }
  if (token !== renderToken) return;
  S.searchRes = d;
  // 搜索历史
  if (S.q) {
    const hist = (S.searchHistory || []).filter(x => x !== S.q);
    hist.unshift(S.q); S.searchHistory = hist.slice(0, 12);
    try { localStorage.setItem('shuge_search_hist', JSON.stringify(S.searchHistory)); } catch (e) {}
  }
  updateTop();
  const filt = S.searchFilter || 'all';
  const nMeta = d.total_meta || 0, nHits = d.total_hits || 0, nHitBooks = d.total_hit_books || 0;
  const extMap = (S.meta && S.meta.counts && S.meta.counts.ext) || {};
  const fmts = Array.from(new Set(Object.keys(extMap).concat(['epub', 'txt', 'pdf', 'mobi', 'azw3']))).sort();
  const tags = ((S.meta && S.meta.tags) || []).map(t => t.name);
  let html = '<div class="filters search-filters" style="align-items:flex-start">' +
    '<div class="chips"><select class="sel" id="sf-author" data-sauthor aria-label="按作者筛选"><option value="">全部作者</option>' +
    authors.map(a => '<option value="' + esc(a.name) + '"' + (S.searchAuthor === a.name ? ' selected' : '') + '>' + esc(short(a.name, 18)) + ' (' + a.count + ')</option>').join('') + '</select>' +
    '<select class="sel" id="sf-tag" data-stag aria-label="按标签筛选"><option value="">全部标签</option>' +
    tags.map(t => '<option value="' + esc(t) + '"' + (S.searchTag === t ? ' selected' : '') + '>' + esc(short(t, 18)) + '</option>').join('') + '</select>' +
    '<select class="sel" id="sf-fmt" data-sfmt aria-label="按格式筛选"><option value="all">全部格式</option>' +
    fmts.map(f => '<option value="' + esc(f) + '"' + (S.searchFmt === f ? ' selected' : '') + '>' + esc(fmtLabel(f)) + '</option>').join('') + '</select>' +
    '<select class="sel" id="sf-status" data-sstatus aria-label="按状态筛选"><option value="all">全部状态</option>' +
    [['unread', '未读'], ['reading', '在读'], ['done', '已读']].map(x => '<option value="' + x[0] + '"' + (S.searchStatus === x[0] ? ' selected' : '') + '>' + x[1] + '</option>').join('') + '</select>' +
    (S.searchAuthor || S.searchTag || S.searchFmt !== 'all' || S.searchStatus !== 'all' ? '<button class="btn ghost" data-act="search-clear-filters" style="padding:4px 10px;font-size:12px">清空筛选</button>' : '') +
    '</div><div class="hint" style="margin:2px 0 0">空格 = 多关键词 AND；<b>-词</b> = 排除含该词的书籍或正文（例：少女 -虐）</div></div>';
  if ((S.searchHistory || []).length) {
    html += '<div class="search-history" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin:0 0 10px"><span class="hint" style="margin:0">搜索历史：</span>' +
      S.searchHistory.map(h => '<button class="chip" data-history="' + esc(h) + '">' + esc(short(h, 22)) + '</button>').join('') +
      '<button class="chip" data-act="search-clear-history">清除历史</button></div>';
  }
  html += '<div class="search-controls"><div class="chips">' +
    '<button class="chip' + (filt === 'all' ? ' on' : '') + '" data-sfilter="all">全部</button>' +
    '<button class="chip' + (filt === 'meta' ? ' on' : '') + '" data-sfilter="meta">书名 / 作者 ' + nMeta + '</button>' +
    (mode === 'all' ? '<button class="chip' + (filt === 'text' ? ' on' : '') + '" data-sfilter="text">正文命中 ' + nHits + '</button>' : '') +
    '</div><span class="sum">' + (mode === 'all' ? ('正文命中 ' + nHitBooks + ' 本 · 最多显示前 40 本') : '当前只搜书名/作者/标签，点搜索框「全文」可搜正文') + '</span></div>';
  if (filt !== 'text' && d.meta && d.meta.length) {
    html += '<div class="sec-h">书名 / 作者 / 标签匹配 <small>' + nMeta + ' 本</small></div><div class="grid">' + d.meta.map(cardHtml).join('') + '</div>';
  }
  if (mode === 'all' && filt !== 'meta') {
    if (!d.indexed) {
      html += '<div class="hint" style="margin-top:14px">全文索引尚未建立：到「整理中心 → 全文搜索索引」点一次「继续索引」，之后就能搜正文了。</div>';
    } else if (d.groups && d.groups.length) {
      html += '<div class="sec-h" style="margin-top:22px">正文命中 <small>' + nHitBooks + ' 本 · ' + nHits + ' 处</small></div>';
      html += d.groups.map(g => {
        const b = g.book;
        const hits = (g.hits || []).map(h => {
          const sn = esc(h.snip || '').replace(/\[\[/g, '<mark>').replace(/\]\]/g, '</mark>');
          const plain = (h.snip || '').replace(/\[\[|\]\]/g, '').slice(0, 30);
          return '<div class="hit-item" data-hit-book="' + b.id + '" data-hit-chapter="' + h.chapter + '" data-hit-snip="' + esc(plain) + '">' +
            '<div class="hb">' + (h.ctitle ? esc(h.ctitle) : ('第 ' + (h.chapter + 1) + ' 章')) + '</div><div class="hs">' + sn + '</div></div>';
        }).join('');
        return '<div class="hit-group"><div class="hit-group-h" data-hit-open="' + b.id + '">' +
          '<span class="bt">《' + esc(b.title || b.name) + '》</span><span class="ba">' + esc(b.author || String(b.ext || '').toUpperCase()) + '</span>' +
          '<span class="bc">命中 ' + g.count + ' 处</span></div>' + hits + '</div>';
      }).join('');
    } else if (!d.meta || !d.meta.length) {
      html += '<div class="empty"><b>没有找到匹配的书籍或正文</b>换个关键词试试。</div>';
    }
  }
  if (filt === 'meta' && (!d.meta || !d.meta.length)) html += '<div class="hint">没有书名 / 作者 / 标签匹配「' + esc(S.q) + '」。</div>';
  if (filt === 'text' && mode === 'all' && d.indexed && (!d.groups || !d.groups.length)) html += '<div class="hint">正文里没有找到「' + esc(S.q) + '」。</div>';
  if (!d.meta?.length && !(d.groups && d.groups.length) && !d.indexed) html += '<div class="empty"><b>没有找到匹配的书籍</b>可以到「整理中心」建立全文索引后再搜正文，或换个关键词。</div>';
  el.innerHTML = html;
}

/* ---------- 阅读统计（增强） ---------- */
function fmtMinutes(m) {
  if (m == null) return '—';
  m = Math.max(0, Math.round(m));
  if (m < 60) return m + ' 分钟';
  const h = Math.floor(m / 60), r = m % 60;
  return h + ' 小时' + (r ? ' ' + r + ' 分钟' : '');
}
async function renderStats(el, token) {
  if (!S.rstat) el.innerHTML = '<div class="empty">正在统计阅读数据…</div>';
  let d;
  try { d = await api('/api/stats/reading'); }
  catch (e) { if (token === renderToken) el.innerHTML = '<div class="empty">读取阅读统计失败：' + esc(e.message) + '</div>'; return; }
  if (token !== renderToken) return;
  S.rstat = d;
  const range = S.statsRange === 'month' ? 'month' : 'week';
  const series = range === 'month' ? (d.days30 || []) : (d.days || []);
  const totalSec = range === 'month' ? (d.month_seconds || 0) : (d.week_seconds || 0);
  const maxD = Math.max(60, ...series.map(x => x.seconds || 0));
  const goalPct = d.today_pct || 0;
  let html = '<div class="stat-hero">' +
    '<div class="sh"><div class="v">' + (d.streak_current || 0) + ' 天</div><div class="k">连续阅读（当前）</div></div>' +
    '<div class="sh"><div class="v">' + (d.streak_longest || 0) + ' 天</div><div class="k">最长连续阅读</div></div>' +
    '<div class="sh"><div class="v">' + fmtDur(d.today_seconds || 0) + '</div><div class="k">今日阅读</div></div>' +
    '<div class="sh"><div class="v">' + fmtDur(d.total_seconds || 0) + '</div><div class="k">累计阅读</div></div>' +
    '<div class="sh"><div class="v">' + (d.avg_speed_cpm || 350) + ' <span style="font-size:12px;font-weight:400">字/分</span></div><div class="k">平均阅读速度</div></div>' +
    '<div class="sh"><div class="v">' + (d.finished || 0) + ' 本</div><div class="k">已读完</div></div></div>';
  html += '<div class="sec-h">每日阅读目标 <small>今日 ' + fmtDur(d.today_seconds || 0) + ' / 目标 ' + (d.goal_min || 30) + ' 分钟</small></div>' +
    '<div style="height:9px;background:var(--panel2);border-radius:5px;overflow:hidden;margin-bottom:8px"><i style="display:block;height:100%;width:' + goalPct + '%;background:linear-gradient(90deg,var(--gold),var(--gold2))"></i></div>' +
    '<div class="mrow"><button class="btn ghost" data-act="goal-set">设置每日目标（当前 ' + (d.goal_min || 30) + ' 分钟）</button></div>';
  html += '<div class="sec-h">周 / 月阅读时长 <small>' + (range === 'month' ? '近 30 天共 ' : '近 7 天共 ') + fmtDur(totalSec) + '</small></div>' +
    '<div class="chips" style="margin-bottom:8px"><button class="chip' + (range === 'week' ? ' on' : '') + '" data-statsrange="week">周视图（7 天）</button>' +
    '<button class="chip' + (range === 'month' ? ' on' : '') + '" data-statsrange="month">月视图（30 天）</button></div>' +
    '<div class="chart-bars" aria-label="阅读时长柱状图">' + series.map(dd => {
      const bh = Math.max(2, Math.round((dd.seconds || 0) / maxD * 92));
      return '<div class="cb" title="' + esc(dd.full || dd.date) + ' · ' + fmtDur(dd.seconds) + '"><i style="height:' + bh + 'px"></i><span>' + esc((dd.date || '').slice(range === 'month' ? 3 : 0)) + '</span></div>';
    }).join('') + '</div>';
  if (range === 'week' && (d.weeks || []).length) {
    html += '<div class="hint" style="margin:2px 0 8px">最近 8 周：' + d.weeks.map(w => esc(w.start) + ' 起 ' + fmtDur(w.seconds)).join(' · ') + '</div>';
  }
  html += '<div class="sec-h">按当前速度估算剩余阅读时间 <small>速度按你最近的阅读记录估算（' + (d.avg_speed_cpm || 350) + ' 字/分钟）；字符进度越读越准</small></div>';
  const rem = d.books_remaining || [];
  if (!rem.length) html += '<div class="hint">还没有在读的书。开始阅读一本后，这里会显示每本书预计还要读多久。</div>';
  else html += '<div class="remain-grid">' + rem.map(b => {
    const pct = Math.round(b.pct || 0);
    return '<div class="remain-card" role="button" tabindex="0" data-act="continue-read" data-id="' + b.id + '">' +
      '<div style="flex:1;min-width:0"><div class="rc-t">' + esc(b.title || '未命名') + '</div>' +
      '<div class="hint" style="margin:2px 0 0">已读 ' + pct + '% · ' + (b.wc ? fmtWc(b.wc) : '字数未知') + '</div></div>' +
      '<div class="rc-m">' + (b.remaining_minutes != null ? ('还需 ' + fmtMinutes(b.remaining_minutes)) : '—') + '</div></div>';
  }).join('') + '</div>';
  html += '<div class="sec-h">阅读建议</div><div class="hint">· 连续阅读天数以本地自然日计算：今天读了算今天，今天还没读但昨天读了则从昨天往前连续计数。<br>· 阅读速度来自阅读器上报的阅读时长与进度变化（无记录时按 350 字/分钟保守估算）；切换字号/设备不会改变已记进度。<br>· 周/月视图只展示在你电脑本机，不上传任何地方。</div>';
  el.innerHTML = html;
}

/* ---------- 批注笔记（跨书汇总） ---------- */
async function renderNotes(el, token) {
  if (!S.notes) el.innerHTML = '<div class="empty">正在读取批注…</div>';
  const qs = new URLSearchParams();
  if (S.notesQ) qs.set('q', S.notesQ);
  if (S.notesOnlyNote) qs.set('note', '1');
  qs.set('limit', '400');
  let d;
  try { d = await api('/api/annotations?' + qs.toString()); }
  catch (e) { if (token === renderToken) el.innerHTML = '<div class="empty">读取批注失败：' + esc(e.message) + '</div>'; return; }
  if (token !== renderToken) return;
  S.notes = d;
  const st = d.stats || {};
  const items = d.items || [];
  let html = '<div class="note-top"><div class="search-mini">' +
    '<input id="notes-q" placeholder="搜索批注原文或想法…" value="' + esc(S.notesQ) + '">' +
    '<button class="btn" data-act="notes-search">搜索</button>' +
    (S.notesQ || S.notesOnlyNote ? '<button class="btn ghost" data-act="notes-clear">清空</button>' : '') +
    '</div><div class="chips"><button class="chip' + (!S.notesOnlyNote ? ' on' : '') + '" data-act="notes-all">全部</button><button class="chip' + (S.notesOnlyNote ? ' on' : '') + '" data-act="notes-onlynote">只看有想法</button></div></div>';
  html += '<div class="note-stats"><span><b>' + (st.total || 0) + '</b>条批注</span><span><b>' + (st.with_note || 0) + '</b>条写了想法</span><span><b>' + (st.books || 0) + '</b>本书</span>' +
    '<span style="margin-left:auto;display:inline-flex;gap:6px;flex-wrap:wrap">导出全部：' +
    '<button class="btn ghost" style="padding:3px 9px;font-size:11.5px" data-act="notes-export" data-fmt="html">书摘卡片 HTML</button>' +
    '<button class="btn ghost" style="padding:3px 9px;font-size:11.5px" data-act="notes-export" data-fmt="md">Markdown</button>' +
    '<button class="btn ghost" style="padding:3px 9px;font-size:11.5px" data-act="notes-export" data-fmt="csv">CSV</button>' +
    '<button class="btn ghost" style="padding:3px 9px;font-size:11.5px" data-act="notes-export" data-fmt="json">JSON</button></span></div>';
  if (!items.length) {
    html += (S.notesQ || S.notesOnlyNote)
      ? '<div class="empty"><b>没有符合条件的批注</b>换个关键词，或点「全部」。<div class="mrow" style="justify-content:center;margin-top:10px"><button class="btn ghost" data-act="notes-clear">清空筛选</button></div></div>'
      : '<div class="empty"><b>还没有批注笔记</b>打开任意一本 EPUB 或文本文档（TXT/FB2/DOCX 等），选中一段文字，就能用 5 色高亮 / 下划线 / 写想法；批注会自动汇总到这里，还能一键导出成书摘卡片（HTML）。<div class="mrow" style="justify-content:center;margin-top:10px"><button class="btn" data-act="goto-shelf">去书架挑一本书</button></div></div>';
    el.innerHTML = html;
    return;
  }
  const groups = [], gm = {};
  for (const a of items) {
    if (!gm[a.book_id]) { gm[a.book_id] = { book_id: a.book_id, title: a.book_title || '未知书籍', author: a.book_author || '', ext: a.book_ext || '', items: [] }; groups.push(gm[a.book_id]); }
    gm[a.book_id].items.push(a);
  }
  html += groups.map(g => {
    const first = g.items[0];
    return '<div class="note-book"><div class="note-book-h" data-act="notes-open" data-id="' + g.book_id + '" data-chapter="' + (+first.chapter || 0) + '" title="打开这本书继续阅读">' +
      '<span class="nt">《' + esc(g.title) + '》</span>' + (g.author ? '<span class="na">' + esc(g.author) + '</span>' : '') +
      '<span class="nc">' + g.items.length + ' 条 · 打开阅读 →</span></div>' +
      g.items.map(a => {
        const when = a.updated ? relTime(a.updated) : '';
        const quoteAttr = esc((a.quote || '').slice(0, 60));
        return '<div class="note-card c-' + esc(a.color || 'yellow') + '">' +
          '<div class="note-quote" data-act="note-jump" data-book="' + a.book_id + '" data-chapter="' + (+a.chapter || 0) + '" data-quote="' + quoteAttr + '" data-anchor="' + (a.anchor != null ? a.anchor : -1) + '">' + esc(a.quote || '') + '</div>' +
          (a.note ? '<div class="note-note"><span class="lab">想法</span>' + esc(a.note) + '</div>' : '') +
          '<div class="note-meta"><span>' + esc(a.chapter_label || a.chapter_title || ('第 ' + ((+a.chapter || 0) + 1) + ' 章')) + ' · ' + Math.round(a.pct || 0) + '%</span>' + (when ? '<span>' + when + '</span>' : '') +
          '<span style="margin-left:auto;display:inline-flex;gap:6px">' +
          '<button data-act="note-jump" data-book="' + a.book_id + '" data-chapter="' + (+a.chapter || 0) + '" data-quote="' + quoteAttr + '" data-anchor="' + (a.anchor != null ? a.anchor : -1) + '">定位原文</button>' +
          '<button data-act="note-edit" data-id="' + a.id + '">编辑</button>' +
          '<button class="del" data-act="note-del" data-id="' + a.id + '">删除</button></span></div></div>';
      }).join('') + '</div>';
  }).join('');
  el.innerHTML = html;
}
function openNoteEditor(id) {
  const items = (S.notes && S.notes.items) || [];
  const a = items.find(x => String(x.id) === String(id)); if (!a) return;
  S.modalNote = a;
  const colors = [['yellow', '黄'], ['green', '绿'], ['blue', '蓝'], ['pink', '粉'], ['purple', '紫'], ['underline', '下划线']];
  modalCard('<h3>编辑批注</h3><div class="note-quote" style="margin-bottom:12px;cursor:default;background:var(--panel2);border-radius:8px;padding:10px 12px">' + esc(a.quote || '') + '</div>' +
    '<div class="form-row"><label>想法</label><textarea id="ne-note" style="min-height:110px" placeholder="写下你的想法（可留空）">' + esc(a.note || '') + '</textarea></div>' +
    '<div class="form-row"><label>颜色</label><select id="ne-color">' + colors.map(c => '<option value="' + c[0] + '"' + ((a.color || 'yellow') === c[0] ? ' selected' : '') + '>' + c[1] + '</option>').join('') + '</select></div>' +
    '<div class="mrow"><button class="btn gold" data-toolact="note-save">保存</button><span class="v2-msg" id="ne-msg"></span></div>');
  S.modalId = null; S.modalData = null;
}

/* ---------- 作者 / 系列列表 ---------- */
async function renderFacets(el, token, type) {
  el.innerHTML = skeletonHtml();
  let d;
  try { d = await api('/api/facets?type=' + type); } catch (e) { if (token === renderToken) el.innerHTML = '<div class="empty"><b>加载失败</b>' + esc(e.message) + '</div>'; return; }
  if (token !== renderToken) return;
  if (!d.items.length) { el.innerHTML = '<div class="empty"><div class="empty-ico"><svg viewBox="0 0 24 24"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg></div><b>还没有' + (type === 'author' ? '作者' : '系列') + '信息</b>EPUB 的元数据里可能没有写；可以到书籍详情里「编辑 EPUB / 编辑信息」补上。</div>'; return; }
  const totalBooks = d.items.reduce((a, x) => a + (+x.count || 0), 0);
  const titleExtra = (type === 'author' && S.auth && S.auth.user && S.auth.user.role === 'admin')
    ? '<button class="btn ghost" data-act="alias-mgr" style="margin-left:10px">合并作者别名…</button>' : '';
  el.innerHTML = '<div class="facet-top"><span>共 <b>' + fmtNum(d.items.length) + '</b> ' + (type === 'author' ? '位作者' : '个系列') + ' · 覆盖 <b>' + fmtNum(totalBooks) + '</b> 本次藏书' + titleExtra + '</span><span>按藏书数从多到少排列</span></div>' +
    '<div class="facet-grid">' + d.items.map(it => '<div class="facet-card" role="button" tabindex="0" data-facet="' + type + '" data-name="' + esc(it.name) + '" aria-label="' + esc(it.name + ' · ' + it.count + ' 本') + '">' +
    '<div class="fcover">' + (it.cover_id ? '<img loading="lazy" decoding="async" src="/api/book/' + it.cover_id + '/cover" alt="" onerror="this.remove()">' : '') + '</div>' +
    '<div><div class="fn">' + esc(it.name) + '</div><div class="fc">' + fmtNum(it.count) + ' 本</div></div></div>').join('') + '</div>';
}

async function openAuthorAliasModal() {
  let aliases = [], authors = [];
  try {
    const [a, f] = await Promise.all([api('/api/iteration/aliases'), api('/api/facets?type=author')]);
    aliases = a.items || []; authors = (f.items || []).map(x => x.name);
  } catch (e) { toast('读取作者别名失败：' + e.message); return; }
  const rows = aliases.length ? aliases.map(a => '<div class="v2-item"><span class="nm">' + esc(a.alias) + ' → ' + esc(a.main) + '</span><button class="btn ghost" data-toolact="alias-del" data-v="' + esc(a.alias) + '">撤销合并</button></div>').join('') : '<div class="hint" style="margin:0">还没有别名；添加后同一位作者的多种写法会合并显示、筛选和搜索，原 books.author 与文件目录都不会被改动。</div>';
  modalCard('<h3>合并作者别名</h3>' +
    '<div class="v2-msg">只影响展示、筛选、搜索与作者视图，不改数据库里的作者字段、不动作者舱目录；可随时撤销。搜索别名仍能找到主作者的书。</div>' +
    '<div class="v2-list" style="margin-top:8px">' + rows + '</div>' +
    '<h4 style="margin:14px 0 6px">添加别名</h4>' +
    '<div class="form-row"><label>别名（例如：某作者 / 笔名）</label><input id="alias-alias" maxlength="80" placeholder="要被合并的写法"></div>' +
    '<div class="form-row"><label>合并到（主作者名）</label><input id="alias-main" list="alias-authors" maxlength="80" placeholder="保留显示的作者名"><datalist id="alias-authors">' + authors.map(n => '<option value="' + esc(n) + '"></option>').join('') + '</datalist></div>' +
    '<div class="mrow"><button class="btn gold" data-toolact="alias-save">保存合并</button><button class="btn ghost" data-toolact="close">关闭</button>' + helpAnchor('作者') + '</div>');
}

/* ---------- 对账报告 / 空间账本 / 选书随身包 ---------- */
async function openTxtClinic(id) {
  S.clinicBookId = id;
  S.clinicOpts = { glued: true, hardwrap: false, repeat_headers: true, blank_lines: true, ads: false };
  S.clinicData = null;
  modalCard('<h3>TXT 排版诊所 <small>结构修复 · 不改原书</small></h3>' +
    '<div class="v2-msg">只做结构修复：粘连的章节标题拆行、重复页眉页脚、空行堆积，可选整本硬换行合段与广告行；不做删词改内容。原书不会被修改，另存到 <code>_已转换/</code> 生成新书，可撤销。</div>' +
    '<div class="clinic-opts">' +
      '<label><input type="checkbox" data-clinic-opt="glued" checked> 粘连标题拆行</label>' +
      '<label><input type="checkbox" data-clinic-opt="repeat_headers" checked> 重复页眉页脚</label>' +
      '<label><input type="checkbox" data-clinic-opt="blank_lines" checked> 空行堆积</label>' +
      '<label><input type="checkbox" data-clinic-opt="hardwrap"> 硬换行合段</label>' +
      '<label><input type="checkbox" data-clinic-opt="ads"> 广告 / 站点行</label>' +
    '</div>' +
    '<div class="mrow"><button class="btn gold" data-toolact="clinic-apply">另存为新文件</button><button class="btn ghost" data-toolact="close">关闭</button>' + helpAnchor('TXT 整理') + '</div>' +
    '<div id="clinic-result"></div><div id="clinic-preview"><div class="hint" style="padding:12px">正在分析结构…</div></div>');
  const optsEls = $$('#modal [data-clinic-opt]');
  optsEls.forEach(cb => cb.addEventListener('change', () => { S.clinicOpts[cb.dataset.clinicOpt] = !!cb.checked; loadTxtClinicPreview(); }));
  await loadTxtClinicPreview();
}
async function loadTxtClinicPreview() {
  if (!S.clinicBookId) return;
  const box = $('#clinic-preview');
  if (box) box.innerHTML = '<div class="hint" style="padding:12px">正在分析结构…</div>';
  try {
    const d = await post('/api/book/' + S.clinicBookId + '/clinic/preview', { options: S.clinicOpts || {} });
    if (d && d.error) { if (box) box.innerHTML = '<div class="hint" style="color:var(--red)">' + esc(d.error) + '</div>'; return; }
    S.clinicData = d;
    const st = d.stats || {}, ch = st.changes || {};
    const diagLabels = { glued: '粘连标题拆行', hardwrap: '硬换行合段', repeat_headers: '重复页眉页脚', blank_lines: '空行堆积', ads: '广告行' };
    const line = k => ch[k] ? '<span class="dbadge">' + (diagLabels[k] || k) + ' ×' + ch[k] + '</span>' : '';
    if (box) box.innerHTML = '<div class="sec-h" style="margin-top:4px">诊断结果 <small>原 ' + st.before_lines + ' 行 / ' + st.before_chars + ' 字 → 预计 ' + st.after_lines + ' 行 / ' + st.after_chars + ' 字' + (st.changed ? '' : ' · 当前选项没有发现可修复项') + '</small></div>' +
      '<div class="mrow" style="margin:0 0 6px">' + (line('glued') || '') + (line('hardwrap') || '') + (line('repeat_headers') || '') + (line('blank_lines') || '') + (line('ads') || '') + '</div>' +
      '<div class="clinic-diff"><div><b>原文（预览）</b><pre>' + esc((d.preview && d.preview.before) || '') + '</pre></div><div><b>修复后（预览）</b><pre>' + esc((d.preview && d.preview.after) || '') + '</pre></div></div>';
  } catch (e) { if (box) box.innerHTML = '<div class="hint" style="color:var(--red)">分析失败：' + esc(e.message) + '</div>'; }
}

async function openPortableExportModal() {
  let items = [];
  try { const d = await api('/api/books?limit=500&sort=recent&slim=1'); items = d.items || []; }
  catch (e) { toast('读取书籍失败：' + e.message); return; }
  S.portableBooks = items; S.portableQ = '';
  modalCard('<h3>导出选书随身包</h3>' +
    '<div class="v2-msg">把选中的书连同阅读进度、书签、批注、标签和读后记装进一个 zip，方便带到另一台电脑导入；勾选「试读包」可不带个人批注与进度。</div>' +
    '<div class="form-row" style="margin-top:8px"><label>筛选</label><input id="portable-search" placeholder="输入书名或作者过滤" autocomplete="off"></div>' +
    '<div class="mrow" style="margin:4px 0 6px"><button class="btn ghost" type="button" data-toolact="portable-select-all">全选当前列表</button><button class="btn ghost" type="button" data-toolact="portable-select-none">清空选择</button><span class="hint" style="margin:0" id="portable-sel-count"></span></div>' +
    '<div id="portable-list" class="v2-list" style="max-height:250px;overflow:auto;border:1px solid var(--line);border-radius:10px;padding:6px"></div>' +
    '<div style="display:flex;gap:16px;flex-wrap:wrap;margin:10px 0 2px"><label class="hint" style="margin:0;display:flex;gap:6px;align-items:center"><input type="checkbox" id="pe-no-notes"> 不带个人批注/书签/读后记（试读包）</label><label class="hint" style="margin:0;display:flex;gap:6px;align-items:center"><input type="checkbox" id="pe-no-progress"> 不带阅读进度</label></div>' +
    '<div class="mrow"><button class="btn gold" data-toolact="portable-export-go">生成并下载 zip</button><button class="btn ghost" data-toolact="close">取消</button>' + helpAnchor('随身包') + '</div>');
  renderPortableBookList();
  const q = $('#portable-search');
  if (q) q.addEventListener('input', () => { S.portableQ = q.value.trim().toLowerCase(); renderPortableBookList(); });
}
function renderPortableBookList() {
  const box = $('#portable-list'); if (!box) return;
  const q = S.portableQ || '';
  const list = (S.portableBooks || []).filter(b => !q || ((b.title || '') + ' ' + (b.author || '') + ' ' + (b.name || '')).toLowerCase().includes(q));
  box.innerHTML = list.length ? list.slice(0, 200).map(b => '<label class="v2-item" style="cursor:pointer"><span class="nm" style="display:flex;gap:8px;align-items:center"><input type="checkbox" data-portable-id="' + b.id + '"> ' + esc(b.title || b.name) + ' <span class="hint" style="margin:0">' + esc(b.author || '') + ' · ' + esc((b.ext || '').toUpperCase()) + ' · ' + fmtSize(b.size) + '</span></span></label>').join('') : '<div class="hint" style="margin:0;padding:8px">没有匹配的书</div>';
  updatePortableSelCount();
}
function updatePortableSelCount() {
  const n = $$('#portable-list [data-portable-id]:checked').length;
  const el = $('#portable-sel-count'); if (el) el.textContent = '已选 ' + n + ' 本（最多 200 本 / 约 480MB）';
}
function pickPortableImport() {
  const inp = document.createElement('input');
  inp.type = 'file'; inp.accept = '.zip,application/zip'; inp.style.display = 'none';
  document.body.appendChild(inp);
  inp.onchange = async () => { const f = inp.files && inp.files[0]; inp.remove(); if (f) await uploadPortablePack(f); };
  inp.click();
}
async function uploadPortablePack(file) {
  if (!file) return;  const bar = $('#upbar');
  if (bar) { bar.classList.add('on'); bar.textContent = '正在导入随身包：' + file.name; }
  try {
    const d = await new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/iteration/portable/import');
      xhr.setRequestHeader('Content-Type', 'application/octet-stream');
      xhr.setRequestHeader('X-CSRF-Token', S.csrf || '');
      xhr.setRequestHeader('X-File-Name', encodeURIComponent(file.name));
      xhr.upload.onprogress = e => { if (e.lengthComputable && bar) bar.textContent = '正在导入随身包：' + file.name + ' ' + Math.round(e.loaded / e.total * 100) + '%'; };
      xhr.onload = () => { let j = {}; try { j = JSON.parse(xhr.responseText); } catch (e) {} if (xhr.status >= 200 && xhr.status < 300) resolve(j); else reject(new Error(j.error || ('HTTP ' + xhr.status))); };
      xhr.onerror = () => reject(new Error('网络错误'));
      xhr.send(file);
    });
    if (bar) bar.classList.remove('on');
    toast(d.message || '随身包导入完成');
    await refreshData(true);
    modalCard('<h3>随身包导入结果</h3>' +
      '<div class="v2-msg">新书 <b>' + (d.imported || 0) + '</b> 本 · 已存在合并 <b>' + (d.merged || 0) + '</b> 本 · 失败 ' + ((d.errors || []).length) + ' 个</div>' +
      ((d.errors || []).length ? '<div class="v2-list" style="margin-top:8px">' + d.errors.slice(0, 20).map(x => '<div class="v2-item"><span class="nm">' + esc(String(x)) + '</span></div>').join('') + '</div>' : '') +
      '<div class="mrow">' + (d.job_id ? '<button class="btn ghost" data-toolact="portable-undo" data-id="' + esc(d.job_id) + '">撤销本次导入</button>' : '') + '<button class="btn gold" data-toolact="close">完成</button></div>');
  } catch (e) {
    if (bar) bar.classList.remove('on');
    toast('导入随身包失败：' + e.message);
  }
}
async function openPortableJobsModal() {
  try {
    const d = await api('/api/iteration/jobs');
    const items = (d.items || []).filter(j => j.kind === 'portable_import');
    modalCard('<h3>随身包导入记录</h3><div class="v2-list">' + (items.length ? items.map(j => '<div class="v2-item"><span class="nm">' + esc(j.summary || '') + ' <span class="hint" style="margin:0">' + esc(fmtFullDate(j.ts)) + '</span></span>' + (j.undoable && !j.undone ? '<button class="btn ghost" data-toolact="portable-undo" data-id="' + esc(j.id) + '">撤销</button>' : '<span class="hint" style="margin:0">' + (j.undone ? '已撤销' : '') + '</span>') + '</div>').join('') : '<div class="hint">还没有随身包导入记录</div>') + '</div><div class="mrow"><button class="btn gold" data-toolact="close">关闭</button></div>');
  } catch (e) { toast('读取导入记录失败：' + e.message); }
}

/* ---------- 书库分类总览：所有大类 / 小类的数字统计 ---------- */
function overviewHtml(meta, authors, series) {
  meta = meta || {};
  const c = meta.counts || {};
  const ext = c.ext || {};
  const total = +c.book || 0;
  const pctW = n => total ? Math.max(0, Math.min(100, Math.round((+n || 0) / total * 1000) / 10)) : 0;
  const statusDefs = [
    ['unread', '未读', '#a89b84'], ['reading', '在读', '#c9a15f'], ['done', '已读', '#8aa791'],
    ['fav', '收藏', '#c9715c'], ['notes', '批注', '#7f9bb3'],
  ];
  const statusNums = { unread: c.unread || 0, reading: c.reading || 0, done: c.done || 0, fav: c.fav || 0, notes: c.notes || 0 };
  const extKeys = Object.keys(ext).filter(f => (ext[f] || 0) > 0);
  const sortedExt = extKeys.slice().sort((a, b) => (ext[b] || 0) - (ext[a] || 0));
  // 顶部比例条
  let barHtml = '';
  if (total > 0 && sortedExt.length) {
    const top = sortedExt.slice(0, 8);
    const rest = sortedExt.slice(8).reduce((a, f) => a + (ext[f] || 0), 0);
    barHtml = '<div class="ov-fmtbar" aria-hidden="true">' + top.map(f => '<i style="width:' + pctW(ext[f]) + '%;background:' + fmtColor(f) + '" title="' + esc(fmtLabel(f) + ' · ' + ext[f] + ' 本') + '"></i>').join('') +
      (rest > 0 ? '<i style="width:' + pctW(rest) + '%;background:var(--tx3)" title="其他 ' + rest + ' 本"></i>' : '') + '</div>';
  }
  // 大类 → 小类
  const groups = FMT_GROUP_DEFS.map(g => ({ label: g.label, exts: g.exts.filter(f => (ext[f] || 0) > 0), allExts: g.exts }));
  const known = new Set(FMT_GROUP_DEFS.reduce((a, g) => a.concat(g.exts), []));
  const otherExts = extKeys.filter(f => !known.has(f));
  if (otherExts.length) groups.push({ label: '其他格式', exts: otherExts, allExts: otherExts });
  const catHtml = '<div class="ov-cats">' + groups.map((g, gi) => {
    const gcount = g.exts.reduce((a, f) => a + (ext[f] || 0), 0);
    const color = g.exts.length ? fmtColor(g.exts[0]) : ['#c9a15f', '#c9715c', '#7f9bb3', '#8aa791', '#a89b84'][gi % 5];
    const pills = g.exts.length ? g.exts.slice().sort((a, b) => (ext[b] || 0) - (ext[a] || 0)).map(f => '<button class="ov-pill" data-ov="fmt" data-fmt="' + esc(f) + '" title="筛选 ' + esc(fmtLabel(f)) + ' · ' + ext[f] + ' 本"><span>' + esc(fmtLabel(f)) + '</span><b>' + fmtNum(ext[f]) + '</b></button>').join('') : '<span class="ov-empty">暂无藏书</span>';
    return '<div class="ov-cat"><div class="ov-cat-h"><span class="dot" style="background:' + color + '"></span><span class="nm">' + esc(g.label) + '</span><span class="ct">' + fmtNum(gcount) + ' 本</span></div><div class="ov-subfmts">' + pills + '</div></div>';
  }).join('') + '</div>';
  const heroHtml = '<div class="ov-hero">' +
    '<button class="ov-kpi main" data-ov="view" data-view="shelf" title="返回全部电子书"><span class="k">全部藏书</span><b>' + fmtNum(total) + '</b><span class="u">本' + (c.words ? ' · 约 ' + fmtWc(c.words) : '') + '</span></button>' +
    '<button class="ov-kpi" data-ov="view" data-view="reading" title="查看在读"><span class="k">在读</span><b>' + fmtNum(c.reading || 0) + '</b><span class="u">本</span></button>' +
    '<button class="ov-kpi" data-ov="status" data-status="done" title="筛选已读"><span class="k">已读</span><b>' + fmtNum(c.done || 0) + '</b><span class="u">本</span></button>' +
    '<button class="ov-kpi" data-ov="status" data-status="unread" title="筛选未读"><span class="k">未读</span><b>' + fmtNum(c.unread || 0) + '</b><span class="u">本</span></button>' +
    '<button class="ov-kpi" data-ov="view" data-view="fav" title="查看收藏"><span class="k">收藏</span><b>' + fmtNum(c.fav || 0) + '</b><span class="u">本</span></button>' +
    '<button class="ov-kpi" data-ov="view" data-view="notes" title="查看批注笔记"><span class="k">批注笔记</span><b>' + fmtNum(c.notes || 0) + '</b><span class="u">条</span></button>' +
    '</div>';
  const statusHtml = '<div class="ov-status">' + statusDefs.map(([k, label, color]) => {
    const n = statusNums[k];
    const ovAttr = k === 'notes' ? 'data-ov="view" data-view="notes"' : (k === 'fav' ? 'data-ov="view" data-view="fav"' : 'data-ov="status" data-status="' + k + '"');
    return '<button class="ov-srow" ' + ovAttr + ' title="' + esc(label + ' · ' + n + ' 本') + '"><span class="lbl">' + label + '</span><span class="bar"><i style="width:' + pctW(n) + '%;background:' + color + '"></i></span><span class="num">' + fmtNum(n) + '</span></button>';
  }).join('') + '</div>';
  const otherHtml = '<div class="ov-mini-list">' +
    '<button class="ov-row" data-ov="view" data-view="authors" title="按作者浏览"><span class="nm">作者</span><span class="ct">' + fmtNum(c.authors || 0) + ' 位</span></button>' +
    '<button class="ov-row" data-ov="view" data-view="seriesidx" title="按系列浏览"><span class="nm">系列</span><span class="ct">' + fmtNum(c.series || 0) + ' 个</span></button>' +
    '<button class="ov-row" data-ov="scroll" data-target="ov-tags" title="查看标签列表"><span class="nm">标签</span><span class="ct">' + fmtNum(c.tags_total || 0) + ' 个</span></button>' +
    '<button class="ov-row" data-ov="view" data-view="archives" title="查看压缩包"><span class="nm">压缩包</span><span class="ct">' + fmtNum(c.arch || 0) + ' 个</span></button>' +
    '<button class="ov-row" data-ov="view" data-view="curate" title="打开整理中心"><span class="nm">整理中心</span><span class="ct">体检 · 去重 · 修复</span></button>' +
    '</div>';
  const authorsTop = (authors || []).slice(0, 12);
  const authorsHtml = authorsTop.length
    ? '<div class="ov-tags">' + authorsTop.map(a => '<button class="ov-pill" data-ov="author" data-name="' + esc(a.name) + '" title="筛选作者 ' + esc(a.name) + '"><span>' + esc(short(a.name, 18)) + '</span><b>' + fmtNum(a.count) + '</b></button>').join('') + '</div>'
    : '<div class="ov-empty">还没有作者信息；可在书籍详情里补全作者。</div>';
  const seriesTop = (series || []).slice(0, 10);
  const seriesHtml = seriesTop.length
    ? '<div class="ov-tags">' + seriesTop.map(s => '<button class="ov-pill" data-ov="series" data-name="' + esc(s.name) + '" title="筛选系列 ' + esc(s.name) + '"><span>' + esc(short(s.name, 18)) + '</span><b>' + fmtNum(s.count) + '</b></button>').join('') + '</div>'
    : '<div class="ov-empty">还没有系列信息；可在书籍详情里补全系列。</div>';
  const tags = meta.tags || [];
  const tagsHtml = tags.length
    ? '<div class="ov-tags scroll">' + tags.map(t => '<button class="ov-pill" data-ov="tag" data-tag="' + esc(t.name) + '" title="筛选标签 #' + esc(t.name) + '"><span>#' + esc(t.name) + '</span><b>' + fmtNum(t.count) + '</b></button>').join('') + '</div>'
    : '<div class="ov-empty">还没有标签；在书籍详情里添加后，这里会自动统计每个标签的藏书数。</div>';
  const shelves = meta.shelves || [];
  const shelvesHtml = shelves.length
    ? '<div class="ov-shelves">' + shelves.map(s => '<button class="ov-shelf" data-ov="shelf" data-id="' + esc(s.id) + '" title="打开书架 ' + esc(s.name) + '"><span class="nm">' + esc(s.name) + '</span><span class="ru">' + esc(rulesText(s.rules)) + '</span><span class="ct">' + fmtNum(s.count || 0) + ' 本</span></button>').join('') + '</div>'
    : '<div class="ov-empty">还没有自定义书架；点侧栏「我的书架 → 管理」可以按状态 / 格式 / 标签 / 作者 / 系列自动收书并实时计数。</div>';
  return '<div class="ov-kicker">LIBRARY OVERVIEW</div><h3>书库分类总览</h3>' +
    '<div class="ov-sub">书架上每一个大类、小类都在这里列数字：点任意一项就能直接跳转筛选。全部数据来自本机数据库实时统计，不联网、不上传。</div>' +
    heroHtml +
    '<div class="ov-sec"><div class="ov-sec-h"><h4>按格式</h4><span class="st">共 ' + fmtNum(total) + ' 本 · ' + extKeys.length + ' 种格式</span></div>' + barHtml + catHtml + '</div>' +
    '<div class="ov-two ov-sec"><div><div class="ov-sec-h"><h4>按状态与收藏</h4><span class="st">实时</span></div>' + statusHtml + '</div>' +
    '<div><div class="ov-sec-h"><h4>其他大类</h4><span class="st">全部可点击</span></div>' + otherHtml + '</div></div>' +
    '<div class="ov-sec"><div class="ov-sec-h"><h4>按作者</h4><span class="st">共 ' + fmtNum(c.authors || 0) + ' 位' + (authors && authors.length > authorsTop.length ? ' · 显示前 ' + authorsTop.length + ' 位' : '') + '</span></div>' + authorsHtml +
    ((authors || []).length > authorsTop.length ? '<button class="ov-more" data-ov="view" data-view="authors">查看全部 ' + fmtNum(c.authors || 0) + ' 位作者 →</button>' : '') + '</div>' +
    '<div class="ov-sec"><div class="ov-sec-h"><h4>按系列</h4><span class="st">共 ' + fmtNum(c.series || 0) + ' 个' + (series && series.length > seriesTop.length ? ' · 显示前 ' + seriesTop.length + ' 个' : '') + '</span></div>' + seriesHtml +
    ((series || []).length > seriesTop.length ? '<button class="ov-more" data-ov="view" data-view="seriesidx">查看全部 ' + fmtNum(c.series || 0) + ' 个系列 →</button>' : '') + '</div>' +
    '<div class="ov-sec" id="ov-tags"><div class="ov-sec-h"><h4>按标签</h4><span class="st">共 ' + fmtNum(c.tags_total || 0) + ' 个标签</span></div>' + tagsHtml + '</div>' +
    '<div class="ov-sec"><div class="ov-sec-h"><h4>我的书架</h4><span class="st">按条件自动收书 · ' + shelves.length + ' 个</span></div>' + shelvesHtml + '</div>' +
    '<div class="ov-foot">统计口径：电子书按未隐藏的文件计数；格式大类 = 电子书 / PDF 文档 / 文档·文本 / 漫画；收藏、批注、在读等按当前账号状态计。所有数字与筛选条、侧栏完全同源，切换筛选后筛选条会显示当前视图的交叉数量。</div>';
}

async function openLibraryOverview() {
  modalCard('<h3>书库分类总览</h3><div class="v2-msg">正在统计书库…</div>', 'overview-card');
  const seq = ++overviewSeq;
  let meta, authors, series;
  try {
    const rs = await Promise.all([
      api('/api/meta'),
      api('/api/facets?type=author').catch(() => ({ items: [] })),
      api('/api/facets?type=series').catch(() => ({ items: [] })),
    ]);
    meta = rs[0] || {}; authors = rs[1] || { items: [] }; series = rs[2] || { items: [] };
  } catch (e) {
    if (seq !== overviewSeq || !$('#modal').classList.contains('on')) return;
    modalCard('<h3>书库分类总览</h3><div class="v2-msg" style="color:var(--red)">统计失败：' + esc(e.message) + '</div><div class="mrow"><button class="btn ghost" data-toolact="close">关闭</button></div>', 'overview-card');
    return;
  }
  if (seq !== overviewSeq || !$('#modal').classList.contains('on')) return;
  if (meta && meta.counts) { S.meta = meta; syncSide(); updateTop(); }
  modalCard(overviewHtml(meta, authors.items || [], series.items || []), 'overview-card');
}

function ovNavigate(d) {
  const kind = d.ov;
  if (!kind) return;
  if (kind === 'scroll') {
    const target = document.getElementById(d.target || '');
    if (target) { try { target.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch (e) { target.scrollIntoView(); } }
    return;
  }
  closeModal();
  resetBrowseState();
  if (kind === 'fmt') {
    S.view = 'shelf'; S.tag = null; S.author = ''; S.series = ''; S.shelfId = null; S.fmt = d.fmt || 'all';
  } else if (kind === 'status') {
    S.view = 'shelf'; S.tag = null; S.author = ''; S.series = ''; S.shelfId = null; S.status = d.status || 'all';
  } else if (kind === 'tag') {
    S.view = 'tag'; S.tag = d.tag || ''; S.author = ''; S.series = ''; S.shelfId = null;
  } else if (kind === 'author') {
    S.view = 'author'; S.author = d.name || ''; S.tag = null; S.series = ''; S.shelfId = null;
  } else if (kind === 'series') {
    S.view = 'series'; S.series = d.name || ''; S.tag = null; S.author = ''; S.shelfId = null;
  } else if (kind === 'shelf') {
    S.view = 'custom'; S.shelfId = +d.id || 0; S.tag = null; S.author = ''; S.series = '';
  } else if (kind === 'view') {
    const v = d.view || 'shelf';
    S.view = v === 'series' ? 'seriesidx' : v;
    if (!['shelf', 'reading', 'fav', 'notes', 'stats', 'authors', 'seriesidx', 'curate', 'archives'].includes(S.view)) S.view = 'shelf';
    S.tag = null; S.author = ''; S.series = ''; S.shelfId = null;
  }
  syncSide();
  renderView();
}

/* ---------- 压缩包 ---------- */
function arcList() { return S.books.filter(b => b.kind === 'archive' && !String(b.relpath || '').startsWith('_已解压/')); }
async function loadArchives(el, token) {
  if (window.Shelf3D) Shelf3D.destroy();
  el.innerHTML = '<div class="hint" style="margin:18px 2px">正在读取压缩包…</div>';
  try {
    const d = await api('/api/books?kind=archive&view=shelf&limit=500&offset=0&sort=added&slim=1');
    if (token !== renderToken) return;
    S.books = d.items || [];
    S.total = d.total || S.books.length;
    renderArchives(el);
  } catch (e) {
    if (token !== renderToken) return;
    el.innerHTML = '<div class="empty"><div class="empty-ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/></svg></div><b>读取压缩包失败</b>' + esc(e.message) + '</div>';
  }
}
function renderArchives(el) {
  const list = arcList();
  if (!list.length) {
    el.innerHTML = '<div class="empty"><div class="empty-ico"><svg viewBox="0 0 24 24"><path d="M21 8v13H3V8"/><path d="M1 3h22v5H1z"/><path d="M10 12h4"/></svg></div><b>没有未解压的压缩包</b>把 zip / rar / 7z / tar / gz / bz2 / xz 等压缩包拖进窗口，或点下面的按钮上传；上传完成后会自动出现在这里。<div class="mrow" style="justify-content:center;margin-top:14px"><button class="btn gold" data-act="arc-upload">上传压缩包</button></div></div>';
    return;
  }
  let html = '<div class="arc-toolbar"><div class="hint" style="margin:0">共 <b>' + list.length + '</b> 个未解压压缩包 · 「解压入库」会解到书库「_已解压」并把电子书加入书架；原压缩包保留，自动尝试文件名密码与密码字典。</div><button class="btn ghost" data-act="arc-upload">上传压缩包</button></div>';
  for (const b of list) {
    const st = S.arc[b.id] || {};
    const info = st.info;
    let meta = fmtSize(b.size);
    if (info) {
      meta += ' · ' + (info.count || 0) + ' 项';
      if (info.encrypted) meta += ' · <span class="warn">加密</span>';
      if (info.extracted) meta += ' · <span class="ok">已解压</span>';
      if (info.note) meta += ' · ' + esc(info.note);
    }
    let body = '';
    if (st.open) {
      let entries = '<div class="arc-entries">（无预览）</div>';
      if (info && info.tree && info.tree.length) {
        entries = '<div class="arc-entries">' + info.tree.slice(0, 200).map(t =>
          '<div style="padding-left:' + (t.depth * 16) + 'px">' + (t.depth ? '└ ' : '') + (t.nested ? '📦 ' : '') + esc(t.name) + (t.size ? ' <span style="opacity:.5">(' + fmtSize(t.size) + ')</span>' : '') + '</div>').join('') +
          (info.tree.length > 200 ? '\n… 还有 ' + (info.tree.length - 200) + ' 项' : '') + '</div>';
      } else if (info && info.entries && info.entries.length) {
        entries = '<div class="arc-entries">' + info.entries.slice(0, 120).map(e => esc(e.name)).join('\n') + (info.entries.length > 120 ? '\n… 还有 ' + (info.entries.length - 120) + ' 项' : '') + '</div>';
      }
      let log = '';
      if (st.job) log = '<div class="arc-log">' + esc(st.job.message || '') + (st.job.log && st.job.log.length ? '\n' + st.job.log.slice(-6).map(esc).join('\n') : '') + '</div>';
      body = '<div class="arc-body">' + entries + log + '</div>';
    }
    const busy = st.job && (st.job.state === 'running' || st.job.state === 'scanning' || st.job.state === 'queued');
    html += '<div class="arc" data-arc="' + b.id + '">' +
      '<div class="arc-head"><div class="arc-ic">' + esc(b.ext.toUpperCase()) + '</div>' +
      '<div class="arc-main"><div class="arc-name" title="' + esc(b.name) + '">' + esc(b.name) + '</div><div class="arc-meta">' + meta + '</div></div>' +
      '<button class="btn ghost" data-act="arc-toggle" data-id="' + b.id + '"' + (st.loading ? ' disabled' : '') + '>' + (st.loading ? '读取中…' : (st.open ? '收起' : '查看内容')) + '</button>' +
      '<button class="btn gold" data-act="arc-extract" data-id="' + b.id + '"' + (busy ? ' disabled' : '') + '>' + (busy ? '处理中…' : '解压入库') + '</button>' +
      '</div>' + body + '</div>';
  }
  el.innerHTML = html;
}
async function toggleArchive(id) {
  const st = S.arc[id] || (S.arc[id] = {});
  st.open = !st.open; renderArchives($('#view'));
  if (st.open && !st.info && !st.loading) {
    st.loading = true;
    try { st.info = await api('/api/archive/' + id); } catch (e) { st.info = { entries: [], count: 0, note: '读取失败' }; }
    st.loading = false; renderArchives($('#view'));
  }
  if (st.job) pollExtract(id);
}
async function extractArchive(id) {
  const st = S.arc[id] || (S.arc[id] = {});
  if (st.job && ['running', 'scanning', 'queued'].includes(st.job.state)) return;
  try { await post('/api/archive/' + id + '/extract', {}); st.job = { state: 'queued', message: '已提交解压任务…', log: [] }; renderArchives($('#view')); pollExtract(id); }
  catch (e) { toast('解压启动失败：' + e.message); }
}
const extractTimers = {};
function pollExtract(id) {
  if (extractTimers[id]) return;
  const tick = async () => {
    const st = S.arc[id] || (S.arc[id] = {});
    try {
      const j = await api('/api/archive/' + id + '/extract_status');
      if (j && j.state && j.state !== 'idle') {
        st.job = j;
        if (j.state === 'done' || j.state === 'error') {
          clearInterval(extractTimers[id]); delete extractTimers[id];
          st.info = null;
          await refreshData(true);
          if (j.state === 'done') toast(j.message || '解压完成'); else toast('解压失败，详见日志');
          return;
        }
        if (S.view === 'archives') renderArchives($('#view'));
      }
    } catch (e) {}
  };
  extractTimers[id] = setInterval(tick, 900); tick();
}

/* ---------- 整理中心 2.0 ---------- */
const fmtWc = n => n ? (n >= 100000000 ? (n / 100000000).toFixed(2) + ' 亿字' : (n >= 10000 ? (n / 10000).toFixed(1) + ' 万字' : n + ' 字')) : '';
const statusLabel = b => b.status === 'done' ? '已读' : (b.status === 'reading' ? ('在读 ' + Math.round(b.pct || 0) + '%') : '未读');
const OPLABEL = { dupe_merge: '重复合并', dupe_ignore: '忽略重复组', quarantine: '移入回收站', restore: '从回收站恢复', dupe_auto: '一键去重' };

async function renderCurate(el, token) {
  if (!S.curate) el.innerHTML = '<div class="empty">正在分析书库…</div>';
  let ov, stats, dupes, fts, rstat, baks, forensics;
  try {
    [ov, stats, dupes, fts, rstat, baks] = await Promise.all([
      api('/api/curate/overview'), api('/api/stats'), api('/api/dupes'), api('/api/fts/status'), api('/api/stats/reading'),
      api('/api/backups').catch(() => ({ full: [], db: [] }))]);
    forensics = ov.broken && ov.broken.length ? await api('/api/forensics') : { items: [], total: 0 };
  } catch (e) { if (token === renderToken) el.innerHTML = '<div class="empty">分析失败：' + esc(e.message) + '</div>'; return; }
  if (token !== renderToken) return;
  S.curate = { ov, stats, dupes, fts, rstat, baks, forensics };
  drawCurate();
}

function drawCurate() {
  const c = S.curate; if (!c) return;
  const view = $('#view');
  const tab = S.curateTab || 'overview';
  const isAdmin = S.auth && S.auth.user && S.auth.user.role === 'admin';
  const tabs = [
    ['overview', '概览与统计'],
    ['reconcile', '书库对账'],
    ['dupes', '疑似重复' + (c.dupes.groups.length ? ' ' + c.dupes.groups.length : '')],
    ['health', '书库体检'],
    ['trash', '回收站' + (c.ov.quarantine.length ? ' ' + c.ov.quarantine.length : '')],
    ['pipeline', '入库整理']
  ];
  if (isAdmin) tabs.push(['calibre', 'Calibre 导入']);
  tabs.push(['rules', '规则与密码'], ['logs', '整理记录']);
  let html = '<div class="ctabs">' + tabs.map(t => '<button class="' + (tab === t[0] ? 'on' : '') + '" data-ctab="' + t[0] + '">' + t[1] + '</button>').join('') + '</div>';
  if (tab === 'overview') html += curateOverviewHtml(c);
  else if (tab === 'reconcile') html += '<div id="reconcile-box"><div class="empty">正在生成对账报告…</div></div>';
  else if (tab === 'dupes') html += curateDupesHtml(c);
  else if (tab === 'health') html += curateHealthHtml(c);
  else if (tab === 'trash') html += curateTrashHtml(c);
  else if (tab === 'pipeline') html += curatePipelineHtml(c);
  else if (tab === 'calibre') html += curateCalibreHtml(c);
  else if (tab === 'rules') html += curateRulesHtml(c);
  else if (tab === 'logs') html += curateLogsHtml(c);
  view.innerHTML = html;
  view.scrollTop = 0;
  if (tab === 'reconcile') loadReconcileIntoView();
  if (tab === 'rules') loadCurateRules();
  if (tab === 'pipeline') { loadPipelineJobs(); if (S.pipelineJob) renderPipelineJob(); renderGatherResult(); loadGatherJobs(); renderAuthorOrgResult(); loadAuthorOrgJobs(); }
  if (tab === 'calibre') renderCalibre();
}

async function loadReconcileIntoView() {
  const box = $('#reconcile-box'); if (!box) return;
  let d;
  try { d = await api('/api/iteration/reconcile'); }
  catch (e) { box.innerHTML = '<div class="empty"><b>读取对账报告失败</b>' + esc(e.message) + '</div>'; return; }
  S.reconcile = d;
  const auto = d.auto_reconnected || [], ambiguous = d.ambiguous || [], missing = d.missing || [], cands = d.candidates || [], jobs = d.jobs || [];
  const candMap = {};
  cands.forEach(c => { candMap[c.missing_id] = c.candidates || []; });
  let html = '<div class="sec-h">书库对账报告 <small>扫描时按内容指纹自动找回同名/改名书，不自动删除任何记录；所有手动操作都可撤销</small></div>' +
    '<div class="stat-row"><div class="stat"><div class="v">' + auto.length + '</div><div class="k">上次自动重连</div></div>' +
    '<div class="stat"><div class="v">' + missing.length + '</div><div class="k">仍失踪的书</div></div>' +
    '<div class="stat"><div class="v">' + ambiguous.length + '</div><div class="k">需核对的歧义</div></div>' +
    '<div class="stat"><div class="v">' + cands.length + '</div><div class="k">疑似候选</div></div></div>' +
    '<div class="hint" style="margin:0 0 8px">最近一次扫描：' + (d.last_scan && d.last_scan.ts ? esc(fmtFullDate(d.last_scan.ts)) : '尚无记录') + '。失踪只是文件暂时不见了，书籍 ID、进度、书签、批注、标签都还保留；在别处找到后可以手动重连，原书不会被覆盖。</div>';
  if (auto.length) {
    html += '<div class="sec-h">已自动找回（' + auto.length + ' 本）</div><div class="v2-list">' + auto.slice(0, 30).map(x => '<div class="v2-item"><span class="nm">《' + esc(x.title || x.id) + '》 <span class="hint" style="margin:0">' + esc(x.from || '') + ' → ' + esc(x.to || '') + '</span></span></div>').join('') + '</div>';
  }
  if (ambiguous.length) {
    html += '<div class="sec-h">歧义自动重连（请核对）</div><div class="v2-list">' + ambiguous.slice(0, 20).map(x => '<div class="v2-item"><span class="nm">《' + esc(x.title || x.id) + '》 ' + esc(x.old || '') + ' → ' + esc(x.new || '') + '<div class="hint" style="margin:2px 0 0">' + esc(x.reason || '') + '：' + (x.candidates || []).map(c => esc(c.title || c.relpath)).join(' / ') + '</div></span></div>').join('') + '</div>';
  }
  html += '<div class="sec-h">失踪书处理（' + missing.length + ' 本）</div>';
  if (!missing.length) html += '<div class="hint" style="margin:0 0 10px">太好了，目前没有失踪书。</div>';
  else {
    html += '<div class="v2-list" id="rec-missing-list">' + missing.map(m => {
      const cs = candMap[m.id] || [];
      return '<div class="v2-item" style="align-items:flex-start;flex-wrap:wrap;gap:6px;display:flex" data-rec-row="' + esc(m.id) + '">' +
        '<div style="flex:1;min-width:220px"><div class="nm">《' + esc(m.title || m.id) + '》 <span class="hint" style="margin:0">' + esc(m.author || '') + ' · ' + esc(String(m.ext || '').toUpperCase()) + ' · ' + fmtSize(m.size) + '</span></div>' +
        '<div class="hint" style="margin:2px 0 0">原位置：' + esc(m.relpath || '') + '</div>' +
        (cs.length ? '<div class="hint" style="margin:2px 0 0;color:var(--gold2)">疑似候选：' + cs.map(c => '《' + esc(c.title || '') + '》[' + esc((c.reasons || []).join('、')) + ']').join('；') + '</div>' : '') +
        '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px"><input type="text" id="rec-path-' + esc(m.id) + '" placeholder="新位置完整路径，例如 D:\\备份\\' + esc(m.title || '书') + '.' + esc(m.ext || 'txt') + '" style="flex:1;min-width:200px;min-height:30px;padding:4px 8px;font-size:12px;border-radius:8px;border:1px solid var(--line2);background:var(--panel);color:var(--tx)">' +
        '<button class="btn ghost rec-relink" data-id="' + esc(m.id) + '">我在别处找到了…</button>' +
        '<button class="btn ghost rec-remove" data-id="' + esc(m.id) + '">移除记录</button></div></div></div>';
    }).join('') + '</div>';
  }
  if (jobs.length) {
    html += '<div class="sec-h">最近对账操作（可撤销）</div><div class="v2-list">' + jobs.map(j => '<div class="v2-item"><span class="nm">' + esc(j.summary || '') + ' <span class="hint" style="margin:0">' + esc(fmtFullDate(j.ts)) + '</span></span>' + ((j.undoable && !j.undone) ? '<button class="btn ghost rec-undo" data-job="' + esc(j.id) + '">撤销</button>' : '<span class="hint" style="margin:0">' + (j.undone ? '已撤销' : '') + '</span>') + '</div>').join('') + '</div>';
  }
  html += '<div class="hint" style="margin-top:10px">说明：手动重连会复制一份到书库 _上传（若文件已在书库里则直接登记），沿用原来的书籍 ID 与个人数据；「移除记录」只是把失踪记录收起，随时可撤销，不会删除磁盘上的任何文件。</div>';
  box.innerHTML = html;
  box.onclick = async (e) => {
    const rl = e.target.closest('.rec-relink');
    if (rl) {
      const bid = rl.dataset.id; const inp = $('#rec-path-' + bid); const p = inp ? String(inp.value || '').trim() : '';
      if (!p) { toast('请先在输入框里填写找到的文件的完整路径'); if (inp) inp.focus(); return; }
      rl.disabled = true;
      try {
        const r = await post('/api/iteration/reconcile/relink', { book_id: bid, path: p });
        if (r && r.error) { toast(r.error); return; }
        toast(r.message || '已找回并保留原书籍数据');
        await refreshData(true); loadReconcileIntoView();
      } catch (err) { toast('重连失败：' + err.message); rl.disabled = false; }
      return;
    }
    const rm = e.target.closest('.rec-remove');
    if (rm) {
      if (!confirm('把这本失踪书从失踪列表移除？\n只是收起记录，不会删除磁盘文件；可在下方最近操作里撤销。')) return;
      try {
        const r = await post('/api/iteration/reconcile/remove', { book_id: rm.dataset.id });
        if (r && r.error) { toast(r.error); return; }
        toast('已移除失踪记录（可撤销）'); loadReconcileIntoView();
      } catch (err) { toast('移除失败：' + err.message); }
      return;
    }
    const un = e.target.closest('.rec-undo');
    if (un) {
      try {
        const r = await post('/api/iteration/reconcile/undo', { job_id: un.dataset.job });
        if (r && r.error) { toast(r.error); return; }
        toast('已撤销'); await refreshData(true); loadReconcileIntoView();
      } catch (err) { toast('撤销失败：' + err.message); }
    }
  };
}

function curateStatRow(stats) {
  return '<div class="stat-row">' +
    '<div class="stat"><div class="v">' + stats.book + '</div><div class="k">电子书</div></div>' +
    '<div class="stat"><div class="v">' + stats.archive + '</div><div class="k">压缩包</div></div>' +
    '<div class="stat"><div class="v">' + fmtSize(stats.size) + '</div><div class="k">总占用</div></div>' +
    '<div class="stat"><div class="v">' + (stats.done || 0) + ' / ' + (stats.reading || 0) + '</div><div class="k">已读 / 在读</div></div>' +
    '<div class="stat"><div class="v">' + (stats.quarantine || 0) + '</div><div class="k">回收站</div></div>' +
    '</div>';
}

function curateOverviewHtml(c) {
  const { stats, rstat, fts } = c;
  const extTxt = Object.entries(stats.ext || {}).sort((a, b) => b[1] - a[1]).map(([k, v]) => k.toUpperCase() + ' ' + v).join(' · ');
  const h = c.ov.health || {};
  let html = curateStatRow(stats);
  // 快速入口
  html += '<div class="mrow"><button class="btn ghost" data-ctab="reconcile">书库对账与重连 →</button>' +
    '<button class="btn ghost" data-ctab="dupes">疑似重复 ' + c.dupes.groups.length + ' 组 →</button>' +
    '<button class="btn ghost" data-ctab="health">书库体检' + ((h.broken || 0) + (h.missing || 0) + (h.tiny || 0) ? ' ⚠' : '') + ' →</button>' +
    '<button class="btn ghost" data-ctab="trash">回收站 ' + (h.quarantine || 0) + ' →</button>' +
    '<button class="btn ghost" data-ctab="logs">整理记录 →</button></div>';
  // 阅读统计
  const goalPct = rstat.today_pct || 0;
  html += '<div class="sec-h">阅读统计与每日目标 <small>今日 ' + fmtDur(rstat.today_seconds) + ' / 目标 ' + rstat.goal_min + ' 分钟 · 累计 ' + fmtDur(rstat.total_seconds) + ' · 已读完 ' + rstat.finished + ' 本</small></div>';
  html += '<div style="height:8px;background:var(--panel2);border-radius:5px;overflow:hidden;margin-bottom:8px"><i style="display:block;height:100%;width:' + goalPct + '%;background:linear-gradient(90deg,var(--gold),var(--gold2))"></i></div>';
  const maxD = Math.max(60, ...(rstat.days || []).map(x => x.seconds || 0));
  html += '<div style="display:flex;gap:5px;align-items:flex-end;height:56px;margin-bottom:8px">' + (rstat.days || []).map(d => {
    const bh = Math.max(3, Math.round((d.seconds || 0) / maxD * 48));
    return '<div style="flex:1;text-align:center;font-size:10px;color:var(--tx3)"><div title="' + d.seconds + ' 秒" style="height:' + bh + 'px;background:var(--gold-dim);border-top:2px solid var(--gold);border-radius:2px"></div>' + esc(d.date) + '</div>';
  }).join('') + '</div>';
  html += '<div class="mrow"><button class="btn ghost" data-act="goal-set">设置每日目标（当前 ' + rstat.goal_min + ' 分钟）</button></div>';
  // 书单导出
  html += '<div class="sec-h">书单导出 <small>' + esc(extTxt) + '</small></div>' +
    '<div class="mrow"><button class="btn" data-act="export-md2">导出 Markdown 书单</button><button class="btn" data-act="export-csv2">导出 CSV 表格</button><button class="btn ghost" data-act="goto-archives">查看未解压压缩包（' + (S.meta.counts.arch || 0) + '）</button></div>';
  // 全文索引
  const ftsRunning = fts.running;
  html += '<div class="sec-h">全文搜索索引 <small>' + (ftsRunning ? ('正在索引：' + (fts.done || 0) + ' / ' + (fts.total || 0) + ' · ' + esc(fts.current || '')) : ('已索引 ' + (fts.indexed_books || 0) + ' / ' + (fts.total_books || 0) + ' 本 · 待索引 ' + (fts.pending_books || 0) + ' 本' + (fts.error ? ' · ' + esc(fts.error) : ''))) + '</small></div>' +
    '<div class="mrow"><button class="btn" data-act="fts-start"' + (ftsRunning ? ' disabled' : '') + '>继续索引</button><button class="btn ghost" data-act="fts-force"' + (ftsRunning ? ' disabled' : '') + '>全部重建</button><button class="btn ghost" data-act="fts-clear">清空索引</button><span class="hint" style="margin:0">当前配置：' + (S.config.fulltext ? '扫描后自动索引' : '已关闭自动索引') + '</span></div>';
  // 批量
  html += '<div class="sec-h">批量整理与小说文件处理 <small>批量替换 · 重命名规范化 · 合并 EPUB · TXT 转 EPUB</small></div>' +
    '<div class="mrow"><button class="btn" data-act="batch-goto">去书架勾选书籍批量处理</button><span class="hint" style="margin:0">单本处理在书籍详情里：章节体检 / TXT 分章规则 / 排版诊所 / 净化正文 / 转 EPUB / 检查修复 EPUB / 合并拆分</span></div>';
  // 选书随身包
  html += '<div class="sec-h">选书随身包 <small>把选中的书连同进度/书签/批注/读后记装进 zip，换电脑也能接着读</small></div>' +
    '<div class="mrow"><button class="btn" data-act="portable-export">导出随身包…</button><button class="btn ghost" data-act="portable-import">导入随身包…</button><button class="btn ghost" data-act="portable-jobs">导入记录 / 撤销</button>' + helpAnchor('随身包') + '</div>' +
    '<div class="hint" style="margin:0 0 8px">安全导入：只接受星流书阁随身包格式，校验 zip-slip / 解压炸弹 / 超大条目；同内容指纹合并进度（取较新）与标签、批注去重、书签去重；新书新 ID；导入后可撤销。</div>';
  // 提示
  html += '<div class="sec-h">使用提示</div><div class="hint">' +
    '· <b>重复处理</b>：在「疑似重复」页里每个分组都可以勾选保留哪本；保留时会自动把被清理那本的标签、阅读进度、批注、书签合并到保留的书上，被清理的文件进回收站可恢复。<br>' +
    '· <b>书库体检</b>：查看缺失文件、残缺 EPUB、过小文件、无作者/无封面、未建索引的数量，并可从那里直达处理。<br>' +
    '· <b>规则与密码</b>：导入 JSON 规则包可批量复用 TXT 分章规则与解压密码；解压密码字典一行一个。<br>' +
    '· <b>备份</b>：设置 → 立即创建完整备份（数据库 + 封面 + 配置 + 密码字典），可下载到 U 盘或另一台电脑恢复。' +
    '</div>';
  return html;
}

function curateDupesHtml(c) {
  const all = c.dupes.groups || [];
  const filt = S.dupeFilter || 'all';
  const cnt = { all: all.length };
  for (const k of ['content', 'exact', 'core', 'similar']) cnt[k] = all.filter(g => g.kind === k).length;
  const fl = [['all', '全部 ' + cnt.all], ['content', '内容完全相同 ' + cnt.content], ['exact', '同名/去符号 ' + cnt.exact], ['core', '核心书名 ' + cnt.core], ['similar', '书名相似 ' + cnt.similar]];
  let html = '<div class="sec-h">疑似重复书籍处理 <small>按内容指纹 / 书名 / 核心书名 / 书名相似度自动分组；保留哪本由你选，清理 = 移入回收站可恢复</small></div>';
  html += '<div class="search-controls"><div class="chips">' +
    fl.map(f => '<button class="chip' + (filt === f[0] ? ' on' : '') + '" data-dfilter="' + f[0] + '">' + f[1] + '</button>').join('') +
    '</div>' + (cnt.content > 0 ? '<button class="btn gold" data-act="dupe-auto-content">一键处理内容完全相同的 ' + cnt.content + ' 组</button>' : '') + '</div>';
  html += '<div class="hint" style="margin:0 0 12px">判定方式：<b>内容完全相同</b> = 文件内容指纹一致；<b>同名/去符号</b> = 去掉括号、标点、常见标注后书名一致；<b>核心书名</b> = 再去掉「上册 / 全文 / 精校 / 番外」等修饰后一致；<b>书名相似</b> = 书名 84%~90% 相似（可能不是同一本，请点「详情」核对）。合并时标签、进度、批注、书签都会保留到选中的那本上。</div>';
  const list = all.filter(g => filt === 'all' || g.kind === filt);
  if (!all.length) html += '<div class="hint">没有发现疑似重复的书。</div>';
  else if (!list.length) html += '<div class="hint">这一类下没有分组。</div>';
  for (const g of list) {
    const sug = g.items.find(x => x.id === g.suggest_keep) || g.items[0];
    html += '<div class="dupe-card" data-dupe-sig="' + g.sig + '">';
    html += '<div class="dupe-head"><span class="dl">' + esc(short(g.label, 60)) + '</span>' +
      '<span class="dbadge k-' + esc(g.kind) + '">' + esc(g.kind_label) + '</span>' +
      '<span class="dbadge">' + g.count + ' 本</span>' +
      (g.cross_format ? '<span class="dbadge">跨格式</span>' : '') +
      (g.cross_format_hint ? '<span class="dbadge cross-hint">疑似同一本（跨格式）</span>' : '') +
      (g.same_content ? '<span class="dbadge">内容完全相同</span>' : '') +
      (g.same_size && !g.same_content ? '<span class="dbadge">大小相同</span>' : '') + '</div>';
    if (g.cross_format_hint) html += '<div class="cmp-mini-hint">不同格式（如 EPUB 与 TXT）的文件指纹不同，不能判为「内容完全相同」；这里只提示「疑似同一本」，请用「逐本对比」核对目录和首章后再决定保留哪本。</div>';
    html += '<div class="dupe-suggest">建议保留：<b>《' + esc(sug.title || sug.name) + '》</b>（' + esc(sug.ext.toUpperCase()) + ' · ' + fmtSize(sug.size) + '）—— ' + esc(g.suggest_reason) + '</div>';
    for (const it of g.items) {
      const rid = 'dp-' + g.sig + '-' + it.id;
      const checked = it.id === g.suggest_keep ? ' checked' : '';
      const tags = (it.tags || []).length ? '<span>标签：' + esc(it.tags.join('、')) + '</span>' : '';
      html += '<div class="dupe-item' + (it.id === g.suggest_keep ? ' keep' : '') + '">' +
        '<input type="radio" id="' + rid + '" name="dp-' + g.sig + '" value="' + it.id + '"' + checked + '>' +
        '<label class="dmain" for="' + rid + '"><div class="dn">' + esc(it.name) + (it.id === g.suggest_keep ? '<span class="keepflag">建议保留</span>' : '') + '</div>' +
        '<div class="dm"><span>' + esc(it.ext.toUpperCase()) + '</span><span>' + fmtSize(it.size) + '</span>' +
        (it.chapters ? '<span>' + it.chapters + ' 章</span>' : '') + (it.wc ? '<span>' + fmtWc(it.wc) + '</span>' : '') +
        '<span>' + esc(statusLabel(it)) + '</span>' + (it.has_cover ? '<span>有封面</span>' : '') + tags +
        '<span>修改于 ' + fmtFullDate(it.mtime) + '</span></div></label>' +
        '<button type="button" class="btn ghost" data-act="detail" data-id="' + it.id + '" style="padding:3px 8px;font-size:11px;flex:none">详情</button></div>';
    }
    html += '<div class="dupe-actions"><button class="btn gold" data-act="dupe-apply" data-sig="' + g.sig + '">按勾选保留，其余移入回收站</button>' +
      '<button class="btn ghost" data-act="dupe-compare" data-sig="' + g.sig + '">逐本对比</button>' +
      '<button class="btn ghost" data-act="dupe-ignore" data-sig="' + g.sig + '">不是重复，忽略本组</button>' +
      '<span class="hint" style="margin:0">移入回收站后可在「回收站」一键恢复</span></div></div>';
  }
  if (c.dupes.ignored && c.dupes.ignored.length) {
    html += '<div class="sec-h" style="margin-top:26px">已忽略的组 <small>' + c.dupes.ignored.length + ' 组 · 不再作为重复项提示</small></div><div class="mini-list">' +
      c.dupes.ignored.map(g => '<div class="mini-row"><span class="nm" title="' + esc(g.titles || '') + '">' + esc(short(g.titles || '(无书名)', 60)) + '</span><span class="mt">' + fmtDate(g.created) + '</span><button class="btn ghost" data-act="dupe-unignore" data-sig="' + esc(g.sig) + '">恢复提示</button></div>').join('') + '</div>';
  }
  return html;
}

async function openDupeCompare(sig) {
  const g = ((S.curate && S.curate.dupes && S.curate.dupes.groups) || []).find(x => x.sig === sig);
  if (!g) return;
  modalCard('<h3>逐本对比</h3><div class="v2-msg">正在读取各本的目录与首章摘要，请稍候…</div>');
  let d;
  try { d = await api('/api/dupes/compare?ids=' + encodeURIComponent(g.items.map(x => x.id).join(','))); }
  catch (e) {
    modalCard('<h3>逐本对比</h3><div class="v2-msg" style="color:var(--red)">读取失败：' + esc(e.message) + '</div><div class="mrow"><button class="btn ghost" data-toolact="close">关闭</button></div>');
    return;
  }
  if (d.error) {
    modalCard('<h3>逐本对比</h3><div class="v2-msg" style="color:var(--red)">' + esc(d.error) + '</div><div class="mrow"><button class="btn ghost" data-toolact="close">关闭</button></div>');
    return;
  }
  let html = '<h3>逐本对比 · ' + esc(short(g.label, 40)) + '</h3>';
  if (d.hint) html += '<div class="cmp-hint' + ((d.cross_format && !d.same_content) ? ' warn' : '') + '">' + esc(d.hint) + '</div>';
  html += '<div class="cmp-grid">' + (d.items || []).map(it => {
    const toc = (it.toc || []).slice(0, 48);
    return '<div class="cmp-col' + (it.id === g.suggest_keep ? ' keep' : '') + '">' +
      '<div class="cmp-title">' + esc(it.title || it.name) + ' <span class="dbadge">' + esc((it.ext || '').toUpperCase()) + '</span>' + (it.id === g.suggest_keep ? '<span class="keepflag">建议保留</span>' : '') + '</div>' +
      '<div class="cmp-meta">' + fmtSize(it.size) + ' · ' + (it.chapters || 0) + ' 章 · ' + (it.wc ? fmtWc(it.wc) : '字数未知') + ' · ' + esc(statusLabel(it)) + '</div>' +
      '<div class="cmp-sec"><b>首章摘要</b><div class="cmp-sum">' + esc(it.summary || '（无摘要）') + '</div></div>' +
      '<div class="cmp-sec"><b>目录（' + (it.toc_total || 0) + ' 章' + (it.toc_total > toc.length ? '，显示前 ' + toc.length + ' 章' : '') + '）</b>' +
      (toc.length ? '<ol class="cmp-toc">' + toc.map(t => '<li>' + esc(t) + '</li>').join('') + '</ol>' : '<div class="hint">（无目录）</div>') + '</div>' +
      (it.note ? '<div class="hint" style="color:var(--red)">' + esc(it.note) + '</div>' : '') +
      '<div class="hint">文件：' + esc(it.name) + '</div></div>';
  }).join('') + '</div>';
  html += '<div class="mrow" style="margin-top:12px"><button class="btn ghost" data-toolact="close">关闭</button></div>';
  modalCard(html);
}

function openDupeAutoPreview() {
  const gs = ((S.curate && S.curate.dupes && S.curate.dupes.groups) || []).filter(g => g.kind === 'content');
  if (!gs.length) return;
  let totalRemove = 0;
  const list = gs.map((g, i) => {
    const keep = g.items.find(x => x.id === g.suggest_keep) || g.items[0];
    const rem = g.items.filter(x => x.id !== keep.id);
    totalRemove += rem.length;
    return '<div class="v2-item"><span class="nm">' + (i + 1) + '. 保留《' + esc(keep.title || keep.name) + '》（' + esc(keep.ext.toUpperCase()) + ' · ' + fmtSize(keep.size) + '）' +
      '<br><span class="hint">移入回收站：' + rem.map(x => esc(x.name) + '（' + esc(x.ext.toUpperCase()) + ' ' + fmtSize(x.size) + '）').join('、') + '</span></span></div>';
  }).join('');
  modalCard('<h3>二次确认：一键处理内容完全相同</h3>' +
    '<div class="v2-msg">共 ' + gs.length + ' 组，将保留每组的建议本，把其余 <b>' + totalRemove + '</b> 本移入书库回收站（不会直接删除，可恢复）。请先逐项核对以下清单：</div>' +
    '<div class="v2-list">' + list + '</div>' +
    '<label class="chk" style="display:flex;gap:8px;align-items:flex-start;margin:10px 0"><input type="checkbox" id="dupe-auto-ack"> <span>我已核对以上清单，确认把列出的文件移入回收站（合并标签/进度/批注/书签；之后可在「回收站」恢复）</span></label>' +
    '<div class="mrow"><button class="btn gold" data-toolact="dupe-auto-confirm">确认处理</button><button class="btn ghost" data-toolact="close">取消</button></div>');
}

function curateHealthHtml(c) {
  const ov = c.ov, h = ov.health || {};
  const broken = ov.broken || [];
  const cards = [
    [h.books || 0, '电子书总数', ''],
    [h.missing || 0, '文件缺失（软删除）', h.missing ? 'warn' : 'ok'],
    [broken.length, '残缺 / 损坏', broken.length ? 'warn' : 'ok'],
    [h.no_cover || 0, 'EPUB 无封面', h.no_cover ? 'warn' : 'ok'],
    [h.tiny || 0, '过小文件 < 2KB', h.tiny ? 'warn' : 'ok'],
    [h.no_author || 0, '缺作者信息', h.no_author ? 'warn' : 'ok'],
    [c.dupes.groups.length, '疑似重复组', c.dupes.groups.length ? 'warn' : 'ok'],
    [h.indexed_fts || 0, '已建全文索引', ''],
    [h.quarantine || 0, '回收站文件', ''],
    [h.archives || 0, '未解压压缩包', '']
  ];
  let html = '<div class="sec-h">书库体检 <small>数字标红的项目建议点下面的入口去处理；原本就正常的书不受影响</small></div><div class="health-grid">' +
    cards.map(x => '<div class="health-card ' + x[2] + '"><div class="hv">' + x[0] + '</div><div class="hk">' + x[1] + '</div></div>').join('') + '</div>';
  html += '<div class="mrow"><button class="btn ghost" data-ctab="dupes">去处理疑似重复</button><button class="btn ghost" data-ctab="trash">打开回收站</button><button class="btn ghost" data-ctab="overview">全文索引与备份</button></div>';

  // 残缺 EPUB
  html += '<div class="sec-h">残缺 EPUB 取证 <small>' + broken.length + ' 个 · 未下载完整，多数无法修复，建议重新下载</small></div>';
  if (!broken.length) html += '<div class="hint">没有残缺的 EPUB。</div>';
  else {
    html += '<div class="mrow"><button class="btn ghost" data-act="forensics-export" data-fmt="md">导出取证报告 Markdown</button><button class="btn ghost" data-act="forensics-export" data-fmt="csv">导出 CSV</button></div>';
    html += '<div class="mini-list">' + (c.forensics.items || []).map(f => '<div class="mini-row"><span class="nm" style="color:var(--red)" title="' + esc(f.name) + '">' + esc(short(f.name, 46)) + '</span><span class="mt" style="flex:2;text-align:left">' + esc(f.verdict || '') + '（可恢复条目 ' + ((f.entries || []).length) + '）</span><button class="btn ghost" data-act="detail" data-id="' + f.id + '">详情</button></div>').join('') + '</div>';
    html += '<div class="hint">「残缺」= 文件缺少 ZIP 结束标记（没下完）。极少数还能抢救的可以到详情里试「检查 / 修复」。</div>';
  }
  // 缺失文件
  if ((ov.missing || []).length) {
    html += '<div class="sec-h">文件不在了的书 <small>' + h.missing + ' 本 · 只是从书架隐藏，记录没删</small></div><div class="hint" style="margin:0 0 8px">可能是移走了文件夹/拔了移动硬盘。把文件放回书库目录后点左下角「重新整理书库」，会自动认回来（靠内容指纹保留进度、标签、批注）。</div><div class="mini-list">' +
      ov.missing.slice(0, 60).map(b => '<div class="mini-row"><span class="nm" title="' + esc(b.relpath) + '">' + esc(short(b.title || b.name, 46)) + '</span><span class="mt" title="' + esc(b.relpath) + '">' + esc(short(b.relpath, 44)) + '</span></div>').join('') + '</div>';
  }
  // 过小文件
  if ((ov.tiny_books || []).length) {
    html += '<div class="sec-h">过小文件 &lt; 2KB <small>' + h.tiny + ' 个 · 可能是空文件或占位文件</small></div><div class="mini-list">' +
      ov.tiny_books.slice(0, 40).map(b => '<div class="mini-row"><span class="nm" title="' + esc(b.relpath) + '">' + esc(short(b.title || b.name, 46)) + '</span><span class="mt">' + fmtSize(b.size) + '</span><button class="btn ghost" data-act="detail" data-id="' + b.id + '">详情</button></div>').join('') + '</div>';
  }
  // 缺作者
  if ((ov.no_author_sample || []).length) {
    html += '<div class="sec-h">缺作者信息 <small>' + h.no_author + ' 本 · 编辑后能按作者浏览</small></div><div class="mini-list">' +
      ov.no_author_sample.slice(0, 25).map(b => '<div class="mini-row"><span class="nm">' + esc(short(b.title || b.name, 52)) + '</span><span class="mt">' + esc(String(b.ext).toUpperCase()) + '</span><button class="btn ghost" data-act="detail" data-id="' + b.id + '">去编辑</button></div>').join('') + '</div>';
  }
  // 无封面
  if ((ov.no_cover_sample || []).length) {
    html += '<div class="sec-h">EPUB 无封面 <small>' + h.no_cover + ' 本 · 打开详情 → 编辑 EPUB 可上传封面</small></div><div class="mini-list">' +
      ov.no_cover_sample.slice(0, 15).map(b => '<div class="mini-row"><span class="nm">' + esc(short(b.title || b.name, 52)) + '</span><button class="btn ghost" data-act="detail" data-id="' + b.id + '">详情</button></div>').join('') + '</div>';
  }
  // 其他文件
  if ((ov.others || []).length || (ov.apks || []).length) {
    html += '<div class="sec-h">无法直接阅读 / 其他文件 <small>' + (ov.others.length + ov.apks.length) + ' 个</small></div><div class="mini-list">' +
      ov.others.map(b => '<div class="mini-row"><span class="nm">' + esc(b.name) + '</span><span class="mt">' + fmtSize(b.size) + '</span><button class="btn ghost" data-act="reveal" data-id="' + b.id + '">所在位置</button></div>').join('') +
      ov.apks.map(b => '<div class="mini-row"><span class="nm">' + esc(b.name) + '</span><span class="mt">APK · ' + fmtSize(b.size) + '</span><button class="btn ghost" data-act="reveal" data-id="' + b.id + '">所在位置</button></div>').join('') + '</div>';
  }
  return html;
}

function curateTrashHtml(c) {
  const qn = c.ov.quarantine || [];
  const totalSize = qn.reduce((n, q) => n + (q.size || 0), 0);
  let html = '<div class="sec-h">书库回收站 <small>' + qn.length + ' 项 · ' + fmtSize(totalSize) + ' · 文件都在书库 _书阁回收站 里，可随时恢复；默认不会自动清空</small></div>';
  if (!qn.length) return html + '<div class="hint">回收站是空的。去重合并 / 手动清理的文件会先放到这里，不会直接删掉，也不会进入系统回收站。</div>';
  html += '<div class="mrow"><button class="btn ghost" data-act="q-restore-all">全部恢复</button>' +
    '<button class="btn danger" data-act="q-purge-open" data-cid="' + (c.ctabPurge || '') + '">彻底清理回收站（不可恢复，需二次确认）</button>' +
    '<span class="hint" style="margin:0">「查看所在位置」只在星流书阁运行的本机可用；恢复后会自动重新整理书库</span></div>';
  html += '<div class="mini-list">' + qn.map(q => '<div class="mini-row"><span class="nm" title="' + esc(q.orig_relpath) + '">' + esc(short(q.title || q.orig_relpath, 44)) + (q.exists === false ? ' <span style="color:var(--red)">[磁盘文件已不存在]</span>' : '') + '</span><span class="mt">' + (q.size ? fmtSize(q.size) + ' · ' : '') + esc(short(q.reason || '', 22)) + ' · ' + fmtDate(q.ts) + '</span>' +
    '<button class="btn ghost" data-act="q-reveal" data-id="' + q.id + '">查看所在位置</button>' +
    '<button class="btn ghost" data-act="q-restore" data-id="' + q.id + '">恢复</button></div>').join('') + '</div>';
  return html;
}

function openPurgePreview() {
  const qn = (S.curate && S.curate.ov && S.curate.ov.quarantine) || [];
  if (!qn.length) { toast('回收站是空的'); return; }
  const totalSize = qn.reduce((n, q) => n + (q.size || 0), 0);
  const list = qn.slice(0, 60).map(q => '<div class="v2-item"><span class="nm">' + esc(short(q.title || q.orig_relpath, 52)) + '</span><span class="mt">' + (q.size ? fmtSize(q.size) + ' · ' : '') + esc(short(q.reason || '', 18)) + '</span></div>').join('') +
    (qn.length > 60 ? '<div class="hint">…另有 ' + (qn.length - 60) + ' 项未逐条列出</div>' : '');
  modalCard('<h3>彻底清理回收站（二次确认）</h3>' +
    '<div class="v2-msg" style="color:var(--red)"><b>警告：此操作会永久删除书库里 _书阁回收站 下的文件，并移除这些书的隐藏记录、进度、标签、批注和书签，无法恢复！</b></div>' +
    '<div class="v2-msg">将清理 <b>' + qn.length + '</b> 项，共约 <b>' + fmtSize(totalSize) + '</b>：</div>' +
    '<div class="v2-list">' + list + '</div>' +
    '<label class="chk" style="display:flex;gap:8px;align-items:flex-start;margin:10px 0"><input type="checkbox" id="q-purge-ack"> <span>我已了解彻底清理后不可恢复，确认永久删除以上回收站文件</span></label>' +
    '<div class="mrow"><button class="btn danger" data-toolact="q-purge-confirm">确认彻底清理</button><button class="btn ghost" data-toolact="close">取消</button></div>');
}

function curateRulesHtml(c) {
  return '<div class="sec-h">规则包与解压密码字典 <small>自定义 TXT 分章规则 / 解压密码 / 导出模板，纯 JSON 文件交换（无中心服务器、无账号）</small></div>' +
    '<div class="mrow"><button class="btn" data-act="dict-edit">编辑解压密码字典</button><button class="btn ghost" data-act="rule-import">导入规则包 JSON</button><button class="btn ghost" data-act="rule-export-all">导出全部规则包与模板</button></div>' +
    '<div id="curate-rules" class="hint">正在加载…</div>' +
    '<div class="sec-h" style="margin-top:22px">批注导出模板 <small>自定义 Markdown / HTML 书摘卡的页眉、字段与颜色名</small></div>' +
    '<div class="mrow"><button class="btn" data-act="tpl-new">新建模板</button><span class="hint" style="margin:0">模板随「导出全部规则包与模板」一起导出 JSON，发给别人导入即可复用</span></div>' +
    '<div id="curate-tpls" class="hint">正在加载…</div>' +
    '<div class="sec-h" style="margin-top:22px">自动标签规则 <small>按作者 / 格式自动给书打标签（只增不删，不会摘掉手动标签）</small></div>' +
    '<div class="mrow"><button class="btn" data-act="autotag-new">新增规则</button><button class="btn ghost" data-act="autotag-apply">应用规则到全部书籍</button></div>' +
    '<div id="curate-autotags" class="hint">正在加载…</div>' +
    '<div class="sec-h" style="margin-top:22px">规则包格式</div><div class="hint">一个 JSON 对象：<code>{"name":"我的规则","passwords":["abc"],"txt_rules":[{"name":"章节","regex":"^第.+章.*$"}],"export_templates":[{"id":"mycard","name":"我的书摘卡","header_md":"# {{book_title}}","fields":["book","chapter","quote","note"],"colors":{"yellow":"黄"}}]}</code>。导入后，TXT 整理里可以选用其中的分章规则，解压时会多尝试里面的密码，导出模板会自动出现。</div>';
}

function curatePipelineHtml(c) {
  const j = S.pipelineJob;
  return '<div class="sec-h">多文件夹归拢 <small>选多个文件夹 → 扫描电子书 → 预览确认后移动到书库根目录；原文件夹里的其他文件不动，不覆盖同名文件，可撤销</small></div>' +
    '<div class="pipeline-box">' +
      '<label style="font-size:12px;color:var(--tx2)">来源文件夹（每行一个路径，可点「添加文件夹…」逐个加入，也可以直接粘贴多个路径）</label>' +
      '<textarea id="gather-dirs" rows="3" placeholder="例如：\nD:\\下载\\小说\nD:\\待整理\\合集" style="width:100%;margin-top:6px;min-height:76px;resize:vertical;border:1px solid var(--line2);border-radius:8px;background:var(--panel2);color:var(--tx);padding:8px 10px;font-size:13px;line-height:1.5">' + esc(S.gatherDirs || '') + '</textarea>' +
      '<div class="pipeline-opts" style="margin-top:8px">' +
        '<label><input type="checkbox" id="gather-archives"> 包含压缩包（zip / rar / 7z 等）</label>' +
        '<label><input type="checkbox" id="gather-folder-title" checked> 缺书名时用所在文件夹名补全（如：书名 - 第一集）</label>' +
        '<span class="hint" style="margin:0">默认只移动电子书；目标：当前书库根目录；同名不同内容自动加 (2)，相同内容跳过；文件本身已有书名不会重复加前缀。</span>' +
      '</div>' +
      '<div class="mrow"><button class="btn ghost" data-act="gather-browse">添加文件夹…</button><button class="btn ghost" data-act="gather-clear">清空</button><button class="btn gold" data-act="gather-preview">先预览（不改任何文件）</button></div>' +
    '</div>' +
    '<div id="gather-result"></div>' +
    '<div class="sec-h" style="margin-top:18px">最近归拢任务</div><div id="gather-jobs" class="hint">正在加载…</div>' +
    '<div class="sec-h" style="margin-top:24px">作者水密舱 <small>按作者归档到 书库\作者\&lt;作者名&gt;\，保留阅读进度/书签/标签与书籍 ID；只移动电子书，不覆盖同名，可撤销</small></div>' +
    '<div class="pipeline-box">' +
      '<div class="hint" style="margin:0 0 8px">把书库里散落的电子书按作者分到独立子文件夹；未知作者归入「未知作者」。只整理 kind=book 的电子书，不碰压缩包、回收站和内部临时目录；文件夹只是整理/备份边界，不拆书库数据库。</div>' +
      '<label class="hint" style="display:flex;align-items:center;gap:6px;margin:0 0 8px"><input type="checkbox" id="author-org-bucket"> 按作者首字分桶（作者/首字/作者名，例如 作者/刘/刘慈欣；英文按 A–Z，数字归 0-9）</label>' +
      '<div class="mrow"><button class="btn gold" data-act="author-org-preview">预览按作者归档</button><span class="hint" style="margin:0">先预览，确认后再移动；应用后可撤销</span>' + helpAnchor('作者舱') + '</div>' +
    '</div>' +
    '<div id="author-org-result"></div>' +
    '<div class="sec-h" style="margin-top:16px">最近作者归档任务</div><div id="author-org-jobs" class="hint">正在加载…</div>' +
    '<div class="sec-h" style="margin-top:24px">入库整理流水线 <small>选一个文件夹 → 自动解压 → TXT 净化 → 转 EPUB → 规范重命名 → 查重生成报告；全程只读原文件夹，预览满意再应用</small></div>' +
    '<div class="pipeline-box">' +
      '<label style="font-size:12px;color:var(--tx2)">来源文件夹（可以是杂乱的下载目录）</label>' +
      '<div class="mrow" style="margin-top:5px"><input type="text" id="pipe-dir" placeholder="例如 D:\\待整理小说（只读取，不会改动原文件夹）" value="' + esc(j && j.source_dir || '') + '" style="flex:1;min-width:240px"><button class="btn ghost" data-act="pipe-browse">浏览…</button></div>' +
      '<div class="pipeline-opts">' +
        '<label><input type="checkbox" id="pipe-extract" checked> 解压压缩包</label>' +
        '<label><input type="checkbox" id="pipe-clean" checked> 净化 TXT</label>' +
        '<label><input type="checkbox" id="pipe-txt2epub" checked> TXT / MOBI / AZW3 转 EPUB</label>' +
        '<label><input type="checkbox" id="pipe-rename" checked> 规范重命名</label>' +
        '<label><input type="checkbox" id="pipe-dup" checked> 查重并生成报告</label>' +
      '</div>' +
      '<div class="mrow"><label style="font-size:12px;color:var(--tx2)">重命名模板</label><input type="text" id="pipe-tpl" value="{title} - {author}" style="width:260px"><span class="hint" style="margin:0">变量：{title} {author} {series} {ext}；来源文件夹不能是当前书库本身</span></div>' +
      '<div class="mrow"><button class="btn gold" data-act="pipe-preview">先预览（不改任何文件）</button><span class="hint" style="margin:0">预览会在 data/pipeline 临时目录生成处理结果并查重；此时原文件夹和书库都完全不变</span></div>' +
    '</div>' +
    '<div id="pipe-result">' + (j ? '' : '<div class="hint">还没有预览任务。选好文件夹后点「先预览」。</div>') + '</div>' +
    '<div class="sec-h" style="margin-top:22px">最近入库整理任务</div><div id="pipe-jobs" class="hint">正在加载…</div>';
}

/* ---------- Calibre 只读导入 ---------- */
const CAL_ACT = { import: ['新增', 'green'], skip_duplicate: ['重复', 'ann-warn'], skip_invalid: ['无效', 'ann-warn'] };

function curateCalibreHtml(c) {
  const st = S.calibre || {};
  return '<div class="sec-h">Calibre 书库导入 <small>只读读取 Calibre 库目录，仅把新书复制到本机书库；原 Calibre 文件与 metadata.db 不会被改动；每批导入可整批撤销</small></div>' +
    '<div class="pipeline-box">' +
      '<label style="font-size:12px;color:var(--tx2)">Calibre 库目录（含 metadata.db 的文件夹，填写完整绝对路径）</label>' +
      '<div class="mrow" style="margin-top:5px"><input type="text" id="cal-dir" placeholder="例如 /home/xxx/Calibre Library 或 D:\\Calibre Library" value="' + esc(st.path || '') + '" style="flex:1;min-width:240px"><button class="btn ghost" data-act="cal-browse">浏览…</button></div>' +
      '<div class="mrow"><button class="btn gold" data-act="cal-preview">检查并生成导入计划（不改任何文件）</button><span class="hint" style="margin:0">仅只读打开 metadata.db，不复制、不写源目录</span></div>' +
    '</div>' +
    '<div id="cal-result"></div>';
}

function renderCalibre() {
  const box = $('#cal-result'); if (!box) return;
  const st = S.calibre;
  if (!st) { box.innerHTML = '<div class="hint">还没有读取记录。填写目录后点「检查并生成导入计划」。</div>'; return; }
  if (st.busy) { box.innerHTML = '<div class="hint">' + esc(st.busy) + '</div>'; return; }
  if (st.err) { box.innerHTML = '<div class="hint" style="color:var(--red)">' + esc(st.err) + '</div>'; return; }
  let html = '';
  if (st.summary) {
    const s = st.summary;
    html += '<div class="stat-hero">' +
      '<div class="sh"><div class="v">' + (s.new || 0) + '</div><div class="k">可导入</div></div>' +
      '<div class="sh"><div class="v">' + (s.dup || 0) + '</div><div class="k">重复跳过</div></div>' +
      '<div class="sh"><div class="v">' + (s.invalid || 0) + '</div><div class="k">无效跳过</div></div>' +
      '<div class="sh"><div class="v">' + fmtSize(s.bytes || 0) + '</div><div class="k">预计大小</div></div></div>';
  }
  if (st.phase === 'preview' && st.summary && st.summary.new > 0) {
    html += '<div class="mrow"><button class="btn gold" data-act="cal-import">开始导入（' + st.summary.new + ' 本）</button><span class="hint" style="margin:0">导入后可在本页撤销整批</span></div>';
  }
  if (st.phase === 'imported') {
    html += '<div class="stat-hero">' +
      '<div class="sh"><div class="v">' + (st.imported || []).length + '</div><div class="k">已导入</div></div>' +
      '<div class="sh"><div class="v">' + (st.skipped || []).length + '</div><div class="k">跳过</div></div>' +
      '<div class="sh"><div class="v">' + (st.errors || []).length + '</div><div class="k">失败</div></div></div>';
    if ((st.errors || []).length) {
      html += '<div class="hint" style="color:var(--red)">失败：' + st.errors.map(e => esc((e.title || '') + '（' + (e.reason || '') + '）')).join('；') + '</div>';
    }
    if (st.token) {
      html += '<div class="mrow"><button class="btn danger" data-act="cal-undo">撤销本批导入（' + (st.imported || []).length + ' 本）</button><span class="hint" style="margin:0">只删除本批新入库的书与文件，原有书与源 Calibre 库不受影响</span></div>';
    }
  }
  if (st.items && st.items.length) {
    const cap = st.items.slice(0, 200);
    html += '<div class="v2-list" style="max-height:360px;margin-top:8px">' + cap.map(it => {
      const b = CAL_ACT[it.action] || ['其他', ''];
      const meta = [it.author, it.series].filter(Boolean).map(esc).join(' · ');
      return '<div class="pipe-item"><div class="pi-h"><b>' + esc(it.title) + '</b>' +
        '<span class="dbadge ' + b[1] + '">' + b[0] + '</span>' +
        (it.format ? '<span class="hint" style="margin:0">' + esc(it.format.toUpperCase()) + '</span>' : '') +
        (it.size ? '<span class="hint" style="margin:0">' + fmtSize(it.size) + '</span>' : '') +
        (it.reason ? '<span class="ann-warn">' + esc(it.reason) + '</span>' : '') + '</div>' +
        (meta ? '<div class="pi-steps">' + meta + '</div>' : '') + '</div>';
    }).join('') + '</div>';
    if (st.items.length > 200) html += '<div class="hint">仅显示前 200 条，共 ' + st.items.length + ' 条；其余条目在导入时按同一计划处理。</div>';
  }
  box.innerHTML = html;
}

function renderAuthorOrgJobs() {
  const box = $('#author-org-jobs'); if (!box) return;
  const items = S.authorOrgJobs || [];
  if (!items.length) { box.innerHTML = '<div class="hint">还没有作者归档任务。点「预览按作者归档」生成计划。</div>'; return; }
  const lab = { running: '进行中', done: '已归档', partial: '部分完成', undone: '已撤销', partial_undo: '部分撤销' };
  box.innerHTML = items.map(j => '<div class="pipe-item"><div class="pi-h"><b>作者归档</b><span class="dbadge">' + esc(lab[j.status] || j.status) + '</span>' +
    '<span class="hint" style="margin:0">' + fmtDate(j.created) + ' · 移动 ' + (j.moved || 0) + ' / ' + (j.total || 0) + ' 本' + (j.errors ? ' · 失败 ' + j.errors : '') + '</span>' +
    (j.can_undo ? '<button class="btn ghost" data-act="author-org-undo" data-id="' + esc(j.id) + '" style="padding:3px 9px;font-size:11.5px">撤销本次归档</button>' : '') +
    '</div></div>').join('');
}

async function loadAuthorOrgJobs() {
  try {
    const r = await api('/api/authors_org/jobs');
    S.authorOrgJobs = r.items || [];
    renderAuthorOrgJobs();
  } catch (e) {
    const box = $('#author-org-jobs'); if (box) box.textContent = '作者归档任务加载失败：' + e.message;
  }
}

function renderAuthorOrgResult() {
  const box = $('#author-org-result'); if (!box) return;
  const p = S.authorOrgPreview, r = S.authorOrgResult;
  if (!p && !r) { box.innerHTML = ''; return; }
  if (r) {
    let html = '<div class="sec-h">作者归档结果 <small>已完成 · 目标 ' + esc(r.target_root || '作者') + '</small></div>' +
      '<div class="stat-hero">' +
        '<div class="sh"><div class="v">' + (r.moved || 0) + '</div><div class="k">已移入作者舱</div></div>' +
        '<div class="sh"><div class="v">' + ((r.errors || []).length) + '</div><div class="k">失败</div></div>' +
      '</div>' +
      '<div class="mrow"><button class="btn ghost" data-act="author-org-undo" data-id="' + esc(r.job_id || '') + '">撤销本次归档（移回原路径）</button>' +
      '<span class="hint" style="margin:0">撤销只移回本次归档的文件，并还原书库路径；原位置已有同名文件时会跳过。</span></div>';
    if ((r.errors || []).length) html += '<div class="hint" style="color:var(--red)">失败：' + esc(r.errors.slice(0, 6).map(x => (x.name || '') + '：' + x.error).join('；')) + '</div>';
    html += '<div class="v2-list" style="max-height:300px;margin-top:8px">' + (r.entries || []).map(e => '<div class="pipe-item"><div class="pi-h"><b>' + esc(e.name || '') + '</b><span class="hint" style="margin:0">作者：' + esc(e.author_dir || '') + ' · ' + esc(e.dst_rel || '') + '</span></div></div>').join('') + '</div>';
    box.innerHTML = html;
    return;
  }
  const s = p.summary || {};
  let html = '<div class="sec-h">作者归档预览 <small>只扫描，尚未移动任何文件</small></div>' +
    '<div class="stat-hero">' +
      '<div class="sh"><div class="v">' + (s.authors_total || 0) + '</div><div class="k">作者舱</div></div>' +
      '<div class="sh"><div class="v">' + (s.to_move || 0) + '</div><div class="k">将移动</div></div>' +
      '<div class="sh"><div class="v">' + (s.already || 0) + '</div><div class="k">已归档跳过</div></div>' +
      '<div class="sh"><div class="v">' + (s.renamed || 0) + '</div><div class="k">重名改名</div></div>' +
    '</div>';
  html += '<div class="mrow"><button class="btn gold" data-act="author-org-apply" data-id="' + esc(p.preview_id) + '"' + (s.to_move ? '' : ' disabled') + '>确认按作者归档（' + (s.to_move || 0) + ' 本）</button>' +
    '<span class="hint" style="margin:0">目标：书库\\作者\\&lt;作者名&gt;\\；保留进度、书签、标签和书籍 ID；同名不覆盖；可撤销。</span></div>';
  const groups = (p.groups || []).slice(0, 60);
  if (groups.length) html += '<div class="hint" style="margin-top:6px">将创建/整理 ' + (p.groups_total || groups.length) + ' 个作者文件夹' + ((p.groups_total || 0) > groups.length ? '（仅展示前 ' + groups.length + ' 个）' : '') + '：</div>' +
    '<div class="v2-list" style="max-height:220px;margin-top:4px">' + groups.map(g => '<div class="pipe-item"><div class="pi-h"><b>' + esc(g.author_dir) + '</b><span class="dbadge">' + (g.count || 0) + ' 本</span>' +
      '<span class="hint" style="margin:0">' + esc((g.authors || []).join(' / ') || '未知作者') + ' · 例：' + esc((g.sample || []).join('、')) + '</span></div></div>').join('') + '</div>';
  const rows = (p.items || []).slice(0, 200);
  if (rows.length) html += '<div class="hint" style="margin-top:8px">移动明细（前 ' + rows.length + ' 项，共 ' + p.items_total + ' 项）</div>' +
    '<div class="v2-list" style="max-height:280px;margin-top:4px">' + rows.map(it => '<div class="pipe-item"><div class="pi-h"><b>' + esc(it.title || it.name) + '</b>' +
      '<span class="hint" style="margin:0">作者：' + esc(it.author || '未知作者') + ' → ' + esc(it.dst_rel) + (it.renamed ? '（重名改名）' : '') + '</span></div></div>').join('') + '</div>';
  box.innerHTML = html;
}

function renderGatherJobs() {
  const box = $('#gather-jobs'); if (!box) return;
  const items = S.gatherJobs || [];
  if (!items.length) { box.innerHTML = '<div class="hint">还没有归拢任务。添加文件夹后先点「先预览」。</div>'; return; }
  const lab = { running: '进行中', done: '已归拢', partial: '部分完成', undone: '已撤销', partial_undo: '部分撤销' };
  box.innerHTML = items.map(j => '<div class="pipe-item"><div class="pi-h"><b>' + esc((j.dirs || []).map(d => short(d, 28)).join('、') || '多文件夹') + '</b>' +
    '<span class="dbadge">' + esc(lab[j.status] || j.status) + '</span>' +
    '<span class="hint" style="margin:0">' + fmtDate(j.created) + ' · 移入 ' + (j.moved || 0) + ' / ' + (j.total || 0) + ' 本' +
    (j.skipped ? ' · 跳过 ' + j.skipped : '') + (j.errors ? ' · 失败 ' + j.errors : '') + '</span>' +
    (j.can_undo ? '<button class="btn ghost" data-act="gather-undo" data-id="' + esc(j.id) + '" style="padding:3px 9px;font-size:11.5px">撤销本次归拢</button>' : '') +
    '</div></div>').join('');
}

async function loadGatherJobs() {
  try {
    const r = await api('/api/gather/jobs');
    S.gatherJobs = r.items || [];
    renderGatherJobs();
  } catch (e) {
    const box = $('#gather-jobs'); if (box) box.textContent = '归拢任务加载失败：' + e.message;
  }
}

function renderGatherResult() {
  const box = $('#gather-result'); if (!box) return;
  const p = S.gatherPreview, r = S.gatherResult;
  if (!p && !r) { box.innerHTML = ''; return; }
  if (r) {
    let html = '<div class="sec-h">归拢结果 <small>已完成 · ' + esc(short(r.target_dir || '', 46)) + '</small></div>' +
      '<div class="stat-hero">' +
        '<div class="sh"><div class="v">' + (r.moved || 0) + '</div><div class="k">已移动到书库</div></div>' +
        '<div class="sh"><div class="v">' + ((r.skipped || []).length) + '</div><div class="k">跳过</div></div>' +
        '<div class="sh"><div class="v">' + ((r.errors || []).length) + '</div><div class="k">失败</div></div>' +
      '</div>' +
      '<div class="mrow"><button class="btn ghost" data-act="gather-undo" data-id="' + esc(r.job_id || '') + '">撤销本次归拢（移回原文件夹）</button>' +
      '<span class="hint" style="margin:0">撤销只移回本次移动的文件；如果原位置已有同名文件或文件被修改，会跳过并列在失败里。</span></div>';
    if ((r.errors || []).length) html += '<div class="hint" style="color:var(--red)">失败：' + esc(r.errors.slice(0, 6).map(x => (x.name || x.src || '') + '：' + x.error).join('；')) + '</div>';
    html += '<div class="v2-list" style="max-height:320px;margin-top:8px">' + (r.entries || []).map(e => '<div class="pipe-item"><div class="pi-h"><b>' + esc(e.name || '') + '</b><span class="hint" style="margin:0">' + esc(short(e.src || '', 56)) + '</span></div></div>').join('') + '</div>';
    box.innerHTML = html;
    return;
  }
  const s = p.summary || {};
  let html = '<div class="sec-h">归拢预览 <small>只扫描，尚未移动任何文件 · 目标 ' + esc(short(p.target_dir || S.lib_dir || '', 42)) + '</small></div>' +
    '<div class="stat-hero">' +
      '<div class="sh"><div class="v">' + (s.movable || 0) + '</div><div class="k">将移动</div></div>' +
      '<div class="sh"><div class="v">' + (s.skipped || 0) + '</div><div class="k">跳过重复</div></div>' +
      '<div class="sh"><div class="v">' + (s.auto_titled || 0) + '</div><div class="k">补全书名</div></div>' +
      '<div class="sh"><div class="v">' + (s.renamed || 0) + '</div><div class="k">将改名</div></div>' +
      '<div class="sh"><div class="v">' + fmtSize(s.total_size || 0) + '</div><div class="k">移动总量</div></div>' +
    '</div>';
  html += '<div class="mrow"><button class="btn gold" data-act="gather-apply" data-id="' + esc(p.preview_id) + '"' + (s.movable ? '' : ' disabled') + '>确认移动（' + (s.movable || 0) + ' 本）</button>' +
    '<span class="hint" style="margin:0">原文件夹只移走这些电子书，其他文件保留；同名不覆盖；可撤销。</span></div>';
  if ((p.warnings || []).length) html += '<div class="hint" style="color:var(--gold)">提示：' + esc(p.warnings.slice(0, 5).join('；')) + '</div>';
  const rows = (p.items || []).slice(0, 300);
  html += '<div class="v2-list" style="max-height:380px;margin-top:8px">' + rows.map(it => {
    const badge = it.action === 'move' ? (it.auto_title ? '<span class="dbadge cross-hint">补书名</span>' : (it.renamed ? '<span class="dbadge cross-hint">改名</span>' : '<span class="dbadge">移动</span>')) : '<span class="ann-warn">跳过</span>';
    return '<div class="pipe-item"><div class="pi-h"><b>' + esc(it.renamed ? (it.name + ' → ' + it.dst_name) : it.name) + '</b>' + badge +
      '<span class="hint" style="margin:0">' + esc(short(it.src, 64)) + ' · ' + fmtSize(it.size || 0) + (it.rename_reason ? ' · ' + esc(it.rename_reason) : '') + (it.reason ? ' · ' + esc(it.reason) : '') + '</span></div></div>';
  }).join('') + '</div>';
  if ((p.items_total || rows.length) > rows.length) html += '<div class="hint">仅展示前 ' + rows.length + ' 项，共 ' + p.items_total + ' 项；应用时会处理全部。</div>';
  box.innerHTML = html;
}

async function loadPipelineJobs() {
  try {
    const r = await api('/api/pipeline/jobs');
    S.pipelineJobs = r.items || [];
    const box = $('#pipe-jobs');
    if (!box) return;
    if (!S.pipelineJobs.length) { box.innerHTML = '<div class="hint">当前没有入库整理任务。</div>'; return; }
    const stLabel = { preview: '已预览·未应用', applied: '已应用入库', undone: '已撤销', discarded: '已放弃' };
    box.innerHTML = S.pipelineJobs.map(j => '<div class="pipe-item"><div class="pi-h"><b>' + esc(short(j.src_dir, 46)) + '</b><span class="dbadge">' + esc(stLabel[j.status] || j.status) + '</span>' +
      '<span class="hint" style="margin:0">' + fmtDate(j.created) + ' · 输出 ' + ((j.summary || {}).output_files || 0) + ' 个' + (((j.summary || {}).dup_count) ? ' · 查重命中 ' + j.summary.dup_count : '') + '</span>' +
      (j.status === 'applied' ? '<button class="btn ghost" data-act="pipe-undo" data-id="' + esc(j.id) + '" style="padding:3px 9px;font-size:11.5px">撤销（移入回收站）</button>' : '') +
      (j.status === 'preview' ? '<button class="btn ghost" data-act="pipe-discard" data-id="' + esc(j.id) + '" style="padding:3px 9px;font-size:11.5px">放弃预览</button>' : '') +
      '</div></div>').join('');
  } catch (e) { const box = $('#pipe-jobs'); if (box) box.textContent = '任务列表加载失败：' + e.message; }
}

function renderPipelineJob() {
  const box = $('#pipe-result'); const j = S.pipelineJob;
  if (!box) return;
  if (!j) { box.innerHTML = ''; return; }
  const s = j.summary || {};
  const stLabel = { preview: '预览完成（尚未改动书库）', applied: '已应用入库', undone: '已撤销（文件在回收站）', discarded: '已放弃' };
  let html = '<div class="sec-h">处理结果预览 <small>' + esc(short(j.source_dir || j.src_dir || '', 52)) + ' · ' + esc(stLabel[j.status] || j.status || 'preview') + '</small></div>' +
    '<div class="stat-hero">' +
      '<div class="sh"><div class="v">' + (s.work_books || 0) + '</div><div class="k">识别到电子书</div></div>' +
      '<div class="sh"><div class="v">' + (s.extracted || 0) + '</div><div class="k">从压缩包解出</div></div>' +
      '<div class="sh"><div class="v">' + (s.cleaned || 0) + '</div><div class="k">净化 TXT</div></div>' +
      '<div class="sh"><div class="v">' + (s.converted || 0) + '</div><div class="k">转成 EPUB</div></div>' +
      '<div class="sh"><div class="v">' + (s.renamed || 0) + '</div><div class="k">重命名</div></div>' +
      '<div class="sh"><div class="v">' + (s.dup_count || 0) + '</div><div class="k">查重命中</div></div>' +
    '</div>';
  if (j.status === 'preview' || !j.status) {
    html += '<div class="mrow"><button class="btn gold" data-act="pipe-apply" data-id="' + esc(j.job_id) + '">应用入库（' + (s.output_files || (j.items || []).length) + ' 个文件）</button>' +
      '<button class="btn ghost" data-act="pipe-discard" data-id="' + esc(j.job_id) + '">放弃预览（清理临时文件）</button>' +
      '<span class="hint" style="margin:0">应用后文件会进入书库「_入库整理」并可随时撤销（移入书库回收站）</span></div>';
  } else if (j.status === 'applied') {
    html += '<div class="mrow"><button class="btn danger" data-act="pipe-undo" data-id="' + esc(j.job_id) + '">撤销（把入库文件移入回收站）</button><span class="hint" style="margin:0">撤销不会删除原文件夹，入库文件可在回收站恢复</span></div>';
  }
  if ((j.log || []).length) html += '<details style="margin:8px 0"><summary style="cursor:pointer;font-size:12px;color:var(--tx2)">处理日志（' + j.log.length + ' 条）</summary><div class="hint" style="white-space:pre-wrap">' + esc((j.log || []).slice(0, 80).join('\n')) + '</div></details>';
  if ((j.errors || []).length) html += '<div class="hint" style="color:var(--red)">部分失败：' + esc(j.errors.slice(0, 6).join('；')) + '</div>';
  html += '<div class="v2-list" style="max-height:360px;margin-top:8px">' + (j.items || []).map(it => {
    const dup = it.dup || {};
    const flags = [];
    if ((dup.in_library || []).length) flags.push('<span class="ann-warn">书库已有相同内容：' + esc(short(dup.in_library[0].title || dup.in_library[0].relpath, 24)) + '</span>');
    else if ((dup.similar_library || []).length) flags.push('<span class="dbadge cross-hint">书库疑似同一本：' + esc(short(dup.similar_library[0].title || '', 24)) + '</span>');
    if ((dup.in_batch || []).length) flags.push('<span class="ann-warn">批内重复 #' + dup.in_batch[0].index + '</span>');
    return '<div class="pipe-item"><div class="pi-h"><b>' + esc(it.output_name || it.src) + '</b>' +
      (it.error ? '<span class="ann-warn">' + esc(it.error) + '</span>' : '') +
      (it.size ? '<span class="hint" style="margin:0">' + fmtSize(it.size) + '</span>' : '') + flags.join('') + '</div>' +
      '<div class="pi-steps">来源：' + esc(it.src || '') + (it.before_chars != null ? ' · 字数 ' + it.before_chars + ' → ' + it.after_chars : '') +
      ((it.steps || []).length ? '<br>步骤：' + esc((it.steps || []).join(' → ')) : '') + '</div></div>';
  }).join('') + '</div>';
  box.innerHTML = html;
}

function curateLogsHtml(c) {
  const logs = c.ov.logs || [];
  let html = '<div class="sec-h">整理记录 <small>最近 ' + logs.length + ' 条（重复合并 / 回收站 / 忽略组 / 规则等操作）</small></div>' +
    '<div class="mrow"><button class="btn ghost" data-act="logs-view">查看运行日志（最新 200 行）</button></div>';
  if (!logs.length) return html + '<div class="hint">还没有整理记录。</div>';
  html += '<div class="mini-list">' + logs.map(l => '<div class="mini-row"><span class="nm">' + esc(OPLABEL[l.action] || l.action) + ' · ' + esc(short(l.detail || '', 56)) + '</span><span class="mt">' + relTime(l.ts) + '</span></div>').join('') + '</div>';
  return html;
}

async function loadCurateRules() {
  try {
    const [r, tpl, at] = await Promise.all([
      api('/api/rules').catch(e => ({ packs: [], password_dict: [], __error: e.message || '需要管理员权限' })),
      api('/api/export_templates').catch(() => ({ items: [], active: 'classic', fields: [] })),
      api('/api/auto_tag_rules').catch(() => ({ items: [] }))
    ]);
    S.exportTemplates = tpl;
    const box = $('#curate-rules');
    if (!box || S.view !== 'curate' || S.curateTab !== 'rules') return;
    const packs = r.packs || [];
    if (r.__error) {
      box.innerHTML = '<div class="hint">' + esc(r.__error) + '（规则包与密码字典仅管理员可管理）</div>';
    } else box.innerHTML = packs.length ? packs.map(p => '<div class="v2-item" style="border-bottom:1px solid var(--line)"><span class="nm">规则包：' + esc(p.name || p._id) + '（分章 ' + ((p.txt_rules || []).length) + ' · 密码 ' + ((p.passwords || []).length) + ' · 模板 ' + ((p.export_templates || []).length) + '）</span>' +
      '<button class="btn ghost" data-act="rule-export" data-id="' + esc(p._id) + '">导出 JSON</button><button class="btn ghost" data-act="rule-del" data-id="' + esc(p._id) + '">删除</button></div>').join('') : '还没有导入规则包（点上方「导入规则包 JSON」可粘贴一个含 name / passwords / txt_rules / export_templates 的 JSON）。';
    const tb = $('#curate-tpls');
    if (tb) {
      const items = tpl.items || [];
      tb.innerHTML = items.map(t => '<div class="tpl-card' + (t.id === tpl.active ? ' active' : '') + '"><span class="nm" style="flex:1;min-width:140px"><b>' + esc(t.name) + '</b>' + (t.id === tpl.active ? ' <span class="dbadge">当前使用</span>' : '') + '<br><span class="hint" style="margin:0">id=' + esc(t.id) + ' · 页眉：' + esc(short((t.header_md || '').replace(/\n/g, ' '), 40)) + ' · 字段：' + esc((t.fields || []).join(',')) + '</span></span>' +
        (t.id !== tpl.active ? '<button class="btn ghost" data-act="tpl-use" data-id="' + esc(t.id) + '">设为当前导出模板</button>' : '') +
        '<button class="btn ghost" data-act="tpl-edit" data-id="' + esc(t.id) + '">编辑模板</button>' +
        (t.id !== 'classic' ? '<button class="btn ghost" data-act="tpl-del" data-id="' + esc(t.id) + '">删除模板</button>' : '') + '</div>').join('');
    }
    const ab = $('#curate-autotags');
    if (ab) {
      const rules = at.items || [];
      ab.innerHTML = rules.length ? rules.map(r => '<div class="v2-item" style="border-bottom:1px solid var(--line)"><span class="nm">' + (r.match_type === 'author' ? '作者包含「' : '格式匹配「') + esc(r.pattern) + '」→ 自动加标签 <b>#' + esc(r.tag) + '</b></span><button class="btn ghost" data-act="autotag-del" data-id="' + r.id + '">删除</button></div>').join('') : '还没有自动标签规则。例：格式匹配 `epub,txt` → 标签「电子书」；作者包含 `刘慈欣` → 标签「科幻」。';
    }
  } catch (e) {
    const box = $('#curate-rules'); if (box) box.textContent = '规则包加载失败：' + e.message;
  }
}

function openTemplateEditor(tpl) {
  tpl = Object.assign({ id: '', name: '', header_md: '# {{book_title}} · 批注笔记', header_html: '{{book_title}}',
    subtitle_html: '星流书阁 · 批注笔记 · 共 {{count}} 条 · 导出于 {{date}}', footer_html: '由 星流书阁 本地书库 导出 · 仅保存在本机',
    fields: ['book', 'author', 'chapter', 'quote', 'note', 'color', 'pct', 'time'],
    colors: { yellow: '黄', green: '绿', blue: '蓝', pink: '粉', purple: '紫', underline: '下划线' } }, tpl || {});
  if (tpl.id === 'classic') tpl.id = '';
  const fields = ['book', 'author', 'chapter', 'quote', 'note', 'color', 'pct', 'time'];
  const flabel = { book: '书名', author: '作者', chapter: '章节', quote: '原文', note: '想法', color: '颜色', pct: '进度', time: '时间' };
  const cols = ['yellow', 'green', 'blue', 'pink', 'purple', 'underline'];
  const clabel = { yellow: '黄', green: '绿', blue: '蓝', pink: '粉', purple: '紫', underline: '下划线' };
  modalCard('<h3>' + (tpl.id ? '编辑导出模板' : '新建导出模板') + '</h3>' +
    '<div class="v2-msg">可用变量：<code>{{book_title}}</code> <code>{{title}}</code> <code>{{author}}</code> <code>{{count}}</code> <code>{{books}}</code> <code>{{date}}</code>。修改只影响之后导出的 Markdown / HTML 书摘卡。</div>' +
    '<div class="tpl-form">' +
      '<div class="row2"><div><label>模板名称</label><input type="text" class="tpl-field" id="tpl-name" value="' + esc(tpl.name) + '"></div><div><label>模板 ID（可留空自动生成）</label><input type="text" class="tpl-field" id="tpl-id" value="' + esc(tpl.id) + '"' + (tpl.id ? ' readonly' : '') + '></div></div>' +
      '<div><label>页眉 Markdown（单本导出时）</label><input type="text" class="tpl-field" id="tpl-hmd" value="' + esc(tpl.header_md || '') + '"></div>' +
      '<div class="row2"><div><label>页眉 HTML</label><input type="text" class="tpl-field" id="tpl-hhtml" value="' + esc(tpl.header_html || '') + '"></div><div><label>副标题 HTML</label><input type="text" class="tpl-field" id="tpl-sub" value="' + esc(tpl.subtitle_html || '') + '"></div></div>' +
      '<div><label>页脚 HTML</label><input type="text" class="tpl-field" id="tpl-foot" value="' + esc(tpl.footer_html || '') + '"></div>' +
      '<div><label>包含字段</label><div style="display:flex;gap:10px;flex-wrap:wrap">' + fields.map(f => '<label style="display:inline-flex;gap:4px;align-items:center;font-size:12px;color:var(--tx2)"><input type="checkbox" class="tpl-f" value="' + f + '"' + ((tpl.fields || []).includes(f) ? ' checked' : '') + '> ' + flabel[f] + '</label>').join('') + '</div></div>' +
      '<div><label>颜色显示名（导出时替代 yellow/green/...）</label><div class="row2" style="grid-template-columns:repeat(3,1fr)">' + cols.map(c => '<div><label>' + clabel[c] + ' (' + c + ')</label><input type="text" class="tpl-field tpl-color" data-color="' + c + '" value="' + esc((tpl.colors || {})[c] || clabel[c]) + '"></div>').join('') + '</div></div>' +
    '</div>' +
    '<div class="mrow" style="margin-top:10px"><button class="btn gold" data-toolact="tpl-save">保存模板</button><button class="btn ghost" data-toolact="close">取消</button></div>');
}

function openAutoTagEditor() {
  modalCard('<h3>新增自动标签规则</h3>' +
    '<div class="v2-msg">规则保存后会立刻应用到书库中符合条件的书（只增标签，不删已有标签）。</div>' +
    '<div class="form-row" style="margin-top:8px"><label>规则类型</label><select id="at-type" class="tpl-field"><option value="format">按格式</option><option value="author">按作者</option></select></div>' +
    '<div class="form-row"><label>匹配内容</label><input type="text" class="tpl-field" id="at-pat" placeholder="格式：epub,txt 或 *；作者：刘慈欣 或 刘*"></div>' +
    '<div class="form-row"><label>标签名</label><input type="text" class="tpl-field" id="at-tag" placeholder="例如：电子书 / 科幻 / 待读"></div>' +
    '<div class="mrow"><button class="btn gold" data-toolact="autotag-save">保存并应用</button><button class="btn ghost" data-toolact="close">取消</button></div>');
}

/* ============================================================
   详情弹窗 & 通用弹窗工具
============================================================ */
async function openDetail(id) {
  try {
    const d = await api('/api/book/' + id);
    overviewSeq++;
    _pairRelease();
    S.modalId = id; S.modalData = d; S.modalTool = null; S.reviewDraft = null; S.lastFocus = document.activeElement;
    if (window.ShugeToolbox && typeof window.ShugeToolbox.onOtherModal === 'function') { try { window.ShugeToolbox.onOtherModal(); } catch (e) {} }
    renderModal();
    $('#modal').classList.add('on');
    setTimeout(() => { const f = $('#modal .mact button'); if (f) { try { f.focus(); } catch (e) {} } }, 30);
  } catch (e) { toast('打开详情失败：' + e.message); }
}
function closeModal() {
  overviewSeq++;
  _pairRelease();
  $('#modal').classList.remove('on'); S.modalId = null; S.modalData = null; S.modalTool = null;
  if (window.ShugeToolbox && typeof window.ShugeToolbox.onModalClose === 'function') { try { window.ShugeToolbox.onModalClose(); } catch (e) {} }
  if (S.lastFocus && S.lastFocus.focus) { try { S.lastFocus.focus(); } catch (e) {} }
  S.lastFocus = null;
}

function renderModal() {
  const d = S.modalData; if (!d) return;
  const b = d.book;
  const pct = Math.round(b.pct || 0);
  const stLabels = { unread: '未读', reading: '在读', done: '已读' };
  const stBtn = k => '<button data-mact="status" data-v="' + k + '" class="' + (b.status === k ? 'on' : '') + '">' + stLabels[k] + '</button>';
  let cover = b.has_cover ? '<img src="/api/book/' + b.id + '/cover" alt="" onerror="this.remove()">' : '';
  const g = phGrad(b.id);
  const ph = '<div class="ph" style="background:linear-gradient(155deg,' + g[0] + ',' + g[1] + ')"><span>' + esc(short(b.title || b.name, 40)) + '</span></div>';
  const chaptersTxt = b.chapters ? b.chapters + ' 章' : '—';
  const wcTxt = b.wc ? (b.wc >= 10000 ? (b.wc / 10000).toFixed(1) + ' 万字' : b.wc + ' 字') : '—';
  const bms = d.bookmarks || [];
  const isGuest = S.auth.share_mode && S.auth.user && S.auth.user.role === 'guest';
  const localMode = !S.auth.share_mode;
  const rv = d.book.review || { rating: d.book.rating || 0, note: '' };
  const rvDraft = (S.reviewDraft && S.reviewDraft.id === b.id) ? S.reviewDraft : { rating: rv.rating || 0, note: rv.note || '' };
  const myRating = Math.max(0, Math.min(5, +rvDraft.rating || 0));
  const reviewBlock = '<div class="mbms" id="review-box"><h4>我的读后记与评分</h4>' +
    '<div class="review-stars" role="group" aria-label="评分">' + [1, 2, 3, 4, 5].map(n => '<button type="button" class="rstar' + (n <= myRating ? ' on' : '') + '" data-mact="review-star" data-v="' + n + '" aria-label="' + n + ' 星"' + (isGuest ? ' disabled' : '') + '>★</button>').join('') +
    '<span class="hint" style="margin:0 0 0 6px">' + (myRating ? myRating + ' 星' : '未评分') + '</span></div>' +
    '<textarea id="review-note" maxlength="5000" placeholder="写点读后记（只保存在本机 / 你的账号下）…"' + (isGuest ? ' disabled' : '') + ' style="width:100%;min-height:68px;margin:7px 0;font-size:13px">' + esc(rvDraft.note || '') + '</textarea>' +
    (isGuest ? '' : '<div class="mrow" style="margin-top:0"><button class="btn gold" data-mact="review-save">保存读后记</button><button class="btn ghost" data-mact="review-clear">清除</button></div>') +
    '</div>';
  const m = '<div class="mcard" id="mcard">' +
    '<button class="mclose" data-mact="close">✕</button>' +
    (function () {
      const list = S.books || []; const i = list.findIndex(x => x.id === b.id);
      if (i < 0 || list.length < 2) return '';
      const prev = list[i - 1], next = list[i + 1];
      return '<button class="mprev" data-mact="prev" data-id="' + (prev ? prev.id : '') + '"' + (prev ? '' : ' disabled') + '>‹ 上一本</button>' +
             '<button class="mnext" data-mact="next" data-id="' + (next ? next.id : '') + '"' + (next ? '' : ' disabled') + '>下一本 ›</button>';
    })() +
    '<div class="mcover">' + ph + cover + '</div>' +
    '<div class="minfo">' +
      '<h2>' + esc(b.title || b.name) + '</h2>' +
      '<div class="mauthor">' + esc(b.author || cardSubLabel(b) || '未知作者') + (b.series ? ' · ' + esc(b.series) + ' 系列' : '') + '</div>' +
      '<div class="mgrid">' +
        '<div><span>格式</span>' + esc(b.ext.toUpperCase()) + '</div>' +
        '<div><span>大小</span>' + fmtSize(b.size) + '</div>' +
        '<div><span>阅读进度</span>' + (b.status === 'unread' ? '未读' : pct + '%') + '</div>' +
        '<div><span>章节</span>' + chaptersTxt + '</div>' +
        '<div><span>字数</span>' + wcTxt + '</div>' +
        '<div><span>入库</span>' + fmtFullDate(b.added) + '</div>' +
      '</div>' +
      (b.status === 'reading' && b.remaining_minutes != null ? '<div class="hint" style="margin:-4px 0 8px">按你的阅读速度，预计还需 <b>' + fmtMinutes(b.remaining_minutes) + '</b> 读完</div>' : '') +
      '<div class="mrow"><span class="lab">状态</span><div class="seg-b">' + stBtn('unread') + stBtn('reading') + stBtn('done') + '</div></div>' +
      '<div class="mrow"><span class="lab">标签</span>' + (b.tags || []).map(t => '<span class="tag-chip">' + esc(t) + '<button data-mact="rmtag" data-v="' + esc(t) + '">×</button></span>').join('') +
        '<input class="tag-add" id="tagadd" placeholder="+ 添加标签，回车确认" maxlength="20">' +
        (function () {
          const have = new Set(b.tags || []);
          const sug = [];
          for (const t of (S.meta.tags || [])) { if (!have.has(t.name) && sug.length < 10) sug.push(t.name); }
          return sug.length ? '<span class="tag-suggest" style="margin-left:4px">' + sug.map(t => '<button data-mact="addtag" data-v="' + esc(t) + '">+' + esc(t) + '</button>').join('') + '</span>' : '';
        })() +
      '</div>' +
      '<div class="mrow"><span class="lab">位置</span><span style="font-size:11.5px;color:var(--tx3);word-break:break-all">' + esc(b.relpath) + '</span></div>' +
      reviewBlock +
      '<div class="mrow" style="flex-wrap:wrap"><span class="lab">手机离线</span><button class="btn ghost" data-mact="offline" data-v="html">缓存到手机</button><button class="btn ghost" data-mact="offline" data-v="epub">导出 EPUB</button><button class="btn ghost" data-mact="offlineimport">导入阅读记录</button>' +
        '<div class="hint" style="margin:4px 0 0;width:100%">缓存后手机断网也能看这本书：安卓用 Chrome 打开下载的 .html；苹果把它存到「图书」。不会把你整个书库都缓存。</div></div>' +
      (b.broken ? '<div class="mrow" style="color:var(--red);font-size:12px">⚠ 这个文件不完整或已损坏（通常是下载没下完），无法打开阅读。</div>' : '') +
      '<div class="mact">' +
        '<button class="btn gold" data-mact="read">' + (b.pct > 0 ? '继续阅读' : '开始阅读') + '</button>' +
        (b.ext === 'epub' && !b.broken ? '<button class="btn" data-mact="epubedit">编辑 EPUB</button>' : '') +
        (b.ext === 'txt' && !isGuest ? '<button class="btn" data-mact="txtrule">TXT 整理</button><button class="btn ghost" data-mact="clinic">排版诊所</button><button class="btn" data-mact="txt2epub">转成 EPUB</button><button class="btn ghost" data-mact="cleantxt">净化正文</button>' : '') +
        (b.ext !== 'epub' && b.ext !== 'txt' && b.kind !== 'comic' && TEXT_EXT_LIST.includes(b.ext) && !b.broken && !isGuest ? '<button class="btn" data-mact="to_epub">转成 EPUB（内置）</button>' : '') +
        (!isGuest && (b.ext !== 'epub' || b.broken) ? '<button class="btn" data-mact="metaedit">编辑信息</button>' : '') +
        (b.ext === 'epub' && !b.broken && !isGuest ? '<button class="btn ghost" data-mact="epubcheck">检查 / 修复</button>' : '') +
        ((b.ext === 'epub' || TEXT_EXT_LIST.includes(b.ext)) && b.kind !== 'comic' && !b.broken ? '<button class="btn ghost" data-mact="stella" title="星流引擎只读体检：不改原书、不写进度">STELLA 体检</button>' : '') +
        ((b.ext === 'epub' || TEXT_EXT_LIST.includes(b.ext)) && !b.broken && !isGuest ? '<button class="btn ghost" data-mact="chapterhealth">章节体检</button>' : '') +
        (b.ext === 'epub' && !b.broken && !isGuest ? '<button class="btn ghost" data-mact="split">拆分卷</button>' : '') +
        (!isGuest && b.kind === 'book' && !b.broken ? '<button class="btn ghost" data-mact="share">分享链接</button>' : '') +
        (localMode ? '<button class="btn" data-mact="open">用系统阅读器打开</button><button class="btn ghost" data-mact="reveal">在文件夹中显示</button>' : '') +
        (!isGuest ? '<button class="btn ghost" data-mact="fav">' + (b.fav ? '★ 已收藏' : '☆ 收藏') + '</button>' : '') +
        (!isGuest ? '<button class="btn ghost" data-mact="remove" title="移入书库回收站，可恢复">移入回收站</button>' : '') +
      '</div>' +
      '<div class="mbms"><h4>书签（' + bms.length + '）</h4>' +
        (bms.length ? bms.map(m => '<div class="bm-row"><span>·</span><span class="t">' + esc(m.snippet || ('第 ' + (m.chapter + 1) + ' 章')) + (m.note ? ' — ' + esc(m.note) : '') + '</span><span>' + Math.round(m.pct) + '%</span><button data-mact="delbm" data-v="' + m.id + '">✕</button></div>').join('') : '<div class="hint" style="margin:0">阅读时点书签按钮即可记录当前位置。</div>') +
      '</div>' +
      '<div class="mbms"><h4>批注（' + (d.annotations_count || 0) + '）</h4>' +
        ((d.annotations_count || 0) ? '<div class="mrow" style="margin-top:0"><button class="btn ghost" data-mact="annexport" data-v="html">书摘卡片 HTML</button><button class="btn ghost" data-mact="annexport" data-v="md">导出 Markdown</button><button class="btn ghost" data-mact="annexport" data-v="csv">导出 CSV</button><button class="btn ghost" data-mact="annexport" data-v="json">导出 JSON</button></div>' : '<div class="hint" style="margin:0">在阅读器里选中文字即可高亮、写想法。</div>') +
      '</div>' +
    '</div></div>';
  $('#modal').innerHTML = m;
}

const COLORS = ['yellow', 'green', 'blue', 'pink', 'purple'];

async function modalAction(act, v, el) {
  const d = S.modalData;
  if (act === 'close') return closeModal();
  if (!d || !d.book) return;
  const b = d.book;
  try {
    if (act === 'prev' || act === 'next') { if (v) { return openDetail(v); } return; }
  if (act === 'read') { closeModal(); return openReader(b.id); }
  if (act === 'stella') {
    if (window.ShugeToolbox && typeof window.ShugeToolbox.openStellaForBook === 'function') {
      window.ShugeToolbox.openStellaForBook({ id: b.id, title: b.title || b.name || '', author: b.author || '', format: (b.ext || '').toUpperCase() });
    } else { toast('星流引擎面板尚未就绪，请稍后再试'); }
    return;
  }
  if (act === 'offline') {
    try {
      const info = await api('/api/book/' + b.id + '/offline/info');
      const bytes = v === 'epub' ? info.epub_bytes : info.html_bytes;
      toast('开始下载《' + (b.title || b.name) + '》（约 ' + fmtSize(bytes) + '）');
      const a = document.createElement('a');
      a.href = '/api/book/' + b.id + '/offline/' + (v === 'epub' ? 'epub' : 'html');
      a.download = ''; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => { toast(v === 'epub' ? '已下载 EPUB：苹果可存到「图书」打开；安卓用支持 EPUB 的阅读器打开' : '已下载离线包：在手机的“下载”里点它，选择用 Chrome 打开', { ms: 5000 }); }, 800);
    } catch (e) { errToast(e); }
    return;
  }
  if (act === 'offlineimport') {
    const html = '<h3>导入手机上的阅读记录</h3>' +
      '<div class="hint" style="margin:0 0 8px">在手机离线阅读页点“复制同步码”或“导出阅读记录文件”，把内容粘贴到下面，或选择那个文件。</div>' +
      '<textarea id="ofi-text" placeholder="粘贴同步码…" style="width:100%;min-height:110px;font-size:13px"></textarea>' +
      '<div class="mrow"><input type="file" id="ofi-file" accept=".json,application/json"><button class="btn gold" data-mact="offlineimport-go">导入</button></div>' +
      '<div class="hint" id="ofi-msg" style="margin:6px 0 0"></div>';
    modalCard(html);
    const fi = $('#ofi-file');
    if (fi) fi.addEventListener('change', () => { const f = fi.files && fi.files[0]; if (!f) return; if (f.size > 64 * 1024) { $('#ofi-msg').textContent = '文件太大了（最多 64 KB）'; return; } const rd = new FileReader(); rd.onload = () => { $('#ofi-text').value = String(rd.result || ''); }; rd.readAsText(f, 'utf-8'); });
    return;
  }
  if (act === 'offlineimport-go') {
    let obj = null;
    try { obj = JSON.parse(($('#ofi-text') && $('#ofi-text').value || '').trim()); }
    catch (e) { const m = $('#ofi-msg'); if (m) m.textContent = '同步码格式不对：请完整复制手机上的同步码，或选择导出的文件'; return; }
    try {
      const r = await post('/api/offline/sync/import', obj);
      toast(r.message || '已导入阅读记录');
      closeModal();
      refreshData(true);
    } catch (e) { const m = $('#ofi-msg'); if (m) m.textContent = e.message; errToast(e); }
    return;
  }
    if (act === 'epubedit') { closeModal(); return openEpubEditor(b.id); }
    if (act === 'txtrule') { closeModal(); return openTxtRule(b.id); }
    if (act === 'clinic') { closeModal(); return openTxtClinic(b.id); }
    if (act === 'review-star') {
      const noteEl = $('#review-note');
      S.reviewDraft = { id: b.id, rating: +v || 0, note: noteEl ? noteEl.value : '' };
      renderModal(); return;
    }
    if (act === 'review-save' || act === 'review-clear') {
      const noteEl = $('#review-note');
      const draft = S.reviewDraft && S.reviewDraft.id === b.id ? S.reviewDraft : { rating: b.rating || 0, note: rv.note || '' };
      const payload = act === 'review-clear'
        ? { book_id: b.id, rating: 0, note: '' }
        : { book_id: b.id, rating: +draft.rating || 0, note: noteEl ? noteEl.value : (draft.note || '') };
      if (act === 'review-clear' && !confirm('清除这本书的评分和读后记？')) return;
      try {
        const r = await post('/api/iteration/review', payload);
        if (r && r.error) { toast(r.error); return; }
        d.book.review = r.review || { rating: 0, note: '', updated: 0 };
        d.book.rating = +(d.book.review.rating || 0);
        S.reviewDraft = null;
        try { if (typeof syncBook === 'function') syncBook(d.book); } catch (e) {}
        renderModal(); toast(act === 'review-clear' ? '已清除读后记' : '读后记已保存');
      } catch (e) { errToast(e, '保存读后记失败：'); }
      return;
    }
    if (act === 'txt2epub') {
      if (!confirm('把《' + (b.title || b.name) + '》按当前分章规则转成 EPUB 吗？\n将保存到书库的 _已转换 文件夹，原 TXT 不动。')) return;
      const r = await post('/api/book/' + b.id + '/txt2epub', {});
      if (r.error) return toast(r.error);
      toast(r.message || '已生成 EPUB'); closeModal(); return refreshData(true);
    }
    if (act === 'to_epub') {
      if (!confirm('把《' + (b.title || b.name) + '》（' + b.ext.toUpperCase() + '）转成 EPUB 吗？\n完全使用星流书阁内置解析器（不调用也不要求安装任何外部程序）；生成文件保存到书库的 _已转换 文件夹，原文件不动。')) return;
      toast('正在转换，请稍候…');
      const r = await post('/api/book/' + b.id + '/to_epub', {});
      if (r.error) return toast(r.error);
      toast(r.message || '已生成 EPUB'); closeModal(); return refreshData(true);
    }
    if (act === 'cleantxt') {
      if (!confirm('净化《' + (b.title || b.name) + '》：删除网址/广告行、压缩空行、去掉连续重复段落。\n（会修改原 TXT，但修改前自动备份到 data/backups/txt）')) return;
      const r = await post('/api/book/' + b.id + '/clean_txt', { apply: true });
      if (r.error) return toast(r.error);
      toast('已净化：去广告 ' + r.lines_removed + ' 行，去重 ' + r.dup_removed + ' 段'); closeModal(); return refreshData(true);
    }
    if (act === 'metaedit') { closeModal(); return openMetaEditor(b.id); }
    if (act === 'epubcheck') { return openEpubCheck(b.id); }
    if (act === 'chapterhealth') { return openChapterHealth(b.id); }
    if (act === 'split') { return openSplitTool(b); }
    if (act === 'share') { return openShareModal(b); }
    if (act === 'anvexport' || act === 'anvexport' || act === 'ann-export') { downloadUrl('/api/book/' + b.id + '/annotations/export?fmt=' + v); return; }
    if (act === 'annexport') { downloadUrl('/api/book/' + b.id + '/annotations/export?fmt=' + v); return; }
    if (act === 'addtag') {
      const tags = Array.from(new Set([...(b.tags || []), v]));
      const r = await post('/api/book/' + b.id + '/meta', { tags });
      d.book = r.book; syncBook(r.book); renderModal(); syncMetaAfterStateChange(); return;
    }
    if (act === 'open') { const r = await post('/api/book/' + b.id + '/open', {}); if (r.error) toast(r.error); else toast('已交给系统打开'); return; }
    if (act === 'reveal') { const r = await post('/api/book/' + b.id + '/reveal', {}); if (r.error) toast(r.error); return; }
    if (act === 'remove') {
    const isGuest = S.auth && S.auth.share_mode && S.auth.user && S.auth.user.role === 'guest';
    if (isGuest) return;
    if (!confirm('把《' + (b.title || b.name) + '》移入书库回收站？\n文件会从书架移除并放到 _书阁回收站，可在「整理中心 → 回收站」恢复；不会直接永久删除。')) return;
    try {
      const r = await post('/api/ops/quarantine', { ids: [b.id], reason: '手动移入回收站' });
      if (r && r.error) return toast(r.error);
      toast('已移入回收站，可在整理中心 → 回收站恢复或彻底清理');
      closeModal(); await refreshData(true);
    } catch (e) { errToast(e, '移入回收站失败：'); }
    return;
  }
  if (act === 'fav') {
      const r = await post('/api/book/' + b.id + '/meta', { fav: b.fav ? 0 : 1 });
      d.book = r.book; syncBook(r.book); renderModal(); syncMetaAfterStateChange(); return;
    }
    if (act === 'status') {
      const r = await post('/api/book/' + b.id + '/meta', { status: v });
      d.book = r.book; syncBook(r.book); renderModal(); syncMetaAfterStateChange(); return;
    }
    if (act === 'rmtag') {
      const tags = (b.tags || []).filter(t => t !== v);
      const r = await post('/api/book/' + b.id + '/meta', { tags });
      d.book = r.book; syncBook(r.book); renderModal(); syncMetaAfterStateChange(); return;
    }
    if (act === 'delbm') {
      const r = await post('/api/book/' + b.id + '/bookmark_delete', { id: +v });
      d.bookmarks = r.bookmarks; renderModal(); return;
    }
  } catch (e) { toast('操作失败：' + e.message); }
}

function syncBook(nb) { const i = S.books.findIndex(x => x.id === nb.id); if (i >= 0) S.books[i] = Object.assign(S.books[i], nb); }
async function syncMetaAfterStateChange() {
  try { const m = await api('/api/meta'); S.meta = m; syncSide(); updateTop(); } catch (e) {}
}

async function openChapterHealth(id) {
  modalCard('<h3>章节体检</h3><div class="v2-msg">正在分析章节结构，请稍候…</div>');
  let r;
  try { r = await api('/api/book/' + id + '/chapter_health'); }
  catch (e) { modalCard('<h3>章节体检</h3><div class="v2-msg" style="color:var(--red)">' + esc(e.message) + '</div>'); return; }
  if (r.error) { modalCard('<h3>章节体检</h3><div class="v2-msg" style="color:var(--red)">' + esc(r.error) + '</div>'); return; }
  let html = '<h3>章节体检 · ' + esc(short(r.title || '', 30)) + '</h3>' +
    '<div class="ch-verdict"><div><div class="ch-score">' + r.score + '</div><div class="hint" style="margin:2px 0 0">健康分（满分 100）</div></div>' +
    '<div style="flex:1;min-width:190px"><span class="ch-lvl">' + esc(r.level) + '</span><div class="hint" style="margin:6px 0 0">共 ' + r.total + ' 章 · ' + esc(fmtWc(r.total_chars)) + ' · 可识别编号的章节 ' + (r.numbered || 0) + ' 个</div></div></div>' +
    '<div class="ch-metrics">' +
    '<div class="cm"><b>' + (r.dup_count || 0) + '</b>重复标题组</div>' +
    '<div class="cm"><b>' + (r.missing_total || 0) + '</b>缺号数量</div>' +
    '<div class="cm"><b>' + ((r.out_of_order || []).length) + '</b>编号倒序</div>' +
    '<div class="cm"><b>' + (r.short_count || 0) + '</b>过短章节</div>' +
    '<div class="cm"><b>' + (r.empty_count || 0) + '</b>空章节</div>' +
    '<div class="cm"><b>' + (r.garbled || 0) + '</b>乱码替换符</div>' +
    '<div class="cm"><b>' + (r.mojibake_count || 0) + '</b>典型乱码模式</div>' +
    '<div class="cm"><b>' + (r.ad_lines || 0) + '</b>疑似广告行</div></div>';
  if (r.rule_recommendation) {
    const rr = r.rule_recommendation;
    html += '<div class="ch-callout"><div style="flex:1;min-width:200px"><b>分章规则建议：可一键切换为「' + esc(rr.name) + '」</b>' +
      '<div class="hint" style="margin:4px 0 0">' + esc(rr.reason) + (rr.toc_density_pct ? '（文首目录行密度约 ' + rr.toc_density_pct + '%）' : '') + '</div></div>' +
      '<button class="btn gold" data-toolact="health-apply-rule" data-id="' + esc(id) + '" data-regex="' + esc(rr.regex || '') + '" style="flex:none">一键切换</button></div>';
  }
  if (r.epub_toc_spine) {
    const et = r.epub_toc_spine;
    html += '<h4>EPUB 目录与正文对照</h4><div class="ch-toc-cmp">目录 ' + et.toc_total + ' 条 · 正文 spine ' + et.spine_total + ' 节 · ' +
      '目录有但文件缺失 <b' + (et.toc_missing_count ? ' style="color:var(--red)"' : '') + '>' + et.toc_missing_count + '</b> 个 · ' +
      '有正文但目录漏掉 <b' + (et.spine_unlisted_count ? ' style="color:var(--gold)"' : '') + '>' + et.spine_unlisted_count + '</b> 个</div>';
    if (et.toc_missing_count) html += '<div class="hint" style="margin:6px 0 2px">目录有但文件缺失 / 不在正文中：</div><ul class="ch-list">' +
      (et.toc_missing || []).slice(0, 20).map(x => '<li>「' + esc(x.title || '(无标题)') + '」→ ' + esc(x.path) + '（' + esc(x.reason || '缺失') + '）</li>').join('') + '</ul>';
    if (et.spine_unlisted_count) html += '<div class="hint" style="margin:6px 0 2px">有正文但目录漏掉的章节：</div><ul class="ch-list">' +
      (et.spine_unlisted || []).slice(0, 30).map(x => '<li>第 ' + (x.i + 1) + ' 节「' + esc(x.title) + '」' + (x.chars ? '（' + x.chars + ' 字）' : '') + '</li>').join('') + '</ul>';
  }
  html += '<h4>体检结论</h4><ul class="ch-list">' + (r.findings || []).map(f => '<li>' + esc(f) + '</li>').join('') + '</ul>';
  if ((r.suggestions || []).length) html += '<h4>处理建议</h4><ul class="ch-list">' + r.suggestions.map(f => '<li>' + esc(f) + '</li>').join('') + '</ul>';
  if ((r.mojibake_samples || []).length) html += '<h4>典型乱码示例（可能是 UTF-8 被误当 GBK/Latin-1 解码）</h4><ul class="ch-list">' + r.mojibake_samples.map(s => '<li><code>' + esc(s) + '</code></li>').join('') + '</ul>';
  if ((r.dup_titles || []).length) html += '<h4>重复标题（' + r.dup_count + ' 组，显示前 ' + Math.min(20, r.dup_titles.length) + '）</h4><ul class="ch-list">' + r.dup_titles.map(d => '<li>「' + esc(d.title) + '」出现 ' + d.chapters.length + ' 次（第 ' + d.chapters.slice(0, 8).map(x => (+x + 1)).join('、') + ' 章）</li>').join('') + '</ul>';
  if ((r.gaps || []).length) html += '<h4>缺号位置</h4><ul class="ch-list">' + r.gaps.map(g => '<li>第 ' + g.after + ' 章后直接到第 ' + g.before + ' 章：' + (g.missing || []).map(n => '缺第' + n + '章').join('、') + (g.missing && g.missing.length < (g.before - g.after - 1) ? ' 等' : '') + '</li>').join('') + '</ul>';
  if ((r.out_of_order || []).length) html += '<h4>编号倒序</h4><ul class="ch-list">' + r.out_of_order.map(o => '<li>第 ' + (o.i + 1) + ' 章「' + esc(o.title) + '」编号 ' + o.num + '，前一章编号 ' + o.prev + '</li>').join('') + '</ul>';
  if ((r.short || []).length) html += '<h4>过短章节（&lt;200 字）</h4><ul class="ch-list">' + r.short.slice(0, 15).map(s => '<li>第 ' + (s.i + 1) + ' 章「' + esc(s.title) + '」 ' + s.chars + ' 字</li>').join('') + '</ul>';
  html += '<div class="hint" style="margin-top:12px">体检结果是提示性的，不会改动文件；「书名相似 / 编号猜测 / 广告判定」可能有误报，请结合原文判断。</div>';
  html += '<div class="mrow" style="margin-top:12px"><button class="btn ghost" data-toolact="close">关闭</button></div>';
  modalCard(html);
}

/* ---------- 弹窗里的工具（data-toolact） ---------- */
function modalCard(inner, cls) {
  overviewSeq++;
  _pairRelease();
  if (window.ShugeToolbox && typeof window.ShugeToolbox.onOtherModal === 'function') { try { window.ShugeToolbox.onOtherModal(); } catch (e) {} }
  S.lastFocus = document.activeElement;
  $('#modal').innerHTML = '<div class="v2-card' + (cls ? ' ' + cls : '') + '"><button class="mclose" data-toolact="close">✕</button>' + inner + '</div>';
  S.modalId = null; S.modalData = null;
  $('#modal').classList.add('on');
  setTimeout(() => {
    const card = $('#modal .v2-card'); if (!card) return;
    const ae = document.activeElement;
    // 弹窗内已有控件拿到焦点（例如 STELLA 自动聚焦检索框）就不再抢焦点
    if (ae && ae !== card && card.contains(ae)) return;
    const f = card.querySelector('input, select, textarea, button:not(.mclose)');
    if (f) { try { f.focus(); } catch (e) {} }
  }, 30);
}

function showShortcutsHelp() {
  modalCard('<h3>键盘快捷键与无障碍</h3>' +
    '<div class="v2-msg">星流书阁界面完全本地运行，支持键盘操作与屏幕阅读器语义；弹窗带焦点循环，Esc 关闭。</div>' +
    '<div class="v2-list" style="margin-top:10px">' +
      '<div class="v2-item"><span class="nm"><b>Ctrl+K / ⌘K</b> 打开「快速操作」面板（搜操作或书名，回车执行）</span></div>' +
      '<div class="v2-item"><span class="nm"><b>Ctrl+Shift+E / ⌘⇧E</b> 随时打开 / 收起「星流引擎 · STELLA」（在别的面板里按一下就直接切回，工作现场不丢）</span></div>' +
      '<div class="v2-item"><span class="nm"><b>STELLA 面板内</b> <b>/</b> 检索能力 · <b>Ctrl+Enter</b> 体检粘贴文本 · 选中书籍 / 上一本 / 下一本 自动只读体检</span></div>' +
      '<div class="v2-item"><span class="nm"><b>/</b> 聚焦顶部搜索框</span></div>' +
      '<div class="v2-item"><span class="nm"><b>Alt + 1 ~ 9</b> 切换侧栏页面（书架 / 在读 / 收藏 / 批注笔记 / 阅读统计 / 作者 / 系列 / 整理中心 / 压缩包）</span></div>' +
      '<div class="v2-item"><span class="nm"><b>Tab / Shift+Tab</b> 在按钮、输入框、书架卡片、作者卡片间移动焦点（弹窗内循环）</span></div>' +
      '<div class="v2-item"><span class="nm"><b>Enter / 空格</b> 在侧栏导航、标签、自定义书架、「继续阅读」卡片、书架卡片、作者/系列卡片上触发打开</span></div>' +
      '<div class="v2-item"><span class="nm"><b>Esc</b> 关闭弹窗 / 关闭快速操作 / 收起阅读器侧栏 / 隐藏选中文工具栏</span></div>' +
      '<div class="v2-item"><span class="nm"><b>← / →</b> 阅读器内上一章 / 下一章（PDF 上一页 / 下一页）</span></div>' +
      '<div class="v2-item"><span class="nm"><b>?</b> 打开本快捷键说明</span></div>' +
      '<div class="v2-item"><span class="nm"><b>拖拽文件</b> 把 EPUB / TXT / PDF / 压缩包拖进窗口任意位置即可上传入库</span></div>' +
    '</div>' +
    '<div class="hint" style="margin-top:10px">对比度：正文与背景对比度已实测复核（深色模式 15.0:1、浅色模式 15.1:1，均高于 WCAG AAA 7:1；次要说明文字 ≥4.7:1，高于 WCAG AA 4.5:1）。界面语言可在左下角「English / 中文」切换，或在快速操作面板里搜索「语言」。</div>' +
    '<div class="mrow"><button class="btn gold" data-toolact="close">知道了</button></div>');
}

/* ---------- 快速操作面板（Ctrl+K / ⌘K，本地离线，无网络） ---------- */
function cmdkStaticList() {
  const N = (label, hint, nav, feat) => ({ kind: 'act', icon: '▤', label: label, hint: hint || '', feat: feat, run: () => { const el = document.querySelector('.nav-item[data-nav="' + nav + '"]'); if (el) el.click(); } });
  const list = [
    { kind: 'act', icon: '✦', label: '星流引擎 STELLA：打开总成与体检面板', hint: 'Ctrl+Shift+E', keywords: '星流引擎 stella 总成 体检 自检 报告 目录 能力 引擎 净化 疫苗 检查', run: () => { if (window.ShugeToolbox && typeof window.ShugeToolbox.open === 'function') window.ShugeToolbox.open('stella'); } },
    { kind: 'act', icon: '✚', label: '星流引擎：体检当前正在读的书', hint: '只读', keywords: '星流引擎 stella 体检 当前 这本书 在读 正文 只读', when: () => R.open && R.book && R.kind !== 'pdf' && R.kind !== 'cbz' && R.kind !== 'ext' && R.book.kind !== 'comic' && !R.book.broken, run: () => { if (window.ShugeToolbox && typeof window.ShugeToolbox.openStellaForBook === 'function') window.ShugeToolbox.openStellaForBook({ id: R.book.id, title: R.book.title || R.book.name || '', author: R.book.author || '', format: (R.book.ext || '').toUpperCase() }); } },
    { kind: 'act', icon: '▦', label: '打开书库分类总览', hint: '统计', keywords: '总览 分类 统计 数字 overview stats', feat: 'organizer', run: openLibraryOverview },
    { kind: 'act', icon: '⌕', label: '聚焦顶部搜索框', hint: '/', keywords: '搜索 查找 search', run: () => { const q = $('#q'); if (q) q.focus(); } },
    { kind: 'act', icon: '⇄', label: '切换书架视图（封面墙 / 列表 / 立体书架）', hint: '', keywords: '封面 列表 立体 视图 layout grid list shelf3d 3d', run: () => { const order = ['grid', 'list', 'shelf3d']; switchLayout(order[(order.indexOf(S.layout) + 1 + order.length) % order.length]); } },
    { kind: 'act', icon: '◐', label: S.theme === 'dark' ? '切换到日间模式' : '切换到夜间模式', hint: '', keywords: '主题 夜间 日间 深浅 theme dark light', run: toggleTheme },
    { kind: 'act', icon: '文', label: S.lang === 'en' ? '切换到中文界面' : 'Switch to English', hint: '', keywords: '语言 中文 英文 language english', run: () => { const b = $('#btn-lang'); if (b) b.click(); } },
    { kind: 'act', icon: '⚙', label: '打开设置', hint: '含局域网 / 备份', keywords: '设置 局域网 备份 扫码 settings lan backup', run: openSettings },
    { kind: 'act', icon: '★', label: '打开新手教程', hint: '5 步上手 · 可跳过', keywords: '新手 教程 引导 上手 tutorial onboarding help', run: () => { if (window.XL && window.XL.openTutorial) window.XL.openTutorial(0); } },
    { kind: 'act', icon: '↻', label: '重新整理书库', hint: '', keywords: '扫描 整理 刷新 rescan scan', run: doScan },
    { kind: 'act', icon: '↑', label: '上传书籍', hint: '', keywords: '上传 导入 upload import', feat: 'upload', run: pickUpload },
    { kind: 'act', icon: '▧', label: '阅读壁纸：选择本机图片', hint: '本机图片', keywords: '壁纸 wallpaper 背景 换壁纸 图片 壁纸设置', feat: 'reader_wallpaper', run: () => { const f = $('#r-wp-file'); if (f) { f.value = ''; f.click(); } } },
  { kind: 'act', icon: '▧', label: '阅读壁纸：恢复默认', hint: '', keywords: '壁纸 wallpaper 背景 恢复 默认 清除', feat: 'reader_wallpaper', run: () => { resetWallpaper(); } },
  { kind: 'act', icon: '⚙', label: '打开阅读设置', hint: '字号 / 版心', keywords: '阅读设置 字号 字体 行距 版心 排版 reading settings', when: () => R.open, run: () => { const st = $('#r-set'); if (st) { st.classList.add('open'); buildSettingsPanel(); } } },
  { kind: 'act', icon: '☰', label: '打开目录', hint: '', keywords: '目录 章节 toc', when: () => R.open, run: () => { const b = $('#r-toc-btn'); if (b) b.click(); } },
  { kind: 'act', icon: '▷', label: '朗读 / 暂停（TTS）', hint: '', keywords: '朗读 tts 语音 播放 read aloud', feat: 'reader_tts', when: () => R.open, run: () => { if (SC.featureOn('reader_tts')) toggleTts(); } },
  { kind: 'act', icon: '✎', label: '打开批注 / 笔记面板', hint: '', keywords: '批注 笔记 高亮 annotation notes', feat: 'reader_annot', when: () => R.open, run: () => { const pn = $('#r-panel'); if (pn) { pn.classList.add('open'); switchPanelTab('ann'); } } },
  { kind: 'act', icon: '⌑', label: '添加书签', hint: '', keywords: '书签 bookmark', feat: 'reader_bookmark', when: () => R.open, run: () => { if (SC.featureOn('reader_bookmark')) addBookmark(); } },
  { kind: 'act', icon: '⌕', label: '书内搜索', hint: '', keywords: '搜索 查找 书内 search', feat: 'reader_search', when: () => R.open, run: () => { if (SC.featureOn('reader_search')) openSearchPanel(); } },
  { kind: 'act', icon: '↕', label: '切换 PDF 文本重排', hint: '', keywords: 'pdf 重排 reflow 排版', feat: 'reader_reflow', when: () => R.open && R.kind === 'pdf', run: () => { if (SC.featureOn('reader_reflow')) pdfAction('reflow'); } },
  N('前往：书架', 'Alt+1', 'shelf'),
    N('前往：在读', 'Alt+2', 'reading'),
    N('前往：收藏', 'Alt+3', 'fav'),
    N('前往：批注笔记', 'Alt+4', 'notes', 'sidebar_notes'),
    N('前往：阅读统计', 'Alt+5', 'stats', 'sidebar_stats'),
    N('前往：作者', 'Alt+6', 'authors', 'sidebar_authors'),
    N('前往：系列', 'Alt+7', 'series', 'sidebar_series'),
    N('前往：整理中心', 'Alt+8', 'curate', 'organizer'),
    N('前往：压缩包', 'Alt+9', 'archives', 'sidebar_archives'),
  ];
  return list.filter(c => (!c.feat || SC.featureOn(c.feat)) && (!c.when || c.when()));
}
function cmdkBookItem(b) {
  return { kind: 'book', icon: '▸', label: '打开《' + (b.title || b.name) + '》', hint: (b.author || (b.ext || '').toUpperCase()), run: () => openReader(b.id) };
}
function renderCmdk() {
  const list = $('#cmdk-list'); if (!list) return;
  const inp = $('#cmdk-input');
  const lower = ((inp && inp.value) || '').trim().toLowerCase();
  const cmds = cmdkStaticList().filter(c => !lower || (c.label + ' ' + (c.keywords || '') + ' ' + (c.hint || '')).toLowerCase().includes(lower));
  const bookSrc = S.books.filter(b => b.kind === 'book');
  let books;
  if (lower) books = bookSrc.filter(b => ((b.title || b.name || '') + ' ' + (b.author || '')).toLowerCase().includes(lower)).slice(0, 6).map(cmdkBookItem);
  else books = bookSrc.slice(0, 4).map(cmdkBookItem);
  const items = cmds.slice(0, lower ? 10 : 12).concat(books);
  S.cmdkItems = items;
  if (S.cmdkIndex >= items.length) S.cmdkIndex = Math.max(0, items.length - 1);
  if (!items.length) { list.innerHTML = '<div class="cmdk-empty">没有找到匹配的操作或书籍，换个关键词试试。</div>'; return; }
  let html = '', lastKind = '';
  items.forEach((it, i) => {
    if (it.kind !== lastKind) { html += '<div class="cmdk-grp">' + (it.kind === 'book' ? '书籍' : '操作与导航') + '</div>'; lastKind = it.kind; }
    html += '<button class="cmdk-item' + (i === S.cmdkIndex ? ' on' : '') + '" data-cidx="' + i + '" role="option" aria-selected="' + (i === S.cmdkIndex ? 'true' : 'false') + '"><span class="ci">' + it.icon + '</span><span class="cl">' + esc(it.label) + '</span>' + (it.hint ? '<span class="ch">' + esc(it.hint) + '</span>' : '') + '</button>';
  });
  list.innerHTML = html;
  const active = list.querySelector('.cmdk-item.on'); if (active && active.scrollIntoView) { try { active.scrollIntoView({ block: 'nearest' }); } catch (e) {} }
  if (window.I18N && window.I18N.lang === 'en' && window.I18N.refresh) window.I18N.refresh();
}
function closeCmdk() {
  if (!S.cmdkOpen) return;
  S.cmdkOpen = false; S.cmdkItems = []; S.cmdkIndex = 0;
  S.cmdkSeq = (S.cmdkSeq || 0) + 1;
  const el = $('#cmdk'); if (el) el.classList.remove('on');
  const inp = $('#cmdk-input'); if (inp) inp.value = '';
  const prev = S.cmdkPrevFocus; S.cmdkPrevFocus = null;
  if (prev && prev.focus) { try { prev.focus(); } catch (e) {} }
}
function openCmdk() {
  if (!SC.featureOn('quick_cmd')) return;
  if (S.cmdkOpen) { closeCmdk(); return; }
  if (document.body.classList.contains('setup-mode')) return;
  if ($('#modal').classList.contains('on') || $('#editor').classList.contains('on')) return;
  const el = $('#cmdk'); if (!el) return;
  S.cmdkPrevFocus = document.activeElement; S.cmdkOpen = true; S.cmdkIndex = 0;
  S.cmdkSeq = (S.cmdkSeq || 0) + 1;
  el.classList.add('on');
  const inp = $('#cmdk-input'); if (inp) { inp.value = ''; renderCmdk(); setTimeout(() => { try { if (S.cmdkOpen) inp.focus(); } catch (e) {} }, 20); }
}
function runCmdk(i) {
  const it = S.cmdkItems[i]; if (!it) return;
  const run = it.run;
  closeCmdk();
  const seq = (S.cmdkSeq = (S.cmdkSeq || 0) + 1);
  setTimeout(() => {
    if (seq !== S.cmdkSeq) return;
    try { const r = run(); if (r && r.catch) r.catch(e => toast('操作失败：' + e.message)); } catch (e) { toast('操作失败：' + e.message); }
  }, 10);
}

function openBatchTool(kind) {
  const ids = Array.from(S.selected);
  if (!ids.length) { toast('请先勾选书籍'); return; }
  S.modalTool = { kind, ids };
  let inner = '';
  if (kind === 'replace') {
    inner = '<h3>批量替换正文</h3><div class="v2-msg">对选中的 EPUB / TXT 批量查找替换（只改正文文字，不动标签；替换前自动备份）。</div>' +
      '<div class="form-row" style="margin-top:10px"><label>查找</label><input id="bt-find"></div>' +
      '<div class="form-row"><label>替换为</label><input id="bt-repl" placeholder="留空 = 删除"></div>' +
      '<div class="mrow"><button class="btn" data-toolact="replace-preview">预览匹配</button><button class="btn gold" data-toolact="replace-apply">全部替换</button></div>' +
      '<div class="v2-msg" id="bt-msg"></div><div class="v2-list" id="bt-res"></div>';
  } else if (kind === 'rename') {
    inner = '<h3>按模板规范重命名文件</h3><div class="v2-msg">模板变量：{title} 书名、{author} 作者、{series} 系列、{ext} 扩展名。扩展名会自动补上；有同名文件会跳过。会真正改磁盘上的文件名，但进度/标签/批注跟着书走不会丢。</div>' +
      '<div class="form-row" style="margin-top:10px"><label>模板</label><input id="bt-tpl" value="{title} - {author}"></div>' +
      '<div class="mrow"><button class="btn" data-toolact="rename-preview">预览</button><button class="btn gold" data-toolact="rename-apply">应用重命名</button></div>' +
      '<div class="v2-msg" id="bt-msg"></div><div class="v2-list" id="bt-res"></div>';
  } else if (kind === 'merge') {
    inner = '<h3>合并 EPUB</h3><div class="v2-msg">把选中的 EPUB 按顺序合并成一本新书（保存在书库的 <b>_已合并</b> 文件夹，原书不动）。至少选 2 本完整 EPUB。</div>' +
      '<div class="form-row" style="margin-top:10px"><label>新书名</label><input id="bt-title" placeholder="合并后的书名"></div>' +
      '<div class="form-row"><label>作者</label><input id="bt-author" placeholder="可留空"></div>' +
      '<div class="mrow"><button class="btn gold" data-toolact="merge-run">开始合并</button></div><div class="v2-msg" id="bt-msg"></div>';
  } else if (kind === 'txt2epub') {
    inner = '<h3>批量 TXT 转 EPUB</h3><div class="v2-msg">把选中的 TXT 用各自的分章规则转成 EPUB（保存在书库 <b>_已转换</b> 文件夹，原 TXT 不动）。</div>' +
      '<div class="mrow"><button class="btn gold" data-toolact="txt2epub-run">开始转换</button></div><div class="v2-msg" id="bt-msg"></div><div class="v2-list" id="bt-res"></div>';
  }
  modalCard(inner);
}

function openBatchMeta() {
  const ids = Array.from(S.selected);
  if (!ids.length) { toast('请先勾选书籍'); return; }
  S.modalTool = { kind: 'meta', ids, token: null };
  const n = ids.length;
  const fieldRow = (key, label, ph) =>
    '<div class="form-row"><label class="chk" style="width:96px;flex:none"><input type="checkbox" id="bm-on-' + key + '"> ' + label + '</label>' +
    '<input id="bm-' + key + '" placeholder="' + (ph || '留空 = 清空') + '"></div>';
  const inner = '<h3>批量编辑元数据</h3>' +
    '<div class="v2-msg">对选中的 <b>' + n + '</b> 本书修改书架显示信息（不改原文件、不动阅读进度与批注）。勾选字段后填写；留空 = 清空该字段。</div>' +
    fieldRow('author', '作者') + fieldRow('series', '系列') +
    fieldRow('series_index', '系列序号', '如：1 或 1.5，留空清空') +
    fieldRow('publisher', '出版社') +
    '<div class="form-row"><label class="chk" style="width:96px;flex:none"><input type="checkbox" id="bm-on-tags"> 标签</label>' +
    '<input id="bm-tags" placeholder="逗号分隔，留空 = 清空标签"></div>' +
    '<div class="mrow" style="margin-top:12px"><button class="btn gold" data-toolact="meta-save">保存修改</button><button class="btn ghost" data-toolact="close">取消</button></div>' +
    '<div class="v2-msg" id="bm-msg"></div><div id="bm-res"></div>';
  modalCard(inner);
}

function openSplitTool(b) {
  S.modalTool = { kind: 'split', id: b.id, title: b.title || b.name };
  modalCard('<h3>拆分 EPUB · ' + esc(short(b.title || b.name, 30)) + '</h3>' +
    '<div class="v2-msg">按章节范围把这本书拆成多卷（输出到书库 <b>_已转换</b> 文件夹，原书不动）。</div>' +
    '<div class="form-row" style="margin-top:10px"><label>章节范围</label><input id="sp-ranges" placeholder="如：1-10,11-20（共 ' + (b.chapters || '?') + ' 章）"></div>' +
    '<div class="form-row"><label>或每卷章数</label><input id="sp-every" placeholder="如：20（与范围二选一）"></div>' +
    '<div class="mrow"><button class="btn gold" data-toolact="split-run">开始拆分</button></div><div class="v2-msg" id="bt-msg"></div>');
}

function openEpubCheck(id) {
  const b = (S.modalData && S.modalData.book) || S.books.find(x => x.id === id) || {};
  S.modalTool = { kind: 'epubcheck', id };
  modalCard('<h3>EPUB 体检与修复 · ' + esc(short(b.title || b.name || '', 28)) + '</h3>' +
    '<div class="v2-msg">检查 mimetype、container.xml、OPF、manifest 缺文件、spine 章节、目录等；可自动修复的问题会一键修复（修复前自动备份）。</div>' +
    '<div class="mrow" style="margin-top:10px"><button class="btn" data-toolact="epubcheck-run">开始检查</button><button class="btn gold" data-toolact="epubcheck-fix">自动修复</button></div>' +
    '<div class="v2-msg" id="bt-msg"></div><div class="v2-list" id="bt-res"></div>');
}

/* ---------- 分享 / 书架 / 设置 弹窗 ---------- */
async function openShareModal(b) {
  modalCard('<h3>分享《' + esc(short(b.title || b.name, 30)) + '》</h3>' +
    '<div class="v2-msg">生成只读链接：拿到链接的人只能在线阅读 / 下载这一本书，不能改书库；可设有效期、可随时撤销。<b>链接只在本机或同一 Wi-Fi 局域网内有效</b>（未开启局域网共享时只能本机打开；不会暴露到互联网）。</div>' +
    '<div class="form-row" style="margin-top:10px"><label>有效期</label><select id="share-days"><option value="1">1 天</option><option value="7" selected>7 天</option><option value="30">30 天</option><option value="0">永久（需手动撤销）</option></select><button class="btn gold" data-toolact="share-create" data-id="' + b.id + '">生成链接</button></div>' +
    '<div class="v2-msg" id="share-msg"></div><div id="share-list" class="v2-list">正在加载…</div>');
  loadShareList(b.id);
}
async function loadShareList(bookId) {
  const box = $('#share-list'); if (!box) return;
  try {
    const d = await api('/api/share/list');
    const items = (d.items || []).filter(x => !bookId || x.book_id === bookId);
    box.innerHTML = items.length ? items.map(x => {
      const url = location.origin + '/share/' + x.token;
      const exp = x.revoked ? '已撤销' : (x.expires ? ('到 ' + fmtFullDate(x.expires)) : '永久');
      return '<div class="v2-item"><span class="nm" title="' + esc(url) + '">' + esc(url) + '</span><span class="mt">' + exp + '</span>' +
        (x.revoked ? '' : '<button class="btn ghost" data-toolact="share-copy" data-url="' + esc(url) + '">复制</button><button class="btn ghost" data-toolact="share-revoke" data-token="' + x.token + '" data-book="' + (bookId || '') + '">撤销</button>') + '</div>';
    }).join('') : '还没有分享链接';
  } catch (e) { box.textContent = '读取失败：' + e.message; }
}

function rulesText(r) {
  const p = [];
  if (!r || typeof r !== 'object') return '全部书籍';
  if (Array.isArray(r.conditions) && r.conditions.length) {
    const lab = { status: '状态', fmt: '格式', tag: '标签', q: '关键词', author: '作者', series: '系列', progress: '进度', has_cover: '有封面' };
    const txt = r.conditions.map(c => { c = c || {}; return (lab[c.field] || c.field || '') + '=' + (c.value == null ? '' : c.value); }).join(r.match === 'any' ? ' 或 ' : ' 且 ');
    return '多条件（' + (r.match === 'any' ? '任一' : '全部') + '）：' + txt;
  }
  if (r.status) p.push({reading: '在读', unread: '未读', done: '已读'}[r.status] || String(r.status));
  if (r.fmt) p.push(String(r.fmt).toUpperCase());
  if (r.tag) p.push('#' + String(r.tag));
  if (r.q) p.push('含「' + String(r.q) + '」');
  if (r.author) p.push('作者含「' + String(r.author) + '」');
  if (r.series) p.push('系列含「' + String(r.series) + '」');
  return p.join(' · ') || '全部书籍';
}
function shelfCondRow(field, value) {
  const fields = [['status', '状态（reading/unread/done）'], ['fmt', '格式（epub/txt/pdf…）'], ['progress', '进度（unread/reading/done）'], ['tag', '标签'], ['author', '作者包含'], ['series', '系列包含'], ['q', '书名/关键词'], ['has_cover', '有封面（1/0）']];
  return '<div class="shelf-cond" style="display:flex;gap:6px;margin:4px 0;flex-wrap:wrap">' +
    '<select class="sc-field sel" aria-label="条件字段" style="min-width:150px">' + fields.map(f => '<option value="' + f[0] + '"' + (f[0] === (field || 'status') ? ' selected' : '') + '>' + f[1] + '</option>').join('') + '</select>' +
    '<input class="sc-val" placeholder="值，如 reading / epub / 标签" value="' + esc(value || '') + '" style="flex:1;min-width:120px">' +
    '<button type="button" class="btn ghost" data-toolact="shelf-cond-del" style="padding:5px 9px">移除</button></div>';
}
function openShelfMgr() {
  const shelves = S.meta.shelves || [];
  modalCard('<h3>我的书架</h3><div class="v2-msg">自定义书架按多条件自动收书：可加多条条件（状态 / 格式 / 标签 / 作者 / 系列 / 关键词 / 进度 / 有无封面），并选择「全部满足」或「任一满足」。新书入库后满足条件会自动出现。</div>' +
    '<div class="v2-list" style="margin-top:10px">' + (shelves.length ? shelves.map(s => '<div class="v2-item"><span class="nm">' + esc(s.name) + '</span><span class="mt">' + (s.count != null ? fmtNum(s.count) + ' 本 · ' : '') + esc(rulesText(s.rules)) + '</span><button class="btn ghost" data-toolact="shelf-del" data-id="' + s.id + '">删除</button></div>').join('') : '<div class="v2-item"><span class="mt">还没有自定义书架</span></div>') + '</div>' +
    '<h4>新建书架</h4><div class="form-row"><label>名称</label><input id="sh-name" placeholder="如：在读轻小说"></div>' +
    '<div class="form-row"><label>条件组合</label><select id="sh-match" class="sel"><option value="all">全部满足（AND）</option><option value="any">任一满足（OR）</option></select></div>' +
    '<div id="sh-conds">' + shelfCondRow('status', '') + shelfCondRow('fmt', '') + '</div>' +
    '<div class="mrow"><button type="button" class="btn ghost" data-toolact="shelf-cond-add">+ 添加条件</button><button class="btn gold" data-toolact="shelf-save">创建书架</button></div>');
}

/* ============================================================
   设置中心（v3.1）：偏好桥接 + 分组渲染 + 搜索 + 恢复默认 + 导出/导入
============================================================ */
function resolveThemePref(t) {
  if (t === 'system') {
    try { return (window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light'; } catch (e) { return 'dark'; }
  }
  return t === 'light' ? 'light' : 'dark';
}
function normalizeThemePref(v) { return (v === 'light' || v === 'dark' || v === 'system') ? v : 'system'; }
function setThemePreference(v, doApply) {
  themePref = normalizeThemePref(v);
  try { localStorage.setItem(THEME_PREF_KEY, themePref); } catch (e) {}
  S.theme = resolveThemePref(themePref);
  try { localStorage.setItem('shuge_theme', S.theme); } catch (e) {}
  if (doApply !== false) applyTheme();
}
function applyZoomPref(z) {
  const el = document.documentElement;
  z = Math.max(90, Math.min(120, +z || 100));
  el.style.zoom = (z / 100).toFixed(3);
}
function applyMotionPref(reduce) {
  document.body.classList.toggle('reduce-motion', !!reduce);
}
function shelfPrefGet(key) {
  if (key === 'layout') return S.layout;
  if (key === 'sort') return S.sort;
  if (key === 'theme') return themePref;
  if (key === 'shelfWpOn' || key === 'shelfWpDim' || key === 'shelfWpBlur') return window.Shelf3D ? Shelf3D.getPref(key) : undefined;
  return undefined;
}
function shelfPrefSet(key, v) {
  if (key === 'layout') {
    switchLayout(v);
  } else if (key === 'sort') {
    S.sort = v; const se = $('#sort'); if (se) se.value = v;
    if (!S.q && ['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'].includes(S.view)) reloadBooks(false, renderToken);
  } else if (key === 'theme') {
    setThemePreference(v);
  } else if (key === 'shelfWpOn' || key === 'shelfWpDim' || key === 'shelfWpBlur') {
    if (window.Shelf3D) Shelf3D.setPref(key, v);
  }
}

function featureOn(key) { return SC.featureOn(key); }
function applyFeatures() {
  SC.FEATURES.forEach(function (f) {
    document.body.classList.toggle('fo-' + f.key, !SC.featureOn(f.key));
  });
  // 若当前停留在被关闭的视图，退回书架，避免空白页
  const navMap = { notes: 'sidebar_notes', stats: 'sidebar_stats', authors: 'sidebar_authors', series: 'sidebar_series', archives: 'sidebar_archives', curate: 'organizer' };
  const flag = navMap[S.view];
  if (flag && !SC.featureOn(flag)) {
    S.view = 'shelf'; S.tag = null; S.author = ''; S.series = ''; S.shelfId = null;
    resetBrowseState(); renderView(); syncSide();
  }
}
const SC_BRIDGE = {
  applyFeatures: applyFeatures,
  get: function (group, key) {
    if (group === 'reading') return R.settings[key];
    if (group === 'shelf') return shelfPrefGet(key);
    if (group === 'assistant') return !!(S.config && S.config.assistant_enabled);
    return undefined;
  },
  set: function (group, key, v) {
    if (group === 'reading') { R.settings[key] = v; saveReaderSettings(false); }
    else if (group === 'shelf') shelfPrefSet(key, v);
    else if (group === 'library' && key === 'fts') { S.config.fulltext = !!v; post('/api/config', { fulltext: !!v }).catch(() => {}); }
    else if (group === 'assistant') { /* 开关动作走下方独立按钮，避免直接写后端 */ }
  },
  apply: function (group) {
    if (group === 'reading') { applyReaderSettings({ keepAnchor: true }); }
    else if (group === 'shelf') {
      const p = SC.state.shelf;
      if (p && p.theme !== themePref) setThemePreference(p.theme);
      applyZoomPref(p.zoom); applyMotionPref(p.reduceMotion);
      const v = $('#view'); if (v) { v.dataset.density = p.density; v.dataset.cardsize = p.cardSize; }
      if (['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'].includes(S.view)) renderBooks($('#view'));
      if (window.Shelf3D) Shelf3D.applyPrefs();
    } else if (group === 'library') {
      const p = SC.state.library;
      if (S.config.fulltext !== !!p.fts) { S.config.fulltext = !!p.fts; }
    }
  },
  resetGroup: function (group) {
    if (group === 'reading') { R.settings = cleanReaderSettings({}); saveReaderSettings(false); applyReaderSettings({ keepAnchor: true }); }
    else if (group === 'shelf') {
      const wasShelf3d = S.layout === 'shelf3d';
      S.layout = 'grid'; try { localStorage.setItem('shuge_layout', 'grid'); } catch (e) {}
      S.sort = 'recent'; try { localStorage.setItem('shuge_ui', JSON.stringify({ sort: 'recent' })); } catch (e) {}
      applyZoomPref(100); applyMotionPref(false);
      setThemePreference('system');
      if (window.Shelf3D) Shelf3D.resetWallpaper();
      syncSide();
      if (wasShelf3d && !S.q && ['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'].includes(S.view)) reloadBooks(false, renderToken);
      else if (['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'].includes(S.view)) renderBooks($('#view'));
    }
  },
  resetAll: function () {
    this.resetGroup('reading'); this.resetGroup('shelf');
  },
  applyAll: function () {
    ['reading', 'shelf', 'library'].forEach(g => this.apply(g));
    this.applyFeatures();
  },
  groupPayload: function (group, vals) { return vals; }
};

/* ---------- 控件渲染 ---------- */
function scControlHtml(group, f) {
  const v = SC.get(group, f.key);
  if (f.type === 'toggle') {
    const on = !!v;
    return '<button type="button" class="sc-toggle' + (on ? ' on' : '') + '" data-scctl="toggle" data-group="' + group + '" data-key="' + f.key + '" role="switch" aria-checked="' + on + '"><span></span></button>';
  }
  if (f.type === 'seg' || f.type === 'theme') {
    const opts = f.options || [];
    if (f.type === 'theme') {
      return '<div class="opt">' + Object.keys(RTHEMES).map(k => '<button class="swatch' + (v === k ? ' on' : '') + '" data-scctl="seg" data-group="' + group + '" data-key="' + f.key + '" data-val="' + k + '" style="background:' + RTHEMES[k].sw + '" title="' + RTHEMES[k].label + '"></button>').join('') + '</div>';
    }
    return '<div class="opt">' + opts.map(o => '<button class="' + (String(v) === o[0] ? 'on' : '') + '" data-scctl="seg" data-group="' + group + '" data-key="' + f.key + '" data-val="' + o[0] + '">' + esc(o[1]) + '</button>').join('') + '</div>';
  }
  if (f.type === 'select') {
    const opts = f.options || [];
    return '<select data-scctl="select" data-group="' + group + '" data-key="' + f.key + '">' +
      opts.map(o => '<option value="' + esc(o[0]) + '"' + (String(v) === o[0] ? ' selected' : '') + '>' + esc(o[1]) + '</option>').join('') + '</select>';
  }
  if (f.type === 'slider') {
    return '<div class="sc-num"><input type="range" min="' + f.min + '" max="' + f.max + '" step="' + f.step + '" value="' + esc(v) + '" data-scctl="slider" data-group="' + group + '" data-key="' + f.key + '"><span class="sc-val">' + esc(v) + '</span></div>';
  }
  if (f.type === 'number') {
    return '<input type="number" min="' + f.min + '" max="' + f.max + '" step="' + f.step + '" value="' + esc(v) + '" data-scctl="number" data-group="' + group + '" data-key="' + f.key + '">';
  }
  if (f.type === 'color') {
    return '<div class="sc-num"><input type="color" value="' + (v || '#f4efe4') + '" data-scctl="color" data-group="' + group + '" data-key="' + f.key + '"><button type="button" class="btn ghost" data-scctl="colorclear" data-group="' + group + '" data-key="' + f.key + '">清除</button></div>';
  }
  return '';
}
function scItemHtml(group, f) {
  const mod = SC.isModified(group, f.key);
  return '<div class="sc-item' + (f.advanced ? ' sc-adv' : '') + '" data-group="' + group + '" data-key="' + f.key + '">' +
    '<div class="sc-it-main"><div class="sc-it-label">' + esc(f.label) + '<span class="sc-mod' + (mod ? '' : ' off') + '">已修改</span></div>' +
    '<div class="sc-it-desc">' + esc(f.desc) + '</div></div>' +
    '<div class="sc-it-ctl">' + scControlHtml(group, f) + '</div></div>';
}

/* ---------- 既有（后端对接）区块，按分组嵌入设置中心 ---------- */
function scLegacyHtml(group) {
  const a = S.auth || {};
  if (group === 'network') {
    let h = '<div class="sc-legacy" data-feature="lan_share"><h4>共享状态与接入</h4><div id="set-lan" class="lan-box">正在读取本机 / 局域网诊断…</div>';
    if (!a.share_mode) {
      h += '<div class="v2-msg" style="margin-top:8px">开启后只允许<b>同一 Wi-Fi / 局域网内</b>的设备访问（需要登录，支持访客只读）。星流书阁不连互联网、不做端口映射，公网 IP 请求一律拒绝；需要重启程序生效。</div>' +
        '<div class="form-row" style="margin-top:8px"><label>管理员</label><input id="set-sh-user" placeholder="用户名（≤32字）" value="admin"><input id="set-sh-pass" type="password" placeholder="密码（至少4位）"><button class="btn gold" data-toolact="share-enable">开启局域网共享</button></div>';
    }
    h += '<div class="v2-msg" id="set-share-msg"></div></div>';
    return h;
  }
  if (group === 'assistant') {
    let h = '<div class="sc-legacy" data-feature="assistant"><h4>本机豆包（自动化整理）</h4>' +
      '<div class="v2-msg">仅在本机回环调用，令牌存在本机 data 目录，不上传互联网。默认只读；开启后允许低风险整理，每批可撤销。</div>' +
      '<div class="mrow" style="margin-top:8px"><button class="btn" data-toolact="assistant-toggle">' + ((S.config && S.config.assistant_enabled) ? '关闭写操作（回到只读）' : '开启允许本机豆包整理书库') + '</button>' +
      '<button class="btn ghost" data-toolact="assistant-token-reveal">显示本机令牌</button>' +
      '<button class="btn ghost" data-toolact="assistant-token-reset">重置令牌</button></div>' +
      '<div class="hint" style="margin:4px 0 0" id="set-ai-token"></div><div class="v2-msg" id="set-ai-msg"></div>' +
      '<h4>操作记录</h4><div class="mrow"><button class="btn ghost" data-toolact="audit-open">查看最近操作记录</button><button class="btn ghost" data-toolact="logs-view">运行日志</button></div>';
    if (a.share_mode && a.user && a.user.role === 'admin') {
      h += '<h4>用户管理</h4><div id="set-users" class="v2-list">正在加载…</div>' +
        '<div class="form-row" style="margin-top:8px"><label>新增用户</label><input id="set-u-name" placeholder="用户名"><input id="set-u-pass" type="password" placeholder="密码（≥4位）"><select id="set-u-role"><option value="user">普通用户</option><option value="guest">访客（只读）</option><option value="admin">管理员</option></select><button class="btn" data-toolact="user-add">添加</button></div>';
    }
    h += '</div>';
    return h;
  }
  if (group === 'library') {
    return '<div class="sc-legacy"><h4>全文索引</h4><div class="v2-msg" id="set-idx">正在读取索引占用…</div>' +
      '<div class="mrow"><button class="btn" data-toolact="fts-rebuild">重建全文索引</button><button class="btn ghost" data-toolact="fts-clear">释放索引空间</button></div>' +
      '<div class="hint" style="margin:0 0 8px">全文索引单独存放，不占书库备份体积；释放后暂时搜不到正文，重新整理书库或重建索引即可恢复。</div>' +
      '<h4>缓存与清理</h4>' +
      '<div class="mrow"><button class="btn ghost" data-toolact="ledger-refresh">刷新空间账本</button><button class="btn" data-toolact="trash-empty-safe">空回收站（可撤销）</button><button class="btn ghost" data-toolact="cache-trash">彻底清理回收站（不可恢复）</button>' + helpAnchor('备份') + '</div>' +
      '<div class="v2-msg" id="set-ledger" style="margin:4px 0 6px">正在读取空间占用…</div>' +
      '<div id="set-ledger-list" class="v2-list"></div><div id="set-ledger-jobs"></div>' +
      '<div class="hint" style="margin:0 0 8px">空间账本只读统计各目录占用；「空回收站（可撤销）」会把回收站文件暂存到 data/trash_hold，可随时一键恢复，不会永久删除。真正彻底清理仍走旧入口并需二次确认。</div>' +
      '<div data-feature="auto_backup"><h4>备份</h4><div class="v2-msg">备份包含：数据库（进度/标签/批注/设置/用户/读后记）、封面缓存、配置、密码字典；不含书籍原文件。</div>' +
      '<div class="mrow"><button class="btn" data-toolact="backup-create">立即创建完整备份</button>' + helpAnchor('备份') + '</div>' +
      '<div id="set-baks" class="v2-list">正在加载…</div><div class="v2-msg" id="set-bak-msg"></div></div></div>';
  }
  if (group === 'shelf') {
    return '<div class="sc-legacy" id="s3d-wp-legacy"><h4>书架背景壁纸</h4>' +
      '<div class="v2-msg">仅读取本机图片，不上传、不联网；图片压缩后存入本机浏览器存储，刷新后自动恢复。SVG / HTML 与伪装扩展名的文本一律拒绝。</div>' +
      '<div class="s3d-wp-row"><div class="s3d-thumb" id="s3d-wp-thumb"></div>' +
      '<div style="flex:1"><div id="s3d-wp-status" style="font-size:15px;color:var(--tx2)">未设置</div>' +
      '<div class="v2-msg" style="margin-top:4px">关闭开关会保留已存图片，再次开启即可恢复；「恢复默认」会删除本机已存壁纸。</div></div></div>' +
      '<div class="s3d-wp-actions">' +
      '<button class="btn" id="s3d-wp-pick" type="button">选择本机图片</button>' +
      '<button class="btn ghost" id="s3d-wp-reset" type="button">恢复默认</button>' +
      '</div>' +
      '<input type="file" id="s3d-wp-file" accept="image/jpeg,image/png,image/webp,image/gif" style="display:none">' +
      '<div class="s3d-wp-error" id="s3d-wp-error" role="alert"></div></div>';
  }
  return '';
}

function featItemHtml(f) {
  const on = SC.featureOn(f.key);
  return '<div class="sc-item" data-feat="' + f.key + '">' +
    '<div class="sc-it-main"><div class="sc-it-label">' + esc(f.label) + '<span class="sc-mod' + (on ? ' off' : '') + '">已关闭</span></div>' +
    '<div class="sc-it-desc">' + esc(f.desc) + '</div></div>' +
    '<div class="sc-it-ctl"><button type="button" class="sc-toggle' + (on ? ' on' : '') + '" data-scfeat="' + f.key + '" role="switch" aria-checked="' + on + '"><span></span></button></div></div>';
}
function featureSectionHtml() {
  let h = '<section class="sc-group" data-group="features">' +
    '<header class="sc-group-h"><div class="sc-gh-main"><b>功能开关</b><div class="sc-gh-desc">' + esc(SC_GROUP_DESCS.features) + '</div></div>' +
    '<div class="sc-gh-right"><span class="sc-gmod" data-gmod="features"></span><button type="button" class="btn ghost" id="sc-feat-on">全部开启</button></div></header>';
  SC.FEATURE_SECS.forEach(sec => {
    const items = SC.FEATURES.filter(f => f.sec === sec);
    if (!items.length) return;
    h += '<div class="sc-leg-sec">' + esc(sec) + '</div><div class="sc-items">' + items.map(featItemHtml).join('') + '</div>';
  });
  return h + '</section>';
}
const SC_GROUP_DESCS = {
  reading: '字体、排版、主题与翻页手感',
  shelf: '书架外观、立体书架、书架壁纸、卡片密度、缩放与动效',
  library: '入库、扫描、全文索引与备份',
  network: '局域网共享、手机接入与账号',
  assistant: '本机豆包自动化、令牌与审计',
  features: '按需关闭不常用的模块；关闭后入口、按钮、快捷键与菜单一起隐藏，数据保留不删。核心阅读、书库管理、备份与安全能力不可关闭'
};
const SC_LEGACY_HAY = {
  library: '全文索引 重建 释放 缓存 清理 回收站 备份 恢复 快照 自动备份',
  network: '局域网 共享 手机 二维码 端口 登录 用户 管理员 访客 公网',
  assistant: '豆包 自动化 令牌 审计 日志 用户管理 写操作 只读 运行日志'
};
function curScGroup() {
  const g = S.scGroup || 'reading';
  return (SC.GROUPS.indexOf(g) >= 0 || g === 'features') ? g : 'reading';
}
function renderSettingsCenter() {
  const groups = SC.search('');
  const active = curScGroup();
  let body = '';
  groups.forEach(g => {
    const basics = g.items.filter(x => !x.advanced);
    const adv = g.items.filter(x => x.advanced);
    const desc = SC_GROUP_DESCS[g.group] || '';
    body += '<section class="sc-group" data-group="' + g.group + '">' +
      '<header class="sc-group-h"><div class="sc-gh-main"><b>' + esc(SC.GROUP_TITLES[g.group]) + '</b>' +
      (desc ? '<div class="sc-gh-desc">' + esc(desc) + '</div>' : '') + '</div>' +
      '<div class="sc-gh-right"><span class="sc-gmod" data-gmod="' + g.group + '"></span>' +
      ((SC.SCHEMA[g.group] || []).length ? '<button type="button" class="btn ghost sc-grp-reset" data-group="' + g.group + '">恢复默认</button>' : '') + '</div></header>' +
      '<div class="sc-items">' + basics.map(f => scItemHtml(g.group, f)).join('') + '</div>' +
      (adv.length ? '<details class="sc-more"><summary>更多选项</summary><div class="sc-items">' + adv.map(f => scItemHtml(g.group, f)).join('') + '</div></details>' : '') +
      scLegacyHtml(g.group) + '</section>';
  });
  body += featureSectionHtml();
  const navItems = SC.GROUPS.map(g => '<button type="button" class="sc-nav-item' + (g === active ? ' on' : '') + '" data-scnav="' + g + '"><span class="sc-nav-label">' + esc(SC.GROUP_TITLES[g]) + '</span><span class="sc-nav-count" data-navcount="' + g + '"></span></button>').join('') +
    '<button type="button" class="sc-nav-item' + (active === 'features' ? ' on' : '') + '" data-scnav="features"><span class="sc-nav-label">功能开关</span><span class="sc-nav-count" data-navcount="features"></span></button>';
  const html =
    '<div class="sc-head"><b>设置</b><span>改完立即生效 · 只保存在本机</span><span class="sc-saved" id="sc-saved" role="status" aria-live="polite"></span></div>' +
    '<div class="sc-wrap"><nav class="sc-nav" id="sc-nav" aria-label="设置分类">' + navItems + '</nav><div class="sc-body">' +
      '<div class="sc-toolbar"><div class="sc-search-wrap"><input id="sc-search" type="search" placeholder="搜索设置：字号、主题、备份" autocomplete="off" aria-label="搜索设置" aria-keyshortcuts="/"><button type="button" class="sc-search-clear" id="sc-search-clear" aria-label="清除搜索" hidden>✕</button></div>' +
      '<span class="sc-tb-btns"><button type="button" class="btn ghost" id="sc-export">导出设置</button>' +
      '<button type="button" class="btn ghost" id="sc-import">导入设置</button>' +
      '<button type="button" class="btn ghost" id="sc-reset-all">全部恢复默认</button></span></div>' +
      '<div class="sc-search-meta" id="sc-search-meta" hidden><span id="sc-search-count"></span><button type="button" class="btn ghost" id="sc-search-clear2">清除搜索</button></div>' +
      '<div class="sc-groups" id="sc-groups">' + body +
      '<div class="sc-empty" id="sc-empty" hidden><b>没有找到相关设置</b><span>换个关键词试试，比如“字号”“主题”“备份”</span><button type="button" class="btn ghost" id="sc-empty-clear">清除搜索</button></div></div>' +
      '<div class="v2-msg sc-foot-note">星流书阁 ' + esc(S.version || '') + ' · 星流引擎 STELLA · 本地优先 · 完全离线 · 零遥测。所有数据保存在程序 data 文件夹；仅私网地址可访问，公网来源请求返回 403，不主动向外连接。</div>' +
    '</div></div>' +
    '<input type="file" id="sc-import-file" accept="application/json,.json" style="display:none">';
  modalCard(html, 'sc-card');
  const a = S.auth || {};
  if (a.share_mode && a.user && a.user.role === 'admin') loadUsersIntoModal();
  loadBackupsIntoModal(); loadLanInfoIntoModal(); loadIndexInfoIntoModal(); loadLedgerIntoModal();
  S.scQuery = '';
  scFilter('');
  refreshScBadges();
  if (window.Shelf3D) Shelf3D.bindSettingsLegacy($('#modal'));
}

function scGroupModCount(group) {
  if (group === 'features') return SC.FEATURES.filter(f => !SC.featureOn(f.key)).length;
  return (SC.SCHEMA[group] || []).filter(f => SC.isModified(group, f.key)).length;
}
let scSavedTimer = null;
function flashScSaved(txt) {
  const el = $('#sc-saved'); if (!el) return;
  el.textContent = txt || '已保存';
  el.classList.add('show');
  clearTimeout(scSavedTimer);
  scSavedTimer = setTimeout(() => { el.classList.remove('show'); }, 1500);
}
function refreshScBadges() {
  $$('#sc-groups .sc-item').forEach(el => {
    if (el.dataset.feat) return;
    const g = el.dataset.group, k = el.dataset.key;
    const mod = SC.isModified(g, k);
    const b = el.querySelector('.sc-mod'); if (b) b.classList.toggle('off', !mod);
  });
  $$('[data-navcount]').forEach(el => {
    const g = el.dataset.navcount, n = scGroupModCount(g);
    el.textContent = '';
    el.title = n ? (g === 'features' ? '已关闭 ' + n + ' 项' : '已修改 ' + n + ' 项') : '';
    el.classList.toggle('has-mod', n > 0);
    el.classList.toggle('warn', g === 'features' && n > 0);
  });
  $$('[data-gmod]').forEach(el => {
    const g = el.dataset.gmod, n = scGroupModCount(g);
    el.textContent = n ? (g === 'features' ? '已关闭 ' + n + ' 项' : '已修改 ' + n + ' 项') : '';
    const reset = el.parentElement && el.parentElement.querySelector('.sc-grp-reset');
    if (reset) {
      reset.disabled = n === 0;
      reset.title = n ? '恢复本组默认设置' : '当前已是默认设置';
    }
  });
  const featAll = $('#sc-feat-on');
  if (featAll) {
    const off = scGroupModCount('features');
    featAll.disabled = off === 0;
    featAll.title = off ? '开启全部功能开关' : '所有功能均已开启';
  }
}
function scControlClick(ctl) {
  const g = ctl.dataset.group, k = ctl.dataset.key, type = ctl.dataset.scctl;
  if (type === 'toggle') {
    const cur = !!SC.get(g, k), next = !cur;
    SC.set(g, k, next);
    ctl.classList.toggle('on', next); ctl.setAttribute('aria-checked', String(next));
    refreshScBadges(); flashScSaved();
  } else if (type === 'seg' || type === 'theme') {
    SC.set(g, k, ctl.dataset.val);
    const wrap = ctl.closest('.opt');
    if (wrap) wrap.querySelectorAll('button').forEach(b => b.classList.toggle('on', b === ctl));
    refreshScBadges(); flashScSaved();
  }
}

function scFilter(q) {
  q = String(q || '').trim().toLowerCase();
  S.scQuery = q;
  const active = curScGroup();
  let total = 0;
  $$('#sc-groups .sc-group').forEach(grp => {
    const g = grp.dataset.group;
    let hits = 0;
    grp.querySelectorAll('.sc-item').forEach(it => {
      let f = null, hay = '';
      if (it.dataset.feat) {
        f = SC.FEATURES.find(x => x.key === it.dataset.feat);
        hay = f ? (f.label + ' ' + f.desc + ' ' + (f.keywords || '')).toLowerCase() : '';
      } else {
        const sch = SC.SCHEMA[g];
        f = sch ? sch.find(x => x.key === it.dataset.key) : null;
        const extra = f && f.options ? f.options.map(o => Array.isArray(o) ? o[1] : o).join(' ') : '';
        hay = f ? (f.label + ' ' + f.desc + ' ' + (f.keywords || '') + ' ' + extra).toLowerCase() : '';
      }
      const show = !q || hay.indexOf(q) >= 0;
      it.style.display = show ? '' : 'none';
      if (show) hits++;
    });
    grp.querySelectorAll('.sc-leg-sec').forEach(h => {
      const box = h.nextElementSibling;
      const has = !!(box && Array.from(box.querySelectorAll('.sc-item')).some(x => x.style.display !== 'none'));
      h.style.display = (!q || has) ? '' : 'none';
    });
    grp.querySelectorAll('.sc-items').forEach(box => {
      const has = Array.from(box.children).some(ch => ch.classList.contains('sc-item') && ch.style.display !== 'none');
      box.style.display = (!q || has) ? '' : 'none';
    });
    const more = grp.querySelector('.sc-more');
    if (more) {
      const advHas = Array.from(more.querySelectorAll('.sc-item')).some(x => x.style.display !== 'none');
      more.style.display = (!q || advHas) ? '' : 'none';
      more.open = !!(q && advHas);
    }
    const legacy = grp.querySelector('.sc-legacy');
    if (legacy) {
      const lh = SC_LEGACY_HAY[g] || '';
      const legacyHit = !q || lh.indexOf(q) >= 0 || hits > 0;
      legacy.style.display = legacyHit ? '' : 'none';
      if (q && legacyHit && hits === 0) hits = 1;
    }
    if (q) {
      grp.style.display = hits ? '' : 'none';
      if (hits) total += hits;
    } else {
      grp.style.display = g === active ? '' : 'none';
    }
  });
  const hasQ = !!q;
  const meta = $('#sc-search-meta'); if (meta) meta.hidden = !hasQ;
  const cnt = $('#sc-search-count'); if (cnt) cnt.textContent = hasQ ? (total ? '找到 ' + total + ' 项相关设置' : '没有找到相关设置') : '';
  const empty = $('#sc-empty'); if (empty) empty.hidden = !(hasQ && total === 0);
  const clr = $('#sc-search-clear'); if (clr) clr.hidden = !hasQ;
  const clr2 = $('#sc-search-clear2'); if (clr2) clr2.style.display = hasQ ? '' : 'none';
  $$('#sc-nav .sc-nav-item').forEach(x => x.classList.toggle('on', !hasQ && x.dataset.scnav === active));
}

async function scExportPrefs() {
  try {
    const data = SC.buildExport();
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = 'xingliu-prefs.json'; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 800);
    toast('设置已导出（不含令牌与路径）');
  } catch (e) { toast('导出失败：' + (e.message || '未知错误')); }
}
function scImportPrefsFile(file) {
  if (!file) return;
  const reader = new FileReader();
  reader.onload = async () => {
    let obj = null;
    try { obj = JSON.parse(String(reader.result || '')); } catch (e) { toast('导入失败：文件不是有效的 JSON（已保留当前设置）'); return; }
    try {
      await SC.applyImport(obj);
      toast('设置已导入并应用');
      renderSettingsCenter(); flashScSaved('已导入并应用');
    } catch (e) {
      const errs = (e && e.errors) || [(e && e.message) || '导入失败'];
      toast('导入被拒绝：' + errs.join('；') + '（当前设置未改动）');
    }
  };
  reader.onerror = () => toast('读取文件失败（当前设置未改动）');
  reader.readAsText(file);
}

async function openSettings() { renderSettingsCenter(); }

function build_lan_info_note(r) {
  return '<div class="hint" style="margin:4px 0 0">手机/平板与电脑连同一个 Wi-Fi 后，在浏览器打开上面的「局域网」地址即可；也可以点下方按钮生成二维码，手机扫码直接接入。完全离线，不经过互联网。若打不开，请在 Windows 防火墙允许「专用网络」访问星流书阁。</div>' +
    '<div class="hint" style="margin:4px 0 0">没有路由器时：优先在 Windows「设置 → 网络和 Internet → 移动热点」打开<b>电脑移动热点</b>，让手机连接后刷新本页；也可以让手机开热点、电脑连接手机热点，再刷新本页。地址列表会优先显示「电脑移动热点」；手机连上热点后若提示“无法访问互联网”，选择保持连接即可。</div>';
}
function idxFmtSize(n) { n = +n || 0; if (n >= 1073741824) return (n / 1073741824).toFixed(2) + ' GB'; if (n >= 1048576) return (n / 1048576).toFixed(1) + ' MB'; if (n >= 1024) return Math.round(n / 1024) + ' KB'; return n + ' B'; }
async function loadIndexInfoIntoModal() {
  const box = $('#set-idx'); if (!box) return;
  try {
    const d = await api('/api/fts/status');
    const running = d.running ? (' · 正在整理 ' + (d.done || 0) + ' / ' + (d.total || 0)) : '';
    box.innerHTML = '全文索引占用：<b>' + idxFmtSize(d.db_bytes) + '</b>（已索引 ' + (d.indexed_books || 0) + ' 本，待索引 ' + (d.pending_books || 0) + ' 本）<br>书库本身（不含索引）：' + idxFmtSize(d.main_db_bytes) + running;
  } catch (e) { box.textContent = '暂时读不到索引占用：' + (e.human || e.message); }
}
async function loadLanInfoIntoModal() {
  const box = $('#set-lan'); if (!box) return;
  try {
    const r = await api('/api/lan/info');
    S.lanInfo = r;
    const urls = r.lan_urls || [];
    const cands = Array.isArray(r.lan_candidates) ? r.lan_candidates : [];
    const candMap = {};
    cands.forEach(function (c) { if (c && c.url) candMap[c.url] = c; });
    const lanLabel = function (u) { return (candMap[u] && candMap[u].label) || '局域网'; };
    const canPair = !!(r.share_mode && r.user_role !== 'guest');
    let pairHtml = '';
    if (r.share_mode && S.auth && S.auth.user && S.auth.user.role === 'admin') {
      if (r.pair_ready) {
        pairHtml = '<div class="mrow" style="margin-top:9px"><button class="btn gold" data-toolact="pair-open">手机扫码接入（二维码免密登录）</button><span class="hint" style="margin:0">手机和电脑连同一个 Wi-Fi，扫一下二维码即可打开星流书阁；5 分钟有效、仅能使用一次</span></div>';
      } else if (urls.length) {
        pairHtml = '<div class="hint" style="margin:6px 0 0;color:var(--gold2)">局域网共享刚开启但当前只监听本机地址：请重启星流书阁后再点「手机扫码接入」。</div>';
      } else {
        pairHtml = '<div class="hint" style="margin:6px 0 0;color:var(--gold2)">未检测到局域网 IP，暂时无法扫码接入：请确认电脑已连接 Wi-Fi / 路由器。</div>';
      }
    }
    box.innerHTML = '<div class="hint" style="margin:2px 0 6px">网络策略：' + esc(r.policy || '仅本机与私网局域网，禁止外网') + ' · ' + (r.share_mode ? '局域网共享已开启' : '当前仅本机可访问（其他设备连不上）') + '</div>' +
      '<div class="lan-row"><span class="lan-tag">本机</span><code>' + esc(r.local_url || '') + '</code><button class="btn ghost" data-toolact="copy-url" data-url="' + esc(r.local_url || '') + '">复制</button></div>' +
      (urls.length ? urls.map(u => '<div class="lan-row"><span class="lan-tag">' + esc(lanLabel(u)) + '</span><code>' + esc(u) + '</code><button class="btn ghost" data-toolact="copy-url" data-url="' + esc(u) + '">复制</button></div>').join('')
        : '<div class="hint" style="margin:2px 0">未检测到局域网 IP：请确认这台电脑开着移动热点，或连着同一 Wi-Fi / 手机热点；开启共享后可用上面的局域网地址访问。</div>') +
      ((r.share_mode && urls.length) ? build_lan_info_note(r) : '') + pairHtml;
  } catch (e) { box.textContent = '局域网诊断读取失败：' + e.message; }
}

/* ---------- 局域网扫码接入（一次性 5 分钟 token，完全离线） ---------- */
function _pairStopTimers() {
  if (S.pairTimer) { clearInterval(S.pairTimer); S.pairTimer = null; }
  if (S.pairPoll) { clearInterval(S.pairPoll); S.pairPoll = null; }
}
function _pairRelease() {
  _pairStopTimers();
  S.pairUi = false;
  S.pairReqSeq = (S.pairReqSeq || 0) + 1;
  const p = S.pair; S.pair = null;
  if (p && p.token && !p.claimed) {
    try {
      fetch('/api/pair/revoke', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': S.csrf || '' }, body: JSON.stringify({ token: p.token }), keepalive: true }).catch(() => {});
    } catch (e) {}
  }
}
async function openPairModal() {
  _pairRelease();
  modalCard('<h3>手机扫码接入星流书阁</h3>' +
    '<div class="v2-msg">手机和电脑连接<b>同一个 Wi-Fi / 局域网</b>，用手机相机或浏览器扫描下方二维码即可自动登录并打开星流书阁，不需要在手机上输入地址和密码。<b>不经过互联网</b>；二维码含一次性接入凭证，5 分钟内有效、只能使用一次，请勿截图发给别人。</div>' +
    '<div class="pair-grid">' +
      '<div class="pair-qr" id="pair-qr" aria-live="polite"><div class="hint" style="padding:16px">正在生成二维码…</div></div>' +
      '<div class="pair-side">' +
        '<div class="form-row"><label>接入身份</label><select id="pair-role" class="sel" aria-label="接入身份"><option value="admin">我的设备（管理员）</option><option value="guest">访客（只读）</option></select></div>' +
        '<div class="form-row"><label>局域网地址</label><select id="pair-base" class="sel" aria-label="局域网地址"><option value="">自动</option></select></div>' +
        '<div class="pair-timer" id="pair-timer">等待生成…</div>' +
        '<div class="pair-status" id="pair-status">请稍候…</div>' +
        '<div class="lan-row"><code id="pair-url" style="flex:1;word-break:break-all;font-size:11px"></code><button class="btn ghost" data-toolact="pair-copy">复制链接</button></div>' +
        '<div class="mrow"><button class="btn" data-toolact="pair-refresh">刷新二维码</button><button class="btn ghost" data-toolact="pair-close">关闭</button></div>' +
        '<div class="hint" style="margin:2px 0 0">手机扫码后，星流书阁只在本机为这台设备创建登录会话；访客只能阅读，不能修改书库。二维码过期或接入成功后会自动失效。</div>' +
      '</div>' +
    '</div>');
  S.pairUi = true;
  let info = {};
  try { info = await api('/api/lan/info'); } catch (e) {}
  if (!S.pairUi || !$('#modal').classList.contains('on')) return;
  S.lanInfo = info;
  if (!document.querySelector('#pair-qr')) return;
  if (!info.pair_ready) {
    const qr = $('#pair-qr'); if (qr) qr.innerHTML = '<div class="hint" style="padding:16px;text-align:center">暂时无法生成二维码</div>';
    const st = $('#pair-status'); if (st) st.innerHTML = (!info.share_mode ? '当前未开启局域网共享。请先开启共享并重启星流书阁。' : (info.lan_urls && info.lan_urls.length ? '局域网监听尚未生效：请重启星流书阁后再来生成二维码。' : '未检测到局域网 IP：请确认电脑已连接 Wi-Fi / 路由器。')) + '<br><button class="btn ghost" data-toolact="pair-settings" style="margin-top:8px">返回设置</button>';
    const tm = $('#pair-timer'); if (tm) tm.textContent = '未生成';
    return;
  }
  const baseSel = $('#pair-base');
  const cands = Array.isArray(info.lan_candidates) ? info.lan_candidates : [];
  if (baseSel) baseSel.innerHTML = (cands.length ? cands.map(c => '<option value="' + esc(c.url) + '">' + esc((c.label || '局域网') + ' · ' + c.url) + '</option>').join('')
    : ((info.lan_urls || []).map(u => '<option value="' + esc(u) + '">' + esc(u) + '</option>').join('') || '<option value="">自动</option>'));
  const roleSel = $('#pair-role'); if (roleSel) roleSel.onchange = () => refreshPair();
  if (baseSel) baseSel.onchange = () => refreshPair();
  await refreshPair();
}
async function refreshPair() {
  if (!S.pairUi || !document.querySelector('#pair-role')) return;
  _pairRelease();
  S.pairUi = true;
  const roleEl = $('#pair-role'); const baseEl = $('#pair-base');
  const role = roleEl ? roleEl.value : 'admin';
  const base = baseEl ? baseEl.value : '';
  const qr = $('#pair-qr'), st = $('#pair-status'), tm = $('#pair-timer'), urlEl = $('#pair-url');
  if (qr) qr.innerHTML = '<div class="hint" style="padding:16px;text-align:center">正在生成二维码…</div>';
  if (st) { st.className = 'pair-status'; st.textContent = '正在生成一次性二维码…'; }
  if (tm) tm.textContent = '有效期 05:00';
  if (urlEl) urlEl.textContent = '';
  const reqSeq = (S.pairReqSeq = (S.pairReqSeq || 0) + 1);
  try {
    const r = await post('/api/pair/create', { role, base_url: base });
    if (reqSeq !== S.pairReqSeq || !S.pairUi || !document.querySelector('#pair-role')) {
      if (r && r.token && !r.error) { try { fetch('/api/pair/revoke', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': S.csrf || '' }, body: JSON.stringify({ token: r.token }), keepalive: true }).catch(() => {}); } catch (e) {} }
      return;
    }
    if (r.error) {
      if (qr) qr.innerHTML = '<div class="hint" style="padding:16px;text-align:center">无法生成二维码</div>';
      if (st) { st.className = 'pair-status err'; st.textContent = r.error; }
      return;
    }
    S.pair = { token: r.token, url: r.url, role: r.role, role_label: r.role_label, target_user: r.target_user, claimed: false, expiresAt: Date.now() + (r.expires_in || 300) * 1000, qr_svg: r.qr_svg };
    if (qr) qr.innerHTML = r.qr_svg;
    if (urlEl) urlEl.textContent = r.url;
    if (baseEl) {
      if (!baseEl.options.length && r.lan_urls) baseEl.innerHTML = r.lan_urls.map(u => '<option value="' + esc(u) + '">' + esc(u) + '</option>').join('');
      if (r.base_url && Array.from(baseEl.options).some(o => o.value === r.base_url)) baseEl.value = r.base_url;
    }
    if (st) { st.className = 'pair-status'; st.textContent = '等待手机扫码（' + (r.role === 'guest' ? '访客只读' : '管理员') + '）…'; }
    const tick = () => {
      if (!S.pair || S.pair.claimed) return;
      const left = Math.max(0, Math.round((S.pair.expiresAt - Date.now()) / 1000));
      const t = $('#pair-timer'); if (t) t.textContent = '有效期 ' + String(Math.floor(left / 60)).padStart(2, '0') + ':' + String(left % 60).padStart(2, '0') + '（仅本机 / 同一 Wi-Fi）';
      if (left <= 0 && S.pair && !S.pair.claimed) { S.pair.expired = true; const s = $('#pair-status'); if (s) { s.className = 'pair-status err'; s.textContent = '二维码已过期，请点「刷新二维码」重新生成。'; } }
    };
    tick(); S.pairTimer = setInterval(tick, 500);
    S.pairPoll = setInterval(async () => {
      if (!S.pair || S.pair.claimed || !document.querySelector('#pair-role')) { _pairStopTimers(); return; }
      try {
        const s = await api('/api/pair/status?t=' + encodeURIComponent(S.pair.token));
        if (!S.pair || S.pair.claimed) return;
        if (s.state === 'claimed') {
          S.pair.claimed = true; _pairStopTimers();
          const statusEl = $('#pair-status');
          if (statusEl) { statusEl.className = 'pair-status ok'; statusEl.innerHTML = '✓ 手机已接入成功！<br><span style="color:var(--tx2);font-size:12px">已为手机创建登录会话；如果手机还没进入书架，重新扫刷新后的二维码即可。</span>'; }
          const qrBox = $('#pair-qr'); if (qrBox) qrBox.classList.add('claimed');
          toast('手机已扫码接入星流书阁');
        } else if (s.state === 'expired' || s.state === 'missing' || s.state === 'revoked') {
          const statusEl = $('#pair-status');
          if (statusEl && !S.pair.expired) { statusEl.className = 'pair-status err'; statusEl.textContent = '二维码已失效，请点「刷新二维码」重新生成。'; }
        }
      } catch (e) {}
    }, 1500);
  } catch (e) {
    if (qr) qr.innerHTML = '<div class="hint" style="padding:16px;text-align:center">无法生成二维码</div>';
    if (st) { st.className = 'pair-status err'; st.textContent = '生成失败：' + e.message; }
  }
}
async function loadUsersIntoModal() {
  const box = $('#set-users'); if (!box) return;
  try {
    const d = await api('/api/users');
    box.innerHTML = (d.users || []).map(u => '<div class="v2-item"><span class="nm">' + esc(u.username) + ' <span class="mt">#' + u.id + '</span></span><span class="mt">' + roleLabel(u.role) + '</span>' +
      (u.id === 1 ? '' : '<button class="btn ghost" data-toolact="user-reset" data-id="' + u.id + '">重置密码</button><button class="btn ghost" data-toolact="user-del" data-id="' + u.id + '">删除</button>') + '</div>').join('') || '暂无用户';
  } catch (e) { box.textContent = '读取失败：' + e.message; }
}
async function loadLedgerIntoModal() {
  const box = $('#set-ledger'), list = $('#set-ledger-list'), jobsEl = $('#set-ledger-jobs');
  if (!box || !list) return;
  if (!(S.auth && S.auth.user && S.auth.user.role === 'admin')) {
    box.textContent = '空间账本和回收站清空仅管理员可用';
    list.innerHTML = ''; if (jobsEl) jobsEl.innerHTML = ''; return;
  }
  try {
    const d = await api('/api/iteration/storage/ledger');
    box.textContent = '总计占用 ' + fmtSize(d.total_bytes || 0) + '（只读统计，不自动清理）';
    list.innerHTML = (d.items || []).map(x => '<div class="v2-item"><span class="nm">' + (x.protected ? '🔒 ' : '') + esc(x.label || x.key) + ' <span class="hint" style="margin:0">' + esc(x.note || '') + '</span></span><span class="mt">' + fmtSize(x.bytes || 0) + ' · ' + fmtNum(x.files || 0) + ' 个文件</span></div>').join('');
    const jobs = (d.jobs || []).filter(j => j.kind === 'trash_empty');
    if (jobsEl) jobsEl.innerHTML = jobs.length ? '<div class="hint" style="margin:6px 0 0">可撤销的清空记录：</div>' + jobs.map(j => '<div class="v2-item"><span class="nm">' + esc(j.summary || '') + ' <span class="hint" style="margin:0">' + esc(fmtFullDate(j.ts)) + '</span></span>' + ((j.undoable && !j.undone) ? '<button class="btn ghost" data-toolact="trash-undo" data-id="' + esc(j.id) + '">撤销恢复</button>' : '<span class="hint" style="margin:0">' + (j.undone ? '已撤销' : '') + '</span>') + '</div>').join('') : '';
  } catch (e) {
    box.textContent = '空间账本读取失败：' + e.message;
    list.innerHTML = ''; if (jobsEl) jobsEl.innerHTML = '';
  }
}

async function loadBackupsIntoModal() {
  const box = $('#set-baks'); if (!box) return;
  try {
    const d = await api('/api/backups');
    const full = d.full || [];
    box.innerHTML = full.length ? full.slice(0, 12).map(x => '<div class="v2-item"><span class="nm">' + (x.daily ? '<span class="dbadge">每日自动</span> ' : '') + esc(x.name) + '</span><span class="mt">' + fmtSize(x.size) + ' · ' + esc(x.mtime_str || fmtFullDate(x.mtime)) + '</span>' +
      '<button class="btn ghost" data-toolact="backup-download" data-name="' + esc(x.name) + '">下载</button><button class="btn ghost" data-toolact="backup-restore" data-name="' + esc(x.name) + '">先校验再恢复</button></div>').join('') : '还没有完整备份（点上方「立即创建完整备份」）';
  } catch (e) { box.textContent = '读取失败：' + e.message; }
}

async function modalToolAction(act, el) {
  const mt = S.modalTool || {};
  try {
    if (act === 'close') return closeModal();
    if (act === 'alias-save') {
      const alias = ($('#alias-alias') && $('#alias-alias').value || '').trim();
      const main = ($('#alias-main') && $('#alias-main').value || '').trim();
      if (!alias || !main) { toast('请填写别名和主作者名'); return; }
      const r = await post('/api/iteration/aliases', { alias, main });
      if (r && r.error) { toast(r.error); return; }
      toast('已合并：' + alias + ' → ' + (r.main || main));
      await openAuthorAliasModal();
      try { await refreshData(true); if (S.view === 'authors' || S.view === 'author') renderView(true); } catch (e) {}
      return;
    }
    if (act === 'alias-del') {
      const alias = el && el.dataset && el.dataset.v || '';
      if (!alias) return;
      if (!confirm('撤销「' + alias + '」的作者别名合并？')) return;
      try {
        const r = await post('/api/iteration/aliases/delete', { alias });
        if (r && r.error) { toast(r.error); return; }
        toast('已撤销别名合并');
        await openAuthorAliasModal();
        await refreshData(true); if (S.view === 'authors' || S.view === 'author') renderView(true);
      } catch (e) { toast('撤销失败：' + e.message); }
      return;
    }
    if (act === 'clinic-apply') {
      if (!S.clinicBookId) return;
      const box = $('#clinic-result');
      if (box) box.innerHTML = '<div class="hint">正在生成整理版并入库…</div>';
      try {
        const r = await post('/api/book/' + S.clinicBookId + '/clinic/apply', { options: S.clinicOpts || {} });
        if (r && r.error) { if (box) box.innerHTML = '<div class="hint" style="color:var(--red)">' + esc(r.error) + '</div>'; return; }
        if (box) box.innerHTML = '<div class="v2-msg" style="color:var(--green)">' + esc(r.message || '已另存整理版') + '</div><div class="mrow"><button class="btn ghost" data-toolact="clinic-undo" data-id="' + esc(r.job_id) + '">撤销这次另存</button></div>';
        toast(r.message || '已另存为新文件');
        await refreshData(true);
      } catch (e) { if (box) box.innerHTML = '<div class="hint" style="color:var(--red)">保存失败：' + esc(e.message) + '</div>'; }
      return;
    }
    if (act === 'clinic-undo') {
      const jid = el && el.dataset && el.dataset.id; if (!jid) return;
      if (!confirm('撤销这次 TXT 排版诊所生成的整理版？（会把它移入回收站，原书不受影响）')) return;
      try {
        const r = await post('/api/iteration/clinic/undo', { job_id: jid });
        if (r && r.error) { toast(r.error); return; }
        const box = $('#clinic-result'); if (box) box.innerHTML = '<div class="hint">已撤销：整理版已移入回收站，可到回收站恢复。</div>';
        toast('已撤销这次另存');
        await refreshData(true);
      } catch (e) { toast('撤销失败：' + e.message); }
      return;
    }
    if (act === 'portable-select-all' || act === 'portable-select-none') {
      $$('#portable-list [data-portable-id]').forEach(cb => { cb.checked = act === 'portable-select-all'; });
      updatePortableSelCount(); return;
    }
    if (act === 'portable-export-go') {
      const ids = $$('#portable-list [data-portable-id]:checked').map(x => x.dataset.portableId);
      if (!ids.length) { toast('请先勾选要装进随身包的书'); return; }
      if (ids.length > 200) { toast('最多一次导出 200 本，请减少选择'); return; }
      if (S.auth && S.auth.user && S.auth.user.role === 'guest') { toast('访客账号只能阅读'); return; }
      const qs = new URLSearchParams();
      qs.set('ids', ids.join(','));
      if ($('#pe-no-notes') && $('#pe-no-notes').checked) qs.set('no_notes', '1');
      if ($('#pe-no-progress') && $('#pe-no-progress').checked) qs.set('no_progress', '1');
      downloadUrl('/api/iteration/portable/export?' + qs.toString());
      toast('正在生成随身包（' + ids.length + ' 本）…');
      closeModal(); return;
    }
    if (act === 'portable-undo') {
      const jid = el && el.dataset && el.dataset.id; if (!jid) return;
      if (!confirm('撤销这次随身包导入？\n新导入的书会移入回收站；合并到旧书的进度、批注、书签和读后记会恢复到导入前。')) return;
      try {
        const r = await post('/api/iteration/portable/undo', { job_id: jid });
        if (r && r.error) { toast(r.error); return; }
        toast('已撤销随身包导入');
        await refreshData(true);
        closeModal();
      } catch (e) { toast('撤销失败：' + e.message); }
      return;
    }
    if (act === 'ledger-refresh') { await loadLedgerIntoModal(); return; }
    if (act === 'trash-empty-safe') {
      if (!confirm('把回收站里的文件移到安全暂存区（可撤销）吗？\n不会永久删除；之后可在空间账本或整理记录里一键恢复。')) return;
      try {
        const r = await post('/api/iteration/storage/trash/empty', { confirm: true, scope: 'all' });
        if (r && r.error) { toast(r.error); return; }
        toast(r.message || ('已暂存 ' + (r.moved || 0) + ' 个文件'));
        await loadLedgerIntoModal();
      } catch (e) { toast('清空失败：' + e.message); }
      return;
    }
    if (act === 'trash-undo') {
      const jid = el && el.dataset && el.dataset.id; if (!jid) return;
      try {
        const r = await post('/api/iteration/storage/trash/undo', { job_id: jid });
        if (r && r.error) { toast(r.error); return; }
        toast('已恢复 ' + (r.restored || 0) + ' 个回收站文件');
        await loadLedgerIntoModal();
      } catch (e) { toast('撤销失败：' + e.message); }
      return;
    }
    if (act === 'meta-save') {
      const ids = mt.ids || [];
      if (!ids.length) { toast('请先勾选书籍'); return; }
      const on = k => { const elx = $('#bm-on-' + k); return !!(elx && elx.checked); };
      const val = k => { const elx = $('#bm-' + k); return elx ? elx.value.trim() : ''; };
      const fields = {};
      if (on('author')) fields.author = val('author');
      if (on('series')) fields.series = val('series');
      if (on('series_index')) fields.series_index = val('series_index');
      if (on('publisher')) fields.publisher = val('publisher');
      if (on('tags')) fields.tags = val('tags').split(/[,，]+/).map(s => s.trim()).filter(Boolean);
      if (!Object.keys(fields).length) { toast('先勾选要修改的字段'); return; }
      const msg = $('#bm-msg'); if (msg) msg.textContent = '正在写入…';
      try {
        const r = await post('/api/books/batch_meta', { ids, fields });
        if (r.error) { if (msg) msg.textContent = r.error; return; }
        mt.token = r.token;
        if (msg) msg.textContent = '已更新 ' + (r.updated || 0) + ' 本书';
        const res = $('#bm-res');
        if (res) res.innerHTML = '<div class="mrow" style="margin-top:8px"><button class="btn ghost" data-toolact="meta-undo">撤销本次修改</button></div>';
        await refreshData(true);
      } catch (e) { if (msg) msg.textContent = '失败：' + e.message; }
      return;
    }
    if (act === 'meta-undo') {
      if (!mt.token) { toast('没有可撤销的记录'); return; }
      const msg = $('#bm-msg');
      try {
        const r = await post('/api/books/batch_meta/undo', { token: mt.token });
        if (r.error) { if (msg) msg.textContent = r.error; return; }
        mt.token = null;
        const res = $('#bm-res'); if (res) res.innerHTML = '';
        if (msg) msg.textContent = '已撤销恢复 ' + (r.restored || 0) + ' 本' + (r.skipped ? '，' + r.skipped + ' 本因后续被改动跳过' : '');
        await refreshData(true);
      } catch (e) { if (msg) msg.textContent = '撤销失败：' + e.message; }
      return;
    }
    if (act === 'pair-open') { await openPairModal(); return; }
    if (act === 'pair-refresh') { await refreshPair(); return; }
    if (act === 'pair-settings') { closeModal(); openSettings(); return; }
    if (act === 'pair-copy') {
      const elx = $('#pair-url'); const u = (elx && elx.textContent) || (S.pair && S.pair.url) || '';
      if (!u) { toast('还没有可复制的链接'); return; }
      try { await navigator.clipboard.writeText(u); toast('已复制接入链接（请勿发给别人）'); }
      catch (e) { const ta = document.createElement('textarea'); ta.value = u; document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); toast('已复制接入链接（请勿发给别人）'); } catch (err) { toast('复制失败，请手动选中链接复制'); } ta.remove(); }
      return;
    }
    if (act === 'tpl-save') {
      const tpl = {
        id: ($('#tpl-id') ? $('#tpl-id').value.trim() : ''),
        name: ($('#tpl-name') ? $('#tpl-name').value.trim() : ''),
        header_md: ($('#tpl-hmd') ? $('#tpl-hmd').value : ''),
        header_html: ($('#tpl-hhtml') ? $('#tpl-hhtml').value : ''),
        subtitle_html: ($('#tpl-sub') ? $('#tpl-sub').value : ''),
        footer_html: ($('#tpl-foot') ? $('#tpl-foot').value : ''),
        fields: $$('.tpl-f:checked').map(x => x.value),
        colors: {}
      };
      $$('.tpl-color').forEach(x => { tpl.colors[x.dataset.color] = x.value.trim() || x.dataset.color; });
      if (!tpl.name) { toast('请填写模板名称'); return; }
      const r = await post('/api/export_templates/save', { template: tpl });
      if (r.error) { toast(r.error); return; }
      closeModal(); toast('导出模板已保存'); loadCurateRules(); return;
    }
    if (act === 'autotag-save') {
      const typ = ($('#at-type') && $('#at-type').value) || 'format';
      const pat = ($('#at-pat') && $('#at-pat').value || '').trim();
      const tag = ($('#at-tag') && $('#at-tag').value || '').trim();
      if (!pat || !tag) { toast('请填写匹配内容和标签名'); return; }
      const r = await post('/api/auto_tag_rules/save', { match_type: typ, pattern: pat, tag });
      if (r.error) { toast(r.error); return; }
      closeModal(); toast('规则已保存，已为 ' + (r.changed || 0) + ' 本书自动加标签'); S.meta = null; await refreshData(true); loadCurateRules(); return;
    }
    if (act === 'note-save') {
      const a = S.modalNote; if (!a) return;
      const note = ($('#ne-note').value || '').trim();
      const color = ($('#ne-color') && $('#ne-color').value) || a.color || 'yellow';
      const r = await post('/api/annotations', { id: a.id, book_id: a.book_id, chapter: a.chapter, chapter_title: a.chapter_title || '', anchor: a.anchor, anchor_end: a.anchor_end, quote: a.quote, prefix: a.prefix || '', suffix: a.suffix || '', note, color, pct: a.pct || 0, meta: a.meta || undefined });
      if (r.error) { const m = $('#ne-msg'); if (m) m.textContent = r.error; return; }
      S.modalNote = null; closeModal(); toast('批注已保存');
      if (S.view === 'notes') { S.notes = null; renderView(true); }
      return;
    }
    if (act === 'dupe-auto-confirm') {
      const ack = $('#dupe-auto-ack');
      if (!ack || !ack.checked) { toast('请先勾选「我已核对以上清单」'); return; }
      const gs = ((S.curate && S.curate.dupes && S.curate.dupes.groups) || []).filter(g => g.kind === 'content');
      if (!gs.length) { toast('当前没有内容完全相同的组'); return; }
      let moved = 0, fails = 0;
      for (const g of gs) {
        const keep = g.suggest_keep || g.items[0].id;
        const others = g.items.map(x => x.id).filter(x => x !== keep);
        try {
          const r = await post('/api/dupes/merge', { keep_id: keep, remove_ids: others });
          if (r.error) fails++; else moved += r.moved || 0;
        } catch (e) { fails++; }
      }
      closeModal();
      toast('处理完成：移入回收站 ' + moved + ' 本' + (fails ? '，失败 ' + fails + ' 组' : ''));
      await refreshData(true); return;
    }
    if (act === 'health-apply-rule') {
      const bid = el.dataset.id, regex = el.dataset.regex || '';
      if (!bid) return;
      try {
        const r = await post('/api/book/' + bid + '/txt_rule', { regex, apply: true });
        if (r.error) { toast(r.error); return; }
        toast('已切换分章规则（共 ' + (r.total || 0) + ' 章）');
        await refreshData(true);
        openChapterHealth(bid);
      } catch (e) { toast('切换失败：' + e.message); }
      return;
    }
    if (act === 'q-purge-confirm') {
      const ack = $('#q-purge-ack');
      if (!ack || !ack.checked) { toast('请先勾选「我已了解彻底清理不可恢复」'); return; }
      const r = await post('/api/quarantine/purge', { all: true, confirm: true });
      if (r.error) { toast(r.error); return; }
      closeModal();
      toast('已彻底清理回收站：删除文件 ' + (r.deleted_files || 0) + ' 个（' + fmtSize(r.deleted_bytes || 0) + '）' + ((r.failed || []).length ? '，失败 ' + r.failed.length + ' 个' : ''));
      await refreshData(true); return;
    }
    if (act === 'share-enable') {
      if (!SC.featureOn('lan_share')) return;
      const u = ($('#set-sh-user').value || '').trim(), p = $('#set-sh-pass').value || '';
      const msg = $('#set-share-msg'); msg.textContent = '正在开启…';
      try {
        const r = await post('/api/share_mode', { enable: true, username: u, password: p });
        msg.innerHTML = esc(r.message || '已开启') + ((r.lan_urls || []).length ? '<br>局域网地址：' + r.lan_urls.map(x => '<code>' + esc(x) + '</code>').join(' ') : '');
        if (r.ok) toast('已开启局域网共享，重启星流书阁后生效');
      } catch (e) { msg.textContent = e.message; }
      return;
    }
    if (act === 'copy-url') {
      const u = el.dataset.url || '';
      try { await navigator.clipboard.writeText(u); toast('已复制：' + u); }
      catch (e) { const ta = document.createElement('textarea'); ta.value = u; document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); toast('已复制：' + u); } catch (err) { toast('复制失败，请手动选中地址复制'); } ta.remove(); }
      return;
    }
    if (act === 'lang-toggle') {
      const next = (window.I18N && window.I18N.lang === 'en') ? 'zh' : 'en';
      if (window.I18N) window.I18N.setLang(next); else { try { localStorage.setItem('shuge_lang', next); } catch (e) {} location.reload(); }
      return;
    }
    if (act === 'recover-local') {
      if (!confirm('关闭局域网共享并回到本机模式吗？\n只允许这台电脑访问书库，手机/平板暂不可访问；之后重启星流书阁仍保持本机模式（可在设置里重新开启共享）。')) return;
      const r = await post('/api/local_recover', {});
      if (r.error) { toast(r.error); return; }
      toast('已关闭局域网共享并切回本机模式，正在刷新…'); setTimeout(() => location.reload(), 700); return;
    }
    if (act === 'share-disable') {
      if (!confirm('关闭局域网共享？重启后只允许本机访问（免登录）。')) return;
      const r = await post('/api/share_mode', { enable: false });
      toast(r.message || '已关闭'); return;
    }
    if (act === 'pwd-change') {
      const r = await post('/api/password', { old: $('#set-oldpw').value, new: $('#set-newpw').value });
      $('#set-msg').textContent = r.message || '已修改'; return;
    }
    if (act === 'user-add') {
      const r = await post('/api/users/create', { username: $('#set-u-name').value, password: $('#set-u-pass').value, role: $('#set-u-role').value });
      if (r.error) return toast(r.error);
      toast('已添加用户'); loadUsersIntoModal(); return;
    }
    if (act === 'user-del') {
      if (!confirm('删除这个用户？其阅读进度/批注也会被删。')) return;
      const r = await post('/api/users/delete', { id: +el.dataset.id }); if (r.error) return toast(r.error);
      loadUsersIntoModal(); return;
    }
    if (act === 'user-reset') {
      const p = prompt('输入新密码（至少 4 位）：'); if (!p) return;
      const r = await post('/api/users/update', { id: +el.dataset.id, password: p }); if (r.error) return toast(r.error);
      toast('密码已重置'); return;
    }
    if (act === 'fts-rebuild') {
      try { const r = await post('/api/fts/index', { force: false }); toast(r.ok ? '已开始重建全文索引，可继续看书' : '索引正在整理中，请稍候'); loadIndexInfoIntoModal(); } catch (e) { errToast(e); }
      return;
    }
    if (act === 'fts-clear') {
      if (!confirm('释放后暂时搜不到正文，重新整理书库或重建索引即可恢复。确定释放？')) return;
      try { await post('/api/fts/clear', {}); toast('已清空全文索引，空间正在后台释放'); setTimeout(loadIndexInfoIntoModal, 1200); } catch (e) { errToast(e); }
      return;
    }
    if (act === 'fulltext-toggle') {
      const r = await post('/api/config', { fulltext: !S.config.fulltext });
      S.config.fulltext = !!r.fulltext; toast('已' + (r.fulltext ? '开启' : '关闭') + '自动全文索引'); openSettings(); return;
    }
    if (act === 'audit-open') {
      let items = [];
      try { const d = await api('/api/oplog?limit=50'); items = d.items || []; } catch (e) { items = []; }
      const rows = items.length ? items.map(x => '<div class="v2-item"><span class="nm">' + esc(x.action || '') + '</span><span class="mt">' + esc(x.detail || '') + ' · ' + fmtFullDate(x.ts) + '</span></div>').join('') : '<div class="hint" style="padding:10px">暂无操作记录，或当前版本未提供该接口。</div>';
      modalCard('<h3>最近操作记录</h3><div class="v2-list" style="max-height:50vh">' + rows + '</div><div class="mrow" style="margin-top:10px"><button class="btn ghost" data-toolact="close">关闭</button></div>');
      return;
    }
    if (act === 'cache-trash') {
      if (!confirm('彻底清空回收站？回收站里的文件将不可恢复。')) return;
      try { const r = await post('/api/quarantine/purge', { all: true, confirm: true }); toast('已清理回收站：删除文件 ' + (r.deleted_files || 0) + ' 个'); await refreshData(true); openSettings(); }
      catch (e) { errToast(e, '清理失败：'); }
      return;
    }
    if (act === 'daily-backup-toggle') {
      if (!SC.featureOn('auto_backup')) return;
      const r = await post('/api/config', { auto_backup_daily: !S.config.auto_backup_daily });
      S.config.auto_backup_daily = !!r.auto_backup_daily;
      toast('已' + (r.auto_backup_daily ? '开启' : '关闭') + '「每天首次启动自动完整备份」');
      openSettings(); return;
    }
    if (act === 'assistant-toggle') {
      if (!SC.featureOn('assistant')) return;
      const r = await post('/api/assistant/settings', { enable: !!(S.config && S.config.assistant_enabled) });
      if (r.error) return toast(r.error);
      S.config.assistant_enabled = !!r.enabled;
      toast(r.enabled ? '已开启本机豆包整理（可写，可撤销）' : '已回到只读模式'); openSettings(); return;
    }
    if (act === 'assistant-token-reveal') {
      try {
        const d = await api('/api/assistant/settings?reveal=1');
        $('#set-ai-token').textContent = d.token ? ('本机令牌：' + d.token) : '令牌尚未生成';
      } catch (e) { errToast(e, '读取令牌失败：'); }
      return;
    }
    if (act === 'assistant-token-reset') {
      if (!confirm('重置后旧令牌立即失效，需要同步更新自动化工具里的令牌。确定重置？')) return;
      const r = await post('/api/assistant/settings', { enable: !!(S.config && S.config.assistant_enabled), action: 'reset' });
      if (r.error) return toast(r.error);
      toast('令牌已重置'); openSettings(); return;
    }
    if (act === 'backup-create') {
      const msg = $('#set-bak-msg'); msg.textContent = '正在打包备份…';
      try {
        const r = await post('/api/backup/create', {});
        if (r && r.error) { msg.textContent = '备份创建失败：' + r.error; toast('备份创建失败：' + r.error); return; }
        msg.textContent = '已创建：' + (r.name || '') + '（' + fmtSize(r.size || 0) + '）';
        toast('备份已创建'); loadBackupsIntoModal();
      } catch (e) {
        const code = e.code ? '（' + e.code + '）' : '';
        msg.textContent = '备份创建失败：' + (e.human || e.message || '未知原因') + code;
        errToast(e, '备份创建失败：');
      }
      return;
    }
    if (act === 'backup-download') { downloadUrl('/api/backup/download?kind=full&name=' + encodeURIComponent(el.dataset.name)); return; }
    if (act === 'backup-restore') {
      let v;
      try { v = await post('/api/backup/validate', { name: el.dataset.name }); }
      catch (e) { errToast(e, '恢复前校验未通过：'); return; }
      if (!v || !v.ok) { toast((v && (v.error || v.message)) || '恢复前校验未通过' + (v && v.code ? '（' + v.code + '）' : '')); return; }
      const warn = (v.warnings || []).join('\n');
      if (!confirm('恢复前校验通过：\n· SQLite integrity_check = ' + (v.integrity || 'ok') + '\n· 备份数据结构 v' + v.schema_version + '（兼容当前程序）' + (v.app_version ? ' · 备份版本 ' + v.app_version : '') +
        (warn ? '\n· 提示：' + warn : '') + '\n\n用备份「' + el.dataset.name + '」覆盖当前书库数据吗？\n（当前数据会先自动备份到 data/backups）')) return;
      let r;
      try { r = await post('/api/backup/restore', { name: el.dataset.name }); }
      catch (e) { errToast(e, '恢复失败：'); return; }
      if (r && r.error) { toast('恢复失败：' + r.error + (r.code ? '（' + r.code + '）' : '')); return; }
      // 成功：人话提示；服务端标注已创建恢复前快照时一并说明（不新增确认步骤）
      let msg = (r && r.message) || '已恢复';
      const snap = r && (r.snapshot || r.pre_snapshot || r.snapshot_created);
      if (snap || /快照/.test(msg)) msg = '恢复前已自动创建快照，可随时回退；' + msg;
      toast(msg, { ms: 3000 });
      setTimeout(() => location.reload(), 800); return;
    }
    if (act === 'shelf-cond-add') {
      const box = $('#sh-conds'); if (!box) return;
      box.insertAdjacentHTML('beforeend', shelfCondRow('tag', ''));
      return;
    }
    if (act === 'shelf-cond-del') {
      const row = el.closest('.shelf-cond'); if (row) row.remove();
      return;
    }
    if (act === 'shelf-save') {
      const conds = [];
      $$('#sh-conds .shelf-cond').forEach(row => {
        const f = row.querySelector('.sc-field'); const v = row.querySelector('.sc-val');
        if (f && v && v.value.trim()) conds.push({ field: f.value, value: v.value.trim() });
      });
      const rules = { match: ($('#sh-match') ? $('#sh-match').value : 'all'), conditions: conds };
      if (!conds.length) { toast('请至少填写一条条件'); return; }
      const r = await post('/api/shelves', { name: $('#sh-name').value, rules });
      if (r.error) return toast(r.error);
      S.meta.shelves = r.shelves || []; syncSide(); toast('书架已创建'); openShelfMgr(); return;
    }
    if (act === 'shelf-del') {
      if (!confirm('删除这个自定义书架？书不会受影响。')) return;
      const r = await post('/api/shelves/delete', { id: +el.dataset.id });
      S.meta.shelves = r.shelves || [];
      if (S.view === 'custom' && S.shelfId === +el.dataset.id) { S.view = 'shelf'; S.shelfId = null; }
      syncSide(); openShelfMgr(); if (S.view === 'shelf') refreshData(true); return;
    }
    if (act === 'share-create') {
      const days = +($('#share-days').value || 7);
      const r = await post('/api/share/create', { book_id: el.dataset.id, days });
      if (r.error) return toast(r.error);
      $('#share-msg').innerHTML = '已生成只读链接：<br><code style="word-break:break-all">' + esc(r.url) + '</code> <button class="btn ghost" data-toolact="share-copy" data-url="' + esc(r.url) + '">复制</button>';
      loadShareList(el.dataset.id); return;
    }
    if (act === 'share-copy') {
      const url = el.dataset.url || '';
      try { await navigator.clipboard.writeText(url); toast('已复制链接'); }
      catch (e) { prompt('请手动复制链接：', url); }
      return;
    }
    if (act === 'share-revoke') {
      const r = await post('/api/share/revoke', { token: el.dataset.token });
      toast('已撤销'); loadShareList(el.dataset.book); return;
    }
    if (act === 'epubcheck-run' || act === 'epubcheck-fix') {
      const msg = $('#bt-msg'), box = $('#bt-res');
      if (act === 'epubcheck-fix' && !confirm('自动修复这个 EPUB 的结构问题？修复前会自动备份。')) return;
      msg.textContent = '处理中…';
      const r = act === 'epubcheck-fix' ? await post('/api/book/' + mt.id + '/epub_repair', {}) : await post('/api/book/' + mt.id + '/epub_check', {});
      if (r.error) { msg.textContent = r.error; return; }
      msg.textContent = act === 'epubcheck-fix' ? ('修复完成：' + (r.message || '')) : (r.ok ? '检查通过，没有致命问题' : '发现问题（见下）');
      const rep = r.report || r;
      box.innerHTML = (rep.issues && rep.issues.length) ? rep.issues.map(i => '<div class="v2-item"><span class="nm" style="color:' + (i.level === 'error' ? 'var(--red)' : 'var(--tx2)') + '">' + (i.level === 'error' ? '✕ ' : '⚠ ') + esc(i.msg) + '</span><span class="mt">' + (i.fixable ? '可修复' : '不可自动修') + '</span></div>').join('') : '<div class="v2-item"><span class="nm">没有发现问题</span></div>';
      if (act === 'epubcheck-fix') refreshData(true);
      return;
    }
    if (act === 'split-run') {
      const msg = $('#bt-msg'); msg.textContent = '正在拆分…';
      const body = { id: mt.id, ranges: ($('#sp-ranges').value || '').trim() };
      if (!body.ranges) body.every = +($('#sp-every').value || 0) || 0;
      const r = await post('/api/ops/epub_split', body);
      if (r.error) { msg.textContent = r.error; return; }
      msg.textContent = r.message || '已拆分'; toast(r.message || '已拆分'); refreshData(true); return;
    }
    if (['replace-preview', 'replace-apply', 'rename-preview', 'rename-apply', 'merge-run', 'txt2epub-run'].includes(act)) {
      const msg = $('#bt-msg'), box = $('#bt-res');
      if (!mt.ids || !mt.ids.length) return;
      if (act === 'replace-preview' || act === 'replace-apply') {
        const find = $('#bt-find').value || '', repl = $('#bt-repl').value || '';
        if (!find) { msg.textContent = '请填写查找内容'; return; }
        if (act === 'replace-apply' && !confirm('确定把选中书籍里的「' + find + '」全部替换吗？（会先自动备份）')) return;
        msg.textContent = '处理中…';
        const r = await post('/api/ops/batch_replace', { ids: mt.ids, find, replace: repl, apply: act === 'replace-apply' });
        if (r.error) { msg.textContent = r.error; return; }
        msg.textContent = act === 'replace-apply' ? ('已替换 ' + r.total + ' 处') : ('预览：共匹配 ' + r.total + ' 处');
        box.innerHTML = (r.results || []).map(x => '<div class="v2-item"><span class="nm">' + esc(x.title || x.id) + '</span><span class="mt">' + (x.error ? ('失败：' + esc(x.error)) : (x.count + ' 处')) + '</span></div>').join('');
        if (act === 'replace-apply') { toast('替换完成'); refreshData(true); }
        return;
      }
      if (act === 'rename-preview' || act === 'rename-apply') {
        const tpl = $('#bt-tpl').value || '{title}';
        if (act === 'rename-apply' && !confirm('确定按模板「' + tpl + '」重命名选中的文件吗？')) return;
        msg.textContent = '处理中…';
        const r = await post(act === 'rename-apply' ? '/api/ops/rename_apply' : '/api/ops/rename_preview', { ids: mt.ids, template: tpl });
        if (r.error) { msg.textContent = r.error; return; }
        if (act === 'rename-apply') { msg.textContent = '已重命名 ' + r.renamed + ' 个，跳过 ' + r.skipped + ' 个'; toast('重命名完成'); refreshData(true); return; }
        const items = r.items || [];
        msg.textContent = '共 ' + items.length + ' 本，其中 ' + items.filter(x => x.changed && !x.conflict).length + ' 个会改名';
        box.innerHTML = items.map(x => '<div class="v2-item"><span class="nm" title="' + esc(x.old + ' → ' + x.new) + '">' + esc(x.old) + ' → ' + esc(x.new) + '</span><span class="mt">' + (x.conflict ? '同名冲突' : (x.changed ? '将改名' : '不变')) + '</span></div>').join('');
        return;
      }
      if (act === 'merge-run') {
        const title = ($('#bt-title').value || '').trim(), author = ($('#bt-author').value || '').trim();
        if (!title) { msg.textContent = '请填写新书名'; return; }
        msg.textContent = '正在合并，请稍候…';
        const r = await post('/api/ops/epub_merge', { ids: mt.ids, title, author });
        if (r.error) { msg.textContent = r.error; return; }
        msg.textContent = r.message || '已合并'; toast(r.message || '已合并'); refreshData(true); return;
      }
      if (act === 'txt2epub-run') {
        msg.textContent = '正在转换…'; let ok = 0, fail = 0; const lines = [];
        for (const id of mt.ids) {
          try { const r = await post('/api/book/' + id + '/txt2epub', {}); if (r.error) { fail++; lines.push('失败：' + r.error); } else { ok++; lines.push('✔ ' + (r.relpath || '')); } }
          catch (e) { fail++; lines.push('失败：' + e.message); }
        }
        msg.textContent = '完成：成功 ' + ok + ' 本，失败 ' + fail + ' 本';
        box.innerHTML = lines.map(x => '<div class="v2-item"><span class="nm">' + esc(x) + '</span></div>').join('');
        toast('批量转换完成'); refreshData(true); return;
      }
    }
  } catch (e) { errToast(e, '操作失败：'); }
}

async function sheetAction(act, el) {
  if (act === 'tpl-new') { openTemplateEditor(null); return; }
  if (act === 'tpl-edit') {
    const t = ((S.exportTemplates && S.exportTemplates.items) || []).find(x => x.id === el.dataset.id);
    if (t) openTemplateEditor(t); return;
  }
  if (act === 'tpl-use') {
    const r = await post('/api/export_templates/active', { id: el.dataset.id });
    if (r.error) { toast(r.error); return; }
    if (S.exportTemplates) S.exportTemplates.active = r.active;
    toast('已设为当前导出模板'); loadCurateRules(); return;
  }
  if (act === 'tpl-del') {
    if (!confirm('删除这个导出模板？（不影响已有批注与默认经典模板）')) return;
    const r = await post('/api/export_templates/delete', { id: el.dataset.id });
    if (r.error) { toast(r.error); return; }
    toast('模板已删除'); loadCurateRules(); return;
  }
  if (act === 'rule-export') { downloadUrl('/api/rules/export?name=' + encodeURIComponent(el.dataset.id || '')); return; }
  if (act === 'rule-export-all') { downloadUrl('/api/rules/export'); return; }
  if (act === 'autotag-new') { openAutoTagEditor(); return; }
  if (act === 'autotag-del') {
    if (!confirm('删除这条自动标签规则？（已加上的标签不会自动移除）')) return;
    const r = await post('/api/auto_tag_rules/delete', { id: +el.dataset.id });
    toast('规则已删除'); loadCurateRules(); return;
  }
  if (act === 'autotag-apply') {
    const r = await post('/api/auto_tag_rules/apply', {});
    toast('已重新应用规则，更新 ' + (r.changed || 0) + ' 本书'); refreshData(true); return;
  }
  if (act === 'author-org-preview') {
    if (el && el.disabled) return;
    const box = $('#author-org-result'); if (box) box.innerHTML = '<div class="hint">正在扫描书库并计算作者分区…（只读，不会移动文件）</div>';
    const orig = el ? el.textContent : '';
    if (el) { el.disabled = true; el.textContent = '正在预览…'; }
    try {
      const wantBucket = !!($('#author-org-bucket') && $('#author-org-bucket').checked);
      const r = await post('/api/authors_org/preview', { bucket: wantBucket });
      if (r && r.error) { if (box) box.innerHTML = '<div class="hint" style="color:var(--red);line-height:1.6">' + esc(r.error) + '</div>'; toast(r.error); return; }
      S.authorOrgPreview = r; S.authorOrgResult = null; renderAuthorOrgResult();
      toast('预览完成：将移动 ' + ((r.summary || {}).to_move || 0) + ' 本，涉及 ' + ((r.summary || {}).authors_total || 0) + ' 个作者' + (r.bucket_mode ? '（首字分桶）' : ''));
    } catch (e) {
      if (box) box.innerHTML = '<div class="hint" style="color:var(--red)">' + esc(e.message) + '</div>';
      toast('预览失败：' + e.message);
    } finally { if (el) { el.disabled = false; el.textContent = orig || '预览按作者归档'; } }
    return;
  }
  if (act === 'author-org-apply') {
    if (el && el.disabled) return;
    const p = S.authorOrgPreview; const jid = el && el.dataset.id;
    if (!p || (jid && jid !== p.preview_id)) { toast('预览已失效，请重新预览'); return; }
    const n = (p.summary || {}).to_move || 0;
    if (!n) { toast('没有需要移动的书'); return; }
    if (!confirm('把这 ' + n + ' 本电子书按' + (p.bucket_mode ? '首字分桶' : '作者') + '移动到 书库\\作者\\' + (p.bucket_mode ? '<首字>\\<作者名>\\' : '<作者名>\\') + ' 吗？\n阅读进度、书签、标签和书籍 ID 都会保留；同名不覆盖；之后可在同页撤销。')) return;
    const orig = el.textContent;
    if (el) { el.disabled = true; el.textContent = '正在归档…'; }
    try {
      const r = await post('/api/authors_org/apply', { preview_id: p.preview_id });
      if (r && r.error) { toast(r.error); return; }
      S.authorOrgPreview = null; S.authorOrgResult = r; renderAuthorOrgResult();
      toast('作者归档完成：移动 ' + (r.moved || 0) + ' 本' + ((r.errors || []).length ? '，失败 ' + r.errors.length : ''));
      await refreshData(true); loadAuthorOrgJobs();
    } catch (e) { errToast(e, '作者归档失败：'); }
    finally { if (el) { el.disabled = false; el.textContent = orig || '确认按作者归档'; } }
    return;
  }
  if (act === 'author-org-undo') {
    const jid = el && el.dataset.id; if (!jid) return;
    if (!confirm('把这次按作者归档的文件移回原路径并还原书库记录吗？\n原位置已有同名文件时会跳过并列出失败项。')) return;
    try {
      const r = await post('/api/authors_org/undo', { job_id: jid });
      if (r && r.error) { toast(r.error); return; }
      toast('已移回 ' + (r.restored || 0) + ' 本' + ((r.failed || []).length ? '，失败 ' + r.failed.length : ''));
      S.authorOrgResult = null; S.authorOrgPreview = null;
      await refreshData(true); loadAuthorOrgJobs();
    } catch (e) { errToast(e, '撤销失败：'); }
    return;
  }
  if (act === 'gather-browse') {
    try {
      const r = await post('/api/pick_folder', {});
      if (r && r.path) {
        const ta = $('#gather-dirs'); const cur = ta ? ta.value.split(/\r?\n/).map(x => x.trim()).filter(Boolean) : [];
        if (!cur.includes(r.path)) cur.push(r.path);
        if (ta) ta.value = cur.join('\n');
        S.gatherDirs = cur.join('\n');
      } else if (r && r.error) toast(r.error);
    } catch (e) { toast('打开文件夹选择框失败：' + e.message); }
    return;
  }
  if (act === 'gather-clear') {
    const ta = $('#gather-dirs'); if (ta) ta.value = '';
    S.gatherDirs = ''; S.gatherPreview = null; S.gatherResult = null; renderGatherResult();
    return;
  }
  if (act === 'gather-preview') {
    if (el && el.disabled) return;
    const ta = $('#gather-dirs');
    const dirs = (ta ? ta.value : '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
    S.gatherDirs = ta ? ta.value : '';
    if (!dirs.length) { toast('请先填写或添加至少一个来源文件夹'); if (ta) ta.focus(); return; }
    const box = $('#gather-result'); if (box) box.innerHTML = '<div class="hint">正在扫描文件夹并检查同名/重复…（只读，不会移动文件）</div>';
    const orig = el ? el.textContent : '';
    if (el) { el.disabled = true; el.textContent = '正在扫描…'; }
    try {
      const r = await post('/api/gather/preview', { dirs, include_archives: !!($('#gather-archives') && $('#gather-archives').checked), use_folder_title: !!($('#gather-folder-title') && $('#gather-folder-title').checked) });
      if (r && r.error) { if (box) box.innerHTML = '<div class="hint" style="color:var(--red);line-height:1.6">' + esc(r.error) + '</div>'; toast(r.error); return; }
      S.gatherPreview = r; S.gatherResult = null; renderGatherResult();
      toast('扫描完成：可移动 ' + ((r.summary || {}).movable || 0) + ' 本');
    } catch (e) {
      if (box) box.innerHTML = '<div class="hint" style="color:var(--red)">' + esc(e.message) + '</div>';
      toast('扫描失败：' + e.message);
    } finally { if (el) { el.disabled = false; el.textContent = orig || '先预览（不改任何文件）'; } }
    return;
  }
  if (act === 'gather-apply') {
    if (el && el.disabled) return;
    const p = S.gatherPreview; const jid = el && el.dataset.id;
    if (!p || (jid && jid !== p.preview_id)) { toast('预览已失效，请重新预览'); return; }
    const n = (p.summary || {}).movable || 0;
    if (!n) { toast('没有可移动的文件'); return; }
    if (!confirm('把这 ' + n + ' 本电子书移动到书库根目录吗？\n原文件夹只移走这些电子书，其他文件保留；书库根目录同名文件不会被覆盖；操作后可在同页撤销。')) return;
    const orig = el.textContent;
    if (el) { el.disabled = true; el.textContent = '正在移动…'; }
    try {
      const r = await post('/api/gather/apply', { preview_id: p.preview_id });
      if (r && r.error) { toast(r.error); return; }
      S.gatherPreview = null; S.gatherResult = r; renderGatherResult();
      toast('归拢完成：移动 ' + (r.moved || 0) + ' 本' + ((r.errors || []).length ? '，失败 ' + r.errors.length : ''));
      await refreshData(true); loadGatherJobs();
    } catch (e) { errToast(e, '归拢失败：'); }
    finally { if (el) { el.disabled = false; el.textContent = orig || '确认移动'; } }
    return;
  }
  if (act === 'gather-undo') {
    const jid = el && el.dataset.id; if (!jid) return;
    if (!confirm('把这次归拢移动到书库的文件移回原文件夹，并从书架移除记录吗？\n如果原位置已有同名文件或文件被修改，会跳过并列出失败项。')) return;
    try {
      const r = await post('/api/gather/undo', { job_id: jid });
      if (r && r.error) { toast(r.error); return; }
      toast('已移回 ' + (r.restored || 0) + ' 本' + ((r.failed || []).length ? '，失败 ' + r.failed.length : ''));
      S.gatherResult = null; S.gatherPreview = null;
      await refreshData(true); loadGatherJobs();
    } catch (e) { errToast(e, '撤销失败：'); }
    return;
  }
  if (act === 'pipe-browse') {
    try { const r = await post('/api/pick_folder', {}); if (r && r.path) { const inp = $('#pipe-dir'); if (inp) inp.value = r.path; } else if (r && r.error) toast(r.error); } catch (e) { toast('打开文件夹选择框失败：' + e.message); }
    return;
  }
  if (act === 'pipe-preview') {
    if (el && el.disabled) return;
    const dir = ($('#pipe-dir') && $('#pipe-dir').value || '').trim();
    if (!dir) { toast('请先填写或选择来源文件夹'); const inp = $('#pipe-dir'); if (inp) inp.focus(); return; }
    const norm = p => String(p || '').trim().replace(/^['"]|['"]$/g, '').replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase();
    const nd = norm(dir), nl = norm(S.lib_dir);
    if (nd && nl && (nd === nl || nd.startsWith(nl + '/'))) {
      const msg = '不能选择当前书库文件夹本身或书库内的目录。入库整理用于处理书库外的下载文件夹；书库里已有的书请用书架/整理中心的批量工具处理。';
      const box = $('#pipe-result'); if (box) box.innerHTML = '<div class="hint" style="color:var(--red);line-height:1.6">' + esc(msg) + '</div>';
      toast(msg);
      const inp = $('#pipe-dir'); if (inp) inp.focus();
      return;
    }
    const options = {
      extract: !!($('#pipe-extract') && $('#pipe-extract').checked),
      clean_txt: !!($('#pipe-clean') && $('#pipe-clean').checked),
      txt2epub: !!($('#pipe-txt2epub') && $('#pipe-txt2epub').checked),
      rename: !!($('#pipe-rename') && $('#pipe-rename').checked),
      dup_check: !!($('#pipe-dup') && $('#pipe-dup').checked),
      template: ($('#pipe-tpl') && $('#pipe-tpl').value || '{title} - {author}').trim()
    };
    const box = $('#pipe-result'); if (box) box.innerHTML = '<div class="hint">正在读取文件夹、解压/净化/转换并查重…（不会改动原文件夹和书库，请稍候）</div>';
    const orig = el ? el.textContent : '';
    if (el) { el.disabled = true; el.textContent = '正在预览…'; }
    try {
      const r = await post('/api/pipeline/preview', { dir, options });
      if (r.error) { if (box) box.innerHTML = '<div class="hint" style="color:var(--red)">' + esc(r.error) + '</div>'; toast(r.error); return; }
      S.pipelineJob = Object.assign({ status: 'preview', source_dir: dir }, r);
      renderPipelineJob(); loadPipelineJobs(); toast('预览完成：识别 ' + (r.summary.output_files || 0) + ' 个输出文件');
    } catch (e) { if (box) box.innerHTML = '<div class="hint" style="color:var(--red)">' + esc(e.message) + '</div>'; toast('预览失败：' + e.message); }
    finally { if (el) { el.disabled = false; el.textContent = orig || '先预览（不改任何文件）'; } }
    return;
  }
  if (act === 'pipe-apply') {
    const jid = el.dataset.id || (S.pipelineJob && S.pipelineJob.job_id);
    if (!jid) return;
    if (!confirm('把预览生成的文件正式移入书库吗？\n文件会放到 _入库整理 目录并入库；原文件夹不动；之后可在同页撤销（移入书库回收站）。')) return;
    try {
      const r = await post('/api/pipeline/apply', { job_id: jid });
      if (r.error) { toast(r.error); return; }
      toast(r.message || '已应用入库');
      if (S.pipelineJob) S.pipelineJob.status = 'applied';
      renderPipelineJob(); await refreshData(true); loadPipelineJobs();
    } catch (e) { toast('应用失败：' + e.message); }
    return;
  }
  if (act === 'pipe-discard' || act === 'pipe-undo') {
    const jid = el.dataset.id || (S.pipelineJob && S.pipelineJob.job_id);
    if (!jid) return;
    if (act === 'pipe-undo' && !confirm('撤销这次入库整理？\n已入库的文件会移入书库 _书阁回收站（可恢复），原文件夹不受影响。')) return;
    try {
      const r = await post('/api/pipeline/undo', { job_id: jid });
      if (r.error) { toast(r.error); return; }
      toast(r.message || '已处理');
      if (S.pipelineJob && S.pipelineJob.job_id === jid) S.pipelineJob.status = act === 'pipe-undo' ? 'undone' : 'discarded';
      renderPipelineJob(); await refreshData(true); loadPipelineJobs();
    } catch (e) { toast('操作失败：' + e.message); }
    return;
  }
  if (act === 'cal-browse') {
    try { const r = await post('/api/pick_folder', {}); if (r && r.path) { const inp = $('#cal-dir'); if (inp) inp.value = r.path; } else if (r && r.error) toast(r.error); } catch (e) { toast('打开文件夹选择框失败：' + e.message); }
    return;
  }
  if (act === 'cal-preview') {
    const dir = ($('#cal-dir') && $('#cal-dir').value || '').trim();
    if (!dir) { toast('请先填写 Calibre 库目录'); return; }
    S.calibre = { path: dir, busy: '正在只读读取 Calibre 库目录…' };
    renderCalibre();
    try {
      const r = await post('/api/calibre/preview', { path: dir });
      if (r.error) { S.calibre = { path: dir, phase: 'error', items: [], summary: null, err: r.error }; renderCalibre(); toast(r.error); return; }
      S.calibre = { path: dir, phase: 'preview', summary: r.summary, items: r.items || [], imported: [], skipped: [], errors: [], token: null };
      renderCalibre(); toast('计划完成：可导入 ' + ((r.summary && r.summary.new) || 0) + ' 本');
    } catch (e) { S.calibre = { path: dir, phase: 'error', err: e.message }; renderCalibre(); toast('读取失败：' + e.message); }
    return;
  }
  if (act === 'cal-import') {
    const st = S.calibre; if (!st || !st.path) return;
    const n = (st.summary && st.summary.new) || 0;
    if (!n) { toast('没有可导入的新书'); return; }
    if (!confirm('确认导入 ' + n + ' 本新书到读书阁？\n仅复制新书，原有书不会被覆盖；导入后可在本页整批撤销。')) return;
    S.calibre = Object.assign({}, st, { busy: '正在导入，请稍候…' });
    renderCalibre();
    try {
      const r = await post('/api/calibre/import', { path: st.path });
      if (r.error) { S.calibre = Object.assign({}, st, { err: r.error }); renderCalibre(); toast(r.error); return; }
      S.calibre = { path: st.path, phase: 'imported', summary: st.summary, items: st.items,
        imported: r.imported || [], skipped: r.skipped || [], errors: r.errors || [], token: r.token || null };
      renderCalibre(); await refreshData(true); toast(r.message || '导入完成');
    } catch (e) { S.calibre = Object.assign({}, st, { err: e.message }); renderCalibre(); toast('导入失败：' + e.message); }
    return;
  }
  if (act === 'cal-undo') {
    const st = S.calibre; if (!st || !st.token) return;
    if (!confirm('撤销本批导入？\n将删除本批新入库的 ' + (st.imported || []).length + ' 本书及其记录与复制文件；原有书与源 Calibre 库不受影响。')) return;
    try {
      const r = await post('/api/calibre/undo', { token: st.token });
      if (r.error) { toast(r.error); return; }
      toast(r.message || '已撤销');
      S.calibre = Object.assign({}, st, { token: null, phase: 'preview', imported: [], skipped: [], errors: [] });
      renderCalibre(); await refreshData(true);
    } catch (e) { toast('撤销失败：' + e.message); }
    return;
  }
  if (act === 'goal-set') {
    const v = prompt('每天想读多少分钟？', String((S.curate && S.curate.rstat && S.curate.rstat.goal_min) || (S.rstat && S.rstat.goal_min) || 30));
    if (!v || !+v) return;
    R.settings.goal = Math.max(1, Math.min(1440, Math.round(+v)));
    try { await post('/api/settings/reader', { settings: R.settings }); S.settings = R.settings; toast('目标已设为 ' + R.settings.goal + ' 分钟/天'); renderView(true); } catch (e) { toast('保存失败'); }
    return;
  }
  if (act === 'fts-start' || act === 'fts-force') {
    const r = await post('/api/fts/index', { force: act === 'fts-force' });
    toast('已开始索引'); S.view = 'curate'; renderView(true); return;
  }
  if (act === 'fts-clear') {
    if (!confirm('清空全文索引？搜索会暂时搜不到正文，需要重新建立。')) return;
    await post('/api/fts/clear', {}); toast('已清空'); renderView(true); return;
  }
  if (act === 'dupe-keep') {
    const others = (el.dataset.others || '').split(',').filter(Boolean);
    if (!others.length) return;
    if (!confirm('保留这一本，把同组的其余 ' + others.length + ' 本移入书库 _书阁回收站 吗？\n（可以随时在回收站恢复）')) return;
    const r = await post('/api/dupes/merge', { keep_id: el.dataset.id, remove_ids: others });
    toast('已移入回收站 ' + (r.moved || 0) + ' 本'); refreshData(true); return;
  }
  if (act === 'dupe-apply') {
    const card = document.querySelector('.dupe-card[data-dupe-sig="' + el.dataset.sig + '"]');
    const checked = card ? card.querySelector('input[type=radio]:checked') : null;
    if (!checked) { toast('请先勾选要保留的那一本'); return; }
    const keep = checked.value;
    const all = Array.from(card.querySelectorAll('input[type=radio]')).map(x => x.value);
    const others = all.filter(x => x !== keep);
    if (!others.length) return;
    if (!confirm('保留选中的这一本，把同组其余 ' + others.length + ' 本移入书库 _书阁回收站 吗？\n保留时会自动合并标签、阅读进度、批注和书签；移入回收站后可随时恢复。')) return;
    const r = await post('/api/dupes/merge', { keep_id: keep, remove_ids: others });
    if (r.error) { toast(r.error); return; }
    toast('已移入回收站 ' + (r.moved || 0) + ' 本' + (r.tags_added ? '，合并标签 ' + r.tags_added + ' 个' : '') + (r.annotations_moved ? '、批注 ' + r.annotations_moved + ' 条' : '') + (r.bookmarks_moved ? '、书签 ' + r.bookmarks_moved + ' 个' : ''));
    await refreshData(true); return;
  }
  if (act === 'dupe-compare') { openDupeCompare(el.dataset.sig); return; }
  if (act === 'dupe-auto-content') {
    openDupeAutoPreview();
    return;
  }
  if (act === 'dupe-ignore') {
    const g = ((S.curate && S.curate.dupes && S.curate.dupes.groups) || []).find(x => x.sig === el.dataset.sig);
    if (!g) return;
    const r = await post('/api/dupes/ignore', { ids: g.items.map(x => x.id) });
    if (r.error) { toast(r.error); return; }
    toast('已忽略这一组（可在「已忽略的组」恢复提示）');
    await refreshData(true); return;
  }
  if (act === 'dupe-unignore') {
    const r = await post('/api/dupes/unignore', { sig: el.dataset.sig });
    if (r.error) { toast(r.error); return; }
    toast('已恢复提示'); await refreshData(true); return;
  }
  if (act === 'logs-view') {
    const d = await api('/api/logs?lines=200');
    modalCard('<h3>运行日志（最新 200 行）</h3><pre class="mono" style="max-height:60vh;overflow:auto;white-space:pre-wrap;font-size:11.5px;line-height:1.65;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:10px 12px;font-family:Consolas,monospace">' +
      esc((d.lines || []).join('\n') || '（暂无日志）') + '</pre><div class="mrow" style="margin-top:10px"><button class="btn ghost" data-toolact="close">关闭</button></div>');
    return;
  }
  if (act === 'q-reveal') {
    const r = await post('/api/quarantine/reveal', { id: +el.dataset.id }).catch(x => ({ error: x.message }));
    if (r && r.error) toast(r.error);
    return;
  }
  if (act === 'q-purge-open') { openPurgePreview(); return; }
  if (act === 'q-restore') {
    const r = await post('/api/ops/restore', { id: +el.dataset.id });
    toast('已恢复 ' + (r.restored || 0) + ' 项'); refreshData(true); return;
  }
  if (act === 'q-restore-all') {
    if (!confirm('把回收站里的文件全部恢复到原位置？')) return;
    const r = await post('/api/ops/restore', {});
    toast('已恢复 ' + (r.restored || 0) + ' 项'); refreshData(true); return;
  }
  if (act === 'forensics-export') { downloadUrl('/api/forensics/export?fmt=' + (el.dataset.fmt || 'md')); return; }
  if (act === 'rule-del') {
    if (!confirm('删除这个规则包？')) return;
    await post('/api/rules/delete', { id: el.dataset.id }); toast('已删除'); renderView(true); return;
  }
  if (act === 'dict-edit') {
    const d = await api('/api/rules');
    modalCard('<h3>解压密码字典</h3><div class="v2-msg">一行一个密码；解压时会在文件名推断密码之后依次尝试这些密码（以及内置的 123 / yuri / 123456 等）。</div>' +
      '<div class="form-row" style="margin-top:10px"><textarea id="dict-text" class="mono" style="min-height:180px">' + esc((d.password_dict || []).join('\n')) + '</textarea></div>' +
      '<div class="mrow"><button class="btn gold" data-toolact="dict-save">保存字典</button><span class="v2-msg" id="dict-msg"></span></div>');
    return;
  }
  if (act === 'rule-import') {
    modalCard('<h3>导入规则包 JSON</h3><div class="v2-msg">粘贴一个 JSON 对象：<code>{"name":"我的规则","passwords":["abc"],"txt_rules":[{"name":"章节","regex":"^第.+章.*$"}]}</code></div>' +
      '<div class="form-row" style="margin-top:10px"><textarea id="rule-text" class="mono" style="min-height:160px" placeholder="{...}"></textarea></div>' +
      '<div class="mrow"><button class="btn gold" data-toolact="rule-import-save">导入</button><span class="v2-msg" id="rule-msg"></span></div>');
    return;
  }
  if (act === 'export-md2') { downloadUrl('/api/export_list?fmt=md'); return; }
  if (act === 'export-csv2') { downloadUrl('/api/export_list?fmt=csv'); return; }
  if (act === 'batch-goto') { S.view = 'shelf'; S.batchMode = true; S.selected.clear(); await refreshData(true); toast('请在书架上勾选书籍，然后用底部批量栏处理'); return; }
  if (act === 'goal-set') return;
}

/* ============================================================
   EPUB / TXT / 信息 编辑器
============================================================ */
function closeEditor() {
  $('#editor').classList.remove('on');
  S.editor = null;
  if (S.modalId) openDetail(S.modalId);
}
async function openEpubEditor(id) {
  let d;
  try { d = await api('/api/book/' + id + '/epub_edit'); } catch (e) { toast('打开编辑器失败：' + e.message); return; }
  S.editor = { mode: 'epub', id, book: d.book, meta: d.meta, backups: (d.meta.backups || []).slice() };
  renderEditor();
  $('#editor').classList.add('on');
}
function backupsHtml() {
  const bk = (S.editor && S.editor.backups) || [];
  if (!bk.length) return '<div class="hint" style="margin:0">还没有备份（编辑过一次后会自动生成）</div>';
  return bk.map(x => '<div class="eb_row"><span class="nm">' + esc(x.name) + '</span><span>' + fmtSize(x.size) + '</span><button class="btn ghost" data-eact="restore" data-name="' + esc(x.name) + '">恢复</button></div>').join('');
}
function renderEditor() {
  const ed = S.editor; if (!ed || ed.mode !== 'epub') return;
  const m = ed.meta, b = ed.book;
  $('#editor').innerHTML =
    '<div class="ecard">' +
    '<div class="ehead"><h3>EPUB 编辑 · ' + esc(b.title || b.name) + '</h3><button class="icon-btn" data-eact="close" title="关闭">✕</button></div>' +
    '<div class="ebody">' +
      '<section><h4>基本信息（写回 EPUB 的 OPF 文件，并同步书架）</h4>' +
        '<div class="efrow"><label>书名</label><input id="ed-title" value="' + esc(m.title) + '"></div>' +
        '<div class="efrow"><label>作者</label><input id="ed-author" value="' + esc(m.author) + '"></div>' +
        '<div class="efrow"><label>系列</label><input id="ed-series" value="' + esc(m.series) + '" placeholder="没有可不填"></div>' +
        '<div class="efrow"><label>出版社</label><input id="ed-publisher" value="' + esc(m.publisher) + '"></div>' +
        '<div class="efrow"><label>语言</label><input id="ed-language" value="' + esc(m.language) + '" placeholder="zh-CN"></div>' +
        '<div class="efrow"><label>简介</label><textarea id="ed-desc">' + esc(m.description) + '</textarea></div>' +
        '<label class="chk"><input type="checkbox" id="ed-rename"> 保存后把文件改名为「书名 - 作者.epub」</label><br>' +
        '<button class="btn gold" data-eact="save">保存修改</button><div class="eres" id="ed-save-msg"></div>' +
      '</section>' +
      '<section><h4>封面</h4>' +
        '<div class="ecover"><div class="imgwrap"><img id="ed-cover-img" src="/api/book/' + ed.id + '/cover?t=' + Date.now() + '" onerror="this.style.display=\'none\'"></div>' +
        '<div><input type="file" id="ed-cover-file" accept="image/*" style="display:none"><button class="btn" data-eact="pickcover">上传新封面…</button>' +
        '<p class="hint" style="margin:8px 0 0">支持 JPG / PNG / WEBP 等，自动转成 JPG 写入 EPUB 并刷新书架封面。</p></div></div>' +
      '</section>' +
      '<section><h4>正文查找与替换（只改正文文字，不动 HTML 标签；查找≤80字，替换≤200字）</h4>' +
        '<div class="efrow"><label>查找</label><input id="ed-find" placeholder="比如：广告词 / 旧译名"></div>' +
        '<div class="efrow"><label>替换为</label><input id="ed-repl" placeholder="留空 = 删掉找到的内容"></div>' +
        '<div class="mrow"><button class="btn" data-eact="count">统计匹配</button><button class="btn" data-eact="replace">全部替换</button></div>' +
        '<div class="eres" id="ed-rep-msg"></div>' +
      '</section>' +
      '<section><h4>EPUB 体检与修复</h4><div class="mrow"><button class="btn" data-eact="check">检查 EPUB</button><button class="btn ghost" data-eact="repair">自动修复问题</button></div><div class="eres" id="ed-check-msg"></div></section>' +
      '<section><h4>导出 / 备份</h4>' +
        '<div class="mrow"><button class="btn" data-eact="exporttxt">导出为 TXT 文件</button><span class="hint" style="margin:0">每次编辑前自动备份原 EPUB，可随时恢复</span></div>' +
        '<div class="eb_list" id="ed-backups">' + backupsHtml() + '</div>' +
      '</section>' +
    '</div></div>';
}
async function saveEpubMeta() {
  const ed = S.editor; if (!ed) return;
  const payload = { title: $('#ed-title').value, author: $('#ed-author').value, series: $('#ed-series').value, publisher: $('#ed-publisher').value, language: $('#ed-language').value, description: $('#ed-desc').value, rename_file: $('#ed-rename').checked };
  const msg = $('#ed-save-msg'); msg.textContent = '正在写入 EPUB…';
  try {
    const r = await post('/api/book/' + ed.id + '/epub_edit', payload);
    if (r.error) { msg.textContent = r.error; return; }
    if (r.book) { ed.book = r.book; syncBook(r.book); }
    const d = await api('/api/book/' + ed.id + '/epub_edit');
    ed.meta = d.meta; ed.backups = d.meta.backups || [];
    renderEditor(); toast(r.message || '已保存'); syncMetaAfterStateChange(); refreshData(true);
    const m2 = $('#modal'); if (S.modalId) openDetail(S.modalId);
  } catch (e) { msg.textContent = '失败：' + e.message; }
}
function fileToJpegDataUrl(file, maxSide, quality) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onload = () => {
      const im = new Image();
      im.onload = () => {
        let w = im.width, h = im.height;
        const k = Math.min(1, maxSide / Math.max(w, h));
        w = Math.max(1, Math.round(w * k)); h = Math.max(1, Math.round(h * k));
        const cv = document.createElement('canvas'); cv.width = w; cv.height = h;
        const cx = cv.getContext('2d'); cx.fillStyle = '#fff'; cx.fillRect(0, 0, w, h); cx.drawImage(im, 0, 0, w, h);
        resolve(cv.toDataURL('image/jpeg', quality));
      };
      im.onerror = () => reject(new Error('图片无法读取')); im.src = fr.result;
    };
    fr.onerror = () => reject(new Error('文件读取失败')); fr.readAsDataURL(file);
  });
}
async function uploadEditorCover(file) {
  const ed = S.editor; if (!ed || !file) return;
  try {
    toast('正在处理封面…');
    const dataUrl = await fileToJpegDataUrl(file, 1400, 0.9);
    const r = await post('/api/book/' + ed.id + '/epub_cover', { data: dataUrl });
    if (r.error) { toast(r.error); return; }
    if (r.book) { ed.book = r.book; syncBook(r.book); }
    const d = await api('/api/book/' + ed.id + '/epub_edit'); ed.meta = d.meta; ed.backups = d.meta.backups || [];
    const im = $('#ed-cover-img'); if (im) { im.style.display = ''; im.src = '/api/book/' + ed.id + '/cover?t=' + Date.now(); }
    const bl = $('#ed-backups'); if (bl) bl.innerHTML = backupsHtml();
    toast('封面已写入 EPUB'); renderView(true);
  } catch (e) { toast('封面处理失败：' + e.message); }
}
async function doEpubReplace(apply) {
  const ed = S.editor; if (!ed) return;
  const find = $('#ed-find').value, repl = $('#ed-repl').value, out = $('#ed-rep-msg');
  if (!find) { out.textContent = '请先输入要查找的文字'; return; }
  if (apply && !confirm('确定把全书正文里的「' + find + '」全部替换为「' + repl + '」吗？\n（替换前会自动备份原 EPUB）')) return;
  out.textContent = '处理中…';
  try {
    const r = await post('/api/book/' + ed.id + '/epub_replace', { find, replace: repl, apply });
    if (r.error) { out.textContent = r.error; return; }
    if (apply) {
      if (!r.count) { out.textContent = '没有找到要替换的内容'; return; }
      out.innerHTML = '✔ ' + esc(r.message || ('已替换 ' + r.count + ' 处'));
      const d = await api('/api/book/' + ed.id + '/epub_edit'); ed.meta = d.meta; ed.backups = d.meta.backups || [];
      const bl = $('#ed-backups'); if (bl) bl.innerHTML = backupsHtml();
      refreshData(true);
    } else {
      if (!r.count) { out.textContent = '没有找到匹配'; return; }
      out.innerHTML = '在 ' + r.files + ' 个章节文件中找到 <b>' + r.count + '</b> 处匹配' + ((r.samples && r.samples.length) ? '<br>例：' + r.samples.map(esc).join('<br>例：') : '');
    }
  } catch (e) { out.textContent = '失败：' + e.message; }
}
async function epubEditorAction(act, el) {
  const ed = S.editor; if (!ed) return;
  if (act === 'close') return closeEditor();
  if (ed.mode === 'txt') return txtRuleAction(act, el);
  if (ed.mode === 'meta') return metaEditorAction(act, el);
  if (act === 'save') return saveEpubMeta();
  if (act === 'pickcover') { const f = $('#ed-cover-file'); if (f) f.click(); return; }
  if (act === 'count') return doEpubReplace(false);
  if (act === 'replace') return doEpubReplace(true);
  if (act === 'exporttxt') { downloadUrl('/api/book/' + ed.id + '/export_txt'); return; }
  if (act === 'check' || act === 'repair') {
    const msg = $('#ed-check-msg'); msg.textContent = '处理中…';
    if (act === 'repair' && !confirm('自动修复这个 EPUB 的结构问题？修复前会自动备份原文件。')) return;
    try {
      const r = act === 'repair' ? await post('/api/book/' + ed.id + '/epub_repair', {}) : await post('/api/book/' + ed.id + '/epub_check', {});
      if (r.error) { msg.textContent = r.error; return; }
      if (act === 'repair') {
        msg.innerHTML = '✔ ' + esc((r.actions || []).join('；'));
        if (r.book) { ed.book = r.book; syncBook(r.book); }
        const d = await api('/api/book/' + ed.id + '/epub_edit'); ed.meta = d.meta; ed.backups = d.meta.backups || [];
        const bl = $('#ed-backups'); if (bl) bl.innerHTML = backupsHtml();
        refreshData(true);
      } else {
        const rep = r.report || r;
        msg.innerHTML = (rep.issues && rep.issues.length) ? rep.issues.map(i => '<div style="color:' + (i.level === 'error' ? 'var(--red)' : 'var(--tx2)') + '">' + (i.level === 'error' ? '✕ ' : '⚠ ') + esc(i.msg) + (i.fixable ? '（可修）' : '') + '</div>').join('') : '✔ 检查通过，没有发现问题';
      }
    } catch (e) { msg.textContent = '失败：' + e.message; }
    return;
  }
  if (act === 'restore') {
    const name = el.dataset.name;
    if (!confirm('确定用备份「' + name + '」恢复吗？\n（当前版本也会先自动备份一份）')) return;
    try {
      const r = await post('/api/book/' + ed.id + '/epub_restore', { name });
      if (r.error) { toast(r.error); return; }
      ed.book = r.book; syncBook(r.book);
      const d = await api('/api/book/' + ed.id + '/epub_edit'); ed.meta = d.meta; ed.backups = d.meta.backups || [];
      renderEditor(); toast(r.message || '已恢复'); refreshData(true);
    } catch (e) { toast('恢复失败：' + e.message); }
  }
}

/* ---------- TXT 分章规则编辑器 ---------- */
async function openTxtRule(id) {
  let d;
  try { d = await api('/api/book/' + id + '/txt_rule'); } catch (e) { toast('打开失败：' + e.message); return; }
  const b = S.books.find(x => x.id === id) || (S.modalData && S.modalData.book) || {};
  S.editor = { mode: 'txt', id, info: d, title: b.title || b.name || 'TXT 书籍' };
  renderTxtRuleEditor();
  $('#editor').classList.add('on');
}
function renderTxtRuleEditor() {
  const ed = S.editor; if (!ed) return; const d = ed.info;
  const presets = d.presets || [];
  $('#editor').innerHTML = '<div class="ecard"><div class="ehead"><h3>TXT 分章规则 · ' + esc(ed.title) + '</h3><button class="icon-btn" data-eact="close" title="关闭">✕</button></div>' +
    '<div class="ebody"><section>' +
    '<h4>分章规则（正则表达式；有捕获括号时用括号内容作章节名，没有则用整行）</h4>' +
    '<div class="form-row"><label>预设</label><select id="tx-preset">' + presets.map(p => '<option value="' + p.id + '"' + (p.regex === d.regex ? ' selected' : '') + '>' + esc(p.name) + '</option>').join('') + '</select></div>' +
    '<div class="form-row"><label>规则</label><textarea id="tx-regex" class="mono">' + esc(d.regex) + '</textarea></div>' +
    '<div class="mrow"><button class="btn" data-eact="txt-preview">预览分章</button><button class="btn gold" data-eact="txt-save">保存并应用</button><button class="btn ghost" data-eact="txt-reset">恢复默认规则</button><button type="button" class="btn ghost" data-help="TXT 整理">这里怎么用</button></div>' +
    '<div class="eres" id="tx-msg">当前：' + d.total + ' 章 · 编码 ' + esc(d.encoding) + ' · ' + d.chars + ' 字' + (d.custom ? ' · 自定义规则' : '') + '</div>' +
    '<div class="v2-list" id="tx-preview" style="max-height:300px">' + (d.preview || []).map(p => '<div class="v2-item"><span class="nm">' + esc(p.t) + '</span><span class="mt">' + (p.chars ? p.chars + ' 字' : '') + '</span></div>').join('') + '</div>' +
    '</section><section><h4>下一步</h4><p class="hint">保存并应用后，在书籍详情里可继续点「转成 EPUB」或「净化正文」。</p></section>' +
    '</div></div>';
}
async function txtRuleAction(act, el) {
  const ed = S.editor; if (!ed || ed.mode !== 'txt') return;
  if (act === 'txt-reset') { const p0 = (ed.info.presets || []).find(p => p.id === 'default'); if (p0 && $('#tx-regex')) $('#tx-regex').value = p0.regex; return; }
  const regex = ($('#tx-regex') && $('#tx-regex').value) || '';
  const msg = $('#tx-msg'); const apply = act === 'txt-save';
  if (msg) msg.textContent = '处理中…';
  try {
    const r = await post('/api/book/' + ed.id + '/txt_rule', { regex, apply });
    if (r.error) { if (msg) msg.textContent = r.error; return; }
    ed.info = Object.assign({}, ed.info, { regex, total: r.total, preview: r.preview || [], encoding: r.encoding, chars: r.chars, custom: r.custom });
    if (msg) msg.textContent = (apply ? '已保存并应用：' : '预览：') + r.total + ' 章 · 编码 ' + r.encoding + ' · ' + r.chars + ' 字';
    const pv = $('#tx-preview'); if (pv) pv.innerHTML = (r.preview || []).map(p => '<div class="v2-item"><span class="nm">' + esc(p.t) + '</span></div>').join('');
    if (apply) { toast('分章规则已应用'); refreshData(true); }
  } catch (e) { if (msg) msg.textContent = '失败：' + e.message; }
}

/* ---------- 非 EPUB 信息编辑 ---------- */
function openMetaEditor(id) {
  const b = (S.modalData && S.modalData.book && S.modalData.book.id === id) ? S.modalData.book : S.books.find(x => x.id === id);
  if (!b) { toast('找不到书籍'); return; }
  S.editor = { mode: 'meta', id, book: b };
  const tags = (b.tags || []).join(', ');
  $('#editor').innerHTML = '<div class="ecard"><div class="ehead"><h3>编辑信息（仅修改书架显示，不改原文件）</h3><button class="icon-btn" data-eact="close">✕</button></div>' +
    '<div class="ebody"><section>' +
    '<div class="efrow"><label>书名</label><input id="me-title" value="' + esc(b.title || b.name) + '"></div>' +
    '<div class="efrow"><label>作者</label><input id="me-author" value="' + esc(b.author || '') + '"></div>' +
    '<div class="efrow"><label>系列</label><input id="me-series" value="' + esc(b.series || '') + '"></div>' +
    '<div class="efrow"><label>标签</label><input id="me-tags" value="' + esc(tags) + '" placeholder="逗号分隔，如：百合, 轻小说"></div>' +
    '<div class="efrow"><label>简介</label><textarea id="me-desc">' + esc(b.description || '') + '</textarea></div>' +
    '<button class="btn gold" data-eact="meta-save">保存</button><div class="eres" id="me-msg"></div>' +
    '</section></div></div>';
  $('#editor').classList.add('on');
}
async function metaEditorAction(act) {
  if (act !== 'meta-save') return;
  const ed = S.editor; const msg = $('#me-msg'); msg.textContent = '保存中…';
  const payload = { title: $('#me-title').value, author: $('#me-author').value, series: $('#me-series').value, description: $('#me-desc').value,
    tags: $('#me-tags').value.split(/[,，]+/).map(s => s.trim()).filter(Boolean) };
  try {
    const r = await post('/api/book/' + ed.id + '/meta_edit', payload);
    if (r.error) { msg.textContent = r.error; return; }
    if (r.book) syncBook(r.book);
    toast('已保存'); closeEditor(); refreshData(true);
  } catch (e) { msg.textContent = '失败：' + e.message; }
}

async function openTagMgr() {
  try {
    const d = await api('/api/tags');
    S.tagMgr = d.tags || [];
    renderTagMgr();
    $('#modal').classList.add('on'); S.modalId = null; S.modalData = null; S.modalTool = null;
  } catch (e) { toast('读取标签失败：' + e.message); }
}
function renderTagMgr() {
  const tags = S.tagMgr || [];
  $('#modal').innerHTML = '<div class="v2-card"><button class="mclose" data-tact="close">✕</button>' +
    '<h3>标签管理</h3><div class="v2-msg">重命名 = 所有书上的这个标签一起改（改成已有标签名即合并）；删除 = 从所有书上摘掉这个标签（不删书）。</div>' +
    (tags.length ? '<div style="margin-top:10px">' + tags.map(t => '<div class="tagmgr-row"><span class="nm">#' + esc(t.name) + '</span><span class="ct">' + t.count + ' 本</span><button data-tact="rename" data-v="' + esc(t.name) + '">重命名</button><button class="del" data-tact="del" data-v="' + esc(t.name) + '">删除</button></div>').join('') + '</div>' : '<div class="empty" style="padding:20px">还没有标签</div>') +
    '</div>';
}
async function tagMgrAction(act, v) {
  if (act === 'close') return closeModal();
  try {
    if (act === 'rename') {
      const nv = prompt('把标签「' + v + '」改成：', v);
      if (!nv || !nv.trim() || nv.trim() === v) return;
      const r = await post('/api/tags/rename', { from: v, to: nv.trim() }); toast('已更新 ' + r.updated + ' 本书的标签');
    } else if (act === 'del') {
      if (!confirm('确定从所有书上删除标签「' + v + '」吗？')) return;
      const r = await post('/api/tags/delete', { name: v }); toast('已从 ' + r.updated + ' 本书上移除');
    }
    await refreshData(true);
    const d = await api('/api/tags'); S.tagMgr = d.tags || []; renderTagMgr();
  } catch (e) { toast('操作失败：' + e.message); }
}

/* ============================================================
   阅读器
============================================================ */
const RTHEMES = {
  paper: { bg: '#f4efe4', tx: '#2c2620', line: 'rgba(60,40,20,.14)', label: '纸白', sw: '#f4efe4' },
  sepia: { bg: '#e9dcc0', tx: '#3a2e1d', line: 'rgba(80,55,20,.18)', label: '羊皮', sw: '#e9dcc0' },
  green: { bg: '#c9dac6', tx: '#20301d', line: 'rgba(30,60,30,.18)', label: '护眼', sw: '#c9dac6' },
  night: { bg: '#151413', tx: '#c8c1b5', line: 'rgba(255,255,255,.12)', label: '夜黑', sw: '#1f1d1b' },
};
const RFF = {
  serif: '"Noto Serif SC","Source Han Serif SC","Songti SC","STSong","SimSun",serif',
  sans: '"Microsoft YaHei UI","Microsoft YaHei","PingFang SC",sans-serif',
  kai: '"Kaiti SC","STKaiti","KaiTi","楷体",serif',
  system: 'system-ui,-apple-system,"Segoe UI","Microsoft YaHei UI","PingFang SC",sans-serif'
};
function cleanReaderSettings(v) {
  const d = { fs: 20, lh: 1.9, w: 720, th: 'paper', ff: 'serif', dp: false, goal: 30, ds: 0.95, ind: 1, wpOn: false, wpDim: 0.45,
    margin: 34, align: 'justify', customBg: '', wpBlur: 0, autoHideChrome: true, autoMarkReading: true, autoMarkDone: true, swipe: 'mid' };
  if (!v || typeof v !== 'object' || Array.isArray(v)) return d;
  const num = (x, f, lo, hi) => { x = +x; return Number.isFinite(x) ? Math.max(lo, Math.min(hi, x)) : f; };
  d.fs = Math.round(num(v.fs, 20, 14, 32));
  d.lh = Math.round(num(v.lh, 1.9, 1.2, 3.0) * 100) / 100;
  d.w = Math.round(num(v.w, 720, 480, 1400));
  d.th = Object.prototype.hasOwnProperty.call(RTHEMES, v.th) ? v.th : 'paper';
  d.ff = Object.prototype.hasOwnProperty.call(RFF, v.ff) ? v.ff : 'serif';
  d.dp = !!v.dp;
  d.goal = Math.round(num(v.goal, 30, 1, 1440));
  d.ds = Math.round(num(v.ds, 0.95, 0.4, 1.8) * 100) / 100;
  d.ind = Math.round(num(v.ind, 1, 0, 1));
  d.wpOn = !!v.wpOn;
  d.wpDim = Math.round(num(v.wpDim, 0.45, 0.15, 0.8) * 100) / 100;
  d.margin = Math.round(num(v.margin, 34, 12, 60));
  d.align = ['justify', 'left'].indexOf(v.align) >= 0 ? v.align : 'justify';
  d.customBg = /^#[0-9a-fA-F]{6}$/.test(v.customBg || '') || /^#[0-9a-fA-F]{3}$/.test(v.customBg || '') ? String(v.customBg).toLowerCase() : '';
  d.wpBlur = Math.round(num(v.wpBlur, 0, 0, 12));
  d.autoHideChrome = v.autoHideChrome == null ? true : !!v.autoHideChrome;
  d.autoMarkReading = v.autoMarkReading == null ? true : !!v.autoMarkReading;
  d.autoMarkDone = v.autoMarkDone == null ? true : !!v.autoMarkDone;
  d.swipe = ['low', 'mid', 'high'].indexOf(v.swipe) >= 0 ? v.swipe : 'mid';
  return d;
}
/* ---------- 本书独立排版：覆盖项存本机 localStorage，不影响全局 ---------- */
function bookFmtKey(id) { return 'shuge_bookfmt_' + id; }
function readBookFmt(id) {
  if (!id) return null;
  try { const v = JSON.parse(localStorage.getItem(bookFmtKey(id)) || 'null'); return (v && typeof v === 'object' && !Array.isArray(v)) ? v : null; } catch (e) { return null; }
}
function writeBookFmt(id, obj) {
  if (!id) return;
  try {
    if (!obj) { localStorage.removeItem(bookFmtKey(id)); return; }
    localStorage.setItem(bookFmtKey(id), JSON.stringify(obj));
  } catch (e) {}
}
const R = {
  book: null, kind: '', chapters: [], total: 0, idx: 0, pct: 0, frac: 0, open: false,
  bookmarks: [], annotations: [], panelTab: 'toc',
  settings: (() => {
    let saved = {};
    try { const p = JSON.parse(localStorage.getItem('shuge_reader') || '{}'); if (p && typeof p === 'object' && !Array.isArray(p)) saved = p; } catch (e) {}
    return cleanReaderSettings(saved);
  })(),
  ownFmt: false,            // 本书是否使用独立排版覆盖
  encoding: 'auto',         // TXT 编码手动覆盖：auto/utf-8/gbk/gb18030/big5/utf-16
  detectedEncoding: '',      // 后端实际识别出的编码（仅展示）
  noteOverlay: null,        // 脚注/尾注浮层：{ chapter, scrollTop, frac, title }
  sel: null, searchHits: [], searchQuery: '', pendingChapter: null, pendingSnip: '', pendingAnchor: null,
  annLocated: {},
  tts: { active: false },
  pdf: null, pdfPage: 0, pdfScale: 1.35, pdfNight: false,
  lastTrack: Date.now(),
  activeSecs: 0,             // 本次阅读累计的「活跃时长」（不含闲置/后台）
  lastActive: Date.now(),
  lastRev: null,             // 已知服务端进度版本（乐观并发用）
  conflict: null,            // 多端冲突提示状态
};

let settingsTimer = null;
let layoutTimer = null;
// 本书独立排版：服务端持久化（失败不阻断，本地 localStorage 兜底）
function layoutPayload() {
  const s = R.settings, o = {};
  if (Number.isFinite(+s.fs)) o.fs = Math.round(+s.fs);
  if (Number.isFinite(+s.lh)) o.lh = Math.round(+s.lh * 100) / 100;
  if (Number.isFinite(+s.w)) o.w = Math.round(+s.w);
  if (Number.isFinite(+s.margin)) o.margin = Math.round(+s.margin);
  if (s.th) o.th = String(s.th);
  if (["serif", "sans", "kai"].includes(s.ff)) o.ff = s.ff;
  o.dp = !!s.dp;
  o.justify = s.align !== 'left';
  return o;
}
function syncBookLayoutServer() {
  if (!R.book) return;
  const id = R.book.id;
  clearTimeout(layoutTimer);
  if (R.ownFmt) {
    layoutTimer = setTimeout(() => {
      api('/api/book/' + id + '/layout', { method: 'POST', retry: 1, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ layout: layoutPayload() }) })
        .catch(() => {}); // 服务端暂不可用/校验拒绝：保留本机覆盖，不打扰阅读
    }, 500);
  } else {
    layoutTimer = setTimeout(() => {
      api('/api/book/' + id + '/layout', { method: 'DELETE', retry: 1 }).catch(() => {});
    }, 500);
  }
}
async function fetchBookLayoutServer(id) {
  if (!id) return null;
  try {
    const d = await api('/api/book/' + id + '/layout');
    if (d && d.layout && typeof d.layout === 'object') return d.layout;
  } catch (e) { /* 服务端无此契约/离线：回退本机与全局 */ }
  return null;
}
function saveReaderSettings(syncServer) {
  // 独立排版覆盖写入本书键；全局设置写入全局键
  if (R.ownFmt && R.book) writeBookFmt(R.book.id, R.settings);
  else { try { localStorage.setItem('shuge_reader', JSON.stringify(R.settings)); } catch (e) {} }
  syncBookLayoutServer();
  if (syncServer === false) return;
  clearTimeout(settingsTimer);
  settingsTimer = setTimeout(() => { post('/api/settings/reader', { settings: R.settings }).catch(() => {}); }, 800);
}
/* ---------- 排版变化保锚点：重绘前捕获可视区首个文字节点，重绘后恢复 ---------- */
function captureReaderAnchor() {
  const sc = $('#r-scroll'), c = $('#r-content');
  if (!sc || !c || !R.open) return null;
  const ps = Array.from(c.querySelectorAll('p'));
  const ratio = sc.scrollTop / Math.max(1, sc.scrollHeight);
  if (!ps.length) return { ratio: ratio };
  const viewTop = sc.scrollTop;
  for (let i = 0; i < ps.length; i++) {
    const top = ps[i].getBoundingClientRect().top + sc.scrollTop;
    if (top >= viewTop - 6) return { idx: i, ratio: ratio };
  }
  return { ratio: ratio };
}
function restoreReaderAnchor(a) {
  if (!a) return;
  const sc = $('#r-scroll'); if (!sc) return;
  const ps = Array.from($('#r-content').querySelectorAll('p'));
  if (a.idx != null && ps[a.idx]) {
    const top = ps[a.idx].getBoundingClientRect().top + sc.scrollTop;
    sc.scrollTop = Math.max(0, top - 12);
  } else if (a.ratio != null) {
    sc.scrollTop = a.ratio * sc.scrollHeight;
  }
}

/* ---------- TXT 编码手动覆盖 ---------- */
const ENC_OPTIONS = [['auto', '自动检测'], ['utf-8', 'UTF-8'], ['gbk', 'GBK'], ['gb18030', 'GB18030'], ['big5', 'Big5'], ['utf-16', 'UTF-16']];
function refreshEncodingRow() {
  const row = $('#r-enc-row'); if (!row) return;
  const show = R.kind === 'txt';
  row.style.display = show ? '' : 'none';
  refreshEncodingLabel();
}
function refreshEncodingLabel() {
  const hint = $('#r-enc-hint'); if (!hint) return;
  const parts = [];
  if (R.detectedEncoding) parts.push('当前识别：' + String(R.detectedEncoding).toUpperCase());
  parts.push('切错编码不会改动原文件');
  hint.textContent = parts.join(' · ');
}
async function switchEncoding(v) {
  if (!R.book || R.kind !== 'txt') return;
  v = String(v || 'auto');
  if (!ENC_OPTIONS.some(o => o[0] === v)) v = 'auto';
  if (v === R.encoding) return;
  const prev = R.encoding;
  R.encoding = v;
  // 1) 先把偏好保存到服务端；失败不阻断本机切换（原文件始终不改）
  try { await post('/api/book/' + R.book.id + '/encoding', { encoding: v }); }
  catch (e) { toast('编码偏好保存未成功（' + (e.human || e.message || '网络问题') + '），本次切换仍在本机生效'); }
  // 2) 丢弃旧编码章节缓存，按新编码重取当前章；保留章节号、段落锚点、批注与书签
  if (R.cacheBook === R.book.id) R.cache = new Map();
  const anchor = captureReaderAnchor();
  try {
    await loadChapter(R.idx, R.frac, false);
    restoreReaderAnchor(anchor);
  } catch (e) {
    R.encoding = prev;
    toast('按该编码读取失败，已保留原显示；原文件未改动');
  }
}

/* ---------- EPUB 安全内链 / 脚注尾注浮层 ---------- */
const FN_ID_RE = /^(fn|note|endnote|footnote|note-?\d+|fn\d+|ref-?\d+)/i;
function isFootnoteTarget(el) {
  if (!el || !el.tagName) return false;
  const tag = (el.tagName || '').toLowerCase();
  if (tag === 'aside') return true;
  const id = (el.id || '').toLowerCase();
  if (FN_ID_RE.test(id)) return true;
  const dtp = (el.getAttribute('data-epub-type') || '').toLowerCase();
  if (/footnote|endnote|annotation/.test(dtp)) return true;
  return false;
}
async function resolveEpubLink(href) {
  // 先问后端解析器；契约未就绪或离线时，本地兜底识别 #本章锚点
  try {
    const qs = 'from=' + encodeURIComponent(R.idx) + '&href=' + encodeURIComponent(href);
    const d = await api('/api/book/' + R.book.id + '/resolve-link?' + qs);
    if (d && d.kind) return d;
  } catch (e) { /* fall through */ }
  if (!href) return { kind: 'missing' };
  if (href.charAt(0) === '#') return { kind: 'anchor', index: R.idx, anchor: href.slice(1) };
  return { kind: 'missing' };
}
async function fetchChapterHtml(i) {
  const cached = chapterCacheGet(R.book.id, i);
  if (cached && cached.html) return cached.html;
  try {
    const d = await api('/api/book/' + R.book.id + '/content/' + i);
    if (d && !d.error) { chapterCachePut(R.book.id, i, d); return d.html || ''; }
  } catch (e) { /* ignore */ }
  return '';
}
function probeElement(html, anchor) {
  if (!anchor) return null;
  const t = document.createElement('div'); t.innerHTML = html || '';
  let el = null;
  try { el = t.querySelector('#' + CSS.escape(anchor)); } catch (e) { el = null; }
  if (!el) el = t.querySelector('[id="' + anchor.replace(/"/g, '') + '"]');
  return el ? { el: el } : null;
}
function scrollToAnchorEl(el, flash) {
  const sc = $('#r-scroll'); if (!sc) return;
  const top = el.getBoundingClientRect().top + sc.scrollTop - 24;
  sc.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
  if (flash) {
    el.classList.remove('epub-anchor-flash'); void el.offsetWidth;
    el.classList.add('epub-anchor-flash');
    setTimeout(() => el.classList.remove('epub-anchor-flash'), 1500);
  }
}
async function handleEpubLink(href) {
  if (!R.book || !href) return;
  const res = await resolveEpubLink(href);
  if (!res || res.kind === 'external' || res.blocked === true) { toast('外部链接已被安全拦截，不会打开或加载'); return; }
  if (res.kind === 'missing') { toast('没有找到这个链接对应的章节或注释'); return; }
  if (res.kind === 'aux') {
    // 非线性 spine（linear=no）的注释/尾注/附页：按需读取，在浮层中打开，不打断正文阅读顺序
    let auxHtml = '';
    try {
      const d = await api('/api/book/' + R.book.id + '/aux?p=' + encodeURIComponent(res.path || ''));
      if (d && !d.error) auxHtml = d.html || '';
    } catch (e) { /* 读取失败按缺失提示 */ }
    if (!auxHtml) { toast('没有找到这个链接对应的章节或注释'); return; }
    const probe = probeElement(auxHtml, res.anchor);
    if (probe && isFootnoteTarget(probe.el)) { openNoteOverlay(probe.el, '注释'); return; }
    if (probe) { openNoteOverlay(probe.el, '附页'); return; }
    const holder = document.createElement('div'); holder.innerHTML = auxHtml;
    if ((holder.textContent || '').trim()) { openNoteOverlay(holder, '附页'); return; }
    toast('没有找到这个链接对应的章节或注释'); return;
  }
  const index = Number.isFinite(+res.index) ? +res.index : R.idx;
  const anchor = res.anchor || '';
  if (index === R.idx) {
    const el = anchor ? document.getElementById(anchor) : null;
    if (el && isFootnoteTarget(el)) { openNoteOverlay(el); return; }
    R.pendingNotePos = null;
    if (el) { scrollToAnchorEl(el, true); return; }
    toast('没有找到这个链接对应的位置'); return;
  }
  // 跨章：先取目标章正文判断是否脚注/尾注块
  const targetHtml = await fetchChapterHtml(index);
  const probe = probeElement(targetHtml, anchor);
  if (probe && isFootnoteTarget(probe.el)) {
    openNoteOverlay(probe.el, R.chapters[index] ? R.chapters[index].t : '注释');
    return;
  }
  // 普通跨章链接：切章后滚动到锚点（loadChapter 内照常保存进度）
  R.pendingNotePos = null;
  await gotoChapter(index, 0);
  if (anchor) { const el = document.getElementById(anchor); if (el) scrollToAnchorEl(el, true); }
}
function openNoteOverlay(el, title) {
  const sc = $('#r-scroll');
  // 位置在点击瞬间同步记录（异步解析链接期间阅读器可能重排/滚动复位），关闭时据此回到原位
  const pending = R.pendingNotePos || null;
  R.pendingNotePos = null;
  R.noteOverlay = pending || { chapter: R.idx, scrollTop: sc ? sc.scrollTop : 0, frac: R.frac };
  const body = $('#r-note-body'); if (!body) return;
  body.innerHTML = '';
  const clone = el.cloneNode(true);
  body.appendChild(clone);
  const t = $('#r-note-title'); if (t) t.textContent = title || '注释';
  $('#r-note').classList.add('on');
  body.scrollTop = 0;
}
function closeNoteOverlay() {
  const ov = R.noteOverlay; if (!ov) return;
  $('#r-note').classList.remove('on');
  R.noteOverlay = null;
  // 浮层不切换阅读章节；回到原滚动偏移，进度不被改动
  if (R.idx === ov.chapter) { const sc = $('#r-scroll'); if (sc) sc.scrollTop = ov.scrollTop; }
  updatePct();
}

function applyReaderSettings(opts) {
  const rd = $('#reader');
  if (!rd) return;
  const keepAnchor = !!(opts && opts.keepAnchor);
  const anchor = keepAnchor ? captureReaderAnchor() : null;
  const th = RTHEMES[R.settings.th] || RTHEMES.paper;
  rd.dataset.rtheme = R.settings.th;
  const bg = R.settings.customBg || th.bg;
  rd.style.setProperty('--rbg', bg); rd.style.setProperty('--rtx', th.tx); rd.style.setProperty('--rline', th.line);
  rd.style.setProperty('--rfs', R.settings.fs + 'px'); rd.style.setProperty('--rlh', R.settings.lh);
  rd.style.setProperty('--rw', R.settings.w + 'px'); rd.style.setProperty('--rff', RFF[R.settings.ff] || RFF.serif);
  rd.style.setProperty('--rds', (R.settings.ds != null ? R.settings.ds : 0.95) + 'em');
  rd.style.setProperty('--rind', (R.settings.ind ? '2em' : '0'));
  const c = $('#r-content');
  if (c) {
    c.classList.toggle('dp', !!R.settings.dp && (R.kind === 'epub' || R.kind === 'txt'));
    c.style.paddingLeft = R.settings.margin + 'px';
    c.style.paddingRight = R.settings.margin + 'px';
    c.dataset.align = R.settings.align === 'left' ? 'left' : 'justify';
  }
  // 壁纸：只从本地缓存读取，不联网；未选/已恢复默认时清除
  const wpLayer = $('#r-wplayer');
  if (R.settings.wpOn && R.wpUrl) {
    rd.classList.add('has-wp');
    rd.style.setProperty('--rwpdim', String(R.settings.wpDim != null ? R.settings.wpDim : 0.45));
    if (wpLayer) {
      const dim = R.settings.wpDim != null ? R.settings.wpDim : 0.45;
      wpLayer.style.backgroundImage = 'linear-gradient(rgba(0,0,0,' + dim + '),rgba(0,0,0,' + dim + ')),url("' + R.wpUrl + '")';
      wpLayer.style.filter = R.settings.wpBlur ? ('blur(' + R.settings.wpBlur + 'px)') : 'none';
    }
  } else {
    rd.classList.remove('has-wp');
    rd.style.removeProperty('--rwp');
    if (wpLayer) { wpLayer.style.backgroundImage = ''; wpLayer.style.filter = 'none'; }
  }
  const wpv = $('#r-set .wp-prev'); if (wpv) { if (R.settings.wpOn && R.wpUrl) { wpv.classList.add('on'); wpv.style.backgroundImage = 'url("' + R.wpUrl + '")'; } else { wpv.classList.remove('on'); wpv.style.backgroundImage = ''; } }
  $$('#r-set [data-wpdim]').forEach(x => x.classList.toggle('on', Math.abs(+x.dataset.wpdim - (+R.settings.wpDim || 0.45)) < 0.04));
  const set = $('#r-set');
  if (set) {
    $$('#r-set [data-th]').forEach(x => x.classList.toggle('on', x.dataset.th === R.settings.th));
    $$('#r-set [data-lh]').forEach(x => x.classList.toggle('on', +x.dataset.lh === +R.settings.lh));
    $$('#r-set [data-w]').forEach(x => x.classList.toggle('on', +x.dataset.w === +R.settings.w));
    $$('#r-set [data-ff]').forEach(x => x.classList.toggle('on', x.dataset.ff === R.settings.ff));
    $$('#r-set [data-dp]').forEach(x => x.classList.toggle('on', (x.dataset.dp === '1') === !!R.settings.dp));
    $$('#r-set [data-ds]').forEach(x => x.classList.toggle('on', Math.abs(+x.dataset.ds - (+R.settings.ds || 0.95)) < 0.05));
    $$('#r-set [data-ind]').forEach(x => x.classList.toggle('on', (+x.dataset.ind === 1) === !!R.settings.ind));
    $$('#r-set [data-ff]').forEach(x => x.classList.toggle('on', x.dataset.ff === R.settings.ff));
    $$('#r-set [data-th]').forEach(x => x.textContent = (x.dataset.th === 'night' ? '🌙 夜间' : (x.dataset.th === 'paper' ? '☀ 白天' : RTHEMES[x.dataset.th].label)));
    const fv = $('#fs-val'); if (fv) fv.textContent = R.settings.fs;
  }
  if (anchor) requestAnimationFrame(() => restoreReaderAnchor(anchor));
}
/* ---------- 阅读壁纸：仅本地压缩保存（IndexedDB），严格校验真实图片格式，拒绝 SVG/HTML ---------- */
const WP_DB = 'shuge_wallpaper', WP_STORE = 'kv', WP_KEY = 'reader_bg';
function wpIdb() {
  return new Promise((resolve, reject) => {
    try {
      const rq = indexedDB.open(WP_DB, 1);
      rq.onupgradeneeded = () => { try { rq.result.createObjectStore(WP_STORE); } catch (e) {} };
      rq.onsuccess = () => resolve(rq.result);
      rq.onerror = () => reject(rq.error || new Error('idb'));
    } catch (e) { reject(e); }
  });
}
async function wpGet() {
  try {
    if (!window.indexedDB) return null;
    const db = await wpIdb();
    return await new Promise((resolve) => {
      try {
        const tx = db.transaction(WP_STORE, 'readonly'); const rq = tx.objectStore(WP_STORE).get(WP_KEY);
        rq.onsuccess = () => resolve(typeof rq.result === 'string' ? rq.result : null); rq.onerror = () => resolve(null);
      } catch (e) { resolve(null); }
    });
  } catch (e) { return null; }
}
async function wpPut(dataUrl) {
  if (!window.indexedDB) return false;
  try {
    const db = await wpIdb();
    await new Promise((resolve, reject) => {
      try {
        const tx = db.transaction(WP_STORE, 'readwrite'); tx.objectStore(WP_STORE).put(dataUrl, WP_KEY);
        tx.oncomplete = () => resolve(true); tx.onerror = () => reject(tx.error || new Error('idb')); tx.onabort = () => reject(tx.error || new Error('idb'));
      } catch (e) { reject(e); }
    });
    return true;
  } catch (e) { return false; }
}
async function wpDel() { try { if (!window.indexedDB) return; const db = await wpIdb(); await new Promise((resolve) => { try { const tx = db.transaction(WP_STORE, 'readwrite'); tx.objectStore(WP_STORE).delete(WP_KEY); tx.oncomplete = () => resolve(); tx.onerror = () => resolve(); } catch (e) { resolve(); } }); } catch (e) {} }
async function wpLoad() {
  if (!R.settings.wpOn) { R.wpUrl = null; return; }
  const u = await wpGet();
  R.wpUrl = (typeof u === 'string' && u.startsWith('data:image/') && u.length < 5 * 1024 * 1024) ? u : null;
  if (!R.wpUrl) { R.settings.wpOn = false; }
}
function magicImageKind(u8) {
  if (u8.length >= 3 && u8[0] === 0xFF && u8[1] === 0xD8 && u8[2] === 0xFF) return 'image/jpeg';
  if (u8.length >= 8 && u8[0] === 0x89 && u8[1] === 0x50 && u8[2] === 0x4E && u8[3] === 0x47 && u8[4] === 0x0D && u8[5] === 0x0A && u8[6] === 0x1A && u8[7] === 0x0A) return 'image/png';
  if (u8.length >= 6 && u8[0] === 0x47 && u8[1] === 0x49 && u8[2] === 0x46 && u8[3] === 0x38 && (u8[4] === 0x37 || u8[4] === 0x39) && u8[5] === 0x61) return 'image/gif';
  if (u8.length >= 12 && u8[0] === 0x52 && u8[1] === 0x49 && u8[2] === 0x46 && u8[3] === 0x46 && u8[8] === 0x57 && u8[9] === 0x45 && u8[10] === 0x42 && u8[11] === 0x50) return 'image/webp';
  return '';
}
async function onPickWallpaper(file) {
  if (!file) return;
  try {
    if (file.size > 20 * 1024 * 1024) { toast('这张图片太大了，换一张小一点的照片试试（最多 20 MB）'); return; }
    const buf = await file.slice(0, 16).arrayBuffer();
    const u8 = new Uint8Array(buf);
    const kind = magicImageKind(u8);
    if (!kind) { toast('这张图片不能用，请换一张 JPG 或 PNG 图片（SH-WALL-001）'); return; }
    const url = URL.createObjectURL(new Blob([await file.arrayBuffer()], { type: kind }));
    const img = await new Promise((resolve, reject) => { const im = new Image(); im.onload = () => resolve(im); im.onerror = () => reject(new Error('decode')); im.src = url; });
    if (!img.naturalWidth || !img.naturalHeight || img.naturalWidth * img.naturalHeight > 60000000) { URL.revokeObjectURL(url); toast('这张图片不能用，换一张普通照片试试（SH-WALL-001）'); return; }
    let maxSide = 1600, q = 0.82, out = '';
    for (let attempt = 0; attempt < 3; attempt++) {
      const sc = Math.min(1, maxSide / Math.max(img.naturalWidth, img.naturalHeight));
      const w = Math.max(1, Math.round(img.naturalWidth * sc)), h = Math.max(1, Math.round(img.naturalHeight * sc));
      const cv = document.createElement('canvas'); cv.width = w; cv.height = h;
      const ctx = cv.getContext('2d'); if (!ctx) throw new Error('canvas');
      ctx.fillStyle = '#111'; ctx.fillRect(0, 0, w, h); ctx.drawImage(img, 0, 0, w, h);
      out = cv.toDataURL('image/jpeg', q);
      if (out.length <= 1.8 * 1024 * 1024) break;
      maxSide = Math.round(maxSide * 0.78); q = Math.max(0.6, q - 0.08);
    }
    URL.revokeObjectURL(url);
    if (!out.startsWith('data:image/jpeg;base64,') || out.length > 4 * 1024 * 1024) { toast('这张图片太大了，换一张小一点的照片试试（SH-WALL-002）'); return; }
    const saved = await wpPut(out);
    if (!saved) { toast('浏览器不允许保存这张壁纸，或空间不够（SH-WALL-003）'); return; }
    R.wpUrl = out; R.settings.wpOn = true; saveReaderSettings(true); applyReaderSettings();
    toast('壁纸已换好');
  } catch (e) { toast('这张图片不能用，请换一张 JPG 或 PNG 图片（SH-WALL-001）'); }
}
async function resetWallpaper() {
  await wpDel(); R.wpUrl = null; R.settings.wpOn = false; R.settings.wpDim = 0.45;
  saveReaderSettings(true); applyReaderSettings(); toast('已恢复默认背景');
}

function buildSettingsPanel() {
  const thBtns = Object.keys(RTHEMES).map(k => '<button class="swatch" data-th="' + k + '" style="background:' + RTHEMES[k].sw + '" title="' + RTHEMES[k].label + '"></button>').join('');
  const s = R.settings;
  $('#r-set').innerHTML =
    '<div class="set-row"><span class="lab">本书排版</span><div class="opt"><button data-bookfmt="on" class="' + (R.ownFmt ? 'on' : '') + '">独立排版</button><button data-bookfmt="off" class="' + (R.ownFmt ? '' : 'on') + '">跟随全局</button></div></div>' +
    '<div class="set-row" id="r-enc-row" style="display:' + (R.kind === 'txt' ? '' : 'none') + '"><span class="lab">编码</span><select class="r-enc-sel" id="r-enc" aria-label="TXT 文件编码">' +
      ENC_OPTIONS.map(o => '<option value="' + o[0] + '"' + (R.encoding === o[0] ? ' selected' : '') + '>' + o[1] + '</option>').join('') +
    '</select><div class="enc-hint" id="r-enc-hint"></div></div>' +
    '<div class="set-row"><span class="lab">字号</span><div class="opt" style="align-items:center"><button data-fs="-1">A-</button><span class="fs-val" id="fs-val">' + s.fs + '</span><button data-fs="1">A+</button></div></div>' +
    '<div class="set-row"><span class="lab">行距</span><div class="opt"><button data-lh="1.65">紧</button><button data-lh="1.9">标准</button><button data-lh="2.2">松</button></div></div>' +
    '<div class="set-row"><span class="lab">段距</span><div class="opt"><button data-ds="0.6">紧凑</button><button data-ds="0.95">标准</button><button data-ds="1.35">宽松</button></div></div>' +
    '<div class="set-row"><span class="lab">首行缩进</span><div class="opt"><button data-ind="1">缩进两字</button><button data-ind="0">不缩进</button></div></div>' +
    '<div class="set-row"><span class="lab">版心</span><div class="opt"><button data-w="600">窄</button><button data-w="720">中</button><button data-w="880">宽</button></div></div>' +
    '<div class="set-row"><span class="lab">字体</span><div class="opt"><button data-ff="serif">宋体</button><button data-ff="sans">黑体</button><button data-ff="kai">楷体</button><button data-ff="system">默认</button></div></div>' +
    '<div class="set-row"><span class="lab">底色</span><div class="opt">' + thBtns + '</div></div>' +
    '<div class="set-row"><span class="lab">对齐</span><div class="opt"><button data-align="justify">两端</button><button data-align="left">靠左</button></div></div>' +
    '<div class="set-row"><span class="lab">双页</span><div class="opt"><button data-dp="0">单页</button><button data-dp="1">双页</button></div></div>' +
    '<div class="set-row" data-feature="reader_wallpaper" style="flex-wrap:wrap"><span class="lab">阅读壁纸</span><div class="opt" style="flex-wrap:wrap"><button data-wp="pick">选本机图片</button><button data-wp="reset">恢复默认</button></div>' +
      '<div class="wp-prev" id="wp-prev"></div>' +
      '<div class="hint" style="margin:0;width:100%">照片只压小后存在这台设备上，不会上传、不会联网。</div>' +
      '<div class="opt" style="margin-top:6px"><span style="font-size:12px;opacity:.7;margin-right:6px">暗化</span><button data-wpdim="0.25">浅</button><button data-wpdim="0.45">中</button><button data-wpdim="0.65">深</button></div></div>';
  applyReaderSettings({ keepAnchor: false });
}

function stopTts() { R.tts.active = false; try { window.speechSynthesis && speechSynthesis.cancel(); } catch (e) {} const b = $('#r-tts-btn'); if (b) b.classList.remove('on'); }
function stopPdf() { try { if (R.pdf && R.pdf.destroy) R.pdf.destroy(); } catch (e) {} R.pdf = null; }
function hideSelbar() { const b = $('#r-selbar'); if (b) b.classList.remove('on'); R.sel = null; }
function toggleChrome(force) {
  const rd = $('#reader'); if (!rd) return;
  const off = (typeof force === 'boolean') ? force : !rd.classList.contains('chrome-off');
  rd.classList.toggle('chrome-off', off);
}
function syncProgSlider() {
  const sl = $('#r-prog'), tx = $('#r-prog-t');
  if (sl && document.activeElement !== sl) sl.value = String(Math.round((R.frac || 0) * 1000));
  if (tx) tx.textContent = R.kind === 'pdf' || R.kind === 'cbz' ? (Math.round(R.pct || 0) + '%') : (Math.round((R.frac || 0) * 100) + '%');
}

async function openReader(id, opt) {
  let b = S.books.find(x => x.id === id);
  if (!b) { try { const d = await api('/api/book/' + id); b = d.book; } catch (e) { toast('打开失败：' + e.message); return; } }
  if (b.broken) { toast('这个文件是残缺的（没下载完整），无法阅读'); return; }
  R.book = b; R.open = true; R.kind = ''; R.idx = 0; R.pct = b.pct || 0; R.frac = 0;
  R.chapters = []; R.total = 0; R.bookmarks = []; R.annotations = []; R.searchHits = []; R.searchQuery = '';
  R.activeSecs = 0; R.lastTrack = Date.now(); R.lastActive = Date.now(); R.lastRev = (b && b.rev != null) ? b.rev : null; R.conflict = null;
  // 先恢复全局排版，再叠加本书独立排版覆盖（若有）
  let g = {}; try { g = JSON.parse(localStorage.getItem('shuge_reader') || '{}'); } catch (e) {}
  R.settings = cleanReaderSettings(g);
  const bf = readBookFmt(b.id);
  if (bf) { R.settings = cleanReaderSettings(Object.assign({}, R.settings, bf)); R.ownFmt = true; }
  else {
    // 本机无覆盖：尝试从服务端还原本书独立排版（清过本机缓存 / 换设备后仍可恢复）
    const sv = await fetchBookLayoutServer(b.id);
    if (sv) { R.settings = cleanReaderSettings(Object.assign({}, R.settings, sv)); R.ownFmt = true; }
    else { R.ownFmt = false; }
  }
  // TXT 编码偏好：优先服务端保存值，缺省 auto
  R.encoding = 'auto'; R.detectedEncoding = '';
  try {
    const encInfo = await api('/api/book/' + b.id + '/encoding');
    if (encInfo && encInfo.encoding) R.encoding = String(encInfo.encoding);
  } catch (e) { /* 契约未就绪/离线：沿用 auto */ }
  if (R.cacheBook !== b.id) { R.cache = new Map(); R.cacheBook = b.id; }
  R.pendingChapter = opt && opt.chapter != null ? opt.chapter : null;
  R.pendingSnip = opt && opt.snip ? opt.snip : '';
  R.pendingAnchor = opt && opt.anchor != null && !isNaN(+opt.anchor) && +opt.anchor >= 0 ? +opt.anchor : null;
  R.annLocated = {};
  R.searchPos = -1; R.searchReturn = null; R.searchOrigin = null;
  stopTts(); stopPdf(); hideSelbar(); hideNotebox(); closeDictLookup();
  if (opt && opt.ret !== false) { window.__rReturn = null; }
  const rd = $('#reader'); rd.className = 'on';
  buildSettingsPanel();
  $('#r-title').textContent = b.title || b.name;
  $('#r-chsub').textContent = '';
  $('#r-pct').textContent = Math.round(b.pct || 0) + '%';
  $('#r-bar').style.width = (b.pct || 0) + '%';
  $('#r-panel').classList.remove('open'); $('#r-set').classList.remove('open');
  $('#r-pdfbar').classList.remove('on'); $('#r-pdfwrap').style.display = 'none'; $('#r-pdfwrap').classList.remove('night');
  $('#r-pdfbox').style.display = 'none'; $('#r-pdfbox').src = 'about:blank';
  $('#r-content').className = ''; $('#r-content').style.display = ''; $('#r-end').style.display = 'flex';
  $('#r-prev').style.display = ''; $('#r-next').style.display = ''; $('#r-chnum').style.display = '';
  $('#r-content').innerHTML = '<div class="r-loading">正在打开…</div>';
  $('#r-scroll').scrollTop = 0;
  if (R.settings.wpOn && !R.wpUrl) wpLoad().then(() => { if (R.open) applyReaderSettings(); });
  R.lastTrack = Date.now();
  if (b.ext === 'pdf') { R.kind = 'pdf'; return openPdfReader(b); }
  markReading(b);
  try {
    // 目录与第一页正文同时请求，先到先用；正文进章节缓存，切章/重开秒出
    const guessIdx = (R.pendingChapter != null) ? Math.max(0, R.pendingChapter) : Math.max(0, b.cur || 0);
    let firstP = null;
    if (b.ext === 'epub' || TEXT_EXT_LIST.includes(b.ext)) {
      let firstUrl = '/api/book/' + id + '/content/' + guessIdx;
      if (b.ext === 'txt' && R.encoding && R.encoding !== 'auto') firstUrl += '?enc=' + encodeURIComponent(R.encoding);
      firstP = api(firstUrl).catch(() => null);
    }
    const toc = await api('/api/book/' + id + '/toc');
    if (!R.open || R.book !== b) return;
    R.kind = toc.kind;
    if (toc.kind === 'error') { $('#r-content').innerHTML = '<div class="r-loading">无法打开这本书：' + esc(toc.error || '未知错误') + '</div>'; return; }
    if (toc.kind === 'ext') { R.kind = 'ext'; return openExtReader(b, toc.message); }
    R.chapters = toc.chapters || []; R.total = toc.total || R.chapters.length;
    refreshEncodingRow();
    if (!R.total) { $('#r-content').innerHTML = '<div class="r-loading">这本书没有可显示的章节。</div>'; return; }
    let cur = Math.min(Math.max(0, b.cur || 0), R.total - 1);
    let frac = Math.max(0, Math.min(0.999, ((b.pct || 0) / 100) * R.total - cur));
    // 进度冲突合并：本地备份比服务器新（断网/强杀/上送失败）时，以本地最新有效进度为准，服务器进度作兜底
    const lp = readLocalPos(id);
    if (lp) {
      let useLocal = false;
      if (!(b.cur || b.pct) && (lp.chapter > 0 || lp.pct > 0)) useLocal = true;
      else if (lp.ts && lp.ts > ((b.last_read || 0) * 1000) + 1500) useLocal = true;
      else if (lp.chapter === cur && Math.abs(lp.pct - (b.pct || 0)) > 0.5 && lp.ts > ((b.last_read || 0) * 1000)) useLocal = true;
      if (useLocal && lp.chapter < R.total) {
        cur = Math.min(Math.max(0, lp.chapter), R.total - 1);
        frac = Math.max(0, Math.min(0.999, lp.frac || 0));
        b.cur = cur; b.pct = lp.pct || 0;
        // 把本地更新的位置补传给服务器（不打断开书）
        try { queueProgress(b.id, { chapter: cur, pct: lp.pct || 0, frac: frac }); setTimeout(flushProgressQueue, 1200); } catch (e) {}
      }
    }
    if (R.pendingChapter != null) { cur = Math.min(Math.max(0, R.pendingChapter), R.total - 1); frac = 0; }
    R.idx = cur; R.pct = b.pct || 0;
    if (firstP && cur === guessIdx) {
      const fd = await firstP;
      if (fd && !fd.error) chapterCachePut(id, cur, fd);
    }
    await loadChapter(cur, frac, true);
    api('/api/book/' + id + '/annotations').then(d => {
      if (R.book === b) { R.annotations = d.items || []; applyAnnotations(); if (R.panelTab === 'ann' && $('#r-panel').classList.contains('open')) renderPanelList(); }
    }).catch(() => {});
    api('/api/book/' + id).then(d => {
      if (R.book === b) { R.bookmarks = d.bookmarks || []; if (R.panelTab === 'bm' && $('#r-panel').classList.contains('open')) renderPanelList(); }
    }).catch(() => {});
  } catch (e) { $('#r-content').innerHTML = '<div class="r-loading">加载失败：' + esc(e.message) + '</div>'; }
}

let chapterReq = 0;
const EPUB_BASE_CSS = [
  '#r-content{max-width:var(--rw)!important;margin-left:auto!important;margin-right:auto!important;',
  'padding-top:46px!important;padding-bottom:60px!important;background:transparent!important;',
  'box-sizing:border-box!important;color:var(--rtx)!important;font-size:var(--rfs)!important;',
  'line-height:var(--rlh)!important;font-family:var(--rff)!important;}'
].join('');
function setEpubBookCss(el, css) {
  const old = document.getElementById('r-epub-css');
  if (old) old.remove();
  if (!css) return;
  const st = document.createElement('style');
  st.id = 'r-epub-css';
  st.textContent = css + '\n' + EPUB_BASE_CSS;
  // 注入 head 而非 #r-content 内部：避免破坏 :first-child / :nth-child 等原书结构选择器
  (document.head || document.documentElement).appendChild(st);
}
function contentUrl(i) {
  let url = '/api/book/' + R.book.id + '/content/' + i;
  if (R.kind === 'txt' && R.encoding && R.encoding !== 'auto') {
    url += '?enc=' + encodeURIComponent(R.encoding);
  }
  return url;
}
function chapterCachePut(bid, i, data) {
  if (!bid || !data) return;
  if (R.cacheBook !== bid) { R.cacheBook = bid; R.cache = new Map(); }
  R.cache.set(i, data);
  while (R.cache.size > 12) { const k = R.cache.keys().next().value; R.cache.delete(k); }
}
function chapterCacheGet(bid, i) {
  return (R.cacheBook === bid && R.cache && R.cache.has(i)) ? R.cache.get(i) : null;
}
function prefetchChapters(from) {
  if (!R.book || (R.kind !== 'epub' && R.kind !== 'txt')) return;
  const bid = R.book.id;
  [from + 1, from - 1].forEach(i => {
    if (i < 0 || i >= R.total) return;
    if (chapterCacheGet(bid, i)) return;
    api(contentUrl(i)).then(d => { if (R.book && R.book.id === bid && d && !d.error) chapterCachePut(bid, i, d); }).catch(() => {});
  });
}
function pulseChapterMotion(el) {
  if (!el) return;
  el.classList.remove('motion-chapter-in');
  if (document.body.classList.contains('reduce-motion')) return;
  if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  void el.offsetWidth;
  el.classList.add('motion-chapter-in');
}
async function loadChapter(i, frac, first) {
  if (!R.book || i < 0 || i >= R.total) return;
  const b = R.book;
  R.idx = i;
  const req = ++chapterReq;
  const el = $('#r-content');
  if (R.kind === 'cbz') {
    setEpubBookCss(el, '');
    el.innerHTML = '<div style="text-align:center"><img src="/api/book/' + b.id + '/cbz/' + i + '" style="max-width:100%;display:inline-block" alt=""></div>';
    pulseChapterMotion(el);
    $('#r-chsub').textContent = (R.chapters[i] ? R.chapters[i].t : '') + '  ·  ' + (i + 1) + ' / ' + R.total;
    $('#r-chnum').textContent = (i + 1) + ' / ' + R.total + ' 页';
    $('#r-prev').disabled = i <= 0; $('#r-next').disabled = i >= R.total - 1;
    $('#r-scroll').scrollTop = 0;
    updatePct(); saveProgress();
    highlightToc();
    return;
  }
  let data = chapterCacheGet(b.id, i);
  if (!data && !first) el.innerHTML = '<div class="r-loading">载入中…</div>';
  try {
    if (!data) { data = await api(contentUrl(i)); if (data && !data.error) chapterCachePut(b.id, i, data); }
    if (req !== chapterReq || R.book !== b) return;
    if (R.kind === 'epub') {
      el.innerHTML = data.html || '<p>（本章无内容）</p>';
      setEpubBookCss(el, data.css || '');
    } else {
      setEpubBookCss(el, '');
      const raw = (data.text || '').replace(/\r/g, '');
      const paras = raw.split(/\n+/).map(p => p.trim()).filter(Boolean);
      el.innerHTML = paras.length ? paras.map(p => '<p>' + esc(p) + '</p>').join('') : '<p>（本章无内容）</p>';
    }
    if (data && data.encoding) R.detectedEncoding = String(data.encoding);
    applyReaderSettings();
    applyAnnotations();
    refreshEncodingRow();
    pulseChapterMotion(el);
    $('#r-chsub').textContent = (R.chapters[i] ? R.chapters[i].t : '') + '  ·  ' + (i + 1) + ' / ' + R.total;
    $('#r-chnum').textContent = (i + 1) + ' / ' + R.total + ' 章';
    $('#r-prev').disabled = i <= 0; $('#r-next').disabled = i >= R.total - 1;
    const sc = $('#r-scroll'); sc.scrollTop = 0;
    const snip = R.pendingSnip; R.pendingSnip = '';
    requestAnimationFrame(() => {
      if (req !== chapterReq) return;
      if (snip) { const anc = R.pendingAnchor; R.pendingAnchor = null; setTimeout(() => { if (!scrollToText(snip, anc) && anc != null) toast('原文可能已改动，已定位到该批注所在章节'); }, 60); }
      else if (frac && frac > 0) { const max = sc.scrollHeight - sc.clientHeight; if (max > 0) sc.scrollTop = frac * max; }
      updatePct(); saveProgress();
    });
    highlightToc();
    if (R.panelTab === 'ann' && $('#r-panel').classList.contains('open')) renderPanelList();
    setTimeout(() => { if (req === chapterReq) prefetchChapters(i); }, 120);
  } catch (e) { if (req === chapterReq) { setEpubBookCss(el, ''); el.innerHTML = '<div class="r-loading">章节加载失败：' + esc(e.message) + '</div>'; } }
}

function updatePct() {
  if (R.kind === 'cbz' || R.kind === 'pdf') {
    R.pct = R.total ? Math.min(100, ((R.idx + 1) / R.total) * 100) : 0;
    R.frac = 0;
    $('#r-pct').textContent = Math.round(R.pct) + '%';
    $('#r-bar').style.width = R.pct + '%';
    syncProgSlider();
    return;
  }
  const sc = $('#r-scroll'); const max = sc.scrollHeight - sc.clientHeight;
  let frac = max > 8 ? Math.min(1, Math.max(0, sc.scrollTop / max)) : 1;
  if (R.pct >= 99.9 && R.idx >= R.total - 1) frac = 1;
  R.frac = frac;
  const p = R.total > 0 ? Math.min(100, ((R.idx + frac) / R.total) * 100) : 0;
  R.pct = p;
  $('#r-pct').textContent = Math.round(p) + '%';
  $('#r-bar').style.width = p + '%';
  syncProgSlider();
}

let saveTimer = null;
function progKey(id) { return 'shuge_pos_' + id; }
function incognitoReading() { try { return !!(window.XL && XL.state && XL.state().prefs && XL.state().prefs.incognito); } catch (e) { return false; } }
function readLocalPos(id) {
  if (incognitoReading()) return null;
  try { const v = JSON.parse(localStorage.getItem(progKey(id)) || 'null'); if (v && typeof v === 'object' && Number.isFinite(+v.chapter)) return { chapter: Math.max(0, Math.round(+v.chapter)), pct: Math.max(0, Math.min(100, +v.pct || 0)), frac: Math.max(0, Math.min(1, +v.frac || 0)), ts: +v.ts || 0 }; } catch (e) {}
  return null;
}
function saveLocalPos(b, chapter, pct, frac) {
  if (!b || !b.id) return;
  if (incognitoReading()) return;
  try { localStorage.setItem(progKey(b.id), JSON.stringify({ chapter: chapter, pct: Math.round(pct * 10) / 10, frac: Math.round((frac || 0) * 1000) / 1000, ts: Date.now() })); }
  catch (e) { /* 隐私模式/存储满：不打扰阅读，只在首次失败时轻提示 */ if (!saveLocalPos._warned) { saveLocalPos._warned = true; try { toast('阅读进度可能无法保存在本机（浏览器禁用了本地存储）'); } catch (e2) {} } }
}
function progQueueRead() { try { const q = JSON.parse(localStorage.getItem('shuge_progq') || '{}'); return (q && typeof q === 'object' && !Array.isArray(q)) ? q : {}; } catch (e) { return {}; } }
function progQueueWrite(q) { try { localStorage.setItem('shuge_progq', JSON.stringify(q)); } catch (e) {} }
function queueProgress(id, body) {
  if (incognitoReading()) return;
  const q = progQueueRead();
  const old = q[id];
  if (old && old.body && (+old.body.chapter > +body.chapter || (+old.body.chapter === +body.chapter && +old.body.pct > +body.pct))) return; // 只保留更新的位置
  q[id] = { body: body, ts: Date.now() };
  const keys = Object.keys(q);
  if (keys.length > 60) { keys.sort((a, c) => (q[a].ts || 0) - (q[c].ts || 0)); for (let i = 0; i < keys.length - 60; i++) delete q[keys[i]]; }
  progQueueWrite(q);
}
let progFlushing = false;
async function flushProgressQueue() {
  if (progFlushing || !navigator.onLine) return;
  progFlushing = true;
  try {
    const q = progQueueRead();
    for (const id of Object.keys(q)) {
      const body = q[id] && q[id].body; if (!body) { delete q[id]; continue; }
      try {
        const r = await api('/api/book/' + id + '/progress', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
        if (r && r.ok) {
          delete q[id]; progQueueWrite(q);
          const bb = (S.books || []).find(x => x.id === id); if (bb) { bb.cur = body.chapter; bb.pct = body.pct; }
        }
      } catch (e) { break; } // 还是连不上，下次再试
    }
  } finally { progFlushing = false; }
}
const IDLE_MS = 3 * 60 * 1000; // 闲置 3 分钟暂停计时
function markReaderActive() { R.lastActive = Date.now(); }
function readerIsActive() {
  if (document.visibilityState === 'hidden') return false;
  return (Date.now() - R.lastActive) < IDLE_MS;
}
function progressBody(b) {
  const now = Date.now();
  let secs = 0;
  if (readerIsActive()) secs = Math.min(120, Math.max(0, (now - R.lastTrack) / 1000));
  R.activeSecs += secs;
  return { chapter: R.idx, pct: Math.round(R.pct * 10) / 10, frac: Math.round((R.frac || 0) * 1000) / 1000, seconds: secs > 1 ? Math.round(secs * 10) / 10 : 0, base_rev: R.lastRev != null ? R.lastRev : undefined };
}
function sendProgressKeepalive() {
  if (!R.book || !R.total || R.kind === 'ext' || R.kind === 'pdf') return;
  if (incognitoReading()) return;
  try {
    const b = R.book;
    const body = progressBody(b);
    // 本地备份立即写，绝不因网络慢而丢
    try { localStorage.setItem(progKey(b.id), JSON.stringify({ chapter: body.chapter, pct: body.pct, frac: body.frac, ts: Date.now() })); } catch (e) {}
    const headers = { 'Content-Type': 'application/json' };
    if (S.csrf) headers['X-CSRF-Token'] = S.csrf;
    fetch('/api/book/' + b.id + '/progress', { method: 'POST', headers: headers, body: JSON.stringify(body), keepalive: true }).catch(() => { queueProgress(b.id, body); });
  } catch (e) {}
}
/* 多端进度冲突提示条：不打断阅读，可跳过去 / 继续这里 */
function showConflictBanner(current) {
  if (!R.book) return;
  R.conflict = current || null;
  const bar = $('#r-conflict');
  if (!bar) return;
  const ch = (current && current.chapter != null) ? (current.chapter + 1) : '?';
  bar.querySelector('.rc-msg').textContent = '另一台设备已读到第 ' + ch + ' 章';
  bar.classList.add('on');
  bar.dataset.rev = (current && current.rev != null) ? String(current.rev) : '';
}
function hideConflictBanner() {
  const bar = $('#r-conflict'); if (bar) bar.classList.remove('on');
  R.conflict = null;
}
function saveProgress(now) {
  if (!R.book || R.kind === 'ext') return;
  if (!R.total && R.kind !== 'pdf') return;
  if (incognitoReading()) { clearTimeout(saveTimer); return; }
  clearTimeout(saveTimer);
  const doSave = async () => {
    const b = R.book; if (!b) return;
    const body = progressBody(b);
    R.lastTrack = Date.now();
    // 1) 先写本地备份（即时、同步），2) 再 400ms 节流上送，3) 失败入队重试
    saveLocalPos(b, body.chapter, body.pct, body.frac);
    b.cur = body.chapter; b.pct = body.pct;
    try {
      const headers = { 'Content-Type': 'application/json' };
      if (S.csrf) headers['X-CSRF-Token'] = S.csrf;
      const r = await fetch('/api/book/' + b.id + '/progress', { method: 'POST', headers: headers, body: JSON.stringify(body) });
      if (r.status === 409) {
        // 冲突：服务端更新，不覆盖；读取 current 供用户选择
        let j = {}; try { j = await r.json(); } catch (e) {}
        const cur = j.current || (j.error && j.error.current) || null;
        if (j.code === 'SH-PROG-002' || r.status === 409) showConflictBanner(cur);
        queueProgress(b.id, body); // 本地备份队列保留，不丢
        return;
      }
      if (!r.ok) { queueProgress(b.id, body); return; }
      const j = await r.json().catch(() => ({}));
      if (j.rev != null) R.lastRev = j.rev;
      const q = progQueueRead(); if (q[b.id]) { delete q[b.id]; progQueueWrite(q); }
      b.last_read = j.last_read || Date.now() / 1000;
      const prev = b.status; b.status = j.status || b.status;
      if (prev !== b.status) syncSide();
    } catch (e) { queueProgress(b.id, body); }
  };
  if (now === true) return doSave();
  saveTimer = setTimeout(doSave, 400);
}
function markReading(b) {
  if (!R.settings.autoMarkReading) return;
  if (incognitoReading()) return;
  if (b.status === 'unread') {
    b.status = 'reading';
    post('/api/book/' + b.id + '/progress', { chapter: b.cur || 0, pct: b.pct || 0 }).then(r => { if (r && r.status) { b.status = r.status; syncSide(); } }).catch(() => {});
    syncSide();
  }
}
/* 阅读器退出后立即恢复书架：沿用已加载书目同步重绘，避免闪骨架、滚动位置被重置 */
function refreshShelfAfterReaderClose(b) {
  syncSide();
  const v = $('#view');
  const bookViews = ['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'];
  if (!v || S.q || !bookViews.includes(S.view) || !Array.isArray(S.books) || !S.books.length) {
    renderView(true);
    return;
  }
  try {
    if (b && !incognitoReading() && Array.isArray(S.continueBooks) && (b.status === 'reading' || (+b.pct || 0) > 0)) {
      const old = S.continueBooks.find(x => x.id === b.id) || {};
      const item = Object.assign({}, old, { id: b.id, title: b.title || b.name, name: b.name, ext: b.ext, has_cover: b.has_cover, pct: +b.pct || 0 });
      S.continueBooks = [item].concat(S.continueBooks.filter(x => x.id !== b.id)).slice(0, 8);
    }
    const st = v.scrollTop;
    renderBooks(v);
    v.scrollTop = st;
    updateTop();
  } catch (e) {
    renderView(true);
  }
}
function closeReader() {
  if (!R.open) return;
  clearTimeout(saveTimer);
  if (R.book && R.total && R.kind !== 'ext') saveProgress(true);
  stopTts(); stopPdf(); hideSelbar(); hideNotebox(); closeDictLookup();
  try { sendProgressKeepalive(); } catch (e) {}
  R.open = false; R.kind = '';
  const rd = $('#reader');
  if (rd) rd.classList.remove('on', 'xl-immersive', 'chrome-off', 'xl-cursor-hide');
  $('#r-set').classList.remove('open');
  $('#r-pdfbar').classList.remove('on'); $('#r-pdfwrap').style.display = 'none';
  $('#r-pdfbox').style.display = 'none'; $('#r-pdfbox').src = 'about:blank';
  R.pdfReflow = false; R.pdfTextPages = null;
  const rfl = $('#r-pdfreflow'); if (rfl) { rfl.style.display = 'none'; rfl.innerHTML = ''; }
  const stg = $('#r-pdfstage'); if (stg) stg.style.display = '';
  const b = R.book; R.book = null;
  if ($('#modal').classList.contains('on')) closeModal();
  refreshShelfAfterReaderClose(b);
  if (b && b.kind === 'book') syncMetaAfterStateChange();
}
function gotoChapter(i, frac) {
  if (!R.total) { toast('这本书没有可切换的章节'); return; }
  if (i < 0) { toast('已经是第一章了'); return; }
  if (i >= R.total) { toast('已经是最后一章了'); return; }
  loadChapter(i, frac || 0);
}

/* ---------- 批注渲染 / 选择工具条 ---------- */
function collectTextNodes(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
  const nodes = []; let n;
  while ((n = walker.nextNode())) { if (n.nodeValue && n.nodeValue.length && (!n.parentNode || !/^(SCRIPT|STYLE)$/.test(n.parentNode.nodeName))) nodes.push(n); }
  return nodes;
}
function _segsForRange(nodes, best, len) {
  let pos = 0; const segs = [];
  for (const n of nodes) {
    const nlen = n.nodeValue.length;
    const s = Math.max(best, pos), e = Math.min(best + len, pos + nlen);
    if (s < e) segs.push({ node: n, start: s - pos, end: e - pos });
    pos += nlen;
    if (pos >= best + len) break;
  }
  return segs;
}
function findQuoteSegs(root, quote, prefix, suffix, anchor) {
  const nodes = collectTextNodes(root);
  if (!nodes.length || !quote) return null;
  const text = nodes.map(n => n.nodeValue).join('');
  // 首选锚点：章节内字符偏移（重新排版 / 改字号 / 双页不影响 DOM 文本顺序与偏移）
  if (anchor !== undefined && anchor !== null && anchor !== '' && !isNaN(+anchor) && +anchor >= 0) {
    const a = Math.round(+anchor);
    if (text.slice(a, a + quote.length) === quote) {
      const segs = _segsForRange(nodes, a, quote.length);
      return segs.length ? { segs, q: quote } : null;
    }
    const norm = quote.replace(/\s+/g, ' ').trim();
    const wa = Math.max(0, a - 300), wb = Math.min(text.length, a + quote.length + 300);
    const win = text.slice(wa, wb);
    let k = win.indexOf(quote), qlen = quote.length, q = quote;
    if (k < 0 && norm && norm !== quote) { k = win.indexOf(norm); qlen = norm.length; q = norm; }
    if (k >= 0) {
      const segs = _segsForRange(nodes, wa + k, qlen);
      return segs.length ? { segs, q } : null;
    }
  }
  // 回退：原文 + 前后文匹配（旧批注没有锚点时走这里）
  let q = quote;
  let idxs = [], start = 0;
  while (true) { const k = text.indexOf(q, start); if (k < 0) break; idxs.push(k); start = k + Math.max(1, q.length); if (idxs.length > 60) break; }
  if (!idxs.length) {
    const norm = quote.replace(/\s+/g, ' ').trim();
    if (norm && norm !== quote) { q = norm; start = 0; while (true) { const k = text.indexOf(q, start); if (k < 0) break; idxs.push(k); start = k + Math.max(1, q.length); if (idxs.length > 60) break; } }
  }
  if (!idxs.length) return null;
  let best = idxs[0];
  if (idxs.length > 1) {
    for (const k of idxs) {
      const before = text.slice(Math.max(0, k - 30), k), after = text.slice(k + q.length, k + q.length + 30);
      let score = 0;
      if (prefix && before.endsWith(prefix.slice(-15))) score++;
      if (suffix && after.startsWith(suffix.slice(0, 15))) score++;
      if (score >= 1) { best = k; break; }
    }
  }
  const segs = _segsForRange(nodes, best, q.length);
  return segs.length ? { segs, q } : null;
}
function wrapSegs(segs, color, annId, flash) {
  for (const seg of segs) {
    const node = seg.node; if (!node || !node.parentNode) continue;
    const val = node.nodeValue;
    const before = val.slice(0, seg.start), mid = val.slice(seg.start, seg.end), after = val.slice(seg.end);
    const frag = document.createDocumentFragment();
    if (before) frag.appendChild(document.createTextNode(before));
    const mark = document.createElement('mark');
    mark.className = 'hl hl-' + (color || 'yellow') + (flash ? ' flash' : '');
    if (annId != null) mark.dataset.ann = annId;
    mark.textContent = mid;
    frag.appendChild(mark);
    if (after) frag.appendChild(document.createTextNode(after));
    node.parentNode.replaceChild(frag, node);
  }
}
function applyAnnotations() {
  if (!R.book || (R.kind !== 'epub' && R.kind !== 'txt')) return;
  const root = $('#r-content');
  const anns = (R.annotations || []).filter(a => +a.chapter === R.idx);
  if (!R.annLocated) R.annLocated = {};
  for (const a of anns) {
    const found = findQuoteSegs(root, a.quote, a.prefix, a.suffix, a.anchor);
    R.annLocated[a.id] = !!found;
    if (found) wrapSegs(found.segs, a.color, a.id, false);
  }
}
function scrollToText(snip, anchor) {
  if (!snip || !R.book) return false;
  const root = $('#r-content');
  let q = String(snip).replace(/^…+|…+$/g, '').trim();
  if (q.length > 30) q = q.slice(0, 30);
  const found = findQuoteSegs(root, q, '', '', anchor);
  if (!found) return false;
  wrapSegs(found.segs, 'yellow', null, true);
  const m = root.querySelector('mark.flash'); if (m) m.scrollIntoView({ block: 'center' });
  return true;
}
function jumpToAnnotation(a) {
  if (!a || !R.book) return;
  const locate = () => {
    const root = $('#r-content');
    const mk = root.querySelector('mark[data-ann="' + a.id + '"]');
    if (mk) { mk.scrollIntoView({ block: 'center' }); mk.classList.add('flash'); return true; }
    const found = findQuoteSegs(root, a.quote, a.prefix || '', a.suffix || '', a.anchor);
    if (found) {
      wrapSegs(found.segs, a.color || 'yellow', a.id, true);
      const m2 = root.querySelector('mark[data-ann="' + a.id + '"].flash') || root.querySelector('mark.flash');
      if (m2) m2.scrollIntoView({ block: 'center' });
      return true;
    }
    return false;
  };
  if (+a.chapter !== R.idx) {
    loadChapter(+a.chapter, 0, false).then(() => setTimeout(() => {
      if (!locate()) toast('原文可能已改动，已跳转到该批注所在章节');
    }, 150));
  } else {
    if (!locate()) toast('原文可能已改动，已跳转到该批注所在章节');
  }
}
function selbarHtml() {
  const cols = COLORS.map(c => '<span class="cdot" data-sact="' + c + '" role="button" aria-label="标为' + c + '" style="background:' + ({ yellow: '#f0cd5a', green: '#84c482', blue: '#7eb0e6', pink: '#f096be', purple: '#be96f0' }[c]) + '"></span>').join('');
  return cols + '<button class="sb" data-sact="copy">复制</button><button class="sb" data-sact="dict">词典</button><button class="sb" data-sact="note" data-feature="reader_annot">批注</button><button class="sb" data-sact="close" aria-label="取消">✕</button>';
}
function onContentPick() {
  if (!R.open || (R.kind !== 'epub' && R.kind !== 'txt')) return;
  const sel = window.getSelection();
  if (!sel || sel.isCollapsed) { hideSelbar(); return; }
  const root = $('#r-content');
  if (!sel.anchorNode || !root.contains(sel.anchorNode)) return;
  const quote = sel.toString().trim();
  if (!quote || quote.length > 600) { hideSelbar(); return; }
  let prefix = '', suffix = '', anchor = -1, anchor_end = -1;
  try {
    const range = sel.getRangeAt(0);
    const pre = document.createRange(); pre.selectNodeContents(root); pre.setEnd(range.startContainer, range.startOffset);
    prefix = pre.toString().slice(-30);
    const rawSel = sel.toString();
    const lead = rawSel.length - rawSel.replace(/^\s+/, '').length;
    anchor = pre.toString().length + Math.max(0, lead);
    anchor_end = anchor + quote.length;
    const post = document.createRange(); post.selectNodeContents(root); post.setStart(range.endContainer, range.endOffset);
    suffix = post.toString().slice(0, 30);
  } catch (e) {}
  const ctitle = (R.chapters && R.chapters[R.idx]) ? (R.chapters[R.idx].t || '') : '';
  R.sel = { quote, prefix, suffix, chapter: R.idx, pct: R.pct, anchor, anchor_end, chapter_title: ctitle };
  const bar = $('#r-selbar');
  bar.innerHTML = selbarHtml();
  const rect = sel.getRangeAt(0).getBoundingClientRect();
  bar.classList.add('on');
  const bw = bar.offsetWidth || 330;
  bar.style.left = Math.max(8, Math.min(window.innerWidth - bw - 8, rect.left + rect.width / 2 - bw / 2)) + 'px';
  bar.style.top = Math.max(8, rect.top - 56) + 'px';
}
function showPdfSelbar(rect, selObj) {
  R.sel = selObj;
  const bar = $('#r-selbar');
  bar.innerHTML = selbarHtml();
  bar.classList.add('on');
  const bw = bar.offsetWidth || 330;
  bar.style.left = Math.max(8, Math.min(window.innerWidth - bw - 8, rect.left + rect.width / 2 - bw / 2)) + 'px';
  bar.style.top = Math.max(8, rect.top - 56) + 'px';
}
function onPdfPick(e) {
  if (!R.open || R.kind !== 'pdf') return;
  const sel = window.getSelection();
  if (!sel || sel.isCollapsed) { hideSelbar(); return; }
  const reflowEl = $('#r-pdfreflow');
  const inReflow = reflowEl && reflowEl.contains(sel.anchorNode) && R.pdfReflow;
  const textLayer = $('#r-pdftextlayer');
  const inLayer = textLayer && textLayer.contains(sel.anchorNode);
  if (!inReflow && !inLayer) return;
  const quote = sel.toString().trim();
  if (!quote || quote.length > 600) { hideSelbar(); return; }
  const range = sel.getRangeAt(0);
  const rect = range.getBoundingClientRect();
  if (inLayer) {
    const lr = textLayer.getBoundingClientRect();
    if (!lr.width || !lr.height) return;
    const rects = [];
    Array.from(range.getClientRects()).forEach(r => {
      if (r.width < 1 || r.height < 1) return;
      const x = Math.max(0, Math.min(1, (r.left - lr.left) / lr.width));
      const y = Math.max(0, Math.min(1, (r.top - lr.top) / lr.height));
      const w = Math.max(0.002, Math.min(1, r.width / lr.width));
      const h = Math.max(0.002, Math.min(1, r.height / lr.height));
      if (x + w <= 1.01 && y + h <= 1.01) rects.push({ x: +x.toFixed(5), y: +y.toFixed(5), w: +w.toFixed(5), h: +h.toFixed(5) });
    });
    if (!rects.length) rects.push({ x: 0.05, y: 0.05, w: 0.9, h: 0.03 });
    showPdfSelbar(rect, { quote, prefix: '', suffix: '', chapter: R.idx, chapter_title: '第 ' + (R.idx + 1) + ' 页', anchor: -1, anchor_end: -1, pct: R.pct, meta: { mode: 'pdf_page', page: R.idx, rects } });
  } else {
    let page = R.idx;
    try {
      const n = range.startContainer.nodeType === 3 ? range.startContainer.parentElement : range.startContainer;
      const sec = n && n.closest ? n.closest('[data-pdfpage]') : null;
      if (sec) page = +sec.dataset.pdfpage || 0;
    } catch (err) {}
    showPdfSelbar(rect, { quote, prefix: '', suffix: '', chapter: page, chapter_title: '第 ' + (page + 1) + ' 页', anchor: -1, anchor_end: -1, pct: R.total ? (page / R.total * 100) : R.pct, meta: { mode: 'pdf_reflow', page } });
  }
}

let _dictSeq = 0;
function closeDictLookup() { _dictSeq++; const b = $('#r-dictbox'); if (b) b.classList.remove('on'); }
function dictEscape(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
async function openDictLookup(q) {
  const box = $('#r-dictbox'), body = $('#r-dict-body');
  if (!box || !body) return;
  const seq = ++_dictSeq;
  const rawQ = String(q || '').trim();
  body.innerHTML = '<div class="db-empty">正在查询本地词典…</div>';
  box.classList.add('on');
  let r = null;
  try { r = await post('/api/dict/lookup', { q: rawQ.slice(0, 80) }); } catch (e) { r = null; }
  if (seq !== _dictSeq) return;
  let usedQ = rawQ;
  // 多词选区（整句/词组）没查到时，退回按选区第一个词再查一次，避免“多选了几个字就永远查不到”
  if (r && r.ok && r.dicts && !(r.results || []).length) {
    const cand = rawQ.split(/\s+/).filter(Boolean)[0] || '';
    if (cand && cand !== rawQ) {
      let r2 = null;
      try { r2 = await post('/api/dict/lookup', { q: cand.slice(0, 80) }); } catch (e) { r2 = null; }
      if (seq !== _dictSeq) return;
      if (r2 && r2.ok && (r2.results || []).length) { r = r2; usedQ = cand; }
    }
  }
  if (!r) { body.innerHTML = '<div class="db-empty">本地词典暂时不可用，请稍后再试。</div>'; return; }
  if (!r.ok) { body.innerHTML = '<div class="db-empty">' + dictEscape(r.error || r.message || '查询失败') + '</div>'; return; }
  const results = r.results || [];
  const path = r.dir || '';
  if (!results.length) {
    const msg = r.message || (r.dicts ? ('没有找到「' + rawQ + '」的词条。') : '');
    body.innerHTML = '<div class="db-empty">' + dictEscape(msg) + '</div>' +
      (r.dicts ? '' : ('<div class="db-path">' + dictEscape(path) + '</div>' +
      '<div class="db-empty">支持 StarDict 词典文件：.ifo、.idx（或 .idx.gz）、.dict（或 .dict.dz）。词典只在本机读取，不会上传或联网。</div>' +
      '<div class="db-actions"><button class="btn ghost" id="r-dict-open">打开词典文件夹</button><button class="btn ghost" id="r-dict-retry">重新扫描</button></div>'));
    bindDictActions(rawQ);
    return;
  }
  const fbNote = usedQ !== rawQ ? '<div class="db-empty" style="font-size:11px;margin-top:4px">选区是多个词，已按「' + dictEscape(usedQ) + '」查询</div>' : '';
  body.innerHTML = results.map(x => '<div class="db-item"><div class="db-word">' + dictEscape(x.word) + '</div><div class="db-from">' + dictEscape(x.dict || '本地词典') + '</div><div class="db-def">' + dictEscape(x.definition || '') + '</div></div>').join('') +
    fbNote +
    '<div class="db-empty" style="font-size:11px;margin-top:4px">本地离线词典 · 共 ' + (r.dicts || 1) + ' 本可用</div>';
  bindDictActions(rawQ);
}
function bindDictActions(q) {
  const open = $('#r-dict-open'); if (open) open.onclick = async () => { try { const x = await post('/api/dict/open_folder', {}); if (x && x.ok) toast('已打开词典文件夹'); else toast((x && (x.error || x.message)) || '打开失败，请手动打开'); } catch (e) { toast('打开失败'); } };
  const retry = $('#r-dict-retry'); if (retry) {
    retry.onclick = () => { retry.disabled = true; retry.textContent = '正在扫描…'; openDictLookup(q); };
    setTimeout(() => { try { if (retry.isConnected) { retry.disabled = false; retry.textContent = '重新扫描'; retry.onclick = () => openDictLookup(q); } } catch (e) {} }, 900);
  }
}

async function copyText(t) {
  try { if (navigator.clipboard && navigator.clipboard.writeText) { await navigator.clipboard.writeText(t); return true; } } catch (e) {}
  try { const ta = document.createElement('textarea'); ta.value = t; ta.style.position = 'fixed'; ta.style.opacity = '0'; document.body.appendChild(ta); ta.select(); const ok = document.execCommand('copy'); ta.remove(); return ok; } catch (e) { return false; }
}
let NB = null;
function hideNotebox() { const b = $('#r-notebox'); if (b) b.classList.remove('on'); NB = null; }
function openNotebox(ctx) {
  const box = $('#r-notebox'); if (!box) return;
  NB = ctx || { mode: 'new' };
  if (NB.mode !== 'edit') NB.color = NB.color || 'yellow';
  const q = $('#nb-quote'), tx = $('#nb-text'), del = $('#nb-del'), cols = $('#nb-colors');
  q.textContent = (NB.ann && NB.ann.quote) || (NB.sel && NB.sel.quote) || '';
  tx.value = (NB.ann && NB.ann.note) || '';
  if (del) del.style.display = NB.mode === 'edit' ? '' : 'none';
  const cur = (NB.ann && NB.ann.color) || NB.color || 'yellow';
  if (cols) cols.innerHTML = COLORS.map(c => '<span class="cdot' + (c === cur ? ' on' : '') + '" data-nbcol="' + c + '" style="background:' + ({ yellow: '#f0cd5a', green: '#84c482', blue: '#7eb0e6', pink: '#f096be', purple: '#be96f0' }[c]) + '"></span>').join('');
  box.classList.add('on');
  setTimeout(() => { try { tx.focus(); } catch (e) {} }, 30);
}
async function saveAnnotationFromSel(color, note) {
  const sel = R.sel; if (!sel || !R.book) return null;
  const payload = { book_id: R.book.id, chapter: sel.chapter, chapter_title: sel.chapter_title || '', anchor: sel.anchor, anchor_end: sel.anchor_end, quote: sel.quote, prefix: sel.prefix, suffix: sel.suffix, note: note || '', color: color || 'yellow', pct: sel.pct };
  if (sel.meta) payload.meta = sel.meta;
  const r = await post('/api/annotations', payload);
  if (r && r.error) { toast(r.error); return null; }
  if (r && r.annotation) R.annotations.push(r.annotation);
  hideSelbar();
  try { window.getSelection().removeAllRanges(); } catch (e) {}
  if (R.kind === 'pdf') {
    if (R.pdfReflow) renderPdfReflowAnns(); else renderPdfOverlays();
    if (R.panelTab === 'ann') renderPanelList();
    toast(note ? '已保存批注' : '已添加标记');
  } else {
    const frac = R.frac;
    await loadChapter(R.idx, frac, true);
    toast(note ? '已保存批注' : '已添加标记');
  }
  return r && r.annotation;
}
async function selbarAction(el) {
  const act = el.dataset.sact;
  if (act === 'close') { hideSelbar(); return; }
  if (!R.sel || !R.book) return;
  if (act === 'copy') { const ok = await copyText(R.sel.quote); hideSelbar(); toast(ok ? '已复制' : '复制失败，请长按选中的文字手动复制'); return; }
  if (act === 'dict') { const q = (R.sel.quote || '').trim(); hideSelbar(); if (q) openDictLookup(q); return; }
  if (act === 'note') { if (!SC.featureOn('reader_annot')) return; openNotebox({ mode: 'new', sel: R.sel }); return; }
  if (COLORS.includes(act)) { try { const a = await saveAnnotationFromSel(act, ''); if (a) toast('已标记', { act: '撤销', fn: () => deleteAnnotation(a) }); } catch (e) { errToast(e, '保存失败：'); } }
}
async function deleteAnnotation(a) {
  if (!a) return;
  try {
    await post('/api/annotations/delete', { id: a.id });
    R.annotations = (R.annotations || []).filter(x => String(x.id) !== String(a.id));
    if (R.kind === 'pdf') { renderPdfOverlays(); renderPdfReflowAnns(); if (R.panelTab === 'ann') renderPanelList(); }
    else { const frac = R.frac; await loadChapter(R.idx, frac, true); if (R.panelTab === 'ann') renderPanelList(); }
    const snap = Object.assign({}, a); delete snap.id;
    toast('已删除标记', { act: '撤销', fn: async () => { try { const r = await post('/api/annotations', snap); if (r && r.annotation) { R.annotations.push(r.annotation); const f2 = R.frac; if (R.kind === 'pdf') { renderPdfOverlays(); renderPdfReflowAnns(); } else { await loadChapter(R.idx, f2, true); } if (R.panelTab === 'ann') renderPanelList(); toast('已恢复'); } } catch (e) { errToast(e); } } });
  } catch (e) { errToast(e, '删除失败：'); }
}
async function saveAnnEdit(a, note, color) {
  if (!a || !R.book) return;
  const m = (R.kind === 'pdf') ? annMeta(a) : null;
  const payload = { id: a.id, book_id: R.book.id, chapter: a.chapter, chapter_title: a.chapter_title || '', anchor: a.anchor, anchor_end: a.anchor_end, quote: a.quote, prefix: a.prefix, suffix: a.suffix, note: note || '', color: color || a.color || 'yellow', pct: a.pct };
  if (m) payload.meta = m;
  try {
    const r = await post('/api/annotations', payload);
    if (r && r.error) { toast(r.error); return; }
    Object.assign(a, (r && r.annotation) || { note: note || '', color: color || a.color });
    hideNotebox();
    if (R.kind === 'pdf') { renderPdfOverlays(); renderPdfReflowAnns(); if (R.panelTab === 'ann') renderPanelList(); }
    else { const frac = R.frac; await loadChapter(R.idx, frac, true); if (R.panelTab === 'ann') renderPanelList(); }
    toast('已保存');
  } catch (e) { errToast(e, '保存失败：'); }
}
async function handleAnnotationClick(id) {
  const a = (R.annotations || []).find(x => String(x.id) === String(id)); if (!a) return;
  hideSelbar();
  openNotebox({ mode: 'edit', ann: a, sel: { quote: a.quote, chapter: a.chapter } });
}
async function submitNotebox() {
  if (!NB) return;
  const note = (($('#nb-text') && $('#nb-text').value) || '').slice(0, 2000).trim();
  if (NB.mode === 'edit' && NB.ann) { await saveAnnEdit(NB.ann, note, NB.color || NB.ann.color); return; }
  const sel = NB.sel; const color = NB.color || 'yellow';
  hideNotebox();
  if (!sel) return;
  R.sel = sel;
  try { const a = await saveAnnotationFromSel(color, note); if (a) toast('已保存批注', { act: '撤销', fn: () => deleteAnnotation(a) }); } catch (e) { errToast(e, '保存失败：'); }
}

/* ---------- 书内搜索 ---------- */
function openSearchPanel() {
  const p = $('#r-panel'); if (!p) return;
  if (!R.searchReturn) R.searchReturn = { chapter: R.idx, frac: R.frac || 0, ts: Date.now() };
  p.classList.add('open'); switchPanelTab('search');
  const inp = $('#r-search-input'); if (inp) setTimeout(() => { try { inp.focus(); inp.select(); } catch (e) {} }, 40);
}
async function doBookSearch() {
  if (!R.book) return;
  const inp = $('#r-search-input'); const q = inp ? inp.value.trim() : '';
  if (!q) return;
  if (!R.searchReturn) R.searchReturn = { chapter: R.idx, frac: R.frac || 0, ts: Date.now() };
  R.searchQuery = q; R.searchPos = -1;
  const res = $('#r-search-res'); if (res) res.innerHTML = '<div class="bm-empty">搜索中…</div>';
  try {
    const d = await api('/api/book/' + R.book.id + '/search?q=' + encodeURIComponent(q));
    R.searchHits = d.hits || [];
    renderSearchHits();
  } catch (e) { if (res) res.textContent = '搜索失败：' + (e.human || e.message); }
}
async function jumpSearchHit(i) {
  const h = R.searchHits && R.searchHits[i]; if (!h || !R.book) return;
  if (!R.searchReturn) R.searchReturn = { chapter: R.idx, frac: R.frac || 0, ts: Date.now() };
  R.searchPos = i;
  renderSearchHits();
  await loadChapter(h.chapter, 0, false);
  setTimeout(() => { if (R.book) scrollToText(h.snip); }, 120);
}
async function searchReturnBack() {
  const o = R.searchReturn; if (!o || !R.book) { toast('还没有可返回的位置'); return; }
  R.searchReturn = null;
  await loadChapter(o.chapter, o.frac || 0, true);
  toast('已回到搜索前的位置');
}
function renderSearchHits() {
  const res = $('#r-search-res'); if (!res) return;
  const ql = (R.searchQuery || '').toLowerCase();
  if (!R.searchHits.length) { res.innerHTML = '<div class="bm-empty">没有找到「' + esc(R.searchQuery) + '」，换个短一点的词试试</div>'; return; }
  const pos = R.searchPos || 0;
  const nav = '<div class="hit-nav"><button data-shit="prev"' + (pos <= 0 ? ' disabled' : '') + '>上一条</button><button data-shit="next"' + (pos >= R.searchHits.length - 1 ? ' disabled' : '') + '>下一条</button><span>' + (pos + 1) + ' / ' + R.searchHits.length + '</span><span class="sp"></span><button data-shit="back">回到原位置</button></div>';
  res.innerHTML = nav + R.searchHits.map((h, i) => {
    const sn = esc(h.snip || '').replace(/\[\[|\]\]/g, m => '');
    return '<div class="hit-item' + (i === pos ? ' cur' : '') + '" data-rhit="' + i + '"><div class="hb">' + (h.ctitle ? esc(h.ctitle) : '第 ' + (h.chapter + 1) + ' 章') + ' · ' + Math.round(h.pct || 0) + '%</div><div class="hs">' + sn + '</div></div>';
  }).join('');
}

/* ---------- PDF 阅读（pdf.js） ---------- */
let pdfjsLoader = null;
function loadPdfJs() {
  if (window.pdfjsLib) return Promise.resolve(window.pdfjsLib);
  if (pdfjsLoader) return pdfjsLoader;
  pdfjsLoader = new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = '/pdfjs/pdf.js';
    s.onload = () => { if (window.pdfjsLib) { window.pdfjsLib.GlobalWorkerOptions.workerSrc = '/pdfjs/pdf.worker.js'; resolve(window.pdfjsLib); } else reject(new Error('pdf.js 加载失败')); };
    s.onerror = () => reject(new Error('pdf.js 脚本加载失败'));
    document.head.appendChild(s);
  });
  return pdfjsLoader;
}
async function openPdfReader(b) {
  R.kind = 'pdf'; R.pdf = null; R.idx = 0; R.total = 0; R.pdfTextPages = {}; R.pdfReflow = false;
  R.annotations = [];
  const reflowEl = $('#r-pdfreflow'); if (reflowEl) { reflowEl.style.display = 'none'; reflowEl.innerHTML = ''; }
  const stageEl = $('#r-pdfstage'); if (stageEl) stageEl.style.display = '';
  const reflowBtn = document.querySelector('[data-pdf="reflow"]'); if (reflowBtn) reflowBtn.classList.remove('on');
  $('#r-chsub').textContent = 'PDF 文档（正在加载…）';
  $('#r-prev').style.display = 'none'; $('#r-next').style.display = 'none'; $('#r-chnum').style.display = 'none';
  $('#r-end').style.display = 'none'; $('#r-content').style.display = 'none';
  $('#r-pdfwrap').style.display = 'block'; $('#r-pdfbar').classList.add('on');
  $('#r-pdfwrap').classList.toggle('night', !!R.pdfNight);
  markReading(b);
  api('/api/book/' + b.id + '/annotations').then(r => {
    if (!R.open || R.book !== b || R.kind !== 'pdf') return;
    R.annotations = r.items || [];
    if (R.panelTab === 'ann') renderPanelList();
    renderPdfOverlays();
  }).catch(() => {});
  try {
    const pdfjsLib = await loadPdfJs();
    if (!R.open || R.book !== b) return;
    const task = pdfjsLib.getDocument({ url: '/api/book/' + b.id + '/raw', cMapUrl: '/pdfjs/cmaps/', cMapPacked: true, standardFontDataUrl: '/pdfjs/standard_fonts/' });
    R.pdf = await task.promise;
    if (!R.open || R.book !== b) { try { R.pdf.destroy(); } catch (e) {} return; }
    R.total = R.pdf.numPages;
    R.idx = Math.min(Math.max(0, b.cur || 0), R.total - 1);
    if (R.pendingChapter != null) R.idx = Math.min(Math.max(0, R.pendingChapter), R.total - 1);
    await renderPdfPage(true);
  } catch (e) {
    $('#r-pdfwrap').style.display = 'none'; $('#r-pdfbar').classList.remove('on');
    const pb = $('#r-pdfbox'); pb.style.display = 'block'; pb.src = '/api/book/' + b.id + '/raw';
    $('#r-chsub').textContent = 'PDF 文档（浏览器内置查看器）'; $('#r-pct').textContent = 'PDF';
  }
}
async function buildPdfTextLayer(page, viewport) {
  const layer = $('#r-pdftextlayer'); if (!layer) return;
  const lib = window.pdfjsLib;
  let tc = null;
  try { tc = await page.getTextContent(); } catch (e) {}
  layer.innerHTML = '';
  layer.style.width = Math.floor(viewport.width) + 'px';
  layer.style.height = Math.floor(viewport.height) + 'px';
  if (!tc || !lib) return;
  const frag = document.createDocumentFragment();
  tc.items.forEach(item => {
    if (!item || !item.str) return;
    const tx = lib.Util.transform(viewport.transform, item.transform);
    const fh = Math.max(6, Math.hypot(tx[2], tx[3]));
    const sp = document.createElement('span');
    sp.textContent = item.str;
    sp.style.left = tx[4] + 'px';
    sp.style.top = (tx[5] - fh) + 'px';
    sp.style.fontSize = fh + 'px';
    frag.appendChild(sp);
  });
  layer.appendChild(frag);
}
function pdfPagePlainText(tc) {
  if (!tc || !tc.items) return '';
  const lines = []; let cur = ''; let lastY = null;
  tc.items.forEach(it => {
    if (!it || !it.str) return;
    const y = it.transform ? it.transform[5] : 0;
    if (lastY !== null && Math.abs(y - lastY) > 4) { if (cur.trim()) lines.push(cur.trim()); cur = ''; }
    cur += it.str; lastY = y;
  });
  if (cur.trim()) lines.push(cur.trim());
  return lines.join('\n');
}
async function renderPdfPage(save) {
  if (!R.pdf || R.kind !== 'pdf') return;
  R.idx = Math.max(0, Math.min(R.total - 1, R.idx));
  try {
    const page = await R.pdf.getPage(R.idx + 1);
    const wrap = $('#r-pdfwrap'); const maxW = Math.max(320, (wrap.clientWidth || 720) - 24);
    let viewport = page.getViewport({ scale: R.pdfScale });
    if (viewport.width > maxW) viewport = page.getViewport({ scale: R.pdfScale * (maxW / viewport.width) });
    const cv = $('#r-pdfcanvas'); const ctx = cv.getContext('2d');
    cv.width = Math.floor(viewport.width); cv.height = Math.floor(viewport.height);
    await page.render({ canvasContext: ctx, viewport }).promise;
    await buildPdfTextLayer(page, viewport);
    try { const tc = await page.getTextContent(); R.pdfTextPages = R.pdfTextPages || {}; R.pdfTextPages[R.idx] = pdfPagePlainText(tc); } catch (e) {}
    renderPdfOverlays();
    $('#pdf-pg').textContent = (R.idx + 1) + ' / ' + R.total + ' 页';
    $('#r-chsub').textContent = 'PDF 文档 · 第 ' + (R.idx + 1) + ' / ' + R.total + ' 页 · 共 ' + R.total + ' 页';
    updatePct();
    if (R.book) R.book.cur = R.idx;
    if (save) saveProgress(true);
  } catch (e) { toast('PDF 渲染失败：' + e.message); }
}
function annMeta(a) {
  let m = a && a.meta;
  if (typeof m === 'string') { try { m = JSON.parse(m); } catch (e) { m = null; } }
  return (m && typeof m === 'object') ? m : {};
}
function renderPdfOverlays() {
  if (R.kind !== 'pdf') return;
  const ov = $('#r-pdfoverlay'); if (!ov) return;
  const anns = (R.annotations || []).filter(a => {
    const m = annMeta(a);
    return m.mode === 'pdf_page' && +m.page === R.idx;
  });
  let html = '';
  anns.forEach(a => {
    const m = annMeta(a);
    const rects = Array.isArray(m.rects) ? m.rects : [];
    rects.forEach(rc => {
      const x = Math.max(0, Math.min(1, +rc.x || 0)) * 100;
      const y = Math.max(0, Math.min(1, +rc.y || 0)) * 100;
      const w = Math.max(0.002, Math.min(1, +rc.w || 0)) * 100;
      const h = Math.max(0.002, Math.min(1, +rc.h || 0)) * 100;
      html += '<div class="pdf-hl hl-' + esc(a.color || 'yellow') + (a.note ? ' has-note' : '') + '" data-ann="' + a.id + '" title="' + esc((a.quote || '').slice(0, 80) + (a.note ? ' — ' + a.note : '')) + '" style="left:' + x.toFixed(3) + '%;top:' + y.toFixed(3) + '%;width:' + w.toFixed(3) + '%;height:' + h.toFixed(3) + '%"></div>';
    });
    if (!rects.length) {
      html += '<div class="pdf-hl hl-' + esc(a.color || 'yellow') + ' has-note" data-ann="' + a.id + '" style="right:8px;top:8px;left:auto;width:auto;height:auto;padding:2px 8px;font-size:12px">批注：' + esc(short(a.quote || '', 24)) + '</div>';
    }
  });
  if (anns.length) {
    html += '<div class="pdf-annchips" aria-label="本页批注">' + anns.map(a => '<button class="pdf-annchip" data-ann="' + a.id + '">' + esc(short(a.quote || a.note || '批注', 18)) + '</button>').join('') + '</div>';
  }
  ov.innerHTML = html;
}
function renderPdfReflowAnns() {
  const box = $('#r-pdfreflow-anns'); if (!box) return;
  const anns = (R.annotations || []).filter(a => { const m = annMeta(a); return m.mode === 'pdf_reflow' || m.mode === 'pdf_page'; });
  box.innerHTML = anns.length ? '<div class="sec-h" style="margin-top:14px">本书 PDF 批注（' + anns.length + '）</div>' + anns.map(a => {
    const m = annMeta(a);
    return '<div class="reflow-ann" data-ann="' + a.id + '"><span class="dbadge">第 ' + ((+m.page || 0) + 1) + ' 页</span> <span>' + esc(a.quote || '') + '</span>' + (a.note ? ' <span class="hint" style="margin:0">— ' + esc(a.note) + '</span>' : '') + '</div>';
  }).join('') : '';
}
async function buildPdfReflow() {
  if (!R.pdf || R.kind !== 'pdf') return;
  const box = $('#r-pdfreflow'); if (!box) return;
  const bookId = R.book.id;
  box.innerHTML = '<div class="empty">正在抽取 PDF 文本重排…</div>';
  R.pdfTextPages = R.pdfTextPages || {};
  const total = R.total;
  const pages = [];
  for (let i = 0; i < total; i++) {
    if (!R.pdf || R.kind !== 'pdf' || R.book.id !== bookId || !R.pdfReflow) return;
    let text = R.pdfTextPages[i];
    if (text == null) {
      try { const pg = await R.pdf.getPage(i + 1); const tc = await pg.getTextContent(); text = pdfPagePlainText(tc); R.pdfTextPages[i] = text; }
      catch (e) { text = ''; }
    }
    pages.push('<section class="pdf-rpage" data-pdfpage="' + i + '" id="pdf-rp-' + i + '"><h4>第 ' + (i + 1) + ' 页</h4>' + (text.trim() ? text.split('\n').map(l => '<p>' + esc(l) + '</p>').join('') : '<p class="hint">（这一页没有可抽取的文本，可能是扫描图片）</p>') + '</section>');
    if (i % 8 === 0) { box.innerHTML = '<div class="hint" style="padding:12px">正在抽取文本… ' + (i + 1) + ' / ' + total + ' 页（仅本地处理）</div>'; await new Promise(r => setTimeout(r, 0)); }
  }
  if (!R.pdf || R.kind !== 'pdf' || R.book.id !== bookId || !R.pdfReflow) return;
  box.innerHTML = '<div class="pdf-reflow-inner">' + pages.join('') + '<div id="r-pdfreflow-anns"></div></div>';
  renderPdfReflowAnns();
  const cur = box.querySelector('#pdf-rp-' + R.idx);
  if (cur) cur.scrollIntoView({ block: 'start' });
}
function pdfAction(act) {
  if (R.kind !== 'pdf' || !R.pdf) return;
  if (act === 'prev' && R.idx > 0) { R.idx--; renderPdfPage(true); }
  else if (act === 'next' && R.idx < R.total - 1) { R.idx++; renderPdfPage(true); }
  else if (act === 'zoomin') { R.pdfScale = Math.min(3, R.pdfScale + 0.15); renderPdfPage(false); }
  else if (act === 'zoomout') { R.pdfScale = Math.max(0.6, R.pdfScale - 0.15); renderPdfPage(false); }
  else if (act === 'night') { R.pdfNight = !R.pdfNight; $('#r-pdfwrap').classList.toggle('night', R.pdfNight); }
  else if (act === 'reflow') {
    R.pdfReflow = !R.pdfReflow;
    const btn = document.querySelector('[data-pdf="reflow"]'); if (btn) btn.classList.toggle('on', R.pdfReflow);
    const stage = $('#r-pdfstage'), reflow = $('#r-pdfreflow');
    if (R.pdfReflow) { if (stage) stage.style.display = 'none'; if (reflow) { reflow.style.display = 'block'; } buildPdfReflow(); hideSelbar(); }
    else { if (reflow) reflow.style.display = 'none'; if (stage) stage.style.display = ''; renderPdfPage(false); }
  }
}

function openExtReader(b, msg) {
  R.kind = 'ext';
  $('#r-chsub').textContent = b.ext.toUpperCase() + ' 格式';
  $('#r-prev').style.display = 'none'; $('#r-next').style.display = 'none'; $('#r-chnum').style.display = 'none';
  const reason = msg ? esc(msg) : ('浏览器无法直接渲染 ' + b.ext.toUpperCase() + ' 格式。');
  $('#r-content').innerHTML = '<div class="r-ext"><h3>' + esc(b.title || b.name) + '</h3>' +
    '<p>' + reason + '</p>' +
    '<p style="opacity:.75;font-size:13px">星流书阁全部工具随包自带：EPUB / KEPUB / TXT / TXTZ / PDF / 漫画（CBZ/CBC/CBR/CB7/CBT，含加密压缩包）/ FB2 / FBZ / DOCX / ODT / RTF / HTML / HTMLZ / UMD / MOBI / AZW3 / AZW8 / KF8 等由内置解析器与随包 7-Zip 引擎直接处理；PML / PMLZ / OEB / LRS / TCR / XPS / OXPS 及部分旧格式由内置标准库原生解析；LIT / LRF / SNB / RB / CHM / DjVu 文字层 / PDB 等冷门旧格式由随包 Eruditio、ebook-rs 引擎解析（源码级开源，离线运行）。不依赖本机安装 WinRAR、7-Zip、Calibre 或 LibreOffice。</p>' +
    '<button class="btn" id="r-ext-open">用系统程序打开</button><button class="btn" id="r-ext-reveal">在文件夹中显示</button></div>';
  const o = $('#r-ext-open'), rv = $('#r-ext-reveal');
  if (o) o.onclick = () => post('/api/book/' + b.id + '/open', {}).then(r => { if (r.error) toast(r.error); else toast('已交给系统打开'); }).catch(() => {});
  if (rv) rv.onclick = () => post('/api/book/' + b.id + '/reveal', {}).catch(() => {});
}

/* ---------- 朗读 ---------- */
function toggleTts() {
  if (R.tts.active) { stopTts(); toast('已停止朗读'); return; }
  if (!R.book || R.kind === 'ext' || R.kind === 'pdf' || R.kind === 'cbz') { toast('当前格式暂不支持朗读'); return; }
  if (!('speechSynthesis' in window)) { toast('当前浏览器不支持朗读'); return; }
  const text = $('#r-content').innerText.trim();
  if (!text) return;
  R.tts.active = true;
  const btn = $('#r-tts-btn'); if (btn) btn.classList.add('on');
  speakText(text);
  toast('开始朗读（再点一次停止）');
}
function speakText(text) {
  try { speechSynthesis.cancel(); } catch (e) {}
  const chunks = text.match(/[^\n]{1,160}/g) || [text.slice(0, 160)];
  let i = 0;
  const speakNext = () => {
    if (!R.tts.active) return;
    if (i >= chunks.length) {
      if (R.idx + 1 < R.total) { gotoChapter(R.idx + 1); setTimeout(() => { if (R.tts.active) speakText($('#r-content').innerText.trim()); }, 1000); }
      else stopTts();
      return;
    }
    const u = new SpeechSynthesisUtterance(chunks[i++]);
    u.lang = 'zh-CN'; u.rate = 1;
    u.onend = () => { if (R.tts.active) speakNext(); };
    u.onerror = () => { if (R.tts.active) stopTts(); };
    speechSynthesis.speak(u);
  };
  speakNext();
}

/* ---------- 阅读器面板 ---------- */
function switchPanelTab(tab) {
  R.panelTab = tab;
  $$('.p-tabs button').forEach(b => b.classList.toggle('on', b.dataset.ptab === tab));
  renderPanelList();
}
function renderPanelList() {
  const list = $('#p-list');
  if (R.panelTab === 'toc') {
    if (!R.chapters.length) { list.innerHTML = '<div class="bm-empty">暂无目录</div>'; return; }
    list.innerHTML = R.chapters.map(c => '<div class="toc-i' + (c.i === R.idx ? ' on' : '') + '" data-toc="' + c.i + '"><span class="no">' + (c.i + 1) + '</span><span class="tt">' + esc(c.t) + '</span></div>').join('');
    const cur = list.querySelector('.toc-i.on'); if (cur) cur.scrollIntoView({ block: 'center' });
  } else if (R.panelTab === 'bm') {
    if (!R.bookmarks.length) { list.innerHTML = '<div class="bm-empty">还没有书签。<br>点顶部「添加书签」记录当前阅读位置。</div>'; return; }
    list.innerHTML = R.bookmarks.map(m => '<div class="bm-item"><div class="g" data-bmtoc="' + m.chapter + '" data-bmpct="' + m.pct + '"><div class="t">' + esc(m.snippet || ('第 ' + (m.chapter + 1) + ' 章')) + '</div><div class="s">' + Math.round(m.pct) + '% · ' + relTime(m.created) + (m.note ? ' · ' + esc(m.note) : '') + '</div></div><button data-bmdel="' + m.id + '" title="删除">✕</button></div>').join('');
  } else if (R.panelTab === 'ann') {
    const anns = R.annotations || [];
    let html = '<div style="padding:8px 12px;display:flex;gap:6px;flex-wrap:wrap">' +
      '<button class="btn ghost" style="font-size:11px;padding:4px 8px" data-annexport="html">书摘卡 HTML</button><button class="btn ghost" style="font-size:11px;padding:4px 8px" data-annexport="md">导出 MD</button><button class="btn ghost" style="font-size:11px;padding:4px 8px" data-annexport="csv">CSV</button><button class="btn ghost" style="font-size:11px;padding:4px 8px" data-annexport="json">JSON</button></div>';
    if (!anns.length) html += '<div class="bm-empty">还没有批注。<br>在正文里选中一段文字，就能高亮 / 写想法。</div>';
    else html += anns.map(a => {
      const label = a.chapter_title || ('第 ' + (a.chapter + 1) + ' 章');
      const miss = (+a.chapter === R.idx) && R.annLocated && R.annLocated[a.id] === false;
      return '<div class="ann-item' + (miss ? ' ann-miss' : '') + '"><div class="aq c-' + esc(a.color) + '" data-annjump="' + a.id + '">' + esc(a.quote) + '</div>' + (a.note ? '<div class="an">' + esc(a.note) + '</div>' : '') +
        '<div class="am"><span title="' + esc(label) + '">' + esc(label) + ' · ' + Math.round(a.pct || 0) + '%</span>' +
        (miss ? '<span class="ann-warn" title="按当前章节正文没有定位到原句，可能原文已改动；点击仍可跳转到该章节">原文可能已改动</span>' : '') +
        '<button data-anndel="' + a.id + '">删除</button></div></div>';
    }).join('');
    list.innerHTML = html;
  } else if (R.panelTab === 'search') {
    list.innerHTML = '<div class="r-search-box"><input id="r-search-input" placeholder="搜索本书正文…" value="' + esc(R.searchQuery) + '"><button class="btn" id="r-search-go">搜</button></div><div id="r-search-res">' + (R.searchHits.length ? '' : '<div class="bm-empty">输入关键词搜索全书，点击结果跳转原文</div>') + '</div>';
    const inp = $('#r-search-input');
    if (inp) { inp.focus(); inp.addEventListener('keydown', e => { if (e.key === 'Enter') doBookSearch(); }); }
    const go = $('#r-search-go'); if (go) go.onclick = doBookSearch;
    if (R.searchHits.length) renderSearchHits();
  }
}
function highlightToc() { if (R.panelTab === 'toc' && $('#r-panel').classList.contains('open')) renderPanelList(); }
async function addBookmark() {
  if (!R.book) return;
  if (R.kind === 'ext') { toast('这个格式暂不支持书签'); return; }
  const base = (R.chapters[R.idx] ? R.chapters[R.idx].t : '') || ('第 ' + (R.idx + 1) + ' 章');
  try {
    const r = await post('/api/book/' + R.book.id + '/bookmark', { chapter: R.idx, pct: R.pct, snippet: base, note: '' });
    R.bookmarks = r.bookmarks || []; toast('已加书签（在书签列表里可删）');
    if (R.kind === 'pdf' || R.kind === 'cbz' || R.kind === 'epub' || R.kind === 'txt') syncSide();
  } catch (e) { errToast(e, '添加书签失败：'); }
}

/* ============================================================
   上传
============================================================ */
function pickUpload() { const f = $('#upload-file'); if (f) { f.value = ''; f.click(); } }
async function uploadFiles(files) {
  if (!files || !files.length) return;
  const bar = $('#upbar'); bar.classList.add('on');
  let ok = 0, fail = 0;
  for (let i = 0; i < files.length; i++) {
    const f = files[i];
    bar.textContent = '正在上传 ' + (i + 1) + '/' + files.length + '：' + f.name;
    try {
      await new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open('POST', '/api/upload');
        xhr.setRequestHeader('Content-Type', 'application/octet-stream');
        xhr.setRequestHeader('X-CSRF-Token', S.csrf || '');
        xhr.setRequestHeader('X-File-Name', encodeURIComponent(f.name));
        xhr.upload.onprogress = e => { if (e.lengthComputable) bar.textContent = '正在上传 ' + (i + 1) + '/' + files.length + '：' + f.name + ' ' + Math.round(e.loaded / e.total * 100) + '%'; };
        xhr.onload = () => { let d = {}; try { d = JSON.parse(xhr.responseText); } catch (e) {} if (xhr.status >= 200 && xhr.status < 300) resolve(d); else reject(new Error(d.error || ('HTTP ' + xhr.status))); };
        xhr.onerror = () => reject(new Error('网络错误'));
        xhr.send(f);
      });
      ok++;
    } catch (e) { fail++; toast('上传失败：' + f.name + ' · ' + e.message); }
  }
  bar.classList.remove('on');
  toast('上传完成：成功 ' + ok + ' 个' + (fail ? ('，失败 ' + fail + ' 个') : ''));
  await refreshData(true);
}

/* ============================================================
   事件绑定
============================================================ */
function bindStatic() {
  // 侧栏
  $('#side').addEventListener('click', e => {
    const nav = e.target.closest('[data-nav]');
    if (nav) {
      const navFlag = { notes: 'sidebar_notes', stats: 'sidebar_stats', authors: 'sidebar_authors', series: 'sidebar_series', archives: 'sidebar_archives', curate: 'organizer' }[nav.dataset.nav];
      if (navFlag && !SC.featureOn(navFlag)) return;
      S.view = nav.dataset.nav === 'series' ? 'seriesidx' : nav.dataset.nav;
      S.tag = null; S.author = ''; S.series = ''; S.shelfId = null;
      resetBrowseState();
      $('#side').classList.remove('open'); renderView(); syncSide(); return;
    }
    const tg = e.target.closest('[data-tag]');
    if (tg) { S.view = 'tag'; S.tag = tg.dataset.tag; S.author = ''; S.series = ''; S.shelfId = null; resetBrowseState(); $('#side').classList.remove('open'); renderView(); syncSide(); return; }
    const sh = e.target.closest('[data-shelf]');
    if (sh) { S.view = 'custom'; S.shelfId = +sh.dataset.shelf; S.tag = null; S.author = ''; S.series = ''; resetBrowseState(); $('#side').classList.remove('open'); renderView(); syncSide(); return; }
    if (e.target.closest('#btn-scan')) { doScan(); return; }
    if (e.target.closest('#btn-changelib')) { S.setup = true; renderSetup(true); return; }
    if (e.target.closest('#btn-tagmgr')) { openTagMgr(); return; }
    if (e.target.closest('#btn-shelf-mgr')) { openShelfMgr(); return; }
    if (e.target.closest('#btn-upload')) { pickUpload(); return; }
    if (e.target.closest('#btn-settings')) { openSettings(); return; }
    if (e.target.closest('#btn-logout')) { logout(); return; }
  });
  $('#menu-btn').addEventListener('click', () => $('#side').classList.toggle('open'));
  $('#upload-file').addEventListener('change', e => { if (e.target.files && e.target.files.length) uploadFiles(Array.from(e.target.files)); });
  // 拖拽文件导入：把 EPUB / TXT / PDF / 压缩包等拖到窗口任意位置即可上传入库
  let dragDepth = 0;
  const dz = $('#dropzone');
  const hasFiles = e => e.dataTransfer && Array.from(e.dataTransfer.types || []).indexOf('Files') >= 0;
  window.addEventListener('dragenter', e => { if (!hasFiles(e)) return; e.preventDefault(); dragDepth++; if (dz && !$('#login').classList.contains('on') && !$('#setup').classList.contains('on')) dz.classList.add('on'); });
  window.addEventListener('dragover', e => { if (hasFiles(e)) e.preventDefault(); });
  window.addEventListener('dragleave', e => { if (!hasFiles(e)) return; dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth && dz) dz.classList.remove('on'); });
  window.addEventListener('drop', e => {
    if (!e.dataTransfer || !e.dataTransfer.files || !e.dataTransfer.files.length) return;
    e.preventDefault(); dragDepth = 0; if (dz) dz.classList.remove('on');
    if ($('#login').classList.contains('on') || $('#setup').classList.contains('on')) return;
    uploadFiles(Array.from(e.dataTransfer.files));
  });
  $('#btn-batch').addEventListener('click', () => {
    if (S.q) { toast('搜索模式下不能批量选择，请先清空搜索'); return; }
    S.batchMode = !S.batchMode; S.selected.clear(); syncSide();
    if (['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'].includes(S.view)) renderBooks($('#view'));
  });
  const ovBtn = $('#btn-overview'); if (ovBtn) ovBtn.addEventListener('click', openLibraryOverview);
  const cmdBtn = $('#btn-cmdk'); if (cmdBtn) cmdBtn.addEventListener('click', openCmdk);
  const qClear = $('#q-clear');
  if (qClear) qClear.addEventListener('click', () => {
    clearSearchTimer();
    const q = $('#q'); if (q) { q.value = ''; q.focus(); }
    S.q = ''; S.searchRes = null; syncSearchClear(); renderView();
  });
  const cmdInput = $('#cmdk-input');
  if (cmdInput) cmdInput.addEventListener('input', () => { S.cmdkIndex = 0; renderCmdk(); });
  const cmdList = $('#cmdk-list');
  if (cmdList) cmdList.addEventListener('click', e => { const it = e.target.closest('[data-cidx]'); if (it) runCmdk(+it.dataset.cidx); });
  const cmdWrap = $('#cmdk');
  if (cmdWrap) cmdWrap.addEventListener('click', e => { if (e.target.id === 'cmdk') closeCmdk(); });
  // 侧栏导航补全键盘语义
  $$('#side .nav-item').forEach(el => { el.setAttribute('role', 'button'); el.setAttribute('tabindex', '0'); });
  // 搜索
  $('#q').addEventListener('input', e => {
    syncSearchClear();
    clearSearchTimer();
    qSearchTimer = setTimeout(() => {
      qSearchTimer = null;
      const val = ($('#q') && $('#q').value ? $('#q').value : '').trim();
      S.q = val; S.searchRes = null;
      if (val && S.batchMode) { S.batchMode = false; S.selected.clear(); syncSide(); }
      renderView();
    }, 100);
  });
  $('#q').addEventListener('keydown', e => {
    if (e.key === 'Escape' && $('#q').value) {
      e.preventDefault(); e.stopPropagation();
      clearSearchTimer();
      const qel = $('#q'); qel.value = ''; S.q = ''; S.searchRes = null; syncSearchClear(); renderView();
    }
  });
  $('#qfull').addEventListener('click', () => {
    S.ftsSearch = !S.ftsSearch; localStorage.setItem('shuge_fts_search', S.ftsSearch ? '1' : '0'); syncSide();
    toast(S.ftsSearch ? '已开启全文搜索：同时搜书名和正文' : '已关闭全文搜索：只搜书名/作者/标签');
    if (S.q) renderView();
  });
  $('#sort').addEventListener('change', e => { S.sort = e.target.value; if (!S.q && ['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'].includes(S.view)) reloadBooks(false, renderToken); });
  $('#layoutseg').addEventListener('click', e => {
    const b = e.target.closest('[data-layout]'); if (!b) return;
    switchLayout(b.dataset.layout);
  });
  // 自动加载下一页
  let viewScrollSave = 0;
  $('#view').addEventListener('scroll', () => {
    const v = $('#view');
    const now = Date.now();
    if (now - viewScrollSave > 300) {
      viewScrollSave = now;
      if (shelfPref('rememberPos') !== false) { try { localStorage.setItem('shuge_scroll_' + S.view, String(v.scrollTop)); } catch (e) {} }
    }
    if (v.scrollTop + v.clientHeight > v.scrollHeight - 400) {
      if (!S.q && ['shelf', 'reading', 'fav', 'tag', 'custom', 'author', 'series'].includes(S.view) && S.books.length < S.total && !window._loadingMore) {
        window._loadingMore = true;
        reloadBooks(true).finally(() => { window._loadingMore = false; });
      }
    }
  }, { passive: true });

  // 主区域点击
  $('#view').addEventListener('click', async e => {
    const fmtEl = e.target.closest('.chip[data-fmt]');
    if (fmtEl) { S.fmt = fmtEl.dataset.fmt; reloadBooks(false, renderToken); return; }
    const stEl = e.target.closest('.chip[data-status]');
    if (stEl) { S.status = stEl.dataset.status; reloadBooks(false, renderToken); return; }
    const selEl = e.target.closest('[data-sel]');
    if (selEl) {
      const id = selEl.dataset.sel;
      if (S.selected.has(id)) S.selected.delete(id); else S.selected.add(id);
      renderBooks($('#view')); return;
    }
    const batchEl = e.target.closest('[data-batch]');
    if (batchEl) { batchAction(batchEl.dataset.batch); return; }
    const facetEl = e.target.closest('[data-facet]');
    if (facetEl) {
      const typ = facetEl.dataset.facet, name = facetEl.dataset.name;
      resetBrowseState();
      if (typ === 'author') { S.view = 'author'; S.author = name; S.series = ''; } else { S.view = 'series'; S.series = name; S.author = ''; }
      S.tag = null; S.shelfId = null;
      renderView(); syncSide(); return;
    }
    const ctabEl = e.target.closest('[data-ctab]');
    if (ctabEl) { S.curateTab = ctabEl.dataset.ctab; if (S.curate) drawCurate(); else renderView(); return; }
    const dfilterEl = e.target.closest('[data-dfilter]');
    if (dfilterEl) { S.dupeFilter = dfilterEl.dataset.dfilter; if (S.curate) drawCurate(); return; }
    const sfilterEl = e.target.closest('[data-sfilter]');
    if (sfilterEl) { S.searchFilter = sfilterEl.dataset.sfilter; renderView(); return; }
    const hitOpenEl = e.target.closest('[data-hit-open]');
    if (hitOpenEl) { openReader(hitOpenEl.dataset.hitOpen); return; }
    const hitEl = e.target.closest('[data-hit-book]');
    if (hitEl) { openReader(hitEl.dataset.hitBook, { chapter: +hitEl.dataset.hitChapter, snip: hitEl.dataset.hitSnip || '' }); return; }
    const histEl = e.target.closest('[data-history]');
    if (histEl) { S.q = histEl.dataset.history || ''; const qi = $('#q'); if (qi) qi.value = S.q; S.searchRes = null; renderView(); return; }
    const srangeEl = e.target.closest('[data-statsrange]');
    if (srangeEl) { S.statsRange = srangeEl.dataset.statsrange === 'month' ? 'month' : 'week'; try { localStorage.setItem('shuge_stats_range', S.statsRange); } catch (err) {} renderView(true); return; }
    const actEl = e.target.closest('[data-act]');
    if (actEl) {
      const act = actEl.dataset.act, id = actEl.dataset.id;
      if (act === 'continue-read') { e.stopPropagation(); openReader(id); return; }
      if (act === 'clear-filters') { S.fmt = 'all'; S.status = 'all'; if (!S.q) reloadBooks(false, renderToken); else renderView(); return; }
      if (act === 'toggle-filters') { S.filtersOpen = !S.filtersOpen; renderBooks($('#view')); return; }
      if (act === 'empty-upload') { pickUpload(); return; }
      if (act === 'empty-scan') { doScan(); return; }
      if (act === 'goto-shelf') { S.view = 'shelf'; resetBrowseState(); renderView(); syncSide(); return; }
      if (act === 'alias-mgr') { openAuthorAliasModal(); return; }
      if (act === 'portable-export') { openPortableExportModal(); return; }
      if (act === 'portable-import') { pickPortableImport(); return; }
      if (act === 'portable-jobs') { openPortableJobsModal(); return; }
      if (act === 'search-clear-filters') { S.searchAuthor = ''; S.searchTag = ''; S.searchFmt = 'all'; S.searchStatus = 'all'; renderView(); return; }
      if (act === 'search-clear-history') { S.searchHistory = []; try { localStorage.setItem('shuge_search_hist', '[]'); } catch (err) {} renderView(); return; }
      if (act === 'detail') { e.stopPropagation(); openDetail(id); return; }
      if (act === 'load-more') { reloadBooks(true); return; }
      if (act === 'notes-search') { const inp = $('#notes-q'); S.notesQ = inp ? inp.value.trim() : ''; S.notes = null; renderView(); return; }
      if (act === 'notes-clear') { S.notesQ = ''; S.notesOnlyNote = false; S.notes = null; renderView(); return; }
      if (act === 'notes-all') { S.notesOnlyNote = false; S.notes = null; renderView(); return; }
      if (act === 'notes-onlynote') { S.notesOnlyNote = true; S.notes = null; renderView(); return; }
      if (act === 'notes-export') { const qs = []; if (S.notesQ) qs.push('q=' + encodeURIComponent(S.notesQ)); if (S.notesOnlyNote) qs.push('note=1'); qs.push('fmt=' + (actEl.dataset.fmt || 'md')); downloadUrl('/api/annotations/export?' + qs.join('&')); return; }
      if (act === 'note-jump') {
        const an = +(actEl.dataset.anchor);
        openReader(actEl.dataset.book, { chapter: +actEl.dataset.chapter, snip: actEl.dataset.quote || '', anchor: isNaN(an) ? null : an });
        return;
      }
      if (act === 'notes-open') { openReader(id, { chapter: +actEl.dataset.chapter || 0 }); return; }
      if (act === 'note-edit') { openNoteEditor(id); return; }
      if (act === 'note-del') { if (!confirm('删除这条批注？')) return; await post('/api/annotations/delete', { id: +id }); toast('已删除'); S.notes = null; renderView(true); return; }
      if (act === 'arc-upload') { pickUpload(); return; }
      if (act === 'arc-toggle') { toggleArchive(id); return; }
      if (act === 'arc-extract') { extractArchive(id); return; }
      if (act === 'export-md') { downloadUrl('/api/export_list?fmt=md'); return; }
      if (act === 'export-csv') { downloadUrl('/api/export_list?fmt=csv'); return; }
      if (act === 'goto-archives') { S.view = 'archives'; resetBrowseState(); renderView(); syncSide(); return; }
      if (act === 'reveal') { const r = await post('/api/book/' + id + '/reveal', {}).catch(x => ({error: x.message})); if (r.error) toast(r.error); return; }
      if (act === 'pick-folder') { pickFolder(); return; }
      if (act === 'do-setup') { submitSetup(); return; }
      if (['goal-set', 'fts-start', 'fts-force', 'fts-clear', 'dupe-keep', 'dupe-apply', 'dupe-compare', 'dupe-auto-content', 'dupe-ignore', 'dupe-unignore', 'logs-view', 'q-reveal', 'q-purge-open', 'q-restore', 'q-restore-all', 'forensics-export', 'rule-del', 'dict-edit', 'rule-import', 'rule-export', 'rule-export-all', 'tpl-new', 'tpl-edit', 'tpl-use', 'tpl-del', 'autotag-new', 'autotag-del', 'autotag-apply', 'pipe-browse', 'pipe-preview', 'pipe-apply', 'pipe-discard', 'pipe-undo', 'gather-browse', 'gather-clear', 'gather-preview', 'gather-apply', 'gather-undo', 'author-org-preview', 'author-org-apply', 'author-org-undo', 'export-md2', 'export-csv2', 'batch-goto'].includes(act)) { sheetAction(act, actEl).catch(err => toast('操作失败：' + (err && err.message ? err.message : err))); return; }
    }
    // 批量模式下点击卡片 = 勾选
    const row = e.target.closest('.card,.row,.s3d-book');
    if (row) {
      const id2 = row.dataset.id;
      if (S.batchMode) { if (S.selected.has(id2)) S.selected.delete(id2); else S.selected.add(id2); renderBooks($('#view')); return; }
      const b = S.books.find(x => x.id === id2);
      if (b && b.kind === 'book') openReader(id2); else if (b && b.kind !== 'book') openReader(id2).catch(() => {}); else openDetail(id2);
    }
  });
  $('#view').addEventListener('keydown', e => {
    if (e.target && e.target.id === 'setup-path' && e.key === 'Enter') { e.preventDefault(); submitSetup(); }
    if (e.target && e.target.id === 'notes-q' && e.key === 'Enter') { e.preventDefault(); S.notesQ = (e.target.value || '').trim(); S.notes = null; renderView(); }
    if ((e.key === 'Enter' || e.key === ' ') && e.target && e.target.getAttribute && e.target.getAttribute('role') === 'button' && e.target.dataset.act === 'continue-read') { e.preventDefault(); e.target.click(); return; }
    if ((e.key === 'Enter' || e.key === ' ') && e.target && e.target.classList && e.target.classList.contains('facet-card')) { e.preventDefault(); e.target.click(); }
  });
  $('#view').addEventListener('change', e => {
    const el = e.target; if (!el) return;
    if ('sauthor' in el.dataset) { S.searchAuthor = el.value || ''; S.searchRes = null; renderView(); }
    else if ('stag' in el.dataset) { S.searchTag = el.value || ''; S.searchRes = null; renderView(); }
    else if ('sfmt' in el.dataset) { S.searchFmt = el.value || 'all'; S.searchRes = null; renderView(); }
    else if ('sstatus' in el.dataset) { S.searchStatus = el.value || 'all'; S.searchRes = null; renderView(); }
  });

  // 弹窗事件
  $('#modal').addEventListener('click', e => {
    if (e.target.id === 'modal') return closeModal();
    // 功能开关
    const featBtn = e.target.closest('[data-scfeat]');
    if (featBtn) {
      const k = featBtn.dataset.scfeat, next = !SC.featureOn(k);
      SC.featureSet(k, next);
      featBtn.classList.toggle('on', next); featBtn.setAttribute('aria-checked', String(next));
      const row = featBtn.closest('.sc-item'); const m = row && row.querySelector('.sc-mod'); if (m) m.classList.toggle('off', next);
      refreshScBadges(); flashScSaved(next ? '已开启' : '已关闭');
      return;
    }
    if (e.target.closest('#sc-feat-on')) { SC.resetFeatures(); renderSettingsCenter(); flashScSaved('已全部开启'); return; }
    // 设置中心导航 / 恢复 / 导入导出 / 控件
    if (e.target.closest('#sc-search-clear') || e.target.closest('#sc-search-clear2') || e.target.closest('#sc-empty-clear')) {
      const s = $('#sc-search'); if (s) { s.value = ''; try { s.focus(); } catch (err) {} }
      scFilter('');
      return;
    }
    const scNav = e.target.closest('[data-scnav]');
    if (scNav) {
      S.scGroup = scNav.dataset.scnav;
      const s = $('#sc-search'); if (s) s.value = '';
      const grpBox = $('#sc-groups'); if (grpBox) grpBox.scrollTop = 0;
      scFilter('');
      return;
    }
    const scReset = e.target.closest('.sc-grp-reset');
    if (scReset) { SC.resetGroup(scReset.dataset.group).then(() => { renderSettingsCenter(); flashScSaved('已恢复默认'); }); return; }
    if (e.target.closest('#sc-reset-all')) {
      if (!confirm('全部恢复默认设置吗？本机当前设置将回到默认值。')) return;
      SC.resetAll().then(() => { renderSettingsCenter(); flashScSaved('已全部恢复默认'); }); return;
    }
    if (e.target.closest('#sc-export')) { scExportPrefs(); return; }
    if (e.target.closest('#sc-import')) { const f = $('#sc-import-file'); if (f) { f.value = ''; f.click(); } return; }
    const ctl = e.target.closest('[data-scctl]');
    if (ctl) { scControlClick(ctl); return; }
    const ovEl = e.target.closest('[data-ov]');
    if (ovEl) { ovNavigate(ovEl.dataset); return; }
    const toolEl = e.target.closest('[data-toolact]');
    if (toolEl) { modalToolAction(toolEl.dataset.toolact, toolEl); return; }
    const tagEl = e.target.closest('[data-tact]');
    if (tagEl) { tagMgrAction(tagEl.dataset.tact, tagEl.dataset.v); return; }
    const actEl = e.target.closest('[data-mact]');
    if (actEl) { modalAction(actEl.dataset.mact, actEl.dataset.v, actEl); return; }
  });
  $('#modal').addEventListener('input', e => {
    const s = $('#sc-search');
    if (s && e.target === s) { scFilter(s.value); return; }
    const ctl = e.target.closest('[data-scctl]'); if (!ctl) return;
    const g = ctl.dataset.group, k = ctl.dataset.key, type = ctl.dataset.scctl;
    if (type === 'slider') { SC.set(g, k, +ctl.value); const val = ctl.parentElement.querySelector('.sc-val'); if (val) val.textContent = ctl.value; refreshScBadges(); flashScSaved(); }
    else if (type === 'number') { SC.set(g, k, ctl.value); refreshScBadges(); flashScSaved(); }
    else if (type === 'color') { SC.set(g, k, ctl.value); refreshScBadges(); flashScSaved(); }
  });
  $('#modal').addEventListener('change', e => {
    if (e.target && e.target.closest && e.target.closest('#portable-list')) { updatePortableSelCount(); return; }
    const ctl = e.target.closest('[data-scctl]'); if (!ctl) return;
    const g = ctl.dataset.group, k = ctl.dataset.key, type = ctl.dataset.scctl;
    if (type === 'select') { SC.set(g, k, ctl.value); refreshScBadges(); flashScSaved(); }
    else if (type === 'number') {
      const f = (SC.SCHEMA[g] || []).find(x => x.key === k);
      const raw = ctl.value.trim();
      const num = Number(raw);
      const lo = f && f.min != null ? f.min : -Infinity, hi = f && f.max != null ? f.max : Infinity;
      if (raw === '' || !isFinite(num) || num < lo || num > hi) {
        toast('输入需在 ' + lo + ' – ' + hi + ' 之间，已保留上一个可用值' + (k === 'port' ? '；端口修改后需重启程序生效' : ''));
        ctl.value = SC.get(g, k);
        return;
      }
      SC.set(g, k, ctl.value); ctl.value = SC.get(g, k); refreshScBadges(); flashScSaved();
    }
    else if (type === 'colorclear') { SC.set(g, k, ''); renderSettingsCenter(); flashScSaved('已清除颜色'); }
  });
  const scImpFile = $('#sc-import-file');
  if (scImpFile) scImpFile.addEventListener('change', e => { scImportPrefsFile(e.target.files && e.target.files[0]); });
  $('#modal').addEventListener('keydown', e => {
    if (e.target.id === 'tagadd' && e.key === 'Enter') {
      const v = e.target.value.trim(); if (!v || !S.modalData) return;
      const b = S.modalData.book; const tags = Array.from(new Set([...(b.tags || []), v]));
      post('/api/book/' + b.id + '/meta', { tags }).then(r => {
        S.modalData.book = r.book; syncBook(r.book); renderModal(); syncMetaAfterStateChange();
        setTimeout(() => { const el = $('#tagadd'); if (el) el.focus(); }, 0);
      }).catch(() => toast('保存标签失败'));
    }
  });

  // 编辑器
  $('#editor').addEventListener('click', e => {
    const el = e.target.closest('[data-eact]');
    if (el) { epubEditorAction(el.dataset.eact, el); return; }
    if (e.target.id === 'editor') closeEditor();
  });
  $('#editor').addEventListener('change', e => {
    if (e.target && e.target.id === 'ed-cover-file' && e.target.files && e.target.files[0]) uploadEditorCover(e.target.files[0]);
    if (e.target && e.target.id === 'tx-preset' && S.editor && S.editor.mode === 'txt') {
      const p = (S.editor.info.presets || []).find(x => x.id === e.target.value);
      if (p && $('#tx-regex')) $('#tx-regex').value = p.regex;
    }
  });

  // 阅读器
  $('#r-back').addEventListener('click', closeReader);
  $('#r-scroll').addEventListener('scroll', () => {
    if (!R.open) return;
    markReaderActive();
    if (R.kind !== 'epub' && R.kind !== 'txt') return;
    if (!R._rafScroll) {
      R._rafScroll = requestAnimationFrame(() => { R._rafScroll = 0; updatePct(); });
    }
    const now = Date.now();
    if (now - (R._lastSaveReq || 0) > 350) { R._lastSaveReq = now; saveProgress(); }
  }, { passive: true });
  $('#r-prev').addEventListener('click', () => gotoChapter(R.idx - 1));
  $('#r-next').addEventListener('click', () => gotoChapter(R.idx + 1));
  function toggleReaderPanel(tab) {
    const p = $('#r-panel'); if (!p) return;
    if (p.classList.contains('open') && R.panelTab === tab) { p.classList.remove('open'); return; }
    if (tab === 'search') { openSearchPanel(); return; }
    p.classList.add('open'); switchPanelTab(tab);
  }
  $('#r-toc-btn').addEventListener('click', () => toggleReaderPanel('toc'));
  $('#r-bm-btn').addEventListener('click', () => { if (SC.featureOn('reader_bookmark')) addBookmark(); });
  $('#r-search-btn').addEventListener('click', () => { if (SC.featureOn('reader_search')) toggleReaderPanel('search'); });
  $('#r-tts-btn').addEventListener('click', () => { if (SC.featureOn('reader_tts')) toggleTts(); });
  $('#r-set-btn').addEventListener('click', () => $('#r-set').classList.toggle('open'));
  $('#p-close').addEventListener('click', () => $('#r-panel').classList.remove('open'));
  $('.p-tabs').addEventListener('click', e => {
    const t = e.target.closest('[data-ptab]'); if (!t) return;
    const f = { bm: 'reader_bookmark', ann: 'reader_annot', search: 'reader_search' }[t.dataset.ptab];
    if (f && !SC.featureOn(f)) return;
    switchPanelTab(t.dataset.ptab);
  });
  $('#p-list').addEventListener('click', async e => {
    const del = e.target.closest('[data-bmdel]');
    if (del && R.book) {
      const m = (R.bookmarks || []).find(x => String(x.id) === String(del.dataset.bmdel));
      try {
        const r = await post('/api/book/' + R.book.id + '/bookmark_delete', { id: +del.dataset.bmdel });
        R.bookmarks = r.bookmarks || []; renderPanelList();
        if (m) toast('已删除书签', { act: '撤销', fn: async () => { try { const r2 = await post('/api/book/' + R.book.id + '/bookmark', { chapter: m.chapter, pct: m.pct, snippet: m.snippet || '', note: m.note || '' }); R.bookmarks = (r2 && r2.bookmarks) || R.bookmarks; renderPanelList(); toast('已恢复书签'); } catch (e2) { errToast(e2); } } });
      } catch (err) { errToast(err, '删除失败：'); }
      return;
    }
    const anndel = e.target.closest('[data-anndel]');
    if (anndel) {
      const a = (R.annotations || []).find(x => String(x.id) === String(anndel.dataset.anndel));
      if (a) await deleteAnnotation(a);
      return;
    }
    const annjump = e.target.closest('[data-annjump]');
    if (annjump) {
      const a = R.annotations.find(x => String(x.id) === annjump.dataset.annjump); if (!a) return;
      jumpToAnnotation(a);
      return;
    }
    const annex = e.target.closest('[data-annexport]');
    if (annex && R.book) { downloadUrl('/api/book/' + R.book.id + '/annotations/export?fmt=' + annex.dataset.annexport); return; }
    const shit = e.target.closest('[data-shit]');
    if (shit) {
      const a = shit.dataset.shit;
      if (a === 'back') { searchReturnBack(); return; }
      if (a === 'prev') { jumpSearchHit(Math.max(0, (R.searchPos || 0) - 1)); return; }
      if (a === 'next') { jumpSearchHit(Math.min((R.searchHits || []).length - 1, (R.searchPos || 0) + 1)); return; }
    }
    const hit = e.target.closest('[data-rhit]');
    if (hit) { jumpSearchHit(+hit.dataset.rhit); return; }
    const toc = e.target.closest('[data-toc]');
    if (toc) { $('#r-panel').classList.remove('open'); gotoChapter(+toc.dataset.toc); return; }
    const bm = e.target.closest('[data-bmtoc]');
    if (bm) { $('#r-panel').classList.remove('open'); gotoChapter(+bm.dataset.bmtoc, 0); return; }
  });
  $('#r-set').addEventListener('click', e => {
    const t = e.target.closest('button'); if (!t) return;
    const s = R.settings;
    if (t.dataset.wp) {
      if (t.dataset.wp === 'pick') { const f = $('#r-wp-file'); if (f) { f.value = ''; f.click(); } } else resetWallpaper();
      return;
    }
    if (t.dataset.wpdim) { s.wpDim = +t.dataset.wpdim; s.wpOn = !!R.wpUrl || s.wpOn; saveReaderSettings(true); applyReaderSettings({ keepAnchor: true }); return; }
    if (t.dataset.bookfmt === 'on') {
      R.ownFmt = true;
      saveReaderSettings(true); applyReaderSettings();
      $$('#r-set [data-bookfmt]').forEach(x => x.classList.toggle('on', x.dataset.bookfmt === 'on'));
      return;
    }
    if (t.dataset.bookfmt === 'off') {
      // 恢复跟全局：丢弃本书覆盖，回到全局排版
      R.ownFmt = false;
      let g = {};
      try { g = JSON.parse(localStorage.getItem('shuge_reader') || '{}'); } catch (e) {}
      R.settings = cleanReaderSettings(g);
      if (R.book) writeBookFmt(R.book.id, null);
      saveReaderSettings(true); applyReaderSettings({ keepAnchor: true });
      $$('#r-set [data-bookfmt]').forEach(x => x.classList.toggle('on', x.dataset.bookfmt === 'off'));
      return;
    }
    if (t.dataset.fs) s.fs = Math.max(14, Math.min(32, s.fs + (+t.dataset.fs)));
    if (t.dataset.lh) s.lh = +t.dataset.lh;
    if (t.dataset.w) s.w = +t.dataset.w;
    if (t.dataset.ds) s.ds = +t.dataset.ds;
    if (t.dataset.ind != null) s.ind = +t.dataset.ind;
    if (t.dataset.ff) s.ff = t.dataset.ff;
    if (t.dataset.th) s.th = t.dataset.th;
    if (t.dataset.align) s.align = t.dataset.align;
    if (t.dataset.dp !== undefined) s.dp = t.dataset.dp === '1';
    saveReaderSettings(true); applyReaderSettings({ keepAnchor: true });
  });
  // 编码下拉：选择后保存偏好并按新编码重取本章（保留进度/锚点/批注）
  $('#r-set').addEventListener('change', e => {
    const sel = e.target.closest('#r-enc'); if (sel) switchEncoding(sel.value);
  });
  // 脚注/尾注浮层：遮罩 / 关闭按钮退出；浮层内链接只允许安全内链
  const rnote = $('#r-note');
  if (rnote) {
    rnote.addEventListener('click', e => {
      if (e.target.closest('[data-rn="mask"]') || e.target.closest('#r-note-close')) { closeNoteOverlay(); return; }
      const a = e.target.closest('a');
      if (a) {
        e.preventDefault(); e.stopPropagation();
        const href = a.dataset.epubHref || a.getAttribute('href') || '';
        if (!href || href === '#') return;
        closeNoteOverlay();
        handleEpubLink(href);
      }
    });
  }
  $('#r-pdfbar').addEventListener('click', e => { const t = e.target.closest('[data-pdf]'); if (t) pdfAction(t.dataset.pdf); });
  $('#r-selbar').addEventListener('click', e => { const t = e.target.closest('[data-sact]'); if (t) selbarAction(t); });
  const dictClose = $('#r-dict-close'); if (dictClose) dictClose.addEventListener('click', closeDictLookup);
  // EPUB 安全内链：委托点击 a.epub-link；阻止默认跳转/冒泡，不翻页、不触发阅读手势
  $('#r-content').addEventListener('click', e => {
    if (!R.open) return;
    const a = e.target.closest('a.epub-link');
    if (a) {
      e.preventDefault(); e.stopPropagation();
      const href = a.dataset.epubHref || a.getAttribute('href') || '';
      const _sc = $('#r-scroll');
      R.pendingNotePos = { chapter: R.idx, scrollTop: _sc ? _sc.scrollTop : 0, frac: R.frac };
      handleEpubLink(href);
      return;
    }
    // 兜底：EPUB 正文里任何裸 <a> 都不允许导航（外链/相对资源一律拦截）
    const anyA = e.target.closest('a');
    if (anyA && R.kind === 'epub') { e.preventDefault(); e.stopPropagation(); toast('本书链接已被安全拦截'); }
  });
  $('#r-content').addEventListener('mouseup', () => setTimeout(onContentPick, 10));
  $('#r-scroll').addEventListener('touchend', () => setTimeout(onContentPick, 80));
  // 点击已有高亮编辑想法
  $('#r-content').addEventListener('click', e => { const m = e.target.closest('mark[data-ann]'); if (m) { setTimeout(() => { const sel = window.getSelection(); if (sel && !sel.isCollapsed) return; handleAnnotationClick(m.dataset.ann); }, 20); } });
  const pdfStageEl = $('#r-pdfstage');
  if (pdfStageEl) {
    pdfStageEl.addEventListener('mouseup', onPdfPick);
    pdfStageEl.addEventListener('click', e => {
      const m = e.target.closest('[data-ann]'); if (!m) return;
      setTimeout(() => { const sel = window.getSelection(); if (sel && !sel.isCollapsed) return; handleAnnotationClick(m.dataset.ann); }, 20);
    });
  }
  const pdfReflowEl = $('#r-pdfreflow');
  if (pdfReflowEl) {
    pdfReflowEl.addEventListener('mouseup', onPdfPick);
    pdfReflowEl.addEventListener('click', e => {
      const m = e.target.closest('.reflow-ann[data-ann]'); if (!m) return;
      setTimeout(() => { const sel = window.getSelection(); if (sel && !sel.isCollapsed) return; handleAnnotationClick(m.dataset.ann); }, 20);
    });
  }
  // 底部沉底工具栏（手机）：目录 / 搜索 / 书签 / 批注 / 排版 + 本章进度条
  const rbtm = $('#r-btm');
  if (rbtm) rbtm.addEventListener('click', e => {
    const b = e.target.closest('[data-rb]'); if (!b) return;
    const k = b.dataset.rb;
    const f = { search: 'reader_search', bm: 'reader_bookmark', ann: 'reader_annot' }[k];
    if (f && !SC.featureOn(f)) return;
    if (k === 'toc' || k === 'search' || k === 'bm' || k === 'ann') { toggleReaderPanel(k); return; }
    if (k === 'set') { const st = $('#r-set'); st.classList.toggle('open'); if (st.classList.contains('open')) buildSettingsPanel(); return; }
  });
  const rprog = $('#r-prog');
  if (rprog) {
    rprog.addEventListener('input', () => {
      if (!R.open || R.kind === 'pdf' || R.kind === 'cbz') return;
      const sc = $('#r-scroll'); const max = sc.scrollHeight - sc.clientHeight;
      if (max > 0) sc.scrollTop = max * (+rprog.value / 1000);
      const tx = $('#r-prog-t'); if (tx) tx.textContent = Math.round(+rprog.value / 10) + '%';
    });
    rprog.addEventListener('change', () => { updatePct(); saveProgress(true); });
  }
  // 笔记/批注浮层
  const nbox = $('#r-notebox');
  if (nbox) {
    nbox.addEventListener('click', e => {
      const c = e.target.closest('[data-nbcol]');
      if (c) { if (NB) NB.color = c.dataset.nbcol; $$('#nb-colors .cdot').forEach(x => x.classList.toggle('on', x.dataset.nbcol === c.dataset.nbcol)); return; }
      if (e.target.closest('#nb-save')) { submitNotebox(); return; }
      if (e.target.closest('#nb-cancel')) { hideNotebox(); return; }
      if (e.target.closest('#nb-del')) { const a = NB && NB.ann; hideNotebox(); if (a) deleteAnnotation(a); return; }
    });
    nbox.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); submitNotebox(); } });
  }
  const wpf = $('#r-wp-file');
  if (wpf) wpf.addEventListener('change', e => { const f = e.target.files && e.target.files[0]; e.target.value = ''; if (f) onPickWallpaper(f); });
  // 阅读区轻触：显隐工具条（不翻章）；左右边缘滑动翻章（位移阈值+方向+去抖，防误触）
  let tx0 = null, tapMoved = false, swipeLock = 0;
  function swipePx() { return R.settings.swipe === 'high' ? 22 : (R.settings.swipe === 'low' ? 8 : 14); }
  $('#r-scroll').addEventListener('touchstart', e => {
    if (!R.open) return;
    markReaderActive();
    if (e.touches && e.touches.length === 1) {
      tx0 = { x: e.touches[0].clientX, y: e.touches[0].clientY, t: Date.now(), w: window.innerWidth };
      tapMoved = false;
    } else tx0 = null;
  }, { passive: true });
  $('#r-scroll').addEventListener('touchmove', e => { if (tx0 && e.touches && e.touches[0]) { const px = swipePx(); if (Math.abs(e.touches[0].clientX - tx0.x) > px || Math.abs(e.touches[0].clientY - tx0.y) > px) tapMoved = true; } }, { passive: true });
  $('#r-scroll').addEventListener('touchend', e => {
    if (!tx0 || !e.changedTouches || !e.changedTouches.length) return;
    const dx = e.changedTouches[0].clientX - tx0.x, dy = e.changedTouches[0].clientY - tx0.y, dt = Date.now() - tx0.t;
    const w = tx0.w || window.innerWidth;
    const fromLeft = tx0.x <= w * 0.26, fromRight = tx0.x >= w * 0.74;
    tx0 = null;
    const sel = window.getSelection();
    if (sel && !sel.isCollapsed) return;
    // 轻触（几乎无位移）：显隐工具条 / 点高亮编辑由上层的 click 处理
    if (!tapMoved && dt < 380 && Math.abs(dx) < 12 && Math.abs(dy) < 12) {
      if (e.target && e.target.closest && e.target.closest('mark[data-ann]')) return;
      if ((R.panelTab === 'toc' || R.panelTab === 'bm' || R.panelTab === 'ann' || R.panelTab === 'search') && $('#r-panel').classList.contains('open')) {
        // 轻触正文时收起侧栏，不切工具条
        $('#r-panel').classList.remove('open'); $('#r-set').classList.remove('open');
        return;
      }
      // 普通阅读时保持顶栏常驻（返回书架随手可点）；只有沉浸全屏才轻点显隐工具栏
      if ($('#reader').classList.contains('xl-immersive')) toggleChrome();
      return;
    }
    // 边缘翻章：必须从左右边缘起手、横向位移足够大且远大于纵向、时间短、去抖 650ms
    if (Date.now() < swipeLock) return;
    if (!fromLeft && !fromRight) return;
    if (dt > 480 || Math.abs(dx) < 90 || Math.abs(dy) > 45 || Math.abs(dx) < Math.abs(dy) * 2.2) return;
    if (fromLeft && dx < 0) return;
    if (fromRight && dx > 0) return;
    swipeLock = Date.now() + 900;
    if (R.kind === 'pdf') { pdfAction(dx < 0 ? 'next' : 'prev'); return; }
    if (R.kind === 'epub' || R.kind === 'txt' || R.kind === 'cbz') gotoChapter(dx < 0 ? R.idx + 1 : R.idx - 1);
  }, { passive: true });
  // 桌面/触屏点击正文显隐工具条（点高亮、按钮、链接、选中的文字除外）
  $('#r-scroll').addEventListener('click', e => {
    if (!R.open || R.kind === 'ext') return;
    markReaderActive();
    if (e.target && e.target.closest && e.target.closest('mark[data-ann],button,a,input,textarea,.r-end,img')) return;
    const sel = window.getSelection(); if (sel && !sel.isCollapsed) return;
    if ($('#r-dictbox') && $('#r-dictbox').classList.contains('on')) { closeDictLookup(); return; }
    if ($('#r-panel').classList.contains('open')) { $('#r-panel').classList.remove('open'); return; }
    if ($('#r-set').classList.contains('open')) { $('#r-set').classList.remove('open'); return; }
    if (R.settings.autoHideChrome === false) return;
    if (e.pointerType === 'touch' || ('ontouchstart' in window)) { /* 触屏轻触已在 touchend 处理，避免双触发 */ return; }
    if ($('#reader').classList.contains('xl-immersive')) toggleChrome();
  });
  // 阅读进度：页面隐藏/关闭/切后台强制落盘（keepalive），联网或回到前台补传失败队列
  window.addEventListener('pagehide', () => { try { sendProgressKeepalive(); } catch (e) {} });
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') { try { sendProgressKeepalive(); } catch (e) {} } else { flushProgressQueue(); } });
  const rcBar = $('#r-conflict');
  if (rcBar) rcBar.addEventListener('click', e => {
    const b = e.target.closest('[data-rc]'); if (!b) return;
    const cur = R.conflict;
    if (b.dataset.rc === 'jump' && cur) {
      R.lastRev = cur.rev != null ? cur.rev : R.lastRev;
      hideConflictBanner();
      if (R.open) gotoChapter(cur.chapter || 0, cur.frac || 0);
    } else {
      if (rcBar.dataset.rev) R.lastRev = +rcBar.dataset.rev;
      hideConflictBanner();
    }
  });
  window.addEventListener('online', () => { flushProgressQueue(); });
  setTimeout(flushProgressQueue, 2500);
  setTimeout(() => { if (R.settings.wpOn && !R.wpUrl) wpLoad().then(() => { try { applyReaderSettings(); } catch (e) {} }); }, 300);
  // 键盘：无障碍与快捷键（侧栏/卡片 Enter 可达，弹窗焦点循环，Alt+数字切页，? 帮助）
  document.addEventListener('keydown', e => {
    // 中文输入法组合输入中（isComposing / 229）不响应任何全局快捷键，避免选字回车误触命令
    if (e.isComposing || e.keyCode === 229) return;
    if (R.open) markReaderActive();
    // 星流引擎 STELLA 全局入口：Ctrl+Shift+E / ⌘⇧E 打开或收起；从别的面板按一下直接切回（工作现场保留）
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && !e.altKey && (e.key === 'e' || e.key === 'E')) {
      const loginEl = $('#login'), setupEl = $('#setup'), editorEl = $('#editor');
      const modalBusy = document.getElementById('cmdk').classList.contains('on');
      if (!(loginEl && loginEl.classList.contains('on')) && !(setupEl && setupEl.classList.contains('on')) &&
          !(editorEl && editorEl.classList.contains('on')) && !modalBusy) {
        e.preventDefault();
        if (window.ShugeToolbox && typeof window.ShugeToolbox.open === 'function') {
          const onStella = $('#modal').classList.contains('on') && !!document.getElementById('tb-st-body');
          if (onStella) closeModal(); else window.ShugeToolbox.open('stella');
        }
        return;
      }
    }
    // 快速操作面板 Ctrl+K / ⌘K 与面板内导航（先于输入框守卫处理）
    if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key === 'k' || e.key === 'K')) {
      if (!$('#login').classList.contains('on')) { e.preventDefault(); openCmdk(); }
      return;
    }
    if (S.cmdkOpen) {
      if (e.key === 'Escape') { e.preventDefault(); closeCmdk(); return; }
      if (e.key === 'Tab') {
        const wrap = $('#cmdk');
        if (wrap) {
          const f = Array.from(wrap.querySelectorAll('input, button')).filter(x => !x.disabled && x.offsetParent !== null);
          if (!f.length) { e.preventDefault(); return; }
          const first = f[0], last = f[f.length - 1], active = document.activeElement;
          if (f.length === 1 || (e.shiftKey && (active === first || !wrap.contains(active)))) { e.preventDefault(); (e.shiftKey ? last : first).focus(); return; }
          if (!e.shiftKey && (active === last || !wrap.contains(active))) { e.preventDefault(); first.focus(); return; }
        }
        return;
      }
      if (e.key === 'ArrowDown') { e.preventDefault(); if (S.cmdkItems.length) { S.cmdkIndex = Math.min(S.cmdkItems.length - 1, S.cmdkIndex + 1); renderCmdk(); } return; }
      if (e.key === 'ArrowUp') { e.preventDefault(); if (S.cmdkItems.length) { S.cmdkIndex = Math.max(0, S.cmdkIndex - 1); renderCmdk(); } return; }
      if (e.key === 'Enter') { e.preventDefault(); runCmdk(S.cmdkIndex); return; }
    }
    if (e.key === 'Escape') {
      if (R.noteOverlay) { closeNoteOverlay(); return; }
      if (S.cmdkOpen) return closeCmdk();
      if ($('#editor').classList.contains('on')) return closeEditor();
      if ($('#modal').classList.contains('on')) return closeModal();
      if (R.open) {
        if ($('#r-dictbox') && $('#r-dictbox').classList.contains('on')) { closeDictLookup(); return; }
        if ($('#r-notebox').classList.contains('on')) { hideNotebox(); return; }
        const panelOpen = $('#r-panel').classList.contains('open') || $('#r-set').classList.contains('open') || $('#r-selbar').classList.contains('on');
        if (panelOpen) { $('#r-panel').classList.remove('open'); $('#r-set').classList.remove('open'); hideSelbar(); return; }
        const rdEsc = $('#reader');
        if (rdEsc && rdEsc.classList.contains('xl-immersive')) {
          if (window.XL && typeof window.XL.toggleImmersive === 'function') window.XL.toggleImmersive(false);
          else { rdEsc.classList.remove('xl-immersive', 'xl-cursor-hide'); toggleChrome(false); }
          return;
        }
        if (rdEsc && rdEsc.classList.contains('chrome-off')) { toggleChrome(false); return; }
        closeReader(); return;
      }
    }
    if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey && $('#modal').classList.contains('on') && $('#modal .sc-card')) {
      const ae = document.activeElement;
      const typing = ae && (/^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName) || ae.isContentEditable);
      if (!typing) {
        const s = $('#sc-search');
        if (s) { e.preventDefault(); s.focus(); if (s.select) s.select(); return; }
      }
    }
    // 阅读器快捷键（无输入焦点、非弹窗时）
    if (R.open && !e.ctrlKey && !e.metaKey && !e.altKey) {
      const ae = document.activeElement;
      const typing = ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA' || ae.isContentEditable);
      if (!typing) {
        if (e.key === ' ' || e.key === 'PageDown') {
          if (e.key === ' ' && e.shiftKey && R.kind !== 'pdf') { e.preventDefault(); const sc = $('#r-scroll'); if (sc.scrollTop <= 8) gotoChapter(R.idx - 1); else sc.scrollBy({ top: -sc.clientHeight * 0.9, behavior: 'auto' }); return; }
          if (e.key === ' ' && !e.shiftKey && R.kind !== 'pdf') { e.preventDefault(); const sc = $('#r-scroll'); const atEnd = sc.scrollTop + sc.clientHeight >= sc.scrollHeight - 60; if (atEnd) gotoChapter(R.idx + 1); else sc.scrollBy({ top: sc.clientHeight * 0.9, behavior: 'auto' }); return; }
          if (e.key === 'PageDown' && R.kind !== 'pdf') { e.preventDefault(); const sc = $('#r-scroll'); const atEnd = sc.scrollTop + sc.clientHeight >= sc.scrollHeight - 60; if (atEnd) gotoChapter(R.idx + 1); else sc.scrollBy({ top: sc.clientHeight * 0.9, behavior: 'auto' }); return; }
        }
        if (e.key === 'PageUp' && R.kind !== 'pdf') { e.preventDefault(); gotoChapter(R.idx - 1); return; }
        if (e.key === 'Home' && R.kind !== 'pdf') { e.preventDefault(); const sc = $('#r-scroll'); if (sc.scrollTop > 10) sc.scrollTop = 0; else gotoChapter(0); return; }
        if (e.key === 'End' && R.kind !== 'pdf') { e.preventDefault(); const sc = $('#r-scroll'); if (sc.scrollTop + sc.clientHeight < sc.scrollHeight - 10) sc.scrollTop = sc.scrollHeight; else gotoChapter(R.total - 1); return; }
        if (e.key === '+' || e.key === '=') { R.settings.fs = Math.min(32, R.settings.fs + 1); applyReaderSettings(); saveReaderSettings(); return; }
        if (e.key === '-' || e.key === '_') { R.settings.fs = Math.max(14, R.settings.fs - 1); applyReaderSettings(); saveReaderSettings(); return; }
      }
    }
    // 阅读器 Ctrl/⌘ 快捷键（必须在非组合键分支之外，否则永远进不来）
    if (R.open && (e.ctrlKey || e.metaKey) && !e.altKey) {
      const ae2 = document.activeElement;
      const k = (e.key || '').toLowerCase();
      if (k === 'f') { e.preventDefault(); openSearchPanel(); return; }
      if (k === 't' && R.kind !== 'pdf') { e.preventDefault(); $('#r-panel').classList.add('open'); switchPanelTab('toc'); return; }
      if (k === 'b' && R.kind !== 'pdf' && R.kind !== 'cbz' && R.kind !== 'ext') { e.preventDefault(); addBookmark(); return; }
    }
    if (e.key === 'Tab' && $('#modal').classList.contains('on')) {
      const m = $('#modal');
      const f = Array.from(m.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')).filter(x => !x.disabled && x.offsetParent !== null);
      if (f.length) {
        const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && (document.activeElement === first || !m.contains(document.activeElement))) { e.preventDefault(); last.focus(); return; }
        if (!e.shiftKey && (document.activeElement === last || !m.contains(document.activeElement))) { e.preventDefault(); first.focus(); return; }
      }
    }
    if (e.target && /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
    if ((e.key === 'Enter' || e.key === ' ') && e.target && e.target.classList && (e.target.classList.contains('nav-item') || e.target.classList.contains('tag-link') || e.target.classList.contains('shelf-link'))) { e.preventDefault(); e.target.click(); return; }
    if ((e.key === 'Enter' || e.key === ' ') && e.target && e.target.classList && (e.target.classList.contains('card') || e.target.classList.contains('row'))) { e.preventDefault(); e.target.click(); return; }
    if (e.key === '?' && !R.open) { e.preventDefault(); showShortcutsHelp(); return; }
    if (e.altKey && /^[1-9]$/.test(e.key) && !R.open) {
      e.preventDefault();
      const order = ['shelf', 'reading', 'fav', 'notes', 'stats', 'authors', 'series', 'curate', 'archives'];
      const nav = document.querySelector('.nav-item[data-nav="' + order[+e.key - 1] + '"]');
      if (nav) nav.click();
      return;
    }
    if (e.key === '/' && !R.open && !$('#modal').classList.contains('on')) { e.preventDefault(); if ($('#q')) $('#q').focus(); return; }
    if (!R.open) return;
    if (e.key === 'ArrowLeft') gotoChapter(R.idx - 1);
    else if (e.key === 'ArrowRight') gotoChapter(R.idx + 1);
  });
  window.addEventListener('beforeunload', () => {
    if (R.open && R.book && R.kind !== 'ext') {
      const body = { chapter: R.idx, pct: Math.round(R.pct * 10) / 10, seconds: Math.min(120, Math.max(0, (Date.now() - R.lastTrack) / 1000)) };
      try { fetch('/api/book/' + R.book.id + '/progress', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': S.csrf || '' }, body: JSON.stringify(body), keepalive: true }).catch(() => {}); } catch (err) {}
    }
  });
  // 每分钟保存一次阅读时长
  setInterval(() => { if (R.open && R.book && R.kind !== 'ext' && R.total) saveProgress(false); }, 60000);
}

/* 主题 */
function applyTheme() {
  document.documentElement.dataset.theme = S.theme;
}
function toggleTheme() {
  const next = S.theme === 'dark' ? 'light' : 'dark';
  if (window.SC && SC.state && typeof window.SC.set === 'function') window.SC.set('shelf', 'theme', next);
  else setThemePreference(next);
}
try {
  if (window.matchMedia) {
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const onSysTheme = () => { if (themePref === 'system') { S.theme = resolveThemePref('system'); try { localStorage.setItem('shuge_theme', S.theme); } catch (e) {} applyTheme(); } };
    if (mq.addEventListener) mq.addEventListener('change', onSysTheme);
    else if (mq.addListener) mq.addListener(onSysTheme);
  }
} catch (e) {}

/* 扫描状态 */
let scanTimer = null;
function showScanState() {}
function showScan() {
  const sb = $('#scanbar'); const s = S.scan || {};
  if (!s.running) { sb.classList.remove('on'); return; }
  sb.classList.add('on');
  $('#scan-text').textContent = '正在整理书库 · ' + (s.phase || '') + ' ' + (s.done || 0) + ' / ' + (s.total || 0);
  $('#scan-prog').style.width = (s.total ? Math.round((s.done / s.total) * 100) : 0) + '%';
}
function pollScan() {
  if (scanTimer) return;
  const tick = async () => {
    try {
      const st = await api('/api/scan'); S.scan = st;
      const bs = $('#btn-scan'); if (bs) bs.classList.toggle('spin', !!st.running);
      showScan();
      if (!st.running) {
        clearInterval(scanTimer); scanTimer = null; $('#scanbar').classList.remove('on');
        await refreshData(true);
        if (st.error) toast('整理出错：' + st.error); else toast('整理完成 · 共 ' + ((S.meta.counts || {}).book || 0) + ' 本电子书');
      }
    } catch (e) {}
  };
  scanTimer = setInterval(tick, 900); tick();
}
async function doScan() {
  try { const st = await post('/api/scan', {}); S.scan = st; const bs = $('#btn-scan'); if (bs) bs.classList.add('spin'); showScan(); pollScan(); }
  catch (e) { toast('启动整理失败：' + e.message); }
}

/* 启动 */
(async function init() {
  SC.setBridge(SC_BRIDGE);
  SC.init();
  applyFeatures();
  (function applyBootPrefs() {
    const p = SC.state; if (!p) return;
    applyZoomPref(p.shelf.zoom); applyMotionPref(p.shelf.reduceMotion);
    const v = $('#view'); if (v) { v.dataset.density = p.shelf.density; v.dataset.cardsize = p.shelf.cardSize; }
  })();
  applyTheme();
  restoreUiState();
  if (shelfPref('rememberPos') !== false) { try { const sc = localStorage.getItem('shuge_scroll_' + S.view); if (sc && +sc > 50 && !S.q) S._restoreScroll = +sc; } catch (e) {} }
  bindStatic();
  bindContextMenu();
  if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1')) {
    try { navigator.serviceWorker.register('/sw.js').catch(() => {}); } catch (e) {}
  }
  let bootRetry = 0;
  async function bootLoad() {
    try {
      await refreshData();
      window.__SHUGE_READY__ = Date.now();
      if (S.scan && S.scan.running) { showScan(); pollScan(); }
    } catch (e) {
      if (bootRetry < 1) {
        bootRetry++;
        setTimeout(bootLoad, 600);
        return;
      }
      if (!$('#login').classList.contains('on')) $('#view').innerHTML = '<div class="empty"><b>连不上星流书阁服务</b>' + esc(e.message) + '</div>';
    }
  }
  bootLoad();
})();