import pytest
from fastapi.testclient import TestClient

from app.main import app, state

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_state():
    """테스트마다 상황을 평상시로 초기화한다."""
    state.reset()
    yield
    state.reset()


# ---------- 기본 조회 ----------
def test_health():
    res = client.get("/")
    assert res.status_code == 200
    assert res.json()["node_count"] == 6


def test_unknown_node_is_404():
    assert client.get("/nodes/P9").status_code == 404
    assert client.get("/route/P9").status_code == 404


# ---------- 시나리오 ----------
def test_normal_route():
    route = client.get("/route/P1").json()
    assert route["path"] == ["P1", "P2", "P3", "P4", "Exit_A"]
    assert route["distance_m"] == 36.0


def test_scenario1_fire_near_p2():
    client.post("/event/fire", json={"node_id": "P2", "block_edges": ["E_P2_P3"]})
    route = client.get("/route/P1").json()
    assert route["path"] == ["P1", "P5", "P3", "P4", "Exit_A"]


def test_scenario2_fire_near_p5():
    client.post("/event/fire", json={"node_id": "P5", "block_edges": ["E_P5_P3"]})
    route = client.get("/route/P1").json()
    assert route["path"] == ["P1", "P2", "P3", "P4", "Exit_A"]


def test_scenario3_exit_blocked():
    client.post("/event/block", json={"edge_id": "E_P4_EXIT"})
    route = client.get("/route/P1").json()
    assert route["reachable"] is False


def test_reset_restores_normal_route():
    client.post("/event/block", json={"edge_id": "E_P2_P3"})
    client.post("/event/reset")
    assert client.get("/route/P1").json()["path"][1] == "P2"


def test_block_unknown_edge_is_404():
    assert client.post("/event/block", json={"edge_id": "NOPE"}).status_code == 404


# ---------- WebSocket ----------
def test_websocket_receives_new_route_on_fire():
    with client.websocket_connect("/ws/P1") as ws:
        first = ws.receive_json()
        assert first["route"]["path"][1] == "P2"

        client.post("/event/fire", json={"node_id": "P2", "block_edges": ["E_P2_P3"]})

        update = ws.receive_json()
        assert update["type"] == "route_update"
        assert update["route"]["path"] == ["P1", "P5", "P3", "P4", "Exit_A"]
        assert update["state"]["emergency"] is True

# ---------- QR 스캔 ----------
def test_scan_known_token():
    res = client.post("/scan", json={"token": "k7Qp2a"})
    assert res.status_code == 200
    body = res.json()
    assert body["node"]["id"] == "P1"
    assert body["route"]["path"][0] == "P1"


def test_scan_reflects_current_fire():
    client.post("/event/fire", json={"node_id": "P2", "block_edges": ["E_P2_P3"]})
    body = client.post("/scan", json={"token": "k7Qp2a"}).json()
    assert body["route"]["path"] == ["P1", "P5", "P3", "P4", "Exit_A"]
    assert body["state"]["emergency"] is True


def test_scan_unknown_token_is_404():
    assert client.post("/scan", json={"token": "nope"}).status_code == 404


# ---------- 안내 문장 ----------
def texts(route):
    return [step["text"] for step in route["instructions"]]


def test_instructions_normal():
    route = client.get("/route/P1").json()
    assert texts(route) == [
        "직진 24m 후 좌회전",
        "직진 8m 후 우회전",
        "직진 4m 후 출구 도착",
    ]


def test_instructions_detour_when_p2_fire():
    client.post("/event/fire", json={"node_id": "P2", "block_edges": ["E_P2_P3"]})
    route = client.get("/route/P1").json()
    assert texts(route) == [
        "직진 8m 후 좌회전",
        "직진 24m 후 좌회전",
        "직진 16m 후 우회전",
        "직진 4m 후 출구 도착",
    ]


def test_instructions_total_distance_matches_route():
    route = client.get("/route/P1").json()
    total = sum(step["distance_m"] for step in route["instructions"])
    assert total == route["distance_m"]


def test_instructions_at_exit():
    route = client.get("/route/Exit_A").json()
    assert texts(route) == ["출구에 도착했습니다"]


def test_no_instructions_when_unreachable():
    client.post("/event/block", json={"edge_id": "E_P4_EXIT"})
    assert client.get("/route/P1").json()["instructions"] == []


# ---------- 건물 전체 데이터 ----------
def test_building_contains_everything():
    body = client.get("/building").json()
    assert len(body["nodes"]) == 6
    assert len(body["edges"]) == 6
    assert body["exits"] == ["Exit_A"]
    assert len(body["qr_codes"]) == 5


def test_building_hides_qr_tokens():
    body = client.get("/building").json()
    for qr in body["qr_codes"]:
        assert "token" not in qr
        assert "url" not in qr


# ---------- 파노라마 ----------
def test_panorama_info():
    body = client.get("/panorama/P1").json()
    assert body["node_id"] == "P1"
    assert body["url"] == "/pano/P1.jpg"
    edge_ids = {h["edge_id"] for h in body["hotspots"]}
    assert {"E_P1_P2", "E_P1_P5"} <= edge_ids


def test_panorama_image_is_served():
    res = client.get("/pano/P1.jpg")
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/jpeg"


def test_exit_has_no_panorama():
    assert client.get("/panorama/Exit_A").status_code == 404


# ---------- 꺾인 통로 좌표 ----------
def test_building_edges_have_flat_polyline():
    edges = {e["id"]: e for e in client.get("/building").json()["edges"]}
    assert edges["E_P1_P2"]["polyline_flat"] == [2.0, 10.0, 14.0, 10.0]
    # P1 → (2, 2) 꺾임 → P5
    assert edges["E_P1_P5"]["polyline_flat"] == [2.0, 10.0, 2.0, 2.0, 14.0, 2.0]


# ---------- 출발 방향 ----------
def test_start_bearing_normal_route_goes_east():
    # P1 → P2 는 도면 오른쪽(동쪽, 90도)
    assert client.get("/route/P1").json()["start_bearing_deg"] == 90


def test_start_bearing_detour_goes_south():
    # P2 근처 화재 → P1 에서 남쪽(180도) P5 방향으로 출발
    client.post("/event/fire", json={"node_id": "P2", "block_edges": ["E_P2_P3"]})
    assert client.get("/route/P1").json()["start_bearing_deg"] == 180


# ---------- 길찾기 모드 (목적지 지정) ----------
def test_route_to_destination():
    route = client.get("/route/P1?to=P5").json()
    assert route["path"] == ["P1", "P5"]
    assert route["goal"] == "P5"
    assert texts(route) == ["직진 8m 후 좌회전", "직진 12m 후 목적지 도착"]


def test_route_to_unknown_destination_is_404():
    assert client.get("/route/P1?to=NOPE").status_code == 404


def test_route_without_destination_still_goes_to_exit():
    route = client.get("/route/P1").json()
    assert route["path"][-1] == "Exit_A"
    assert route["goal"] is None
