"""영상 파일에서 불을 찾아 관제 서버에 알리는 도구 (AI 화재 감지 데모)

  영상 파일 → YOLOv8 모델이 0.5초마다 한 장씩 검사 → 연속으로 불이 보이면 → POST /event/detection

  · 가상 CCTV 데모다. 진짜 CCTV·센서와 연결하지 않으며, 공식 화재 감지기를 대신하지 않는다
  · 한 장만 보고 울리지 않는다: 최근 WINDOW 장 중 NEED 장 이상에서 불(또는 연기)이 보여야 울린다
  · 관리자 토큰은 환경 변수 SAFEEXIT_ADMIN_TOKEN 에서 읽는다 (화면에 찍지 않는다)

사용 예 (backend/.venv 를 켠 상태, 저장소 맨 위 폴더에서):
  python tools/fire_detect.py tools/out/ai/fire.mp4 --camera CAM-01
  python tools/fire_detect.py 영상.mp4 --camera CAM-02 --confirm   # 관제실이 확인 버튼을 눌러야 화재로 등록
  python tools/fire_detect.py 영상.mp4 --dry-run --fast            # 서버에 보내지 않고 감지 결과만 보기
"""
import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path

import cv2
import numpy as np

OUT_DIR = Path(__file__).resolve().parent / "out" / "ai"   # git 에 올라가지 않는 폴더
MODEL_PATH = OUT_DIR / "fire_yolov8.onnx"
KINDS = ("fire", "smoke")          # 모델의 0번 = 불, 1번 = 연기
KOREAN = {"fire": "불", "smoke": "연기"}
INPUT_SIZE = 640
THRESHOLD = 0.4                    # 확률이 이 값 이상이면 '보인다'고 친다
WINDOW, NEED = 6, 4                # 최근 6장 중 4장 이상
STEP_S = 0.5                       # 영상 시간으로 몇 초마다 검사할지


def letterbox(img: np.ndarray, size: int = INPUT_SIZE) -> tuple[np.ndarray, float]:
    """비율을 유지한 채 size x size 안에 넣는다 (남는 곳은 회색). (이미지, 줄인 비율)"""
    h, w = img.shape[:2]
    ratio = size / max(h, w)
    small = cv2.resize(img, (max(1, round(w * ratio)), max(1, round(h * ratio))))
    canvas = np.full((size, size, 3), 114, np.uint8)
    canvas[:small.shape[0], :small.shape[1]] = small
    return canvas, ratio


def best_box(output: np.ndarray, ratio: float) -> dict:
    """모델 출력 (6, N) = [가운데x, 가운데y, 폭, 높이, 불 확률, 연기 확률] 에서 확률이 가장 높은 상자 하나"""
    scores = output[4:6]
    kind_i, col = np.unravel_index(int(scores.argmax()), scores.shape)
    cx, cy, w, h = output[:4, col] / ratio
    return {
        "kind": KINDS[kind_i],
        "confidence": float(scores[kind_i, col]),
        "box": [int(cx - w / 2), int(cy - h / 2), int(cx + w / 2), int(cy + h / 2)],
    }


class FireModel:
    def __init__(self, path: Path):
        import onnxruntime
        self.session = onnxruntime.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name

    def detect(self, frame: np.ndarray) -> dict:
        img, ratio = letterbox(frame)
        x = img[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255   # BGR → RGB, 0~1
        return best_box(self.session.run(None, {self.input_name: x})[0][0], ratio)


class AlarmJudge:
    """한 장짜리 오탐을 거르기: 최근 window 장 중 need 장 이상에서 보이면 True"""

    def __init__(self, threshold: float = THRESHOLD, window: int = WINDOW, need: int = NEED):
        self.threshold, self.need = threshold, need
        self.recent: deque[bool] = deque(maxlen=window)

    def add(self, confidence: float) -> bool:
        self.recent.append(confidence >= self.threshold)
        return self.recent[-1] and sum(self.recent) >= self.need


def draw(frame: np.ndarray, found: dict) -> np.ndarray:
    img = frame.copy()
    x1, y1, x2, y2 = found["box"]
    thick = max(2, img.shape[1] // 300)
    cv2.rectangle(img, (x1, y1), (x2, y2), (0, 0, 255), thick)
    cv2.putText(img, f"{found['kind']} {found['confidence']:.0%}", (max(0, x1), max(24, y1 - 8)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
    return img


def to_jpeg(img: np.ndarray, width: int = 480) -> bytes:
    h, w = img.shape[:2]
    if w > width:
        img = cv2.resize(img, (width, round(h * width / w)))
    ok, data = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    if not ok:
        raise RuntimeError("사진을 만들지 못했습니다")
    return data.tobytes()


def send(server: str, body: dict) -> dict:
    req = urllib.request.Request(server.rstrip("/") + "/event/detection", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          "X-Admin-Token": os.environ.get("SAFEEXIT_ADMIN_TOKEN", "")})
    with urllib.request.urlopen(req, timeout=10) as res:
        return json.load(res)


def explain(e: Exception) -> str:
    """서버로 보내기에 실패한 까닭을 쉬운 말로"""
    if isinstance(e, urllib.error.HTTPError):
        if e.code == 401:
            return "관리자 토큰이 틀렸습니다. 서버와 이 창의 SAFEEXIT_ADMIN_TOKEN 이 같아야 합니다"
        try:
            detail = json.load(e).get("detail", "")
        except ValueError:
            detail = ""
        return f"서버가 거절했습니다 ({e.code}) {detail}"
    return "서버에 연결할 수 없습니다. 서버(uvicorn)가 켜져 있는지 확인하세요"


def watch(video: Path, model, judge: AlarmJudge, fast: bool = False, log=print):
    """영상을 보면서 (시각, 찾은 것, 그 장면) 을 돌려준다. 끝까지 불이 없으면 None"""
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise SystemExit(f"영상을 열 수 없습니다: {video}")
    fps = cap.get(cv2.CAP_PROP_FPS)
    fps = fps if 1 <= fps <= 240 else 30.0
    every = max(1, round(fps * STEP_S))
    started, index = time.monotonic(), 0
    try:
        while cap.grab():
            if index % every == 0:
                ok, frame = cap.retrieve()
                if ok:
                    t = index / fps
                    if not fast:   # 실제 CCTV 처럼 영상 시간에 맞춰 천천히 본다
                        time.sleep(max(0.0, t - (time.monotonic() - started)))
                    found = model.detect(frame)
                    alarm = judge.add(found["confidence"])
                    seen = f"{KOREAN[found['kind']]} 보임" if judge.recent[-1] else "이상 없음"
                    log(f"  {t:5.1f}초  {seen}  (확률 {found['confidence']:.0%})")
                    if alarm:
                        return t, found, frame
            index += 1
        if index == 0:
            raise SystemExit(f"영상에 읽을 수 있는 장면이 없습니다: {video}")
        return None
    finally:
        cap.release()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="영상 파일에서 불을 찾아 관제 서버에 알린다")
    p.add_argument("video", type=Path)
    p.add_argument("--camera", default="CAM-01", help="어느 가상 CCTV 의 영상인지 (cameras.json 의 id)")
    p.add_argument("--server", default="http://localhost:8000")
    p.add_argument("--model", type=Path, default=MODEL_PATH)
    p.add_argument("--threshold", type=float, default=THRESHOLD)
    p.add_argument("--confirm", action="store_true", help="바로 화재로 등록하지 않고 관제실의 확인을 기다린다")
    p.add_argument("--fast", action="store_true", help="영상 시간에 맞추지 않고 최대한 빨리 검사")
    p.add_argument("--dry-run", action="store_true", help="서버에 보내지 않는다")
    a = p.parse_args(argv)

    for path, what in ((a.video, "영상"), (a.model, "AI 모델")):
        if not path.is_file():
            print(f"{what} 파일이 없습니다: {path}")
            return 2

    print(f"[{a.camera}] {a.video.name} 감시 시작")
    result = watch(a.video, FireModel(a.model), AlarmJudge(a.threshold), a.fast)
    if result is None:
        print("영상 끝: 화재가 감지되지 않았습니다")
        return 0

    t, found, frame = result
    jpeg = to_jpeg(draw(frame, found))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    shot = OUT_DIR / f"detected_{a.camera}.jpg"
    shot.write_bytes(jpeg)
    print(f"화재 감지! 영상 {t:.1f}초, {KOREAN[found['kind']]}, 확률 {found['confidence']:.0%}  (사진: {shot})")
    if a.dry_run:
        return 0
    try:
        r = send(a.server, {"camera_id": a.camera, "kind": found["kind"], "confidence": found["confidence"],
                            "auto": not a.confirm, "image_b64": base64.b64encode(jpeg).decode()})
    except (urllib.error.URLError, TimeoutError) as e:
        print("전송 실패:", explain(e))
        return 1
    print("관제 화면에 알렸습니다:",
          "화재로 자동 등록됨" if r["status"] == "confirmed" else "관제실 확인을 기다리는 중")
    return 0


if __name__ == "__main__":
    sys.exit(main())
