"""AutoCAD 도면(DXF) → rooms.json 변환

ROOM 레이어의 닫힌 사각형과 이름, DOOR·EXIT 레이어의 선을 읽어 서버가 쓰는 rooms.json
형식으로 바꾸고, 지금 rooms.json 과 무엇이 다른지 보여 준다.

사용법 (safeexit 폴더에서):
    python tools/dxf_to_rooms.py            ← 비교만 (rooms.json 은 그대로)
    python tools/dxf_to_rooms.py --apply    ← 확인한 뒤 rooms.json 을 바꾼다

결과: tools/out/rooms_from_dxf.json   (git 제외)

도면 규칙 (tools/rooms_to_dxf.py 가 만든 시작 도면과 같다):
    - 방 이름 글자는 그 방 사각형 안에 쓴다. 이름 없는 영역은 #corridor, #structure, #room
    - 종류를 직접 정하려면 "이름#종류" (예: 자료실#office). 없으면 이름으로 짐작한다
    - 문은 벽 위에 문 폭만큼 그은 선. 폭 1.5 m 이상이면 양문(double), EXIT 레이어면 출입구(exit)
"""
import argparse
import json
import os
from pathlib import Path

import ezdxf

ROOT = Path(__file__).resolve().parents[1]
DATASET = os.environ.get("SAFEEXIT_DATA", "kh/2F")
OUT_FILE = ROOT / "tools" / "out" / "rooms_from_dxf.json"

TYPES = {"office", "classroom", "toilet", "entrance", "elevator", "info", "structure", "room", "corridor"}
OPEN_TYPES = {"corridor", "structure"}   # 문이 붙지 않는 영역
TYPE_WORDS = [("강의장", "classroom"), ("강의실", "classroom"), ("사무실", "office"), ("화장실", "toilet"),
              ("출입구", "entrance"), ("E/V", "elevator"), ("엘리베이터", "elevator"), ("인포", "info"),
              ("복도", "corridor")]
METERS_PER_UNIT = {4: 0.001, 5: 0.01, 6: 1.0}   # 도면 단위: mm, cm, m
DOUBLE_DOOR_M = 1.5     # 이 폭부터 양문
DOOR_SNAP_M = 0.3       # 문 선과 벽 사이 허용 거리
CHANGED_M = 0.05        # 이만큼 넘게 달라지면 '바뀜' 으로 표시


class DrawingError(Exception):
    """도면을 고쳐야 하는 문제. 메시지를 그대로 사용자에게 보여 준다."""


def _r(v: float) -> float:
    return round(v, 2) + 0.0   # + 0.0: -0.0 을 0.0 으로


def _scale(doc, warnings: list[str]) -> float:
    unit = doc.header.get("$INSUNITS", 0)
    if unit in METERS_PER_UNIT:
        return METERS_PER_UNIT[unit]
    if unit == 0:
        warnings.append("도면에 단위가 없어서 m 로 봤습니다. AutoCAD UNITS 에서 '미터'로 바꿔 주세요.")
        return 1.0
    raise DrawingError(f"도면 단위(INSUNITS={unit})를 읽을 수 없습니다. AutoCAD UNITS 에서 '미터'로 바꿔 주세요.")


def _on_layer(msp, layer: str) -> list:
    return [e for e in msp if e.dxf.layer.upper() == layer]


def _texts(entities: list, k: float) -> list[tuple[str, float, float]]:
    out = []
    for e in entities:
        if e.dxftype() == "TEXT":
            # 정렬이 왼쪽이 아닌 글자는 align_point 가 실제 위치다
            p = e.get_placement()[1]
            out.append((e.dxf.text.strip(), p.x * k, p.y * k))
        elif e.dxftype() == "MTEXT":
            p = e.dxf.insert
            out.append((" ".join(e.plain_text().split()), p.x * k, p.y * k))
    return [t for t in out if t[0]]


def _split_label(label: str) -> tuple[str, str]:
    """'이름#종류' → (이름, 종류)"""
    name, mark, kind = (s.strip() for s in label.partition("#"))
    if mark:
        if kind not in TYPES:
            raise DrawingError(f"'{label}': 모르는 종류입니다. 쓸 수 있는 종류: {', '.join(sorted(TYPES))}")
        return name, kind
    return name, next((t for word, t in TYPE_WORDS if word in name), "room")


def _area(rect: list[float]) -> float:
    return (rect[2] - rect[0]) * (rect[3] - rect[1])


def _read_rects(entities: list, k: float, warnings: list[str]) -> list[list[float]]:
    rects = []
    for e in entities:
        if e.dxftype() in ("TEXT", "MTEXT"):
            continue
        if e.dxftype() != "LWPOLYLINE":
            warnings.append(f"ROOM 레이어의 {e.dxftype()} 은(는) 건너뜁니다. 방은 RECTANG 으로 그려 주세요.")
            continue
        pts = [(x * k, y * k) for x, y in e.get_points("xy")]
        where = f"({pts[0][0]:.2f}, {pts[0][1]:.2f}) 근처"
        if not e.closed and pts[0] != pts[-1]:
            raise DrawingError(f"{where} 방이 닫혀 있지 않습니다. RECTANG 으로 다시 그려 주세요.")
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        rect = [min(xs), min(ys), max(xs), max(ys)]
        shoelace = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2
        if _area(rect) == 0 or shoelace / _area(rect) < 0.98:
            raise DrawingError(f"{where} 방이 반듯한 사각형이 아닙니다. ㄱ자 방은 사각형 여러 개로 나눠 주세요.")
        rects.append(rect)
    return rects


def _name_rooms(rects: list, texts: list, level: int) -> list[dict]:
    """글자마다 그 글자를 품은 가장 작은 '아직 이름 없는' 사각형에 붙인다. 후보가 적은 글자부터."""
    def inside(t, r):
        return r[0] <= t[1] <= r[2] and r[1] <= t[2] <= r[3]

    waiting = {i: {j for j, r in enumerate(rects) if inside(t, r)} for i, t in enumerate(texts)}
    label_of: dict[int, str] = {}
    while waiting:
        i = min(waiting, key=lambda n: len(waiting[n] - label_of.keys()))
        free = waiting.pop(i) - label_of.keys()
        if not free:
            text, x, y = texts[i]
            raise DrawingError(f"글자 '{text}' ({x:.2f}, {y:.2f}) 가 들어갈 방 사각형이 없습니다.")
        # 글자는 사각형 왼쪽 아래 구석에 쓰므로, 그 구석이 가장 가까운 사각형을 고른다
        _, x, y = texts[i]
        label_of[min(free, key=lambda j: (x - rects[j][0]) ** 2 + (y - rects[j][1]) ** 2)] = texts[i][0]

    rooms = []
    for j, rect in enumerate(rects):
        if j not in label_of:
            raise DrawingError(f"({rect[0]:.2f}, {rect[1]:.2f}) 에서 시작하는 방에 이름 글자가 없습니다. "
                               "이름이 없는 곳이면 #room 이라고 써 주세요.")
        name, kind = _split_label(label_of[j])
        room = {"name": name, "type": kind, "rect_m": [_r(v) for v in rect]}
        if level:
            room["level"] = level
        rooms.append(room)
    return rooms


def _attach_door(rooms: list[dict], a: tuple, b: tuple, is_exit: bool, warnings: list[str]) -> None:
    """문 선을 가장 가까운 나란한 벽에 붙인다."""
    horizontal = abs(b[0] - a[0]) >= abs(b[1] - a[1])
    along, across = (0, 1) if horizontal else (1, 0)
    width = abs(b[along] - a[along])
    center = (a[along] + b[along]) / 2
    fixed = (a[across] + b[across]) / 2
    where = f"({(a[0] + b[0]) / 2:.2f}, {(a[1] + b[1]) / 2:.2f}) 문"
    if width < 0.3 or abs(b[across] - a[across]) > 0.1:
        raise DrawingError(f"{where}: 벽을 따라 똑바로(F8 직교) 문 폭만큼 그은 선이어야 합니다.")

    found = []
    for r in rooms:
        if r["type"] in OPEN_TYPES:
            continue
        rect = r["rect_m"]
        if not rect[along] - 0.05 <= center - width / 2 or not center + width / 2 <= rect[along + 2] + 0.05:
            continue
        for side, pos in (("S" if horizontal else "W", rect[across]), ("N" if horizontal else "E", rect[across + 2])):
            if abs(pos - fixed) <= DOOR_SNAP_M:
                found.append((abs(pos - fixed), side, r))
    if not found:
        raise DrawingError(f"{where}: {DOOR_SNAP_M} m 안에 붙일 방 벽이 없습니다.")
    found.sort(key=lambda f: f[0])
    if len(found) > 1 and found[1][0] - found[0][0] < 0.01:
        warnings.append(f"{where}: '{found[0][2]['name']}' 와 '{found[1][2]['name']}' 벽이 같은 자리라 앞의 방에 붙였습니다.")
    _, side, room = found[0]
    kind = "exit" if is_exit else "double" if width >= DOUBLE_DOOR_M - 0.001 else "door"
    room.setdefault("doors", []).append(
        {"side": side, "center_m": _r(center), "width_m": _r(width), "kind": kind})


def convert(doc, level: int = 0) -> tuple[list[dict], dict[str, list[float]], list[str]]:
    """도면 → (방 목록, 지점 좌표 {id: [x, y]}, 경고 목록)"""
    warnings: list[str] = []
    k = _scale(doc, warnings)
    msp = doc.modelspace()

    room_entities = _on_layer(msp, "ROOM")
    rects = _read_rects(room_entities, k, warnings)
    if not rects:
        raise DrawingError("ROOM 레이어에 방 사각형이 없습니다. 레이어 이름을 확인해 주세요.")
    size = max(max(r[2] for r in rects) - min(r[0] for r in rects), max(r[3] for r in rects) - min(r[1] for r in rects))
    if not 2 <= size <= 300:
        raise DrawingError(f"건물 크기가 {size:.2f} m 로 나옵니다. 도면 단위(UNITS)를 확인해 주세요.")
    corner = min(r[0] for r in rects), min(r[1] for r in rects)
    if max(map(abs, corner)) > 0.1:
        warnings.append(f"건물 왼쪽 아래가 (0,0) 이 아니라 ({corner[0]:.2f}, {corner[1]:.2f}) 입니다.")
    rooms = _name_rooms(rects, _texts(room_entities, k), level)

    for layer in ("DOOR", "EXIT"):
        for e in _on_layer(msp, layer):
            if e.dxftype() == "LINE":
                ends = [e.dxf.start, e.dxf.end]
            elif e.dxftype() == "LWPOLYLINE" and len(e) == 2:
                ends = list(e.vertices_in_wcs())
            else:
                warnings.append(f"{layer} 레이어의 {e.dxftype()} 은(는) 건너뜁니다. 문은 LINE 하나로 그려 주세요.")
                continue
            a, b = ((p.x * k, p.y * k) for p in ends)
            _attach_door(rooms, a, b, layer == "EXIT", warnings)

    node_entities = _on_layer(msp, "NODE")
    points = [(e.dxf.location.x * k, e.dxf.location.y * k) for e in node_entities if e.dxftype() == "POINT"]
    nodes = {}
    for text, x, y in _texts(node_entities, k):
        near = min(points, key=lambda p: (p[0] - x) ** 2 + (p[1] - y) ** 2, default=None)
        if near and (near[0] - x) ** 2 + (near[1] - y) ** 2 <= 1:
            nodes[text] = [_r(near[0]), _r(near[1])]
        else:
            warnings.append(f"NODE '{text}' 옆에 점(POINT)이 없습니다.")
    return rooms, nodes, warnings


def _title(r: dict) -> str:
    return r["name"] or f"(이름 없음 {r['type']})"


def compare(old: list[dict], new: list[dict]) -> list[str]:
    """바뀐 점을 사람이 읽을 문장으로."""
    def overlap(a, b):
        w = min(a[2], b[2]) - max(a[0], b[0])
        h = min(a[3], b[3]) - max(a[1], b[1])
        return max(w, 0) * max(h, 0) / (_area(a) + _area(b) - max(w, 0) * max(h, 0))

    lines, left = [], list(new)
    for o in old:
        same = [n for n in left if n["name"] == o["name"] and (o["name"] or n["type"] == o["type"])]
        best = max(same, key=lambda n: overlap(o["rect_m"], n["rect_m"]), default=None)
        if best is None or (not o["name"] and overlap(o["rect_m"], best["rect_m"]) == 0):
            lines.append(f"없어짐  {_title(o)} {o['rect_m']}")
            continue
        left.remove(best)
        if max(abs(a - b) for a, b in zip(o["rect_m"], best["rect_m"])) > CHANGED_M:
            lines.append(f"바뀜    {_title(o)} 영역 {o['rect_m']} → {best['rect_m']}")
        if o["type"] != best["type"]:
            lines.append(f"바뀜    {_title(o)} 종류 {o['type']} → {best['type']}")

        def doors(r):
            return sorted((d["side"], d["center_m"], d["width_m"], d["kind"]) for d in r.get("doors", []))
        a, b = doors(o), doors(best)
        if len(a) != len(b) or any(x[0] != y[0] or x[3] != y[3] or abs(x[1] - y[1]) > CHANGED_M
                                   or abs(x[2] - y[2]) > CHANGED_M for x, y in zip(a, b)):
            lines.append(f"바뀜    {_title(o)} 문 {a} → {b}")
    return lines + [f"새로 생김 {_title(n)} {n['rect_m']}" for n in left]


def compare_nodes(old: list[dict], new: dict[str, list[float]]) -> list[str]:
    lines = []
    for n in old:
        if n["id"] not in new:
            lines.append(f"도면에 없음  {n['id']} ({n['name']})")
        elif max(abs(a - b) for a, b in zip(n["pos_m"], new[n["id"]])) > CHANGED_M:
            lines.append(f"위치 다름    {n['id']} {n['pos_m']} → {new[n['id']]}")
    known = {n["id"] for n in old}
    return lines + [f"새 지점      {i} {p}" for i, p in new.items() if i not in known]


def dump(rooms: list[dict]) -> str:
    """지금 rooms.json 처럼 방 하나를 한 줄로."""
    return "[\n" + ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in rooms) + "\n]\n"


def main() -> None:
    data_dir = ROOT / "data" / "buildings" / DATASET
    ap = argparse.ArgumentParser(description="AutoCAD DXF 를 rooms.json 형식으로 바꾸고 지금 값과 비교한다")
    ap.add_argument("dxf", type=Path, nargs="?", default=data_dir / "cad" / f"{data_dir.name}.dxf")
    ap.add_argument("--level", type=int, default=0, help="층 번호 (rooms.json 의 level)")
    ap.add_argument("--apply", action="store_true", help="결과로 rooms.json 을 바꾼다")
    args = ap.parse_args()

    try:
        rooms, nodes, warnings = convert(ezdxf.readfile(args.dxf), args.level)
    except FileNotFoundError:
        raise SystemExit(f"도면 파일이 없습니다: {args.dxf}")
    except (ezdxf.DXFError, DrawingError) as e:
        raise SystemExit(f"도면을 고쳐 주세요: {e}")

    for w in warnings:
        print(f"[주의] {w}")
    print(f"읽음: 영역 {len(rooms)}개, 문 {sum(len(r.get('doors', [])) for r in rooms)}개, 지점 {len(nodes)}개")

    rooms_file = data_dir / "rooms.json"
    diff = compare(json.loads(rooms_file.read_text(encoding="utf-8")), rooms) if rooms_file.exists() else []
    print("\n[방] 지금 rooms.json 과 비교")
    print("\n".join(f"  {d}" for d in diff) or "  차이 없음")
    if nodes:
        diff = compare_nodes(json.loads((data_dir / "nodes.json").read_text(encoding="utf-8")), nodes)
        print("\n[지점] 지금 nodes.json 과 비교 (nodes.json 은 자동으로 바꾸지 않습니다)")
        print("\n".join(f"  {d}" for d in diff) or "  차이 없음")

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(dump(rooms), encoding="utf-8")
    print(f"\n저장: {OUT_FILE}")
    if args.apply:
        rooms_file.write_text(dump(rooms), encoding="utf-8")
        print(f"rooms.json 을 바꿨습니다: {rooms_file}\n서버를 다시 켜야 반영됩니다.")
    else:
        print("rooms.json 은 그대로입니다. 비교 내용이 맞으면 --apply 를 붙여 다시 실행하세요.")


if __name__ == "__main__":
    main()
