<script>
  // 결과 맨 위 두 상자: 계산 내역(무엇을 얼마로) | 계산 방식(식과 읽는 법).
  // 금액·식은 서버 답(breakdown) 그대로입니다. 화면은 '원'을 붙이고 날짜 모양만 바꿉니다.
  import { won, shortName } from './api.js';

  // visit: 이번 답변을 만든 진료 정보(UserInput.visit). version: 판 목록의 한 줄(없으면 null).
  let { answer, meta, visit = {}, version = null } = $props();

  const b = $derived(answer.breakdown ?? null);
  const ok = $derived(answer.amount_krw !== null && answer.amount_krw !== undefined);
  const needsInput = $derived(answer.amount_status === 'needs_input');
  const askCount = $derived(answer.asks?.length ?? 0);
  const none = $derived(needsInput ? '계산 보류' : '계산하지 않음');
  const items = $derived(visit.items ?? []);
  const treat = $derived(
    [...new Set([visit.treatment, ...items.map((i) => i.treatment)].filter(Boolean))].map((t) => shortName(meta.treatment[t])).join(', '),
  );
  const parts = $derived((visit.body_parts ?? []).map((p) => shortName(meta.body_part[p])).join(', '));
  const rows = $derived([
    ['보험 상품', version?.product_name ?? '적용할 약관 없음'],
    ...(version ? [['적용 약관', `${version.version_label}판 · ${version.generation}세대`]] : []),
    ...(b?.coverage ? [['담보', b.coverage]] : []),
    ['진료일', visit.visit_date ? visit.visit_date.replaceAll('-', '.') : '모름'],
    ['받은 치료', treat || '모름'],
    ['치료 부위', parts || '모름'],
  ]);
  const formula = $derived(b?.formula?.replace(/\d{1,3}(?:,\d{3})*/g, '$&원').replaceAll(' - ', ' − ') ?? '');
  // 공제 설명은 식의 'max(정액, 비율 금액)'에서 읽습니다. 묶음이 여럿이면 한 문장으로 말할 수 없어 뺍니다.
  const deductibleNote = $derived.by(() => {
    const m = [...(b?.formula ?? '').matchAll(/- max\(([\d,]+), ([\d,]+)\)/g)];
    if (m.length !== 1) return '';
    const [, x, y] = m[0];
    return x === y ? `공제 금액은 약관에 따라 ${x}원을 적용해요.` : `공제 금액은 약관에 따라 ${x}원과 ${y}원 중 큰 금액을 적용해요.`;
  });
  const notes = $derived(
    ok
      ? [
          deductibleNote,
          b?.cap_cut_krw ? `한도를 넘는 ${won(b.cap_cut_krw)}은 빼고 계산해요.` : '',
          b ? '' : "공제 금액과 계산식은 아래 '① 약관상 예상 금액'에서 확인할 수 있어요.",
          '계산 결과는 약관 기준의 예상 보험금이에요.',
          '실제 지급액은 보험사 심사 결과에 따라 달라질 수 있어요.',
          askCount ? `정보 ${askCount}개를 더 알려 주시면 다시 계산해요.` : '',
        ].filter(Boolean)
      : needsInput
        ? [askCount ? `필요한 정보 ${askCount}개가 비어 있어 계산하지 않았어요.` : '필요한 정보가 비어 있어 계산하지 않았어요.', '아래 질문에 답하면 금액을 계산할 수 있어요.']
        : ["이유와 약관 조항은 아래 '① 약관상 예상 금액'에서 확인할 수 있어요."],
  );
</script>

<div class="sum">
  <section class="box" aria-labelledby="h-calc">
    <h2 id="h-calc">계산 내역</h2>
    <dl class="info">
      {#each rows as [k, v] (k)}<div><dt>{k}</dt><dd>{v}</dd></div>{/each}
    </dl>
    <dl class="money num">
      {#if ok && b}
        <div><dt>낸 진료비</dt><dd>{won(b.cost_krw)}</dd></div>
        <div><dt>공제 금액</dt><dd>{won(b.deductible_krw)}</dd></div>
        {#if b.cap_cut_krw > 0}<div><dt>한도 초과 금액</dt><dd>{won(b.cap_cut_krw)}</dd></div>{/if}
      {:else}
        <div><dt>낸 진료비</dt><dd>{items.length ? '치료별로 입력' : visit.cost_krw ? won(visit.cost_krw) : '모름'}</dd></div>
        <div><dt>공제 금액</dt><dd>{ok ? '아래 ①에서 확인' : none}</dd></div>
      {/if}
      <div class="total" class:off={!ok}><dt>예상 보험금</dt><dd>{ok ? won(answer.amount_krw) : none}</dd></div>
    </dl>
  </section>

  <section class="box" aria-labelledby="h-how">
    <h2 id="h-how">계산 방식</h2>
    <div class="formula num">
      {#if ok && b}<p>{formula}</p><p>= <b>{won(answer.amount_krw)}</b></p>
      {:else if ok}<p>같은 날 받은 치료를 함께 계산했어요.</p><p>= <b>{won(answer.amount_krw)}</b></p>
      {:else}<p><b>{answer.status_text}</b></p>{/if}
    </div>
    <ul>{#each notes as n (n)}<li>{n}</li>{/each}</ul>
  </section>
</div>

<style>
  .sum { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: 20px; }
  .sum .box { padding: 26px 28px 28px; min-width: 0; }
  h2 { font-size: 24px; font-weight: 800; letter-spacing: -0.04em; line-height: 1.35; }
  dl { margin: 0; }
  dd { margin: 0; }
  .info { display: grid; gap: 10px; margin-top: 18px; font-size: 17px; line-height: 1.5; }
  .info div { display: grid; grid-template-columns: 108px minmax(0, 1fr); gap: 12px; }
  .info dt { color: var(--ink-3); }
  .info dd { font-weight: 600; }
  /* 낸 진료비 − 공제 = 예상 보험금: 줄마다 얇은 선, 합계만 굵은 선과 면 */
  .money { margin-top: 24px; border-top: 1px solid var(--line-ctl); font-size: 17px; }
  .money div { display: flex; justify-content: space-between; align-items: baseline; gap: 16px; padding: 11px 14px; }
  .money div + div { border-top: 1px solid var(--line); }
  .money dt { flex: none; }
  .money dd { text-align: right; font-weight: 600; }
  .money .total { background: var(--point-soft); border-top: 1px solid var(--line-ctl); border-radius: 0 0 var(--r-ctl) var(--r-ctl); font-size: 20px; padding: 14px; }
  .money .total :is(dt, dd) { font-weight: 800; }
  .money .total.off { background: var(--soft); color: var(--ink-3); }
  .formula { margin-top: 18px; background: var(--point-soft); border-radius: var(--r-ctl); padding: 18px; font-size: 17px; letter-spacing: -0.02em; line-height: 1.7; }
  .formula b { font-size: 21px; font-weight: 800; }
  ul { margin: 22px 0 0; padding: 0; list-style: none; display: grid; gap: 10px; font-size: 16px; line-height: 1.55; }
  li { position: relative; padding-left: 20px; }
  li::before { content: ''; position: absolute; left: 4px; top: 0.62em; width: 6px; height: 6px; border-radius: 50%; background: var(--point); }

  @media (max-width: 899px) {
    .sum { grid-template-columns: minmax(0, 1fr); }
  }
  @media (max-width: 640px) {
    .sum .box { padding: 22px 18px; }
    h2 { font-size: 21px; }
    .info div { grid-template-columns: 84px minmax(0, 1fr); }
  }
</style>
