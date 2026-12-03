# 8. WP3 Baseline algorithms (`algorithms/`)

> Source: [docs/41_dev/08_wp/algorithms.md](../../../41_dev/08_wp/algorithms.md) (contract 0.25.0).

## Responsibilities

Holds the baseline MA plugins and shared parts. The runtime is handled by [agent](agent.md). The plugins are explained in [4.8](../04_ma_plugin.md#48-baseline-mas).

## Structure

| Path | Contents |
|---|---|
| `src/swarm_algorithms/common.py` | `TaskTracker`, `TaskPilot`, `PlanWatcher`, `PayloadTasker`, `LinkMonitor`, `LostLinkGuard`, `lawnmower_waypoints`, `CopFusion`, `in_wez`, `apply_group_assignment`, `send_notification`, `peer_status`, `every` |
| `src/swarm_algorithms/bt.py`, `planner.py` | Lightweight behavior trees (`Selector`, `Sequence`, `Condition`, `Action`, `Blackboard`) and hierarchical planner (`HierarchicalPlanner`, DEC-120) |
| `src/swarm_algorithms/bt_mission.py` | `bt_mission` (BT and hierarchical-planner baseline mission MA, DEC-120) |
| `src/swarm_algorithms/hold.py` | `hold` |
| `src/swarm_algorithms/waypoint.py` | `waypoint` |
| `src/swarm_algorithms/formation.py` | `formation` (lightweight Raft automatic leader re-election DEC-115, `GroupAssignment` DEC-118) |
| `src/swarm_algorithms/flocking.py` | `flocking`, `flocking_basic` (NumPy vectorization & `peer_broadcast_hz` DEC-121, `GroupAssignment` DEC-118) |
| `src/swarm_algorithms/approval_demo.py` | `approval_demo` (approval-flow tests and demos only, not a baseline MA, DEC-103) |

When reading the code, start with `TaskPilot` in `common.py`, which handles task execution.

## Executable

None. `swarm-agent` loads them through the entry point `swarm.ma`.

## Subscribed and published keys

None. Plugins communicate only through ports (DEC-013).

## Tests

```bash
uv run pytest algorithms/tests
```

## Known limitations

- `flocking` rejects Route.
- The rules for `MissionPlan` and `RoutePlan` received during a run are in [4.7](../04_ma_plugin.md#47-reusable-parts). `waypoint` is the only baseline MA that flies a `RoutePlan`.
- `track`, `jam` and `strike` are carried out by `waypoint`, `bt_mission` and the `formation` leader (DEC-106, DEC-120). `flocking` and `hold` reject them. Dynamic engagement zones (`WeaponEngagementZone` / `MA_WEZ`) are checked via `in_wez` (DEC-119).
- For other vehicles' information they use only `PeerStatus` received over the datalink. Formation quality degrading along with a poor link is intended behavior.

Traceability: [algorithms/TRACE.md](../../../../algorithms/TRACE.md).

Next: [9. Contribution rules](../09_contributing.md).
