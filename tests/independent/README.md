# 독립 대조·점검 스크립트

`tools/calc.py`의 계산 코드를 보지 않고 법령 원문만으로 따로 만든 계산기(`mycalc.py`)와 무작위 입력으로 결과를 맞춰 보는 스크립트입니다.
`python -m unittest discover tests`에는 포함되지 않습니다 — 아래 "알려진 차이"가 남아 있어 전부 일치하지 않기 때문입니다.
계산 코드를 크게 고친 뒤 손으로 돌려, 차이가 아래 목록 밖에서 나오는지를 봅니다.

자동으로 도는 검산(최저한세·외국납부세액공제)은 [`../test_independent_checks.py`](../test_independent_checks.py)에 있습니다.

## 실행

저장소 루트에서 실행합니다. 한글이 깨지면 먼저 `PYTHONIOENCODING=utf-8`을 설정합니다.

```bash
# 종합소득세: harness.py <단계> <건수> <시드> [끝수 exact|floor|round|tool] [허용오차] [유형별 출력 건수]
python tests/independent/income/harness.py 5 1000 7 tool 0 4
python tests/independent/income/classify.py 7 1000        # classify.py <시드> <건수>

# 부가가치세·가산세 등: cmp_*.py <시드> <건수>
python tests/independent/vat/cmp_general.py 7 400
```

| 스크립트 | 대조 범위 |
|---|---|
| `income/harness.py 1` | 장부 — 과세표준 구간 경계, 원천징수·기납부 |
| `income/harness.py 2` | 단순·기준경비율 (업종코드, 직전연도 수입금액, 배율 한도) |
| `income/harness.py 3` | + 소득공제·세액공제 (국민연금, 노란우산, 자녀, 연금계좌, 기장·전자신고) |
| `income/harness.py 4` | + 근로·연금·기타소득 합산, 이월결손금, 당해 결손 |
| `income/harness.py 5` | + 추가공제 (경로우대·장애인·부녀자·한부모) |
| `income/classify.py` | 단순경비율 적용 대상·장부 의무·소규모사업자 판정 |
| `vat/cmp_general.py` | 일반과세자 (공통매입 안분, 의제매입, 대손, 카드발행공제, 전자신고) |
| `vat/cmp_simple.py` | 간이과세자 |
| `vat/cmp_closure.py` | 폐업 시 잔존재화, 과세유형 전환 재고매입세액 |
| `vat/cmp_rent.py` | 간주임대료 |
| `vat/cmp_pen1.py`, `cmp_pen2.py` | 가산세 (무신고·과소신고·납부지연, 납부고지 이후) |
| `vat/cmp_late.py` | 기한후·수정신고 |
| `vat/cmp_misc.py` | 분납, 기타소득 |

`income/harness.py`의 끝수 인자는 `tool`로 줍니다(`floor_tags.json`에 적힌 항목은 원 미만 버림, 나머지는 반올림 — 도구와 같은 방식).
세액감면(`--relief`)·외국납부세액공제는 이 대조에 들어 있지 않습니다.

## 알려진 차이 (2026-12-02 기준, 도구가 맞거나 의도된 것)

| 스크립트 | 차이 | 이유 |
|---|---|---|
| `income/harness.py 2`~`5` | `필요경비`부터 다름 (기준경비율) | 장부 유형을 주지 않으면 도구가 직전연도 수입금액으로 복식부기의무자를 스스로 판정해 기준경비율의 1/2을 적용합니다. 대조용 계산기는 입력한 값만 봅니다 |
| `vat/cmp_general.py` | 의제매입 한도 | `음식점_기타`·`제조_기타`는 법인 전용 키인데 도구는 개인사업자 한도율로 계산하고 경고합니다 |
| `vat/cmp_general.py` | `ERROR` 몇 건 | 도구가 받지 않는 입력 조합 (안내문으로 끝남) |
| `vat/cmp_pen1.py`, `cmp_late.py` | 감면율·가산세 | 감면 기간의 말일이 토요일·공휴일이면 다음 날까지로 봅니다(국세기본법 제4조 → 민법 제161조). 대조용 계산기는 휴일을 넘기지 않습니다 |
| `vat/cmp_misc.py` | `유불리 유무` | 대조 스크립트 쪽 비교 키 문제 — 금액 차이가 아닙니다 |

`vat/mycalc.py`의 `vat_general`은 기본값이 `ratio_5pct_on_input=False`, `base_incl_zero=True`입니다
(공통매입 5% 특례는 `--common-ratio`로 비율을 직접 준 경우 적용하지 않고, 의제매입 과세표준에 영세율 공급가액을 넣습니다 — 집행기준 40-81-5⑤, 28-57-1⑦).

## 그 밖의 점검 스크립트

대조용 계산기 없이 도구만 여러 방식으로 돌려 이상한 결과를 찾는 스크립트입니다. 이것도 `unittest`에는 들어 있지 않습니다.
대부분 "위반"이 아니라 사람이 읽고 판단할 후보 목록을 냅니다 — 나온 것마다 조문으로 확인합니다.

### `props/` — 성질 점검 (무작위 입력)

`props/` 폴더 안에서 실행합니다(서로 import 합니다). 결과 JSON은 `output/independent/`에 쌓이고 Git에는 올라가지 않습니다.
하위명령 목록은 `calc.py`에서 읽어 오므로 그 저장소에 있는 하위명령만 돕니다.

```bash
cd tests/independent/props
python fuzz1.py 3 300                  # fuzz1.py <시드> <하위명령별 건수> [하위명령,...]
python mono.py 3 20 income,vat-general # 결과는 output/independent/mono_3.json
python monoview.py ../../../output/independent/mono_3.json
```

| 스크립트 | 보는 것 | 인자 |
|---|---|---|
| `fuzz1.py` | 아무 입력에나 오류 추적 화면(Traceback) 없이 끝나는지 | `<시드> <건수> [하위명령,...]` |
| `mono.py` → `monoview.py` | 단조성 — 수입이 늘면 세액이 줄지 않는지, 공제가 늘면 세액이 늘지 않는지 | `<시드> <기본 입력 수> [하위명령,...]` |
| `ident.py` | 항등식(단계 합 = 결과 값)과 범위(음수·한도 초과) | `<시드> <건수>` |
| `consist.py` | 같은 계산을 다른 입력 경로로 넣었을 때 결과가 같은지, `report.py`와 `calc.py`가 같은 표를 내는지 | `<시드> <건수>` |
| `years.py` | 같은 입력을 2023~2027년으로 돌려 값이 바뀌는 해와 바뀐 단계 | `<시드> <건수>` |
| `jumps.py`, `jumps2.py` → `jumpview.py` | 규칙 파일의 기준금액 ±1원에서 결과가 뛰는 곳 (`jumps2.py`는 종합소득세 전용) | `<시드> <기본 입력 수> [하위명령,...]` / `<연도>` |
| `disc.py` | 기준금액을 모르는 채로 1원 차이에 결과가 뛰는 문턱 찾기 | `<시드> <기본 입력 수> [하위명령,...]` |
| `bound.py` | 정해 둔 경계값(이하·미만·초과)에 경계−1·경계·경계+1 을 넣어 조문 문언과 맞는지 눈으로 확인 | 없음 |
| `survey.py` | 산식 문자열을 다시 계산해 금액과 맞는지, 음수·비정수 값 | `<시드> <건수> [하위명령,...]` |
| `exits.py`, `keys.py` | 안내문으로 끝나는 입력 유형 / 하위명령별 결과 키·단계 이름 목록 | `<하위명령,...>` / 없음 |

`common.py`(도구 호출), `realgen.py`(현실적인 크기의 입력 생성)는 위 스크립트들이 함께 씁니다.

읽을 때 주의:
- `jumps*`·`disc`·`years`가 내는 것은 대부분 법이 정한 문턱(분납 1천만원, 간이과세 기준금액, 세율 구간 등)입니다. 문턱 자체가 아니라 조문에 없는 문턱이나 방향이 반대인 것을 찾습니다.
- `survey.py`의 `bad`는 산식 문자열에 설명이 섞여 다시 계산하지 못한 것이 대부분입니다.
- `mono.py`의 3원 이하 위반은 끝수 처리 차이입니다(`monoview.py`가 3원 초과만 따로 셉니다).

### `relief/matrix.py` — 창업중소기업 감면율 전수 대조

조세특례제한법 제6조의 감면율을 귀속연도(2023~2027) × 창업연도 × 지역 4종 × 청년 여부 × 수입금액 경계로 전부 돌려 기대 감면율과 맞춥니다 (1,920건, `diff 0`이어야 합니다).

```bash
python tests/independent/relief/matrix.py
```

### `cases/` — 공제·감면 요건 사례 목록

손으로 고른 명령 목록(`c1.txt`~`c7.txt`: 결손금, 인적공제, 세액공제 한도 경계, 건강보험료, 피부양자, 감가상각·업무용승용차 등)을 한꺼번에 돌려 값과 단계를 출력합니다. 기대값과 비교하지는 않습니다 — 계산을 고친 전후의 출력을 비교하는 데 씁니다.

```bash
python tests/independent/cases/run_cases.py tests/independent/cases/c3.txt
```

줄 형식은 `<calc.py 인자> || <보고 싶은 단계 이름 일부,...>`이고 `!w`가 있으면 경고도 출력합니다. `c6.txt`의 `--year 2030` 세 줄은 규칙 파일이 없는 연도의 안내문을 보려고 일부러 넣은 것입니다.

## 고칠 때

- 법이 바뀌면 `mycalc.py`의 상수(세율·공제·한도)를 도구의 규칙 파일이 아니라 조문에서 다시 확인해 고칩니다. 규칙 파일을 읽어 오면 독립 대조가 아니게 됩니다.
- 새 차이가 나오면 어느 쪽이 맞는지 조문으로 가리고, 도구가 틀렸으면 고친 뒤 `tests/test_verify_round*.py`에 회귀 테스트로 남깁니다.
