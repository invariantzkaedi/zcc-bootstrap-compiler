#!/usr/bin/env python3
"""ZKAEDI AETHER v5.1.0 ("ATHANASIA II") — KLEIDOKRATOR + AIONOKRATOR Hybrid 2-of-3 Quorum Authority.

Offline root custody (ES256 P-256 + FIPS 204 ML-DSA-65 via ZCC-compiled WASM32),
strict duplicate-key JSON parsing, fail-closed hybrid verification, and encrypted scrypt custody.
ZERO Python assert statements.
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import hmac
import json
import os
import secrets
import shutil
import struct
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BRIDGE_JS = ROOT / "tools" / "crypto" / "mldsa65_wasm_bridge.mjs"
DEFAULT_MLDSA_WASM = ROOT / "tools" / "crypto" / "zcc_mldsa65_edge_suite_zcc.wasm"

HYBRID_ENVELOPE_SCHEMA = "ZKAEDI_KLEIDOKRATOR_HYBRID_ENVELOPE_V1"
HYBRID_ALGORITHM = "HYBRID_2OF3_ES256_MLDSA65"
EXTERNAL_ANCHOR_SCHEMA = "ZKAEDI_AETHER_V51_EXTERNAL_ROOT_ANCHOR_V1"

CTX_DELEGATION = "ZKAEDI-AETHER-V51-DELEGATION-V1"
CTX_TRUST_ROOT = "ZKAEDI-AETHER-V51-TRUST-ROOT-V1"
CTX_CRL = "ZKAEDI-AETHER-V51-CRL-V1"
CTX_DIADOCHOS = "ZKAEDI-AETHER-V51-DIADOCHOS-V1"
CTX_BUILD_MANIFEST = "ZKAEDI-AETHER-V51-BUILD-MANIFEST-V1"
CTX_RELEASE_ARCHIVE = "ZKAEDI-AETHER-V51-RELEASE-ARCHIVE-V1"

_BACKUP_SCHEMA = "ZKAEDI_KLEIDOKRATOR_BACKUP_V2"
_BACKUP_KDF = "SCRYPT-N32768-R8-P1"
_BACKUP_CIPHER = "SHA3-256-CTR-HMAC-SHA256-AAD"

_P256_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_P256_A = _P256_P - 3
_P256_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
_P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_P256_GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
_P256_GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5


def _reject_dup_keys(pairs: list[tuple[str, object]]) -> dict:
    obj: dict = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"Duplicate JSON key rejected: {k}")
        obj[k] = v
    return obj


def json_loads_strict(text: str):
    if not isinstance(text, str):
        raise ValueError("Expected JSON text string")
    return json.loads(text, object_pairs_hook=_reject_dup_keys)


def canonical_json(val) -> str:
    return json.dumps(val, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def canonical_bytes(val) -> bytes:
    return canonical_json(val).encode("utf-8")


def sha256_hex_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256_hex_str(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def parse_utc(s: str) -> datetime:
    if not isinstance(s, str) or not s.strip():
        raise ValueError("Timestamp must be a non-empty ISO-8601 UTC string")
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp missing UTC timezone offset: {s}")
    return dt.astimezone(timezone.utc)


def fmt_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _b64u_decode(s: str) -> bytes:
    if not isinstance(s, str) or not s:
        raise ValueError("Expected non-empty base64url string")
    return base64.urlsafe_b64decode(s + ("=" * ((4 - len(s) % 4) % 4)))


def _b64u_encode(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def find_node_bin() -> str:
    cand = shutil.which("node")
    if cand:
        return cand
    for fallback in ("/home/ZKAEDI/.local/bin/node", "/usr/local/bin/node", "/usr/bin/node", r"C:\Program Files\nodejs\node.exe"):
        if Path(fallback).exists():
            return fallback
    raise RuntimeError("Node.js binary not found on PATH or standard locations")


def _ec_point_double(pt):
    if pt is None:
        return None
    x, y = pt
    if y == 0:
        return None
    lam = ((3 * x * x + _P256_A) * pow(2 * y, _P256_P - 2, _P256_P)) % _P256_P
    x3 = (lam * lam - 2 * x) % _P256_P
    y3 = (lam * (x - x3) - y) % _P256_P
    return (x3, y3)


def _ec_point_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2:
        if (y1 + y2) % _P256_P == 0:
            return None
        return _ec_point_double(p1)
    lam = ((y2 - y1) * pow(x2 - x1, _P256_P - 2, _P256_P)) % _P256_P
    x3 = (lam * lam - x1 - x2) % _P256_P
    y3 = (lam * (x1 - x3) - y1) % _P256_P
    return (x3, y3)


def _ec_scalar_mul(k: int, pt):
    res, cur = None, pt
    while k > 0:
        if k & 1:
            res = _ec_point_add(res, cur)
        cur = _ec_point_double(cur)
        k >>= 1
    return res


def _is_on_p256(qx: int, qy: int) -> bool:
    if not (0 <= qx < _P256_P and 0 <= qy < _P256_P):
        return False
    return ((qy * qy) - (qx * qx * qx + _P256_A * qx + _P256_B)) % _P256_P == 0


def compute_es256_key_id(pub_jwk: dict) -> str:
    if not isinstance(pub_jwk, dict):
        raise ValueError("pub_jwk must be a dict")
    thumb = canonical_json({
        "crv": pub_jwk.get("crv"),
        "kty": pub_jwk.get("kty"),
        "x": pub_jwk.get("x"),
        "y": pub_jwk.get("y"),
    })
    return sha256_hex_str(thumb)[:32]


def verify_es256_jwk_signature(pub_jwk: dict, message_bytes: bytes, sig_bytes: bytes) -> bool:
    try:
        if not isinstance(pub_jwk, dict) or pub_jwk.get("kty") != "EC" or pub_jwk.get("crv") != "P-256":
            return False
        qx = int.from_bytes(_b64u_decode(pub_jwk["x"]), "big")
        qy = int.from_bytes(_b64u_decode(pub_jwk["y"]), "big")
        if not _is_on_p256(qx, qy) or len(sig_bytes) != 64:
            return False
        r = int.from_bytes(sig_bytes[:32], "big")
        s = int.from_bytes(sig_bytes[32:], "big")
        if not (1 <= r < _P256_N and 1 <= s < _P256_N):
            return False
        z = int.from_bytes(hashlib.sha256(message_bytes).digest(), "big") % _P256_N
        w = pow(s, _P256_N - 2, _P256_N)
        pt = _ec_point_add(
            _ec_scalar_mul((z * w) % _P256_N, (_P256_GX, _P256_GY)),
            _ec_scalar_mul((r * w) % _P256_N, (qx, qy)),
        )
        return pt is not None and (pt[0] % _P256_N) == r
    except Exception:
        return False


def generate_es256_keypair_jwk() -> dict:
    node_bin = find_node_bin()
    js = (
        "const { generateKeyPairSync } = require('node:crypto');"
        "const kp = generateKeyPairSync('ec', { namedCurve: 'P-256' });"
        "const priv = kp.privateKey.export({ format: 'jwk' });"
        "const pub = { kty: priv.kty, crv: priv.crv, x: priv.x, y: priv.y, ext: true, key_ops: ['verify'] };"
        "process.stdout.write(JSON.stringify({ private_jwk: priv, public_jwk: pub }));"
    )
    res = subprocess.run([node_bin, "-e", js], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Node ES256 keygen failed: {res.stderr}")
    data = json_loads_strict(res.stdout)
    data["key_id"] = compute_es256_key_id(data["public_jwk"])
    return data


def sign_es256_jwk(priv_jwk: dict, message_bytes: bytes) -> bytes:
    node_bin = find_node_bin()
    js = (
        "const { createPrivateKey, sign } = require('node:crypto');"
        "const chunks = [];"
        "process.stdin.on('data', (c) => chunks.push(c));"
        "process.stdin.on('end', () => {"
        "  const inp = JSON.parse(Buffer.concat(chunks).toString('utf8'));"
        "  const key = createPrivateKey({ key: inp.jwk, format: 'jwk' });"
        "  const sig = sign('sha256', Buffer.from(inp.msg_hex, 'hex'), { key, dsaEncoding: 'ieee-p1363' });"
        "  process.stdout.write(sig.toString('hex'));"
        "});"
    )
    payload = json.dumps({"jwk": priv_jwk, "msg_hex": message_bytes.hex()})
    res = subprocess.run([node_bin, "-e", js], input=payload, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Node ES256 sign failed: {res.stderr}")
    sig = bytes.fromhex(res.stdout.strip())
    if len(sig) != 64:
        raise RuntimeError(f"Expected 64-byte IEEE-P1363 ES256 signature, got {len(sig)}")
    return sig


def mldsa65_wasm_batch(requests: list[dict], *, wasm_path: Path = DEFAULT_MLDSA_WASM, bridge_js: Path = DEFAULT_BRIDGE_JS) -> list[dict]:
    if not requests:
        return []
    if not wasm_path.exists() or not bridge_js.exists():
        raise FileNotFoundError(f"Missing ML-DSA-65 WASM assets: {wasm_path}, {bridge_js}")
    node_bin = find_node_bin()
    stdin_lines = "\n".join(json.dumps(r) for r in requests) + "\n"
    res = subprocess.run(
        [node_bin, str(bridge_js), "--wasm", str(wasm_path)],
        input=stdin_lines,
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ML-DSA-65 WASM bridge failed: {res.stderr}")
    out_lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    if len(out_lines) != len(requests):
        raise RuntimeError(f"ML-DSA-65 WASM bridge count mismatch: expected {len(requests)}, got {len(out_lines)}")
    return [json_loads_strict(line) for line in out_lines]


def sign_mldsa65_wasm(sk: bytes, msg: bytes, ctx: bytes, *, wasm_path: Path = DEFAULT_MLDSA_WASM) -> bytes:
    if len(sk) != 4032:
        raise ValueError(f"Invalid ML-DSA-65 secret key length: {len(sk)}")
    if len(ctx) > 255:
        raise ValueError(f"Context too long ({len(ctx)} > 255)")
    rnd = secrets.token_bytes(32)
    res = mldsa65_wasm_batch(
        [{"op": "sign", "sk": sk.hex(), "rnd": rnd.hex(), "msg": msg.hex(), "ctx": ctx.hex()}],
        wasm_path=wasm_path,
    )[0]
    if res.get("rc") != 0 or not res.get("zeroized"):
        raise RuntimeError(f"ML-DSA-65 WASM sign failed: rc={res.get('rc')}, zeroized={res.get('zeroized')}")
    sig = bytes.fromhex(res["sig"])
    if len(sig) != 3309:
        raise RuntimeError(f"Invalid ML-DSA-65 signature length produced: {len(sig)}")
    return sig


def openssl_mldsa65_available() -> bool:
    if os.name != "posix":
        return False
    try:
        lib = ctypes.CDLL("libcrypto.so.3")
        return hasattr(lib, "EVP_PKEY_new_raw_public_key_ex") and hasattr(lib, "EVP_DigestVerify")
    except OSError:
        return False


def openssl_verify_mldsa65(pk: bytes, sig: bytes, msg: bytes, ctx: bytes) -> bool | None:
    if len(pk) != 1952 or len(sig) != 3309:
        return False
    if os.name != "posix":
        return None
    try:
        lib = ctypes.CDLL("libcrypto.so.3")
    except OSError:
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


def _zeroize_bytearray(buf: bytearray) -> None:
    for i in range(len(buf)):
        buf[i] = 0


def _derive_kdf_stream_xor(key32: bytes, nonce16: bytes, pt: bytes) -> bytes:
    out = bytearray(len(pt))
    blk = 0
    pos = 0
    while pos < len(pt):
        ks = hashlib.sha3_256(key32 + nonce16 + struct.pack(">I", blk)).digest()
        take = min(32, len(pt) - pos)
        for i in range(take):
            out[pos + i] = pt[pos + i] ^ ks[i]
        pos += take
        blk += 1
    return bytes(out)


def _backup_aad(schema: str, kdf: str, kdf_params: dict, cipher: str) -> bytes:
    return canonical_bytes({
        "schema": schema,
        "kdf": kdf,
        "kdf_params": kdf_params,
        "cipher": cipher,
    })


def encrypt_secret_blob(secret_bytes: bytes, passphrase: str) -> dict:
    if not passphrase:
        raise ValueError("Passphrase cannot be empty")
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    kdf_params = {"n": 32768, "r": 8, "p": 1}
    km = bytearray(hashlib.scrypt(
        passphrase.encode("utf-8"), salt=salt,
        n=kdf_params["n"], r=kdf_params["r"], p=kdf_params["p"],
        maxmem=64 * 1024 * 1024, dklen=64,
    ))
    enc_k = bytearray(km[:32])
    mac_k = bytearray(km[32:])
    try:
        ct = _derive_kdf_stream_xor(bytes(enc_k), nonce, secret_bytes)
        aad = _backup_aad(_BACKUP_SCHEMA, _BACKUP_KDF, kdf_params, _BACKUP_CIPHER)
        tag = hmac.new(bytes(mac_k), aad + salt + nonce + ct, hashlib.sha256).hexdigest()
        return {
            "schema": _BACKUP_SCHEMA,
            "kdf": _BACKUP_KDF,
            "kdf_params": kdf_params,
            "cipher": _BACKUP_CIPHER,
            "salt_hex": salt.hex(),
            "nonce_hex": nonce.hex(),
            "ciphertext_hex": ct.hex(),
            "hmac_sha256": tag,
        }
    finally:
        _zeroize_bytearray(km)
        _zeroize_bytearray(enc_k)
        _zeroize_bytearray(mac_k)


def decrypt_secret_blob(backup: dict, passphrase: str) -> bytes:
    if not isinstance(backup, dict) or backup.get("schema") != _BACKUP_SCHEMA:
        raise RuntimeError(f"Invalid or downgraded backup schema: {backup.get('schema') if isinstance(backup, dict) else None}")
    if backup.get("kdf") != _BACKUP_KDF or backup.get("cipher") != _BACKUP_CIPHER:
        raise RuntimeError("Invalid backup KDF or cipher")
    kdf_params = backup.get("kdf_params")
    if not isinstance(kdf_params, dict):
        raise RuntimeError("Missing backup kdf_params")
    n = int(kdf_params.get("n", 0))
    r = int(kdf_params.get("r", 0))
    p = int(kdf_params.get("p", 0))
    if n < 32768 or r < 8 or p < 1:
        raise RuntimeError("Weak backup KDF parameters rejected")
    salt = bytes.fromhex(backup["salt_hex"])
    nonce = bytes.fromhex(backup["nonce_hex"])
    ct = bytes.fromhex(backup["ciphertext_hex"])
    if len(salt) != 16 or len(nonce) != 16:
        raise RuntimeError("Invalid backup salt or nonce length")
    km = bytearray(hashlib.scrypt(
        passphrase.encode("utf-8"), salt=salt,
        n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=64,
    ))
    enc_k = bytearray(km[:32])
    mac_k = bytearray(km[32:])
    try:
        aad = _backup_aad(_BACKUP_SCHEMA, _BACKUP_KDF, kdf_params, _BACKUP_CIPHER)
        expected_tag = hmac.new(bytes(mac_k), aad + salt + nonce + ct, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_tag, str(backup.get("hmac_sha256", ""))):
            raise RuntimeError("Backup HMAC verification failed")
        return _derive_kdf_stream_xor(bytes(enc_k), nonce, ct)
    finally:
        _zeroize_bytearray(km)
        _zeroize_bytearray(enc_k)
        _zeroize_bytearray(mac_k)


def _signing_message_bytes(payload: dict, context: str) -> bytes:
    payload_sha = sha256_hex_bytes(canonical_bytes(payload))
    return canonical_bytes({"context": context, "payload_sha256": payload_sha})


def sign_hybrid_quorum(
    payload: dict,
    context: str,
    root_secret_bundles: list[dict],
    *,
    wasm_path: Path = DEFAULT_MLDSA_WASM,
) -> dict:
    """Sign payload under BOTH ES256 (P-256) and FIPS 204 ML-DSA-65 (ZCC-WASM) for each participating root."""
    if not isinstance(payload, dict):
        raise ValueError("Payload must be a JSON object")
    if len(root_secret_bundles) < 2:
        raise ValueError("At least 2 distinct root signers required")
    canon = canonical_bytes(payload)
    payload_sha = sha256_hex_bytes(canon)
    msg_bytes = canonical_bytes({"context": context, "payload_sha256": payload_sha})
    ctx_bytes = context.encode("utf-8")

    signatures = []
    seen_roots: set[str] = set()
    for root in root_secret_bundles:
        rid = str(root["root_id"])
        if rid in seen_roots:
            raise ValueError(f"Duplicate root signer in signing request: {rid}")
        seen_roots.add(rid)
        es_priv = root["es256_private_jwk"]
        es_pub = root["es256_public_jwk"]
        es_kid = compute_es256_key_id(es_pub)
        es_sig = sign_es256_jwk(es_priv, msg_bytes)

        mldsa_sk = bytes.fromhex(root["mldsa65_sk_hex"])
        mldsa_pk = bytes.fromhex(root["mldsa65_pk_hex"])
        mldsa_sig = sign_mldsa65_wasm(mldsa_sk, msg_bytes, ctx_bytes, wasm_path=wasm_path)
        signatures.append({
            "root_id": rid,
            "es256_key_id": es_kid,
            "mldsa65_pk_sha256": sha256_hex_bytes(mldsa_pk),
            "es256_sig_b64u": _b64u_encode(es_sig),
            "mldsa65_sig_hex": mldsa_sig.hex(),
        })

    return {
        "schema": HYBRID_ENVELOPE_SCHEMA,
        "algorithm": HYBRID_ALGORITHM,
        "hybrid_policy": "REQUIRE_BOTH_ES256_AND_MLDSA65",
        "context": context,
        "payload_sha256": payload_sha,
        "quorum_required": 2,
        "signed_at_utc": fmt_utc(datetime.now(timezone.utc)),
        "payload": payload,
        "signatures": signatures,
    }


def verify_hybrid_quorum(
    envelope: dict,
    external_anchor: dict,
    expected_context: str,
    *,
    wasm_path: Path = DEFAULT_MLDSA_WASM,
    cross_check_openssl: bool = True,
) -> dict:
    """Fail-closed 2-of-3 hybrid signature verification anchored strictly to an external root anchor."""
    errors: list[str] = []
    if not isinstance(external_anchor, dict) or external_anchor.get("schema") != EXTERNAL_ANCHOR_SCHEMA:
        return {"valid": False, "errors": ["Missing or invalid external trust anchor (self-authentication prohibited)"]}
    if external_anchor.get("hybrid_policy") != "REQUIRE_BOTH_ES256_AND_MLDSA65":
        return {"valid": False, "errors": ["External anchor must enforce REQUIRE_BOTH_ES256_AND_MLDSA65"]}

    if not isinstance(envelope, dict):
        return {"valid": False, "errors": ["Envelope must be a JSON object"]}
    if envelope.get("schema") != HYBRID_ENVELOPE_SCHEMA:
        errors.append(f"Unexpected envelope schema: {envelope.get('schema')}")
    if envelope.get("algorithm") != HYBRID_ALGORITHM:
        errors.append(f"Algorithm confusion rejected: {envelope.get('algorithm')}")
    if envelope.get("hybrid_policy") != "REQUIRE_BOTH_ES256_AND_MLDSA65":
        errors.append(f"Policy downgrade rejected: {envelope.get('hybrid_policy')}")
    if envelope.get("context") != expected_context:
        errors.append(f"Context mismatch: expected {expected_context}, got {envelope.get('context')}")

    payload = envelope.get("payload")
    if not isinstance(payload, dict):
        errors.append("Missing envelope payload object")
        return {"valid": False, "errors": errors}

    computed_sha = sha256_hex_bytes(canonical_bytes(payload))
    if envelope.get("payload_sha256") != computed_sha:
        errors.append("payload_sha256 mismatch")

    quorum_threshold = int(external_anchor.get("quorum_threshold", 2))
    if quorum_threshold < 2:
        errors.append(f"Invalid external anchor quorum_threshold: {quorum_threshold}")

    roots_map = external_anchor.get("roots")
    if not isinstance(roots_map, dict) or len(roots_map) < quorum_threshold:
        errors.append("External anchor missing root entries")
        return {"valid": False, "errors": errors}

    sigs = envelope.get("signatures")
    if not isinstance(sigs, list) or len(sigs) == 0:
        errors.append("Missing signatures list")
        return {"valid": False, "errors": errors}

    msg_bytes = canonical_bytes({"context": expected_context, "payload_sha256": computed_sha})
    ctx_bytes = expected_context.encode("utf-8")

    wasm_requests = []
    candidate_entries = []
    seen_roots: set[str] = set()

    for idx, entry in enumerate(sigs):
        if not isinstance(entry, dict):
            errors.append(f"Signature entry {idx} not an object")
            continue
        rid = entry.get("root_id")
        if not isinstance(rid, str) or rid not in roots_map:
            errors.append(f"Unknown or untrusted root_id: {rid}")
            continue
        if rid in seen_roots:
            errors.append(f"Duplicate root_id in quorum signatures: {rid}")
            continue
        seen_roots.add(rid)

        root_rec = roots_map[rid]
        if not isinstance(root_rec, dict) or root_rec.get("status") != "ACTIVE":
            errors.append(f"Root {rid} is not ACTIVE (status={root_rec.get('status') if isinstance(root_rec, dict) else None})")
            continue

        # 1. ES256 P-256 verification (mandatory classical check)
        es_pub = root_rec.get("es256_public_jwk")
        if not isinstance(es_pub, dict) or compute_es256_key_id(es_pub) != entry.get("es256_key_id"):
            errors.append(f"Root {rid} ES256 key_id mismatch")
            continue
        es_sig_b64u = entry.get("es256_sig_b64u")
        if not isinstance(es_sig_b64u, str) or not es_sig_b64u:
            errors.append(f"Root {rid} missing ES256 signature")
            continue
        try:
            es_sig_bytes = _b64u_decode(es_sig_b64u)
        except Exception as exc:
            errors.append(f"Root {rid} malformed ES256 base64url signature: {exc}")
            continue
        if not verify_es256_jwk_signature(es_pub, msg_bytes, es_sig_bytes):
            errors.append(f"Root {rid} ES256 signature invalid")
            continue

        # 2. ML-DSA-65 format checks before batch WASM invocation
        pk_hex = str(root_rec.get("mldsa65_pk_hex", ""))
        sig_hex = entry.get("mldsa65_sig_hex")
        if not isinstance(sig_hex, str) or len(sig_hex) != 3309 * 2:
            errors.append(f"Root {rid} malformed ML-DSA-65 signature length")
            continue
        try:
            pk_bytes = bytes.fromhex(pk_hex)
            sig_bytes = bytes.fromhex(sig_hex)
        except ValueError:
            errors.append(f"Root {rid} non-hex ML-DSA-65 key or signature")
            continue
        if len(pk_bytes) != 1952:
            errors.append(f"Root {rid} invalid ML-DSA-65 public key length: {len(pk_bytes)}")
            continue
        if sha256_hex_bytes(pk_bytes) != entry.get("mldsa65_pk_sha256"):
            errors.append(f"Root {rid} mldsa65_pk_sha256 mismatch")
            continue

        wasm_requests.append({
            "op": "verify",
            "pk": pk_hex,
            "sig": sig_hex,
            "msg": msg_bytes.hex(),
            "ctx": ctx_bytes.hex(),
        })
        candidate_entries.append((rid, pk_bytes, sig_bytes))

    verified_roots: list[str] = []
    if wasm_requests:
        wasm_results = mldsa65_wasm_batch(wasm_requests, wasm_path=wasm_path)
        for (rid, pk_bytes, sig_bytes), wres in zip(candidate_entries, wasm_results):
            if not wres.get("valid"):
                errors.append(f"Root {rid} ML-DSA-65 ZCC-WASM signature invalid")
                continue
            if cross_check_openssl and openssl_mldsa65_available():
                ores = openssl_verify_mldsa65(pk_bytes, sig_bytes, msg_bytes, ctx_bytes)
                if ores is False:
                    errors.append(f"Root {rid} ML-DSA-65 OpenSSL cross-check failed")
                    continue
            verified_roots.append(rid)

    if len(verified_roots) < quorum_threshold:
        errors.append(f"Insufficient valid hybrid quorum signatures: {len(verified_roots)} < {quorum_threshold}")

    return {
        "valid": len(errors) == 0 and len(verified_roots) >= quorum_threshold,
        "verified_roots": verified_roots,
        "quorum_required": quorum_threshold,
        "payload_sha256": computed_sha,
        "anchor_sha256": sha256_hex_bytes(canonical_bytes(external_anchor)),
        "openssl_crosscheck": bool(cross_check_openssl and openssl_mldsa65_available()),
        "errors": errors,
    }


def _cmd_verify_args(args) -> int:
    anchor = json_loads_strict(Path(args.anchor).read_text(encoding="utf-8"))
    if args.expected_anchor_sha256:
        actual = sha256_hex_bytes(canonical_bytes(anchor))
        if actual != args.expected_anchor_sha256.lower():
            print(json.dumps({"valid": False, "errors": [f"Anchor hash mismatch: {actual} != {args.expected_anchor_sha256}"]}, indent=2))
            return 1
    env_doc = json_loads_strict(Path(args.envelope).read_text(encoding="utf-8"))
    res = verify_hybrid_quorum(env_doc, anchor, args.context)
    print(json.dumps(res, indent=2))
    return 0 if res["valid"] else 1


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(description="KLEIDOKRATOR v5.1.0 Hybrid 2-of-3 Verifier CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)
    vp = sub.add_parser("verify", help="Verify a signed hybrid envelope against an external anchor")
    vp.add_argument("--envelope", required=True)
    vp.add_argument("--anchor", required=True)
    vp.add_argument("--context", required=True)
    vp.add_argument("--expected-anchor-sha256", default="")
    args = ap.parse_args()
    if args.cmd == "verify":
        return _cmd_verify_args(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
