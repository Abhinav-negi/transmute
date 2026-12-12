// Bump VERSION to drop old caches. HTML: network first (offline falls back to cache). Hashed assets, ffmpeg and fonts: cache first.
const VERSION = "transmute-v2"; // bump whenever @ffmpeg/core or any /ffmpeg/ file changes (cache-first below)

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

const put = (req, res) => {
  if (res.status === 200) { const copy = res.clone(); caches.open(VERSION).then((c) => c.put(req, copy)); }
  return res;
};

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (req.mode === "navigate" || (req.headers.get("accept") || "").includes("text/html")) {
    e.respondWith(fetch(req).then((res) => put(req, res)).catch(() => caches.match(req).then((m) => m || caches.match("/"))));
  } else if (/^\/(_astro|ffmpeg|fonts)\//.test(url.pathname) || /\.(woff2?|ttf)$/.test(url.pathname)) {
    e.respondWith(caches.match(req).then((m) => m || fetch(req).then((res) => put(req, res))));
  }
});
