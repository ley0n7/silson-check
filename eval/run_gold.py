"""정답 32문항을 화면과 같은 흐름으로 돌려 eval/runs/<run_id>/에 세 파일을 씁니다(CONTRACT.md 2장 파일 표, 7장).

    python eval/run_gold.py                  # 계획(문항 수·예상 호출 수)만 보여 주고 끝납니다. 비용 없음
    python eval/run_gold.py --yes            # 실제로 돌립니다. .env의 OPENAI_API_KEY로 실제 OpenAI를 부릅니다
    python eval/run_gold.py --yes --items Q07,Q19
    python eval/run_gold.py --yes --no-llm   # 검색·LLM 없이 계산만 흐름(app/demo_answer.py). 비용 없음
    python eval/run_gold.py --rescore 20261211_final_01  # 저장된 답을 지금 정답·채점 기준으로 다시 채점. 비용 없음

- answers.jsonl: 문항마다 Answer (item_id·run_id 채움, usage에 걸린 시간·의미 검증 호출 수)
- scores.jsonl: 문항마다 ItemScore (eval/metrics.py)
- summary.json: RunSummary
답은 한 문항씩 끝날 때마다 answers.jsonl에 바로 씁니다. 도중에 멈춰도 그때까지의 답은 남습니다.
약관과 기관 자료의 원문 인용이 들어 있어 answers.jsonl은 저장소에 올리지 않습니다(.gitignore).
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from schemas import Answer, GoldItem, RunSummary, Usage, read_jsonl, write_jsonl  # noqa: E402

RUNS = ROOT / "eval" / "runs"
GOLD = ROOT / "eval" / "gold" / "golden_set.jsonl"
PAST_VERIFY = (1, 6, 3.4)  # 12/11 실제 호출(정답 32문항 중 LLM을 부른 28문항)의 의미 검증 호출 수: 최소·최대·평균


def new_run_id(config_id: str, root: Path = RUNS, today: date | None = None) -> str:
    """날짜_config_id_순번 (CONTRACT.md 2장). 예: 20261211_final_01"""
    stem = f"{(today or date.today()):%Y%m%d}_{config_id}_"
    n = 1
    while (root / f"{stem}{n:02d}").exists():
        n += 1
    return f"{stem}{n:02d}"


def needs_llm(g: GoldItem) -> bool:
    """답변 초안 LLM을 부르는 문항인지. 주제 밖·지원하지 않는 판·판을 못 찾음은 LLM 없이 범위 밖으로 답합니다."""
    from retrieval import pipeline as P
    if P.out_of_topic(g.input.question):
        return False
    return P.select_version(g.input.certificate, P.load_versions()).status not in ("unsupported", "not_found")


def plan(items: list[GoldItem], use_llm: bool) -> str:
    if not use_llm:
        return f"{len(items)}문항, 계산만 흐름(검색·LLM 없음). OpenAI 호출 0회"
    n = sum(needs_llm(g) for g in items)
    lo, hi, avg = PAST_VERIFY
    index = ROOT / "chroma_db"
    lines = [
        f"{len(items)}문항 중 LLM을 부르는 문항 {n}개 (나머지 {len(items) - n}개는 범위 밖이라 0회)",
        f"- 답변 초안: {n}회",
        f"- 의미 검증: 문항마다 {lo}~{hi}회, 지난 기록 평균 {avg}회로 치면 약 {round(n * avg)}회 (최대 {n * hi}회)",
        "- 질문 임베딩: 문항마다 1~2회",
    ]
    if not index.exists():
        lines.append("- 색인 chroma_db/가 없어서 첫 문항 전에 조각 전체를 한 번 임베딩해요")
    return "\n".join(lines)


def run(items: list[GoldItem], use_llm: bool = True, root: Path = RUNS, run_id: str | None = None,
        log=print) -> Path:
    from api.service import masked_input
    from app import core
    from eval.metrics import score_item, summarize
    from retrieval.pipeline import load_documents
    from retrieval.search import load_chunks

    config_id = core.FINAL_CONFIG.config_id if use_llm else "app_demo"
    run_id = run_id or new_run_id(config_id, root)
    out = root / run_id
    out.mkdir(parents=True, exist_ok=False)
    answers, scores, failed = [], [], []
    documents, chunks = load_documents(), load_chunks()

    with open(out / "answers.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for g in items:
            started = time.perf_counter()
            try:
                a = core.get_answer(masked_input(g.input), use_llm)
            except Exception as e:  # noqa: BLE001  한 문항이 실패해도 다음 문항을 계속 돌립니다
                failed.append(g.item_id)
                log(f"{g.item_id} 실패: {type(e).__name__}: {e}"[:300])
                continue
            usage = a.usage or Usage(verify_calls=0)  # 계산만 흐름은 LLM을 부르지 않습니다
            if usage.latency_ms is None:
                usage = usage.model_copy(update={"latency_ms": int((time.perf_counter() - started) * 1000)})
            a = a.model_copy(update={"item_id": g.item_id, "run_id": run_id, "usage": usage})
            f.write(a.model_dump_json() + "\n")
            f.flush()
            s = score_item(a, g, run_id, documents, chunks)
            answers.append(a)
            scores.append(s)
            log(f"{g.item_id} {a.shown_status} {a.shown_amount_krw} · 상태 {'맞음' if s.status_ok else '틀림'}"
                f" · {usage.latency_ms / 1000:.1f}초 · 검증 {usage.verify_calls}회")

    write_jsonl(out / "scores.jsonl", scores)
    summary = summarize(scores, answers, run_id, config_id, failed)
    (out / "summary.json").write_text(summary.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return out


def rescore(out: Path, gold: list[GoldItem] | None = None) -> Path:
    """저장된 answers.jsonl을 지금 정답·채점 기준으로 다시 채점해 scores.jsonl·summary.json을 다시 씁니다. LLM을 부르지 않습니다.
    summary.json의 created_at(실행한 때)과 답을 못 낸 문항 목록은 그대로 둡니다."""
    from eval.metrics import score_item, summarize
    from retrieval.pipeline import load_documents
    from retrieval.search import load_chunks

    gold_by_id = {g.item_id: g for g in (gold if gold is not None else read_jsonl(GOLD, GoldItem))}
    answers = read_jsonl(out / "answers.jsonl", Answer)
    old = RunSummary.model_validate_json((out / "summary.json").read_text(encoding="utf-8"))
    documents, chunks = load_documents(), load_chunks()
    scores = [score_item(a, gold_by_id[a.item_id], old.run_id, documents, chunks) for a in answers]
    m = re.search(r"답을 못 낸 문항\(채점 안 함\): ([^·]+)", old.note or "")
    failed = [i.strip() for i in m.group(1).split(",")] if m else []
    write_jsonl(out / "scores.jsonl", scores)
    summary = summarize(scores, answers, old.run_id, old.config_id, failed)
    summary = summary.model_copy(update={"created_at": old.created_at,
                                         "note": f"{summary.note} · 다시 채점 {datetime.now():%Y-%m-%d}"})
    (out / "summary.json").write_text(summary.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="정답 32문항 실행·채점")
    ap.add_argument("--yes", action="store_true", help="계획을 확인했으니 실제로 돌린다")
    ap.add_argument("--no-llm", action="store_true", help="검색·LLM 없이 계산만 흐름으로(비용 없음)")
    ap.add_argument("--items", help="일부 문항만. 예: Q07,Q19")
    ap.add_argument("--rescore", metavar="RUN_ID", help="eval/runs/<RUN_ID>/의 저장된 답을 다시 채점(비용 없음)")
    args = ap.parse_args(argv)

    if args.rescore:
        out = RUNS / args.rescore
        if not (out / "answers.jsonl").exists():
            ap.error(f"저장된 답이 없어요: {out.relative_to(ROOT)}/answers.jsonl (원문 인용이 있어 저장소에는 올리지 않아요)")
        rescore(out)
        print((out / "summary.json").read_text(encoding="utf-8"))
        return 0

    items = read_jsonl(GOLD, GoldItem)
    if args.items:
        want = [i.strip() for i in args.items.split(",") if i.strip()]
        unknown = set(want) - {g.item_id for g in items}
        if unknown:
            ap.error(f"없는 문항: {', '.join(sorted(unknown))}")
        items = [g for g in items if g.item_id in want]

    use_llm = not args.no_llm
    print(plan(items, use_llm))
    if not args.yes:
        print("\n실제로 돌리려면 --yes를 붙여요.")
        return 0
    if use_llm:
        from app import core
        if core.real_answer is None:
            print("검색·LLM 흐름을 불러오지 못했어요(retrieval/pipeline.py). 패키지 설치를 확인해 주세요.")
            return 1
    out = run(items, use_llm)
    print(f"\n저장: {out.relative_to(ROOT)}")
    print((out / "summary.json").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
