"""Off-chain document store. Files are named by their SHA-256; only the hash goes on-chain,
so anyone can prove a photo or certificate is the one the authority recorded."""
import hashlib
import json
import os
import re

TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/pdf": "pdf"}
MAGIC = {"jpg": [b"\xff\xd8\xff"], "png": [b"\x89PNG\r\n\x1a\n"], "webp": [b"RIFF"], "pdf": [b"%PDF-"]}
MAX_BYTES = 3 * 1024 * 1024
HASH_RE = re.compile(r"^[0-9a-f]{64}$")


class FileStore:
    def __init__(self, path):
        self.path = path
        os.makedirs(path, exist_ok=True)
        self.index_file = os.path.join(path, "index.json")

    def _index(self):
        if os.path.exists(self.index_file):
            with open(self.index_file) as fh:
                return json.load(fh)
        return {}

    def put(self, data: bytes, ctype: str, trusted_svg=False):
        if ctype == "image/svg+xml" and trusted_svg:      # only server-generated demo art, never uploads
            ext = "svg"
        else:
            ext = TYPES.get(ctype)
            if not ext:
                raise ValueError("Only JPG, PNG, WEBP or PDF files are accepted")
            if not any(data.startswith(m) for m in MAGIC[ext]) or (ext == "webp" and data[8:12] != b"WEBP"):
                raise ValueError("File content does not match its type")
        if len(data) > MAX_BYTES:
            raise ValueError("File is larger than 3 MB")
        h = hashlib.sha256(data).hexdigest()
        with open(os.path.join(self.path, h), "wb") as fh:
            fh.write(data)
        idx = self._index()
        idx[h] = "image/svg+xml" if ext == "svg" else ctype
        with open(self.index_file, "w") as fh:
            json.dump(idx, fh)
        return h

    def get(self, h):
        """(bytes, content_type, matches_hash) or None."""
        if not HASH_RE.match(h or ""):
            return None
        f = os.path.join(self.path, h)
        if not os.path.exists(f):
            return None
        with open(f, "rb") as fh:
            data = fh.read()
        return data, self._index().get(h, "application/octet-stream"), hashlib.sha256(data).hexdigest() == h

    def check(self, h):
        r = self.get(h) if h else None
        return None if not h else ("missing" if r is None else "ok" if r[2] else "altered")
