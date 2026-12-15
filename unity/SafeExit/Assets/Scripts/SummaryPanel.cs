using System.Collections;
using System.Linq;
using System.Text.RegularExpressions;
using UnityEngine;
using UnityEngine.Networking;

// 관제 화면 오른쪽 위: 관리자·구조대용 요약
//  · 화재 위치 / 막힌 통로 / 고립 위치(구조 우선) / 출구별 대피 가능 위치
// 실시간 메시지가 올 때마다(LiveClient.Version 이 바뀔 때마다) 서버의 GET /summary 를 다시 받아 온다.
public class SummaryPanel : MonoBehaviour
{
    public string serverUrl = "http://localhost:8000";
    public LiveClient live;

    [Header("패널 크기 (0 = 화면 크기에 맞춰 자동)")]
    [Range(0f, 4f)] public float uiScale = 0f;

    SummaryData summary;
    int seenVersion = -1;
    bool loading;
    GUIStyle title, red, normal;

    void Start()
    {
        if (live == null) live = FindAnyObjectByType<LiveClient>();
    }

    void Update()
    {
        // 화재·차단·리셋이 일어나면 LiveClient 가 새 메시지를 받는다 → 요약도 새로 받기
        if (live != null && live.Version != seenVersion && !loading)
        {
            seenVersion = live.Version;
            StartCoroutine(Load());
        }
    }

    IEnumerator Load()
    {
        loading = true;
        using (UnityWebRequest req = UnityWebRequest.Get(serverUrl + "/summary"))
        {
            yield return req.SendWebRequest();
            if (req.result == UnityWebRequest.Result.Success)
            {
                // 출구로 갈 수 없는 위치는 distance_m 이 null → JsonUtility 가 못 읽어서 0 으로 바꿈
                string json = Regex.Replace(req.downloadHandler.text, "\"distance_m\"\\s*:\\s*null", "\"distance_m\":0");
                summary = JsonUtility.FromJson<SummaryData>(json);
            }
        }
        loading = false;
    }

    void OnGUI()
    {
        if (title == null)
        {
            title = new GUIStyle(GUI.skin.label) { fontStyle = FontStyle.Bold, fontSize = 15 };
            red = new GUIStyle(GUI.skin.label) { fontStyle = FontStyle.Bold, wordWrap = true };
            red.normal.textColor = new Color(1f, 0.35f, 0.35f);
            normal = new GUIStyle(GUI.skin.label) { wordWrap = true };
        }

        float scale = uiScale > 0f ? uiScale : Mathf.Clamp(Screen.height / 720f, 1f, 3f);
        GUI.matrix = Matrix4x4.Scale(new Vector3(scale, scale, 1f));
        float width = 300f;
        float x = Screen.width / scale - width - 10f;

        GUILayout.BeginArea(new Rect(x, 10, width, 700));
        GUILayout.BeginVertical("box");
        GUILayout.Label("관리자·구조대 요약", title);

        if (summary == null)
        {
            GUILayout.Label("요약 대기 중… (서버 연결 확인)", normal);
            GUILayout.EndVertical();
            GUILayout.EndArea();
            return;
        }

        SummaryData s = summary;

        // 1) 상태
        GUILayout.Label(s.emergency ? "상태: 화재 발생" : "상태: 평상시", s.emergency ? red : normal);

        // 2) 화재 위치
        GUILayout.Space(4);
        GUILayout.Label("화재 위치", title);
        if (s.fires != null && s.fires.Length > 0)
            foreach (FireSummary f in s.fires)
                GUILayout.Label($"• {f.node_id} {f.name}  ({ShortTime(f.time)})", red);
        else
            GUILayout.Label("없음", normal);

        // 3) 막힌 통로
        GUILayout.Space(4);
        GUILayout.Label("막힌 통로", title);
        GUILayout.Label(s.blocked_edges != null && s.blocked_edges.Length > 0
            ? string.Join(", ", s.blocked_edges) : "없음", normal);

        // 4) 고립 위치 (출구로 갈 수 없음 → 구조대가 먼저 갈 곳)
        GUILayout.Space(4);
        if (s.trapped != null && s.trapped.Length > 0)
        {
            GUILayout.Label("[!] 고립 위치 (구조 우선)", title);
            foreach (string id in s.trapped)
            {
                NodeSummary n = s.nodes.FirstOrDefault(v => v.id == id);
                GUILayout.Label(n != null ? $"• {n.id} ({n.floor}) {n.name}" : $"• {id}", red);
            }
        }
        else
        {
            GUILayout.Label("고립 위치 없음", title);
        }

        // 5) 출구 상태
        GUILayout.Space(4);
        GUILayout.Label("출구 상태", title);
        int total = s.nodes != null ? s.nodes.Length : 0;
        foreach (ExitSummary e in s.exits)
        {
            int count = e.reachable_from != null ? e.reachable_from.Length : 0;
            if (count == 0)
                GUILayout.Label($"출구 {e.id}: 갈 수 있는 위치 없음", red);
            else if (count == total)
                GUILayout.Label($"출구 {e.id}: 모든 위치({string.Join(", ", e.reachable_from)})에서 대피 가능", normal);
            else
                GUILayout.Label($"출구 {e.id}: {string.Join(", ", e.reachable_from)} 에서 대피 가능", normal);
        }

        GUILayout.EndVertical();
        GUILayout.EndArea();
    }

    // "2026-12-15T16:42:10" → "16:42:10"
    static string ShortTime(string iso)
    {
        if (string.IsNullOrEmpty(iso)) return "-";
        int t = iso.IndexOf('T');
        return t >= 0 ? iso.Substring(t + 1) : iso;
    }
}
