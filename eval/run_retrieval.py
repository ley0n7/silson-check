"""검색 방식 네 가지를 같은 정답 문항·같은 검색어로 비교해 eval/runs/에 남깁니다(CONTRACT.md 7장의 Hit@5·Recall@5·MRR).

    python eval/run_retrieval.py         # 계획(문항 수·예상 호출 수)만 보여 주고 끝납니다. 비용 없음
    python eval/run_retrieval.py --yes   # 실제로 잽니다. 질문 임베딩에 OpenAI를 부릅니다. 답변 LLM은 부르지 않습니다

- 방식: BM25만 / Dense(벡터)만 / Hybrid(둘을 RRF로 합침) / Hybrid + Evidence Selection(답변에 실제로 넘기는 근거 5개)
- 검색어는 네 방식 모두 서비스가 쓰는 것(질문 + 치료 용어 + 계산 근거 조항 이름)입니다. 판·시행일 필터와 별칭도 서비스와 같습니다.
- Evidence Selection은 검색 결과에 계산이 쓴 근거 조각을 더한 뒤 고릅니다. 그래서 검색만의 성능이 아닙니다.
- 결과: 방식마다 <run_id>/scores.jsonl(ItemScore, note에 상위 5개 조각 id)·summary.json(RunSummary), 비교표 <날짜>_retrieval_compare_<순번>.md
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.metrics import K, summarize  # noqa: E402
from eval.run_gold import GOLD, RUNS, new_run_id  # noqa: E402
from schemas import GoldItem, ItemScore, RunSummary, pages_overlap, read_jsonl, write_jsonl  # noqa: E402

METHODS = [  # (config_id, 표에 쓸 이름, ExperimentConfig.retrieval, 근거 고르기까지 하는지)
    ("retrieval_bm25", "BM25 Only", "bm25", False),
    ("retrieval_vector", "Dense Only", "vector", False),
    ("retrieval_hybrid", "Hybrid", "hybrid", False),
    ("retrieval_hybrid_select", "Hybrid + Evidence Selection", "hybrid", True),
]


class _Selected(Exception):
    """근거를 고른 뒤 답변 LLM을 부르기 직전에 멈추려고 씁니다."""


def required(g: GoldItem) -> list:
    return [e for e in g.gold_evidence if e.required]


def service_query(g: GoldItem) -> tuple[str, str | None]:
    """서비스(answer())가 검색에 쓰는 검색어와 판. 계산까지만 돌리고 LLM은 부르지 않습니다."""
    from retrieval import pipeline as P
    versions = P.load_versions()
    ci = P.build_calc_input(g.input, P.select_version(g.input.certificate, versions), versions)
    extra, _ = P.search_terms(g.input, P.calculate(ci, P.load_rules()), ci.generation, ci.doc_id)
    return P.build_search_query(g.input.question, extra), ci.doc_id


def retrieve(g: GoldItem, method: str, select: bool) -> list:
    from app.core import FINAL_CONFIG
    from retrieval import pipeline as P
    if not select:
        query, doc_id = service_query(g)
        config = FINAL_CONFIG.model_copy(update={"retrieval": method, "top_k": K})
        return P.search(query, doc_id, g.input.visit.visit_date, config, embedding_model=P.EMBEDDING_MODEL)
    picked = []
    real = P.select_evidence

    def capture(*args, **kwargs):
        picked[:] = real(*args, **kwargs)
        return list(picked)

    with patch.object(P, "select_evidence", capture), patch.object(P, "_call_llm", side_effect=_Selected):
        try:
            P.answer(g.input, FINAL_CONFIG)
        except _Selected:
            return picked[:K]
    raise RuntimeError(f"{g.item_id}: 근거를 고르기 전에 답이 끝났어요")


def score(g: GoldItem, found: list, run_id: str, config_id: str) -> ItemScore:
    need, top = required(g), found[:K]
    rank = next((i for i, r in enumerate(top, 1) if any(pages_overlap(r, e) for e in need)), None)
    recall = sum(any(pages_overlap(r, e) for r in top) for e in need) / len(need)
    return ItemScore(run_id=run_id, config_id=config_id, item_id=g.item_id, hit_at_k=rank is not None,
                     first_hit_rank=rank, recall_at_k=recall, note="상위 5개: " + ", ".join(r.chunk_id for r in top))


def plan(items: list[GoldItem]) -> str:
    from retrieval import embeddings, pipeline as P
    from retrieval.search import load_chunks
    todo = len(embeddings.uncached_chunks(load_chunks(), P.EMBEDDING_MODEL))
    return (f"필수 근거가 있는 {len(items)}문항, 필수 근거 {sum(len(required(g)) for g in items)}건 × 방식 {len(METHODS)}가지\n"
            f"- 질문 임베딩: {len({service_query(g)[0] for g in items})}회 안팎(같은 검색어는 한 번만)\n"
            f"- 새로 임베딩할 조각: {todo}개\n- 답변 LLM·의미 검증: 0회")


def compare_table(rows: list[tuple[str, RunSummary]], items: list[GoldItem], when: datetime) -> str:
    n = len(items)
    lines = ["# 검색 방식 비교", "",
             f"`python eval/run_retrieval.py --yes`로 {when:%Y-%m-%d}(UTC)에 쟀습니다. "
             f"필수 근거가 정해진 정답 {n}문항, 필수 근거 {sum(len(required(g)) for g in items)}건 기준입니다.", "",
             "| 단계 | 방식 | Hit@5 | Recall@5 | MRR@5 | 실행 기록 |", "|---|---|---|---|---|---|"]
    for (_, name, _, select), (run_id, s) in zip(METHODS, rows):
        lines.append(f"| {'Evidence Selection' if select else 'Retrieval'} | {name} | {s.hit_at_k:.3f} ({round(s.hit_at_k * n)}/{n}) "
                     f"| {s.recall_at_k:.3f} | {s.mrr:.3f} | `{run_id}` |")
    lines += ["", "- 네 방식 모두 서비스가 쓰는 검색어(질문 + 치료 용어 + 계산 근거 조항 이름)와 판·시행일 필터, 별칭을 썼습니다.",
              "- Evidence Selection은 검색 결과에 계산이 쓴 근거 조각을 더한 뒤 5개를 고릅니다. 검색만의 성능이 아닙니다.",
              "- 근거는 문서와 PDF 쪽이 겹치면 맞은 것으로 셉니다. 쪽이 없는 문서(txt)는 문서 단위로 비교합니다.",
              "- 검색을 개선할 때 본 문항과 같은 문항이라, 새 질문에서는 값이 다를 수 있습니다.", ""]
    return "\n".join(lines)


def run(items: list[GoldItem], root: Path = RUNS, log=print) -> Path:
    # 모두 잰 뒤에 한꺼번에 씁니다. 도중에 실패하면 반쪽짜리 비교를 남기지 않습니다
    found = {cid: [retrieve(g, method, select) for g in items] for cid, _, method, select in METHODS}
    rows = []
    for cid, name, _, _ in METHODS:
        run_id = new_run_id(cid, root)
        scores = [score(g, f, run_id, cid) for g, f in zip(items, found[cid])]
        s = summarize(scores, [], run_id, cid)
        s = s.model_copy(update={"note": f"{name} · 검색만 채점(답변 LLM 없음) · {len(items)}문항"})
        out = root / run_id
        out.mkdir(parents=True)
        write_jsonl(out / "scores.jsonl", scores)
        (out / "summary.json").write_text(s.model_dump_json(indent=2) + "\n", encoding="utf-8")
        rows.append((run_id, s))
        miss = [x.item_id for x in scores if not x.hit_at_k]
        log(f"{name}: Hit@5 {s.hit_at_k:.3f} · Recall@5 {s.recall_at_k:.3f} · MRR@5 {s.mrr:.3f} · 못 찾은 문항 {miss or '없음'}")
    n = 1
    while (table := root / f"{date.today():%Y%m%d}_retrieval_compare_{n:02d}.md").exists():
        n += 1
    table.write_text(compare_table(rows, items, datetime.now(timezone.utc)), encoding="utf-8", newline="\n")
    return table


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="검색 방식 네 가지 비교")
    ap.add_argument("--yes", action="store_true", help="계획을 확인했으니 실제로 잰다")
    args = ap.parse_args(argv)
    items = [g for g in read_jsonl(GOLD, GoldItem) if required(g)]
    print(plan(items))
    if not args.yes:
        print("\n실제로 재려면 --yes를 붙여요.")
        return 0
    table = run(items)
    print(f"\n저장: {table.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
