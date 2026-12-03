/* FT Terminal — open-source, free-data market terminal. No build step, no dependencies. */
(() => {
'use strict';

const PREVIEW = !!window.__PREVIEW__;
const D = {};
const FILES = ['meta', 'macro', 'yield_curve', 'rates', 'auctions', 'fomc', 'filings', 'liquidity', 'cot', 'ecb', 'fed_news', 'econ_calendar', 'imports', 'static/futures'];
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const store = {
  get(k, d) { try { const v = localStorage.getItem('ft.' + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem('ft.' + k, JSON.stringify(v)); } catch { /* storage unavailable */ } },
};
let state = { ticker: store.get('ticker', 'AAPL') };
let charts = [];

// ------------------------------------------------------------------ data
const BUST = Math.floor(Date.now() / 300000);
async function loadData() {
  if (window.__DATA__) { Object.assign(D, window.__DATA__); return; }
  const bust = BUST;
  await Promise.all(FILES.map(async f => {
    try {
      const r = await fetch(`data/${f}.json?v=${bust}`);
      if (r.ok) D[f.replace('static/', '')] = await r.json();
    } catch { /* missing file: view shows a notice */ }
  }));
}
const localImports = () => store.get('imports', []);
const allSeries = () => [...(D.macro?.series || []), ...(D.ecb?.series || []), ...(D.imports?.series || []), ...localImports()];
const series = id => allSeries().find(s => s.id === id);
// Every SEC-registered ticker: per-ticker files built by scripts/universe.py (data/u/), loaded on demand.
const U = { co: {}, idx: null, idxP: null, comp: {}, wire: undefined };
const normT = t => String(t || '').toUpperCase().replace(/^[A-Z]+:/, '').replace(/[./]/g, '-');
const inWatch = t => (D.filings?.companies || []).some(c => c.ticker === normT(t));
function loadIdx() {
  if (PREVIEW) return Promise.resolve(null);
  if (!U.idxP) U.idxP = fetch(`data/u/tickers.json?v=${BUST}`).then(r => r.ok ? r.json() : null).then(j => { U.idx = j ? new Map(j.rows.map(r => [r[0], r])) : null; return U.idx; }).catch(() => null);
  return U.idxP;
}
async function loadCo(t) {
  const T = normT(t);
  if (PREVIEW || T in U.co) return U.co[T];
  try { const r = await fetch(`data/u/co/${encodeURIComponent(T)}.json?v=${BUST}`); U.co[T] = r.ok ? await r.json() : null; } catch { U.co[T] = null; }
  return U.co[T];
}
const company = t => (D.filings?.companies || []).find(c => c.ticker === normT(t)) || U.co[normT(t)]?.co || null;
const ownRec = t => D.ownership?.companies?.[normT(t)] || U.co[normT(t)]?.own || null;
const splcRec = t => D.splc?.companies?.[normT(t)] || U.co[normT(t)]?.splc || null;
const coSrc = t => inWatch(t) ? src(D.filings) : src({ source: 'SEC EDGAR bulk data (submissions + XBRL companyfacts)', source_url: 'https://www.sec.gov/search-filings/edgar-application-programming-interfaces', updated: U.co[normT(t)]?.built });
// Why a ticker has no company data: not an SEC registrant, or the all-company files aren't built yet.
function coMissing(t) {
  const T = normT(t);
  if (U.idx && !U.idx.has(T)) return `<b>${esc(T)}</b> isn't a ticker on the SEC's company list, so there are no SEC filings to show. Foreign listings that don't file with the SEC aren't covered; charts and quotes still work in <a data-go="GP ${esc(T)}" href="#">GP</a>. If this is a U.S. stock, check the symbol (share classes use a dash, e.g. BRK-B).`;
  if (U.idx && U.idx.has(T)) return `<b>${esc(T)}</b> (${esc(U.idx.get(T)[1])}) is on the SEC list, but its file hasn't been built yet. The all-company build fills in over its first few runs; type <a data-go="SRC" href="#">SRC</a> for progress.`;
  return `Company data for <b>${esc(T)}</b> isn't available yet. The all-company files are built by the scheduled pipeline; type <a data-go="SRC" href="#">SRC</a> for status.`;
}
const rate = type => (D.rates?.rates || []).find(r => r.type === type);

// ------------------------------------------------------------------ formatting
const num = (v, d = 2) => v == null || isNaN(v) ? '—' : Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
const cls = v => v == null || Math.abs(v) < 1e-9 ? 'flat' : v > 0 ? 'up' : 'down';
const sign = v => (v > 0 ? '+' : '');
function fmtVal(v, units) {
  if (v == null) return '—';
  switch (units) {
    case '%': return num(v, 2) + '%';
    case 'pp': return num(v, 2);
    case 'k': return num(v, 0) + 'k';
    case '$bn': return '$' + num(v, 0) + 'bn';
    case '$/bbl': return '$' + num(v, 2);
    case '$/gal': return '$' + num(v, 3);
    case 'fx': return num(v, 4);
    case 'mbbl': return num(v, 1) + 'm bbl';
    default: return num(v, 2);
  }
}
function fmtChg(v, units) {
  if (v == null) return '—';
  if (units === '%' || units === 'pp') return sign(v) + Math.round(v * 100) + 'bp';
  if (units === 'k') return sign(v) + num(v, 0) + 'k';
  if (units === '$bn') return sign(v) + num(v, 0) + 'bn';
  if (units === 'mbbl') return sign(v) + num(v, 1) + 'm';
  if (units === 'fx') return sign(v) + num(v, 4);
  return sign(v) + num(v, 2);
}
function fmtUSD(v) {
  if (v == null) return '—';
  const a = Math.abs(v), s = v < 0 ? '-' : '';
  if (a >= 1e12) return s + '$' + num(a / 1e12, 2) + 'T';
  if (a >= 1e9) return s + '$' + num(a / 1e9, 2) + 'B';
  if (a >= 1e6) return s + '$' + num(a / 1e6, 1) + 'M';
  return s + '$' + num(a, 0);
}
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function fdate(iso, style = 'short') {
  if (!iso) return '—';
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  if (style === 'my') return `${MON[m - 1]} ${String(y).slice(2)}`;
  if (style === 'mdy') return `${MON[m - 1]} ${d}, ${y}`;
  return `${MON[m - 1]} ${d}`;
}
const ago = iso => { if (!iso) return '—'; const h = (Date.now() - new Date(iso)) / 36e5; return h < 1 ? 'just now' : h < 48 ? Math.round(h) + 'h ago' : Math.round(h / 24) + 'd ago'; };
const daysUntil = iso => Math.ceil((new Date(iso + 'T12:00:00') - new Date()) / 864e5);

// ------------------------------------------------------------------ charts (SVG, no library)
function chart(el, opts) { charts.push({ el, opts }); drawChart(el, opts); }
function drawChart(el, o) {
  const W = Math.max(260, el.clientWidth || 600), H = o.height || 240;
  const m = { l: 6, r: 52, t: 12, b: 22 };
  const lines = o.series.filter(s => s.data && s.data.length);
  if (!lines.length) { el.innerHTML = '<div class="note">No data yet.</div>'; return; }
  const isCat = o.x === 'cat';
  const cats = isCat ? o.categories : null;
  const xv = p => isCat ? cats.indexOf(p[0]) : Date.parse(p[0]);
  let xs = [], ys = [];
  lines.forEach(s => s.data.forEach(p => { if (p[1] != null) { xs.push(xv(p)); ys.push(p[1]); } }));
  if (o.zero) ys.push(0);
  let x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  if (isCat) { x0 = 0; x1 = cats.length - 1; }
  if (y0 === y1) { y0 -= 1; y1 += 1; }
  const pad = (y1 - y0) * 0.08; y0 -= pad; y1 += pad;
  const X = x => m.l + (x - x0) / ((x1 - x0) || 1) * (W - m.l - m.r);
  const Y = y => m.t + (1 - (y - y0) / (y1 - y0)) * (H - m.t - m.b);
  // nice y ticks
  const span = y1 - y0, raw = span / 5, mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map(k => k * mag).find(s => s >= raw) || raw;
  const m10 = Math.floor(Math.log10(step)); let dec = Math.max(0, -m10); if (Math.abs(step / Math.pow(10, m10) - 2.5) < 1e-9) dec += 1;
  let g = '';
  for (let t = Math.ceil(y0 / step) * step; t <= y1; t += step) {
    g += `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(t)}" y2="${Y(t)}" stroke="#1e1e1e"/>`;
    g += `<text x="${W - m.r + 6}" y="${Y(t) + 4}" fill="#8a8a8a" font-size="11">${(o.yFmt || (v => num(v, dec)))(t)}</text>`;
  }
  if (o.zero && y0 < 0 && y1 > 0) g += `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(0)}" y2="${Y(0)}" stroke="#555" stroke-dasharray="3 3"/>`;
  // x labels
  if (isCat) {
    const every = Math.ceil(cats.length / Math.max(2, Math.floor(W / 60)));
    cats.forEach((c, i) => { if (i % every === 0 || i === cats.length - 1) g += `<text x="${X(i)}" y="${H - 6}" fill="#8a8a8a" font-size="11" text-anchor="middle">${esc(o.catLabel ? o.catLabel(c) : c)}</text>`; });
  } else {
    const n = Math.max(2, Math.min(6, Math.floor(W / 110)));
    const longSpan = (x1 - x0) > 6 * 365 * 864e5;
    for (let i = 0; i <= n; i++) {
      const t = x0 + (x1 - x0) * i / n, d = new Date(t).toISOString().slice(0, 10);
      const anchor = i === 0 ? 'start' : i === n ? 'end' : 'middle';
      g += `<text x="${X(t)}" y="${H - 6}" fill="#8a8a8a" font-size="11" text-anchor="${anchor}">${longSpan ? d.slice(0, 4) : fdate(d, 'my')}</text>`;
    }
  }
  const paths = lines.map((s, i) => {
    const pts = s.data.filter(p => p[1] != null).map(p => `${X(xv(p)).toFixed(1)},${Y(p[1]).toFixed(1)}`);
    const col = s.color || `var(--c${(i % 4) + 1})`;
    const dots = isCat ? s.data.filter(p => p[1] != null).map(p => `<circle cx="${X(xv(p))}" cy="${Y(p[1])}" r="2.5" fill="${col}"/>`).join('') : '';
    return `<polyline fill="none" stroke="${col}" stroke-width="${s.width || 1.6}" ${s.dash ? 'stroke-dasharray="4 3"' : ''} points="${pts.join(' ')}"/>${dots}`;
  }).join('');
  el.innerHTML = `<div class="chart"><svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}">${g}${paths}
    <line class="xh" y1="${m.t}" y2="${H - m.b}" stroke="#666" visibility="hidden"/><rect x="${m.l}" y="0" width="${W - m.l - m.r}" height="${H}" fill="transparent"/></svg><div class="tip"></div></div>`
    + (lines.length > 1 || o.legend ? `<div class="legend">${lines.map((s, i) => `<span><i style="background:${s.color || `var(--c${(i % 4) + 1})`}"></i>${esc(s.name)}</span>`).join('')}</div>` : '');
  const svg = el.querySelector('svg'), tip = el.querySelector('.tip'), xh = el.querySelector('.xh');
  const base = lines[0].data;
  const move = ev => {
    const r = svg.getBoundingClientRect(), px = (ev.touches ? ev.touches[0].clientX : ev.clientX) - r.left;
    const xval = x0 + (px - m.l) / (W - m.l - m.r) * (x1 - x0);
    let best = 0, bd = Infinity;
    base.forEach((p, i) => { const dd = Math.abs(xv(p) - xval); if (dd < bd) { bd = dd; best = i; } });
    const key = base[best][0];
    xh.setAttribute('x1', X(xv(base[best]))); xh.setAttribute('x2', X(xv(base[best]))); xh.setAttribute('visibility', 'visible');
    const vals = lines.map(s => { const p = s.data.find(q => q[0] === key) || nearest(s.data, xv(base[best]), xv); return p && p[1] != null ? `${lines.length > 1 ? esc(s.name) + ' ' : ''}<b>${(o.tipFmt || (v => num(v, 2)))(p[1])}</b>` : ''; }).filter(Boolean);
    tip.innerHTML = `<span class="muted">${isCat ? esc(key) : fdate(key, 'mdy')}</span> ${vals.join(' · ')}`;
  };
  svg.addEventListener('pointermove', move);
  svg.addEventListener('touchmove', move, { passive: true });
  svg.addEventListener('pointerleave', () => { xh.setAttribute('visibility', 'hidden'); tip.innerHTML = ''; });
}
function nearest(data, x, xv) { let b = null, bd = Infinity; data.forEach(p => { const d = Math.abs(xv(p) - x); if (d < bd) { bd = d; b = p; } }); return b; }
function spark(data, w = 90, h = 22) {
  if (!data || data.length < 2) return '';
  const ys = data.map(p => p[1]), lo = Math.min(...ys), hi = Math.max(...ys) || 1;
  const pts = data.map((p, i) => `${(i / (data.length - 1) * w).toFixed(1)},${(h - 2 - (p[1] - lo) / ((hi - lo) || 1) * (h - 4)).toFixed(1)}`).join(' ');
  const col = ys[ys.length - 1] >= ys[0] ? 'var(--up)' : 'var(--down)';
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><polyline fill="none" stroke="${col}" stroke-width="1.2" points="${pts}"/></svg>`;
}
const lastYears = (data, yrs) => { if (!data?.length) return []; const cut = new Date(Date.parse(data[data.length - 1][0]) - yrs * 365.25 * 864e5).toISOString().slice(0, 10); return data.filter(p => p[0] >= cut); };

// ------------------------------------------------------------------ TradingView widgets (free embeds)
const TV_LABEL = { 'advanced-chart': 'Interactive price chart', 'market-overview': 'World markets overview', 'stock-heatmap': 'S&P 500 heatmap', screener: 'Equity screener',
  'forex-cross-rates': 'FX cross-rate matrix', timeline: 'Market headlines', events: 'Economic calendar', 'symbol-info': 'Live quote', 'symbol-profile': 'Company profile', financials: 'Fundamentals', 'ticker-tape': 'Ticker tape' };
function tv(el, name, cfg) {
  if (!el) return;
  if (PREVIEW) {
    const sym = cfg && cfg.symbol ? String(cfg.symbol) : '';
    el.style.height = 'auto'; el.style.minHeight = '0';
    el.innerHTML = `<div class="livecard"><div><b>${esc(TV_LABEL[name] || 'Live market data')}</b> streams live from TradingView on the hosted terminal.</div>
      <a href="${sym ? 'https://www.tradingview.com/chart/?symbol=' + encodeURIComponent(sym) : 'https://www.tradingview.com/markets/'}" target="_blank" rel="noopener">Open ${sym ? esc(sym) + ' ' : ''}on TradingView ↗</a></div>`;
    return;
  }
  el.innerHTML = '';
  const w = document.createElement('div'); w.className = 'tradingview-widget-container'; w.style.cssText = 'height:100%;width:100%';
  const inner = document.createElement('div'); inner.className = 'tradingview-widget-container__widget'; inner.style.cssText = 'height:calc(100% - 20px);width:100%';
  const cp = document.createElement('div'); cp.className = 'tradingview-widget-copyright note';
  cp.innerHTML = '<a href="https://www.tradingview.com/" rel="noopener nofollow" target="_blank">Market data by TradingView</a>';
  const s = document.createElement('script'); s.async = true;
  s.src = `https://s3.tradingview.com/external-embedding/embed-widget-${name}.js`;
  s.textContent = JSON.stringify(Object.assign({ colorTheme: 'dark', isTransparent: true, locale: 'en' }, cfg));
  w.append(inner, cp, s); el.appendChild(w);
}
const TAPE = [
  ['FOREXCOM:SPXUSD', 'S&P 500'], ['FOREXCOM:NSXUSD', 'Nasdaq 100'], ['FOREXCOM:DJI', 'Dow'], ['TVC:US10Y', 'UST 10Y'],
  ['TVC:US02Y', 'UST 2Y'], ['TVC:DXY', 'DXY'], ['TVC:VIX', 'VIX'], ['TVC:USOIL', 'WTI'], ['TVC:GOLD', 'Gold'],
  ['FX_IDC:EURUSD', 'EURUSD'], ['FX:USDJPY', 'USDJPY'], ['BITSTAMP:BTCUSD', 'BTC'],
];
const OVERVIEW_TABS = [
  { title: 'Indices', symbols: [['FOREXCOM:SPXUSD', 'S&P 500'], ['FOREXCOM:NSXUSD', 'Nasdaq 100'], ['FOREXCOM:DJI', 'Dow 30'], ['INDEX:NKY', 'Nikkei 225'], ['INDEX:DEU40', 'DAX'], ['FOREXCOM:UKXGBP', 'FTSE 100']] },
  { title: 'Rates', symbols: [['TVC:US02Y', 'UST 2Y'], ['TVC:US10Y', 'UST 10Y'], ['TVC:US30Y', 'UST 30Y'], ['CBOT:ZN1!', '10Y Note Fut'], ['CBOT:ZB1!', 'T-Bond Fut'], ['EUREX:FGBL1!', 'Bund Fut']] },
  { title: 'Futures', symbols: [['CME_MINI:ES1!', 'E-mini S&P'], ['NYMEX:CL1!', 'WTI Crude'], ['NYMEX:NG1!', 'Nat Gas'], ['COMEX:GC1!', 'Gold'], ['COMEX:HG1!', 'Copper'], ['CBOT:ZC1!', 'Corn']] },
  { title: 'FX', symbols: [['FX:EURUSD', 'EURUSD'], ['FX:USDJPY', 'USDJPY'], ['FX:GBPUSD', 'GBPUSD'], ['FX:USDCAD', 'USDCAD'], ['FX:AUDUSD', 'AUDUSD'], ['FX:USDCNH', 'USDCNH']] },
].map(t => ({ title: t.title, symbols: t.symbols.map(([s, d]) => ({ s, d })) }));

// ------------------------------------------------------------------ helpers for views
function panel(title, body = '', { cls = '', foot = '', right = '', id = '', style = '' } = {}) {
  return `<section class="panel ${cls}" ${id ? `id="${id}"` : ''} ${style ? `style="${style}"` : ''}><h2><span>${title}</span>${right ? `<small>${right}</small>` : ''}</h2><div class="body">${body}</div>${foot ? `<div class="foot">${foot}</div>` : ''}</section>`;
}
const src = (d) => d ? `Source: <a href="${esc(d.source_url || '#')}" target="_blank" rel="noopener">${esc(d.source)}</a> · updated ${ago(d.updated)}` : 'Data file not built yet — run the pipeline (see SRC).';
const head = (t, sub = '') => `<div class="viewhead"><h1>${t}</h1><span class="sub">${sub}</span></div>`;
const missing = what => `<div class="err">No ${what} data yet. The scheduled pipeline builds it; type SRC for status.</div>`;
function tile(id, label) {
  const s = series(id); if (!s) return '';
  return `<div class="tile" data-go="S ${id}"><div class="n">${esc(label || s.name)}</div><div class="v">${fmtVal(s.last, s.units)}</div>
    <div class="c"><span class="${cls(s.chg_1m)}">${fmtChg(s.chg_1m, s.units)}</span> <span class="muted">1M · ${fdate(s.last_date)}</span></div></div>`;
}
function tickerLinks(t) {
  const T = encodeURIComponent(t.toUpperCase().replace(/^.*:/, ''));
  return `<div class="links">
    <a href="https://www.sec.gov/edgar/browse/?CIK=${T}" target="_blank" rel="noopener">SEC EDGAR</a>
    <a href="https://finviz.com/quote.ashx?t=${T}" target="_blank" rel="noopener">Finviz</a>
    <a href="https://www.koyfin.com/" target="_blank" rel="noopener">Koyfin</a>
    <a href="https://www.tradingview.com/symbols/${T}/" target="_blank" rel="noopener">TradingView</a>
    <a href="https://www.investing.com/search/?q=${T}" target="_blank" rel="noopener">Investing.com</a>
  </div>`;
}

// ------------------------------------------------------------------ views
const V = {};

V.MAIN = (el) => {
  const c = D.yield_curve, f = D.fomc, a = D.auctions;
  const next = f?.meetings?.find(m => m.end >= new Date().toISOString().slice(0, 10));
  const effr = rate('EFFR'), sofr = rate('SOFR');
  const prints = (D.macro?.series || []).filter(s => s.freq === 'M' || s.freq === 'Q').sort((x, y) => y.last_date.localeCompare(x.last_date)).slice(0, 8);
  const filings = (D.filings?.companies || []).flatMap(co => co.filings.slice(0, 6).map(x => ({ ...x, t: co.ticker }))).sort((x, y) => y.filed.localeCompare(x.filed)).slice(0, 10);
  el.innerHTML = (D.meta?.demo ? `<div class="banner"><b>Sample data.</b> This shareable demo uses illustrative numbers and fictional companies (Acme, Globex, Initech). The live build pulls FRED, Treasury, Fed, SEC, CFTC, ECB and IMF data automatically. <a href="#" data-tour="1">What is this?</a></div>` : '')
  + head('MAIN', 'Market monitor')
  + `<div class="grid">`
  + panel('START HERE', quickLaunch(), { cls: 'full' })
  + panel('KEY RATES & MARKETS', D.macro ? `<div class="tiles">${[['DGS2', 'UST 2Y'], ['DGS10', 'UST 10Y'], ['DGS30', 'UST 30Y'], ['T10Y2Y', '2s10s'], ['SOFR'], ['DFF', 'Fed Funds Eff'], ['BAMLC0A0CM', 'IG OAS'], ['BAMLH0A0HYM2', 'HY OAS'], ['VIXCLS', 'VIX'], ['DCOILWTICO', 'WTI'], ['DTWEXBGS', 'USD Broad'], ['MORTGAGE30US', '30Y Mortgage']].map(([i, l]) => tile(i, l)).join('')}</div>` : missing('FRED'), { cls: 'span2', foot: src(D.macro) })
  + panel('POLICY', `<dl class="kv">
      <dt>Target range</dt><dd class="amber">${effr?.targetRateFrom != null ? num(effr.targetRateFrom) + '–' + num(effr.targetRateTo) + '%' : '—'}</dd>
      <dt>EFFR</dt><dd>${effr ? num(effr.percentRate) + '% <span class="muted">' + fdate(effr.effectiveDate) + '</span>' : '—'}</dd>
      <dt>SOFR</dt><dd>${sofr ? num(sofr.percentRate) + '% <span class="muted">' + fdate(sofr.effectiveDate) + '</span>' : '—'}</dd>
      <dt>Next FOMC</dt><dd>${next ? `${fdate(next.start)}–${+next.end.slice(8)} <span class="muted">(${daysUntil(next.end)}d)</span> ${next.sep ? '<span class="pill sep">SEP</span>' : ''}` : '—'}</dd>
    </dl><div style="margin-top:10px" class="links"><a data-go="FED" href="#fed">FED ›</a><a href="https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool.html" target="_blank" rel="noopener">CME FedWatch</a></div>`, { foot: src(D.rates) })
  + panel('UST CURVE', '<div id="m-curve"></div>', { right: c ? 'as of ' + fdate(c.as_of) : '', foot: src(c) })
  + (PREVIEW ? '' : panel('MARKETS · LIVE', '<div id="m-ov" class="tv" style="height:420px"></div>', { cls: 'span2' }))
  + panel('TREASURY AUCTIONS · NEXT', a ? auctionTable(a.upcoming.slice(0, 7), true) : missing('auction'), { foot: src(a), right: '<a data-go="AUC" href="#auc">AUC ›</a>' })
  + panel('LATEST MACRO PRINTS', prints.length ? `<div class="tablewrap"><table><tr><th>Series</th><th class="r">Last</th><th class="r">Prior</th><th class="r">Period</th></tr>${prints.map(s => `<tr class="click" data-go="S ${s.id}"><td>${esc(s.name)}</td><td class="r">${fmtVal(s.last, s.units)}</td><td class="r muted">${fmtVal(s.prev, s.units)}</td><td class="r muted">${fdate(s.last_date, 'my')}</td></tr>`).join('')}</table></div>` : missing('FRED'), { foot: src(D.macro) })
  + panel('WATCHLIST FILINGS', filings.length ? filingTable(filings, true) : missing('EDGAR'), { cls: 'span2', foot: src(D.filings) })
  + panel('POSITIONING · CFTC', D.cot ? `<table><tr><th>Market</th><th class="r">Spec net</th><th class="r">w/w</th><th>3Y pctl</th></tr>${D.cot.markets.filter(x => ['13874A', '043602', '099741', '067651', '088691', '134741'].includes(x.code)).map(x => `<tr class="click" data-go="COT ${x.code}"><td>${esc(x.label)}</td><td class="r ${cls(x.spec_net)}">${fmtK(x.spec_net)}</td><td class="r ${cls(x.spec_chg)}">${fmtK(x.spec_chg)}</td><td>${pctBar(x.spec_percentile)}</td></tr>`).join('')}</table>` : missing('CFTC'), { right: '<a data-go="COT" href="#cot">COT ›</a>', foot: src(D.cot) })
  + panel('INSIDER & 5%+ HOLDER WIRE', '<div id="m-ins" class="note">Loading…</div>', { right: '<a data-go="INS" href="#ins">INS ›</a>', cls: 'span2' })
  + panel('LATEST FROM THE FED', D.fed_news ? `<table>${D.fed_news.items.slice(0, 6).map(i => `<tr><td class="muted" style="width:1%">${i.date ? fdate(i.date.slice(0, 10)) : ''}</td><td style="white-space:normal"><a href="${esc(i.link)}" target="_blank" rel="noopener">${esc(i.title)}</a></td></tr>`).join('')}</table>` : missing('Fed RSS'), { foot: src(D.fed_news) })
  + (PREVIEW ? '' : panel('NEWS · LIVE', '<div id="m-news" class="tv" style="height:460px"></div>'))
  + `</div>`;
  if (c) curveChart($('#m-curve', el), c, ['Latest', '1M ago'], 210);
  ensureData([['ownership', 'data/ownership.json']]).then(() => { const box = $('#m-ins', el); if (box) box.outerHTML = D.ownership ? wireTable(wireRows().slice(0, 8), true) : missing('ownership'); });
  tv($('#m-ov', el), 'market-overview', { dateRange: '12M', showChart: true, width: '100%', height: '100%', showSymbolLogo: true, tabs: OVERVIEW_TABS });
  tv($('#m-news', el), 'timeline', { feedMode: 'all_symbols', displayMode: 'regular', width: '100%', height: '100%' });
};

V.GP = (el, t) => {
  if (PREVIEW) {
    const syms = [['SP:SPX', 'S&P 500'], ['NASDAQ:NDX', 'Nasdaq 100'], ['TVC:US10Y', 'UST 10Y yield'], ['TVC:US02Y', 'UST 2Y yield'], ['TVC:DXY', 'US Dollar Index'],
      ['TVC:USOIL', 'WTI crude'], ['TVC:UKOIL', 'Brent crude'], ['TVC:GOLD', 'Gold'], ['FX:EURUSD', 'EURUSD'], ['TVC:VIX', 'VIX']];
    el.innerHTML = head('GP', 'Price charts') + `<div class="grid">${panel('LIVE CHARTS', `<div class="livecard" style="margin-bottom:10px"><div><b>Interactive price charts</b> stream live from TradingView on the hosted terminal. In this demo, open them directly:</div></div>
      <div class="fncards">${syms.map(([sym, n]) => `<a class="fncard" style="text-decoration:none;color:var(--text)" href="https://www.tradingview.com/chart/?symbol=${encodeURIComponent(sym)}" target="_blank" rel="noopener"><b>${esc(n)}</b><span class="muted">${esc(sym)} ↗</span></a>`).join('')}</div>`, { cls: 'full' })}</div>`;
    return;
  }
  el.innerHTML = head(`GP ${esc(t)}`, 'Price chart · type another ticker or use the symbol box in the chart')
    + `<div class="grid">${panel(esc(t), '<div id="gp" class="tv" style="height:calc(100vh - 260px);min-height:420px"></div>', { cls: 'full', foot: tickerLinks(t) })}</div>`;
  tv($('#gp', el), 'advanced-chart', { autosize: true, symbol: t, interval: 'D', timezone: 'America/Chicago', theme: 'dark', style: '1', allow_symbol_change: true, hide_side_toolbar: false, calendar: false, withdateranges: true, details: true, support_host: 'https://www.tradingview.com' });
};

V.DES = (el, t) => {
  const co = company(t);
  el.innerHTML = head(`DES ${esc(t)}`, co ? esc(co.name) : 'Description')
  + `<div class="grid">`
  + (PREVIEW ? panel('COMPANY SCREENS', `<div class="fncards">${[['FA', 'Financial statements'], ['OWN', 'Holders & insiders'], ['SPLC', 'Supply chain'], ['CF', 'SEC filings']].map(([f, d]) => `<div class="fncard" data-go="${f} ${esc(t)}"><b>${f}</b>${d}</div>`).join('')}</div>`, { cls: 'full' })
    : panel('QUOTE', '<div id="d-info" class="tv" style="min-height:190px;height:190px"></div>', { cls: 'full' }) + panel('CHART', '<div id="d-ch" class="tv" style="height:420px"></div>', { cls: 'span2' }))
  + panel('SEC PROFILE', co ? `<dl class="kv">
      <dt>Name</dt><dd>${esc(co.name)}</dd><dt>CIK</dt><dd>${esc(co.cik)}</dd>
      <dt>Industry</dt><dd>${esc(co.sic_desc || '—')} <span class="muted">SIC ${esc(co.sic || '')}</span></dd>
      <dt>Exchange</dt><dd>${esc(co.exchange || '—')}</dd><dt>FY end</dt><dd>${co.fiscal_year_end ? MON[+co.fiscal_year_end.slice(0, 2) - 1] + ' ' + +co.fiscal_year_end.slice(2) : '—'}</dd>
      <dt>Incorporated</dt><dd>${esc(co.state_inc || '—')}</dd></dl>${keyFin(co)}`
      : `<div class="note">${coMissing(t)}</div>`,
      { foot: co ? coSrc(t) : '' })
  + panel('RECENT FILINGS', co ? filingTable(co.filings.slice(0, 8)) : `<a href="https://www.sec.gov/edgar/browse/?CIK=${encodeURIComponent(t)}" target="_blank" rel="noopener">Open ${esc(t)} on EDGAR ›</a>`, { right: co ? `<a data-go="CF ${esc(t)}" href="#cf-${esc(t.toLowerCase())}">CF ›</a>` : '' })
  + (PREVIEW ? '' : panel('PROFILE', '<div id="d-prof" class="tv" style="height:380px"></div>') + panel('FUNDAMENTALS (TradingView)', '<div id="d-fin" class="tv" style="height:480px"></div>'))
  + panel('LINKS', tickerLinks(t))
  + `</div>`;
  tv($('#d-info', el), 'symbol-info', { symbol: t, width: '100%' });
  tv($('#d-ch', el), 'advanced-chart', { autosize: true, symbol: t, interval: 'D', timezone: 'America/Chicago', theme: 'dark', style: '1', allow_symbol_change: false, hide_top_toolbar: true, support_host: 'https://www.tradingview.com' });
  tv($('#d-prof', el), 'symbol-profile', { symbol: t, width: '100%', height: '100%' });
  tv($('#d-fin', el), 'financials', { symbol: t, displayMode: 'regular', width: '100%', height: '100%' });
};

function finSeries(co, key, mode) { return Object.fromEntries((co.financials?.[key]?.[mode] || []).map(r => [r[0], r[1]])); }
function keyFin(co) {
  const last = k => { const a = co.financials?.[k]?.annual || []; return a.length ? a[a.length - 1] : null; };
  const rev = last('revenue'), ni = last('net_income'), eps = last('eps_diluted'), cfo = last('cfo'), capex = last('capex'), cash = last('cash'), debt = last('lt_debt');
  if (!rev && !ni) return '';
  return `<div style="margin-top:10px" class="note">Latest fiscal year (10-K${rev ? ', period ended ' + fdate(rev[0], 'mdy') : ''})</div><dl class="kv">
    <dt>Revenue</dt><dd>${fmtUSD(rev?.[1])}</dd><dt>Net income</dt><dd>${fmtUSD(ni?.[1])}</dd>
    <dt>Diluted EPS</dt><dd>${eps ? '$' + num(eps[1]) : '—'}</dd>
    <dt>Free cash flow</dt><dd>${cfo && capex ? fmtUSD(cfo[1] - capex[1]) : '—'}</dd>
    <dt>Cash</dt><dd>${fmtUSD(cash?.[1])}</dd><dt>LT debt</dt><dd>${fmtUSD(debt?.[1])}</dd></dl>
    <div class="links" style="margin-top:8px"><a data-go="FA ${esc(co.ticker)}" href="#fa-${esc(co.ticker.toLowerCase())}">FA › financials</a><a data-go="OWN ${esc(co.ticker)}" href="#own-${esc(co.ticker.toLowerCase())}">OWN › holders</a><a data-go="SPLC ${esc(co.ticker)}" href="#splc-${esc(co.ticker.toLowerCase())}">SPLC › supply chain</a></div>`;
}

V.FA = (el, t, mode = 'annual') => {
  const co = company(t);
  if (!co) { el.innerHTML = head(`FA ${esc(t)}`) + `<div class="panel"><div class="body note">${coMissing(t)}</div></div>`; return; }
  if (!Object.keys(co.financials || {}).length) { el.innerHTML = head(`FA ${esc(t)}`, esc(co.name)) + `<div class="panel"><div class="body note">${esc(co.name)} has no US-GAAP XBRL financials in SEC data. That's typical for funds, trusts, shell companies and foreign issuers reporting under IFRS. Try <a data-go="CF ${esc(t)}" href="#">CF</a> for its filings or <a data-go="DES ${esc(t)}" href="#">DES</a> for TradingView fundamentals.</div></div>`; return; }
  const F = k => finSeries(co, k, mode);
  const rev = F('revenue'), ni = F('net_income'), oi = F('operating_income'), eps = F('eps_diluted'), cfo = F('cfo'), capex = F('capex');
  const cash = F('cash'), assets = F('total_assets'), debt = F('lt_debt'), eq = F('equity');
  const cols = [...new Set([...Object.keys(rev), ...Object.keys(ni)])].sort().slice(mode === 'annual' ? -5 : -8);
  const pct = (a, b) => a != null && b ? (a / b * 100) : null;
  const prevCol = c => { const i = cols.indexOf(c); return i > 0 ? cols[i - 1] : null; };
  const rows = [
    ['Revenue', c => fmtUSD(rev[c])],
    ...(mode === 'annual' ? [['  Growth YoY', c => { const p = prevCol(c); const g = p && rev[p] ? (rev[c] / rev[p] - 1) * 100 : null; return g == null ? '—' : `<span class="${cls(g)}">${sign(g)}${num(g, 1)}%</span>`; }]] : []),
    ['Operating income', c => fmtUSD(oi[c])], ['  Operating margin', c => { const v = pct(oi[c], rev[c]); return v == null ? '—' : num(v, 1) + '%'; }],
    ['Net income', c => fmtUSD(ni[c])], ['  Net margin', c => { const v = pct(ni[c], rev[c]); return v == null ? '—' : num(v, 1) + '%'; }],
    ['Diluted EPS', c => eps[c] == null ? '—' : '$' + num(eps[c])],
    ['Cash from operations', c => fmtUSD(cfo[c])], ['Capex', c => fmtUSD(capex[c] == null ? null : -capex[c])],
    ['Free cash flow', c => cfo[c] != null && capex[c] != null ? fmtUSD(cfo[c] - capex[c]) : '—'],
    ['Cash & equivalents', c => fmtUSD(cash[c])], ['Total assets', c => fmtUSD(assets[c])],
    ['Long-term debt', c => fmtUSD(debt[c])], ["Shareholders' equity", c => fmtUSD(eq[c])],
  ];
  const tags = Object.entries(co.financials).filter(([, v]) => v.tag).map(([k, v]) => `${k}=${v.tag}`).join(', ');
  el.innerHTML = head(`FA ${esc(t)}`, esc(co.name))
    + `<div class="tabs"><button class="${mode === 'annual' ? 'on' : ''}" data-fa="annual">Annual</button><button class="${mode === 'quarterly' ? 'on' : ''}" data-fa="quarterly">Quarterly</button></div>`
    + `<div class="grid">`
    + panel('FINANCIALS · SEC XBRL', `<div class="tablewrap"><table><tr><th>Period ended</th>${cols.map(c => `<th class="r">${fdate(c, 'my')}</th>`).join('')}</tr>${rows.map(([n, f]) => `<tr><td class="${n.startsWith('  ') ? 'muted' : ''}">${esc(n.trim())}</td>${cols.map(c => `<td class="r">${f(c)}</td>`).join('')}</tr>`).join('')}</table></div>
      <div class="note" style="margin-top:8px">Quarterly columns show discrete 3-month periods as filed in 10-Qs; fiscal Q4 is usually only reported inside the 10-K. Balance-sheet items appear where a filing reports that period-end date.</div>`, { cls: 'full', foot: `${coSrc(t)} · XBRL tags: ${esc(tags)}` })
    + panel('REVENUE vs NET INCOME', '<div id="fa-ch"></div>', { cls: 'full' })
    + `</div>`;
  chart($('#fa-ch', el), { height: 220, series: [{ name: 'Revenue', data: cols.map(c => [c, rev[c] ?? null]) }, { name: 'Net income', data: cols.map(c => [c, ni[c] ?? null]) }], yFmt: v => fmtUSD(v).replace('.00', ''), tipFmt: fmtUSD, zero: true });
  el.querySelectorAll('.tablewrap').forEach(w => { w.scrollLeft = w.scrollWidth; }); // newest period visible on phones
  el.querySelectorAll('[data-fa]').forEach(b => b.onclick = () => { charts = []; V.FA(el, t, b.dataset.fa); });
};

function filingTable(list, withTicker = false) {
  return `<div class="tablewrap"><table><tr>${withTicker ? '<th>Tkr</th>' : ''}<th>Filed</th><th>Form</th><th>Period</th><th>Detail</th></tr>${list.map(f => `<tr>
    ${withTicker ? `<td><a data-go="DES ${esc(f.t)}" href="#des-${esc(f.t.toLowerCase())}">${esc(f.t)}</a></td>` : ''}
    <td>${fdate(f.filed, 'mdy')}</td><td><a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.form)}</a></td>
    <td class="muted">${f.period ? fdate(f.period, 'my') : ''}</td><td class="muted">${esc(f.items ? 'Items ' + f.items : (f.desc || ''))}</td></tr>`).join('')}</table></div>`;
}
V.CF = (el, t) => {
  const co = company(t);
  el.innerHTML = head(`CF ${esc(t)}`, co ? esc(co.name) + ' · SEC filings' : 'SEC filings')
    + `<div class="grid">${panel('FILINGS', co ? filingTable(co.filings) : `<div class="note">${coMissing(t)}</div>`, { cls: 'full', foot: co ? `${coSrc(t)} · <a href="${esc(co.edgar_url)}" target="_blank" rel="noopener">Full EDGAR history</a>` : '' })}
      ${panel('SEARCH EDGAR', `<div class="links"><a href="https://www.sec.gov/edgar/browse/?CIK=${encodeURIComponent(t)}" target="_blank" rel="noopener">Company filings</a><a href="https://www.sec.gov/edgar/search/#/q=%22${encodeURIComponent(t)}%22" target="_blank" rel="noopener">Full-text search</a><a href="https://www.sec.gov/cgi-bin/own-disp?action=getissuer&CIK=${co ? co.cik : ''}" target="_blank" rel="noopener">Insider (Form 4)</a></div>`)}</div>`;
};

V.MACRO = (el) => {
  const all = D.macro?.series || [];
  if (!all.length) { el.innerHTML = head('ECST', 'Economic statistics') + missing('FRED'); return; }
  const groups = [...new Set(all.map(s => s.group))];
  el.innerHTML = head('ECST', 'Economic statistics · FRED · tap a row for its chart')
    + `<div class="grid">${panel('US MACRO DASHBOARD', `<div class="tablewrap"><table><tr><th>Series</th><th class="r">Last</th><th class="r hide-sm">Date</th><th class="r">1M Δ</th><th class="r">1Y Δ</th><th class="hide-sm">1Y</th></tr>
      ${groups.map(g => `<tr class="group-row"><td colspan="6">${esc(g.toUpperCase())}</td></tr>` + all.filter(s => s.group === g).map(s => `<tr class="click" data-go="S ${s.id}">
        <td>${esc(s.name)}</td><td class="r">${fmtVal(s.last, s.units)}</td><td class="r muted hide-sm">${fdate(s.last_date, s.freq === 'D' || s.freq === 'W' ? 'short' : 'my')}</td>
        <td class="r ${cls(s.chg_1m)}">${fmtChg(s.chg_1m, s.units)}</td><td class="r ${cls(s.chg_1y)}">${fmtChg(s.chg_1y, s.units)}</td><td class="hide-sm">${spark(lastYears(s.history, 1))}</td></tr>`).join('')).join('')}
      </table></div>`, { cls: 'full', foot: src(D.macro) + (D.macro.errors?.length ? ` · <span class="down">${D.macro.errors.length} series failed last run</span>` : '') })}</div>`;
};

V.S = (el, id, yrs = 2) => {
  const s = series(String(id).toUpperCase());
  if (!s) { el.innerHTML = head(esc(id)) + `<div class="err">Series ${esc(id)} isn't in the pipeline. Add it to FRED_SERIES in scripts/config.py.</div>`; return; }
  const h1y = lastYears(s.history, 1).map(p => p[1]);
  el.innerHTML = head(esc(s.name), `${esc(s.id)} · FRED · ${({ D: 'daily', W: 'weekly', M: 'monthly', Q: 'quarterly' })[s.freq]}${s.transform ? ' · ' + (s.transform === 'yoy' ? 'YoY % computed from index' : 'change vs prior') : ''}`)
    + `<div class="tabs">${[1, 2, 5, 10].map(y => `<button class="${y === yrs ? 'on' : ''}" data-yrs="${y}">${y}Y</button>`).join('')}</div>`
    + `<div class="grid">${panel(esc(s.name), '<div id="s-ch"></div>', { cls: 'span2', foot: `${src(D.macro)} · <a href="https://fred.stlouisfed.org/series/${esc(s.id)}" target="_blank" rel="noopener">fred.stlouisfed.org/series/${esc(s.id)}</a>` })}
      ${panel('STATS', `<div class="big">${fmtVal(s.last, s.units)}</div><div class="muted">${fdate(s.last_date, 'mdy')}</div><dl class="kv" style="margin-top:10px">
        <dt>Prior</dt><dd>${fmtVal(s.prev, s.units)}</dd><dt>1M change</dt><dd class="${cls(s.chg_1m)}">${fmtChg(s.chg_1m, s.units)}</dd>
        <dt>1Y change</dt><dd class="${cls(s.chg_1y)}">${fmtChg(s.chg_1y, s.units)}</dd>
        <dt>1Y high</dt><dd>${fmtVal(h1y.length ? Math.max(...h1y) : null, s.units)}</dd><dt>1Y low</dt><dd>${fmtVal(h1y.length ? Math.min(...h1y) : null, s.units)}</dd></dl>`)}</div>`;
  chart($('#s-ch', el), { height: 300, series: [{ name: s.name, data: lastYears(s.history, yrs) }], tipFmt: v => fmtVal(v, s.units), zero: s.units === 'pp' || s.transform === 'diff' });
  el.querySelectorAll('[data-yrs]').forEach(b => b.onclick = () => { charts = []; V.S(el, id, +b.dataset.yrs); });
};

function curveChart(el, c, labels, h) {
  const snaps = c.snapshots.filter(s => labels.includes(s.label));
  chart(el, { x: 'cat', categories: c.tenors.filter(t => snaps.some(s => s.points.some(p => p[0] === t))), catLabel: t => t.replace(' Mo', 'M').replace(' Yr', 'Y'), height: h,
    series: snaps.map((s, i) => ({ name: `${s.label} (${fdate(s.date)})`, data: s.points, dash: i > 0, color: ['var(--c1)', 'var(--c2)', 'var(--c3)', '#777'][i] })), tipFmt: v => num(v, 2) + '%', legend: true });
}
V.YC = (el) => {
  const c = D.yield_curve;
  if (!c) { el.innerHTML = head('YC', 'Treasury curve') + missing('yield curve'); return; }
  const L = c.snapshots.find(s => s.label === 'Latest'), get = (s, t) => s?.points.find(p => p[0] === t)?.[1];
  el.innerHTML = head('YC', `US Treasury par yield curve · as of ${fdate(c.as_of, 'mdy')}`)
    + `<div class="grid">${panel('CURVE', '<div id="yc"></div>', { cls: 'span2', foot: src(c) })}
      ${panel('TENORS', `<div class="tablewrap"><table><tr><th>Tenor</th>${c.snapshots.map(s => `<th class="r">${esc(s.label)}</th>`).join('')}<th class="r">Δ1M</th></tr>
        ${c.tenors.filter(t => get(L, t) != null).map(t => { const m1 = get(c.snapshots.find(s => s.label === '1M ago'), t), d = m1 == null ? null : get(L, t) - m1;
          return `<tr><td>${t}</td>${c.snapshots.map(s => `<td class="r">${num(get(s, t), 2)}</td>`).join('')}<td class="r ${cls(d)}">${d == null ? '—' : sign(d) + Math.round(d * 100) + 'bp'}</td></tr>`; }).join('')}</table></div>`)}
      ${panel('2s10s & 3M10Y SPREADS (pp)', '<div id="yc-sp"></div>', { cls: 'full', foot: 'Computed from the same Treasury par curve.' })}</div>`;
  curveChart($('#yc', el), c, ['Latest', '1W ago', '1M ago', '1Y ago'], 300);
  chart($('#yc-sp', el), { height: 220, zero: true, series: [{ name: '10Y − 2Y', data: c.spread_history.map(r => [r[0], r[1]]) }, { name: '10Y − 3M', data: c.spread_history.map(r => [r[0], r[2]]) }], tipFmt: v => num(v, 2) });
};

V.FED = (el) => {
  const f = D.fomc, today = new Date().toISOString().slice(0, 10);
  const next = f?.meetings?.find(m => m.end >= today), effr = rate('EFFR');
  el.innerHTML = head('FED', 'Monetary policy · FOMC · reference rates')
    + `<div class="grid">`
    + panel('NEXT FOMC', next ? `<div class="big">${fdate(next.start)}–${+next.end.slice(8)}</div><div>${daysUntil(next.end)} days · decision ${fdate(next.end, 'mdy')} ${next.sep ? '<span class="pill sep">SEP / dot plot</span>' : ''}</div>
        <dl class="kv" style="margin-top:10px"><dt>Target range</dt><dd class="amber">${effr?.targetRateFrom != null ? num(effr.targetRateFrom) + '–' + num(effr.targetRateTo) + '%' : '—'}</dd><dt>EFFR</dt><dd>${effr ? num(effr.percentRate) + '%' : '—'}</dd></dl>
        <div class="links" style="margin-top:10px"><a href="https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool.html" target="_blank" rel="noopener">CME FedWatch (market odds)</a><a href="https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm" target="_blank" rel="noopener">Statements & minutes</a></div>` : missing('FOMC'), { foot: src(f) })
    + panel('FOMC CALENDAR', f ? `<table><tr><th>Meeting</th><th></th><th class="r">Days</th></tr>${f.meetings.map(m => `<tr class="${m.end < today ? 'muted' : ''}"><td>${fdate(m.start, 'mdy').replace(/, \d{4}/, '')}–${+m.end.slice(8)}, ${m.end.slice(0, 4)}</td><td>${m.sep ? '<span class="pill sep">SEP</span>' : ''}</td><td class="r">${m.end < today ? '' : daysUntil(m.end)}</td></tr>`).join('')}</table><div class="note" style="margin-top:6px">${esc(f.note)}</div>` : missing('FOMC'))
    + panel('NY FED REFERENCE RATES', D.rates ? `<div class="tablewrap"><table><tr><th>Rate</th><th class="r">%</th><th class="r">1st–99th pct</th><th class="r">Vol $bn</th><th class="r">Date</th></tr>
        ${D.rates.rates.filter(r => r.percentRate != null).map(r => `<tr><td class="amber">${esc(r.type)}</td><td class="r">${num(r.percentRate)}</td><td class="r muted">${num(r.percentPercentile1)}–${num(r.percentPercentile99)}</td><td class="r">${num(r.volumeInBillions, 0)}</td><td class="r muted">${fdate(r.effectiveDate)}</td></tr>`).join('')}</table></div>
        ${(() => { const ai = rate('SOFRAI'); return ai ? `<div class="note" style="margin-top:6px">SOFR averages: 30d ${num(ai.average30day, 4)} · 90d ${num(ai.average90day, 4)} · 180d ${num(ai.average180day, 4)} · index ${num(ai.index, 8)}</div>` : ''; })()}` : missing('NY Fed'), { foot: src(D.rates) })
    + panel('LATEST FROM THE FED', D.fed_news ? `<table>${D.fed_news.items.slice(0, 12).map(i => `<tr><td class="muted" style="width:1%">${i.date ? fdate(i.date.slice(0, 10)) : ''}</td><td style="white-space:normal"><span class="pill${i.kind === 'Press' && /monetary/i.test(i.category) ? ' sep' : ''}">${esc(i.kind)}</span> <a href="${esc(i.link)}" target="_blank" rel="noopener">${esc(i.title)}</a></td></tr>`).join('')}</table>` : missing('Fed RSS'), { cls: 'span2', foot: src(D.fed_news) })
    + panel('FED FUNDS vs SOFR', '<div id="f-r"></div>', { cls: 'span2', foot: src(D.macro) })
    + panel('BALANCE SHEET ($bn)', '<div id="f-bs"></div>', { foot: '<a href="https://www.federalreserve.gov/releases/h41/" target="_blank" rel="noopener">H.4.1 release</a>' })
    + panel('ON RRP ($bn)', '<div id="f-rrp"></div>', { foot: '<a href="https://www.newyorkfed.org/markets/desk-operations/reverse-repo" target="_blank" rel="noopener">NY Fed RRP ops</a>' })
    + `</div>`;
  const s = (id, y = 3) => lastYears(series(id)?.history, y);
  chart($('#f-r', el), { height: 230, series: [{ name: 'Fed Funds Eff', data: s('DFF') }, { name: 'SOFR', data: s('SOFR') }], tipFmt: v => num(v, 2) + '%' });
  chart($('#f-bs', el), { height: 200, series: [{ name: 'Total assets', data: s('WALCL', 5) }], tipFmt: v => '$' + num(v, 0) + 'bn', yFmt: v => num(v, 0) });
  chart($('#f-rrp', el), { height: 200, series: [{ name: 'ON RRP', data: s('RRPONTSYD', 3) }], tipFmt: v => '$' + num(v, 0) + 'bn', yFmt: v => num(v, 0) });
};

function auctionTable(list, compact = false) {
  if (!list.length) return '<div class="note">No auctions scheduled in the feed.</div>';
  return `<div class="tablewrap"><table><tr><th>Auction</th><th>Security</th>${compact ? '' : '<th>CUSIP</th><th>Issue</th>'}<th class="r">Size</th></tr>${list.map(a => `<tr>
    <td>${fdate(a.auction_date)}</td><td>${esc(a.security_term)} ${esc(a.security_type)}${a.reopening === 'Yes' ? ' <span class="pill">reopen</span>' : ''}</td>
    ${compact ? '' : `<td class="muted">${esc(a.cusip || '')}</td><td class="muted">${fdate(a.issue_date)}</td>`}<td class="r">${a.offering_amt ? fmtUSD(a.offering_amt) : '<span class="muted">TBA</span>'}</td></tr>`).join('')}</table></div>`;
}
V.AUC = (el) => {
  const a = D.auctions;
  if (!a) { el.innerHTML = head('AUC', 'Treasury auctions') + missing('auction'); return; }
  const pct = (x, r) => x != null && r.total_accepted ? num(x / r.total_accepted * 100, 1) + '%' : '—';
  el.innerHTML = head('AUC', 'US Treasury auctions · announced schedule and results')
    + `<div class="grid">${panel('UPCOMING', (a.upcoming_note ? `<div class="note" style="margin-bottom:6px">${esc(a.upcoming_note)}</div>` : '') + auctionTable(a.upcoming), { foot: src(a) + ' · <a href="https://www.treasurydirect.gov/auctions/upcoming/" target="_blank" rel="noopener">TreasuryDirect</a>' })}
    ${panel('RECENT RESULTS', `<div class="tablewrap"><table><tr><th>Date</th><th>Security</th><th class="r">Stop</th><th class="r">Bid/Cov</th><th class="r">Indirect</th><th class="r">Direct</th><th class="r">Dealer</th><th class="r">Size</th></tr>
      ${a.results.map(r => { const y = r.high_yield ?? r.high_investment_rate ?? r.high_discnt_rate; return `<tr><td>${fdate(r.auction_date)}</td><td>${esc(r.security_term)} ${esc(r.security_type)}</td>
      <td class="r amber">${y == null ? '—' : num(y, 3) + '%'}</td><td class="r">${num(r.bid_to_cover_ratio, 2)}</td><td class="r">${pct(r.indirect_bidder_accepted, r)}</td><td class="r">${pct(r.direct_bidder_accepted, r)}</td><td class="r">${pct(r.primary_dealer_accepted, r)}</td><td class="r">${fmtUSD(r.total_accepted || r.offering_amt)}</td></tr>`; }).join('')}</table></div>
      <div class="note" style="margin-top:6px">Stop = high yield (coupons), high investment rate (bills, bond-equivalent). Bidder shares are of total accepted, including SOMA/noncompetitive.${a.latest_result ? ` Latest result in Treasury's dataset: ${fdate(a.latest_result, 'mdy')}.` : ''}</div>`, { cls: 'span2', foot: src(a) })}</div>`;
};

V.CRDT = (el) => {
  el.innerHTML = head('CRDT', 'Credit spreads & financial conditions')
    + `<div class="grid">${panel('TILES', `<div class="tiles">${tile('BAMLC0A0CM', 'IG OAS')}${tile('BAMLH0A0HYM2', 'HY OAS')}${tile('NFCI')}${tile('VIXCLS', 'VIX')}</div>`, { cls: 'full' })}
      ${panel('IG & HY OPTION-ADJUSTED SPREADS (%)', '<div id="c-oas"></div>', { cls: 'span2', foot: 'ICE BofA indices via FRED (history on FRED is limited to recent years by license).' })}
      ${panel('CHICAGO FED NFCI', '<div id="c-nfci"></div>', { foot: 'Below zero = looser than average conditions.' })}</div>`;
  const s = (id) => lastYears(series(id)?.history, 3);
  chart($('#c-oas', el), { height: 260, series: [{ name: 'HY OAS', data: s('BAMLH0A0HYM2') }, { name: 'IG OAS', data: s('BAMLC0A0CM') }], tipFmt: v => num(v, 2) + '%' });
  chart($('#c-nfci', el), { height: 220, zero: true, series: [{ name: 'NFCI', data: lastYears(series('NFCI')?.history, 6) }] });
};

V.ECO = (el, _a, tab = 'tv') => {
  const prints = (D.macro?.series || []).filter(s => s.freq !== 'D').sort((x, y) => y.last_date.localeCompare(x.last_date));
  if (tab === 'tv' && PREVIEW && D.econ_calendar) tab = 'cal';
  el.innerHTML = head('ECO', 'Economic calendar')
    + `<div class="tabs"><button data-t="tv" class="${tab === 'tv' ? 'on' : ''}">TradingView</button><button data-t="inv" class="${tab === 'inv' ? 'on' : ''}">Investing.com</button><button data-t="cal" class="${tab === 'cal' ? 'on' : ''}">US releases (FRED)</button><button data-t="fred" class="${tab === 'fred' ? 'on' : ''}">Latest prints</button></div>`
    + `<div class="grid">` + (tab === 'tv' ? panel('ECONOMIC CALENDAR', '<div id="eco" class="tv" style="height:calc(100vh - 250px);min-height:520px"></div>', { cls: 'full' })
      : tab === 'inv' ? panel('ECONOMIC CALENDAR · INVESTING.COM', PREVIEW ? '<div class="tvph">Investing.com calendar embed loads on the hosted site.</div>'
        : `<iframe src="https://sslecal2.investing.com?columns=exc_flags,exc_currency,exc_importance,exc_actual,exc_forecast,exc_previous&features=datepicker,timezone&importance=2,3&calType=week&lang=1" style="width:100%;height:calc(100vh - 290px);min-height:520px;border:0" loading="lazy" title="Investing.com economic calendar"></iframe>`,
        { cls: 'full', foot: 'Real-time economic calendar provided by <a href="https://www.investing.com/economic-calendar/" target="_blank" rel="noopener">Investing.com</a>. Historical CSV downloads: open any instrument on Investing.com → Historical Data → Download.' })
      : tab === 'cal' ? panel('US DATA RELEASE CALENDAR', D.econ_calendar ? (() => { const today = new Date().toISOString().slice(0, 10), all = store.get('ecoAll', false);
          const rows = D.econ_calendar.releases.filter(r => r.date >= today && (all || r.major));
          const days = [...new Set(rows.map(r => r.date))];
          return `<div class="tabs"><button data-all="0" class="${all ? '' : 'on'}">Major</button><button data-all="1" class="${all ? 'on' : ''}">All releases</button></div>`
            + (days.length ? `<table>${days.map(d => `<tr class="group-row"><td colspan="2">${esc(new Date(d + 'T12:00:00').toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' }).toUpperCase())}</td></tr>` + rows.filter(r => r.date === d).map(r => `<tr><td style="white-space:normal">${r.major ? '<b class="amber">●</b> ' : ''}<a href="https://fred.stlouisfed.org/release?rid=${r.id}" target="_blank" rel="noopener">${esc(r.name)}</a></td></tr>`).join('')).join('')}</table>` : '<div class="note">No releases in the window.</div>'); })()
          : `<div class="note">The official US release calendar comes from FRED's API, which needs a free key. Get one at <a href="https://fred.stlouisfed.org/docs/api/api_key.html" target="_blank" rel="noopener">fred.stlouisfed.org</a>, then add it in GitHub → Settings → Secrets and variables → Actions → New secret named <b>FRED_API_KEY</b>. The next run fills this tab.</div>`,
        { cls: 'full', foot: D.econ_calendar ? src(D.econ_calendar) + ' · times not provided by FRED; most BLS/BEA releases are 8:30am ET' : '' })
      : panel('MOST RECENT PRINTS', `<table><tr><th>Series</th><th class="r">Actual</th><th class="r">Prior</th><th class="r">Period</th></tr>${prints.map(s => `<tr class="click" data-go="S ${s.id}"><td>${esc(s.name)}</td><td class="r">${fmtVal(s.last, s.units)}</td><td class="r muted">${fmtVal(s.prev, s.units)}</td><td class="r muted">${fdate(s.last_date, s.freq === 'W' ? 'short' : 'my')}</td></tr>`).join('')}</table>`, { cls: 'full', foot: src(D.macro) }))
    + `</div>`;
  if (tab === 'tv') tv($('#eco', el), 'events', { width: '100%', height: '100%', importanceFilter: '0,1', countryFilter: 'us,eu,gb,jp,cn,ca' });
  el.querySelectorAll('[data-t]').forEach(b => b.onclick = () => { charts = []; V.ECO(el, null, b.dataset.t); });
  el.querySelectorAll('[data-all]').forEach(b => b.onclick = () => { store.set('ecoAll', b.dataset.all === '1'); V.ECO(el, null, 'cal'); });
};

V.FUT = (el) => {
  const f = D.futures;
  if (!f) { el.innerHTML = head('FUT') + missing('futures reference'); return; }
  const groups = [...new Set(f.contracts.map(c => c.group))];
  el.innerHTML = head('FUT', 'Futures contract terms · CME Group & ICE')
    + `<div class="banner">${esc(f.note)}</div><div class="grid">`
    + groups.map(g => panel(g.toUpperCase(), `<div class="show-sm">${f.contracts.filter(c => c.group === g).map(c => `<div class="fcard"><div><b class="amber">${esc(c.sym)}</b> ${esc(c.name)} <span class="muted">${esc(c.venue)}</span></div>
        <dl class="kv"><dt>Size</dt><dd>${esc(c.size)}</dd><dt>Tick</dt><dd>${esc(c.tick)}</dd><dt>Months</dt><dd>${esc(c.months)}</dd><dt>Last trade</dt><dd>${esc(c.last_trade)}</dd><dt>Settle</dt><dd>${esc(c.settle)}</dd></dl>
        <div class="links"><a href="${esc(c.specs)}" target="_blank" rel="noopener">Specs</a><a href="${esc(c.margins)}" target="_blank" rel="noopener">Margins</a><a data-go="GP ${esc(c.tv)}" href="#gp">Chart</a></div></div>`).join('')}</div>
      <div class="tablewrap hide-sm"><table><tr><th>Sym</th><th>Contract</th><th>Size</th><th>Tick</th><th>Months</th><th>Last trade</th><th>Settle</th><th></th></tr>
      ${f.contracts.filter(c => c.group === g).map(c => `<tr><td class="amber">${esc(c.sym)}</td><td>${esc(c.name)}<div class="muted">${esc(c.venue)}</div></td><td>${esc(c.size)}</td><td>${esc(c.tick)}</td><td>${esc(c.months)}</td>
        <td style="white-space:normal;min-width:180px">${esc(c.last_trade)}</td><td>${esc(c.settle)}</td>
        <td><div class="links"><a href="${esc(c.specs)}" target="_blank" rel="noopener">Specs</a><a href="${esc(c.margins)}" target="_blank" rel="noopener">Margins</a><a data-go="GP ${esc(c.tv)}" href="#gp">Chart</a></div></td></tr>`).join('')}</table></div>`, { cls: 'full' })).join('')
    + panel('TOOLS', `<div class="links">${f.tools.map(t => `<a href="${esc(t.url)}" target="_blank" rel="noopener">${esc(t.name)}</a>`).join('')}</div>
      <div class="note" style="margin-top:8px">Month codes: ${Object.entries(f.month_codes).map(([k, v]) => `${k}=${v}`).join(' · ')}</div>`, { cls: 'full' })
    + `</div>`;
};

const tvFull = (fn, title, name, cfg, sub = '') => (el) => {
  el.innerHTML = head(fn, sub) + `<div class="grid">${panel(title, '<div id="tvf" class="tv" style="height:calc(100vh - 230px);min-height:520px"></div>', { cls: 'full' })}</div>`;
  tv($('#tvf', el), name, Object.assign({ width: '100%', height: '100%' }, cfg));
};
V.WEI = tvFull('WEI', 'WORLD MARKETS', 'market-overview', { dateRange: '1D', showChart: true, showSymbolLogo: true, tabs: OVERVIEW_TABS }, 'World equity indices, rates, futures, FX · live');
V.HEAT = tvFull('HEAT', 'S&P 500 HEATMAP', 'stock-heatmap', { dataSource: 'SPX500', grouping: 'sector', blockSize: 'market_cap_basic', blockColor: 'change', hasTopBar: true, isDataSetEnabled: true, isZoomEnabled: true, hasSymbolTooltip: true }, 'Sized by market cap, colored by daily change');
V.EQS = tvFull('EQS', 'EQUITY SCREENER', 'screener', { defaultColumn: 'overview', defaultScreen: 'most_capitalized', market: 'america', showToolbar: true }, 'TradingView screener · cross-check on Finviz / Koyfin');
V.FX = tvFull('FX', 'FX CROSS RATES', 'forex-cross-rates', { currencies: ['EUR', 'USD', 'JPY', 'GBP', 'CHF', 'AUD', 'CAD', 'CNY', 'MXN'] }, 'Major currency matrix');
V.N = tvFull('N', 'TOP NEWS', 'timeline', { feedMode: 'all_symbols', displayMode: 'regular' }, 'Market headlines');

V.SRC = (el) => {
  const m = D.meta?.sources || {};
  const names = { fred: 'FRED macro & rates', curve: 'Treasury yield curve', auctions: 'Treasury auctions', rates: 'NY Fed reference rates', fomc: 'FOMC calendar', edgar: 'SEC EDGAR filings & XBRL',
    liquidity: 'Treasury cash (TGA) & debt', cot: 'CFTC Commitments of Traders', ecb: 'ECB Data Portal', fednews: 'Fed press & speeches (RSS)', fredcal: 'FRED release calendar (optional key)', imports: 'Investing.com CSV imports', portwatch: 'IMF PortWatch chokepoints', ships: 'AIS tanker snapshot (optional key)', ownership: 'Ownership: 13F, Form 4, 13D/G, GLEIF, Ex-21', splc: 'Supply chain: XBRL concentrations + full-text search', universe: 'All SEC companies: DES/FA/CF/COMP/OWN/SPLC/INS' };
  el.innerHTML = head('SRC', 'Data sources & pipeline status')
    + `<div class="grid">${panel('PIPELINE STATUS', `<table><tr><th>Feed</th><th>Status</th><th>Last run</th><th>Detail</th></tr>${Object.keys(names).map(k => { const s = m[k];
        return `<tr><td>${names[k]}</td><td class="${s ? (s.ok ? 'up' : s.ok === null ? 'amber' : 'down') : 'muted'}">${s ? (s.ok ? 'OK' : s.ok === null ? 'OFF' : 'FAILED') : 'not run'}</td><td class="muted">${s ? ago(s.at) : '—'}</td><td class="muted" style="white-space:normal">${esc(s?.msg || '')}${s && !s.ok && s.last_ok ? ' · last good ' + ago(s.last_ok) : ''}</td></tr>`; }).join('')}</table>`,
      { cls: 'full', foot: D.meta ? 'Pipeline last ran ' + ago(D.meta.updated) + '. Runs on GitHub Actions ~8am, ~4:45pm and ~9:30pm ET on weekdays.' : 'No meta.json yet.' })}
    ${panel('SOURCES', `<table>
      <tr><th>Source</th><th>Used for</th><th>How</th></tr>
      <tr><td><a href="https://www.tradingview.com/widget/" target="_blank" rel="noopener">TradingView</a></td><td style="white-space:normal">Live quotes, charts, heatmap, screener, economic calendar, news</td><td>Free embed widgets</td></tr>
      <tr><td><a href="https://fred.stlouisfed.org/" target="_blank" rel="noopener">FRED</a></td><td style="white-space:normal">Rates, inflation, labor, growth, credit, Fed balance sheet</td><td>Daily pull, no key</td></tr>
      <tr><td><a href="https://home.treasury.gov/resource-center/data-chart-center/interest-rates" target="_blank" rel="noopener">U.S. Treasury</a></td><td style="white-space:normal">Par yield curve; auction schedule & results (Fiscal Data API)</td><td>Daily pull</td></tr>
      <tr><td><a href="https://www.newyorkfed.org/markets/reference-rates" target="_blank" rel="noopener">NY Fed</a></td><td style="white-space:normal">SOFR, EFFR, OBFR, TGCR, BGCR, target range</td><td>Daily pull</td></tr>
      <tr><td><a href="https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm" target="_blank" rel="noopener">Federal Reserve</a></td><td style="white-space:normal">FOMC calendar, press releases, speeches, testimony</td><td>Calendar in config; RSS pull</td></tr>
      <tr><td><a href="https://www.sec.gov/edgar/sec-api-documentation" target="_blank" rel="noopener">SEC EDGAR</a></td><td style="white-space:normal">10-K/10-Q/8-K filings, XBRL financials for the watchlist</td><td>Daily pull</td></tr>
      <tr><td><a href="https://www.cmegroup.com/" target="_blank" rel="noopener">CME</a> / <a href="https://www.ice.com/" target="_blank" rel="noopener">ICE</a></td><td style="white-space:normal">Contract specs, expiries; margin & FedWatch links</td><td>Reference table + links</td></tr>
      <tr><td><a href="https://www.investing.com/economic-calendar/" target="_blank" rel="noopener">Investing.com</a></td><td style="white-space:normal">Economic calendar (embed); historical CSV downloads via IMP</td><td>Embed + CSV import</td></tr>
      <tr><td><a href="https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm" target="_blank" rel="noopener">CFTC</a></td><td style="white-space:normal">Commitments of Traders: positioning in 20 futures markets</td><td>Weekly pull</td></tr>
      <tr><td><a href="https://data.ecb.europa.eu/" target="_blank" rel="noopener">ECB Data Portal</a></td><td style="white-space:normal">€STR, deposit rate, euro AAA curve, HICP, EURUSD reference</td><td>Daily pull</td></tr>
      <tr><td><a href="https://fiscaldata.treasury.gov/" target="_blank" rel="noopener">Treasury Fiscal Data</a></td><td style="white-space:normal">Treasury cash balance (TGA), Debt to the Penny</td><td>Daily pull</td></tr>
      <tr><td><a href="https://portwatch.imf.org/" target="_blank" rel="noopener">IMF PortWatch</a></td><td style="white-space:normal">Daily transits by vessel type at ~28 maritime chokepoints (GLOBE)</td><td>Daily pull</td></tr>
      <tr><td><a href="https://aisstream.io/" target="_blank" rel="noopener">AISStream.io</a></td><td style="white-space:normal">Live AIS positions of tankers and cargo ships (GLOBE)</td><td>Snapshot each run (free key)</td></tr>
      <tr><td><a href="https://www.vesselfinder.com/embed" target="_blank" rel="noopener">VesselFinder</a></td><td style="white-space:normal">Live vessel map embed (GLOBE)</td><td>Free embed</td></tr>
      <tr><td><a href="https://www.sec.gov/dera/data/form-13f" target="_blank" rel="noopener">SEC 13F data sets</a></td><td style="white-space:normal">Institutional holders and quarter-over-quarter changes (OWN)</td><td>Quarterly</td></tr>
      <tr><td><a href="https://www.gleif.org/en/lei-data/access-and-use-lei-data/level-2-data-who-owns-whom" target="_blank" rel="noopener">GLEIF Level 2</a></td><td style="white-space:normal">Corporate parents and subsidiaries worldwide (OWN)</td><td>Weekly pull</td></tr>
      <tr><td><a href="https://www.sec.gov/edgar/search/" target="_blank" rel="noopener">SEC XBRL + full-text search</a></td><td style="white-space:normal">Disclosed major customers and suppliers (SPLC)</td><td>Weekly rebuild</td></tr>
      <tr><td><a href="https://www.sec.gov/search-filings/edgar-application-programming-interfaces" target="_blank" rel="noopener">SEC bulk data</a></td><td style="white-space:normal">Every SEC-registered ticker: profile, filings, XBRL financials (submissions.zip, companyfacts.zip); Form 4 XML; 13D/13G via EDGAR full-index; CUSIP↔ticker via fails-to-deliver files</td><td>Daily, incremental</td></tr>
      <tr><td><a href="https://www.sec.gov/data-research/financial-statement-notes-data-sets" target="_blank" rel="noopener">SEC Financial Statement &amp; Notes</a></td><td style="white-space:normal">Every filer's tagged customer/supplier concentrations: the market-wide SPLC graph</td><td>Monthly</td></tr>
      <tr><td>Finviz / Koyfin</td><td style="white-space:normal">Screening & comps cross-checks</td><td>Per-ticker links (no free API)</td></tr>
      </table>`, { cls: 'full' })}</div>`;
};


// ------------------------------------------------------------------ positioning (CFTC COT)
const fmtK = v => v == null ? '—' : (Math.abs(v) >= 1000 ? sign(v) + num(v / 1000, 1) + 'k' : sign(v) + num(v, 0));
const pctBar = p => `<span style="display:inline-block;width:60px;height:8px;background:#1d1d1d;position:relative;vertical-align:middle"><span style="position:absolute;left:0;top:0;bottom:0;width:${p}%;background:${p >= 80 ? 'var(--up)' : p <= 20 ? 'var(--down)' : 'var(--amber-dim)'}"></span></span> ${p}`;
V.COT = (el, code) => {
  const c = D.cot;
  if (!c) { el.innerHTML = head('COT', 'CFTC Commitments of Traders') + missing('CFTC'); return; }
  const m = code && c.markets.find(x => x.code.toUpperCase() === String(code).toUpperCase());
  if (m) {
    const specName = m.report === 'tff' ? 'Leveraged funds' : 'Managed money', instName = m.report === 'tff' ? 'Asset managers' : 'Producers/merchants', dName = m.report === 'tff' ? 'Dealers' : 'Swap dealers';
    el.innerHTML = head(`COT ${esc(m.label)}`, `${esc(m.name || '')} · positions as of ${fdate(m.date, 'mdy')}`)
      + `<div class="grid">${panel('NET POSITIONING (contracts)', '<div id="cot-ch"></div>', { cls: 'span2', foot: src(c) })}
        ${panel('LATEST', `<dl class="kv"><dt>${specName}</dt><dd class="${cls(m.spec_net)}">${fmtK(m.spec_net)}</dd><dt>w/w change</dt><dd class="${cls(m.spec_chg)}">${fmtK(m.spec_chg)}</dd>
          <dt>% of open interest</dt><dd>${m.spec_pct_oi == null ? '—' : num(m.spec_pct_oi, 1) + '%'}</dd><dt>3Y percentile</dt><dd>${pctBar(m.spec_percentile)}</dd>
          <dt>${instName}</dt><dd class="${cls(m.inst_net)}">${fmtK(m.inst_net)}</dd><dt>${dName}</dt><dd class="${cls(m.dealer_net)}">${fmtK(m.dealer_net)}</dd><dt>Open interest</dt><dd>${num(m.oi, 0)}</dd></dl>
          <div class="note" style="margin-top:8px">Futures-only. Positions as of Tuesday, released Friday 3:30pm ET. CFTC code ${esc(m.code)}.</div>`)}
        ${panel('OPEN INTEREST', '<div id="cot-oi"></div>', { cls: 'full' })}</div>`;
    chart($('#cot-ch', el), { height: 280, zero: true, series: [{ name: specName, data: m.history.map(h => [h[0], h[1]]) }, { name: instName, data: m.history.map(h => [h[0], h[2]]) }, { name: dName, data: m.history.map(h => [h[0], h[3]]) }], tipFmt: v => num(v, 0), yFmt: v => num(v / 1000, 0) + 'k' });
    chart($('#cot-oi', el), { height: 180, series: [{ name: 'Open interest', data: m.history.map(h => [h[0], h[4]]) }], tipFmt: v => num(v, 0), yFmt: v => num(v / 1000, 0) + 'k' });
    return;
  }
  const groups = [...new Set(c.markets.map(x => x.group))];
  el.innerHTML = head('COT', `CFTC Commitments of Traders · speculative net positioning · as of ${fdate(c.markets[0]?.date, 'mdy')} · tap a row for history`)
    + `<div class="grid">${panel('POSITIONING MONITOR', `<div class="tablewrap"><table><tr><th>Market</th><th class="r">Spec net</th><th class="r">w/w</th><th class="r hide-sm">% OI</th><th>3Y pctl</th><th class="r hide-sm">Inst net</th></tr>
      ${groups.map(g => `<tr class="group-row"><td colspan="6">${esc(g.toUpperCase())}</td></tr>` + c.markets.filter(x => x.group === g).map(x => `<tr class="click" data-go="COT ${x.code}">
        <td>${esc(x.label)}</td><td class="r ${cls(x.spec_net)}">${fmtK(x.spec_net)}</td><td class="r ${cls(x.spec_chg)}">${fmtK(x.spec_chg)}</td>
        <td class="r hide-sm">${x.spec_pct_oi == null ? '—' : num(x.spec_pct_oi, 1) + '%'}</td><td>${pctBar(x.spec_percentile)}</td><td class="r hide-sm ${cls(x.inst_net)}">${fmtK(x.inst_net)}</td></tr>`).join('')).join('')}</table></div>
      <div class="note" style="margin-top:6px">Spec = leveraged funds (financial futures, TFF report) or managed money (commodities, Disaggregated report). Inst = asset managers or producers/merchants. Percentile ranks this week's spec net against the last 3 years.${c.missing?.length ? ' Not returned this run: ' + esc(c.missing.join(', ')) + '.' : ''}</div>`, { cls: 'full', foot: src(c) })}</div>`;
};

// ------------------------------------------------------------------ global rates
V.GLBR = (el) => {
  const glob = allSeries().filter(s => s.group === 'Global');
  const tenY = [['DGS10', 'United States'], ...glob.map(s => [s.id, s.name.replace(' 10Y (monthly)', '')])];
  el.innerHTML = head('GLBR', 'Global rates & policy · ECB Data Portal, FRED, NY Fed')
    + `<div class="grid">${panel('POLICY & OVERNIGHT', `<div class="tiles">${tile('SOFR')}${tile('DFF', 'Fed Funds Eff')}${tile('ESTR', '€STR')}${tile('ECBDFR', 'ECB Depo Rate')}${tile('EAGB2Y', 'Euro AAA 2Y')}${tile('EAGB10Y', 'Euro AAA 10Y')}${tile('EURUSDREF', 'EURUSD (ECB)')}${tile('EAHICP', 'EA HICP YoY')}</div>`, { cls: 'full', foot: src(D.ecb) })}
      ${panel('SOFR vs €STR (%)', '<div id="g-on"></div>', { foot: 'Policy divergence at the front end.' })}
      ${panel('UST 10Y vs EURO AAA 10Y (%)', '<div id="g-10"></div>', { foot: 'Euro AAA = ECB yield curve for AAA-rated euro area central government bonds.' })}
      ${panel('10Y GOVERNMENT YIELDS', `<table><tr><th>Country</th><th class="r">Yield</th><th class="r">As of</th><th class="r">1Y Δ</th></tr>${tenY.map(([id, n]) => { const x = series(id); return x ? `<tr class="click" data-go="S ${id}"><td>${esc(n)}</td><td class="r">${fmtVal(x.last, '%')}</td><td class="r muted">${fdate(x.last_date, x.freq === 'D' ? 'short' : 'my')}</td><td class="r ${cls(x.chg_1y)}">${fmtChg(x.chg_1y, '%')}</td></tr>` : ''; }).join('')}</table>
        <div class="note" style="margin-top:6px">Non-US rows are OECD monthly averages via FRED. Live sovereign quotes: GP TVC:DE10Y, TVC:GB10Y, TVC:JP10Y.</div>`)}
      ${panel('INFLATION: US CPI vs EURO AREA HICP (YoY %)', '<div id="g-inf"></div>')}</div>`;
  const s = (id, y = 3) => lastYears(series(id)?.history, y);
  chart($('#g-on', el), { height: 220, series: [{ name: 'SOFR', data: s('SOFR') }, { name: '€STR', data: s('ESTR') }], tipFmt: v => num(v, 2) + '%' });
  chart($('#g-10', el), { height: 220, series: [{ name: 'UST 10Y', data: s('DGS10') }, { name: 'Euro AAA 10Y', data: s('EAGB10Y') }], tipFmt: v => num(v, 2) + '%' });
  chart($('#g-inf', el), { height: 220, series: [{ name: 'US CPI', data: s('CPIAUCSL', 6) }, { name: 'EA HICP', data: s('EAHICP', 6) }], tipFmt: v => num(v, 2) + '%' });
};

// ------------------------------------------------------------------ liquidity
const onOrBefore = (data, d) => { let lo = 0, hi = data.length - 1, ans = null; while (lo <= hi) { const mid = (lo + hi) >> 1; if (data[mid][0] <= d) { ans = data[mid]; lo = mid + 1; } else hi = mid - 1; } return ans; };
V.LIQ = (el) => {
  const L = D.liquidity, bs = series('WALCL')?.history || [], rrp = series('RRPONTSYD')?.history || [], tga = L?.tga || [];
  const net = bs.map(([d, v]) => { const t = onOrBefore(tga, d), r = onOrBefore(rrp, d); return t && r ? [d, Math.round(v - t[1] - r[1])] : null; }).filter(Boolean);
  const lastNet = net[net.length - 1], prevNet = net.length > 4 ? net[net.length - 5] : null;
  const tl = tga[tga.length - 1], debt = L?.debt || [], dl = debt[debt.length - 1];
  el.innerHTML = head('LIQ', 'Dollar liquidity · Fed balance sheet, Treasury cash, reverse repo, federal debt')
    + (L ? '' : `<div class="banner">Treasury cash (TGA) data hasn't been built yet, so net liquidity can't be computed. The next pipeline run adds it.</div>`)
    + `<div class="grid">${panel('COMPONENTS', `<div class="tiles">
        <div class="tile"><div class="n">Net liquidity</div><div class="v">${lastNet ? '$' + num(lastNet[1], 0) + 'bn' : '—'}</div><div class="c"><span class="${cls(prevNet && lastNet[1] - prevNet[1])}">${prevNet ? sign(lastNet[1] - prevNet[1]) + num(lastNet[1] - prevNet[1], 0) + 'bn' : '—'}</span> <span class="muted">4W · ${lastNet ? fdate(lastNet[0]) : ''}</span></div></div>
        ${tile('WALCL', 'Fed balance sheet')}
        <div class="tile"><div class="n">Treasury cash (TGA)</div><div class="v">${tl ? '$' + num(tl[1], 0) + 'bn' : '—'}</div><div class="c muted">${tl ? fdate(tl[0]) : ''}</div></div>
        ${tile('RRPONTSYD', 'ON reverse repo')}
        <div class="tile"><div class="n">Total public debt</div><div class="v">${dl ? '$' + num(dl[1], 2) + 'T' : '—'}</div><div class="c muted">${dl ? 'held by public $' + num(dl[2], 2) + 'T · ' + fdate(dl[0]) : ''}</div></div>
      </div><div class="note" style="margin-top:8px">Net liquidity = Fed total assets − TGA − ON RRP, aligned to each weekly H.4.1 date. A popular market-liquidity gauge, not an official statistic.</div>`, { cls: 'full', foot: src(L) })}
      ${panel('NET LIQUIDITY ($bn)', '<div id="l-net"></div>', { cls: 'span2' })}
      ${panel('TREASURY CASH, TGA ($bn)', '<div id="l-tga"></div>', { foot: '<a href="https://fiscaldata.treasury.gov/datasets/daily-treasury-statement/" target="_blank" rel="noopener">Daily Treasury Statement</a>' })}
      ${panel('FEDERAL DEBT ($T)', '<div id="l-debt"></div>', { cls: 'full', foot: '<a href="https://fiscaldata.treasury.gov/datasets/debt-to-the-penny/" target="_blank" rel="noopener">Debt to the Penny</a>' })}</div>`;
  chart($('#l-net', el), { height: 260, series: [{ name: 'Net liquidity', data: net }], tipFmt: v => '$' + num(v, 0) + 'bn', yFmt: v => num(v, 0) });
  chart($('#l-tga', el), { height: 220, series: [{ name: 'TGA', data: tga }], tipFmt: v => '$' + num(v, 0) + 'bn', yFmt: v => num(v, 0) });
  chart($('#l-debt', el), { height: 200, series: [{ name: 'Total', data: debt.map(r => [r[0], r[1]]) }, { name: 'Held by public', data: debt.map(r => [r[0], r[2]]) }], tipFmt: v => '$' + num(v, 2) + 'T' });
};

// ------------------------------------------------------------------ correlations & pairs
const CORR_DEFAULT = ['SP500', 'NASDAQCOM', 'DGS2', 'DGS10', 'T10Y2Y', 'BAMLH0A0HYM2', 'VIXCLS', 'DTWEXBGS', 'DCOILWTICO', 'DEXJPUS', 'DEXUSEU'];
const SHORT = { SP500: 'SPX', NASDAQCOM: 'CCMP', DGS2: 'UST2', DGS10: 'UST10', T10Y2Y: '2s10s', BAMLH0A0HYM2: 'HY', VIXCLS: 'VIX', DTWEXBGS: 'USD', DCOILWTICO: 'WTI', DEXJPUS: 'JPY', DEXUSEU: 'EUR', ESTR: '€STR', EAGB10Y: 'EA10' };
const isRate = s => s.units === '%' || s.units === 'pp';
function changes(s) { // daily changes: differences for rates/spreads, log returns for prices/levels
  const h = s.history, out = new Map();
  for (let i = 1; i < h.length; i++) { const a = h[i - 1][1], b = h[i][1]; if (a == null || b == null) continue; out.set(h[i][0], isRate(s) ? b - a : (a > 0 && b > 0 ? Math.log(b / a) : null)); }
  return out;
}
function pearson(a, b) {
  const n = a.length; if (n < 10) return null;
  let sa = 0, sb = 0; for (let i = 0; i < n; i++) { sa += a[i]; sb += b[i]; }
  const ma = sa / n, mb = sb / n; let num_ = 0, da = 0, db = 0;
  for (let i = 0; i < n; i++) { const x = a[i] - ma, y = b[i] - mb; num_ += x * y; da += x * x; db += y * y; }
  return da && db ? num_ / Math.sqrt(da * db) : null;
}
function aligned(ca, cb, since) { const xs = [], ys = [], ds = []; for (const [d, v] of ca) { if (d < since || v == null) continue; const w = cb.get(d); if (w != null) { xs.push(v); ys.push(w); ds.push(d); } } return { xs, ys, ds }; }
const corrColor = r => r == null ? '#111' : r > 0 ? `rgba(47,213,106,${Math.min(1, Math.abs(r)) * 0.85})` : `rgba(255,82,82,${Math.min(1, Math.abs(r)) * 0.85})`;
V.CORR = (el, _a, win = 63, pair = null) => {
  const ids = [...CORR_DEFAULT, ...allSeries().filter(s => s.group === 'Imported').map(s => s.id)].filter(id => series(id)?.history?.length > 30);
  if (ids.length < 2) { el.innerHTML = head('CORR') + missing('daily market'); return; }
  const ch = Object.fromEntries(ids.map(id => [id, changes(series(id))]));
  const lastDate = ids.map(id => series(id).last_date).sort().pop();
  const since = new Date(Date.parse(lastDate) - win * 1.45 * 864e5).toISOString().slice(0, 10);
  const lab = id => SHORT[id] || id.slice(0, 8);
  const [pa, pb] = pair || store.get('pair', ['SP500', 'DGS10']);
  el.innerHTML = head('CORR', 'Correlation matrix of daily changes (yields & spreads: bp changes · prices: log returns)')
    + `<div class="tabs">${[[21, '1M'], [63, '3M'], [126, '6M'], [252, '1Y']].map(([w, l]) => `<button class="${w === win ? 'on' : ''}" data-win="${w}">${l}</button>`).join('')}</div>`
    + `<div class="grid">${panel('CORRELATION MATRIX', `<div class="tablewrap"><table style="width:auto"><tr><th></th>${ids.map(id => `<th class="r">${esc(lab(id))}</th>`).join('')}</tr>
        ${ids.map(a => `<tr><td class="amber">${esc(lab(a))}</td>${ids.map(b => { const r = a === b ? 1 : (() => { const { xs, ys } = aligned(ch[a], ch[b], since); return pearson(xs, ys); })();
          return `<td class="r click" data-pair="${a},${b}" style="background:${corrColor(r)};color:${Math.abs(r || 0) > .55 ? '#000' : 'var(--text)'};cursor:pointer">${r == null ? '—' : num(r, 2)}</td>`; }).join('')}</tr>`).join('')}</table></div>
        <div class="note" style="margin-top:6px">Window ≈ ${win} trading days to ${fdate(lastDate, 'mdy')}. Tap a cell to chart that pair. Investing.com CSVs you import join the matrix automatically.</div>`, { cls: 'full', foot: src(D.macro) })}
      ${panel('PAIR', `<div class="tabs"><select id="pa">${ids.map(id => `<option ${id === pa ? 'selected' : ''} value="${id}">${esc(series(id).name)}</option>`).join('')}</select>
          <select id="pb">${ids.map(id => `<option ${id === pb ? 'selected' : ''} value="${id}">${esc(series(id).name)}</option>`).join('')}</select></div>
        <div class="note">Levels over 1 year</div><div id="pair-lv"></div><div class="note" style="margin-top:8px">Rolling ${win}-day correlation of daily changes</div><div id="pair-rc"></div>`, { cls: 'full' })}</div>`;
  const A = series(pa) || series(ids[0]), B = series(pb) || series(ids[1]);
  chart($('#pair-lv', el), { height: 200, series: [{ name: A.name, data: lastYears(A.history, 1) }], tipFmt: v => fmtVal(v, A.units) });
  // second series on its own scale: draw as a separate mini chart for honesty of axes
  $('#pair-lv', el).insertAdjacentHTML('afterend', '<div id="pair-lv2"></div>');
  chart($('#pair-lv2', el), { height: 160, series: [{ name: B.name, data: lastYears(B.history, 1), color: 'var(--c2)' }], tipFmt: v => fmtVal(v, B.units) });
  const { xs, ys, ds } = aligned(changes(A), changes(B), '0000');
  const rc = []; for (let i = win; i <= xs.length; i++) { const r = pearson(xs.slice(i - win, i), ys.slice(i - win, i)); if (r != null) rc.push([ds[i - 1], +r.toFixed(3)]); }
  chart($('#pair-rc', el), { height: 180, zero: true, series: [{ name: `${lab(A.id)} vs ${lab(B.id)}`, data: rc, color: 'var(--c3)' }], tipFmt: v => num(v, 2) });
  el.querySelectorAll('[data-win]').forEach(b => b.onclick = () => { charts = []; V.CORR(el, null, +b.dataset.win, [A.id, B.id]); });
  el.querySelectorAll('[data-pair]').forEach(td => td.onclick = () => { const p = td.dataset.pair.split(','); store.set('pair', p); charts = []; V.CORR(el, null, win, p); el.querySelector('#pa')?.scrollIntoView({ behavior: 'smooth' }); });
  ['#pa', '#pb'].forEach(sel => $(sel, el).onchange = () => { const p = [$('#pa', el).value, $('#pb', el).value]; store.set('pair', p); charts = []; V.CORR(el, null, win, p); });
};

// ------------------------------------------------------------------ comps (SEC XBRL)
V.COMP = (el, a, sortKey = 'rev', dir = -1) => {
  if (a && !PREVIEW) return compPeers(el, normT(a), sortKey, dir);
  const cos = D.filings?.companies || [];
  if (!cos.length) { el.innerHTML = head('COMP', 'Comparable companies') + missing('EDGAR'); return; }
  const lastA = (co, k) => { const a = co.financials?.[k]?.annual || []; return a.length ? a[a.length - 1] : null; };
  const prevA = (co, k) => { const a = co.financials?.[k]?.annual || []; return a.length > 1 ? a[a.length - 2] : null; };
  const rows = cos.map(co => {
    const rev = lastA(co, 'revenue'), rev0 = prevA(co, 'revenue'), oi = lastA(co, 'operating_income'), ni = lastA(co, 'net_income');
    const cfo = lastA(co, 'cfo'), cx = lastA(co, 'capex'), debt = lastA(co, 'lt_debt'), eq = lastA(co, 'equity'), cash = lastA(co, 'cash');
    const R = rev?.[1];
    return { t: co.ticker, name: co.name, fy: rev?.[0], rev: R, g: rev && rev0 && rev0[1] ? (R / rev0[1] - 1) * 100 : null,
      om: oi && R ? oi[1] / R * 100 : null, nm: ni && R ? ni[1] / R * 100 : null, fcfm: cfo && cx && R ? (cfo[1] - cx[1]) / R * 100 : null,
      de: debt && eq && eq[1] > 0 ? debt[1] / eq[1] : null, netcash: cash && debt ? cash[1] - debt[1] : null, eps: lastA(co, 'eps_diluted')?.[1] };
  });
  rows.sort((a, b) => ((a[sortKey] ?? -Infinity) > (b[sortKey] ?? -Infinity) ? 1 : -1) * dir);
  const cols = [['t', 'Ticker'], ['rev', 'Revenue'], ['g', 'Growth'], ['om', 'Op mgn'], ['nm', 'Net mgn'], ['fcfm', 'FCF mgn'], ['de', 'LTD/Eq'], ['netcash', 'Net cash'], ['eps', 'EPS'], ['fy', 'FY end']];
  const pc = v => v == null ? '—' : `<span class="${cls(v)}">${num(v, 1)}%</span>`;
  const med = k => { const v = rows.map(r => r[k]).filter(x => x != null).sort((a, b) => a - b); return v.length ? v[Math.floor(v.length / 2)] : null; };
  el.innerHTML = head('COMP', 'Comparable companies · latest fiscal year from SEC XBRL · tap a header to sort')
    + `<div class="grid">${panel('WATCHLIST COMPS', `<div class="tablewrap"><table><tr>${cols.map(([k, l]) => `<th class="${k === 't' ? '' : 'r'} click" data-sort="${k}" style="cursor:pointer">${l}${k === sortKey ? (dir < 0 ? ' ▼' : ' ▲') : ''}</th>`).join('')}</tr>
      ${rows.map(r => `<tr class="click" data-go="FA ${r.t}"><td class="amber">${esc(r.t)}</td><td class="r">${fmtUSD(r.rev)}</td><td class="r">${pc(r.g)}</td><td class="r">${pc(r.om)}</td><td class="r">${pc(r.nm)}</td><td class="r">${pc(r.fcfm)}</td>
        <td class="r">${r.de == null ? '—' : num(r.de, 2) + 'x'}</td><td class="r ${cls(r.netcash)}">${fmtUSD(r.netcash)}</td><td class="r">${r.eps == null ? '—' : '$' + num(r.eps)}</td><td class="r muted">${fdate(r.fy, 'my')}</td></tr>`).join('')}
      <tr><td class="muted">Median</td><td class="r muted">${fmtUSD(med('rev'))}</td>${['g', 'om', 'nm', 'fcfm'].map(k => `<td class="r muted">${med(k) == null ? '—' : num(med(k), 1) + '%'}</td>`).join('')}<td class="r muted">${med('de') == null ? '—' : num(med('de'), 2) + 'x'}</td><td></td><td></td><td></td></tr>
      </table></div><div class="note" style="margin-top:6px">Fiscal years differ by company (see FY end). Banks and insurers report revenue differently; compare like with like. Valuation multiples need prices: cross-check on Finviz or Koyfin.</div>`,
      { cls: 'full', foot: src(D.filings) + ' · edit WATCHLIST in scripts/config.py to change the peer set' })}</div>`;
  el.querySelectorAll('[data-sort]').forEach(th => th.onclick = e => { e.stopPropagation(); const k = th.dataset.sort; V.COMP(el, null, k, k === sortKey ? -dir : -1); });
};
// COMP <ticker>: every SEC filer in the same SIC industry, from data/u/comp/<sic>.json
async function compPeers(el, T, sortKey, dir) {
  el.innerHTML = head(`COMP ${esc(T)}`, 'Industry peers') + '<div class="note" style="padding:20px">Loading…</div>';
  await loadIdx();
  const row = U.idx?.get(T), sic = row?.[4] || company(T)?.sic;
  if (!el.isConnected || fromHash().fn !== 'COMP') return;
  if (!sic) { el.innerHTML = head(`COMP ${esc(T)}`, 'Industry peers') + `<div class="panel"><div class="body note">${U.idx && !row ? coMissing(T) : `No industry (SIC) code on file for ${esc(T)} yet.`}</div></div>`; return; }
  if (!(sic in U.comp)) { try { const r = await fetch(`data/u/comp/${sic}.json?v=${BUST}`); U.comp[sic] = r.ok ? await r.json() : null; } catch { U.comp[sic] = null; } }
  const P = U.comp[sic];
  if (!el.isConnected || fromHash().fn !== 'COMP') return;
  if (!P?.rows?.length) { el.innerHTML = head(`COMP ${esc(T)}`, 'Industry peers') + `<div class="panel"><div class="body note">No peers with XBRL financials in SIC ${esc(sic)} yet.</div></div>`; return; }
  let rows = P.rows.map(r => ({ t: r[0], name: r[1], fy: r[2], rev: r[3], g: r[4], om: r[5], nm: r[6], fcfm: r[7], de: r[8], netcash: r[9], eps: r[10] }));
  const byRev = [...rows].sort((x, y) => (y.rev ?? -1) - (x.rev ?? -1)), top = byRev.slice(0, 40);
  if (!top.some(r => r.t === T)) { const me = rows.find(r => r.t === T); if (me) top.push(me); }
  rows = top.sort((x, y) => ((x[sortKey] ?? -Infinity) > (y[sortKey] ?? -Infinity) ? 1 : -1) * dir);
  const cols = [['t', 'Ticker'], ['rev', 'Revenue'], ['g', 'Growth'], ['om', 'Op mgn'], ['nm', 'Net mgn'], ['fcfm', 'FCF mgn'], ['de', 'LTD/Eq'], ['netcash', 'Net cash'], ['eps', 'EPS'], ['fy', 'FY end']];
  const pc = v => v == null ? '—' : `<span class="${cls(v)}">${num(v, 1)}%</span>`;
  const med = k => { const v = rows.map(r => r[k]).filter(x => x != null).sort((x, y) => x - y); return v.length ? v[Math.floor(v.length / 2)] : null; };
  el.innerHTML = head(`COMP ${esc(T)}`, `${esc(P.sic_desc || 'SIC ' + sic)} · ${P.rows.length} SEC filers · largest ${Math.min(40, P.rows.length)} by revenue · tap a header to sort`)
    + `<div class="grid">${panel(`INDUSTRY PEERS · SIC ${esc(sic)}`, `<div class="tablewrap"><table><tr>${cols.map(([k, l]) => `<th class="${k === 't' ? '' : 'r'} click" data-sort="${k}" style="cursor:pointer">${l}${k === sortKey ? (dir < 0 ? ' ▼' : ' ▲') : ''}</th>`).join('')}</tr>
      ${rows.map(r => `<tr class="click" data-go="FA ${esc(r.t)}"${r.t === T ? ' style="background:#1a1200"' : ''}><td class="amber" title="${esc(r.name)}">${esc(r.t)}</td><td class="r">${fmtUSD(r.rev)}</td><td class="r">${pc(r.g)}</td><td class="r">${pc(r.om)}</td><td class="r">${pc(r.nm)}</td><td class="r">${pc(r.fcfm)}</td>
        <td class="r">${r.de == null ? '—' : num(r.de, 2) + 'x'}</td><td class="r ${cls(r.netcash)}">${fmtUSD(r.netcash)}</td><td class="r">${r.eps == null ? '—' : '$' + num(r.eps)}</td><td class="r muted">${fdate(r.fy, 'my')}</td></tr>`).join('')}
      <tr><td class="muted">Median</td><td class="r muted">${fmtUSD(med('rev'))}</td>${['g', 'om', 'nm', 'fcfm'].map(k => `<td class="r muted">${med(k) == null ? '—' : num(med(k), 1) + '%'}</td>`).join('')}<td class="r muted">${med('de') == null ? '—' : num(med('de'), 2) + 'x'}</td><td></td><td></td><td></td></tr>
      </table></div><div class="note" style="margin-top:6px">Peers share ${esc(T)}'s SEC industry code (SIC), which is broad. Latest fiscal year from XBRL; fiscal years differ (see FY end). Valuation multiples need prices: cross-check on Finviz or Koyfin.</div>`,
      { cls: 'full', foot: 'Source: SEC EDGAR bulk XBRL companyfacts · <a data-go="COMP" href="#">Watchlist comps ›</a>' })}</div>`;
  el.querySelectorAll('[data-sort]').forEach(th => th.onclick = e => { e.stopPropagation(); const k = th.dataset.sort; compPeers(el, T, k, k === sortKey ? -dir : -1); });
}

// ------------------------------------------------------------------ Investing.com CSV import
function parseInvestingCSV(text) {
  const lines = text.replace(/^﻿/, '').split(/\r?\n/).filter(l => l.trim());
  const split = l => (l.match(/("([^"]|"")*"|[^,]*)(,|$)/g) || []).map(c => c.replace(/,$/, '').replace(/^"|"$/g, '').replace(/""/g, '"').trim()).filter((_, i, a) => i < a.length);
  const hdr = split(lines[0]).map(h => h.toLowerCase());
  const di = hdr.indexOf('date'), pi = hdr.findIndex(h => h === 'price' || h === 'close');
  if (di < 0 || pi < 0) throw new Error('Expected Date and Price columns (Investing.com Historical Data format).');
  const out = [];
  for (const l of lines.slice(1)) {
    const c = split(l), raw = c[di], v = parseFloat((c[pi] || '').replace(/,/g, ''));
    if (!raw || isNaN(v)) continue;
    let d = null, m;
    if ((m = raw.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/))) d = `${m[3]}-${m[1].padStart(2, '0')}-${m[2].padStart(2, '0')}`;
    else if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) d = raw;
    else { const t = Date.parse(raw); if (!isNaN(t)) d = new Date(t - new Date(t).getTimezoneOffset() * 6e4).toISOString().slice(0, 10); }
    if (d) out.push([d, v]);
  }
  out.sort((a, b) => a[0].localeCompare(b[0]));
  return out.filter((p, i) => i === 0 || p[0] !== out[i - 1][0]);
}
function summarizeJS(h) {
  const L = h[h.length - 1], back = days => { const t = new Date(Date.parse(L[0]) - days * 864e5).toISOString().slice(0, 10); const c = h.filter(p => p[0] <= t); return c.length ? c[c.length - 1][1] : null; };
  return { last: L[1], last_date: L[0], prev: h.length > 1 ? h[h.length - 2][1] : null, chg_1m: back(30) == null ? null : L[1] - back(30), chg_1y: back(365) == null ? null : L[1] - back(365) };
}
V.IMP = (el) => {
  const repo = D.imports?.series || [], local = localImports();
  el.innerHTML = head('IMP', 'Investing.com historical data · import CSV downloads')
    + `<div class="grid">${panel('IMPORT A CSV', `<p class="note" style="margin-top:0">On Investing.com open any instrument → <b>Historical Data</b> → set the range → <b>Download</b> (free account). Then:</p>
        <ol class="note" style="padding-left:18px;line-height:1.7"><li><b>This device only:</b> pick the file below. It's parsed in your browser and saved on this device.</li>
        <li><b>Everywhere:</b> commit the CSV to <code>data/imports/</code> in the repo. The pipeline publishes it as a series for every device.</li></ol>
        <input type="file" id="imp-file" accept=".csv,text/csv" style="margin:6px 0;color:var(--text)"><div id="imp-msg" class="note"></div>
        <div class="links" style="margin-top:8px"><a href="https://www.investing.com/economic-calendar/" target="_blank" rel="noopener">Investing.com calendar</a><a href="https://www.investing.com/rates-bonds/" target="_blank" rel="noopener">Bonds</a><a href="https://www.investing.com/commodities/" target="_blank" rel="noopener">Commodities</a></div>`)}
      ${panel('IMPORTED SERIES', (repo.length || local.length) ? `<table><tr><th>Series</th><th class="r">Last</th><th class="r">Date</th><th class="r">Obs</th><th>Where</th><th></th></tr>
        ${[...repo.map(s => [s, 'repo']), ...local.map(s => [s, 'device'])].map(([s, w]) => `<tr><td><a data-go="S ${s.id}" href="#s-${s.id.toLowerCase()}">${esc(s.name)}</a></td><td class="r">${num(s.last, 2)}</td><td class="r muted">${fdate(s.last_date)}</td><td class="r muted">${s.history.length}</td><td class="muted">${w}</td><td>${w === 'device' ? `<a href="#imp" data-del="${s.id}">remove</a>` : ''}</td></tr>`).join('')}</table>`
        : '<div class="note">Nothing imported yet.</div>', { cls: 'span2', foot: repo.length ? src(D.imports) : '' })}</div>`;
  $('#imp-file', el).onchange = async e => {
    const f = e.target.files[0]; if (!f) return; const msg = $('#imp-msg', el);
    try {
      const h = parseInvestingCSV(await f.text()); if (h.length < 2) throw new Error('No rows found.');
      const name = f.name.replace(/\.csv$/i, '').replace(/ Historical Data.*/i, '').trim();
      const id = (name.toUpperCase().replace(/[^A-Z0-9]/g, '') || 'IMPORT').slice(0, 24);
      const s = { id, name, group: 'Imported', units: 'idx', freq: 'D', history: h, ...summarizeJS(h) };
      const list = localImports().filter(x => x.id !== id); list.push(s); store.set('imports', list);
      if (!localImports().some(x => x.id === id)) throw new Error('This browser blocked local storage, so the import can\'t be kept here. Commit the file to data/imports/ instead.');
      msg.innerHTML = `<span class="up">Imported ${h.length} rows of ${esc(name)}.</span> <a data-go="S ${id}" href="#s-${id.toLowerCase()}">Chart it ›</a>`;
      setTimeout(() => V.IMP(el), 1200);
    } catch (err) { msg.innerHTML = `<span class="down">${esc(err.message)}</span>`; }
  };
  el.querySelectorAll('[data-del]').forEach(a => a.onclick = e => { e.preventDefault(); e.stopPropagation(); store.set('imports', localImports().filter(x => x.id !== a.dataset.del)); V.IMP(el); });
};


// ------------------------------------------------------------------ GLOBE: tankers, chokepoints, supply-chain flows
const loadScript = urls => new Promise((res, rej) => {
  const tryAt = i => { if (i >= urls.length) return rej(new Error('Could not load the map library')); const s = document.createElement('script'); s.src = urls[i]; s.onload = res; s.onerror = () => { s.remove(); tryAt(i + 1); }; document.head.appendChild(s); };
  tryAt(0);
});
async function loadGlobeData() {
  if (!window.d3) await loadScript(['https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.2/d3.min.js', 'https://cdn.jsdelivr.net/npm/d3@7/dist/d3.min.js']);
  if (window.__DATA__) return;
  const get = async (k, f) => { if (D[k]) return; try { const r = await fetch(f); if (r.ok) D[k] = await r.json(); } catch { /* optional */ } };
  await Promise.all([get('portwatch', 'data/portwatch.json'), get('ships', 'data/ships.json'), get('routes', 'data/static/routes.json'), get('land', 'data/static/land.geojson')]);
}
const cpKey = n => String(n || '').toLowerCase().replace(/[^a-z ]/g, ' ').split(/\s+/).filter(w => w && !['strait', 'canal', 'of', 'the', 'passage', 'channel', 'el'].includes(w)).join('');
const G = { rot: [-60, -18], zoom: 1, spin: true, layers: new Set(store.get('globeLayers', ['tankers', 'cargo', 'chokepoints', 'crude', 'lng', 'container', 'grain', 'metals'])), metric: 'tanker', sel: null, hiRoute: null };
const METRICS = { tanker: ['Tankers', 1, 'tanker'], container: ['Containers', 2, 'container'], dry_bulk: ['Dry bulk', 3, 'dry_bulk'], total: ['All vessels', 6, 'total'] };

V.GLOBE = async (el) => {
  el.innerHTML = head('GLOBE', 'Oil tankers, chokepoint traffic & critical supply-chain flows') + '<div class="note" style="padding:20px">Loading map…</div>';
  try { await loadGlobeData(); } catch (e) { el.innerHTML = head('GLOBE') + `<div class="err">${esc(e.message)}. The globe needs the d3 library from cdnjs.</div>`; return; }
  if (!el.isConnected || fromHash().fn !== 'GLOBE') return;
  const pw = D.portwatch, ships = D.ships, R = D.routes, comm = R?.commodities || {};
  const cps = pw?.chokepoints || [];
  const routesThrough = cp => (R?.routes || []).filter(r => r.chokepoints.some(n => cpKey(n) === cpKey(cp.name)));
  const chip = (k, label, color) => `<button class="${G.layers.has(k) ? 'on' : ''}" data-layer="${k}" style="${G.layers.has(k) && color ? `background:${color};border-color:${color}` : ''}">${label}</button>`;
  const tankers = ships?.tankers || [], cargo = ships?.cargo || [];
  const dests = Object.entries(tankers.reduce((a, t) => { const d = (t[6] || '').trim().toUpperCase(); if (d && d.length > 1) a[d] = (a[d] || 0) + 1; return a; }, {})).sort((a, b) => b[1] - a[1]).slice(0, 10);
  const [mLabel, , mKey] = METRICS[G.metric];
  el.innerHTML = head('GLOBE', 'Oil tankers, chokepoint traffic & critical supply-chain flows · drag to rotate, pinch or scroll to zoom, tap for detail')
  + `<div class="tabs" id="g-layers">${chip('tankers', 'Tankers (AIS)', '#ff9f1a')}${chip('cargo', 'Cargo (AIS)', '#5fb0ff')}${chip('chokepoints', 'Chokepoints', '#e6e6e6')}${Object.entries(comm).map(([k, c]) => chip(k, c.label, c.color)).join('')}
      <button id="g-spin" class="${G.spin ? 'on' : ''}">⟳ Spin</button><button id="g-reset">⌖ Reset</button></div>`
  + `<div class="grid">`
  + panel('GLOBE', `<div class="gbox"><div id="g-wrap" style="position:relative;height:min(72vh,680px,calc(100vw + 30px));min-height:340px;touch-action:none;cursor:grab"><canvas id="g-cv" style="display:block;width:100%;height:100%"></canvas>
      
      <div style="position:absolute;right:8px;top:8px;font-size:11px;line-height:1.7;text-align:right;background:rgba(0,0,0,.6);padding:4px 8px" class="muted">
        <span style="color:#ff9f1a">●</span> tanker · <span style="color:#5fb0ff">●</span> cargo<span class="hide-sm"><br>bubble = ${mLabel.toLowerCase()}/day (7D avg)<br><span class="up">●</span> above / <span class="down">●</span> below year-ago</span></div></div><div id="g-card" class="gcard" style="display:none"></div></div>`,
    { cls: 'span2', foot: [pw ? `Chokepoints: <a href="${esc(pw.source_url)}" target="_blank" rel="noopener">IMF PortWatch</a> (data to ${fdate(pw.chokepoints?.[0]?.as_of, 'mdy')})` : 'Chokepoint data not built yet',
      ships ? `Vessels: <a href="${esc(ships.source_url)}" target="_blank" rel="noopener">${esc(ships.source)}</a>, ${ships.window_seconds}s snapshot ${ago(ships.updated)}` : 'Live AIS off (add a free AISSTREAM_API_KEY)',
      'Routes are schematic'].join(' · ') })
  + panel('CHOKEPOINTS · DAILY TRANSITS', cps.length ? `<div class="tabs">${Object.entries(METRICS).map(([k, [l]]) => `<button data-metric="${k}" class="${k === G.metric ? 'on' : ''}">${l}</button>`).join('')}</div>
      <div class="tablewrap"><table><tr><th>Chokepoint</th><th class="r">${mLabel}/day</th><th class="r">vs 1Y</th><th class="r hide-sm">All</th></tr>
      ${[...cps].sort((a, b) => (b[mKey + '_7d'] || 0) - (a[mKey + '_7d'] || 0)).map(c => `<tr class="click" data-cp="${esc(c.id)}"><td>${esc(c.name)}</td><td class="r">${num(c[mKey + '_7d'], 1)}</td>
        <td class="r ${cls(c[mKey + '_yoy'])}">${c[mKey + '_yoy'] == null ? '—' : sign(c[mKey + '_yoy']) + num(c[mKey + '_yoy'], 0) + '%'}</td><td class="r hide-sm">${num(c.total_7d, 0)}</td></tr>`).join('')}</table></div>
      <div class="note" style="margin-top:6px">7-day average transit calls vs the same 7 days a year earlier. AIS-derived estimates; IMF flags them as preliminary.</div>` : missing('IMF PortWatch'), { foot: pw ? esc(pw.citation || src(pw)) : '' })
  + panel('CHOKEPOINT DETAIL', '<div id="g-detail" class="note">Tap a chokepoint on the globe or in the table.</div>', { cls: 'span2' })
  + panel('AIS SNAPSHOT', ships ? `<dl class="kv"><dt>Tankers plotted</dt><dd class="amber">${num(tankers.length, 0)}</dd><dt>Cargo plotted</dt><dd>${num(cargo.length, 0)}</dd><dt>Vessels heard</dt><dd>${num(ships.positions_seen, 0)} in ${ships.window_seconds}s</dd><dt>Snapshot</dt><dd>${ago(ships.updated)}</dd></dl>
      ${dests.length ? `<div class="note" style="margin:10px 0 4px">Top reported tanker destinations</div><table>${dests.map(([d, n]) => `<tr><td>${esc(d)}</td><td class="r">${n}</td></tr>`).join('')}</table>` : ''}
      <div class="note" style="margin-top:8px">Free AIS comes from shore-based receivers, so coverage is dense near coasts and in straits and thin mid-ocean. Ship types are learned from static AIS messages over successive runs, so the tanker count fills in over the first few days. Destinations are typed by crews and unverified.</div>`
      : `<div class="note">Live vessel positions need a free AISStream.io key. Sign up at <a href="https://aisstream.io/" target="_blank" rel="noopener">aisstream.io</a> → API Keys, then add it in GitHub → Settings → Secrets and variables → Actions → New secret <b>AISSTREAM_API_KEY</b>. Each pipeline run then listens for ${'2½'} minutes and plots every tanker heard.</div>`, { foot: ships ? src(ships) : '' })
  + (PREVIEW ? '' : panel('LIVE VESSEL MAP · VESSELFINDER', '<iframe id="g-vf" title="VesselFinder live AIS map" style="width:100%;height:420px;border:0"></iframe>',
      { foot: 'Free embed from <a href="https://www.vesselfinder.com/embed" target="_blank" rel="noopener">VesselFinder</a>; centers on the selected chokepoint. Real-time, all vessel types, includes their coverage.' }))
  + panel('SUPPLY-CHAIN ROUTES', R ? Object.entries(comm).map(([k, c]) => `<div class="note" style="margin:8px 0 2px;color:${c.color}">${esc(c.label.toUpperCase())}</div>` + R.routes.filter(r => r.commodity === k).map(r => `<div class="click" data-route="${esc(r.id)}" style="padding:4px 0;border-bottom:1px solid #161616;cursor:pointer">${esc(r.name)}${r.chokepoints.length ? ` <span class="muted">· via ${esc(r.chokepoints.join(', '))}</span>` : ''}</div>`).join('')).join('')
      + `<div class="note" style="margin-top:8px">${esc(R.note)}</div>` : missing('routes'), { cls: 'full' })
  + `</div>`;

  const wrap = $('#g-wrap', el), cv = $('#g-cv', el), ctx = cv.getContext('2d'), card = $('#g-card', el);
  const proj = d3.geoOrthographic().clipAngle(90).precision(0.4), path = d3.geoPath(proj, ctx), grat = d3.geoGraticule10();
  let W = 0, H = 0, dpr = 1, t0 = performance.now(), dirty = true;
  const resize = () => { dpr = Math.min(2, window.devicePixelRatio || 1); W = wrap.clientWidth; H = wrap.clientHeight; cv.width = W * dpr; cv.height = H * dpr; dirty = true; };
  resize();
  const center = () => [-G.rot[0], -G.rot[1]];
  const visible = (lon, lat) => d3.geoDistance([lon, lat], center()) < Math.PI / 2 - 0.02;
  const mval = c => c[mKey + '_7d'] || 0;
  const maxM = Math.max(1, ...cps.map(mval));
  const cpColor = c => { const y = c[mKey + '_yoy']; return y == null ? '#ff9f1a' : y >= 5 ? '#2fd56a' : y <= -5 ? '#ff5252' : '#ff9f1a'; };
  const radius = c => (4 + Math.sqrt(mval(c) / maxM) * 22) * Math.sqrt(G.zoom);

  function draw(now) {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    proj.translate([W / 2, H / 2]).scale(Math.min(W, H) / 2 * 0.94 * G.zoom).rotate([G.rot[0], G.rot[1], 0]);
    ctx.clearRect(0, 0, W, H);
    const s = proj.scale(), g = ctx.createRadialGradient(W / 2 - s * .3, H / 2 - s * .3, s * .1, W / 2, H / 2, s);
    g.addColorStop(0, '#0b1a2b'); g.addColorStop(1, '#03070d');
    ctx.beginPath(); path({ type: 'Sphere' }); ctx.fillStyle = g; ctx.fill();
    ctx.beginPath(); path(grat); ctx.strokeStyle = '#0f2133'; ctx.lineWidth = .5; ctx.stroke();
    if (D.land) { ctx.beginPath(); path(D.land); ctx.fillStyle = '#242c36'; ctx.fill(); ctx.strokeStyle = '#3a4654'; ctx.lineWidth = .6; ctx.stroke(); }
    ctx.beginPath(); path({ type: 'Sphere' }); ctx.strokeStyle = '#1f3a55'; ctx.lineWidth = 1; ctx.stroke();
    // routes, animated dashes flowing toward destination
    const off = -(now - t0) / 60;
    (R?.routes || []).forEach(r => {
      if (!G.layers.has(r.commodity)) return;
      const hi = G.hiRoute === r.id;
      ctx.beginPath(); path({ type: 'LineString', coordinates: r.path });
      ctx.strokeStyle = comm[r.commodity]?.color || '#888'; ctx.globalAlpha = G.hiRoute && !hi ? .18 : hi ? 1 : .55;
      ctx.lineWidth = hi ? 3 : 1.4; ctx.setLineDash([5, 9]); ctx.lineDashOffset = off; ctx.stroke();
    });
    ctx.setLineDash([]); ctx.globalAlpha = 1;
    // vessels
    const dot = (arr, color, size) => { ctx.fillStyle = color; for (const v of arr) { if (!visible(v[0], v[1])) continue; const p = proj([v[0], v[1]]); if (p) ctx.fillRect(p[0] - size / 2, p[1] - size / 2, size, size); } };
    const sz = Math.min(3.2, 1.3 * Math.sqrt(G.zoom));
    if (G.layers.has('cargo')) { ctx.globalAlpha = .55; dot(cargo, '#5fb0ff', sz); }
    if (G.layers.has('tankers')) { ctx.globalAlpha = .95; dot(tankers, '#ff9f1a', sz + .4); }
    ctx.globalAlpha = 1;
    // chokepoints
    if (G.layers.has('chokepoints')) {
      ctx.font = '11px "IBM Plex Mono", monospace'; ctx.textBaseline = 'middle';
      const shown = cps.filter(c => visible(c.lon, c.lat)).sort((a, b) => mval(b) - mval(a));
      shown.forEach((c, i) => {
        const p = proj([c.lon, c.lat]); if (!p) return; const r = radius(c), col = cpColor(c), sel = G.sel?.type === 'cp' && G.sel.id === c.id;
        ctx.beginPath(); ctx.arc(p[0], p[1], r, 0, Math.PI * 2); ctx.fillStyle = col + '33'; ctx.fill(); ctx.lineWidth = sel ? 2.5 : 1.2; ctx.strokeStyle = sel ? '#fff' : col; ctx.stroke();
        if (i < (G.zoom > 2 ? 30 : 9) || sel) { ctx.fillStyle = sel ? '#fff' : '#cfcfcf'; ctx.fillText(c.name, p[0] + r + 4, p[1]); }
      });
    }
    if (G.sel?.type === 'ship') { const v = G.sel.v; if (visible(v[0], v[1])) { const p = proj([v[0], v[1]]); ctx.beginPath(); ctx.arc(p[0], p[1], 7, 0, Math.PI * 2); ctx.strokeStyle = '#fff'; ctx.lineWidth = 1.5; ctx.stroke(); } }
  }
  let raf;
  const loop = now => {
    if (!cv.isConnected) return;
    if (G.spin && !drag) { G.rot[0] += 0.06; dirty = true; }
    const animRoutes = [...G.layers].some(k => comm[k]);
    if (dirty || animRoutes) { draw(now); dirty = false; }
    raf = requestAnimationFrame(loop);
  };
  raf = requestAnimationFrame(loop);
  document.addEventListener('visibilitychange', () => { if (!document.hidden && cv.isConnected) dirty = true; });

  // interaction: drag rotate, wheel / pinch zoom, tap select
  let drag = null; const pts = new Map(); let pinch0 = null;
  cv.addEventListener('pointerdown', e => { cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]); drag = { x: e.clientX, y: e.clientY, moved: 0 }; G.spin = false; $('#g-spin', el)?.classList.remove('on'); wrap.style.cursor = 'grabbing'; });
  cv.addEventListener('pointermove', e => {
    if (!pts.has(e.pointerId)) return; pts.set(e.pointerId, [e.clientX, e.clientY]);
    if (pts.size === 2) { const [a, b] = [...pts.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]); if (pinch0) { G.zoom = Math.max(.8, Math.min(10, pinch0.z * d / pinch0.d)); dirty = true; } else pinch0 = { d, z: G.zoom }; if (drag) drag.moved = 99; return; }
    if (!drag) return; const dx = e.clientX - drag.x, dy = e.clientY - drag.y; drag.moved += Math.abs(dx) + Math.abs(dy); drag.x = e.clientX; drag.y = e.clientY;
    const k = 0.28 / G.zoom; G.rot[0] += dx * k; G.rot[1] = Math.max(-85, Math.min(85, G.rot[1] - dy * k)); dirty = true;
  });
  const up = e => { pts.delete(e.pointerId); if (pts.size < 2) pinch0 = null; if (drag && drag.moved < 6 && pts.size === 0) pick(e); if (pts.size === 0) drag = null; wrap.style.cursor = 'grab'; };
  cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
  cv.addEventListener('wheel', e => { e.preventDefault(); G.zoom = Math.max(.8, Math.min(10, G.zoom * Math.exp(-e.deltaY * 0.0015))); dirty = true; }, { passive: false });

  function pick(e) {
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    let best = null, bd = Infinity;
    if (G.layers.has('chokepoints')) cps.forEach(c => { if (!visible(c.lon, c.lat)) return; const p = proj([c.lon, c.lat]); const d = Math.hypot(p[0] - x, p[1] - y); if (d < radius(c) + 6 && d < bd) { bd = d; best = { type: 'cp', id: c.id, c }; } });
    if (!best && G.layers.has('tankers')) tankers.forEach(v => { if (!visible(v[0], v[1])) return; const p = proj([v[0], v[1]]); const d = Math.hypot(p[0] - x, p[1] - y); if (d < 10 && d < bd) { bd = d; best = { type: 'ship', v }; } });
    if (!best) { const ll = proj.invert([x, y]); if (ll) (R?.routes || []).forEach(rt => { if (!G.layers.has(rt.commodity)) return; rt.path.forEach(p => { const d = d3.geoDistance(p, ll) * proj.scale(); if (d < 14 && d < bd) { bd = d; best = { type: 'route', r: rt }; } }); }); }
    select(best);
  }
  function select(s) {
    G.sel = s && s.type !== 'route' ? s : null; G.hiRoute = s?.type === 'route' ? s.r.id : null; dirty = true;
    if (!s) { card.style.display = 'none'; return; }
    card.style.display = 'block';
    setTimeout(() => { const x = document.createElement('button'); x.className = 'gclose'; x.textContent = '✕'; x.onclick = () => select(null); card.prepend(x); });
    if (s.type === 'cp') {
      const c = s.c, thru = routesThrough(c);
      card.innerHTML = `<div class="amber" style="font-weight:600">${esc(c.name)}</div><div class="muted">${esc(c.fullname || '')} · 7D avg to ${fdate(c.as_of)}</div>
        <dl class="kv" style="margin-top:6px"><dt>Tankers/day</dt><dd>${num(c.tanker_7d, 1)} <span class="${cls(c.tanker_yoy)}">${c.tanker_yoy == null ? '' : sign(c.tanker_yoy) + num(c.tanker_yoy, 0) + '% y/y'}</span></dd>
        <dt>All vessels/day</dt><dd>${num(c.total_7d, 1)} <span class="${cls(c.total_yoy)}">${c.total_yoy == null ? '' : sign(c.total_yoy) + num(c.total_yoy, 0) + '% y/y'}</span></dd>
        <dt>Tanker DWT/day</dt><dd>${c.tanker_dwt_7d ? num(c.tanker_dwt_7d / 1e6, 2) + 'm t' : '—'}</dd>${c.industries?.length ? `<dt>Top cargo</dt><dd style="white-space:normal">${esc(c.industries.join(', '))}</dd>` : ''}</dl>
        ${thru.length ? `<div class="note" style="margin-top:4px">Routes: ${thru.map(r => esc(r.name)).join(' · ')}</div>` : ''}`;
      showDetail(c); setVF(c.lat, c.lon, 7);
    } else if (s.type === 'ship') {
      const v = s.v; const [lon, lat, sog, cog, mmsi, name, dest, draught, len, t] = v;
      card.innerHTML = `<div class="amber" style="font-weight:600">${esc(name || 'Unnamed tanker')}</div><div class="muted">MMSI ${esc(mmsi)}</div>
        <dl class="kv" style="margin-top:6px"><dt>Position</dt><dd>${num(lat, 3)}, ${num(lon, 3)}</dd><dt>Speed / course</dt><dd>${sog == null ? '—' : num(sog, 1) + ' kn'} / ${cog == null ? '—' : num(cog, 0) + '°'}</dd>
        <dt>Destination</dt><dd>${esc(dest || '—')}</dd><dt>Draught</dt><dd>${draught ? num(draught, 1) + ' m' : '—'}</dd><dt>Length</dt><dd>${len ? len + ' m' : '—'}</dd><dt>Heard</dt><dd>${esc(String(t || '').slice(0, 16).replace('T', ' '))}</dd></dl>
        <div class="links" style="margin-top:4px"><a href="https://www.marinetraffic.com/en/ais/details/ships/mmsi:${encodeURIComponent(mmsi)}" target="_blank" rel="noopener">MarineTraffic ›</a></div>`;
      setVF(lat, lon, 9);
    } else {
      const r = s.r;
      card.innerHTML = `<div style="font-weight:600;color:${comm[r.commodity]?.color}">${esc(r.name)}</div><div class="muted">${esc(comm[r.commodity]?.label || '')} · schematic route</div>
        ${r.chokepoints.length ? `<div style="margin-top:6px">Via ${esc(r.chokepoints.join(' → '))}</div>` : ''}${r.note ? `<div class="note" style="margin-top:4px">${esc(r.note)}</div>` : ''}`;
    }
  }
  function focus(lon, lat, z) {
    const r0 = [...G.rot], r1 = [-lon, -lat], z0 = G.zoom, z1 = z || Math.max(G.zoom, 2.2);
    if (r1[0] - r0[0] > 180) r0[0] += 360; if (r0[0] - r1[0] > 180) r0[0] -= 360;
    G.spin = false; $('#g-spin', el)?.classList.remove('on');
    const ti = d3.interpolate(r0, r1), start = performance.now();
    const step = now => { const k = Math.min(1, (now - start) / 900), e = d3.easeCubicInOut(k); G.rot = ti(e); G.zoom = z0 + (z1 - z0) * e; dirty = true; if (k < 1 && cv.isConnected) requestAnimationFrame(step); };
    requestAnimationFrame(step);
  }
  function showDetail(c) {
    const d = $('#g-detail', el); if (!d) return;
    const ma = col => c.daily.map((r, i) => { if (i < 6) return null; let s = 0; for (let k = i - 6; k <= i; k++) s += c.daily[k][col]; return [r[0], +(s / 7).toFixed(1)]; }).filter(Boolean);
    d.innerHTML = `<div style="margin-bottom:6px"><b class="amber">${esc(c.name)}</b> <span class="muted">daily transit calls, 7-day average · IMF PortWatch</span></div><div id="g-ch"></div><div id="g-ch2" style="margin-top:6px"></div>`;
    chart($('#g-ch', d), { height: 220, series: [{ name: 'Tankers', data: ma(1), color: '#ff9f1a' }, { name: 'Containers', data: ma(2), color: '#5fb0ff' }, { name: 'Dry bulk', data: ma(3), color: '#c084fc' }], tipFmt: v => num(v, 1) + '/day' });
    chart($('#g-ch2', d), { height: 150, series: [{ name: 'Tanker deadweight (m t/day)', data: ma(7).map(p => [p[0], +(p[1] / 1e6).toFixed(2)]), color: '#ff9f1a' }], tipFmt: v => num(v, 2) + 'm t', legend: true });
  }
  function setVF(lat, lon, zoom) {
    const f = $('#g-vf', el); if (!f) return;
    f.srcdoc = `<!DOCTYPE html><html><body style="margin:0;background:#000"><script>var width="100%";var height="420";var latitude="${(+lat).toFixed(2)}";var longitude="${(+lon).toFixed(2)}";var zoom="${zoom}";var names=true;<\/script><script src="https://www.vesselfinder.com/aismap.js"><\/script></body></html>`;
  }
  setVF(26.5, 56.3, 6);

  // controls
  el.querySelectorAll('[data-layer]').forEach(b => b.onclick = () => { const k = b.dataset.layer; G.layers.has(k) ? G.layers.delete(k) : G.layers.add(k); store.set('globeLayers', [...G.layers]); const c = comm[k]?.color || { tankers: '#ff9f1a', cargo: '#5fb0ff', chokepoints: '#e6e6e6' }[k]; b.classList.toggle('on'); b.style.cssText = G.layers.has(k) ? `background:${c};border-color:${c}` : ''; dirty = true; });
  $('#g-spin', el).onclick = e => { G.spin = !G.spin; e.target.classList.toggle('on', G.spin); };
  $('#g-reset', el).onclick = () => { select(null); focus(60, 18, 1); };
  el.querySelectorAll('[data-metric]').forEach(b => b.onclick = () => { G.metric = b.dataset.metric; charts = []; V.GLOBE(el); });
  el.querySelectorAll('[data-cp]').forEach(tr => tr.onclick = () => { const c = cps.find(x => x.id === tr.dataset.cp); if (!c) return; select({ type: 'cp', id: c.id, c }); focus(c.lon, c.lat, 3); wrap.scrollIntoView({ behavior: 'smooth', block: 'center' }); });
  el.querySelectorAll('[data-route]').forEach(dv => dv.onclick = () => { const r = R.routes.find(x => x.id === dv.dataset.route); if (!r) return; G.layers.add(r.commodity); select({ type: 'route', r }); const m = r.path[Math.floor(r.path.length / 2)]; focus(m[0], m[1], 1.4); wrap.scrollIntoView({ behavior: 'smooth', block: 'center' }); });
  const ro = new ResizeObserver(() => { if (cv.isConnected) resize(); }); ro.observe(wrap);
  if (G.sel?.type === 'cp') { const c = cps.find(x => x.id === G.sel.id); if (c) select({ type: 'cp', id: c.id, c }); }
};


// ------------------------------------------------------------------ OWN (ownership) and SPLC (supply chain)
async function ensureData(pairs) {
  if (window.__DATA__) return;
  await Promise.all(pairs.map(async ([k, f]) => { if (D[k]) return; try { const r = await fetch(f); if (r.ok) D[k] = await r.json(); } catch { /* optional */ } }));
}
const fmtSh = v => v == null ? '—' : Math.abs(v) >= 1e9 ? num(v / 1e9, 2) + 'B' : Math.abs(v) >= 1e6 ? num(v / 1e6, 2) + 'M' : Math.abs(v) >= 1e3 ? num(v / 1e3, 1) + 'k' : num(v, 0);
const fmtShChg = v => v == null || v === 0 ? '—' : `<span class="${cls(v)}">${sign(v)}${fmtSh(v)}</span>`;
const TX_CODES = { P: 'Buy', S: 'Sale', A: 'Award', M: 'Option exercise', F: 'Tax withholding', G: 'Gift', D: 'Disposition to issuer', C: 'Conversion', X: 'Option exercise', J: 'Other' };
const tickerPicker = (fn, keys, t) => keys.length ? `<div class="tabs">${keys.map(k => `<button class="${k === t ? 'on' : ''}" data-go="${fn} ${esc(k)}">${esc(k)}</button>`).join('')}</div>` : '';

V.OWN = async (el, t) => {
  el.innerHTML = head(`OWN ${esc(t)}`, 'Ownership') + '<div class="note" style="padding:20px">Loading…</div>';
  await ensureData([['ownership', 'data/ownership.json']]);
  if (!el.isConnected || fromHash().fn !== 'OWN') return;
  const O = D.ownership?.companies?.[normT(t)] ? D.ownership : { source: 'SEC EDGAR (13F data sets, Forms 4, 13D/13G via full-index, 10-K Ex-21)', source_url: 'https://www.sec.gov/dera/data/form-13f', updated: U.co[normT(t)]?.built };
  const keys = Object.keys(D.ownership?.companies || {});
  const o = ownRec(t);
  if (!o) { el.innerHTML = head(`OWN ${esc(t)}`, 'Ownership') + tickerPicker('OWN', keys, t) + `<div class="panel"><div class="body note">${coMissing(t)}</div></div>`; return; }
  const I = o.inst, ins = o.insiders, g = o.gleif, ex = o.ex21;
  const holderRow = r => `<tr><td style="white-space:normal">${esc(r[0])}</td><td class="r">${fmtSh(r[2])}</td><td class="r hide-sm">${r[4] == null ? '—' : num(r[4], 2) + '%'}</td><td class="r hide-sm">${fmtUSD(r[3])}</td><td class="r">${fmtShChg(r[5])}${r[6] ? ` <span class="pill${r[6] === 'new' ? ' sep' : ''}">${r[6]}</span>` : ''}</td></tr>`;
  const net = ins ? ins.summary.buy_value - ins.summary.sell_value : null;
  el.innerHTML = head(`OWN ${esc(t)}`, `${esc(o.name)} · ownership from SEC filings`)
  + tickerPicker('OWN', keys, t)
  + `<div class="grid">`
  + panel('SUMMARY', `<div class="tiles">
      <div class="tile"><div class="n">13F holders</div><div class="v">${I ? num(I.holders, 0) : '—'}</div><div class="c muted">${I ? `${sign(I.holders - I.prev_holders)}${I.holders - I.prev_holders} QoQ · ${fdate(I.period, 'mdy')}` : ''}</div></div>
      <div class="tile"><div class="n">Held by 13F filers</div><div class="v">${I?.inst_pct_out == null ? '—' : num(I.inst_pct_out, 1) + '%'}</div><div class="c muted">${I ? fmtSh(I.total_shares) + ' sh' : ''}</div></div>
      <div class="tile"><div class="n">New / exited positions</div><div class="v">${I ? `<span class="up">${I.new_positions}</span> / <span class="down">${I.exited}</span>` : '—'}</div><div class="c muted">vs ${I ? fdate(I.prev_period, 'my') : ''}</div></div>
      <div class="tile"><div class="n">Insider net, 90D</div><div class="v ${cls(net)}">${net == null ? '—' : (net < 0 ? '-' : '') + fmtUSD(Math.abs(net))}</div><div class="c muted">${ins ? `${ins.summary.buyers} buyers · ${ins.summary.sellers} sellers (open market)` : ''}</div></div>
      <div class="tile"><div class="n">5%+ holder filings</div><div class="v">${o.beneficial?.length ?? '—'}</div><div class="c muted">13D / 13G</div></div>
      <div class="tile"><div class="n">Subsidiaries</div><div class="v">${g?.children?.total ?? ex?.count ?? '—'}</div><div class="c muted">${g ? 'GLEIF' : ex ? '10-K Ex-21' : ''}</div></div>
    </div>`, { cls: 'full', foot: src(O) })
  + panel(`TOP HOLDERS · 13F · ${I ? fdate(I.period, 'mdy').toUpperCase() : ''}`, I ? `<div class="tablewrap"><table><tr><th>Holder</th><th class="r">Shares</th><th class="r hide-sm">% out</th><th class="r hide-sm">Value</th><th class="r">QoQ Δ</th></tr>${I.top.map(holderRow).join('')}</table></div>
      <div class="note" style="margin-top:6px">From the SEC's quarterly 13F data sets (managers with $100M+ in US equities). Positions are as of quarter-end and filed up to 45 days later. Excludes options. % out uses the latest cover-page share count${o.shares_out ? ` (${fmtSh(o.shares_out)})` : ''}. Share class CUSIP ${esc(I.cusip)}.</div>` : missing('13F'), { cls: 'span2' })
  + panel('BIGGEST BUYERS · QoQ', I?.buyers?.length ? `<table>${I.buyers.map(r => `<tr><td style="white-space:normal">${esc(r[0])}</td><td class="r">${fmtShChg(r[5])}</td></tr>`).join('')}</table>` : '<div class="note">None reported.</div>')
  + panel('BIGGEST SELLERS · QoQ', I?.sellers?.length ? `<table>${I.sellers.map(r => `<tr><td style="white-space:normal">${esc(r[0])}${r[6] === 'exited' ? ' <span class="pill">exited</span>' : ''}</td><td class="r">${fmtShChg(r[5])}</td></tr>`).join('')}</table>` : '<div class="note">None reported.</div>')
  + panel('INSIDER TRANSACTIONS · FORM 4', ins?.rows?.length ? `<div class="note" style="margin-bottom:6px">Last 90 days, open market: bought ${fmtUSD(ins.summary.buy_value)}, sold ${fmtUSD(ins.summary.sell_value)}.${backfill(ins)}</div><div class="tablewrap"><table><tr><th>Date</th><th>Insider</th><th>Type</th><th class="r">Shares</th><th class="r hide-sm">Price</th><th class="r hide-sm">Value</th><th class="r hide-sm">Owned after</th></tr>
      ${ins.rows.slice(0, 40).map(x => `<tr><td>${fdate(x.date)}</td><td style="white-space:normal"><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.owner)}</a><div class="muted">${esc(x.role)}</div></td>
        <td class="${x.code === 'P' ? 'up' : x.code === 'S' ? 'down' : 'muted'}">${esc(TX_CODES[x.code] || x.code)}</td><td class="r">${x.ad === 'D' ? '-' : ''}${fmtSh(x.shares)}</td><td class="r hide-sm">${x.price ? '$' + num(x.price, 2) : '—'}</td>
        <td class="r hide-sm">${x.price && x.shares ? fmtUSD(x.price * x.shares) : '—'}</td><td class="r hide-sm">${fmtSh(x.after)}</td></tr>`).join('')}</table></div>` : `<div class="note">No Form 4 filings in the look-back window.${backfill(ins)}</div>`, { cls: 'span2', foot: 'Codes: Buy/Sale = open-market (P/S). Awards, exercises and tax withholding are compensation-related.' })
  + panel('5%+ HOLDERS · 13D / 13G', o.beneficial?.length ? `<table>${o.beneficial.map(b => `<tr><td>${fdate(b.filed, 'mdy')}</td><td style="white-space:normal"><a href="${esc(b.url)}" target="_blank" rel="noopener">${esc(b.holder || 'View filing')}</a></td><td class="muted">${esc(b.form.replace('SCHEDULE ', 'SC '))}</td></tr>`).join('')}</table>
      <div class="note" style="margin-top:6px">13D = active intent; 13G = passive. Amendments (/A) update the stake.</div>` : '<div class="note">No recent 13D/13G filings on this company.</div>')
  + panel('CORPORATE STRUCTURE', `<div id="own-gleif">${g ? `<dl class="kv"><dt>Legal name</dt><dd>${esc(g.legal_name)}</dd><dt>LEI</dt><dd><a href="${esc(g.url)}" target="_blank" rel="noopener">${esc(g.lei)}</a></dd><dt>Jurisdiction</dt><dd>${esc(g.jurisdiction || '—')}</dd>
        <dt>Ultimate parent</dt><dd>${g.ultimate_parent ? esc(g.ultimate_parent.name) : 'None reported (top of group)'}</dd><dt>Subsidiaries with LEIs</dt><dd>${num(g.children.total, 0)}</dd></dl>
        ${g.children.by_country.length ? `<div class="note" style="margin:8px 0 4px">By country (GLEIF)</div>${barList(g.children.by_country.slice(0, 10))}` : ''}` : o.universe ? '<div class="note">Looking up GLEIF…</div>' : '<div class="note">No GLEIF record matched. Pin one in LEI_OVERRIDES in config.py.</div>'}</div>
      ${ex ? `<div class="note" style="margin:10px 0 4px">10-K Exhibit 21: ${num(ex.count, 0)} subsidiaries listed (<a href="${esc(ex.url)}" target="_blank" rel="noopener">filed ${fdate(ex.filed, 'mdy')}</a>)</div>${barList(ex.by_jurisdiction.slice(0, 10))}
        <details style="margin-top:6px"><summary class="note" style="cursor:pointer">Show subsidiaries</summary><table>${ex.rows.slice(0, 150).map(r => `<tr><td style="white-space:normal">${esc(r[0])}</td><td class="muted">${esc(r[1])}</td></tr>`).join('')}</table></details>` : ''}`,
      { cls: 'span2', foot: 'GLEIF Level 2 covers accounting-consolidation parents and children that hold LEIs. Exhibit 21 is the company\'s own list of significant subsidiaries.' })
  + `</div>`;
  if (!g && o.universe) gleifLive(o.name, $('#own-gleif', el));
};
function backfill(ins) {
  if (!ins?.since) return '';
  const lag = (Date.now() - new Date(ins.since)) / 864e5;
  return lag < 85 ? ` <span class="muted">The market-wide Form 4 archive is still backfilling: filings before ${fdate(ins.since, 'mdy')} may be incomplete.</span>` : '';
}
// GLEIF (Legal Entity Identifier) parent / subsidiary lookup, straight from the browser for any company.
const jsNorm = s => { const SUF = new Set(['INC', 'INCORPORATED', 'CORP', 'CORPORATION', 'CO', 'COMPANY', 'LTD', 'LIMITED', 'PLC', 'LLC', 'LP', 'SA', 'AG', 'NV', 'SE', 'THE', 'DEL', 'NEW', 'HOLDINGS', 'HLDGS', 'COM', 'CL', 'CLASS', 'A', 'B', 'C', 'TR']);
  const t = String(s || '').toUpperCase().replace(/\/[A-Z]{2}\//g, ' ').replace(/&/g, ' ').replace(/'/g, '').split(/[^A-Z0-9]+/).filter(Boolean);
  while (t.length && SUF.has(t[t.length - 1])) t.pop(); return t.filter(x => x !== 'THE').join(''); };
async function gleifLive(name, box) {
  if (!box || !name) return;
  const api = 'https://api.gleif.org/api/v1', j = async u => { const r = await fetch(api + u, { headers: { Accept: 'application/vnd.api+json' } }); if (!r.ok) throw new Error(r.status); return r.json(); };
  const fallback = `<div class="note">No GLEIF match found automatically. <a href="https://search.gleif.org/#/search/simpleSearch=${encodeURIComponent(name)}" target="_blank" rel="noopener">Search GLEIF for ${esc(name)} ›</a></div>`;
  try {
    const want = jsNorm(name), clean = name.replace(/\s*\/[A-Z]{2}\/\s*/g, ' ').trim();
    let rec = null;
    for (const q of [`filter[entity.legalName]=${encodeURIComponent(clean)}`, `filter[fulltext]=${encodeURIComponent(clean)}`]) {
      const res = await j(`/lei-records?${q}&page[size]=25`);
      rec = (res.data || []).find(r => jsNorm(r.attributes?.entity?.legalName?.name) === want && r.attributes?.registration?.status !== 'LAPSED') || (res.data || []).find(r => jsNorm(r.attributes?.entity?.legalName?.name) === want);
      if (rec) break;
    }
    if (!box.isConnected) return;
    if (!rec) { box.innerHTML = fallback; return; }
    const lei = rec.id, a = rec.attributes;
    const [kids, par] = await Promise.all([j(`/lei-records/${lei}/ultimate-children?page[size]=200`).catch(() => null), j(`/lei-records/${lei}/ultimate-parent`).catch(() => null)]);
    const total = kids?.meta?.pagination?.total ?? (kids?.data || []).length, by = {};
    (kids?.data || []).forEach(c => { const cc = c.attributes?.entity?.legalAddress?.country || '?'; by[cc] = (by[cc] || 0) + 1; });
    const ctry = Object.entries(by).sort((x, y) => y[1] - x[1]);
    if (!box.isConnected) return;
    box.innerHTML = `<dl class="kv"><dt>Legal name</dt><dd>${esc(a.entity.legalName.name)}</dd><dt>LEI</dt><dd><a href="https://search.gleif.org/#/record/${lei}" target="_blank" rel="noopener">${lei}</a></dd><dt>Jurisdiction</dt><dd>${esc(a.entity.jurisdiction || '—')}</dd>
      <dt>Ultimate parent</dt><dd>${par?.data ? esc(par.data.attributes.entity.legalName.name) : 'None reported (top of group)'}</dd><dt>Subsidiaries with LEIs</dt><dd>${num(total, 0)}</dd></dl>
      ${ctry.length ? `<div class="note" style="margin:8px 0 4px">By country (GLEIF${total > 200 ? ', first 200' : ''})</div>${barList(ctry.slice(0, 10))}` : ''}`;
  } catch { if (box.isConnected) box.innerHTML = fallback; }
}
function barList(pairs) {
  const max = Math.max(1, ...pairs.map(p => p[1]));
  return `<table>${pairs.map(([k, v]) => `<tr><td style="width:40%">${esc(k)}</td><td><span style="display:inline-block;height:8px;width:${Math.max(2, v / max * 100)}%;background:var(--amber-dim)"></span></td><td class="r" style="width:1%">${v}</td></tr>`).join('')}</table>`;
}

V.SPLC = async (el, t) => {
  el.innerHTML = head(`SPLC ${esc(t)}`, 'Supply chain') + '<div class="note" style="padding:20px">Loading…</div>';
  await ensureData([['splc', 'data/splc.json']]);
  if (!el.isConnected || fromHash().fn !== 'SPLC') return;
  const keys = Object.keys(D.splc?.companies || {});
  const s = splcRec(t);
  const S = D.splc?.companies?.[normT(t)] ? D.splc : { source: 'SEC Financial Statement & Notes data sets (every filer\'s tagged concentration-risk facts)', source_url: 'https://www.sec.gov/data-research/financial-statement-notes-data-sets', updated: U.co[normT(t)]?.built };
  if (!s) { el.innerHTML = head(`SPLC ${esc(t)}`, 'Supply chain') + tickerPicker('SPLC', keys, t) + `<div class="panel"><div class="body note">${coMissing(t)}</div></div>`; return; }
  await loadIdx();
  if (!el.isConnected || fromHash().fn !== 'SPLC') return;
  const known = tk => keys.includes(tk) || !!U.idx?.has(tk);
  const basisLbl = b => ({ revenue: '% of revenue', receivables: '% of receivables', purchases: '% of purchases' }[b] || '%');
  const custs = s.customers || [], ownSup = s.suppliers || [], rev = s.reverse || [];
  const left = [...rev.map(r => ({ name: r.supplier, ticker: r.ticker, pct: r.pct, note: `${num(r.pct, 0)}% of their ${r.basis === 'receivables' ? 'receivables' : 'revenue'}`, short: `${num(r.pct, 0)}% of their ${r.basis === 'receivables' ? 'AR' : 'rev'}`, kind: 'rev' })),
                ...ownSup.map(r => ({ name: r.name, ticker: r.ticker, pct: r.pct, note: `${num(r.pct, 0)}% of ${t} ${r.basis === 'purchases' ? 'purchases' : r.basis || ''}`, short: `${num(r.pct, 0)}% of buys`, kind: 'own', anon: r.anonymized }))];
  const right = custs.filter(c => c.basis !== 'receivables' || !custs.some(d => d.name === c.name && d.basis === 'revenue'))
    .map(c => ({ name: c.name, ticker: c.ticker, pct: c.pct, note: `${num(c.pct, 0)}% of ${t} ${c.basis === 'receivables' ? 'receivables' : 'revenue'}`, short: `${num(c.pct, 0)}% of ${c.basis === 'receivables' ? 'AR' : 'rev'}`, anon: c.anonymized }));
  const link = x => x.ticker ? `<a data-go="${known(x.ticker) ? 'SPLC' : 'DES'} ${esc(x.ticker)}" href="#">${esc(x.name)}</a> <span class="muted">${esc(x.ticker)}</span>` : esc(x.name);
  el.innerHTML = head(`SPLC ${esc(t)}`, `${esc(s.name)} · disclosed suppliers and customers`)
  + tickerPicker('SPLC', keys, t)
  + `<div class="grid">`
  + panel('NETWORK', '<div id="splc-net"></div>', { cls: 'full', foot: 'Left: suppliers (companies that report ' + esc(t) + ' as a major customer, plus ' + esc(t) + '\'s own disclosed supplier concentrations). Right: customers ' + esc(t) + ' discloses. Line weight = % share. Tap a public counterparty to open it.' })
  + panel(`CUSTOMERS · DISCLOSED BY ${esc(t)}`, custs.length ? `<table><tr><th>Customer</th><th class="r">Share</th><th class="r hide-sm">Period</th></tr>${custs.map(c => `<tr><td style="white-space:normal">${link(c)}${c.anonymized ? ' <span class="pill">anonymized</span>' : ''}</td><td class="r">${num(c.pct, 1)}%<div class="muted">${basisLbl(c.basis)}</div></td><td class="r hide-sm muted">${fdate(c.end, 'my')}</td></tr>`).join('')}</table>`
      : '<div class="note">No customer concentration tagged in the latest 10-K. Companies only must disclose customers at 10%+ of revenue.</div>', { foot: s.filing ? `<a href="${esc(s.filing.url)}" target="_blank" rel="noopener">10-K filed ${fdate(s.filing.filed, 'mdy')}</a>` : '' })
  + panel(`SUPPLIERS · WHO SELLS TO ${esc(t)}`, rev.length ? `<table><tr><th>Supplier</th><th class="r">${esc(t)} share</th><th class="r hide-sm">Period</th></tr>${rev.map(r => `<tr><td style="white-space:normal">${link({ name: r.supplier, ticker: r.ticker })}<div class="muted"><a href="${esc(r.url)}" target="_blank" rel="noopener">10-K</a> · tagged as "${esc(r.label)}"</div></td><td class="r">${num(r.pct, 1)}%<div class="muted">of their ${r.basis === 'receivables' ? 'receivables' : 'revenue'}</div></td><td class="r hide-sm muted">${fdate(r.end, 'my')}</td></tr>`).join('')}</table>`
      : s.method === 'graph' ? `<div class="note">No SEC filer's recent annual report tags ${esc(t)} by name as a major customer.</div>` : `<div class="note">No other filer tagged ${esc(t)} as a major customer among the ${s.candidates_checked ?? 0} candidates checked.</div>`,
      { foot: s.method === 'graph' ? 'Matched across every SEC filer\'s tagged customer disclosures (exact company-name match).' : `Candidates from EDGAR full-text search, confirmed in each supplier's own XBRL (${s.candidates_checked ?? 0} checked).` })
  + (ownSup.length ? panel(`SUPPLIER CONCENTRATION · DISCLOSED BY ${esc(t)}`, `<table>${ownSup.map(c => `<tr><td style="white-space:normal">${link(c)}${c.anonymized ? ' <span class="pill">anonymized</span>' : ''}</td><td class="r">${num(c.pct, 1)}%<div class="muted">${basisLbl(c.basis)}</div></td></tr>`).join('')}</table>`) : '')
  + panel('COVERAGE', `<div class="note" style="line-height:1.6">Built only from relationships companies are required to disclose in SEC filings, typically customers at 10% or more of revenue, plus voluntary supplier concentrations. Many are anonymized ("Customer A"). Smaller relationships, private companies and non-SEC filers aren't visible here. Bloomberg's SPLC adds analyst-estimated links, which this terminal doesn't.</div>`, { foot: src(S) })
  + `</div>`;
  drawNetwork($('#splc-net', el), t, left, right, tk => (known(tk) ? 'SPLC ' : 'DES ') + tk);
};
function drawNetwork(box, center, left, right, goFor) {
  const draw = () => {
    const W = Math.max(320, box.clientWidth), rows = Math.max(left.length, right.length, 3), H = Math.min(900, 60 + rows * 38);
    const cx = W / 2, cy = (H + 20) / 2, lx = W < 500 ? Math.min(118, W * 0.32) : Math.min(210, W * 0.26), rx = W - lx, maxPct = Math.max(10, ...left.concat(right).map(n => n.pct || 0));
    const place = (arr, x) => arr.map((n, i) => ({ ...n, x, y: arr.length === 1 ? cy : 44 + i * ((H - 70) / Math.max(1, arr.length - 1)) }));
    const L = place(left, lx), Rn = place(right, rx), trunc = (s, k) => s.length > k ? s.slice(0, k - 1) + '…' : s, narrow = W < 500, maxC = narrow ? 14 : 28;
    const edge = (n, side) => { const w = 1 + (n.pct || 0) / maxPct * 7, c = side === 'L' ? '#c084fc' : '#5fb0ff';
      return `<path d="M${cx},${cy} C${(cx + n.x) / 2},${cy} ${(cx + n.x) / 2},${n.y} ${n.x},${n.y}" fill="none" stroke="${c}" stroke-opacity="${n.anon ? .35 : .75}" stroke-width="${w}"${n.anon ? ' stroke-dasharray="3 3"' : ''}/>`; };
    const node = (n, side) => `<g ${n.ticker ? `data-go="${esc(goFor(n.ticker))}" style="cursor:pointer"` : ''}><rect x="${side === 'L' ? n.x - lx + 2 : n.x - 8}" y="${n.y - 14}" width="${lx}" height="30" fill="transparent"/><circle cx="${n.x}" cy="${n.y}" r="5" fill="${side === 'L' ? '#c084fc' : '#5fb0ff'}"/>
      <text x="${side === 'L' ? n.x - 9 : n.x + 9}" y="${n.y - 2}" text-anchor="${side === 'L' ? 'end' : 'start'}" fill="${n.ticker ? 'var(--text)' : '#9a9a9a'}" font-size="11">${esc(narrow ? (n.ticker || trunc(n.name, maxC)) : trunc(n.name, maxC) + (n.ticker ? ' · ' + n.ticker : ''))}</text>
      <text x="${side === 'L' ? n.x - 9 : n.x + 9}" y="${n.y + 11}" text-anchor="${side === 'L' ? 'end' : 'start'}" fill="#777" font-size="10">${esc(narrow ? n.short : n.note)}</text></g>`;
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" style="display:block;width:100%;height:auto">
      <text x="${lx}" y="14" text-anchor="end" fill="#c084fc" font-size="11">SUPPLIERS</text><text x="${rx}" y="14" fill="#5fb0ff" font-size="11">CUSTOMERS</text>
      ${L.map(n => edge(n, 'L')).join('')}${Rn.map(n => edge(n, 'R')).join('')}${L.map(n => node(n, 'L')).join('')}${Rn.map(n => node(n, 'R')).join('')}
      <circle cx="${cx}" cy="${cy}" r="26" fill="#1a1200" stroke="var(--amber)" stroke-width="2"/><text x="${cx}" y="${cy + 4}" text-anchor="middle" fill="var(--amber)" font-size="12" font-weight="600">${esc(center)}</text>
      ${!left.length && !right.length ? `<text x="${cx}" y="${cy + 50}" text-anchor="middle" fill="#777" font-size="11">No disclosed relationships found</text>` : ''}</svg>`;
  };
  draw(); charts.push({ el: box, opts: null, redraw: draw });
}


// ------------------------------------------------------------------ quick launch + welcome tour (for showing people)
const SHOWCASE = [
  ['GLOBE', 'Shipping globe', 'Tankers, chokepoint traffic and supply-chain routes'],
  ['YC', 'Treasury curve', 'Par yield curve vs 1W / 1M / 1Y ago, 2s10s'],
  ['FED', 'Fed policy', 'FOMC calendar, SOFR / EFFR, balance sheet'],
  ['LIQ', 'Dollar liquidity', 'Fed assets − Treasury cash − reverse repo'],
  ['COT', 'Positioning', 'CFTC futures positioning vs 3-year range'],
  ['CORR', 'Correlations', 'Cross-asset correlation matrix and pairs'],
  ['ECST', 'Macro dashboard', '50+ US series with 1M / 1Y changes'],
  ['GLBR', 'Global rates', 'ECB, €STR and sovereign 10Ys'],
  ['@OWN', 'Ownership', '13F holders, insider trades, 5% holders'],
  ['INS', 'Insider wire', 'Daily Form 4 and 13D/13G filings, newest first'],
  ['@SPLC', 'Supply chain', 'Disclosed customers and suppliers network'],
  ['FUT', 'Futures specs', 'CME / ICE contract terms and expiries'],
  ['AUC', 'Treasury auctions', 'Schedule and results with bid-to-cover'],
];
const demoTicker = () => (D.filings?.companies || [])[0]?.ticker || state.ticker;
const showcaseCmd = c => c.startsWith('@') ? `${c.slice(1)} ${D.meta?.demo ? demoTicker() : state.ticker}` : c;
function quickLaunch(limit) {
  return `<div class="fncards">${SHOWCASE.slice(0, limit || SHOWCASE.length).map(([c, n, d]) => `<div class="fncard" data-go="${esc(showcaseCmd(c))}"><b>${esc(showcaseCmd(c))}</b>${esc(n)}<div class="muted" style="margin-top:3px;font-size:11px">${esc(d)}</div></div>`).join('')}</div>
    <div class="note" style="margin-top:8px">Type any code in the command bar, e.g. <span class="amber">${D.meta?.demo ? 'ACME OWN' : 'AAPL OWN'}</span> or <span class="amber">S DGS10</span>. Tap rows, tiles and chart points for detail. <a href="#" data-go="HELP">All functions ›</a></div>`;
}
function showTour() {
  if (document.getElementById('tour')) return;
  const demo = !!D.meta?.demo;
  const d = document.createElement('div');
  d.id = 'tour';
  d.innerHTML = `<div class="tour-card" role="dialog" aria-label="About FT Terminal">
    <div class="tour-head"><span class="brand">FT&#9656;</span><b>FT Terminal</b><button class="gclose" data-close="1" aria-label="Close">✕</button></div>
    <p>An open-source, Bloomberg-style market terminal built entirely on <b>free, primary-source data</b>: FRED, U.S. Treasury, Federal Reserve, SEC EDGAR, CFTC, ECB, IMF PortWatch and CME/ICE. It runs on a phone or laptop and costs $0 to host.</p>
    ${demo ? '<p class="tour-note">This shareable demo uses <b>sample numbers and fictional companies</b> so it can run anywhere. The deployed version refreshes real data automatically on weekdays and adds live TradingView quotes and charts.</p>' : ''}
    <div class="note" style="margin:10px 0 6px">Try these</div>
    ${quickLaunch(window.innerWidth < 760 ? 6 : 12)}
    <ul class="note" style="line-height:1.7;padding-left:18px;margin:10px 0">
      <li>Command bar: a function code, optionally with a ticker (<span class="amber">GLOBE</span>, <span class="amber">${demo ? 'ACME' : 'NVDA'} SPLC</span>). <span class="amber">MENU</span> lists everything.</li>
      <li>Every number links to its source. <span class="amber">SRC</span> shows each feed's status.</li>
    </ul>
    <button class="tour-go" data-close="1">Start exploring</button></div>`;
  document.body.appendChild(d);
  const close = () => { d.remove(); store.set('toured', true); try { sessionStorage.setItem('ft.toured', '1'); } catch { /* no storage */ } };
  d.addEventListener('click', e => { if (e.target === d || e.target.closest('[data-close]')) close(); else if (e.target.closest('[data-go]')) close(); });
}
document.addEventListener('click', e => { const t = e.target.closest('[data-tour]'); if (t) { e.preventDefault(); showTour(); } });

// ------------------------------------------------------------------ INS: insider & 5%+ holder wire (all watchlist names, newest first)
function wireRows() {
  const C = D.ownership?.companies || {}, rows = [];
  for (const [t, o] of Object.entries(C)) {
    (o.insiders?.rows || []).forEach(x => rows.push({ t, date: x.date, kind: 'insider', code: x.code, who: x.owner, role: x.role, shares: x.shares, price: x.price, ad: x.ad, url: x.url }));
    (o.beneficial || []).forEach(b => rows.push({ t, date: b.filed, kind: '5pct', code: b.form.replace('SCHEDULE ', 'SC '), who: b.holder || 'View filing', url: b.url }));
  }
  return rows.sort((a, b) => b.date.localeCompare(a.date));
}
function wireTable(rows, compact = false) {
  if (!rows.length) return '<div class="note">No filings in the window.</div>';
  return `<div class="tablewrap"><table><tr><th>Date</th><th>Tkr</th><th>Filer</th><th>Type</th>${compact ? '' : '<th class="r">Shares</th><th class="r hide-sm">Value</th>'}</tr>${rows.map(r => {
    const type = r.kind === '5pct' ? `<span class="pill${/13D/.test(r.code) ? ' sep' : ''}">${esc(r.code)}</span>` : `<span class="${r.code === 'P' ? 'up' : r.code === 'S' ? 'down' : 'muted'}">${esc(TX_CODES[r.code] || r.code)}</span>`;
    return `<tr><td>${fdate(r.date)}</td><td><a data-go="OWN ${esc(r.t)}" href="#own-${esc(r.t.toLowerCase())}">${esc(r.t)}</a></td>
      <td style="white-space:normal"><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.who)}</a>${r.role ? `<div class="muted">${esc(r.role)}</div>` : ''}</td><td>${type}</td>
      ${compact ? '' : `<td class="r">${r.shares == null ? '—' : (r.ad === 'D' ? '-' : '') + fmtSh(r.shares)}</td><td class="r hide-sm">${r.price && r.shares ? fmtUSD(r.price * r.shares) : '—'}</td>`}</tr>`; }).join('')}</table></div>`;
}
V.INS = async (el, _a, tab) => {
  el.innerHTML = head('INS', 'Insider & 5%+ holder wire') + '<div class="note" style="padding:20px">Loading…</div>';
  await ensureData([['ownership', 'data/ownership.json']]);
  if (U.wire === undefined && !PREVIEW) { try { const r = await fetch(`data/u/wire.json?v=${BUST}`); U.wire = r.ok ? await r.json() : null; } catch { U.wire = null; } }
  if (!el.isConnected || fromHash().fn !== 'INS') return;
  tab = tab || (U.wire?.rows?.length ? 'mkt' : 'all');
  if (tab === 'mkt' && U.wire) return insMarket(el, U.wire);
  if (!D.ownership) { el.innerHTML = head('INS', 'Insider & 5%+ holder wire') + missing('ownership'); return; }
  const all = wireRows(), cut30 = new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10);
  const r30 = all.filter(r => r.date >= cut30), val = r => (r.shares || 0) * (r.price || 0);
  const buys = r30.filter(r => r.code === 'P'), sells = r30.filter(r => r.code === 'S'), fives = r30.filter(r => r.kind === '5pct');
  const shown = tab === 'open' ? all.filter(r => r.code === 'P' || r.code === 'S') : tab === '5pct' ? all.filter(r => r.kind === '5pct') : all;
  el.innerHTML = head('INS', `Insider (Form 4) and 5%+ holder (13D/13G) filings across the watchlist · refreshed every pipeline run · updated ${ago(D.ownership.updated)}`)
    + `<div class="grid">${panel('LAST 30 DAYS', `<div class="tiles">
        <div class="tile"><div class="n">Open-market buys</div><div class="v up">${fmtUSD(buys.reduce((a, r) => a + val(r), 0))}</div><div class="c muted">${buys.length} trades · ${new Set(buys.map(r => r.t)).size} companies</div></div>
        <div class="tile"><div class="n">Open-market sales</div><div class="v down">${fmtUSD(sells.reduce((a, r) => a + val(r), 0))}</div><div class="c muted">${sells.length} trades · ${new Set(sells.map(r => r.t)).size} companies</div></div>
        <div class="tile"><div class="n">13D / 13G filings</div><div class="v">${fives.length}</div><div class="c muted">${fives.filter(r => /13D/.test(r.code)).length} activist (13D)</div></div>
        <div class="tile"><div class="n">All Form 4 filings</div><div class="v">${r30.filter(r => r.kind === 'insider').length}</div><div class="c muted">incl. awards & tax withholding</div></div></div>`, { cls: 'full', foot: src(D.ownership) })}
      ${panel('WIRE', `<div class="tabs">${[...(U.wire ? [['mkt', 'Market-wide']] : []), ['all', 'Watchlist: all'], ['open', 'Watchlist: buys & sales'], ['5pct', 'Watchlist: 5%+ holders']].map(([k, l]) => `<button data-wt="${k}" class="${k === tab ? 'on' : ''}">${l}</button>`).join('')}</div>${wireTable(shown.slice(0, 120))}`,
        { cls: 'full', foot: 'Buy/Sale = open-market (Form 4 codes P/S); awards, option exercises and tax withholding are compensation-related. 13D = active intent, 13G = passive. Tap a ticker for its full ownership screen.' })}</div>`;
  el.querySelectorAll('[data-wt]').forEach(b => b.onclick = () => V.INS(el, null, b.dataset.wt));
};
function insMarket(el, W, sub = 'open') {
  const rows = W.rows || [], val = r => (r.shares || 0) * (r.price || 0);
  const buys = rows.filter(r => r.code === 'P'), sells = rows.filter(r => r.code === 'S'), fives = rows.filter(r => r.kind === '5pct');
  const shown = sub === 'buys' ? buys : sub === 'sells' ? sells : sub === '5pct' ? fives : rows;
  const topBuys = Object.entries(buys.reduce((m, r) => (m[r.t] = (m[r.t] || 0) + val(r), m), {})).sort((x, y) => y[1] - x[1]).slice(0, 10);
  el.innerHTML = head('INS', `Every SEC-registered company · open-market insider trades of $100k+ and 13D/13G filings, last 14 days · updated ${ago(W.updated)}`)
    + `<div class="grid">${panel('LAST 14 DAYS · MARKET-WIDE', `<div class="tiles">
        <div class="tile"><div class="n">Insider buying</div><div class="v up">${fmtUSD(buys.reduce((a, r) => a + val(r), 0))}</div><div class="c muted">${buys.length} trades · ${new Set(buys.map(r => r.t)).size} companies</div></div>
        <div class="tile"><div class="n">Insider selling</div><div class="v down">${fmtUSD(sells.reduce((a, r) => a + val(r), 0))}</div><div class="c muted">${sells.length} trades · ${new Set(sells.map(r => r.t)).size} companies</div></div>
        <div class="tile"><div class="n">13D / 13G filings</div><div class="v">${fives.length}</div><div class="c muted">${fives.filter(r => /13D/.test(r.code)).length} activist (13D)</div></div></div>${backfill({ since: W.form4_complete_since })}`, { cls: 'span2', foot: 'Source: SEC EDGAR Form 4 XML and full-index · trades under $100k are on each company\'s OWN screen' })}
      ${panel('MOST BOUGHT BY INSIDERS', topBuys.length ? `<table>${topBuys.map(([t, v]) => `<tr class="click" data-go="OWN ${esc(t)}"><td class="amber">${esc(t)}</td><td class="r up">${fmtUSD(v)}</td></tr>`).join('')}</table>` : '<div class="note">No open-market buys of $100k+ in the window.</div>')}
      ${panel('WIRE', `<div class="tabs">${[['mkt', 'Market-wide'], ['all', 'Watchlist']].map(([k, l]) => `<button data-wt="${k}" class="${k === 'mkt' ? 'on' : ''}">${l}</button>`).join('')}</div>
        <div class="tabs">${[['open', 'All'], ['buys', 'Buys'], ['sells', 'Sales'], ['5pct', '5%+ holders']].map(([k, l]) => `<button data-ws="${k}" class="${k === sub ? 'on' : ''}">${l}</button>`).join('')}</div>${wireTable(shown.slice(0, 200))}`,
        { cls: 'full', foot: 'Buy/Sale = open-market (Form 4 codes P/S). 13D = active intent, 13G = passive. Tap a ticker for its ownership screen.' })}</div>`;
  el.querySelectorAll('[data-wt]').forEach(b => b.onclick = () => V.INS(el, null, b.dataset.wt));
  el.querySelectorAll('[data-ws]').forEach(b => b.onclick = () => insMarket(el, W, b.dataset.ws));
}
const FN = {
  MAIN: { d: 'Market monitor', f: V.MAIN, alias: ['TOP', 'HOME'] },
  DES: { d: 'Company overview: quote, chart, SEC profile', f: V.DES, t: true, co: true },
  GP: { d: 'Price chart (any TradingView symbol)', f: V.GP, t: true, alias: ['CHART', 'G'] },
  FA: { d: 'Financial statements (SEC XBRL)', f: V.FA, t: true, co: true },
  CF: { d: 'Company filings (SEC EDGAR)', f: V.CF, t: true, co: true },
  OWN: { d: 'Ownership: 13F holders, insiders, 5% holders, structure', f: V.OWN, t: true, co: true, alias: ['HDS', 'HOLDERS'] },
  INS: { d: 'Insider & 5%+ holder wire, market-wide', f: V.INS, alias: ['INSIDER', 'INSIDERS', 'WIRE', 'FORM4'] },
  SPLC: { d: 'Supply chain: disclosed customers & suppliers', f: V.SPLC, t: true, co: true, alias: ['SUPPLY', 'CUSTOMERS', 'SUPPLIERS'] },
  MACRO: { d: 'US economic statistics (FRED)', f: V.MACRO, alias: ['ECST', 'ECON'] },
  S: { d: 'FRED series detail', f: V.S, t: true, hidden: true },
  YC: { d: 'Treasury yield curve & spreads', f: V.YC, alias: ['GC', 'CURVE', 'UST'] },
  FED: { d: 'FOMC calendar, policy & reference rates', f: V.FED, alias: ['FOMC', 'SOFR'] },
  ECO: { d: 'Economic calendar', f: V.ECO, alias: ['CAL'] },
  AUC: { d: 'Treasury auctions', f: V.AUC, alias: ['AUCTION'] },
  CRDT: { d: 'Credit spreads & financial conditions', f: V.CRDT, alias: ['CREDIT'] },
  GLBR: { d: 'Global rates: ECB, €STR, sovereign 10Ys', f: V.GLBR, alias: ['WIRP', 'GLOBAL', 'ECB'] },
  LIQ: { d: 'Dollar liquidity: Fed, TGA, RRP, debt', f: V.LIQ, alias: ['TGA', 'DEBT'] },
  COT: { d: 'CFTC positioning (Commitments of Traders)', f: V.COT, t: true, alias: ['POS'] },
  CORR: { d: 'Correlation matrix & pairs', f: V.CORR, alias: ['PAIR', 'CORRELATION'] },
  COMP: { d: 'Comparable companies: watchlist, or industry peers of a ticker', f: V.COMP, t: true, opt: true, alias: ['RV', 'COMPS'] },
  IMP: { d: 'Import Investing.com CSV history', f: V.IMP, alias: ['IMPORT', 'CSV'] },
  GLOBE: { d: 'Globe: oil tankers, chokepoints & supply-chain flows', f: V.GLOBE, alias: ['SHIP', 'SHIPS', 'TANKER', 'TANKERS', 'MAP', 'FLOW', 'FLOWS', 'PORT'] },
  FUT: { d: 'Futures contract specs (CME / ICE)', f: V.FUT, alias: ['CT', 'SPECS'] },
  WEI: { d: 'World markets overview (live)', f: V.WEI },
  HEAT: { d: 'S&P 500 heatmap (live)', f: V.HEAT, alias: ['IMAP'] },
  EQS: { d: 'Equity screener (live)', f: V.EQS, alias: ['SCREEN'] },
  FX: { d: 'FX cross rates (live)', f: V.FX, alias: ['FXC'] },
  N: { d: 'News (live)', f: V.N, alias: ['NEWS'] },
  SRC: { d: 'Data sources & pipeline status', f: V.SRC, alias: ['STATUS'] },
  HELP: { d: 'All functions', f: null, alias: ['MENU', '?'] },
  TOUR: { d: 'About this terminal (welcome tour)', f: (el) => { V.MAIN(el); showTour(); }, alias: ['ABOUT', 'INTRO'] },
};
const ALIAS = {}; Object.entries(FN).forEach(([k, v]) => { ALIAS[k] = k; (v.alias || []).forEach(a => ALIAS[a] = k); });

V.HELP = (el) => {
  el.innerHTML = head('MENU', 'Type a command and press GO. Ticker functions accept either order: "AAPL GP" or "GP AAPL". A ticker alone opens DES.')
    + `<div class="grid">${panel('FUNCTIONS', `<div class="fncards">${Object.entries(FN).filter(([, v]) => !v.hidden).map(([k, v]) => `<div class="fncard" data-go="${k}"><b>${k}</b>${esc(v.d)}${v.alias ? ` <span class="muted">(${v.alias.join(', ')})</span>` : ''}</div>`).join('')}</div>`, { cls: 'full' })}
      ${panel('EXAMPLES', `<div class="fncards">${(D.meta?.demo ? ['GLOBE', 'ACME', 'ACME FA', 'ACME OWN', 'ACME SPLC', 'COMP', 'COT', 'CORR', 'LIQ', 'GLBR', 'S CPILFESL', 'IMP'] : ['GLOBE', 'NVDA', 'MSFT FA', 'AAPL OWN', 'F SPLC', 'COMP F', 'INS', 'COT', 'CORR', 'LIQ', 'GLBR', 'GP CME_MINI:ES1!', 'S CPILFESL', 'IMP']).map(c => `<div class="fncard" data-go="${c}"><b>${c}</b></div>`).join('')}</div>`, { cls: 'full' })}
      ${panel('KEYBOARD', `<dl class="kv"><dt>/</dt><dd>focus command line</dd><dt>Esc</dt><dd>back to MAIN</dd><dt>↑ ↓</dt><dd>pick a suggestion</dd></dl>`)}</div>`;
};
FN.HELP.f = V.HELP;

// ------------------------------------------------------------------ routing
function parse(input) {
  const toks = input.toUpperCase().replace(/<GO>/g, ' ').split(/\s+/).filter(t => t && !['US', 'EQUITY', 'GO'].includes(t));
  let fn = null, arg = null;
  toks.forEach(t => { if (!fn && ALIAS[t]) fn = ALIAS[t]; else if (!arg) arg = t; });
  if (!fn && arg) fn = series(arg) ? 'S' : 'DES';
  return { fn: fn || 'MAIN', arg };
}
const hashSafe = s => String(s).toLowerCase().replace(/:/g, '--').replace(/[^a-z0-9-]/g, '');
function toHash(fn, arg) { return '#' + fn.toLowerCase() + (arg ? '-' + hashSafe(arg) : ''); }
function fromHash() {
  const h = location.hash.slice(1); if (!h) return { fn: 'MAIN' };
  const i = h.indexOf('-'), fn = (i < 0 ? h : h.slice(0, i)).toUpperCase(), arg = i < 0 ? null : h.slice(i + 1).replace(/--/g, ':').toUpperCase();
  return { fn: ALIAS[fn] || 'MAIN', arg };
}
function go(input) {
  const { fn, arg } = parse(input);
  if (FN[fn]?.t && arg && fn !== 'S' && fn !== 'COT') state.ticker = arg;
  const h = toHash(fn, FN[fn]?.t ? (arg || (fn === 'S' || fn === 'COT' || FN[fn].opt ? '' : state.ticker)) : null);
  if (location.hash === h) render(); else location.hash = h;
}
function render() {
  const { fn, arg } = fromHash(), view = $('#view');
  charts = [];
  const def = FN[fn] || FN.MAIN;
  const own = fn === 'S' || fn === 'COT' || def.opt; // functions whose argument isn't a ticker, or is optional
  let a = def.t ? (arg || (fn === 'S' ? 'DGS10' : own ? null : state.ticker)) : null;
  if (a && !own && hashSafe(a) === hashSafe(state.ticker)) a = state.ticker; // keep symbols like CME_MINI:ES1! intact
  if (def.t && !own && a) { state.ticker = a; store.set('ticker', a); }
  const fail = e => { view.innerHTML = `<div class="err">Couldn't render ${esc(fn)}: ${esc(e.message)}</div>`; console.error(e); };
  const run = () => { try { const r = def.f(view, a); if (r && r.catch) r.catch(fail); } catch (e) { fail(e); } };
  if (def.co && a && !PREVIEW && !inWatch(a) && !(normT(a) in U.co)) {
    // not a watchlist name: fetch its per-ticker file (and the ticker index, for a useful message if it's unknown)
    view.innerHTML = head(`${fn} ${esc(normT(a))}`) + '<div class="note" style="padding:20px">Loading…</div>';
    const want = location.hash;
    Promise.all([loadCo(a), loadIdx()]).then(() => { if (location.hash === want) run(); });
  } else run();
  document.querySelectorAll('.nav button').forEach(b => b.classList.toggle('on', b.dataset.go === fn || (fn === 'MACRO' && b.dataset.go === 'MACRO')));
  document.title = `${fn}${a ? ' ' + a : ''} · FT Terminal`;
  window.scrollTo(0, 0);
}

// ------------------------------------------------------------------ command line + suggestions
function setupCmd() {
  const input = $('#cmd'), box = $('#suggest'); let sel = -1, items = [];
  const show = () => {
    const q = input.value.trim().toUpperCase();
    if (!q) { box.style.display = 'none'; return; }
    const last = q.split(/\s+/).pop();
    const fns = Object.entries(FN).filter(([k, v]) => !v.hidden && (k.startsWith(last) || (v.alias || []).some(a => a.startsWith(last)))).map(([k, v]) => [k, v.d]);
    const wl = (D.filings?.companies || []).filter(c => c.ticker.startsWith(last) || c.name.toUpperCase().includes(q)).map(c => [c.ticker, c.name]);
    const uni = [];
    if (U.idx && last) {
      const exact = U.idx.get(last); if (exact) uni.push([exact[0], exact[1]]);
      for (const r of U.idx.values()) { if (uni.length >= 8) break; if (r[0] !== last && (r[0].startsWith(last) || (q.length >= 3 && String(r[1]).toUpperCase().includes(q)))) uni.push([r[0], r[1]]); }
    }
    const pre = q.includes(' ') ? q.slice(0, q.lastIndexOf(' ') + 1) : '';
    const withFn = pre && ALIAS[pre.trim()] ? pre : '';
    const tks = [...wl, ...uni.filter(u => !wl.some(w => w[0] === u[0]))].map(([t, n]) => [withFn + t, n]);
    const srs = allSeries().filter(s => s.id.startsWith(last) || s.name.toUpperCase().includes(q)).map(s => ['S ' + s.id, s.name]);
    items = [...fns, ...tks, ...srs].slice(0, 10);
    sel = -1;
    box.innerHTML = items.map(([c, d], i) => `<div data-i="${i}"><b>${esc(c)}</b><span class="muted">${esc(d)}</span></div>`).join('');
    box.style.display = items.length ? 'block' : 'none';
  };
  const pick = i => { input.value = items[i][0]; box.style.display = 'none'; submit(); };
  const submit = () => { const v = input.value.trim(); if (!v) return; go(v); input.value = ''; box.style.display = 'none'; input.blur(); };
  input.addEventListener('input', show);
  input.addEventListener('focus', () => loadIdx().then(() => { if (input.value.trim()) show(); }));
  input.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (!items.length) return; sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length; box.querySelectorAll('div').forEach((d, i) => d.classList.toggle('on', i === sel)); }
    if (e.key === 'Enter' && sel >= 0) { e.preventDefault(); pick(sel); }
    if (e.key === 'Escape') { box.style.display = 'none'; input.blur(); }
  });
  box.addEventListener('mousedown', e => { const d = e.target.closest('[data-i]'); if (d) { e.preventDefault(); pick(+d.dataset.i); } });
  input.addEventListener('blur', () => setTimeout(() => box.style.display = 'none', 150));
  $('#cmdform').addEventListener('submit', e => { e.preventDefault(); submit(); });
  document.addEventListener('keydown', e => {
    if (document.activeElement === input) return;
    if (e.key === '/') { e.preventDefault(); input.focus(); }
    else if (e.key === 'Escape') go('MAIN');
  });
}

function setupClocks() {
  const zones = [['NY', 'America/New_York'], ['CHI', 'America/Chicago'], ['LDN', 'Europe/London'], ['TKY', 'Asia/Tokyo']];
  const tick = () => { $('#clocks').innerHTML = zones.map(([n, z]) => `<span>${n} <b>${new Date().toLocaleTimeString('en-US', { timeZone: z, hour: '2-digit', minute: '2-digit', hour12: false })}</b></span>`).join(''); };
  tick(); setInterval(tick, 20000);
}
function setupStatus() {
  const el = $('#status'), m = D.meta;
  if (m?.demo) el.insertAdjacentHTML('beforebegin', '<span class="pill sep" title="Illustrative numbers for demonstration">SAMPLE DATA</span>');
  if (!m) { el.className = 'status bad'; el.title = 'No pipeline data yet — type SRC'; return; }
  const srcs = Object.values(m.sources || {}), bad = srcs.filter(s => s.ok === false).length;
  const stale = PREVIEW ? false : (Date.now() - new Date(m.updated)) / 864e5 > 4;
  el.className = 'status ' + (bad || stale ? 'warn' : 'ok');
  el.title = `Data ${ago(m.updated)}${bad ? ` · ${bad} feed(s) failing` : ''} — type SRC`;
  el.style.cursor = 'pointer'; el.onclick = () => go('SRC');
}
function setupTape() {
  tv($('#tape'), 'ticker-tape', { symbols: TAPE.map(([proName, title]) => ({ proName, title })), showSymbolLogo: false, displayMode: 'adaptive' });
  if (PREVIEW) $('#tape').innerHTML = '';
}

document.addEventListener('click', e => {
  const a = e.target.closest('[data-go]'); if (!a) return;
  e.preventDefault(); go(a.dataset.go);
});
let rt; window.addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(() => charts.forEach(c => c.redraw ? c.redraw() : drawChart(c.el, c.opts)), 200); });
window.addEventListener('hashchange', render);

(async () => {
  setupCmd(); setupClocks();
  $('#view').innerHTML = '<div class="note" style="padding:20px">Loading…</div>';
  await loadData();
  setupStatus(); setupTape();
  if (D.meta?.demo && !(D.filings?.companies || []).some(c => c.ticker === state.ticker)) state.ticker = demoTicker();
  render();
  let seen = store.get('toured', false); try { seen = seen || sessionStorage.getItem('ft.toured') === '1'; } catch { /* no storage */ }
  if (!seen && (!location.hash || location.hash === '#main')) showTour();
})();
})();
