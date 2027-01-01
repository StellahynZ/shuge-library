/* ============================================================
 * 星流书阁 · 投递箱（P0 局域网投递 / P4 任务查看）
 *
 * 同一份脚本承担两个场景：
 *   - 桌面端（location.pathname !== '/inbox'）：侧栏入口 + 弹窗，
 *     状态查看 / 二维码 / 局域网地址 / 倒计时 / 待处理队列处理。
 *   - 手机端（location.pathname === '/inbox'）：独立投递页，
 *     令牌上传（多选文件 + 拍照）、进度与重试、处理状态轮询。
 *
 * 经典脚本（非 module）；桌面端复用 app.js 暴露的全局，手机端自带
 * 轻量实现。零外域资源，所有用户内容渲染前经 esc() 转义。
 * ============================================================ */
(function () {
  'use strict';

  var win = window;
  var doc = document;

  // 桌面端 app.js 的全局是经典脚本顶层 const/function，不挂在 window 上；
  // 这里用 typeof 守卫取裸引用，手机端（无 app.js）时安全回退到本地实现。
  var hasApp = (typeof S !== 'undefined');
  var Sg = hasApp ? S : null;
  var appToast = (hasApp && typeof toast === 'function') ? toast : null;
  var appModalCard = (hasApp && typeof modalCard === 'function') ? modalCard : null;
  var appCloseModal = (hasApp && typeof closeModal === 'function') ? closeModal : null;

  /* ---------------- 基础工具 ---------------- */

  function $(s, r) { return (r || doc).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || doc).querySelectorAll(s)); }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function fmtSize(n) {
    n = +n || 0;
    if (n < 1024) return n + ' B';
    if (n < 1048576) return (n / 1024).toFixed(n < 10240 ? 1 : 0) + ' KB';
    if (n < 1073741824) return (n / 1048576).toFixed(1) + ' MB';
    return (n / 1073741824).toFixed(2) + ' GB';
  }

  function relTime(ts) {
    if (!ts) return '—';
    var diff = Date.now() / 1000 - (+ts || 0);
    if (diff < 60) return '刚刚';
    if (diff < 3600) return Math.floor(diff / 60) + ' 分钟前';
    if (diff < 86400) return Math.floor(diff / 3600) + ' 小时前';
    if (diff < 86400 * 2) return '昨天';
    return Math.floor(diff / 86400) + ' 天前';
  }

  function fmtClock(sec) {
    sec = Math.max(0, Math.round(+sec || 0));
    var m = Math.floor(sec / 60), s = sec % 60;
    var p = function (x) { return String(x).padStart(2, '0'); };
    return p(m) + ':' + p(s);
  }

  function localToast(msg) {
    var t = $('#toast') || $('#ib-mtoast');
    if (!t) {
      t = doc.createElement('div');
      t.id = 'ib-mtoast';
      t.className = 'ib-mtoast';
      doc.body.appendChild(t);
    }
    t.textContent = msg;
    t.classList.add('on');
    clearTimeout(t._tm);
    t._tm = setTimeout(function () { t.classList.remove('on'); }, 2600);
  }
  function toast(msg) {
    if (appToast) { appToast(msg); return; }
    localToast(msg);
  }

  /* 桌面端注入投递箱专属样式（沿用主题变量；手机页样式在 inbox.html 内联） */
  function injectDesktopStyle() {
    if ($('#ib-style')) return;
    var st = doc.createElement('style');
    st.id = 'ib-style';
    st.textContent = [
      '.ib-open-box{margin-top:10px}',
      '.ib-open-box .hint{margin-top:10px}',
      '.ib-queue-head{display:flex;align-items:baseline;gap:10px;margin-top:14px}',
      '.ib-queue-head .mt{color:var(--tx3);font-size:11.5px}',
      '.ib-batch{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0}',
      '.ib-check{display:flex;align-items:center;gap:8px;font-size:12.5px;color:var(--tx2)}',
      '.ib-check input[type=checkbox]{accent-color:var(--gold)}',
      '.ib-row{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border-bottom:1px solid var(--line)}',
      '.ib-row:last-child{border-bottom:none}',
      '.ib-main{flex:1;min-width:0}',
      '.ib-name{font-size:13.5px;word-break:break-all;line-height:1.5}',
      '.ib-meta{font-size:11.5px;color:var(--tx3);margin-top:2px;display:flex;flex-wrap:wrap;gap:6px;align-items:center}',
      '.ib-ops{display:flex;flex-direction:column;gap:8px;flex:none}',
      '.ib-act{height:34px;border:1px solid var(--line2);border-radius:9px;background:var(--bg);color:var(--tx);font-size:12.5px;padding:0 8px}',
      '.ib-badge{display:inline-flex;align-items:center;border-radius:999px;padding:1px 9px;font-size:11px;line-height:1.7}',
      '.ib-badge.pend{background:var(--gold-dim);color:var(--gold2)}',
      '.ib-badge.ok{background:rgba(138,167,145,.18);color:var(--green)}',
      '.ib-badge.mute{background:var(--gold-dim);color:var(--tx3)}',
      '.ib-badge.err{background:rgba(201,113,92,.18);color:var(--red)}',
      '.ib-result{font-size:11.5px;color:var(--tx2);margin-top:4px;line-height:1.6;word-break:break-word}',
      '.ib-empty{padding:18px 12px;text-align:center;color:var(--tx3);font-size:12.5px}',
      '.ib-cb-wrap{flex:none;padding-top:3px}',
      '.ib-apply,.ib-rm{padding:5px 10px;font-size:12px}',
      '.ib-rej-head{margin-top:14px;font-size:12.5px;color:var(--gold2);letter-spacing:.08em}',
      '.ib-rej-list{margin-top:6px}',
      '.ib-rej-row{display:flex;gap:10px;align-items:flex-start;padding:8px 12px;border-bottom:1px solid var(--line);font-size:12px}',
      '.ib-rej-row:last-child{border-bottom:none}',
      '.ib-rej-name{flex:1;min-width:0;word-break:break-all;color:var(--tx)}',
      '.ib-rej-reason{flex:1.4;min-width:0;word-break:break-all;color:var(--red)}',
      '.ib-rej-time{flex:none;color:var(--tx3);font-size:11.5px}'
    ].join('\n');
    doc.head.appendChild(st);
  }

  /* ---------------- 请求封装 ----------------
   * 后端错误体可能是 {"error":...} 或 {"message":...}，这里都取人话，
   * 如实把后端中文提示抛给界面展示。 */

  function apiErr(j, status) {
    j = j || {};
    var msg = j.message || j.error || ('请求没有成功（HTTP ' + status + '）');
    var e = new Error(msg);
    e.code = j.code || '';
    e.human = msg;
    return e;
  }

  function ibFetch(path, opt) {
    opt = opt || {};
    var headers = {};
    var k;
    if (opt.headers) { for (k in opt.headers) headers[k] = opt.headers[k]; }
    if (Sg && Sg.csrf) headers['X-CSRF-Token'] = Sg.csrf;
    var init = { method: opt.method || 'GET', headers: headers, credentials: 'same-origin' };
    if (opt.body != null) init.body = opt.body;
    return fetch(path, init).then(function (r) {
      return r.text().then(function (txt) {
        var j = {};
        try { j = txt ? JSON.parse(txt) : {}; } catch (e) { j = {}; }
        if (!r.ok) throw apiErr(j, r.status);
        return j;
      });
    });
  }

  function ibPost(path, body) {
    return ibFetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    });
  }

  var KIND_LABEL = { book: '书籍', comic: '漫画', archive: '压缩包', other: '其他' };
  var SOURCE_LABEL = { phone: '手机', desktop: '电脑' };
  var ACTION_LABEL = { import: '入库为书', extract: '解压整理', to_epub: '转 EPUB', ignore: '忽略' };

  // 明显不适合转 EPUB 的格式（前端仅做提示，最终能否转换交由后端返回中文结论）
  var EPUB_UNSUPPORTED_EXT = {
    epub: 1, pdf: 1, cbz: 1, cbc: 1, cbr: 1, cb7: 1, cbt: 1, cba: 1, zip: 1, rar: 1, '7z': 1,
    tar: 1, gz: 1, bz2: 1, xz: 1, ico: 1, jpg: 1, jpeg: 1, png: 1, gif: 1, webp: 1
  };

  function extOf(name) {
    var m = String(name || '').toLowerCase().match(/\.([a-z0-9]+)$/);
    return m ? m[1] : '';
  }

  var IS_MOBILE = location.pathname === '/inbox';

  /* ============================================================
   * 桌面端：侧栏入口 + 弹窗
   * ============================================================ */

  var IB = {
    open: false,
    state: null,
    pending: [],
    recent: [],
    rejected: [],
    selected: {},
    busy: false,
    remain: 0,
    timer: null,
    poll: null,
    onModalClick: null,
    onModalKey: null
  };

  function desktopBoot() {
    // 访客/手机只读账号不显示电脑端投递箱入口；投递箱只允许本机管理员开启和操作。
    try {
      if (typeof S !== 'undefined' && S.auth && S.auth.share_mode &&
          S.auth.user && S.auth.user.role === 'guest') return;
    } catch (e) {}
    injectDesktopStyle();
    var tries = 0;
    (function wait() {
      var side = $('#side');
      if (side) { injectEntry(side); return; }
      if (++tries > 60) return;
      setTimeout(wait, 100);
    })();
  }

  function injectEntry(side) {
    if ($('#nav-inbox', side)) return;
    var el = doc.createElement('div');
    el.id = 'nav-inbox';
    el.className = 'nav-item';
    el.setAttribute('role', 'button');
    el.setAttribute('tabindex', '0');
    el.innerHTML =
      '<svg viewBox="0 0 24 24" aria-hidden="true"><polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/></svg>' +
      '<span>投递箱</span><span class="n" id="ib-count" hidden></span>';
    el.addEventListener('click', function () { openInboxModal(); });
    el.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openInboxModal(); }
    });
    var foot = $('.side-foot', side);
    side.insertBefore(el, foot || null);
    refreshCount();
    setInterval(function () { if (!IB.open) refreshCount(); }, 15000);
  }

  function stopTimers() {
    if (IB.poll) { clearInterval(IB.poll); IB.poll = null; }
    stopCountdown();
  }

  function stopCountdown() {
    if (IB.timer) { clearInterval(IB.timer); IB.timer = null; }
  }

  function openInboxModal() {
    if (IB.open) return;
    IB.open = true;
    stopTimers();
    var inner =
      '<h3>投递箱</h3>' +
      '<div class="v2-msg" id="ib-status">正在读取状态…</div>' +
      '<div id="ib-body"></div>';
    if (appModalCard) {
      appModalCard(inner, 'inbox-card');
    } else {
      fallbackModal(inner);
    }
    bindModalClose();
    refreshState();
    IB.poll = setInterval(refreshState, 3000);
  }

  function fallbackModal(inner) {
    var m = $('#modal');
    if (!m) {
      m = doc.createElement('div');
      m.id = 'modal';
      doc.body.appendChild(m);
    }
    m.innerHTML = '<div class="v2-card inbox-card"><button class="mclose" data-toolact="close" aria-label="关闭">✕</button>' + inner + '</div>';
    m.classList.add('on');
  }

  function bindModalClose() {
    var modal = $('#modal');
    if (!modal) return;
    IB.onModalClick = function (e) {
      if (e.target.closest('[data-toolact="close"]')) closeInbox();
    };
    IB.onModalKey = function (e) { if (e.key === 'Escape') closeInbox(); };
    modal.addEventListener('click', IB.onModalClick);
    doc.addEventListener('keydown', IB.onModalKey);
  }

  function closeInbox() {
    IB.open = false;
    stopTimers();
    var modal = $('#modal');
    if (modal && IB.onModalClick) modal.removeEventListener('click', IB.onModalClick);
    if (IB.onModalKey) doc.removeEventListener('keydown', IB.onModalKey);
    IB.onModalClick = null; IB.onModalKey = null;
    if (appCloseModal) appCloseModal();
    else if (modal) modal.classList.remove('on');
  }

  function refreshState() {
    if (!IB.open) return;
    ibFetch('/api/inbox/state').then(function (st) {
      if (!IB.open) return;
      IB.state = st || {};
      IB.pending = st.pending || [];
      IB.recent = st.recent || [];
      IB.rejected = st.rejected || [];
      renderBody();
      updateCount();
    }).catch(function (e) {
      if (!IB.open) return;
      var st = $('#ib-status');
      if (st) {
        st.className = 'v2-msg';
        st.style.color = 'var(--red)';
        st.textContent = '读取状态失败：' + (e.human || e.message);
      }
      var body = $('#ib-body');
      if (body) body.innerHTML = '';
    });
  }

  function updateCount() {
    var n = IB.pending.length;
    var c = $('#ib-count');
    if (c) { c.hidden = !n; c.textContent = n; }
  }

  function refreshCount() {
    ibFetch('/api/inbox/state').then(function (st) {
      if (IB.open) return;
      var n = (st && st.pending || []).length;
      var c = $('#ib-count');
      if (c) { c.hidden = !n; c.textContent = n; }
    }).catch(function () {});
  }

  function renderBody() {
    var st = IB.state || {};
    if (!st.open) { renderClosed(); return; }
    renderOpen(st);
  }

  function renderClosed() {
    var status = $('#ib-status');
    if (status) {
      status.className = 'v2-msg';
      status.style.color = '';
      status.textContent = '投递箱当前未开启。手机和电脑连同一个 Wi-Fi，打开后可把文件先暂存到待处理队列，确认后再入库，不会直接写进书库。';
    }
    var body = $('#ib-body');
    if (!body) return;
    body.innerHTML =
      '<div class="ib-open-box">' +
        '<div class="form-row"><label>有效期</label>' +
        '<select id="ib-ttl" class="sel" aria-label="有效期">' +
          '<option value="10">10 分钟</option>' +
          '<option value="30">30 分钟</option>' +
          '<option value="60">1 小时</option>' +
          '<option value="120">2 小时</option>' +
        '</select></div>' +
        '<div class="mrow"><button class="btn gold" id="ib-open-btn">打开投递箱</button></div>' +
        '<div class="hint">一次性投递码仅本机 / 同一局域网可用；关闭、过期或服务重启后失效。仅在这台电脑上的管理员可以开启。</div>' +
      '</div>';
    var btn = $('#ib-open-btn', body);
    if (btn) btn.addEventListener('click', openInbox);
  }

  function openInbox() {
    var ttlEl = $('#ib-ttl');
    var ttl = parseInt(ttlEl ? ttlEl.value : '10', 10) || 10;
    var btn = $('#ib-open-btn');
    if (btn) btn.disabled = true;
    ibPost('/api/inbox/open', { ttl_minutes: ttl }).then(function () {
      if (!IB.open) return;
      return refreshState();
    }).catch(function (e) {
      if (btn) btn.disabled = false;
      var status = $('#ib-status');
      if (status) {
        status.className = 'v2-msg';
        status.style.color = 'var(--red)';
        status.textContent = e.human || e.message;
      }
    });
  }

  function renderOpen(st) {
    var remaining = Math.max(0, Math.round(st.remaining || 0));
    var status = $('#ib-status');
    if (status) {
      status.className = 'v2-msg';
      status.style.color = '';
      status.textContent = '投递箱已开启，手机扫码或访问下方地址即可上传。文件先进入待处理队列，不会直接入库。';
    }
    var body = $('#ib-body');
    if (!body) return;
    var qr = st.qr_svg || '';
    body.innerHTML =
      '<div class="pair-grid">' +
        '<div class="pair-qr" id="ib-qr" aria-live="polite">' + (qr || '<div class="hint" style="padding:16px">暂无二维码</div>') + '</div>' +
        '<div class="pair-side">' +
          '<div class="pair-timer" id="ib-timer">有效期 ' + fmtClock(remaining) + '</div>' +
          '<div class="lan-row"><code id="ib-url" style="flex:1;word-break:break-all;font-size:11px">' + esc(st.url || '') + '</code>' +
          '<button class="btn ghost" id="ib-copy">复制</button></div>' +
          '<div class="mrow" style="margin-top:8px"><button class="btn" id="ib-close-box">关闭投递箱</button></div>' +
          '<div class="hint">投递码关闭、过期或服务重启后立即失效；手机上传的文件会出现在下方队列。</div>' +
        '</div>' +
      '</div>' +
      '<div class="ib-queue-head"><h4>待处理队列</h4><span class="mt" id="ib-counts"></span></div>' +
      '<div class="ib-batch">' +
        '<label class="ib-check"><input type="checkbox" id="ib-all"> 全选</label>' +
        '<select id="ib-batch-action" aria-label="批量处理方式">' +
          '<option value="import">入库为书</option>' +
          '<option value="extract">解压整理</option>' +
          '<option value="to_epub">转 EPUB</option>' +
          '<option value="ignore">忽略</option>' +
        '</select>' +
        '<button class="btn" id="ib-batch-run">批量处理</button>' +
        '<button class="btn" id="ib-batch-epub">全部转 EPUB</button>' +
        '<button class="btn ghost" id="ib-batch-remove">丢弃所选</button>' +
        '<button class="btn ghost" id="ib-clear-done">清空已处理</button>' +
      '</div>' +
      '<div class="v2-list" id="ib-list"></div>' +
      '<div id="ib-rej-wrap"></div>';

    IB.remain = remaining;
    startCountdown();

    var copyBtn = $('#ib-copy', body);
    if (copyBtn) copyBtn.addEventListener('click', copyUrl);
    var closeBox = $('#ib-close-box', body);
    if (closeBox) closeBox.addEventListener('click', closeBoxOpen);
    var all = $('#ib-all', body);
    if (all) all.addEventListener('change', onSelectAll);
    var run = $('#ib-batch-run', body);
    if (run) run.addEventListener('click', batchRun);
    var rm = $('#ib-batch-remove', body);
    if (rm) rm.addEventListener('click', batchRemove);
    var clr = $('#ib-clear-done', body);
    if (clr) clr.addEventListener('click', clearDone);
    var epubAll = $('#ib-batch-epub', body);
    if (epubAll) epubAll.addEventListener('click', batchToEpub);

    renderList();
    renderRejected();
  }

  function startCountdown() {
    stopCountdown();
    IB.timer = setInterval(function () {
      IB.remain = Math.max(0, IB.remain - 1);
      var t = $('#ib-timer');
      if (t) t.textContent = '有效期 ' + fmtClock(IB.remain);
      if (IB.remain <= 0) { stopCountdown(); refreshState(); }
    }, 1000);
  }

  function copyUrl() {
    var u = ($('#ib-url') || {}).textContent || '';
    if (!u) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(u).then(function () { toast('链接已复制'); }, function () { toast('复制失败，请手动复制'); });
    } else {
      var ta = doc.createElement('textarea');
      ta.value = u; doc.body.appendChild(ta); ta.select();
      try { doc.execCommand('copy'); toast('链接已复制'); } catch (e) { toast('复制失败，请手动复制'); }
      ta.remove();
    }
  }

  function closeBoxOpen() {
    ibPost('/api/inbox/close', {}).then(function () {
      toast('投递箱已关闭');
      refreshState();
    }).catch(function (e) { toast(e.human || e.message); });
  }

  function statusBadge(it) {
    if (it.status === 'pending') return '<span class="ib-badge pend">待处理</span>';
    if (it.status === 'processed') return '<span class="ib-badge ok">' + esc(ACTION_LABEL[it.action] || '已处理') + '</span>';
    if (it.status === 'ignored') return '<span class="ib-badge mute">已忽略</span>';
    if (it.status === 'failed') return '<span class="ib-badge err">失败</span>';
    return '<span class="ib-badge mute">' + esc(it.status || '') + '</span>';
  }

  function rowHtml(it, canAct) {
    var checked = IB.selected[it.id] ? 'checked' : '';
    var meta = fmtSize(it.size) + ' · ' + (KIND_LABEL[it.kind] || '其他') + ' · ' +
      (SOURCE_LABEL[it.source] || it.source || '—') + ' · ' + relTime(it.added_at);
    var result = '';
    if (it.status === 'failed' && it.error) result = '<div class="ib-result">失败原因：' + esc(it.error) + '</div>';
    else if (it.message) result = '<div class="ib-result">' + esc(it.message) + '</div>';
    var ops;
    if (canAct) {
      ops = '<select class="ib-act" aria-label="处理方式">' +
        '<option value="import">入库为书</option>' +
        '<option value="extract">解压整理</option>' +
        '<option value="to_epub">转 EPUB</option>' +
        '<option value="ignore">忽略</option></select>' +
        '<button class="btn ghost ib-apply">处理</button>';
    } else {
      ops = '<button class="btn ghost ib-rm">移除</button>';
    }
    return '<div class="ib-row' + (canAct ? '' : ' done') + '" data-id="' + esc(it.id) + '">' +
      '<label class="ib-check ib-cb-wrap"><input type="checkbox" class="ib-cb" ' + checked + ' ' + (canAct ? '' : 'disabled') + '></label>' +
      '<div class="ib-main"><div class="ib-name" title="' + esc(it.name) + '">' + esc(it.name) + '</div>' +
      '<div class="ib-meta">' + esc(meta) + ' ' + statusBadge(it) + '</div>' + result + '</div>' +
      '<div class="ib-ops">' + ops + '</div></div>';
  }

  function renderList() {
    var list = $('#ib-list');
    if (!list) return;
    if (!IB.pending.length && !IB.recent.length) {
      list.innerHTML = '<div class="ib-empty">队列为空，手机上传后会显示在这里。</div>';
      var c0 = $('#ib-counts');
      if (c0) c0.textContent = '';
      return;
    }
    var html = '';
    IB.pending.forEach(function (it) { html += rowHtml(it, true); });
    IB.recent.forEach(function (it) { html += rowHtml(it, false); });
    list.innerHTML = html;

    $$('.ib-row', list).forEach(function (row) {
      var id = row.dataset.id;
      var it = IB.pending.concat(IB.recent).find(function (x) { return x.id === id; });
      var cb = $('.ib-cb', row);
      if (cb) cb.addEventListener('change', function () { IB.selected[id] = cb.checked; });
      var actSel = $('.ib-act', row);
      var applyBtn = $('.ib-apply', row);
      if (applyBtn) applyBtn.addEventListener('click', function () {
        var act = actSel.value;
        if (act === 'to_epub' && it && EPUB_UNSUPPORTED_EXT[extOf(it.name)]) {
          toast('《' + it.name + '》格式通常无法转为 EPUB，仍将提交，结果以电脑端提示为准');
        }
        processItems([id], act);
      });
      var rm = $('.ib-rm', row);
      if (rm) rm.addEventListener('click', function () { removeItems([id]); });
    });

    var counts = $('#ib-counts');
    if (counts) counts.textContent = '待处理 ' + IB.pending.length + ' · 已结束 ' + IB.recent.length;
  }

  function onSelectAll(e) {
    var checked = e.target.checked;
    IB.pending.forEach(function (it) { IB.selected[it.id] = checked; });
    $$('.ib-cb').forEach(function (cb) { if (!cb.disabled) cb.checked = checked; });
  }

  function selectedIds() {
    return IB.pending.filter(function (it) { return IB.selected[it.id]; }).map(function (it) { return it.id; });
  }

  function processItems(ids, action) {
    if (!ids.length) { toast('请先勾选要处理的文件'); return; }
    if (IB.busy) return;
    IB.busy = true;
    ibPost('/api/inbox/process', { ids: ids, action: action }).then(function (r) {
      IB.busy = false;
      var res = r.results || [];
      var okN = res.filter(function (x) { return x.ok; }).length;
      var failN = res.length - okN;
      if (failN === 0) toast('已处理 ' + okN + ' 项');
      else toast('处理完成：成功 ' + okN + ' 项，失败 ' + failN + ' 项');
      res.forEach(function (x) { if (!x.ok && x.error) toast(x.error); });
      IB.selected = {};
      refreshState();
    }).catch(function (e) { IB.busy = false; toast(e.human || e.message); });
  }

  function batchRun() {
    var ids = selectedIds();
    if (!ids.length) { toast('请先勾选要处理的文件'); return; }
    var actSel = $('#ib-batch-action');
    processItems(ids, actSel ? actSel.value : 'import');
  }

  function batchRemove() {
    var ids = selectedIds();
    if (!ids.length) { toast('请先勾选要丢弃的文件'); return; }
    removeItems(ids);
  }

  function batchToEpub() {
    if (!IB.pending.length) { toast('待处理队列为空'); return; }
    var ids = IB.pending.map(function (x) { return x.id; });
    var bad = IB.pending.filter(function (x) { return EPUB_UNSUPPORTED_EXT[extOf(x.name)]; });
    if (bad.length) toast('其中 ' + bad.length + ' 项格式通常无法转 EPUB，结果以电脑端提示为准');
    processItems(ids, 'to_epub');
  }

  function renderRejected() {
    var wrap = $('#ib-rej-wrap');
    if (!wrap) return;
    var rej = (IB.rejected || []).slice(0, 10);
    if (!rej.length) { wrap.innerHTML = ''; return; }
    var html = '<div class="ib-rej-head">最近被拒的投递</div><div class="v2-list ib-rej-list">';
    rej.forEach(function (r) {
      var reason = r.reason || r.error || r.message || '未说明原因';
      var t = relTime(r.added_at || r.time || r.processed_at);
      html += '<div class="ib-rej-row">' +
        '<span class="ib-rej-name" title="' + esc(r.name || '未命名文件') + '">' + esc(r.name || '未命名文件') + '</span>' +
        '<span class="ib-rej-reason">' + esc(reason) + '</span>' +
        '<span class="ib-rej-time">' + esc(t) + '</span></div>';
    });
    html += '</div>';
    wrap.innerHTML = html;
  }

  function removeItems(ids) {
    ibPost('/api/inbox/remove', { ids: ids }).then(function (r) {
      toast('已丢弃 ' + ((r && r.removed) || ids.length) + ' 项');
      IB.selected = {};
      refreshState();
    }).catch(function (e) { toast(e.human || e.message); });
  }

  function clearDone() {
    var scopes = ['processed', 'ignored', 'failed'];
    var chain = Promise.resolve();
    scopes.forEach(function (sc) {
      chain = chain.then(function () { return ibPost('/api/inbox/clear', { scope: sc }); });
    });
    chain.then(function () {
      toast('已清空已结束条目');
      IB.selected = {};
      refreshState();
    }).catch(function (e) { toast(e.human || e.message); });
  }

  /* ============================================================
   * 手机端：/inbox 独立投递页
   * ============================================================ */

  var M = null;

  function mobileBoot() {
    var params = new URLSearchParams(location.search);
    var token = params.get('t') || '';
    M = {
      token: token,
      files: [],
      local: [],
      remain: 0,
      busy: false,
      dead: false,
      seq: 0,
      poll: null
    };
    renderMobileShell();
    if (!token) {
      showMobileDead('缺少投递码：请在电脑上打开投递箱后，用手机扫描二维码进入本页。');
      return;
    }
    bindMobileInputs();
    refreshMobileState();
    M.poll = setInterval(refreshMobileState, 3000);
  }

  function renderMobileShell() {
    if ($('#ib-m-page')) return;
    doc.body.innerHTML =
      '<div class="ib-m-page">' +
        '<header class="ib-m-head"><span class="ib-m-title">星流书阁 · 投递箱</span>' +
        '<span class="ib-m-sub" id="ib-m-sub">正在连接…</span></header>' +
        '<section class="ib-m-card" id="ib-m-status-card"><div id="ib-m-status" class="ib-m-status"></div></section>' +
        '<section class="ib-m-actions">' +
          '<button type="button" class="ib-m-btn" id="ib-m-pick">选择文件</button>' +
          '<button type="button" class="ib-m-btn" id="ib-m-cam">拍照</button>' +
        '</section>' +
        '<section class="ib-m-card"><div class="ib-m-list" id="ib-m-list"></div></section>' +
        '<p class="ib-m-hint">文件先暂存到电脑待处理队列，由电脑确认后再入库；同一 Wi-Fi / 局域网内可用，不经过互联网。</p>' +
      '</div>' +
      '<input type="file" id="ib-m-file" multiple accept=".epub,.ibooks,.oebzip,.kepub,.txt,.pdf,.mobi,.azw,.azw3,.azw8,.kf8,.mobi8,.azw4,.kfx,.prc,.pdb,.fb2,.fbz,.html,.htm,.xhtml,.htmlz,.txtz,.docx,.docm,.doc,.odt,.rtf,.md,.markdown,.lrs,.pml,.pmlz,.umd,.lit,.lrf,.tcr,.snb,.rb,.oeb,.chm,.cbz,.cbc,.cbr,.cb7,.cbt,.cba,.zip,.rar,.7z,.tar,.tgz,.gz,.bz2,.xz" style="display:none">' +
      '<input type="file" id="ib-m-cam-input" accept="image/*" capture="environment" style="display:none">';
  }

  function bindMobileInputs() {
    var pick = $('#ib-m-pick');
    var cam = $('#ib-m-cam');
    var fileInput = $('#ib-m-file');
    var camInput = $('#ib-m-cam-input');
    if (pick) pick.addEventListener('click', function () { if (fileInput) fileInput.click(); });
    if (cam) cam.addEventListener('click', function () { if (camInput) camInput.click(); });
    if (fileInput) fileInput.addEventListener('change', function () {
      if (fileInput.files && fileInput.files.length) addFiles(fileInput.files);
      fileInput.value = '';
    });
    if (camInput) camInput.addEventListener('change', function () {
      if (camInput.files && camInput.files.length) addFiles(camInput.files);
      camInput.value = '';
    });
  }

  function showMobileDead(msg) {
    M.dead = true;
    if (M.poll) { clearInterval(M.poll); M.poll = null; }
    var status = $('#ib-m-status');
    if (status) {
      status.className = 'ib-m-status dead';
      status.textContent = msg || '投递码已失效，请在电脑上重新打开投递箱。';
    }
    var actions = $('.ib-m-actions');
    if (actions) actions.style.display = 'none';
    var list = $('#ib-m-list');
    if (list) list.innerHTML = '';
  }

  function refreshMobileState() {
    if (M.dead) return;
    ibFetch('/api/inbox/mobile/state?t=' + encodeURIComponent(M.token)).then(function (st) {
      if (M.dead) return;
      M.files = st.files || [];
      M.remain = Math.max(0, Math.round(st.remaining || 0));
      renderMobileMeta(st);
      renderMobileList();
    }).catch(function (e) {
      var code = e.code || '';
      if (code === 'SH-INBOX-002' || /失效|过期|已关闭|无效/.test(e.human || '')) {
        showMobileDead(e.human || '投递码已失效，请在电脑上重新打开投递箱。');
      } else {
        mobileToast(e.human || '状态刷新失败');
      }
    });
  }

  function renderMobileMeta(st) {
    var sub = $('#ib-m-sub');
    var status = $('#ib-m-status');
    var pending = (st.counts && st.counts.pending) != null ? st.counts.pending : M.files.length;
    if (sub) sub.textContent = '同一 Wi-Fi 下安全传输';
    if (status) {
      var left = fmtClock(M.remain);
      status.innerHTML = '剩余有效期 <b>' + left + '</b> · 队列待处理 <b>' + pending + '</b>';
    }
  }

  function addFiles(fileList) {
    Array.prototype.slice.call(fileList).forEach(function (f) {
      M.local.push({
        id: 'L' + (++M.seq),
        file: f,
        name: f.name || '未命名文件',
        size: f.size || 0,
        status: 'queued',
        progress: 0,
        error: '',
        item: null
      });
    });
    renderMobileList();
    pump();
  }

  function pump() {
    if (M.busy || M.dead) return;
    var next = M.local.find(function (x) { return x.status === 'queued' || (x.status === 'failed' && x.retry); });
    if (!next) return;
    M.busy = true;
    uploadOne(next).finally(function () { M.busy = false; pump(); });
  }

  function uploadOne(entry) {
    entry.status = 'uploading';
    entry.progress = 0;
    entry.error = '';
    entry.retry = false;
    renderMobileList();
    return new Promise(function (resolve) {
      var xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/inbox/mobile/upload?t=' + encodeURIComponent(M.token));
      xhr.setRequestHeader('X-File-Name', encodeURIComponent(entry.name));
      xhr.setRequestHeader('Content-Type', 'application/octet-stream');
      xhr.timeout = 600000;
      xhr.upload.onprogress = function (e) {
        if (e.lengthComputable && e.total) {
          entry.progress = Math.round(e.loaded / e.total * 100);
          renderMobileList();
        }
      };
      xhr.onload = function () {
        var j = {};
        try { j = JSON.parse(xhr.responseText || '{}'); } catch (e) { j = {}; }
        if (xhr.status >= 200 && xhr.status < 300 && j.ok) {
          entry.status = 'uploaded';
          entry.item = j.item || null;
          if (j.duplicate) entry.error = '重复文件，已在队列中';
          refreshMobileState();
        } else {
          entry.status = 'failed';
          entry.error = j.message || j.error || ('上传失败（HTTP ' + xhr.status + '）');
        }
        renderMobileList();
        resolve();
      };
      xhr.onerror = function () {
        entry.status = 'failed';
        entry.error = '网络错误，未能上传';
        renderMobileList();
        resolve();
      };
      xhr.ontimeout = function () {
        entry.status = 'failed';
        entry.error = '上传超时，请重试';
        renderMobileList();
        resolve();
      };
      xhr.send(entry.file);
    });
  }

  function mobileStatusText(entry, it) {
    if (entry) {
      if (entry.status === 'queued') return '等待上传';
      if (entry.status === 'uploading') return '上传中 ' + entry.progress + '%';
      if (entry.status === 'failed') return '上传失败';
    }
    if (!it) return '已上传';
    if (it.status === 'pending') return '待电脑处理';
    if (it.status === 'processed') return ACTION_LABEL[it.action] || '已处理';
    if (it.status === 'ignored') return '已忽略';
    if (it.status === 'failed') return '处理失败';
    return it.status || '—';
  }

  function mergeEntries() {
    var byId = {};
    M.files.forEach(function (f) { byId[f.id] = f; });
    var rows = [];
    M.local.forEach(function (l) {
      var it = (l.item && byId[l.item.id]) || null;
      if (!it && l.item) it = l.item;
      rows.push({ local: l, it: it });
    });
    M.files.forEach(function (f) {
      var exists = M.local.some(function (l) { return l.item && l.item.id === f.id; });
      if (!exists) rows.push({ local: null, it: f });
    });
    return rows;
  }

  function renderMobileList() {
    var list = $('#ib-m-list');
    if (!list) return;
    var rows = mergeEntries();
    if (!rows.length) {
      list.innerHTML = '<div class="ib-m-empty">还没有文件，点上方按钮选择手机里的书或压缩包。</div>';
      return;
    }
    var html = '';
    rows.forEach(function (row) {
      var l = row.local, it = row.it || {};
      var id = (l && l.id) || it.id;
      var name = (l && l.name) || it.name || '未命名文件';
      var size = l ? l.size : it.size;
      var cls = l ? l.status : (it.status || 'pending');
      var statusText = mobileStatusText(l, it);
      var progress = l && l.status === 'uploading' ? l.progress : null;
      var result = '';
      var errText = it.error || (l && l.error) || '';
      var isLocalFail = !!l && l.status === 'failed';
      if (it.status === 'failed' && errText) result = '<div class="ib-m-result">失败原因：' + esc(errText) + '</div>';
      else if (it.message) result = '<div class="ib-m-result">' + esc(it.message) + '</div>';
      else if (l && l.error) result = '<div class="ib-m-result">' + (isLocalFail ? '诊断原因：' : '备注：') + esc(l.error) + '</div>';
      var bar = progress != null
        ? '<div class="ib-m-bar"><i style="width:' + progress + '%"></i></div>' : '';
      var ops = '';
      if (l && l.status === 'failed') {
        ops = '<button type="button" class="ib-m-mini" data-act="retry" data-id="' + esc(id) + '">重试</button>';
      }
      if (it.status === 'pending') {
        ops += '<button type="button" class="ib-m-mini" data-act="remove" data-id="' + esc(it.id) + '">移除</button>';
      }
      html += '<div class="ib-m-row ' + esc(cls) + '" data-id="' + esc(id) + '">' +
        '<div class="ib-m-main"><div class="ib-m-name" title="' + esc(name) + '">' + esc(name) + '</div>' +
        '<div class="ib-m-meta">' + fmtSize(size) + ' · <span class="ib-m-st">' + esc(statusText) + '</span></div>' +
        bar + result + '</div>' +
        '<div class="ib-m-ops">' + ops + '</div></div>';
    });
    list.innerHTML = html;

    $$('.ib-m-row', list).forEach(function (row) {
      var id = row.dataset.id;
      var retry = $('[data-act="retry"]', row);
      var rm = $('[data-act="remove"]', row);
      if (retry) retry.addEventListener('click', function () {
        var l = M.local.find(function (x) { return x.id === id; });
        if (l) { l.retry = true; renderMobileList(); pump(); }
      });
      if (rm) rm.addEventListener('click', function () { removeMobile(rm.dataset.id); });
    });
  }

  function removeMobile(id) {
    ibPost('/api/inbox/mobile/remove?t=' + encodeURIComponent(M.token), { ids: [id] }).then(function () {
      M.local = M.local.filter(function (x) { return !(x.item && x.item.id === id); });
      refreshMobileState();
    }).catch(function (e) { mobileToast(e.human || e.message); });
  }

  function mobileToast(msg) { toast(msg); }

  /* ---------------- 启动 ---------------- */

  if (IS_MOBILE) {
    if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', mobileBoot);
    else mobileBoot();
  } else {
    if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', desktopBoot);
    else desktopBoot();
  }
})();
