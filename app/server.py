"""HalalChain POC server (Python stdlib + cryptography + segno).

Public:  /            consumer verification page   /v/<code>  same, opened from a QR
         /api/verify/<code>, /api/qr?code=&base=, /api/products
Staff:   /login       sign-in page (session cookie; HTTP Basic also accepted for scripts)
         /portal      dashboard / authority / slaughterhouse / processor / ledger / users (by role)
         /portal/labels  printable sheet of per-pack QR labels
         /api/portal/*  (login required once any account exists)
"""
import argparse
import base64
import hashlib
import io
import json
import mimetypes
import os
import re
import sys
from datetime import date, datetime, timedelta
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import segno

import contracts as C
from auth import COOKIE, ROLES, SESSION_HOURS, Auth
from labels import Labels
from reports import CATEGORIES, STATUSES, Reports, sniff
import reports as RP
import seed as S
from files import FileStore
from ledger import Keystore, Ledger, make_tx

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
_VER = {}


def asset_version(name):
    """Short content hash for /static/<name>, so pages link to style.css?v=<hash>.
    Cloudflare/browsers may cache static files for hours; a new hash forces a fresh copy."""
    path = os.path.join(STATIC, name)
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return None
    hit = _VER.get(name)
    if not hit or hit[0] != mt:
        with open(path, "rb") as fh:
            hit = _VER[name] = (mt, hashlib.sha256(fh.read()).hexdigest()[:10])
    return hit[1]


def versioned(html):
    def sub(m):
        v = asset_version(m[1])
        return f'"/static/{m[1]}?v={v}"' if v else m[0]
    return re.sub(r'"/static/([\w.-]+)"', sub, html)
DATA = os.environ.get("HC_DATA", os.path.join(HERE, "..", "data"))
USER, PASS = os.environ.get("HC_USER", "admin"), os.environ.get("HC_PASS", "")
LED = Ledger(DATA)
FILES = FileStore(os.path.join(DATA, "files"))
# Slaughterman photo & certificate on the public scan page (personal data: PDPA). Set 0 for staff-only.
# Slaughterman photos / certificate scans are personal data (PDPA): staff-only unless HC_PUBLIC_PERSON_DOCS=1.
PUBLIC_PERSON_DOCS = os.environ.get("HC_PUBLIC_PERSON_DOCS", "0") == "1"
CODE_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
AUTH = LABELS = REPORTS = None  # set in main() once the data directory exists
FACILITY_TX = {"SLAUGHTER_BATCH", "PROCESS_LOT", "TRANSFER", "RECALL_ITEM"}
OPEN_USER = {"username": "admin", "name": "Administrator", "role": "admin", "org_id": None, "must_change": False}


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
        if "Cache-Control" not in (extra or {}):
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
            body = fh.read()
        if path.endswith(".html"):
            body = versioned(body.decode("utf-8")).encode("utf-8")
        self.send(200, body, mimetypes.guess_type(path)[0] or "application/octet-stream")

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
            return OPEN_USER
        u = AUTH.session_user(self.headers.get("Cookie"))
        if u:
            return u
        h = self.headers.get("Authorization", "")         # scripts / curl
        if h.startswith("Basic "):
            try:
                bu, _, bp = base64.b64decode(h[6:]).decode().partition(":")
                if not AUTH.locked(self.ip(), bu):
                    u = AUTH.check_password(bu, bp)
                    if u and not u.get("must_change"):
                        return u
                AUTH.failed(self.ip(), bu)
            except Exception:
                pass
        return None

    def authed(self, page=False, allow_must_change=False):
        self.user = self.current_user()
        if self.user and (allow_must_change or not self.user.get("must_change")):
            return True
        if page:
            self.redirect("/login?change=1" if self.user else "/login?next=" + self.path)
        elif self.user:
            self.send(403, {"error": "Please set a new password first.", "must_change": True})
        else:
            self.send(401, {"error": "login required"})
        return False

    def can(self, perm, actor=None, typ=None, st=None):
        role = self.user["role"]
        if role == "admin":
            return True
        if perm == "write":
            if role == "authority":
                return actor == st.authority["org_id"]
            return role == "facility" and actor == self.user.get("org_id") and typ in FACILITY_TX
        if perm == "upload":
            return role == "authority"
        if perm == "reports":           # read consumer reports (they can hold a phone number)
            return role in ("authority", "viewer")
        if perm == "reports_edit":
            return role == "authority"
        return False

    def deny(self, why="Your account does not have permission for this."):
        return self.send(403, {"error": why})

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
        u = AUTH.check_password(user, pw)
        if not u:
            AUTH.failed(ip, user)
            AUTH.log("login.failed", user, ip)
            return self.send(401, {"error": "Wrong username or password."})
        AUTH.cleared(ip, user)
        AUTH.touch_login(u["username"])
        AUTH.log("login.ok", u["username"], ip)
        self.send(200, {"ok": True, "must_change": u.get("must_change", False)},
                  extra={"Set-Cookie": self.cookie(AUTH.make_session(u["username"]), SESSION_HOURS * 3600)})

    def change_password(self, data):
        try:
            AUTH.set_password(self.user["username"], str(data.get("old", "")), str(data.get("new", "")))
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        AUTH.log("password.change", self.user["username"], self.ip())
        self.send(200, {"ok": True}, extra={"Set-Cookie": self.cookie(AUTH.make_session(self.user["username"]), SESSION_HOURS * 3600)})

    def users_post(self, data):
        if not self.can("admin"):
            return self.deny()
        action, name = data.get("action"), str(data.get("username", "")).strip().lower()
        st = C.build_state(LED.load())
        org = data.get("org_id") or None
        if data.get("role") == "facility" and org not in st.orgs:
            return self.send(400, {"error": "Choose the organisation this person works for"})
        try:
            if action == "create":
                temp = AUTH.create(name, str(data.get("name", "")), str(data.get("role", "")), org)
                AUTH.log("user.create", self.user["username"], self.ip(), f"{name} as {data.get('role')}{' @' + org if org else ''}")
                return self.send(200, {"ok": True, "temp_password": temp})
            if name == self.user["username"] and (data.get("active") is False or action == "reset"):
                return self.send(400, {"error": "You can't disable or reset your own account here. Use Change password."})
            if action == "update":
                ch = {k: data[k] for k in ("name", "role", "active") if k in data}
                if "role" in data:
                    ch["org_id"] = org
                AUTH.update(name, **ch)
                AUTH.log("user.update", self.user["username"], self.ip(), f"{name}: " + ", ".join(f"{k}={v}" for k, v in ch.items()))
                return self.send(200, {"ok": True})
            if action == "reset":
                temp = AUTH.update(name, reset_password=True)
                AUTH.log("user.reset", self.user["username"], self.ip(), name)
                return self.send(200, {"ok": True, "temp_password": temp})
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        self.send(400, {"error": "unknown action"})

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
        if p in ("/directory", "/directory/"):
            return self.static("directory.html")
        if p == "/api/directory":
            chain, _ = snapshot()
            return self.send(200, {"today": str(date.today()), "facilities": C.directory(C.build_state(chain), date.today())})
        if p.startswith("/api/verify/"):
            code = unquote(p[len("/api/verify/"):]).strip().upper()
            if not CODE_RE.match(code):
                return self.send(400, {"error": "invalid code"})
            chain, problems = snapshot()
            r = C.verify_product(chain, problems, code)
            self.attach_docs(r)
            if r.get("journey"):
                self.label_check(r, code, q)
            return self.send(200, r)
        if p == "/api/demo-labels":
            st = C.build_state(LED.load())
            if "HC-1001" not in st.items:
                return self.send(200, [])
            return self.send(200, [{"text": "HC-1001 pack #3 · genuine label", "href": LABELS.url("", "HC-1001", 3)},
                                   {"text": "HC-1001 pack #7 · copied label (demo)", "href": LABELS.url("", "HC-1001", 7)},
                                   {"text": "HC-1001 pack #9 · forged security code", "href": "/v/HC-1001?s=9&k=aaaaaaaaaa"}])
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
                "Content-Disposition": "inline",
                "Cache-Control": "public, max-age=86400, immutable" if PUBLIC_PERSON_DOCS else "private, no-store",
                **({} if PUBLIC_PERSON_DOCS else {"Vary": "Cookie"})})
        if p == "/api/products":
            chain, _ = snapshot()
            st = C.build_state(chain)
            return self.send(200, [{"code": k, "name": v["product_name"], "featured": k in S.FEATURED} for k, v in st.items.items() if v["kind"] == "lot"])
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
                AUTH.log("logout", u["username"], self.ip())
            return self.redirect("/login?bye=1", self.cookie("", 0))
        if p in ("/portal", "/portal/"):
            if self.authed(page=True):
                self.static("portal.html")
            return
        if p == "/portal/labels":
            if self.authed(page=True):
                self.label_sheet(q)
            return
        if p.startswith("/portal/report-photo/"):
            if not self.authed():
                return
            if not self.can("reports"):
                return self.deny()
            got = REPORTS.photo(p.rsplit("/", 1)[1])
            if not got:
                return self.send(404, {"error": "not found"})
            return self.send(200, got[0], got[1], extra={
                "Content-Security-Policy": "default-src 'none'; img-src data:; sandbox", "Content-Disposition": "inline"})
        if p.startswith("/api/portal/"):
            if not self.authed(allow_must_change=p == "/api/portal/me"):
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
        if p == "/api/report":
            return self.report()
        if not p.startswith("/api/portal/"):
            return self.send(404, {"error": "not found"})
        action = p[len("/api/portal/"):]
        if not self.authed(allow_must_change=action == "password"):
            return
        try:
            data = self.body(5_000_000 if action == "upload" else 100_000)
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        if action == "password":
            return self.change_password(data)
        if action == "users":
            return self.users_post(data)
        if action == "reports":
            if not self.can("reports_edit"):
                return self.deny("Only the halal authority can update reports.")
            try:
                REPORTS.update(int(data.get("id")), str(data.get("status")), str(data.get("note") or ""), self.user["username"])
            except (TypeError, ValueError) as e:
                return self.send(400, {"error": str(e)})
            AUTH.log("report.update", self.user["username"], self.ip(), f"#{data.get('id')} → {data.get('status')}")
            return self.send(200, {"ok": True})
        if action == "upload":
            if not self.can("upload"):
                return self.deny()
            try:
                raw = base64.b64decode(str(data.get("data", "")), validate=True)
                return self.send(200, {"hash": FILES.put(raw, str(data.get("type", "")))})
            except (ValueError, TypeError) as e:
                return self.send(400, {"error": str(e) or "bad file"})
        if action == "tx":
            return self.submit(data)
        if action in ("tamper", "reset") and not self.can("admin"):
            return self.deny("Only an administrator can run the tamper test or reset the demo.")
        if action == "tamper":
            return self.tamper(data)
        if action == "reset":
            with LED.lock:
                demo_reset()
            AUTH.log("demo.reset", self.user["username"], self.ip())
            return self.send(200, {"ok": True})
        self.send(404, {"error": "not found"})

    # ---- portal
    def attach_docs(self, r):
        """Mark each slaughterman's photo / certificate as ok / altered / missing vs. its on-chain hash."""
        staff = PUBLIC_PERSON_DOCS or (AUTH.enabled and AUTH.session_user(self.headers.get("Cookie")))

        def walk(n):
            sm = n.get("slaughterman")
            if sm:
                sm["photo_status"], sm["cert_doc_status"] = FILES.check(sm.get("photo_hash")), FILES.check(sm.get("cert_doc_hash"))
                if not staff:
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
                              "inputs": v.get("inputs", []), "block": v["block"], "units": v.get("units"),
                              "capacity_kg": C.capacity_kg(v), "used_kg": st.used.get(k, 0), "left_kg": C.remaining_kg(st, k)})
            return self.send(200, {
                "authority": st.authority, "today": str(date.today()),
                "facilities": C.facility_summary(st, date.today()),
                "slaughtermen": [{**s_, "photo_status": FILES.check(s_.get("photo_hash")), "cert_doc_status": FILES.check(s_.get("cert_doc_hash"))}
                                 for s_ in st.slaughtermen.values()], "items": items,
                "config": {"yield_kg": C.YIELD_KG, "max_audit_age_days": C.MAX_AUDIT_AGE_DAYS, "max_recording_delay_days": C.MAX_RECORDING_DELAY_DAYS,
                           "species": C.SPECIES, "scopes": C.SCOPES, "roles": C.ROLES},
                "recalls": {k: v["reason"] for k, v in st.recalls.items()},
                "integrity": problems, "height": len(chain)})
        if what == "me":
            u = self.user
            org = st.orgs.get(u.get("org_id") or "", {})
            return self.send(200, {"user": u["username"], "name": u.get("name"), "role": u["role"], "role_label": ROLES.get(u["role"]),
                                   "org_id": u.get("org_id"), "org_name": org.get("name"), "org_role": org.get("role"),
                                   "authority_id": st.authority["org_id"], "must_change": u.get("must_change", False),
                                   "login": AUTH.enabled, "session_hours": SESSION_HOURS})
        if what == "users":
            if not self.can("admin"):
                return self.deny()
            log, _ = AUTH.recent_log(60)
            return self.send(200, {"users": AUTH.list_users(), "roles": ROLES, "log": log,
                                   "orgs": [{"org_id": o["org_id"], "name": o["name"], "role": o["role"]} for o in st.orgs.values()]})
        if what == "dashboard":
            return self.send(200, self.dashboard(chain, problems, st))
        if what.startswith("summary"):
            if not self.can("reports"):
                return self.deny()
            return self.send(200, self.exec_summary(st, parse_qs(urlparse(self.path).query)))
        if what == "trends":       # small charts on the dashboard: network-wide, last 8 weeks
            if not self.can("reports"):
                return self.deny()
            return self.send(200, self.exec_summary(st, {"days": ["56"]}, compact=True))
        if what == "reports":
            if not self.can("reports"):
                return self.deny()
            return self.send(200, {"reports": REPORTS.list(), "counts": REPORTS.counts(), "statuses": STATUSES,
                                   "can_edit": self.can("reports_edit")})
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
            rc = C.recall_of(st, r)
            lots.append({"code": k, "name": v.get("product_name"), "maker": name(v["org_id"]), "holder": name(C.holder(st, k)),
                         "date": C.item_date(v), "status": "recalled" if rc else r["status"], "units": v.get("units"),
                         "recall": rc and rc["reason"]})
            if r["status"] == C.FAIL and not rc:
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
            recent.append({"block": b["index"], "time": b["timestamp"], "type": tx["type"], "title": title, "sub": sub, "actor": name(tx["actor"]),
                           "entered_by": tx["payload"].get("entered_by")})
        lab = LABELS.summary(7)
        for x in lab["suspicious"]:
            alert("fail", f"Possible copied label: {x['code']} pack #{x['serial']} checked on {x['devices']} different phones",
                  f"First {x['first'][:16].replace('T', ' ')}, last {x['last'][:16].replace('T', ' ')}. Inspect shops selling this lot.", "process")
        rcount = REPORTS.counts()
        if self.can("reports"):
            new = [x for x in REPORTS.list(200) if x["status"] == "new"]
            if new:
                latest = "; ".join(f"#{x['id']} {x['code']} ({x['category_label'].lower()})" for x in new[:3])
                alert("warn", f"{len(new)} new consumer report{'s' if len(new) > 1 else ''} to review",
                      f"Latest: {latest}{' …' if len(new) > 3 else ''}", "reports")
        last, rows = AUTH.recent_log(8, ("login", "logout"))
        day_ago = (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")
        alerts.sort(key=lambda a: a["level"] != "fail")
        producing = [f for f in fac if f["standing"] != "n/a"]
        return {
            "today": str(today), "user": self.user.get("name") or self.user["username"],
            "kpi": {
                "facilities_ok": sum(f["standing"] == C.OK for f in producing), "facilities": len(producing),
                "partners": len(fac) - len(producing),
                "lots": len(lots), "lots_ok": sum(l["status"] == C.OK for l in lots),
                "lots_warn": sum(l["status"] == C.WARN for l in lots), "lots_fail": sum(l["status"] == C.FAIL for l in lots),
                "lots_recalled": sum(l["status"] == "recalled" for l in lots),
                "slaughtermen": len(sms), "slaughtermen_ok": sum(s_["status"] == "ok" for s_ in sms),
                "batches": sum(v["kind"] == "batch" for v in st.items.values()),
                "height": len(chain), "integrity_ok": not problems,
                "last_block": chain[-1]["timestamp"] if chain else None,
                "reports_new": rcount["new"], "reports_open": rcount["new"] + rcount["investigating"],
                "alerts_fail": sum(a["level"] == "fail" for a in alerts), "alerts_warn": sum(a["level"] == "warn" for a in alerts),
            },
            "alerts": alerts, "lots": lots, "slaughtermen": sms, "recent": recent, "labels": lab,
            "access": {"recent": last, "failed_24h": sum(r_["event"] in ("login.failed", "login.blocked") and r_["t"] >= day_ago for r_ in rows),
                       "ok_24h": sum(r_["event"] == "login.ok" and r_["t"] >= day_ago for r_ in rows)},
        }

    def exec_summary(self, st, q, compact=False):
        """Aggregates for the executive summary: production, consumer results, scans, reports, facilities.
        Weekly buckets for periods over a month, daily otherwise. Optional org filter."""
        today = date.today()
        try:
            days = max(7, min(365, int((q.get("days") or ["90"])[0])))
        except ValueError:
            days = 90
        org = (q.get("org") or [""])[0]
        producing = {o["org_id"]: o for o in st.orgs.values() if o["role"] in C.CERT_ROLES}
        if org and org not in producing:
            org = ""
        start, weekly = today - timedelta(days=days - 1), days > 31
        prev = start - timedelta(days=days)
        b0 = (lambda d_: d_ - timedelta(days=d_.weekday())) if weekly else (lambda d_: d_)
        keys, cur = [], b0(start)
        while cur <= today:
            keys.append(str(cur))
            cur += timedelta(days=7 if weekly else 1)
        ix = {k: i for i, k in enumerate(keys)}
        n = len(keys)
        bi = lambda d_: ix.get(str(b0(d_)))  # noqa: E731
        name = lambda o: st.orgs.get(o, {}).get("name", o)  # noqa: E731

        species = [sp for sp in C.SPECIES if any(v["kind"] == "batch" and v["species"] == sp for v in st.items.values())]
        meat = {sp: [0.0] * n for sp in species}
        heads = {sp: [0] * n for sp in species}
        res_keys = ["ok", "warn", "fail", "recalled"]
        results = {k: [0] * n for k in res_keys}
        packs = [0] * n
        k_now = {"head": 0, "meat_kg": 0.0, "packs": 0, "lots": 0, "lots_good": 0, "batches": 0}
        k_prev = dict(k_now)
        fac = {o: {"org_id": o, "name": producing[o]["name"], "state": producing[o]["state"], "role": producing[o]["role"],
                   "batches": 0, "head": 0, "meat_kg": 0.0, "lots": 0, "packs": 0, "lots_good": 0, "cap": 0.0, "used": 0.0,
                   "scans": 0, "reports": 0} for o in producing if not org or o == org}
        maker = {}
        for k, v in st.items.items():
            if org and v["org_id"] != org:
                continue
            d_ = C.d(C.item_date(v))
            now_, prev_ = start <= d_ <= today, prev <= d_ < start
            f = fac.get(v["org_id"])
            if v["kind"] == "batch":
                cap = C.capacity_kg(v) or 0
                for kk, on in ((k_now, now_), (k_prev, prev_)):
                    if on:
                        kk["head"] += int(v["head_count"]); kk["meat_kg"] += cap; kk["batches"] += 1
                if now_:
                    i = bi(d_)
                    meat[v["species"]][i] += cap
                    heads[v["species"]][i] += int(v["head_count"])
                    if f:
                        f["batches"] += 1; f["head"] += int(v["head_count"]); f["meat_kg"] += cap
                        f["cap"] += cap; f["used"] += min(cap, st.used.get(k, 0))
                continue
            maker[k] = v["org_id"]
            if not (now_ or prev_):
                continue
            r = C.verify_item(st, k, today)
            res = "recalled" if C.recall_of(st, r) else r["status"]
            good = res in ("ok", "warn")
            for kk, on in ((k_now, now_), (k_prev, prev_)):
                if on:
                    kk["lots"] += 1; kk["lots_good"] += good; kk["packs"] += int(v.get("units") or 0)
            if now_:
                i = bi(d_)
                results[res][i] += 1
                packs[i] += int(v.get("units") or 0)
                if f:
                    f["lots"] += 1; f["packs"] += int(v.get("units") or 0); f["lots_good"] += good
        codes = None if not org else [c for c, o in maker.items() if o == org]

        # consumer scans (daily line, whatever the bucket size)
        daily = {d_: (s_, p_) for d_, s_, p_ in LABELS.daily(str(prev), codes)}
        scan_days = [str(start + timedelta(days=i)) for i in range(days)]
        scans = [daily.get(d_, (0, 0))[0] for d_ in scan_days]
        phones = [daily.get(d_, (0, 0))[1] for d_ in scan_days]
        scans_prev = sum(v_[0] for d_, v_ in daily.items() if d_ < str(start))
        scan_b = [0] * n
        for d_, v_ in zip(scan_days, scans):
            scan_b[bi(C.d(d_))] += v_
        by_code = LABELS.by_code(str(start))
        for c, cnt in by_code.items():
            if maker.get(c) in fac:
                fac[maker[c]]["scans"] += cnt
        top = sorted(((c, cnt) for c, cnt in by_code.items() if codes is None or c in codes), key=lambda x: -x[1])[:8]

        # consumer reports
        rep_now = {"by_cat": {c: 0 for c in CATEGORIES}, "by_status": {s_: 0 for s_ in STATUSES}, "per": [0] * n, "total": 0}
        rep_prev = 0
        for d_, cat, status, code in REPORTS.summary(str(prev)):
            if codes is not None and code not in codes:
                continue
            if d_ < str(start):
                rep_prev += 1
                continue
            rep_now["total"] += 1
            rep_now["by_cat"][cat] = rep_now["by_cat"].get(cat, 0) + 1
            rep_now["by_status"][status] = rep_now["by_status"].get(status, 0) + 1
            rep_now["per"][bi(C.d(d_))] += 1
            if maker.get(code) in fac:
                fac[maker[code]]["reports"] += 1

        # inspections and standing
        insp = {"pass": 0, "fail": 0, "prev": 0}
        for o, lst in st.audits.items():
            if org and o != org:
                continue
            for a in lst:
                d_ = C.d(a["date"])
                if start <= d_ <= today:
                    insp["pass" if a["result"] == "PASS" else "fail"] += 1
                elif prev <= d_ < start:
                    insp["prev"] += 1
        dirs = {x["org_id"]: x for x in C.directory(st, today)}
        standing = {"certified": 0, "suspended": 0, "expired": 0, "not_certified": 0}
        rows = []
        for o, f in fac.items():
            dx = dirs.get(o, {})
            standing[dx.get("status", "not_certified")] += 1
            li = dx.get("last_inspection") or {}
            rows.append({**{k: f[k] for k in ("org_id", "name", "state", "role", "batches", "head", "lots", "packs", "scans", "reports")},
                         "meat_kg": round(f["meat_kg"]), "status": dx.get("status"),
                         "verified_pct": round(100 * f["lots_good"] / f["lots"]) if f["lots"] else None,
                         "utilisation_pct": round(100 * f["used"] / f["cap"]) if f["cap"] else None,
                         "last_inspection": li.get("date"), "last_result": li.get("result"), "inspection_due": dx.get("inspection_due")})
        rows.sort(key=lambda r_: -(r_["packs"] or 0))
        kpi = {"now": {**k_now, "meat_kg": round(k_now["meat_kg"]), "scans": sum(scans), "reports": rep_now["total"],
                       "inspections": insp["pass"] + insp["fail"]},
               "prev": {**k_prev, "meat_kg": round(k_prev["meat_kg"]), "scans": scans_prev, "reports": rep_prev, "inspections": insp["prev"]}}
        first = min((C.d(C.item_date(v)) for v in st.items.values() if not org or v["org_id"] == org), default=today)
        out = {"today": str(today), "days": days, "org": org, "prev_complete": first <= prev, "start": str(start), "bucket": "week" if weekly else "day", "buckets": keys,
               "species": species, "meat_kg": {k: [round(x) for x in v] for k, v in meat.items()}, "head": heads,
               "results": results, "packs": packs, "scan_days": scan_days, "scans": scans, "phones": phones, "scans_per_bucket": scan_b,
               "kpi": kpi, "orgs": [{"org_id": o, "name": producing[o]["name"]} for o in producing]}
        if compact:
            return out
        out.update({"top_products": [{"code": c, "name": st.items.get(c, {}).get("product_name") or c, "maker": name(maker.get(c, "")),
                                      "scans": cnt} for c, cnt in top],
                    "reports": {**rep_now, "categories": CATEGORIES}, "inspections": insp, "standing": standing, "facilities": rows})
        return out

    def label_check(self, r, code, q):
        """Log this scan and, for a per-pack label (?s=serial&k=code), say whether it looks genuine or copied."""
        staff = AUTH.enabled and AUTH.session_user(self.headers.get("Cookie"))   # staff test scans are not counted
        dev = LABELS.device(self.ip(), self.headers.get("User-Agent", ""))
        s_, k_ = (q.get("s") or [""])[0], (q.get("k") or [""])[0]
        if not s_:
            if not staff:
                LABELS.record(code, None, dev)
            return
        serial = int(s_) if s_.isdigit() else 0
        if r["product"]["kind"] != "lot" or not LABELS.valid(code, serial, k_):
            r["label"] = {"status": "invalid", "serial": s_[:12]}
            return
        if not staff:
            LABELS.record(code, serial, dev)
        r["label"] = LABELS.stats(code, serial)
        r["label"]["staff"] = bool(staff)

    def label_sheet(self, q):
        """Printable A4 sheet of per-pack QR labels for one lot."""
        st = C.build_state(LED.load())
        code = (q.get("lot") or [""])[0].upper()
        item = st.items.get(code)
        if not item or item["kind"] != "lot":
            return self.send(404, {"error": "unknown lot"})
        if not (self.user["role"] in ("admin", "authority") or (self.user["role"] == "facility" and self.user.get("org_id") == item["org_id"])):
            return self.deny("Only the producer of this lot (or the authority) can print its labels.")
        try:
            a, b = int((q.get("from") or ["1"])[0]), int((q.get("to") or ["24"])[0])
        except ValueError:
            return self.send(400, {"error": "bad range"})
        top = min(item.get("units") or 100_000, 100_000)
        if not (1 <= a <= b <= top) or b - a >= 500:
            return self.send(400, {"error": f"Choose serials between 1 and {top}, at most 500 per sheet"})
        base = ("https://" if self.https() else "http://") + self.headers.get("Host", "localhost")
        cells = []
        for n in range(a, b + 1):
            url = LABELS.url(base, code, n)
            svg = segno.make(url, error="m").svg_inline(scale=3, border=1)
            cells.append(f'<div class="lb">{svg}<div><b>{escape(item["product_name"][:34])}</b><br>{code} · pack #{n:04d}'
                         f'<br><small>Scan to verify halal origin</small></div></div>')
        AUTH.log("labels.print", self.user["username"], self.ip(), f"{code} #{a}–{b}")
        html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Labels {code} #{a}-{b}</title>
<style>body{{font:11px system-ui,sans-serif;margin:10mm}}.bar{{margin-bottom:8px}}@media print{{.bar{{display:none}}body{{margin:6mm}}}}
.g{{display:grid;grid-template-columns:repeat(4,1fr);gap:3mm}}.lb{{border:1px dashed #999;border-radius:2mm;padding:2mm;display:flex;gap:2mm;align-items:center;break-inside:avoid}}
.lb svg{{width:24mm;height:24mm;flex:none}}</style></head><body>
<div class="bar"><b>{escape(item["product_name"])}</b> — lot {code}, packs #{a}–{b} ({b - a + 1} labels).
Each label has its own serial and security code. <button onclick="print()">Print</button></div>
<div class="g">{''.join(cells)}</div></body></html>"""
        self.send(200, html.encode(), "text/html; charset=utf-8")

    def report(self):
        """Public: a consumer flags a product. Untrusted input, rate-limited, stored off-ledger."""
        if int(self.headers.get("Content-Length") or 0) > 4_000_000:
            return self.send(413, {"error": "Too large — use a smaller photo."})
        try:
            data = self.body(4_000_000)
            assert isinstance(data, dict)
        except (ValueError, AssertionError):
            return self.send(400, {"error": "bad request"})
        code = str(data.get("code", "")).strip().upper()
        cat = str(data.get("category", ""))
        if not CODE_RE.match(code) or cat not in CATEGORIES:
            return self.send(400, {"error": "Choose what is wrong and give the product code."})
        clip = lambda k, n: str(data.get(k) or "").strip()[:n]   # noqa: E731
        msg, shop = clip("message", 1000), clip("shop", 200)
        if not msg and not shop and not data.get("photo"):
            return self.send(400, {"error": "Tell us what is wrong, where you bought it, or add a photo."})
        dev = LABELS.device(self.ip(), self.headers.get("User-Agent", ""))
        if REPORTS.limited(dev):
            return self.send(429, {"error": "Too many reports from this phone. Please try again in an hour."})
        photo = None
        if data.get("photo"):
            try:
                photo = base64.b64decode(str(data["photo"]).split(",")[-1], validate=True)
            except ValueError:
                return self.send(400, {"error": "Photo could not be read."})
            if len(photo) > RP.MAX_PHOTO or not sniff(photo):
                return self.send(400, {"error": "Photo must be a JPEG, PNG or WebP under 2.5 MB."})
        def num(k, lo, hi):
            try:
                v = float(data.get(k))
                return round(v, 5) if lo <= v <= hi else None
            except (TypeError, ValueError):
                return None
        chain, problems = snapshot()
        verdict = C.verify_product(chain, problems, code).get("verdict")
        rid = REPORTS.add({"code": code, "serial": clip("serial", 12) or None, "category": cat, "message": msg, "shop": shop,
                           "location": clip("location", 200), "lat": num("lat", -90, 90), "lon": num("lon", -180, 180),
                           "contact": clip("contact", 100), "device": dev, "verdict": verdict}, photo)
        AUTH.log("report.new", "public", self.ip(), f"#{rid} {code} {cat}")
        self.send(200, {"ok": True, "id": rid})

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
            if not self.can("write", actor, typ, st):
                return self.deny("Your account cannot sign records for this organisation.")
            payload["entered_by"] = self.user["username"]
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
            for f in ("pack_kg", "meat_pct"):
                if payload.get(f) not in (None, ""):
                    try:
                        payload[f] = round(float(payload[f]), 3)
                    except (TypeError, ValueError):
                        return self.send(400, {"error": f"{f}: must be a number"})
            tx = make_tx(LED.keys.get_or_create(actor), actor, typ, payload)
            try:
                C.validate_tx(st, tx)
            except C.Rejected as e:
                if typ == "REGISTER_ORG":
                    os.remove(LED.keys._file(payload["org_id"]))
                return self.send(400, {"error": str(e)})
            blk = LED.append(chain, tx)
        ref = next((payload[k] for k in ("batch_id", "lot_id", "item_id", "audit_id", "cert_no", "slaughterman_id", "org_id") if payload.get(k)), "")
        AUTH.log("record", self.user["username"], self.ip(), f"{typ} {ref} as {actor} → block #{blk['index']}")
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
        AUTH.log("demo.tamper", self.user["username"], self.ip(), f"block #{idx}: {changed}")
        self.send(200, {"ok": True, "changed": changed})


def demo_reset():
    """Fresh demo ledger plus a quarter of fictional scans and consumer reports."""
    chain = S.seed(DATA)
    st = C.build_state(chain)
    lots = [(k, C.item_date(v), k in S.FEATURED) for k, v in st.items.items() if v["kind"] == "lot"]
    LABELS.reset()
    LABELS.seed_history(lots)
    LABELS.seed_demo()
    REPORTS.reset()
    REPORTS.seed_history(lots)
    REPORTS.seed_demo()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--host", default="0.0.0.0")
    a = ap.parse_args()
    os.makedirs(DATA, exist_ok=True)
    global AUTH, LABELS, REPORTS
    AUTH = Auth(DATA, USER, PASS)
    LABELS = Labels(DATA)
    REPORTS = Reports(DATA)
    if not os.path.exists(LED.file):
        demo_reset()
        print("Seeded demo network")
    if not AUTH.enabled:
        print("WARNING: no staff accounts (HC_PASS not set) — staff portal is open to anyone who can reach this port")
    print(f"HalalChain POC on http://{a.host}:{a.port}  (portal: /portal)")
    ThreadingHTTPServer((a.host, a.port), H).serve_forever()


if __name__ == "__main__":
    main()
