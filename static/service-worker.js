/* Smart SIM Signal Finder Service Worker
 * Caches essential app shell assets ONLY.
 * Respects map tile caching terms: does NOT bulk-cache OpenStreetMap tiles.
 */

const CACHE_NAME = "smart-sim-finder-shell-v1";
const APP_SHELL = [
  "/",
  "/manifest.webmanifest",
  "/static/css/style.css",
  "/static/js/i18n.js",
  "/static/js/offline.js",
  "/static/js/location.js",
  "/static/js/voice.js",
  "/static/js/navigation.js",
  "/static/js/ai-chat.js",
  "/static/js/app.js",
  "/static/icons/logo.svg",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);

  // Respect OpenStreetMap / third-party map tile licenses: never bulk-cache tiles here.
  if (url.hostname.includes("openstreetmap.org") || url.hostname.includes("tile.")) {
    return;
  }

  // API requests: network-first (offline fallback handled transparently by app JS + IndexedDB).
  if (url.pathname.startsWith("/api/")) {
    event.respondWith(
      fetch(req).catch(() =>
        new Response(
          JSON.stringify({
            error: "offline",
            message: "Internet connection is unavailable. Use saved offline data if previously downloaded."
          }),
          { status: 503, headers: { "Content-Type": "application/json" } }
        )
      )
    );
    return;
  }

  // Same-origin static assets & navigation: cache-first with background refresh fallback
  if (url.origin === self.location.origin) {
    event.respondWith(
      caches.match(req).then((cached) => {
        const networkFetch = fetch(req)
          .then((resp) => {
            if (resp && resp.status === 200) {
              const copy = resp.clone();
              caches.open(CACHE_NAME).then((cache) => cache.put(req, copy));
            }
            return resp;
          })
          .catch(() => cached);
        return cached || networkFetch;
      })
    );
  }
});
