"""구조 요청 (/help): 고립되거나 연기 때문에 못 움직이는 사람의 폰 → 관제실 요약"""
from fastapi.testclient import TestClient

from app.main import app, state

client = TestClient(app)


def setup_function():
    state.reset()


def teardown_function():
    state.reset()


def test_help_shows_in_summary():
    r = client.post("/help", json={"node_id": "P3", "reason": "smoke"})
    assert r.status_code == 200
    h = client.get("/summary").json()["help"]
    assert len(h) == 1
    assert h[0]["node_id"] == "P3" and h[0]["reason"] == "smoke" and h[0]["sound"] is False
    assert h[0]["name"]                    # 관제 화면에 보여 줄 이름


def test_help_update_keeps_first_time_and_counts():
    client.post("/help", json={"node_id": "P3", "reason": "trapped"})
    first = client.get("/summary").json()["help"][0]
    client.post("/help", json={"node_id": "P3", "reason": "trapped", "sound": True})
    h = client.get("/summary").json()["help"]
    assert len(h) == 1                     # 같은 위치는 한 줄
    assert h[0]["sound"] is True and h[0]["count"] == 2
    assert h[0]["time"] == first["time"]


def test_help_cancel():
    client.post("/help", json={"node_id": "P3"})
    assert client.post("/help/cancel", json={"node_id": "P3"}).status_code == 200
    assert client.get("/summary").json()["help"] == []


def test_help_reset_clears():
    client.post("/help", json={"node_id": "P3"})
    client.post("/event/reset")
    assert client.get("/summary").json()["help"] == []


def test_help_unknown_node_404():
    assert client.post("/help", json={"node_id": "NOPE"}).status_code == 404


def test_help_bad_reason_422():
    assert client.post("/help", json={"node_id": "P3", "reason": "party"}).status_code == 422


def test_help_needs_no_admin_token(monkeypatch):
    from app import main
    monkeypatch.setattr(main, "ADMIN_TOKEN", "secret")
    assert client.post("/help", json={"node_id": "P3"}).status_code == 200      # 대피자 폰은 토큰이 없다
    assert client.post("/event/reset").status_code == 401                       # 관리자 기능은 그대로 잠김
