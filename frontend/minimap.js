// SafeExit 미니맵: 도면 위에 현재 위치 → 목적지(출구) 경로를 그린다.
// 길찾기 화면과 화재 화면이 같이 쓴다. 서버 GET /building 데이터(방·통로·노드)만 있으면 된다.
//
// 좌표: 도면 위쪽 = +y = 북. SVG 는 아래로 갈수록 y 가 커지므로 y 를 뒤집어서 그린다.

const SafeMap = (() => {
  const MARGIN = 1.5;   // 통로 바깥으로 이만큼(m) 더 보여 준다

  const ROOM_COLOR = {
    corridor: "#ffffff", office: "#e3ecf5", classroom: "#e8eef7", room: "#ececec",
    toilet: "#e6f2f2", elevator: "#dddddd", entrance: "#dff0e0", info: "#f3ecdc", structure: "#c9c9c9",
  };

  // 같은 층(level)에 있는 것만 그린다 (2개 층 데이터에서는 지금 층만 보여 줌)
  function floorOf(building, nodeId) {
    const n = building.nodes.find((x) => x.id === nodeId);
    return n ? (n.level || 0) : 0;
  }

  // 통로의 점 목록을 from 쪽에서 출발하는 순서로
  function edgePoints(edge, start) {
    const flat = edge.polyline_flat || [];
    const pts = [];
    for (let i = 0; i < flat.length; i += 2) pts.push([flat[i], flat[i + 1]]);
    return start === edge.from ? pts : pts.reverse();
  }

  // 지도에 보여 줄 범위: 이 층의 노드 + 통로 점 + 복도 영역
  function bounds(building, level) {
    const xs = [], ys = [];
    const nodeLevel = Object.fromEntries(building.nodes.map((n) => [n.id, n.level || 0]));
    building.nodes.filter((n) => (n.level || 0) === level).forEach((n) => { xs.push(n.pos_m[0]); ys.push(n.pos_m[1]); });
    building.edges
      .filter((e) => nodeLevel[e.from] === level && nodeLevel[e.to] === level)
      .forEach((e) => edgePoints(e, e.from).forEach(([x, y]) => { xs.push(x); ys.push(y); }));
    (building.rooms || [])
      .filter((r) => r.type === "corridor" && (r.level || 0) === level)
      .forEach((r) => { xs.push(r.rect_m[0], r.rect_m[2]); ys.push(r.rect_m[1], r.rect_m[3]); });
    if (!xs.length) return { x0: 0, y0: 0, x1: 10, y1: 10 };
    return { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) };
  }

  // 여백 넣기 (지도 크기에 비례) + 너무 납작한 지도는 위아래를 늘려서 보기 좋게
  function withMargin(raw) {
    const size = Math.max(raw.x1 - raw.x0, raw.y1 - raw.y0, 1);
    const m = MARGIN * Math.max(0.6, size / 13);
    const b = { x0: raw.x0 - m, x1: raw.x1 + m * 1.8, y0: raw.y0 - m, y1: raw.y1 + m * 1.4 };   // 오른쪽은 '출구' 글자, 위쪽은 '현재' 글자 자리
    const W = b.x1 - b.x0, minH = W * 0.55;
    if (b.y1 - b.y0 < minH) {
      const pad = (minH - (b.y1 - b.y0)) / 2;
      b.y0 -= pad; b.y1 += pad;
    }
    return b;
  }

  function esc(s) {
    return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  }

  // opts: { fire: 화재 화면용 색, headingDeg: QR 앞에서 바라보는 방향, startId: 현재 위치(경로가 없을 때) }
  // 반환: SVG 안에 넣을 문자열 + viewBox
  function build(building, route, state, opts = {}) {
    const fire = !!opts.fire;
    const startId = (route && route.start) || opts.startId;
    const level = floorOf(building, startId);
    const b = withMargin(bounds(building, level));
    const W = b.x1 - b.x0, H = b.y1 - b.y0;
    const k = Math.max(0.6, Math.max(W, H) / 18);       // 지도가 크면 점·글자·선도 같이 키운다
    const K = (v) => (v * k).toFixed(2);
    const X = (x) => (x - b.x0).toFixed(2);
    const Y = (y) => (b.y1 - y).toFixed(2);          // 위아래 뒤집기
    const pts = (list) => list.map(([x, y]) => `${X(x)},${Y(y)}`).join(" ");
    // 표시 글자 테두리: 선이나 방 위에 겹쳐도 읽히게 (화재 화면은 어두운 테두리, 평상시는 흰 테두리)
    const HALO = `paint-order="stroke" stroke="${fire ? "#2b0606" : "#ffffff"}" stroke-width="0.28" stroke-linejoin="round"`;

    const nodes = Object.fromEntries(building.nodes.map((n) => [n.id, n]));
    const edges = Object.fromEntries(building.edges.map((e) => [e.id, e]));
    const onFloor = (e) => (nodes[e.from].level || 0) === level && (nodes[e.to].level || 0) === level;
    const blocked = new Set((state && state.blocked_edges) || []);
    const fireBlocked = new Set(((state && state.fires) || []).flatMap((f) => f.block_edges || []));
    const out = [];

    // 0) 배경
    out.push(`<rect x="0" y="0" width="${W.toFixed(2)}" height="${H.toFixed(2)}" fill="${fire ? "#5a1414" : "#f7f7f5"}"/>`);

    // 1) 방 (화재 화면에서는 방은 어둡게만, 이름은 생략 → 단순하게)
    const rooms = (building.rooms || []).filter((r) => (r.level || 0) === level);
    rooms.forEach((r) => {
      const [x0, y0, x1, y1] = r.rect_m;
      const fill = fire ? (r.type === "corridor" ? "#7a2020" : "#4a1010") : (ROOM_COLOR[r.type] || "#ececec");
      const stroke = fire ? "#3a0a0a" : "#bdbdbd";
      out.push(`<rect x="${X(x0)}" y="${Y(y1)}" width="${(x1 - x0).toFixed(2)}" height="${(y1 - y0).toFixed(2)}" fill="${fill}" stroke="${stroke}" stroke-width="0.06"/>`);
    });

    // 2) 통로: 방 데이터에 복도 영역이 없는 건물(bldg01 등)만 굵은 선으로 통로 모양을 그린다
    const hasCorridorRooms = rooms.some((r) => r.type === "corridor");
    if (!hasCorridorRooms) building.edges.filter(onFloor).forEach((e) => {
      const w = Math.max(0.8, e.width_m || 1.2);
      out.push(`<polyline points="${pts(edgePoints(e, e.from))}" fill="none" stroke="${fire ? "#8a2a2a" : "#e2e2e2"}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/>`);
    });

    // 3) 방 이름 (평상시만, 보이는 부분 가운데에)
    if (!fire) {
      rooms.filter((r) => r.name && !["corridor", "entrance"].includes(r.type)).forEach((r) => {   // 출입구는 '출구' 표시와 겹쳐서 생략
        const x0 = Math.max(r.rect_m[0], b.x0), x1 = Math.min(r.rect_m[2], b.x1);
        const y0 = Math.max(r.rect_m[1], b.y0), y1 = Math.min(r.rect_m[3], b.y1);
        const w = x1 - x0, h = y1 - y0;
        if (w < 1.2 || h < 0.8) return;                       // 화면에 거의 안 보이는 방은 생략
        const size = Math.min(0.75, (w * 0.85) / Math.max(2, r.name.length), h * 0.45);
        out.push(`<text x="${X((x0 + x1) / 2)}" y="${Y((y0 + y1) / 2)}" font-size="${size.toFixed(2)}" text-anchor="middle" dominant-baseline="middle" fill="#777">${esc(r.name)}</text>`);
      });
    }

    // 4) 막힌 통로: 불·관리자가 막은 곳 = 빨간 점선, 연기가 퍼져서 막힌 곳 = 회색 굵은 띠 (연기 확산 시뮬레이션)
    const smoke = new Set((state && state.smoke_edges) || []);
    building.edges.filter((e) => onFloor(e) && smoke.has(e.id) && !blockedByFire(e.id)).forEach((e) => {
      out.push(`<polyline points="${pts(edgePoints(e, e.from))}" fill="none" stroke="${fire ? "#bdbdbd" : "#8d8d8d"}" stroke-opacity="0.75" stroke-width="${K(1.3)}" stroke-linecap="round" stroke-linejoin="round"/>`);
    });
    building.edges.filter((e) => onFloor(e) && blocked.has(e.id) && blockedByFire(e.id)).forEach((e) => {
      out.push(`<polyline points="${pts(edgePoints(e, e.from))}" fill="none" stroke="#e53935" stroke-width="${K(0.9)}" stroke-dasharray="${K(0.7)} ${K(0.45)}" stroke-linecap="round"/>`);
    });
    function blockedByFire(id) {   // 연기 목록에만 있으면 연기, 아니면 불·관리자 차단
      return blocked.has(id) && (!smoke.has(id) || fireBlocked.has(id));
    }

    // 5) 경로 (평상시 파랑, 화재 초록)
    if (route && route.reachable && route.path.length > 1) {
      let line = [];
      route.path.slice(0, -1).forEach((nid, i) => {
        const e = edges[route.edges[i]];
        if (!e || !onFloor(e)) return;                        // 다른 층 구간은 이 지도에 안 그림
        const p = edgePoints(e, nid);
        line = line.length ? line.concat(p.slice(1)) : p;
      });
      if (line.length > 1) {
        const color = fire ? "#9be15d" : "#1e6fd9";
        out.push(`<polyline points="${pts(line)}" fill="none" stroke="${fire ? "#2b0606" : "#ffffff"}" stroke-width="${K(0.95)}" stroke-linecap="round" stroke-linejoin="round"/>`);
        out.push(`<polyline points="${pts(line)}" fill="none" stroke="${color}" stroke-width="${K(0.55)}" stroke-linecap="round" stroke-linejoin="round"/>`);
        // 진행 방향 표시 (경로 중간중간 작은 화살촉)
        for (let i = 0; i < line.length - 1; i++) {
          const [ax, ay] = line[i], [bx, by] = line[i + 1];
          const len = Math.hypot(bx - ax, by - ay);
          if (len < 2.5 * k) continue;
          const mx = (ax + bx) / 2, my = (ay + by) / 2;
          const deg = (Math.atan2(-(by - ay), bx - ax) * 180) / Math.PI;   // SVG 좌표 기준 각도
          out.push(`<path d="M -0.35 -0.35 L 0.25 0 L -0.35 0.35" fill="none" stroke="${fire ? "#2b0606" : "#ffffff"}" stroke-width="0.16" stroke-linecap="round" stroke-linejoin="round" transform="translate(${X(mx)} ${Y(my)}) rotate(${deg.toFixed(1)}) scale(${k.toFixed(2)})"/>`);
        }
      }
    }

    // 6) 출구 (초록 사각형 + '출구')
    building.nodes.filter((n) => n.type === "exit" && (n.level || 0) === level).forEach((n) => {
      out.push(`<g transform="translate(${X(n.pos_m[0])} ${Y(n.pos_m[1])}) scale(${k.toFixed(2)})">` +
        `<rect x="-0.55" y="-0.55" width="1.1" height="1.1" rx="0.15" fill="#2e7d32" stroke="#ffffff" stroke-width="0.12"/>` +
        `<text x="0.8" y="0" font-size="0.75" dominant-baseline="middle" font-weight="700" ${HALO} fill="${fire ? "#c8f7a8" : "#2e7d32"}">출구</text></g>`);
    });

    // 7) 화재 위치 (불꽃 모양: 이모지는 기종에 따라 안 보일 수 있어서 직접 그린다)
    const fireAtMe = ((state && state.fires) || []).some((f) => f.node_id === startId);
    ((state && state.fires) || []).forEach((f) => {
      const n = nodes[f.node_id];
      if (!n || (n.level || 0) !== level) return;
      const label = f.node_id === startId ? "" :   // 내 위치와 겹치면 아래 '현재' 글자에 합친다
        `<text x="0" y="1.75" font-size="0.7" text-anchor="middle" font-weight="700" ${HALO} fill="${fire ? "#ffcdd2" : "#c62828"}">화재</text>`;
      out.push(`<g transform="translate(${X(n.pos_m[0])} ${Y(n.pos_m[1])}) scale(${k.toFixed(2)})">` +
        `<circle r="1.0" fill="#e53935" stroke="#ffffff" stroke-width="0.12"/>` +
        `<path d="M 0 -0.62 C 0.42 -0.2 0.5 0.05 0.42 0.3 C 0.33 0.58 -0.33 0.58 -0.42 0.3 C -0.5 0.05 -0.3 -0.1 -0.15 -0.32 C -0.05 -0.1 0.05 -0.1 0 -0.62 Z" fill="#ffd54f"/>` +
        label + `</g>`);
    });

    // 8) 현재 위치 (파란 점 + 내가 바라보는 방향 부채꼴 + '현재')
    const me = nodes[startId];
    if (me) {
      const h = (((opts.headingDeg || 0) % 360) + 360) % 360;   // 0 = 북(위), 시계방향
      const main = fire ? "#ffffff" : "#1e6fd9", edge = fire ? "#1e6fd9" : "#ffffff";
      out.push(`<g transform="translate(${X(me.pos_m[0])} ${Y(me.pos_m[1])}) scale(${k.toFixed(2)})">` +
        `<path d="M 0 0 L -0.9 -2.0 A 2.2 2.2 0 0 1 0.9 -2.0 Z" fill="${main}" fill-opacity="0.28" transform="rotate(${h})"/>` +
        (fireAtMe ? "" : `<circle r="0.55" fill="${main}" stroke="${edge}" stroke-width="0.2"/>`) +   // 불난 곳이면 불꽃이 보이게 점은 생략
        `<text x="0" y="${fireAtMe ? -1.35 : -0.95}" font-size="0.75" text-anchor="middle" font-weight="700" ${HALO} fill="${main}">${fireAtMe ? "현재 (불난 곳)" : "현재"}</text></g>`);
    }

    // 9) 다른 층으로 이어지는 경로면 안내 문구
    if (route && route.reachable) {
      const lastNode = nodes[route.path[route.path.length - 1]];
      if (lastNode && (lastNode.level || 0) !== level) {
        out.push(`<text x="${K(0.4)}" y="${(H - 0.5 * k).toFixed(2)}" font-size="${K(0.7)}" font-weight="700" fill="${fire ? "#ffffff" : "#1e6fd9"}">계단으로 ${esc(lastNode.floor || "")} 이동</text>`);
      }
    }

    return { viewBox: `0 0 ${W.toFixed(2)} ${H.toFixed(2)}`, inner: out.join("") };
  }

  // svg 요소에 그린다. building 이 아직 없으면 지도를 숨긴다.
  function draw(svg, building, route, state, opts) {
    if (!svg) return;
    if (!building || !building.nodes || !building.nodes.length) { svg.classList.add("hidden"); return; }
    const { viewBox, inner } = build(building, route, state, opts);
    svg.setAttribute("viewBox", viewBox);
    svg.innerHTML = inner;
    svg.classList.remove("hidden");
  }

  return { draw, build };
})();

if (typeof module !== "undefined") module.exports = SafeMap;   // 테스트(node)용
