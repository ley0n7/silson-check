"""검색 방식 비교 테스트 (저장소 맨 위에서: python -m unittest eval.test_run_retrieval).

유료 API는 부르지 않습니다. 임베딩은 retrieval/test_search.py의 가짜를 쓰고, 결과는 임시 폴더에 만듭니다.
"""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from eval import run_retrieval as R
from retrieval import pipeline as P
from retrieval.test_pipeline import FakeLLM, gold_items
from retrieval.test_search import FAKE, use_fake_embedding
from data.fixtures import needs_chunks
from schemas import ItemScore, RunSummary, read_jsonl


def _hit(e, chunk_id="정답"):
    return SimpleNamespace(doc_id=e.doc_id, page_pdf=e.page_pdf, page_pdf_end=e.page_pdf_end, chunk_id=chunk_id)


class RunRetrievalTest(unittest.TestCase):

    def setUp(self):
        use_fake_embedding(self)
        self.llm = FakeLLM()
        for p in [patch.object(P, "EMBEDDING_MODEL", FAKE), patch.object(P, "_call_llm", self.llm)]:
            p.start()
            self.addCleanup(p.stop)
        self.items = [g for g in gold_items().values() if R.required(g)]
        self.root = Path(tempfile.mkdtemp(prefix="silson_retrieval_"))

    @needs_chunks
    def test_writes_four_runs_and_table_without_llm(self):
        items = self.items[:3]
        table = R.run(items, self.root, log=lambda *_: None)
        text = table.read_text(encoding="utf-8")
        self.assertEqual(self.llm.calls, [])
        for cid, name, _, _ in R.METHODS:
            out = next(self.root.glob(f"*_{cid}_01"))
            scores = read_jsonl(out / "scores.jsonl", ItemScore)
            s = RunSummary.model_validate_json((out / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual([x.item_id for x in scores], [g.item_id for g in items])
            self.assertEqual((s.run_id, s.config_id, s.n_items), (out.name, cid, len(items)))
            self.assertAlmostEqual(s.hit_at_k, sum(x.hit_at_k for x in scores) / len(items))
            self.assertIn(f"| {name} |", text)
            self.assertIn(out.name, text)

    @needs_chunks
    def test_selected_evidence_is_what_answer_uses(self):
        g = self.items[0]
        from app.core import FINAL_CONFIG
        with patch.object(P, "_call_verifier", lambda items, context: (_ for _ in ()).throw(TimeoutError())):
            used = P.answer(g.input, FINAL_CONFIG).search_scope.retrieved
        self.assertEqual([r.chunk_id for r in R.retrieve(g, "hybrid", True)], [r.chunk_id for r in used][:R.K])

    def test_score_counts_rank_recall_and_top5_only(self):
        g = next(g for g in self.items if len(R.required(g)) >= 2)
        need, other = R.required(g), SimpleNamespace(doc_id="없는문서", page_pdf=1, page_pdf_end=None, chunk_id="다름")
        s = R.score(g, [other, _hit(need[0])], "r", "c")
        self.assertEqual((s.hit_at_k, s.first_hit_rank), (True, 2))
        self.assertLessEqual(s.recall_at_k, 1)
        late = R.score(g, [other] * 5 + [_hit(need[0])], "r", "c")
        self.assertEqual((late.hit_at_k, late.first_hit_rank, late.recall_at_k), (False, None, 0))
        self.assertEqual(R.score(g, [_hit(e) for e in need], "r", "c").recall_at_k, 1)

    @needs_chunks
    def test_plan_only_without_yes(self):
        with patch.object(R, "run") as run, patch("builtins.print"):
            self.assertEqual(R.main([]), 0)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
