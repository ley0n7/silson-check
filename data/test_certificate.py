"""증권 읽기 테스트. 가짜 증권 PDF(data/fixtures.py)를 읽어 적어 둔 값과 비교합니다.

실행(저장소 맨 위에서): python -m unittest data.test_certificate
"""

import io
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.certificate import CertificateRead, korean_amount, read_certificate, read_header  # noqa: E402
from data.fixtures import fake_certificate  # noqa: E402
from data.versions import select_version  # noqa: E402

# 가짜 증권에 적힌 담보: 코드, 가입금액, 통원 한도, 한도 기준(1회당/1일당)
EXPECTED = [
    ("injury_benefit", 30_000_000, 100_000, "per_visit"),
    ("disease_benefit", 30_000_000, 100_000, "per_visit"),
    ("severe_injury_nonbenefit", 40_000_000, 150_000, "per_visit"),
    ("severe_disease_nonbenefit", 40_000_000, 150_000, "per_visit"),
    ("severe_three_nonbenefit", 2_500_000, None, None),
    ("nonsevere_injury_nonbenefit", 20_000_000, 50_000, "per_day"),
    ("nonsevere_disease_nonbenefit", 20_000_000, 50_000, "per_day"),
    ("nonsevere_mri", 1_000_000, None, None),
]


def values(items):
    return [(c.code, c.annual_limit_krw, c.outpatient_cap_krw, c.outpatient_cap_basis) for c in items]


class FakeCertificateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pdf = fake_certificate()
        cls.read = read_certificate(cls.pdf)

    def test_coverages(self):
        """담보 8개의 코드·가입금액·통원 한도·기준(1회당/1일당)을 읽습니다."""
        self.assertEqual(values(self.read.coverages), EXPECTED)

    def test_split_names_are_joined(self):
        """칸이 좁아 여러 줄로 끊긴 담보 이름을 한 이름으로 붙입니다."""
        names = {c.code: c.printed_name for c in self.read.coverages}
        self.assertEqual(names["injury_benefit"], "5세대상해급여실손의료비")
        self.assertEqual(names["nonsevere_mri"], "5세대(비중증)자기공명영상진단비급여실손의료비")

    def test_missing_fields_are_not_guessed(self):
        # 보장내용 쪽만 있는 증권이라 상품명·가입일·보험사가 없습니다 → 짐작하지 않고 비워 둡니다
        self.assertEqual(self.read.missing, ["insurer", "product_name", "contract_date"])
        self.assertEqual(self.read.unknown_coverages, [])

    def test_to_certificate_with_form_values(self):
        cert = self.read.to_certificate(insurer="KB손해보험", product_name="KB손보 실손의료비보장보험(무배당)(26.07)",
                                        contract_date=date(2026, 8, 3))
        self.assertEqual((cert.source, cert.masked), ("upload", True))
        self.assertEqual(cert.contract_date, date(2026, 8, 3))
        self.assertEqual(select_version(cert).doc_id, "KB_5G_2607")

    def test_insurer_required(self):
        with self.assertRaises(ValueError):
            self.read.to_certificate()

    def test_path_and_file_object(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "가짜증권.pdf"
            path.write_bytes(self.pdf)
            for source in (path, str(path), io.BytesIO(self.pdf)):
                self.assertEqual(values(read_certificate(source).coverages), EXPECTED)


class HeaderTest(unittest.TestCase):
    def test_full_certificate_header(self):
        """원본 증권 첫 쪽처럼 상품명·계약일이 있으면 읽습니다(띄어쓰기는 무시)."""
        text = "KB손해보험 보험증권\n상품명 KB손보 실손의료비보장보험 (무배당)(26.07)\n계약일자 : 2026.07.29\n보험기간 2026년 07월 29일 ~ 2027년 07월 28일"
        r = read_header(text, CertificateRead())
        self.assertEqual(r.insurer, "KB손해보험")
        self.assertEqual(r.product_name, "KB손보 실손의료비보장보험(무배당)(26.07)")
        self.assertEqual(r.contract_date, date(2026, 7, 29))

    def test_period_start_as_contract_date(self):
        r = read_header("보험기간: 2026-03-10 ~ 2027-03-09", CertificateRead())
        self.assertEqual(r.contract_date, date(2026, 3, 10))

    def test_no_header(self):
        r = read_header("보상종목 가입금액 보상하는 내용", CertificateRead())
        self.assertEqual((r.insurer, r.product_name, r.contract_date), (None, None, None))


class AmountTest(unittest.TestCase):
    def test_korean_amount(self):
        cases = {"5천만원": 50_000_000, "3백50만원": 3_500_000, "2백만원": 2_000_000, "1천만원": 10_000_000,
                 "20만원": 200_000, "6백만원": 6_000_000, "1억원": 100_000_000, "1억5천만원": 150_000_000}
        for s, want in cases.items():
            self.assertEqual(korean_amount(s), want, s)
        for s in ("가입금액", "통원", "만원", ""):
            self.assertIsNone(korean_amount(s), s)


if __name__ == "__main__":
    unittest.main()
