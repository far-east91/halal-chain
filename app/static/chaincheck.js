/* In-browser ledger verification for the static site. Mirrors Ledger.check_integrity (ledger.py):
   every block hash, prev-hash link, Merkle root, transaction id, Ed25519 transaction signature and
   validator seal is recomputed here with WebCrypto, so the visitor doesn't have to trust the web host.
   Then every ledger record the verdict cites must be present in that verified chain. */

// Same bytes as Python json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
function canon(v) {
  if (v === null || typeof v !== 'object') return JSON.stringify(v);
  if (Array.isArray(v)) return '[' + v.map(canon).join(',') + ']';
  return '{' + Object.keys(v).sort().map(k => JSON.stringify(k) + ':' + canon(v[k])).join(',') + '}';
}
const enc = new TextEncoder();
const hex = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join('');
const unhex = h => new Uint8Array((h.match(/../g) || []).map(x => parseInt(x, 16)));
const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const sha = async bytes => new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
const cat = (...a) => { const o = new Uint8Array(a.reduce((n, x) => n + x.length, 0)); let i = 0; a.forEach(x => { o.set(x, i); i += x.length; }); return o; };

async function merkleRoot(ids) {
  let layer = ids.length ? ids.map(unhex) : [new Uint8Array(32)];
  while (layer.length > 1) {
    if (layer.length % 2) layer.push(layer[layer.length - 1]);
    const next = [];
    for (let i = 0; i < layer.length; i += 2) next.push(await sha(cat(layer[i], layer[i + 1])));
    layer = next;
  }
  return hex(layer[0]);
}

let edSupported = null;
async function edVerify(pubB64, sigB64, msg) {
  try {
    const key = await crypto.subtle.importKey('raw', unb64(pubB64), { name: 'Ed25519' }, false, ['verify']);
    edSupported = true;
    return await crypto.subtle.verify({ name: 'Ed25519' }, key, unb64(sigB64), msg);
  } catch (e) {
    if (edSupported === null && (e.name === 'NotSupportedError' || e.name === 'TypeError')) { edSupported = false; return true; }
    return false;
  }
}

async function checkChain(chain) {
  const problems = [], pubkeys = {}, validators = {};
  let prev = '0'.repeat(64);
  for (const [i, b] of chain.entries()) {
    const where = `block #${i}`;
    if (b.index !== i) problems.push(`${where}: index out of order`);
    if (b.prev_hash !== prev) problems.push(`${where}: does not link to previous block`);
    const header = { index: b.index, timestamp: b.timestamp, prev_hash: b.prev_hash, merkle_root: b.merkle_root, validator: b.validator };
    if (hex(await sha(enc.encode(canon(header)))) !== b.hash) problems.push(`${where}: block header was modified`);
    if (await merkleRoot(b.txs.map(t => t.tx_id || '')) !== b.merkle_root) problems.push(`${where}: transaction list was modified`);
    for (const t of b.txs) {
      const body = enc.encode(canon({ type: t.type, actor: t.actor, ts: t.ts, payload: t.payload }));
      if (hex(await sha(cat(body, enc.encode(t.sig)))) !== t.tx_id) problems.push(`${where}: transaction content was modified`);
      if (i === 0 && t.type === 'GENESIS') {
        pubkeys[t.payload.authority.org_id] = t.payload.authority.pubkey;
        Object.assign(validators, t.payload.validators);
      }
      const pk = pubkeys[t.actor];
      if (!pk || !(await edVerify(pk, t.sig, body))) problems.push(`${where}: signature of ${t.actor} is invalid`);
      if (t.type === 'REGISTER_ORG') pubkeys[t.payload.org_id] = t.payload.pubkey;
    }
    const vk = validators[b.validator];
    if (!vk || !(await edVerify(vk, b.validator_sig || '', unhex(b.hash || '')))) problems.push(`${where}: validator seal is invalid`);
    prev = b.hash;
  }
  return problems;
}

let chainCache = null;
async function browserCheck(r) {
  try {
    if (!crypto.subtle) return '⚠ This browser cannot run the ledger check (needs HTTPS).';
    chainCache = chainCache || await (await fetch(BASE + 'data/chain.json')).json();
    const problems = await checkChain(chainCache);
    const missing = (r.history || []).filter(e => !chainCache[e.block] || chainCache[e.block].hash !== e.hash);
    if (missing.length) problems.push(`${missing.length} record(s) this result relies on are not in the ledger`);
    if (problems.length) return `<b style="color:var(--r)">✗ ${T('Ledger check FAILED in your browser.')}</b> ${T("Don't trust this page.")}<ul>${problems.slice(0, 8).map(p => `<li>${esc(p)}</li>`).join('')}</ul>`;
    if (edSupported === false) return `🔒 <b>Ledger checked in your browser:</b> ${chainCache.length} blocks, every hash link (signature check not supported by this browser) valid, and all ${r.history.length} records behind this product are in it.`;
    return `🔒 <b>${T('Ledger checked in your browser:')}</b> ${T('{n} blocks, every hash link and Ed25519 signature valid, and all {m} records behind this product are in it.', { n: chainCache.length, m: r.history.length })}`;
  } catch (e) {
    return '⚠ Could not run the ledger check: ' + esc(e.message);
  }
}
