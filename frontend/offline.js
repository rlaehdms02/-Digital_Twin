// SafeExit 인터넷이 끊겼을 때 폰이 직접 경로를 계산한다
//  - 재료: 폰에 저장된 건물 데이터(GET /building)와 서버에서 마지막으로 받은 상황(state: 화재, 막힌 통로)
//  - 계산 방법과 안내 문장은 서버(backend/app/routing.py, main.route_for)와 똑같이 맞춘다
//    → 서버 쪽 규칙을 바꾸면 여기도 바꾼다 (tests/test_offline_route.py 가 둘을 비교한다)
//  - 끊긴 뒤에 새로 난 불이나 번진 연기는 알 수 없다. 추측하지 않고 마지막 정보 그대로 계산한다

const SafeOffline = (() => {
  const STRAIGHT_TOLERANCE_DEG = 30;   // 이 각도 이하로 꺾이면 '직진'

  // 파이썬 round() 와 같은 반올림 (딱 절반이면 짝수 쪽)
  function round(x) {
    const f = Math.floor(x);
    if (x - f === 0.5) return f % 2 === 0 ? f : f + 1;
    return Math.round(x);
  }

  const mod = (a, n) => ((a % n) + n) % n;
  const bearing = (a, b) => mod((Math.atan2(b[0] - a[0], b[1] - a[1]) * 180) / Math.PI, 360);
  const turnAngle = (before, after) => mod(after - before + 180, 360) - 180;

  // 통로의 점 목록 (startId 쪽에서 출발하는 방향)
  function edgePoints(edge, startId) {
    const pts = [];
    for (let i = 0; i < edge.polyline_flat.length; i += 2) pts.push([edge.polyline_flat[i], edge.polyline_flat[i + 1]]);
    return startId === edge.from ? pts : pts.reverse();
  }

  // ---------- 이 위치에서 막힌 통로 ----------
  // 불난 '방' 안에 있는 사람은 그 불 때문에 막힌 통로(자기 방 문, 문 앞 복도)로 빠져나갈 수 있다.
  // 단, 연기나 번진 불로 막힌 통로는 예외가 없다
  function blockedFor(node, state) {
    const blocked = new Set(state.blocked_edges || []);
    const here = node.type === "room" ? (state.fires || []).filter((f) => f.node_id === node.id) : [];
    if (here.length) {
      const closed = new Set([...(state.smoke_all_edges || state.smoke_edges || []), ...(state.fire_edges || [])]);
      here.forEach((f) => (f.block_edges || []).forEach((e) => { if (!closed.has(e)) blocked.delete(e); }));
    }
    return { blocked, atFire: here.length > 0 };
  }

  // ---------- 가장 짧은 길 (다익스트라) ----------
  function shortest(building, start, targets, blocked) {
    const next = {};
    building.nodes.forEach((n) => { next[n.id] = []; });
    building.edges.forEach((e) => {
      if (blocked.has(e.id) || !next[e.from] || !next[e.to]) return;
      next[e.from].push([e.to, e]);
      next[e.to].push([e.from, e]);
    });
    const dist = { [start]: 0 }, prev = {}, done = new Set();
    for (;;) {
      let u = null;
      for (const id of Object.keys(dist)) if (!done.has(id) && (u === null || dist[id] < dist[u])) u = id;
      if (u === null) return null;                      // 갈 수 있는 출구가 없다
      if (targets.has(u)) {
        const path = [u], edges = [];
        while (path[0] !== start) { const p = prev[path[0]]; edges.unshift(p.edge); path.unshift(p.from); }
        return { path, edges, distance: dist[u] };
      }
      done.add(u);
      next[u].forEach(([v, edge]) => {
        const d = dist[u] + edge.length_m;
        if (!(v in dist) || d < dist[v]) { dist[v] = d; prev[v] = { from: u, edge }; }
      });
    }
  }

  // ---------- 안내 문장 ("직진 12m 후 좌회전") ----------
  function instructions(nodes, path, edges, goalWord) {
    if (path.length < 2) return [{ action: "arrive", distance_m: 0, text: `${goalWord}에 도착했습니다` }];

    // 1) 점과 점 사이 구간마다 (방향, 길이, 계단 정보)
    const segs = [];
    edges.forEach((edge, i) => {
      const pts = edgePoints(edge, path[i]);
      const from = nodes[path[i]], to = nodes[path[i + 1]];
      for (let k = 0; k + 1 < pts.length; k++) {
        segs.push({
          dir: bearing(pts[k], pts[k + 1]),
          len: Math.hypot(pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1]),
          stairs: edge.kind === "stairs" ? { up: to.level > from.level, floor: to.floor } : null,
        });
      }
    });

    // 2) 직진 구간은 거리를 합치고, 꺾이는 곳·계단에서 문장을 만든다
    const steps = [];
    let distance = 0;
    for (let i = 0; i < segs.length; i++) {
      const seg = segs[i], nxt = segs[i + 1] || null;
      if (seg.stairs) {
        if (i > 0 && segs[i - 1].stairs) continue;      // 계단이 여러 조각이면 첫 조각에서만 안내
        const d = round(distance);
        steps.push({
          action: seg.stairs.up ? "stairs_up" : "stairs_down",
          distance_m: d,
          text: `${d > 0 ? `직진 ${d}m 후 ` : ""}계단으로 ${seg.stairs.floor} ${seg.stairs.up ? "올라가기" : "내려가기"}`,
        });
        distance = 0;
        if (nxt && !nxt.stairs) {
          const angle = turnAngle(seg.dir, nxt.dir);
          if (Math.abs(angle) > STRAIGHT_TOLERANCE_DEG) {
            steps.push({ action: angle < 0 ? "left" : "right", distance_m: 0, text: `계단에서 나와 ${angle < 0 ? "좌회전" : "우회전"}` });
          }
        }
        if (!nxt) steps.push({ action: "arrive", distance_m: 0, text: `${goalWord} 도착` });
        continue;
      }
      distance += seg.len;
      const d = round(distance);
      if (!nxt) {
        steps.push({ action: "arrive", distance_m: d, text: `직진 ${d}m 후 ${goalWord} 도착` });
        break;
      }
      if (nxt.stairs) continue;                         // 계단 안내에 거리를 넘긴다
      const angle = turnAngle(seg.dir, nxt.dir);
      if (Math.abs(angle) <= STRAIGHT_TOLERANCE_DEG) continue;
      steps.push({ action: angle < 0 ? "left" : "right", distance_m: d, text: `직진 ${d}m 후 ${angle < 0 ? "좌회전" : "우회전"}` });
      distance = 0;
    }
    return steps;
  }

  // ---------- 경로 (서버의 GET /route/{위치} 와 같은 모양) ----------
  // to = 길찾기 목적지 (없으면 가장 가까운 출구). 건물 데이터가 없거나 모르는 위치면 null
  function route(building, start, state, to) {
    if (!building || !state) return null;
    const nodes = Object.fromEntries(building.nodes.map((n) => [n.id, n]));
    if (!nodes[start] || (to && !nodes[to])) return null;

    const { blocked, atFire } = blockedFor(nodes[start], state);
    const targets = new Set(to ? [to] : building.nodes.filter((n) => n.type === "exit").map((n) => n.id));
    const best = shortest(building, start, targets, blocked);
    if (!best) {
      return { reachable: false, start, goal: to || null, path: [], distance_m: null, instructions: [], at_fire: atFire };
    }
    let startBearing = null;
    if (best.edges.length) {
      const pts = edgePoints(best.edges[0], start);
      startBearing = round(bearing(pts[0], pts[1]));
    }
    return {
      reachable: true, start, exit: best.path[best.path.length - 1], goal: to || null,
      path: best.path, edges: best.edges.map((e) => e.id), distance_m: best.distance,
      start_bearing_deg: startBearing,
      instructions: instructions(nodes, best.path, best.edges, to ? "목적지" : "출구"),
      at_fire: atFire,
    };
  }

  return { route };
})();

if (typeof module !== "undefined") module.exports = SafeOffline;   // 테스트(node)용
