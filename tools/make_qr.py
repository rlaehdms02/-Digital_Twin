"""SafeExit QR 코드 생성기

qr_codes.json 을 읽어서 QR 이미지(PNG)와 인쇄용 페이지(HTML)를 만든다.
PNG 아래에는 QR 번호와 위치 이름을 같이 써 넣는다 (어느 QR 이 어디 것인지 바로 알 수 있게).

사용법 (safeexit 폴더에서):
    python tools/make_qr.py --base http://192.168.40.95:8000
    SAFEEXIT_DATA=kh/2F python tools/make_qr.py --base https://...   ← 서버와 같은 데이터로

결과:
    tools/out/qr/QR-KH-01.png ...   (아래에 위치 이름 · QR 번호 · 설치 위치)
    tools/out/qr/print.html         ← 브라우저로 열어서 인쇄
"""
import argparse
import html
import json
import os
from pathlib import Path

import qrcode
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
# 서버와 같은 환경 변수로 데이터를 고른다 (기본값 bldg01/2F)
DATASET = os.environ.get("SAFEEXIT_DATA", "bldg01/2F")
DATA_DIR = ROOT / "data" / "buildings" / DATASET
QR_FILE = DATA_DIR / "qr_codes.json"
NODE_FILE = DATA_DIR / "nodes.json"
OUT_DIR = ROOT / "tools" / "out" / "qr"

# 한글 글꼴: WSL 에서는 Windows 의 맑은 고딕을 그대로 쓸 수 있다. 없으면 리눅스 글꼴을 찾는다.
FONT_CANDIDATES = [
    "/mnt/c/Windows/Fonts/malgunbd.ttf",
    "/mnt/c/Windows/Fonts/malgun.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
]


def find_font_path():
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return path
    return None


def place_name(node):
    """QR 아래에 쓸 위치 이름: 방 안이면 '… 안'을 붙인다"""
    return f"{node['name']} 안" if node["type"] == "room" else node["name"]


def add_label(qr_img, lines, font_path):
    """QR 그림 아래에 글자 줄을 붙인 새 그림을 만든다.
    lines = [(글자, 크기), ...] — 그림 폭보다 길면 글자 크기를 줄여서 한 줄에 맞춘다"""
    qr_img = qr_img.convert("RGB")
    w, h = qr_img.size
    probe = ImageDraw.Draw(qr_img)
    fitted = []
    for text, size in lines:
        font = ImageFont.truetype(font_path, size)
        while probe.textlength(text, font=font) > w - 24 and size > 12:
            size -= 2
            font = ImageFont.truetype(font_path, size)
        fitted.append((text, font, font.getbbox("가Ag")[3] + 10))
    out = Image.new("RGB", (w, h + sum(lh for _, _, lh in fitted) + 12), "white")
    out.paste(qr_img, (0, 0))
    draw = ImageDraw.Draw(out)
    y = h + 2
    for text, font, lh in fitted:
        x = (w - draw.textlength(text, font=font)) / 2
        draw.text((x, y), text, font=font, fill="black")
        y += lh
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True, help="서버 주소, 예: http://192.168.40.95:8000")
    args = parser.parse_args()
    base = args.base.rstrip("/")

    qr_codes = json.loads(QR_FILE.read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in json.loads(NODE_FILE.read_text(encoding="utf-8"))}
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    font_path = find_font_path()
    if font_path is None:
        print("⚠ 한글 글꼴을 못 찾아서 PNG 에 이름을 못 씁니다 (print.html 에는 나옵니다)")

    cards = []
    for qr in qr_codes:
        url = f"{base}/app/?t={qr['token']}"
        node = nodes[qr["node_id"]]

        # QR 이미지 만들기 (오류 정정 H: 일부가 가려지거나 더러워져도 읽힘)
        img = qrcode.make(url, error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=12, border=2)
        if font_path is not None:
            img = add_label(img, [(place_name(node), 36), (qr["id"], 24), (f"설치: {qr['mount']}", 20)], font_path)
        png = OUT_DIR / f"{qr['id']}.png"
        img.save(png)

        print(f"{qr['id']}  {qr['node_id']:<9} {place_name(node):<24} {url}")
        cards.append(f"""
  <div class="card">
    <div class="title">🔥 화재 시 대피 안내</div>
    <div class="place">{html.escape(place_name(node))}</div>
    <img src="{png.name}" alt="{qr['id']}">
    <div class="desc">카메라로 스캔하면<br>가장 안전한 출구를 안내합니다</div>
    <div class="meta">{html.escape(qr['id'])} · {html.escape(node['id'])}</div>
    <div class="mount">설치: {html.escape(qr['mount'])}</div>
  </div>""")

    page = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="UTF-8"><title>SafeExit QR 인쇄</title>
<style>
  body {{ font-family: sans-serif; display: flex; flex-wrap: wrap; gap: 16px; padding: 16px; }}
  .card {{ width: 7cm; border: 2px solid #1d6f42; border-radius: 10px; padding: 10px; text-align: center; page-break-inside: avoid; }}
  .title {{ font-weight: 700; color: #c62828; font-size: 16px; }}
  .place {{ font-weight: 700; font-size: 18px; margin-top: 4px; }}
  img {{ width: 5.5cm; }}
  .desc {{ font-size: 13px; }}
  .meta {{ font-size: 11px; color: #555; margin-top: 6px; }}
  .mount {{ font-size: 10px; color: #999; }}
</style></head><body>{''.join(cards)}
</body></html>"""
    (OUT_DIR / "print.html").write_text(page, encoding="utf-8")
    print(f"\n완료 ({DATASET}): {OUT_DIR}")


if __name__ == "__main__":
    main()
