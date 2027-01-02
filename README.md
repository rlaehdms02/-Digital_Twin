# SafeExit

피난안내도 기반 실내 화재 대피 디지털 트윈 (8주 MVP)

> SafeExit는 공식 소방 설비·비상방송을 **대체하지 않는 보조 도구**입니다.

- **대피자**: 벽의 QR 스캔 → 모바일 웹(PWA)에서 현재 위치 인식 → 가장 안전한 출구까지 화살표·음성·진동 안내 (앱 설치 없음)
- **관리자**: Unity 6 3D 관제 화면에서 화재 위치, 차단 구역, 대피 경로, 고립 노드 확인 + 화재 시나리오 입력
- 피난안내도 사진 + 실측 1곳만으로 건물 데이터 구축 (CAD 불필요)

## 시스템 구조
```text
[피난안내도 사진 + 실측 1곳] → [노드·엣지 JSON + 방 배치 JSON]
        ↓
[FastAPI 서버 (NetworkX 경로 계산, WebSocket 실시간 전송)]
        ↓                                   ↓
[모바일 PWA (QR → 경로 안내)]          [Unity 6 관제 화면]
```

## 폴더 구조
```text
backend/     FastAPI 서버 (app/, tests/)
data/        건물 데이터 (bldg01/2F, test_2floor, kh/2F)
frontend/    모바일 PWA (index.html, app.js, sw.js)
tools/       QR 생성 등 도구
docs/        데모 시나리오, 보류 아이디어
unity/       Unity 6 관제 프로젝트 (unity/SafeExit)
```

## 실행 방법
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest                      # 114 passed (AI 패키지를 안 깔았으면 2개는 skipped)
SAFEEXIT_DATA=kh/2F uvicorn app.main:app --host 0.0.0.0 --port 8000
```
- 폰 뷰어: `http://<PC IP>:8000/app/?t=<QR 토큰>`
- Unity: `unity/SafeExit` 를 Unity 6000.6.9f1로 열고 SampleScene에서 Play

### 데이터셋 (`SAFEEXIT_DATA`)
| 값 | 설명 |
|---|---|
| `bldg01/2F` | 기본값, 초기 가상 데이터 (테스트용) |
| `test_2floor` | 2개 층, 계단 2개 — 우회 경로 시연용 |
| `kh/2F` | 실제 건물 (KH정보교육원 2층) |

### 환경변수
- `SAFEEXIT_ADMIN_TOKEN`: `/event/*` 관리자 API 토큰 (`X-Admin-Token` 헤더). **커밋 금지**

### AI 화재 감지 데모 (가상 CCTV)
영상 파일에서 YOLOv8 모델이 불을 찾으면 관제 화면에 화재가 뜬다. 실제 CCTV·센서와 연결하지 않으며, 공식 화재 감지기를 대신하지 않는다.
```bash
pip install -r tools/requirements-ai.txt
python tools/fire_detect.py tools/out/ai/dorm_fire.mp4 --camera CAM-03             # 감지하면 바로 화재로 등록
python tools/fire_detect.py tools/out/ai/dorm_fire.mp4 --camera CAM-03 --confirm   # 관제실이 확인 버튼을 눌러야 등록
```
- 카메라 목록: `data/buildings/kh/2F/cameras.json`
- 모델: [StandardL/FireYolov8.NET](https://github.com/StandardL/FireYolov8.NET)의 `FireDetect.onnx` (**AGPL-3.0**). 저장소에 넣지 않고 `tools/out/ai/fire_yolov8.onnx`로 받아서 쓴다
- 시험 영상: NIST(미국 국립표준기술연구소) [기숙사 방 화재 실험](https://www.nist.gov/node/1924196)의 "How sprinklers and closed doors affect dorm fires"에서 방 화면만 60초 잘라 씀. 실제 KH정보교육원 영상이 아니다 (영상 제공: NIST)

## 주요 기능
- 가장 가까운 안전 출구 경로 + 안내 문장 ("직진 12m 후 좌회전")
- 화재 입력 시 경로 재계산, WebSocket으로 폰에 즉시 전송
- 화재 모드: 빨간 화면, 큰 화살표, 음성·진동, Wake Lock
- 평상시 길찾기 + 파노라마 + 자이로 연동
- 오프라인 캐시 (service worker)
- 관리자·구조대 요약 (`/summary`): 고립 노드, 출구별 도달 노드
- 119 버튼은 기본 데모 모드

## API
| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/building` | 노드·엣지·시나리오·방 배치 |
| POST | `/scan` | QR 토큰 → 노드 |
| GET | `/route/{node_id}` | 안전 출구 경로 (`?to=` 길찾기) |
| GET | `/summary` | 관리자·구조대 요약 |
| POST | `/event/fire`, `/event/block`, `/event/unblock`, `/event/reset` | 🔒 관리자 |
| POST | `/event/detection`, `/event/detection/{id}/confirm`, `/event/detection/{id}/dismiss` | 🔒 AI 화재 감지 알림, 확정, 오탐 취소 |
| WS | `/ws/{node_id}` | 실시간 경로·화재 알림 |

## 로드맵
- 실제 파노라마 촬영, QR 부착
- 실제 CCTV·센서·BLE 연동 (MVP 이후)
