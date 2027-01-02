# 8. WP9 A-GRA Gateway (`gateway/`)

> Source: [docs/41_dev/08_wp/gateway.md](../../../41_dev/08_wp/gateway.md) (contract 0.27.0).

## Responsibilities

A ground participant on the GCS side that converts between internal messages and external UCI messages (DEC-068, DEC-069). As of contract 0.25.0 (DEC-125), it is integrated as a member of the root uv workspace. The operating procedure is in [chapter 9](../../42_user/09_gateway.md) of the user manual, the design in [gateway/README.md](../../../../../gateway/README.md).

## Structure

| Path | Contents |
|---|---|
| `src/swarm_gateway/__main__.py` | Entry point |
| `src/swarm_gateway/gateway.py` | Stage 1 and stage 2 processing, counters, rejection records |
| `src/swarm_gateway/mapping.py` | Mapping table built from proto options |
| `src/swarm_gateway/converters/` | Per-message converters |
| `src/swarm_gateway/lacal.py` | Submodule path, XSD validation, CAL Client |
| `src/swarm_gateway/runner.py` | LA-CAL connection, STOMP connection (DEC-110), queuing external messages before ready (O-13) |
| `src/swarm_gateway/envelope.py` | External exchange envelope `MA_TxDataPayloadCommand` and `MA_RxDataPayload` (DEC-111) |
| `src/swarm_gateway/query.py` | `QueryDataRequest` responses, latest-value store (DEC-112) |
| `src/swarm_gateway/stomp.py` | STOMP 1.2 client (DEC-110) |
| `config/lacal_server_raw.yaml` | CAL Server configuration for envelope off (`--envelope off`) |
| `src/swarm_gateway/ids.py` | String ID ⇄ UUID |
| `src/swarm_gateway/retain.py` | Keeps the last value per change-report key (`RetainedReports`) and re-PUBs it to late external subscribers (`LateJoinReplayer`, DEC-089) |
| `src/swarm_gateway/command_state.py` | Command-2 state machine for external command status (`MA_*CommandStatus`) and DataRequest-2/ActionRequest-2 terminal gate for `*RequestStatus` (DEC-097, DEC-130) |
| `src/swarm_gateway/entities.py` | Known vehicle and package list (scenario UAVs + vehicles this GCS received reports from + `GroupAssignment`, D-35, DEC-128) |
| `src/swarm_gateway/codes.py`, `config/codes.example.yaml` | Loads and validates operator MIL-STD-6016 code tables against XSD enums (`--codes`, IMP-GW-040). The example file contains no actual codes |
| `src/swarm_gateway/converters/base.py` | `SimClock`: UCI time = epoch + simulation time (DEC-098) |
| `src/swarm_gateway/lacal_server.py`, `config/lacal_server.yaml` | CAL Server startup |

`third_party/agra_lacal` is a submodule and is not modified.

## Running

| Option | Meaning |
|---|---|
| `--gcs <id>` | Required. GCS entity ID |
| `--lacal <url>` | Default `ws://127.0.0.1:8765` |
| `--participant <id>` | Publishing participant ID, carried in `LinkEnvelope.publisher`. Default `gateway-0`, entity ID format (DEC-077) |
| `--service`, `--topic-prefix`, `--inbound-topic` | LA-CAL service and topics. The MP receive topic is fixed at `<prefix>.mp` |
| `--stats-s <s>` | Counter log period, default 10 |
| `--lacal-admin <url>` | CAL Server admin address, default port 8766 on the `--lacal` host. Detects new external subscriptions from graph events (`/graph/events`). `none` turns it off |
| `--sim-epoch <UTC>` | Explicit override of the UCI epoch (ISO 8601, time zone required). Takes precedence over the scenario `run.epoch_utc_us` |
| `--transport lacal\|stomp` | External transport, default `lacal` (DEC-110). `stomp` is used with `--stomp`, `--system-uuid`, `--schema-version` and `--exclude` |
| `--codes <file>` | Operator MIL-STD-6016 code table YAML (`config/codes.example.yaml` format, empty by default, IMP-GW-040). Populates `StoreLoadoutConfiguration` `Hardpoint` and `MA_Entity` `Identity.Platform` only for listed kinds |
| `--envelope on\|off`, `--envelope-dest <UUID>` | External exchange envelope (on by default) and the destination of sent envelopes (DEC-111) |
| `--scenario-query-attempts`, `--scenario-query-interval`, `--scenario-query-timeout` | Number of `sim/ctrl/scenario` queries at start (default 5), interval (0.5 s) and wait per query (1.0 s). Stops once the subscription delivers first (DEC-109) |
| `--bus zenoh\|memory` | Default `zenoh`. Without Zenoh it reports how to install it and exits with code 1. `memory` is used only when given explicitly, and no simulator messages arrive |
| Common bus options | [3.2](../03_architecture.md#32-opening-the-bus) |

## Subscribed and published keys

| Direction | Keys |
|---|---|
| Subscribe | `swarm/<gcs>/rx/**`, `sim/ctrl/scenario` (read only; known vehicle list and UCI epoch, DEC-096 and 098) |
| Publish | `swarm/<gcs>/tx/c2/<msg>`, `swarm/<gcs>/tx/mp/<msg>` only |

`truth/**`, `onboard/**` and `link/**` are not used.

## Tests

```bash
uv run pytest gateway/tests
```

Runs with InMemoryBus and an in-process CAL Server. Included in the root `uv sync` and `uv run pytest` ([2.6](../02_build_test.md#26-gateway)).

## Contract change request status

| ID | Contents | Status |
|---|---|---|
| CR-GW-001 | External message mapping for position | Resolved (DEC-072) |
| CR-GW-002 | `ApprovalResponse` as STD | Resolved (DEC-075) |
| CR-GW-003 | Representing the position of external tasks | Resolved (DEC-076). Received through mission plan routes |
| CR-GW-004 | Join the root workspace | Resolved (DEC-125) |
| CR-GW-005 | Publisher identification on the same GCS key | Resolved (DEC-077) |
| CR-GW-006 | Update registry §5 | Resolved (aligned to contract 0.25.0) |
| CR-GW-007 | `TaskPlanID` content of `MA_MissionPlan`, position tasks that are not routes | Resolved (DEC-139, IMP-GW-047~049). `MA_Task`/`MA_TaskPlan` caching and `MA_TaskCommand(strike)` / `TaskPlanID` resolution |
| CR-GW-008 | Baseline MAs reflect a `MissionPlan` received during a run | Resolved (IMP-AGT-034) |
| CR-GW-009 | Rules to expand plan targets `PackageID` and `ALL` to entities | Resolved (DEC-128, IMP-GW-046) |

## Known limitations

- Starting with contract 0.27.0 (DEC-139, IMP-GW-047~049), external C2 task reception supports the standard UCI 3-step flow (`MA_Task` / `MA_TaskPlan` caching → `MA_TaskCommand` or `MA_MissionPlan.TaskPlanID` reference resolution). It converts `strike` (target ID, aim point, weapon type), `move_to`, `hold`, `return_to_base` and cancel into internal `TaskCommand`/`MissionPlan` messages, while remaining backward-compatible with the legacy `DescriptiveLabel` convention (DEC-076) and `MA_RoutePlan` path. The supported scope is in [gateway/README.md](../../../../../gateway/README.md#임무-계획-수신-dec-076).
- The external command subscription is made right after connecting. Messages received before ready are queued, up to 256, and processed afterwards (IMP-GW-034). Only the window where the Gateway process is absent or starting and connecting (about 1.1 s in the restart measurement) loses messages, and resending in that window is the external side's responsibility (O-13).
- A Gateway joining during a run recovers the scenario via `sim/ctrl/scenario` query (DEC-109). Pre-join task states and pending approvals are avoided operationally by starting the Gateway before Core (DEC-124, O-54).
- After a restart the kept last values and the memory of finished command IDs are empty, so the same end state can go out at most once more per ID (DEC-097).
- The declarations (`declared.pub` and `sub`) in `config/lacal_server.yaml` must match the Gateway's actual PUB and SUB. TC-GW-034 and TC-GW-038 tie them together (O-20 and D-39 resolved).
- No MIL-STD-6016 codes are stored in the repository (`--codes` is empty by default, IMP-GW-040). When `StrikeActivity.time_to_impact_s` is positive, `MunitionInFlight` is exported (DEC-129, IMP-GW-045).

Traceability: [gateway/TRACE.md](../../../../../gateway/TRACE.md).

Next: [9. Contribution rules](../09_contributing.md).
