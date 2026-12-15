using System.Collections;
using System.Collections.Generic;
using System.Text;
using UnityEngine;
using UnityEngine.Networking;

// 관제 화면 왼쪽 위의 관리자 버튼. /docs 대신 여기서 화재·차단·리셋을 보낸다.
// 건물에 3F 노드(Q1~Q3)가 있으면 2개 층 테스트용 시나리오와 층 보기 버튼도 나온다.
public class AdminPanel : MonoBehaviour
{
    public string serverUrl = "http://localhost:8000";
    [Tooltip("서버의 SAFEEXIT_ADMIN_TOKEN 과 같은 값 (서버에서 안 쓰면 비워 둠)")]
    public string adminToken = "";
    public LiveClient live;
    public BuildingView building;

    [Header("패널 크기 (0 = 화면 크기에 맞춰 자동)")]
    [Range(0f, 4f)] public float uiScale = 0f;

    string lastResult = "";
    int floorIndex = 0;   // 0 = 전체, 1 = 첫 번째 층, ...
    int watchIndex = -1;

    void Start()
    {
        if (live == null) live = FindAnyObjectByType<LiveClient>();
        if (building == null) building = FindAnyObjectByType<BuildingView>();
    }

    bool HasNode(string id) =>
        building != null && building.Data != null && System.Array.Exists(building.Data.nodes, n => n.id == id);

    void OnGUI()
    {
        // 화면이 클수록 패널도 크게 (기준: 세로 720px 화면에서 1배)
        float scale = uiScale > 0f ? uiScale : Mathf.Clamp(Screen.height / 720f, 1f, 3f);
        GUI.matrix = Matrix4x4.Scale(new Vector3(scale, scale, 1f));

        GUILayout.BeginArea(new Rect(10, 10, 320, 700));
        GUILayout.BeginVertical("box");

        GUILayout.Label("SafeExit 관제 · 관리자");
        GUILayout.Label(live != null && live.Connected ? "[실시간 연결됨]" : "[연결 안 됨]");
        GUILayout.Space(6);

        // ---------- 2F 시나리오 ----------
        if (GUILayout.Button("시나리오 1: P2 근처 화재", GUILayout.Height(30)))
            StartCoroutine(Post("/event/fire", "{\"node_id\":\"P2\",\"block_edges\":[\"E_P2_P3\"]}"));
        if (GUILayout.Button("시나리오 2: P5 근처 화재", GUILayout.Height(30)))
            StartCoroutine(Post("/event/fire", "{\"node_id\":\"P5\",\"block_edges\":[\"E_P5_P3\"]}"));
        if (GUILayout.Button("시나리오 3: 출구 앞 화재", GUILayout.Height(30)))
            StartCoroutine(Post("/event/fire", "{\"node_id\":\"P4\",\"block_edges\":[\"E_P4_EXIT\"]}"));

        // ---------- 3F 시나리오 (2개 층 테스트 데이터일 때만) ----------
        if (HasNode("Q3"))
        {
            if (GUILayout.Button("시나리오 4: 3F 동측 계단 화재", GUILayout.Height(30)))
                StartCoroutine(Post("/event/fire", "{\"node_id\":\"Q3\",\"block_edges\":[\"E_ST_E\"]}"));
            if (GUILayout.Button("시나리오 5: 3F 계단 2곳 모두 화재", GUILayout.Height(30)))
            {
                StartCoroutine(Post("/event/fire", "{\"node_id\":\"Q3\",\"block_edges\":[\"E_ST_E\"]}"));
                StartCoroutine(Post("/event/fire", "{\"node_id\":\"Q1\",\"block_edges\":[\"E_ST_W\"]}"));
            }
        }

        GUILayout.Space(6);
        if (GUILayout.Button("리셋 (평상시)", GUILayout.Height(30)))
            StartCoroutine(Post("/event/reset", "{}"));

        DrawFloorSelector();
        DrawWatchSelector();

        GUILayout.Space(8);
        DrawStatus();
        if (lastResult != "") GUILayout.Label(lastResult);

        GUILayout.EndVertical();
        GUILayout.EndArea();
    }

    // ---------- 층 보기: 전체 / 2F / 3F ----------
    void DrawFloorSelector()
    {
        if (building == null || building.Data == null || building.Data.floors == null) return;
        if (building.Data.floors.Length < 2) return;   // 한 층뿐이면 필요 없음

        GUILayout.Space(6);
        GUILayout.Label("층 보기");
        var labels = new List<string> { "전체" };
        labels.AddRange(building.Data.floors);

        int picked = GUILayout.SelectionGrid(floorIndex, labels.ToArray(), labels.Count, GUILayout.Height(26));
        if (picked != floorIndex)
        {
            floorIndex = picked;
            if (picked == 0) building.ShowLevel(-1);
            else
            {
                string floor = building.Data.floors[picked - 1];
                NodeData any = System.Array.Find(building.Data.nodes, n => n.floor == floor);
                building.ShowLevel(any != null ? any.level : -1);
            }
        }
    }

    // ---------- 기준 위치 (이 위치에서의 대피 경로를 보여 줌) ----------
    void DrawWatchSelector()
    {
        if (live == null || building == null || building.Data == null) return;

        var ids = new List<string>();
        foreach (NodeData n in building.Data.nodes)
            if (n.type != "exit") ids.Add(n.id);

        if (watchIndex < 0) watchIndex = System.Math.Max(0, ids.IndexOf(live.watchNode));

        GUILayout.Space(6);
        GUILayout.Label("기준 위치");
        int picked = GUILayout.SelectionGrid(watchIndex, ids.ToArray(), 5, GUILayout.Height(ids.Count > 5 ? 52 : 26));
        if (picked != watchIndex)
        {
            watchIndex = picked;
            live.Watch(ids[picked]);
        }
    }

    void DrawStatus()
    {
        if (live == null || live.Latest == null) { GUILayout.Label("상황 정보 대기 중…"); return; }

        RouteData r = live.Latest.route;
        StateData s = live.Latest.state;
        GUILayout.Label(s.emergency ? "상태: 화재 발생" : "상태: 평상시");
        GUILayout.Label($"기준 위치: {r.start}");
        if (r.reachable)
        {
            GUILayout.Label($"대피 경로: {string.Join(" → ", r.path)} ({r.distance_m:0}m)");
            if (r.instructions != null && r.instructions.Length > 0)
                GUILayout.Label($"첫 안내: {r.instructions[0].text}");
        }
        else
            GUILayout.Label("경고: 출구 진입 불가 - 구조 요청 필요");
    }

    IEnumerator Post(string path, string json)
    {
        using (var req = new UnityWebRequest(serverUrl + path, "POST"))
        {
            req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(json));
            req.downloadHandler = new DownloadHandlerBuffer();
            req.SetRequestHeader("Content-Type", "application/json");
            if (!string.IsNullOrEmpty(adminToken)) req.SetRequestHeader("X-Admin-Token", adminToken);
            yield return req.SendWebRequest();

            if (req.result == UnityWebRequest.Result.Success) lastResult = $"전송 완료: {path}";
            else if (req.responseCode == 401) lastResult = "전송 실패: 관리자 토큰이 틀렸습니다 (Inspector 의 Admin Token 확인)";
            else lastResult = $"전송 실패: {req.error}";
        }
    }
}