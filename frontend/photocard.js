// SafeExit 사진 카드: 지금 서 있는 곳에서 '가야 할 길'이 어떻게 보이는지 보여 준다 (평상시 길찾기용).
//  - 현장 사진이 있으면 그 사진 (data/buildings/<건물>/photos/P2-P5.jpg = P2 에서 P5 쪽을 보고 찍은 사진)
//  - 없으면 방 배치(rooms)로 그 자리에서 보이는 복도를 그려서 '임시 그림'으로 보여 준다
//
// 좌표: 도면 위쪽 = +y = 북, 방위각 0 = 북, 시계 방향 (미니맵과 같음)

const SafePhoto = (() => {
  const W = 400, H = 250;           // 그림 크기 (SVG 좌표)
  const FOV = 96;                   // 좌우로 보이는 각도: 폰 초광각(0.5배)과 비슷하게
  const EYE = 1.5, CEIL = 2.6, DOOR = 2.1;   // 눈높이, 천장, 문 높이 (m)
  const FAR = 30, STEP = 0.05;      // 시선을 따라가는 최대 거리와 간격 (m)
  const COLS = 200;
  const F = W / 2 / Math.tan((FOV / 2) * Math.PI / 180);
  const HORIZON = H * 0.46;

  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const inRect = (r, x, y) => x >= r.rect_m[0] && x <= r.rect_m[2] && y >= r.rect_m[1] && y <= r.rect_m[3];

  // 이 통로로 가는 길을 찍은 사진 (방은 문이 하나라 edge_id 가 없다)
  function find(building, route) {
    if (!building || !building.photos || !route.edges || !route.edges.length) return null;
    return building.photos.find((p) => p.node_id === route.path[0] && (!p.edge_id || p.edge_id === route.edges[0])) || null;
  }

  // 경로를 도면 위의 점 목록으로
  function routePoints(building, route) {
    const edges = Object.fromEntries(building.edges.map((e) => [e.id, e]));
    let line = [];
    route.edges.forEach((id, i) => {
      const flat = (edges[id] && edges[id].polyline_flat) || [];
      const pts = [];
      for (let k = 0; k < flat.length; k += 2) pts.push([flat[k], flat[k + 1]]);
      if (edges[id] && route.path[i] !== edges[id].from) pts.reverse();
      line = line.length ? line.concat(pts.slice(1)) : pts;
    });
    return line;
  }

  // ---------- 시선이 벽에 닿는 곳 찾기 ----------
  // 복도에 서 있으면 복도 전체, 방 안이면 그 방만 보인다. 복도와 출입구 사이는 출입문으로만 통한다.
  function makeSpace(rooms, me) {
    const corridors = rooms.filter((r) => r.type === "corridor");
    const entrances = rooms.filter((r) => r.type === "entrance");
    const solid = rooms.filter((r) => r.type !== "corridor");
    const inCorridor = corridors.some((r) => inRect(r, me[0], me[1]));
    const home = inCorridor ? null : solid.find((r) => inRect(r, me[0], me[1]));
    if (!inCorridor && !home) return null;

    const zone = (x, y) => {
      if (home) return inRect(home, x, y) ? home : null;
      if (corridors.some((r) => inRect(r, x, y))) return "corridor";
      return entrances.find((r) => inRect(r, x, y)) || null;
    };
    const doorAt = (room, x, y) => {
      if (!room) return null;
      const [x0, y0, x1, y1] = room.rect_m;
      return (room.doors || []).find((d) => {
        const line = { N: y1, S: y0, E: x1, W: x0 }[d.side];
        const ns = d.side === "N" || d.side === "S";
        return Math.abs((ns ? y : x) - line) < 0.12 && Math.abs((ns ? x : y) - d.center_m) <= d.width_m / 2;
      }) || null;
    };

    function look(ang) {
      const dx = Math.sin(ang), dy = Math.cos(ang);
      let here = zone(me[0], me[1]), t = 0;
      const gates = [];                            // 지나온 출입문 (문틀을 그리려고)
      while (t < FAR) {
        const next = t + STEP;
        const z = zone(me[0] + dx * next, me[1] + dy * next);
        if (z === here) { t = next; continue; }
        let a = t, b = next;                       // 경계를 더 정확히 좁힌다
        for (let i = 0; i < 8; i++) {
          const m = (a + b) / 2;
          if (zone(me[0] + dx * m, me[1] + dy * m) === here) a = m; else b = m;
        }
        const x = me[0] + dx * b, y = me[1] + dy * b;
        const room = home || [z, here].find((r) => r && r !== "corridor") || solid.find((r) => inRect(r, x, y)) || null;
        const door = doorAt(room, x, y);
        if (z && door) { gates.push({ dist: b, room, door }); here = z; t = next; continue; }
        // 벽의 방향: 좌우(x)로만 움직였을 때도 벗어나면 세로벽, 아니면 가로벽
        const vertical = zone(me[0] + dx * b, me[1] + dy * a) !== here;
        return { dist: b, room, door, vertical, at: vertical ? x : y, gates };
      }
      return { dist: FAR, room: null, door: null, vertical: false, at: 0, gates };
    }
    return { look, zone };
  }

  // ---------- 임시 그림 ----------
  function sketch(building, route) {
    const nodes = Object.fromEntries(building.nodes.map((n) => [n.id, n]));
    const start = nodes[route.path[0]];
    if (!start || route.start_bearing_deg == null) return null;
    const rooms = (building.rooms || []).filter((r) => (r.level || 0) === (start.level || 0));
    const me = start.pos_m;
    const space = makeSpace(rooms, me);
    if (!space) return null;                       // 방 배치가 없는 건물은 그릴 수 없다

    const head = (route.start_bearing_deg * Math.PI) / 180;
    const sx = (c) => (c / COLS) * W;
    const sy = (h, depth) => HORIZON + ((EYE - h) * F) / depth;
    const P = (x, y) => `${x.toFixed(1)},${y.toFixed(1)}`;

    const hits = [];
    for (let c = 0; c <= COLS; c++) {
      const off = Math.atan((sx(c) - W / 2) / F);
      const hit = space.look(head + off);
      hits.push({ ...hit, x: sx(c), depth: Math.max(0.05, hit.dist * Math.cos(off)), off });
    }

    // 같은 면을 보는 이웃한 시선끼리 묶는다
    function spans(keyOf, depthOf) {
      const out = [];
      hits.forEach((h, i) => {
        const key = keyOf(h);
        const last = out[out.length - 1];
        if (key == null) { out.push(null); return; }
        if (last && last.key === key) { last.b = i; return; }
        out.push({ key, a: i, b: i });
      });
      return out.filter(Boolean).map((s) => {
        const A = hits[s.a], B = hits[s.b];
        const ia = 1 / depthOf(A), ib = 1 / depthOf(B);          // 화면에서는 1/거리가 직선으로 변한다
        const slope = s.b > s.a ? (ib - ia) / (B.x - A.x) : 0;
        const half = W / COLS / 2;                               // 틈이 안 보이게 반 칸씩 넓힌다
        return { hit: A, x0: A.x - half, x1: B.x + half, d0: 1 / Math.max(ia - slope * half, 0.01), d1: 1 / Math.max(ib + slope * half, 0.01) };
      });
    }
    const quad = (s, top, bottom, fill, extra = "") =>
      `<polygon points="${P(s.x0, sy(top, s.d0))} ${P(s.x1, sy(top, s.d1))} ${P(s.x1, sy(bottom, s.d1))} ${P(s.x0, sy(bottom, s.d0))}" fill="${fill}" ${extra}/>`;

    const out = [
      `<rect width="${W}" height="${HORIZON}" fill="#f4f3ee"/>`,
      `<rect y="${HORIZON}" width="${W}" height="${H - HORIZON}" fill="#cfc8ba"/>`,
    ];
    const wallKey = (h) => `${h.vertical}:${h.at.toFixed(1)}:${h.room ? rooms.indexOf(h.room) : ""}`;
    spans(wallKey, (h) => h.depth).forEach((s) =>
      out.push(quad(s, CEIL, 0, s.hit.vertical ? "#dcd8cd" : "#e9e6dd", 'stroke="#b3ad9f" stroke-width="0.8"')));

    const labels = [];
    const doorName = (s) => {
      const name = s.hit.room && s.hit.room.name;
      const inside = s.hit.room && inRect(s.hit.room, me[0], me[1]);
      const d = (s.d0 + s.d1) / 2;
      if (name || inside) labels.push({ x: (Math.max(0, s.x0) + Math.min(W, s.x1)) / 2, y: sy(DOOR + 0.2, d), size: Math.min(20, (0.3 * F) / d), text: inside ? "나가는 문" : name });
    };
    spans((h) => (h.door ? `${wallKey(h)}:${h.door.center_m}` : null), (h) => h.depth).forEach((s) => {
      out.push(quad(s, DOOR, 0, s.hit.room.type === "elevator" ? "#a9b0b5" : "#b98f63", 'stroke="#7d5c3a" stroke-width="1"'));
      doorName(s);
    });

    // 지나갈 수 있는 출입문: 문 위쪽 벽만 그린다
    const gateDepth = (h) => h.gates[0].dist * Math.cos(h.off);
    spans((h) => (h.gates.length ? h.gates[0].room.name : null), gateDepth).forEach((s) => {
      const room = s.hit.gates[0].room;
      out.push(quad(s, CEIL, DOOR, "#dff0e0", 'stroke="#2e7d32" stroke-width="1.5"'));
      doorName({ ...s, hit: { room } });
    });

    // 가야 할 길: 바닥에 초록 띠 (벽에 가려지는 곳에서 멈춘다)
    const line = routePoints(building, route);
    const cam = ([x, y]) => {
      const dx = x - me[0], dy = y - me[1];
      return { z: dx * Math.sin(head) + dy * Math.cos(head), x: dx * Math.cos(head) - dy * Math.sin(head) };
    };
    const visible = (p) => {
      const d = Math.hypot(p[0] - me[0], p[1] - me[1]);
      return d <= space.look(Math.atan2(p[0] - me[0], p[1] - me[1])).dist + 0.02;
    };
    const left = [], right = [];
    let tip = null, stop = false;
    for (let i = 0; i < line.length - 1 && !stop; i++) {
      const [a, b] = [line[i], line[i + 1]];
      const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (!len) continue;
      const ux = (b[0] - a[0]) / len, uy = (b[1] - a[1]) / len;
      for (let t = 0; t <= len; t += 0.1) {
        const p = [a[0] + ux * t, a[1] + uy * t];
        const c = cam(p);
        if (c.z < 0.9) { if (left.length) { stop = true; break; } continue; }   // 발밑은 화면 밖
        if (!visible(p)) { stop = true; break; }
        const w = 0.16;
        const l = cam([p[0] - uy * w, p[1] + ux * w]), r = cam([p[0] + uy * w, p[1] - ux * w]);
        if (l.z < 0.5 || r.z < 0.5) continue;
        left.push(P(W / 2 + (l.x * F) / l.z, sy(0, l.z)));
        right.push(P(W / 2 + (r.x * F) / r.z, sy(0, r.z)));
        tip = { p, ux, uy };
      }
    }
    if (left.length > 1) {
      out.push(`<polygon points="${left.join(" ")} ${right.reverse().join(" ")}" fill="#1d9d55" fill-opacity="0.9"/>`);
      const back = [tip.p[0] - tip.ux * 0.45, tip.p[1] - tip.uy * 0.45];
      const head3 = [[back[0] - tip.uy * 0.4, back[1] + tip.ux * 0.4], [back[0] + tip.uy * 0.4, back[1] - tip.ux * 0.4], [tip.p[0] + tip.ux * 0.1, tip.p[1] + tip.uy * 0.1]].map(cam);
      if (head3.every((q) => q.z > 0.5)) out.push(`<polygon points="${head3.map((q) => P(W / 2 + (q.x * F) / q.z, sy(0, q.z))).join(" ")}" fill="#1d9d55"/>`);
    }

    // 문 이름 (너무 멀어서 작거나 서로 겹치면 생략)
    const placed = [];
    labels.sort((a, b) => b.size - a.size).forEach((l) => {
      if (l.size < 6) return;
      const size = Math.max(10, l.size), half = (l.text.length * size) / 2 + 4;
      const x = Math.min(W - half, Math.max(half, l.x)), y = Math.max(size + 4, l.y);
      if (placed.some((q) => Math.abs(q.x - x) < q.half + half && Math.abs(q.y - y) < q.size + size * 0.6)) return;
      placed.push({ x, y, half, size });
      out.push(`<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" font-size="${size.toFixed(1)}" text-anchor="middle" font-weight="700" paint-order="stroke" stroke="#ffffff" stroke-width="3" stroke-linejoin="round" fill="#37474f">${esc(l.text)}</text>`);
    });
    return out.join("");
  }

  // ---------- 카드에 그리기 ----------
  let badUrl = null;   // 마지막으로 받기에 실패한 사진
  // els: { card, img, svg, arrow, badge, turn, text }, opts: { api, turn: startTurn() 결과, first: 첫 안내 문장, hidden }
  function draw(els, building, route, opts) {
    const hide = () => { els.card.classList.add("hidden"); return false; };
    if (opts.hidden || !building || !route || !route.reachable || route.path.length < 2) return hide();

    const showSketch = () => {
      const inner = sketch(building, route);
      if (!inner) return hide();
      els.svg.innerHTML = inner;
      els.svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
      els.svg.classList.remove("hidden");
      els.img.classList.add("hidden");
      els.arrow.classList.add("hidden");           // 그림에는 바닥에 초록 길이 있다
      els.badge.classList.remove("hidden");
      return true;
    };

    const photo = find(building, route);
    if (photo && opts.api + photo.url !== badUrl) {
      const url = opts.api + photo.url;
      els.img.onerror = () => { badUrl = url; if (!showSketch()) hide(); };   // 사진을 못 받으면 그림으로
      if (els.img.getAttribute("src") !== url) els.img.src = url;
      els.img.classList.remove("hidden");
      els.svg.classList.add("hidden");
      els.arrow.classList.remove("hidden");
      els.badge.classList.add("hidden");
    } else if (!showSketch()) {
      return false;
    }
    const turn = opts.turn;
    const from = building.nodes.find((n) => n.id === route.path[0]);
    const room = from && from.type === "room";
    // 사진은 '돌고 난 뒤' 보이는 모습이다 → 도는 것(사진 위)과 그다음에 갈 길(사진 아래)을 나눠서 말한다
    const mustTurn = !!(turn && turn.order);
    els.turn.classList.toggle("hidden", !mustTurn);
    els.turn.textContent = mustTurn ? `① 먼저 ${turn.order} ${turn.icon}` : "";
    const view = mustTurn ? `② 그러면 이 ${room ? "문이" : "길이"} 보여요` : `↑ 앞에 보이는 ${room ? "문으로 나가세요" : "길로 가세요"}`;
    els.text.textContent = `${view}. ${opts.first || ""}`;
    els.card.classList.remove("hidden");
    return true;
  }

  // 앞으로 지나갈 지점의 사진을 미리 받아 둔다 (걷는 중에 인터넷이 끊겨도 보이게)
  const loaded = new Set();
  function preload(building, route, api) {
    if (!building || !building.photos || !route || !route.reachable) return;
    route.edges.forEach((id, i) => {
      const p = building.photos.find((x) => x.node_id === route.path[i] && (!x.edge_id || x.edge_id === id));
      if (!p || loaded.has(p.url)) return;
      loaded.add(p.url);
      new Image().src = api + p.url;
    });
  }

  return { draw, sketch, find, preload };
})();

if (typeof module !== "undefined") module.exports = SafePhoto;   // 테스트(node)용
