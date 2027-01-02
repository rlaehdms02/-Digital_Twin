"""인터넷이 끊겼을 때 폰이 계산하는 경로(frontend/offline.js)가 서버 경로와 같은지 확인한다."""
import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

import app.main as main
from app.data_loader import BUILDINGS_DIR, load_building
from app.state import EmergencyState

OFFLINE_JS = Path(__file__).resolve().parents[2] / "frontend" / "offline.js"

RUN_JS = """
const SafeOffline = require(process.argv[1]);
let text = "";
process.stdin.on("data", (d) => { text += d; });
process.stdin.on("end", () => {
  const { building, cases } = JSON.parse(text);
  const out = cases.map((c) => SafeOffline.route(building, c.node, c.state, c.to));
  process.stdout.write(JSON.stringify(out));
});
"""


def test_state_has_all_smoke_edges():
    """불이 막은 통로에 연기까지 찼는지 폰도 알 수 있어야 한다 (smoke_edges 에는 겹친 통로가 빠진다)"""
    s = EmergencyState()
    s.block("E1")
    s.smoke_edges = {"E1", "E2"}
    d = s.to_dict()
    assert d["smoke_edges"] == ["E2"]
    assert d["smoke_all_edges"] == ["E1", "E2"]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js 가 없으면 건너뛴다 (서버 실행에는 필요 없음)")
@pytest.mark.parametrize("dataset", ["bldg01/2F", "test_2floor", "kh/2F"])
def test_phone_route_matches_server(monkeypatch, dataset):
    building = load_building(BUILDINGS_DIR / dataset)
    state = EmergencyState()
    monkeypatch.setattr(main, "building", building)
    monkeypatch.setattr(main, "state", state)

    cases, expected = [], []

    def collect(targets=(None,)):
        for node in building["nodes"]:
            for to in targets:
                cases.append({"node": node, "to": to, "state": state.to_dict()})
                expected.append(main.route_for(node, to))

    collect([None, *building["nodes"]])                      # 평상시: 출구 안내 + 모든 목적지 길찾기
    for scenario in building["scenarios"]:                   # 화재 시나리오마다, 연기와 불이 번지는 동안에도
        state.reset()
        for fire in scenario["fires"]:
            state.add_fire(fire["node_id"], fire["block_edges"])
        for seconds in (0, 5, 15, 40, 120, 600):
            state.advance(building, seconds)
            collect()
    for edge in building["edges"]:                           # 통로 하나씩 막았을 때
        state.reset()
        state.block(edge)
        collect()

    payload = json.dumps({"building": main.get_building(), "cases": cases})
    done = subprocess.run(["node", "-e", RUN_JS, str(OFFLINE_JS)], input=payload,
                          capture_output=True, encoding="utf-8", check=True)
    for case, want, got in zip(cases, expected, json.loads(done.stdout), strict=True):
        where = (dataset, case["node"], case["to"], case["state"]["blocked_edges"])
        if want["distance_m"] is not None:
            assert math.isclose(got.pop("distance_m"), want.pop("distance_m"), abs_tol=1e-6), where
        assert got == want, where
