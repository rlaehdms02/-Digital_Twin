"""실제 건물 (KH정보교육원 2층) 데이터: 'ㄷ'자 복도 한 줄, 출구 1개, 방 6개"""
import pytest
from fastapi.testclient import TestClient

from app import main
from app.data_loader import BUILDINGS_DIR, load_building
from app.routing import find_route
from app.state import EmergencyState

building = load_building(BUILDINGS_DIR / "kh" / "2F")
ROOMS = ["R_OFFICE", "R_C", "R_D", "R_LOUNGE", "R_WCM", "R_WCF"]


def scenario(n: int) -> dict:
    return building["scenarios"][n - 1]["fires"][0]


def blocked_of(n: int) -> set[str]:
    return set(scenario(n)["block_edges"])


def state_with(n: int) -> EmergencyState:
    s = EmergencyState()
    f = scenario(n)
    s.add_fire(f["node_id"], f["block_edges"])
    return s


# ---------- 평상시 ----------
def test_normal_route_follows_evacuation_plan():
    # 피난안내도의 주황 경로: 위쪽 복도 → 왼쪽 복도 → 아래 복도 → 주출입구 (문 앞 지점을 지나가도 거리는 같다)
    route = find_route(building, "P1")
    assert route["path"] == ["P1", "J_D", "J_OFFICE", "P2", "J_LOUNGE", "P5", "P3", "Exit_A"]
    assert round(route["distance_m"], 1) == 20.5


def test_straight_door_points_do_not_add_turns():
    # 문 앞 지점은 직선 위에 있으므로 안내 문장 수는 예전(P1~P5만 있을 때)과 같아야 한다
    route = find_route(building, "P1")
    assert len(route["instructions"]) == 5


def test_every_room_can_reach_exit():
    for room in ROOMS:
        assert find_route(building, room)["reachable"] is True, room


def test_room_exits_through_its_own_door():
    route = find_route(building, "R_D")
    assert route["path"][:2] == ["R_D", "J_D"]
    route = find_route(building, "R_C")
    assert route["path"][:2] == ["R_C", "P1"]


def test_wayfinding_to_room():
    route = find_route(building, "P3", to="R_C")
    assert route["reachable"] is True
    assert route["path"][-1] == "R_C"


def test_no_storage_or_elevator_nodes():
    names = [n["name"] for n in building["nodes"].values()]
    assert not any("창고" in n or "E/V" in n for n in names)


# ---------- 복도 화재 (예전 시나리오와 같은 결과) ----------
def test_upper_corridor_fire_traps_upper_right_side():
    blocked = blocked_of(1)
    for n in ("P1", "J_D", "R_D", "R_C", "R_OFFICE"):
        assert find_route(building, n, blocked)["reachable"] is False, n
    for n in ("P2", "R_LOUNGE", "P3", "R_WCM"):
        assert find_route(building, n, blocked)["reachable"] is True, n


def test_left_corridor_fire_traps_upper_side():
    blocked = blocked_of(2)
    for n in ("P1", "P2", "P5", "R_D", "R_C", "R_OFFICE", "R_LOUNGE"):
        assert find_route(building, n, blocked)["reachable"] is False, n
    for n in ("P3", "P4", "R_WCM", "R_WCF"):
        assert find_route(building, n, blocked)["reachable"] is True, n


def test_exit_fire_traps_everyone():
    blocked = blocked_of(3)
    for n in [*("P1", "P2", "P3", "P4", "P5"), *ROOMS]:
        assert find_route(building, n, blocked)["reachable"] is False, n


# ---------- 방 화재: 불난 방 안의 사람은 빠져나간다 ----------
def test_classroom_fire_people_inside_escape():
    s = state_with(4)                      # D강의장 화재
    route = find_route(building, "R_D", s.blocked_for("R_D"))
    assert route["reachable"] is True
    assert route["path"][:3] == ["R_D", "J_D", "J_OFFICE"]   # 문으로 나가서 출구 쪽(서쪽)으로


def test_classroom_fire_blocks_others_behind_it():
    s = state_with(4)
    for n in ("P1", "R_C"):                # D강의장 문 앞을 지나야 하는 사람은 고립
        assert find_route(building, n, s.blocked_for(n))["reachable"] is False, n
    for n in ("R_OFFICE", "P2", "R_LOUNGE"):   # 문 앞을 지나지 않는 사람은 대피 가능
        assert find_route(building, n, s.blocked_for(n))["reachable"] is True, n


def test_office_fire_people_inside_escape():
    s = state_with(5)                      # 사무실 화재
    route = find_route(building, "R_OFFICE", s.blocked_for("R_OFFICE"))
    assert route["reachable"] is True
    assert route["path"][:3] == ["R_OFFICE", "J_OFFICE", "P2"]
    for n in ("P1", "R_C", "R_D"):
        assert find_route(building, n, s.blocked_for(n))["reachable"] is False, n


def test_blocked_for_only_frees_edges_of_fire_at_that_spot():
    s = state_with(4)
    assert s.blocked_for("R_D") == set()               # 불난 방 안: 막힌 통로 없음
    assert s.blocked_for("P1") == blocked_of(4)        # 다른 곳: 그대로 막힘


# ---------- API: at_fire 표시 ----------
@pytest.fixture
def kh_client(monkeypatch):
    monkeypatch.setattr(main, "building", building)
    main.state.reset()
    yield TestClient(main.app)
    main.state.reset()


def test_api_marks_person_at_fire(kh_client):
    f = scenario(4)
    assert kh_client.post("/event/fire", json=f).status_code == 200
    inside = kh_client.get("/route/R_D").json()
    assert inside["reachable"] is True and inside["at_fire"] is True
    outside = kh_client.get("/route/P1").json()
    assert outside["reachable"] is False and outside["at_fire"] is False


def test_api_summary_lists_trapped_rooms(kh_client):
    kh_client.post("/event/fire", json=scenario(4))
    s = kh_client.get("/summary").json()
    assert "R_C" in s["trapped"] and "P1" in s["trapped"]
    assert "R_D" not in s["trapped"]       # 불난 방 안의 사람은 빠져나갈 수 있음


# ---------- 데이터 ----------
def test_scenarios_loaded():
    assert len(building["scenarios"]) == 5


def test_scenario_edges_exist():
    for sc in building["scenarios"]:
        for f in sc["fires"]:
            assert f["node_id"] in building["nodes"]
            for e in f["block_edges"]:
                assert e in building["edges"], e


def test_room_qr_codes():
    qr_nodes = {q["node_id"] for q in building["qr_by_token"].values()}
    assert {"R_OFFICE", "R_C", "R_D", "R_LOUNGE"} <= qr_nodes
    assert len(building["qr_by_token"]) == 9


def test_rooms_loaded():
    names = [r["name"] for r in building["rooms"]]
    assert "D강의장" in names and "주출입구" in names


def test_corridor_fire_has_no_escape_exception(kh_client):
    # 복도에서 난 불(시나리오 1: P2)에서는 P2 에 있는 사람도 막힌 통로를 지나가지 않는다
    kh_client.post("/event/fire", json=scenario(1))
    r = kh_client.get("/route/P2").json()
    assert r["at_fire"] is False
    assert "E_P2_JOF" not in r["edges"]
