"""40차 A-GRA 하네스 단계(DEC-114)의 도구 시험 (TC-QA-221~222). 하네스 설치·docker 없이 돈다.

uv run python -m pytest qa/conformance/tests -q
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import agra_harness as G  # noqa: E402


def fake_install(tmp: Path) -> Path:
    (tmp / "compliance_test_harness" / "MA" / "C2").mkdir(parents=True)
    (tmp / "common_utils").mkdir()
    (tmp / "configs").mkdir()
    (tmp / "configs" / "test-config.yaml").write_text("message_timeout_seconds: 6.0\nxml_generation_seed: 42\n")
    (tmp / "release-notes.md").write_text("# Release Notes\n\n## 1.2.2.a\n\n- x\n")
    return tmp


def ok_run(args, **kw):  # noqa: ANN001, ANN003
    out = "29.9.2" if args[1] == "info" else "sha256:ddf7257f439d0000"
    return subprocess.CompletedProcess(args, 0, out, "")


def test_skip_without_install(tmp_path: Path) -> None:
    assert G.discover({})["status"] == G.SKIP
    d = G.discover({"AGRA_HARNESS_DIR": str(tmp_path)})
    assert d["status"] == G.SKIP and "compliance_test_harness" in d["reason"]


def test_skip_without_engine(tmp_path: Path) -> None:
    env = {"AGRA_HARNESS_DIR": str(fake_install(tmp_path))}
    d = G.discover(env, which=lambda _: None)
    assert d["status"] == G.SKIP and "docker" in d["reason"] and d["release"] == "1.2.2.a"
    bad = lambda a, **k: subprocess.CompletedProcess(a, 1, "", "err")  # noqa: E731
    assert "엔진" in G.discover(env, which=lambda _: "docker", run=bad)["reason"]


def test_skip_without_image(tmp_path: Path) -> None:
    env = {"AGRA_HARNESS_DIR": str(fake_install(tmp_path)), "AGRA_HARNESS_IMAGE": "nope:1"}

    def run(a, **k):  # noqa: ANN001, ANN003
        return subprocess.CompletedProcess(a, 1 if "nope:1" in a else 0, "29.9.2", "")
    d = G.discover(env, which=lambda _: "docker", run=run)
    assert d["status"] == G.SKIP and "nope:1" in d["reason"]


def test_ready(tmp_path: Path) -> None:
    d = G.discover({"AGRA_HARNESS_DIR": str(fake_install(tmp_path))}, which=lambda _: "docker", run=ok_run)
    assert d["status"] == "준비" and d["image_id"] == "ddf7257f439d" and d["engine"] == "Docker 29.9.2"


def test_skip_stage_writes_summary(tmp_path: Path) -> None:
    s = G.run_stage(tmp_path / "o", [42, 1], env={})
    assert s["status"] == G.SKIP and (tmp_path / "o" / "agra_summary.json").exists()
    assert s["sut"]["schema_version"] == "005.0a.ASK" and s["sut"]["envelope"] == "on" and s["seeds"] == [42, 1]
    assert G.line(s).startswith("A-GRA 하네스 단계: 건너뜀")


def test_seeded_config() -> None:
    assert "xml_generation_seed: 1\n" in G.seeded_config("a: 1\nxml_generation_seed: 42\n", 1)
    assert G.seeded_config("a: 1\n", 7).endswith("xml_generation_seed: 7\n")


def test_needs_response(tmp_path: Path) -> None:
    b = tmp_path / "C2"
    b.mkdir()
    (b / "test_a.py").write_text("# Step 1: Send X\n# Step 2: Wait for Y\n")
    (b / "test_b.py").write_text("# Step 1: Send X\n")
    assert G.classify_bundle(b) == {"test_a": True, "test_b": False}


def test_parse_report_separates_no_response() -> None:
    def t(name: str, oc: str, msg: str = "") -> dict:
        x = {"nodeid": f"compliance_test_harness/MA/C2/{name}.py::{name}", "outcome": oc}
        if msg:
            x["call"] = {"crash": {"message": msg}}
        return x
    rep = {"summary": {"collected": 4}, "duration": 12.3,
           "tests": [t("test_a", "passed"), t("test_b", "passed"),
                     t("test_c", "failed", "AssertionError: No MA_SystemNotification message received within 6.0 seconds"),
                     t("test_d", "failed", "XSD validation failed")]}
    need = {"test_a": True, "test_b": False, "test_c": True, "test_d": True}
    c = G.parse_report(rep, need)
    assert (c["pass_response"], c["pass_no_response"], c["fail"]) == (1, 1, 2)
    assert (c["n_response"], c["n_no_response"]) == (3, 1)
    assert c["fail_kinds"] == {"시간초과(미수신)": 1, "XSD·형식": 1}
    assert c["missing"] == {"MA_SystemNotification": 1} and c["passed_response_tests"] == ["test_a"]
    s = {"status": "완료", "release": "1.2.2.a", "bundle": "MA-C2", "bundle_n": 4, "no_response_n": 1,
         "sut": {"transport": "stomp", "schema_version": "005.0a.ASK", "envelope": "on"},
         "runs": [{"seed": 42, "counts": c}]}
    ln = G.line(s)
    assert "SUT 출력으로 통과 1/3·실패 2" in ln and "응답 불요 1건 중 통과 1(점수 아님)" in ln and "1.2.2.a" in ln


def test_last_counters() -> None:
    log = 'x counters {"a": 1}\ny counters {"a": 2, "b": 3}\n'
    assert G.last_counters(log) == {"a": 2, "b": 3} and G.last_counters("") == {}


LOG = """compliance_test_harness/MA/VI/test_a.py::test_a 
INFO     compliance_test_harness.MA.VI.test_a:test_a.py:90 Received MA_FlightCommand
PASSED
compliance_test_harness/MA/VI/test_b.py::test_b 
INFO     compliance_test_harness.MA.VI.test_b:test_b.py:70 Received SubsystemStatus
PASSED
compliance_test_harness/MA/VI/test_c.py::test_c 
PASSED
compliance_test_harness/MA/VI/test_d.py::test_d 
FAILED
"""


def test_runtime_classification() -> None:
    """실행 로그 기준: SUT 토픽 메시지를 받은 통과만 SUT 출력으로 센다. 하네스가 자기 메시지를 받은 통과(test_b)와
    꺼진 OPT 조각이라 아무것도 받지 않은 통과(test_c, 정적으로는 Wait 단계 있음)는 응답 불요"""
    rec = G.received_by_test(LOG)
    assert rec == {"test_a": ["MA_FlightCommand"], "test_b": ["SubsystemStatus"], "test_c": [], "test_d": []}
    tests = [{"nodeid": f"compliance_test_harness/MA/VI/{n}.py::{n}", "outcome": o}
             for n, o in (("test_a", "passed"), ("test_b", "passed"), ("test_c", "passed"), ("test_d", "failed"))]
    need = {"test_a": True, "test_b": True, "test_c": True, "test_d": False}
    c = G.parse_report({"tests": tests}, need, rec, G.AGENT_OUT)
    assert (c["pass_response"], c["pass_no_response"], c["fail"], c["fail_no_response"]) == (1, 2, 1, 0)
    assert c["via"] == {"test_a": ["MA_FlightCommand"]} and c["basis"].startswith("실행")
    s = {"status": "완료", "release": "1.2.2.a", "bundles": [{"bundle": "MA-VI", "bundle_n": 4, "runs": [
        {"seed": 1, "counts": c}], "sut": {"component": "Agent", "schema_version": "005.0a.ASK", "vehicles": 1,
                                         "vehicle": "uav-001"}}]}
    assert "SUT 출력으로 통과 1, 응답 불요 통과 2(점수 아님), 실패 1 (계 4)" in G.line(s)


def test_one_vehicle_scenario() -> None:
    src = {"entities": [{"id": "gcs-01", "kind": "gcs"}, {"id": "uav-001", "kind": "uav", "autonomy": {"ma_plugin": "x"}},
                        {"id": "uav-002", "kind": "uav"}, {"id": "tgt-1", "kind": "ground_target"}],
           "mission_plan": {"plan_id": "p", "tasks": [
               {"task_id": "t1", "assignees": ["uav-001", "uav-002"], "move_to": {}},
               {"task_id": "t2", "assignees": ["uav-001"], "strike": {}}], "formations": [{}]},
           "run": {"mode": "realtime", "rate": 10.0, "duration_s": 10}}
    sc = G.one_vehicle_scenario(src)
    assert [e["id"] for e in sc["entities"]] == ["gcs-01", "uav-001", "tgt-1"]
    assert sc["entities"][1]["autonomy"] == {"ma_plugin": "waypoint"}
    assert sc["mission_plan"]["tasks"] == [{"task_id": "t1", "assignees": ["uav-001"], "move_to": {}}]
    assert sc["run"]["mode"] == "lockstep" and sc["run"]["rate"] == 1.0


def test_fail_kind_message_name_not_xsd() -> None:
    assert G.fail_kind("AssertionError: No RoutePlanValidationCommand message received within 6.0 seconds") == "시간초과(미수신)"
    assert G.fail_kind("XSD validation failed: element x") == "XSD·형식"
