// SafeExit 서비스 워커: 서버나 인터넷이 끊겨도 마지막으로 본 화면이 열리게 한다.
//  - 화면 파일(html·css·js)과 건물 데이터: 먼저 서버에서 받고, 실패하면 저장본 사용 (network-first)
//  - 파노라마·현장 사진: 한 번 받은 사진은 저장본을 바로 사용 (cache-first)
// 파일 구조를 크게 바꾸면 CACHE 이름의 숫자를 올린다 → 예전 저장본이 지워진다.
const CACHE = "safeexit-v11";
const SHELL = [
  "/app/",
  "/app/style.css?v=16",
  "/app/minimap.js?v=16",
  "/app/photocard.js?v=16",
  "/app/assembly.js?v=16",
  "/app/offline.js?v=16",
  "/app/app.js?v=16",
  "/app/vendor/pannellum/pannellum.js",
  "/app/vendor/pannellum/pannellum.css",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)));
  self.skipWaiting();   // 새 버전을 바로 사용
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;   // POST(/scan, /event) 는 건드리지 않음

  if (req.mode === "navigate") {
    // /app/?t=k7Qp2a 처럼 주소 뒤가 달라도 같은 화면 → "/app/" 하나로 저장
    event.respondWith(networkFirst(req, "/app/"));
  } else if (url.pathname.startsWith("/pano/") || url.pathname.startsWith("/photo/")) {
    event.respondWith(cacheFirst(req));
  } else if (
    url.pathname.startsWith("/app/") ||
    url.pathname === "/building" ||
    url.pathname.startsWith("/panorama/")
  ) {
    event.respondWith(networkFirst(req));
  }
});

async function networkFirst(req, key) {
  const cache = await caches.open(CACHE);
  let res = null;
  try {
    res = await fetch(req);
    if (res.ok) {
      cache.put(key || req, res.clone());
      return res;
    }
    if (res.status < 500) return res;   // 404 같은 '정상적인 거절'은 그대로 보여 준다
  } catch (err) {
    // 인터넷 자체가 끊김 → 아래에서 저장본 사용
  }
  // 서버가 꺼졌을 때: Tailscale Funnel 은 '연결 실패' 대신 502 오류 페이지를 돌려준다 → 저장본 사용
  const hit = await cache.match(key || req);
  if (hit) return hit;
  if (res) return res;
  return new Response("오프라인", { status: 503 });
}

async function cacheFirst(req) {
  const cache = await caches.open(CACHE);
  const hit = await cache.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok) cache.put(req, res.clone());
  return res;
}
