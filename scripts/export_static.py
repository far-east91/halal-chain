"""Build the static (GitHub Pages) version of the consumer scan site.

    python scripts/export_static.py --out site --base /halal-chain/ \
        --site-url https://far-east91.github.io/halal-chain --portal https://…/portal

Uses the same rule engine as the server (app/contracts.py), evaluated on the export date.
Publishes the ledger (public keys and signed records only; never data/keys) so the browser
can re-check every hash and signature itself. If data/chain.json is missing, seeds the demo network.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "app")
sys.path.insert(0, APP)

import segno  # noqa: E402

import contracts as C  # noqa: E402
import seed as S  # noqa: E402
from files import FileStore  # noqa: E402
from ledger import Ledger  # noqa: E402

EXT = {"image/svg+xml": "svg", "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "application/pdf": "pdf"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(HERE, "..", "data"))
    ap.add_argument("--out", default=os.path.join(HERE, "..", "site"))
    ap.add_argument("--base", default="/halal-chain/")
    ap.add_argument("--site-url", default="https://far-east91.github.io/halal-chain")
    ap.add_argument("--portal", default="")
    ap.add_argument("--person-docs", action="store_true",
                    help="publish slaughterman photos / certificate scans (personal data; off by default)")
    a = ap.parse_args()
    base, site_url = "/" + a.base.strip("/") + "/", a.site_url.rstrip("/")

    led = Ledger(a.data)
    if not os.path.exists(led.file):
        os.makedirs(a.data, exist_ok=True)
        S.seed(a.data)
        print("seeded demo network")
    chain = led.load()
    problems = led.check_integrity(chain)
    if problems:
        sys.exit("ledger integrity check failed: " + "; ".join(problems))
    store = FileStore(os.path.join(a.data, "files"))
    st = C.build_state(chain)
    today = date.today()

    shutil.rmtree(a.out, ignore_errors=True)
    for d in ("static", "data/verify", "files", "qr", "v"):
        os.makedirs(os.path.join(a.out, d), exist_ok=True)

    def dump(rel, obj):
        with open(os.path.join(a.out, rel), "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, separators=(",", ":"), default=str)

    # documents referenced on-chain (slaughterman photos / certificates), named with an extension so Pages serves the right type
    filemap = {}
    for sm in st.slaughtermen.values() if a.person_docs else []:
        for h in (sm.get("photo_hash"), sm.get("cert_doc_hash")):
            got = store.get(h) if h else None
            if got and got[2]:
                rel = f"files/{h}.{EXT.get(got[1], 'bin')}"
                with open(os.path.join(a.out, rel), "wb") as fh:
                    fh.write(got[0])
                filemap[h] = rel
    dump("data/files.json", filemap)

    # verdicts for every lot and batch, plus a QR and a page per code
    def mark_docs(n):
        sm = n.get("slaughterman")
        if sm:
            sm["photo_status"] = store.check(sm.get("photo_hash"))
            sm["cert_doc_status"] = store.check(sm.get("cert_doc_hash"))
            if not a.person_docs:
                sm["photo_hash"] = sm["cert_doc_hash"] = None
                sm["restricted"] = True
        for i in n["inputs"]:
            mark_docs(i)

    codes = list(st.items)
    for code in codes:
        r = C.verify_product(chain, problems, code, today)
        r["checked_at"] = f"{today} (snapshot)"
        mark_docs(r["journey"])
        dump(f"data/verify/{code}.json", r)
        segno.make(f"{site_url}/v/{code}/", error="m").save(os.path.join(a.out, "qr", f"{code}.svg"), scale=6, border=2)
    dump("data/products.json", [{"code": k, "name": v["product_name"], "featured": k in S.FEATURED} for k, v in st.items.items() if v["kind"] == "lot"])
    dump("data/chain.json", chain)
    dump("data/directory.json", {"today": str(today), "facilities": C.directory(st, today)})

    # pages and assets
    for f in ("common.js", "i18n.js", "diagram.js", "chaincheck.js", "style.css", "logo.svg", "jsQR.js"):
        src = os.path.join(APP, "static", f)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(a.out, "static", f))
        elif f == "jsQR.js":
            print("note: app/static/jsQR.js missing (run scripts/setup.sh); in-page camera scan will be unavailable")
    cfg = json.dumps({"base": base, "portal": a.portal or site_url, "snapshot": str(today)})

    def page(name, chaincheck):
        with open(os.path.join(APP, "static", name), encoding="utf-8") as fh:
            html = fh.read()
        html = html.replace('"/static/', f'"{base}static/')
        extra = f'\n<script src="{base}static/chaincheck.js"></script>' if chaincheck else ""
        html = html.replace(f'<script src="{base}static/common.js"></script>',
                            f'<script>window.HC_STATIC = {cfg};</script>\n<script src="{base}static/common.js"></script>{extra}', 1)
        assert "window.HC_STATIC" in html, f"{name} layout changed; update export_static.py"

        def _ver(m):  # cache-busting: style.css?v=<content hash>
            f = os.path.join(a.out, "static", m[2])
            if not os.path.exists(f):
                return m[0]
            with open(f, "rb") as fh:
                return f'"{m[1]}{m[2]}?v={hashlib.sha256(fh.read()).hexdigest()[:10]}"'
        return re.sub(r'"(' + re.escape(base) + r'static/)([\w.-]+)"', _ver, html)

    html, dhtml = page("index.html", True), page("directory.html", False)
    pages = [(p, html) for p in ["index.html", "404.html"] + [f"v/{c}/index.html" for c in codes]] + [("directory/index.html", dhtml)]
    for p, body in pages:
        os.makedirs(os.path.dirname(os.path.join(a.out, p)) or a.out, exist_ok=True)
        with open(os.path.join(a.out, p), "w", encoding="utf-8") as fh:
            fh.write(body)
    open(os.path.join(a.out, ".nojekyll"), "w").close()
    print(f"static site: {len(codes)} codes, {len(chain)} blocks, {len(filemap)} documents → {a.out}")


if __name__ == "__main__":
    main()
