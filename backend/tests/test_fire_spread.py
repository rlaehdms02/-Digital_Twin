"""불 번짐 시뮬레이션 (4단계): KH 2층 데이터, 불 0.1 m/s (연기 0.5 m/s), 문은 4배 느리게"""
import pytest
from fastapi.testclient import TestClient

from app import main
from app.data_loader import BUILDINGS_DIR, load_building
from app.fire_spread import room_points
from app.state import EmergencyState

building = load_building(BUILDINGS_DIR / "kh" / "2F")


def fire_state(n: int, seconds: float = 0) -> EmergencyState:
    """시나리오 n 의 불을 내고 seconds 초 지난 상태"""
    s = EmergencyState()
    for f in building["scenarios"][n - 1]["fires"]:
        s.add_fire(f["node_id"], f["block_edges"])
    s.advance(building, seconds)
    return s


def test_fire_stays_at_start():
    d = fire_state(1).to_dict()
    assert d["fire_nodes"] == [] and d["fire_edges"] == [] and d["fire_points"] == []
    assert d["blocked_edges"] == ["E_P2_JOF"]


def test_fire_spreads_along_corridor_then_into_next_room():
    assert "J_OFFICE" in fire_state(1, 12).fire_arrival          # 1.15 m / 0.1 = 11.5초
    assert "R_OFFICE" not in fire_state(1, 80).fire_arrival      # 문이 불을 늦춘다
    s = fire_state(1, 84)                                        # 11.5 + 1.8 × 4 / 0.1 = 83.5초
    assert s.fire_arrival["R_OFFICE"] == pytest.approx(83.5)
    assert "P2" not in s.fire_arrival                            # 처음 불난 곳은 따로


def test_fire_is_slower_than_smoke():
    for sec in (5, 20, 60, 120):
        s = fire_state(1, sec)
        assert set(s.fire_arrival) <= s.smoke_nodes


def test_points_grow_and_have_unique_ids():
    before = {p["id"] for p in fire_state(1, 30).fire_points}
    after = [p["id"] for p in fire_state(1, 120).fire_points]
    assert before and before < set(after)
    assert len(after) == len(set(after))


def test_burning_room_fills_up():
    """D강의장 화재: 불이 방 안에서 퍼지고, 구조물 자리에는 불꽃이 없다"""
    few = [p for p in fire_state(4, 45).fire_points if p["id"].startswith("R_D#")]
    many = [p for p in fire_state(4, 200).fire_points if p["id"].startswith("R_D#")]
    assert 0 < len(few) < len(many) == len(room_points(building, building["nodes"]["R_D"]))
    for p in many:
        assert 8.1 < p["x"] < 18.7 and 4.6 < p["y"] < 11.4
        assert not (6.2 <= p["x"] <= 12.0 and p["y"] <= 5.7)


def test_burned_edge_is_red_not_smoke():
    d = fire_state(1, 30).to_dict()
    assert "E_P2_JL" in d["fire_edges"] and "E_P2_JL" in d["blocked_edges"]
    assert not set(d["fire_edges"]) & set(d["smoke_edges"])


def test_fire_reaching_exit_front_blocks_exit():
    assert "E_P3_EXIT" not in fire_state(1, 111).all_blocked()   # P3 까지 11.2 m → 112초
    assert "E_P3_EXIT" in fire_state(1, 113).all_blocked()


def test_speed_zero_means_smoke_only():
    s = EmergencyState()
    s.fire_speed_mps = 0
    s.add_fire("P2", ["E_P2_JOF"])
    s.advance(building, 300)
    assert s.smoke_edges and not s.fire_points and not s.fire_edges and not s.fire_arrival


def test_reset_clears_fire():
    s = fire_state(1, 100)
    s.reset()
    d = s.to_dict()
    assert not d["fire_points"] and not d["blocked_edges"] and not d["emergency"]


def test_two_floor_data_without_rooms():
    """방 배치(rooms.json)가 없는 데이터에서도 계단을 따라 번진다"""
    two = load_building(BUILDINGS_DIR / "test_2floor")
    s = EmergencyState()
    s.add_fire("P1", [])
    s.advance(two, 100000)
    levels = {p["level"] for p in s.fire_points}
    assert {0, 1} <= levels and any(0 < v < 1 for v in levels)


# ---------- API ----------
@pytest.fixture
def kh_client(monkeypatch):
    monkeypatch.setattr(main, "building", building)
    main.state.reset()
    yield TestClient(main.app)
    main.stop_spread_task()
    main.state.reset()


def test_api_fire_spread_in_summary(kh_client):
    kh_client.post("/event/fire", json=building["scenarios"][0]["fires"][0])
    r = kh_client.post("/event/spread/step", json={"seconds": 90}).json()
    assert "R_OFFICE" in r["fire_nodes"] and set(r["fire_points"][0]) == {"id", "x", "y", "level"}
    s = kh_client.get("/summary").json()
    assert [f["node_id"] for f in s["fires"]] == ["P2"]
    times = [f["sim_t"] for f in s["fire_spread"]]
    assert "사무실" in [f["name"] for f in s["fire_spread"]] and times == sorted(times)


def test_api_fire_speed_option(kh_client):
    kh_client.post("/event/fire", json=building["scenarios"][0]["fires"][0])
    kh_client.post("/event/spread", json={"on": False, "fire_speed_mps": 0})
    assert kh_client.post("/event/spread/step", json={"seconds": 90}).json()["fire_nodes"] == []
    assert kh_client.post("/event/spread", json={"fire_speed_mps": -1}).status_code == 422
