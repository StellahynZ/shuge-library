/* ============================================================
   星流书阁 · 月夜护读增强（enhance.js）
   职责：瞬隐遮罩（一键毛玻璃 / 失焦自动遮罩 / 老板键页面兜底）、
         护读与快捷键中心、安全封面（封面图级）、阅读辅助（阅读尺 / 单段聚焦 /
         无痕阅读 / 净读模式）、沉浸全屏、快捷轮盘、阅读位置返回栈、离线说明书。
   约束：完全离线、无外链、不 eval、不引入新依赖；设置只存本机 localStorage。
============================================================ */
(function () {
  'use strict';

  var LS_PREFS = 'shuge_xl';
  var LS_SAFE_COVER = 'shuge_xl_safe_cover';
  var LS_TUT_SEEN = 'shuge_xl_tutorial_seen';
  var VERSION = '2.5.20270101.29';

  var DEFAULTS = {
    tutorialOnStart: false,
    autoMask: false,
    maskDelay: 1500,
    maskSmall: false,
    pauseTts: true,
    blurPx: 28,
    ruler: false,
    focusPara: false,
    incognito: false,
    clean: false,
    coverMode: 'off',
    keys: { veil: 'Ctrl+Alt+B', boss: 'Ctrl+Alt+H', wheel: '`', back: 'Alt+ArrowLeft', immersive: 'F11' }
  };
  var KEY_DEFS = [
    { k: 'veil', label: '一键毛玻璃', desc: '整窗虚化，再按一次或 Esc 还原（页面内生效）' },
    { k: 'boss', label: '老板键', desc: '桌面壳运行时为系统级全局热键；浏览器内仅作页面兜底' },
    { k: 'wheel', label: '快捷轮盘', desc: '阅读器内长按 0.2 秒弹出八扇区轮盘（也可按住鼠标右键约 0.2 秒）' },
    { k: 'back', label: '返回上一位置', desc: '阅读器内回到上一个阅读落点（保留最近 30 个）' },
    { k: 'immersive', label: '沉浸全屏', desc: '阅读器内进入沉浸全屏，悬停边缘唤出工具条' }
  ];

  function $(s) { return document.querySelector(s); }
  function $$(s) { return Array.prototype.slice.call(document.querySelectorAll(s)); }
  function escHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function note(msg) {
    try { if (typeof window.toast === 'function') window.toast(msg); } catch (e) {}
  }

  /* ---------------- 偏好读写 ---------------- */
  function loadPrefs() {
    var p = clone(DEFAULTS);
    try {
      var raw = JSON.parse(localStorage.getItem(LS_PREFS) || 'null');
      if (raw && typeof raw === 'object') {
        Object.keys(DEFAULTS).forEach(function (k) {
          if (k === 'keys') return;
          if (typeof raw[k] !== typeof DEFAULTS[k]) return;
          if (k === 'coverMode') {
            if (['off', 'glass', 'neutral', 'custom'].indexOf(raw[k]) >= 0) p[k] = raw[k];
          } else p[k] = raw[k];
        });
        if (raw.keys && typeof raw.keys === 'object') {
          Object.keys(DEFAULTS.keys).forEach(function (k) {
            if (typeof raw.keys[k] === 'string' && raw.keys[k]) p.keys[k] = raw.keys[k];
          });
        }
      }
    } catch (e) {}
    p.maskDelay = Math.max(300, Math.min(15000, +p.maskDelay || 1500));
    p.blurPx = Math.max(8, Math.min(48, +p.blurPx || 28));
    return p;
  }
  var prefs = loadPrefs();
  function savePrefs() {
    try { localStorage.setItem(LS_PREFS, JSON.stringify(prefs)); } catch (e) {}
  }

  /* ---------------- 运行态 ---------------- */
  var veilReason = '';
  var autoTimer = null;
  var ttsPausedByUs = false;
  var bossPollTimer = null;
  var recording = null;
  var cursorTimer = null;
  var chromeTimer = null;
  var history = [];
  var internalNav = false;
  var pendingTop = null;
  var origOpenReader = null;
  var tutStep = 0;

  /* ---------------- 组合键工具 ---------------- */
  function keyName(e) {
    var c = e.code || '';
    if (/^Key[A-Z]$/.test(c)) return c.slice(3);
    if (/^Digit\d$/.test(c)) return c.slice(5);
    if (c === 'Backquote') return '`';
    if (c === 'Space' || e.key === ' ') return 'Space';
    if (e.key === 'Escape') return 'Esc';
    return e.key || c;
  }
  function evCombo(e) {
    var parts = [];
    if (e.ctrlKey) parts.push('Ctrl');
    if (e.metaKey) parts.push('Meta');
    if (e.altKey) parts.push('Alt');
    if (e.shiftKey) parts.push('Shift');
    parts.push(keyName(e));
    return parts.join('+');
  }
  function isTyping() {
    var ae = document.activeElement;
    if (!ae) return false;
    var tag = ae.tagName;
    if (tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT' && !ae.isContentEditable) return false;
    /* 隐藏弹层里的输入框仍可能是 activeElement，不应算作“正在输入” */
    var mask = ae.closest && ae.closest('.xl-mask');
    if (mask && !mask.classList.contains('on')) return false;
    if (ae.getClientRects && ae.getClientRects().length === 0) return false;
    return true;
  }
  function readerOpen() { return typeof R !== 'undefined' && !!R.open; }

  /* ---------------- 遮罩（毛玻璃 / 失焦 / 老板键） ---------------- */
  function pauseTts() {
    try {
      if (typeof R !== 'undefined' && R.tts && R.tts.active && window.speechSynthesis && !speechSynthesis.paused) {
        speechSynthesis.pause(); ttsPausedByUs = true;
      }
    } catch (e) {}
  }
  function resumeTts() {
    if (!ttsPausedByUs) return;
    ttsPausedByUs = false;
    try { if (window.speechSynthesis && speechSynthesis.paused) speechSynthesis.resume(); } catch (e) {}
  }
  function setVeil(reason) {
    var v = document.getElementById('xl-veil'); if (!v) return;
    veilReason = reason || 'manual';
    var title = document.getElementById('xl-veil-title'), sub = document.getElementById('xl-veil-sub');
    if (title && sub) {
      if (veilReason === 'auto') {
        title.textContent = '星流书阁已自动遮蔽';
        sub.textContent = '窗口失焦超过 ' + Math.round(prefs.maskDelay / 100) / 10 + ' 秒 · 点击或回到窗口恢复';
      } else if (veilReason === 'boss') {
        title.textContent = '已隐藏';
        sub.textContent = '再按 ' + prefs.keys.boss + ' 或按 Esc 恢复 · 点击遮罩不会关闭';
      } else {
        title.textContent = '已临时遮蔽';
        sub.textContent = '按 Esc 或 ' + prefs.keys.veil + ' 恢复 · 点击遮罩不会关闭';
      }
    }
    document.documentElement.style.setProperty('--xl-veil-px', prefs.blurPx + 'px');
    v.classList.add('on'); v.setAttribute('aria-hidden', 'false');
    if (prefs.pauseTts) pauseTts();
  }
  function clearVeil() {
    var v = document.getElementById('xl-veil'); if (!v || !veilReason) return;
    veilReason = ''; v.classList.remove('on'); v.setAttribute('aria-hidden', 'true');
    resumeTts();
  }
  function toggleVeil() { if (veilReason) clearVeil(); else setVeil('manual'); }

  function canAutoMask() {
    if (!prefs.autoMask) return false;
    if (navigator.webdriver && !window.__xlIgnoreWebdriver) return false;
    if (window.innerWidth < 720 && !prefs.maskSmall) return false;
    return true;
  }
  function scheduleAutoMask() {
    if (!canAutoMask() || veilReason) return;
    clearTimeout(autoTimer);
    autoTimer = setTimeout(function () {
      if (!canAutoMask() || veilReason) return;
      var hidden = document.visibilityState === 'hidden';
      var blurred = typeof document.hasFocus === 'function' ? !document.hasFocus() : true;
      if (hidden || blurred || window.__xlForceAuto) setVeil('auto');
    }, prefs.maskDelay);
  }

  /* ---------------- 安全封面 ---------------- */
  function safeCoverData() {
    try { return localStorage.getItem(LS_SAFE_COVER) || ''; } catch (e) { return ''; }
  }
  function applyCover() {
    var b = document.body; if (!b) return;
    b.classList.remove('xl-cover-glass', 'xl-cover-neutral', 'xl-cover-custom');
    if (prefs.coverMode === 'glass') b.classList.add('xl-cover-glass');
    else if (prefs.coverMode === 'neutral') b.classList.add('xl-cover-neutral');
    else if (prefs.coverMode === 'custom') {
      var d = safeCoverData();
      if (d) {
        document.documentElement.style.setProperty('--xl-safe-cover', 'url("' + d + '")');
        b.classList.add('xl-cover-custom');
      } else {
        b.classList.add('xl-cover-neutral');
      }
    }
  }
  function onSafeFile(file) {
    if (!file) return;
    var fr = new FileReader();
    fr.onload = function () {
      var img = new Image();
      img.onload = function () {
        try {
          var s = Math.min(1, 320 / img.width, 480 / img.height);
          var c = document.createElement('canvas');
          c.width = Math.max(1, Math.round(img.width * s));
          c.height = Math.max(1, Math.round(img.height * s));
          c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
          var data = c.toDataURL('image/jpeg', 0.78);
          if (data.length > 220 * 1024) data = c.toDataURL('image/jpeg', 0.6);
          localStorage.setItem(LS_SAFE_COVER, data);
          prefs.coverMode = 'custom'; savePrefs(); applyCover(); renderShield();
          note('安全封面已保存（仅本机）');
        } catch (e) { note('图片保存失败：' + (e && e.message ? e.message : e)); }
      };
      img.onerror = function () { note('这张图片不能用，请换 JPG 或 PNG 试试'); };
      img.src = fr.result;
    };
    fr.onerror = function () { note('读取图片失败'); };
    fr.readAsDataURL(file);
  }

  /* ---------------- 净读（仅显示层过滤广告/站点行，不改文件） ---------------- */
  var AD_RE = /(https?:\/\/|www\.|\.(com|net|org|cc|la|info)\b|笔趣|请收藏本站|最新章节|无弹窗|全本小说|手机用户请|加入书签|推荐票|月票|章节错误|点此举报|看书阁|小说网|免费阅读|首发地址)/i;
  function applyClean() {
    var root = document.getElementById('r-content'); if (!root) return;
    var nodes = root.querySelectorAll('p, li, div');
    for (var i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      if (n.classList.contains('xl-ad')) continue;
      if (n.tagName === 'DIV' && n.querySelector('p, div, li, h1, h2, h3')) continue;
      var txt = (n.textContent || '').trim();
      if (!txt || txt.length < 6) continue;
      if (txt.length <= 220 && AD_RE.test(txt)) n.classList.add('xl-ad');
    }
  }
  function toggleClean() {
    prefs.clean = !prefs.clean; savePrefs(); applyAll();
    note(prefs.clean ? '净读已开启：已隐藏广告与站点行（不改文件）' : '已显示原文');
  }

  /* ---------------- 无痕阅读：拦下进度上送与本地备份 ---------------- */
  (function wrapFetch() {
    var orig = window.fetch;
    if (typeof orig !== 'function' || orig.__xlWrapped) return;
    var w = function (input, init) {
      try {
        if (prefs.incognito && init && /^(POST|PUT)$/i.test(init.method || '')) {
          var u = typeof input === 'string' ? input : ((input && input.url) || '');
          if (/\/api\/book\/[^/]+\/progress(\?|$)/.test(u)) {
            return Promise.resolve(new Response(JSON.stringify({ ok: false, error: 'incognito' }), {
              status: 503, headers: { 'Content-Type': 'application/json' }
            }));
          }
        }
      } catch (e) {}
      return orig.call(window, input, init);
    };
    w.__xlWrapped = true;
    window.fetch = w;
  })();

  /* ---------------- 阅读位置返回栈 ---------------- */
  function snapshot() {
    if (!readerOpen() || !R.book) return null;
    var sc = document.getElementById('r-scroll');
    return {
      id: R.book.id, idx: R.idx || 0, frac: R.frac || 0,
      top: sc ? Math.round(sc.scrollTop || 0) : 0,
      page: R.kind === 'pdf' ? (R.idx || 0) : null,
      title: R.book.title || R.book.name || '', ts: Date.now()
    };
  }
  function samePos(a, b) {
    return !!(a && b && a.id === b.id && a.idx === b.idx && Math.abs((a.top || 0) - (b.top || 0)) < 6);
  }
  function pushPos() {
    var s = snapshot(); if (!s) return;
    if (history.length && samePos(history[history.length - 1], s)) return;
    history.push(s);
    if (history.length > 30) history.shift();
  }
  function back() {
    if (typeof window.closeNoteOverlay === 'function' && typeof R !== 'undefined' && R.noteOverlay) {
      window.closeNoteOverlay(); note('已返回正文位置'); return;
    }
    if (!history.length) { note('没有更早的阅读位置'); return; }
    var s = history.pop();
    if (!readerOpen()) {
      if (origOpenReader) {
        pendingTop = s.top;
        origOpenReader(s.id, { chapter: s.idx, ret: false }).catch(function () {});
      } else history.push(s);
      return;
    }
    if (R.book && R.book.id !== s.id) {
      pendingTop = s.top;
      if (origOpenReader) origOpenReader(s.id, { chapter: s.idx, ret: false }).catch(function () {});
      return;
    }
    if (R.kind === 'pdf' && R.book && R.book.id === s.id) {
      R.idx = Math.max(0, +s.idx || 0);
      try { if (typeof window.renderPdfPage === 'function') window.renderPdfPage(true); } catch (e) {}
      note('已返回上一阅读位置');
      return;
    }
    pendingTop = s.top;
    internalNav = true;
    try { loadChapter(s.idx, 0, false); } catch (e) { internalNav = false; }
    note('已返回上一阅读位置');
  }
  function wrapGlobals() {
    /* loadChapter：章节切换即记录来源位置 */
    if (typeof window.loadChapter === 'function' && !window.loadChapter.__xlWrapped) {
      var origLC = window.loadChapter;
      var wrappedLC = async function (i, frac, first) {
        var internal = internalNav;
        if (!internal && readerOpen() && R.book && R.total && R.kind !== 'pdf' && i !== R.idx) pushPos();
        var top = pendingTop; pendingTop = null;
        try {
          return await origLC.apply(this, arguments);
        } finally {
          try {
            if (top != null) {
              var sc = document.getElementById('r-scroll'); if (sc) sc.scrollTop = top;
            }
          } catch (e) {}
          if (internal) internalNav = false;
          applyClean();
        }
      };
      wrappedLC.__xlWrapped = true;
      window.loadChapter = wrappedLC;
    }
    /* 同章跳转（搜索命中 / 批注 / 脚注浮层）也记一步 */
    ['jumpSearchHit', 'jumpToAnnotation', 'openNoteOverlay'].forEach(function (name) {
      var orig = window[name];
      if (typeof orig !== 'function' || orig.__xlWrapped) return;
      var w = function () { pushPos(); return orig.apply(this, arguments); };
      w.__xlWrapped = true;
      window[name] = w;
    });
    /* PDF 翻页也记一步 */
    if (typeof window.pdfAction === 'function' && !window.pdfAction.__xlWrapped) {
      var origPdf = window.pdfAction;
      var wrappedPdf = function (act) {
        if ((act === 'prev' || act === 'next') && readerOpen() && R.book) pushPos();
        return origPdf.apply(this, arguments);
      };
      wrappedPdf.__xlWrapped = true;
      window.pdfAction = wrappedPdf;
    }
    /* 打开另一本书时清空返回栈 */
    if (typeof window.openReader === 'function' && !window.openReader.__xlWrapped) {
      origOpenReader = window.openReader;
      var wrappedOpen = function (id, opt) {
        if (!readerOpen() || !R.book || R.book.id !== id) history.length = 0;
        return origOpenReader.apply(this, arguments);
      };
      wrappedOpen.__xlWrapped = true;
      window.openReader = wrappedOpen;
    }
    /* 无痕阅读：不写进度 */
    if (typeof window.saveProgress === 'function' && !window.saveProgress.__xlWrapped) {
      var origSP = window.saveProgress;
      var wrappedSP = function () { if (prefs.incognito) return; return origSP.apply(this, arguments); };
      wrappedSP.__xlWrapped = true;
      window.saveProgress = wrappedSP;
    }
  }

  /* ---------------- 快捷轮盘 ---------------- */
  var W_LABELS = ['目录', '书签', '搜索', '批注', '返回上一处', '原文/净读', '朗读暂停', '排版设置'];
  var WHEEL_INNER = 58, WHEEL_OUTER = 158, WHEEL_DEAD = 46, WHEEL_MAX = 166, WHEEL_HOLD_MS = 180;
  var wheel = { open: false, selected: -1, holdTimer: 0, comboCancelled: false, combo: '', source: '',
    rightDown: false, rightTimer: 0, rightTriggered: false, suppressContextUntil: 0,
    x: -1, y: -1, raf: 0, rect: null, items: [] };

  function polar(r, deg) {
    var a = deg * Math.PI / 180;
    return [r * Math.cos(a), r * Math.sin(a)];
  }
  function buildWheelHtml() {
    var svg = '<svg viewBox="-180 -180 360 360" aria-hidden="true">';
    svg += '<circle class="xl-w-bg" cx="0" cy="0" r="168"></circle>';
    var labels = '';
    for (var i = 0; i < 8; i++) {
      var a0 = -90 + i * 45 - 22.5, a1 = -90 + i * 45 + 22.5;
      var p0 = polar(WHEEL_INNER, a0), p1 = polar(WHEEL_OUTER, a0);
      var p2 = polar(WHEEL_OUTER, a1), p3 = polar(WHEEL_INNER, a1);
      var d = 'M' + p0[0].toFixed(1) + ' ' + p0[1].toFixed(1) +
        ' L' + p1[0].toFixed(1) + ' ' + p1[1].toFixed(1) +
        ' A' + WHEEL_OUTER + ' ' + WHEEL_OUTER + ' 0 0 1 ' + p2[0].toFixed(1) + ' ' + p2[1].toFixed(1) +
        ' L' + p3[0].toFixed(1) + ' ' + p3[1].toFixed(1) +
        ' A' + WHEEL_INNER + ' ' + WHEEL_INNER + ' 0 0 0 ' + p0[0].toFixed(1) + ' ' + p0[1].toFixed(1) + ' Z';
      svg += '<g class="xl-w-item" data-wi="' + i + '">' +
        '<path class="xl-w-sec" d="' + d + '"></path></g>';
      // 文字改用 HTML 图层渲染（不走 SVG text 缩放），在 125% / 150% Windows 缩放下保持原生清晰。
      var c = polar(112, -90 + i * 45);
      var lx = (50 + c[0] / 360 * 100).toFixed(3);
      var ly = (50 + c[1] / 360 * 100).toFixed(3);
      labels += '<span class="xl-w-label" data-wi="' + i + '" style="left:' + lx + '%;top:' + ly + '%">' + escHtml(wheelLabel(i)) + '</span>';
    }
    svg += '<circle class="xl-w-core" cx="0" cy="0" r="42"></circle>';
    svg += '<text class="xl-w-star" x="0" y="0">✦</text></svg>';
    return '<div id="xl-wheel" class="xl-wheel" role="dialog" aria-label="阅读快捷轮盘">' +
      '<div class="xl-wheel-inner">' + svg + '</div>' +
      '<div class="xl-w-labels" aria-hidden="true">' + labels + '</div>' +
      '<div class="xl-w-hint">移动鼠标选择 · 松手执行 · Esc 取消</div></div>';
  }
  function wheelLabel(i) {
    if (i === 6) {
      var on = false;
      try { on = !!(typeof R !== 'undefined' && R.tts && R.tts.active); } catch (e) {}
      return on ? '朗读暂停' : '朗读继续';
    }
    if (i === 5) return prefs.clean ? '原文显示' : '净读净化';
    return W_LABELS[i];
  }
  function refreshWheelLabels() {
    $$('#xl-wheel .xl-w-label').forEach(function (t) {
      var i = +t.getAttribute('data-wi');
      if (i === 5 || i === 6) t.textContent = wheelLabel(i);
    });
  }
  function wheelNodes() {
    if (!wheel.items.length) wheel.items = $$('#xl-wheel .xl-w-item');
    return wheel.items;
  }
  function wheelSelect(i) {
    if (wheel.selected === i) return;
    wheel.selected = i;
    var items = wheelNodes();
    for (var k = 0; k < items.length; k++) items[k].classList.toggle('on', k === i);
    var labels = $$('#xl-wheel .xl-w-label');
    for (var j = 0; j < labels.length; j++) labels[j].classList.toggle('on', j === i);
  }
  /* 以轮盘实际渲染矩形换算方位：中心死区 = 取消；外圈之外不响应，避免滑出时误选 */
  function wheelIndexAt(x, y) {
    var w = document.getElementById('xl-wheel'); if (!w) return -1;
    var rect = wheel.rect || (wheel.rect = w.getBoundingClientRect());
    if (!rect || !rect.width || !rect.height) return -1;
    var dx = x - (rect.left + rect.width / 2), dy = y - (rect.top + rect.height / 2);
    var unit = rect.width / 360;
    if (!unit) return -1;
    var r = Math.sqrt(dx * dx + dy * dy) / unit;
    if (r < WHEEL_DEAD || r > WHEEL_MAX) return -1;
    var deg = Math.atan2(dy, dx) * 180 / Math.PI;
    return Math.round((((deg + 90) % 360 + 360) % 360) / 45) % 8;
  }
  function wheelUpdateAt(x, y) {
    if (wheel.open) wheelSelect(wheelIndexAt(x, y));
  }
  function openWheel() {
    var w = document.getElementById('xl-wheel'); if (!w) return;
    refreshWheelLabels();
    wheel.items = $$('#xl-wheel .xl-w-item');
    wheel.open = true;
    wheel.rect = null;
    w.classList.add('on');
    wheel.rect = w.getBoundingClientRect();
    wheelSelect(-1);
    if (wheel.x >= 0 && wheel.y >= 0) wheelUpdateAt(wheel.x, wheel.y);
  }
  function closeWheel() {
    if (wheel.raf) { cancelAnimationFrame(wheel.raf); wheel.raf = 0; }
    wheel.open = false; wheel.selected = -1; wheel.rect = null; wheel.combo = ''; wheel.source = '';
    var w = document.getElementById('xl-wheel'); if (w) w.classList.remove('on');
    var items = wheelNodes();
    for (var k = 0; k < items.length; k++) items[k].classList.remove('on');
    var labels = $$('#xl-wheel .xl-w-label');
    for (var j = 0; j < labels.length; j++) labels[j].classList.remove('on');
  }
  function rightWheelAllowed(e) {
    if (wheel.open || wheel.holdTimer || wheel.rightTimer) return false;
    if (veilReason || !readerOpen()) return false;
    if (document.querySelector('#xl-shield.on, #xl-guide.on, #xl-tutorial.on')) return false;
    var t = e.target;
    if (t && t.closest && t.closest('input, textarea, select, [contenteditable="true"]')) return false;
    return true;
  }
  function beginRightWheel(e) {
    if (!rightWheelAllowed(e)) return;
    wheel.x = e.clientX; wheel.y = e.clientY;
    wheel.rightDown = true;
    wheel.rightTriggered = false;
    wheel.suppressContextUntil = 0;
    wheel.rightTimer = setTimeout(function () {
      wheel.rightTimer = 0;
      if (!wheel.rightDown || wheel.open || !readerOpen() || veilReason) return;
      try { if (typeof window.closeCtxMenu === 'function') window.closeCtxMenu(); } catch (e) {}
      wheel.rightTriggered = true;
      wheel.source = 'right';
      openWheel();
    }, WHEEL_HOLD_MS);
  }
  function cancelRightHold(suppressMenu) {
    if (wheel.rightTimer) { clearTimeout(wheel.rightTimer); wheel.rightTimer = 0; }
    wheel.rightDown = false;
    var wasTriggered = wheel.rightTriggered;
    wheel.rightTriggered = false;
    if (wheel.open && wheel.source === 'right') closeWheel();
    if (suppressMenu && wasTriggered) wheel.suppressContextUntil = Date.now() + 700;
  }
  function finishRightWheel(e) {
    var wasTriggered = wheel.rightTriggered;
    if (wheel.rightTimer) { clearTimeout(wheel.rightTimer); wheel.rightTimer = 0; }
    wheel.rightDown = false;
    wheel.rightTriggered = false;
    if (!wasTriggered) return;
    /* 只要这次按住右键唤出过轮盘，就吞掉随后的原生 contextmenu，避免松手后再弹书阁菜单 */
    wheel.suppressContextUntil = Date.now() + 700;
    if (!wheel.open || wheel.source !== 'right') return;
    if (wheel.raf) { cancelAnimationFrame(wheel.raf); wheel.raf = 0; }
    if (typeof e.clientX === 'number') { wheel.x = e.clientX; wheel.y = e.clientY; }
    if (wheel.x >= 0 && wheel.y >= 0) wheelUpdateAt(wheel.x, wheel.y);
    var i = wheel.selected;
    closeWheel();
    if (i >= 0) runWheelAction(i);
  }
  function runWheelAction(i) {
    if (!readerOpen()) return;
    if (i === 0) { var a = document.getElementById('r-toc-btn'); if (a) a.click(); }
    else if (i === 1) { var b = document.getElementById('r-bm-btn'); if (b) b.click(); }
    else if (i === 2) { var c = document.getElementById('r-search-btn'); if (c) c.click(); }
    else if (i === 3) {
      var p = document.getElementById('r-panel');
      if (p) {
        p.classList.add('open');
        try { if (typeof window.switchPanelTab === 'function') window.switchPanelTab('ann'); } catch (e) {}
      }
    }
    else if (i === 4) back();
    else if (i === 5) toggleClean();
    else if (i === 6) { var d = document.getElementById('r-tts-btn'); if (d) d.click(); }
    else if (i === 7) { var s = document.getElementById('r-set'); if (s) s.classList.toggle('open'); }
  }

  /* ---------------- 沉浸全屏 ---------------- */
  function toggleImmersive(force) {
    var rd = document.getElementById('reader');
    if (!rd || !readerOpen()) {
      if (force !== false) note('进入阅读器后可使用沉浸全屏');
      return;
    }
    var on = typeof force === 'boolean' ? force : !rd.classList.contains('xl-immersive');
    rd.classList.toggle('xl-immersive', on);
    if (on) {
      rd.classList.remove('xl-cursor-hide');
      try { if (typeof window.toggleChrome === 'function') window.toggleChrome(true); } catch (e) {}
      try {
        if (!document.fullscreenElement && document.documentElement.requestFullscreen) {
          var pr = document.documentElement.requestFullscreen();
          if (pr && pr.catch) pr.catch(function () {});
        }
      } catch (e) {}
      note('沉浸全屏已开启 · 按 ' + prefs.keys.immersive + ' 退出');
    } else {
      rd.classList.remove('xl-cursor-hide');
      try { if (typeof window.toggleChrome === 'function') window.toggleChrome(false); } catch (e) {}
      try {
        if (document.fullscreenElement && document.exitFullscreen) {
          var pr2 = document.exitFullscreen();
          if (pr2 && pr2.catch) pr2.catch(function () {});
        }
      } catch (e) {}
      note('已退出沉浸全屏');
    }
  }

  /* ---------------- 阅读辅助 ---------------- */
  function updateFocusPara(e) {
    if (!prefs.focusPara || !readerOpen()) return;
    var el = document.elementFromPoint(e.clientX, e.clientY);
    var p = el && el.closest ? el.closest('#r-content p, #r-content li') : null;
    var cur = document.querySelector('#r-content .xl-focus-on');
    if (p === cur) return;
    if (cur) cur.classList.remove('xl-focus-on');
    if (p) p.classList.add('xl-focus-on');
  }
  function clearFocusPara() {
    $$('#r-content .xl-focus-on').forEach(function (p) { p.classList.remove('xl-focus-on'); });
  }
  var AD_MO = null;
  var readerClassBusy = false;

  /* ---------------- 应用状态 ---------------- */
  function syncReaderClasses() {
    if (readerClassBusy) return;
    var rd = document.getElementById('reader'); if (!rd) return;
    readerClassBusy = true;
    try {
      var on = rd.classList.contains('on');
      var inkOn = rd.classList.contains('xl-ink-on');
      var wantInk = !!(prefs.incognito && on);
      if (wantInk !== inkOn) rd.classList.toggle('xl-ink-on', wantInk);
      var ruler = document.getElementById('xl-ruler');
      if (!on) {
        if (ruler && ruler.classList.contains('on')) ruler.classList.remove('on');
        if (rd.classList.contains('xl-immersive')) rd.classList.remove('xl-immersive');
        if (rd.classList.contains('xl-cursor-hide')) rd.classList.remove('xl-cursor-hide');
        closeWheel();
      } else if (!prefs.ruler && ruler && ruler.classList.contains('on')) {
        ruler.classList.remove('on');
      }
    } finally {
      readerClassBusy = false;
    }
  }
  function applyAll() {
    if (!document.body) return;
    document.body.classList.toggle('xl-ruler-on', !!prefs.ruler);
    document.body.classList.toggle('xl-focus-para', !!prefs.focusPara);
    document.body.classList.toggle('xl-clean', !!prefs.clean);
    document.documentElement.style.setProperty('--xl-veil-px', prefs.blurPx + 'px');
    applyCover();
    applyClean();
    if (!prefs.focusPara) clearFocusPara();
    syncReaderClasses();
  }

  /* ---------------- 护读与快捷键中心 ---------------- */
  function shieldHtml() {
    var delayOpts = [[1000, '1 秒'], [1500, '1.5 秒'], [3000, '3 秒'], [5000, '5 秒']].map(function (o) {
      return '<option value="' + o[0] + '"' + (+prefs.maskDelay === o[0] ? ' selected' : '') + '>' + o[1] + '</option>';
    }).join('');
    var cov = prefs.coverMode, hasSafe = !!safeCoverData();
    var keyRows = KEY_DEFS.map(function (d) {
      return '<div class="xl-row"><div class="xl-lab">' + escHtml(d.label) + '<small>' + escHtml(d.desc) + '</small></div>' +
        '<span class="xl-kbdchip" id="xl-key-' + d.k + '">' + escHtml(prefs.keys[d.k]) + '</span>' +
        '<button class="xl-btn" type="button" data-xl-record="' + d.k + '">修改</button></div>';
    }).join('');
    function sw(key, on) {
      return '<button type="button" class="xl-switch' + (on ? ' on' : '') + '" role="switch" aria-checked="' + (on ? 'true' : 'false') + '" data-xl-toggle="' + key + '" aria-label="' + key + '"></button>';
    }
    return '' +
      '<h4>开始使用</h4>' +
      '<div class="xl-row"><div class="xl-lab">新手教程<small>5 步了解放书、整理、阅读与护读，约 1 分钟；可随时重看</small></div>' +
      '<button class="xl-btn primary" type="button" data-xl-act="tutorial">打开新手教程</button></div>' +
      '<div class="xl-row"><div class="xl-lab">启动时自动显示新手教程<small>开启后仅自动弹出一次，看完或跳过不再打扰；默认关闭</small></div>' + sw('tutorialOnStart', prefs.tutorialOnStart) + '</div>' +
      '<h4>瞬隐 · 防窥</h4>' +
      '<div class="xl-row"><div class="xl-lab">一键毛玻璃<small>整窗虚化，再按一次或 Esc 还原；点击遮罩不会误关；只在本页面内生效，不拦截系统截图</small></div>' +
      '<button class="xl-btn primary" type="button" data-xl-act="veil">立即遮蔽</button></div>' +
      '<div class="xl-row"><div class="xl-lab">失焦自动遮罩<small>窗口失去焦点后自动遮蔽，回到窗口立即恢复</small></div>' + sw('autoMask', prefs.autoMask) + '</div>' +
      '<div class="xl-row"><div class="xl-lab">失焦延迟</div><select data-xl-num="maskDelay">' + delayOpts + '</select></div>' +
      '<div class="xl-row"><div class="xl-lab">小窗口也启用<small>窗口宽度小于 720px 时默认关闭，避免阅读小窗被打断</small></div>' + sw('maskSmall', prefs.maskSmall) + '</div>' +
      '<div class="xl-row"><div class="xl-lab">遮蔽时暂停朗读</div>' + sw('pauseTts', prefs.pauseTts) + '</div>' +
      '<div class="xl-row"><div class="xl-lab">毛玻璃强度 <span id="xl-blur-val">' + prefs.blurPx + 'px</span></div>' +
      '<input type="range" data-xl-range="blurPx" min="8" max="48" step="2" value="' + prefs.blurPx + '" style="width:150px" aria-label="毛玻璃强度"></div>' +
      '<div class="xl-note">防屏幕捕捉说明：当前桌面壳用 Edge/Chrome 的“应用窗口”模式承载页面（外部浏览器进程），系统级窗口防截屏（SetWindowDisplayAffinity）无法作用于外部浏览器窗口（本机实测返回“拒绝访问”）。这里提供页内毛玻璃与失焦遮罩；真正的系统级防截屏需要自带 WebView2 窗口，已列入后续路线。需要立即隐藏窗口时请按桌面壳全局老板键 ' + escHtml(prefs.keys.boss) + '（隐藏时页面会自动暂停朗读）。</div>' +
      '<h4>安全封面</h4>' +
      '<div class="xl-row"><div class="xl-lab">封面显示方式<small>书架 / 继续阅读 / 详情 / 搜索统一生效；只替换封面图，书名与正文仍可见</small></div>' +
      '<div class="xl-seg" data-xl-seg="coverMode">' +
      '<button type="button" data-xl-cover="off"' + (cov === 'off' ? ' class="on"' : '') + '>原封面</button>' +
      '<button type="button" data-xl-cover="glass"' + (cov === 'glass' ? ' class="on"' : '') + '>毛玻璃</button>' +
      '<button type="button" data-xl-cover="neutral"' + (cov === 'neutral' ? ' class="on"' : '') + '>中性占位</button>' +
      '<button type="button" data-xl-cover="custom"' + (cov === 'custom' ? ' class="on"' : '') + '>自定义</button></div></div>' +
      '<div class="xl-row"><div class="xl-lab">自定义安全封面<small>' + (hasSafe ? '已保存一张，仅存在这台设备' : '还没有图片；只在选“自定义”时使用') + '</small></div>' +
      '<div class="xl-preview" id="xl-safe-prev"' + (hasSafe ? ' style="background-image:url(\'' + safeCoverData() + '\')"' : '') + '>' + (hasSafe ? '' : '✦') + '</div>' +
      '<input type="file" id="xl-safe-file" accept="image/*" style="display:none">' +
      '<button class="xl-btn" type="button" data-xl-act="pick-cover">选图片…</button>' +
      '<button class="xl-btn ghost" type="button" data-xl-act="clear-cover">清除</button></div>' +
      '<h4>快捷键中心</h4>' + keyRows +
      '<div class="xl-row"><div class="xl-lab"><small>点“修改”后直接按下新组合键；Esc 取消。</small></div>' +
      '<button class="xl-btn ghost" type="button" data-xl-act="reset-keys">恢复默认</button>' +
      '<button class="xl-btn" type="button" data-xl-act="open-guide">打开离线使用说明</button>' +
      '<button class="xl-btn ghost" type="button" data-help="瞬隐护读">这里怎么用</button></div>' +
      '<h4>阅读辅助（仅阅读器生效）</h4>' +
      '<div class="xl-row"><div class="xl-lab">阅读尺<small>一条横向亮带跟随鼠标，帮助长时间阅读不串行</small></div>' + sw('ruler', prefs.ruler) + '</div>' +
      '<div class="xl-row"><div class="xl-lab">单段聚焦<small>鼠标所在段落保持清晰，其余段落淡出</small></div>' + sw('focusPara', prefs.focusPara) + '</div>' +
      '<div class="xl-row"><div class="xl-lab">无痕阅读<small>本次阅读不上送进度、不记时长、不写本地进度备份</small></div>' + sw('incognito', prefs.incognito) + '</div>' +
      '<div class="xl-row"><div class="xl-lab">净读模式<small>只隐藏广告与站点行（显示层过滤，不改文件）；轮盘里可随时切换原文</small></div>' + sw('clean', prefs.clean) + '</div>';
  }
  function renderShield() {
    var body = document.getElementById('xl-shield-body'); if (!body) return;
    body.innerHTML = shieldHtml();
    var f = document.getElementById('xl-safe-file');
    if (f) f.addEventListener('change', function () { if (f.files && f.files[0]) onSafeFile(f.files[0]); });
  }
  function openShield() {
    ensureShield();
    renderShield();
    var m = document.getElementById('xl-shield');
    if (m) { m.classList.add('on'); }
  }
  function closeShield() {
    var m = document.getElementById('xl-shield');
    if (m) {
      if (document.activeElement && m.contains(document.activeElement) && document.activeElement.blur) { try { document.activeElement.blur(); } catch (e) {} }
      m.classList.remove('on');
    }
    recording = null;
  }
  function handleShieldAct(act) {
    if (act === 'veil') { closeShield(); toggleVeil(); }
    else if (act === 'pick-cover') { var f = document.getElementById('xl-safe-file'); if (f) { f.value = ''; f.click(); } }
    else if (act === 'clear-cover') {
      try { localStorage.removeItem(LS_SAFE_COVER); } catch (e) {}
      if (prefs.coverMode === 'custom') prefs.coverMode = 'off';
      savePrefs(); applyCover(); renderShield(); note('已清除自定义安全封面');
    }
    else if (act === 'reset-keys') {
      prefs.keys = clone(DEFAULTS.keys); savePrefs(); renderShield(); note('快捷键已恢复默认');
    }
    else if (act === 'open-guide') { closeShield(); openGuide(); }
    else if (act === 'tutorial' || act === 'open-tutorial') { openTutorial(); }
  }
  function startRecord(k) {
    recording = k;
    var b = document.querySelector('[data-xl-record="' + k + '"]');
    if (b) { b.classList.add('rec'); b.textContent = '请按键…'; }
  }

  /* ---------------- 离线说明书 ---------------- */
  var GUIDE = [
    { t: '开始使用', h: ['把书交给书阁：点左下角“上传书籍”，或把电子书/压缩包拖进窗口；桌面版也可以双击书籍文件。', '首次使用先选一个书库文件夹，书阁会扫描里面的电子书并建立索引，原始文件留在原地。', '离线可用：服务只监听本机 127.0.0.1；只有在设置里主动开启局域网共享时，同 Wi-Fi 设备才能访问。'] },
    { t: '书架与整理', h: ['顶部一排是搜索、快速操作（Ctrl+K）、总览、批量、排序和三种布局（封面墙 / 列表 / 立体书架）。', '继续阅读横条只在有“在读”书籍时出现；没有在读时自动收起，把空间还给书架。', '每张卡片右上角“…”是详情：改书名作者、封面、标签、书库，做章节体检、TXT 整理、转 EPUB、净化正文等。', '整理中心可以批量体检、合并拆分、归档压缩包、扫描重复书；所有会改文件的操作都先备份或可撤销。'] },
    { t: '阅读器', h: ['顶栏：返回、目录、添加书签、书内搜索（Ctrl+F）、朗读、阅读设置；底栏在触屏设备上显示同样入口。', '目录 / 书签 / 批注 / 搜索共用左侧面板；普通阅读顶栏常驻，只有沉浸全屏下轻点正文才显隐工具栏。', '划选文字会弹出工具条：高亮、复制、查词典、写批注；批注会随正文锚点定位。', '阅读设置（顶栏“A”图标或右下角“排版”）：字号、行距、段距、首行缩进、版心、字体、底色、双页、对齐、阅读壁纸；每本书还能单独“独立排版”。', 'PDF 支持翻页、缩放、夜间、文本重排；脚注/尾注点击后在底部浮层阅读。', '进度自动保存；离线或断网时先排队，连上后自动补传；多设备冲突时顶部会出现“跳过去 / 继续这里”。'] },
    { t: '瞬隐护读', h: ['一键毛玻璃默认 Ctrl+Alt+B：整窗立刻虚化，再按一次或 Esc 还原。它只在本页面内生效，不拦截系统截图。', '失焦自动遮罩默认关闭：可在护读设置里打开；打开后窗口失去焦点 1.5 秒自动虚化，回到窗口即恢复；小窗口默认不启用。', '桌面壳提供系统级老板键 Ctrl+Alt+H：隐藏 / 恢复阅读窗口（对 Edge 应用窗口模式生效），隐藏时页面会自动暂停朗读，恢复后继续；老板键遮蔽时点击遮罩不会解除，需再按老板键或 Esc。', '防屏幕捕捉：当前版本用 Edge/Chrome 应用窗口承载页面（外部浏览器进程），系统级 SetWindowDisplayAffinity 无法作用于外部浏览器窗口，所以采用“失焦遮罩 + 毛玻璃 + 老板键”组合方案；自有 WebView2 窗口版列入后续路线。', '安全封面：护读设置里可选 原封面 / 毛玻璃 / 中性占位 / 自定义安全封面；它只覆盖封面区域（书架、继续阅读、详情、搜索统一生效），书名与正文仍可见，需要整体遮住请用 Ctrl+Alt+B。'] },
    { t: '快捷轮盘', h: ['阅读器内长按 `（反引号，默认，可改）约 0.2 秒，或按住鼠标右键约 0.2 秒，屏幕中央弹出八扇区轮盘。', '八个扇区：↑ 目录、↗ 书签、→ 搜索、↘ 批注、↓ 返回上一处、↙ 原文/净读切换、← 朗读暂停/继续、↖ 排版设置。', '按住触发键或鼠标右键移动鼠标选择扇区，松手执行；也可以直接点击扇区；Esc 取消。移到中心圆松开即取消，短按右键（不到 0.2 秒）仍是原来的右键菜单。', '触发键在“护读与快捷键”里可以改成 Tab、Q、F1 等；轮盘只在阅读器聚焦且不在输入框时响应。'] },
    { t: '返回栈与阅读辅助', h: ['目录、搜索命中、批注跳转会自动记录落点；Alt+← 或轮盘“返回上一处”回到上一个位置，最多保留 30 个（脚注浮层与 PDF 翻页的返回在后续版本补充）。', '打开另一本书会清空返回栈，避免跳回上一本书。', '阅读尺：横向亮带跟随鼠标，避免长行串行；单段聚焦：鼠标所在段落清晰、其余淡出。', '无痕阅读：本次阅读不上送进度、不记时长、不写本地进度备份，也不改变书籍“在读/读完”状态；适合临时翻看不想留痕的情况。', '净读模式：只在显示层隐藏网址、站点广告与“请收藏本站”等段落，不改动原文件；再切一次回到原文。', '沉浸全屏：点阅读器顶栏“沉浸全屏”按钮或按 F11，隐藏工具条、2 秒无操作隐藏鼠标，鼠标移到上下边缘唤出工具条；Esc 或再次切换退出。'] },
    { t: '快捷键一览', h: ['Ctrl+K 快速操作；? 书架快捷键帮助；/ 聚焦搜索框；Alt+1…9 切换侧栏页面。', '阅读器：空格/PageDown 下翻，Shift+空格 上翻，← → 上一章/下一章，+ - 调字号，Ctrl+F 书内搜索，Ctrl+B 加书签。', '护读：Ctrl+Alt+B 毛玻璃开关；Ctrl+Alt+H 老板键（桌面壳全局）；Alt+← 返回上一阅读位置；F11 或顶栏按钮沉浸全屏；长按 ` 或按住右键 0.2 秒唤出轮盘。'] },
    { t: '数据与隐私', h: ['设置、偏好、自定义安全封面只存在这台设备的浏览器存储里；正文进度仍在书库数据目录，书库文件不会被上传。', '设置中心可以导出/导入偏好、重置设置；书库统计、备份与恢复也在设置里。', '本页所有增强功能完全离线，无外链、无遥测；关闭页面即退出护读状态。'] },
    { t: '常见问题', h: ['页面样式没更新：Service Worker 已随版本升级缓存名，刷新一次即可；或按 Ctrl+F5 强制刷新。', '老板键没反应：请确认是从桌面壳“星流书阁.exe”启动的窗口；浏览器标签页内只能使用 Ctrl+Alt+B 页内遮蔽；若 Ctrl+Alt+H 被占用，状态面板和托盘会提示，仍可用托盘菜单隐藏 / 显示。', '毛玻璃后朗读停了：这是“遮蔽时暂停朗读”选项在起作用，恢复后会继续；老板键隐藏窗口时页面通过 /api/health 的 boss_hidden 状态自动暂停/恢复朗读。', '失焦遮罩没出现：默认已关闭，请到护读设置打开并检查延迟，以及窗口宽度是否小于 720px（小窗口默认关闭）。'] }
  ];
  function openGuide(initialQuery) {
    try { closeShield(); closeTutorial(); } catch (e) {}
    ensureGuide();
    var mask = document.getElementById('xl-guide');
    if (mask) mask.classList.add('on');
    var q = document.getElementById('xl-guide-q');
    var initQ = (initialQuery == null) ? '' : String(initialQuery);
    if (q) {
      q.value = initQ;
      filterGuide(initQ);
      setTimeout(function () { try { q.focus(); } catch (e) {} }, 30);
    }
  }
  function closeGuide() {
    var m = document.getElementById('xl-guide');
    if (m) {
      if (document.activeElement && m.contains(document.activeElement) && document.activeElement.blur) { try { document.activeElement.blur(); } catch (e) {} }
      m.classList.remove('on');
    }
  }
  function filterGuide(q) {
    q = String(q || '').trim().toLowerCase();
    var any = false;
    $$('#xl-guide-body .xl-g-sec').forEach(function (sec) {
      var show = !q || (sec.textContent || '').toLowerCase().indexOf(q) >= 0;
      sec.style.display = show ? '' : 'none';
      if (show) any = true;
    });
    var empty = document.getElementById('xl-guide-empty');
    if (empty) empty.style.display = any ? 'none' : '';
  }

  /* ---------------- 新手教程（可选） ---------------- */
  var TUTORIAL_STEPS = [
    {
      kicker: '欢迎',
      title: '欢迎使用星流书阁',
      lead: '这是一个只属于你的本地书库：书留在自己的硬盘里，阅读记录也只保存在这台电脑。',
      items: [
        '完全离线：不注册账号、不上传书籍、不联网也能用',
        '书库文件夹就是你的书架：原始电子书留在原地，不会被搬走',
        '约 1 分钟，带你走完“放书 → 找书 → 阅读 → 护读”'
      ],
      tip: '随时可以按 Esc 关闭；之后可在“护读 → 打开新手教程”或 Ctrl+K 搜索“新手教程”重看。'
    },
    {
      kicker: '第 1 步 · 放书',
      title: '把书放进书阁',
      lead: '三种方式任选，书库会自动识别 EPUB / TXT / PDF 和常见压缩包。',
      items: [
        '点左下角“上传书籍”，一次可以选多本',
        '或把文件 / 压缩包直接拖进窗口任意位置',
        '桌面版双击书籍文件，或在设置里指定已有的书库文件夹'
      ],
      tip: '没有封面也没关系，书阁会生成藏书票占位封面。'
    },
    {
      kicker: '第 2 步 · 整理',
      title: '找到想读的那一本',
      lead: '书多了也不用翻箱倒柜，顶部搜索和整理中心会帮你。',
      items: [
        '顶部搜索框输入书名、作者或关键词；按 / 可直接聚焦',
        'Ctrl+K 打开“快速操作”：搜操作或书名，回车执行',
        '卡片右上角“…”：改书名作者、标签、章节体检、TXT 整理；侧栏“整理中心”可批量处理'
      ],
      tip: '所有整理操作都有确认与备份保护，不会悄悄改动原书。'
    },
    {
      kicker: '第 3 步 · 阅读',
      title: '打开书，调成舒服的样子',
      lead: '点任意一本书进入阅读器；工具条、目录和排版都在手边。',
      items: [
        '顶栏：返回、目录、书签、书内搜索、朗读、阅读设置（A 图标）',
        '阅读设置里可调字号、字体、行距、版心、底色、双页与壁纸',
        '划选文字可高亮、复制、查词典、写批注；左侧面板集中管理目录 / 书签 / 批注'
      ],
      tip: '阅读进度会自动保存；打开另一本书不会丢。'
    },
    {
      kicker: '第 4 步 · 护读与效率',
      title: '这些快捷键，让阅读更顺手',
      lead: '记住两三个就够用，其余随时可以在“护读”里修改。',
      items: [
        'Ctrl+Alt+B：一键毛玻璃遮蔽；再按一次或 Esc 恢复',
        'Ctrl+Alt+H：桌面版老板键，立即隐藏 / 恢复窗口',
        'F11：沉浸全屏；阅读时按住 `（反引号）或按住鼠标右键 0.2 秒弹出八扇区快捷轮盘',
        '顶栏“护读”：失焦自动遮罩、安全封面、阅读辅助与离线使用说明'
      ],
      tip: '完成！可从“护读 → 打开新手教程”随时重看；关闭后不再自动打扰。'
    }
  ];
  function tutorialSeen() {
    try { return localStorage.getItem(LS_TUT_SEEN) === '1'; } catch (e) { return false; }
  }
  function markTutorialSeen() {
    try { localStorage.setItem(LS_TUT_SEEN, '1'); } catch (e) {}
  }
  function clearTutorialSeen() {
    try { localStorage.removeItem(LS_TUT_SEEN); } catch (e) {}
  }
  function ensureTutorial() {
    if (document.getElementById('xl-tutorial')) return;
    var m = document.createElement('div');
    m.id = 'xl-tutorial'; m.className = 'xl-mask';
    m.setAttribute('role', 'dialog'); m.setAttribute('aria-modal', 'true'); m.setAttribute('aria-label', '新手教程');
    m.innerHTML = '<div class="xl-modal xl-tut">' +
      '<div class="xl-mhead"><span class="xl-mstar">✦</span><b>新手教程</b><small id="xl-tut-count"></small>' +
      '<button type="button" class="xl-mclose" data-xl-tut="close" aria-label="关闭">✕</button></div>' +
      '<div class="xl-mbody xl-tut-body" id="xl-tut-body"></div>' +
      '<div class="xl-tut-foot"><button type="button" class="xl-btn ghost" data-xl-tut="skip">跳过教程</button>' +
      '<div class="xl-tut-dots" id="xl-tut-dots" aria-label="教程步骤"></div>' +
      '<button type="button" class="xl-btn" data-xl-tut="prev">上一步</button>' +
      '<button type="button" class="xl-btn primary" data-xl-tut="next">下一步</button></div>' +
      '</div>';
    document.body.appendChild(m);
    m.addEventListener('click', function (e) {
      var t = e.target;
      if (t === m) { closeTutorial(); return; }
      var b = t && t.closest ? t.closest('[data-xl-tut]') : null;
      if (!b) return;
      var a = b.getAttribute('data-xl-tut');
      if (a === 'close' || a === 'skip') closeTutorial();
      else if (a === 'prev') tutGo(-1);
      else if (a === 'next') {
        if (tutStep >= TUTORIAL_STEPS.length - 1) closeTutorial(); else tutGo(1);
      } else if (a === 'dot') {
        var i = parseInt(b.getAttribute('data-i'), 10);
        if (i >= 0 && i < TUTORIAL_STEPS.length) { tutStep = i; renderTutorial(); }
      }
    });
  }
  function renderTutorial() {
    if (tutStep < 0) tutStep = 0;
    if (tutStep >= TUTORIAL_STEPS.length) tutStep = TUTORIAL_STEPS.length - 1;
    var s = TUTORIAL_STEPS[tutStep] || TUTORIAL_STEPS[0];
    var body = document.getElementById('xl-tut-body');
    if (body) {
      body.innerHTML = '<div class="xl-tut-kicker">' + escHtml(s.kicker) + '</div>' +
        '<div class="xl-tut-title">' + escHtml(s.title) + '</div>' +
        '<p class="xl-tut-lead">' + escHtml(s.lead) + '</p>' +
        '<ul class="xl-tut-list">' + (s.items || []).map(function (x) { return '<li>' + escHtml(String(x)) + '</li>'; }).join('') + '</ul>' +
        (s.tip ? '<div class="xl-tut-tip">' + escHtml(s.tip) + '</div>' : '');
      body.scrollTop = 0;
    }
    var count = document.getElementById('xl-tut-count');
    if (count) count.textContent = '第 ' + (tutStep + 1) + ' / ' + TUTORIAL_STEPS.length + ' 步';
    var dots = document.getElementById('xl-tut-dots');
    if (dots) {
      dots.innerHTML = TUTORIAL_STEPS.map(function (_, i) {
        return '<button type="button" class="xl-tut-dot' + (i === tutStep ? ' on' : '') + '" data-xl-tut="dot" data-i="' + i + '" aria-label="第 ' + (i + 1) + ' 步"' + (i === tutStep ? ' aria-current="step"' : '') + '></button>';
      }).join('');
    }
    var prev = document.querySelector('#xl-tutorial [data-xl-tut="prev"]');
    if (prev) { prev.disabled = tutStep === 0; }
    var next = document.querySelector('#xl-tutorial [data-xl-tut="next"]');
    if (next) next.textContent = tutStep === TUTORIAL_STEPS.length - 1 ? '完成' : '下一步';
  }
  function tutGo(delta) {
    var n = Math.max(0, Math.min(TUTORIAL_STEPS.length - 1, tutStep + (delta < 0 ? -1 : 1)));
    if (n === tutStep) return;
    tutStep = n;
    renderTutorial();
  }
  function openTutorial(step) {
    try { closeShield(); closeGuide(); } catch (e) {}
    ensureTutorial();
    var m = document.getElementById('xl-tutorial');
    if (!m) return;
    var n = (typeof step === 'number' && isFinite(step)) ? Math.round(step) : 0;
    tutStep = Math.max(0, Math.min(TUTORIAL_STEPS.length - 1, n));
    renderTutorial();
    m.classList.add('on');
    markTutorialSeen();
    var next = m.querySelector('[data-xl-tut="next"]');
    if (next) setTimeout(function () { try { next.focus(); } catch (e) {} }, 30);
  }
  function closeTutorial() {
    var m = document.getElementById('xl-tutorial');
    if (m) {
      if (document.activeElement && m.contains(document.activeElement) && document.activeElement.blur) { try { document.activeElement.blur(); } catch (e) {} }
      m.classList.remove('on');
    }
    markTutorialSeen();
  }

  /* ---------------- DOM 模板 ---------------- */
  function ensureVeil() {
    if (document.getElementById('xl-veil')) return;
    var d = document.createElement('div');
    d.id = 'xl-veil'; d.className = 'xl-veil'; d.setAttribute('role', 'dialog');
    d.setAttribute('aria-modal', 'true'); d.setAttribute('aria-hidden', 'true');
    d.innerHTML = '<div class="xl-veil-card"><div class="xl-veil-star">✦</div><b id="xl-veil-title">已临时遮蔽</b><span id="xl-veil-sub">按 Esc 恢复</span></div>';
    document.body.appendChild(d);
    /* 遮罩期间点击一律不关闭，避免手滑误触暴露内容；恢复请按 Esc / 遮罩快捷键 / 老板键 */
    d.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); });
    d.addEventListener('dblclick', function (e) { e.preventDefault(); e.stopPropagation(); });
  }
  function ensureRuler() {
    if (document.getElementById('xl-ruler')) return;
    var r = document.createElement('div'); r.id = 'xl-ruler'; r.setAttribute('aria-hidden', 'true');
    document.body.appendChild(r);
  }
  function ensureWheel() {
    if (document.getElementById('xl-wheel')) return;
    var wrap = document.createElement('div');
    wrap.innerHTML = buildWheelHtml();
    document.body.appendChild(wrap.firstChild);
  }
  function ensureInkChip() {
    if (document.getElementById('xl-ink-chip')) return;
    var rd = document.getElementById('reader'); if (!rd) return;
    var c = document.createElement('div'); c.id = 'xl-ink-chip'; c.textContent = '无痕阅读 · 本次不记录进度';
    rd.appendChild(c);
  }
  function ensureShield() {
    if (document.getElementById('xl-shield')) return;
    var m = document.createElement('div');
    m.id = 'xl-shield'; m.className = 'xl-mask'; m.setAttribute('role', 'dialog'); m.setAttribute('aria-modal', 'true'); m.setAttribute('aria-label', '护读与快捷键');
    m.innerHTML = '<div class="xl-modal"><div class="xl-mhead"><span class="xl-mstar">✦</span><b>护读与快捷键</b><small>瞬隐 · 遮罩 · 阅读辅助</small><button type="button" class="xl-mclose" data-xl-close aria-label="关闭">✕</button></div><div class="xl-mbody" id="xl-shield-body"></div></div>';
    document.body.appendChild(m);
    m.addEventListener('click', function (e) {
      var t = e.target;
      if (t === m || (t.closest && t.closest('[data-xl-close]'))) { closeShield(); return; }
      var tg = t.closest && t.closest('[data-xl-toggle]');
      if (tg) {
        var k = tg.getAttribute('data-xl-toggle');
        prefs[k] = !prefs[k]; savePrefs(); applyAll(); renderShield();
        if (k === 'tutorialOnStart') {
          if (prefs[k]) { clearTutorialSeen(); note('已开启：下次启动自动显示新手教程'); }
          else { markTutorialSeen(); note('已关闭启动自动显示'); }
        }
        return;
      }
      var cov = t.closest && t.closest('[data-xl-cover]');
      if (cov) { prefs.coverMode = cov.getAttribute('data-xl-cover'); savePrefs(); applyCover(); renderShield(); return; }
      var rec = t.closest && t.closest('[data-xl-record]');
      if (rec) { startRecord(rec.getAttribute('data-xl-record')); return; }
      var act = t.closest && t.closest('[data-xl-act]');
      if (act) { handleShieldAct(act.getAttribute('data-xl-act')); return; }
    });
    m.addEventListener('change', function (e) {
      var t = e.target;
      if (t && t.getAttribute) {
        if (t.getAttribute('data-xl-num')) {
          var k = t.getAttribute('data-xl-num');
          prefs[k] = Math.max(300, Math.min(15000, +t.value || 1500)); savePrefs();
        }
      }
    });
    m.addEventListener('input', function (e) {
      var t = e.target;
      if (t && t.getAttribute && t.getAttribute('data-xl-range')) {
        var k = t.getAttribute('data-xl-range');
        prefs[k] = Math.max(8, Math.min(48, +t.value || 28));
        var v = document.getElementById('xl-blur-val'); if (v) v.textContent = prefs.blurPx + 'px';
        document.documentElement.style.setProperty('--xl-veil-px', prefs.blurPx + 'px');
        savePrefs();
      }
    });
  }
  function guideSections() {
    var H = window.SHUGE_HELP;
    if (H && Array.isArray(H.sections)) {
      var good = H.sections.filter(function (g) { return g && typeof g.t === 'string' && Array.isArray(g.h); });
      if (good.length) return good;
    }
    return GUIDE;
  }
  function ensureGuide() {
    if (document.getElementById('xl-guide')) return;
    var srcs = guideSections();
    var secs = srcs.map(function (g) {
      var src = g.src ? '<span class="xl-g-k">' + escHtml(g.src) + '</span>' : '';
      return '<div class="xl-g-sec"><h5>' + escHtml(g.t) + src + '</h5>' + g.h.map(function (p) { return '<p>' + escHtml(String(p)) + '</p>'; }).join('') + '</div>';
    }).join('');
    var m = document.createElement('div');
    m.id = 'xl-guide'; m.className = 'xl-mask'; m.setAttribute('role', 'dialog'); m.setAttribute('aria-modal', 'true'); m.setAttribute('aria-label', '星流书阁使用说明');
    m.innerHTML = '<div class="xl-modal"><div class="xl-mhead"><span class="xl-mstar">✦</span><b>星流书阁 · 使用说明</b><small>离线版 · 共 ' + srcs.length + ' 节 · 随版本生成</small><button type="button" class="xl-mclose" data-xl-close aria-label="关闭">✕</button></div>' +
      '<div class="xl-mbody"><input id="xl-guide-q" class="xl-guide-search" placeholder="搜索说明：例如 老板键、轮盘、无痕、返回、封面…" autocomplete="off" spellcheck="false">' +
      '<div id="xl-guide-body">' + secs + '</div><div class="xl-g-empty" id="xl-guide-empty" style="display:none">没有找到相关内容，换个短一点的词试试。</div></div></div>';
    document.body.appendChild(m);
    m.addEventListener('click', function (e) {
      var t = e.target;
      if (t === m || (t.closest && t.closest('[data-xl-close]'))) closeGuide();
    });
    var q = document.getElementById('xl-guide-q');
    if (q) q.addEventListener('input', function () { filterGuide(q.value); });
  }
  function ensureReaderSetHelp() {
    var setp = document.getElementById('r-set'); if (!setp) return;
    if (setp.querySelector('.xl-set-row')) return;
    var row = document.createElement('div');
    row.className = 'set-row xl-set-row';
    row.innerHTML = '<span class="lab">帮助</span><div class="opt"><button type="button" data-xl-act="tutorial">新手教程</button><button type="button" data-xl-act="guide">使用说明</button><button type="button" data-xl-act="shield">护读设置</button><button type="button" data-help="阅读器">这里怎么用</button></div>';
    setp.appendChild(row);
  }
  function injectHub() {
    var tools = document.querySelector('.top-tools');
    if (tools && !document.getElementById('xl-hub-btn')) {
      var b = document.createElement('button');
      b.id = 'xl-hub-btn'; b.className = 'top-btn'; b.title = '护读与快捷键（瞬隐 · 遮罩 · 安全封面 · 阅读辅助）';
      b.setAttribute('aria-label', '护读与快捷键');
      b.innerHTML = '<svg viewBox="0 0 24 24" style="width:14px;height:14px"><path d="M12 2l8 4v6c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6z"/><path d="M9 12l2 2 4-4"/></svg><span class="tl">护读</span>';
      tools.appendChild(b);
      b.addEventListener('click', openShield);
    }
  }
  function injectImmersiveBtn() {
    var top = document.querySelector('#reader .r-top'); if (!top || document.getElementById('xl-imm-btn')) return;
    var b = document.createElement('button');
    b.id = 'xl-imm-btn'; b.type = 'button';
    b.title = '沉浸全屏（' + prefs.keys.immersive + '）'; b.setAttribute('aria-label', '沉浸全屏');
    b.innerHTML = '<svg viewBox="0 0 24 24"><path d="M8 3H5a2 2 0 0 0-2 2v3"/><path d="M21 8V5a2 2 0 0 0-2-2h-3"/><path d="M3 16v3a2 2 0 0 0 2 2h3"/><path d="M16 21h3a2 2 0 0 0 2-2v-3"/></svg>';
    b.addEventListener('click', function (e) { e.stopPropagation(); toggleImmersive(); });
    var setBtn = document.getElementById('r-set-btn');
    if (setBtn && setBtn.parentNode === top) top.insertBefore(b, setBtn.nextSibling);
    else top.insertBefore(b, top.querySelector('.r-barline'));
    if (!document.getElementById('xl-prevpos-btn')) {
      var pb = document.createElement('button');
      pb.id = 'xl-prevpos-btn'; pb.type = 'button'; pb.title = '返回上一阅读位置（Alt+←）';
      pb.setAttribute('aria-label', '返回上一阅读位置');
      pb.innerHTML = '<svg viewBox="0 0 24 24"><path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/></svg>';
      pb.addEventListener('click', function (e) { e.stopPropagation(); back(); });
      if (b.parentNode === top) top.insertBefore(pb, b.nextSibling);
    }
  }
  function startBossPoll() {
    if (bossPollTimer) return;
    bossPollTimer = setInterval(function () {
      if (!readerOpen()) return;
      try {
        fetch('/api/health').then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
          if (!j || typeof j.boss_hidden !== 'boolean') return;
          if (j.boss_hidden) { if (prefs.pauseTts) pauseTts(); }
          else if (ttsPausedByUs) resumeTts();
        }).catch(function () {});
      } catch (e) {}
    }, 1200);
  }
  function bindGlobalUi() {
    /* 护读按钮 / 说明书按钮：顶栏、阅读设置面板、弹层内部 */
    document.addEventListener('click', function (e) {
      var t = e.target;
      if (!t || !t.closest) return;
      var act = t.closest('[data-xl-act]');
      if (act) {
        var a = act.getAttribute('data-xl-act');
        if (a === 'guide') { e.preventDefault(); e.stopPropagation(); openGuide(); return; }
        if (a === 'shield') { e.preventDefault(); e.stopPropagation(); openShield(); return; }
        if (a === 'tutorial' || a === 'open-tutorial') { e.preventDefault(); e.stopPropagation(); openTutorial(); return; }
        if (act.closest('#xl-shield')) return;
      }
      if (t.closest('#xl-hub-btn')) { return; }
    }, true);
    /* 阅读设置面板打开时补一行帮助入口（面板每次打开会重建 innerHTML） */
    var setp = document.getElementById('r-set');
    if (setp) {
      setp.addEventListener('click', function (e) {
        if (e.target && e.target.closest && e.target.closest('[data-xl-act]')) {
          e.stopPropagation();
          var a = e.target.closest('[data-xl-act]').getAttribute('data-xl-act');
          if (a === 'guide') openGuide(); else if (a === 'shield') openShield(); else if (a === 'tutorial') openTutorial();
        }
      }, true);
      var mo = new MutationObserver(function () { ensureReaderSetHelp(); });
      mo.observe(setp, { childList: true });
    }
    var rsbtn = document.getElementById('r-set-btn');
    if (rsbtn) rsbtn.addEventListener('click', function () { setTimeout(ensureReaderSetHelp, 0); });
  }

  /* ---------------- 全局事件 ---------------- */
  function onKeyDown(e) {
    if (e.isComposing || e.keyCode === 229) return;

    /* 1) 快捷键录制 */
    if (recording) {
      e.preventDefault(); e.stopImmediatePropagation();
      if (['Control', 'Alt', 'Shift', 'Meta'].indexOf(e.key) >= 0) return;
      if (e.key === 'Escape') { recording = null; renderShield(); return; }
      var hasMod = e.ctrlKey || e.altKey || e.metaKey || /^F\d+$/.test(e.key || '');
      /* 轮盘允许单键（如 ` / Tab / Q）；其余全局快捷键必须带修饰键或 F1–F12，避免抢占正常打字 */
      if (recording !== 'wheel' && !hasMod) {
        note('请使用 Ctrl / Alt / Meta 组合键（或 F1–F12）；Esc 取消');
        return;
      }
      var combo = evCombo(e);
      if (recording === 'wheel' && !hasMod && /^(Control|Alt|Shift|Meta)$/.test(e.key || '')) return;
      prefs.keys[recording] = combo;
      recording = null; savePrefs(); renderShield();
      note('快捷键已设为 ' + combo);
      return;
    }

    var combo = evCombo(e);

    /* 2) 遮罩开启时：只响应恢复与吞掉其他按键 */
    if (veilReason) {
      if (e.key === 'Escape' || combo === prefs.keys.veil || combo === prefs.keys.boss) {
        e.preventDefault(); e.stopImmediatePropagation();
        clearVeil();
      } else {
        e.preventDefault(); e.stopImmediatePropagation();
      }
      return;
    }

    /* 3) 轮盘开启或长按计时中 */
    if (wheel.open) {
      if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); closeWheel(); return; }
      if (combo === prefs.keys.veil) { e.preventDefault(); e.stopImmediatePropagation(); closeWheel(); toggleVeil(); return; }
      if (combo === prefs.keys.boss) { e.preventDefault(); e.stopImmediatePropagation(); closeWheel(); setVeil('boss'); return; }
      e.preventDefault(); e.stopImmediatePropagation();
      return;
    }
    if (wheel.holdTimer) {
      if (e.repeat || combo === prefs.keys.wheel) { e.preventDefault(); e.stopImmediatePropagation(); }
      return;
    }

    /* 4) 弹层 Esc；弹层打开时不让后台单键快捷键生效 */
    var tutOpen = !!(document.getElementById('xl-tutorial') && document.getElementById('xl-tutorial').classList.contains('on'));
    var xlModalOpen = !!(tutOpen ||
      (document.getElementById('xl-shield') && document.getElementById('xl-shield').classList.contains('on')) ||
      (document.getElementById('xl-guide') && document.getElementById('xl-guide').classList.contains('on')));
    if (e.key === 'Escape') {
      if (xlModalOpen) { e.preventDefault(); e.stopImmediatePropagation(); closeShield(); closeGuide(); closeTutorial(); return; }
    }
    if (tutOpen && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
      e.preventDefault(); e.stopImmediatePropagation();
      if (e.key === 'ArrowLeft') tutGo(-1);
      else if (tutStep >= TUTORIAL_STEPS.length - 1) closeTutorial();
      else tutGo(1);
      return;
    }
    if (xlModalOpen) {
      if (!e.ctrlKey && !e.metaKey && !e.altKey && e.key !== 'Tab' && !isTyping()) e.stopImmediatePropagation();
      return;
    }

    /* 5) 全局快捷键（毛玻璃 / 老板键页面兜底）；输入框内只响应带修饰键的组合 */
    if (isTyping() && !e.ctrlKey && !e.altKey && !e.metaKey) return;
    if (combo === prefs.keys.veil) {
      e.preventDefault(); e.stopImmediatePropagation(); toggleVeil(); return;
    }
    if (combo === prefs.keys.boss) {
      e.preventDefault(); e.stopImmediatePropagation(); setVeil('boss'); return;
    }

    /* 6) 阅读器快捷键 */
    if (!readerOpen()) return;

    if (combo === prefs.keys.immersive) {
      e.preventDefault(); e.stopImmediatePropagation(); toggleImmersive(); return;
    }
    if (combo === prefs.keys.back) {
      e.preventDefault(); e.stopImmediatePropagation(); back(); return;
    }
    if (!isTyping() && !e.repeat && combo === prefs.keys.wheel &&
        !(document.getElementById('xl-shield') && document.getElementById('xl-shield').classList.contains('on')) &&
        !(document.getElementById('xl-guide') && document.getElementById('xl-guide').classList.contains('on'))) {
      e.preventDefault(); e.stopImmediatePropagation();
      wheel.comboCancelled = false;
      wheel.combo = combo;
      wheel.source = 'key';
      wheel.holdTimer = setTimeout(function () {
        wheel.holdTimer = 0;
        if (wheel.comboCancelled) return;
        if (readerOpen()) openWheel();
      }, WHEEL_HOLD_MS);
/* c8 ignore next */
      return;
    }
  }
  function onKeyUp(e) {
    if (wheel.holdTimer) {
      clearTimeout(wheel.holdTimer); wheel.holdTimer = 0; wheel.combo = '';
      return;
    }
    if (!wheel.open) return;
    var combo = evCombo(e);
    var trigger = wheel.combo || prefs.keys.wheel;
    if (combo === trigger || keyName(e) === trigger.split('+').pop()) {
      e.preventDefault(); e.stopImmediatePropagation();
      /* 松手前补齐最后一次鼠标位置，避免在 rAF 间隙松手时执行到上一帧的扇区 */
      if (wheel.raf) { cancelAnimationFrame(wheel.raf); wheel.raf = 0; }
      if (wheel.x >= 0 && wheel.y >= 0) wheelUpdateAt(wheel.x, wheel.y);
      var i = wheel.selected;
      closeWheel();
      if (i >= 0) runWheelAction(i);
    }
  }
  function onMouseMove(e) {
    wheel.x = e.clientX; wheel.y = e.clientY;
    if (wheel.open) {
      /* 高刷鼠标下用 rAF 合并命中计算，避免每次 mousemove 都同步改 DOM 造成卡顿 */
      if (!wheel.raf) wheel.raf = requestAnimationFrame(function () {
        wheel.raf = 0;
        wheelUpdateAt(wheel.x, wheel.y);
      });
      return;
    }
    if (!readerOpen()) return;
    var rd = document.getElementById('reader'); if (!rd || !rd.classList.contains('on')) return;
    if (prefs.ruler) {
      var ruler = document.getElementById('xl-ruler');
      if (ruler) { ruler.classList.add('on'); ruler.style.top = Math.max(0, Math.round(e.clientY - 23)) + 'px'; }
    }
    if (prefs.focusPara) updateFocusPara(e);
    if (rd.classList.contains('xl-immersive')) {
      rd.classList.remove('xl-cursor-hide');
      clearTimeout(cursorTimer);
      cursorTimer = setTimeout(function () {
        if (rd.classList.contains('xl-immersive') && readerOpen()) rd.classList.add('xl-cursor-hide');
      }, 2000);
      var nearEdge = e.clientY < 64 || e.clientY > window.innerHeight - 64;
      if (nearEdge) {
        rd.classList.remove('chrome-off');
        clearTimeout(chromeTimer);
        chromeTimer = setTimeout(function () {
          if (rd.classList.contains('xl-immersive') && readerOpen()) rd.classList.add('chrome-off');
        }, 2600);
      }
    }
  }

  /* ---------------- 启动 ---------------- */
  function boot() {
    if (!document.body) return;
    ensureVeil(); ensureRuler(); ensureWheel(); ensureInkChip();
    injectHub(); injectImmersiveBtn(); bindGlobalUi();
    wrapGlobals();
    startBossPoll();
    var rd = document.getElementById('reader');
    if (rd) {
      var rdObs = new MutationObserver(function () { syncReaderClasses(); });
      rdObs.observe(rd, { attributes: true, attributeFilter: ['class'] });
    }
    if (window.MutationObserver) {
      var rc = document.getElementById('r-content');
      if (rc) {
        AD_MO = new MutationObserver(function () {
          if (prefs.clean) applyClean();
        });
        AD_MO.observe(rc, { childList: true });
      }
    }
    /* 失焦 / 回焦 */
    window.addEventListener('blur', function () {
      if (wheel.open || wheel.holdTimer || wheel.rightTimer || wheel.rightDown || wheel.rightTriggered) {
        clearTimeout(wheel.holdTimer); wheel.holdTimer = 0; wheel.combo = '';
        cancelRightHold(false);
        closeWheel();
      }
      scheduleAutoMask();
    });
    window.addEventListener('focus', function () { clearTimeout(autoTimer); if (veilReason === 'auto') clearVeil(); });
    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'hidden') scheduleAutoMask();
      else { clearTimeout(autoTimer); if (veilReason === 'auto') clearVeil(); }
    });
    /* 鼠标离开阅读区时收起阅读尺 */
    if (rd) rd.addEventListener('mouseleave', function () {
      var ruler = document.getElementById('xl-ruler'); if (ruler) ruler.classList.remove('on');
      if (prefs.focusPara) clearFocusPara();
    });
    document.addEventListener('fullscreenchange', function () {
      if (!document.fullscreenElement) {
        var r = document.getElementById('reader');
        if (r && r.classList.contains('xl-immersive')) {
          r.classList.remove('xl-immersive', 'xl-cursor-hide');
          try { if (typeof window.toggleChrome === 'function' && readerOpen()) window.toggleChrome(false); } catch (e) {}
        }
      }
    });
    window.addEventListener('keydown', onKeyDown, true);
    window.addEventListener('keyup', onKeyUp, true);
    window.addEventListener('pointerdown', function (e) { if (e.button === 2) beginRightWheel(e); }, true);
    window.addEventListener('pointerup', function (e) { if (e.button === 2) finishRightWheel(e); }, true);
    window.addEventListener('pointercancel', function (e) { if (e.button === 2 || wheel.rightDown) cancelRightHold(true); }, true);
    window.addEventListener('mousemove', onMouseMove, { passive: true });
    document.addEventListener('click', function (e) {
      if (!wheel.open) return;
      var seg = e.target && e.target.closest ? e.target.closest('[data-wi]') : null;
      if (seg && seg.closest('#xl-wheel')) {
        e.preventDefault(); e.stopPropagation();
        var i = +seg.getAttribute('data-wi'); closeWheel(); runWheelAction(i); return;
      }
      var w = document.getElementById('xl-wheel');
      if (w && w.contains(e.target)) return;
      closeWheel();
    }, true);
    if (prefs.tutorialOnStart && !tutorialSeen()) {
      setTimeout(function () {
        try {
          if (tutorialSeen()) return;
          if (document.querySelector('#reader.on, #modal.on, #xl-shield.on, #xl-guide.on, #xl-tutorial.on')) return;
          openTutorial(0);
        } catch (e) {}
      }, 700);
    }
    applyAll();
  }

  /* ---------------- 对外接口 ---------------- */
  var XL = {
    version: VERSION,
    openShield: openShield, closeShield: closeShield,
    openGuide: openGuide, closeGuide: closeGuide,
    openTutorial: openTutorial, closeTutorial: closeTutorial,
    veil: setVeil, clearVeil: clearVeil, toggleVeil: toggleVeil,
    toggleClean: toggleClean, toggleImmersive: toggleImmersive,
    back: back, pushPos: pushPos,
    applyAll: applyAll,
    /* 右键轮盘期间吞掉随后的原生 contextmenu；每次右键手势只消费一次 */
    consumeWheelContext: function () {
      if (wheel.open) return true;
      if (wheel.rightTriggered) return true;
      if (wheel.suppressContextUntil && Date.now() <= wheel.suppressContextUntil) {
        wheel.suppressContextUntil = 0;
        return true;
      }
      wheel.suppressContextUntil = 0;
      return false;
    },
    state: function () {
      return { prefs: clone(prefs), veil: veilReason, wheelOpen: wheel.open, wheelSelected: wheel.selected,
        wheelSource: wheel.source,
        history: history.slice(), recording: recording, hasSafeCover: !!safeCoverData(),
        tutorialOpen: !!(document.getElementById('xl-tutorial') && document.getElementById('xl-tutorial').classList.contains('on')),
        tutorialStep: tutStep, tutorialSeen: tutorialSeen() };
    },
    history: function () { return history.slice(); },
    /* 仅测试/自动化：绕过 webdriver 守卫，手动触发一次自动遮蔽判定 */
    __testAuto: function () { window.__xlIgnoreWebdriver = true; window.__xlForceAuto = true; scheduleAutoMask(); }
  };
  window.XL = XL;

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
