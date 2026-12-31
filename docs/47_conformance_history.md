# 표준 점검 이력 (DEC-095)

이 문서는 `qa/conformance/history.py`가 `qa/conformance/history.jsonl`과 git 기록으로 만든다(손으로 고치지 않는다). 기준은 [44_standards_conformance.md](44_standards_conformance.md) §6이고, 마지막 실행의 상세 결과는 [45_standards_report.md](45_standards_report.md)에 있다.

## 1. 실행 이력

실행마다 한 행. 판정이 이전 실행과 다르면 굵게 쓰고 이전 판정을 괄호에 적는다. 기준 커밋은 그 실행 시점에 `docs/44`를 마지막으로 바꾼 커밋, 도구 커밋은 `qa/conformance/`(이력 파일 제외)를 마지막으로 바꾼 커밋이다. 원자료에 없는 값은 '미확인'이다.

| # | 날짜 | 결과 폴더 | 대상 커밋 | 계약 | 기준 커밋 | 도구 커밋 | 시드 | 반복 | C1 | C2 | C3 | C4 | C5 | C6 | C7 | 발견 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2026-11-17 | `qa/out/conformance/2026-11-17` | `b80a848` | 0.19.0 | `aa47dbd` | `b80a848` | 20261117 | 2 | 실패 | 실패 | 실패 | 통과 | 실패 | 실패 | 정보 | D-35, D-36, D-37, D-38, D-39, O-47, O-48, O-49 |
| 2 | 2026-11-18 | `qa/out/conformance/2026-11-18` | `2ee7ebb` | 0.19.0 | `9538a3e` | `7110c67` | 20261117 | 2 | **통과** (← 실패) | **통과** (← 실패) | **통과** (← 실패) | 통과 | 실패 | **통과** (← 실패) | 정보 | O-47, O-48, O-49 |
| 3 | 2026-11-19 | `qa/out/conformance/2026-11-19` | `e91a5fe` | 0.19.0 | `da9287c` | `e91a5fe` | 20261117 | 2 | 통과 | 통과 | 통과 | 통과 | **통과** (← 실패) | 통과 | 정보 | O-48, O-49 |
| 4 | 2026-11-20 | `qa/out/conformance/2026-11-20` | `cc8ddcc` | 0.20.0 | `da9287c` | `cc8ddcc` | 20261117 | 2 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | O-48, O-49 |
| 5 | 2026-11-22 | `qa/out/conformance/2026-11-22` | `0d70268` | 0.20.0 | `a2aa607` | `0d70268` | 20261117 | 2 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | O-48, O-49 |
| 6 | 2026-11-23 | `qa/out/conformance/2026-11-23` | `c86563d` (dirty) | 0.22.0 | `0faf629` | `0d70268` | 20261117 | 2 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | 없음 |
| 7 | 2026-11-24 | `qa/out/conformance/2026-11-24` | `4b70012` (dirty) | 0.23.0 | `0faf629` | `0d70268` | 20261117 | 2 | 통과 | 통과 | **실패** (← 통과) | 통과 | 통과 | 통과 | 정보 | O-53 |
| 8 | 2026-11-24 | `qa/out/conformance/2026-11-24b` | `4b70012` (dirty) | 0.23.0 | `0faf629` | `0d70268` | 20261117 | 2 | 통과 | 통과 | **통과** (← 실패) | 통과 | 통과 | 통과 | 정보 | O-53 |
| 9 | 2026-11-24 | `qa/out/conformance/2026-11-24-late` | `fdcc245` | 0.24.0 | `9714604` | `fdcc245` | 20261117 | 3 | 통과 | 통과 | **실패** (← 통과) | 통과 | **실패** (← 통과) | 통과 | 정보 | 없음 |
| 10 | 2026-11-24 | `qa/out/conformance/2026-11-24-raw` | `fdcc245` (dirty) | 0.24.0 | `9714604` | `fdcc245` | 20261117 | 1 | 통과 | 통과 | **통과** (← 실패) | 통과 | **통과** (← 실패) | **실패** (← 통과) | 정보 | 없음 |
| 11 | 2026-11-24 | `qa/out/conformance/2026-11-24-env` | `fdcc245` (dirty) | 0.24.0 | `9714604` | `fdcc245` | 20261117 | 5 | 통과 | 통과 | 통과 | 통과 | 통과 | **통과** (← 실패) | 정보 | 없음 |
| 12 | 2026-11-24 | `qa/out/conformance/2026-11-24-late2` | `e012aab` (dirty) | 0.24.0 | `9714604` | `e012aab` | 20261117 | 3 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | 없음 |
| 13 | 2026-11-24 | `qa/out/conformance/2026-11-24-raw2` | `e012aab` (dirty) | 0.24.0 | `9714604` | `e012aab` | 20261117 | 1 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | 없음 |
| 14 | 2026-11-24 | `qa/out/conformance/2026-11-24-env2` | `e012aab` (dirty) | 0.24.0 | `9714604` | `e012aab` | 20261117 | 3 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | 없음 |
| 15 | 2026-11-24 | `qa/out/conformance/2026-11-24-agra` | `f559697` (dirty) | 0.24.0 | `f559697` | `e012aab` | 20261117 | 1 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | 없음 |
| 16 | 2026-12-04 | `qa/out/conformance/2026-12-04-v025` | `54fc82e` (dirty) | 0.25.0 | `01e8841` | `54fc82e` | 20261117 | 1 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | 없음 |
| 17 | 2026-12-07 | `qa/out/conformance/2026-12-07-v027` | `a77b170` (dirty) | 0.27.0 | `01e8841` | `54fc82e` | 20261117 | 1 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | 없음 |
| 18 | 2026-12-07 | `qa/out/conformance/2026-12-07-v027-run18` | `48e0d78` (dirty) | 0.27.0 | `01e8841` | `2f1858d` | 20261117 | 1 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | 없음 |
| 19 | 2026-12-14 | `qa/out/conformance/2026-12-14-v027-run19` | `7b5b175` (dirty) | 0.27.0 | `01e8841` | `f255301` | 20261117 | 1 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | 없음 |
| 20 | 2026-12-25 | `qa/out/conformance/2026-12-25-v028-run20` | `2750cad` (dirty) | 0.28.0 | `01e8841` | `ffa37cb` | 20261117 | 1 | 통과 | 통과 | **실패** (← 통과) | 통과 | 통과 | 통과 | 정보 | O-53 |
| 21 | 2026-12-25 | `qa/out/conformance/2026-12-25-v028-run21` | `e9ea546` (dirty) | 0.28.0 | `01e8841` | `e9ea546` | 20261117 | 1 | 통과 | 통과 | **통과** (← 실패) | 통과 | 통과 | 통과 | 정보 | 없음 |
| 22 | 2026-12-26 | `qa/out/conformance/2026-12-26-v029-run22` | `8834a83` (dirty) | 0.29.0 | `01e8841` | `33c6e79` | 20261117 | 1 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | 없음 |
| 23 | 2026-12-30 | `qa/out/conformance/2026-12-30-v030-run23` | `685e578` (dirty) | 0.30.0 | `01e8841` | `1c289d6` | 20261117 | 1 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | 없음 |
| 24 | 2026-12-31 | `qa/out/conformance/2026-12-31-v031-run24` | `998ec46` (dirty) | 0.31.0 | `01e8841` | `1c289d6` | 20261117 | 1 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 정보 | 없음 |

- 실행 1은 결과 폴더의 `result.json`에서 소급 기록했다. git에서 얻은 값: criteria_commit, tool_commit.
- 실행 7: C3 실패는 시작 때 Gateway가 sim/ctrl/scenario보다 기체 보고를 먼저 받아 시각 기준을 바꾼 것이다(O-53, docs/21 §47.4). 원인이 D-36(벽시계 Timestamp)과 다르다 (도구 자동 분류: D-36)
- 실행 8: 그때 도구로는 C3 통과다. run2에서 Gateway가 시나리오를 끝까지 받지 못했다(로그 no scenario epoch yet, epoch_set 0). 38차에 더한 C3 시각 기준 조건(docs/44)으로 다시 판정하면 run2가 C3 실패다(O-53, qa/out/qa38/rejudge) (도구 자동 분류: 없음)
- 실행 9: 봉투 on, Gateway 늦게 붙음(late_gw). run1: query=1 by_query=1 by_subscription=0 duplicate=0 query_none=0 query_error=0; run2: query=1 by_query=1 by_subscription=0 duplicate=0 query_none=0 query_error=0; run3: query=1 by_query=1 by_subscription=0 duplicate=0 query_none=0 query_error=0 (도구 자동 분류: D-36, O-53)
- 실행 9: 39차 도구 오류: Gateway 합류 전 GCS 수신까지 짝지어 C3 위치·Timestamp·상태 짝과 C5 시작 상태가 어긋났다(도구 e012aab에서 고침). 같은 구성 재실행은 2026-11-24-late2. 제품 결함 아님 (도구 자동 분류: D-36, O-53)
- 실행 10: 봉투 off. run1: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0 (도구 자동 분류: 없음)
- 실행 10: 39차 도구 오류: 봉투 끔 외부 클라이언트가 QueryDataRequestStatus를 구독하지 않아 C6가 실패했다(도구 e012aab에서 고침). 재실행은 2026-11-24-raw2 (도구 자동 분류: 없음)
- 실행 11: 봉투 on. run1: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0; run2: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0; run3: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0; run4: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0; run5: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0
- 실행 12: 봉투 on, Gateway 늦게 붙음(late_gw). run1: query=1 by_query=1 by_subscription=0 duplicate=0 query_none=0 query_error=0; run2: query=1 by_query=1 by_subscription=0 duplicate=0 query_none=0 query_error=0; run3: query=1 by_query=1 by_subscription=0 duplicate=0 query_none=0 query_error=0
- 실행 13: 봉투 off. run1: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0
- 실행 14: 봉투 on. run1: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0; run2: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0; run3: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0
- 실행 15: 봉투 on. run1: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0
- 실행 15: A-GRA 하네스 1.2.2.a · MA-C2 208건 · SUT Gateway `--transport stomp --schema-version 005.0a.ASK` 봉투 on · 시드 42: 응답 필요 187건 중 통과 8·실패 179, 응답 불요 21건(통과 0, 점수 아님); 시드 1: 응답 필요 187건 중 통과 33·실패 154, 응답 불요 21건(통과 0, 점수 아님) (C1~C7과 별개)
- 실행 16: 봉투 on. run1: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0
- 실행 17: 봉투 on. run1: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0
- 실행 18: 봉투 on. run1: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0
- 실행 19: 봉투 on. run1: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0
- 실행 20: 봉투 on. run1: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0
- 실행 21: 봉투 on. run1: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0
- 실행 22: 봉투 on. run1: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0
- 실행 23: 봉투 on. run1: query=5 by_query=0 by_subscription=2 duplicate=0 query_none=1 query_error=0
- 실행 24: 봉투 on. run1: query=5 by_query=0 by_subscription=1 duplicate=0 query_none=1 query_error=0

핵심 수치:

| # | C1 | C2 | C3 | C4 | C5 | C6 | C7 |
|---|---|---|---|---|---|---|---|
| 1 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 5 | 수신 9318건·실패 0, 부정 입력 10종 중 버스로 나감 1 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 36.43 s | 구독 12·발행 125키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 6건, 승인 필요 4건 중 위반 0 | 선언 불일치 13, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 2 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 9317건·실패 0, 부정 입력 10종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 12·발행 125키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 2건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 3 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 9312건·실패 0, 부정 입력 10종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 12·발행 125키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 4 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 9311건·실패 0, 부정 입력 10종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 12·발행 125키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 5 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 9311건·실패 0, 부정 입력 10종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 12·발행 125키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 6 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 9311건·실패 0, 부정 입력 10종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 103·발행 125키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 7 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 9311건·실패 0, 부정 입력 10종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.52 s | 구독 103·발행 125키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 8 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 9312건·실패 0, 부정 입력 10종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 103·발행 125키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 9 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 8059건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 1904쌍 최대 차 1.47e-05 rad, Timestamp 변동 5.00 s | 구독 103·발행 122키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 4건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 10 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 9311건·실패 0, 부정 입력 10종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 103·발행 125키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 1, /tap 불일치 1 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 11 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 9313건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 103·발행 125키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 12 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 8084건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 1914쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 103·발행 122키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 13 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 9313건·실패 0, 부정 입력 10종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 103·발행 125키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 14 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 9313건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 103·발행 125키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 15 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4, 실패 0 | 수신 9313건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 103·발행 125키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 16 | XSD 860(MA_ 179), 대응 UCI 30, 송신 20·수신 5, 실패 0 | 수신 9391건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 117·발행 133키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 17 | XSD 860(MA_ 179), 대응 UCI 30, 송신 20·수신 5, 실패 0 | 수신 9390건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 131·발행 133키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 18 | XSD 860(MA_ 179), 대응 UCI 30, 송신 20·수신 5, 실패 0 | 수신 9403건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 131·발행 134키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 19 | XSD 860(MA_ 179), 대응 UCI 30, 송신 20·수신 5, 실패 0 | 수신 9415건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 131·발행 142키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 20 | XSD 860(MA_ 179), 대응 UCI 35, 송신 24·수신 5, 실패 0 | 수신 10465건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.06 s | 구독 131·발행 142키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 21 | XSD 860(MA_ 179), 대응 UCI 35, 송신 24·수신 5, 실패 0 | 수신 10466건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 131·발행 142키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 22 | XSD 860(MA_ 179), 대응 UCI 37, 송신 25·수신 6, 실패 0 | 수신 10468건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 131·발행 145키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 23 | XSD 860(MA_ 179), 대응 UCI 37, 송신 25·수신 6, 실패 0 | 수신 10456건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 2028쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 131·발행 145키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |
| 24 | XSD 860(MA_ 179), 대응 UCI 37, 송신 25·수신 6, 실패 0 | 수신 10469건·실패 0, 부정 입력 14종 중 버스로 나감 0 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s | 구독 131·발행 145키, 허용 밖 0, SIM 포트 메시지 0 | 전이 위반 0건, 승인 필요 4건 중 위반 0 | 선언 불일치 0, /tap 불일치 0 | 버스 직접 열기 0, 진입점 open_bus 6/6, 적용성 해당·부분 30행 중 근거 없음 0 |

## 2. 점검 조건 변경 이력

`docs/44`와 `qa/conformance/`(이력 파일 제외)를 바꾼 커밋. 병합 커밋은 뺀다. 판정이 바뀐 실행 사이에 이 표의 커밋이 있으면 조건 변경 때문일 수 있고, 없으면 제품 변경 때문이다.

| 커밋 | 날짜 | 바뀐 것 | 제목 | 관련 DEC |
|---|---|---|---|---|
| `1c289d6` | 2026-12-26 | 도구(qa/conformance) | DOC/QA: 계약 0.29.0 적합성 점검 Run #22 (C1 부분 0건) 및 README·개괄·추적표 전수 현행화 (REQ-STD-001) | — |
| `33c6e79` | 2026-12-26 | 도구(qa/conformance) | IMP-API-035, IMP-AGT-088~089, IMP-GW-060~061: 계약 0.29.0 MA_PlanModificationRequest 구현·C1 부분 5종 해소 및 UI RBAC/편집기 설계서 작성 (DEC-130, DEC-141, REQ-CFG-001) | DEC-130, DEC-141 |
| `407bbc7` | 2026-12-25 | 도구(qa/conformance) | docs: 44차 QA·표준 적합성(Run #21)·추적성 전항목 검증완료 갱신 (DEC-141, REQ-DYN-001, REQ-NET-001, REQ-PRF-002, REQ-STD-001) | DEC-141 |
| `e9ea546` | 2026-12-25 | 도구(qa/conformance) | IMP-GW-057: Gateway 첫 rx 시 시나리오 온디맨드 1회 조회 및 적합성 하네스 Core-Gateway 직결 보강 (DEC-109, O-53) | DEC-109 |
| `ffa37cb` | 2026-12-17 | 도구(qa/conformance) | IMP-GW-052~056: Gateway DMS·상태보고·RBAC·late-join·oms-da-cal 프로파일 및 C1 집계 수정 (DEC-141, REQ-STD-001) | DEC-141 |
| `68460e7` | 2026-12-14 | 도구(qa/conformance) | QA: Raft P2P 브로드캐스트 정합 및 C1 실기동 부분 6종 커버리지 확장·Run #19 갱신 (DEC-115, DEC-118, DEC-139, REQ-STD-001) | DEC-115, DEC-118, DEC-139 |
| `f255301` | 2026-12-07 | 도구(qa/conformance) | IMP-GW-051: Gateway 외부 오류 보고 MA_CommErrorReport 도입 및 표준 적합성 Run #18 갱신 (DEC-140, OPN-086, REQ-STD-001, TC-GW-086) | DEC-140 |
| `2f1858d` | 2026-12-07 | 도구(qa/conformance) | IMP-GW-050: Gateway MA_Task EA(재밍) 매핑 확장 및 qa/conformance MA_Task(Strike) 실기동 점검 편입 (DEC-129, DEC-139, CR-GW-007, TC-GW-085) | DEC-129, DEC-139 |
| `54fc82e` | 2026-12-04 | 도구(qa/conformance) | QA: 0.25.0 표준 적합성 점검 하네스 정합 (DEC-128, DEC-130) | DEC-128, DEC-130 |
| `8b8d851` | 2026-12-03 | 도구(qa/conformance) | 제1회 standards-audit 발견 5건 즉시 반영 및 test_agent_params 현행화 (DEC-127, DEC-130, TC-AGT-029, TC-GW-040) | DEC-127, DEC-130 |
| `27ba58d` | 2026-12-03 | 도구(qa/conformance) | C-2D Gateway 0.25.0 변환기·ApplicableToIDs 4분기 및 적합성 C5 터미널 불변식 구현 (DEC-115, DEC-118, DEC-119, DEC-122, DEC-124, DEC-128, DEC-130, IMP-GW-041~046, TC-GW-074~081) | DEC-115, DEC-118, DEC-119, DEC-122, DEC-124, DEC-128, DEC-130 |
| `8859b58` | 2026-12-03 | 도구(qa/conformance) | WP0 계약 0.25.0 고정 및 gateway 워크스페이스 통합 (DEC-115, DEC-118, DEC-119, DEC-122, DEC-124, DEC-125, DEC-128, TC-API-011) | DEC-115, DEC-118, DEC-119, DEC-122, DEC-124, DEC-125, DEC-128 |
| `2184ab0` | 2026-12-03 | 도구(qa/conformance) | B-5: GitHub Actions CI·릴리스 testPresets·적합성 도구 보완 (DEC-095, DEC-109, O-45, O-50, O-53, O-54, OPN-095) | DEC-095, DEC-109 |
| `01e8841` | 2026-12-03 | 기준(docs/44), 도구(qa/conformance) | P0 베이스라인 정합: 전수 검토 보고서(docs/52)·코드 결함 수정·계약/추적표/매뉴얼 정정 (TC-PAY-019, TC-DYN-017, TC-CORE-048, DEC-038, DEC-050, DEC-066, DEC-091, DEC-097, DEC-104) | DEC-038, DEC-050, DEC-066, DEC-091, DEC-097, DEC-104 |
| `5227720` | 2026-12-02 | 도구(qa/conformance) | QA 40차 도구 보완: 하네스 MA-VI·MA-MS 번들 선택 및 실행 로그 분류 (DEC-113, DEC-114) | DEC-113, DEC-114 |
| `68353d4` | 2026-11-24 | 도구(qa/conformance) | QA 40차 도구: A-GRA 하네스 선택 단계 (DEC-114, qa/conformance/agra_harness.py, run.py --agra) | DEC-114 |
| `f559697` | 2026-11-24 | 기준(docs/44) | DEC-114: A-GRA 시험 하네스 사용 기준 (OPN-094 해소, docs/48 사용 하네스·범위·한계) | DEC-114 |
| `e012aab` | 2026-11-24 | 도구(qa/conformance) | QA 39차 도구 수정: 늦은 Gateway 짝짓기, 봉투 끔 조회 응답 구독 | — |
| `fdcc245` | 2026-11-24 | 도구(qa/conformance) | QA 39차 도구: 외부 교환 봉투(DEC-111)·늦은 Gateway·조회 응답 점검 (TC-QA-214~215) | DEC-111 |
| `4f046d6` | 2026-11-24 | 기준(docs/44), 도구(qa/conformance) | QA 38차 후속: C3 시각 기준 = 시나리오 조건(O-53, DEC-109), 반복 실행 C3 합산, 이력 정정 줄 (TC-QA-213) | DEC-095, DEC-109 |
| `f5d7ef0` | 2026-11-24 | 기준(docs/44) | OPN-085~088 등록: A-GRA 공개 zip 대조(데이터 봉투, 6.0a 오류·확인 응답, 계획 변경 알림, 시험 하네스), docs/44 한계 갱신 | — |
| `0faf629` | 2026-11-22 | 기준(docs/44) | docs/44 C3: epoch_changed는 epoch 일치 확인과 함께 판정 (DEC-098, QA 34차 §43.5) | DEC-098 |
| `0d70268` | 2026-11-22 | 도구(qa/conformance) | QA 34차 도구: §3.2 구독자 칸의 구독 키를 읽어 SUPPLEMENT_SUB 비움 (O-50 해소, TC-QA-187~188) | — |
| `a2aa607` | 2026-11-21 | 기준(docs/44) | DEC-099: A-GRA L1 DDS 요구에 맞춘 미들웨어 변경 보류, DEC-002 유지 (OPN-071) | DEC-002, DEC-099 |
| `8eed0e4` | 2026-11-20 | 기준(docs/44) | docs/44: C3 시각 기준(DEC-098) 대조와 점검 전 빌드 조건, 문서 변경 기록 (TC-QA-184~186) | DEC-098 |
| `a658f3d` | 2026-11-20 | 도구(qa/conformance) | QA 33차: docs/47 실행 이력에 계약 버전 열, 4번째 실행 이력 줄 (계약 0.20.0) | — |
| `cc8ddcc` | 2026-11-20 | 도구(qa/conformance) | QA 33차: C3에 DEC-098 시각 기준 확인 (Timestamp − 모의 시각 = 시나리오 epoch, Gateway epoch_changed 0, TC-QA-184~185) | DEC-098 |
| `a7ee4fd` | 2026-11-19 | 도구(qa/conformance) | QA 32차: docs/47 발견 추적에 해소 원인(기준 변경·제품 변경) 열, D-40 조치 문구 (TC-QA-182) | — |
| `e91a5fe` | 2026-11-19 | 도구(qa/conformance) | QA 32차: docs/47 발견 추적에 사라질 때 바뀐 점검 조건 열, D-40 정식 ID (TC-QA-182) | — |
| `fd1b8e1` | 2026-11-19 | 도구(qa/conformance) | QA 32차 준비: C5 명령 상태 전이를 DEC-097에 맞춤 (O-47 해소, D-40 가칭, TC-QA-179~181) | DEC-097 |
| `da9287c` | 2026-11-19 | 기준(docs/44) | DEC-097: 외부 명령 상태는 UCI Command-2 상태 기계를 따름 (O-47, REQ-STD-001) | DEC-097 |
| `7110c67` | 2026-11-18 | 도구(qa/conformance) | QA 30차: C1 기체 내부 STD 범위 구분(DEC-094)과 점검 이력(DEC-095) | DEC-094, DEC-095 |
| `9538a3e` | 2026-11-18 | 기준(docs/44) | DEC-094·095: C1 기체 내부 STD 범위 구분, 표준 점검 이력표 (REQ-STD-001) | DEC-094, DEC-095 |
| `b80a848` | 2026-11-17 | 도구(qa/conformance) | QA 29차: 반복 비교는 수치를 뺀 문구로, ext 정상 종료 표시 | — |
| `a904a3b` | 2026-11-17 | 도구(qa/conformance) | QA 29차: 표준 적합성 점검 도구 (DEC-092·093, REQ-STD-001, TC-QA-164~171) | DEC-092, DEC-093 |
| `aa47dbd` | 2026-11-17 | 기준(docs/44) | DEC-093: AMS-GRA 요구 적용성 표 추가 (REQ-STD-001) | DEC-093 |
| `14538c4` | 2026-11-17 | 기준(docs/44) | DEC-092: 표준 적합성 점검 기준 문서 추가 (REQ-STD-001) | DEC-092 |

## 3. 발견 추적

발견 ID는 `qa/conformance/findings.py`의 match 규칙으로 실행마다 같은 현상에 같은 ID가 붙는다. 상태: 재현 = 마지막 실행에서도 나왔다, 해소 = 나온 뒤 이후 실행에서 사라졌다. '사이 조건 변경'은 마지막 재현 실행과 사라진 실행의 대상 커밋 사이에 점검 조건(2절)을 바꾼 커밋이다. '해소 원인'은 사이 제품 커밋에 발견 ID·조치 `IMP-*`가 있거나 조치 문구에 `IMP-*`가 적혀 있으면 '제품 변경', 그렇지 않고 조치 문구(`findings.py` resolution)의 DEC가 사이 기준 커밋의 DEC와 겹치면 '기준 변경', 나머지는 '제품 변경'이다.

| 발견 | 처음 나온 실행 (커밋) | 마지막 재현 (커밋) | 사라진 실행 (커밋) | 상태 | 사이 조건 변경 | 해소 원인 |
|---|---|---|---|---|---|---|
| D-35 | 1 (`b80a848`) | 1 (`b80a848`) | 2 (`2ee7ebb`) | 해소 | `7110c67` 도구, `9538a3e` 기준(DEC-094, DEC-095) | 제품 변경(`6ea8177`) |
| D-36 | 1 (`b80a848`) | 1 (`b80a848`) | 2 (`2ee7ebb`) | 해소 | `7110c67` 도구, `9538a3e` 기준(DEC-094, DEC-095) | 제품 변경(`6ea8177`) |
| D-37 | 1 (`b80a848`) | 1 (`b80a848`) | 2 (`2ee7ebb`) | 해소 | `7110c67` 도구, `9538a3e` 기준(DEC-094, DEC-095) | 제품 변경(`8b8c8e4`) |
| D-38 | 1 (`b80a848`) | 1 (`b80a848`) | 2 (`2ee7ebb`) | 해소 | `7110c67` 도구, `9538a3e` 기준(DEC-094, DEC-095) | 기준 변경(DEC-094 `9538a3e`) |
| D-39 | 1 (`b80a848`) | 1 (`b80a848`) | 2 (`2ee7ebb`) | 해소 | `7110c67` 도구, `9538a3e` 기준(DEC-094, DEC-095) | 제품 변경(`6ea8177`) |
| O-47 | 1 (`b80a848`) | 2 (`2ee7ebb`) | 3 (`e91a5fe`) | 해소 | `e91a5fe` 도구, `fd1b8e1` 도구, `da9287c` 기준(DEC-097) | 기준 변경(DEC-097 `da9287c`) |
| O-48 | 1 (`b80a848`) | 5 (`0d70268`) | 6 (`c86563d`) | 해소 | `0faf629` 기준(DEC-098) | 제품 변경(`e85e763`) |
| O-49 | 1 (`b80a848`) | 5 (`0d70268`) | 6 (`c86563d`) | 해소 | `0faf629` 기준(DEC-098) | 제품 변경(`a071b58`) |
| O-53 | 7 (`4b70012`) | 20 (`2750cad`) | 21 (`e9ea546`) | 해소 | `e9ea546` 도구 | 제품 변경(IMP-GW-057 `e9ea546`) |

도구 발견 목록에는 있지만 기록된 실행에서 나온 적 없는 발견: D-40, O-50, O-45, O-54. 기록 전 실행에서 나왔거나, 원자료 재판정에서만 나왔거나, 문서 항목이다(docs/21).

