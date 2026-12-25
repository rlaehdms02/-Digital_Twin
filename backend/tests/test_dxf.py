"""CAD 도면(DXF) ↔ rooms.json 변환: tools/rooms_to_dxf.py, tools/dxf_to_rooms.py"""
import io
import json
import sys

import pytest

ezdxf = pytest.importorskip("ezdxf")

from app.data_loader import BUILDINGS_DIR

sys.path.insert(0, str(BUILDINGS_DIR.parents[1] / "tools"))
import dxf_to_rooms as reader
import rooms_to_dxf as writer

KH = BUILDINGS_DIR / "kh" / "2F"
ROOMS = json.loads((KH / "rooms.json").read_text(encoding="utf-8"))
NODES = json.loads((KH / "nodes.json").read_text(encoding="utf-8"))


def drawing(unit=6, k=1.0):
    """방 하나(4 x 3 m)와 문 하나가 있는 작은 도면"""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = unit
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (4 * k, 0), (4 * k, 3 * k), (0, 3 * k)], close=True, dxfattribs={"layer": "ROOM"})
    msp.add_text("A강의장", height=0.3 * k, dxfattribs={"layer": "ROOM", "insert": (1 * k, 1 * k)})
    msp.add_line((1 * k, 3.05 * k), (2 * k, 3.05 * k), dxfattribs={"layer": "DOOR"})
    return doc, msp


def test_kh_round_trip_through_dxf_file():
    # 실제 건물 → DXF 글자로 저장 → 다시 읽기: 방, 문, 지점이 그대로여야 한다
    buf = io.StringIO()
    writer.build_dxf(ROOMS, NODES).write(buf)
    buf.seek(0)
    rooms, nodes, warnings = reader.convert(ezdxf.read(buf))
    assert rooms == ROOMS
    assert nodes == {n["id"]: n["pos_m"] for n in NODES}
    assert warnings == []
    assert reader.compare(ROOMS, rooms) == []


def test_type_and_door_are_read():
    doc, _ = drawing()
    rooms, _, _ = reader.convert(doc)
    assert rooms == [{"name": "A강의장", "type": "classroom", "rect_m": [0.0, 0.0, 4.0, 3.0],
                      "doors": [{"side": "N", "center_m": 1.5, "width_m": 1.0, "kind": "door"}]}]


def test_millimeter_drawing_is_converted_to_meters():
    assert reader.convert(drawing(unit=4, k=1000)[0])[0] == reader.convert(drawing()[0])[0]


def test_wrong_unit_is_reported():
    # mm 로 그렸는데 단위는 m 로 되어 있는 도면
    with pytest.raises(reader.DrawingError, match="단위"):
        reader.convert(drawing(unit=6, k=1000)[0])


def test_drawing_mistakes_are_reported():
    doc, msp = drawing()
    msp.add_lwpolyline([(5, 0), (9, 0), (9, 3)], close=True, dxfattribs={"layer": "ROOM"})
    with pytest.raises(reader.DrawingError, match="사각형"):
        reader.convert(doc)

    doc, msp = drawing()
    msp.add_lwpolyline([(5, 0), (9, 0), (9, 3), (5, 3)], close=True, dxfattribs={"layer": "ROOM"})
    with pytest.raises(reader.DrawingError, match="이름"):
        reader.convert(doc)

    doc, msp = drawing()
    msp.add_line((1, 1.5), (2, 1.5), dxfattribs={"layer": "DOOR"})
    with pytest.raises(reader.DrawingError, match="벽"):
        reader.convert(doc)


def test_compare_shows_moved_room_and_door():
    changed = json.loads(json.dumps(ROOMS))
    room = next(r for r in changed if r["name"] == "D강의장")
    room["rect_m"][3] = 11.6
    room["doors"][0]["center_m"] = 9.5
    lines = reader.compare(ROOMS, changed)
    assert len(lines) == 2 and all("D강의장" in line for line in lines)
