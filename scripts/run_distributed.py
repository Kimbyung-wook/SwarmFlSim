"""4노드 분산 배치 런처 (IMP-QA-245, docs/65_p4_distributed_design.md §2.3~2.5).

서브커맨드:
  plan    매니페스트를 검증하고 노드별 프로세스·실행 명령·방화벽 포트를 출력한다(기동하지 않음).
  doctor  사전 점검: 실행 파일, 포트 충돌, 라우터 TCP 도달, (선택) NTP 오프셋 안내. 기동하지 않는다.
  up      --node 로 지정한 노드의 프로세스만 이 호스트에서 기동한다.

매니페스트는 JSON 또는 YAML(PyYAML이 있을 때)이다. 예시는 scenario/cluster_4node.example.json.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIN = os.name == "nt"
EXE = ".exe" if WIN else ""

ROUTER_PORT = 7447  # 설계서 §2.3 (Zenoh)
BRIDGE_PORT = 8765
UI_PORTS = (5173, 5174)
GATEWAY_PORT = 8770
DDS_PORT_RANGE = (7400, 7550)
AGENT_MAX_PER_PROC = 50  # 설계서 §2.1 (GIL 회피, 프로세스당 50기)

REQUIRED_KEYS = ("scenario", "run_mode", "l1_bus", "dds_domain", "router_endpoint", "nodes")
NODE_KEYS = ("ip", "processes", "entity_range")
KNOWN_PROCS = {"core", "logger", "router", "datalink", "bridge", "ui", "monitor", "agent", "gateway", "lacal"}
EXPECTED_NODE_NAMES = ("node1", "node2", "node3", "node4")
ID_RANGE = re.compile(r"^([a-z]+)-(\d{3})\.\.(?:\1-)?(\d{3})$")  # uav-001..uav-150 또는 uav-001..150


class ManifestError(ValueError):
    pass


def load_manifest(path: str | Path) -> dict:
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() in (".yaml", ".yml"):
        try:
            import yaml  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise ManifestError("YAML 매니페스트는 PyYAML이 필요하다. JSON을 쓰거나 PyYAML을 설치한다") from e
        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    if not isinstance(data, dict):
        raise ManifestError("매니페스트 최상위는 객체여야 한다")
    return data


def parse_range(spec: str) -> list[str]:
    """'uav-001..uav-150' → ['uav-001', ..., 'uav-150']"""
    m = ID_RANGE.match(spec.strip())
    if not m:
        raise ManifestError(f"entity_range 형식 오류: {spec!r} (예: uav-001..uav-150)")
    prefix, a, b = m.group(1), int(m.group(2)), int(m.group(3))
    if b < a:
        raise ManifestError(f"entity_range 역순: {spec!r}")
    return [f"{prefix}-{i:03d}" for i in range(a, b + 1)]


def validate(m: dict) -> list[str]:
    """오류 문자열 목록(비면 유효)."""
    errs: list[str] = []
    for k in REQUIRED_KEYS:
        if k not in m:
            errs.append(f"필수 항목 없음: {k}")
    if errs:
        return errs
    if m["run_mode"] not in ("lockstep", "realtime"):
        errs.append(f"run_mode는 lockstep|realtime: {m['run_mode']!r}")
    if m["l1_bus"] not in ("zenoh", "dds"):
        errs.append(f"l1_bus는 zenoh|dds: {m['l1_bus']!r}")
    if not isinstance(m["dds_domain"], int) or not 0 <= m["dds_domain"] <= 232:
        errs.append(f"dds_domain은 0..232 정수: {m['dds_domain']!r}")
    if not re.match(r"^tcp/[^:/]+:\d+$", str(m["router_endpoint"])):
        errs.append(f"router_endpoint 형식 오류(tcp/<host>:<port>): {m['router_endpoint']!r}")
    nodes = m["nodes"]
    if not isinstance(nodes, dict) or not nodes:
        return errs + ["nodes는 비어 있지 않은 객체여야 한다"]
    seen_entities: dict[str, str] = {}
    routers = 0
    for name, n in nodes.items():
        for k in NODE_KEYS:
            if k not in n:
                errs.append(f"{name}: 필수 항목 없음: {k}")
        if any(k not in n for k in NODE_KEYS):
            continue
        procs = n["processes"]
        if not isinstance(procs, list) or not procs:
            errs.append(f"{name}: processes는 비어 있지 않은 목록")
            continue
        for p in procs:
            base = p["name"] if isinstance(p, dict) else p
            if base not in KNOWN_PROCS:
                errs.append(f"{name}: 알 수 없는 프로세스 {base!r}")
        names = [(p["name"] if isinstance(p, dict) else p) for p in procs]
        routers += names.count("router")
        n_agent = names.count("agent")
        rng = n["entity_range"]
        if n_agent:
            try:
                ids = parse_range(rng) if rng else []
            except ManifestError as e:
                errs.append(f"{name}: {e}")
                continue
            if not ids:
                errs.append(f"{name}: agent가 있으면 entity_range가 필요하다")
                continue
            if len(ids) > n_agent * AGENT_MAX_PER_PROC:
                errs.append(f"{name}: agent {n_agent}개는 최대 {n_agent * AGENT_MAX_PER_PROC}기, 배정 {len(ids)}기")
            for e in ids:
                if e in seen_entities:
                    errs.append(f"엔티티 중복 배정: {e} ({seen_entities[e]}, {name})")
                seen_entities[e] = name
    if routers != 1:
        errs.append(f"router는 정확히 1개 노드에 있어야 한다(현재 {routers})")
    if m["l1_bus"] == "dds" and len(seen_entities) > 0:
        # 설계서 §2.1: 참여자 수 < 64 (MaxAutoParticipantIndex)
        parts = sum(1 for n in nodes.values() for p in n["processes"]
                    if (p["name"] if isinstance(p, dict) else p) in ("agent", "datalink", "logger", "gateway"))
        if parts >= 64:
            errs.append(f"DDS Participant {parts} >= 64 (MaxAutoParticipantIndex)")
    return errs


def split_entities(ids: list[str], n: int) -> list[list[str]]:
    """프로세스 n개에 연속 구간으로 균등 분할(앞 프로세스가 나머지를 하나씩 더 가진다)."""
    q, r = divmod(len(ids), n)
    out, i = [], 0
    for k in range(n):
        size = q + (1 if k < r else 0)
        out.append(ids[i:i + size])
        i += size
    return out


def _range_arg(ids: list[str]) -> str:
    return ",".join(ids)


def build_plan(m: dict) -> dict:
    """노드별 프로세스 계획. 기동하지 않는다. 결정적이다."""
    errs = validate(m)
    if errs:
        raise ManifestError("; ".join(errs))
    router = str(m["router_endpoint"])
    l1 = [] if m["l1_bus"] == "zenoh" else ["--l1-bus", "dds"]
    scen = str(m["scenario"])
    plan: dict = {"router_endpoint": router, "run_mode": m["run_mode"], "l1_bus": m["l1_bus"],
                  "dds_domain": m["dds_domain"], "nodes": {}, "ports": firewall_ports(m)}
    for name, n in m["nodes"].items():
        entries = []
        agents = [(p["name"] if isinstance(p, dict) else p) for p in n["processes"]].count("agent")
        shards = split_entities(parse_range(n["entity_range"]), agents) if agents else []
        a_i = 0
        is_router_node = False
        for p in n["processes"]:
            base = p["name"] if isinstance(p, dict) else p
            extra = list(p.get("args", [])) if isinstance(p, dict) else []
            conn = [] if base == "router" else ["--connect", router]
            if base == "router":
                is_router_node = True
                cmd = ["zenohd", "--listen", f"tcp/0.0.0.0:{ROUTER_PORT}", "--no-multicast-scouting"]
            elif base == "core":
                cmd = ["swarm_core", "--scenario", scen, "--autostart", "--mode", m["run_mode"], "--no-multicast", *conn]
            elif base == "logger":
                cmd = ["swarm_logger", "record", "--out", f"out/{name}.mcap", "--no-multicast", *l1, *conn]
            elif base == "datalink":
                cmd = ["swarm_datalink", "--participant", "datalink-0", "--outcome-mode", "auto",
                       "--no-multicast", *l1, *conn]
            elif base == "bridge":
                cmd = ["python", "-m", "swarm_bridge.cli", "--host", "0.0.0.0", "--port", str(BRIDGE_PORT),
                       "--no-multicast", *conn]
            elif base == "agent":
                ids = shards[a_i]
                cmd = ["python", "-m", "swarm_agent.cli", "--participant", f"agent-{name}-{a_i}",
                       "--entities", _range_arg(ids), "--no-multicast", *l1, *conn]
                a_i += 1
            elif base == "gateway":
                cmd = ["python", "-m", "swarm_gateway", "--gcs", "gcs-01", "--no-multicast", *l1, *conn]
            elif base == "lacal":
                cmd = ["python", "-m", "swarm_gateway.lacal_server", "--host", "0.0.0.0", "--port", str(GATEWAY_PORT)]
            elif base == "ui":
                cmd = ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", str(UI_PORTS[0])]
            else:  # monitor
                cmd = ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", str(UI_PORTS[1])]
            entries.append({"name": base if base != "agent" else f"agent-{a_i - 1}", "cmd": cmd + extra})
        plan["nodes"][name] = {"ip": n["ip"], "router": is_router_node, "processes": entries,
                               "entities": sum(len(s) for s in shards)}
    return plan


def firewall_ports(m: dict) -> list[dict]:
    """설계서 §2.3 포트 표."""
    ports = [
        {"proto": "tcp", "port": ROUTER_PORT, "dir": "node2,3,4 -> router", "use": "Zenoh 내부 버스"},
        {"proto": "tcp", "port": BRIDGE_PORT, "dir": "browser -> bridge node", "use": "swarm-bridge WebSocket /bus"},
        {"proto": "tcp", "port": UI_PORTS[0], "dir": "browser -> ui node", "use": "GCS UI"},
        {"proto": "tcp", "port": UI_PORTS[1], "dir": "browser -> ui node", "use": "Traffic Monitor"},
    ]
    names = {(p["name"] if isinstance(p, dict) else p) for n in m["nodes"].values() for p in n["processes"]}
    if "lacal" in names:
        ports.append({"proto": "tcp", "port": GATEWAY_PORT, "dir": "gateway -> lacal", "use": "OWP WebSocket (선택)"})
    if m["l1_bus"] == "dds":
        d = int(m["dds_domain"])
        base = 7400 + 250 * d
        ports.append({"proto": "udp", "port": f"{base}-{base + 150}", "dir": "all nodes both",
                      "use": f"Cyclone DDS RTPS 유니캐스트 (Domain {d})"})
    return ports


def format_plan(plan: dict) -> str:
    lines = [f"router={plan['router_endpoint']} run_mode={plan['run_mode']} l1_bus={plan['l1_bus']}"]
    for name, n in plan["nodes"].items():
        lines.append(f"[{name}] ip={n['ip']} entities={n['entities']}" + (" (router)" if n["router"] else ""))
        for p in n["processes"]:
            lines.append(f"  {p['name']}: {' '.join(p['cmd'])}")
    lines.append("ports:")
    for p in plan["ports"]:
        lines.append(f"  {p['proto']}/{p['port']}  {p['dir']}  {p['use']}")
    return "\n".join(lines)


def _endpoint(router: str) -> tuple[str, int]:
    host, port = router[len("tcp/"):].rsplit(":", 1)
    return host, int(port)


def doctor(m: dict, build_dir: Path, check_net: bool = True) -> list[tuple[str, str, str]]:
    """(상태, 항목, 설명) 목록. 상태: ok|warn|fail. 프로세스를 기동하지 않는다."""
    res: list[tuple[str, str, str]] = []
    errs = validate(m)
    res.append(("fail" if errs else "ok", "manifest", "; ".join(errs) if errs else "유효"))
    if errs:
        return res
    scen = ROOT / str(m["scenario"])
    res.append(("ok" if scen.exists() else "warn", "scenario", str(scen)))
    for sub, name in (("core", "swarm_core"), ("datalink", "swarm_datalink"), ("logger", "swarm_logger")):
        p = build_dir / sub / f"{name}{EXE}"
        res.append(("ok" if p.exists() else "warn", name, str(p) + ("" if p.exists() else " 없음(이 호스트에서 해당 역할을 안 하면 무시)")))
    if check_net:
        host, port = _endpoint(str(m["router_endpoint"]))
        try:
            with socket.create_connection((host, port), timeout=2.0):
                res.append(("ok", "router", f"{host}:{port} 도달"))
        except OSError as e:
            res.append(("warn", "router", f"{host}:{port} 도달 불가({e}); router 노드가 먼저 떠 있어야 한다"))
        for k in (BRIDGE_PORT, *UI_PORTS):
            with socket.socket() as s:
                s.settimeout(0.3)
                busy = s.connect_ex(("127.0.0.1", k)) == 0
            res.append(("warn" if busy else "ok", f"port {k}", "이 호스트에서 이미 사용 중" if busy else "비어 있음"))
    res.append(("warn", "ntp", "노드 간 시계 오차 <= 5 ms는 이 스크립트가 측정하지 않는다. chronyc tracking / w32tm /query /status로 확인"))
    return res


def cmd_up(m: dict, node: str, build_dir: Path) -> int:
    plan = build_plan(m)
    if node not in plan["nodes"]:
        print(f"노드 없음: {node} (후보 {', '.join(plan['nodes'])})", file=sys.stderr)
        return 2
    procs = []
    for p in plan["nodes"][node]["processes"]:
        cmd = list(p["cmd"])
        if cmd[0].startswith("swarm_"):
            sub = {"swarm_core": "core", "swarm_datalink": "datalink", "swarm_logger": "logger"}[cmd[0]]
            cmd[0] = str(build_dir / sub / f"{cmd[0]}{EXE}")
        elif cmd[0] == "python":
            cmd[0] = sys.executable
        print(f"[dist] start {p['name']}: {' '.join(cmd)}")
        procs.append(subprocess.Popen(cmd, cwd=ROOT))
        time.sleep(0.5)
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    for p in procs:
        if p.poll() is None:
            p.terminate()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="run_distributed", description="4노드 분산 배치 런처 (설계서 §2.4)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "doctor", "up"):
        p = sub.add_parser(name)
        p.add_argument("--manifest", required=True)
        p.add_argument("--build-dir", default=str(ROOT / "build" / "msvc-debug"))
        if name == "plan":
            p.add_argument("--json", action="store_true")
        if name == "doctor":
            p.add_argument("--no-net", action="store_true", help="네트워크 점검 생략")
        if name == "up":
            p.add_argument("--node", required=True)
    a = ap.parse_args(argv)
    try:
        m = load_manifest(a.manifest)
        if a.cmd == "plan":
            plan = build_plan(m)
            print(json.dumps(plan, ensure_ascii=False, indent=2) if a.json else format_plan(plan))
            return 0
        if a.cmd == "doctor":
            rows = doctor(m, Path(a.build_dir), check_net=not a.no_net)
            for st, item, msg in rows:
                print(f"[{st:4}] {item}: {msg}")
            return 1 if any(r[0] == "fail" for r in rows) else 0
        return cmd_up(m, a.node, Path(a.build_dir))
    except ManifestError as e:
        print(f"매니페스트 오류: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
