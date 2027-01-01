"""테스트용 자료: 약관 PDF·검색 조각이 있을 때만 도는 테스트 표시와 가짜 증권 PDF.

- 약관 PDF 3개는 저장소에 넣지 않습니다. data/raw/약관/에 아래 이름으로 있으면 관련 테스트가 돌고, 하나라도 없으면 건너뜁니다.
- 검색 조각(data/processed/chunks.jsonl)도 약관 글이 들어 있어 저장소에 넣지 않습니다. 없으면 조각을 쓰는 테스트는 건너뜁니다.
  둘 다 python data/prepare.py로 준비합니다(금감원·금융위 원문은 직접 받아 둬야 합니다).
- 금융위 5세대 Q&A PDF와 그 표를 옮겨 적은 파일(_표.json)도 저장소에 넣지 않습니다. 없으면 이 PDF를 읽는 테스트는 건너뜁니다.
- 가짜 증권은 실제 계약이 아닙니다. 담보 이름과 금액 자리는 5세대 증권의 표 모양을 따르고, 금액은 지어낸 값입니다.

    from data.fixtures import fake_certificate, needs_chunks, needs_fsc_qa, needs_policy_pdfs
"""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY_PDFS = [ROOT / "data/raw/약관" / name for name in (
    "KB_실손의료비보장보험_4세대_20240101_24270_비교.pdf",
    "KB_실손의료비보장보험_4세대_20260201_25091_비교.pdf",
    "KB_실손의료비보장보험_5세대_20260701_25369_메인.pdf",
)]
CHUNKS_FILE = ROOT / "data/processed/chunks.jsonl"
FSC_QA_PDF = ROOT / "data/raw/외부기준/금융위_QnA_20260506_5세대실손출시.pdf"
FSC_QA_TABLES = FSC_QA_PDF.with_name(FSC_QA_PDF.stem + "_표.json")

# 테스트 클래스나 함수 위에 붙입니다.
needs_policy_pdfs = unittest.skipUnless(all(p.exists() for p in POLICY_PDFS), "약관 PDF가 data/raw/약관/에 없어 건너뜁니다")
needs_chunks = unittest.skipUnless(CHUNKS_FILE.exists(), "data/processed/chunks.jsonl이 없어 건너뜁니다(python data/prepare.py로 만듭니다)")
needs_fsc_qa = unittest.skipUnless(FSC_QA_PDF.exists() and FSC_QA_TABLES.exists(), "금융위 Q&A PDF나 표 파일이 data/raw/외부기준/에 없어 건너뜁니다")

# 쪽마다 (담보 이름 조각들, 가입금액, 통원 한도 글). 이름은 실제 증권처럼 칸이 좁아 여러 줄로 끊깁니다.
_CERT_PAGES = [
    [(("5세대상해급여실손의료", "비"), "3천만원", "통원회당10만원")],
    [(("5세대질병급여실손의료", "비"), "3천만원", "통원회당10만원"), (("5세대(중증)상해비급여", "실손의료비"), "4천만원", "통원회당15만원")],
    [(("5세대(중증)질병비급여", "실손의료비"), "4천만원", "통원회당15만원"), (("5세대(중증)3대비급여", "실손의료비"), "2백50만원", None)],
    [(("5세대(비중증)상해비급", "여실손의료비"), "2천만원", "통원일당5만원"), (("5세대(비중증)질병비급", "여실손의료비"), "2천만원", "통원일당5만원")],
    [(("5세대(비중증)자기공명", "영상진단비급여실손의료", "비"), "1백만원", None)],
]


def _cert_words(rows) -> list[tuple[float, float, str]]:
    """한 쪽의 글자 (x, 위에서부터의 y, 글)."""
    words = [(38, 40, "가짜증권(테스트용,실제계약이아닙니다)"), (62, 80, "보상종목"), (150, 80, "가입금액"), (320, 80, "보상하는내용")]
    for i, (names, amount, cap) in enumerate(rows):
        y = 200 + i * 300
        words += [(38, y + 11 * (n - (len(names) - 1) / 2), name) for n, name in enumerate(names)]
        words.append((150, y, amount))
        if cap:
            words.append((190, y + 28, f"①{amount}의경우:입원과통원의보상금액을합산하여연간{amount}한도({cap})"))
    return words


def fake_certificate() -> bytes:
    """담보 8개가 적힌 5쪽짜리 가짜 증권 PDF. 실제 개인정보 제거본처럼 상품명·계약일·보험사는 없습니다."""
    font = 3  # 1 목록, 2 쪽 묶음, 3·4 글꼴, 5부터 쪽과 내용
    kids = [5 + 2 * i for i in range(len(_CERT_PAGES))]
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(f'{k} 0 R' for k in kids)}] >>".encode(),
        b"<< /Type /Font /Subtype /Type0 /BaseFont /HYGoThic-Medium /Encoding /UniKS-UTF16-H /DescendantFonts [4 0 R] >>",
        b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /HYGoThic-Medium /DW 1000"
        b" /CIDSystemInfo << /Registry (Adobe) /Ordering (Korea1) /Supplement 1 >>"
        b" /FontDescriptor << /Type /FontDescriptor /FontName /HYGoThic-Medium /Flags 4 /FontBBox [0 -120 1000 880]"
        b" /ItalicAngle 0 /Ascent 880 /Descent -120 /CapHeight 700 /StemV 80 >> >>",
    ]
    for k, rows in zip(kids, _CERT_PAGES):
        text = "\n".join(f"BT /F1 8 Tf {x:.1f} {842 - y:.1f} Td <{s.encode('utf-16-be').hex()}> Tj ET" for x, y, s in _cert_words(rows)).encode()
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 {font} 0 R >> >> /Contents {k + 1} 0 R >>".encode())
        objs.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text))
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)
