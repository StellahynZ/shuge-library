/* ============================================================
 * 星流书阁 · 手机遥控第二屏（最小只读版）
 *
 * 同一份脚本承担两个场景：
 *   - 桌面端（location.pathname !== '/remote'）：实验室开关开启后，
 *     在侧栏追加「手机遥控」入口；弹窗展示开关说明 / 二维码 / 地址 /
 *     倒计时 / 手机连接状态；并按 1.5–2s 节流把阅读器状态上报到电脑端，
 *     消费手机端回传的白名单遥控指令。
 *   - 手机端（location.pathname === '/remote'）：独立只读页面，
 *     展示当前书的目录 / 进度 / 书签 / 批注，底部固定遥控条翻章 / 朗读。
 *
 * 经典脚本（非 module）；桌面端复用 app.js 暴露的全局（typeof 守卫），
 * 手机端自带轻量实现。零外域资源，所有用户内容渲染前经 esc() 转义。
 * ============================================================ */
(function () {
  'use strict';

  var doc = document;
  var IS_MOBILE = location.pathname === '/remote';

  /* ---------------- 基础工具 ---------------- */

  function $(s, r) { return (r || doc).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || doc).querySelectorAll(s)); }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function fmtClock(sec) {
    sec = Math.max(0, Math.round(+sec || 0));
    var m = Math.floor(sec / 60), s = sec % 60;
    var p = function (x) { return String(x).padStart(2, '0'); };
    return p(m) + ':' + p(s);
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

  var STATUS_LABEL = { unread: '未读', reading: '在读', done: '已读', broken: '损坏' };

  // 桌面端 app.js 的全局是经典脚本顶层 const/function，不挂在 window 上；
  // 这里用 typeof 守卫取裸引用，手机端（无 app.js）时安全回退到本地实现。
  var hasApp = (typeof S !== 'undefined');
  var appToast = (hasApp && typeof toast === 'function') ? toast : null;
  var appModalCard = (hasApp && typeof modalCard === 'function') ? modalCard : null;
  var appCloseModal = (hasApp && typeof closeModal === 'function') ? closeModal : null;

  function localToast(msg) {
    var t = doc.createElement('div');
    t.className = 'rt-toast';
    t.textContent = msg;
    doc.body.appendChild(t);
    requestAnimationFrame(function () { t.classList.add('on'); });
    clearTimeout(t._tm);
    t._tm = setTimeout(function () { t.classList.remove('on'); }, 2600);
  }
  function toast(msg) {
    if (appToast) { try { appToast(msg); return; } catch (e) {} }
    localToast(msg);
  }

  function fetchJson(path, opt) {
    opt = opt || {};
    var headers = Object.assign({}, opt.headers || {});
    try { if (opt.method && opt.method !== 'GET' && hasApp && S.csrf) headers['X-CSRF-Token'] = S.csrf; } catch (e) {}
    return fetch(path, Object.assign({ credentials: 'same-origin' }, opt, { headers: headers }))
      .then(function (r) {
        return r.text().then(function (txt) {
          var j = {};
          try { j = txt ? JSON.parse(txt) : {}; } catch (e) { j = {}; }
          if (!r.ok) {
            var e = new Error(j.message || j.error || ('请求没有成功（HTTP ' + r.status + ')'));
            e.code = j.code || '';
            e.human = e.message;
            throw e;
          }
          return j;
        });
      });
  }
  function postJson(path, body) {
    return fetchJson(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    });
  }

  /* ============================================================
   * 桌面端：侧栏入口 + 弹窗 + 阅读器状态上报
   * ============================================================ */

  var DT = {
    enabled: false,
    open: false,          // 弹窗是否打开
    session: null,
    poll: null,
    remain: 0,
    countdown: null,
    entryEl: null,
    stateTimer: null,
    onModalClick: null,
    onModalKey: null
  };

  function desktopBoot() {
    injectStyle();
    refreshLabState();
    doc.addEventListener('shuge-lab-change', function (ev) {
      var sw = (ev.detail && ev.detail.switches) || {};
      DT.enabled = !!sw.remote;
      syncEntry();
      syncStatePoller();
    });
  }

  function injectStyle() {
    if ($('#rt-style')) return;
    var st = doc.createElement('style');
    st.id = 'rt-style';
    st.textContent = [
      '.rt-open-box{margin-top:10px}',
      '.rt-open-box .hint{margin-top:10px}',
      '.rt-session{margin-top:10px}',
      '.rt-phone{font-size:12px;color:var(--tx3);margin-top:6px}',
      '.rt-phone.on{color:var(--green)}'
    ].join('\n');
    doc.head.appendChild(st);
  }

  function refreshLabState() {
    fetchJson('/api/lab/state').then(function (d) {
      DT.enabled = !!(d.switches && d.switches.remote);
      syncEntry();
      syncStatePoller();
    }).catch(function () { /* 实验室不可用时保持关闭 */ });
  }

  function syncEntry() {
    var side = $('#side');
    if (!side) return;
    if (DT.enabled) {
      if (!DT.entryEl) injectEntry(side);
    } else if (DT.entryEl) {
      DT.entryEl.remove();
      DT.entryEl = null;
      if (DT.open) closeRemoteModal();
    }
  }

  function injectEntry(side) {
    var foot = $('.side-foot', side);
    var el = doc.createElement('button');
    el.type = 'button';
    el.className = 'side-btn';
    el.id = 'btn-remote';
    el.title = '手机遥控第二屏：同 Wi-Fi 下用手机只读查看并遥控翻章 / 朗读';
    el.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="2.5" width="10" height="19" rx="2.5"/><line x1="10.5" y1="18.5" x2="13.5" y2="18.5"/><path d="M4 8.5 2 10.5l2 2M20 8.5l2 2-2 2"/></svg><span>手机遥控</span>';
    el.addEventListener('click', openRemoteModal);
    DT.entryEl = el;
    (foot || side).insertBefore(el, foot ? foot.firstChild : null);
  }

  function syncStatePoller() {
    if (DT.enabled && !DT.stateTimer) {
      DT.stateTimer = setInterval(publishState, 1800);
      publishState();
    } else if (!DT.enabled && DT.stateTimer) {
      clearInterval(DT.stateTimer);
      DT.stateTimer = null;
    }
  }

  /* ---- 阅读器状态快照（只读复用 app.js 现有全局，不重写阅读器） ---- */

  function snapshot() {
    if (typeof R === 'undefined' || !R) {
      return { open: false, chapters: [], bookmarks: [], annotations: [] };
    }
    var b = R.book || null;
    var chapters = (R.chapters || []).map(function (c) {
      return { index: c.i, title: c.t };
    });
    var bookmarks = (R.bookmarks || []).map(function (m) {
      return { chapter: m.chapter, pct: m.pct, snippet: m.snippet, note: m.note, created: m.created };
    });
    var annotations = (R.annotations || []).map(function (a) {
      return { chapter: a.chapter, chapter_title: a.chapter_title || '', quote: a.quote, note: a.note };
    });
    return {
      book_id: b ? b.id : null,
      title: b ? (b.title || b.name || '') : '',
      author: b ? (b.author || '') : '',
      cur_chapter: R.idx || 0,
      pct: R.pct || 0,
      status: b ? (b.status || '') : '',
      total_chapters: R.total || 0,
      chapters: chapters.slice(0, 2000),
      bookmarks: bookmarks.slice(0, 200),
      annotations: annotations.slice(0, 100),
      tts_playing: !!(R.tts && R.tts.active),
      open: !!R.open
    };
  }

  function publishState() {
    if (!DT.enabled) return;
    postJson('/api/remote/pc/state', snapshot()).then(function (d) {
      var cmds = (d && d.commands) || [];
      cmds.forEach(execCommand);
    }).catch(function () { /* 上报失败不打扰阅读 */ });
  }

  function execCommand(c) {
    if (!c || typeof R === 'undefined' || !R) return;
    var cmd = c.cmd;
    if (cmd === 'prev') {
      if (typeof gotoChapter === 'function') gotoChapter(R.idx - 1);
    } else if (cmd === 'next') {
      if (typeof gotoChapter === 'function') gotoChapter(R.idx + 1);
    } else if (cmd === 'chapter') {
      if (typeof gotoChapter === 'function') gotoChapter(+c.value || 0);
    } else if (cmd === 'tts') {
      if (R.tts && !R.tts.active && typeof toggleTts === 'function') toggleTts();
    } else if (cmd === 'pause') {
      if (R.tts && R.tts.active && typeof stopTts === 'function') stopTts();
    }
  }

  /* ---- 弹窗 ---- */

  function openRemoteModal() {
    if (DT.open) return;
    DT.open = true;
    stopTimers();
    var inner =
      '<h3>手机遥控</h3>' +
      '<div class="v2-msg" id="rt-status">正在读取状态…</div>' +
      '<div id="rt-body"></div>';
    if (appModalCard) appModalCard(inner, 'remote-card');
    else fallbackModal(inner);
    bindModalClose();
    refreshSession();
    DT.poll = setInterval(refreshSession, 3000);
  }

  function fallbackModal(inner) {
    var m = $('#modal');
    if (!m) { m = doc.createElement('div'); m.id = 'modal'; doc.body.appendChild(m); }
    m.innerHTML = '<div class="v2-card remote-card"><button class="mclose" data-toolact="close" aria-label="关闭">✕</button>' + inner + '</div>';
    m.classList.add('on');
  }

  function bindModalClose() {
    var modal = $('#modal');
    if (!modal) return;
    DT.onModalClick = function (e) { if (e.target.closest('[data-toolact="close"]')) closeRemoteModal(); };
    DT.onModalKey = function (e) { if (e.key === 'Escape') closeRemoteModal(); };
    modal.addEventListener('click', DT.onModalClick);
    doc.addEventListener('keydown', DT.onModalKey);
  }

  function closeRemoteModal() {
    DT.open = false;
    stopTimers();
    var modal = $('#modal');
    if (modal && DT.onModalClick) modal.removeEventListener('click', DT.onModalClick);
    if (DT.onModalKey) doc.removeEventListener('keydown', DT.onModalKey);
    DT.onModalClick = null; DT.onModalKey = null;
    if (appCloseModal) appCloseModal();
    else if (modal) modal.classList.remove('on');
  }

  function stopTimers() {
    if (DT.poll) { clearInterval(DT.poll); DT.poll = null; }
    stopCountdown();
  }

  function stopCountdown() {
    if (DT.countdown) { clearInterval(DT.countdown); DT.countdown = null; }
  }

  function refreshSession() {
    if (!DT.open) return;
    fetchJson('/api/remote/session').then(function (st) {
      if (!DT.open) return;
      DT.session = st || {};
      renderBody();
    }).catch(function (e) {
      if (!DT.open) return;
      var s = $('#rt-status');
      if (s) { s.className = 'v2-msg'; s.style.color = 'var(--red)'; s.textContent = e.human || '读取状态失败'; }
    });
  }

  function renderBody() {
    var st = DT.session || {};
    var status = $('#rt-status');
    var body = $('#rt-body');
    if (!body) return;
    if (!st.open) {
      stopCountdown();
      if (status) {
        status.className = 'v2-msg';
        status.style.color = '';
        status.textContent = '遥控当前未开启。手机和电脑连同一个 Wi-Fi，打开后可只读查看当前书的目录、进度、书签和批注，并可遥控翻章 / 朗读；手机不能改动书库。';
      }
      body.innerHTML =
        '<div class="rt-open-box">' +
          '<div class="form-row"><label>有效期</label>' +
          '<select id="rt-ttl" class="sel" aria-label="有效期">' +
            '<option value="1">1 分钟</option>' +
            '<option value="15" selected>15 分钟</option>' +
            '<option value="30">30 分钟</option>' +
            '<option value="60">1 小时</option>' +
          '</select></div>' +
          '<div class="mrow"><button class="btn gold" id="rt-open-btn">打开手机遥控</button></div>' +
          '<div class="hint">一次性遥控码仅本机 / 同一局域网可用；关闭、过期或服务重启后立即失效。仅在这台电脑上的管理员可以开启。</div>' +
        '</div>';
      var btn = $('#rt-open-btn', body);
      if (btn) btn.addEventListener('click', openRemoteSession);
      return;
    }
    renderOpen(st);
  }

  function renderOpen(st) {
    DT.remain = Math.max(0, Math.round(st.remaining || 0));
    var status = $('#rt-status');
    if (status) {
      status.className = 'v2-msg';
      status.style.color = '';
      status.textContent = '遥控已开启，手机扫码或访问下方地址即可只读查看并遥控。';
    }
    var qr = st.qr_svg || '';
    var phoneOn = !!st.phone_seen;
    $('#rt-body').innerHTML =
      '<div class="pair-grid">' +
        '<div class="pair-qr' + (phoneOn ? ' claimed' : '') + '" id="rt-qr" aria-live="polite">' +
          (qr || '<div class="hint" style="padding:16px">暂无二维码</div>') + '</div>' +
        '<div class="pair-side">' +
          '<div class="pair-timer" id="rt-timer">有效期 ' + fmtClock(DT.remain) + '</div>' +
          '<div class="lan-row"><code id="rt-url" style="flex:1;word-break:break-all;font-size:11px">' + esc(st.url || '') + '</code>' +
          '<button class="btn ghost" id="rt-copy">复制</button></div>' +
          '<div class="rt-phone' + (phoneOn ? ' on' : '') + '" id="rt-phone">' +
            (phoneOn ? '● 手机已连接' : '○ 等待手机连接…') + '</div>' +
          '<div class="mrow" style="margin-top:8px"><button class="btn" id="rt-close-box">关闭遥控</button></div>' +
          '<div class="hint">遥控码关闭、过期或服务重启后立即失效；手机端只能翻章 / 跳章 / 朗读，不能改动书库。</div>' +
        '</div>' +
      '</div>';
    startCountdown();
    var copyBtn = $('#rt-copy');
    if (copyBtn) copyBtn.addEventListener('click', copyUrl);
    var closeBox = $('#rt-close-box');
    if (closeBox) closeBox.addEventListener('click', closeSession);
  }

  function startCountdown() {
    stopCountdown();
    DT.countdown = setInterval(function () {
      DT.remain = Math.max(0, DT.remain - 1);
      var t = $('#rt-timer');
      if (t) t.textContent = '有效期 ' + fmtClock(DT.remain);
      if (DT.remain <= 0) { stopCountdown(); refreshSession(); }
    }, 1000);
  }

  function copyUrl() {
    var u = ($('#rt-url') || {}).textContent || '';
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

  function openRemoteSession() {
    var ttlEl = $('#rt-ttl');
    var ttl = parseInt(ttlEl ? ttlEl.value : '15', 10) || 15;
    var btn = $('#rt-open-btn');
    if (btn) btn.disabled = true;
    postJson('/api/remote/open', { ttl_minutes: ttl }).then(function () {
      if (!DT.open) return;
      return refreshSession();
    }).catch(function (e) {
      if (btn) btn.disabled = false;
      var s = $('#rt-status');
      if (s) { s.className = 'v2-msg'; s.style.color = 'var(--red)'; s.textContent = e.human || e.message; }
    });
  }

  function closeSession() {
    postJson('/api/remote/close', {}).then(function () {
      toast('遥控已关闭');
      refreshSession();
    }).catch(function (e) { toast(e.human || e.message); });
  }

  /* ============================================================
   * 手机端：只读查看 + 白名单遥控条
   * ============================================================ */

  var M = {
    token: '',
    state: null,
    dead: false,
    poll: null,
    ttsOn: false
  };

  function mobileBoot() {
    var qs = new URLSearchParams(location.search);
    M.token = (qs.get('t') || '').trim();
    renderShell();
    if (!M.token) {
      showDead('缺少遥控码：请在电脑上打开手机遥控后扫码，或把地址完整发给手机。');
      return;
    }
    refreshMobileState();
    M.poll = setInterval(refreshMobileState, 1800);
  }

  function renderShell() {
    doc.body.innerHTML =
      '<div class="rt-m-page">' +
        '<header class="rt-m-head"><span class="rt-m-title">星流书阁 · 手机遥控</span>' +
        '<span class="rt-m-sub" id="rt-m-sub">正在连接电脑…</span></header>' +
        '<section class="rt-m-card" id="rt-m-book-card"><div id="rt-m-book" class="rt-book"></div></section>' +
        '<section id="rt-m-toc-wrap"><div class="rt-sec-head"><h4>目录</h4><span class="mt" id="rt-toc-count"></span></div>' +
          '<div class="rt-list" id="rt-m-toc"></div></section>' +
        '<section id="rt-m-bm-wrap"><div class="rt-sec-head"><h4>书签</h4><span class="mt" id="rt-bm-count"></span></div>' +
          '<div class="rt-list" id="rt-m-bm"></div></section>' +
        '<section id="rt-m-an-wrap"><div class="rt-sec-head"><h4>批注</h4><span class="mt" id="rt-an-count"></span></div>' +
          '<div class="rt-list" id="rt-m-an"></div></section>' +
        '<p class="rt-hint">仅同一 Wi-Fi 下只读查看；遥控操作仅翻章 / 跳章 / 朗读，不能改动书库。</p>' +
      '</div>' +
      '<div class="rt-bar-fixed"><div class="rt-bar-inner">' +
        '<button type="button" class="rt-ctrl" id="rt-prev">‹ 上一章</button>' +
        '<button type="button" class="rt-ctrl tts" id="rt-tts">朗读</button>' +
        '<button type="button" class="rt-ctrl" id="rt-next">下一章 ›</button>' +
      '</div></div>';
    $('#rt-prev').addEventListener('click', function () { sendCommand('prev'); });
    $('#rt-next').addEventListener('click', function () { sendCommand('next'); });
    $('#rt-tts').addEventListener('click', function () {
      sendCommand(M.ttsOn ? 'pause' : 'tts');
    });
  }

  function showDead(msg) {
    M.dead = true;
    if (M.poll) { clearInterval(M.poll); M.poll = null; }
    var sub = $('#rt-m-sub');
    if (sub) sub.textContent = '连接已断开';
    var book = $('#rt-m-book');
    if (book) book.innerHTML = '<div class="rt-empty rt-dead">' + esc(msg) + '</div>';
    ['rt-m-toc', 'rt-m-bm', 'rt-m-an'].forEach(function (id) {
      var el = $('#' + id); if (el) el.innerHTML = '';
    });
    var bar = $('.rt-bar-fixed');
    if (bar) bar.style.display = 'none';
  }

  function refreshMobileState() {
    if (M.dead) return;
    fetchJson('/api/remote/mobile/state?t=' + encodeURIComponent(M.token)).then(function (st) {
      if (M.dead) return;
      M.state = st || {};
      renderMobile();
    }).catch(function (e) {
      var code = e.code || '';
      if (code === 'SH-REMOTE-002' || /失效|过期|已关闭|无效|未开启/.test(e.human || '')) {
        showDead(e.human || '遥控码已失效，请在电脑上重新打开手机遥控。');
      } else {
        toast(e.human || '状态刷新失败');
      }
    });
  }

  function renderMobile() {
    var st = M.state || {};
    var book = st.book || {};
    var sub = $('#rt-m-sub');
    if (sub) sub.textContent = st.pc_online ? '已连接电脑 · 同一 Wi-Fi' : '电脑阅读器未打开';

    var title = book.title || '未在阅读';
    var author = book.author || '';
    var total = +book.total_chapters || 0;
    var cur = +book.cur_chapter || 0;
    var pct = Math.round(+book.pct || 0);
    var statusLabel = STATUS_LABEL[book.status] || (book.status || '');
    M.ttsOn = !!book.tts_playing;

    var bookEl = $('#rt-m-book');
    if (bookEl) {
      bookEl.innerHTML =
        '<div class="rt-book-title">' + esc(title) + '</div>' +
        (author ? '<div class="rt-book-author">' + esc(author) + '</div>' : '') +
        '<div class="rt-progress">' +
          '<span class="rt-chip' + (st.pc_online ? ' on' : '') + '">' +
            (total ? '第 ' + (cur + 1) + ' / ' + total + ' 章' : '—') + '</span>' +
          '<span class="rt-chip">' + pct + '%</span>' +
          (statusLabel ? '<span class="rt-chip">' + esc(statusLabel) + '</span>' : '') +
          '<span class="rt-chip' + (M.ttsOn ? ' on' : '') + '">' + (M.ttsOn ? '🔊 朗读中' : '朗读') + '</span>' +
        '</div>' +
        '<div class="rt-bar"><i style="width:' + pct + '%"></i></div>';
    }

    // 目录
    var chapters = st.chapters || [];
    var tocEl = $('#rt-m-toc');
    var tocCount = $('#rt-toc-count');
    if (tocCount) tocCount.textContent = total ? '共 ' + total + ' 章' : '';
    if (tocEl) {
      if (!chapters.length) {
        tocEl.innerHTML = '<div class="rt-empty">暂无目录</div>';
      } else {
        tocEl.innerHTML = chapters.map(function (c) {
          var i = +c.index || 0;
          return '<div class="rt-row toc' + (c.current ? ' current' : '') + '" data-ch="' + i + '">' +
            '<div class="rt-no">' + (i + 1) + '</div>' +
            '<div class="rt-main"><div class="rt-name">' + esc(c.title || ('第 ' + (i + 1) + ' 章')) + '</div></div>' +
          '</div>';
        }).join('');
        $$('.rt-row.toc', tocEl).forEach(function (row) {
          row.addEventListener('click', function () {
            sendCommand('chapter', +row.dataset.ch || 0);
          });
        });
      }
    }

    // 书签
    var bms = st.bookmarks || [];
    var bmEl = $('#rt-m-bm');
    var bmCount = $('#rt-bm-count');
    if (bmCount) bmCount.textContent = bms.length ? bms.length + ' 条' : '';
    if (bmEl) {
      if (!bms.length) {
        bmEl.innerHTML = '<div class="rt-empty">还没有书签</div>';
      } else {
        bmEl.innerHTML = bms.map(function (m) {
          var p = Math.round(+m.pct || 0);
          return '<div class="rt-row"><div class="rt-main">' +
            '<div class="rt-name">' + esc(m.snippet || ('第 ' + ((+m.chapter || 0) + 1) + ' 章')) + '</div>' +
            '<div class="rt-meta">第 ' + ((+m.chapter || 0) + 1) + ' 章 · ' + p + '%' +
            (m.note ? ' · ' + esc(m.note) : '') + ' · ' + relTime(m.created) + '</div>' +
          '</div></div>';
        }).join('');
      }
    }

    // 批注
    var ans = st.annotations || [];
    var anEl = $('#rt-m-an');
    var anCount = $('#rt-an-count');
    if (anCount) anCount.textContent = ans.length ? ans.length + ' 条' : '';
    if (anEl) {
      if (!ans.length) {
        anEl.innerHTML = '<div class="rt-empty">还没有批注</div>';
      } else {
        anEl.innerHTML = ans.map(function (a) {
          return '<div class="rt-row"><div class="rt-main">' +
            '<div class="rt-meta">' + esc(a.chapter_title || ('第 ' + ((+a.chapter || 0) + 1) + ' 章')) + '</div>' +
            (a.quote ? '<div class="rt-quote">' + esc(a.quote) + '</div>' : '') +
            (a.note ? '<div class="rt-quote" style="color:var(--tx)">' + esc(a.note) + '</div>' : '') +
          '</div></div>';
        }).join('');
      }
    }

    // 朗读按钮态
    var ttsBtn = $('#rt-tts');
    if (ttsBtn) {
      ttsBtn.classList.toggle('on', M.ttsOn);
      ttsBtn.textContent = M.ttsOn ? '暂停朗读' : '开始朗读';
    }
  }

  function sendCommand(cmd, value) {
    if (M.dead) return;
    var body = { cmd: cmd };
    if (value !== undefined) body.value = value;
    postJson('/api/remote/mobile/command?t=' + encodeURIComponent(M.token), body).then(function () {
      if (cmd === 'tts') { M.ttsOn = true; var b = $('#rt-tts'); if (b) { b.classList.add('on'); b.textContent = '暂停朗读'; } }
      else if (cmd === 'pause') { M.ttsOn = false; var b2 = $('#rt-tts'); if (b2) { b2.classList.remove('on'); b2.textContent = '开始朗读'; } }
      refreshMobileState();
    }).catch(function (e) { toast(e.human || '指令发送失败'); });
  }

  /* ---------------- 启动 ---------------- */

  if (IS_MOBILE) {
    if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', mobileBoot);
    else mobileBoot();
  } else {
    if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', desktopBoot);
    else desktopBoot();
  }
})();
