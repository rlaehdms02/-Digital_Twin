from datetime import datetime

from app import spread


class EmergencyState:
    """화재·차단 같은 '지금 이 순간'의 상황. 서버 메모리에 보관한다."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.blocked_edges: set[str] = set()
        self.fires: list[dict] = []
        self.help_requests: dict[str, dict] = {}   # 위치 id → 구조 요청 (폰에서 보냄)
        # 연기 확산 시뮬레이션 (3단계)
        self.sim_t: float = 0.0                    # 시뮬레이션 시계 (초). 확산이 켜져 있을 때만 흐른다
        self.spread_on: bool = False
        self.speed_mps: float = spread.DEFAULT_SPEED_MPS
        self.door_factor: float = spread.DEFAULT_DOOR_FACTOR
        self.time_scale: float = 1.0               # 1 = 실제 시간, 5 = 5배 빠르게 (데모용)
        self.smoke_edges: set[str] = set()         # 연기로 막힌 통로 (불·관리자가 막은 통로와 겹칠 수 있음)
        self.smoke_nodes: set[str] = set()         # 연기가 도착한 위치

    def block(self, edge_id: str):
        self.blocked_edges.add(edge_id)

    def unblock(self, edge_id: str):
        self.blocked_edges.discard(edge_id)

    def add_fire(self, node_id: str, block_edges: list[str]):
        self.fires.append({
            "node_id": node_id,
            "block_edges": block_edges,
            "time": datetime.now().isoformat(timespec="seconds"),
            "sim_t": self.sim_t,                   # 연기 확산 계산용: 시뮬레이션 시계 기준 불난 시각
        })
        for edge_id in block_edges:
            self.block(edge_id)

    def all_blocked(self) -> set[str]:
        """경로 계산에 쓰는 막힌 통로 = 불·관리자가 막은 통로 + 연기로 막힌 통로"""
        return self.blocked_edges | self.smoke_edges

    # ---------- 연기 확산 ----------
    def update_smoke(self, building: dict) -> bool:
        """지금 시뮬레이션 시각 기준으로 연기 위치를 다시 계산한다. 막힌 통로가 바뀌었으면 True"""
        if not self.fires:
            changed = bool(self.smoke_edges)
            self.smoke_edges, self.smoke_nodes = set(), set()
            return changed
        sources: dict[str, float] = {}
        for f in self.fires:
            sources[f["node_id"]] = min(sources.get(f["node_id"], f["sim_t"]), f["sim_t"])
        arrival = spread.smoke_arrival(building, sources, self.speed_mps, self.door_factor, self.blocked_edges)
        edges = spread.smoke_edges_at(building, arrival, self.sim_t, self.speed_mps, self.door_factor, self.blocked_edges)
        self.smoke_nodes = {n for n, t in arrival.items() if t <= self.sim_t}
        changed = edges != self.smoke_edges
        self.smoke_edges = edges
        return changed

    def smoke_only(self) -> set[str]:
        """화면 표시용: 연기 때문에 '새로' 막힌 통로 (불·관리자가 이미 막은 통로는 뺀다)"""
        return self.smoke_edges - self.blocked_edges

    def advance(self, building: dict, seconds: float) -> bool:
        """시뮬레이션 시계를 seconds 초 앞으로 돌리고 연기를 다시 계산한다"""
        self.sim_t += seconds
        return self.update_smoke(building)

    def blocked_for(self, node_id: str) -> set[str]:
        """이 위치에 있는 사람 기준으로 막힌 통로.
        불난 바로 그 자리(예: 불난 방 안)에 있는 사람은 그 불 때문에 막힌 통로로도 빠져나갈 수 있다.
        (막혔다고 그 자리에 머무는 게 더 위험하기 때문. 방 안 화재에만 쓴다 → main.route_for)"""
        escape = {e for f in self.fires if f["node_id"] == node_id for e in f["block_edges"]}
        return (self.blocked_edges - escape) | self.smoke_edges   # 연기로 막힌 통로는 예외 없음

    def add_help(self, node_id: str, reason: str, sound: bool = False):
        """구조 요청: 같은 위치에서 다시 보내면 내용만 바꾸고 처음 요청 시각은 유지한다."""
        now = datetime.now().isoformat(timespec="seconds")
        old = self.help_requests.get(node_id)
        self.help_requests[node_id] = {
            "node_id": node_id,
            "reason": reason,
            "sound": sound,
            "time": old["time"] if old else now,
            "updated": now,
            "count": (old["count"] + 1) if old else 1,   # 같은 위치에서 몇 번 보냈는지 (폰 여러 대 포함)
        }

    def cancel_help(self, node_id: str):
        self.help_requests.pop(node_id, None)

    def is_fire_at(self, node_id: str) -> bool:
        return any(f["node_id"] == node_id for f in self.fires)

    def to_dict(self) -> dict:
        return {
            "blocked_edges": sorted(self.all_blocked()),   # 불·관리자 차단 + 연기 (화면은 이것만 봐도 된다)
            "smoke_edges": sorted(self.smoke_only()),      # 그중 연기 때문에 새로 막힌 통로 (회색으로 그릴 때)
            "smoke_nodes": sorted(self.smoke_nodes),
            "fires": self.fires,
            "emergency": bool(self.fires or self.all_blocked()),
            "spread": {
                "on": self.spread_on,
                "sim_t": round(self.sim_t, 1),
                "speed_mps": self.speed_mps,
                "time_scale": self.time_scale,
            },
        }
