"""현장 사진을 길찾기 화면용으로 줄여서 넣는 도구

  폰으로 찍은 사진(5~10 MB) → 가로세로 최대 1280 px, 수백 KB 로 줄이고
  사진 속에 숨어 있는 정보(찍은 위치 GPS, 시각, 기종)를 지운 다음 건물 데이터 폴더에 넣는다.

사용법 (backend/.venv 를 켠 상태, 저장소 맨 위 폴더에서):
  1. 사진 이름을 P2-P5.jpg 처럼 바꿔서 tools/out/photos 폴더에 넣는다 (이 폴더는 git 에 올라가지 않는다)
  2. python tools/add_photos.py
  3. 서버를 껐다 켠다

찍을 사진 목록만 보려면 그냥 2번을 실행하면 된다.
"""
import argparse
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.data_loader import BUILDINGS_DIR, load_building   # noqa: E402
from app.photos import PHOTO_TYPES, parse_photo_name, shot_list   # noqa: E402

MAX_PX = 1280
QUALITY = 80


def fix_case(stem: str, node_ids) -> str:
    """p2-p5 처럼 소문자로 적어도 P2-P5 로 고쳐 준다"""
    by_lower = {n.lower(): n for n in node_ids}
    return "-".join(by_lower.get(part.strip().lower(), part) for part in stem.split("-"))


def convert(src: Path, dst: Path) -> None:
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")   # 폰을 돌려 찍은 사진을 바로 세운다
        im.thumbnail((MAX_PX, MAX_PX))
        clean = Image.new("RGB", im.size)                 # 새 그림에 옮겨 그려서 위치 정보를 남기지 않는다
        clean.paste(im)
    dst.parent.mkdir(parents=True, exist_ok=True)
    clean.save(dst, "JPEG", quality=QUALITY, optimize=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="현장 사진을 줄여서 길찾기 데이터에 넣기")
    ap.add_argument("--src", type=Path, default=ROOT / "tools" / "out" / "photos", help="찍은 사진이 있는 폴더")
    ap.add_argument("--data", default="kh/2F", help="건물 데이터 (기본 kh/2F)")
    args = ap.parse_args()

    data_dir = BUILDINGS_DIR / args.data
    building = load_building(data_dir)
    out_dir = data_dir / "photos"
    args.src.mkdir(parents=True, exist_ok=True)

    failed = 0
    for src in sorted(args.src.iterdir()):
        ext = src.suffix.lower()
        if ext in (".heic", ".heif"):
            print(f"[안 됨] {src.name}: 아이폰 HEIC 사진입니다. 설정 > 카메라 > 포맷 > '높은 호환성'으로 바꾸고 다시 찍거나 JPG 로 바꿔 주세요")
            failed += 1
            continue
        if ext not in PHOTO_TYPES:
            continue
        stem = fix_case(src.stem, building["nodes"])
        try:
            parse_photo_name(building, stem)
            dst = out_dir / f"{stem}.jpg"
            convert(src, dst)
        except (ValueError, OSError) as err:
            print(f"[안 됨] {src.name}: {err}")
            failed += 1
            continue
        print(f"[넣음] {dst.name}  {src.stat().st_size // 1024} KB → {dst.stat().st_size // 1024} KB")

    print("\n찍을 사진 목록")
    shots = shot_list(building)
    done = 0
    for s in shots:
        ok = (out_dir / f"{s['name']}.jpg").exists()
        done += ok
        print(f"  {'[있음]' if ok else '[없음]'} {s['name']}.jpg : {s['where']}에 서서 {s['look']}을 보고")
    print(f"{len(shots)}장 중 {done}장 있음. 없는 곳은 폰에 임시 그림이 나옵니다")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
