// ---------- 설정 ----------
// 같은 서버에서 화면을 열기 때문에, 서버 주소는 현재 페이지 주소를 그대로 쓴다
const API = location.origin;
const WS_BASE = API.replace(/^http/, "ws");

const ARROWS = { left: "←", right: "→", arrive: "⛳", straight: "↑", stairs_down: "⬇", stairs_up: "⬆", unknown: "⚠" };

let socket = null;      // WebSocket 연결
let nodeId = null;      // 현재 위치 (예: "P1")
let voiceOn = true;     // 음성 안내 켜짐 여부 (기본 켜짐: 화재 때 버튼을 찾지 않아도 되게)
let lastPathKey = "";   // 경로가 바뀌었는지 비교용
let wasEmergency = false; // 직전에 화재 상황이었는지
let viewer = null;        // Pannellum 360° 뷰어
let pano = null;          // 현재 위치의 파노라마 정보
let hotspotIds = [];      // 지금 화면에 올라가 있는 핫스팟 id
let headingDeg = 0;       // QR 앞에 선 사람이 바라보는 방향
let latest = null;        // 가장 최근에 받은 { route, state } (사진 로딩이 끝난 뒤 화살표 그릴 때 사용)
let current = null;       // 화면에 그리고 있는 { route, state } (화재 모드 버튼용)
let wakeLock = null;      // 화재 중 화면이 꺼지지 않게 잡아 두는 객체
let wakeLockPending = false;
let lastUpdateAt = null;  // 서버에서 마지막으로 안내를 받은 시각 (ms)
let retry = 0;            // 재연결 시도 횟수 (간격을 1초, 2초, 4초… 로 늘림)
let retryTimer = null;
let destination = "";     // 길찾기 목적지 노드 ("" = 가장 가까운 출구)
let nodeNames = {};       // { P1: "서측 복도 끝 ...", ... } 목적지 목록·안내 문구용
let buildingData = null;  // GET /building 결과 (미니맵·목적지 목록용, 오프라인이면 폰에 저장해 둔 것)
let stepHistory = [];         // 지나온 지점 [{ id, heading }] ('이전 지점' 버튼용)

// 경로를 따라갈 때 멈추지 않고 지나가는 지점 (방 문 앞처럼 복도 중간에 있는 점)
const PASS_THROUGH = new Set(["door_front"]);

// ---------- 소리 잠금 해제 / 구조 대기 ----------
// 폰 브라우저는 사용자가 화면을 한 번 누르기 전에는 소리(음성·삐 소리)를 못 낸다.
let audioUnlocked = false;  // 화면을 한 번이라도 눌렀는지
let justUnlocked = false;   // 방금 누른 터치가 잠금 해제였는지 (그 터치로 음성 버튼이 꺼지지 않게)
let audioCtx = null;        // '여기 있어요' 삐 소리용
let rescue = null;          // 구조 대기 화면: null | "trapped"(길 막힘) | "smoke"(연기로 이동 불가)
let helpSentFor = null;     // 구조 요청을 보낸 위치
let beacon = null;          // '여기 있어요' 소리 반복 타이머
let repeatTimer = null;     // 화재 중 음성 반복 타이머

// ---------- 화면 그리기 ----------
function render(route, state) {
  const nextCard = document.querySelector(".next");
  const stepsCard = document.getElementById("steps").closest(".card");

  // 1) 화재 경고 배너
  document.getElementById("alert").classList.toggle("hidden", !state.emergency);

  // 1-1) 360° 사진 위 화살표 갱신
  updateHotspots(route, state);

  // 1-1-1) 지금 무슨 안내를 하고 있는지 (길찾기 / 출구 / 화재)
  updateModeLabel(route, state);

  // 1-2) 화재 모드 화면 (경로가 바뀌면 사진을 보고 있었어도 화재 화면을 다시 띄운다)
  current = { route, state };
  drawMaps(route, state);   // 미니맵 (길찾기 화면 + 화재 화면)
  updateStepButtons(route); // '다음 지점 도착' / '이전 지점' 버튼
  drawPhoto(route, state);  // 가야 할 길 사진 (평상시 길찾기)
  renderFire(route, state);

  // 2-1) 길찾기 중 목적지로 가는 길이 막혔을 때 (평상시라 119 안내는 하지 않는다)
  if (!route.reachable && route.goal && !state.emergency) {
    nextCard.classList.add("danger");
    document.getElementById("arrow").textContent = "🚧";
    document.getElementById("next-text").textContent = "목적지로 가는 길이 막혀 있습니다";
    document.getElementById("summary").textContent = "다른 목적지를 고르거나 '가장 가까운 출구'로 바꾸세요";
    stepsCard.classList.add("hidden");
    lastPathKey = "blocked";
    return;
  }

  // 2) 출구까지 갈 수 없을 때
  if (!route.reachable) {
    nextCard.classList.add("danger");
    document.getElementById("arrow").textContent = "⛔";
    document.getElementById("next-text").textContent = "출구로 갈 수 없습니다";
    document.getElementById("summary").textContent = "그 자리에서 119에 연락하고 구조를 기다리세요";
    stepsCard.classList.add("hidden");
    if (!state.emergency) announce("출구로 갈 수 없습니다. 119에 연락하세요.", true);   // 화재 중에는 구조 대기 화면이 말한다
    lastPathKey = "unreachable";
    return;
  }
  nextCard.classList.remove("danger");
  stepsCard.classList.remove("hidden");

  // 3) 다음 안내 (첫 번째 문장)
  const first = route.instructions[0];
  const turn = startTurn(route);       // 화재 화면과 같게: 지금 당장 어느 쪽으로 돌지
  document.getElementById("arrow").textContent = turn ? turn.icon : (ARROWS[first.action] || "↑");
  document.getElementById("next-text").textContent = turn && turn.order ? `먼저 ${turn.order}. 그다음 ${first.text}` : first.text;
  updateSummary(route);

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
  const say = state.emergency ? document.getElementById("fire-text").textContent : first.text;
  if (state.emergency && rescue) {
    // 구조 대기 화면이면 그쪽 안내(setRescue)가 이미 말했다
  } else if (newFire) {
    // 서버는 '안전'을 보장하지 않는다 → "안전합니다" 대신 "빨리 밖으로 나가세요"
    announce(fullMessage(), true);
  } else if (changed) {
    announce(`경로가 바뀌었습니다. ${say}`, true);
    lookAtNext(route);
  }
}

// ---------- 미니맵 ----------
// 길찾기 화면(밝은 색)과 화재 화면(어두운 빨강) 두 군데에 같은 경로를 그린다
function drawMaps(route, state) {
  const opts = { headingDeg, startId: nodeId };
  SafeMap.draw(document.getElementById("map"), buildingData, route, state, opts);
  SafeMap.draw(document.getElementById("fire-map"), buildingData, route, state, { ...opts, fire: true });
}

// ---------- 가야 할 길 사진 카드 ----------
// 화재 중에는 숨긴다 (화재 화면은 화살표만 크게). 360° 사진이 있는 지점도 그쪽을 쓰므로 숨긴다
function drawPhoto(route, state) {
  const el = (id) => document.getElementById(id);
  const shown = SafePhoto.draw(
    { card: el("photo-card"), img: el("photo-img"), svg: el("photo-svg"), arrow: el("photo-arrow"), badge: el("photo-badge"), turn: el("photo-turn"), text: el("photo-text") },
    buildingData, route,
    { api: API, turn: startTurn(route), first: route.instructions[0] && route.instructions[0].text, hidden: state.emergency || !!pano }
  );
  document.querySelector(".next").classList.toggle("compact", shown);   // 사진이 있으면 아래 화살표는 작게
  SafePhoto.preload(buildingData, route, API);
}

// ---------- 진동·음성 ----------
function announce(text, urgent) {
  if (urgent && navigator.vibrate) navigator.vibrate([300, 100, 300]);
  if (voiceOn && audioUnlocked && text && "speechSynthesis" in window) {
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "ko-KR";
    speechSynthesis.speak(u);
  }
}

// ---------- 화재 모드 화면 ----------
// 연기 속에서는 화면을 오래 볼 수 없으므로: 큰 화살표 + 한 줄 안내 + 남은 거리만 보여 준다
function renderFire(route, state) {
  const fire = document.getElementById("fire");

  if (!state.emergency) {           // 평상시로 돌아오면 화재 화면·소리·구조 대기를 모두 끈다
    fire.classList.add("hidden");
    fire.classList.remove("rescue", "safe");
    SafeAssembly.reset();
    rescue = null;
    helpSentFor = null;             // 서버도 초기화(reset)되면서 구조 요청을 지운다
    stopBeacon();
    stopRepeat();
    releaseScreen();
    return;
  }

  keepScreenOn();
  startRepeat();
  fire.classList.remove("hidden");
  // 아직 화면을 한 번도 안 눌렀으면 소리를 낼 수 없다 → 누르라고 크게 알려 준다
  document.getElementById("tap-voice").classList.toggle("hidden", !voiceOn || audioUnlocked);

  // 출구로 갈 길이 없으면 구조 대기 화면, 길이 다시 열리면 대피 안내로 돌아간다
  if (!route.reachable) setRescue("trapped");
  else if (rescue === "trapped") setRescue(null);
  fire.classList.toggle("rescue", !!rescue);
  const atExit = !rescue && route.path.length === 1;   // 출구에 도착함 → 초록 화면 (집결지 → 대피 완료)
  fire.classList.toggle("safe", atExit);
  if (!atExit) {                                       // 집결지 화면에서 바꾼 버튼을 원래대로
    document.getElementById("smoke-btn").classList.remove("hidden");
    document.getElementById("fire-back-step").textContent = "↩ 이전 지점으로";
  }
  if (rescue) { renderRescue(route); return; }
  if (atExit) { SafeAssembly.draw(buildingData, nodeInfo(nodeId)); return; }

  const arrow = document.getElementById("fire-arrow");
  const text = document.getElementById("fire-text");
  const dist = document.getElementById("fire-dist");
  const next = document.getElementById("fire-next");
  document.getElementById("fire-top").textContent = route.at_fire
    ? "🔥 이 방에서 불이 났습니다 · 빨리 밖으로"
    : "🔥 불이 났습니다 · 빨리 밖으로 나가세요";

  const [first, second] = route.instructions;
  const turn = startTurn(route);
  if (turn) {
    // 큰 화살표 = 지금 당장 할 행동 (QR 앞에서 어느 쪽으로 돌아서 출발할지)
    arrow.textContent = turn.icon;
    text.textContent = turn.text ? `${turn.text} ${first.text}` : first.text;
  } else {
    arrow.textContent = ARROWS[first.action] || "↑";
    text.textContent = first.text;
  }
  dist.textContent = route.missing ? "" : `출구까지 ${Math.round(route.distance_m)}m`;
  next.textContent = route.missing ? NO_GUIDE_HELP : route.at_fire
    ? "나갈 때 문을 닫으면 연기가 복도로 늦게 퍼집니다"
    : (second ? `그다음: ${second.text}` : "");
}

// ---------- 안내 문장 (음성으로 읽을 전체 문장) ----------
function fireMessage(route) {
  const t = document.getElementById("fire-text").textContent;
  return route.at_fire
    ? `불이 났습니다. 빨리 밖으로 나가세요. 나갈 때 문을 닫아 주세요. ${t}`
    : `불이 났습니다. 빨리 밖으로 나가세요. ${t}`;
}

function rescueMessage() {
  return rescue === "smoke"
    ? "연기 속으로 무리하게 이동하지 마세요. 가까운 방에 들어가 문을 닫고, 119에 내 위치를 알리세요."
    : "출구로 가는 길이 막혔습니다. 가까운 방에 들어가 문을 닫고, 119에 내 위치를 알리세요.";
}

// 지금 상황에서 처음부터 읽어 줄 문장 (음성 켜기, 다시 듣기, 화면을 처음 눌렀을 때, 반복 안내)
function fullMessage() {
  if (!current) return "";
  const { route, state } = current;
  if (!state.emergency) return document.getElementById("next-text").textContent;
  if (rescue) return rescueMessage();
  if (route.path.length === 1) return SafeAssembly.message(buildingData, nodeInfo(nodeId));
  return fireMessage(route);
}

// 화재 중 20초마다 짧게 다시 읽기 (연기 때문에 화면을 못 볼 때). '여기 있어요' 소리를 낼 때는 쉰다
function startRepeat() {
  if (repeatTimer) return;
  repeatTimer = setInterval(() => {
    if (SafeAssembly.stage() === "done") return;      // 대피를 마쳤으면 그만 반복한다
    if (voiceOn && audioUnlocked && !beacon && current && current.state.emergency) announce(fullMessage(), false);
  }, 20000);
}

function stopRepeat() {
  clearInterval(repeatTimer);
  repeatTimer = null;
}

// ---------- 소리 잠금 해제: 화면 어디든 처음 누르는 순간 ----------
function unlockAudio() {
  if (audioUnlocked) return;
  audioUnlocked = true;
  justUnlocked = true;
  setTimeout(() => { justUnlocked = false; }, 800);
  try {
    if ("speechSynthesis" in window) {          // 아이폰은 누르는 순간 한 번 말을 시켜야 이후에도 말할 수 있다
      const u = new SpeechSynthesisUtterance(" ");
      u.volume = 0;
      speechSynthesis.speak(u);
    }
    if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    audioCtx.resume();
  } catch (err) {
    console.warn("소리 잠금 해제 실패:", err);
  }
  // 누르는 도중에 배너가 사라지면 버튼이 움직여서 첫 터치가 빗나간다 → 손을 뗀 다음에 숨긴다
  const hideBanner = () => setTimeout(() => document.getElementById("tap-voice").classList.add("hidden"), 100);
  ["pointerup", "pointercancel"].forEach((t) => document.addEventListener(t, hideBanner, { once: true }));
  if (voiceOn && current && current.state.emergency) setTimeout(() => announce(fullMessage(), false), 300);
}

// ---------- 구조 대기 (길이 막혔거나, 연기 때문에 이동할 수 없을 때) ----------
function setRescue(mode) {
  if (mode === rescue) return;
  rescue = mode;
  if (mode) {
    sendHelp();
    announce(rescueMessage(), true);
  } else {
    stopBeacon();
    cancelHelp();
  }
}

function renderRescue(route) {
  const smoke = rescue === "smoke";
  document.getElementById("fire-top").textContent = smoke
    ? "🌫 연기 속으로 무리하게 이동하지 마세요"
    : "⛔ 출구로 가는 길이 막혔습니다";
  document.getElementById("rescue-title").textContent = smoke
    ? "그 자리에서 구조를 요청하세요"
    : "출구로 갈 수 없습니다";
  const n = nodeInfo(nodeId);
  document.getElementById("rescue-loc").textContent = `${n && n.floor ? n.floor + " " : ""}${nameOf(nodeId)}`;
  // 연기 때문에 멈춘 경우에만, 길이 열려 있으면 다시 대피 안내로 돌아갈 수 있다
  document.getElementById("rescue-back").classList.toggle("hidden", !(smoke && route.reachable));
  updateBeaconButton();
}

// 관제실에 '여기 구조 요청' 신호 보내기 (인원 수가 아니라 위치별 요청)
async function sendHelp() {
  if (!rescue || !nodeId) return;
  const status = document.getElementById("rescue-status");
  if (helpSentFor !== nodeId) status.textContent = "관제실에 구조 요청을 보내는 중…";
  try {
    const res = await fetchWithin(`${API}/help`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ node_id: nodeId, reason: rescue, sound: !!beacon }),
    });
    if (!res.ok) throw new Error(res.status);
    helpSentFor = nodeId;
    status.textContent = "✅ 관제실에 구조 요청을 보냈습니다";
  } catch (err) {
    status.textContent = "⚠ 구조 요청을 보내지 못했습니다 — 119에 직접 위치를 알려 주세요 (연결되면 다시 보냅니다)";
  }
}

async function cancelHelp() {
  if (!helpSentFor) return;
  const id = helpSentFor;
  helpSentFor = null;
  try {
    await fetch(`${API}/help/cancel`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ node_id: id }),
    });
  } catch (err) { /* 오프라인이면 무시 */ }
}

// ---------- '여기 있어요' 소리: 삐-삐-삐 (짧은 신호 3번 = 조난 신호) + 화면 깜빡임 ----------
function startBeacon() {
  try {
    if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    audioCtx.resume();
  } catch (err) { /* 소리를 못 내도 깜빡임은 한다 */ }
  const beep3 = () => {
    if (audioCtx) {
      const t0 = audioCtx.currentTime;
      for (let i = 0; i < 3; i++) {
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = "square";
        osc.frequency.value = 2800;       // 높은 소리가 멀리서도 잘 들린다
        gain.gain.value = 0.6;
        osc.connect(gain);
        gain.connect(audioCtx.destination);
        osc.start(t0 + i * 0.3);
        osc.stop(t0 + i * 0.3 + 0.18);
      }
    }
    const fire = document.getElementById("fire");
    fire.classList.add("flash");
    setTimeout(() => fire.classList.remove("flash"), 220);
    if (navigator.vibrate) navigator.vibrate([180, 120, 180, 120, 180]);
  };
  beep3();
  beacon = setInterval(beep3, 2500);      // 3번 울리고 잠깐 쉬기 (배터리 절약)
}

function stopBeacon() {
  if (beacon) { clearInterval(beacon); beacon = null; }
  updateBeaconButton();
}

function toggleBeacon() {
  if (beacon) stopBeacon();
  else startBeacon();
  updateBeaconButton();
  sendHelp();                             // 관제실에 '소리 신호 중' 여부도 알려 준다
}

function updateBeaconButton() {
  const btn = document.getElementById("beacon");
  btn.textContent = beacon ? "🔇 소리 멈추기" : "📢 여기 있어요 소리 내기";
  btn.classList.toggle("on", !!beacon);
}

// ---------- 단계 진행: '다음 지점 도착' ----------
// 지점에 도착했다고 누르면 현재 위치를 그 지점으로 옮기고, 서버에서 그 자리 기준 경로를 다시 받는다.
// 실시간 연결도 그 지점으로 다시 맺기 때문에, 이동 중에 불이 번지면 '지금 위치'에서 다시 계산된다.
function nodeInfo(id) {
  return buildingData ? buildingData.nodes.find((n) => n.id === id) : null;
}

function nameOf(id) {
  return nodeNames[id] || id;
}

function isExit(id) {
  const n = nodeInfo(id);
  return n ? n.type === "exit" : false;
}

// 경로에서 다음으로 멈출 지점 (방 문 앞 같은 지나가는 점은 건너뛴다)
function nextStop(route) {
  if (!route || route.missing || !route.reachable || route.path.length < 2) return null;
  for (let i = 1; i < route.path.length; i++) {
    const n = nodeInfo(route.path[i]);
    if (!n || !PASS_THROUGH.has(n.type)) return { id: route.path[i], index: i };
  }
  return null;
}

// 그 지점에 도착했을 때 걷고 있던 방향 (다음 안내의 '왼쪽/오른쪽으로 돌아서' 기준)
function arrivalHeading(route, index) {
  const e = buildingData && buildingData.edges.find((x) => x.id === route.edges[index - 1]);
  if (!e || !e.polyline_flat) return headingDeg;
  const pts = [];
  for (let i = 0; i < e.polyline_flat.length; i += 2) pts.push([e.polyline_flat[i], e.polyline_flat[i + 1]]);
  if (route.path[index - 1] !== e.from) pts.reverse();
  const [a, b] = pts.slice(-2);
  return ((Math.atan2(b[0] - a[0], b[1] - a[1]) * 180) / Math.PI + 360) % 360;
}

// 안내 카드 아래 한 줄: 남은 거리 + 다음 지점 이름
function updateSummary(route) {
  if (!route.reachable) return;
  if (route.missing) { document.getElementById("summary").textContent = NO_GUIDE_HELP; return; }
  const stop = nextStop(route);
  document.getElementById("summary").textContent = stop
    ? `${route.goal ? "목적지" : "출구"}까지 ${Math.round(route.distance_m)}m · 다음 지점: ${nameOf(stop.id)}`
    : (isExit(nodeId) ? "건물 밖 안전한 곳으로 이동하세요" : "");
}

function updateStepButtons(route) {
  const stop = nextStop(route);
  const label = stop ? `✓ 다음 지점 도착: ${nameOf(stop.id)}` : "";
  ["arrive", "fire-arrive"].forEach((id) => {
    const btn = document.getElementById(id);
    btn.classList.toggle("hidden", !stop);
    btn.textContent = label;
  });
  ["back-step", "fire-back-step"].forEach((id) =>
    document.getElementById(id).classList.toggle("hidden", stepHistory.length === 0)
  );
}

function updateLocation() {
  document.getElementById("location").textContent = nameOf(nodeId);
}

function arriveNext() {
  if (!current) return;
  const stop = nextStop(current.route);
  if (!stop) return;
  stepHistory.push({ id: nodeId, heading: headingDeg });
  moveTo(stop.id, arrivalHeading(current.route, stop.index));
}

function goBack() {
  if (document.getElementById("fire").classList.contains("safe") && SafeAssembly.back()) {   // 집결지·완료 화면에서는 한 화면씩 뒤로
    renderFire(current.route, current.state);
    return;
  }
  const prev = stepHistory.pop();
  if (prev) moveTo(prev.id, prev.heading);
}

// 이 지점의 안내는 폰이 바로 계산해서 보여 준다 (서버를 기다리지 않는다 → 인터넷이 끊겨도 이어진다).
// 연결돼 있으면 곧이어 connect() 가 서버의 최신 경로를 받아 다시 그린다.
async function moveTo(newId, heading) {
  nodeId = newId;
  headingDeg = heading;
  SafeAssembly.reset();
  lastPathKey = "";                     // 내가 움직여서 바뀐 경로이므로 '경로가 바뀌었습니다' 알림은 생략
  updateLocation();
  showPanorama(nodeId);

  let st = current ? current.state : { emergency: false, blocked_edges: [], fires: [] };
  const to = destination && !st.emergency ? destination : null;
  let route = SafeOffline.route(buildingData, nodeId, st, to);
  if (!route) {                         // 건물 데이터를 아직 못 받았을 때만 서버에 물어본다
    try {
      const res = await fetchWithin(`${API}/route/${newId}${to ? `?to=${encodeURIComponent(to)}` : ""}`);
      if (!res.ok) throw new Error(res.status);
      route = await res.json();
    } catch (err) {
      const last = load(`last:${newId}`);   // 이 지점에서 예전에 받은 경로. 지금 화재 중이면 화재 전 안내는 쓰지 않는다
      if (last && (last.state.emergency || !st.emergency)) { route = last.route; st = last.state; }
    }
    if (nodeId !== newId) return;       // 기다리는 동안 다른 지점으로 옮겼다
  }

  if (!route) route = missingRoute(nodeId);
  render(route, st);
  const shortFire = st.emergency && !rescue && !route.missing && route.path.length > 1;   // 화재 중 이동할 때는 짧게 방향만
  announce(route.missing ? `${route.instructions[0].text}. ${NO_GUIDE_HELP}`
    : shortFire ? document.getElementById("fire-text").textContent : fullMessage(), true);
  connect();                            // 이 지점 기준으로 실시간 안내를 다시 받는다
}

// 이 지점의 경로를 어디에서도 얻지 못했을 때 쓰는 안내 (지난 지점의 화살표가 그대로 남지 않게)
const NO_GUIDE_HELP = "초록색 비상구 표시등과 벽의 피난안내도를 따라 이동하세요";
function missingRoute(id) {
  return {
    missing: true, reachable: true, start: id, exit: null, goal: null, path: [id, ""], edges: [], distance_m: 0, start_bearing_deg: null,
    instructions: [{ action: "unknown", distance_m: 0, text: "연결이 끊겨 이 지점 안내가 없습니다" }],
  };
}

// QR 앞에 선 사람(바라보는 방향 = headingDeg)이 출발하려면 어느 쪽으로 돌아야 하는지
// text = 화재 화면용 한 줄 ("오른쪽으로 돌아서 직진 …"), order = 길찾기 화면용 첫 단계 ("먼저 오른쪽으로 도세요")
function startTurn(route) {
  if (route.start_bearing_deg == null) return null;          // 이미 출구
  const a = ((route.start_bearing_deg - headingDeg + 540) % 360) - 180;  // -180 ~ 180
  if (Math.abs(a) <= 30) return { icon: "↑", text: "", order: "" };
  if (Math.abs(a) >= 150) return { icon: "↓", text: "뒤로 돌아서", order: "뒤로 도세요" };
  return a < 0
    ? { icon: "←", text: "왼쪽으로 돌아서", order: "왼쪽으로 도세요" }
    : { icon: "→", text: "오른쪽으로 돌아서", order: "오른쪽으로 도세요" };
}

// ---------- 음성 켜기/끄기 (평상시 버튼과 화재 화면 버튼이 함께 바뀜) ----------
function setVoice(on) {
  voiceOn = on;
  updateVoiceLabels();
  if (on) {
    announce(fullMessage(), false);   // 화재 중이면 "불이 났습니다. 빨리 밖으로 나가세요."부터
  } else if ("speechSynthesis" in window) {
    speechSynthesis.cancel();   // 읽고 있던 문장도 바로 멈춤
  }
  if (current) document.getElementById("tap-voice").classList.toggle("hidden", !on || audioUnlocked || !current.state.emergency);
}

function updateVoiceLabels() {
  document.getElementById("voice").textContent =
    voiceOn ? "🔊 음성 안내 켜짐 (누르면 끄기)" : "🔇 음성 안내 꺼짐 (누르면 켜기)";
  document.getElementById("fire-voice").textContent = voiceOn ? "🔊 음성 켜짐" : "🔇 음성 켜기";
}

// 음성 버튼: 방금 그 터치로 소리가 풀렸으면 끄지 않고 그대로 켜 둔다
function onVoiceButton() {
  if (justUnlocked && voiceOn) {
    if (!(current && current.state.emergency)) announce(fullMessage(), false);   // 화재 중이면 unlockAudio 가 이미 읽는다
    return;
  }
  setVoice(!voiceOn);
}

// ---------- 화재 중 화면 꺼짐 방지 (https 에서만 동작) ----------
async function keepScreenOn() {
  if (wakeLock || wakeLockPending || !("wakeLock" in navigator)) return;
  wakeLockPending = true;
  try {
    wakeLock = await navigator.wakeLock.request("screen");
    wakeLock.addEventListener("release", () => { wakeLock = null; });
  } catch (err) {
    console.warn("화면 켜짐 유지 실패:", err);
  } finally {
    wakeLockPending = false;
  }
}

function releaseScreen() {
  if (wakeLock) { wakeLock.release(); wakeLock = null; }
}

// ---------- QR 스캔 (지금은 버튼으로 대신) ----------
async function scan(token) {
  let data = null;
  let fromCache = false;
  const saved = load(`scan:${token}`);       // 이 QR 을 예전에 찍었을 때 저장해 둔 정보
  try {
    const res = await fetchWithin(`${API}/scan`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    }, saved ? 5000 : 20000);                // 저장본이 있으면 오래 기다리지 않는다
    if (res.status === 404) {
      alert("등록되지 않은 QR 코드입니다");
      return;
    }
    if (!res.ok) throw new Error(`서버 오류 ${res.status}`);
    data = await res.json();
    lastUpdateAt = Date.now();
    save(`scan:${token}`, { ...data, at: lastUpdateAt });   // 다음에 오프라인이어도 쓸 수 있게 저장
    save("state", { state: data.state, at: lastUpdateAt });
  } catch (err) {
    // 서버에 연결할 수 없음 → 이 QR 을 예전에 찍었을 때 저장해 둔 정보로 안내
    console.warn("서버 연결 실패, 저장된 정보 사용:", err);
    data = saved;
    if (!data) { showNoData(); return; }
    fromCache = true;
    const last = load(`last:${data.node.id}`);             // 더 최근에 받은 경로가 있으면 그것을 쓴다
    if (last && last.at > data.at) { data.route = last.route; data.state = last.state; data.at = last.at; }
    const recent = load("state");                          // 다른 지점에서 받은 것까지 통틀어 가장 최근 상황으로 다시 계산
    if (!buildingData) buildingData = load("building");
    if (recent && recent.at >= data.at) {
      const route = SafeOffline.route(buildingData, data.node.id, recent.state);
      if (route) { data.route = route; data.state = recent.state; data.at = recent.at; }
    }
    lastUpdateAt = data.at;
  }

  nodeId = data.node.id;
  lastPathKey = "";
  wasEmergency = false;
  SafeAssembly.reset();
  stepHistory = [];                          // QR 을 새로 찍으면 그 자리부터 다시 시작
  if (rescue) setRescue(null);               // 다른 곳에서 QR 을 다시 찍었으면 예전 구조 요청은 취소
  nodeNames[data.node.id] = data.node.name;

  document.getElementById("picker").classList.add("hidden");
  document.getElementById("guide").classList.remove("hidden");
  updateLocation();

  headingDeg = data.viewer_heading_deg || 0;
  showPanorama(nodeId);
  destination = "";
  render(data.route, data.state);
  if (fromCache) setOnline(false);
  loadBuilding();
  connect();
}

// 처음 찍는 QR 인데 서버에도 연결되지 않을 때
function showNoData() {
  document.getElementById("picker").innerHTML =
    "<p class=\"big\">⚠ 서버에 연결할 수 없습니다</p>" +
    "<p>이 위치의 안내 정보를 불러오지 못했습니다.<br>" +
    "<b>벽에 붙은 피난안내도와 초록색 비상구 표시등</b>을 따라 대피하세요.</p>" +
    "<p class=\"hint\">인터넷이 연결되면 QR 을 다시 스캔하세요 · 비상시 119</p>";
}

// ---------- 건물 데이터 + 길찾기 목적지 ----------
// 건물 전체 데이터를 받아서 미니맵을 그리고, 목적지 목록(지금 위치를 뺀 모든 위치)을 채운다.
// 서버에 연결이 안 되면 예전에 저장해 둔 건물 데이터로 미니맵만이라도 보여 준다.
async function loadBuilding() {
  const select = document.getElementById("dest");
  let b = null;
  try {
    const res = await fetch(`${API}/building`);
    if (!res.ok) throw new Error(res.status);
    b = await res.json();
    save("building", b);
  } catch (err) {
    console.warn("건물 데이터를 못 받았습니다, 저장본 사용:", err);
    b = load("building");
  }
  if (!b) return;
  buildingData = b;
  if (current && current.route.missing) {                // 건물 데이터가 없어서 못 보여 준 안내를 이제 계산한다
    const route = SafeOffline.route(b, nodeId, current.state);
    if (route) render(route, current.state);
  }
  if (current) {                                         // 지도와 사진은 데이터가 도착하면 바로 그린다
    drawMaps(current.route, current.state);
    drawPhoto(current.route, current.state);
    renderFire(current.route, current.state);            // 출구 도착 화면이면 집결지 이름이 이제 도착했다
  }
  try {
    nodeNames = Object.fromEntries(b.nodes.map((n) => [n.id, n.name]));
    select.innerHTML = '<option value="">🚪 가장 가까운 출구</option>';
    b.nodes
      .filter((n) => n.id !== nodeId && !PASS_THROUGH.has(n.type))
      .forEach((n) => {
        const opt = document.createElement("option");
        opt.value = n.id;
        opt.textContent = `${n.type === "exit" ? "🚪" : n.type === "room" ? "🏠" : "📍"} ${n.name}`;
        select.appendChild(opt);
      });
    if (current) { updateStepButtons(current.route); updateSummary(current.route); }   // 이름이 도착했으니 글자도 다시
    updateLocation();
  } catch (err) {
    console.warn("목적지 목록을 못 받았습니다:", err);   // 오프라인이면 출구 안내만
  }
}

// 지금 목적지 기준으로 경로를 서버에서 다시 받아 그린다 (화재 중에는 출구 안내 유지)
async function refreshRoute(state) {
  const st = state || (current ? current.state : { emergency: false, blocked_edges: [], fires: [] });
  if (st.emergency || !nodeId) return;
  const url = destination
    ? `${API}/route/${nodeId}?to=${encodeURIComponent(destination)}`
    : `${API}/route/${nodeId}`;
  try {
    const res = await fetchWithin(url);
    if (!res.ok) throw new Error(res.status);
    const route = await res.json();
    if (route.start === nodeId) render(route, st);   // 받는 동안 다른 지점으로 옮겼으면 버린다
  } catch (err) {
    console.warn("경로를 못 받았습니다, 폰에서 계산:", err);
    if (current && current.state.emergency) return;  // 기다리는 동안 불이 났으면 화재 안내를 그대로 둔다
    const route = SafeOffline.route(buildingData, nodeId, st, destination || null);
    if (route) render(route, st);
  }
}

function updateModeLabel(route, state) {
  const mode = document.getElementById("mode");
  const select = document.getElementById("dest");
  select.disabled = !!state.emergency;          // 화재 중에는 목적지를 못 바꾼다
  if (state.emergency && route.at_fire) {
    mode.textContent = "🔥 이 방에서 불이 났습니다 — 빨리 밖으로 나가세요 (나갈 때 문 닫기)";
  } else if (state.emergency) {
    mode.textContent = destination
      ? "🔥 불이 났습니다 — 목적지 안내를 멈추고 가장 가까운 출구로 안내합니다"
      : "🔥 불이 났습니다 — 빨리 밖으로 나가세요";
  } else if (route.goal) {
    mode.textContent = `🧭 길찾기 모드 · ${route.goal} ${nodeNames[route.goal] || ""}`;
  } else {
    mode.textContent = "🚪 가장 가까운 출구 안내";
  }
}

// ---------- 자이로 (폰을 돌리면 파노라마도 같이 돈다, https + 휴대폰에서만) ----------
function updateGyroButton() {
  const btn = document.getElementById("gyro");
  if (!viewer || !viewer.isOrientationSupported()) { btn.classList.add("hidden"); return; }
  btn.classList.remove("hidden");
  const on = viewer.isOrientationActive();
  btn.classList.toggle("on", on);
  btn.textContent = on ? "🧭 폰 방향 따라가기 켜짐 (누르면 끄기)" : "🧭 폰 방향 따라가기 꺼짐 (누르면 켜기)";
}

// ---------- 폰에 저장 (localStorage) ----------
function save(key, value) {
  try { localStorage.setItem(`safeexit:${key}`, JSON.stringify(value)); } catch (e) { /* 저장 공간 없음 등은 무시 */ }
}

function load(key) {
  try { return JSON.parse(localStorage.getItem(`safeexit:${key}`)); } catch (e) { return null; }
}

// ---------- 기다리는 시간을 정해 둔 요청 ----------
// 와이파이는 잡혔는데 인터넷이 안 되면 응답도 오류도 없이 멈춘다 → 시간이 지나면 끊긴 것으로 본다
async function fetchWithin(url, options = {}, ms = 5000) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), ms);
  try {
    return await fetch(url, { ...options, signal: ctrl.signal });
  } finally {
    clearTimeout(timer);
  }
}

// ---------- 360° 파노라마 ----------
// 사진은 안내보다 늦게 떠도 된다 → 기다리지 않고, 다 받으면 그때 화면에 넣는다
function showPanorama(id) {
  pano = null;                          // 지난 지점의 사진 정보로 화살표를 그리지 않게
  loadPanorama(id)
    .catch((err) => {
      console.warn("파노라마를 못 받았습니다:", err);   // 사진이 없어도 안내는 계속
      if (id === nodeId) document.querySelector(".pano-card").classList.add("hidden");
    })
    .then(() => { if (id === nodeId && current) drawPhoto(current.route, current.state); });   // 360° 사진이 있으면 사진 카드는 숨긴다
}

async function loadPanorama(id) {
  const card = document.querySelector(".pano-card");
  if (viewer) { viewer.destroy(); viewer = null; }
  hotspotIds = [];
  latest = null;

  const res = await fetch(`${API}/panorama/${id}`);
  if (id !== nodeId) return;   // 받는 동안 다른 지점으로 옮겼다
  if (!res.ok) {               // 출구처럼 사진이 없는 위치
    pano = null;
    card.classList.add("hidden");
    return;
  }
  const info = await res.json();
  if (id !== nodeId) return;
  pano = info;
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
    setTimeout(updateGyroButton, 500);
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
  clearTimeout(retryTimer);
  if (socket) {
    socket.onclose = null;   // 예전 연결이 닫힐 때 재연결하지 않도록
    socket.close();
  }
  const ws = new WebSocket(`${WS_BASE}/ws/${nodeId}`);
  socket = ws;
  const badge = document.getElementById("conn");
  const openTimer = setTimeout(() => ws.close(), 5000);   // 5초 안에 연결되지 않으면 끊긴 것으로 본다

  ws.onopen = () => {
    clearTimeout(openTimer);
    retry = 0;
    badge.textContent = "실시간 연결됨";
    badge.className = "conn on";
    setOnline(true);
    if (rescue && helpSentFor !== nodeId) sendHelp();     // 끊겨서 못 보낸 구조 요청을 다시 보낸다
  };
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.type !== "route_update") return;
    lastUpdateAt = Date.now();
    save(`last:${nodeId}`, { route: msg.route, state: msg.state, at: lastUpdateAt });   // 오프라인 대비는 항상 '출구' 경로
    save("state", { state: msg.state, at: lastUpdateAt });    // 어느 지점에서든 이 상황으로 경로를 계산할 수 있다
    setOnline(true);
    if (destination && !msg.state.emergency) {
      refreshRoute(msg.state);          // 길찾기 중이면 목적지까지 경로를 다시 받아 온다
    } else {
      render(msg.route, msg.state);     // 평상시 출구 안내, 또는 화재 → 무조건 출구 안내
    }
  };
  ws.onclose = () => {
    clearTimeout(openTimer);
    // 끊기면 1초, 2초, 4초, 8초, 15초(최대) 간격으로 다시 연결
    const delay = Math.min(1000 * 2 ** retry, 15000);
    retry++;
    badge.textContent = `재연결 중… (${Math.round(delay / 1000)}초 후)`;
    badge.className = "conn off";
    setOnline(false);
    retryTimer = setTimeout(connect, delay);
  };
}

// ---------- 연결 끊김 배너 ----------
function setOnline(on) {
  const banner = document.getElementById("offline");
  if (on) { banner.classList.add("hidden"); return; }
  const t = lastUpdateAt
    ? new Date(lastUpdateAt).toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" })
    : "-";
  document.getElementById("offline-time").textContent = t;
  banner.classList.remove("hidden");
}

// 휴대폰 인터넷이 끊기거나 다시 연결될 때
window.addEventListener("offline", () => setOnline(false));
window.addEventListener("online", () => { if (nodeId) { retry = 0; connect(); } });

// ---------- 시작 ----------
// 오프라인 대비: 화면·사진·건물 데이터를 폰에 저장해 두는 서비스 워커 (https 에서만 동작)
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").catch((err) => console.warn("서비스 워커 등록 실패:", err));
}

document.querySelectorAll("[data-token]").forEach((btn) =>
  btn.addEventListener("click", () => scan(btn.dataset.token))
);

document.getElementById("voice").addEventListener("click", onVoiceButton);
document.addEventListener("pointerdown", unlockAudio, { capture: true });   // 화면 어디든 처음 누르면 소리 잠금 해제
updateVoiceLabels();

// 미니맵을 누르면 크게 / 다시 누르면 작게
document.getElementById("map").addEventListener("click", (e) => {
  const big = e.currentTarget.classList.toggle("map-big");
  document.getElementById("map-hint").textContent = big
    ? "파란 선을 따라 이동 · 지도를 누르면 작게"
    : "파란 선을 따라 이동 · 지도를 누르면 크게";
});

// 목적지를 고르면 그 목적지까지 경로로 바꾼다
document.getElementById("dest").addEventListener("change", (e) => {
  destination = e.target.value;
  lastPathKey = "";                 // 직접 바꾼 것이므로 '경로가 바뀌었습니다' 알림은 생략
  refreshRoute().then(() => { if (current) lookAtNext(current.route); });   // 사진도 새 방향으로 돌려 준다
});

document.getElementById("gyro").addEventListener("click", () => {
  if (!viewer) return;
  if (viewer.isOrientationActive()) viewer.stopOrientation();
  else viewer.startOrientation();
  setTimeout(updateGyroButton, 300);
});

// ---------- 단계 진행 버튼 (평상시 + 화재 화면) ----------
document.getElementById("arrive").addEventListener("click", arriveNext);
document.getElementById("fire-arrive").addEventListener("click", arriveNext);
document.getElementById("back-step").addEventListener("click", goBack);
document.getElementById("fire-back-step").addEventListener("click", goBack);

// ---------- 출구에 도착한 다음 (집결지 → 대피 완료) ----------
document.getElementById("safe-next").addEventListener("click", () => {
  SafeAssembly.next();
  renderFire(current.route, current.state);
  announce(fullMessage(), true);
});
document.getElementById("safe-gps").addEventListener("click", () =>
  SafeAssembly.startGps(buildingData, () => { if (current) renderFire(current.route, current.state); })
);

// ---------- 화재 모드 버튼 ----------
document.getElementById("fire-voice").addEventListener("click", onVoiceButton);
document.getElementById("fire-repeat").addEventListener("click", () => {
  if (justUnlocked) return;         // 방금 그 터치로 이미 처음부터 읽기 시작했다
  announce(fullMessage(), false);
});

// 연기 때문에 앞이 안 보이면: 무리하게 이동하지 않고 구조 대기 (소방청 대피 요령)
document.getElementById("smoke-btn").addEventListener("click", () => {
  setRescue("smoke");
  if (current) renderFire(current.route, current.state);
});
document.getElementById("rescue-back").addEventListener("click", () => {
  setRescue(null);
  if (current) renderFire(current.route, current.state);
  announce(fullMessage(), false);
});
document.getElementById("beacon").addEventListener("click", toggleBeacon);

// 화면이 다시 보일 때 화재 중이면 화면 켜짐 유지를 다시 요청 (탭을 바꾸면 자동 해제되기 때문)
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && current && current.state.emergency) keepScreenOn();
});

// QR 주소로 들어온 경우: /app/?t=k7Qp2a
const tokenFromUrl = new URLSearchParams(location.search).get("t");
if (tokenFromUrl) scan(tokenFromUrl);

// ---------- 데모 모드 ----------
// 119 버튼 동작 (주소 끝에 붙이는 값으로 고른다)
//   (아무것도 없음)      → 데모: 전화 앱을 열지 않고 안내 문구만 보여 줌 (기본값, QR 로 들어온 경우)
//   &tel=01012345678    → 데모: 그 번호로 전화 앱을 연다 (시연 영상용, 번호는 코드·QR 에 남지 않음)
//   &live=1             → 실제 운영: 진짜 119 전화 화면을 연다
const params = new URLSearchParams(location.search);
const demoTel = (params.get("tel") || "").replace(/[^0-9+]/g, "");   // 숫자와 + 만 남긴다
const LIVE = params.has("live") && !demoTel;
const call = document.getElementById("call-119");

if (demoTel.length >= 3) {
  call.href = `tel:${demoTel}`;
  call.textContent = "📞 119 전화 (데모 번호)";
  document.querySelector("h1").insertAdjacentHTML("beforeend", '<span class="demo-badge">데모</span>');
} else if (!LIVE) {
  call.textContent = "📞 119 전화 (데모)";
  call.addEventListener("click", (e) => {
    e.preventDefault();                       // 전화 앱을 열지 않는다
    const toast = document.getElementById("demo-toast");
    toast.classList.remove("hidden");
    setTimeout(() => toast.classList.add("hidden"), 3000);
  });
  document.querySelector("h1").insertAdjacentHTML("beforeend", '<span class="demo-badge">데모</span>');
}
