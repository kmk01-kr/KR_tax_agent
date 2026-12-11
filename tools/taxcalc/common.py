"""공통: 규칙 로딩, 누진세 계산, 계산 과정(Step) 기록과 출력."""

from __future__ import annotations

import csv
import json
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RULES_DIR = ROOT / "reference" / "rules"


@lru_cache
def rules(year: int) -> dict:
    p = RULES_DIR / f"{year}.json"
    if not p.exists():
        have = ", ".join(sorted(x.stem for x in RULES_DIR.glob("*.json")))
        raise SystemExit(f"{year}년 귀속 규칙이 없습니다 (있는 연도: {have}). reference/rules/{year}.json 을 먼저 만드세요.")
    return json.loads(p.read_text(encoding="utf-8"))


@lru_cache
def expense_rates(year: int) -> dict[str, dict]:
    rel = rules(year)["경비율"]
    if not rel:
        have = sorted(int(p.name) for p in (ROOT / "reference" / "expense-rates").iterdir() if p.is_dir() and p.name.isdigit() and int(p.name) < year)
        latest = have[-1] if have else year - 1
        raise SystemExit(f"{year}년 귀속 경비율 고시가 아직 없습니다 (보통 다음 해 3월 발표). 장부 방식으로 계산하거나, 참고 추정이 필요하면 "
                         f"--rates-year {latest} 로 저장된 가장 최근 고시({latest}년 귀속)를 빌려 쓰세요(결과는 '추정'으로 표시). 고시 발표 후에는 convert_expense_rates.py 로 수집합니다.")
    p = ROOT / rel
    with p.open(encoding="utf-8") as f:
        return {r["업종코드"]: r for r in csv.DictReader(f)}


def industry_row(year: int, code: str) -> tuple[dict | None, int | None]:
    """업종코드의 고시 행 (업종명·업태 확인용). 그 연도 고시가 없으면 가장 최근 연도 고시 → (행, 쓴 연도)."""
    if rules(year)["경비율"]:
        return expense_rates(year).get(code), year
    for p in sorted(RULES_DIR.glob("*.json"), reverse=True):
        y = int(p.stem)
        if rules(y)["경비율"]:
            return expense_rates(y).get(code), y
    return None, None


def won(x: float) -> int:
    """원 미만 절사. 부동소수 오차(36,000,000 × 0.641 = 23,075,999.999…)는 금액 크기에 비례해 보정한다."""
    return int(math.floor(x + max(1e-9, abs(x) * 4e-15)))


def progressive(base: int, table: list[dict]) -> tuple[int, dict]:
    """법 조문 방식: 누적세액 + (구간 초과액 × 세율). (세액, 적용 구간) 반환"""
    if base <= 0:
        return 0, table[0]
    b = [t for t in table if base > t["초과"]][-1]
    # 원 미만은 반올림한다 — 홈택스 전자신고서의 산출세액(예: 과세표준 1,136,842 × 6% = 68,210.52 → 68,211)과 맞춘다.
    x = b["누적세액"] + (base - b["초과"]) * b["세율"]
    return won(x + 0.5), b


# 한 줄 결론으로 올릴 값 — 앞에 있는 것이 먼저다 (가산세·기한후 합계가 있으면 그것이 실제로 낼 돈)
HEAD_KEYS = ("기한후_납부합계", "수정신고_추가납부", "차가감", "납부세액", "분리과세_세액", "상각범위액", "가산세합계", "가산세", "예정고지")


# HEAD_KEYS 에 해당하는 값이 없는 계산: (있어야 하는 키들, [(보일 키, 이름 — None 이면 단계 이름)]) — 위에서부터 처음 맞는 것
# 어느 쪽이 유리한지는 적지 않는다 (금액만 나란히)
HEAD_SPECS = (
    (("소득세_간주임대료",), (("소득세_간주임대료", None), ("부가세", "부가가치세 매출세액 (간주임대료)"))),
    (("기타소득금액", "원천징수"), (("원천징수", None), ("종합과세_추가세액", "종합과세를 고르면 추가 산출세액"))),
    (("사업주부담", "근로자부담"), (("사업주부담", None), ("근로자부담", None))),
    (("연보험료",), (("연보험료", "12개월 보험료 합계 추정 (건강 + 장기요양)"),)),
    (("분납액", "최소납부"), (("분납액", "분납할 수 있는 소득세"), ("최소납부", "기한 안에 내야 하는 소득세"))),
    (("인정액", "한도초과"), (("인정액", None), ("한도초과", None))),
    (("필요경비", "불산입_업무외"), (("필요경비", None), ("불산입_업무외", None))),
    (("고지세액",), (("고지세액", None), ("추계액", None))),
    (("공제액",), (("공제액", None),)),
    (("재고매입세액",), (("재고매입세액", None),)),
    (("매출세액", "공급가액"), (("매출세액", None),)),
)


@dataclass
class Step:
    항목: str
    금액: int | None
    산식: str = ""
    근거: str = ""


@dataclass
class Result:
    제목: str
    steps: list[Step] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    values: dict = field(default_factory=dict)
    labels: dict = field(default_factory=dict)   # values 키 → 그 값을 낸 단계 이름 (한 줄 결론에 쓴다)

    def mark_provisional(self, R: dict, vat: bool = False) -> None:
        """잠정 규칙(과세기간이 끝나기 전 현행 법령 기준)이면 경고를 붙인다. 부가세는 공급일 시행 법령이 기준이라 문구가 다르다."""
        if R.get("상태") == "잠정" and vat:
            self.warnings.append(f"{R['귀속연도']}년 규칙은 잠정입니다 ({R['기준일']} 현재 시행 법령 기준). 부가가치세율·공제율은 공급일에 시행 중인 법령을 따르므로, "
                                 "그 뒤에 공급하는 분은 그 사이 법령 개정이 있으면 달라질 수 있습니다(이미 지난 공급분은 영향 없음).")
            return
        if R.get("상태") == "잠정":
            self.warnings.append(f"{R['귀속연도']}년 귀속 규칙은 잠정입니다 ({R['기준일']} 현재 시행 법령 기준). "
                                 "과세기간 종료 뒤 확정 법령(종합소득세는 경비율 고시도)으로 다시 계산해야 합니다.")

    def add(self, 항목: str, 금액: int | None, 산식: str = "", 근거: str = "", key: str | None = None) -> int | None:
        self.steps.append(Step(항목, 금액, 산식, 근거))
        if key:
            self.values[key] = 금액
            self.labels[key] = 항목
        return 금액

    def main_parts(self) -> list[tuple[str, str, int]]:
        """이 계산의 결론이 되는 값들 [(키, 이름, 금액)] — 첫 번째가 대표 값. 없으면(판정만 하는 계산 등) 빈 목록."""
        def ok(k):
            v = self.values.get(k)
            return isinstance(v, int) and not isinstance(v, bool)
        def part(k, name=None):
            label = name or re.sub(r"^[①-⑳]\s*", "", self.labels.get(k, k))
            return (k, re.sub(r"\s*←.*$", "", label), self.values[k])
        k = next((k for k in HEAD_KEYS if ok(k)), None)
        if k:
            out = [part(k)]
            if k == "납부세액" and ok("합계") and "추정" in self.labels.get("합계", ""):
                out.append(("합계", "지방소득세 포함 납부(환급) 추정", self.values["합계"]))
            return out
        for need, show in HEAD_SPECS:
            if all(ok(x) for x in need):
                return [part(x, name) for x, name in show if ok(x)]
        return []

    def main_key(self) -> str | None:
        parts = self.main_parts()
        return parts[0][0] if parts else None

    @staticmethod
    def _amount(x: int, name: str) -> str:
        """"납부(환급)세액" → 부호에 따라 "납부세액: N원" / "환급세액: N원"."""
        name = name.replace("납부(환급)", "환급" if x < 0 else "납부")
        return f"{name}: {'환급 ' if x < 0 and '환급' not in name else ''}{abs(x):,}원"

    def main_amount(self) -> str | None:
        """결론이 되는 금액 한 마디 (예: "납부세액: 1,745,000원") — 한 줄 결론과 사무실 화면이 같은 말을 쓴다."""
        parts = self.main_parts()
        return self._amount(parts[0][2], parts[0][1]) if parts else None

    def headline(self) -> str | None:
        """표 위에 붙이는 한 줄 결론. 결론이 되는 금액이 없으면 None — 그때는 표와 경고를 읽고 답한다."""
        parts = self.main_parts()
        if not parts:
            return None
        out = f"**{self._amount(parts[0][2], parts[0][1])}**" + "".join(" · " + self._amount(v, name) for _, name, v in parts[1:])
        if any("잠정" in w for w in self.warnings):
            out += " · 잠정(확정 전 규칙)"
        n = len(set(self.warnings))
        if n:
            out += f" · 아래 확인할 사항 {n}건"
        return out

    def markdown(self) -> str:
        head = self.headline()
        out = [f"### {self.제목}", "", *([f"> 한 줄 결론 — {head}", ""] if head else []), "| 단계 | 금액(원) | 산식 | 근거 |", "|---|---:|---|---|"]
        for s in self.steps:
            amt = "" if s.금액 is None else f"{s.금액:,}"
            out.append(f"| {s.항목} | {amt} | {s.산식} | {s.근거} |")
        if self.warnings:
            out += ["", *[f"> ⚠️ {w}" for w in dict.fromkeys(self.warnings)]]
        if self.notes:
            out += ["", *[f"- {n}" for n in dict.fromkeys(self.notes)]]
        return "\n".join(out)


def m(x: int) -> str:
    """금액을 산식용으로 짧게: 12,345,678"""
    return f"{x:,}"


def pct(r: float) -> str:
    return f"{r * 100:g}%"
