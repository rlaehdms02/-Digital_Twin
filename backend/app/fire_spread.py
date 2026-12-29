"""불 번짐 시뮬레이션 (4단계)

불이 통로와 문을 따라 옆 복도와 옆 방으로 번진다고 보고, 어디까지 번졌는지 계산한다.
  · 도착 시각 계산은 연기(spread.py)와 같은 방법을 쓰고, 속도만 훨씬 느리다
  · 문은 door_factor 배 느리게 지난다 (불난 방의 문은 열려 있다고 본다). 벽은 뚫지 않는다
  · 방에 불이 붙으면 문 쪽에서부터 방 전체로 퍼진다 (rooms.json 이 있을 때)
  · 출구 바로 앞까지 불이 오면 그 출구로 나가는 통로도 막힌다 (불길 속으로 안내하지 않기 위해)
속도는 화면에서 보기 좋게 정한 데모용 값이고, 실제 화재를 예측하는 값이 아니다.
"""
import math

from app.spread import DEFAULT_DOOR_FACTOR, edge_cost_m, is_exit_edge, smoke_arrival, smoke_edges_at

DEFAULT_FIRE_SPEED_MPS = 0.1   # 불이 번지는 속도 (데모용 기본값, m/s). 연기 0.5 보다 느리다
EDGE_STEP_M = 1.0              # 통로에서 불꽃 사이 간격
ROOM_STEP_M = 2.0              # 방 안에서 불꽃 사이 간격
WALL_GAP_M = 0.7               # 벽에서 이만큼 안쪽에만 불꽃을 둔다


def fire_arrival(building: dict, sources: dict[str, float], speed_mps: float,
                 door_factor: float = DEFAULT_DOOR_FACTOR, open_edges: set[str] | None = None) -> dict[str, float]:
    """각 위치에 불이 붙는 시각(초). 속도가 0 이면 처음 불난 곳에만 머문다"""
    if speed_mps <= 0:
        return dict(sources)
    return smoke_arrival(building, sources, speed_mps, door_factor, open_edges)


def fire_edges_at(building: dict, arrival: dict[str, float], sources: dict[str, float], t: float, speed_mps: float,
                  door_factor: float = DEFAULT_DOOR_FACTOR, open_edges: set[str] | None = None) -> set[str]:
    """시각 t 에 번진 불로 막힌 통로"""
    if speed_mps <= 0:
        return set()
    burning = smoke_edges_at(building, arrival, t, speed_mps, door_factor, open_edges)
    # 출구 앞까지 '번져 온' 불은 출구 통로도 막는다. 처음부터 출구 앞에서 난 불은 시나리오의 block_edges 가 정한다
    for e in building["edges"].values():
        if is_exit_edge(building, e):
            for n in (e["from"], e["to"]):
                if n not in sources and arrival.get(n, math.inf) <= t:
                    burning.add(e["id"])
    return burning


# ---------- 불꽃을 그릴 자리 ----------
def point_along(points: list, d: float) -> tuple[float, float]:
    """꺾인 선을 따라 처음부터 d 미터 간 자리"""
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        seg = math.dist((x1, y1), (x2, y2))
        if d <= seg and seg > 0:
            return x1 + (x2 - x1) * d / seg, y1 + (y2 - y1) * d / seg
        d -= seg
    return tuple(points[-1])


def inside(rect: list, x: float, y: float, gap: float = 0.0) -> bool:
    return rect[0] + gap <= x <= rect[2] - gap and rect[1] + gap <= y <= rect[3] - gap


def room_of(building: dict, node: dict) -> dict | None:
    """이 위치(방 안 점)가 들어 있는 방"""
    if node["type"] != "room":
        return None
    for r in building.get("rooms", []):
        if (r["type"] not in ("corridor", "structure") and r.get("level", 0) == node.get("level", 0)
                and inside(r["rect_m"], *node["pos_m"])):
            return r
    return None


def room_points(building: dict, node: dict) -> list[tuple[float, float, float]]:
    """방 안에 불꽃을 둘 자리 [(x, y, 방 안 점에서의 거리)]. 기둥·구조물 자리는 뺀다"""
    room = room_of(building, node)
    if room is None:
        return []
    x0, y0, x1, y1 = room["rect_m"]
    solid = [r["rect_m"] for r in building["rooms"]
             if r["type"] == "structure" and r.get("level", 0) == node.get("level", 0)]
    result = []
    nx, ny = int((x1 - x0) // ROOM_STEP_M), int((y1 - y0) // ROOM_STEP_M)
    for i in range(max(nx, 1)):
        for j in range(max(ny, 1)):
            x = x0 + (x1 - x0) * (i + 0.5) / max(nx, 1)
            y = y0 + (y1 - y0) * (j + 0.5) / max(ny, 1)
            d = math.dist((x, y), node["pos_m"])
            if d < 1.0 or not inside(room["rect_m"], x, y, WALL_GAP_M):
                continue                               # 방 안 점 자체의 불꽃과 겹치거나 벽에 너무 붙음
            if any(inside(s, x, y, -0.3) for s in solid):
                continue
            result.append((x, y, d))
    return result


def fire_points_at(building: dict, arrival: dict[str, float], sources: dict[str, float], t: float, speed_mps: float,
                   door_factor: float = DEFAULT_DOOR_FACTOR, open_edges: set[str] | None = None) -> list[dict]:
    """시각 t 에 불타는 자리 [{id, x, y, level}]. 처음 불난 위치는 화면이 이미 그리므로 뺀다"""
    if speed_mps <= 0:
        return []
    open_edges = open_edges or set()
    nodes = building["nodes"]
    points = []

    def add(pid: str, x: float, y: float, level: float):
        points.append({"id": pid, "x": round(x, 2), "y": round(y, 2), "level": round(level, 2)})

    # 1) 위치(노드)와 방 안
    for n, ta in arrival.items():
        if ta > t:
            continue
        node = nodes[n]
        level = node.get("level", 0)
        if n not in sources:
            add(n, *node["pos_m"], level)
        for i, (x, y, d) in enumerate(room_points(building, node)):
            if ta + d / speed_mps <= t:
                add(f"{n}#{i}", x, y, level)

    # 2) 통로 중간
    for e in building["edges"].values():
        if is_exit_edge(building, e):
            continue
        ta, tb = arrival.get(e["from"], math.inf), arrival.get(e["to"], math.inf)
        if min(ta, tb) > t:
            continue
        a, b = nodes[e["from"]], nodes[e["to"]]
        line = [a["pos_m"], *e.get("waypoints_m", []), b["pos_m"]]
        length = sum(math.dist(p, q) for p, q in zip(line, line[1:]))
        sec = edge_cost_m(e, open_edges, door_factor) / speed_mps   # 이 통로를 끝까지 태우는 시간
        for i in range(1, int(length / EDGE_STEP_M) + 1):
            d = i * EDGE_STEP_M
            if length - d < EDGE_STEP_M / 2:
                break                                  # 반대쪽 끝 불꽃과 겹침
            part = d / length
            if min(ta + sec * part, tb + sec * (1 - part)) <= t:
                la, lb = a.get("level", 0), b.get("level", 0)
                add(f"{e['id']}@{i}", *point_along(line, d), la + (lb - la) * part)

    return sorted(points, key=lambda p: p["id"])
