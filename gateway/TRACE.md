# gateway 추적표 (모듈 코드 GW)

- 근거: DEC-068(단계적 양방향 Gateway, Datalink 경유), DEC-072(`uci_also`, 여러 UCI 대응), DEC-075(외부 승인 응답), DEC-076(임무 계획 수신), DEC-077(`publisher`), DEC-088(A-GRA 송신 4종), DEC-089(변화 보고 복구), DEC-090(XSD 상태 표현), DEC-097(외부 명령 상태 Command-2 상태 기계), DEC-098(모의 시각 기준 시각), DEC-109(시작 때 시나리오 조회), DEC-110(하네스 STOMP 백엔드), DEC-111(외부 교환 봉투), DEC-112(QueryDataRequest 응답), DEC-115(P2P 경량 Raft STD), DEC-118(`GroupAssignment` STD 승격·상태), DEC-119(`MA_WEZ`), DEC-122(`MA_SystemNotification`), DEC-124(`StrikeActivity.MunitionInFlight`), DEC-125(루트 `uv` 워크스페이스 통합), DEC-128(`ApplicableToIDs` 4분기 일반화), DEC-130(`DataRequest-2`/`ActionRequest-2` C5 터미널 불변식), DEC-096(`sim/ctrl/scenario` 구독자), QA 29차 D-35·D-36·D-39(`docs/45_standards_report.md` §2, 기준 `docs/44_standards_conformance.md`), DEC-069(agra_lacal 서브모듈 `third_party/agra_lacal` @ 45274ce), PRP-STD-002, DEC-013, DEC-014, DEC-026, REQ-STD-001
- 계약 버전: 0.27.0 (`swarm_api.CONTRACT_VERSION`, `DEC-138`~`DEC-140`, `IMP-GW-047~051`, `TC-GW-082~086`: 외부 C2 `MA_Task`/`MA_TaskPlan` 캐시 및 Strike/PO/EA 3단 작업 흐름, `MA_CommErrorReport` 경계 오류 보고, `agra_lacal` `a68c126`). 앞 기록: 0.25.0 (`wp0-contracts` `8859b58`, 루트 `uv` 워크스페이스 통합 DEC-125). 0.25.0에서 P2P Raft 3종(DEC-115), `GroupAssignment` STD 양방향·`GroupAssignmentStatus`(DEC-118), `WeaponEngagementZone`(`MA_WEZ`, DEC-119), `SystemNotification`(`MA_SystemNotification`, DEC-122), `StrikeActivity.time_to_impact_s`(`MunitionInFlight.TimeToImpact`, DEC-124), `ApplicableToIDs` 4분기 일반화(DEC-128)를 구현하고 `lacal_server.yaml`/`lacal_server_raw.yaml` 선언과 `qa/conformance/judges.py` C5 터미널 불변식(DEC-130)을 갱신했다. 앞 기록: 0.24.0 (`swarm_api.CONTRACT_VERSION`, 10차에 wp0-contracts 17d2016 병합). 0.24.0은 DEC-109(Core가 적재 중 `sim/ctrl/scenario` 조회에 답함, `Bus.serve`·`Bus.get`, IMP-API-026)를 더했고 Gateway는 IMP-GW-035로 쓴다. 0.23.0·0.24.0의 그 밖의 바뀐 점과 DEC-108은 Gateway가 받는 proto를 바꾸지 않는다. 앞 기록: 0.20.0 (`swarm_api.CONTRACT_VERSION`, wp0-contracts 0d984a1 병합, 9차에 92cdb9c 병합). 0.21.0(DEC-100 Agent 구독)·0.22.0(DEC-101~104)은 proto 변경이 없고 Gateway 코드에 영향이 없다. DEC-101 링크 복구 재보고의 `FlightCommandStatus`는 DEC-097 상태 기계가 끝 상태 뒤라 내지 않고, `TaskStatus`는 같은 값이 외부로 한 번 더 나간다(상태 기계 대상 아님). 0.20.0은 `RunSpec.epoch_utc_us`(DEC-098)와 §3.2 `sim/ctrl/scenario` 구독자에 Gateway(DEC-096)를 더했다. 0.16.0~0.19.0의 바뀐 점(`GcsHeartbeat`·`lost_link_policy` EXT, `NavigationBatch`·`ControlBatch` SIM, `ordered` 구독, `link/state` 분산)은 Gateway 동작에 영향이 없다. 새 EXT·SIM은 descriptor 매핑으로 내보내지 않는다
- C-2D(2026-12-03, wp0-contracts `8859b58`, 계약 0.25.0): IMP-GW-041~046(DEC-115, DEC-118, DEC-119, DEC-122, DEC-124, DEC-128), `qa/conformance/judges.py` C5 `DataRequest-2`/`ActionRequest-2` 터미널 불변식(DEC-130), CR-GW-004·CR-GW-009 해소
- 무장·탑재·트랙 분류(2026-11-24, wp0-contracts bd2a72e 기준): IMP-GW-040 운용자 MIL-STD-6016 번호표(기본 비어 있음, PM (a)안), StrikeActivity TimeToImpact는 OPN-096(wp0-contracts 589d4d2)로 남김
- 11차(2026-11-24): DEC-111 봉투(LA-CAL 경로 먼저), DEC-110 STOMP 백엔드, DEC-112 QueryDataRequest 응답 (wp0-contracts 531f0b2 병합, 계약 0.24.0 그대로)
- 10차(2026-11-24): DEC-109(시작 때 `sim/ctrl/scenario` 조회·재시도, 조회·구독 멱등, 시각 기준 전환 시점 로그), QA O-53
- 9차(2026-11-22): QA O-13(재기동 준비 전 외부 PUB 손실) 측정과 (A) 준비 전 수신분 보관 구현
- 8차(2026-11-20): DEC-098(UCI 시각 기준 = 시나리오 `run.epoch_utc_us`), OPN-GW-001·002 해소
- 7차(2026-11-19): DEC-097(외부 명령 상태: 끝 상태 뒤 보고하지 않음, QA D-37·O-47의 Gateway 쪽)
- 6차(2026-11-18): QA 29차 D-35(알려지지 않은 기체 명령 거부·외부 통지), D-36(UCI 시각 = 모의 시각), D-39(`external_c2` `declared.sub`)
- 5차(2026-11-16): DEC-089(늦게 붙은 외부 시스템에 변화 보고 마지막 값), DEC-088(송신 4종 시험), DEC-090(상태 enum 확인), QA O-20(`declared.pub`)
- 4차(2026-11-09): DEC-075(CR-GW-002), DEC-076(CR-GW-003), DEC-077(CR-GW-005, QA O-14)
- 3차(2026-11-09): 문서 교차 검토 불일치 2건. Zenoh가 없으면 실패 종료, cp949 콘솔의 `--help` (wp0-contracts 6a85fb0 병합)
- 2차(2026-11-08): DEC-072 구현(CR-GW-001 해소), QA 15차 D-27(`--no-multicast`), O-13(준비 전 구간 로그·문서). DEC-071(Agent의 VI 상태 GCS 보고)은 WP3 몫이며 Gateway는 기존 VI 변환기로 받는다
- UCI 메시지명과 필드는 공개 XSD(`A-GRA_MessageDefinitions_v6_0_a.xsd`, Distribution A, 스키마 `006.0.ASK`)에서만 가져왔다. Distribution D 표기 문서는 참조하지 않았다.
- P6 완료 기준 "VI·C2·P2P 주요 상호작용을 agra_lacal과 교환": TC-GW-010(실제 CAL Server 왕복)으로 보인다.

## 구현 (IMP)

| ID | 내용 | 위치 | 근거 | 시험 결과 |
|---|---|---|---|---|
| IMP-GW-001 | agra_lacal 연결부: 서브모듈 루트를 sys.path에 넣고 `server.omsjson.OmsJsonCodec`(OMS JSON ⇄ XML, lxml XSD 검증), `client.lacal_client.LaCalClient`를 읽기만 한다. 위치는 `SWARM_AGRA_LACAL`로 바꿀 수 있다 | `src/swarm_gateway/lacal.py` | DEC-069 | TC-GW-003, TC-GW-010 통과 |
| IMP-GW-002 | 매핑 표: proto 옵션 `(uci_name)`, `(mapping)`, `(l1)`을 descriptor에서 읽는다. 하드코딩 없음. `exportable` = STD이고 uci_name 있음 | `src/swarm_gateway/mapping.py` | DEC-013, DEC-014, 계약 §4 | TC-GW-001, TC-GW-002 통과 |
| IMP-GW-003 | ID 변환: 내부 ID → UUIDv5(고정 이름공간) + DescriptiveLabel, 역방향은 Label 우선 | `src/swarm_gateway/ids.py` | REQ-STD-001 | TC-GW-007 통과 |
| IMP-GW-004 | 변환기 플러그인 틀: 내부 메시지별 `Converter`(`to_uci`/`from_uci`), 내장 등록 + 엔트리 포인트 `swarm_gateway.converters`. UCI 이름은 매핑 표에서 받는다. STD가 아니거나 XSD에 없는 변환기는 쓰지 않는다 | `src/swarm_gateway/converters/base.py`, `gateway.py` | DEC-013, PRP-STD-002 | TC-GW-002 통과 |
| IMP-GW-005 | VI 변환기: NavigationReport, SystemStatus, FlightCommandStatus, FlightCapability | `src/swarm_gateway/converters/vi.py` | DEC-068 | TC-GW-003 통과 |
| IMP-GW-006 | C2 변환기: TaskStatus, ApprovalRequest(발행), TaskCommand(수신, hold·return_to_base·취소) | `src/swarm_gateway/converters/c2.py` | DEC-068 | TC-GW-003, TC-GW-007, TC-GW-008 통과 |
| IMP-GW-007 | P2P 변환기: PeerStatus, LeaderUpdate, TrackShare | `src/swarm_gateway/converters/p2p.py` | DEC-068 | TC-GW-003 통과 |
| IMP-GW-008 | MS 변환기: SensorActivity(FOV LOS 방위·고각), JammerActivity, StrikeActivity(IMPACT→COMPLETED, DEC-067), StoreLoadout | `src/swarm_gateway/converters/ms.py` | DEC-051, DEC-067, DEC-068 | TC-GW-003 통과 |
| IMP-GW-009 | 1단계 발행: `swarm/<gcs>/rx/**` 구독 → LinkEnvelope 해석 → STD만 변환 → UCI 봉투(SecurityInformation, MessageHeader Mode=SIMULATION) → XSD 검증 → outbox. EXT·SIM·알 수 없는 형식은 건너뛰고, 실패는 카운터·`rejections`·로그에 남긴다. 외부에서 받는 명령 종류는 되돌려 보내지 않는다 | `src/swarm_gateway/gateway.py` | DEC-068, DEC-014 | TC-GW-003~006, TC-GW-009 통과 |
| IMP-GW-010 | 2단계 수신: 외부 UCI → 메시지명·XSD 검증 → STD·L1=C2이고 `from_uci`가 있는 변환기 → `swarm/<gcs>/tx/c2/<msg>` LinkEnvelope(dst=수행 기체, 키별 seq). 매핑 없음·검증 실패·변환 불가는 거부하고 기록한다 | `src/swarm_gateway/gateway.py` | DEC-068, 계약 §3.3 | TC-GW-007, TC-GW-008 통과 |
| IMP-GW-011 | LA-CAL 실행기: CAL Client 접속, outbox → `PUB <prefix>.<iface>`, `SUB MA_TaskCommand <prefix>.c2` → 2단계. 전송 오류(-ERR)는 `send_failed`로 세고 계속한다 | `src/swarm_gateway/runner.py` | PRP-STD-002 | TC-GW-010, TC-GW-011 통과 |
| IMP-GW-012 | 진입점 `python -m swarm_gateway --gcs gcs-01 --lacal <주소>`. 버스는 `open_bus(BusConfig)`, Windows는 Selector 루프 | `src/swarm_gateway/__main__.py` | DEC-026 | TC-GW-009 통과, 수동 기동 확인 |
| IMP-GW-014 | `MA_PositionReport` 변환기(`AlsoConverter`): `kinematics`를 InertialState로 싣는다. Position(Point4D, rad·MSL·시각), PositionUncertainty(`position_sigma_m`가 있으면 원형 타원), DomainVelocity(NED), Orientation(NED→FRD 쿼터니언의 ZYX 오일러각, 쿼터니언이 비면 뺌). SystemID·DisplayName = 발신 엔티티 | `src/swarm_gateway/converters/position.py` | DEC-072 | TC-GW-013 통과 |
| IMP-GW-015 | `uci_also` 매핑: 매핑 표가 `(uci_also)`를 descriptor에서 읽고(`uci_targets` = uci_name + uci_also), 추가 UCI는 UCI 메시지별 `AlsoConverter`(`register_also`, 엔트리 포인트 지원)가 맡는다. 어느 내부 메시지에 쓸지는 descriptor만 정한다. Gateway는 대상마다 따로 변환·검증·발행하고, 하나가 실패해도 나머지를 보낸다(`Outcome.also`) | `src/swarm_gateway/mapping.py`, `converters/base.py`, `gateway.py` | DEC-072, DEC-013 | TC-GW-012~014 통과 |
| IMP-GW-016 | CLI `--no-multicast` → `BusConfig.multicast_scouting=False` | `src/swarm_gateway/__main__.py`, `README.md` | QA D-27, DEC-026 | TC-GW-009 통과 |
| IMP-GW-017 | 준비 전 구간 로그: LA-CAL 접속(“not ready yet”), XSD 적재, SUB 완료, ready를 기동 기준 경과 s와 함께 INFO로 남기고 `Running.ready_after_s`에 둔다. README에 준비 전 상태를 적었다. 동작은 바꾸지 않았다(제안 P-GW-001) | `src/swarm_gateway/runner.py`, `README.md` | QA O-13 | TC-GW-015 통과 |
| IMP-GW-018 | 버스 백엔드 선택: `--bus` 기본값을 `zenoh`로 고정하고 선택지는 `zenoh`, `memory`로 제한한다. 기본 실행에서 Zenoh를 쓸 수 없으면 버스·LA-CAL을 열지 않고 설치 방법을 stderr에 알리며 종료 코드 1로 끝난다. 인메모리 버스는 `--bus memory`를 줄 때만 쓰고 경고를 남긴다 | `src/swarm_gateway/__main__.py`, `README.md` | DEC-026, 문서 교차 검토 | TC-GW-016, TC-GW-017 통과 |
| IMP-GW-019 | 콘솔 인코딩: 도움말의 `⇄`를 `<->`로 바꾸고, 진입점 시작에서 stdout·stderr를 `errors=replace`로 재설정해 표현할 수 없는 문자가 있어도 인코딩 오류로 끝나지 않게 한다. `PYTHONUTF8` 없이 동작한다 | `src/swarm_gateway/__main__.py` | 문서 교차 검토 | TC-GW-018 통과 |
| IMP-GW-020 | 외부 승인 응답: `MA_ApprovalRequestStatus` → `ApprovalResponse`, `tx/c2`. COMPLETED의 APPROVED·REJECTED만 받는다. 내보낸 요청의 요청 기체를 기억해 `dst`로 쓰고, 모르면 `dst`를 비운다. GCS rx의 `ApprovalResponse`는 되돌려 내보내지 않는다 | `src/swarm_gateway/converters/c2.py` | DEC-075 | TC-GW-019, TC-GW-020 통과 |
| IMP-GW-021 | 임무 계획 수신: `MA_RoutePlan` → `RoutePlan`(`NextPathSegment` 순서, rad→도, 속력), `MA_MissionPlan` → `MissionPlan`(참조한 경로를 `move_to`·`route` 작업으로 편다). 허용 목록 밖 요소는 임시 규칙 없이 거부한다 | `src/swarm_gateway/converters/mp.py`, `base.py`(`BoundedStore`) | DEC-076 | TC-GW-021~024 통과 |
| IMP-GW-022 | 2단계 범위를 STD C2·MP로 넓힌다. 발행 키는 `tx/c2/**`, `tx/mp/**`로 제한하고(`publish_inbound`), MP는 LA-CAL 토픽 `<prefix>.mp`로 구독한다 | `src/swarm_gateway/gateway.py`, `runner.py`, `config/lacal_server.yaml` | DEC-076, DEC-068 | TC-GW-026, TC-GW-027 통과 |
| IMP-GW-023 | `LinkEnvelope.publisher`를 참여자 ID로 채운다. `--participant`, 기본 `gateway-0`, 엔티티 ID 형식 검증. `header.seq`는 발행자·키별이다 | `src/swarm_gateway/gateway.py`, `__main__.py` | DEC-077, QA O-14 | TC-GW-025 통과 |
| IMP-GW-024 | 변화 보고 보관: XSD 검증을 통과해 내보낸 `SystemStatus`, `FlightCapability`, `FlightCommandStatus`(command_id별, 7차부터 뺌: IMP-GW-032), `SensorActivity`·`JammerActivity`(payload_id별), `StrikeActivity`(payload_id·weapon_entity별), `StoreLoadout`, `TaskStatus`(task_id별)를 (UCI 메시지, 토픽, 보고 기체, 키)별 마지막 값으로 둔다. 키는 Agent 변화 보고 키(`swarm_agent.reporting`)와 같고, 종료 상태를 받은 키는 지운다. 최대 4096건. 주기 보고(`NavigationReport`, `PeerStatus`)와 사건성 메시지(`ApprovalRequest`, `LeaderUpdate`, `TrackShare`)는 두지 않는다 | `src/swarm_gateway/retain.py`(`RetainedReports`), `gateway.py` | DEC-089, QA O-19 | TC-GW-028 통과 |
| IMP-GW-025 | 늦게 붙은 외부 구독자 전달: OWP 1.0에는 보관 메시지·구독 알림이 없어 CAL Server 관리 포트 `/graph/events`(agra_lacal 그래프 API)로 새 구독(`edge_added` sub 간선, 접속·재접속 스냅샷의 모르던 구독, 다른 서버는 `remote_updated` 뒤 `GET /graph`)을 알아내고, 그 (메시지, 토픽)의 마지막 값을 한 번 다시 PUB한다. 몰린 구독은 0.2 s 안에서 한 번으로 합친다. 평소 보고량은 그대로다. 관리 포트에 못 붙으면 경고하고 2 s마다 다시 시도하며 1·2단계는 그대로 돈다. CLI `--lacal-admin`(기본 `--lacal` 호스트의 8766, `none`이면 끔) | `src/swarm_gateway/retain.py`(`LateJoinReplayer`), `runner.py`, `__main__.py` | DEC-089 | TC-GW-029, TC-GW-030 통과 |
| IMP-GW-026 | DEC-088 송신 4종(`ApprovalRequest`, `LeaderUpdate`, `TrackShare`→`MA_Entity`, `StoreLoadout`): 변환기는 그대로이고, Agent 모양 봉투(`publisher` 비움, `rx_time_us`, 브로드캐스트 dst)와 값 변형으로 외부까지 나가는지 시험을 더했다. 코드 변경 없음 | `tests/test_reports_088.py` | DEC-088 | TC-GW-031, TC-GW-032 통과 |
| IMP-GW-027 | DEC-090 확인: 외부 상태는 공개 XSD enum 그대로다. `MA_FlightCommandStatus`는 `CommandProcessingStateEnum`(RECEIVED·ACCEPTED·REJECTED·CANCELED)뿐이라 EXECUTING·COMPLETED가 ACCEPTED로 보이고, 수행·완료는 `MA_TaskStatus`(`RequirementExecutionStateEnum`의 EXECUTING·COMPLETED)에서 읽는다. 확장 필드는 없다. 코드 변경 없음 | `src/swarm_gateway/converters/vi.py`, `c2.py`, `ms.py` | DEC-090, QA O-17 | TC-GW-033 통과 |
| IMP-GW-028 | CAL Server 설정 `declared.pub`에 `MA_PositionReport@swarm.vi`, `@swarm.p2p`를 넣었다. 선언이 Gateway의 실제 PUB·SUB와 같은지 시험으로 묶었다 | `config/lacal_server.yaml` | QA O-20, DEC-072 | TC-GW-034 통과 |
| IMP-GW-029 | 알려진 기체 확인: 외부 `MA_TaskCommand`·`MA_RoutePlan`·`MA_MissionPlan`이 가리키는 기체(`dst`)가 하나라도 알려지지 않았으면 버스에 내지 않고 다른 부정 입력처럼 거부로 기록한다(`Gateway.rejections`, `ext_rejected`, 경고 로그 `unknown entity [...]`). 알려진 기체 = `sim/ctrl/scenario`(`Scenario`)의 `ENTITY_KIND_UAV` + 이 GCS rx로 보고를 보낸 엔티티(`LinkEnvelope.header.source`). truth는 읽지 않는다. 시나리오가 바뀌면 두 목록을 새로 시작한다. 작업 ID가 있는 거부(`TaskCommand`, `MissionPlan`)는 모르는 기체별 `MA_TaskStatus`(`DROPPED`, 사유)를 `swarm.c2`로 내 외부에 알린다. `RoutePlan`은 알릴 상태 메시지가 없어 기록만 남는다. 구독이 `sim/ctrl/scenario` 하나 늘었다(OPN-GW-001) | `src/swarm_gateway/entities.py`, `gateway.py` | QA D-35 | TC-GW-035, TC-GW-036 통과 |
| IMP-GW-030 | UCI 시각 = 모의 시각: 머리 `Timestamp`와 위치·속도·자세 시각은 메시지 `header.sim_time_us`(비면 봉투 머리)의 UTC다. `MA_Entity`의 운동·식별 시각은 `observed_time_us`. UTC = 기준 시각 + 모의 시각이며, 기준 시각은 `--sim-epoch`(ISO 8601, 시간대 필수) 또는 처음 받은 메시지에서 한 번 정한다(벽시계 − 그 모의 시각, 로그에 남김). 정한 뒤 바꾸지 않아 일시정지·배속에서 (Timestamp − 모의 시각)이 일정하다. 계약에 대응이 없어 OPN-GW-002로 올린다 | `src/swarm_gateway/converters/base.py`(`SimClock`), `converters/p2p.py`, `gateway.py`, `__main__.py` | QA D-36 | TC-GW-037 통과 |
| IMP-GW-031 | CAL Server 설정 `external_c2` `declared.sub`를 Gateway가 외부로 내는 흐름 15개 전부(= `swarm_gateway` `declared.pub`, README 교환 표 발행 행)로 고쳤다. 전에는 `MA_TaskStatus`, `MA_NavigationReport` 둘뿐이었다 | `config/lacal_server.yaml` | QA D-39 | TC-GW-038 통과 |
| IMP-GW-032 | 외부 명령 상태 상태 기계: 내보낼 OMS JSON의 `MessageData`에 `CommandID`·`CommandProcessingState`가 있는 메시지(메시지 이름 하드코딩 없음, 지금은 `MA_FlightCommandStatus`)를 (UCI 메시지, 보고 기체, CommandID)별로 본다. 끝 상태(ACCEPTED·REJECTED·CANCELED)를 낸 뒤의 보고와 RECEIVED 반복은 내지 않는다(`skipped_command_state`, 결과 `skipped_command_state`). 첫 보고는 무엇이든 낸다(첫 CANCELED 포함). 기억은 최근 65536개 ID. `FlightCommandStatus`를 변화 보고 보관(IMP-GW-024)에서 뺐다. 재기동하면 기억이 비고, 처음 보는 ID의 보고를 첫 보고로 낸다(README) | `src/swarm_gateway/command_state.py`, `gateway.py`, `retain.py` | DEC-097 | TC-GW-039~041 통과 |
| IMP-GW-033 | UCI 시각 기준 시각의 출처와 우선순위(계약 0.20.0 §1): `--sim-epoch`(명시 재정의) > `sim/ctrl/scenario`의 `Scenario.run.epoch_utc_us`(0이 아닐 때) > 시나리오 전 첫 메시지 벽시계 기준(경고 로그). 첫 메시지 기준으로 정한 뒤 시나리오 값이 오면 시나리오 값으로 바꾸고 차이를 경고 로그와 `epoch_changed`에 남긴다. 새 시나리오의 다른 값이면 다시 정하고, 같은 값 재발행·0은 그대로 둔다. `--sim-epoch`가 있으면 시나리오 값은 로그만 남긴다. 시나리오는 한 번 해석해 알려진 기체(IMP-GW-029)와 시각에 함께 쓴다 | `src/swarm_gateway/converters/base.py`(`SimClock.on_scenario_epoch`), `gateway.py`, `entities.py`, `__main__.py` | DEC-098, QA D-36 | TC-GW-042, TC-GW-043 통과 |
| IMP-GW-034 | 준비 전 외부 명령 보관(QA O-13, 안 A): LA-CAL 접속 직후 외부 명령 4종을 SUB한다. 구독 목록은 XSD 없이 descriptor·변환기로 정한다(`inbound_entries`). XSD 적재·매핑 생성은 스레드에서 하고(`asyncio.to_thread`) 그동안 받은 메시지는 `PreReadyInbox`에 받은 순서대로 둔다(최대 256, 넘으면 오래된 것 버림·`pre_ready_dropped`). 준비 뒤 `settle_s`(기본 1.5 s) 동안 시나리오·수신 보고로 알려진 기체를 모은 다음 순서대로 처리한다(`pre_ready_flushed`, 건별 로그). 처리 전에 온 것도 같은 줄에 붙여 순서를 지킨다. `Running.subscribed_after_s`. 남는 손실(SUB 전·Gateway 부재)은 외부 C2 재송신 책임으로 문서화(README) | `src/swarm_gateway/runner.py`, `gateway.py`, `tools/measure_o13.py` | QA O-13, P-GW-001 | TC-GW-015, TC-GW-044~046 통과, 측정(메모) |
| IMP-GW-035 | 시작 때 시나리오 조회(DEC-109, 계약 0.24.0): `sim/ctrl/scenario` 구독을 연 다음 스레드에서 `Bus.get`으로 조회한다. 응답이 없으면 `scenario_query_interval_s`(기본 0.5 s) 뒤 다시, 최대 `scenario_query_attempts`(기본 5)번, 한 번 `scenario_query_timeout_s`(기본 1.0 s). 구독으로 먼저 받으면 멈추고, 다 해도 없으면 경고 뒤 구독을 기다린다. 조회 실패는 구독에 영향 없음. 같은 시나리오 바이트는 한 번만 반영(`scenario_duplicate`, 보고 목록·기준 시각 그대로), 다른 시나리오는 IMP-GW-029·033 규칙. 시각 기준 우선순위는 그대로이고, 전환 로그에 받은 길·앞 기준 경과 시간·마지막 모의 시각을 남긴다(`SimClock.last_change`). CLI `--scenario-query-attempts/-interval/-timeout` | `src/swarm_gateway/gateway.py`(`query_scenario`, `_on_scenario`), `converters/base.py`(`SimClock`), `__main__.py` | DEC-109, QA O-53, IMP-API-026 | TC-GW-047~051 통과 |
| IMP-GW-036 | 외부 교환 봉투(DEC-111): 송신은 `MA_TxDataPayloadCommand`(내부 머리 복사, 새 CommandID, NEW, Priority 1/1, MessageType, 내부 머리 시각, 선택 SpecificDestinationID, DestinationRouting TOPIC_AND_SPECIFIC_DESTINATION, 봉투·내부 XSD 검증), 수신은 `MA_RxDataPayload`(봉투 검증 → EncodedPayload hex → 내부 XML XSD 검증 → OMS JSON → 기존 수신). 목적지가 비었거나 우리 UUID 포함일 때만 받고 아니면 무시. MessageType은 XSD `MessageTypeEnum`에서 이름 변환으로 찾고 내부와 맞아야 한다. 봉투 켜면 내보낼 문자열을 ASCII로(é→e, 그 밖 ?), 받은 비ASCII는 거부, 봉투 없는 메시지 거부. 거부 통지·늦게 붙은 구독자 재전송도 봉투(`MA_TxDataPayloadCommand@<토픽>`). LA-CAL 토픽은 내부 메시지 토픽 그대로. CLI `--envelope on|off`(기본 on), `--envelope-dest`. 라이브러리 `GatewayConfig.envelope` 기본은 꺼짐. CAL Server 설정 `lacal_server.yaml`(봉투 흐름)·`lacal_server_raw.yaml`(끔) | `src/swarm_gateway/envelope.py`, `gateway.py`(`outbound`, `handle_incoming`), `runner.py`, `retain.py`, `__main__.py`, `config/` | DEC-111, OPN-085 | TC-GW-052~056 통과 |
| IMP-GW-037 | 시험 하네스 STOMP 경로(DEC-110): asyncio STOMP 1.2 클라이언트(CONNECT accept-version 1.2·heart-beat 0,0, SUBSCRIBE ack auto, SEND content-length, 머리 이스케이프, 의존성 추가 없음). `/topic/<UCI 이름>`에 XSD 검증한 UCI XML(UUID 32자 hex)을 내고, 봉투면 `/topic/MA_RxDataPayload`, 끄면 수신 UCI 이름 토픽을 받아 XML 검증 → OMS JSON → 봉투·수신 처리. 구독은 XSD 적재 전, 그동안 온 것은 PreReadyInbox. 시작·정지 신호에 `TestHarness_SignalAck`(RequestID 그대로, COMPLETED·CANCELED, 바로 응답). `--transport lacal|stomp`, `--stomp`, `--stomp-login/passcode`, `--system-uuid`(기본 GCS uuid5), `--schema-version`(기본 006.0.ASK), `--exclude`(005로 시작하면 기본 MA_NavigationReport·MA_Entity) | `src/swarm_gateway/stomp.py`, `runner.py`(`start_stomp_gateway`), `gateway.py`(`handle_xml`, `signal_ack`, `schema_version`, `exclude_messages`), `__main__.py` | DEC-110, OPN-091 | TC-GW-057~061 통과 |
| IMP-GW-038 | 조회 응답(DEC-112): 외부 `QueryDataRequest`(봉투·raw, LA-CAL·STOMP)를 버스로 넘기지 않고 Gateway가 답한다. 내보낸 메시지의 (UCI 이름, 보고 기체, 키)별 최신 값(`LatestValues`, 키는 변화 보고 보관 규칙)으로 `QueryDataRequestStatus` PROCESSING → COMPLETED(`Result.Message`, `$type`=XSD 형식 이름) 또는 REJECTED(CannotComply 사유·설명), CANCEL은 CANCELED. 내보내지 않는 종류(제외 목록 포함)는 CAPABILITY_UNAVAILABLE, 조건식·ID만·원형 배달·페이지 나눔은 INVALID_INPUT_PARAMETER. `QueryResultLimit`, `SystemID` 반영. 봉투 끈 실행은 `QueryDataRequest@<c2>`를 추가 구독, `lacal_server_raw.yaml`에 조회 흐름 추가 | `src/swarm_gateway/query.py`, `gateway.py`(`handle_query`, `exported_names`, `query_flows`, `latest`), `runner.py`, `config/lacal_server_raw.yaml` | DEC-112, OPN-092 | TC-GW-062~065 통과 |
| IMP-GW-039 | 조회 응답을 6.0a 상태 뜻에 맞춤(DEC-112 안, 실하네스 0/23 후속): 거부는 REJECTED 하나(PROCESSING 없음), `SystemID`는 요청한 시스템이라 거르지 않음, `ResultsPerPage` 쪽 나눔(쪽마다 COMPLETED + `QueryPagination`), `ResultsInNative` 원형 배달(평소 토픽으로 다시 냄, Result에서 뺌, `LatestValues`가 토픽 보관). RequestID별 끝 상태 기억(`QueryLedger`, 1024개): CANCEL은 모르는 ID면 REJECTED UNKNOWN_ID, 끝난 ID면 끝 상태를 결과 없이 다시 하나 | `src/swarm_gateway/query.py`(`QueryLedger`, `Emit`, `answer`), `gateway.py`(`handle_query`, `queries`) | DEC-112, IMP-GW-038 | TC-GW-066~069 통과 |
| IMP-GW-040 | 무장·탑재·트랙 분류(DEC-051·DEC-068, REQ-PAY-005, DEC-067): 운용자 번호표(`--codes` YAML, 기본 비어 있음, 저장소에 실제 번호 없음)로 종류 → MIL-STD-6016 번호. 열거 값은 XSD 열거로 검사. `StoreLoadoutConfiguration`은 번호가 있는 무장에 잔량만큼 `Hardpoint`(StoreLoadoutItemType, Location 1..N ≤256) + `Mission.StoreType{번호, StoreCategory}`·`Mnemonic`, Mnemonic `id:typexN`은 그대로. `MA_Entity`는 번호가 있는 EntityKind에 `Identity.Platform{PlatformType, PlatformTypeCategory(기본 Environment), ThreatType(적었을 때), Confidence}`, StandardIdentity 규칙 그대로. 번호표 없으면 출력이 그 전과 같다. `StrikeActivity` MunitionInFlight·MA_MunitionActive는 TimeToImpact 필수·proto 값 없음으로 싣지 않음(OPN-096). GenericUnitTypeEnum은 데이터링크 종류라 쓰지 않음 | `src/swarm_gateway/codes.py`, `converters/ms.py`(`StoreLoadoutConverter`), `converters/p2p.py`(`TrackShareConverter`), `converters/base.py`(`ConvContext.codes`), `gateway.py`(`GatewayConfig.codes`), `__main__.py`(`--codes`), `config/codes.example.yaml` | DEC-051, DEC-067, DEC-068, REQ-PAY-005, OPN-096 | TC-GW-070~073 통과 |
| IMP-GW-013 | CAL Server 설정(서비스 `swarm_gateway`, `external_c2`, 토픽 `swarm.*`)과 기동 래퍼(서브모듈 수정 없음) | `config/lacal_server.yaml`, `config/lacal_server_raw.yaml`, `src/swarm_gateway/lacal_server.py` | DEC-069 | TC-GW-010, TC-GW-034, TC-GW-038, TC-GW-056 통과 |
| IMP-GW-041 | P2P 경량 Raft 변환기 3종(ActionRequest-2): `RaftVoteRequest` → `MA_RaftVoteRequest`(`RequestState=NEW`, `PackageID`, `CandidateID`, `Term`, 선택 `LastLogIndex`/`LastLogTerm`), `RaftVoteResponse` → `MA_RaftVoteRequestStatus`(`RequestProcessingState`, `Term`, `VoteGranted`, 선택 사유), `RaftAppendEntries` → `MA_RaftAppendEntriesRequest`(`RequestState=NEW`, `PackageID`, `LeaderID`, `Term`, 선택 `LeaderCommit`) | `src/swarm_gateway/converters/p2p.py` | DEC-115 | TC-GW-074 통과 |
| IMP-GW-042 | 팀(패키지) 구성 STD 양방향 및 상태 변환기(Command-2): `GroupAssignment` ⇄ `MA_PackageManagementCommand`(`CommandID`, `CommandState`, `PackageID`, `ChangeType` 5종 매핑, `SystemID(1..∞)` 비공백 검증, 선택 `PackageLeaderID`), `GroupAssignmentStatus` → `MA_PackageManagementCommandStatus`(`CommandStateGate` 터미널 게이트 적용). 미지 기체 거부 시 `MA_PackageManagementCommandStatus`(`REJECTED`) 통지 | `src/swarm_gateway/converters/c2.py`, `gateway.py`, `config/lacal_server_raw.yaml` | DEC-118, DEC-097 | TC-GW-075, TC-GW-076 통과 |
| IMP-GW-043 | 무장 교전 범위 변환기: `WeaponEngagementZone` → `MA_WEZ`(`WEZ_ID`, `WEZ_RequestID` 비어 있으면 `wez_id`+`payload_id` 기반 결정론적 UUIDv5, 선택 `CapabilityID`, `WEZ_Data` 6종 사거리 배열 `RangeMinimum`/`RangeTurnAndRun`/`RangeProbabilityOfIntercept`/`RangeMaxGuidance`/`RangeOptimal`/`RangeMaxAero` 각각 1..∞ 및 `TimeToRelease` `xs:time` Z 형식) | `src/swarm_gateway/converters/ms.py` | DEC-119 | TC-GW-077 통과 |
| IMP-GW-044 | 운용 사건 알림 변환기: `SystemNotification` → `MA_SystemNotification`(`NotificationID`, `NotificationState`, `Timestamp`, `Source.SystemID`, `Severity` 4종, `SystemSubjectIDs` `MA_PackageSystemType`, `SystemPerspective` 1:1 `NotificationPerspectiveEnum` 매핑, ASCII `NotificationNarrative`, 일반 명령 Ack 용도 배제) | `src/swarm_gateway/converters/c2.py` | DEC-122 | TC-GW-078 통과 |
| IMP-GW-045 | `StrikeActivity` 비행 중 도달 예상 시각: `msg.HasField("time_to_impact_s")`일 때 `MunitionInFlight: {"TimeToImpact": xs:duration}` 싣기 (6.0a XSD 검증 통과) | `src/swarm_gateway/converters/ms.py` | DEC-124 | TC-GW-079 통과 |
| IMP-GW-046 | `ApplicableToIDs`(`MA_PackageSystemType`) 4분기 공통 해석(`resolve_applicable`): `ALL`(시나리오 알려진 아군 UAV 전체, 적·중립 제외), `PackageID`(`GroupAssignment` 수신 추적 멤버, 없으면 거부), `SystemID`(단일 엔티티), `NON`(무동작 수락 `NoOp`, 버스로 빈 대상 전송 금지). `RoutePlan`·`MissionPlan`·`Gateway`에 공통 적용 | `src/swarm_gateway/converters/base.py`, `converters/mp.py`, `entities.py`, `gateway.py` | DEC-128, CR-GW-009, DEC-118 | TC-GW-080, TC-GW-081 통과 |
| IMP-GW-047 | 외부 `MA_Task`·`MA_TaskPlan` 내부 캐시 및 무장·FPV 기반 확장: `ConvContext.tasks`/`task_plans`(`BoundedStore`), `CodeTable.resolve_store()` 역매핑(`--codes` 우선 + `StoreTypeVariant.Key` 폴백), `KnownEntities` `ENTITY_KIND_FPV` 지원(`stowed` 제외), `Gateway.handle_external()`의 `MA_Task`·`MA_TaskPlan` 공개 XSD 검증·캐시 저장(버스 미발행), `lacal_server_raw.yaml`·`runner.py` 구독 보완 | `src/swarm_gateway/converters/base.py`, `codes.py`, `entities.py`, `gateway.py`, `runner.py`, `config/lacal_server_raw.yaml` | DEC-129, DEC-139, CR-GW-007 | TC-GW-082~084 통과 |
| IMP-GW-048 | `TaskCommandConverter.from_uci` 확장: `TaskID`가 `ctx.tasks`에 있으면 저장된 `MA_Task`로 내부 `TaskCommand` 조립(`StrikeTaskType`: `EntityID`/`SystemID`→`target_id`, `PointTarget.Point.AbsolutePoint`→`aim_point`(rad→deg, `Altitude` 생략 시 `0.0 m`), `WeaponList`→`weapon_type`, `NoStrike` 거부, 미지원 선택지/제약 `_only` 거부; `PO` Track/SearchArea 지원). 캐시 미히트 시 기존 `hold`/`return_to_base` 폴백 유지로 `neg-strike` 회귀 보장 | `src/swarm_gateway/converters/c2.py` | DEC-129, DEC-139, CR-GW-007 | TC-GW-082 통과 |
| IMP-GW-049 | `MissionPlanConverter.from_uci` `SubPlans.TaskPlanID` 지원 확장: `ctx.task_plans`·`ctx.tasks`를 펼쳐 `MissionPlan.tasks`에 추가(`resolve_applicable` 재사용, `ForPlanningUseOnly`·미수신·버전 불일치·대상 불일치 거부) | `src/swarm_gateway/converters/mp.py` | DEC-129, DEC-139, CR-GW-007 | TC-GW-083 통과 |
| IMP-GW-050 | `task_from_uci` `EA_TaskType` 1:1 매핑 확장 및 `_parse_zone_target` 공통화: `MA_Task.TaskType.EA`(`RouteRequirements.ZoneConstraints.ZoneTarget` `Ellipse`/`Polygon` → `TaskCommand.jam.area`, `duration_s=0.0`, `Threats.SuppressAll=true`), 미지원 제약(`ProtectedAsset`·`SuppressionConstraints`·`OpZoneID` 등) `_only` 엄격 거부 | `src/swarm_gateway/converters/c2.py` | DEC-139, CR-GW-007 | TC-GW-085 통과 |
| IMP-GW-051 | Gateway 경계 표준 오류 보고 `MA_CommErrorReport` 발행: 외부 입력 거부(`handle_incoming`/`handle_xml`/`_handle_task_cache`/`handle_external`) 시 6.0a XSD 검증된 `MA_CommErrorReport`(`CommErrorReportID`, `SystemID`, ASCII `ErrorDetail`, 선택 `AssociatedMessage`)를 `swarm.c2`로 발행(봉투 모드 시 `MA_TxDataPayloadCommand` 래핑, 내부 버스 미발행). `GatewayConfig.emit_comm_error_report` 및 CLI `--no-comm-error-report` 토글, `lacal_server_raw.yaml` `declared.pub` 추가 | `src/swarm_gateway/gateway.py`, `__main__.py`, `config/lacal_server_raw.yaml` | DEC-140, OPN-086 | TC-GW-086 통과 |
| IMP-GW-052 | 이기종 LA-CAL 서버(`oms-da-cal`) 호환 프로파일: CLI `--lacal-profile default|oms-da-cal` 추가. `oms-da-cal` 선택 시 미지정 옵션에 `--envelope on`, `--inbound-topic <prefix>.c2.in`, `--lacal-admin none` 자동 적용(명시 인자 우선) | `src/swarm_gateway/__main__.py` | DEC-141, REQ-STD-001 | TC-GW-087 통과 |
| IMP-GW-053 | 상태·능력 `uci_also` 보고 보강: `StandardPositionReportConverter`(`PositionReport`), `FlightCapabilityStatusConverter`(`MA_FlightCapabilityStatus`), `SubsystemStatusConverter`(`SubsystemStatus`, 다중 `list[dict]` 반환 및 `RetainedReports`/`LatestValues` `SubsystemID.UUID`별 키 분리) | `src/swarm_gateway/converters/{position,vi}.py`, `gateway.py`, `retain.py`, `query.py`, `config/lacal_server_raw.yaml` | DEC-141, DEC-072 | TC-GW-088 통과 |
| IMP-GW-054 | 기체 측 DMS `DataPayloadTx` → `MA_TxDataPayloadCommand` 변환기: ASCII `MA_SystemNotification` XML XSD 검증·`EncodedPayload` hex 수록, `Gateway.outbound` 이중 봉투 래핑 방지 | `src/swarm_gateway/converters/{base,c2}.py`, `gateway.py`, `config/lacal_server_raw.yaml` | DEC-141, DEC-111 | TC-GW-089 통과 |
| IMP-GW-055 | Gateway RBAC 캐시·인가(`MA_OperatorRole`·`MA_Authorization`): `RbacPolicy`(`Precedence` 순 평가, `PackageAuthorization`/`ByRequirementExecution`/`ByPlanActivation`/`ByOperatorRequest`/`AuthorizedTime`), `GatewayConfig.rbac_enforce`/`--rbac-enforce`, 미인가 시 `rbac_denied` + `MA_CommErrorReport` 발행 | `src/swarm_gateway/rbac.py`, `gateway.py`, `runner.py`, `__main__.py`, `config/lacal_server_raw.yaml` | DEC-141, DEC-140 | TC-GW-090 통과 |
| IMP-GW-056 | 실행 중 합류 Gateway `O-54` 상태 복구: `Gateway.start()`에서 `sim/ctrl/agent_state` 조회(`AgentStateSnapshot`), GCS 필터링 및 `ApprovalRequest`·`TaskStatus` 중복 발행 방지(`wait_agent_state_query`) | `src/swarm_gateway/gateway.py` | DEC-141, OPN-095 | TC-GW-091 통과 |
| IMP-GW-057 | 시나리오 미수신 상태 첫 `rx` 시 온디맨드 `sim/ctrl/scenario` 1회 동기 조회(`_ensure_scenario_once`): Gateway가 Core보다 먼저 기동해 초기 조회가 만료된 뒤 `rx`가 구독보다 선착해도 `first_message` 벽시계 폴백(`O-53`)을 방지 | `src/swarm_gateway/gateway.py` | DEC-109, O-53, REQ-STD-001 | TC-GW-092 통과 |
| IMP-GW-058 | Gateway 비블로킹 RX 워커 큐(`O-31` 2차 원인 해소): `GatewayConfig.rx_worker: bool \| None = None`(`InMemoryBus` 외 자동 활성), `_on_sample`에서 `queue.Queue`에 즉시 적재 후 즉시 반환하고 전용 `"gateway-rx-worker"` 스레드가 FIFO 처리(`drain()`/`close()` 정합)해 Zenoh RX 콜백 스레드 점유·`Z_CONGESTION_CONTROL_BLOCK` 역압을 차단 | `src/swarm_gateway/gateway.py` | DEC-043, DEC-109, QA O-31 | TC-GW-093 통과 |
| IMP-GW-059 | A-GRA MA L1 듀얼 버스 연동(`--l1-bus`, Phase 2): `Gateway(..., l1_bus=None)`·`start_gateway`/`start_stomp_gateway(..., l1_bus=None)` 추가(`swarm/<gcs>/rx/**` 구독·`tx/**` 발행 및 `_rx_use_worker` 판정은 `l1_bus`, `sim/ctrl/scenario`·`sim/ctrl/agent_state`는 `bus` 유지), CLI `--l1-bus`/`--dds-*` 및 `cyclonedds` 미설치 시 Silent fallback 없는 `EXIT_NO_BACKEND`(1) 종료 | `src/swarm_gateway/gateway.py`, `runner.py`, `__main__.py` | DEC-142, DEC-068, REQ-NET-001, REQ-STD-001 | TC-GW-094, TC-QA-242 통과 |
| IMP-GW-060 | 임무 계획 변경 요청/상태 양방향 변환기(`MA_PlanModificationRequest`·`MA_PlanModificationRequestStatus`, 계약 0.29.0): `Converter.bidirectional`, `PlanModificationRequestConverter`(`to_uci`+`from_uci`, `ApplicabilityAdditions.ApplicableToID`·`SubPlansModification`·`ForPlanningUseOnly` 검증), `PlanModificationStatusConverter`(ActionRequest-2 `CommandStateGate` 터미널 불변식 연동), RBAC `_PLAN_UCIS` 및 `_notify_rejected` 확장, `lacal_server*.yaml` `swarm.mp` 양방향 흐름 선언 | `src/swarm_gateway/converters/{base,mp}.py`, `gateway.py`, `rbac.py`, `config/lacal_server*.yaml` | DEC-130, OPN-087, DEC-141 | TC-GW-095 통과 |
| IMP-GW-061 | C1 `부분` 5종 해소(`QueryDataRequest`·`QueryDataRequestStatus`·`MA_OperatorRole`·`MA_Authorization`·`MA_TxDataPayloadCommand` + `MA_PlanModificationRequest`/`Status`): `qa/conformance/analyze.py` `static_inputs` `extra_ucis`에 `query_ucis`·`rbac_cache_ucis` 편입 및 `c6_inputs` RBAC 캐시 집계·`EXT_TO_BUS` 보강, `qa/conformance/run.py` `exported.MA_TxDataPayloadCommand` 관측 연결, `qa/gw_ext_client.py` `swarm.mp` 구독 확장 및 `harness_run.py` RBAC·`SearchArea` DMS·`MA_PlanModificationRequest` 자극 시나리오 추가 | `../qa/conformance/{analyze,run,harness_run}.py`, `../qa/gw_ext_client.py` | DEC-130, DEC-141, DEC-093 | TC-GW-095, `qa/conformance/tests` 통과 |

## 시험 (TC)

| ID | 내용 | 위치 | 근거 | 결과 |
|---|---|---|---|---|
| TC-GW-001 | descriptor로 매핑 표 생성. STD uci_name 21종이 모두 XSD 전역 요소, EXT·SIM은 uci_name 없음 | `tests/test_mapping.py` | IMP-GW-002 | 통과 |
| TC-GW-002 | 변환기는 UCI 이름을 갖지 않고, 모든 변환기가 STD 항목에 대응, 표 출력 | `tests/test_mapping.py` | IMP-GW-002, IMP-GW-004 | 통과 |
| TC-GW-003 | 상태 13종(VI 4, C2 2, P2P 3, MS 4)이 rx → UCI XML → 별도 적재한 공개 XSD로 재검증 통과, 토픽 `swarm.<iface>`, 값 변환(도→rad, LOS, ID Label) | `tests/test_export.py` | IMP-GW-005~009 | 통과 |
| TC-GW-004 | EXT(Detection, PeerAlgorithmMessage, FormationCommand)는 내보내지 않음 | `tests/test_export.py` | DEC-014 | 통과 |
| TC-GW-005 | XSD 위반(위도 120°), 비유한 값, 깨진 봉투·payload는 거부·기록, 다음 메시지는 정상 발행 | `tests/test_export.py` | IMP-GW-009 | 통과 |
| TC-GW-006 | SIM 메시지·알 수 없는 msg_type 미발행, 수신 명령 종류 되돌림 없음 | `tests/test_export.py` | IMP-GW-009 | 통과 |
| TC-GW-007 | 외부 MA_TaskCommand(hold, return_to_base, 취소) → `swarm/gcs-01/tx/c2/TaskCommand`, dst·iface·msg_type·seq 확인 | `tests/test_import.py` | IMP-GW-010 | 통과 |
| TC-GW-008 | 필수 요소 누락·잘못된 열거값(XSD), 매핑 없는 메시지, 엔티티가 아닌 Capability 라벨, 미지원 작업 종류는 거부, 발행 없음 | `tests/test_import.py` | IMP-GW-010 | 통과 |
| TC-GW-009 | 구독은 `swarm/gcs-01/rx/**`와 `sim/ctrl/scenario`(D-35)뿐, `truth/**`·`onboard/**`·`link/**`·다른 엔티티 키 미수신, 발행은 `swarm/gcs-01/tx/c2/**`뿐, CLI가 `open_bus` 사용, `--no-multicast`가 멀티캐스트를 끔 | `tests/test_bus_scope.py` | DEC-068, DEC-026 | 통과 |
| TC-GW-010 | 프로세스 안 agra_lacal CAL Server와 왕복: 상태 13종을 외부 클라이언트가 수신(서버 XSD 검증 통과), EXT 미도달, 외부 MA_TaskCommand → tx/c2, 잘못된 외부 메시지는 서버가 거부 | `tests/test_roundtrip.py` | P6 완료 기준, DEC-068 | 통과 |
| TC-GW-011 | 서버가 거부한 PUB(허용되지 않은 토픽)는 `send_failed`로 세고 계속 동작 | `tests/test_roundtrip.py` | IMP-GW-011 | 통과 |
| TC-GW-012 | `uci_also`를 descriptor에서 읽음(NavigationReport·PeerStatus → `MA_PositionReport`), `by_uci`·표 출력, 변환기 결합은 descriptor 기준(TrackShare에는 붙지 않음) | `tests/test_position_report.py` | IMP-GW-015 | 통과 |
| TC-GW-013 | NavigationReport·PeerStatus 한 건 → uci_name과 `MA_PositionReport` 각각 발행, 같은 토픽(`swarm.vi`/`swarm.p2p`), 별도 적재한 공개 XSD 통과, 위치·속도·자세(yaw 90°)·불확도 값 확인. TC-GW-003·010도 uci_also 포함 15건으로 갱신 | `tests/test_position_report.py`, `test_export.py`, `test_roundtrip.py` | IMP-GW-014, IMP-GW-015 | 통과 |
| TC-GW-014 | 추가 UCI 실패(kinematics 없음, 위도 95° XSD 위반)는 그 메시지만 거부·기록하고 uci_name 메시지는 나감 | `tests/test_position_report.py` | IMP-GW-015 | 통과 |
| TC-GW-016 | Zenoh가 없을 때 기본 실행과 `--bus zenoh`는 `open_bus`를 부르지 않고 종료 코드 1, stderr에 `uv sync --extra zenoh`와 `--bus memory` 안내. Zenoh 없는 환경에서는 실제 프로세스로도 확인(Traceback·ready 없음) | `tests/test_cli.py` | IMP-GW-018 | 통과 (프로세스 시험은 Zenoh 설치 시 건너뜀) |
| TC-GW-017 | `--bus memory`는 Zenoh가 없어도 InMemoryBus로 뜨고 경고를 남긴다. 기본값은 `zenoh`, 그 밖의 값은 사용법 오류(종료 코드 2) | `tests/test_cli.py` | IMP-GW-018 | 통과 |
| TC-GW-018 | cp949 stdout의 실제 프로세스(`PYTHONUTF8=0`)에서 `--help`가 종료 코드 0으로 끝나고 한글이 그대로 나온다. 표현할 수 없는 문자도 오류 없이 `?`로 나온다 | `tests/test_cli.py` | IMP-GW-019 | 통과 |
| TC-GW-019 | 외부 승인 응답(APPROVED, REJECTED) → `tx/c2/ApprovalResponse`, `dst`=요청 기체. 모르는 요청은 `dst` 비움. rx의 `ApprovalResponse`는 되돌림 없음 | `tests/test_inbound_plans.py` | IMP-GW-020 | 통과 |
| TC-GW-020 | PENDING, CANCELED, 처리 중 상태는 거부, 발행 없음 | `tests/test_inbound_plans.py` | IMP-GW-020 | 통과 |
| TC-GW-021 | `MA_RoutePlan` → `tx/mp/RoutePlan`: `dst`·`entity_id`, 뒤섞인 배열의 연결 순서, 위치, 속력 | `tests/test_inbound_plans.py` | IMP-GW-021 | 통과 |
| TC-GW-022 | XSD는 통과하지만 표현할 수 없는 경로 계획 14종(계획 전용, Window, ALL·Package, 비엔티티, 비PRIMARY, 여러 경로, 순환, 끊김, Climb, AGL, 고도 없음, CAS) 거부·기록 | `tests/test_inbound_plans.py` | IMP-GW-021 | 통과 |
| TC-GW-023 | `MA_MissionPlan`의 경로 참조 → `tx/mp/MissionPlan`: 항로점 2개는 `route`, 1개는 `move_to`, `dst`와 위치 값 | `tests/test_inbound_plans.py` | IMP-GW-021 | 통과 |
| TC-GW-024 | 받지 못한 경로, 다른 기체 경로, TaskPlan 참조, 빈 계획, 계획 전용, 판 불일치 거부. 잘못된 XML(필수 누락, UUID 형식, 열거값) 3종 거부 | `tests/test_inbound_plans.py` | IMP-GW-021, IMP-GW-010 | 통과 |
| TC-GW-025 | `publisher` 채움(지정값, 기본 `gateway-0`), 잘못된 ID 거부, seq 키별 | `tests/test_inbound_plans.py` | IMP-GW-023 | 통과 |
| TC-GW-026 | 2단계 전 종류를 보내도 발행 키는 `tx/c2/**`, `tx/mp/**`뿐, 구독은 `rx/**` 하나, 그 밖의 L1 발행 시도는 예외 | `tests/test_inbound_plans.py` | IMP-GW-022 | 통과 |
| TC-GW-027 | 실제 CAL Server 왕복: 외부 승인 응답·`MA_RoutePlan`·`MA_MissionPlan` → `tx`, `publisher`, `dst`, 위치, 잘못된 메시지는 서버가 거부 | `tests/test_roundtrip.py` | IMP-GW-020~023 | 통과 |
| TC-GW-028 | 변화 보고만 보관(7차부터 `FlightCommandStatus` 제외 7종), 같은 키는 덮어쓰고 기체·payload·무장별로 따로 둠, 종료 상태(IMPACT, COMPLETED, CANCELLED, 표본의 REJECTED)는 지움, 검증 실패분은 두지 않음, 건수 상한 | `tests/test_late_join.py` | IMP-GW-024 | 통과 |
| TC-GW-029 | 그래프 이벤트 처리: 새 sub 간선마다 한 번, 몰린 구독 합침, 보관 값 없는 대상·pub 간선·알던 구독은 보내지 않음, 해제 뒤 재구독은 다시 보냄, `remote_updated`는 `GET /graph`로 비교, 기본 관리 주소 | `tests/test_late_join.py` | IMP-GW-025 | 통과 |
| TC-GW-030 | 실제 CAL Server: 보고 뒤에 구독한 외부 클라이언트가 `SystemStatus` 마지막 값(NOMINAL)과 `MA_FlightCapability`를 받음, 새 구독이 없으면 다시 보내지 않음, 주기 재송신 없음. `admin_url=None`이면 끔, 관리 포트가 없어도 1단계는 동작, CLI `--lacal-admin` | `tests/test_late_join.py` | IMP-GW-025 | 통과 |
| TC-GW-031 | DEC-088 4종 × 값 변형 2개가 Agent 모양 봉투로 와서 별도 적재한 공개 XSD 통과, `swarm.<iface>`로 발행, 내용(요청·작업 ID와 응답 대상 기억, 지도자 유무, 위치·속도·연결 표적·환경, 스테이션별 잔량), 브로드캐스트 dst, 다른 GCS rx는 받지 않음 | `tests/test_reports_088.py` | IMP-GW-026 | 통과 |
| TC-GW-032 | 실제 CAL Server: 4종 변형 8건이 외부 구독자에게 도달(서버 XSD 검증 통과) | `tests/test_reports_088.py` | IMP-GW-026 | 통과 |
| TC-GW-033 | 모든 `CommandState`·`StrikeState` 값의 외부 표현이 공개 XSD enum 안, FlightCommandStatus EXECUTING·COMPLETED → ACCEPTED, TaskStatus는 EXECUTING·COMPLETED 그대로, 내보낸 XML을 다시 읽으면 같은 JSON(표준 밖 필드 없음) | `tests/test_reports_088.py` | IMP-GW-027 | 통과 |
| TC-GW-035 | 시나리오·수신 보고에 없는 `uav-999`를 가리키는 `MA_TaskCommand`(단독·알려진 기체와 섞임)·`MA_RoutePlan`·`MA_MissionPlan`은 거부 기록, 버스 발행 0. 시나리오만·수신 보고만으로 알려짐, 시나리오가 바뀌면 보고 목록 비움, UAV가 아닌 엔티티·GCS 자신은 대상 아님, 못 읽는 시나리오는 무시(`bad_scenario`) | `tests/test_qa29.py` | IMP-GW-029 | 통과 |
| TC-GW-036 | 거부한 작업 명령은 `MA_TaskStatus`(`DROPPED`, 대상 `uav-999`, 사유)로 외부에 알림(공개 XSD 통과). 실제 CAL Server: 외부 `external_c2`가 `uav-999` 명령을 PUB하면 tx 발행 없이 `MA_TaskStatus`(`DROPPED`)를 받음 | `tests/test_qa29.py` | IMP-GW-029 | 통과 |
| TC-GW-037 | 가짜 벽시계로 40 s·259 s 정지와 10배속을 넣어도 `MA_NavigationReport`·`MA_PositionReport`의 모든 시각(머리, Position·DomainVelocity·Orientation)에서 (Timestamp − 모의 시각)이 하나. `--sim-epoch`면 정확한 값, `MA_Entity` 머리는 보고 모의 시각·운동·식별 시각은 관측 모의 시각. `SimClock` 기준 고정, CLI `--sim-epoch` 해석(시간대 없으면 거부) | `tests/test_qa29.py` | IMP-GW-030 | 통과 |
| TC-GW-038 | `external_c2` `declared.sub` = Gateway가 외부로 내는 흐름(매핑 15 + 조회 응답 `QueryDataRequestStatus@swarm.c2`) = `swarm_gateway` `declared.pub`, 각 UCI 메시지가 README 교환 표에 있음. 11차부터 봉투 끔 설정 `lacal_server_raw.yaml` 기준(봉투 설정은 TC-GW-056) | `tests/test_qa29.py` | IMP-GW-031 | 통과 |
| TC-GW-039 | 내부 ACCEPTED→EXECUTING→COMPLETED·CANCELLED·FAILED, REJECTED→EXECUTING, 첫 CANCELLED(→ACCEPTED), RECEIVED 반복→ACCEPTED→COMPLETED, 첫 보고 EXECUTING, ACCEPTED 반복이 외부로 끝 상태 한 번(docs/44 C5 '명령 상태' 규칙 통과). ID·기체별 분리, `MA_TaskStatus`는 상태 기계 밖 | `tests/test_command_state.py` | IMP-GW-032 | 통과 |
| TC-GW-040 | 게이트 단위 규칙(RECEIVED 반복, 끝 상태 뒤 거부, 명령 상태가 아닌 메시지, 상한). 재기동한 Gateway는 끝난 ID의 다음 보고를 한 번 내고 그 뒤 막음 | `tests/test_command_state.py` | IMP-GW-032 | 통과 |
| TC-GW-041 | `MA_FlightCommandStatus`는 늦게 붙은 구독자 전달 대상이 아님 | `tests/test_command_state.py`, `tests/test_late_join.py` | IMP-GW-032, IMP-GW-024 | 통과 |
| TC-GW-042 | 우선순위: 시나리오 기준 시각을 씀(`epoch_set`), `--sim-epoch`가 시나리오 값보다 우선, 시나리오 값 0이면 첫 메시지 벽시계 기준과 경고 로그 | `tests/test_epoch.py` | IMP-GW-033 | 통과 |
| TC-GW-043 | 첫 메시지 기준 뒤 시나리오 값이 오면 바꾸고 경고(`epoch_changed`), 그 뒤 (Timestamp − 모의 시각) 일정. 같은 값 재발행은 그대로, 새 시나리오 다른 값은 다시 정함, 0은 그대로. `SimClock` 단위 규칙, proto 필드 번호 | `tests/test_epoch.py` | IMP-GW-033 | 통과 |
| TC-GW-044 | `PreReadyInbox`: 준비 전 버스 발행 없음, 받은 순서 유지, 상한 넘으면 오래된 것부터 버림, 처리 뒤 바로 처리. 기다리는 동안 온 수신 보고로 알려진 기체가 되어 발행, 보고·시나리오가 없으면 D-35대로 거부 | `tests/test_pre_ready.py` | IMP-GW-034 | 통과 |
| TC-GW-045 | 실제 CAL Server: SUB 뒤 XSD 적재(1 s로 흉내) 동안 외부가 PUB한 명령 4건이 준비·settle 뒤 순서대로 tx로 나감, SUB 완료 < 1 s ≤ 준비, 준비 뒤 명령은 바로 | `tests/test_pre_ready.py` | IMP-GW-034 | 통과 |
| TC-GW-046 | XSD 없이 정한 준비 전 SUB 목록 = XSD를 적재한 Gateway의 수신 목록(4종) | `tests/test_pre_ready.py` | IMP-GW-034 | 통과 |
| TC-GW-047 | Core 발행을 놓친 뒤 시작: 구독을 연 다음 조회 한 번으로 시나리오를 받아 알려진 기체·기준 시각(`epoch_set`)을 정함. 구독이 조회보다 먼저 | `tests/test_scenario_query.py` | IMP-GW-035 | 통과 |
| TC-GW-048 | 조회로 받은 뒤 같은 시나리오 재발행 3번·재조회: `scenario_duplicate`만 늘고 보고 목록·기준 시각 그대로(`epoch_changed` 0). 다른 시나리오(재적재)는 보고 목록을 비우고 기준 시각을 바꿈 | `tests/test_scenario_query.py` | IMP-GW-035, IMP-GW-029, IMP-GW-033 | 통과 |
| TC-GW-049 | 응답자 없음: 설정한 시간 초과로 다시 조회하고 두 번째 조회 중 발행으로 받으면 세 번째는 하지 않음. 끝까지 없으면 횟수만큼 뒤 경고·`scenario_query_none`, 그 뒤 발행으로 받음. 조회 끔(0), 간격 대기 중 `close`로 바로 끝남, 조회 예외에도 구독 동작 | `tests/test_scenario_query.py` | IMP-GW-035 | 통과 |
| TC-GW-050 | 알려진 기체 확인(IMP-GW-029)이 조회로 받은 목록을 씀: 보고 없이 조회 목록의 기체 명령은 발행, 목록 밖 UAV·비UAV는 거부 | `tests/test_scenario_query.py` | IMP-GW-035, IMP-GW-029 | 통과 |
| TC-GW-051 | 첫 메시지 기준 뒤 조회로 시나리오가 오면 전환하고 경고 로그 한 줄에 `by query`, 앞 기준 경과(0.515 s), 마지막 모의 시각을 남김. `--sim-epoch`는 조회한 시나리오 값보다 우선 | `tests/test_scenario_query.py` | IMP-GW-035, IMP-GW-033 | 통과 |
| TC-GW-052 | 송신 봉투: 토픽 그대로, MessageType·NEW·Priority·DestinationRouting·SpecificDestinationID, EncodedPayload 대문자 hex·XML 선언·ASCII, 내부 머리 복사, 매번 새 CommandID, 봉투·내부 XSD 통과, MessageData 순서, XML UUID 32자 hex, XSD 860개 이름 모두 MessageTypeEnum 대응 | `tests/test_envelope.py` | IMP-GW-036 | 통과 |
| TC-GW-053 | 수신 봉투: 목적지 없음·우리 UUID·여러 UUID 중 우리 것이면 tx 발행(C2·MP), 다른 UUID만이면 무시(거부 아님), MessageType 불일치·비ASCII·내부 XSD 위반·hex 아님은 거부, 봉투 켜면 봉투 없는 메시지 거부, D-35 거부 통지도 봉투 | `tests/test_envelope.py` | IMP-GW-036 | 통과 |
| TC-GW-054 | 봉투 켜면 비ASCII 자유 문장(거부 사유)을 ASCII로 바꿔 내고 `envelope_ascii_replaced`를 셈 | `tests/test_envelope.py` | IMP-GW-036 | 통과 |
| TC-GW-055 | 실제 CAL Server: 외부가 `MA_RxDataPayload`로 보낸 명령이 tx로 나가고, 외부는 `MA_TxDataPayloadCommand`(vi·c2)로 NavigationReport·PositionReport·TaskStatus를 받아 풂. 다른 목적지 봉투는 무시 | `tests/test_envelope.py` | IMP-GW-036 | 통과 |
| TC-GW-056 | 늦게 붙은 구독자 대상에 `MA_TxDataPayloadCommand@<토픽>`이 들어감, CAL Server 설정 두 벌의 declared가 각 모드의 실제 흐름과 같음, CLI 기본값 | `tests/test_envelope.py` | IMP-GW-036, IMP-GW-026 | 통과 |
| TC-GW-057 | STOMP 프레임 부호화·해석(머리 이스케이프, content-length로 NUL 포함 본문, 심장 박동 줄 건너뜀, CONNECT 머리 이스케이프 안 함), 가짜 브로커로 CONNECT(1.2, 0,0)·SUBSCRIBE·SEND·MESSAGE | `tests/test_stomp.py` | IMP-GW-037 | 통과 |
| TC-GW-058 | 봉투 켬: 구독 `/topic/MA_RxDataPayload`·신호 2개, 우리 UUID 봉투는 tx 발행, 다른 목적지는 무시, XML 아님은 거부. XSD 적재 중 온 봉투는 쌓았다가 처리, 그때 온 신호도 응답 | `tests/test_stomp.py` | IMP-GW-037 | 통과 |
| TC-GW-059 | 송신 `/topic/MA_TxDataPayloadCommand` XML이 XSD 통과, UUID 모두 32자 hex, SystemID = 플랫폼 UUID, 내부 SchemaVersion. 봉투 끄면 `/topic/MA_TaskCommand` 구독·`/topic/MA_TaskStatus` 송신 | `tests/test_stomp.py` | IMP-GW-037 | 통과 |
| TC-GW-060 | 시작·정지 신호 → `TestHarness_SignalAck` `ServiceConfigurationChangeRequestStatus`(XSD 통과, RequestID 그대로, COMPLETED·CANCELED), 읽을 수 없는 신호에도 응답 | `tests/test_stomp.py` | IMP-GW-037 | 통과 |
| TC-GW-061 | `--schema-version 005.0a.ASK`: MA_NavigationReport·MA_Entity 안 냄(`excluded.*`), 머리 SchemaVersion 005.0a.ASK. CLI 기본값·`--exclude none`·`--system-uuid` 32자 hex 입력·uuid5 기본 | `tests/test_stomp.py` | IMP-GW-037 | 통과 |
| TC-GW-062 | 조회에 기체별 최신 값으로 답함(같은 기체 두 보고는 나중 것, 다른 기체는 따로), PROCESSING → COMPLETED, RequestID 그대로, 상태 XSD 통과, 버스로 넘기지 않음. 종류 비우면 전부, 값 없으면 Result 없이 COMPLETED, QueryResultLimit, 다른 SystemID도 결과 있음(IMP-GW-039부터) | `tests/test_query.py` | IMP-GW-038 | 통과 |
| TC-GW-063 | 거부: 내보내지 않는 종류(WEATHER, 받는 명령 MA_TASK_COMMAND, 5.0a 제외 MA_NAVIGATION_REPORT)는 CAPABILITY_UNAVAILABLE, 조건식·QueryIdentifiersOnly는 INVALID_INPUT_PARAMETER와 설명, ResultsInNative의 모르는 종류는 CAPABILITY_UNAVAILABLE. RequestID 없는 요청은 거부(IMP-GW-039부터 원형 배달·쪽 나눔은 거부하지 않음, CANCEL은 TC-GW-069) | `tests/test_query.py` | IMP-GW-038 | 통과 |
| TC-GW-064 | 봉투: `MA_RxDataPayload` 안 조회 → `MA_TxDataPayloadCommand`(QUERY_DATA_REQUEST_STATUS) 두 건, 봉투·내부 XSD 통과 | `tests/test_query.py` | IMP-GW-038, IMP-GW-036 | 통과 |
| TC-GW-065 | 가짜 STOMP 브로커: 봉투 조회 → `/topic/MA_TxDataPayloadCommand`에 PROCESSING·COMPLETED, 봉투 끄면 `/topic/QueryDataRequest` 구독·`/topic/QueryDataRequestStatus` 두 건 | `tests/test_query.py` | IMP-GW-038, IMP-GW-037 | 통과 |
| TC-GW-066 | 거부(모르는 종류·받는 명령·5.0a 제외·조건식·QueryIdentifiersOnly)는 REJECTED 하나만, PROCESSING 없음 | `tests/test_query.py` | IMP-GW-039 | 통과 |
| TC-GW-067 | `ResultsPerPage=2`·결과 3: PROCESSING → COMPLETED(1/2, 2건) → COMPLETED(2/2, 1건), 쪽마다 XSD 통과. 한 쪽에 들어가면 `QueryPagination` 없음 | `tests/test_query.py` | IMP-GW-039 | 통과 |
| TC-GW-068 | `ResultsInNative`(SYSTEM_STATUS): PROCESSING → 원형 SystemStatus(처음 내보낸 것과 같은 토픽·내용) → COMPLETED(Result에는 나머지 MA_TaskStatus만), `query_native` | `tests/test_query.py` | IMP-GW-039 | 통과 |
| TC-GW-069 | CANCEL: 받은 적 없는 RequestID → REJECTED UNKNOWN_ID 하나(RequestID 그대로). 끝난 조회 → COMPLETED 하나(결과 없음), 거부한 조회 → REJECTED 하나. UPDATE는 PROCESSING·COMPLETED. 모든 상태 XSD 통과 | `tests/test_query.py` | IMP-GW-039 | 통과 |
| TC-GW-070 | 번호표 없음(기본·예시 파일): StoreLoadoutConfiguration은 무장마다 Mnemonic만, MA_Entity Identity는 Standard·Environment·IdentityTimestamp만. 예시 파일은 빈 표이고 출력이 기본과 같음. XSD 통과, 다시 읽으면 같은 값 | `tests/test_codes.py` | IMP-GW-040 | 통과 |
| TC-GW-071 | 번호표(시험 값): 번호 있는 무장에 잔량만큼 Hardpoint(Location 1..N, Mission.StoreType 번호·StoreCategory·Mnemonic). 잔량 0·번호표에 없는 종류는 Hardpoint 없음, Mnemonic 그대로. XSD 통과, 다시 읽으면 같은 값 | `tests/test_codes.py` | IMP-GW-040 | 통과 |
| TC-GW-072 | 번호표(시험 값): FPV·MISSILE 트랙에 Identity.Platform(PlatformType, 기본 PlatformTypeCategory=Environment, ThreatType, Confidence 100), 번호표에 없는 UAV는 없음, ThreatType 생략 가능. StandardIdentity UNKNOWN 그대로. XSD 통과, 다시 읽으면 같은 값 | `tests/test_codes.py` | IMP-GW-040 | 통과 |
| TC-GW-073 | 번호표 읽기: YAML 적재·종류 이름 대문자화, 번호 범위(0..2^32−1, 정수만)·필수 키·모르는 키 거부, XSD에 없는 StoreCategory·Environment·Threat 값 거부, CLI `--codes`·기본 빈 표 | `tests/test_codes.py` | IMP-GW-040 | 통과 |
| TC-GW-034 | `lacal_server_raw.yaml`(11차 전 `lacal_server.yaml`)의 `swarm_gateway` `declared.pub`·`sub`이 Gateway의 실제 PUB·SUB와 같음(`MA_PositionReport` 포함), `external_c2` pub = Gateway 수신. 11차부터 조회 흐름(`QueryDataRequest`·`Status@swarm.c2`) 포함 | `tests/test_reports_088.py` | IMP-GW-028 | 통과 |
| TC-GW-015 | 실제 CAL Server 접속에서 로그 순서: connected → SUB → receiving → XSD → ready (9차부터 SUB가 XSD 앞) | `tests/test_roundtrip.py` | IMP-GW-017 | 통과 |
| TC-GW-074 | P2P Raft 3종(`RaftVoteRequest`→`MA_RaftVoteRequest`, `RaftVoteResponse`→`MA_RaftVoteRequestStatus`, `RaftAppendEntries`→`MA_RaftAppendEntriesRequest`): 선택 로그 필드, `RequestProcessingState` 6종, 6.0a XSD 별도 적재 재검증 및 XML↔JSON 왕복, 빈 `request_id` 거부 | `tests/test_v025_converters.py` | IMP-GW-041 | 통과 |
| TC-GW-075 | `GroupAssignment` ⇄ `MA_PackageManagementCommand`: `ChangeType` 5종(+UNSPECIFIED→FORM_NEW) 양방향 변환, `SystemID(1..∞)` 비공백 검증, 미지 기체 거부 및 `MA_PackageManagementCommandStatus(REJECTED)` 통지, XSD 실검증 | `tests/test_v025_converters.py` | IMP-GW-042 | 통과 |
| TC-GW-076 | `GroupAssignmentStatus` → `MA_PackageManagementCommandStatus`: XSD 실검증 및 `CommandStateGate`(RECEIVED 반복·끝 상태 뒤 보고 스킵) 확인 | `tests/test_v025_converters.py` | IMP-GW-042, IMP-GW-032 | 통과 |
| TC-GW-077 | `WeaponEngagementZone` → `MA_WEZ`: 6종 사거리 배열·`TimeToRelease` XSD 실검증, `request_id` 생략 시 `wez_id`+`payload_id` 결정론적 UUIDv5, 빈 사거리·음수 시각 거부 | `tests/test_v025_converters.py` | IMP-GW-043 | 통과 |
| TC-GW-078 | `SystemNotification` → `MA_SystemNotification`: `NotificationKind` ↔ `NotificationPerspectiveEnum` 1:1 XSD 열거 일치, 심각도 4종, `SystemSubjectIDs`·`AppliesTo`, 비ASCII→ASCII `NotificationNarrative` XSD 실검증 | `tests/test_v025_converters.py` | IMP-GW-044 | 통과 |
| TC-GW-079 | `StrikeActivity`: `time_to_impact_s` 미설정 시 `MunitionInFlight` 없음, 설정 시 `MunitionInFlight.TimeToImpact`(`PT12.5S`, `PT0S`) 6.0a XSD 실검증 | `tests/test_v025_converters.py` | IMP-GW-045 | 통과 |
| TC-GW-080 | `ApplicableToIDs` `ALL`·`PackageID`·`SystemID`: `ALL`은 시나리오 아군 UAV만 확장(적·표적 제외), `PackageID`는 `GroupAssignment`(`FORM_NEW`/`JOIN`/`LEAVE`) 수명 주기 추적(미추적·빈 그룹 거부), `MA_RoutePlan`·`MA_MissionPlan` XSD 실검증 | `tests/test_v025_converters.py` | IMP-GW-046 | 통과 |
| TC-GW-081 | `ApplicableToIDs` `NON`: `MA_RoutePlan`·`MA_MissionPlan` 무동작 수락(`status="noop"`, `ext_noop`, `ext_rejected=0`, 버스 발행 0건) | `tests/test_v025_converters.py` | IMP-GW-046 | 통과 |
| TC-GW-082 | 외부 `MA_Task`(Strike: `EntityID`/`SystemID`/`PointTarget`·고도 생략/`WeaponList` `--codes` 역매핑 및 `StoreTypeVariant.Key` 폴백/`NoStrike` 거부/미지원 선택지·제약 거부, `PO` Track/SearchArea) → `MA_TaskCommand` → `TaskCommand` 변환 및 6.0a XSD 실검증, `MA_Task` 없는 `neg-strike` 기존 거부 회귀 확인 | `tests/test_external_strike.py` | IMP-GW-047, IMP-GW-048 | 통과 |
| TC-GW-083 | 외부 `MA_TaskPlan` + `MA_MissionPlan(SubPlans.TaskPlanID, RoutePlanID+TaskPlanID 혼합, ALL, ForPlanningUseOnly·미수신 Task 거부)` → `MissionPlan.tasks` 변환 및 6.0a XSD 실검증 | `tests/test_external_strike.py` | IMP-GW-047, IMP-GW-049 | 통과 |
| TC-GW-084 | `CodeTable.resolve_store` 역매핑(`--codes` 우선 + `StoreTypeVariant.Key` 폴백), `KnownEntities` `ENTITY_KIND_FPV` 지원 및 `stowed` 제외, `lacal_server_raw.yaml` `MA_Task`/`MA_TaskPlan` 흐름 선언 일치 | `tests/test_external_strike.py`, `tests/test_reports_088.py`, `tests/test_envelope.py` | IMP-GW-047 | 통과 |
| TC-GW-085 | 외부 `MA_Task`(`EA_TaskType` `Ellipse`·`Polygon` `ZoneTarget`) → `MA_TaskCommand` → `TaskCommand(jam)` 변환 및 6.0a XSD 실검증, 미지원 제약(`SuppressAll=False`, `ProtectedAsset`, `OpZoneID`) 엄격 거부 | `tests/test_external_strike.py` | IMP-GW-050 | 통과 |
| TC-GW-086 | 외부 입력 거부(`MA_RoutePlan`·`MA_Task`·`MA_TaskCommand`·`MA_RxDataPayload`·미지원 메시지) 시 `MA_CommErrorReport` 발행(봉투·비봉투) 및 6.0a XSD 실검증, 내부 버스 미유출, `emit_comm_error_report=False` 및 `--no-comm-error-report` 토글 OFF 검증 | `tests/test_comm_error_report.py` | IMP-GW-051 | 통과 |
| TC-GW-087 | `--lacal-profile default|oms-da-cal` 자동 기본값(`envelope=on`, `inbound_topic=<prefix>.c2.in`, `lacal_admin=none`) 적용 및 명시적 CLI 인자 우선 | `tests/test_contract_028.py` | IMP-GW-052 | 통과 |
| TC-GW-088 | `PositionReport`·`MA_FlightCapabilityStatus`·`SubsystemStatus`(다중) `uci_also` 6.0a XSD 검증 및 `RetainedReports`/`LatestValues` `SubsystemID.UUID`별 분리 유지 | `tests/test_contract_028.py` | IMP-GW-053 | 통과 |
| TC-GW-089 | 기체 측 DMS `DataPayloadTx` → `MA_TxDataPayloadCommand` 변환·내부 `MA_SystemNotification` 6.0a XSD 검증·이중 봉투 래핑 방지 | `tests/test_contract_028.py` | IMP-GW-054 | 통과 |
| TC-GW-090 | RBAC `MA_OperatorRole`·`MA_Authorization` 캐시 및 `--rbac-enforce` 인가/거부(`rbac_denied` + `MA_CommErrorReport`), `Precedence`·시간창 평가 | `tests/test_contract_028.py` | IMP-GW-055 | 통과 |
| TC-GW-091 | late-join Gateway `sim/ctrl/agent_state` 조회 스냅샷 복구(GCS 필터링, `ApprovalRequest`·`TaskStatus` 중복 발행 방지) | `tests/test_contract_028.py` | IMP-GW-056 | 통과 |
| TC-GW-092 | Gateway 선기동 후 초기 시나리오 조회 만료 상태에서 첫 `rx` 도착 시 `_ensure_scenario_once()` 온디맨드 조회로 `epoch_changed == 0` 유지(InMemory + Zenoh 두 세션 콜백 스레드 비데드락 검증) | `tests/test_scenario_query.py` | IMP-GW-057 | 통과 |
| TC-GW-093 | `rx_worker=True` 환경에서 느린 `bus.get`·XSD 변환 중 `_on_sample()` 즉시 복귀(비블로킹), FIFO 처리 순서 보존, `drain()` 완료 보장 및 `close()` 스레드 정상 종료 검증 | `tests/test_scenario_query.py` | IMP-GW-058 | 통과 |
| TC-GW-094 | `Gateway` 듀얼 버스(`sim_bus`/`l1_bus`) 격리(`sim/ctrl/scenario` `sim_bus` 조회·구독, `swarm/<gcs>/{rx,tx}/**` `l1_bus` 전용) 및 `cyclonedds` 미설치 시 CLI `--l1-bus dds` `EXIT_NO_BACKEND`(1) 종료 검증 | `tests/test_dual_bus.py` | IMP-GW-059, DEC-142 | 통과 |
| TC-GW-095 | `MA_PlanModificationRequest` 양방향(`AUTO_RETARGET`/`OPERATOR`, GCS 에코 루프 방지, `ForPlanningUseOnly`·미지 기체·대상 누락 거부) 및 `MA_PlanModificationRequestStatus` 6.0a XSD 독립 재검증·`CommandStateGate` ActionRequest-2 터미널 불변식 검증 | `tests/test_plan_modification.py` | IMP-GW-060, DEC-130 | 통과 |

시험 결과: `pytest gateway/tests -q` → 225 passed, 1 skipped (2026-12-03, C-2D 계약 0.25.0 IMP-GW-041~046, Windows 11, Python 3.12, 루트 `uv` 워크스페이스 Zenoh 설치 환경), `pytest qa/conformance/tests -q` → 136 passed (DEC-130 C5 터미널 불변식 포함). 앞 기록: `cd gateway && uv run pytest` → 203 passed (2026-11-24, 무장·탑재·트랙 분류 IMP-GW-040, Windows 11, Python 3.12, 계약 0.24.0, Zenoh 미설치 환경). 11차 후속 조회 6.0a 정합은 196 passed (2026-11-24, Windows 11, Python 3.12, 계약 0.24.0, Zenoh 미설치 환경). 11차 조회 단계는 193 passed (2026-11-24, Windows 11, Python 3.12, 계약 0.24.0, Zenoh 미설치 환경). 11차 STOMP 단계는 182 passed (2026-11-24, Windows 11, Python 3.12, 계약 0.24.0, Zenoh 미설치 환경). 11차 봉투 단계는 173 passed (2026-11-24, Windows 11, Python 3.12, 계약 0.24.0, Zenoh 미설치 환경). 10차는 152 passed (2026-11-24, Windows 11, Python 3.12, 계약 0.24.0, Zenoh 미설치 환경. Zenoh 버스 조회는 시험하지 않음). 9차는 142 passed (2026-11-22, Windows 11, Python 3.12, 계약 0.20.0, Zenoh 미설치 환경). 8차는 137 passed (2026-11-20, Windows 11, Python 3.12, 계약 0.20.0, Zenoh 미설치 환경). 7차는 131 passed (2026-11-19, Windows 11, Python 3.12, 계약 0.19.0, Zenoh 미설치 환경). 6차는 117 passed (2026-11-18, Windows 11, Python 3.12, 계약 0.19.0, Zenoh 미설치 환경). 5차는 106 passed (2026-11-16, Windows 11, Python 3.12, 계약 0.19.0, Zenoh 미설치 환경). 4차는 85 passed(`--extra zenoh` 환경 84 passed, 1 skipped). 3차는 51 passed. 2차는 43 passed (2026-11-08), 1차는 35 passed (2026-11-07).

## 매핑 표 (descriptor에서 생성, `MappingTable.markdown()`)

`uci_also`: `NavigationReport`, `PeerStatus` → `MA_PositionReport` (DEC-072, 같은 토픽으로 발행).

| 내부 메시지 | UCI 메시지 | 구분 | L1 | Gateway |
|---|---|---|---|---|
| `ApprovalRequest` | `MA_ApprovalRequest` | STD | c2 | 발행 |
| `TaskCommand` | `MA_TaskCommand` | STD | c2 | 수신 |
| `ApprovalResponse` | `MA_ApprovalRequestStatus` | STD | c2 | 수신 (DEC-075) |
| `GroupAssignment` | `MA_PackageManagementCommand` | STD | c2 | 양방향/수신 (DEC-118) |
| `GroupAssignmentStatus` | `MA_PackageManagementCommandStatus` | STD | c2 | 발행 (DEC-118) |
| `SystemNotification` | `MA_SystemNotification` | STD | c2 | 발행 (DEC-122) |
| `TaskStatus` | `MA_TaskStatus` | STD | c2 | 발행 |
| `EngagementCriteria` | `MA_EngagementCriteria` | STD | mp | 변환기 없음 |
| `MissionPlan` | `MA_MissionPlan` | STD | mp | 수신 (DEC-076, DEC-128) |
| `RoutePlan` | `MA_RoutePlan` | STD | mp | 수신 (DEC-076, DEC-128) |
| `JammerActivity` | `EA_Activity` | STD | ms | 발행 |
| `JammerCommand` | `EA_Command` | STD | ms | 변환기 없음 (GCS rx에 오지 않음) |
| `SensorActivity` | `PO_Activity` | STD | ms | 발행 |
| `SensorCommand` | `PO_Command` | STD | ms | 변환기 없음 (GCS rx에 오지 않음) |
| `StoreLoadout` | `StoreLoadoutConfiguration` | STD | ms | 발행 |
| `StrikeActivity` | `StrikeActivity` | STD | ms | 발행 (DEC-124 `MunitionInFlight`) |
| `StrikeCommand` | `StrikeCommand` | STD | ms | 변환기 없음 (GCS rx에 오지 않음) |
| `WeaponEngagementZone` | `MA_WEZ` | STD | ms | 발행 (DEC-119) |
| `LeaderUpdate` | `MA_LeaderUpdateRequest` | STD | p2p | 발행 |
| `PeerStatus` | `MA_PackagePartnerStatusReport` + `MA_PositionReport` | STD | p2p | 발행 |
| `RaftVoteRequest` | `MA_RaftVoteRequest` | STD | p2p | 발행 (DEC-115) |
| `RaftVoteResponse` | `MA_RaftVoteRequestStatus` | STD | p2p | 발행 (DEC-115) |
| `RaftAppendEntries` | `MA_RaftAppendEntriesRequest` | STD | p2p | 발행 (DEC-115) |
| `TrackShare` | `MA_Entity` | STD | p2p | 발행 |
| `FlightCapability` | `MA_FlightCapability` | STD | vi | 발행 |
| `FlightCommand` | `MA_FlightCommand` | STD | vi | 변환기 없음 (MA→FA, GCS rx에 오지 않음) |
| `FlightCommandStatus` | `MA_FlightCommandStatus` | STD | vi | 발행 |
| `NavigationReport` | `MA_NavigationReport` + `MA_PositionReport` | STD | vi | 발행 |
| `SystemStatus` | `SystemStatus` | STD | vi | 발행 |
| `FormationCommand` | — | EXT | c2 | 내보내지 않음 |
| `GcsHeartbeat` | — | EXT | c2 | 내보내지 않음 |
| `Detection` | — | EXT | ms | 내보내지 않음 |
| `PeerAlgorithmMessage` | — | EXT | p2p | 내보내지 않음 |
| SIM 13종 (`LinkEnvelope`, `TruthFrame` 등) | — | SIM | — | 내보내지 않음 |

## 변환에서 빠지는 정보

공개 XSD의 대응 메시지에 자리가 없어 싣지 않는 값이다. 계약 변경 요청과 함께 본다.

| 내부 메시지 | 빠지는 값 | 사유 |
|---|---|---|
| `NavigationReport` | 각속도(`angular_rate_frd_rps`) | 위치·속도·자세·불확도는 `MA_PositionReport`로 나간다(DEC-072). 기체축 각속도는 OrientationRate(오일러각 변화율)로 바꿔야 해서 싣지 않았다 |
| `PeerStatus` | `current_task_id`, `energy_frac`, 각속도 | 위치·속도·자세는 `MA_PositionReport`로 나간다(DEC-072). 나머지는 대응 필드가 없다 |
| `SystemStatus` | `energy_frac`, 하위 시스템별 health | SubsystemID 목록만 싣는다 |
| `TaskStatus` | `progress` | `MA_TaskStatus`에 진행률 필드가 없다 |
| `ApprovalRequest` | `target_id`, `description` | 승인 항목은 TaskID로만 참조한다 |
| `JammerActivity` | `zone`(원 영역) | EA_Activity 공개 필드에서 대응 위치를 정하지 못했다 |
| `TrackShare` | 진영(side) | `TrackShare`에 진영 필드가 없어 StandardIdentity는 UNKNOWN |

## 계약 변경 요청

| ID | 대상 | 요청 | 사유 |
|---|---|---|---|
| ~~CR-GW-001~~ | 해소: DEC-072 (계약 0.14.0) | — | — |
| ~~CR-GW-002~~ | 해소: DEC-075 (계약 0.15.0), IMP-GW-020 | — | — |
| ~~CR-GW-003~~ | 해소: DEC-076 (계약 0.15.0), IMP-GW-021. 경로로 표현되지 않는 작업은 CR-GW-007 | — | — |
| ~~CR-GW-005~~ | 해소: DEC-077 (계약 0.15.0), IMP-GW-023 | — | — |
| ~~CR-GW-007~~ | 해소: DEC-129·DEC-139, IMP-GW-047~050 (`MA_Task`·`MA_TaskPlan` 캐시 + `MA_TaskCommand(strike/PO/EA)`·`MA_MissionPlan(TaskPlanID)` 변환) | — | — |
| ~~CR-GW-008~~ | 해소: IMP-AGT-034 (`TC-AGT-075~081`, `algorithms/src/swarm_algorithms/common.py` `PlanWatcher`·`TaskTracker.update`, `formation.py` 실행 중 새 `plan_id` `MissionPlan` 교체 반영, `docs/42_user/09_gateway.md` §9.6) | — | — |
| ~~CR-GW-009~~ | 해소: DEC-128 (계약 0.25.0), IMP-GW-046 (`ALL`/`NON`/`PackageID`/`SystemID` 4분기 일반화) | — | — |
| ~~CR-GW-004~~ | 해소: DEC-125 (계약 0.25.0, 루트 `uv` 워크스페이스 통합) | — | — |
| ~~OPN-GW-001~~ | 해소: DEC-096 (계약 0.20.0 §3.2 표에 Gateway 추가). 원문 대상: 계약 §3.2 키 표 `sim/ctrl/scenario` 구독자 | 구독자에 Gateway를 더한다(용도: 알려진 기체 목록, 읽기만) | D-35는 "알려진 엔티티를 truth가 아니라 Gateway가 받을 수 있는 정보로" 정하라고 했다. 시나리오는 늦게 켠 참여자도 받는 유일한 엔티티 목록이다. 지금 표에는 Datalink·Agent·Logger·UI만 있다. 계약 변경 없이 쓰려면 수신 보고만으로 정해야 하는데, 그러면 아직 보고하지 않은 기체(기동 직후)에 대한 정상 명령이 거부된다 |
| ~~OPN-GW-002~~ | 해소: DEC-098 (계약 0.20.0 `RunSpec.epoch_utc_us`), IMP-GW-033. 원문 대상: 계약 시각 규칙(`Header.sim_time_us`), `Scenario` | 모의 시각 0의 UTC(기준 시각)를 계약에 정한다. 예: `Scenario`에 `epoch_utc` 필드를 두거나 "UTC = 시나리오 시작 벽시계 + 모의 시각" 규칙을 적는다 | D-36은 "모의 시각과 UTC 기준 시각의 대응은 기존 계약을 따르라"고 했으나 계약에는 대응이 없다. Gateway는 `--sim-epoch` 또는 첫 메시지 기준으로 정해 (Timestamp − 모의 시각)을 일정하게 했다. 참여자마다(Logger·UI 등) 기준이 다를 수 있고, Gateway 재기동 시 기준이 바뀐다(`--sim-epoch`로 고정 가능) |
| (원문) CR-GW-001 | `proto/swarm/v1/vi.proto`, `p2p.proto`, 등록부 §5 | `NavigationReport`의 `uci_name`을 `MA_PositionReport`로 바꾸거나, 한 내부 메시지가 UCI 메시지 여러 개에 대응할 수 있게 옵션을 늘린다(예: `repeated string uci_also`). `PeerStatus`의 운동 상태도 같은 방식으로 `MA_PositionReport`에 싣는다 | 공개 XSD의 `MA_NavigationReport`·`MA_PackagePartnerStatusReport`에는 위치가 없다. 위치는 `MA_PositionReport`(InertialState: Position·DomainVelocity·Orientation)에 있다. 등록부 §5도 후보로 `MA_PositionReport`를 적었다 |
| ~~CR-GW-006~~ | 해소: `docs/02_registry.md` §5를 계약 `0.27.0` proto 기준(STD 29종 + `uci_also` 열 + `DEC-139` 캐시 + `DEC-140` 경계 오류 보고)으로 현행화 완료 | — | — |

남은 요청: **없음 (0건)**. `CR-GW-001~009` 및 `OPN-GW-001~002` 전량 해소 완료.

## 제안 (동작 변경, 미구현)

| ID | 내용 | 근거 |
|---|---|---|
| ~~P-GW-001~~ | 9차 IMP-GW-034로 (1)을 넘어 SUB를 XSD 적재 앞으로 옮기고 준비 전 수신분을 보관했다. (2)의 외부 재송신 규칙은 README에 외부 C2 책임으로 적었다. 원문: 준비 전 구간 줄이기(O-13). (1) XSD 적재·매핑 생성을 LA-CAL 접속 **앞**으로 옮긴다. 지금은 INIT 뒤 XSD 적재(대부분의 시간)가 끝나야 SUB가 걸리므로, 순서만 바꿔도 "접속돼 보이지만 받지 못하는" 구간이 SUB 왕복 시간으로 준다. (2) 근본적으로는 외부 C2가 준비를 알 수 있어야 한다: 예를 들어 ready 시점에 Gateway가 `SystemStatus`(SystemID = Gateway 서비스, Communications ACTIVE)를 한 번 발행하거나, 외부 C2가 명령 뒤 `MA_TaskStatus`가 일정 시간 안에 오지 않으면 다시 보내는 규칙을 둔다. (2)는 계약(등록부) 결정이 필요하다 | QA 15차 O-13 |

## 메모

- 11차 실하네스 확인(2026-11-24, 저장소 밖 scratchpad, 컨테이너·네트워크는 ID로 정리): ActiveMQ 6.1.2 + 하네스 1.2.2.a(5.0a)의 MA/C2 `common_query_data` 23건을 STOMP 경로 Gateway(`--transport stomp --schema-version 005.0a.ASK --system-uuid <하네스 플랫폼> --envelope-dest <하네스 C2> --bus memory`)에 실행. 통과 0/23. 23건 모두 1단계(`MA_RxDataPayload` 안 QueryDataRequest 수신·풀기), 신호 Ack(경고 없음), 첫 `QueryDataRequestStatus`(봉투 MessageType·목적지 필터·5.0a XSD 검증 통과)까지는 됐고, 두 번째 상태를 기다리다 6 s 시간초과. 하네스가 시드 42로 만든 요청의 `RequestState`가 23건 모두 CANCEL이라 Gateway가 CANCELED 하나만 냈다. NEW였다면 PROCESSING·COMPLETED 두 건이 나간다. CANCEL에도 두 건을 낼지는 PM 결정 사항으로 남긴다(보고서).
- 11차 후속 실하네스(2026-11-24 14:54~14:57, IMP-GW-039 4648425, 같은 구성): 시드 42(기본 설정) 0/23, 시드 1(설정 사본, `xml_generation_seed: 1`) 23/23 통과. 원인은 시험 의도가 아니라 하네스 무작위 생성 값이다. `agra_xml_generator("QueryDataRequestMDT", seed)`는 RequestID·RequestState만 채우고(QueryMessage 비움) RequestState는 시드마다 다르다(0~199에서 NEW 74·UPDATE 65·CANCEL 61). 23건의 하네스 순서는 모두 요청 보냄 → QUEUED·PROCESSING·ResultsInNative 선택 단계(꺼짐) → 상태 두 건 기다림이고, 사이에 데이터 메시지가 없고 값은 보지 않는다. 시드 1(NEW): PROCESSING → COMPLETED 두 건으로 통과. 시드 42(CANCEL, 받은 적 없는 RequestID): 6.0a 뜻대로 REJECTED UNKNOWN_ID 하나 → 두 번째 상태 6 s 시간초과. 하네스는 CANCEL에도 상태 두 건을 기다리지만, 처리하지 않은 요청에 PROCESSING을 내는 것은 6.0a 주석("initiated and still processing")과 맞지 않아 고치지 않았다(PM 보고).
- Windows에서 61613 근처 일부 포트(61620~61819 등)는 시스템 예약 범위라 브로커 포트 공개가 거부된다. 실험에서는 47613을 썼다.

- DEC-089 전달 방식: OWP 1.0(agra_lacal)에는 보관(retained·durable) 메시지, 구독 알림, 상태 요청이 없다. 구독 시점을 아는 유일한 곳이 CAL Server 관리 포트의 그래프 API라 이를 쓴다. 관리 포트는 OWP 포트와 따로 열리고(기본 127.0.0.1:8766) 인증이 없다. 다른 PC에서 CAL Server를 띄우면 관리 포트를 Gateway에 열어 주거나 `--lacal-admin`을 지정해야 한다. 열 수 없으면 늦게 붙은 외부 시스템은 다음 변화까지 기다린다(1·2단계는 영향 없음).
- 다시 PUB한 값은 OWP에 수신자 지정이 없어 같은 (메시지, 토픽)의 기존 구독자에게도 한 번 더 간다. 변화 보고는 마지막 상태라 뜻이 바뀌지 않는다. `MessageHeader.Timestamp`는 원래 보고 시각 그대로다.
- Gateway가 재기동하면 보관 값이 없다. 그 경우의 복구는 Agent의 링크 복구 재송신(DEC-089 Agent 쪽)이나 다음 변화에 맡긴다.
- DEC-088 확인 중 본 점: `MA_Entity`의 `KinematicsTimeStamp`·`IdentityTimestamp`가 벽시계였던 것은 6차 IMP-GW-030에서 관측 모의 시각으로 고쳤다. `LeaderUpdate.group_id`가 비면 `ApplicablePackageID`가 빈 이름의 UUID가 된다(XSD는 통과).

- `MA_MissionPlan`의 대상 표현(XSD 확인): `Applicability`의 `ApplicableToIDs`가 `ALL | NON | PackageID | SystemID`의 선택이다. Gateway는 `SystemID` 하나만 `dst`로 쓴다. `PlannedForID`는 XSD 주석상 계획의 사용자(상위 C2일 수 있음)라 대상으로 쓰지 않는다. `MA_RoutePlan`은 `Plan/Applicability`에 같은 구조로 있다. 임무 계획 자체는 작업 내용 없이 하위 계획을 ID로 참조한다.
- QA O-14(재기동 시 `header.seq`가 0부터): DEC-077에 따라 seq는 발행자·키별이고 `publisher`로 구분한다. 재기동한 Gateway가 같은 `publisher`로 0부터 다시 매기는 것은 새 발행 세션으로 보며, 이번에 동작을 바꾸지 않았다. Datalink·Agent는 seq 연속성에 의존하지 않는다(QA 15차 TC-QA-073).

- SecurityInformation은 스키마 필수 요소라 공개 스키마 예제와 같은 값(`U`, `USA`)을 기본으로 넣는다. `GatewayConfig.classification`, `owner_producer`로 바꾼다.
- 시각은 메시지 모의 시각의 UTC다(IMP-GW-030, `SimClock`). 기준 시각은 시나리오 값(IMP-GW-033)이다. 메시지를 하나도 받기 전 시각(예: 첫 보고 전 거부 통지)만 벽시계다. `MA_ApprovalRequest.RespondBy`는 그 보고 시각 + 승인 창이다.
- D-35 거부 통지 `MA_TaskStatus`는 Gateway가 만든 상태 보고다. `ExecutingSystemOrPackage`는 명령이 가리킨 기체, 머리 `SystemID`는 Gateway 서비스다. 시각은 마지막으로 본 모의 시각이다.
- 외부 C2 수신은 LA-CAL 쪽 검증(서버)과 Gateway 쪽 검증(코덱)을 모두 거친다.

- QA O-13 측정(9차, `uv run python tools/measure_o13.py`, 2026-11-22, 이 PC): CAL Server 별도 프로세스, 외부 C2가 0.5 s 간격으로 `MA_TaskCommand` PUB, Gateway를 매 회 새 프로세스로 재기동(5회). 시간은 앞 Gateway 종료 기준 s, `lost`는 그 회에 tx로 나가지 않은 PUB 수.
  - 고치기 전(8차 코드: 접속 → XSD 적재 → SUB):

| run | down_to_spawn_s | spawn_to_connected_s | connected_to_sub_s | sub_to_ready_s | exit_to_ready_s | lost | lost_after_connected | lost_after_sub | loss_span_s | first_received_after_exit_s | rejected |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 0.196 | 0.897 | 4.28 | 0.001 | 5.374 | 11 | 8 | 0 | 5.004 | 5.487 | 0 |
| 2 | 0.197 | 0.828 | 4.294 | 0.002 | 5.32 | 10 | 8 | 0 | 4.515 | 5.403 | 0 |
| 3 | 0.188 | 0.821 | 4.294 | 0.002 | 5.304 | 10 | 8 | 0 | 4.503 | 5.377 | 0 |
| 4 | 0.218 | 0.821 | 4.281 | 0.001 | 5.322 | 10 | 8 | 0 | 4.517 | 5.367 | 0 |
| 5 | 0.186 | 0.869 | 4.477 | 0.001 | 5.533 | 11 | 9 | 0 | 5.011 | 5.824 | 0 |

  - 고친 뒤(IMP-GW-034: 접속 → SUB → XSD 적재, 준비 전 보관):

| run | down_to_spawn_s | spawn_to_connected_s | connected_to_sub_s | sub_to_ready_s | exit_to_ready_s | lost | lost_after_connected | lost_after_sub | loss_span_s | first_received_after_exit_s | rejected |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 0.201 | 0.863 | 0.017 | 4.367 | 5.448 | 2 | 0 | 0 | 0.514 | 1.322 | 0 |
| 2 | 0.202 | 0.823 | 0.018 | 4.364 | 5.407 | 2 | 0 | 0 | 0.484 | 1.173 | 0 |
| 3 | 0.193 | 0.874 | 0.018 | 4.339 | 5.424 | 3 | 0 | 0 | 1.002 | 1.552 | 0 |
| 4 | 0.199 | 0.831 | 0.017 | 4.318 | 5.365 | 2 | 0 | 0 | 0.501 | 1.41 | 0 |
| 5 | 0.191 | 0.818 | 0.016 | 4.305 | 5.331 | 2 | 0 | 0 | 0.499 | 1.346 | 0 |

  - 해석: 고치기 전 손실 10~11건(약 4.5~5.0 s 폭) 중 8~9건은 접속 뒤 XSD 적재(약 4.3 s) 동안이었다. 고친 뒤에는 접속 뒤 손실 0이고, 남은 2~3건은 앞 Gateway 종료 → 새 프로세스 기동·접속(약 1.1 s) 동안이다. 이 구간은 받는 구독이 없어 Gateway가 고칠 수 없다(OWP 보관 메시지 없음).
  - 안 선택: (A). 손실의 대부분(약 80%)이 Gateway가 접속은 했으나 구독하지 않은 구간이라 Gateway가 없앨 수 있었다. (B)만으로는 외부가 매 재기동마다 약 5 s를 잃고 재송신해야 한다. 남은 약 1 s는 (B) 외부 재송신 책임으로 README에 적었다.
