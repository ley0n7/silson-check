<script>
  // 1. 보험증권: 증권 PDF를 올리거나 상품명·가입일을 고릅니다. 증권 칸을 채우는 규칙은 서버(/api/certificate/form)가 정합니다.
  import { tick } from 'svelte';
  import { focusInput } from './fieldFocus.js';
  import { api, won, shortName } from './api.js';

  // needs: 답변이 되물은 코드(ASK_*). 증권 쪽 칸(상품명·가입일·담보·가입금액)에 포인트 고리 표시를 합니다.
  let { meta, versions, reloadKey = 0, needs = [], info = $bindable(null) } = $props();

  const DIRECT = '__direct';
  let productChoice = $state('');
  let productDirect = $state('');
  let contractDate = $state('');
  let insurer = $state('KB손해보험');
  let cap = $state(200000);
  let coverages = $state([]);
  let covTouched = $state(false);
  let readCert = $state(null);
  let readNote = $state(null);
  let reading = $state(false);
  let readError = $state('');
  let formError = $state('');
  let root = $state(null);
  let moreOpen = $state(false);
  // 증권 값이 어디서 왔는지: upload(올린 PDF) | example(예시 질문의 합성 증권). 예시를 올린 증권처럼 보이지 않게 합니다.
  let certOrigin = $state(null);
  let exampleLabel = $state('');
  let undo = $state(null); // '증권 없이 직접 입력하기'로 지운 값(되돌리기)

  const IN_MORE = ['ASK_CONTRACT_DATE', 'ASK_REJOIN_DATE', 'ASK_COVERAGES', 'ASK_SUM_INSURED'];
  const need = (code) => needs.includes(code);
  // 담보: null = 모름, [] = 담보 없음(schemas.py Certificate.coverages)
  const readCoverages = $derived(readCert?.coverages ?? []);
  const covSummary = $derived(readCert?.coverages == null ? '담보는 알 수 없어요' : readCert.coverages.length ? `담보 ${readCert.coverages.length}개` : '담보가 없어요');

  const snap = () => JSON.stringify([productChoice, productDirect, contractDate, insurer, cap, covTouched ? coverages : null, readCert, certOrigin]);
  let baseline = snap();
  export function isDirty() {
    return snap() !== baseline;
  }

  // 예시 질문의 증권을 옮겨 옵니다. 증권이 없는 예시(null)면 비워 두고 상품을 대신 고르지 않습니다.
  export async function loadCertificate(certificate, label = '') {
    readCert = certificate;
    readNote = null;
    certOrigin = certificate ? 'example' : null;
    exampleLabel = label;
    undo = null;
    productChoice = certificate?.product_name ?? '';
    productDirect = '';
    contractDate = certificate?.contract_date ?? '';
    insurer = certificate?.insurer ?? 'KB손해보험';
    coverages = [];
    covTouched = false;
    baseline = snap();
    info = await api.formCertificate({ read: certificate, product_name: productChoice || null, contract_date: contractDate || null, insurer });
  }

  // 쓰기형 되묻기: 접힌 '증권 내용 직접 수정'을 열고 해당 칸으로 이동합니다.
  // 읽은 증권이 있으면 고칠 칸이 없으니 증권 요약으로 데려갑니다. 버튼에 커서를 두면 Enter 한 번에 증권이 지워질 수 있어서입니다.
  export async function focusField(code) {
    const target = code === 'ASK_REJOIN_DATE' || (readCert && ['ASK_COVERAGES', 'ASK_SUM_INSURED'].includes(code)) ? 'ASK_CERTIFICATE' : code;
    if (IN_MORE.includes(target)) moreOpen = true;
    await tick();
    const final = target === 'ASK_VERSION_LABEL' && readCert?.product_name ? 'ASK_CERTIFICATE' : target;
    return focusInput(root, final, final === 'ASK_CERTIFICATE' && readCert ? '.read' : undefined);
  }

  const productNames = $derived([...new Set(versions.map((v) => v.product_name))]);
  const productName = $derived(readCert?.product_name || (productChoice === DIRECT ? productDirect.trim() : productChoice));
  const insurerMissing = $derived(!!readCert && !readCert.insurer && !insurer.trim());
  const shownCoverages = $derived(covTouched ? coverages : (info?.default_coverages ?? []));

  // 입력이 바뀌면 잠시 뒤 서버에 증권을 만들어 달라고 합니다(판 고르기 결과도 함께 옵니다).
  $effect(() => {
    const body = {
      product_name: productName || null,
      insurer,
      contract_date: contractDate || null,
      coverages: readCert || !covTouched ? null : [...coverages],
      cap_krw: cap === null || cap === '' || cap === undefined ? null : Math.round(Number(cap)),
      read: readCert,
    };
    body.reload = reloadKey; // 새 판을 들여온 뒤 다시 고르게(서버는 이 칸을 무시합니다)
    const timer = setTimeout(async () => {
      try {
        info = await api.formCertificate(body);
        formError = '';
      } catch (e) {
        formError = e.message;
      }
    }, 250);
    return () => clearTimeout(timer);
  });

  async function onFile(event) {
    const input = event.currentTarget; // await 뒤에는 event.currentTarget이 비어서 미리 잡아 둡니다
    const file = input.files?.[0];
    input.value = '';
    await readFile(file);
  }

  // 끌어다 놓기: 파일 고르기와 같은 길로 읽습니다.
  let dragOver = $state(false);
  function onDrop(event) {
    event.preventDefault();
    dragOver = false;
    if (reading) return;
    readFile(event.dataTransfer?.files?.[0]);
  }

  async function readFile(file) {
    readError = '';
    if (!file) return;
    if (file.type !== 'application/pdf' && !file.name.toLowerCase().endsWith('.pdf')) {
      readError = 'PDF 파일만 올릴 수 있어요.';
      return;
    }
    reading = true;
    try {
      const res = await api.readCertificate(file);
      readCert = res.certificate;
      readNote = res;
      certOrigin = 'upload';
      undo = null;
      // 보험사를 못 읽었으면 KB로 짐작하지 않고 비워 둔 뒤, 적는 칸을 열어 확인받습니다.
      insurer = res.certificate.insurer;
      if (!insurer) moreOpen = true;
    } catch (e) {
      readCert = null;
      readNote = null;
      certOrigin = null;
      // 서버가 이유를 말해 주면 그대로, 상태 코드뿐이면 다음에 할 일을 붙입니다.
      readError = /^서버 오류\(\d+\)$/.test(e.message) ? `증권을 읽지 못했어요(${e.message}). 아래에서 상품명을 골라 직접 입력해 주세요.` : e.message;
    } finally {
      reading = false;
    }
  }

  function clearUpload() {
    undo = { readCert, readNote, certOrigin, exampleLabel, insurer };
    readCert = null;
    insurer = insurer || 'KB손해보험';
    readNote = null;
    certOrigin = null;
  }

  function restore() {
    ({ readCert, readNote, certOrigin, exampleLabel, insurer } = undo);
    undo = null;
  }

  function onProductChange() {
    covTouched = false;
  }

  function toggleCoverage(code) {
    if (!covTouched) {
      coverages = [...(info?.default_coverages ?? [])];
      covTouched = true;
    }
    coverages = coverages.includes(code) ? coverages.filter((c) => c !== code) : [...coverages, code];
  }
</script>

<div class="block" bind:this={root}>
  <div class="upload" data-ask="ASK_CERTIFICATE" class:need={(need('ASK_CERTIFICATE') || need('ASK_VERSION_LABEL')) && !readCert}>
    {#if readCert}
      <div class="read box" tabindex="-1" aria-labelledby="read-title">
        <div class="read-head">
          {#if certOrigin === 'example'}
            <p id="read-title"><strong>예시 {exampleLabel}의 증권 값이에요(합성 입력) · {covSummary}.</strong> 실제로 올린 증권이 아니에요.</p>
          {:else}
            <p id="read-title"><strong>증권에서 읽었어요 · {covSummary}.</strong> 올린 파일은 저장하지 않아요.</p>
          {/if}
          <button type="button" class="link" onclick={clearUpload}>{certOrigin === 'example' ? '예시 증권 빼고 직접 입력하기' : '증권 없이 직접 입력하기'}</button>
        </div>
        <ul class="covlist">
          {#each readCoverages as c (c.code)}
            <li>
              <span>{shortName(meta.coverage[c.code] ?? c.code)}</span>
              {#if c.outpatient_cap_krw}<span class="num">{won(c.outpatient_cap_krw)} / {c.outpatient_cap_basis === 'per_day' ? '1일' : '1회'}</span>{/if}
            </li>
          {/each}
        </ul>
        {#if readNote?.unknown_coverages?.length}
          <p class="hint">담보로 알아보지 못한 줄: {readNote.unknown_coverages.join(', ')}</p>
        {/if}
        {#if !readCert.insurer}
          <p class="note" role="status">증권에서 보험사를 읽지 못했어요. 아래 ‘증권 내용 직접 수정’에 적어 주세요.</p>
        {/if}
      </div>
    {:else}
      <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
      <label
        class="drop box"
        class:over={dragOver}
        class:busy={reading}
        ondragover={(e) => { e.preventDefault(); dragOver = true; }}
        ondragleave={() => (dragOver = false)}
        ondrop={onDrop}
      >
        <svg width="84" height="84" viewBox="0 0 84 84" fill="none" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M44 72H9a7 7 0 0 1-7-7V9a7 7 0 0 1 7-7h42a7 7 0 0 1 7 7v32" stroke="#6b7680" stroke-width="3.4"/><path d="M17 20h26M17 32h26M17 44h13" stroke="#6b7680" stroke-width="3.4"/><circle cx="63" cy="62" r="20" fill="var(--point)"/><path d="M63 71V53M55 60l8-8 8 8" stroke="#fff" stroke-width="3.6"/></svg>
        <input class="visually-hidden" type="file" accept="application/pdf" onchange={onFile} disabled={reading} aria-describedby="cert-drop-sub" />
        <span class="drop-text">
          <strong>{reading ? '증권을 읽고 있어요…' : '증권 PDF 올리기'}</strong>
          <small id="cert-drop-sub">담보·가입금액·통원 한도를 읽어요. 이름·주민번호는 읽지 않아요.</small>
        </span>
        <span class="drop-btn" aria-hidden="true">{reading ? '읽는 중' : '파일 고르기'}</span>
      </label>
      {#if readError}<p class="note error" role="alert">{readError}</p>{/if}
      {#if undo}
        <p class="note" role="status">증권 값을 뺐어요. <button type="button" class="link" onclick={restore}>되돌리기</button></p>
      {/if}
    {/if}
  </div>

  {#if readCert?.product_name}
    <dl class="kv"><dt>상품명 ({certOrigin === 'example' ? '예시 증권' : '증권에서 읽음'})</dt><dd>{readCert.product_name}</dd></dl>
  {:else}
    <div class="or">또는 상품명 고르기</div>
    <label class="field" data-ask="ASK_VERSION_LABEL" class:need={need('ASK_VERSION_LABEL') || need('ASK_CERTIFICATE')}>
      <span>상품명<em class="req">필수</em></span>
      <select bind:value={productChoice} onchange={onProductChange} aria-describedby="product-hint">
        <option value="" disabled>상품을 골라 주세요</option>
        {#each productNames as name (name)}
          <option value={name}>{name}</option>
        {/each}
        <option value={DIRECT}>직접 입력</option>
      </select>
      <small class="hint" id="product-hint">증권 맨 위 상품명 끝의 (26.02) 같은 판 표시로 약관을 골라요.</small>
    </label>
    {#if productChoice === DIRECT}
      <label class="field">
        <span>상품명 직접 입력</span>
        <input type="text" bind:value={productDirect} oninput={onProductChange} placeholder="예: KB손보 실손의료비보장보험(무배당)(26.05)" />
      </label>
    {/if}
  {/if}

  <details class="more box" bind:open={moreOpen}>
    <summary>증권 내용 직접 수정<em class="opt">선택 · 모르면 그대로 두세요</em></summary>
    <div class="more-body">
      <div class="row">
        <label class="field" class:need={insurerMissing}><span>보험사</span><input type="text" bind:value={insurer} placeholder="예: KB손해보험" /></label>
        <label class="field" data-ask="ASK_CONTRACT_DATE" class:need={(need('ASK_CONTRACT_DATE') || need('ASK_REJOIN_DATE')) && !contractDate}><span>가입일(계약일)</span><input type="date" bind:value={contractDate} min="2000-01-01" max="2030-12-31" /></label>
      </div>
      {#if readCert}
        <p class="hint">담보·가입금액·통원 한도는 {certOrigin === 'example' ? '예시 증권의' : '올린 증권에서 읽은'} 값을 써요.</p>
      {:else}
        <fieldset class="covs" data-ask="ASK_COVERAGES" class:need={need('ASK_COVERAGES')}>
          <legend>가입한 담보 · 기본값은 이 상품의 담보 전체</legend>
          {#each Object.entries(meta.coverage) as [code, label] (code)}
            <label class="check">
              <input type="checkbox" checked={shownCoverages.includes(code)} onchange={() => toggleCoverage(code)} />
              <span>{label}</span>
            </label>
          {/each}
        </fieldset>
        <label class="field" data-ask="ASK_SUM_INSURED" class:need={need('ASK_SUM_INSURED')}>
          <span>통원 1회(5세대 비중증은 1일)당 가입금액(원) · 기본 20만 원</span>
          <input type="number" min="0" step="10000" bind:value={cap} />
        </label>
      {/if}
    </div>
  </details>

  {#if formError}<p class="note error">{formError}</p>{/if}
</div>

<style>
  .block { display: grid; gap: 26px; align-content: space-between; }
  .upload { display: grid; gap: 12px; }

  /* 업로드 자리: 그림 | 설명 | 오른쪽 '파일 고르기' */
  .drop { display: flex; gap: 38px; align-items: center; min-height: 152px; padding: 24px 34px 24px 50px; cursor: pointer; transition: border-color 150ms, background-color 150ms, box-shadow 150ms; }
  .drop:hover { background: var(--solid); border-color: var(--ink); }
  .drop.over { background: var(--point-soft); border-color: var(--point-deep); box-shadow: var(--ring); }
  .drop:focus-within { border-color: var(--point-deep); box-shadow: var(--ring); }
  .drop.busy { cursor: progress; background: var(--soft); }
  .drop svg { flex: none; }
  .drop-text { flex: 1; min-width: 0; padding: 8px 0 8px 38px; border-left: 1px solid var(--line-ctl); }
  .drop-text strong { display: block; font-size: 27px; font-weight: 800; letter-spacing: -0.04em; line-height: 1.35; }
  .drop-text small { display: block; font-size: 19px; letter-spacing: -0.02em; margin-top: 4px; }
  .drop-btn { flex: none; background: var(--point); color: #fff; border-radius: var(--r-pill); padding: 12px 32px; font-weight: 750; font-size: 20px; transition: background-color 150ms; }
  .drop:hover .drop-btn { background: var(--point-press); }
  .drop.busy .drop-btn { background: var(--point-press); }

  .or { display: flex; align-items: center; gap: 20px; font-size: 19px; font-weight: 500; letter-spacing: -0.03em; }
  .or::before, .or::after { content: ''; flex: 1; height: 1px; background: var(--line-2); }

  .read { padding: 22px 26px; display: grid; gap: 12px; font-size: 17px; }
  .read:focus { outline: none; border-color: var(--point-deep); box-shadow: var(--ring); }
  .read-head { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; flex-wrap: wrap; }
  .covlist { list-style: none; padding: 0; margin: 0; display: grid; }
  .covlist li { display: flex; justify-content: space-between; gap: 12px; padding: 7px 0; border-top: 1px solid var(--line); }
  .num { color: var(--ink-3); white-space: nowrap; }

  .kv { margin: 0; display: grid; gap: 2px; }
  .kv dt { color: var(--ink-3); font-size: 16px; font-weight: 500; }
  .kv dd { margin: 0; font-weight: 750; font-size: 18px; }

  .row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }
  .more summary { min-height: 60px; padding: 12px 20px; font-size: 20px; font-weight: 800; letter-spacing: -0.03em; display: flex; gap: 14px; align-items: center; flex-wrap: wrap; border-radius: var(--r-panel); }
  .more summary .opt { font-size: 18px; letter-spacing: -0.02em; }
  .more summary::before { content: ''; width: 18px; height: 18px; margin-right: 6px; flex: none; background: linear-gradient(var(--ink), var(--ink)) center / 18px 2px no-repeat, linear-gradient(var(--ink), var(--ink)) center / 2px 18px no-repeat; }
  .more[open] summary::before { background: linear-gradient(var(--ink), var(--ink)) center / 18px 2px no-repeat; }
  .more summary:hover { background: var(--solid); }
  .more summary::-webkit-details-marker { display: none; }
  .more-body { display: grid; gap: 24px; padding: 14px 24px 26px; }
  .covs { border: 0; padding: 0; margin: 0; display: grid; gap: 8px; }
  .covs legend { font-size: 18px; font-weight: 750; margin-bottom: 10px; padding: 0; }

  @media (max-width: 899px) {
    .drop { gap: 24px; padding: 22px 24px; }
    .drop-text { padding-left: 24px; }
    .drop svg { width: 64px; height: 64px; }
  }
  @media (max-width: 640px) {
    .drop { flex-wrap: wrap; gap: 16px; padding: 20px; }
    .drop svg { width: 48px; height: 48px; }
    .drop-text { padding: 0 0 0 16px; }
    .drop-text strong { font-size: 21px; }
    .drop-text small { font-size: 16px; }
    .drop-btn { flex: 1 0 100%; text-align: center; font-size: 19px; }
    .or { font-size: 17px; }
    .more summary { padding: 12px 16px; font-size: 18px; gap: 4px 10px; }
    .more summary .opt { font-size: 16px; }
    .more-body { padding: 10px 16px 20px; }
    .row { grid-template-columns: 1fr; }
  }
</style>
