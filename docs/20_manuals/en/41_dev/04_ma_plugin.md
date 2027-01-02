# 4. Writing an MA plugin

> Source: [docs/41_dev/04_ma_plugin.md](../../41_dev/04_ma_plugin.md) (contract 0.25.0).

An MA (Mission Autonomy) is a Python class that makes the mission decisions for one vehicle or a swarm. It takes tasks and turns them into flight commands and equipment commands.

Every example is runnable code. They are in [examples/plugins/](../../../../examples/plugins/) and are included in the root `uv run pytest`.

| Example registered name | File | What it shows |
|---|---|---|
| `example_turn` | [turn.py](../../../../examples/plugins/src/swarm_plugin_examples/turn.py) | The smallest MA, parameters |
| `example_patrol` | [patrol.py](../../../../examples/plugins/src/swarm_plugin_examples/patrol.py) | Reusing `TaskPilot`, task status reporting |
| `example_rendezvous` | [rendezvous.py](../../../../examples/plugins/src/swarm_plugin_examples/rendezvous.py) | Batch MA, P2P neighbor information |

## 4.1 Walkthrough

```mermaid
flowchart LR
    A["Write the class<br/>inherit MissionAutonomy"] --> B["pyproject.toml<br/>entry point swarm.ma"]
    B --> C["uv sync"]
    C --> D["swarm-agent --list-plugins<br/>check the name"]
    D --> E["Scenario<br/>autonomy.ma_plugin"]
    E --> F["Run"]
```

**1. Write the class.** Only `on_step` is required. The full file is [turn.py](../../../../examples/plugins/src/swarm_plugin_examples/turn.py).

```python
class TurnToHeading(MissionAutonomy):
    PARAMS = (
        ParamDef("heading_deg", 90.0, ParamLayer.BEHAVIOR, "deg", 0.0, 360.0, "목표 침로"),
    )

    def on_init(self, ctx: AgentContext) -> None:
        self.heading_deg = float(ctx.params.get("heading_deg", 90.0))
        self.sent = False

    def on_step(self, ctx: AgentContext) -> None:
        ctx.ports.c2.inbox()
        ctx.ports.vi.command_status()
        nav = ctx.ports.vi.nav()
        if self.sent or nav is None:
            return
        k = nav.kinematics
        cmd = vi_pb2.FlightCommand(command_id=f"{ctx.entity_id}-turn")
        cmd.hsa.heading_deg = self.heading_deg
        cmd.hsa.altitude_m = k.position.alt_m
        cmd.hsa.speed_mps = math.hypot(k.velocity_ned_mps.x, k.velocity_ned_mps.y)
        ctx.ports.vi.command(cmd)
        self.sent = True
```

**2. Register it.** Add an entry point to the package's [pyproject.toml](../../../../examples/plugins/pyproject.toml). The left side is the name used in scenarios.

```toml
[project.entry-points."swarm.ma"]
example_turn = "swarm_plugin_examples.turn:TurnToHeading"
```

When placing a new package in the repository, add it in four places in the root `pyproject.toml`: `tool.uv.workspace.members`, `tool.uv.sources`, `dependency-groups.dev`, `tool.pytest.ini_options.testpaths`.

**3. Install and check the name.**

```bash
uv sync
```

```bash
uv run swarm-agent --list-plugins
```

```text
swarm.ma: approval_demo, bt_mission, example_patrol, example_rendezvous, example_turn, flocking, flocking_basic, formation, hold, waypoint
swarm.fa: default, example_hsa
```

**4. Select it in a scenario.** The scenario format is in [chapter 3](../42_user/03_scenario.md) of the user manual. A scenario using all the examples is [examples_all.json](../../../../examples/plugins/scenarios/examples_all.json).

```json
"autonomy": { "ma_plugin": "example_turn", "ma_params": { "heading_deg": 120.0 } }
```

**5. Run it.** The C++ executables are needed ([2.2](02_build_test.md#22-c-core-dynamics-datalink-logger-payload-bus)). To check without a build, skip to [4.9](#49-unit-tests). Convert the scenario to `.pb`, then start one process per terminal. Core's `--rate 0` is maximum speed, and `--frames 3000` is 60 seconds of simulation time.

```bash
uv run swarm-scenario export examples/plugins/scenarios/examples_all.json --out out/examples.pb
```

```bash
build/msvc-debug/datalink/swarm_datalink --no-multicast --listen tcp/127.0.0.1:17601
```

```bash
uv run swarm-agent --frames 3000 --no-multicast --listen tcp/127.0.0.1:17602 --connect tcp/127.0.0.1:17601
```

```bash
build/msvc-debug/core/swarm_core --scenario out/examples.pb --autostart --rate 0 --frames 3000 --no-multicast --listen tcp/127.0.0.1:17603 --connect tcp/127.0.0.1:17601 --connect tcp/127.0.0.1:17602
```

It is working if the Agent log shows `hosting 4 vehicles` and, at the end, `ticks=3000`. Stop the Datalink with Ctrl+C.

## 4.2 Call order

```mermaid
sequenceDiagram
    participant R as Agent runtime
    participant M as MA
    participant F as FA
    R->>F: on_init(entity_id, params) (at scenario load)
    F-->>R: FlightCapability
    Note over R,M: First tick
    R->>M: on_init(ctx)
    loop Every tick
        opt If parameters changed
            R->>M: on_params(ctx, changed)
        end
        R->>M: on_step(ctx)
        M->>F: ctx.ports.vi.command(cmd) → on_command
        F-->>M: Status arrives via the next command_status()
        R->>F: step(nav, dt) (only vehicles in this NavigationBatch)
        F-->>R: ControlOutput
        Note over R: Collects its vehicles into one ControlBatch and publishes it
    end
    R->>M: on_shutdown(ctx)
```

- Within a frame, MAs are called in vehicle ID order, then batch MAs in plugin name order.
- `on_step` is called every tick. If no navigation report has arrived yet, `nav()` is `None`.
- An exception thrown by a plugin is logged and the process continues (DEC-038). The `Harness` in tests runs in `strict` mode and rethrows it.

## 4.3 AgentContext and ports

Plugins communicate with the outside only through `ctx.ports` (DEC-013). They do not access the bus or `truth/**` directly.

| `ctx` field | Meaning |
|---|---|
| `entity_id` | This vehicle's ID |
| `frame`, `sim_time_s`, `dt_s` | Frame number, simulation time, frame interval |
| `params` | Current parameters with defaults filled in. When `on_params` is called, these are already the new values |
| `rng` | Seeded `numpy.random.Generator`. Use only this for random numbers to keep lockstep determinism |
| `ports` | The 6 ports below |

| Port | Methods | Contents |
|---|---|---|
| `c2` | `inbox()`, `send(msg)` | Receives tasks, `ApprovalResponse`, and `GroupAssignment` from the controlling GCS; sends `TaskStatus`, `ApprovalRequest`, `GroupAssignmentStatus`, and `SystemNotification` |
| `vi` | `nav()`, `capability()`, `system_status()`, `command(cmd)`, `command_status()` | Navigation report, FA capability, vehicle status, flight commands and their status |
| `ms` | `loadout()`, `detections()`, `command(msg)`, `activities()`, `wez()` | Payload list, detection results, equipment commands (`SensorCommand`, `JammerCommand`, `StrikeCommand`), equipment status, dynamic engagement zone (`WeaponEngagementZone`, DEC-119) |
| `mp` | `mission_plan()`, `route_plans()`, `engagement_criteria()` | Plans from the scenario and plans received during a run |
| `p2p` | `send(msg, to=None)`, `inbox()` | Vehicle-to-vehicle communication. Broadcast if `to` is absent. Passes through the datalink, with loss and latency. The GCS on the same side also receives broadcasts, so `LeaderUpdate` and `TrackShare` also go out through the Gateway |
| `md` | `record(name, value)` | Records values for analysis. For now they stay in runtime memory and do not go to the bus or MCAP |

- Use only what arrived on `p2p` for the state of other vehicles. `nav()` is the vehicle's own navigation value, including noise.
- Inboxes are cleared every frame. Even if unused, calling them keeps messages from piling up into the next frame.
- Flight command modes are in [5.2](05_fa_plugin.md#52-vi-control-modes).

## 4.4 Parameters

Declare `ParamDef` entries in the class attribute `PARAMS`. The UI parameter panel is drawn from this declaration.

```python
ParamDef("idle_radius_m", 400.0, ParamLayer.BEHAVIOR, "m", 50.0, 100000.0, "작업이 없을 때 선회 반경")
```

| Argument | Meaning |
|---|---|
| `name`, `default`, `layer` | Name, default value (which also sets the type), layer |
| `unit`, `min`, `max`, `description` | Unit, range, description |
| `runtime` | If `False`, cannot be changed during a run. Default `True` |
| `choices` | Allowed values for a string parameter |

- Layers `ParamLayer`: `AIRFRAME`, `CONTROL`, `GUIDANCE`, `BEHAVIOR`, `DECISION`.
- When values change during a run, `on_params(ctx, changed)` is called at the start of the frame. `changed` holds only the changed items.
- Rejection reasons are `unknown`, `type`, `range`, `choice`, `not_runtime`. Value precedence is in [3.8](03_architecture.md#38-per-vehicle-parameters).

## 4.5 Batch MA

With many vehicles, handle them at once with `BatchMissionAutonomy`. Vehicles on the same host using the same plugin are grouped.

```python
class Rendezvous(BatchMissionAutonomy):
    def on_step_batch(self, ctxs: Sequence[AgentContext], nav: NavBatch) -> None:
        ...
```

- `NavBatch`: `ids`, `lat_lon_alt` (N×3), `velocity_ned` (N×3), `valid` (N). Row `i` is `ctxs[i]`.
- Send and receive per vehicle through `ctxs[i].ports`.
- Use **only your own row** of `NavBatch`. Using other rows as neighbor information bypasses the datalink emulation (DEC-008). [rendezvous.py](../../../../examples/plugins/src/swarm_plugin_examples/rendezvous.py) does this.
- A batch MA's `on_init` and `on_shutdown` take `ctxs`, and `on_params` takes one vehicle's `ctx`.

## 4.6 Tasks and TaskStatus

Answer each `TaskCommand` received from `c2.inbox()` with a `TaskStatus`.

```mermaid
stateDiagram-v2
    [*] --> ACCEPTED: Supported task
    [*] --> REJECTED: Unsupported or invalid task
    ACCEPTED --> EXECUTING
    EXECUTING --> COMPLETED
    EXECUTING --> FAILED
    ACCEPTED --> CANCELLED: Cancel or preempt
    EXECUTING --> CANCELLED: Cancel or preempt
    REJECTED --> [*]
    COMPLETED --> [*]
    FAILED --> [*]
    CANCELLED --> [*]
```

- Answer unsupported tasks with `REJECTED`. If you silently ignore them, the operator cannot tell why the vehicle does not move.
- Reject a task whose `assignees` is empty. Ignore a task that does not include you.
- If the same `task_id` arrives again, change the content. Do not report the previous task as cancelled (DEC-033).
- If `cancel` is true, end that task with `CANCELLED`.
- Unsupported or invalid tasks in the starting plan (`mp.mission_plan()`) are also reported once as `REJECTED` on the first tick (O-45).
- A task that needs approval sends no `TaskStatus` before the response. If approved it is `ACCEPTED`; if denied or timed out it is `REJECTED` ([4.7](#47-reusable-parts)).

## 4.7 Reusable parts

The rules above are implemented in [algorithms/src/swarm_algorithms/common.py](../../../../algorithms/src/swarm_algorithms/common.py).

Coordinate conversion and path-following tools are public in the plugin API (DEC-104, contract 0.22.0). Plugins do not import `swarm_agent` internal modules.

| Module | Contents |
|---|---|
| `swarm_api.geo` | Flat-earth coordinate conversion. `ned_offset` (north and east offset in m from a reference point), `offset_geo` (inverse), `wrap_pi`, `course_rad`. Accepts scalars and NumPy arrays |
| `swarm_api.racetrack` | Racetrack geometry and guidance. `locate`, `path_error`, `dubins_course`, `vector_field_course` |

`swarm_agent.geo` and `swarm_agent.racetrack` remain as compatibility aliases pointing to the same modules.

| Part | What it does |
|---|---|
| `TaskTracker(ctx, supported)` | Runs `MissionPlan` in sequence, preempts, cancels and rejects C2 tasks, sends `TaskStatus`. `handle(msg)`, `update(nav)`, `status(...)`, `finish(...)` |
| `TaskPilot(ctx, acceptance_m, hold_radius_m, speed_mps, supported)` | `TaskTracker` plus flight execution. One `step()` call handles MoveTo, Hold, RTB, SearchArea, Route |
| `every(ctx, hz)` | Periodic check with a different phase per vehicle |
| `PayloadTasker` | Carries out Track, Jam and Strike and points sensors (DEC-106), checks dynamic WEZ (`in_wez`, DEC-119), and auto-retargets via `CopFusion` (`auto_retarget`, DEC-117). Turned on with `TaskPilot(payload_tasks=True)`. MA variables `track_standoff_m`, `track_acquire_timeout_s`, `track_lost_s`, `strike_range_m`, `auto_retarget` |
| `lawnmower_waypoints` | Generates lawnmower back-and-forth search paths for circular/polygonal `SearchArea` with `search_swath_m` spacing (DEC-116) |
| `CopFusion` | Fuses own detections (`Detection`) with peer `TrackShare` into a latest COP and selects `auto_retarget` targets (DEC-117) |
| `apply_group_assignment` / `send_notification` | Applies C2 `GroupAssignment` and replies with `GroupAssignmentStatus` (DEC-118); helper to send `SystemNotification` (DEC-122) |
| `bt` / `planner` | Lightweight behavior trees (`Selector`, `Sequence`, `Condition`, `Action`, `Blackboard`) and hierarchical planner (`HierarchicalPlanner`, DEC-120) |
| `peer_status(nav, group_id, task_id)` | Builds a `PeerStatus` |
| `TrackSharer` | If `track_share_hz` > 0, gathers `ms.detections()` into the latest per target and broadcasts one `TrackShare` per target each period. At 0 it does not touch `detections()` |
| `CommandIds` | Issues flight command IDs. One flow for the same purpose keeps one ID; after the flow ends (`end()`) a new ID (`base`, `base-2`, `base-3` …) |

Approval rules in `TaskTracker` (IMP-AGT-046, DEC-088):

- A task listed in the MA variable `approval_tasks` (comma-separated task kinds), or an engagement task whose `EngagementCriteria.require_approval` is true, sends an `ApprovalRequest` (`request_id` = `<vehicle>-approval-<n>`) on `c2` before it starts. Baseline MAs add `APPROVAL_PARAMS` to `PARAMS`.
- If the `ApprovalResponse` with the same `request_id` approves, the task starts like a C2 command. A denial gives `REJECTED` (`approval denied`), exceeding `approval_timeout_s` gives `REJECTED` (`approval timeout`). Responses to unknown or finished requests are ignored.
- The current task is not displaced while waiting. A cancel during the wait gives `CANCELLED`; a new task, a new plan or a standalone route ends the waiting task with `CANCELLED` (`preempted`). Plan tasks also ask for approval when taken from the queue.
- MD records `approval_requested` and `approval`.

Flight command ID rule (IMP-AGT-051): do not reuse a `FlightCommand` ID that has reached an end state. Reusing it continues states after the end state, which breaks the external command state rule (DEC-097) and standards check C5. MAs that issue commands directly use `CommandIds`.

[patrol.py](../../../../examples/plugins/src/swarm_plugin_examples/patrol.py) only calls `self.pilot.step()` and decides for itself only what to do when there is no task.

`TaskTracker` and `formation` check every tick for a `MissionPlan` received during the run (DEC-076). The authority is IMP-AGT-034 and IMP-AGT-035 in [algorithms/TRACE.md](../../../../algorithms/TRACE.md).

| Received | Behavior |
|---|---|
| `MissionPlan` with a `plan_id` already seen | Ignored even if the content differs |
| `MissionPlan` with a new `plan_id` | Replaces. The current task becomes `CANCELLED` (`preempted`), waiting tasks also become `CANCELLED`, and the new plan is executed. With the same `task_id`, the content changes with no cancel report |
| `MissionPlan` with no valid task for this vehicle | Does not displace the current task. Unsupported or invalid tasks are `REJECTED` |
| `RoutePlan` with a plan task of the same ID (`waypoint`) | Not flown separately. That task executes it and ends `COMPLETED` regardless of arrival order |
| Standalone `RoutePlan` not in a plan (`waypoint`) | Flown at once. The executing task becomes `CANCELLED` (`preempted`), and waiting tasks resume after the route. The `RoutePlan` itself has no `TaskStatus`. The flight command ID is `<id>-task-<n>` |
| Invalid `RoutePlan` (`waypoint`) | Leaves the current task alone and only records MD `route_plan_invalid` |

- The port holds only the latest plan, so if two plans arrive in one tick only the last is executed.
- `formation` changes the formation only when the plan has a formation for this vehicle.

## 4.8 Baseline MAs

| Name | File | Behavior | Parameters |
|---|---|---|---|
| `hold` | [hold.py](../../../../algorithms/src/swarm_algorithms/hold.py) | Holds the heading, speed and altitude of the first navigation state. Does not handle tasks | `orbit_radius_m` (0 means straight) |
| `waypoint` | [waypoint.py](../../../../algorithms/src/swarm_algorithms/waypoint.py) | Executes tasks with `TaskPilot`. Also carries out Track, Jam and Strike with `PayloadTasker` | `acceptance_m`, `hold_radius_m`, `speed_mps`, `track_*`, `strike_range_m` |
| `formation` | [formation.py](../../../../algorithms/src/swarm_algorithms/formation.py) | Leader-follower formation. The leader acts like `waypoint`, followers track their slots with HSA. On leader loss, runs lightweight Raft voting (`RaftVoteRequest`/`Response`/`AppendEntries`, DEC-115) for automatic leader re-election and broadcasts `LeaderUpdate`. Updates group/members on `GroupAssignment` (DEC-118) | `group`, `peer_hz`, `leader_speed_mps`, `leader_timeout_s`, `corr_max_mps`, `election_timeout_s` and others |
| `bt_mission` | [bt_mission.py](../../../../algorithms/src/swarm_algorithms/bt_mission.py) | Lightweight BT and hierarchical-planner baseline mission MA (DEC-120). Composes the same task set as `waypoint` as BT nodes with link-loss, approval, COP and payload handling | `waypoint` parameters + `SEARCH_AND_COP_PARAMS` |
| `approval_demo` | [approval_demo.py](../../../../algorithms/src/swarm_algorithms/approval_demo.py) | For approval-flow tests and demos only, not a baseline MA (DEC-103). Carries out only `strike`; when approval is needed it sends the guided object only after an approving `ApprovalResponse`. On denial or timeout it sends nothing and reports `REJECTED` | `approval_tasks`, `approval_timeout_s` |
| `flocking` | [flocking.py](../../../../algorithms/src/swarm_algorithms/flocking.py) | Reynolds separation, alignment and cohesion batch MA. NumPy vectorization/array caching and `peer_broadcast_hz` (DEC-121), `GroupAssignment` support (DEC-118). Rejects Route and payload tasks. `EXECUTING` on the tick after acceptance (IMP-AGT-057) | `cruise_mps`, `neighbor_radius_m`, `separation_m`, `w_sep`, `w_align`, `w_coh`, `peer_hz`, `peer_broadcast_hz`, `stale_s`, `goal_radius_m`, `hold_radius_m`, `wander_deg`, `group` |

`flocking_basic` is a variant for example scenarios. The full list is in [algorithms/TRACE.md](../../../../algorithms/TRACE.md).

All baseline MAs act on link loss (DEC-078). The shared parts are `LinkMonitor` (Heartbeat watch) and `LostLinkGuard` (policy decision) in [common.py](../../../../algorithms/src/swarm_algorithms/common.py). An MA that uses `TaskPilot` needs nothing more. To do something other than orbit, override `TaskPilot.enter_lost_link_hold`.

| Item | Content |
|---|---|
| Parameters | `lost_link_timeout_s` (default 5 s), `lost_link_policy` (`hold_until_command` by default, `resume_on_recovery`, `continue`), `lost_link_recover_hold_s` (default 5 s), `lost_link_recover_gap_s` (default 2 s). Baseline MAs add `LOST_LINK_PARAMS` to `PARAMS` |
| Recovery confirmation | When `LinkMonitor` receives a Heartbeat again during link loss, it starts waiting for recovery. It reports "recovered" only if Heartbeats continue with gaps of at most `lost_link_recover_gap_s` for `lost_link_recover_hold_s`. If a gap is exceeded it drops the wait (MD `recover_aborted`) and stays in link loss. The link-loss behavior continues until confirmation (DEC-101(2), DEC-105) |
| Policy choice | `TaskCommand.lost_link_policy` of the current task at the moment of loss, otherwise the MA parameter |
| Orbit | Centered on the current position. The radius is the larger of `hold_radius_m` and 1.3 × the minimum turn radius |
| New task command while orbiting | Ends the orbit even before recovery and follows the command. Commands outside tasks, such as `FormationCommand`, are signaled with `release()` |
| Recovery (`resume_on_recovery`) | Resumes the interrupted task. With no task, sends the flight command from before the loss again (IMP-AGT-039) |
| Records | MD `link_state`, `lost_link_policy`, `lost_link_action` |

- Separately from the MA, the runtime resends the current `FlightCommandStatus` and the `TaskStatus` of tasks in progress to the GCS once, right after the Heartbeat returns (DEC-101(1)). This can go out before the MA confirms recovery. The MA does not need to do this re-report itself.
- The `hold` MA has no tasks, so it uses only the MA parameter. `formation` followers also use the MA parameter because `FormationCommand` has no policy field.

`formation` slots are offsets in the leader's FRD frame. `s` is `spacing_m`, `k` is the follower index (from 0).

![6 formation shapes](../../../img/manual/dev/formation_shapes.svg)

| Shape | Offset (forward, right) |
|---|---|
| `LINE` | (0, ±s·⌈(k+1)/2⌉), even k on the right |
| `COLUMN` | (−s(k+1), 0) |
| `WEDGE` | (−s·r, ±s·r), r = ⌊k/2⌋+1 |
| `ECHELON` | (−s(k+1), s(k+1)) |
| `CIRCLE` | Equally spaced around the leader at radius s |
| `CUSTOM` | `custom_offsets_m`, in `members` order |

## 4.9 Unit tests

`Harness` in `swarm_agent.testing` runs the runtime with a fake Core and Datalink. Neither processes nor Zenoh are needed. The full file is [test_plugin_examples.py](../../../../examples/plugins/tests/test_plugin_examples.py).

```python
from swarm_agent.testing import Harness, make_scenario, send_c2

def test_turn():
    h = Harness(make_scenario(1, "example_turn", {"heading_deg": 200.0}, course_deg=45.0))
    h.run_s(60.0)
    b = h.core.bodies["uav-001"]
    assert math.degrees(b.course) % 360.0 == pytest.approx(200.0, abs=1.0)
```

| Tool | Use |
|---|---|
| `make_scenario(n, ma_plugin, ma_params, ...)` | n vehicles `uav-001`.. and `gcs-01` |
| `Harness(sc)` | Performs scenario load. Advance with `run_s(seconds)` |
| `h.core.bodies[id]` | Current `lat`, `lon`, `alt`, `course`, `speed` |
| `send_c2(h.bus, "gcs-01", msg, [targets])` | Injects a message sent by the GCS. Targets is a list |
| `h.task_states(task_id)`, `h.gcs_rx` | Task states received by the GCS, all received messages |
| `Harness(sc, drop=...)` | Injects link loss with a `(src, dst, msg)` predicate |

```bash
uv run pytest examples/plugins/tests
```

> Not implemented: C++ MA plugins. Only the ABI header exists, with no loading path.

Next: [5. Writing an FA plugin](05_fa_plugin.md).
