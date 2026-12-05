#!/usr/bin/env python3
"""ZKAEDI AETHER v6.0.0 ("AUTOKRATOR OMEGA") — KLEIDOKRATOR II & DIADOCHOS III.

Provides:
- Pure ES256 P-256 + ZCC-WASM FIPS 204 ML-DSA-65 cryptographic primitives
- Exhaustive 64-case hybrid quorum predicate verification (authorize_hybrid_votes)
- Domain-separated typed envelopes (7 explicit message types)
- Split-share custody ceremony tooling (prepare-payload, sign-share, assemble-quorum, verify-quorum)
- DIADOCHOS III dual-quorum succession (Q_old >= 2 and Q_new >= 2 and v_new == v_old + 1)

ZERO Python assert statements.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import hashlib
import hmac
import itertools
import json
import os
import secrets
import shutil
import struct
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BRIDGE_JS = ROOT / "tools" / "crypto" / "mldsa65_wasm_bridge.mjs"
DEFAULT_MLDSA_WASM = ROOT / "tools" / "crypto" / "zcc_mldsa65_edge_suite_zcc.wasm"
REL_V60 = ROOT / "releases" / "aether-v6.0-autokrator"

ENVELOPE_SCHEMA_V6 = "ZKAEDI_KLEIDOKRATOR_V6_HYBRID_ENVELOPE"
SUCCESSION_SCHEMA_V6 = "ZKAEDI_DIADOCHOS_V6_DUAL_QUORUM_SUCCESSION"
ANCHOR_SCHEMA_V6 = "ZKAEDI_AETHER_V6_EXTERNAL_ROOT_ANCHOR"
HYBRID_ALGORITHM = "HYBRID_2OF3_ES256_MLDSA65"
HYBRID_POLICY = "REQUIRE_BOTH_ES256_AND_MLDSA65"
PROTOCOL_VERSION = "6.0.0"

MESSAGE_TYPE_CONTEXTS = {
    "release": "ZKAEDI-AETHER-V6-RELEASE",
    "delegation": "ZKAEDI-AETHER-V6-DELEGATION",
    "revocation": "ZKAEDI-AETHER-V6-REVOCATION",
    "succession": "ZKAEDI-AETHER-V6-SUCCESSION",
    "receipt": "ZKAEDI-AETHER-V6-RECEIPT",
    "cartridge": "ZKAEDI-AETHER-V6-CARTRIDGE",
    "build_manifest": "ZKAEDI-AETHER-V6-BUILD-MANIFEST",
}

_BACKUP_SCHEMA = "ZKAEDI_KLEIDOKRATOR_BACKUP_V2"
_BACKUP_KDF = "SCRYPT-N32768-R8-P1"
_BACKUP_CIPHER = "SHA3-256-CTR-HMAC-SHA256-AAD"

_P256_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_P256_A = _P256_P - 3
_P256_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
_P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_P256_GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
_P256_GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5


@dataclass(frozen=True)
class HybridVote:
    root_id: str
    es256: bool
    mldsa65: bool


def fail_if(cond: bool, msg: str) -> None:
    if cond:
        raise RuntimeError(f"KLEIDOKRATOR_II_FAIL: {msg}")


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


def fmt_utc(dt: datetime | None = None) -> str:
    d = dt or datetime.now(timezone.utc)
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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
    for fallback in (
        "/home/ZKAEDI/.local/bin/node",
        "/usr/local/bin/node",
        "/usr/bin/node",
        r"C:\Program Files\nodejs\node.exe",
    ):
        if Path(fallback).exists():
            return fallback
    raise RuntimeError("Node.js binary not found")


def _ec_point_double(pt):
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


def _ec_point_add(p1, p2):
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
        return _ec_point_double(p1) if r == 0 else None
    hsq = (h * h) % _P256_P
    hcu = (h * hsq) % _P256_P
    x3 = (r * r - hcu - 2 * u1 * hsq) % _P256_P
    y3 = (r * (u1 * hsq - x3) - s1 * hcu) % _P256_P
    z3 = (h * z1 * z2) % _P256_P
    return (x3, y3, z3)


def _ec_scalar_mul(k: int, pt):
    res, cur = None, (pt[0], pt[1], 1)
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
        if pt is None or pt[2] == 0:
            return False
        zinv2 = pow((pt[2] * pt[2]) % _P256_P, _P256_P - 2, _P256_P)
        return (((pt[0] * zinv2) % _P256_P) % _P256_N) == r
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
    fail_if(res.returncode != 0, f"ES256 keygen failed: {res.stderr}")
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
    res = subprocess.run([node_bin, "-e", js], input=json.dumps({"jwk": priv_jwk, "msg_hex": message_bytes.hex()}), capture_output=True, text=True)
    fail_if(res.returncode != 0, f"ES256 sign failed: {res.stderr}")
    sig = bytes.fromhex(res.stdout.strip())
    fail_if(len(sig) != 64, f"Expected 64-byte ES256 signature, got {len(sig)}")
    return sig


def mldsa65_wasm_batch(requests: list[dict], *, wasm_path: Path = DEFAULT_MLDSA_WASM, bridge_js: Path = DEFAULT_BRIDGE_JS) -> list[dict]:
    if not requests:
        return []
    fail_if(not wasm_path.exists() or not bridge_js.exists(), "Missing ML-DSA-65 WASM or bridge")
    node_bin = find_node_bin()
    stdin_lines = "\n".join(json.dumps(r) for r in requests) + "\n"
    res = subprocess.run([node_bin, str(bridge_js), "--wasm", str(wasm_path)], input=stdin_lines, capture_output=True, text=True)
    fail_if(res.returncode != 0, f"ML-DSA-65 WASM bridge failed: {res.stderr}")
    lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
    fail_if(len(lines) != len(requests), f"WASM bridge response count mismatch: {len(lines)} != {len(requests)}")
    return [json_loads_strict(ln) for ln in lines]


def keygen_mldsa65_wasm(*, wasm_path: Path = DEFAULT_MLDSA_WASM) -> tuple[bytes, bytes]:
    """Pure-Python FIPS 204 ML-DSA-65 KeyGen_internal verified bit-identical to OpenSSL 3.5/Node."""
    del wasm_path
    mldsa_q = 8380417
    mldsa_qinv = 58728449
    mldsa_n = 256
    mldsa_k = 6
    mldsa_l = 5
    mldsa_d = 13
    zetas = (
               0,    25847, -2608894,  -518909,   237124,  -777960,  -876248,   466468,
         1826347,  2353451,  -359251, -2091905,  3119733, -2884855,  3111497,  2680103,
         2725464,  1024112, -1079900,  3585928,  -549488, -1119584,  2619752, -2108549,
        -2118186, -3859737, -1399561, -3277672,  1757237,   -19422,  4010497,   280005,
         2706023,    95776,  3077325,  3530437, -1661693, -3592148, -2537516,  3915439,
        -3861115, -3043716,  3574422, -2867647,  3539968,  -300467,  2348700,  -539299,
        -1699267, -1643818,  3505694, -3821735,  3507263, -2140649, -1600420,  3699596,
          811944,   531354,   954230,  3881043,  3900724, -2556880,  2071892, -2797779,
        -3930395, -1528703, -3677745, -3041255, -1452451,  3475950,  2176455, -1585221,
        -1257611,  1939314, -4083598, -1000202, -3190144, -3157330, -3632928,   126922,
         3412210,  -983419,  2147896,  2715295, -2967645, -3693493,  -411027, -2477047,
         -671102, -1228525,   -22981, -1308169,  -381987,  1349076,  1852771, -1430430,
        -3343383,   264944,   508951,  3097992,    44288, -1100098,   904516,  3958618,
        -3724342,    -8578,  1653064, -3249728,  2389356,  -210977,   759969, -1316856,
          189548, -3553272,  3159746, -1851402, -2409325,  -177440,  1315589,  1341330,
         1285669, -1584928,  -812732, -1439742, -3019102, -3881060, -3628969,  3839961,
         2091667,  3407706,  2316500,  3817976, -3342478,  2244091, -2446433, -3562462,
          266997,  2434439, -1235728,  3513181, -3520352, -3759364, -1197226, -3193378,
          900702,  1859098,   909542,   819034,   495491, -1613174,   -43260,  -522500,
         -655327, -3122442,  2031748,  3207046, -3556995,  -525098,  -768622, -3595838,
          342297,   286988, -2437823,  4108315,  3437287, -3342277,  1735879,   203044,
         2842341,  2691481, -2590150,  1265009,  4055324,  1247620,  2486353,  1595974,
        -3767016,  1250494,  2635921, -3548272, -2994039,  1869119,  1903435, -1050970,
        -1333058,  1237275, -3318210, -1430225,  -451100,  1312455,  3306115, -1962642,
        -1279661,  1917081, -2546312, -1374803,  1500165,   777191,  2235880,  3406031,
         -542412, -2831860, -1671176, -1846953, -2584293, -3724270,   594136, -3776993,
        -2013608,  2432395,  2454455,  -164721,  1957272,  3369112,   185531, -1207385,
        -3183426,   162844,  1616392,  3014001,   810149,  1652634, -3694233, -1799107,
        -3038916,  3523897,  3866901,   269760,  2213111,  -975884,  1717735,   472078,
         -426683,  1723600, -1803090,  1910376, -1667432, -1104333,  -260646, -3833893,
        -2939036, -2235985,  -420899, -2286327,   183443,  -976891,  1612842, -3545687,
         -554416,  3919660,   -48306, -1362209,  3937738,  1400424,  -846154,  1976782,
    )

    def _s32(x: int) -> int:
        x &= 0xFFFFFFFF
        return x - 0x100000000 if x & 0x80000000 else x

    def _mont(a: int) -> int:
        t = _s32((a & 0xFFFFFFFF) * mldsa_qinv)
        return (a - t * mldsa_q) >> 32

    def _ntt(p: list[int]) -> list[int]:
        a = list(p)
        k = 0
        ln = 128
        while ln > 0:
            start = 0
            while start < mldsa_n:
                k += 1
                z = zetas[k]
                for j in range(start, start + ln):
                    t = _mont(z * a[j + ln])
                    a[j + ln] = a[j] - t
                    a[j] = a[j] + t
                start += ln << 1
            ln >>= 1
        return a

    def _invntt_tomont(p: list[int]) -> list[int]:
        a = list(p)
        k = 256
        ln = 1
        while ln < mldsa_n:
            start = 0
            while start < mldsa_n:
                k -= 1
                z = -zetas[k]
                for j in range(start, start + ln):
                    t = a[j]
                    a[j] = t + a[j + ln]
                    a[j + ln] = _mont(z * (t - a[j + ln]))
                start += ln << 1
            ln <<= 1
        for j in range(mldsa_n):
            a[j] = _mont(41978 * a[j])
        return a

    def _rej_uniform(rho: bytes, row: int, col: int) -> list[int]:
        buf = hashlib.shake_128(rho + bytes([col, row])).digest(840)
        pos, out = 0, []
        while len(out) < mldsa_n:
            if pos + 3 > len(buf):
                buf = hashlib.shake_128(rho + bytes([col, row])).digest(len(buf) + 840)
            v = (buf[pos] | (buf[pos + 1] << 8) | (buf[pos + 2] << 16)) & 0x7FFFFF
            pos += 3
            if v < mldsa_q:
                out.append(v)
        return out

    def _rej_eta4(rhoprime: bytes, nonce: int) -> list[int]:
        buf = hashlib.shake_256(rhoprime + bytes([nonce & 0xFF, nonce >> 8])).digest(544)
        out, pos = [], 0
        while len(out) < mldsa_n:
            b = buf[pos]
            pos += 1
            t0, t1 = b & 0x0F, b >> 4
            if t0 < 9:
                out.append(4 - t0)
            if t1 < 9 and len(out) < mldsa_n:
                out.append(4 - t1)
        return out

    seed32 = secrets.token_bytes(32)
    exp = hashlib.shake_256(seed32 + bytes([mldsa_k, mldsa_l])).digest(128)
    rho, rhoprime, key = exp[:32], exp[32:96], exp[96:128]
    s1 = [_rej_eta4(rhoprime, i) for i in range(mldsa_l)]
    s2 = [_rej_eta4(rhoprime, mldsa_l + i) for i in range(mldsa_k)]
    s1hat = [_ntt(p) for p in s1]
    t1_bytes = bytearray()
    t0_bytes = bytearray()
    half_d = 1 << (mldsa_d - 1)
    mask_d = 1 << mldsa_d
    for i in range(mldsa_k):
        acc = [0] * mldsa_n
        for j in range(mldsa_l):
            aij = _rej_uniform(rho, i, j)
            for idx in range(mldsa_n):
                acc[idx] += _mont(aij[idx] * s1hat[j][idx])
        ti = _invntt_tomont(acc)
        t1p, t0p = [], []
        for idx in range(mldsa_n):
            val = ti[idx] + s2[i][idx]
            val = val - ((val + (1 << 22)) >> 23) * mldsa_q
            if val < 0:
                val += mldsa_q
            rp = val % mldsa_q
            r0 = rp % mask_d
            if r0 > half_d:
                r0 -= mask_d
            t1p.append((rp - r0) >> mldsa_d)
            t0p.append(r0)
        b1 = bytearray(320)
        for q in range(mldsa_n // 4):
            b1[5 * q + 0] = t1p[4 * q + 0] & 0xFF
            b1[5 * q + 1] = ((t1p[4 * q + 0] >> 8) | (t1p[4 * q + 1] << 2)) & 0xFF
            b1[5 * q + 2] = ((t1p[4 * q + 1] >> 6) | (t1p[4 * q + 2] << 4)) & 0xFF
            b1[5 * q + 3] = ((t1p[4 * q + 2] >> 4) | (t1p[4 * q + 3] << 6)) & 0xFF
            b1[5 * q + 4] = (t1p[4 * q + 3] >> 2) & 0xFF
        t1_bytes.extend(b1)
        b0 = bytearray(416)
        for q in range(mldsa_n // 8):
            packed_v = 0
            for m in range(8):
                packed_v |= ((half_d - t0p[8 * q + m]) & 0x1FFF) << (13 * m)
            for b in range(13):
                b0[13 * q + b] = (packed_v >> (8 * b)) & 0xFF
        t0_bytes.extend(b0)

    def _pack_eta4(poly: list[int]) -> bytes:
        out = bytearray(128)
        for q in range(mldsa_n // 2):
            out[q] = (4 - poly[2 * q]) | ((4 - poly[2 * q + 1]) << 4)
        return bytes(out)

    pk = rho + bytes(t1_bytes)
    tr = hashlib.shake_256(pk).digest(64)
    sk = rho + key + tr + b"".join(_pack_eta4(p) for p in s1) + b"".join(_pack_eta4(p) for p in s2) + bytes(t0_bytes)
    fail_if(len(pk) != 1952 or len(sk) != 4032, "Unexpected ML-DSA-65 keygen lengths")
    return pk, sk


def sign_mldsa65_wasm(sk: bytes, msg: bytes, ctx: bytes, *, wasm_path: Path = DEFAULT_MLDSA_WASM) -> bytes:
    fail_if(len(sk) != 4032, f"Invalid ML-DSA-65 SK length: {len(sk)}")
    fail_if(len(ctx) > 255, "Context string > 255 bytes")
    rnd = secrets.token_bytes(32)
    res = mldsa65_wasm_batch([{"op": "sign", "sk": sk.hex(), "rnd": rnd.hex(), "msg": msg.hex(), "ctx": ctx.hex()}], wasm_path=wasm_path)[0]
    fail_if(res.get("rc") != 0 or not res.get("zeroized"), f"ML-DSA-65 sign failed: {res}")
    sig = bytes.fromhex(res["sig"])
    fail_if(len(sig) != 3309, f"Unexpected ML-DSA-65 sig length: {len(sig)}")
    return sig


def openssl_verify_mldsa65(pk: bytes, sig: bytes, msg: bytes, ctx: bytes) -> bool | None:
    if len(pk) != 1952 or len(sig) != 3309 or os.name != "posix":
        return None if os.name != "posix" else False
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


def _zeroize(buf: bytearray) -> None:
    for i in range(len(buf)):
        buf[i] = 0


def _kdf_xor(key32: bytes, nonce16: bytes, pt: bytes) -> bytes:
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


def encrypt_share_blob(secret_bytes: bytes, passphrase: str) -> dict:
    fail_if(not passphrase, "Passphrase cannot be empty")
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    kdf_params = {"n": 32768, "r": 8, "p": 1}
    km = bytearray(hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=32768, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=64))
    enc_k = bytearray(km[:32])
    mac_k = bytearray(km[32:])
    try:
        ct = _kdf_xor(bytes(enc_k), nonce, secret_bytes)
        aad = canonical_bytes({"schema": _BACKUP_SCHEMA, "kdf": _BACKUP_KDF, "kdf_params": kdf_params, "cipher": _BACKUP_CIPHER})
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
        _zeroize(km)
        _zeroize(enc_k)
        _zeroize(mac_k)


def decrypt_share_blob(blob: dict, passphrase: str) -> bytes:
    fail_if(not isinstance(blob, dict) or blob.get("schema") != _BACKUP_SCHEMA, "Invalid share backup schema")
    fail_if(blob.get("kdf") != _BACKUP_KDF or blob.get("cipher") != _BACKUP_CIPHER, "Invalid share KDF/cipher")
    kdf_params = blob.get("kdf_params") or {}
    salt = bytes.fromhex(blob["salt_hex"])
    nonce = bytes.fromhex(blob["nonce_hex"])
    ct = bytes.fromhex(blob["ciphertext_hex"])
    km = bytearray(hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=int(kdf_params["n"]), r=int(kdf_params["r"]), p=int(kdf_params["p"]), maxmem=64 * 1024 * 1024, dklen=64))
    enc_k = bytearray(km[:32])
    mac_k = bytearray(km[32:])
    try:
        aad = canonical_bytes({"schema": _BACKUP_SCHEMA, "kdf": _BACKUP_KDF, "kdf_params": kdf_params, "cipher": _BACKUP_CIPHER})
        exp_tag = hmac.new(bytes(mac_k), aad + salt + nonce + ct, hashlib.sha256).hexdigest()
        fail_if(not hmac.compare_digest(exp_tag, str(blob.get("hmac_sha256", ""))), "Share backup HMAC mismatch")
        return _kdf_xor(bytes(enc_k), nonce, ct)
    finally:
        _zeroize(km)
        _zeroize(enc_k)
        _zeroize(mac_k)


def authorize_hybrid_votes(votes: tuple[HybridVote, ...] | list[HybridVote], allowed_roots: frozenset[str], quorum: int = 2) -> bool:
    """Strict hybrid quorum predicate: Q(m) = sum_i 1[ES256(i,m) and MLDSA(i,m)] >= quorum."""
    if quorum < 2 or not allowed_roots:
        return False
    if len(votes) > len(allowed_roots):
        return False
    seen: set[str] = set()
    valid_hybrid = 0
    for v in votes:
        if not isinstance(v, HybridVote):
            return False
        if v.root_id not in allowed_roots:
            return False
        if v.root_id in seen:
            return False
        seen.add(v.root_id)
        if bool(v.es256) is True and bool(v.mldsa65) is True:
            valid_hybrid += 1
    return valid_hybrid >= quorum


def run_exhaustive_quorum_oracle() -> dict:
    """Exhaustively tests all 64 Boolean combinations of 3 roots x (es256, mldsa65) plus structural attacks."""
    allowed = frozenset({"root-01", "root-02", "root-03"})
    roots = ("root-01", "root-02", "root-03")
    authorized_count = 0
    rejected_count = 0
    for bits in itertools.product((False, True), repeat=6):
        votes = (
            HybridVote(roots[0], bits[0], bits[1]),
            HybridVote(roots[1], bits[2], bits[3]),
            HybridVote(roots[2], bits[4], bits[5]),
        )
        expected = sum(1 for a, b in ((bits[0], bits[1]), (bits[2], bits[3]), (bits[4], bits[5])) if a and b) >= 2
        actual = authorize_hybrid_votes(votes, allowed, 2)
        fail_if(actual != expected, f"Quorum oracle mismatch on bits={bits}: got {actual}, exp {expected}")
        if actual:
            authorized_count += 1
        else:
            rejected_count += 1
    fail_if(authorized_count != 10 or rejected_count != 54, f"Expected 10/54 split, got {authorized_count}/{rejected_count}")

    extra_controls = {
        "duplicate_signer_rejected": not authorize_hybrid_votes((HybridVote("root-01", True, True), HybridVote("root-01", True, True)), allowed, 2),
        "mixed_identity_cross_alg_rejected": not authorize_hybrid_votes((HybridVote("root-01", True, False), HybridVote("root-02", False, True)), allowed, 2),
        "unknown_signer_rejected": not authorize_hybrid_votes((HybridVote("root-01", True, True), HybridVote("rogue", True, True)), allowed, 2),
        "oversized_4_votes_rejected": not authorize_hybrid_votes((HybridVote("root-01", True, True), HybridVote("root-02", True, True), HybridVote("root-03", True, True), HybridVote("root-01", True, True)), allowed, 2),
    }
    fail_if(not all(extra_controls.values()), f"Extra quorum control failed: {extra_controls}")
    return {
        "total_combinations": 64,
        "authorized": authorized_count,
        "rejected": rejected_count,
        "extra_controls": extra_controls,
        "VERDICT": "PASS",
    }


def _typed_signing_message(payload: dict, message_type: str, authority_id: str, purpose: str) -> tuple[str, str, bytes]:
    fail_if(message_type not in MESSAGE_TYPE_CONTEXTS, f"Unknown message_type: {message_type}")
    context = MESSAGE_TYPE_CONTEXTS[message_type]
    payload_sha = sha256_hex_bytes(canonical_bytes(payload))
    msg = canonical_bytes({
        "protocol_version": PROTOCOL_VERSION,
        "message_type": message_type,
        "context": context,
        "authority_id": authority_id,
        "purpose": purpose,
        "payload_sha256": payload_sha,
    })
    return context, payload_sha, msg


def provision_split_custody_quorum(
    custody_root_dir: Path,
    passphrases: dict[str, str],
    *,
    trust_root_version: int = 1,
    authority_id: str = "zkaedi-aether-v6-qual-quorum",
    custody_mode: str = "QUALIFICATION_SPLIT_SHARES_NOT_PRODUCTION_ROOT",
    wasm_path: Path = DEFAULT_MLDSA_WASM,
) -> dict:
    """Provision 3 isolated encrypted root shares in separate directories and export public-only anchor."""
    custody_root_dir.mkdir(parents=True, exist_ok=True)
    roots_pub = {}
    share_paths = {}
    for idx, rid in enumerate(("root-01", "root-02", "root-03"), start=1):
        fail_if(rid not in passphrases or not passphrases[rid], f"Missing passphrase for {rid}")
        es = generate_es256_keypair_jwk()
        ml_pk, ml_sk = keygen_mldsa65_wasm(wasm_path=wasm_path)
        secret_bundle = {
            "root_id": rid,
            "es256_key_id": es["key_id"],
            "es256_private_jwk": es["private_jwk"],
            "es256_public_jwk": es["public_jwk"],
            "mldsa65_pk_hex": ml_pk.hex(),
            "mldsa65_sk_hex": ml_sk.hex(),
            "mldsa65_pk_sha256": sha256_hex_bytes(ml_pk),
        }
        sdir = custody_root_dir / f"share_{idx}_{rid}"
        sdir.mkdir(parents=True, exist_ok=True)
        spath = sdir / f"{rid}.enc.json"
        spath.write_text(json.dumps(encrypt_share_blob(canonical_bytes(secret_bundle), passphrases[rid]), indent=2) + "\n", encoding="utf-8")
        share_paths[rid] = str(spath)
        roots_pub[rid] = {
            "root_id": rid,
            "status": "ACTIVE",
            "es256_key_id": es["key_id"],
            "es256_public_jwk": es["public_jwk"],
            "mldsa65_pk_hex": ml_pk.hex(),
            "mldsa65_pk_sha256": sha256_hex_bytes(ml_pk),
        }

    anchor = {
        "schema": ANCHOR_SCHEMA_V6,
        "protocol_version": PROTOCOL_VERSION,
        "authority_id": authority_id,
        "custody_mode": custody_mode,
        "trust_root_version": trust_root_version,
        "hybrid_policy": HYBRID_POLICY,
        "quorum_threshold": 2,
        "created_at_utc": fmt_utc(),
        "roots": roots_pub,
    }
    return {
        "anchor": anchor,
        "anchor_canonical_sha256": sha256_hex_bytes(canonical_bytes(anchor)),
        "share_paths": share_paths,
    }


def prepare_payload_package(payload: dict, message_type: str, authority_id: str, purpose: str) -> dict:
    context, payload_sha, msg = _typed_signing_message(payload, message_type, authority_id, purpose)
    return {
        "schema": "ZKAEDI_KLEIDOKRATOR_V6_SIGNING_REQUEST",
        "protocol_version": PROTOCOL_VERSION,
        "message_type": message_type,
        "context": context,
        "authority_id": authority_id,
        "purpose": purpose,
        "payload_sha256": payload_sha,
        "signing_message_hex": msg.hex(),
        "payload": payload,
    }


def sign_split_share(signing_req: dict, encrypted_share_path: Path, passphrase: str, *, wasm_path: Path = DEFAULT_MLDSA_WASM) -> dict:
    blob = json_loads_strict(encrypted_share_path.read_text(encoding="utf-8"))
    root = json_loads_strict(decrypt_share_blob(blob, passphrase).decode("utf-8"))
    context = str(signing_req["context"])
    msg = bytes.fromhex(signing_req["signing_message_hex"])
    ctx_bytes = context.encode("utf-8")
    es_sig = sign_es256_jwk(root["es256_private_jwk"], msg)
    ml_sig = sign_mldsa65_wasm(bytes.fromhex(root["mldsa65_sk_hex"]), msg, ctx_bytes, wasm_path=wasm_path)
    return {
        "root_id": root["root_id"],
        "es256_key_id": root["es256_key_id"],
        "mldsa65_pk_sha256": root["mldsa65_pk_sha256"],
        "es256_sig_b64u": _b64u_encode(es_sig),
        "mldsa65_sig_hex": ml_sig.hex(),
    }


def assemble_hybrid_envelope(signing_req: dict, share_sigs: list[dict]) -> dict:
    fail_if(len(share_sigs) < 2, "At least 2 share signatures required to assemble quorum")
    return {
        "schema": ENVELOPE_SCHEMA_V6,
        "protocol_version": PROTOCOL_VERSION,
        "algorithm": HYBRID_ALGORITHM,
        "hybrid_policy": HYBRID_POLICY,
        "message_type": signing_req["message_type"],
        "context": signing_req["context"],
        "authority_id": signing_req["authority_id"],
        "purpose": signing_req["purpose"],
        "payload_sha256": signing_req["payload_sha256"],
        "quorum_required": 2,
        "signed_at_utc": fmt_utc(),
        "payload": signing_req["payload"],
        "signatures": share_sigs,
    }


def verify_hybrid_envelope(
    envelope: dict,
    external_anchor: dict,
    expected_message_type: str,
    *,
    expected_authority_id: str | None = None,
    wasm_path: Path = DEFAULT_MLDSA_WASM,
    cross_check_openssl: bool = True,
) -> dict:
    errors: list[str] = []
    if not isinstance(external_anchor, dict) or external_anchor.get("schema") != ANCHOR_SCHEMA_V6:
        return {"valid": False, "errors": ["Missing or invalid v6 external trust anchor"]}
    if external_anchor.get("hybrid_policy") != HYBRID_POLICY:
        return {"valid": False, "errors": ["External anchor must enforce REQUIRE_BOTH_ES256_AND_MLDSA65"]}
    if expected_message_type not in MESSAGE_TYPE_CONTEXTS:
        return {"valid": False, "errors": [f"Unknown expected_message_type: {expected_message_type}"]}
    if not isinstance(envelope, dict):
        return {"valid": False, "errors": ["Envelope must be an object"]}

    exp_ctx = MESSAGE_TYPE_CONTEXTS[expected_message_type]
    if envelope.get("schema") != ENVELOPE_SCHEMA_V6:
        errors.append(f"Unexpected schema: {envelope.get('schema')}")
    if envelope.get("protocol_version") != PROTOCOL_VERSION:
        errors.append(f"Protocol version mismatch: {envelope.get('protocol_version')}")
    if envelope.get("algorithm") != HYBRID_ALGORITHM:
        errors.append(f"Algorithm confusion rejected: {envelope.get('algorithm')}")
    if envelope.get("hybrid_policy") != HYBRID_POLICY:
        errors.append(f"Policy downgrade rejected: {envelope.get('hybrid_policy')}")
    if envelope.get("message_type") != expected_message_type or envelope.get("context") != exp_ctx:
        errors.append(f"Message type/context mismatch: {envelope.get('message_type')}/{envelope.get('context')}")

    auth_id = envelope.get("authority_id")
    if expected_authority_id is not None and auth_id != expected_authority_id:
        errors.append(f"Authority ID mismatch: {auth_id} != {expected_authority_id}")
    elif auth_id != external_anchor.get("authority_id"):
        errors.append(f"Envelope authority_id mismatch with anchor: {auth_id} != {external_anchor.get('authority_id')}")

    payload = envelope.get("payload")
    purpose = envelope.get("purpose")
    if not isinstance(payload, dict) or not isinstance(purpose, str) or not purpose:
        return {"valid": False, "errors": errors + ["Missing payload or purpose"]}

    _, payload_sha, msg_bytes = _typed_signing_message(payload, expected_message_type, str(auth_id), purpose)
    if envelope.get("payload_sha256") != payload_sha:
        errors.append("payload_sha256 mismatch")

    if errors:
        return {"valid": False, "errors": errors}

    roots_map = external_anchor.get("roots") or {}
    quorum = int(external_anchor.get("quorum_threshold", 2))
    sigs = envelope.get("signatures")
    if not isinstance(sigs, list) or len(sigs) < quorum or len(sigs) > len(roots_map):
        return {"valid": False, "errors": errors + ["Invalid signatures list length"]}

    ctx_bytes = exp_ctx.encode("utf-8")
    seen: set[str] = set()
    wasm_reqs = []
    candidates = []
    votes_by_root: dict[str, tuple[bool, bool]] = {}

    for entry in sigs:
        if not isinstance(entry, dict):
            errors.append("Non-object signature entry")
            continue
        rid = entry.get("root_id")
        if not isinstance(rid, str) or rid not in roots_map:
            errors.append(f"Unknown root_id: {rid}")
            continue
        if rid in seen:
            errors.append(f"Duplicate root_id: {rid}")
            continue
        seen.add(rid)
        rrec = roots_map[rid]
        if rrec.get("status") != "ACTIVE":
            errors.append(f"Root {rid} inactive")
            continue

        es_ok = False
        es_pub = rrec.get("es256_public_jwk")
        if isinstance(es_pub, dict) and compute_es256_key_id(es_pub) == entry.get("es256_key_id"):
            try:
                es_sig = _b64u_decode(str(entry.get("es256_sig_b64u", "")))
                es_ok = verify_es256_jwk_signature(es_pub, msg_bytes, es_sig)
            except Exception:
                es_ok = False
        if not es_ok:
            errors.append(f"Root {rid} ES256 invalid")
            votes_by_root[rid] = (False, False)
            continue

        pk_hex = str(rrec.get("mldsa65_pk_hex", ""))
        sig_hex = str(entry.get("mldsa65_sig_hex", ""))
        ml_fmt_ok = False
        try:
            pk_b = bytes.fromhex(pk_hex)
            sig_b = bytes.fromhex(sig_hex)
            ml_fmt_ok = (len(pk_b) == 1952 and len(sig_b) == 3309 and sha256_hex_bytes(pk_b) == entry.get("mldsa65_pk_sha256"))
        except ValueError:
            pk_b, sig_b = b"", b""
        if not ml_fmt_ok:
            errors.append(f"Root {rid} ML-DSA-65 format/key mismatch")
            votes_by_root[rid] = (es_ok, False)
            continue
        wasm_reqs.append({"op": "verify", "pk": pk_hex, "sig": sig_hex, "msg": msg_bytes.hex(), "ctx": ctx_bytes.hex()})
        candidates.append((rid, es_ok, pk_b, sig_b))

    if len(candidates) >= quorum:
        wres_list = mldsa65_wasm_batch(wasm_reqs, wasm_path=wasm_path)
        for (rid, es_ok, pk_b, sig_b), wres in zip(candidates, wres_list):
            ml_ok = bool(wres.get("valid"))
            if ml_ok and cross_check_openssl:
                ores = openssl_verify_mldsa65(pk_b, sig_b, msg_bytes, ctx_bytes)
                if ores is False:
                    ml_ok = False
            if not ml_ok:
                errors.append(f"Root {rid} ML-DSA-65 verification failed")
            votes_by_root[rid] = (es_ok, ml_ok)

    vote_objs = tuple(HybridVote(rid, pair[0], pair[1]) for rid, pair in votes_by_root.items())
    quorum_ok = authorize_hybrid_votes(vote_objs, frozenset(r for r, rec in roots_map.items() if rec.get("status") == "ACTIVE"), quorum)
    if not quorum_ok:
        errors.append("Hybrid quorum threshold not met")

    verified_roots = [v.root_id for v in vote_objs if v.es256 and v.mldsa65]
    return {
        "valid": len(errors) == 0 and quorum_ok,
        "verified_roots": verified_roots,
        "payload_sha256": payload_sha,
        "anchor_canonical_sha256": sha256_hex_bytes(canonical_bytes(external_anchor)),
        "errors": errors,
    }


def create_dual_quorum_succession(
    old_anchor: dict,
    new_anchor: dict,
    old_share_pass_pairs: list[tuple[Path, str]],
    new_share_pass_pairs: list[tuple[Path, str]],
    *,
    purpose: str = "root-quorum-rotation",
    wasm_path: Path = DEFAULT_MLDSA_WASM,
) -> dict:
    old_ver = int(old_anchor["trust_root_version"])
    new_ver = int(new_anchor["trust_root_version"])
    fail_if(new_ver != old_ver + 1, f"Succession requires v_new = v_old + 1 ({new_ver} != {old_ver + 1})")
    old_canon = sha256_hex_bytes(canonical_bytes(old_anchor))
    new_canon = sha256_hex_bytes(canonical_bytes(new_anchor))
    payload = {
        "schema": SUCCESSION_SCHEMA_V6,
        "protocol_version": PROTOCOL_VERSION,
        "previous_version": old_ver,
        "next_version": new_ver,
        "previous_anchor_canonical_sha256": old_canon,
        "next_anchor_canonical_sha256": new_canon,
        "next_anchor": new_anchor,
        "issued_at_utc": fmt_utc(),
    }
    req_old = prepare_payload_package(payload, "succession", old_anchor["authority_id"], purpose)
    req_new = prepare_payload_package(payload, "succession", new_anchor["authority_id"], purpose)
    sigs_old = [sign_split_share(req_old, sp, pw, wasm_path=wasm_path) for sp, pw in old_share_pass_pairs]
    sigs_new = [sign_split_share(req_new, sp, pw, wasm_path=wasm_path) for sp, pw in new_share_pass_pairs]
    return {
        "schema": SUCCESSION_SCHEMA_V6,
        "payload": payload,
        "old_quorum_envelope": assemble_hybrid_envelope(req_old, sigs_old),
        "new_quorum_envelope": assemble_hybrid_envelope(req_new, sigs_new),
    }


def verify_dual_quorum_succession(succession_doc: dict, current_trusted_anchor: dict, *, wasm_path: Path = DEFAULT_MLDSA_WASM) -> dict:
    errors: list[str] = []
    if not isinstance(succession_doc, dict) or succession_doc.get("schema") != SUCCESSION_SCHEMA_V6:
        return {"valid": False, "errors": ["Invalid succession document schema"]}
    payload = succession_doc.get("payload")
    if not isinstance(payload, dict):
        return {"valid": False, "errors": ["Missing succession payload"]}

    old_ver = int(current_trusted_anchor.get("trust_root_version", -1))
    p_old = payload.get("previous_version")
    p_new = payload.get("next_version")
    if p_old != old_ver or p_new != old_ver + 1:
        errors.append(f"Invalid version transition: expected {old_ver}->{old_ver + 1}, got {p_old}->{p_new}")

    cur_canon = sha256_hex_bytes(canonical_bytes(current_trusted_anchor))
    if payload.get("previous_anchor_canonical_sha256") != cur_canon:
        errors.append("previous_anchor_canonical_sha256 mismatch")

    next_anchor = payload.get("next_anchor")
    if not isinstance(next_anchor, dict) or next_anchor.get("trust_root_version") != p_new:
        return {"valid": False, "errors": errors + ["Invalid next_anchor"]}
    if payload.get("next_anchor_canonical_sha256") != sha256_hex_bytes(canonical_bytes(next_anchor)):
        errors.append("next_anchor_canonical_sha256 mismatch")

    old_env = succession_doc.get("old_quorum_envelope")
    new_env = succession_doc.get("new_quorum_envelope")
    if not isinstance(old_env, dict) or not isinstance(new_env, dict):
        return {"valid": False, "errors": errors + ["Missing old or new quorum envelope"]}
    if canonical_bytes(old_env.get("payload")) != canonical_bytes(payload) or canonical_bytes(new_env.get("payload")) != canonical_bytes(payload):
        errors.append("Succession envelope payload divergence")

    res_old = verify_hybrid_envelope(old_env, current_trusted_anchor, "succession", expected_authority_id=current_trusted_anchor.get("authority_id"), wasm_path=wasm_path)
    res_new = verify_hybrid_envelope(new_env, next_anchor, "succession", expected_authority_id=next_anchor.get("authority_id"), wasm_path=wasm_path)
    if not res_old["valid"]:
        errors.extend([f"old_quorum: {e}" for e in res_old["errors"]])
    if not res_new["valid"]:
        errors.extend([f"new_quorum: {e}" for e in res_new["errors"]])

    return {
        "valid": len(errors) == 0,
        "previous_version": p_old,
        "next_version": p_new,
        "old_verified_roots": res_old.get("verified_roots", []),
        "new_verified_roots": res_new.get("verified_roots", []),
        "errors": errors,
    }


def run_self_qualification(out_custody_report: Path, out_succession_report: Path) -> None:
    matrix = run_exhaustive_quorum_oracle()

    work = Path(tempfile.mkdtemp(prefix="aether_v6_kleidokrator_qual_"))
    try:
        pw1 = {f"root-0{i}": f"qual-v1-share-{i}-secret" for i in (1, 2, 3)}
        pw2 = {f"root-0{i}": f"qual-v2-share-{i}-secret" for i in (1, 2, 3)}
        pw3 = {f"root-0{i}": f"qual-v3-share-{i}-secret" for i in (1, 2, 3)}

        q1 = provision_split_custody_quorum(work / "v1_shares", pw1, trust_root_version=1, authority_id="zkaedi-v6-qual-v1")
        q2 = provision_split_custody_quorum(work / "v2_shares", pw2, trust_root_version=2, authority_id="zkaedi-v6-qual-v2")
        q3 = provision_split_custody_quorum(work / "v3_shares", pw3, trust_root_version=3, authority_id="zkaedi-v6-qual-v3")

        # Test split-share signing + 1-share failure
        rel_payload = {"artifact": "qualification_probe", "sha256": sha256_hex_str("v6-probe"), "version": "6.0.0"}
        req = prepare_payload_package(rel_payload, "release", "zkaedi-v6-qual-v1", "qualification-split-test")
        sig1 = sign_split_share(req, Path(q1["share_paths"]["root-01"]), pw1["root-01"])
        sig2 = sign_split_share(req, Path(q1["share_paths"]["root-02"]), pw1["root-02"])

        single_share_rejected = False
        try:
            assemble_hybrid_envelope(req, [sig1])
        except RuntimeError:
            single_share_rejected = True
        fail_if(not single_share_rejected, "1-share assembly unexpectedly succeeded")

        env_2of3 = assemble_hybrid_envelope(req, [sig1, sig2])
        ver_2of3 = verify_hybrid_envelope(env_2of3, q1["anchor"], "release")
        fail_if(not ver_2of3["valid"], f"Valid 2-of-3 split-share envelope failed: {ver_2of3}")

        # Negative control: transplant release envelope into cartridge context
        ver_transplant = verify_hybrid_envelope(env_2of3, q1["anchor"], "cartridge")
        fail_if(ver_transplant["valid"], "Cross-type context transplant succeeded!")

        # DIADOCHOS III dual-quorum succession v1 -> v2 -> v3
        succ_1_2 = create_dual_quorum_succession(
            q1["anchor"], q2["anchor"],
            [(Path(q1["share_paths"]["root-01"]), pw1["root-01"]), (Path(q1["share_paths"]["root-03"]), pw1["root-03"])],
            [(Path(q2["share_paths"]["root-01"]), pw2["root-01"]), (Path(q2["share_paths"]["root-02"]), pw2["root-02"])],
        )
        ver_1_2 = verify_dual_quorum_succession(succ_1_2, q1["anchor"])
        fail_if(not ver_1_2["valid"], f"v1->v2 succession failed: {ver_1_2}")

        succ_2_3 = create_dual_quorum_succession(
            q2["anchor"], q3["anchor"],
            [(Path(q2["share_paths"]["root-02"]), pw2["root-02"]), (Path(q2["share_paths"]["root-03"]), pw2["root-03"])],
            [(Path(q3["share_paths"]["root-01"]), pw3["root-01"]), (Path(q3["share_paths"]["root-03"]), pw3["root-03"])],
        )
        ver_2_3 = verify_dual_quorum_succession(succ_2_3, q2["anchor"])
        fail_if(not ver_2_3["valid"], f"v2->v3 succession failed: {ver_2_3}")

        # Negative control: self-authorizing succession (old envelope replaced by new root signatures)
        bad_self = json.loads(json.dumps(succ_1_2))
        bad_self["old_quorum_envelope"] = bad_self["new_quorum_envelope"]
        ver_bad_self = verify_dual_quorum_succession(bad_self, q1["anchor"])
        fail_if(ver_bad_self["valid"], "New root self-authorized without old quorum!")

        # Negative control: version skip v1 -> v3
        ver_skip = verify_dual_quorum_succession(succ_2_3, q1["anchor"])
        fail_if(ver_skip["valid"], "Version skip v1->v3 unexpectedly passed!")

        now_utc = fmt_utc()
        custody_rep = {
            "schema": "ZKAEDI_KLEIDOKRATOR_II_CUSTODY_REPORT_V1",
            "version": "6.0.0",
            "generated_at_utc": now_utc,
            "custody_scope": "ISOLATED_QUALIFICATION_SHARES_PRODUCTION_V51_UNTOUCHED",
            "physical_separation_status": "BLOCKED_EXTERNAL_HARDWARE",
            "exhaustive_64_quorum_matrix": matrix,
            "split_share_ceremony": {
                "single_share_assembly_rejected": single_share_rejected,
                "valid_2of3_verified": ver_2of3["valid"],
                "verified_roots": ver_2of3["verified_roots"],
                "context_transplant_rejected": not ver_transplant["valid"],
            },
            "VERDICT": "PASS",
        }
        succ_rep = {
            "schema": "ZKAEDI_DIADOCHOS_III_SUCCESSION_REPORT_V1",
            "version": "6.0.0",
            "generated_at_utc": now_utc,
            "transition_v1_to_v2": ver_1_2,
            "transition_v2_to_v3": ver_2_3,
            "negative_controls": {
                "new_root_self_authorize_rejected": not ver_bad_self["valid"],
                "version_skip_v1_to_v3_rejected": not ver_skip["valid"],
            },
            "VERDICT": "PASS",
        }
        out_custody_report.parent.mkdir(parents=True, exist_ok=True)
        out_custody_report.write_text(json.dumps(custody_rep, indent=2) + "\n", encoding="utf-8")
        out_succession_report.write_text(json.dumps(succ_rep, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"kleidokrator_ii": custody_rep, "diadochos_iii": succ_rep}, indent=2))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="KLEIDOKRATOR II & DIADOCHOS III Split-Custody & Dual-Quorum CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    qp = sub.add_parser("qualify", help="Run exhaustive 64-case quorum, split-share ceremony, and dual-quorum succession checks")
    qp.add_argument("--custody-out", type=Path, default=REL_V60 / "KLEIDOKRATOR_CUSTODY_REPORT.json")
    qp.add_argument("--succession-out", type=Path, default=REL_V60 / "DIADOCHOS_SUCCESSION_REPORT.json")

    pp = sub.add_parser("prepare-payload", help="Build a typed signing request")
    pp.add_argument("--payload", required=True, type=Path)
    pp.add_argument("--message-type", required=True, choices=sorted(MESSAGE_TYPE_CONTEXTS))
    pp.add_argument("--authority-id", required=True)
    pp.add_argument("--purpose", required=True)
    pp.add_argument("--out", required=True, type=Path)

    sp = sub.add_parser("sign-share", help="Sign a signing request with one offline split share")
    sp.add_argument("--request", required=True, type=Path)
    sp.add_argument("--share", required=True, type=Path)
    sp.add_argument("--passphrase-env", required=True)
    sp.add_argument("--out", required=True, type=Path)

    ap_asm = sub.add_parser("assemble-quorum", help="Assemble 2+ share signatures into a hybrid envelope")
    ap_asm.add_argument("--request", required=True, type=Path)
    ap_asm.add_argument("--sig", required=True, action="append", type=Path)
    ap_asm.add_argument("--out", required=True, type=Path)

    vp = sub.add_parser("verify-quorum", help="Verify a hybrid envelope against an external anchor")
    vp.add_argument("--envelope", required=True, type=Path)
    vp.add_argument("--anchor", required=True, type=Path)
    vp.add_argument("--message-type", required=True, choices=sorted(MESSAGE_TYPE_CONTEXTS))

    args = ap.parse_args()
    if args.cmd == "qualify":
        run_self_qualification(args.custody_out, args.succession_out)
        return 0
    if args.cmd == "prepare-payload":
        p = json_loads_strict(args.payload.read_text(encoding="utf-8"))
        req = prepare_payload_package(p, args.message_type, args.authority_id, args.purpose)
        args.out.write_text(json.dumps(req, indent=2) + "\n", encoding="utf-8")
        return 0
    if args.cmd == "sign-share":
        pw = os.environ.get(args.passphrase_env, "")
        req = json_loads_strict(args.request.read_text(encoding="utf-8"))
        sig = sign_split_share(req, args.share, pw)
        args.out.write_text(json.dumps(sig, indent=2) + "\n", encoding="utf-8")
        return 0
    if args.cmd == "assemble-quorum":
        req = json_loads_strict(args.request.read_text(encoding="utf-8"))
        sigs = [json_loads_strict(p.read_text(encoding="utf-8")) for p in args.sig]
        env = assemble_hybrid_envelope(req, sigs)
        args.out.write_text(json.dumps(env, indent=2) + "\n", encoding="utf-8")
        return 0
    if args.cmd == "verify-quorum":
        env = json_loads_strict(args.envelope.read_text(encoding="utf-8"))
        anc = json_loads_strict(args.anchor.read_text(encoding="utf-8"))
        res = verify_hybrid_envelope(env, anc, args.message_type)
        print(json.dumps(res, indent=2))
        return 0 if res["valid"] else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
