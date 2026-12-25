'use strict';

(function () {
  const state = {
    transactions: [],
    source: 'none',
    sourceLabel: '',
    report: null,
    period: 'all',
    busy: false,
    weekStart: '',
    periodNoteBase: '',
    periodUnavailable: [],
    fallbackNotice: '',
  };

  const GENRANK = 'https://www.genrank.com';
  const GENRANK_LANG = 'ko-kr';
  const $ = (id) => document.getElementById(id);
  const numFmt = new Intl.NumberFormat('ko-KR');
  const won = (n) => numFmt.format(Math.round(Number(n) || 0)) + '원';
  const pct = (n) => Math.round(Number(n) || 0) + '%';
  const genrankCategoryUrl = (key) => GENRANK + '/' + GENRANK_LANG + '/c/' + encodeURIComponent(key || '');
  const genrankBrandUrl = (slug) => GENRANK + '/' + GENRANK_LANG + '/e/' + encodeURIComponent(slug || '');

  // ---------- 기간 선택지(측정 주·최근 4주·전체 기간) ----------
  const PERIOD_LABELS = { all: '전체 기간', '4w': '최근 4주', week: '측정 주' };

  function parseYmd(value) {
    const s = String(value || '').slice(0, 10);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(s)) return null;
    const parts = s.split('-').map(Number);
    return new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  }

  function ymdUtc(d) {
    return d.toISOString().slice(0, 10);
  }

  // 서버(app.py)의 _period_range와 같은 규칙: week=측정 주 7일, 4w=측정 주 4주.
  function periodRange(period, weekStart) {
    const w = parseYmd(weekStart);
    if (!w) return null;
    if (period === 'week') {
      return { from: ymdUtc(w), to: ymdUtc(new Date(w.getTime() + 6 * 86400000)) };
    }
    if (period === '4w') {
      return { from: ymdUtc(new Date(w.getTime() - 21 * 86400000)), to: ymdUtc(new Date(w.getTime() + 6 * 86400000)) };
    }
    return null;
  }

  function periodCountsFor(weekStart) {
    const counts = { all: state.transactions.length, '4w': 0, week: 0 };
    if (!parseYmd(weekStart)) return counts;
    const dates = state.transactions
      .map((t) => String(t.date || '').slice(0, 10))
      .filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d));
    for (const key of ['4w', 'week']) {
      const rng = periodRange(key, weekStart);
      counts[key] = dates.filter((d) => d >= rng.from && d <= rng.to).length;
    }
    return counts;
  }

  function updatePeriodNote() {
    const note = $('periodNote');
    if (!note) return;
    let text = state.periodNoteBase || '';
    if (state.periodUnavailable.length) {
      text += (text ? ' · ' : '') + state.periodUnavailable.join('·') +
        ' 기간에는 거래가 없어 선택할 수 없습니다.';
    }
    note.textContent = text;
  }

  function updatePeriodOptions(weekStart) {
    const select = $('periodSelect');
    if (!select) return;
    if (weekStart) state.weekStart = weekStart;
    const ws = state.weekStart;
    const counts = periodCountsFor(ws);
    const unavailable = [];
    for (const opt of select.options) {
      const key = opt.value;
      const base = PERIOD_LABELS[key] || opt.dataset.label || opt.textContent;
      opt.dataset.label = base;
      if (!ws) {
        // 측정 주를 아직 모르면 기간을 비활성화하지 않는다(서버 EMPTY_PERIOD 응답은 fallback으로 처리).
        opt.disabled = key === 'all' ? counts.all === 0 : false;
        opt.textContent = base;
        opt.removeAttribute('title');
        continue;
      }
      const n = key === 'all' ? counts.all : (counts[key] || 0);
      opt.disabled = n === 0;
      if (n === 0) {
        opt.textContent = base + ' (거래 없음)';
        opt.setAttribute('title', '이 내역에는 ' + base + ' 기간의 거래가 없어 선택할 수 없습니다.');
        unavailable.push(base);
      } else {
        opt.textContent = base;
        opt.removeAttribute('title');
      }
    }
    const chosen = select.options[select.selectedIndex];
    if (chosen && chosen.disabled) {
      select.value = 'all';
      state.period = 'all';
    }
    state.periodUnavailable = unavailable;
    updatePeriodNote();
  }

  function el(tag, opts, ...children) {
    const node = document.createElement(tag);
    const options = opts || {};
    for (const key of Object.keys(options)) {
      const value = options[key];
      if (value === null || value === undefined || value === false) continue;
      if (key === 'class') node.className = value;
      else if (key === 'text') node.textContent = value;
      else if (key === 'style') Object.assign(node.style, value);
      else if (key === 'dataset') Object.assign(node.dataset, value);
      else if (key.startsWith('on') && typeof value === 'function') {
        node.addEventListener(key.slice(2), value);
      } else node.setAttribute(key, value === true ? '' : String(value));
    }
    for (const child of children.flat(4)) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child.nodeType ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  function extLink(href, text) {
    return el('a', { href: href, target: '_blank', rel: 'noopener', text: text });
  }

  function deltaEl(delta, previousRank) {
    if (delta === null || delta === undefined) {
      if (previousRank === null || previousRank === undefined) {
        return el('span', { class: 'delta new', text: 'NEW' });
      }
      return el('span', { class: 'delta flat', text: '–' });
    }
    if (delta > 0) return el('span', { class: 'delta up', text: '▲' + delta });
    if (delta < 0) return el('span', { class: 'delta down', text: '▼' + Math.abs(delta) });
    return el('span', { class: 'delta flat', text: '–' });
  }

  function setBusy(busy, text) {
    state.busy = busy;
    $('loading').hidden = !busy;
    if (text) $('loadingText').textContent = text;
    const reportEl = $('report');
    if (reportEl) reportEl.setAttribute('aria-busy', busy ? 'true' : 'false');
    $('btnReport').disabled = busy || state.transactions.length === 0;
  }

  function showError(title, detail) {
    const box = $('errorBox');
    box.replaceChildren(el('strong', { text: title }), el('span', { text: detail || '' }));
    box.hidden = false;
  }

  function clearError() {
    $('errorBox').hidden = true;
    $('errorBox').replaceChildren();
  }

  function apiErrorMessage(payload, status) {
    const err = (payload && payload.error) || {};
    let msg = err.message || ('요청에 실패했습니다 (HTTP ' + status + ').');
    if (err.retry_after !== undefined && err.retry_after !== null) {
      msg += ' ' + err.retry_after + '초 뒤에 다시 시도해 주세요.';
    }
    if (err.code) msg += ' [' + err.code + ']';
    return msg;
  }

  // ---------- 상태 배지 ----------
  function applyHealth(health) {
    const modeBadge = $('modeBadge');
    if (health.sample) {
      modeBadge.textContent = '샘플 모드';
      modeBadge.className = 'badge badge-mode sample';
    } else if (health.ok === false) {
      modeBadge.textContent = '실 API 오류';
      modeBadge.className = 'badge badge-mode sample';
    } else {
      modeBadge.textContent = '실시간 GenRank API';
      modeBadge.className = 'badge badge-mode live';
    }
    const week = health.week_start ? '측정 주 ' + health.week_start + ' 주' : '측정 주 확인 대기';
    $('weekBadge').textContent = week;
    $('footerWeek').textContent = week;
    if (health.sample_note && !$('sampleFlag')) {
      addBanner('sample', health.sample_note);
    }
    if (health.require_live && health.ok === false) {
      addBanner('warn', (health.error && health.error.message) || 'GENRANK_REQUIRE_LIVE=1 이지만 실 API 상태가 준비되지 않았습니다.');
    }
    if (health.week_start_error) {
      addBanner('warn', '측정 주를 확인하지 못했습니다: ' + health.week_start_error.message);
    }
  }

  function addBanner(kind, text) {
    const container = $('banners');
    const banner = el('div', { class: 'banner ' + kind, text: text });
    container.append(banner);
  }

  // ---------- 내역 불러오기 ----------
  function renderTxSummary() {
    const box = $('txSummary');
    if (!state.transactions.length) {
      box.textContent = '아직 불러온 내역이 없습니다. 합성 데모를 불러오거나 파일·문자를 넣어 주세요.';
      $('btnReport').disabled = true;
      return;
    }
    const expenses = state.transactions.filter((t) => t.type !== 'income');
    const total = expenses.reduce((sum, t) => sum + (Number(t.amount) || 0), 0);
    const dates = state.transactions.map((t) => t.date).filter(Boolean).sort();
    const period = dates.length ? dates[0] + ' ~ ' + dates[dates.length - 1] : '기간 없음';
    box.replaceChildren(
      el('strong', { text: state.sourceLabel || '불러온 내역' }),
      document.createTextNode(
        ' · 거래 ' + state.transactions.length + '건(지출 ' + expenses.length + '건) · ' +
        period + ' · 지출 합계 ' + numFmt.format(total) + '원'
      )
    );
    $('btnReport').disabled = state.busy;
  }

  function setTransactions(items, source, label) {
    state.transactions = Array.isArray(items) ? items : [];
    state.source = source;
    state.sourceLabel = label;
    state.period = 'all';
    const select = $('periodSelect');
    if (select) select.value = 'all';
    clearError();
    renderTxSummary();
    updatePeriodOptions(state.weekStart);
  }

  async function loadDemo() {
    clearError();
    setBusy(true, '합성 데모 120건을 불러오는 중…');
    try {
      const resp = await fetch('/api/demo');
      const data = await resp.json();
      if (!resp.ok || !data.ok) throw new Error(apiErrorMessage(data, resp.status));
      setTransactions(data.items, 'demo', (data.meta && data.meta.label) || '합성 데모 120건');
    } catch (err) {
      showError('데모를 불러오지 못했습니다.', err.message || String(err));
    } finally {
      setBusy(false);
    }
  }

  async function parseFile(file) {
    if (!file) return;
    clearError();
    setBusy(true, '파일에서 소비 내역을 읽는 중…');
    try {
      const form = new FormData();
      form.append('file', file);
      const resp = await fetch('/api/parse', { method: 'POST', body: form });
      const data = await resp.json();
      if (!resp.ok || !data.ok) throw new Error(apiErrorMessage(data, resp.status));
      handleParseResult(data, file.name);
    } catch (err) {
      showError('파일을 해석하지 못했습니다.', err.message || String(err));
    } finally {
      setBusy(false);
      $('fileInput').value = '';
    }
  }

  async function parseSms() {
    const text = $('smsInput').value.trim();
    if (!text) {
      showError('붙여넣은 문자가 없습니다.', '카드 승인 문자를 한 줄에 하나씩 붙여넣어 주세요.');
      return;
    }
    clearError();
    setBusy(true, '문자에서 소비 내역을 읽는 중…');
    try {
      const resp = await fetch('/api/parse', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text }),
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) throw new Error(apiErrorMessage(data, resp.status));
      handleParseResult(data, '붙여넣은 문자');
    } catch (err) {
      showError('문자를 해석하지 못했습니다.', err.message || String(err));
    } finally {
      setBusy(false);
    }
  }

  function handleParseResult(data, label) {
    const info = data.info || {};
    if (!data.items || !data.items.length) {
      showError('거래를 찾지 못했습니다.', data.hint || '날짜·가맹점·금액이 한 줄에 있는지 확인해 주세요.');
      renderTxSummary();
      return;
    }
    const skipped = info.skipped ? ' · 건너뜀 ' + info.skipped + '줄' : '';
    setTransactions(data.items, label.includes('문자') ? 'sms' : 'file',
      label + ' (' + (info.format === 'table' ? '표' : '줄') + ' 형식' + skipped + ')');
  }

  // ---------- 리포트 요청 ----------
  async function postReport(period) {
    const resp = await fetch('/api/report', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ transactions: state.transactions, source: state.source, period: period }),
    });
    let data = null;
    try {
      data = await resp.json();
    } catch (err) {
      data = null;
    }
    return { resp: resp, data: data };
  }

  async function requestReport() {
    if (!state.transactions.length || state.busy) return;
    clearError();
    $('banners').replaceChildren();
    setBusy(true, '주간 스냅샷과 내 소비를 맞춰 보는 중…');
    try {
      const first = await postReport(state.period);
      const err = (first.data && first.data.error) || {};
      if (!first.resp.ok && err.code === 'EMPTY_PERIOD' && state.period !== 'all') {
        // 고른 기간에 거래가 없으면 빨간 오류 대신 '전체 기간'으로 되돌려 다시 보여 준다.
        const triedLabel = err.period_label || PERIOD_LABELS[state.period] || state.period;
        const fallbackPeriod = (err.suggested_period && PERIOD_LABELS[err.suggested_period]) ? err.suggested_period : 'all';
        state.period = fallbackPeriod;
        const select = $('periodSelect');
        if (select) select.value = fallbackPeriod;
        const retry = await postReport(fallbackPeriod);
        if (retry.resp.ok && retry.data && retry.data.ok) {
          state.fallbackNotice = '선택한 기간인 ' + triedLabel + '에 거래가 없어 전체 기간으로 다시 보여 줍니다.';
          state.report = retry.data;
          renderReport(retry.data);
          return;
        }
        throw new Error(apiErrorMessage(retry.data, retry.resp.status));
      }
      if (!first.resp.ok || !first.data || !first.data.ok) {
        throw new Error(apiErrorMessage(first.data, first.resp.status));
      }
      state.report = first.data;
      renderReport(first.data);
    } catch (err) {
      showError('리포트를 만들지 못했습니다.', err.message || String(err));
    } finally {
      setBusy(false);
    }
  }

  // ---------- 렌더링 ----------
  function statItem(label, valueEl) {
    return el('div', { class: 'stat' },
      el('dt', { text: label }),
      el('dd', {}, valueEl)
    );
  }

  function renderReport(report) {
    const banners = $('banners');
    banners.replaceChildren();
    if (state.fallbackNotice) {
      addBanner('info', state.fallbackNotice);
      state.fallbackNotice = '';
    }
    if (report.data_notice) addBanner('sample', report.data_notice);
    if (report.stale) {
      addBanner('stale', '이번 주 데이터를 새로 받지 못해 직전 주 측정(' + report.week_start + ')을 표시합니다.');
    }
    (report.warnings || []).forEach((w) => addBanner('warn', '일부 데이터 경고: ' + w));

    const week = report.week_start || '-';
    $('weekBadge').textContent = '측정 주 ' + week + ' 주';
    $('footerWeek').textContent = '측정 주 ' + week + ' 주';

    const s = report.summary || {};
    const d = report.discovery || {};

    // 핵심 문장 1개 + 한 줄 지표(숫자 상자 격자 대신)
    $('headline').replaceChildren(
      document.createTextNode('분석 지출 ' + won(s.weighted_expense) + ' 중 AI 1위 브랜드에 쓴 돈은 ' + won(s.top1_spend) + ', ' + pct(s.top1_alignment_pct) + '. '),
      el('span', { class: 'pill ' + (s.gap_level || ''), text: s.gap_label || '' })
    );
    const period = s.period ? s.period.from + ' ~ ' + s.period.to : '기간 없음';
    state.periodNoteBase = '기간: ' + (report.period_label || '전체 기간') +
      ' · 실제 거래 기간 ' + period + ' · 측정 주 ' + week + ' 주 순위와 비교';
    updatePeriodOptions(report.week_start);
    updatePeriodNote();

    // 데이터 출처 한 줄 — 실측 스냅샷인지 합성 샘플인지와 스냅샷 생성 시각을 밝힌다.
    const originNote = $('originNote');
    if (originNote) {
      const origin = report.data_origin || {};
      let originText = '데이터: ' + (origin.label ||
        (report.sample ? '합성 샘플 데이터(실측 아님)' : 'GenRank API v2 실측 스냅샷'));
      if (origin.built_at) {
        try {
          const built = new Date(origin.built_at).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul', dateStyle: 'medium', timeStyle: 'short' });
          originText += ' · 스냅샷 생성 ' + built + ' KST';
        } catch (err) { /* 표시용 시각 변환 실패는 무시 */ }
      }
      originNote.textContent = originText;
    }

    $('summaryStats').replaceChildren(
      statItem('전체 지출', won(s.total_expense) + (s.expense_count ? ' · 지출 ' + s.expense_count + '건' : '')),
      statItem('분석 카테고리', (s.categories_analyzed || 0) + '개'),
      statItem('AI 상위 3개 정렬도', pct(s.top3_alignment_pct)),
      statItem('격차 큰 카테고리', (s.gap_category_count || 0) + '곳'),
      statItem('AI 1위 = 내 최다 지출', (d.top1_my_match_categories || 0) + '/' + (d.analyzed_categories || s.categories_analyzed || 0))
    );

    // 내 소비와의 격차 요약
    const ins = $('insights');
    ins.replaceChildren(
      el('h3', { text: '이번 주 격차 요약' }),
      el('ul', {}, (report.insights || []).map((line) => el('li', { text: line })))
    );

    // 카테고리 섹션(세로 리포트)
    const stack = $('categoryCards');
    stack.replaceChildren();
    (report.categories || []).forEach((cat) => stack.append(renderCategory(cat, report, s)));

    // 기타 · 미수집
    const extra = $('extraCards');
    extra.replaceChildren();
    const unmatched = report.unmatched || { count: 0, amount: 0, top: [] };
    if (unmatched.count > 0) {
      extra.append(el('section', { class: 'extra-card' },
        el('h3', { text: '카테고리를 찾지 못한 지출' }),
        el('p', { text: unmatched.count + '건 · ' + won(unmatched.amount) + ' — 아래 상호는 이 서비스의 카테고리 규칙에 아직 없습니다.' }),
        el('ul', {}, unmatched.top.map((t) => el('li', { text: t.name + ' · ' + won(t.amount) })))
      ));
    }
    if ((report.not_covered || []).length) {
      extra.append(el('section', { class: 'extra-card' },
        el('h3', { text: '이번 스냅샷에 없는 카테고리' }),
        el('p', { text: '아래 카테고리의 지출은 합계에는 들어갔지만, 이번 주 스냅샷을 받지 않아 AI 순위와 비교하지 못했습니다.' }),
        el('ul', {}, report.not_covered.map((c) => el('li', { text: c.label + ' · ' + c.count + '건 · ' + won(c.amount) })))
      ));
    }

    renderNextSteps(report);

    $('report').hidden = false;
    // 결과를 만든 뒤에는 리포트 제목으로 초점을 옮겨 키보드·스크린리더가 결과부터 읽게 한다.
    const titleEl = $('reportTitle');
    if (titleEl && typeof titleEl.focus === 'function') {
      try { titleEl.focus({ preventScroll: true }); } catch (err) { titleEl.focus(); }
    }
    const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    $('report').scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' });
  }

  function barRow(label, valuePct, soft) {
    const width = Math.max(0, Math.min(100, Number(valuePct) || 0));
    return el('div', { class: 'bar-row' },
      el('span', { text: label }),
      el('b', { text: pct(width) }),
      el('div', { class: 'track' },
        el('div', { class: 'fill' + (soft ? ' soft' : ''), style: { width: width + '%' } })
      )
    );
  }

  function renderCategory(cat, report, summary) {
    const top1 = cat.top1;
    const top1Label = cat.top1_label || (top1 && top1.name);
    const top1Names = (cat.top1_names && cat.top1_names.length) ? cat.top1_names : (top1 && top1.name ? [top1.name] : []);
    const hasTop1 = top1Names.length > 0;
    const key = cat.category_key || '';

    const head = el('header', { class: 'cat-head' },
      el('div', {},
        el('h3', { id: 'cat-' + cat.id, text: cat.label }),
        el('div', { class: 'sub', text: '내 지출 ' + won(cat.my_total) + ' · 전체의 ' + pct(cat.share_of_total_pct) + ' · ' + cat.transaction_count + '건' })
      ),
      el('span', { class: 'pill ' + (cat.top1_share_pct < (summary.gap_category_threshold_pct || 20) ? 'medium' : ''), text: cat.top1_share_pct < (summary.gap_category_threshold_pct || 20) ? '격차 큼' : '비교' })
    );

    const links = el('p', { class: 'cat-links' },
      el('a', { href: '/c/' + encodeURIComponent(cat.id), text: '이 카테고리 순위 자세히' }),
      key ? el('span', { 'aria-hidden': 'true', text: ' · ' }) : null,
      key ? extLink(genrankCategoryUrl(key), 'GenRank.com에서 이 카테고리 순위 보기 →') : null
    );

    let duel;
    if (top1) {
      duel = el('div', { class: 'duel' },
        el('div', { class: 'duel-row ai' },
          el('span', { class: 'duel-label', text: cat.top1_tied ? 'AI 6곳 종합 공동 1위' : 'AI 6곳 종합 1위' }),
          el('span', { class: 'duel-value' },
            top1.slug ? el('a', { href: '/b/' + encodeURIComponent(top1.slug), text: top1Label }) : top1Label,
            ' ', cat.top1_tied ? null : deltaEl(top1.delta, top1.previous_rank)
          )
        ),
        el('div', { class: 'duel-row me' },
          el('span', { class: 'duel-label', text: '내 소비' }),
          el('span', { class: 'duel-value', text: won(cat.top1_spend) + ' (' + pct(cat.top1_share_pct) + ')' })
        ),
        el('div', { class: 'bars' },
          barRow(cat.top1_tied ? 'AI 공동 1위 브랜드에 쓴 비중' : 'AI 1위 브랜드에 쓴 비중', cat.top1_share_pct, false),
          barRow('AI 상위 3개 브랜드에 쓴 비중', cat.top3_share_pct, true)
        )
      );
    } else {
      const emptyMsg = (cat.rankings || []).length
        ? '순위 응답에 AI 1위(rank 1) 행이 없어 1위를 표시하지 않습니다.'
        : '이번 주 순위 응답이 비어 있습니다.';
      duel = el('div', { class: 'duel' }, el('div', { class: 'duel-row', text: emptyMsg }));
    }

    const myBrands = el('div', { class: 'block' },
      el('h4', { text: '내 소비 상위 브랜드' }),
      el('ul', { class: 'brand-list' },
        (cat.my_brands || []).slice(0, 6).map((b) => {
          const brandSlug = b.ranking_slug || b.slug;
          const nameNode = brandSlug
            ? el('a', { href: '/b/' + encodeURIComponent(brandSlug), text: b.name })
            : el('span', { text: b.name });
          return el('li', {},
            el('span', { class: 'name' }, nameNode),
            el('span', { class: 'meta' },
              won(b.amount) + ' · ' + pct(b.share_pct) + ' · ',
              b.rank ? ['AI ' + b.rank + '위 ', deltaEl(b.delta, b.previous_rank)] : 'AI 순위권 밖',
              brandSlug ? [' ', extLink(genrankBrandUrl(brandSlug), 'GenRank')] : null
            )
          );
        })
      )
    );

    const surfaces = el('div', { class: 'block' },
      el('h4', {},
        'AI 서비스별 1위 ',
        el('span', { class: 'cap', text: '언급 수 기준' }),
        ' ',
        (cat.distinct_surface_leaders || []).length > 1
          ? el('span', { class: 'chip diff', text: cat.distinct_surface_leaders.length + '갈래' })
          : el('span', { class: 'chip same', text: (cat.distinct_surface_leaders || []).length ? '한 곳' : '측정 없음' })
      ),
      el('div', { class: 'chips' },
        (cat.surface_leaders || []).map((s) => {
          // Top-1이 없으면 비교 기준이 없으므로 브랜드 칩을 차이(diff)로 표시하지 않는다.
          let cls = 'chip';
          if (!s.brand) cls += ' muted';
          else if (!hasTop1) cls += ' neutral';
          else if (top1Names.indexOf(s.brand) < 0) cls += ' diff';
          const brandNode = s.brand
            ? (s.slug ? el('a', { href: '/b/' + encodeURIComponent(s.slug), text: s.brand }) : s.brand)
            : (s.label || '측정된 언급 없음');
          return el('span', { class: cls },
            el('em', { text: s.surface }), ' → ', brandNode
          );
        })
      )
    );

    let moves;
    if ((cat.rank_moves || []).length) {
      moves = el('div', { class: 'block' },
        el('h4', { text: '이번 주 순위 변동 (내 소비 브랜드)' }),
        el('ul', { class: 'moves-list' },
          cat.rank_moves.map((m) =>
            el('li', { class: 'chip' + ((m.delta || 0) > 0 ? ' same' : ' diff') },
              el('em', { text: m.name }), ' ' + (m.delta > 0 ? '▲' + m.delta : '▼' + Math.abs(m.delta)) +
              ' (' + m.previous_rank + '→' + m.rank + '위)'
            )
          )
        )
      );
    } else {
      moves = el('div', { class: 'block' },
        el('h4', { text: '이번 주 순위 변동' }),
        el('div', { class: 'moves-empty', text: '내 소비 브랜드의 순위 변동은 없습니다.' })
      );
    }

    const rankingTable = el('details', { class: 'ai-ranking' },
      el('summary', { text: 'AI 종합 순위 상위 ' + (cat.rankings || []).length + '개 보기' }),
      el('div', { class: 'table-wrap' },
        el('table', { class: 'rank-table' },
          el('thead', {}, el('tr', {},
            el('th', { text: '순위' }), el('th', { text: '브랜드' }), el('th', { text: '변동' }), el('th', { text: '내 지출' })
          )),
          el('tbody', {}, (cat.rankings || []).map((r) => {
            const slug = r.slug || null;
            const brandCell = el('td', {},
              slug ? el('a', { href: '/b/' + encodeURIComponent(slug), text: r.name }) : r.name,
              r.is_mine ? ' (내 소비)' : '',
              slug ? [' ', extLink(genrankBrandUrl(slug), 'GenRank ↗')] : null
            );
            return el('tr', { class: r.is_mine ? 'mine' : '' },
              el('td', { class: 'num', text: (r.rank === null || r.rank === undefined) ? '–' : String(r.rank) }),
              brandCell,
              el('td', { class: 'num' }, deltaEl(r.delta, r.previous_rank)),
              el('td', { class: 'num', text: r.is_mine ? won(r.my_amount) : '-' })
            );
          }))
        )
      )
    );

    const cites = el('div', { class: 'block' },
      el('h4', { text: 'AI 답변에 인용된 출처 (상위 도메인)' }),
      (cat.citations || []).length
        ? el('div', { class: 'chips' },
            cat.citations.map((d) => el('span', { class: 'chip' },
              el('em', { text: d.domain }), ' · ' + (d.responses || 0) + '답변'
            ))
          )
        : el('div', { class: 'moves-empty', text: '인용 출처 정보가 없습니다.' })
    );

    const foot = el('footer', { class: 'card-foot' },
      el('span', { text: '측정 주 ' + (cat.week_start || report.week_start) + ' 주' }),
      el('span', { 'aria-hidden': 'true', text: '·' }),
      extLink(GENRANK, '출처: GenRank.com'),
      el('span', { 'aria-hidden': 'true', text: '·' }),
      el('span', { text: 'AI 추천 언급 순위이며 품질·판매 순위 아님' })
    );

    return el('article', { class: 'cat-section', 'aria-labelledby': 'cat-' + cat.id },
      head, links, duel, myBrands, surfaces, moves, rankingTable, cites, foot
    );
  }

  // ---------- 결과 뒤 이어서 할 일 ----------
  function nextWeekStart(weekStart) {
    if (!weekStart || !/^\d{4}-\d{2}-\d{2}$/.test(weekStart)) return '';
    const parts = weekStart.split('-').map(Number);
    const d = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2] + 7));
    return d.toISOString().slice(0, 10);
  }

  async function copyText(text, msgEl) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        msgEl.textContent = '복사했습니다.';
        return;
      }
      throw new Error('no clipboard');
    } catch (err) {
      const input = document.querySelector('.share-url');
      if (input) {
        input.focus();
        input.select();
        try {
          document.execCommand('copy');
          msgEl.textContent = '복사했습니다.';
          return;
        } catch (err2) { /* fall through */ }
      }
      msgEl.textContent = '주소를 길게 눌러 복사해 주세요.';
    }
  }

  function renderNextSteps(report) {
    const box = $('nextSteps');
    const cats = report.categories || [];
    const worst = cats.slice().sort((a, b) => (a.top1_share_pct - b.top1_share_pct) || (b.my_total - a.my_total))[0];
    const weekStart = report.week_start || '';
    const nextWeek = nextWeekStart(weekStart);
    const items = [];

    if (worst) {
      items.push(el('li', {},
        el('strong', { text: '가장 어긋난 카테고리: ' + worst.label + '. ' }),
        el('a', { href: '/c/' + encodeURIComponent(worst.id), text: '이 카테고리 순위 자세히' }),
        worst.category_key ? [' · ', extLink(genrankCategoryUrl(worst.category_key), 'GenRank.com에서 전체 순위 보기')] : null
      ));
    }

    items.push(el('li', {},
      el('strong', { text: '카테고리별 순위 페이지: ' }),
      el('span', { class: 'cat-nav inline' }, cats.map((c) =>
        el('a', { href: '/c/' + encodeURIComponent(c.id), text: c.label })
      ))
    ));

    const sharePath = (report.share && report.share.path) || '';
    const shareUrl = sharePath ? location.origin + sharePath : '';
    const shareInput = el('input', { type: 'text', readonly: true, class: 'share-url', value: shareUrl, 'aria-label': '공유 요약 링크' });
    const copyBtn = el('button', { type: 'button', class: 'btn', text: '공유 링크 복사' });
    const copyMsg = el('span', { class: 'share-msg', 'aria-live': 'polite' });
    copyBtn.addEventListener('click', () => copyText(shareUrl, copyMsg));
    items.push(el('li', {},
      el('strong', { text: '요약 링크 공유: ' }),
      el('div', { class: 'share-row' }, shareInput, copyBtn, copyMsg),
      el('p', { class: 'share-note', text: (report.share && report.share.notice) || '입력한 소비 내역은 서버에 저장하지 않습니다. 공유 링크에는 집계 요약 수치만 담깁니다.' })
    ));

    items.push(el('li', {},
      el('strong', { text: '다음 주 다시 보기: ' }),
      (nextWeek ? '다음 측정 주는 ' + nextWeek + '에 시작합니다. ' : '') +
      '이 페이지를 북마크해 두고 새 주 순위가 나오면 다시 확인하세요. ',
      el('a', { href: '/', text: '처음부터 다시 하기' })
    ));

    items.push(el('li', {},
      el('strong', { text: '계산 방법이 궁금하면: ' }),
      el('a', { href: '/how', text: '산식·출처 안내' }),
      ' — 점수·순위·격차 등급·기간·매칭 기준을 적어 두었습니다.'
    ));

    box.replaceChildren(
      el('h2', { id: 'nextTitle', class: 'section-title', text: '이어서 할 일' }),
      el('ol', { class: 'next-list' }, items)
    );
  }

  // ---------- 시작 ----------
  async function boot() {
    $('btnDemo').addEventListener('click', loadDemo);
    $('btnReport').addEventListener('click', requestReport);
    $('btnParseSms').addEventListener('click', parseSms);
    $('periodSelect').addEventListener('change', (event) => {
      const chosen = event.target.options[event.target.selectedIndex];
      if (chosen && chosen.disabled) {
        // 거래가 없는 기간은 선택할 수 없다 — 조용히 전체 기간으로 되돌린다.
        event.target.value = 'all';
        state.period = 'all';
        return;
      }
      state.period = event.target.value || 'all';
      if (state.transactions.length && !state.busy) requestReport();
    });
    $('fileInput').addEventListener('change', (event) => {
      const file = event.target.files && event.target.files[0];
      if (file) parseFile(file);
    });
    try {
      const resp = await fetch('/api/health');
      const health = await resp.json();
      if (health && health.week_start) state.weekStart = health.week_start;
      applyHealth(health);
    } catch (err) {
      $('modeBadge').textContent = '연결 오류';
      $('modeBadge').className = 'badge badge-mode sample';
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
