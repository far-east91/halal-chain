// HalalChain charts: small dependency-free SVG/HTML charts for the staff portal.
// Specs (see README "Charts"): bars <= 24px with a 4px rounded data end and a 2px surface gap
// between stacked segments; 2px lines with a 10% area wash; hairline solid grid; hover/focus
// tooltips that list every series; text always in text inks, never the series colour.
const CH = (() => {
  const NS = 'http://www.w3.org/2000/svg';
  const INK = '#191919', INK2 = '#666666', GRID = '#e7e7e7', AXIS = '#c2c2c2', SURF = '#ffffff';
  const el = (tag, attrs = {}, parent) => {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    if (parent) parent.appendChild(e);
    return e;
  };
  const compact = v => {
    const a = Math.abs(v);
    if (a >= 1e6) return (v / 1e6).toFixed(a >= 1e7 ? 0 : 1).replace(/\.0$/, '') + 'M';
    if (a >= 1e4) return (v / 1e3).toFixed(a >= 1e5 ? 0 : 1).replace(/\.0$/, '') + 'K';
    return Math.round(v).toLocaleString('en-MY');
  };
  const full = v => Math.round(v).toLocaleString('en-MY');
  function niceTicks(max, count = 4) {
    if (!(max > 0)) return [0, 1];
    const raw = max / count, mag = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= raw);
    const top = Math.ceil(max / step) * step, out = [];
    for (let v = 0; v <= top + step / 2; v += step) out.push(+v.toFixed(6));
    return out;
  }
  const tickFmt = ticks => ticks[ticks.length - 1] >= 10000 ? compact : full;

  // ---- one shared tooltip (built with textContent: labels are data)
  let tip;
  function showTip(evt, title, rows, anchor) {
    if (!tip) { tip = document.createElement('div'); tip.className = 'ch-tip'; tip.setAttribute('role', 'status'); document.body.appendChild(tip); }
    tip.replaceChildren();
    const h = document.createElement('div'); h.className = 'ch-tip-h'; h.textContent = title; tip.appendChild(h);
    rows.forEach(r => {
      const row = document.createElement('div'); row.className = 'ch-tip-r';
      const key = document.createElement('i'); key.style.background = r.color || 'transparent'; if (!r.color) key.style.visibility = 'hidden';
      const v = document.createElement('b'); v.textContent = r.value;
      const l = document.createElement('span'); l.textContent = r.label;
      row.append(key, v, l); tip.appendChild(row);
    });
    tip.style.display = 'block';
    const box = anchor ? anchor.getBoundingClientRect() : null;
    const x = evt && evt.clientX != null ? evt.clientX : box.left + box.width / 2;
    const y = evt && evt.clientY != null ? evt.clientY : box.top;
    const w = tip.offsetWidth, hgt = tip.offsetHeight;
    tip.style.left = Math.min(window.innerWidth - w - 8, Math.max(8, x + 14)) + 'px';
    tip.style.top = Math.max(8, y - hgt - 12) + window.scrollY + 'px';
  }
  const hideTip = () => { if (tip) tip.style.display = 'none'; };

  // Re-draw when the container changes width (cards reflow on phones)
  function responsive(box, draw) {
    let w = 0;
    const run = () => { const nw = box.clientWidth; if (nw && Math.abs(nw - w) > 4) { w = nw; draw(nw); } };
    run();
    if (box._ro) box._ro.disconnect();
    box._ro = new ResizeObserver(() => run());
    box._ro.observe(box);
  }

  function legend(items) {
    const d = document.createElement('div'); d.className = 'ch-legend';
    items.forEach(it => {
      const s = document.createElement('span');
      const sw = document.createElement('i'); sw.style.background = it.color; if (it.line) sw.className = 'line';
      const t = document.createElement('span'); t.textContent = it.name;
      s.append(sw, t); d.appendChild(s);
    });
    return d;
  }

  // Rect with 4px rounded top corners (the data end), square at the baseline.
  function topRounded(x, y, w, h, r = 4) {
    r = Math.min(r, h, w / 2);
    return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
  }

  // ---- columns: one or more series per bucket, stacked
  function columns(box, o) {
    box.replaceChildren();
    const multi = o.series.length > 1;
    if (multi) box.appendChild(legend(o.series.map(s => ({ name: s.name, color: s.color }))));
    const holder = document.createElement('div'); box.appendChild(holder);
    const fmt = o.fmt || full;
    const totals = o.labels.map((_, i) => o.series.reduce((a, s) => a + (s.values[i] || 0), 0));
    responsive(holder, W => {
      holder.replaceChildren();
      const H = o.height || 200, padL = 44, padR = 8, padT = 10, axisH = 24;
      const svg = el('svg', { width: W, height: H + axisH, viewBox: `0 0 ${W} ${H + axisH}`, role: 'img', 'aria-label': o.title || '' }, holder);
      const ticks = niceTicks(Math.max(...totals, 0)), top = ticks[ticks.length - 1] || 1, tf = o.tickFmt || tickFmt(ticks);
      const y = v => padT + (H - padT) * (1 - v / top);
      ticks.forEach(t => {
        el('line', { x1: padL, x2: W - padR, y1: y(t), y2: y(t), stroke: t === 0 ? AXIS : GRID, 'stroke-width': 1, 'shape-rendering': 'crispEdges' }, svg);
        const tx = el('text', { x: padL - 6, y: y(t) + 4, 'text-anchor': 'end', class: 'ch-tick' }, svg); tx.textContent = tf(t);
      });
      const n = o.labels.length, band = (W - padL - padR) / n, bw = Math.max(3, Math.min(24, band * 0.62));
      const every = Math.ceil(52 / band);
      o.labels.forEach((lab, i) => {
        const cx = padL + band * i + band / 2;
        const hl = el('rect', { x: padL + band * i, y: padT, width: band, height: H - padT, fill: '#f2f5f3', opacity: 0 }, svg);
        let cum = 0;
        const segs = o.series.map(s => ({ s, v: s.values[i] || 0 })).filter(x => x.v > 0);
        segs.forEach((x, k) => {
          const y0 = y(cum), y1 = y(cum + x.v); cum += x.v;
          const gap = k > 0 ? 2 : 0, h = Math.max(0, y0 - y1 - gap);
          if (h <= 0) return;
          if (k === segs.length - 1) el('path', { d: topRounded(cx - bw / 2, y1, bw, h), fill: x.s.color }, svg);
          else el('rect', { x: cx - bw / 2, y: y1, width: bw, height: h, fill: x.s.color }, svg);
        });
        if (i % every === 0 || i === n - 1 && (n - 1) % every > every / 2) {
          const tx = el('text', { x: cx, y: H + 16, 'text-anchor': 'middle', class: 'ch-tick' }, svg);
          tx.textContent = o.short ? o.short(lab) : lab;
        }
        const hit = el('rect', { x: padL + band * i, y: 0, width: band, height: H + axisH, fill: 'transparent', tabindex: 0, class: 'ch-hit',
          'aria-label': `${o.long ? o.long(lab) : lab}: ${fmt(totals[i])}` }, svg);
        const rows = () => [...(multi ? [{ value: fmt(totals[i]), label: 'Total' }] : []),
          ...o.series.slice().reverse().map(s => ({ color: s.color, value: fmt(s.values[i] || 0), label: s.name }))];
        const on = e => { hl.setAttribute('opacity', 1); showTip(e, o.long ? o.long(lab) : lab, rows(), hit); };
        const off = () => { hl.setAttribute('opacity', 0); hideTip(); };
        hit.addEventListener('pointermove', on); hit.addEventListener('pointerleave', off);
        hit.addEventListener('focus', () => on(null)); hit.addEventListener('blur', off);
      });
    });
  }

  // ---- line with area wash, crosshair, end label
  function line(box, o) {
    box.replaceChildren();
    const holder = document.createElement('div'); box.appendChild(holder);
    const fmt = o.fmt || full, v = o.values, n = v.length;
    responsive(holder, W => {
      holder.replaceChildren();
      const H = o.height || 200, padL = 44, padR = 40, padT = 12, axisH = 24;
      const svg = el('svg', { width: W, height: H + axisH, viewBox: `0 0 ${W} ${H + axisH}`, role: 'img', 'aria-label': o.title || '' }, holder);
      const ticks = niceTicks(Math.max(...v, 0)), top = ticks[ticks.length - 1] || 1, tf = tickFmt(ticks);
      const x = i => padL + (W - padL - padR) * (n > 1 ? i / (n - 1) : 0.5), y = val => padT + (H - padT) * (1 - val / top);
      ticks.forEach(t => {
        el('line', { x1: padL, x2: W - padR, y1: y(t), y2: y(t), stroke: t === 0 ? AXIS : GRID, 'stroke-width': 1, 'shape-rendering': 'crispEdges' }, svg);
        const tx = el('text', { x: padL - 6, y: y(t) + 4, 'text-anchor': 'end', class: 'ch-tick' }, svg); tx.textContent = tf(t);
      });
      const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor((W - padL - padR) / 64))));
      o.labels.forEach((lab, i) => {
        if (i % every) return;
        const tx = el('text', { x: x(i), y: H + 16, 'text-anchor': 'middle', class: 'ch-tick' }, svg); tx.textContent = o.short ? o.short(lab) : lab;
      });
      const last = o.partialLast ? n - 2 : n - 1;     // today is still in progress: draw it as a hollow dot, off the line
      const pts = v.slice(0, last + 1).map((val, i) => `${x(i)},${y(val)}`);
      if (pts.length > 1) {
        el('path', { d: `M${pts.join('L')}L${x(last)},${y(0)}L${x(0)},${y(0)}Z`, fill: o.color, opacity: 0.1 }, svg);
        el('path', { d: `M${pts.join('L')}`, fill: 'none', stroke: o.color, 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }, svg);
      }
      el('circle', { cx: x(last), cy: y(v[last]), r: 4, fill: o.color, stroke: SURF, 'stroke-width': 2 }, svg);
      const endLab = el('text', { x: x(last) + 8, y: y(v[last]) + 4, class: 'ch-end' }, svg); endLab.textContent = compact(v[last]);
      if (o.partialLast) el('circle', { cx: x(n - 1), cy: y(v[n - 1]), r: 4, fill: SURF, stroke: o.color, 'stroke-width': 2 }, svg);
      const cross = el('line', { y1: padT, y2: H, stroke: AXIS, 'stroke-width': 1, opacity: 0 }, svg);
      const dot = el('circle', { r: 4, fill: o.color, stroke: SURF, 'stroke-width': 2, opacity: 0 }, svg);
      const hit = el('rect', { x: padL, y: 0, width: W - padL - padR + 20, height: H + axisH, fill: 'transparent', tabindex: 0, class: 'ch-hit',
        'aria-label': `${o.title || ''}: latest ${fmt(v[n - 1])}` }, svg);
      let fi = n - 1;
      const at = (i, e) => {
        cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.setAttribute('opacity', 1);
        dot.setAttribute('cx', x(i)); dot.setAttribute('cy', y(v[i])); dot.setAttribute('opacity', 1);
        const rows = [{ color: o.color, value: fmt(v[i]), label: o.name + (o.partialLast && i === n - 1 ? ' (today so far)' : '') }];
        if (o.extra) rows.push(...o.extra(i));
        showTip(e, o.long ? o.long(o.labels[i]) : o.labels[i], rows, hit);
      };
      const off = () => { cross.setAttribute('opacity', 0); dot.setAttribute('opacity', 0); hideTip(); };
      hit.addEventListener('pointermove', e => {
        const r = svg.getBoundingClientRect();
        fi = Math.max(0, Math.min(n - 1, Math.round((e.clientX - r.left - padL) / ((W - padL - padR) / Math.max(1, n - 1)))));
        at(fi, e);
      });
      hit.addEventListener('pointerleave', off);
      hit.addEventListener('focus', () => at(fi, null)); hit.addEventListener('blur', off);
      hit.addEventListener('keydown', e => {
        if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { fi = Math.max(0, Math.min(n - 1, fi + (e.key === 'ArrowRight' ? 1 : -1))); at(fi, null); e.preventDefault(); }
      });
    });
  }

  // ---- horizontal bars (one series, ranked)
  function hbars(box, o) {
    box.replaceChildren();
    const max = Math.max(...o.rows.map(r => r.value), 1), fmt = o.fmt || full;
    const list = document.createElement('div'); list.className = 'ch-hbars';
    o.rows.forEach(r => {
      const row = document.createElement('div'); row.className = 'ch-hrow'; row.tabIndex = 0;
      const lab = document.createElement('div'); lab.className = 'ch-hlab';
      const b = document.createElement('b'); b.textContent = r.label; lab.appendChild(b);
      if (r.sub) { const s = document.createElement('span'); s.textContent = r.sub; lab.appendChild(s); }
      const track = document.createElement('div'); track.className = 'ch-htrack';
      const bar = document.createElement('i'); bar.style.width = (100 * r.value / max) + '%'; bar.style.background = r.color || o.color;
      const val = document.createElement('span'); val.className = 'ch-hval'; val.textContent = fmt(r.value);
      track.append(bar, val); row.append(lab, track); list.appendChild(row);
      const on = e => showTip(e, r.label, [{ color: r.color || o.color, value: fmt(r.value), label: o.name || '' }, ...(r.tip || [])], row);
      row.addEventListener('pointermove', on); row.addEventListener('pointerleave', hideTip);
      row.addEventListener('focus', () => on(null)); row.addEventListener('blur', hideTip);
    });
    box.appendChild(list);
  }

  // ---- tall segmented bar: one whole split into parts (labels inside only when they fit)
  function segbar(box, o) {
    box.replaceChildren();
    const total = o.parts.reduce((a, p) => a + p.value, 0) || 1, fmt = o.fmt || full;
    const bar = document.createElement('div'); bar.className = 'ch-seg'; bar.setAttribute('role', 'img');
    bar.setAttribute('aria-label', o.parts.map(p => `${p.name} ${fmt(p.value)}`).join(', '));
    o.parts.filter(p => p.value > 0).forEach(p => {
      const s = document.createElement('div'); s.style.flex = p.value; s.style.background = p.color; s.tabIndex = 0;
      const t = document.createElement('span'); t.textContent = o.pct ? Math.round(100 * p.value / total) + '%' : fmt(p.value);
      t.style.color = p.ink || '#fff'; s.appendChild(t); bar.appendChild(s);
      const on = e => showTip(e, p.name, [{ color: p.color, value: fmt(p.value), label: `${Math.round(100 * p.value / total)}% of ${fmt(total)}` }], s);
      s.addEventListener('pointermove', on); s.addEventListener('pointerleave', hideTip);
      s.addEventListener('focus', () => on(null)); s.addEventListener('blur', hideTip);
    });
    box.append(bar, legend(o.parts.map(p => ({ name: p.name, color: p.color }))));
    requestAnimationFrame(() => bar.querySelectorAll('span').forEach(t => { if (t.scrollWidth + 12 > t.parentElement.clientWidth) t.style.visibility = 'hidden'; }));
  }

  // ---- sparkline for stat tiles: de-emphasis line, current period dot in the accent
  function spark(values, accent = '#257de0') {
    const W = 120, H = 30, n = values.length, max = Math.max(...values, 1);
    if (n < 2) return '';
    const x = i => 2 + (W - 6) * i / (n - 1), y = v => H - 3 - (H - 7) * v / max;
    const d = values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('');
    return `<svg class="ch-spark" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" aria-hidden="true">
      <path d="${d}" fill="none" stroke="#b9c2be" stroke-width="1.5" stroke-linejoin="round"/>
      <circle cx="${x(n - 1)}" cy="${y(values[n - 1])}" r="3" fill="${accent}"/></svg>`;
  }

  // ---- table view twin of any chart
  function table(box, head, rows) {
    const t = document.createElement('table'); t.className = 'ch-table nostack';
    const tr = document.createElement('tr');
    head.forEach(h => { const th = document.createElement('th'); th.textContent = h; tr.appendChild(th); });
    t.appendChild(tr);
    rows.forEach(r => {
      const row = document.createElement('tr');
      r.forEach((c, i) => { const td = document.createElement('td'); td.textContent = c; if (i) td.className = 'num'; row.appendChild(td); });
      t.appendChild(row);
    });
    const wrap = document.createElement('div'); wrap.className = 'scroll'; wrap.appendChild(t);
    box.replaceChildren(wrap);
  }

  return { columns, line, hbars, segbar, spark, table, compact, full, hideTip };
})();
