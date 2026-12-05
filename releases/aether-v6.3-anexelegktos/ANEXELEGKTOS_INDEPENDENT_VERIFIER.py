#!/usr/bin/env python3
"""
ZKAEDI AETHER v6.3.0 ("ANEXELEGKTOS OMEGA") — Standalone Zero-Shared-Code Independent Verifier.

Strict superset of AKEPHALOS_INDEPENDENT_VERIFIER preserving:
  - ANANTILEKTOS: Non-bypassable verification state machine (INIT -> COMPLETE / REJECTED)
  - AMETATHETOS: Single-read immutable in-memory archive snapshot authenticated BEFORE extraction
  - Real cryptographic verification: Pure-Python NIST P-256 ECDSA, OpenSSL 3.5+ libcrypto ML-DSA-65,
    Node.js >= 24.8.0 native ML-DSA-65, startup KAT self-check, post-auth ZCC-WASM corroboration
  - SPHRAGIS VI: Canonical Base64URL/hex decoding, P-256 curve validation, decoded-key uniqueness
    across ALL trust registry roots AND quorum (|R| >= q, |K_ES256_decoded| >= q, |K_MLDSA65_decoded| >= q)
  - ERGASTERION IV: Exact signed manifest canonical byte equality + artifact SHA-256 bindings
  - ISOMORPHIA II: Overlong LEB128 rejection, all 4 export kinds (func/table/memory/global) index bounds,
    zero trailing bytes in every Wasm section, host WebAssembly.validate & wabt wasm-validate oracle
  - ATHANASIA VI: Canonical ZIP_STORED verification + 100% root & nested SHA256SUMS + secret scan

ZERO repository imports, ZERO Python AST `assert` statements per ZCC-EF-0.
"""

from __future__ import annotations

import argparse
import ast
import base64
import ctypes
import hashlib
import io
import json
import math
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import warnings
import zipfile
from pathlib import Path
from typing import Any

BRIDGE_REL = Path("tools") / "crypto" / "mldsa65_wasm_bridge.mjs"
MLDSA_WASM_REL = Path("tools") / "crypto" / "zcc_mldsa65_edge_suite_zcc.wasm"
MLDSA65_SPKI_PREFIX = bytes.fromhex("308207b2300b0609608648016503040312038207a100")
VERIFIER_VERSION = "6.3.0-anexelegktos"
_STARTUP_KAT_FILE_NAME = "mldsa65_startup_kat.json"

_P256_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_P256_A = _P256_P - 3
_P256_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
_P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_P256_GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
_P256_GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5

_INT64_MIN = -(1 << 63)
_UINT64_MAX = (1 << 64) - 1
_MAX_ZIP_BYTES = 64 * 1024 * 1024
_MAX_ZIP_ENTRIES = 1024
_CANONICAL_DT = (2026, 12, 5, 0, 0, 0)
_B64U_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_HEX_LOWER_RE = re.compile(r"^[0-9a-f]+$")

_WASM_ORDER_RANK = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8, 9: 9, 12: 10, 10: 11, 11: 12}
_WASM_VALTYPES = {0x7F: "i32", 0x7E: "i64", 0x7D: "f32", 0x7C: "f64", 0x7B: "v128", 0x70: "funcref", 0x6F: "externref"}

SECRET_PATTERNS = (
    ("pem_private_key", re.compile(r"BEGIN (?:EC |RSA |OPENSSH )?PRIVATE KEY")),
    ("cf_token", re.compile(r"CLOUDFLARE_API_TOKEN\s*=\s*[\"']?[A-Za-z0-9_-]{20,}")),
    ("gh_token", re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
)

_SKIP_SECRET_FILES = frozenset({
    "ANEXELEGKTOS_INDEPENDENT_VERIFIER.py",
    "AKEPHALOS_INDEPENDENT_VERIFIER.py",
    "AXIOKRATOR_INDEPENDENT_VERIFIER.py",
    "AUTOKRATOR_INDEPENDENT_VERIFIER.py",
    "ATHANASIA_II_INDEPENDENT_VERIFIER.py",
    "ATHANASIA_INDEPENDENT_VERIFIER.py",
    "aether_v6_3_seal_and_zip.py",
    "aether_v6_3_nemesis_polymorphia.py",
    "aether_v6_2_seal_and_zip.py",
    "aether_v6_2_nemesis_apodeixis.py",
    "aether_v6_1_seal_and_zip.py",
    "aether_v6_1_nemesis_v.py",
    "aether_v6_seal_and_zip.py",
    "aether_v6_nemesis_iv.py",
    "aether_v6_kleidokrator_ii.py",
    "aether_v5_1_seal_and_zip.py",
    "aether_v5_1_kleidokrator.py",
    "aether_v5_seal_and_zip.py",
})


class IndependentVerificationError(RuntimeError):
    """Fail-closed ANEXELEGKTOS verification failure."""


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise IndependentVerificationError(msg)


def _reject_dup_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    d: dict[str, Any] = {}
    for k, v in pairs:
        if k in d:
            raise IndependentVerificationError(f"Duplicate JSON key: {k}")
        d[k] = v
    return d


def _reject_nonstandard_const(tok: str) -> Any:
    raise IndependentVerificationError(f"Non-standard JSON constant: {tok}")


def _strict_parse_float(raw: str) -> float:
    val = float(raw)
    if not math.isfinite(val):
        raise IndependentVerificationError(f"JSON numeric overflow / non-finite float: {raw}")
    return val


def _strict_parse_int(raw: str) -> int:
    if len(raw) > 24:
        raise IndependentVerificationError(f"Oversized JSON integer literal: {len(raw)} chars")
    val = int(raw, 10)
    if val < _INT64_MIN or val > _UINT64_MAX:
        raise IndependentVerificationError("JSON integer outside signed-64/unsigned-64 range")
    return val


def strict_json_loads(raw: str | bytes) -> Any:
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise IndependentVerificationError(f"Invalid UTF-8 JSON bytes: {exc}") from exc
    if not isinstance(raw, str):
        raise IndependentVerificationError("JSON input must be text")
    if "\x00" in raw:
        raise IndependentVerificationError("NUL byte rejected in JSON input")
    if raw.startswith("\ufeff"):
        raise IndependentVerificationError("UTF-8 BOM rejected in JSON input")
    return json.loads(
        raw,
        object_pairs_hook=_reject_dup_keys,
        parse_constant=_reject_nonstandard_const,
        parse_float=_strict_parse_float,
        parse_int=_strict_parse_int,
    )


def canon_bytes(obj: Any) -> bytes:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=False, allow_nan=False).encode("utf-8")


def sha256_hex(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _b64u_dec_canonical(s: str, expected_len: int | None = None) -> bytes:
    """Decode Base64URL with strict round-trip canonicality check (rejects trailing non-zero padding bits)."""
    if not isinstance(s, str) or not s or not _B64U_RE.match(s) or (len(s) % 4) == 1:
        raise IndependentVerificationError("Malformed or non-canonical base64url field")
    pad = "=" * ((4 - len(s) % 4) % 4)
    try:
        raw = base64.urlsafe_b64decode(s + pad)
    except Exception as exc:
        raise IndependentVerificationError(f"Base64URL decode failed: {exc}") from exc
    reenc = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    if reenc != s:
        raise IndependentVerificationError("Non-canonical Base64URL trailing padding bits")
    if expected_len is not None and len(raw) != expected_len:
        raise IndependentVerificationError(f"Decoded Base64URL length {len(raw)} != expected {expected_len}")
    return raw


def _hex_dec_canonical(s: str, expected_len: int | None = None) -> bytes:
    """Decode lowercase even-length hex with strict round-trip verification."""
    if not isinstance(s, str) or not s or (len(s) % 2) != 0 or not _HEX_LOWER_RE.match(s):
        raise IndependentVerificationError("Non-canonical or malformed lowercase hex field")
    try:
        raw = bytes.fromhex(s)
    except ValueError as exc:
        raise IndependentVerificationError(f"Hex decode failed: {exc}") from exc
    if raw.hex() != s:
        raise IndependentVerificationError("Hex canonical round-trip mismatch")
    if expected_len is not None and len(raw) != expected_len:
        raise IndependentVerificationError(f"Decoded hex length {len(raw)} != expected {expected_len}")
    return raw


def validate_p256_sec1_uncompressed(pt: bytes) -> bytes:
    """Validate 65-byte SEC1 uncompressed NIST P-256 curve point."""
    if not isinstance(pt, (bytes, bytearray)) or len(pt) != 65 or pt[0] != 0x04:
        raise IndependentVerificationError("Invalid P-256 SEC1 uncompressed point header/length")
    qx = int.from_bytes(pt[1:33], "big")
    qy = int.from_bytes(pt[33:65], "big")
    if not (0 < qx < _P256_P and 0 < qy < _P256_P):
        raise IndependentVerificationError("P-256 curve point coordinates out of range")
    if ((qy * qy) - (qx * qx * qx + _P256_A * qx + _P256_B)) % _P256_P != 0:
        raise IndependentVerificationError("SEC1 point is not on NIST P-256 curve")
    return bytes(pt)


def _find_node() -> str | None:
    c = shutil.which("node")
    if c:
        return c
    for fb in ("/home/ZKAEDI/.local/bin/node", "/usr/local/bin/node", "/usr/bin/node", r"C:\Program Files\nodejs\node.exe"):
        if Path(fb).exists():
            return fb
    return None


def _find_wasm_validate() -> str | None:
    c = shutil.which("wasm-validate")
    if c:
        return c
    for fb in ("/home/ZKAEDI/.local/wabt/usr/bin/wasm-validate", "/usr/bin/wasm-validate", "/usr/local/bin/wasm-validate"):
        if Path(fb).exists():
            return fb
    return None


def _node_version_tuple(node_bin: str) -> tuple[int, int, int] | None:
    try:
        res = subprocess.run([node_bin, "--version"], capture_output=True, text=True, timeout=10)
        if res.returncode != 0:
            return None
        m = re.match(r"^\s*v?(\d+)\.(\d+)\.(\d+)", res.stdout.strip())
        if not m:
            return None
        return (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except Exception:
        return None


def _p256_double(pt):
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


def _p256_add(p1, p2):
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
        return _p256_double(p1) if r == 0 else None
    hsq = (h * h) % _P256_P
    hcu = (h * hsq) % _P256_P
    x3 = (r * r - hcu - 2 * u1 * hsq) % _P256_P
    y3 = (r * (u1 * hsq - x3) - s1 * hcu) % _P256_P
    z3 = (h * z1 * z2) % _P256_P
    return (x3, y3, z3)


def _p256_mul(k: int, pt):
    res, cur = None, (pt[0], pt[1], 1)
    while k > 0:
        if k & 1:
            res = _p256_add(res, cur)
        cur = _p256_double(cur)
        k >>= 1
    return res


def _extract_es256_sec1(rec: dict[str, Any]) -> tuple[bytes, dict[str, Any] | None]:
    """Decode canonical ES256 key bytes (65-byte SEC1 uncompressed) from JWK or raw SEC1 field."""
    if "es256_public_jwk" in rec and isinstance(rec["es256_public_jwk"], dict):
        jwk = rec["es256_public_jwk"]
        if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256":
            raise IndependentVerificationError("ES256 JWK must have kty=EC, crv=P-256")
        xb = _b64u_dec_canonical(jwk.get("x", ""), 32)
        yb = _b64u_dec_canonical(jwk.get("y", ""), 32)
        sec1 = validate_p256_sec1_uncompressed(b"\x04" + xb + yb)
        return sec1, jwk
    if "es256_jwk" in rec and isinstance(rec["es256_jwk"], dict):
        jwk = rec["es256_jwk"]
        if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256":
            raise IndependentVerificationError("ES256 JWK must have kty=EC, crv=P-256")
        xb = _b64u_dec_canonical(jwk.get("x", ""), 32)
        yb = _b64u_dec_canonical(jwk.get("y", ""), 32)
        sec1 = validate_p256_sec1_uncompressed(b"\x04" + xb + yb)
        return sec1, jwk
    if "es256_pk_sec1_b64u" in rec:
        sec1 = validate_p256_sec1_uncompressed(_b64u_dec_canonical(rec["es256_pk_sec1_b64u"], 65))
        return sec1, None
    if "es256_pk_sec1_hex" in rec:
        sec1 = validate_p256_sec1_uncompressed(_hex_dec_canonical(rec["es256_pk_sec1_hex"], 65))
        return sec1, None
    raise IndependentVerificationError("Root missing valid canonical ES256 public key")


def _is_valid_p256_jwk(pub_jwk: dict[str, Any]) -> bool:
    try:
        if pub_jwk.get("kty") != "EC" or pub_jwk.get("crv") != "P-256":
            return False
        xb = _b64u_dec_canonical(pub_jwk["x"], 32)
        yb = _b64u_dec_canonical(pub_jwk["y"], 32)
        validate_p256_sec1_uncompressed(b"\x04" + xb + yb)
        return True
    except Exception:
        return False


def verify_p256(pub_jwk: dict[str, Any], msg: bytes, sig: bytes) -> bool:
    if not _is_valid_p256_jwk(pub_jwk) or len(sig) != 64:
        return False
    try:
        qx = int.from_bytes(_b64u_dec_canonical(pub_jwk["x"], 32), "big")
        qy = int.from_bytes(_b64u_dec_canonical(pub_jwk["y"], 32), "big")
        r = int.from_bytes(sig[:32], "big")
        s = int.from_bytes(sig[32:], "big")
        if not (1 <= r < _P256_N and 1 <= s < _P256_N):
            return False
        z = int.from_bytes(hashlib.sha256(msg).digest(), "big") % _P256_N
        w = pow(s, _P256_N - 2, _P256_N)
        pt = _p256_add(_p256_mul((z * w) % _P256_N, (_P256_GX, _P256_GY)), _p256_mul((r * w) % _P256_N, (qx, qy)))
        if pt is None or pt[2] == 0:
            return False
        zinv2 = pow((pt[2] * pt[2]) % _P256_P, _P256_P - 2, _P256_P)
        return (((pt[0] * zinv2) % _P256_P) % _P256_N) == r
    except Exception:
        return False


def _es256_kid(pub_jwk: dict[str, Any]) -> str:
    thumb = json.dumps(
        {"crv": pub_jwk.get("crv"), "kty": pub_jwk.get("kty"), "x": pub_jwk.get("x"), "y": pub_jwk.get("y")},
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(thumb.encode("utf-8")).hexdigest()[:32]


def _load_startup_kat() -> dict[str, bytes]:
    kat_path = Path(__file__).resolve().with_name(_STARTUP_KAT_FILE_NAME)
    if not kat_path.is_file():
        raise IndependentVerificationError(f"Missing external startup KAT vector: {kat_path}")
    obj = strict_json_loads(kat_path.read_text(encoding="utf-8").lstrip("\ufeff"))
    pk = _hex_dec_canonical(obj["pk_hex"], 1952)
    sig = _hex_dec_canonical(obj["sig_hex"], 3309)
    msg = _hex_dec_canonical(obj["msg_hex"])
    ctx = _hex_dec_canonical(obj["ctx_hex"])
    _require(len(msg) > 0 and len(ctx) > 0, "Invalid startup ML-DSA-65 KAT")
    return {"pk": pk, "sig": sig, "msg": msg, "ctx": ctx}


def _openssl_verify_mldsa65(pk: bytes, sig: bytes, msg: bytes, ctx: bytes) -> bool | None:
    if os.name != "posix" or len(pk) != 1952 or len(sig) != 3309:
        return None
    try:
        lib = ctypes.CDLL("libcrypto.so.3")
    except OSError:
        return None
    if not hasattr(lib, "EVP_PKEY_new_raw_public_key_ex"):
        return None

    class OSSL_PARAM(ctypes.Structure):
        _fields_ = [
            ("key", ctypes.c_char_p),
            ("data_type", ctypes.c_uint),
            ("data", ctypes.c_void_p),
            ("data_size", ctypes.c_size_t),
            ("return_size", ctypes.c_size_t),
        ]

    try:
        lib.OSSL_PARAM_construct_octet_string.restype = OSSL_PARAM
        lib.OSSL_PARAM_construct_octet_string.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t]
        lib.OSSL_PARAM_construct_end.restype = OSSL_PARAM
        lib.EVP_PKEY_new_raw_public_key_ex.restype = ctypes.c_void_p
        lib.EVP_PKEY_new_raw_public_key_ex.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t]
        lib.EVP_PKEY_free.argtypes = [ctypes.c_void_p]
        lib.EVP_MD_CTX_new.restype = ctypes.c_void_p
        lib.EVP_MD_CTX_free.argtypes = [ctypes.c_void_p]
        lib.EVP_DigestVerifyInit_ex.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_char_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.POINTER(OSSL_PARAM)]
        lib.EVP_DigestVerify.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]
    except AttributeError:
        return None
    opk = lib.EVP_PKEY_new_raw_public_key_ex(None, b"ML-DSA-65", None, pk, len(pk))
    mctx = lib.EVP_MD_CTX_new()
    if not opk or not mctx:
        if mctx:
            lib.EVP_MD_CTX_free(mctx)
        if opk:
            lib.EVP_PKEY_free(opk)
        return None
    try:
        cbuf = ctypes.create_string_buffer(ctx, len(ctx))
        params = (OSSL_PARAM * 2)(
            lib.OSSL_PARAM_construct_octet_string(b"context-string", ctypes.cast(cbuf, ctypes.c_void_p), len(ctx)),
            lib.OSSL_PARAM_construct_end(),
        )
        if lib.EVP_DigestVerifyInit_ex(mctx, None, None, None, None, opk, params) != 1:
            return False
        return lib.EVP_DigestVerify(mctx, sig, len(sig), msg, len(msg)) == 1
    finally:
        lib.EVP_MD_CTX_free(mctx)
        lib.EVP_PKEY_free(opk)


def _node_native_verify_batch(node_bin: str, reqs: list[dict[str, str]]) -> list[bool]:
    if not reqs:
        return []
    js = r"""
const crypto = require("crypto");
const req = JSON.parse(require("fs").readFileSync(0, "utf8"));
const prefix = Buffer.from(req.prefix, "hex");
const out = [];
for (const r of req.items) {
  try {
    const spki = Buffer.concat([prefix, Buffer.from(r.pk, "hex")]);
    const pub = crypto.createPublicKey({ key: spki, format: "der", type: "spki" });
    const ok = crypto.verify(
      null,
      Buffer.from(r.msg, "hex"),
      { key: pub, context: Buffer.from(r.ctx, "hex") },
      Buffer.from(r.sig, "hex")
    );
    out.push(Boolean(ok));
  } catch (e) {
    out.push(false);
  }
}
process.stdout.write(JSON.stringify(out));
"""
    res = subprocess.run(
        [node_bin, "-e", js],
        input=json.dumps({"prefix": MLDSA65_SPKI_PREFIX.hex(), "items": reqs}),
        capture_output=True,
        text=True,
        timeout=30,
    )
    if res.returncode != 0:
        raise IndependentVerificationError(f"Host Node crypto verify failed: {res.stderr}")
    arr = strict_json_loads(res.stdout)
    _require(isinstance(arr, list) and len(arr) == len(reqs), "Node crypto batch length mismatch")
    return [bool(x) for x in arr]


def _wasm_verify_batch_post_auth(reqs: list[dict[str, Any]], wasm_path: Path, bridge_js: Path) -> list[dict[str, Any]]:
    if not reqs:
        return []
    node_bin = _find_node()
    _require(node_bin is not None, "Node runtime required for post-auth WASM secondary check")
    stdin_s = "\n".join(json.dumps(r) for r in reqs) + "\n"
    res = subprocess.run([node_bin, str(bridge_js), "--wasm", str(wasm_path)], input=stdin_s, capture_output=True, text=True, timeout=30)
    if res.returncode != 0:
        raise IndependentVerificationError(f"Post-auth WASM secondary ML-DSA verify failed: {res.stderr}")
    return [strict_json_loads(ln) for ln in res.stdout.splitlines() if ln.strip()]


def validate_quorum_policy(
    trust_registry: dict[str, Any],
    signatures: list[dict[str, Any]],
    expected_payload_sha256: str,
    expected_authority_id: str,
    expected_context: str,
    now_epoch: int | None = None,
) -> dict[str, Any]:
    """
    SPHRAGIS VI quorum policy validator (decoded key uniqueness + active status + canonical encoding).
    Used by external model tests & NEMESIS VIII / APODEIXIS VII; archive verification ALSO verifies
    cryptographic P-256 and ML-DSA-65 signatures inside AnexelegktosStateMachine.
    """
    _require(isinstance(trust_registry, dict), "trust_registry must be dict")
    _require(trust_registry.get("authority_id") == expected_authority_id, "trust_registry authority_id mismatch")
    q = trust_registry.get("quorum_threshold")
    _require(isinstance(q, int) and not isinstance(q, bool) and q >= 2, f"Quorum threshold < 2 rejected: {q}")
    roots = trust_registry.get("roots")
    _require(isinstance(roots, dict) and len(roots) >= q, "Insufficient trust registry roots")
    _hex_dec_canonical(expected_payload_sha256, 32)
    now = int(time.time()) if now_epoch is None else int(now_epoch)
    revoked_set = set(trust_registry.get("revoked_roots", []))

    seen_reg_es: set[bytes] = set()
    seen_reg_ml: set[bytes] = set()
    active_roots: dict[str, tuple[bytes, bytes]] = {}
    for rid, rec in roots.items():
        _require(isinstance(rid, str) and bool(rid) and isinstance(rec, dict), f"Malformed root record: {rid!r}")
        es_sec1, _ = _extract_es256_sec1(rec)
        ml_raw = _hex_dec_canonical(str(rec.get("mldsa65_pk_hex", "")), 1952)
        if es_sec1 in seen_reg_es:
            raise IndependentVerificationError(f"Duplicate decoded ES256 key in trust registry: {rid}")
        if ml_raw in seen_reg_ml:
            raise IndependentVerificationError(f"Duplicate decoded ML-DSA-65 key in trust registry: {rid}")
        seen_reg_es.add(es_sec1)
        seen_reg_ml.add(ml_raw)
        status = str(rec.get("status", "")).upper()
        if status != "ACTIVE" or rec.get("revoked") is True or rid in revoked_set:
            continue
        nb, na = rec.get("not_before_epoch"), rec.get("not_after_epoch")
        if isinstance(nb, int) and now < nb:
            continue
        if isinstance(na, int) and now > na:
            continue
        active_roots[rid] = (es_sec1, ml_raw)

    _require(isinstance(signatures, list), "signatures must be list")
    used_rids: set[str] = set()
    used_es: set[bytes] = set()
    used_ml: set[bytes] = set()
    for sig in signatures:
        _require(isinstance(sig, dict), "signature entry must be dict")
        rid = sig.get("root_id")
        if not isinstance(rid, str) or rid not in active_roots:
            raise IndependentVerificationError(f"Signature references inactive/revoked/unknown root: {rid!r}")
        if sig.get("authority_id") != expected_authority_id:
            raise IndependentVerificationError("Signature authority_id mismatch")
        if sig.get("context") != expected_context:
            raise IndependentVerificationError("Signature context mismatch")
        if sig.get("payload_sha256") != expected_payload_sha256:
            raise IndependentVerificationError("Signature payload_sha256 mismatch")
        _b64u_dec_canonical(str(sig.get("es256_sig_b64u", "")), 64)
        _hex_dec_canonical(str(sig.get("mldsa65_sig_hex", "")), 3309)
        es_pk, ml_pk = active_roots[rid]
        if rid in used_rids or es_pk in used_es or ml_pk in used_ml:
            raise IndependentVerificationError(f"Duplicate signer or key identity in quorum: {rid!r}")
        used_rids.add(rid)
        used_es.add(es_pk)
        used_ml.add(ml_pk)

    _require(len(used_rids) >= q and len(used_es) >= q and len(used_ml) >= q, "SPHRAGIS VI quorum unsatisfied")
    return {"quorum_threshold": q, "distinct_roots": len(used_rids), "distinct_es256": len(used_es), "distinct_mldsa65": len(used_ml)}


def _read_uleb(buf: bytes, pos: int, max_bits: int = 32) -> tuple[int, int]:
    res = 0
    sh = 0
    start = pos
    while pos < len(buf):
        b = buf[pos]
        pos += 1
        res |= (b & 0x7F) << sh
        if (b & 0x80) == 0:
            if pos - start > 1 and b == 0:
                raise IndependentVerificationError("WASM overlong non-canonical ULEB128")
            if res >= (1 << max_bits):
                raise IndependentVerificationError("WASM ULEB128 overflow")
            return res, pos
        sh += 7
        if sh > max_bits + 7:
            raise IndependentVerificationError("WASM overlong ULEB128")
    raise IndependentVerificationError("WASM truncated ULEB128")


def _read_wasm_name(buf: bytes, pos: int) -> tuple[str, int]:
    ln, p = _read_uleb(buf, pos)
    end = p + ln
    if end > len(buf):
        raise IndependentVerificationError("WASM truncated UTF-8 name")
    try:
        return buf[p:end].decode("utf-8"), end
    except UnicodeDecodeError as exc:
        raise IndependentVerificationError("WASM invalid UTF-8 name") from exc


def _skip_init_expr(sec: bytes, p: int) -> int:
    if p >= len(sec):
        raise IndependentVerificationError("WASM truncated init_expr")
    op = sec[p]
    p += 1
    if op in (0x41, 0x42):
        cnt = 0
        while True:
            if p >= len(sec):
                raise IndependentVerificationError("WASM truncated const init_expr")
            b = sec[p]
            p += 1
            cnt += 1
            if (b & 0x80) == 0:
                break
            if cnt > 10:
                raise IndependentVerificationError("WASM overlong signed LEB128 in init_expr")
    elif op == 0x43:
        p += 4
    elif op == 0x44:
        p += 8
    elif op in (0x23, 0xD0, 0xD2):
        _, p = _read_uleb(sec, p)
    else:
        raise IndependentVerificationError(f"Unsupported WASM init_expr opcode: 0x{op:02x}")
    if p >= len(sec) or sec[p] != 0x0B:
        raise IndependentVerificationError("WASM init_expr missing 0x0b terminator")
    return p + 1


def verify_wasm_with_host_oracles(wasm_bytes: bytes, *, require_node: bool = True) -> dict[str, bool]:
    """Run Node WebAssembly.validate and wabt wasm-validate (when available)."""
    res: dict[str, bool] = {}
    node_bin = _find_node()
    if node_bin:
        js = (
            "const ch=[];process.stdin.on('data',c=>ch.push(c));"
            "process.stdin.on('end',()=>{const b=Buffer.concat(ch);"
            "process.stdout.write(JSON.stringify({valid:WebAssembly.validate(b)}));});"
        )
        p = subprocess.run([node_bin, "--max-old-space-size=128", "-e", js], input=wasm_bytes, capture_output=True, timeout=15)
        if p.returncode != 0:
            raise IndependentVerificationError(f"Node WebAssembly.validate failed: {p.stderr.decode('utf-8', 'replace')}")
        if not strict_json_loads(p.stdout).get("valid"):
            raise IndependentVerificationError("Host Node WebAssembly.validate returned false")
        res["node_webassembly_validate"] = True
    elif require_node:
        raise IndependentVerificationError("Node executable missing for host WebAssembly.validate")

    wv = _find_wasm_validate()
    if wv:
        fd, tp = tempfile.mkstemp(prefix="anex_wv_", suffix=".wasm")
        try:
            os.write(fd, wasm_bytes)
            os.close(fd)
            p = subprocess.run([wv, tp], capture_output=True, timeout=15)
            if p.returncode != 0:
                err_s = p.stderr.decode("utf-8", "replace")
                if "simd" in err_s.lower():
                    p = subprocess.run([wv, "--enable-simd", tp], capture_output=True, timeout=15)
                    err_s = p.stderr.decode("utf-8", "replace")
                if p.returncode != 0:
                    raise IndependentVerificationError(f"wabt wasm-validate rejected module: {err_s}")
            res["wabt_wasm_validate"] = True
        finally:
            try:
                os.unlink(tp)
            except OSError:
                pass
    return res


def validate_wasm_strict(
    wasm_bytes: bytes,
    *,
    max_memory_bytes: int,
    required_export_abis: dict[str, tuple[int, tuple[tuple[str, ...], tuple[str, ...]] | None]] | None = None,
    use_host_oracle: bool = False,
) -> dict[str, Any]:
    """
    ISOMORPHIA II strict WebAssembly validator:
    - Canonical header, section order, overlong ULEB128 ban, 0 trailing bytes per section
    - Export bounds across ALL 4 export kinds (0=func, 1=table, 2=memory, 3=global)
    - Function/Code count parity, DataCount parity, bounded Section 5 max memory
    - Optional external host WebAssembly.validate & wabt wasm-validate corroboration
    """
    if len(wasm_bytes) < 8 or wasm_bytes[:4] != b"\x00asm" or wasm_bytes[4:8] != b"\x01\x00\x00\x00":
        raise IndependentVerificationError("Invalid WASM magic or version")
    _require(max_memory_bytes > 0 and max_memory_bytes <= 64 * 1024 * 1024 and (max_memory_bytes % 65536) == 0, "Invalid max_memory_bytes")
    max_pages_allowed = max_memory_bytes // 65536

    pos = 8
    seen_std: set[int] = set()
    prev_rank = 0
    types: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
    func_type_indices: list[int] = []
    num_tables = 0
    memories: list[tuple[int, int]] = []
    num_globals = 0
    code_bodies: int | None = None
    data_count_declared: int | None = None
    data_segments: int | None = None
    exports: dict[str, tuple[int, int]] = {}
    section_ids: list[int] = []

    while pos < len(wasm_bytes):
        sec_id = wasm_bytes[pos]
        if sec_id > 12:
            raise IndependentVerificationError(f"Unknown WASM section ID: {sec_id}")
        sec_len, p_start = _read_uleb(wasm_bytes, pos + 1)
        p_end = p_start + sec_len
        if p_end > len(wasm_bytes):
            raise IndependentVerificationError(f"Truncated WASM section {sec_id}")
        if sec_id != 0:
            if sec_id in seen_std:
                raise IndependentVerificationError(f"Duplicate non-custom WASM section {sec_id}")
            seen_std.add(sec_id)
            rank = _WASM_ORDER_RANK[sec_id]
            if rank <= prev_rank:
                raise IndependentVerificationError(f"Out-of-order WASM section {sec_id}")
            prev_rank = rank
        section_ids.append(sec_id)
        sec = wasm_bytes[p_start:p_end]

        if sec_id == 0:
            _, cp = _read_wasm_name(sec, 0)
            if cp > len(sec):
                raise IndependentVerificationError("Custom section name overruns bounds")
        elif sec_id == 2:
            if len(sec) == 0:
                raise IndependentVerificationError("Empty WASM import section payload rejected")
            cnt, p = _read_uleb(sec, 0)
            if cnt == 0:
                raise IndependentVerificationError("Explicit empty import section (0 imports) rejected")
            raise IndependentVerificationError(f"Forbidden WASM host imports ({cnt})")
        elif sec_id == 1:
            if len(sec) == 0:
                raise IndependentVerificationError("Empty WASM type section")
            cnt, p = _read_uleb(sec, 0)
            for _ in range(cnt):
                if p >= len(sec) or sec[p] != 0x60:
                    raise IndependentVerificationError("Invalid WASM functype tag")
                p += 1
                np, p = _read_uleb(sec, p)
                if p + np > len(sec):
                    raise IndependentVerificationError("Truncated WASM param types")
                params = []
                for b in sec[p : p + np]:
                    if b not in _WASM_VALTYPES:
                        raise IndependentVerificationError(f"Unsupported WASM param valtype: 0x{b:02x}")
                    params.append(_WASM_VALTYPES[b])
                p += np
                nr, p = _read_uleb(sec, p)
                if p + nr > len(sec):
                    raise IndependentVerificationError("Truncated WASM result types")
                results = []
                for b in sec[p : p + nr]:
                    if b not in _WASM_VALTYPES:
                        raise IndependentVerificationError(f"Unsupported WASM result valtype: 0x{b:02x}")
                    results.append(_WASM_VALTYPES[b])
                p += nr
                types.append((tuple(params), tuple(results)))
            if p != len(sec):
                raise IndependentVerificationError("Trailing unparsed bytes in WASM Type section")
        elif sec_id == 3:
            if len(sec) == 0:
                raise IndependentVerificationError("Empty WASM function section")
            cnt, p = _read_uleb(sec, 0)
            for _ in range(cnt):
                tidx, p = _read_uleb(sec, p)
                if tidx >= len(types):
                    raise IndependentVerificationError(f"Function type index out of range: {tidx}")
                func_type_indices.append(tidx)
            if p != len(sec):
                raise IndependentVerificationError("Trailing unparsed bytes in WASM Function section")
        elif sec_id == 4:
            if len(sec) == 0:
                raise IndependentVerificationError("Empty WASM table section")
            cnt, p = _read_uleb(sec, 0)
            for _ in range(cnt):
                if p >= len(sec) or sec[p] not in (0x70, 0x6F):
                    raise IndependentVerificationError("Invalid WASM table reftype")
                p += 1
                fl, p = _read_uleb(sec, p)
                if fl not in (0, 1):
                    raise IndependentVerificationError("Invalid WASM table limits flag")
                lo, p = _read_uleb(sec, p)
                if fl == 1:
                    hi, p = _read_uleb(sec, p)
                    if lo > hi:
                        raise IndependentVerificationError("WASM table min > max")
            if p != len(sec):
                raise IndependentVerificationError("Trailing unparsed bytes in WASM Table section")
            num_tables = cnt
        elif sec_id == 5:
            if len(sec) == 0:
                raise IndependentVerificationError("Empty WASM memory section")
            cnt, p = _read_uleb(sec, 0)
            if cnt != 1:
                raise IndependentVerificationError(f"WASM must declare exactly 1 memory, got {cnt}")
            fl, p = _read_uleb(sec, p)
            if fl not in (0, 1) or (fl & 1) == 0:
                raise IndependentVerificationError("WASM memory MUST declare an explicit maximum bound (METRON VII)")
            init_p, p = _read_uleb(sec, p)
            max_p, p = _read_uleb(sec, p)
            if p != len(sec):
                raise IndependentVerificationError("Trailing unparsed bytes in WASM Memory section")
            if max_p < init_p:
                raise IndependentVerificationError("WASM memory max < initial")
            if init_p > max_pages_allowed or max_p > max_pages_allowed:
                raise IndependentVerificationError(f"WASM memory ({init_p}..{max_p} pages) exceeds budget ({max_pages_allowed})")
            memories.append((init_p, max_p))
        elif sec_id == 6:
            if len(sec) == 0:
                raise IndependentVerificationError("Empty WASM global section")
            cnt, p = _read_uleb(sec, 0)
            for _ in range(cnt):
                if p + 2 > len(sec) or sec[p] not in _WASM_VALTYPES or sec[p + 1] not in (0, 1):
                    raise IndependentVerificationError("Invalid WASM global header")
                p = _skip_init_expr(sec, p + 2)
            if p != len(sec):
                raise IndependentVerificationError("Trailing unparsed bytes in WASM Global section")
            num_globals = cnt
        elif sec_id == 7:
            if len(sec) == 0:
                raise IndependentVerificationError("Empty WASM export section")
            cnt, p = _read_uleb(sec, 0)
            for _ in range(cnt):
                ename, p = _read_wasm_name(sec, p)
                if not ename:
                    raise IndependentVerificationError("Empty WASM export name rejected")
                if p >= len(sec):
                    raise IndependentVerificationError("Truncated WASM export kind")
                ekind = sec[p]
                eidx, p = _read_uleb(sec, p + 1)
                if ename in exports:
                    raise IndependentVerificationError(f"Duplicate WASM export: {ename}")
                if ekind == 0:
                    if eidx >= len(func_type_indices):
                        raise IndependentVerificationError(f"Exported function index out of bounds: {ename}")
                elif ekind == 1:
                    if eidx >= num_tables:
                        raise IndependentVerificationError(f"Exported table index out of bounds: {ename}")
                elif ekind == 2:
                    if eidx >= len(memories):
                        raise IndependentVerificationError(f"Exported memory index out of bounds: {ename}")
                elif ekind == 3:
                    if eidx >= num_globals:
                        raise IndependentVerificationError(f"Exported global index out of bounds: {ename}")
                else:
                    raise IndependentVerificationError(f"Unknown WASM export kind {ekind}: {ename}")
                exports[ename] = (ekind, eidx)
            if p != len(sec):
                raise IndependentVerificationError("Trailing unparsed bytes in WASM Export section")
        elif sec_id == 8:
            sidx, p = _read_uleb(sec, 0)
            if p != len(sec):
                raise IndependentVerificationError("Trailing unparsed bytes in WASM Start section")
            if sidx >= len(func_type_indices):
                raise IndependentVerificationError(f"Start function index out of bounds: {sidx}")
        elif sec_id == 12:
            dcnt, p = _read_uleb(sec, 0)
            if p != len(sec):
                raise IndependentVerificationError("Trailing unparsed bytes in WASM DataCount section")
            data_count_declared = dcnt
        elif sec_id == 10:
            code_bodies, p = _read_uleb(sec, 0)
            if code_bodies != len(func_type_indices):
                raise IndependentVerificationError("WASM code body count != function count")
            for _ in range(code_bodies):
                blen, p = _read_uleb(sec, p)
                if blen == 0 or p + blen > len(sec) or sec[p + blen - 1] != 0x0B:
                    raise IndependentVerificationError("Invalid or unterminated WASM code body")
                p += blen
            if p != len(sec):
                raise IndependentVerificationError("Trailing unparsed bytes in WASM Code section")
        elif sec_id == 11:
            data_segments, p = _read_uleb(sec, 0)
            for _ in range(data_segments):
                mode, p = _read_uleb(sec, p)
                if mode == 0:
                    p = _skip_init_expr(sec, p)
                elif mode == 1:
                    pass
                elif mode == 2:
                    memidx, p = _read_uleb(sec, p)
                    if memidx >= len(memories):
                        raise IndependentVerificationError("WASM data segment memory index OOB")
                    p = _skip_init_expr(sec, p)
                else:
                    raise IndependentVerificationError(f"Invalid WASM data mode: {mode}")
                dlen, p = _read_uleb(sec, p)
                if p + dlen > len(sec):
                    raise IndependentVerificationError("Truncated WASM data payload")
                p += dlen
            if p != len(sec):
                raise IndependentVerificationError("Trailing unparsed bytes in WASM Data section")

        pos = p_end

    if not memories:
        raise IndependentVerificationError("WASM module missing Section 5 Memory")
    if func_type_indices and (code_bodies is None or code_bodies != len(func_type_indices)):
        raise IndependentVerificationError("WASM module missing matching Code section")
    if data_count_declared is not None and data_segments is not None and data_count_declared != data_segments:
        raise IndependentVerificationError("WASM DataCount != Data segment count")

    if required_export_abis:
        for req_name, (exp_kind, exp_sig) in required_export_abis.items():
            if req_name not in exports:
                raise IndependentVerificationError(f"Missing required WASM export: {req_name}")
            actual_kind, actual_idx = exports[req_name]
            if actual_kind != exp_kind:
                raise IndependentVerificationError(f"Export {req_name} kind mismatch: {actual_kind} != {exp_kind}")
            if exp_kind == 0 and exp_sig is not None:
                actual_sig = types[func_type_indices[actual_idx]]
                if actual_sig != exp_sig:
                    raise IndependentVerificationError(f"Export {req_name} ABI signature mismatch: {actual_sig} != {exp_sig}")

    oracle_res = verify_wasm_with_host_oracles(wasm_bytes, require_node=False) if use_host_oracle else {}
    return {"sections": section_ids, "memories": memories, "exports_count": len(exports), "host_oracle": oracle_res}


def inspect_canonical_zip(
    zip_bytes: bytes,
    *,
    require_stored: bool = True,
    require_canonical_meta: bool = True,
    secret_scan: bool = True,
    allowed_names: frozenset[str] | None = None,
) -> dict[str, Any]:
    if len(zip_bytes) > _MAX_ZIP_BYTES:
        raise IndependentVerificationError(f"ZIP exceeds aggregate limit ({len(zip_bytes)} bytes)")
    # Raw Central Directory filename guard: CPython zipfile on Windows silently rewrites '\\' to '/' in _RealGetContents
    eocd = zip_bytes.rfind(b"PK\x05\x06", max(0, len(zip_bytes) - 65558))
    if eocd >= 0 and eocd + 22 <= len(zip_bytes):
        cd_cnt = int.from_bytes(zip_bytes[eocd + 10 : eocd + 12], "little")
        cd_off = int.from_bytes(zip_bytes[eocd + 16 : eocd + 20], "little")
        if cd_off != 0xFFFFFFFF and cd_cnt != 0xFFFF and cd_off + 46 <= eocd:
            cpos = cd_off
            for _ in range(cd_cnt):
                if cpos + 46 > len(zip_bytes) or zip_bytes[cpos : cpos + 4] != b"PK\x01\x02":
                    break
                nlen = int.from_bytes(zip_bytes[cpos + 28 : cpos + 30], "little")
                xlen = int.from_bytes(zip_bytes[cpos + 30 : cpos + 32], "little")
                clen = int.from_bytes(zip_bytes[cpos + 32 : cpos + 34], "little")
                raw_name = zip_bytes[cpos + 46 : cpos + 46 + nlen]
                if b"\\" in raw_name or b"\x00" in raw_name:
                    raise IndependentVerificationError(f"Unsafe ZIP path rejected (raw CD): {raw_name!r}")
                cpos += 46 + nlen + xlen + clen
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            if zf.comment:
                raise IndependentVerificationError("Non-empty ZIP comment rejected")
            infos = zf.infolist()
            if len(infos) == 0 or len(infos) > _MAX_ZIP_ENTRIES:
                raise IndependentVerificationError(f"Out-of-range ZIP entry count: {len(infos)}")

            raw_names: list[str] = []
            seen_exact: set[str] = set()
            seen_lower: set[str] = set()
            entries: dict[str, bytes] = {}
            total_unpacked = 0

            for zi in infos:
                name = zi.filename
                if not name or "\x00" in name or "\\" in name or name.startswith("/") or ":" in name:
                    raise IndependentVerificationError(f"Unsafe ZIP path rejected: {name!r}")
                segs = name.split("/")
                if any(s in ("", ".", "..") for s in segs):
                    raise IndependentVerificationError(f"Path traversal segment rejected: {name!r}")
                if ((zi.external_attr >> 16) & 0o170000) == stat.S_IFLNK:
                    raise IndependentVerificationError(f"Symlink entry rejected: {name}")
                if name in seen_exact:
                    raise IndependentVerificationError(f"Duplicate ZIP entry rejected: {name}")
                seen_exact.add(name)
                low = name.lower()
                if low in seen_lower:
                    raise IndependentVerificationError(f"Case-collision entry rejected: {name}")
                seen_lower.add(low)

                if require_stored and zi.compress_type != zipfile.ZIP_STORED:
                    raise IndependentVerificationError(f"Non-canonical compression type on {name}: {zi.compress_type}")
                if require_canonical_meta:
                    if zi.date_time != _CANONICAL_DT:
                        raise IndependentVerificationError(f"Non-canonical timestamp on {name}: {zi.date_time}")
                    if zi.create_system != 0:
                        raise IndependentVerificationError(f"Non-canonical create_system on {name}: {zi.create_system}")
                if zi.compress_size > 0 and (zi.file_size / zi.compress_size) > 100.0:
                    raise IndependentVerificationError(f"Compression bomb ratio rejected: {name}")
                total_unpacked += zi.file_size
                if total_unpacked > _MAX_ZIP_BYTES:
                    raise IndependentVerificationError("Aggregate unpacked size exceeds 64 MiB limit")
                raw = zf.read(name)
                if len(raw) != zi.file_size:
                    raise IndependentVerificationError(f"Size mismatch reading {name}")
                entries[name] = raw
                raw_names.append(name)

            if require_canonical_meta and raw_names != sorted(raw_names):
                raise IndependentVerificationError("Non-canonical unsorted ZIP entry ordering rejected")
    except IndependentVerificationError:
        raise
    except Exception as exc:
        raise IndependentVerificationError(f"Corrupt ZIP container: {exc}") from exc

    if allowed_names is not None:
        extra = set(entries.keys()) - allowed_names
        if extra:
            raise IndependentVerificationError(f"Unexpected ZIP entries rejected: {sorted(extra)}")

    if "SHA256SUMS" not in entries:
        raise IndependentVerificationError("Missing root SHA256SUMS")

    sums: dict[str, str] = {}
    try:
        sha_lines = entries["SHA256SUMS"].decode("utf-8").splitlines()
    except Exception as exc:
        raise IndependentVerificationError(f"Malformed SHA256SUMS: {exc}") from exc

    for ln in sha_lines:
        if not ln.strip():
            continue
        m = re.match(r"^([0-9a-f]{64})  (.+)$", ln)
        if not m:
            raise IndependentVerificationError(f"Malformed SHA256SUMS line: {ln!r}")
        h, rel = m.group(1), m.group(2).strip()
        if rel in sums:
            raise IndependentVerificationError(f"Duplicate SHA256SUMS entry rejected: {rel}")
        sums[rel] = h

    payload_names = set(entries.keys()) - {"SHA256SUMS"}
    if set(sums.keys()) != payload_names:
        raise IndependentVerificationError("Root SHA256SUMS mismatch vs archive entries")
    for rel, exp_h in sums.items():
        if sha256_hex(entries[rel]) != exp_h:
            raise IndependentVerificationError(f"Archive entry hash mismatch: {rel}")

    if secret_scan:
        for rel, raw in entries.items():
            if rel.endswith((".wasm", ".zcar", ".png", ".zip")):
                continue
            if Path(rel).name in _SKIP_SECRET_FILES:
                continue
            txt = raw.decode("utf-8", errors="replace")
            for label, pat in SECRET_PATTERNS:
                if pat.search(txt):
                    raise IndependentVerificationError(f"Secret leak pattern {label} in {rel}")

    return {"entry_count": len(entries), "root_sha256sums_count": len(sums), "entries": entries}


class AnexelegktosStateMachine:
    """Non-bypassable authentication-first verification state machine."""

    STATES = (
        "INIT",
        "ANCHOR_VALIDATED",
        "BACKEND_KAT_VERIFIED",
        "SNAPSHOT_AUTHENTICATED",
        "ARCHIVE_STRUCTURALLY_VALID",
        "CARTRIDGES_VERIFIED",
        "COMPLETE",
    )

    def __init__(self) -> None:
        self.state = "INIT"
        self.anchor: dict[str, Any] = {}
        self.active_backends: list[str] = []
        self.raw_zip: bytes = b""
        self.zip_sha256: str = ""
        self.inspected: dict[str, Any] = {}
        self.pre_auth_archive_exec_count = 0
        self.post_auth_wasm_corroborated = False

    def _expect(self, required: str) -> None:
        if self.state != required:
            self.state = "REJECTED"
            raise IndependentVerificationError(f"State machine transition violation: expected {required}, got {self.state}")

    def validate_anchor(self, anchor_obj: dict[str, Any]) -> None:
        self._expect("INIT")
        _require(isinstance(anchor_obj, dict) and anchor_obj.get("schema") == "ZKAEDI_AETHER_V6_EXTERNAL_ROOT_ANCHOR", "Invalid external anchor schema")
        _require(anchor_obj.get("hybrid_policy") == "REQUIRE_BOTH_ES256_AND_MLDSA65", "Anchor must enforce REQUIRE_BOTH_ES256_AND_MLDSA65")
        quorum = anchor_obj.get("quorum_threshold")
        _require(isinstance(quorum, int) and not isinstance(quorum, bool) and quorum >= 2, f"Quorum threshold < 2 rejected: {quorum}")

        roots = anchor_obj.get("roots")
        _require(isinstance(roots, dict) and len(roots) >= quorum, "Insufficient roots in trust anchor")

        seen_es_sec1: set[bytes] = set()
        seen_ml_pks: set[bytes] = set()
        active_cnt = 0
        for rid, rec in roots.items():
            _require(isinstance(rec, dict) and rec.get("root_id") == rid, f"Malformed root record: {rid}")
            es_sec1, es_pub = _extract_es256_sec1(rec)
            _require(es_pub is not None, f"Anchor root {rid} missing ES256 JWK")
            _require(es_sec1 not in seen_es_sec1, f"Duplicate decoded ES256 public key across trust registry: {rid}")
            seen_es_sec1.add(es_sec1)

            pk_b = _hex_dec_canonical(str(rec.get("mldsa65_pk_hex", "")), 1952)
            pk_sha = sha256_hex(pk_b)
            _require(pk_sha == _hex_dec_canonical(str(rec.get("mldsa65_pk_sha256", "")), 32).hex(), f"ML-DSA-65 sha256 mismatch in anchor for {rid}")
            _require(pk_b not in seen_ml_pks, f"Duplicate decoded ML-DSA-65 public key across trust registry: {rid}")
            seen_ml_pks.add(pk_b)
            if rec.get("status") == "ACTIVE":
                active_cnt += 1

        _require(active_cnt >= quorum, f"Insufficient active roots: {active_cnt} < {quorum}")
        self.anchor = anchor_obj
        self.state = "ANCHOR_VALIDATED"

    def verify_host_crypto_backends(self) -> dict[str, Any]:
        self._expect("ANCHOR_VALIDATED")
        kat = _load_startup_kat()
        bad_sig = bytearray(kat["sig"])
        bad_sig[17] ^= 0x01
        bad_ctx = kat["ctx"] + b"-TAMPER"

        probe_details: dict[str, str] = {}
        active: list[str] = []

        ossl_pos = _openssl_verify_mldsa65(kat["pk"], kat["sig"], kat["msg"], kat["ctx"])
        if ossl_pos is None:
            probe_details["libcrypto_openssl"] = "UNAVAILABLE_OR_NO_MLDSA65"
        else:
            ossl_bad = _openssl_verify_mldsa65(kat["pk"], bytes(bad_sig), kat["msg"], kat["ctx"])
            ossl_ctx = _openssl_verify_mldsa65(kat["pk"], kat["sig"], kat["msg"], bad_ctx)
            _require(ossl_pos is True and ossl_bad is False and ossl_ctx is False, "OpenSSL libcrypto startup KAT failed!")
            active.append("libcrypto_openssl")
            probe_details["libcrypto_openssl"] = "KAT_VERIFIED"

        node_bin = _find_node()
        if node_bin is None:
            probe_details["node_crypto_mldsa65"] = "NODE_NOT_FOUND"
        else:
            ver = _node_version_tuple(node_bin)
            if ver is None or ver < (24, 8, 0):
                probe_details["node_crypto_mldsa65"] = f"UNSUPPORTED_NODE_VERSION_{ver}"
            else:
                res = _node_native_verify_batch(
                    node_bin,
                    [
                        {"pk": kat["pk"].hex(), "sig": kat["sig"].hex(), "msg": kat["msg"].hex(), "ctx": kat["ctx"].hex()},
                        {"pk": kat["pk"].hex(), "sig": bytes(bad_sig).hex(), "msg": kat["msg"].hex(), "ctx": kat["ctx"].hex()},
                        {"pk": kat["pk"].hex(), "sig": kat["sig"].hex(), "msg": kat["msg"].hex(), "ctx": bad_ctx.hex()},
                    ],
                )
                _require(res == [True, False, False], f"Node crypto ML-DSA-65 startup KAT failed: {res}")
                active.append("node_crypto_mldsa65")
                probe_details["node_crypto_mldsa65"] = f"KAT_VERIFIED_NODE_{ver[0]}.{ver[1]}.{ver[2]}"

        _require(len(active) >= 1, f"No KAT-verified host-native ML-DSA-65 backend available: {probe_details}")
        self.active_backends = active
        self.state = "BACKEND_KAT_VERIFIED"
        return probe_details

    def _verify_envelope_host_only(self, env: dict[str, Any], expected_msg_type: str) -> dict[str, Any]:
        _require(isinstance(env, dict), "Envelope not object")
        exp_ctx = f"ZKAEDI-AETHER-V6-{expected_msg_type.upper().replace('_', '-')}"
        _require(env.get("schema") == "ZKAEDI_KLEIDOKRATOR_V6_HYBRID_ENVELOPE", "Bad envelope schema")
        _require(env.get("algorithm") == "HYBRID_2OF3_ES256_MLDSA65", "Bad algorithm")
        _require(env.get("hybrid_policy") == "REQUIRE_BOTH_ES256_AND_MLDSA65", "Bad hybrid policy")
        _require(env.get("message_type") == expected_msg_type and env.get("context") == exp_ctx, "Message type/context mismatch")
        _require(env.get("authority_id") == self.anchor.get("authority_id"), "Authority ID mismatch")

        payload = env.get("payload")
        purpose = env.get("purpose")
        _require(isinstance(payload, dict) and isinstance(purpose, str) and bool(purpose), "Missing payload/purpose")
        payload_sha = sha256_hex(canon_bytes(payload))
        _require(_hex_dec_canonical(str(env.get("payload_sha256", "")), 32).hex() == payload_sha, "payload_sha256 mismatch")

        msg = canon_bytes({
            "protocol_version": env.get("protocol_version"),
            "message_type": expected_msg_type,
            "context": exp_ctx,
            "authority_id": self.anchor["authority_id"],
            "purpose": purpose,
            "payload_sha256": payload_sha,
        })

        roots = self.anchor["roots"]
        sigs = env.get("signatures")
        _require(isinstance(sigs, list) and len(sigs) <= len(roots), "Invalid signatures list")

        valid_roots: set[str] = set()
        valid_es_sec1: set[bytes] = set()
        valid_ml_pks: set[bytes] = set()
        pending_ml: list[tuple[str, str, bytes, bytes]] = []

        for entry in sigs:
            _require(isinstance(entry, dict), "Non-object signature entry")
            rid = entry.get("root_id")
            _require(isinstance(rid, str) and rid in roots, f"Unknown root_id: {rid}")
            _require(rid not in valid_roots, f"Duplicate root_id in signatures: {rid}")
            rrec = roots[rid]
            _require(rrec.get("status") == "ACTIVE", f"Inactive root: {rid}")

            es_sec1, es_pub = _extract_es256_sec1(rrec)
            _require(es_sec1 not in valid_es_sec1, f"Duplicate decoded ES256 key in quorum: {rid}")
            ekid = _es256_kid(es_pub)
            _require(ekid == entry.get("es256_key_id"), f"ES256 key id mismatch for {rid}")
            es_sig = _b64u_dec_canonical(str(entry.get("es256_sig_b64u", "")), 64)
            _require(verify_p256(es_pub, msg, es_sig), f"ES256 signature invalid for {rid}")

            pk_b = _hex_dec_canonical(str(rrec["mldsa65_pk_hex"]), 1952)
            _require(pk_b not in valid_ml_pks, f"Duplicate decoded ML-DSA-65 key in quorum: {rid}")
            sig_b = _hex_dec_canonical(str(entry.get("mldsa65_sig_hex", "")), 3309)
            pk_sha = sha256_hex(pk_b)
            _require(pk_sha == _hex_dec_canonical(str(entry.get("mldsa65_pk_sha256", "")), 32).hex(), f"Malformed ML-DSA-65 fields for {rid}")
            pending_ml.append((rid, ekid, pk_b, sig_b))
            valid_roots.add(rid)
            valid_es_sec1.add(es_sec1)
            valid_ml_pks.add(pk_b)

        ctx_b = exp_ctx.encode("utf-8")
        if "libcrypto_openssl" in self.active_backends:
            for rid, _, pk_b, sig_b in pending_ml:
                _require(_openssl_verify_mldsa65(pk_b, sig_b, msg, ctx_b) is True, f"OpenSSL ML-DSA-65 failed for {rid}")

        if "node_crypto_mldsa65" in self.active_backends:
            node_bin = _find_node()
            _require(node_bin is not None, "Node binary disappeared mid-verification")
            reqs = [{"pk": pk_b.hex(), "sig": sig_b.hex(), "msg": msg.hex(), "ctx": ctx_b.hex()} for _, _, pk_b, sig_b in pending_ml]
            nres = _node_native_verify_batch(node_bin, reqs)
            for (rid, _, _, _), ok in zip(pending_ml, nres):
                _require(ok is True, f"Node crypto ML-DSA-65 failed for {rid}")

        quorum = int(self.anchor["quorum_threshold"])
        _require(len(valid_roots) >= quorum, f"Root identity quorum insufficient: {len(valid_roots)} < {quorum}")
        _require(len(valid_es_sec1) >= quorum, f"ES256 decoded key quorum insufficient: {len(valid_es_sec1)} < {quorum}")
        _require(len(valid_ml_pks) >= quorum, f"ML-DSA-65 decoded key quorum insufficient: {len(valid_ml_pks)} < {quorum}")

        return {
            "msg": msg,
            "ctx": ctx_b,
            "payload": payload,
            "payload_sha256": payload_sha,
            "pending_ml": pending_ml,
            "unique_counts": {"roots": len(valid_roots), "es256_keys": len(valid_es_sec1), "mldsa65_keys": len(valid_ml_pks)},
        }

    def authenticate_snapshot(self, raw_zip: bytes, hybrid_sig: dict[str, Any]) -> dict[str, Any]:
        self._expect("BACKEND_KAT_VERIFIED")
        _require(len(raw_zip) <= _MAX_ZIP_BYTES, "Archive snapshot exceeds 64 MiB")
        z_sha = sha256_hex(raw_zip)
        env_res = self._verify_envelope_host_only(hybrid_sig, "release")
        _require(env_res["payload"].get("archive_sha256") == z_sha, "Detached signature archive_sha256 != immutable snapshot sha256")
        self.raw_zip = raw_zip
        self.zip_sha256 = z_sha
        self.state = "SNAPSHOT_AUTHENTICATED"
        return env_res

    def validate_archive_structure_and_closure(self) -> dict[str, Any]:
        self._expect("SNAPSHOT_AUTHENTICATED")
        inspected = inspect_canonical_zip(self.raw_zip, require_stored=True, require_canonical_meta=True, secret_scan=True)
        entries = inspected["entries"]

        nested_counts: dict[str, int] = {}
        expected_nested = [
            ("v3.0", "releases/aether-v3.0-apotheosis"),
            ("v4.0", "releases/aether-v4.0-pantodynamis"),
            ("v5.0.1", "releases/aether-v5.0-athanasia"),
            ("v5.1.0", "releases/aether-v5.1-athanasia"),
            ("v6.0.0", "releases/aether-v6.0-autokrator"),
            ("v6.1.0", "releases/aether-v6.1-axiokrator"),
            ("v6.2.0", "releases/aether-v6.2-akephalos"),
        ]
        if "releases/aether-v6.3-anexelegktos/SHA256SUMS" in entries:
            expected_nested.append(("v6.3.0", "releases/aether-v6.3-anexelegktos"))
        for label, prefix in expected_nested:
            sk = f"{prefix}/SHA256SUMS"
            _require(sk in entries, f"Missing nested {sk}")
            cnt = 0
            seen_sub: set[str] = set()
            for ln in entries[sk].decode("utf-8").splitlines():
                if not ln.strip():
                    continue
                exp_h, rel = ln.split(None, 1)
                rname = rel.strip().lstrip("*")
                _require(rname not in seen_sub, f"Duplicate entry in nested {sk}: {rname}")
                seen_sub.add(rname)
                fk = f"{prefix}/{rname}"
                _require(fk in entries and sha256_hex(entries[fk]) == exp_h, f"Nested hash mismatch: {fk}")
                cnt += 1
            nested_counts[label] = cnt

        assert_audit = audit_zero_python_asserts(entries)
        self.inspected = inspected
        self.state = "ARCHIVE_STRUCTURALLY_VALID"
        return {"nested_counts": nested_counts, "zero_assert_files": len(assert_audit)}

    def verify_cartridges_and_corroborate(self, release_env_res: dict[str, Any]) -> dict[str, Any]:
        self._expect("ARCHIVE_STRUCTURALLY_VALID")
        entries = self.inspected["entries"]
        expected_abis = {
            "math.vec_fma_like_f32": {
                "memory": (2, None),
                "aether_init_fixtures": (0, (("i32",), ("i32",))),
                "aether_buf_a": (0, ((), ("i32",))),
                "aether_buf_b": (0, ((), ("i32",))),
                "aether_buf_c": (0, ((), ("i32",))),
                "aether_buf_out": (0, ((), ("i32",))),
                "aether_vec_fma_like_f32": (0, (("i32",), ("i32",))),
            },
            "spectral.fft_1d": {
                "memory": (2, None),
                "aether_init_fixtures": (0, (("i32",), ("i32",))),
                "aether_buf_fft_re": (0, ((), ("i32",))),
                "aether_buf_fft_im": (0, ((), ("i32",))),
                "aether_buf_out": (0, ((), ("i32",))),
                "aether_fft_1d": (0, (("i32", "i32"), ("i32",))),
            },
        }
        required_cart_entries = frozenset({
            "kernel.c", "kernel.wasm", "kernel.simd.wasm", "manifest.json",
            "oracle.py", "vectors.json", "provenance.json", "hybrid_sig.json", "SHA256SUMS",
        })

        cart_summary: dict[str, Any] = {}
        post_auth_wasm_reqs: list[dict[str, Any]] = []
        for _, _, pk_b, sig_b in release_env_res["pending_ml"]:
            post_auth_wasm_reqs.append({
                "op": "verify", "pk": pk_b.hex(), "sig": sig_b.hex(),
                "msg": release_env_res["msg"].hex(), "ctx": release_env_res["ctx"].hex(),
            })

        for zname in ("cartridges/aether_vec_fma_v1.zcar", "cartridges/aether_fft1d_v1.zcar"):
            _require(zname in entries, f"Missing cartridge in bundle: {zname}")
            z_ins = inspect_canonical_zip(
                entries[zname],
                require_stored=True,
                require_canonical_meta=True,
                secret_scan=False,
                allowed_names=required_cart_entries,
            )
            ze = z_ins["entries"]
            _require(required_cart_entries.issubset(set(ze.keys())), f"Cartridge {zname} missing entries")
            z_man = strict_json_loads(ze["manifest.json"].decode("utf-8"))
            z_sig = strict_json_loads(ze["hybrid_sig.json"].decode("utf-8"))
            z_man_canon = canon_bytes(z_man)

            # ERGASTERION IV: exact signed manifest canonical byte equality & artifact SHA-256 bindings
            _require(
                canon_bytes(z_sig.get("payload")) == z_man_canon and z_sig.get("payload_sha256") == sha256_hex(z_man_canon),
                f"{zname} hybrid_sig payload does not match canonical manifest.json bytes",
            )
            k_obj = z_man.get("kernel", {})
            _require(k_obj.get("wasm_sha256") == sha256_hex(ze["kernel.wasm"]), f"{zname} manifest.kernel.wasm_sha256 mismatch")
            _require(k_obj.get("simd_wasm_sha256") == sha256_hex(ze["kernel.simd.wasm"]), f"{zname} manifest.kernel.simd_wasm_sha256 mismatch")
            _require(z_man.get("qualification", {}).get("vectors_sha256") == sha256_hex(ze["vectors.json"]), f"{zname} vectors_sha256 mismatch")

            exe = z_man.get("execution", {})
            _require(exe.get("network") is False and exe.get("filesystem") is False and exe.get("wasm_imports") == [], f"{zname} deny-by-default violated")
            max_mem = int(exe.get("max_memory_bytes", 0))
            kid = k_obj.get("id")
            _require(kid in expected_abis, f"Unknown cartridge kernel id: {kid}")

            sc_info = validate_wasm_strict(ze["kernel.wasm"], max_memory_bytes=max_mem, required_export_abis=expected_abis[kid], use_host_oracle=True)
            sm_info = validate_wasm_strict(ze["kernel.simd.wasm"], max_memory_bytes=max_mem, required_export_abis=expected_abis[kid], use_host_oracle=True)

            c_env = self._verify_envelope_host_only(z_sig, "cartridge")
            for _, _, pk_b, sig_b in c_env["pending_ml"]:
                post_auth_wasm_reqs.append({
                    "op": "verify", "pk": pk_b.hex(), "sig": sig_b.hex(),
                    "msg": c_env["msg"].hex(), "ctx": c_env["ctx"].hex(),
                })
            cart_summary[zname] = {
                "kernel_id": kid,
                "exact_signed_manifest_bound": True,
                "wasm_sha256_bound": True,
                "simd_sha256_bound": True,
                "vectors_sha256_bound": True,
                "scalar_memories": sc_info["memories"],
                "simd_memories": sm_info["memories"],
                "host_sig_verified": True,
            }

        if _find_node() is not None and BRIDGE_REL.as_posix() in entries and MLDSA_WASM_REL.as_posix() in entries:
            work = Path(tempfile.mkdtemp(prefix="anexelegktos_postauth_"))
            try:
                bjs = work / "bridge.mjs"
                mw = work / "mldsa.wasm"
                bjs.write_bytes(entries[BRIDGE_REL.as_posix()])
                mw.write_bytes(entries[MLDSA_WASM_REL.as_posix()])
                w_res = _wasm_verify_batch_post_auth(post_auth_wasm_reqs, mw, bjs)
                _require(len(w_res) == len(post_auth_wasm_reqs) and all(r.get("valid") is True for r in w_res), "Post-auth ZCC-WASM secondary ML-DSA-65 corroboration failed!")
                self.post_auth_wasm_corroborated = True
            finally:
                shutil.rmtree(work, ignore_errors=True)

        self.state = "CARTRIDGES_VERIFIED"
        return cart_summary

    def finalize(self, backend_probes: dict[str, str], closure_info: dict[str, Any], cart_info: dict[str, Any]) -> dict[str, Any]:
        self._expect("CARTRIDGES_VERIFIED")
        self.state = "COMPLETE"
        return {
            "VERDICT": "PASS",
            "authority": "ANEXELEGKTOS",
            "verifier_version": VERIFIER_VERSION,
            "state_machine": "COMPLETE",
            "pre_auth_archive_code_executed": self.pre_auth_archive_exec_count,
            "host_native_crypto_backends": backend_probes,
            "post_auth_zcc_wasm_corroborated": self.post_auth_wasm_corroborated,
            "archive_sha256": self.zip_sha256,
            "entry_count": self.inspected["entry_count"],
            "nested_sha256sums": closure_info["nested_counts"],
            "zero_assert_files_verified": closure_info["zero_assert_files"],
            "cartridges": cart_info,
        }


def audit_zero_python_asserts(entries: dict[str, bytes]) -> dict[str, int]:
    scanned = {}
    for rel, raw in entries.items():
        is_target = rel.endswith(".py") and (
            rel.startswith("tools/aether_v6_")
            or rel in ("sdk/zcar_sdk.py", "sdk/aether_v6_client.py")
            or rel.endswith("INDEPENDENT_VERIFIER.py")
        )
        if is_target:
            tree = ast.parse(raw.decode("utf-8"))
            assert_cnt = sum(1 for node in ast.walk(tree) if isinstance(node, ast.Assert))
            if assert_cnt != 0:
                raise IndependentVerificationError(f"Python assert statement(s) ({assert_cnt}) prohibited in {rel}")
            scanned[rel] = 0
    return scanned


def verify_archive(zip_path: Path, hybrid_sig_path: Path | None, anchor_path: Path | None, *, strict: bool = True) -> dict[str, Any]:
    if strict and (hybrid_sig_path is None or anchor_path is None):
        raise IndependentVerificationError("Strict ANEXELEGKTOS verification requires external --hybrid-sig and --trust-anchor")
    _require(zip_path.is_file(), f"Missing ZIP archive: {zip_path}")
    _require(hybrid_sig_path is not None and anchor_path is not None, "Missing hybrid sig or trust anchor")

    sm = AnexelegktosStateMachine()
    anchor = strict_json_loads(anchor_path.read_text(encoding="utf-8"))
    sm.validate_anchor(anchor)
    probes = sm.verify_host_crypto_backends()

    raw_zip = zip_path.read_bytes()
    hs = strict_json_loads(hybrid_sig_path.read_text(encoding="utf-8"))
    env_res = sm.authenticate_snapshot(raw_zip, hs)
    closure_info = sm.validate_archive_structure_and_closure()
    cart_info = sm.verify_cartridges_and_corroborate(env_res)
    return sm.finalize(probes, closure_info, cart_info)


def _leb(u: int) -> bytes:
    out = bytearray()
    while True:
        b = u & 0x7F
        u >>= 7
        if u:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _sec(sid: int, payload: bytes) -> bytes:
    return bytes([sid]) + _leb(len(payload)) + payload


def _build_minimal_valid_wasm_all_4_exports() -> bytes:
    sec_type = _sec(1, b"\x01\x60\x00\x01\x7f")
    sec_func = _sec(3, b"\x01\x00")
    sec_table = _sec(4, b"\x01\x70\x00\x01")
    sec_mem = _sec(5, b"\x01\x01\x01\x02")
    sec_global = _sec(6, b"\x01\x7f\x00\x41\x2a\x0b")
    sec_export = _sec(7, b"\x04\x01f\x00\x00\x01t\x01\x00\x01m\x02\x00\x01g\x03\x00")
    sec_code = _sec(10, b"\x01\x04\x00\x41\x07\x0b")
    return b"\x00asm\x01\x00\x00\x00" + sec_type + sec_func + sec_table + sec_mem + sec_global + sec_export + sec_code


def _build_synthetic_quorum_fixture() -> tuple[dict[str, Any], list[dict[str, Any]], str]:
    g1 = bytes.fromhex("046b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c2964fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5")
    g2 = bytes.fromhex("047cf27b188d034f7e8a52380304b51ac3c08969e277f21b35a60b48fc4766997807775510db8ed040293d9ac69f7430dbba7dade63ce982299e04b79d227873d1")
    reg = {
        "schema": "ZKAEDI_AETHER_V6_EXTERNAL_ROOT_ANCHOR",
        "hybrid_policy": "REQUIRE_BOTH_ES256_AND_MLDSA65",
        "authority_id": "test-auth",
        "quorum_threshold": 2,
        "roots": {
            "root-01": {
                "root_id": "root-01",
                "status": "ACTIVE",
                "es256_pk_sec1_hex": g1.hex(),
                "mldsa65_pk_hex": "11" * 1952,
                "mldsa65_pk_sha256": sha256_hex(bytes([0x11]) * 1952),
            },
            "root-02": {
                "root_id": "root-02",
                "status": "ACTIVE",
                "es256_pk_sec1_hex": g2.hex(),
                "mldsa65_pk_hex": "22" * 1952,
                "mldsa65_pk_sha256": sha256_hex(bytes([0x22]) * 1952),
            },
        },
    }
    ph = "ab" * 32
    sigs = [
        {"root_id": "root-01", "authority_id": "test-auth", "context": "ctx-test", "payload_sha256": ph, "es256_sig_b64u": base64.urlsafe_b64encode(b"A" * 64).rstrip(b"=").decode("ascii"), "mldsa65_sig_hex": "aa" * 3309},
        {"root_id": "root-02", "authority_id": "test-auth", "context": "ctx-test", "payload_sha256": ph, "es256_sig_b64u": base64.urlsafe_b64encode(b"B" * 64).rstrip(b"=").decode("ascii"), "mldsa65_sig_hex": "bb" * 3309},
    ]
    return reg, sigs, ph


def run_standalone_self_tests(strict: bool = True) -> dict[str, Any]:
    """Run all 23 adversarial & positive verification controls standalone (without archive args)."""
    controls: dict[str, bool] = {}

    def _expect_pass(name: str, fn: Any) -> None:
        try:
            fn()
            controls[name] = True
        except Exception:
            controls[name] = False

    def _expect_fail(name: str, fn: Any, substr: str = "") -> None:
        try:
            fn()
            controls[name] = False
        except Exception as exc:
            controls[name] = (not substr) or (substr in str(exc))

    def _make_canonical_zip(items: dict[str, bytes], *, compress: int = zipfile.ZIP_STORED, dt=_CANONICAL_DT, order: list[str] | None = None, dup_sums: bool = False, dup_entry: bool = False) -> bytes:
        buf = io.BytesIO()
        all_items = dict(items)
        lines = [f"{sha256_hex(all_items[k])}  {k}" for k in sorted(all_items)]
        if dup_sums:
            k0 = sorted(all_items)[0]
            lines.append(f"{sha256_hex(all_items[k0])}  {k0}")
        all_items["SHA256SUMS"] = ("\n".join(lines) + "\n").encode("utf-8")
        keys = order if order is not None else sorted(all_items)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(buf, "w", compression=compress) as zf:
                for k in keys:
                    zi = zipfile.ZipInfo(k, date_time=dt)
                    zi.filename = k
                    zi.create_system = 0
                    zi.compress_type = compress
                    zi.external_attr = 0o644 << 16
                    zf.writestr(zi, all_items[k])
                if dup_entry:
                    zi2 = zipfile.ZipInfo(keys[0], date_time=dt)
                    zi2.filename = keys[0]
                    zi2.create_system = 0
                    zi2.compress_type = compress
                    zf.writestr(zi2, all_items[keys[0]])
        return buf.getvalue()

    valid_4k_wasm = _build_minimal_valid_wasm_all_4_exports()
    valid_wasm_hdr = b"\x00asm\x01\x00\x00\x00" + _sec(1, bytes([1, 0x60, 0x00, 0x00])) + _sec(3, bytes([1, 0x00]))
    valid_zip = _make_canonical_zip({"a.txt": b"ok", "dir/b.txt": b"ok2"})
    reg, sigs, ph = _build_synthetic_quorum_fixture()

    _expect_pass("01_zero_ast_asserts_self", lambda: audit_zero_python_asserts({"ANEXELEGKTOS_INDEPENDENT_VERIFIER.py": Path(__file__).read_bytes()}))
    _expect_pass("02_valid_4kind_wasm_and_host_oracle", lambda: validate_wasm_strict(valid_4k_wasm, max_memory_bytes=16 * 65536, use_host_oracle=strict))
    _expect_pass("03_valid_canonical_zip", lambda: inspect_canonical_zip(valid_zip))
    _expect_fail("04_noncanonical_b64u_padding_bits", lambda: _b64u_dec_canonical("AQB"), "padding")
    _expect_fail("05_uppercase_hex_rejected", lambda: _hex_dec_canonical("AAbb"), "lowercase")
    _expect_fail("06_off_curve_p256_point", lambda: validate_p256_sec1_uncompressed(bytes.fromhex("04" + "00" * 31 + "01" + "00" * 31 + "02")), "P-256 curve")

    def _dup_es() -> None:
        r2 = json.loads(json.dumps(reg))
        r2["roots"]["root-02"]["es256_pk_sec1_hex"] = r2["roots"]["root-01"]["es256_pk_sec1_hex"]
        validate_quorum_policy(r2, sigs, ph, "test-auth", "ctx-test")
    _expect_fail("07_duplicate_decoded_es256_registry", _dup_es, "Duplicate decoded ES256")

    def _dup_ml() -> None:
        r2 = json.loads(json.dumps(reg))
        r2["roots"]["root-02"]["mldsa65_pk_hex"] = r2["roots"]["root-01"]["mldsa65_pk_hex"]
        validate_quorum_policy(r2, sigs, ph, "test-auth", "ctx-test")
    _expect_fail("08_duplicate_decoded_mldsa65_registry", _dup_ml, "Duplicate decoded ML-DSA-65")

    def _rev_root() -> None:
        r2 = json.loads(json.dumps(reg))
        r2["roots"]["root-02"]["status"] = "REVOKED"
        validate_quorum_policy(r2, sigs, ph, "test-auth", "ctx-test")
    _expect_fail("09_revoked_root_cannot_meet_quorum", _rev_root, "inactive/revoked")

    _expect_fail("10_duplicate_json_keys", lambda: strict_json_loads('{"x":1,"x":2}'), "Duplicate")
    _expect_fail("11_explicit_json_nan", lambda: strict_json_loads('{"x":NaN}'), "Non-standard")
    _expect_fail("12_json_numeric_overflow_1e999", lambda: strict_json_loads('{"x":1e999}'), "overflow")
    _expect_fail("13_oversized_json_integer", lambda: strict_json_loads('{"x":' + ("9" * 100) + "}"), "Oversized")

    def _mut_exp(pat: bytes, bad_idx: int) -> bytes:
        w = bytearray(valid_4k_wasm)
        pos = w.find(pat)
        w[pos + len(pat) - 1] = bad_idx
        return bytes(w)
    _expect_fail("14_wasm_export_func_oob", lambda: validate_wasm_strict(_mut_exp(b"\x01f\x00\x00", 9), max_memory_bytes=16 * 65536), "Exported function")
    _expect_fail("15_wasm_export_table_oob", lambda: validate_wasm_strict(_mut_exp(b"\x01t\x01\x00", 9), max_memory_bytes=16 * 65536), "Exported table")
    _expect_fail("16_wasm_export_memory_oob", lambda: validate_wasm_strict(_mut_exp(b"\x01m\x02\x00", 9), max_memory_bytes=16 * 65536), "Exported memory")
    _expect_fail("17_wasm_export_global_oob", lambda: validate_wasm_strict(_mut_exp(b"\x01g\x03\x00", 9), max_memory_bytes=16 * 65536), "Exported global")
    _expect_fail("18_unparsed_trailing_memory_bytes", lambda: validate_wasm_strict(valid_wasm_hdr + _sec(5, bytes([1, 1, 1, 16, 0xDE, 0xAD])), max_memory_bytes=16 * 65536), "Trailing")
    _expect_fail("19_nonzero_wasm_imports", lambda: validate_wasm_strict(b"\x00asm\x01\x00\x00\x00" + _sec(1, bytes([1, 0x60, 0x00, 0x00])) + _sec(2, b"\x01\x03env\x01x\x00\x00") + _sec(5, bytes([1, 1, 1, 1])), max_memory_bytes=16 * 65536), "Forbidden")
    _expect_fail("20_host_oracle_invalid_opcode", lambda: verify_wasm_with_host_oracles(b"\x00asm\x01\x00\x00\x00\x01\x05\x01\x60\x00\x01\x7f\x03\x02\x01\x00\x0a\x05\x01\x03\x00\xfe\x0b", require_node=strict), "WebAssembly.validate")
    _expect_fail("21_zip_duplicate_checksum_and_entry", lambda: inspect_canonical_zip(_make_canonical_zip({"a.txt": b"ok"}, dup_entry=True)), "Duplicate ZIP")
    _expect_fail("22_zip_backslash_traversal", lambda: inspect_canonical_zip(_make_canonical_zip({"a\\b.txt": b"bad"})), "Unsafe ZIP")
    _expect_fail("23_zip_deflate_rejected", lambda: inspect_canonical_zip(_make_canonical_zip({"a.txt": b"ok"}, compress=zipfile.ZIP_DEFLATED)), "compression type")

    failed = [k for k, v in controls.items() if not v]
    return {
        "schema": "ZKAEDI_ANEXELEGKTOS_VERIFIER_SELF_TEST_V1",
        "verifier_version": VERIFIER_VERSION,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "total": len(controls),
        "passed": sum(1 for v in controls.values() if v),
        "failed": len(failed),
        "failed_controls": failed,
        "all_passed": len(failed) == 0,
        "controls": controls,
    }


def run_self_tests(zip_path: Path | None, hybrid_sig_path: Path | None, anchor_path: Path | None, *, strict: bool = True) -> dict[str, Any]:
    standalone = run_standalone_self_tests(strict=strict)
    if standalone["failed_controls"]:
        raise IndependentVerificationError(f"ANEXELEGKTOS standalone self-test control(s) failed: {standalone['failed_controls']}")

    if zip_path is None:
        return standalone

    _require(hybrid_sig_path is not None and anchor_path is not None, "--self-test with --zip requires --hybrid-sig and --trust-anchor")
    controls = dict(standalone["controls"])

    def _expect_fail(name: str, fn: Any) -> None:
        try:
            fn()
            controls[name] = False
        except Exception:
            controls[name] = True

    _expect_fail("24_missing_external_anchor_rejected", lambda: verify_archive(zip_path, None, None, strict=True))
    _expect_fail("25_state_machine_bypass_rejected", lambda: AnexelegktosStateMachine().validate_archive_structure_and_closure())

    anchor = strict_json_loads(anchor_path.read_text(encoding="utf-8"))
    bad_anchor = json.loads(json.dumps(anchor))
    r1, r2 = sorted(bad_anchor["roots"].keys())[:2]
    bad_anchor["roots"][r2]["es256_public_jwk"] = dict(bad_anchor["roots"][r1]["es256_public_jwk"])
    _expect_fail("26_duplicate_key_in_anchor_rejected", lambda: AnexelegktosStateMachine().validate_anchor(bad_anchor))

    work = Path(tempfile.mkdtemp(prefix="anex_st_"))
    try:
        bad_zip = work / "tampered.zip"
        raw = bytearray(zip_path.read_bytes())
        raw[100] ^= 0x01
        bad_zip.write_bytes(bytes(raw))
        _expect_fail("27_tampered_zip_rejected_pre_auth", lambda: verify_archive(bad_zip, hybrid_sig_path, anchor_path, strict=True))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    failed = [k for k, v in controls.items() if not v]
    _require(not failed, f"ANEXELEGKTOS archive self-test control(s) failed: {failed}")

    ver = verify_archive(zip_path, hybrid_sig_path, anchor_path, strict=True)
    ver["self_test_controls"] = controls
    return ver


def main() -> int:
    ap = argparse.ArgumentParser(description="ANEXELEGKTOS Zero-Shared-Code Independent Verifier")
    ap.add_argument("--zip", type=Path, default=None)
    ap.add_argument("--hybrid-sig", type=Path, default=None)
    ap.add_argument("--trust-anchor", type=Path, default=None)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--probe-backends", action="store_true")
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args()

    if args.probe_backends:
        sm = AnexelegktosStateMachine()
        sm.state = "ANCHOR_VALIDATED"
        probes = sm.verify_host_crypto_backends()
        print(json.dumps({"probe_backends": probes, "wabt_wasm_validate": _find_wasm_validate()}, indent=2), flush=True)
        return 0

    if args.self_test:
        res = run_self_tests(args.zip, args.hybrid_sig, args.trust_anchor, strict=bool(args.strict))
    else:
        if args.zip is None:
            raise IndependentVerificationError("--zip is required unless --self-test or --probe-backends is passed")
        res = verify_archive(args.zip, args.hybrid_sig, args.trust_anchor, strict=bool(args.strict))

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes((json.dumps(res, indent=2) + "\n").encode("utf-8"))
    print(json.dumps(res, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
