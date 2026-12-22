'use strict';

(function () {
  const state = {
    transactions: [],
    source: 'none',
    sourceLabel: '',
    report: null,
    busy: false,
  };

  const $ = (id) => document.getElementById(id);
  const numFmt = new Intl.NumberFormat('ko-KR');
  const won = (n) => numFmt.format(Math.round(Number(n) || 0)) + '원';
  const pct = (n) => Math.round(Number(n) || 0) + '%';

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
    for (const child of children.flat(3)) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child.nodeType ? child : document.createTextNode(String(child)));
    }
    return node;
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
    } else {
      modeBadge.textContent = '실시간 GenRank API';
      modeBadge.className = 'badge badge-mode live';
    }
    const week = health.week_start ? '측정 주 ' + health.week_start + ' 주' : '측정 주 확인 대기';
    $('weekBadge').textContent = week;
    $('footerWeek').textContent = week;
    if (health.sample_note) {
      addBanner('sample', health.sample_note);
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
    clearError();
    renderTxSummary();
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
  async function requestReport() {
    if (!state.transactions.length || state.busy) return;
    clearError();
    $('banners').replaceChildren();
    setBusy(true, '주간 스냅샷과 내 소비를 맞춰 보는 중…');
    try {
      const resp = await fetch('/api/report', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ transactions: state.transactions, source: state.source }),
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) throw new Error(apiErrorMessage(data, resp.status));
      state.report = data;
      renderReport(data);
    } catch (err) {
      showError('리포트를 만들지 못했습니다.', err.message || String(err));
    } finally {
      setBusy(false);
    }
  }

  // ---------- 렌더링 ----------
  function statCard(k, v, s, cls) {
    return el('div', { class: 'sum-card' + (cls ? ' ' + cls : '') },
      el('div', { class: 'k', text: k }),
      el('div', { class: 'v', text: v }),
      s ? el('div', { class: 's' }, s) : null
    );
  }

  function renderReport(report) {
    const banners = $('banners');
    banners.replaceChildren();
    if (report.data_notice) addBanner('sample', report.data_notice);
    if (report.stale) {
      addBanner('stale', '이번 주 데이터를 새로 받지 못해 직전 주 측정(' + report.week_start + ')을 표시합니다.');
    }
    (report.warnings || []).forEach((w) => addBanner('warn', '일부 데이터 경고: ' + w));

    const week = report.week_start || '-';
    $('weekBadge').textContent = '측정 주 ' + week + ' 주';
    $('footerWeek').textContent = '측정 주 ' + week + ' 주';

    // 요약 카드
    const s = report.summary || {};
    const period = s.period ? s.period.from + ' ~ ' + s.period.to : '';
    const gapPill = el('span', { class: 'pill ' + (s.gap_level || ''), text: s.gap_label || '' });
    const sum = $('summaryCards');
    sum.replaceChildren(
      statCard('전체 지출 합계', won(s.total_expense), '지출 ' + (s.expense_count || 0) + '건 · ' + period),
      statCard('분석 카테고리', (s.categories_analyzed || 0) + '개', '내 소비가 잡힌 카테고리'),
      statCard('AI 1위 브랜드 정렬도', pct(s.top1_alignment_pct), el('span', {}, '분석 대상 지출 ' + won(s.weighted_expense) + ' 기준 · AI 6곳이 1위로 꼽은 브랜드에 쓴 비중 ', gapPill), 'accent'),
      statCard('AI 상위 3개 브랜드 정렬도', pct(s.top3_alignment_pct), '분석 대상 지출 ' + won(s.weighted_expense) + ' 기준 · 상위 3개 브랜드에 쓴 비중'),
      statCard('격차 큰 카테고리', (s.gap_category_count || 0) + '곳', 'AI 1위 브랜드 지출 20% 미만')
    );

    // 3줄 요약
    const ins = $('insights');
    ins.replaceChildren(
      el('h3', { text: '한눈에 보는 요약' }),
      el('ul', {}, (report.insights || []).map((line) => el('li', { text: line })))
    );

    // 카테고리 카드
    const grid = $('categoryCards');
    grid.replaceChildren();
    (report.categories || []).forEach((cat) => grid.append(renderCategory(cat, report, s)));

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

    $('report').hidden = false;
    $('report').scrollIntoView({ behavior: 'smooth', block: 'start' });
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
    const head = el('header', { class: 'cat-head' },
      el('div', {},
        el('h3', { text: cat.label }),
        el('div', { class: 'sub', text: '내 지출 ' + won(cat.my_total) + ' · 전체의 ' + pct(cat.share_of_total_pct) + ' · ' + cat.transaction_count + '건' })
      ),
      el('span', { class: 'pill ' + (cat.top1_share_pct < 20 ? 'medium' : ''), text: cat.top1_share_pct < 20 ? '격차 큼' : '비교' })
    );

    let duel;
    if (top1) {
      duel = el('div', { class: 'duel' },
        el('div', { class: 'duel-row ai' },
          el('span', { class: 'duel-label', text: cat.top1_tied ? 'AI 6곳 종합 공동 1위' : 'AI 6곳 종합 1위' }),
          el('span', { class: 'duel-value' }, top1Label, ' ', cat.top1_tied ? null : deltaEl(top1.delta, top1.previous_rank))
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
        (cat.my_brands || []).slice(0, 6).map((b) =>
          el('li', {},
            el('span', { class: 'name' }, b.name),
            el('span', { class: 'meta' },
              won(b.amount) + ' · ' + pct(b.share_pct) + ' · ',
              b.rank ? ['AI ' + b.rank + '위 ', deltaEl(b.delta, b.previous_rank)] : 'AI 순위권 밖'
            )
          )
        )
      )
    );

    const surfaces = el('div', { class: 'block' },
      el('h4', {},
        'AI 서비스별 1위 ',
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
          return el('span', { class: cls },
            el('em', { text: s.surface }), ' → ', s.brand || s.label || '측정된 언급 없음'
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
      el('table', { class: 'rank-table' },
        el('thead', {}, el('tr', {},
          el('th', { text: '순위' }), el('th', { text: '브랜드' }), el('th', { text: '변동' }), el('th', { text: '내 지출' })
        )),
        el('tbody', {}, (cat.rankings || []).map((r) =>
          el('tr', { class: r.is_mine ? 'mine' : '' },
            el('td', { class: 'num', text: (r.rank === null || r.rank === undefined) ? '–' : String(r.rank) }),
            el('td', { text: r.name + (r.is_mine ? ' (내 소비)' : '') }),
            el('td', { class: 'num' }, deltaEl(r.delta, r.previous_rank)),
            el('td', { class: 'num', text: r.is_mine ? won(r.my_amount) : '-' })
          )
        ))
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
      el('a', { href: 'https://www.genrank.com', target: '_blank', rel: 'noopener', text: '출처: GenRank.com' }),
      el('span', { 'aria-hidden': 'true', text: '·' }),
      el('span', { text: 'AI 추천 언급 순위이며 품질·판매 순위 아님' })
    );

    return el('article', { class: 'cat-card', 'aria-label': cat.label + ' 격차 카드' },
      head, duel, myBrands, surfaces, moves, rankingTable, cites, foot
    );
  }

  // ---------- 시작 ----------
  async function boot() {
    $('btnDemo').addEventListener('click', loadDemo);
    $('btnReport').addEventListener('click', requestReport);
    $('btnParseSms').addEventListener('click', parseSms);
    $('fileInput').addEventListener('change', (event) => {
      const file = event.target.files && event.target.files[0];
      if (file) parseFile(file);
    });
    try {
      const resp = await fetch('/api/health');
      const health = await resp.json();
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
