using System.Collections;
using System.Text;
using UnityEngine;
using UnityEngine.Networking;

// 관제 화면 왼쪽 위의 관리자 버튼. /docs 대신 여기서 화재·차단·리셋을 보낸다.
public class AdminPanel : MonoBehaviour
{
    public string serverUrl = "http://localhost:8000";
    public LiveClient live;

    string lastResult = "";

    void Start()
    {
        if (live == null) live = FindAnyObjectByType<LiveClient>();
    }

    void OnGUI()
    {
        GUILayout.BeginArea(new Rect(10, 10, 300, 420));
        GUILayout.BeginVertical("box");

        GUILayout.Label("SafeExit 관제 · 관리자");
        GUILayout.Label(live != null && live.Connected ? "[실시간 연결됨]" : "[연결 안 됨]");
        GUILayout.Space(6);

        if (GUILayout.Button("시나리오 1: P2 근처 화재", GUILayout.Height(32)))
            StartCoroutine(Post("/event/fire", "{\"node_id\":\"P2\",\"block_edges\":[\"E_P2_P3\"]}"));
        if (GUILayout.Button("시나리오 2: P5 근처 화재", GUILayout.Height(32)))
            StartCoroutine(Post("/event/fire", "{\"node_id\":\"P5\",\"block_edges\":[\"E_P5_P3\"]}"));
        if (GUILayout.Button("시나리오 3: 출구 앞 화재", GUILayout.Height(32)))
            StartCoroutine(Post("/event/fire", "{\"node_id\":\"P4\",\"block_edges\":[\"E_P4_EXIT\"]}"));
        GUILayout.Space(6);
        if (GUILayout.Button("리셋 (평상시)", GUILayout.Height(32)))
            StartCoroutine(Post("/event/reset", "{}"));

        GUILayout.Space(10);
        DrawStatus();
        if (lastResult != "") GUILayout.Label(lastResult);

        GUILayout.EndVertical();
        GUILayout.EndArea();
    }

    void DrawStatus()
    {
        if (live == null || live.Latest == null) { GUILayout.Label("상황 정보 대기 중…"); return; }

        RouteData r = live.Latest.route;
        StateData s = live.Latest.state;
        GUILayout.Label(s.emergency ? "상태: 화재 발생" : "상태: 평상시");
        GUILayout.Label($"기준 위치: {live.watchNode}");
        if (r.reachable)
            GUILayout.Label($"대피 경로: {string.Join(" → ", r.path)} ({r.distance_m:0}m)");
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
            yield return req.SendWebRequest();

            lastResult = req.result == UnityWebRequest.Result.Success
                ? $"전송 완료: {path}"
                : $"전송 실패: {req.error}";
        }
    }
}