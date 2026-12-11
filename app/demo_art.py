"""Server-generated placeholder art for the demo: an illustrated passport-style portrait
(not a real person) and a specimen slaughterer certificate. Both are marked SAMPLE."""
import base64
from html import escape

PALETTES = [("#dfe9f3", "#2f4a63", "#c99a74", "#1f2a33"), ("#f1e7da", "#5a3d2b", "#b98563", "#22201e"),
            ("#e3efe6", "#2d5640", "#d2a47f", "#1b1b1b")]


def avatar_svg(seed: int, name: str) -> bytes:
    bg, shirt, skin, hair = PALETTES[seed % len(PALETTES)]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="350" height="450" viewBox="0 0 350 450">
<rect width="350" height="450" fill="{bg}"/>
<path d="M40 450 C50 350 110 320 175 320 C240 320 300 350 310 450Z" fill="{shirt}"/>
<path d="M150 300 h50 v35 c-10 12 -40 12 -50 0z" fill="{skin}"/>
<ellipse cx="175" cy="215" rx="72" ry="88" fill="{skin}"/>
<path d="M103 200 C100 140 130 118 175 118 C220 118 250 140 247 200 C240 165 215 150 175 150 C135 150 110 165 103 200Z" fill="{hair}"/>
<rect x="110" y="96" width="130" height="44" rx="6" fill="#111"/>
<ellipse cx="148" cy="215" rx="7" ry="5" fill="#2a2a2a"/><ellipse cx="202" cy="215" rx="7" ry="5" fill="#2a2a2a"/>
<path d="M175 222 q-6 22 0 28" stroke="#8a5f45" stroke-width="3" fill="none"/>
<path d="M155 268 q20 12 40 0" stroke="#7a4636" stroke-width="4" fill="none" stroke-linecap="round"/>
<rect x="0" y="414" width="350" height="36" fill="#000" opacity=".55"/>
<text x="175" y="438" font-family="sans-serif" font-size="16" fill="#fff" text-anchor="middle">SAMPLE PHOTO · {escape(name)}</text>
</svg>'''.encode()


def certificate_svg(sm: dict, facility: str, issuer: str, photo: bytes) -> bytes:
    ph = "data:image/svg+xml;base64," + base64.b64encode(photo).decode()
    e = lambda k: escape(str(sm.get(k, "")))  # noqa: E731
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="700" viewBox="0 0 1000 700">
<rect width="1000" height="700" fill="#fffdf6"/>
<rect x="18" y="18" width="964" height="664" fill="none" stroke="#0f7b4a" stroke-width="6"/>
<rect x="30" y="30" width="940" height="640" fill="none" stroke="#c9a227" stroke-width="2"/>
<text x="500" y="95" font-family="Georgia,serif" font-size="34" fill="#0b3d2a" text-anchor="middle" font-weight="bold">SIJIL PENYEMBELIH HALAL</text>
<text x="500" y="130" font-family="Georgia,serif" font-size="20" fill="#333" text-anchor="middle">Halal Slaughterer Certificate</text>
<text x="500" y="160" font-family="sans-serif" font-size="15" fill="#666" text-anchor="middle">{escape(issuer)}</text>
<image href="{ph}" x="70" y="210" width="210" height="270"/>
<rect x="70" y="210" width="210" height="270" fill="none" stroke="#999"/>
<g font-family="sans-serif" font-size="20" fill="#222">
<text x="330" y="235" fill="#666" font-size="15">NAMA / NAME</text><text x="330" y="262" font-weight="bold" font-size="24">{e("name")}</text>
<text x="330" y="305" fill="#666" font-size="15">NO. SIJIL / CERTIFICATE NO.</text><text x="330" y="330">{e("licence_no")}</text>
<text x="330" y="372" fill="#666" font-size="15">ID PENYEMBELIH / SLAUGHTERMAN ID</text><text x="330" y="397">{e("slaughterman_id")}</text>
<text x="330" y="439" fill="#666" font-size="15">PREMIS / PREMISES</text><text x="330" y="464">{escape(facility)}</text>
<text x="330" y="506" fill="#666" font-size="15">SAH SEHINGGA / VALID UNTIL</text><text x="330" y="531" font-weight="bold">{e("valid_to")}</text>
</g>
<text x="70" y="610" font-family="sans-serif" font-size="14" fill="#555">Trained and assessed in halal slaughter procedure. Valid only at the premises named above.</text>
<text x="500" y="420" font-family="sans-serif" font-size="110" fill="#b3261e" opacity=".13" text-anchor="middle" transform="rotate(-18 500 420)" font-weight="bold">SPECIMEN · SAMPLE</text>
</svg>'''.encode()
