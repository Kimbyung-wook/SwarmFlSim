# 8. WP8 Payload (`payload/`)

> Source: [docs/41_dev/08_wp/payload.md](../../../41_dev/08_wp/payload.md) (contract 0.27.0).

## Responsibilities

A library that computes sensor detection, jammer zones, guided object flight and simulation event evaluation (DEC-046). It is a pure calculator with inputs and outputs only and does not use the bus. Core calls it every frame.

## Structure

| Path | Contents |
|---|---|
| `include/swarm/payload/payload.hpp`, `src/payload_system.cpp` | `PayloadSystem::step(FrameInput)` → `FrameOutput` |
| `include/swarm/payload/geometry.hpp`, `src/geometry.cpp` | FOV, range and line-of-sight geometry |
| `include/swarm/payload/weapon.hpp`, `src/weapon.cpp` | Guided object flight (ISA air-density-ratio drag, DEC-133) and `time_to_impact_s` computation (DEC-129) |
| `include/swarm/payload/wez.hpp`, `src/wez.cpp` | Dynamic engagement zone `compute_wez` (6-range/5-azimuth profile, `range_max_guidance <= min(max_range_m, lock_range_m)` lock-range cap alignment, `WeaponEngagementZone` published at 1 Hz, DEC-119, IMP-PAY-012) |
| `include/swarm/payload/profiles.hpp`, `src/profiles.cpp` | Reading profiles and overrides |
| [`profiles/`](../../../../../payload/profiles/) | Equipment profile JSON |

The numbers are in the profile files. How to override them from a scenario with a profile name and `overrides` is in [3.8](../../42_user/03_scenario.md#38-onboard-payloads-payloads) of the user manual.

## Executable

None. It is linked into Core as the library `swarm_payload`.

## Subscribed and published keys

None. Core moves `FrameInput` and `FrameOutput` to and from the bus.

## Tests

```bash
ctest --preset msvc-debug -R "^pay\."
```

## Known limitations

- IMPACT in `StrikeActivity` means only the arrival of the guided object. Judge the effect from `truth/event/kill` (DEC-067).
- Only one jammer per entity is accepted (DEC-049), and only circular zones are generated (frequency bands are not supported).
- If DEM line of sight is lost in flight, guidance switches to coordinate guidance toward the last known position and reacquires when conditions are met (DEC-064). By contrast, if it leaves the seeker FOV, guidance stops and is not reacquired.
- Among the baseline MAs, `waypoint`, `bt_mission`, and `formation` leaders issue equipment commands (`SensorCommand`, `JammerCommand`, `StrikeCommand`) through `PayloadTasker` (DEC-106). `flocking` and `hold` do not issue equipment commands.
- Carrier-launched independent FPV reserved slots (`stowed=true`, DEC-138, IMP-PAY-013): when launching an `fpv` station with `deployed_autonomy` set, Payload activates a reserved slot as `DeployedEntity` (`owns=false`) instead of spawning an internal guided object, and evaluates only proximity fuze (after `arm_time_s`), ground impact, flight-time expiry, and 1 Hz `time_to_impact_s` via `step_external_warheads`. If `deployed_autonomy` is omitted, it falls back to the existing fire-and-forget guided object.

Traceability: [payload/TRACE.md](../../../../../payload/TRACE.md).

Next: [9. Contribution rules](../09_contributing.md).
