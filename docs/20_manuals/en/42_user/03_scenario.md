# 3. Writing scenarios

> Source: [docs/42_user/03_scenario.md](../../42_user/03_scenario.md) (contract 0.27.0).

A scenario is one JSON file. The schema is `scenario/src/swarm_scenario/schema/scenario.schema.json`.

> Not implemented: scenario editing in the UI. Write the JSON directly and validate it with `swarm-scenario`.

## 3.1 Structure

```mermaid
flowchart LR
    S["Scenario"] --> V["schema_version · name<br/>description"]
    S --> M["map<br/>origin · extent"]
    S --> R["run<br/>mode · frame_hz · seed · epoch_utc<br/>rate · duration_s · participants"]
    S --> L["link_profiles (optional)"]
    S --> E["entities[]"]
    S --> P["mission_plan (optional)<br/>plan_id · tasks · formations"]
    S --> C["engagement_criteria (optional)"]
    E --> E1["id · kind · side · dynamics<br/>airframe · initial"]
    E --> E2["autonomy<br/>ma_plugin · ma_params<br/>fa_plugin · fa_params"]
    E --> E3["payloads[] · link_profile<br/>controlling_gcs · script_path<br/>dynamics_params"]
```

The required keys are `schema_version`, `name`, `map`, `run`, `entities`.

## 3.2 Example

A minimal runnable example with 2 vehicles, a GCS, a ground target and a jammer site. Save it as `my_first.json`.

```json
{
  "schema_version": "0.1",
  "name": "my-first",
  "description": "2 vehicles, GCS, ground target, jammer site",
  "map": {
    "origin": { "lat_deg": 37.4, "lon_deg": 127.4, "alt_m": 100.0 },
    "extent": { "south_deg": 37.2, "north_deg": 37.7, "west_deg": 127.1, "east_deg": 127.7 }
  },
  "run": {
    "mode": "lockstep",
    "frame_hz": 50,
    "seed": 42,
    "rate": 1.0,
    "participants": ["agent-0", "datalink-0"]
  },
  "link_profiles": [
    { "name": "uav_slow", "base": "uav_default", "latency_ms": 80.0, "jitter_ms": 20.0 }
  ],
  "entities": [
    {
      "id": "gcs-01", "kind": "gcs", "side": "blue", "dynamics": "static",
      "initial": { "position": { "lat_deg": 37.4, "lon_deg": 127.4, "alt_m": 100.0 } },
      "link_profile": "gcs_default"
    },
    {
      "id": "uav-001", "kind": "uav", "side": "blue", "dynamics": "dof3", "airframe": "skywalker_x8",
      "initial": {
        "position": { "lat_deg": 37.42, "lon_deg": 127.39, "alt_m": 1200.0 },
        "velocity_ned_mps": { "x": 20.0, "y": 0.0, "z": 0.0 }
      },
      "payloads": [
        { "id": "cam0", "type": "camera", "profile": "eo_wide", "overrides": { "max_range_m": 4000.0 } }
      ],
      "autonomy": { "ma_plugin": "waypoint", "ma_params": { "hold_radius_m": 200 } },
      "link_profile": "uav_slow",
      "controlling_gcs": "gcs-01"
    },
    {
      "id": "uav-002", "kind": "uav", "side": "blue", "dynamics": "dof3", "airframe": "skywalker_x8",
      "initial": {
        "position": { "lat_deg": 37.42, "lon_deg": 127.41, "alt_m": 1200.0 },
        "velocity_ned_mps": { "x": 20.0, "y": 0.0, "z": 0.0 }
      },
      "autonomy": { "ma_plugin": "waypoint" },
      "link_profile": "uav_default",
      "controlling_gcs": "gcs-01"
    },
    {
      "id": "tgt-001", "kind": "ground_target", "side": "red", "dynamics": "static",
      "initial": { "position": { "lat_deg": 37.47, "lon_deg": 127.40, "alt_m": 100.0 } }
    },
    {
      "id": "jam-site-01", "kind": "jammer_site", "side": "red", "dynamics": "static",
      "initial": { "position": { "lat_deg": 37.5, "lon_deg": 127.45, "alt_m": 100.0 } },
      "payloads": [
        { "id": "jam0", "type": "jammer", "profile": "site_generic", "overrides": { "radius_m": 2500.0 } }
      ]
    }
  ],
  "mission_plan": {
    "plan_id": "plan-001",
    "tasks": [
      {
        "task_id": "task-001",
        "assignees": ["uav-001", "uav-002"],
        "move_to": { "destination": { "lat_deg": 37.47, "lon_deg": 127.40, "alt_m": 1200.0 }, "speed_mps": 22.0 }
      }
    ]
  }
}
```

## 3.3 Validation and conversion

```bash
uv run swarm-scenario validate my_first.json
```

```bash
uv run swarm-scenario show my_first.json
```

```bash
uv run swarm-scenario export my_first.json --out my_first.pb
```

- `validate` checks the schema first and, if that passes, does semantic checks such as references and ranges. If there are schema errors, semantic errors are not shown, so fix them and run again.
- Errors come with their location. Example: `/entities/3/id: 'uav001' does not match ...`
- Give the `.pb` made by `export` to `swarm_core --scenario` ([chapter 4](04_run.md)).

Examples in the repository:

| File | Contents |
|---|---|
| `scenario/examples/p0_demo_20.json` | 20 2-DoF vehicles + GCS. realtime. `waypoint` MA. Demo default |
| `scenario/examples/korea_east_strike_20.json` | 20 2-DoF vehicles (2 formations) + GCS + 4 ground targets. lockstep. `flocking_basic` MA |
| `scenario/examples/p5_payload_demo_5.json` | 5 vehicles carrying cameras and simulation event equipment. Includes a jammer site and ground and air targets. lockstep |
| `scenario/examples/ms_tasks_demo_7.json` | 7 2-DoF vehicles + GCS + 4 ground targets. Example of baseline MA payload tasks (`track`, `jam`, `strike`, formation leader tracking, engagement-criteria rejection). lockstep (DEC-106) |

## 3.4 map, run

| Key | Contents | Constraint |
|---|---|---|
| `map.origin` | Map origin | Inside `extent` |
| `map.extent` | South, north, east and west bounds (deg) | Within the Korean Peninsula range (33–43.1°N, 124–131.9°E) |
| `run.mode` | `realtime`, `lockstep`, `freerun` | |
| `run.frame_hz` | Frame frequency | 50–100 |
| `run.seed` | Random seed | Integer |
| `run.rate` | Target rate. 1 if omitted | Fixed at 1 for realtime |
| `run.duration_s` | Run time. Unlimited if omitted | |
| `run.participants` | List of lockstep participant IDs | [4.4](04_run.md#44-lockstep) |
| `run.epoch_utc` | UTC of simulation time 0 (the epoch). If omitted, Core fills in the wall-clock UTC at load and Reset | ISO 8601 with a required time zone (for example `2026-01-01T00:00:00Z`, `+09:00`). A date alone or a missing time zone is rejected. `1970-01-01T00:00:00Z` is also rejected |

- Every participant uses UTC = epoch + simulation time (DEC-098, contract 0.20.0). The UCI times the Gateway sends out follow this value too ([chapter 9](09_gateway.md#uci-time)).
- If omitted, Core announces the value it filled in on `sim/ctrl/scenario`. The value differs between runs, but it is not used in simulation results such as truth, navigation and events. Write the value if external times must also match between runs.

## 3.5 Entities

| Key | Value |
|---|---|
| `id` | Lowercase letters, digits and hyphens, at least 2 parts separated by hyphens. Example: `uav-001`. At most 25 characters |
| `kind` | `uav`, `gcs`, `ground_target`, `air_target`, `fpv`, `jammer_site`, `missile` |
| `side` | `blue`, `red`, `neutral` |
| `dynamics` | `dof2`, `dof3`, `dof6`, `scripted`, `static` |
| `airframe` | `skywalker_x8`, `aerosonde`. Model default if omitted |
| `initial.position` | Latitude and longitude (deg), altitude MSL (m). Inside the map range |
| `initial.velocity_ned_mps` | Starting velocity. `x` north, `y` east, `z` down |
| `controlling_gcs` | The GCS entity in charge of this vehicle |
| `script_path` | `scripted` path. Followed at the magnitude of the initial velocity |
| `dynamics_params` | Dynamics parameter overrides |

> Not implemented: `dof5`. `swarm-scenario validate` refuses it as not implemented. `dof6` (Aerosonde 6-DoF, DEC-126) is supported with FA `default` (auto-delegates), `dof6_pid` (Cascade PID), or `dof6_3loop` (Three-Loop Topology).

- An air entity whose starting altitude is below the DEM terrain gets a warning at load and is destroyed in the first frame (with `--terrain-dem`, DEC-060).

## 3.6 Autonomy plugins (autonomy)

Write registered names in `ma_plugin` and `fa_plugin`. List the names with `uv run swarm-agent --list-plugins`.

| MA | What it does | Supported tasks |
|---|---|---|
| `hold` | Holds current heading, speed and altitude. If `orbit_radius_m` > 0, orbits in place | Does not execute mission tasks. Acts on link loss |
| `waypoint` | Executes mission plans and C2 commands | `move_to`, `hold`, `return_to_base`, `search_area`, `route`, `track`, `jam`, `strike` |
| `formation` | Leader-follower formation (lightweight Raft automatic leader re-election DEC-115, `GroupAssignment` support DEC-118) | Formation assignment and the leader's tasks (the same tasks as `waypoint`; followers follow the leader) |
| `bt_mission` | Lightweight behavior tree & hierarchical planner mission MA (DEC-120) | Full `waypoint` task set (`move_to`, `hold`, `return_to_base`, `search_area`, `route`, `track`, `jam`, `strike`) |
| `flocking`, `flocking_basic` | Reynolds swarming and movement to a goal point (`peer_broadcast_hz` rate control DEC-121, `GroupAssignment` support DEC-118) | `move_to`, `hold`, `return_to_base`, `search_area`. `route`, `track`, `jam` and `strike` are `REJECTED` |
| `fpv_terminal` | Carrier-launched independent FPV terminal attack MA (DEC-138). Target priority: own detection → `TrackShare` → `aim_point`. Default `lost_link_policy="continue"` maintains autonomous dive under jamming | `strike`, `move_to`, `hold`, `cancel`. Loiters when no target is acquired or on cancel |
| `approval_demo` | For approval-flow tests and demos only. Not a baseline MA (DEC-103) | `strike` only. When approval is needed it sends the guided object only after an approval response |

- Available FAs are `default` (auto-delegates to `dof6_pid` for 6-DoF vehicles), `dof6_pid` (Cascade PID), and `dof6_3loop` (Three-Loop Topology L1/PN/PNG) (DEC-126). `default` is used if omitted.
- Unsupported tasks return `TaskStatus` REJECTED. `track`, `jam` and `strike` are carried out by `waypoint` and the `formation` leader (DEC-106). The behavior is under "Payload tasks" below [3.7](#37-mission-plan-mission_plan).
- Write parameters in `ma_params` and `fa_params`. Names and ranges can be seen in the UI parameter panel during a run. Unknown names and out-of-range values are not applied, and a rejection reason is recorded.

Common parameters:

| Owner | Name | Default | Meaning |
|---|---|---|---|
| waypoint | `acceptance_m` | 80 | Waypoint arrival radius (m) |
| waypoint | `hold_radius_m` | 300 | Default Hold orbit radius (m) |
| formation | `k_p` | 0.08 | Proportional gain on slot error |
| formation | `group` | empty | Formation `group_id` to follow (if empty, first formation the vehicle belongs to; cannot be changed at runtime) |
| flocking | `cruise_mps` | 22 | Cruise speed (m/s) |
| flocking | `separation_m` | 80 | Separation distance (m) |
| flocking | `neighbor_radius_m` | 600 | Neighbor awareness radius (m) |
| flocking | `group` | empty | Use only neighbors in the same group |
| default FA | `racetrack_guidance` | `dubins` | Racetrack guidance (`dubins`, `vector_field`) |
| all baseline MAs | `lost_link_timeout_s` | 5 | Simulation time (s) after the last GCS Heartbeat before the link counts as lost |
| all baseline MAs | `lost_link_policy` | `hold_until_command` | Link-loss behavior when the task has no policy |
| all baseline MAs | `lost_link_recover_hold_s` | 5 | Simulation time (s) the Heartbeat must continue after it returns before recovery is confirmed. 0 confirms at once |
| all baseline MAs | `lost_link_recover_gap_s` | 2 | Heartbeat gap (s) allowed while waiting for recovery. If exceeded, the wait is dropped and the link-loss behavior continues |
| waypoint, formation | `track_standoff_m` | 1500 | Orbit radius (m) around the target for `track` tasks |
| waypoint, formation | `track_acquire_timeout_s` | 60 | Simulation time (s) to wait until the target position is first known. When exceeded, `FAILED` (`target not found`) |
| waypoint, formation | `track_lost_s` | 30 | Simulation time (s) target position updates may stop. When exceeded, `FAILED` (`target lost`) |
| waypoint, bt_mission, formation | `strike_range_m` | 3000 | Target distance (m) at which a `strike` task checks engagement criteria & WEZ and sends the guided object |
| waypoint, bt_mission, formation | `search_swath_m` | 600 | Lawnmower track spacing (m) for `search_area` (DEC-116) |
| waypoint, bt_mission, formation | `auto_retarget` | `false` | Automatically retarget to next COP target on target loss (DEC-117) |
| flocking | `peer_broadcast_hz` | 5 | `PeerStatus` P2P broadcast rate (Hz, DEC-121) |
| fpv_terminal | `cruise_speed_mps` | 28 | Default cruise speed for terminal attack (m/s, DEC-138) |
| fpv_terminal | `loiter_radius_m` | 200 | Loiter radius when target is not acquired, cancelled or holding (m) |
| fpv_terminal | `lost_link_policy` | `continue` | Action on GCS link loss (default `continue`: keeps autonomous attack inside jamming zones) |
| dof6_pid, dof6_3loop | `gain_schedule` | `true` | Enables Method B physical-variable gain scheduling (DEC-133) |
| waypoint, formation (leader), flocking | `approval_tasks` | empty | Task kinds that need GCS approval before they start, comma-separated (for example `move_to,hold`). Empty means run at once without approval |
| waypoint, formation (leader), flocking | `approval_timeout_s` | 0 | Simulation time (s) to wait for an approval response. `REJECTED` when exceeded. 0 means no limit |
| all baseline MAs | `track_share_hz` | 0 | Rate (Hz) at which the vehicle broadcasts its own detections to peers and the GCS. 0 turns it off |

Approval and detection sharing are off by default (DEC-088).

- When a vehicle gets a task listed in `approval_tasks`, it does not start at once. It sends an approval request (`ApprovalRequest`) to the controlling GCS. While waiting it keeps its current task and sends no `TaskStatus` for the new one.
- If approved it starts (`ACCEPTED`). If denied it is `REJECTED` (`approval denied`), and past the time limit `REJECTED` (`approval timeout`). A new task or a new plan during the wait ends the waiting task with `CANCELLED`.
- Approval responses can be sent from the GCS UI approval panel (`ApprovalPanel`, [5.6](05_ui.md#approval-panel-approvalpanel)) or from an external C2 through the Gateway ([9.5](09_gateway.md#95-external-approval-responses)). When both are running, only the first response to arrive is processed. An example with approval and detection sharing on is [qa/scenarios/qa_agra28.json](../../../../qa/scenarios/qa_agra28.json).
- Vehicles also send some reports on their own. A formation leader broadcasts a leader change (`LeaderUpdate`) when the leader is set or changes. A vehicle with a payload sends its store loadout (`StoreLoadout`) at start and when the remaining count changes.

## 3.7 Mission plan (mission_plan)

Each task in `tasks` has a `task_id`, `assignees` and one task-kind key. It can also have a link-loss policy `lost_link_policy` (`hold_until_command`, `resume_on_recovery`, `continue`).

| Task key | Contents |
|---|---|
| `move_to` | `destination`, `speed_mps` |
| `hold` | `center`, `radius_m`, `duration_s`, `direction` (`cw`, `ccw`), `racetrack`. If empty, orbits at the current position |
| `search_area` | Circular or polygonal area |
| `route` | List of route points. For each point `position`, `speed_mps`, `acceptance_radius_m`, action (`loiter`, `recon`) |
| `return_to_base` | Returns to the starting position |
| `track` | `target_id` |
| `jam` | `area` (circle or polygon), `duration_s` (0 means until cancelled) |
| `strike` | `target_id`, `aim_point` (optional, coordinates), `weapon_type` |

Payload tasks (`track`, `jam`, `strike`) are carried out by `waypoint` and the `formation` leader (DEC-106). The target position is known only from the vehicle's own detections (`Detection`) and detections shared by peers (`TrackShare`, MA variable `track_share_hz`). Truth is not used.

- `track`: orbits the target at `track_standoff_m` and follows it. While running it points its own camera at the target. It does not end until cancelled or replaced by another task.
- `jam`: orbits the area center at the area radius (or `hold_radius_m` if none). Once on the circle it turns the jammer on and sends `EXECUTING`. After `duration_s` it turns it off and reports `COMPLETED`. Without a jammer it is `FAILED` (`no jammer`).
- `strike`: approaches the target, and within `strike_range_m` checks the scenario's `engagement_criteria` (hostile sides, allowed areas, prohibited areas). If they do not match it is `REJECTED` (with the reason) and no guided object is sent. If they match it sends a guided object from one payload station, and on reaching the target it is `COMPLETED`. Approval follows `approval_tasks` above.
- No guided object is sent during the link-loss orbit. The jammer and sensors stay on only when the policy is `continue`; otherwise they are turned off.
- Example: [scenario/examples/ms_tasks_demo_7.json](../../../../scenario/examples/ms_tasks_demo_7.json) (tracking, area jamming, a target in an allowed area, `REJECTED` for a target in a prohibited area, tracking by a formation leader).

Unsupported or invalid tasks are reported once on the first tick as `TaskStatus` `REJECTED` (for example `unsupported task strike`). This is the same rule as for plans and C2 commands received during the run (O-45).

> Set `lost_link_policy` for a mission that must pass through a stretch where the link drops. Without it, the default policy `hold_until_command` makes the vehicle orbit where the link dropped, and it does not resume the mission after recovery until a new command arrives. This is why three QA link scenarios set `continue` (D-32). Behavior per policy is in [chapter 7](07_link.md#vehicle-behavior-on-link-loss).

Each `formations` entry has `group_id`, `members`, `leader`, `shape` (`line`, `column`, `wedge`, `echelon`, `circle`, `custom`), `spacing_m`, `custom_offsets_m`. For `custom`, the number of `custom_offsets_m` must equal `members`.

## 3.8 Onboard payloads (payloads)

```json
{ "id": "cam0", "type": "camera", "profile": "eo_wide", "overrides": { "max_range_m": 4000.0, "hfov_deg": 50.0 } }
```

| Key | Contents |
|---|---|
| `id` | Unique within the vehicle. Starts with a lowercase letter |
| `type` | `camera`, `jammer` or simulation event equipment |
| `profile` | Profile name. Found in `payload/profiles/<type>.json` |
| `overrides` | Overrides of profile values |

Sensors: detection is evaluated only by FOV, maximum range and line of sight (DEC-018).

| Profile | Notes |
|---|---|
| `eo_wide`, `eo_narrow`, `ir_generic` | Values in `payload/profiles/camera.json`. Override keys: `hfov_deg`, `vfov_deg`, `max_range_m`, `default_az_deg`, `default_el_deg`, `default_enabled` |

Jammers: receivers inside the zone do not receive messages ([chapter 7](07_link.md#73-jamming-zones)).

| Profile | Notes |
|---|---|
| `ea_generic`, `site_generic` | Values in `payload/profiles/jammer.json`. Override keys: `radius_m`, `max_radius_m`, `min_alt_m`, `max_alt_m`, `update_distance_m`, `default_enabled` |

- One jammer per entity. Two or more are refused at load (DEC-049).

Other equipment that produces simulation events has `type` of `aam_short`, `agm_short` or `fpv`, and `count` is required. Choose the profile name from the keys of `payload/profiles/<type>.json` and override it with `overrides` in the same way. See the profile files for values. Examples are [scenario/examples/p5_payload_demo_5.json](../../../../scenario/examples/p5_payload_demo_5.json) and the full-stack 3-weapon (AAM/AGM/FPV) engagement example [scenario/examples/weapon_engage_demo.json](../../../../scenario/examples/weapon_engage_demo.json).

**Carrier-launched independent FPV agents (`deployed_autonomy`, contract 0.27.0, DEC-138):** Setting `deployed_autonomy` on a `type: "fpv"` payload turns launched units into independent entities (`wpn-<carrier>-01..NN`) with their own dynamics, datalink and MA (`fpv_terminal`, etc.) instead of simple fire-and-forget guided objects.

```json
{
  "id": "sta1",
  "type": "fpv",
  "profile": "fpv_generic",
  "count": 2,
  "deployed_autonomy": { "ma_plugin": "fpv_terminal", "ma_params": { "cruise_speed_mps": 28.0 } },
  "deployed_link_profile": "fpv_default",
  "deployed_dynamics": "dof3",
  "deployed_airframe": "skywalker_x8",
  "deployed_payloads": [{ "id": "cam0", "type": "camera", "profile": "eo_wide" }]
}
```

- `deployed_dynamics` (default `dof3`), `deployed_airframe` (default `skywalker_x8`), `deployed_link_profile` (default `fpv_default`), and `deployed_payloads` (cameras, etc.; nested `deployed_*` is forbidden) are optional.
- `swarm-scenario` automatically generates `count` reserved `stowed: true` slots, so you do not need to list `wpn-*` entities manually in the scenario. They stay inactive before launch and inherit the carrier's position, velocity and attitude when launched. Omitting `deployed_autonomy` preserves the existing fire-and-forget behavior.

See the schema for the format of `engagement_criteria`.

## 3.9 Check summary

| Item | Rule | Where |
|---|---|---|
| Entity ID | Format, no duplicates, at most 25 characters | Schema and validate, length at Core load |
| Map range | Origin, initial positions and script paths inside the range | validate |
| References | `controlling_gcs`, `assignees`, `target_id`, `members`, `leader` are existing entities | validate |
| `task_id` | No duplicates | validate |
| Jammer count | One per entity | Core load |
| DoF | Only `dof2`, `dof3`, `dof6`, `scripted`, `static` can run (`dof5` deferred/excluded, DEC-137) | validate |
| Values | NaN, infinity and out-of-range values are refused | Core load |

If Core refuses, the process does not exit. It logs `scenario rejected` and waits for the next scenario.

Next: [4. Running](04_run.md).
