# 8. WP5 GCS/UI (`ui/`)

## 책임

지도 전시와 통제 화면이다. TypeScript, React, CesiumJS. 조작법은 사용자 매뉴얼 [5장](../../42_user/05_ui.md), 구조는 [ui/README.md](../../../../ui/README.md).

## 구조

| 경로 | 내용 |
|---|---|
| `src/App.tsx` | 최상위, 단축키, 패널·저장소 연결 |
| `src/data/` | `DataSource`: `MockSource`(`mockGuidance`, `mockOps`, `mockEvents`, `mockParams`), `BusSource`, `BridgeTransport` |
| `src/model/` | Cesium에 의존하지 않는 상태와 명령: `LiveState`, `selection`, `C2Commander`, `TaskLog`, `activity`, `approvals`, `faults`, `gcsPicture`, `params`, `camera`, `shortcuts` |
| `src/cesium/` | 엔티티·임무·행동·이벤트 렌더링 |
| `src/components/` | `MapView`, `Toolbar`, `ApprovalPanel`, `SelectionPanel`, `ParamPanel`, `CommandPanel`, `MissionPanel`, `CriteriaPanel`, `FaultPanel` |
| `src/gen/` | proto 생성물. 커밋하지 않는다 |

프레임마다 React를 다시 그리지 않는다. 지도는 Cesium 렌더 루프에서, 패널은 250 ms마다 갱신한다.

입력 칸에 포커스가 있으면 글자·숫자 단축키는 무시하고 Esc만 처리한다(`model/shortcuts.ts`, IMP-UI-074).

## 실행

```bash
cd ui && npm run dev
```

포트는 5173이다. URL 인자는 `source`(`mock` 기본, `bus`), `bridge`, `gcs`, 목 소스용 `uavs`(1~200)다.

## 구독·발행 키

| 방향 | 키 |
|---|---|
| 구독 | `truth/state`(무제한 구독 후 30 Hz 해석, DEC-042), `truth/event/**`, `sim/ctrl/status`, `sim/ctrl/scenario`, `sim/param/**`, `swarm/<gcs>/rx/**`, `swarm/<gcs>/tx/**` |
| 발행 | `sim/ctrl/cmd`, `swarm/<gcs>/tx/c2/<msg>`, `swarm/<gcs>/tx/mp/<msg>`(`EngagementCriteria`) |

브리지로만 버스에 붙는다. 보내는 `LinkEnvelope`의 `publisher`에는 브리지 hello의 `client`와 같은 UI 참여자 ID를 채운다(DEC-077). `ApprovalPanel`·`SelectionPanel`·지도의 `TrackShare` 표시는 모두 `swarm/<gcs>/rx/**`(및 같은 GCS `tx/**`)만 쓴다(DEC-013, IMP-UI-086·090). `FaultPanel`은 시뮬레이션 통제(`sim/ctrl/cmd`)라 관찰 전용 UI(`gcs` 미지정)에서도 동작한다(IMP-UI-087).

## 시험

```bash
cd ui && npm test
```

`model/`과 `data/` 단위 시험이 중심이다. 드래그와 우클릭 같은 지도 조작은 자동 시험에 없고 브라우저에서 확인한다.

## 알려진 제약

- 시나리오 시작값 편집은 없다.
- 짐벌 카메라 연동(`SensorActivity` 방위·고각 반영), 관찰자 모드 제어 숨김, UTC 시각 표기 및 `SystemStatus` 상태 배지, 공중/지상 타격 메뉴(`aam_short` 자동 선택·조준점 차단·`StoreLoadout` 잔량 합계), 비행 중 미사일 선택·추적/1인칭 시점(`REQ-UI-007`), 발사체 `TTI` 라벨 및 `WEZ` 부채꼴 오버레이 토글(IMP-UI-097~098, DEC-119)이 구현되어 있다.
- 목 소스는 임무 비행(`mockGuidance.ts`)과 승인·고장 주입·탑재 잔량·리더·트랙 공유(`mockOps.ts`)를 간략히 흉내 낸다(IMP-UI-041, IMP-UI-093). 실제 동역학·데이터링크 모의는 `bus` 소스에서 확인한다.

추적: [ui/TRACE.md](../../../../ui/TRACE.md).

다음: [9. 기여 규칙](../09_contributing.md).
