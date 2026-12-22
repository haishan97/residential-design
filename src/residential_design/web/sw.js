/* PWA service worker (v12, ZX-HCI-UI-001).
 *
 * Strategy
 *   - install : precache the versioned app shell, then skipWaiting() so a new
 *               worker takes over without waiting for every tab to close.
 *   - activate: delete every cache that is not the current CACHE, then
 *               clients.claim() so open pages are controlled immediately.
 *   - navigate: network-first; successful responses refresh the cache; when the
 *               network fails fall back to the cached page, then to "/" or
 *               "/plugins" so the app shell still boots offline.
 *   - static  : stale-while-revalidate; cached copy is returned immediately and
 *               a background fetch refreshes it for the next load.
 *   - API     : /v1/, /health, /downloads/, /docs, /openapi are never intercepted
 *               or cached; non-GET and cross-origin requests are left alone too.
 *
 * When adding files to SHELL, only list files that are actually shipped under
 * web/ (tests/test_pwa.py checks every entry exists). Large runtime assets such
 * as GLTF models are deliberately NOT precached; they are cached on first use
 * by the static stale-while-revalidate handler.
 */
const CACHE = "rd-shell-v12";
const SHELL = [
  "/",
  "/plugins",
  "/assets/styles.css",
  "/assets/app.js",
  "/assets/workbench.js",
  "/assets/real-products-gate.js",
  "/assets/i18n/index.js",
  "/assets/i18n/zh-CN.js",
  "/assets/i18n/en-US.js",
  "/assets/manifest.webmanifest",
  "/assets/icons/icon.svg",
  "/assets/icons/icon-192.png",
  "/assets/icons/icon-512.png",
  "/assets/icons/icon-maskable-512.png",
  "/assets/icons/apple-touch-icon.png",
  "/assets/vendor/lucide.min.js",
  "/assets/vendor/three.module.js",
  "/assets/vendor/three.core.min.js",
  "/assets/vendor/OrbitControls.js",
  "/assets/vendor/GLTFLoader.js",
  "/assets/vendor/BufferGeometryUtils.js"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      // cache: "reload" bypasses the HTTP cache so a new shell never precaches
      // stale bytes left over from the previous version.
      .then((cache) => cache.addAll(SHELL.map((url) => new Request(url, { cache: "reload" }))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key)))
      )
      .then(() => self.clients.claim())
  );
});

// Optional manual activation hook: page -> navigator.serviceWorker.controller.postMessage({type: "SKIP_WAITING"})
self.addEventListener("message", (event) => {
  const data = event.data;
  const type = typeof data === "string" ? data : data && data.type;
  if (type === "SKIP_WAITING") self.skipWaiting();
});

function isApi(url) {
  return (
    url.pathname.startsWith("/v1/") ||
    url.pathname === "/health" ||
    url.pathname.startsWith("/downloads/") ||
    url.pathname.startsWith("/docs") ||
    url.pathname.startsWith("/openapi")
  );
}

function isCacheable(response) {
  return Boolean(response) && response.ok && response.status === 200 && response.type === "basic";
}

async function networkFirst(request) {
  try {
    const response = await fetch(request);
    if (isCacheable(response)) {
      const copy = response.clone();
      caches
        .open(CACHE)
        .then((cache) => cache.put(request, copy))
        .catch(() => {});
    }
    return response;
  } catch (error) {
    const cached =
      (await caches.match(request, { ignoreSearch: true })) ||
      (await caches.match("/")) ||
      (await caches.match("/plugins"));
    if (cached) return cached;
    throw error;
  }
}

function staleWhileRevalidate(event, request) {
  return caches.open(CACHE).then(async (cache) => {
    const cached = await cache.match(request);
    const network = fetch(request)
      .then((response) => {
        if (isCacheable(response)) {
          const copy = response.clone();
          return cache.put(request, copy).catch(() => {}).then(() => response);
        }
        return response;
      })
      .catch((error) => {
        if (cached) return cached;
        throw error;
      });
    if (cached) {
      // Return the cached copy now; keep the worker alive until the refresh lands.
      event.waitUntil(network.catch(() => {}));
      return cached;
    }
    return network;
  });
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (isApi(url)) return;

  if (request.mode === "navigate") {
    event.respondWith(networkFirst(request));
    return;
  }

  // Range requests (media seeking) are left to the browser/network untouched.
  if (request.headers.has("range")) return;

  event.respondWith(staleWhileRevalidate(event, request));
});
