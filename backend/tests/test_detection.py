"""AI 화재 감지 (/event/detection): 가상 CCTV 영상에서 불을 찾으면 관제 화면에 화재가 뜬다"""
import base64
import importlib.util
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.data_loader import BUILDINGS_DIR, load_building

building = load_building(BUILDINGS_DIR / "kh/2F")
JPEG = b"\xff\xd8\xff\xe0test"
CAM1 = {"camera_id": "CAM-01", "kind": "fire", "confidence": 0.72}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "building", building)
    main.state.reset()
    yield TestClient(main.app)
    main.stop_spread_task()
    main.state.reset()


def test_cameras_point_to_real_places():
    assert building["cameras"]
    for c in building["cameras"].values():
        assert c["node_id"] in building["nodes"]
        assert c["block_edges"] and set(c["block_edges"]) <= set(building["edges"])


def test_auto_detection_registers_fire(client):
    d = client.post("/event/detection", json=CAM1).json()
    assert d["status"] == "confirmed" and d["node_id"] == "P2"
    s = client.get("/summary").json()
    assert [f["node_id"] for f in s["fires"]] == ["P2"] and "P1" in s["trapped"]
    assert client.get("/state").json()["detections"][0]["camera_name"] == building["cameras"]["CAM-01"]["name"]


def test_websocket_gets_detection(client):
    with client.websocket_connect("/ws/P1") as ws:
        assert ws.receive_json()["state"]["detections"] == []
        client.post("/event/detection", json=CAM1)
        assert ws.receive_json()["state"]["detections"][0]["status"] == "confirmed"


def test_confirm_mode_waits_for_button(client):
    d = client.post("/event/detection", json={**CAM1, "auto": False}).json()
    assert d["status"] == "pending"
    assert client.get("/state").json()["emergency"] is False
    client.post(f"/event/detection/{d['id']}/confirm")
    assert [f["node_id"] for f in client.get("/state").json()["fires"]] == ["P2"]


def test_repeat_from_same_camera_is_one_fire(client):
    first = client.post("/event/detection", json=CAM1).json()
    again = client.post("/event/detection", json={**CAM1, "confidence": 0.9}).json()
    st = client.get("/state").json()
    assert again["id"] == first["id"] and len(st["detections"]) == 1 and len(st["fires"]) == 1
    assert st["detections"][0]["confidence"] == 0.9


def test_dismiss_cancels_the_fire(client):
    d = client.post("/event/detection", json=CAM1).json()
    client.post("/event/spread/step", json={"seconds": 60})
    client.post(f"/event/detection/{d['id']}/dismiss")
    st = client.get("/state").json()
    assert st["emergency"] is False and st["fires"] == [] and st["spread"]["sim_t"] == 0
    assert client.post(f"/event/detection/{d['id']}/confirm").status_code == 409
    assert client.post("/event/detection", json=CAM1).json()["id"] != d["id"]   # 다음 감지는 새 기록


def test_dismiss_keeps_other_fire_and_blocks(client):
    client.post("/event/block", json={"edge_id": "E_JD_P1"})                    # 관리자가 막은 통로
    client.post("/event/fire", json=building["scenarios"][1]["fires"][0])       # 다른 곳의 불
    d = client.post("/event/detection", json={**CAM1, "camera_id": "CAM-03"}).json()
    assert "E_RD_JD" in client.get("/state").json()["blocked_edges"]
    client.post(f"/event/detection/{d['id']}/dismiss")
    st = client.get("/state").json()
    assert [f["node_id"] for f in st["fires"]] == ["P5"]
    assert st["blocked_edges"] == ["E_JD_P1", "E_P5_P3"]


def test_dismiss_does_not_cancel_fire_entered_by_admin(client):
    client.post("/event/fire", json=building["scenarios"][0]["fires"][0])
    d = client.post("/event/detection", json=CAM1).json()
    assert len(client.get("/state").json()["fires"]) == 1
    client.post(f"/event/detection/{d['id']}/dismiss")
    assert len(client.get("/state").json()["fires"]) == 1


def test_image_only_for_admin(client, monkeypatch):
    body = {**CAM1, "image_b64": base64.b64encode(JPEG).decode()}
    d = client.post("/event/detection", json=body).json()
    assert "image" not in str(client.get("/state").json()["detections"])
    url = f"/event/detection/{d['id']}/image"
    assert client.get(url).content == JPEG
    monkeypatch.setattr(main, "ADMIN_TOKEN", "secret")
    assert client.get(url).status_code == 401
    assert client.post("/event/detection", json=CAM1).status_code == 401
    assert client.post(f"/event/detection/{d['id']}/dismiss").status_code == 401
    assert client.get(url, headers={"X-Admin-Token": "secret"}).status_code == 200


def test_bad_requests(client):
    r = client.post("/event/detection", json={**CAM1, "camera_id": "NOPE"})
    assert r.status_code == 404 and "CAM-01" in r.json()["detail"]
    assert client.post("/event/detection", json={**CAM1, "confidence": 1.5}).status_code == 422
    assert client.post("/event/detection", json={**CAM1, "image_b64": "가나다"}).status_code == 422
    assert client.post("/event/detection", json={**CAM1, "image_b64": "aGVsbG8="}).status_code == 422
    assert client.post("/event/detection/none/confirm").status_code == 404


def test_reset_clears_detections(client):
    client.post("/event/detection", json=CAM1)
    client.post("/event/reset")
    assert client.get("/state").json()["detections"] == [] and main.state.detection_images == {}


# ---------- 감지 도구 (tools/fire_detect.py): 모델 파일 없이 판단 부분만 ----------
@pytest.fixture(scope="module")
def tool():
    pytest.importorskip("cv2", reason="tools/requirements-ai.txt 를 설치하면 돌아간다")
    path = Path(__file__).resolve().parents[2] / "tools" / "fire_detect.py"
    spec = importlib.util.spec_from_file_location("fire_detect", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_judge_ignores_single_flash(tool):
    judge = tool.AlarmJudge(threshold=0.4, window=6, need=4)
    assert not any(judge.add(c) for c in [0.9, 0.1, 0.1, 0.9, 0.1, 0.1, 0.9, 0.1])
    judge = tool.AlarmJudge(threshold=0.4, window=6, need=4)
    assert [judge.add(0.7) for _ in range(4)] == [False, False, False, True]


def test_best_box_goes_back_to_video_size(tool):
    import numpy as np
    img, ratio = tool.letterbox(np.zeros((720, 1280, 3), np.uint8))
    assert img.shape == (640, 640, 3) and ratio == 0.5
    out = np.zeros((6, 3), np.float32)
    out[:, 1] = [100, 50, 40, 20, 0.1, 0.8]
    found = tool.best_box(out, ratio)
    assert found["kind"] == "smoke" and found["box"] == [160, 80, 240, 120]
