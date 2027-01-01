"""정답 실행·채점 테스트 (저장소 맨 위에서: python -m unittest eval.test_run_gold).

유료 API는 부르지 않습니다. LLM·의미 검증·임베딩은 retrieval/test_pipeline.py의 가짜를 그대로 씁니다.
결과 폴더는 임시 폴더에 만듭니다(eval/runs/에 쓰지 않음).
"""

import json
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from eval import metrics as M
from eval import run_gold as R
from retrieval import pipeline as P
from retrieval.test_pipeline import FakeLLM, FakeVerifier, gold_items
from retrieval.test_search import FAKE, use_fake_embedding
from data.fixtures import needs_chunks
from schemas import Answer, AnswerLayer, Citation, ItemScore, RunSummary, read_jsonl


class RunGoldTest(unittest.TestCase):

    def setUp(self):
        use_fake_embedding(self)
        self.llm, self.verifier = FakeLLM(), FakeVerifier()
        for p in [patch.object(P, "EMBEDDING_MODEL", FAKE), patch.object(P, "_call_llm", self.llm),
                  patch.object(P, "_call_verifier", self.verifier)]:
            p.start()
            self.addCleanup(p.stop)
        self.gold = gold_items()
        self.root = Path(tempfile.mkdtemp(prefix="silson_runs_"))

    @needs_chunks
    def test_full_run_writes_three_files(self):
        out = R.run(list(self.gold.values()), use_llm=True, root=self.root, log=lambda *_: None)
        self.assertRegex(out.name, r"^\d{8}_final_01$")
        answers = read_jsonl(out / "answers.jsonl", Answer)
        scores = read_jsonl(out / "scores.jsonl", ItemScore)
        summary = RunSummary.model_validate_json((out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual([a.item_id for a in answers], list(self.gold))
        self.assertEqual([s.item_id for s in scores], list(self.gold))
        self.assertTrue(all(a.run_id == out.name and s.run_id == out.name for a, s in zip(answers, scores)))
        # 문항마다 걸린 시간·의미 검증 호출 수가 남고, 검증 호출 수 합계는 가짜 검증기가 받은 문장 수와 같습니다
        self.assertTrue(all(a.usage.latency_ms is not None and a.usage.verify_calls is not None for a in answers))
        self.assertEqual(sum(a.usage.verify_calls for a in answers),
                         sum(len(items) for items, _ in self.verifier.calls))
        self.assertGreater(sum(a.usage.verify_calls for a in answers), 0)
        for a in answers:
            if a.shown_status == "out_of_scope":
                self.assertEqual(a.usage.verify_calls, 0, a.item_id)
        # 금액·상태는 계산 코드가 정하니 가짜 LLM이어도 정답과 같습니다(retrieval.test_pipeline의 match_gold 32)
        self.assertTrue(all(s.status_ok for s in scores), [s.item_id for s in scores if not s.status_ok])
        self.assertEqual(summary.n_items, len(self.gold))
        self.assertEqual(summary.amount_match, 1.0)
        self.assertEqual(summary.refusal_rate, 1.0)
        self.assertEqual(summary.ask_back_rate, 1.0)
        self.assertEqual(summary.prompt_tokens, 100 * len(self.llm.calls))
        self.assertIn("상태 일치 100%", summary.note)
        self.assertIn("의미 검증 호출", summary.note)
        n_llm = sum(R.needs_llm(g) for g in self.gold.values())
        self.assertEqual(len(self.llm.calls), n_llm)
        self.assertIn(f"검색·LLM을 거친 {n_llm}문항 기준 걸린 시간", summary.note)  # 범위 밖 0초대 답은 빼고 셉니다

    @needs_chunks
    def test_rescore_rewrites_scores_without_calling(self):
        items = [self.gold[i] for i in ("Q07", "Q28")]
        out = R.run(items, use_llm=True, root=self.root, log=lambda *_: None)
        before = RunSummary.model_validate_json((out / "summary.json").read_text(encoding="utf-8"))
        calls = (len(self.llm.calls), len(self.verifier.calls))
        (out / "scores.jsonl").write_text("", encoding="utf-8")
        R.rescore(out, list(self.gold.values()))
        after = RunSummary.model_validate_json((out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual([s.item_id for s in read_jsonl(out / "scores.jsonl", ItemScore)], ["Q07", "Q28"])
        self.assertEqual((after.run_id, after.created_at, after.n_items), (before.run_id, before.created_at, 2))
        self.assertIn("다시 채점", after.note)
        self.assertEqual((len(self.llm.calls), len(self.verifier.calls)), calls)

    @needs_chunks
    def test_no_llm_run_costs_nothing(self):
        items = [self.gold[i] for i in ("Q07", "Q28")]
        out = R.run(items, use_llm=False, root=self.root, log=lambda *_: None)
        self.assertRegex(out.name, r"_app_demo_01$")
        answers = read_jsonl(out / "answers.jsonl", Answer)
        self.assertEqual([a.usage.verify_calls for a in answers], [0, 0])
        summary = RunSummary.model_validate_json((out / "summary.json").read_text(encoding="utf-8"))
        self.assertIn("검색·LLM을 거친 문항 없음", summary.note)
        self.assertEqual((self.llm.calls, self.verifier.calls), ([], []))

    @needs_chunks
    def test_failed_item_is_skipped_and_noted(self):
        items = [self.gold[i] for i in ("Q07", "Q19")]
        from app import core
        orig = core.get_answer

        def flaky(ui, use_real=True):
            if ui.question == self.gold["Q07"].input.question:
                raise RuntimeError("API 오류")
            return orig(ui, use_real)

        with patch.object(core, "get_answer", flaky):
            out = R.run(items, use_llm=True, root=self.root, log=lambda *_: None)
        summary = RunSummary.model_validate_json((out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary.n_items, 1)
        self.assertIn("답을 못 낸 문항(채점 안 함): Q07", summary.note)

    def test_run_id_counts_up(self):
        today = date(2026, 12, 11)
        self.assertEqual(R.new_run_id("final", self.root, today), "20261211_final_01")
        (self.root / "20261211_final_01").mkdir()
        self.assertEqual(R.new_run_id("final", self.root, today), "20261211_final_02")

    def test_plan_counts_llm_items_without_calling(self):
        text = R.plan(list(self.gold.values()), use_llm=True)
        n = sum(R.needs_llm(g) for g in self.gold.values())
        self.assertIn(f"LLM을 부르는 문항 {n}개", text)
        self.assertIn(f"답변 초안: {n}회", text)
        self.assertEqual((self.llm.calls, self.verifier.calls), ([], []))

    def test_main_without_yes_only_prints_plan(self):
        with patch.object(R, "run") as run, patch("builtins.print"):
            self.assertEqual(R.main(["--items", "Q07"]), 0)
        run.assert_not_called()


@needs_chunks
class ScoreItemTest(unittest.TestCase):
    """7장 채점 규칙 중 답 모양으로 갈리는 것: 층 혼동·인용 실재율·버전 정확도."""

    def setUp(self):
        self.gold = gold_items()
        self.docs = P.load_documents()
        from retrieval.search import load_chunks
        self.chunks = load_chunks()

    def answer(self, g, cites, status=None, amount=None, doc_id="same"):
        e = g.expected
        status = status or e.amount_status
        return Answer(question=g.input.question, config_id="final", doc_id=e.doc_id if doc_id == "same" else doc_id,
                      layers=[AnswerLayer(layer="policy_amount", text="금액", citations=cites)],
                      shown_status=status, shown_amount_krw=amount if status == "computed" else None,
                      created_at=datetime.now(timezone.utc))

    def cite(self, ev, layer=None, page=None):
        return Citation(doc_id=ev.doc_id, page_pdf=page or ev.page_pdf, layer=layer or "policy")

    def test_rules(self):
        g = next(g for g in self.gold.values()
                 if g.question_type == "amount" and g.expected.amount_status == "computed" and g.expected.doc_id)
        ev = next(e for e in g.gold_evidence if e.required)
        good = M.score_item(self.answer(g, [self.cite(ev)], amount=g.expected.amount_krw), g, "r", self.docs, self.chunks)
        self.assertEqual((good.amount_ok, good.citation_valid, good.citation_match, good.version_ok, good.layer_confusion),
                         (True, 1.0, 1.0, True, False))
        self.assertEqual((good.hit_at_k, good.recall_at_k), (False, 0.0))  # search_scope가 없으면 검색 지표는 0

        fss = Citation(doc_id="FSS_ESWT_2607", page_pdf=1, layer="fss_standard")
        mixed = M.score_item(self.answer(g, [fss], amount=g.expected.amount_krw), g, "r", self.docs, self.chunks)
        self.assertTrue(mixed.layer_confusion)  # ①에 금감원 기준만
        none = M.score_item(self.answer(g, [], amount=g.expected.amount_krw), g, "r", self.docs, self.chunks)
        self.assertEqual((none.layer_confusion, none.citation_valid), (False, None))

        fake_page = M.score_item(self.answer(g, [self.cite(ev, page=9999)], amount=g.expected.amount_krw),
                                 g, "r", self.docs, self.chunks)
        self.assertEqual(fake_page.citation_valid, 0.0)
        other = next(d for d in ("KB_5G_2607", "KB_4G_2401") if d != g.expected.doc_id)
        wrong_doc = M.score_item(self.answer(g, [self.cite(ev)], amount=g.expected.amount_krw, doc_id=other),
                                 g, "r", self.docs, self.chunks)
        self.assertFalse(wrong_doc.version_ok)
        same_page = [self.cite(ev), self.cite(ev).model_copy(update={"chunk_id": "다른 조각"}), fss, fss]
        dup = M.score_item(self.answer(g, same_page, amount=g.expected.amount_krw), g, "r", self.docs, self.chunks)
        self.assertEqual(dup.citation_match, 0.5)  # 같은 문서·쪽은 한 번씩: 정답 쪽 1개 + 금감원 기준 1개
        wrong_amount = M.score_item(self.answer(g, [self.cite(ev)], amount=g.expected.amount_krw + 1),
                                    g, "r", self.docs, self.chunks)
        self.assertFalse(wrong_amount.amount_ok)


if __name__ == "__main__":
    unittest.main()
