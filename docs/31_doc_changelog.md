# 문서 변경 기록

- 브랜치 병합이 매뉴얼(개괄·개발자·사용자, 국문·영문)에 주는 영향을 한 줄씩 적는다. 절차는 [30_doc_plan.md](30_doc_plan.md) §6.2.
- PM이 병합할 때 행을 추가한다. 문서 담당 세션(D)이나 그 장을 처음 쓰는 세션이 반영하고 상태를 바꾼다.
- 새 행은 표 맨 아래에 붙인다. 행을 지우지 않는다.

## 형식

| 열 | 내용 |
|---|---|
| 날짜 | 병합 날짜(YYYY-MM-DD) |
| 커밋 | 병합 커밋(짧은 해시). 병합이 아닌 직접 커밋이면 그 커밋 |
| 관련 ID | DEC·OPN·IMP·TC·CR 등 |
| 내용 | 문서에 영향을 주는 변화 한 줄 |
| 영향 장 | `개괄 §n`, `개발 n`(8장은 `개발 8 <wp>`), `사용자 n`. 국문·영문 공통 |
| 상태 | 아래 상태 값 |
| 처리 | 반영 커밋(상태를 바꾼 세션이 적는다) |

| 상태 | 뜻 |
|---|---|
| 미처리 | 아직 반영하지 않음 |
| 국문 반영 | 국문만 반영, 영문 대기 |
| 완료 | 국문·영문 모두 반영 |
| 보류 | 관련 결정(OPN)이 나지 않아 반영할 내용이 없음. 결정되면 새 행을 추가하고 이 행은 완료로 바꾼다 |
| 해당 없음 | 검토 결과 문서 영향 없음 |

- 영향 장이 여럿인 행은 모든 장이 반영될 때까지 상태를 바꾸지 않는다. 장별로 반영할 때마다 처리 칸에 `<장> 국문 반영 <커밋>` 또는 `<장> 영문 반영 <커밋>`을 덧붙인다. 상태는 마지막 장까지 반영했을 때 바꾼다.

- 기록 시작점은 `ac0a5aa`(DEC-066~069)다. 그 이전 변경은 각 장을 처음 쓸 때 현재 코드를 기준으로 쓰므로 따로 적지 않는다.
- 매뉴얼 본문이 아직 없으므로 아래 초기 행은 모두 "미처리"이고, 해당 장을 처음 쓰는 세션이 반영한다.

## 기록

| 날짜 | 커밋 | 관련 ID | 내용 | 영향 장 | 상태 | 처리 |
|---|---|---|---|---|---|---|
| 2026-11-07 | `ac0a5aa` | DEC-066, DEC-067, OPN-056, OPN-057 | 조준점 지정 시뮬레이션 이벤트는 탐색 FOV 밖이면 REJECTED(`out_of_fov`). `StrikeActivity` IMPACT는 도달만 뜻하고 효과는 `truth/event/kill`로 본다 | 개발 8 payload, 사용자 3, 사용자 5 | 완료 | 사용자 3 해당 없음(§9 서술 범위); 개발 8 payload 국문 반영 `3c3ac44`; 사용자 5 국문 반영 `92a79bd`; 개발 영문 반영 `5b8b512`; 사용자 영문 반영 `db77419` |
| 2026-11-07 | `ac0a5aa` | DEC-068, DEC-069, OPN-058, OPN-059 | P6 Gateway를 단계적 양방향(1단계 발행, 2단계 외부 C2 수신)으로 정함. agra_lacal을 서브모듈 `third_party/agra_lacal`로 추가 | 개괄 §2, 개괄 §8, 개발 2, 사용자 9 | 완료 | 개괄 §2·§8 국문 반영 `c6fcdfa`; 개발 2 국문 반영 `23633a2`; 사용자 9 국문 반영 `92a79bd`; 개괄 영문 반영 `5dbb859`; 개발 영문 반영 `5b8b512`; 사용자 영문 반영 `db77419` |
| 2026-11-07 | `c04aa73` | IMP-PAY-009, TC-PAY-018, DEC-066 | 조준점 FOV 판정 구현. 벗어나면 `StrikeActivity` REJECTED(`out_of_fov`)로 보고됨 | 개발 8 payload, 사용자 5, 사용자 10 | 완료 | 사용자 10 국문 반영 `d6bcfc8`; 개발 8 payload 국문 반영 `3c3ac44`; 사용자 5 국문 반영 `92a79bd`; 개발 영문 반영 `5b8b512`; 사용자 영문 반영 `db77419` |
| 2026-11-07 | `0758480` | IMP-GW-001~013, TC-GW-001~011, DEC-068, DEC-069 | `gateway/` 추가: 실행 파일 `python -m swarm_gateway`, CAL Server 래퍼, 발행 13종·수신 1종(`MA_TaskCommand`), 독립 uv 프로젝트 | 개괄 §2, 개괄 §3, 개괄 §7, 개발 2, 개발 7, 개발 8 gateway, 사용자 9 | 완료 | 개괄 §2·§3·§7 국문 반영 `c6fcdfa`; 개발 2·7 국문 반영 `23633a2`; 개발 8 gateway 국문 반영 `3c3ac44`; 사용자 9 국문 반영 `92a79bd`; 개괄 영문 반영 `5dbb859`; 개발 영문 반영 `5b8b512`; 사용자 영문 반영 `db77419` |
| 2026-11-08 | `75ff6ad` | OPN-060~063, CR-GW-001~003, CR-GW-005 | Gateway 계약 변경 요청 등록(위치 메시지, 승인 응답, 외부 작업 내용, 발행자 구분). 결정 전이라 현재 동작만 쓰고 해당 절에 "변경 예정" 표지를 단다. 결정되면 새 행으로 적는다 | 개발 8 gateway, 사용자 9 | 완료 | 개발 8 gateway 국문 반영 `3c3ac44`; 사용자 9 국문 반영 `92a79bd`; 개발 영문 반영 `5b8b512`; 사용자 영문 반영 `db77419` |
| 2026-11-08 | `9c2bcf5` | — | 매뉴얼 작성 계획(`30_doc_plan.md`)과 이 기록 파일 병합. 매뉴얼 본문 변화 없음 | — | 해당 없음 | |
| 2026-11-08 | `0227bd7` | DEC-070 | 플러그인 예제를 실행 가능한 패키지 `examples/plugins/`로 두기로 정함 | 개발 4, 개발 5, 개발 6 | 완료 | 개발 4·개발 5·개발 6 국문 반영 `f0cda95`; 개발 영문 반영 `5b8b512` |
| 2026-11-08 | `6a21720` | — | 문서 S0 병합: 매뉴얼 목차(국문·영문 골격), 그림 디렉터리, README 표 갱신, 계약 §3.5 예시 버전 0.13.0 | — | 해당 없음 | |
| 2026-11-08 | `31dedda` | — | 문서 S1 병합: `40_overview.md` 개괄, README 로드맵 상태·개괄 링크 | — | 해당 없음 | |
| 2026-11-08 | `4ae020f` | TC-QA-069~077, D-26, D-27 | QA 15차: Gateway 통합 실행 확인, VI 상태가 GCS로 오지 않음(D-26), Gateway 멀티캐스트 옵션 부재(D-27) | 개괄 §8, 사용자 9 | 완료 | 개괄 §8 국문 반영 `8a21f8e`; 사용자 9 국문 반영 `92a79bd`; 개괄 영문 반영 `5dbb859`; 사용자 영문 반영 `db77419` |
| 2026-11-08 | `82b3001` | DEC-071, DEC-072, OPN-060, OPN-064 | 계약 0.14.0: Agent가 VI 상태를 GCS에 보고(`--vi-report-hz`, 기본 1 Hz), 옵션 `uci_also`로 NavigationReport·PeerStatus를 MA_PositionReport로도 내보냄 | 개괄 §2, 개괄 §8, 개발 3, 개발 8 agent, 개발 8 gateway, 사용자 9 | 완료 | 개괄 §2·§8 국문 반영 `8a21f8e`; 개발 3 국문 반영 `23633a2`; 개발 8 agent·개발 8 gateway 국문 반영 `3c3ac44`; 사용자 9 국문 반영 `92a79bd`; 개괄 영문 반영 `5dbb859`; 개발 영문 반영 `5b8b512`; 사용자 영문 반영 `db77419` |
| 2026-11-08 | `93f17e6` | IMP-AGT-032, TC-AGT-063~069, DEC-071 | Agent가 VI 상태를 GCS에 보고(`--vi-report-hz`). SystemStatus는 발행 주체 미정(OPN-065) | 개발 3, 개발 8 agent, 사용자 4 | 완료 | 개발 3 국문 반영 `23633a2`; 사용자 4 국문 반영 `d6bcfc8`; 개발 8 agent 국문 반영 `3c3ac44`; 개발 영문 반영 `5b8b512`; 사용자 영문 반영 `db77419` |
| 2026-11-08 | `6d054f4` | DEC-073, OPN-065 | Core가 `onboard/<id>/SystemStatus`를 바뀔 때와 1 Hz로 발행하기로 정함 | 개발 3, 개발 8 core | 완료 | 개발 3 국문 반영 `23633a2`; 개발 8 core 국문 반영 `3c3ac44`; 개발 영문 반영 `5b8b512` |
| 2026-11-08 | `5510bdd` | IMP-GW-014~017, TC-GW-012~015, DEC-072, D-27, O-13 | Gateway: NavigationReport·PeerStatus를 MA_PositionReport로도 발행, CLI `--no-multicast`, LA-CAL 구독 준비 완료 로그 | 개발 8 gateway, 사용자 9 | 완료 | 개발 8 gateway 국문 반영 `3c3ac44`; 사용자 9 국문 반영 `92a79bd`; 개발 영문 반영 `5b8b512`; 사용자 영문 반영 `db77419` |
| 2026-11-08 | `1161dbf` | IMP-CORE-028, TC-CORE-043, DEC-073 | Core가 `onboard/<id>/SystemStatus`를 바뀔 때와 1 Hz로 발행(고장→health·subsystems) | 개발 8 core, 사용자 4 | 완료 | 사용자 4 국문 반영 `d6bcfc8`; 개발 8 core 국문 반영 `3c3ac44`; 개발 영문 반영 `5b8b512`; 사용자 영문 반영 `db77419` |
| 2026-11-08 | `5cc769e` | TC-QA-078~084, D-26, D-28 | QA 16차: VI 통합 교환 확인(D-26 해소). 재기동한 Gateway는 Capability·현재 SystemStatus를 받지 못함(O-19) | 개괄 §8, 사용자 9 | 완료 | 개괄 §8 국문 반영 `8a21f8e`; 사용자 9 국문 반영 `92a79bd`; 개괄 영문 반영 `5dbb859`; 사용자 영문 반영 `db77419` |
| 2026-11-09 | `e373f7a` | DEC-074 | 로드맵 P6 완료 판정. 미결: OPN-061~063, 발신 코드 없는 UCI 4종, D-28, O-16, O-19 | 개괄 §8, README §7, 사용자 9 | 완료 | 개괄 §8·README §7 국문 반영 `8a21f8e`; 사용자 9 국문 반영 `92a79bd`; 개괄 영문 반영 `5dbb859`; 사용자 영문 반영 `db77419` |
| 2026-11-09 | `fb062aa` | IMP-AGT-033, TC-AGT-070~074, D-28 | 같은 명령 ID·종류의 갱신이 FlightCommandStatus를 EXECUTING에서 ACCEPTED로 되돌리지 않음 | 개괄 §8, 개발 8 agent | 완료 | 개괄 §8 국문 반영 `d811ca5`; 개발 8 agent 국문 반영 `3c3ac44`; 개괄 영문 반영 `5dbb859`; 개발 영문 반영 `5b8b512` |
| 2026-11-09 | `0110f75` | TC-QA-085~088, D-28 | QA 17차: 통합 실행에서 D-28 해소 확인. P6 미결 목록에서 D-28 제외 | 개괄 §8 | 완료 | 개괄 §8 국문 반영 `d811ca5`; 개괄 영문 반영 `5dbb859` |
| 2026-11-09 | `2fb5c4c` | — | 문서 S2·S4 병합. 코드 변화 없음 | — | 해당 없음 | |
| 2026-11-09 | `675e510` | IMP-EXP-001~004, TC-EXP-001~007, DEC-070 | 문서 S3·S5·S6 병합: 예제 패키지 `examples/plugins/`, 개발자 4·5·6·8·10장, 사용자 5·6·9장. 본문에 이미 반영됨 | 개발 4, 개발 5, 개발 8, 개발 10, 사용자 5, 사용자 6, 사용자 9 | 완료 | `675e510`; 개발 영문 반영 `5b8b512`; 사용자 영문 반영 `db77419` |
| 2026-11-09 | `4347690` | — | 문서 S7 병합: 국문 교차 검토. 영문판 원본 기준 `7affdae` | — | 해당 없음 | |
| 2026-11-09 | `155dd45` | — | 타일 스크립트 `--help`가 cp949 콘솔에서 정상 동작. 개발 1.4의 `PYTHONUTF8=1` 회피 안내 불필요 | 개발 1 | 완료 | 국문 반영 `24fc9be`; 영문 반영 `7488ef4` |
| 2026-11-09 | `c11fada` | IMP-SCN-011, TC-SCN-014 | 시나리오 검증이 `dof5`·`dof6`을 미구현(로드맵 P3)으로 거부 | 사용자 3, 사용자 10, 개발 8 scenario | 완료 | 국문 반영 `24fc9be`; 영문 반영 `7488ef4` |
| 2026-11-09 | `937aab1` | IMP-UI-074~075, TC-UI-061~063 | 입력 칸에서도 Esc 동작, 타격 지정 라벨 "유도 객체 종류" | 사용자 5, 개발 8 ui | 완료 | 국문 반영 `24fc9be`; 영문 반영 `7488ef4` |
| 2026-11-09 | `e5ade19` | IMP-GW-018~019, TC-GW-016~018 | Gateway가 Zenoh 없으면 오류로 종료, 인메모리는 `--bus memory`로만, cp949 `--help` 정상 | 개발 2, 개발 8 gateway, 사용자 9, 사용자 10 | 완료 | 국문 반영 `24fc9be`; 영문 반영 `7488ef4` |
| 2026-11-09 | `326bf4b` | — | 문서 E1~E3 영문판 병합. 코드 변화 없음 | — | 해당 없음 | |
| 2026-11-09 | `c74b252` | DEC-075, DEC-076, DEC-077, OPN-061~063 | 계약 0.15.0: 외부 승인 응답 STD, 외부 `MA_MissionPlan`·`MA_RoutePlan` 수신, `LinkEnvelope.publisher` | 개괄 §8, 개발 7, 개발 8 gateway, 사용자 9 | 완료 | 국문 반영 `bbf4d92`; 영문 반영 `a57a4bf` |
| 2026-11-09 | `a6f133b` | — | 문서 변경 기록 4행 반영 병합. 코드 변화 없음 | — | 해당 없음 | |
| 2026-11-09 | `a2de464` | IMP-UI-076, TC-UI-064, DEC-077 | UI가 보내는 `LinkEnvelope`에 `publisher`를 채움 | 개발 8 ui | 완료 | 국문 반영 `bbf4d92`; 영문 반영 `a57a4bf` |
| 2026-11-09 | `45f64fc` | TC-GW-019~027, DEC-075~077 | Gateway가 외부 승인 응답과 `MA_RoutePlan`·`MA_MissionPlan`을 받음. `--participant`로 발행자 ID 지정. 지원 범위는 `gateway/README.md` | 개발 7, 개발 8 gateway, 사용자 9 | 완료 | 국문 반영 `bbf4d92`; 영문 반영 `a57a4bf` |
| 2026-11-09 | `e334603` | IMP-AGT-034, TC-AGT-075~081, DEC-076, CR-GW-008 | 내장 MA가 실행 중 받은 `MissionPlan`을 반영. 같은 `plan_id`는 무시, 새 `plan_id`는 현재 작업을 교체 | 개발 4, 개발 8 agent, 개발 8 algorithms, 사용자 9 | 완료 | 국문 반영 `bbf4d92`; 영문 반영 `a57a4bf` |
| 2026-11-09 | `2f0d4e0` | TC-QA-089~097, D-29 | QA 18차: 외부 임무 계획·승인 응답·발행자 ID 통합 확인. RoutePlan과 MissionPlan을 연달아 보내면 작업이 끝나지 않는 결함(D-29) | 사용자 9 | 완료 | 국문 반영 `bbf4d92`; 영문 반영 `a57a4bf` |
| 2026-11-09 | `95710cd` | IMP-AGT-035, TC-AGT-082~087, D-29, O-26 | waypoint MA: 같은 ID의 계획 작업이 있는 RoutePlan은 따로 비행하지 않음. 단독 RoutePlan의 비행 명령 ID는 `<id>-task-<n>` | 개발 8 algorithms, 사용자 9 | 완료 | 국문 반영 `bbf4d92`; 영문 반영 `a57a4bf` |
| 2026-11-09 | `16678ea` | IMP-LNK-023, TC-LNK-024~026, QA O-23 | Datalink가 기체의 프레임 0 송신 시각을 0으로 유지. `publisher`가 비면 시각 0은 유효 | 개발 7, 개발 8 datalink | 완료 | 국문 반영 `bbf4d92`; 영문 반영 `a57a4bf` |
| 2026-11-10 | `c8c701c` | TC-QA-098~105, D-29, D-30, O-23, O-26 | QA 19차: D-29·O-23·O-26 해소 확인. lockstep 첫 SystemStatus 시점이 실행마다 달라지는 결함(D-30) | — | 해당 없음 | |
| 2026-11-10 | `eed8d76` | IMP-AGT-036, TC-AGT-088~093, D-30, DEC-039 | lockstep에서 NavigationReport를 뺀 onboard 입력을 메시지 프레임 기준 틱에 처리. SystemStatus는 프레임 + 1, 임무장비 출력과 Detection은 프레임 + 2. `late_onboard` 통계 추가 | 개발 시간 모델·Agent 장 | 완료 | 국문 반영 `f0729ee`; 영문 반영 `c6be1d6` |
| 2026-11-10 | `da64b80` | TC-QA-106~113, D-30 | QA 20차: 같은 시드 lockstep 재현 확인, D-30 해소. 외부 입력이 있는 Gateway lockstep은 재현 대상이 아님 | 개발 시험, 사용자 Gateway | 완료 | 국문 반영 `f0729ee`; 영문 반영 `c6be1d6` |
| 2026-11-10 | `e6ca7d6` | — | 문서 세션 결과 병합: 미처리 7행 국문·영문 반영 | — | 해당 없음 | |
| 2026-11-10 | `123b6b1` | D-30, IMP-AGT-036 | 문서 세션 결과 병합: D-30 해소 반영, 매뉴얼 국문·영문 문체 정리(내용 변경 없음) | — | 해당 없음 | |
| 2026-11-10 | `31553d6` | DEC-078, DEC-079, OPN-066, OPN-067 | 계약 0.16.0: GcsHeartbeat, TaskCommand.lost_link_policy(정책 3종), P1 판정에 성능 개선 포함. 구현 병합 뒤 매뉴얼에 함께 반영 | 사용자 시나리오, 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-10 | `e170f58` | IMP-LNK-024, TC-LNK-027~029, DEC-078 | Datalink GCS Heartbeat 발생, CLI `--heartbeat-hz`(기본 1 Hz). WP3 병합 뒤 매뉴얼에 함께 반영 | 사용자 시나리오, 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-10 | `42f060c` | IMP-AGT-037~038, TC-AGT-094~113, DEC-078 | MA 링크 상실 행동: 타임아웃 5 s, 정책 3종, MA 변수 lost_link_timeout_s·lost_link_policy. 선회 중 새 작업 명령은 복구 전이라도 선회를 끝낸다 | 사용자 시나리오, 플러그인 개발, 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-10 | `5452856` | TC-QA-114~126, D-31, D-32, DEC-078~080 | QA 21·22차: P1 성능 병목 측정, P2 링크 상실 판정 통과. DEC-080 성능 방향(일괄화 + FA C++, flocking 제외) | 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-10 | `8599349` | DEC-081, OPN-068 | 계약 0.17.0: 항법·제어 일괄 메시지. 구현 병합 뒤 매뉴얼에 함께 반영 | 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-10 | `e47363c` | IMP-AGT-039, TC-AGT-114~117, D-32, DEC-078 | RESUME 복구 시 작업이 없으면 상실 전 비행 상태로 복귀 | 플러그인 개발, 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-10 | `443644f` | D-32, IMP-AGT-039, DEC-078 | QA 22차 마무리: 링크 시나리오 3건 `continue` 지정, D-32 실스택 재시험 통과. 시나리오 작성 시 링크 끊김을 통과해야 하는 임무는 정책을 지정해야 한다 | 사용자 시나리오, 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-10 | `bc75a8f` | IMP-CORE-029~030, TC-CORE-044~045, DEC-081 | Core 항법·제어 일괄 메시지(`onboard_batch/NavigationBatch`, `onboard_batch/ControlBatch/<참여자>`). 기체별 `onboard/<id>/NavigationReport`·`ControlOutput` 키 폐기 | 플러그인 개발, 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-10 | `9633bac` | IMP-AGT-040, TC-AGT-118~125, DEC-081 | Agent 일괄 메시지 전환. 틱당 ControlBatch 1건을 FrameDone 전에 발행 | 플러그인 개발, 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-10 | `f6b87bd` | TC-QA-127~136, D-33, DEC-081 | QA 23차: 일괄화 실스택 통과, 3-DoF 100대 기본 10.21배·Logger 켬 9.05배 측정, D-33 등록 | 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-10 | `cb45a2a` | DEC-082, OPN-068 | FA C++ 보류, P1 완료 수치(3-DoF 100대 Logger 켬 ≥10배) | 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-13 | `350655f` | DEC-083, IMP-API-022, TC-API-008, D-33 | 계약 0.18.0: Python 버스 `subscribe(..., ordered=True)`. 플러그인·도구 작성자가 lockstep 순서에 의존하면 ordered를 쓴다 | 플러그인 개발, 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-13 | `36324c3` | IMP-AGT-041, TC-AGT-126~127, D-33, DEC-083 | Agent 런타임 구독을 ordered로. lockstep 입력 지연 경고 해소 | 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-13 | `fd47288` | DEC-084 | 계약 0.19.0: `link/state`를 주기 안의 여러 프레임에 나눠 발행. P1 판정은 Agent 1개 | 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-13 | `e49dfd3` | IMP-LNK-025, TC-LNK-030~031, DEC-084 | Datalink `link/state`를 주기 안 틱에 나눠 발행 | 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-13 | `9c74a92` | TC-QA-137~142, D-33 | QA 24차: Logger 켬 배속 측정(모두 10배 미만), Logger 비용 내역, D-33 해소, p2_lostlink 도구 결함 수정 | 개발 시험 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-13 | `e6cf5ec` | DEC-085 | 로드맵 P2 완료 판정. 로드맵 상태 표 갱신 대상 | 개괄, 사용자 시나리오 | 완료 | 국문 반영 `6a3913f`; 영문 반영 `6cfa9ac` |
| 2026-11-13 | `9031d30` | — | 문서 세션 결과 병합: 관점별 아키텍처 그림 문서 추가, 미처리 17행 국문·영문 반영 | — | 해당 없음 | |
| 2026-11-14 | `67c5101` | TC-QA-143~147, D-34, DEC-082, DEC-084 | QA 25차 P1 판정 측정: Agent 1개 Logger 켬 긴 창 8.45배로 10배 미달. 판정 기준은 긴 창·서로 다른 시간대 2묶음·6회 이상 중앙값 권고. D-34: Zenoh를 못 찾으면 메모리 버스로 조용히 빌드돼 실행이 멈춘다 | 개발 시험, 설치·빌드 | 완료 | 국문 반영 `cfa687f`; 영문 반영 `302973c` |
| 2026-11-15 | `7753bcc` | DEC-086 | P1 미달분 충족 수단: 의미·기록 범위를 바꾸지 않는 비용 축소(WP4 link/state, WP3 Agent 1 Hz, WP7 Logger)부터, 판정은 긴 창 2묶음 6회 중앙값 | 개괄, 개발 시험 | 완료 | 국문 반영 `cfa687f`; 영문 반영 `302973c` |
| 2026-11-15 | `ed38878` | IMP-API-023, D-34 | Zenoh를 못 찾으면 CMake 경고, `-DSWARM_REQUIRE_ZENOH=ON`이면 구성 실패 | 설치·빌드 | 완료 | 국문 반영 `cfa687f`; 영문 반영 `302973c` |
| 2026-11-15 | `f8a96fe` | IMP-LNK-026, TC-LNK-032, DEC-086 | Datalink `link/state` 계산·직렬화 비용 약 43% 절감, 출력 바이트 불변. 남은 비용은 Zenoh put(약 2.5 µs/건, TC-API-009) | 개발 시험 | 해당 없음 | |
| 2026-11-15 | `ffe8ad0` | IMP-LOG-012, TC-LOG-011, DEC-086 | Logger 구독 콜백·기록 경로 비용 절감(키 문자열 복사 제거, 쓰기 묶음). 파일 바이트 불변, Logger 비용 프레임당 약 0.2 ms 감소 | 개발 시험 | 해당 없음 | |
| 2026-11-15 | `f49dec9` | IMP-AGT-042~045, TC-AGT-128~131, DEC-086 | Agent 틱 단계별 계측(`--profile`, `SWARM_AGENT_PROFILE`), 전 기체를 맡으면 기체 자리 와일드카드 구독(600 → 6개), 기본 FA 스칼라 수학. 출력 불변, 짝 측정 2.47 → 1.98 ms | 플러그인 개발, 개발 시험 | 완료 | 국문 반영 `cfa687f`; 영문 반영 `302973c` |
| 2026-11-15 | `5d94bb3` | TC-QA-148~154, DEC-086 | QA 26차: P1 판정 구성 12.43배(1.61 ms), Logger 비용 0.10 ms, 바이트 동일·D-33·2분할 회귀 통과, D-34 수정 확인 | 개발 시험 | 완료 | 국문 반영 `cfa687f`; 영문 반영 `302973c` |
| 2026-11-15 | (이 커밋) | DEC-087 | 로드맵 P1 완료 판정. REQ-PRF-002 검증완료 | 개괄, 로드맵, README | 완료 | 국문 반영 `cfa687f`; 영문 반영 `302973c` |
| 2026-11-15 | `f90b481` | DEC-087 | 문서 세션 결과 병합: P1 완료, 미처리 6행 국문·영문 반영 | — | 해당 없음 | |
| 2026-11-16 | `020492e` | TC-QA-155~157 | QA 27차 결함·관찰 현황표(§35): 결함 34건 중 열림 1(D-15), 관찰 44건 중 열림 13. D-31 재현 안 됨 | 개발 시험 | 해당 없음 | |
| 2026-11-16 | `28ac1e0` | DEC-088~091 | A-GRA 4종(ApprovalRequest, LeaderUpdate, MA_Entity, StoreLoadout) 시뮬레이터 송신 구현 결정, 링크 복구 시 변화 보고 재송신·Gateway 마지막 값 전달, 외부 상태는 공개 XSD enum 그대로, 브리지 쿼리 `bridge=` 통일(`url=` 별칭) | 개괄, 사용자 시나리오, 플러그인 개발 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-16 | `3d598f0` | IMP-MON-029, TC-MON-017, DEC-091 | Traffic Monitor가 `bridge=` 쿼리를 받는다. `url=`은 별칭, 둘 다 있으면 `bridge=` 우선 | 사용자 시나리오 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-16 | `5188492` | IMP-GW-024~028, TC-GW-028~034, DEC-088~090, O-20 | Gateway가 변화 보고 키별 마지막 값을 보관해 늦게 붙은 외부 구독에 다시 PUB(CAL Server 그래프 이벤트). 4종 변환 시험, 상태 enum은 공개 XSD 그대로, `declared.pub`에 MA_PositionReport 추가 | Gateway 사용, 플러그인 개발 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-16 | `0413c32` | IMP-AGT-046~049, TC-AGT-132~137, DEC-088, DEC-089 | Agent·MA가 ApprovalRequest(기본 꺼짐, MA 변수 `approval_tasks`·`approval_timeout_s`), LeaderUpdate(formation), TrackShare/MA_Entity(기본 꺼짐, `track_share_hz`), StoreLoadout(적재 있는 기체) 송신. GcsHeartbeat가 `lost_link_timeout_s`보다 오래 끊겼다 복구되면 변화 보고 전체 재송신 | 사용자 시나리오, 플러그인 개발 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-16 | `952fc09` | TC-QA-158~163, DEC-088~091 | QA 28차: A-GRA 4종 외부 교환(XSD 실패 0), 승인 흐름, 링크 복구 재송신, 늦은 구독 마지막 값, 결정론, Monitor `bridge=` 통과. D-15·D-26·O-16·O-19·O-20 해소, O-17 결정됨. 승인·TrackShare 시연 시나리오 `qa/scenarios/qa_agra28.json` | 개발 시험, Gateway 사용 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-16 | `4b0a79b` | O-45, DEC-088 | 시작 계획(`mission_plan`)의 미지원·잘못된 작업을 첫 틱에 REJECTED(unsupported)로 한 번 보고. 실행 중 계획·C2 명령과 같은 규칙 | 사용자 시나리오 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-16 | `36a76b4` | IMP-UI-077~083, TC-UI-065~073, DEC-013 | 우클릭 지점 지면 표지, 임무 도형 깜빡임 방지, 선택 해제 시 메뉴·미전송 초안 정리. 지도에 기체별 현재 행동 표시(목표점 o·대시선, 옅은 선회원, 타격 표적 x·대시선, 영역 윤곽). GCS가 아는 작업(TaskStatus + `swarm/<gcs>/tx/**`·`sim/ctrl/scenario`)만 쓴다. 툴바에 표시 토글 | UI 사용(WP5가 05_ui 갱신) | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418`; 05_ui 개별 기능은 WP5 `9811565` |
| 2026-11-17 | `aa47dbd` | DEC-093, REQ-STD-001 | AMS-GRA 요구 적용성 표(`docs/46`, 224건: 해당 2·부분 28·해당없음 194) 추가. AMS-GRA는 차용 유지, 준수 주장 없음. 점검 기준 C7·§4 한계 갱신 | 표준 점검(문서 도구 결과와 함께) | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-17 | `6e0dd5c` | TC-QA-164~172, DEC-092, DEC-093 | QA 29차: 표준 적합성 점검 도구 `qa/conformance/`와 보고서 `docs/45`. C4 통과, C1·C2·C3·C5·C6 실패(D-35~39), C7 정보, 2회 판정 같음. 신규 관찰 O-47~50 | 표준 점검(도구 사용법은 docs/44 §5) | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-17 | `3bc27f5` | O-50, DEC-040, DEC-044 | 계약 §3.2 키 표에 Agent 런타임 구독(`sim/clock/done/*`, `sim/ctrl/cmd`, `swarm/<e>/rx/**`)을 본문 §3.3과 맞게 적음. 문구 정정 | 없음 | 해당 없음 | |
| 2026-11-18 | `9538a3e` | DEC-094, DEC-095, REQ-STD-001 | C1에서 기체 내부 STD 메시지를 Gateway 범위 밖으로 구분(D-38). 점검 이력표(`history.jsonl`, `docs/47`) 규칙과 필드를 docs/44 §6에 추가 | 표준 점검(이력표 읽는 법) | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-18 | `57cd33b` | TC-QA-173~177, DEC-094, DEC-095 | QA 30차: C1 기체 내부 STD 범위 구분, 점검 이력 `history.jsonl`·`docs/47` 생성(29차 소급 1행) | 표준 점검(이력표 읽는 법, docs/44 §6) | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-18 | `383f597` | IMP-GW-029~031, TC-GW-035~038 | WP9: 모르는 기체 외부 명령 거부(D-35), UCI 시각 = 기준 시각 + 모의 시각과 `--sim-epoch`(D-36), external_c2 구독 선언 15흐름(D-39) | Gateway 옵션 `--sim-epoch` | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-18 | `f1f632a` | IMP-AGT-051, TC-AGT-139~141 | WP3: 끝 상태에 이른 FlightCommand ID 재사용 금지, 편대 추종기가 리더 정보 없으면 명령 안 냄(D-37) | 없음 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-18 | `a1c8a57` | DEC-096, OPN-069, OPN-070 | 계약 §3.2 `sim/ctrl/scenario` 구독자에 Gateway(읽기만). 모의 시각 기준 시각 OPN-070 미결 등록 | 없음 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-18 | `9fb27f5` | TC-QA-178, DEC-092, DEC-095 | QA 31차 재점검(2ee7ebb, 2회 같음): C1·C2·C3·C4·C6 통과, C5 실패(O-47만), C7 정보. D-35~39 해소. docs/47 실행 이력 2행 | 없음 | 해당 없음 | |
| 2026-11-19 | `da9287c` | DEC-097, O-47, REQ-STD-001 | 외부 명령 상태를 UCI Command-2 상태 기계로: ACCEPTED·REJECTED·CANCELED 끝 상태, 끝 상태 뒤 보고 금지, 첫 보고 CANCELLED 허용. docs/44 C5 명령 상태 행 | 표준 점검(C5 판정 기준) | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-19 | `ee7aad2` | IMP-GW-032, TC-GW-039~041, DEC-097 | WP9: 외부 명령 상태는 ID별 끝 상태 한 번만, 끝 상태 뒤 보고 안 냄. 재기동 뒤 동작은 gateway/README | 없음 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-19 | `095abb3` | TC-QA-179~181, DEC-097 | QA 32차 준비: C5 외부 명령 전이 표를 Command-2로, 내부 첫 보고 CANCELLED 허용(O-47 해소) | 없음 | 해당 없음 | |
| 2026-11-19 | `d51ef12` | TC-QA-182~183, DEC-095, DEC-097 | QA 32차 재점검(e91a5fe, 2회 같음): C1~C6 통과, C7 정보. O-47 해소(기준 변경), D-40 해소. docs/47 실행 3행, 발견 추적에 해소 원인 열 | 표준 점검(이력표의 해소 원인 열) | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-20 | `e872a09` | DEC-098, OPN-070, IMP-API-024, TC-API-010 | 계약 0.20.0: 모의 시각 기준 `RunSpec.epoch_utc_us`(시나리오 JSON `run.epoch_utc`), 계약 §1 시간 규칙 | 시나리오 작성(`run.epoch_utc`), 시각 해석 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-20 | `553e539` | IMP-SCN-012, TC-SCN-015~016, DEC-098 | WP7: 시나리오 JSON `run.epoch_utc`(ISO 8601, 시간대 필수) ⇄ `RunSpec.epoch_utc_us` | 시나리오 작성(`run.epoch_utc`) | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-20 | `a16c074` | IMP-GW-033, TC-GW-042~043, DEC-098 | WP9: UCI 시각 기준 = `--sim-epoch` > 시나리오 `epoch_utc_us` > 첫 메시지, 첫 메시지 기준 뒤 시나리오 값이 오면 바꿈(`epoch_changed`) | Gateway `--sim-epoch` 설명 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-20 | `38f05d3` | IMP-CORE-031, TC-CORE-046, DEC-098 | WP1: Core가 시나리오 적재·Reset 때 `epoch_utc_us`가 비면 벽시계 UTC로 채워 `sim/ctrl/scenario`로 발행. msvc ctest 74/74, mingw·linux 미빌드 | 없음 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-20 | `6bac00f` | TC-QA-184~186, DEC-098 | QA 33차: 계약 0.20.0 뒤 재점검 C1~C6 통과·C7 정보, C3 시각 기준 확인(epoch 차 2.4e-7 s, epoch_changed 0) 추가, docs/47 계약 열·4번째 실행 | 없음 | 해당 없음 | |
| 2026-11-20 | (이 커밋) | DEC-098 | PM: docs/44 C3에 시각 기준(DEC-098) 대조 행, §5에 점검 전 빌드 조건(msvc-release Core, gen_proto) | 없음 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-21 | (이 커밋) | OPN-071, DEC-002, DEC-022 | PM: OPN-071 등록(A-GRA L1 DDS 요구와 DEC-002 충돌, 제안 보류). WSL Ubuntu 24.04 GCC 13 linux-debug·release 확인: `dynamics/` 기본 인자 `= {}` 컴파일 오류(WP2), 우회 시 ctest 73/74, logger 골든 해시가 protobuf 버전(3.21 vs 7.36)에 따라 다름(WP7) | 없음 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-21 | (이 커밋) | DEC-099, OPN-071 | PM: DEC-099 등록(A-GRA L1 DDS 요구에 맞춘 미들웨어 변경 보류, DEC-002 유지), OPN-071 해소, docs/44 §4 한계에 DEC-099 표시 | 없음 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-21 | `d56b0a7` | IMP-LOG-013, TC-LOG-012, DEC-022 | WP7: logger 골든 시험이 파일 바이트 대신 메시지 내용을 해시해 protobuf 버전과 무관, msvc·linux 통과 | 없음 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-21 | `74130c6` | IMP-DYN-010, TC-DYN-016, DEC-022 | WP2: GCC 기본 인자 `= {}` 오류를 위임 생성자로 수정. 병합 뒤 WSL Ubuntu 24.04 GCC 13 linux-debug·linux-release 모두 컴파일 오류 0, ctest 75/75 (msvc-debug 75/75, WP2 세션 확인) | 없음 | 완료 | 국문 반영 `a4167c5`; 영문 반영 `0b44418` |
| 2026-11-22 | `42c7e06` | DEC-044, QA O-50 | WP0: 계약 §3.2 `swarm/<dst>/rx/<iface>/<msg>` 구독자 칸에 Agent 런타임의 `swarm/<dst>/rx/**` 구독을 명시(문구 정정, 계약 버전 유지). O-50의 나머지 두 키는 3bc27f5에서 반영됨 | 개발자 매뉴얼 버스 키 표 | 완료 | 국문 반영 `8ce186c`; 영문 반영 `19ae0d0` |
| 2026-11-22 | (이 커밋) | DEC-088~099 | 병합: 매뉴얼 미처리 30행 반영(국문 `a4167c5`, 영문 `0b44418`, 반영 26·확인만 4) | 없음 | 해당 없음 | |
| 2026-11-22 | `09e3a29` | IMP-LOG-014, TC-LOG-013, DEC-022 | WP7: mcap 대체 경로에 WIN32일 때 `MCAP_PUBLIC=` 정의(mingw 링크 오류). 병합 뒤 MSYS2 UCRT64 GCC 16.2 mingw-debug·mingw-release ctest 75/75 | 없음 | 완료 | 국문 반영 `8ce186c`; 영문 반영 `19ae0d0` |
| 2026-11-22 | (이 커밋) | DEC-022 | WP0: 계약 §7.2 MSYS2·Ubuntu mcap 헤더를 vcpkg와 같은 2.2.0 태그로 고정 | 개발자 매뉴얼 환경 설치 | 완료 | 국문 반영 `8ce186c`; 영문 반영 `19ae0d0` |
| 2026-11-22 | `e131006` | DEC-044, DEC-098, QA O-50 | 병합: QA 34차 표준 적합성 재점검 C1~C6 통과·C7 정보, O-50 해소(점검 도구가 §3.2 구독자 칸의 구독 키를 읽어 보충 허용 없음). 열린 관찰 16건 | 없음 | 해당 없음 | |
| 2026-11-22 | (이 커밋) | DEC-098 | WP0: docs/44 C3 시각 기준 행에 카운터 확인은 epoch 일치 확인과 함께 판정한다는 문구와 이유 추가(QA 34차 §43.5) | 없음 | 해당 없음 | |
| 2026-11-22 | (이 커밋) | DEC-100, OPN-072, QA O-49 | WP0: 계약 0.21.0. Agent 런타임은 맡은 기체마다 수신·탑재 키를 따로 구독, 엔티티 자리 와일드카드 금지 | 개발자 매뉴얼 버스 키 표, Agent 런타임 설명 | 완료 | 국문 반영 `8ce186c`; 영문 반영 `19ae0d0` |
| 2026-11-22 | `cd5fce4` | IMP-AGT-052, TC-AGT-142, DEC-100 | 병합: WP3 Agent 기체별 구독(100대 구독 700개, 와일드카드 경로 제거, IMP-AGT-043 대체). P1 Logger 켬 11.20배(변경 전 12.23배, 기준 10배) | 개발자 매뉴얼 Agent 런타임 구독 설명 | 완료 | 국문 반영 `8ce186c`; 영문 반영 `19ae0d0` |
| 2026-11-22 | `255e8ba` | DEC-022, DEC-100 | 병합: 매뉴얼 미처리 5행 반영(국문 `8ce186c`, 영문 `19ae0d0`, 반영 5) | 없음 | 해당 없음 | |
| 2026-11-22 | (이 커밋) | DEC-101~104, OPN-073~076, QA O-2·O-34·O-36·O-46·O-48 | WP0: 계약 0.22.0. 링크 복구 재보고·복구 유지 시간, Datalink 링크별 순서 보장, 플러그인 API `swarm_api.geo`·`racetrack`, 승인 흐름 시험용 MA | 개발자 매뉴얼 플러그인 API·데이터링크·링크 상실 행동, 사용자 매뉴얼 링크 상실 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-22 | `aa1df7b` | IMP-UI-084, TC-UI-074~075, QA O-7 | 병합: WP5 지도 타일 탐지 404가 콘솔 오류로 남지 않음 | 없음 | 해당 없음 | |
| 2026-11-22 | `aeee480` | IMP-LNK-027, TC-LNK-033~035, DEC-102, QA O-46 | 병합: WP4 링크별 송신 순서 보장(도착 = max(표본, 같은 링크 직전 도착)) | 개발자 매뉴얼 데이터링크 판정 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-22 | `38924be` | IMP-GW-034, TC-GW-044~046, QA O-13 | 병합: WP9 접속 즉시 외부 명령 구독, 준비 전 수신분 최대 256건 보관 뒤 처리. 재기동 손실 회당 10~11건 → 2~3건, 남은 손실은 외부 재전송 책임 | 사용자 매뉴얼 Gateway 재기동 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-22 | `78be66e` | IMP-AGT-053~057, TC-AGT-143~147, DEC-101, DEC-103, DEC-104, QA O-2·O-28·O-34·O-36·O-37·O-48 | 병합: WP3 `swarm_api.geo`·`racetrack` 공개, 링크 복구 재보고·복구 유지 5 s(재개가 약 5 s 늦어짐), 승인 흐름 시험용 MA `approval_demo`, flocking EXECUTING. O-37은 설계대로(문안은 agent 보고) | 개발자 매뉴얼 플러그인 API, 사용자 매뉴얼 링크 상실 행동(O-37 문안 포함), 알고리즘 목록 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-22 | (이 커밋) | DEC-104, 계약 0.22.0 | WP0: `swarm_api.CONTRACT_VERSION`·pyproject 0.22.0, 추적표 갱신 | 없음 | 해당 없음 | |
| 2026-11-23 | `6fd1c23` | DEC-086, DEC-100, TC-QA-190~192 | 병합: QA 35차 P1 재측정. 규칙상 12회 10.21배(1.96 ms) 통과·여유 2%, 조용한 상태 11.15배(1.79 ms), DEC-087 대비 +0.18 ms. 원인은 `swarm/<id>/rx/**` 기체별 구독의 발행 경로 계산 비용 | 개발자 매뉴얼 성능 수치 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-23 | (이 커밋) | OPN-077 | WP0: P1 여유 축소 대응 OPN 등록(정확한 키 구독, declare_publisher) | 없음 | 해당 없음 | |
| 2026-11-23 | `bbbcbf2` | TC-QA-193~199, QA O-2·7·13·28·34·36·37·45·46·48·49·51 | 병합: QA 36차. 관찰 9건 해소, O-36·O-37 결정됨, O-51 신규. 열린 관찰 6건(타이밍 5, O-51). RESUME 재개 +5.00 s 실측 | 사용자 매뉴얼 링크 상실(재개 지연, 재보고 시점) | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-23 | (이 커밋) | DEC-105, OPN-078, QA O-51 | WP0: 계약 0.23.0. 기본 MA 복구 확정에 Heartbeat 간격 조건 `lost_link_recover_gap_s`(기본 2 s) | 개발자 매뉴얼 링크 상실 행동, 사용자 매뉴얼 MA 변수 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-23 | `34c75a6` | DEC-105, IMP-AGT-059, TC-AGT-149 | 병합: WP3 기본 MA `LinkMonitor` 복구 간격 조건(기본 2 s). Heartbeat 1건 뒤 끊기면 2.02 s에 대기 버림. OPN-077(A) 정확 키 패치는 Logger 끔 ControlOutput 1회째 +39%로 미채택(측정 잡음 큼) | 사용자 매뉴얼 MA 변수 `lost_link_recover_gap_s`(확정에는 2 s 이하 간격으로 5 s 이상 수신) | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-24 | `5363a2a` | TC-QA-200~206, OPN-077, QA O-3·30·31·43·44·51·52 | 병합: QA 37차. OPN-077(A) 정확 키 구독은 P1 +0.17 ms로 미채택. (가) 판정 조건 10.90배(1.835 ms), DEC-087 대비 +0.23 ms. O-51 실스택 해소, O-3·O-30 재현 안 됨, O-31·43·44 남음, O-52 신규(`report_activity` 5.3~5.9 ms) | 개발자 매뉴얼 성능 수치 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-24 | (이 커밋) | OPN-077 | WP0: OPN-077에 QA 37차 (A) 결과와 O-52 우선 판단 기록 | 없음 | 해당 없음 | |
| 2026-11-24 | (이 커밋) | OPN-077, IMP-API-025, TC-API-011, QA O-52 | WP0: Python `ZenohBus.put`이 키별 선언 발행자를 재사용(OPN-077(B)). O-52 원인(DEC-100 뒤 Agent 자기 구독 705개로 put마다 경로 계산)에 대해 tx put 약 40 → 9 µs. Bus 프로토콜·QoS 변경 없음 | 개발자 매뉴얼 버스 성능 메모 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-24 | (이 커밋) | OPN-079~084 | WP0: A-GRA 대비 MA 보완 항목 등록(MS 임무 MA, 리더 선출, 탐색 패턴, 탐지 공유 활용, 패키지 관리 대응, 나머지 후보 메시지) | 없음 | 해당 없음 | |
| 2026-11-24 | (이 커밋) | DEC-106, OPN-079 | WP0: 기본 MA MS 임무 수행 결정(`PayloadTasker`: 센서 지향, Track, Jam, Strike, 링크 상실 중 처리). 계약 변경 없음 | 사용자 매뉴얼 기본 MA 작업 종류·MA 변수 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-24 | `9033cfa` | OPN-079~084, DEC-106 | 병합: 편대 전장 운용 시나리오 S1~S6(`docs/50_operational_scenarios.md`), 시나리오 × A-GRA 기능 대응 표, 보완 우선순위 근거 | 사용자 매뉴얼 시나리오 예시(선택) | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-24 | (이 커밋) | OPN-085~088 | WP0: A-GRA 공개 zip 대조 결과 등록(외부 데이터 봉투, 6.0a 오류·확인 응답, 계획 변경 알림, 시험 하네스). `docs/44` §4 한계에 대조 결과·Change Log 근거·VI 배포 표기 취급 추가 | 없음 | 해당 없음 | |
| 2026-11-24 | `7e245df` | IMP-AGT-060, DEC-106 | 병합: WP3 기본 MA MS 임무 수행 `PayloadTasker`(waypoint·formation 리더의 센서 지향, Track, Jam, Strike), 새 MA 변수 `track_standoff_m`·`track_acquire_timeout_s`·`track_lost_s`·`strike_range_m`, 예제 `ms_tasks_demo_7.json`, TC-AGT-150~157 | 사용자 매뉴얼 기본 MA 작업 종류·MA 변수 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-24 | (이 커밋) | OPN-089, DEC-107 | WP0: 자기 재밍 등록·결정(재머 소유 기체의 수신만 면제, 다른 수신은 DEC-028대로). 계약 변경 없음 | 사용자 매뉴얼 재밍 판정 설명 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-24 | `98c095d` | IMP-LNK-028, DEC-107 | 병합: WP4 재밍 판정에서 재머 소유 기체 수신 면제(수신 판정·link/state 공통), TC-LNK-036 | 사용자 매뉴얼 재밍 판정 설명 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-24 | `7a4874a` | OPN-077, O-52, O-53 | 병합: QA 38차(docs/21 §47), IMP-API-025 P1 비교·O-52 해소·O-30 재개·O-53 신규, TC-QA-207~212 | 없음 | 해당 없음 | |
| 2026-11-24 | (이 커밋) | DEC-108, OPN-077, OPN-090, DEC-109, IMP-API-026 | WP0: OPN-077을 발행자 캐시로 해소(DEC-108). 늦게 붙은 참여자의 시나리오 조회(DEC-109, 계약 0.24.0): 버스 조회 API `serve`·`get`(C++·Python), `docs/10` 시나리오 배포 절·키 표 | 사용자 매뉴얼 버스 API·시나리오 배포 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-24 | (이 커밋) | OPN-085, OPN-088 | WP0: A-GRA 하네스 1.2.2.a 실행 결과 반영(봉투 인코딩·규칙, 토픽·본문, 목적지 필터·신호 Ack, 5.0a 대 6.0a 차이, 연결 요건) | 없음 | 해당 없음 | |
| 2026-11-24 | (이 커밋) | OPN-091~094 | WP0: A-GRA 하네스 후속 등록(Gateway STOMP 전송 백엔드, SystemNotification·QueryDataRequest 지원, 기체 내부 인터페이스 시험, 하네스 배포 조건) | 없음 | 해당 없음 | |
| 2026-11-24 | (이 커밋) | DEC-110~113, OPN-085, OPN-091~093 | WP0: 하네스 STOMP 전송 백엔드(5.0a 기준), 봉투를 STOMP·LA-CAL 두 경로에, QueryDataRequest Gateway 캐시 응답, 기체 내부 인터페이스 시험 어댑터 결정 | 사용자 매뉴얼 Gateway 전송 백엔드·하네스 시험 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-24 | `4d8d6d3` | IMP-CORE-032, DEC-109 | 병합: WP1 Core가 `sim/ctrl/scenario` 조회에 마지막 발행본(같은 바이트·encoding)으로 응답, TC-CORE-047 | 없음 | 해당 없음 | |
| 2026-11-24 | `9714604` | TC-QA-213, DEC-109 | 병합: QA C3 시각 기준 = 시나리오 조건, 반복 실행 C3 합산, `docs/44` C3 문구 | 없음 | 해당 없음 | |
| 2026-11-24 | `bba9368` | IMP-GW-035~038, DEC-109~112 | 병합: WP9 Gateway 시작 시 시나리오 조회, 외부 교환 봉투(LA-CAL 경로, CLI 기본 켬), 시험 하네스 STOMP 경로, QueryDataRequest 응답, TC-GW-047~065. 실하네스 조회 시험 0/23(CANCEL 요청) | 사용자 매뉴얼 Gateway 실행 옵션(`--envelope`, STOMP 경로)·하네스 시험 | 완료 | 국문 반영 `f767bb5`; 영문 반영 `c421b2f` |
| 2026-11-24 | `c4b6eb9` | IMP-GW-039, DEC-112, OPN-088 | 병합: WP9 QueryDataRequest 응답 6.0a 상태 뜻 정리(거부는 REJECTED 한 건, SystemID 비필터, 쪽 나눔, ResultsInNative 원래 메시지 전달, CANCEL UNKNOWN_ID), TC-GW-066~069. 실하네스 시드 1 23/23·시드 42 0/23, OPN-088에 하네스와의 차이 기록 | 없음 | 해당 없음 | |
| 2026-11-24 | `f6c3ff2` | TC-QA-214~220, DEC-109, DEC-111, DEC-112, OPN-095 | 병합: QA 39차. 봉투 켬·끔·Gateway 늦게 붙음 적합성 C1~C6 통과, 결정성 5종×3 통과, P1 판정 구성 10.57배(배경 부하 전 10.94배). O-53 해소, O-54를 OPN-095로 등록 | 없음 | 해당 없음 |  |
| 2026-11-24 | (이 커밋) | DEC-114, OPN-094, OPN-088 | WP0: 하네스 배포 조건 결정(저장소 미포함, QA는 로컬 설치 시 선택 실행). 하네스 사용 기준·범위·한계 문서 `docs/48_agra_test_harness.md` 추가, `docs/44` §4에서 연결 | 사용자 매뉴얼 하네스 시험(로컬 설치 전제, 결과 표기 규칙) | 완료 | 국문 반영 `0a331b0`; 영문 반영 `3ecf29f` |
| 2026-11-24 | `c2175a2` | DEC-101~112 | 병합: 매뉴얼 미처리 18행 반영(국문 `f767bb5`, 영문 `c421b2f`, 반영 18) | 없음 | 해당 없음 | |
| 2026-11-24 | `23aa291` | DEC-114 | 병합: 매뉴얼 하네스 사용 기준 반영(국문 `0a331b0`, 영문 `3ecf29f`, 반영 1) | 없음 | 해당 없음 | |
| 2026-11-24 | (이 커밋) | DEC-106, DEC-107, OPN-080~084 | WP0: 운용 시나리오 S1~S6 수행률 정적 판정(`docs/51_scenario_feasibility.md`). 시스템 87%(40/46), UI만으로 65%(17/26). UI 보완 후보와 `docs/50` 상태 열의 갱신 필요 사항 | 없음 | 해당 없음 | |
| 2026-11-24 | (이 커밋) | DEC-106, DEC-107, IMP-AGT-060 | WP0: `docs/50` 운용 시나리오의 기능 상태 표·미구현 요약·단계 기대 결과를 0.24.0 기준으로 갱신(Track·Jam·Strike·센서 지향 구현됨, 재머 소유 기체 면제, 항로점 정찰 지향 없음, 실행 중 TrackTask 발령 수단 없음) | 사용자 매뉴얼 시나리오 예시(선택) | 해당 없음 | |
| 2026-11-24 | (이 커밋) | OPN-096 | WP0: 발사 뒤 유도 객체 상태 외부 보고(`TimeToImpact` 필수, proto 없음) 열린 문제 등록 | 없음 | 해당 없음 | |
| 2026-11-24 | `9c9a9ee` | IMP-AGT-061, TC-AGT-158~164, DEC-113 | 병합: WP3 하네스 MA-VI·MA-MS 시험 어댑터(기본 꺼짐, `--harness-stomp`). 실하네스 MA-VI 19/36(SUT 출력 6), MA-MS 34/53(SUT 출력 1) | 사용자 매뉴얼 Agent 명령줄(선택) | 완료 | 국문 반영 `989697a` (`04_run`, `08_wp/agent`, `04_ma_plugin`, `01_install`, `43_architecture_views`); 영문 반영 `a8319e3` |
| 2026-11-24 | `191a978` | IMP-GW-040, TC-GW-070~073, OPN-096 | 병합: WP9 운용자 MIL-STD-6016 번호표(`--codes`, 기본 비움)로 탑재 Hardpoint·트랙 Platform 싣기. 저장소에 번호 없음 | 사용자 매뉴얼 Gateway 설정(선택) | 완료 | 국문 반영 `989697a` (`09_gateway`, `08_wp/gateway`); 영문 반영 `a8319e3` |
| 2026-11-24 | `1f2f147` | IMP-UI-085~093, TC-UI-076~085 | 병합: WP5 운용 시나리오 UI 보완 7항목(재밍·추적 탭, 승인 패널, 고장 주입, 취소·작업별 정책, 다각형 영역, 수신 정보 표시, 교전 기준 배포) | 사용자 매뉴얼 UI 조작 | 완료 | 국문 반영 `989697a` (`05_ui`, `08_wp/ui`, `03_scenario`); 영문 반영 `a8319e3` |
| 2026-11-24 | `80cc3c2` | IMP-UI-085~093, DEC-106 | WP0: `docs/51` 수행률 재판정(시스템 89%, UI 100%), `docs/50` UI 상태 표시 갱신 | 없음 | 해당 없음 | |
| 2026-11-24 | `1b434e6` | DEC-114, IMP-AGT-061 | WP0: `docs/48` §4.3에 MA-VI·MA-MS 실하네스 결과, §5에 제어 방식 한계 추가 | 없음 | 해당 없음 | |
| 2026-12-02 | `86c434d` | DEC-113, DEC-114 | 병합: QA 40차 A-GRA 하네스 선택 단계(`qa/conformance/agra_harness.py`, `run.py --agra`, MA-VI·MA-MS 실행 로그 분류) 및 워크트리·브랜치 단일화(`wp0-contracts`) | 개발자 매뉴얼 QA (`10_qa`) | 완료 | 국문 반영 `989697a` (`10_qa`); 영문 반영 `a8319e3` |
| 2026-12-02 | `01e8841` | TC-PAY-019, TC-DYN-017, TC-CORE-048, DEC-038, DEC-050, DEC-066, DEC-091, DEC-097, DEC-104 | P0 베이스라인 정합: 전수 검토 보고서(`docs/52`), 코드 결함 수정(Payload·Dynamics·Core·Gateway·UI/Monitor·Examples·Scripts·QA·인프라), 계약·추적표·핵심 문서 불일치 정정 | 영문판 동기화(후속) | 완료 | 국문 `01e8841`·`989697a`(`08_wp/monitor`, `11_troubleshooting`, `03_architecture`, `43_architecture_views` 포함); 영문 반영 `a8319e3` |
| 2026-12-03 | `59bb146` | B-2~B-5, IMP-LNK-029~031, IMP-UI-094~096 | 단기 과제 병합: S1~S6 운용 시나리오 8종·자동 시험(`test_ops_scenarios.py`, `test_dec106_107.py`), Datalink DEM LOS·고장 지연·우선순위 큐, UI 짐벌 카메라·관찰자·UTC·`SystemStatus`, GitHub Actions CI·release `testPresets` | 개괄 §2, 개발 2·8(datalink·ui)·10, 사용자 5 | 완료 | 국문·영문 0.25.0 동기화 |
| 2026-12-03 | `8859b58` | DEC-115~132, CR-GW-004, CR-GW-009, OPN-096 | WP0 계약 0.25.0 동결(`Raft*`, `GroupAssignment*`, `SystemNotification`, `WeaponEngagementZone`, `StrikeActivity.time_to_impact_s`) 및 `gateway/` 루트 uv workspace 통합(DEC-125) | 개괄 §2·§7·§8, 개발 2·7·8(gateway), 사용자 9 | 완료 | 국문·영문 0.25.0 동기화 |
| 2026-12-03 | `433313e` | IMP-AGT-062~070, IMP-PAY-010~011, IMP-CORE-033, IMP-GW-041~046, DEC-115~122, DEC-128~130 | C-2 통합: BT/계획기(`bt_mission`), Raft 리더 재선출, 론모어 탐색, COP 융합·자동 재지정, `GroupAssignment`, `WeaponEngagementZone`(Payload·Core·Agent·Gateway), `SystemNotification`, `flocking` 벡터화·`peer_broadcast_hz`, Gateway 0.25.0 변환기 6종·`MunitionInFlight`·`ApplicableToIDs` 4분기, C5 Request 터미널 불변식 | 개괄 §2·§8, 개발 4·7·8(agent·algorithms·gateway·payload)·10, 사용자 1·3·9 | 완료 | 국문·영문 0.25.0 동기화 |
| 2026-12-04 | `e66cd14` | DEC-127, DEC-128, DEC-130 | 표준 감사 스킬(`.agents/skills/standards-audit`) 1차 실행·발견 5건 해소(`8b8d851`), 계약 0.25.0 실기동 표준 적합성 점검(#16) C1~C6 통과·보고서(`docs/45`)·이력(`docs/47`) 갱신 | 개괄 §2, 개발 10 | 완료 | 국문·영문 0.25.0 동기화 |
| 2026-12-04 | `1213430` | TC-QA-221~224, DEC-121, DEC-124 | QA 41차: 0.25.0 100대 `flocking` 실스택 `peer_broadcast_hz`(5/2/1 Hz) 배속 및 `O-30`·`O-31`·`O-43`·`O-44` 계측, `O-54` 결정됨(`DEC-124`) | — | 해당 없음 | |
| 2026-12-04 | (P3 병합) | DEC-126, IMP-DYN-011, IMP-AGT-073, IMP-SCN-014, TC-DYN-018~020, TC-CORE-050, TC-AGT-178~181, TC-SCN-021 | 로드맵 P3 완료: Aerosonde 6-DoF 강체 동역학(`dof6`), 이중 유도·제어법칙(`dof6_pid` Cascade PID·`dof6_3loop` Three-Loop Topology L1/PN/PNG + Anti-windup·Bumpless), 시나리오 `dof6` 활성화 | 개괄 §2·§8, 개발 8(scenario), 사용자 3 | 완료 | 국문·영문 0.25.0 동기화 |
| 2026-12-04 | `1d565f6` | DEC-135, REQ-DYN-002, REQ-GNC-001 | 6-DoF GNC 설계서(`docs/53_dof6_gnc_design.md`, 방식 B 7-knot·41점 검증) 및 출판용 LaTeX 소스(`docs/gnc/`) 정식 편입, 개발자 매뉴얼 5·6장 연계 | 개발 5, 개발 6 | 완료 | 개발 5·6 국문 연계 `1d565f6`; 영문판 `docs/en/53_dof6_gnc_design.md` 동기화 `3a0ae01` |
| 2026-12-06 | `7588d71`, `dfa1e84` | DEC-133~137, IMP-API-028, IMP-DYN-012~013, IMP-CORE-034~035, IMP-AGT-074, IMP-LNK-032 | 계약 0.26.0: `KinematicState.acceleration_ned_mps2` 확장, 6-DoF ISA 대기밀도·방식 B 게인 스케줄링, 1 Hz `SystemStatus`·`GcsHeartbeat` 50프레임 분산, `5-DoF` 보류/제외(DEC-137) | 개괄 §2·§8, 개발 8(dynamics·core·datalink·agent), 사용자 3 | 완료 | 국문·영문 0.27.0 동기화 |
| 2026-12-06 | `aa6da71`, `f25df42`, `307d62d` | IMP-PAY-012, IMP-AGT-075, IMP-UI-097~098, IMP-SCN-015, TC-QA-225~226 | 무장 Phase 1 통합: WEZ 락온 상한·ISA 항력, 3D WEZ·재접근 재발사·고도매칭·자동무장, UI 공중/지상 타격 메뉴·잔량·미사일 1인칭 시점·TTI 라벨·WEZ 부채꼴 토글, `weapon_engage_demo.json`·실스택 E2E 검증 | 개괄 §2·§8, 개발 8(payload·algorithms·scenario·ui), 사용자 3·5 | 완료 | 국문·영문 0.27.0 동기화 |
| 2026-12-06 | `3590a7f`, `5c7108c`, `ba81aa1`, `ed77500`, `a77b170` | DEC-138, DEC-139, CR-GW-007, IMP-API-029, IMP-SCN-016, IMP-AGT-076~077, IMP-GW-047~049, IMP-PAY-013, IMP-CORE-036, IMP-LNK-033, TC-QA-227~228 | 계약 0.27.0(Phase 2~3): 모기 발사 독립 FPV 예약 슬롯(`deployed_autonomy`/`stowed`/`dormant`/외부 탄두/`fpv_terminal` MA)·실스택 E2E 및 Gateway UCI 정식 3단 작업 흐름(`MA_Task`/`MA_TaskPlan` → `MA_TaskCommand(strike)`·`TaskPlanID`, CR-GW-007 해소) | 개괄 §2·§8, 개발 8(core·payload·datalink·agent·algorithms·gateway·scenario), 사용자 3·9 | 완료 | 국문·영문 0.27.0 동기화 (`3abdd7e`, `e78d436`) |
| 2026-12-07 | `3a0ae01` | DEC-133~135, REQ-DYN-002, REQ-GNC-001 | 6-DoF GNC 설계 명세 영문판 `docs/en/53_dof6_gnc_design.md` 작성 및 영문 개발자 매뉴얼 연계 | 개발 5, 개발 6 (영문) | 완료 | `3a0ae01` |
| 2026-12-07 | `0b0bb72`, `a3b4bd3` | IMP-AGT-078, TC-AGT-186, IMP-SCN-017, TC-SCN-024, TC-QA-229, DEC-126, DEC-133~134 | 협동 분산 경매 MA(`coop_strike`) 및 Aerosonde 6-DoF 군집·무장 시연(`dof6_swarm_strike_demo.json`)·다기체 lockstep 성능 계측(`N=10` 8.34×RT, `N=20` 2.75×RT) 추가 | 개발 8(algorithms·scenario), 사용자 3 | 완료 | 릴리스 노트 `docs/54_release_notes_v027.md` 및 추적 매트릭스 반영 |
| 2026-12-07 | `3809a0b` | DEC-013, DEC-068, DEC-093 | `README.md` 초보자 길잡이 전면 개정 및 항공 도메인 GRA 표준 아키텍처 SVG(`docs/img/architecture-aviation-overview.svg`) 추가 | README | 완료 | `3809a0b` |
| 2026-12-07 | `2f1858d` | DEC-129, DEC-139, CR-GW-007, IMP-GW-050, TC-GW-085 | Gateway `MA_Task(EA)` 재밍 매핑 확장 및 `qa/conformance` C1~C6 `MA_Task(Strike)` 실기동 점검 편입 | 개발 8(gateway), 표준 점검 | 완료 | `2f1858d`, `docs/54_release_notes_v027.md`, `docs/03_traceability.md` |
| 2026-12-07 | `eb43f81` | DEC-133~139, CR-GW-007 | `0.25.0 → 0.27.0` 릴리스 노트(`docs/54_release_notes_v027.md`), `docs/03_traceability.md` Wave 1~3 추적성 및 최종 회귀 마감 | 릴리스 노트, 추적 매트릭스 | 완료 | `eb43f81`, `docs/54_release_notes_v027.md`, `docs/03_traceability.md` |
| 2026-12-10 | `f8a93fb`, `48e0d78`, `f255301`, `9f8736b` | DEC-093, DEC-140, OPN-086, IMP-GW-051, TC-GW-086, DEC-069 | `OpenArsenal` 최신 표준(UCI 2.6·WOSA 3.8·A-GRA 6.0a·OMS 2.5) 국문 규칙 카드·PageIndex(`docs/55_open_arsenal_guide.md`), Gateway `MA_CommErrorReport` 도입·표준 적합성 Run #18 갱신(`OPN-086` 해소), `third_party/agra_lacal` `3cdf7d3` 최신화 | 표준 참고, 개발 8(gateway) | 완료 | `docs/55_open_arsenal_guide.md`, `docs/45_standards_report.md`, `docs/47_conformance_history.md` |
| 2026-12-14 | `2eed1d1`, `db6f1c7`, `7b5b175`, `68460e7`, `e71a401` | DEC-014, CR-GW-006~008, OPN-032, REQ-CFG-001, IMP-UI-099~100, TC-UI-092~094, TC-QA-230~231 | Group A 4-트랙: `DEC-014` 확정·`CR-GW-006~008` 마감, `ui/src/shared/` 공용 유틸 통합 및 GUI 시나리오 편집기 구현, 42차 QA `O-43`·`O-44` 해소·6-DoF 다중 Agent 분할 배속 계측, Raft P2P 브로드캐스트 정합 및 C1 실기동 6종 확장·Run #19(`구현·시험됨 29 / 부분 0`) | 개괄·추적성, 개발 8(ui), 표준 점검 | 완료 | `e71a401`, `docs/02_registry.md`, `docs/03_traceability.md`, `docs/45_standards_report.md` |
| 2026-12-15 | `165d6a4`, `edb8765` | IMP-AGT-079, TC-AGT-187, TC-QA-232~239, DEC-017, DEC-106, DEC-115~119 | 43차 QA: `ReconAction` 정찰 센서 자동 지향 보완, 운용 시나리오 JSON 7종 보정 및 S1~S6·Red MA·Multi GCS 8종 풀스택 E2E 완주 검증(S1 `100%`, 전체 `45.5/46 = 99%`) | QA 보고서, 운용 시나리오 판정 | 완료 | `edb8765`, `docs/21_qa_report.md`, `docs/51_scenario_feasibility.md` |
| 2026-12-15 | (최종 마감 커밋) | DEC-140, IMP-UI-099~100, IMP-AGT-079, TC-QA-230~239 | `qa/gw_ext_client.py` Windows 파일 경합 보강 및 `0.27.0` 릴리스 노트(`docs/54_release_notes_v027.md`)·변경이력(`docs/31_doc_changelog.md`) 전 계층 통합 게이트(Gate 1~5) 검증 마감 | 릴리스 노트, 변경 기록 | 완료 | `docs/54_release_notes_v027.md`, `docs/31_doc_changelog.md` |
| 2026-12-15 | `0f81602` | DEC-068, DEC-093, DEC-114, REQ-STD-001 | GitHub `open-arsenal` 28개 저장소 전수 스캔 동기화(`docs/55_open_arsenal_guide.md`), 공식 표준 적합성 선언서(`COMPLIANCE.md`)·OMS v2.5 Service Contract(`docs/56_oms_service_contract.md`) 작성 및 P3 `la-cal-harness v2026.11.01`(`ead9d6a1`) 블랙박스 실측(`standard` 72/72·48/48, `exhaustive` 72/72·395/395, `CERT LACAL-000001~014` 14/14 PASS) 증빙 반영 | 표준 적합성, OMS 계약 | 완료 | `COMPLIANCE.md`, `docs/56_oms_service_contract.md`, `docs/55_open_arsenal_guide.md` |
| 2026-12-15 | `04513ce` | DEC-068, DEC-114, REQ-STD-001 | OpenArsenal Stage 3 검증 증빙 반영: P2 이기종 LA-CAL(`oms-da-cal v1.0.0`, Go/NATS) 무수정 왕복(송신 4/4·수신 2/2, 오류 0), P4-b `uci-prisma`(`1.0.0`) Docker XSD 시각화(`6,795` 파일·`15.37 GB`), P4-a `uci-optic` GUI 전용 제외, P1 `a-gra-test-harness v6.0`(`52eb3e74`) 공개 이미지 부재 차단 기록 | 표준 적합성, 하네스, OMS 계약 | 완료 | `COMPLIANCE.md`, `docs/48_agra_test_harness.md`, `docs/56_oms_service_contract.md` |
| 2026-12-16 | `f57a51b` | DEC-037, DEC-083 | CI Zenoh 구독 준비 레이스 2건 조치 및 pytest 실패 요약 출력(`--tb=short -ra`) 보강 | 없음 | 해당 없음 | |
| 2026-12-16 | `acc7fda` | REQ-STD-001 | UCI OPTIC(`docs/57_uci_optic_guide.md`)·Prisma(`docs/58_uci_prisma_guide.md`) 실화면 캡쳐 8종(`docs/img/uci_optic_01~04.png`, `docs/img/uci_prisma_01~04.png`) 기반 핵심 사용 가이드 작성 및 `docs/55_open_arsenal_guide.md` 도구 카탈로그 연계 | 표준 도구 가이드 | 완료 | `docs/57_uci_optic_guide.md`, `docs/58_uci_prisma_guide.md`, `docs/55_open_arsenal_guide.md` |
| 2026-12-25 | `d81c32e`, `ffa37cb`, `7f40ca3`, `5c33769`, `2750cad`, `e9ea546`, `407bbc7` | DEC-141, IMP-API-030, IMP-GW-052~057, IMP-AGT-080~082, IMP-CORE-037, TC-QA-240~241, REQ-DYN-001, REQ-NET-001, REQ-PRF-002, REQ-STD-001 | 계약 `0.28.0` 통합 및 44차 QA 마감: 기체 측 DMS(`DataPayloadTx`/`Rx`, S6-8 100%→전체 46/46=100%), `PositionReport`·`MA_FlightCapabilityStatus`·`SubsystemStatus` `uci_also`, Gateway RBAC(`MA_OperatorRole`/`MA_Authorization`), `--lacal-profile oms-da-cal`, `O-54` `sim/ctrl/agent_state` 복구, `O-53` 온디맨드 시나리오 조회(`IMP-GW-057`), 6-DoF 300기 `1.09×RT`(`TC-QA-241`), WSL2 `linux-release` CTest 99/99 및 Win↔WSL2 양방향 분산 E2E(`TC-QA-240`), 표준 적합성 Run #21 C1~C6 전 항목 통과(C1 미구현 2종) 및 4대 REQ 전수 `검증완료` | 표준 적합성, OMS 계약, QA 보고서, 추적 매트릭스, 운용 시나리오 판정 | 완료 | `COMPLIANCE.md`, `docs/56_oms_service_contract.md`, `docs/51_scenario_feasibility.md`, `docs/45_standards_report.md`, `docs/47_conformance_history.md`, `docs/21_qa_report.md`, `docs/03_traceability.md` |
| 2026-12-25 | `ba28eb0` | DEC-141, TC-QA-229 | 계약 `0.28.0` 릴리스 노트(`docs/59_release_notes_v028.md`) 작성 및 `qa/test_dof6_swarm_perf.py` 동시 바인딩 포트 할당(`_free_ports`)·종료 정리 보강(`TC-QA-229` 3/3 재확인) | 릴리스 노트, QA 시험 | 완료 | `docs/59_release_notes_v028.md`, `qa/test_dof6_swarm_perf.py` |
| 2026-12-25 | `6bfd8b8` | IMP-CORE-038, IMP-GW-058, TC-CORE-055, TC-GW-093 | 45차 QA 점검: lockstep 프레임 0 anchor 재설정·Gateway 비블로킹 RX 워커 큐·`Observer` 루프백 `listen` 명시로 `O-31` 해소(`--full` rt 3/3·ls 3/3 `snapshot(4.0 s)` `overruns=0`) 및 `O-30` 미재현 마감 → 열린 QA 관찰 0건 | QA 보고서, 모듈 추적표 | 완료 | `docs/21_qa_report.md`, `core/TRACE.md`, `gateway/TRACE.md` |
| 2026-12-25 | `25477d8` | OPN-097, DEC-002, DEC-093, DEC-099 | `OPN-097` 등록 및 A-GRA MA L1 Cyclone DDS(B안) 상세 설계서(`docs/60_dds_l1_design.md`)·비침투 WSL2 PoC 실측 작성(제품 코드 무수정, Distribution D 비인용) | 설계서, 등록부 | 완료 | `docs/02_registry.md`, `docs/60_dds_l1_design.md` |
| 2026-12-25 | `82b3852` | DEC-142, IMP-API-031, TC-API-016 | `DEC-142` 확정(`1-A, 2-A, 3-B, 4-A, 5-A`) 및 `open_bus` C++/Python 선택적 Cyclone DDS 백엔드(`SWARM_BUS_WITH_DDS=OFF`, `SwarmEnvelope`·`lacal::CalEnvelope` 병행, `agra_lacal` 와이어 호환, C++↔Python 2-프로세스 교차 검증)·CI `dds-linux` 선택 잡 구현 | 계약, 등록부, 설계서, 추적 매트릭스 | 완료 | `docs/02_registry.md`, `docs/03_traceability.md`, `docs/10_contracts.md`, `docs/60_dds_l1_design.md` |
| 2026-12-25 | `d3c78aa` | DEC-142 | GitHub Actions CI 5개 잡(`python-test`, `gateway-test`, `ui-test`, `cpp-linux`, `dds-linux`) 및 기본 Linux LTS 기준을 Ubuntu 26.04 LTS(`cyclonedds-dev 0.10.5`, 24.04 LTS 호환 유지)로 상향 | CI, 계약, 설계서 | 완료 | `.github/workflows/ci.yml`, `docs/10_contracts.md`, `docs/60_dds_l1_design.md` |
| 2026-12-25 | `67fae9f` | DEC-142, IMP-LNK-034, IMP-AGT-083, IMP-GW-059, IMP-LOG-015, TC-LNK-042, TC-AGT-191, TC-GW-094, TC-LOG-014, TC-QA-242 | Phase 2 `--l1-bus dds` 듀얼 버스 연동(`bus`/`api`/`Datalink`/`Agent`/`Gateway`/`Logger`) 및 Ubuntu 26.04 LTS(`cyclonedds 0.10.5`) 실스택 검증 완료(lockstep 100% 비트 결정성, Gateway+LA-CAL 6.0a XSD 왕복, 100기 3-DoF `9.99×RT`·50기 6-DoF `6.84×RT`) | QA 보고서, 설계서, 추적 매트릭스, 모듈 TRACE | 완료 | `docs/21_qa_report.md`, `docs/60_dds_l1_design.md`, `docs/03_traceability.md`, `{datalink,agent,gateway,logger}/TRACE.md` |
| 2026-12-25 | `4b98a6e` | IMP-API-032, TC-API-017, DEC-022, REQ-NET-001 | 타 PC·OS 이식성 정비: `swarm.env` 설정 체계, `scripts/swarm_env.py`, 대표 경로 자동 탐색→미발견 항목만 질의 CLI & `tkinter` GUI `scripts/env_setup.py`, 4개 스크립트 하드코딩 절대경로 제거, 이식 설치 매뉴얼(`docs/61_portable_setup.md`) 작성 | README, 계약 §7, 이식 매뉴얼, 추적 매트릭스 | 완료 | `docs/61_portable_setup.md`, `README.md`, `docs/10_contracts.md`, `docs/03_traceability.md` |
| 2026-12-25 | (본 커밋) | DEC-013, DEC-014, REQ-BHV-001~003 | 1단계 경량 독립 군집 알고리즘 실험실(`experiments/swarm_alg_lab/`: CBBA·충돌회피 3종 ORCA/APF/CBF·VFG 3종·Flocking 4종 Reynolds/Olfati-Saber/Cucker-Smale/ADD 마할라노비스·한국형 Hybrid ACS+APF+VFG, 30/30 PASS) 및 검증된 원문헌 9편(DOI) 근거 명세서(`docs/62_swarm_algorithms_lit.md`) 구축 | 알고리즘 근거문헌 명세서 | 완료 | `docs/62_swarm_algorithms_lit.md`, `experiments/swarm_alg_lab/` |
