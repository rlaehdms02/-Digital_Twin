"""관리자·구조대 요약 (/summary)"""
from fastapi.testclient import TestClient

from app.main import app, state

client = TestClient(app)


def setup_function():
    state.reset()


def teardown_function():
    state.reset()


def node(summary, node_id):
    return next(n for n in summary["nodes"] if n["id"] == node_id)


def test_summary_normal():
    s = client.get("/summary").json()
    assert s["emergency"] is False
    assert s["fires"] == []
    assert s["trapped"] == []
    assert s["exits"][0]["id"] == "Exit_A"
    assert s["exits"][0]["reachable_from"] == ["P1", "P2", "P3", "P4", "P5"]


def test_summary_fire_near_p2_still_all_reachable():
    client.post("/event/fire", json={"node_id": "P2", "block_edges": ["E_P2_P3"]})
    s = client.get("/summary").json()
    assert s["emergency"] is True
    assert s["fires"][0]["node_id"] == "P2"
    assert s["blocked_edges"] == ["E_P2_P3"]
    assert s["trapped"] == []
    assert node(s, "P1")["distance_m"] == 52


def test_summary_exit_blocked_everyone_trapped():
    client.post("/event/fire", json={"node_id": "P4", "block_edges": ["E_P4_EXIT"]})
    s = client.get("/summary").json()
    assert sorted(s["trapped"]) == ["P1", "P2", "P3", "P4", "P5"]
    assert s["exits"][0]["reachable_from"] == []
    assert node(s, "P1")["reachable"] is False
