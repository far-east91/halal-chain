"""HalalChain POC server (Python stdlib + cryptography + segno).

Public:  /            consumer verification page   /v/<code>  same, opened from a QR
         /api/verify/<code>, /api/qr?code=&base=, /api/products
Staff:   /portal      authority / slaughterhouse / processor / ledger explorer
         /api/portal/*  (HTTP Basic auth when HC_PASS is set)
"""
import argparse
import base64
import hmac
import io
import json
import mimetypes
import os
import re
import sys
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import segno

import contracts as C
import seed as S
from files import FileStore
from ledger import Keystore, Ledger, make_tx

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
DATA = os.environ.get("HC_DATA", os.path.join(HERE, "..", "data"))
USER, PASS = os.environ.get("HC_USER", "admin"), os.environ.get("HC_PASS", "")
LED = Ledger(DATA)
FILES = FileStore(os.path.join(DATA, "files"))
# Slaughterman photo & certificate on the public scan page (personal data: PDPA). Set 0 for staff-only.
PUBLIC_PERSON_DOCS = os.environ.get("HC_PUBLIC_PERSON_DOCS", "1") == "1"
CODE_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def snapshot():
    chain = LED.load()
    return chain, LED.check_integrity(chain)


class H(BaseHTTPRequestHandler):
    server_version = "HalalChain/0.1"

    def log_message(self, fmt, *a):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % a))

    # ---- helpers
    def send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body, ensure_ascii=False, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def static(self, name):
        path = os.path.realpath(os.path.join(STATIC, name))
        if not path.startswith(os.path.realpath(STATIC) + os.sep) or not os.path.isfile(path):
            return self.send(404, {"error": "not found"})
        with open(path, "rb") as fh:
            self.send(200, fh.read(), mimetypes.guess_type(path)[0] or "application/octet-stream")

    def authed(self):
        if not PASS:
            return True
        h = self.headers.get("Authorization", "")
        if h.startswith("Basic "):
            try:
                u, _, p = base64.b64decode(h[6:]).decode().partition(":")
                if hmac.compare_digest(u, USER) and hmac.compare_digest(p, PASS):
                    return True
            except Exception:
                pass
        self.send(401, {"error": "login required"}, extra={"WWW-Authenticate": 'Basic realm="HalalChain portal"'})
        return False

    def body(self, limit=100_000):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError("body too large")
        return json.loads(self.rfile.read(n) or b"{}")

    # ---- routing
    def do_GET(self):
        u = urlparse(self.path)
        p, q = u.path, parse_qs(u.query)
        if p == "/" or p.startswith("/v/"):
            return self.static("index.html")
        if p.startswith("/static/"):
            return self.static(p[len("/static/"):])
        if p.startswith("/api/verify/"):
            code = unquote(p[len("/api/verify/"):]).strip().upper()
            if not CODE_RE.match(code):
                return self.send(400, {"error": "invalid code"})
            chain, problems = snapshot()
            r = C.verify_product(chain, problems, code)
            self.attach_docs(r)
            return self.send(200, r)
        if p.startswith("/files/"):
            if not PUBLIC_PERSON_DOCS and not self.authed():
                return
            got = FILES.get(p[len("/files/"):])
            if not got:
                return self.send(404, {"error": "not found"})
            data, ctype, ok = got
            if not ok:
                return self.send(409, {"error": "file no longer matches its ledger hash"})
            return self.send(200, data, ctype, extra={
                "Content-Security-Policy": "default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox",
                "Content-Disposition": "inline", "Cache-Control": "public, max-age=86400, immutable"})
        if p == "/api/products":
            chain, _ = snapshot()
            st = C.build_state(chain)
            return self.send(200, [{"code": k, "name": v["product_name"]} for k, v in st.items.items() if v["kind"] == "lot"])
        if p == "/api/qr":
            code = (q.get("code") or [""])[0]
            base = (q.get("base") or [""])[0].rstrip("/")
            if not CODE_RE.match(code) or not re.match(r"^https?://[A-Za-z0-9.:\-\[\]]+$", base):
                return self.send(400, {"error": "bad params"})
            buf = io.BytesIO()
            segno.make(f"{base}/v/{code}", error="m").save(buf, kind="svg", scale=6, border=2)
            return self.send(200, buf.getvalue(), "image/svg+xml")
        if p in ("/portal", "/portal/"):
            if self.authed():
                self.static("portal.html")
            return
        if p.startswith("/api/portal/"):
            if not self.authed():
                return
            return self.portal_get(p[len("/api/portal/"):])
        self.send(404, {"error": "not found"})

    def do_POST(self):
        p = urlparse(self.path).path
        if not p.startswith("/api/portal/"):
            return self.send(404, {"error": "not found"})
        if not self.authed():
            return
        action = p[len("/api/portal/"):]
        try:
            data = self.body(5_000_000 if action == "upload" else 100_000)
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        if action == "upload":
            try:
                raw = base64.b64decode(str(data.get("data", "")), validate=True)
                return self.send(200, {"hash": FILES.put(raw, str(data.get("type", "")))})
            except (ValueError, TypeError) as e:
                return self.send(400, {"error": str(e) or "bad file"})
        if action == "tx":
            return self.submit(data)
        if action == "tamper":
            return self.tamper(data)
        if action == "reset":
            with LED.lock:
                S.seed(DATA)
            return self.send(200, {"ok": True})
        self.send(404, {"error": "not found"})

    # ---- portal
    def attach_docs(self, r):
        """Mark each slaughterman's photo / certificate as ok / altered / missing vs. its on-chain hash."""
        def walk(n):
            sm = n.get("slaughterman")
            if sm:
                sm["photo_status"], sm["cert_doc_status"] = FILES.check(sm.get("photo_hash")), FILES.check(sm.get("cert_doc_hash"))
                if not PUBLIC_PERSON_DOCS:
                    sm["photo_hash"] = sm["cert_doc_hash"] = None
                    sm["restricted"] = True
            for i in n["inputs"]:
                walk(i)
        if r.get("journey"):
            walk(r["journey"])

    def portal_get(self, what):
        chain, problems = snapshot()
        st = C.build_state(chain)
        if what == "state":
            items = []
            for k, v in st.items.items():
                items.append({"id": k, "kind": v["kind"], "org_id": v["org_id"], "holder": C.holder(st, k),
                              "date": C.item_date(v), "species": v.get("species"), "product_name": v.get("product_name"),
                              "inputs": v.get("inputs", []), "block": v["block"]})
            return self.send(200, {
                "authority": st.authority, "today": str(date.today()),
                "facilities": C.facility_summary(st, date.today()),
                "slaughtermen": [{**s_, "photo_status": FILES.check(s_.get("photo_hash")), "cert_doc_status": FILES.check(s_.get("cert_doc_hash"))}
                                 for s_ in st.slaughtermen.values()], "items": items,
                "config": {"max_audit_age_days": C.MAX_AUDIT_AGE_DAYS, "max_recording_delay_days": C.MAX_RECORDING_DELAY_DAYS,
                           "species": C.SPECIES, "scopes": C.SCOPES, "roles": C.ROLES},
                "integrity": problems, "height": len(chain)})
        if what == "chain":
            return self.send(200, {"blocks": list(reversed(chain)), "integrity": problems})
        self.send(404, {"error": "not found"})

    def submit(self, data):
        actor, typ, payload = data.get("actor"), data.get("type"), data.get("payload") or {}
        if not isinstance(payload, dict) or not isinstance(actor, str) or not isinstance(typ, str):
            return self.send(400, {"error": "bad request"})
        payload = {k: (v.strip() if isinstance(v, str) else v) for k, v in payload.items()}
        with LED.lock:
            chain, problems = snapshot()
            if problems:
                return self.send(409, {"error": "Ledger integrity check failed — writes are frozen until the node is restored."})
            st = C.build_state(chain)
            # Simulated wallets: the node holds each org's key. Unknown actors get no key.
            if actor != st.authority["org_id"] and actor not in st.orgs:
                return self.send(400, {"error": "Unknown actor"})
            if typ == "REGISTER_ORG":
                oid = str(payload.get("org_id", "")).upper()
                if not CODE_RE.match(oid):
                    return self.send(400, {"error": "Organisation ID: letters, digits, - . _ only"})
                if oid in st.orgs or LED.keys.has(oid):
                    return self.send(400, {"error": "Organisation ID already registered"})
                payload["org_id"] = oid
                payload["pubkey"] = Keystore.pub_b64(LED.keys.get_or_create(oid))
            for f in ("batch_id", "lot_id", "cert_no", "audit_id", "slaughterman_id"):
                if f in payload:
                    payload[f] = str(payload[f]).upper()
                    if not CODE_RE.match(payload[f]):
                        return self.send(400, {"error": f"{f}: letters, digits, - . _ only"})
            if "head_count" in payload:
                try:
                    payload["head_count"] = int(payload["head_count"])
                except (TypeError, ValueError):
                    return self.send(400, {"error": "Head count must be a number"})
            if "units" in payload and payload["units"] not in (None, ""):
                try:
                    payload["units"] = int(payload["units"])
                except (TypeError, ValueError):
                    return self.send(400, {"error": "Units must be a number"})
            tx = make_tx(LED.keys.get_or_create(actor), actor, typ, payload)
            try:
                C.validate_tx(st, tx)
            except C.Rejected as e:
                if typ == "REGISTER_ORG":
                    os.remove(LED.keys._file(payload["org_id"]))
                return self.send(400, {"error": str(e)})
            blk = LED.append(chain, tx)
        self.send(200, {"ok": True, "block": blk["index"], "hash": blk["hash"], "tx_id": tx["tx_id"]})

    def tamper(self, data):
        """DEMO ONLY: edit a stored block on disk, as a rogue DB admin would."""
        with LED.lock:
            chain = LED.load()
            idx = data.get("block")
            if not isinstance(idx, int) or not 0 < idx < len(chain):
                return self.send(400, {"error": "bad block"})
            p = chain[idx]["txs"][0]["payload"]
            changed = None
            for f in ("slaughter_date", "process_date", "date", "effective_date", "valid_to"):
                if f in p:
                    old = p[f]
                    p[f] = str(date.fromisoformat(old) + __import__("datetime").timedelta(days=-30))
                    changed = f"{f}: {old} → {p[f]}"
                    break
            if "result" in p:
                p["result"], changed = "PASS", f"result: → PASS"
            if not changed:
                p["_tampered"], changed = True, "added a field"
            LED.save(chain)
        self.send(200, {"ok": True, "changed": changed})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--host", default="0.0.0.0")
    a = ap.parse_args()
    os.makedirs(DATA, exist_ok=True)
    if not os.path.exists(LED.file):
        S.seed(DATA)
        print("Seeded demo network")
    if not PASS:
        print("WARNING: HC_PASS not set — staff portal is open to anyone who can reach this port")
    print(f"HalalChain POC on http://{a.host}:{a.port}  (portal: /portal)")
    ThreadingHTTPServer((a.host, a.port), H).serve_forever()


if __name__ == "__main__":
    main()
