"""실제 건물 (KH정보교육원 2층) 데이터: 'ㄷ'자 복도 한 줄, 출구 1개"""
from app.data_loader import BUILDINGS_DIR, load_building
from app.routing import find_route

building = load_building(BUILDINGS_DIR / "kh" / "2F")


def test_normal_route_follows_evacuation_plan():
    # 피난안내도의 주황 경로: 위쪽 복도 → 왼쪽 복도 → 아래 복도 → 주출입구
    route = find_route(building, "P1")
    assert route["path"] == ["P1", "P2", "P5", "P3", "Exit_A"]
    assert round(route["distance_m"], 1) == 20.5


def test_upper_corridor_fire_traps_p1_only():
    blocked = {"E_P1_P2"}
    assert find_route(building, "P1", blocked)["reachable"] is False
    assert find_route(building, "P2", blocked)["reachable"] is True


def test_left_corridor_fire_traps_upper_side():
    blocked = {"E_P5_P3"}
    for n in ("P1", "P2", "P5"):
        assert find_route(building, n, blocked)["reachable"] is False
    for n in ("P3", "P4"):
        assert find_route(building, n, blocked)["reachable"] is True


def test_exit_fire_traps_everyone():
    blocked = {"E_P3_EXIT"}
    for n in ("P1", "P2", "P3", "P4", "P5"):
        assert find_route(building, n, blocked)["reachable"] is False


def test_scenarios_loaded():
    assert len(building["scenarios"]) == 3


def test_rooms_loaded():
    names = [r["name"] for r in building["rooms"]]
    assert "D강의장" in names and "주출입구" in names
