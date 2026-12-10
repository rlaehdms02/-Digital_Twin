"""실제 파노라마 사진을 찍기 전에 쓸 '가짜 360° 사진'을 만든다.

panoramas.json 의 yaw_of_north_deg 를 읽어서, 사진 안에 N/E/S/W 방향 표시를 그린다.
화살표 방향이 맞는지 확인하는 용도. 실제 사진을 찍으면 같은 이름(P1.jpg …)으로 덮어쓰면 된다.

사용법 (safeexit 폴더에서):
    python tools/make_placeholder_panos.py
"""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FLOOR_DIR = ROOT / "data" / "buildings" / "bldg01" / "2F"
W, H = 2048, 1024  # 360° 사진(equirectangular)은 가로:세로 = 2:1


def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # 오래된 Pillow
        return ImageFont.load_default()


def yaw_to_x(yaw):
    """Pannellum 기준: 사진 가운데가 yaw 0, 오른쪽으로 갈수록 +"""
    return ((yaw + 180) % 360) / 360 * W


def main():
    panos = json.loads((FLOOR_DIR / "panoramas.json").read_text(encoding="utf-8"))
    out_dir = FLOOR_DIR / "panoramas"
    out_dir.mkdir(exist_ok=True)

    for pano in panos:
        img = Image.new("RGB", (W, H))
        d = ImageDraw.Draw(img)
        # 위쪽 = 천장(밝은 회색), 아래쪽 = 바닥(진한 회색)
        for y in range(H):
            c = 200 - int(y / H * 120)
            d.line([(0, y), (W, y)], fill=(c, c, c + 10))
        d.line([(0, H // 2), (W, H // 2)], fill=(90, 90, 90), width=3)  # 눈높이 선

        # 30도마다 세로선
        for deg in range(0, 360, 30):
            x = deg / 360 * W
            d.line([(x, 0), (x, H)], fill=(150, 150, 160), width=1)

        # 동서남북 표시
        north = pano["yaw_of_north_deg"]
        for label, offset, color in [("N", 0, (200, 40, 40)), ("E", 90, (40, 40, 40)),
                                     ("S", 180, (40, 40, 40)), ("W", 270, (40, 40, 40))]:
            x = yaw_to_x(north + offset)
            d.text((x, H // 2 - 120), label, fill=color, font=font(90), anchor="mm")

        # 노드 이름
        d.text((W // 2, 120), f"{pano['node_id']} (placeholder)", fill=(30, 30, 30), font=font(70), anchor="mm")

        path = out_dir / Path(pano["file"]).name
        img.save(path, quality=85)
        print("생성:", path)


if __name__ == "__main__":
    main()
