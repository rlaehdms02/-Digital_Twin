"""연기 확산 시뮬레이션 (3단계): KH 2층 데이터, 기본 속도 0.5 m/s, 문은 4배 느리게"""
import pytest
from fastapi.testclient import TestClient

from app import main
from app.data_loader import BUILDINGS_DIR, load_building
from app.spread import smoke_arrival
from app.state import EmergencyState

building = load_building(BUILDINGS_DIR / "kh" / "2F")


def fire_state(n: int) -> EmergencyState:
    """시나리오 n 의 불을 낸 상태"""
    s = EmergencyState()
    for f in building["scenarios"][n - 1]["fires"]:
        s.add_fire(f["node_id"], f["block_edges"])
    s.update_smoke(building)
    return s


def reachable(s: EmergencyState, node_id: str) -> bool:
    main_building, main_state = main.building, main.state
    main.building, main.state = building, s
    try:
        return main.route_for(node_id)["reachable"]
    finally:
        main.building, main.state = main_building, main_state


# ---------- 계산 ----------
def test_arrival_times_along_corridor():
    a = smoke_arrival(building, {"P2": 0.0}, 0.5)
    assert a["P2"] == 0
    assert a["J_OFFICE"] == pytest.approx(2.3)       # 1.15 m / 0.5 m/s
    assert a["J_LOUNGE"] == pytest.approx(4.6)
    assert a["P5"] == pytest.approx(8.4)
    assert a["P3"] == pytest.approx(22.4)
    assert "Exit_A" not in a                         # 건물 밖으로는 안 퍼진다


def test_closed_door_slows_smoke():
    a = smoke_arrival(building, {"P2": 0.0}, 0.5)
    assert a["R_OFFICE"] == pytest.approx(2.3 + 1.8 * 4 / 0.5)   # 문 1.8 m 를 7.2 m 처럼


def test_open_door_of_burning_room_not_slowed():
    a = smoke_arrival(building, {"R_D": 0.0}, 0.5, open_edges={"E_RD_JD"})
    assert a["J_D"] == pytest.approx(4.0)            # 불난 방 문은 열려 있다고 본다


# ---------- 시간에 따라 ----------
def test_no_smoke_at_start():
    s = fire_state(1)
    assert s.smoke_edges == set()
    assert s.to_dict()["blocked_edges"] == ["E_P2_JOF"]


def test_smoke_blocks_corridor_after_half_covered():
    s = fire_state(1)
    s.advance(building, 2.0)
    assert "E_P2_JL" not in s.smoke_edges            # 2.3 m 통로 절반 = 1.15 m → 2.3초
    s.advance(building, 1.0)
    assert "E_P2_JL" in s.smoke_edges
    assert "E_P2_JL" in s.to_dict()["blocked_edges"]  # 화면은 blocked_edges 만 봐도 된다


def test_waiting_gets_people_trapped():
    s = fire_state(1)
    assert reachable(s, "P5")
    s.advance(building, 30)
    assert not reachable(s, "P5")                    # 30초 뒤에는 왼쪽 복도까지 연기
    assert reachable(s, "P3")                        # 출구 바로 앞은 끝까지 나갈 수 있다


def test_exit_edge_never_smoke_blocked():
    s = fire_state(1)
    s.advance(building, 1000)
    assert "E_P3_EXIT" not in s.smoke_edges


def test_burning_room_must_leave_quickly():
    s = fire_state(4)                                # D강의장 화재
    assert reachable(s, "R_D")                       # 바로 나가면 나갈 수 있다
    s.advance(building, 10)
    assert not reachable(s, "R_D")                   # 10초 지나면 문 앞 복도가 연기로 막힘


def test_reset_clears_smoke():
    s = fire_state(1)
    s.advance(building, 30)
    s.reset()
    assert s.smoke_edges == set() and s.sim_t == 0 and not s.to_dict()["emergency"]


# ---------- API ----------
@pytest.fixture
def kh_client(monkeypatch):
    monkeypatch.setattr(main, "building", building)
    main.state.reset()
    yield TestClient(main.app)
    main.stop_spread_task()
    main.state.reset()


def test_api_step_and_summary(kh_client):
    f = building["scenarios"][0]["fires"][0]
    kh_client.post("/event/fire", json=f)
    before = kh_client.get("/summary").json()
    r = kh_client.post("/event/spread/step", json={"seconds": 30}).json()
    assert r["spread"]["sim_t"] == 30
    after = kh_client.get("/summary").json()
    assert "P5" in after["trapped"] and "P5" not in before["trapped"]
    assert after["smoke_edges"] and set(after["smoke_edges"]) <= set(after["blocked_edges"])


def test_api_spread_off_sets_options(kh_client):
    r = kh_client.post("/event/spread", json={"on": False, "speed_mps": 1.0, "time_scale": 5}).json()
    assert r["spread"] == {"on": False, "sim_t": 0, "speed_mps": 1.0, "time_scale": 5}


def test_api_spread_bad_speed_422(kh_client):
    assert kh_client.post("/event/spread", json={"speed_mps": 0}).status_code == 422


def test_api_spread_needs_admin_token(kh_client, monkeypatch):
    monkeypatch.setattr(main, "ADMIN_TOKEN", "secret")
    assert kh_client.post("/event/spread", json={"on": False}).status_code == 401
    assert kh_client.post("/event/spread/step", json={"seconds": 5}).status_code == 401
