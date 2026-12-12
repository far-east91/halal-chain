/* Bahasa Melayu for the consumer page. English is the source text: T('English {x}', {x}) returns the
   Malay version when BM is selected, else the English. Ledger text produced by the server (check labels,
   details, history titles) is translated by patterns in TX(); anything unmatched stays in English. */
const MS = {
  'Semak Halal · Verify halal origin': 'Semak Halal · Sahkan asal halal',
  'Verify': 'Semak', 'Staff portal': 'Portal kakitangan', 'Staff portal ↗': 'Portal kakitangan ↗',
  'Is this product really halal?': 'Adakah produk ini benar-benar halal?',
  'Scan the QR on the pack, or type the product code. We check the ledger to confirm the meat was slaughtered and processed in facilities that held a valid halal certificate and had passed their latest halal inspection on the day the work was done.':
    'Imbas kod QR pada pek, atau taip kod produk. Kami menyemak lejar untuk memastikan daging disembelih dan diproses di premis yang memegang sijil halal yang sah dan lulus pemeriksaan halal terkini pada hari kerja itu dilakukan.',
  'Product code, e.g. HC-1001': 'Kod produk, cth. HC-1001',
  '📷 Scan QR code with camera': '📷 Imbas kod QR dengan kamera',
  'Point the camera at the QR code on the pack…': 'Halakan kamera ke kod QR pada pek…',
  'Cancel': 'Batal', 'Demo products:': 'Produk demo:', 'fake label': 'label palsu', 'Demo pack labels:': 'Label pek demo:',
  'HC-1001 pack #3 · genuine label': 'HC-1001 pek #3 · label tulen',
  'HC-1001 pack #7 · copied label (demo)': 'HC-1001 pek #7 · label disalin (demo)',
  'HC-1001 pack #9 · forged security code': 'HC-1001 pek #9 · kod keselamatan palsu',
  'Checking the ledger…': 'Menyemak lejar…',
  'Proof of concept. The halal authority, companies and certificates shown are simulated.':
    'Bukti konsep. Pihak berkuasa halal, syarikat dan sijil yang dipaparkan adalah simulasi.',
  // verdicts
  'HALAL VERIFIED': 'DISAHKAN HALAL',
  'Every step went through certified, inspected facilities.': 'Setiap langkah melalui premis yang diperakui dan diperiksa.',
  'HALAL VERIFIED — WITH NOTE': 'DISAHKAN HALAL — DENGAN NOTA',
  'Every step was compliant when the product was made, but something has changed since. See the note below.':
    'Setiap langkah patuh semasa produk dibuat, tetapi ada perubahan sejak itu. Lihat nota di bawah.',
  'NOT VERIFIED': 'TIDAK DISAHKAN',
  'At least one step was NOT done under a valid halal certificate and inspection. Do not rely on any halal label on this pack.':
    'Sekurang-kurangnya satu langkah TIDAK dilakukan di bawah sijil dan pemeriksaan halal yang sah. Jangan bergantung pada label halal pada pek ini.',
  'CODE NOT FOUND': 'KOD TIDAK DITEMUI',
  'This code is not on the ledger. The label may be counterfeit. Report it to the halal authority.':
    'Kod ini tiada dalam lejar. Label mungkin palsu. Laporkan kepada pihak berkuasa halal.',
  'LEDGER INTEGRITY FAILURE': 'KEGAGALAN INTEGRITI LEJAR',
  'The ledger failed its cryptographic checks, so no result can be trusted. Try again later.':
    'Lejar gagal semakan kriptografi, jadi tiada keputusan boleh dipercayai. Cuba lagi kemudian.',
  'RECALLED — DO NOT CONSUME': 'DITARIK BALIK — JANGAN MAKAN',
  '{by} recalled {item} on {date}: {reason}': '{by} menarik balik {item} pada {date}: {reason}',
  'This product was made from {item}, which has been recalled.': 'Produk ini dibuat daripada {item}, yang telah ditarik balik.',
  'Do not eat it. Return it to the shop or throw it away.': 'Jangan makan. Pulangkan ke kedai atau buang.',
  'Halal check of the product itself, before the recall: {v}': 'Semakan halal produk itu sendiri, sebelum penarikan: {v}',
  'Problems found': 'Masalah ditemui',
  // per-pack labels
  'Genuine pack label #{n}. This is the first time it has been checked.': 'Label pek tulen #{n}. Ini kali pertama ia disemak.',
  'Genuine pack label #{n}. Checked {scans} times on {devices} phone(s) since {first}.': 'Label pek tulen #{n}. Disemak {scans} kali pada {devices} telefon sejak {first}.',
  'Warning: pack label #{n} has been checked on {devices} different phones since {first}.': 'Amaran: label pek #{n} telah disemak pada {devices} telefon berbeza sejak {first}.',
  'A genuine label is usually checked once or twice. This one may have been copied onto fake packs. Check the packaging carefully and report it to the halal authority.':
    'Label tulen biasanya disemak sekali atau dua kali. Label ini mungkin telah disalin pada pek palsu. Periksa pembungkusan dengan teliti dan laporkan kepada pihak berkuasa halal.',
  'This label\'s security code is not valid.': 'Kod keselamatan label ini tidak sah.',
  'The serial number may be forged. Do not trust the halal label on this pack, and report it to the halal authority.':
    'Nombor siri mungkin dipalsukan. Jangan percaya label halal pada pek ini, dan laporkan kepada pihak berkuasa halal.',
  '(staff scan, not counted)': '(imbasan kakitangan, tidak dikira)',
  // product card
  'Product code': 'Kod produk', 'Best before': 'Baik sebelum', 'Lot size': 'Saiz lot', '{n} packs': '{n} pek', 'Checked': 'Disemak',
  'Show this product\'s QR code': 'Tunjuk kod QR produk ini', 'Scan with a phone camera to open this page.': 'Imbas dengan kamera telefon untuk membuka halaman ini.',
  '📊 Diagram': '📊 Rajah', '✓ Steps & checks': '✓ Langkah & semakan', '📜 Full history': '📜 Sejarah penuh',
  'Journey diagram': 'Rajah perjalanan', 'Journey of this product': 'Perjalanan produk ini', 'Full ledger history': 'Sejarah penuh lejar',
  'Every signed record behind this product, oldest first: what happened to it and the certificates and inspections relied on.':
    'Setiap rekod bertandatangan di sebalik produk ini, yang terawal dahulu: apa yang berlaku kepadanya serta sijil dan pemeriksaan yang menjadi sandaran.',
  'signed by': 'ditandatangani oleh', 'block': 'blok', 'entered by': 'dimasukkan oleh',
  'Checked against {n} ledger blocks, all hashes and signatures valid. Each ✓ cites the block that proves it.':
    'Disemak terhadap {n} blok lejar, semua hash dan tandatangan sah. Setiap ✓ merujuk blok yang membuktikannya.',
  'Slaughterhouse (RPH)': 'Rumah sembelih (RPH)', 'Processing plant': 'Kilang pemprosesan', 'Retailer': 'Peruncit', 'Distributor': 'Pengedar',
  'Slaughter batch': 'Kelompok sembelihan', 'Lot': 'Lot', 'Slaughterman {name} — licence & photo': 'Penyembelih {name} — lesen & foto',
  '{n} checks': '{n} semakan', 'Delivered to {to}': 'Dihantar ke {to}', 'from {from}': 'dari {from}',
  'Camera needs HTTPS (or localhost). You can also scan with the phone camera app.': 'Kamera memerlukan HTTPS. Anda juga boleh imbas dengan aplikasi kamera telefon.',
  'Camera not available: ': 'Kamera tidak tersedia: ',
  // diagram + modal
  'Compliant': 'Patuh', 'Note': 'Nota', 'Non-compliant': 'Tidak patuh',
  'Halal authority': 'Pihak berkuasa halal', 'Slaughterhouse': 'Rumah sembelih', 'Processor': 'Pemproses',
  'product moved': 'produk berpindah', 'record the step relied on': 'rekod yang menjadi sandaran',
  'Tap a box to highlight its links. Tap a slaughterman\'s photo for the licence and certificate.': 'Ketik kotak untuk menyerlahkan pautannya. Ketik foto penyembelih untuk lesen dan sijil.',
  'Product steps →': 'Langkah produk →', 'Step {i}': 'Langkah {i}', 'Slaughterman': 'Penyembelih',
  'Halal slaughterman': 'Penyembelih halal', 'Name': 'Nama', 'Slaughterman ID': 'ID penyembelih', 'Certificate no.': 'No. sijil',
  'Premises': 'Premis', 'Valid until': 'Sah hingga', '✓ valid today': '✓ sah hari ini', '✗ expired': '✗ tamat tempoh', 'Issued by': 'Dikeluarkan oleh',
  'Ledger record': 'Rekod lejar', 'Photo': 'Foto', 'Certificate': 'Sijil', 'Slaughterer certificate': 'Sijil penyembelih',
  'Tap to open full size.': 'Ketik untuk buka saiz penuh.', 'No photo': 'Tiada foto', 'not provided': 'tidak diberi',
  'Photo and certificate are visible to authorised staff only.': 'Foto dan sijil hanya boleh dilihat oleh kakitangan yang diberi kuasa.',
  'No certificate file on record.': 'Tiada fail sijil dalam rekod.', 'Restricted.': 'Terhad.', 'Open certificate (PDF) ↗': 'Buka sijil (PDF) ↗',
  '✓ matches ledger record': '✓ sepadan dengan rekod lejar', '✗ file ALTERED since recorded': '✗ fail DIUBAH sejak direkod', '✗ file missing': '✗ fail tiada',
  // in-browser ledger check (static site)
  '🔒 Checking the ledger in your browser…': '🔒 Menyemak lejar dalam pelayar anda…',
  'Ledger checked in your browser:': 'Lejar disemak dalam pelayar anda:',
  '{n} blocks, every hash link and Ed25519 signature valid, and all {m} records behind this product are in it.':
    '{n} blok, setiap pautan hash dan tandatangan Ed25519 sah, dan kesemua {m} rekod di sebalik produk ini ada di dalamnya.',
  'Ledger check FAILED in your browser.': 'Semakan lejar GAGAL dalam pelayar anda.', "Don't trust this page.": 'Jangan percaya halaman ini.',
  // navigation, report a problem, directory
  'Premises': 'Premis', 'Staff': 'Staf', 'Staff ↗': 'Staf ↗',
  'Report a problem with this product': 'Laporkan masalah produk ini',
  'Report to the halal authority': 'Lapor kepada pihak berkuasa halal',
  'Your report goes to halal officers, not to the shop.': 'Laporan anda dihantar kepada pegawai halal, bukan kepada kedai.',
  'Product': 'Produk', 'pack #{n}': 'pek #{n}', 'What is wrong?': 'Apakah masalahnya?', 'Choose…': 'Pilih…',
  'Label looks copied or fake': 'Label kelihatan disalin atau palsu',
  'Code not found / not on the ledger': 'Kod tidak ditemui / tiada dalam lejar',
  'Packaging damaged, re-labelled or tampered': 'Bungkusan rosak, dilabel semula atau diusik',
  'Sold as halal, but I have doubts': 'Dijual sebagai halal, tetapi saya ragu-ragu',
  'Expired or badly stored': 'Tamat tempoh atau disimpan dengan tidak betul', 'Other': 'Lain-lain',
  'Where did you buy it? (shop name)': 'Di mana anda membelinya? (nama kedai)', 'Town or address': 'Bandar atau alamat',
  'Use my location': 'Guna lokasi saya', 'What did you notice?': 'Apa yang anda perhatikan?',
  'Photo of the pack or label (optional)': 'Gambar pek atau label (pilihan)',
  'Phone or email, if the officer may contact you (optional)': 'Telefon atau e-mel, jika pegawai boleh menghubungi anda (pilihan)',
  'Only halal authority staff can see your report and contact details.': 'Hanya kakitangan pihak berkuasa halal boleh melihat laporan dan butiran hubungan anda.',
  'Send report': 'Hantar laporan', 'Sending…': 'Menghantar…', 'Photo could not be read.': 'Gambar tidak dapat dibaca.',
  '📍 Location added': '📍 Lokasi ditambah', 'Location is not available on this phone.': 'Lokasi tidak tersedia pada telefon ini.',
  'Choose what is wrong.': 'Pilih apakah masalahnya.',
  'Thank you. Report #{id} has been sent to the halal authority.': 'Terima kasih. Laporan #{id} telah dihantar kepada pihak berkuasa halal.',
  'Choose what is wrong and give the product code.': 'Pilih apakah masalahnya dan berikan kod produk.',
  'Tell us what is wrong, where you bought it, or add a photo.': 'Beritahu kami masalahnya, di mana anda membelinya, atau tambah gambar.',
  'Too many reports from this phone. Please try again in an hour.': 'Terlalu banyak laporan dari telefon ini. Sila cuba lagi dalam sejam.',
  'Photo must be a JPEG, PNG or WebP under 2.5 MB.': 'Gambar mestilah JPEG, PNG atau WebP bawah 2.5 MB.',
  'Too large — use a smaller photo.': 'Terlalu besar — guna gambar yang lebih kecil.',
  'Halal premises directory': 'Direktori premis halal',
  'Slaughterhouses and processing plants on the ledger, with their halal certificate and latest inspection. Status is worked out from the ledger today, not typed in by hand.':
    'Rumah sembelihan dan kilang pemprosesan dalam lejar, dengan sijil halal dan pemeriksaan terkini. Status dikira daripada lejar hari ini, bukan ditaip secara manual.',
  'Search name, town or certificate number': 'Cari nama, bandar atau nombor sijil',
  'Halal certified': 'Diperakui halal', 'Certificate suspended': 'Sijil digantung', 'Certificate expired': 'Sijil tamat tempoh',
  'Not currently certified': 'Tidak diperakui buat masa ini', 'active': 'aktif', 'suspended': 'digantung', 'revoked': 'dibatalkan', 'expired': 'tamat tempoh',
  'poultry': 'ayam/unggas', 'cattle': 'lembu', 'buffalo': 'kerbau', 'goat': 'kambing', 'sheep': 'bebiri', 'processing': 'pemprosesan',
  'valid to {d}': 'sah hingga {d}', 'No halal certificate on record': 'Tiada sijil halal dalam rekod',
  'Last halal inspection {d}: {r}': 'Pemeriksaan halal terakhir {d}: {r}', 'PASS': 'LULUS', 'FAIL': 'GAGAL',
  'Never inspected': 'Tidak pernah diperiksa', 'Next inspection due by {d}': 'Pemeriksaan seterusnya sebelum {d}',
  'No premises match your search.': 'Tiada premis sepadan dengan carian anda.',
  '{n} of {m} premises · status as of {d}': '{n} daripada {m} premis · status pada {d}',
  'All types': 'Semua jenis', 'Any status': 'Semua status', 'Not certified now': 'Tidak diperakui sekarang',
};

// Ledger text from the server: [pattern, Malay] pairs, applied in order.
const MS_TX = [
  [/^Pack count fits the meat available \(mass balance\)$/, 'Bilangan pek sepadan dengan daging yang ada (imbangan jisim)'],
  [/^([\d,]+) packs × (\S+) kg × (\S+)% meat = ([\d,]+) kg, drawn as (.+)$/,
    (m, n, w, p, t, src) => `${n} pek × ${w} kg × ${p}% daging = ${t} kg, diambil ${src.replace(/ from /g, ' dari ').replace(/its inputs/, 'bahan inputnya')}`],
  [/^Halal certificate covered '(.+)' on (.+)$/, "Sijil halal meliputi '$1' pada $2"],
  [/^Latest halal inspection before (.+) passed and was current$/, 'Pemeriksaan halal terkini sebelum $1 lulus dan masih sah'],
  [/^Slaughterman holds a valid halal slaughterer licence$/, 'Penyembelih memegang lesen penyembelih halal yang sah'],
  [/^Facility is still in good standing today$/, 'Premis masih berstatus baik hari ini'],
  [/^Recorded on the ledger at the time of work$/, 'Direkod dalam lejar semasa kerja dilakukan'],
  [/^(\S+) active, valid (\S+) → (\S+)$/, '$1 aktif, sah $2 → $3'],
  [/^(\S+) EXPIRED on (\S+)$/, '$1 TAMAT TEMPOH pada $2'],
  [/^(\S+) only starts (\S+)$/, '$1 hanya bermula $2'],
  [/^(\S+) was SUSPENDED from (\S+) \((.+)\)$/, '$1 DIGANTUNG mulai $2 ($3)'],
  [/^(\S+) was REVOKED from (\S+) \((.+)\)$/, '$1 DIBATALKAN mulai $2 ($3)'],
  [/^no halal certificate on record$/, 'tiada sijil halal dalam rekod'],
  [/^facility had never been inspected$/, 'premis tidak pernah diperiksa'],
  [/^inspection (\S+) on (\S+) FAILED: (.*)$/, 'pemeriksaan $1 pada $2 GAGAL: $3'],
  [/^last inspection (\S+) was (\d+) days earlier \(limit (\d+)\) — overdue$/, 'pemeriksaan terakhir $1 ialah $2 hari sebelumnya (had $3) — tertunggak'],
  [/^(\S+) PASS on (\S+) by (.+) \((\d+) days earlier\)$/, '$1 LULUS pada $2 oleh $3 ($4 hari sebelumnya)'],
  [/^(.+) \((\S+)\), valid to (\S+)$/, '$1 ($2), sah hingga $3'],
  [/^(.+)'s licence expired (\S+)$/, 'Lesen $1 tamat $2'],
  [/^(\S+) is not registered$/, '$1 tidak berdaftar'],
  [/^(.+) is registered at another facility$/, '$1 berdaftar di premis lain'],
  [/^block #(\d+) sealed (.+) UTC$/, 'blok #$1 dimeterai $2 UTC'],
  [/^(.+): certificate active, inspections current$/, '$1: sijil aktif, pemeriksaan terkini'],
  [/^(.+) now: (.+)\. Product was made before this\.$/, '$1 kini: $2. Produk dibuat sebelum ini.'],
  [/^Slaughtered \((\w+), (\d+) head\)$/, 'Disembelih ($1, $2 ekor)'],
  [/^Slaughtered$/, 'Disembelih'], [/^Processed & packed$/, 'Diproses & dibungkus'], [/^Handed over$/, 'Diserahkan'], [/^Received$/, 'Diterima'],
  [/^Halal certificate issued$/, 'Sijil halal dikeluarkan'], [/^Certificate issued$/, 'Sijil dikeluarkan'],
  [/^Halal inspection — PASS$/, 'Pemeriksaan halal — LULUS'], [/^Halal inspection — FAIL$/, 'Pemeriksaan halal — GAGAL'],
  [/^Inspection PASS$/, 'Pemeriksaan LULUS'], [/^Inspection FAIL$/, 'Pemeriksaan GAGAL'],
  [/^Certificate suspended$/, 'Sijil digantung'], [/^Certificate reinstated$/, 'Sijil dipulihkan'], [/^Certificate revoked$/, 'Sijil dibatalkan'],
  [/^Slaughterman licensed$/, 'Penyembelih dilesenkan'], [/^Slaughterman record updated$/, 'Rekod penyembelih dikemas kini'], [/^Licence updated$/, 'Lesen dikemas kini'],
  [/^Recalled$/, 'Ditarik balik'],
  [/^(\d+) (poultry|cattle|buffalo|goat|sheep) · batch (.+)$/, (m, n, sp, b) => `${n} ${SPECIES_MS[sp]} · kelompok ${b}`],
  [/^(.+) · lot (.+)$/, '$1 · lot $2'],
  [/^(.+) from (.+)$/, '$1 dari $2'],
];
const SPECIES_MS = { poultry: 'ayam/unggas', cattle: 'lembu', buffalo: 'kerbau', goat: 'kambing', sheep: 'bebiri' };

let LANG = localStorage.getItem('hc_lang') || ((navigator.languages || []).some(l => l.toLowerCase().startsWith('ms')) ? 'ms' : 'en');
function applyLang() {
  window.I18N = LANG === 'ms' ? MS : null;
  window.I18N_TX = LANG === 'ms' ? s => { for (const [re, to] of MS_TX) if (re.test(s)) return s.replace(re, to); return s; } : null;
  document.documentElement.lang = LANG;
  document.querySelectorAll('[data-t]').forEach(el => { el.textContent = T(el.dataset.t); });
  document.querySelectorAll('[data-tp]').forEach(el => { el.placeholder = T(el.dataset.tp); });
  document.querySelectorAll('.lang button').forEach(b => b.classList.toggle('on', b.dataset.lang === LANG));
}
function setLang(l) { LANG = l; localStorage.setItem('hc_lang', l); applyLang(); if (window.onLangChange) window.onLangChange(); }
