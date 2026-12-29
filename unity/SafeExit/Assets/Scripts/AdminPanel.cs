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

        // ---------- 화재 시나리오 (서버 데이터의 scenarios.json 에서 버튼을 만든다) ----------
        if (building != null && building.Data != null && building.Data.scenarios != null && building.Data.scenarios.Length > 0)
        {
            foreach (ScenarioData sc in building.Data.scenarios)
            {
                if (GUILayout.Button(sc.label, GUILayout.Height(30)))
                    foreach (ScenarioFire f in sc.fires)
                        StartCoroutine(Post("/event/fire", JsonUtility.ToJson(f)));
            }
        }
        else
        {
            GUILayout.Label("시나리오 없음 (scenarios.json 확인)");
        }

        DrawSpread();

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

        DrawDetection(scale);
    }

    // ---------- AI 화재 감지 알림 (화면 위 가운데) ----------
    // tools/fire_detect.py 가 영상에서 불을 찾으면 서버를 거쳐 여기에 뜬다
    readonly HashSet<string> closedAlerts = new HashSet<string>();   // '닫기'를 누른 알림
    string shotId = "";      // 지금 사진을 받아 온(받는 중인) 감지 id
    Texture2D shot;
    GUIStyle alertTitle, alertText;

    DetectionData CurrentAlert()
    {
        if (live == null || live.Latest == null || live.Latest.state == null) return null;
        DetectionData[] all = live.Latest.state.detections;
        if (all == null) return null;
        for (int i = all.Length - 1; i >= 0; i--)   // 가장 최근 것부터
            if (all[i].status != "dismissed" && !closedAlerts.Contains(all[i].id)) return all[i];
        return null;
    }

    void Update()
    {
        DetectionData d = CurrentAlert();
        string id = d != null ? d.id : "";
        if (id == shotId) return;
        shotId = id;
        if (shot != null) Destroy(shot);
        shot = null;
        if (id != "") StartCoroutine(LoadShot(id));
    }

    void DrawDetection(float scale)
    {
        DetectionData d = CurrentAlert();
        if (d == null) return;
        if (alertTitle == null)
        {
            alertTitle = new GUIStyle(GUI.skin.label) { fontStyle = FontStyle.Bold, fontSize = 17 };
            alertTitle.normal.textColor = new Color(1f, 0.4f, 0.3f);
            alertText = new GUIStyle(GUI.skin.label) { wordWrap = true };
        }

        // 왼쪽 패널(330)과 오른쪽 요약(310) 사이의 가운데
        const float width = 300f;
        float x = 330f + Mathf.Max(0f, (Screen.width / scale - 330f - 310f - width) / 2f);
        GUILayout.BeginArea(new Rect(x, 10, width, 480));
        GUILayout.BeginVertical("box");
        GUILayout.Label("[!] AI 화재 감지", alertTitle);
        GUILayout.Label($"{d.camera_id} · {d.camera_name}", alertText);
        GUILayout.Label($"{(d.kind == "smoke" ? "연기" : "불")} · 확률 {d.confidence * 100f:0}%", alertText);
        if (shot != null)
        {
            float h = Mathf.Min(220f, (width - 16f) * shot.height / shot.width);
            GUI.DrawTexture(GUILayoutUtility.GetRect(width - 16f, h), shot, ScaleMode.ScaleToFit);
        }

        bool pending = d.status == "pending";
        GUILayout.Label(pending ? "영상을 보고 화재인지 확인해 주세요." : "화재로 등록했습니다.", alertText);
        GUILayout.BeginHorizontal();
        if (pending)
        {
            if (GUILayout.Button("화재로 확정", GUILayout.Height(32)))
                StartCoroutine(Post($"/event/detection/{d.id}/confirm", "{}"));
            if (GUILayout.Button("오탐", GUILayout.Height(32)))
                StartCoroutine(Post($"/event/detection/{d.id}/dismiss", "{}"));
        }
        else
        {
            if (GUILayout.Button("오탐 (화재 취소)", GUILayout.Height(32)))
                StartCoroutine(Post($"/event/detection/{d.id}/dismiss", "{}"));
            if (GUILayout.Button("닫기", GUILayout.Height(32), GUILayout.Width(70)))
                closedAlerts.Add(d.id);
        }
        GUILayout.EndHorizontal();
        GUILayout.EndVertical();
        GUILayout.EndArea();
    }

    // 감지한 장면 사진 (관리자 토큰이 있어야 받을 수 있다)
    IEnumerator LoadShot(string id)
    {
        using (UnityWebRequest req = UnityWebRequestTexture.GetTexture($"{serverUrl}/event/detection/{id}/image"))
        {
            if (!string.IsNullOrEmpty(adminToken)) req.SetRequestHeader("X-Admin-Token", adminToken);
            yield return req.SendWebRequest();
            if (req.result != UnityWebRequest.Result.Success) yield break;   // 사진이 없어도 알림은 보인다
            Texture2D tex = DownloadHandlerTexture.GetContent(req);
            if (id == shotId) shot = tex;
            else Destroy(tex);   // 받는 사이에 다른 알림으로 바뀜
        }
    }

    // ---------- 연기 확산 + 불 번짐 시뮬레이션 (3·4단계) ----------
    [Header("연기 확산 (데모)")]
    [Tooltip("연기가 퍼지는 속도 m/s (복도 기준)")]
    public float smokeSpeed = 0.5f;
    [Tooltip("불이 번지는 속도 m/s (0 = 불은 안 번지고 연기만)")]
    public float fireSpeed = 0.1f;
    [Tooltip("1 = 실제 시간, 5 = 5배 빠르게")]
    public float timeScale = 2f;

    void DrawSpread()
    {
        GUILayout.Space(6);
        SpreadData sp = live != null && live.Latest != null && live.Latest.state != null ? live.Latest.state.spread : null;
        int smoke = live != null && live.Latest != null && live.Latest.state.smoke_edges != null ? live.Latest.state.smoke_edges.Length : 0;
        int burned = live != null && live.Latest != null && live.Latest.state.fire_nodes != null ? live.Latest.state.fire_nodes.Length : 0;
        string status = sp == null ? "연기·불 확산: -"
            : $"확산: {(sp.on ? "진행 중" : "멈춤")} · {sp.sim_t:0}초 · 연기 통로 {smoke}개 · 불 번짐 {burned}곳";
        GUILayout.Label(status);

        GUILayout.BeginHorizontal();
        if (GUILayout.Button(sp != null && sp.on ? "확산 멈춤" : $"확산 시작 (x{timeScale:0})", GUILayout.Height(28)))
        {
            bool on = !(sp != null && sp.on);
            string json = $"{{\"on\":{(on ? "true" : "false")},\"speed_mps\":{F(smokeSpeed)},\"time_scale\":{F(timeScale)},\"fire_speed_mps\":{F(fireSpeed)}}}";
            StartCoroutine(Post("/event/spread", json));
        }
        if (GUILayout.Button("+10초", GUILayout.Height(28), GUILayout.Width(70)))
            StartCoroutine(Post("/event/spread/step", "{\"seconds\":10}"));
        GUILayout.EndHorizontal();
    }

    // 소수점을 항상 '.' 으로 (한국어 Windows 설정과 상관없이 JSON 숫자 형식)
    static string F(float v) => v.ToString(System.Globalization.CultureInfo.InvariantCulture);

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

        // 출구와 문 앞 점(지나가는 점)은 빼고, 버튼에는 영어 id 대신 짧은 한국어 이름
        var ids = new List<string>();
        var names = new List<string>();
        foreach (NodeData n in building.Data.nodes)
        {
            if (n.type == "exit" || n.type == "door_front") continue;
            ids.Add(n.id);
            names.Add(BuildingView.ShortName(n.name));
        }

        if (watchIndex < 0) watchIndex = System.Math.Max(0, ids.IndexOf(live.watchNode));

        GUILayout.Space(6);
        GUILayout.Label("기준 위치");
        int rows = (ids.Count + 2) / 3;
        int picked = GUILayout.SelectionGrid(watchIndex, names.ToArray(), 3, GUILayout.Height(rows * 26));
        if (picked != watchIndex)
        {
            watchIndex = picked;
            live.Watch(ids[picked]);
        }
    }

    void DrawStatus()
    {
        if (live == null || live.Latest == null) { GUILayout.Label("상황 정보 대기 중…"); return; }
        if (building == null || building.Data == null) { GUILayout.Label("건물 데이터 대기 중…"); return; }

        RouteData r = live.Latest.route;
        StateData s = live.Latest.state;
        GUILayout.Label(s.emergency ? "상태: 화재 발생" : "상태: 평상시");
        GUILayout.Label($"기준 위치: {building.NameOf(r.start)}");
        if (r.reachable)
        {
            // 문 앞 점은 빼고 이름으로: 현위치 → 위쪽 복도 왼쪽 끝 → … → 출구
            var stops = new List<string>();
            foreach (string id in r.path)
            {
                NodeData n = building.FindNode(id);
                if (n != null && n.type == "door_front") continue;
                stops.Add(building.NameOf(id));
            }
            GUILayout.Label($"대피 경로: {string.Join(" → ", stops)} ({r.distance_m:0}m)");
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
