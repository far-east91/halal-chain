"""Demo network. All companies, people and certificate numbers are fictional."""
import os
import shutil
from datetime import date, datetime, time, timedelta, timezone

from contracts import build_state, validate_tx
from demo_art import avatar_svg, certificate_svg
from files import FileStore
from ledger import Keystore, Ledger, make_tx

AUTHORITY = "JAKIM-SIM"
AUTHORITY_NAME = "Halal Authority (JAKIM — simulated)"

ORGS = [
    ("RPH-SEL-001", "Ayam Segar Halal Sdn Bhd", "slaughterhouse", "Selangor", "Lot 12, Jalan Industri 3, Shah Alam"),
    ("RPH-JHR-002", "Abatoir Lembu Maju Sdn Bhd", "slaughterhouse", "Johor", "Batu 5, Jalan Mersing, Kluang"),
    ("RPH-MLK-003", "Kilang Ayam Cepat Enterprise", "slaughterhouse", "Melaka", "Kawasan Perindustrian Ayer Keroh"),
    ("PRC-SEL-010", "Dapur Nusantara Foods Sdn Bhd", "processor", "Selangor", "Jalan P10, Bangi Industrial Park"),
    ("RTL-KUL-020", "Pasar Raya Mesra", "retailer", "Kuala Lumpur", "Jalan Tun Razak, Kuala Lumpur"),
]


def events(T):
    D = lambda n: str(T + timedelta(days=n))  # noqa: E731
    A = AUTHORITY
    ev = []
    for i, (oid, name, role, st, addr) in enumerate(ORGS):
        ev.append((-790, i, A, "REGISTER_ORG", {"org_id": oid, "name": name, "role": role, "state": st, "address": addr}))
    ev += [
        (-700, 0, A, "ISSUE_CERT", {"cert_no": "MYH-SEL-25-0101", "org_id": "RPH-SEL-001", "scope": ["poultry"], "valid_from": D(-700), "valid_to": D(400)}),
        (-600, 0, A, "ISSUE_CERT", {"cert_no": "MYH-JHR-25-0202", "org_id": "RPH-JHR-002", "scope": ["cattle", "goat"], "valid_from": D(-600), "valid_to": D(500)}),
        (-760, 0, A, "ISSUE_CERT", {"cert_no": "MYH-MLK-24-0303", "org_id": "RPH-MLK-003", "scope": ["poultry"], "valid_from": D(-760), "valid_to": D(-60)}),
        (-650, 0, A, "ISSUE_CERT", {"cert_no": "MYH-SEL-25-0404", "org_id": "PRC-SEL-010", "scope": ["processing"], "valid_from": D(-650), "valid_to": D(450)}),
        (-750, 1, A, "REGISTER_SLAUGHTERMAN", {"slaughterman_id": "SM-0003", "name": "Hassan bin Omar", "org_id": "RPH-MLK-003", "valid_to": D(100)}),
        (-690, 1, A, "REGISTER_SLAUGHTERMAN", {"slaughterman_id": "SM-0001", "name": "Ahmad bin Ismail", "org_id": "RPH-SEL-001", "valid_to": D(300)}),
        (-590, 1, A, "REGISTER_SLAUGHTERMAN", {"slaughterman_id": "SM-0002", "name": "Mohd Faizal bin Rahman", "org_id": "RPH-JHR-002", "valid_to": D(200)}),
        (-500, 0, A, "RECORD_AUDIT", {"audit_id": "AUD-MLK-0091", "org_id": "RPH-MLK-003", "date": D(-500), "result": "PASS", "inspector": "Pegawai Halal Melaka (sim)", "findings": "No non-conformance"}),
        (-400, 0, A, "RECORD_AUDIT", {"audit_id": "AUD-SEL-0112", "org_id": "RPH-SEL-001", "date": D(-400), "result": "PASS", "inspector": "Pegawai Halal Selangor (sim)", "findings": "No non-conformance"}),
        (-300, 0, A, "RECORD_AUDIT", {"audit_id": "AUD-JHR-0140", "org_id": "RPH-JHR-002", "date": D(-300), "result": "PASS", "inspector": "Pegawai Halal Johor (sim)", "findings": "Minor: signage; closed"}),
        (-200, 0, A, "RECORD_AUDIT", {"audit_id": "AUD-SEL-0177", "org_id": "PRC-SEL-010", "date": D(-200), "result": "PASS", "inspector": "Pegawai Halal Selangor (sim)", "findings": "No non-conformance"}),
        (-60, 0, A, "RECORD_AUDIT", {"audit_id": "AUD-SEL-0230", "org_id": "RPH-SEL-001", "date": D(-60), "result": "PASS", "inspector": "Pegawai Halal Selangor (sim)", "findings": "No non-conformance"}),
        (-35, 6, "RPH-JHR-002", "SLAUGHTER_BATCH", {"batch_id": "LM-2611-014", "species": "cattle", "head_count": 12, "slaughter_date": D(-35), "slaughterman_id": "SM-0002", "method": "manual"}),
        (-34, 9, "RPH-JHR-002", "TRANSFER", {"item_id": "LM-2611-014", "to": "PRC-SEL-010", "date": D(-34), "note": "Chilled carcass, truck JHR 4471"}),
        (-33, 10, "PRC-SEL-010", "PROCESS_LOT", {"lot_id": "HC-1002", "product_name": "Rendang Daging Nusantara 500g", "inputs": ["LM-2611-014"], "process_date": D(-33), "expiry_date": D(300), "units": 4000, "pack_kg": 0.5, "meat_pct": 60}),
        (-30, 0, A, "RECORD_AUDIT", {"audit_id": "AUD-SEL-0241", "org_id": "PRC-SEL-010", "date": D(-30), "result": "PASS", "inspector": "Pegawai Halal Selangor (sim)", "findings": "No non-conformance"}),
        (-28, 9, "PRC-SEL-010", "TRANSFER", {"item_id": "HC-1002", "to": "RTL-KUL-020", "date": D(-28)}),
        (-20, 0, A, "RECORD_AUDIT", {"audit_id": "AUD-JHR-0198", "org_id": "RPH-JHR-002", "date": D(-20), "result": "FAIL", "inspector": "Pegawai Halal Johor (sim)", "findings": "Slaughter cut not compliant on line 2; slaughterman roster incomplete"}),
        (-18, 0, A, "SUSPEND_CERT", {"cert_no": "MYH-JHR-25-0202", "effective_date": D(-18), "reason": "Failed inspection AUD-JHR-0198"}),
        (-10, 6, "RPH-JHR-002", "SLAUGHTER_BATCH", {"batch_id": "LM-2612-003", "species": "cattle", "head_count": 8, "slaughter_date": D(-10), "slaughterman_id": "SM-0002", "method": "manual"}),
        (-10, 12, "RPH-JHR-002", "PROCESS_LOT", {"lot_id": "HC-1003", "product_name": "Daging Lembu Cincang 1kg", "inputs": ["LM-2612-003"], "process_date": D(-10), "expiry_date": D(80), "units": 900, "pack_kg": 1}),
        (-5, 6, "RPH-MLK-003", "SLAUGHTER_BATCH", {"batch_id": "KC-2612-007", "species": "poultry", "head_count": 1500, "slaughter_date": D(-5), "slaughterman_id": "SM-0003", "method": "machine-assisted"}),
        (-5, 12, "RPH-MLK-003", "PROCESS_LOT", {"lot_id": "HC-1004", "product_name": "Ayam Potong 1kg", "inputs": ["KC-2612-007"], "process_date": D(-5), "expiry_date": D(2), "units": 1400, "pack_kg": 1}),
        (-3, 6, "RPH-SEL-001", "SLAUGHTER_BATCH", {"batch_id": "AS-2612-001", "species": "poultry", "head_count": 2400, "slaughter_date": D(-3), "slaughterman_id": "SM-0001", "method": "manual"}),
        (-3, 11, "RPH-SEL-001", "PROCESS_LOT", {"lot_id": "HC-1001", "product_name": "Ayam Segar Whole Chicken 1.5kg", "inputs": ["AS-2612-001"], "process_date": D(-3), "expiry_date": D(4), "units": 2300, "pack_kg": 1.5}),
        (-2, 6, "RPH-SEL-001", "SLAUGHTER_BATCH", {"batch_id": "AS-2612-002", "species": "poultry", "head_count": 1800, "slaughter_date": D(-2), "slaughterman_id": "SM-0001", "method": "manual"}),
        (-2, 8, "RPH-SEL-001", "TRANSFER", {"item_id": "HC-1001", "to": "RTL-KUL-020", "date": D(-2)}),
        (-2, 10, "RPH-SEL-001", "TRANSFER", {"item_id": "AS-2612-002", "to": "PRC-SEL-010", "date": D(-2), "note": "Chilled carcass"}),
        (-1, 9, "PRC-SEL-010", "PROCESS_LOT", {"lot_id": "HC-1005", "product_name": "Sosej Ayam (Chicken Sausage) 1kg", "inputs": ["AS-2612-002"], "process_date": D(-1), "expiry_date": D(180), "units": 1500, "pack_kg": 1, "meat_pct": 70}),
        (-1, 10, "PRC-SEL-010", "PROCESS_LOT", {"lot_id": "HC-1006", "product_name": "Bebola Ayam (Chicken Balls) 500g", "inputs": ["AS-2612-002"], "process_date": D(-1), "expiry_date": D(120), "units": 2000, "pack_kg": 0.5, "meat_pct": 60}),
        (-1, 14, A, "RECALL_ITEM", {"item_id": "HC-1006", "date": D(-1), "reason": "Gelatine supplier's halal certificate was withdrawn; halal status of this lot cannot be confirmed"}),
    ]
    return ev


def seed(data_dir):
    for sub in ("chain.json",):
        p = os.path.join(data_dir, sub)
        if os.path.exists(p):
            os.remove(p)
    shutil.rmtree(os.path.join(data_dir, "keys"), ignore_errors=True)
    shutil.rmtree(os.path.join(data_dir, "files"), ignore_errors=True)
    store = FileStore(os.path.join(data_dir, "files"))
    org_names = {o[0]: o[1] for o in ORGS}
    led = Ledger(data_dir)
    T = date.today()
    stamp = lambda n, h: datetime.combine(T + timedelta(days=n), time(h), timezone.utc).isoformat()  # noqa: E731
    chain = led.genesis(AUTHORITY, AUTHORITY_NAME, stamp(-800, 0))
    for n, h, actor, typ, payload in sorted(events(T), key=lambda e: (e[0], e[1])):
        key = led.keys.get_or_create(actor)
        if typ == "REGISTER_SLAUGHTERMAN":
            k = int(payload["slaughterman_id"][-1])
            payload["licence_no"] = f"SPH-{payload['org_id'].split('-')[1]}-{2024 + k % 2}-{100 + k * 37}"
            payload["issued_by"] = AUTHORITY_NAME
            photo = avatar_svg(k, payload["name"])
            payload["photo_hash"] = store.put(photo, "image/svg+xml", trusted_svg=True)
            payload["cert_doc_hash"] = store.put(certificate_svg(payload, org_names[payload["org_id"]], AUTHORITY_NAME, photo),
                                                 "image/svg+xml", trusted_svg=True)
        if typ == "REGISTER_ORG":
            payload["pubkey"] = Keystore.pub_b64(led.keys.get_or_create(payload["org_id"]))
        tx = make_tx(key, actor, typ, payload, stamp(n, h))
        validate_tx(build_state(chain), tx)
        led.append(chain, tx)
    return chain


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    c = seed(os.path.join(here, "..", "data"))
    print(f"seeded {len(c)} blocks")
