"""관리자 토큰(SAFEEXIT_ADMIN_TOKEN)이 설정되면 /event/* 는 토큰이 있어야 한다."""
import pytest
from fastapi.testclient import TestClient

import app.main as main

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def with_token(monkeypatch):
    monkeypatch.setattr(main, "ADMIN_TOKEN", "test-secret")
    main.state.reset()
    yield
    main.state.reset()


FIRE = {"node_id": "P2", "block_edges": ["E_P2_P3"]}


def test_fire_without_token_is_401():
    res = client.post("/event/fire", json=FIRE)
    assert res.status_code == 401
    assert main.state.to_dict()["emergency"] is False


def test_fire_with_wrong_token_is_401():
    res = client.post("/event/fire", json=FIRE, headers={"X-Admin-Token": "wrong"})
    assert res.status_code == 401


def test_fire_with_token_works():
    res = client.post("/event/fire", json=FIRE, headers={"X-Admin-Token": "test-secret"})
    assert res.status_code == 200
    assert res.json()["emergency"] is True


def test_reset_needs_token():
    assert client.post("/event/reset").status_code == 401


def test_read_apis_stay_open():
    assert client.get("/route/P1").status_code == 200
    assert client.post("/scan", json={"token": "k7Qp2a"}).status_code == 200
