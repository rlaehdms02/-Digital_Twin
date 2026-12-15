using System;
using System.Collections.Concurrent;
using System.Net.WebSockets;
using System.Text;
using System.Threading;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using UnityEngine;

// 서버 WebSocket(/ws/{노드})에 연결해서 경로·화재 상황을 실시간으로 받는다.
// 받는 일은 백그라운드에서 하고, 화면 바꾸기는 Unity 메인 스레드(Update)에서 한다.
public class LiveClient : MonoBehaviour
{
    [Header("연결")]
    public string wsUrl = "ws://localhost:8000/ws/";
    [Tooltip("관제 화면에서 대피 경로를 보여 줄 기준 위치")]
    public string watchNode = "P1";

    [Header("연결 대상")]
    public BuildingView building;

    public RouteMessage Latest { get; private set; }   // 관리자 패널에서 표시용
    public int Version { get; private set; }           // 새 메시지를 받을 때마다 1씩 증가 (다른 스크립트가 변화 감지용)
    public bool Connected { get; private set; }

    readonly ConcurrentQueue<string> inbox = new ConcurrentQueue<string>();
    CancellationTokenSource cts;
    CancellationTokenSource connCts;   // 지금 연결 하나만 끊을 때 사용 (기준 위치 바꾸기)
    volatile bool switching;
    bool needsApply;   // 건물이 아직 안 그려졌을 때 받은 메시지를 나중에 반영하기 위한 표시

    // 관리자 패널에서 기준 위치를 바꾸면 연결을 끊고 새 위치로 다시 연결한다
    public void Watch(string nodeId)
    {
        if (string.IsNullOrEmpty(nodeId) || nodeId == watchNode) return;
        watchNode = nodeId;
        switching = true;
        connCts?.Cancel();
    }

    void Start()
    {
        if (building == null) building = FindAnyObjectByType<BuildingView>();
        cts = new CancellationTokenSource();
        _ = RunAsync(cts.Token);   // 백그라운드에서 연결 시작
    }

    void OnDestroy()
    {
        cts?.Cancel();   // Play 를 멈추면 연결도 정리
    }

    // ---------- 메인 스레드: 받은 메시지로 화면 갱신 ----------
    void Update()
    {
        while (inbox.TryDequeue(out string json))
        {
            // 출구로 갈 수 없으면 서버가 "distance_m": null 을 보낸다.
            // JsonUtility 는 숫자 칸의 null 을 못 읽어서 0 으로 바꿔 준다.
            json = Regex.Replace(json, "\"distance_m\"\\s*:\\s*null", "\"distance_m\":0");
            RouteMessage msg = JsonUtility.FromJson<RouteMessage>(json);
            if (msg == null || msg.type != "route_update") continue;
            Latest = msg;
            Version++;
            needsApply = true;
        }

        // 건물 그리기가 끝난 뒤에 최신 상황을 화면에 반영
        if (needsApply && building != null && building.Data != null)
        {
            building.ApplyState(Latest.route, Latest.state);
            needsApply = false;
        }
    }

    // ---------- 백그라운드: 연결 유지, 끊기면 2초 뒤 재연결 ----------
    async Task RunAsync(CancellationToken token)
    {
        while (!token.IsCancellationRequested)
        {
            connCts = CancellationTokenSource.CreateLinkedTokenSource(token);
            CancellationToken ct = connCts.Token;
            string node = watchNode;

            using (var ws = new ClientWebSocket())
            {
                try
                {
                    await ws.ConnectAsync(new Uri(wsUrl + node), ct);
                    Connected = true;
                    Debug.Log($"[SafeExit] WebSocket 연결됨: {node}");
                    await ReceiveLoop(ws, ct);
                }
                catch (Exception e) when (!token.IsCancellationRequested)
                {
                    if (!switching) Debug.LogWarning($"[SafeExit] WebSocket 끊김: {e.Message}");
                }
                catch (OperationCanceledException) { }
                finally
                {
                    Connected = false;
                }
            }

            if (switching) { switching = false; continue; }   // 위치 변경이면 바로 다시 연결
            try { await Task.Delay(2000, token); } catch (OperationCanceledException) { }
        }
    }

    async Task ReceiveLoop(ClientWebSocket ws, CancellationToken token)
    {
        var buffer = new byte[8192];
        var sb = new StringBuilder();

        while (ws.State == WebSocketState.Open && !token.IsCancellationRequested)
        {
            WebSocketReceiveResult result = await ws.ReceiveAsync(new ArraySegment<byte>(buffer), token);
            if (result.MessageType == WebSocketMessageType.Close) break;

            sb.Append(Encoding.UTF8.GetString(buffer, 0, result.Count));
            if (result.EndOfMessage)   // 메시지가 여러 조각으로 올 수 있어서 끝까지 모은다
            {
                inbox.Enqueue(sb.ToString());
                sb.Clear();
            }
        }
    }
}