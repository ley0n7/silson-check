<script>
  // 결과 자리의 되묻기 카드. 서버가 돌려준 되묻기만 보입니다(정책은 askPatch.js).
  // inline: 카드 안에서 고르거나 적고, '다시 계산하기' 한 번으로 함께 보냅니다. 고르기만으로는 API를 부르지 않습니다.
  // goto: 입력 단계의 그 칸으로 데려갑니다. 카드에 적어 둔 값도 함께 넘겨 잃지 않습니다.
  // info(ASK_IMPROVEMENT): 예/아니요에 따라 안내 문구만 바뀝니다. 금액은 다시 계산하지 않습니다(10/28 결정).
  import { tick, untrack } from 'svelte';
  import { shortName } from './api.js';
  import { askKind, buildPatch, initialValues, DATE_MIN, DATE_MAX } from './askPatch.js';

  // current: 이번 답변을 만든 visit. values: 카드에 적은 값(화면이 들고 있어 입력 단계를 다녀와도 그대로입니다).
  // confirm: 예시를 입력 칸으로 옮기기 전 덮어쓰기 확인({code}). example: 예시 질문 사본으로 계산 중이면 문항 번호.
  let {
    asks, meta, ok = false, current = {}, values = $bindable(null), busy = false, error = '', confirm = null, example = '',
    onsubmit = () => {}, ongoto = () => {}, onconfirm = () => {}, oncancel = () => {},
  } = $props();

  // 답변이 바뀌면 화면이 이 카드를 새로 그립니다. 그래서 처음 값만 읽으면 됩니다.
  if (!values) values = untrack(() => initialValues(current));

  const inline = $derived(asks.filter((a) => askKind(a.code) === 'inline'));
  const gotos = $derived(asks.filter((a) => askKind(a.code) === 'goto'));
  const infos = $derived(asks.filter((a) => askKind(a.code) === 'info'));
  const others = $derived(asks.filter((a) => askKind(a.code) === null));
  const codes = $derived(inline.map((a) => a.code));

  const FATIGUE = 'simple_fatigue';
  const CHOICES = $derived({
    ASK_VISIT_TYPE: ['visit_type', [['outpatient', '통원'], ['inpatient', '입원']]],
    ASK_CAUSE: ['cause', Object.entries(meta.cause).map(([k, v]) => [k, shortName(v)])],
    ASK_SEVERITY: ['severity', [['non_severe', '아니요 (비중증)'], ['severe', '예 (중증)']]],
    ASK_FACILITY_TYPE: ['facility_type', Object.entries(meta.facility).map(([k, v]) => [k, shortName(v)])],
    ASK_TREATMENT: ['treatment', Object.entries(meta.treatment).map(([k, v]) => [k, shortName(v)])],
    ASK_BILLING_CATEGORY: ['billing_category', [['nonbenefit', '비급여'], ['benefit', '급여']]],
  });
  const diseases = $derived(Object.entries(meta.disease).filter(([k]) => k !== FATIGUE));

  let errors = $state({});
  let formError = $state('');
  let root = $state(null);
  let formEl = $state(null);

  const IMPROVEMENT_TEXT = {
    yes: '확인받았다면 약관상 위 금액으로 이어서 보상받을 수 있어요. 청구할 때 병원 기록(진료기록·소견서)으로 개선이 확인되게 해 두세요.',
    no: '약관은 10회를 넘긴 뒤에는 증상이 나아진 것이 확인된 경우에만 10회 단위로 이어서 보상해요. 병원에 증상 개선 여부를 확인해 달라고 해 보세요. 확인되지 않으면 위 금액을 받지 못할 수 있어요.',
  };
  let improvement = $state(null);

  function onCost(e) {
    const n = e.currentTarget.value.replace(/[^\d]/g, '');
    values.cost = n ? Number(n).toLocaleString('ko-KR') : '';
    e.currentTarget.value = values.cost;
  }

  function togglePart(code) {
    values.body_parts = values.body_parts.includes(code) ? values.body_parts.filter((p) => p !== code) : [...values.body_parts, code];
  }

  async function submit(e) {
    e?.preventDefault();
    if (busy) return;
    const res = buildPatch(codes, values, current);
    errors = res.errors;
    const bad = codes.find((c) => res.errors[c]);
    if (bad) {
      formError = '';
      await tick();
      root?.querySelector(`[data-ask-code="${bad}"] [aria-invalid="true"]`)?.focus();
      return;
    }
    if (!Object.keys(res.patch).length) {
      formError = '새로 입력한 값이 없어요. 위 질문에 답한 뒤 다시 계산해 주세요.';
      return;
    }
    formError = '';
    onsubmit(res.patch);
  }

  // 입력 단계로 갈 때 카드에 적은 값 가운데 올바른 것만 함께 넘깁니다.
  function go(code) {
    ongoto(code, buildPatch(codes, values, current).patch);
  }

  // 오류가 나면 그 알림으로 포커스를 옮겨 화면 읽기 프로그램이 바로 읽게 합니다.
  function focusSelf(node) {
    node.focus();
  }
</script>

<section class="asks box" aria-labelledby="h-asks" bind:this={root}>
  <h2 id="h-asks">{ok ? '알려 주시면 더 정확해져요' : '이것만 알려 주세요'}</h2>

  {#if inline.length}
    <form class="ask-form" novalidate onsubmit={submit} bind:this={formEl} aria-busy={busy}>
      <fieldset class="group" disabled={busy}>
        <legend class="visually-hidden">결과에서 바로 답하기</legend>
        {#each inline as a (a.code)}
          <fieldset class="card" data-ask-code={a.code}>
            <legend class="ask-q">{a.text}</legend>
            <div class="card-body">
              {#if CHOICES[a.code]}
                {@const [field, opts] = CHOICES[a.code]}
                <div class="pills">
                  {#each opts as [value, label] (value)}
                    <label class="pill choice" class:on={values[field] === value}>
                      <input type="radio" name={a.code} {value} bind:group={values[field]} />{label}
                    </label>
                  {/each}
                </div>
              {:else if a.code === 'ASK_VISIT_DATE'}
                <label class="field">
                  <span>진료일</span>
                  <input type="date" min={DATE_MIN} max={DATE_MAX} bind:value={values.visit_date}
                    aria-invalid={errors[a.code] ? 'true' : undefined} aria-describedby={errors[a.code] ? `err-${a.code}` : undefined} />
                </label>
              {:else if a.code === 'ASK_COST'}
                <label class="field">
                  <span>낸 진료비</span>
                  <span class="won-in">
                    <input type="text" inputmode="numeric" autocomplete="off" value={values.cost} oninput={onCost} placeholder="0"
                      aria-invalid={errors[a.code] ? 'true' : undefined} aria-describedby={errors[a.code] ? `err-${a.code}` : undefined} />
                    <span aria-hidden="true">원</span>
                  </span>
                </label>
              {:else if a.code === 'ASK_BODY_PART'}
                <div class="pills" role="group" aria-label="치료 부위(여러 개 고를 수 있어요)">
                  {#each Object.entries(meta.body_part) as [k, v] (k)}
                    <button type="button" class="pill" aria-pressed={values.body_parts.includes(k)} onclick={() => togglePart(k)}>{shortName(v)}</button>
                  {/each}
                </div>
              {:else if a.code === 'ASK_DISEASE'}
                <div class="two">
                  <label class="field">
                    <span>진단받은 질환</span>
                    <select bind:value={values.disease}>
                      <option value={null}>모름 / 목록에 없음</option>
                      {#each diseases as [k, v] (k)}<option value={k}>{shortName(v)}</option>{/each}
                    </select>
                  </label>
                  <label class="field">
                    <span>질환명<em class="opt">자유롭게</em></span>
                    <input type="text" bind:value={values.disease_text} placeholder="예: 석회성 건염" maxlength="120"
                      aria-invalid={errors[a.code] ? 'true' : undefined} aria-describedby={errors[a.code] ? `err-${a.code}` : undefined} />
                  </label>
                </div>
              {/if}
              {#if errors[a.code]}<p class="ask-err" id="err-{a.code}">{errors[a.code]}</p>{/if}
            </div>
          </fieldset>
        {/each}
        {#if formError}<p class="ask-err" role="alert">{formError}</p>{/if}
        <button type="submit" class="primary recalc" aria-busy={busy}>
          {#if busy}<span class="spin" aria-hidden="true"></span>다시 계산하고 있어요{:else}다시 계산하기{/if}
        </button>
      </fieldset>
    </form>
    {#if error}
      <div class="note error" role="alert" tabindex="-1" use:focusSelf>
        <p>{error}</p>
        <p class="hint">적어 둔 값은 그대로 있어요.</p>
        <button type="button" class="link" onclick={() => formEl?.requestSubmit()} disabled={busy}>다시 시도</button>
      </div>
    {/if}
    <p class="r-foot">
      {example ? `예시 ${example}의 사본으로 다시 계산해요. 직접 입력 칸은 바뀌지 않아요.` : "고른 값은 '다시 계산하기'를 눌러야 반영돼요. 입력 칸에도 같이 남아요."}
    </p>
  {/if}

  {#if gotos.length}
    {#if inline.length}<h3 class="sub">입력 단계에서 알려 주세요</h3>{/if}
    {#each gotos as a (a.code)}
      <div class="ask" data-ask-code={a.code}>
        <p>{a.text}</p>
        {#if confirm?.code === a.code}
          <div class="confirm" role="group" aria-labelledby="confirm-{a.code}">
            <p id="confirm-{a.code}">직접 입력 칸에 적어 둔 값이 있어요. 예시 {example}의 값으로 바꾸고 입력 단계로 갈까요?</p>
            <div class="pills">
              <button type="button" class="pill" use:focusSelf onclick={onconfirm}>바꾸고 이동하기</button>
              <button type="button" class="pill" onclick={oncancel}>취소</button>
            </div>
          </div>
        {:else}
          <button type="button" class="sec small go" onclick={() => go(a.code)} disabled={busy}>입력하러 가기 <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button>
        {/if}
      </div>
    {/each}
  {/if}

  {#each infos as a (a.code)}
    <div class="ask" data-ask-code={a.code}>
      <p>{a.text}</p>
      <div class="pills">
        <button type="button" class="pill" aria-pressed={improvement === 'yes'} onclick={() => (improvement = 'yes')}>예, 확인받았어요</button>
        <button type="button" class="pill" aria-pressed={improvement === 'no'} onclick={() => (improvement = 'no')}>아니요 / 모르겠어요</button>
      </div>
      {#if improvement}<p class="ask-result" aria-live="polite">{IMPROVEMENT_TEXT[improvement]}</p>{/if}
    </div>
  {/each}

  {#each others as a (a.code)}
    <div class="ask" data-ask-code={a.code}><p>{a.text}</p></div>
  {/each}
</section>

<style>
  .asks { padding: 28px 30px 30px; display: grid; gap: 16px; }
  .asks h2 { font-size: 26px; font-weight: 800; letter-spacing: -0.04em; line-height: 1.35; }
  .sub { font-size: 19px; font-weight: 800; letter-spacing: -0.03em; padding-top: 8px; }
  .ask-form, .group { display: grid; gap: 0; }
  .group { border: 0; padding: 0; margin: 0; min-width: 0; }
  .card { border: 0; border-top: 1px solid var(--line); margin: 0; padding: 20px 0 22px; min-width: 0; }
  .ask-q { float: left; width: 100%; padding: 0; margin-bottom: 14px; font-size: 18px; font-weight: 700; }
  .card-body { clear: both; display: grid; gap: 10px; }
  .card :global(.field) { max-width: 420px; }
  .two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }
  .two :global(.field) { max-width: none; }
  .choice { display: inline-flex; align-items: center; position: relative; }
  .choice input { position: absolute; opacity: 0; width: 1px; height: 1px; margin: 0; }
  .choice:has(input:focus-visible) { outline: 3px solid var(--point-deep); outline-offset: 3px; }
  .ask-err { color: var(--danger); font-size: 16px; font-weight: 650; }
  .recalc { max-width: 320px; justify-self: start; margin-top: 8px; }
  .group:disabled .choice, .group:disabled .pill { cursor: progress; }
  .note.error { display: grid; gap: 4px; justify-items: start; }
  .ask { display: grid; gap: 12px; padding-top: 18px; border-top: 1px solid var(--line); }
  .ask > p { font-size: 18px; font-weight: 700; }
  .ask > .ask-result { font-size: 17px; font-weight: 500; }
  .confirm { background: var(--point-soft); border-radius: var(--r-ctl); padding: 16px 18px; display: grid; gap: 12px; }
  .r-foot { font-size: 15px; color: var(--ink-3); line-height: 1.6; }

  @media (max-width: 640px) {
    .asks { padding: 22px 18px; }
    .asks h2 { font-size: 22px; }
    .two { grid-template-columns: minmax(0, 1fr); }
    .recalc { max-width: none; }
  }
</style>
