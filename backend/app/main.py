import asyncio
import base64
import os
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.data_loader import DATA_DIR, load_building
from app.photos import load_photos
from app.routing import find_route
from app.state import EmergencyState
from app.ws import ConnectionManager

app = FastAPI(title="SafeExit API", version="0.1.0")

# 서버가 켜질 때 한 번만 읽어서 메모리에 보관
building = load_building()
photos = load_photos(building, DATA_DIR)   # 길찾기 현장 사진 목록 (사진을 넣으면 서버를 다시 켠다)
state = EmergencyState()
manager = ConnectionManager()


# 관리자 토큰: 환경 변수 SAFEEXIT_ADMIN_TOKEN 에 넣어 두면 /event/* 에 필요해진다.
# 비워 두면(개발·테스트) 검사하지 않는다.
ADMIN_TOKEN = os.environ.get("SAFEEXIT_ADMIN_TOKEN", "")


def require_admin(x_admin_token: str | None = Header(default=None)):
    """요청 헤더 X-Admin-Token 이 맞는지 확인한다."""
    if ADMIN_TOKEN and x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="관리자 토큰이 필요합니다")


# ---------- 요청 바디 모양 정의 ----------
class BlockRequest(BaseModel):
    edge_id: str


class FireRequest(BaseModel):
    node_id: str
    block_edges: list[str] = []


class ScanRequest(BaseModel):
    token: str


class HelpRequest(BaseModel):
    node_id: str
    reason: Literal["trapped", "smoke"] = "trapped"   # trapped: 출구로 갈 길이 없음 / smoke: 연기 때문에 이동 못 함
    sound: bool = False                               # '여기 있어요' 소리를 내고 있는지


class HelpCancel(BaseModel):
    node_id: str


class SpreadRequest(BaseModel):
    on: bool = True
    speed_mps: float = Field(default=0.5, gt=0, le=5)      # 연기가 퍼지는 속도 (m/s)
    time_scale: float = Field(default=1.0, gt=0, le=60)    # 1 = 실제 시간, 5 = 5배 빠르게
    door_factor: float = Field(default=4.0, ge=1, le=20)   # 문을 지날 때 몇 배 느려지는지
    fire_speed_mps: float = Field(default=0.1, ge=0, le=5) # 불이 번지는 속도 (m/s, 0 = 불은 안 번지고 연기만)


class SpreadStep(BaseModel):
    seconds: float = Field(default=10, gt=0, le=600)       # 시뮬레이션 시계를 몇 초 앞으로 돌릴지


class DetectionRequest(BaseModel):
    camera_id: str
    kind: Literal["fire", "smoke"] = "fire"
    confidence: float = Field(ge=0, le=1)
    auto: bool = True                                      # True: 바로 화재로 등록 / False: 관제실 확인을 기다림
    image_b64: str | None = Field(default=None, max_length=600_000)   # 감지한 장면 (JPEG, base64)


# ---------- 공통 함수 ----------
def check_node(node_id: str):
    if node_id not in building["nodes"]:
        raise HTTPException(status_code=404, detail=f"노드 {node_id} 없음")


def check_edge(edge_id: str):
    if edge_id not in building["edges"]:
        raise HTTPException(status_code=404, detail=f"엣지 {edge_id} 없음")


def route_for(node_id: str, to: str | None = None) -> dict:
    """이 위치에 있는 사람 기준 경로.
    불난 '방' 안에 있는 사람은 그 불 때문에 막힌 통로(자기 방 문, 문 앞 복도)로도 빠져나가게 하고,
    at_fire 로 표시한다 (화면: '바로 나가면서 문 닫기').
    복도에서 난 불은 예외 없이 모두에게 막힘 (불길 속 통로로 보내지 않기 위해)."""
    in_burning_room = building["nodes"][node_id]["type"] == "room" and state.is_fire_at(node_id)
    blocked = state.blocked_for(node_id) if in_burning_room else state.all_blocked()
    route = find_route(building, node_id, blocked, to)
    route["at_fire"] = in_burning_room
    return route


def route_message(node_id: str) -> dict:
    """WebSocket 으로 보낼 메시지: 현재 상황 + 이 노드에서의 경로"""
    return {
        "type": "route_update",
        "state": state.to_dict(),
        "route": route_for(node_id),
    }


async def notify_all():
    await manager.broadcast(route_message)


def make_summary() -> dict:
    """관리자·구조대용 한눈에 보기: 화재 위치, 막힌 통로, 출구별 대피 가능 위치, 고립 위치"""
    nodes, trapped = [], []
    exits = {n["id"]: [] for n in building["nodes"].values() if n["type"] == "exit"}

    for n in building["nodes"].values():
        if n["type"] == "exit":
            continue
        r = route_for(n["id"])
        nodes.append({
            "id": n["id"],
            "name": n["name"],
            "floor": n.get("floor", "2F"),
            "type": n["type"],
            "reachable": r["reachable"],
            "exit": r.get("exit"),
            "distance_m": r["distance_m"],
        })
        if r["reachable"]:
            exits[r["exit"]].append(n["id"])
        else:
            trapped.append(n["id"])   # 출구로 갈 수 없음 → 구조 우선

    return {
        "emergency": state.to_dict()["emergency"],
        "fires": [
            {"node_id": f["node_id"], "name": building["nodes"][f["node_id"]]["name"], "time": f["time"]}
            for f in state.fires
        ],
        # 불이 번져서 붙은 곳 (먼저 붙은 순서, sim_t = 시뮬레이션 시계로 몇 초에 붙었는지)
        "fire_spread": [
            {"node_id": n, "name": building["nodes"][n]["name"], "sim_t": round(t, 1)}
            for n, t in sorted(state.fire_arrival.items(), key=lambda x: x[1])
        ],
        "blocked_edges": sorted(state.all_blocked()),
        "smoke_edges": sorted(state.smoke_only()),
        "spread": state.to_dict()["spread"],
        "nodes": nodes,
        "trapped": trapped,
        "exits": [
            {"id": e, "name": building["nodes"][e]["name"], "reachable_from": sorted(src)}
            for e, src in exits.items()
        ],
        # 폰에서 보낸 구조 요청 (먼저 요청한 순서)
        "help": [
            {**h, "name": building["nodes"][h["node_id"]]["name"],
             "floor": building["nodes"][h["node_id"]].get("floor", "2F")}
            for h in sorted(state.help_requests.values(), key=lambda h: h["time"])
        ],
    }


# ---------- 조회 ----------
@app.get("/")
def health():
    return {
        "status": "ok",
        "message": "SafeExit 서버 OK",
        "dataset": building["dataset"],
        "node_count": len(building["nodes"]),
        "edge_count": len(building["edges"]),
        "ws_clients": len(manager.clients),
    }


@app.get("/nodes")
def list_nodes():
    return list(building["nodes"].values())


@app.get("/nodes/{node_id}")
def get_node(node_id: str):
    check_node(node_id)
    return building["nodes"][node_id]


@app.get("/edges")
def list_edges():
    return list(building["edges"].values())


@app.get("/route/{node_id}")
def get_route(node_id: str, to: str | None = None):
    """출구까지 경로. ?to=P5 를 붙이면 길찾기 모드(그 목적지까지)."""
    check_node(node_id)
    if to:
        check_node(to)
    return route_for(node_id, to)


@app.post("/scan")
def scan_qr(req: ScanRequest):
    qr = building["qr_by_token"].get(req.token)
    if qr is None:
        raise HTTPException(status_code=404, detail="등록되지 않은 QR 코드입니다")
    node_id = qr["node_id"]
    return {
        "qr_id": qr["id"],
        "node": building["nodes"][node_id],
        "viewer_heading_deg": qr["viewer_heading_deg"],
        "route": route_for(node_id),
        "state": state.to_dict(),
    }


@app.get("/state")
def get_state():
    return state.to_dict()


@app.get("/summary")
def get_summary():
    """관리자·구조대용 요약 (화재 위치, 막힌 통로, 출구 상태, 고립 위치)"""
    return make_summary()


# ---------- 관리자 이벤트 (바뀌면 모두에게 알림, 관리자 토큰 필요) ----------
@app.post("/event/block", dependencies=[Depends(require_admin)])
async def block_edge(req: BlockRequest):
    check_edge(req.edge_id)
    state.block(req.edge_id)
    state.update_smoke(building)
    await notify_all()
    return state.to_dict()


@app.post("/event/unblock", dependencies=[Depends(require_admin)])
async def unblock_edge(req: BlockRequest):
    check_edge(req.edge_id)
    state.unblock(req.edge_id)
    state.update_smoke(building)
    await notify_all()
    return state.to_dict()


@app.post("/event/fire", dependencies=[Depends(require_admin)])
async def report_fire(req: FireRequest):
    check_node(req.node_id)
    for edge_id in req.block_edges:
        check_edge(edge_id)
    state.add_fire(req.node_id, req.block_edges)
    state.update_smoke(building)
    await notify_all()
    return state.to_dict()


@app.post("/event/reset", dependencies=[Depends(require_admin)])
async def reset():
    stop_spread_task()
    state.reset()
    await notify_all()
    return state.to_dict()


# ---------- AI 화재 감지 (5단계, 관리자 토큰 필요) ----------
# tools/fire_detect.py 가 영상에서 불을 찾으면 여기로 알린다. 가상 CCTV 데모이고 실제 CCTV 연동은 아니다.
def get_detection_or_404(detection_id: str) -> dict:
    d = state.find_detection(detection_id)
    if d is None:
        raise HTTPException(status_code=404, detail="없는 감지 기록입니다 (리셋됐을 수 있음)")
    return d


@app.get("/cameras")
def list_cameras():
    return list(building["cameras"].values())


@app.post("/event/detection", dependencies=[Depends(require_admin)])
async def report_detection(req: DetectionRequest):
    camera = building["cameras"].get(req.camera_id)
    if camera is None:
        known = ", ".join(building["cameras"]) or "없음 (SAFEEXIT_DATA=kh/2F 로 켰는지 확인)"
        raise HTTPException(status_code=404, detail=f"카메라 {req.camera_id} 없음. 쓸 수 있는 카메라: {known}")
    image = None
    if req.image_b64:
        try:
            image = base64.b64decode(req.image_b64, validate=True)
        except ValueError:   # base64 가 아닌 글자가 섞임
            image = b""
        if not image.startswith(b"\xff\xd8"):
            raise HTTPException(status_code=422, detail="image_b64 는 JPEG 사진이어야 합니다")
    d = state.add_detection(camera, req.kind, req.confidence, image)
    if req.auto:
        state.confirm_detection(d, camera["block_edges"])
        state.update_smoke(building)
    await notify_all()
    return d


@app.post("/event/detection/{detection_id}/confirm", dependencies=[Depends(require_admin)])
async def confirm_detection(detection_id: str):
    """관제실이 '화재로 확정'을 눌렀을 때"""
    d = get_detection_or_404(detection_id)
    if d["status"] == "dismissed":
        raise HTTPException(status_code=409, detail="이미 오탐으로 처리한 감지입니다")
    state.confirm_detection(d, building["cameras"][d["camera_id"]]["block_edges"])
    state.update_smoke(building)
    await notify_all()
    return d


@app.post("/event/detection/{detection_id}/dismiss", dependencies=[Depends(require_admin)])
async def dismiss_detection(detection_id: str):
    """관제실이 '오탐'을 눌렀을 때. 이 감지로 등록된 화재도 취소한다"""
    d = get_detection_or_404(detection_id)
    state.dismiss_detection(d)
    if not state.fires:
        stop_spread_task()
    state.update_smoke(building)
    await notify_all()
    return d


@app.get("/event/detection/{detection_id}/image", dependencies=[Depends(require_admin)])
def detection_image(detection_id: str):
    """감지한 장면 사진. 서버 주소가 인터넷에 열려 있을 수 있어 관리자만 볼 수 있다"""
    get_detection_or_404(detection_id)
    image = state.detection_images.get(detection_id)
    if image is None:
        raise HTTPException(status_code=404, detail="사진이 없습니다")
    return Response(content=image, media_type="image/jpeg")


# ---------- 연기 확산 + 불 번짐 시뮬레이션 (3·4단계, 관리자 토큰 필요) ----------
SPREAD_TICK_S = 1.0      # 실제 시간으로 몇 초마다 한 번 계산할지
spread_task: asyncio.Task | None = None


async def spread_loop():
    """확산이 켜져 있는 동안 1초마다 시계를 돌리고, 막힌 통로나 불꽃 자리가 바뀌면 모두에게 알린다"""
    while state.spread_on:
        await asyncio.sleep(SPREAD_TICK_S)
        if not state.spread_on:
            break
        if state.advance(building, SPREAD_TICK_S * state.time_scale):
            await notify_all()


def stop_spread_task():
    global spread_task
    state.spread_on = False
    if spread_task is not None:
        spread_task.cancel()
        spread_task = None


@app.post("/event/spread", dependencies=[Depends(require_admin)])
async def set_spread(req: SpreadRequest):
    """연기 확산과 불 번짐 켜기/끄기. 끄면 연기와 불은 그 자리에 멈춘다 (리셋하면 사라짐)"""
    global spread_task
    state.speed_mps, state.time_scale, state.door_factor = req.speed_mps, req.time_scale, req.door_factor
    state.fire_speed_mps = req.fire_speed_mps
    if req.on:
        state.spread_on = True
        if spread_task is None or spread_task.done():
            spread_task = asyncio.create_task(spread_loop())
    else:
        stop_spread_task()
    state.update_smoke(building)   # 속도를 바꿨을 수 있으니 다시 계산
    await notify_all()
    return state.to_dict()


@app.post("/event/spread/step", dependencies=[Depends(require_admin)])
async def step_spread(req: SpreadStep):
    """시뮬레이션 시계를 직접 앞으로 돌린다 (데모에서 '10초 뒤' 보기, 테스트용)"""
    state.advance(building, req.seconds)
    await notify_all()
    return state.to_dict()


# ---------- 구조 요청 (대피자 폰 → 관제실) ----------
# 관리자 토큰 없이 누구나 보낼 수 있어야 한다 (고립된 사람의 폰). 위치 id 가 맞는지만 확인한다.
@app.post("/help")
async def request_help(req: HelpRequest):
    check_node(req.node_id)
    state.add_help(req.node_id, req.reason, req.sound)
    await notify_all()   # 관제 화면이 요약을 바로 다시 받도록
    return {"ok": True, "help": state.help_requests[req.node_id]}


@app.post("/help/cancel")
async def cancel_help(req: HelpCancel):
    check_node(req.node_id)
    state.cancel_help(req.node_id)
    await notify_all()
    return {"ok": True}


# ---------- WebSocket ----------
@app.websocket("/ws/{node_id}")
async def websocket_endpoint(ws: WebSocket, node_id: str):
    if node_id not in building["nodes"]:
        await ws.close(code=4404)
        return
    await manager.connect(ws, node_id)
    await ws.send_json(route_message(node_id))  # 접속하자마자 현재 경로 1회 전송
    try:
        while True:
            await ws.receive_text()  # 연결 유지용 (클라이언트 메시지는 지금은 무시)
    except WebSocketDisconnect:
        manager.disconnect(ws)


# ---------- 건물 전체 데이터 ----------
def with_polyline(edge: dict) -> dict:
    """통로의 꺾이는 점까지 포함한 좌표를 [x1, y1, x2, y2, ...] 한 줄로 펼쳐서 붙인다.
    (Unity JsonUtility 는 [[x, y], ...] 같은 2중 배열을 못 읽기 때문)"""
    nodes = building["nodes"]
    points = [nodes[edge["from"]]["pos_m"], *edge.get("waypoints_m", []), nodes[edge["to"]]["pos_m"]]
    return {**edge, "polyline_flat": [v for p in points for v in p]}


@app.get("/building")
def get_building():
    """뷰어·Unity 가 처음 켜질 때 한 번 받아 가는 건물 전체 데이터"""
    qr_codes = [
        {k: v for k, v in qr.items() if k not in ("token", "url")}
        for qr in building["qr_by_token"].values()
    ]
    floors = sorted({(n["level"], n["floor"]) for n in building["nodes"].values()})
    return {
        "building_id": building["dataset"].split("/")[0],
        "floor_id": ",".join(f for _, f in floors),
        "floors": [f for _, f in floors],
        "nodes": list(building["nodes"].values()),
        "edges": [with_polyline(e) for e in building["edges"].values()],
        "exits": [n["id"] for n in building["nodes"].values() if n["type"] == "exit"],
        "qr_codes": qr_codes,
        "scenarios": building["scenarios"],   # 관리자 화재 시나리오 버튼
        "rooms": building["rooms"],           # 방 배치 (Unity 3D 용)
        "photos": photos,                     # 길찾기 현장 사진 (폰 화면용)
        "assembly": building["assembly"],     # 건물 밖 집결지 (폰 대피 완료 화면용)
    }


# ---------- 모바일 뷰어 화면 ----------
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
app.mount("/app", StaticFiles(directory=FRONTEND_DIR, html=True), name="app")


# ---------- 파노라마 ----------
import json

# 지금 쓰는 데이터 폴더의 panoramas.json (없으면 파노라마 없이 동작)
PANO_DIR = DATA_DIR
PANO_JSON = PANO_DIR / "panoramas.json"
panoramas = (
    {p["node_id"]: p for p in json.loads(PANO_JSON.read_text(encoding="utf-8"))}
    if PANO_JSON.exists() else {}
)


@app.get("/panorama/{node_id}")
def get_panorama(node_id: str):
    """노드의 360° 사진 정보 (이미지 주소, 북쪽 방향, 핫스팟)"""
    check_node(node_id)
    pano = panoramas.get(node_id)
    if pano is None:
        raise HTTPException(status_code=404, detail=f"{node_id} 에는 파노라마가 없습니다")
    return {**pano, "url": f"/pano/{Path(pano['file']).name}"}


if (PANO_DIR / "panoramas").is_dir():
    app.mount("/pano", StaticFiles(directory=PANO_DIR / "panoramas"), name="pano")


# ---------- 길찾기 현장 사진 ----------
if (DATA_DIR / "photos").is_dir():
    app.mount("/photo", StaticFiles(directory=DATA_DIR / "photos"), name="photo")
