/* 星流书阁 Service Worker：只缓存应用外壳，不缓存 API 与书库内容 */
const CACHE = 'shuge-v30-20270101-shell-30';
const SHELL = ['/', '/app.js', '/enhance.js', '/motion.css', '/motion.js', '/help-data.js', '/i18n.js', '/shelf3d.js', '/inbox.js', '/overview.js', '/merge.js', '/lab.js', '/isbn.js', '/remote.js', '/toolbox.js', '/manifest.webmanifest', '/icons/icon-192.png', '/icons/icon-512.png'];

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
  if (['/', '/app.js', '/enhance.js', '/motion.css', '/motion.js', '/help-data.js', '/i18n.js', '/shelf3d.js', '/inbox.js', '/overview.js', '/merge.js', '/lab.js', '/isbn.js', '/remote.js', '/toolbox.js'].indexOf(url.pathname) >= 0) {
    e.respondWith(fetch(req).then(r => {
      if (r && r.ok) { const cl = r.clone(); caches.open(CACHE).then(c => c.put(req, cl)); }
      return r;
    }).catch(() => caches.match(req).then(hit => hit || caches.match(req, { ignoreSearch: true }))));
  }
});