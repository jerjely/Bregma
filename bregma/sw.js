/* Shell files are fetched from the network first, so a push reaches the phone
 * on the next load; slices are cache-first, because a given slice never
 * changes and should keep working when the wifi does not. */
const SHELL = "bregma-shell-v7";
const DATA = "bregma-data-v1";
const SHELL_FILES = [
  "./", "index.html",
  "style.css?v=7", "coords.js?v=7", "sites.js?v=7", "app.js?v=7",
  "icon.svg", "icon-192.png", "manifest.webmanifest",
];

self.addEventListener("install", (ev) => {
  ev.waitUntil(
    caches.open(SHELL)
      .then((c) => c.addAll(SHELL_FILES))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (ev) => {
  ev.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((k) => k !== SHELL && k !== DATA).map((k) => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (ev) => {
  const url = new URL(ev.request.url);
  if (ev.request.method !== "GET" || url.origin !== self.location.origin) return;

  /* a slice: cache-first, it is immutable */
  if (url.pathname.includes("/data/")) {
    ev.respondWith(
      caches.match(ev.request).then((hit) => hit || fetch(ev.request).then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(DATA).then((c) => c.put(ev.request, copy));
        }
        return res;
      }))
    );
    return;
  }

  /* the app itself: network-first, so updates are picked up */
  ev.respondWith(
    fetch(ev.request)
      .then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(SHELL).then((c) => c.put(ev.request, copy));
        }
        return res;
      })
      .catch(() => caches.match(ev.request))
  );
});
