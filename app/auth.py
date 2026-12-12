"""Staff accounts and sign-in.

- Accounts live in data/users.json (salted PBKDF2-SHA256 hashes, never plain passwords).
  The first admin is created from HC_USER / HC_PASS; changing HC_PASS later resets that admin's password.
- Roles: admin (everything + user management), authority (signs as the halal authority),
  facility (signs only as its own organisation), viewer (read-only, e.g. auditors).
- A session is "user.version.expiry.signature" (HMAC-SHA256, key in data/.session_key). The version
  changes when the password is reset or the account is disabled, which ends that user's sessions.
- Lockout: 8 failed sign-ins in 15 min per address, 30 per username from any address.
- Activity log (JSON lines) in data/access.log: sign-ins, account changes and every signed record.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime

COOKIE = "hc_session"
SESSION_HOURS = 12
FAIL_WINDOW = 15 * 60
MAX_FAILS_IP = 8      # per address: 8 failed logins in 15 min -> that address is blocked for the rest of the window
MAX_FAILS_USER = 30   # per username, from any address: slows spread-out guessing without letting one stranger lock the admin out
ROLES = {
    "admin": "Administrator",
    "authority": "Halal authority officer",
    "facility": "Facility staff",
    "viewer": "Viewer / auditor",
}
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
PBKDF2_ROUNDS = 240_000


def hash_pw(pw, salt=None, rounds=PBKDF2_ROUNDS):
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, rounds)
    return f"pbkdf2_sha256${rounds}${salt.hex()}${dk.hex()}"


def check_hash(pw, stored):
    try:
        _, rounds, salt, dk = stored.split("$")
        return hmac.compare_digest(hash_pw(pw, bytes.fromhex(salt), int(rounds)), stored)
    except (ValueError, AttributeError):
        return False


def temp_password():
    alpha = "abcdefghjkmnpqrstuvwxyzACDEFGHJKMNPQRTUVWXY2345679"   # no look-alikes (l/I/1, O/0)
    return "".join(secrets.choice(alpha) for _ in range(12))


def password_problem(pw, username=""):
    if len(pw) < 10:
        return "Password must be at least 10 characters."
    if username and username.lower() in pw.lower():
        return "Password must not contain the username."
    if len(set(pw)) < 5 or pw.lower() in ("password123", "halalchain123", "1234567890", "qwertyuiop"):
        return "Password is too easy to guess."
    return None


def now_s():
    return datetime.now().isoformat(timespec="seconds")


class Auth:
    def __init__(self, data_dir, env_user, env_pass):
        self.file = os.path.join(data_dir, "users.json")
        self.log_file = os.path.join(data_dir, "access.log")
        self._lock = threading.RLock()
        self._fails = {}                     # "ip:<addr>" / "user:<name>" -> [timestamps]
        kf = os.path.join(data_dir, ".session_key")
        if not os.path.exists(kf):
            fd = os.open(kf, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(secrets.token_bytes(32))
        with open(kf, "rb") as fh:
            self._key = hashlib.sha256(b"session" + fh.read()).digest()
        self._bootstrap(env_user.strip().lower(), env_pass)

    # ---- storage
    def load(self):
        try:
            with open(self.file, encoding="utf-8") as fh:
                return json.load(fh)
        except FileNotFoundError:
            return {}

    def save(self, users):
        tmp = self.file + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(users, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, self.file)

    def _bootstrap(self, user, pw):
        if not pw:
            return
        fp = hashlib.sha256(b"env" + pw.encode()).hexdigest()
        with self._lock:
            users = self.load()
            u = users.get(user)
            if u is None:
                users[user] = {"name": "Administrator", "role": "admin", "org_id": None, "pw": hash_pw(pw), "active": True,
                               "sv": 1, "created": now_s(), "last_login": "", "must_change": False, "env_fp": fp}
            elif u.get("env_fp") != fp:        # HC_PASS changed in the environment: it wins for this admin
                u.update(pw=hash_pw(pw), sv=u.get("sv", 1) + 1, env_fp=fp, active=True, must_change=False)
            else:
                return
            self.save(users)

    @property
    def enabled(self):
        return bool(self.load())

    # ---- credentials & sessions
    def check_password(self, user, password):
        """The user record if the credentials are right and the account is active, else None."""
        u = self.load().get(user.strip().lower())
        ok = check_hash(password, u["pw"]) if u else check_hash(password, hash_pw("x", b"0" * 16))  # same work either way
        return {"username": user.strip().lower(), **u} if ok and u.get("active") else None

    def _sig(self, msg):
        return hmac.new(self._key, msg.encode(), hashlib.sha256).hexdigest()

    def make_session(self, user):
        u = self.load()[user]
        msg = f"{user}.{u.get('sv', 1)}.{int(time.time()) + SESSION_HOURS * 3600}"
        return f"{msg}.{self._sig(msg)}"

    def session_user(self, cookie_header):
        for part in (cookie_header or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k != COOKIE:
                continue
            bits = v.rsplit(".", 3)          # usernames may contain dots
            if len(bits) != 4:
                continue
            name, sv, exp, sig = bits
            if not (exp.isdigit() and int(exp) > time.time() and hmac.compare_digest(sig, self._sig(f"{name}.{sv}.{exp}"))):
                continue
            u = self.load().get(name)
            if u and u.get("active") and str(u.get("sv", 1)) == sv:
                return {"username": name, **u}
        return None

    # ---- account management (admin)
    def public(self, name, u):
        return {"username": name, "name": u.get("name"), "role": u.get("role"), "org_id": u.get("org_id"),
                "active": u.get("active"), "created": u.get("created"), "last_login": u.get("last_login"),
                "must_change": u.get("must_change", False)}

    def list_users(self):
        return [self.public(k, v) for k, v in sorted(self.load().items())]

    def create(self, username, name, role, org_id):
        username = username.strip().lower()
        if not USERNAME_RE.match(username):
            raise ValueError("Username: 3–32 characters, lowercase letters, digits, . _ -")
        if role not in ROLES:
            raise ValueError("Unknown role")
        if not name.strip():
            raise ValueError("Enter the person's name")
        with self._lock:
            users = self.load()
            if username in users:
                raise ValueError("That username is taken")
            temp = temp_password()
            users[username] = {"name": name.strip()[:80], "role": role, "org_id": org_id if role == "facility" else None,
                               "pw": hash_pw(temp), "active": True, "sv": 1, "created": now_s(), "last_login": "", "must_change": True}
            self.save(users)
        return temp

    def update(self, username, **changes):
        with self._lock:
            users = self.load()
            u = users.get(username)
            if not u:
                raise ValueError("No such user")
            if "role" in changes and changes["role"] not in ROLES:
                raise ValueError("Unknown role")
            stays_admin = changes.get("role", u["role"]) == "admin" and changes.get("active", u.get("active"))
            active_admins = sum(1 for v in users.values() if v["role"] == "admin" and v.get("active"))
            if u["role"] == "admin" and u.get("active") and not stays_admin and active_admins <= 1:
                raise ValueError("Keep at least one active administrator")
            temp = None
            if changes.pop("reset_password", False):
                temp = temp_password()
                u.update(pw=hash_pw(temp), must_change=True)
                u.pop("env_fp", None)
                u["sv"] = u.get("sv", 1) + 1
            if "active" in changes and changes["active"] != u.get("active"):
                u["sv"] = u.get("sv", 1) + 1          # disabling ends any open session
            for k in ("name", "role", "org_id", "active"):
                if k in changes:
                    u[k] = changes[k]
            if u["role"] != "facility":
                u["org_id"] = None
            self.save(users)
        return temp

    def set_password(self, username, old, new):
        with self._lock:
            users = self.load()
            u = users.get(username)
            if not u or not check_hash(old, u["pw"]):
                raise ValueError("Current password is wrong")
            prob = password_problem(new, username)
            if prob:
                raise ValueError(prob)
            if check_hash(new, u["pw"]):
                raise ValueError("Choose a new password, different from the current one")
            u.update(pw=hash_pw(new), must_change=False, sv=u.get("sv", 1) + 1)
            u.pop("env_fp", None)
            self.save(users)

    def touch_login(self, username):
        with self._lock:
            users = self.load()
            if username in users:
                users[username]["last_login"] = now_s()
                self.save(users)

    # ---- lockout
    def _recent(self, key, now):
        lst = [t for t in self._fails.get(key, []) if now - t < FAIL_WINDOW]
        self._fails[key] = lst
        return lst

    def locked(self, ip, user):
        now = time.time()
        with self._lock:
            return len(self._recent(f"ip:{ip}", now)) >= MAX_FAILS_IP or len(self._recent(f"user:{user.lower()}", now)) >= MAX_FAILS_USER

    def failed(self, ip, user):
        now = time.time()
        with self._lock:
            for k in (f"ip:{ip}", f"user:{user.lower()}"):
                self._recent(k, now).append(now)

    def cleared(self, ip, user):
        with self._lock:
            self._fails.pop(f"ip:{ip}", None)
            self._fails.pop(f"user:{user.lower()}", None)

    # ---- activity log (JSON lines)
    def log(self, event, user, ip, detail=""):
        row = {"t": now_s(), "event": event, "user": (user or "")[:64], "ip": ip, "detail": str(detail)[:300]}
        with self._lock, open(self.log_file, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    def recent_log(self, n=10, events=None):
        try:
            with open(self.log_file, encoding="utf-8") as fh:
                lines = fh.readlines()[-2000:]
        except FileNotFoundError:
            return [], []
        rows = []
        for ln in lines:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if events is None or r.get("event", "").startswith(events):
                rows.append(r)
        return list(reversed(rows))[:n], rows
