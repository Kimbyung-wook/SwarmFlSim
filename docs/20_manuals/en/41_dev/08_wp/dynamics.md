# 8. WP2 Dynamics (`dynamics/`)

> Source: [docs/41_dev/08_wp/dynamics.md](../../../41_dev/08_wp/dynamics.md) (contract 0.27.0).

## Responsibilities

Implements `DynamicsModel` and `Integrator`, terrain lookup and DEM loading. There is no executable. It is linked into Core as the library `swarm_dynamics`. The procedure for adding a model is in [chapter 6](../06_dynamics.md).

## Structure

| Path | Contents |
|---|---|
| `include/swarm/dyn/models.hpp`, `src/models.cpp` | `Dof2Model`, `Dof3Model`, `Dof6Model` (Aerosonde 6-DoF rigid-body, ISA standard atmosphere, `acc_ned_mps2`, DEC-126, 133, 134) |
| `include/swarm/dyn/integrators.hpp`, `src/integrators.cpp` | `Rk4Integrator`, `Rk45Integrator` |
| `include/swarm/dyn/factory.hpp`, `src/factory.cpp` | Creates models and integrators by name |
| `include/swarm/dyn/terrain.hpp`, `src/terrain.cpp` | `FlatTerrain`, `GridTerrain`, `RawDemLoader` |
| `include/swarm/dyn/geo.hpp` | Geodetic conversion |
| `tests/data/` | Synthetic ridge DEM and generation script |

## Subscribed and published keys

None. Core handles the bus.

## Tests

```bash
ctest --preset msvc-debug -R "^dyn\."
```

TC-DYN-001~021 cover analytic comparison, integration order, event timing, ground crossing, factory, wind, parameters, DEM loading, and 6-DoF Aerosonde rigid-body, ISA air density & inertial acceleration.

## Known limitations

- `dof2`, `dof3`, and `dof6` (Aerosonde rigid-body, DEC-126) are implemented. `dof5` is deferred/excluded (DEC-137) and not implemented.
- Integrator instances hold working buffers. Use a separate one per thread.
- `dof2` and `dof3` accept `ControlOutput.kinematic`, while `dof6` accepts `ControlOutput.actuator`. `KinematicSample::acc_ned_mps2` is populated starting from contract 0.26.0 (DEC-134).

Traceability: [dynamics/TRACE.md](../../../../../dynamics/TRACE.md).

Next: [9. Contribution rules](../09_contributing.md).
