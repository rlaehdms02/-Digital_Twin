"""길찾기 현장 사진: 파일 이름 → 지점·방향, 사진 줄이기 도구"""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import main
from app.data_loader import BUILDINGS_DIR, load_building
from app.photos import load_photos, parse_photo_name, shot_list
from app.routing import find_route

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import add_photos   # noqa: E402

building = load_building(BUILDINGS_DIR / "kh" / "2F")


def test_corridor_photo_matches_first_edge_of_route():
    # P2 에서 출구로 가는 경로의 첫 통로와 P2-P5 사진의 통로가 같아야 폰이 그 사진을 고른다
    node, edge = parse_photo_name(building, "P2-P5")
    assert node == "P2"
    assert edge == find_route(building, "P2")["edges"][0]
    assert edge != parse_photo_name(building, "P2-P1")[1]   # 반대쪽을 본 사진은 다른 사진


def test_room_photo_needs_no_direction():
    assert parse_photo_name(building, "R_D") == ("R_D", None)


@pytest.mark.parametrize("name", ["P2", "P9-P5", "P2-", "IMG_1234", "P2-P2"])
def test_wrong_names_are_rejected(name):
    with pytest.raises(ValueError):
        parse_photo_name(building, name)


def test_load_photos_skips_wrong_names(tmp_path, capsys):
    assert load_photos(building, tmp_path) == []            # 폴더가 없어도 된다
    (tmp_path / "photos").mkdir()
    for name in ("P2-P5.jpg", "IMG_1234.jpg", "memo.txt"):
        (tmp_path / "photos" / name).write_bytes(b"x")
    photos = load_photos(building, tmp_path)
    assert [p["node_id"] for p in photos] == ["P2"]
    assert photos[0]["url"].startswith("/photo/P2-P5.jpg?v=")
    assert "IMG_1234.jpg" in capsys.readouterr().out


def test_shot_list_has_one_photo_per_qr():
    names = [s["name"] for s in shot_list(building)]
    assert names == ["P1-P2", "P2-P5", "P3-Exit_A", "P4-P3", "P5-P3", "R_OFFICE", "R_C", "R_D", "R_LOUNGE"]


def test_building_api_has_photos():
    assert isinstance(TestClient(main.app).get("/building").json()["photos"], list)


def test_convert_shrinks_and_removes_gps(tmp_path):
    src, dst = tmp_path / "big.jpg", tmp_path / "out" / "P2-P5.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6                                        # 폰을 세워서 찍음 (90도 돌아간 사진)
    exif.get_ifd(0x8825)[1] = "N"                           # GPS 위치
    Image.new("RGB", (4000, 3000), "gray").save(src, exif=exif)
    add_photos.convert(src, dst)
    with Image.open(dst) as im:
        assert im.size == (960, 1280)                       # 바로 세워지고 1280 px 이하
        assert len(im.getexif()) == 0                       # 위치 정보가 없다


def test_file_name_case_is_fixed():
    assert add_photos.fix_case("p3-exit_a", building["nodes"]) == "P3-Exit_A"
