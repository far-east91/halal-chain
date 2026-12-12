"""HalalChain POC server (Python stdlib + cryptography + segno).

Public:  /            consumer verification page   /v/<code>  same, opened from a QR
         /api/verify/<code>, /api/qr?code=&base=, /api/products
Staff:   /login       sign-in page (session cookie; HTTP Basic also accepted for scripts)
         /portal      dashboard / authority / slaughterhouse / processor / ledger explorer
         /api/portal/*  (login required when HC_PASS is set)
"""
import argparse
import base64
import io
import json
import mimetypes
import os
import re
import sys
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import segno

import contracts as C
from auth import COOKIE, SESSION_HOURS, Auth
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
AUTH = None  # set in main() once the data directory exists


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

    def ip(self):
        ip = self.client_address[0]
        if ip in ("127.0.0.1", "::1"):  # behind the local reverse proxy (nginx, maybe Cloudflare)
            ip = (self.headers.get("CF-Connecting-IP") or self.headers.get("X-Real-IP") or ip).strip()
        return ip[:64]

    def https(self):
        return self.headers.get("X-Forwarded-Proto") == "https" or '"https"' in (self.headers.get("CF-Visitor") or "")

    def redirect(self, to, cookie=None):
        self.send(302, b"", "text/plain", extra={"Location": to, **({"Set-Cookie": cookie} if cookie else {})})

    def cookie(self, value, max_age):
        return f"{COOKIE}={value}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Lax" + ("; Secure" if self.https() else "")

    def current_user(self):
        if not AUTH.enabled:
            return "admin"
        u = AUTH.session_user(self.headers.get("Cookie"))
        if u:
            return u
        h = self.headers.get("Authorization", "")         # scripts / curl
        if h.startswith("Basic "):
            try:
                bu, _, bp = base64.b64decode(h[6:]).decode().partition(":")
                if not AUTH.locked(self.ip(), bu) and AUTH.check_password(bu, bp):
                    return bu
                AUTH.failed(self.ip(), bu)
            except Exception:
                pass
        return None

    def authed(self, page=False):
        self.user = self.current_user()
        if self.user:
            return True
        if page:
            self.redirect("/login?next=" + self.path)
        else:
            self.send(401, {"error": "login required"})
        return False

    def login(self):
        try:
            data = self.body(10_000)
        except ValueError:
            return self.send(400, {"error": "bad request"})
        user, pw, ip = str(data.get("username", ""))[:64].strip(), str(data.get("password", ""))[:256], self.ip()
        if not AUTH.enabled:
            return self.send(200, {"ok": True})
        if AUTH.locked(ip, user):
            AUTH.log("login.blocked", user, ip)
            return self.send(429, {"error": "Too many failed attempts. Please wait 15 minutes and try again."})
        if not AUTH.check_password(user, pw):
            AUTH.failed(ip, user)
            AUTH.log("login.failed", user, ip)
            return self.send(401, {"error": "Wrong username or password."})
        AUTH.cleared(ip, user)
        AUTH.log("login.ok", user, ip)
        self.send(200, {"ok": True}, extra={"Set-Cookie": self.cookie(AUTH.make_session(user), SESSION_HOURS * 3600)})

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
        if p in ("/login", "/login/"):
            if self.current_user() and AUTH.enabled:
                return self.redirect("/portal")
            return self.static("login.html")
        if p == "/logout":
            u = AUTH.session_user(self.headers.get("Cookie"))
            if u:
                AUTH.log("logout", u, self.ip())
            return self.redirect("/login?bye=1", self.cookie("", 0))
        if p in ("/portal", "/portal/"):
            if self.authed(page=True):
                self.static("portal.html")
            return
        if p.startswith("/api/portal/"):
            if not self.authed():
                return
            return self.portal_get(p[len("/api/portal/"):])
        self.send(404, {"error": "not found"})

    def do_POST(self):
        p = urlparse(self.path).path
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):   # no cross-site form posts
            return self.send(403, {"error": "cross-site request refused"})
        if p == "/api/login":
            return self.login()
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
        if what == "me":
            return self.send(200, {"user": self.user, "login": AUTH.enabled, "session_hours": SESSION_HOURS})
        if what == "dashboard":
            return self.send(200, self.dashboard(chain, problems, st))
        if what == "chain":
            return self.send(200, {"blocks": list(reversed(chain)), "integrity": problems})
        self.send(404, {"error": "not found"})

    def dashboard(self, chain, problems, st):
        today = date.today()
        soon, near = today + timedelta(days=60), today + timedelta(days=30)
        name = lambda o: st.orgs.get(o, {}).get("name") or (st.authority["name"] if o == st.authority["org_id"] else o)
        alerts = []   # level, title, detail, tab
        def alert(level, title, detail="", tab="authority"):
            alerts.append({"level": level, "title": title, "detail": detail, "tab": tab})
        for p_ in problems:
            alert("fail", "Ledger tampering detected — writes are frozen", p_, "ledger")
        fac = C.facility_summary(st, today)
        for f in fac:
            if f["standing"] == "n/a":
                continue
            au = C.check_audit(st, f["org_id"], today)
            if au["status"] != C.OK:
                alert("fail", f"{f['name']}: inspection problem", au["detail"])
            elif f.get("audit_due") and C.d(f["audit_due"]) <= near:
                alert("warn", f"{f['name']}: halal inspection due by {f['audit_due']}", "Schedule the next inspection before it lapses.")
            for c in f["certs"]:
                if c["status"] in ("suspended", "revoked", "expired"):
                    alert("fail", f"{f['name']}: certificate {c['cert_no']} {c['status']}", f"Scope {', '.join(c['scope'])}, valid to {c['valid_to']}")
                elif c["status"] == "active" and C.d(c["valid_to"]) <= soon:
                    alert("warn", f"{f['name']}: certificate {c['cert_no']} expires {c['valid_to']}",
                          f"{(C.d(c['valid_to']) - today).days} days left — renewal needed.")
        sms = []
        for m in st.slaughtermen.values():
            vt = C.d(m["valid_to"])
            files = {k: FILES.check(m.get(k + "_hash")) for k in ("photo", "cert_doc")}
            status = "fail" if vt < today or "altered" in files.values() else "warn" if vt <= soon else "ok"
            if vt < today:
                alert("fail", f"Slaughterman {m['name']} ({m['slaughterman_id']}): licence expired {m['valid_to']}", "Cannot be named on new slaughter batches.")
            elif vt <= soon:
                alert("warn", f"Slaughterman {m['name']} ({m['slaughterman_id']}): licence expires {m['valid_to']}", f"{(vt - today).days} days left.")
            for k, v in files.items():
                if v == "altered":
                    alert("fail", f"Slaughterman {m['name']}: {'photo' if k == 'photo' else 'certificate'} file was altered", "It no longer matches its ledger fingerprint and is not shown.")
            sms.append({"id": m["slaughterman_id"], "name": m["name"], "facility": name(m["org_id"]), "valid_to": m["valid_to"],
                        "status": status, "photo_hash": m.get("photo_hash") if files["photo"] == "ok" else None})
        lots = []
        for k, v in st.items.items():
            if v["kind"] != "lot":
                continue
            r = C.verify_item(st, k, today)
            lots.append({"code": k, "name": v.get("product_name"), "maker": name(v["org_id"]), "holder": name(C.holder(st, k)),
                         "date": C.item_date(v), "status": r["status"]})
            if r["status"] == C.FAIL:
                alert("fail", f"{k} {v.get('product_name') or ''} shows NOT VERIFIED to consumers", "Consider recalling or relabelling this lot.", "process")
        lots.sort(key=lambda x: x["date"], reverse=True)
        recent = []
        for b in reversed(chain[-8:]):
            tx = b["txs"][0] if b.get("txs") else None
            if not tx:
                continue
            try:
                title, sub = C._describe(st, tx)
            except Exception:
                title, sub = tx["type"], ""
            recent.append({"block": b["index"], "time": b["timestamp"], "type": tx["type"], "title": title, "sub": sub, "actor": name(tx["actor"])})
        last, rows = AUTH.recent_log(8)
        day_ago = (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")
        alerts.sort(key=lambda a: a["level"] != "fail")
        producing = [f for f in fac if f["standing"] != "n/a"]
        return {
            "today": str(today), "user": self.user,
            "kpi": {
                "facilities_ok": sum(f["standing"] == C.OK for f in producing), "facilities": len(producing),
                "partners": len(fac) - len(producing),
                "lots": len(lots), "lots_ok": sum(l["status"] == C.OK for l in lots),
                "lots_warn": sum(l["status"] == C.WARN for l in lots), "lots_fail": sum(l["status"] == C.FAIL for l in lots),
                "slaughtermen": len(sms), "slaughtermen_ok": sum(s_["status"] == "ok" for s_ in sms),
                "batches": sum(v["kind"] == "batch" for v in st.items.values()),
                "height": len(chain), "integrity_ok": not problems,
                "last_block": chain[-1]["timestamp"] if chain else None,
                "alerts_fail": sum(a["level"] == "fail" for a in alerts), "alerts_warn": sum(a["level"] == "warn" for a in alerts),
            },
            "alerts": alerts, "lots": lots, "slaughtermen": sms, "recent": recent,
            "access": {"recent": last, "failed_24h": sum(r_["event"] in ("login.failed", "login.blocked") and r_["t"] >= day_ago for r_ in rows),
                       "ok_24h": sum(r_["event"] == "login.ok" and r_["t"] >= day_ago for r_ in rows)},
        }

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
    global AUTH
    AUTH = Auth(DATA, USER, PASS)
    if not os.path.exists(LED.file):
        S.seed(DATA)
        print("Seeded demo network")
    if not PASS:
        print("WARNING: HC_PASS not set — staff portal is open to anyone who can reach this port")
    print(f"HalalChain POC on http://{a.host}:{a.port}  (portal: /portal)")
    ThreadingHTTPServer((a.host, a.port), H).serve_forever()


if __name__ == "__main__":
    main()
