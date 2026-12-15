using System.Collections.Generic;
using UnityEngine;

// 화재 지점에는 불, 막힌 통로에는 연기 파티클을 만든다.
// 에셋 없이 코드만으로 만든다 (파티클 모양 텍스처도 코드로 그림).
public class FireEffects : MonoBehaviour
{
    [Header("크기 조절")]
    public float fireScale = 1f;
    public float smokeScale = 1f;

    readonly Dictionary<string, ParticleSystem> fires = new Dictionary<string, ParticleSystem>();
    readonly Dictionary<string, ParticleSystem> smokes = new Dictionary<string, ParticleSystem>();
    Material particleMaterial;

    // 서버 상황과 화면을 맞춘다: 새로 생긴 곳은 만들고, 사라진 곳은 지운다
    public void Sync(Dictionary<string, Vector3> firePositions, Dictionary<string, Vector3> smokePositions)
    {
        SyncGroup(fires, firePositions, CreateFire);
        SyncGroup(smokes, smokePositions, CreateSmoke);
    }

    void SyncGroup(Dictionary<string, ParticleSystem> current, Dictionary<string, Vector3> wanted,
                   System.Func<string, Vector3, ParticleSystem> create)
    {
        // 더 이상 필요 없는 것 지우기
        var remove = new List<string>();
        foreach (string id in current.Keys) if (!wanted.ContainsKey(id)) remove.Add(id);
        foreach (string id in remove)
        {
            Destroy(current[id].gameObject);
            current.Remove(id);
        }
        // 새로 필요한 것 만들기
        foreach (var pair in wanted)
            if (!current.ContainsKey(pair.Key)) current[pair.Key] = create(pair.Key, pair.Value);
    }

    // ---------- 불: 주황→빨강, 빠르게 위로, 짧게 ----------
    ParticleSystem CreateFire(string id, Vector3 pos)
    {
        ParticleSystem ps = NewSystem("Fire_" + id, pos + Vector3.up * 0.3f);

        var main = ps.main;
        main.startLifetime = 0.8f;
        main.startSpeed = 2.5f * fireScale;
        main.startSize = new ParticleSystem.MinMaxCurve(0.4f * fireScale, 0.9f * fireScale);
        main.startColor = new ParticleSystem.MinMaxGradient(new Color(1f, 0.85f, 0.2f), new Color(1f, 0.35f, 0.05f));
        main.maxParticles = 200;

        var emission = ps.emission;
        emission.rateOverTime = 60f;

        var shape = ps.shape;
        shape.shapeType = ParticleSystemShapeType.Cone;
        shape.angle = 12f;
        shape.radius = 0.35f * fireScale;

        FadeOut(ps, new Color(1f, 0.6f, 0.1f), new Color(0.8f, 0.1f, 0.05f));
        ps.Play();
        return ps;
    }

    // ---------- 연기: 회색, 천천히 위로 퍼지며, 오래 ----------
    ParticleSystem CreateSmoke(string id, Vector3 pos)
    {
        ParticleSystem ps = NewSystem("Smoke_" + id, pos);

        var main = ps.main;
        main.startLifetime = 3.5f;
        main.startSpeed = 0.8f * smokeScale;
        main.startSize = new ParticleSystem.MinMaxCurve(1.2f * smokeScale, 2.2f * smokeScale);
        main.startColor = new ParticleSystem.MinMaxGradient(new Color(0.35f, 0.35f, 0.35f, 0.7f), new Color(0.55f, 0.55f, 0.55f, 0.5f));
        main.maxParticles = 150;

        var emission = ps.emission;
        emission.rateOverTime = 15f;

        var shape = ps.shape;
        shape.shapeType = ParticleSystemShapeType.Cone;
        shape.angle = 30f;
        shape.radius = 1.0f * smokeScale;

        var size = ps.sizeOverLifetime;   // 위로 갈수록 커짐
        size.enabled = true;
        size.size = new ParticleSystem.MinMaxCurve(1f, AnimationCurve.Linear(0f, 0.6f, 1f, 1.6f));

        FadeOut(ps, new Color(0.5f, 0.5f, 0.5f), new Color(0.3f, 0.3f, 0.3f));
        ps.Play();
        return ps;
    }

    // ---------- 공통 ----------
    ParticleSystem NewSystem(string name, Vector3 pos)
    {
        GameObject go = new GameObject(name);
        go.transform.SetParent(transform);
        go.transform.position = pos;
        go.transform.rotation = Quaternion.Euler(-90f, 0f, 0f);   // 파티클이 위(+Y)로 나가게

        ParticleSystem ps = go.AddComponent<ParticleSystem>();
        ps.Stop(true, ParticleSystemStopBehavior.StopEmittingAndClear);   // 설정 바꾸기 전에 멈춤

        var main = ps.main;
        main.simulationSpace = ParticleSystemSimulationSpace.World;
        main.loop = true;

        go.GetComponent<ParticleSystemRenderer>().material = GetMaterial();
        return ps;
    }

    // 시간이 지나면서 색이 바뀌고 투명해지게
    static void FadeOut(ParticleSystem ps, Color start, Color end)
    {
        var col = ps.colorOverLifetime;
        col.enabled = true;
        var g = new Gradient();
        g.SetKeys(
            new[] { new GradientColorKey(start, 0f), new GradientColorKey(end, 1f) },
            new[] { new GradientAlphaKey(0.9f, 0f), new GradientAlphaKey(0.6f, 0.5f), new GradientAlphaKey(0f, 1f) });
        col.color = new ParticleSystem.MinMaxGradient(g);
    }

    // 가운데가 진하고 가장자리가 흐린 동그라미 텍스처를 코드로 그려서 재사용
    Material GetMaterial()
    {
        if (particleMaterial != null) return particleMaterial;

        const int size = 64;
        var tex = new Texture2D(size, size, TextureFormat.RGBA32, false);
        float r = size / 2f;
        for (int y = 0; y < size; y++)
            for (int x = 0; x < size; x++)
            {
                float d = Vector2.Distance(new Vector2(x + 0.5f, y + 0.5f), new Vector2(r, r)) / r;
                float a = Mathf.Clamp01(1f - d);
                tex.SetPixel(x, y, new Color(1f, 1f, 1f, a * a));
            }
        tex.Apply();

        // Sprites/Default: 반투명 + 파티클 색(정점 색)을 그대로 쓰는 간단한 셰이더
        Shader shader = Shader.Find("Sprites/Default");
        if (shader == null) shader = Shader.Find("Universal Render Pipeline/Particles/Unlit");
        particleMaterial = new Material(shader) { mainTexture = tex };
        return particleMaterial;
    }
}