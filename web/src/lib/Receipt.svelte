<script>
  // 오른쪽 진료비 영수증. 예시 질문 탭에서 그 예시의 입력을 보여 줍니다. 결과의 계산 내역은 CalcSummary가 맡습니다.
  import { won, shortName } from './api.js';

  // phase: draft | loading. visit: 지금까지 적은 진료 정보(진료일·치료·부위·진료비). version: 판 목록의 한 줄.
  let { phase = 'draft', visit = null, version = null, meta } = $props();

  const num = (n) => Number(n).toLocaleString('ko-KR');
  const treat = $derived(visit?.treatment ? shortName(meta.treatment[visit.treatment]) : '');
  const parts = $derived((visit?.parts ?? []).map((p) => shortName(meta.body_part[p])).join(', '));
</script>

{#snippet muted(t)}<span class="muted">{t}</span>{/snippet}

<article class="paper box">
  <p class="p-mini">
    <span>{version ? `${version.version_label}판 · ${version.generation}세대` : '약관 미선택'}</span>
    <span>{phase === 'loading' ? '계산하는 중' : `낸 진료비 ${visit?.cost ? won(visit.cost) : '—'}`}</span>
  </p>
  <header class="pp-head">
    <small>실손Check</small>
    <h2>진료비 영수증</h2>
    {#if phase === 'loading'}<span class="p-tag busy">약관 확인 중</span>{/if}
  </header>
  <hr class="p-cut" />
  <div class="p-sec">
    <dl class="p-rows">
      <div class="p-row"><dt>적용 약관</dt><dd>{#if version}{version.version_label}판 · {version.generation}세대{:else}{@render muted('고르는 중')}{/if}</dd></div>
    </dl>
  </div>
  <hr class="p-cut" />
  <div class="p-sec">
    <dl class="p-rows">
      <div class="p-row"><dt>진료일</dt><dd>{#if visit?.visitDate}<span class="fig">{visit.visitDate}</span>{:else}{@render muted('모름')}{/if}</dd></div>
      <div class="p-row"><dt>받은 치료</dt><dd>{#if treat}{treat}{:else}{@render muted('모름')}{/if}</dd></div>
      <div class="p-row"><dt>치료 부위</dt><dd>{#if parts}{parts}{:else}{@render muted('모름')}{/if}</dd></div>
      <div class="p-row money"><dt>낸 진료비</dt><dd>{#if visit?.cost}<span class="fig">{num(visit.cost)}</span>원{:else}{@render muted('—')}{/if}</dd></div>
    </dl>
  </div>
  <hr class="p-cut" />
  <div class="p-sec">
    <dl class="p-rows">
      <div class="p-row money"><dt>공제금액</dt><dd>{#if phase === 'loading'}<span class="p-skel"></span>{:else}{@render muted('계산 전')}{/if}</dd></div>
      <div class="p-row"><dt>계산식</dt><dd>{#if phase === 'loading'}<span class="p-skel" style="width:120px"></span>{:else}{@render muted('계산 전')}{/if}</dd></div>
    </dl>
  </div>
</article>

<style>
  .paper { width: 100%; padding: 24px 24px 22px; font-variant-numeric: tabular-nums; }
  .pp-head { display: grid; gap: 2px; }
  .pp-head small { font-size: 15px; color: var(--ink-3); font-weight: 600; }
  .pp-head h2 { font-size: 23px; font-weight: 800; letter-spacing: -0.04em; line-height: 1.35; }
  .p-tag { justify-self: start; margin-top: 8px; font-size: 15px; font-weight: 700; padding: 2px 12px; border-radius: var(--r-pill); background: var(--point-soft); color: var(--point-deep); }
  .p-cut { border: 0; border-top: 1px solid var(--line-2); margin: 14px 0; }
  .p-rows { margin: 0; display: grid; gap: 8px; }
  .p-row { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; font-size: 16px; }
  .p-row dt { color: var(--ink-3); flex: none; }
  .p-row dd { margin: 0; text-align: right; font-weight: 650; }
  .p-row.money dt { color: var(--ink); font-weight: 700; }
  .fig { white-space: nowrap; }
  .muted { color: var(--ink-3); font-weight: 500; }
  .p-skel { display: inline-block; height: 1em; width: 84px; border-radius: 4px; background: var(--line); vertical-align: middle; animation: pulse 1.1s ease-in-out infinite; }
  @keyframes pulse { 50% { opacity: 0.45; } }
  .p-mini { display: none; }

  /* 좁은 화면 입력 중: 영수증은 아래 고정 막대의 한 줄 */
  @media (max-width: 899px) {
    :global(.app[data-view='form']) .paper { background: none; border: 0; padding: 0; }
    :global(.app[data-view='form']) .paper > :not(.p-mini) { display: none; }
    :global(.app[data-view='form']) .p-mini { display: flex; justify-content: space-between; gap: 10px; font-size: 16px; font-weight: 700; }
    :global(.app[data-view='form']) .p-mini span:first-child { color: var(--ink-3); font-weight: 600; }
  }
</style>
