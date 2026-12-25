"""rooms.json → AutoCAD 시작 도면(DXF) 만들기

지금 서버가 쓰는 방 배치를 그대로 도면으로 옮긴다. 단위(m), 원점(0,0), 레이어가 미리
맞춰져 있어서 AutoCAD 에서 열고 안내도 사진에 맞게 고치기만 하면 된다.

사용법 (safeexit 폴더에서):
    python tools/rooms_to_dxf.py
    python tools/rooms_to_dxf.py --out 다른이름.dxf --force

결과: data/buildings/kh/2F/cad/2F.dxf   (이미 있으면 덮어쓰지 않는다. --force 로만 덮어씀)

레이어:
    ROOM  방 영역 (닫힌 사각형) + 방 이름 글자.  이름 없는 영역은 #corridor, #structure, #room
    DOOR  문 자리 (벽 위에 문 폭만큼 그은 선)
    EXIT  출입구 자리 (DOOR 와 같은 방법)
    NODE  경로 지점 (점 + id 글자)
    WALL  벽 중심선 (Revit 에서 벽을 세울 때 따라 그릴 선. 변환에는 쓰지 않는다)
"""
import argparse
import json
import os
from pathlib import Path

import ezdxf
from ezdxf import units
from ezdxf.enums import TextEntityAlignment

ROOT = Path(__file__).resolve().parents[1]
DATASET = os.environ.get("SAFEEXIT_DATA", "kh/2F")

LAYERS = {"ROOM": 4, "DOOR": 30, "EXIT": 3, "NODE": 6, "WALL": 7}   # 이름: AutoCAD 색 번호
OPEN_TYPES = {"corridor", "structure"}   # 벽·문이 없는 영역
WALL_SNAP = 0.15   # 이보다 가까운 나란한 벽 두 개는 한 벽으로 본다 (m)


def door_line(room: dict, door: dict) -> tuple[tuple, tuple]:
    """문 하나를 벽 위의 선분(시작점, 끝점)으로 바꾼다."""
    x0, y0, x1, y1 = room["rect_m"]
    a = door["center_m"] - door["width_m"] / 2
    b = door["center_m"] + door["width_m"] / 2
    if door["side"] in ("N", "S"):
        y = y1 if door["side"] == "N" else y0
        return (a, y), (b, y)
    x = x1 if door["side"] == "E" else x0
    return (x, a), (x, b)


def wall_lines(rooms: list[dict]) -> list[tuple[tuple, tuple]]:
    """방 네 변을 모아 겹치는 벽은 하나로 합친 중심선 목록."""
    sides = {"H": [], "V": []}   # (고정 좌표, 시작, 끝)
    for r in rooms:
        if r["type"] in OPEN_TYPES:
            continue
        x0, y0, x1, y1 = r["rect_m"]
        sides["H"] += [(y0, x0, x1), (y1, x0, x1)]
        sides["V"] += [(x0, y0, y1), (x1, y0, y1)]

    lines = []
    for kind, items in sides.items():
        groups: list[list[tuple]] = []
        for item in sorted(items):
            if groups and item[0] - groups[-1][0][0] <= WALL_SNAP:
                groups[-1].append(item)
            else:
                groups.append([item])
        for group in groups:
            pos = group[0][0]
            merged: list[list[float]] = []
            for _, a, b in sorted(group, key=lambda g: g[1]):
                if merged and a <= merged[-1][1] + WALL_SNAP:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            for a, b in merged:
                lines.append(((a, pos), (b, pos)) if kind == "H" else ((pos, a), (pos, b)))
    return lines


def build_dxf(rooms: list[dict], nodes: list[dict]):
    doc = ezdxf.new("R2018")
    doc.units = units.M
    doc.header["$MEASUREMENT"] = 1
    doc.header["$PDMODE"] = 35      # 점을 동그라미+X 로 보이게
    doc.header["$PDSIZE"] = 0.3
    doc.styles.add("KOREAN", font="malgun.ttf")   # 한글이 ??? 로 보이지 않게
    for name, color in LAYERS.items():
        doc.layers.add(name, color=color)
    msp = doc.modelspace()

    for r in rooms:
        x0, y0, x1, y1 = r["rect_m"]
        msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True,
                           dxfattribs={"layer": "ROOM"})
        label = r["name"] or f"#{r['type']}"
        height = min(0.4, (x1 - x0) * 0.8 / len(label), (y1 - y0) * 0.4)
        # 영역끼리 겹쳐도 글자가 어느 영역 것인지 알 수 있게 왼쪽 아래 구석에 쓴다
        msp.add_text(label, height=height, dxfattribs={"layer": "ROOM", "style": "KOREAN"}
                     ).set_placement((x0 + 0.15, y0 + 0.15), align=TextEntityAlignment.LEFT)
        for d in r.get("doors", []):
            msp.add_line(*door_line(r, d), dxfattribs={"layer": "EXIT" if d["kind"] == "exit" else "DOOR"})

    for n in nodes:
        x, y = n["pos_m"]
        msp.add_point((x, y), dxfattribs={"layer": "NODE"})
        msp.add_text(n["id"], height=0.2, dxfattribs={"layer": "NODE", "style": "KOREAN"}
                     ).set_placement((x + 0.2, y + 0.2), align=TextEntityAlignment.LEFT)

    for a, b in wall_lines(rooms):
        msp.add_line(a, b, dxfattribs={"layer": "WALL"})

    xs = [v for r in rooms for v in (r["rect_m"][0], r["rect_m"][2])]
    ys = [v for r in rooms for v in (r["rect_m"][1], r["rect_m"][3])]
    doc.set_modelspace_vport(height=(max(ys) - min(ys)) * 1.15,
                             center=((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2))
    return doc


def main() -> None:
    data_dir = ROOT / "data" / "buildings" / DATASET
    ap = argparse.ArgumentParser(description="rooms.json 을 AutoCAD 시작 도면(DXF)으로 바꾼다")
    ap.add_argument("--out", type=Path, default=data_dir / "cad" / f"{data_dir.name}.dxf")
    ap.add_argument("--force", action="store_true", help="이미 있는 도면을 덮어쓴다")
    args = ap.parse_args()

    if args.out.exists() and not args.force:
        raise SystemExit(f"이미 도면이 있어서 멈췄습니다 (직접 그린 내용 보호): {args.out}\n덮어쓰려면 --force")

    rooms = json.loads((data_dir / "rooms.json").read_text(encoding="utf-8"))
    nodes = json.loads((data_dir / "nodes.json").read_text(encoding="utf-8"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    build_dxf(rooms, nodes).saveas(args.out)
    print(f"저장: {args.out}  (영역 {len(rooms)}개, 지점 {len(nodes)}개)")


if __name__ == "__main__":
    main()
