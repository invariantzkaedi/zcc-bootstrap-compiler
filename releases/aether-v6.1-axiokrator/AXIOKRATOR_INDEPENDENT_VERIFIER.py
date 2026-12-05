#!/usr/bin/env python3
"""
ZKAEDI AETHER v6.1.0 ("AXIOKRATOR OMEGA") — ALETHEIA IV Zero-Shared-Implementation Verifier.
Strictly standalone: imports ONLY Python standard library modules.
NEVER imports tools/aether_v6_*.py, sdk/*.py, or v5.x modules.
ZERO Python assert statements per ZCC-EF-0.
"""

from __future__ import annotations

import argparse
import ast
import base64
import ctypes
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

BRIDGE_REL = Path("tools") / "crypto" / "mldsa65_wasm_bridge.mjs"
MLDSA_WASM_REL = Path("tools") / "crypto" / "zcc_mldsa65_edge_suite_zcc.wasm"

_P256_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_P256_A = _P256_P - 3
_P256_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
_P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_P256_GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
_P256_GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5

SECRET_PATTERNS = (
    ("pem_private_key", re.compile(r"BEGIN (?:EC |RSA |OPENSSH )?PRIVATE KEY")),
    ("cf_token", re.compile(r"CLOUDFLARE_API_TOKEN\s*=\s*[\"']?[A-Za-z0-9_-]{20,}")),
    ("gh_token", re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
)


class IndependentVerificationError(RuntimeError):
    """Fail-closed ALETHEIA IV verification failure."""


def _reject_dup_keys(pairs: list[tuple[str, object]]) -> dict:
    d: dict = {}
    for k, v in pairs:
        if k in d:
            raise IndependentVerificationError(f"Duplicate JSON key: {k}")
        d[k] = v
    return d


def _reject_nonstandard_const(tok: str) -> None:
    raise IndependentVerificationError(f"Non-standard JSON constant: {tok}")


def strict_json_loads(raw: str):
    if not isinstance(raw, str):
        raise IndependentVerificationError("JSON input must be text")
    return json.loads(raw, object_pairs_hook=_reject_dup_keys, parse_constant=_reject_nonstandard_const)


def canon_bytes(obj: object) -> bytes:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode("utf-8")


def sha256_hex(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _b64u_dec(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + ("=" * ((4 - len(s) % 4) % 4)))


def _find_node() -> str:
    c = shutil.which("node")
    if c:
        return c
    for fb in ("/home/ZKAEDI/.local/bin/node", "/usr/local/bin/node", "/usr/bin/node", r"C:\Program Files\nodejs\node.exe"):
        if Path(fb).exists():
            return fb
    raise IndependentVerificationError("Node.js runtime not found")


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


def verify_p256(pub_jwk: dict, msg: bytes, sig: bytes) -> bool:
    try:
        if pub_jwk.get("kty") != "EC" or pub_jwk.get("crv") != "P-256" or len(sig) != 64:
            return False
        qx = int.from_bytes(_b64u_dec(pub_jwk["x"]), "big")
        qy = int.from_bytes(_b64u_dec(pub_jwk["y"]), "big")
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
        pt = _p256_add(_p256_mul((z * w) % _P256_N, (_P256_GX, _P256_GY)), _p256_mul((r * w) % _P256_N, (qx, qy)))
        if pt is None or pt[2] == 0:
            return False
        zinv2 = pow((pt[2] * pt[2]) % _P256_P, _P256_P - 2, _P256_P)
        return (((pt[0] * zinv2) % _P256_P) % _P256_N) == r
    except Exception:
        return False


def _es256_kid(pub_jwk: dict) -> str:
    thumb = json.dumps({"crv": pub_jwk.get("crv"), "kty": pub_jwk.get("kty"), "x": pub_jwk.get("x"), "y": pub_jwk.get("y")}, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(thumb.encode("utf-8")).hexdigest()[:32]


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
        _fields_ = [("key", ctypes.c_char_p), ("data_type", ctypes.c_uint), ("data", ctypes.c_void_p), ("data_size", ctypes.c_size_t), ("return_size", ctypes.c_size_t)]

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
        params = (OSSL_PARAM * 2)(lib.OSSL_PARAM_construct_octet_string(b"context-string", ctypes.cast(cbuf, ctypes.c_void_p), len(ctx)), lib.OSSL_PARAM_construct_end())
        if lib.EVP_DigestVerifyInit_ex(mctx, None, None, None, None, opk, params) != 1:
            return False
        return lib.EVP_DigestVerify(mctx, sig, len(sig), msg, len(msg)) == 1
    finally:
        lib.EVP_MD_CTX_free(mctx)
        lib.EVP_PKEY_free(opk)


def _wasm_verify_batch(reqs: list[dict], wasm_path: Path, bridge_js: Path) -> list[dict]:
    if not reqs:
        return []
    stdin_s = "\n".join(json.dumps(r) for r in reqs) + "\n"
    res = subprocess.run([_find_node(), str(bridge_js), "--wasm", str(wasm_path)], input=stdin_s, capture_output=True, text=True)
    if res.returncode != 0:
        raise IndependentVerificationError(f"ML-DSA WASM verify failed: {res.stderr}")
    return [strict_json_loads(ln) for ln in res.stdout.splitlines() if ln.strip()]


def _inspect_raw_wasm_zero_imports(wasm_bytes: bytes, max_mem_bytes: int) -> None:
    if len(wasm_bytes) < 8 or wasm_bytes[:4] != b"\x00asm" or wasm_bytes[4:8] != b"\x01\x00\x00\x00":
        raise IndependentVerificationError("Invalid cartridge WASM header")
    pos = 8
    max_pages_allowed = max_mem_bytes // 65536
    while pos < len(wasm_bytes):
        sec_id = wasm_bytes[pos]
        pos += 1
        sec_len, sh = 0, 0
        while True:
            b = wasm_bytes[pos]
            pos += 1
            sec_len |= (b & 0x7F) << sh
            if (b & 0x80) == 0:
                break
            sh += 7
        end = pos + sec_len
        if end > len(wasm_bytes):
            raise IndependentVerificationError("Truncated cartridge WASM section")
        if sec_id == 2:
            # Parse import count
            cnt = wasm_bytes[pos] if pos < end else 0
            if cnt != 0:
                raise IndependentVerificationError(f"Non-zero imports in cartridge WASM ({cnt})")
        elif sec_id == 5:
            # Check initial memory pages
            p = pos
            mcnt = wasm_bytes[p]
            p += 1
            for _ in range(mcnt):
                fl = wasm_bytes[p]
                p += 1
                init_p, s2 = 0, 0
                while True:
                    b = wasm_bytes[p]
                    p += 1
                    init_p |= (b & 0x7F) << s2
                    if (b & 0x80) == 0:
                        break
                    s2 += 7
                if init_p > max_pages_allowed:
                    raise IndependentVerificationError("Cartridge initial WASM memory exceeds policy")
                if fl & 1:
                    max_p, s3 = 0, 0
                    while True:
                        b = wasm_bytes[p]
                        p += 1
                        max_p |= (b & 0x7F) << s3
                        if (b & 0x80) == 0:
                            break
                        s3 += 7
                    if max_p > max_pages_allowed:
                        raise IndependentVerificationError("Cartridge max WASM memory exceeds policy")
        pos = end


def verify_hybrid_envelope_independent(
    env: dict,
    anchor: dict,
    expected_msg_type: str,
    *,
    wasm_path: Path,
    bridge_js: Path,
) -> tuple[bool, list[str]]:
    errs: list[str] = []
    if not isinstance(anchor, dict) or anchor.get("schema") != "ZKAEDI_AETHER_V6_EXTERNAL_ROOT_ANCHOR":
        return False, ["Missing/invalid external anchor"]
    if anchor.get("hybrid_policy") != "REQUIRE_BOTH_ES256_AND_MLDSA65":
        return False, ["Anchor missing hybrid policy"]
    if not isinstance(env, dict):
        return False, ["Envelope not object"]
    exp_ctx = f"ZKAEDI-AETHER-V6-{expected_msg_type.upper().replace('_', '-')}"
    if env.get("schema") != "ZKAEDI_KLEIDOKRATOR_V6_HYBRID_ENVELOPE":
        errs.append("Bad envelope schema")
    if env.get("algorithm") != "HYBRID_2OF3_ES256_MLDSA65" or env.get("hybrid_policy") != "REQUIRE_BOTH_ES256_AND_MLDSA65":
        errs.append("Algorithm/policy mismatch")
    if env.get("message_type") != expected_msg_type or env.get("context") != exp_ctx:
        errs.append("Message type/context mismatch")
    if env.get("authority_id") != anchor.get("authority_id"):
        errs.append("Authority ID mismatch")
    payload = env.get("payload")
    purpose = env.get("purpose")
    if not isinstance(payload, dict) or not isinstance(purpose, str) or not purpose:
        return False, errs + ["Missing payload/purpose"]

    payload_sha = sha256_hex(canon_bytes(payload))
    if env.get("payload_sha256") != payload_sha:
        errs.append("payload_sha256 mismatch")

    msg = canon_bytes({
        "protocol_version": env.get("protocol_version"),
        "message_type": expected_msg_type,
        "context": exp_ctx,
        "authority_id": anchor["authority_id"],
        "purpose": purpose,
        "payload_sha256": payload_sha,
    })

    roots = anchor.get("roots") or {}
    sigs = env.get("signatures")
    if not isinstance(sigs, list) or len(sigs) > len(roots):
        return False, errs + ["Bad signatures list"]

    seen: set[str] = set()
    wasm_reqs = []
    meta = []
    for entry in sigs:
        if not isinstance(entry, dict):
            errs.append("Non-object sig")
            continue
        rid = entry.get("root_id")
        if not isinstance(rid, str) or rid not in roots:
            errs.append(f"Unknown root_id:{rid}")
            continue
        if rid in seen:
            errs.append(f"Duplicate root_id:{rid}")
            continue
        seen.add(rid)
        rrec = roots[rid]
        if rrec.get("status") != "ACTIVE":
            errs.append(f"Inactive root:{rid}")
            continue
        es_pub = rrec.get("es256_public_jwk")
        if not isinstance(es_pub, dict) or _es256_kid(es_pub) != entry.get("es256_key_id"):
            errs.append(f"Bad ES256 key id:{rid}")
            continue
        try:
            es_sig = _b64u_dec(str(entry.get("es256_sig_b64u", "")))
        except Exception:
            es_sig = b""
        if not verify_p256(es_pub, msg, es_sig):
            errs.append(f"Invalid ES256:{rid}")
            continue
        pk_hex = str(rrec.get("mldsa65_pk_hex", ""))
        sig_hex = str(entry.get("mldsa65_sig_hex", ""))
        try:
            pk_b = bytes.fromhex(pk_hex)
            sig_b = bytes.fromhex(sig_hex)
        except ValueError:
            errs.append(f"Hex decode fail:{rid}")
            continue
        if len(pk_b) != 1952 or len(sig_b) != 3309 or sha256_hex(pk_b) != entry.get("mldsa65_pk_sha256"):
            errs.append(f"Bad ML-DSA key/sig format:{rid}")
            continue
        wasm_reqs.append({"op": "verify", "pk": pk_hex, "sig": sig_hex, "msg": msg.hex(), "ctx": exp_ctx.encode().hex()})
        meta.append((rid, pk_b, sig_b))

    valid_count = 0
    if wasm_reqs:
        res_list = _wasm_verify_batch(wasm_reqs, wasm_path, bridge_js)
        for (rid, pk_b, sig_b), wr in zip(meta, res_list):
            if not wr.get("valid"):
                errs.append(f"WASM ML-DSA failed:{rid}")
                continue
            oc = _openssl_verify_mldsa65(pk_b, sig_b, msg, exp_ctx.encode())
            if oc is False:
                errs.append(f"OpenSSL ML-DSA failed:{rid}")
                continue
            valid_count += 1

    quorum = int(anchor.get("quorum_threshold", 2))
    if quorum < 2 or valid_count < quorum:
        errs.append(f"Quorum failed: {valid_count} < {quorum}")
    return len(errs) == 0, errs


def inspect_canonical_zip(zip_bytes: bytes, *, require_stored: bool = True, secret_scan: bool = True) -> dict:
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            if zf.comment:
                raise IndependentVerificationError("Non-empty ZIP comment rejected")

            seen_lower: set[str] = set()
            entries: dict[str, bytes] = {}
            for zi in zf.infolist():
                name = zi.filename
                if name.startswith("/") or name.startswith("\\") or ".." in Path(name).parts or ":" in name:
                    raise IndependentVerificationError(f"Path traversal rejected: {name}")
                if ((zi.external_attr >> 16) & 0o170000) == stat.S_IFLNK:
                    raise IndependentVerificationError(f"Symlink entry rejected: {name}")
                low = name.lower()
                if low in seen_lower:
                    raise IndependentVerificationError(f"Case-collision entry rejected: {name}")
                seen_lower.add(low)
                if require_stored and zi.compress_type != zipfile.ZIP_STORED:
                    raise IndependentVerificationError(f"Non-canonical compression type on {name}: {zi.compress_type}")
                if zi.compress_size > 0 and (zi.file_size / zi.compress_size) > 100.0:
                    raise IndependentVerificationError(f"Compression bomb ratio rejected: {name}")
                try:
                    raw = zf.read(name)
                except Exception as exc:
                    raise IndependentVerificationError(f"ZIP entry read/CRC failure on {name}: {exc}") from exc
                if len(raw) != zi.file_size:
                    raise IndependentVerificationError(f"Size mismatch reading {name}")
                entries[name] = raw
    except IndependentVerificationError:
        raise
    except Exception as exc:
        raise IndependentVerificationError(f"Bad ZIP container: {exc}") from exc

    if "SHA256SUMS" not in entries:
        raise IndependentVerificationError("Missing root SHA256SUMS")
    sums = {}
    try:
        sha_lines = entries["SHA256SUMS"].decode("utf-8").splitlines()
    except Exception as exc:
        raise IndependentVerificationError(f"Malformed SHA256SUMS: {exc}") from exc
    for ln in sha_lines:
        if not ln.strip():
            continue
        h, rel = ln.split(None, 1)
        sums[rel.strip().lstrip("*")] = h
    payload_names = set(entries.keys()) - {"SHA256SUMS"}
    if set(sums.keys()) != payload_names:
        raise IndependentVerificationError("Root SHA256SUMS mismatch vs archive entries")
    for rel, exp_h in sums.items():
        if sha256_hex(entries[rel]) != exp_h:
            raise IndependentVerificationError(f"Archive entry hash mismatch: {rel}")

    if secret_scan:
        skip_names = {
            "AXIOKRATOR_INDEPENDENT_VERIFIER.py",
            "AUTOKRATOR_INDEPENDENT_VERIFIER.py",
            "ATHANASIA_II_INDEPENDENT_VERIFIER.py",
            "ATHANASIA_INDEPENDENT_VERIFIER.py",
            "aether_v6_1_seal_and_zip.py",
            "aether_v6_1_nemesis_v.py",
            "aether_v6_seal_and_zip.py",
            "aether_v6_nemesis_iv.py",
            "aether_v6_kleidokrator_ii.py",
            "aether_v5_1_seal_and_zip.py",
            "aether_v5_1_kleidokrator.py",
            "aether_v5_seal_and_zip.py",
        }
        for rel, raw in entries.items():
            if rel.endswith((".wasm", ".zcar", ".png", ".zip")):
                continue
            if Path(rel).name in skip_names:
                continue
            txt = raw.decode("utf-8", errors="replace")
            for label, pat in SECRET_PATTERNS:
                if pat.search(txt):
                    raise IndependentVerificationError(f"Secret leak pattern {label} in {rel}")

    return {"entry_count": len(entries), "root_sha256sums_count": len(sums), "entries": entries}


def audit_zero_python_asserts(entries: dict[str, bytes]) -> dict:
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


def verify_archive(zip_path: Path, hybrid_sig_path: Path | None, anchor_path: Path | None, *, strict: bool = True) -> dict:
    raw_zip = zip_path.read_bytes()
    zip_sha = sha256_hex(raw_zip)
    inspected = inspect_canonical_zip(raw_zip, require_stored=True, secret_scan=True)
    entries = inspected["entries"]

    nested_counts = {}
    for label, prefix in (
        ("v3.0", "releases/aether-v3.0-apotheosis"),
        ("v4.0", "releases/aether-v4.0-pantodynamis"),
        ("v5.0.1", "releases/aether-v5.0-athanasia"),
        ("v5.1.0", "releases/aether-v5.1-athanasia"),
        ("v6.0.0", "releases/aether-v6.0-autokrator"),
        ("v6.1.0", "releases/aether-v6.1-axiokrator"),
    ):
        sk = f"{prefix}/SHA256SUMS"
        if sk not in entries:
            raise IndependentVerificationError(f"Missing nested {sk}")
        cnt = 0
        for ln in entries[sk].decode("utf-8").splitlines():
            if not ln.strip():
                continue
            exp_h, rel = ln.split(None, 1)
            fk = f"{prefix}/{rel.strip().lstrip('*')}"
            if fk not in entries or sha256_hex(entries[fk]) != exp_h:
                raise IndependentVerificationError(f"Nested hash mismatch: {fk}")
            cnt += 1
        nested_counts[label] = cnt

    assert_audit = audit_zero_python_asserts(entries)

    sig_verified = False
    cartridge_sigs = {}
    if hybrid_sig_path is not None or strict:
        if hybrid_sig_path is None or anchor_path is None:
            raise IndependentVerificationError("Strict ALETHEIA IV verification requires --hybrid-sig and --trust-anchor")
        work = Path(tempfile.mkdtemp(prefix="aether_v6_1_aletheia4_"))
        try:
            bjs = work / "bridge.mjs"
            mw = work / "mldsa.wasm"
            bjs.write_bytes(entries[BRIDGE_REL.as_posix()])
            mw.write_bytes(entries[MLDSA_WASM_REL.as_posix()])
            anchor = strict_json_loads(anchor_path.read_text(encoding="utf-8"))
            hs = strict_json_loads(hybrid_sig_path.read_text(encoding="utf-8"))
            ok, errs = verify_hybrid_envelope_independent(hs, anchor, "release", wasm_path=mw, bridge_js=bjs)
            if not ok:
                raise IndependentVerificationError(f"Detached release hybrid signature invalid: {errs}")
            if hs["payload"].get("archive_sha256") != zip_sha:
                raise IndependentVerificationError("Detached signature archive_sha256 mismatch")
            sig_verified = True

            for zname in ("cartridges/aether_vec_fma_v1.zcar", "cartridges/aether_fft1d_v1.zcar"):
                if zname not in entries:
                    raise IndependentVerificationError(f"Missing cartridge in bundle: {zname}")
                z_ins = inspect_canonical_zip(entries[zname], require_stored=True, secret_scan=False)
                z_man = strict_json_loads(z_ins["entries"]["manifest.json"].decode("utf-8"))
                z_sig = strict_json_loads(z_ins["entries"]["hybrid_sig.json"].decode("utf-8"))
                exe = z_man.get("execution", {})
                if exe.get("network") is not False or exe.get("filesystem") is not False or exe.get("wasm_imports") != []:
                    raise IndependentVerificationError(f"Cartridge {zname} failed capability deny-by-default")
                _inspect_raw_wasm_zero_imports(z_ins["entries"]["kernel.wasm"], int(exe["max_memory_bytes"]))
                _inspect_raw_wasm_zero_imports(z_ins["entries"]["kernel.simd.wasm"], int(exe["max_memory_bytes"]))
                ok_z, errs_z = verify_hybrid_envelope_independent(z_sig, anchor, "cartridge", wasm_path=mw, bridge_js=bjs)
                if not ok_z or z_sig["payload_sha256"] != sha256_hex(canon_bytes(z_man)):
                    raise IndependentVerificationError(f"Cartridge {zname} independent signature verification failed: {errs_z}")
                cartridge_sigs[zname] = True
        finally:
            shutil.rmtree(work, ignore_errors=True)

    return {
        "VERDICT": "PASS",
        "authority": "ALETHEIA_IV",
        "archive_sha256": zip_sha,
        "entry_count": inspected["entry_count"],
        "nested_sha256sums": nested_counts,
        "zero_assert_files_verified": len(assert_audit),
        "detached_hybrid_sig_verified": sig_verified,
        "cartridge_sigs_and_wasm_verified": cartridge_sigs,
    }


def run_self_tests(zip_path: Path, hybrid_sig_path: Path, anchor_path: Path) -> dict:
    controls: dict[str, bool] = {}

    b_def = io.BytesIO()
    with zipfile.ZipFile(b_def, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("a.txt", b"hello")
        zf.writestr("SHA256SUMS", f"{sha256_hex(b'hello')}  a.txt\n".encode())
    try:
        inspect_canonical_zip(b_def.getvalue(), require_stored=True)
        controls["deflated_noncanonical_zip_rejected"] = False
    except IndependentVerificationError:
        controls["deflated_noncanonical_zip_rejected"] = True

    b_tr = io.BytesIO()
    with zipfile.ZipFile(b_tr, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("../bad.txt", b"x")
    try:
        inspect_canonical_zip(b_tr.getvalue())
        controls["traversal_rejected"] = False
    except IndependentVerificationError:
        controls["traversal_rejected"] = True

    try:
        strict_json_loads('{"x":1,"x":2}')
        controls["dup_key_rejected"] = False
    except IndependentVerificationError:
        controls["dup_key_rejected"] = True

    try:
        strict_json_loads('{"x":NaN}')
        controls["nan_constant_rejected"] = False
    except IndependentVerificationError:
        controls["nan_constant_rejected"] = True

    try:
        audit_zero_python_asserts({"tools/aether_v6_bad.py": b"assert True\n"})
        controls["assert_ast_rejected"] = False
    except IndependentVerificationError:
        controls["assert_ast_rejected"] = True

    try:
        verify_archive(zip_path, None, None, strict=True)
        controls["self_auth_without_anchor_rejected"] = False
    except IndependentVerificationError:
        controls["self_auth_without_anchor_rejected"] = True

    work = Path(tempfile.mkdtemp(prefix="aether_v6_1_st_"))
    try:
        bad_zip = work / "tampered.zip"
        raw = bytearray(zip_path.read_bytes())
        raw[100] ^= 0x01
        bad_zip.write_bytes(bytes(raw))
        try:
            verify_archive(bad_zip, hybrid_sig_path, anchor_path, strict=True)
            controls["tampered_zip_rejected"] = False
        except IndependentVerificationError:
            controls["tampered_zip_rejected"] = True
    finally:
        shutil.rmtree(work, ignore_errors=True)

    for k, v in controls.items():
        if not v:
            raise IndependentVerificationError(f"ALETHEIA IV self-test control failed: {k}")

    ver = verify_archive(zip_path, hybrid_sig_path, anchor_path, strict=True)
    ver["self_test_controls"] = controls
    return ver


def main() -> int:
    ap = argparse.ArgumentParser(description="ALETHEIA IV Zero-Shared-Code Independent Verifier")
    ap.add_argument("--zip", required=True, type=Path)
    ap.add_argument("--hybrid-sig", type=Path, default=None)
    ap.add_argument("--trust-anchor", type=Path, default=None)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args()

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
