using System.Collections;
using System.Linq;
using System.Text.RegularExpressions;
using UnityEngine;
using UnityEngine.Networking;

// 관제 화면 오른쪽 위: 관리자·구조대용 요약
//  · 화재 위치 / 불이 번진 곳 / 고립 위치(구조 우선) / 구조 요청 / 막힌 통로 / 출구별 대피 가능 위치
//  · 불이 많이 번져도 구조에 필요한 고립 위치가 먼저 보이도록 막힌 통로보다 위에 둔다
// 실시간 메시지가 올 때마다(LiveClient.Version 이 바뀔 때마다) 서버의 GET /summary 를 다시 받아 온다.
public class SummaryPanel : MonoBehaviour
{
    public string serverUrl = "http://localhost:8000";
    public LiveClient live;
    public BuildingView building;   // id → 한국어 이름 (비워 두면 자동으로 찾음)

    [Header("패널 크기 (0 = 화면 크기에 맞춰 자동)")]
    [Range(0f, 4f)] public float uiScale = 0f;

    SummaryData summary;
    int seenVersion = -1;
    bool loading;
    GUIStyle title, red, normal;
    const int MaxBlockedLines = 4;   // 막힌 통로는 이만큼만 이름을 보여 준다
    Vector2 scroll;
    float contentHeight = 400f;

    void Start()
    {
        if (live == null) live = FindAnyObjectByType<LiveClient>();
        if (building == null) building = FindAnyObjectByType<BuildingView>();
    }

    string Name(string id) => building != null ? building.NameOf(id) : id;

    // 문 앞 점(복도 중간에 지나가는 점)은 목록에서 뺀다 → 방·복도 지점만
    bool IsPassThrough(string id)
    {
        if (building == null || building.Data == null) return false;
        NodeData n = building.FindNode(id);
        return n != null && n.type == "door_front";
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
                // 3D 화면에서 구조 요청 위치를 보라색으로
                if (building != null)
                {
                    var ids = new System.Collections.Generic.HashSet<string>();
                    if (summary.help != null) foreach (HelpSummary h in summary.help) ids.Add(h.node_id);
                    building.MarkHelp(ids);
                }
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

        float areaHeight = Screen.height / scale - 20f;
        GUILayout.BeginArea(new Rect(x, 10, width, areaHeight));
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

        // 내용이 화면보다 길면 스크롤 막대가 생긴다 (아래 40 = 제목 줄과 테두리)
        scroll = GUILayout.BeginScrollView(scroll, GUILayout.Height(Mathf.Min(contentHeight + 8f, areaHeight - 40f)));
        GUILayout.BeginVertical();

        // 1) 상태
        GUILayout.Label(s.emergency ? "상태: 화재 발생" : "상태: 평상시", s.emergency ? red : normal);
        if (s.spread != null && (s.spread.on || s.spread.sim_t > 0))
            GUILayout.Label($"연기 확산 {(s.spread.on ? "진행 중" : "멈춤")} · 불난 뒤 {s.spread.sim_t:0}초", red);

        // 2) 화재 위치
        GUILayout.Space(4);
        GUILayout.Label("화재 위치", title);
        if (s.fires != null && s.fires.Length > 0)
            foreach (FireSummary f in s.fires)
                GUILayout.Label($"• {BuildingView.ShortName(f.name)}  ({ShortTime(f.time)})", red);
        else
            GUILayout.Label("없음", normal);

        // 2-1) 불이 번진 곳 (먼저 붙은 순서, 문 앞 점은 뺀다)
        //      패널이 길어지지 않게 한 문단으로 이어서 쓴다
        if (s.fire_spread != null && s.fire_spread.Any(f => !IsPassThrough(f.node_id)))
        {
            var spreadTo = s.fire_spread.Where(f => !IsPassThrough(f.node_id))
                                        .Select(f => $"{BuildingView.ShortName(f.name)}({f.sim_t:0}초)");
            GUILayout.Label("→ 번진 곳: " + string.Join(", ", spreadTo), red);
        }

        // 3) 고립 위치 (출구로 갈 수 없음 → 구조대가 먼저 갈 곳)
        GUILayout.Space(4);
        if (s.trapped != null && s.trapped.Length > 0)
        {
            GUILayout.Label("[!] 고립 위치 (구조 우선)", title);
            // 층마다 한 문단으로 이어서 쓴다: "2F: 사무실, C강의장, …"
            foreach (var floor in s.nodes.Where(n => s.trapped.Contains(n.id) && !IsPassThrough(n.id)).GroupBy(n => n.floor))
                GUILayout.Label($"{floor.Key}: " + string.Join(", ", floor.Select(n => BuildingView.ShortName(n.name))), red);
        }
        else
        {
            GUILayout.Label("고립 위치 없음", title);
        }

        // 4) 폰에서 온 구조 요청 (먼저 요청한 순서)
        if (s.help != null && s.help.Length > 0)
        {
            GUILayout.Space(4);
            GUILayout.Label("[!] 구조 요청 (대피자 폰)", title);
            foreach (HelpSummary h in s.help)
            {
                string why = h.reason == "smoke" ? "연기로 이동 불가" : "길 막힘";
                string extra = (h.sound ? " · 소리 신호 중" : "") + (h.count > 1 ? $" · {h.count}회" : "");
                GUILayout.Label($"• {h.floor} {BuildingView.ShortName(h.name)} — {why}{extra}  ({ShortTime(h.time)})", red);
            }
        }

        // 5) 막힌 통로
        GUILayout.Space(4);
        GUILayout.Label("막힌 통로", title);
        // 불·관리자가 막은 통로는 MaxBlockedLines 개까지만, 연기로 막힌 통로는 개수만 (확산되면 너무 길어지므로)
        int smokeCount = s.smoke_edges != null ? s.smoke_edges.Length : 0;
        if (s.blocked_edges != null && s.blocked_edges.Length > 0)
        {
            string[] byFire = s.blocked_edges.Where(e => s.smoke_edges == null || !s.smoke_edges.Contains(e)).ToArray();
            foreach (string e in byFire.Take(MaxBlockedLines))
                GUILayout.Label("• " + (building != null ? building.EdgeLabel(e) : e), normal);
            if (byFire.Length > MaxBlockedLines)
                GUILayout.Label($"• 외 {byFire.Length - MaxBlockedLines}개 (3D 화면의 빨간 선)", normal);
            if (smokeCount > 0) GUILayout.Label($"• 연기로 막힌 통로 {smokeCount}개 (3D 화면의 회색 선)", red);
        }
        else
            GUILayout.Label("없음", normal);

        // 6) 출구 상태
        GUILayout.Space(4);
        GUILayout.Label("출구 상태", title);
        int total = s.nodes != null ? s.nodes.Count(n => !IsPassThrough(n.id)) : 0;
        foreach (ExitSummary e in s.exits)
        {
            int count = e.reachable_from != null ? e.reachable_from.Count(id => !IsPassThrough(id)) : 0;
            string exitName = BuildingView.ShortName(e.name);
            if (count == 0)
                GUILayout.Label($"{exitName}: 갈 수 있는 위치 없음", red);
            else if (count == total)
                GUILayout.Label($"{exitName}: 모든 위치({count}곳)에서 대피 가능", normal);
            else
                GUILayout.Label($"{exitName}: {count}곳에서 대피 가능 (전체 {total}곳)", normal);
        }

        GUILayout.EndVertical();
        // 내용의 실제 높이를 재 두었다가 다음 프레임의 창 높이로 쓴다
        if (Event.current.type == EventType.Repaint) contentHeight = GUILayoutUtility.GetLastRect().height;
        GUILayout.EndScrollView();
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
