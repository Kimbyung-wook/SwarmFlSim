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

from confcommon import GW_PY, ROOT, git, write_json  # noqa: E402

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

def fail_kind(msg: str) -> str:
    if XSD_RE.search(msg):
        return "XSD·형식"
    if TIMEOUT_RE.search(msg):
        return "시간초과(미수신)"
    return "기타"


def parse_report(rep: dict, need: dict[str, bool]) -> dict:
    """pytest-json-report → 건수. 응답 불요 시험의 통과는 따로 센다(점수로 세지 않는다, docs/48 §4)"""
    c, kinds, missing, per = Counter(), Counter(), Counter(), {}
    for t in rep.get("tests", []):
        name = t["nodeid"].rsplit("::", 1)[-1]
        stem = Path(t["nodeid"].split("::", 1)[0]).stem
        oc = t.get("outcome", "?")
        nr = need.get(stem, True)
        if oc == "passed":
            c["pass_response" if nr else "pass_no_response"] += 1
        elif oc in ("failed", "error"):
            c["fail" if nr else "fail_no_response"] += 1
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
            "n_response": sum(1 for n in per if need.get(n, True)), "n_no_response": sum(1 for n in per if not need.get(n, True)),
            "fail_kinds": dict(kinds), "missing": dict(missing.most_common()), "duration_s": round(rep.get("duration", 0), 1),
            "passed_response_tests": sorted(n for n, o in per.items() if o == "passed" and need.get(n, True))}


def last_counters(log_text: str) -> dict:
    found = re.findall(r"counters (\{.*\})", log_text)
    return json.loads(found[-1]) if found else {}


def line(s: dict) -> str:
    """보고서 한 줄 (C1~C7과 별개)"""
    if s.get("status") == SKIP:
        return f"A-GRA 하네스 단계: {SKIP} — {s.get('reason', '')}"
    parts = []
    for r in s.get("runs", []):
        x = r["counts"]
        parts.append(f"시드 {r['seed']}: SUT 출력으로 통과 {x['pass_response']}/{x.get('n_response', 0)}·실패 {x['fail']}, "
                     f"응답 불요 {x.get('n_no_response', 0)}건 중 통과 {x['pass_no_response']}(점수 아님)")
    cfg = s["sut"]
    return (f"A-GRA 하네스 {s['release']} · {s['bundle']} {s['bundle_n']}건 · SUT Gateway `--transport {cfg['transport']}"
            f" --schema-version {cfg['schema_version']}` 봉투 {cfg['envelope']} · " + "; ".join(parts))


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
    p = subprocess.Popen([str(GW_PY), "-m", "swarm_gateway", *args], cwd=ROOT / "gateway", stdout=fh,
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


def run_stage(out: Path, seeds: list[int], bundle: str = "MA-C2", port: int = DEFAULT_PORT,
              env: dict | None = None, keyword: str = "") -> dict:
    """하네스 단계 1회. 결과 요약을 <out>/agra_summary.json에 쓰고 돌려준다. 실패·건너뜀도 기록한다"""
    out.mkdir(parents=True, exist_ok=True)
    env = os.environ if env is None else env
    d = discover(env)
    base = {"date": dt.date.today().isoformat(), "commit": git("rev-parse", "--short", "HEAD"),
            "bundle": bundle, "seeds": seeds, "keyword": keyword,
            "sut": {"component": "Gateway", "transport": "stomp", "schema_version": SCHEMA, "envelope": "on",
                    "bus": "memory", "system_uuid": PLATFORM_UUID, "envelope_dest": [C2_UUID],
                    "start_order": "Gateway 먼저(구독 뒤 하네스)"},
            "note": "C1~C7 판정을 대신하지 않는다(DEC-114). 원본 로그는 저장소 밖 작업 폴더에만 있다"}
    if d["status"] == SKIP:
        s = base | {"status": SKIP, "reason": d["reason"], "release": d.get("release", "미확인")}
        write_json(out / "agra_summary.json", s)
        print(f"[agra] {line(s)}", flush=True)
        return s
    hdir = Path(d["dir"])
    need = classify_bundle(hdir / "compliance_test_harness" / BUNDLES[bundle])
    work = Path(env.get("AGRA_HARNESS_WORK") or Path(tempfile.gettempdir()) / "swarm_agra_harness")
    work = work / f"{dt.datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True, exist_ok=True)
    s = base | {"status": "실행", "release": d["release"], "engine": d["engine"],
                "images": {"harness": f"{d['image']} ({d['image_id']})",
                           "broker": f"{d['broker_image']} ({d['broker_image_id']})"},
                "install": "AGRA_HARNESS_DIR(로컬 압축 해제본)", "work": str(work),
                "bundle_n": len(need), "no_response_n": sum(1 for v in need.values() if not v), "runs": []}
    dk = Docker()
    gw = None
    tag = f"swarm-agra-{os.getpid()}"
    try:
        dk.network(tag + "-net")
        dk.start(["--name", tag + "-amq", "--network", tag + "-net", "--network-alias", "agra-amq",
                  "-p", f"127.0.0.1:{port}:61613", d["broker_image"]])
        s["broker_ready_s"] = round(wait_stomp(port), 1)
        gw, gw_log, gw_args = start_gateway(port, work)
        s["sut"]["args"] = " ".join(gw_args)
        time.sleep(2.0)
        for seed in seeds:
            sd = work / f"seed{seed}"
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
            cid = dk.start(["--name", f"{tag}-th{seed}", "--network", tag + "-net",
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
                row["counts"] = parse_report(json.loads(rep_p.read_text(encoding="utf-8")), need)
            else:
                row["counts"] = {"total": 0, "pass_response": 0, "pass_no_response": 0, "fail": 0,
                                 "fail_no_response": 0, "other": {}, "fail_kinds": {}, "passed_response_tests": []}
                row["error"] = "report.json 없음(하네스 실행 실패)"
            row["gateway_alive"] = gw.poll() is None
            s["runs"].append(row)
            print(f"[agra] 시드 {seed}: {row['counts']['pass_response']} 통과(응답 필요), {row['counts']['fail']} 실패, "
                  f"응답 불요 통과 {row['counts']['pass_no_response']}, {row['wall_s']} s", flush=True)
        s["gateway_counters"] = last_counters(gw_log.read_text(encoding="utf-8", errors="replace"))
    except Exception as e:  # noqa: BLE001
        s["status"] = "오류"
        s["reason"] = f"{type(e).__name__}: {e}"
    finally:
        if gw is not None:
            stop_pid(gw)
            s["gateway_counters"] = s.get("gateway_counters") or last_counters(
                (work / "gateway.log").read_text(encoding="utf-8", errors="replace"))
        s["cleanup"] = dk.cleanup()
    if s["status"] == "실행":
        s["status"] = "완료"
    write_json(out / "agra_summary.json", s)
    print(f"[agra] {line(s) if s['status'] == '완료' else s['status'] + ' ' + s.get('reason', '')}", flush=True)
    return s


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="요약을 쓸 폴더 (저장소 안이면 qa/out 아래)")
    ap.add_argument("--seeds", default="42,1", help="xml_generation_seed 목록 (기본 42,1)")
    ap.add_argument("--bundle", choices=sorted(BUNDLES), default="MA-C2")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="ActiveMQ STOMP를 공개할 127.0.0.1 포트")
    ap.add_argument("-k", "--keyword", default="", help="pytest -k 선택식 (빠른 점검용, 비우면 묶음 전체)")
    a = ap.parse_args()
    out = Path(a.out)
    out = out if out.is_absolute() else ROOT / out
    s = run_stage(out, [int(x) for x in a.seeds.split(",") if x.strip()], a.bundle, a.port, keyword=a.keyword)
    return 0 if s["status"] in ("완료", SKIP) else 1


if __name__ == "__main__":
    sys.exit(main())
