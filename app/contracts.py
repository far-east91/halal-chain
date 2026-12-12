"""Halal rules (the "smart contract").

Write rules  – who may submit which transaction (enforced before a block is sealed).
Verify rules – whether a product's whole journey went through certified, audited
               facilities *on the dates the work was done*. Recomputed from the
               chain on every scan, so nobody can store a pre-baked "halal" flag.
"""
from datetime import date, datetime, timedelta

# Tunables. The interval between halal audits is set by the authority; 365 days is a placeholder.
MAX_AUDIT_AGE_DAYS = 365
MAX_RECORDING_DELAY_DAYS = 3          # batches must be recorded within N days of the work (anti-backdating)
SPECIES = ["poultry", "cattle", "buffalo", "goat", "sheep"]
SCOPES = SPECIES + ["processing"]
ROLES = ["slaughterhouse", "processor", "distributor", "retailer"]
CERT_ROLES = {"slaughterhouse", "processor"}

# Mass balance: usable halal meat per animal (dressed carcass, kg). Placeholder figures; the
# authority would set these per species / breed. A lot may not claim more meat than its inputs hold.
YIELD_KG = {"poultry": 1.6, "cattle": 220, "buffalo": 240, "goat": 16, "sheep": 20}

OK, WARN, FAIL = "ok", "warn", "fail"


def lot_meat_kg(p):
    """Meat a lot claims: packs x net kg per pack x meat share. None for older lots that did not declare weight."""
    try:
        if p.get("pack_kg") in (None, "") or not p.get("units"):
            return None
        return round(int(p["units"]) * float(p["pack_kg"]) * float(p.get("meat_pct") or 100) / 100, 1)
    except (TypeError, ValueError):
        return None


def capacity_kg(item):
    """Meat an item can supply to later lots (None = unknown / not limited)."""
    if item["kind"] == "batch":
        return round(int(item["head_count"]) * YIELD_KG.get(item["species"], 0), 1)
    return lot_meat_kg(item)


def remaining_kg(state, item_id):
    cap = capacity_kg(state.items[item_id])
    return None if cap is None else round(cap - state.used.get(item_id, 0), 1)


def draw_inputs(state, inputs, need):
    """Take `need` kg from the inputs in order. Returns ({input: kg}, shortfall_kg)."""
    draw = {}
    for i in inputs:
        if need <= 0:
            break
        left = remaining_kg(state, i)
        take = need if left is None else max(0.0, min(left, need))
        if take:
            draw[i] = round(take, 1)
            need = round(need - take, 1)
    return draw, max(0.0, need)


class Rejected(Exception):
    pass


def d(s) -> date:
    return date.fromisoformat(str(s)[:10])


# ---------------------------------------------------------------- world state
class State:
    def __init__(self):
        self.authority = None
        self.orgs = {}          # org_id -> {...}
        self.certs = {}         # cert_no -> {..., events: []}
        self.audits = {}        # org_id -> [audit]
        self.slaughtermen = {}  # id -> {...}
        self.items = {}         # batch_id / lot_id -> {...}
        self.transfers = {}     # item_id -> [transfer]
        self.recalls = {}       # item_id -> recall record
        self.used = {}          # item_id -> kg of meat already drawn by later lots (mass balance)
        self.where = {}         # tx_id -> block index


def build_state(chain):
    s = State()
    for b in chain:
        for t in b["txs"]:
            p, ref = t["payload"], {"tx": t["tx_id"], "block": b["index"], "recorded": b["timestamp"]}
            s.where[t["tx_id"]] = b["index"]
            typ = t["type"]
            if typ == "GENESIS":
                s.authority = p["authority"]
            elif typ == "REGISTER_ORG":
                s.orgs[p["org_id"]] = {**p, **ref}
            elif typ == "ISSUE_CERT":
                s.certs[p["cert_no"]] = {**p, **ref, "events": []}
            elif typ in ("SUSPEND_CERT", "REINSTATE_CERT", "REVOKE_CERT"):
                if p["cert_no"] in s.certs:
                    s.certs[p["cert_no"]]["events"].append({"type": typ, **p, **ref})
            elif typ == "RECORD_AUDIT":
                s.audits.setdefault(p["org_id"], []).append({**p, **ref})
            elif typ == "REGISTER_SLAUGHTERMAN":
                s.slaughtermen[p["slaughterman_id"]] = {**p, **ref, "updates": []}
            elif typ == "UPDATE_SLAUGHTERMAN":
                sm = s.slaughtermen.get(p["slaughterman_id"])
                if sm:
                    sm.update({k: v for k, v in p.items() if v not in (None, "")})
                    sm["updates"].append(ref)
            elif typ == "SLAUGHTER_BATCH":
                s.items[p["batch_id"]] = {"kind": "batch", "org_id": t["actor"], **p, **ref}
            elif typ == "PROCESS_LOT":
                need = lot_meat_kg(p)
                draw = draw_inputs(s, p["inputs"], need)[0] if need else {}
                for i, kg in draw.items():
                    s.used[i] = round(s.used.get(i, 0) + kg, 1)
                s.items[p["lot_id"]] = {"kind": "lot", "org_id": t["actor"], **p, **ref, "draw": draw}
            elif typ == "TRANSFER":
                s.transfers.setdefault(p["item_id"], []).append({"from": t["actor"], **p, **ref})
            elif typ == "RECALL_ITEM":
                s.recalls[p["item_id"]] = {"by": t["actor"], **p, **ref}
    return s


# ---------------------------------------------------------------- write rules
def _req(p, *fields):
    missing = [f for f in fields if p.get(f) in (None, "", [])]
    if missing:
        raise Rejected("Missing field(s): " + ", ".join(missing))


def _date_ok(s, label):
    try:
        return d(s)
    except ValueError:
        raise Rejected(f"{label} is not a valid date (YYYY-MM-DD)")


def validate_tx(state: State, tx):
    """Raise Rejected if the transaction is not allowed. Signature is checked by the ledger."""
    typ, actor, p = tx["type"], tx["actor"], tx["payload"]
    is_authority = state.authority and actor == state.authority["org_id"]
    recorded = d(tx["ts"])
    authority_only = {"REGISTER_ORG", "ISSUE_CERT", "SUSPEND_CERT", "REINSTATE_CERT", "REVOKE_CERT",
                      "RECORD_AUDIT", "REGISTER_SLAUGHTERMAN", "UPDATE_SLAUGHTERMAN"}
    if typ in authority_only and not is_authority:
        raise Rejected("Only the halal authority may submit " + typ)
    if typ not in authority_only and actor not in state.orgs and not (typ == "RECALL_ITEM" and is_authority):
        raise Rejected(f"{actor} is not a registered organisation")

    if typ == "REGISTER_ORG":
        _req(p, "org_id", "name", "role", "state", "pubkey")
        if p["org_id"] in state.orgs:
            raise Rejected("Organisation ID already registered")
        if p["role"] not in ROLES:
            raise Rejected("Unknown role")
    elif typ == "ISSUE_CERT":
        _req(p, "cert_no", "org_id", "scope", "valid_from", "valid_to")
        if p["cert_no"] in state.certs:
            raise Rejected("Certificate number already exists")
        if p["org_id"] not in state.orgs:
            raise Rejected("Unknown organisation")
        if any(x not in SCOPES for x in p["scope"]):
            raise Rejected("Unknown scope")
        if _date_ok(p["valid_to"], "Valid to") <= _date_ok(p["valid_from"], "Valid from"):
            raise Rejected("Certificate must end after it starts")
    elif typ in ("SUSPEND_CERT", "REINSTATE_CERT", "REVOKE_CERT"):
        _req(p, "cert_no", "effective_date", "reason")
        c = state.certs.get(p["cert_no"])
        if not c:
            raise Rejected("Unknown certificate")
        _date_ok(p["effective_date"], "Effective date")
        if d(p["effective_date"]) < recorded - timedelta(days=MAX_RECORDING_DELAY_DAYS):
            raise Rejected("Status changes cannot be backdated")
        status = cert_status_on(c, d(p["effective_date"]))[0]
        if status == "revoked":
            raise Rejected("Certificate is already revoked")
        if typ == "REINSTATE_CERT" and status != "suspended":
            raise Rejected("Only a suspended certificate can be reinstated")
        if typ == "SUSPEND_CERT" and status == "suspended":
            raise Rejected("Certificate is already suspended")
    elif typ == "RECORD_AUDIT":
        _req(p, "audit_id", "org_id", "date", "result", "inspector")
        if p["org_id"] not in state.orgs:
            raise Rejected("Unknown organisation")
        if p["result"] not in ("PASS", "FAIL"):
            raise Rejected("Result must be PASS or FAIL")
        if _date_ok(p["date"], "Audit date") > recorded:
            raise Rejected("Audit date is in the future")
    elif typ == "REGISTER_SLAUGHTERMAN":
        _req(p, "slaughterman_id", "name", "org_id", "valid_to")
        if p["org_id"] not in state.orgs or state.orgs[p["org_id"]]["role"] != "slaughterhouse":
            raise Rejected("Slaughterman must be attached to a slaughterhouse")
        if p["slaughterman_id"] in state.slaughtermen:
            raise Rejected("Slaughterman ID already registered")
        _date_ok(p["valid_to"], "Valid to")
        _check_docs(p)
    elif typ == "UPDATE_SLAUGHTERMAN":
        _req(p, "slaughterman_id")
        if p["slaughterman_id"] not in state.slaughtermen:
            raise Rejected("Unknown slaughterman")
        if p.get("valid_to"):
            _date_ok(p["valid_to"], "Valid to")
        _check_docs(p)
        if not any(p.get(k) for k in ("valid_to", "photo_hash", "cert_doc_hash", "licence_no")):
            raise Rejected("Nothing to update")
    elif typ == "SLAUGHTER_BATCH":
        _req(p, "batch_id", "species", "head_count", "slaughter_date", "slaughterman_id")
        if state.orgs[actor]["role"] != "slaughterhouse":
            raise Rejected("Only a slaughterhouse can record a slaughter batch")
        _check_new_item(state, p["batch_id"], p["slaughter_date"], recorded, "Slaughter date")
        if p["species"] not in SPECIES:
            raise Rejected("Unknown species")
        if int(p["head_count"]) <= 0:
            raise Rejected("Head count must be positive")
    elif typ == "PROCESS_LOT":
        _req(p, "lot_id", "product_name", "inputs", "process_date")
        if state.orgs[actor]["role"] not in ("processor", "slaughterhouse"):
            raise Rejected("Only a processor or slaughterhouse can create a product lot")
        _check_new_item(state, p["lot_id"], p["process_date"], recorded, "Process date")
        for i in p["inputs"]:
            src = state.items.get(i)
            if not src:
                raise Rejected(f"Input {i} is not on the ledger")
            if holder(state, i) != actor:
                raise Rejected(f"Input {i} is not held by {actor} (transfer it first)")
            if d(item_date(src)) > d(p["process_date"]):
                raise Rejected(f"Input {i} is dated after the processing date")
            if i in state.recalls:
                raise Rejected(f"Input {i} has been recalled and cannot be used")
        _req(p, "units", "pack_kg")
        try:
            units, pack_kg, pct = int(p["units"]), float(p["pack_kg"]), float(p.get("meat_pct") or 100)
        except (TypeError, ValueError):
            raise Rejected("Packs, pack weight and meat % must be numbers")
        if units <= 0 or not 0 < pack_kg <= 100 or not 0 < pct <= 100:
            raise Rejected("Packs must be positive, pack weight 0–100 kg, meat share 1–100 %")
        need = lot_meat_kg(p)
        _, short = draw_inputs(state, p["inputs"], need)
        if short > 0.5:   # half a kilo of rounding slack
            parts = []
            for i in p["inputs"]:
                it, left = state.items[i], remaining_kg(state, i)
                if it["kind"] == "batch":
                    parts.append(f"{i}: {it['head_count']:,} {it['species']} × {YIELD_KG.get(it['species'], 0):g} kg = "
                                 f"{capacity_kg(it):,.0f} kg, {state.used.get(i, 0):,.0f} kg already used")
                elif left is not None:
                    parts.append(f"{i}: {left:,.0f} kg left")
            raise Rejected(f"Mass balance: {units:,} packs × {pack_kg:g} kg × {pct:g}% meat = {need:,.0f} kg of meat, "
                           f"but the inputs have only {need - short:,.0f} kg left ({'; '.join(parts)}). "
                           "Fewer packs can be labelled halal from these inputs.")
    elif typ == "TRANSFER":
        _req(p, "item_id", "to", "date")
        if p["item_id"] not in state.items:
            raise Rejected("Unknown item")
        if holder(state, p["item_id"]) != actor:
            raise Rejected("You do not hold this item")
        if p["to"] not in state.orgs or p["to"] == actor:
            raise Rejected("Invalid receiver")
        _date_ok(p["date"], "Transfer date")
    elif typ == "RECALL_ITEM":
        _req(p, "item_id", "date", "reason")
        item = state.items.get(p["item_id"])
        if not item:
            raise Rejected("Unknown item")
        if not is_authority and actor != item["org_id"]:
            raise Rejected("Only the halal authority or the producer can recall this item")
        if p["item_id"] in state.recalls:
            raise Rejected(f"{p['item_id']} is already recalled")
        if _date_ok(p["date"], "Recall date") > recorded:
            raise Rejected("Recall date is in the future")
    else:
        raise Rejected("Unknown transaction type")


def _check_docs(p):
    import re
    for k in ("photo_hash", "cert_doc_hash"):
        if p.get(k) and not re.fullmatch(r"[0-9a-f]{64}", p[k]):
            raise Rejected(f"{k} must be a SHA-256 of an uploaded file")


def _check_new_item(state, item_id, day, recorded, label):
    if item_id in state.items:
        raise Rejected(f"{item_id} already exists on the ledger")
    when = _date_ok(day, label)
    if when > recorded:
        raise Rejected(f"{label} is in the future")
    if (recorded - when).days > MAX_RECORDING_DELAY_DAYS:
        raise Rejected(f"{label} is more than {MAX_RECORDING_DELAY_DAYS} days ago — late/backdated records are not accepted")


def item_date(item):
    return item.get("slaughter_date") or item.get("process_date")


def holder(state, item_id):
    item = state.items[item_id]
    h = item["org_id"]
    for t in state.transfers.get(item_id, []):
        h = t["to"]
    return h


# ---------------------------------------------------------------- verify rules
def cert_status_on(cert, day):
    """(status, event) of a certificate on a given day, ignoring validity window."""
    status, ev = "active", None
    for e in sorted(cert["events"], key=lambda e: (e["effective_date"], e["block"])):
        if d(e["effective_date"]) > day:
            break
        status, ev = {"SUSPEND_CERT": "suspended", "REINSTATE_CERT": "active", "REVOKE_CERT": "revoked"}[e["type"]], e
        if status == "revoked":
            break
    return status, ev


def find_cert(state, org_id, day, scope):
    """Best certificate for org/scope on day: an in-window one if any, else the most recent."""
    certs = [c for c in state.certs.values() if c["org_id"] == org_id and scope in c["scope"]]
    in_window = [c for c in certs if d(c["valid_from"]) <= day <= d(c["valid_to"])]
    pool = in_window or certs
    return max(pool, key=lambda c: c["valid_to"]) if pool else None


def check_cert(state, org_id, day, scope):
    c = find_cert(state, org_id, day, scope)
    label = f"Halal certificate covered '{scope}' on {day}"
    if not c:
        any_cert = [x for x in state.certs.values() if x["org_id"] == org_id]
        why = (f"certificate(s) {', '.join(x['cert_no'] for x in any_cert)} do not cover '{scope}'"
               if any_cert else "no halal certificate on record")
        return _chk(FAIL, label, why)
    ref = {"block": c["block"], "tx": c["tx"]}
    if day < d(c["valid_from"]):
        return _chk(FAIL, label, f"{c['cert_no']} only starts {c['valid_from']}", ref)
    if day > d(c["valid_to"]):
        return _chk(FAIL, label, f"{c['cert_no']} EXPIRED on {c['valid_to']}", ref)
    status, ev = cert_status_on(c, day)
    if status != "active":
        ref = {"block": ev["block"], "tx": ev["tx"]}
        return _chk(FAIL, label, f"{c['cert_no']} was {status.upper()} from {ev['effective_date']} ({ev['reason']})", ref)
    return _chk(OK, label, f"{c['cert_no']} active, valid {c['valid_from']} → {c['valid_to']}", ref)


def latest_audit(state, org_id, day):
    past = [a for a in state.audits.get(org_id, []) if d(a["date"]) <= day]
    return max(past, key=lambda a: (a["date"], a["block"])) if past else None


def check_audit(state, org_id, day):
    a = latest_audit(state, org_id, day)
    label = f"Latest halal inspection before {day} passed and was current"
    if not a:
        return _chk(FAIL, label, "facility had never been inspected")
    ref = {"block": a["block"], "tx": a["tx"]}
    age = (day - d(a["date"])).days
    if a["result"] != "PASS":
        return _chk(FAIL, label, f"inspection {a['audit_id']} on {a['date']} FAILED: {a.get('findings') or '-'}", ref)
    if age > MAX_AUDIT_AGE_DAYS:
        return _chk(FAIL, label, f"last inspection {a['date']} was {age} days earlier (limit {MAX_AUDIT_AGE_DAYS}) — overdue", ref)
    return _chk(OK, label, f"{a['audit_id']} PASS on {a['date']} by {a['inspector']} ({age} days earlier)", ref)


def check_current(state, org_id, scope, today):
    """Status of the facility today. Only a warning: the product was made under earlier status."""
    org = state.orgs[org_id]["name"]
    c, a = check_cert(state, org_id, today, scope), check_audit(state, org_id, today)
    if c["status"] == OK and a["status"] == OK:
        return _chk(OK, "Facility is still in good standing today", f"{org}: certificate active, inspections current")
    bad = c if c["status"] != OK else a
    return _chk(WARN, "Facility is still in good standing today", f"{org} now: {bad['detail']}. Product was made before this.", bad["ref"])


def _chk(status, label, detail, ref=None):
    return {"status": status, "label": label, "detail": detail, "ref": ref}


def _worst(checks):
    st = [c["status"] for c in checks]
    return FAIL if FAIL in st else WARN if WARN in st else OK


def verify_item(state, item_id, today, seen=None):
    """Returns a journey node with checks, recursing into inputs."""
    seen = seen or set()
    item = state.items[item_id]
    org = state.orgs[item["org_id"]]
    day = d(item_date(item))
    checks = []
    if item["kind"] == "batch":
        sp = item["species"]
        checks.append(check_cert(state, item["org_id"], day, sp))
        checks.append(check_audit(state, item["org_id"], day))
        sm = state.slaughtermen.get(item["slaughterman_id"])
        lbl = "Slaughterman holds a valid halal slaughterer licence"
        if not sm:
            checks.append(_chk(FAIL, lbl, f"{item['slaughterman_id']} is not registered"))
        elif sm["org_id"] != item["org_id"]:
            checks.append(_chk(FAIL, lbl, f"{sm['name']} is registered at another facility", {"block": sm["block"], "tx": sm["tx"]}))
        elif day > d(sm["valid_to"]):
            checks.append(_chk(FAIL, lbl, f"{sm['name']}'s licence expired {sm['valid_to']}", {"block": sm["block"], "tx": sm["tx"]}))
        else:
            checks.append(_chk(OK, lbl, f"{sm['name']} ({sm['slaughterman_id']}), valid to {sm['valid_to']}", {"block": sm["block"], "tx": sm["tx"]}))
        if _worst(checks) == OK:
            checks.append(check_current(state, item["org_id"], sp, today))
        step = f"Slaughtered ({sp}, {item['head_count']} head)"
    else:
        # A processor needs 'processing' scope; a slaughterhouse packing its own carcasses/cuts
        # is covered by the species scope of what it packs.
        if org["role"] == "slaughterhouse":
            scopes = sorted({state.items[i].get("species") for i in item.get("inputs", [])} - {None}) or ["processing"]
        else:
            scopes = ["processing"]
        checks += [check_cert(state, item["org_id"], day, s) for s in scopes]
        checks.append(check_audit(state, item["org_id"], day))
        need = lot_meat_kg(item)
        if need is not None:
            src = ", ".join(f"{kg:,.0f} kg from {i}" for i, kg in item.get("draw", {}).items()) or "its inputs"
            short = need - sum(item.get("draw", {}).values())
            checks.append(_chk(FAIL if short > 0.5 else OK, "Pack count fits the meat available (mass balance)",
                               f"{int(item['units']):,} packs × {float(item['pack_kg']):g} kg × {float(item.get('meat_pct') or 100):g}% meat "
                               f"= {need:,.0f} kg, drawn as {src}", {"block": item["block"], "tx": item["tx"]}))
        if _worst(checks) == OK:
            checks += [check_current(state, item["org_id"], s, today) for s in scopes]
        step = "Processed & packed"
    checks.append(_chk(OK, "Recorded on the ledger at the time of work",
                       f"block #{item['block']} sealed {item['recorded'][:16].replace('T', ' ')} UTC",
                       {"block": item["block"], "tx": item["tx"]}))
    sm = state.slaughtermen.get(item.get("slaughterman_id")) if item["kind"] == "batch" else None
    node = {
        "slaughterman": {k: sm.get(k) for k in ("slaughterman_id", "name", "licence_no", "valid_to", "issued_by",
                                                "photo_hash", "cert_doc_hash", "block")} | {"facility": state.orgs.get(sm["org_id"], {}).get("name")} if sm else None,
        "id": item_id, "kind": item["kind"], "step": step, "date": str(day),
        "org": {"id": org["org_id"], "name": org["name"], "state": org["state"], "role": org["role"]},
        "product_name": item.get("product_name"), "checks": checks, "inputs": [],
    }
    for i in item.get("inputs", []):
        if i not in seen:
            seen.add(i)
            node["inputs"].append(verify_item(state, i, today, seen))
    node["own_status"] = _worst(checks)
    node["status"] = _worst(checks + [{"status": n["status"]} for n in node["inputs"]])
    return node


def custody(state, item_id):
    out = []
    for t in state.transfers.get(item_id, []):
        out.append({"date": t["date"], "from": state.orgs[t["from"]]["name"], "to": state.orgs[t["to"]]["name"],
                    "to_role": state.orgs[t["to"]]["role"], "block": t["block"], "tx": t["tx"]})
    return out


def _describe(state, tx):
    p, t, name = tx["payload"], tx["type"], lambda o: state.orgs.get(o, {}).get("name", o)
    return {
        "SLAUGHTER_BATCH": lambda: ("Slaughtered", f"{p['head_count']} {p['species']} by slaughterman {p['slaughterman_id']} at {name(tx['actor'])} — batch {p['batch_id']}"),
        "PROCESS_LOT": lambda: ("Processed & packed", f"{p['product_name']} (lot {p['lot_id']}) at {name(tx['actor'])} from {', '.join(p['inputs'])}"),
        "TRANSFER": lambda: ("Handed over", f"{p['item_id']}: {name(tx['actor'])} → {name(p['to'])}" + (f" ({p['note']})" if p.get("note") else "")),
        "ISSUE_CERT": lambda: ("Halal certificate issued", f"{p['cert_no']} to {name(p['org_id'])}, scope {', '.join(p['scope'])}, valid {p['valid_from']} → {p['valid_to']}"),
        "RECORD_AUDIT": lambda: (f"Halal inspection — {p['result']}", f"{p['audit_id']} at {name(p['org_id'])} by {p['inspector']}" + (f": {p['findings']}" if p.get("findings") else "")),
        "SUSPEND_CERT": lambda: ("Certificate suspended", f"{p['cert_no']} — {p['reason']}"),
        "REINSTATE_CERT": lambda: ("Certificate reinstated", f"{p['cert_no']} — {p['reason']}"),
        "REVOKE_CERT": lambda: ("Certificate revoked", f"{p['cert_no']} — {p['reason']}"),
        "UPDATE_SLAUGHTERMAN": lambda: ("Slaughterman record updated", f"{p['slaughterman_id']}" + (f", licence valid to {p['valid_to']}" if p.get('valid_to') else "") + (", new photo" if p.get('photo_hash') else "") + (", new certificate" if p.get('cert_doc_hash') else "")),
        "REGISTER_SLAUGHTERMAN": lambda: ("Slaughterman licensed", f"{p['name']} ({p['slaughterman_id']}) at {name(p['org_id'])}, valid to {p['valid_to']}"),
        "RECALL_ITEM": lambda: ("Recalled", f"{p['item_id']} — {p['reason']}"),
    }.get(t, lambda: (t, ""))()


def history(chain, state, root):
    """Every ledger record behind this product: its items, their hand-overs, and the
    certificates / inspections / licences the checks relied on. Each event carries a
    lane (whose record it is), a status, and links for the journey diagram:
    `from` = product flow predecessors, `supports` = steps this record was evidence for."""
    blocks, items, supports, node_status = set(), [], {}, {}

    def walk(n):
        items.append(n["id"])
        b = state.items[n["id"]]["block"]
        blocks.add(b)
        node_status[b] = n["own_status"]
        for c in n["checks"]:
            if c.get("ref"):
                blocks.add(c["ref"]["block"])
                if c["ref"]["block"] != b:
                    supports.setdefault(c["ref"]["block"], set()).add(b)
        sm = n.get("slaughterman")
        if sm:
            for u in state.slaughtermen[sm["slaughterman_id"]]["updates"]:
                blocks.add(u["block"])
                supports.setdefault(u["block"], set()).add(b)
        for i in n["inputs"]:
            walk(i)
    walk(root)
    for i in items:
        blocks.update(t["block"] for t in state.transfers.get(i, []))
        if i in state.recalls:
            blocks.add(state.recalls[i]["block"])
    auth = (state.authority or {})
    out, last = [], {}
    for b in sorted(blocks):
        tx = chain[b]["txs"][0]
        p, typ = tx["payload"], tx["type"]
        title, detail = _describe(state, tx)
        when = p.get("slaughter_date") or p.get("process_date") or p.get("effective_date") or p.get("date") or p.get("valid_from") or chain[b]["timestamp"][:10]
        ev = {"date": when, "title": title, "detail": detail, "type": typ,
              "signed_by": state.orgs.get(tx["actor"], {}).get("name") or auth.get("name"),
              "block": b, "tx": tx["tx_id"], "hash": chain[b]["hash"], "sealed": chain[b]["timestamp"],
              "from": [], "supports": sorted(supports.get(b, []))}
        if p.get("entered_by"):
            ev["entered_by"] = p["entered_by"]
        if typ == "RECALL_ITEM" and tx["actor"] in state.orgs:
            lane = tx["actor"]
            ev.update(lane={"id": lane, "name": state.orgs[lane]["name"], "role": state.orgs[lane]["role"]}, status=FAIL,
                      item=p["item_id"], short="Recalled", sub=p["reason"], **{"from": [last[p["item_id"]]] if p["item_id"] in last else []})
        elif typ in ("SLAUGHTER_BATCH", "PROCESS_LOT", "TRANSFER"):
            lane = p["to"] if typ == "TRANSFER" else tx["actor"]
            ev["lane"] = {"id": lane, "name": state.orgs[lane]["name"], "role": state.orgs[lane]["role"]}
            ev["status"] = node_status.get(b, OK)
            ev["item"] = p.get("batch_id") or p.get("lot_id") or p.get("item_id")
            ev["short"] = {"SLAUGHTER_BATCH": "Slaughtered", "PROCESS_LOT": "Processed & packed", "TRANSFER": "Received"}[typ]
            if typ == "SLAUGHTER_BATCH":
                ev["slaughterman_id"] = p["slaughterman_id"]
                ev["sub"] = f"{p['head_count']} {p['species']} · batch {p['batch_id']}"
            elif typ == "PROCESS_LOT":
                ev["sub"] = f"{p['product_name']} · lot {p['lot_id']}"
                ev["from"] = [last[i] for i in p["inputs"] if i in last]
            else:
                ev["sub"] = f"{p['item_id']} from {state.orgs[tx['actor']]['name']}"
                ev["from"] = [last[p["item_id"]]] if p["item_id"] in last else []
            last[ev["item"]] = b
        else:
            ev["lane"] = {"id": auth.get("org_id"), "name": auth.get("name"), "role": "authority"}
            ev["status"] = FAIL if (p.get("result") == "FAIL" or typ in ("SUSPEND_CERT", "REVOKE_CERT")) else OK
            ev["short"] = {"ISSUE_CERT": "Certificate issued", "RECORD_AUDIT": f"Inspection {p.get('result', '')}",
                           "SUSPEND_CERT": "Certificate suspended", "REINSTATE_CERT": "Certificate reinstated",
                           "REVOKE_CERT": "Certificate revoked", "REGISTER_SLAUGHTERMAN": "Slaughterman licensed",
                           "UPDATE_SLAUGHTERMAN": "Licence updated", "RECALL_ITEM": "Recalled"}.get(typ, typ)
            about = p.get("org_id") or state.certs.get(p.get("cert_no"), {}).get("org_id") or \
                state.slaughtermen.get(p.get("slaughterman_id"), {}).get("org_id")
            ev["sub"] = (p.get("cert_no") or p.get("audit_id") or p.get("name") or p.get("slaughterman_id") or p.get("item_id") or "") + \
                (f" · {state.orgs[about]['name']}" if about in state.orgs else "")
            if typ == "RECALL_ITEM":
                ev["status"], ev["sub"] = FAIL, f"{p['item_id']} · {p['reason']}"
        out.append(ev)
    return sorted(out, key=lambda e: (e["date"], e["block"]))


def verify_product(chain, problems, code, today=None):
    today = today or date.today()
    state = build_state(chain)
    if problems:
        return {"verdict": "TAMPERED", "code": code, "problems": problems}
    if code not in state.items:
        return {"verdict": "NOT_FOUND", "code": code}
    root = verify_item(state, code, today)
    verdict = {OK: "VERIFIED", WARN: "VERIFIED_WITH_WARNING", FAIL: "NOT_VERIFIED"}[root["status"]]
    item = state.items[code]
    rc = recall_of(state, root)
    return {"verdict": "RECALLED" if rc else verdict, "halal_verdict": verdict, "recall": rc, "code": code, "journey": root,
            "product": {"name": item.get("product_name") or f"{item.get('species', '')} carcass batch",
                        "expiry": item.get("expiry_date"), "units": item.get("units"), "kind": item["kind"]},
            "custody": custody(state, code), "history": history(chain, state, root), "chain_height": len(chain),
            "checked_at": datetime.now().replace(microsecond=0).isoformat()}


def tree_ids(node, acc=None):
    acc = acc if acc is not None else []
    acc.append(node["id"])
    for n in node["inputs"]:
        tree_ids(n, acc)
    return acc


def recall_of(state, root):
    """The recall covering this product: of the product itself or of anything it was made from."""
    for i in tree_ids(root):
        r = state.recalls.get(i)
        if r:
            by = state.orgs.get(r["by"], {}).get("name") or (state.authority or {}).get("name")
            return {"item_id": i, "reason": r["reason"], "date": r["date"], "by": by, "block": r["block"],
                    "via_input": i != root["id"]}
    return None


def facility_summary(state, today):
    rows = []
    for o in state.orgs.values():
        r = {"org_id": o["org_id"], "name": o["name"], "role": o["role"], "state": o["state"],
             "certs": [], "audits": sorted(state.audits.get(o["org_id"], []), key=lambda a: a["date"], reverse=True)}
        for c in state.certs.values():
            if c["org_id"] == o["org_id"]:
                st, _ = cert_status_on(c, today)
                if st == "active" and today > d(c["valid_to"]):
                    st = "expired"
                r["certs"].append({"cert_no": c["cert_no"], "scope": c["scope"], "valid_from": c["valid_from"],
                                   "valid_to": c["valid_to"], "status": st, "events": c["events"]})
        a = r["audits"][0] if r["audits"] else None
        if o["role"] in CERT_ROLES:
            scopes = sorted({s for c in r["certs"] for s in c["scope"]}) or ["processing"]
            cc = [check_cert(state, o["org_id"], today, s) for s in scopes]
            r["standing"] = OK if any(c["status"] == OK for c in cc) and check_audit(state, o["org_id"], today)["status"] == OK else FAIL
            r["audit_due"] = str(d(a["date"]) + timedelta(days=MAX_AUDIT_AGE_DAYS)) if a else None
        else:
            r["standing"] = "n/a"
        rows.append(r)
    return rows


def directory(state, today):
    """Public list of halal-certified premises: what a consumer or buyer may see (no findings, no people)."""
    out = []
    for f in facility_summary(state, today):
        if f["role"] not in CERT_ROLES:
            continue
        last = f["audits"][0] if f["audits"] else None
        certs = [{"cert_no": c["cert_no"], "scope": c["scope"], "valid_to": c["valid_to"], "status": c["status"]} for c in f["certs"]]
        status = ("certified" if f["standing"] == OK else "suspended" if any(c["status"] in ("suspended", "revoked") for c in certs)
                  else "expired" if any(c["status"] == "expired" for c in certs) else "not_certified")
        out.append({"org_id": f["org_id"], "name": f["name"], "role": f["role"], "state": f["state"], "status": status,
                    "certs": certs, "last_inspection": {"date": last["date"], "result": last["result"]} if last else None,
                    "inspection_due": f.get("audit_due"),
                    "species": sorted({s for c in certs if c["status"] == "active" for s in c["scope"]})})
    out.sort(key=lambda x: (x["status"] != "certified", x["name"]))
    return out
