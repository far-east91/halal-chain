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
- `http://HOST:8090/login` is the staff sign-in page. Sessions are a signed cookie lasting 12 hours (HttpOnly, SameSite=Lax, Secure on HTTPS). After 8 failed sign-ins in 15 minutes an address is blocked for the rest of that window (30 for a username from any address). Scripts can still use HTTP Basic auth.

### Staff accounts and roles
Accounts live in `data/users.json` (PBKDF2-SHA256 password hashes, file mode 0600). On first start the `HC_USER` / `HC_PASS` account is created as an **admin**. If you change `HC_PASS` later, that admin's password is reset to the new value. The admin adds everyone else in **portal → Users**. Each new account gets a one-time temporary password and must choose its own password at first sign-in.

| Role | Can do |
|---|---|
| Admin | everything, including user accounts, the tamper test and resetting the demo |
| Halal authority | act as the authority: certificates, inspections, suspensions, licences, recalls, document uploads |
| Facility | act only as its own organisation: slaughter batches, product lots, hand-overs, recalls of its own lots, pack labels |
| Viewer | read-only dashboard and ledger |

Every ledger entry records which account entered it (`entered_by`). Sign-ins, account changes and entries go to `data/access.log`. Resetting a password or disabling an account signs that person out at once.

### Recalls
The authority, or the organisation that made an item, can sign a **RECALL_ITEM** record (portal → Authority or Processing). Every product made from the recalled item then shows a red **RECALLED** banner with the reason. The halal verdict stays visible but faded. Demo: **HC-1006**.

### Per-pack labels and cloned-label alerts
Portal → Processing → *Pack labels* prints a sheet with one QR code per pack: `/v/CODE?s=SERIAL&k=TAG`, where `TAG` is an HMAC over the code and serial with a server secret (`data/.label_key`). A made-up serial or tag shows *not a valid label*. Each consumer scan is counted in `data/scans.db`. The device is stored as a keyed hash, never the raw IP. Scans by signed-in staff are not counted. If one pack's label is scanned on `HC_CLONE_DEVICES` (default 3) or more different phones, the consumer sees a warning and the dashboard raises an alert. On a demo server the home page offers three sample labels: genuine, copied and forged.

### Report a problem (consumers → authority)
Under every scan result there is a **🚩 Report a problem with this product** button. The shopper picks what is wrong (copied label, code not found, tampered pack, doubts…). They can add the shop, the town or their GPS location, a photo (shrunk on the phone to about 1600 px) and, if they choose, a phone number or email.
Reports are **tips, not ledger records**. Anyone can send one, so they go to `data/reports.db` (photos to `data/reports/`), and the halal authority triages them in **portal → Reports** (new → investigating → closed, with an officer note).
Only admin, authority and viewer accounts can see them. Facility accounts cannot. Each phone can send 5 reports an hour, with 300 a day in total, and the phone itself is stored only as a keyed hash.
On the GitHub Pages site the button opens the same product on the live server.

### Public directory of halal premises
`/directory` lists every slaughterhouse and processor with its certificates, scope, current status (certified / suspended / expired), last inspection result and next inspection due date. It is worked out from the ledger on the day.
Inspection findings and people's details are not shown. The GitHub Pages export includes it too (`directory/`).

### Weight check (mass balance)
Each new product lot must state **packs**, **net kg per pack** and **meat share %**. A lot may not claim more meat than its inputs still hold.
A slaughter batch holds `head count × usable kg per animal`: poultry 1.6, cattle 220, buffalo 240, goat 16, sheep 20 (placeholders in `YIELD_KG`, `app/contracts.py`). Anything earlier lots used is subtracted.
- **Too many packs:** the lot is refused before it is signed. The portal form shows the calculation as you type.
- **Consumer view:** the scan page shows a *Pack count fits the meat available* check, for example "2,300 packs × 1.5 kg = 3,450 kg, drawn from AS-2612-001".
- **Recalled inputs:** they cannot be used in new lots.

Demo: as Dapur Nusantara, try 2,000 × 1 kg packs from AS-2612-002 (1,230 kg left).

### Executive summary and trend charts
**Portal → Summary** (admin, authority and viewer accounts) gives one page for management:
- **Filters:** period (7 days to 12 months) and facility, at the top.
- **Headline numbers:**
  - the share of product lots that verify as halal;
  - animals slaughtered, halal meat produced, packs labelled, consumer scans and consumer reports.
  - Each has a sparkline and the change against the previous period (shown only when the ledger covers that period).
- **Key points:** short sentences generated from the data.
- **Six related charts:**
  - halal meat by species;
  - product lots by consumer result;
  - scans per day;
  - most-scanned products;
  - consumer reports by type and follow-up status;
  - premises standing and inspection pass rate.
- **Facility table:** packs, verification rate, mass-balance use, scans, reports and last inspection.

Every chart has a hover tooltip and a **Table** view. **Download CSV** exports the figures, and **Print / save PDF** gives a clean printed report.
The dashboard shows three of the charts for the last 8 weeks.
Facility accounts do not see network-wide figures.

Charts are plain SVG (`app/static/charts.js`, no libraries). Colours follow a colour-blind-checked palette: species keep fixed colours, and consumer results use status colours that always come with an icon.
The demo seed adds 90 days of routine, fictional production (lots `HC-0101`…), scans and reports, so the charts have a trend to show. The consumer page still offers only the six demo stories.

### Backups
`scripts/backup.py --dest DIR --keep 14` writes `halal-chain-<time>.tar.gz` (mode 0600) holding the ledger, keys, accounts, files and the scan/report databases. SQLite files are copied safely while the app runs.
`deploy/halal-chain-backup.{service,timer}` run it daily at 03:15. The archives hold signing keys and password hashes, so keep off-site copies somewhere private.

### Bahasa Melayu / English
The consumer pages have a **BM | EN** switch. The choice is remembered on the device, and phones set to Malay start in BM. The staff portal is in English.

On first start it seeds the demo network into `data/` (ledger, demo signing keys, sample photos). `data/` is git-ignored and never reaches the repo.
To run it as a service, see `deploy/halal-chain.service`.
The in-page camera scanner needs HTTPS (or localhost). A phone's own camera app works anywhere.

To build the static site by hand: `.venv/bin/python scripts/export_static.py --out site`

## What a scan shows
- **Diagram**: one row per party (halal authority, slaughterhouse, processor, retailer). Columns are the product's steps in date order. Solid arrows show the product moving. Above each step are the certificate, inspection and slaughterman licence it relied on, linked by dashed lines (red when the record is a FAIL or suspension). Tap a box to highlight its links.
- **Steps & checks**: each rule with ✓ / ! / ✗ and the block that proves it.
- **Full history**: every signed record behind the product.
- **Slaughterman**: passport-size photo, certificate number, premises, validity and the certificate image. Photos and certificates are stored off-chain under `data/files/`, and their SHA-256 is signed on-chain. The page shows *matches ledger record* or *ALTERED*, and an altered file is never served.
  Photos and certificate scans are personal data under the PDPA, so they are **shown to signed-in staff only**. The public sees the slaughterman's name, licence number, validity and whether the files still match the ledger. Set `HC_PUBLIC_PERSON_DOCS=1` (or `export_static.py --person-docs`) to publish them. Demo photos are illustrations marked SAMPLE, not real people.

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
6. A lot's packs × weight × meat share fits the meat its inputs still held (mass balance; refused at write time).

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
| HC-1006 | Chicken balls: lot recalled by the authority (supplier's certificate withdrawn) | ⛔ Recalled |
| HC-9999 | Not on the ledger (fake label) | ❓ Not found |

## POC shortcuts and path to production
- **One node, and it holds every organisation's key.** In production, run a permissioned network (e.g. Hyperledger Fabric or Besu) with validator nodes at JAKIM, the state JAINs and DVS. Each company signs with its own key on a device or HSM.
- Pull certificate status from JAKIM's systems (MYeHALAL) instead of re-keying it. Add the DVS veterinary health mark and recognised foreign certification bodies for imported meat.
- Mass balance uses placeholder yields per animal. Replace them with weighed carcass weights recorded at the slaughterhouse.
- Print per-pack labels on tamper-evident stock. Rotate `data/.label_key` per production line and keep it in an HSM.
- Optional evidence: slaughter-line CCTV or IoT hashes anchored per batch.
- Reference standard: MS1500:2019 (halal food).
