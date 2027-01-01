/* 星流书阁 · 书阁实验室（扩展开关中心，默认全部关闭，不占主界面） */
(function () {
  'use strict';
  if (typeof document === 'undefined') return;
  if (location.pathname === '/inbox' || location.pathname === '/remote') return;

  var ITEMS = [];
  var loaded = false;

  function escHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c];
    });
  }

  function fetchJson(path, opt) {
    opt = opt || {};
    var headers = Object.assign({}, opt.headers || {});
    try { if (opt.method && opt.method !== 'GET' && typeof S !== 'undefined' && S.csrf) headers['X-CSRF-Token'] = S.csrf; } catch (e) {}
    return fetch(path, Object.assign({ credentials: 'same-origin' }, opt, { headers: headers })).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error(j.error || j.message || ('HTTP ' + r.status));
        return j;
      });
    });
  }

  function toastSafe(msg) {
    try { if (typeof toast === 'function') { toast(msg); return; } } catch (e) {}
    var t = document.getElementById('toast');
    if (t) { t.textContent = msg; t.classList.add('on'); setTimeout(function () { t.classList.remove('on'); }, 2400); }
  }

  function css() {
    if (document.getElementById('lab-css')) return;
    var st = document.createElement('style');
    st.id = 'lab-css';
    st.textContent =
      '.lab-card{border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin-top:10px;background:var(--panel2)}' +
      '.lab-card .lc-head{display:flex;align-items:flex-start;gap:10px}' +
      '.lab-card .lc-name{font-weight:600;color:var(--tx);font-size:13.5px}' +
      '.lab-card .lc-tag{display:inline-block;margin-left:6px;font-size:10.5px;padding:1px 6px;border-radius:999px;border:1px solid var(--line2);color:var(--tx3);vertical-align:middle}' +
      '.lab-card .lc-desc{color:var(--tx2);font-size:12px;line-height:1.65;margin-top:5px}' +
      '.lab-card .lc-row{display:flex;align-items:center;gap:10px;margin-top:10px;flex-wrap:wrap}' +
      '.lab-sw{display:inline-flex;align-items:center;gap:7px;min-height:36px;padding:0 12px;border-radius:999px;border:1px solid var(--line2);background:var(--panel);color:var(--tx2);font-size:12.5px}' +
      '.lab-sw.on{background:var(--gold-dim);color:var(--gold2);border-color:var(--gold)}' +
      '.lab-sub{color:var(--tx3);font-size:11.5px;margin-top:8px}' +
      '#btn-lab{min-height:36px}';
    document.head.appendChild(st);
  }

  function bodyHtml() {
    var rows = ITEMS.map(function (it) {
      return '<div class="lab-card" data-lab-id="' + escHtml(it.id) + '">' +
        '<div class="lc-head"><div style="flex:1;min-width:0">' +
        '<div class="lc-name">' + escHtml(it.name) + (it.experimental ? '<span class="lc-tag">实验</span>' : '') + '</div>' +
        '<div class="lc-desc">' + escHtml(it.desc || '') + '</div>' +
        '</div></div>' +
        '<div class="lc-row">' +
        '<button type="button" class="lab-sw' + (it.enabled ? ' on' : '') + '" data-lab-toggle="' + escHtml(it.id) + '" aria-pressed="' + (it.enabled ? 'true' : 'false') + '">' +
        (it.enabled ? '已开启 · 点此关闭' : '已关闭 · 点此开启') + '</button>' +
        '</div></div>';
    }).join('');
    return '<h3>书阁实验室</h3>' +
      '<div class="v2-msg">这里放的是默认关闭的实验性扩展，打开开关后才出现在界面上；所有扩展都只在本机/同一 Wi-Fi 局域网内工作，不联网、不改动原书和已有数据。</div>' +
      (rows || '<div class="v2-msg" style="margin-top:10px">暂无可用的扩展。</div>') +
      '<div class="lab-sub">关闭开关会立即移除对应入口；投递箱在侧栏「投递箱」里按需手动开启，不在此列。</div>' +
      '<div class="mrow"><button class="btn ghost" data-toolact="close">关闭</button></div>';
  }

  function refresh() {
    return fetchJson('/api/lab/state').then(function (d) {
      ITEMS = d.items || [];
      loaded = true;
      var modal = document.getElementById('modal');
      if (modal && modal.classList.contains('on') && document.querySelector('.lab-card')) {
        if (typeof modalCard === 'function') modalCard(bodyHtml());
      }
      try { document.dispatchEvent(new CustomEvent('shuge-lab-change', { detail: { switches: d.switches || {} } })); } catch (e) {}
    }).catch(function (e) {
      toastSafe('读取实验室开关失败：' + (e.message || '请稍后再试'));
    });
  }

  function toggle(id, btn) {
    var cur = ITEMS.filter(function (x) { return x.id === id; })[0];
    var next = !(cur && cur.enabled);
    if (btn) btn.disabled = true;
    fetchJson('/api/lab/toggle', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: id, enabled: next })
    }).then(function (d) {
      ITEMS = d.items || ITEMS;
      if (typeof modalCard === 'function') modalCard(bodyHtml());
      toastSafe(next ? '已开启：' + (cur ? cur.name : id) : '已关闭');
      try { document.dispatchEvent(new CustomEvent('shuge-lab-change', { detail: { switches: d.switches || {} } })); } catch (e) {}
    }).catch(function (e) {
      if (btn) btn.disabled = false;
      toastSafe('操作失败：' + (e.message || '请稍后再试'));
    });
  }

  function open() {
    css();
    fetchJson('/api/lab/state').then(function (d) {
      ITEMS = d.items || [];
      loaded = true;
      if (typeof modalCard === 'function') modalCard(bodyHtml());
      try { document.dispatchEvent(new CustomEvent('shuge-lab-change', { detail: { switches: d.switches || {} } })); } catch (e) {}
    }).catch(function (e) {
      if (typeof modalCard === 'function') modalCard('<h3>书阁实验室</h3><div class="v2-msg" style="color:var(--red)">读取失败：' + escHtml(e.message || '') + '</div><div class="mrow"><button class="btn ghost" data-toolact="close">关闭</button></div>');
    });
  }

  document.addEventListener('click', function (e) {
    var sw = e.target.closest('[data-lab-toggle]');
    if (sw) { toggle(sw.dataset.labToggle, sw); return; }
    if (e.target.closest('#btn-lab')) { open(); }
  });

  function injectEntry() {
    if (document.getElementById('btn-lab')) return;
    try {
      if (typeof S !== 'undefined' && S.auth && S.auth.share_mode &&
          S.auth.user && S.auth.user.role === 'guest') return;
    } catch (e) {}
    var foot = document.querySelector('#side .side-foot');
    if (!foot) return;
    css();
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'side-btn';
    b.id = 'btn-lab';
    b.title = '书阁实验室：默认关闭的扩展功能';
    b.innerHTML = '<svg viewBox="0 0 24 24"><path d="M9 3h6"/><path d="M10 3v6l-4.5 8a2 2 0 0 0 1.7 3h9.6a2 2 0 0 0 1.7-3L14 9V3"/><line x1="8" y1="15" x2="16" y2="15"/></svg><span>实验室</span>';
    var scan = document.getElementById('btn-scan');
    if (scan && scan.parentNode === foot) foot.insertBefore(b, scan);
    else foot.appendChild(b);
  }

  function boot() {
    injectEntry();
    if (!document.getElementById('btn-lab')) setTimeout(boot, 500);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
