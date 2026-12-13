"""Per-pack QR labels and the scan log used to spot copied labels.

Each pack label carries the lot code, a serial number and a short security code:
    https://host/v/HC-1001?s=17&k=3fq8k2m9xa
The security code is an HMAC of "lot:serial" with a key that never leaves the server
(data/.label_key), so serial numbers cannot be invented. Every scan is logged with a
device fingerprint (a keyed hash of IP + browser, never the raw address). A genuine pack
is normally checked on one or two phones; a label seen on many different phones has
probably been photocopied onto fake packs.
"""
import base64
import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
from datetime import datetime, timedelta

CLONE_DEVICES = int(os.environ.get("HC_CLONE_DEVICES", "3"))   # distinct phones before a label is flagged
MAX_SERIAL = 100_000


class Labels:
    def __init__(self, data_dir):
        kf = os.path.join(data_dir, ".label_key")
        if not os.path.exists(kf):
            fd = os.open(kf, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(secrets.token_bytes(32))
        with open(kf, "rb") as fh:
            self._key = fh.read()
        self._lock = threading.Lock()
        self.db = sqlite3.connect(os.path.join(data_dir, "scans.db"), check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS scans (id INTEGER PRIMARY KEY, code TEXT NOT NULL, serial INTEGER, "
                        "t TEXT NOT NULL, device TEXT NOT NULL)")
        self.db.execute("CREATE INDEX IF NOT EXISTS scans_code ON scans(code, serial)")
        self.db.commit()

    # ---- label security codes
    def tag(self, code, serial):
        mac = hmac.new(self._key, f"{code}:{int(serial)}".encode(), hashlib.sha256).digest()
        return base64.b32encode(mac).decode()[:10].lower()

    def valid(self, code, serial, tag):
        return 0 < serial <= MAX_SERIAL and hmac.compare_digest(self.tag(code, serial), (tag or "").lower())

    def url(self, base, code, serial):
        return f"{base.rstrip('/')}/v/{code}?s={serial}&k={self.tag(code, serial)}"

    def device(self, ip, ua):
        return hmac.new(self._key, f"dev|{ip}|{ua}".encode(), hashlib.sha256).hexdigest()[:16]

    # ---- scan log
    def record(self, code, serial, device, when=None):
        with self._lock:
            self.db.execute("INSERT INTO scans (code, serial, t, device) VALUES (?,?,?,?)",
                            (code, serial, when or datetime.now().isoformat(timespec="seconds"), device))
            self.db.commit()

    def stats(self, code, serial):
        with self._lock:
            n, devs, first, last = self.db.execute(
                "SELECT COUNT(*), COUNT(DISTINCT device), MIN(t), MAX(t) FROM scans WHERE code=? AND serial=?", (code, serial)).fetchone()
        status = "suspicious" if devs >= CLONE_DEVICES else "first" if n <= 1 else "normal"
        return {"serial": serial, "scans": n, "devices": devs, "first": first, "last": last, "status": status,
                "threshold": CLONE_DEVICES}

    def summary(self, days=7):
        since = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
        with self._lock:
            total, devices = self.db.execute("SELECT COUNT(*), COUNT(DISTINCT device) FROM scans WHERE t>=?", (since,)).fetchone()
            by_code = self.db.execute("SELECT code, COUNT(*) FROM scans WHERE t>=? GROUP BY code ORDER BY 2 DESC LIMIT 8", (since,)).fetchall()
            sus = self.db.execute("SELECT code, serial, COUNT(*), COUNT(DISTINCT device), MIN(t), MAX(t) FROM scans "
                                  "WHERE serial IS NOT NULL GROUP BY code, serial HAVING COUNT(DISTINCT device) >= ? "
                                  "ORDER BY 4 DESC LIMIT 20", (CLONE_DEVICES,)).fetchall()
            per_day = self.db.execute("SELECT substr(t,1,10), COUNT(*) FROM scans WHERE t>=? GROUP BY 1 ORDER BY 1", (since,)).fetchall()
        return {"days": days, "scans": total, "devices": devices, "by_code": [{"code": c, "scans": n} for c, n in by_code],
                "per_day": [{"date": d, "scans": n} for d, n in per_day], "threshold": CLONE_DEVICES,
                "suspicious": [{"code": c, "serial": s, "scans": n, "devices": dv, "first": f, "last": la} for c, s, n, dv, f, la in sus]}

    def reset(self):
        with self._lock:
            self.db.execute("DELETE FROM scans")
            self.db.commit()

    def seed_history(self, lots, days=90):
        """Demo only: ordinary consumer scans of products on the shelf, growing over the quarter.
        lots = [(code, process_date 'YYYY-MM-DD', featured)]."""
        import random
        rnd = random.Random(7)
        today = datetime.now().date()
        rows = []
        for back in range(days, -1, -1):
            day = today - timedelta(days=back)
            fresh = [c for c, d, f in lots if 0 <= (day - datetime.fromisoformat(d).date()).days <= 12]
            if not fresh:
                continue
            weekend = 1.35 if day.weekday() >= 5 else 1.0
            n = int(rnd.gauss(14 + 34 * (days - back) / days, 4) * weekend)
            for _ in range(max(0, n)):
                t = datetime.combine(day, datetime.min.time()) + timedelta(minutes=rnd.randint(8 * 60, 22 * 60))
                if t > datetime.now():
                    continue
                rows.append((rnd.choice(fresh), None, t.isoformat(timespec="seconds"), f"demo-dev-{rnd.randint(1, 4000)}"))
        with self._lock:
            self.db.executemany("INSERT INTO scans (code, serial, t, device) VALUES (?,?,?,?)", rows)
            self.db.commit()
        return len(rows)

    def daily(self, since, codes=None):
        """[(date, scans, phones)] since an ISO date, optionally only for some product codes."""
        q, args = "SELECT substr(t,1,10), COUNT(*), COUNT(DISTINCT device) FROM scans WHERE t>=?", [since]
        if codes is not None:
            q += f" AND code IN ({','.join('?' * len(codes))})" if codes else " AND 0"
            args += list(codes)
        with self._lock:
            return self.db.execute(q + " GROUP BY 1 ORDER BY 1", args).fetchall()

    def by_code(self, since, until=None):
        with self._lock:
            return dict(self.db.execute("SELECT code, COUNT(*) FROM scans WHERE t>=? AND t<? GROUP BY code",
                                        (since, until or "9999")).fetchall())

    def seed_demo(self):
        """Demo only: HC-1001 pack #7 seen on 5 phones in 3 states (a copied label), plus ordinary scans."""
        now = datetime.now()
        at = lambda h: (now - timedelta(hours=h)).isoformat(timespec="seconds")  # noqa: E731
        for i, h in enumerate((60, 41, 30, 22, 5)):
            self.record("HC-1001", 7, f"demo-clone-{i}", at(h))
        for i, (code, serial, h) in enumerate([("HC-1001", 3, 50), ("HC-1001", 12, 26), ("HC-1001", 12, 25), ("HC-1005", 41, 12),
                                               ("HC-1002", None, 70), ("HC-1002", None, 33), ("HC-1003", None, 8), ("HC-1005", None, 3)]):
            self.record(code, serial, f"demo-shopper-{i}", at(h))
