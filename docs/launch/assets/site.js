(() => {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const el = (tag, cls, html) => { const n = document.createElement(tag); if (cls) n.className = cls; if (html != null) n.innerHTML = html; return n; };
  const EASE = 'cubic-bezier(.2,.7,.2,1)';
  const group = v => String(v).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  const day = (iso, opt) => new Date(iso.length === 10 ? iso + 'T00:00:00Z' : iso).toLocaleDateString('en-US', { timeZone: 'UTC', year: 'numeric', month: 'short', day: 'numeric', ...opt });

  /* Section entrances. Content stays visible if the observer is missing. */
  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add('seen'); io.unobserve(e.target); } }), { rootMargin: '0px 0px -12% 0px' });
    $$('.rv').forEach(n => io.observe(n));
  } else $$('.rv').forEach(n => n.classList.add('seen'));

  /* Arrow-key movement inside a tab list. */
  function tabs(list, choose) {
    const all = $$('[role=tab]', list);
    const go = t => { all.forEach(b => { const on = b === t; b.setAttribute('aria-selected', on); b.tabIndex = on ? 0 : -1; }); choose(t); };
    all.forEach((b, i) => {
      b.addEventListener('click', () => go(b));
      b.addEventListener('keydown', e => {
        const j = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: all.length - 1 }[e.key];
        if (j === undefined) return;
        e.preventDefault(); const t = all[(j + all.length) % all.length]; t.focus(); go(t);
      });
    });
    return go;
  }

  /* ------------------------------------------------------------ workspace */
  const METRICS = [['revenue', 'Revenue'], ['gross_profit', 'Gross profit'], ['operating_income', 'Operating income'], ['net_income', 'Net income'], ['operating_cash_flow', 'Operating cash flow'], ['cash_and_equivalents', 'Cash']];
  const NAMES = Object.assign(Object.fromEntries(METRICS), { cost_of_revenue: 'Cost of revenue', assets: 'Total assets', liabilities: 'Total liabilities', equity: 'Equity' });
  const STATE = { ok: 'Verified', un: 'Unresolved', no: 'Unsupported' };
  const ws = $('#ws'), plot = $('#plot'), cols = $('#cols'), tip = $('#tip'), cross = $('#cross');
  const S = { co: 0, cut: 0, metric: 'revenue', period: null, range: 99 };
  let D, shown = null, tween = 0;

  /* Values are whole dollars. All arithmetic on them is BigInt. */
  const MILLION = 1000000n;
  const inMillions = v => {
    const n = BigInt(v), a = n < 0n ? -n : n, rest = a % MILLION;
    const frac = rest ? '.' + rest.toString().padStart(6, '0').replace(/0+$/, '') : '';
    return (n < 0n ? '−' : '') + group(a / MILLION) + frac;
  };
  const view = (co = S.co, cut = S.cut) => D.companies[co].views[D.cutoffs[cut]];
  const fy = p => 'FY' + p.slice(0, 4);

  /* One cell of Atlas output, as one of three states. */
  function read(metric, period, v = view()) {
    const hit = v.rows[metric][period];
    if (!hit) return { s: 'no', ids: [], values: [] };
    if (typeof hit === 'string') {
      const e = D.evidence[hit];
      return { s: e.quality === 'verified' ? 'ok' : 'un', flagged: e.quality !== 'verified', ids: [hit], values: [e.value] };
    }
    const values = [...new Set(hit.candidates.map(i => D.evidence[i].value))].sort((a, b) => (BigInt(a) < BigInt(b) ? -1 : 1));
    return { s: 'un', ids: hit.candidates, values };
  }
  const text = r => r.s === 'no' ? 'No record' : r.values.map(inMillions).join(' or ');

  function scale(points) {
    const all = points.flatMap(p => p.r.values.map(Number)), hi = Math.max(0, ...all), lo = Math.min(0, ...all);
    if (!all.length) return null;
    const raw = (hi - lo) / 4, mag = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].find(m => m * mag >= raw) * mag;
    const min = Math.floor(lo / step) * step, max = Math.ceil(hi / step) * step, ticks = [];
    for (let i = 0; min + i * step <= max + step / 2; i++) ticks.push(min + i * step);
    return { min, max, ticks, at: v => (v - min) / (max - min) };
  }
  const axis = v => { const b = v / 1e9; return (b < 0 ? '−' : '') + (Math.abs(b) >= 1000 ? +(Math.abs(b) / 1000).toFixed(1) + 'T' : +Math.abs(b).toFixed(1) + (b ? 'B' : '')); };

  function chart() {
    const periods = view().periods.slice(-S.range), points = periods.map(p => ({ p, r: read(S.metric, p) }));
    const sc = scale(points), zero = sc ? sc.at(0) : 0;
    $('#grid').innerHTML = sc ? sc.ticks.map(t => `<i class="${Math.abs(t) < 1 ? 'zero' : ''}" style="bottom:${sc.at(t) * 100}%"></i><span style="top:${(1 - sc.at(t)) * 100}%">${axis(t)}</span>`).join('') : '<i class="zero" style="bottom:0"></i>';
    const key = S.co + '|' + periods.join();
    const fresh = cols.dataset.key !== key;
    if (fresh) {
      cols.dataset.key = key;
      cols.replaceChildren(...periods.map(p => {
        const b = el('button', 'col', `<span class="area"><i class="bar"></i></span><span class="x" data-x="${innerWidth < 700 ? '’' + p.slice(2, 4) : fy(p)}"></span>`);
        b.type = 'button'; b.dataset.p = p;
        return b;
      }));
    }
    points.forEach(({ p, r }, i) => {
      const b = cols.children[i], bar = $('.bar', b), area = $('.area', b), on = p === S.period;
      b.dataset.s = r.s; b.setAttribute('aria-pressed', on); b.tabIndex = on ? 0 : -1;
      b.setAttribute('aria-label', `${fy(p)}, ${r.s === 'no' ? 'no record' : text(r) + ' million dollars'}, ${STATE[r.s]}`);
      $$('.lvl, .none', area).forEach(n => n.remove());
      const to = v => `translateY(${-zero * 100}%) scaleY(${sc ? sc.at(v) - zero : 0})`;
      const target = r.values.length ? Number(r.values[0]) : 0;
      bar.style.transform = to(target);
      if (fresh && !still.matches) bar.animate([{ transform: to(0) }, { transform: to(target) }], { duration: 620, delay: i * 38, easing: EASE, fill: 'backwards' });
      if (r.s === 'un') r.values.forEach(v => { const c = el('i', 'lvl'); c.style.transform = `translateY(${(1 - sc.at(Number(v))) * 100}%)`; c.style.transition = 'none'; area.append(c); if (!still.matches) c.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 350, delay: 320, fill: 'backwards' }); });
      if (r.s === 'no') { const n = el('span', 'none'); n.style.bottom = zero * 100 + '%'; area.append(n); }
    });
    chart.points = points; chart.sc = sc;
    plot.classList.remove('on');
  }

  function figure() {
    const r = read(S.metric, S.period), box = $('#fig'), next = r.s === 'no' ? 'No record' : (r.values.length > 1 ? r.values.map(inMillions).join(' / ') : inMillions(r.values[0]));
    const single = r.values.length === 1 ? Number(r.values[0]) / 1e6 : null, id = ++tween;
    if (shown !== null && single !== null && shown !== single && !still.matches) {
      const from = shown, t0 = performance.now();
      (function step(t) {
        if (id !== tween) return;
        const k = Math.min(1, Math.max(0, (t - t0) / 380)), q = 1 - (1 - k) ** 3;
        if (k < 1) { const n = Math.round(from + (single - from) * q); box.textContent = (n < 0 ? '−' : '') + group(Math.abs(n)); requestAnimationFrame(step); } else box.textContent = next;
      })(t0);
    } else box.textContent = next;
    shown = single;
    $('#fig-unit').textContent = r.s === 'no' ? '' : 'USD millions';
    $('#fig-state').innerHTML = `<i class="g ${r.s}"></i>${STATE[r.s]}`;
    $('#fig-more').textContent = `${NAMES[S.metric]}, year ended ${day(S.period)}`;
    $('#live').textContent = `${D.companies[S.co].name}, ${NAMES[S.metric]}, ${fy(S.period)}: ${r.s === 'no' ? 'no record' : text(r) + ' million dollars'}. ${STATE[r.s]}.`;
  }

  const filing = (co, e) => `https://www.sec.gov/Archives/edgar/data/${Number(co.cik)}/${e.accession.replace(/-/g, '')}/`;
  function record(id, open) {
    const e = D.evidence[id], co = D.companies[S.co];
    return `<details class="rec"${open ? ' open' : ''}><summary><span class="mono">${inMillions(e.value)}</span><span>${esc(e.form)}, ${day(e.available)}</span></summary><dl>
      <dt>Filing</dt><dd class="mono"><a href="${filing(co, e)}">${esc(e.accession)}</a></dd>
      <dt>SEC tag</dt><dd class="mono">${esc(e.tag)}</dd>
      <dt>Period</dt><dd>${e.start ? day(e.start) + ' to ' : 'At '}${day(e.end)}</dd>
      <dt>Public</dt><dd>${e.precision === 'exact' ? esc(e.available.replace('T', ' ').replace('Z', ' UTC')) : day(e.available) + ', date only'}</dd>
      <dt>Evidence</dt><dd class="mono">${esc(id)}</dd></dl></details>`;
  }
  function inspect() {
    const r = read(S.metric, S.period), co = D.companies[S.co], n = r.values.length;
    const why = r.s === 'ok' ? ['Verified', 'Atlas selected one value, and it matches the SEC record below. That confirms the source, not your reading of it.']
      : r.s === 'no' ? ['Unsupported', `Atlas has no ${NAMES[S.metric].toLowerCase()} record for ${co.name} in this period, so it returns nothing. It does not estimate one.`]
      : r.flagged ? ['Unresolved', 'Atlas selected this value but flagged it, because the filing reports conflicting values for this line in at least one period.']
      : ['Unresolved', `Filings report ${n} different values for this period. Atlas lists them and selects none.`];
    const all = r.ids.length, seen = new Set(), ids = r.ids.filter(i => { const v = D.evidence[i].value; return !seen.has(v) && seen.add(v); });
    $('#i-body').innerHTML = `<p class="i-sum"><strong><i class="g ${r.s}"></i>${why[0]}</strong>${esc(why[1])}</p>${ids.map((i, k) => record(i, k === 0)).join('')}${all > ids.length ? `<p class="i-more">${all} records in total. One is shown for each distinct value.</p>` : ''}
      <div class="repro">Reproduce from source, after building the database with <span class="mono">scripts/build_phase9_db.py</span><code>atlas --db var/phase9.db --json asof --cik ${co.cik} --date ${D.cutoffs[S.cut]} --concept ${S.metric}</code></div>`;
  }

  const cellMark = r => r.s === 'ok' ? '' : `<i class="g ${r.s}"></i>`;
  function table() {
    const v = view(), ps = v.periods.slice().reverse();
    $('#table').innerHTML = `<thead><tr><th scope="col"><span class="sr">Metric</span></th>${ps.map(p => `<th scope="col">${fy(p)}</th>`).join('')}</tr></thead><tbody>${METRICS.map(([m, n]) => `<tr><th scope="row">${n}</th>${ps.map(p => {
      const r = read(m, p), t = r.s === 'no' ? 'none' : r.values.length > 1 ? r.values.length + ' values' : inMillions(r.values[0]);
      return `<td><button type="button" data-m="${m}" data-p="${p}" aria-pressed="${m === S.metric && p === S.period}" aria-label="${n}, ${fy(p)}, ${t}${r.values.length > 1 ? ': ' + text(r) : ''}, ${STATE[r.s]}">${cellMark(r)}${t}</button></td>`;
    }).join('')}</tr>`).join('')}</tbody>`;
  }

  /* A tie-out needs one selected value on every line. Otherwise it is not testable. */
  const TIES = [
    { name: 'Revenue − cost = gross profit', total: 'gross_profit', plus: ['revenue'], minus: ['cost_of_revenue'] },
    { name: 'Assets − liabilities = equity', total: 'equity', plus: ['assets'], minus: ['liabilities'] }
  ];
  function tie(t, period, v) {
    const lines = [...t.plus, ...t.minus, t.total].map(m => ({ m, r: read(m, period, v) }));
    const stop = lines.filter(l => l.r.values.length !== 1);
    if (stop.length) return { lines, stop };
    const n = m => BigInt(lines.find(l => l.m === m).r.values[0]), sum = a => a.reduce((x, m) => x + n(m), 0n);
    return { lines, stop, flagged: lines.filter(l => l.r.s === 'un'), diff: sum(t.plus) - sum(t.minus) - n(t.total) };
  }
  function ties() {
    const ps = view().periods.slice().reverse();
    $('#ties').innerHTML = `<thead><tr><th scope="col"><span class="sr">Check</span></th>${ps.map(p => `<th scope="col">${fy(p)}</th>`).join('')}</tr></thead><tbody>${TIES.map(t => `<tr><th scope="row">${t.name}</th>${ps.map(p => {
      const k = tie(t, p);
      if (k.stop.length) return `<td><i class="g ${k.stop.some(l => l.r.s === 'no') ? 'no' : 'un'}"></i>not testable<span class="why">${esc(k.stop.map(l => NAMES[l.m].toLowerCase()).join(', '))}</span></td>`;
      const flag = k.flagged.length ? `<span class="why">${esc(k.flagged.map(l => NAMES[l.m].toLowerCase()).join(', '))} flagged</span>` : '';
      return k.diff === 0n ? '<td><i class="g ok"></i>ties' + flag + '</td>' : `<td><i class="g x"></i>off by ${inMillions(k.diff < 0n ? -k.diff : k.diff)}${flag}</td>`;
    }).join('')}</tr>`).join('')}</tbody>`;
  }

  function sidebar() {
    $$('#companies button').forEach((b, i) => i === S.co ? b.setAttribute('aria-current', 'true') : b.removeAttribute('aria-current'));
    $('#co-select').value = S.co; $('#co-name').textContent = D.companies[S.co].name;
  }
  function render() {
    const ps = view().periods.slice(-S.range);
    if (!ps.includes(S.period)) S.period = ps[ps.length - 1];
    sidebar();
    $$('#metrics button').forEach(b => b.setAttribute('aria-pressed', b.dataset.m === S.metric));
    chart(); figure(); inspect(); table(); ties();
  }
  function panel(open, focus) {
    $('#inspector').hidden = !open; ws.dataset.inspect = open ? 'open' : 'closed';
    $('#open').setAttribute('aria-expanded', open); $('#open').textContent = open ? 'Hide evidence' : 'Show evidence';
    if (focus) (open ? $('#close') : $('#open')).focus({ preventScroll: true });
  }
  /* On narrow screens the panel sits below the chart, so bring it into view. */
  function reveal() {
    const p = $('#inspector');
    if (!p.hidden && p.getBoundingClientRect().top > innerHeight - 160) p.scrollIntoView({ block: 'nearest', behavior: still.matches ? 'auto' : 'smooth' });
  }
  function hover(b) {
    if (!b) return plot.classList.remove('on');
    const { p, r } = chart.points[[...cols.children].indexOf(b)];
    tip.innerHTML = `${fy(p)}${r.values.map(v => `<span class="mono">${inMillions(v)}</span>`).join('') || '<span class="mono">No record</span>'}<i class="g ${r.s}"></i>${STATE[r.s]}`;
    const P = plot.getBoundingClientRect(), B = b.getBoundingClientRect(), H = P.height - 30, top = r.values[r.values.length - 1];
    const y = top !== undefined ? (1 - chart.sc.at(Number(top))) * H : H;
    cross.style.transform = `translateY(${y}px)`; cross.style.visibility = top === undefined ? 'hidden' : '';
    $('span', cross).textContent = top === undefined ? '' : axis(Number(top));
    const right = B.right - P.left + 6, x = right + tip.offsetWidth > P.width ? B.left - P.left - tip.offsetWidth - 6 : right;
    tip.style.transform = `translate(${Math.max(0, x)}px, ${Math.min(Math.max(0, y - 20), H - tip.offsetHeight)}px)`;
    plot.classList.add('on');
  }
  function selectPeriod(p) {
    S.period = p;
    $$('.col', cols).forEach(b => { const on = b.dataset.p === p; b.setAttribute('aria-pressed', on); b.tabIndex = on ? 0 : -1; });
    figure(); inspect(); table();
  }

  function start(data) {
    D = data;
    $('#companies').replaceChildren(...D.companies.map((c, i) => { const b = el('button', '', `<span class="mono">${esc(c.ticker)}</span><span>${esc(c.name)}</span>`); b.type = 'button'; b.addEventListener('click', () => { S.co = i; render(); }); return b; }));
    $('#co-select').innerHTML = D.companies.map((c, i) => `<option value="${i}">${esc(c.name)}</option>`).join('');
    $('#cutoff').innerHTML = D.cutoffs.map((c, i) => `<option value="${i}">${day(c)}</option>`).join('');
    $('#metrics').replaceChildren(...METRICS.map(([m, n]) => { const b = el('button', '', n); b.type = 'button'; b.dataset.m = m; b.addEventListener('click', () => { S.metric = m; render(); }); return b; }));
    $('#co-select').addEventListener('change', e => { S.co = +e.target.value; render(); });
    $('#cutoff').addEventListener('change', e => { S.cut = +e.target.value; render(); });
    $$('[data-range]').forEach(b => b.addEventListener('click', () => { S.range = +b.dataset.range; $$('[data-range]').forEach(o => o.setAttribute('aria-pressed', o === b)); render(); }));
    tabs($('.views'), t => $$('.view').forEach(v => { const on = v.id === t.getAttribute('aria-controls'); v.hidden = !on; v.classList.toggle('swap', on); }));
    $('#side').addEventListener('click', e => { const open = ws.dataset.side !== 'open'; ws.dataset.side = open ? 'open' : 'closed'; e.currentTarget.setAttribute('aria-expanded', open); e.currentTarget.setAttribute('aria-label', open ? 'Collapse company list' : 'Expand company list'); });
    $('#open').addEventListener('click', () => { panel($('#inspector').hidden); reveal(); });
    $('#close').addEventListener('click', () => panel(false, true));
    ws.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('#inspector').hidden) panel(false, $('#inspector').contains(document.activeElement)); });
    cols.addEventListener('click', e => { const b = e.target.closest('.col'); if (b) { selectPeriod(b.dataset.p); panel(true); reveal(); } });
    cols.addEventListener('keydown', e => {
      const all = $$('.col', cols), i = all.indexOf(document.activeElement), j = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: all.length - 1 }[e.key];
      if (i < 0 || j === undefined) return;
      e.preventDefault(); const b = all[Math.min(all.length - 1, Math.max(0, j))];
      selectPeriod(b.dataset.p); b.focus({ preventScroll: true }); hover(b);
    });
    cols.addEventListener('pointermove', e => { if (e.pointerType === 'mouse') hover(e.target.closest('.col')); });
    plot.addEventListener('pointerleave', () => hover(null));
    cols.addEventListener('focusout', () => hover(null));
    $('#table').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; const { m, p } = b.dataset; S.metric = m; S.period = p; if (!view().periods.slice(-S.range).includes(p)) { S.range = 99; $$('[data-range]').forEach(o => o.setAttribute('aria-pressed', o.dataset.range === '99')); } render(); panel(true); reveal(); $(`#table [data-m=${m}][data-p="${p}"]`).focus({ preventScroll: true }); });
    let small = innerWidth < 700;
    addEventListener('resize', () => { if (small !== innerWidth < 700) { small = !small; $$('.x', cols).forEach(x => { const p = x.parentNode.dataset.p; x.dataset.x = small ? '’' + p.slice(2, 4) : fy(p); }); } });
    render(); cases();
  }

  /* ------------------------------------------------------- tie-out section */
  const CASES = [['PEP', '2025-12-27', 1, 'PepsiCo balance sheet'], ['IBM', '2025-12-31', 0, 'IBM gross profit'], ['AAPL', '2026-09-26', 0, 'Apple gross profit'], ['JPM', '2020-12-31', 1, 'JPMorgan balance sheet']];
  function cases() {
    const box = $('#cases');
    box.replaceChildren(...CASES.map((c, i) => { const b = el('button', '', c[3]); b.type = 'button'; b.setAttribute('aria-pressed', i === 0); b.addEventListener('click', () => { $$('button', box).forEach(o => o.setAttribute('aria-pressed', o === b)); show(c); }); return b; }));
    show(CASES[0]);
  }
  function show([ticker, period, which]) {
    const t = TIES[which], v = D.companies.find(c => c.ticker === ticker).views[D.cutoffs[0]], k = tie(t, period, v), get = m => k.lines.find(l => l.m === m).r;
    const big = t.plus[0], parts = [t.minus[0], t.total], num = m => Number(get(m).values[0] || 0), max = Math.max(num(big), num(parts[0]) + num(parts[1]));
    const line = m => `<span>${NAMES[m]}</span><span class="mono">${text(get(m))}</span>`;
    const bar = (m, a) => `<i class="${a}" style="width:${num(m) / max * 100}%"></i>`;
    const stop = [...new Set(k.stop.map(l => NAMES[l.m].toLowerCase()))].join(', ');
    const [glyph, head, val, note] = k.stop.length ? ['un', 'Can’t be tested', '', `Filings disagree on ${stop}, so Atlas selects no value to test.`]
      : k.diff === 0n ? ['ok', 'Ties exactly', '0', 'The lines add up to the dollar as filed.']
      : ['x', 'Does not tie', inMillions(k.diff < 0n ? -k.diff : k.diff), which ? 'The equity line is tagged StockholdersEquity, which leaves out noncontrolling interests. Atlas marks that figure unresolved, so treat this result as provisional.' : 'The filing reports whole millions, so a gap of 1 is consistent with rounding.'];
    $('#tie').innerHTML = `<p class="quiet" style="margin-bottom:18px;font-size:14.5px">Year ended ${day(period)}, USD millions</p><div class="bars"><div class="row">${line(big)}<div class="track" aria-hidden="true">${bar(big, 'a')}</div></div>
      <div class="row">${line(parts[0])}${line(parts[1])}<div class="track" aria-hidden="true">${bar(parts[0], '')}${bar(parts[1], '')}</div></div></div>
      <div class="gap" role="status"><strong><i class="g ${glyph}"></i>${head}</strong><span class="mono">${val && val !== '0' ? 'gap ' + val : val}</span></div><p class="hint">${note}</p>`;
    if (!still.matches) $$('#tie .track i').forEach((b, i) => b.animate([{ transform: 'scaleX(0)' }, { transform: 'none' }], { duration: 520, delay: i * 90, easing: EASE, fill: 'backwards' }));
  }

  fetch('data/workspace.json').then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(start)
    .catch(() => { $('#fig').textContent = 'Demo data didn’t load'; $('#fig-more').textContent = 'Reload the page to try again.'; $$('#ws button, #ws select').forEach(b => { b.disabled = true; }); $('#tie').textContent = 'These examples use the same data, which didn’t load.'; });

  /* ------------------------------------------------------- claim to cells */
  const CLAIMS = { total: [['t'], 'Row “Total net sales”, column 2026'], growth: [['t', 'p'], '478,834 ÷ 416,161 − 1 = 15.06%'], foot: [['l', 't'], '254,098 + 37,929 + 27,929 + 35,577 + 123,301 = 478,834'] };
  function claim(k) {
    const [keys, work] = CLAIMS[k];
    $$('[data-claim]').forEach(b => b.setAttribute('aria-pressed', b.dataset.claim === k));
    $$('#doc td').forEach((td, i) => { const on = keys.includes(td.dataset.c); td.style.transitionDelay = on && k === 'foot' ? i * 28 + 'ms' : ''; td.classList.toggle('lit', on); });
    $('#work').textContent = work;
  }
  $$('[data-claim]').forEach(b => b.addEventListener('click', () => claim(b.dataset.claim))); claim('total');

  /* ------------------------- certificate check, on the real fixture bytes */
  const PIN = 'f42bebc428eea3bd06e0e5d5319ff6ca244df20e1a4cd74784127036654cc5ae', BOUND = '34,229';
  const page = v => `<html><body>
<p>Item 8. Financial Statements</p>
<p>CONSOLIDATED STATEMENTS OF INCOME</p>
<p>(In millions)</p>
<table>
<tr><td>Year</td><td>2022</td><td>2021</td></tr>
<tr><td>Net sales</td><td>${v}</td><td>35,355</td></tr>
<tr><td>Cost of sales</td><td>21,000</td><td>21,500</td></tr>
<tr><td>Gross profit</td><td>13,229</td><td>13,855</td></tr>
</table></body></html>`;
  const src = $('#src'), clm = $('#clm'), value = s => /^(\d{1,3}(,\d{3})*|\d+)$/.test(s.trim()) ? BigInt(s.replace(/,/g, '')) : null;
  let turn = 0, was = [];
  async function check() {
    const id = ++turn, s = src.value, c = clm.value; let hash = '';
    try { hash = [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(page(s))))].map(b => b.toString(16).padStart(2, '0')).join(''); } catch (e) { /* reported below */ }
    if (id !== turn) return;
    const okHash = hash === PIN, okCell = s === BOUND, okSum = value(c) === value(BOUND);
    const diff = [...hash].map((h, i) => h === PIN[i] ? h : `<b>${h}</b>`).join('') || 'not available in this browser';
    const rows = [
      [okHash, okHash ? 'File is unchanged since it was pinned' : hash ? 'File has changed since it was pinned' : 'File hash could not be computed', `<span class="hash">pinned ${PIN}</span><span class="hash">now&nbsp;&nbsp;&nbsp; ${diff}</span>`],
      [okCell, okCell ? 'Cell still reads 34,229' : `Cell should read 34,229 and now reads ${esc(s) || 'nothing'}`, ''],
      [okSum, okSum ? 'Claim matches the value recomputed from its source' : `Claim is ${esc(c) || 'empty'}, but recomputing gives 34,229`, '']];
    $('#checks').innerHTML = rows.map(([ok, t, x]) => `<li><i class="g ${ok ? 'ok' : 'x'}" role="img" aria-label="${ok ? 'Pass' : 'Fail'}"></i><div>${t}${x}</div></li>`).join('');
    if (!still.matches) $$('#checks .g').forEach((g, i) => { if (was.length && was[i] !== rows[i][0]) g.animate([{ transform: 'scale(2)', opacity: 0 }, { transform: 'none', opacity: 1 }], { duration: 300, easing: EASE }); });
    was = rows.map(r => r[0]);
    const all = okHash && okCell && okSum;
    $('#verdict').textContent = all ? 'Source verified' : 'Invalid'; $('#v-glyph').className = 'g ' + (all ? 'ok' : 'x');
    src.classList.toggle('off', !okCell); clm.classList.toggle('off', !okSum);
  }
  [src, clm].forEach(i => i.addEventListener('input', check));
  $$('[data-try]').forEach(b => b.addEventListener('click', () => { src.value = b.dataset.try === 'source' ? '34,999' : BOUND; clm.value = b.dataset.try === 'claim' ? '34,999' : BOUND; check(); }));
  check();

  /* --------------------------------------------------------- point in time */
  const T0 = Date.UTC(2024, 3, 1), DAY = 864e5, SPAN = 182, A = (Date.parse('2024-05-01T16:05:12Z') - T0) / DAY, B = (Date.parse('2024-08-14T16:02:00Z') - T0) / DAY, when = $('#when');
  $('#ev-a').style.left = A / SPAN * 100 + '%'; $('#ev-b').style.left = B / SPAN * 100 + '%';
  let last = '';
  function asof() {
    const d = +when.value, date = day(new Date(T0 + d * DAY).toISOString(), { month: 'long' });
    $('#a-date').textContent = date; when.setAttribute('aria-valuetext', date);
    $('#fill').style.transform = `scaleX(${d / SPAN})`;
    $('#ev-a').classList.toggle('pub', d >= A); $('#ev-b').classList.toggle('pub', d >= B);
    const [v, why] = d < A ? ['No answer', 'Nothing had been filed for the quarter.'] : d < B ? ['100,000,000', 'Original 10-Q. One later record is not yet available.'] : ['92,000,000', 'Amended 10-Q/A, linked to the original, which stays on record.'];
    const out = $('#a-val'); out.textContent = v; $('#a-why').textContent = why;
    if (last && last !== v && !still.matches) out.animate([{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }], { duration: 260, easing: EASE });
    last = v;
  }
  when.addEventListener('input', asof); asof();

  /* --------------------------------------------------------------- install */
  const k = s => `<span class="k">${s}</span>`, f = s => `<span class="f">${s}</span>`, str = s => `<span class="s">${s}</span>`, note = s => `<span class="c">${s}</span>`;
  const CODE = {
    install: [$('#code code').innerHTML, $('#code-note').textContent],
    ask: [`${k('atlas')} ${f('--db')} var/demo.db ${f('--json')} asof \\\n  ${f('--cik')} 0000320193 ${f('--date')} 2024-12-01 ${f('--concept')} revenue\n\n${note('# from the last record returned')}\n${note('# "value": "391035000000"')}\n${note('# "evidence_id": "EV-da629b4520aa515e99090a1e"')}`, 'Apple’s fiscal 2024 revenue. The workspace on this page shows the same evidence ID.', 'atlas --db var/demo.db --json asof --cik 0000320193 --date 2024-12-01 --concept revenue'],
    mcp: [`{\n  ${str('"mcpServers"')}: {\n    ${str('"atlas"')}: {\n      ${str('"command"')}: ${str('"atlas"')},\n      ${str('"args"')}: [${str('"mcp"')}, ${str('"--db-path"')}, ${str('"/abs/path/demo.db"')}]\n    }\n  }\n}`, 'Seventeen local tools, read-only by default. Financial values come with their source, or a refusal.']
  };
  let active = 'install';
  tabs($('.code-bar'), t => { active = t.dataset.code; $('#code code').innerHTML = CODE[active][0]; $('#code-note').textContent = CODE[active][1]; $('#code').setAttribute('aria-labelledby', t.id); });
  $('#copy').addEventListener('click', async e => {
    const b = e.currentTarget;
    try { await navigator.clipboard.writeText(CODE[active][2] || $('#code code').textContent); b.textContent = 'Copied'; }
    catch (_) { getSelection().selectAllChildren($('#code code')); b.textContent = 'Selected'; }
    setTimeout(() => { b.textContent = 'Copy'; }, 1800);
  });
})();
