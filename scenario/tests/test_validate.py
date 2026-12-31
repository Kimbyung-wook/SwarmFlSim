import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from swarm_scenario import ScenarioError, check, schema, validate
from swarm_scenario.validate import BUILTIN_LINK_PROFILES, IMPLEMENTED_DYNAMICS, MAX_ENTITY_ID_LEN, MAX_RATE
from swarm_scenario.cli import main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _uav(doc: dict, n: int = 1) -> dict:
    return next(e for e in doc["entities"] if e["id"] == f"uav-{n:03d}")


# TC-SCN-001: 스키마 자체와 예제 시나리오가 유효하다
def test_schema_is_valid_draft_2020_12():
    Draft202012Validator.check_schema(schema())


@pytest.mark.parametrize("path", sorted(EXAMPLES.glob("*.json")), ids=lambda p: p.name)
def test_examples_valid(path):
    assert validate(json.loads(path.read_text(encoding="utf-8"))) == []


def test_example_composition(doc):
    kinds = [e["kind"] for e in doc["entities"]]
    assert kinds.count("uav") >= 20 and kinds.count("gcs") == 1 and kinds.count("ground_target") >= 2


# TC-SCN-002: 스키마 위반을 경로와 함께 보고한다
def _drop_name(d): del d["name"]
def _bad_id(d): _uav(d)["id"] = "UAV_1"
def _long_id(d): _uav(d)["id"] = "uav-" + "1" * 40
def _frame_hz(d): d["run"]["frame_hz"] = 30
def _typo(d): _uav(d)["initail"] = _uav(d).pop("initial")
def _kind(d): _uav(d)["kind"] = "helicopter"
def _full_enum(d): _uav(d)["kind"] = "ENTITY_KIND_UAV"
def _weapon_count(d): _uav(d)["payloads"][1].pop("count")
def _scripted(d): next(e for e in d["entities"] if e["dynamics"] == "scripted").pop("script_path")
def _two_tasks(d): d["mission_plan"]["tasks"][0]["hold"] = {}
def _no_task(d): d["mission_plan"]["tasks"][0].pop("search_area")
def _realtime_rate(d): d["run"].update(mode="realtime", rate=2.0)
def _lat(d): _uav(d)["initial"]["position"]["lat_deg"] = 91.0
def _no_entities(d): d["entities"] = []
def _version(d): d["schema_version"] = "9.9"
def _area_both(d):
    a = d["engagement_criteria"]["no_strike"][0]
    a["polygon"] = {"vertices": [a["circle"]["center"]] * 3}


@pytest.mark.parametrize("mutate,path", [
    (_drop_name, ""),
    (_bad_id, "/entities/1/id"),
    (_long_id, "/entities/1/id"),
    (_frame_hz, "/run/frame_hz"),
    (_typo, "/entities/1"),
    (_kind, "/entities/1/kind"),
    (_full_enum, "/entities/1/kind"),
    (_weapon_count, "/entities/1/payloads/1"),
    (_scripted, "/entities/24"),
    (_two_tasks, "/mission_plan/tasks/0"),
    (_no_task, "/mission_plan/tasks/0"),
    (_realtime_rate, "/run/rate"),
    (_lat, "/entities/1/initial/position/lat_deg"),
    (_no_entities, "/entities"),
    (_version, "/schema_version"),
    (_area_both, "/engagement_criteria/no_strike/0"),
], ids=lambda v: getattr(v, "__name__", v))
def test_schema_violations(doc, mutate, path):
    mutate(doc)
    issues = validate(doc)
    assert issues, "위반이 검출되어야 한다"
    assert path in [i.path for i in issues], issues
    with pytest.raises(ScenarioError):
        check(doc)


# TC-SCN-003: 의미 검증 (참조 무결성, 범위)
def _dup_id(d): _uav(d, 2)["id"] = "uav-001"
def _outside(d): _uav(d)["initial"]["position"]["lon_deg"] = 127.0
def _not_korea(d): d["map"]["extent"]["west_deg"] = 120.0
def _origin(d): d["map"]["origin"]["lat_deg"] = 36.5
def _extent_order(d): d["map"]["extent"]["south_deg"] = 38.5
def _gcs_ref(d): _uav(d)["controlling_gcs"] = "uav-002"
def _gcs_missing(d): _uav(d)["controlling_gcs"] = "gcs-09"
def _dup_payload(d): _uav(d)["payloads"][1]["id"] = "cam0"
def _assignee(d): d["mission_plan"]["tasks"][1]["assignees"].append("uav-999")
def _target(d): d["mission_plan"]["tasks"][2]["strike"]["target_id"] = "tgt-999"
def _dup_task(d): d["mission_plan"]["tasks"][1]["task_id"] = "task-001"
def _leader(d): d["mission_plan"]["formations"][0]["leader"] = "uav-020"
def _member(d): d["mission_plan"]["formations"][1]["members"].append("uav-999")
def _script_out(d): next(e for e in d["entities"] if e["dynamics"] == "scripted")["script_path"][1]["lat_deg"] = 39.0
def _custom(d):
    d["mission_plan"]["formations"][0].update(shape="custom", custom_offsets_m=[{"x": 1.0}])


@pytest.mark.parametrize("mutate,path", [
    (_dup_id, "/entities/2/id"),
    (_outside, "/entities/1/initial/position"),
    (_not_korea, "/map/extent"),
    (_origin, "/map/origin"),
    (_extent_order, "/map/extent"),
    (_gcs_ref, "/entities/1/controlling_gcs"),
    (_gcs_missing, "/entities/1/controlling_gcs"),
    (_dup_payload, "/entities/1/payloads/1/id"),
    (_assignee, "/mission_plan/tasks/1/assignees/10"),
    (_target, "/mission_plan/tasks/2/strike/target_id"),
    (_dup_task, "/mission_plan/tasks/1/task_id"),
    (_leader, "/mission_plan/formations/0/leader"),
    (_member, "/mission_plan/formations/1/members/10"),
    (_script_out, "/entities/24/script_path/1"),
    (_custom, "/mission_plan/formations/0/custom_offsets_m"),
], ids=lambda v: getattr(v, "__name__", v))
def test_semantic_violations(doc, mutate, path):
    mutate(doc)
    issues = validate(doc)
    assert path in [i.path for i in issues], issues


def test_cli_validate(tmp_path, doc, capsys):
    good = EXAMPLES / "korea_east_strike_20.json"
    _frame_hz(doc)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(doc), encoding="utf-8")
    assert main(["validate", str(good)]) == 0
    assert main(["validate", str(good), str(bad)]) == 1
    assert "/run/frame_hz" in capsys.readouterr().out


# TC-SCN-014: 구현된 DoF(dof2·dof3·dof5·dof6·scripted·static) 모두 통과, 미지원 문자열은 스키마 거부 (IMP-SCN-011, IMP-SCN-014, IMP-SCN-018)
def test_unimplemented_dynamics_rejected(doc):
    _uav(doc)["dynamics"] = "dof9"
    issues = validate(doc)
    assert any(i.path == "/entities/1/dynamics" for i in issues), issues
    with pytest.raises(ScenarioError):
        check(doc)


@pytest.mark.parametrize("dyn", sorted(IMPLEMENTED_DYNAMICS))
def test_implemented_dynamics_pass(doc, dyn):
    ent = _uav(doc)
    ent["dynamics"] = dyn
    if dyn == "scripted":
        ent["script_path"] = [ent["initial"]["position"], {**ent["initial"]["position"], "lat_deg": 37.4}]
    assert [i for i in validate(doc) if i.path.endswith("/dynamics")] == []


def test_dynamics_allowlist_single_place():
    assert {"dof2", "dof3", "dof5", "dof6", "scripted", "static"} <= IMPLEMENTED_DYNAMICS


# TC-SCN-025: 5-DoF F-16 + M61A1 gun_20mm + bfm_rule/bfm_rl + dof5_f16 시나리오 검증 (IMP-SCN-018, OPN-098)
@pytest.mark.parametrize("ma_plugin", ["bfm_rule", "bfm_rl"])
def test_tc_scn_025_dof5_f16_and_gun_20mm_valid(doc, ma_plugin):
    ent = _uav(doc)
    ent["dynamics"] = "dof5"
    ent["airframe"] = "f16"
    ent["autonomy"] = {"ma_plugin": ma_plugin, "fa_plugin": "dof5_f16"}
    ent["payloads"] = [{"id": "gun0", "type": "gun_20mm", "profile": "m61a1", "count": 511}]
    assert validate(doc) == []

    # gun_20mm count=0 거부
    ent["payloads"][0]["count"] = 0
    assert any(i.path.endswith("/payloads/0/count") for i in validate(doc))


# TC-SCN-021: Aerosonde 6-DoF 시나리오(dof6_pid / dof6_3loop + dynamics_params)가 검증·CLI를 통과한다 (IMP-SCN-014, DEC-126)
@pytest.mark.parametrize("fa_plugin,fa_params", [
    ("dof6_pid", {"l1_dist_m": 100.0, "anti_windup": True}),
    ("dof6_3loop", {"guidance_law": "png", "turn_mode": "bank", "anti_windup": True}),
])
def test_tc_scn_021_dof6_scenario_valid(tmp_path, doc, fa_plugin, fa_params):
    ent = _uav(doc)
    ent["dynamics"] = "dof6"
    ent["airframe"] = "aerosonde"
    ent["autonomy"]["fa_plugin"] = fa_plugin
    ent["autonomy"]["fa_params"] = fa_params
    ent["dynamics_params"] = {"act_bw_rps": 25.0, "engine_tau_s": 0.3}
    assert validate(doc) == []
    p = tmp_path / f"dof6_{fa_plugin}.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    assert main(["validate", str(p)]) == 0


# TC-SCN-015: run.epoch_utc (DEC-098) — 시간대 필수, 형식 오류는 검증 오류
@pytest.mark.parametrize("value", ["2026-01-01T00:00:00Z", "2026-01-01T09:00:00+09:00", "2026-01-01T00:00:00.250000Z"])
def test_epoch_utc_accepted(doc, value):
    doc["run"]["epoch_utc"] = value
    assert validate(doc) == []


@pytest.mark.parametrize("value", [
    "2026-01-01T00:00:00",        # 시간대 없음
    "2026-01-01",                 # 날짜만
    "2026-13-01T00:00:00Z",       # 없는 달
    "2026-01-01 00:00:00Z",       # T 없음
    "not a time",
    "1970-01-01T00:00:00Z",       # 0은 '비움'
    "1970-01-01T09:00:00+09:00",  # 같은 시각
    1767225600,                   # 숫자
])
def test_epoch_utc_rejected(doc, value):
    doc["run"]["epoch_utc"] = value
    issues = validate(doc)
    assert any(i.path == "/run/epoch_utc" for i in issues), issues
    with pytest.raises(ScenarioError):
        check(doc)


# TC-SCN-017: 엔티티 ID 25자 제한 (DEC-050, Core kMaxScenarioEntityId 일치)
def test_entity_id_length_25_limit(doc):
    doc.pop("mission_plan", None)
    id_25 = "uav-" + "a" * (MAX_ENTITY_ID_LEN - 4)
    assert len(id_25) == 25
    _uav(doc)["id"] = id_25
    assert validate(doc) == []

    # lockstep participants는 프로세스 ID로 32자까지 허용한다
    doc["run"]["participants"] = ["agent-host-" + "1" * 21]
    assert len(doc["run"]["participants"][0]) == 32
    assert validate(doc) == []

    # 26자 엔티티 ID는 거부한다
    id_26 = "uav-" + "b" * 22
    assert len(id_26) == 26
    _uav(doc, 2)["id"] = id_26
    issues = validate(doc)
    assert any(i.path == "/entities/2/id" for i in issues), issues
    with pytest.raises(ScenarioError):
        check(doc)


# TC-SCN-018: 엔티티당 재머(type=='jammer') 1개 제한 (DEC-049)
def test_jammer_max_one_per_entity(doc):
    _uav(doc, 1)["payloads"].append({"id": "jam0", "type": "jammer", "profile": "jammer_default"})
    _uav(doc, 2)["payloads"].append({"id": "jam0", "type": "jammer", "profile": "jammer_default"})
    assert validate(doc) == []

    # 같은 엔티티에 재머 2개 추가 시 거부한다
    _uav(doc, 1)["payloads"].append({"id": "jam1", "type": "jammer", "profile": "jammer_default"})
    issues = validate(doc)
    assert any(i.path == "/entities/1/payloads" for i in issues), issues
    with pytest.raises(ScenarioError):
        check(doc)


# TC-SCN-019: entity.link_profile 참조 무결성 및 link_profiles[].name 중복 검사 (DEC-029)
@pytest.mark.parametrize("profile", sorted(BUILTIN_LINK_PROFILES))
def test_builtin_link_profiles_accepted(doc, profile):
    _uav(doc)["link_profile"] = profile
    assert validate(doc) == []


def test_custom_link_profile_and_duplicates(doc):
    # 시나리오 정의 프로파일 및 내장 이름 1회 재정의 허용, 생략 허용
    doc["link_profiles"] = [
        {"name": "uav_long", "base": "uav_default", "tx_power_dbm": 37.0},
        {"name": "uav_default", "latency_ms": 15.0},
    ]
    _uav(doc, 1)["link_profile"] = "uav_long"
    _uav(doc, 2).pop("link_profile", None)
    assert validate(doc) == []

    # 존재하지 않는 link_profile 참조는 거부한다
    _uav(doc, 3)["link_profile"] = "no_such_profile"
    issues = validate(doc)
    assert any(i.path == "/entities/3/link_profile" for i in issues), issues
    with pytest.raises(ScenarioError):
        check(doc)

    # link_profiles[].name 중복은 거부한다
    _uav(doc, 3)["link_profile"] = "uav_long"
    doc["link_profiles"].append({"name": "uav_long", "latency_ms": 50.0})
    issues = validate(doc)
    assert any(i.path == "/link_profiles/2/name" for i in issues), issues
    with pytest.raises(ScenarioError):
        check(doc)


# TC-SCN-020: run.rate <= 1000.0 상한 검사 (DEC-038, core::kMaxRate 일치)
@pytest.mark.parametrize("mode,rate", [("lockstep", 100.0), ("lockstep", MAX_RATE), ("freerun", MAX_RATE)])
def test_run_rate_within_limit(doc, mode, rate):
    doc["run"]["mode"] = mode
    doc["run"]["rate"] = rate
    assert validate(doc) == []


@pytest.mark.parametrize("mode,rate", [("lockstep", 1000.1), ("freerun", 2000.0), ("lockstep", float("inf"))])
def test_run_rate_exceeds_limit_rejected(doc, mode, rate):
    doc["run"]["mode"] = mode
    doc["run"]["rate"] = rate
    issues = validate(doc)
    assert any(i.path == "/run/rate" for i in issues), issues
    with pytest.raises(ScenarioError):
        check(doc)


# TC-SCN-022: weapon_engage_demo.json 스키마·프로파일·의미 검증 통과 (IMP-SCN-015)
def test_tc_scn_022_weapon_engage_demo():
    from pathlib import Path
    import json

    repo = Path(__file__).resolve().parents[2]
    demo_path = repo / "scenario" / "examples" / "weapon_engage_demo.json"
    assert demo_path.is_file(), f"missing {demo_path}"
    demo = json.loads(demo_path.read_text(encoding="utf-8"))
    assert validate(demo) == []
    check(demo)

    by_id = {e["id"]: e for e in demo["entities"]}
    assert {"gcs-01", "uav-aam", "uav-agm", "uav-fpv", "air-001", "tgt-001", "tgt-002"} <= set(by_id)
    assert by_id["air-001"]["kind"] == "air_target" and by_id["air-001"]["dynamics"] == "scripted"
    assert by_id["air-001"]["initial"]["position"]["alt_m"] > by_id["uav-aam"]["initial"]["position"]["alt_m"]
    assert by_id["tgt-001"]["kind"] == "ground_target" and by_id["tgt-001"]["dynamics"] == "scripted"
    assert by_id["tgt-002"]["kind"] == "ground_target" and by_id["tgt-002"]["dynamics"] == "scripted"

    # 모든 페이로드 프로파일이 payload/profiles/*.json에 존재해야 한다
    prof_dir = repo / "payload" / "profiles"
    known: dict[str, set[str]] = {}
    for p in prof_dir.glob("*.json"):
        data = json.loads(p.read_text(encoding="utf-8"))
        known[data["type"]] = set(data["profiles"].keys())
    weapon_types = set()
    for uid in ("uav-aam", "uav-agm", "uav-fpv"):
        pays = by_id[uid]["payloads"]
        assert any(pl["type"] == "camera" for pl in pays)
        for pl in pays:
            assert pl["type"] in known and pl["profile"] in known[pl["type"]], pl
            if pl["type"] in ("aam_short", "agm_short", "fpv"):
                weapon_types.add(pl["type"])
    assert weapon_types == {"aam_short", "agm_short", "fpv"}


# TC-SCN-023: 모기 발사 독립 FPV deployed_* 의미 검증 및 위반 거부 (IMP-SCN-016, DEC-138)
def test_deployed_fpv_validation_errors(doc):
    def base_doc():
        d = json.loads(json.dumps(doc))
        d["mission_plan"] = {"plan_id": "p", "tasks": []}
        uav = next(e for e in d["entities"] if e["kind"] == "uav")
        gcs = next(e for e in d["entities"] if e["kind"] == "gcs")
        uav["id"] = "uav-001"
        uav["controlling_gcs"] = gcs["id"]
        d["entities"] = [uav, gcs]
        return d

    # 1) non-FPV에 deployed_* 지정 거부
    d = base_doc()
    d["entities"][0]["payloads"] = [{
        "id": "aam0", "type": "aam_short", "profile": "generic", "count": 1,
        "deployed_autonomy": {"ma_plugin": "waypoint"},
    }]
    assert any(i.path == "/entities/0/payloads/0" for i in validate(d))

    # 2) 없는 deployed_link_profile 거부
    d = base_doc()
    d["entities"][0]["payloads"] = [{
        "id": "bay1", "type": "fpv", "profile": "generic", "count": 1,
        "deployed_autonomy": {"ma_plugin": "waypoint"},
        "deployed_link_profile": "no_such_link",
    }]
    assert any(i.path == "/entities/0/payloads/0/deployed_link_profile" for i in validate(d))

    # 3) 미지원 deployed_dynamics 거부 (dof5는 IMP-SCN-018에서 구현 완료)
    d = base_doc()
    d["entities"][0]["payloads"] = [{
        "id": "bay1", "type": "fpv", "profile": "generic", "count": 1,
        "deployed_autonomy": {"ma_plugin": "waypoint"},
        "deployed_dynamics": "dof9",
    }]
    assert any(i.path == "/entities/0/payloads/0/deployed_dynamics" for i in validate(d))

    # 4) deployed_payloads 안 중첩 deployed_* / 중복 id / 재머 2개 거부
    d = base_doc()
    d["entities"][0]["payloads"] = [{
        "id": "bay1", "type": "fpv", "profile": "generic", "count": 1,
        "deployed_autonomy": {"ma_plugin": "waypoint"},
        "deployed_payloads": [
            {"id": "sub1", "type": "fpv", "profile": "generic", "count": 1,
             "deployed_autonomy": {"ma_plugin": "hold"}},
            {"id": "j1", "type": "jammer", "profile": "pod_generic"},
            {"id": "j1", "type": "jammer", "profile": "pod_generic"},
        ],
    }]
    paths = {i.path for i in validate(d)}
    assert "/entities/0/payloads/0/deployed_payloads/0" in paths
    assert "/entities/0/payloads/0/deployed_payloads/2/id" in paths
    assert "/entities/0/payloads/0/deployed_payloads" in paths

    # 5) 예약 ID가 기존 엔티티 ID와 충돌 거부
    d = base_doc()
    d["entities"][0]["payloads"] = [{
        "id": "bay1", "type": "fpv", "profile": "generic", "count": 1,
        "deployed_autonomy": {"ma_plugin": "waypoint"},
    }]
    colliding = json.loads(json.dumps(d["entities"][0]))
    colliding["id"] = "wpn-uav-001-01"
    colliding["payloads"] = []
    d["entities"].append(colliding)
    assert any(i.path == "/entities/0/payloads/0" and "충돌" in i.message for i in validate(d))

    # 6) 예약 ID 32자 초과 거부 (25자 모기 ID + 100발 → wpn-<25>-100 = 33자)
    d = base_doc()
    d["entities"][0]["id"] = "uav-" + "x" * 21
    d["entities"][0]["payloads"] = [{
        "id": "bay1", "type": "fpv", "profile": "generic", "count": 100,
        "deployed_autonomy": {"ma_plugin": "waypoint"},
    }]
    assert any(i.path == "/entities/0/payloads/0" and "32자" in i.message for i in validate(d))


# TC-SCN-024: dof6_swarm_strike_demo.json 스키마·프로파일·6-DoF FA/동역학 정합 검증 (IMP-SCN-017, DEC-126)
def test_tc_scn_024_dof6_swarm_strike_demo():
    repo = Path(__file__).resolve().parents[2]
    demo_path = repo / "scenario" / "examples" / "dof6_swarm_strike_demo.json"
    assert demo_path.is_file(), f"missing {demo_path}"
    demo = json.loads(demo_path.read_text(encoding="utf-8"))
    assert validate(demo) == []
    check(demo)
    assert main(["validate", str(demo_path)]) == 0

    by_id = {e["id"]: e for e in demo["entities"]}
    uavs = [e for e in demo["entities"] if e["kind"] == "uav"]
    assert len(uavs) == 4
    assert {"gcs-01", "air-001", "tgt-001"} <= set(by_id)
    assert by_id["air-001"]["kind"] == "air_target" and by_id["air-001"]["dynamics"] == "scripted"
    assert by_id["tgt-001"]["kind"] == "ground_target" and by_id["tgt-001"]["dynamics"] == "scripted"

    # 모든 UAV는 Aerosonde dof6 + dof6_pid(2기) / dof6_3loop(2기) 혼합
    fa_counts: dict[str, int] = {}
    weapon_types: set[str] = set()
    prof_dir = repo / "payload" / "profiles"
    known: dict[str, set[str]] = {}
    for p in prof_dir.glob("*.json"):
        data = json.loads(p.read_text(encoding="utf-8"))
        known[data["type"]] = set(data["profiles"].keys())

    for u in uavs:
        assert u["dynamics"] == "dof6"
        assert u["airframe"] == "aerosonde"
        fa = u["autonomy"]["fa_plugin"]
        fa_counts[fa] = fa_counts.get(fa, 0) + 1
        assert any(pl["type"] == "camera" for pl in u["payloads"])
        for pl in u["payloads"]:
            assert pl["type"] in known and pl["profile"] in known[pl["type"]], pl
            if pl["type"] in ("aam_short", "agm_short"):
                weapon_types.add(pl["type"])

    assert fa_counts == {"dof6_pid": 2, "dof6_3loop": 2}
    assert weapon_types == {"aam_short", "agm_short"}


# TC-SCN-026: 5-DoF 다기종(f16/fa18/f15/red_degraded) airframe 프리셋 허용 및 미지원 기체 거부 (IMP-SCN-019, IMP-DYN-015)
@pytest.mark.parametrize("airframe", ["f16", "fa18", "f15", "red_degraded", "generic"])
def test_tc_scn_026_dof5_multi_airframe_accepted(doc, airframe):
    ent = _uav(doc)
    ent["dynamics"] = "dof5"
    ent["airframe"] = airframe
    ent["autonomy"] = {"ma_plugin": "bfm_rule", "fa_plugin": "dof5_f16"}
    ent["payloads"] = [{"id": "gun0", "type": "gun_20mm", "profile": "m61a1", "count": 511}]
    assert validate(doc) == []
    check(doc)


def test_tc_scn_026_dof5_unknown_airframe_rejected(doc):
    ent = _uav(doc)
    ent["dynamics"] = "dof5"
    ent["airframe"] = "unknown_fighter"
    issues = validate(doc)
    assert any(i.path == "/entities/1/airframe" and "dof5" in i.message for i in issues), issues
    with pytest.raises(ScenarioError):
        check(doc)


# TC-SCN-027: P8 외부 물리(dynamics="external", fa_plugin="px4_sitl"|"ardupilot_sitl") 검증 및 proto 변환 (IMP-SCN-020, DEC-145)
@pytest.mark.parametrize("fa_plugin", ["px4_sitl", "ardupilot_sitl"])
def test_tc_scn_027_external_sitl_dynamics_and_convert(doc, fa_plugin):
    from swarm.v1 import entity_pb2
    from swarm_scenario import from_dict, to_proto

    ent = _uav(doc)
    ent["dynamics"] = "external"
    ent["airframe"] = "generic"
    ent["autonomy"] = {"ma_plugin": "waypoint", "fa_plugin": fa_plugin}
    assert validate(doc) == []
    check(doc)
    pb = to_proto(from_dict(doc))
    ext_ent = next(e for e in pb.entities if e.id == ent["id"])
    assert ext_ent.dynamics == entity_pb2.DYNAMICS_KIND_EXTERNAL
    assert ext_ent.autonomy.fa_plugin == fa_plugin
