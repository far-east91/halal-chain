/* Journey diagram: swimlanes (one row per party), events left→right in date order.
   Solid arrows = the product moving; dashed lines = the certificate / inspection / licence a step relied on.
   Status is never colour alone: every box carries an icon and a word. */
const ST = { ok: ['✓', 'Compliant'], warn: ['!', 'Note'], fail: ['✗', 'Non-compliant'] };   // words pass through T()
const LANE_ROLE = { authority: 'Halal authority', slaughterhouse: 'Slaughterhouse', processor: 'Processor', distributor: 'Distributor', retailer: 'Retailer' };
const ICON = { SLAUGHTER_BATCH: '🔪', PROCESS_LOT: '🏭', TRANSFER: '🚚', ISSUE_CERT: '📜', RECORD_AUDIT: '🔍', SUSPEND_CERT: '⛔',
  REVOKE_CERT: '⛔', REINSTATE_CERT: '📜', REGISTER_SLAUGHTERMAN: '🪪', UPDATE_SLAUGHTERMAN: '🪪', RECALL_ITEM: '⛔' };

function slaughtermenOf(root, acc = {}) {
  if (root.slaughterman) acc[root.slaughterman.slaughterman_id] = { ...root.slaughterman, batch_status: root.own_status };
  root.inputs.forEach(n => slaughtermenOf(n, acc));
  return acc;
}

function evBox(e, sms, style) {
  const [ic, word] = ST[e.status] || ST.ok;
  const sm = e.slaughterman_id && sms[e.slaughterman_id];
  return `<div class="dg-ev s-${e.status}" tabindex="0" data-b="${e.block}" ${style ? `style="${style}"` : ''}
      title="${esc(TX(e.title) + ' — ' + e.detail + ' · ' + T('block') + ' #' + e.block)}">
    <div class="dg-h"><span class="dg-ic">${ICON[e.type] || '•'}</span><b>${esc(TX(e.short))}</b></div>
    <div class="dg-sub">${esc(TX(e.sub))}</div>
    <div class="dg-foot"><span class="dg-st st-${e.status}">${ic} ${T(word)}</span><span class="dg-d">${esc(e.date)}</span></div>
    ${sm ? `<button type="button" class="dg-sm" data-sm="${esc(sm.slaughterman_id)}">
        ${sm.photo_hash ? `<img src="${fileUrl(sm.photo_hash)}" alt="">` : '<span class="dg-noimg">👤</span>'}
        <span><span class="mut">${T('Slaughterman')}</span><br>${esc(sm.name)}</span></button>` : ''}
  </div>`;
}

function renderDiagram(el, r) {
  const ev = r.history, sms = slaughtermenOf(r.journey);
  // Columns are the product's own steps in date order. Each authority record sits above the
  // first step that relied on it, so a column reads "this step, backed by these records".
  const steps = ev.filter(e => e.lane.role !== 'authority');
  const col = Object.fromEntries(steps.map((e, i) => [e.block, i]));
  const stacks = steps.map(() => []);
  ev.filter(e => e.lane.role === 'authority').forEach(e => {
    let c = Math.min(...e.supports.map(s => col[s] ?? Infinity));
    if (!isFinite(c)) { c = steps.findIndex(s => s.date >= e.date); if (c < 0) c = steps.length - 1; }
    stacks[c].push(e);
  });
  const lanes = [];
  if (ev.some(e => e.lane.role === 'authority')) lanes.push(ev.find(e => e.lane.role === 'authority').lane);
  steps.forEach(e => { if (!lanes.find(l => l.id === e.lane.id)) lanes.push(e.lane); });
  const li = Object.fromEntries(lanes.map((l, i) => [l.id, i]));
  let h = `<div class="dg-legend small">
      <span><svg width="34" height="10"><line x1="0" y1="5" x2="26" y2="5" class="ln-flow"/><path d="M26 1 L33 5 L26 9z" fill="#1d5e40"/></svg> ${T('product moved')}</span>
      <span><svg width="34" height="10"><line x1="0" y1="5" x2="34" y2="5" class="ln-ev"/></svg> ${T('record the step relied on')}</span>
      <span>${pill('ok')} ${pill('warn')} ${pill('fail')}</span></div>
    <p class="small mut" style="margin:0 0 8px">${T("Tap a box to highlight its links. Tap a slaughterman's photo for the licence and certificate.")}</p>
    <div class="dg-wrap"><div class="dg" style="grid-template-columns:var(--lane) repeat(${steps.length}, var(--col));grid-template-rows:auto repeat(${lanes.length}, auto)">
      <div class="dg-corner">${T('Product steps →')}</div>`;
  steps.forEach((e, i) => h += `<div class="dg-date" style="grid-column:${i + 2}">${T('Step {i}', { i: i + 1 })} · ${esc(e.date)}</div>`);
  lanes.forEach((l, i) => h += `<div class="dg-lane" style="grid-row:${i + 2}"><b>${esc(l.name)}</b><span>${T(LANE_ROLE[l.role] || l.role)}</span></div>
     <div class="dg-band ${i % 2 ? 'odd' : ''} ${l.role === 'authority' ? 'auth' : ''}" style="grid-row:${i + 2};grid-column:2 / span ${steps.length}"></div>`);
  stacks.forEach((st, i) => st.length && (h += `<div class="dg-stack" style="grid-row:2;grid-column:${i + 2}">
      ${st.sort((a, b) => a.date < b.date ? -1 : 1).map(e => evBox(e, sms)).join('')}</div>`));
  steps.forEach((e, i) => h += evBox(e, sms, `grid-row:${li[e.lane.id] + 2};grid-column:${i + 2}`));
  h += `<svg class="dg-svg"></svg></div></div>`;
  el.innerHTML = h;
  const grid = el.querySelector('.dg'), svg = el.querySelector('.dg-svg');
  const links = [];
  ev.forEach(e => {
    e.from.forEach(f => links.push({ a: f, b: e.block, kind: 'flow' }));
    e.supports.forEach(s => links.push({ a: e.block, b: s, kind: e.status === 'fail' ? 'ev-bad' : 'ev' }));
  });
  const draw = () => {
    svg.setAttribute('width', grid.scrollWidth); svg.setAttribute('height', grid.scrollHeight);
    const box = b => grid.querySelector(`.dg-ev[data-b="${b}"]`);
    let p = `<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10z" fill="#1d5e40"/></marker></defs>`;
    links.forEach(L => {
      const A = box(L.a), B = box(L.b);
      if (!A || !B) return;
      const a = { x: A.offsetLeft, y: A.offsetTop, w: A.offsetWidth, h: A.offsetHeight };
      const b = { x: B.offsetLeft, y: B.offsetTop, w: B.offsetWidth, h: B.offsetHeight };
      let d;
      if (L.kind === 'flow') {
        const x1 = a.x + a.w, y1 = a.y + a.h / 2, x2 = b.x - 3, y2 = b.y + b.h / 2, c = Math.max(30, (x2 - x1) / 2);
        d = `M${x1} ${y1} C${x1 + c} ${y1}, ${x2 - c} ${y2}, ${x2} ${y2}`;
      } else {   // authority record (top lane) down to the step it supported
        const x1 = a.x, y1 = a.y + a.h / 2, x2 = b.x + 22, y2 = b.y;
        d = `M${x1} ${y1} C${x1 - 16} ${y1}, ${x2 - 16} ${y2 - 30}, ${x2} ${y2}`;
      }
      p += `<path d="${d}" class="ln-${L.kind === 'flow' ? 'flow' : L.kind}" data-a="${L.a}" data-b="${L.b}" ${L.kind === 'flow' ? 'marker-end="url(#ah)"' : ''}/>`;
    });
    svg.innerHTML = p;
  };
  draw();
  new ResizeObserver(draw).observe(grid);
  // highlight a box's links (hover or tap)
  const focus = b => {
    grid.classList.toggle('focusing', b != null);
    svg.querySelectorAll('path').forEach(p => p.classList.toggle('on', b != null && (p.dataset.a == b || p.dataset.b == b)));
    const on = new Set([String(b)]);
    links.forEach(L => { if (L.a == b) on.add(String(L.b)); if (L.b == b) on.add(String(L.a)); });
    grid.querySelectorAll('.dg-ev').forEach(x => x.classList.toggle('on', b != null && on.has(x.dataset.b)));
  };
  grid.querySelectorAll('.dg-ev').forEach(x => {
    x.onmouseenter = x.onfocus = () => focus(x.dataset.b);
    x.onmouseleave = x.onblur = () => focus(null);
  });
  grid.querySelectorAll('.dg-sm').forEach(bt => bt.onclick = e => { e.stopPropagation(); showSlaughterman(sms[bt.dataset.sm]); });
}

const FILE_ST = { ok: ['p-ok', '✓ matches ledger record'], altered: ['p-fail', '✗ file ALTERED since recorded'], missing: ['p-fail', '✗ file missing'] };
function showSlaughterman(sm) {
  if (!sm) return;
  const valid = sm.valid_to >= new Date().toISOString().slice(0, 10);
  const fs = s => s ? `<span class="pill ${FILE_ST[s][0]}">${T(FILE_ST[s][1])}</span>` : `<span class="pill p-na">${T('not provided')}</span>`;
  const m = document.createElement('div');
  m.className = 'modal';
  m.innerHTML = `<div class="modal-box" role="dialog" aria-label="Slaughterman licence">
    <button class="sec modal-x" type="button" aria-label="Close">✕</button>
    <h2>${T('Halal slaughterman')}</h2>
    ${sm.restricted ? `<p class="mut small">${T('Photo and certificate are visible to authorised staff only.')}</p>` : ''}
    <div class="sm-top">
      <div class="passport">${sm.photo_hash ? `<img src="${fileUrl(sm.photo_hash)}" alt="${esc(T('Photo'))}: ${esc(sm.name)}">` : `<span>👤<br><small>${T('No photo')}</small></span>`}</div>
      <div class="sm-facts">
        <div class="mut small">${T('Name')}</div><b style="font-size:18px">${esc(sm.name)}</b>
        <div class="grid small" style="margin-top:8px">
          <div><span class="mut">${T('Slaughterman ID')}</span><br><b>${esc(sm.slaughterman_id)}</b></div>
          <div><span class="mut">${T('Certificate no.')}</span><br><b>${esc(sm.licence_no || '—')}</b></div>
          <div><span class="mut">${T('Premises')}</span><br><b>${esc(sm.facility)}</b></div>
          <div><span class="mut">${T('Valid until')}</span><br><b>${esc(sm.valid_to)}</b> ${valid ? `<span class="pill p-ok">${T('✓ valid today')}</span>` : `<span class="pill p-fail">${T('✗ expired')}</span>`}</div>
          <div><span class="mut">${T('Issued by')}</span><br><b>${esc(sm.issued_by || '—')}</b></div>
          <div><span class="mut">${T('Ledger record')}</span><br><b>${T('block')} #${sm.block}</b></div>
        </div>
        <div class="small" style="margin-top:8px">${T('Photo')}: ${fs(sm.photo_status)}<br>${T('Certificate')}: ${fs(sm.cert_doc_status)}</div>
      </div>
    </div>
    <h3 style="margin-top:14px">${T('Slaughterer certificate')}</h3>
    ${sm.cert_doc_hash ? `<a href="${fileUrl(sm.cert_doc_hash)}" target="_blank" rel="noopener" class="cert-doc">
        <img src="${fileUrl(sm.cert_doc_hash)}" alt="${esc(T('Slaughterer certificate'))}" data-pdf="${esc(T('Open certificate (PDF) ↗'))}" onerror="this.replaceWith(Object.assign(document.createElement('span'),{textContent:this.dataset.pdf}))"></a>
        <div class="small mut">${T('Tap to open full size.')} SHA-256 <span class="mono">${sm.cert_doc_hash.slice(0, 24)}…</span></div>`
      : `<p class="mut">${sm.restricted ? T('Restricted.') : T('No certificate file on record.')}</p>`}
  </div>`;
  const close = () => { m.remove(); document.removeEventListener('keydown', esc_); };
  const esc_ = e => e.key === 'Escape' && close();
  m.onclick = e => e.target === m && close();
  m.querySelector('.modal-x').onclick = close;
  document.addEventListener('keydown', esc_);
  document.body.appendChild(m);
  m.querySelector('.modal-x').focus();
}
