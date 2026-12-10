// ---------- 설정 ----------
// 같은 서버에서 화면을 열기 때문에, 서버 주소는 현재 페이지 주소를 그대로 쓴다
const API = location.origin;
const WS_BASE = API.replace(/^http/, "ws");

const ARROWS = { left: "←", right: "→", arrive: "⛳", straight: "↑" };

let socket = null;      // WebSocket 연결
let nodeId = null;      // 현재 위치 (예: "P1")
let voiceOn = false;    // 음성 안내 켜짐 여부
let lastPathKey = "";   // 경로가 바뀌었는지 비교용

// ---------- 화면 그리기 ----------
function render(route, state) {
  const nextCard = document.querySelector(".next");
  const stepsCard = document.getElementById("steps").closest(".card");

  // 1) 화재 경고 배너
  document.getElementById("alert").classList.toggle("hidden", !state.emergency);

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

  // 5) 경로가 바뀌었으면 진동 + 음성으로 알림
  const key = route.path.join(",");
  const changed = lastPathKey !== "" && key !== lastPathKey;
  lastPathKey = key;
  if (changed) announce(`경로가 바뀌었습니다. ${first.text}`, true);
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

  document.getElementById("picker").classList.add("hidden");
  document.getElementById("guide").classList.remove("hidden");
  document.getElementById("location").textContent = `${data.node.id} · ${data.node.name}`;

  render(data.route, data.state);
  connect();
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
