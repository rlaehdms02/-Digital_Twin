"""SafeExit QR 코드 생성기

qr_codes.json 을 읽어서 QR 이미지(PNG)와 인쇄용 페이지(HTML)를 만든다.

사용법 (safeexit 폴더에서):
    python tools/make_qr.py --base http://192.168.40.95:8000
    SAFEEXIT_DATA=kh/2F python tools/make_qr.py --base https://...   ← 서버와 같은 데이터로

결과:
    tools/out/qr/QR-2F-01.png ...
    tools/out/qr/print.html   ← 브라우저로 열어서 인쇄
"""
import argparse
import html
import json
import os
from pathlib import Path

import qrcode

ROOT = Path(__file__).resolve().parents[1]
# 서버와 같은 환경 변수로 데이터를 고른다 (기본값 bldg01/2F)
DATASET = os.environ.get("SAFEEXIT_DATA", "bldg01/2F")
DATA_DIR = ROOT / "data" / "buildings" / DATASET
QR_FILE = DATA_DIR / "qr_codes.json"
NODE_FILE = DATA_DIR / "nodes.json"
OUT_DIR = ROOT / "tools" / "out" / "qr"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True, help="서버 주소, 예: http://192.168.40.95:8000")
    args = parser.parse_args()
    base = args.base.rstrip("/")

    qr_codes = json.loads(QR_FILE.read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in json.loads(NODE_FILE.read_text(encoding="utf-8"))}
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    cards = []
    for qr in qr_codes:
        url = f"{base}/app/?t={qr['token']}"

        # QR 이미지 만들기 (오류 정정 H: 일부가 가려지거나 더러워져도 읽힘)
        img = qrcode.make(url, error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=12, border=2)
        png = OUT_DIR / f"{qr['id']}.png"
        img.save(png)

        node = nodes[qr["node_id"]]
        print(f"{qr['id']}  {qr['node_id']:<9} {url}")
        cards.append(f"""
  <div class="card">
    <div class="title">🔥 화재 시 대피 안내</div>
    <img src="{png.name}" alt="{qr['id']}">
    <div class="desc">카메라로 스캔하면<br>가장 안전한 출구를 안내합니다</div>
    <div class="meta">{html.escape(qr['id'])} · {html.escape(node['id'])} {html.escape(node['name'])}</div>
    <div class="mount">설치: {html.escape(qr['mount'])}</div>
  </div>""")

    page = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="UTF-8"><title>SafeExit QR 인쇄</title>
<style>
  body {{ font-family: sans-serif; display: flex; flex-wrap: wrap; gap: 16px; padding: 16px; }}
  .card {{ width: 7cm; border: 2px solid #1d6f42; border-radius: 10px; padding: 10px; text-align: center; page-break-inside: avoid; }}
  .title {{ font-weight: 700; color: #c62828; font-size: 16px; }}
  img {{ width: 5.5cm; height: 5.5cm; }}
  .desc {{ font-size: 13px; }}
  .meta {{ font-size: 11px; color: #555; margin-top: 6px; }}
  .mount {{ font-size: 10px; color: #999; }}
</style></head><body>{''.join(cards)}
</body></html>"""
    (OUT_DIR / "print.html").write_text(page, encoding="utf-8")
    print(f"\n완료 ({DATASET}): {OUT_DIR}")


if __name__ == "__main__":
    main()
