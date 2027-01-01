"""계산 결과의 사유·주의 문장을 뒷받침하는 약관 원문 줄 찾기. 검색·LLM은 쓰지 않습니다.

규칙표에는 숫자와 제외 항목만 있어서, 숫자가 없는 약관 문장(보험기간, 주사료의 약 종류 예외)은 그 판의 약관 조각에서 찾아 인용합니다.
계산 근거(CalcResult.evidence)에는 넣지 않습니다. 검색어와 근거 고르기가 그 근거를 쓰기 때문입니다.
검색 답변(retrieval/pipeline.py)과 계산만 답변(app/demo_answer.py)이 함께 부릅니다.
"""

import re
import sys
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from schemas import REASON_INFO, AnswerLayer, CalcResult, Chunk, Citation, RuleRow, UserInput  # noqa: E402

# 사유·주의 코드 → 그 판 약관에서 찾을 줄. 원문 줄은 고쳐 쓰지 않습니다.
CLAUSES = {
    "NC_BEFORE_CONTRACT": re.compile(r"이 계약의 보험기간 중"),  # 4세대 p.51, 5세대 p.54 제3조
    "POLICY_INJECTION_DRUG": re.compile(r"제1항의 주사료에서 항암제.*보상합니다"),  # 4세대 p.80 ②, 5세대 p.86 ②
}
BEFORE_CONTRACT_PUBLIC = "가입하기 전에 받은 진료라 공개 기준을 찾아보지 않았어요."
BEFORE_CONTRACT_UNKNOWN = "그때 다른 실손보험에 가입해 있었다면 그 보험의 약관과 보험사 안내로 확인해야 해요."


def clause_citation(code: str, doc_id: str | None, chunks: Iterable[Chunk]) -> Citation | None:
    """그 판 약관에서 code의 줄이 처음 나오는 조각의 인용. 없으면 None(새로 들여온 판의 문장이 다를 때)."""
    for c in chunks:
        if c.layer != "policy" or c.doc_id != doc_id:
            continue
        line = next((x.strip() for x in c.text.splitlines() if CLAUSES[code].search(x)), None)
        if line:
            return Citation(doc_id=c.doc_id, page_pdf=c.page_pdf, page_pdf_end=c.page_pdf_end, page_printed=c.page_printed,
                            article=c.article, quote=line if len(line) <= 200 else None, layer="policy", chunk_id=c.chunk_id)
    return None


def injection_citation(calc: CalcResult, doc_id: str | None, chunks: Iterable[Chunk], rules: Iterable[RuleRow]) -> list[Citation]:
    """주의 POLICY_INJECTION_DRUG의 근거. 5세대 비중증은 제외 항목의 근거 문장에 예외가 적혀 있어 더하지 않습니다."""
    if "POLICY_INJECTION_DRUG" not in calc.warnings:
        return []
    if any(r.rule_id in calc.rule_ids and r.param == "excluded" and "injection" in r.treatments for r in rules):
        return []
    found = clause_citation("POLICY_INJECTION_DRUG", doc_id, chunks)
    return [found] if found else []


def before_contract_layers(ui: UserInput, doc_id: str | None, chunks: Iterable[Chunk], review_text: str) -> list[AnswerLayer]:
    """가입하기 전에 받은 진료의 3층 답변. 결론이 정해져 있어 검색·LLM 없이 답합니다."""
    found = clause_citation("NC_BEFORE_CONTRACT", doc_id, chunks)
    lines = [REASON_INFO["NC_BEFORE_CONTRACT"][1] + ".",
             f"진료일: {ui.visit.visit_date} · 가입일(계약일): {ui.certificate.contract_date}",
             "약관은 보험기간 중에 받은 치료를 보상해요. 날짜가 다르면 고쳐서 다시 계산해 주세요."]
    return [AnswerLayer(layer="policy_amount", text="\n".join(lines), citations=[found] if found else []),
            AnswerLayer(layer="public_caution", text=BEFORE_CONTRACT_PUBLIC),
            AnswerLayer(layer="unknown", text="\n".join([BEFORE_CONTRACT_UNKNOWN, review_text]))]
