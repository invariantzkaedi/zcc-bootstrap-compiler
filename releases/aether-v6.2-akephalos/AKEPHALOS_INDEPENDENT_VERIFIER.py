#!/usr/bin/env python3
"""
ZKAEDI AETHER v6.2.0 ("AKEPHALOS OMEGA") — ALETHEIA V Zero-Shared-Implementation Verifier.
Implements:
  - ANANTILEKTOS: Non-bypassable verification state machine (INIT -> COMPLETE / REJECTED)
  - AMETATHETOS: Single-read immutable in-memory archive snapshot authenticated BEFORE extraction
  - SPHRAGIS V: Anchor duplicate-key rejection + 3-way independent quorum uniqueness (|R|, |K_ES256|, |K_MLDSA65| >= q)
  - ALETHEIA V + ASYNDETON: Host-native crypto startup KATs (>= Node 24.8.0 / OpenSSL 3.5+); ZERO archive code
    executed prior to authentication; optional ZCC-WASM secondary corroboration strictly post-auth
  - AKRIBEIA V: Strict finite JSON rejecting dup keys, NaN/Inf, float overflow (1e999), oversized ints, BOM/NUL
  - ERGASTERION III: Strict WebAssembly section order/completeness validator, bounded memory, export ABI types,
    and explicit manifest binding to kernel.wasm / kernel.simd.wasm / vectors.json digests
  - ATHANASIA V: Canonical ZIP_STORED metadata/order/size limits, OS-agnostic backslash/traversal/symlink checks
ZERO shared imports, ZERO Python assert statements per ZCC-EF-0.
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
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

BRIDGE_REL = Path("tools") / "crypto" / "mldsa65_wasm_bridge.mjs"
MLDSA_WASM_REL = Path("tools") / "crypto" / "zcc_mldsa65_edge_suite_zcc.wasm"
MLDSA65_SPKI_PREFIX = bytes.fromhex("308207b2300b0609608648016503040312038207a100")

# Valid FIPS 204 ML-DSA-65 KAT public test vector generated offline (public pk/sig/msg/ctx)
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

# WebAssembly 1.0 + DataCount (12) section ordering rank
_WASM_ORDER_RANK = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8, 9: 9, 12: 10, 10: 11, 11: 12}
_WASM_VALTYPES = {0x7F: "i32", 0x7E: "i64", 0x7D: "f32", 0x7C: "f64", 0x7B: "v128", 0x70: "funcref", 0x6F: "externref"}

SECRET_PATTERNS = (
    ("pem_private_key", re.compile(r"BEGIN (?:EC |RSA |OPENSSH )?PRIVATE KEY")),
    ("cf_token", re.compile(r"CLOUDFLARE_API_TOKEN\s*=\s*[\"']?[A-Za-z0-9_-]{20,}")),
    ("gh_token", re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
)

_SKIP_SECRET_FILES = frozenset({
    "AKEPHALOS_INDEPENDENT_VERIFIER.py",
    "AXIOKRATOR_INDEPENDENT_VERIFIER.py",
    "AUTOKRATOR_INDEPENDENT_VERIFIER.py",
    "ATHANASIA_II_INDEPENDENT_VERIFIER.py",
    "ATHANASIA_INDEPENDENT_VERIFIER.py",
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
    """Fail-closed ALETHEIA V verification failure."""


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


def strict_json_loads(raw: str) -> Any:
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


def _b64u_dec(s: str) -> bytes:
    if not isinstance(s, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", s):
        raise IndependentVerificationError("Malformed base64url field")
    return base64.urlsafe_b64decode(s + ("=" * ((4 - len(s) % 4) % 4)))


def _find_node() -> str | None:
    c = shutil.which("node")
    if c:
        return c
    for fb in ("/home/ZKAEDI/.local/bin/node", "/usr/local/bin/node", "/usr/bin/node", r"C:\Program Files\nodejs\node.exe"):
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


def _is_valid_p256_jwk(pub_jwk: dict[str, Any]) -> bool:
    try:
        if pub_jwk.get("kty") != "EC" or pub_jwk.get("crv") != "P-256":
            return False
        xb = _b64u_dec(pub_jwk["x"])
        yb = _b64u_dec(pub_jwk["y"])
        if len(xb) != 32 or len(yb) != 32:
            return False
        qx = int.from_bytes(xb, "big")
        qy = int.from_bytes(yb, "big")
        if not (0 <= qx < _P256_P and 0 <= qy < _P256_P):
            return False
        return ((qy * qy) - (qx * qx * qx + _P256_A * qx + _P256_B)) % _P256_P == 0
    except Exception:
        return False


def verify_p256(pub_jwk: dict[str, Any], msg: bytes, sig: bytes) -> bool:
    if not _is_valid_p256_jwk(pub_jwk) or len(sig) != 64:
        return False
    try:
        qx = int.from_bytes(_b64u_dec(pub_jwk["x"]), "big")
        qy = int.from_bytes(_b64u_dec(pub_jwk["y"]), "big")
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
    pk = bytes.fromhex(obj["pk_hex"])
    sig = bytes.fromhex(obj["sig_hex"])
    msg = bytes.fromhex(obj["msg_hex"])
    ctx = bytes.fromhex(obj["ctx_hex"])
    _require(len(pk) == 1952 and len(sig) == 3309 and len(msg) > 0 and len(ctx) > 0, "Invalid startup ML-DSA-65 KAT")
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


def _read_uleb(buf: bytes, pos: int, max_bits: int = 32) -> tuple[int, int]:
    res = 0
    sh = 0
    while pos < len(buf):
        b = buf[pos]
        pos += 1
        res |= (b & 0x7F) << sh
        if (b & 0x80) == 0:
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


def validate_wasm_strict(
    wasm_bytes: bytes,
    *,
    max_memory_bytes: int,
    required_export_abis: dict[str, tuple[int, tuple[tuple[str, ...], tuple[str, ...]] | None]] | None = None,
) -> dict[str, Any]:
    """Complete WebAssembly binary structural, ordering, memory-bound & ABI validator."""
    if len(wasm_bytes) < 8 or wasm_bytes[:4] != b"\x00asm" or wasm_bytes[4:8] != b"\x01\x00\x00\x00":
        raise IndependentVerificationError("Invalid WASM magic or version")
    _require(max_memory_bytes > 0 and max_memory_bytes <= 64 * 1024 * 1024 and (max_memory_bytes % 65536) == 0, "Invalid max_memory_bytes")
    max_pages_allowed = max_memory_bytes // 65536

    pos = 8
    seen_std: set[int] = set()
    prev_rank = 0
    types: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
    func_type_indices: list[int] = []
    memories: list[tuple[int, int]] = []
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

        if sec_id == 2:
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
        elif sec_id == 5:
            if len(sec) == 0:
                raise IndependentVerificationError("Empty WASM memory section")
            cnt, p = _read_uleb(sec, 0)
            if cnt != 1:
                raise IndependentVerificationError(f"WASM must declare exactly 1 memory, got {cnt}")
            fl, p = _read_uleb(sec, p)
            if fl not in (0, 1) or (fl & 1) == 0:
                raise IndependentVerificationError("WASM memory MUST declare an explicit maximum bound (METRON VI)")
            init_p, p = _read_uleb(sec, p)
            max_p, p = _read_uleb(sec, p)
            if p != len(sec):
                raise IndependentVerificationError("Trailing unparsed bytes in WASM Memory section")
            if max_p < init_p:
                raise IndependentVerificationError("WASM memory max < initial")
            if init_p > max_pages_allowed or max_p > max_pages_allowed:
                raise IndependentVerificationError(f"WASM memory ({init_p}..{max_p} pages) exceeds budget ({max_pages_allowed})")
            memories.append((init_p, max_p))
        elif sec_id == 7:
            if len(sec) == 0:
                raise IndependentVerificationError("Empty WASM export section")
            cnt, p = _read_uleb(sec, 0)
            for _ in range(cnt):
                ename, p = _read_wasm_name(sec, p)
                if p >= len(sec):
                    raise IndependentVerificationError("Truncated WASM export kind")
                ekind = sec[p]
                eidx, p = _read_uleb(sec, p + 1)
                if ename in exports:
                    raise IndependentVerificationError(f"Duplicate WASM export: {ename}")
                if ekind == 0 and eidx >= len(func_type_indices):
                    raise IndependentVerificationError(f"Exported function index out of bounds: {ename}")
                exports[ename] = (ekind, eidx)
            if p != len(sec):
                raise IndependentVerificationError("Trailing unparsed bytes in WASM Export section")

        pos = p_end

    if not memories:
        raise IndependentVerificationError("WASM module missing Section 5 Memory")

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

    return {"sections": section_ids, "memories": memories, "exports_count": len(exports)}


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
                # OS-agnostic strict path guard: reject backslashes even on Linux!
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


class AkephalosStateMachine:
    """ANANTILEKTOS non-bypassable state machine enforcing authenticate-first execution."""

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
        quorum = int(anchor_obj.get("quorum_threshold", 0))
        _require(quorum >= 2, f"Quorum threshold < 2 rejected: {quorum}")

        roots = anchor_obj.get("roots")
        _require(isinstance(roots, dict) and len(roots) >= quorum, "Insufficient roots in trust anchor")

        seen_es_kids: set[str] = set()
        seen_ml_pks: set[str] = set()
        active_cnt = 0
        for rid, rec in roots.items():
            _require(isinstance(rec, dict) and rec.get("root_id") == rid, f"Malformed root record: {rid}")
            es_pub = rec.get("es256_public_jwk")
            _require(isinstance(es_pub, dict) and _is_valid_p256_jwk(es_pub), f"Invalid P-256 public key for root {rid}")
            ekid = _es256_kid(es_pub)
            _require(ekid not in seen_es_kids, f"Duplicate ES256 public key across trust registry: {rid}")
            seen_es_kids.add(ekid)

            pk_hex = str(rec.get("mldsa65_pk_hex", ""))
            try:
                pk_b = bytes.fromhex(pk_hex)
            except ValueError as exc:
                raise IndependentVerificationError(f"Malformed ML-DSA-65 hex for root {rid}") from exc
            _require(len(pk_b) == 1952, f"Invalid ML-DSA-65 PK length for root {rid}")
            pk_sha = sha256_hex(pk_b)
            _require(pk_sha == rec.get("mldsa65_pk_sha256"), f"ML-DSA-65 sha256 mismatch in anchor for {rid}")
            _require(pk_sha not in seen_ml_pks, f"Duplicate ML-DSA-65 public key across trust registry: {rid}")
            seen_ml_pks.add(pk_sha)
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

        # 1. Host OpenSSL libcrypto.so.3 probe + KAT
        ossl_pos = _openssl_verify_mldsa65(kat["pk"], kat["sig"], kat["msg"], kat["ctx"])
        if ossl_pos is None:
            probe_details["libcrypto_openssl"] = "UNAVAILABLE_OR_NO_MLDSA65"
        else:
            ossl_bad = _openssl_verify_mldsa65(kat["pk"], bytes(bad_sig), kat["msg"], kat["ctx"])
            ossl_ctx = _openssl_verify_mldsa65(kat["pk"], kat["sig"], kat["msg"], bad_ctx)
            _require(ossl_pos is True and ossl_bad is False and ossl_ctx is False, "OpenSSL libcrypto startup KAT failed!")
            active.append("libcrypto_openssl")
            probe_details["libcrypto_openssl"] = "KAT_VERIFIED"

        # 2. Host Node.js crypto.verify probe (>= 24.8.0 required for FIPS 204 context) + KAT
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
        _require(env.get("payload_sha256") == payload_sha, "payload_sha256 mismatch")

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
        valid_es_keys: set[str] = set()
        valid_ml_keys: set[str] = set()
        pending_ml: list[tuple[str, str, bytes, bytes]] = []

        for entry in sigs:
            _require(isinstance(entry, dict), "Non-object signature entry")
            rid = entry.get("root_id")
            _require(isinstance(rid, str) and rid in roots, f"Unknown root_id: {rid}")
            _require(rid not in valid_roots, f"Duplicate root_id in signatures: {rid}")
            rrec = roots[rid]
            _require(rrec.get("status") == "ACTIVE", f"Inactive root: {rid}")

            es_pub = rrec["es256_public_jwk"]
            ekid = _es256_kid(es_pub)
            _require(ekid == entry.get("es256_key_id"), f"ES256 key id mismatch for {rid}")
            es_sig = _b64u_dec(str(entry.get("es256_sig_b64u", "")))
            _require(verify_p256(es_pub, msg, es_sig), f"ES256 signature invalid for {rid}")

            pk_b = bytes.fromhex(rrec["mldsa65_pk_hex"])
            sig_b = bytes.fromhex(str(entry.get("mldsa65_sig_hex", "")))
            pk_sha = sha256_hex(pk_b)
            _require(len(sig_b) == 3309 and pk_sha == entry.get("mldsa65_pk_sha256"), f"Malformed ML-DSA-65 fields for {rid}")
            pending_ml.append((rid, ekid, pk_b, sig_b))
            valid_roots.add(rid)
            valid_es_keys.add(ekid)
            valid_ml_keys.add(pk_sha)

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
        # SPHRAGIS V: enforce |R| >= q, |K_ES256| >= q, AND |K_MLDSA65| >= q independently
        _require(len(valid_roots) >= quorum, f"Root identity quorum insufficient: {len(valid_roots)} < {quorum}")
        _require(len(valid_es_keys) >= quorum, f"ES256 unique key quorum insufficient: {len(valid_es_keys)} < {quorum}")
        _require(len(valid_ml_keys) >= quorum, f"ML-DSA-65 unique key quorum insufficient: {len(valid_ml_keys)} < {quorum}")

        return {
            "msg": msg,
            "ctx": ctx_b,
            "payload": payload,
            "pending_ml": pending_ml,
            "unique_counts": {"roots": len(valid_roots), "es256_keys": len(valid_es_keys), "mldsa65_keys": len(valid_ml_keys)},
        }

    def authenticate_snapshot(self, raw_zip: bytes, hybrid_sig: dict[str, Any]) -> dict[str, Any]:
        """AMETATHETOS: Authenticates single immutable byte snapshot BEFORE any ZIP parsing or archive code execution."""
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
        for label, prefix in (
            ("v3.0", "releases/aether-v3.0-apotheosis"),
            ("v4.0", "releases/aether-v4.0-pantodynamis"),
            ("v5.0.1", "releases/aether-v5.0-athanasia"),
            ("v5.1.0", "releases/aether-v5.1-athanasia"),
            ("v6.0.0", "releases/aether-v6.0-autokrator"),
            ("v6.1.0", "releases/aether-v6.1-axiokrator"),
            ("v6.2.0", "releases/aether-v6.2-akephalos"),
        ):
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

            # ERGASTERION III: explicitly bind every executable & vector digest in signed manifest
            k_obj = z_man.get("kernel", {})
            _require(k_obj.get("wasm_sha256") == sha256_hex(ze["kernel.wasm"]), f"{zname} manifest.kernel.wasm_sha256 mismatch")
            _require(k_obj.get("simd_wasm_sha256") == sha256_hex(ze["kernel.simd.wasm"]), f"{zname} manifest.kernel.simd_wasm_sha256 mismatch")
            _require(z_man.get("qualification", {}).get("vectors_sha256") == sha256_hex(ze["vectors.json"]), f"{zname} vectors_sha256 mismatch")

            exe = z_man.get("execution", {})
            _require(exe.get("network") is False and exe.get("filesystem") is False and exe.get("wasm_imports") == [], f"{zname} deny-by-default violated")
            max_mem = int(exe.get("max_memory_bytes", 0))
            kid = k_obj.get("id")
            _require(kid in expected_abis, f"Unknown cartridge kernel id: {kid}")

            sc_info = validate_wasm_strict(ze["kernel.wasm"], max_memory_bytes=max_mem, required_export_abis=expected_abis[kid])
            sm_info = validate_wasm_strict(ze["kernel.simd.wasm"], max_memory_bytes=max_mem, required_export_abis=expected_abis[kid])

            c_env = self._verify_envelope_host_only(z_sig, "cartridge")
            for _, _, pk_b, sig_b in c_env["pending_ml"]:
                post_auth_wasm_reqs.append({
                    "op": "verify", "pk": pk_b.hex(), "sig": sig_b.hex(),
                    "msg": c_env["msg"].hex(), "ctx": c_env["ctx"].hex(),
                })
            cart_summary[zname] = {
                "kernel_id": kid,
                "wasm_sha256_bound": True,
                "simd_sha256_bound": True,
                "vectors_sha256_bound": True,
                "scalar_memories": sc_info["memories"],
                "simd_memories": sm_info["memories"],
                "host_sig_verified": True,
            }

        # ASYNDETON: Strictly post-authentication secondary corroboration with ZCC-WASM ML-DSA-65
        if _find_node() is not None and BRIDGE_REL.as_posix() in entries and MLDSA_WASM_REL.as_posix() in entries:
            work = Path(tempfile.mkdtemp(prefix="akephalos_postauth_"))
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
            "authority": "ALETHEIA_V",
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
        raise IndependentVerificationError("Strict ALETHEIA V verification requires external --hybrid-sig and --trust-anchor")
    _require(zip_path.is_file(), f"Missing ZIP archive: {zip_path}")
    _require(hybrid_sig_path is not None and anchor_path is not None, "Missing hybrid sig or trust anchor")

    sm = AkephalosStateMachine()
    anchor = strict_json_loads(anchor_path.read_text(encoding="utf-8"))
    sm.validate_anchor(anchor)
    probes = sm.verify_host_crypto_backends()

    # Single atomic snapshot read before archive parsing (AMETATHETOS)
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


def run_self_tests(zip_path: Path, hybrid_sig_path: Path, anchor_path: Path) -> dict[str, Any]:
    controls: dict[str, bool] = {}

    def _expect_fail(name: str, fn) -> None:
        try:
            fn()
            controls[name] = False
        except Exception:
            controls[name] = True

    def _make_canonical_zip(items: dict[str, bytes], *, compress: int = zipfile.ZIP_STORED, dt=_CANONICAL_DT, order: list[str] | None = None, dup_sums: bool = False) -> bytes:
        buf = io.BytesIO()
        all_items = dict(items)
        lines = [f"{sha256_hex(all_items[k])}  {k}" for k in sorted(all_items)]
        if dup_sums:
            k0 = sorted(all_items)[0]
            lines.append(f"{sha256_hex(all_items[k0])}  {k0}")
        all_items["SHA256SUMS"] = ("\n".join(lines) + "\n").encode("utf-8")
        keys = order if order is not None else sorted(all_items)
        with zipfile.ZipFile(buf, "w", compression=compress) as zf:
            for k in keys:
                zi = zipfile.ZipInfo(k, date_time=dt)
                zi.create_system = 0
                zi.compress_type = compress
                zi.external_attr = 0o644 << 16
                zf.writestr(zi, all_items[k])
        return buf.getvalue()

    # Original 9 unexpected acceptances + 4 expected rejections = 13 boundary tests
    valid_wasm_hdr = b"\x00asm\x01\x00\x00\x00" + _sec(1, bytes([1, 0x60, 0x00, 0x00])) + _sec(3, bytes([1, 0x00]))
    _expect_fail("01_nonzero_wasm_imports", lambda: validate_wasm_strict(
        b"\x00asm\x01\x00\x00\x00" + _sec(1, bytes([1, 0x60, 0x00, 0x00])) + _sec(2, b"\x01\x03env\x01x\x00\x00") + _sec(5, bytes([1, 1, 1, 1])),
        max_memory_bytes=16 * 65536,
    ))
    _expect_fail("02_initial_memory_over_budget", lambda: validate_wasm_strict(
        valid_wasm_hdr + _sec(5, bytes([1, 1, 32, 32])), max_memory_bytes=16 * 65536
    ))
    _expect_fail("03_duplicate_json_keys", lambda: strict_json_loads('{"x":1,"x":2}'))
    _expect_fail("04_explicit_json_nan", lambda: strict_json_loads('{"x":NaN}'))
    _expect_fail("05_json_numeric_overflow_1e999", lambda: strict_json_loads('{"x":1e999}'))
    _expect_fail("06_duplicate_wasm_memory_sections", lambda: validate_wasm_strict(
        valid_wasm_hdr + _sec(5, bytes([1, 1, 1, 16])) + _sec(5, bytes([1, 1, 1, 16])), max_memory_bytes=16 * 65536
    ))
    _expect_fail("07_empty_import_section_payload", lambda: validate_wasm_strict(
        b"\x00asm\x01\x00\x00\x00" + _sec(1, bytes([1, 0x60, 0x00, 0x00])) + _sec(2, b""), max_memory_bytes=16 * 65536
    ))
    _expect_fail("08_unknown_wasm_section_id", lambda: validate_wasm_strict(
        valid_wasm_hdr + _sec(5, bytes([1, 1, 1, 16])) + _sec(99, b"\x00"), max_memory_bytes=16 * 65536
    ))
    _expect_fail("09_missing_required_wasm_exports", lambda: validate_wasm_strict(
        valid_wasm_hdr + _sec(5, bytes([1, 1, 1, 16])), max_memory_bytes=16 * 65536,
        required_export_abis={"aether_buf_out": (0, ((), ("i32",)))},
    ))
    _expect_fail("10_unparsed_trailing_memory_bytes", lambda: validate_wasm_strict(
        valid_wasm_hdr + _sec(5, bytes([1, 1, 1, 16, 0xDE, 0xAD])), max_memory_bytes=16 * 65536
    ))
    _expect_fail("11_duplicate_checksum_records", lambda: inspect_canonical_zip(
        _make_canonical_zip({"a.txt": b"ok"}, dup_sums=True)
    ))
    _expect_fail("12_backslash_traversal_path_on_linux", lambda: inspect_canonical_zip(
        _make_canonical_zip({"a\\b.txt": b"bad"})
    ))
    _expect_fail("13_noncanonical_zip_timestamp_and_ordering", lambda: inspect_canonical_zip(
        _make_canonical_zip({"a.txt": b"1", "b.txt": b"2"}, dt=(2026, 1, 1, 0, 0, 0), order=["SHA256SUMS", "b.txt", "a.txt"])
    ))

    # Extra AKEPHALOS V P0 controls
    _expect_fail("14_unbounded_wasm_memory_rejected", lambda: validate_wasm_strict(
        valid_wasm_hdr + _sec(5, bytes([1, 0, 1])), max_memory_bytes=16 * 65536
    ))
    _expect_fail("15_missing_external_anchor_rejected", lambda: verify_archive(zip_path, None, None, strict=True))
    _expect_fail("16_oversized_json_integer_rejected", lambda: strict_json_loads('{"x":' + ("9" * 100) + "}"))
    _expect_fail("17_state_machine_bypass_rejected", lambda: AkephalosStateMachine().validate_archive_structure_and_closure())

    anchor = strict_json_loads(anchor_path.read_text(encoding="utf-8"))
    # 18. Duplicate key across distinct root IDs in anchor must reject
    bad_anchor = json.loads(json.dumps(anchor))
    r1, r2 = sorted(bad_anchor["roots"].keys())[:2]
    bad_anchor["roots"][r2]["es256_public_jwk"] = dict(bad_anchor["roots"][r1]["es256_public_jwk"])
    _expect_fail("18_duplicate_key_in_anchor_rejected", lambda: AkephalosStateMachine().validate_anchor(bad_anchor))

    # 19. Tampered archive byte rejected BEFORE opening ZIP (0 pre-auth exec)
    work = Path(tempfile.mkdtemp(prefix="akephalos_st_"))
    try:
        bad_zip = work / "tampered.zip"
        raw = bytearray(zip_path.read_bytes())
        raw[100] ^= 0x01
        bad_zip.write_bytes(bytes(raw))
        _expect_fail("19_tampered_zip_rejected_pre_auth", lambda: verify_archive(bad_zip, hybrid_sig_path, anchor_path, strict=True))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    failed = [k for k, v in controls.items() if not v]
    _require(not failed, f"ALETHEIA V self-test control(s) failed: {failed}")

    ver = verify_archive(zip_path, hybrid_sig_path, anchor_path, strict=True)
    ver["self_test_controls"] = controls
    return ver


def main() -> int:
    ap = argparse.ArgumentParser(description="ALETHEIA V Zero-Shared-Code Independent Verifier")
    ap.add_argument("--zip", type=Path, default=None)
    ap.add_argument("--hybrid-sig", type=Path, default=None)
    ap.add_argument("--trust-anchor", type=Path, default=None)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--probe-backends", action="store_true")
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args()

    if args.probe_backends:
        sm = AkephalosStateMachine()
        sm.state = "ANCHOR_VALIDATED"
        probes = sm.verify_host_crypto_backends()
        print(json.dumps({"probe_backends": probes}, indent=2), flush=True)
        return 0

    if args.zip is None:
        raise IndependentVerificationError("--zip is required")

    if args.self_test:
        if args.hybrid_sig is None or args.trust_anchor is None:
            raise IndependentVerificationError("--self-test requires --hybrid-sig and --trust-anchor")
        res = run_self_tests(args.zip, args.hybrid_sig, args.trust_anchor)
    else:
        res = verify_archive(args.zip, args.hybrid_sig, args.trust_anchor, strict=bool(args.strict))

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes((json.dumps(res, indent=2) + "\n").encode("utf-8"))
    print(json.dumps(res, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
