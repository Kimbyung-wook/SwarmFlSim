# 7. 데이터링크 상황 만들기

기체 간·지상-기체 간 메시지는 모두 Datalink를 거친다. 지연·손실·대역폭·재밍을 시나리오와 고장 주입으로 조절하고, 결과는 Traffic Monitor로 본다.

## 7.1 링크 프로파일

엔티티의 `link_profile`이 프로파일 이름을 가리킨다. 내장 프로파일:

| 이름 | 쓰임 | 특징 |
|---|---|---|
| `default`, `uav_default` | 기체 | 2.4 GHz, 지연 20 ms, 지터 5 ms, 1 Mbps |
| `gcs_default` | GCS | 지연 50 ms, 지터 10 ms, 2 Mbps |
| `fpv_default` | 소형 비행체 | 5.8 GHz, 지연 10 ms, 지터 3 ms, 500 kbps |
| `ideal` | 시험용 | 거리 제한·지연·손실 없음 |

시나리오 최상위 `link_profiles`로 추가하거나 고친다. `base`를 복사한 뒤 적은 필드만 덮어쓴다. `base`를 비우면 같은 이름의 내장 프로파일을, 없으면 `default`를 쓴다.

```json
"link_profiles": [
  { "name": "uav_slow", "base": "uav_default", "latency_ms": 80.0, "jitter_ms": 20.0 }
]
```

| 필드 | 뜻 |
|---|---|
| `latency_ms`, `jitter_ms` | 고정 지연, 정규 지터 표준편차 |
| `bandwidth_bps`, `bucket_bytes`, `queue_len` | 토큰 버킷 채움 속도(0이면 무제한), 깊이, 대기 메시지 상한(0이면 무제한) |
| `freq_mhz`, `tx_power_dbm`, `antenna_gain_dbi`, `noise_floor_dbm`, `snr_min_db` | 경로손실·SNR 판정 |
| `max_range_m`, `unlimited_range` | 거리 상한(0이면 SNR로만), 거리 판정 끄기 |
| `ge` | 버스트 손실 Gilbert-Elliott: `p_gb`, `p_bg`, `loss_good`, `loss_bad`. 있으면 네 값 모두 덮어쓴다 |

## 7.2 메시지가 사라지는 이유

사유별 뜻은 Monitor의 [손실 사유 표](06_monitor.md#62-손실-사유)와 같다. `NO_LOS`에서 Datalink는 평지만 본다([4.5](04_run.md#45-지형과-적분기)). `FAULT_INJECTED`는 [7.4](#74-고장-주입)로 만든다.

## 7.3 재밍 구역

재밍 구역은 `jammer` 장비에서 생긴다. `jammer_site` 엔티티에 달면 고정 구역이 된다([3.8](03_scenario.md#38-탑재-장비-payloads)).

```mermaid
flowchart LR
    GCS["GCS"] -- "수신자가 구역 안 → JAMMED" --x U1["구역 안 기체"]
    U1 -- "수신자가 구역 밖 → 전달" --> GCS
    U2["구역 밖 기체"] -- "전달" --> GCS
```

- 수신단 기준이다. 구역 안 기체가 구역 밖으로 보낸 메시지는 전달된다(DEC-028, DEC-055).
- 재머를 가진 기체 자신의 수신은 자기 재밍 구역으로 손실되지 않는다. 같은 구역 안의 다른 기체와 GCS는 진영과 관계없이 JAMMED다. 다른 기체의 구역 안이면 재머를 가진 기체도 JAMMED다(DEC-107).
- `link/state`는 양쪽 중 하나라도 구역 안이면 jammed로 표시한다. 위의 자기 구역 면제도 같이 적용한다.
- 주파수대는 모의하지 않는다.
- 구역은 UI 지도에 진영색 기둥으로 표시된다.

## 7.4 고장 주입

UI의 시험 진행자 패널(`FaultPanel`, IMP-UI-087)에서 직접 고장을 주입·해제할 수 있고, 실행 중인 버스에 스크립트로 보낼 수도 있다.

```bash
uv run python qa/inject_fault.py --connect tcp/127.0.0.1:17601 --entity uav-003 --kind LINK_CUT --duration 10
```

- `--connect`는 버스에 떠 있는 프로세스의 listen 주소다. 데모는 `17601`(Datalink)을 쓰면 된다.
- `--duration`은 초. 생략하면 해제할 때까지 유지한다. 해제는 같은 명령에 `--clear`.

| `--kind` | 효과 | 처리 프로세스 |
|---|---|---|
| `LINK_CUT` | 대상의 모든 링크 차단 | Datalink |
| `GCS_LINK_CUT` | 대상과 GCS 사이 링크만 차단 | Datalink |
| `ENGINE` | 속도 명령을 최소로 | Core |
| `NAV` | 항법 보고 중단 | Core |
| `SENSOR` | 탐지 중단, 센서 비활성 보고 | Core |
| `KILL` | 엔티티 파괴 | Core |

- 해제하거나 기간이 지나면 정상으로 돌아간다. Reset은 모든 고장을 푼다.
- 고장은 `SystemStatus`의 health·subsystems로도 GCS에 보고된다. 링크가 끊겼다 복구되면 변화 보고 전체를 한 번 다시 보내므로 끊긴 동안의 변화도 복구 시점에 전달된다(DEC-089).

> 미구현: 피어 중계(멀티홉). 링크가 직접 닿는 수신자에게만 전달한다.

### 링크 상실 시 기체 행동

Datalink가 GCS마다 자기가 통제하는 기체(`controlling_gcs`)로 `GcsHeartbeat`를 1 Hz로 보낸다. 다른 메시지와 같은 링크 판정을 거치므로 재밍·두절·거리 밖이면 기체에 닿지 않는다. 내장 MA는 첫 Heartbeat를 받은 뒤부터 감시하고, 마지막 수신 후 `lost_link_timeout_s`(기본 5 s, 모의 시간)가 지나면 링크 상실로 보고 정책대로 움직인다(DEC-078).

| 정책 | 상실 시 | 복구 시 |
|---|---|---|
| `hold_until_command`(기본) | 그 자리에서 선회한다. 작업 진행과 대기 작업 시작을 멈춘다 | 새 명령이 올 때까지 선회한다 |
| `resume_on_recovery` | 그 자리에서 선회한다 | 중단한 작업을 다시 한다. 작업이 없었으면 상실 전 비행으로 돌아간다 |
| `continue` | 작업을 계속한다 | 변화 없음 |

- 정책은 작업마다 `lost_link_policy`로 정하고, 없으면 MA 매개변수 `lost_link_policy`를 따른다([3장](03_scenario.md#37-임무-계획-mission_plan)).
- 선회 중 새 작업 명령이 닿으면 복구 전이라도 선회를 끝내고 그 명령을 따른다.
- 복구는 바로 확정되지 않는다. Heartbeat가 다시 온 뒤 `lost_link_recover_hold_s`(기본 5 s) 동안 간격 `lost_link_recover_gap_s`(기본 2 s) 이하로 계속 들려야 복구로 본다. 그 전에는 상실 행동(선회)을 이어 간다(DEC-101, DEC-105). 그래서 `resume_on_recovery`의 작업 재개는 링크가 돌아온 뒤 약 5 s 늦다(QA 36차 실측 +5.00 s). 재밍 경계처럼 드문드문 들리면 링크가 이어져도 복구가 더 늦어질 수 있다.
- 링크가 완전히 끊긴 동안 GCS는 기체가 상실 상태인지 알 수 없다(O-34). Heartbeat가 다시 오면 기체는 현재 비행 명령 상태와 진행 중인 작업의 `TaskStatus`를 GCS에 한 번 다시 보낸다(DEC-101). 이 재보고는 Heartbeat가 다시 온 직후에 나가므로 MA의 복구 확정보다 먼저 올 수 있다.
- 링크 상실은 기체마다 자기 GCS Heartbeat로 판단하고 동료에게 알리지 않는다. `flocking` 동료는 선회하는 기체에 응집으로 잠시 끌려가다 이웃 반경을 벗어나면 제 목표로 돌아가고, 목표가 없는 무리는 함께 머문다. 편대 추종기는 자기 링크가 살아 있어도 리더를 따르므로 리더가 상실 선회하면 편대째 선회한다(O-37, 설계대로).
- 링크가 `lost_link_timeout_s`보다 오래 끊겼다 돌아오면 기체는 상태 보고(기체 상태, 진행 중 비행 명령 상태, 적재 구성, 장비 상태)와 비행 능력을 한 번 다시 보낸다. 끊긴 동안 바뀐 상태를 GCS가 놓치지 않게 하려는 것이고 평소 보고량은 그대로다(DEC-089).
- 작업별 정책은 시나리오와 UI(임무 창·항로 편집기, IMP-UI-088)에서 지정할 수 있다. Gateway 외부 명령 경로의 정책 지정은 아직 확인하지 않았다.

## 7.5 결과 확인

Traffic Monitor의 통계 표와 타임라인에 손실 사유가 나온다. 화면 읽는 법은 [6장](06_monitor.md). 지나간 실행은 [8장](08_record_replay.md)으로 재생해 같은 화면에서 본다.

다음: [8. 기록과 재생](08_record_replay.md).
