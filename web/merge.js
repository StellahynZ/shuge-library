/*
 * 星流书阁 P3 前端：合并成书（web/merge.js）
 * 纯本地、经典脚本（非 module）；依赖 app.js 暴露的全局：
 *   api / post / toast / esc / $ / $$ / modalCard / closeModal / S / errToast / refreshData
 * 零外域资源；所有用户内容渲染前 esc 转义；键盘可操作。
 * 契约：p0-p4-契约.md 第 0、1、5、6、7 节。
 */
(function () {
  'use strict';
  if (window.__MG_LOADED__) return;
  window.__MG_LOADED__ = true;

  /* ---------- 兜底工具（不依赖 app.js 加载顺序） ---------- */
  const g$ = function (sel) { return document.querySelector(sel); };
  const g$$ = function (sel) { return Array.from(document.querySelectorAll(sel)); };
  const gEsc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };

  // 与 app.js 保持一致的分类表
  const COMIC_EXT = ['cbz', 'cbc', 'cbr', 'cb7', 'cbt', 'cba'];
  const TEXT_EXT = ['epub', 'ibooks', 'oebzip', 'kepub', 'txt', 'md', 'markdown', 'fb2', 'fbz', 'html', 'htm', 'xhtml',
    'htmlz', 'txtz', 'docx', 'docm', 'odt', 'rtf', 'umd', 'mobi', 'prc', 'pdb', 'azw', 'azw3',
    'azw8', 'kf8', 'mobi8', 'azw4', 'kfx', 'doc', 'lit', 'lrf', 'lrs', 'tcr', 'snb', 'pml', 'pmlz', 'rb', 'oeb', 'chm',
    'djvu', 'djv', 'xps', 'oxps'];

  const FORMAT_LABEL = { epub: 'EPUB', txt: 'TXT' };
  const FORMAT_DESC = {
    epub: 'EPUB 电子书（文字书合并为一本带目录的 EPUB）',
    txt: 'TXT 纯文本（合并为一个 UTF-8 文本文件）'
  };

  const MG = {
    books: [],          // 候选书（原始对象）
    selected: [],      // 有序待合并
    q: '',
    format: 'epub',
    title: '', author: '', series: '',
    preview: null,     // 最近一次预览结果
    execResult: null,  // 最近一次执行成功结果 {name, relpath}
    batches: [],
    busy: false,
    loaded: false
  };

  /* ---------- 环境兼容（app.js 的函数挂在全局；const 状态走全局词法作用域） ---------- */
  function hasApi() { try { return typeof api === 'function'; } catch (e) { return false; } }
  function hasPost() { try { return typeof post === 'function'; } catch (e) { return false; } }
  function apiP(path, opt) {
    if (hasApi()) { try { return api(path, opt); } catch (e) { return Promise.reject(e); } }
    return Promise.reject(new Error('前端环境尚未就绪，请稍候再试'));
  }
  function postP(path, body) {
    if (hasPost()) { try { return post(path, body); } catch (e) { return Promise.reject(e); } }
    return Promise.reject(new Error('前端环境尚未就绪，请稍候再试'));
  }
  function toastP(msg, opt) { try { if (typeof toast === 'function') toast(msg, opt); } catch (e) {} }
  function escP(s) { try { if (typeof esc === 'function') return esc(s); } catch (e) {} return gEsc(s); }
  function closeModalP() { try { if (typeof closeModal === 'function') closeModal(); } catch (e) {} }
  function refreshBooksP() {
    try { if (typeof refreshData === 'function') refreshData(true); } catch (e) {}
  }
  function isGuest() {
    let a = {};
    try { if (typeof S !== 'undefined') a = S.auth || {}; } catch (e) {}
    const role = (a.user && a.user.role) || a.user_role;
    return !!(a.share_mode && role === 'guest');
  }

  /* ---------- 分类与展示 ---------- */
  function mgType(b) {
    const ext = String(b.ext || '').toLowerCase();
    if (COMIC_EXT.indexOf(ext) >= 0 || b.kind === 'comic') return 'comic';
    if (b.kind === 'archive') return 'archive';
    if (TEXT_EXT.indexOf(ext) >= 0) return 'text';
    return 'other';
  }
  function fmtWc(n) {
    n = +n || 0;
    if (!n) return '';
    return n >= 10000 ? (n / 10000).toFixed(1) + ' 万字' : n + ' 字';
  }
  function fmtSize(n) {
    n = +n || 0;
    if (n < 1024) return n + ' B';
    if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
    if (n < 1073741824) return (n / 1048576).toFixed(1) + ' MB';
    return (n / 1073741824).toFixed(2) + ' GB';
  }
  function fmtDate(ts) {
    if (!ts) return '';
    if (typeof ts === 'number') {
      try { return new Date(ts < 1e12 ? ts * 1000 : ts).toLocaleString(); } catch (e) { return String(ts); }
    }
    return String(ts);
  }
  function extLabel(b) {
    return FORMAT_LABEL[String(b.ext || '').toUpperCase()] || String(b.ext || '').toUpperCase() || '—';
  }
  function bookMeta(b) {
    const parts = [extLabel(b)];
    const wc = fmtWc(b.wc || b.chars);
    if (b.chapters) parts.push(b.chapters + ' 章');
    else if (wc) parts.push(wc);
    if (b.pages) parts.push(b.pages + ' 页');
    if (b.size) parts.push(fmtSize(b.size));
    return parts.join(' · ');
  }
  function selIdSet() {
    const s = {};
    MG.selected.forEach(function (b) { s[String(b.id)] = true; });
    return s;
  }
  function matchBook(b, q) {
    if (!q) return true;
    const hay = [b.title, b.name, b.author, b.series, b.relpath]
      .map(function (x) { return String(x || '').toLowerCase(); }).join(' ');
    return hay.indexOf(q) >= 0;
  }
  function fmtState() {
    // 候选仅为可提取文本的书，EPUB / TXT 均可用；未选书时不高亮
    const ok = MG.selected.length > 0;
    return { epub: ok, txt: ok };
  }
  function bodyIds() { return MG.selected.map(function (b) { return b.id; }); }

  /* ---------- 数据加载 ---------- */
  async function loadCandidates() {
    let list = [];
    try {
      const r = await apiP('/api/books?kind=book&limit=300');
      list = r.items || [];
    } catch (e) { /* 接口未就绪时候选区如实留空 */ }
    MG.books = list.filter(function (b) { return mgType(b) === 'text' && !b.broken; });
  }
  async function mgLoadBatches() {
    try {
      const r = await apiP('/api/merge/batches?limit=20');
      MG.batches = (r && r.items) || [];
    } catch (e) { MG.batches = []; }
  }

  /* ---------- 行渲染 ---------- */
  function candRow(b) {
    const guest = isGuest();
    return '<div class="mg-row">' +
      '<div class="nm"><div class="mg-title">' + escP(b.title || b.name || '未命名') + '</div>' +
      '<div class="mg-meta">' + escP(bookMeta(b)) + '</div></div>' +
      '<span class="mg-tag">' + escP(extLabel(b)) + '</span>' +
      '<button type="button" class="btn ghost" data-mg="add" data-id="' + escP(b.id) + '"' + (guest ? ' disabled' : '') + '>加入</button>' +
    '</div>';
  }
  function selRow(b, i) {
    const guest = isGuest();
    const last = i === MG.selected.length - 1;
    return '<div class="mg-row">' +
      '<span class="mg-idx">' + (i + 1) + '</span>' +
      '<div class="nm"><div class="mg-title">' + escP(b.title || b.name || '未命名') + '</div>' +
      '<div class="mg-meta">' + escP(bookMeta(b)) + '</div></div>' +
      '<div class="mg-ops">' +
        '<button type="button" data-mg="up" data-id="' + escP(b.id) + '"' + (i === 0 || guest ? ' disabled' : '') + ' aria-label="上移" title="上移">↑</button>' +
        '<button type="button" data-mg="down" data-id="' + escP(b.id) + '"' + (last || guest ? ' disabled' : '') + ' aria-label="下移" title="下移">↓</button>' +
        '<button type="button" data-mg="rm" data-id="' + escP(b.id) + '"' + (guest ? ' disabled' : '') + ' aria-label="移除" title="移除">✕</button>' +
      '</div></div>';
  }
  function fmtRadio(st, key) {
    const ok = st[key];
    return '<label class="mg-fmt-opt' + (ok ? '' : ' disabled') + '"' + (ok ? '' : ' aria-disabled="true"') + '>' +
      '<input type="radio" name="mg-fmt" value="' + key + '"' + (MG.format === key ? ' checked' : '') +
        (ok ? '' : ' disabled') + ' data-mg="fmt" data-v="' + key + '"> ' +
      '<span><b>' + escP(FORMAT_LABEL[key]) + '</b><span class="mg-meta"> ' + escP(FORMAT_DESC[key]) + '</span></span></label>';
  }
  function previewHtml(p) {
    if (!p) return '';
    const v = p.volumes || [];
    const parts = ['<div class="mg-prev">'];
    const meta = [];
    if (p.book_count != null) meta.push(p.book_count + ' 本');
    if (p.total_chars != null) meta.push('共 ' + fmtWc(p.total_chars));
    if (p.total_chapters != null) meta.push(p.total_chapters + ' 章');
    if (p.total_pages != null) meta.push(p.total_pages + ' 页');
    parts.push('<div class="v2-msg">输出文件：<b>' + escP(p.out_name || '') + '</b>' +
      (meta.length ? ' · ' + escP(meta.join(' · ')) : '') + '</div>');
    if (v.length) {
      parts.push('<div class="mg-box" style="max-height:140px"><div class="v2-item">卷列表</div>' +
        v.map(function (x, i) {
          const m = [x.author || '作者未知', extLabel(x)];
          if (x.chapters != null) m.push(x.chapters + ' 章');
          if (x.chars != null) m.push(fmtWc(x.chars));
          if (x.pages != null) m.push(x.pages + ' 页');
          return '<div class="mg-row"><span class="mg-idx">' + (i + 1) + '</span><div class="nm">' +
            '<div class="mg-title">' + escP(x.title || '未命名') + '</div>' +
            '<div class="mg-meta">' + escP(m.join(' · ')) + '</div></div></div>';
        }).join('') + '</div>');
    }
    const sample = p.sample || [];
    if (sample.length) {
      parts.push('<h4>样章片段</h4>');
      parts.push(sample.slice(0, 3).map(function (s) {
        return '<div class="mg-sample-title">' + escP(s.title || '正文') + '</div>' +
          '<div class="mg-sample">' + escP(s.preview || '') + '</div>';
      }).join(''));
    }
    const warnings = p.warnings || [];
    if (warnings.length) {
      parts.push('<div class="mg-warn">' + warnings.map(function (w) { return '· ' + escP(w); }).join('<br>') + '</div>');
    }
    parts.push('</div>');
    return parts.join('');
  }
  function batchesHtml() {
    if (!MG.batches.length) return '<div class="v2-msg">还没有合并记录。</div>';
    const guest = isGuest();
    return '<div class="mg-box">' + MG.batches.map(function (x) {
      const undone = !!x.undone;
      const meta = [x.out_name || '', extLabel({ ext: x.format }), x.book_count != null ? x.book_count + ' 本' : '', fmtDate(x.created_at)]
        .filter(Boolean).join(' · ');
      return '<div class="mg-row' + (undone ? ' undone' : '') + '">' +
        '<div class="nm"><div class="mg-title">' + escP(x.title || '未命名') +
        (undone ? ' <span class="mg-tag">已撤销</span>' : '') + '</div>' +
        '<div class="mg-meta">' + escP(meta) + '</div></div>' +
        (undone ? '' : '<button type="button" class="btn ghost" data-mg="undo" data-id="' + escP(x.batch_id) + '"' + (guest ? ' disabled' : '') + '>撤销</button>') +
      '</div>';
    }).join('') + '</div>';
  }

  /* ---------- 主体渲染 ---------- */
  function renderBody() {
    const body = g$('#mg-body');
    if (!body) return;
    const st = fmtState();
    const guest = isGuest();
    const selIds = selIdSet();
    const q = MG.q.trim().toLowerCase();
    const cands = MG.books.filter(function (b) { return !selIds[String(b.id)] && matchBook(b, q); });

    let html = '<h3>合并成书</h3>' +
      '<div class="v2-msg">把多本书按顺序物理合并为一本新书；原书不动，成品保存在书库的「_已转换/合集」目录。</div>';
    if (guest) html += '<div class="mg-warn">当前为访客（只读）身份，不能执行合并与撤销。</div>';

    html += '<h4>1. 选择书籍 <span class="mg-meta">（已选 ' + MG.selected.length + ' 本）</span></h4>' +
      '<div class="form-row"><label>搜索</label><input id="mg-q" type="search" placeholder="书名 / 作者 / 系列" value="' + escP(MG.q) + '"' + (guest ? ' disabled' : '') + '></div>' +
      '<div class="mg-box" id="mg-cands">' +
        (cands.length ? cands.map(candRow).join('') : '<div class="v2-item"><span class="mt">没有可加入的书。</span></div>') +
      '</div>';

    html += '<h4>2. 合并顺序</h4>' +
      '<div class="mg-box" id="mg-sel">' +
        (MG.selected.length ? MG.selected.map(selRow).join('') : '<div class="v2-item"><span class="mt">还没有选书，先在上方点「加入」。</span></div>') +
      '</div>';

    html += '<h4>3. 输出设置</h4>' +
      '<div class="mg-formats" role="radiogroup" aria-label="输出格式">' +
        fmtRadio(st, 'epub') + fmtRadio(st, 'txt') + '</div>';
    if (!MG.selected.length) {
      html += '<div class="v2-msg">先选择书籍，可合并为 EPUB 或 TXT。</div>';
    } else {
      html += '<div class="v2-msg">所选均为文字书，可合并为 EPUB 或 TXT。</div>';
    }

    html += '<div class="form-row"><label>书名</label><input id="mg-title" maxlength="80" placeholder="合并后的书名（可留空）" value="' + escP(MG.title) + '"></div>' +
      '<div class="form-row"><label>作者</label><input id="mg-author" maxlength="60" placeholder="可留空" value="' + escP(MG.author) + '"></div>' +
      '<div class="form-row"><label>系列</label><input id="mg-series" maxlength="60" placeholder="可留空" value="' + escP(MG.series) + '"></div>';

    const busy = MG.busy ? ' disabled' : '';
    html += '<div class="mrow">' +
      '<button type="button" class="btn" data-mg="preview"' + busy + '>预览</button>' +
      '<button type="button" class="btn gold" data-mg="exec"' + busy + (guest ? ' disabled' : '') + '>开始合并</button>' +
      '<button type="button" class="btn ghost" data-mg="close">关闭</button>' +
    '</div>' +
    '<div class="v2-msg" id="mg-msg"></div>' +
    '<div id="mg-preview">' + previewHtml(MG.preview) + '</div>' +
    '<div id="mg-exec-msg">' + (MG.execResult ? '<div class="mg-ok">已生成并入库：<b>' + escP(MG.execResult.name || '') + '</b>' +
      (MG.execResult.relpath ? '<div class="mg-meta">位置：' + escP(MG.execResult.relpath) + '</div>' : '') + '</div>' : '') + '</div>' +
    '<h4>最近合并记录</h4>' +
    '<div id="mg-batches">' + batchesHtml() + '</div>';

    body.innerHTML = html;

    // 恢复输入焦点场景：搜索框聚焦
    const qEl = g$('#mg-q');
    if (qEl && document.activeElement && document.activeElement.id === 'mg-q') qEl.focus();
  }

  /* ---------- 动作 ---------- */
  function move(id, dx) {
    const i = MG.selected.findIndex(function (b) { return String(b.id) === String(id); });
    const j = i + dx;
    if (i < 0 || j < 0 || j >= MG.selected.length) return;
    const item = MG.selected.splice(i, 1)[0];
    MG.selected.splice(j, 0, item);
    MG.preview = null; MG.execResult = null;
    renderBody();
  }
  function autoTitle() {
    if (!MG.title.trim() && MG.selected.length) {
      const first = MG.selected[0];
      MG.title = first.title || first.name || '';
    }
  }
  function collectMeta() {
    return {
      book_ids: bodyIds(),
      format: MG.format,
      title: MG.title.trim(),
      author: MG.author.trim(),
      series: MG.series.trim()
    };
  }
  function needBaseCheck() {
    if (MG.selected.length < 2) { toastP('请至少选择 2 本书再继续'); return false; }
    const st = fmtState();
    if (!st[MG.format]) { toastP('当前所选书籍类型不适合此输出格式，请先调整选择'); return false; }
    return true;
  }
  async function mgPreview() {
    if (!needBaseCheck()) return;
    MG.busy = true; renderBody();
    let msg = g$('#mg-msg');
    try {
      const r = await postP('/api/merge/preview', collectMeta());
      MG.preview = (r && r.preview) || r;
      if (msg) msg.textContent = '预览完成（未写入文件）。';
    } catch (e) {
      MG.preview = null;
      if (msg) msg.textContent = '';
      toastP((e && e.human) || (e && e.message) || '预览失败');
    } finally { MG.busy = false; renderBody(); }
  }
  async function mgExecute() {
    if (!needBaseCheck()) return;
    if (MG.busy) return;
    MG.busy = true; renderBody();
    try {
      const r = await postP('/api/merge/execute', collectMeta());
      if (r && r.error) { toastP(r.error); return; }
      toastP((r && r.message) || '已生成并入库《' + (r && r.name || MG.title) + '》', { ms: 5000 });
      MG.preview = null;
      MG.execResult = { name: (r && r.name) || MG.title, relpath: (r && r.relpath) || '' };
      await mgLoadBatches();
      refreshBooksP();
    } catch (e) {
      MG.execResult = null;
      toastP((e && e.human) || (e && e.message) || '合并失败');
    } finally { MG.busy = false; renderBody(); }
  }
  async function mgUndo(bid) {
    if (!confirm('撤销这批合并：将删除本次生成的合集文件与对应入库记录，原书不动。确定继续吗？')) return;
    MG.busy = true; renderBody();
    try {
      const r = await postP('/api/merge/undo', { batch_id: bid });
      if (r && r.error) { toastP(r.error); }
      else {
        toastP((r && r.message) || '已撤销');
        await mgLoadBatches();
        refreshBooksP();
      }
    } catch (e) {
      toastP((e && e.human) || (e && e.message) || '撤销失败');
    } finally { MG.busy = false; renderBody(); }
  }
  function mgAction(act, el) {
    const id = el.dataset.id;
    if (act === 'close') return closeModalP();
    if (act === 'fmt') { MG.format = el.dataset.v; MG.preview = null; MG.execResult = null; renderBody(); return; }
    if (act === 'add') {
      const b = MG.books.find(function (x) { return String(x.id) === String(id); });
      if (b && !selIdSet()[String(id)]) {
        MG.selected.push(b);
        const st = fmtState();
        if (!st[MG.format]) MG.format = 'epub';
        MG.preview = null; MG.execResult = null;
        autoTitle();
        renderBody();
      }
      return;
    }
    if (act === 'rm') {
      MG.selected = MG.selected.filter(function (x) { return String(x.id) !== String(id); });
      const st = fmtState();
      if (!st[MG.format]) MG.format = 'epub';
      MG.preview = null; MG.execResult = null;
      renderBody();
      return;
    }
    if (act === 'up') { move(id, -1); return; }
    if (act === 'down') { move(id, 1); return; }
    if (act === 'preview') { mgPreview(); return; }
    if (act === 'exec') { mgExecute(); return; }
    if (act === 'undo') { mgUndo(id); return; }
  }

  /* ---------- 弹窗 ---------- */
  async function openMergeModal() {
    injectStyle();
    const inner = '<div id="mg-body"></div>';
    if (typeof window.modalCard === 'function') window.modalCard(inner, 'mg-card');
    else {
      const m = g$('#modal');
      if (m) { m.innerHTML = '<div class="v2-card mg-card"><button class="mclose" data-toolact="close">✕</button>' + inner + '</div>'; m.classList.add('on'); }
    }
    renderBody();
    if (!MG.loaded) {
      await Promise.all([loadCandidates(), mgLoadBatches()]);
      MG.loaded = true;
      renderBody();
    }
  }

  /* ---------- 事件绑定（委托，不替换 #modal 本体） ---------- */
  document.addEventListener('click', function (e) {
    const el = e.target && e.target.closest ? e.target.closest('[data-mg]') : null;
    if (!el || !g$('#mg-body')) return;
    e.preventDefault();
    mgAction(el.dataset.mg, el);
  });
  document.addEventListener('input', function (e) {
    const t = e.target;
    if (!t || !t.id) return;
    if (t.id === 'mg-q') { MG.q = t.value; renderCandsOnly(); }
    else if (t.id === 'mg-title') { MG.title = t.value; MG.preview = null; MG.execResult = null; }
    else if (t.id === 'mg-author') { MG.author = t.value; MG.preview = null; MG.execResult = null; }
    else if (t.id === 'mg-series') { MG.series = t.value; MG.preview = null; MG.execResult = null; }
  });
  document.addEventListener('change', function (e) {
    const t = e.target;
    if (!t || !g$('#mg-body')) return;
    if (t.name === 'mg-fmt' && t.dataset.mg === 'fmt') {
      MG.format = t.dataset.v; MG.preview = null; MG.execResult = null; renderBody();
    }
  });
  function renderCandsOnly() {
    const box = g$('#mg-cands');
    if (!box) return;
    const selIds = selIdSet();
    const q = MG.q.trim().toLowerCase();
    const cands = MG.books.filter(function (b) { return !selIds[String(b.id)] && matchBook(b, q); });
    box.innerHTML = cands.length ? cands.map(candRow).join('') : '<div class="v2-item"><span class="mt">没有可加入的书。</span></div>';
  }

  /* ---------- 样式注入 ---------- */
  function injectStyle() {
    if (g$('#mg-style')) return;
    const st = document.createElement('style');
    st.id = 'mg-style';
    st.textContent = [
      '.mg-box{max-height:200px;overflow:auto;border:1px solid var(--line);border-radius:8px;margin-top:6px}',
      '.mg-row{display:flex;gap:8px;align-items:center;padding:8px 10px;border-bottom:1px solid var(--line)}',
      '.mg-row:last-child{border-bottom:none}',
      '.mg-row .nm{flex:1;min-width:0}',
      '.mg-title{font-size:12.5px;color:var(--tx);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}',
      '.mg-meta{color:var(--tx3);font-size:11.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '.mg-idx{color:var(--tx3);font-size:11.5px;min-width:20px;text-align:center}',
      '.mg-ops{display:flex;gap:4px;flex:none}',
      '.mg-ops button{min-width:34px;min-height:34px;padding:4px 8px;border:1px solid var(--line);border-radius:7px;background:var(--bg);color:var(--tx2);font-size:12px}',
      '.mg-ops button:disabled{opacity:.4;cursor:not-allowed}',
      '.mg-tag{font-size:10.5px;border:1px solid var(--line);border-radius:5px;padding:1px 6px;color:var(--tx3);flex:none}',
      '.mg-formats{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 10px}',
      '.mg-fmt-opt{display:flex;gap:6px;align-items:center;padding:7px 10px;border:1px solid var(--line);border-radius:8px;font-size:12.5px;cursor:pointer;flex:1 1 180px}',
      '.mg-fmt-opt.disabled{opacity:.45;cursor:not-allowed}',
      '.mg-fmt-opt input{accent-color:var(--gold);flex:none}',
      '.mg-sample{white-space:pre-wrap;font-size:12px;color:var(--tx2);background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:10px;max-height:140px;overflow:auto;margin:4px 0 10px}',
      '.mg-sample-title{font-size:12px;color:var(--gold2);margin:8px 0 2px}',
      '.mg-warn{color:var(--red);font-size:12px;margin-top:8px}',
      '.mg-ok{color:var(--green);font-size:13px;margin-top:8px}',
      '.mg-row.undone{opacity:.45}',
      '.mg-row button{min-height:34px}'
    ].join('\n');
    document.head.appendChild(st);
  }

  /* ---------- 入口：统一由「书库总览」顶部页签调用，不单独占侧栏 ---------- */
  window.SHUGE_OPEN_MERGE = openMergeModal;

  function boot() {
    injectStyle();
    window.SHUGE_OPEN_MERGE = openMergeModal;
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
