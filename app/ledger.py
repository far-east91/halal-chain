"""Permissioned, hash-chained ledger with Ed25519-signed transactions.

Each block holds transactions, the hash of the previous block and a Merkle root,
and is sealed by the validator node's signature. Every transaction is signed by
the organisation that submits it; public keys are anchored on-chain (the halal
authority is anchored in the genesis block and registers everyone else).
Editing any byte of a stored block breaks a hash, a signature, or both.
"""
import base64
import hashlib
import json
import os
import threading
from datetime import datetime, timezone

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


def canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def merkle_root(ids):
    layer = [bytes.fromhex(i) for i in ids] or [b"\x00" * 32]
    while len(layer) > 1:
        if len(layer) % 2:
            layer.append(layer[-1])
        layer = [hashlib.sha256(layer[i] + layer[i + 1]).digest() for i in range(0, len(layer), 2)]
    return layer[0].hex()


class Keystore:
    """Simulated wallets. In production each organisation keeps its own key (HSM / smart card)."""

    def __init__(self, path):
        self.path = path
        os.makedirs(path, exist_ok=True)

    def _file(self, actor):
        return os.path.join(self.path, f"{actor}.pem")

    def get_or_create(self, actor) -> Ed25519PrivateKey:
        f = self._file(actor)
        if os.path.exists(f):
            with open(f, "rb") as fh:
                return serialization.load_pem_private_key(fh.read(), password=None)
        key = Ed25519PrivateKey.generate()
        with open(f, "wb") as fh:
            fh.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
        os.chmod(f, 0o600)
        return key

    def has(self, actor):
        return os.path.exists(self._file(actor))

    @staticmethod
    def pub_b64(key: Ed25519PrivateKey) -> str:
        return b64(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))


def verify_sig(pub_b64: str, sig_b64: str, msg: bytes) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(pub_b64)).verify(base64.b64decode(sig_b64), msg)
        return True
    except (InvalidSignature, ValueError):
        return False


def tx_body(tx):
    return {k: tx[k] for k in ("type", "actor", "ts", "payload")}


def make_tx(key, actor, typ, payload, ts=None):
    body = {"type": typ, "actor": actor, "ts": ts or now_iso(), "payload": payload}
    sig = b64(key.sign(canon(body)))
    return {**body, "sig": sig, "tx_id": sha256(canon(body) + sig.encode())}


def block_header(b):
    return {k: b[k] for k in ("index", "timestamp", "prev_hash", "merkle_root", "validator")}


class Ledger:
    VALIDATOR = "NODE-1"

    def __init__(self, data_dir):
        self.file = os.path.join(data_dir, "chain.json")
        self.keys = Keystore(os.path.join(data_dir, "keys"))
        self.lock = threading.RLock()

    # ---- storage -------------------------------------------------------
    def load(self):
        if not os.path.exists(self.file):
            return []
        with open(self.file, encoding="utf-8") as fh:
            return json.load(fh)

    def save(self, chain):
        tmp = self.file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(chain, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, self.file)

    def _seal(self, chain, txs, ts):
        node_key = self.keys.get_or_create(self.VALIDATOR)
        blk = {
            "index": len(chain),
            "timestamp": ts or now_iso(),
            "prev_hash": chain[-1]["hash"] if chain else "0" * 64,
            "merkle_root": merkle_root([t["tx_id"] for t in txs]),
            "validator": self.VALIDATOR,
            "txs": txs,
        }
        blk["hash"] = sha256(canon(block_header(blk)))
        blk["validator_sig"] = b64(node_key.sign(bytes.fromhex(blk["hash"])))
        return blk

    def genesis(self, authority_id, authority_name, ts=None):
        with self.lock:
            akey = self.keys.get_or_create(authority_id)
            nkey = self.keys.get_or_create(self.VALIDATOR)
            payload = {
                "network": "HalalChain POC",
                "authority": {"org_id": authority_id, "name": authority_name,
                              "pubkey": Keystore.pub_b64(akey)},
                "validators": {self.VALIDATOR: Keystore.pub_b64(nkey)},
            }
            tx = make_tx(akey, authority_id, "GENESIS", payload, ts)
            chain = [self._seal([], [tx], ts)]
            self.save(chain)
            return chain

    def append(self, chain, tx, ts=None):
        """Caller holds the lock and has already validated tx against current state."""
        blk = self._seal(chain, [tx], ts or tx["ts"])
        chain.append(blk)
        self.save(chain)
        return blk

    # ---- integrity -----------------------------------------------------
    @staticmethod
    def check_integrity(chain):
        """Returns list of problems (empty = intact). Replays key registry from the chain itself."""
        problems = []
        pubkeys, validators = {}, {}
        prev = "0" * 64
        for i, b in enumerate(chain):
            where = f"block #{i}"
            if b.get("index") != i:
                problems.append(f"{where}: index out of order")
            if b.get("prev_hash") != prev:
                problems.append(f"{where}: does not link to previous block (prev_hash mismatch)")
            if sha256(canon(block_header(b))) != b.get("hash"):
                problems.append(f"{where}: block header was modified (hash mismatch)")
            if b.get("merkle_root") != merkle_root([t.get("tx_id", "") for t in b.get("txs", [])]):
                problems.append(f"{where}: transaction list was modified (Merkle root mismatch)")
            for t in b.get("txs", []):
                body = canon(tx_body(t))
                if sha256(body + t["sig"].encode()) != t.get("tx_id"):
                    problems.append(f"{where}: transaction {t.get('tx_id', '')[:12]}… content was modified")
                if i == 0 and t["type"] == "GENESIS":
                    a = t["payload"]["authority"]
                    pubkeys[a["org_id"]] = a["pubkey"]
                    validators.update(t["payload"]["validators"])
                pk = pubkeys.get(t["actor"])
                if not pk or not verify_sig(pk, t["sig"], body):
                    problems.append(f"{where}: signature of {t['actor']} is invalid")
                if t["type"] == "REGISTER_ORG":
                    pubkeys[t["payload"]["org_id"]] = t["payload"]["pubkey"]
            vk = validators.get(b.get("validator"))
            if not vk or not verify_sig(vk, b.get("validator_sig", ""), bytes.fromhex(b.get("hash", "00"))):
                problems.append(f"{where}: validator seal is invalid")
            prev = b.get("hash")
        return problems
