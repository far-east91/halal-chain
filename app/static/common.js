// T('English {x}', {x}) -> Malay when the consumer page is in BM (i18n.js), else English. TX() translates ledger text.
function T(en, vars) {
  const s = (window.I18N && window.I18N[en]) || en;
  return vars ? s.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? '') : s;
}
function TX(s) { return window.I18N_TX && s ? window.I18N_TX(s) : s; }
function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
// Static mode (GitHub Pages): the export injects window.HC_STATIC = {base, portal, snapshot}.
const HC = window.HC_STATIC || null;
const BASE = HC ? HC.base : '/';
let FILEMAP = null;
function fileUrl(h) { return HC ? BASE + ((FILEMAP && FILEMAP[h]) || 'files/' + h) : '/files/' + h; }
async function staticApi(url) {
  if (!FILEMAP) FILEMAP = await (await fetch(BASE + 'data/files.json')).json();
  const m = url.match(/^\/api\/verify\/(.+)$/);
  const u = m ? BASE + 'data/verify/' + m[1] + '.json' : url === '/api/products' ? BASE + 'data/products.json' : null;
  if (!u) throw new Error('Not available on the static site');
  const r = await fetch(u);
  if (r.status === 404 && m) return { verdict: 'NOT_FOUND', code: decodeURIComponent(m[1]) };
  if (!r.ok) throw new Error(r.statusText);
  return r.json();
}
async function api(url, body) {
  if (HC) return staticApi(url);
  const opt = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  const r = await fetch(new URL(url, location.origin), opt);  // origin never carries user:pass@
  if (r.status === 401 && location.pathname.startsWith('/portal')) {   // session expired -> sign in again
    location.href = '/login?next=' + encodeURIComponent(location.pathname + location.hash);
    throw new Error('Session expired, please sign in again');
  }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
function pill(s) {
  const t = { ok: 'Compliant', warn: 'Note', fail: 'Non-compliant', 'n/a': 'n/a' }[s] || s;
  const c = { ok: 'p-ok', warn: 'p-warn', fail: 'p-fail' }[s] || 'p-na';
  return `<span class="pill ${c}">${esc(T(t))}</span>`;
}
function toast(msg, err) {
  const d = document.createElement('div');
  d.className = 'toast' + (err ? ' err' : '');
  d.textContent = msg;
  document.body.appendChild(d);
  setTimeout(() => d.remove(), err ? 6000 : 3500);
}
