using System;

// 서버(FastAPI) JSON 과 모양을 맞춘 데이터 클래스.
// JsonUtility 는 클래스의 '필드 이름'과 JSON 키가 같으면 자동으로 채워 준다.

[Serializable]
public class NodeData
{
    public string id;      // "P1"
    public string name;    // "서측 복도 끝 (엘리베이터 앞)"
    public string type;    // "corridor", "junction", "exit"
    public string floor;   // "2F", "3F"
    public int level;      // 0 = 2F, 1 = 3F ... (높이 계산용)
    public float[] pos_m;  // [x, y] 도면 좌표 (미터)
}

[Serializable]
public class EdgeData
{
    public string id;      // "E_P1_P2"
    public string from;    // "P1"
    public string to;      // "P2"
    public string kind;    // "corridor", "door", "stairs"
    public float length_m;
    public float width_m;          // 복도 폭 (미터)
    public float[] polyline_flat;  // [x1, y1, x2, y2, ...] 꺾이는 점까지 포함한 통로 모양
}

// 관리자 화재 시나리오 버튼 (데이터 폴더의 scenarios.json)
[Serializable]
public class ScenarioFire
{
    public string node_id;
    public string[] block_edges;
}

[Serializable]
public class ScenarioData
{
    public string label;          // 버튼 글자
    public ScenarioFire[] fires;  // 한 번에 일으킬 화재들
}

// 방의 문: side = 어느 벽(N/S/E/W), center_m = 문 가운데 위치 (N/S 벽이면 x, E/W 벽이면 y)
[Serializable]
public class DoorData
{
    public string side;
    public float center_m;
    public float width_m;
    public string kind;     // door(일반), double(양문), exit(출입구·비상구)
}

// 방 배치 (데이터 폴더의 rooms.json) — 사각형 [x최소, y최소, x최대, y최대] (m)
[Serializable]
public class RoomData
{
    public string name;     // "D강의장"
    public string type;     // office, classroom, toilet, entrance, elevator, info, structure, room, corridor
    public int level;       // 층 (0 = 기본 층)
    public float[] rect_m;
    public DoorData[] doors;
}

[Serializable]
public class BuildingData
{
    public string building_id;
    public string floor_id;
    public string[] floors;  // ["2F", "3F"]
    public NodeData[] nodes;
    public EdgeData[] edges;
    public string[] exits;
    public ScenarioData[] scenarios;
    public RoomData[] rooms;
}

// ---------- WebSocket 으로 받는 실시간 메시지 ----------

[Serializable]
public class InstructionData
{
    public string action;   // "left", "right", "arrive", "stairs_down", "stairs_up"
    public float distance_m;
    public string text;     // "직진 24m 후 좌회전"
}

[Serializable]
public class RouteData
{
    public bool reachable;
    public string start;
    public string exit;
    public string[] path;    // ["P1","P2","P3","P4","Exit_A"]
    public string[] edges;   // ["E_P1_P2", ...]
    public float distance_m;
    public InstructionData[] instructions;
}

[Serializable]
public class FireData
{
    public string node_id;
    public string[] block_edges;
    public string time;
}

// 번진 불꽃을 그릴 자리 (서버가 통로 1m, 방 2m 간격으로 계산해서 보냄)
[Serializable]
public class FirePointData
{
    public string id;
    public float x;        // 도면 좌표 (m)
    public float y;
    public float level;    // 층 (계단 중간이면 0.5 같은 값)
}

// 연기 확산 시뮬레이션 상태 (3단계)
[Serializable]
public class SpreadData
{
    public bool on;            // 확산이 켜져 있는지
    public float sim_t;        // 시뮬레이션 경과 시간 (초)
    public float speed_mps;    // 연기 속도 (m/s)
    public float time_scale;   // 1 = 실제 시간, 5 = 5배 빠르게
}

// AI 화재 감지 기록 (가상 CCTV 영상에서 불을 찾은 결과)
[Serializable]
public class DetectionData
{
    public string id;
    public string camera_id;     // "CAM-01"
    public string camera_name;   // "위쪽 복도 CCTV (사무실 앞)"
    public string node_id;       // 카메라가 보고 있는 위치
    public string status;        // "pending" = 확인 대기, "confirmed" = 화재 등록됨, "dismissed" = 오탐
    public string kind;          // "fire" = 불, "smoke" = 연기
    public float confidence;     // 0 ~ 1
    public string time;
}

[Serializable]
public class StateData
{
    public string[] blocked_edges;   // 불·관리자 차단 + 연기로 막힌 통로 전부
    public string[] smoke_edges;     // 그중 연기로 막힌 통로
    public string[] smoke_nodes;     // 연기가 도착한 위치
    public FireData[] fires;         // 처음 불난 곳
    public string[] fire_nodes;      // 불이 번져서 붙은 위치
    public string[] fire_edges;      // 번진 불로 막힌 통로
    public FirePointData[] fire_points;   // 번진 불꽃을 그릴 자리
    public bool emergency;
    public DetectionData[] detections;    // AI 화재 감지 기록
    public SpreadData spread;
}

// ---------- 관리자·구조대 요약 (GET /summary) ----------

[Serializable]
public class FireSummary
{
    public string node_id;
    public string name;
    public string time;
}

// 불이 번져서 붙은 곳
[Serializable]
public class FireSpreadSummary
{
    public string node_id;
    public string name;
    public float sim_t;      // 확산 시계로 몇 초에 불이 붙었는지
}

[Serializable]
public class NodeSummary
{
    public string id;
    public string name;
    public string floor;
    public bool reachable;    // 출구로 갈 수 있는지
    public string exit;
    public float distance_m;
}

[Serializable]
public class ExitSummary
{
    public string id;
    public string name;
    public string[] reachable_from;   // 이 출구로 대피할 수 있는 위치들
}

// 폰에서 보낸 구조 요청 (POST /help) — 인원 수가 아니라 '이 위치에서 구조 요청' 신호
[Serializable]
public class HelpSummary
{
    public string node_id;
    public string name;
    public string floor;
    public string reason;    // "trapped" = 길 막힘, "smoke" = 연기로 이동 불가
    public bool sound;       // '여기 있어요' 소리를 내고 있는지
    public string time;      // 처음 요청 시각
    public int count;        // 같은 위치에서 보낸 횟수
}

[Serializable]
public class SummaryData
{
    public bool emergency;
    public FireSummary[] fires;
    public FireSpreadSummary[] fire_spread;   // 불이 번진 곳 (먼저 붙은 순서)
    public string[] blocked_edges;
    public string[] smoke_edges;      // 연기로 막힌 통로
    public SpreadData spread;         // 연기 확산 상태
    public NodeSummary[] nodes;
    public string[] trapped;          // 출구로 갈 수 없는 위치 (구조 우선)
    public ExitSummary[] exits;
    public HelpSummary[] help;        // 폰에서 온 구조 요청
}

[Serializable]
public class RouteMessage
{
    public string type;      // "route_update"
    public StateData state;
    public RouteData route;
}
