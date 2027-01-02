from datetime import datetime
from uuid import uuid4

from app import fire_spread, spread


class EmergencyState:
    """화재·차단 같은 '지금 이 순간'의 상황. 서버 메모리에 보관한다."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.blocked_edges: set[str] = set()
        self.fires: list[dict] = []
        self.help_requests: dict[str, dict] = {}   # 위치 id → 구조 요청 (폰에서 보냄)
        # AI 화재 감지 (5단계): 가상 CCTV 영상에서 불을 찾은 기록. 사진은 관리자만 볼 수 있어 따로 둔다
        self.detections: list[dict] = []
        self.detection_images: dict[str, bytes] = {}
        # 연기 확산 시뮬레이션 (3단계)
        self.sim_t: float = 0.0                    # 시뮬레이션 시계 (초). 확산이 켜져 있을 때만 흐른다
        self.spread_on: bool = False
        self.speed_mps: float = spread.DEFAULT_SPEED_MPS
        self.door_factor: float = spread.DEFAULT_DOOR_FACTOR
        self.time_scale: float = 1.0               # 1 = 실제 시간, 5 = 5배 빠르게 (데모용)
        self.smoke_edges: set[str] = set()         # 연기로 막힌 통로 (불·관리자가 막은 통로와 겹칠 수 있음)
        self.smoke_nodes: set[str] = set()         # 연기가 도착한 위치
        # 불 번짐 (4단계): 연기와 같은 시계로 움직이지만 훨씬 느리다
        self.fire_speed_mps: float = fire_spread.DEFAULT_FIRE_SPEED_MPS
        self.fire_arrival: dict[str, float] = {}   # 불이 '번져서' 붙은 위치 → 붙은 시각(초). 처음 불난 곳은 빼고
        self.fire_edges: set[str] = set()          # 번진 불로 막힌 통로
        self.fire_points: list[dict] = []          # 3D 화면에 불꽃을 그릴 자리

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

    # ---------- AI 화재 감지 ----------
    def find_detection(self, detection_id: str) -> dict | None:
        return next((d for d in self.detections if d["id"] == detection_id), None)

    def add_detection(self, camera: dict, kind: str, confidence: float, image: bytes | None) -> dict:
        """감지 기록을 남긴다. 같은 카메라의 감지가 아직 처리 중이면 새로 만들지 않고 확률·사진만 갱신한다"""
        d = next((d for d in self.detections
                  if d["camera_id"] == camera["id"] and d["status"] != "dismissed"), None)
        if d is None:
            d = {
                "id": uuid4().hex[:12],
                "camera_id": camera["id"],
                "camera_name": camera["name"],
                "node_id": camera["node_id"],
                "status": "pending",               # pending(확인 대기) → confirmed(화재 등록) / dismissed(오탐)
                "time": datetime.now().isoformat(timespec="seconds"),
            }
            self.detections.append(d)
        d["kind"], d["confidence"] = kind, round(confidence, 3)
        if image:
            self.detection_images[d["id"]] = image
        return d

    def confirm_detection(self, d: dict, block_edges: list[str]):
        """감지를 화재로 등록한다. 그 위치에 이미 불이 있으면 화재를 또 만들지 않는다"""
        if d["status"] == "confirmed":
            return
        d["status"] = "confirmed"
        if not self.is_fire_at(d["node_id"]):
            # 이 감지 때문에 '새로' 막은 통로를 기억해 둔다 → 오탐 취소 때 관리자가 막아 둔 통로는 건드리지 않게
            new_edges = [e for e in block_edges if e not in self.blocked_edges]
            self.add_fire(d["node_id"], block_edges)
            self.fires[-1].update(detection_id=d["id"], new_edges=new_edges)

    def dismiss_detection(self, d: dict):
        """오탐 처리. 이 감지로 등록한 화재가 있으면 취소하고, 그 화재만 막던 통로를 다시 연다"""
        d["status"] = "dismissed"
        fire = next((f for f in self.fires if f.get("detection_id") == d["id"]), None)
        if fire is None:
            return
        self.fires.remove(fire)
        still = {e for f in self.fires for e in f["block_edges"]}
        for edge_id in fire["new_edges"]:
            if edge_id not in still:
                self.unblock(edge_id)
        if not self.fires:
            self.sim_t = 0.0                       # 불이 하나도 없으면 확산 시계도 처음으로

    def all_blocked(self) -> set[str]:
        """경로 계산에 쓰는 막힌 통로 = 불·관리자가 막은 통로 + 연기로 막힌 통로 + 번진 불로 막힌 통로"""
        return self.blocked_edges | self.smoke_edges | self.fire_edges

    # ---------- 연기 확산 + 불 번짐 ----------
    def update_smoke(self, building: dict) -> bool:
        """지금 시뮬레이션 시각 기준으로 연기와 불의 위치를 다시 계산한다.
        막힌 통로나 불꽃 자리가 바뀌었으면 True (→ 모두에게 다시 보낸다)"""
        if not self.fires:
            changed = bool(self.smoke_edges or self.fire_edges or self.fire_points)
            self.smoke_edges, self.smoke_nodes = set(), set()
            self.fire_arrival, self.fire_edges, self.fire_points = {}, set(), []
            return changed
        sources: dict[str, float] = {}
        for f in self.fires:
            sources[f["node_id"]] = min(sources.get(f["node_id"], f["sim_t"]), f["sim_t"])
        arrival = spread.smoke_arrival(building, sources, self.speed_mps, self.door_factor, self.blocked_edges)
        edges = spread.smoke_edges_at(building, arrival, self.sim_t, self.speed_mps, self.door_factor, self.blocked_edges)
        self.smoke_nodes = {n for n, t in arrival.items() if t <= self.sim_t}
        changed = edges != self.smoke_edges
        self.smoke_edges = edges
        return self.update_fire(building, sources) or changed

    def update_fire(self, building: dict, sources: dict[str, float]) -> bool:
        """불이 어디까지 번졌는지 다시 계산한다. 바뀌었으면 True"""
        arrival = fire_spread.fire_arrival(building, sources, self.fire_speed_mps, self.door_factor, self.blocked_edges)
        edges = fire_spread.fire_edges_at(building, arrival, sources, self.sim_t, self.fire_speed_mps,
                                          self.door_factor, self.blocked_edges)
        points = fire_spread.fire_points_at(building, arrival, sources, self.sim_t, self.fire_speed_mps,
                                            self.door_factor, self.blocked_edges)
        changed = edges != self.fire_edges or points != self.fire_points
        self.fire_arrival = {n: t for n, t in arrival.items() if t <= self.sim_t and n not in sources}
        self.fire_edges, self.fire_points = edges, points
        return changed

    def smoke_only(self) -> set[str]:
        """화면 표시용: 연기 때문에 '새로' 막힌 통로 (불·관리자가 막은 통로와 불이 번진 통로는 뺀다 → 빨강으로 그린다)"""
        return self.smoke_edges - self.blocked_edges - self.fire_edges

    def advance(self, building: dict, seconds: float) -> bool:
        """시뮬레이션 시계를 seconds 초 앞으로 돌리고 연기와 불을 다시 계산한다"""
        self.sim_t += seconds
        return self.update_smoke(building)

    def blocked_for(self, node_id: str) -> set[str]:
        """이 위치에 있는 사람 기준으로 막힌 통로.
        불난 바로 그 자리(예: 불난 방 안)에 있는 사람은 그 불 때문에 막힌 통로로도 빠져나갈 수 있다.
        (막혔다고 그 자리에 머무는 게 더 위험하기 때문. 방 안 화재에만 쓴다 → main.route_for)"""
        escape = {e for f in self.fires if f["node_id"] == node_id for e in f["block_edges"]}
        return (self.blocked_edges - escape) | self.smoke_edges | self.fire_edges   # 연기·번진 불은 예외 없음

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
            "smoke_all_edges": sorted(self.smoke_edges),   # 연기가 찬 통로 전부 (인터넷이 끊긴 폰이 직접 경로를 계산할 때)
            "smoke_nodes": sorted(self.smoke_nodes),
            "fires": self.fires,                           # 처음 불난 곳
            "fire_nodes": sorted(self.fire_arrival),       # 불이 번져서 붙은 위치
            "fire_edges": sorted(self.fire_edges),         # 번진 불로 막힌 통로
            "fire_points": self.fire_points,               # 불꽃을 그릴 자리 [{id, x, y, level}]
            "emergency": bool(self.fires or self.all_blocked()),
            "detections": self.detections,                 # AI 화재 감지 기록 (사진은 빼고)
            "spread": {
                "on": self.spread_on,
                "sim_t": round(self.sim_t, 1),
                "speed_mps": self.speed_mps,
                "time_scale": self.time_scale,
            },
        }
