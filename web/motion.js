/* ============================================================
   星流书阁 · 动效交互（v2.5.20270101.29）
   - C 方案：主按钮墨滴涟漪（仅主按钮，事件委托，不拦截点击）
   - B 方案：章节切换动画结束即释放图层，保证正文长期清晰
   - 统一读取“减少动效”与系统 prefers-reduced-motion
   ============================================================ */
(function () {
  'use strict';

  var reduceMQ = (window.matchMedia) ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;

  function motionEnabled() {
    if (document.body && document.body.classList.contains('reduce-motion')) return false;
    if (reduceMQ && reduceMQ.matches) return false;
    return true;
  }

  // C 方案：主按钮墨滴涟漪。监听 pointerdown，不 preventDefault，不影响原有 click。
  document.addEventListener('pointerdown', function (e) {
    if (e.button !== 0 || !motionEnabled()) return;
    var t = e.target;
    var btn = (t && t.closest) ? t.closest('button.btn.gold,button.btn.primary,button.xl-btn.primary,button.setup-btn.primary') : null;
    if (!btn || btn.disabled) return;
    var rect = btn.getBoundingClientRect();
    if (!rect.width || !rect.height) return;

    var size = Math.max(rect.width, rect.height) * 2;
    var cx = rect.width / 2;
    var cy = rect.height / 2;
    if (typeof e.clientX === 'number' && (e.clientX || e.clientY)) {
      cx = e.clientX - rect.left;
      cy = e.clientY - rect.top;
    }

    var ink = document.createElement('span');
    ink.className = 'm-ripple';
    ink.setAttribute('aria-hidden', 'true');
    ink.style.width = size + 'px';
    ink.style.height = size + 'px';
    ink.style.left = (cx - size / 2) + 'px';
    ink.style.top = (cy - size / 2) + 'px';
    btn.appendChild(ink);
    window.setTimeout(function () {
      if (ink.parentNode) ink.parentNode.removeChild(ink);
    }, 520);
  }, { passive: true });

  // B 方案：章节淡入结束立即移除 class，避免 transform 合成层长期驻留导致正文发虚。
  document.addEventListener('animationend', function (e) {
    var el = e.target;
    if (!el || el.id !== 'r-content' || e.animationName !== 'mChapterIn') return;
    if (el.classList) el.classList.remove('motion-chapter-in');
  }, true);

  window.SHUGEMotion = {
    enabled: motionEnabled,
    version: '2.5.20270101.29'
  };
})();
