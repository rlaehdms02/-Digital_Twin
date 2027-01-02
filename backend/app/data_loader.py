import json
import os
from pathlib import Path

# backend/app/data_loader.py 기준으로 두 단계 위 = safeexit/
PROJECT_ROOT = Path(__file__).resolve().parents[2]
BUILDINGS_DIR = PROJECT_ROOT / "data" / "buildings"

# 어떤 데이터를 쓸지 환경 변수로 고른다.
#   기본값        : bldg01/2F    (실제 건물 2층)
#   2개 층 테스트 : test_2floor  (2F + 가상 3F, 계단 2개)
DATASET = os.environ.get("SAFEEXIT_DATA", "bldg01/2F")
DATA_DIR = BUILDINGS_DIR / DATASET


def read_json(data_dir: Path, filename: str):
    with open(data_dir / filename, encoding="utf-8") as f:
        return json.load(f)


def load_assembly(data_dir: Path) -> dict | None:
    """건물 밖 집결지 (assembly.json, 없으면 None).
    temporary 를 false 로 적기 전까지는 임시로 본다. 좌표가 이상하면 빼고 알려 준다 (이름 안내는 계속 나온다)."""
    if not (data_dir / "assembly.json").exists():
        return None
    raw = read_json(data_dir, "assembly.json")
    lat, lng = raw.get("lat"), raw.get("lng")
    numbers = all(isinstance(v, (int, float)) for v in (lat, lng))
    if not (numbers and 33 <= lat <= 39 and 124 <= lng <= 132):      # 우리나라 범위
        if lat is not None or lng is not None:
            print(f"[집결지 좌표 무시] lat={lat!r}, lng={lng!r}: lat 은 37.xx, lng 는 127.xx 처럼 따옴표 없이 적어 주세요")
        lat = lng = None
    return {
        "name": raw["name"],
        "guide": raw.get("guide", ""),
        "lat": lat,
        "lng": lng,
        "temporary": raw.get("temporary", True),
    }


def load_building(data_dir: Path | None = None) -> dict:
    data_dir = Path(data_dir) if data_dir else DATA_DIR
    nodes = read_json(data_dir, "nodes.json")
    edges = read_json(data_dir, "edges.json")
    qr_codes = read_json(data_dir, "qr_codes.json")

    # 층 정보가 없는 예전 데이터는 모두 0층(=2F) 으로 본다
    for n in nodes:
        n.setdefault("level", 0)
        n.setdefault("floor", "2F")

    # 관리자 화재 시나리오 버튼 목록 (없으면 빈 목록)
    scenarios = read_json(data_dir, "scenarios.json") if (data_dir / "scenarios.json").exists() else []

    # 방 배치 (Unity 에서 방 바닥·이름을 그리는 용도, 없으면 빈 목록)
    rooms = read_json(data_dir, "rooms.json") if (data_dir / "rooms.json").exists() else []

    # 가상 CCTV 목록: 카메라 → 보고 있는 위치, 불이 나면 막을 통로 (AI 화재 감지용, 없으면 빈 목록)
    cameras = read_json(data_dir, "cameras.json") if (data_dir / "cameras.json").exists() else []

    return {
        "scenarios": scenarios,
        "cameras": {c["id"]: c for c in cameras},
        "rooms": rooms,
        "assembly": load_assembly(data_dir),
        "dataset": data_dir.relative_to(BUILDINGS_DIR).as_posix() if data_dir.is_relative_to(BUILDINGS_DIR) else str(data_dir),
        "nodes": {n["id"]: n for n in nodes},
        "edges": {e["id"]: e for e in edges},
        "qr_by_token": {q["token"]: q for q in qr_codes},
    }
