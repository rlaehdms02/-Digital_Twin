using System.Collections;
using UnityEngine;

// 방 배치(rooms.json)로 사무실·강의장·화장실 같은 방 바닥과 낮은 벽, 문, 방 이름을 그린다.
// 복도(CorridorBuilder)와 함께 쓰면 피난안내도와 비슷한 3D 평면이 된다.
// 화면 분위기(배경색, 조명)도 여기서 함께 정리한다.
public class RoomBuilder : MonoBehaviour
{
    public BuildingView building;

    [Header("모양")]
    public float wallHeight = 0.9f;
    public float wallThickness = 0.1f;
    public float structureHeight = 1.6f;   // 기둥·설비(회색 덩어리)는 높게
    public float labelSize = 0.22f;

    [Header("분위기")]
    public Color background = new Color(0.07f, 0.08f, 0.11f);
    public Color wallColor = new Color(0.78f, 0.80f, 0.84f);

    IEnumerator Start()
    {
        if (building == null) building = FindAnyObjectByType<BuildingView>();
        while (building == null || building.Data == null) yield return null;

        SetupLook();
        if (building.Data.rooms == null || building.Data.rooms.Length == 0) yield break;

        foreach (RoomData r in building.Data.rooms) CreateRoom(r);
        Debug.Log($"[SafeExit] 방 {building.Data.rooms.Length}개 생성 완료");
    }

    // ---------- 배경·조명 ----------
    void SetupLook()
    {
        Camera cam = Camera.main;
        if (cam != null)
        {
            cam.clearFlags = CameraClearFlags.SolidColor;
            cam.backgroundColor = background;
        }
        Light sun = FindAnyObjectByType<Light>();
        if (sun != null)
        {
            sun.transform.rotation = Quaternion.Euler(55f, -30f, 0f);
            sun.intensity = 1.1f;
            sun.shadows = LightShadows.Soft;
        }
        RenderSettings.ambientLight = new Color(0.45f, 0.47f, 0.52f);
    }

    // ---------- 방 하나 ----------
    void CreateRoom(RoomData r)
    {
        if (r.rect_m == null || r.rect_m.Length < 4) return;
        float x0 = r.rect_m[0], y0 = r.rect_m[1], x1 = r.rect_m[2], y1 = r.rect_m[3];
        float baseY = r.level * BuildingView.FloorHeight;
        Vector3 center = new Vector3((x0 + x1) / 2f, baseY, (y0 + y1) / 2f);
        float w = x1 - x0, d = y1 - y0;

        var parent = new GameObject("Room_" + (string.IsNullOrEmpty(r.name) ? r.type : r.name));
        parent.transform.SetParent(transform);
        building.RegisterLevels(parent, r.level);

        if (r.type == "corridor")
        {
            // 복도 바닥: 벽·이름 없이 바닥만 (복도 전체를 채워서 방 문까지 이어지게)
            Box("CorridorFloor", parent.transform, center + Vector3.up * -0.035f, new Vector3(w, 0.04f, d), new Color(0.85f, 0.82f, 0.74f));
            return;
        }

        if (r.type == "structure")
        {
            // 기둥·설비: 들어갈 수 없는 덩어리
            Box("Block", parent.transform, center + Vector3.up * (structureHeight / 2f),
                new Vector3(w, structureHeight, d), new Color(0.30f, 0.31f, 0.35f));
            return;
        }

        // 바닥 (복도 바닥보다 살짝 아래)
        Box("Floor", parent.transform, center + Vector3.up * -0.04f, new Vector3(w, 0.04f, d), ColorOf(r.type));

        // 네 변의 낮은 벽 — 문 자리는 비워 두고, 그 자리에 문을 그린다
        Side(parent.transform, r, "S", x0, x1, y0, baseY);
        Side(parent.transform, r, "N", x0, x1, y1, baseY);
        Side(parent.transform, r, "W", y0, y1, x0, baseY);
        Side(parent.transform, r, "E", y0, y1, x1, baseY);

        if (!string.IsNullOrEmpty(r.name)) Label(parent.transform, r.name, center + Vector3.up * 0.05f, w, d);
    }

    // ---------- 벽 한 변 (문 구멍 포함) ----------
    // N/S 벽: from~to 는 x 범위, fixedPos 는 y / E/W 벽: from~to 는 y 범위, fixedPos 는 x
    void Side(Transform parent, RoomData r, string side, float from, float to, float fixedPos, float baseY)
    {
        bool horizontal = side == "N" || side == "S";
        var gaps = new System.Collections.Generic.List<DoorData>();
        if (r.doors != null)
            foreach (DoorData d in r.doors)
                if (d.side == side) gaps.Add(d);
        gaps.Sort((a, b) => a.center_m.CompareTo(b.center_m));

        float cursor = from;
        foreach (DoorData d in gaps)
        {
            float g0 = Mathf.Max(from, d.center_m - d.width_m / 2f);
            float g1 = Mathf.Min(to, d.center_m + d.width_m / 2f);
            WallPiece(parent, horizontal, cursor, g0, fixedPos, baseY);
            Door(parent, d, horizontal, g0, g1, fixedPos, baseY, side);
            cursor = g1;
        }
        WallPiece(parent, horizontal, cursor, to, fixedPos, baseY);
    }

    void WallPiece(Transform parent, bool horizontal, float a, float b, float fixedPos, float baseY)
    {
        float len = b - a;
        if (len < 0.05f) return;
        float mid = (a + b) / 2f, h = wallHeight, t = wallThickness;
        Vector3 pos = horizontal ? new Vector3(mid, baseY + h / 2f, fixedPos) : new Vector3(fixedPos, baseY + h / 2f, mid);
        Vector3 size = horizontal ? new Vector3(len, h, t) : new Vector3(t, h, len);
        Box("Wall", parent, pos, size, wallColor);
    }

    // 문: 문턱(바닥 띠) + 반쯤 열린 문짝 (안내도의 부채꼴 문 기호처럼)
    void Door(Transform parent, DoorData d, bool horizontal, float g0, float g1, float fixedPos, float baseY, string side)
    {
        Color c = d.kind == "exit" ? new Color(0.15f, 0.85f, 0.35f) : new Color(0.85f, 0.65f, 0.35f);
        float width = g1 - g0, mid = (g0 + g1) / 2f;

        // 문턱
        Vector3 sillPos = horizontal ? new Vector3(mid, baseY + 0.01f, fixedPos) : new Vector3(fixedPos, baseY + 0.01f, mid);
        Vector3 sillSize = horizontal ? new Vector3(width, 0.03f, 0.25f) : new Vector3(0.25f, 0.03f, width);
        Box("DoorSill", parent, sillPos, sillSize, c);

        // 문짝: 양문이면 두 짝, 아니면 한 짝. 경첩에서 복도 쪽(방 바깥)으로 45도 열린 모양
        int leaves = d.kind == "double" ? 2 : 1;
        float leafLen = width / leaves;
        // 방 바깥 방향: S 벽 → -z, N 벽 → +z, W 벽 → -x, E 벽 → +x
        Vector3 outward = side == "S" ? Vector3.back : side == "N" ? Vector3.forward : side == "W" ? Vector3.left : Vector3.right;
        Vector3 along = horizontal ? Vector3.right : Vector3.forward;

        for (int i = 0; i < leaves; i++)
        {
            // 한 짝: 시작점 경첩, 양문의 두 번째 짝: 끝점 경첩
            float hingeAt = i == 0 ? g0 : g1;
            Vector3 hinge = horizontal ? new Vector3(hingeAt, baseY, fixedPos) : new Vector3(fixedPos, baseY, hingeAt);
            Vector3 dirAlong = i == 0 ? along : -along;
            Vector3 leafDir = (dirAlong + outward).normalized;      // 45도 열림
            Vector3 center = hinge + leafDir * (leafLen / 2f) + Vector3.up * (wallHeight * 0.45f);

            GameObject leaf = GameObject.CreatePrimitive(PrimitiveType.Cube);
            leaf.name = "DoorLeaf";
            leaf.transform.SetParent(parent);
            leaf.transform.position = center;
            leaf.transform.rotation = Quaternion.LookRotation(leafDir, Vector3.up);
            leaf.transform.localScale = new Vector3(0.05f, wallHeight * 0.9f, leafLen);
            Destroy(leaf.GetComponent<Collider>());
            leaf.GetComponent<Renderer>().material.color = c;
        }
    }

    static Color ColorOf(string type)
    {
        switch (type)
        {
            case "office":    return new Color(0.30f, 0.38f, 0.52f);
            case "classroom": return new Color(0.26f, 0.44f, 0.62f);
            case "toilet":    return new Color(0.22f, 0.50f, 0.50f);
            case "entrance":  return new Color(0.20f, 0.52f, 0.32f);
            case "elevator":  return new Color(0.35f, 0.35f, 0.38f);
            case "info":      return new Color(0.62f, 0.56f, 0.26f);
            default:          return new Color(0.32f, 0.34f, 0.39f);
        }
    }

    // ---------- 도우미 ----------
    void Box(string name, Transform parent, Vector3 pos, Vector3 size, Color color)
    {
        GameObject go = GameObject.CreatePrimitive(PrimitiveType.Cube);
        go.name = name;
        go.transform.SetParent(parent);
        go.transform.position = pos;
        go.transform.localScale = size;
        Destroy(go.GetComponent<Collider>());
        go.GetComponent<Renderer>().material.color = color;
    }

    // 바닥에 눕힌 방 이름 (위에서 내려다볼 때 읽히도록)
    void Label(Transform parent, string text, Vector3 pos, float roomW, float roomD)
    {
        // 글자 한 개 폭 ≈ fontSize × characterSize × 0.1 (m). 방 폭의 85%, 방 깊이의 40% 안에 들어가게 줄인다
        float perChar = 48f * 0.1f;
        float fitW = roomW * 0.85f / (text.Length * perChar);
        float fitD = roomD * 0.40f / perChar;
        float size = Mathf.Min(labelSize, fitW, fitD);

        var go = new GameObject("Label");
        go.transform.SetParent(parent);
        go.transform.position = pos;
        go.transform.rotation = Quaternion.Euler(90f, 0f, 0f);
        TextMesh tm = go.AddComponent<TextMesh>();
        Font font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
        tm.font = font;
        go.GetComponent<MeshRenderer>().material = font.material;
        tm.text = text;
        tm.characterSize = size;
        tm.fontSize = 48;
        tm.anchor = TextAnchor.MiddleCenter;
        tm.color = new Color(1f, 1f, 1f, 0.9f);
    }
}
