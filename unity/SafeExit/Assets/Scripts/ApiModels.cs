using System;

// 서버(FastAPI) JSON 과 모양을 맞춘 데이터 클래스.
// JsonUtility 는 클래스의 '필드 이름'과 JSON 키가 같으면 자동으로 채워 준다.

[Serializable]
public class NodeData
{
    public string id;      // "P1"
    public string name;    // "서측 복도 끝 (엘리베이터 앞)"
    public string type;    // "corridor", "junction", "exit"
    public float[] pos_m;  // [x, y] 도면 좌표 (미터)
}

[Serializable]
public class EdgeData
{
    public string id;      // "E_P1_P2"
    public string from;    // "P1"
    public string to;      // "P2"
    public float length_m;
}

[Serializable]
public class BuildingData
{
    public string building_id;
    public string floor_id;
    public NodeData[] nodes;
    public EdgeData[] edges;
    public string[] exits;
}
