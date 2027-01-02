# 3. Architecture and execution model

> Source: [docs/41_dev/03_architecture.md](../../41_dev/03_architecture.md) at commit `989697a`.

See [overview §3](../40_overview.md#3-components) first for the overall structure. [Contract §3](../../../00_core/10_contracts.md#3-zenoh-키-체계-prp-net-003) (Korean) is the authority for the exact rules.

## 3.1 Processes and participants

| Process | Default participant ID | Lockstep barrier | Notes |
|---|---|---|---|
| `swarm_core` | — | Manages the barrier | Uses `--participant` or reads the scenario's `run.participants` |
| `swarm_datalink` | `datalink-0` | Participates | With `--no-frame-done` it does not send `FrameDone` |
| `swarm-agent` | `agent-0` | Participates | One process hosts many vehicles. Split with `--entities` |
| `swarm_logger`, `swarm-bridge`, Gateway | — | Does not participate | The Gateway's `--participant` (default `gateway-0`) is for `LinkEnvelope.publisher` |

- Participant IDs have the same format as entity IDs (`^[a-z][a-z0-9]*(-[a-z0-9]+)+$`).
- The Agent treats IDs in `run.participants` that start with `datalink` as the Datalink. Start Datalink participant names with this prefix.

## 3.2 Opening the bus

Processes do not construct a bus implementation directly. They open it with `open_bus(BusConfig)` (DEC-026). In C++ it is `swarm/bus/open_bus.hpp`, in Python `swarm_api.open_bus`. Executables accept options of the same names.

| Option | Meaning |
|---|---|
| `--bus zenoh\|memory` | Backend. If empty, zenoh when Zenoh is available |
| `--zenoh-config <file>` | Zenoh json5 configuration |
| `--zenoh-mode peer\|client\|router` | Zenoh mode |
| `--connect <endpoint>`, `--listen <endpoint>` | Endpoints. Repeatable. Example: `tcp/127.0.0.1:17600` |
| `--no-multicast` | Turns off multicast scouting |

- If another bus exists on the same PC, use `--no-multicast` and explicit `--connect` so they do not mix.
- In Python `Bus.subscribe(keyexpr, callback, *, ordered=False)`, `ordered=True` calls the callback directly on the receive thread, so messages from one publisher arrive in publish order even across different subscriptions. By default each subscription calls back on its own thread, and the order between subscriptions can change. The C++ bus and `InMemoryBus` are always in order. Use it only in runtimes and tools that rely on lockstep order, and keep the callback short because it blocks the receive thread. The Agent runtime opens all its subscriptions as ordered (DEC-083).
- Do not publish a key with a different QoS. `sim/clock/**` and `swarm/**` use congestion control BLOCK, the rest DROP (DEC-043).
- Queries (DEC-109, contract 0.24.0): `serve(keyexpr, handler)` sets up a responder (closing the returned object stops it), and `get(keyexpr, timeout)` returns the list of answers that arrived in time. With no responder the list is empty. Both C++ `swarm::Bus` and Python `Bus` have them, and the memory and Zenoh backends support them. Core answers on `sim/ctrl/scenario` while a scenario is loaded.
- A participant that joins late opens the `sim/ctrl/scenario` subscription first, then queries with `get`. The same scenario can arrive twice through subscription and query, so handle it idempotently. The Gateway always queries.
- Performance note: Zenoh matches each session `put` against the subscriptions of its own session. This cost is large in the Agent, which has many subscriptions (per-vehicle subscriptions, DEC-100), so Python `ZenohBus.put` declares a publisher once per key and reuses it (DEC-108, IMP-API-025, tx put about 40 → 9 µs). QoS and the send order between keys are unchanged. Keys beyond the declared-publisher limit (16,384) are sent with session `put`.

## 3.3 Key areas and access rules

```mermaid
flowchart LR
    subgraph RT["Agent runtime"]
        MA["MA plugin"]
        PORT["L1 ports"]
        MA --- PORT
    end
    CORE["Core"]
    DL["Datalink"]
    GCS["UI · Gateway<br/>(GCS)"]
    OBS["Monitor · Logger"]
    CORE -- "onboard/&lt;id&gt;/**<br/>onboard_batch/NavigationBatch" --> RT
    RT -- "onboard/&lt;id&gt;/**<br/>onboard_batch/ControlBatch/&lt;p&gt;" --> CORE
    RT -- "swarm/&lt;id&gt;/tx/**" --> DL
    GCS -- "swarm/&lt;gcs&gt;/tx/**" --> DL
    DL -- "swarm/&lt;dst&gt;/rx/**" --> RT
    DL -- "swarm/&lt;gcs&gt;/rx/**" --> GCS
    CORE -- "truth/**" --> DL
    CORE -- "truth/**" --> OBS
    CORE -- "truth/**" --> UI2["UI map display"]
    DL -- "link/**" --> OBS
```

Rules to follow:

- Vehicle-to-vehicle and ground-to-vehicle messages always go `tx` → Datalink → `rx`. A runtime does not publish directly to another entity's `rx`.
- MA plugins do not access the bus. The prefixes `sim/ctrl/`, `truth/`, `link/` and `onboard_batch/` are not exposed to plugins (`MA_FORBIDDEN_PREFIXES`, DEC-014, DEC-081).
- Navigation and control travel on batch keys, not per-vehicle keys (DEC-081). Each frame, Core publishes the navigation of all vehicles as one `onboard_batch/NavigationBatch`, and each Agent collects the control outputs of its vehicles into one `onboard_batch/ControlBatch/<participant>` published before `FrameDone`. The per-vehicle `onboard/<id>/NavigationReport` and `ControlOutput` keys are gone. The runtime takes each vehicle's row from the batch and passes it to `ctx.ports.vi.nav()` and FA `step`, so plugin code does not change. Tools that subscribed to the bus directly must switch to the batch keys.
- If two Agents send control for the same vehicle, the one with the later participant name wins (IMP-CORE-030).
- The Datalink sends a `GcsHeartbeat` from each GCS to the vehicles it controls (`controlling_gcs`), 1 Hz by default (`--heartbeat-hz`). It goes through normal link evaluation to `swarm/<uav>/rx/c2/GcsHeartbeat`. It does not pass through `swarm/<gcs>/tx`, so the send-count barrier does not apply (DEC-078).
- The Agent runtime subscribes to `swarm/<id>/rx/**` and `onboard/<id>/<message>` separately for each vehicle it hosts. It does not use a wildcard in the entity position (`swarm/*/rx/**`, `onboard/*/...`). This keeps the real-vehicle shape, where each vehicle receives only what is addressed to it (DEC-100, contract 0.21.0). The subscriber column of the `swarm/<dst>/rx/<iface>/<msg>` row in contract §3.2 states this unit (O-50 correction).
- The Gateway subscribes to `swarm/<gcs>/rx/**` and `sim/ctrl/scenario` (read only, DEC-096) and publishes only to `swarm/<gcs>/tx/c2/<msg>` and `swarm/<gcs>/tx/mp/<msg>`.
- Browsers do not attach to Zenoh directly, only through the bridge (DEC-027).

What the Agent runtime automatically reports to the GCS regardless of the plugin:

| Target | When reported | Basis |
|---|---|---|
| `SensorActivity`, `JammerActivity`, `StrikeActivity` | On change (per key at most `--activity-max-hz`, default 10 Hz) and at 1 Hz | DEC-051, DEC-056, DEC-063 |
| `NavigationReport` | Periodically at `--vi-report-hz` (default 1 Hz, off at 0 or below) | DEC-071 |
| `SystemStatus`, `FlightCommandStatus` | On change | DEC-071, DEC-073 |
| `FlightCapability` | Once at start | DEC-071 |

- The source of `SystemStatus` is `onboard/<id>/SystemStatus` published by Core (on change and at 1 Hz, DEC-073).
- Reports go through the Datalink, so they do not reach the ground while the GCS link is down. When a link cut longer than `lost_link_timeout_s` recovers, the Agent resends all change reports and `FlightCapability` once (DEC-089, IMP-AGT-049), and the Gateway also keeps the last value of each change report per key and replays it to late-joining external subscribers (O-16 and O-19 resolved).

## 3.4 Core states

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> LOADED: LoadScenario or --scenario
    LOADED --> LOADED: LoadScenario (reload)
    LOADED --> RUNNING: Start or --autostart
    RUNNING --> PAUSED: Pause
    PAUSED --> RUNNING: Resume
    PAUSED --> PAUSED: StepFrames(n)
    RUNNING --> LOADED: Reset
    PAUSED --> LOADED: Reset
    RUNNING --> STOPPED: Shutdown or --frames reached
    PAUSED --> STOPPED: Shutdown
    LOADED --> STOPPED: Shutdown
    STOPPED --> [*]
```

- To change the mode during a run, send Reset and then Start.
- An unsupported scenario is refused at load and Core stays in IDLE (DEC-038).

## 3.5 Run modes

| Mode | Advance condition | Deterministic | Used for |
|---|---|---|---|
| `realtime` | Every wall-clock dt. Rate fixed at 1 | No | UI operation, demonstrations |
| `lockstep` | After `FrameDone(N)` from every participant. At rate > 0 the interval is dt/rate, at 0 there is no wait | With a fixed seed | Algorithm comparison, regression tests |
| `freerun` | At rate > 0 the interval is dt/rate, at 0 there is no wait | No | Accelerating Core alone |

> With the same seed, lockstep gives the same truth trajectories, `LinkOutcome` and GCS receptions on every run. This was checked over the first 60 s without faults, with fault injection, with payloads, with 50 vehicles, and with a Gateway and no external input ([QA §28](../../../40_reports/21_qa_report.md#28-20차-시험-d-30-재시험-lockstep-재현성-2026-11-10), Korean). A Gateway lockstep run with external input is not reproducible: the Gateway publishes at the tick in which the input arrived, and the seed does not decide that tick.

## 3.6 One lockstep frame

```mermaid
sequenceDiagram
    participant CO as Core
    participant DL as Datalink
    participant AG as Agent
    Note over CO,AG: Before start: after the scenario loads, each participant sends FrameDone{0} (ready signal)
    CO->>AG: onboard_batch/NavigationBatch(f)
    CO->>DL: tick(f)
    CO->>AG: tick(f)
    Note over DL,AG: Each checks the peer's FrameDone{f-1} and cumulative received count (sent_count), then processes tick f
    DL->>DL: Compute arrivals for tick f
    DL->>AG: swarm/<id>/rx/** (rx_time ≥ T(f))
    DL-->>AG: FrameDone{f}
    DL-->>CO: FrameDone{f}
    AG->>AG: Consume rx with rx_time ≤ T(f-1) in (rx_time, source, seq) order
    AG->>AG: Run MA and FA
    AG->>DL: swarm/<id>/tx/**
    AG->>CO: onboard_batch/ControlBatch/<p>(f)
    AG-->>DL: FrameDone{f}
    AG-->>CO: FrameDone{f}
    CO->>CO: All FrameDone{f} → integrate → f+1
```

- At tick 0 no rx is consumed. Vehicle-to-vehicle messages are consumed at least one tick later on top of the model latency (DEC-040, DEC-045).
- rx produced by the Datalink at tick f is consumed from the next tick on.
- Onboard inputs other than navigation (`NavigationBatch`) are not processed on arrival. They wait for the tick derived from the message frame and are processed before that tick starts: frame + 1 for `SystemStatus`, frame + 2 for payload output (`*Activity`) and `Detection` (IMP-AGT-036). An input that arrives after its tick logs one warning, counts in the internal statistic `late_onboard` and is processed on the next tick. This warning came back after batching (D-33) and has been at 0 since the Agent opened its subscriptions as ordered (DEC-083, QA round 24). realtime and free-run process inputs on arrival.
- `sent_count` is the cumulative number of samples published so far. The receiver waits until it has received that many (DEC-044). It applies only to `swarm/**`.
- Use only `ctx.rng` for random numbers. Depending on wall clocks, dictionary order or thread races breaks determinism.
- If a participant does not respond for more than 5 s of wall-clock time, it appears in `SimStatus.waiting_participants`. A participant that left after start cannot rejoin. Recovery is Reset+Start (DEC-038, DEC-041).
- The exact wording is "시나리오 배포와 lockstep 시작" (scenario distribution and lockstep start) in [contract §3.3](../../../00_core/10_contracts.md#33-규칙).

## 3.7 Scenario distribution

- Right after load, and every second (wall clock) while LOADED or waiting for lockstep readiness, Core publishes `Scenario` on `sim/ctrl/scenario` (DEC-037). The CLI `--mode` and `--rate` are also reflected.
- Other participants can receive it from this key without `--scenario`. When the scenario `name` changes, they reload and send the ready signal again.

## 3.8 Per-vehicle parameters

- Value precedence: owner default → airframe table (dynamics only) → scenario (`dynamics_params`, `fa_params`, `ma_params`) → `SimCommand.set_params` during the run.
- Owners are dynamics (Core), FA and MA. Invalid items are not silently dropped. The reason (`unknown`, `type`, `range`, `choice`, `not_runtime`) is recorded in `EntityParams.rejected`.
- Details are in [contract §3.3, per-vehicle parameters](../../../00_core/10_contracts.md#33-규칙).

## 3.9 Coordinates and units

| Item | Rule |
|---|---|
| Position | WGS84 latitude and longitude (deg), altitude MSL (m) |
| Velocity | NED (m/s). Velocity in the dynamics state is air velocity, `to_kinematic` output is ground velocity |
| Attitude | Quaternion (w, x, y, z) rotating NED → body FRD |
| Angular rate | Body FRD (rad/s) |
| Time | `sim_time_us` (uint64, µs), `frame` |
| Angle fields | Name with `_deg` or `_rad`. rad if absent |

Next: plugin authors go to [chapter 4](04_ma_plugin.md), WP contributors to [chapter 8](README.md#chapter-8-files-08_wp).
