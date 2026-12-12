# HalalChain: halal traceability on a blockchain (POC)

Scan the QR code on a pack of chicken, beef or another meat product to see its full history. The system then confirms the animal was
**slaughtered at a halal-certified facility whose latest halal inspection was a PASS on the slaughter date**,
and that every later processing step was certified too.

All companies, people and certificate numbers in the demo are fictional, and the halal authority is simulated.

## Two ways to run it

**1. Public scan site on GitHub Pages:** https://far-east91.github.io/halal-chain
A GitHub Action (`.github/workflows/pages.yml`) seeds the demo ledger, evaluates every product with the same rule engine (`app/contracts.py`) and publishes static pages, one per product code, each with its own QR code.
It also publishes the ledger (public keys and signed records only), and **the visitor's browser re-checks every block hash, Merkle root and Ed25519 signature** (`app/static/chaincheck.js`), so nobody has to trust the web host.
It rebuilds on every push and daily. Pages is read-only, so the staff portal links to the live server.
One-time setup: repo **Settings → Pages → Source: GitHub Actions**.

**2. Full system (server + staff portal):**
```sh
scripts/setup.sh        # venv + dependencies + pinned jsQR (checksum-verified)
HC_USER=admin HC_PASS='choose-a-password' .venv/bin/python app/server.py --port 8090
```
- `http://HOST:8090/` is the consumer page: scan or type a code. QR codes open `/v/<code>`.
- `http://HOST:8090/portal` is the staff portal: a **dashboard** (facilities cleared, product verdicts, items needing attention, recent ledger activity, slaughtermen licences, sign-in activity), plus the authority, slaughterhouse, processor and ledger screens.
- `http://HOST:8090/login` is the staff sign-in page. Sessions are a signed cookie lasting 12 hours (HttpOnly, SameSite=Lax, Secure on HTTPS); changing `HC_PASS` signs everyone out. After 8 failed sign-ins in 15 minutes an address is blocked for the rest of that window (30 for a username from any address). Sign-ins are logged to `data/access.log`. Scripts can still use HTTP Basic auth.

On first start it seeds the demo network into `data/` (ledger, demo signing keys, sample photos). `data/` is git-ignored and never reaches the repo.
To run it as a service, see `deploy/halal-chain.service`.
The in-page camera scanner needs HTTPS (or localhost). A phone's own camera app works anywhere.

To build the static site by hand: `.venv/bin/python scripts/export_static.py --out site`

## What a scan shows
- **Diagram**: one row per party (halal authority, slaughterhouse, processor, retailer). Columns are the product's steps in date order. Solid arrows show the product moving. Above each step are the certificate, inspection and slaughterman licence it relied on, linked by dashed lines (red when the record is a FAIL or suspension). Tap a box to highlight its links.
- **Steps & checks**: each rule with ✓ / ! / ✗ and the block that proves it.
- **Full history**: every signed record behind the product.
- **Slaughterman**: passport-size photo, certificate number, premises, validity and the certificate image. Photos and certificates are stored off-chain under `data/files/`, and their SHA-256 is signed on-chain. The page shows *matches ledger record* or *ALTERED*, and an altered file is never served.
  Demo photos are illustrations marked SAMPLE, not real people. Real photos are personal data under the PDPA. Set `HC_PUBLIC_PERSON_DOCS=0` to show them to logged-in staff only.

## Who does what

| Party | Signs on the ledger |
|---|---|
| Halal authority (JAKIM / state JAIN, simulated) | registers organisations, issues certificates (with scope: poultry, cattle, goat…, processing), records inspections (PASS/FAIL), suspends / reinstates / revokes, licenses slaughtermen |
| Slaughterhouse (RPH) | slaughter batches (species, head count, date, slaughterman), packs lots, hands over |
| Processor | product lots made from batches it holds, prints QR labels, hands over |
| Distributor / retailer | receives hand-overs |
| Consumer | scans the QR code and sees the verdict, the journey and the full ledger history |

## The halal rules (`app/contracts.py`)
Every scan recomputes the rules from the ledger. No stored "halal = true" flag exists, so none can be forged. For **each** slaughter batch and processing lot in the product's tree:
1. The facility held a halal certificate covering that species or activity **on the date of the work** (not expired, suspended or revoked).
2. The facility's latest inspection on or before that date was a **PASS** and no older than `MAX_AUDIT_AGE_DAYS` (365, placeholder; set it to the authority's real interval).
3. The slaughterman was licensed, attached to that facility, and the licence was valid.
4. The record was written within `MAX_RECORDING_DELAY_DAYS` (3) of the work. This means a suspended facility can't backdate batches.
5. The ledger's hashes and signatures are all intact.

A product made while compliant from a facility that is **now** suspended shows as *verified with a note*.

Write rules: only the authority's key can certify, inspect or suspend. Only a facility's own key can record its batches. Facilities can only process or hand over items they currently hold.

## Ledger (`app/ledger.py`)
- Each transaction is signed with Ed25519 by the submitting organisation. The authority's public key is anchored in the genesis block, and the authority registers everyone else's key.
- Each block contains the previous block's hash and a Merkle root, and is sealed with the validator's signature.
- **Tamper test** (portal → Ledger): edits a stored block directly. The verify page then reports *ledger integrity failure*, and writes stop until the ledger is restored.

## Demo codes
| Code | Story | Verdict |
|---|---|---|
| HC-1001 | Whole chicken, certified RPH, fresh PASS inspection | ✅ Verified |
| HC-1005 | Chicken sausage: certified RPH → certified processor | ✅ Verified |
| HC-1002 | Beef rendang: slaughtered *before* the RPH failed inspection and was suspended | ⚠️ Verified with note |
| HC-1003 | Minced beef: slaughtered *after* the suspension | ❌ Not verified |
| HC-1004 | Chicken: RPH certificate expired, inspection overdue | ❌ Not verified |
| HC-9999 | Not on the ledger (fake label) | ❓ Not found |

## POC shortcuts and path to production
- **One node, and it holds every organisation's key.** In production, run a permissioned network (e.g. Hyperledger Fabric or Besu) with validator nodes at JAKIM, the state JAINs and DVS. Each company signs with its own key on a device or HSM.
- Pull certificate status from JAKIM's systems (MYeHALAL) instead of re-keying it. Add the DVS veterinary health mark and recognised foreign certification bodies for imported meat.
- Add mass balance: limit how many halal packs can be labelled from a batch's weight, so one genuine batch can't "cover" unlimited product.
- Use serialised, tamper-evident QR labels (one code per pack, with scan counters to spot cloned labels).
- Optional evidence: slaughter-line CCTV or IoT hashes anchored per batch.
- Reference standard: MS1500:2019 (halal food).
