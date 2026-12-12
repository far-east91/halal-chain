"""Staff login: signed session cookie, failed-login lockout, access log.

One staff account from the environment (HC_USER / HC_PASS). A session is
"user.expiry.signature", signed with HMAC-SHA256 using a random key kept in
data/.session_key. The key is mixed with a hash of HC_PASS, so changing the
password logs everyone out.
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from datetime import datetime

COOKIE = "hc_session"
SESSION_HOURS = 12
FAIL_WINDOW = 15 * 60
MAX_FAILS_IP = 8      # per address: 8 failed logins in 15 min -> that address is blocked for the rest of the window
MAX_FAILS_USER = 30   # per username, from any address: slows spread-out guessing without letting one stranger lock the admin out


class Auth:
    def __init__(self, data_dir, user, password):
        self.user, self.password = user, password
        self.log_file = os.path.join(data_dir, "access.log")
        self._lock = threading.Lock()
        self._fails = {}                     # "ip:<addr>" / "user:<name>" -> [timestamps]
        kf = os.path.join(data_dir, ".session_key")
        if not os.path.exists(kf):
            fd = os.open(kf, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(secrets.token_bytes(32))
        with open(kf, "rb") as fh:
            self._key = hashlib.sha256(fh.read() + hashlib.sha256(password.encode()).digest()).digest()

    @property
    def enabled(self):
        return bool(self.password)

    # ---- credentials & sessions
    def check_password(self, user, password):
        ok_u = hmac.compare_digest(user.encode(), self.user.encode())
        ok_p = hmac.compare_digest(password.encode(), self.password.encode())
        return ok_u and ok_p

    def _sig(self, msg):
        return hmac.new(self._key, msg.encode(), hashlib.sha256).hexdigest()

    def make_session(self, user):
        exp = int(time.time()) + SESSION_HOURS * 3600
        msg = f"{user}.{exp}"
        return f"{msg}.{self._sig(msg)}"

    def session_user(self, cookie_header):
        for part in (cookie_header or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k != COOKIE:
                continue
            user, _, rest = v.partition(".")
            exp, _, sig = rest.partition(".")
            if exp.isdigit() and int(exp) > time.time() and hmac.compare_digest(sig, self._sig(f"{user}.{exp}")) \
                    and hmac.compare_digest(user, self.user):
                return user
        return None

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

    # ---- access log (JSON lines)
    def log(self, event, user, ip, detail=""):
        row = {"t": datetime.now().isoformat(timespec="seconds"), "event": event, "user": (user or "")[:64], "ip": ip, "detail": detail}
        with self._lock, open(self.log_file, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    def recent_log(self, n=10):
        try:
            with open(self.log_file, encoding="utf-8") as fh:
                lines = fh.readlines()[-500:]
        except FileNotFoundError:
            return [], []
        rows = []
        for ln in lines:
            try:
                rows.append(json.loads(ln))
            except ValueError:
                pass
        return list(reversed(rows))[:n], rows
