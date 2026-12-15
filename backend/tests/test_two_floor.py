"""2개 층(2F + 가상 3F) 테스트 데이터로 계단 경로를 확인한다.
서버 설정과 상관없이 test_2floor 데이터를 직접 읽어서 계산한다."""
from app.data_loader import BUILDINGS_DIR, load_building
from app.routing import find_route

building = load_building(BUILDINGS_DIR / "test_2floor")


def texts(route):
    return [step["text"] for step in route["instructions"]]


def test_3f_nodes_have_level():
    assert building["nodes"]["Q2"]["level"] == 1
    assert building["nodes"]["P1"]["level"] == 0


def test_3f_normal_route_uses_east_stairs():
    route = find_route(building, "Q2")
    assert route["path"] == ["Q2", "Q3", "P3", "P4", "Exit_A"]
    assert route["distance_m"] == 28


def test_3f_instructions_mention_stairs():
    route = find_route(building, "Q2")
    assert texts(route) == [
        "직진 8m 후 계단으로 2F 내려가기",
        "계단에서 나와 좌회전",
        "직진 8m 후 우회전",
        "직진 4m 후 출구 도착",
    ]
    assert route["instructions"][0]["action"] == "stairs_down"


def test_east_stairs_fire_uses_west_stairs():
    route = find_route(building, "Q2", {"E_ST_E"})
    assert route["path"] == ["Q2", "Q1", "P1", "P2", "P3", "P4", "Exit_A"]
    assert texts(route)[0] == "직진 8m 후 계단으로 2F 내려가기"


def test_east_stairs_and_p2_fire_go_around_p5():
    route = find_route(building, "Q2", {"E_ST_E", "E_P2_P3"})
    assert route["path"] == ["Q2", "Q1", "P1", "P5", "P3", "P4", "Exit_A"]


def test_both_stairs_blocked_is_unreachable():
    route = find_route(building, "Q2", {"E_ST_E", "E_ST_W"})
    assert route["reachable"] is False


def test_2f_routes_unchanged():
    assert find_route(building, "P1")["path"] == ["P1", "P2", "P3", "P4", "Exit_A"]
