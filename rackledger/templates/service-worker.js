const cacheName = "rackledger-offline-{{ revision }}";
const offlinePage = "/offline";
const stylesheet = {{ asset('app.css')|tojson }};

self.addEventListener("install", event => {
  event.waitUntil((async () => {
    const cache = await caches.open(cacheName);
    await cache.addAll([offlinePage, stylesheet].map(path =>
      new Request(path, {credentials: "omit", cache: "reload"})
    ));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter(name => name.startsWith("rackledger-offline-") &&
      name !== cacheName).map(name => caches.delete(name)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (request.mode === "navigate" && !url.pathname.startsWith("/v1")) {
    event.respondWith(fetch(request).catch(async () => {
      const cache = await caches.open(cacheName);
      return (await cache.match(offlinePage)) || Response.error();
    }));
  } else if (url.pathname + url.search === stylesheet) {
    event.respondWith(caches.open(cacheName).then(async cache =>
      (await cache.match(stylesheet)) || fetch(request)
    ));
  }
});
