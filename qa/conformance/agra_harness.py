"""A-GRA 시험 하네스 단계 (DEC-114, docs/48). 선택 실행이며 C1~C7 판정을 대신하지 않는다.

로컬 설치 찾기 (docs/48 §1: 하네스 코드·XSD·이미지·실행 로그 원본은 저장소에 넣지 않는다):
- `AGRA_HARNESS_DIR`   릴리스 zip을 푼 폴더. `compliance_test_harness/`, `common_utils/`, `configs/test-config.yaml`,
                       `release-notes.md`가 있어야 한다. 없으면 "건너뜀".
- `AGRA_HARNESS_IMAGE` 하네스 이미지 (기본 `compliance-test-harness:1.2.2.a`, 이미지 ID도 된다)
- `AGRA_BROKER_IMAGE`  ActiveMQ 이미지 (기본 `apache/activemq-classic:6.1.2`)
- `AGRA_HARNESS_WORK`  원본 로그·시드별 설정 사본을 두는 저장소 밖 폴더 (기본 <시스템 임시 폴더>/swarm_agra_harness)
- 컨테이너 엔진은 PATH의 `docker`(`docker info`가 성공해야 한다). 없으면 "건너뜀".

구성: 네트워크 1개 + ActiveMQ(STOMP를 127.0.0.1:<port>로 공개) → Gateway(`--transport stomp --schema-version 005.0a.ASK
--envelope on --bus memory`)를 먼저 띄워 구독 → 시드마다 하네스 컨테이너 1회(pytest json-report). 끝나면 컨테이너·네트워크를
ID로 지우고 Gateway는 PID로 끝낸다. 저장소 쪽 `<out>/agra_summary.json`에는 건수·분류·시험 이름만 남긴다.

uv run python qa/conformance/agra_harness.py --out qa/out/agra/<날짜> [--seeds 42,1] [--bundle MA-C2]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from confcommon import GW_PY, QA, ROOT, git, write_json  # noqa: E402

SKIP = "건너뜀"
DEFAULT_IMAGE = "compliance-test-harness:1.2.2.a"
DEFAULT_BROKER = "apache/activemq-classic:6.1.2"
SCHEMA = "005.0a.ASK"
# 하네스 기본 설정(test-config.yaml)의 이름 기반 UUID: 플랫폼(SUT) "1", C2 "C2-1" (WP9 11차 실측과 같다)
PLATFORM_UUID = "c5a0850c-282d-3211-b852-b92eb618a4ad"
C2_UUID = "a2f74db0-b0bb-33b4-b01b-744919f547bd"
BUNDLES = {"MA-C2": "MA/C2", "MA-MA": "MA/MA", "MA-MS": "MA/MS", "MA-VI": "MA/VI"}
# 61620~61819 등 Windows 예약 범위를 피한다(WP9 11차)
DEFAULT_PORT = 47613
WAIT_RE = re.compile(r"#\s*Step\s*\d+\s*:\s*Wait for", re.I)
SEED_RE = re.compile(r"^(\s*xml_generation_seed\s*:\s*)\S+", re.M)
TIMEOUT_RE = re.compile(r"(?i)timeout|timed out|not received|no message|within \d")
XSD_RE = re.compile(r"(?i)xsd|validat|schema")
MISSING_RE = re.compile(r"No (\w+) message received")
TEST_RE = re.compile(r"^compliance_test_harness/\S+\.py::(test_\w+)", re.M)
RECV_RE = re.compile(r"compliance_test_harness\.MA\.[\w.]+:test_\w+\.py:\d+ Received (\w+)")
# SUT가 내는 메시지 (하네스가 같은 토픽에서 자기 메시지를 받는 경우를 빼려고). Gateway는 Tx 봉투로만 받으므로 전부 SUT 출력
AGENT_OUT = frozenset({"MA_FlightCommand", "PO_Command", "EA_Command", "StrikeCommand"})


# ---------- 찾기 ----------

def discover(env: dict | None = None, which=shutil.which, run=subprocess.run) -> dict:
    """로컬 설치·컨테이너 엔진 확인. 실패하면 {"status": "건너뜀", "reason": ...}"""
    env = os.environ if env is None else env
    d = {"status": "준비", "reason": "", "dir_env": "AGRA_HARNESS_DIR",
         "image": env.get("AGRA_HARNESS_IMAGE") or DEFAULT_IMAGE,
         "broker_image": env.get("AGRA_BROKER_IMAGE") or DEFAULT_BROKER}
    root = env.get("AGRA_HARNESS_DIR", "")
    if not root:
        return d | {"status": SKIP, "reason": "AGRA_HARNESS_DIR가 없다(로컬 설치 없음)"}
    p = Path(root)
    need = ["compliance_test_harness", "common_utils", "configs/test-config.yaml", "release-notes.md"]
    miss = [n for n in need if not (p / n).exists()]
    if miss:
        return d | {"status": SKIP, "reason": f"AGRA_HARNESS_DIR에 {', '.join(miss)} 없음"}
    d["dir"] = str(p)
    d["release"] = release_of((p / "release-notes.md").read_text(encoding="utf-8", errors="replace"))
    if not which("docker"):
        return d | {"status": SKIP, "reason": "docker 명령 없음(컨테이너 엔진 없음)"}
    r = run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True)
    if r.returncode != 0:
        return d | {"status": SKIP, "reason": "docker 엔진에 연결할 수 없음(Docker Desktop 꺼짐 등)"}
    d["engine"] = f"Docker {r.stdout.strip()}"
    for k in ("image", "broker_image"):
        r = run(["docker", "image", "inspect", d[k], "--format", "{{.Id}}"], capture_output=True, text=True)
        if r.returncode != 0:
            return d | {"status": SKIP, "reason": f"이미지 {d[k]} 없음(docker load 필요)"}
        d[k + "_id"] = r.stdout.strip().removeprefix("sha256:")[:12]
    return d


def release_of(notes: str) -> str:
    m = re.search(r"^##\s*([0-9][\w.]*)", notes, re.M)
    return m.group(1) if m else "미확인"


def needs_response(test_file: Path) -> bool:
    """시험 파일에 SUT 응답을 기다리는 단계(`# Step N: Wait for`)가 있는가 (정적 분류, OPN-088 분석과 같은 기준)"""
    return bool(WAIT_RE.search(test_file.read_text(encoding="utf-8", errors="replace")))


def classify_bundle(bundle_dir: Path) -> dict[str, bool]:
    return {f.stem: needs_response(f) for f in sorted(bundle_dir.glob("test_*.py"))}


def seeded_config(text: str, seed: int) -> str:
    out, n = SEED_RE.subn(lambda m: f"{m.group(1)}{seed}", text)
    return out if n else text.rstrip("\n") + f"\nxml_generation_seed: {seed}\n"


# ---------- 결과 해석 ----------

def received_by_test(log_text: str) -> dict[str, list[str]]:
    """하네스 실행 로그 → 시험별로 시험 코드가 받았다고 적은 메시지 이름 (원본 로그는 저장소 밖에 둔다)"""
    out: dict[str, list[str]] = {}
    cur = None
    for ln in log_text.splitlines():
        m = TEST_RE.match(ln)
        if m:
            cur = m.group(1)
            out.setdefault(cur, [])
            continue
        m = RECV_RE.search(ln)
        if m and cur:
            out[cur].append(m.group(1))
    return out

def fail_kind(msg: str) -> str:
    if MISSING_RE.search(msg) or TIMEOUT_RE.search(msg):     # 메시지 이름(…ValidationCommand)에 걸리지 않게 먼저 본다
        return "시간초과(미수신)"
    if XSD_RE.search(msg):
        return "XSD·형식"
    return "기타"


def parse_report(rep: dict, need: dict[str, bool], received: dict[str, list[str]] | None = None,
                 sut_out: frozenset | None = None) -> dict:
    """pytest-json-report → 건수.
    received가 있으면(실행 로그) 통과를 "SUT 출력으로 통과"(시험이 SUT 메시지를 받음)와 "응답 불요"(받은 SUT 메시지 없이
    통과)로 나눈다. 없으면 정적 분류(`# Step: Wait for` 유무)로 나눈다. 응답 불요 통과는 점수로 세지 않는다(docs/48 §4)"""
    c, kinds, missing, per = Counter(), Counter(), Counter(), {}
    via = {}
    for t in rep.get("tests", []):
        name = t["nodeid"].rsplit("::", 1)[-1]
        stem = Path(t["nodeid"].split("::", 1)[0]).stem
        oc = t.get("outcome", "?")
        nr = need.get(stem, True)
        if received is not None:
            got = [m for m in received.get(name, []) if sut_out is None or m in sut_out]
            if got:
                via[name] = sorted(set(got))
            if oc == "passed":
                nr = bool(got)
        if oc == "passed":
            c["pass_response" if nr else "pass_no_response"] += 1
        elif oc in ("failed", "error"):
            c["fail" if (nr or received is not None) else "fail_no_response"] += 1
            st = t.get("call") or t.get("setup") or {}
            msg = (st.get("crash") or {}).get("message", "") or str(st.get("longrepr", ""))[:400]
            kinds[fail_kind(msg)] += 1
            m = MISSING_RE.search(msg)
            if m and nr:
                missing[m.group(1)] += 1
        else:
            c[oc] += 1
        per[name] = oc
    s = rep.get("summary", {})
    return {"collected": s.get("collected", len(per)), "total": len(per),
            "pass_response": c["pass_response"], "pass_no_response": c["pass_no_response"],
            "fail": c["fail"], "fail_no_response": c["fail_no_response"],
            "other": {k: v for k, v in c.items() if k not in ("pass_response", "pass_no_response", "fail",
                                                               "fail_no_response")},
            "n_response": (len(per) - c["pass_no_response"]) if received is not None
            else sum(1 for n in per if need.get(n, True)),
            "n_no_response": c["pass_no_response"] if received is not None
            else sum(1 for n in per if not need.get(n, True)),
            "fail_kinds": dict(kinds), "missing": dict(missing.most_common()), "duration_s": round(rep.get("duration", 0), 1),
            "basis": "실행 로그(SUT 메시지 수신)" if received is not None else "정적(Wait 단계)",
            "static_no_response": sum(1 for n in per if not need.get(n, True)),
            "passed_response_tests": sorted(n for n, o in per.items() if o == "passed" and n in via)
            if received is not None else sorted(n for n, o in per.items() if o == "passed" and need.get(n, True)),
            "via": {n: via[n] for n in sorted(via) if per.get(n) == "passed"}}


def last_counters(log_text: str) -> dict:
    found = re.findall(r"counters (\{.*\})", log_text)
    return json.loads(found[-1]) if found else {}


def bundles_of(s: dict) -> list[dict]:
    """요약의 묶음 목록. 40차 첫 MA-C2 요약(묶음 하나, 최상위에 runs)도 읽는다"""
    if "bundles" in s:
        return s["bundles"]
    return [s] if s.get("runs") else []


def sut_text(cfg: dict) -> str:
    if cfg.get("component") == "Agent":
        return (f"Agent `--harness-stomp --harness-schema-version {cfg['schema_version']}` 기체 {cfg['vehicles']}대 "
                f"({cfg['vehicle']}), 봉투 없음")
    return (f"Gateway `--transport {cfg['transport']} --schema-version {cfg['schema_version']}` 봉투 {cfg['envelope']}")


def line(s: dict) -> str:
    """보고서 한 줄 (C1~C7과 별개)"""
    if s.get("status") == SKIP:
        return f"A-GRA 하네스 단계: {SKIP} — {s.get('reason', '')}"
    out = []
    for b in bundles_of(s):
        parts = []
        for r in b.get("runs", []):
            x = r["counts"]
            if str(x.get("basis", "")).startswith("실행"):
                parts.append(f"시드 {r['seed']}: SUT 출력으로 통과 {x['pass_response']}, 응답 불요 통과 "
                             f"{x['pass_no_response']}(점수 아님), 실패 {x['fail']} (계 {x['total']})")
            else:
                parts.append(f"시드 {r['seed']}: SUT 출력으로 통과 {x['pass_response']}/{x.get('n_response', 0)}·실패 "
                             f"{x['fail']}, 응답 불요 {x.get('n_no_response', 0)}건 중 통과 {x['pass_no_response']}(점수 아님)")
        out.append(f"{b['bundle']} {b['bundle_n']}건 · SUT {sut_text(b['sut'])} · " + "; ".join(parts))
    return f"A-GRA 하네스 {s.get('release', '미확인')} · " + " / ".join(out)


# ---------- 실행 ----------

class Docker:
    """만든 컨테이너·네트워크 ID를 기록하고 ID로만 지운다"""

    def __init__(self) -> None:
        self.containers: list[str] = []
        self.networks: list[str] = []

    @staticmethod
    def run(args: list[str], **kw) -> subprocess.CompletedProcess:  # noqa: ANN003
        return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", **kw)

    def network(self, name: str) -> str:
        r = self.run(["network", "create", name])
        assert r.returncode == 0, f"network create 실패: {r.stderr.strip()}"
        self.networks.append(r.stdout.strip())
        return self.networks[-1]

    def start(self, args: list[str]) -> str:
        r = self.run(["run", "-d", *args])
        assert r.returncode == 0, f"docker run 실패: {r.stderr.strip()}"
        self.containers.append(r.stdout.strip())
        return self.containers[-1]

    def cleanup(self) -> dict:
        done = {"containers": [], "networks": []}
        for c in reversed(self.containers):
            if self.run(["rm", "-f", c]).returncode == 0:
                done["containers"].append(c[:12])
        for n in reversed(self.networks):
            if self.run(["network", "rm", n]).returncode == 0:
                done["networks"].append(n[:12])
        self.containers.clear()
        self.networks.clear()
        return done


def wait_stomp(port: int, timeout: float = 90) -> float:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
                s.sendall(b"CONNECT\naccept-version:1.2\nhost:/\n\n\x00")
                s.settimeout(3)
                if s.recv(64).startswith(b"CONNECTED"):
                    return time.monotonic() - t0
        except OSError:
            pass
        time.sleep(1)
    raise AssertionError("ActiveMQ STOMP 준비 실패")


def start_gateway(port: int, work: Path) -> tuple[subprocess.Popen, Path, list[str]]:
    args = ["--gcs", "gcs-01", "--transport", "stomp", "--stomp", f"127.0.0.1:{port}",
            "--system-uuid", PLATFORM_UUID, "--envelope-dest", C2_UUID, "--schema-version", SCHEMA,
            "--envelope", "on", "--bus", "memory", "--stats-s", "30"]
    log = work / "gateway.log"
    fh = open(log, "wb")  # noqa: SIM115
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    p = subprocess.Popen([str(GW_PY), "-m", "swarm_gateway", *args], cwd=ROOT / "interfaces" / "gateway", stdout=fh,
                         stderr=subprocess.STDOUT, creationflags=flags)
    end = time.monotonic() + 90
    while "gateway: ready at" not in log.read_text(encoding="utf-8", errors="replace"):
        assert p.poll() is None, "Gateway가 기동 중 끝났다"
        assert time.monotonic() < end, "Gateway 준비 실패"
        time.sleep(0.3)
    return p, log, args


def stop_pid(p: subprocess.Popen) -> None:
    if p.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        else:
            p.kill()
    p.wait(timeout=30)


class GatewaySut:
    """MA-C2·MA-MA: GCS 쪽 Gateway (DEC-110 STOMP, 봉투 켬)"""

    def __init__(self, port: int, work: Path) -> None:
        self.port, self.work, self.p = port, work, None
        self.cfg = {"component": "Gateway", "transport": "stomp", "schema_version": SCHEMA, "envelope": "on",
                    "bus": "memory", "system_uuid": PLATFORM_UUID, "envelope_dest": [C2_UUID],
                    "start_order": "SUT 먼저(구독 뒤 하네스)"}

    def start(self) -> None:
        self.p, self.log, args = start_gateway(self.port, self.work)
        self.cfg["args"] = " ".join(args)

    def alive(self) -> bool:
        return self.p is not None and self.p.poll() is None

    def stop(self) -> dict:
        if self.p is None:
            return {}
        stop_pid(self.p)
        return last_counters(self.log.read_text(encoding="utf-8", errors="replace"))


ONE_VEHICLE_SRC = ROOT / "simulator" / "scenario" / "examples" / "p5_payload_demo_5.json"
HVEHICLE = "uav-001"


def one_vehicle_scenario(src: dict, vehicle: str = HVEHICLE, duration_s: float = 3600.0) -> dict:
    """하네스 MA-VI·MA-MS용 기체 1대 시나리오: 다른 아군 기체·타격 작업·편대를 빼고 waypoint MA, 1배속 lockstep"""
    sc = json.loads(json.dumps(src))
    sc["name"] = f"qa-agra-{vehicle}"
    sc["entities"] = [e for e in sc["entities"] if e.get("kind") != "uav" or e["id"] == vehicle]
    sc["entities"] = [e for e in sc["entities"] if e.get("kind") not in ("missile",)]
    for e in sc["entities"]:
        if e["id"] == vehicle:      # DEC-113 어댑터 INJECT는 waypoint MA 기준이다(WP3 실행과 같음)
            e["autonomy"] = {"ma_plugin": "waypoint"}
    tasks = []
    for t in sc.get("mission_plan", {}).get("tasks", []):
        if "move_to" in t and vehicle in t.get("assignees", []):
            tasks.append(t | {"assignees": [vehicle]})
    sc["mission_plan"] = {"plan_id": sc.get("mission_plan", {}).get("plan_id", "plan-001"), "tasks": tasks}
    sc["run"] = sc["run"] | {"mode": "lockstep", "rate": 1.0, "duration_s": duration_s}
    return sc


class AgentSut:
    """MA-VI·MA-MS: 기체 안 Agent의 하네스 어댑터(DEC-113, IMP-AGT-061). Datalink·Agent·Core, 기체 1대"""

    def __init__(self, port: int, work: Path, base_port: int = 46100) -> None:
        self.port, self.work, self.base_port, self.st = port, work, base_port, None
        self.agent = ["uv", "run", "--project", "gateway", "--extra", "zenoh", "--with-editable", "./agent",
                      "--with-editable", "./algorithms", "python", "-m", "swarm_agent.cli",
                      "--harness-stomp", f"127.0.0.1:{port}", "--harness-vehicle", HVEHICLE]
        self.cfg = {"component": "Agent", "transport": "stomp(봉투 없음)", "schema_version": SCHEMA,
                    "envelope": "없음(플랫폼 인터페이스)", "vehicles": 1, "vehicle": HVEHICLE,
                    "stack": "Datalink·Agent·Core, lockstep 1배속, Logger 없음",
                    "scenario": f"{ONE_VEHICLE_SRC.relative_to(ROOT).as_posix()}에서 {HVEHICLE}만 남김(waypoint MA, 카메라·AGM 적재)",
                    "ma": "waypoint",
                    "args": " ".join(self.agent[13:]), "start_order": "SUT 먼저(어댑터 연결·Core 시작 뒤 하네스)"}

    def start(self) -> None:
        if str(QA) not in sys.path:
            sys.path.insert(0, str(QA))
        import harness as h  # noqa: PLC0415

        agent_cmd = self.agent

        class _Stack(h.Stack):
            def _cmd(self, name: str) -> list[str]:
                return list(agent_cmd) if name == "agent" else super()._cmd(name)

        scp = self.work / "scenario_1v.json"
        scp.write_text(json.dumps(one_vehicle_scenario(json.loads(ONE_VEHICLE_SRC.read_text(encoding="utf-8"))),
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        os.environ.setdefault("SWARM_AGRA_LACAL", str(ROOT / "third_party" / "agra_lacal"))
        self.st = _Stack(self.work / "stack", scp, base_port=self.base_port, lockstep=True, rate=1.0, record=False,
                         settle=3.0)
        self.st.up()
        alog = self.st.out / "agent.log"
        end = time.monotonic() + 240
        while f"harness: {HVEHICLE} VI/MS ports bridged" not in alog.read_text(encoding="utf-8", errors="replace"):
            assert self.alive(), f"SUT 프로세스가 끝났다: {self.st.dead()}"
            assert time.monotonic() < end, "Agent 하네스 어댑터 준비 실패"
            time.sleep(0.5)
        time.sleep(3.0)

    def alive(self) -> bool:
        return self.st is not None and not self.st.dead()

    def stop(self) -> dict:
        if self.st is None:
            return {}
        try:
            self.st.kill("agent", graceful=True)
        finally:
            self.st.down()
        found = re.findall(r"harness counters (\{.*\})", (self.st.out / "agent.log").read_text(
            encoding="utf-8", errors="replace"))
        if not found:
            return {}
        import ast  # noqa: PLC0415
        try:
            return ast.literal_eval(found[-1])
        except (ValueError, SyntaxError):
            return {}


SUT_OF = {"MA-C2": GatewaySut, "MA-MA": GatewaySut, "MA-VI": AgentSut, "MA-MS": AgentSut}


def harness_once(dk: Docker, d: dict, hdir: Path, tag: str, bundle: str, seed: int, sd: Path, need: dict,
                 keyword: str) -> dict:
    (sd / "configs").mkdir(parents=True, exist_ok=True)
    for f in (hdir / "configs").iterdir():
        if f.is_file():
            shutil.copy(f, sd / "configs" / f.name)
    cfg = sd / "configs" / "test-config.yaml"
    cfg.write_text(seeded_config(cfg.read_text(encoding="utf-8"), seed), encoding="utf-8", newline="\n")
    sel = f"/app/compliance_test_harness/{BUNDLES[bundle]}"
    kexpr = f" -k '{keyword}'" if keyword else ""
    cmd = ("BROKER_HOST=agra-amq STOMP_PORT=61613 exec /app/.venv/bin/pytest -c /app/pyproject.toml "
           "-p no:cacheprovider --log-cli-level=INFO --tb=line -vv "
           "--config=/app/test/configs/test-config.yaml "
           "--json-report --json-report-file=/out/report.json "
           f"--json-report-omit log streams collectors keywords{kexpr} -- {sel}")
    t0 = time.monotonic()
    cid = dk.start(["--name", f"{tag}-{bundle.lower()}-s{seed}", "--network", tag + "-net",
                    "-e", "TEST_TRIGGERS_ENABLED=True",
                    "-v", f"{hdir / 'compliance_test_harness'}:/app/compliance_test_harness:ro",
                    "-v", f"{hdir / 'common_utils'}:/app/common_utils:ro",
                    "-v", f"{sd / 'configs'}:/app/test/configs:ro",
                    "-v", f"{sd}:/out", "--entrypoint", "sh", d["image"], "-lc", cmd])
    r = Docker.run(["wait", cid], timeout=4 * 3600)
    with open(sd / "harness.log", "w", encoding="utf-8") as fh:
        subprocess.run(["docker", "logs", cid], stdout=fh, stderr=subprocess.STDOUT)
    rep_p = sd / "report.json"
    row = {"seed": seed, "exit": r.stdout.strip(), "wall_s": round(time.monotonic() - t0)}
    if rep_p.exists():
        row["counts"] = parse_report(json.loads(rep_p.read_text(encoding="utf-8")), need,
                                     received_by_test((sd / "harness.log").read_text(encoding="utf-8", errors="replace")),
                                     AGENT_OUT if SUT_OF[bundle] is AgentSut else None)
    else:
        row["counts"] = {"total": 0, "pass_response": 0, "pass_no_response": 0, "fail": 0, "fail_no_response": 0,
                         "n_response": 0, "n_no_response": 0, "other": {}, "fail_kinds": {}, "missing": {},
                         "passed_response_tests": []}
        row["error"] = "report.json 없음(하네스 실행 실패)"
    return row


def run_stage(out: Path, seeds: list[int], bundles: list[str] | str = ("MA-C2",), port: int = DEFAULT_PORT,
              env: dict | None = None, keyword: str = "", merge: dict | None = None) -> dict:
    """하네스 단계 1회. 묶음·시드마다 SUT를 새로 띄운다(SUT 먼저 → 하네스). 요약을 <out>/agra_summary.json에 쓴다.
    merge: 이전 요약의 묶음을 앞에 붙인다(다른 커밋이면 묶음별 commit에 남는다)"""
    bundles = [bundles] if isinstance(bundles, str) else list(bundles)
    out.mkdir(parents=True, exist_ok=True)
    env = os.environ if env is None else env
    d = discover(env)
    commit = git("rev-parse", "--short", "HEAD")
    base = {"date": dt.date.today().isoformat(), "commit": commit, "seeds": seeds, "keyword": keyword,
            "note": "C1~C7 판정을 대신하지 않는다(DEC-114). 원본 로그는 저장소 밖 작업 폴더에만 있다"}
    if d["status"] == SKIP:
        s = base | {"status": SKIP, "reason": d["reason"], "release": d.get("release", "미확인"), "bundles": [],
                    "requested": bundles, "sut": SUT_OF[bundles[0]](port, out).cfg}
        write_json(out / "agra_summary.json", s)
        print(f"[agra] {line(s)}", flush=True)
        return s
    hdir = Path(d["dir"])
    work = Path(env.get("AGRA_HARNESS_WORK") or Path(tempfile.gettempdir()) / "swarm_agra_harness")
    work = work / f"{dt.datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True, exist_ok=True)
    s = base | {"status": "실행", "release": d["release"], "engine": d["engine"],
                "images": {"harness": f"{d['image']} ({d['image_id']})",
                           "broker": f"{d['broker_image']} ({d['broker_image_id']})"},
                "install": "AGRA_HARNESS_DIR(로컬 압축 해제본)", "work": str(work), "bundles": []}
    if merge:
        for b in bundles_of(merge):
            s["bundles"].append(b | {"commit": b.get("commit") or merge.get("commit"),
                                     "work": b.get("work") or merge.get("work"),
                                     "sut": b.get("sut") or merge.get("sut")})
    dk = Docker()
    tag = f"swarm-agra-{os.getpid()}"
    try:
        dk.network(tag + "-net")
        dk.start(["--name", tag + "-amq", "--network", tag + "-net", "--network-alias", "agra-amq",
                  "-p", f"127.0.0.1:{port}:61613", d["broker_image"]])
        s["broker_ready_s"] = round(wait_stomp(port), 1)
        for bundle in bundles:
            need = classify_bundle(hdir / "compliance_test_harness" / BUNDLES[bundle])
            b = {"bundle": bundle, "commit": commit, "bundle_n": len(need), "work": str(work),
                 "no_response_n": sum(1 for v in need.values() if not v), "runs": []}
            s["bundles"].append(b)
            for seed in seeds:
                sd = work / f"{bundle.lower()}-seed{seed}"
                sd.mkdir(parents=True, exist_ok=True)
                sut = SUT_OF[bundle](port, sd)
                b["sut"] = sut.cfg
                try:
                    sut.start()
                    row = harness_once(dk, d, hdir, tag, bundle, seed, sd, need, keyword)
                    row["sut_alive"] = sut.alive()
                finally:
                    row_c = sut.stop()
                row["sut_counters"] = row_c
                b["runs"].append(row)
                x = row["counts"]
                print(f"[agra] {bundle} 시드 {seed}: SUT 출력으로 통과 {x['pass_response']}/{x.get('n_response', 0)}, "
                      f"실패 {x['fail']}, 응답 불요 통과 {x['pass_no_response']}/{x.get('n_no_response', 0)}, "
                      f"{row['wall_s']} s", flush=True)
    except Exception as e:  # noqa: BLE001
        s["status"] = "오류"
        s["reason"] = f"{type(e).__name__}: {e}"
    finally:
        s["cleanup"] = dk.cleanup()
    if s["status"] == "실행":
        s["status"] = "완료"
    write_json(out / "agra_summary.json", s)
    print(f"[agra] {line(s) if s['status'] == '완료' else s['status'] + ' ' + s.get('reason', '')}", flush=True)
    return s


def reparse(summary: dict, hdir: Path) -> dict:
    """저장소 밖 작업 폴더의 report.json·harness.log로 건수를 다시 센다(분류 기준을 바꿨을 때)"""
    s = json.loads(json.dumps(summary))
    groups = [(summary, s)] if "bundles" not in s else []
    for b_old, b in ([(x, y) for x, y in zip(summary.get("bundles", []), s.get("bundles", []))] + groups):
        bundle = b.get("bundle", "MA-C2")
        need = classify_bundle(hdir / "compliance_test_harness" / BUNDLES[bundle])
        work = Path(b_old.get("work") or summary["work"])
        for r in b["runs"]:
            sd = next((p for p in (work / f"{bundle.lower()}-seed{r['seed']}", work / f"seed{r['seed']}") if p.exists()),
                      None)
            if sd is None or not (sd / "report.json").exists():
                continue
            r["counts"] = parse_report(json.loads((sd / "report.json").read_text(encoding="utf-8")), need,
                                       received_by_test((sd / "harness.log").read_text(encoding="utf-8",
                                                                                        errors="replace")),
                                       AGENT_OUT if SUT_OF[bundle] is AgentSut else None)
    return s


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="요약을 쓸 폴더 (저장소 안이면 qa/out 아래)")
    ap.add_argument("--seeds", default="42,1", help="xml_generation_seed 목록 (기본 42,1)")
    ap.add_argument("--bundles", default="MA-C2", help=f"쉼표로 구분 ({', '.join(BUNDLES)})")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="ActiveMQ STOMP를 공개할 127.0.0.1 포트")
    ap.add_argument("-k", "--keyword", default="", help="pytest -k 선택식 (빠른 점검용, 비우면 묶음 전체)")
    ap.add_argument("--merge", default="", help="이전 agra_summary.json의 묶음을 함께 싣는다")
    ap.add_argument("--reparse", default="", help="실행 없이 이 agra_summary.json을 작업 폴더 원본으로 다시 센다(--out에 쓴다)")
    a = ap.parse_args()
    out = Path(a.out)
    out = out if out.is_absolute() else ROOT / out
    if a.reparse:
        d = discover()
        assert d.get("dir"), d.get("reason")
        s = reparse(json.loads(Path(a.reparse).read_text(encoding="utf-8")), Path(d["dir"]))
        out.mkdir(parents=True, exist_ok=True)
        write_json(out / "agra_summary.json", s)
        print(f"[agra] {line(s)}", flush=True)
        return 0
    bundles = [x.strip() for x in a.bundles.split(",") if x.strip()]
    bad = [x for x in bundles if x not in BUNDLES]
    if bad:
        ap.error(f"모르는 묶음 {bad}")
    merge = json.loads(Path(a.merge).read_text(encoding="utf-8")) if a.merge else None
    s = run_stage(out, [int(x) for x in a.seeds.split(",") if x.strip()], bundles, a.port, keyword=a.keyword,
                  merge=merge)
    return 0 if s["status"] in ("완료", SKIP) else 1


if __name__ == "__main__":
    sys.exit(main())
