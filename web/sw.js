/* 星流书阁 Service Worker：只缓存应用外壳，不缓存 API 与书库内容 */
const CACHE = 'shuge-v25-20261230-shell-4';
const SHELL = ['/', '/app.js', '/i18n.js', '/manifest.webmanifest', '/icons/icon-192.png', '/icons/icon-512.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()).catch(() => {}));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/opds') || url.pathname.startsWith('/kosync') || url.pathname.startsWith('/share/')) return;
  if (req.mode === 'navigate') {
    e.respondWith(fetch(req).catch(() => caches.match('/')));
    return;
  }
  if (url.pathname === '/app.js' || url.pathname === '/i18n.js' || url.pathname === '/') {
    e.respondWith(fetch(req).then(r => { const cl = r.clone(); caches.open(CACHE).then(c => c.put(req, cl)); return r; }).catch(() => caches.match(req)));
  }
});