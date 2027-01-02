# 8. WP4 Datalink (`datalink/`)

> Source: [docs/41_dev/08_wp/datalink.md](../../../41_dev/08_wp/datalink.md) (contract 0.27.0).

## Responsibilities

Applies the link model to vehicle-to-vehicle and ground-to-vehicle messages and delivers them. Publishes a delivery or loss reason for each message. Usage is in [chapter 7](../../42_user/07_link.md) of the user manual.

- Per-link order (DEC-102, IMP-LNK-027): within one (sender, receiver, interface) link, messages are delivered in send order. Arrival time = max(departure + latency sample, previous arrival on the same link). This also holds for broadcasts (per receiver), bandwidth waits and carry-over past the per-tick throughput limit. Different links do not block each other. It applies in both lockstep and realtime, and DEC-054 (rx time ≥ tick time) is unchanged.
- Own-jamming exemption (DEC-107, IMP-LNK-028): among the jamming zones covering the receiving entity, a zone whose `JamZoneEvent.owner` is that entity itself is not a loss reason. Zones owned by other entities are JAMMED regardless of side (DEC-028). Reception checks and `link/state` jammed use the same function.
- 1 Hz `GcsHeartbeat` staggered over 50 frames (DEC-136, IMP-LNK-032): just like `link/state` (DEC-084), per-vehicle `GcsHeartbeat` publishing is spread across 50 frames to eliminate 1 Hz spikes at 100-vehicle scale.
- Carrier-launched independent FPV reserved slots (`stowed=true`, DEC-138, IMP-LNK-033): while stowed, the entity remains `alive=false` and is excluded from `GcsHeartbeat`, `link/state`, and reception; upon receiving `truth/event/spawn`, it activates immediately with `GcsHeartbeat` and its link profile (e.g. `fpv_default` jamming checks). On `Reset`, it reverts to `stowed=true`.

## Structure

| Path | Contents |
|---|---|
| `src/main.cpp` | Entry point |
| `src/emulator.cpp`, `include/swarm/lnk/emulator.hpp` | Tick processing, entity table, delivery |
| `src/channel.cpp`, `include/swarm/lnk/channel.hpp` | Path loss and SNR, token bucket, Gilbert-Elliott, latency |
| `src/profile.cpp`, `include/swarm/lnk/profile.hpp` | Built-in profiles, overrides |

The evaluation order is alive → fault → jamming → range and SNR → line of sight → token bucket → burst loss → latency.

Only when `sim_time_us == 0` and `publisher` is set is the time treated as absent and the last tick time used. If `publisher` is empty, 0 is kept as a valid time, and a frame 0 send is also processed at tick 1 by the `tx < T_k` rule (IMP-LNK-023, DEC-054, DEC-077).

## Executable `swarm_datalink`

| Option | Meaning |
|---|---|
| `--scenario <file>` | If absent, waits for LoadScenario on `sim/ctrl/cmd` |
| `--participant <id>` | Default `datalink-0` |
| `--no-frame-done` | Does not send FrameDone |
| `--seed <n>` | Random seed |
| `--terrain-flat <m>`, `--terrain-dem <dir>`, `--no-los` | Flat elevation for line of sight, Copernicus GLO-90 DEM directory, turn off line of sight |
| `--state-period <s>` | `link/state` period, default 1, off at 0. One message per pair per period, spread over the frames in the period (DEC-084) |
| `--heartbeat-hz <hz>` | GCS Heartbeat rate (simulation time), default 1, off at 0 (DEC-078) |
| `--quiet` | Turns off logs |
| Common bus options | [3.2](../03_architecture.md#32-opening-the-bus) |

## Subscribed and published keys

| Direction | Keys |
|---|---|
| Subscribe | `swarm/*/tx/**`, `sim/clock/tick`, `sim/ctrl/cmd`, `sim/ctrl/scenario`, `truth/state`, `truth/event/jam_zone`, `truth/event/kill`, `truth/event/spawn` |
| Publish | `swarm/<dst>/rx/**` (including its own `swarm/<uav>/rx/c2/GcsHeartbeat`), `link/outcome/<src>/<dst>`, `link/state/<a>/<b>`, `sim/clock/done/<p>` |

## Tests

```bash
ctest --preset msvc-debug -R "^lnk\."
```

TC-LNK items cover the behavior of each evaluation stage and determinism for identical inputs.

## Known limitations

- Jamming frequency bands are not modeled.
- There is no peer relay (multi-hop). Messages are delivered only to directly reachable receivers.
- Line of sight defaults to `--terrain-flat`, and evaluates terrain masking against Copernicus GLO-90 DEM elevation samples when `--terrain-dem <dir>` is passed.
- The bandwidth queue supports per-interface priority (C2/MP prioritized) as well as fault-induced delay and recovery.
- Polygon zones are evaluated in the latitude/longitude plane. The date line and polar regions are not supported.
- Burst discard outcomes are recorded only up to a per-tick cap, and only the count of the rest goes to the log.

Traceability: [datalink/TRACE.md](../../../../../datalink/TRACE.md).

Next: [9. Contribution rules](../09_contributing.md).
