"""성질 7: 경계-1 / 경계 / 경계+1 을 넣어 처리(이하·미만)가 조문 문언과 맞는지 눈으로 본다."""
import sys
from common import call

T = [
 ("분납 1천만 '초과' (소득세법 77)", ["installment", "--year=2025"], "--due", 10000000, None),
 ("분납 2천만 (시행령 140: 2천만 이하 → 1천만 초과분, 초과 → 50%)", ["installment", "--year=2025"], "--due", 20000000, None),
 ("중간예납 50만 '미만' 미징수 (소득세법 86)", ["interim", "--year=2025", "--half-income=0"], "--base-tax", 1000000, None),
 ("예정고지 50만 '미만' (부가세법 48③)", ["vat-prepay", "--year=2025"], "--prev-tax", 1000000, None),
 ("간이 납부면제 4,800만 '미만' (부가세법 69)", ["vat-simple", "--year=2025", "--industry=소매음식"], "--sales", 48000000, None),
 ("간이 기준 1억400만 '미달' (시행령 109)", ["vat-simple", "--year=2025", "--industry=소매음식"], "--sales", 104000000, None),
 ("건보 금융소득 1천만 '이하' 제외", ["health-insurance", "--year=2025", "--type=지역", "--business-income=10000000"], "--financial", 10000000, None),
 ("피부양자 소득합계 2천만 '이하'", ["dependent-check", "--year=2025", "--relation=부모"], "--pension", 20000000, None),
 ("피부양자 사업소득 500만 '이하'(미등록)", ["dependent-check", "--year=2025", "--relation=부모"], "--business-income", 5000000, None),
 ("피부양자 재산 5.4억 '초과'", ["dependent-check", "--year=2025", "--relation=부모", "--pension=15000000"], "--property-base", 540000000, None),
 ("피부양자 재산 9억 '초과'", ["dependent-check", "--year=2025", "--relation=부모"], "--property-base", 900000000, None),
 ("피부양자 재산 5.4억 초과 + 소득 1천만 '이하'", ["dependent-check", "--year=2025", "--relation=부모", "--property-base=600000000"], "--pension", 10000000, None),
 ("즉시상각 100만 '이하' (시행령 67④)", ["depreciation", "--year=2025", "--start=2025-03-01", "--asset=비품"], "--cost", 1000000, None),
 ("기타소득 건별 5만 '이하' 과세최저한 (소득세법 84)", ["other-income", "--year=2025", "--kind=강연"], "--paid", 125000, None),
 ("기타소득금액 300만 '이하' 분리과세 선택 (소득세법 14③8)", ["other-income", "--year=2025", "--kind=강연"], "--paid", 7500000, None),
 ("카드공제 직전 공급가액 10억 '초과' 제외", ["vat-general", "--year=2025", "--sales=110000000", "--card-sales=55000000"], "--prev-supply", 1000000000, None),
 ("의제매입 과표 1억 '이하'", ["vat-general", "--year=2025", "--sales=110000000", "--farm-purchase=100000000", "--farm-type=음식점"], "--farm-base", 100000000, None),
 ("의제매입 과표 2억 '이하'", ["vat-general", "--year=2025", "--sales=110000000", "--farm-purchase=300000000", "--farm-type=음식점"], "--farm-base", 200000000, None),
 ("공통매입세액 5만 '미만' (시행령 81②2)", ["vat-general", "--year=2025", "--sales=11000000", "--exempt-sales=5000000"], "--common-purchase", 550000, None),
 ("면세비율 5% '미만' (시행령 81②1)", ["vat-general", "--year=2025", "--sales=104500000", "--common-purchase=11000000"], "--exempt-sales", 5000000, None),
 ("면세비율 5% 미만이어도 공통매입세액 5백만 '이상'이면 안분", ["vat-general", "--year=2025", "--sales=1100000000", "--exempt-sales=1000000"], "--common-purchase", 55000000, None),
 ("부녀자 종합소득금액 3천만 '이하'", ["income", "--year=2025", "--woman"], "--business-income", 30000000, None),
 ("연금계좌 4,500만 '이하' 15%", ["income", "--year=2025", "--irp=3000000"], "--business-income", 45000000, None),
 ("노란우산 4천만 '이하' 600만", ["income", "--year=2025", "--yellow-umbrella=6000000"], "--business-income", 40000000, None),
 ("노란우산 1억 '이하' 400만", ["income", "--year=2025", "--yellow-umbrella=6000000"], "--business-income", 100000000, None),
 ("성실신고 15억 '이상'(도소매)", ["income", "--year=2025", "--method=장부", "--expenses=1400000000", "--code=523954"], "--revenue", 1500000000, None),
 ("단순경비율 직전 6천만 '미달'(도소매)", ["income", "--year=2025", "--method=단순경비율", "--code=523954", "--revenue=20000000"], "--prev-revenue", 60000000, None),
 ("단순경비율 직전 2,400만 '미달'(서비스 940909→3,600만 특례?)", ["income", "--year=2025", "--method=단순경비율", "--code=940909", "--revenue=20000000"], "--prev-revenue", 36000000, None),
 ("단순경비율 당해 수입 7,500만 '이상' 배제(서비스)", ["income", "--year=2025", "--method=단순경비율", "--code=940909", "--prev-revenue=20000000"], "--revenue", 75000000, None),
 ("복식부기 직전 3억 '미달'→간편(도소매)", ["income", "--year=2025", "--method=장부", "--expenses=100000000", "--revenue=200000000", "--code=523954", "--double-entry-credit"], "--prev-revenue", 300000000, None),
 ("무기장 소규모 4,800만 '미달'", ["income", "--year=2025", "--method=기준경비율", "--code=523954", "--revenue=50000000", "--main-expenses=10000000"], "--prev-revenue", 48000000, None),
 ("근로 총급여 500만 '이하' 부양가족", ["income", "--year=2025", "--business-income=50000000"], "--dependent", None, ["배우자:40:0:5000000", "배우자:40:0:5000001"]),
 ("부양가족 소득금액 100만 '이하'", ["income", "--year=2025", "--business-income=50000000"], "--dependent", None, ["배우자:40:1000000", "배우자:40:1000001"]),
 ("부양가족 나이 직계존속 60 이상 / 직계비속 20 이하 / 경로 70 이상", ["income", "--year=2025", "--business-income=50000000"], "--dependent", None, ["부모:59", "부모:60", "부모:69", "부모:70", "자녀:20", "자녀:21", "자녀:7", "자녀:8"]),
 ("납부지연 150만 '미만' 고지 후 (국기법 47의4⑧)", ["penalty", "--year=2025", "--deadline=2026-06-01", "--type=고지미납", "--notice-date=2026-07-01", "--notice-due=2026-07-31", "--paid=2026-10-31"], "--unpaid", 1500000, None),
]
for name, base, opt, b, lst in T:
    print("##", name)
    vals = lst if lst else [b - 1, b, b + 1]
    for v in vals:
        argv = base + [f"{opt}={v}"]
        st, r = call(argv)
        if st != "ok":
            print(f"   {v}: [{st}] {str(r)[:230]}"); continue
        keys = ["합계", "차가감", "납부세액", "분납한도", "예정고지", "중간예납", "연보험료", "판정", "즉시상각", "원천징수", "가산세합계", "인적공제", "장부의무", "성실신고확인대상", "과세표준"]
        s = "; ".join(f"{k}={r.values[k]}" for k in keys if k in r.values)
        if not s: s = str({k: v for k, v in list(r.values.items())[:8]})
        w = " | ".join(x[:110] for x in (r.warnings[:2]))
        print(f"   {v}: {s[:330]}" + (f"   ⚠ {w}" if w else ""))
