# silson-check 에이전트 안내

에이전트가 이 저장소에서 일을 시작할 때 이 파일을 읽습니다. Claude Code는 `CLAUDE.md`를 거쳐, Codex와 GitHub Copilot 에이전트는 바로 읽습니다. 에이전트가 세션마다 읽어서, 길면 그만큼 비용이 듭니다. 짧게 유지합니다.

## 프로젝트

- **실손Check:** KB손해보험 실손 약관과 금감원·복지부 기준을 근거로, 통원 치료의 예상 보험금과 주의점을 근거 쪽과 함께 알려 주는 RAG 서비스입니다. 근거 자료는 `data/raw/`에 있는 것만 씁니다. 금융위 5세대 Q&A는 5세대에만 근거로 씁니다(`CONTRACT.md` 10장 4번).
  - 약관: 4세대 24.01·26.02판, 5세대 26.07판. 목록에 없는 판은 에이전트(`agent/`)가 KB 상품공시실에서 가져와 등록합니다.
- **답변은 3층입니다.**
  - ① 약관상 예상 금액
  - ② 공개 기준상 주의점
  - ③ 확인할 수 없는 것

## 구조

- **화면은 Svelte + FastAPI입니다.**
- **흐름:** Svelte 화면(`web/`) → API(`api/main.py` → `api/service.py`) → `UserInput` → `retrieval/pipeline.py`의 `answer()` → 주제 밖 판정 → 판 고르기(`data/versions.py`) → 계산(`rules/calc.py`) → 검색 → LLM이 3층 문장 → 화면
  - 화면 규칙(판 판정, 보류 안내, 근거 요약, 증권 칸 채우기, 계산만 흐름으로 넘어가기)은 `app/core.py` 한 곳에 두고 API가 불러 씁니다. 화면 코드에 같은 규칙을 다시 쓰지 않습니다.
  - 증권 PDF는 `data/certificate.py`가 읽습니다.
  - 검색·LLM을 끄거나 계산이 `CalcNotSupported`로 멈추면 `app/demo_answer.py`(계산만, LLM 없음)로 답합니다.
- **새 판 흐름(에이전트):** 화면의 '약관 가져오기' → `agent/run.py` → 가져오기(`agent/fetch.py`) → 등록(`data/register.py`) → 규칙 자동 확인(`rules/draft.py`). 모두 통과한 줄은 `verified`·`checked_by=자동확인`으로 규칙표에 들어가고, 걸리면 `rules/drafts/`에 두고 금액을 보류합니다.
  - 시험 삼아 새 판을 등록하면 생긴 파일(`data/processed`·`rules/rule_table.csv`의 변경, 새 PDF, `rules/drafts/`)은 커밋하지 않습니다. `git restore data/ rules/`로 되돌리고, 새 PDF와 `rules/drafts/`의 새 파일은 직접 지웁니다. `chunks.jsonl`은 저장소에 없어 `git restore`로 돌아오지 않으므로, 지운 뒤 `python data/prepare.py`로 다시 만듭니다. `git clean -x`는 로컬 약관 PDF와 다시 만들 수 없는 금감원·금융위 원문까지 지우므로 쓰지 않습니다.
- **확인 기준:** 정답 32문항이 화면 흐름에서 정답과 맞는지 봅니다. 실제 OpenAI로 전체 문항을 돌리는 건 비용이 들어 사람에게 먼저 묻습니다.
- 저장소에 남은 `answer_baseline0()`·`ExperimentConfig` 같은 실험용 코드는 지우지 않지만 새로 늘리지 않습니다.

## 먼저 읽을 것

1. `CONTRACT.md` 0장·2장: 데이터 형식 약속입니다. 기록 모양의 정본은 `schemas.py`입니다.
2. `README.md`: 설치·실행 방법입니다.
3. `eval/gold/golden_set_review.md`: 정답 32문항입니다. 정답 파일 `eval/gold/golden_set.jsonl`과 검수표는 손으로 고치지 않고 `eval/gold/build_golden_set.py`를 고쳐 다시 만듭니다. `eval/gold/local/`은 개인 작업용이라 커밋하지 않습니다.
4. `TROUBLESHOOTING.md`: 지금까지 겪은 문제와 해결 기록입니다.

## 반드시 지킬 것

1. **기록 모양은 `schemas.py` 모델을 따릅니다.**
   - 필요한 칸이나 코드가 없으면 dict 키를 임의로 늘리지 마십시오.
   - `CONTRACT.md` 9장 절차대로 두 파일을 함께 고칩니다.
2. **금액은 규칙표와 계산 코드만 만듭니다.**
   - 규칙표는 `rules/rule_table.csv`입니다.
   - LLM이 금액을 만들게 하지 않습니다. 규칙 숫자를 코드에 직접 쓰지 않습니다.
3. **근거는 `doc_id`와 `page_pdf`로 적습니다.** 약관 PDF는 `data/raw/약관/`의 한 벌만 쓰고, 약관·증권 PDF, 금감원·금융위 원문, 약관 글이 든 `chunks.jsonl`은 저장소에 올리지 않습니다(`.gitignore`). 금감원·금융위 원문 8건은 자동으로 받지 못하므로 따로 갖춘 뒤 처음 한 번 `python data/prepare.py`로 준비하고, 없으면 관련 테스트는 건너뜁니다. 커밋 전에는 자료를 준비해 건너뛴 테스트 없이 돌립니다.
4. **개인정보**
   - 증권 원본과 영수증은 `private/`에만 둡니다.
   - 질문 문장은 `mask_pii()`로 가린 뒤에만 LLM에 보냅니다.
   - 질문 문장에서 뽑은 값(`ExtractedInput`)은 사용자가 화면에서 확인한 뒤에만 `UserInput`에 채웁니다. 세대·판은 문장에서 뽑지 않고 증권으로만 정합니다.
   - 실험 기록에는 합성 입력만 남깁니다.
   - `.env`와 API 키는 커밋하지 않습니다.
5. **LLM 호출은 비용이 듭니다.**
   - 테스트는 가짜 LLM·가짜 임베딩으로 돌립니다. 실제 키를 쓰지 않게 `OPENAI_API_KEY=sk-test-invalid`를 넣고 돌립니다.
   - 실제 OpenAI를 부르는 실행(전체 문항 답변 등)은 호출 수를 세고 사람에게 확인받습니다.
6. **모르는 칸은 짐작해 채우지 않고 되묻기 코드로 돌려줍니다.**
7. **프롬프트에 개수를 강제하지 않습니다.** "정확히 3개" 같은 지시는 없는 내용을 지어내게 만듭니다.

## 작업 방식

- main에 바로 커밋합니다. 커밋 메시지는 `[분야] 무엇을 했는지`입니다. 분야는 데이터·검색·규칙·화면·평가·공용 중에서 고릅니다.
- 커밋 전 점검
  - `python schemas.py`가 통과해야 합니다.
  - 아래 테스트가 모두 통과해야 합니다.
  - 코드표나 규칙표 예시를 바꿨으면 `python schemas.py --sync-contract`를 먼저 돌립니다.

## 자주 쓰는 명령

```bash
python schemas.py                          # 데이터 형식 자체 점검
python schemas.py --codebook               # 코드표
python schemas.py --json-schema AnswerDraft  # LLM 구조화 출력 스키마 (ExtractedInput·ExtractedNumbers도 같은 방법)
python schemas.py --sync-contract           # 코드표·규칙표 예시를 바꿨을 때 CONTRACT.md 다시 채우기
python eval/gold/build_golden_set.py         # 정답 다시 만들기(검증 포함)
python eval/run_gold.py                     # 정답 32문항 실행 계획(호출 수)만 보기. --yes면 실제 OpenAI로 돌려 eval/runs/<run_id>/에 저장(비용 듦, 사람에게 먼저 묻습니다)
OPENAI_API_KEY=sk-test-invalid python -m unittest rules.test_calc data.test_versions data.test_certificate data.test_aliases data.test_policy_chunks data.test_prepare retrieval.test_pipeline retrieval.test_search retrieval.test_restrictions agent.test_agent rules.test_draft api.test_api eval.test_run_gold
python data/prepare.py                      # 없는 약관 PDF를 KB 공시실에서 받고 chunks.jsonl을 다시 만들기(비용 없음, 금감원·금융위 원문이 없으면 멈춤)
python rules/draft.py check <doc_id>        # 새 판 규칙 자동 확인 결과만 보기(파일은 그대로)

# 화면: 터미널 두 개 (검색·LLM 답변은 .env의 OPENAI_API_KEY 필요)
uvicorn api.main:app --reload --port 8000   # API 서버, http://localhost:8000/docs
cd web && npm install && npm run dev        # Svelte 화면, http://localhost:5173 (Node.js LTS, npm install은 처음 한 번)
```

패키지 버전은 `CONTRACT.md` 1장의 조합에 맞춥니다. 화면 패키지는 `web/package-lock.json`으로 고정합니다.

## 사람에게 먼저 물어볼 것

- 약속(칸·코드·규칙표)이나 범위(지원 판, 계산 범위)를 바꾸는 일
- 비용이 드는 실행, 파일 내려받기
- 개인정보가 닿는 작업, 되돌리기 어려운 git 작업(강제 푸시, 이력 지우기)
