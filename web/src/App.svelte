<script>
  // 실손Check 화면. 색·입력 칸·버튼 모양은 app.css, 배경은 GlassBackdrop이 맡습니다.
  // 위 진행 단계 | 가운데 지금 할 입력(한 번에 한 단계). 예시 질문만 오른쪽에 진료비 영수증이 있습니다.
  // 계산하면 같은 열에 예상 보험금, 계산 내역·계산 방식, 근거가 열립니다.
  // 되묻기는 결과 자리에서 바로 답해 다시 계산하거나(askPatch.js inline), 입력 단계의 그 칸으로 가서 고칩니다(goto).
  import { onMount, tick } from 'svelte';
  import { fieldStep } from './lib/fieldFocus.js';
  import { applyPatch } from './lib/askPatch.js';
  import { api, won } from './lib/api.js';
  import CertificateForm from './lib/CertificateForm.svelte';
  import VisitForm from './lib/VisitForm.svelte';
  import AgentPanel from './lib/AgentPanel.svelte';
  import AnswerView from './lib/AnswerView.svelte';
  import Receipt from './lib/Receipt.svelte';
  import GlassBackdrop from './lib/GlassBackdrop.svelte';

  // 개발 모드(주소 끝에 ?dev): 검색·LLM 끄기 같은 개발용 설정을 보입니다. 예시 질문(정답 32문항)은 일반 화면에도 있습니다.
  const devMode = new URLSearchParams(window.location.search).has('dev');

  let meta = $state(null);
  let versions = $state([]);
  let examples = $state([]);
  let loadError = $state('');

  let mode = $state('direct');
  let exampleId = $state('');
  let certInfo = $state(null);
  let reloadKey = $state(0);
  let agentRun = $state(null);
  let visitForm = $state(null);
  let certForm = $state(null);
  let answerView = $state(null);
  let draft = $state(null);
  // 예시를 직접 입력으로 옮겼을 때: 예시 원본과, 옮긴 직후 양식 값(양식이 다루지 않는 칸을 지키려고 비교합니다)
  let sourceInput = $state(null);
  let sourceForm = $state(null);
  let importedFrom = $state('');
  // 예시 질문을 결과 자리에서 고쳐 다시 계산한 사본. 사용자의 직접 입력 칸은 건드리지 않습니다.
  let exampleWorking = $state(null);
  let lastInput = $state(null); // 지금 답변을 만든 입력(결과 카드가 처음 보여 줄 값)
  let askValues = $state(null); // 결과 카드에 적은 값. 입력 단계를 다녀와도 남습니다
  let recalcError = $state('');
  let importConfirm = $state(null); // 예시를 입력 칸에 옮기기 전 덮어쓰기 확인({code, patch})

  let step = $state(0); // 0 보험증권 · 1 진료 정보 · 2 질문
  let view = $state('form'); // form | result
  let panelEl = $state(null);
  let scrolled = $state(false); // 내용이 머리 아래로 지나가면 머리에 바탕을 깝니다
  let live = $state('');

  let useLlm = $state(true);
  let busy = $state(false);
  let answer = $state(null);
  let answerError = $state(''); // 입력 확인 오류(버튼 옆)
  let serverError = $state(''); // 계산 요청 실패(버튼 옆)

  const example = $derived(examples.find((x) => x.item_id === exampleId));
  const version = $derived(certInfo?.version ?? null);
  const pick = $derived(version?.pick ?? null);
  const generation = $derived(version?.generation ?? null);
  // 답변이 되물은 코드. 직접 입력일 때 입력 칸에 표시를 합니다.
  const needs = $derived(mode === 'direct' ? (answer?.asks ?? []).map((a) => a.code) : []);
  const pickedVersion = $derived(versions.find((v) => pick?.status === 'ok' && v.doc_id === pick.doc_id));

  const exampleInput = $derived(exampleWorking ?? example?.input ?? null);
  // 결과 위에 붙이는 출처 안내: 예시(합성 입력)와 사용자가 적은 값을 섞어 보이지 않게 합니다.
  const source = $derived(
    mode === 'example' && example
      ? `예시 ${example.item_id}의 합성 입력으로 계산했어요${exampleWorking ? '(결과 화면에서 고친 값 반영)' : ''}. 직접 입력 칸은 그대로예요.`
      : importedFrom
        ? `예시 ${importedFrom}의 입력을 가져와 고친 값으로 계산했어요.`
        : '',
  );

  // 영수증에 적을 값: 직접 입력은 지금 칸의 값, 예시 질문은 그 예시의 입력(결과에서 고쳤으면 그 사본)
  const receiptVisit = $derived(
    mode === 'example'
      ? (() => {
          const v = exampleInput?.visit ?? {};
          return { visitDate: v.visit_date, treatment: v.treatment, parts: v.body_parts ?? [], cost: v.cost_krw, question: example?.question ?? '' };
        })()
      : draft,
  );
  const receiptVersion = $derived(
    view === 'result' && answer
      ? (versions.find((v) => v.doc_id === answer.doc_id) ?? null)
      : mode === 'direct'
        ? (pickedVersion ?? null)
        : (versions.find((v) => v.product_name === example?.input?.certificate?.product_name) ?? null),
  );

  // 위 단계: 끝났는지와 한 줄 설명
  const done = $derived([
    mode === 'example' ? !!example : !!pickedVersion,
    !!receiptVisit?.treatment && !!receiptVisit?.cost,
    !!receiptVisit?.question?.trim(),
    view === 'result' && !!answer,
  ]);
  const now = $derived(view === 'result' || busy ? 3 : mode === 'example' ? 0 : step);
  const subs = $derived([
    pickedVersion && mode === 'direct' ? `${pickedVersion.version_label}판 · ${pickedVersion.generation}세대` : mode === 'example' ? '예시 질문' : '증권이나 상품명',
    done[1] ? '입력함' : '치료와 진료비',
    done[2] ? '적었어요' : '궁금한 점 한두 줄',
    busy ? '계산 중' : answer ? '확인하기' : '계산하면 열려요',
  ]);
  // 첫 화면(보험증권 직접 입력)은 적은 진료 정보가 없어 계산 버튼을 숨깁니다.
  // 계산 중이거나 오류가 있으면 안내와 '다시 계산하기'가 보여야 해서 숨기지 않습니다.
  const firstScreen = $derived(view === 'form' && mode === 'direct' && step === 0 && !busy && !answerError && !serverError);
  const STEP_NAMES = ['보험증권', '진료 정보', '질문', '결과'];
  const HEADS = [
    ['어떤 실손에 가입하셨나요?', '증권의 상품명 끝 판 표시로 약관을 골라요. 몇 세대인지 몰라도 돼요.'],
    ['어떤 치료를 받으셨나요?', '아는 만큼만 알려 주세요. 계산에 꼭 필요한 것만 다시 물어봐요.'],
    ['무엇이 가장 궁금하세요?', '상황을 편하게 적어 주세요. 답변이 이 질문에 맞춰 정리돼요.'],
  ];

  const reduced = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  onMount(async () => {
    try {
      const [m, v, e] = await Promise.all([api.meta(), api.versions(), api.examples()]);
      meta = m;
      versions = v;
      examples = e;
      useLlm = m.llm_available;
      exampleId = e[0]?.item_id ?? '';
    } catch (err) {
      loadError = err.message;
    }
  });

  // 판을 못 고른 이유(되묻기·범위 밖)를 사람 말로
  function pickMessage(p) {
    if (!p || p.status === 'ok') return '';
    if (p.status === 'ask') return '상품명 끝의 (26.02) 같은 판 표시나 가입일을 알려 주시면 약관을 골라요.';
    if (p.status === 'not_found') return '지금은 KB손해보험 실손만 다뤄요.';
    if (p.reason === 'OOS_GENERATION') return '1~3세대 실손은 실손Check가 다루지 않아요(4세대 2021.7 이후 판부터).';
    return '이 판은 실손Check가 다루지 않아요.';
  }

  async function onAgentDone(run) {
    agentRun = run;
    versions = await api.versions();
    reloadKey += 1; // 판 목록에 새 판이 들어왔으니 증권 판을 다시 고릅니다
  }

  // 단계 바꾸기
  async function goStep(n, animate = true) {
    const dir = n > step ? 'in-r' : n < step ? 'in-l' : '';
    step = n;
    await tick();
    if (panelEl) {
      panelEl.classList.remove('in-r', 'in-l');
      if (dir && animate && !reduced()) {
        void panelEl.offsetWidth;
        panelEl.classList.add(dir);
      }
    }
  }

  async function backToForm(n) {
    view = 'form';
    await goStep(n, false);
    window.scrollTo({ top: 0, behavior: reduced() ? 'auto' : 'smooth' });
  }

  function onRail(n) {
    if (n === 3) {
      if (answer && view === 'form') showResult();
      return;
    }
    // 예시 질문은 단계가 하나(문항 고르기)라 어느 단계를 눌러도 그 화면으로 돌아갑니다
    if (mode === 'example') {
      if (view === 'result') backToForm(0);
      return;
    }
    if (view === 'result') backToForm(n);
    else goStep(n);
  }

  // 입력 단계로 가는 되묻기(askPatch.js goto): 결과 카드에 적어 둔 값(patch)을 칸에 남기고 그 칸으로 데려갑니다.
  // 예시 질문이면 예시 입력을 칸에 옮겨야 해서, 사용자가 손댄 칸이 있으면 먼저 확인을 받습니다(confirmed).
  async function onGoto(code, patch = {}, confirmed = false) {
    const n = fieldStep(code);
    if (n === null) return;
    recalcError = '';
    if (mode === 'example') {
      if (!confirmed && (visitForm.isDirty() || certForm.isDirty())) {
        importConfirm = { code, patch };
        return;
      }
      importConfirm = null;
      // 양식이 다루지 않는 칸까지 예시 기록 전체를 지킵니다.
      sourceInput = applyPatch(exampleInput, patch);
      importedFrom = example.item_id;
      visitForm.loadInput(sourceInput);
      await certForm.loadCertificate(sourceInput.certificate, example.item_id);
      mode = 'direct';
      exampleWorking = null;
      await tick();
      sourceForm = visitForm.build();
    } else if (Object.keys(patch).length) {
      visitForm.applyPatch(patch);
    }
    view = 'form';
    await goStep(n, false);
    await (n === 0 ? certForm : visitForm)?.focusField(code);
  }

  async function showResult() {
    view = 'result';
    await tick();
    window.scrollTo({ top: 0, behavior: 'auto' });
  }

  // 지금 칸(또는 예시)으로 API에 보낼 입력. 질문이 비었으면 {error, field}.
  function buildInput() {
    if (mode === 'example') return { input: exampleInput };
    const v = visitForm?.build();
    if (!v || v.error) return { error: v?.error ?? '입력을 읽지 못했어요.', field: v?.field };
    const input = {
      question: v.question,
      certificate: certInfo?.certificate ?? null,
      visit: v.visit,
      history: v.history,
      pii_masked: false,
      filled_from_text: v.filled,
    };
    if (sourceInput && sourceForm) {
      const changed = (before, after) => JSON.stringify(before) !== JSON.stringify(after);
      input.visit = { ...sourceInput.visit, ...Object.fromEntries(Object.entries(v.visit).filter(([key, value]) => changed(sourceForm.visit[key], value))) };
      input.history = changed(sourceForm.history, v.history) ? v.history : sourceInput.history;
      input.filled_from_text = [...new Set([...(sourceInput.filled_from_text ?? []), ...v.filled])];
    }
    return { input };
  }

  // 계산 요청. 실패하면 이유를 돌려주고 지난 답변은 그대로 둡니다.
  async function run(input) {
    busy = true;
    live = '계산하고 있어요.';
    try {
      // Examples may retain items=null; there are no additional items to auto-fill.
      const res = await api.answer(input, useLlm, mode === 'direct' && input.visit.items != null);
      askValues = null; // 새 답변의 되묻기는 새 입력에서 다시 시작합니다
      lastInput = input;
      answer = res;
      live = answer.amount_krw != null ? `약관상 예상 보험금 ${won(answer.amount_krw)}` : answer.status_text;
      return '';
    } catch (e) {
      live = '계산하지 못했어요.';
      return e.message;
    } finally {
      busy = false;
    }
  }

  // 입력 화면의 '예상 보험금 계산하기'
  async function submit() {
    answerError = '';
    serverError = '';
    recalcError = '';
    const b = buildInput();
    if (b.error) {
      answerError = b.error;
      if (b.field) onGoto(b.field);
      return;
    }
    serverError = await run(b.input);
    if (serverError) return;
    if (view === 'result') {
      // 결과에서 다시 계산: 자리는 그대로, 내용만 바뀝니다
      window.scrollTo({ top: 0, behavior: 'auto' });
    } else showResult();
  }

  // 결과 카드의 '다시 계산하기': 결과 자리를 떠나지 않습니다. 직접 입력이면 칸에도 같은 값을 채워 둡니다.
  async function recalc(patch) {
    recalcError = '';
    importConfirm = null;
    let input;
    if (mode === 'example') {
      input = applyPatch(exampleInput, patch);
    } else {
      visitForm.applyPatch(patch);
      await tick();
      const b = buildInput();
      if (b.error) {
        recalcError = b.error;
        return;
      }
      input = b.input;
    }
    recalcError = await run(input);
    if (recalcError) return;
    if (mode === 'example') exampleWorking = input;
    window.scrollTo({ top: 0, behavior: 'auto' });
  }

  function resetExample() {
    exampleWorking = null;
    answer = null;
    askValues = null;
    importConfirm = null;
    recalcError = '';
  }

  function switchMode(next) {
    sourceInput = null;
    sourceForm = null;
    importedFrom = '';
    resetExample();
    mode = next;
    answerError = '';
    serverError = '';
    view = 'form';
  }
</script>

<svelte:window onscroll={() => (scrolled = window.scrollY > 8)} />

<GlassBackdrop />

<!-- 계산 버튼과 오류 안내. 직접 입력은 입력 칸 아래, 예시 질문은 오른쪽 영수증 아래에 둡니다 -->
{#snippet submitBlock()}
  <!-- 진료 정보 단계의 주요 버튼은 '다음 단계'라 여기서는 테두리만 있는 버튼으로 둡니다 -->
  <button class="primary" class:quiet={mode === 'direct' && step < 2} type="button" onclick={submit} aria-busy={busy} disabled={busy} aria-describedby={answerError || serverError ? 'submit-error' : undefined}>
    {#if busy}<span class="spin" aria-hidden="true"></span>약관을 확인하고 있어요{:else}예상 보험금 계산하기{/if}
  </button>
  {#if answerError}<p class="note error" id="submit-error" role="alert">{answerError}</p>{/if}
  {#if serverError}
    <div class="note error" id="submit-error" role="alert">
      <p>{serverError}</p>
      <button type="button" class="link" onclick={submit}>다시 계산하기</button>
    </div>
  {/if}
  {#if answer && !busy}<button type="button" class="link back" onclick={() => showResult()}>지난 계산 결과 다시 보기</button>{/if}
  <p class="fine">금액은 약관과 규칙표로만 계산해요.</p>
{/snippet}

<div class="app" class:first={firstScreen} class:solo={view === 'form' && mode === 'direct'} data-view={view}>
  <header class="top" class:scrolled>
    <div class="logo">
      <svg width="40" height="40" viewBox="0 0 40 40" aria-hidden="true">
        <rect width="40" height="40" rx="11" fill="var(--point)" />
        <path d="M11.5 20.5l6 6 11.5-12" stroke="#fff" stroke-width="4" fill="none" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
      <span>실손Check</span>
      {#if devMode}<em class="devflag">개발 모드</em>{/if}
    </div>
    <nav aria-label="진행 단계">
      <ol class="steps" style="--now:{now}">
        <li class="fill" role="presentation" aria-hidden="true"></li>
        {#each STEP_NAMES as name, i (i)}
          {@const isDone = done[i] && !(i === 3 && !answer)}
          <li class="step" class:done={isDone} class:now={i === now} class:busy={i === 3 && busy}>
            <button type="button" aria-current={i === now ? 'step' : undefined} onclick={() => onRail(i)}>
              <span class="s-dot">
                {#if isDone && i !== now}
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
                {:else}{i + 1}{/if}
              </span>
              <span class="s-name">{name}</span>
              <!-- 끝난 단계와 계산 중일 때만 보이고, 읽기 프로그램에는 늘 들립니다 -->
              <span class="s-sub" class:show={isDone || (i === 3 && busy)}>{subs[i]}</span>
            </button>
          </li>
        {/each}
      </ol>
    </nav>
  </header>

  <main class="main">
    {#if loadError}
      <p class="note error">{loadError}</p>
    {:else if !meta}
      <p class="hint" aria-busy="true">화면을 준비하고 있어요…</p>
    {:else}
      <div class="stage">
        <section class="work">
          <!-- 입력: 한 번에 한 단계. 결과를 보는 동안에도 값을 지키려고 숨기기만 합니다. -->
          <div class="form" hidden={view !== 'form'}>
            <div class="tabs" role="tablist" aria-label="입력 방식">
              <button role="tab" aria-selected={mode === 'direct'} class:active={mode === 'direct'} onclick={() => switchMode('direct')}>직접 입력</button>
              <button role="tab" aria-selected={mode === 'example'} class:active={mode === 'example'} onclick={() => switchMode('example')}>예시 질문 불러오기</button>
            </div>

            {#if mode === 'example'}
              <div class="panel">
                <div class="q-head"><h1>예시 질문으로 계산해요</h1><p>정답 32문항의 입력을 그대로 보내요.</p></div>
                <div class="fields">
                  <label class="field">
                    <span>예시 질문 (정답 32문항)</span>
                    <select bind:value={exampleId} onchange={resetExample}>
                      {#each examples as ex (ex.item_id)}<option value={ex.item_id}>{ex.item_id} · {ex.question}</option>{/each}
                    </select>
                  </label>
                  {#if example}
                    <details>
                      <summary class="hint">이 예시의 입력 보기</summary>
                      <pre class="json">{JSON.stringify(example.input, null, 2)}</pre>
                    </details>
                  {/if}
                </div>
              </div>
            {/if}

            <div class="panel" hidden={mode !== 'direct'} bind:this={panelEl}>
              {#key step}
                <div class="q-head">
                  <h1>{HEADS[step][0]}</h1><p>{HEADS[step][1]}</p>
                </div>
              {/key}
              <div class="fields">
                <div hidden={step !== 0} class="cert">
                  <CertificateForm bind:this={certForm} {meta} {versions} {reloadKey} {needs} bind:info={certInfo} />
                  {#if version?.fetch_label}
                    <AgentPanel {meta} certificate={certInfo.certificate} label={version.fetch_label} ondone={onAgentDone} />
                  {:else if pick?.status === 'ok'}
                    <p class="applied">
                      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
                      {pickedVersion ? `${pickedVersion.version_label}판 ${pickedVersion.generation}세대 약관으로 계산해요` : '약관을 골랐어요'}
                    </p>
                    {#if agentRun && agentRun.doc_id === pick.doc_id}
                      {#if agentRun.stage === 'ready'}
                        <p class="note">{agentRun.version_label}판 약관을 가져와 등록했어요. 계산 규칙도 기존 판과 같아 금액까지 답해요.</p>
                      {:else}
                        <div class="note">
                          <p>{agentRun.version_label}판 약관을 가져와 등록했어요. 계산 규칙 {agentRun.failed_rules.length}줄을 자동으로 확정하지 못해 규칙 담당자가 확인할 때까지 금액은 보류합니다.</p>
                          <details><summary class="hint">확인 중인 규칙 줄</summary><ul>{#each agentRun.failed_rules as r (r)}<li><code>{r}</code></li>{/each}</ul></details>
                        </div>
                      {/if}
                    {/if}
                    {#if version.notice}<p class="note">{version.notice}</p>{/if}
                  {:else if pick}
                    <p class="note">{pickMessage(pick)}</p>
                  {/if}
                </div>
                <div hidden={step === 0}>
                  <VisitForm bind:this={visitForm} {meta} {generation} {needs} step={step === 2 ? 2 : 1} bind:draft />
                </div>
              </div>
            </div>

            {#if firstScreen && answer}
              <!-- 결과의 되묻기를 보고 증권을 고치러 온 경우: 여기서 바로 다시 계산합니다 -->
              <button class="primary redo" type="button" onclick={submit}>다시 계산하기</button>
            {/if}
            {#if mode === 'direct'}
              <div class="side" role="group" aria-label="예상 보험금 계산" hidden={firstScreen}>{@render submitBlock()}</div>
              <div class="w-nav">
                {#if firstScreen && answer}
                  <button type="button" class="link last" onclick={() => showResult()}>지난 계산 결과 다시 보기</button>
                {:else}
                  <button class="sec" type="button" disabled={step === 0} onclick={() => goStep(step - 1)}>
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 18l-6-6 6-6" /></svg>이전
                  </button>
                {/if}
                <span class="where" aria-live="polite">{step + 1} / 3 단계</span>
                <button class="sec next" type="button" class:quiet={firstScreen && answer} class:ghost={step === 2} onclick={() => goStep(step + 1)} tabindex={step === 2 ? -1 : undefined} aria-hidden={step === 2 ? 'true' : undefined}>
                  다음 단계<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>
                </button>
              </div>
            {/if}

            {#if devMode}
              <details class="dev">
                <summary>개발용 설정</summary>
                <label class="check">
                  <input type="checkbox" bind:checked={useLlm} disabled={!meta.llm_available} />
                  검색·LLM 답변 사용 {meta.llm_available ? '' : '(서버에 연결 전이라 쓸 수 없어요)'}
                </label>
                <p class="hint">끄면 OpenAI를 부르지 않고 규칙표 계산만으로 답해요(근거 검색·문장 생성 없음).</p>
              </details>
              {#if meta.llm_available && !useLlm}
                <p class="note">검색·LLM 답변이 꺼져 있어요. 규칙표 계산만으로 답해요.</p>
              {/if}
            {/if}
          </div>

          {#if view === 'result' && answer}
            {#key answer}
              <AnswerView
                bind:this={answerView}
                {answer}
                {meta}
                version={receiptVersion}
                current={lastInput?.visit ?? {}}
                bind:askValues
                {busy}
                {recalcError}
                {importConfirm}
                {source}
                example={mode === 'example' ? (example?.item_id ?? '') : ''}
                onrecalc={recalc}
                ongoto={onGoto}
                onconfirm={() => onGoto(importConfirm.code, importConfirm.patch, true)}
                oncancel={() => (importConfirm = null)}
              />
            {/key}
            <!-- 결과에서도 입력 단계와 같은 자리에서 앞 단계로 돌아갑니다 -->
            <div class="w-nav result-nav">
              <button class="sec" type="button" onclick={() => backToForm(mode === 'example' ? 0 : 2)}>
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 18l-6-6 6-6" /></svg>이전
              </button>
              <span></span><span></span>
            </div>
          {/if}
        </section>

        <!-- 직접 입력은 적은 값이 칸에 그대로 보여 영수증을 두지 않습니다. 예시 질문만 어떤 입력인지 영수증으로 보여 줍니다. -->
        {#if mode === 'example'}
          <aside class="side" hidden={view === 'result'} aria-label="진료비 영수증">
            <Receipt phase={busy ? 'loading' : 'draft'} visit={receiptVisit} version={receiptVersion} {meta} />
            {@render submitBlock()}
          </aside>
        {/if}
      </div>
    {/if}
    <p class="visually-hidden" aria-live="polite">{live}</p>
  </main>

  <footer class="foot">
    <p><b>KB손해보험 실손</b> 4·5세대 통원 치료를 약관과 금감원·복지부 기준으로 계산해요.</p>
    <div class="vers">{#each versions as v (v.doc_id)}<span>{v.version_label}판 · {v.generation}세대</span>{/each}</div>
  </footer>
</div>

<style>
  /* 배치만 적습니다. 색·입력 칸·버튼·제목·이동 줄은 app.css */
  .app { display: flex; flex-direction: column; min-height: 100vh; }

  /* ---------- 위: 진행 단계 ---------- */
  .top { position: sticky; top: 0; z-index: 15; height: var(--head-h); padding: 14px 24px 0 60px; display: flex; gap: 24px; transition: background-color 200ms; }
  .top.scrolled { background: color-mix(in srgb, var(--ground) 86%, transparent); backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px); }
  .logo { display: flex; align-items: center; align-self: flex-start; gap: 14px; height: 70px; padding-right: 48px; font-weight: 800; font-size: 27px; letter-spacing: -0.045em; position: relative; white-space: nowrap; }
  .logo::after { content: ''; position: absolute; right: 0; top: 22px; bottom: 22px; width: 1px; background: var(--gray); }
  .logo svg { flex: none; }
  .devflag { font-style: normal; font-size: 14px; font-weight: 600; color: var(--ink-3); border: 1px solid var(--line-2); border-radius: 6px; padding: 0 6px; letter-spacing: 0; }
  nav { flex: 1; min-width: 0; }
  .steps { --dot: 44px; list-style: none; margin: 0; padding: 0; position: relative; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); }
  /* 첫 점 가운데(12.5%)부터 마지막 점 가운데(87.5%)까지 */
  .steps::before, .fill { content: ''; position: absolute; left: 12.5%; top: calc(var(--dot) / 2); height: 1px; }
  .steps::before { width: 75%; background: var(--gray); }
  .fill { width: calc(25% * var(--now)); height: 2px; background: var(--point); transition: width 600ms var(--ease); }
  .step button { width: 100%; border: 0; background: none; padding: 0; display: grid; justify-items: center; cursor: pointer; border-radius: 12px; line-height: 1.3; }
  .s-dot { width: var(--dot); height: var(--dot); border-radius: 50%; display: grid; place-items: center; background: var(--solid); border: 1px solid var(--line-ctl); font-size: 21px; font-weight: 500; position: relative; z-index: 1; transition: background-color 250ms, border-color 250ms, color 250ms; }
  .s-name { font-size: 19px; font-weight: 500; letter-spacing: -0.03em; margin-top: 4px; }
  .s-sub { font-size: 14px; color: var(--ink-3); font-weight: 500; line-height: 1.25; white-space: nowrap; }
  .s-sub:not(.show) { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  .step button:hover .s-dot { background: var(--point-soft); }
  .step.done .s-dot { background: var(--point-soft); border-color: var(--point); color: var(--point-deep); }
  .step.now .s-dot, .step.now button:hover .s-dot { background: var(--point); border-color: var(--point); color: #fff; font-weight: 800; }
  .step.now .s-name { font-weight: 800; }
  .step.busy .s-dot::after { content: ''; position: absolute; inset: -5px; border-radius: 50%; border: 2px solid transparent; border-top-color: var(--point-deep); animation: spin 800ms linear infinite; }

  /* ---------- 가운데 한 열. 예시 질문만 작업 + 영수증 두 열 ---------- */
  .main { flex: 1; width: 100%; max-width: calc(var(--page) + var(--gutter) * 2); margin: 0 auto; padding: clamp(28px, 6vh, 68px) var(--gutter) 64px; min-width: 0; }
  .app[data-view='form'] .main { padding-top: 0; padding-bottom: 13px; } /* 입력 방식 탭이 머리 바로 아래에 붙습니다 */
  .stage { display: grid; grid-template-columns: minmax(0, 1fr) 340px; grid-template-areas: 'work side'; gap: 48px; align-items: start; }
  .app[data-view='result'] .stage, .app.solo .stage { grid-template-columns: minmax(0, 1fr); grid-template-areas: 'work'; }
  .work { grid-area: work; min-width: 0; }
  .side { grid-area: side; position: sticky; top: calc(var(--head-h) + 24px); margin-top: 24px; display: grid; gap: 16px; }
  .app.solo .side { position: static; margin: 0 0 36px; }

  /* 입력(한 번에 한 단계). 이동 줄은 화면 바닥 쪽 */
  .form { display: flex; flex-direction: column; }
  .panel { display: grid; gap: 36px; flex: none; margin-bottom: 44px; }
  .panel:global(.in-r) { animation: inR 360ms var(--ease) both; }
  .panel:global(.in-l) { animation: inL 360ms var(--ease) both; }
  @keyframes inR { from { opacity: 0; transform: translateX(24px); } to { opacity: 1; transform: none; } }
  @keyframes inL { from { opacity: 0; transform: translateX(-24px); } to { opacity: 1; transform: none; } }
  .fields { display: grid; gap: 24px; min-width: 0; }
  .cert { display: grid; gap: 20px; }
  .applied { display: inline-flex; gap: 8px; align-items: center; color: var(--point-deep); font-weight: 750; font-size: 17px; }
  /* 입력 단계: 이동 줄 바로 아래에 꼬리말이 오고 거기서 페이지가 끝납니다. 창이 높아 남는 높이는 이동 줄 위로 갑니다 */
  .app.solo .main { display: flex; flex-direction: column; }
  .app.solo .stage { flex: 1; width: 100%; align-items: stretch; }
  .app.solo .work { display: flex; flex-direction: column; }
  .app.solo .form { flex: 1; }
  /* 1단계는 남는 높이를 입력 칸 사이에 고르게 나눕니다(CertificateForm .block의 space-between) */
  .app.first .panel { flex: 1 0 auto; grid-template-rows: auto 1fr; }
  .app.first .cert { grid-template-rows: 1fr; }
  .app.first .form:not(:has(.redo)) .panel { margin-bottom: max(15px, (100vh - 960px) / 3); }
  .w-nav .ghost, .w-nav .sec:disabled { visibility: hidden; }
  .w-nav .last { text-align: left; }
  .result-nav { margin-top: 40px; }
  .redo { align-self: center; max-width: 360px; margin-bottom: 36px; }

  .tabs { display: flex; gap: 44px; border-bottom: 1px solid var(--line-2); margin-bottom: 28px; }
  .tabs button { background: none; border: 0; padding: 12px 0; position: relative; color: var(--ink-2); cursor: pointer; font-size: 22px; font-weight: 500; letter-spacing: -0.03em; }
  .tabs button::after { content: ''; position: absolute; left: 0; right: 0; bottom: -3px; height: 5px; border-radius: 3px; background: transparent; transition: background-color 150ms; }
  .tabs button:hover { color: var(--ink); }
  .tabs button:hover::after { background: var(--line-2); }
  .tabs button.active { color: var(--ink); font-weight: 800; }
  .tabs button.active::after { background: var(--point); }
  .dev { font-size: 14px; color: var(--ink-3); margin-top: 20px; }
  .dev[open] { display: grid; gap: 6px; }
  .json { font-size: 14px; background: var(--surface); border: 1px solid var(--line); padding: 14px; border-radius: var(--r-ctl); overflow: auto; max-height: 300px; }

  /* 계산 버튼 묶음 */
  .side .primary { max-width: 360px; justify-self: center; }
  .back { justify-self: center; }
  .fine { font-size: 15px; color: var(--ink-3); line-height: 1.55; text-align: center; }

  /* ---------- 맨 아래: 다루는 범위와 약관 판 ---------- */
  .foot { width: 100%; max-width: calc(var(--page) + var(--gutter) * 2); margin: 0 auto; padding: 0 var(--gutter) 36px; font-size: 15px; color: var(--ink-3); line-height: 1.55; display: flex; justify-content: space-between; align-items: baseline; gap: 10px 24px; flex-wrap: wrap; }
  .foot b { color: var(--ink-2); }
  .vers { display: flex; flex-wrap: wrap; gap: 4px 16px; }
  .vers span { font-weight: 600; color: var(--ink-2); }

  @media (max-width: 1199px) {
    .top { padding-left: var(--gutter); gap: 8px; }
    .logo { font-size: 23px; padding-right: 24px; }
    .stage { grid-template-columns: minmax(0, 1fr) 320px; gap: 32px; }
  }
  /* ---------- 900 이하: 한 열. 계산 버튼은 아래 고정 막대 ---------- */
  @media (max-width: 899px) {
    .stage { grid-template-columns: minmax(0, 1fr); grid-template-areas: 'work' 'side'; }
    .app[data-view='form'] .side { position: fixed; left: 0; right: 0; bottom: 0; top: auto; z-index: 20; background: color-mix(in srgb, var(--ground) 92%, transparent); backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px); border-top: 1px solid var(--line-2); padding: 10px var(--gutter) calc(14px + env(safe-area-inset-bottom)); gap: 8px; margin: 0; }
    .app[data-view='form'] .side .fine, .app[data-view='form'] .side .back { display: none; }
    .app[data-view='form'] .side .primary { max-width: none; }
    .app[data-view='form']:not(.first) .foot { padding-bottom: 120px; } /* 고정 막대에 가리지 않게 */
    .main { padding-bottom: 44px; }
  }
  @media (max-width: 640px) {
    .top { padding: 10px 6px 0 var(--gutter); gap: 0; }
    .logo { height: 34px; padding-right: 0; }
    .logo::after, .logo span, .devflag { display: none; }
    .logo svg { width: 34px; height: 34px; }
    .steps { --dot: 32px; }
    .s-dot { font-size: 16px; }
    .step.now .s-dot { font-size: 19px; }
    .s-dot svg { width: 16px; height: 16px; }
    .s-name { font-size: 14px; margin-top: 3px; }
    .s-sub.show { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
    .main { padding-top: 22px; }
    .tabs { gap: 28px; margin-bottom: 22px; }
    .tabs button { font-size: 18px; }
    .panel { gap: 26px; margin-bottom: 32px; }
    .app.first .form:not(:has(.redo)) .panel { margin-bottom: 11px; }
    .app[data-view='form'] .main { padding-bottom: 9px; }
  }
</style>
