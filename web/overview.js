/* 星流书阁 · P1 书库总览 + P2 逻辑整本 / 虚拟合集（overview.js）
 *
 * 独立经典脚本（非 module），只依赖 app.js 暴露的全局：
 *   api / post / toast / errToast / esc / $ / $$ / modalCard / closeModal / S /
 *   openReader / openDetail
 *
 * 本文件只新增前端界面：
 *   - 侧栏入口「书库总览」：KPI 汇总、筛选（状态 / 格式 / 搜索）、排序、分页表格、
 *     单书详情（元数据 / 提取状态说明 / 章节列表 / 正文预览可加载更多 / 书内搜索高亮）、
 *     重新统计。
 *   - 侧栏入口「逻辑整本 / 合集」：自动分组建议一键建合集、我的合集列表与详情、
 *     书目排序（上移 / 下移 / 移除 / 添加）、重命名 / 删除、连续阅读。
 *
 * 约束：零外域资源；所有用户内容渲染前经 escHtml() 转义；键盘可操作；不破坏原有阅读流程。
 * 后端契约见 p0-p4-契约.md 第 3、4 节。
 */
(function () {
  'use strict';

  /* ============================================================
   * 0. 环境与全局兜底
   * ============================================================ */
  if (typeof window === 'undefined' || typeof document === 'undefined') return;

  var G = window;
  // 注意：app.js 里 $ / $$ / esc / S / post 是 const 声明（不挂 window），
  // 用惰性裸引用取值：脚本先于 app.js 执行时初次拿不到，boot 重试时再解析；
  // typeof 对未声明的全局标识符是安全的，不会抛 ReferenceError。
  function L$() { return typeof $ !== 'undefined' ? $ : null; }
  function L$$() { return typeof $$ !== 'undefined' ? $$ : null; }
  function LEsc() { return typeof esc !== 'undefined' ? esc : null; }
  function LS() { return typeof S !== 'undefined' ? S : null; }
  function LPost() { return typeof post !== 'undefined' ? post : null; }
  function hasGlobals() {
    return typeof G.api === 'function' && typeof G.modalCard === 'function' &&
      typeof G.closeModal === 'function' && typeof G.toast === 'function' &&
      typeof G.errToast === 'function' && L$() && LEsc() && LS();
  }

  /* 本地兜底格式化（优先复用 app.js 全局，缺失时用本地版本） */
  function fmtNum(n) {
    n = +n || 0;
    try { return G.fmtNum ? G.fmtNum(n) : n.toLocaleString('zh-CN'); } catch (e) { return String(n); }
  }
  function fmtSize(n) {
    n = +n || 0;
    if (G.fmtSize) { try { return G.fmtSize(n); } catch (e) {} }
    if (n < 1024) return n + ' B';
    if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
    if (n < 1073741824) return (n / 1048576).toFixed(1) + ' MB';
    return (n / 1073741824).toFixed(2) + ' GB';
  }
  function fmtWc(n) {
    n = +n || 0;
    if (n >= 10000) return (n / 10000).toFixed(1) + ' 万字';
    return n + ' 字';
  }
  function fmtDate(ts) {
    if (!ts) return '—';
    if (G.fmtFullDate) { try { return G.fmtFullDate(ts); } catch (e) {} }
    var d = new Date(ts * 1000), p = function (x) { return String(x).padStart(2, '0'); };
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
  }
  function escHtml(s) {
    var e = LEsc();
    if (e) return e(s);
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function isGuest() {
    var st = LS();
    var a = st && st.auth;
    return !!(a && a.share_mode && a.user && a.user.role === 'guest');
  }

  /* ============================================================
   * 1. 样式（沿用主题变量，深浅色自适应）
   * ============================================================ */
  var STYLE_ID = 'ov-style';
  function injectStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var css = '' +
      '.ov-wrap{display:flex;flex-direction:column;gap:12px}' +
      '.ov-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap}' +
      '.ov-head h3{margin:0;font-size:16px}' +
      '.ov-head .spacer{flex:1}' +
      '.ov-kpis{display:grid;grid-template-columns:repeat(auto-fill,minmax(108px,1fr));gap:8px}' +
      '.ov-kpi{border:1px solid var(--line);border-radius:12px;background:var(--panel2);padding:10px 12px;min-height:58px}' +
      '.ov-kpi .k{font-size:11.5px;color:var(--tx3);letter-spacing:.02em}' +
      '.ov-kpi b{display:block;font-size:18px;margin-top:3px;font-variant-numeric:tabular-nums}' +
      '.ov-kpi .u{font-size:11px;color:var(--tx3)}' +
      '.ov-filters{display:flex;gap:8px;flex-wrap:wrap;align-items:center}' +
      '.ov-filters input,.ov-filters select{min-height:40px}' +
      '.ov-filters input{flex:1;min-width:140px}' +
      '.ov-table{width:100%;border-collapse:collapse;font-size:13px}' +
      '.ov-table th{font-size:11.5px;color:var(--tx3);font-weight:600;text-align:left;padding:8px 10px;border-bottom:1px solid var(--line2)}' +
      '.ov-table td{padding:9px 10px;border-bottom:1px solid var(--line);vertical-align:middle}' +
      '.ov-row{cursor:pointer}' +
      '.ov-row:hover{background:var(--panel2)}' +
      '.ov-row:focus-visible{outline:2px solid var(--gold2);outline-offset:-2px}' +
      '.ov-title-cell{max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' +
      '.ov-sub{color:var(--tx3);font-size:11.5px;margin-top:2px}' +
      '.badge{display:inline-block;padding:2px 10px;border-radius:999px;font-size:11.5px;white-space:nowrap}' +
      '.badge.ok{color:var(--green);background:rgba(138,167,145,.15)}' +
      '.badge.empty{color:var(--tx2);background:rgba(167,173,183,.15)}' +
      '.badge.failed{color:var(--red);background:rgba(201,113,92,.15)}' +
      '.badge.pending{color:var(--blue);background:rgba(127,155,179,.17)}' +
      '.badge.unsupported{color:var(--tx3);background:rgba(143,150,161,.15)}' +
      '.ov-pager{display:flex;gap:10px;align-items:center;justify-content:center;min-height:40px;color:var(--tx2);font-size:12.5px}' +
      '.ov-list{max-height:52vh;overflow:auto;border:1px solid var(--line);border-radius:12px}' +
      '.ov-empty{padding:34px 18px;text-align:center;color:var(--tx2);font-size:13px;line-height:1.9}' +
      '.ov-msg{font-size:12.5px;color:var(--tx2);min-height:18px;line-height:1.7;word-break:break-word}' +
      '.ov-msg.err{color:var(--red)}' +
      '.ov-seg{display:flex;gap:6px;flex-wrap:wrap}' +
      '.ov-seg button{min-height:38px;padding:6px 14px;border-radius:999px}' +
      '.ov-seg button.on{background:var(--gold-dim);color:var(--gold2);border-color:var(--line2)}' +
      '.ov-subseg{margin-top:2px}' +
      '.ov-meta{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px 14px}' +
      '.ov-meta .m{border:1px solid var(--line);border-radius:10px;padding:9px 11px;background:var(--panel2)}' +
      '.ov-meta .m .k{font-size:11px;color:var(--tx3)}' +
      '.ov-meta .m .v{margin-top:3px;font-size:13px;word-break:break-word}' +
      '.ov-chap{display:flex;justify-content:space-between;gap:10px;padding:8px 12px;border-bottom:1px solid var(--line);font-size:13px}' +
      '.ov-chap:last-child{border-bottom:none}' +
      '.ov-chap .t{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' +
      '.ov-chap .n{color:var(--tx3);font-size:11.5px;flex:none}' +
      '.ov-preview{white-space:pre-wrap;line-height:1.8;font-size:13px;color:var(--tx2);padding:4px 2px;word-break:break-word}' +
      '.ov-preview mark{background:var(--gold-dim);color:var(--gold2);border-radius:3px;padding:0 1px}' +
      '.ov-hit{border:1px solid var(--line);border-radius:10px;padding:9px 11px;margin-top:8px;font-size:12.5px;line-height:1.7}' +
      '.ov-hit .h{color:var(--tx2);margin-bottom:3px}' +
      '.ov-hit mark{background:var(--gold-dim);color:var(--gold2);border-radius:3px;padding:0 1px}' +
      '.ov-row-card{display:flex;align-items:center;gap:12px;padding:11px 12px;border-bottom:1px solid var(--line)}' +
      '.ov-row-card:last-child{border-bottom:none}' +
      '.ov-row-card .main{flex:1;min-width:0}' +
      '.ov-row-card .tt{font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' +
      '.ov-row-card .mt{color:var(--tx3);font-size:11.5px;margin-top:2px}' +
      '.ov-row-card .acts{display:flex;gap:6px;flex:none;flex-wrap:wrap}' +
      '.ov-progress{height:6px;background:var(--panel3);border-radius:999px;overflow:hidden;margin-top:5px}' +
      '.ov-progress i{display:block;height:100%;background:var(--gold);border-radius:999px}' +
      '.ov-pick-row{display:flex;align-items:center;gap:10px;padding:9px 10px;border-bottom:1px solid var(--line);font-size:13px}' +
      '.ov-pick-row:last-child{border-bottom:none}' +
      '.ov-pick-row input{min-height:36px;min-width:18px}' +
      '.ov-pick-row .main{flex:1;min-width:0}' +
      '.ov-pick-row .tt{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' +
      '.ov-toolbtn{min-height:38px;padding:6px 12px;border-radius:9px;font-size:12.5px}' +
      '.ov-form-row{display:flex;gap:8px;align-items:center;margin-bottom:10px;flex-wrap:wrap}' +
      '.ov-form-row label{flex:none;font-size:12.5px;color:var(--tx2);min-width:56px}' +
      '.ov-form-row input,.ov-form-row textarea{flex:1;min-width:160px;min-height:40px}' +
      '.ov-form-row textarea{min-height:64px;resize:vertical}' +
      '.mrow{display:flex;gap:10px;align-items:center;margin-top:12px;flex-wrap:wrap}';
    var st = document.createElement('style');
    st.id = STYLE_ID;
    st.textContent = css;
    document.head.appendChild(st);
  }

  /* ============================================================
   * 2. 状态
   * ============================================================ */
  var O = {
    // 总览列表
    q: '', status: 'all', ext: 'all', sort: 'chars', page: 1, pageSize: 20,
    summary: null, books: [], total: 0, loading: false, seq: 0,
    // 总览详情
    bid: null, detail: null, preview: '', previewOffset: 0, previewHasMore: false,
    sres: null, sq: '',
    // 合集
    ctab: 'mine', groups: [], list: [], cid: null, cdetail: null,
    queue: null,
    pickerSel: {}, pickerQ: '', pickerInCid: null
  };

  var STATUS_META = {
    ok: ['可提取', 'ok'], empty: ['空正文', 'empty'], failed: ['提取失败', 'failed'],
    pending: ['待统计', 'pending'], unsupported: ['不支持', 'unsupported']
  };
  var QSTATUS_META = {
    unread: ['未读', 'empty'], reading: ['在读', 'pending'], read: ['已读', 'ok']
  };
  function badge(st) {
    var m = STATUS_META[st] || ['未知', 'unsupported'];
    return '<span class="badge ' + m[1] + '">' + escHtml(m[0]) + '</span>';
  }

  function nextSeq() { return ++O.seq; }

  /* ============================================================
   * 3. 通用小工具
   * ============================================================ */
  function qs(obj) {
    var p = [];
    Object.keys(obj || {}).forEach(function (k) {
      var v = obj[k];
      if (v == null || v === '') return;
      p.push(encodeURIComponent(k) + '=' + encodeURIComponent(v));
    });
    return p.length ? '?' + p.join('&') : '';
  }

  /* 高亮：先转义，再按纯文本子串包裹 <mark>（避免正则/转义陷阱） */
  function hl(text, q) {
    var safe = escHtml(text);
    q = String(q || '').trim();
    if (!q) return safe;
    var qSafe = escHtml(q);
    var lower = safe.toLowerCase(), ql = qSafe.toLowerCase();
    var out = '', i = 0;
    while (true) {
      var j = lower.indexOf(ql, i);
      if (j < 0) { out += safe.slice(i); break; }
      out += safe.slice(i, j) + '<mark>' + safe.slice(j, j + qSafe.length) + '</mark>';
      i = j + qSafe.length;
    }
    return out;
  }

  function toast(msg, opt) { if (G.toast) G.toast(msg, opt); }
  function errToast(e, prefix) { if (G.errToast) G.errToast(e, prefix); else toast((prefix || '') + ((e && e.message) || '出了点问题')); }
  function postApi(path, body) {
    var pp = LPost();
    if (pp) return pp(path, body);
    return G.api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  }

  /* ============================================================
   * 4. 侧栏入口
   * ============================================================ */
  function svgIcon(paths) {
    return '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + paths + '</svg>';
  }
  var ICON_OVERVIEW = svgIcon(
    '<line x1="4" y1="20" x2="4" y2="10"/><line x1="10" y1="20" x2="10" y2="4"/>' +
    '<line x1="16" y1="20" x2="16" y2="13"/><line x1="22" y1="20" x2="2" y2="20"/>');
  var ICON_COLLECTION = svgIcon(
    '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>' +
    '<line x1="9" y1="8" x2="16" y2="8"/><line x1="9" y1="12" x2="14" y2="12"/>');

  function addNav() {
    var side = document.getElementById('side');
    if (!side) { setTimeout(addNav, 80); return; }
    if (document.getElementById('ov-nav-overview')) return;

    var el = document.createElement('div');
    el.id = 'ov-nav-overview';
    el.className = 'nav-item';
    el.setAttribute('role', 'button');
    el.tabIndex = 0;
    el.setAttribute('aria-label', '书库总览、逻辑合集与合并成书');
    el.title = '文字总览 / 逻辑合集 / 合并成书';
    el.innerHTML = ICON_OVERVIEW + '<span>书库总览</span>';
    el.addEventListener('click', openOverview);
    el.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openOverview(); }
    });
    // 与投递箱一致：插在侧栏底部工具区之前，避免被 append 到 footer 后面。
    var foot = side.querySelector('.side-foot');
    if (foot) side.insertBefore(el, foot); else side.appendChild(el);
  }

  // 书库总览 / 逻辑合集 / 合并成书共用一个入口，用顶部页签切换，避免侧栏堆出 3 个入口。
  function shellTabs(active, extraHtml) {
    function tab(k, label) {
      return '<button type="button" class="' + (active === k ? 'on' : '') + '" data-ovact="tab-' + k + '">' + label + '</button>';
    }
    return '<div class="ov-head"><h3>书库总览</h3>' +
      '<div class="ov-seg" role="tablist" aria-label="书库总览功能">' +
      tab('overview', '文字总览') + tab('collections', '逻辑合集') + tab('merge', '合并成书') +
      '</div><span class="spacer"></span>' + (extraHtml || '') + '</div>';
  }

  /* ============================================================
   * 5. 总览：KPI + 列表
   * ============================================================ */
  function openOverview() {
    O.ctab = 'mine';
    modalCard(
      '<div class="ov-wrap">' +
        shellTabs('overview', '<button class="btn ghost ov-toolbtn" data-ovact="refresh">重算本页</button>') +
        '<div id="ov-kpis" class="ov-kpis"></div>' +
        '<div id="ov-filters" class="ov-filters"></div>' +
        '<div id="ov-list" class="ov-list"></div>' +
        '<div id="ov-pager" class="ov-pager"></div>' +
      '</div>');
    // loadBooks 返回里已经带 summary，避免首次打开再并发跑一遍 /summary 重复解析。
    loadBooks();
  }

  async function loadSummary() {
    var seq = nextSeq();
    try {
      var d = await G.api('/api/overview/summary');
      if (seq !== O.seq) return;
      O.summary = d || {};
      renderKpis();
    } catch (e) {
      if (seq !== O.seq) return;
      O.summary = null;
      var msg = document.getElementById('ov-kpis');
      if (msg) msg.innerHTML = '<div class="ov-msg err">统计失败：' + escHtml(e && e.message) + '</div>';
    }
  }

  function renderKpis() {
    var box = document.getElementById('ov-kpis');
    if (!box) return;
    var s = O.summary || {};
    var ex = s.extract || {};
    var k = function (label, val, unit) {
      return '<div class="ov-kpi"><span class="k">' + escHtml(label) + '</span><b>' + fmtNum(val) + '</b><span class="u">' + escHtml(unit || '') + '</span></div>';
    };
    box.innerHTML =
      k('总数', s.total || 0, '本') +
      k('可提取', ex.ok || 0, '本') +
      k('空正文', ex.empty || 0, '本') +
      k('失败', ex.failed || 0, '本') +
      k('待统计', ex.pending || 0, '本') +
      k('不支持', ex.unsupported || 0, '本') +
      k('总字数', s.total_chars || 0, '字') +
      k('总章节', s.total_chapters || 0, '章');
  }

  async function loadBooks() {
    if (O.loading) return;
    O.loading = true;
    var listBox = document.getElementById('ov-list');
    if (listBox) listBox.innerHTML = '<div class="ov-empty">加载中…</div>';
    var seq = nextSeq();
    try {
      var q = { q: O.q, sort: O.sort, page: O.page, page_size: O.pageSize };
      if (O.status !== 'all') q.status = O.status;
      if (O.ext !== 'all') q.ext = O.ext;
      var d = await G.api('/api/overview/books' + qs(q));
      if (seq !== O.seq) { O.loading = false; return; }
      O.books = d.items || [];
      O.total = d.total || 0;
      if (d.summary) { O.summary = d.summary; renderKpis(); }
      renderBookTable();
    } catch (e) {
      if (seq !== O.seq) { O.loading = false; return; }
      var lb = document.getElementById('ov-list');
      if (lb) lb.innerHTML = '<div class="ov-empty">加载失败：' + escHtml(e && e.message) + '</div>';
    } finally { O.loading = false; }
  }

  function extOptions() {
    var by = (O.summary && O.summary.by_ext) || {};
    var keys = Object.keys(by).sort();
    var cur = O.ext;
    var html = '<option value="all">全部格式</option>';
    keys.forEach(function (x) {
      html += '<option value="' + escHtml(x) + '"' + (x === cur ? ' selected' : '') + '>' + escHtml(String(x).toUpperCase()) + ' · ' + fmtNum(by[x]) + '</option>';
    });
    return html;
  }

  function renderBookTable() {
    var box = document.getElementById('ov-list');
    if (!box) return;
    var totalPages = Math.max(1, Math.ceil(O.total / O.pageSize));
    if (O.page > totalPages) O.page = totalPages;

    // 筛选条
    var filters = document.getElementById('ov-filters');
    if (filters) {
      filters.innerHTML =
        '<input type="search" id="ov-q" placeholder="书名 / 作者 / 系列 / 文件名" value="' + escHtml(O.q) + '" aria-label="搜索书名作者系列">' +
        '<select id="ov-status" aria-label="提取状态筛选">' +
          '<option value="all"' + (O.status === 'all' ? ' selected' : '') + '>全部状态</option>' +
          '<option value="ok"' + (O.status === 'ok' ? ' selected' : '') + '>可提取</option>' +
          '<option value="empty"' + (O.status === 'empty' ? ' selected' : '') + '>空正文</option>' +
          '<option value="failed"' + (O.status === 'failed' ? ' selected' : '') + '>提取失败</option>' +
          '<option value="pending"' + (O.status === 'pending' ? ' selected' : '') + '>待统计</option>' +
          '<option value="unsupported"' + (O.status === 'unsupported' ? ' selected' : '') + '>不支持</option>' +
        '</select>' +
        '<select id="ov-ext" aria-label="格式筛选">' + extOptions() + '</select>' +
        '<select id="ov-sort" aria-label="排序方式">' +
          '<option value="chars"' + (O.sort === 'chars' ? ' selected' : '') + '>字数从多到少</option>' +
          '<option value="title"' + (O.sort === 'title' ? ' selected' : '') + '>书名 A–Z</option>' +
          '<option value="recent"' + (O.sort === 'recent' ? ' selected' : '') + '>最近更新</option>' +
        '</select>';
    }

    if (!O.books.length) {
      box.innerHTML = '<div class="ov-empty">没有符合条件的文字版书籍。<br>入库 EPUB / TXT 等文字格式后会自动出现在这里。</div>';
      renderPager();
      return;
    }

    var rows = O.books.map(function (b) {
      var title = escHtml(b.title || b.name || '未命名');
      var sub = [b.author || '', b.series || ''].filter(Boolean).map(escHtml).join(' · ');
      return '<tr class="ov-row" data-ovact="open-book" data-id="' + escHtml(b.id) + '" role="button" tabindex="0" aria-label="查看《' + escHtml(b.title || b.name || '') + '》详情">' +
        '<td><div class="ov-title-cell">' + title + (sub ? '<div class="ov-sub">' + sub + '</div>' : '') + '</div></td>' +
        '<td>' + escHtml(b.author || '—') + '</td>' +
        '<td>' + escHtml(String(b.ext || '').toUpperCase()) + '</td>' +
        '<td>' + badge(b.status) + '</td>' +
        '<td>' + (b.chapters ? fmtNum(b.chapters) + ' 章' : '—') + '</td>' +
        '<td>' + (b.wc ? fmtWc(b.wc) : (b.chars ? fmtWc(b.chars) : '—')) + '</td>' +
      '</tr>';
    }).join('');
    box.innerHTML =
      '<table class="ov-table"><thead><tr>' +
        '<th>书名</th><th>作者</th><th>格式</th><th>状态</th><th>章节</th><th>字数</th>' +
      '</tr></thead><tbody>' + rows + '</tbody></table>';
    renderPager();
  }

  function renderPager() {
    var box = document.getElementById('ov-pager');
    if (!box) return;
    var totalPages = Math.max(1, Math.ceil(O.total / O.pageSize));
    box.innerHTML =
      '<button class="btn ghost ov-toolbtn" data-ovact="page" data-v="' + (O.page - 1) + '"' + (O.page <= 1 ? ' disabled' : '') + '>上一页</button>' +
      '<span>第 ' + O.page + ' / ' + totalPages + ' 页 · 共 ' + fmtNum(O.total) + ' 本</span>' +
      '<button class="btn ghost ov-toolbtn" data-ovact="page" data-v="' + (O.page + 1) + '"' + (O.page >= totalPages ? ' disabled' : '') + '>下一页</button>';
  }

  async function refreshAll() {
    var btn = document.querySelector('[data-ovact="refresh"]');
    if (btn) { btn.disabled = true; btn.textContent = '统计中…'; }
    try {
      var ids = (O.books || []).map(function (b) { return b && b.id; }).filter(Boolean).slice(0, 60);
      var d = await postApi('/api/overview/refresh', { ids: ids });
      if (d && d.summary) { O.summary = d.summary; renderKpis(); }
      toast('已重算本页 ' + ids.length + ' 本');
      O.page = 1;
      await loadBooks();
    } catch (e) {
      errToast(e, '重新统计失败：');
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = '重算本页'; }
    }
  }

  /* ============================================================
   * 6. 总览：单书详情
   * ============================================================ */
  async function openBookDetail(bid) {
    O.bid = bid; O.detail = null; O.preview = ''; O.previewOffset = 0; O.previewHasMore = false; O.sres = null; O.sq = '';
    modalCard('<div class="ov-wrap"><div id="ov-detail-host"><div class="ov-msg">正在读取…</div></div></div>');
    var seq = nextSeq();
    try {
      var d = await G.api('/api/overview/book/' + encodeURIComponent(bid));
      if (seq !== O.seq) return;
      O.detail = d || {};
      renderDetail();
      loadPreview(0, true);
    } catch (e) {
      if (seq !== O.seq) return;
      modalCard('<div class="ov-wrap"><h3>书籍详情</h3>' +
        '<div class="ov-msg err">' + escHtml(e && e.message) + '</div>' +
        '<div class="mrow"><button class="btn ghost" data-ovact="back-list">返回列表</button></div></div>');
    }
  }

  function renderDetail() {
    var d = O.detail; if (!d) return;
    var b = d.book || {};
    var ex = d.extract || {};
    var chapters = d.chapters || [];
    var host = document.getElementById('ov-detail-host');
    if (!host) return;
    var meta =
      '<div class="ov-meta">' +
        '<div class="m"><div class="k">书名</div><div class="v">' + escHtml(b.title || b.name || '—') + '</div></div>' +
        '<div class="m"><div class="k">作者</div><div class="v">' + escHtml(b.author || '—') + '</div></div>' +
        '<div class="m"><div class="k">系列</div><div class="v">' + escHtml(b.series || '—') + '</div></div>' +
        '<div class="m"><div class="k">格式</div><div class="v">' + escHtml(String(b.ext || '').toUpperCase()) + '</div></div>' +
        '<div class="m"><div class="k">大小</div><div class="v">' + fmtSize(b.size) + '</div></div>' +
        '<div class="m"><div class="k">章节</div><div class="v">' + (b.chapters || ex.chapters || chapters.length ? fmtNum(b.chapters || ex.chapters || chapters.length) + ' 章' : '—') + '</div></div>' +
        '<div class="m"><div class="k">字数</div><div class="v">' + (b.wc || ex.wc || ex.chars ? fmtWc(b.wc || ex.wc || ex.chars) : '—') + '</div></div>' +
        '<div class="m"><div class="k">入库</div><div class="v">' + fmtDate(b.added) + '</div></div>' +
      '</div>';

    var note = ex.note ? escHtml(ex.note) : '暂无提取说明';
    var extract =
      '<div class="ov-meta" style="margin-top:10px">' +
        '<div class="m"><div class="k">提取状态</div><div class="v">' + badge(ex.status || b.status) + '</div></div>' +
        '<div class="m"><div class="k">解析引擎</div><div class="v">' + escHtml(ex.engine || '—') + '</div></div>' +
        '<div class="m"><div class="k">编码</div><div class="v">' + escHtml(ex.encoding || '—') + '</div></div>' +
        '<div class="m"><div class="k">说明</div><div class="v">' + note + '</div></div>' +
      '</div>';

    var chapHtml = chapters.length
      ? '<div class="ov-list" style="margin-top:10px">' + chapters.map(function (c) {
          return '<div class="ov-chap"><span class="t">' + escHtml(c.title || ('第 ' + (+c.index + 1) + ' 章')) + '</span><span class="n">' + (c.chars ? fmtWc(c.chars) : '') + '</span></div>';
        }).join('') + '</div>'
      : '<div class="ov-empty" style="margin-top:10px">暂无章节目录</div>';

    host.innerHTML =
      '<div class="ov-head"><button class="btn ghost ov-toolbtn" data-ovact="back-list">← 返回列表</button>' +
        '<span class="spacer"></span>' +
        '<button class="btn ov-toolbtn" data-ovact="open-read" data-id="' + escHtml(b.id) + '">打开阅读</button></div>' +
      meta + extract +
      '<h4 style="margin:14px 0 6px">章节目录</h4>' + chapHtml +
      '<h4 style="margin:14px 0 6px">正文预览</h4>' +
      '<div id="ov-preview" class="ov-preview"></div>' +
      '<div class="ov-pager" id="ov-preview-more" style="display:none"><button class="btn ghost ov-toolbtn" data-ovact="load-more">加载更多</button></div>' +
      '<h4 style="margin:14px 0 6px">书内搜索</h4>' +
      '<div class="ov-filters"><input type="search" id="ov-sq" placeholder="输入关键词，在本书内搜索" value="' + escHtml(O.sq) + '" aria-label="书内搜索"></div>' +
      '<div id="ov-sres" class="ov-list" style="display:none"></div>';
  }

  async function loadPreview(offset, reset) {
    var box = document.getElementById('ov-preview');
    if (!box) return;
    var seq = nextSeq();
    try {
      var d = await G.api('/api/overview/book/' + encodeURIComponent(O.bid) + '/preview' + qs({ offset: offset, limit: 1200 }));
      if (seq !== O.seq) return;
      var text = d.text || '';
      O.previewHasMore = !!d.has_more;
      O.previewOffset = +d.offset || offset;
      O.preview = reset ? text : O.preview + text;
      box.innerHTML = hl(O.preview, O.sq);
      var more = document.getElementById('ov-preview-more');
      if (more) more.style.display = O.previewHasMore ? '' : 'none';
    } catch (e) {
      if (seq !== O.seq) return;
      box.innerHTML = '<span class="ov-msg err">预览加载失败：' + escHtml(e && e.message) + '</span>';
    }
  }

  async function runBookSearch() {
    var box = document.getElementById('ov-sres');
    if (!box) return;
    var q = O.sq.trim();
    if (!q) { box.style.display = 'none'; box.innerHTML = ''; return; }
    box.style.display = '';
    box.innerHTML = '<div class="ov-empty">搜索中…</div>';
    var seq = nextSeq();
    try {
      var d = await G.api('/api/overview/search' + qs({ q: q, bid: O.bid, limit: 50 }));
      if (seq !== O.seq) return;
      var items = d.items || [];
      if (!items.length) { box.innerHTML = '<div class="ov-empty">没有命中「' + hl(q, q) + '」</div>'; return; }
      box.innerHTML = items.map(function (h) {
        return '<div class="ov-hit"><div class="h">' + escHtml(h.chapter_title || ('第 ' + (+h.chapter + 1) + ' 章')) + '</div>' +
          '<div>' + hl(h.snippet || '', q) + '</div></div>';
      }).join('');
    } catch (e) {
      if (seq !== O.seq) return;
      box.innerHTML = '<div class="ov-empty">搜索失败：' + escHtml(e && e.message) + '</div>';
    }
  }

  /* ============================================================
   * 7. 合集：建议 + 我的合集
   * ============================================================ */
  function openCollections() {
    modalCard('<div class="ov-wrap">' + shellTabs('collections', '') +
      '<div id="ov-col-host"><div class="ov-msg">正在加载…</div></div></div>');
    renderCollectionTabs();
    loadCollections();
    loadSuggestions();
  }

  function renderCollectionTabs() {
    var host = document.getElementById('ov-col-host');
    if (!host) return;
    var seg =
      '<div class="ov-seg ov-subseg" role="tablist" aria-label="合集视图">' +
        '<button data-ovact="ctab" data-v="mine" class="' + (O.ctab === 'mine' ? 'on' : '') + '">我的合集</button>' +
        '<button data-ovact="ctab" data-v="suggest" class="' + (O.ctab === 'suggest' ? 'on' : '') + '">分组建议</button>' +
      '</div>';
    if (O.ctab === 'mine') host.innerHTML = seg + '<div id="ov-list-mine"></div>';
    else host.innerHTML = seg + '<div class="ov-filters"><input type="search" id="ov-sug-q" placeholder="过滤建议分组…" value="' + escHtml(O.pickerQ) + '" aria-label="过滤建议分组"></div><div id="ov-list-sug"></div>';
  }

  async function loadCollections() {
    var host = document.getElementById('ov-col-host');
    var box = document.getElementById('ov-list-mine') || (host && host.querySelector('#ov-list-mine'));
    if (!box) return;
    box.innerHTML = '<div class="ov-empty">加载中…</div>';
    var seq = nextSeq();
    try {
      var d = await G.api('/api/virtual/list');
      if (seq !== O.seq) return;
      O.list = d.items || [];
      renderMineList();
    } catch (e) {
      if (seq !== O.seq) return;
      box.innerHTML = '<div class="ov-empty">加载失败：' + escHtml(e && e.message) + '</div>';
    }
  }

  function renderMineList() {
    var box = document.getElementById('ov-list-mine');
    if (!box) return;
    if (!O.list.length) {
      box.innerHTML = '<div class="ov-empty">还没有合集。<br>在「分组建议」里把分卷书籍一键归成整本，或稍后手动添加。</div>';
      return;
    }
    box.innerHTML = '<div class="ov-list">' + O.list.map(function (c) {
      var p = c.progress || {};
      var pct = Math.max(0, Math.min(100, +p.pct || 0));
      var prog = '<div class="ov-progress" title="进度 ' + pct + '%"><i style="width:' + pct + '%"></i></div>';
      return '<div class="ov-row-card" data-ovact="open-col" data-id="' + escHtml(c.id) + '" role="button" tabindex="0" aria-label="打开合集《' + escHtml(c.name) + '》">' +
        '<div class="main"><div class="tt">' + escHtml(c.name) + '</div>' +
          '<div class="mt">' + escHtml(c.author || '未知作者') + ' · ' + fmtNum(c.count || 0) + ' 本' + (c.total_wc ? ' · ' + fmtWc(c.total_wc) : '') + '</div>' +
          prog + '</div>' +
        '<div class="acts"><button class="btn ghost ov-toolbtn" data-ovact="open-col" data-id="' + escHtml(c.id) + '">打开</button></div>' +
      '</div>';
    }).join('') + '</div>';
  }

  async function loadSuggestions() {
    if (O.ctab !== 'suggest') return;
    var box = document.getElementById('ov-list-sug');
    if (!box) return;
    box.innerHTML = '<div class="ov-empty">加载中…</div>';
    var seq = nextSeq();
    try {
      var d = await G.api('/api/virtual/suggest' + qs({ q: O.pickerQ }));
      if (seq !== O.seq) return;
      O.groups = d.groups || [];
      renderSugList();
    } catch (e) {
      if (seq !== O.seq) return;
      box.innerHTML = '<div class="ov-empty">加载失败：' + escHtml(e && e.message) + '</div>';
    }
  }

  function renderSugList() {
    var box = document.getElementById('ov-list-sug');
    if (!box) return;
    if (!O.groups.length) {
      box.innerHTML = '<div class="ov-empty">没有可归组的分卷书籍（至少需要 2 本同作者、同基础书名的书）。</div>';
      return;
    }
    box.innerHTML = '<div class="ov-list">' + O.groups.map(function (g, gi) {
      var items = g.items || [];
      var preview = items.slice(0, 4).map(function (it) { return escHtml(it.title); }).join('、') + (items.length > 4 ? ' 等' + items.length + ' 本' : '');
      var made = (+g.reading_count || 0) > 0 ? '<div class="mt">已收录到现有合集 ' + fmtNum(g.reading_count) + ' 本</div>' : '';
      var canCreate = !isGuest() && items.length >= 1;
      return '<div class="ov-row-card">' +
        '<div class="main"><div class="tt">' + escHtml(g.name) + '</div>' +
          '<div class="mt">' + escHtml(g.author || '未知作者') + ' · ' + fmtNum(items.length) + ' 本' + (g.total_wc ? ' · ' + fmtWc(g.total_wc) : '') + '</div>' +
          '<div class="mt">' + preview + '</div>' + made + '</div>' +
        '<div class="acts">' +
          (canCreate ? '<button class="btn gold ov-toolbtn" data-ovact="create-sug" data-i="' + gi + '">建为合集</button>' : '') +
        '</div></div>';
    }).join('') + '</div>';
  }

  /* ============================================================
   * 8. 合集：详情 / 排序 / 增删 / 重命名 / 删除
   * ============================================================ */
  async function openCollectionDetail(cid) {
    O.cid = cid; O.cdetail = null;
    modalCard('<div class="ov-wrap"><div id="ov-col-host"><div class="ov-msg">正在读取…</div></div></div>');
    await loadCollectionDetail();
  }

  async function loadCollectionDetail() {
    if (!O.cid) return;
    var seq = nextSeq();
    try {
      var d = await G.api('/api/virtual/' + encodeURIComponent(O.cid));
      if (seq !== O.seq) return;
      O.cdetail = d || {};
      renderColDetail();
      loadCollectionQueue();
    } catch (e) {
      if (seq !== O.seq) return;
      modalCard('<div class="ov-wrap"><h3>合集详情</h3><div class="ov-msg err">' + escHtml(e && e.message) + '</div>' +
        '<div class="mrow"><button class="btn ghost" data-ovact="back-cols">返回合集列表</button></div></div>');
    }
  }

  function renderColDetail() {
    var d = O.cdetail; if (!d) return;
    var c = d.collection || {};
    var items = d.items || [];
    var p = d.progress || {};
    var pct = Math.max(0, Math.min(100, +p.pct || 0));
    var host = document.getElementById('ov-col-host');
    if (!host) return;

    var canWrite = !isGuest();
    var rows = items.map(function (it, i) {
      var st = it.status === 'done' ? '<span class="badge ok">已读</span>'
        : it.status === 'reading' ? '<span class="badge pending">在读 ' + Math.round(+it.pct || 0) + '%</span>'
        : '<span class="badge empty">未读</span>';
      return '<div class="ov-row-card" data-bid="' + escHtml(it.book_id) + '">' +
        '<div class="main"><div class="tt">' + escHtml(it.label || it.title || '未命名') + '</div>' +
          '<div class="mt">' + escHtml(it.author || '未知作者') + ' · ' + escHtml(String(it.ext || '').toUpperCase()) +
          (it.chapters ? ' · ' + fmtNum(it.chapters) + ' 章' : '') + (it.wc ? ' · ' + fmtWc(it.wc) : '') + '</div></div>' +
        '<div style="flex:none;min-width:64px">' + st + '</div>' +
        '<div class="acts">' +
          '<button class="btn ghost ov-toolbtn" data-ovact="move" data-v="up" data-i="' + i + '"' + (i <= 0 ? ' disabled' : '') + ' aria-label="上移">↑</button>' +
          '<button class="btn ghost ov-toolbtn" data-ovact="move" data-v="down" data-i="' + i + '"' + (i >= items.length - 1 ? ' disabled' : '') + ' aria-label="下移">↓</button>' +
          (canWrite ? '<button class="btn ghost ov-toolbtn" data-ovact="remove-item" data-i="' + i + '">移除</button>' : '') +
        '</div></div>';
    }).join('');

    host.innerHTML =
      '<div class="ov-head"><button class="btn ghost ov-toolbtn" data-ovact="back-cols">← 合集列表</button><span class="spacer"></span>' +
        (canWrite ? '<button class="btn ghost ov-toolbtn" data-ovact="rename-col">重命名</button>' +
        '<button class="btn ghost ov-toolbtn" data-ovact="delete-col">删除合集</button>' : '') +
        '<button class="btn gold ov-toolbtn" data-ovact="continuous">开始连续阅读</button></div>' +
      '<div class="ov-meta" style="margin-top:10px">' +
        '<div class="m"><div class="k">合集名</div><div class="v">' + escHtml(c.name || '—') + '</div></div>' +
        '<div class="m"><div class="k">作者</div><div class="v">' + escHtml(c.author || '—') + '</div></div>' +
        '<div class="m"><div class="k">书目</div><div class="v">' + fmtNum(items.length) + ' 本</div></div>' +
        '<div class="m"><div class="k">进度</div><div class="v">已读 ' + fmtNum(p.done || 0) + ' · 在读 ' + fmtNum(p.reading || 0) + ' · 未读 ' + fmtNum(p.unread || 0) + ' · ' + pct + '%</div></div>' +
      '</div>' +
      (c.desc ? '<div class="ov-msg" style="margin-top:8px">' + escHtml(c.desc) + '</div>' : '') +
      '<div class="ov-list" style="margin-top:10px">' + (rows || '<div class="ov-empty">合集还没有书目</div>') + '</div>' +
      '<div id="ov-col-queue" style="margin-top:12px"></div>' +
      (canWrite ? '<div class="mrow"><button class="btn ov-toolbtn" data-ovact="open-picker">+ 添加书目</button></div>' : '');
  }

  async function moveItem(i, dir) {
    var d = O.cdetail; if (!d) return;
    var items = (d.items || []).slice();
    var j = dir === 'up' ? i - 1 : i + 1;
    if (j < 0 || j >= items.length) return;
    var tmp = items[i]; items[i] = items[j]; items[j] = tmp;
    var order = items.map(function (x) { return x.book_id; });
    try {
      await postApi('/api/virtual/' + encodeURIComponent(O.cid) + '/items', { mode: 'reorder', order: order });
      d.items = items;
      renderColDetail();
    } catch (e) {
      errToast(e, '排序保存失败：');
      loadCollectionDetail();
    }
  }

  async function removeItem(i) {
    var d = O.cdetail; if (!d) return;
    var it = (d.items || [])[i];
    if (!it) return;
    if (!confirm('从合集移除《' + (it.title || it.label || '') + '》？\n（只移除合集归属，不会删除书库里的原书）')) return;
    try {
      await postApi('/api/virtual/' + encodeURIComponent(O.cid) + '/items', { mode: 'remove', book_ids: [it.book_id] });
      toast('已移除');
      await loadCollectionDetail();
    } catch (e) { errToast(e, '移除失败：'); }
  }

  /* ---------- 阅读队列（/api/virtual/<id>/queue） ---------- */
  async function loadCollectionQueue() {
    if (!O.cid) return;
    try {
      var d = await G.api('/api/virtual/' + encodeURIComponent(O.cid) + '/queue');
      O.queue = d || null;
    } catch (e) {
      O.queue = null;
    }
    renderColQueue();
  }

  function renderColQueue() {
    var host = document.getElementById('ov-col-queue');
    if (!host) return;
    var q = O.queue;
    var canWrite = !isGuest();
    if (!q) { host.innerHTML = '<div class="ov-msg">读取阅读队列…</div>'; return; }
    var items = q.items || [];
    if (!items.length) { host.innerHTML = '<div class="ov-msg">合集还没有书目。</div>'; return; }
    var head = '<div class="ov-head" style="margin-top:4px"><h4 style="margin:0">阅读队列</h4><span class="spacer"></span>' +
      '<span class="ov-sub">已读 ' + fmtNum(q.done_count || 0) + ' / ' + fmtNum(q.total || items.length) + '</span>' +
      (canWrite ? '<button class="btn ghost ov-toolbtn" data-ovact="q-next">下一卷</button>' : '') + '</div>';
    var rows = items.map(function (it, i) {
      var cur = q.current === it.book_id;
      var stSel = ['unread', 'reading', 'read'].map(function (s) {
        return '<option value="' + s + '"' + (it.status === s ? ' selected' : '') + '>' + escHtml(QSTATUS_META[s][0]) + '</option>';
      }).join('');
      return '<div class="ov-row-card" data-bid="' + escHtml(it.book_id) + '">' +
        '<div class="main"><div class="tt">' + (cur ? '● ' : '') + escHtml(it.title || '未命名') + '</div>' +
        '<div class="mt">' + escHtml(it.author || '未知作者') + '</div></div>' +
        '<div class="acts">' +
        '<select class="ov-toolbtn" data-qstatus="' + escHtml(it.book_id) + '"' + (canWrite ? '' : ' disabled') + '>' + stSel + '</select>' +
        (canWrite ? '<button class="btn ghost ov-toolbtn" data-ovact="q-current" data-id="' + escHtml(it.book_id) + '"' + (cur ? ' disabled' : '') + '>设为当前</button>' : '') +
        (canWrite ? '<button class="btn ghost ov-toolbtn" data-ovact="q-move" data-v="up" data-i="' + i + '"' + (i <= 0 ? ' disabled' : '') + ' aria-label="上移">↑</button>' : '') +
        (canWrite ? '<button class="btn ghost ov-toolbtn" data-ovact="q-move" data-v="down" data-i="' + i + '"' + (i >= items.length - 1 ? ' disabled' : '') + ' aria-label="下移">↓</button>' : '') +
        '</div></div>';
    }).join('');
    host.innerHTML = head + '<div class="ov-list">' + rows + '</div>';
  }

  async function saveQueue(patch) {
    if (!O.cid) return;
    try {
      var r = await postApi('/api/virtual/' + encodeURIComponent(O.cid) + '/queue', patch);
      O.queue = r || O.queue;
      renderColQueue();
    } catch (e) {
      errToast(e, '队列保存失败：');
      loadCollectionQueue();
    }
  }

  async function queueMove(i, dir) {
    var q = O.queue; if (!q) return;
    var items = (q.items || []).slice();
    var j = dir === 'up' ? i - 1 : i + 1;
    if (j < 0 || j >= items.length) return;
    var tmp = items[i]; items[i] = items[j]; items[j] = tmp;
    await saveQueue({ order: items.map(function (x) { return x.book_id; }) });
  }

  async function queueSetStatus(bid, st) {
    var m = {}; m[bid] = st;
    await saveQueue({ status: m });
  }

  async function queueSetCurrent(bid) {
    await saveQueue({ current: bid });
  }

  async function queueNextManual() {
    var q = O.queue; if (!q) return;
    var after = (q.current) || (q.items && q.items[0] && q.items[0].book_id) || '';
    try {
      var r = await postApi('/api/virtual/' + encodeURIComponent(O.cid) + '/queue/next', { after: after, mark_done: true });
      await loadCollectionQueue();
      if (r && r.next) {
        if (G.closeModal) G.closeModal();
        if (typeof G.openReader === 'function') G.openReader(r.next, {});
      } else {
        toast('合集已经读完啦');
      }
    } catch (e) { errToast(e, '接下一卷失败：'); }
  }

  /* 添加书目选择器 */
  function openPicker() {
    var d = O.cdetail; if (!d) return;
    O.pickerSel = {}; O.pickerQ = ''; O.pickerInCid = O.cid;
    modalCard('<div class="ov-wrap"><div id="ov-picker-host"><div class="ov-msg">正在读取书架…</div></div></div>');
    var inIds = {};
    (d.items || []).forEach(function (x) { inIds[x.book_id] = true; });
    var all = ((LS() && LS().books) || []).filter(function (b) { return b.kind === 'book' && !inIds[b.id]; });
    renderPicker(all);
  }

  function renderPicker(all) {
    var q = O.pickerQ.trim().toLowerCase();
    var list = all.filter(function (b) {
      if (!q) return true;
      return [b.title, b.name, b.author, b.series].filter(Boolean).join(' ').toLowerCase().indexOf(q) >= 0;
    });
    var host = document.getElementById('ov-picker-host');
    if (!host) return;
    var rows = list.map(function (b) {
      var sid = escHtml(b.id);
      var checked = O.pickerSel[b.id] ? ' checked' : '';
      return '<label class="ov-pick-row"><input type="checkbox" data-pid="' + sid + '"' + checked + ' aria-label="选择《' + escHtml(b.title || b.name || '') + '》">' +
        '<span class="main"><span class="tt">' + escHtml(b.title || b.name || '未命名') + '</span>' +
        '<div class="mt">' + escHtml(b.author || String(b.ext || '').toUpperCase()) + '</div></span></label>';
    }).join('');
    host.innerHTML =
      '<div class="ov-head"><h3>添加书目</h3><span class="spacer"></span><button class="btn ghost ov-toolbtn" data-ovact="picker-close">返回</button></div>' +
      '<div class="ov-filters"><input type="search" id="ov-picker-q" placeholder="搜索书架里的书…" value="' + escHtml(O.pickerQ) + '" aria-label="搜索要添加的书"></div>' +
      '<div class="ov-list">' + (rows || '<div class="ov-empty">没有可添加的书</div>') + '</div>' +
      '<div class="mrow"><span class="ov-msg" id="ov-picker-msg"></span><span class="spacer" style="flex:1"></span>' +
      '<button class="btn gold ov-toolbtn" data-ovact="picker-confirm">添加所选</button></div>';
  }

  async function confirmPicker() {
    var ids = Object.keys(O.pickerSel).filter(function (k) { return O.pickerSel[k]; });
    if (!ids.length) { toast('请先勾选要添加的书'); return; }
    var msg = document.getElementById('ov-picker-msg');
    if (msg) msg.textContent = '添加中…';
    try {
      await postApi('/api/virtual/' + encodeURIComponent(O.cid) + '/items', { mode: 'add', book_ids: ids });
      toast('已添加 ' + ids.length + ' 本');
      if (O.cid) await openCollectionDetail(O.cid); else await backToCollections();
    } catch (e) {
      if (msg) msg.textContent = '';
      errToast(e, '添加失败：');
    }
  }

  function openRename() {
    var d = O.cdetail; if (!d) return;
    var c = d.collection || {};
    var host = document.getElementById('ov-col-host');
    if (!host) return;
    host.innerHTML =
      '<div class="ov-head"><h3>重命名合集</h3><span class="spacer"></span><button class="btn ghost ov-toolbtn" data-ovact="back-col-detail">返回</button></div>' +
      '<div style="margin-top:12px">' +
        '<div class="ov-form-row"><label>名称</label><input id="ov-rename-name" value="' + escHtml(c.name || '') + '" maxlength="80" placeholder="合集名称（1–80 字）"></div>' +
        '<div class="ov-form-row"><label>作者</label><input id="ov-rename-author" value="' + escHtml(c.author || '') + '" placeholder="可选"></div>' +
        '<div class="ov-form-row"><label>简介</label><textarea id="ov-rename-desc" placeholder="可选">'+ escHtml(c.desc || '') + '</textarea></div>' +
        '<div class="mrow"><span class="ov-msg" id="ov-rename-msg"></span><span style="flex:1"></span>' +
        '<button class="btn ghost ov-toolbtn" data-ovact="back-col-detail">取消</button>' +
        '<button class="btn gold ov-toolbtn" data-ovact="rename-save">保存</button></div>' +
      '</div>';
  }

  async function saveRename() {
    var name = (document.getElementById('ov-rename-name').value || '').trim();
    var author = (document.getElementById('ov-rename-author').value || '').trim();
    var desc = (document.getElementById('ov-rename-desc').value || '').trim();
    if (!name) { var m = document.getElementById('ov-rename-msg'); if (m) m.textContent = '名称不能为空'; return; }
    try {
      await postApi('/api/virtual/' + encodeURIComponent(O.cid) + '/update', { name: name, author: author, desc: desc });
      toast('已保存');
      await loadCollectionDetail();
    } catch (e) { errToast(e, '保存失败：'); }
  }

  async function deleteCollection() {
    var d = O.cdetail; if (!d) return;
    var c = d.collection || {};
    if (!confirm('删除合集《' + (c.name || '') + '》？\n（只删除合集定义，不会删除任何书籍与阅读记录）')) return;
    try {
      await postApi('/api/virtual/' + encodeURIComponent(O.cid) + '/delete', {});
      toast('合集已删除');
      O.cid = null;
      await backToCollections();
    } catch (e) { errToast(e, '删除失败：'); }
  }

  async function backToCollections() {
    O.ctab = 'mine';
    openCollections();
  }

  /* ============================================================
   * 9. 连续阅读（包装全局 openReader / closeReader，不破坏原流程）
   * ============================================================ */
  var VC = { active: false, cid: null, items: [], index: -1 };

  async function startContinuous(cid) {
    var d;
    try { d = await G.api('/api/virtual/' + encodeURIComponent(cid)); }
    catch (e) { errToast(e, '打开合集失败：'); return; }
    var items = (d.items || []).map(function (it) {
      return { book_id: it.book_id, title: it.title || it.label || '', status: it.status, pct: +it.pct || 0 };
    });
    // 阅读队列存在时，按队列顺序与状态排
    try {
      var q = await G.api('/api/virtual/' + encodeURIComponent(cid) + '/queue');
      if (q && q.items && q.items.length) {
        var byId = {};
        items.forEach(function (x) { byId[x.book_id] = x; });
        items = q.items.map(function (qi) {
          var b = byId[qi.book_id];
          if (!b) return null;
          // 队列状态 read 对齐 VC 既有的 done 口径
          var qs = qi.status === 'read' ? 'done' : qi.status;
          return { book_id: b.book_id, title: b.title, status: qs, pct: b.pct };
        }).filter(Boolean);
      }
    } catch (e) { /* 队列不可用时沿用合集顺序 */ }
    if (!items.length) { toast('这个合集还没有书目'); return; }
    var idx = items.findIndex(function (x) { return x.status === 'reading'; });
    if (idx < 0) idx = items.findIndex(function (x) { return x.status !== 'done'; });
    if (idx < 0) idx = 0;
    VC = { active: true, cid: cid, items: items, index: idx };
    if (G.closeModal) G.closeModal();
    if (typeof G.openReader === 'function') G.openReader(items[idx].book_id, {});
  }

  async function advanceNext() {
    if (!VC.active) return;
    var cur = VC.items[VC.index];
    var nextId = null;
    // 优先阅读队列接口：按队列顺序 / 状态接下一卷，并把当前卷标记已读
    try {
      var qr = await postApi('/api/virtual/' + encodeURIComponent(VC.cid) + '/queue/next',
        { after: cur.book_id, mark_done: true });
      nextId = qr && qr.next;
    } catch (e) { nextId = null; }
    // 队列接口不可用（旧数据 / 访客 / 接口失败）时回退原 /next 行为
    if (!nextId) {
      try {
        var d = await G.api('/api/virtual/' + encodeURIComponent(VC.cid) + '/next?book_id=' + encodeURIComponent(cur.book_id));
        nextId = d && d.next;
      } catch (e) { nextId = null; }
    }
    if (!nextId) { toast('合集已经读完啦'); VC.active = false; return; }
    var ni = VC.items.findIndex(function (x) { return x.book_id === nextId; });
    if (ni >= 0) VC.index = ni;
    var title = ni >= 0 ? VC.items[ni].title : '';
    toast('已进入合集下一本《' + title + '》');
    if (typeof G.openReader === 'function') G.openReader(nextId, {});
  }

  function readerFinished() {
    if (!VC.active) return false;
    var cur = VC.items[VC.index];
    if (!cur) return false;
    if (cur.status === 'done' || cur.pct >= 99.9) return true;
    // 阅读器处于最后一章（若 R 全局可读）
    try {
      if (typeof R !== 'undefined' && R && R.open && R.total && R.idx >= R.total - 1) return true;
    } catch (e) {}
    return false;
  }

  function wrapReaderHooks() {
    if (typeof G.openReader === 'function' && !G.__ovOpenReaderWrapped) {
      var origOpen = G.openReader;
      G.openReader = function (id, opt) {
        var r = origOpen.apply(this, arguments);
        try {
          if (VC.active) {
            var i = VC.items.findIndex(function (x) { return x.book_id === id; });
            if (i >= 0) VC.index = i;
            else { VC.active = false; VC.cid = null; VC.items = []; VC.index = -1; }
          }
        } catch (e) {}
        return r;
      };
      G.__ovOpenReaderWrapped = true;
    }
    if (typeof G.closeReader === 'function' && !G.__ovCloseReaderWrapped) {
      var origClose = G.closeReader;
      G.closeReader = function () {
        var wasActive = VC.active;
        var finished = readerFinished();
        var more = wasActive && VC.index >= 0 && VC.index < VC.items.length - 1;
        origClose.apply(this, arguments);
        if (wasActive && finished && more) {
          setTimeout(advanceNext, 150);
        } else if (wasActive && !finished) {
          VC.active = false; VC.cid = null; VC.items = []; VC.index = -1;
        }
      };
      G.__ovCloseReaderWrapped = true;
    }
    // 拦截「下一章」：在最后一章时若处于合集连续阅读，则直接翻到下一本
    document.addEventListener('click', function (e) {
      if (!VC.active) return;
      var t = e.target && e.target.closest ? e.target.closest('#r-next') : null;
      if (!t) return;
      var atEnd = false;
      try {
        if (typeof R !== 'undefined' && R && R.open && R.total) atEnd = R.idx >= R.total - 1;
      } catch (err) { atEnd = false; }
      if (atEnd) {
        e.preventDefault();
        e.stopImmediatePropagation();
        advanceNext();
      }
    }, true);
  }

  /* ============================================================
   * 10. 事件委托（本模块自有 data-ovact，避免与 app.js 冲突）
   * ============================================================ */
  function onAction(el) {
    var act = el.dataset.ovact;
    if (!act) return;
    var v = el.dataset.v;
    var id = el.dataset.id;
    var i = el.dataset.i != null ? +el.dataset.i : null;

    switch (act) {
      case 'tab-overview': openOverview(); break;
      case 'tab-collections': O.ctab = 'mine'; openCollections(); break;
      case 'tab-merge':
        if (typeof window.SHUGE_OPEN_MERGE === 'function') window.SHUGE_OPEN_MERGE();
        else toast('合并成书模块尚未加载');
        break;
      case 'refresh': refreshAll(); break;
      case 'open-book': openBookDetail(id); break;
      case 'back-list': openOverview(); break;
      case 'load-more': loadPreview(O.previewOffset, false); break;
      case 'open-read': if (typeof G.openReader === 'function') { G.closeModal(); G.openReader(id, {}); } break;
      case 'page': {
        var p = +v;
        var totalPages = Math.max(1, Math.ceil(O.total / O.pageSize));
        if (p >= 1 && p <= totalPages && p !== O.page) { O.page = p; loadBooks(); }
        break;
      }
      case 'ctab': O.ctab = v; renderCollectionTabs(); if (v === 'mine') loadCollections(); else loadSuggestions(); break;
      case 'open-col': openCollectionDetail(id); break;
      case 'create-sug': createFromSuggestion(+i); break;
      case 'open-picker': openPicker(); break;
      case 'picker-close': if (O.cid) openCollectionDetail(O.cid); else backToCollections(); break;
      case 'picker-confirm': confirmPicker(); break;
      case 'move': moveItem(i, v); break;
      case 'remove-item': removeItem(i); break;
      case 'q-move': queueMove(i, v); break;
      case 'q-current': queueSetCurrent(id); break;
      case 'q-next': queueNextManual(); break;
      case 'rename-col': openRename(); break;
      case 'rename-save': saveRename(); break;
      case 'delete-col': deleteCollection(); break;
      case 'back-cols': backToCollections(); break;
      case 'back-col-detail': loadCollectionDetail(); break;
      case 'continuous': startContinuous(O.cid); break;
    }
  }

  function createFromSuggestion(gi) {
    var g = O.groups[gi]; if (!g) return;
    var items = g.items || [];
    if (isGuest()) { toast('访客账号不能新建合集'); return; }
    var name = (g.name || '').trim();
    var author = (g.author || '').trim();
    // 轻确认弹窗：预填组名 / 作者，可改
    modalCard(
      '<div class="ov-wrap"><h3>建为合集</h3>' +
      '<div class="ov-form-row" style="margin-top:10px"><label>名称</label><input id="ov-cr-name" value="' + escHtml(name) + '" maxlength="80"></div>' +
      '<div class="ov-form-row"><label>作者</label><input id="ov-cr-author" value="' + escHtml(author) + '"></div>' +
      '<div class="ov-msg">将收录 ' + fmtNum(items.length) + ' 本：' + escHtml(items.slice(0, 5).map(function (x) { return x.title; }).join('、')) + (items.length > 5 ? ' 等' : '') + '</div>' +
      '<div class="mrow"><span class="ov-msg" id="ov-cr-msg"></span><span style="flex:1"></span>' +
      '<button class="btn ghost" data-toolact="close">取消</button>' +
      '<button class="btn gold" data-ovact="create-confirm" data-i="' + gi + '">创建合集</button></div></div>');
  }

  async function confirmCreate(gi) {
    var g = O.groups[gi]; if (!g) return;
    var name = (document.getElementById('ov-cr-name').value || '').trim();
    var author = (document.getElementById('ov-cr-author').value || '').trim();
    if (!name) { var m = document.getElementById('ov-cr-msg'); if (m) m.textContent = '名称不能为空'; return; }
    var bookIds = (g.items || []).map(function (x) { return x.id; });
    try {
      var d = await postApi('/api/virtual/create', { name: name, author: author, book_ids: bookIds });
      toast('合集《' + name + '》已创建');
      if (d && d.id) { O.ctab = 'mine'; openCollectionDetail(d.id); }
      else backToCollections();
    } catch (e) { errToast(e, '创建失败：'); }
  }

  function bindEvents() {
    document.addEventListener('click', function (e) {
      var el = e.target && e.target.closest ? e.target.closest('[data-ovact]') : null;
      if (!el) return;
      // 特殊：创建确认按钮（在 modalCard 内）
      if (el.dataset.ovact === 'create-confirm') { confirmCreate(+el.dataset.i); return; }
      onAction(el);
    });
    // 筛选 / 搜索输入（防抖）
    var debounceTimer = null;
    document.addEventListener('input', function (e) {
      var t = e.target;
      if (!t || !t.id) return;
      if (t.id === 'ov-q') {
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(function () { O.q = t.value.trim(); O.page = 1; loadBooks(); }, 250);
      } else if (t.id === 'ov-sq') {
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(function () { O.sq = t.value; runBookSearch(); }, 250);
      } else if (t.id === 'ov-sug-q') {
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(function () { O.pickerQ = t.value; loadSuggestions(); }, 250);
      } else if (t.id === 'ov-picker-q') {
        O.pickerQ = t.value;
        var inIds = {};
        ((O.cdetail && O.cdetail.items) || []).forEach(function (x) { inIds[x.book_id] = true; });
        var all = ((LS() && LS().books) || []).filter(function (b) { return b.kind === 'book' && !inIds[b.id]; });
        renderPicker(all);
        var nb = document.getElementById('ov-picker-q'); if (nb) { nb.focus(); nb.setSelectionRange(nb.value.length, nb.value.length); }
      } else if (t.id === 'ov-cr-name' || t.id === 'ov-cr-author') {
        // 占位：由确认按钮读取
      }
    });
    document.addEventListener('change', function (e) {
      var t = e.target;
      if (!t) return;
      if (t.dataset && t.dataset.pid) { O.pickerSel[t.dataset.pid] = t.checked; return; }
      if (t.dataset && t.dataset.qstatus) { queueSetStatus(t.dataset.qstatus, t.value); return; }
      if (!t.id) return;
      if (t.id === 'ov-status') { O.status = t.value; O.page = 1; loadBooks(); }
      else if (t.id === 'ov-ext') { O.ext = t.value; O.page = 1; loadBooks(); }
      else if (t.id === 'ov-sort') { O.sort = t.value; O.page = 1; loadBooks(); }
    });
    // 回车触发搜索
    document.addEventListener('keydown', function (e) {
      var t = e.target;
      if (e.key === 'Enter' && t && t.id === 'ov-q') { O.q = t.value.trim(); O.page = 1; loadBooks(); }
      else if (e.key === 'Enter' && t && t.id === 'ov-sq') { O.sq = t.value; runBookSearch(); }
      else if ((e.key === 'Enter' || e.key === ' ') && t && t.closest && !['INPUT', 'SELECT', 'TEXTAREA', 'BUTTON', 'A'].includes(t.tagName)) {
        var row = t.closest('[data-ovact="open-book"], [data-ovact="open-col"]');
        if (row) { e.preventDefault(); onAction(row); }
      }
    });
  }

  /* ============================================================
   * 11. 启动
   * ============================================================ */
  function boot() {
    if (!hasGlobals()) { setTimeout(boot, 80); return; }
    injectStyle();
    addNav();
    bindEvents();
    wrapReaderHooks();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
