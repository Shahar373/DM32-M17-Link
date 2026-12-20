/* SPDX-License-Identifier: MIT
 * M17Link Gateway service worker: caches the application shell only (index.html, hashed /assets/*, icons,
 * manifest) so the app opens when the gateway is briefly unreachable. API responses, the WebSocket, map tiles and
 * voice audio are NEVER cached: they always come from the gateway, so stale data is never shown as current. */
const CACHE = 'm17gw-shell-v1';
const SHELL = ['/', '/index.html', '/manifest.webmanifest', '/icons/icon.svg', '/icons/icon-192.png'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

function isShell(url) {
  return url.pathname.startsWith('/assets/') || url.pathname.startsWith('/icons/') ||
    url.pathname === '/manifest.webmanifest';
}

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/tiles/')) return; // never cached
  if (req.mode === 'navigate') {
    // network first; the cached shell only when the gateway does not answer
    e.respondWith(fetch(req).then((r) => {
      const copy = r.clone();
      if (r.ok) caches.open(CACHE).then((c) => c.put('/index.html', copy));
      return r;
    }).catch(() => caches.match('/index.html')));
    return;
  }
  if (isShell(url)) {
    e.respondWith(caches.match(req).then((hit) => hit || fetch(req).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); }
      return r;
    })));
  }
});
