"""자료 준비 스크립트(data/prepare.py) 테스트. 받기는 가짜 함수로 바꿔 네트워크 없이 돕니다.

실행(저장소 맨 위에서): python -m unittest data.test_prepare
"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "data"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from agent.fetch import FetchError  # noqa: E402
from chunk_policy import PolicyDoc, load_policy_docs  # noqa: E402
from chunk_text import load_documents  # noqa: E402
from data.fixtures import needs_policy_pdfs  # noqa: E402
from data.prepare import VERSIONS as VERSIONS_FILE, download_missing, missing_sources, wrong_policy_pdf  # noqa: E402
from schemas import FetchedPolicy  # noqa: E402

NAME = "KB손보 실손의료비보장보험(무배당)(26.02)"
VERSIONS = {"KB_4G_2602": {"product_name": NAME, "version_label": "26.02", "product_code": "25091"}}
PAGES = {"KB_4G_2602": 146}


def fake_fetch(code="25091", pages=146):
    def fetch(product_name, version_label, raw_dir):
        path = raw_dir / "받은파일.pdf"
        path.write_bytes(b"%PDF-new")
        return FetchedPolicy(product_name=product_name, version_label=version_label, product_code=code, file=str(path),
                             pages=pages, source="auto", fetched_at=datetime(2026, 12, 31))
    return fetch


def fake_cover(label="26.02", code="25091", pages=146):
    return lambda data: {"product_name": NAME, "version_label": label, "product_code": code, "pages": pages}


class DownloadMissingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pdf = Path(tmp.name) / "약관" / "정해진이름.pdf"

    def run_with(self, fetch, read=None, versions=VERSIONS):
        with contextlib.redirect_stdout(io.StringIO()):
            return download_missing([PolicyDoc("KB_4G_2602", 4, "26.02", self.pdf)], versions, PAGES, fetch, read or fake_cover())

    def test_saved_under_listed_name(self):
        self.assertEqual(self.run_with(fake_fetch()), [])
        self.assertEqual(self.pdf.read_bytes(), b"%PDF-new")

    def test_existing_file_is_kept(self):
        self.pdf.parent.mkdir()
        self.pdf.write_bytes(b"%PDF-old")

        def never(*args, **kwargs):
            self.fail("이미 있는 약관을 다시 받았어요")
        self.assertEqual(self.run_with(never), [])
        self.assertEqual(self.pdf.read_bytes(), b"%PDF-old")

    def test_existing_other_version_is_reported_and_kept(self):
        """정해진 이름이어도 표지의 판·상품코드나 쪽 수가 다르면 알려 주고, 파일은 그대로 둡니다."""
        self.pdf.parent.mkdir()
        self.pdf.write_bytes(b"%PDF-old")

        def never(*args, **kwargs):
            self.fail("이미 있는 파일을 덮어쓰려 했어요")

        def broken(data):
            raise FetchError("PDF를 열 수 없어요(PDFSyntaxError).")
        for read, want in ((fake_cover(label="26.05"), "26.05"), (fake_cover(code="25184"), "25184"), (fake_cover(pages=140), "140"),
                           (fake_cover(label=None, code=None), "None"), (broken, "열 수 없어요")):
            with self.subTest(want):
                problems = self.run_with(never, read)
                self.assertEqual(len(problems), 1)
                self.assertIn(want, problems[0])
                self.assertIn(str(self.pdf), problems[0])
                self.assertEqual(self.pdf.read_bytes(), b"%PDF-old")

    def test_version_missing_from_list(self):
        self.assertIn("판 목록에 없어요", self.run_with(fake_fetch(), versions={})[0])
        self.assertFalse(self.pdf.exists())

    @needs_policy_pdfs
    def test_real_policy_pdfs_match_list(self):
        """지금 있는 약관 PDF 세 개는 목록과 맞고, 서로 바꿔 넣으면 걸립니다."""
        versions = {v["doc_id"]: v for v in json.loads(VERSIONS_FILE.read_text(encoding="utf-8"))}
        pages = {d.doc_id: d.pages for d in load_documents()}
        docs = load_policy_docs()
        for doc_id, doc in docs.items():
            self.assertIsNone(wrong_policy_pdf(doc.pdf, versions[doc_id], pages[doc_id]), doc_id)
        old, new = docs["KB_4G_2401"], "KB_4G_2602"  # 쪽 수가 146쪽으로 같아 판과 상품코드로만 구분됩니다
        self.assertIn("24.01", wrong_policy_pdf(old.pdf, versions[new], pages[new]))

    def test_other_file_is_not_saved(self):
        """상품코드나 쪽 수가 목록과 다르면 저장하지 않습니다."""
        for fetch in (fake_fetch(code="99999"), fake_fetch(pages=140)):
            problems = self.run_with(fetch)
            self.assertEqual(len(problems), 1)
            self.assertIn("목록은", problems[0])
            self.assertFalse(self.pdf.exists())

    def test_failure_tells_where_to_put_file(self):
        def offline(*args, **kwargs):
            raise FetchError("KB 상품공시실에 연결하지 못했어요(URLError).")
        problems = self.run_with(offline)
        self.assertIn("26.02판 약관을 받아", problems[0])
        self.assertIn(str(self.pdf), problems[0])
        self.assertFalse(self.pdf.exists())


class MissingSourcesTest(unittest.TestCase):
    def test_lists_missing_files_with_source_url(self):
        """약관 밖 자료가 하나도 없는 폴더에서는 11개와 금융위 표 파일을 모두 알려 주고, 금감원·금융위 자료에는 원문 주소가 붙습니다."""
        with tempfile.TemporaryDirectory() as tmp:
            missing = missing_sources(load_documents(), root=Path(tmp))
        self.assertEqual(len(missing), 12)
        for m in missing:
            if "_표.json" in m:
                self.assertIn("옮겨 적은 파일", m)
            elif "금감원_" in m or "금융위_" in m:
                self.assertRegex(m, r"원문: https://www\.(fss\.or|fsc\.go)\.kr/")

    def test_existing_file_is_not_listed(self):
        doc = next(d for d in load_documents() if d.layer != "policy")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / doc.file
            path.parent.mkdir(parents=True)
            path.write_text("있음", encoding="utf-8")
            self.assertEqual(missing_sources([doc], root=Path(tmp)), [])


if __name__ == "__main__":
    unittest.main()
