"""건물 밖 집결지: assembly.json 읽기, 잘못 적은 좌표 걸러 내기"""
import json

import pytest
from fastapi.testclient import TestClient

from app import main
from app.data_loader import BUILDINGS_DIR, load_assembly, load_building


def write(tmp_path, **values):
    (tmp_path / "assembly.json").write_text(json.dumps(values), encoding="utf-8")
    return load_assembly(tmp_path)


def test_no_file_is_ok(tmp_path):
    assert load_assembly(tmp_path) is None


def test_kh_has_assembly_point():
    assert load_building(BUILDINGS_DIR / "kh" / "2F")["assembly"]["name"]


def test_point_is_temporary_unless_marked_final(tmp_path):
    assert write(tmp_path, name="공원")["temporary"] is True
    assert write(tmp_path, name="공원", temporary=False)["temporary"] is False


def test_good_coordinates_are_kept(tmp_path):
    place = write(tmp_path, name="공원", lat=37.5, lng=127.0)
    assert (place["lat"], place["lng"]) == (37.5, 127.0)


@pytest.mark.parametrize("lat, lng", [(127.0, 37.5), (37.5, None), ("37.5", "127.0"), (0, 0)])
def test_wrong_coordinates_are_dropped(tmp_path, capsys, lat, lng):
    place = write(tmp_path, name="공원", lat=lat, lng=lng)   # 위도·경도를 바꿔 적음, 하나만 적음, 따옴표를 붙임
    assert place["lat"] is None and place["lng"] is None
    assert "집결지" in capsys.readouterr().out


def test_building_api_has_assembly():
    assert "assembly" in TestClient(main.app).get("/building").json()
