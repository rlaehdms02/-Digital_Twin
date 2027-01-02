// SafeExit 출구에 도착한 다음 화면: ① 출구 → ② 집결지 → ③ 대피 완료 (화재 중에만 나온다)
//  - 집결지는 data/buildings/<건물>/assembly.json 에서 온다 (이름, 안내, 위도·경도, 임시인지)
//  - 위도·경도가 있으면 폰 GPS 로 남은 거리를 보여 준다. GPS 는 실내에서 오차가 커서 건물 밖(②)에서만 쓴다
//  - 내 위치와 '대피 완료'는 서버로 보내지 않는다 (이 폰 안에서만 쓴다)

const SafeAssembly = (() => {
  const NEAR_M = 20;          // 이 거리 안이면 '집결지 근처'
  const BAD_ACCURACY_M = 50;  // GPS 오차가 이보다 크면 거리를 믿지 말라고 알려 준다
  const TREND_M = 5;          // 이만큼 달라져야 '가까워짐 / 멀어짐' 이라고 말한다
  const DEFAULT = { name: "건물에서 떨어진 넓은 곳", guide: "", lat: null, lng: null, temporary: true };

  let stage = "exit";         // exit(출구 도착) → out(집결지로 이동) → done(대피 완료)
  let watchId = null;         // GPS 추적 번호
  let gpsText = "";           // GPS 안내 한 줄
  let base = null;            // 가까워지는지 비교할 기준 거리
  let trend = "";

  const placeOf = (building) => (building && building.assembly) || DEFAULT;
  const hasPoint = (place) => typeof place.lat === "number" && typeof place.lng === "number";

  // ---------- 거리와 방향 ----------
  function distanceM(lat1, lng1, lat2, lng2) {
    const rad = Math.PI / 180;
    const a = Math.sin(((lat2 - lat1) * rad) / 2) ** 2 +
      Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(((lng2 - lng1) * rad) / 2) ** 2;
    return 2 * 6371000 * Math.asin(Math.sqrt(a));
  }

  function compass(lat1, lng1, lat2, lng2) {
    const rad = Math.PI / 180;
    const deg = (Math.atan2((lng2 - lng1) * Math.cos(lat1 * rad), lat2 - lat1) / rad + 360) % 360;
    return ["북쪽", "북동쪽", "동쪽", "남동쪽", "남쪽", "남서쪽", "서쪽", "북서쪽"][Math.round(deg / 45) % 8];
  }

  function describe(coords, place) {
    const d = distanceM(coords.latitude, coords.longitude, place.lat, place.lng);
    if (coords.accuracy > BAD_ACCURACY_M) {
      return `위치 오차가 커서(약 ${Math.round(coords.accuracy)}m) 거리를 알기 어렵습니다. 하늘이 보이는 곳에서 잠시 기다려 주세요`;
    }
    if (d <= NEAR_M) return "📍 집결지 근처입니다";
    if (base === null) base = d;
    else if (Math.abs(d - base) >= TREND_M) { trend = d < base ? " · 가까워지고 있어요" : " · 멀어지고 있어요"; base = d; }
    return `📍 집결지까지 직선거리 약 ${Math.round(d)}m (${compass(coords.latitude, coords.longitude, place.lat, place.lng)})${trend}`;
  }

  // ---------- GPS (버튼을 눌렀을 때만 켠다) ----------
  function startGps(building, onChange) {
    const place = placeOf(building);
    if (watchId !== null || !hasPoint(place)) return;
    if (!("geolocation" in navigator)) { gpsText = "이 폰에서는 위치를 쓸 수 없습니다"; onChange(); return; }
    gpsText = "위치를 찾는 중…";
    watchId = navigator.geolocation.watchPosition(
      (pos) => { gpsText = describe(pos.coords, place); onChange(); },
      (err) => {
        if (err.code === 1) {                // 권한을 거절했거나 https 주소가 아님
          stopGps();
          gpsText = "위치 권한이 없어 거리를 보여 줄 수 없습니다. 위의 집결지 설명을 보고 이동하세요";
        } else {
          gpsText = "위치를 찾지 못했습니다. 위의 집결지 설명을 보고 이동하세요";
        }
        onChange();
      },
      { enableHighAccuracy: true, maximumAge: 3000, timeout: 20000 }
    );
    onChange();
  }

  function stopGps() {
    if (watchId !== null) navigator.geolocation.clearWatch(watchId);
    watchId = null; gpsText = ""; base = null; trend = "";
  }

  // ---------- 단계 이동 ----------
  function next() {
    stage = stage === "exit" ? "out" : "done";
    if (stage === "done") stopGps();
  }

  // 한 단계 뒤로. 이미 첫 단계면 false (→ 이전 지점으로 돌아간다)
  function back() {
    if (stage === "exit") return false;
    stopGps();
    stage = stage === "done" ? "out" : "exit";
    return true;
  }

  function reset() { stage = "exit"; stopGps(); }

  // ---------- 문장 ----------
  // 2층 이상의 출구면 아직 건물 안이다 → 계단으로 내려가라고 알려 준다
  const upstairs = (exitNode) => parseInt((exitNode && exitNode.floor) || "", 10) > 1;

  function message(building, exitNode) {
    const place = placeOf(building);
    if (stage === "done") return "대피를 마쳤습니다. 건물 안으로 다시 들어가지 마세요.";
    if (stage === "out") return `집결지로 이동하세요. ${place.temporary ? "임시 집결지는 " : "집결지는 "}${place.name}입니다.`;
    return upstairs(exitNode)
      ? "출구에 도착했습니다. 멈추지 말고 계단으로 내려가 건물 밖으로 나가세요. 엘리베이터는 타지 마세요."
      : "출구에 도착했습니다. 멈추지 말고 건물 밖으로 나가세요.";
  }

  // ---------- 화면 그리기 ----------
  function draw(building, exitNode) {
    const el = (id) => document.getElementById(id);
    const place = placeOf(building);
    const show = (id, on) => el(id).classList.toggle("hidden", !on);

    el("fire-top").textContent = { exit: "✅ 출구 도착", out: "🚶 집결지로 이동", done: "✅ 대피 완료" }[stage];
    ["exit", "out", "done"].forEach((s, i, all) => el(`safe-dot-${s}`).classList.toggle("on", i <= all.indexOf(stage)));
    el("safe-title").textContent = {
      exit: "출구에 도착했습니다", out: "집결지로 이동하세요", done: "대피를 마쳤습니다",
    }[stage];

    show("safe-place", stage === "out");
    el("safe-place-name").textContent = place.name;
    el("safe-place-guide").textContent = place.guide || "";
    show("safe-temp", stage === "out" && place.temporary);

    const todo = {
      exit: upstairs(exitNode)
        ? ["멈추지 말고 계단으로 내려가세요", "엘리베이터는 타지 마세요", "건물 밖으로 나가면 아래 버튼을 누르세요"]
        : ["멈추지 말고 건물 밖으로 나가세요", "건물 밖으로 나가면 아래 버튼을 누르세요"],
      out: ["건물에서 멀리 떨어져서 걸으세요", "소방차가 다니는 길은 비워 두세요"],
      done: ["건물 안으로 다시 들어가지 마세요", "담당자에게 밖으로 나왔다고 직접 말하세요", "안에 남은 사람이 있으면 119에 위치를 알리세요"],
    }[stage];
    el("safe-steps").innerHTML = todo.map((t) => `<li>${t}</li>`).join("");

    show("safe-gps", stage === "out" && hasPoint(place) && watchId === null);
    el("safe-gps-text").textContent = stage === "out" ? gpsText : "";
    show("safe-note", stage === "done");

    show("safe-next", stage !== "done");
    el("safe-next").textContent = stage === "exit" ? "✓ 건물 밖으로 나왔어요" : "✓ 집결지에 도착했어요";
    el("fire-back-step").textContent = stage === "exit" ? "↩ 이전 지점으로" : "↩ 이전 화면";
    show("smoke-btn", stage === "exit");     // 계단에 연기가 찼을 수 있으니 출구에서는 남겨 둔다
  }

  return { draw, message, next, back, reset, startGps, distanceM, compass, stage: () => stage };
})();

if (typeof module !== "undefined") module.exports = SafeAssembly;   // 테스트(node)용
