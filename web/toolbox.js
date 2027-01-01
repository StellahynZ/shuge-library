/*
 * 星流书阁 第1波 前端：书阁工具箱（web/toolbox.js）
 * 纯本地、经典脚本（非 module）；依赖 app.js 暴露的全局：
 *   api / post / toast / esc / closeModal / modalCard / openPairModal / S
 * 零外域资源、零 WebSocket、零 eval；所有用户内容渲染前 esc 转义；键盘可操作。
 * 契约：wave1-契约.md 第 2 节。
 * 本波两个面板：离线直连向导、USB / 文件夹投递。
 */
(function () {
  'use strict';
  if (window.__TB_LOADED__) return;
  window.__TB_LOADED__ = true;

  /* ---------- 兜底工具（不依赖 app.js 加载顺序） ---------- */
  const g$ = function (sel) { return document.querySelector(sel); };
  const gEsc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };

  /* ---------- 环境兼容（app.js 的函数挂在全局） ---------- */
  function apiP(path, opt) {
    try { if (typeof api === 'function') return api(path, opt); } catch (e) {}
    return Promise.reject(new Error('前端环境尚未就绪，请稍候再试'));
  }
  function postP(path, body) {
    try { if (typeof post === 'function') return post(path, body); } catch (e) {}
    return Promise.reject(new Error('前端环境尚未就绪，请稍候再试'));
  }
  function toastP(msg, opt) { try { if (typeof toast === 'function') toast(msg, opt); } catch (e) {} }
  function closeModalP() { try { if (typeof closeModal === 'function') closeModal(); } catch (e) {} }
  function escP(s) { try { if (typeof esc === 'function') return esc(s); } catch (e) {} return gEsc(s); }
  function errText(e) {
    if (!e) return '请求失败';
    return e.human || e.message || (e.error && e.error.message) || '请求失败';
  }
  function modalCardP(inner, cls) {
    try {
      if (typeof modalCard === 'function') { modalCard(inner, cls); return; }
    } catch (e) {}
    const m = g$('#modal');
    if (m) {
      m.innerHTML = '<div class="v2-card' + (cls ? ' ' + cls : '') + '"><button class="mclose" data-toolact="close">✕</button>' + inner + '</div>';
      m.classList.add('on');
    }
  }

  /* ---------- 模块状态 ---------- */
  const TB = {
    lan: null,        // /api/lan/info 最新结果
    inbox: null,      // /api/inbox/folder/state 最新结果（后端未就绪时为 null）
    health: null,     // /api/maint/health 最新报告
    tasks: [],       // /api/maint/tasks 列表
    taskDetail: null,
    cfgRules: [],    // /api/maint/importcfg rules
    cfgPreview: [],
    notes: null,      // /api/export/notes/preview 最新结果
    multi: null,     // /api/lan/multidevice/state 最新结果
    multiAccess: null,
    multiGuest: null, // guest/ensure 一次性结果（含密码）
    purify: null,     // 净化配置工作区（/api/purify/config）
    purifyTokens: {}, // 试算返回的正则确认令牌 {rule_id: token}
    purifyShortTokens: {}, // 试算返回的单字/短词确认令牌 {rule_id: token}
    purifyTest: null,
    purifyImport: null,
    purifyCands: null,
    purifyEnc: null,
    purifyHitlog: null,
    purifyHistory: null,
    vaccine: null,    // /api/vaccine/state 最新结果
    vacCardPreview: null,
    vacPackPreview: null,
    vacPackB64: '',
    vacCardContent: '',
    safetyFamilies: null,
    undoItems: null,
    undoFilter: '',
    backupList: null,
    backupCheck: null,
    backupRestore: null,
    lanBusy: false,
    inboxBusy: false,
    tasksTimer: null, // 任务中心轮询
    healthTimer: null,
    stella: null,     // /api/engine 星流引擎清单与实时状态
    stellaSelf: null, // /api/engine/selfcheck 引擎自检
    stellaInspect: null, // /api/engine/inspect 总成体检结果
    stellaText: '',   // 体检输入框草稿（刷新状态时保留）
    stellaQuery: '',  // 能力目录检索关键词
    stellaLayer: '',  // 能力目录舱筛选（空 = 全部）
    stellaState: '',  // 能力目录状态筛选（空 = 全部）
    stellaBooks: null, // /api/engine/books 可体检书单
    stellaBookId: '', // 当前选中的书籍 id
    stellaBookInspect: null, // /api/engine/inspect_book 书籍体检结果
    stellaReport: null, // 上次导出的报告元信息
    stellaBookJump: null, // 从书籍详情带进来的待体检书籍 {id,title,author,format}
    stellaAutoInspect: false, // 从书籍详情进入时自动跑一次只读体检
    stellaBookCache: {}, // 第11波 v1.3：本次会话已体检过的书 {book_id: 体检结果}
    stellaBookFilter: '', // 第11波 v1.3：书单筛选关键词（书名 / 作者 / 格式）
    stellaErr: ''       // 第11波 v1.3：上次刷新失败提示（仍显示上次实测，不空白）
  };

  const KIND_LABEL = {
    hotspot_pc: '电脑移动热点（优先）',
    hotspot_phone: '手机热点',
    wifi: 'Wi-Fi',
    lan: '局域网 / 有线',
    linklocal: '链路本地'
  };

  // ---- 第2波：维护面板文案映射 ----
  const CAT_LABEL = {
    broken: '损坏', drm: 'DRM/加密', empty: '空正文', no_cover: '缺封面',
    dup_chapters: '重复章节', unsupported: '不支持格式', convert_failed: '转换失败'
  };
  const ACT_LABEL = {
    reparse: '重新解析', reextract: '重提取正文', cover: '补封面',
    to_epub: '转 EPUB', series: '重识别系列'
  };
  const TASK_STATUS = {
    queued: '排队中', running: '运行中', done: '已完成', partial: '部分完成',
    failed: '失败', cancelled: '已取消'
  };
  const TASK_TYPE_LABEL = {
    health_scan: '书库体检', reparse: '重新解析', reextract: '重提取正文',
    cover: '补封面', to_epub: '转 EPUB', series: '重识别系列',
    overview_refresh: '重算总览', merge: '合并成书', fts_rebuild: '重建索引',
    importcfg_apply: '导入配置套用'
  };

  // ---- 第4波：多设备访问动作中文映射（未命中回退原名） ----
  const MULTI_ACT = {
    offline_import: '离线导入', upload: '上传文件', share: '共享',
    inbox_import: '投递箱导入', inbox_extract: '投递箱提取', inbox_to_epub: '投递箱转 EPUB',
    inbox_folder_scan: '投递箱目录扫描', inbox_folder_config: '投递箱目录配置',
    guest_ensure: '创建访客账号', pair_claim: '配对认领', pair_grant: '配对授权',
    assistant_apply: '助手请求'
  };
  function multiActLabel(action) {
    if (MULTI_ACT[action]) return MULTI_ACT[action];
    if (action && action.indexOf('inbox_') === 0) return '投递箱' + action.slice(6);
    if (action && action.indexOf('pair_') === 0) return '配对' + action.slice(5);
    if (action && action.indexOf('assistant_') === 0) return '助手' + action.slice(10);
    return action || '—';
  }

  // ---- 第6波：净化规则文案映射 ----
  const PURIFY_MATCH_LABEL = { literal: '字面量', word: '整词', contains: '子串', regex: '正则' };
  const PURIFY_ACTION_LABEL = { delete: '删除', replace: '替换', remove_line: '整行删除', detection_only: '仅检测' };
  const PURIFY_TARGET_LABEL = { body: '正文', title: '标题', toc: '目录', all: '全部' };
  const PURIFY_TARGETS = ['body', 'title', 'toc', 'all'];
  const PURIFY_ACTIONS = ['delete', 'replace', 'remove_line', 'detection_only'];
  const PURIFY_MATCHES = ['literal', 'word', 'contains', 'regex'];
  const PURIFY_MMODE_LABEL = { standard: '标准匹配', anti_bypass: '防绕过' };
  const PURIFY_MMODES = ['standard', 'anti_bypass'];
  const PURIFY_ENC_OPTIONS = [['auto', '自动检测'], ['utf-8', 'UTF-8'], ['gbk', 'GBK'], ['gb18030', 'GB18030'], ['big5', 'Big5'], ['utf-16', 'UTF-16']];

  // 与后端 short_risk 对齐：high=单字；warn=中文 2 字 / 英文数字 1-2 位；返回 null 表示非短词
  function pfShortRisk(pattern, mtype) {
    if (mtype === 'regex') return null;
    const p = String(pattern || '').replace(/\s+/g, '');
    if (!p) return null;
    const cjk = /[\u3400-\u9fff]/.test(p);
    if (p.length <= 1) return 'high';
    if (cjk && p.length <= 2) return 'warn';
    if (p.length <= 2 && /^[A-Za-z0-9]+$/.test(p)) return 'warn';
    return null;
  }

  function isGuest() {
    let a = {};
    try { if (typeof S !== 'undefined') a = S.auth || {}; } catch (e) {}
    const role = (a.user && a.user.role) || a.user_role;
    return !!(a.share_mode && role === 'guest');
  }

  /* ================= 样式注入 ================= */
  function injectStyle() {
    if (g$('#tb-style')) return;
    const st = document.createElement('style');
    st.id = 'tb-style';
    st.textContent = [
      '#tb-entry .v2-msg{margin-top:6px}',
      '.tb-box{max-height:220px;overflow:auto;border:1px solid var(--line);border-radius:8px;margin-top:6px}',
      '.tb-row{display:flex;gap:8px;align-items:center;padding:8px 10px;border-bottom:1px solid var(--line);flex-wrap:wrap}',
      '.tb-row:last-child{border-bottom:none}',
      '.tb-row .nm{flex:1;min-width:0}',
      '.tb-row code{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:3px 8px;font-size:12px;user-select:text;word-break:break-all}',
      '.tb-tag{font-size:10.5px;color:var(--tx3);min-width:96px;flex:none}',
      '.tb-row.tb-rec{background:var(--panel2);border-left:2px solid var(--gold)}',
      '.tb-meta{color:var(--tx3);font-size:11.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '.tb-warn{color:var(--red);font-size:12.5px;margin:8px 0;line-height:1.7}',
      '.tb-ok{color:var(--green);font-size:12.5px;margin:8px 0}',
      '.tb-tip{color:var(--tx3);font-size:12px;line-height:1.8;margin:6px 0}',
      '.tb-act-row{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0 6px}',
      '.tb-form-row{display:flex;gap:8px;align-items:center;margin:8px 0;flex-wrap:wrap}',
      '.tb-form-row label{font-size:12px;color:var(--tx3);flex:none}',
      '.tb-form-row input[type=text]{flex:1;min-width:180px;min-height:36px;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:6px 10px;color:var(--tx)}',
      '.tb-steps{margin:6px 0;padding-left:18px;color:var(--tx2);font-size:12.5px;line-height:1.9}',
      '.tb-steps li{margin:4px 0}',
      '.tb-rows .tb-rows-item{padding:6px 10px;border-bottom:1px solid var(--line);font-size:12.5px;color:var(--tx2)}',
      '.tb-rows .tb-rows-item:last-child{border-bottom:none}',
      '.tb-table{width:100%;border-collapse:collapse;font-size:12px;margin-top:6px}',
      '.tb-table th{text-align:left;color:var(--tx3);font-weight:600;padding:6px 8px;border-bottom:1px solid var(--line);white-space:nowrap}',
      '.tb-table td{padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top;word-break:break-word}',
      '.tb-table tr:last-child td{border-bottom:none}',
      '.tb-badge{display:inline-block;font-size:10.5px;border:1px solid var(--line);border-radius:5px;padding:1px 7px;color:var(--tx3)}',
      '.tb-badge.on{color:var(--gold2);border-color:var(--gold)}',
      '.tb-badge.err{color:var(--red)}',
      '.tb-badge.ok{color:var(--green)}',
      '.tb-chip{display:inline-block;font-size:10.5px;border:1px solid var(--line);border-radius:5px;padding:1px 6px;margin:1px 3px 1px 0;color:var(--tx2)}',
      '.tb-select{min-height:36px;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:6px 8px;color:var(--tx);font-size:12.5px}',
      'textarea#tb-repair-ids{width:100%;min-height:70px;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:8px;color:var(--tx);font-size:12px;resize:vertical}',
      '.tb-mono{font-family:Consolas,monospace;font-size:11px;color:var(--tx3)}',
      /* 第6波 净化面板 */
      '.tb-pf-rule{border:1px solid var(--line);border-radius:8px;margin:8px 0;padding:8px 10px}',
      '.tb-pf-rule-head{display:flex;gap:8px;align-items:center;flex-wrap:wrap}',
      '.tb-pf-rule-head .nm{flex:1;min-width:0}',
      '.tb-pf-cols{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0}',
      '.tb-pf-cols>input,.tb-pf-cols>select{flex:1;min-width:140px;min-height:34px;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:6px 10px;color:var(--tx);font-size:12.5px}',
      '.tb-pf-adv{margin-top:6px;border-top:1px dashed var(--line);padding-top:6px}',
      '.tb-pf-adv summary{cursor:pointer;font-size:12px;color:var(--tx3)}',
      '.tb-diff{margin:6px 0;padding:8px 10px;background:var(--bg);border:1px solid var(--line);border-radius:8px;font-size:12px;line-height:1.9;white-space:pre-wrap;word-break:break-word}',
      '.tb-diff .eq{color:var(--tx2)}',
      '.tb-diff .del{background:rgba(220,80,80,.14);color:var(--red);text-decoration:line-through;border-radius:4px}',
      '.tb-diff .ins{background:rgba(60,160,90,.14);color:var(--green);border-radius:4px}',
      '.tb-pf-import{width:100%;min-height:80px;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:8px;color:var(--tx);font-size:12px;resize:vertical}',
      '.tb-pf-pick{position:fixed;z-index:9999;background:var(--panel);border:1px solid var(--line);border-radius:10px;box-shadow:0 6px 22px rgba(0,0,0,.25);padding:6px;display:flex;gap:4px;flex-wrap:wrap;max-width:320px}',
      '.tb-pf-pick button{font-size:12px;min-height:30px}',
      /* 第8波 星流引擎面板 */
      '.tb-st-title{font-size:15px;font-weight:600;margin:0 0 4px}',
      '.tb-st-kv{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:6px;margin:8px 0}',
      '.tb-st-kv>div{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:8px 10px}',
      '.tb-st-kv b{display:block;font-size:17px;color:var(--gold2);font-weight:600}',
      '.tb-st-kv span{font-size:11px;color:var(--tx3)}',
      '.tb-st-layers{display:flex;flex-direction:column;gap:6px;margin-top:8px}',
      '.tb-st-layer{border:1px solid var(--line);border-radius:8px;padding:6px 10px}',
      '.tb-st-layer>summary{cursor:pointer;font-size:13px;font-weight:600;outline:none}',
      '.tb-st-badge{display:inline-block;min-width:22px;text-align:center;border:1px solid var(--gold);color:var(--gold2);border-radius:5px;font-size:11px;padding:1px 4px;margin-right:5px}',
      '.tb-st-cap{padding:6px 0;border-bottom:1px dashed var(--line);font-size:12.5px}',
      '.tb-st-cap:last-child{border-bottom:none}',
      '.tb-st-cap-h{display:flex;gap:6px;align-items:center;flex-wrap:wrap}',
      '.tb-st-cap-n{font-weight:600}',
      '.tb-st-cap-en{color:var(--tx3);font-size:11px}',
      '.tb-st-cap-d{color:var(--tx2);font-size:12px;margin-top:2px;line-height:1.7;word-break:break-word}',
      '.tb-st-cap-s{color:var(--tx3);font-size:11.5px;margin-top:1px;line-height:1.7;word-break:break-word}',
      '.tb-st-chk{display:flex;gap:8px;padding:5px 0;border-bottom:1px dashed var(--line);font-size:12px;line-height:1.6;flex-wrap:wrap}',
      '.tb-st-chk:last-child{border-bottom:none}',
      '.tb-st-ta{width:100%;min-height:96px;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:8px;color:var(--tx);font-size:12.5px;resize:vertical;box-sizing:border-box}',
      '.tb-st-prev{margin:4px 0 8px;padding:8px 10px;background:var(--bg);border:1px solid var(--line);border-radius:8px;font-size:12px;line-height:1.8;white-space:pre-wrap;word-break:break-word;color:var(--tx2);max-height:180px;overflow:auto}',
      '.tb-badge.warn{color:var(--amber,#c98a2b)}',
      /* 第9波 STELLA v1.1：目录检索 / 书籍体检 / 报告导出 */
      '.tb-st-q{width:100%;box-sizing:border-box;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:7px 10px;color:var(--tx);font-size:12.5px;margin:8px 0 4px}',
      '.tb-st-q:focus{outline:none;border-color:var(--gold)}',
      '.tb-st-chips{display:flex;flex-wrap:wrap;gap:5px;margin:4px 0}',
      '.tb-st-chips .tb-chip{cursor:pointer;background:transparent;font-family:inherit;line-height:1.7;padding:2px 8px;border-radius:999px}',
      '.tb-st-chips .tb-chip.on{color:var(--gold2);border-color:var(--gold);background:var(--panel2);font-weight:600}',
      '.tb-st-match{font-size:11.5px;color:var(--tx3);margin:2px 0 6px}',
      '.tb-st-filter{border:1px solid var(--line);border-radius:8px;padding:4px 10px 8px;margin:8px 0}',
      '.tb-st-sel{flex:1;min-width:180px;max-width:100%;min-height:36px;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:6px 8px;color:var(--tx);font-size:12.5px}',
      '.tb-st-book-meta{font-size:11.5px;color:var(--tx3);margin:2px 0 4px;line-height:1.7}',
      '.tb-st-report-msg{font-size:12px;color:var(--tx3);line-height:1.8;margin:2px 0 4px;word-break:break-all}',
      /* 第10波 STELLA v1.2：能力直达 */
      '.tb-st-jumps{display:flex;flex-wrap:wrap;gap:5px;margin-top:5px}',
      '.tb-st-jump{font:inherit;font-size:11.5px;color:var(--gold2);background:transparent;border:1px solid var(--line);border-radius:999px;padding:1px 9px;cursor:pointer;line-height:1.7}',
      '.tb-st-jump:hover,.tb-st-jump:focus{border-color:var(--gold);outline:none}',
      /* 第11波 STELLA v1.3：自由流（快捷键提示 / 下一步 / 重置确认） */
      '.tb-st-keys{font-size:11.5px;color:var(--tx3);line-height:1.8;margin:4px 0 8px;padding:6px 10px;background:var(--bg);border:1px dashed var(--line);border-radius:8px}',
      '.tb-st-keys b{color:var(--gold2);font-weight:600}',
      '.tb-st-bq{margin:4px 0 6px}',
      '.tb-st-step{flex:0 0 auto}',
      '.tb-st-next{margin-top:8px;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--bg)}',
      '.tb-st-next-t{font-size:12px;color:var(--tx2);line-height:1.8}',
      '.tb-st-next-ok{font-size:12px;color:var(--tx2);line-height:1.8}',
      '.tb-st-next-btns{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;align-items:center}',
      '.tb-st-reset-btn.armed{color:var(--red);border-color:var(--red)}'
    ].join('\n');
    document.head.appendChild(st);
  }

  /* ================= 设置中心入口注入 ================= */
  const ENTRY_HTML =
    '<h4>书阁工具</h4>' +
    '<div class="v2-msg">星流引擎总成、离线直连、投递目录、书库维护与数据安全都收在这里，默认不打扰书架。</div>' +
    '<div class="mrow" style="margin-top:8px">' +
      '<button type="button" class="btn" data-tb-open="stella">星流引擎 · STELLA</button>' +
      '<button type="button" class="btn" data-tb-open="lan">离线直连向导</button>' +
      '<button type="button" class="btn" data-tb-open="inbox">USB / 文件夹投递</button>' +
      '<button type="button" class="btn" data-tb-open="health">书库体检</button>' +
      '<button type="button" class="btn" data-tb-open="repair">批量修复</button>' +
      '<button type="button" class="btn" data-tb-open="cfg">导入配置</button>' +
      '<button type="button" class="btn" data-tb-open="tasks">整理任务中心</button>' +
      '<button type="button" class="btn" data-tb-open="notes">书摘导出</button>' +
      '<button type="button" class="btn" data-tb-open="multi">局域网多设备</button>' +
      '<button type="button" class="btn" data-tb-open="purify">净化与防乱码</button>' +
      '<button type="button" class="btn" data-tb-open="vaccine">本地疫苗</button>' +
      '<button type="button" class="btn" data-tb-open="safety">数据安全</button>' +
    '</div>';

  function ensureEntry() {
    const modal = g$('#modal');
    if (!modal || !modal.classList.contains('on')) return;
    const groups = g$('#sc-groups');
    if (!groups || !g$('#modal .sc-card')) return;
    if (g$('#tb-entry')) return;
    const el = document.createElement('div');
    el.className = 'sc-legacy';
    el.id = 'tb-entry';
    el.innerHTML = ENTRY_HTML;
    groups.appendChild(el);
  }

  let queued = false;
  function scheduleEntry() {
    if (queued) return;
    queued = true;
    setTimeout(function () { queued = false; ensureEntry(); }, 0);
  }

  let observer = null;
  function bootObserver() {
    injectStyle();
    if (observer) { ensureEntry(); return; }
    observer = new MutationObserver(scheduleEntry);
    const modal = g$('#modal');
    if (modal) observer.observe(modal, { childList: true, subtree: true });
    // #modal 尚未挂入时退化为监听 body 的子树，modal 出现后再补绑
    const body = document.body;
    if (body) observer.observe(body, { childList: true, subtree: true });
    ensureEntry();
  }

  /* ================= 通用：复制 ================= */
  async function copyText(t) {
    t = String(t || '');
    if (!t) return;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(t);
        toastP('已复制：' + t);
        return;
      }
    } catch (e) {}
    try {
      const ta = document.createElement('textarea');
      ta.value = t;
      ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
      toastP('已复制：' + t);
    } catch (e) {
      toastP('复制失败，请手动选择地址复制');
    }
  }

  function fmtTime(ts) {
    if (!ts) return '—';
    try {
      const n = Number(ts);
      if (!n) return String(ts);
      return new Date(n < 1e12 ? n * 1000 : n).toLocaleString();
    } catch (e) { return String(ts); }
  }

  function tbQs(obj) {
    const p = [];
    Object.keys(obj || {}).forEach(function (k) {
      const v = obj[k];
      if (v == null || v === '') return;
      p.push(encodeURIComponent(k) + '=' + encodeURIComponent(v));
    });
    return p.length ? '?' + p.join('&') : '';
  }

  function notesFileName(cd, fallback) {
    cd = String(cd || '');
    const star = /filename\*=UTF-8''([^;]+)/i.exec(cd);
    if (star) { try { return decodeURIComponent(star[1]); } catch (e) {} }
    const plain = /filename="([^"]+)"/i.exec(cd);
    if (plain) return plain[1];
    return fallback;
  }

  /* ================= 面板一：离线直连向导 ================= */
  function openLanModal() {
    injectStyle();
    modalCardP('<div id="tb-lan-body"><div class="v2-msg">正在读取本机 / 局域网诊断…</div></div>', 'tb-lan-card');
    loadLan();
  }

  async function loadLan() {
    const body = g$('#tb-lan-body');
    if (!body) return;
    if (TB.lanBusy) return;
    TB.lanBusy = true;
    try {
      const info = await apiP('/api/lan/info');
      TB.lan = info || {};
      renderLan(body, TB.lan);
    } catch (e) {
      TB.lan = null;
      body.innerHTML =
        '<div class="tb-warn">读取直连信息失败：' + escP(errText(e)) + '</div>' +
        '<div class="tb-act-row">' +
          '<button type="button" class="btn" data-tb-act="lan-refresh">刷新地址</button>' +
          '<button type="button" class="btn ghost" data-tb-act="close">关闭</button>' +
        '</div>';
    } finally { TB.lanBusy = false; }
  }

  function lanRowsHtml(info) {
    const cands = Array.isArray(info.lan_candidates) ? info.lan_candidates : [];
    const urls = Array.isArray(info.lan_urls) ? info.lan_urls : [];
    const rows = [];
    // 本机回环地址
    if (info.local_url) {
      rows.push(
        '<div class="tb-row"><span class="tb-tag">本机</span><code>' + escP(info.local_url) + '</code>' +
        '<button type="button" class="btn ghost" data-tb-copy="' + escP(info.local_url) + '">复制</button></div>'
      );
    }
    if (!cands.length) {
      // 后端只给了 lan_urls 时兜底渲染
      urls.forEach(function (u) {
        rows.push(
          '<div class="tb-row"><span class="tb-tag">局域网</span><code>' + escP(u) + '</code>' +
          '<button type="button" class="btn ghost" data-tb-copy="' + escP(u) + '">复制</button></div>'
        );
      });
    } else {
      cands.forEach(function (c, i) {
        if (!c || !c.url) return;
        const label = KIND_LABEL[c.kind] || c.label || '局域网';
        const rec = i === 0 ? ' tb-rec' : '';
        const iface = c.iface ? '<div class="tb-meta">网卡：' + escP(c.iface) + '</div>' : '';
        rows.push(
          '<div class="tb-row' + rec + '"><span class="tb-tag">' + escP(label) + '</span>' +
          '<div class="nm"><code>' + escP(c.url) + '</code>' + iface + '</div>' +
          '<button type="button" class="btn ghost" data-tb-copy="' + escP(c.url) + '">复制</button></div>'
        );
      });
    }
    return rows.join('');
  }

  function pairGuideHtml(info) {
    const shareMode = !!info.share_mode;
    const urls = Array.isArray(info.lan_urls) ? info.lan_urls : [];
    if (info.pair_ready) {
      return '<div class="tb-ok">已可生成扫码二维码：手机与电脑连同一私网后扫码即可接入；扫码弹窗里可切换「访客（只读）」身份。</div>' +
        '<div class="tb-act-row"><button type="button" class="btn gold" data-tb-act="pair">生成扫码二维码</button></div>';
    }
    let reason;
    if (!shareMode) reason = '当前未开启局域网共享：先在「网络」设置分组开启共享，重启星流书阁后再扫码接入。';
    else if (urls.length) reason = '局域网共享刚开启，但当前只监听本机回环地址：请重启星流书阁后再生成二维码。';
    else reason = '未检测到局域网 IP：请确认电脑已连接 Wi-Fi / 路由器，或先开启电脑移动热点。';
    return '<div class="tb-warn" style="color:var(--gold2)">暂时无法生成二维码：' + escP(reason) + '</div>';
  }

  function renderLan(body, info) {
    const shareMode = !!info.share_mode;
    const bind = String(info.bind || '');
    const bindLocal = ['127.0.0.1', '::1', 'localhost'].indexOf(bind) >= 0;
    const statusParts = [];
    statusParts.push(shareMode ? '局域网共享已开启' : '本机单机（仅本机可访问，其他设备连不上）');
    if (shareMode && bindLocal) statusParts.push('监听地址仍为本机回环，需要重启星流书阁后对外生效');

    const rows = lanRowsHtml(info);

    let html =
      '<h3>离线直连向导</h3>' +
      '<div class="v2-msg">' + escP(statusParts.join('；')) + '</div>';

    if (info.policy) html += '<div class="tb-tip">网络策略：' + escP(info.policy) + '</div>';
    if (info.notice) html += '<div class="tb-tip">提示：' + escP(info.notice) + '</div>';

    html += '<h4>可访问地址</h4>' +
      '<div class="tb-box">' + (rows || '<div class="tb-row"><span class="tb-meta">未检测到局域网 IP：请确认电脑开着移动热点，或连着同一 Wi-Fi / 手机热点。</span></div>') + '</div>' +
      pairGuideHtml(info);

    html +=
      '<div class="tb-act-row">' +
        '<button type="button" class="btn" data-tb-act="lan-refresh">刷新地址</button>' +
        '<button type="button" class="btn ghost" data-tb-act="close">关闭</button>' +
      '</div>' +
      '<h4>三种连接方式（任选其一）</h4>' +
      '<ol class="tb-steps">' +
        '<li>电脑开 Windows 移动热点 → 手机连上这个热点 → 点「刷新地址」→ 扫码或复制地址到手机浏览器。</li>' +
        '<li>手机开热点 → 电脑连上手机热点 → 回这里点「刷新地址」→ 扫码接入。</li>' +
        '<li>手机和电脑连接同一个 Wi-Fi 路由器 → 直接用上面的局域网地址访问。</li>' +
      '</ol>';

    if (info.hotspot_hint) html += '<div class="tb-tip">' + escP(info.hotspot_hint) + '</div>';

    html +=
      '<h4>打不开时的常见原因</h4>' +
      '<ul class="tb-steps" style="list-style:disc">' +
        '<li>手机打不开页面：在 Windows 防火墙里允许「星流书阁」访问专用网络，或把当前网络设为专用网络后放行入站。</li>' +
        '<li>热点下手机提示「无 Internet」时，选择「保持连接」即可——热点本身只是私网通道，不代表需要上网。</li>' +
      '</ul>';

    body.innerHTML = html;
  }

  function pairAction() {
    const info = TB.lan || {};
    if (!info.pair_ready) {
      toastP('当前还不能生成二维码：请先开启共享并重启，或连上局域网。');
      return;
    }
    try {
      if (typeof openPairModal === 'function') { openPairModal(); return; }
    } catch (e) {}
    toastP('扫码弹窗暂不可用，请刷新页面后再试');
  }

  /* ================= 面板二：USB / 文件夹投递 ================= */
  function openInboxModal() {
    injectStyle();
    modalCardP('<div id="tb-inbox-body"><div class="v2-msg">正在读取投递目录状态…</div></div>', 'tb-inbox-card');
    loadInbox();
  }

  async function loadInbox() {
    const body = g$('#tb-inbox-body');
    if (!body) return;
    if (TB.inboxBusy) return;
    TB.inboxBusy = true;
    try {
      const st = await apiP('/api/inbox/folder/state');
      TB.inbox = st || {};
      renderInbox(body, TB.inbox, null);
    } catch (e) {
      TB.inbox = null;
      renderInbox(body, null, errText(e));
    } finally { TB.inboxBusy = false; }
  }

  function inboxStateRows(st) {
    const result = st.last_result || {};
    const added = result.added != null ? result.added : 0;
    const rejected = result.rejected != null ? result.rejected : 0;
    const recent = Array.isArray(st.recent_added) ? st.recent_added : [];

    let rows = '';
    rows += '<div class="tb-row"><span class="tb-tag">监听状态</span><div class="nm">' +
      (st.running ? '监听中（后台自动接手新文件）' : (st.enabled ? '已开启，等待后台启动…' : '未开启（可手动扫描一次）')) +
      '</div></div>';
    rows += '<div class="tb-row"><span class="tb-tag">投递目录</span><div class="nm"><code>' + escP(st.resolved_dir || st.dir || '（默认收件目录）') + '</code></div>' +
      '<button type="button" class="btn ghost" data-tb-copy="' + escP(st.resolved_dir || st.dir || '') + '">复制路径</button></div>';
    rows += '<div class="tb-row"><span class="tb-tag">目录状态</span><div class="nm">' +
      (st.exists ? '目录已存在' : '目录不存在（保存目录 / 开启监听时会自动创建）') + '</div></div>';
    rows += '<div class="tb-row"><span class="tb-tag">最近扫描</span><div class="nm">新增 ' + added + ' · 被拒 ' + rejected +
      (st.last_scan ? ' · ' + fmtTime(st.last_scan) : '') + '</div></div>';

    if (recent.length) {
      rows += '<div class="tb-rows" style="margin-top:6px">' + recent.slice(0, 10).map(function (x) {
        if (!x) return '';
        return '<div class="tb-rows-item">📄 ' + escP(x.name || x.origin_name || '未命名') +
          (x.at ? ' <span class="tb-meta">' + fmtTime(x.at) + '</span>' : '') + '</div>';
      }).join('') + '</div>';
    } else {
      rows += '<div class="tb-tip">最近还没有文件进入待处理队列。</div>';
    }
    return rows;
  }

  function renderInbox(body, st, err) {
    const enabled = !!(st && st.enabled);
    const dirVal = st ? (st.resolved_dir || st.dir || '') : '';

    let html =
      '<h3>USB / 文件夹投递</h3>' +
      '<div class="v2-msg">手机用数据线连电脑 → 选「传输文件」→ 把 EPUB / TXT / 漫画 / 压缩包复制到下面这个文件夹，就会自动出现在侧栏「投递箱」的待处理队列里；全程不联网、不覆盖原书。</div>';

    if (err) {
      html += '<div class="tb-warn">读取投递目录状态失败：' + escP(err) + '</div>' +
        '<div class="tb-tip">若后端投递目录功能尚未就绪，可先手动把文件放进投递箱队列；下列目录与扫描控件在接口可用后生效。</div>';
    } else {
      html += '<div class="tb-box">' + inboxStateRows(st) + '</div>';
    }

    html +=
      '<div class="tb-form-row"><label>目录</label>' +
        '<input type="text" id="tb-inbox-dir" placeholder="本机文件夹路径（可留空使用默认收件目录）" value="' + escP(dirVal) + '">' +
      '</div>' +
      '<div class="tb-act-row">' +
        '<button type="button" class="btn" data-tb-act="inbox-toggle">' + (enabled ? '关闭文件夹监听' : '开启文件夹监听') + '</button>' +
        '<button type="button" class="btn ghost" data-tb-act="inbox-save">保存目录</button>' +
        '<button type="button" class="btn ghost" data-tb-act="inbox-browse">浏览…</button>' +
        '<button type="button" class="btn ghost" data-tb-act="inbox-scan">立即扫描一次</button>' +
      '</div>' +
      '<div class="tb-tip">关闭监听不会删除已进入队列的文件；未开启监听时也可以点「立即扫描一次」手动接手目录里的文件。</div>';

    body.innerHTML = html;
  }

  async function inboxToggle() {
    const st = TB.inbox || {};
    try {
      const r = await postP('/api/inbox/folder/config', { enabled: !st.enabled });
      if (r && r.error) { toastP(r.error); return; }
      TB.inbox = (r && (r.state || r)) || st;
      loadInbox();
    } catch (e) { toastP(errText(e)); }
  }

  async function inboxSaveDir() {
    const inp = g$('#tb-inbox-dir');
    const dir = inp ? inp.value.trim() : '';
    try {
      const r = await postP('/api/inbox/folder/config', { dir: dir });
      if (r && r.error) { toastP(r.error); return; }
      TB.inbox = (r && (r.state || r)) || {};
      await loadInbox();
      toastP('目录已保存');
    } catch (e) { toastP(errText(e)); }
  }

  async function inboxBrowse() {
    try {
      const r = await postP('/api/pick_folder', {});
      if (r && r.path) {
        const inp = g$('#tb-inbox-dir');
        if (inp) inp.value = r.path;
        toastP('已选中文件夹，记得点「保存目录」');
      } else if (r && r.error) {
        toastP(r.error);
      } else {
        toastP('当前环境无法弹出选择框，请手动填写路径');
      }
    } catch (e) {
      toastP('打开文件夹选择框失败：' + errText(e) + '，可手动填写路径');
    }
  }

  async function inboxScan() {
    try {
      const r = await postP('/api/inbox/folder/scan', {});
      if (r && r.error) { toastP(r.error); return; }
      const res = r && r.result;
      if (res && (res.added || res.rejected)) {
        toastP('扫描完成：新增 ' + (res.added || 0) + ' · 被拒 ' + (res.rejected || 0));
      }
      TB.inbox = (r && r.state) || TB.inbox;
      loadInbox();
    } catch (e) { toastP(errText(e)); }
  }

  /* ================= 第2波：书库体检 ================= */
  function healthIssueHtml(it) {
    const cats = Array.isArray(it.categories) ? it.categories : [];
    const chips = cats.map(function (c) {
      return '<span class="tb-chip">' + escP(CAT_LABEL[c] || c) + '</span>';
    }).join('');
    const detail = it.detail && typeof it.detail === 'object' ? it.detail : {};
    const detailTxt = cats.map(function (c) { return detail[c]; }).filter(Boolean).join('；');
    const fixable = Array.isArray(it.fixable) ? it.fixable : [];
    const ops = fixable.map(function (a) {
      return '<button type="button" class="btn ghost" data-tb-act="repair-one" data-action="' + escP(a) + '" data-bid="' + escP(it.bid) + '"' + (isGuest() ? ' disabled' : '') + '>' + escP(ACT_LABEL[a] || a) + '</button>';
    }).join('');
    return '<div class="tb-row">' +
      '<div class="nm">' +
        '<div class="tb-title" style="font-size:12.5px;color:var(--tx)">' + escP(it.title || '未命名') + '</div>' +
        '<div class="tb-meta">' + escP([it.author, (it.ext || '').toUpperCase(), it.relpath].filter(Boolean).join(' · ')) + '</div>' +
        '<div style="margin:3px 0">' + chips + '</div>' +
        (detailTxt ? '<div class="tb-tip" style="margin:2px 0 0">' + escP(detailTxt) + '</div>' : '') +
      '</div>' +
      '<div class="tb-act-row" style="margin:0;flex:none">' + ops + '</div>' +
    '</div>';
  }

  function renderHealth(body, rep) {
    const guest = isGuest();
    const issues = Array.isArray(rep.issues) ? rep.issues : [];
    const sum = rep.summary || {};
    let html = '<h3>书库体检</h3>';

    if (!rep.ready) {
      html += '<div class="v2-msg">还没有体检报告。点「重新体检」在后台扫描一次，完成后这里列出损坏、空正文、缺封面、章节重复等问题，可逐条选择修复动作。</div>' +
        '<div class="tb-act-row"><button type="button" class="btn" data-tb-act="health-scan"' + (guest ? ' disabled' : '') + '>重新体检</button>' +
        '<button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>';
      body.innerHTML = html;
      return;
    }

    const sumKeys = ['broken', 'drm', 'empty', 'no_cover', 'dup_chapters', 'unsupported', 'convert_failed'];
    html += '<div class="tb-row"><span class="tb-tag">总书目</span><div class="nm">' + escP(sum.total || issues.length) + ' 本</div></div>';
    html += '<div class="tb-box">' + sumKeys.map(function (k) {
      const n = sum[k] || 0;
      return '<div class="tb-row"><span class="tb-tag">' + escP(CAT_LABEL[k]) + '</span><div class="nm">' + n + ' 本</div></div>';
    }).join('') + '</div>';

    html += '<div class="tb-act-row">' +
      '<button type="button" class="btn" data-tb-act="health-scan"' + (guest ? ' disabled' : '') + '>重新体检</button>' +
      '<button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>';

    if (!issues.length) {
      html += '<div class="tb-ok">没有发现问题书，书库状态良好。</div>';
    } else {
      html += '<h4>问题清单（' + issues.length + '）</h4><div class="tb-box">' + issues.map(healthIssueHtml).join('') + '</div>';
    }
    body.innerHTML = html;
  }

  async function loadHealth() {
    const body = g$('#tb-health-body');
    if (!body) return;
    try {
      const r = await apiP('/api/maint/health');
      TB.health = r || {};
      renderHealth(body, TB.health);
    } catch (e) {
      body.innerHTML = '<div class="tb-warn">读取体检报告失败：' + escP(errText(e)) + '</div>' +
        '<div class="tb-act-row"><button type="button" class="btn" data-tb-act="health-scan">重新体检</button>' +
        '<button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>';
    }
  }

  async function pollTaskUntilDone(tid, onDone) {
    const deadline = Date.now() + 90000;
    while (Date.now() < deadline) {
      await new Promise(function (r) { setTimeout(r, 1000); });
      try {
        const r = await apiP('/api/maint/tasks/detail?id=' + encodeURIComponent(tid));
        const t = r && r.task;
        if (!t) continue;
        if (['done', 'partial', 'failed', 'cancelled'].indexOf(t.status) >= 0) {
          if (onDone) onDone(t);
          return;
        }
      } catch (e) { /* 轮询中允许瞬时失败 */ }
    }
  }

  async function healthScan() {
    try {
      const r = await postP('/api/maint/health/scan', {});
      if (r && r.error) { toastP(r.error); return; }
      toastP('体检任务已创建，正在后台扫描…');
      const tid = r && r.task_id;
      if (tid) await pollTaskUntilDone(tid);
      await loadHealth();
    } catch (e) { toastP(errText(e)); }
  }

  async function repairOne(action, bid) {
    if (!bid) return;
    try {
      const r = await postP('/api/maint/repair', { action: action, ids: [bid] });
      if (r && r.error) { toastP(r.error); return; }
      toastP('已创建「' + (ACT_LABEL[action] || action) + '」任务，可到任务中心查看进度');
    } catch (e) { toastP(errText(e)); }
  }

  /* ================= 第2波：批量修复 ================= */
  function openRepairModal() {
    injectStyle();
    const guest = isGuest();
    const actions = ['reparse', 'reextract', 'cover', 'to_epub', 'series'].map(function (a) {
      return '<option value="' + a + '">' + escP(ACT_LABEL[a]) + '</option>';
    }).join('');
    const html =
      '<h3>批量修复</h3>' +
      '<div class="v2-msg">选择修复动作与范围，任务在后台串行执行，可到「整理任务中心」查看进度；只改可重建的缓存与元数据，不覆盖原书。</div>' +
      '<div class="tb-form-row"><label>修复动作</label>' +
        '<select id="tb-repair-action" class="tb-select">' + actions + '</select></div>' +
      '<div class="tb-form-row"><label>范围</label>' +
        '<select id="tb-repair-scope" class="tb-select">' +
          '<option value="all">全部书</option>' +
          '<option value="issues">体检问题书</option>' +
          '<option value="ids">指定 bid 列表</option>' +
        '</select>' +
        '<select id="tb-repair-cat" class="tb-select" title="问题分类（仅「体检问题书」生效）">' +
          '<option value="">全部分类</option>' +
          Object.keys(CAT_LABEL).map(function (c) { return '<option value="' + c + '">' + escP(CAT_LABEL[c]) + '</option>'; }).join('') +
        '</select></div>' +
      '<div id="tb-repair-ids-wrap" hidden><textarea id="tb-repair-ids" placeholder="bid 列表，逗号 / 空格 / 换行分隔"></textarea></div>' +
      '<div class="tb-act-row">' +
        '<button type="button" class="btn" data-tb-act="repair-start"' + (guest ? ' disabled' : '') + '>开始修复</button>' +
        '<button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>' +
      '<div class="tb-tip" id="tb-repair-msg"></div>';
    modalCardP(html, 'tb-repair-card');
    // 静默拉一次体检报告，供「体检问题书」范围取 ids
    apiP('/api/maint/health').then(function (r) { TB.health = r || {}; }).catch(function () {});
  }

  async function startRepair() {
    const action = g$('#tb-repair-action');
    const scope = g$('#tb-repair-scope');
    const cat = g$('#tb-repair-cat');
    const idsEl = g$('#tb-repair-ids');
    const act = action ? action.value : '';
    const sc = scope ? scope.value : 'all';
    let payload = { action: act };
    if (sc === 'ids') {
      const ids = String(idsEl && idsEl.value || '').split(/[\s,，;；]+/).filter(Boolean);
      if (!ids.length) { toastP('请先填写 bid 列表'); return; }
      payload.ids = ids;
    } else if (sc === 'issues') {
      const issues = (TB.health && TB.health.issues) || [];
      const c = cat ? cat.value : '';
      const bids = issues.filter(function (it) {
        return !c || (it.categories || []).indexOf(c) >= 0;
      }).map(function (it) { return it.bid; }).filter(Boolean);
      if (!bids.length) { toastP('当前体检没有符合条件的问题书'); return; }
      payload.ids = bids;
    } else {
      payload.all = true;
    }
    try {
      const r = await postP('/api/maint/repair', payload);
      if (r && r.error) { toastP(r.error); return; }
      toastP('修复任务已创建，可到「整理任务中心」查看进度');
    } catch (e) { toastP(errText(e)); }
  }

  /* ================= 第2波：导入配置 ================= */
  function ruleNameById(id) {
    const r = (TB.cfgRules || []).find(function (x) { return x.id === id; });
    return r ? (r.name || id) : (id || '—');
  }

  function cfgRuleRowsHtml() {
    return (TB.cfgRules || []).map(function (r, i) {
      const builtin = !!r.builtin;
      const en = '<input type="checkbox" data-tb-cfg-en="' + i + '"' + (r.enabled ? ' checked' : '') + '> 启用';
      const meta = builtin
        ? '<div class="nm"><div class="tb-title" style="font-size:12.5px">' + escP(r.name || ('规则 ' + (i + 1))) + ' <span class="tb-chip">内置</span></div>' +
          '<div class="tb-mono" style="margin-top:2px">' + escP(r.pattern || '') + '</div></div>'
        : '<div class="nm"><div class="tb-form-row" style="margin:0">' +
            '<input type="text" data-tb-cfg-name-i="' + i + '" value="' + escP(r.name || '') + '" placeholder="规则名" style="flex:1;min-width:120px">' +
          '</div>' +
          '<div class="tb-form-row" style="margin:2px 0 0"><input type="text" data-tb-cfg-pat-i="' + i + '" value="' + escP(r.pattern || '') + '" placeholder="正则，含 (?P&lt;title&gt;...)" style="flex:1"></div></div>';
      return '<div class="tb-row">' + en + meta +
        (builtin ? '' : '<button type="button" class="btn ghost" data-tb-act="cfg-del" data-i="' + i + '">删除</button>') +
      '</div>';
    }).join('');
  }

  function renderCfg() {
    const body = g$('#tb-cfg-body');
    if (!body) return;
    const guest = isGuest();
    const html =
      '<h3>导入配置</h3>' +
      '<div class="v2-msg">按文件名规则批量识别书名 / 作者 / 系列 / 卷号；先「预览」确认解析结果，再「套用」写入库（可撤销，记录前值快照）。</div>' +
      '<h4>识别规则</h4>' +
      '<div class="tb-box" id="tb-cfg-rules">' + (cfgRuleRowsHtml() || '<div class="tb-tip">暂无规则</div>') + '</div>' +
      '<div class="tb-form-row"><label>新规则名</label><input type="text" id="tb-cfg-name" placeholder="如：作者-书名" style="flex:1"></div>' +
      '<div class="tb-form-row"><label>正则</label><input type="text" id="tb-cfg-pattern" placeholder="必须含 (?P&lt;title&gt;...) 命名组" style="flex:1"></div>' +
      '<div class="tb-act-row">' +
        '<button type="button" class="btn" data-tb-act="cfg-add"' + (guest ? ' disabled' : '') + '>新增规则</button>' +
        '<button type="button" class="btn" data-tb-act="cfg-save"' + (guest ? ' disabled' : '') + '>保存规则</button>' +
        '<button type="button" class="btn ghost" data-tb-act="cfg-preview">预览</button>' +
        '<button type="button" class="btn gold" data-tb-act="cfg-apply"' + (guest ? ' disabled' : '') + '>套用</button>' +
        '<button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>' +
      '<div class="tb-tip" id="tb-cfg-msg"></div>' +
      '<div id="tb-cfg-preview"></div>';
    body.innerHTML = html;
  }

  async function loadCfg() {
    try {
      const r = await apiP('/api/maint/importcfg');
      TB.cfgRules = (r && r.rules) || [];
      renderCfg();
    } catch (e) {
      const body = g$('#tb-cfg-body');
      if (body) body.innerHTML = '<div class="tb-warn">读取导入配置失败：' + escP(errText(e)) + '</div>' +
        '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>';
    }
  }

  function cfgCollectRules() {
    // 从界面勾选框与输入收集规则数组（内置只带 id+enabled）
    const rules = (TB.cfgRules || []).map(function (r, i) {
      const en = g$('[data-tb-cfg-en="' + i + '"]');
      const enabled = en ? en.checked : !!r.enabled;
      if (r.builtin) return { id: r.id, enabled: enabled };
      const nameEl = g$('[data-tb-cfg-name-i="' + i + '"]');
      const patEl = g$('[data-tb-cfg-pat-i="' + i + '"]');
      const name = nameEl ? nameEl.value.trim() : (r.name || '');
      const pattern = patEl ? patEl.value.trim() : (r.pattern || '');
      TB.cfgRules[i].name = name;
      TB.cfgRules[i].pattern = pattern;
      return { id: r.id, name: name, pattern: pattern, enabled: enabled };
    });
    return rules;
  }

  async function cfgSaveRules() {
    try {
      const r = await postP('/api/maint/importcfg/rules', { rules: cfgCollectRules() });
      if (r && r.error) { toastP(r.error); return; }
      TB.cfgRules = (r && r.rules) || TB.cfgRules;
      renderCfg();
      toastP('规则已保存');
    } catch (e) { toastP(errText(e)); }
  }

  function cfgAddRule() {
    const nameEl = g$('#tb-cfg-name');
    const patEl = g$('#tb-cfg-pattern');
    const name = nameEl ? nameEl.value.trim() : '';
    const pattern = patEl ? patEl.value.trim() : '';
    if (!pattern) { toastP('请填写正则表达式'); return; }
    TB.cfgRules = (TB.cfgRules || []).concat([{ id: '', name: name || '自定义规则', pattern: pattern, enabled: true }]);
    renderCfg();
  }

  function cfgDelRule(i) {
    TB.cfgRules = (TB.cfgRules || []).filter(function (_, idx) { return idx !== i; });
    renderCfg();
  }

  async function cfgPreview() {
    const box = g$('#tb-cfg-preview');
    if (box) box.innerHTML = '<div class="v2-msg">正在预览…</div>';
    try {
      const r = await postP('/api/maint/importcfg/preview', { all: true });
      TB.cfgPreview = (r && r.items) || [];
      if (!box) return;
      if (!TB.cfgPreview.length) { box.innerHTML = '<div class="tb-tip">书库暂无书籍。</div>'; return; }
      const rows = TB.cfgPreview.map(function (x) {
        const p = x.parsed || {};
        const before = x.before || {};
        const changed = !!x.changed;
        return '<tr>' +
          '<td>' + escP(x.filename || '') + '<div class="tb-mono">bid: ' + escP(x.bid) + '</div></td>' +
          '<td>' + escP(ruleNameById(x.matched_rule)) + '</td>' +
          '<td>' + escP(p.title || before.title || '') + '</td>' +
          '<td>' + escP(p.author || before.author || '') + '</td>' +
          '<td>' + escP(p.series || before.series || '') + '</td>' +
          '<td>' + escP(p.series_index || before.series_index || '') + '</td>' +
          '<td><span class="tb-badge ' + (changed ? 'on' : '') + '">' + (changed ? '会变更' : '无变化') + '</span></td>' +
        '</tr>';
      }).join('');
      box.innerHTML = '<table class="tb-table"><thead><tr>' +
        '<th>文件名</th><th>命中规则</th><th>书名</th><th>作者</th><th>系列</th><th>卷号</th><th>状态</th>' +
        '</tr></thead><tbody>' + rows + '</tbody></table>';
    } catch (e) {
      if (box) box.innerHTML = '<div class="tb-warn">预览失败：' + escP(errText(e)) + '</div>';
    }
  }

  async function cfgApply() {
    if (!confirm('套用后将按预览结果更新书名 / 作者 / 系列 / 卷号（空作者、系列不覆盖）；前值已记录，可撤销。确定继续吗？')) return;
    try {
      const r = await postP('/api/maint/importcfg/apply', { all: true });
      if (r && r.error) { toastP(r.error); return; }
      toastP('套用完成：变更 ' + (r.changed || 0) + ' 本' + (r.skipped ? ' · 跳过 ' + r.skipped : '') +
        (r.undo_id ? ' · 撤销批次 ' + r.undo_id : ''));
      await cfgPreview();
    } catch (e) { toastP(errText(e)); }
  }

  /* ================= 第2波：任务中心 ================= */
  function stopTasksTimer() {
    if (TB.tasksTimer) { clearInterval(TB.tasksTimer); TB.tasksTimer = null; }
  }

  function taskBadge(status) {
    const cls = status === 'done' ? 'ok' : (status === 'failed' || status === 'cancelled' ? 'err' : 'on');
    return '<span class="tb-badge ' + cls + '">' + escP(TASK_STATUS[status] || status) + '</span>';
  }

  function renderTasksList() {
    const body = g$('#tb-tasks-body');
    if (!body) return;
    const tasks = TB.tasks || [];
    const quick =
      '<div class="tb-act-row">' +
        '<button type="button" class="btn ghost" data-tb-act="task-new" data-type="overview_refresh"' + (isGuest() ? ' disabled' : '') + '>重算总览</button>' +
        '<button type="button" class="btn ghost" data-tb-act="task-new" data-type="fts_rebuild"' + (isGuest() ? ' disabled' : '') + '>重建索引</button>' +
        '<button type="button" class="btn ghost" data-tb-act="task-new" data-type="health_scan"' + (isGuest() ? ' disabled' : '') + '>健康体检</button>' +
        '<button type="button" class="btn ghost" data-tb-act="task-clear">清理已完成</button>' +
      '</div>' +
      '<div class="tb-tip">索引重建不可中途取消；任务由后台串行执行，关闭本窗口不影响任务运行。</div>';

    if (!tasks.length) {
      body.innerHTML = '<h3>整理任务中心</h3>' + quick + '<div class="tb-tip">还没有任务。</div>';
      return;
    }
    const rows = tasks.map(function (t) {
      const prog = (t.total ? (t.done + '/' + t.total) : (t.done ? String(t.done) : '—'));
      return '<div class="tb-row" data-tb-act="task-open" data-id="' + escP(t.id) + '" style="cursor:pointer">' +
        '<div class="nm">' +
          '<div class="tb-title" style="font-size:12.5px;color:var(--tx)">' + escP(t.title || TASK_TYPE_LABEL[t.type] || t.type) + '</div>' +
          '<div class="tb-meta">' + escP(TASK_TYPE_LABEL[t.type] || t.type) + ' · 进度 ' + prog +
          (t.failed ? ' · 失败 ' + t.failed : '') + ' · ' + fmtTime(t.created) + '</div>' +
        '</div>' + taskBadge(t.status) + '</div>';
    }).join('');
    body.innerHTML = '<h3>整理任务中心</h3>' + quick + '<div class="tb-box">' + rows + '</div>';
  }

  async function loadTasks() {
    const m = g$('#modal');
    if (!m || !m.classList.contains('on') || !g$('#tb-tasks-body')) { stopTasksTimer(); return; }
    try {
      const r = await apiP('/api/maint/tasks');
      TB.tasks = (r && r.tasks) || [];
      renderTasksList();
      if (TB.taskDetail) await loadTaskDetail(TB.taskDetail.id, true);
    } catch (e) {
      const body = g$('#tb-tasks-body');
      if (body && !body.innerHTML) body.innerHTML = '<div class="tb-warn">读取任务列表失败：' + escP(errText(e)) + '</div>';
    }
  }

  async function loadTaskDetail(tid, keepView) {
    try {
      const r = await apiP('/api/maint/tasks/detail?id=' + encodeURIComponent(tid));
      TB.taskDetail = (r && r.task) || null;
      renderTaskDetail(keepView);
    } catch (e) { toastP(errText(e)); }
  }

  function renderTaskDetail(keepView) {
    const body = g$('#tb-tasks-body');
    const t = TB.taskDetail;
    if (!body || !t) return;
    const guest = isGuest();
    const active = ['queued', 'running'].indexOf(t.status) >= 0;
    const items = t.items || [];
    const failedItems = items.filter(function (x) { return x.status === 'failed'; });
    const itemRows = items.map(function (it) {
      const badge = '<span class="tb-badge ' + (it.status === 'done' ? 'ok' : 'err') + '">' + escP(it.status) + '</span>';
      return '<div class="tb-row"><div class="nm"><div class="tb-mono">bid: ' + escP(it.bid) + '</div>' +
        (it.error ? '<div class="tb-tip" style="margin:2px 0 0">' + escP(it.error) + '</div>' : '') +
        (it.out ? '<div class="tb-meta" style="margin-top:2px">' + escP(it.out) + '</div>' : '') + '</div>' + badge + '</div>';
    }).join('');
    const resultErr = (t.result && t.result.error) || '';

    body.innerHTML =
      '<h3>任务详情</h3>' +
      '<div class="tb-row"><span class="tb-tag">标题</span><div class="nm">' + escP(t.title || '') + '</div></div>' +
      '<div class="tb-row"><span class="tb-tag">类型</span><div class="nm">' + escP(TASK_TYPE_LABEL[t.type] || t.type) + '</div>' + taskBadge(t.status) + '</div>' +
      '<div class="tb-row"><span class="tb-tag">进度</span><div class="nm">完成 ' + t.done + ' / 共 ' + t.total + (t.failed ? ' · 失败 ' + t.failed : '') + '</div></div>' +
      (resultErr ? '<div class="tb-warn">' + escP(resultErr) + '</div>' : '') +
      '<div class="tb-act-row">' +
        '<button type="button" class="btn ghost" data-tb-act="task-back">返回列表</button>' +
        (active ? '<button type="button" class="btn ghost" data-tb-act="task-cancel" data-id="' + escP(t.id) + '"' + (guest ? ' disabled' : '') + '>取消任务</button>' : '') +
        (failedItems.length ? '<button type="button" class="btn ghost" data-tb-act="task-retry" data-id="' + escP(t.id) + '"' + (guest ? ' disabled' : '') + '>重试失败项（' + failedItems.length + '）</button>' : '') +
      '</div>' +
      '<h4>条目（' + items.length + '）</h4><div class="tb-box">' + (itemRows || '<div class="tb-tip">暂无条目</div>') + '</div>';
  }

  async function taskNew(ttype) {
    try {
      const r = await postP('/api/maint/tasks/create', { type: ttype, params: {} });
      if (r && r.error) { toastP(r.error); return; }
      toastP('已创建任务：' + (TASK_TYPE_LABEL[ttype] || ttype));
      await loadTasks();
    } catch (e) { toastP(errText(e)); }
  }

  async function taskCancel(tid) {
    try {
      const r = await postP('/api/maint/tasks/cancel', { id: tid });
      if (r && r.error) { toastP(r.error); return; }
      toastP('已请求取消任务');
      await loadTasks();
    } catch (e) { toastP(errText(e)); }
  }

  async function taskRetry(tid) {
    try {
      const r = await postP('/api/maint/tasks/retry', { id: tid });
      if (r && r.error) { toastP(r.error); return; }
      toastP('已创建重试任务' + (r.retried ? '（' + r.retried + ' 项）' : ''));
      TB.taskDetail = null;
      await loadTasks();
    } catch (e) { toastP(errText(e)); }
  }

  async function taskClear() {
    try {
      const r = await postP('/api/maint/tasks/clear', {});
      if (r && r.error) { toastP(r.error); return; }
      toastP('已清理已完成任务记录' + (r.removed ? '（' + r.removed + ' 条）' : ''));
      TB.taskDetail = null;
      await loadTasks();
    } catch (e) { toastP(errText(e)); }
  }

  function openTasksModal() {
    injectStyle();
    modalCardP('<div id="tb-tasks-body"><div class="v2-msg">正在读取任务…</div></div>', 'tb-tasks-card');
    TB.taskDetail = null;
    loadTasks();
    stopTasksTimer();
    TB.tasksTimer = setInterval(loadTasks, 2000);
  }


  /* ================= 第4波：书摘导出 ================= */
  function notesBookOptions() {
    let books = [];
    try {
      const Sx = (typeof S !== 'undefined') ? S : null;
      books = (Sx && Sx.books) || [];
    } catch (e) {}
    return books.filter(function (b) { return b && b.kind === 'book'; }).map(function (b) {
      const label = escP((b.title || b.name || '未命名') + (b.author ? ' · ' + b.author : ''));
      return '<option value="' + escP(b.id) + '">' + label + '</option>';
    }).join('');
  }

  function notesQuery() {
    const fmtEl = g$('#tb-notes-fmt');
    const q = { format: fmtEl ? fmtEl.value : 'md' };
    const scopeEl = g$('#tb-notes-scope');
    const sc = scopeEl ? scopeEl.value : 'all';
    if (sc === 'book') {
      const b = g$('#tb-notes-book');
      if (b && b.value) q.book_id = b.value;
    } else if (sc === 'series') {
      const s = g$('#tb-notes-series');
      if (s && s.value.trim()) q.series = s.value.trim();
    } else if (sc === 'tag') {
      const t = g$('#tb-notes-tag');
      if (t && t.value.trim()) q.tag = t.value.trim();
    }
    return q;
  }

  function renderNotesPreview() {
    const box = g$('#tb-notes-preview');
    if (!box) return;
    const rep = TB.notes || {};
    const items = Array.isArray(rep.items) ? rep.items : [];
    const books = Array.isArray(rep.books) ? rep.books : [];
    if (!items.length && !books.length) {
      box.innerHTML = '<div class="tb-tip">暂无批注。在阅读器里选中文字，就能高亮、下划线和写想法。</div>';
      return;
    }
    const bookChips = books.map(function (b) {
      return '<span class="tb-chip">' + escP(b.title || '未命名') + ' · ' + (b.count || 0) + ' 条</span>';
    }).join('');
    const rows = items.map(function (x) {
      return '<tr>' +
        '<td>' + escP(x.title || '未命名') + '</td>' +
        '<td>' + escP(x.chapter_label || '—') + '</td>' +
        '<td>' + escP(x.quote || '') + '</td>' +
        '<td>' + escP(x.note || '') + '</td>' +
      '</tr>';
    }).join('');
    box.innerHTML =
      '<div class="tb-row"><span class="tb-tag">批注条数</span><div class="nm">' + escP(rep.total || 0) + ' 条' +
      (books.length ? ' · ' + books.length + ' 本书' : '') + '</div></div>' +
      (bookChips ? '<div style="margin:6px 0">' + bookChips + '</div>' : '') +
      '<table class="tb-table"><thead><tr><th>书名</th><th>章节</th><th>摘录</th><th>想法</th></tr></thead>' +
      '<tbody>' + rows + '</tbody></table>';
  }

  async function notesPreview() {
    const box = g$('#tb-notes-preview');
    if (box) box.innerHTML = '<div class="v2-msg">正在预览…</div>';
    try {
      const q = notesQuery();
      q.limit = 8;
      const r = await apiP('/api/export/notes/preview' + tbQs(q));
      TB.notes = r || {};
      renderNotesPreview();
    } catch (e) {
      TB.notes = null;
      if (box) box.innerHTML = '<div class="tb-warn">预览失败：' + escP(errText(e)) + '</div>';
    }
  }

  async function notesDownload(fmt) {
    const q = notesQuery();
    q.format = fmt;
    const url = '/api/export/notes' + tbQs(q);
    try {
      const r = await fetch(url, { headers: { 'Accept': '*/*' } });
      if (!r.ok) {
        let j = {}; try { j = await r.json(); } catch (e) {}
        toastP(j.message || j.error || ('下载失败（HTTP ' + r.status + '）'));
        return;
      }
      const blob = await r.blob();
      const name = notesFileName(r.headers.get('Content-Disposition'), '书摘.' + fmt);
      const obj = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = obj; a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(obj); }, 1500);
      toastP('已导出 ' + name);
    } catch (e) {
      toastP('下载失败：' + errText(e));
    }
  }

  function openNotesModal() {
    injectStyle();
    TB.notes = null;
    const html =
      '<h3>书摘导出</h3>' +
      '<div class="v2-msg">把高亮与想法按书、系列或标签汇总成 Markdown / HTML 文档；先预览条数与示例，再下载。文档只在本机生成，不上传。</div>' +
      '<div class="tb-form-row"><label>格式</label>' +
        '<select id="tb-notes-fmt" class="tb-select"><option value="md">Markdown</option><option value="html">HTML</option></select></div>' +
      '<div class="tb-form-row"><label>范围</label>' +
        '<select id="tb-notes-scope" class="tb-select">' +
          '<option value="all">全部批注</option><option value="book">按书</option>' +
          '<option value="series">按系列</option><option value="tag">按标签</option>' +
        '</select></div>' +
      '<div id="tb-notes-book-wrap" hidden><div class="tb-form-row" style="margin:0"><label>书</label>' +
        '<select id="tb-notes-book" class="tb-select" style="flex:1">' + notesBookOptions() + '</select></div></div>' +
      '<div id="tb-notes-series-wrap" hidden><div class="tb-form-row" style="margin:0"><label>系列</label>' +
        '<input type="text" id="tb-notes-series" placeholder="系列名（精确匹配）"></div></div>' +
      '<div id="tb-notes-tag-wrap" hidden><div class="tb-form-row" style="margin:0"><label>标签</label>' +
        '<input type="text" id="tb-notes-tag" placeholder="标签名"></div></div>' +
      '<div class="tb-act-row">' +
        '<button type="button" class="btn" data-tb-act="notes-preview">预览</button>' +
        '<button type="button" class="btn" data-tb-act="notes-download" data-fmt="md">下载 Markdown</button>' +
        '<button type="button" class="btn" data-tb-act="notes-download" data-fmt="html">下载 HTML</button>' +
        '<button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>' +
      '<div id="tb-notes-preview"></div>';
    modalCardP(html, 'tb-notes-card');
    notesScopeSync();
    notesPreview();
  }

  function notesScopeSync() {
    const sc = g$('#tb-notes-scope');
    const v = sc ? sc.value : 'all';
    const map = { book: 'tb-notes-book-wrap', series: 'tb-notes-series-wrap', tag: 'tb-notes-tag-wrap' };
    Object.keys(map).forEach(function (k) {
      const el = g$('#' + map[k]);
      if (el) el.hidden = v !== k;
    });
  }

  /* ================= 第4波：局域网多设备 ================= */
  function multiRecentRows(items) {
    items = Array.isArray(items) ? items : [];
    var body = items.length ? items.map(function (x) {
      return '<tr><td>' + fmtTime(x.at) + '</td><td>' + escP(x.user || '—') + '</td>' +
        '<td>' + escP(multiActLabel(x.action)) + '</td><td>' + escP(x.detail || '—') + '</td></tr>';
    }).join('') : '<tr><td colspan="4" class="tb-tip">暂无最近访问记录。</td></tr>';
    return '<table class="tb-table"><thead><tr><th>时间</th><th>用户</th><th>动作</th><th>详情</th></tr></thead><tbody>' + body + '</tbody></table>';
  }

  function renderMulti() {
    const body = g$('#tb-multi-body');
    if (!body) return;
    const st = TB.multi || {};
    const guest = isGuest();
    const pol = st.policy || {};
    const urls = Array.isArray(st.lan_urls) && st.lan_urls.length ? st.lan_urls : (Array.isArray(st.lan_candidates) ? st.lan_candidates : []);
    const guestInfo = st.guest || {};
    const pair = st.pair || {};
    const inbox = st.inbox || {};
    const guestRes = TB.multiGuest || {};
    const guestCreated = !!(guestRes.created && guestRes.password);

    let html = '<h3>局域网多设备</h3>';

    // 共享状态
    html += '<div class="tb-box">' +
      '<div class="tb-row"><span class="tb-tag">共享状态</span><div class="nm">' +
        (st.share_mode ? '局域网共享已开启' : '本机单机（仅本机可访问，其他设备连不上）') + '</div></div>';
    if (!st.share_mode) {
      html += '<div class="tb-row"><span class="tb-tag">开启方式</span><div class="nm">在「网络」设置分组开启局域网共享，重启星流书阁后，同一 Wi-Fi / 热点下的设备即可访问。</div></div>';
    }
    if (st.bind) html += '<div class="tb-row"><span class="tb-tag">监听地址</span><div class="nm"><code>' + escP(st.bind) + (st.port ? ':' + st.port : '') + '</code>' +
      (st.loopback_only ? '（仅回环，重启后对外网名单生效）' : '') + '</div></div>';
    if (urls.length) {
      html += urls.map(function (u) {
        return '<div class="tb-row"><span class="tb-tag">局域网地址</span><code>' + escP(u) + '</code>' +
          '<button type="button" class="btn ghost" data-tb-copy="' + escP(u) + '">复制</button></div>';
      }).join('');
    }
    html += '</div>';

    // 策略
    html += '<div class="tb-tip">网络策略：' +
      (pol.private_only ? '仅私网' : '') + ' · ' +
      (pol.public_access === 'blocked' ? '公网访问已阻断' : '') + ' · ' +
      (pol.lan_library_write === 'admin_only' ? '书库写入仅本机管理员' : '') + ' · ' +
      (pol.guest === 'read_only' ? '访客只读' : '') + '</div>';

    // 访客账号
    html += '<div class="tb-box"><div class="tb-row"><span class="tb-tag">访客账号</span><div class="nm">';
    if (guestInfo.exists || guestRes.exists) {
      html += '已有只读访客账号：<code>' + escP(guestRes.username || guestInfo.username || 'guest') + '</code>（访客只读，不能改库）';
    } else {
      html += '还没有访客账号。可在本机管理员身份下创建一个只读账号，供同一私网的手机 / 平板登录阅读。';
    }
    html += '</div>' +
      (guestInfo.exists || guestRes.exists
        ? ''
        : '<button type="button" class="btn ghost" data-tb-act="multi-guest"' + (guest ? ' disabled' : '') + '>创建 / 确保访客只读账号</button>') +
      '</div>';
    if (guestCreated) {
      html += '<div class="tb-row"><span class="tb-tag">临时密码</span><div class="nm"><code>' + escP(guestRes.password) + '</code>' +
        '<div class="tb-tip" style="margin:2px 0 0">密码只显示这一次，请妥善保存；离开本窗口后不再显示。</div></div></div>';
    }
    html += '</div>';

    // 配对 / 投递箱
    html += '<div class="tb-box">' +
      '<div class="tb-row"><span class="tb-tag">扫码配对</span><div class="nm">' +
        (pair.pair_ready ? '已有待使用的配对二维码（剩余 ' + Math.round((pair.ttl || 0) / 60) + ' 分钟）' : '当前没有待使用的配对二维码。先开启局域网共享，再点「生成扫码二维码」。') +
      '</div>' +
      (pair.pair_ready ? '<button type="button" class="btn ghost" data-tb-act="multi-pair">生成扫码二维码</button>' : '') + '</div>' +
      '<div class="tb-row"><span class="tb-tag">投递箱</span><div class="nm">' +
        (inbox.open ? '投递箱已开启（剩余约 ' + Math.round((inbox.ttl || 0) / 60) + ' 分钟）' : '投递箱未开启') +
      '</div></div></div>';

    // 访问记录
    html += '<div class="tb-act-row">' +
      '<button type="button" class="btn ghost" data-tb-act="multi-refresh">刷新记录</button>' +
      '<button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>' +
      '<h4>最近访问记录</h4><div id="tb-multi-access">' + multiRecentRows(TB.multiAccess || st.recent) + '</div>';

    if (st.note) html += '<div class="tb-tip">' + escP(st.note) + '</div>';
    body.innerHTML = html;
  }

  async function multiLoadState() {
    const body = g$('#tb-multi-body');
    if (!body) return;
    try {
      const st = await apiP('/api/lan/multidevice/state');
      TB.multi = st || {};
      TB.multiAccess = null;
      renderMulti();
    } catch (e) {
      body.innerHTML = '<div class="tb-warn">读取多设备状态失败：' + escP(errText(e)) + '</div>' +
        '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="multi-refresh">重试</button>' +
        '<button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>';
    }
  }

  async function multiRefresh() {
    try {
      const r = await apiP('/api/lan/multidevice/access');
      TB.multiAccess = (r && r.items) || [];
    } catch (e) {
      toastP('访问记录刷新失败：' + errText(e));
    }
    renderMulti();
  }

  async function multiEnsureGuest() {
    try {
      const r = await postP('/api/lan/multidevice/guest/ensure', {});
      if (r && r.error) { toastP(r.error); return; }
      TB.multiGuest = r || {};
      toastP(r.created ? '访客账号已创建，请妥善保存密码' : '访客账号已存在');
      renderMulti();
    } catch (e) { toastP(errText(e)); }
  }

  function multiPair() {
    try {
      if (typeof openPairModal === 'function') { openPairModal(); return; }
    } catch (e) {}
    toastP('扫码弹窗暂不可用，请刷新页面后再试');
  }

  function openMultiModal() {
    injectStyle();
    TB.multi = null; TB.multiAccess = null; TB.multiGuest = null;
    modalCardP('<div id="tb-multi-body"><div class="v2-msg">正在读取多设备状态…</div></div>', 'tb-multi-card');
    multiLoadState();
  }

  /* ================= 第6波：净化与防乱码 ================= */
  function pfNewId() {
    return 'rule_' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  }
  function pfDefaultRule() {
    return {
      id: '', name: '', group: '', enabled: true, order: 0, target: 'body',
      scope: { type: 'global', book_id: '' },
      match: { type: 'literal', pattern: '', ignore_case: false, match_mode: 'standard',
        bypass: { ignore_punct: false, compress_repeat: false, leetspeak: false } },
      action: { type: 'delete', replacement: '' }
    };
  }

  function pfBookOptions() {
    let books = [];
    try { const Sx = (typeof S !== 'undefined') ? S : null; books = (Sx && Sx.books) || []; } catch (e) {}
    return books.filter(function (b) { return b && b.kind === 'book'; }).map(function (b) {
      return '<option value="' + escP(b.id) + '">' + escP((b.title || b.name || '未命名') + (b.author ? ' · ' + b.author : '')) + '</option>';
    }).join('');
  }

  function openPurifyModal() {
    injectStyle();
    TB.purify = null; TB.purifyTest = null; TB.purifyImport = null; TB.purifyCands = null; TB.purifyEnc = null;
    TB.purifyTokens = {}; TB.purifyShortTokens = {};
    modalCardP('<div id="tb-pf-body"><div class="v2-msg">正在读取净化配置…</div></div>', 'tb-pf-card');
    loadPurifyConfig();
  }

  async function loadPurifyConfig() {
    const body = g$('#tb-pf-body');
    if (!body) return;
    try {
      const r = await apiP('/api/purify/config');
      TB.purify = (r && r.config) || r || {};
      TB.purify.rules = TB.purify.rules || [];
      TB.purify.whitelist = TB.purify.whitelist || [];
      TB.purify.groups = TB.purify.groups || [];
      TB.purify.per_book = TB.purify.per_book || {};
      TB.purifyTokens = TB.purify.regex_confirmed || {};
      TB.purifyShortTokens = TB.purify.short_confirmed || {};
      renderPurify();
    } catch (e) {
      body.innerHTML = '<div class="tb-warn">读取净化配置失败：' + escP(errText(e)) + '</div>' +
        '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>';
    }
  }

  function pfRuleRow(r, i, guest) {
    const m = r.match || {}, a = r.action || {}, sc = r.scope || {};
    const bp = m.bypass || {};
    const ro = String(r.id || '').indexOf('vac:') === 0; // 疫苗物化规则，只读，在疫苗面板管理
    const dis = (ro || guest) ? ' disabled' : '';
    const roBadge = ro ? '<span class="tb-chip">疫苗规则（只读）</span>' : '';
    const adv =
      '<details class="tb-pf-adv"><summary>高级：匹配类型 / 目标 / 防绕过</summary><div class="tb-pf-cols">' +
        '<select data-pf-match="' + i + '" title="匹配类型"' + dis + '>' + PURIFY_MATCHES.map(function (t) {
          return '<option value="' + t + '"' + (m.type === t ? ' selected' : '') + '>' + PURIFY_MATCH_LABEL[t] + '</option>';
        }).join('') + '</select>' +
        '<select data-pf-target="' + i + '" title="目标位置"' + dis + '>' + PURIFY_TARGETS.map(function (t) {
          return '<option value="' + t + '"' + (r.target === t ? ' selected' : '') + '>' + PURIFY_TARGET_LABEL[t] + '</option>';
        }).join('') + '</select>' +
        '<select data-pf-mm="' + i + '" title="匹配模式"' + dis + '>' + PURIFY_MMODES.map(function (t) {
          return '<option value="' + t + '"' + (m.match_mode === t ? ' selected' : '') + '>' + PURIFY_MMODE_LABEL[t] + '</option>';
        }).join('') + '</select>' +
        '<select data-pf-act="' + i + '" title="动作"' + dis + '>' + PURIFY_ACTIONS.map(function (t) {
          return '<option value="' + t + '"' + (a.type === t ? ' selected' : '') + '>' + PURIFY_ACTION_LABEL[t] + '</option>';
        }).join('') + '</select>' +
        '<label class="tb-mono"><input type="checkbox" data-pf-ic="' + i + '"' + (m.ignore_case ? ' checked' : '') + dis + '> 忽略大小写</label>' +
      '</div><div class="tb-pf-cols">' +
        '<label class="tb-mono"><input type="checkbox" data-pf-bp="' + i + '" data-k="ignore_punct"' + (bp.ignore_punct ? ' checked' : '') + dis + '> 忽略标点分隔</label>' +
        '<label class="tb-mono"><input type="checkbox" data-pf-bp="' + i + '" data-k="compress_repeat"' + (bp.compress_repeat ? ' checked' : '') + dis + '> 压缩重复字符</label>' +
        '<label class="tb-mono"><input type="checkbox" data-pf-bp="' + i + '" data-k="leetspeak"' + (bp.leetspeak ? ' checked' : '') + dis + '> leetspeak</label>' +
      '</div></details>';
    return '<div class="tb-pf-rule" data-pf-rule="' + i + '">' +
      '<div class="tb-pf-rule-head">' +
        '<label class="tb-mono"><input type="checkbox" data-pf-en="' + i + '"' + (r.enabled ? ' checked' : '') + dis + '> 启用</label>' +
        '<div class="nm"><span class="tb-chip">' + escP(PURIFY_MATCH_LABEL[m.type] || m.type) + '</span>' +
          '<span class="tb-chip">' + escP(PURIFY_ACTION_LABEL[a.type] || a.type) + '</span>' +
          '<span class="tb-chip">' + escP(PURIFY_TARGET_LABEL[r.target] || r.target) + '</span>' + roBadge + '</div>' +
        (ro ? '' :
          '<button type="button" class="btn ghost" data-tb-act="pf-up" data-i="' + i + '"' + (guest ? ' disabled' : '') + ' aria-label="上移">↑</button>' +
          '<button type="button" class="btn ghost" data-tb-act="pf-down" data-i="' + i + '"' + (guest ? ' disabled' : '') + ' aria-label="下移">↓</button>' +
          '<button type="button" class="btn ghost" data-tb-act="pf-del" data-i="' + i + '"' + (guest ? ' disabled' : '') + '>删除</button>') +
      '</div>' +
      '<div class="tb-pf-cols">' +
        '<input type="text" data-pf-name="' + i + '" value="' + escP(r.name || '') + '" placeholder="规则名（可选）" style="min-width:110px"' + dis + '>' +
        '<input type="text" data-pf-group="' + i + '" value="' + escP(r.group || '') + '" placeholder="分组（可选）" style="min-width:90px"' + dis + '>' +
        '<input type="text" data-pf-pat="' + i + '" value="' + escP(m.pattern || '') + '" placeholder="原文（正则 / 字面量）" style="flex:2"' + dis + '>' +
        '<input type="text" data-pf-repl="' + i + '" value="' + escP(a.replacement || '') + '" placeholder="替换为（留空=删除）" style="min-width:120px"' + dis + '>' +
      '</div>' +
      '<div class="tb-pf-cols">' +
        '<select data-pf-scope="' + i + '"' + dis + '>' +
          '<option value="global"' + (sc.type !== 'book' ? ' selected' : '') + '>全局</option>' +
          '<option value="book"' + (sc.type === 'book' ? ' selected' : '') + '>仅本书</option>' +
        '</select>' +
        '<input type="text" data-pf-bid="' + i + '" value="' + escP(sc.book_id || '') + '" placeholder="本书 ID（仅本书时填写）" style="min-width:160px"' + dis + '>' +
      '</div>' + adv +
    '</div>';
  }

  function renderPurify() {
    const body = g$('#tb-pf-body');
    if (!body || !TB.purify) return;
    const guest = isGuest();
    const cfg = TB.purify;
    const rules = cfg.rules || [];
    const wlText = (cfg.whitelist || []).join('\n');
    const pbKeys = Object.keys(cfg.per_book || {});
    const pb = pbKeys.length ? (cfg.per_book[pbKeys[0]] || {}) : { paused: false, whitelist: [], extra_rules: [] };
    const pbId = pbKeys[0] || '';

    let html = '<h3>净化与防乱码 <button type="button" class="btn ghost" data-help="净化" style="margin-left:8px;font-size:12px;padding:3px 9px">这里怎么用</button></h3>' +
      '<div class="v2-msg">屏蔽广告 / 重复章节等污染内容，仅在本机展示时净化，不改原书、不改书签批注；默认关闭。规则可先在下方试算，确认后再保存。</div>';

    // 总开关
    html += '<div class="tb-box"><div class="tb-row">' +
      '<label class="tb-mono" style="flex:1"><input type="checkbox" id="tb-pf-enabled"' + (cfg.enabled ? ' checked' : '') + (guest ? ' disabled' : '') + '> 启用净化（关闭后所有规则不生效，回到原文）</label>' +
      '<button type="button" class="btn" data-tb-act="pf-save"' + (guest ? ' disabled' : '') + '>保存配置</button>' +
      '</div></div>';

    // 规则列表
    html += '<h4 style="margin:12px 0 4px">屏蔽规则（' + rules.length + '）</h4>';
    html += '<div id="tb-pf-rules">' + (rules.length ? rules.map(function (r, i) { return pfRuleRow(r, i, guest); }).join('') : '<div class="tb-tip">还没有规则。点「新增规则」添加，或在阅读器里选中文字后直接屏蔽。</div>') + '</div>';
    html += '<div class="tb-act-row">' +
      '<button type="button" class="btn ghost" data-tb-act="pf-add"' + (guest ? ' disabled' : '') + '>新增规则</button>' +
      '<button type="button" class="btn ghost" data-tb-act="pf-test">试算</button>' +
      '<button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>';

    // 试算结果
    html += '<div class="tb-form-row"><label>试算文本</label><textarea id="tb-pf-test-text" class="tb-pf-import" placeholder="粘贴一段含待净化内容的文本，点「试算」查看命中与替换效果"></textarea></div>' +
      '<div id="tb-pf-test-result"></div>';

    // 白名单
    html += '<h4 style="margin:12px 0 4px">白名单（每行一个词，命中区间优先保留）</h4>' +
      '<textarea id="tb-pf-wl" class="tb-pf-import" placeholder="白名单词，每行一个">' + escP(wlText) + '</textarea>';

    // 单本覆盖
    html += '<h4 style="margin:12px 0 4px">单本覆盖</h4>' +
      '<div class="tb-form-row"><label>书 ID</label>' +
        '<select id="tb-pf-book-id" style="min-height:34px;flex:1">' +
          '<option value="">（选择书或手动输入）</option>' + pfBookOptions() +
        '</select></div>' +
      '<div class="tb-form-row"><label class="tb-mono"><input type="checkbox" id="tb-pf-paused"' + (pb.paused ? ' checked' : '') + (guest ? ' disabled' : '') + '> 本书临时关闭净化</label></div>' +
      '<div class="tb-form-row"><label>单本白名单</label><textarea id="tb-pf-book-wl" class="tb-pf-import" placeholder="每行一个词">' + escP((pb.whitelist || []).join('\n')) + '</textarea></div>' +
      '<div class="tb-form-row"><label>单本额外规则</label><textarea id="tb-pf-book-extra" class="tb-pf-import" placeholder="每行一个屏蔽词（字面量，整词删除）">' +
        escP((pb.extra_rules || []).map(function (r) { return (r.match && r.match.pattern) || ''; }).filter(Boolean).join('\n')) + '</textarea></div>' +
      '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="pf-book-save"' + (guest ? ' disabled' : '') + '>保存单本设置</button></div>';

    // 导入 / 导出
    html += '<h4 style="margin:12px 0 4px">导入 / 导出规则</h4>' +
      '<textarea id="tb-pf-import-text" class="tb-pf-import" placeholder="粘贴 Legado 净化 JSON / TXT 或自有格式文本"></textarea>' +
      '<div class="tb-act-row">' +
        '<button type="button" class="btn ghost" data-tb-act="pf-import">导入</button>' +
        '<button type="button" class="btn ghost" data-tb-act="pf-import-file">选择本地文件</button>' +
        '<input type="file" id="tb-pf-import-file" accept=".json,.txt" hidden>' +
        '<button type="button" class="btn ghost" data-tb-act="pf-export" data-fmt="json">导出 JSON</button>' +
        '<button type="button" class="btn ghost" data-tb-act="pf-export" data-fmt="txt">导出 TXT</button></div>' +
      '<div id="tb-pf-import-result"></div>';

    // 候选
    html += '<h4 style="margin:12px 0 4px">常见污染候选</h4>' +
      '<div class="tb-form-row"><label>书 ID</label><input type="text" id="tb-pf-cand-id" value="' + escP(pbId) + '" placeholder="留空扫描全书；填写书 ID 扫单本"></div>' +
      '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="pf-cand-load">扫描候选</button></div>' +
      '<div id="tb-pf-cand-result"></div>';

    // 防乱码
    html += '<h4 style="margin:12px 0 4px">乱码诊断与手动预览</h4>' +
      '<div class="tb-form-row"><label>乱码文本</label><textarea id="tb-pf-moji-text" class="tb-pf-import" placeholder="粘贴疑似乱码文本，仅手动预览，不会自动改正文"></textarea></div>' +
      '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="pf-moji">预览修复候选</button></div>' +
      '<div id="tb-pf-moji-result"></div>' +
      '<div class="tb-form-row"><label>编码诊断书 ID</label><input type="text" id="tb-pf-enc-id" placeholder="填写书 ID 查看编码诊断"></div>' +
      '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="pf-enc-load">诊断编码</button></div>' +
      '<div id="tb-pf-enc-result"></div>';

    // 净化版 EPUB
    html += '<h4 style="margin:12px 0 4px">净化版 EPUB 另存</h4>' +
      '<div class="tb-tip">导出的是净化后的副本，原书不会被改动；仅 EPUB 可另存，失败会回滚并显示原因。</div>' +
      '<div class="tb-form-row"><label>书 ID</label><input type="text" id="tb-pf-epub-id" placeholder="填写 EPUB 书 ID"></div>' +
      '<div class="tb-act-row"><button type="button" class="btn" data-tb-act="pf-epub" data-i="">导出净化版 EPUB</button></div>';

    // 命中日志 / 规则历史与回滚
    html += '<details class="tb-pf-adv" style="margin-top:12px"><summary>命中日志 / 规则历史与回滚</summary>' +
      '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="pf-hitlog">刷新命中日志</button>' +
      '<button type="button" class="btn ghost" data-tb-act="pf-history">刷新历史快照</button></div>' +
      '<div id="tb-pf-hitlog"></div><div id="tb-pf-history"></div></details>';

    body.innerHTML = html;
  }

  function pfCollectRules() {
    const rules = [];
    const n = (TB.purify && TB.purify.rules) ? TB.purify.rules.length : 0;
    for (let i = 0; i < n; i++) {
      const old = TB.purify.rules[i] || pfDefaultRule();
      // 疫苗物化规则只读保留，不读本面板输入框
      if (String(old.id || '').indexOf('vac:') === 0) { rules.push(old); continue; }
      const patEl = g$('[data-pf-pat="' + i + '"]');
      if (!patEl) continue;
      const pat = patEl.value.trim();
      if (!pat) continue;
      const nameEl = g$('[data-pf-name="' + i + '"]');
      const groupEl = g$('[data-pf-group="' + i + '"]');
      const replEl = g$('[data-pf-repl="' + i + '"]');
      const enEl = g$('[data-pf-en="' + i + '"]');
      const matchEl = g$('[data-pf-match="' + i + '"]');
      const targetEl = g$('[data-pf-target="' + i + '"]');
      const scopeEl = g$('[data-pf-scope="' + i + '"]');
      const bidEl = g$('[data-pf-bid="' + i + '"]');
      const icEl = g$('[data-pf-ic="' + i + '"]');
      const mmEl = g$('[data-pf-mm="' + i + '"]');
      const actEl = g$('[data-pf-act="' + i + '"]');
      const bpEls = document.querySelectorAll('[data-pf-bp="' + i + '"]');
      const bypass = { ignore_punct: false, compress_repeat: false, leetspeak: false };
      bpEls.forEach(function (el) { bypass[el.dataset.k] = el.checked; });
      const matchType = matchEl ? matchEl.value : (old.match && old.match.type) || 'literal';
      const actionType = actEl ? actEl.value : (old.action && old.action.type) || 'delete';
      const repl = replEl ? replEl.value : '';
      rules.push({
        id: old.id || '', name: nameEl ? nameEl.value.trim() : '', group: groupEl ? groupEl.value.trim() : (old.group || ''),
        enabled: enEl ? enEl.checked : old.enabled, order: i,
        target: targetEl ? targetEl.value : (old.target || 'body'),
        scope: { type: scopeEl ? scopeEl.value : 'global', book_id: bidEl ? bidEl.value.trim() : '' },
        match: { type: matchType, pattern: pat, ignore_case: icEl ? icEl.checked : false,
          match_mode: mmEl ? mmEl.value : (old.match && old.match.match_mode) || 'standard', bypass: bypass },
        action: { type: actionType, replacement: repl }
      });
    }
    return rules;
  }

  function pfAddRule() {
    if (!TB.purify) TB.purify = { rules: [], whitelist: [], groups: [], per_book: {} };
    const r = pfDefaultRule();
    r.id = pfNewId();
    TB.purify.rules.push(r);
    renderPurify();
  }

  function pfDelRule(i) {
    if (!TB.purify || !TB.purify.rules[i]) return;
    TB.purify.rules.splice(i, 1);
    renderPurify();
  }

  function pfMoveRule(i, dir) {
    if (!TB.purify) return;
    const arr = TB.purify.rules;
    const j = i + dir;
    if (j < 0 || j >= arr.length) return;
    const t = arr[i]; arr[i] = arr[j]; arr[j] = t;
    renderPurify();
  }

  async function pfSaveConfig() {
    if (!TB.purify) return;
    const guest = isGuest();
    if (guest) { toastP('访客账号只能阅读，不能修改净化规则'); return; }
    const enabled = (g$('#tb-pf-enabled') || {}).checked;
    const rules = pfCollectRules();
    // 正则规则启用前需试算确认；单字/短词启用前也需试算确认
    const confirmed = TB.purifyTokens || {};
    const shortConf = TB.purifyShortTokens || {};
    for (const r of rules) {
      if (r.match.type === 'regex' && r.enabled && !confirmed[r.id]) {
        toastP('正则规则「' + (r.name || r.match.pattern) + '」需先在试算里确认后再启用');
        return;
      }
      const risk = pfShortRisk(r.match.pattern, r.match.type);
      if (risk && r.enabled && !shortConf[r.id]) {
        toastP('规则「' + (r.name || r.match.pattern) + '」是单字/短词，易误伤；请先在试算里确认并查看命中示例、必要时配合白名单');
        return;
      }
    }
    const wlEl = g$('#tb-pf-wl');
    const whitelist = wlEl ? wlEl.value.split('\n').map(function (s) { return s.trim(); }).filter(Boolean) : [];
    const payload = {
      enabled: !!enabled, rules: rules, whitelist: whitelist,
      groups: TB.purify.groups || [], per_book: TB.purify.per_book || {},
      regex_confirmed: confirmed, short_confirmed: shortConf
    };
    try {
      const csrf = (typeof S !== 'undefined' && S.csrf) || '';
      let r = await fetch('/api/purify/config', { method: 'PUT',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(payload) });
      if (r.status === 405) {
        r = await fetch('/api/purify/config', { method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(payload) });
      }
      if (!r.ok) {
        let j = {}; try { j = await r.json(); } catch (e) {}
        throw new Error(j.message || j.error || ('HTTP ' + r.status));
      }
      const res = await r.json();
      TB.purify = (res && res.config) || TB.purify;
      TB.purify.rules = TB.purify.rules || rules;
      TB.purify.whitelist = TB.purify.whitelist || whitelist;
      TB.purifyTokens = TB.purify.regex_confirmed || confirmed;
      TB.purifyShortTokens = TB.purify.short_confirmed || shortConf;
      renderPurify();
      toastP('净化配置已保存');
    } catch (e) { toastP('保存失败：' + errText(e)); }
  }

  function pfRenderTest(res) {
    const box = g$('#tb-pf-test-result');
    if (!box || !res) return;
    TB.purifyTest = res;
    if (res.confirm_tokens) TB.purifyTokens = Object.assign({}, TB.purifyTokens, res.confirm_tokens);
    if (res.short_tokens) TB.purifyShortTokens = Object.assign({}, TB.purifyShortTokens, res.short_tokens);
    const diff = (res.diff || []).map(function (d) {
      const cls = d.type === 'del' ? 'del' : (d.type === 'ins' ? 'ins' : 'eq');
      return '<span class="' + cls + '">' + escP(d.text || '') + '</span>';
    }).join('');
    const stats = res.stats || {};
    const ratio = stats.delete_ratio != null ? stats.delete_ratio : (res.delete_ratio || 0);
    const pct = (ratio * 100).toFixed(1);
    const statLine = '命中 ' + escP(res.hit_count || 0) + ' 处 · 耗时 ' + escP(res.elapsed_ms || 0) + ' ms' +
      (stats.before_chars ? ' · ' + escP(stats.removed_chars || 0) + ' / ' + escP(stats.before_chars) + ' 字被净化' : '') +
      (Number(ratio) > 0 ? ' · 预计删除正文 ' + pct + '%' : '') +
      (stats.removed_lines ? ' · 整行删除 ' + escP(stats.removed_lines) + ' 行' : '');
    const hits = (res.hits || []).map(function (h) {
      const ex = (h.examples || []).map(function (x) { return '<li class="tb-mono">例：' + escP(x) + '</li>'; }).join('');
      return '<li>' + escP(h.name || h.rule_id || '规则') + ' · ' + (h.count || 0) + ' 次' +
        (ex ? '<ul class="tb-steps">' + ex + '</ul>' : '') + '</li>';
    }).join('');
    const warns = (res.warnings || []).map(function (w) { return '<li>' + escP(w) + '</li>'; }).join('');
    box.innerHTML =
      '<div class="tb-row"><span class="tb-tag">试算</span><div class="nm">' + statLine + '</div></div>' +
      '<div class="tb-diff">' + (diff || '<span class="eq">（无差异）</span>') + '</div>' +
      (hits ? '<ul class="tb-steps">' + hits + '</ul>' : '') +
      (warns ? '<div class="tb-warn"><strong>风险提示：</strong><ul class="tb-steps">' + warns + '</ul></div>' : '');
  }

  async function pfTestRun() {
    const ta = g$('#tb-pf-test-text');
    const text = ta ? ta.value : '';
    if (!text.trim()) { toastP('请先粘贴待试算文本'); return; }
    try {
      const r = await postP('/api/purify/test', { text: text, rules: pfCollectRules() });
      pfRenderTest(r);
    } catch (e) { toastP('试算失败：' + errText(e)); }
  }

  async function pfBookSave() {
    const guest = isGuest();
    if (guest) { toastP('访客不能修改单本净化设置'); return; }
    const idEl = g$('#tb-pf-book-id');
    const bid = idEl ? idEl.value.trim() : '';
    if (!bid) { toastP('请先选择或填写书 ID'); return; }
    const paused = (g$('#tb-pf-paused') || {}).checked;
    const wlEl = g$('#tb-pf-book-wl');
    const wl = wlEl ? wlEl.value.split('\n').map(function (s) { return s.trim(); }).filter(Boolean) : [];
    const exEl = g$('#tb-pf-book-extra');
    const extra = exEl ? exEl.value.split('\n').map(function (s) { return s.trim(); }).filter(Boolean)
      .map(function (pat) { return { match: { type: 'literal', pattern: pat }, action: { type: 'delete', replacement: '' } }; }) : [];
    try {
      await postP('/api/purify/book', { book_id: bid, paused: paused, whitelist: wl, extra_rules: extra });
      toastP('单本设置已保存');
      loadPurifyConfig();
    } catch (e) { toastP('保存单本设置失败：' + errText(e)); }
  }

  async function pfImportRun() {
    const ta = g$('#tb-pf-import-text');
    const content = ta ? ta.value : '';
    if (!content.trim()) { toastP('请先粘贴或选择要导入的内容'); return; }
    try {
      const r = await postP('/api/purify/import', { format: 'auto', content: content });
      TB.purifyImport = r;
      const box = g$('#tb-pf-import-result');
      const rep = (r && r.report) || {};
      const cols = [['importable', '可导入', 'ok'], ['needs_preview', '需预览（正则 / 整行删除，默认禁用）', 'pending'], ['unsupported', '不支持', 'err']];
      box.innerHTML = '<div class="tb-row"><span class="tb-tag">结果</span><div class="nm">新增 ' + escP(r.added || 0) + ' 条' + (r.error ? ' · ' + escP(r.error) : '') + '</div></div>' +
        cols.map(function (c) {
          const items = rep[c[0]] || [];
          return '<div class="tb-row"><span class="tb-tag">' + c[1] + '</span><div class="nm">' +
            (items.length ? items.map(function (x) { return '<span class="tb-chip">' + escP(x) + '</span>'; }).join('') : '<span class="tb-mono">无</span>') + '</div></div>';
        }).join('');
      toastP(r.ok ? '导入完成，规则可在上方列表核对后保存' : '导入未完成：' + (r.error || ''));
    } catch (e) { toastP('导入失败：' + errText(e)); }
  }

  async function pfExport(fmt) {
    try {
      const r = await fetch('/api/purify/export' + tbQs({ format: fmt }), { headers: { 'Accept': '*/*' } });
      if (!r.ok) { let j = {}; try { j = await r.json(); } catch (e) {} toastP(j.message || j.error || ('导出失败 HTTP ' + r.status)); return; }
      const blob = await r.blob();
      const name = notesFileName(r.headers.get('Content-Disposition'), 'purify-rules.' + fmt);
      const obj = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = obj; a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(obj); }, 1500);
      toastP('已导出 ' + name);
    } catch (e) { toastP('导出失败：' + errText(e)); }
  }

  async function pfCandsLoad() {
    const idEl = g$('#tb-pf-cand-id');
    const bid = idEl ? idEl.value.trim() : '';
    try {
      const r = await apiP('/api/purify/candidates' + tbQs({ book_id: bid }));
      TB.purifyCands = r || {};
      const box = g$('#tb-pf-cand-result');
      const cands = (r && r.candidates) || [];
      if (!cands.length) { box.innerHTML = '<div class="tb-tip">未发现常见污染候选。' + escP((r && r.note) || '') + '</div>'; return; }
      box.innerHTML = cands.map(function (c, i) {
        const ex = (c.examples || []).map(function (x) { return '<div class="tb-mono">· ' + escP(x) + '</div>'; }).join('');
        return '<div class="tb-pf-rule"><div class="tb-pf-rule-head"><div class="nm"><strong>' + escP(c.label) + '</strong> <span class="tb-chip">' + escP(PURIFY_TARGET_LABEL[c.target] || c.target) + '</span> <span class="tb-chip">' + c.count + ' 处</span></div>' +
          '<button type="button" class="btn ghost" data-tb-act="pf-cand-add" data-i="' + i + '"' + (isGuest() ? ' disabled' : '') + '>加入规则</button></div>' + ex + '</div>';
      }).join('');
    } catch (e) { toastP('候选扫描失败：' + errText(e)); }
  }

  function pfCandAdd(i) {
    const cands = (TB.purifyCands && TB.purifyCands.candidates) || [];
    const c = cands[i];
    if (!c) return;
    const sug = c.suggested_rule || pfDefaultRule();
    if (!TB.purify) TB.purify = { rules: [], whitelist: [], groups: [], per_book: {} };
    const r = Object.assign(pfDefaultRule(), sug, { id: pfNewId(), enabled: true, target: c.target || 'body' });
    TB.purify.rules.push(r);
    renderPurify();
    const risk = pfShortRisk((sug.match && sug.match.pattern) || '', (sug.match && sug.match.type) || 'literal');
    toastP(risk ? '已加入规则列表；该词较短易误伤，请先试算确认后再保存' : '已加入规则列表，请核对后保存');
  }

  async function pfMojiRun() {
    const ta = g$('#tb-pf-moji-text');
    const text = ta ? ta.value : '';
    if (!text.trim()) { toastP('请先粘贴疑似乱码文本'); return; }
    try {
      const r = await postP('/api/purify/mojibake-test', { text: text });
      const box = g$('#tb-pf-moji-result');
      const steps = (r.steps || []).map(function (s) { return '<li>' + escP(s.note || (s.from + ' → ' + s.to)) + '（置信度 ' + escP(s.confidence) + '）</li>'; }).join('');
      const warns = (r.warnings || []).map(function (w) { return '<li>' + escP(w) + '</li>'; }).join('');
      box.innerHTML =
        '<div class="tb-row"><span class="tb-tag">原文</span><div class="nm">' + escP(r.before || '') + '</div></div>' +
        '<div class="tb-row"><span class="tb-tag">候选</span><div class="nm">' + escP(r.after || '') + '</div></div>' +
        (steps ? '<ul class="tb-steps">' + steps + '</ul>' : '') +
        (warns ? '<div class="tb-warn"><ul class="tb-steps">' + warns + '</ul></div>' : '');
    } catch (e) { toastP('乱码预览失败：' + errText(e)); }
  }

  async function pfEncLoad() {
    const idEl = g$('#tb-pf-enc-id');
    const bid = idEl ? idEl.value.trim() : '';
    if (!bid) { toastP('请填写书 ID'); return; }
    try {
      const r = await apiP('/api/purify/encoding' + tbQs({ id: bid }));
      TB.purifyEnc = r || {};
      const box = g$('#tb-pf-enc-result');
      const diag = r.diagnosis || {};
      const opts = PURIFY_ENC_OPTIONS.map(function (o) {
        return '<option value="' + o[0] + '"' + ((r.encoding_override || 'auto') === o[0] ? ' selected' : '') + '>' + o[1] + '</option>';
      }).join('');
      box.innerHTML =
        '<div class="tb-row"><span class="tb-tag">诊断</span><div class="nm">' + (diag.level === 'warn' ? '<span class="tb-badge err">警告</span>' : '<span class="tb-badge ok">正常</span>') + ' ' + escP(diag.message || '未发现明显乱码') + '</div></div>' +
        '<div class="tb-form-row"><label>手动编码</label><select id="tb-pf-enc-sel" style="min-height:34px;flex:1">' + opts + '</select></div>' +
        '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="pf-enc-save" data-id="' + escP(bid) + '">保存编码偏好</button></div>';
    } catch (e) { toastP('编码诊断失败：' + errText(e)); }
  }

  async function pfEncSave(bid) {
    const sel = g$('#tb-pf-enc-sel');
    const enc = sel ? sel.value : 'auto';
    if (!bid) return;
    try {
      await postP('/api/book/' + encodeURIComponent(bid) + '/encoding', { encoding: enc });
      toastP('编码偏好已保存，按新编码重新读取本章');
    } catch (e) { toastP('保存编码失败：' + errText(e)); }
  }

  async function pfHitlogLoad() {
    try {
      TB.purifyHitlog = await apiP('/api/purify/hitlog' + tbQs({ limit: 20 }));
      renderPfHitlog();
    } catch (e) { toastP('命中日志读取失败：' + errText(e)); }
  }
  function renderPfHitlog() {
    const box = g$('#tb-pf-hitlog'); if (!box) return;
    const items = (TB.purifyHitlog && TB.purifyHitlog.items) || [];
    if (!items.length) { box.innerHTML = '<div class="tb-tip">暂无命中记录。</div>'; return; }
    box.innerHTML = items.map(function (it) {
      const hs = (it.hits || []).map(function (h) {
        return escP(h.name || h.rule_id || '规则') + ' ×' + (h.count || 0) +
          ((h.examples && h.examples.length) ? '（例：' + escP(h.examples[0]) + '）' : '');
      }).join('；');
      return '<div class="tb-row"><span class="tb-tag">' + fmtTime(it.at) + '</span><div class="nm">' +
        escP(it.book_id || '全局') + ' · 命中 ' + (it.hit_count || 0) + ' 次<div class="tb-mono">' + hs + '</div></div></div>';
    }).join('');
  }
  async function pfHistoryLoad() {
    try {
      TB.purifyHistory = await apiP('/api/purify/history' + tbQs({ limit: 20 }));
      renderPfHistory();
    } catch (e) { toastP('历史快照读取失败：' + errText(e)); }
  }
  function renderPfHistory() {
    const box = g$('#tb-pf-history'); if (!box) return;
    const sn = (TB.purifyHistory && TB.purifyHistory.snapshots) || [];
    if (!sn.length) { box.innerHTML = '<div class="tb-tip">暂无历史快照。</div>'; return; }
    box.innerHTML = sn.map(function (s) {
      return '<div class="tb-row"><span class="tb-tag">' + fmtTime(s.at) + '</span><div class="nm">' +
        escP(s.note || '保存前快照') + ' · 规则 ' + (s.rule_count || 0) + ' 条 · 白名单 ' + (s.whitelist_count || 0) + ' 条</div>' +
        '<button type="button" class="btn ghost" data-tb-act="pf-rollback" data-id="' + escP(s.id) + '">回滚</button></div>';
    }).join('');
  }
  async function pfRollback(id) {
    if (!id) return;
    if (!window.confirm('回滚到该历史快照？仅替换本机净化规则，不改原书与书签批注。')) return;
    try {
      await postP('/api/purify/rollback', { history_id: id });
      toastP('已回滚到历史快照');
      loadPurifyConfig();
    } catch (e) { toastP('回滚失败：' + errText(e)); }
  }

  async function pfExportEpub() {    const idEl = g$('#tb-pf-epub-id');
    const bid = idEl ? idEl.value.trim() : '';
    if (!bid) { toastP('请填写 EPUB 书 ID'); return; }
    if (!window.confirm('将导出净化后的 EPUB 副本，原书不会被改动，是否继续？')) return;
    try {
      const r = await fetch('/api/purify/export-epub' + tbQs({ book_id: bid }), { headers: { 'Accept': '*/*' } });
      if (!r.ok) {
        let j = {}; try { j = await r.json(); } catch (e) {}
        toastP(j.error || (j.message || ('导出失败 HTTP ' + r.status)));
        return;
      }
      const blob = await r.blob();
      const name = notesFileName(r.headers.get('Content-Disposition'), 'purified-' + bid + '.epub');
      const obj = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = obj; a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(obj); }, 1500);
      toastP('已导出净化版 EPUB：' + name);
    } catch (e) { toastP('导出失败：' + errText(e)); }
  }

  function tbClose() {
    stopTasksTimer();
    closeModalP();
  }

  /* ================= 第7波：本地疫苗 ================= */
  function downloadBlob(blob, name) {
    const obj = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = obj; a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(obj); }, 1500);
  }

  function openVaccineModal() {
    injectStyle();
    TB.vaccine = null; TB.vacCardPreview = null; TB.vacPackPreview = null; TB.vacPackB64 = ''; TB.vacCardContent = '';
    modalCardP('<div id="tb-vac-body"><div class="v2-msg">正在读取本地疫苗…</div></div>', 'tb-vac-card');
    loadVaccineState();
  }

  async function loadVaccineState() {
    const body = g$('#tb-vac-body');
    if (!body) return;
    try {
      TB.vaccine = await apiP('/api/vaccine/state');
      renderVaccine();
    } catch (e) {
      body.innerHTML = '<div class="tb-warn">读取本地疫苗失败：' + escP(errText(e)) + '</div>' +
        '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>';
    }
  }

  function renderVaccine() {
    const body = g$('#tb-vac-body'); if (!body || !TB.vaccine) return;
    const v = TB.vaccine; const guest = isGuest();
    const seed = v.seed || {};
    let html = '<h3>本地疫苗</h3>' +
      '<div class="v2-msg">纯本地规则库，不联网、不订阅；疫苗规则优先级低于本地规则，白名单最高。包默认禁用，安装后仍需在下方手动启用；净化总开关请在「净化与防乱码」面板手动打开。</div>';

    // 内置种子包
    html += '<h4 style="margin:12px 0 4px">内置种子包</h4>';
    if (!seed.available) {
      html += '<div class="tb-tip">种子包不可用：' + escP(seed.error || '文件缺失') + '</div>';
    } else {
      const sp = seed.pack || {};
      html += '<div class="tb-row"><span class="tb-tag">种子包</span><div class="nm">' + escP(sp.name || '未命名') +
        ' · v' + escP(sp.version || '') + ' · ' + (sp.rules_count || 0) + ' 条规则' +
        (seed.installed ? ' <span class="tb-badge on">已安装</span>' : ' <span class="tb-badge">未安装</span>') + '</div>' +
        (seed.installed ? '' : '<button type="button" class="btn ghost" data-tb-act="vac-seed-install"' + (guest ? ' disabled' : '') + '>安装种子包（默认禁用）</button>') + '</div>';
    }

    // 已安装包
    const packs = v.packs || [];
    html += '<h4 style="margin:12px 0 4px">疫苗包（' + packs.length + '）</h4>';
    if (!packs.length) html += '<div class="tb-tip">还没有已安装的疫苗包；可在下方导入疫苗卡或 .xlv 疫苗包。</div>';
    html += packs.map(function (p) { return vacPackCard(p, guest); }).join('');

    // 疫苗卡导入
    html += '<h4 style="margin:12px 0 4px">疫苗卡（单条 / 数组规则，.xlc / .json）</h4>' +
      '<textarea id="tb-vac-card-text" class="tb-pf-import" placeholder="粘贴疫苗卡 JSON，或选择本地 .xlc / .json 文件"></textarea>' +
      '<div class="tb-act-row">' +
        '<input type="file" id="tb-vac-card-file" accept=".xlc,.json" hidden>' +
        '<button type="button" class="btn ghost" data-tb-act="vac-card-file">选择本地文件</button>' +
        '<button type="button" class="btn ghost" data-tb-act="vac-card-preview">预览</button>' +
        '<button type="button" class="btn ghost" data-tb-act="vac-card-confirm"' + (guest ? ' disabled' : '') + '>确认导入</button>' +
        '<button type="button" class="btn ghost" data-tb-act="vac-card-export" data-fmt="xlc">导出 .xlc</button>' +
        '<button type="button" class="btn ghost" data-tb-act="vac-card-export" data-fmt="json">导出 JSON</button>' +
        '<button type="button" class="btn ghost" data-tb-act="vac-card-copy">复制疫苗卡</button>' +
      '</div><div id="tb-vac-card-result"></div>';

    // .xlv 疫苗包
    html += '<h4 style="margin:12px 0 4px">.xlv 疫苗包</h4>' +
      '<div class="tb-tip">选择本地 .xlv 文件：先校验并预览，确认后再导入；不会自动启用。</div>' +
      '<div class="tb-act-row">' +
        '<input type="file" id="tb-vac-pack-file" accept=".xlv" hidden>' +
        '<button type="button" class="btn ghost" data-tb-act="vac-pack-file">选择 .xlv 文件</button>' +
        '<button type="button" class="btn ghost" data-tb-act="vac-pack-validate">校验</button>' +
        '<button type="button" class="btn ghost" data-tb-act="vac-pack-preview">导入预览</button>' +
        '<button type="button" class="btn" data-tb-act="vac-pack-confirm"' + (guest ? ' disabled' : '') + '>确认导入</button>' +
      '</div><div id="tb-vac-pack-result"></div>';

    // 疫苗箱
    const w = v.watch || {};
    html += '<h4 style="margin:12px 0 4px">疫苗箱（本地文件夹，只预览不自动导入）</h4>' +
      '<div class="tb-tip">默认关闭；仅扫描并校验本地文件夹内的 .xlv / 疫苗卡，确认后需手动导入，不会自动启用任何规则，不联网。</div>' +
      '<div class="tb-form-row"><label>目录</label><input type="text" id="tb-vac-watch-dir" value="' + escP(w.dir || '') + '" placeholder="留空使用默认疫苗箱目录" style="flex:1"></div>' +
      '<div class="tb-form-row"><label class="tb-mono"><input type="checkbox" id="tb-vac-watch-on"' + (w.enabled ? ' checked' : '') + (guest ? ' disabled' : '') + '> 开启疫苗箱扫描</label></div>' +
      '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="vac-watch-save"' + (guest ? ' disabled' : '') + '>保存目录与开关</button>' +
      '<button type="button" class="btn ghost" data-tb-act="vac-watch-scan">扫描疫苗箱</button></div>' +
      '<div id="tb-vac-watch-result"></div>';

    // 历史
    const hist = v.history || [];
    html += '<details class="tb-pf-adv" style="margin-top:12px"><summary>操作历史与回滚（' + hist.length + '）</summary>' +
      '<div id="tb-vac-history">' + (hist.length ? hist.map(function (h) {
        return '<div class="tb-row"><span class="tb-tag">' + fmtTime(h.ts) + '</span><div class="nm">' + escP(h.note || '') + '</div>' +
          '<button type="button" class="btn ghost" data-tb-act="vac-rollback" data-id="' + escP(h.history_id || h.id || '') + '"' + (guest ? ' disabled' : '') + '>回滚</button></div>';
      }).join('') : '<div class="tb-tip">暂无历史记录。</div>') + '</div></details>';

    body.innerHTML = html;
    renderVacWatchPending(v.pending || []);
  }

  function vacPackCard(p, guest) {
    const cats = p.categories || [];
    const ce = p.category_enabled || {};
    const catToggles = cats.map(function (c) {
      const on = ce[c] !== false;
      return '<label class="tb-mono"><input type="checkbox" data-tb-act="vac-cat-toggle" data-pid="' + escP(p.id) + '" data-cat="' + escP(c) + '"' + (on ? ' checked' : '') + (guest ? ' disabled' : '') + '> ' + escP(c) + '</label>';
    }).join('');
    const rules = (p.rules || []).map(function (r) {
      const ov = r.override || {};
      const disabled = ov.enabled === false;
      return '<div style="padding:6px 10px;border-bottom:1px solid var(--line);font-size:12.5px">' +
        '<div class="tb-pf-rule-head"><div class="nm">' + escP(r.name) + ' <span class="tb-chip">' + escP(r.category || '') + '</span>' +
        (r.paused ? '<span class="tb-badge err">已暂停</span>' : '') + (disabled ? '<span class="tb-badge err">已覆盖停用</span>' : '') +
        '<div class="tb-mono">' + escP(r.pattern) + ' · ' + escP(PURIFY_ACTION_LABEL[r.action] || r.action) + '</div></div>' +
        '<button type="button" class="btn ghost" data-tb-act="vac-rule-pause" data-pid="' + escP(p.id) + '" data-rid="' + escP(r.rule_id) + '" data-paused="' + (r.paused ? '0' : '1') + '"' + (guest ? ' disabled' : '') + '>' + (r.paused ? '恢复' : '暂停') + '</button>' +
        '<button type="button" class="btn ghost" data-tb-act="vac-rule-override" data-pid="' + escP(p.id) + '" data-rid="' + escP(r.rule_id) + '" data-en="' + (disabled ? '1' : '0') + '"' + (guest ? ' disabled' : '') + '>' + (disabled ? '启用' : '停用') + '</button></div></div>';
    }).join('');
    return '<div class="tb-pf-rule">' +
      '<div class="tb-pf-rule-head"><div class="nm"><strong>' + escP(p.name) + '</strong> <span class="tb-chip">v' + escP(p.version || '') + '</span> ' +
        '<span class="tb-chip">' + escP(p.source || '') + '</span> ' + (p.enabled ? '<span class="tb-badge on">已启用</span>' : '<span class="tb-badge">已禁用</span>') +
        ' <span class="tb-mono">' + (p.rules_count || 0) + ' 条规则</span></div>' +
      '<button type="button" class="btn ghost" data-tb-act="vac-pack-toggle" data-pid="' + escP(p.id) + '" data-en="' + (p.enabled ? '0' : '1') + '"' + (guest ? ' disabled' : '') + '>' + (p.enabled ? '停用' : '启用') + '</button>' +
      '<button type="button" class="btn ghost" data-tb-act="vac-pack-export" data-pid="' + escP(p.id) + '">导出 .xlv</button></div>' +
      (cats.length ? '<div class="tb-pf-cols">' + catToggles + '</div>' : '') +
      '<div>' + rules + '</div></div>';
  }

  async function vacSeedInstall() {
    if (isGuest()) { toastP('访客不能安装疫苗包'); return; }
    try {
      await postP('/api/vaccine/seed/install', { enable: false });
      toastP('种子包已安装（默认禁用）');
      loadVaccineState();
    } catch (e) { toastP('安装失败：' + errText(e)); }
  }
  async function vacPackToggle(pid, enable) {
    if (isGuest()) return;
    const ep = enable ? '/api/vaccine/pack/enable' : '/api/vaccine/pack/disable';
    try { await postP(ep, { pack_id: pid }); loadVaccineState(); }
    catch (e) { toastP('操作失败：' + errText(e)); }
  }
  async function vacCatToggle(pid, cat, enabled) {
    if (isGuest()) return;
    try { await postP('/api/vaccine/category/toggle', { pack_id: pid, category: cat, enabled: enabled }); loadVaccineState(); }
    catch (e) { toastP('分类开关失败：' + errText(e)); }
  }
  async function vacRulePause(pid, rid, paused) {
    if (isGuest()) return;
    try { await postP('/api/vaccine/rule/pause', { pack_id: pid, rule_id: rid, paused: !!paused }); loadVaccineState(); }
    catch (e) { toastP('规则暂停失败：' + errText(e)); }
  }
  async function vacRuleOverride(pid, rid, enabled) {
    if (isGuest()) return;
    try { await postP('/api/vaccine/rule/override', { pack_id: pid, rule_id: rid, enabled: !!enabled }); loadVaccineState(); }
    catch (e) { toastP('规则覆盖失败：' + errText(e)); }
  }
  async function vacPackExport(pid) {
    try {
      const r = await fetch('/api/vaccine/pack/export' + tbQs({ pack_id: pid }));
      if (!r.ok) { let j = {}; try { j = await r.json(); } catch (e) {} toastP(j.error || j.message || ('导出失败 HTTP ' + r.status)); return; }
      const blob = await r.blob();
      downloadBlob(blob, notesFileName(r.headers.get('Content-Disposition'), 'vaccine-' + pid + '.xlv'));
    } catch (e) { toastP('导出失败：' + errText(e)); }
  }

  function vacCardContent() {
    const ta = g$('#tb-vac-card-text');
    return ta ? ta.value : '';
  }
  async function vacCardPreview() {
    const content = vacCardContent().trim();
    if (!content) { toastP('请先粘贴或选择疫苗卡内容'); return; }
    TB.vacCardContent = content;
    try {
      const r = await postP('/api/vaccine/card/import', { content: content, apply: false });
      TB.vacCardPreview = r || {};
      renderVacCardPreview();
    } catch (e) { toastP('预览失败：' + errText(e)); }
  }
  async function vacCardConfirm() {
    if (isGuest()) { toastP('访客不能导入疫苗规则'); return; }
    const content = TB.vacCardContent || vacCardContent().trim();
    if (!content) { toastP('请先预览疫苗卡'); return; }
    try {
      const r = await postP('/api/vaccine/card/import', { content: content, apply: true });
      toastP('疫苗卡已导入：' + ((r.preview && r.preview.rule_count) || 0) + ' 条规则');
      loadVaccineState();
    } catch (e) { toastP('导入失败：' + errText(e)); }
  }
  function renderVacCardPreview() {
    const box = g$('#tb-vac-card-result'); if (!box) return;
    const pv = (TB.vacCardPreview && TB.vacCardPreview.preview) || {};
    const newR = pv.new_rules || [], conf = pv.conflicts || [], rej = pv.rejected || [], wl = pv.allowlist || [];
    box.innerHTML =
      '<div class="tb-row"><span class="tb-tag">新增</span><div class="nm">' + (newR.length ? newR.map(function (x) { return '<span class="tb-chip">' + escP(x) + '</span>'; }).join('') : '<span class="tb-mono">无</span>') + '</div></div>' +
      '<div class="tb-row"><span class="tb-tag">冲突</span><div class="nm">' + (conf.length ? conf.map(function (c) { return '<span class="tb-chip">' + escP(c.name || c.pattern) + '</span>'; }).join('') : '<span class="tb-mono">无</span>') + '</div></div>' +
      (rej.length ? '<div class="tb-row"><span class="tb-tag">未通过</span><div class="nm">' + rej.map(function (x) { return escP(x.error || x); }).join('；') + '</div></div>' : '') +
      (wl.length ? '<div class="tb-row"><span class="tb-tag">白名单</span><div class="nm">' + wl.map(function (x) { return '<span class="tb-chip">' + escP(x); }).join('') + '</div></div>' : '');
  }
  async function vacCardExport(fmt) {
    try {
      const r = await fetch('/api/vaccine/card' + tbQs({ format: fmt }));
      if (!r.ok) { let j = {}; try { j = await r.json(); } catch (e) {} toastP(j.error || j.message || ('导出失败 HTTP ' + r.status)); return; }
      const blob = await r.blob();
      downloadBlob(blob, notesFileName(r.headers.get('Content-Disposition'), 'vaccine-card.' + fmt));
    } catch (e) { toastP('导出失败：' + errText(e)); }
  }
  async function vacCardCopy() {
    try {
      const r = await fetch('/api/vaccine/card?format=json');
      const txt = await r.text();
      await copyText(txt);
    } catch (e) { toastP('复制失败：' + errText(e)); }
  }

  function vacPackFile(input) {
    const f = input && input.files && input.files[0];
    if (!f) return;
    const reader = new FileReader();
    reader.onload = function () { TB.vacPackB64 = String(reader.result || ''); toastP('已读取文件：' + f.name); };
    reader.readAsDataURL(f);
  }
  async function vacPackValidate() {
    if (!TB.vacPackB64) { toastP('请先选择 .xlv 文件'); return; }
    try {
      const r = await postP('/api/vaccine/pack/validate', { content: TB.vacPackB64 });
      renderVacPackResult('校验报告', r.report || {}, r.ok);
      if (!r.ok) toastP(r.error || '校验未通过');
    } catch (e) { toastP('校验失败：' + errText(e)); }
  }
  async function vacPackPreview() {
    if (!TB.vacPackB64) { toastP('请先选择 .xlv 文件'); return; }
    try {
      const r = await postP('/api/vaccine/pack/import', { content: TB.vacPackB64, confirm: false });
      TB.vacPackPreview = r || {};
      renderVacPackResult('导入预览', r.preview || {}, r.ok);
    } catch (e) { toastP('预览失败：' + errText(e)); }
  }
  async function vacPackConfirm() {
    if (isGuest()) { toastP('访客不能导入疫苗包'); return; }
    if (!TB.vacPackB64) { toastP('请先选择 .xlv 文件'); return; }
    if (!window.confirm('确认导入该疫苗包？导入后默认禁用，需手动启用。')) return;
    try {
      const r = await postP('/api/vaccine/pack/import', { content: TB.vacPackB64, confirm: true });
      toastP('疫苗包已导入：' + ((r.preview && r.preview.rule_count) || 0) + ' 条规则');
      loadVaccineState();
    } catch (e) { toastP('导入失败：' + errText(e)); }
  }
  function renderVacPackResult(title, pv, ok) {
    const box = g$('#tb-vac-pack-result'); if (!box) return;
    const mf = pv.manifest || {};
    const newR = pv.new_rules || [], conf = pv.conflicts || [], dep = pv.deprecated_rules || [];
    box.innerHTML =
      '<div class="tb-row"><span class="tb-tag">' + escP(title) + '</span><div class="nm">' + (ok === false ? '<span class="tb-badge err">未通过</span>' : '<span class="tb-badge ok">通过</span>') + ' ' + escP(mf.name || '') + (mf.version ? ' v' + escP(mf.version) : '') + '</div></div>' +
      '<div class="tb-row"><span class="tb-tag">新增</span><div class="nm">' + (newR.length ? newR.map(function (x) { return '<span class="tb-chip">' + escP(x) + '</span>'; }).join('') : '<span class="tb-mono">无</span>') + '</div></div>' +
      '<div class="tb-row"><span class="tb-tag">冲突</span><div class="nm">' + (conf.length ? conf.map(function (c) { return '<span class="tb-chip">' + escP(c.name || c.pattern) + '</span>'; }).join('') : '<span class="tb-mono">无</span>') + '</div></div>' +
      (dep.length ? '<div class="tb-row"><span class="tb-tag">废弃</span><div class="nm">' + dep.map(function (x) { return '<span class="tb-chip">' + escP(x) + '</span>'; }).join('') + '</div></div>' : '') +
      (pv.rules_count ? '<div class="tb-row"><span class="tb-tag">规则数</span><div class="nm">' + pv.rules_count + '</div></div>' : '');
  }

  async function vacWatchSave() {
    if (isGuest()) { toastP('访客不能修改疫苗箱设置'); return; }
    const dir = (g$('#tb-vac-watch-dir') || {}).value || '';
    const on = (g$('#tb-vac-watch-on') || {}).checked;
    try { await postP('/api/vaccine/watch/config', { enabled: on, dir: dir }); toastP('疫苗箱设置已保存'); loadVaccineState(); }
    catch (e) { toastP('保存失败：' + errText(e)); }
  }
  async function vacWatchScan() {
    try {
      const r = await postP('/api/vaccine/watch/scan', {});
      renderVacWatchPending(r.pending || []);
      toastP(r.note || '扫描完成');
    } catch (e) { toastP('扫描失败：' + errText(e)); }
  }
  function renderVacWatchPending(pending) {
    const box = g$('#tb-vac-watch-result'); if (!box) return;
    if (!pending.length) { box.innerHTML = '<div class="tb-tip">疫苗箱内暂无可识别文件。</div>'; return; }
    box.innerHTML = pending.map(function (it) {
      const errs = (it.errors || []).map(function (x) { return escP(x); }).join('；');
      return '<div class="tb-row"><span class="tb-tag">' + escP(it.file || '') + '</span><div class="nm">' +
        '<span class="tb-chip">' + escP(it.kind || '?') + '</span> ' + (it.ok ? '<span class="tb-badge ok">校验通过</span>' : '<span class="tb-badge err">校验失败</span>') +
        ' · ' + (it.rules_count || 0) + ' 条规则' + (errs ? '<div class="tb-warn">' + errs + '</div>' : '') + '</div></div>';
    }).join('');
  }
  async function vacRollback(id) {
    if (!id) return;
    if (!window.confirm('回滚到该历史快照？仅替换本机疫苗规则，不改原书。')) return;
    try { await postP('/api/vaccine/rollback', { history_id: id }); toastP('已回滚'); loadVaccineState(); }
    catch (e) { toastP('回滚失败：' + errText(e)); }
  }

  function openHealthModal() {
    injectStyle();
    modalCardP('<div id="tb-health-body"><div class="v2-msg">正在读取体检报告…</div></div>', 'tb-health-card');
    loadHealth();
  }

  function openCfgModal() {
    injectStyle();
    modalCardP('<div id="tb-cfg-body"><div class="v2-msg">正在读取导入配置…</div></div>', 'tb-cfg-card');
    loadCfg();
  }

  function tbAct(act, el) {
    if (act === 'close') return tbClose();
    if (act === 'stella-refresh') return stellaLoad();
    if (act === 'stella-selfcheck') return stellaSelfcheck();
    if (act === 'stella-inspect') return stellaInspectRun();
    if (act === 'stella-clear') return stellaInspectClear();
    if (act === 'stella-filter-layer') return stellaFilterSet('layer', el && el.dataset ? el.dataset.layer : '');
    if (act === 'stella-filter-state') return stellaFilterSet('state', el && el.dataset ? el.dataset.state : '');
    if (act === 'stella-filter-reset') return stellaFilterReset();
    if (act === 'stella-inspect-book') return stellaInspectBookRun();
    if (act === 'stella-report') return stellaReport(el && el.dataset ? el.dataset.fmt : 'md');
    if (act === 'stella-goto') return stellaGotoCap(el);
    if (act === 'stella-reset') return stellaResetClick();
    if (act === 'stella-book-step') return stellaBookStep(el && el.dataset ? el.dataset.step : '1');
    if (act === 'stella-open-book') return stellaOpenBook(el && el.dataset ? el.dataset.mode : 'read');
    if (act === 'lan-refresh') return loadLan();
    if (act === 'pair') return pairAction();
    if (act === 'inbox-toggle') return inboxToggle();
    if (act === 'inbox-save') return inboxSaveDir();
    if (act === 'inbox-browse') return inboxBrowse();
    if (act === 'inbox-scan') return inboxScan();
    if (act === 'health-scan') return healthScan();
    if (act === 'repair-one') return repairOne(el.dataset.action, el.dataset.bid);
    if (act === 'repair-start') return startRepair();
    if (act === 'cfg-add') return cfgAddRule();
    if (act === 'cfg-del') return cfgDelRule(Number(el.dataset.i));
    if (act === 'cfg-save') return cfgSaveRules();
    if (act === 'cfg-preview') return cfgPreview();
    if (act === 'cfg-apply') return cfgApply();
    if (act === 'task-open') return loadTaskDetail(el.dataset.id);
    if (act === 'task-back') { TB.taskDetail = null; return renderTasksList(); }
    if (act === 'task-cancel') return taskCancel(el.dataset.id);
    if (act === 'task-retry') return taskRetry(el.dataset.id);
    if (act === 'task-clear') return taskClear();
    if (act === 'task-new') return taskNew(el.dataset.type);
    if (act === 'notes-preview') return notesPreview();
    if (act === 'notes-download') return notesDownload(el.dataset.fmt);
    if (act === 'multi-refresh') return multiRefresh();
    if (act === 'multi-guest') return multiEnsureGuest();
    if (act === 'multi-pair') return multiPair();
    if (act === 'pf-save') return pfSaveConfig();
    if (act === 'pf-add') return pfAddRule();
    if (act === 'pf-del') return pfDelRule(Number(el.dataset.i));
    if (act === 'pf-up') return pfMoveRule(Number(el.dataset.i), -1);
    if (act === 'pf-down') return pfMoveRule(Number(el.dataset.i), 1);
    if (act === 'pf-test') return pfTestRun();
    if (act === 'pf-book-save') return pfBookSave();
    if (act === 'pf-import') return pfImportRun();
    if (act === 'pf-import-file') return g$('#tb-pf-import-file') && g$('#tb-pf-import-file').click();
    if (act === 'pf-export') return pfExport(el.dataset.fmt);
    if (act === 'pf-cand-load') return pfCandsLoad();
    if (act === 'pf-cand-add') return pfCandAdd(Number(el.dataset.i));
    if (act === 'pf-moji') return pfMojiRun();
    if (act === 'pf-enc-load') return pfEncLoad();
    if (act === 'pf-enc-save') return pfEncSave(el.dataset.id);
    if (act === 'pf-epub') return pfExportEpub();
    if (act === 'pf-hitlog') return pfHitlogLoad();
    if (act === 'pf-history') return pfHistoryLoad();
    if (act === 'pf-rollback') return pfRollback(el.dataset.id);
    if (act === 'vac-seed-install') return vacSeedInstall();
    if (act === 'vac-pack-toggle') return vacPackToggle(el.dataset.pid, el.dataset.en === '1');
    if (act === 'vac-cat-toggle') return vacCatToggle(el.dataset.pid, el.dataset.cat, el.checked);
    if (act === 'vac-rule-pause') return vacRulePause(el.dataset.pid, el.dataset.rid, el.dataset.paused === '1');
    if (act === 'vac-rule-override') return vacRuleOverride(el.dataset.pid, el.dataset.rid, el.dataset.en === '1');
    if (act === 'vac-pack-export') return vacPackExport(el.dataset.pid);
    if (act === 'vac-card-file') return g$('#tb-vac-card-file') && g$('#tb-vac-card-file').click();
    if (act === 'vac-card-preview') return vacCardPreview();
    if (act === 'vac-card-confirm') return vacCardConfirm();
    if (act === 'vac-card-export') return vacCardExport(el.dataset.fmt);
    if (act === 'vac-card-copy') return vacCardCopy();
    if (act === 'vac-pack-file') return g$('#tb-vac-pack-file') && g$('#tb-vac-pack-file').click();
    if (act === 'vac-pack-validate') return vacPackValidate();
    if (act === 'vac-pack-preview') return vacPackPreview();
    if (act === 'vac-pack-confirm') return vacPackConfirm();
    if (act === 'vac-watch-save') return vacWatchSave();
    if (act === 'vac-watch-scan') return vacWatchScan();
    if (act === 'vac-rollback') return vacRollback(el.dataset.id);
    if (act === 'safety-refresh') return loadSafety();
    if (act === 'fam-primary') return famSetPrimary(el.dataset.fid, el.dataset.bid);
    if (act === 'fam-detach') return famDetach(el.dataset.fid, el.dataset.bid);
    if (act === 'fam-group') return famCreateGroup();
    if (act === 'undo-apply') return undoApply(el.dataset.source, el.dataset.id);
    if (act === 'bak-validate') return bakValidate();
    if (act === 'bak-restore') return bakRestore();
  }

  function openModal(which) {
    stopTasksTimer();
    // 第11波 v1.3：从 STELLA 切去别的面板时把工作现场存好（open=false），回来时不丢
    if (which !== 'stella' && (stellaOpen || stellaRestoreWanted)) {
      stellaOpen = false; stellaRestoreWanted = false;
      try { stellaSave(false); } catch (e) {}
    }
    if (which === 'stella') openStellaModal();
    else if (which === 'lan') openLanModal();
    else if (which === 'inbox') openInboxModal();
    else if (which === 'health') openHealthModal();
    else if (which === 'repair') openRepairModal();
    else if (which === 'cfg') openCfgModal();
    else if (which === 'tasks') openTasksModal();
    else if (which === 'notes') openNotesModal();
    else if (which === 'multi') openMultiModal();
    else if (which === 'purify') openPurifyModal();
    else if (which === 'vaccine') openVaccineModal();
    else if (which === 'safety') openSafetyModal();
  }

  document.addEventListener('click', function (e) {
    const open = e.target && e.target.closest ? e.target.closest('[data-tb-open]') : null;
    if (open) { e.preventDefault(); openModal(open.dataset.tbOpen); return; }
    const act = e.target && e.target.closest ? e.target.closest('[data-tb-act]') : null;
    if (act) { e.preventDefault(); tbAct(act.dataset.tbAct, act); return; }
    const pk = e.target && e.target.closest ? e.target.closest('[data-pf-pick]') : null;
    if (pk) { e.preventDefault(); pfPickAction(pk.dataset.pfPick); return; }
    const cp = e.target && e.target.closest ? e.target.closest('[data-tb-copy]') : null;
    if (cp) { e.preventDefault(); copyText(cp.dataset.tbCopy); return; }
  });

  document.addEventListener('keydown', function (e) {
    if (e.isComposing || e.keyCode === 229) return;
    if (g$('#tb-st-body')) {
      const t = e.target;
      const tag = t && t.tagName ? t.tagName : '';
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(tag) || !!(t && t.isContentEditable);
      if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey && !typing) {
        const q = g$('#tb-st-q');
        if (q) { e.preventDefault(); q.focus(); if (q.select) { try { q.select(); } catch (err) {} } return; }
      }
      if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key === 'Enter' && t && t.id === 'tb-st-text') {
        e.preventDefault();
        stellaInspectRun();
        return;
      }
    }
    if (e.key !== 'Enter') return;
    const t = e.target;
    if (t && t.id === 'tb-inbox-dir') { e.preventDefault(); inboxSaveDir(); }
  });

  document.addEventListener('change', function (e) {
    const t = e.target;
    if (t && t.id === 'tb-repair-scope') {
      const wrap = g$('#tb-repair-ids-wrap');
      if (wrap) wrap.hidden = t.value !== 'ids';
    }
    if (t && t.id === 'tb-notes-scope') notesScopeSync();
    if (t && t.id === 'tb-pf-import-file') pfImportFile(t);
    if (t && t.id === 'tb-pf-book-id') pfFillPerBook(t.value);
    if (t && t.id === 'tb-vac-card-file') {
      const f = t.files && t.files[0];
      if (!f) return;
      const reader = new FileReader();
      reader.onload = function () { const ta = g$('#tb-vac-card-text'); if (ta) ta.value = String(reader.result || ''); toastP('已读取文件：' + f.name); };
      reader.readAsText(f, 'utf-8');
    }
    if (t && t.id === 'tb-vac-pack-file') vacPackFile(t);
    if (t && t.id === 'tb-safety-undo-filter') { TB.undoFilter = t.value; renderSafety(); }
    if (t && t.id === 'tb-safety-bak-select') { TB.backupName = t.value; TB.backupCheck = null; renderSafety(); }
  });

  function pfFillPerBook(bid) {
    const pb = (TB.purify && TB.purify.per_book && TB.purify.per_book[bid]) || { paused: false, whitelist: [], extra_rules: [] };
    const p = g$('#tb-pf-paused'); if (p) p.checked = !!pb.paused;
    const w = g$('#tb-pf-book-wl'); if (w) w.value = (pb.whitelist || []).join('\n');
    const e = g$('#tb-pf-book-extra'); if (e) e.value = (pb.extra_rules || []).map(function (r) { return (r.match && r.match.pattern) || ''; }).join('\n');
  }

  function pfImportFile(input) {
    const f = input && input.files && input.files[0];
    if (!f) return;
    const reader = new FileReader();
    reader.onload = function () {
      const ta = g$('#tb-pf-import-text');
      if (ta) ta.value = String(reader.result || '');
      toastP('已读取文件：' + f.name);
    };
    reader.readAsText(f, 'utf-8');
  }

  /* ---------- 阅读器选中文字 → 净化快捷动作 ---------- */
  let pfPickMenu = null;
  function pfCurrentBookId() {
    try { if (typeof R !== 'undefined' && R && R.book) return R.book.id; } catch (e) {}
    return '';
  }
  function pfHidePick() { if (pfPickMenu) { pfPickMenu.remove(); pfPickMenu = null; } }

  function pfShowPick(text, x, y) {
    pfHidePick();
    const menu = document.createElement('div');
    menu.className = 'tb-pf-pick';
    menu.style.left = Math.max(8, Math.min(x, window.innerWidth - 320)) + 'px';
    menu.style.top = Math.max(8, y + 6) + 'px';
    menu.innerHTML =
      '<button type="button" class="btn ghost" data-pf-pick="word">屏蔽此词</button>' +
      '<button type="button" class="btn ghost" data-pf-pick="line">屏蔽此类行</button>' +
      '<button type="button" class="btn ghost" data-pf-pick="pause">本书临时关闭</button>';
    document.body.appendChild(menu);
    pfPickMenu = menu;
  }

  function pfReloadChapter() {
    try {
      if (typeof R === 'undefined' || !R) return;
      if (typeof gotoChapter === 'function' && R.idx != null) { gotoChapter(R.idx); return; }
      if (typeof loadChapter === 'function') loadChapter(R.idx, R.frac, false);
    } catch (e) {}
  }

  async function pfPickAddRule(kind, text) {
    if (isGuest()) { toastP('访客不能修改净化规则'); return; }
    let cfg;
    try { const r = await apiP('/api/purify/config'); cfg = (r && r.config) || r; } catch (e) { toastP(errText(e)); return; }
    cfg.rules = cfg.rules || [];
    const rule = pfDefaultRule();
    rule.id = pfNewId();
    rule.name = text.slice(0, 20);
    rule.match.type = kind === 'line' ? 'contains' : 'literal';
    rule.match.pattern = text;
    rule.action.type = kind === 'line' ? 'remove_line' : 'delete';
    cfg.rules.push(rule);
    const payload = {
      enabled: true, rules: cfg.rules, whitelist: cfg.whitelist || [],
      groups: cfg.groups || [], per_book: cfg.per_book || {},
      regex_confirmed: cfg.regex_confirmed || {}
    };
    try {
      const csrf = (typeof S !== 'undefined' && S.csrf) || '';
      let r = await fetch('/api/purify/config', { method: 'PUT',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(payload) });
      if (r.status === 405) r = await fetch('/api/purify/config', { method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(payload) });
      if (!r.ok) { let j = {}; try { j = await r.json(); } catch (e) {} throw new Error(j.message || j.error || ('HTTP ' + r.status)); }
      toastP(kind === 'line' ? '已加入「整行删除」规则并刷新本章' : '已加入屏蔽词规则并刷新本章');
      pfReloadChapter();
    } catch (e) { toastP('保存失败：' + errText(e)); }
  }

  async function pfPickPause() {
    const bid = pfCurrentBookId();
    if (!bid) { toastP('未识别当前书籍'); return; }
    try {
      await postP('/api/purify/book', { book_id: bid, paused: true });
      toastP('已对本书临时关闭净化');
    } catch (e) { toastP(errText(e)); }
  }

  async function pfPickAction(kind) {
    pfHidePick();
    if (kind === 'pause') return pfPickPause();
    let text = '';
    try { const sel = window.getSelection(); text = sel ? sel.toString().trim() : ''; } catch (e) {}
    if (!text) { toastP('未识别选中文字'); return; }
    await pfPickAddRule(kind, text);
  }

  document.addEventListener('mouseup', function (e) {
    const root = g$('#r-content');
    if (!root || !root.contains(e.target)) return;
    setTimeout(function () {
      let sel = null;
      try { sel = window.getSelection(); } catch (err) {}
      if (!sel || sel.isCollapsed) { pfHidePick(); return; }
      const text = sel.toString().trim();
      if (text.length < 2 || text.length > 64) { pfHidePick(); return; }
      const rect = sel.getRangeAt(0).getBoundingClientRect();
      pfShowPick(text, rect.left, rect.bottom);
    }, 120);
  });

  document.addEventListener('mousedown', function (e) {
    if (pfPickMenu && !pfPickMenu.contains(e.target)) pfHidePick();
  });

  /* ================= 第3波 数据安全面板 ================= */
  const UNDO_SRC_LABEL = {
    maint: '维护批次', meta: '批量元数据', calibre: 'Calibre 导入',
    merge: '合并成书', pipeline: '入库整理', quarantine: '隔离恢复', collections: '合集'
  };

  function fmtSizeP(n) {
    n = Number(n) || 0;
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
    if (n < 1024 * 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + ' MB';
    return (n / 1024 / 1024 / 1024).toFixed(2) + ' GB';
  }

  function openSafetyModal() {
    injectStyle();
    TB.safetyFamilies = null; TB.undoItems = null; TB.undoFilter = '';
    TB.backupList = null; TB.backupCheck = null; TB.backupRestore = null;
    modalCardP('<div id="tb-safety-body"><div class="v2-msg">正在读取数据安全信息…</div></div>', 'tb-safety-card');
    loadSafety();
  }

  async function loadSafety() {
    const body = g$('#tb-safety-body');
    if (!body) return;
    let famErr = null, undoErr = null, bakErr = null;
    const [fam, undo, bak] = await Promise.all([
      apiP('/api/versions/families').catch(function (e) { famErr = e; return null; }),
      apiP('/api/undo/list').catch(function (e) { undoErr = e; return null; }),
      apiP('/api/backups').catch(function (e) { bakErr = e; return null; })
    ]);
    TB.safetyFamilies = fam ? (fam.families || []) : [];
    TB.undoItems = undo ? (undo.items || []) : [];
    TB.backupList = bak || { full: [], db: [] };
    TB._safetyErrs = { fam: famErr, undo: undoErr, bak: bakErr };
    renderSafety();
  }

  function safetyGuestWarn() { return isGuest() ? '访客账号只能阅读，不能修改' : ''; }

  function renderSafety() {
    const body = g$('#tb-safety-body');
    if (!body) return;
    const guest = isGuest();
    const errs = TB._safetyErrs || {};

    let html = '<h3>数据安全</h3>' +
      '<div class="v2-msg">版本族归并、统一撤销中心、备份校验与恢复；访客只读，写操作需管理员账号。</div>';

    /* ---------- 版本族 ---------- */
    html += '<details open><summary>版本族（同作品多版本归并）</summary>';
    if (errs.fam) {
      html += '<div class="tb-warn">读取版本族失败：' + escP(errText(errs.fam)) + '</div>';
    } else if (!TB.safetyFamilies.length) {
      html += '<div class="tb-tip">书库中还没有归并到一起的同作品多版本；可在下方输入书名与多个书籍编号手动建组。移出成员只删本地分组记录，不删除书库副本。</div>';
    } else {
      html += TB.safetyFamilies.map(famRender).join('');
    }
    // 手动建组
    html += '<details><summary>手动建组（至少 2 本书）</summary>' +
      '<div class="tb-form-row"><label>组名</label><input type="text" id="tb-safety-fam-title" placeholder="留空则取第一本书名"></div>' +
      '<textarea id="tb-safety-fam-bids" class="tb-pf-import" placeholder="书籍编号，逗号或换行分隔，至少 2 本"></textarea>' +
      '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="fam-group"' + (guest ? ' disabled' : '') + '>建组</button></div>' +
      '</details>';
    html += '</details>';

    /* ---------- 撤销中心 ---------- */
    html += '<details><summary>统一撤销中心</summary>';
    html += '<div class="tb-tip">只撤销记录内保存的前值 / 快照，不还原被覆盖或已删除的原文件；撤销需管理员账号。</div>';
    if (errs.undo) {
      html += '<div class="tb-warn">读取撤销记录失败：' + escP(errText(errs.undo)) + '</div>';
    } else {
      const sources = [];
      (TB.undoItems || []).forEach(function (x) { if (x.source && sources.indexOf(x.source) < 0) sources.push(x.source); });
      html += '<div class="tb-form-row"><label>来源</label><select id="tb-safety-undo-filter" class="tb-select">' +
        '<option value="">全部来源</option>' +
        sources.map(function (s) { return '<option value="' + escP(s) + '"' + (TB.undoFilter === s ? ' selected' : '') + '>' + escP(UNDO_SRC_LABEL[s] || s) + '</option>'; }).join('') +
        '</select></div>';
      const filtered = (TB.undoItems || []).filter(function (x) { return !TB.undoFilter || x.source === TB.undoFilter; });
      if (!filtered.length) {
        html += '<div class="tb-tip">暂无符合条件的可撤销记录。</div>';
      } else {
        html += '<div class="tb-box">' + filtered.map(undoRow).join('') + '</div>';
      }
    }
    html += '</details>';

    /* ---------- 备份校验 / 恢复 ---------- */
    html += '<details><summary>备份校验 / 恢复增强</summary>';
    if (errs.bak) {
      html += '<div class="tb-warn">读取备份列表失败：' + escP(errText(errs.bak)) + '</div>';
    } else {
      const full = (TB.backupList && TB.backupList.full) || [];
      const sel = TB.backupName || (full[0] && full[0].name) || '';
      html += '<div class="tb-tip">备份存放在本机默认备份目录；恢复前会自动打快照，失败自动回滚，不动原书；可重建缓存会在恢复后清理。</div>' +
        '<div class="tb-form-row"><label>备份文件</label><select id="tb-safety-bak-select" class="tb-select">' +
        (full.length ? full.map(function (b) {
          return '<option value="' + escP(b.name) + '"' + (sel === b.name ? ' selected' : '') + '>' +
            escP(b.name) + '（' + fmtSizeP(b.size) + ' · ' + escP(b.mtime_str || '') + '）' + (b.daily ? ' · 每日自动' : '') + '</option>';
        }).join('') : '<option value="">暂无备份</option>') +
        '</select></div>' +
        '<div class="tb-act-row">' +
        '<button type="button" class="btn ghost" data-tb-act="bak-validate"' + (guest || !full.length ? ' disabled' : '') + '>校验备份</button>' +
        '<button type="button" class="btn ghost" data-tb-act="bak-restore"' + (guest || !full.length || !(TB.backupCheck && TB.backupCheck.ok) ? ' disabled' : '') + '>校验通过后恢复</button>' +
        '<button type="button" class="btn ghost" data-tb-act="safety-refresh">刷新</button>' +
        '</div>';
      html += bakCheckRender();
      html += bakRestoreRender();
    }
    html += '</details>';

    html += '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>';
    body.innerHTML = html;
  }

  function famRender(f) {
    const guest = isGuest();
    const members = (f.members || []).map(function (m) {
      const det = '<button type="button" class="btn ghost" data-tb-act="fam-detach" data-fid="' + escP(f.id) + '" data-bid="' + escP(m.bid) + '"' + (guest ? ' disabled' : '') + '>移出</button>';
      const prim = m.is_primary ? '<span class="tb-badge on">主版本</span>' :
        '<button type="button" class="btn ghost" data-tb-act="fam-primary" data-fid="' + escP(f.id) + '" data-bid="' + escP(m.bid) + '"' + (guest ? ' disabled' : '') + '>设为主版本</button>';
      return '<div class="tb-row">' +
        '<span class="tb-tag">' + escP(m.bid) + '</span>' +
        '<div class="nm">' + escP(m.title || '未命名') + (m.author ? ' · ' + escP(m.author) : '') +
          ' <span class="tb-chip">' + escP(m.ext || '—') + '</span> <span class="tb-meta">' + fmtSizeP(m.size) + '</span>' +
          (m.missing ? ' <span class="tb-badge err">缺失</span>' : '') +
        '</div>' + prim + det + '</div>';
    }).join('');
    return '<div class="tb-box"><div class="tb-row"><div class="nm"><b>《' + escP(f.title || '未命名') + '》</b>' +
      (f.author ? ' · ' + escP(f.author) : '') + ' <span class="tb-badge">' + (f.auto ? '自动族' : '手动组') + '</span></div></div>' +
      members + '</div>';
  }

  function undoRow(x) {
    const guest = isGuest();
    const label = escP(x.label || UNDO_SRC_LABEL[x.source] || x.source || '记录');
    const src = '<span class="tb-chip">' + escP(UNDO_SRC_LABEL[x.source] || x.source || '') + '</span>';
    const time = '<span class="tb-meta">' + fmtTime(x.at) + '</span>';
    const count = x.count ? ' · ' + x.count + ' 项' : '';
    let action;
    if (x.can_undo) {
      action = '<button type="button" class="btn ghost" data-tb-act="undo-apply" data-source="' + escP(x.source) + '" data-id="' + escP(x.id) + '"' + (guest ? ' disabled' : '') + '>撤销</button>';
    } else {
      action = '<span class="tb-badge">不可撤销</span>';
    }
    return '<div class="tb-row"><span class="tb-tag">' + time + '</span>' +
      '<div class="nm">' + label + count + ' ' + src + '</div>' + action + '</div>';
  }

  function bakCheckRender() {
    const c = TB.backupCheck;
    if (!c) return '<div id="tb-safety-bak-check"></div>';
    let html = '<div id="tb-safety-bak-check">';
    if (c.error) {
      html += '<div class="tb-warn">校验未通过：' + escP(c.error) + '</div>';
    } else if (c.ok) {
      html += '<div class="tb-ok">校验通过：' + escP(c.name || '') + '</div>';
    }
    const k = c.checks || {};
    const schema = k.schema || {};
    const rows = [
      ['压缩包完整性', k.zip_integrity || '—'],
      ['清单 manifest', k.manifest || '—'],
      ['数据结构', '备份 v' + (schema.backup == null ? '—' : schema.backup) + ' / 当前 v' + (schema.current == null ? '—' : schema.current) + (schema.compatible ? ' · 兼容' : ' · 不兼容')],
      ['SQLite 完整性', k.sqlite_integrity || '—'],
      ['必需表', k.tables || '—'],
      ['配置文件', k.config || '—'],
      ['书库条目数', k.books_count == null ? '—' : String(k.books_count)]
    ];
    html += '<table class="tb-table"><tbody>' + rows.map(function (r) {
      const ok = /^ok$|^true$|兼容/.test(String(r[1]));
      return '<tr><th>' + escP(r[0]) + '</th><td>' + (ok ? '<span class="tb-badge ok">' + escP(r[1]) + '</span>' : escP(r[1])) + '</td></tr>';
    }).join('') + '</tbody></table>';
    (c.warnings || []).forEach(function (w) { html += '<div class="tb-warn">提示：' + escP(w) + '</div>'; });
    if (c.rebuildable_caches && c.rebuildable_caches.length) {
      html += '<div class="tb-tip">恢复后将清理并可重建的缓存：' + c.rebuildable_caches.map(escP).join('、') + '</div>';
    }
    html += '</div>';
    return html;
  }

  function bakRestoreRender() {
    const r = TB.backupRestore;
    if (!r) return '<div id="tb-safety-bak-restore"></div>';
    let html = '<div id="tb-safety-bak-restore">';
    if (r.ok) {
      html += '<div class="tb-ok">' + escP(r.message || '已从备份恢复，请刷新页面') + '</div>';
      if (r.snapshot) html += '<div class="tb-tip">恢复前自动快照：' + escP(r.snapshot) + '（如需回退可从该快照恢复）。</div>';
      if (r.rebuildable && r.rebuildable.length) html += '<div class="tb-tip">已清理可重建缓存：' + r.rebuildable.map(escP).join('、') + '。</div>';
    } else {
      html += '<div class="tb-warn">恢复失败：' + escP(r.error || r.message || '未知错误') + '</div>';
      if (r.snapshot) html += '<div class="tb-tip">涉及快照：' + escP(r.snapshot) + '。</div>';
    }
    html += '</div>';
    return html;
  }

  async function famSetPrimary(fid, bid) {
    if (isGuest()) { toastP(safetyGuestWarn()); return; }
    try {
      await postP('/api/versions/set_primary', { family_id: fid, bid: bid });
      toastP('主版本已设置');
      const fam = await apiP('/api/versions/families').catch(function () { return null; });
      TB.safetyFamilies = fam ? (fam.families || []) : [];
      renderSafety();
    } catch (e) { toastP('设置主版本失败：' + ((e && (e.error || e.message)) || errText(e))); }
  }

  async function famDetach(fid, bid) {
    if (isGuest()) { toastP(safetyGuestWarn()); return; }
    if (!confirm('将该书从版本族移出？只会删除本地分组记录，不会删除书库中的副本。')) return;
    try {
      await postP('/api/versions/detach', { family_id: fid, bid: bid });
      toastP('已移出版本族');
      const fam = await apiP('/api/versions/families').catch(function () { return null; });
      TB.safetyFamilies = fam ? (fam.families || []) : [];
      renderSafety();
    } catch (e) { toastP('移出失败：' + ((e && (e.error || e.message)) || errText(e))); }
  }

  async function famCreateGroup() {
    if (isGuest()) { toastP(safetyGuestWarn()); return; }
    const title = (g$('#tb-safety-fam-title') || {}).value || '';
    const raw = (g$('#tb-safety-fam-bids') || {}).value || '';
    const bids = [];
    String(raw).split(/[,，\n\s]+/).forEach(function (x) { x = x.trim(); if (x && bids.indexOf(x) < 0) bids.push(x); });
    if (bids.length < 2) { toastP('手动组至少需要收录 2 本书'); return; }
    try {
      const r = await postP('/api/versions/group', { title: title.trim(), bids: bids });
      toastP('已建组《' + (r.title || '') + '》');
      const fam = await apiP('/api/versions/families').catch(function () { return null; });
      TB.safetyFamilies = fam ? (fam.families || []) : [];
      renderSafety();
    } catch (e) { toastP('建组失败：' + ((e && (e.error || e.message)) || errText(e))); }
  }

  async function undoApply(source, id) {
    if (isGuest()) { toastP(safetyGuestWarn()); return; }
    if (!confirm('撤销该操作？只还原记录内保存的前值 / 快照，不会还原被覆盖或已删除的原文件。')) return;
    try {
      const r = await postP('/api/undo/apply', { source: source, id: id });
      toastP((r && r.message) || '撤销完成');
      const undo = await apiP('/api/undo/list').catch(function () { return null; });
      TB.undoItems = undo ? (undo.items || []) : [];
      renderSafety();
    } catch (e) { toastP('撤销失败：' + ((e && (e.error || e.message)) || errText(e))); }
  }

  async function bakValidate() {
    const sel = g$('#tb-safety-bak-select');
    const name = sel ? sel.value : '';
    if (!name) { toastP('请先选择备份文件'); return; }
    TB.backupCheck = null; TB.backupRestore = null;
    renderSafety();
    try {
      TB.backupCheck = await postP('/api/backup/validate', { name: name });
    } catch (e) {
      TB.backupCheck = { ok: false, name: name, error: (e && (e.error || e.message)) || errText(e), checks: {}, warnings: [] };
    }
    renderSafety();
  }

  async function bakRestore() {
    const sel = g$('#tb-safety-bak-select');
    const name = sel ? sel.value : '';
    if (!name) { toastP('请先选择备份文件'); return; }
    const c = TB.backupCheck || {};
    const warns = (c.warnings || []).join('\n· ');
    if (!confirm('用备份「' + name + '」覆盖当前书库数据？\n· 恢复前会自动打快照，失败自动回滚\n· 可重建缓存会在恢复后清理' + (warns ? '\n· 提示：' + warns : ''))) return;
    TB.backupRestore = null;
    try {
      TB.backupRestore = await postP('/api/backup/restore', { name: name });
      toastP(TB.backupRestore.message || '已从备份恢复，请刷新页面');
    } catch (e) {
      TB.backupRestore = { ok: false, error: (e && (e.error || e.message)) || errText(e), snapshot: (e && e.snapshot) || '' };
    }
    renderSafety();
  }

  /* ================= 第8波：星流引擎 · STELLA ================= */
  /* 第10波 v1.2：能力直达映射（只登记已核实落点的工具箱面板，未接入的不画假按钮） */
  const STELLA_GOTO = {
    "purify": [{ panel: "purify", label: "净化与防乱码" }],
    "vaccine": [{ panel: "vaccine", label: "本地疫苗" }],
    "maint": [{ panel: "health", label: "书库体检" }, { panel: "repair", label: "批量修复" },
      { panel: "tasks", label: "任务中心" }, { panel: "cfg", label: "导入配置" }],
    "exports": [{ panel: "notes", label: "书摘导出" }],
    "undo": [{ panel: "safety", label: "数据安全 · 撤销中心" }],
    "backupx": [{ panel: "safety", label: "数据安全 · 备份校验与恢复" }],
    "versions": [{ panel: "safety", label: "数据安全 · 版本族" }],
    "auth": [{ panel: "multi", label: "局域网多设备 · 访客账号" }],
    "inbox": [{ panel: "inbox", label: "投递箱" }],
    "multidevice": [{ panel: "multi", label: "局域网多设备" }]
  };

  /* 第11波 v1.3：自由流 —— 工作现场在当前标签页内保留（仅 sessionStorage，本机、关标签页即清，零外发） */
  const STELLA_WS_KEY = 'shuge_stella_ws_v1';
  const STELLA_TEXT_KEEP = 20000;   // 超过 2 万字符的草稿只留在内存，不写入 sessionStorage
  const STELLA_CACHE_MAX = 20;      // 本次会话最多记住 20 本书的体检结果
  let stellaLoadSeq = 0, stellaTextSeq = 0, stellaBookSeq = 0, stellaSelfSeq = 0;
  let stellaOpen = false;           // 当前展示的是否是 STELLA 面板
  let stellaRestoreWanted = false;  // 刷新页面后是否自动回到 STELLA
  let stellaNeedsRestore = true;    // 本次页面加载是否还需要从 sessionStorage 取回现场
  let stellaResetArmed = false;
  let stellaResetTimer = null;
  let stellaSaveTimer = null;

  function stellaOwnerKey() {
    try {
      const s = window.S;
      if (s && s.auth && s.auth.share_mode) {
        const u = s.auth.user || {};
        return 'user-' + String(u.id || u.name || u.username || 'guest');
      }
    } catch (e) {}
    return 'local';
  }
  function stellaWsKey() { return STELLA_WS_KEY + ':' + stellaOwnerKey(); }

  function stellaWsSnapshot(openFlag) {
    const text = String(TB.stellaText || '');
    return {
      v: 1, open: !!openFlag,
      q: TB.stellaQuery || '', layer: TB.stellaLayer || '', state: TB.stellaState || '',
      bookId: TB.stellaBookId || '', bookFilter: TB.stellaBookFilter || '',
      bookJump: TB.stellaBookJump || null,
      bookInspect: TB.stellaBookInspect || null,
      inspect: TB.stellaInspect || null,
      text: text.length <= STELLA_TEXT_KEEP ? text : '',
      cache: TB.stellaBookCache || {},
      report: TB.stellaReport || null,
      selfcheck: TB.stellaSelf || null
    };
  }

  function stellaSave(openFlag) {
    try {
      if (typeof openFlag === 'boolean') stellaOpen = openFlag;
      const snap = stellaWsSnapshot(stellaOpen);
      let raw = JSON.stringify(snap);
      if (raw.length > 900000) {
        // 现场太大时只舍弃体检缓存，草稿与筛选照常保留（不静默改草稿）
        snap.cache = {};
        raw = JSON.stringify(snap);
      }
      sessionStorage.setItem(stellaWsKey(), raw);
    } catch (e) { /* 隐私模式 / 配额满：不影响当前面板继续使用 */ }
  }

  function stellaSaveSoon() {
    if (stellaSaveTimer) clearTimeout(stellaSaveTimer);
    stellaSaveTimer = setTimeout(function () { stellaSaveTimer = null; stellaSave(); }, 180);
  }

  function stellaRestoreWorkspace() {
    stellaNeedsRestore = false;
    try {
      const raw = sessionStorage.getItem(stellaWsKey());
      if (!raw) return;
      const s = JSON.parse(raw);
      if (!s || s.v !== 1) return;
      if (typeof s.q === 'string') TB.stellaQuery = s.q;
      if (typeof s.layer === 'string') TB.stellaLayer = s.layer;
      if (typeof s.state === 'string') TB.stellaState = s.state;
      if (typeof s.bookId === 'string') TB.stellaBookId = s.bookId;
      if (typeof s.bookFilter === 'string') TB.stellaBookFilter = s.bookFilter;
      if (s.bookJump && typeof s.bookJump === 'object' && s.bookJump.id) TB.stellaBookJump = s.bookJump;
      if (s.bookInspect && typeof s.bookInspect === 'object') TB.stellaBookInspect = s.bookInspect;
      if (s.inspect && typeof s.inspect === 'object') TB.stellaInspect = s.inspect;
      if (typeof s.text === 'string') TB.stellaText = s.text;
      if (s.cache && typeof s.cache === 'object' && !Array.isArray(s.cache)) {
        const out = {};
        Object.keys(s.cache).slice(-STELLA_CACHE_MAX).forEach(function (k) {
          if (s.cache[k] && typeof s.cache[k] === 'object') out[k] = s.cache[k];
        });
        TB.stellaBookCache = out;
      }
      if (s.report && typeof s.report === 'object') TB.stellaReport = s.report;
      if (s.selfcheck && typeof s.selfcheck === 'object') TB.stellaSelf = s.selfcheck;
      if (TB.stellaBookInspect && TB.stellaBookId && TB.stellaBookCache && !TB.stellaBookCache[TB.stellaBookId]) {
        TB.stellaBookCache[TB.stellaBookId] = TB.stellaBookInspect;
      }
      stellaRestoreWanted = !!s.open;
    } catch (e) { /* 数据损坏就当作首次打开，不影响使用 */ }
  }

  function stellaBadge(state, text) {
    const cls = state === 'ready' ? 'ok' : (state === 'degraded' ? 'warn' : 'err');
    return '<span class="tb-badge ' + cls + '">' + escP(text || state || '') + '</span>';
  }

  function stellaFocusKey(el) {
    if (!el || !el.getAttribute) return '';
    if (el.id) return '#' + el.id;
    const act = el.getAttribute('data-tb-act');
    if (act) {
      const cap = el.getAttribute('data-cap');
      if (cap) {
        return '[data-tb-act="' + act + '"][data-cap="' + cap + '"]' +
          (el.getAttribute('data-panel') ? '[data-panel="' + el.getAttribute('data-panel') + '"]' : '');
      }
      return '[data-tb-act="' + act + '"]';
    }
    return '';
  }

  function openStellaModal(book) {
    injectStyle();
    if (stellaNeedsRestore) stellaRestoreWorkspace();
    stellaRestoreWanted = false;
    const bid = book && book.id ? String(book.id) : '';
    if (bid) {
      TB.stellaBookId = bid;
      TB.stellaBookJump = { id: bid, title: book.title || '', author: book.author || '', format: book.format || '' };
      if (TB.stellaBookCache && TB.stellaBookCache[bid]) {
        TB.stellaBookInspect = TB.stellaBookCache[bid];
        TB.stellaAutoInspect = false;
      } else {
        TB.stellaBookInspect = null;
        TB.stellaAutoInspect = true;
      }
    }
    const had = !!TB.stella;
    modalCardP(had ? '<div id="tb-st-body"></div>' :
      '<div id="tb-st-body"><div class="v2-msg">正在读取星流引擎总成…</div></div>', 'tb-st-card');
    stellaOpen = true; // modalCardP 内会先通知 onOtherModal，所以必须在它之后置位
    if (had) renderStella();
    stellaSave();
    stellaLoad();
  }

  async function stellaLoad() {
    const body0 = g$('#tb-st-body');
    if (!body0) return;
    const cur = g$('#tb-st-text');
    if (cur) TB.stellaText = cur.value || '';
    const seq = ++stellaLoadSeq;
    body0.setAttribute('data-stella-busy', '1');
    let res;
    try {
      res = await Promise.all([
        apiP('/api/engine'),
        apiP('/api/engine/books').catch(function () { return null; })
      ]);
    } catch (e) {
      if (seq !== stellaLoadSeq) return;
      TB.stellaErr = errText(e);
      if (!g$('#tb-st-body')) { stellaSave(); return; }
      if (TB.stella) {
        renderStella();
        const br = g$('#tb-st-body'); if (br) br.removeAttribute('data-stella-busy');
        toastP('刷新引擎状态失败，先显示上次实测：' + TB.stellaErr);
      } else {
        const bb = g$('#tb-st-body');
        if (bb) {
          bb.removeAttribute('data-stella-busy');
          bb.innerHTML = '<div class="tb-warn">读取星流引擎总成失败：' + escP(TB.stellaErr) + '</div>' +
            '<div class="tb-act-row"><button type="button" class="btn" data-tb-act="stella-refresh">重试</button>' +
            '<button type="button" class="btn ghost" data-tb-act="close">关闭</button></div>';
        }
      }
      stellaSave();
      return;
    }
    if (seq !== stellaLoadSeq) return;
    TB.stella = res[0] || {};
    if (res[1]) TB.stellaBooks = res[1];
    TB.stellaErr = '';
    if (!g$('#tb-st-body')) { stellaSave(); return; }
    renderStella();
    const b2 = g$('#tb-st-body'); if (b2) b2.removeAttribute('data-stella-busy');
    // 首次打开 / 快捷入口进入时把焦点放到能力检索框，键盘用户可直接打字或按 Tab
    try {
      const ae = document.activeElement;
      const bb2 = g$('#tb-st-body');
      if (bb2 && (!ae || !bb2.contains(ae))) {
        const q = g$('#tb-st-q');
        if (q) q.focus({ preventScroll: true });
      }
    } catch (e) {}
    stellaSave();
    if (TB.stellaAutoInspect) {
      TB.stellaAutoInspect = false;
      stellaInspectBookRun();
    }
  }

  /* 第10波 v1.2：面板内能力直达（只跳转到已核实落点的工具箱面板） */
  function stellaGotoCap(el) {
    const p = el && el.dataset ? String(el.dataset.panel || '') : '';
    if (!p) return;
    if (p === 'stella') { openModal('stella'); return; }
    openModal(p);
  }

  /* ---- 第9波：目录检索（关键词 / 舱 / 状态）---- */
  function stellaTokens() {
    const q = String(TB.stellaQuery || '').trim().toLowerCase();
    return q ? q.split(/\s+/).filter(Boolean) : [];
  }

  function stellaFilterState() {
    const layers = (TB.stella && TB.stella.layers) || [];
    const tokens = stellaTokens();
    const lf = TB.stellaLayer || '';
    const st = TB.stellaState || '';
    const rows = [];
    let matched = 0;
    layers.forEach(function (ly) {
      if (lf && ly.id !== lf) return;
      const caps = (ly.capabilities || []).filter(function (c) {
        if (st && c.state !== st) return false;
        if (!tokens.length) return true;
        const hay = [c.id, c.name, c.name_en, c.summary, c.entry, c.detail, c.state_text,
          (c.modules || []).join(' '), ly.name, ly.name_en, ly.badge].join(' ').toLowerCase();
        return tokens.every(function (t) { return hay.indexOf(t) >= 0; });
      });
      if (!caps.length) return;
      rows.push({ ly: ly, caps: caps });
      matched += caps.length;
    });
    return {
      rows: rows, matched: matched,
      total: (TB.stella && TB.stella.summary && TB.stella.summary.capabilities) || 30,
      layerCount: layers.length,
      q: String(TB.stellaQuery || '').trim(),
      layer: lf, state: st,
      active: !!(tokens.length || lf || st)
    };
  }

  function stellaMatchText() {
    const f = stellaFilterState();
    if (!f.active) return '共 ' + f.total + ' 项能力 · ' + f.layerCount + ' 个舱';
    let s = '匹配 ' + f.matched + ' / ' + f.total + ' 项能力';
    const bits = [];
    if (f.q) bits.push('关键词「' + f.q + '」');
    if (f.layer) bits.push('舱=' + f.layer);
    if (f.state) bits.push('状态=' + f.state);
    if (bits.length) s += '（' + bits.join(' · ') + '）';
    if (!f.matched) s += ' · 没有命中，可点「清除筛选」恢复全部';
    return s;
  }

  function stellaLayerChipsInner() {
    const layers = (TB.stella && TB.stella.layers) || [];
    let h = '<button type="button" class="tb-chip' + (!TB.stellaLayer ? ' on' : '') +
      '" data-tb-act="stella-filter-layer" data-layer="">全部舱</button>';
    layers.forEach(function (ly) {
      h += '<button type="button" class="tb-chip' + (TB.stellaLayer === ly.id ? ' on' : '') +
        '" data-tb-act="stella-filter-layer" data-layer="' + escP(ly.id || '') + '">' +
        escP((ly.badge || '') + ' ' + (ly.name || '')) + '</button>';
    });
    return h;
  }

  function stellaStateChipsInner() {
    const sm = (TB.stella && TB.stella.summary) || {};
    const items = [
      ['', '全部状态', sm.capabilities || 0], ['ready', '就绪', sm.ready || 0],
      ['degraded', '部分可用', sm.degraded || 0], ['unavailable', '不可用', sm.unavailable || 0]
    ];
    let h = '';
    items.forEach(function (it) {
      h += '<button type="button" class="tb-chip' + (TB.stellaState === it[0] ? ' on' : '') +
        '" data-tb-act="stella-filter-state" data-state="' + escP(it[0]) + '">' +
        escP(it[1]) + ' ' + escP(String(it[2])) + '</button>';
    });
    return h;
  }

  function stellaLayersInner() {
    const f = stellaFilterState();
    if (!f.rows.length) {
      return '<div class="v2-msg">没有匹配的能力。试试换个关键词，或点下方按钮清除筛选。</div>' +
        '<div class="tb-act-row"><button type="button" class="btn ghost" data-tb-act="stella-filter-reset">清除筛选</button></div>';
    }
    let h = '';
    f.rows.forEach(function (row) {
      const ly = row.ly, caps = row.caps;
      const cnt = { ready: 0, degraded: 0, unavailable: 0 };
      caps.forEach(function (c) { cnt[c.state] = (cnt[c.state] || 0) + 1; });
      h += '<details class="tb-st-layer" open>' +
        '<summary><span class="tb-st-badge">' + escP(ly.badge || '') + '</span>' + escP(ly.name || '') +
        ' <span class="tb-st-cap-en">' + escP(ly.name_en || '') + '</span> ' +
        '<span class="tb-badge ok">就绪 ' + escP(String(cnt.ready || 0)) + '</span>' +
        (cnt.degraded ? ' <span class="tb-badge warn">部分 ' + escP(String(cnt.degraded)) + '</span>' : '') +
        (cnt.unavailable ? ' <span class="tb-badge err">缺失 ' + escP(String(cnt.unavailable)) + '</span>' : '') +
        '</summary>' +
        '<div class="tb-tip">' + escP(ly.summary || '') + '</div>';
      caps.forEach(function (c) {
        const jm = STELLA_GOTO[c.id] || [];
        h += '<div class="tb-st-cap">' +
          '<div class="tb-st-cap-h"><span class="tb-st-cap-n">' + escP(c.name || '') + '</span>' +
          '<span class="tb-st-cap-en">' + escP(c.name_en || '') + '</span>' +
          stellaBadge(c.state, c.state_text) + '</div>' +
          '<div class="tb-st-cap-d">' + escP(c.detail || '') + '</div>' +
          '<div class="tb-st-cap-s">' + escP(c.summary || '') + '</div>' +
          (jm.length ? '<div class="tb-st-jumps">' + jm.map(function (t) {
            return '<button type="button" class="tb-st-jump" data-tb-act="stella-goto" data-cap="' +
              escP(c.id || '') + '" data-panel="' + escP(t.panel) + '" title="跳转到工具箱对应面板">直达 · ' +
              escP(t.label) + ' →</button>';
          }).join('') + '</div>' : '') +
          '</div>';
      });
      h += '</details>';
    });
    return h;
  }

  function stellaApplyFilter() {
    const ae = document.activeElement;
    let chipFocus = null;
    if (ae && ae.closest) {
      if (ae.closest('#tb-st-layer-chips')) {
        chipFocus = ['#tb-st-layer-chips', Array.prototype.indexOf.call(document.querySelectorAll('#tb-st-layer-chips .tb-chip'), ae)];
      } else if (ae.closest('#tb-st-state-chips')) {
        chipFocus = ['#tb-st-state-chips', Array.prototype.indexOf.call(document.querySelectorAll('#tb-st-state-chips .tb-chip'), ae)];
      }
    }
    const f = stellaFilterState();
    const lay = g$('#tb-st-layers'); if (lay) lay.innerHTML = stellaLayersInner();
    const m = g$('#tb-st-match'); if (m) m.textContent = stellaMatchText();
    const lc = g$('#tb-st-layer-chips'); if (lc) lc.innerHTML = stellaLayerChipsInner();
    const sc = g$('#tb-st-state-chips'); if (sc) sc.innerHTML = stellaStateChipsInner();
    const rst = g$('#tb-st-filter-reset'); if (rst) rst.style.display = f.active ? '' : 'none';
    if (chipFocus && chipFocus[1] >= 0) {
      const list = document.querySelectorAll(chipFocus[0] + ' .tb-chip');
      if (list[chipFocus[1]]) { try { list[chipFocus[1]].focus(); } catch (e) {} }
    }
  }

  function stellaFilterSet(kind, val) {
    const v = String(val || '');
    if (kind === 'layer') TB.stellaLayer = (TB.stellaLayer === v) ? '' : v;
    else if (kind === 'state') TB.stellaState = (TB.stellaState === v) ? '' : v;
    stellaApplyFilter();
    stellaSave();
  }

  function stellaFilterReset() {
    TB.stellaQuery = ''; TB.stellaLayer = ''; TB.stellaState = '';
    const q = g$('#tb-st-q'); if (q) q.value = '';
    stellaApplyFilter();
    stellaSave();
  }

  /* ---- 第11波 v1.3：选书更自由（筛选 / 选择即体检 / 上一本下一本 / 结果记忆）---- */
  function stellaBookFilterTokens() {
    const q = String(TB.stellaBookFilter || '').trim().toLowerCase();
    return q ? q.split(/\s+/).filter(Boolean) : [];
  }
  function stellaBookHay(b) {
    return [b.id, b.title, b.author, b.format].join(' ').toLowerCase();
  }
  function stellaBookMatched() {
    const all = (TB.stellaBooks && TB.stellaBooks.books) || [];
    const tokens = stellaBookFilterTokens();
    if (!tokens.length) return all.slice();
    return all.filter(function (b) {
      const hay = stellaBookHay(b);
      return tokens.every(function (t) { return hay.indexOf(t) >= 0; });
    });
  }
  function stellaBookCacheCount() { return Object.keys(TB.stellaBookCache || {}).length; }
  function stellaBookLabel(b, extra) {
    let label = (b.title || b.id || '') + (b.author ? ' · ' + b.author : '') +
      ' [' + String(b.format || '').toUpperCase() + ']';
    if (TB.stellaBookCache && TB.stellaBookCache[b.id]) label += ' · 已体检';
    if (extra) label += extra;
    return label;
  }
  function stellaCachePut(bid, r) {
    if (!bid || !r) return;
    if (!TB.stellaBookCache || typeof TB.stellaBookCache !== 'object') TB.stellaBookCache = {};
    if (TB.stellaBookCache[bid]) delete TB.stellaBookCache[bid];
    TB.stellaBookCache[bid] = r;
    const keys = Object.keys(TB.stellaBookCache);
    while (keys.length > STELLA_CACHE_MAX) { delete TB.stellaBookCache[keys.shift()]; }
  }

  function stellaBookOptionsInner() {
    const bk = TB.stellaBooks;
    const all = (bk && bk.books) || [];
    const tokens = stellaBookFilterTokens();
    const matched = stellaBookMatched();
    const jb = TB.stellaBookJump;
    const cur = TB.stellaBookId || '';
    const shown = {};
    let h = '';
    // 正在看的书被筛选排除时，仍保留一条「当前」选项，不把手上的书丢掉
    if (tokens.length && cur && !matched.some(function (b) { return b.id === cur; })) {
      let cb = all.find(function (b) { return b.id === cur; });
      if (!cb && jb && jb.id === cur) cb = { id: jb.id, title: jb.title, author: jb.author, format: jb.format };
      if (!cb && TB.stellaBookInspect && TB.stellaBookInspect.input && TB.stellaBookInspect.input.book) {
        cb = TB.stellaBookInspect.input.book;
      }
      if (cb) {
        h += '<option value="' + escP(cb.id) + '" selected>' + escP('当前：' + stellaBookLabel(cb, '')) + '</option>';
        shown[cb.id] = 1;
      }
    }
    if (jb && jb.id && !all.some(function (b) { return b.id === jb.id; }) && !shown[jb.id]) {
      h += '<option value="' + escP(jb.id) + '"' + (cur === jb.id ? ' selected' : '') + '>' +
        escP(stellaBookLabel(jb, '（来自书籍详情）')) + '</option>';
      shown[jb.id] = 1;
    }
    matched.forEach(function (b) {
      if (shown[b.id]) return;
      h += '<option value="' + escP(b.id || '') + '"' + (cur === b.id ? ' selected' : '') + '>' +
        escP(stellaBookLabel(b, '')) + '</option>';
      shown[b.id] = 1;
    });
    let head;
    if (tokens.length) {
      head = matched.length ? ('筛选结果 ' + matched.length + ' 本（回车直接体检第一本）') : '没有匹配的书，换个关键词或清空筛选';
    } else {
      head = (all.length || (jb && jb.id)) ? '选择一本书…' : '暂无可体检的书籍';
    }
    return '<option value="">' + escP(head) + '</option>' + h;
  }

  function stellaBookMetaText() {
    const bk = TB.stellaBooks;
    const tokens = stellaBookFilterTokens();
    const matched = bk ? stellaBookMatched().length : 0;
    const cacheN = stellaBookCacheCount();
    if (!bk) return '可体检书籍清单暂不可用（刷新状态可重试）。';
    const n = (bk.books || []).length;
    let s = '书库共 ' + String(bk.total_books || 0) + ' 本，可用于总成体检的文字类书籍 ' +
      String(bk.total_inspectable || 0) + ' 本';
    if (bk.truncated) s += '（当前列出前 ' + String(n) + ' 本）';
    if (tokens.length) s += ' · 当前筛选命中 ' + String(matched) + ' 本';
    if (cacheN) s += ' · 本次已体检 ' + String(cacheN) + ' 本（带「已体检」标记，选中即回看）';
    return s + '。';
  }

  function stellaRefreshBookSelect() {
    const sel = g$('#tb-st-book'); if (!sel) return;
    sel.innerHTML = stellaBookOptionsInner();
    const cur = TB.stellaBookId || '';
    sel.value = cur;
    if (sel.value !== cur) sel.value = '';
    const m = g$('#tb-st-book-meta'); if (m) m.textContent = stellaBookMetaText();
  }

  function stellaPickBook(bid, opts) {
    bid = String(bid || '');
    if (!bid) return;
    opts = opts || {};
    TB.stellaBookId = bid;
    stellaBookSeq++;
    const sel = g$('#tb-st-book');
    if (sel && sel.value !== bid) sel.value = bid;
    const cached = TB.stellaBookCache && TB.stellaBookCache[bid];
    const out = g$('#tb-st-book-out');
    if (cached) {
      TB.stellaBookInspect = cached;
      if (out) out.innerHTML = stellaInspectInner(cached);
      const btn = g$('#tb-st-book-run'); if (btn) { btn.disabled = false; btn.textContent = '体检这本书'; }
      stellaRefreshBookSelect();
      stellaSave();
      if (opts.toast) toastP('已回看上次体检结果（只读）');
      return;
    }
    TB.stellaBookInspect = null;
    if (out) out.innerHTML = opts.inspect ? '<div class="v2-msg">星流引擎正在读书体检…</div>' : '';
    stellaRefreshBookSelect();
    stellaSave();
    if (opts.inspect) stellaInspectBookRun();
  }

  function stellaBookStep(step) {
    const dir = Number(step) < 0 ? -1 : 1;
    const all = (TB.stellaBooks && TB.stellaBooks.books) || [];
    if (!all.length) { toastP('暂无可体检的书籍'); return; }
    const tokens = stellaBookFilterTokens();
    const pool = tokens.length ? stellaBookMatched() : all;
    if (!pool.length) { toastP('当前筛选没有匹配的书，清空筛选后再翻'); return; }
    if (pool.length === 1) {
      if (pool[0].id === TB.stellaBookId) { toastP(tokens.length ? '筛选结果只有这一本' : '书库里只有这一本可体检的书'); return; }
      stellaPickBook(pool[0].id, { inspect: true });
      return;
    }
    let idx = -1;
    for (let i = 0; i < pool.length; i++) if (pool[i].id === TB.stellaBookId) { idx = i; break; }
    const ni = idx < 0 ? (dir > 0 ? 0 : pool.length - 1) : (idx + dir + pool.length) % pool.length;
    stellaPickBook(pool[ni].id, { inspect: true });
  }

  function stellaBookFilterEnter() {
    const tokens = stellaBookFilterTokens();
    const all = (TB.stellaBooks && TB.stellaBooks.books) || [];
    if (!all.length) { toastP('暂无可体检的书籍'); return; }
    const matched = tokens.length ? stellaBookMatched() : all;
    if (!matched.length) { toastP('没有匹配的书，换个关键词或清空筛选'); return; }
    stellaPickBook(matched[0].id, { inspect: true });
  }

  /* ---- 第9波：书籍一键体检 / 总成报告 ---- */
  function stellaReportText() {
    const r = TB.stellaReport;
    if (!r) return '';
    return '上次导出：' + (r.filename || '') + '（' + String(r.bytes || 0) + ' 字节，格式 ' + (r.format || 'md') + '）';
  }

  async function stellaReport(fmt) {
    fmt = (fmt === 'json') ? 'json' : 'md';
    const btn = g$('#tb-st-report-btn');
    const btnj = g$('#tb-st-report-json-btn');
    if (btn) btn.disabled = true;
    if (btnj) btnj.disabled = true;
    try {
      const r = await apiP('/api/engine/report?format=' + fmt);
      if (!r || !r.content) throw new Error('报告内容为空');
      const mime = r.mime || (fmt === 'json' ? 'application/json;charset=utf-8' : 'text/markdown;charset=utf-8');
      const blob = new Blob([r.content], { type: mime });
      const obj = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = obj; a.download = r.filename || ('stella-report.' + fmt);
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(obj); }, 1500);
      TB.stellaReport = { filename: r.filename || '', bytes: r.bytes || 0, format: r.format || fmt };
      stellaSave();
      const m2 = g$('#tb-st-report');
      if (m2) m2.textContent = stellaReportText();
      toastP('已导出 ' + (r.filename || '报告') + '（' + String(r.bytes || 0) + ' 字节）');
    } catch (e) {
      const m2 = g$('#tb-st-report');
      if (m2) m2.textContent = '导出失败：' + errText(e);
      toastP('导出失败：' + errText(e));
    }
    const b2 = g$('#tb-st-report-btn');
    if (b2) b2.disabled = false;
    const bj = g$('#tb-st-report-json-btn');
    if (bj) bj.disabled = false;
  }

  function stellaSelfInner() {
    const r = TB.stellaSelf;
    if (!r) return '';
    const sm = r.summary || {};
    const v = sm.verdict || '';
    const vcls = v === 'ok' ? 'ok' : (v === 'warn' ? 'warn' : 'err');
    let h = '<div class="tb-st-title" style="font-size:13px">引擎自检 <span class="tb-badge ' + vcls + '">' + escP(sm.verdict_text || '') + '</span>' +
      ' <span class="tb-st-cap-en">通过 ' + escP(String(sm.ok || 0)) + ' · 留意 ' + escP(String(sm.warn || 0)) +
      ' · 异常 ' + escP(String(sm.fail || 0)) + ' · 跳过 ' + escP(String(sm.skip || 0)) + '</span></div>';
    (r.checks || []).forEach(function (ck) {
      const lv = ck.level || 'ok';
      const lcls = lv === 'ok' ? 'ok' : (lv === 'warn' ? 'warn' : (lv === 'fail' ? 'err' : ''));
      const ltxt = { ok: '通过', warn: '留意', fail: '异常', skip: '跳过' }[lv] || lv;
      h += '<div class="tb-st-chk"><span class="tb-badge ' + lcls + '">' + escP(ltxt) + '</span>' +
        '<span style="min-width:96px;font-weight:600">' + escP(ck.name || '') + '</span>' +
        '<span style="flex:1;min-width:180px;color:var(--tx2)">' + escP(ck.detail || '') + '</span></div>';
    });
    return h;
  }

  function renderStella() {
    const body = g$('#tb-st-body');
    if (!body) return;
    const card = body.closest ? body.closest('.v2-card') : null;
    const keepScroll = card ? card.scrollTop : 0;
    let keepFocus = '', keepSelStart = null, keepSelEnd = null;
    const ae = document.activeElement;
    if (ae && body.contains(ae)) {
      keepFocus = stellaFocusKey(ae);
      if (typeof ae.selectionStart === 'number') { keepSelStart = ae.selectionStart; keepSelEnd = ae.selectionEnd; }
    }
    const info = (TB.stella && TB.stella.engine) || {};
    const sm = (TB.stella && TB.stella.summary) || {};
    let h = '';
    h += '<div class="tb-st-title">星流引擎 · STELLA <span class="tb-badge on">v' + escP(info.version || '') + '</span>' +
      (info.app_version ? ' <span class="tb-badge">星流书阁 ' + escP(info.app_version) + '</span>' : '') + '</div>' +
      '<div class="tb-tip">' + escP(info.tagline || '') + '</div>' +
      '<div class="tb-tip">' + escP(info.boundary || '') + '</div>';
    h += '<div class="tb-st-keys">快捷键：按 <b>/</b> 检索能力 · <b>Ctrl+Enter</b> 体检粘贴文本 · <b>Ctrl+Shift+E</b> 随时打开 / 收起 STELLA · <b>Esc</b> 关闭</div>';
    if (TB.stellaErr) {
      h += '<div class="tb-warn">上次刷新没有成功，当前显示的是上次实测：' + escP(TB.stellaErr) + '</div>';
    }
    h += '<div class="tb-st-kv">' +
      '<div><b>' + escP(String(sm.capabilities || 0)) + '</b><span>核心能力 · ' + escP(String(sm.layers || 0)) + ' 个舱</span></div>' +
      '<div><b>' + escP(String(sm.ready || 0)) + '</b><span>就绪</span></div>' +
      '<div><b>' + escP(String(sm.degraded || 0)) + '</b><span>部分可用</span></div>' +
      '<div><b>' + escP(String(sm.unavailable || 0)) + '</b><span>不可用</span></div>' +
      '</div>';
    h += '<div class="tb-act-row">' +
      '<button type="button" class="btn" data-tb-act="stella-refresh" id="tb-st-refresh-btn">刷新状态</button>' +
      '<button type="button" class="btn" data-tb-act="stella-selfcheck" id="tb-st-selfcheck-btn">运行引擎自检</button>' +
      '<button type="button" class="btn" data-tb-act="stella-report" id="tb-st-report-btn">导出总成报告（Markdown）</button>' +
      '<button type="button" class="btn ghost" data-tb-act="stella-report" data-fmt="json" id="tb-st-report-json-btn">导出 JSON</button>' +
      '<button type="button" class="btn ghost tb-st-reset-btn' + (stellaResetArmed ? ' armed' : '') + '" data-tb-act="stella-reset" id="tb-st-reset-btn" title="清空筛选、选书、草稿与本次体检缓存；不改动书库">' +
      (stellaResetArmed ? '再点一次确认重置' : '重置面板') + '</button>' +
      '</div>';
    h += '<div id="tb-st-report" class="tb-st-report-msg">' + escP(stellaReportText()) + '</div>';
    h += '<div id="tb-st-self">' + stellaSelfInner() + '</div>';
    h += '<div class="tb-st-filter">' +
      '<input id="tb-st-q" class="tb-st-q" type="search" autocomplete="off" aria-label="检索星流引擎能力" placeholder="检索能力：名称 / 英文名 / 模块 / 说明 / 入口（空格分隔多个词）">' +
      '<div class="tb-st-chips" id="tb-st-layer-chips">' + stellaLayerChipsInner() + '</div>' +
      '<div class="tb-st-chips" id="tb-st-state-chips">' + stellaStateChipsInner() + '</div>' +
      '<div id="tb-st-match" class="tb-st-match">' + escP(stellaMatchText()) + '</div>' +
      '<div class="tb-act-row" style="margin:2px 0 0"><button type="button" class="btn ghost" data-tb-act="stella-filter-reset" id="tb-st-filter-reset" style="' +
      (stellaFilterState().active ? '' : 'display:none') + '">清除筛选</button></div>' +
      '</div>';
    h += '<div class="tb-st-layers" id="tb-st-layers">' + stellaLayersInner() + '</div>';
    h += '<h4 style="margin-top:12px">书籍一键体检（只读）</h4>' +
      '<div class="tb-tip">从书库里选一本文字类书籍（TXT / EPUB / FB2 / DOCX 等），星流引擎只读提取正文后体检；最多体检前 12 万字符并如实显示原文长度，不改原书、不写进度与批注。选择即体检，也可筛选书名后按回车；每次结果会记到本次会话里，选中可直接回看。</div>' +
      '<input id="tb-st-book-filter" class="tb-st-q tb-st-bq" type="search" autocomplete="off" aria-label="筛选可体检书籍" placeholder="筛选书单：书名 / 作者 / 格式（空格分隔多个词，回车直接体检第一本）" value="' + escP(TB.stellaBookFilter || '') + '">' +
      '<div class="tb-act-row">' +
      '<button type="button" class="btn ghost tb-st-step" data-tb-act="stella-book-step" data-step="-1" id="tb-st-prev-btn" title="切换到筛选结果里的上一本并自动体检（首尾循环）">‹ 上一本</button>' +
      '<select id="tb-st-book" class="tb-st-sel" aria-label="选择要体检的书籍">' + stellaBookOptionsInner() + '</select>' +
      '<button type="button" class="btn" data-tb-act="stella-inspect-book" id="tb-st-book-run">体检这本书</button>' +
      '<button type="button" class="btn ghost tb-st-step" data-tb-act="stella-book-step" data-step="1" id="tb-st-next-btn" title="切换到筛选结果里的下一本并自动体检（首尾循环）">下一本 ›</button>' +
      '</div>' +
      '<div class="tb-st-book-meta" id="tb-st-book-meta">' + escP(stellaBookMetaText()) + '</div>' +
      '<div id="tb-st-book-out">' + stellaInspectInner(TB.stellaBookInspect) + '</div>';
    h += '<h4 style="margin-top:12px">总成体检（粘贴文本 · 只读）</h4>' +
      '<div class="tb-tip">粘贴一段正文，星流引擎把编码诊断、不可见字符、净化试算、乱码修复预览与 TXT 排版诊所串成一条只读管线；不改原文、不写书库。按 Ctrl+Enter 可直接体检。</div>' +
      '<textarea id="tb-st-text" class="tb-st-ta" placeholder="把要体检的文本粘贴到这里…（Ctrl+Enter 直接体检）"></textarea>' +
      '<div class="tb-act-row"><button type="button" class="btn gold" data-tb-act="stella-inspect" id="tb-st-run">开始体检</button>' +
      '<button type="button" class="btn ghost" data-tb-act="stella-clear" id="tb-st-clear-btn">清空结果</button></div>' +
      '<div id="tb-st-inspect">' + stellaInspectInner(TB.stellaInspect) + '</div>';
    body.innerHTML = h;
    const ta = g$('#tb-st-text');
    if (ta && TB.stellaText) ta.value = TB.stellaText;
    const q = g$('#tb-st-q');
    if (q) {
      q.value = TB.stellaQuery || '';
      q.addEventListener('input', function () { TB.stellaQuery = q.value || ''; stellaApplyFilter(); stellaSaveSoon(); });
    }
    const bf = g$('#tb-st-book-filter');
    if (bf) {
      bf.addEventListener('input', function () { TB.stellaBookFilter = bf.value || ''; stellaRefreshBookSelect(); stellaSaveSoon(); });
      bf.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); stellaBookFilterEnter(); }
      });
    }
    const sel = g$('#tb-st-book');
    if (sel) {
      if (TB.stellaBookId) sel.value = TB.stellaBookId;
      sel.addEventListener('change', function () {
        const v = sel.value || '';
        if (!v) {
          TB.stellaBookId = ''; stellaBookSeq++; TB.stellaBookInspect = null;
          const o = g$('#tb-st-book-out'); if (o) o.innerHTML = '';
          stellaSave(); return;
        }
        stellaPickBook(v, { inspect: true });
      });
    }
    if (card) card.scrollTop = keepScroll;
    if (keepFocus) {
      let el2 = null;
      try { el2 = g$(keepFocus); } catch (e) {}
      if (el2 && body.contains(el2)) {
        try { el2.focus({ preventScroll: true }); } catch (e) { try { el2.focus(); } catch (e2) {} }
        if (keepSelStart != null && el2.setSelectionRange) {
          try { el2.setSelectionRange(keepSelStart, keepSelEnd == null ? keepSelStart : keepSelEnd); } catch (e3) {}
        }
      }
    }
  }

  /* 第11波 v1.3：体检结果之后给一条「下一步」——只通往已核实落点的入口，不画假按钮 */
  function stellaIsGuest() {
    try {
      const s = (typeof S !== 'undefined') ? S : window.S;
      return !!(s && s.auth && s.auth.share_mode && s.auth.user && s.auth.user.role === 'guest');
    } catch (e) { return false; }
  }

  function stellaNextHtml(r) {
    if (!r || !r.ok) return '';
    const inp = r.input || {}, enc = r.encoding || {}, inv = r.invisible || {}, pf = r.purify || {};
    const mj = r.mojibake || {}, cl = r.clinic || {}, ch = cl.changes || {};
    const bk = inp.book || null;
    const issues = [];
    let cleanNeed = false, clinicNeed = false;
    const moji = enc.mojibake || {};
    if (enc.level === 'warn' || Number(moji.count || 0) > 0 || enc.kind === 'mojibake') {
      issues.push('编码诊断需留意'); cleanNeed = true;
    }
    if (Number(inv.removed_total || 0) > 0) {
      issues.push('可清理 ' + String(inv.removed_total) + ' 个不可见字符'); cleanNeed = true;
    }
    if (pf.changed || Number(pf.hits_total || 0) > 0) {
      issues.push('净化命中 ' + String(pf.hits_total || 0) + ' 处'); cleanNeed = true;
    }
    if (mj.changed) { issues.push('乱码修复有候选'); cleanNeed = true; }
    if (cl.changed) {
      clinicNeed = true;
      const n = Number(ch.glued || 0) + Number(ch.hardwrap || 0) + Number(ch.repeat_headers || 0) +
        Number(ch.blank_lines || 0) + Number(ch.ads || 0);
      issues.push('TXT 排版可优化' + (n > 0 ? ' ' + String(n) + ' 处' : ''));
    }
    let h = '<div class="tb-st-next">';
    if (issues.length) {
      h += '<div class="tb-st-next-t">下一步参考：' + escP(issues.join(' · ')) + '（体检只读，原文未改）</div>';
    } else {
      h += '<div class="tb-st-next-ok">没有发现需要处理的问题，可以放心继续。</div>';
    }
    let btns = '';
    if (bk) {
      btns += '<button type="button" class="btn' + (issues.length ? ' ghost' : ' gold') + '" data-tb-act="stella-open-book" data-mode="read">打开这本书 →</button>';
      const fmt = String(bk.format || '').toLowerCase();
      if (clinicNeed && fmt === 'txt' && !stellaIsGuest()) {
        btns += '<button type="button" class="btn' + (cleanNeed ? ' ghost' : '') + '" data-tb-act="stella-open-book" data-mode="detail">去书籍详情用排版诊所 →</button>';
      } else {
        btns += '<button type="button" class="btn ghost" data-tb-act="stella-open-book" data-mode="detail">查看书籍详情</button>';
      }
    }
    if (cleanNeed) {
      btns += '<button type="button" class="btn gold" data-tb-act="stella-goto" data-panel="purify">去净化与防乱码 →</button>';
    } else if (!bk && issues.length) {
      btns += '<span class="tb-tip" style="margin:0">粘贴文本的排版预览就在上方；想把处理后的结果存成文件，可到书库选一本 TXT 书用排版诊所。</span>';
    }
    h += '<div class="tb-st-next-btns">' + btns + '</div></div>';
    return h;
  }

  function stellaInspectInner(r) {
    r = r || TB.stellaInspect;
    if (!r) return '';
    const inp = r.input || {}, enc = r.encoding || {}, inv = r.invisible || {}, pf = r.purify || {};
    const mj = r.mojibake || {}, cl = r.clinic || {}, tx = r.text || {};
    const ch = cl.changes || {};
    const bk = inp.book || null;
    let h = '';
    if (bk) {
      h += '<div class="tb-tip">书籍：《' + escP(bk.title || bk.id || '') + '》' +
        (bk.author ? ' · ' + escP(bk.author) : '') +
        ' · ' + escP(String(bk.format || '').toUpperCase()) +
        ' · 原文 ' + escP(String(bk.source_chars || 0)) + ' 字符（只读提取，不改原书）</div>';
    }
    (r.warnings || []).forEach(function (w) { h += '<div class="tb-warn">' + escP(w) + '</div>'; });
    h += '<div class="tb-st-kv">' +
      '<div><b>' + escP(String(tx.chars || 0)) + '</b><span>字符 · ' + escP(String(tx.paragraphs || 0)) + ' 段 · ' + escP(String(tx.cjk || 0)) + ' 汉字</span></div>' +
      '<div><b>' + escP(String(inv.removed_total || 0)) + '</b><span>不可见字符可清理（保护 ' + escP(String(inv.kept_total || 0)) + '）</span></div>' +
      '<div><b>' + escP(String(pf.hits_total || 0)) + '</b><span>净化命中（' + (pf.active ? '规则已启用' : '净化未启用') + '）</span></div>' +
      '<div><b>' + escP(String(ch.glued || 0)) + '</b><span>诊所：粘连标题（重复页眉 ' + escP(String(ch.repeat_headers || 0)) + '）</span></div>' +
      '</div>';
    const encTag = enc.level === 'warn' ? '需留意' : '正常';
    h += '<div class="tb-st-chk"><span class="tb-tag">编码诊断</span><span style="flex:1;min-width:180px">' +
      escP(encTag + ' · ' + (enc.kind || 'ok') + (enc.message ? ' · ' + enc.message : '')) + '</span></div>';
    h += '<div class="tb-st-chk"><span class="tb-tag">不可见字符</span><span style="flex:1;min-width:180px">' +
      escP(inv.changed ? ('可清理 ' + String(inv.removed_total || 0) + ' 个，脚本保护保留 ' + String(inv.kept_total || 0) + ' 个') : '未发现需要清理的不可见字符') + '</span></div>';
    let pfLine;
    if (!pf.active) pfLine = '净化开关未开启或当前书已暂停（原文不变）' + (pf.rules_hash ? '；规则集指纹 ' + String(pf.rules_hash).slice(0, 8) : '');
    else if (!pf.changed) pfLine = '规则已启用（' + String(pf.rules || 0) + ' 条生效），未命中';
    else {
      const hs = (pf.hits || []).slice(0, 4).map(function (x) { return (x.name || x.rule_id || '规则') + '×' + String(x.count || 0); }).join('、');
      pfLine = '命中 ' + String(pf.hits_total || 0) + ' 处（' + hs + '）';
    }
    h += '<div class="tb-st-chk"><span class="tb-tag">净化试算</span><span style="flex:1;min-width:180px">' + escP(pfLine) + '</span></div>';
    h += '<div class="tb-st-chk"><span class="tb-tag">乱码修复</span><span style="flex:1;min-width:180px">' +
      escP(mj.changed ? '找到高置信候选（仅预览，不改原文）' : '未发现高置信候选，保留原文') + '</span></div>';
    const clLine = cl.changed
      ? ('发现：粘连 ' + String(ch.glued || 0) + ' · 重复页眉 ' + String(ch.repeat_headers || 0) + ' · 空行压缩 ' + String(ch.blank_lines || 0) + ' · 广告行 ' + String(ch.ads || 0) + '（仅预览）')
      : '未发现可修复的 TXT 结构问题';
    h += '<div class="tb-st-chk"><span class="tb-tag">TXT 诊所</span><span style="flex:1;min-width:180px">' + escP(clLine) + '</span></div>';
    if (pf.changed && pf.preview) {
      h += '<div class="tb-tip">净化试算预览' + (pf.preview_truncated ? '（已截断）' : '') + '：</div>' +
        '<div class="tb-st-prev">' + escP(pf.preview) + '</div>';
    }
    if (cl.changed && cl.preview) {
      h += '<div class="tb-tip">排版诊所预览' + (cl.preview_truncated ? '（已截断）' : '') + '：</div>' +
        '<div class="tb-st-prev">' + escP(cl.preview) + '</div>';
    }
    if (inp.truncated) {
      h += '<div class="tb-tip">输入 ' + escP(String(inp.chars || 0)) + ' 字符，实际体检前 ' + escP(String(inp.inspected_chars || 0)) + ' 字符。</div>';
    }
    h += stellaNextHtml(r);
    return h;
  }

  function stellaOpenBook(mode) {
    const bid = TB.stellaBookId || '';
    if (!bid) { toastP('请先选择一本书'); return; }
    stellaOpen = false;
    stellaRestoreWanted = false;
    stellaSave(false);
    if (typeof window.closeModal === 'function') { try { window.closeModal(); } catch (e) {} }
    if (mode === 'detail') {
      if (typeof window.openDetail === 'function') window.openDetail(bid);
      else toastP('书籍详情暂时打不开，请从书架进入');
      return;
    }
    if (typeof window.openReader === 'function') window.openReader(bid);
    else toastP('阅读器暂时打不开，请从书架打开这本书');
  }

  async function stellaSelfcheck() {
    const seq = ++stellaSelfSeq;
    const box = g$('#tb-st-self');
    if (box) box.innerHTML = '<div class="v2-msg">星流引擎正在自检…</div>';
    try {
      const r = await apiP('/api/engine/selfcheck');
      if (seq !== stellaSelfSeq) return;
      TB.stellaSelf = r || {};
      const b2 = g$('#tb-st-self');
      if (b2) b2.innerHTML = stellaSelfInner();
      stellaSave();
    } catch (e) {
      if (seq !== stellaSelfSeq) return;
      const b2 = g$('#tb-st-self');
      if (b2) b2.innerHTML = '<div class="tb-warn">自检失败：' + escP(errText(e)) + '</div>';
    }
  }

  async function stellaInspectRun() {
    const ta = g$('#tb-st-text');
    if (!ta) return;
    const text = ta.value || '';
    TB.stellaText = text;
    stellaSaveSoon();
    if (!text.trim()) { toastP('请先粘贴要体检的文本'); return; }
    const seq = ++stellaTextSeq;
    const btn = g$('#tb-st-run');
    if (btn) { btn.disabled = true; btn.textContent = '体检中…'; }
    const out = g$('#tb-st-inspect');
    if (out) out.innerHTML = '<div class="v2-msg">星流引擎正在体检…</div>';
    try {
      const r = await postP('/api/engine/inspect', { text: text });
      if (seq !== stellaTextSeq) return;
      TB.stellaInspect = r || {};
      const o2 = g$('#tb-st-inspect');
      if (o2) o2.innerHTML = stellaInspectInner();
      stellaSave();
    } catch (e) {
      if (seq !== stellaTextSeq) return;
      TB.stellaInspect = null;
      const o2 = g$('#tb-st-inspect');
      if (o2) o2.innerHTML = '<div class="tb-warn">体检失败：' + escP(errText(e)) + '</div>';
    }
    if (seq === stellaTextSeq) {
      const b2 = g$('#tb-st-run');
      if (b2) { b2.disabled = false; b2.textContent = '开始体检'; }
    }
  }

  function stellaInspectClear() {
    stellaTextSeq++;
    TB.stellaInspect = null;
    const out = g$('#tb-st-inspect');
    if (out) out.innerHTML = '';
    stellaSave();
  }

  async function stellaInspectBookRun() {
    const sel = g$('#tb-st-book');
    const bid = (sel && sel.value) || TB.stellaBookId || '';
    if (!bid) { toastP('请先选择一本要体检的书'); return; }
    TB.stellaBookId = bid;
    const seq = ++stellaBookSeq;
    TB.stellaBookInspect = null;
    const btn = g$('#tb-st-book-run');
    if (btn) { btn.disabled = true; btn.textContent = '体检中…'; }
    const out = g$('#tb-st-book-out');
    if (out) out.innerHTML = '<div class="v2-msg">星流引擎正在读书体检…</div>';
    try {
      const r = await postP('/api/engine/inspect_book', { book_id: bid });
      stellaCachePut(bid, r || {});
      if (seq !== stellaBookSeq || TB.stellaBookId !== bid) { stellaSave(); return; }
      TB.stellaBookInspect = r || {};
      const o2 = g$('#tb-st-book-out');
      if (o2) o2.innerHTML = stellaInspectInner(r || {});
      stellaRefreshBookSelect();
    } catch (e) {
      if (seq !== stellaBookSeq || TB.stellaBookId !== bid) return;
      TB.stellaBookInspect = null;
      const o2 = g$('#tb-st-book-out');
      if (o2) o2.innerHTML = '<div class="tb-warn">书籍体检失败：' + escP(errText(e)) + '</div>';
    }
    if (seq === stellaBookSeq) {
      const b2 = g$('#tb-st-book-run');
      if (b2) { b2.disabled = false; b2.textContent = '体检这本书'; }
      stellaSave();
    }
  }

  /* ---- 第11波 v1.3：重置面板（两步确认，只清 UI 现场，不动书库）---- */
  function stellaResetBtnPaint() {
    const btn = g$('#tb-st-reset-btn');
    if (!btn) return;
    btn.textContent = stellaResetArmed ? '再点一次确认重置' : '重置面板';
    btn.classList.toggle('armed', !!stellaResetArmed);
  }

  function stellaResetWorkspace() {
    stellaLoadSeq++; stellaTextSeq++; stellaBookSeq++; stellaSelfSeq++;
    TB.stellaQuery = ''; TB.stellaLayer = ''; TB.stellaState = '';
    TB.stellaBookFilter = ''; TB.stellaBookJump = null; TB.stellaAutoInspect = false;
    TB.stellaBookId = ''; TB.stellaBookInspect = null; TB.stellaBookCache = {};
    TB.stellaText = ''; TB.stellaInspect = null; TB.stellaSelf = null; TB.stellaReport = null;
    TB.stellaErr = '';
    try { sessionStorage.removeItem(stellaWsKey()); } catch (e) {}
    if (g$('#tb-st-body')) {
      renderStella();
      if (TB.stella) stellaLoad();
      stellaSave();
    }
    toastP('已重置 STELLA 面板（书库未改动）');
  }

  function stellaResetClick() {
    if (!stellaResetArmed) {
      stellaResetArmed = true;
      if (stellaResetTimer) clearTimeout(stellaResetTimer);
      stellaResetTimer = setTimeout(function () {
        stellaResetTimer = null; stellaResetArmed = false; stellaResetBtnPaint();
      }, 4000);
      stellaResetBtnPaint();
      toastP('再点一次「确认重置」将清空筛选、选书、草稿与本次体检缓存（不影响书库）');
      return;
    }
    if (stellaResetTimer) { clearTimeout(stellaResetTimer); stellaResetTimer = null; }
    stellaResetArmed = false;
    stellaResetWorkspace();
  }

  /* 第10波 v1.2：对其他模块（书籍详情）暴露只读入口，用于一键打开 STELLA 体检 */
  window.ShugeToolbox = {
    open: function (which) { openModal(which); },
    openStellaForBook: function (book) { openStellaModal(book || null); },
    onModalClose: function () {
      if (stellaRestoreWanted) stellaRestoreWanted = false;
      if (stellaOpen) { stellaOpen = false; stellaSave(false); }
    },
    onOtherModal: function () {
      if (stellaOpen || stellaRestoreWanted) { stellaOpen = false; stellaRestoreWanted = false; stellaSave(false); }
    },
    stellaIdle: function () {
      const b = g$('#tb-st-body');
      return !b || !b.hasAttribute('data-stella-busy');
    }
  };

  /* 第11波 v1.3：刷新页面后等应用就绪，再按需回到 STELLA 工作现场 */
  function maybeRestoreStella() {
    let tries = 0;
    const tick = function () {
      tries++;
      const ready = !!window.__SHUGE_READY__;
      if (!ready) {
        if (tries < 60) setTimeout(tick, 200);
        else if (stellaRestoreWanted) { stellaRestoreWanted = false; }
        return;
      }
      if (stellaNeedsRestore) stellaRestoreWorkspace();
      const modal = g$('#modal');
      if (modal && modal.classList.contains('on')) {
        if (stellaRestoreWanted) { stellaRestoreWanted = false; stellaSave(false); }
        return;
      }
      const login = g$('#login'), setup = g$('#setup'), editor = g$('#editor');
      const blocked = (login && login.classList.contains('on')) || (setup && setup.classList.contains('on')) ||
        (editor && editor.classList.contains('on'));
      if (blocked) {
        if (tries < 60) { setTimeout(tick, 200); return; }
        if (stellaRestoreWanted) { stellaRestoreWanted = false; stellaSave(false); }
        return;
      }
      if (stellaRestoreWanted) {
        stellaRestoreWanted = false;
        openStellaModal();
      }
    };
    setTimeout(tick, 300);
  }

  /* ================= 启动 ================= */
  function boot() {
    injectStyle();
    bootObserver();
    maybeRestoreStella();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
