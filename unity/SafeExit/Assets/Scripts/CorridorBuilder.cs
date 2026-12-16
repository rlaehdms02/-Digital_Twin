using System.Collections;
using System.Collections.Generic;
using UnityEngine;

// 통로 데이터(꺾이는 점 + 복도 폭)로 바닥과 낮은 벽을 만들어 건물처럼 보이게 한다.
// 층(level)이 다르면 그만큼 위에 그리고, 계단(kind == "stairs")은 비스듬한 판으로 그린다.
// 실제 피난안내도 기반 3D 모델이 생기면 그 모델로 바꿀 예정 (임시 형태).
public class CorridorBuilder : MonoBehaviour
{
    public BuildingView building;

    [Header("모양")]
    public float wallHeight = 0.8f;      // 위에서 내려다볼 때 길이 보이도록 낮은 벽
    public float wallThickness = 0.12f;
    public float defaultWidth = 2.0f;    // 폭 정보가 없을 때

    [Header("색")]
    public Color groundColor = new Color(0.18f, 0.19f, 0.21f);
    public Color floorColor = new Color(0.85f, 0.82f, 0.74f);
    public Color wallColor = new Color(0.55f, 0.58f, 0.62f);
    public Color stairsColor = new Color(0.80f, 0.62f, 0.35f);

    IEnumerator Start()
    {
        if (building == null) building = FindAnyObjectByType<BuildingView>();
        // 건물 데이터를 다 받을 때까지 기다린다
        while (building == null || building.Data == null) yield return null;

        CreateGround();
        foreach (EdgeData edge in building.Data.edges) CreateCorridor(edge);
        foreach (NodeData node in building.Data.nodes) CreateJunctionFloor(node);

        Debug.Log("[SafeExit] 복도 바닥·벽 생성 완료");
    }

    float WidthOf(EdgeData e) => e.width_m > 0f ? e.width_m : defaultWidth;

    // ---------- 전체 바닥 (가장 아래층 밑에 한 장) ----------
    void CreateGround()
    {
        Bounds b = new Bounds();
        bool first = true;
        foreach (Vector3[] pts in building.edgePoints.Values)
            foreach (Vector3 p in pts)
            {
                if (first) { b = new Bounds(p, Vector3.zero); first = false; }
                else b.Encapsulate(p);
            }

        GameObject g = Box("Ground", groundColor);
        g.transform.position = new Vector3(b.center.x, b.min.y - 0.05f - 0.08f, b.center.z);
        g.transform.localScale = new Vector3(b.size.x + 12f, 0.05f, b.size.z + 12f);
    }

    // ---------- 복도: 구간마다 바닥 1장 + 양옆 벽 / 계단: 비스듬한 판 1장 ----------
    void CreateCorridor(EdgeData edge)
    {
        Vector3[] pts = building.edgePoints[edge.id];
        float width = WidthOf(edge);
        bool stairs = edge.kind == "stairs";

        var parentGo = new GameObject((stairs ? "Stairs_" : "Corridor_") + edge.id);
        Transform parent = parentGo.transform;
        parent.SetParent(transform);
        building.RegisterLevels(parentGo, building.EdgeLevels(edge));

        for (int i = 0; i < pts.Length - 1; i++)
        {
            Vector3 a = Base(pts[i]);
            Vector3 b = Base(pts[i + 1]);
            float len = Vector3.Distance(a, b);
            if (len < 0.01f) continue;
            Vector3 mid = (a + b) / 2f;

            if (stairs)
            {
                // 계단: 기울어진 판. 위·아래 층 바닥에 걸치도록 그대로 길이만큼
                Quaternion slope = Quaternion.LookRotation((b - a).normalized, Vector3.up);
                GameObject ramp = Box("Ramp", stairsColor, parent);
                ramp.transform.SetPositionAndRotation(mid + Vector3.up * -0.025f, slope);
                ramp.transform.localScale = new Vector3(width, 0.05f, len);
                continue;
            }

            Vector3 dir = (b - a).normalized;
            Quaternion rot = Quaternion.LookRotation(dir, Vector3.up);

            // 바닥: 꺾이는 곳이 비지 않도록 양 끝을 폭의 절반만큼 늘린다
            GameObject floor = Box("Floor", floorColor, parent);
            floor.transform.SetPositionAndRotation(mid + Vector3.up * -0.025f, rot);
            floor.transform.localScale = new Vector3(width, 0.05f, len + width);

            // 방 배치(rooms.json)가 있으면 방 벽과 문을 RoomBuilder 가 그리므로 복도 벽은 생략
            if (building.Data.rooms != null && building.Data.rooms.Length > 0) continue;

            // 벽: 교차로(노드)와 꺾이는 곳에 입구가 생기도록 양 끝을 폭의 절반만큼 줄인다
            float wallLen = Mathf.Max(0f, len - width);
            if (wallLen <= 0.01f) continue;
            Vector3 side = Vector3.Cross(Vector3.up, dir) * (width / 2f);
            foreach (float s in new[] { 1f, -1f })
            {
                GameObject wall = Box("Wall", wallColor, parent);
                wall.transform.SetPositionAndRotation(mid + side * s + Vector3.up * (wallHeight / 2f), rot);
                wall.transform.localScale = new Vector3(wallThickness, wallHeight, wallLen);
            }
        }
    }

    // ---------- 교차로·노드 자리 바닥 (연결된 복도 중 가장 넓은 폭) ----------
    void CreateJunctionFloor(NodeData node)
    {
        float w = 0f;
        foreach (EdgeData e in building.Data.edges)
            if ((e.from == node.id || e.to == node.id) && e.kind != "stairs") w = Mathf.Max(w, WidthOf(e));
        if (w <= 0f) w = defaultWidth;

        GameObject f = Box("Junction_" + node.id, floorColor);
        f.transform.position = BuildingView.ToWorld(node, -0.024f);
        f.transform.localScale = new Vector3(w, 0.05f, w);
        building.RegisterLevels(f, node.level);
    }

    // ---------- 도우미 ----------
    // 통로 선은 바닥보다 0.05m 위에 그려져 있으므로 바닥 높이로 내린다
    static Vector3 Base(Vector3 p) => new Vector3(p.x, p.y - 0.05f, p.z);

    GameObject Box(string name, Color color, Transform parent = null)
    {
        GameObject go = GameObject.CreatePrimitive(PrimitiveType.Cube);
        go.name = name;
        go.transform.SetParent(parent != null ? parent : transform);
        Destroy(go.GetComponent<Collider>());   // 클릭 충돌은 필요 없음
        go.GetComponent<Renderer>().material.color = color;
        return go;
    }
}