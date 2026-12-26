# WP5 WebSocket 브리지 추적표 (모듈 UI)

- 브랜치: `claude/wp5-bridge-cce90d` (기준 `wp0-contracts` 8972f55)
- 계약 버전: 0.30.0 (`docs/10_contracts.md` §3.5 브리지 프로토콜 v1/v2 협상 및 RBAC·`get` 확장).
- ID는 기존 `ui/TRACE.md` 연계 번호(`IMP-UI-020~022`, `TC-UI-010~016`)와 브리지 전용 RBAC/조회 확장 번호(`IMP-BRG-001~002`, `TC-BRG-010~012`)를 함께 기록한다.

## 구현 (IMP)

| ID | 내용 | 위치 | 근거 | 시험 |
|---|---|---|---|---|
| IMP-UI-020 | 바이너리 프레임 인코드·디코드(uint16 LE 키·인코딩 길이, 형식 오류 거부) | `src/swarm_bridge/frame.py` | DEC-027 | TC-UI-010 |
| IMP-UI-021 | 프로토콜 v1 서버: hello/welcome, sub/unsub, error(bad_request/forbidden/unsupported), 클라이언트별 버스 구독과 키별 `max_hz` 다운샘플, 발행 허용 키 검사, 다중 클라이언트, 클라이언트별 송신 큐(넘치면 오래된 것 버림), `/bus` 경로 | `src/swarm_bridge/server.py` | DEC-027, DEC-020, DEC-006, DEC-002, DEC-026 | TC-UI-011~016 |
| IMP-UI-022 | 실행 파일 `swarm-bridge`(`--host`, `--port`, `--queue-limit`, 공통 버스 옵션), `open_bus`로 버스 열기 | `src/swarm_bridge/cli.py`, `pyproject.toml` | DEC-026, DEC-027 | TC-UI-015, TC-UI-019 |
| IMP-BRG-001 | Bridge 서버 측 역할 기반 인가(RBAC) 강제: 4종 역할(`admin`/`control` 정규화·`operator`·`approver`·`observer`), `gcs` 공백 시 `observer` 강등, URL 쿼리 힌트(`/bus?role=&operator=&gcs=`) + `hello` 핸드셰이크 및 `welcome`(`role`/`operator`/`gcs`/`permissions`)·`status` 응답, `sim/ctrl/cmd` `SimCommand` oneof 파싱 및 `swarm/<gcs>/tx/**` 역할별 발행 강제·구조화 `forbidden` 오류 반환 | `src/swarm_bridge/rbac.py`, `src/swarm_bridge/server.py`, `src/swarm_bridge/__init__.py` | DEC-020, DEC-027, `docs/63_ui_rbac_design.md` | TC-BRG-010, TC-BRG-011 |
| IMP-BRG-002 | Bridge `get` 조회 프록시: `GET_ALLOWED_KEYS`(`sim/ctrl/scenario`, `sim/ctrl/agent_state`) 화이트리스트 강제(`truth/**`·와일드카드 `forbidden`), `op`/`type=="get"` 비블로킹 `asyncio.to_thread(bus.get)` 실행(`timeout_ms` `100..10000` 클램프) 및 `get_reply`(`ok`, `samples[].payload_b64`, 실패 시 `error`) 반환 | `src/swarm_bridge/rbac.py`, `src/swarm_bridge/server.py` | DEC-109, DEC-141, `docs/63_ui_rbac_design.md` | TC-BRG-012 |
| IMP-BRG-003 | 브리지 바이너리 프로토콜 v2(`OPN-033`, 계약 0.30.0): `encode_frame_v2`/`decode_frame_v2`(4 B BE 고정 헤더 `ver=2\|sub_id\|flags`, `HAS_KEY`/`HAS_TOPIC_ID`/`COMPRESSED`/`DROPPED_BEFORE`/`AGGREGATED`), `hello.protocol`/`?proto=2` 협상(미지정 구클라이언트 v1 유지), `sub_ack`/`topic_def` 세션 인턴(단일 고정 키 4 B·와일드카드 6 B), `sub.filter_entities` 서버 필터링 | `src/swarm_bridge/frame.py`, `src/swarm_bridge/server.py`, `src/swarm_bridge/__init__.py` | OPN-033, DEC-027, `docs/65_p4_distributed_design.md` | TC-BRG-013 |

## 시험 (TC)

| ID | 내용 | 위치 | 근거 | 결과 |
|---|---|---|---|---|
| TC-UI-010 | 프레임 배치·왕복·UTF-8 키, UI와 공통 바이트 벡터, 형식 오류 5종 (6건) | `tests/test_bridge.py` | IMP-UI-020 | 통과 |
| TC-UI-011 | welcome(protocol 1, contract 0.2.0), unsupported·잘못된 JSON·중복 hello, 잘못된 첫 메시지 5종 → error 후 종료, hello 시간 초과, 다른 경로 404 (8건) | `tests/test_bridge.py` | IMP-UI-021 | 통과 |
| TC-UI-012 | 구독 키·인코딩·페이로드 전달, unsub 뒤 미수신·버스 구독 해제, sub 형식 오류 6종, 중복 id, 연결 종료 시 버스 구독 정리 (9건) | `tests/test_bridge.py` | IMP-UI-021 | 통과 |
| TC-UI-013 | `max_hz=10`에서 50 Hz 두 키 → 키별 첫 메시지·마지막 메시지 보장, 0.6 s에 5~9개, 순서 유지. `max_hz=0` 200건 전부. 송신 큐 넘침 시 오래된 것부터 버림 (3건) | `tests/test_bridge.py` | IMP-UI-021, DEC-006 | 통과 |
| TC-UI-014 | 발행 허용 규칙(sim/ctrl/cmd, swarm/&lt;gcs&gt;/tx/**만, 다른 GCS·rx·와일드카드·observer 거부), 실제 전달과 forbidden 오류 (3건) | `tests/test_bridge.py` | IMP-UI-021, DEC-027 | 통과 |
| TC-UI-015 | 다중 클라이언트(control 2 + observer 1): 구독 분리, 다른 GCS 키 발행 거부, 모니터가 tx 수신, 종료 정리. CLI 버스 옵션 파싱 (2건) | `tests/test_bridge.py` | IMP-UI-021, IMP-UI-022, DEC-020 | 통과 |
| TC-UI-016 | Zenoh 백엔드(peer 2개, 127.0.0.1 tcp, 멀티캐스트 끔): Zenoh 스레드 콜백 → WebSocket 전달, WebSocket 발행 → Zenoh 구독자 수신·encoding 유지 (1건) | `tests/test_bridge.py` | IMP-UI-021, DEC-026 | 통과 |
| TC-UI-028 | `sim/param/**` 구독 전달(동역학·FA·MA 3키, 구독 밖 키 제외)과 control 클라이언트의 `set_params`(`sim/ctrl/cmd`) 발행이 버스에 그대로 전달 (1건, 코드 변경 없음) | `tests/test_bridge.py` | IMP-UI-046, DEC-035 | 통과 |
| TC-UI-041 | 버스 스레드 폭주 입력(3×DRAIN_BATCH+7건, 두 키)이 순서대로 빠짐없이 전달, 드롭 0 (1건) | `tests/test_bridge.py` | IMP-UI-057 | 통과 |
| TC-BRG-010 | 4종 역할(`admin`/`operator`/`approver`/`observer`) + `control`→`admin` 정규화 핸드셰이크, URL 쿼리 폴백·`hello` 우선, `gcs` 공백 `observer` 강등, `operator` 검증, `welcome.permissions`·`status` 반환 | `tests/test_rbac_and_get.py` | IMP-BRG-001, DEC-020 | 통과 |
| TC-BRG-011 | 역할 4종 × `SimCommand` 10종 × C2/MP 키 발행 인가/거부 매트릭스, WebSocket 경계 권한 밖 발행 차단(버스 미발행)·구조화 `forbidden` 오류 JSON·연결 유지 검증 | `tests/test_rbac_and_get.py` | IMP-BRG-001, DEC-020, DEC-027 | 통과 |
| TC-BRG-012 | `get` 조회 프록시: `sim/ctrl/scenario`·`sim/ctrl/agent_state` `get_reply`(base64 왕복), 응답자 없음 `samples: []`, `truth/**`·와일드카드 `forbidden`, 잘못된 인자 `bad_request`, 백엔드 예외 `ok: false` | `tests/test_rbac_and_get.py` | IMP-BRG-002, DEC-109, DEC-141 | 통과 |
| TC-BRG-013 | 브리지 v2 프레이머·협상: BE 4 B/6 B/`HAS_KEY`/`COMPRESSED`/`DROPPED_BEFORE`/`AGGREGATED`, `hello.protocol`/`?proto=2`/다운협상/v1 하위 호환, 겹치는 와일드카드 `sub_id` 분리 + `topic_def` 1회 인턴, v2 발행·RBAC 및 `filter_entities` 필터링 | `tests/test_bridge_v2.py` | IMP-BRG-003, OPN-033 | 통과 |

- 자동 시험: `uv run pytest` 전체 119건 통과(bridge 32건 포함, websockets 17.4, eclipse-zenoh 1.10).
- 수동 확인은 `ui/TRACE.md` TC-UI-019.
