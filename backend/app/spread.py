"""연기 확산 시뮬레이션 (3단계)

불난 곳에서 연기가 통로를 따라 일정한 속도로 퍼진다고 보고, 각 위치에 연기가 '언제' 도착하는지 계산한다.
  · 계산 방법: 거리 대신 '도착 시각'으로 하는 다익스트라 (불이 여러 곳이면 각자 난 시각부터 출발)
  · 문(kind == "door")을 지나는 통로는 door_factor 배만큼 느리게 퍼진다 (닫힌 문이 연기를 늦춘다)
    단, 불 때문에 이미 막힌 통로(불난 방의 문 등)는 문이 열려 있다고 보고 느려지지 않는다
  · 출구(건물 밖)로는 연기가 들어가지 않고, 출구로 나가는 통로는 연기로 막지 않는다
통로는 '연기가 절반 넘게 들어오면' 막힌 것으로 본다 (양쪽 끝에 모두 연기가 와도 막힘).
"""
import heapq

DEFAULT_SPEED_MPS = 0.5     # 복도에서 연기가 옆으로 퍼지는 속도 (데모용 기본값, m/s)
DEFAULT_DOOR_FACTOR = 4.0   # 문을 지날 때 몇 배 느려지는지


def edge_cost_m(edge: dict, open_edges: set[str], door_factor: float) -> float:
    """연기 입장에서의 통로 길이 (문이면 길게 본다)"""
    slow = edge.get("kind") == "door" and edge["id"] not in open_edges
    return edge["length_m"] * (door_factor if slow else 1.0)


def is_exit_edge(building: dict, edge: dict) -> bool:
    nodes = building["nodes"]
    return nodes[edge["from"]]["type"] == "exit" or nodes[edge["to"]]["type"] == "exit"


def smoke_arrival(building: dict, sources: dict[str, float], speed_mps: float,
                  door_factor: float = DEFAULT_DOOR_FACTOR, open_edges: set[str] | None = None) -> dict[str, float]:
    """각 위치에 연기가 도착하는 시각(초). sources = {불난 위치: 불난 시각(초)}"""
    open_edges = open_edges or set()
    nodes = building["nodes"]
    neighbors: dict[str, list] = {n: [] for n in nodes}
    for e in building["edges"].values():
        if is_exit_edge(building, e):
            continue                                   # 건물 밖으로는 퍼뜨리지 않는다
        sec = edge_cost_m(e, open_edges, door_factor) / speed_mps
        neighbors[e["from"]].append((e["to"], sec))
        neighbors[e["to"]].append((e["from"], sec))

    arrival: dict[str, float] = {}
    heap = [(t0, n) for n, t0 in sources.items()]
    heapq.heapify(heap)
    while heap:
        t, n = heapq.heappop(heap)
        if n in arrival:
            continue
        arrival[n] = t
        for m, sec in neighbors[n]:
            if m not in arrival:
                heapq.heappush(heap, (t + sec, m))
    return arrival


def smoke_edges_at(building: dict, arrival: dict[str, float], t: float, speed_mps: float,
                   door_factor: float = DEFAULT_DOOR_FACTOR, open_edges: set[str] | None = None) -> set[str]:
    """시각 t 에 연기로 막힌 통로: 연기가 통로 절반을 넘었거나, 양쪽 끝에 모두 연기가 왔을 때"""
    open_edges = open_edges or set()
    inf = float("inf")
    smoky = set()
    for e in building["edges"].values():
        if is_exit_edge(building, e):
            continue
        ta, tb = arrival.get(e["from"], inf), arrival.get(e["to"], inf)
        if ta <= t and tb <= t:
            smoky.add(e["id"])
            continue
        first = min(ta, tb)
        if first == inf:
            continue
        half_sec = edge_cost_m(e, open_edges, door_factor) / 2 / speed_mps
        if t - first >= half_sec:
            smoky.add(e["id"])
    return smoky
