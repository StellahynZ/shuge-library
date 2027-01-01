/* 星流书阁 · ISBN 本地查重（搜索框输入 ISBN-10/13 时在本地书库比对，不联网） */
(function () {
  'use strict';
  if (typeof document === 'undefined') return;
  var DEBOUNCE = 380;
  var timer = null, seq = 0, lastKey = '';

  function isIsbnLike(s) {
    var t = String(s || '').trim();
    if (!t || t.length < 10 || t.length > 24) return false;
    if (!/^[0-9Xx\- ]+$/.test(t)) return false;
    var d = t.replace(/[^0-9Xx]/g, '').toUpperCase();
    if (d.length !== 10 && d.length !== 13) return false;
    if (d.indexOf('X') >= 0 && !(d.length === 10 && d.charAt(9) === 'X')) return false;
    return true;
  }

  function escHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c];
    });
  }

  function apiGet(path) {
    return fetch(path, { credentials: 'same-origin' }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error(j.error || j.message || ('HTTP ' + r.status));
        return j;
      });
    });
  }

  function css() {
    if (document.getElementById('isbn-hint-css')) return;
    var st = document.createElement('style');
    st.id = 'isbn-hint-css';
    st.textContent =
      '.isbn-hint{position:absolute;left:0;right:0;top:calc(100% + 6px);z-index:60;background:var(--panel);border:1px solid var(--line2);border-radius:12px;box-shadow:var(--shadow);padding:10px 12px;font-size:12.5px;color:var(--tx2);display:none;max-width:360px}' +
      '.isbn-hint.on{display:block}' +
      '.isbn-hint .ih-t{color:var(--tx);font-size:12.5px;margin-bottom:4px;line-height:1.5}' +
      '.isbn-hint .ih-m{margin:2px 0 6px;color:var(--tx3);font-size:11.5px;word-break:break-all}' +
      '.isbn-hint .ih-item{display:flex;align-items:center;gap:8px;padding:6px 8px;border-radius:8px;cursor:pointer;border:1px solid transparent;text-align:left;width:100%;background:none;color:var(--tx);min-height:36px}' +
      '.isbn-hint .ih-item:hover,.isbn-hint .ih-item:focus-visible{background:var(--panel2);border-color:var(--line)}' +
      '.isbn-hint .ih-item b{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;font-size:12.5px}' +
      '.isbn-hint .ih-item span{color:var(--tx3);font-size:11px;flex:none}' +
      '.isbn-hint .ih-reason{color:var(--tx3);font-size:11px;margin-top:4px}' +
      '.isbn-hint .ih-close{position:absolute;right:8px;top:6px;color:var(--tx3);font-size:13px;padding:2px 6px}' +
      '.isbn-hint .ih-close:hover{color:var(--tx)}';
    document.head.appendChild(st);
  }

  function ensureHint() {
    var box = document.getElementById('searchbox');
    if (!box) return null;
    css();
    var el = document.getElementById('isbn-hint');
    if (!el) {
      el = document.createElement('div');
      el.id = 'isbn-hint';
      el.className = 'isbn-hint';
      el.setAttribute('role', 'status');
      el.setAttribute('aria-live', 'polite');
      box.appendChild(el);
      el.addEventListener('click', function (e) {
        var c = e.target.closest('.ih-close');
        if (c) { hide(); return; }
        var it = e.target.closest('.ih-item');
        if (it && it.dataset.id) {
          hide();
          try {
            if (typeof openDetail === 'function') openDetail(it.dataset.id);
          } catch (err) {}
        }
      });
    }
    return el;
  }

  function hide() {
    var el = document.getElementById('isbn-hint');
    if (el) { el.classList.remove('on'); el.innerHTML = ''; }
  }

  function render(data) {
    var el = ensureHint();
    if (!el) return;
    var items = (data.matches || []).map(function (m) {
      return '<button type="button" class="ih-item" data-id="' + escHtml(m.id) + '">' +
        '<b>' + escHtml(m.title || '未命名') + '</b>' +
        '<span>' + escHtml((m.author || '') + (m.ext ? ' · ' + String(m.ext).toUpperCase() : '')) + '</span>' +
        '</button>';
    }).join('');
    el.innerHTML =
      '<button type="button" class="ih-close" title="关闭" aria-label="关闭">✕</button>' +
      '<div class="ih-t">' + escHtml(data.message || '') + (data.normalized ? '（' + escHtml(data.fmt || 'ISBN') + '：' + escHtml(data.normalized) + '）' : '') + '</div>' +
      items +
      (items ? '' : '<div class="ih-reason">仅比对本地书库（书名/作者/简介/元数据/EPUB 标识），不联网查询。</div>');
    el.classList.add('on');
  }

  function check(raw) {
    var el = ensureHint();
    if (!el) return;
    if (!isIsbnLike(raw)) { lastKey = ''; hide(); return; }
    var key = String(raw).replace(/[^0-9Xx]/g, '').toUpperCase();
    if (key === lastKey) return;
    lastKey = key;
    var mySeq = ++seq;
    apiGet('/api/isbn/lookup?isbn=' + encodeURIComponent(raw.trim()))
      .then(function (d) { if (mySeq === seq) render(d); })
      .catch(function (e) {
        if (mySeq !== seq) return;
        el.innerHTML = '<button type="button" class="ih-close" title="关闭" aria-label="关闭">✕</button>' +
          '<div class="ih-t">ISBN 本地查重失败：' + escHtml(e.message || '请稍后再试') + '</div>';
        el.classList.add('on');
      });
  }

  function bind() {
    var q = document.getElementById('q');
    if (!q || q.dataset.isbnBound) return;
    q.dataset.isbnBound = '1';
    q.addEventListener('input', function () {
      clearTimeout(timer);
      var v = q.value || '';
      if (!isIsbnLike(v)) { lastKey = ''; hide(); return; }
      timer = setTimeout(function () { check(v); }, DEBOUNCE);
    });
    q.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') hide();
    });
    document.addEventListener('click', function (e) {
      var host = document.getElementById('searchbox');
      var hint = document.getElementById('isbn-hint');
      if (!hint || !hint.classList.contains('on')) return;
      if (host && host.contains(e.target)) return;
      hide();
    });
  }

  function boot() {
    if (document.getElementById('q')) bind();
    else setTimeout(boot, 400);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
