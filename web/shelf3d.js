/* 星流书阁 · 立体书架 + 书架壁纸（shelf3d）
 *
 * 独立模块：与阅读壁纸（WP_DB='shuge_wallpaper' / key='reader_bg'）物理隔离，
 * 不读写阅读壁纸的库、键、DOM 与函数。全部数据保存在本机浏览器，严格离线。
 *
 * 暴露给 app.js 的接口（window.Shelf3D）：
 *   mount(el, books)        渲染立体书架（renderBooks 在 shelf3d 分支调用）
 *   destroy()              清理观察器 / 滚轮监听 / 舞台节点
 *   applyPrefs()            按当前 prefs 重铺壁纸
 *   resetWallpaper()        删除 IDB 壁纸键 + 关闭 + 回原背景
 *   getPref(key)/setPref(key, v)  与 SC_BRIDGE 透传对接
 *   bindSettingsLegacy(root) 设置中心「外观」分组内的壁纸控件绑定
 *   state()                 测试 / 调试快照
 */
(function () {
  'use strict';

  /* ---------- 常量（独立 IndexedDB，绝不触碰阅读壁纸） ---------- */
  var WP_DB = 'shuge_shelf_wallpaper', WP_STORE = 'kv', WP_KEY = 'shelf_bg';
  var WP_PREF_KEY = 'shuge_shelf_wp_prefs';
  var VIEW_KEY = 'shuge_layout';
  var LAYOUTS = ['grid', 'list', 'shelf3d'];
  var TINTS = [
    'rgba(127,155,179,.48)', 'rgba(138,167,145,.48)', 'rgba(162,150,172,.46)',
    'rgba(168,150,135,.46)', 'rgba(201,113,92,.46)', 'rgba(184,192,203,.44)'
  ];

  var DEFAULTS = { on: false, dim: 0.45, blur: 0 };
  var prefs = loadPrefs();
  var wpUrl = null;

  /* 舞台运行状态 */
  var stage = null;
  var books = [];
  var observer = null;
  var wheelBound = false;
  var zoomQ = 3;            // 可见行数 1..4
  var resizeTimer = null;
  var pageStart = 0;        // 当前屏第一本书在 books 里的下标
  var pageSize = 0;         // 每屏固定渲染本数 = 行数 × 列数
  var cols = 0;
  var rowsN = 3;
  var bookW = 32;
  var bookH = 200;

  /* ================= 本机 prefs（localStorage，不进服务端 schema） ================= */
  function loadPrefs() {
    var out = { on: DEFAULTS.on, dim: DEFAULTS.dim, blur: DEFAULTS.blur };
    try {
      var raw = JSON.parse(localStorage.getItem(WP_PREF_KEY) || 'null');
      if (raw && typeof raw === 'object') {
        out.on = !!raw.on;
        out.dim = Math.max(0.15, Math.min(0.8, +raw.dim === +raw.dim ? +raw.dim : DEFAULTS.dim));
        out.blur = Math.max(0, Math.min(12, parseInt(raw.blur, 10) || 0));
      }
    } catch (e) {}
    return out;
  }
  function savePrefs() {
    try { localStorage.setItem(WP_PREF_KEY, JSON.stringify(prefs)); } catch (e) {}
  }
  function keyToPref(key) {
    if (key === 'shelfWpOn') return 'on';
    if (key === 'shelfWpDim') return 'dim';
    if (key === 'shelfWpBlur') return 'blur';
    return null;
  }
  function getPref(key) {
    var k = keyToPref(key);
    return k ? prefs[k] : undefined;
  }
  function setPref(key, v) {
    var k = keyToPref(key);
    if (!k) return;
    if (k === 'on') prefs.on = !!v;
    else if (k === 'dim') prefs.dim = Math.max(0.15, Math.min(0.8, Math.round((+v || DEFAULTS.dim) * 100) / 100));
    else prefs.blur = Math.max(0, Math.min(12, parseInt(v, 10) || 0));
    savePrefs();
    applyWallpaper();
    refreshStatus();
  }

  /* ================= IndexedDB（独立库） ================= */
  function idbOpen() {
    return new Promise(function (resolve, reject) {
      try {
        var rq = indexedDB.open(WP_DB, 1);
        rq.onupgradeneeded = function () { try { rq.result.createObjectStore(WP_STORE); } catch (e) {} };
        rq.onsuccess = function () { resolve(rq.result); };
        rq.onerror = function () { reject(rq.error || new Error('idb')); };
      } catch (e) { reject(e); }
    });
  }
  function wpGet() {
    return new Promise(function (resolve) {
      try {
        if (!window.indexedDB) { resolve(null); return; }
        idbOpen().then(function (db) {
          var tx = db.transaction(WP_STORE, 'readonly');
          var rq = tx.objectStore(WP_STORE).get(WP_KEY);
          rq.onsuccess = function () { resolve(typeof rq.result === 'string' ? rq.result : null); };
          rq.onerror = function () { resolve(null); };
        }).catch(function () { resolve(null); });
      } catch (e) { resolve(null); }
    });
  }
  function wpPut(dataUrl) {
    return new Promise(function (resolve) {
      try {
        if (!window.indexedDB) { resolve(false); return; }
        idbOpen().then(function (db) {
          var tx = db.transaction(WP_STORE, 'readwrite');
          tx.objectStore(WP_STORE).put(dataUrl, WP_KEY);
          tx.oncomplete = function () { resolve(true); };
          tx.onerror = function () { resolve(false); };
          tx.onabort = function () { resolve(false); };
        }).catch(function () { resolve(false); });
      } catch (e) { resolve(false); }
    });
  }
  function wpDel() {
    return new Promise(function (resolve) {
      try {
        if (!window.indexedDB) { resolve(); return; }
        idbOpen().then(function (db) {
          var tx = db.transaction(WP_STORE, 'readwrite');
          tx.objectStore(WP_STORE).delete(WP_KEY);
          tx.oncomplete = resolve; tx.onerror = resolve; tx.onabort = resolve;
        }).catch(resolve);
      } catch (e) { resolve(); }
    });
  }

  /* ================= 魔数校验：仅 JPEG / PNG / GIF / WebP ================= */
  function magicKind(u8) {
    if (u8.length >= 3 && u8[0] === 0xFF && u8[1] === 0xD8 && u8[2] === 0xFF) return 'image/jpeg';
    if (u8.length >= 8 && u8[0] === 0x89 && u8[1] === 0x50 && u8[2] === 0x4E && u8[3] === 0x47 &&
        u8[4] === 0x0D && u8[5] === 0x0A && u8[6] === 0x1A && u8[7] === 0x0A) return 'image/png';
    if (u8.length >= 6 && u8[0] === 0x47 && u8[1] === 0x49 && u8[2] === 0x46 && u8[3] === 0x38 &&
        (u8[4] === 0x37 || u8[4] === 0x39) && u8[5] === 0x61) return 'image/gif';
    if (u8.length >= 12 && u8[0] === 0x52 && u8[1] === 0x49 && u8[2] === 0x46 && u8[3] === 0x46 &&
        u8[8] === 0x57 && u8[9] === 0x45 && u8[10] === 0x42 && u8[11] === 0x50) return 'image/webp';
    return '';
  }

  /* ================= 壁纸图层 ================= */
  function ensureLayer() {
    var main = document.getElementById('main') || document.querySelector('#view');
    var layer = document.querySelector('.s3d-wp-layer');
    if (!layer && main) {
      layer = document.createElement('div');
      layer.className = 's3d-wp-layer';
      layer.innerHTML = '<div class="s3d-wp-img"></div><div class="s3d-wp-dim"></div>';
      main.insertBefore(layer, main.firstChild);
    }
    return layer;
  }
  function applyWallpaper() {
    var layer = ensureLayer();
    if (!layer) return;
    var on = !!(wpUrl && prefs.on);
    layer.classList.toggle('on', on);
    if (on) {
      var img = layer.querySelector('.s3d-wp-img');
      var dim = layer.querySelector('.s3d-wp-dim');
      img.style.backgroundImage = 'url("' + wpUrl + '")';
      img.style.filter = 'blur(' + prefs.blur + 'px)';
      dim.style.opacity = (+prefs.dim).toFixed(2);
    }
  }

  function setError(code, msg) {
    var el = document.getElementById('s3d-wp-error');
    if (el) el.textContent = code ? '【' + code + '】' + msg : '';
  }
  function refreshStatus() {
    var status = document.getElementById('s3d-wp-status');
    var thumb = document.getElementById('s3d-wp-thumb');
    if (!status && !thumb) return;
    if (!wpUrl) {
      if (status) status.textContent = '未设置';
      if (thumb) thumb.style.backgroundImage = '';
    } else if (prefs.on) {
      if (status) status.innerHTML = '<b>已启用</b>';
      if (thumb) thumb.style.backgroundImage = 'url("' + wpUrl + '")';
    } else {
      if (status) status.textContent = '已关闭（图片已保留）';
      if (thumb) thumb.style.backgroundImage = 'url("' + wpUrl + '")';
    }
  }

  function handlePick(file) {
    setError('', '');
    if (!file) return;
    if (file.size > 20 * 1024 * 1024) { setError('SH-SWP-002', '文件超过 20MB，请换一张小一点的图片。'); return; }
    var kind = '';
    file.slice(0, 16).arrayBuffer().then(function (buf) {
      kind = magicKind(new Uint8Array(buf));
      if (!kind) { setError('SH-SWP-001', '格式不被支持：仅接受 JPEG / PNG / GIF / WebP；SVG、HTML 或伪装扩展名的文本已被拒绝。'); return null; }
      return file.arrayBuffer();
    }).then(function (ab) {
      if (!ab) return null;
      var url = URL.createObjectURL(new Blob([ab], { type: kind }));
      return new Promise(function (resolve, reject) {
        var im = new Image();
        im.onload = function () { resolve({ im: im, url: url }); };
        im.onerror = function () { URL.revokeObjectURL(url); reject(new Error('decode')); };
        im.src = url;
      });
    }).then(function (r) {
      if (!r) return null;
      var im = r.im, url = r.url;
      if (!im.naturalWidth || !im.naturalHeight || im.naturalWidth * im.naturalHeight > 60000000) {
        URL.revokeObjectURL(url); setError('SH-SWP-001', '图片尺寸异常，请换一张普通照片。'); return null;
      }
      var maxSide = 1600, q = 0.82, out = '';
      for (var attempt = 0; attempt < 3; attempt++) {
        var sc = Math.min(1, maxSide / Math.max(im.naturalWidth, im.naturalHeight));
        var w = Math.max(1, Math.round(im.naturalWidth * sc));
        var h = Math.max(1, Math.round(im.naturalHeight * sc));
        var cv = document.createElement('canvas'); cv.width = w; cv.height = h;
        var ctx = cv.getContext('2d');
        if (!ctx) throw new Error('canvas');
        ctx.fillStyle = '#111'; ctx.fillRect(0, 0, w, h);
        ctx.drawImage(im, 0, 0, w, h);
        out = cv.toDataURL('image/jpeg', q);
        if (out.length <= 1.8 * 1024 * 1024) break;
        maxSide = Math.round(maxSide * 0.78); q = Math.max(0.6, q - 0.08);
      }
      URL.revokeObjectURL(url);
      if (!out.startsWith('data:image/jpeg;base64,') || out.length > 4 * 1024 * 1024) {
        setError('SH-SWP-003', '压缩后仍然过大，请换一张小一点的图片。'); return null;
      }
      return wpPut(out).then(function (saved) {
        if (!saved) { setError('SH-SWP-003', '本机存储不可用或空间不足，壁纸未保存。'); return; }
        wpUrl = out; prefs.on = true; savePrefs(); applyWallpaper(); refreshStatus();
      });
    }).catch(function () { setError('SH-SWP-001', '图片解码失败或内容已损坏，请换一张普通照片。'); });
  }

  function resetWallpaper() {
    wpDel().then(function () {
      wpUrl = null; prefs.on = false; savePrefs();
      applyWallpaper(); refreshStatus(); setError('', '');
    });
  }

  function bindSettingsLegacy(root) {
    root = root || document;
    var pick = root.querySelector('#s3d-wp-pick');
    var reset = root.querySelector('#s3d-wp-reset');
    var file = root.querySelector('#s3d-wp-file');
    if (pick && !pick._s3dBound) {
      pick._s3dBound = true;
      pick.addEventListener('click', function () { if (file) { file.value = ''; file.click(); } });
    }
    if (reset && !reset._s3dBound) {
      reset._s3dBound = true;
      reset.addEventListener('click', resetWallpaper);
    }
    if (file && !file._s3dBound) {
      file._s3dBound = true;
      file.addEventListener('change', function () {
        var f = file.files && file.files[0]; file.value = ''; handlePick(f);
      });
    }
    refreshStatus();
  }

  /* ================= 立体书架舞台 ================= */
  var hoverEl = null;
  var stageClickBound = false;
  var stageKeyBound = false;
  var resizeHandler = null;

  function currentLayout() {
    var v = localStorage.getItem(VIEW_KEY);
    return LAYOUTS.indexOf(v) >= 0 ? v : 'grid';
  }
  function tintFor(id) {
    var h = 0;
    var s = String(id || '');
    for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
    return TINTS[h % TINTS.length];
  }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function clampNum(n, a, b) { return Math.max(a, Math.min(b, n)); }
  function currentPage() { return Math.floor(pageStart / Math.max(1, pageSize)); }
  function pageCount() { return Math.max(1, Math.ceil(books.length / Math.max(1, pageSize))); }

  function computeLayout() {
    if (!stage) return;
    var width = Math.max(260, stage.clientWidth || 760);
    var height = Math.max(320, stage.clientHeight || 560);
    rowsN = clampNum(zoomQ, 1, 4);
    var footerH = 58;
    var rowGap = 10;
    var shelfH = Math.max(220, height - footerH);
    var rowH = Math.floor((shelfH - rowGap * (rowsN - 1)) / rowsN);
    bookH = clampNum(rowH - 34, 86, 420);
    bookW = clampNum(Math.round(bookH * 0.14), 20, 34);
    var hgap = rowsN >= 4 ? 4 : 6;
    cols = Math.max(1, Math.min(56, Math.floor((width - 16 + hgap) / (bookW + hgap))));
    pageSize = rowsN * cols;
    stage.style.setProperty('--s3d-gap', hgap + 'px');
    stage.style.setProperty('--s3d-fs', (bookH < 130 ? 12 : (bookH < 220 ? 14 : 16)) + 'px');
  }

  function clampPage(anchor) {
    var ps = Math.max(1, pageSize);
    var pc = Math.max(1, Math.ceil(books.length / ps));
    var pi = Math.floor(Math.max(0, anchor) / ps);
    pi = clampNum(pi, 0, pc - 1);
    return pi * ps;
  }

  function createBook(b) {
    var el = document.createElement('div');
    el.className = 's3d-book';
    el.dataset.id = String(b.id);
    el.dataset.author = String(b.author || '');
    el.setAttribute('role', 'button');
    el.setAttribute('tabindex', '0');
    var title = b.title || b.name || '未命名';
    var author = b.author || '';
    el.setAttribute('aria-label', esc(title + (author ? ' · ' + author : '')));
    el.style.setProperty('--s3d-w', bookW + 'px');
    el.style.setProperty('--s3d-h', bookH + 'px');
    el.style.setProperty('--tint', tintFor(b.id));
    if (b.has_cover) {
      var url = 'url("/api/book/' + encodeURIComponent(b.id) + '/cover")';
      el.classList.add('has-cover');
      var cover = document.createElement('div');
      cover.className = 's3d-spine-cover';
      cover.style.backgroundImage = url;
      el.appendChild(cover);
      var pop = document.createElement('div');
      pop.className = 's3d-pop';
      pop.style.backgroundImage = url;
      el.appendChild(pop);
    }
    var spine = document.createElement('div');
    spine.className = 's3d-spine';
    spine.textContent = title;
    el.appendChild(spine);
    if (author) {
      var au = document.createElement('div');
      au.className = 's3d-author';
      au.textContent = author;
      el.appendChild(au);
    }
    return el;
  }

  function buildStage(dir) {
    if (!stage) return;
    hoverEl = null;
    stage.innerHTML = '';
    if (!books.length) {
      var empty = document.createElement('div');
      empty.className = 's3d-empty';
      empty.textContent = '书库是空的';
      stage.appendChild(empty);
      return;
    }
    computeLayout();
    pageStart = clampPage(pageStart);
    var wrap = document.createElement('div');
    wrap.className = 's3d-rows' + (dir ? ' s3d-page-' + dir : ' s3d-enter');
    var pc = pageCount(), cur = currentPage();
    var rendered = 0;
    for (var r = 0; r < rowsN; r++) {
      var row = document.createElement('div');
      row.className = 's3d-row';
      var slice = books.slice(pageStart + r * cols, pageStart + (r + 1) * cols);
      slice.forEach(function (b) { row.appendChild(createBook(b)); });
      rendered += slice.length;
      var board = document.createElement('div');
      board.className = 's3d-board';
      row.appendChild(board);
      wrap.appendChild(row);
    }
    stage.appendChild(wrap);

    var pager = document.createElement('div');
    pager.className = 's3d-pager';
    var prev = document.createElement('button');
    prev.type = 'button'; prev.className = 's3d-pgbtn'; prev.dataset.s3dPage = '-1';
    prev.textContent = '‹ 上一屏'; prev.disabled = cur <= 0; prev.setAttribute('aria-label', '上一屏');
    var info = document.createElement('span');
    info.className = 's3d-pageinfo';
    info.textContent = '第 ' + (cur + 1) + ' / ' + pc + ' 屏 · 本屏 ' + rendered + ' 本 · 每屏 ' + pageSize + ' 本';
    var next = document.createElement('button');
    next.type = 'button'; next.className = 's3d-pgbtn'; next.dataset.s3dPage = '1';
    next.textContent = '下一屏 ›'; next.disabled = cur >= pc - 1; next.setAttribute('aria-label', '下一屏');
    pager.appendChild(prev); pager.appendChild(info); pager.appendChild(next);
    stage.appendChild(pager);

    var hint = document.createElement('div');
    hint.className = 's3d-hint';
    hint.textContent = 'Ctrl + 滚轮 缩放视野（当前 ' + rowsN + ' 行）· 悬停同作者书脊整组斜出 · 方向键 / PageUp / PageDown 翻屏';
    stage.appendChild(hint);
    bindHover(wrap);
  }

  function applyHover(target) {
    if (!stage) return;
    var wrap = stage.querySelector('.s3d-rows');
    if (!wrap) return;
    var els = Array.prototype.slice.call(wrap.querySelectorAll('.s3d-book'));
    var author = target.dataset.author || '';
    var focus = [];
    els.forEach(function (el) {
      if (author && el.dataset.author === author) focus.push(el);
    });
    if (!focus.length) focus = [target];
    var fmin = Infinity, fmax = -1, ti = 0;
    els.forEach(function (el, i) {
      if (focus.indexOf(el) >= 0) { if (i < fmin) fmin = i; if (i > fmax) fmax = i; }
      if (el === target) ti = i;
    });
    els.forEach(function (el, i) {
      var on = focus.indexOf(el) >= 0;
      el.classList.toggle('s3d-hover', on);
      el.classList.toggle('s3d-current', el === target);
      el.classList.toggle('s3d-off', !on);
      var shift = 0, delay = 0;
      if (on) {
        delay = Math.min(6, Math.abs(i - ti)) * 32;
      } else if (i < fmin) {
        shift = -Math.max(0, 4 - (fmin - i)) * 4;
      } else if (i > fmax) {
        shift = Math.max(0, 4 - (i - fmax)) * 4;
      }
      el.style.setProperty('--s3d-shift-x', shift + 'px');
      el.style.setProperty('--s3d-delay', delay + 'ms');
    });
  }

  function clearHover() {
    hoverEl = null;
    if (!stage) return;
    var els = stage.querySelectorAll('.s3d-book');
    for (var i = 0; i < els.length; i++) {
      els[i].classList.remove('s3d-hover', 's3d-current', 's3d-off');
      els[i].style.setProperty('--s3d-shift-x', '0px');
      els[i].style.setProperty('--s3d-delay', '0ms');
    }
  }

  function bindHover(wrap) {
    wrap.addEventListener('mouseover', function (e) {
      var b = e.target && e.target.closest ? e.target.closest('.s3d-book') : null;
      if (!b) { if (hoverEl) clearHover(); return; }
      if (b === hoverEl) return;
      hoverEl = b;
      applyHover(b);
    });
    wrap.addEventListener('mouseleave', clearHover);
  }

  function goPage(delta) {
    if (!stage || !books.length) return;
    var pc = pageCount(), cur = currentPage();
    var nxt = clampNum(cur + delta, 0, pc - 1);
    if (nxt === cur) return;
    pageStart = nxt * pageSize;
    buildStage(delta > 0 ? 'next' : 'prev');
  }

  function onStageClick(e) {
    var btn = e.target && e.target.closest ? e.target.closest('[data-s3d-page]') : null;
    if (!btn || !stage || !stage.contains(btn)) return;
    e.preventDefault();
    e.stopPropagation();
    goPage(parseInt(btn.getAttribute('data-s3d-page'), 10) || 0);
  }

  function onStageKey(e) {
    if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
    var t = e.target;
    if (t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return;
    if ((e.key === 'Enter' || e.key === ' ') && t && t.classList && t.classList.contains('s3d-book')) {
      e.preventDefault();
      t.click();
      return;
    }
    if (e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); goPage(-1); }
    else if (e.key === 'ArrowRight' || e.key === 'PageDown') { e.preventDefault(); goPage(1); }
  }

  function onWheel(e) {
    if (!e.ctrlKey) return;
    e.preventDefault();
    var dir = e.deltaY > 0 ? 1 : -1;
    var nz = clampNum(zoomQ + dir, 1, 4);
    if (nz === zoomQ) return;
    var anchor = pageStart;
    zoomQ = nz;
    computeLayout();
    pageStart = clampPage(anchor);
    buildStage('zoom');
  }

  function handleResize() {
    if (!stage) return;
    var anchor = pageStart;
    computeLayout();
    pageStart = clampPage(anchor);
    buildStage('');
  }

  function destroy() {
    if (observer) { try { observer.disconnect(); } catch (e) {} observer = null; }
    if (resizeTimer) { clearTimeout(resizeTimer); resizeTimer = null; }
    if (resizeHandler) { window.removeEventListener('resize', resizeHandler); resizeHandler = null; }
    if (stage) {
      if (wheelBound) { stage.removeEventListener('wheel', onWheel); wheelBound = false; }
      if (stageClickBound) { stage.removeEventListener('click', onStageClick); stageClickBound = false; }
      if (stageKeyBound) { stage.removeEventListener('keydown', onStageKey); stageKeyBound = false; }
    }
    stage = null; books = []; pageStart = 0; pageSize = 0; hoverEl = null;
  }

  function mount(el, bookList, opt) {
    var keepStart = opt && typeof opt.pageStart === 'number' ? opt.pageStart : 0;
    destroy();
    stage = el.querySelector('#shelf3d-stage') || el;
    books = Array.isArray(bookList) ? bookList.slice() : [];
    if (!stage) return;
    pageStart = Math.max(0, keepStart);
    computeLayout();
    buildStage('');
    if (typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(function () {
        if (resizeTimer) clearTimeout(resizeTimer);
        resizeTimer = setTimeout(handleResize, 80);
      });
      observer.observe(stage);
    } else {
      resizeHandler = handleResize;
      window.addEventListener('resize', resizeHandler);
    }
    stage.addEventListener('wheel', onWheel, { passive: false });
    wheelBound = true;
    stage.addEventListener('click', onStageClick);
    stageClickBound = true;
    stage.addEventListener('keydown', onStageKey);
    stageKeyBound = true;
  }

  function applyPrefs() { applyWallpaper(); refreshStatus(); }

  /* ================= 启动恢复 ================= */
  (function init() {
    if (prefs.on) {
      wpGet().then(function (url) {
        if (!url || !String(url).startsWith('data:image/')) {
          wpUrl = null; prefs.on = false; savePrefs();
        } else {
          wpUrl = url;
        }
        applyWallpaper(); refreshStatus();
      });
    } else {
      applyWallpaper(); refreshStatus();
    }
  })();

  /* ================= 对外接口 / 测试钩子 ================= */
  window.Shelf3D = {
    mount: mount,
    destroy: destroy,
    applyPrefs: applyPrefs,
    resetWallpaper: resetWallpaper,
    getPref: getPref,
    setPref: setPref,
    bindSettingsLegacy: bindSettingsLegacy,
    state: function () {
      return {
        view: currentLayout(),
        count: books.length,
        zoom: zoomQ,
        page: books.length ? currentPage() : 0,
        pages: books.length ? pageCount() : 0,
        pageStart: pageStart,
        pageSize: pageSize,
        cols: cols,
        rows: rowsN,
        rendered: stage ? stage.querySelectorAll('.s3d-book').length : 0,
        on: prefs.on, dim: prefs.dim, blur: prefs.blur,
        hasImage: !!wpUrl
      };
    },
    __getView: currentLayout,
    __setView: function (v) {
      var btn = document.querySelector('#layoutseg [data-layout="' + v + '"]');
      if (btn) btn.click();
    },
    __goPage: function (delta) { goPage(delta); return { page: books.length ? currentPage() : 0, pages: books.length ? pageCount() : 0 }; },
    __wpState: function () { return { enabled: prefs.on, hasImage: !!wpUrl, dim: prefs.dim, blur: prefs.blur }; },
    __wpReset: resetWallpaper,
    __wpApply: applyWallpaper
  };
})();
