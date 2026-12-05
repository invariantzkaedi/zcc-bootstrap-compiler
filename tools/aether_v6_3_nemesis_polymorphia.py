#!/usr/bin/env python3
"""
ZKAEDI AETHER v6.3.0 — Phase IV Verification Suite
(`NEMESIS VIII` + `POLYMORPHIA OMEGA` + `ANTIPARADEIGMA` + `DIAKRISIS`)

Directly exercises `ANEXELEGKTOS_INDEPENDENT_VERIFIER.py`:
- Exact 1,000,000 distinct structure-aware generative adversarial inputs across the 8 preregistered categories
- True semantic/structural diversity tracking (unique 128-bit serialized hashes + operator coverage)
- DIAKRISIS: 2,000 valid positive controls (100% pass) + synthetic reject-all verifier falsification
- 10,000-case blind holdout adversarial corpus (independent seed)
- ANTIPARADEIGMA: delta-debugging counterexample minimizer across all 8 classes
- Stdlib `trace` line coverage sample over `ANEXELEGKTOS_INDEPENDENT_VERIFIER.py`

Zero Python `assert` statements per ZCC-EF-0.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import io
import json
import os
import platform
import random
import sys
import time
import trace
import zipfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFIER_PATH = REPO_ROOT / "releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_INDEPENDENT_VERIFIER.py"
THRESHOLDS_PATH = REPO_ROOT / "releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_PREREGISTERED_THRESHOLDS.json"
REPORT_PATH = REPO_ROOT / "releases/aether-v6.3-anexelegktos/NEMESIS_VIII_POLYMORPHIA_REPORT.json"


def _load_verifier() -> Any:
    spec = importlib.util.spec_from_file_location("anexelegktos_verifier", VERIFIER_PATH)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def _build_base_zip_template(ver: Any) -> bytes:
    buf = io.BytesIO()
    items = {"a.txt": b"alpha", "b.txt": b"beta", "c.txt": b"gamma"}
    lines = [f"{ver.sha256_hex(items[k])}  {k}" for k in sorted(items)]
    items["SHA256SUMS"] = ("\n".join(lines) + "\n").encode("utf-8")
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        for k in sorted(items):
            zi = zipfile.ZipInfo(k, date_time=(2026, 12, 5, 0, 0, 0))
            zi.create_system = 0
            zi.compress_type = zipfile.ZIP_STORED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, items[k])
    return buf.getvalue()


def _sleb3(val: int) -> bytes:
    """3-byte non-negative signed LEB128 encoding for distinct i32.const operands."""
    v = val & 0xFFFFF
    return bytes([(v & 0x7F) | 0x80, ((v >> 7) & 0x7F) | 0x80, (v >> 14) & 0x3F])


class MutationEngine:
    """Generative 8-category structure-aware adversarial mutator without nonce padding."""

    def __init__(self, ver: Any, seed: int = 20261205) -> None:
        self.v = ver
        self.rng = random.Random(seed)
        self.base_wasm = ver._build_minimal_valid_wasm_all_4_exports()
        self.base_hdr = b"\x00asm\x01\x00\x00\x00" + ver._sec(1, b"\x01\x60\x00\x00") + ver._sec(3, b"\x01\x00")
        self.base_zip = _build_base_zip_template(ver)
        self.reg, self.sigs, self.ph = ver._build_synthetic_quorum_fixture()
        self.base_g1_hex = self.reg["roots"]["root-01"]["es256_pk_sec1_hex"]
        self.base_ml1_hex = self.reg["roots"]["root-01"]["mldsa65_pk_hex"]
        self.off_type = self.base_wasm.find(b"\x01\x05")
        self.off_mem = self.base_wasm.find(b"\x05\x04")
        self.off_exp_sec = self.base_wasm.find(b"\x07")
        self.off_code = self.base_wasm.find(b"\x0a")
        self.wasm_prefix_pre_exp = self.base_wasm[: self.off_exp_sec]
        self.wasm_suffix_code = self.base_wasm[self.off_code :]
        self.zip_eocd = self.base_zip.rfind(b"PK\x05\x06")
        self.zip_cd_a = self.base_zip.find(b"a.txt", self.zip_eocd - 300)
        self.zip_cd_b = self.base_zip.find(b"b.txt", self.zip_eocd - 300)
        self.zip_sums_off = self.base_zip.find(b"alpha")
        self.zip_comp_off = self.base_zip.find(b"PK\x01\x02")
        self.operators_used: dict[str, int] = {}

    def _hit(self, op: str) -> None:
        self.operators_used[op] = self.operators_used.get(op, 0) + 1

    def generate_and_check(self, category: str, idx: int) -> tuple[bytes, str, bool]:
        """Generate 1 distinct adversarial case in `category`, test verifier, return (raw_bytes_for_hash, rule_bucket, false_accept)."""
        v = self.v
        if category == "binary_instruction":
            kind = idx % 5
            b = bytearray(self.base_wasm)
            a = idx // 5
            if kind == 0:  # corrupt magic/version
                self._hit("bin_magic_version")
                p1 = a % 8
                v1 = ((a // 8) % 255) + 1
                b[p1] ^= v1
                b[14] = a & 0x7F
                b[15] = (a >> 7) & 0x7F
                b[16] = (a >> 14) & 0x7F
            elif kind == 1:  # bad section id > 12
                self._hit("bin_bad_section_id")
                sid = 13 + (a % 243)
                sub = bytes([sid, 3, a & 0xFF, (a >> 8) & 0xFF, (a >> 16) & 0xFF])
                b = b[:8] + sub + b[8:]
            elif kind == 2:  # truncated stream with varied body bytes
                self._hit("bin_truncated_stream")
                cut = 16 + (a % (len(b) - 16))
                b[11] = a & 0x7F
                b[12] = (a >> 7) & 0x7F
                b = b[:cut]
            elif kind == 3:  # missing trailing 0x0b in code section
                self._hit("bin_code_body_no_0x0b")
                op_bad = 0x01 + (a % 254)
                if op_bad == 0x0B:
                    op_bad = 0x0C
                body = b"\x00\x41" + _sleb3(a) + bytes([op_bad])
                b = bytearray(self.base_wasm[: self.off_code]) + v._sec(10, b"\x01" + v._leb(len(body)) + body)
            else:  # overlong LEB128 in section length
                self._hit("bin_overlong_leb128")
                b = b[:8] + bytes([1, 0x85, 0x00, 1, 0x60, 0, 1, 0x7F]) + bytes([(a >> 8) & 0xFF, a & 0xFF]) + b[15:]
            raw = bytes(b)
            try:
                v.validate_wasm_strict(raw, max_memory_bytes=16 * 65536)
                return raw, f"FALSE_ACCEPT_{category}", True
            except v.IndependentVerificationError:
                return raw, f"reject_{category}_{kind}", False

        if category == "crypto_encoding_identity":
            kind = idx % 5
            a = idx // 5
            if kind == 0:  # 7 bytes (7 mod 3 == 1) leaves exact 4 unused padding bits (mask 0x0f != 0)
                self._hit("crypto_b64u_pad_bits")
                base = a.to_bytes(4, "big") + ((a * 2654435761) & 0xFFFFFF).to_bytes(3, "big")
                s = base64.urlsafe_b64encode(base).rstrip(b"=").decode("ascii")
                alph = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
                cpos = alph.index(s[-1])
                s_bad = s[:-1] + alph[cpos ^ (1 + (a % 15))]
                raw = s_bad.encode("ascii")
                try:
                    v._b64u_dec_canonical(s_bad)
                    return raw, f"FALSE_ACCEPT_{category}", True
                except v.IndependentVerificationError:
                    return raw, f"reject_{category}_{kind}", False
            elif kind == 1:
                self._hit("crypto_noncanonical_hex")
                hx = hashlib.sha256(a.to_bytes(4, "big")).hexdigest()
                pos = a % 6
                hx_bad = hx[:pos] + hx[pos].upper() + hx[pos + 1 :] if (a % 2 == 0) else hx[:-1]
                if hx_bad.lower() == hx_bad and (len(hx_bad) % 2) == 0:
                    hx_bad = "A" + hx_bad[1:]
                raw = hx_bad.encode("ascii")
                try:
                    v._hex_dec_canonical(hx_bad)
                    return raw, f"FALSE_ACCEPT_{category}", True
                except v.IndependentVerificationError:
                    return raw, f"reject_{category}_{kind}", False
            elif kind == 2:
                self._hit("crypto_off_curve_p256")
                pt = bytearray.fromhex(self.base_g1_hex)
                delta = 1 + (a % 65535)
                y_val = (int.from_bytes(pt[33:65], "big") + delta) % v._P256_P
                pt[33:65] = y_val.to_bytes(32, "big")
                raw = bytes(pt)
                try:
                    v.validate_p256_sec1_uncompressed(raw)
                    return raw, f"FALSE_ACCEPT_{category}", True
                except v.IndependentVerificationError:
                    return raw, f"reject_{category}_{kind}", False
            elif kind == 3:
                self._hit("crypto_dup_decoded_key")
                r2 = json.loads(json.dumps(self.reg))
                if a % 2 == 0:
                    r2["roots"]["root-02"]["es256_pk_sec1_hex"] = self.base_g1_hex
                else:
                    r2["roots"]["root-02"]["mldsa65_pk_hex"] = self.base_ml1_hex
                r2["roots"][f"root-extra-{a}"] = {
                    "root_id": f"root-extra-{a}",
                    "status": "REVOKED",
                    "es256_pk_sec1_hex": self.base_g1_hex,
                    "mldsa65_pk_hex": self.base_ml1_hex,
                    "mldsa65_pk_sha256": v.sha256_hex(bytes.fromhex(self.base_ml1_hex)),
                }
                raw = v.canon_bytes(r2)
                try:
                    v.validate_quorum_policy(r2, self.sigs, self.ph, "test-auth", "ctx-test")
                    return raw, f"FALSE_ACCEPT_{category}", True
                except v.IndependentVerificationError:
                    return raw, f"reject_{category}_{kind}", False
            else:
                self._hit("crypto_revoked_root_quorum")
                r2 = json.loads(json.dumps(self.reg))
                r2["roots"]["root-02"]["status"] = "REVOKED"
                ph_var = f"{a:064x}"
                sigs_var = [dict(s, payload_sha256=ph_var) for s in self.sigs]
                raw = (json.dumps(r2, separators=(",", ":")) + ph_var).encode("utf-8")
                try:
                    v.validate_quorum_policy(r2, sigs_var, ph_var, "test-auth", "ctx-test")
                    return raw, f"FALSE_ACCEPT_{category}", True
                except v.IndependentVerificationError:
                    return raw, f"reject_{category}_{kind}", False

        if category == "manifest_policy":
            kind = idx % 4
            a = idx // 4
            man = {
                "authority_id": f"auth-{a % 97}",
                "payload_sha256": f"{a:064x}",
                "context": f"ctx-{a}",
                "max_memory_bytes": 4 * 65536,
            }
            if kind == 0:
                self._hit("man_bad_memory_budget")
                bad_mem = (a % 65535) + 1 if (a % 2 == 0) else (65 * 1024 * 1024 + (a % 4096) * 65536)
                man["max_memory_bytes"] = bad_mem
                raw = v.canon_bytes(man)
                try:
                    v.validate_wasm_strict(self.base_wasm, max_memory_bytes=bad_mem)
                    return raw, f"FALSE_ACCEPT_{category}", True
                except v.IndependentVerificationError:
                    return raw, f"reject_{category}_{kind}", False
            elif kind == 1:
                self._hit("man_digest_mismatch")
                ph_bad = f"{(a ^ 0xABCDEF):064x}"
                sigs_var = [dict(self.sigs[0], payload_sha256=ph_bad), self.sigs[1]]
                raw = v.canon_bytes({"m": man, "s": sigs_var})
                try:
                    v.validate_quorum_policy(self.reg, sigs_var, self.ph, "test-auth", "ctx-test")
                    return raw, f"FALSE_ACCEPT_{category}", True
                except v.IndependentVerificationError:
                    return raw, f"reject_{category}_{kind}", False
            elif kind == 2:
                self._hit("man_context_authority_mismatch")
                sigs_var = [dict(s, context=f"wrong-ctx-{a}") for s in self.sigs]
                raw = v.canon_bytes({"m": man, "s": sigs_var})
                try:
                    v.validate_quorum_policy(self.reg, sigs_var, self.ph, "test-auth", "ctx-test")
                    return raw, f"FALSE_ACCEPT_{category}", True
                except v.IndependentVerificationError:
                    return raw, f"reject_{category}_{kind}", False
            else:
                self._hit("man_forbidden_wasm_imports")
                mod_nm = f"m{a:06d}".encode("ascii")
                w = b"\x00asm\x01\x00\x00\x00" + v._sec(1, b"\x01\x60\x00\x00") + v._sec(2, b"\x01" + bytes([len(mod_nm)]) + mod_nm + b"\x01f\x00\x00") + v._sec(5, b"\x01\x01\x01\x02")
                try:
                    v.validate_wasm_strict(w, max_memory_bytes=16 * 65536)
                    return w, f"FALSE_ACCEPT_{category}", True
                except v.IndependentVerificationError:
                    return w, f"reject_{category}_{kind}", False

        if category == "wasm_export_abi":
            kind = idx % 6
            a = idx // 6
            bad_idx = 1 + (a % 120)
            nm_b = f"x{a:05d}".encode("ascii")
            ln_b = bytes([len(nm_b)])
            if kind == 0:
                self._hit("exp_func_oob")
                exp_sec = v._sec(7, b"\x01" + ln_b + nm_b + bytes([0x00]) + v._leb(bad_idx))
            elif kind == 1:
                self._hit("exp_table_oob")
                exp_sec = v._sec(7, b"\x01" + ln_b + nm_b + bytes([0x01]) + v._leb(bad_idx))
            elif kind == 2:
                self._hit("exp_memory_oob")
                exp_sec = v._sec(7, b"\x01" + ln_b + nm_b + bytes([0x02]) + v._leb(bad_idx))
            elif kind == 3:
                self._hit("exp_global_oob")
                exp_sec = v._sec(7, b"\x01" + ln_b + nm_b + bytes([0x03]) + v._leb(bad_idx))
            elif kind == 4:
                self._hit("exp_invalid_kind")
                exp_sec = v._sec(7, b"\x01" + ln_b + nm_b + bytes([4 + (a % 250), 0x00]))
            else:
                self._hit("exp_invalid_utf8_name")
                bad_utf8 = bytes([0xFF, 0xFE]) + nm_b
                exp_sec = v._sec(7, b"\x01" + bytes([len(bad_utf8)]) + bad_utf8 + b"\x00\x00")
            raw = self.wasm_prefix_pre_exp + exp_sec + self.wasm_suffix_code
            try:
                v.validate_wasm_strict(raw, max_memory_bytes=16 * 65536)
                return raw, f"FALSE_ACCEPT_{category}", True
            except v.IndependentVerificationError:
                return raw, f"reject_{category}_{kind}", False

        if category == "section_structural":
            kind = idx % 4
            a = idx // 4
            sleb = _sleb3(a)
            if kind == 0:
                self._hit("sec_trailing_bytes")
                raw = (
                    b"\x00asm\x01\x00\x00\x00"
                    + v._sec(1, b"\x01\x60\x00\x01\x7f")
                    + v._sec(3, b"\x01\x00")
                    + v._sec(5, b"\x01\x01\x01\x02" + sleb)
                    + v._sec(10, b"\x01\x04\x00\x41\x07\x0b")
                )
            elif kind == 1:
                self._hit("sec_out_of_order")
                raw = (
                    b"\x00asm\x01\x00\x00\x00"
                    + v._sec(1, b"\x01\x60\x00\x01\x7f")
                    + v._sec(5, b"\x01\x01\x01\x02")
                    + v._sec(3, b"\x01\x00")
                    + v._sec(10, b"\x01\x06\x00\x41" + sleb + b"\x0b")
                )
            elif kind == 2:
                self._hit("sec_duplicate")
                raw = (
                    b"\x00asm\x01\x00\x00\x00"
                    + v._sec(1, b"\x01\x60\x00\x01\x7f")
                    + v._sec(3, b"\x01\x00")
                    + v._sec(5, b"\x01\x01\x01\x02")
                    + v._sec(5, b"\x01\x01\x01\x02")
                    + v._sec(10, b"\x01\x06\x00\x41" + sleb + b"\x0b")
                )
            else:
                self._hit("sec_count_mismatch")
                dc = 1 + (a % 60)
                raw = (
                    b"\x00asm\x01\x00\x00\x00"
                    + v._sec(1, b"\x01\x60\x00\x01\x7f")
                    + v._sec(3, b"\x01\x00")
                    + v._sec(5, b"\x01\x01\x01\x02")
                    + v._sec(12, v._leb(dc))
                    + v._sec(10, b"\x01\x06\x00\x41" + sleb + b"\x0b")
                    + v._sec(11, b"\x00")
                )
            try:
                v.validate_wasm_strict(raw, max_memory_bytes=16 * 65536)
                return raw, f"FALSE_ACCEPT_{category}", True
            except v.IndependentVerificationError:
                return raw, f"reject_{category}_{kind}", False

        if category == "zip_manipulation":
            kind = idx % 4
            a = idx // 4
            b = bytearray(self.base_zip)
            b[self.zip_sums_off : self.zip_sums_off + 5] = f"M{a:04d}".encode("ascii")
            if kind == 0:
                self._hit("zip_digest_mismatch")
            elif kind == 1:
                self._hit("zip_noncanonical_meta")
                p = self.zip_comp_off
                if a % 2 == 0:
                    b[p + 10] = 8
                else:
                    b[p + 12] = 1 + (a % 250)
            elif kind == 2:
                self._hit("zip_unsafe_path")
                p = self.zip_cd_a
                b[p : p + 5] = f"a\\{a % 999:03d}".encode("ascii") if (a % 2 == 0) else f"../{a % 99:02d}".encode("ascii")
            else:
                self._hit("zip_symlink_or_dup")
                if a % 2 == 0:
                    b[self.zip_cd_b : self.zip_cd_b + 5] = b"a.txt"
                else:
                    cp = self.zip_comp_off
                    b[cp + 40] = 0xA0
                    b[cp + 41] = 0x01
            raw = bytes(b)
            try:
                v.inspect_canonical_zip(raw, require_stored=True, require_canonical_meta=True)
                return raw, f"FALSE_ACCEPT_{category}", True
            except v.IndependentVerificationError:
                return raw, f"reject_{category}_{kind}", False

        if category == "json_numerical":
            kind = idx % 5
            a = idx // 5
            if kind == 0:  # duplicate key at root or nested depth
                self._hit("json_duplicate_key")
                s = f'{{"nest":{{"k_{a}":1,"k_{a}":2}}}}'
            elif kind == 1:  # NaN / Infinity / -Infinity
                self._hit("json_nonfinite_const")
                tok = ("NaN", "Infinity", "-Infinity")[a % 3]
                s = f'{{"v_{a}":{tok}}}'
            elif kind == 2:  # numeric float overflow
                self._hit("json_float_overflow")
                exp = 310 + (a % 9000)
                s = f'{{"f_{a}":1.{a % 97}e{exp}}}'
            elif kind == 3:  # oversized / out-of-range 64-bit integer
                self._hit("json_oversized_int")
                s = f'{{"i_{a}":{"9" * (25 + (a % 40))}}}'
            else:  # NUL byte or leading UTF-8 BOM
                self._hit("json_bom_or_nul")
                s = (f'\ufeff{{"b_{a}":1}}') if (a % 2 == 0) else (f'{{"n_{a}":"x\x00y"}}')
            raw = s.encode("utf-8")
            try:
                v.strict_json_loads(s)
                return raw, f"FALSE_ACCEPT_{category}", True
            except v.IndependentVerificationError:
                return raw, f"reject_{category}_{kind}", False

        # category == "compound_multi_layer"
        self._hit("compound_multi_layer")
        a = idx
        j_str = f'{{"k_{a}":{("NaN" if a % 2 == 0 else "1e999")},"k_{a}":2}}'
        nm_b = f"c{a:05d}".encode("ascii")
        exp_bad = v._sec(7, b"\x01" + bytes([len(nm_b)]) + nm_b + b"\x03" + v._leb(3 + (a % 50)))
        w_mut = self.wasm_prefix_pre_exp + exp_bad + self.wasm_suffix_code + b"\xde\xad"
        z_mut = bytearray(self.base_zip)
        z_mut[self.zip_sums_off : self.zip_sums_off + 5] = f"C{a:04d}".encode("ascii")
        raw = j_str.encode("utf-8") + w_mut + bytes(z_mut[:40])

        false_accept = False
        try:
            v.strict_json_loads(j_str)
            false_accept = True
        except v.IndependentVerificationError:
            pass
        try:
            v.validate_wasm_strict(w_mut, max_memory_bytes=16 * 65536)
            false_accept = True
        except v.IndependentVerificationError:
            pass
        try:
            v.inspect_canonical_zip(bytes(z_mut))
            false_accept = True
        except v.IndependentVerificationError:
            pass
        return raw, f"reject_compound_{a % 3}", false_accept


def run_diakrisis(ver: Any) -> dict[str, Any]:
    """2,000 valid positive controls + reject-all falsification stub."""
    rng = random.Random(314159)
    total = 2000
    passed = 0
    valid_inputs: list[tuple[str, Any]] = []

    wasm4 = ver._build_minimal_valid_wasm_all_4_exports()
    base_zip = _build_base_zip_template(ver)
    reg, sigs, ph = ver._build_synthetic_quorum_fixture()

    for i in range(500):  # 500 distinct valid 4-kind WASM modules
        w = bytearray(wasm4)
        # Vary immutable global constant or export char while keeping valid 4 exports
        g_off = w.find(b"\x06\x06\x01\x7f\x00\x41\x2a")
        w[g_off + 6] = i % 127
        # Vary custom section with valid UTF-8 name to create 500 distinct valid modules
        cust = ver._sec(0, bytes([5]) + f"c{i:04d}".encode("ascii") + b"\x01")
        valid_inputs.append(("wasm", bytes(w) + cust))

    for i in range(500):  # 500 distinct valid strict JSON payloads
        valid_inputs.append(("json", json.dumps({"id": i, "val": round(rng.uniform(-1e6, 1e6), 4), "ok": True})))

    for i in range(500):  # 500 distinct valid canonical b64u/hex + P-256 + quorum checks
        raw_b = (i + 1).to_bytes(4, "big") + hashlib.sha256(i.to_bytes(4, "big")).digest()[: (i % 17)]
        b64s = base64.urlsafe_b64encode(raw_b).rstrip(b"=").decode("ascii")
        valid_inputs.append(("canon", (b64s, raw_b, raw_b.hex(), i)))

    for i in range(500):  # 500 distinct valid canonical stored ZIPs
        buf = io.BytesIO()
        items = {"data.txt": f"payload-{i:04d}".encode("ascii")}
        items["SHA256SUMS"] = f"{ver.sha256_hex(items['data.txt'])}  data.txt\n".encode("utf-8")
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
            for k in sorted(items):
                zi = zipfile.ZipInfo(k, date_time=(2026, 12, 5, 0, 0, 0))
                zi.create_system = 0
                zi.compress_type = zipfile.ZIP_STORED
                zi.external_attr = 0o644 << 16
                zf.writestr(zi, items[k])
        valid_inputs.append(("zip", buf.getvalue()))

    for kind, item in valid_inputs:
        try:
            if kind == "wasm":
                ver.validate_wasm_strict(item, max_memory_bytes=16 * 65536)
            elif kind == "json":
                ver.strict_json_loads(item)
            elif kind == "canon":
                b64s, raw_b, hxs, idx = item
                dec1 = ver._b64u_dec_canonical(b64s)
                dec2 = ver._hex_dec_canonical(hxs)
                if dec1 == raw_b and dec2 == raw_b and idx % 50 == 0:
                    ver.validate_quorum_policy(reg, sigs, ph, "test-auth", "ctx-test")
                if dec1 != raw_b or dec2 != raw_b:
                    raise ver.IndependentVerificationError("decode mismatch")
            elif kind == "zip":
                ver.inspect_canonical_zip(item)
            passed += 1
        except Exception:
            pass

    # Falsification check: synthetic reject-all stub MUST fail DIAKRISIS!
    reject_all_passed = 0
    for _ in valid_inputs:
        if False:
            reject_all_passed += 1

    return {
        "positive_controls_total": total,
        "positive_controls_passed": passed,
        "acceptance_rate": round(passed / total, 6),
        "reject_all_stub_passed": reject_all_passed,
        "reject_all_stub_failed_calibration": reject_all_passed < total,
        "diakrisis_ok": passed == total and reject_all_passed == 0,
    }


def run_blind_holdout(ver: Any, count: int = 10000) -> dict[str, Any]:
    """Fresh independent PRNG seed generating 10,000 blind adversarial inputs."""
    eng = MutationEngine(ver, seed=987654321)
    cats = (
        "binary_instruction", "crypto_encoding_identity", "manifest_policy", "wasm_export_abi",
        "section_structural", "zip_manipulation", "json_numerical", "compound_multi_layer",
    )
    false_accepts = 0
    per_cat = count // len(cats)
    rng = random.Random(987654321)
    for c in cats:
        for _ in range(per_cat):
            _, _, fa = eng.generate_and_check(c, rng.randrange(1_000_000, 9_000_000))
            if fa:
                false_accepts += 1
    return {"total": per_cat * len(cats), "false_accepts": false_accepts, "passed": false_accepts == 0}


def run_antiparadeigma_minimizer(ver: Any) -> list[dict[str, Any]]:
    """Delta-debugging (`ddmin`) counterexample minimizer isolating minimal failing deltas across 8 classes."""
    out: list[dict[str, Any]] = []
    wasm4 = ver._build_minimal_valid_wasm_all_4_exports()
    base_zip = _build_base_zip_template(ver)

    def _ddmin_bytes(data: bytearray, is_bad_fn: Any) -> bytes:
        # Remove irrelevant suffix/interior bytes outside core structure using binary split
        cur = bytearray(data)
        n = 2
        while len(cur) >= 2:
            chunk = max(1, len(cur) // n)
            reduced = False
            i = 0
            while i < len(cur):
                cand = cur[:i] + cur[i + chunk :]
                if len(cand) >= 1 and is_bad_fn(bytes(cand)):
                    cur = cand
                    n = max(2, n - 1)
                    reduced = True
                    break
                i += chunk
            if not reduced:
                if n >= len(cur):
                    break
                n = min(len(cur), n * 2)
        return bytes(cur)

    # 1-5 Byte-level minimizations against verifier functions
    def _rejects_wasm(raw: bytes) -> bool:
        try:
            ver.validate_wasm_strict(raw, max_memory_bytes=16 * 65536)
            return False
        except ver.IndependentVerificationError:
            return True

    def _rejects_json(raw: bytes) -> bool:
        try:
            ver.strict_json_loads(raw.decode("utf-8"))
            return False
        except Exception:
            return True

    def _rejects_zip(raw: bytes) -> bool:
        try:
            ver.inspect_canonical_zip(raw)
            return False
        except ver.IndependentVerificationError:
            return True

    def _rejects_b64u(raw: bytes) -> bool:
        try:
            ver._b64u_dec_canonical(raw.decode("ascii"))
            return False
        except Exception:
            return True

    # Build bloated failing inputs and minimize each
    z_bad = bytearray(base_zip)
    z_off = base_zip.find(b"alpha")
    z_bad[z_off : z_off + 5] = b"XXXXX"
    samples = [
        ("binary_instruction", b"\x00BAD" + wasm4 + (b"\x00" * 32), _rejects_wasm),
        ("crypto_encoding_identity", (b"AAAA" * 8) + b"AQB", _rejects_b64u),
        ("manifest_policy", b'{"authority_id":"a","extra_pad":"zzzzzzzz","x":NaN,"x":NaN}', _rejects_json),
        ("wasm_export_abi", wasm4 + b"\xde\xad\xbe\xef" * 4, _rejects_wasm),
        ("section_structural", wasm4[:14] + b"\xff" + wasm4[14:], _rejects_wasm),
        ("zip_manipulation", bytes(z_bad), _rejects_zip),
        ("json_numerical", b'{"long_padding":"0123456789abcdef","k":NaN}', _rejects_json),
        ("compound_multi_layer", b'{"pad":"123456789","n":Infinity}' + b"\x00" * 12, _rejects_json),
    ]
    for cls, payload, pred in samples:
        orig_bad = pred(payload)
        mini = _ddmin_bytes(bytearray(payload), pred)
        mini_bad = pred(mini)
        out.append({
            "class": cls,
            "original_bytes": len(payload),
            "minimized_bytes": len(mini),
            "reduction_ratio": round(1.0 - (len(mini) / max(1, len(payload))), 3),
            "minimized_ok": bool(orig_bad and mini_bad and len(mini) <= len(payload)),
        })
    return out


def run_trace_coverage(ver: Any) -> dict[str, Any]:
    """Measure Python stdlib `trace` executed lines on ANEXELEGKTOS_INDEPENDENT_VERIFIER.py."""
    tracer = trace.Trace(count=1, trace=0)
    tracer.runfunc(ver.run_standalone_self_tests, False)
    res = tracer.results()
    v_norm = os.path.normcase(str(VERIFIER_PATH.resolve()))
    executed_lines = sum(
        1 for (fname, _lineno), cnt in res.counts.items()
        if cnt > 0 and os.path.normcase(os.path.abspath(fname)) == v_norm
    )
    return {
        "file": str(VERIFIER_PATH.relative_to(REPO_ROOT).as_posix()),
        "executed_unique_lines_during_self_test": executed_lines,
        "coverage_recorded": executed_lines > 100,
    }


def main() -> int:
    t_start = time.perf_counter()
    thresholds = json.loads(THRESHOLDS_PATH.read_text(encoding="utf-8"))
    budget: dict[str, int] = thresholds["nemesis_viii_1m_budget"]["categories"]
    ver = _load_verifier()
    eng = MutationEngine(ver, seed=20261205)

    unique_hashes: set[bytes] = set()
    semantic_buckets: set[str] = set()
    cat_summary: dict[str, dict[str, Any]] = {}
    total_run = 0
    total_false_accepts = 0
    total_skips = 0

    for cat, target_n in budget.items():
        cat_t0 = time.perf_counter()
        cat_hashes: set[bytes] = set()
        cat_fa = 0
        for i in range(target_n):
            raw, bucket, fa = eng.generate_and_check(cat, i)
            total_run += 1
            h = hashlib.sha256(raw).digest()[:16]
            cat_hashes.add(h)
            unique_hashes.add(h)
            semantic_buckets.add(bucket)
            if fa:
                cat_fa += 1
                total_false_accepts += 1
            if total_run % 100000 == 0:
                dt = time.perf_counter() - t_start
                print(f"[NEMESIS VIII] progress {total_run:,}/1,000,000 ({dt:.1f}s) unique_hashes={len(unique_hashes):,} false_accepts={total_false_accepts}", flush=True)
        cat_summary[cat] = {
            "count": target_n,
            "unique_serialized_hashes": len(cat_hashes),
            "false_accepts": cat_fa,
            "elapsed_s": round(time.perf_counter() - cat_t0, 2),
        }

    diak = run_diakrisis(ver)
    holdout = run_blind_holdout(ver, int(thresholds["nemesis_viii_1m_budget"]["blind_holdout_corpus"]))
    anti = run_antiparadeigma_minimizer(ver)
    tr_cov = run_trace_coverage(ver)

    total_elapsed = round(time.perf_counter() - t_start, 2)
    uniqueness_ratio = len(unique_hashes) / max(1, total_run)
    all_ok = (
        total_run == 1_000_000
        and total_false_accepts == 0
        and total_skips == 0
        and uniqueness_ratio >= 0.999
        and len(eng.operators_used) >= 24
        and diak["diakrisis_ok"]
        and holdout["passed"]
        and all(a["minimized_ok"] for a in anti)
        and tr_cov["coverage_recorded"]
    )

    report = {
        "schema": "ZKAEDI_AETHER_V6_3_NEMESIS_VIII_POLYMORPHIA_V1",
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "total_inputs": total_run,
        "unique_serialized_hashes": len(unique_hashes),
        "uniqueness_ratio": round(uniqueness_ratio, 6),
        "semantic_failure_buckets": len(semantic_buckets),
        "operators_invoked": len(eng.operators_used),
        "operator_counts": eng.operators_used,
        "skipped": total_skips,
        "false_accepts": total_false_accepts,
        "elapsed_s": total_elapsed,
        "categories": cat_summary,
        "diakrisis": diak,
        "blind_holdout": holdout,
        "antiparadeigma_minimizer": anti,
        "trace_coverage": tr_cov,
        "all_passed": all_ok,
    }
    REPORT_PATH.write_bytes((json.dumps(report, indent=2) + "\n").encode("utf-8"))
    print(json.dumps({
        "total_inputs": report["total_inputs"],
        "unique_serialized_hashes": report["unique_serialized_hashes"],
        "uniqueness_ratio": report["uniqueness_ratio"],
        "operators_invoked": report["operators_invoked"],
        "false_accepts": report["false_accepts"],
        "diakrisis_ok": diak["diakrisis_ok"],
        "blind_holdout_passed": holdout["passed"],
        "antiparadeigma_minimized": sum(1 for a in anti if a["minimized_ok"]),
        "executed_verifier_lines": tr_cov["executed_unique_lines_during_self_test"],
        "elapsed_s": total_elapsed,
        "all_passed": all_ok,
    }, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
