# SafeExit — 실내 화재 대피 디지털 트윈

화재가 났을 때 대피자가 **QR코드를 스캔해 현재 위치를 인식**하고, 연기와 차단 구역을 피한 **가장 안전한 출구 경로**를 360도 파노라마와 방향 화살표로 안내받는 서비스입니다.
관리자는 Unity 3D 관제 화면에서 화재 위치, 위험 구역, 대피 경로를 한눈에 확인합니다.

> 공식 소방 설비, 비상조명, 안내방송을 대체하지 않는 보조 도구입니다.

## 주요 기능

- **QR 위치 인식**: 별도 앱 설치 없이 QR 스캔만으로 현재 위치 확인
- **동적 경로 계산**: 화재나 통로 차단이 발생하면 우회 경로를 다시 계산
- **실시간 전송**: WebSocket으로 변경된 경로를 즉시 전달
- **파노라마 안내**: 실제 복도 사진 위에 방향 화살표 표시 (예정)
- **3D 관제**: Unity에서 화재, 연기, 경로, 인원 위치 시각화 (예정)

## 아키텍처

![아키텍처](docs/images/architecture.png)

## ERD

![ERD](docs/images/erd.png)

## 기술 스택

| 영역 | 기술 |
|---|---|
| 서버 | Python, FastAPI, WebSocket, NetworkX |
| 모바일 웹 (예정) | PWA, Pannellum 또는 Three.js |
| 3D 관제 (예정) | Unity 6, C# |
| 공간 데이터 | 피난안내도 기반 노드·엣지 그래프 (JSON) |

## 폴더 구조

```text
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI 서버
│   │   ├── routing.py       # 경로 계산
│   │   ├── state.py         # 화재·차단 상태 관리
│   │   ├── ws.py            # WebSocket 실시간 전송
│   │   └── data_loader.py   # 건물 데이터 로딩
│   └── tests/               # API 테스트
├── data/buildings/bldg01/2F/
│   ├── nodes.json           # 이동 지점
│   ├── edges.json           # 통로
│   └── qr_codes.json        # QR 위치
├── docs/images/             # ERD, 아키텍처
└── history.md               # 기획 및 의사결정 기록
```

## 실행 방법

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload
```

실행 후 http://localhost:8000/docs 에서 API 문서를 확인할 수 있습니다.

```bash
pytest          # 테스트 실행
```

## 진행 상황

- [x] 기획 및 범위 확정 (건물 2층 1개 층, 출구 1개 MVP)
- [x] 노드·엣지 그래프 데이터 구조
- [x] FastAPI 경로 계산 서버
- [ ] 모바일 파노라마 대피 뷰어
- [ ] Unity 3D 관제 화면
- [ ] YOLO 기반 연기·화염 감지 (확장)

기획 배경과 설계 결정 과정은 [history.md](history.md)에 정리되어 있습니다.
