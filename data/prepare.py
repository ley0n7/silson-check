"""검색에 쓰는 자료를 처음부터 준비합니다. 기관 자료 확인 → 약관 PDF 받기 → 조각 만들기 → 점검.

    python data/prepare.py      없는 약관 PDF만 KB 상품공시실에서 받고, data/processed/chunks.jsonl을 다시 만듭니다

- 금감원·금융위 원문은 저장소에 없고 이 스크립트가 받지도 않습니다. 하나라도 없으면 파일 이름과 원문 주소를 알려 주고 멈춥니다.
- 받을 약관은 data/raw/약관_검색범위.csv에 있는 판입니다. 이미 있는 PDF는 다시 받지 않고, 표지의 판·상품코드와 쪽 수가
  목록과 같은지만 봅니다. 다르면 지우거나 덮어쓰지 않고 알려 준 뒤 멈춥니다.
- 받기는 에이전트의 agent/fetch.py를 그대로 씁니다. 판·상품코드·쪽 수가 목록과 같을 때만 정해진 파일 이름으로 저장합니다.
- 받지 못하면 조각은 건드리지 않고 멈춥니다. 안내에 나온 이름으로 PDF를 직접 넣고 다시 돌리면 이어집니다.
- OpenAI는 부르지 않습니다. 검색 색인은 첫 검색 때 만들어집니다(미리 만들기: python -m retrieval.index).
"""

import csv
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "data"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import check_chunks  # noqa: E402
import chunk_policy  # noqa: E402
import chunk_text  # noqa: E402
from agent.fetch import KB_BASE, FetchError, fetch_policy_pdf, read_cover  # noqa: E402
from schemas import Chunk, read_jsonl  # noqa: E402

VERSIONS = ROOT / "data/processed/policy_versions.json"
SOURCES_CSV = ROOT / "data/raw/메타데이터_외부기준_분쟁사례.csv"


def missing_sources(docs, root: Path = ROOT, sources_csv: Path = SOURCES_CSV) -> list[str]:
    """약관 밖 자료 중 없는 파일의 이름과 원문 주소. 텍스트 파일은 원문을 옮겨 정리한 것이라 자동으로 만들지 않습니다."""
    with open(sources_csv, encoding="utf-8-sig", newline="") as f:
        urls = {row["파일명"]: row["원출처 URL"] for row in csv.DictReader(f)}
    missing = [f"{d.file}\n  원문: {urls.get(Path(d.file).name, '주소 없음')}"
               for d in docs if d.layer != "policy" and not (root / d.file).exists()]
    for d in docs:
        if d.doc_id.startswith("FSC_GEN5_QA_") and not (tables := chunk_text.qa_tables_path(root / d.file)).exists():
            missing.append(f"{Path(d.file).with_name(tables.name)}\n  위 PDF의 표와 상자를 옮겨 적은 파일이에요. 모양은 data/chunk_text.py에 있어요.")
    return missing


def wrong_policy_pdf(pdf: Path, version: dict, n_pages: int, read=read_cover) -> str | None:
    """이미 있는 PDF가 목록의 판과 다르면 그 이유. 같으면 None. 파일 이름이 아니라 표지와 쪽 수로 봅니다."""
    try:
        cover = read(pdf.read_bytes())
    except FetchError as e:
        return str(e)
    got = (cover["version_label"], cover["product_code"], cover["pages"])
    want = (version["version_label"], version.get("product_code"), n_pages)
    if got == want:
        return None
    return f"PDF의 판·상품코드·쪽 수가 {got}인데 목록은 {want}예요."


def download_missing(docs, versions: dict, pages: dict, fetch=fetch_policy_pdf, read=read_cover) -> list[str]:
    """없는 약관 PDF를 받아 정해진 이름으로 둡니다. 이미 있는 PDF는 목록의 판이 맞는지 봅니다.
    받지 못했거나 다른 판인 것의 안내 문장을 돌려줍니다(없으면 빈 목록)."""
    problems = []
    for doc in docs:
        version = versions.get(doc.doc_id)
        if version is None:
            problems.append(f"{doc.doc_id}: 판 목록에 없어요. 등록이 중간에 끊긴 판이면 화면에서 약관을 다시 가져와 주세요.")
            continue
        if doc.pdf.exists():
            wrong = wrong_policy_pdf(doc.pdf, version, pages[doc.doc_id], read)
            if wrong:
                problems.append(f"{doc.doc_id}: {wrong}\n  → {doc.pdf} 를 다른 곳으로 옮기고 다시 돌리면 {version['version_label']}판을 받아요.")
            else:
                print(f"{doc.doc_id}: 이미 있어요 ({doc.pdf.name})")
            continue
        print(f"{doc.doc_id}: KB 상품공시실에서 {version['version_label']}판을 받는 중이에요")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                got = fetch(version["product_name"], version["version_label"], raw_dir=Path(tmp))
                want = (version["product_code"], pages[doc.doc_id])
                if (got.product_code, got.pages) != want:
                    raise FetchError(f"받은 PDF의 상품코드·쪽 수가 {(got.product_code, got.pages)}인데 목록은 {want}예요.")
                doc.pdf.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(got.file, doc.pdf)
        except FetchError as e:
            problems.append(f"{doc.doc_id}: {e}\n  → {KB_BASE} 상품공시실에서 {version['version_label']}판 약관을 받아 {doc.pdf} 로 넣어 주세요.")
            continue
        print(f"  저장했어요 ({doc.pdf.name}, {pages[doc.doc_id]}쪽)")
    return problems


def main() -> int:
    versions = {v["doc_id"]: v for v in json.loads(VERSIONS.read_text(encoding="utf-8"))}
    documents = chunk_text.load_documents()
    pages = {d.doc_id: d.pages for d in documents}

    missing = missing_sources(documents)
    if missing:
        print(f"기관 자료 {len(missing)}개가 없어 조각을 만들 수 없어요. 저작권 때문에 저장소에 올리지 않은 자료예요.")
        print("\n".join(missing))
        return 1

    print("[1/3] 약관 PDF")
    problems = download_missing(chunk_policy.load_policy_docs().values(), versions, pages)
    if problems:
        print("\n".join(problems))
        return 1

    print("[2/3] 조각 만들기")
    chunk_policy.main([])
    chunk_text.main()

    print("[3/3] 점검")
    chunks = read_jsonl(chunk_policy.OUT_PATH, Chunk)
    problems = check_chunks.check(chunks)
    print("\n".join(f"문제: {p}" for p in problems) or f"준비됐어요. 조각 {len(chunks)}개")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
