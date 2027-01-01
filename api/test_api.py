"""API 시험. 실제 OpenAI·KB 공시실은 부르지 않습니다(계산만 흐름, 가짜 에이전트).

    python -m unittest api.test_api

FastAPI가 설치돼 있으면 주소까지(TestClient), 없으면 api/service.py만 시험합니다.
"""

from __future__ import annotations

import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.certificate import CertificateRead  # noqa: E402
from data.fixtures import fake_certificate, needs_chunks  # noqa: E402
from schemas import AgentRun, Certificate, Citation, GoldItem, read_jsonl  # noqa: E402
from api import service  # noqa: E402
from app import core  # noqa: E402

GOLD = {g.item_id: g for g in read_jsonl(core.GOLD, GoldItem)}
NEW = "KB손보 실손의료비보장보험(무배당)(29.01)"  # 어느 PC의 판 목록에도 없을 판(시연 PC는 26.05판을 등록해 둠)
NEW_LABEL = "29.01"


def cert(name: str) -> Certificate:
    return Certificate(insurer="KB손해보험", product_name=name, source="form", masked=True)


def fake_agent(final: str, **fields):
    def run(c, pdf=None, on_update=None):
        for s in ("fetching", "registering", "checking_rules"):
            on_update(AgentRun(version_label="26.05", stage=s, updated_at=datetime.now()))
        r = AgentRun(version_label="26.05", stage=final, updated_at=datetime.now(), **fields)
        on_update(r)
        return r
    return run


class ServiceTest(unittest.TestCase):
    def test_versions_and_meta(self):
        vs = service.versions()
        self.assertEqual({v["doc_id"] for v in vs} >= {"KB_4G_2401", "KB_4G_2602", "KB_5G_2607"}, True)
        self.assertIn("manual_therapy", service.meta()["treatment"])
        self.assertEqual(len(service.examples()), len(GOLD))  # 정답 문항 수(10/28 MRI 2문항 추가로 32)

    def test_version_for(self):
        ok = service.version_for(cert("KB손보 실손의료비보장보험(무배당)(26.02)"))
        self.assertEqual((ok["pick"]["status"], ok["pick"]["doc_id"], ok["generation"], ok["fetch_label"]), ("ok", "KB_4G_2602", 4, None))
        new = service.version_for(cert(NEW))
        self.assertEqual((new["pick"]["status"], new["fetch_label"]), ("unsupported", NEW_LABEL))
        self.assertIsNone(service.version_for(cert("KB손보 실손의료비보장보험(무배당)(20.01)"))["fetch_label"])  # 3세대 이전

    def test_version_without_rules_can_be_fetched_again(self):
        """등록만 되고 규칙 확인 전에 끊긴 판은 목록에 있어도 다시 가져올 수 있습니다. 상태를 못 읽으면 화면을 바꾸지 않습니다."""
        c = cert("KB손보 실손의료비보장보험(무배당)(26.02)")
        with mock.patch.object(service.core, "version_state", return_value=None):
            self.assertEqual(service.version_for(c)["fetch_label"], "26.02")
        for state in ("checked", "auto_checked", "held"):
            with mock.patch.object(service.core, "version_state", return_value=state):
                self.assertIsNone(service.version_for(c)["fetch_label"], state)
        with mock.patch.object(service.core, "version_state", side_effect=ValueError("규칙표 오류")):
            self.assertIsNone(service.version_for(c)["fetch_label"])

    @needs_chunks
    def test_answer_matches_gold_calc_only(self):
        """계산만 흐름으로 정답 금액 문항이 정답 금액과 같습니다(화면과 같은 app/core.py)."""
        for gid in ("Q01", "Q02", "Q06", "Q07", "Q10"):
            out = service.answer(GOLD[gid].input, use_llm=False)
            self.assertEqual(out["amount_krw"], GOLD[gid].expected.amount_krw, gid)
            self.assertFalse(out["used_llm"])
            self.assertEqual(out["layers"][0]["layer"], "policy_amount")
        b = service.answer(GOLD["Q03"].input, use_llm=False)["breakdown"]  # 60만 - 공제 30만 → 한도 20만
        self.assertEqual((b["cost_krw"], b["deductible_krw"], b["cap_cut_krw"], b["amount_krw"]), (600000, 300000, 100000, 200000))
        self.assertIsNone(service.answer(GOLD["Q04"].input, use_llm=False)["breakdown"])  # 같은 날 여러 치료
        first = service.answer(GOLD["Q02"].input, use_llm=False)["layers"][0]["citations"][0]
        self.assertIn("5만원", first["snippet"])  # 근거 요약이 공제 기준 문장

    @needs_chunks
    def test_calc_only_before_contract_and_injection(self):
        """계산만 흐름도 같은 말을 합니다: 가입하기 전 진료, 주사의 약 종류 예외."""
        ui = GOLD["Q09"].input
        early = ui.model_copy(update={"visit": ui.visit.model_copy(update={"visit_date": date(2026, 1, 5)})})
        out = service.answer(early, use_llm=False)
        self.assertEqual((out["amount_status"], out["amount_krw"], out["asks"], out["breakdown"]), ("not_covered", None, [], None))
        self.assertIn("가입하기 전에 받은 진료", out["layers"][0]["text"])
        self.assertIn("보험기간 중", out["layers"][0]["citations"][0]["quote"])
        shot = ui.model_copy(update={"visit": ui.visit.model_copy(update={"treatment": "injection", "disease": None}), "history": []})
        layer = service.answer(shot, use_llm=False)["layers"][0]
        self.assertIn("항암제·항생제(항진균제 포함)·희귀의약품 주사라면 결과가 달라져요", layer["text"])
        self.assertTrue(any("항암제, 항생제" in (c["quote"] or "") and c["page_pdf"] == 80 for c in layer["citations"]))

    @needs_chunks
    def test_pii_masked_before_answer(self):
        seen = {}
        orig = core.get_answer
        core.get_answer = lambda ui, use: seen.setdefault("ui", ui) and orig(ui, False)
        try:
            ui = GOLD["Q07"].input.model_copy(update={"question": "제 번호 010-1234-5678인데 " + GOLD["Q07"].input.question})
            service.answer(ui, use_llm=False)
        finally:
            core.get_answer = orig
        self.assertNotIn("010-1234-5678", seen["ui"].question)
        self.assertTrue(seen["ui"].pii_masked)

    @needs_chunks
    def test_held_view(self):
        orig = core.version_state
        core.version_state = lambda d: "held"
        try:
            out = service.answer(GOLD["Q02"].input, use_llm=False)
            blocked = service.answer(GOLD["Q02"].input.model_copy(update={"certificate": cert("KB손보 실손의료비보장보험(무배당)(26.07)")}), use_llm=False)
        finally:
            core.version_state = orig
        self.assertTrue(out["held"])
        self.assertTrue(out["notice"])
        self.assertEqual(out["amount_krw"], 150000)  # 이미 계산된 답은 그대로(보류는 계산이 막힌 경우에만 문구를 바꿈)
        self.assertTrue(blocked["held"])

    def _card(self, chunk_id, answer_text, calc_quotes=()):
        """검색 조각 하나를 인용했을 때 화면에 나오는 근거 카드(인용 문장 없이 조각 id만 있는 경우)."""
        ch = next(c for c in core.demo_answer.chunks() if c.chunk_id == chunk_id)
        c = Citation(doc_id=ch.doc_id, page_pdf=ch.page_pdf, page_pdf_end=ch.page_pdf_end, page_printed=ch.page_printed,
                     article=ch.article, layer=ch.layer, chunk_id=ch.chunk_id)
        return ch, core.citation_view(c, answer_text, calc_quotes)

    @needs_chunks
    def test_pageless_citation_keeps_its_own_text(self):
        """쪽이 없는 문서는 모든 조각이 1쪽이라, 계산 근거 인용(㈏)을 다른 항목(㈎·㈐) 카드에 붙이면 안 됩니다(예시 Q05)."""
        quote = "치료대상 7개 부위별로 각 6회"
        for chunk_id, word in (("FSS_ESWT_2607-p001-05", "석회성 건염"), ("FSS_ESWT_2607-p001-07", "출혈성 경향")):
            ch, v = self._card(chunk_id, "체외충격파는 부위당 6회, 연간 12회까지예요.", [quote])
            self.assertEqual(v["full_text"], ch.text)
            self.assertIn(word, v["full_text"])
            self.assertIsNone(v["chunk_article"])
            self.assertIsNone(v["quote"])
            self.assertNotIn(quote, v["snippet"])
        ch, v = self._card("FSS_ESWT_2607-p001-06", "체외충격파는 부위당 6회까지예요.", [quote])  # 인용이 든 자기 조각에는 그대로 씁니다
        self.assertEqual((v["full_text"], v["quote"]), (ch.text, quote))
        self.assertIn(quote, v["snippet"])

    @needs_chunks
    def test_pageless_citation_not_swapped_by_numbers(self):
        """답변 숫자가 자기 조각에 없어도 다른 문답(Q9)으로 바꾸지 않습니다(정답 Q25)."""
        ch, v = self._card("MOHW_MANUAL_QA_2607-p001-04", "도수치료는 1일 1회만 산정할 수 있어요.")
        self.assertEqual((v["full_text"], v["chunk_article"]), (ch.text, None))

    @needs_chunks
    def test_pageless_calc_evidence_without_quote(self):
        """검색 조각 id도 인용 문장도 없는 계산 근거는 조항 이름이 같은 조각에서만 문장을 고릅니다."""
        c = Citation(doc_id="FSS_ESWT_2607", page_pdf=1, article="3. ㈎ 치료대상(적응증)", layer="fss_standard")
        v = core.citation_view(c, "부위당 6회까지예요.", ["치료대상 7개 부위별로 각 6회"])
        self.assertIsNone(v["quote"])
        self.assertIn("석회성 건염", v["full_text"])

    @needs_chunks
    def test_policy_citation_still_shows_deductible_table(self):
        """약관은 같은 쪽 인용을 하나로 합치므로, 계산 근거 인용이 든 공제금액 표를 보여 줍니다(정답 Q01)."""
        quote = "5만원과 보장대상 의료비의 50% 중 큰 금액"
        ch, v = self._card("KB_5G_2607-p097-02", "공제금액은 50,000원과 80,000원의 50% 중 큰 금액이에요.", [quote])
        self.assertNotEqual(v["full_text"], ch.text)
        self.assertIn("공제금액", v["chunk_article"])
        self.assertEqual(v["quote"], quote)

    @needs_chunks
    def test_multiline_quote_shows_sentences_not_heading(self):
        """인용이 '제목 줄 + 본문'이면 제목이 아니라 본문 문장을 보여 줍니다(예시 Q05의 금감원 기준 첫 카드)."""
        head = "3. 체외충격파치료 분쟁조정기준에 대한 금융분쟁조정소위원회 심의 결과"
        for chunk_id, start, end in (("FSS_ESWT_2607-p001-04", "체외충격파 치료 분쟁에 있어서는", "검토합니다."),
                                     ("FSS_ESWT_2607-p001-06", "㈏의 경우 연간 12회", "의료비만 보상합니다.")):
            ch = next(c for c in core.demo_answer.chunks() if c.chunk_id == chunk_id)
            self.assertTrue(ch.text.startswith(head))
            snippet = core.key_sentences(ch.text, "체외충격파는 부위당 6회까지예요.", ch.text)
            self.assertNotIn(head, snippet)
            self.assertTrue(snippet.startswith(start) and snippet.endswith(end), snippet)
        self.assertIn("치료이어야 합니다. 특히,", snippet)  # 두 문장을 이어도 마침표가 남습니다

    def test_quote_sentence_choice(self):
        text = "제3조(보상내용)\n첫째 문장은 통원 치료를 보장합니다. 둘째 문장은 연간 50회까지 보상합니다. 셋째 문장은 입원을 다룹니다."
        self.assertEqual(core.key_sentences(text, "", "연간 50회까지"), "둘째 문장은 연간 50회까지 보상합니다")  # 한 문장 인용은 그 문장
        self.assertEqual(core.key_sentences(text, "", "둘째 문장은 연간 50회까지 보상합니다. 셋째 문장은 입원을 다룹니다."),
                         "둘째 문장은 연간 50회까지 보상합니다. 셋째 문장은 입원을 다룹니다.")
        self.assertEqual(core.key_sentences(text, "", "제3조(보상내용)"), "제3조(보상내용)")  # 제목만 인용했으면 제목
        # 원문 앞에 번호가 붙어 인용의 첫 문장이 통째로 들어맞지 않으면, 뒤 항목만 남기지 않고 첫 문장을 보여 줍니다(정답 Q17)
        listed = "1. 다음 각 목의 질환으로서 업무 또는 일상생활에 지장이 없는 경우에 실시되는 치료\n가. 단순한 피로 또는 권태"
        self.assertTrue(core.key_sentences(listed, "", listed[3:]).startswith("1. 다음 각 목의 질환"))
        long = "가" * 150 + "합니다. " + "나" * 150 + "합니다."
        self.assertLessEqual(len(core.key_sentences(long, "", long)), core.SNIPPET_MAX)  # 길면 첫 문장만

    @needs_chunks
    def test_page_label(self):
        """근거 카드의 쪽 표시. 쪽이 없는 문서는 page_pdf가 임시로 1이라 '1쪽'이라고 보여 주면 안 됩니다."""
        self.assertEqual(self._card("FSS_ESWT_2607-p001-05", "")[1]["page_label"], "")
        self.assertEqual(self._card("KB_5G_2607-p097-02", "")[1]["page_label"], "인쇄 95쪽")
        c = Citation(doc_id="KB_5G_2607", page_pdf=97, layer="policy")  # 쪽은 있고 인쇄 쪽 번호만 모르는 근거
        self.assertEqual(core.citation_view(c, "")["page_label"], "PDF 97쪽")

    def test_form_certificate(self):
        g5 = service.form_certificate("KB손보 실손의료비보장보험(무배당)(26.07)")
        caps = {c["code"]: (c["outpatient_cap_krw"], c["outpatient_cap_basis"]) for c in g5["certificate"]["coverages"]}
        self.assertEqual(g5["version"]["pick"]["doc_id"], "KB_5G_2607")
        self.assertEqual(set(caps), set(g5["default_coverages"]))
        self.assertEqual(caps["nonsevere_disease_nonbenefit"], (200000, "per_day"))
        g4 = service.form_certificate("KB손보 실손의료비보장보험(무배당)(26.02)", coverages=["three_nonbenefit"], cap_krw=300000)
        self.assertEqual([(c["code"], c["outpatient_cap_krw"]) for c in g4["certificate"]["coverages"]], [("three_nonbenefit", None)])
        self.assertIsNone(service.form_certificate()["certificate"])
        new = service.form_certificate(NEW)
        self.assertEqual(new["version"]["fetch_label"], NEW_LABEL)
        read = Certificate(insurer="KB손해보험", product_name=None, source="upload", masked=True)
        merged = service.form_certificate("KB손보 실손의료비보장보험(무배당)(26.02)", read=read)
        self.assertEqual(merged["version"]["pick"]["doc_id"], "KB_4G_2602")

    def test_read_certificate_insurer_not_guessed(self):
        """증권에서 보험사를 못 읽으면 비워 두고, 화면에서 확인한 값으로만 판을 고릅니다."""
        out = service.read_certificate_pdf(fake_certificate())  # 보험사·상품명·계약일이 없는 가짜 증권
        self.assertEqual((out["certificate"]["insurer"], out["missing"]), ("", ["insurer", "product_name", "contract_date"]))
        read, name = Certificate.model_validate(out["certificate"]), "KB손보 실손의료비보장보험(무배당)(26.07)"
        for blank in (None, "", "  "):
            self.assertEqual(service.form_certificate(name, blank, read=read), {"certificate": None, "version": None, "default_coverages": []})
        other = service.form_certificate(name, "삼성화재", read=read)
        self.assertEqual((other["certificate"]["insurer"], other["version"]["pick"]["reason"]), ("삼성화재", "OOS_INSURER"))
        kb = service.form_certificate(name, "KB손해보험", read=read)
        self.assertEqual((kb["certificate"]["insurer"], kb["version"]["pick"]["doc_id"]), ("KB손해보험", "KB_5G_2607"))
        self.assertEqual(kb["certificate"]["coverages"], out["certificate"]["coverages"])

    def test_read_certificate_keeps_read_insurer(self):
        """증권에서 읽은 보험사가 있으면 양식 값보다 먼저입니다."""
        cov = CertificateRead().coverages + [service.read_certificate(fake_certificate()).coverages[0]]
        with mock.patch.object(service, "read_certificate", return_value=CertificateRead(insurer="KB손해보험", coverages=cov)):
            out = service.read_certificate_pdf(b"")
        self.assertEqual((out["certificate"]["insurer"], out["missing"]), ("KB손해보험", ["product_name", "contract_date"]))
        read = Certificate.model_validate(out["certificate"])
        self.assertEqual(service.form_certificate(None, "삼성화재", read=read)["certificate"]["insurer"], "KB손해보험")

    def test_pii_spellings_masked(self):
        """띄어 쓰거나 붙여 쓰거나 점·긴 줄표로 나눈 번호도 가리고, 금액과 날짜는 그대로 둡니다."""
        from schemas import mask_pii
        cases = {
            "주민번호": ("900101-1234567", "900101 1234567", "9001011234567", "900101–1234567", "900101.1234567", "900101 - 1234567"),
            "카드": ("4111-1111-1111-1111", "4111 1111 1111 1111", "4111111111111111", "4111.1111.1111.1111", "3782 822463 10005"),
            "전화": ("010-1234-5678", "01012345678", "010 1234 5678", "010.1234.5678", "010–1234–5678", "+82 10-1234-5678", "+821012345678",
                   "+82 (0)10-1234-5678", "02-123-4567", "(02) 123-4567", "031)123-4567", "0505-123-4567", "070-1234-5678"),
            "이메일": ("a.b@c.co.kr",),
        }
        for label, numbers in cases.items():
            for n in numbers:
                with self.subTest(n):
                    self.assertEqual(mask_pii(f"제 번호는 {n} 이고 어깨"), f"제 번호는 [{label}] 이고 어깨")
        for text in ("2026-07-01에 150,000원", "2026.07.02 1500000원 냈어요", "20260701", "1000000000원", "도수 80000 80000 80000원",
                     "100000 2000000원", "1000\n2000\n3000\n4000", "약관 (26.02)판", "6월 30일이랑 7월 1일에 각각 8만원"):
            with self.subTest(text):
                self.assertEqual(mask_pii(text), text)

    def test_item_billing_filled_only_when_asked(self):
        from schemas import VisitItem
        ui = GOLD["Q07"].input
        ui = ui.model_copy(update={"visit": ui.visit.model_copy(update={"items": [VisitItem(treatment="injection", cost_krw=30000)]})})
        self.assertEqual(service.fill_item_billing(ui).visit.items[0].billing_category, "nonbenefit")
        self.assertIsNone(ui.visit.items[0].billing_category)

    @needs_chunks
    def test_asks(self):
        """되묻기는 코드와 문장으로 함께 옵니다(화면이 코드로 입력 칸을 찾습니다)."""
        ui = GOLD["Q02"].input
        ui = ui.model_copy(update={"visit": ui.visit.model_copy(update={"cause": None, "cost_krw": None})})
        asks = service.answer(ui, use_llm=False)["asks"]
        codes = [a["code"] for a in asks]
        self.assertTrue({"ASK_CAUSE", "ASK_COST"} & set(codes), codes)
        self.assertTrue(all(a["text"] and a["text"] != a["code"] for a in asks))
        self.assertEqual(service.answer(GOLD["Q02"].input, use_llm=False)["asks"], [])

    def test_hints(self):
        h = service.hints(treatment="eswt", visit_date=date(2026, 9, 1))
        self.assertEqual(h["billing_default"], "nonbenefit")
        self.assertIsNone(service.hints(treatment="mri")["billing_default"])


class AgentJobsTest(unittest.TestCase):
    def test_ready_reloads(self):
        reloaded = []
        jobs = service.AgentJobs(run=fake_agent("ready", doc_id="KB_5G_2605"), on_done=lambda: reloaded.append(1))
        job = jobs.get(jobs.start(cert(NEW), wait=True))
        self.assertTrue(job["done"])
        self.assertEqual([s["stage"] for s in job["steps"]], ["fetching", "registering", "checking_rules"])
        self.assertEqual(job["run"]["stage"], "ready")
        self.assertEqual(reloaded, [1])

    def test_failed_does_not_reload(self):
        reloaded = []
        jobs = service.AgentJobs(run=fake_agent("failed", message="공시실에서 찾지 못했어요"), on_done=lambda: reloaded.append(1))
        job = jobs.get(jobs.start(cert(NEW), wait=True))
        self.assertEqual((job["run"]["stage"], job["run"]["message"]), ("failed", "공시실에서 찾지 못했어요"))
        self.assertEqual(reloaded, [])

    def test_crash_becomes_failed_and_unlocks(self):
        def boom(c, pdf=None, on_update=None):
            raise RuntimeError("네트워크")
        jobs = service.AgentJobs(run=boom, on_done=lambda: None)
        job = jobs.get(jobs.start(cert(NEW), wait=True))
        self.assertEqual(job["run"]["stage"], "failed")
        jobs.start(cert(NEW), wait=True)  # 잠금이 풀려 다시 시작할 수 있습니다

    def test_one_at_a_time(self):
        import threading
        gate = threading.Event()

        def slow(c, pdf=None, on_update=None):
            gate.wait(5)
            return AgentRun(version_label="26.05", stage="failed", updated_at=datetime.now(), message="끝")
        jobs = service.AgentJobs(run=slow, on_done=lambda: None)
        jobs.start(cert(NEW))
        with self.assertRaises(service.ServiceError):
            jobs.start(cert(NEW))
        gate.set()


try:
    from fastapi.testclient import TestClient
except Exception:  # noqa: BLE001  FastAPI가 없으면 주소 시험은 건너뜁니다
    TestClient = None


@unittest.skipIf(TestClient is None, "fastapi가 없어 주소 시험은 건너뜀(pip install -r requirements.txt)")
class RoutesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from api import main
        cls.main = main
        cls.c = TestClient(main.app)

    def test_get_routes(self):
        self.assertTrue(self.c.get("/api/health").json()["ok"])
        self.assertEqual(len(self.c.get("/api/examples").json()), len(GOLD))
        self.assertTrue(self.c.get("/api/versions").json())

    def test_certificate_route(self):
        """증권 PDF 올리기: 담보·가입금액을 읽어 돌려주고, 그 값을 그대로 양식 주소에 넘길 수 있습니다."""
        r = self.c.post("/api/certificate", files={"file": ("증권.pdf", fake_certificate(), "application/pdf")})
        self.assertEqual(r.status_code, 200, r.text)
        out = r.json()
        self.assertEqual(len(out["certificate"]["coverages"]), 8)
        self.assertEqual((out["unknown_coverages"], out["missing"]), ([], ["insurer", "product_name", "contract_date"]))
        body = {"read": out["certificate"], "insurer": "KB손해보험", "product_name": "KB손보 실손의료비보장보험(무배당)(26.07)"}
        form = self.c.post("/api/certificate/form", json=body)
        self.assertEqual(form.status_code, 200, form.text)
        self.assertEqual(form.json()["version"]["pick"]["doc_id"], "KB_5G_2607")

    def test_certificate_route_bad_file(self):
        r = self.c.post("/api/certificate", files={"file": ("a.pdf", b"not a pdf", "application/pdf")})
        self.assertEqual(r.status_code, 400)
        self.assertIn("증권을 읽지 못했어요", r.json()["detail"])

    @needs_chunks
    def test_answer_route(self):
        body = {"input": GOLD["Q02"].input.model_dump(mode="json"), "use_llm": False}
        r = self.c.post("/api/answer", json=body)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["amount_krw"], 150000)

    def test_missing_chunks_tells_how_to_prepare(self):
        """검색용 조각이 없으면 준비 스크립트를 돌리라고 알려 줍니다(계산만·검색 답변 모두)."""
        from app import demo_answer
        from retrieval import search
        missing = ROOT / "data/processed/없는파일.jsonl"
        demo_answer.chunks.cache_clear()
        self.addCleanup(demo_answer.chunks.cache_clear)
        with mock.patch.object(demo_answer, "CHUNKS", missing), mock.patch.object(search, "CHUNKS_PATH", missing):
            for use_llm in (False, True):
                with self.subTest(use_llm=use_llm):
                    r = self.c.post("/api/answer", json={"input": GOLD["Q02"].input.model_dump(mode="json"), "use_llm": use_llm})
                    self.assertEqual(r.status_code, 500, r.text)
                    self.assertIn("python data/prepare.py", r.json()["detail"])

    def test_version_route(self):
        r = self.c.post("/api/version", json=cert(NEW).model_dump(mode="json"))
        self.assertEqual(r.json()["fetch_label"], NEW_LABEL)

    def test_agent_routes(self):
        self.main.jobs = service.AgentJobs(run=fake_agent("ready", doc_id="KB_5G_2605"), on_done=lambda: None)
        r = self.c.post("/api/agent", data={"certificate": cert(NEW).model_dump_json()})
        self.assertEqual(r.status_code, 200, r.text)
        job_id = r.json()["job_id"]
        for _ in range(50):
            job = self.c.get(f"/api/agent/{job_id}").json()
            if job["done"]:
                break
            import time
            time.sleep(0.05)
        self.assertEqual(job["run"]["stage"], "ready")
        self.assertEqual(self.c.get("/api/agent/nope").status_code, 404)


if __name__ == "__main__":
    unittest.main()
