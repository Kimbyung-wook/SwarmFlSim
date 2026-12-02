"""IMP-SCN-002: 시나리오 검증기. JSON Schema 검증 후 의미 검증을 한다 (REQ-CFG-002, PRP-CFG-001)."""

import json
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import cache
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator

# DEC-016: 한반도 전역 (제주 남단 ~ 함경북도 북단, 서해 ~ 독도)
KOREA_BOUNDS = {"south_deg": 33.0, "north_deg": 43.1, "west_deg": 124.0, "east_deg": 131.9}

# IMP-SCN-013: Core 적재 검증(core/include/swarm/core/scenario.hpp, core/src/scenario.cpp)과 일치
MAX_ENTITY_ID_LEN = 25      # DEC-050: 무장 ID wpn-<id>-NN이 32자 안에 들게 한다
MAX_JAMMERS_PER_ENTITY = 1  # DEC-049: JamZoneEvent.owner는 엔티티 ID다
MAX_RATE = 1000.0           # DEC-038: core::kMaxRate
# datalink/src/profile.cpp 내장 링크 프로파일 목록 (DEC-029)
BUILTIN_LINK_PROFILES = frozenset({"default", "uav_default", "gcs_default", "fpv_default", "ideal"})


# IMP-SCN-011: Core가 받는 동역학 종류. 스키마·proto는 dof5·dof6를 담지만 구현은 로드맵 P3다.
# P3에서 5·6-DoF가 구현되면 여기에 더한다 (이 한 곳만 고친다)
IMPLEMENTED_DYNAMICS = frozenset({"dof2", "dof3", "scripted", "static"})


@dataclass(frozen=True)
class Issue:
    path: str  # JSON Pointer (예: /entities/3/id)
    message: str

    def __str__(self) -> str:
        return f"{self.path or '/'}: {self.message}"


class ScenarioError(ValueError):
    def __init__(self, issues: list[Issue]):
        self.issues = issues
        super().__init__("invalid scenario:\n" + "\n".join(f"  {i}" for i in issues))


@cache
def schema() -> dict[str, Any]:
    text = resources.files("swarm_scenario").joinpath("schema/scenario.schema.json").read_text(encoding="utf-8")
    return json.loads(text)


@cache
def _validator() -> Draft202012Validator:
    Draft202012Validator.check_schema(schema())
    return Draft202012Validator(schema())


def _pointer(parts) -> str:
    return "".join(f"/{p}" for p in parts)


def _inside(extent: dict[str, float], pos: dict[str, Any]) -> bool:
    return (extent["south_deg"] <= pos["lat_deg"] <= extent["north_deg"]
            and extent["west_deg"] <= pos["lon_deg"] <= extent["east_deg"])


_UNIX_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def parse_epoch_utc(text: str) -> int:
    """ISO 8601(시간대 필수) → Unix epoch µs (DEC-098). 형식이 틀리면 ValueError"""
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("시간대가 없다 (Z 또는 +hh:mm 필수)")
    d = dt - _UNIX_EPOCH
    return (d.days * 86400 + d.seconds) * 1_000_000 + d.microseconds


def format_epoch_utc(us: int) -> str:
    """Unix epoch µs → 'YYYY-MM-DDTHH:MM:SS[.ffffff]Z'"""
    dt = _UNIX_EPOCH + timedelta(microseconds=us)
    return dt.strftime("%Y-%m-%dT%H:%M:%S") + (f".{dt.microsecond:06d}" if dt.microsecond else "") + "Z"


def _semantic(doc: dict[str, Any]) -> list[Issue]:
    issues: list[Issue] = []
    extent = doc["map"]["extent"]

    if not (extent["south_deg"] < extent["north_deg"] and extent["west_deg"] < extent["east_deg"]):
        issues.append(Issue("/map/extent", "south < north, west < east 이어야 한다"))
    if not (KOREA_BOUNDS["south_deg"] <= extent["south_deg"] and extent["north_deg"] <= KOREA_BOUNDS["north_deg"]
            and KOREA_BOUNDS["west_deg"] <= extent["west_deg"] and extent["east_deg"] <= KOREA_BOUNDS["east_deg"]):
        issues.append(Issue("/map/extent", f"한반도 범위 {KOREA_BOUNDS} 밖이다 (DEC-016)"))
    if not _inside(extent, doc["map"]["origin"]):
        issues.append(Issue("/map/origin", "맵 범위 밖이다"))

    if "rate" in doc["run"]:
        rate = doc["run"]["rate"]
        if not math.isfinite(rate) or rate > MAX_RATE:
            issues.append(Issue("/run/rate", f"배속은 유한하고 {MAX_RATE:g} 이하여야 한다 (DEC-038)"))

    if "epoch_utc" in doc["run"]:
        try:
            if parse_epoch_utc(doc["run"]["epoch_utc"]) == 0:
                issues.append(Issue("/run/epoch_utc", "1970-01-01T00:00:00Z는 쓸 수 없다(0은 '비움'이다, DEC-098)"))
        except ValueError as e:
            issues.append(Issue("/run/epoch_utc", f"올바른 ISO 8601 시각이 아니다: {e}"))

    custom_profiles: set[str] = set()
    for i, lp in enumerate(doc.get("link_profiles", [])):
        name = lp["name"]
        if name in custom_profiles:
            issues.append(Issue(f"/link_profiles/{i}/name", f"중복 link_profile 이름 {name!r} (DEC-029)"))
        custom_profiles.add(name)
    valid_profiles = BUILTIN_LINK_PROFILES | custom_profiles

    kinds: dict[str, str] = {}
    for i, ent in enumerate(doc["entities"]):
        base = f"/entities/{i}"
        if len(ent["id"]) > MAX_ENTITY_ID_LEN:
            issues.append(Issue(f"{base}/id", f"엔티티 ID는 {MAX_ENTITY_ID_LEN}자 이하여야 한다 (DEC-050)"))
        if ent["id"] in kinds:
            issues.append(Issue(f"{base}/id", f"중복 ID {ent['id']!r}"))
        kinds.setdefault(ent["id"], ent["kind"])
        if ent["dynamics"] not in IMPLEMENTED_DYNAMICS:
            issues.append(Issue(f"{base}/dynamics", f"{ent['dynamics']!r}는 미구현(로드맵 P3)이다. "
                                                    f"사용 가능: {', '.join(sorted(IMPLEMENTED_DYNAMICS))}"))
        lp_name = ent.get("link_profile")
        if lp_name and lp_name not in valid_profiles:
            issues.append(Issue(f"{base}/link_profile", f"없는 링크 프로파일 {lp_name!r} (DEC-029)"))
        if not _inside(extent, ent["initial"]["position"]):
            issues.append(Issue(f"{base}/initial/position", "맵 범위 밖이다"))
        for j, p in enumerate(ent.get("script_path", [])):
            if not _inside(extent, p):
                issues.append(Issue(f"{base}/script_path/{j}", "맵 범위 밖이다"))
        seen: set[str] = set()
        jammers = 0
        for j, pl in enumerate(ent.get("payloads", [])):
            if pl["id"] in seen:
                issues.append(Issue(f"{base}/payloads/{j}/id", f"기체 안에서 중복 {pl['id']!r}"))
            seen.add(pl["id"])
            if pl["type"] == "jammer":
                jammers += 1
        if jammers > MAX_JAMMERS_PER_ENTITY:
            issues.append(Issue(f"{base}/payloads",
                                f"재머(type='jammer')는 엔티티당 {MAX_JAMMERS_PER_ENTITY}개까지다 (DEC-049)"))

    for i, ent in enumerate(doc["entities"]):
        gcs = ent.get("controlling_gcs")
        if gcs is not None and kinds.get(gcs) != "gcs":
            issues.append(Issue(f"/entities/{i}/controlling_gcs", f"GCS 엔티티 {gcs!r}가 없다"))

    def check_ref(path: str, eid: str) -> None:
        if eid not in kinds:
            issues.append(Issue(path, f"없는 엔티티 {eid!r}"))

    plan = doc.get("mission_plan", {})
    task_ids: set[str] = set()
    for i, task in enumerate(plan.get("tasks", [])):
        base = f"/mission_plan/tasks/{i}"
        if task["task_id"] in task_ids:
            issues.append(Issue(f"{base}/task_id", f"중복 task_id {task['task_id']!r}"))
        task_ids.add(task["task_id"])
        for j, a in enumerate(task["assignees"]):
            check_ref(f"{base}/assignees/{j}", a)
        for kind in ("track", "strike"):
            if kind in task:
                check_ref(f"{base}/{kind}/target_id", task[kind]["target_id"])

    for i, form in enumerate(plan.get("formations", [])):
        base = f"/mission_plan/formations/{i}"
        for j, m in enumerate(form["members"]):
            check_ref(f"{base}/members/{j}", m)
        if "leader" in form and form["leader"] not in form["members"]:
            issues.append(Issue(f"{base}/leader", "leader는 members에 있어야 한다"))
        if form["shape"] == "custom" and len(form["custom_offsets_m"]) != len(form["members"]):
            issues.append(Issue(f"{base}/custom_offsets_m", "members와 개수가 같아야 한다"))

    return issues


def validate(doc: Any) -> list[Issue]:
    """문제 목록을 돌려준다. 비어 있으면 유효하다."""
    errors = sorted(_validator().iter_errors(doc), key=lambda e: list(map(str, e.absolute_path)))
    issues = [Issue(_pointer(e.absolute_path), e.message) for e in errors]
    if issues:
        return issues  # 구조가 틀리면 의미 검증을 하지 않는다
    return _semantic(doc)


def check(doc: Any) -> None:
    issues = validate(doc)
    if issues:
        raise ScenarioError(issues)
