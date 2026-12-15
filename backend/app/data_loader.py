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


def load_building(data_dir: Path | None = None) -> dict:
    data_dir = Path(data_dir) if data_dir else DATA_DIR
    nodes = read_json(data_dir, "nodes.json")
    edges = read_json(data_dir, "edges.json")
    qr_codes = read_json(data_dir, "qr_codes.json")

    # 층 정보가 없는 예전 데이터는 모두 0층(=2F) 으로 본다
    for n in nodes:
        n.setdefault("level", 0)
        n.setdefault("floor", "2F")

    return {
        "dataset": data_dir.relative_to(BUILDINGS_DIR).as_posix() if data_dir.is_relative_to(BUILDINGS_DIR) else str(data_dir),
        "nodes": {n["id"]: n for n in nodes},
        "edges": {e["id"]: e for e in edges},
        "qr_by_token": {q["token"]: q for q in qr_codes},
    }
