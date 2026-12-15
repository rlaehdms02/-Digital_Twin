import math

import networkx as nx

STRAIGHT_TOLERANCE_DEG = 30  # 이 각도 이하로 꺾이면 '직진'으로 본다


def build_graph(building: dict, blocked: set[str] | None = None) -> nx.Graph:
    """노드·엣지 데이터로 NetworkX 그래프를 만든다. blocked 에 든 엣지는 뺀다."""
    blocked = blocked or set()
    g = nx.Graph()

    for node_id in building["nodes"]:
        g.add_node(node_id)

    for edge in building["edges"].values():
        if edge["id"] in blocked:
            continue
        g.add_edge(edge["from"], edge["to"], weight=edge["length_m"], edge_id=edge["id"])

    return g


# ---------- 안내 문장 만들기 ----------
def bearing(a, b) -> float:
    """도면 좌표 a → b 의 방향. 0도 = 도면 위쪽(북), 시계방향으로 증가."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    return math.degrees(math.atan2(dx, dy)) % 360


def turn_angle(before: float, after: float) -> float:
    """두 방향 사이의 꺾인 각도. 음수 = 왼쪽, 양수 = 오른쪽."""
    return (after - before + 180) % 360 - 180


def edge_points(edge: dict, nodes: dict, start_id: str) -> list:
    """엣지를 start_id 쪽에서 출발하는 방향으로 점 목록으로 만든다 (꺾이는 점 포함)."""
    points = [
        nodes[edge["from"]]["pos_m"],
        *edge.get("waypoints_m", []),
        nodes[edge["to"]]["pos_m"],
    ]
    return points if start_id == edge["from"] else points[::-1]


def make_instructions(building: dict, path: list[str], edge_ids: list[str], goal_word: str = "출구") -> list[dict]:
    """경로 → [{'action': 'left', 'distance_m': 24, 'text': '직진 24m 후 좌회전'}, ...]
    계단(kind == "stairs") 은 '계단으로 2F 내려가기' 같은 별도 안내로 만든다."""
    if len(path) < 2:
        return [{"action": "arrive", "distance_m": 0, "text": f"{goal_word}에 도착했습니다"}]

    nodes, edges = building["nodes"], building["edges"]

    # 1) 점과 점 사이 구간마다 (방향, 길이, 계단 정보)
    segments = []
    for node_id, edge_id in zip(path, edge_ids):
        edge = edges[edge_id]
        pts = edge_points(edge, nodes, node_id)
        to_id = edge["to"] if node_id == edge["from"] else edge["from"]
        for a, b in zip(pts, pts[1:]):
            seg = {"dir": bearing(a, b), "len": math.dist(a, b), "stairs": None}
            if edge.get("kind") == "stairs":
                up = nodes[to_id]["level"] > nodes[node_id]["level"]
                seg["stairs"] = {"up": up, "floor": nodes[to_id]["floor"]}
            segments.append(seg)

    # 2) 직진 구간은 거리를 합치고, 꺾이는 곳·계단에서 문장을 만든다
    steps, distance = [], 0.0
    last = len(segments) - 1
    for i, seg in enumerate(segments):
        nxt = segments[i + 1] if i < last else None

        # 계단 구간
        if seg["stairs"]:
            if i > 0 and segments[i - 1]["stairs"]:
                continue  # 계단이 여러 조각이면 첫 조각에서만 안내
            st = seg["stairs"]
            move = "올라가기" if st["up"] else "내려가기"
            head = f"직진 {round(distance)}m 후 " if round(distance) > 0 else ""
            steps.append({
                "action": "stairs_up" if st["up"] else "stairs_down",
                "distance_m": round(distance),
                "text": f"{head}계단으로 {st['floor']} {move}",
            })
            distance = 0.0
            # 계단에서 나와서 바로 꺾어야 하면 한 번 더 알려 준다
            if nxt and not nxt["stairs"]:
                angle = turn_angle(seg["dir"], nxt["dir"])
                if abs(angle) > STRAIGHT_TOLERANCE_DEG:
                    word = "좌회전" if angle < 0 else "우회전"
                    steps.append({
                        "action": "left" if angle < 0 else "right",
                        "distance_m": 0,
                        "text": f"계단에서 나와 {word}",
                    })
            if nxt is None:
                steps.append({"action": "arrive", "distance_m": 0, "text": f"{goal_word} 도착"})
            continue

        distance += seg["len"]
        if nxt is None:
            steps.append({
                "action": "arrive",
                "distance_m": round(distance),
                "text": f"직진 {round(distance)}m 후 {goal_word} 도착",
            })
            break
        if nxt["stairs"]:
            continue  # 다음 구간이 계단이면 계단 안내에 거리를 넘긴다
        angle = turn_angle(seg["dir"], nxt["dir"])
        if abs(angle) <= STRAIGHT_TOLERANCE_DEG:
            continue
        action = "left" if angle < 0 else "right"
        word = "좌회전" if action == "left" else "우회전"
        steps.append({
            "action": action,
            "distance_m": round(distance),
            "text": f"직진 {round(distance)}m 후 {word}",
        })
        distance = 0.0

    return steps


# ---------- 경로 계산 ----------
def find_route(building: dict, start: str, blocked: set[str] | None = None, to: str | None = None) -> dict:
    """start 에서 가장 가까운 출구까지(또는 to 가 있으면 그 목적지까지) 경로와 안내 문장을 찾는다."""
    g = build_graph(building, blocked)
    if to:
        targets = [to]                     # 길찾기 모드: 사용자가 고른 목적지
        goal_word = "목적지"
    else:
        targets = [n["id"] for n in building["nodes"].values() if n["type"] == "exit"]
        goal_word = "출구"

    best = None
    for exit_id in targets:
        try:
            length, path = nx.single_source_dijkstra(g, start, exit_id, weight="weight")
        except nx.NetworkXNoPath:
            continue
        if best is None or length < best["distance_m"]:
            best = {"distance_m": length, "path": path}

    if best is None:
        return {
            "reachable": False,
            "start": start,
            "goal": to,
            "path": [],
            "distance_m": None,
            "instructions": [],
        }

    edge_ids = [g.edges[a, b]["edge_id"] for a, b in zip(best["path"], best["path"][1:])]

    # 출발할 때 처음 걸어야 하는 방향 (0 = 도면 북쪽). 휴대폰이 '어느 쪽으로 돌지' 계산할 때 쓴다
    start_bearing = None
    if edge_ids:
        pts = edge_points(building["edges"][edge_ids[0]], building["nodes"], best["path"][0])
        start_bearing = round(bearing(pts[0], pts[1]))

    return {
        "reachable": True,
        "start": start,
        "exit": best["path"][-1],
        "goal": to,
        "path": best["path"],
        "edges": edge_ids,
        "distance_m": best["distance_m"],
        "start_bearing_deg": start_bearing,
        "instructions": make_instructions(building, best["path"], edge_ids, goal_word),
    }
