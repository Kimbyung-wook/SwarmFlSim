# 8. WP7 시나리오 (`scenario/`)

## 책임

JSON 시나리오의 스키마, 의미 검사, proto 변환을 맡는다. 작성법은 사용자 매뉴얼 [3장](../../42_user/03_scenario.md).

## 구조

| 경로 | 내용 |
|---|---|
| `src/swarm_scenario/cli.py` | 명령행 |
| `src/swarm_scenario/schema/scenario.schema.json` | JSON Schema |
| `src/swarm_scenario/validate.py` | 의미 검사 |
| `src/swarm_scenario/convert.py`, `enums.py` | JSON ⇄ proto |
| `examples/` | 예제 시나리오 |

## 실행 파일 `swarm-scenario`

| 명령 | 뜻 |
|---|---|
| `validate <file>` | 스키마와 의미 검사 |
| `show <file>` | 요약 출력 |
| `export <file> --out <file>` | `.pb` 또는 proto JSON으로 변환 |

## 구독·발행 키

없다. 파일 도구다. 배포는 Core가 `sim/ctrl/scenario`로 한다.

## 시험

```bash
uv run pytest scenario/tests
```

## 알려진 제약

- `validate`는 Core의 검사를 모두 포함하지 않는다. 25자 초과 ID, 재머 2개는 Core에서 거부된다.
- `dof5`는 `validate`가 미구현으로 거부한다. `dof6`(Aerosonde 6-DoF, DEC-126)은 `IMPLEMENTED_DYNAMICS`에 포함되어 지원된다.
- `run.rate`는 0보다 커야 한다. 최대 속도는 Core의 `--rate 0`으로 준다.
- `run.epoch_utc`(ISO 8601, 시간대 필수)는 `RunSpec.epoch_utc_us`(Unix epoch µs)로 바꾼다. 역변환은 UTC `Z`로 적는다. 비우면 0이고 Core가 채운다. `1970-01-01T00:00:00Z`는 0과 구분되지 않아 거부한다(IMP-SCN-012, DEC-098).
- 모기 발사 독립 FPV 예약 슬롯 구체화(DEC-138, IMP-SCN-016): `PayloadSpec(type="fpv")`에 `deployed_autonomy`가 있으면 `count`만큼 `wpn-<carrier>-01..NN`(`kind=fpv`, `stowed=true`, `carrier_entity`, `carrier_payload_id`, 기본 `dof3`/`skywalker_x8`/`fpv_default`) 예약 엔티티를 결정론적으로 생성한다. 중첩 `deployed_*`와 비-FPV의 `deployed_*`는 거부한다.
- 무장 교전 실스택 시연 예제로 `scenario/examples/weapon_engage_demo.json`(AAM·AGM·FPV 3종 교전, IMP-SCN-015)을 제공한다.

추적: [scenario/TRACE.md](../../../../scenario/TRACE.md).

다음: [9. 기여 규칙](../09_contributing.md).
