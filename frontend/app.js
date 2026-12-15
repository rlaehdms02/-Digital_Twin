// ---------- 설정 ----------
// 같은 서버에서 화면을 열기 때문에, 서버 주소는 현재 페이지 주소를 그대로 쓴다
const API = location.origin;
const WS_BASE = API.replace(/^http/, "ws");

const ARROWS = { left: "←", right: "→", arrive: "⛳", straight: "↑", stairs_down: "⬇", stairs_up: "⬆" };

let socket = null;      // WebSocket 연결
let nodeId = null;      // 현재 위치 (예: "P1")
let voiceOn = false;    // 음성 안내 켜짐 여부
let lastPathKey = "";   // 경로가 바뀌었는지 비교용
let wasEmergency = false; // 직전에 화재 상황이었는지
let viewer = null;        // Pannellum 360° 뷰어
let pano = null;          // 현재 위치의 파노라마 정보
let hotspotIds = [];      // 지금 화면에 올라가 있는 핫스팟 id
let headingDeg = 0;       // QR 앞에 선 사람이 바라보는 방향
let latest = null;        // 가장 최근에 받은 { route, state } (사진 로딩이 끝난 뒤 화살표 그릴 때 사용)

// ---------- 화면 그리기 ----------
function render(route, state) {
  const nextCard = document.querySelector(".next");
  const stepsCard = document.getElementById("steps").closest(".card");

  // 1) 화재 경고 배너
  document.getElementById("alert").classList.toggle("hidden", !state.emergency);

  // 1-1) 360° 사진 위 화살표 갱신
  updateHotspots(route, state);

  // 2) 출구까지 갈 수 없을 때
  if (!route.reachable) {
    nextCard.classList.add("danger");
    document.getElementById("arrow").textContent = "⛔";
    document.getElementById("next-text").textContent = "출구로 갈 수 없습니다";
    document.getElementById("summary").textContent = "그 자리에서 119에 연락하고 구조를 기다리세요";
    stepsCard.classList.add("hidden");
    announce("출구로 갈 수 없습니다. 119에 연락하세요.", true);
    return;
  }
  nextCard.classList.remove("danger");
  stepsCard.classList.remove("hidden");

  // 3) 다음 안내 (첫 번째 문장)
  const first = route.instructions[0];
  document.getElementById("arrow").textContent = ARROWS[first.action] || "↑";
  document.getElementById("next-text").textContent = first.text;
  document.getElementById("summary").textContent =
    `출구까지 ${Math.round(route.distance_m)}m · ${route.path.join(" → ")}`;

  // 4) 전체 안내 목록
  const list = document.getElementById("steps");
  list.innerHTML = "";
  route.instructions.forEach((step, i) => {
    const li = document.createElement("li");
    li.textContent = step.text;
    if (i === 0) li.className = "current";
    list.appendChild(li);
  });

  // 5) 알림: 경로가 바뀌었거나, 화재가 새로 발생했으면 진동 + 음성
  const key = route.path.join(",");
  const changed = lastPathKey !== "" && key !== lastPathKey;
  const newFire = state.emergency && !wasEmergency && lastPathKey !== "";
  lastPathKey = key;
  wasEmergency = state.emergency;
  if (changed) {
    announce(`경로가 바뀌었습니다. ${first.text}`, true);
    lookAtNext(route);
  } else if (newFire) {
    announce(`화재가 발생했습니다. 현재 경로는 안전합니다. ${first.text}`, true);
  }
}

// ---------- 진동·음성 ----------
function announce(text, urgent) {
  if (urgent && navigator.vibrate) navigator.vibrate([300, 100, 300]);
  if (voiceOn && "speechSynthesis" in window) {
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "ko-KR";
    speechSynthesis.speak(u);
  }
}

// ---------- QR 스캔 (지금은 버튼으로 대신) ----------
async function scan(token) {
  const res = await fetch(`${API}/scan`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token }),
  });
  if (!res.ok) {
    alert("등록되지 않은 QR 코드입니다");
    return;
  }
  const data = await res.json();
  nodeId = data.node.id;
  lastPathKey = "";
  wasEmergency = false;

  document.getElementById("picker").classList.add("hidden");
  document.getElementById("guide").classList.remove("hidden");
  document.getElementById("location").textContent = `${data.node.id} · ${data.node.name}`;

  headingDeg = data.viewer_heading_deg || 0;
  try {
    await loadPanorama(nodeId);
  } catch (err) {
    console.error("파노라마 오류:", err);   // 사진이 안 떠도 안내는 계속
    document.querySelector(".pano-card").classList.add("hidden");
  }
  render(data.route, data.state);
  connect();
}

// ---------- 360° 파노라마 ----------
async function loadPanorama(id) {
  const card = document.querySelector(".pano-card");
  if (viewer) { viewer.destroy(); viewer = null; }
  hotspotIds = [];
  latest = null;

  const res = await fetch(`${API}/panorama/${id}`);
  if (!res.ok) {               // 출구처럼 사진이 없는 위치
    pano = null;
    card.classList.add("hidden");
    return;
  }
  pano = await res.json();
  card.classList.remove("hidden");

  viewer = pannellum.viewer("pano", {
    type: "equirectangular",
    panorama: API + pano.url,
    autoLoad: true,
    showControls: false,
    // 처음 화면 = QR 앞에 선 사람이 실제로 바라보는 방향
    yaw: normYaw(pano.yaw_of_north_deg + headingDeg),
    pitch: -5,
    hfov: 100,
      hotSpots: [],                   // 화살표는 updateHotspots()에서 넣는다
    orientationOnByDefault: false,  // 자이로는 아래 load 이벤트에서 지원될 때만 켠다
  });
  // 사진 로딩이 끝나야 화살표를 올릴 수 있다
  viewer.on("load", () => {
    if (latest) updateHotspots(latest.route, latest.state);
    // 자이로(휴대폰 기울기)는 https + 휴대폰에서만 지원된다. 지원될 때만 켠다
    if (viewer.isOrientationSupported()) viewer.startOrientation();
  });
}

function normYaw(deg) {
  return ((deg + 180) % 360 + 360) % 360 - 180;
}

function updateHotspots(route, state) {
  latest = { route, state };
  if (!viewer || !pano || !viewer.isLoaded()) return;
  hotspotIds.forEach((id) => viewer.removeHotSpot(id));
  hotspotIds = [];

  const nextEdge = route.reachable ? route.edges[0] : null;
  const blocked = new Set(state.blocked_edges || []);

  pano.hotspots.forEach((hs) => {
    let cls, icon, label;
    if (hs.kind === "info") {
      cls = "hs-other"; icon = "ⓘ"; label = hs.label || "정보";
    } else if (blocked.has(hs.edge_id)) {
      cls = "hs-blocked"; icon = "✕"; label = "차단";
    } else if (hs.edge_id === nextEdge) {
      cls = "hs-next"; icon = "⬆"; label = hs.kind === "exit" ? "출구" : "이쪽으로";
    } else {
      cls = "hs-other"; icon = "•"; label = hs.target_node || "";
    }
    viewer.addHotSpot({
      id: hs.id,
      pitch: hs.pitch,
      yaw: hs.yaw,
      cssClass: `hs ${cls}`,
      createTooltipFunc: (div) => { div.innerHTML = `<b>${icon}</b><small>${label}</small>`; },
    });
    hotspotIds.push(hs.id);
  });
}

function lookAtNext(route) {
  if (!viewer || !pano || !route.reachable) return;
  if (!viewer.isLoaded()) return;
  const hs = pano.hotspots.find((h) => h.edge_id === route.edges[0]);
  if (hs) viewer.lookAt(hs.pitch, hs.yaw, 100, 1000);   // 1초 동안 부드럽게 회전
}

// ---------- 실시간 연결 ----------
function connect() {
  if (socket) {
    socket.onclose = null;   // 예전 연결이 닫힐 때 재연결하지 않도록
    socket.close();
  }
  const ws = new WebSocket(`${WS_BASE}/ws/${nodeId}`);
  socket = ws;
  const badge = document.getElementById("conn");

  ws.onopen = () => {
    badge.textContent = "실시간 연결됨";
    badge.className = "conn on";
  };
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.type === "route_update") render(msg.route, msg.state);
  };
  ws.onclose = () => {
    badge.textContent = "재연결 중…";
    badge.className = "conn off";
    setTimeout(connect, 2000);   // 끊기면 2초 뒤 다시 연결
  };
}

// ---------- 시작 ----------
document.querySelectorAll("[data-token]").forEach((btn) =>
  btn.addEventListener("click", () => scan(btn.dataset.token))
);

document.getElementById("voice").addEventListener("click", (e) => {
  voiceOn = !voiceOn;   // 누를 때마다 켜짐 ↔ 꺼짐
  if (voiceOn) {
    e.target.textContent = "🔊 음성 안내 켜짐 (누르면 끄기)";
    announce(document.getElementById("next-text").textContent, false);
  } else {
    e.target.textContent = "🔇 음성 안내 꺼짐 (누르면 켜기)";
    speechSynthesis.cancel();   // 읽고 있던 문장도 바로 멈춤
  }
});

// QR 주소로 들어온 경우: /app/?t=k7Qp2a
const tokenFromUrl = new URLSearchParams(location.search).get("t");
if (tokenFromUrl) scan(tokenFromUrl);
