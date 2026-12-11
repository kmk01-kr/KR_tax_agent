"""세금 계산 CLI. 결과를 단계별 표(마크다운)로 출력한다. --json 이면 JSON.

종합소득세:
    python tools/calc.py income --year 2025 --revenue 50000000 --method 단순경비율 --code 940926 \
        --withheld 50000000 --prev-revenue 30000000
    python tools/calc.py income --year 2025 --revenue 80000000 --method 장부 --expenses 30000000         --persons 3 --children 1 --yellow-umbrella 3000000 --pension-savings 6000000 --e-filing
    python tools/calc.py income --year 2025 --revenue 90000000 --method 기준경비율 --code 940926 \
        --main-expenses 10000000 --prev-revenue 60000000

부가가치세:
    python tools/calc.py vat-general --year 2025 --sales 100000000 --purchase-tax 4000000
    python tools/calc.py vat-general --year 2025 --sales-incl 55000000 --purchase 22000000 --card-sales 33000000 --e-filing
    python tools/calc.py vat-simple --year 2025 --sales 소매음식=60000000 --purchase 20000000

세액감면 (income 에 붙임):
    ... --relief sme --relief-industry --ksic J62 --outside-metro          # 중소기업특별세액감면
    ... --relief startup --relief-industry --startup-year 2024 --first-income-year 2024 --youth --startup-area 수도권외

그 밖의 계산:
    python tools/calc.py penalty --year 2025 --deadline 2026-06-01 --unpaid 3000000 --filed 2026-07-10 --paid 2026-07-10
    python tools/calc.py vat-closure --closed 2026-08-20 --asset 기타:20000000:2025-03-10 --asset 건물:300000000:2019-05-01 --stock 5000000
    python tools/calc.py penalty --year 2025 --deadline 2026-06-01 --unpaid 3000000 --notice-date 2026-08-10 --notice-due 2026-08-31 --paid 2026-12-15
    python tools/calc.py rent-deposit --year 2025 --deposit 100000000 --from 2025-01-01 --to 2025-12-31
    python tools/calc.py other-income --year 2025 --paid 500000 --paid 1200000 --base 40000000

직원 4대보험 (월, 근로자·사업주 부담분 — 산재는 요율 입력):
    python tools/calc.py social-insurance --month 2026-12 --wage 2500000 --employees 3 --accident-rate 0.0096

장부 의무·단순경비율·성실신고확인 판정만 (세액 없이):
    python tools/calc.py duty --year 2026 --code 940909 --prev-revenue 80000000 --revenue 120000000

건강보험료 (소득분 + 입력한 재산분 추정 — 세대 합산·대출 공제·경감 제외):
    python tools/calc.py health-insurance --year 2025 --business-income 30000000                  # 지역가입자
    python tools/calc.py health-insurance --year 2025 --type 직장 --business-income 35000000      # 직장가입자 부업 (보수 외 소득)

감가상각비 (장부 신고 — 노트북·휴대폰 등은 금액과 관계없이 사용한 해 즉시상각 가능):
    python tools/calc.py depreciation --year 2026 --cost 2500000 --start 2026-03-10 --asset 노트북
    python tools/calc.py depreciation --year 2026 --cost 30000000 --start 2025-07-01 --asset 차량 --method 정액법
    python tools/calc.py depreciation --year 2026 --cost 40000000 --start 2026-04-01 --asset 인테리어 --code 552101   # 업종별 내용연수(별표 6)
    python tools/calc.py vehicle --year 2026 --cost 50000000 --start 2026-03-02 --other-costs 6000000 --business-ratio 0.8

건강보험 피부양자 요건 (소득·재산요건 판정, 부양요건은 조건 안내):
    python tools/calc.py dependent-check --year 2025 --relation 배우자 --registered --business-income 3000000
    python tools/calc.py dependent-check --year 2025 --relation 부모 --apart --pension 18000000 --property-base 600000000 --married

"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from taxcalc import vehicle, depreciation, deemed_rent, dependent, health_insurance, housing_rent, income_tax, other_income, penalties, vat  # noqa: E402
from taxcalc.common import rules  # noqa: E402
from taxcalc.reliefs import Relief  # noqa: E402
from taxcalc import late  # noqa: E402
from taxcalc import installment  # noqa: E402
from taxcalc import social_insurance  # noqa: E402
from taxcalc import employment  # noqa: E402
import datetime as dt  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="JSON으로 출력")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("income", help="종합소득세 (사업소득)")
    p.add_argument("--year", type=int, required=True, help="귀속연도")
    p.add_argument("--revenue", type=int, default=0, help="총수입금액 (3.3%% 떼기 전)")
    p.add_argument("--method", default=None, choices=income_tax.METHODS, help="장부 / 단순경비율 / 기준경비율 (--business-income·--year-end-settled 면 생략 가능 — 장부로 계산)")
    p.add_argument("--year-end-settled", action="store_true", help="연말정산 사업소득(보험모집인·방문판매원·음료품배달원, 간편장부대상자 — 시행령 제137조①): 회사가 연말정산한 소득금액 = 수입 × (1 − 단순경비율) 로 계산 (시행령 제201조의11④, 시행규칙 제94조의2). --code 필요")
    p.add_argument("--expenses", type=int, default=0, help="장부상 필요경비 (장부 방식)")
    p.add_argument("--code", default="", help="업종코드 (경비율 방식)")
    p.add_argument("--business-income", type=int, default=None, help="사업소득금액(수입 − 경비)만 알 때: 장부 방식으로 수입 = 이 금액, 경비 = 0 으로 계산한다 (장부 의무·경비율 판정은 하지 않음)")
    p.add_argument("--foreign-income", type=int, default=0, help="외국납부세액공제: 총수입금액 중 외국에서 세금을 떼인 수입 (원화, 원천징수 전) — 예: 애드센스 미국 시청자분")
    p.add_argument("--foreign-tax", type=int, default=0, help="그 수입에 대해 외국에서 낸 소득세 (원화) — 한도(산출세액 × 국외원천소득/종합소득금액)까지 공제, 나머지 10년 이월")
    p.add_argument("--joint-share", type=float, default=None, help="공동사업 손익분배비율 (예: 0.6). --revenue·--expenses·--prev-revenue·--withheld 는 공동사업장 전체 금액으로 넣는다 (소득세법 제43조·제87조)")
    p.add_argument("--rates-year", type=int, default=None, help="그 해 경비율 고시가 아직 없을 때 참고 추정용으로 빌려 쓸 고시 연도 (예: 2026년 귀속 → 2025). 결과는 추정으로 표시")
    p.add_argument("--main-expenses", type=int, default=0, help="주요경비: 매입·임차료·인건비 (기준경비율)")
    p.add_argument("--book-type", default="간편장부", choices=("간편장부", "복식부기"))
    p.add_argument("--prev-revenue", type=int, default=None, help="직전연도 수입금액 (적용 대상·무기장가산세 판정)")
    p.add_argument("--new-business", action="store_true", help="해당 연도에 사업을 시작한 신규사업자 — 직전 연도에 같은 사업 수입이 있었으면(3.3%% 프리랜서였다가 등록 등) 쓰지 말고 --prev-revenue 를 넣는다")
    p.add_argument("--group-simple", default="", choices=("", "가", "나", "다"), help="시행령 제143조④ 업종 그룹")
    p.add_argument("--group-book", default="", choices=("", "가", "나", "다"), help="시행령 제208조⑤ 업종 그룹")
    d = p.add_argument_group("소득공제")
    d.add_argument("--persons", type=int, default=1, help="기본공제 인원 (본인 포함, 기본 1 = 본인만) — --dependent 를 주면 요건 판정으로 대신 계산")
    d.add_argument("--dependent", action="append", default=[], metavar="관계:나이[:소득금액][:장애][:별거][:급여=총급여]",
                   help="부양가족 한 명씩. 예: 배우자:35:0  직계존속:72:0  직계비속:15  형제자매:25:0:별거  배우자:40:급여=4000000. 관계는 배우자/직계존속/직계비속/형제자매/수급자/위탁아동")
    d.add_argument("--elderly", type=int, default=0, help="기본공제대상자 중 70세 이상 인원 (경로우대 100만)")
    d.add_argument("--disabled", type=int, default=0, help="기본공제대상자 중 장애인 인원 (200만)")
    d.add_argument("--woman", action="store_true", help="부녀자공제 (종합소득금액 3천만 이하, 50만)")
    d.add_argument("--single-parent", action="store_true", help="한부모공제 (100만)")
    d.add_argument("--pension-insurance", type=int, default=0, help="국민연금 등 연금보험료 납부액")
    d.add_argument("--yellow-umbrella", type=int, default=0, help="노란우산공제 납부액")
    d.add_argument("--rental-income", type=int, default=0, help="사업소득금액 중 부동산임대업 소득금액 — 노란우산공제 비율·한도에서 뺍니다 (조특법 제86조의3①)")
    d.add_argument("--rental-loss", action="store_true", help="이 사업이 부동산임대업(주거용 건물 임대 제외) — 결손금을 다른 소득에서 빼지 않습니다 (소득세법 제45조②)")
    d.add_argument("--deductions", type=int, default=0, help="그 밖의 확인된 소득공제 합계")
    c = p.add_argument_group("세액공제")
    c.add_argument("--children", type=int, default=0, help="자녀세액공제 대상 나이 이상 자녀·손자녀 수 (2025년 8세, 2026년 9세, 2027년 10세 — 규칙 파일 참고)")
    c.add_argument("--birth", type=int, action="append", default=[], metavar="N",
                   help="올해 출산·입양한 자녀의 순서 (첫째=1). 여러 번 지정 가능")
    c.add_argument("--pension-savings", type=int, default=0, help="연금저축 납입액")
    c.add_argument("--irp", type=int, default=0, help="퇴직연금(IRP 등) 납입액")
    c.add_argument("--isa-transfer", type=int, default=0, help="ISA 만기 후 연금계좌로 옮긴 전환금액 — 그 10%%(한도 300만원)가 공제대상에 더해집니다 (소득세법 제59조의3③④)")
    c.add_argument("--isa-transfer-used", type=int, default=0, help="직전 과세기간과 걸쳐 전환한 경우 직전에 적용된 추가 한도")
    c.add_argument("--no-standard-credit", action="store_true", help="표준세액공제 제외 (성실사업자 의료비 등 공제 신청 시)")
    c.add_argument("--diligent", action="store_true", help="성실사업자 (표준세액공제 12만)")
    c.add_argument("--double-entry-credit", action="store_true", help="간편장부대상자가 복식부기로 기장해 재무제표를 내고 신고 (기장세액공제 — 이 옵션만으로 충분, --book-type 은 장부 의무·기준경비율 판정용)")
    c.add_argument("--marriage", action="store_true", help="올해 혼인신고 (혼인세액공제 50만, 1회)")
    c.add_argument("--hometown-donation", type=int, default=0, help="그 해 고향사랑 기부금 합계 — 여러 지자체에 낸 것을 모두 더한 금액 (사업자: 10만원까지 세액공제, 초과분은 장부 신고 시 필요경비 — 추가 기부 1원당 효과는 한계세율만큼)")
    c.add_argument("--e-filing", action="store_true", help="직접 홈택스 전자신고 (신고 시점 기준 금액, 2026년 이후 신고 1만)")
    c.add_argument("--late-filing", action="store_true", help="기한 후 신고(국세기본법 제45조의3)로 계산 — 전자신고세액공제·제6조·제7조 세액감면(조특법 제128조②) 제외")
    c.add_argument("--filed", type=dt.date.fromisoformat, default=None, help="--late-filing 과 함께: 기한 후 신고일 YYYY-MM-DD → 가산세를 합쳐 낼 세액을 보인다")
    c.add_argument("--paid", type=dt.date.fromisoformat, default=None, help="--late-filing 과 함께: 납부일 (기본: 신고일)")
    c.add_argument("--deadline", type=dt.date.fromisoformat, default=None, help="법정신고기한을 직접 지정 (기본: tools/deadlines.py 값)")
    c.add_argument("--amend-original", type=int, default=None, help="수정신고: 처음 신고서의 종합소득세 결정세액(지방소득세 제외) — --filed(수정신고일)와 함께 주면 과소신고·납부지연가산세를 합쳐 더 낼 세액을 보인다. 빠뜨린 수입이 원천징수된 것이면 --amend-original-due 를 쓴다")
    c.add_argument("--amend-original-due", type=int, default=None, help="수정신고: 처음 신고서의 납부할(환급받은) 세액 — 환급이면 음수 (예: -370600). 원천징수 등 기납부세액 변동까지 반영해 과소신고 납부세액을 구한다")
    c.add_argument("--sincere-filer", action="store_true", help="성실신고확인대상사업자 (기한 후 신고 가산세의 법정신고기한: 6월 30일)")
    c.add_argument("--credits", type=int, default=0, help="그 밖의 확인된 세액공제·감면 합계")
    c.add_argument("--sincere-cost", type=int, default=0, help="성실신고확인 비용 (세무사 보수) — 60%%·한도 120만원 세액공제 (조특법 제126조의6)")
    f = p.add_argument_group("세액감면 (조세특례제한법)")
    f.add_argument("--relief", default="", choices=("", "sme", "startup", "both"), help="sme=중소기업특별세액감면(제7조), startup=창업중소기업감면(제6조 — 창업벤처 제6조②는 --venture-year 도 필요), both=둘 다 계산해 유리한 것")
    f.add_argument("--relief-industry", action="store_true", help="감면 업종 해당 (제7조①1호 / 제6조③ 원문으로 확인)")
    f.add_argument("--small-enterprise", dest="small", action="store_true", help="소기업 (매출액이 중소기업기본법 시행령 별표 3 기준 이내)")
    f.add_argument("--not-small", dest="not_small", action="store_true", help="중기업 (소기업 아님)")
    f.add_argument("--ksic", default="", help="주된 업종 KSIC (예: J62) — 소기업 자동 판정 (tools/industry.py 로 확인)")
    f.add_argument("--outside-metro", action="store_true", help="사업장이 수도권 밖")
    f.add_argument("--wholesale-medical", action="store_true", help="도매 및 소매업·의료업 (제7조 도매업등)")
    f.add_argument("--customs-broker", action="store_true", help="통관 대리 및 관련 서비스업 (감면비율 50%%)")
    f.add_argument("--not-new-startup", action="store_true", help="창업으로 보지 않는 경우 (승계·자산 인수·법인전환·폐업 후 재개·업종 추가, 제6조⑩) — 창업감면 제외")
    f.add_argument("--employee-decrease", type=float, default=0, help="직전 과세연도 대비 상시근로자 감소 인원")
    f.add_argument("--ten-years-diligent", action="store_true", help="10년 이상 경영·종합소득금액 1억 이하·성실사업자 (제7조② 110%%)")
    f.add_argument("--startup-year", type=int, default=0, help="창업연도")
    f.add_argument("--first-income-year", type=int, default=0, help="창업 후 최초 소득 발생 과세연도")
    f.add_argument("--youth", action="store_true", help="청년창업 (창업 당시 15~34세, 병역기간 차감)")
    f.add_argument("--startup-area", default="", choices=("", "수도권과밀억제권역", "수도권_그외", "수도권_인구감소지역", "수도권외"), help="창업 지역")
    f.add_argument("--relief-share", type=float, default=None, help="겸업: 사업소득 중 감면 대상 사업에서 생긴 소득의 비율 (0~1, 구분 기장 금액으로). 예: 개발 소득만 감면이고 PM 소득은 아니라면 개발 소득 ÷ 전체 사업소득")
    f.add_argument("--venture-year", type=int, default=0, help="창업벤처중소기업(제6조②): 벤처기업 확인일이 속하는 연도 (창업 후 3년 이내 확인)")
    f.add_argument("--venture-first-income-year", type=int, default=0, help="벤처 확인 후 최초 소득 발생 과세연도 (기본: max(확인연도, --first-income-year))")
    f.add_argument("--new-growth-service", action="store_true", help="신성장 서비스업을 주된 사업으로 (제6조⑤, 2024년까지 창업·확인분 75%%/50%%)")
    f.add_argument("--startup-employees", default="", metavar="해당:직전", help="창업감면 고용증가 추가감면(제6조⑦): 해당·직전 과세연도 상시근로자 수 (예: 8:5, 시행령 제23조⑩~⑬ 방식으로 계산한 수) — --startup-staff-group 과 함께")
    f.add_argument("--relief-bar", action="append", default=[], choices=("account", "cash-receipt", "card-refusal"),
                   help="조특법 제128조④ 감면 배제: account=사업용계좌 신고 의무 불이행, cash-receipt=현금영수증가맹점 가입 의무 불이행, "
                        "card-refusal=카드·현금영수증 거부·사실과 다른 발급 통보(시행령 제122조②: 3회 이상·합계 100만원 이상 또는 5회 이상)")
    f.add_argument("--startup-staff-group", default="", choices=("", "광업_제조업_건설업_물류산업", "그외"), help="업종별최소고용인원 구분 (시행령 제5조⑭: 10명 / 5명)")
    p.add_argument("--withheld", type=int, default=0, help="3.3%% 원천징수 대상 수입금액 = 떼기 전 지급총액 (원천징수세액이 아님, 세액은 --withheld-tax). 예: 5,000만원 받고 전액 3.3%% 떼였으면 50000000")
    p.add_argument("--loss-carryforward", type=int, default=0, help="이월결손금 (장부 신고 시 사업소득에서 공제)")
    p.add_argument("--salary", type=int, default=0, help="겸업 근로소득 총급여 (비과세 제외)")
    p.add_argument("--salary-tax-paid", type=int, default=None, help="근로소득 연말정산 결정세액 (기납부)")
    p.add_argument("--prepaid", type=int, default=0, help="그 밖의 기납부세액 (중간예납 등 — 지방소득세 특별징수가 없는 것)")
    p.add_argument("--pension-income", type=int, default=0, help="종합과세 연금소득 총연금액 (국민연금 등 공적연금의 과세 대상 금액 — 2002년 이후 납입분, 공단 원천징수영수증 기준)")
    p.add_argument("--pension-withheld", type=int, default=0, help="그 연금에서 원천징수·연말정산된 소득세 (지방소득세 제외)")
    p.add_argument("--other-business-income", type=int, default=0, help="같은 사람의 다른 사업장 사업소득금액 (예: 본인 명의 상가 임대 — 월세 + 간주임대료 − 경비). 공동사업 몫(--joint-share)과 합산할 때")
    p.add_argument("--withheld-tax", type=int, default=0, help="3%%가 아닌 비율로 이미 원천징수된 소득세 (지방소득세 제외, 원 단위). 예: 기타소득 8.8%%로 떼였지만 사업소득으로 신고하는 원고료의 8%%분")
    p.add_argument("--other-income", type=int, default=0, help="종합과세로 합산하는 기타소득금액 (other-income 결과의 기타소득금액)")
    p.add_argument("--other-withheld", type=int, default=0, help="그 기타소득의 원천징수 소득세 (지방소득세 제외)")

    g = sub.add_parser("vat-general", help="부가가치세 (일반과세자)")
    g.add_argument("--year", type=int, required=True)
    g.add_argument("--sales", type=int, default=None, help="과세 공급가액 (부가세 제외). 매출이 없으면 0")
    g.add_argument("--sales-incl", type=int, default=None, help="부가세 포함 매출(공급대가) → 공급가액 = ×100/110. --sales 와 함께 주면 더한다")
    g.add_argument("--card-sales", type=int, default=0, help="신용카드매출전표·현금영수증 발행금액 (부가세 포함) → 발행세액공제 (제46조①, 소매·음식점 등 개인사업자)")
    g.add_argument("--card-credit-used", type=int, default=0, help="같은 해 앞선 과세기간에 이미 받은 신용카드 발행세액공제 (연간 한도 계산)")
    g.add_argument("--prev-supply", type=int, default=None, help="직전 연도 사업장 공급가액 (10억 초과면 신용카드 발행세액공제 제외)")
    g.add_argument("--e-filing", action="store_true", help="확정신고를 본인이 직접 홈택스 전자신고 (전자신고세액공제)")
    g.add_argument("--late-filing", action="store_true", help="기한 후 신고(국세기본법 제45조의3)로 계산 — 전자신고세액공제 제외")
    g.add_argument("--filed", type=dt.date.fromisoformat, default=None, help="--late-filing 과 함께: 기한 후 신고일 YYYY-MM-DD → 가산세를 합쳐 낼 세액을 보인다")
    g.add_argument("--paid", type=dt.date.fromisoformat, default=None, help="--late-filing 과 함께: 납부일 (기본: 신고일)")
    g.add_argument("--deadline", type=dt.date.fromisoformat, default=None, help="법정신고기한을 직접 지정 (기본: tools/deadlines.py 값)")
    g.add_argument("--amend-original", type=int, default=None, help="수정신고: 처음 신고한 차가감 납부세액 — --filed 와 함께 주면 과소신고·납부지연가산세를 합쳐 보인다")
    g.add_argument("--period", type=int, choices=(1, 2), default=None, help="--late-filing --filed 와 함께: 1기/2기 확정신고 (법정신고기한 판정)")
    g.add_argument("--zero-rated", type=int, default=0, help="영세율 공급가액")
    g.add_argument("--closed-on", type=dt.date.fromisoformat, default=None, help="폐업일 — report 기한표를 폐업 확정신고(다음 달 25일)로 바꾼다")
    g.add_argument("--exempt-sales", type=int, default=0, help="과세·면세 겸업: 같은 과세기간 면세 매출 (공급가액)")
    g.add_argument("--common-ratio", type=float, default=None, help="과세·면세 한쪽 공급가액이 없는 과세기간: 매입가액·예정공급가액·예정사용면적 비율 순으로 구한 면세 비율 (0~1, 시행령 제81조④)")
    g.add_argument("--common-purchase", type=int, default=0, help="과세·면세 양쪽에 함께 쓴 매입 (부가세 포함) — 면세 매출 비율만큼 매입세액 불공제 (시행령 제81조)")
    g.add_argument("--purchase-tax", type=int, default=0, help="공제 가능한 매입세액 (직접 입력)")
    g.add_argument("--purchase-supply", type=int, default=0, help="세금계산서 공급가액 합계 (부가세 제외) → 매입세액 = ×10%%. 부가세 포함 금액이면 --purchase")
    g.add_argument("--returns", type=int, default=0, help="반품(환입)·매출에누리·할인쿠폰 (부가세 포함) — 매출에서 뺀다 (제29조⑤). --sales-incl 에는 반품 전 판매가 합계를 넣는다")
    g.add_argument("--purchase", type=int, default=0, help="세금계산서 등 수취 매입액 (부가세 포함) → 매입세액 = ×10/110")
    g.add_argument("--nondeductible-purchase", type=int, default=0, help="불공제 매입액 (부가세 포함): 승용차·접대비·사업 무관 등 — 공제하지 않고 안내만")
    g.add_argument("--bad-debt", type=int, default=0, help="대손 확정 매출채권 (부가세 포함)")
    g.add_argument("--farm-purchase", type=int, default=0, help="면세농산물등 매입액 (의제매입세액)")
    g.add_argument("--farm-type", default="", help="의제매입 업종키 (예: 음식점_개인, 제조_중소기업_개인, 기타)")
    g.add_argument("--farm-base", type=int, default=None, help="의제매입 한도용 과세표준 — 면세농산물등과 관련해 공급한 과세표준 (기본: 과세·영세율 공급가액 − 환입)")
    g.add_argument("--credits", type=int, default=0, help="기타 공제·경감세액")
    g.add_argument("--stock-credit", type=int, default=0, help="간이→일반 전환 재고매입세액 (calc.py vat-conversion-stock 결과, 부가가치세법 제44조·시행령 제86조)")
    g.add_argument("--prepaid", type=int, default=0, help="예정고지(신고) 세액")

    s = sub.add_parser("vat-simple", help="부가가치세 (간이과세자)")
    s.add_argument("--year", type=int, required=True)
    s.add_argument("--sales", action="append", default=[], metavar="업종키=공급대가",
                   help="예: 소매음식=60000000 (여러 번 지정 가능). 업종키는 reference/rules/<연도>.json 참고")
    s.add_argument("--sales-code", action="append", default=[], metavar="업종코드=공급대가",
                   help="예: 552101=60000000 — 업종코드로 업종키를 자동 판정 (판정이 애매하면 중단)")
    s.add_argument("--purchase", type=int, default=0, help="세금계산서 등 수취 매입 공급대가")
    s.add_argument("--credits", type=int, default=0, help="기타 공제세액")
    s.add_argument("--card-sales", type=int, default=0, help="신용카드매출전표·현금영수증 발행금액 (부가세 포함) → 발행세액공제 (제46조①)")
    s.add_argument("--card-credit-used", type=int, default=0, help="같은 해에 이미 받은 신용카드 발행세액공제")
    s.add_argument("--e-filing", action="store_true", help="본인이 직접 홈택스 전자신고 (전자신고세액공제)")
    s.add_argument("--late-filing", action="store_true", help="기한 후 신고(국세기본법 제45조의3)로 계산 — 전자신고세액공제 제외")
    s.add_argument("--filed", type=dt.date.fromisoformat, default=None, help="--late-filing 과 함께: 기한 후 신고일 YYYY-MM-DD → 가산세를 합쳐 낼 세액을 보인다")
    s.add_argument("--paid", type=dt.date.fromisoformat, default=None, help="--late-filing 과 함께: 납부일 (기본: 신고일)")
    s.add_argument("--deadline", type=dt.date.fromisoformat, default=None, help="법정신고기한을 직접 지정 (기본: tools/deadlines.py 값)")
    s.add_argument("--amend-original", type=int, default=None, help="수정신고: 처음 신고한 차가감 납부세액 — --filed 와 함께 주면 과소신고·납부지연가산세를 합쳐 보인다")
    s.add_argument("--prepaid", type=int, default=0, help="예정부과 납부세액")
    s.add_argument("--months", type=int, default=12, help="과세기간 개월 수 (신규·폐업 시)")
    s.add_argument("--until-june", action="store_true", help="7.1.에 일반과세자로 바뀌는 해: 간이 과세기간 1.1.~6.30. (신고기한 7.25.) — --months 6 으로 계산")

    v = sub.add_parser("vat-prepay", help="부가세 예정고지·예정부과 세액 (직전 과세기간 납부세액의 50%%)")
    v.add_argument("--year", type=int, required=True)
    v.add_argument("--prev-tax", type=int, required=True, help="직전 과세기간 납부세액 (공제·경감 후)")
    v.add_argument("--simplified", action="store_true", help="간이과세자 예정부과")
    v.add_argument("--converted", action="store_true", help="일반: 간이→일반 전환 첫 과세기간(제48조③2호) / --simplified 와 함께: 올해 7.1.에 일반으로 바뀌는 간이과세자(제66조①2호)")
    v.add_argument("--prev-half", action="store_true", help="간이: 직전 과세기간이 일반→간이 변경 후 7.1.~12.31.(제5조④1호) — 50%%가 아니라 전액 (제66조①)")

    du = sub.add_parser("duty", help="판정만: 장부 의무(간편장부/복식부기)·단순경비율 적용 대상·성실신고확인대상 (세액 계산 없음)")
    du.add_argument("--year", type=int, required=True, help="판정할 과세기간(귀속연도)")
    du.add_argument("--code", default="", help="업종코드 (그룹 자동 판정)")
    du.add_argument("--prev-revenue", type=int, default=None, help="직전연도 수입금액 — 장부 의무·단순경비율")
    du.add_argument("--revenue", type=int, default=None, help="그 해 수입금액 — 단순경비율(당해 요건)·성실신고확인")
    du.add_argument("--new-business", action="store_true", help="그 해에 사업을 시작함")
    du.add_argument("--group-simple", default="", choices=("", "가", "나", "다"), help="단순경비율 업종 그룹 직접 지정 (시행령 제143조④)")
    du.add_argument("--group-book", default="", choices=("", "가", "나", "다"), help="장부·성실신고 업종 그룹 직접 지정 (시행령 제208조⑤)")

    si = sub.add_parser("social-insurance", help="직원 1명의 월 4대보험료 — 근로자·사업주 부담분 (국민연금·건강·장기요양·고용, 산재는 요율 입력)")
    si.add_argument("--month", required=True, help="보험료가 부과되는 달 YYYY-MM")
    si.add_argument("--wage", type=int, required=True, help="그 달 보수 (비과세 소득 제외)")
    si.add_argument("--count", type=int, default=1, help="이 보수를 받는 직원 수 — 1명분과 함께 합계를 보인다 (보수가 다르면 직원마다 따로 계산)")
    si.add_argument("--employees", type=int, default=None, help="상시근로자 수 (사업주의 국내 모든 사업 합산) — 고용안정·직업능력개발 요율 구간")
    si.add_argument("--priority-support", action="store_true", help="150명 이상이지만 우선지원대상기업")
    si.add_argument("--accident-rate", type=float, default=None, help="산재보험료율(소수, 출퇴근재해 포함) — 근로복지공단 통지 요율. 예: 1천분의 9.6 → 0.0096")
    si.add_argument("--no-pension", action="store_true", help="국민연금 가입 대상 아님 (60세 이상 등)")
    si.add_argument("--no-health", action="store_true", help="건강보험 직장가입자 제외 (월 소정근로 60시간 미만 단시간근로자 등, 국민건강보험법 시행령 제9조)")
    si.add_argument("--hired-after-65", action="store_true", help="65세 이후 새로 고용 — 실업급여 보험료 없음")

    e = sub.add_parser("depreciation", help="감가상각비 상각범위액 (장부 신고, 시행령 제62조~제71조) — 즉시상각 가능 여부 포함")
    e.add_argument("--year", type=int, required=True, help="귀속연도")
    e.add_argument("--cost", type=int, default=None, help="취득가액 (부가세를 매입세액으로 공제받았으면 공급가액, 못 받았으면 부가세 포함 금액)")
    e.add_argument("--cost-incl", type=int, default=None, help="부가세 포함 결제액 — 매입세액을 공제받는 일반과세자면 이것만 넣으면 ×100/110 으로 공급가액을 계산한다")
    e.add_argument("--business-ratio", type=float, default=None, help="사업·개인 겸용이면 사업에 쓰는 비율 (0~1). 법령에 정한 산식이 없어 사용자가 정한 값으로 결과를 나눠 보인다")
    e.add_argument("--start", required=True, help="사업에 쓰기 시작한 날 YYYY-MM-DD")
    e.add_argument("--asset", default="비품", choices=list(depreciation.ASSETS), help="자산 종류 (노트북·휴대폰 등은 금액과 관계없이 즉시상각 가능)")
    e.add_argument("--method", choices=["정률법", "정액법"], default=None, help="신고한 상각방법 (안 했으면 생략: 건축물 정액법, 그 밖 정률법)")
    e.add_argument("--life", type=int, default=None, help="신고한 내용연수 (안 했으면 생략: 기준내용연수). '기타' 자산은 필수")
    e.add_argument("--startup-purchase", action="store_true", help="사업 개시·확장을 위해 취득 (100만원 이하 즉시상각 제외)")
    e.add_argument("--bulk", action="store_true", help="고유업무 성질상 대량 보유하는 자산 (100만원 이하 즉시상각 제외)")
    e.add_argument("--closed", default=None, help="폐업일 YYYY-MM-DD (폐업 연도 월할)")
    e.add_argument("--ksic", default="", help="인테리어·기계장치 등 업종별 자산: 그 자산을 쓰는 업종의 KSIC 코드 (법인세법 시행규칙 별표 6)")
    e.add_argument("--code", default="", help="또는 국세청 업종코드 (KSIC 연계표로 별표 6 구분을 찾음)")
    e.add_argument("--accumulated", type=int, default=None, help="직전 연도 말까지 장부에 실제 계상한 상각누계액 (예: 첫해에 상각하지 않았으면 0). 주면 그 잔액에서 이번 연도만 계산한다")

    c = sub.add_parser("vehicle", help="업무용승용차 관련비용 필요경비 불산입 (복식부기의무자, 소득세법 제33조의2)")
    c.add_argument("--year", type=int, required=True, help="귀속연도")
    c.add_argument("--cost", type=int, default=0, help="소유 차량 취득가액 (감가상각: 정액법 5년 강제). 승용차는 매입세액이 불공제(부가가치세법 제39조①5호)라 부가세 포함 금액")
    c.add_argument("--rent", type=int, default=0, help="임차 차량: 그 해 낸 임차료 (리스·렌트). 일반과세자도 승용차 매입세액은 불공제(부가가치세법 제39조①5호)라 부가세 포함 금액")
    c.add_argument("--rent-type", choices=["리스", "렌트"], default="", help="리스(시설대여업자) | 렌트(그 밖의 자동차대여사업자, 임차료의 70%%가 감가상각비 상당액)")
    c.add_argument("--lease-insurance-tax", type=int, default=0, help="리스료에 포함된 보험료·자동차세")
    c.add_argument("--lease-maintenance", type=int, default=None, help="리스료에 포함된 수선유지비 (모르면 생략: 보험료·자동차세 뺀 리스료의 7%%)")
    c.add_argument("--start", required=True, help="취득일(소유) 또는 임차 시작일 YYYY-MM-DD")
    c.add_argument("--end", default=None, help="처분일·임차 종료일 YYYY-MM-DD")
    c.add_argument("--other-costs", type=int, default=0, help="유류비·보험료·수선비·자동차세·통행료·이자 등 (감가상각비·임차료 제외, 불공제 부가세 포함 금액)")
    c.add_argument("--business-ratio", type=float, default=None, help="운행기록상 업무용 주행거리 ÷ 총 주행거리 (예: 0.8). 운행기록이 없으면 생략")
    c.add_argument("--insurance", choices=["전체", "없음", "일부"], default="전체", help="업무전용자동차보험 가입 (기본: 전체 기간 — 모르면 '없음'으로도 돌려 비교. 사업자의 첫 번째 차는 2024년 이후 미가입이어도 결과가 같다)")
    c.add_argument("--insured-days", type=int, default=0, help="'일부': 실제로 가입한 일수")
    c.add_argument("--required-days", type=int, default=0, help="'일부': 가입해야 할 일수 (그 해 보유·임차 일수)")
    c.add_argument("--car-index", type=int, default=1, help="사업자의 몇 번째 업무용승용차인지 (보험 미가입·일부 가입 때 1대/1대 초과 구분)")
    c.add_argument("--excluded-business", action="store_true", help="직전 과세기간 성실신고확인대상사업자 또는 의료업·수의업·약사업 등 (2023년 이전: 두 번째 차부터 보험 요건 대상, 2024~2025년: 1대 초과분 50%% 특례 제외)")
    c.add_argument("--carryover", type=int, default=0, help="지난해까지의 감가상각비 한도초과 이월액 잔액")
    c.add_argument("--filed", default=None, help="신고(경정)일 YYYY-MM-DD — '일부' 가입 산식의 개정(2026.2.27.) 적용 여부 (기본: 오늘)")

    w = sub.add_parser("vat-conversion-stock", help="간이→일반 전환 재고매입세액 (부가가치세법 제44조, 시행령 제86조)")
    w.add_argument("--changed", required=True, help="일반과세자로 바뀐 날 YYYY-MM-DD (보통 7월 1일)")
    w.add_argument("--stock", type=int, action="append", default=[], help="재고품(상품·제품·재료) 취득가액, 부가세 포함 (여러 번 가능)")
    w.add_argument("--asset", action="append", default=[], metavar="건물|기타:취득가액:취득일", help="다른 사람에게서 산 감가상각자산 (부가세 포함 취득가액). 임차 건물 인테리어는 기타")
    z = sub.add_parser("vat-closure", help="폐업 잔존재화 부가세 (일반과세자, 제10조⑥)")
    z.add_argument("--closed", required=True, help="폐업일 YYYY-MM-DD")
    z.add_argument("--asset", action="append", default=[], metavar="종류:취득가액:사용개시일",
                   help="감가상각자산 — 종류는 건물(구축물, 직접 소유) 또는 기타(기계·비품, 임차 매장 인테리어 포함), 취득가액은 매입세액을 공제받은 가액, 날짜는 실제로 사업에 사용한 날 (여러 번)")
    z.add_argument("--stock", type=int, action="append", default=[], metavar="시가", help="재고 등 감가상각자산이 아닌 재화의 시가 (여러 번)")

    q = sub.add_parser("penalty", help="가산세 (무신고·과소신고·납부지연, 기한후·수정신고 감면)")
    q.add_argument("--year", type=int, required=True, help="귀속연도")
    q.add_argument("--deadline", help="법정신고기한 YYYY-MM-DD (tools/deadlines.py 로 확인, 휴일 연장 적용값). --type 고지미납 이면 생략 가능 — 고지서의 납부기한(--notice-due)을 씀")
    q.add_argument("--unpaid", type=int, required=True, help="무신고 납부세액 또는 과소신고 납부세액 — 신고했어야 할 세액에서 원천징수·중간예납·예정고지 등 이미 낸 세액을 뺀 금액 (가산세 제외). 과소신고는 정당 세액 − 처음 신고한 세액(처음 신고가 환급이었으면 그 환급세액만큼 더한 차액)")
    q.add_argument("--type", default="무신고", choices=("무신고", "과소신고", "고지미납"), help="고지미납 = 중간예납·예정고지 등 고지된 세액을 늦게 낸 경우 (납부지연가산세만)")
    q.add_argument("--fraud", action="store_true", help="부정행위")
    q.add_argument("--filed", help="기한 후 신고일/수정신고일 YYYY-MM-DD")
    q.add_argument("--paid", help="납부일 YYYY-MM-DD (기본 오늘)")
    q.add_argument("--pay-deadline", help="법정납부기한이 신고기한과 다르면 YYYY-MM-DD")
    q.add_argument("--notice-date", help="납부고지일 YYYY-MM-DD (고지서를 받은 경우)")
    q.add_argument("--notice-due", help="지정납부기한 = 고지서의 납부기한 YYYY-MM-DD")
    q.add_argument("--notice-amount", type=int, default=None, help="고지서의 세목별 세액 (150만원 기준, 제47조의4⑧)")
    q.add_argument("--partial", action="append", default=[], metavar="날짜:금액", help="일부 납부 (여러 번 가능). 나머지는 --paid 날짜에 낸 것으로 본다")
    q.add_argument("--dunning-fee", type=int, default=0, help="독촉장 등기우편 요금 (제47조의4①4호, 독촉장에 적힌 금액)")
    q.add_argument("--sales-summary", type=int, default=0, help="부가세: 기한까지 매출처별 세금계산서합계표를 내지 않은 공급가액 (전자세금계산서를 기한 안에 전송한 분은 빼고 넣는다) — 0.5%% 가산세")
    q.add_argument("--summary-filed", type=dt.date.fromisoformat, default=None, help="그 합계표를 낸 날 (기본: --filed). 기한 후 1개월 이내면 50%% 감면")
    q.add_argument("--summary-preliminary", action="store_true", help="예정신고 때 내지 못한 합계표를 확정신고 때 낸 경우 (0.3%%)")
    q.add_argument("--double-entry", action="store_true", help="복식부기의무자 (종합소득세 무신고: 수입금액 기준과 비교)")
    q.add_argument("--revenue", type=int, default=0, help="사업소득 총수입금액 (복식부기의무자)")
    q.add_argument("--calculated-tax", type=int, default=None,
                   help="종합소득 산출세액 — 장부를 쓰지 않은(추계) 사업자의 무기장가산세(산출세액 × 20%%)와 비교해 큰 것 하나만 적용 (income 결과의 ④ 산출세액)")
    q.add_argument("--prev-revenue", type=int, default=None, help="직전연도 사업 수입 — 4,800만원 미만(소규모사업자)이면 무기장가산세 없음 (--calculated-tax 와 함께)")
    q.add_argument("--new-business", action="store_true", help="그 해 사업을 시작한 신규사업자 (무기장가산세 없음)")
    q.add_argument("--zero-rated", type=int, default=0, help="부가세 무신고: 영세율 과세표준")

    sp = sub.add_parser("statement-penalty", help="지급명세서·간이지급명세서 미제출 가산세 (소득세법 제81조의11)")
    sp.add_argument("--year", type=int, required=True, help="소득을 지급한 연도")
    sp.add_argument("--kind", default="지급명세서", choices=("지급명세서", "간이지급명세서", "일용근로"))
    sp.add_argument("--amount", type=int, required=True, help="제출하지 않은 분의 지급금액 (세전)")
    sp.add_argument("--deadline", type=dt.date.fromisoformat, default=None, help="제출기한 (기본: 지급명세서는 다음 해 3.10.(사업·근로) — 기타소득은 2월 말이라 직접 넣는다; 간이지급명세서는 지급한 달의 다음 달 말일이라 직접 넣는다)")
    sp.add_argument("--filed", type=dt.date.fromisoformat, default=None, help="제출한(할) 날 (기본: 오늘)")
    en = sub.add_parser("entertainment", help="기업업무추진비(접대비) 필요경비 한도 (소득세법 제35조)")
    en.add_argument("--year", type=int, required=True)
    en.add_argument("--revenue", type=int, required=True, help="그 과세기간 수입금액(매출액)")
    en.add_argument("--spent", type=int, required=True, help="기업업무추진비 지출 합계 (부가세 포함, 경조사비·상품권 포함)")
    en.add_argument("--months", type=int, default=12, help="과세기간 개월 수 (신규·폐업이면 사업한 개월, 1개월 미만은 1개월)")
    en.add_argument("--non-sme", action="store_true", help="중소기업이 아님 (기본한도 1,200만원)")
    en.add_argument("--related-revenue", type=int, default=0, help="그중 특수관계인과의 거래 수입금액")
    en.add_argument("--no-proof", type=int, default=0, help="1회 3만원(경조금 20만원) 초과인데 적격증빙(신용카드·현금영수증·세금계산서·계산서)이 없는 지출 — 현금으로 사서 준 상품권 선물도 여기에 (시행령 제83조②)")
    iv = sub.add_parser("invoice-penalty", help="세금계산서 지연·미발급, 전자 의무자 종이 발급, 전자 지연·미전송 가산세 (부가가치세법 제60조②)")
    iv.add_argument("--year", type=int, required=True)
    iv.add_argument("--kind", required=True, choices=list(penalties.INVOICE_KINDS))
    iv.add_argument("--amount", type=int, required=True, help="해당 세금계산서의 공급가액 합계")
    ba = sub.add_parser("account-penalty", help="사업용계좌 미신고·미사용 가산세 (소득세법 제81조의8) — 복식부기의무자")
    ba.add_argument("--year", type=int, required=True, help="귀속연도")
    ba.add_argument("--revenue", type=int, required=True, help="그 과세기간 수입금액")
    ba.add_argument("--deadline", type=dt.date.fromisoformat, default=None, help="신고기한 (기본: 그 해 6월 30일 — 복식부기의무자가 된 과세기간 개시일부터 6개월)")
    ba.add_argument("--registered", type=dt.date.fromisoformat, default=None, help="신고한(할) 날 (없으면 과세기간 끝까지 미신고로 계산)")
    ba.add_argument("--trade-total", type=int, default=0, help="사업용계좌 사용 대상 거래금액 합계 (미신고 가산세 나목 비교)")
    ba.add_argument("--unused", type=int, default=0, help="신고는 했지만 사업용계좌를 쓰지 않은 금액")
    cr = sub.add_parser("cash-receipt-penalty", help="현금영수증 의무발행업종 미발급 가산세 (소득세법 제81조의9②3호)")
    cr.add_argument("--year", type=int, required=True)
    cr.add_argument("--amount", type=int, required=True, help="건당 10만원 이상 현금 거래 중 발급하지 않은 금액 합계 (부가세 포함)")
    cr.add_argument("--self-reported", action="store_true", help="착오·누락으로 받은 날부터 10일 이내 자진 신고·발급 (10%%)")
    ce = sub.add_parser("cash-receipt-enroll-penalty", help="현금영수증가맹점 미가입·지연가입 가산세 (소득세법 제81조의9②1호)")
    ce.add_argument("--year", type=int, required=True, help="귀속연도")
    ce.add_argument("--revenue", type=int, required=True, help="그 과세기간 가입대상 업종 수입금액 (계산서·세금계산서 발급분 제외)")
    ce.add_argument("--days", type=int, required=True, help="그 과세기간 안의 미가입 일수 (가입기한 다음 날~가입일 전날)")
    im = sub.add_parser("interim", help="종합소득세 중간예납 추계액 (소득세법 제65조③⑧) — 올해 상반기 실적이 나빠 고지액보다 적게 내려는 경우")
    im.add_argument("--year", type=int, required=True, help="귀속연도 (중간예납하는 해)")
    im.add_argument("--base-tax", type=int, required=True, help="중간예납기준액 (고지서의 기준액 = 보통 고지세액 × 2)")
    im.add_argument("--half-income", type=int, required=True, help="1.1.~6.30. 종합소득금액 (수입 − 경비)")
    im.add_argument("--deductions", type=int, default=0, help="종합소득공제 합계 (기본공제 150만×인원, 연금보험료 등 — 연간 금액)")
    im.add_argument("--credits", type=int, default=0, help="중간예납기간 종료일까지의 감면·세액공제액")
    im.add_argument("--withheld", type=int, default=0, help="중간예납기간의 원천징수세액 등")
    im.add_argument("--loss", type=int, default=0, help="이월결손금")
    d = sub.add_parser("rent-deposit", help="보증금 간주임대료 (소득세·부가세)")
    d.add_argument("--year", type=int, required=True)
    d.add_argument("--deposit", type=int, required=True, help="보증금·전세금")
    d.add_argument("--from", dest="start", required=True, help="기간 시작 YYYY-MM-DD")
    d.add_argument("--to", dest="end", required=True, help="기간 끝 YYYY-MM-DD (포함)")
    d.add_argument("--housing", action="store_true", help="주택 임대 (3억 공제·60%%, 부가세 면세)")
    d.add_argument("--construction-cost", type=int, default=0, help="비주택: 건설비 상당액 (토지 제외)")
    d.add_argument("--interest-income", type=int, default=0, help="임대보증금으로 얻은 수입이자 등 (장부 확인분)")
    d.add_argument("--estimate", action="store_true", help="추계신고 (수입이자 차감 없음)")

    emp = sub.add_parser("employment-credit", help="통합고용세액공제 (조특법 제29조의8, 중소기업) — 상시근로자 증가 인원")
    emp.add_argument("--year", type=int, required=True, help="귀속연도 (2026년부터)")
    emp.add_argument("--youth", required=True, help="청년등상시근로자 수: 해당:직전[:전전[:전전전]] — 월별 인원 합 ÷ 12라 소수 가능 (예: 2:1, 10월 채용 1명이면 0.25:0)")
    emp.add_argument("--others", required=True, help="청년등외상시근로자 수: 해당:직전[:전전[:전전전]] (예: 3:2)")
    emp.add_argument("--outside-metro", action="store_true", help="수도권 밖에서 증가")

    ins = sub.add_parser("installment", help="종합소득세·지방소득세 분할납부(분납) 한도와 기한 (소득세법 제77조)")
    ins.add_argument("--year", type=int, required=True, help="귀속연도")
    ins.add_argument("--due", type=int, required=True, help="납부할 소득세 (결정세액 − 기납부세액, 원)")
    ins.add_argument("--local", type=int, default=None, help="납부할 지방소득세 (없으면 소득세의 10%%로 가정)")
    ins.add_argument("--sincere", action="store_true", help="성실신고확인대상자 (납부기한 6월 30일)")

    o = sub.add_parser("other-income", help="기타소득 (일시적 강연료·원고료 등)")
    o.add_argument("--year", type=int, required=True)
    o.add_argument("--paid", type=int, action="append", required=True, metavar="금액", help="건별 지급액 (여러 번 지정)")
    o.add_argument("--kind", choices=["강연", "권리금", "상금", "실제경비"], default="강연", help="강연: 일시적 강연·원고료·자문 등 60%% 의제(기본) | 권리금: 점포 임차권과 함께 넘기는 영업권(제21조①7호) 60%% 의제 | 상금: 순위 경쟁 대회·공익법인 승인 상금 80%% 의제 | 실제경비: 의제 없음(그 밖의 상금·경품 등)")
    o.add_argument("--actual-expense", type=int, action="append", default=[], metavar="금액", help="건별 실제 필요경비 (--paid 순서대로). 의제보다 크면 그 금액")
    o.add_argument("--base", type=int, default=None, help="기타소득을 뺀 종합소득 과세표준 = 근로·사업소득 등을 합산하고 소득공제를 뺀 금액 (income 결과의 ③ 과세표준). 주면 분리과세 vs 종합과세 비교")

    hr = sub.add_parser("housing-rent", help="주택임대소득 분리과세(14%%) 세액과 종합과세 비교 (소득세법 제64조의2)")
    hr.add_argument("--year", type=int, required=True)
    hr.add_argument("--revenue", type=int, required=True, help="과세되는 주택임대 총수입금액 (월세 + 간주임대료, 1주택 비과세분 제외)")
    hr.add_argument("--registered", action="store_true", help="모두 시행령 제122조의2 등록임대주택 (필요경비 60%%, 추가공제 400만원)")
    hr.add_argument("--registered-revenue", type=int, default=None, help="등록·미등록이 섞이거나 중간에 등록한 경우 등록임대주택(등록 기간)에서 생긴 수입금액 (시행령 제122조의2⑦, 기간은 월수로)")
    hr.add_argument("--other-income", type=int, default=None, help="분리과세 주택임대소득을 뺀 그 해 종합소득금액 (2천만원 이하이면 추가공제)")
    hr.add_argument("--base", type=int, default=None, help="주택임대를 뺀 종합소득 과세표준 (--comprehensive-income 과 함께 주면 종합과세 비교). 다른 소득이 소득공제보다 적으면 남는 공제를 음수로 (예: -1500000)")
    hr.add_argument("--comprehensive-income", type=int, default=None, help="종합과세로 신고할 때의 주택임대 사업소득금액 (income --code 7011xx 로 계산)")

    h = sub.add_parser("health-insurance", help="건강보험료 소득분 추정 (지역가입자 / 직장가입자 보수 외 소득)")
    h.add_argument("--property-base", type=int, default=None, help="지역가입자: 세대의 재산세 과세표준 합계 (토지·건축물·주택) — 재산 보험료 계산 (별표 4). 공시가격이 아니라 재산세 과세표준(시가표준액(공시가격) × 공정시장가액비율, 지방세법 제110조① — 비율은 시행령 제109조, 해마다 달라 확인 필요)을 넣는다. 재산세 고지서·위택스에서 확인")
    h.add_argument("--lease-eval", type=int, default=0, help="지역가입자: 임차주택 보증금·월세 평가액 (공단 기준 평가 금액)")
    h.add_argument("--year", type=int, required=True, help="소득 귀속연도 — 부과연도가 아니다 (2025년 소득이면 2025. 보험료는 다음 해 11월 ~ 그 다음 해 10월에 부과)")
    h.add_argument("--type", default="지역", choices=health_insurance.KINDS, help="지역가입자 / 직장가입자(부업 소득)")
    h.add_argument("--business-income", type=int, default=0, help="사업소득금액 = 총수입금액 − 필요경비 (income 결과의 사업소득금액)")
    h.add_argument("--financial", type=int, default=0, help="이자·배당소득 합계 (연 1천만원 이하면 합산 안 함)")
    h.add_argument("--salary", type=int, default=0, help="근로소득 총급여. 직장가입자는 보수월액에 들어가지 않은 근로소득만")
    h.add_argument("--pension", type=int, default=0, help="연금소득 (공적연금은 받은 금액 전부)")
    h.add_argument("--other-income", type=int, default=0, help="기타소득금액")

    k = sub.add_parser("dependent-check", help="건강보험 피부양자 요건 판정 (소득·재산요건, 부양요건은 조건 안내)")
    k.add_argument("--year", type=int, required=True, help="소득 귀속연도 (다음 해 11월부터 판정에 쓰이는 자료)")
    k.add_argument("--relation", default="배우자", help="판정 대상자가 직장가입자에게 어떤 관계인지 (직장가입자의 어머니면 '부모'): 배우자/부모/자녀/조부모/손자녀/자녀의배우자/배우자의부모/배우자의조부모/배우자의자녀/형제자매")
    k.add_argument("--apart", action="store_true", help="직장가입자와 따로 삶 (비동거)")
    k.add_argument("--registered", action="store_true", help="사업자등록이 있음")
    k.add_argument("--business-income", type=int, default=0, help="사업소득금액 = 총수입금액 − 필요경비")
    k.add_argument("--housing-rent", action="store_true", help="주택임대소득이 있음 (사업자등록이 없어도 500만원 예외 없음)")
    k.add_argument("--disabled-or-veteran", action="store_true", help="등록 장애인, 상이등급 국가유공자 등·보훈보상대상자")
    k.add_argument("--financial", type=int, default=0, help="이자·배당소득 합계")
    k.add_argument("--salary", type=int, default=0, help="근로소득 총급여")
    k.add_argument("--pension", type=int, default=0, help="연금소득 (공적연금은 받은 금액 전부)")
    k.add_argument("--other-income", type=int, default=0, help="기타소득금액")
    k.add_argument("--property-base", type=int, default=None, help="판정 대상자 본인 명의 재산의 재산세 과세표준 합 (토지·건축물·주택·선박·항공기, 배우자 명의는 넣지 않는다 — 배우자는 따로 판정). 생략하면 재산요건 미판정. 공시가격이 아니라 재산세 과세표준(시가표준액(공시가격) × 공정시장가액비율, 지방세법 제110조① — 비율은 시행령 제109조, 해마다 달라 확인 필요)을 넣는다. 재산세 고지서·위택스에서 확인")
    k.add_argument("--married", action="store_true", help="판정 대상자가 기혼 — 부부 모두 소득요건 충족 필요 (관계가 배우자이면 영향 없음)")
    k.add_argument("--cohabit-unknown", action="store_true", help="동거 여부를 모름 — 동거·비동거 조건을 모두 보고, 갈리면 '확인 필요'")
    k.add_argument("--spouse-income", type=int, default=None, help="판정 대상자 배우자의 소득 합계 (사업소득금액·연금·근로 등) — 주면 기혼으로 보고 배우자 소득요건도 판정")
    k.add_argument("--spouse-business", type=int, default=0, help="배우자의 사업소득금액 (소득 합계에 이미 포함된 금액)")
    k.add_argument("--spouse-registered", action="store_true", help="배우자가 사업자등록이 있음")


    return ap


def won_share(x: int, share) -> int:
    return int(x * share) if share else x


def _late(a, r):
    """--late-filing --filed: 가산세를 합친 낼 세액 (taxcalc/late.py)"""
    if not a.filed:
        r.notes.append("기한 후 신고일·수정신고일(--filed)과 납부일(--paid)을 넣으면 가산세를 합친 '낼 세액'까지 보여 줍니다.")
        return r
    amend = a.amend_original is not None or getattr(a, "amend_original_due", None) is not None
    R = rules(a.year)
    if a.cmd == "income":
        key = "income-sincere" if a.sincere_filer else "income"
    elif a.cmd == "vat-simple":
        key = "vat-simple"
    else:
        if getattr(a, "closed_on", None) and not a.deadline:
            # 폐업 확정신고: 폐업일이 속한 달의 다음 달 25일 (부가가치세법 제49조①), 휴일이면 다음날
            import deadlines as _D
            c = a.closed_on
            nm = dt.date(c.year + (c.month == 12), c.month % 12 + 1, 25)
            a.deadline, _ = _D.extend(nm, _D.rules(nm.year if (_D.ROOT / 'reference' / 'rules' / f'{nm.year}.json').exists() else c.year)["공휴일"], {})
            r.notes.append(f"폐업 확정신고 기한 {a.deadline}(폐업일 {c}이 속한 달의 다음 달 25일, 부가가치세법 제49조①)을 법정신고기한으로 가산세를 계산했습니다.")
        if not a.period and not a.deadline:
            raise SystemExit("vat-general --late-filing --filed 에는 --period 1|2 (또는 --deadline, 폐업이면 --closed-on)이 필요합니다.")
        key = f"vat-general-{a.period}"
    deadline = a.deadline or late.legal_deadline(a.year, key)
    if a.deadline:   # 직접 넣은 기한이 토요일·공휴일이면 다음 날 (국세기본법 제5조①)
        from taxcalc import penalties as _P
        deadline = _P.roll_off_day(deadline)
    v = r.values
    if a.cmd == "income":
        inpen = v.get("가산세", 0) or 0
        if amend and a.amend_original_due is not None:
            return late.combine(r, R, year=a.year, deadline=deadline, filed=a.filed, paid=a.paid, unpaid=v["납부세액"] - a.amend_original_due,
                                kind="income", amend=True, revenue=won_share(a.revenue, a.joint_share), by_due=True)
        if amend:
            if a.withheld or a.withheld_tax:
                r.warnings.append("--amend-original(처음 결정세액)은 원천징수 등 기납부세액이 바뀐 것을 반영하지 않습니다 — 빠뜨린 수입이 3.3% 원천징수된 것이면 "
                                  "처음 신고서의 납부할(환급) 세액을 --amend-original-due 로 넣으세요(환급이면 음수). 그쪽이 실제 더 낼 세액입니다.")
            return late.combine(r, R, year=a.year, deadline=deadline, filed=a.filed, paid=a.paid, unpaid=v["결정세액"] + inpen - a.amend_original,
                                kind="income", amend=True, revenue=won_share(a.revenue, a.joint_share))
        return late.combine(r, R, year=a.year, deadline=deadline, filed=a.filed, paid=a.paid, unpaid=v["납부세액"] - inpen, kind="income",
                            revenue=won_share(a.revenue, a.joint_share), double_entry=a.book_type == "복식부기" or v.get("장부의무") == "복식부기의무자",
                            calculated_tax=v.get("산출세액") if inpen else None, prev_revenue=a.prev_revenue, new_business=a.new_business,
                            already_in=inpen)
    if amend:
        return late.combine(r, R, year=a.year, deadline=deadline, filed=a.filed, paid=a.paid, unpaid=v.get("차가감", 0) - a.amend_original, kind="vat", amend=True)
    return late.combine(r, R, year=a.year, deadline=deadline, filed=a.filed, paid=a.paid, unpaid=v.get("차가감", 0), kind="vat",
                        zero_rated=getattr(a, "zero_rated", 0) or 0)


def run(a):
    """인수 → 계산 결과(Result)"""
    if a.cmd == "income":
        if a.method is None:
            if a.business_income is None and not a.year_end_settled:
                raise SystemExit("--method 장부|단순경비율|기준경비율 이 필요합니다.")
            a.method = "장부"
        ye_note = None
        if a.year_end_settled:
            from taxcalc.common import expense_rates
            if not a.code or a.expenses:
                raise SystemExit("--year-end-settled 는 --code <업종코드> 와 --revenue 로 씁니다 (--expenses 없이).")
            ry = a.rates_year or a.year
            try:
                rows = expense_rates(ry)
            except SystemExit:
                ry = a.year - 1
                rows = expense_rates(ry)
            row = rows.get(a.code)
            if not row:
                raise SystemExit(f"업종코드 {a.code} 가 {ry}년 귀속 경비율 고시에 없습니다.")
            sr = float(row["단순경비율_기본"]) / 100
            a.expenses = round(a.revenue * sr)
            a.method = "장부"
            ye_note = (f"연말정산 사업소득: 소득금액 = 수입 {a.revenue:,} × (1 − 단순경비율 {sr * 100:g}%, {ry}년 귀속 고시 {a.code}) = {a.revenue - a.expenses:,} "
                       f"(시행령 제201조의11④, 시행규칙 제94조의2 — 그 해 고시가 없으면 직전 과세기간 단순경비율). 아래 표의 '필요경비'는 이 계산의 경비 상당액입니다. "
                       "이 소득만 있으면 확정신고를 하지 않아도 됩니다(소득세법 제73조①4호, 간편장부대상자 — 시행령 제137조①). 장부로 신고하려면 증빙 경비가 이 경비 상당액보다 커야 유리합니다. "
                       "수입 4천만원 초과분에 고시의 초과율을 쓰는지는 시행규칙 산식에 없어 기본 단순경비율로만 계산했습니다(확인 필요). 회사에 소득공제신고서를 내지 않으면 본인 기본공제·표준세액공제만 적용됩니다(제144조의2⑤).")
        if a.business_income is not None:
            if a.method != "장부" or a.expenses:
                raise SystemExit("--business-income 은 --method 장부, --expenses 없이 씁니다 (수입 = 소득금액, 경비 0).")
            a.revenue = a.business_income
        deps = []
        for spec in a.dependent:
            parts = spec.split(":")
            rel, age = parts[0], int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
            kw = dict(관계=rel, 나이=age)
            for x in parts[2:]:
                if x.isdigit():
                    kw["소득금액"] = int(x)
                elif x.startswith("급여="):
                    kw["근로소득총급여"] = int(x[3:])
                elif x in ("장애", "장애인"):
                    kw["장애인"] = True
                elif x == "별거":
                    kw["동거"] = False
            deps.append(income_tax.Dependent(**kw))
        r = income_tax.calculate(income_tax.IncomeTaxInput(
            귀속연도=a.year, 총수입금액=a.revenue, 방식=a.method, 필요경비=a.expenses, 업종코드=a.code, 경비율_연도=a.rates_year, 공동사업_지분=a.joint_share, 국외원천수입=a.foreign_income, 외국납부세액=a.foreign_tax,
            주요경비=a.main_expenses, 장부유형=a.book_type, 직전연도수입금액=a.prev_revenue, 신규사업자=a.new_business, 수입금액_미상=a.business_income is not None,
            단순경비율_업종그룹=a.group_simple, 장부_업종그룹=a.group_book,
            이월결손금=a.loss_carryforward,
            공제=income_tax.Deductions(
                부양가족=deps, 부동산임대소득금액=a.rental_income, ISA전환금액=a.isa_transfer, ISA전환_직전적용액=a.isa_transfer_used,
                사업자아님=not (a.revenue or a.other_business_income), 기본공제인원=a.persons, 경로우대인원=a.elderly, 장애인인원=a.disabled, 부녀자=a.woman,
                한부모=a.single_parent, 연금보험료=a.pension_insurance, 노란우산납부액=a.yellow_umbrella,
                기타소득공제=a.deductions, 자녀수_8세이상=a.children, 출산입양=a.birth,
                연금저축납입액=a.pension_savings, 퇴직연금납입액=a.irp, 표준세액공제=not a.no_standard_credit,
                성실사업자=a.diligent, 기장세액공제=a.double_entry_credit, 혼인신고=a.marriage, 고향사랑기부금=a.hometown_donation,
                전자신고=a.e_filing, 기한후신고=a.late_filing, 기타세액공제=a.credits, 성실신고확인비용=a.sincere_cost),
            감면=Relief(종류={"": "", "sme": "중소기업특별", "startup": "창업", "both": "둘다"}[a.relief], 감면업종=a.relief_industry,
                      소기업=True if a.small else False if a.not_small else None, ksic=a.ksic, 수도권=not a.outside_metro,
                      도매업등=a.wholesale_medical, 통관대리업=a.customs_broker, 상시근로자감소=a.employee_decrease,
                      십년이상_성실사업자=a.ten_years_diligent, 창업연도=a.startup_year, 최초소득연도=a.first_income_year,
                      청년=a.youth, 창업지역=a.startup_area, 감면배제=tuple(a.relief_bar), 최소고용_업종=a.startup_staff_group,
                      신성장서비스업=a.new_growth_service, 벤처확인연도=a.venture_year, 벤처_최초소득연도=a.venture_first_income_year,
                      상시근로자_해당=float(a.startup_employees.split(":")[0]) if a.startup_employees else None,
                      상시근로자_직전=float(a.startup_employees.split(":")[1]) if a.startup_employees else None, 감면대상비율=a.relief_share) if a.relief else None,
            원천징수대상수입=a.withheld, 기타기납부세액=a.prepaid, 총급여=a.salary, 근로소득_기납부세액=a.salary_tax_paid,
            기타소득금액=a.other_income, 기타소득_원천징수세액=a.other_withheld, 원천징수세액_직접=a.withheld_tax, 다른사업장_소득금액=a.other_business_income, 총연금액=a.pension_income, 연금_기납부세액=a.pension_withheld,
            부동산임대업_결손=a.rental_loss, 창업_아님=a.not_new_startup))
        if ye_note:
            r.notes.insert(0, ye_note)
    elif a.cmd == "social-insurance":
        if a.count < 1:
            raise SystemExit("--count 는 1 이상입니다.")
        r = social_insurance.calculate(social_insurance.SocialInsuranceInput(같은보수_인원=a.count, 
            부과월=a.month, 월보수=a.wage, 상시근로자=a.employees, 우선지원대상기업=a.priority_support, 산재요율=a.accident_rate,
            국민연금_제외=a.no_pension, 건강보험_제외=a.no_health, 고용_65세이후고용=a.hired_after_65))
    elif a.cmd == "duty":
        r = income_tax.judge_duty(a.year, a.code, a.prev_revenue, a.new_business, a.revenue, a.group_simple, a.group_book)
    elif a.cmd == "vat-prepay":
        r = vat.prepayment(a.year, a.prev_tax, a.simplified, a.converted, a.prev_half)
    elif a.cmd == "depreciation":
        D = dt.date.fromisoformat
        if (a.cost is None) == (a.cost_incl is None):
            raise SystemExit("--cost(취득가액) 또는 --cost-incl(부가세 포함 결제액) 중 하나를 넣습니다.")
        cost = a.cost if a.cost is not None else round(a.cost_incl * 100 / 110)
        r = depreciation.calculate(depreciation.DepreciationInput(
            귀속연도=a.year, 취득가액=cost, 사용개시일=D(a.start), 자산=a.asset, 상각방법=a.method, 내용연수=a.life,
            사업개시_확장용=a.startup_purchase, 대량보유=a.bulk, 폐업일=D(a.closed) if a.closed else None, ksic=a.ksic, 업종코드=a.code, 상각누계액=a.accumulated))
        if a.cost_incl is not None:
            r.notes.insert(0, f"취득가액 {cost:,}원 = 부가세 포함 {a.cost_incl:,}원 × 100/110 — 부가세 {a.cost_incl - cost:,}원은 부가세 신고에서 매입세액으로 공제받는다고 보았습니다. "
                              "간이과세자·면세사업자이거나 매입세액을 공제받지 못하는 자산(승용차 등)이면 --cost 에 부가세 포함 금액을 넣으세요.")
        if a.business_ratio is not None:
            if not 0 < a.business_ratio <= 1:
                raise SystemExit("--business-ratio 는 0보다 크고 1 이하입니다.")
            for k in [k for k, v in r.values.items() if isinstance(v, int) and k != "취득가액"]:
                r.add(f"(겸용) {k} × 사업 사용 비율 {a.business_ratio:g}", round(r.values[k] * a.business_ratio), "사용자가 정한 비율", "소득세법 제33조①5호, 기본통칙 33-61…1", key=f"{k}_사업분")
            r.warnings.append("사업·가사 겸용 자산은 사업에 쓰는 부분이 명확히 구분될 때 그 부분만 필요경비입니다(소득세법 시행령 제61조①1호, 기본통칙 33-61…1). "
                              "비율을 정하는 산식은 법령·집행기준에 없어 입력한 비율로만 계산했습니다 — 사용 기록을 남기고, 부가세 매입세액도 사업 관련 부분만 공제됩니다(부가가치세법 제39조①4호). 확인 필요.")
    elif a.cmd == "vehicle":
        D = dt.date.fromisoformat
        r = vehicle.calculate(vehicle.VehicleInput(
            귀속연도=a.year, 기타비용=a.other_costs, 취득가액=a.cost, 사용개시일=D(a.start), 종료일=D(a.end) if a.end else None,
            임차료=a.rent, 임차유형=a.rent_type, 리스_보험료자동차세=a.lease_insurance_tax, 리스_수선유지비=a.lease_maintenance,
            업무사용비율=a.business_ratio, 보험=a.insurance, 보험_가입일수=a.insured_days, 보험_의무일수=a.required_days,
            차량순번=a.car_index, 특례제외=a.excluded_business, 전기이월액=a.carryover, 신고일=D(a.filed) if a.filed else None))
    elif a.cmd == "vat-conversion-stock":
        D = dt.date.fromisoformat
        assets = []
        for x in a.asset:
            f = x.split(":")
            if len(f) != 3 or f[0] not in ("건물", "구축물", "기타"):
                raise SystemExit(f"--asset {x}: 건물|구축물|기타:취득가액:취득일 형식으로 넣습니다 (비품·차량 등은 '기타').")
            f[0] = "건물" if f[0] == "구축물" else f[0]
            assets.append((f[0], int(f[1].replace(",", "")), D(f[2])))
            if assets[-1][2] > D(a.changed):
                raise SystemExit(f"--asset {x}: 취득일이 일반과세자 변경일({a.changed})보다 뒤입니다 — 변경일 현재 가진 재고품·감가상각자산만 재고매입세액 대상입니다 (부가가치세법 제44조, 시행령 제86조①).")
        r = vat.conversion_stock(D(a.changed), a.stock, assets)
    elif a.cmd == "vat-closure":
        D = dt.date.fromisoformat
        kinds = {"건물": "건물_구축물", "구축물": "건물_구축물", "기타": "그밖"}
        items = []
        for x in a.asset:
            f = x.split(":")
            if len(f) != 3 or f[0] not in kinds:
                raise SystemExit(f"--asset {x}: 건물|구축물|기타:취득가액:취득일 형식으로 넣습니다 (비품·차량 등 감가상각자산은 '기타').")
            if D(f[2]) > D(a.closed):
                raise SystemExit(f"--asset {x}: 취득일이 폐업일({a.closed})보다 뒤입니다 — 폐업할 때 남아 있는 자산만 넣습니다 (부가가치세법 제10조⑥, 시행령 제66조②).")
            items.append(vat.ClosureAsset(kinds[f[0]], int(f[1].replace(",", "")), D(f[2])))
        items += [vat.ClosureAsset("재고", v) for v in a.stock]
        r = vat.closure_stock(D(a.closed), items)
    elif a.cmd == "penalty":
        if not a.deadline:
            if a.type != "고지미납" or not a.notice_due:
                raise SystemExit("--deadline(법정신고기한)이 필요합니다 — --type 고지미납 이면 --notice-date·--notice-due 만으로도 됩니다.")
            a.deadline = a.notice_due
        D = dt.date.fromisoformat
        r = penalties.calculate(penalties.PenaltyInput(
            귀속연도=a.year, 법정신고기한=D(a.deadline), 미납세액=a.unpaid, 유형=a.type, 부정행위=a.fraud,
            신고일=D(a.filed) if a.filed else None, 납부일=D(a.paid) if a.paid else None, 복식부기의무자=a.double_entry,
            수입금액=a.revenue, 영세율과세표준=a.zero_rated, 무기장_산출세액=a.calculated_tax, 직전연도수입=a.prev_revenue, 신규사업자=a.new_business, 법정납부기한=D(a.pay_deadline) if a.pay_deadline else None,
            납부고지일=D(a.notice_date) if a.notice_date else None, 지정납부기한=D(a.notice_due) if a.notice_due else None,
            고지세액=a.notice_amount, 독촉비용=a.dunning_fee,
            매출합계표_공급가액=a.sales_summary, 합계표_제출일=a.summary_filed, 합계표_예정분=a.summary_preliminary,
            분납=tuple((D(x.split(":")[0]), int(x.split(":")[1])) for x in a.partial)), rules(a.year))
    elif a.cmd == "statement-penalty":
        dl = a.deadline
        if dl is None:
            if a.kind != "지급명세서":
                raise SystemExit("간이지급명세서·일용근로 지급명세서는 --deadline(지급한 달의 다음 달 말일 등)을 넣습니다 — python tools/deadlines.py --paid-on <지급일> 로 확인.")
            dl = next(x["기한"] for x in __import__("deadlines").deadlines(a.year) if x["이름"] == "지급명세서 제출 (사업소득·근로소득)")
        r = penalties.statement(a.year, a.kind, a.amount, dl, a.filed, rules(a.year))
    elif a.cmd == "entertainment":
        r = penalties.entertainment(a.year, a.revenue, a.spent, a.months, not a.non_sme, a.related_revenue, a.no_proof, rules(a.year))
    elif a.cmd == "invoice-penalty":
        r = penalties.invoice(a.year, a.kind, a.amount, rules(a.year))
    elif a.cmd == "account-penalty":
        r = penalties.business_account(a.year, a.revenue, a.deadline or penalties.roll_off_day(dt.date(a.year, 6, 30)), a.registered, a.trade_total, a.unused, rules(a.year))
    elif a.cmd == "cash-receipt-enroll-penalty":
        r = penalties.cash_receipt_enroll(a.year, a.revenue, a.days, rules(a.year))
    elif a.cmd == "cash-receipt-penalty":
        r = penalties.cash_receipt(a.year, a.amount, a.self_reported, rules(a.year))
    elif a.cmd == "interim":
        r = penalties.interim(a.year, a.base_tax, a.half_income, a.deductions, a.credits, a.withheld, rules(a.year), a.loss)
    elif a.cmd == "rent-deposit":
        D = dt.date.fromisoformat
        r = deemed_rent.calculate(deemed_rent.DeemedRentInput(
            귀속연도=a.year, 보증금=a.deposit, 시작일=D(a.start), 종료일=D(a.end), 주택=a.housing,
            건설비상당액=a.construction_cost, 수입이자등=a.interest_income, 추계=a.estimate), rules(a.year))
    elif a.cmd == "employment-credit":
        ys, os_ = [float(x) for x in a.youth.split(":")], [float(x) for x in a.others.split(":")]
        if any(x < 0 for x in ys + os_):
            raise SystemExit("--youth·--others 인원은 0 이상으로 넣습니다.")
        if len(ys) != len(os_) or len(ys) < 2:
            raise SystemExit("--youth 와 --others 는 같은 개수(해당:직전[:전전[:전전전]])로 넣습니다.")
        r = employment.calculate(a.year, ys, os_, a.outside_metro, rules(a.year))
    elif a.cmd == "installment":
        r = installment.calculate(a.year, a.due, a.local, a.sincere, rules(a.year))
    elif a.cmd == "other-income":
        r = other_income.calculate(other_income.OtherIncomeInput(귀속연도=a.year, 지급액=a.paid, 종합소득과세표준_기타소득제외=a.base, 종류=a.kind, 실제경비=a.actual_expense), rules(a.year))
    elif a.cmd == "housing-rent":
        r = housing_rent.calculate(housing_rent.HousingRentInput(귀속연도=a.year, 총수입금액=a.revenue, 등록임대주택=a.registered, 등록분_수입금액=a.registered_revenue, 다른종합소득금액=a.other_income,
                                                              종합소득과세표준_주택임대제외=a.base, 종합과세_소득금액=a.comprehensive_income), rules(a.year))
    elif a.cmd == "health-insurance":
        r = health_insurance.calculate(health_insurance.HealthInsuranceInput(
            소득귀속연도=a.year, 가입자=a.type, 사업소득금액=a.business_income, 금융소득=a.financial, 근로소득=a.salary,
            연금소득=a.pension, 기타소득금액=a.other_income, 재산과세표준=a.property_base or 0, 재산입력=a.property_base is not None, 임차평가액=a.lease_eval))
        if getattr(a, "type", "지역") == "직장" and (a.property_base or a.lease_eval):
            r.warnings.append("직장가입자의 보수 외 소득월액보험료에는 재산 보험료가 없어 --property-base·--lease-eval 은 쓰지 않았습니다 (국민건강보험법 제69조④).")
    elif a.cmd == "dependent-check":
        r = dependent.calculate(dependent.DependentInput(
            소득귀속연도=a.year, 관계=a.relation, 동거=not a.apart, 사업자등록=a.registered, 사업소득금액=a.business_income,
            주택임대소득=a.housing_rent, 장애인_유공자=a.disabled_or_veteran, 금융소득=a.financial, 근로소득=a.salary,
            연금소득=a.pension, 기타소득금액=a.other_income, 재산세과세표준=a.property_base, 기혼=a.married or a.spouse_income is not None,
            동거_미확인=a.cohabit_unknown, 배우자_소득합계=a.spouse_income, 배우자_사업소득금액=a.spouse_business, 배우자_사업자등록=a.spouse_registered))
    elif a.cmd == "vat-general":
        if a.sales is None and a.sales_incl is None and not (a.zero_rated or a.purchase_tax or a.purchase or a.purchase_supply):
            raise SystemExit("--sales(부가세 제외 매출) 또는 --sales-incl(부가세 포함 매출)이 필요합니다. 매출이 없는 신고는 --sales 0.")
        a.sales, a.sales_incl = a.sales or 0, a.sales_incl or 0
        r = vat.general(vat.GeneralVatInput(
            귀속연도=a.year, 과세공급가액=a.sales, 영세율공급가액=a.zero_rated, 공제매입세액=a.purchase_tax,
            매입공급대가=a.purchase, 불공제매입공급대가=a.nondeductible_purchase, 대손금액=a.bad_debt, 면세농산물매입액=a.farm_purchase, 의제매입_업종=a.farm_type,
            의제매입_과세표준=a.farm_base, 기타공제세액=a.credits, 예정고지세액=a.prepaid, 과세공급대가=a.sales_incl,
            카드발행금액=a.card_sales, 카드공제_기사용=a.card_credit_used, 직전연도공급가액=a.prev_supply, 전자신고=a.e_filing, 기한후신고=a.late_filing, 공통매입공급대가=a.common_purchase, 공통매입_면세비율=a.common_ratio, 면세공급가액=a.exempt_sales, 환입에누리대가=a.returns, 매입공급가액=a.purchase_supply, 재고매입세액=a.stock_credit))
        if a.period and not getattr(a, "closed_on", None):
            r.제목 = r.제목.replace("년 과세기간)", f"년 제{a.period}기 — {'1.1.~6.30.' if a.period == 1 else '7.1.~12.31.'})")
        if a.common_ratio is not None and not a.common_purchase:
            r.warnings.append("--common-ratio 는 공통매입(--common-purchase)의 면세 비율이라, 공통매입 없이 넣으면 쓰지 않습니다.")
    else:
        from taxcalc.industry_groups import classify
        sales, auto_notes = {}, []
        for kv in a.sales:
            k, _, v = kv.partition("=")
            sales[k] = sales.get(k, 0) + int(v)
        for kv in a.sales_code:
            code, _, v = kv.partition("=")
            c = classify(code, a.year)
            if c.간이배제확정:
                print(f"✗ 업종코드 {code}는 간이과세 배제 업종입니다: {'; '.join(c.간이배제) or c.간이업종키.확인}")
                raise SystemExit(1)
            if not c.간이업종키.값:
                print(f"✗ 업종코드 {code}의 간이과세 업종키를 정할 수 없습니다 (후보 {c.간이업종키.후보}). --sales 업종키=금액 으로 직접 지정하세요.")
                raise SystemExit(1)
            sales[c.간이업종키.값] = sales.get(c.간이업종키.값, 0) + int(v)
            auto_notes.append(f"업종코드 {code} → 업종키 '{c.간이업종키.값}' (자동 판정: {'; '.join(c.간이업종키.근거[:1])})")
            auto_notes += [f"업종코드 {code} 확인: {x}" for x in c.간이업종키.확인 + c.간이배제 + c.안내]
        if not sales:
            raise SystemExit("--sales 또는 --sales-code 가 필요합니다.")
        if a.sales and not a.sales_code:
            auto_notes.append("업종키를 직접 지정했습니다. 업종별 부가가치율 구분은 KSIC 기준이니 `tools/industry.py <업종코드>`로 확인하세요.")
        if a.until_june and a.months not in (6, 12):
            raise SystemExit(f"--until-june 은 1.1.~6.30. 과세기간(6개월)으로 계산합니다 — --months {a.months} 와 함께 쓰지 않습니다.")
        r = vat.simplified(vat.SimplifiedVatInput(a.year, sales, a.purchase, a.credits, a.prepaid, 6 if a.until_june else a.months, 일반전환_상반기=a.until_june,
                                                  카드발행금액=a.card_sales, 카드공제_기사용=a.card_credit_used, 전자신고=a.e_filing, 기한후신고=a.late_filing))
        r.warnings = [x for x in auto_notes if "확인" in x] + r.warnings
        r.notes = [x for x in auto_notes if "확인" not in x] + r.notes
    if a.cmd == "income":
        _salary_gap(a, r)
        ign = []
        if a.expenses and a.method != "장부":
            ign.append(f"--expenses(장부상 필요경비)는 {a.method} 방식에서 쓰지 않습니다 — 경비는 경비율로 계산했습니다")
        if a.main_expenses and a.method != "기준경비율":
            ign.append(f"--main-expenses(주요경비)는 기준경비율 방식에만 씁니다")
        if a.rates_year and a.method == "장부" and not a.year_end_settled:
            ign.append("--rates-year 는 경비율 방식에만 씁니다 (장부 방식은 경비율을 쓰지 않음)")
        if a.new_business and a.prev_revenue is not None and not any("직전연도 수입금액이 없으므로" in w for w in r.warnings):
            ign.append(f"그 해 개업(--new-business)이면 직전연도 수입금액이 없으므로 --prev-revenue {a.prev_revenue:,} 는 쓰지 않았습니다 — 전년에도 사업을 했으면 --new-business 를 빼세요")
        r.warnings += [x + "." for x in ign]
    if a.cmd in ("income", "vat-general", "vat-simple") and not getattr(a, "late_filing", False) and getattr(a, "amend_original", None) is None and getattr(a, "amend_original_due", None) is None \
            and (getattr(a, "filed", None) or getattr(a, "paid", None)):
        r.warnings.append("--filed·--paid 는 기한 후 신고(--late-filing)나 수정신고(--amend-original)와 함께 쓸 때만 가산세를 계산합니다 — 이번 결과에는 가산세가 없습니다.")
    if a.cmd in ("income", "vat-general", "vat-simple") and (getattr(a, "late_filing", False) or getattr(a, "amend_original", None) is not None or getattr(a, "amend_original_due", None) is not None):
        if a.late_filing and (a.amend_original is not None or getattr(a, "amend_original_due", None) is not None):
            raise SystemExit("--late-filing(기한 후 신고)과 --amend-original(수정신고)은 함께 쓰지 않습니다.")
        r = _late(a, r)
    return r


FORMATS = ("날짜는 YYYY-MM-DD 형식의 실제 날짜 (예: 2026-06-01), --sales 는 업종키=금액, --sales-code 는 업종코드=금액, "
           "--asset 은 종류:금액:취득일 (종류는 건물/구축물/기타), --partial 은 날짜:금액, --startup-employees 는 해당연도:직전연도 인원")


def _salary_gap(a, r) -> None:
    """근로소득 + 사업소득에서 연말정산 공제를 넣지 않았으면 ⑥이 크게 나온다 — 근로소득만의 결정세액과 입력한 결정세액을 견줘 빠진 공제를 추정한다."""
    if not (a.salary and a.salary_tax_paid is not None and not a.deductions and not a.credits and (a.revenue or a.other_business_income)
            and not a.late_filing and a.amend_original is None and getattr(a, "amend_original_due", None) is None and not getattr(a, "_salary_only", False)):
        return
    import copy
    b = copy.copy(a)
    b._salary_only = True
    b.revenue, b.expenses, b.main_expenses, b.business_income, b.other_business_income = 0, 0, 0, None, 0
    b.withheld, b.withheld_tax, b.method, b.prev_revenue, b.new_business, b.relief = 0, 0, "장부", None, False, ""
    b.year_end_settled, b.sincere_cost = False, 0
    # 근로소득 외 소득·그에 딸린 공제는 모두 뺀다 — det0 은 '근로소득만의 결정세액'이어야 한다
    b.other_income, b.other_withheld, b.pension_income, b.pension_withheld = 0, 0, 0, 0
    b.rental_income, b.rental_loss, b.foreign_income, b.foreign_tax, b.loss_carryforward, b.joint_share = 0, False, 0, 0, 0, None
    b.yellow_umbrella, b.pension_savings, b.irp, b.isa_transfer = 0, 0, 0, 0
    try:
        det0 = run(b).values.get("결정세액")
    except (SystemExit, Exception):
        return
    if not isinstance(det0, int):
        return
    gap = det0 - a.salary_tax_paid
    if gap <= max(50_000, a.salary_tax_paid * 0.05):
        return
    est = r.values.get("납부세액")
    r.add("참고: 연말정산 공제 반영 추정 납부(환급)세액", est - gap if isinstance(est, int) else None,
          f"⑥ {est:,} − 빠진 공제 추정 {gap:,} (근로소득만의 결정세액 {det0:,} − 입력한 연말정산 결정세액 {a.salary_tax_paid:,})" if isinstance(est, int) else "",
          "추정 — 공제 금액은 원천징수영수증으로 확인")
    r.warnings.insert(0, f"연말정산 공제(--deductions·--credits)를 넣지 않아 ⑥이 크게 나옵니다: 이 도구로 근로소득만 계산한 결정세액은 {det0:,}원인데 입력한 연말정산 결정세액은 {a.salary_tax_paid:,}원이라 "
                         f"약 {gap:,}원의 공제가 빠져 있습니다. 그 공제를 그대로 받는다고 보면 추가 납부(환급)는 표의 '참고' 행 금액 정도입니다 — "
                         "정확히는 근로소득 원천징수영수증의 소득공제·세액공제 금액을 넣어 다시 계산하세요. (연금계좌·노란우산 등 이번 입력의 공제는 비교에서 뺐습니다 — 연말정산에서 이미 받았다면 중복이니 빼고 계산하세요.)")


def checked(a, fn):
    """음수·형식이 틀린 입력을 오류 추적 화면 대신 안내문으로 돌려준다. fn(a)의 결과를 반환."""
    for k, v in vars(a).items():
        for x in (v if isinstance(v, list) else [v]):
            if isinstance(x, (int, float)) and not isinstance(x, bool) and x < 0 and k not in ("ret", "amend_original_due") and not (k == "base" and getattr(a, "cmd", "") == "housing-rent"):  # 수익률은 손실 가정(음수) 가능
                raise SystemExit(f"--{k.replace('_', '-')} 값 {x:,}: 금액·인원은 0 이상으로 넣습니다 (환급·결손은 계산 결과로 나옵니다).")
    if getattr(a, "cmd", "") == "income":
        if not a.dependent:
            if a.persons < 1:
                raise SystemExit("--persons 는 본인을 포함한 기본공제 인원이라 1 이상입니다 (본인 기본공제는 항상 있음, 소득세법 제50조①1호).")
            if a.elderly > a.persons or a.disabled > a.persons:
                raise SystemExit(f"--elderly·--disabled 는 기본공제대상자(--persons {a.persons}, 본인 포함) 중 인원이라 그보다 클 수 없습니다 (소득세법 제51조①).")
            if a.children > a.persons - 1:
                raise SystemExit(f"--children {a.children}: 자녀세액공제는 기본공제대상자인 자녀만이라(소득세법 제59조의2①) 자녀 수만큼 --persons 에 포함해야 합니다 (지금 본인 외 {a.persons - 1}명).")
        if a.withheld and a.business_income is None and a.withheld > a.revenue:   # --business-income 은 소득금액이라 지급총액과 비교 못 함
            raise SystemExit(f"--withheld {a.withheld:,}(3.3% 떼기 전 지급총액)가 총수입금액 --revenue {a.revenue:,}보다 큽니다 — 원천징수 대상 수입은 총수입금액 안의 금액입니다.")
        if a.small and a.not_small:
            raise SystemExit("--small-enterprise 와 --not-small 은 함께 쓰지 않습니다.")
    if getattr(a, "months", 12) not in range(1, 13):
        raise SystemExit(f"--months {a.months}: 과세기간 개월 수는 1~12입니다 (1개월 미만은 1개월로, " + ("소득세법 제35조③" if getattr(a, "cmd", "") == "entertainment" else "부가가치세법 제69조③") + ").")
    for k in ("relief_share", "common_ratio"):
        x = getattr(a, k, None)
        if x is not None and not (0 <= x <= 1):          # nan·inf 도 여기서 걸린다
            raise SystemExit(f"--{k.replace('_', '-')} {x}: 비율은 0~1 사이로 넣습니다 (예: 60%면 0.6).")
    if getattr(a, "cmd", "") == "entertainment" and (getattr(a, "related_revenue", 0) or 0) > a.revenue:
        raise SystemExit(f"--related-revenue {a.related_revenue:,}: 특수관계인과의 거래 수입금액은 총수입금액(--revenue {a.revenue:,}) 안의 금액입니다.")
    if getattr(a, "cmd", "") == "vehicle" and not (getattr(a, "rent", 0) or 0) and ((getattr(a, "lease_insurance_tax", 0) or 0) or (getattr(a, "lease_maintenance", 0) or 0)):
        raise SystemExit("--lease-insurance-tax·--lease-maintenance 는 리스료(--rent)에 들어 있는 금액이라 --rent(와 --rent-type 리스)와 함께 씁니다.")
    if getattr(a, "cmd", "") == "vehicle" and getattr(a, "rent_type", "") == "리스" and \
            (getattr(a, "lease_insurance_tax", 0) or 0) + (getattr(a, "lease_maintenance", 0) or 0) > (getattr(a, "rent", 0) or 0):
        raise SystemExit("리스료에 포함된 보험료·자동차세(--lease-insurance-tax)와 수선유지비(--lease-maintenance)의 합이 리스료(--rent)보다 큽니다 — "
                         "두 값은 리스료 안에 들어 있는 금액만 넣습니다 (소득세법 시행규칙 제42조⑥).")
    for x in (getattr(a, "asset", None) or []) if isinstance(getattr(a, "asset", None), list) else []:
        f = str(x).split(":")
        if len(f) == 3 and f[1].replace(",", "").lstrip("-").isdigit() and int(f[1].replace(",", "")) < 0:
            raise SystemExit(f"--asset {x}: 취득가액은 0 이상으로 넣습니다.")
    try:
        return fn(a)
    except (FileNotFoundError, OverflowError) as e:
        if isinstance(e, FileNotFoundError) and "rules" in str(e):
            raise SystemExit(f"그 연도의 계산 규칙 파일이 없습니다 ({Path(str(e.filename)).name}). 규칙이 있는 연도로 넣거나 reference/rules/<연도>.json 을 먼저 만드세요 "
                             "(--closed-on·--deadline 등 날짜의 연도도 확인).")
        if isinstance(e, OverflowError):
            raise SystemExit(f"입력한 날짜나 숫자가 계산할 수 있는 범위를 벗어났습니다 ({e}). {FORMATS}.")
        raise
    except (ValueError, KeyError, IndexError) as e:
        import traceback
        where = traceback.extract_tb(e.__traceback__)[-1]
        if Path(where.filename).name not in ("calc.py", "_strptime.py") and not isinstance(e, ValueError):
            raise  # 계산 모듈 안의 오류는 입력 문제가 아니다
        raise SystemExit(f"입력 형식을 확인하세요 ({type(e).__name__}: {e}). 날짜는 YYYY-MM-DD 형식의 실제 날짜(예: 2026-06-01)입니다. "
                         f"`python tools/calc.py {getattr(a, 'cmd', '')} -h` 로 이 계산의 입력 형식을 보세요.")


def hoist(argv: list[str], flags: tuple[str, ...] = ("--json",), with_value: tuple[str, ...] = (), ignore: tuple[str, ...] = ()) -> list[str]:
    """전체 옵션(--json, report.py 의 --no-log·--out)을 하위 명령 뒤에 써도 되게 맨 앞으로 옮긴다. ignore 는 버린다."""
    front, rest, i = [], [], 0
    while i < len(argv):
        x = argv[i]
        if x in ignore:
            pass
        elif x in flags:
            front.append(x)
        elif x in with_value and i + 1 < len(argv):
            front += [x, argv[i + 1]]
            i += 1
        elif any(x.startswith(w + "=") for w in with_value):
            front.append(x)
        else:
            rest.append(x)
        i += 1
    return front + rest


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    a = build_parser().parse_args(hoist(sys.argv[1:], ignore=("--no-log",)))   # calc.py 는 기록을 남기지 않으므로 --no-log 는 무시
    r = checked(a, run)
    import officelog
    officelog.result(r, a.cmd, getattr(a, "year", None))   # 사무실 화면이 켜져 있을 때만 기록
    if a.json:
        print(json.dumps({"제목": r.제목, "값": r.values, "단계": [s.__dict__ for s in r.steps],
                          "경고": r.warnings, "참고": r.notes}, ensure_ascii=False, indent=2))
    else:
        print(r.markdown())


if __name__ == "__main__":
    main()
