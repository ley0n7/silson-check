<script>
  // 결과 자리: 예상 보험금(제목) → 계산 내역 | 계산 방식(CalcSummary) → 되묻기 → 근거와 주의할 점(3층).
  // 문구·근거 요약은 서버(app/core.py answer_view)가 정한 그대로 그립니다. 금액을 화면에서 만들지 않습니다.
  import { onMount, tick } from 'svelte';
  import { layerBlocks } from './layerLines.js';
  import AskCards from './AskCards.svelte';
  import CalcSummary from './CalcSummary.svelte';
  import { won } from './api.js';

  // 되묻기는 AskCards가 맡습니다. current: 이번 답변을 만든 visit. askValues: 카드에 적은 값(화면이 들고 있습니다).
  // busy·recalcError: 결과 자리에서 다시 계산 중·실패. source: 예시 질문 입력으로 계산했으면 그 안내.
  // onrecalc(patch): 카드 값으로 다시 계산. ongoto(code, patch): 입력 단계의 그 칸으로 이동.
  // version: 답변에 적용한 판(판 목록의 한 줄).
  let {
    answer, meta, version = null, current = {}, askValues = $bindable(null), busy = false, recalcError = '', importConfirm = null,
    source = '', example = '', onrecalc = () => {}, ongoto = () => {}, onconfirm = () => {}, oncancel = () => {},
  } = $props();

  const MARK = { policy_amount: '①', public_caution: '②', unknown: '③' };
  const ok = $derived(answer.amount_krw !== null && answer.amount_krw !== undefined);
  const layerDesc = (k) => (meta.answer_layer?.[k] ?? '').split(': ')[1] ?? '';
  let opened = $state({}); // 펼친 원문(근거 id → true)
  $effect(() => {
    void answer; // 새 답변이 오면 지난 선택을 지웁니다
    opened = {};
  });

  const reduced = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let root = $state(null);
  let verdictEl = $state(null);
  let lit = $state('');

  onMount(() => {
    verdictEl?.focus({ preventScroll: true });
  });

  // 원문에서 핵심 문장을 찾아 [앞, 찾은 곳, 뒤]로. 띄어쓰기가 달라도 찾도록 공백을 느슨하게 맞춥니다.
  function marked(full, quote) {
    if (!quote) return [full, '', ''];
    const words = quote.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    const m = words.length ? full.match(new RegExp(words.join('\\s*'), 'u')) : null;
    return m ? [full.slice(0, m.index), m[0], full.slice(m.index + m[0].length)] : [full, '', ''];
  }

  async function toggle(id) {
    opened = { ...opened, [id]: !opened[id] };
    if (!opened[id]) return;
    await tick();
    setTimeout(() => root?.querySelector(`#f-${id} mark`)?.scrollIntoView({ block: 'nearest', behavior: reduced() ? 'auto' : 'smooth' }), 380);
  }

  // 영수증의 '원문 ›': 그 근거로 데려가 원문을 펼칩니다. j < 0이면 층 머리로.
  export async function openCite(layer, j) {
    const id = `${layer}-${j}`;
    const el = root?.querySelector(j < 0 ? `#L-${layer}` : `#cite-${id}`);
    if (!el) return;
    el.scrollIntoView({ behavior: reduced() ? 'auto' : 'smooth', block: j < 0 ? 'start' : 'center' });
    if (j < 0) return;
    lit = id;
    setTimeout(() => (lit = ''), 1400);
    if (!opened[id]) toggle(id);
  }
</script>

<div class="result" bind:this={root} aria-busy={busy}>
  <div class="verdict" role="group" tabindex="-1" aria-label="예상 보험금" bind:this={verdictEl}>
    <div class="q-head head">
      <h1>예상 보험금</h1>
      <p class="amount num" class:off={!ok}>{ok ? won(answer.amount_krw) : answer.amount_status === 'needs_input' ? '계산 보류' : '계산하지 않음'}</p>
    </div>
    <CalcSummary {answer} {meta} {version} visit={current} />
  </div>

  {#if answer.notice}<p class="note">{answer.notice}</p>{/if}

  {#if source}<p class="note source">{source}</p>{/if}

  {#if answer.asks?.length}
    <AskCards asks={answer.asks} {meta} {ok} {current} bind:values={askValues} {busy} error={recalcError} confirm={importConfirm} {example}
      onsubmit={onrecalc} {ongoto} {onconfirm} {oncancel} />
  {:else if answer.ask_back_text}
    <p class="note">더 알려 주세요: {answer.ask_back_text}</p>
  {/if}

  <section class="evidence box" aria-labelledby="h-ev">
    <div class="e-head"><h2 id="h-ev">근거와 주의할 점</h2></div>
    {#each answer.layers as l (l.layer)}
      <section class="layer {l.layer}" id="L-{l.layer}" aria-labelledby="h-{l.layer}">
        <div class="l-head"><span class="m" aria-hidden="true">{MARK[l.layer]}</span><h3 id="h-{l.layer}">{l.title}</h3><span>{layerDesc(l.layer)}</span></div>
        <!-- 본문: 서버 줄('
')을 묶음으로. 이름표·본문은 서버 문장을 그대로 나눈 것이라 이어 붙이면 원문과 같습니다 -->
        <div class="l-text">
          <!-- ①은 아래 근거 원문 박스와 겹치는 단순 출처 안내 문장('이 내용은 약관 제3조…에서 규정하고 있습니다')만 숨깁니다 -->
          {#each layerBlocks(l.text, { dropSourceNotes: l.layer === 'policy_amount' }).filter((b) => b.lines.some((x) => !x.hidden)) as blk, bi (bi)}
            <div class="blk {blk.kind}">
              {#each blk.lines.filter((x) => !x.hidden) as ln, li (li)}
                <p class="ln {ln.kind}">{#if ln.label}<b class="lb">{ln.label}</b>{/if}<span class="bd">{ln.body}</span></p>
              {/each}
            </div>
          {/each}
        </div>
        {#if l.citations.length}
          <ul class="cites" aria-label="{l.title} 근거">
            {#each l.citations as c, j (j)}
              {@const id = `${l.layer}-${j}`}
              <li class="cite" class:hl={lit === id} id="cite-{id}">
                {#if c.snippet || c.quote}<blockquote class="q"><span>{c.snippet || c.quote}</span></blockquote>{/if}
                <div class="srcs">
                  <span>{c.title}</span>
                  {#if c.page_label}<span>{c.page_label}</span>{/if}
                  {#if c.article}<span>{c.article}</span>{/if}
                </div>
                {#if c.full_text}
                  {@const [pre, hit, post] = marked(c.full_text, c.quote || c.snippet)}
                  <button type="button" class="toggle" aria-expanded={!!opened[id]} aria-controls="f-{id}" onclick={() => toggle(id)}>
                    <span>{opened[id] ? '원문 접기' : '원문 펼치기'}</span>
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
                  </button>
                  <div class="fold" class:open={opened[id]} id="f-{id}">
                    <div>
                      {#if c.chunk_article}<p class="r-foot" style="margin-top:4px">{c.chunk_article}</p>{/if}
                      <pre>{pre}{#if hit}<mark>{hit}</mark>{/if}{post}</pre>
                    </div>
                  </div>
                {:else}
                  <p class="r-foot">이 문서의 원문 조각은 아직 없어요.</p>
                {/if}
              </li>
            {/each}
          </ul>
        {/if}
      </section>
    {/each}
  </section>

  {#if answer.searched}
    <details class="searched">
      <summary>찾아본 자료 {answer.searched.titles.length}개</summary>
      {#if answer.searched.reference_date}
        <p>진료일 {answer.searched.reference_date} 기준으로 그날 적용되는 자료만 찾았어요.</p>
      {/if}
      <ul>
        {#each answer.searched.titles as t, i (i)}<li>{t}</li>{/each}
      </ul>
    </details>
  {/if}

  <p class="r-foot">{ok ? '' : `${answer.disclaimer} `}{answer.used_llm ? '' : '검색·LLM 답변이 꺼져 있어 규칙표 계산만으로 답했어요.'}</p>
</div>

<style>
  .result { display: grid; gap: 28px; }
  .verdict { display: grid; gap: 28px; }
  .verdict:focus { outline: none; }
  /* 결론: 다른 단계의 제목과 같은 크기로 왼쪽에 이름, 오른쪽에 금액 */
  .head { display: flex; justify-content: space-between; align-items: baseline; gap: 4px 24px; flex-wrap: wrap; padding-bottom: 18px; border-bottom: 1px solid var(--line-2); position: relative; }
  .head::after { content: ''; position: absolute; left: 0; bottom: -3px; width: 100px; height: 5px; border-radius: 3px; background: var(--point); }
  .head .amount { margin: 0; font-size: var(--fs-title); font-weight: 800; letter-spacing: -0.045em; line-height: 1.25; }
  .head .amount.off { font-size: clamp(22px, 2.8vw, 36px); color: var(--ink-3); }

  .evidence { overflow: hidden; }
  .e-head { padding: 26px 30px 0; }
  .e-head h2 { font-size: 26px; font-weight: 800; letter-spacing: -0.04em; line-height: 1.35; }
  .layer { padding: 24px 30px 30px; display: grid; gap: 14px; scroll-margin-top: calc(var(--head-h) + 16px); }
  .layer + .layer { border-top: 1px solid var(--line-2); }
  /* 주의할 점은 면을 깔아 약관 금액과 구분합니다 */
  .layer.public_caution { background: color-mix(in srgb, var(--point-soft) 60%, transparent); }
  .l-head { display: flex; gap: 10px; align-items: baseline; flex-wrap: wrap; }
  .l-head .m { font-size: 21px; font-weight: 800; color: var(--point-deep); }
  .l-head h3 { font-size: 21px; font-weight: 800; letter-spacing: -0.035em; }
  .l-head span:not(.m) { font-size: 16px; color: var(--ink-3); }
  /* 층 본문: 묶음 사이 14px, 묶음 안 줄 사이 6px. 이름표는 서버 머리말 그대로 */
  .l-text { display: grid; gap: 14px; font-size: 17px; line-height: 1.7; }
  .blk { display: grid; gap: 6px; }
  .ln { margin: 0; white-space: pre-line; }
  .ln.blank { display: none; }
  .lb { font-weight: 800; color: var(--point-deep); }
  /* 소제목처럼 이름표를 위에 두는 줄 */
  .ln:is(.excluded, .formula, .counter, .basis, .finding, .codebook, .rule, .quote) .lb { display: block; font-size: 16px; margin-bottom: 2px; }
  .ln.lead .bd { font-size: 19px; font-weight: 800; letter-spacing: -0.02em; }
  .ln.excluded .bd { font-weight: 700; }
  .ln.conditional { font-weight: 700; }
  /* 계산식: 위 '계산 방식'의 식과 같은 면 */
  .ln.formula .bd { display: inline-block; font-size: 17px; font-weight: 600; font-variant-numeric: tabular-nums; background: var(--point-soft); padding: 6px 14px; border-radius: 8px; }
  /* 적용 진료일·횟수 산정 기간·출처: 조금 작게 */
  .ln:is(.context, .period, .source) { font-size: 16px; color: var(--ink-2); }
  .ln:is(.context, .period, .source) .lb { color: var(--ink); font-weight: 700; }
  /* 공식 근거 원문·일반 기준: 원문 인용이라 들여쓰기와 연한 글자 */
  .ln:is(.quote, .rule) .bd { display: block; padding-left: 14px; border-left: 2px solid var(--line-2); color: var(--ink-2); font-size: 16px; }
  /* 확인 질문: 포인트 색의 얇은 막대 */
  .ln.question { font-weight: 650; padding-left: 12px; border-left: 3px solid var(--point); }
  /* 근거 묶음 사이에만 얇은 구분선 */
  .blk + .blk.source { padding-top: 14px; border-top: 1px solid var(--line); }
  .cites { list-style: none; margin: 6px 0 0; padding: 0; display: grid; gap: 12px; }
  .cite { border: 1px solid var(--line-2); border-radius: var(--r-ctl); padding: 18px 20px; background: var(--solid); display: grid; gap: 10px; scroll-margin-top: calc(var(--head-h) + 16px); transition: box-shadow 300ms; }
  .cite.hl { box-shadow: var(--ring); }
  .q { margin: 0; font-size: 17px; line-height: 1.7; }
  .q span { background: linear-gradient(transparent 62%, var(--mark) 62%); }
  .srcs { display: flex; flex-wrap: wrap; gap: 6px; }
  .srcs span { background: var(--soft); border-radius: 8px; padding: 3px 11px; font-size: 15px; font-weight: 600; color: var(--ink-2); }
  .toggle { justify-self: start; border: 0; background: none; padding: 0; font-weight: 750; font-size: 16px; color: var(--point-deep); cursor: pointer; display: inline-flex; gap: 6px; align-items: center; }
  .toggle:hover { color: var(--ink); text-decoration: underline; text-underline-offset: 4px; }
  .toggle svg { transition: transform 240ms var(--ease); }
  .toggle[aria-expanded='true'] svg { transform: rotate(180deg); }
  .fold { display: grid; grid-template-rows: 0fr; transition: grid-template-rows 360ms var(--ease); }
  .fold.open { grid-template-rows: 1fr; }
  .fold > div { overflow: hidden; }
  .fold pre { white-space: pre-wrap; font-family: var(--font); font-size: 16px; line-height: 1.8; color: var(--ink-2); margin: 4px 0 0; padding: 16px 18px; background: var(--soft); border-radius: var(--r-ctl); max-height: 360px; overflow: auto; }
  mark { background: var(--mark); color: var(--ink); border-radius: 3px; padding: 1px 2px; }
  .searched { font-size: 16px; color: var(--ink-3); }
  .searched[open] { display: grid; gap: 6px; }
  .searched ul { margin: 0; padding-left: 18px; }
  .r-foot { font-size: 15px; color: var(--ink-3); line-height: 1.6; }

  @media (max-width: 640px) {
    .layer, .e-head { padding-left: 18px; padding-right: 18px; }
    .e-head h2 { font-size: 22px; }
    .cite { padding: 16px; }
  }
</style>
