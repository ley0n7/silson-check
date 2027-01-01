# 검색 방식 비교

`python eval/run_retrieval.py --yes`로 2026-12-29(UTC)에 쟀습니다. 필수 근거가 정해진 정답 24문항, 필수 근거 30건 기준입니다.

| 단계 | 방식 | Hit@5 | Recall@5 | MRR@5 | 실행 기록 |
|---|---|---|---|---|---|
| Retrieval | BM25 Only | 0.958 (23/24) | 0.896 | 0.765 | `20261229_retrieval_bm25_01` |
| Retrieval | Dense Only | 0.667 (16/24) | 0.583 | 0.419 | `20261229_retrieval_vector_01` |
| Retrieval | Hybrid | 1.000 (24/24) | 0.938 | 0.678 | `20261229_retrieval_hybrid_01` |
| Evidence Selection | Hybrid + Evidence Selection | 1.000 (24/24) | 1.000 | 0.868 | `20261229_retrieval_hybrid_select_01` |

- 네 방식 모두 서비스가 쓰는 검색어(질문 + 치료 용어 + 계산 근거 조항 이름)와 판·시행일 필터, 별칭을 썼습니다.
- Evidence Selection은 검색 결과에 계산이 쓴 근거 조각을 더한 뒤 5개를 고릅니다. 검색만의 성능이 아닙니다.
- 근거는 문서와 PDF 쪽이 겹치면 맞은 것으로 셉니다. 쪽이 없는 문서(txt)는 문서 단위로 비교합니다.
- 검색을 개선할 때 본 문항과 같은 문항이라, 새 질문에서는 값이 다를 수 있습니다.
