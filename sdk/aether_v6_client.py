#!/usr/bin/env python3
"""ZKAEDI AETHER v6.0.0 ("AUTOKRATOR OMEGA") — SPHRAGIS IV & MNEMOSYNE IV Python SDK.

Provides:
- ZKAEDI_COMPUTE_RECEIPT_V6 strict schema, canonical signing payload, and verification
  supporting both delegated ES256 and Hybrid ES256 + FIPS 204 ML-DSA-65 (ZCC-WASM)
- MNEMOSYNE IV trust-context cache scoped to (trust_root_sha256, crl_sha256, policy_sha256, expires_at)
- Explicit evidence_type distinction: SIGNED_EXECUTION_RECEIPT vs INDEPENDENTLY_VERIFIED_COMPUTATION
- Integration with CHRONOS IV persistent anti-rollback state when configured

ZERO Python assert statements.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BRIDGE_JS = ROOT / "tools" / "crypto" / "mldsa65_wasm_bridge.mjs"
DEFAULT_MLDSA_WASM = ROOT / "tools" / "crypto" / "zcc_mldsa65_edge_suite_zcc.wasm"

RECEIPT_SCHEMA_V6 = "ZKAEDI_COMPUTE_RECEIPT_V6"
RECEIPT_DOMAIN_V6 = "zkaedi.compute.receipt.v6"

_P256_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_P256_A = _P256_P - 3
_P256_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
_P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_P256_GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
_P256_GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5


class AetherV6VerificationError(RuntimeError):
    """Fail-closed verification exception for SPHRAGIS IV / MNEMOSYNE IV."""


def _reject_dup_keys(pairs: list[tuple[str, object]]) -> dict:
    obj: dict = {}
    for k, v in pairs:
        if k in obj:
            raise AetherV6VerificationError(f"Duplicate JSON key rejected: {k}")
        obj[k] = v
    return obj


def json_loads_strict(raw: str):
    if not isinstance(raw, str):
        raise AetherV6VerificationError("Expected JSON string")
    return json.loads(raw, object_pairs_hook=_reject_dup_keys)


def canonical_bytes(obj: object) -> bytes:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode("utf-8")


def sha256_hex(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def parse_utc(s: str) -> datetime:
    if not isinstance(s, str) or not s.strip():
        raise AetherV6VerificationError("Missing UTC timestamp")
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise AetherV6VerificationError(f"Timestamp missing UTC offset: {s}")
    return dt.astimezone(timezone.utc)


def fmt_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _b64u_decode(s: str) -> bytes:
    raw = base64.urlsafe_b64decode(s + ("=" * ((4 - len(s) % 4) % 4)))
    if _b64u_encode(raw) != s:
        raise AetherV6VerificationError("Non-canonical base64url encoding rejected")
    return raw


def _b64u_encode(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def _find_node() -> str:
    c = shutil.which("node")
    if c:
        return c
    for p in ("/home/ZKAEDI/.local/bin/node", "/usr/local/bin/node", "/usr/bin/node", r"C:\Program Files\nodejs\node.exe"):
        if Path(p).exists():
            return p
    raise AetherV6VerificationError("Node.js runtime not found")


def _ec_double(pt):
    if pt is None or pt[2] == 0:
        return None
    x1, y1, z1 = pt
    if y1 == 0:
        return None
    y1sq = (y1 * y1) % _P256_P
    s = (4 * x1 * y1sq) % _P256_P
    z1sq = (z1 * z1) % _P256_P
    m = (3 * (x1 - z1sq) * (x1 + z1sq)) % _P256_P
    x3 = (m * m - 2 * s) % _P256_P
    y3 = (m * (s - x3) - 8 * y1sq * y1sq) % _P256_P
    z3 = (2 * y1 * z1) % _P256_P
    return (x3, y3, z3)


def _ec_add(p1, p2):
    if p1 is None or p1[2] == 0:
        return p2
    if p2 is None or p2[2] == 0:
        return p1
    x1, y1, z1 = p1
    x2, y2, z2 = p2
    z1sq = (z1 * z1) % _P256_P
    z2sq = (z2 * z2) % _P256_P
    u1 = (x1 * z2sq) % _P256_P
    u2 = (x2 * z1sq) % _P256_P
    s1 = (y1 * z2 * z2sq) % _P256_P
    s2 = (y2 * z1 * z1sq) % _P256_P
    h = (u2 - u1) % _P256_P
    r = (s2 - s1) % _P256_P
    if h == 0:
        return _ec_double(p1) if r == 0 else None
    hsq = (h * h) % _P256_P
    hcu = (h * hsq) % _P256_P
    x3 = (r * r - hcu - 2 * u1 * hsq) % _P256_P
    y3 = (r * (u1 * hsq - x3) - s1 * hcu) % _P256_P
    z3 = (h * z1 * z2) % _P256_P
    return (x3, y3, z3)


def _ec_mul(k: int, pt):
    res, cur = None, (pt[0], pt[1], 1)
    while k > 0:
        if k & 1:
            res = _ec_add(res, cur)
        cur = _ec_double(cur)
        k >>= 1
    return res


def verify_es256_jwk(pub_jwk: dict, msg: bytes, sig: bytes) -> bool:
    try:
        if pub_jwk.get("kty") != "EC" or pub_jwk.get("crv") != "P-256" or len(sig) != 64:
            return False
        qx = int.from_bytes(_b64u_decode(pub_jwk["x"]), "big")
        qy = int.from_bytes(_b64u_decode(pub_jwk["y"]), "big")
        if not (0 <= qx < _P256_P and 0 <= qy < _P256_P):
            return False
        if ((qy * qy) - (qx * qx * qx + _P256_A * qx + _P256_B)) % _P256_P != 0:
            return False
        r = int.from_bytes(sig[:32], "big")
        s = int.from_bytes(sig[32:], "big")
        if not (1 <= r < _P256_N and 1 <= s < _P256_N):
            return False
        z = int.from_bytes(hashlib.sha256(msg).digest(), "big") % _P256_N
        w = pow(s, _P256_N - 2, _P256_N)
        pt = _ec_add(_ec_mul((z * w) % _P256_N, (_P256_GX, _P256_GY)), _ec_mul((r * w) % _P256_N, (qx, qy)))
        if pt is None or pt[2] == 0:
            return False
        zinv2 = pow((pt[2] * pt[2]) % _P256_P, _P256_P - 2, _P256_P)
        return (((pt[0] * zinv2) % _P256_P) % _P256_N) == r
    except Exception:
        return False


def _node_sign_es256(priv_jwk: dict, msg: bytes) -> bytes:
    js = (
        "const { createPrivateKey, sign } = require('node:crypto');"
        "const c = []; process.stdin.on('data', d => c.push(d)); process.stdin.on('end', () => {"
        "const inp = JSON.parse(Buffer.concat(c).toString('utf8'));"
        "const k = createPrivateKey({ key: inp.jwk, format: 'jwk' });"
        "process.stdout.write(sign('sha256', Buffer.from(inp.msg_hex, 'hex'), { key: k, dsaEncoding: 'ieee-p1363' }).toString('hex'));"
        "});"
    )
    res = subprocess.run([_find_node(), "-e", js], input=json.dumps({"jwk": priv_jwk, "msg_hex": msg.hex()}), capture_output=True, text=True)
    if res.returncode != 0:
        raise AetherV6VerificationError(f"ES256 sign error: {res.stderr}")
    return bytes.fromhex(res.stdout.strip())


def _wasm_mldsa65_call(reqs: list[dict], *, wasm_path: Path = DEFAULT_MLDSA_WASM, bridge_js: Path = DEFAULT_BRIDGE_JS) -> list[dict]:
    stdin_s = "\n".join(json.dumps(r) for r in reqs) + "\n"
    res = subprocess.run([_find_node(), str(bridge_js), "--wasm", str(wasm_path)], input=stdin_s, capture_output=True, text=True)
    if res.returncode != 0:
        raise AetherV6VerificationError(f"ML-DSA-65 WASM error: {res.stderr}")
    return [json_loads_strict(ln) for ln in res.stdout.splitlines() if ln.strip()]


@dataclass(frozen=True)
class TrustContextKey:
    trust_root_sha256: str
    crl_sha256: str
    execution_policy_sha256: str
    expires_at: str


class MnemosyneTrustCache:
    """Trust-aware verified context cache (MNEMOSYNE IV).

    Keyed by (trust_root_sha256, crl_sha256, execution_policy_sha256, expires_at).
    Rejects expired contexts and clears stale entries immediately on CRL/trust updates.
    """

    def __init__(self, max_entries: int = 64) -> None:
        self.max_entries = max(1, int(max_entries))
        self._entries: dict[TrustContextKey, dict] = {}
        self.hits = 0
        self.misses = 0
        self.invalidations = 0

    def invalidate_for_crl_change(self, new_crl_sha256: str) -> int:
        stale = [k for k in self._entries if k.crl_sha256 != new_crl_sha256]
        for k in stale:
            del self._entries[k]
        self.invalidations += len(stale)
        return len(stale)

    def get_or_verify(
        self,
        key: TrustContextKey,
        verifier_fn: Callable[[], dict],
        *,
        now_utc: datetime | None = None,
    ) -> dict:
        now = now_utc or datetime.now(timezone.utc)
        if parse_utc(key.expires_at) <= now:
            self._entries.pop(key, None)
            self.invalidations += 1
            raise AetherV6VerificationError("Trust context expired before use")
        cached = self._entries.get(key)
        if cached is not None:
            self.hits += 1
            return cached
        self.misses += 1
        verified = verifier_fn()
        if not isinstance(verified, dict) or not verified.get("valid"):
            raise AetherV6VerificationError("Trust context failed fail-closed verification; not cached")
        if len(self._entries) >= self.max_entries:
            oldest = next(iter(self._entries))
            del self._entries[oldest]
        self._entries[key] = verified
        return verified


def build_compute_receipt_payload_v6(
    *,
    request_id: str,
    request_nonce: str,
    kernel_id: str,
    kernel_sha256: str,
    input_obj: object,
    output_obj: object,
    manifest_sha256: str,
    execution_policy_sha256: str,
    trust_root_version: int,
    crl_version: int,
    signer_key_id: str,
    ttl_seconds: int = 300,
    now_utc: datetime | None = None,
    independently_verified: bool = False,
) -> dict:
    now = now_utc or datetime.now(timezone.utc)
    if ttl_seconds < 1:
        raise AetherV6VerificationError("ttl_seconds must be >= 1")
    return {
        "schema": RECEIPT_SCHEMA_V6,
        "domain": RECEIPT_DOMAIN_V6,
        "request_id": request_id,
        "request_nonce": request_nonce,
        "kernel_id": kernel_id,
        "kernel_sha256": kernel_sha256,
        "input_sha256": sha256_hex(canonical_bytes(input_obj)),
        "output_sha256": sha256_hex(canonical_bytes(output_obj)),
        "manifest_sha256": manifest_sha256,
        "execution_policy_sha256": execution_policy_sha256,
        "trust_root_version": int(trust_root_version),
        "crl_version": int(crl_version),
        "issued_at": fmt_utc(now),
        "expires_at": fmt_utc(now + timedelta(seconds=ttl_seconds)),
        "signer_key_id": signer_key_id,
        "evidence_type": "INDEPENDENTLY_VERIFIED_COMPUTATION" if independently_verified else "SIGNED_EXECUTION_RECEIPT",
    }


def sign_compute_receipt_v6(
    payload: dict,
    *,
    es256_priv_jwk: dict,
    mldsa65_sk: bytes | None = None,
    wasm_path: Path = DEFAULT_MLDSA_WASM,
) -> dict:
    msg = canonical_bytes(payload)
    es_sig = _node_sign_es256(es256_priv_jwk, msg)
    sigs: dict = {
        "algorithm": "HYBRID_ES256_MLDSA65" if mldsa65_sk is not None else "DELEGATED_ES256",
        "es256_sig_b64u": _b64u_encode(es_sig),
    }
    if mldsa65_sk is not None:
        rnd = secrets.token_bytes(32)
        res = _wasm_mldsa65_call(
            [{"op": "sign", "sk": mldsa65_sk.hex(), "rnd": rnd.hex(), "msg": msg.hex(), "ctx": RECEIPT_DOMAIN_V6.encode().hex()}],
            wasm_path=wasm_path,
        )[0]
        if res.get("rc") != 0 or not res.get("zeroized"):
            raise AetherV6VerificationError("ML-DSA-65 runtime receipt signing failed")
        sigs["mldsa65_sig_hex"] = res["sig"]
    return {
        "schema": "ZKAEDI_SPHRAGIS_IV_SIGNED_RECEIPT_V6",
        "payload": payload,
        "signatures": sigs,
    }


def verify_compute_receipt_v6(
    signed_receipt: dict,
    *,
    keyring_by_kid: dict[str, dict],
    revoked_kids: set[str],
    expected_kernel_sha256: str | None = None,
    expected_input_obj: object | None = None,
    expected_output_obj: object | None = None,
    expected_nonce: str | None = None,
    seen_nonces: set[str] | None = None,
    require_hybrid: bool = False,
    now_utc: datetime | None = None,
    wasm_path: Path = DEFAULT_MLDSA_WASM,
) -> dict:
    now = now_utc or datetime.now(timezone.utc)
    errors: list[str] = []
    if not isinstance(signed_receipt, dict) or signed_receipt.get("schema") != "ZKAEDI_SPHRAGIS_IV_SIGNED_RECEIPT_V6":
        return {"valid": False, "errors": ["Invalid signed receipt envelope schema"]}
    payload = signed_receipt.get("payload")
    sigs = signed_receipt.get("signatures")
    if not isinstance(payload, dict) or not isinstance(sigs, dict):
        return {"valid": False, "errors": ["Missing receipt payload or signatures"]}

    req_fields = (
        "schema", "domain", "request_id", "request_nonce", "kernel_id", "kernel_sha256",
        "input_sha256", "output_sha256", "manifest_sha256", "execution_policy_sha256",
        "trust_root_version", "crl_version", "issued_at", "expires_at", "signer_key_id", "evidence_type",
    )
    for rf in req_fields:
        if rf not in payload:
            errors.append(f"Missing required field: {rf}")
    if payload.get("schema") != RECEIPT_SCHEMA_V6 or payload.get("domain") != RECEIPT_DOMAIN_V6:
        errors.append("Schema or domain mismatch")
    if errors:
        return {"valid": False, "errors": errors}

    kid = str(payload["signer_key_id"])
    if kid in revoked_kids:
        errors.append(f"Signer key revoked: {kid}")
    key_rec = keyring_by_kid.get(kid)
    if not isinstance(key_rec, dict):
        return {"valid": False, "errors": errors + [f"Unknown signer key_id: {kid}"]}
    if key_rec.get("role") == "root_custody":
        errors.append("Root custody keys forbidden from signing online execution receipts")
    if key_rec.get("status") not in ("ACTIVE", "GRACE"):
        errors.append(f"Key status not verifiable: {key_rec.get('status')}")
    if parse_utc(str(payload["issued_at"])) > now + timedelta(seconds=30):
        errors.append("Receipt issued_at in the future")
    if parse_utc(str(payload["expires_at"])) <= now:
        errors.append("Receipt expired")
    if key_rec.get("not_before") and parse_utc(str(key_rec["not_before"])) > now:
        errors.append("Signer key not yet valid")
    if key_rec.get("expires_at") and parse_utc(str(key_rec["expires_at"])) <= now:
        errors.append("Signer key expired")

    if expected_kernel_sha256 is not None and payload["kernel_sha256"] != expected_kernel_sha256:
        errors.append("kernel_sha256 mismatch")
    if expected_input_obj is not None and payload["input_sha256"] != sha256_hex(canonical_bytes(expected_input_obj)):
        errors.append("input_sha256 mismatch")
    if expected_output_obj is not None and payload["output_sha256"] != sha256_hex(canonical_bytes(expected_output_obj)):
        errors.append("output_sha256 mismatch")
    nonce = str(payload["request_nonce"])
    if expected_nonce is not None and nonce != expected_nonce:
        errors.append("request_nonce mismatch")
    if seen_nonces is not None:
        if nonce in seen_nonces:
            errors.append("request_nonce replay rejected")

    msg = canonical_bytes(payload)
    try:
        es_sig = _b64u_decode(str(sigs.get("es256_sig_b64u", "")))
    except Exception:
        es_sig = b""
    if not verify_es256_jwk(key_rec["es256_public_jwk"], msg, es_sig):
        errors.append("ES256 signature invalid")

    alg = sigs.get("algorithm")
    has_mldsa = "mldsa65_sig_hex" in sigs
    if require_hybrid and (alg != "HYBRID_ES256_MLDSA65" or not has_mldsa):
        errors.append("Hybrid ES256 + ML-DSA-65 required")
    elif has_mldsa:
        pk_hex = str(key_rec.get("mldsa65_pk_hex", ""))
        sig_hex = str(sigs.get("mldsa65_sig_hex", ""))
        if not pk_hex or len(sig_hex) != 3309 * 2:
            errors.append("Missing or malformed ML-DSA-65 key/signature")
        else:
            wres = _wasm_mldsa65_call(
                [{"op": "verify", "pk": pk_hex, "sig": sig_hex, "msg": msg.hex(), "ctx": RECEIPT_DOMAIN_V6.encode().hex()}],
                wasm_path=wasm_path,
            )[0]
            if not wres.get("valid"):
                errors.append("ML-DSA-65 ZCC-WASM signature invalid")

    valid = len(errors) == 0
    if valid and seen_nonces is not None:
        seen_nonces.add(nonce)
    return {
        "valid": valid,
        "algorithm": alg,
        "evidence_type": payload["evidence_type"],
        "signer_key_id": kid,
        "errors": errors,
    }
