using System.Collections;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Networking;

// 서버에서 GET /building 으로 건물 데이터를 받아
// 노드는 구(출구는 상자), 통로는 선으로 3D 화면에 그린다.
public class BuildingView : MonoBehaviour
{
    [Header("서버 주소 (WSL 서버를 Windows 에서 볼 때)")]
    public string serverUrl = "http://localhost:8000";

    [Header("모양")]
    public float nodeSize = 1.0f;
    public float edgeWidth = 0.35f;

    public readonly Dictionary<string, GameObject> nodeObjects = new Dictionary<string, GameObject>();
    public readonly Dictionary<string, LineRenderer> edgeLines = new Dictionary<string, LineRenderer>();
    public readonly Dictionary<string, Vector3[]> edgePoints = new Dictionary<string, Vector3[]>();

    [Header("불·연기 효과 (비워 두면 자동으로 찾음)")]
    public FireEffects effects;
    public BuildingData Data { get; private set; }

    public static readonly Color NodeColor = new Color(0.25f, 0.45f, 0.85f);
    public static readonly Color ExitColor = new Color(0.1f, 0.7f, 0.3f);
    public static readonly Color EdgeColor = new Color(0.6f, 0.6f, 0.6f);

    IEnumerator Start()
    {
        using (UnityWebRequest req = UnityWebRequest.Get(serverUrl + "/building"))
        {
            yield return req.SendWebRequest();

            if (req.result != UnityWebRequest.Result.Success)
            {
                Debug.LogError($"[SafeExit] 건물 데이터를 못 받았습니다: {req.error} (서버가 켜져 있는지 확인)");
                yield break;
            }

            Data = JsonUtility.FromJson<BuildingData>(req.downloadHandler.text);
        }

        if (effects == null) effects = FindAnyObjectByType<FireEffects>();

        foreach (NodeData node in Data.nodes) CreateNode(node);
        foreach (EdgeData edge in Data.edges) CreateEdge(edge);
        PlaceCamera();

        Debug.Log($"[SafeExit] 건물 로드 완료: 노드 {Data.nodes.Length}개, 통로 {Data.edges.Length}개");
    }

    // 한 층 높이 (미터). 3F 는 2F 보다 이만큼 위에 그린다.
    public static float FloorHeight = 3.5f;

    // 도면 좌표 (x, y) [m] → Unity 좌표 (x, 높이, y)
    public static Vector3 ToWorld(float[] pos, float height = 0f)
    {
        return new Vector3(pos[0], height, pos[1]);
    }

    // 노드 위치 → Unity 좌표 (층 높이까지 반영)
    public static Vector3 ToWorld(NodeData node, float height = 0f)
    {
        return ToWorld(node.pos_m, node.level * FloorHeight + height);
    }

    public NodeData FindNode(string id) => System.Array.Find(Data.nodes, n => n.id == id);

    void CreateNode(NodeData node)
    {
        bool isExit = node.type == "exit";
        // 방 안 점은 조금 작게, 문 앞 점(복도 중간에 지나가는 점)은 아주 작게
        float size = nodeSize * (node.type == "door_front" ? 0.35f : node.type == "room" ? 0.6f : 1f);
        GameObject go = GameObject.CreatePrimitive(isExit ? PrimitiveType.Cube : PrimitiveType.Sphere);
        go.name = node.id;
        go.transform.SetParent(transform);
        go.transform.position = ToWorld(node, size * 0.5f);
        go.transform.localScale = Vector3.one * size;
        go.GetComponent<Renderer>().material.color = isExit ? ExitColor : NodeColor;

        string label = LabelFor(node);
        if (label != null) CreateLabel(go.transform, label);
        nodeObjects[node.id] = go;
        RegisterLevels(go, node.level);
    }

    // 노드 위 이름표: 영어 id 대신 짧은 한국어 이름.
    // 방 안 점은 바닥에 방 이름이 이미 있고(RoomBuilder), 문 앞 점은 지나가는 점이라 이름표를 달지 않는다 (겹침 방지)
    string LabelFor(NodeData node)
    {
        if (node.type == "room" || node.type == "door_front") return null;
        if (node.type == "exit") return "출구";
        return ShortName(node.name);
    }

    // "현위치 (D강의장 앞, 위쪽 복도)" → "현위치"
    public static string ShortName(string name)
    {
        if (string.IsNullOrEmpty(name)) return "";
        int p = name.IndexOf('(');
        return (p > 0 ? name.Substring(0, p) : name).Trim();
    }

    // id → 짧은 이름 (없으면 id 그대로)
    public string NameOf(string id)
    {
        NodeData n = Data != null ? FindNode(id) : null;
        return n != null ? ShortName(n.name) : id;
    }

    // 통로 id → "사무실 문 앞 ~ D강의장 문 앞"
    public string EdgeLabel(string edgeId)
    {
        EdgeData e = Data != null ? System.Array.Find(Data.edges, x => x.id == edgeId) : null;
        return e != null ? $"{NameOf(e.from)} ~ {NameOf(e.to)}" : edgeId;
    }

    void CreateEdge(EdgeData edge)
    {
        Vector3[] points = EdgeShape(edge);

        GameObject go = new GameObject(edge.id);
        go.transform.SetParent(transform);

        LineRenderer lr = go.AddComponent<LineRenderer>();
        lr.positionCount = points.Length;
        lr.SetPositions(points);
        lr.startWidth = lr.endWidth = edgeWidth;
        lr.numCornerVertices = 4;   // 꺾이는 곳을 둥글게
        lr.material = new Material(FindUnlitShader());
        lr.material.color = EdgeColor;

        edgeLines[edge.id] = lr;
        edgePoints[edge.id] = points;
        RegisterLevels(go, EdgeLevels(edge));
    }

    // 통로 모양: 서버가 준 polyline_flat(꺾이는 점 포함)을 쓰고, 없으면 두 노드를 직선으로.
    // 높이는 출발 노드 층 → 도착 노드 층으로 길이에 비례해 바뀐다 (계단은 비스듬한 선).
    Vector3[] EdgeShape(EdgeData edge)
    {
        NodeData a = FindNode(edge.from);
        NodeData b = FindNode(edge.to);

        Vector3[] pts;
        float[] flat = edge.polyline_flat;
        if (flat != null && flat.Length >= 4)
        {
            pts = new Vector3[flat.Length / 2];
            for (int i = 0; i < pts.Length; i++)
                pts[i] = new Vector3(flat[i * 2], 0f, flat[i * 2 + 1]);
        }
        else
        {
            pts = new[] { ToWorld(a.pos_m), ToWorld(b.pos_m) };
        }

        float total = 0f;
        for (int i = 0; i < pts.Length - 1; i++) total += Vector3.Distance(pts[i], pts[i + 1]);

        float ya = a.level * FloorHeight, yb = b.level * FloorHeight, walked = 0f;
        for (int i = 0; i < pts.Length; i++)
        {
            if (i > 0) walked += Vector3.Distance(new Vector3(pts[i - 1].x, 0f, pts[i - 1].z), new Vector3(pts[i].x, 0f, pts[i].z));
            float t = total > 0f ? walked / total : 0f;
            pts[i].y = Mathf.Lerp(ya, yb, t) + 0.05f;
        }
        return pts;
    }

    // ---------- 층별 보이기/숨기기 ----------
    readonly Dictionary<GameObject, int[]> levelsOf = new Dictionary<GameObject, int[]>();

    public int[] EdgeLevels(EdgeData edge)
    {
        int la = FindNode(edge.from).level, lb = FindNode(edge.to).level;
        return la == lb ? new[] { la } : new[] { la, lb };
    }

    // 이 물체가 어느 층(들)에 속하는지 기록 (계단은 두 층 모두)
    public void RegisterLevels(GameObject go, params int[] levels)
    {
        levelsOf[go] = levels;
    }

    // level = -1 이면 전체 층, 아니면 그 층만 보이게
    public void ShowLevel(int level)
    {
        foreach (var pair in levelsOf)
        {
            if (pair.Key == null) continue;
            pair.Key.SetActive(level < 0 || System.Array.IndexOf(pair.Value, level) >= 0);
        }
    }

    // 통로 길이의 정확히 절반 지점 (꺾인 통로도 실제 길이 기준)
    public Vector3 EdgeMidpoint(string edgeId)
    {
        Vector3[] pts = edgePoints[edgeId];
        float total = 0f;
        for (int i = 0; i < pts.Length - 1; i++) total += Vector3.Distance(pts[i], pts[i + 1]);

        float half = total / 2f;
        for (int i = 0; i < pts.Length - 1; i++)
        {
            float seg = Vector3.Distance(pts[i], pts[i + 1]);
            if (half <= seg) return Vector3.Lerp(pts[i], pts[i + 1], seg > 0f ? half / seg : 0f);
            half -= seg;
        }
        return pts[pts.Length - 1];
    }

    void CreateLabel(Transform parent, string text)
    {
        GameObject label = new GameObject("Label");
        label.transform.SetParent(parent, false);
        label.transform.localPosition = new Vector3(0f, 1.2f, 0f);
        label.transform.rotation = Quaternion.Euler(60f, 0f, 0f);   // 위에서 내려다보는 카메라 쪽으로 기울임

        TextMesh tm = label.AddComponent<TextMesh>();
        Font font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
        tm.font = font;
        label.GetComponent<MeshRenderer>().material = font.material;
        tm.text = text;
        tm.characterSize = 0.16f;
        tm.fontSize = 48;
        tm.anchor = TextAnchor.MiddleCenter;
        tm.color = Color.black;
    }

    void PlaceCamera()
    {
        Camera cam = Camera.main;
        if (cam == null) return;

        // 모든 노드를 감싸는 범위의 가운데를 내려다본다
        Bounds bounds = new Bounds(nodeObjects.Count > 0 ? ToWorld(Data.nodes[0]) : Vector3.zero, Vector3.zero);
        foreach (GameObject go in nodeObjects.Values) bounds.Encapsulate(go.transform.position);

        float size = Mathf.Max(bounds.size.x, bounds.size.z);
        cam.transform.position = bounds.center + new Vector3(0f, size * 0.9f, -size * 0.6f);
        cam.transform.LookAt(bounds.center);
    }

    // ---------- 실시간 상황 반영 ----------
    public static readonly Color RouteColor = new Color(0.1f, 0.8f, 0.3f);
    public static readonly Color BlockedColor = new Color(0.9f, 0.15f, 0.15f);
    public static readonly Color FireColor = new Color(1f, 0.35f, 0.05f);
    public static readonly Color SmokeColor = new Color(0.45f, 0.45f, 0.5f);   // 연기로 막힌 통로 = 짙은 회색
    public static readonly Color HelpColor = new Color(0.65f, 0.25f, 0.95f);   // 구조 요청 위치 = 보라

    // 구조 요청이 온 위치를 보라색으로 크게 (요약을 받을 때마다 SummaryPanel 이 부른다).
    // 실시간 메시지가 오면 ApplyState 가 색을 먼저 되돌리고, 그다음 요약이 와서 다시 칠한다.
    public void MarkHelp(ICollection<string> ids)
    {
        if (Data == null) return;
        foreach (NodeData node in Data.nodes)
        {
            if (!nodeObjects.ContainsKey(node.id)) continue;
            GameObject go = nodeObjects[node.id];
            bool help = ids != null && ids.Contains(node.id);
            if (help) go.GetComponent<Renderer>().material.color = HelpColor;
            float baseSize = nodeSize * (node.type == "door_front" ? 0.35f : node.type == "room" ? 0.6f : 1f);
            float grow = help ? 1.8f : 1f;
            go.transform.localScale = Vector3.one * baseSize * grow;
            // 이름표는 구의 자식이라 구와 같이 커진다 → 반대로 줄여서 글자 크기는 그대로
            Transform label = go.transform.Find("Label");
            if (label != null) label.localScale = Vector3.one / grow;
        }
    }

    // 서버에서 받은 경로·상황으로 선과 노드 색을 바꾼다
    public void ApplyState(RouteData route, StateData state)
    {
        if (Data == null) return;   // 아직 건물을 못 그렸으면 무시

        var blocked = new HashSet<string>(state.blocked_edges ?? new string[0]);
        // 연기로만 막힌 통로 (불이 직접 막은 통로는 빨강 그대로)
        var fireBlocked = new HashSet<string>();
        if (state.fires != null) foreach (FireData f in state.fires) if (f.block_edges != null) fireBlocked.UnionWith(f.block_edges);
        var smokeOnly = new HashSet<string>(state.smoke_edges ?? new string[0]);
        smokeOnly.ExceptWith(fireBlocked);
        var onRoute = new HashSet<string>(route.reachable && route.edges != null ? route.edges : new string[0]);
        var fireNodes = new HashSet<string>();
        if (state.fires != null) foreach (FireData f in state.fires) fireNodes.Add(f.node_id);
        // 불이 번져서 붙은 위치도 주황색으로 (불꽃은 아래 fire_points 로 그린다)
        var burning = new HashSet<string>(fireNodes);
        if (state.fire_nodes != null) burning.UnionWith(state.fire_nodes);

        // 1) 통로: 불·관리자 차단 = 빨강, 연기로 막힘 = 짙은 회색, 대피 경로 = 초록, 나머지 = 회색
        foreach (var pair in edgeLines)
        {
            LineRenderer lr = pair.Value;
            if (smokeOnly.Contains(pair.Key)) { lr.material.color = SmokeColor; lr.startWidth = lr.endWidth = edgeWidth * 1.6f; }
            else if (blocked.Contains(pair.Key)) { lr.material.color = BlockedColor; lr.startWidth = lr.endWidth = edgeWidth * 1.6f; }
            else if (onRoute.Contains(pair.Key)) { lr.material.color = RouteColor; lr.startWidth = lr.endWidth = edgeWidth * 1.6f; }
            else { lr.material.color = EdgeColor; lr.startWidth = lr.endWidth = edgeWidth; }
        }

        // 2) 노드: 화재 지점 = 주황, 출구 = 초록, 나머지 = 파랑
        foreach (NodeData node in Data.nodes)
        {
            Renderer r = nodeObjects[node.id].GetComponent<Renderer>();
            if (burning.Contains(node.id)) r.material.color = FireColor;
            else r.material.color = node.type == "exit" ? ExitColor : NodeColor;
        }

        // 3) 불(화재 지점)과 연기(막힌 통로 가운데) 효과
        if (effects != null)
        {
            var firePositions = new Dictionary<string, Vector3>();
            foreach (string id in fireNodes)
                if (nodeObjects.ContainsKey(id)) firePositions[id] = nodeObjects[id].transform.position;
            // 번진 불꽃: 시간이 지날수록 서버가 자리를 더 많이 보내 준다
            if (state.fire_points != null)
                foreach (FirePointData p in state.fire_points)
                    firePositions[p.id] = new Vector3(p.x, p.level * FloorHeight + 0.2f, p.y);

            var smokePositions = new Dictionary<string, Vector3>();
            foreach (string id in blocked)
                if (edgePoints.ContainsKey(id)) smokePositions[id] = EdgeMidpoint(id);

            effects.Sync(firePositions, smokePositions);
        }
    }

    public static Shader FindUnlitShader()
    {
        Shader s = Shader.Find("Universal Render Pipeline/Unlit");
        return s != null ? s : Shader.Find("Unlit/Color");
    }
}
