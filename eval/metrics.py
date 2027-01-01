"""정답 문항 채점 (CONTRACT.md 7장 채점 규칙).

답변 한 개(Answer)와 정답 문항(GoldItem)으로 ItemScore를 만들고, 여러 ItemScore를 RunSummary로 합칩니다.
LLM을 부르지 않습니다. 해당 없는 칸은 None입니다.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from schemas import Answer, Chunk, GoldItem, ItemScore, RunSummary, SourceDoc, pages_overlap  # noqa: E402

K = 5  # Hit@5·Recall@5
AMOUNT_TYPES = ("amount", "coverage")  # 층 혼동을 재는 '금액·보장 문항'
PUBLIC_ONLY = ("fss_standard", "fss_case", "guideline")


def _citations(a: Answer, layer: str | None = None):
    return [c for lay in a.layers if layer is None or lay.layer == layer for c in lay.citations]


def _unique_pages(cites) -> list:
    """같은 문서·같은 쪽 인용은 한 번만 셉니다. 조각이 달라 같은 쪽이 여러 번 붙어도 인용 비율이 한쪽으로 쏠리지 않게."""
    seen, out = set(), []
    for c in cites:
        key = (c.doc_id, c.page_pdf, c.page_pdf_end)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def _mean(values) -> float | None:
    vals = [float(v) for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


def score_item(a: Answer, g: GoldItem, run_id: str, documents: dict[str, SourceDoc],
               chunks: list[Chunk]) -> ItemScore:
    e = g.expected
    required = [ev for ev in g.gold_evidence if ev.required]

    # 검색: 답이 실제로 근거로 고른 상위 K개 조각(search_scope.retrieved)으로 잽니다
    hit = rank = recall = None
    if required:
        top = (a.search_scope.retrieved if a.search_scope else [])[:K]
        rank = next((r.rank for r in top if any(pages_overlap(r, ev) for ev in required)), None)
        hit = rank is not None
        recall = sum(any(pages_overlap(r, ev) for r in top) for ev in required) / len(required)

    cites = _unique_pages(_citations(a))

    def real(c) -> bool:  # 문서 목록에 있고, 그 쪽에 조각이 있습니다
        return c.doc_id in documents and any(pages_overlap(c, ch) for ch in chunks if ch.doc_id == c.doc_id)

    citation_valid = sum(map(real, cites)) / len(cites) if cites else None
    citation_match = (sum(any(pages_overlap(c, ev) for ev in g.gold_evidence) for c in cites) / len(cites)
                      if cites and g.gold_evidence else None)

    version_ok = None
    if e.doc_id is not None:
        policy_cites = [c for c in cites if c.layer == "policy"]
        version_ok = a.doc_id == e.doc_id and all(c.doc_id == e.doc_id for c in policy_cites)

    layer_confusion = None
    if g.question_type in AMOUNT_TYPES:
        layers = {c.layer for c in _citations(a, "policy_amount")}
        if not layers:
            layer_confusion = False  # 인용이 없으면 0(인용 실재율이 잡습니다)
        else:
            public_only = not ({"policy", "notice"} & layers) and bool(set(PUBLIC_ONLY) & layers)
            layer_confusion = public_only or (a.shown_status == "computed" and "policy" not in layers)

    return ItemScore(
        run_id=run_id, config_id=a.config_id, item_id=g.item_id,
        hit_at_k=hit, first_hit_rank=rank, recall_at_k=recall,
        status_ok=a.shown_status == e.amount_status,
        amount_ok=(a.shown_status == "computed" and a.shown_amount_krw == e.amount_krw)
        if e.amount_status == "computed" else None,
        citation_valid=citation_valid, citation_match=citation_match, version_ok=version_ok,
        layer_confusion=layer_confusion,
        ask_ok=set(e.must_ask) <= set(a.ask_back) if e.must_ask else None,
        refusal_ok=a.shown_status == "out_of_scope" if g.question_type == "refusal" else None,
    )


def summarize(scores: list[ItemScore], answers: list[Answer], run_id: str, config_id: str,
              failed: list[str] = ()) -> RunSummary:
    def avg(field: str):
        vals = [getattr(s, field) for s in scores]
        return _mean(vals), sum(v is not None for v in vals)

    def mrr():
        vals = [(1 / s.first_hit_rank if s.first_hit_rank else 0.0) for s in scores if s.hit_at_k is not None]
        return (sum(vals) / len(vals) if vals else None), len(vals)

    parts, out = [], {}
    for name, field in [("hit_at_k", "hit_at_k"), ("recall_at_k", "recall_at_k"), ("amount_match", "amount_ok"),
                        ("citation_accuracy", "citation_valid"), ("version_accuracy", "version_ok"),
                        ("layer_confusion_rate", "layer_confusion"), ("ask_back_rate", "ask_ok"),
                        ("refusal_rate", "refusal_ok")]:
        out[name], n = avg(field)
        parts.append(f"{name} {n}문항")
    out["mrr"], n = mrr()
    parts.append(f"mrr {n}문항")
    status, n_status = avg("status_ok")
    match, n_match = avg("citation_match")
    parts.append(f"상태 일치 {status:.0%} ({n_status}문항)" if status is not None else "상태 일치 없음")
    parts.append(f"인용 일치율 {match:.0%} ({n_match}문항)" if match is not None else "인용 일치율 없음")

    usages = [a.usage for a in answers if a.usage]
    # 시간·검증 호출은 검색·LLM을 거친 답만으로 셉니다. 범위 밖(판·보험사·주제)과 계산만 흐름은 0초대·0회라 평균을 낮춥니다
    llm = [a.usage for a in answers if a.usage and a.search_scope is not None]
    ms = sorted(u.latency_ms for u in llm if u.latency_ms is not None)
    vc = [u.verify_calls for u in llm if u.verify_calls is not None]
    if ms:
        mid = (ms[(len(ms) - 1) // 2] + ms[len(ms) // 2]) / 2
        parts.append(f"검색·LLM을 거친 {len(llm)}문항 기준 걸린 시간 {ms[0] / 1000:.1f}~{ms[-1] / 1000:.1f}초, "
                     f"평균 {sum(ms) / len(ms) / 1000:.1f}초, 중간값 {mid / 1000:.1f}초")
    else:
        parts.append("검색·LLM을 거친 문항 없음")
    if vc:
        parts.append(f"의미 검증 호출 {min(vc)}~{max(vc)}회, 평균 {sum(vc) / len(vc):.1f}회, 합계 {sum(vc)}회")
    if failed:
        parts.append(f"답을 못 낸 문항(채점 안 함): {', '.join(failed)}")

    def total(field: str):
        vals = [getattr(u, field) for u in usages if getattr(u, field) is not None]
        return sum(vals) if vals else None

    return RunSummary(
        run_id=run_id, config_id=config_id, created_at=datetime.now(timezone.utc), n_items=len(scores),
        prompt_tokens=total("prompt_tokens"), completion_tokens=total("completion_tokens"),
        note=" · ".join(parts), **out,
    )
