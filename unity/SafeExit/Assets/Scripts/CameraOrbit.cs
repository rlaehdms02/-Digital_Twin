using UnityEngine;
using UnityEngine.InputSystem;

// 관제 화면 카메라: 마우스로 둘러보기
//  · 오른쪽 버튼 드래그 = 회전
//  · 가운데 버튼 드래그 = 이동
//  · 휠 = 확대/축소
//  · F 키 = 처음 시점으로
public class CameraOrbit : MonoBehaviour
{
    public BuildingView building;

    [Header("감도")]
    public float rotateSpeed = 0.25f;
    public float panSpeed = 0.03f;
    [Range(0.05f, 0.4f)] public float zoomStep = 0.15f;   // 휠 한 칸에 확대/축소되는 비율

    Vector3 target;          // 바라보는 중심점
    float distance = 30f;
    float yaw = 0f, pitch = 55f;
    bool ready;

    void Start()
    {
        if (building == null) building = FindAnyObjectByType<BuildingView>();
    }

    void LateUpdate()
    {
        if (!ready)
        {
            // 건물을 다 그린 뒤, BuildingView 가 놓아 둔 카메라 위치를 시작점으로 삼는다
            if (building == null || building.Data == null) return;
            ResetView();
            ready = true;
        }

        Mouse mouse = Mouse.current;
        if (mouse != null)
        {
            Vector2 delta = mouse.delta.ReadValue();

            if (mouse.rightButton.isPressed)
            {
                yaw += delta.x * rotateSpeed;
                pitch = Mathf.Clamp(pitch - delta.y * rotateSpeed, 10f, 89f);
            }
            if (mouse.middleButton.isPressed)
            {
                Vector3 right = transform.right; right.y = 0f;
                Vector3 forward = transform.forward; forward.y = 0f;
                target -= (right.normalized * delta.x + forward.normalized * delta.y) * panSpeed * distance * 0.1f;
            }

            // 휠: 값의 크기는 환경마다 달라서(±1 또는 ±120) 방향만 보고 한 칸에 15%씩
            float scroll = mouse.scroll.ReadValue().y;
            if (scroll > 0.01f) distance *= 1f - zoomStep;
            else if (scroll < -0.01f) distance *= 1f + zoomStep;
            distance = Mathf.Clamp(distance, 5f, 150f);
        }

        if (Keyboard.current != null && Keyboard.current.fKey.wasPressedThisFrame) ResetView();

        Quaternion rot = Quaternion.Euler(pitch, yaw, 0f);
        transform.position = target + rot * new Vector3(0f, 0f, -distance);
        transform.LookAt(target);
    }

    void ResetView()
    {
        // 모든 노드의 가운데를 중심으로
        Bounds b = new Bounds();
        bool first = true;
        foreach (GameObject go in building.nodeObjects.Values)
        {
            if (first) { b = new Bounds(go.transform.position, Vector3.zero); first = false; }
            else b.Encapsulate(go.transform.position);
        }
        target = b.center;   // 여러 층이면 층 사이 높이를 바라본다
        distance = Mathf.Max(b.size.x, b.size.z) * 1.2f + 5f;
        yaw = 0f;
        pitch = 55f;
    }
}