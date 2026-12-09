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


def make_instructions(building: dict, path: list[str], edge_ids: list[str]) -> list[dict]:
    """경로 → [{'action': 'left', 'distance_m': 24, 'text': '직진 24m 후 좌회전'}, ...]"""
    if len(path) < 2:
        return [{"action": "arrive", "distance_m": 0, "text": "출구에 도착했습니다"}]

    nodes, edges = building["nodes"], building["edges"]

    # 1) 경로 전체를 하나의 점 목록으로 이어 붙인다
    points = [nodes[path[0]]["pos_m"]]
    for node_id, edge_id in zip(path, edge_ids):
        points += edge_points(edges[edge_id], nodes, node_id)[1:]

    # 2) 점과 점 사이 구간마다 (방향, 길이)
    segments = [
        (bearing(points[i], points[i + 1]), math.dist(points[i], points[i + 1]))
        for i in range(len(points) - 1)
    ]

    # 3) 직진 구간은 거리를 합치고, 꺾이는 곳에서 문장을 만든다
    steps, distance = [], 0.0
    for i, (direction, length) in enumerate(segments):
        distance += length
        if i == len(segments) - 1:
            steps.append({
                "action": "arrive",
                "distance_m": round(distance),
                "text": f"직진 {round(distance)}m 후 출구 도착",
            })
            break
        angle = turn_angle(direction, segments[i + 1][0])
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
def find_route(building: dict, start: str, blocked: set[str] | None = None) -> dict:
    """start 에서 가장 가까운 출구까지 경로와 안내 문장을 찾는다."""
    g = build_graph(building, blocked)
    exits = [n["id"] for n in building["nodes"].values() if n["type"] == "exit"]

    best = None
    for exit_id in exits:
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
            "path": [],
            "distance_m": None,
            "instructions": [],
        }

    edge_ids = [g.edges[a, b]["edge_id"] for a, b in zip(best["path"], best["path"][1:])]
    return {
        "reachable": True,
        "start": start,
        "exit": best["path"][-1],
        "path": best["path"],
        "edges": edge_ids,
        "distance_m": best["distance_m"],
        "instructions": make_instructions(building, best["path"], edge_ids),
    }
