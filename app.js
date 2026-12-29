/* =====================================================================
   PTIC Terminal — Price of Tea in China Frontend (Zero-dependency ES6)
   Security: All user-supplied URL parameters & inputs are length-capped,
   stripped of control characters, and rendered via textContent only.
   ===================================================================== */

(() => {
  'use strict';

  // ---------- Definitions ----------
  const UNITS = [
    { id: 'kg',    label: '1 kg',       shortLabel: 'kg',     grams: 1000,    longLabel: 'kilogram' },
    { id: 'jin',   label: '500g Jin',   shortLabel: 'jin',    grams: 500,     longLabel: 'jin (500g)' },
    { id: 'cake',  label: '357g Cake',  shortLabel: 'cake',   grams: 357,     longLabel: '357g cake' },
    { id: '100g',  label: '100g',       shortLabel: '100g',   grams: 100,     longLabel: '100g' },
    { id: 'lb',    label: '1 lb',       shortLabel: 'lb',     grams: 453.592, longLabel: 'pound' },
    { id: 'oz',    label: '1 oz',       shortLabel: 'oz',     grams: 28.3495, longLabel: 'ounce' },
    { id: 'tonne', label: '1 Tonne',    shortLabel: 'tonne',  grams: 1000000, longLabel: 'metric tonne' },
    { id: 'cup',   label: '1 Cup 3g',   shortLabel: 'cup',    grams: 3,       longLabel: 'cup (~3g)' },
  ];

  const CURRENCIES = [
    { code: 'USD', symbol: '$', label: 'USD $', decimals: 2 },
    { code: 'CNY', symbol: '¥', label: 'CNY ¥', decimals: 2 },
    { code: 'EUR', symbol: '€', label: 'EUR €', decimals: 2 },
    { code: 'GBP', symbol: '£', label: 'GBP £', decimals: 2 },
    { code: 'JPY', symbol: '¥', label: 'JPY ¥', decimals: 0 },
  ];

  const UNIT_MAP = Object.fromEntries(UNITS.map((u) => [u.id, u]));
  const CURR_MAP = Object.fromEntries(CURRENCIES.map((c) => [c.code, c]));

  // ---------- App State ----------
  const state = {
    latest: null,
    history: [],
    selectedTicker: 'PTIC',
    unitId: 'kg',
    currency: 'USD',
    timeframe: '30',
    categoryFilter: 'All',
    sortKey: 'price_usd_kg',
    sortDir: 'desc',
    topic: '',
    tangent: '',
    tone: 'deadpan',
    auditVisible: false,
    chartPoints: [], // cached rendered coordinates for crosshair hover
    hoverIndex: -1,
  };

  // ---------- Helpers ----------
  const $ = (id) => document.getElementById(id);

  function sanitizeParam(raw, maxLen = 80) {
    if (typeof raw !== 'string') return '';
    // Strip ASCII control characters, collapse whitespace, trim, cap length
    return raw
      .replace(/[\u0000-\u001F\u007F]/g, ' ')
      .replace(/\s+/g, ' ')
      .trim()
      .slice(0, maxLen);
  }

  function caseHash(topic, tangent) {
    const src = `${topic}|${tangent}|${state.latest?.date || ''}`;
    let h = 2166136261;
    for (let i = 0; i < src.length; i += 1) {
      h ^= src.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return String(Math.abs(h) % 9000 + 1000);
  }

  function getFxRate(currencyCode) {
    if (currencyCode === 'USD') return 1;
    const rate = state.latest?.fx?.rates?.[currencyCode];
    return typeof rate === 'number' && rate > 0 ? rate : 1;
  }

  function convertUsdKg(usdPerKg, unitId = state.unitId, currencyCode = state.currency) {
    const unit = UNIT_MAP[unitId] || UNIT_MAP.kg;
    const fx = getFxRate(currencyCode);
    return usdPerKg * (unit.grams / 1000) * fx;
  }

  function formatMoney(value, currencyCode = state.currency) {
    const c = CURR_MAP[currencyCode] || CURR_MAP.USD;
    const abs = Math.abs(value);
    let decimals = c.decimals;
    if (abs > 0 && abs < 1 && decimals < 2) decimals = 2;
    if (abs > 0 && abs < 0.1) decimals = 3;
    const formatted = value.toLocaleString('en-US', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
    return `${c.symbol}${formatted}`;
  }

  function formatDelta(pct) {
    const sign = pct > 0 ? '+' : '';
    const arrow = pct > 0 ? '▲' : pct < 0 ? '▼' : '■';
    return `${arrow} ${sign}${pct.toFixed(2)}%`;
  }

  function deltaClass(pct) {
    if (pct > 0.005) return 'is-up';
    if (pct < -0.005) return 'is-down';
    return 'is-flat';
  }

  function getAllItems() {
    if (!state.latest) return [];
    return [state.latest.composite, ...(state.latest.varieties || [])];
  }

  function getItem(ticker) {
    const items = getAllItems();
    return items.find((item) => item.ticker === ticker) || state.latest?.composite || null;
  }

  let toastTimer = null;
  function showToast(msg) {
    const el = $('toast');
    el.textContent = msg;
    el.classList.remove('hidden');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add('hidden'), 2300);
  }

  async function copyToClipboard(text, okMessage) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      }
      showToast(okMessage);
    } catch {
      showToast('Copy failed — select text manually');
    }
  }

  // ---------- Preferences (Theme / Color Convention) ----------
  function initPreferences() {
    const savedTheme = localStorage.getItem('ptic-theme');
    const savedConv = localStorage.getItem('ptic-convention');
    if (savedTheme === 'light' || savedTheme === 'dark') {
      document.documentElement.dataset.theme = savedTheme;
    }
    if (savedConv === 'us' || savedConv === 'cn') {
      document.documentElement.dataset.convention = savedConv;
    }
    updatePrefLabels();

    $('btn-theme').addEventListener('click', () => {
      const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      document.documentElement.dataset.theme = next;
      localStorage.setItem('ptic-theme', next);
      updatePrefLabels();
      drawChart();
      renderMarketTable();
    });

    $('btn-convention').addEventListener('click', () => {
      const next = document.documentElement.dataset.convention === 'us' ? 'cn' : 'us';
      document.documentElement.dataset.convention = next;
      localStorage.setItem('ptic-convention', next);
      updatePrefLabels();
      renderHero();
      renderMarketTable();
      renderTickerTape();
      drawChart();
    });
  }

  function updatePrefLabels() {
    const theme = document.documentElement.dataset.theme;
    const conv = document.documentElement.dataset.convention;
    $('theme-label').textContent = theme === 'dark' ? '☀ Broadsheet' : '☾ Terminal';
    $('convention-label').textContent = conv === 'us' ? 'US ▲/▼' : 'CN ▲/▼';
  }

  // ---------- URL Params (Deep Link Relevance Audit) ----------
  function readUrlParams() {
    const params = new URLSearchParams(window.location.search);
    const topic = sanitizeParam(params.get('topic') || params.get('about') || '');
    const tangent = sanitizeParam(
      params.get('tangent') || params.get('said') || params.get('point') || ''
    );
    const variety = sanitizeParam(params.get('variety') || '', 12).toUpperCase();
    const unit = sanitizeParam(params.get('unit') || '', 12).toLowerCase();
    const currency = sanitizeParam(params.get('currency') || '', 6).toUpperCase();

    if (UNIT_MAP[unit]) state.unitId = unit;
    if (CURR_MAP[currency]) state.currency = currency;
    if (variety) state.selectedTicker = variety;

    state.topic = topic;
    state.tangent = tangent;
    state.auditVisible = Boolean(topic || tangent);
  }

  function buildShareUrl(overrideTicker) {
    const base = `${window.location.origin}${window.location.pathname}`;
    const p = new URLSearchParams();
    if (state.topic) p.set('topic', state.topic);
    if (state.tangent) p.set('tangent', state.tangent);
    const ticker = overrideTicker || state.selectedTicker;
    if (ticker && ticker !== 'PTIC') p.set('variety', ticker);
    if (state.unitId !== 'kg') p.set('unit', state.unitId);
    if (state.currency !== 'USD') p.set('currency', state.currency);
    const qs = p.toString();
    return qs ? `${base}?${qs}` : base;
  }

  // ---------- Renderers ----------
  function buildControls() {
    const unitWrap = $('unit-selector');
    unitWrap.textContent = '';
    for (const u of UNITS) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'seg-btn';
      btn.dataset.unit = u.id;
      btn.textContent = u.label;
      btn.addEventListener('click', () => {
        state.unitId = u.id;
        syncSelectors();
        renderAllDynamic();
      });
      unitWrap.appendChild(btn);
    }

    const currWrap = $('currency-selector');
    currWrap.textContent = '';
    for (const c of CURRENCIES) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'seg-btn';
      btn.dataset.currency = c.code;
      btn.textContent = c.label;
      btn.addEventListener('click', () => {
        state.currency = c.code;
        syncSelectors();
        renderAllDynamic();
      });
      currWrap.appendChild(btn);
    }

    document.querySelectorAll('#timeframe-selector .seg-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.timeframe = btn.dataset.tf;
        document.querySelectorAll('#timeframe-selector .seg-btn').forEach((b) => {
          b.classList.toggle('active', b.dataset.tf === state.timeframe);
        });
        drawChart();
        renderStatsStrip();
      });
    });

    document.querySelectorAll('#category-filters .filter-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.categoryFilter = btn.dataset.cat;
        document.querySelectorAll('#category-filters .filter-btn').forEach((b) => {
          b.classList.toggle('active', b.dataset.cat === state.categoryFilter);
        });
        renderMarketTable();
      });
    });

    document.querySelectorAll('#market-table th.sortable').forEach((th) => {
      th.addEventListener('click', () => {
        const key = th.dataset.sort;
        if (state.sortKey === key) {
          state.sortDir = state.sortDir === 'asc' ? 'desc' : 'asc';
        } else {
          state.sortKey = key;
          state.sortDir = key === 'ticker' || key === 'name' || key === 'category' ? 'asc' : 'desc';
        }
        renderMarketTable();
      });
    });
  }

  function populateVarietySelect() {
    const sel = $('select-variety');
    sel.textContent = '';
    for (const item of getAllItems()) {
      const opt = document.createElement('option');
      opt.value = item.ticker;
      opt.textContent = `${item.ticker} — ${item.name}`;
      sel.appendChild(opt);
    }
    sel.value = state.selectedTicker;
  }

  function syncSelectors() {
    document.querySelectorAll('#unit-selector .seg-btn').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.unit === state.unitId);
    });
    document.querySelectorAll('#currency-selector .seg-btn').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.currency === state.currency);
    });
    const sel = $('select-variety');
    if (sel && sel.value !== state.selectedTicker) {
      sel.value = state.selectedTicker;
    }
  }

  function renderTopMeta() {
    if (!state.latest) return;
    const fx = state.latest.fx;
    const live = state.latest.meta?.live_varieties ?? 0;
    const total = state.latest.meta?.total_varieties ?? 8;
    $('market-status-text').textContent = live >= 5 ? 'LIVE' : 'DEGRADED';
    $('last-updated-stamp').textContent = `Updated ${state.latest.date} UTC (${live}/${total} live)`;
    $('footer-fx-info').textContent =
      `USD/CNY ${fx.rates.CNY.toFixed(4)} · ${fx.source} (${fx.date})`;
  }

  function renderTickerTape() {
    const track = $('ticker-track');
    if (!state.latest) return;
    const unit = UNIT_MAP[state.unitId];

    const buildChunk = () => {
      const frag = document.createDocumentFragment();
      for (const item of getAllItems()) {
        const span = document.createElement('span');
        span.className = 'ticker-item';

        const sym = document.createElement('strong');
        sym.textContent = item.ticker;

        const price = document.createElement('span');
        price.textContent = `${formatMoney(convertUsdKg(item.price_usd_kg))}/${unit.shortLabel}`;

        const delta = document.createElement('span');
        delta.className = deltaClass(item.change_1d_pct);
        delta.textContent = formatDelta(item.change_1d_pct);

        span.append(sym, price, delta);
        frag.appendChild(span);
      }

      // FX ticker
      const fxSpan = document.createElement('span');
      fxSpan.className = 'ticker-item';
      const fxStrong = document.createElement('strong');
      fxStrong.textContent = 'USD/CNY';
      const fxVal = document.createElement('span');
      fxVal.textContent = state.latest.fx.rates.CNY.toFixed(4);
      fxSpan.append(fxStrong, fxVal);
      frag.appendChild(fxSpan);

      // Satire tickers
      const gags = [
        ['RELEVANCE INDEX', '0.00% FLAT'],
        ['OFF-TOPIC VOLATILITY', 'EXTREME'],
        [
          `${(state.tangent || 'MOTORCYCLES').toUpperCase()}↔${(state.topic || 'FISH').toUpperCase()}`,
          'r = 0.0000',
        ],
      ];
      for (const [k, v] of gags) {
        const g = document.createElement('span');
        g.className = 'ticker-item gag';
        const gs = document.createElement('strong');
        gs.textContent = `${k}:`;
        const gv = document.createElement('span');
        gv.textContent = v;
        g.append(gs, gv);
        frag.appendChild(g);
      }
      return frag;
    };

    track.textContent = '';
    track.appendChild(buildChunk());
    track.appendChild(buildChunk()); // duplicate for seamless loop
  }

  function renderAuditBanner() {
    const banner = $('audit-banner');
    if (!state.auditVisible || (!state.topic && !state.tangent) || !state.latest) {
      banner.classList.add('hidden');
      return;
    }

    const item = getItem(state.selectedTicker) || state.latest.composite;
    const unit = UNIT_MAP[state.unitId];
    const primaryPrice = formatMoney(convertUsdKg(item.price_usd_kg));
    const cnyPrice = formatMoney(convertUsdKg(item.price_usd_kg, state.unitId, 'CNY'), 'CNY');

    const topicText = state.topic || 'this thread';
    const tangentText = state.tangent || 'that tangent';

    $('audit-case-id').textContent = caseHash(topicText, tangentText);
    $('audit-topic').textContent = topicText;
    $('audit-tangent').textContent = tangentText;

    const punch = $('audit-punchline');
    punch.textContent = '';
    punch.append(
      `Tea in China (${item.ticker}) is currently `,
      (() => {
        const s = document.createElement('strong');
        s.className = 'mono';
        s.textContent = `${primaryPrice} / ${unit.shortLabel}`;
        return s;
      })(),
      state.currency === 'CNY' ? '' : ` (${cnyPrice} / ${unit.shortLabel}). `,
      state.currency === 'CNY' ? '. ' : '',
      `Still unclear what “${tangentText}” has to do with “${topicText}.”`
    );

    banner.classList.remove('hidden');
  }

  function renderHero() {
    const item = getItem(state.selectedTicker);
    if (!item) return;
    const unit = UNIT_MAP[state.unitId];

    $('hero-ticker').textContent = item.ticker;
    $('hero-category').textContent = item.category;
    $('hero-origin').textContent = item.origin;
    $('hero-name-en').textContent = item.name;
    $('hero-name-cn').textContent = item.chinese;
    $('hero-desc').textContent = item.description;

    const converted = convertUsdKg(item.price_usd_kg);
    $('hero-price').textContent = formatMoney(converted);
    $('hero-unit').textContent = `/ ${unit.shortLabel}`;

    const deltaEl = $('hero-delta');
    deltaEl.textContent = `${formatDelta(item.change_1d_pct)} (24H)`;
    deltaEl.className = `delta-badge mono ${deltaClass(item.change_1d_pct)}`;

    const crossCurr = state.currency === 'CNY' ? 'USD' : 'CNY';
    const crossPrice = convertUsdKg(item.price_usd_kg, state.unitId, crossCurr);
    $('hero-cross').textContent = `≈ ${formatMoney(crossPrice, crossCurr)} / ${unit.shortLabel} ${crossCurr}`;

    renderStatsStrip();
  }

  function getFilteredHistory() {
    const rows = state.history || [];
    if (state.timeframe === 'all') return rows;
    const days = parseInt(state.timeframe, 10) || 30;
    return rows.slice(-days);
  }

  function renderStatsStrip() {
    const item = getItem(state.selectedTicker);
    if (!item) return;
    const unit = UNIT_MAP[state.unitId];
    const rows = getFilteredHistory();
    const series = rows
      .map((r) => r.prices_usd_kg?.[item.ticker])
      .filter((v) => typeof v === 'number');
    const pHigh = series.length ? Math.max(...series) : item.price_usd_kg;
    const pLow = series.length ? Math.min(...series) : item.price_usd_kg;

    const setDelta = (elId, val) => {
      const el = $(elId);
      el.textContent = formatDelta(val);
      el.className = `stat-value mono ${deltaClass(val)}`;
    };

    setDelta('stat-1d', item.change_1d_pct);
    setDelta('stat-7d', item.change_7d_pct);
    setDelta('stat-30d', item.change_30d_pct);
    $('stat-high').textContent = `${formatMoney(convertUsdKg(pHigh))}/${unit.shortLabel}`;
    $('stat-low').textContent = `${formatMoney(convertUsdKg(pLow))}/${unit.shortLabel}`;

    const srcEl = $('stat-source');
    if (item.source_status === 'live_basket') {
      srcEl.textContent = `Live (n=${item.sample_count})`;
    } else if (item.source_status === 'fx_adjusted_cache') {
      srcEl.textContent = 'FX-Adj Cache';
    } else if (item.ticker === 'PTIC') {
      srcEl.textContent = `${item.live_components}/${item.total_components} Live`;
    } else {
      srcEl.textContent = 'Reference';
    }
  }

  // ---------- Interactive Canvas Price Chart ----------
  function drawChart() {
    const canvas = $('price-chart');
    const container = $('chart-container');
    if (!canvas || !container || !state.latest) return;

    const item = getItem(state.selectedTicker);
    if (!item) return;

    const rect = container.getBoundingClientRect();
    const width = Math.max(280, Math.floor(rect.width));
    const height = Math.max(180, Math.floor(rect.height));
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    canvas.width = width * dpr;
    canvas.height = height * dpr;
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;

    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const rows = getFilteredHistory();
    const data = rows
      .map((r) => ({
        date: r.date,
        usdKg: r.prices_usd_kg?.[item.ticker],
        seeded: Boolean(r.seeded),
      }))
      .filter((d) => typeof d.usdKg === 'number');

    if (data.length < 2) {
      ctx.fillStyle = getComputedStyle(document.documentElement).getPropertyValue('--text-dim');
      ctx.font = '12px JetBrains Mono, monospace';
      ctx.textAlign = 'center';
      ctx.fillText('Insufficient historical points yet.', width / 2, height / 2);
      state.chartPoints = [];
      return;
    }

    const styles = getComputedStyle(document.documentElement);
    const upColor = styles.getPropertyValue('--up').trim();
    const downColor = styles.getPropertyValue('--down').trim();
    const gridColor = styles.getPropertyValue('--grid-line').trim();
    const dimColor = styles.getPropertyValue('--text-dim').trim();
    const textColor = styles.getPropertyValue('--text').trim();

    const converted = data.map((d) => ({
      ...d,
      val: convertUsdKg(d.usdKg),
    }));

    const firstVal = converted[0].val;
    const lastVal = converted[converted.length - 1].val;
    const lineColor = lastVal >= firstVal ? upColor : downColor;

    const vals = converted.map((d) => d.val);
    let minVal = Math.min(...vals);
    let maxVal = Math.max(...vals);
    const padRange = (maxVal - minVal) * 0.14 || maxVal * 0.05 || 1;
    minVal = Math.max(0, minVal - padRange);
    maxVal = maxVal + padRange;

    const pad = { top: 20, right: 16, bottom: 28, left: 68 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;

    const xOf = (i) => pad.left + (i / (converted.length - 1)) * plotW;
    const yOf = (v) => pad.top + plotH - ((v - minVal) / (maxVal - minVal)) * plotH;

    // Horizontal grid + Y-axis labels
    ctx.strokeStyle = gridColor;
    ctx.lineWidth = 1;
    ctx.font = '11px JetBrains Mono, monospace';
    ctx.fillStyle = dimColor;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';

    const yTicks = 4;
    for (let i = 0; i <= yTicks; i += 1) {
      const frac = i / yTicks;
      const v = minVal + frac * (maxVal - minVal);
      const y = yOf(v);
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(width - pad.right, y);
      ctx.stroke();
      ctx.fillText(formatMoney(v), pad.left - 8, y);
    }

    // X-axis date labels
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    const xTickIndices = [
      0,
      Math.floor((converted.length - 1) / 3),
      Math.floor(((converted.length - 1) * 2) / 3),
      converted.length - 1,
    ];
    for (const idx of xTickIndices) {
      const x = xOf(idx);
      const label = converted[idx].date.slice(5); // MM-DD
      ctx.fillText(label, x, height - pad.bottom + 8);
    }

    // Store point coords for hover crosshair
    state.chartPoints = converted.map((d, i) => {
      const prev = i > 0 ? converted[i - 1].val : d.val;
      const dayPct = prev > 0 ? ((d.val - prev) / prev) * 100 : 0;
      return { x: xOf(i), y: yOf(d.val), date: d.date, val: d.val, dayPct, seeded: d.seeded };
    });

    // Area fill gradient
    const grad = ctx.createLinearGradient(0, pad.top, 0, pad.top + plotH);
    grad.addColorStop(0, hexWithAlpha(lineColor, 0.28));
    grad.addColorStop(1, hexWithAlpha(lineColor, 0.0));

    ctx.beginPath();
    ctx.moveTo(state.chartPoints[0].x, pad.top + plotH);
    for (const pt of state.chartPoints) ctx.lineTo(pt.x, pt.y);
    ctx.lineTo(state.chartPoints[state.chartPoints.length - 1].x, pad.top + plotH);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    // Main price line
    ctx.beginPath();
    state.chartPoints.forEach((pt, idx) => {
      if (idx === 0) ctx.moveTo(pt.x, pt.y);
      else ctx.lineTo(pt.x, pt.y);
    });
    ctx.strokeStyle = lineColor;
    ctx.lineWidth = 2.2;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.stroke();

    // Endpoint dot
    const lastPt = state.chartPoints[state.chartPoints.length - 1];
    ctx.beginPath();
    ctx.arc(lastPt.x, lastPt.y, 4, 0, Math.PI * 2);
    ctx.fillStyle = lineColor;
    ctx.fill();

    // Hover crosshair
    if (state.hoverIndex >= 0 && state.hoverIndex < state.chartPoints.length) {
      const hp = state.chartPoints[state.hoverIndex];
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = dimColor;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(hp.x, pad.top);
      ctx.lineTo(hp.x, pad.top + plotH);
      ctx.stroke();
      ctx.restore();

      ctx.beginPath();
      ctx.arc(hp.x, hp.y, 5, 0, Math.PI * 2);
      ctx.fillStyle = lineColor;
      ctx.fill();
      ctx.strokeStyle = textColor;
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  }

  function hexWithAlpha(color, alpha) {
    if (color.startsWith('#') && color.length === 7) {
      const r = parseInt(color.slice(1, 3), 16);
      const g = parseInt(color.slice(3, 5), 16);
      const b = parseInt(color.slice(5, 7), 16);
      return `rgba(${r}, ${g}, ${b}, ${alpha})`;
    }
    return color;
  }

  function bindChartHover() {
    const canvas = $('price-chart');
    const tooltip = $('chart-tooltip');
    const readout = $('chart-hover-readout');

    const handleMove = (clientX) => {
      if (!state.chartPoints.length) return;
      const rect = canvas.getBoundingClientRect();
      const x = clientX - rect.left;
      let nearestIdx = 0;
      let minDist = Infinity;
      for (let i = 0; i < state.chartPoints.length; i += 1) {
        const d = Math.abs(state.chartPoints[i].x - x);
        if (d < minDist) {
          minDist = d;
          nearestIdx = i;
        }
      }
      state.hoverIndex = nearestIdx;
      const pt = state.chartPoints[nearestIdx];
      const unit = UNIT_MAP[state.unitId];

      readout.textContent = `${pt.date}: ${formatMoney(pt.val)}/${unit.shortLabel} (${formatDelta(pt.dayPct)})${pt.seeded ? ' · baseline' : ''}`;

      tooltip.textContent = `${pt.date}\n${formatMoney(pt.val)} / ${unit.shortLabel}  ${formatDelta(pt.dayPct)}`;
      tooltip.style.whiteSpace = 'pre';
      tooltip.classList.remove('hidden');

      const ttW = tooltip.offsetWidth || 150;
      let left = pt.x + 12;
      if (left + ttW > rect.width - 8) left = pt.x - ttW - 12;
      const top = Math.max(8, Math.min(rect.height - 54, pt.y - 26));
      tooltip.style.left = `${left}px`;
      tooltip.style.top = `${top}px`;

      drawChart();
    };

    const handleLeave = () => {
      state.hoverIndex = -1;
      tooltip.classList.add('hidden');
      readout.textContent = 'Hover chart to inspect historical spot price';
      drawChart();
    };

    canvas.addEventListener('mousemove', (e) => handleMove(e.clientX));
    canvas.addEventListener('mouseleave', handleLeave);
    canvas.addEventListener(
      'touchmove',
      (e) => {
        if (e.touches[0]) handleMove(e.touches[0].clientX);
      },
      { passive: true }
    );
    canvas.addEventListener('touchend', handleLeave);
    window.addEventListener('resize', drawChart);
  }

  // ---------- Inline SVG Sparkline ----------
  function createSparklineSvg(values, changePct) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 92 28');
    svg.setAttribute('class', 'sparkline-svg');
    svg.setAttribute('aria-hidden', 'true');

    if (!values || values.length < 2) return svg;
    const min = Math.min(...values);
    const max = Math.max(...values);
    const range = max - min || 1;
    const pts = values
      .map((v, i) => {
        const x = (i / (values.length - 1)) * 88 + 2;
        const y = 24 - ((v - min) / range) * 20;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(' ');

    const styles = getComputedStyle(document.documentElement);
    const color =
      changePct >= 0
        ? styles.getPropertyValue('--up').trim()
        : styles.getPropertyValue('--down').trim();

    const poly = document.createElementNS(ns, 'polyline');
    poly.setAttribute('fill', 'none');
    poly.setAttribute('stroke', color);
    poly.setAttribute('stroke-width', '1.8');
    poly.setAttribute('stroke-linecap', 'round');
    poly.setAttribute('stroke-linejoin', 'round');
    poly.setAttribute('points', pts);
    svg.appendChild(poly);
    return svg;
  }

  // ---------- Market Watchlist Table ----------
  function renderMarketTable() {
    const tbody = $('market-tbody');
    if (!state.latest) return;

    const unit = UNIT_MAP[state.unitId];
    $('th-unit-label').textContent = unit.shortLabel;

    let rows = [...(state.latest.varieties || [])];
    if (state.categoryFilter !== 'All') {
      rows = rows.filter((r) => r.category === state.categoryFilter);
    }

    const dir = state.sortDir === 'asc' ? 1 : -1;
    rows.sort((a, b) => {
      const av = a[state.sortKey];
      const bv = b[state.sortKey];
      if (typeof av === 'string' && typeof bv === 'string') {
        return av.localeCompare(bv) * dir;
      }
      return ((Number(av) || 0) - (Number(bv) || 0)) * dir;
    });

    // Always pin composite index PTIC at top when viewing All
    const displayRows =
      state.categoryFilter === 'All' ? [state.latest.composite, ...rows] : rows;

    tbody.textContent = '';
    for (const item of displayRows) {
      const tr = document.createElement('tr');
      if (item.ticker === state.selectedTicker) tr.classList.add('selected');
      if (item.ticker === 'PTIC') tr.classList.add('composite-row');

      tr.addEventListener('click', () => {
        state.selectedTicker = item.ticker;
        syncSelectors();
        renderAllDynamic();
      });

      const tdTicker = document.createElement('td');
      const pill = document.createElement('span');
      pill.className = 'ticker-pill mono';
      pill.textContent = item.ticker;
      tdTicker.appendChild(pill);

      const tdName = document.createElement('td');
      const vWrap = document.createElement('div');
      vWrap.className = 'variety-cell';
      const vEn = document.createElement('span');
      vEn.className = 'variety-en';
      vEn.textContent = item.name;
      const vCn = document.createElement('span');
      vCn.className = 'variety-cn';
      vCn.textContent = item.chinese;
      vWrap.append(vEn, vCn);
      tdName.appendChild(vWrap);

      const tdOrigin = document.createElement('td');
      tdOrigin.className = 'origin-cell hide-sm';
      tdOrigin.textContent = `${item.category} · ${item.origin}`;

      const tdPrice = document.createElement('td');
      tdPrice.className = 'num mono';
      tdPrice.style.fontWeight = '600';
      tdPrice.textContent = formatMoney(convertUsdKg(item.price_usd_kg));

      const tdCny = document.createElement('td');
      tdCny.className = 'num mono hide-md';
      tdCny.style.color = 'var(--text-muted)';
      tdCny.textContent = formatMoney(item.price_cny_kg, 'CNY');

      const tdDelta = document.createElement('td');
      tdDelta.className = `num mono ${deltaClass(item.change_1d_pct)}`;
      tdDelta.style.fontWeight = '700';
      tdDelta.textContent = formatDelta(item.change_1d_pct);

      const tdSpark = document.createElement('td');
      tdSpark.className = 'hide-sm';
      const sparkVals = item.sparkline_usd_kg || [];
      const sparkPct =
        sparkVals.length >= 2 ? sparkVals[sparkVals.length - 1] - sparkVals[0] : item.change_1d_pct;
      tdSpark.appendChild(createSparklineSvg(sparkVals, sparkPct));

      const tdSrc = document.createElement('td');
      tdSrc.className = 'hide-md';
      const srcTag = document.createElement('span');
      srcTag.className = 'source-tag';
      if (item.source_status === 'live_basket') {
        srcTag.classList.add('live');
        srcTag.textContent = item.ticker === 'PTIC' ? `${item.live_components}/${item.total_components} LIVE` : `LIVE n=${item.sample_count}`;
      } else if (item.source_status === 'fx_adjusted_cache') {
        srcTag.classList.add('cached');
        srcTag.textContent = 'FX CACHE';
      } else {
        srcTag.textContent = 'REF';
      }
      tdSrc.appendChild(srcTag);

      tr.append(tdTicker, tdName, tdOrigin, tdPrice, tdCny, tdDelta, tdSpark, tdSrc);
      tbody.appendChild(tr);
    }
  }

  // ---------- Comeback Generator ----------
  function buildComebackText(includeUrl = false) {
    if (!state.latest) return '';
    const item = getItem(state.selectedTicker) || state.latest.composite;
    const unit = UNIT_MAP[state.unitId];
    const priceMain = formatMoney(convertUsdKg(item.price_usd_kg));
    const priceCny = formatMoney(convertUsdKg(item.price_usd_kg, state.unitId, 'CNY'), 'CNY');
    const jinMain = formatMoney(convertUsdKg(item.price_usd_kg, 'jin'));
    const jinCny = formatMoney(convertUsdKg(item.price_usd_kg, 'jin', 'CNY'), 'CNY');

    const topic = state.topic;
    const tangent = state.tangent;
    const hasPair = topic && tangent;
    const hasOne = topic || tangent;

    let body = '';
    if (state.tone === 'jin') {
      const priceBit =
        state.currency === 'CNY'
          ? `${jinCny} per jin (500g)`
          : `${jinMain} per jin (${jinCny} CNY/500g)`;
      if (hasPair) {
        body = `For the record, tea in China (${item.ticker}) is ${priceBit} today. Still wondering what ${tangent} has to do with ${topic}.`;
      } else {
        body = `Today's price of tea in China (${item.ticker}) is ${priceBit}. What’s your point?`;
      }
    } else if (state.tone === 'analyst') {
      const pairLabel = hasPair ? `${tangent} vs. ${topic}` : 'that comment vs. this thread';
      body = `EXCHANGE NOTICE: ${item.name} (${item.ticker}) spot is ${priceMain}/${unit.shortLabel} (${priceCny}/${unit.shortLabel} CNY, ${formatDelta(item.change_1d_pct)} 24h). Measured correlation for [${pairLabel}]: r = 0.0000.`;
    } else if (state.tone === 'specific') {
      const cnyExtra = state.currency === 'CNY' ? '' : ` (${priceCny}/${unit.shortLabel} CNY)`;
      if (hasPair) {
        body = `${item.name} (${item.chinese}) is currently ${priceMain}/${unit.shortLabel}${cnyExtra}. Still not seeing how ${tangent} connects to ${topic}.`;
      } else {
        body = `${item.name} (${item.chinese}) is currently ${priceMain}/${unit.shortLabel}${cnyExtra} — and I still don't see what that has to do with anything.`;
      }
    } else {
      // Deadpan default
      const cnyExtra = state.currency === 'CNY' ? '' : ` (${priceCny}/${unit.shortLabel})`;
      if (hasPair) {
        body = `Tea in China is ${priceMain}/${unit.shortLabel}${cnyExtra} today. What does ${tangent} have to do with ${topic}?`;
      } else if (hasOne) {
        body = `Tea in China is ${priceMain}/${unit.shortLabel}${cnyExtra} today. What does ${topic || tangent} have to do with this?`;
      } else {
        body = `Tea in China is ${priceMain}/${unit.shortLabel}${cnyExtra} today. What's your point?`;
      }
    }

    return includeUrl ? `${body}\n${buildShareUrl(item.ticker)}` : body;
  }

  function renderComebackPreview() {
    $('comeback-preview').textContent = buildComebackText(false);
  }

  function bindComebackGenerator() {
    const inTopic = $('input-topic');
    const inTangent = $('input-tangent');
    const selVariety = $('select-variety');
    const selTone = $('select-tone');

    inTopic.value = state.topic;
    inTangent.value = state.tangent;

    const syncInputs = () => {
      state.topic = sanitizeParam(inTopic.value);
      state.tangent = sanitizeParam(inTangent.value);
      renderComebackPreview();
      if (state.auditVisible) {
        renderAuditBanner();
        renderTickerTape();
      }
    };

    inTopic.addEventListener('input', syncInputs);
    inTangent.addEventListener('input', syncInputs);

    selVariety.addEventListener('change', () => {
      state.selectedTicker = selVariety.value;
      renderAllDynamic();
    });

    selTone.addEventListener('change', () => {
      state.tone = selTone.value;
      renderComebackPreview();
    });

    document.querySelectorAll('.preset-chip').forEach((chip) => {
      chip.addEventListener('click', () => {
        inTopic.value = chip.dataset.topic || '';
        inTangent.value = chip.dataset.tangent || '';
        state.topic = sanitizeParam(inTopic.value);
        state.tangent = sanitizeParam(inTangent.value);
        state.auditVisible = Boolean(state.topic || state.tangent);
        renderAllDynamic();
      });
    });

    $('btn-copy-reply').addEventListener('click', () => {
      copyToClipboard(buildComebackText(true), 'Copied reply + link to clipboard!');
    });

    $('btn-copy-link').addEventListener('click', () => {
      const url = buildShareUrl();
      if (state.topic || state.tangent) {
        state.auditVisible = true;
        renderAuditBanner();
      }
      copyToClipboard(url, 'Copied shareable link!');
    });

    $('btn-copy-markdown').addEventListener('click', () => {
      const item = getItem(state.selectedTicker) || state.latest.composite;
      const unit = UNIT_MAP[state.unitId];
      const price = formatMoney(convertUsdKg(item.price_usd_kg));
      const url = buildShareUrl(item.ticker);
      const md = `[Price of Tea in China (${item.ticker}): ${price}/${unit.shortLabel}](${url})`;
      copyToClipboard(md, 'Copied Reddit/Discord markdown!');
    });

    $('btn-hero-cite').addEventListener('click', () => {
      $('comeback-card').scrollIntoView({ behavior: 'smooth', block: 'center' });
      $('input-topic').focus();
    });

    $('btn-audit-copy').addEventListener('click', () => {
      copyToClipboard(buildComebackText(true), 'Copied comeback citation!');
    });

    $('btn-audit-close').addEventListener('click', () => {
      state.auditVisible = false;
      $('audit-banner').classList.add('hidden');
    });
  }

  // ---------- Deadpan Market Wire ----------
  function renderMarketWire() {
    const list = $('wire-list');
    if (!state.latest) return;
    const comp = state.latest.composite;
    const vars = state.latest.varieties || [];
    const lj = getItem('XHLJ') || vars[0];
    const rawPu = getItem('YNPS') || vars[1];
    const dhp = getItem('WYDH') || vars[4];

    let topMover = vars[0] || comp;
    for (const v of vars) {
      if (Math.abs(v.change_1d_pct) > Math.abs(topMover.change_1d_pct)) topMover = v;
    }

    const topic = state.topic || 'fish';
    const tangent = state.tangent || 'motorcycles';
    const fx = state.latest.fx.rates.CNY.toFixed(4);
    const compMain = formatMoney(convertUsdKg(comp.price_usd_kg));
    const unitShort = UNIT_MAP[state.unitId].shortLabel;

    const dispatches = [
      {
        desk: 'SHANGHAI DESK',
        time: state.latest.date,
        text: `PTIC Composite prints at ${compMain}/${unitShort} (${formatMoney(comp.price_cny_kg, 'CNY')}/kg CNY); economists confirm zero correlation between ${tangent} and ${topic}.`,
      },
      {
        desk: lj.region_desk || 'HANGZHOU DESK',
        time: 'SPOT',
        text: `${lj.name} holds at ${formatMoney(lj.price_cny_kg, 'CNY')}/kg (${formatDelta(lj.change_1d_pct)}). Growers decline comment on unsolicited internet tangents.`,
      },
      {
        desk: topMover.region_desk || 'MARKET DESK',
        time: 'MOVER',
        text: `Session mover: ${topMover.name} (${topMover.ticker}) moves ${formatDelta(topMover.change_1d_pct)} to ${formatMoney(convertUsdKg(topMover.price_usd_kg))}/${unitShort}.`,
      },
      {
        desk: rawPu.region_desk || 'KUNMING DESK',
        time: 'CAKE',
        text: `Standard 357g ${rawPu.name} cake clears near ${formatMoney(convertUsdKg(rawPu.price_usd_kg, 'cake'))}. Aging continues regardless of thread derailments.`,
      },
      {
        desk: dhp.region_desk || 'WUYISHAN DESK',
        time: 'FX',
        text: `USD/CNY central bank reference marks ${fx}. ${dhp.name} trades at ${formatMoney(convertUsdKg(dhp.price_usd_kg, 'jin'))} per traditional 500g jin.`,
      },
    ];

    list.textContent = '';
    for (const d of dispatches) {
      const li = document.createElement('li');
      li.className = 'wire-item';

      const meta = document.createElement('div');
      meta.className = 'wire-meta';
      const desk = document.createElement('span');
      desk.textContent = d.desk;
      const time = document.createElement('span');
      time.textContent = d.time;
      meta.append(desk, time);

      const p = document.createElement('p');
      p.className = 'wire-headline';
      p.textContent = d.text;

      li.append(meta, p);
      list.appendChild(li);
    }
  }

  // ---------- Quick Weight Conversion Matrix ----------
  function renderWeightMatrix() {
    const item = getItem(state.selectedTicker);
    if (!item) return;
    $('matrix-ticker').textContent = item.ticker;
    $('matrix-currency-head').textContent = `Price (${state.currency})`;

    const tbody = $('matrix-tbody');
    tbody.textContent = '';
    for (const u of UNITS) {
      const tr = document.createElement('tr');
      if (u.id === state.unitId) tr.classList.add('active-unit');
      tr.style.cursor = 'pointer';
      tr.addEventListener('click', () => {
        state.unitId = u.id;
        syncSelectors();
        renderAllDynamic();
      });

      const tdName = document.createElement('td');
      tdName.textContent = u.longLabel;

      const tdW = document.createElement('td');
      tdW.className = 'num';
      tdW.textContent = u.grams >= 1000 ? `${u.grams / 1000} kg` : `${Math.round(u.grams * 10) / 10} g`;

      const tdP = document.createElement('td');
      tdP.className = 'num';
      tdP.textContent = formatMoney(convertUsdKg(item.price_usd_kg, u.id));

      tr.append(tdName, tdW, tdP);
      tbody.appendChild(tr);
    }
  }

  // ---------- Methodology Modal ----------
  function bindModal() {
    const modal = $('methodology-modal');
    const open = () => {
      if (state.latest) {
        const m = state.latest.meta;
        const fx = state.latest.fx;
        $('modal-live-summary').textContent =
          `Last Snapshot: ${state.latest.updated_at} | Live Baskets: ${m.live_varieties}/${m.total_varieties} (${m.total_samples} product medians) | ` +
          `History: ${m.history_days} days (${m.seeded_history_days} seeded baseline) | FX: ${fx.source} (${fx.date})`;
      }
      modal.classList.remove('hidden');
    };
    const close = () => modal.classList.add('hidden');

    $('btn-methodology').addEventListener('click', open);
    $('btn-footer-methodology').addEventListener('click', open);
    $('btn-modal-close').addEventListener('click', close);
    modal.addEventListener('click', (e) => {
      if (e.target === modal) close();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !modal.classList.contains('hidden')) close();
    });
  }

  // ---------- Full Dynamic Render ----------
  function renderAllDynamic() {
    renderTickerTape();
    renderAuditBanner();
    renderHero();
    drawChart();
    renderMarketTable();
    renderComebackPreview();
    renderMarketWire();
    renderWeightMatrix();
  }

  // ---------- Bootstrap ----------
  async function loadData() {
    try {
      const [latestResp, historyResp] = await Promise.all([
        fetch('./data/latest.json', { cache: 'no-cache' }),
        fetch('./data/history.json', { cache: 'no-cache' }),
      ]);
      if (!latestResp.ok || !historyResp.ok) {
        throw new Error(`HTTP error loading data (${latestResp.status}/${historyResp.status})`);
      }
      state.latest = await latestResp.json();
      state.history = await historyResp.json();

      // Validate deep-linked variety exists
      if (!getItem(state.selectedTicker)) {
        state.selectedTicker = 'PTIC';
      }

      populateVarietySelect();
      syncSelectors();
      renderTopMeta();
      renderAllDynamic();
    } catch (err) {
      const banner = $('error-banner');
      banner.textContent =
        `Unable to load tea price feed (${err.message}). If opening locally, serve via HTTP (e.g., python -m http.server 8765) instead of file://.`;
      banner.classList.remove('hidden');
      $('last-updated-stamp').textContent = 'Feed offline';
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    initPreferences();
    readUrlParams();
    buildControls();
    bindChartHover();
    bindComebackGenerator();
    bindModal();
    loadData();
  });
})();
