// Service Worker für die App-Version: immer zuerst frisch aus dem Netz,
// ohne Netz die zuletzt geladene Fassung (z. B. auf der Bowlingbahn mit schlechtem Empfang).
const CACHE = 'tkd-quelle-v1';

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== self.location.origin) return;
  // OAuth-Antworten weder speichern noch aus alten Einträgen laden.
  const query = new URL(req.url).searchParams;
  if (['code','state','error','access_token'].some(k => query.has(k))) return;
  e.respondWith(
    fetch(req).then(res => {
      if (res.ok) {
        const kopie = res.clone();
        caches.open(CACHE).then(c => c.put(req, kopie));
      }
      return res;
    }).catch(() => caches.match(req, { ignoreSearch: true }))
  );
});

