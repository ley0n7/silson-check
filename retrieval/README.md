# 검색·답변 모듈 (`retrieval/`)

기록 모양의 정본은 `schemas.py`, 흐름 약속은 `CONTRACT.md` 3장입니다. 이 문서는 화면·API에서 `answer()`를 부를 때 알아야 할 것만 적습니다. 2026-10-28에 실제 호출로 확인했고, 2026-12-11에 정답 32문항을 실제 호출로 다시 돌렸습니다(`eval/runs/20261211_final_01/`).

## 입구

```python
from retrieval.pipeline import answer
answer(user_input: UserInput, config: ExperimentConfig) -> Answer   # 동기 함수, 한 번에 한 질문
```

- 화면·API는 직접 부르지 않고 `app/core.py`의 `get_answer(ui, use_real)`를 거칩니다.
- API(`api/service.py`의 `answer()`)는 그 결과를 `core.answer_view()`로 화면용 dict로 바꿉니다.
- 설정은 늘 아래 `FINAL_CONFIG`입니다(`app/core.py`, 테스트의 `FINAL`과 같음).

```python
ExperimentConfig(config_id="final", title="Hybrid + 판·시행일 필터 + 별칭 + 규칙표 계산", retrieval="hybrid",
                 index_layers=["policy", "fss_standard", "fss_case", "notice"], version_filter=True, date_filter=True,
                 aliases=True, calc="rule_table")   # model 기본값 gpt-4o-mini = 답변 초안 모델
```

## 호출 예시

```python
from datetime import date
from schemas import Certificate, CoverageItem, HistoryItem, UserInput, VisitInfo, mask_pii
from retrieval.pipeline import answer
from app.core import FINAL_CONFIG   # app/core.py

ui = UserInput(
    question=mask_pii("어깨 체외충격파 10만원 냈는데 얼마 받을 수 있나요?"),
    pii_masked=True,                                      # 필수. False면 ValueError
    certificate=Certificate(insurer="KB손해보험", product_name="KB손보 실손의료비보장보험(무배당)(24.01)",
                            contract_date=date(2025, 2, 15), source="form", masked=True,
                            coverages=[CoverageItem(code="three_nonbenefit")]),
    visit=VisitInfo(visit_date=date(2026, 9, 8), visit_type="outpatient", treatment="eswt", cause="disease",
                    body_parts=["shoulder"], cost_krw=100000, billing_category="nonbenefit"),
    history=[],                                           # None = 모름, [] = 이전 치료 없음
)
a = answer(ui, FINAL_CONFIG)
a.model_dump(mode="json")   # JSON으로 보낼 때
```


## INPUT: `UserInput` (모든 기록은 `extra="forbid"`: 약속에 없는 칸이나 잘못된 코드는 만들 때 `ValidationError`)

| 알고 싶은 것 | 넣는 곳 | 메모 |
|---|---|---|
| 질문 | `question` | `mask_pii()`로 가린 문장. `pii_masked=True` 필수 |
| 보험 세대·판 | `certificate.product_name`의 판 표시(예: `(24.01)`) 또는 판매 기간 | **세대 칸은 없습니다.** 판 목록(`data/processed/policy_versions.json`)에서 판을 고르고 세대도 거기서 정합니다. 판을 못 고르면 `ASK_VERSION_LABEL`·`ASK_CERTIFICATE`로 되묻습니다. 질문 문장에서는 뽑지 않습니다 |
| 보험사 | `certificate.insurer` | KB손해보험이 아니면 `out_of_scope`(`OOS_INSURER`) |
| 계약일·재가입일 | `certificate.contract_date`, `rejoin_date` | 약관 '연간' 기간 계산에 씁니다 |
| 담보 | `certificate.coverages` (`CoverageItem.code`) | `None` = 모름, `[]` = 담보 없음 |
| 진료일 | `visit.visit_date` | 없으면 시행일 필터 없이 검색하고 계산은 되묻기 |
| 통원·입원 | `visit.visit_type` | 입원은 계산이 `out_of_scope`(`OOS_INPATIENT`)를 돌려줍니다. 이때도 검색·LLM은 돕니다 |
| 치료 종류 | `visit.treatment` (`TreatmentCode`) | 같은 날 다른 치료는 `visit.items` (`VisitItem`) |
| 진료비 | `visit.cost_krw` | 본인이 실제로 낸 금액(원) |
| 영수증 칸 | `visit.billing_category` | `benefit`/`nonbenefit` |
| 부위·질환·원인·중증 | `visit.body_parts`, `disease`, `disease_text`, `cause`, `severity` | 5세대는 `severity`로 특별약관 1·2를 나눕니다 |
| **치료 횟수** | `history: list[HistoryItem]` | **횟수 칸은 없습니다.** 이전 치료를 날짜별로 넣으면 계산이 약관 연간·금감원 연간을 따로 셉니다. `paid_krw=None`이면 보상받은 것으로 세고 화면 문장에 그 사실을 적습니다 |

## OUTPUT: `Answer`

실제 호출(정답 Q19 입력, 2026-12-11 `20261211_final_01`)의 JSON을 줄였습니다. 답 기록(`answers.jsonl`)은 원문 인용이 있어 저장소에 없습니다. `...`는 생략한 부분입니다. 평가 실행이라 `item_id`·`run_id`가 채워져 있습니다. 화면·API에서 부르면 둘 다 `null`입니다.

```json
{
  "question": "...", "config_id": "final", "item_id": "Q19", "run_id": "20261211_final_01",
  "doc_id": "KB_4G_2401",
  "shown_status": "computed", "shown_amount_krw": 70000,
  "layers": [
    {"layer": "policy_amount",
     "text": "약관상 예상 금액은 70,000원이에요.\n계산: 100,000 - max(30,000, 30,000)\n본인이 낸 100,000원에서 공제금액 30,000원을 빼요. ...\n약관 보험연도(2026-02-15~2027-02-14) ... 이번 치료는 1회째 ...\n적용 약관: KB손보 실손의료비보장보험(무배당)(24.01) 약관 · 계산 담보: 3대비급여 실손의료비",
     "citations": [{"doc_id": "KB_4G_2401", "page_pdf": 79, "page_printed": "78", "article": "...", "quote": "...", "layer": "policy", "chunk_id": null}]},
    {"layer": "public_caution",
     "text": "추가 확인 필요 (금감원 분쟁조정·해결 기준): 공식 문서의 의학적 적용 조건은 아래 원문과 같아요. ...\n근거: 체외충격파 치료 관련 실손보험금 분쟁조정기준 · 쪽 없음(문서 전체) · 3. ㈎ 치료대상(적응증) · ...\n공식 근거 원문: ...",
     "citations": [{"doc_id": "FSS_ESWT_2607", "page_pdf": 1, "layer": "fss_standard", "chunk_id": "FSS_ESWT_2607-p001-04", "...": "..."}, "..."]},
    {"layer": "unknown",
     "text": "...\n보험사의 의료자문과 내부 심사 결과는 이 서비스가 알 수 없어요. 실제 지급액은 심사에 따라 달라질 수 있어요.\n찾아본 범위: ... (진료일 2026-09-08 기준).",
     "citations": []}
  ],
  "calc": {"amount_status": "computed", "amount_krw": 70000, "formula": "100,000 - max(30,000, 30,000)",
           "deductible_krw": 30000, "coverage": "three_nonbenefit", "reason": null,
           "warnings": ["FSS_ESWT_APPLIES"], "ask_back": ["ASK_BODY_PART", "ASK_DISEASE"],
           "evidence": [{"doc_id": "KB_4G_2401", "page_pdf": 79, "page_printed": "78",
                         "article": "비급여 실손의료비 특별약관 제3조 (3)3대비급여 <표1>", "quote": "1회당 3만원과 보장대상의료비의 30% 중 큰 금액", "...": "..."}],
           "rule_ids": ["..."],
           "counters": [{"counter_group": "G4_3NB_MSK", "period": "policy_year", "period_start": "2026-02-15", "period_end": "2027-02-14",
                         "used_count": 0, "count_limit": 50, "used_amount_krw": 0, "amount_limit_krw": 3500000,
                         "next_review_at": 11, "body_part": null, "assumed_paid_count": 0}]},
  "ask_back": ["ASK_BODY_PART", "ASK_DISEASE"],
  "ask_back_text": "어느 부위를 치료했나요? 예: 어깨, 팔꿈치, 무릎, 발목 진단받은 질환명을 알려 주세요. 예: 석회성 건염, 족저근막염",
  "search_scope": {"reference_date": "2026-09-08", "doc_id": "KB_4G_2401", "layers": ["..."], "doc_ids_searched": ["..."], "top_k": 5,
                   "retrieved": [{"rank": 1, "chunk_id": "KB_4G_2401-p079-02", "doc_id": "KB_4G_2401", "layer": "policy", "page_pdf": 79, "page_pdf_end": null, "score": 0.029}, "..."]},
  "disclaimer": "모든 금액은 약관 기준 예상치예요. 실제 지급액은 보험사 심사 결과에 따라 달라질 수 있어요.",
  "created_at": "2026-12-10T19:02:29...Z",
  "usage": {"prompt_tokens": 4340, "completion_tokens": 307, "latency_ms": 11023, "verify_calls": 2}
}
```

**화면에 필요한 값이 있는 곳**

| 화면 항목 | 칸 |
|---|---|
| 예상 보험금 | `shown_amount_krw`. `shown_status == "computed"`일 때만 값이 있습니다 |
| 계산 근거 | `calc.formula`, `calc.evidence`(조항·쪽·짧은 원문), `calc.counters`(한도·횟수 현황). ① 글에도 사람이 읽는 식·현황이 들어 있습니다 |
| 약관·기준 출처 | `layers[].citations`. 쪽은 `page_printed`(인쇄 쪽)가 있으면 그것을, 없으면 `page_pdf`를 보여 줍니다. 쪽이 없는 문서(txt)는 쪽을 보여 주지 않습니다. 표시 글은 `core.citation_view()`의 `page_label`입니다 |
| 심사·공개 기준 주의점 | `public_caution` 글, `calc.warnings`(코드는 `schemas.WARNING_INFO`) |
| 추가 확인 사항 | `ask_back`·`ask_back_text`. **`computed`여도 올 수 있습니다**(예: 부위·질환을 알면 금감원 기준 확인이 가능). `ask_back_text`는 문장을 공백 하나로 잇습니다 |
| 확인할 수 없는 것 | `unknown` 글. 끝에 붙는 '찾아본 범위: …'는 `app/core.py`의 `SCOPE_RE`가 떼고 `search_scope`로 따로 보여 줍니다 |

**금액 상태별 모양 (2026-12-11 실제 호출, 정답 32문항)**

| 상태 | `calc` | `search_scope` | LLM | 확인한 입력 |
|---|---|---|---|---|
| `computed` | 있음 | 있음 | 부름 | 13문항. 예: Q19 70,000원 |
| `needs_input` | 있음, `ask_back` 필수 | 있음 | 부름 | 8문항. 예: Q25 진료일·증권 모름, Q26 중증 여부 모름 |
| `not_covered` | 있음, `reason` 필수 | 있음 | 부름 | 6문항. 예: Q13 `NC_GEN5_NONSEVERE_EXCLUDED`, Q17 `NC_POLICY_EXCLUSION` |
| `not_calculated` | 있음, `reason` 필수 | 있음 | 부름 | Q12 `NCALC_MANAGED_UNCONFIRMED` |
| `out_of_scope` (판·보험사·주제) | **None** | **None** | 안 부름 | Q18 지원하지 않는 판, Q28 주제 밖, Q29 타사, Q30 1~3세대 |
| `out_of_scope` (입원) | 있음 | 있음 | 부름 | (정답에 사례 없음) |

범위 밖이어도 `layers`는 늘 3개 층입니다.

## 예외와 실패 (화면·API 처리)

| 상황 | `answer()` 동작 | 지금 main의 처리(`app/core.py`, `api/main.py`) |
|---|---|---|
| `UserInput` 칸·코드 오류 | `answer()` 전에 `ValidationError` | API는 요청 본문 검증에서 422 |
| `pii_masked=False` | `ValueError` | API `service.masked_input()`이 서버에서 다시 가리고 True로 바꿉니다 |
| 계산 범위 밖 | `CalcNotSupported`·`RuleTableError`(검색·LLM 전에) | `get_answer()`가 계산만 흐름(`app/demo_answer.py`)으로 답합니다 |
| `OPENAI_API_KEY` 없음 | `openai.OpenAIError`(검색 임베딩에서) | **계산만 흐름으로 바뀌지 않습니다.** API는 500입니다. `/api/health`의 `llm_available`은 import 성공만 보므로 키가 없어도 true입니다 |
| 검색 오류(네트워크·Chroma) | 예외가 그대로 올라갑니다 | API 500 |
| 검색 결과 없음 | 계산 근거 조항은 그대로 근거 후보에 넣어 답합니다. 약관 근거가 하나도 없으면 ①에 '직접 근거를 찾지 못했어요' | 정상 응답 |
| 답변 초안 LLM 오류·시간 초과 | 예외가 그대로 올라갑니다 | API 500 |
| 의미 검증 오류·시간 초과 | **그 문장만 뺍니다(Fail-Closed).** 예외는 올라가지 않습니다 | 정상 응답(설명 문장이 적어짐) |

## 실행·비용·시간

- **필요한 파일:** `data/processed/chunks.jsonl`(564개 조각, 저장소에 없음. `python data/prepare.py`로 만듭니다), `.env`의 `OPENAI_API_KEY`
- **첫 실행:** 벡터 색인 `chroma_db/`는 저장소에 없습니다(`.gitignore`). 처음 `answer()`를 부르면 조각 전체를 `text-embedding-3-small`로 임베딩해 만듭니다. 그 뒤에는 `chunks.jsonl`이 바뀔 때만 다시 만듭니다.
- **호출 수:** `answer()` 1회 = 질문 임베딩 1회 + 답변 초안 1회(`config.model`) + 의미 검증 N회(`SILSON_VERIFIER_MODEL`)
  - N은 검증에 오른 초안 문장 수입니다. 2026-12-11 정답 32문항 실제 호출에서 LLM을 부른 28문항 기준 1~6회, 평균 약 3.4회(합계 95회)입니다. 문항마다 `usage.verify_calls`에 남습니다
  - 범위 밖(판·보험사·주제)은 0회입니다
- **시간:** 2026-12-11 실제 호출에서 LLM을 부른 28문항 기준 답변 1개에 7.5~38.9초, 평균 16.9초, 중간값 15.2초 걸렸습니다(검증 호출은 순서대로). 가장 오래 걸린 건 Q21입니다. 범위 밖 4문항은 LLM을 부르지 않아 0초대입니다. 10/28 기록은 7~20초였습니다
- **`usage`:** 토큰은 답변 초안 LLM만 셉니다. 의미 검증 토큰은 들어 있지 않고, 호출 수만 `verify_calls`에 들어갑니다. `latency_ms`는 전체 시간입니다.
- **테스트:** `python -m unittest retrieval.test_pipeline retrieval.test_search` (가짜 LLM·가짜 임베딩, 비용 없음)

## 환경변수 (`.env`)

| 이름 | 필수 | 설명 |
|---|---|---|
| `OPENAI_API_KEY` | 검색·LLM 답변에 필요 | 없으면 위 표처럼 `OpenAIError`입니다. 계산만 쓰려면 화면의 LLM 스위치를 끄거나 API에 `use_llm=false`를 보냅니다 |
| `SILSON_VERIFIER_MODEL` | 아니요 | 의미 검증 모델. 비우면 `gpt-4o-mini`(최종). 답변 초안 모델(`ExperimentConfig.model`)과 따로 정합니다. 기본 temperature만 받는 추론 모델(`gpt-5*`·`gpt-6*`·`o1`·`o3`·`o4`)에는 `temperature`를 보내지 않습니다(`verifier_llm_kwargs()`) |

## 의미 검증이 지키는 것 (요약)

- 초안 문장을 하나씩 독립으로 검증합니다. 모델은 그 요청에 실제로 있는 원문 구간 ID만 고를 수 있습니다(출처별 목록).
- 모델이 `supported`라고 해도 Python이 다시 확인합니다.
  - 인용 구간 원문에 주장의 조건·숫자·치료가 있는지
  - 진료일·세대·판에 맞는지
  - 미래 회차 조건을 지금의 조건처럼 쓰지 않았는지
- 개인 사실(부위·금액·치료)은 입력과, 개인 횟수 판단(기준 초과 등)은 계산 경고와 대조합니다. 일반 약관·기준 원문은 인용하지 않습니다.
- 앞 문장이 빠지면 그 문장에 기대는 문장('이는…', '따라서…')도 뺍니다. 앞 문장이 모두 빠져 첫 문장이 된 문장은 이어 주는 말을 뗍니다.
- 근거 번호를 지운 뒤 라벨만 남은 조각('(확인할 수 없는 사항: )')과, ③에서 대상 없이 "확인할 수 없는 사항입니다", "이와 관련된 정보는 확인할 수 없습니다"라고만 하는 문장은 뺍니다. ③의 다른 LLM 문장은 의미 검증 대상이 아니라서, ①·②나 ③에 내용이 적은 다른 형태의 문장이 남을 수 있습니다.
- 정보 부족(`needs_input`)이어도 판·담보(증권 가입 확인)·진료일·통원·치료·영수증 칸이 정해지고 규칙표에 `verified` 공제 줄이 있으면, ①에 코드가 "이 치료에 적용되는 약관의 공제 기준은 '…'이에요. 금액은 필요한 정보를 받은 뒤 계산해요."를 붙이고 그 약관 쪽을 인용합니다(`deductible_guidance()`). 지급 여부·금액은 말하지 않습니다.
