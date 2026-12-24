from datetime import datetime


class EmergencyState:
    """화재·차단 같은 '지금 이 순간'의 상황. 서버 메모리에 보관한다."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.blocked_edges: set[str] = set()
        self.fires: list[dict] = []
        self.help_requests: dict[str, dict] = {}   # 위치 id → 구조 요청 (폰에서 보냄)

    def block(self, edge_id: str):
        self.blocked_edges.add(edge_id)

    def unblock(self, edge_id: str):
        self.blocked_edges.discard(edge_id)

    def add_fire(self, node_id: str, block_edges: list[str]):
        self.fires.append({
            "node_id": node_id,
            "block_edges": block_edges,
            "time": datetime.now().isoformat(timespec="seconds"),
        })
        for edge_id in block_edges:
            self.block(edge_id)

    def blocked_for(self, node_id: str) -> set[str]:
        """이 위치에 있는 사람 기준으로 막힌 통로.
        불난 바로 그 자리(예: 불난 방 안)에 있는 사람은 그 불 때문에 막힌 통로로도 빠져나갈 수 있다.
        (막혔다고 그 자리에 머무는 게 더 위험하기 때문. 방 안 화재에만 쓴다 → main.route_for)"""
        escape = {e for f in self.fires if f["node_id"] == node_id for e in f["block_edges"]}
        return self.blocked_edges - escape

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
            "blocked_edges": sorted(self.blocked_edges),
            "fires": self.fires,
            "emergency": bool(self.fires or self.blocked_edges),
        }
