# 8. WP5 GCS/UI (`ui/`)

> Source: [docs/41_dev/08_wp/ui.md](../../../41_dev/08_wp/ui.md) (contract 0.27.0).

## Responsibilities

The map display and control screen. TypeScript, React, CesiumJS. Operation is in [chapter 5](../../42_user/05_ui.md) of the user manual, the structure in [ui/README.md](../../../../../ui/README.md).

## Structure

| Path | Contents |
|---|---|
| `src/App.tsx` | Top level, shortcuts, wiring panels and stores |
| `src/data/` | `DataSource`: `MockSource` (`mockGuidance`, `mockOps`, `mockEvents`, `mockParams`), `BusSource`, `BridgeTransport` |
| `src/model/` | State and commands independent of Cesium: `LiveState`, `selection`, `C2Commander`, `TaskLog`, `activity`, `approvals`, `faults`, `gcsPicture`, `params`, `camera`, `shortcuts` |
| `src/cesium/` | Entity, mission, activity and event rendering |
| `src/components/` | `MapView`, `Toolbar`, `ApprovalPanel`, `SelectionPanel`, `ParamPanel`, `CommandPanel`, `MissionPanel`, `CriteriaPanel`, `FaultPanel` |
| `src/gen/` | Proto generated code. Not committed |

React is not re-rendered every frame. The map updates in the Cesium render loop, and the panels every 250 ms.

When an input field has focus, letter and number shortcuts are ignored and only Esc is handled (`model/shortcuts.ts`, IMP-UI-074).

## Running

```bash
cd ui && npm run dev
```

The port is 5173. URL arguments are `source` (`mock` default, `bus`), `bridge`, `gcs`, and `uavs` (1–200, for mock source).

## Subscribed and published keys

| Direction | Keys |
|---|---|
| Subscribe | `truth/state` (unthrottled subscription, decoded at 30 Hz, DEC-042), `truth/event/**`, `sim/ctrl/status`, `sim/ctrl/scenario`, `sim/param/**`, `swarm/<gcs>/rx/**`, `swarm/<gcs>/tx/**` |
| Publish | `sim/ctrl/cmd`, `swarm/<gcs>/tx/c2/<msg>`, `swarm/<gcs>/tx/mp/<msg>` (`EngagementCriteria`) |

It attaches to the bus only through the bridge. `publisher` of each `LinkEnvelope` it sends holds the UI participant ID, the same as `client` in the bridge hello (DEC-077). `ApprovalPanel`, `SelectionPanel` and map `TrackShare` display use only `swarm/<gcs>/rx/**` (and the same GCS's `tx/**`, DEC-013, IMP-UI-086, IMP-UI-090). `FaultPanel` uses simulation control (`sim/ctrl/cmd`), so it also works in observer-only UIs (`gcs` empty, IMP-UI-087).

## Tests

```bash
cd ui && npm test
```

Most tests are unit tests of `model/` and `data/`. Map operations such as drag and right-click are not in the automatic tests and are checked in a browser.

## Known limitations

- There is no editing of scenario start values.
- Gimbal camera tracking (applying azimuth/elevation from `SensorActivity`), observer-mode control hiding, UTC clock display, `SystemStatus` badges, air/ground strike designation menu (`aam_short` auto-selection, aim-point blocking, `StoreLoadout` totals), in-flight missile selection and chase/FPV camera views (`REQ-UI-007`), projectile `TTI` labels, and the `WEZ` sector overlay toggle (IMP-UI-097~098, DEC-119) are implemented.
- The mock source briefly simulates mission flight (`mockGuidance.ts`) as well as approvals, fault injection, store loadouts, leaders and track sharing (`mockOps.ts`, IMP-UI-041, IMP-UI-093). Verify actual dynamics and datalink simulation with the `bus` source.

Traceability: [ui/TRACE.md](../../../../../ui/TRACE.md).

Next: [9. Contribution rules](../09_contributing.md).
