"""Consumer reports ("Lapor"): a shopper flags a suspicious product for the halal authority.

Reports are NOT ledger records: anyone can send one, so they are untrusted tips kept in
data/reports.db for staff to triage. Photos go to data/reports/ and are only served to staff.
The sender's device is stored as a keyed hash (same as label scans), never the raw IP.
"""
import os
import secrets
import sqlite3
import threading
from datetime import datetime, timedelta

CATEGORIES = {
    "fake_label": "Label looks copied or fake",
    "not_found": "Code not found / not on the ledger",
    "tampered": "Packaging damaged, re-labelled or tampered",
    "doubt": "Sold as halal, but I have doubts",
    "expired": "Expired or badly stored",
    "other": "Other",
}
STATUSES = ("new", "investigating", "closed")
PER_DEVICE_HOUR = 5
PER_DAY = 300
MAX_PHOTO = 2_500_000
IMAGE_MAGIC = {b"\xff\xd8\xff": ("jpg", "image/jpeg"), b"\x89PNG\r\n\x1a\n": ("png", "image/png")}


def _now():
    return datetime.now().isoformat(timespec="seconds")


def sniff(raw):
    for magic, kind in IMAGE_MAGIC.items():
        if raw.startswith(magic):
            return kind
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ("webp", "image/webp")
    return None


class Reports:
    def __init__(self, data_dir):
        self.dir = os.path.join(data_dir, "reports")
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(os.path.join(data_dir, "reports.db"), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY, t TEXT, code TEXT, serial TEXT, category TEXT, message TEXT,
            shop TEXT, location TEXT, lat REAL, lon REAL, contact TEXT, photo TEXT, device TEXT,
            verdict TEXT, status TEXT DEFAULT 'new', note TEXT, handled_by TEXT, handled_t TEXT, demo INTEGER DEFAULT 0)""")
        self.db.commit()

    def limited(self, device):
        hour = (datetime.now() - timedelta(hours=1)).isoformat(timespec="seconds")
        day = (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")
        with self._lock:
            mine = self.db.execute("SELECT COUNT(*) FROM reports WHERE device=? AND t>=?", (device, hour)).fetchone()[0]
            alln = self.db.execute("SELECT COUNT(*) FROM reports WHERE t>=? AND demo=0", (day,)).fetchone()[0]
        return mine >= PER_DEVICE_HOUR or alln >= PER_DAY

    def add(self, r, photo=None, when=None, demo=False):
        name = None
        if photo:
            ext, _ = sniff(photo)
            name = f"{secrets.token_hex(12)}.{ext}"
            path = os.path.join(self.dir, name)
            with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as fh:
                fh.write(photo)
        with self._lock:
            cur = self.db.execute(
                "INSERT INTO reports (t, code, serial, category, message, shop, location, lat, lon, contact, photo, device, verdict, demo)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (when or _now(), r["code"], r.get("serial"), r["category"], r.get("message"), r.get("shop"), r.get("location"),
                 r.get("lat"), r.get("lon"), r.get("contact"), name, r.get("device"), r.get("verdict"), int(demo)))
            self.db.commit()
            return cur.lastrowid

    def list(self, limit=200):
        with self._lock:
            rows = self.db.execute("SELECT * FROM reports ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d.pop("device", None)
            d["category_label"] = CATEGORIES.get(d["category"], d["category"])
            out.append(d)
        return out

    def counts(self):
        with self._lock:
            rows = self.db.execute("SELECT status, COUNT(*) FROM reports GROUP BY status").fetchall()
        c = {s: 0 for s in STATUSES}
        c.update({k: v for k, v in rows})
        return c

    def update(self, rid, status, note, by):
        if status not in STATUSES:
            raise ValueError("unknown status")
        with self._lock:
            n = self.db.execute("UPDATE reports SET status=?, note=?, handled_by=?, handled_t=? WHERE id=?",
                                (status, (note or "")[:1000], by, _now(), rid)).rowcount
            self.db.commit()
        if not n:
            raise ValueError("no such report")

    def photo(self, name):
        if not name or "/" in name or name.startswith(".") or not os.path.isfile(os.path.join(self.dir, name)):
            return None
        with open(os.path.join(self.dir, name), "rb") as fh:
            raw = fh.read()
        kind = sniff(raw)
        return (raw, kind[1]) if kind else None

    def reset(self):
        with self._lock:
            self.db.execute("DELETE FROM reports")
            self.db.commit()
        for f in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, f))

    def seed_history(self, lots, days=90):
        """Demo only: a quarter of consumer reports, mostly closed after an officer checked them."""
        import random
        rnd = random.Random(11)
        shops = ["Pasar Tani Bangi", "Mydin Seksyen 7", "Kedai Runcit Pak Mat", "Pasaraya Segar Kajang", "Gerai Daging Pasar Payang",
                 "Kedai Ayam Ah Seng", "Pasar Malam Taman Melawati", "Econsave Klang", "Pasar Borong Selayang", "Kedai Frozen Mart"]
        towns = ["Bangi, Selangor", "Shah Alam, Selangor", "Kajang, Selangor", "Kuala Lumpur", "Klang, Selangor", "Kluang, Johor",
                 "Melaka Tengah, Melaka", "Seremban, N. Sembilan"]
        cats = ["fake_label"] * 3 + ["not_found"] * 3 + ["doubt"] * 3 + ["tampered"] * 2 + ["expired"] * 2 + ["other"]
        notes = {"fake_label": "Visited shop; labels genuine, shopper had scanned the same pack twice.",
                 "not_found": "Code mistyped by shopper (O for 0). Product is on the ledger.",
                 "doubt": "Explained the verification result to the shopper; product compliant.",
                 "tampered": "Shop removed damaged packs from sale.",
                 "expired": "Referred to KPDN (expiry / storage) — not a halal matter.",
                 "other": "No action needed."}
        now = datetime.now()
        for back in sorted(rnd.sample(range(3, days), 26), reverse=True):
            code, made, _ = rnd.choice([x for x in lots if x[1] <= (now - timedelta(days=back)).date().isoformat()] or lots)
            cat = rnd.choice(cats)
            when = (now - timedelta(days=back, hours=rnd.randint(0, 10))).isoformat(timespec="seconds")
            rid = self.add({"code": code, "category": cat, "verdict": "VERIFIED", "shop": rnd.choice(shops) + " (demo)",
                            "location": rnd.choice(towns), "message": "", "device": f"demo-r{back}"}, when=when, demo=True)
            if back > 10 or rnd.random() < 0.4:
                status = "closed" if back > 14 else "investigating"
                with self._lock:
                    self.db.execute("UPDATE reports SET status=?, note=?, handled_by=?, handled_t=? WHERE id=?",
                                    (status, notes[cat] if status == "closed" else "Officer assigned.", "officer.demo",
                                     (now - timedelta(days=max(0, back - 2))).isoformat(timespec="seconds"), rid))
                    self.db.commit()

    def summary(self, since, until=None):
        """Counts by category, status and day for reports received in [since, until)."""
        with self._lock:
            rows = self.db.execute("SELECT substr(t,1,10), category, status, code FROM reports WHERE t>=? AND t<?",
                                   (since, until or "9999")).fetchall()
        return [tuple(r) for r in rows]

    def seed_demo(self):
        now = datetime.now()
        at = lambda h: (now - timedelta(hours=h)).isoformat(timespec="seconds")   # noqa: E731
        self.add({"code": "HC-1001", "serial": "7", "category": "fake_label", "verdict": "VERIFIED",
                  "message": "Same pack number #7 on three different chickens at this stall. Labels look photocopied.",
                  "shop": "Gerai Ayam Murah, Pasar Borong Selayang (demo)", "location": "Selayang, Selangor",
                  "contact": "", "device": "demo-1"}, when=at(20), demo=True)
        self.add({"code": "HC-9999", "category": "not_found", "verdict": "NOT_FOUND",
                  "message": "Frozen chicken with a halal logo; the code on the label is not found.",
                  "shop": "Kedai Runcit Maju (demo)", "location": "Klang, Selangor", "contact": "012-345 6789 (demo)",
                  "device": "demo-2"}, when=at(5), demo=True)
