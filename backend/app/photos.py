"""길찾기 현장 사진: data/buildings/<건물>/photos/ 폴더의 사진을 '어느 지점에서 어느 쪽을 본 사진인지' 정리한다.

파일 이름이 곧 설명이다 (따로 적는 json 은 없다)
  P2-P5.jpg : P2 에 서서 P5 로 가는 길을 보고 찍은 사진
  R_D.jpg   : D강의장 안에서 문을 보고 찍은 사진 (방은 문이 하나라 어디로 가든 같은 사진을 쓴다)
"""
from pathlib import Path

from app.routing import find_route

PHOTO_TYPES = {".jpg", ".jpeg", ".png"}


def parse_photo_name(building: dict, stem: str) -> tuple[str, str | None]:
    """'P2-P5' → ('P2', 첫 통로 id), 'R_D' → ('R_D', None). 잘못된 이름이면 ValueError"""
    nodes = building["nodes"]
    start, dash, to = stem.partition("-")
    for node_id in ([start, to] if dash else [start]):
        if node_id not in nodes:
            raise ValueError(f"'{node_id}' 라는 지점이 없습니다")
    if not dash:
        if nodes[start]["type"] != "room":
            raise ValueError(f"복도는 어느 쪽을 봤는지도 적어야 합니다 (예: {start}-P3)")
        return start, None
    route = find_route(building, start, to=to)
    if not route["reachable"] or not route["edges"]:
        raise ValueError(f"{start} 에서 {to} 로 가는 길이 없습니다")
    return start, route["edges"][0]


def load_photos(building: dict, data_dir: Path) -> list[dict]:
    """[{node_id, edge_id(처음 지나는 통로, 방이면 None), url}]. 이름이 잘못된 사진은 건너뛰고 알려 준다"""
    folder = Path(data_dir) / "photos"
    if not folder.is_dir():
        return []
    photos = []
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() not in PHOTO_TYPES:
            continue
        try:
            node_id, edge_id = parse_photo_name(building, path.stem)
        except ValueError as err:
            print(f"[사진 건너뜀] {path.name}: {err}")
            continue
        # ?v= : 사진을 바꾸면 주소도 바뀌어서 폰이 예전 사진을 보여 주지 않는다
        photos.append({"node_id": node_id, "edge_id": edge_id,
                       "url": f"/photo/{path.name}?v={int(path.stat().st_mtime)}"})
    return photos


def shot_list(building: dict) -> list[dict]:
    """찍어야 할 사진 목록: QR 이 붙은 지점마다 한 장 (출구로 갈 때 처음 보는 길)"""
    nodes, shots = building["nodes"], []
    for node_id in dict.fromkeys(q["node_id"] for q in building["qr_by_token"].values()):
        if nodes[node_id]["type"] == "room":
            shots.append({"name": node_id, "where": nodes[node_id]["name"], "look": "나가는 문"})
            continue
        path = find_route(building, node_id)["path"]
        stop = next((n for n in path[1:] if nodes[n]["type"] != "door_front"), None)
        if stop:
            shots.append({"name": f"{node_id}-{stop}", "where": nodes[node_id]["name"],
                          "look": f"{nodes[stop]['name']} 쪽"})
    return shots
