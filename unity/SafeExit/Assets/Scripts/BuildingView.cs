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

        foreach (NodeData node in Data.nodes) CreateNode(node);
        foreach (EdgeData edge in Data.edges) CreateEdge(edge);
        PlaceCamera();

        Debug.Log($"[SafeExit] 건물 로드 완료: 노드 {Data.nodes.Length}개, 통로 {Data.edges.Length}개");
    }

    // 도면 좌표 (x, y) [m] → Unity 좌표 (x, 높이, y)
    public static Vector3 ToWorld(float[] pos, float height = 0f)
    {
        return new Vector3(pos[0], height, pos[1]);
    }

    void CreateNode(NodeData node)
    {
        bool isExit = node.type == "exit";
        GameObject go = GameObject.CreatePrimitive(isExit ? PrimitiveType.Cube : PrimitiveType.Sphere);
        go.name = node.id;
        go.transform.SetParent(transform);
        go.transform.position = ToWorld(node.pos_m, nodeSize * 0.5f);
        go.transform.localScale = Vector3.one * nodeSize;
        go.GetComponent<Renderer>().material.color = isExit ? ExitColor : NodeColor;

        CreateLabel(go.transform, node.id);
        nodeObjects[node.id] = go;
    }

    void CreateEdge(EdgeData edge)
    {
        NodeData a = System.Array.Find(Data.nodes, n => n.id == edge.from);
        NodeData b = System.Array.Find(Data.nodes, n => n.id == edge.to);

        GameObject go = new GameObject(edge.id);
        go.transform.SetParent(transform);

        LineRenderer lr = go.AddComponent<LineRenderer>();
        lr.positionCount = 2;
        lr.SetPosition(0, ToWorld(a.pos_m, 0.05f));
        lr.SetPosition(1, ToWorld(b.pos_m, 0.05f));
        lr.startWidth = lr.endWidth = edgeWidth;
        lr.material = new Material(FindUnlitShader());
        lr.material.color = EdgeColor;

        edgeLines[edge.id] = lr;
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
        tm.characterSize = 0.25f;
        tm.fontSize = 48;
        tm.anchor = TextAnchor.MiddleCenter;
        tm.color = Color.black;
    }

    void PlaceCamera()
    {
        Camera cam = Camera.main;
        if (cam == null) return;

        // 모든 노드를 감싸는 범위의 가운데를 내려다본다
        Bounds bounds = new Bounds(nodeObjects.Count > 0 ? ToWorld(Data.nodes[0].pos_m) : Vector3.zero, Vector3.zero);
        foreach (GameObject go in nodeObjects.Values) bounds.Encapsulate(go.transform.position);

        float size = Mathf.Max(bounds.size.x, bounds.size.z);
        cam.transform.position = bounds.center + new Vector3(0f, size * 0.9f, -size * 0.6f);
        cam.transform.LookAt(bounds.center);
    }

    // ---------- 실시간 상황 반영 ----------
    public static readonly Color RouteColor = new Color(0.1f, 0.8f, 0.3f);
    public static readonly Color BlockedColor = new Color(0.9f, 0.15f, 0.15f);
    public static readonly Color FireColor = new Color(1f, 0.35f, 0.05f);

    // 서버에서 받은 경로·상황으로 선과 노드 색을 바꾼다
    public void ApplyState(RouteData route, StateData state)
    {
        if (Data == null) return;   // 아직 건물을 못 그렸으면 무시

        var blocked = new HashSet<string>(state.blocked_edges ?? new string[0]);
        var onRoute = new HashSet<string>(route.reachable && route.edges != null ? route.edges : new string[0]);
        var fireNodes = new HashSet<string>();
        if (state.fires != null) foreach (FireData f in state.fires) fireNodes.Add(f.node_id);

        // 1) 통로: 차단 = 빨강, 대피 경로 = 초록, 나머지 = 회색
        foreach (var pair in edgeLines)
        {
            LineRenderer lr = pair.Value;
            if (blocked.Contains(pair.Key)) { lr.material.color = BlockedColor; lr.startWidth = lr.endWidth = edgeWidth * 1.6f; }
            else if (onRoute.Contains(pair.Key)) { lr.material.color = RouteColor; lr.startWidth = lr.endWidth = edgeWidth * 1.6f; }
            else { lr.material.color = EdgeColor; lr.startWidth = lr.endWidth = edgeWidth; }
        }

        // 2) 노드: 화재 지점 = 주황, 출구 = 초록, 나머지 = 파랑
        foreach (NodeData node in Data.nodes)
        {
            Renderer r = nodeObjects[node.id].GetComponent<Renderer>();
            if (fireNodes.Contains(node.id)) r.material.color = FireColor;
            else r.material.color = node.type == "exit" ? ExitColor : NodeColor;
        }
    }

    public static Shader FindUnlitShader()
    {
        Shader s = Shader.Find("Universal Render Pipeline/Unlit");
        return s != null ? s : Shader.Find("Unlit/Color");
    }
}