#!/usr/bin/env python3
"""
NEMESIS V — Cryptographic KATs, ML-DSA-65 Bidirectional Interop, 8 Malformed .zcar
Containment Controls, and 100,000 Seeded Adversarial Mutations.
Zero Python assert statements per ZCC-EF-0.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import random
import shutil
import subprocess
import sys
import tempfile
import time
import warnings
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "sdk"))

import aether_v6_kleidokrator_ii as k2  # noqa: E402
import aether_v6_1_mnemosyne_v as m5  # noqa: E402
import zcar_sdk as zpy  # noqa: E402

REPORT_PATH = ROOT / "releases" / "aether-v6.1-axiokrator" / "NEMESIS_V_ADVERSARIAL_REPORT.json"
MLDSA65_SPKI_PREFIX = bytes.fromhex("308207b2300b0609608648016503040312038207a100")
P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(msg)


def _node_batch_verify(node_bin: str, ops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    js = r"""
const crypto = require("crypto");
const req = JSON.parse(require("fs").readFileSync(0, "utf8"));
const spkiPrefix = Buffer.from(req.spki_prefix, "hex");
const out = [];
for (const item of req.ops) {
  if (item.kind === "es256") {
    try {
      const pub = crypto.createPublicKey({ key: item.jwk, format: "jwk" });
      const msg = Buffer.from(item.msg_hex, "hex");
      const sig = Buffer.from(item.sig_hex, "hex");
      const ok = crypto.verify("sha256", msg, { key: pub, dsaEncoding: "ieee-p1363" }, sig);
      out.push({ ok });
    } catch (e) {
      out.push({ ok: false, error: e.message });
    }
  } else if (item.kind === "mldsa65_keygen_sign") {
    const { publicKey, privateKey } = crypto.generateKeyPairSync("ml-dsa-65");
    const msg = Buffer.from(item.msg_hex, "hex");
    const ctx = Buffer.from(item.ctx_hex, "hex");
    const sig = crypto.sign(null, msg, { key: privateKey, context: ctx });
    const spki = publicKey.export({ type: "spki", format: "der" });
    const pkRaw = spki.subarray(spki.length - 1952);
    out.push({ pk_hex: pkRaw.toString("hex"), sig_hex: sig.toString("hex") });
  } else if (item.kind === "mldsa65_verify") {
    try {
      const pkRaw = Buffer.from(item.pk_hex, "hex");
      const spki = Buffer.concat([spkiPrefix, pkRaw]);
      const pub = crypto.createPublicKey({ key: spki, format: "der", type: "spki" });
      const msg = Buffer.from(item.msg_hex, "hex");
      const ctx = Buffer.from(item.ctx_hex, "hex");
      const sig = Buffer.from(item.sig_hex, "hex");
      const ok = crypto.verify(null, msg, { key: pub, context: ctx }, sig);
      out.push({ ok });
    } catch (e) {
      out.push({ ok: false, error: e.message });
    }
  }
}
process.stdout.write(JSON.stringify(out));
"""
    res = subprocess.run(
        [node_bin, "-e", js],
        input=json.dumps({"spki_prefix": MLDSA65_SPKI_PREFIX.hex(), "ops": ops}),
        capture_output=True,
        text=True,
        timeout=60,
    )
    require(res.returncode == 0, f"Node crypto oracle failed: {res.stderr}")
    return k2.json_loads_strict(res.stdout)


def run_ecdsa_p256_kat_suite(node_bin: str) -> dict[str, Any]:
    valid_msgs: list[bytes] = []
    valid_sigs: list[bytes] = []
    valid_jwks: list[dict[str, Any]] = []
    node_ops: list[dict[str, Any]] = []

    for i in range(50):
        kp = k2.generate_es256_keypair_jwk()
        msg = hashlib.sha256(f"ZKAEDI-AXIOKRATOR-ECDSA-KAT-{i}".encode("utf-8")).digest() + bytes([i])
        sig = k2.sign_es256_jwk(kp["private_jwk"], msg)
        require(len(sig) == 64, f"Expected 64-byte IEEE-P1363 sig, got {len(sig)}")
        require(k2.verify_es256_jwk_signature(kp["public_jwk"], msg, sig), f"Python verify failed on KAT {i}")
        valid_msgs.append(msg)
        valid_sigs.append(sig)
        valid_jwks.append(kp["public_jwk"])
        node_ops.append({"kind": "es256", "jwk": kp["public_jwk"], "msg_hex": msg.hex(), "sig_hex": sig.hex()})

    # 50 1-bit flipped negatives
    flipped_rejected = 0
    for i in range(50):
        bad = bytearray(valid_sigs[i])
        bad[(i * 7) % 64] ^= 1 << (i % 8)
        bad_bytes = bytes(bad)
        require(not k2.verify_es256_jwk_signature(valid_jwks[i], valid_msgs[i], bad_bytes), f"Python accepted 1-bit flipped sig {i}")
        flipped_rejected += 1
        node_ops.append({"kind": "es256", "jwk": valid_jwks[i], "msg_hex": valid_msgs[i].hex(), "sig_hex": bad_bytes.hex()})

    node_res = _node_batch_verify(node_bin, node_ops)
    for i in range(50):
        require(node_res[i]["ok"] is True, f"Node rejected valid ECDSA KAT {i}: {node_res[i]}")
        require(node_res[50 + i]["ok"] is False, f"Node accepted flipped ECDSA KAT {i}")

    # 8 Boundary & off-curve checks
    ref_jwk, ref_msg, ref_sig = valid_jwks[0], valid_msgs[0], valid_sigs[0]
    order_be = P256_ORDER.to_bytes(32, "big")
    b64u_zero = base64.urlsafe_b64encode(b"\x00" * 32).rstrip(b"=").decode("ascii")
    b64u_one = base64.urlsafe_b64encode(b"\x00" * 31 + b"\x01").rstrip(b"=").decode("ascii")
    boundary_cases = [
        ("zero_r", ref_jwk, b"\x00" * 32 + ref_sig[32:]),
        ("zero_s", ref_jwk, ref_sig[:32] + b"\x00" * 32),
        ("zero_r_and_s", ref_jwk, b"\x00" * 64),
        ("r_ge_order_n", ref_jwk, order_be + ref_sig[32:]),
        ("s_ge_order_n", ref_jwk, ref_sig[:32] + order_be),
        ("truncated_63", ref_jwk, ref_sig[:63]),
        ("overlong_65", ref_jwk, ref_sig + b"\x00"),
        ("off_curve_point_1_1", {**ref_jwk, "x": b64u_one, "y": b64u_one}, ref_sig),
        ("infinity_zero_xy_jwk", {**ref_jwk, "x": b64u_zero, "y": b64u_zero}, ref_sig),
    ]
    for cname, jwk_c, sig_c in boundary_cases:
        try:
            ok = k2.verify_es256_jwk_signature(jwk_c, ref_msg, sig_c)
        except Exception:
            ok = False
        require(not ok, f"Boundary/off-curve check {cname} was NOT rejected!")

    return {
        "valid_kats": 50,
        "one_bit_flipped_rejected": flipped_rejected,
        "boundary_and_offcurve_rejected": len(boundary_cases),
        "cross_verified_node_crypto": True,
        "verdict": "PASS",
    }


def run_mldsa65_kat_suite(node_bin: str) -> dict[str, Any]:
    rounds = []
    wasm_verify_reqs = []
    node_verify_reqs = []
    node_keygen_ops = []

    for r in range(5):
        pk, sk = k2.keygen_mldsa65_wasm()
        msg = hashlib.sha256(f"MLDSA65-KAT-MSG-{r}".encode("utf-8")).digest() * 2
        ctx = f"ZKAEDI-MLDSA65-CTX-{r}".encode("utf-8")
        sig = k2.sign_mldsa65_wasm(sk, msg, ctx)

        bad_sig = bytearray(sig)
        bad_sig[r * 111 + 17] ^= 0x01
        bad_sig_b = bytes(bad_sig)
        wrong_ctx = ctx + b"-WRONG"

        wasm_verify_reqs.extend([
            {"op": "verify", "pk": pk.hex(), "sig": sig.hex(), "msg": msg.hex(), "ctx": ctx.hex()},
            {"op": "verify", "pk": pk.hex(), "sig": bad_sig_b.hex(), "msg": msg.hex(), "ctx": ctx.hex()},
            {"op": "verify", "pk": pk.hex(), "sig": sig.hex(), "msg": msg.hex(), "ctx": wrong_ctx.hex()},
        ])
        node_verify_reqs.extend([
            {"kind": "mldsa65_verify", "pk_hex": pk.hex(), "sig_hex": sig.hex(), "msg_hex": msg.hex(), "ctx_hex": ctx.hex()},
            {"kind": "mldsa65_verify", "pk_hex": pk.hex(), "sig_hex": bad_sig_b.hex(), "msg_hex": msg.hex(), "ctx_hex": ctx.hex()},
            {"kind": "mldsa65_verify", "pk_hex": pk.hex(), "sig_hex": sig.hex(), "msg_hex": msg.hex(), "ctx_hex": wrong_ctx.hex()},
        ])
        node_keygen_ops.append({"kind": "mldsa65_keygen_sign", "msg_hex": msg.hex(), "ctx_hex": ctx.hex()})
        rounds.append({"round": r, "pk": pk, "sig": sig, "bad_sig": bad_sig_b, "msg": msg, "ctx": ctx})

    wasm_res = k2.mldsa65_wasm_batch(wasm_verify_reqs)
    node_res = _node_batch_verify(node_bin, node_verify_reqs)
    node_kg = _node_batch_verify(node_bin, node_keygen_ops)

    # Reverse interop: verify Node-generated ml-dsa-65 signatures inside ZCC-WASM!
    reverse_reqs = []
    for r in range(5):
        base = r * 3
        require(wasm_res[base]["valid"] is True, f"ZCC-WASM rejected valid own ML-DSA-65 sig round {r}")
        require(wasm_res[base + 1]["valid"] is False, f"ZCC-WASM accepted bit-flipped sig round {r}")
        require(wasm_res[base + 2]["valid"] is False, f"ZCC-WASM accepted wrong context round {r}")

        require(node_res[base]["ok"] is True, f"Node OpenSSL3.5 rejected ZCC-WASM ML-DSA-65 sig round {r}")
        require(node_res[base + 1]["ok"] is False, f"Node accepted bit-flipped sig round {r}")
        require(node_res[base + 2]["ok"] is False, f"Node accepted wrong context round {r}")

        rnd_info = rounds[r]
        ossl_ok = k2.openssl_verify_mldsa65(rnd_info["pk"], rnd_info["sig"], rnd_info["msg"], rnd_info["ctx"])
        if ossl_ok is not None:
            require(ossl_ok is True, f"ctypes OpenSSL verify failed round {r}")
            require(k2.openssl_verify_mldsa65(rnd_info["pk"], rnd_info["bad_sig"], rnd_info["msg"], rnd_info["ctx"]) is False, f"ctypes OpenSSL accepted bad sig round {r}")

        reverse_reqs.append({
            "op": "verify",
            "pk": node_kg[r]["pk_hex"],
            "sig": node_kg[r]["sig_hex"],
            "msg": rnd_info["msg"].hex(),
            "ctx": rnd_info["ctx"].hex(),
        })

    rev_res = k2.mldsa65_wasm_batch(reverse_reqs)
    for r, rr in enumerate(rev_res):
        require(rr["valid"] is True, f"ZCC-WASM failed reverse interop verify on Node ML-DSA-65 round {r}")

    return {
        "seeded_rounds": 5,
        "python_keygen_to_wasm_sign_to_node_verify": "5/5 PASS",
        "node_keygen_sign_to_wasm_verify": "5/5 PASS",
        "bitflip_and_wrong_context_rejected": "10/10 PASS",
        "verdict": "PASS",
    }


def _rewrite_zcar_zip(src_entries: dict[str, bytes], out_path: Path, *, mode: str = "stored", symlink_name: str | None = None, dup_name: str | None = None) -> None:
    comp = zipfile.ZIP_DEFLATED if mode == "deflated" else zipfile.ZIP_STORED
    with zipfile.ZipFile(out_path, "w", compression=comp) as zf:
        for k in sorted(src_entries):
            zi = zipfile.ZipInfo(k, date_time=(2026, 12, 5, 0, 0, 0))
            zi.compress_type = comp
            zi.external_attr = (0o120777 << 16) if k == symlink_name else (0o644 << 16)
            zf.writestr(zi, src_entries[k])
        if dup_name is not None:
            zi2 = zipfile.ZipInfo(dup_name, date_time=(2026, 12, 5, 0, 0, 0))
            zi2.compress_type = zipfile.ZIP_STORED
            zf.writestr(zi2, src_entries[dup_name])


def _resum_entries(entries: dict[str, bytes]) -> dict[str, bytes]:
    out = {k: v for k, v in entries.items() if k != "SHA256SUMS"}
    sums = "\n".join(f"{hashlib.sha256(out[k]).hexdigest()}  {k}" for k in sorted(out)) + "\n"
    out["SHA256SUMS"] = sums.encode("utf-8")
    return out


def run_malformed_zcar_controls() -> dict[str, Any]:
    anchor = k2.json_loads_strict((ROOT / "releases" / "aether-v6.0-autokrator" / "QUALIFICATION_ROOT_ANCHOR.json").read_text(encoding="utf-8"))
    base_bundle = zpy.load_zcar_container(ROOT / "cartridges" / "aether_vec_fma_v1.zcar")
    base_entries = dict(base_bundle["entries"])
    # Verify baseline cartridge first!
    zpy.verify_zcar_bundle(ROOT / "cartridges" / "aether_vec_fma_v1.zcar", anchor)

    work = Path(tempfile.mkdtemp(prefix="nemesis_zcar_nc_"))
    controls: dict[str, dict[str, Any]] = {}
    try:
        def expect_reject(cid: str, path: Path) -> None:
            rejected = False
            reason = ""
            try:
                zpy.verify_zcar_bundle(path, anchor)
            except Exception as exc:
                rejected = True
                reason = str(exc)
            require(rejected, f"Malformed .zcar control {cid} was NOT rejected!")
            controls[cid] = {"rejected": True, "reason": reason[:180]}

        # 1. Path traversal
        p1 = work / "nc1_traversal.zcar"
        e1 = dict(base_entries)
        e1["../evil.txt"] = b"pwn"
        _rewrite_zcar_zip(_resum_entries(e1), p1)
        expect_reject("nc1_path_traversal", p1)

        # 2. Symlink entry
        p2 = work / "nc2_symlink.zcar"
        _rewrite_zcar_zip(base_entries, p2, symlink_name="vectors.json")
        expect_reject("nc2_symlink_entry", p2)

        # 3. Missing required entry (vectors.json)
        p3 = work / "nc3_missing.zcar"
        e3 = {k: v for k, v in base_entries.items() if k != "vectors.json"}
        _rewrite_zcar_zip(_resum_entries(e3), p3)
        expect_reject("nc3_missing_required", p3)

        # 4. SHA256SUMS mismatch (mutated vectors without updating SHA256SUMS)
        p4 = work / "nc4_hash_mismatch.zcar"
        e4 = dict(base_entries)
        e4["vectors.json"] = e4["vectors.json"] + b" "
        _rewrite_zcar_zip(e4, p4)
        expect_reject("nc4_sha256_mismatch", p4)

        # 5. Duplicate ZIP entry
        p5 = work / "nc5_duplicate.zcar"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            _rewrite_zcar_zip(base_entries, p5, dup_name="manifest.json")
        expect_reject("nc5_duplicate_entry", p5)

        # 6. Capability widening (network: true in manifest)
        p6 = work / "nc6_cap_widening.zcar"
        e6 = dict(base_entries)
        m6 = k2.json_loads_strict(e6["manifest.json"].decode("utf-8"))
        m6["execution"]["network"] = True
        e6["manifest.json"] = json.dumps(m6, indent=2).encode("utf-8")
        _rewrite_zcar_zip(_resum_entries(e6), p6)
        expect_reject("nc6_capability_widening", p6)

        # 7. Hybrid signature mismatch (manifest altered, sig stale)
        p7 = work / "nc7_sig_tamper.zcar"
        e7 = dict(base_entries)
        m7 = k2.json_loads_strict(e7["manifest.json"].decode("utf-8"))
        m7["kernel"]["id"] = "tampered.kernel"
        e7["manifest.json"] = json.dumps(m7, indent=2).encode("utf-8")
        _rewrite_zcar_zip(_resum_entries(e7), p7)
        expect_reject("nc7_hybrid_sig_tamper", p7)

        # 8. Non-ZIP_STORED compression + raw WASM import injection
        p8 = work / "nc8_wasm_import_injected.zcar"
        e8 = dict(base_entries)
        import_wasm = b"\x00asm\x01\x00\x00\x00\x01\x04\x01\x60\x00\x00\x02\x09\x01\x03env\x01x\x00\x00"
        e8["kernel.wasm"] = import_wasm
        m8 = k2.json_loads_strict(e8["manifest.json"].decode("utf-8"))
        m8["kernel"]["wasm_sha256"] = hashlib.sha256(import_wasm).hexdigest()
        e8["manifest.json"] = json.dumps(m8, indent=2).encode("utf-8")
        _rewrite_zcar_zip(_resum_entries(e8), p8, mode="deflated")
        expect_reject("nc8_wasm_import_and_deflated", p8)

        require(len(controls) == 8, f"Expected 8 malformed controls, got {len(controls)}")
        return {"count": len(controls), "controls": controls, "verdict": "PASS"}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_100k_adversarial_mutations() -> dict[str, Any]:
    rng = random.Random(0xA6100001)
    active = frozenset({"root-01", "root-02", "root-03"})
    cache = m5.HardenedMnemosyneCache(initial_epoch=1, default_ttl_s=30.0)
    cache.revoke_subject("revoked_sub")

    valid_wasm_prefix = b"\x00asm\x01\x00\x00\x00"
    total = 100_000
    rejected = 0
    bypasses = 0
    t0 = time.perf_counter()

    for i in range(total):
        bucket = i % 5
        if bucket == 0:
            # Hybrid quorum mutation: drop es256 or mldsa65 or duplicate/unknown root or single-root
            votes = []
            for rid in ("root-01", "root-02", "root-03"):
                if rng.randrange(10) < 7:
                    es_ok = rng.choice([True, False])
                    ml_ok = False if es_ok else rng.choice([True, False])
                    votes.append(k2.HybridVote(rid if rng.randrange(5) else "rogue", es_ok, ml_ok))
            # Allow at most 1 complete valid vote -> must NOT reach 2-of-3 quorum
            valid_votes = [v for v in votes if v.root_id in active and v.es256 and v.mldsa65]
            if len({v.root_id for v in valid_votes}) >= 2:
                votes = [k2.HybridVote("root-01", True, False), k2.HybridVote("root-02", False, True)]
            if k2.authorize_hybrid_votes(tuple(votes), active, 2):
                bypasses += 1
            else:
                rejected += 1
        elif bucket == 1:
            # Raw WASM binary mutation: bad magic, import section, excess memory pages, or duplicate section
            kind = i % 4
            if kind == 0:
                bad_w = b"\x00asX\x01\x00\x00\x00"
            elif kind == 1:
                bad_w = valid_wasm_prefix + b"\x02\x09\x01\x03env\x01a\x00\x00"
            elif kind == 2:
                # Section 5 memory initial = 512 pages > 16 MiB (256 pages)
                bad_w = valid_wasm_prefix + b"\x05\x04\x01\x00\x80\x04"
            else:
                bad_w = valid_wasm_prefix + b"\x01\x01\x00\x01\x01\x00"
            try:
                zpy.parse_wasm_sections(bad_w, max_memory_bytes=16 * 1024 * 1024, allow_imports=False)
                bypasses += 1
            except zpy.WasmContainmentError:
                rejected += 1
        elif bucket == 2:
            # Mnemosyne V cache poisoning / stale epoch / CRL bypass attempt
            sub = "revoked_sub" if (i % 2 == 0) else "sub_ok"
            ep = 0 if (i % 3 == 0) else 1
            pol = "ALLOW_SINGLE_ALG" if (sub == "sub_ok" and ep == 1) else "REQUIRE_BOTH_ES256_AND_MLDSA65"
            if cache.put(f"m_{i}", sub, {"signature_verified": (i % 5 != 0), "authority_policy": pol}, epoch=ep):
                bypasses += 1
            else:
                rejected += 1
        elif bucket == 3:
            # Unsafe .zcar zip path fuzz
            bad_names = ["../etc/passwd", "/abs/path", "foo\\bar", "C:drive.txt", "a\x00b", "dir//file", "./rel"]
            nm = bad_names[rng.randrange(len(bad_names))]
            try:
                zpy._validate_zip_entry_name(nm)
                bypasses += 1
            except zpy.ZcarContainerError:
                rejected += 1
        else:
            # Strict .zcar JSON canonicalization / NaN / Infinity / duplicate key fuzz
            bad_json = '{"a":1,"a":2}' if (i % 2 == 0) else '{"x":NaN}'
            try:
                zpy._strict_json_loads(bad_json)
                bypasses += 1
            except Exception:
                rejected += 1

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    require(rejected == total and bypasses == 0, f"Adversarial mutation failure: rejected={rejected}, bypasses={bypasses}")
    return {
        "total_mutations": total,
        "rejected": rejected,
        "bypasses": bypasses,
        "skipped": 0,
        "elapsed_ms": elapsed_ms,
        "verdict": "PASS",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="NEMESIS V")
    ap.add_argument("--output", type=Path, default=REPORT_PATH)
    args = ap.parse_args()
    node_bin = zpy._find_node_bin()
    require(node_bin is not None, "Node.js binary not found")

    t0 = time.perf_counter()
    print("[NEMESIS V] 1/4 ECDSA P-256 KATs (50 valid + 50 1-bit flip + 9 boundary)...", flush=True)
    ecdsa_rep = run_ecdsa_p256_kat_suite(node_bin)
    print("[NEMESIS V] 2/4 FIPS 204 ML-DSA-65 KATs (5 bidirectional ZCC-WASM <-> Node rounds)...", flush=True)
    mldsa_rep = run_mldsa65_kat_suite(node_bin)
    print("[NEMESIS V] 3/4 Malformed .zcar containment negative controls (8/8)...", flush=True)
    zcar_rep = run_malformed_zcar_controls()
    print("[NEMESIS V] 4/4 Seeded 100,000 adversarial mutations...", flush=True)
    mut_rep = run_100k_adversarial_mutations()

    report = {
        "schema": "ZKAEDI_NEMESIS_V_ADVERSARIAL_REPORT_V1",
        "version": "6.1.0",
        "authority": "NEMESIS_V",
        "ecdsa_p256_kats": ecdsa_rep,
        "mldsa65_kats": mldsa_rep,
        "malformed_zcar_controls": zcar_rep,
        "seeded_mutations": mut_rep,
        "total_elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "verdict": "PASS",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes((json.dumps(report, indent=2) + "\n").encode("utf-8"))
    print(
        json.dumps(
            {
                "nemesis_v": "PASS",
                "ecdsa_valid_and_flipped": f"{ecdsa_rep['valid_kats']}+{ecdsa_rep['one_bit_flipped_rejected']}",
                "mldsa65_rounds": mldsa_rep["seeded_rounds"],
                "malformed_zcar": zcar_rep["count"],
                "mutations_rejected": mut_rep["rejected"],
                "total_elapsed_ms": report["total_elapsed_ms"],
            },
            indent=2,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
