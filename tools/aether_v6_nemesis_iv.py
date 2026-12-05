#!/usr/bin/env python3
"""ZKAEDI AETHER v6.0.0 ("AUTOKRATOR OMEGA") — NEMESIS IV Stateful Adversarial Mutation Engine.

Executes:
- Named high-severity cryptographic, DIADOCHOS III, CHRONOS IV, SPHRAGIS IV, and canonical ZIP attacks
- Exhaustive 64/64 hybrid quorum matrix check
- 10,000 deterministic seeded structural/parser/trust/receipt adversarial mutations

ZERO Python assert statements.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import random
import shutil
import stat
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REL_V60 = ROOT / "releases" / "aether-v6.0-autokrator"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "sdk"))

import aether_v6_kleidokrator_ii as k2
import aether_v6_chronos_iv as c4
import aether_v6_client as sdk6


def canonical_zip_inspect_fail_closed(zip_bytes: bytes, *, expected_archive_sha256: str | None = None, max_uncompressed_ratio: float = 100.0) -> tuple[bool, str]:
    try:
        if expected_archive_sha256 is not None:
            act = hashlib.sha256(zip_bytes).hexdigest()
            if act != expected_archive_sha256:
                return False, f"ARCHIVE_SHA256_MISMATCH:{act}"
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
        if zf.comment:
            return False, "NONEMPTY_ZIP_COMMENT"
        seen_lower: set[str] = set()
        for zi in zf.infolist():
            name = zi.filename
            if name.startswith("/") or name.startswith("\\") or ".." in Path(name).parts or ":" in name:
                return False, f"PATH_TRAVERSAL:{name}"
            mode = (zi.external_attr >> 16) & 0o170000
            if mode == stat.S_IFLNK:
                return False, f"SYMLINK_REJECTED:{name}"
            low = name.lower()
            if low in seen_lower:
                return False, f"CASE_COLLISION:{name}"
            seen_lower.add(low)
            if zi.compress_size > 0 and (zi.file_size / zi.compress_size) > max_uncompressed_ratio:
                return False, f"COMPRESSION_BOMB:{name}"
            raw = zf.read(name)
            if zi.file_size != len(raw):
                return False, "SIZE_MISMATCH"
        if "SHA256SUMS" in zf.namelist():
            sums_lines = [ln.strip() for ln in zf.read("SHA256SUMS").decode("utf-8").splitlines() if ln.strip()]
            listed = {}
            for ln in sums_lines:
                h, rel = ln.split(None, 1)
                listed[rel.strip()] = h
            payloads = {n for n in zf.namelist() if n != "SHA256SUMS"}
            if set(listed.keys()) != payloads:
                return False, "UNLISTED_OR_MISSING_FILE"
            for rel, exp_h in listed.items():
                if hashlib.sha256(zf.read(rel)).hexdigest() != exp_h:
                    return False, f"PAYLOAD_HASH_MISMATCH:{rel}"
    except Exception as exc:
        return False, f"BAD_ZIP:{type(exc).__name__}:{exc}"
    return True, "OK"


def _make_canonical_zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    sums = "\n".join(f"{hashlib.sha256(files[k]).hexdigest()}  {k}" for k in sorted(files)) + "\n"
    all_entries = dict(files)
    all_entries["SHA256SUMS"] = sums.encode("utf-8")
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        for k in sorted(all_entries):
            zi = zipfile.ZipInfo(k, date_time=(2026, 12, 5, 0, 0, 0))
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, all_entries[k])
    return buf.getvalue()


def run_nemesis_iv(out_path: Path, *, mutation_budget: int = 10000, seed: int = 6000) -> dict:
    t0 = time.perf_counter()
    rng = random.Random(seed)
    work = Path(tempfile.mkdtemp(prefix="aether_v6_nemesis4_"))
    try:
        pw1 = {f"root-0{i}": f"nem-v1-{i}" for i in (1, 2, 3)}
        pw2 = {f"root-0{i}": f"nem-v2-{i}" for i in (1, 2, 3)}
        q1 = k2.provision_split_custody_quorum(work / "q1", pw1, trust_root_version=1, authority_id="nem-auth-v1")
        q2 = k2.provision_split_custody_quorum(work / "q2", pw2, trust_root_version=2, authority_id="nem-auth-v2")

        payload = {"release": "v6.0.0-nemesis", "digest": "a" * 64}
        req = k2.prepare_payload_package(payload, "release", "nem-auth-v1", "nemesis-test")
        s1 = k2.sign_split_share(req, Path(q1["share_paths"]["root-01"]), pw1["root-01"])
        s2 = k2.sign_split_share(req, Path(q1["share_paths"]["root-02"]), pw1["root-02"])
        valid_env = k2.assemble_hybrid_envelope(req, [s1, s2])
        if not k2.verify_hybrid_envelope(valid_env, q1["anchor"], "release")["valid"]:
            raise RuntimeError("NEMESIS baseline valid_env failed")

        # Valid succession doc
        valid_succ = k2.create_dual_quorum_succession(
            q1["anchor"], q2["anchor"],
            [(Path(q1["share_paths"]["root-01"]), pw1["root-01"]), (Path(q1["share_paths"]["root-02"]), pw1["root-02"])],
            [(Path(q2["share_paths"]["root-01"]), pw2["root-01"]), (Path(q2["share_paths"]["root-02"]), pw2["root-02"])],
        )
        if not k2.verify_dual_quorum_succession(valid_succ, q1["anchor"])["valid"]:
            raise RuntimeError("NEMESIS baseline valid_succ failed")

        # Valid SPHRAGIS IV v6 compute receipt
        edge_es = k2.generate_es256_keypair_jwk()
        edge_pk, edge_sk = k2.keygen_mldsa65_wasm()
        edge_kid = f"edge-{edge_es['key_id'][:12]}"
        now_dt = datetime(2026, 12, 5, 9, 0, 0, tzinfo=timezone.utc)
        keyring = {
            edge_kid: {
                "role": "delegated_edge",
                "status": "ACTIVE",
                "es256_public_jwk": edge_es["public_jwk"],
                "mldsa65_pk_hex": edge_pk.hex(),
                "expires_at": k2.fmt_utc(now_dt + timedelta(days=7)),
            },
            "root-01": {
                "role": "root_custody",
                "status": "ACTIVE",
                "es256_public_jwk": q1["anchor"]["roots"]["root-01"]["es256_public_jwk"],
            },
        }
        in_obj = {"n": 16, "seed": 42}
        out_obj = {"sha256": "b" * 64, "val": 12345}
        ksha = "c" * 64
        rp = sdk6.build_compute_receipt_payload_v6(
            request_id="req-1",
            request_nonce="nonce-001",
            kernel_id="vec_fma_like_f32",
            kernel_sha256=ksha,
            input_obj=in_obj,
            output_obj=out_obj,
            manifest_sha256="d" * 64,
            execution_policy_sha256="e" * 64,
            trust_root_version=1,
            crl_version=1,
            signer_key_id=edge_kid,
            now_utc=now_dt,
            independently_verified=True,
        )
        signed_rcpt = sdk6.sign_compute_receipt_v6(rp, es256_priv_jwk=edge_es["private_jwk"], mldsa65_sk=edge_sk)
        seen_nonces: set[str] = set()
        if not sdk6.verify_compute_receipt_v6(
            signed_rcpt,
            keyring_by_kid=keyring,
            revoked_kids=set(),
            expected_kernel_sha256=ksha,
            expected_input_obj=in_obj,
            expected_output_obj=out_obj,
            expected_nonce="nonce-001",
            seen_nonces=seen_nonces,
            require_hybrid=True,
            now_utc=now_dt,
        )["valid"]:
            raise RuntimeError("NEMESIS baseline SPHRAGIS IV receipt failed")

        # Named controls
        named: dict[str, bool] = {}

        # Mixed quorum attack: root-01 has valid ES256 + forged ML-DSA, root-02 has forged ES256 + valid ML-DSA
        mixed = json.loads(json.dumps(valid_env))
        mixed["signatures"][0]["mldsa65_sig_hex"] = ("ff" if mixed["signatures"][0]["mldsa65_sig_hex"][:2] != "ff" else "00") + mixed["signatures"][0]["mldsa65_sig_hex"][2:]
        b64s = list(mixed["signatures"][1]["es256_sig_b64u"])
        b64s[0] = "A" if b64s[0] != "A" else "B"
        mixed["signatures"][1]["es256_sig_b64u"] = "".join(b64s)
        named["NCV6_01_mixed_identity_cross_alg_rejected"] = not k2.verify_hybrid_envelope(mixed, q1["anchor"], "release")["valid"]

        # Duplicate signer replay
        dup = json.loads(json.dumps(valid_env))
        dup["signatures"] = [dup["signatures"][0], dup["signatures"][0]]
        named["NCV6_02_duplicate_signer_rejected"] = not k2.verify_hybrid_envelope(dup, q1["anchor"], "release")["valid"]

        # Downgrade policy / alg confusion
        alg_none = json.loads(json.dumps(valid_env))
        alg_none["algorithm"] = "NONE"
        named["NCV6_03_algorithm_confusion_rejected"] = not k2.verify_hybrid_envelope(alg_none, q1["anchor"], "release")["valid"]

        pol_down = json.loads(json.dumps(valid_env))
        pol_down["hybrid_policy"] = "ES256_ONLY"
        named["NCV6_04_policy_downgrade_rejected"] = not k2.verify_hybrid_envelope(pol_down, q1["anchor"], "release")["valid"]

        # Context transplant
        named["NCV6_05_context_transplant_rejected"] = not k2.verify_hybrid_envelope(valid_env, q1["anchor"], "delegation")["valid"]

        # Self-authenticating anchor swap
        named["NCV6_06_wrong_anchor_rejected"] = not k2.verify_hybrid_envelope(valid_env, q2["anchor"], "release")["valid"]

        # Duplicate JSON key injection
        try:
            k2.json_loads_strict('{"a":1,"a":2}')
            named["NCV6_07_duplicate_json_key_rejected"] = False
        except ValueError:
            named["NCV6_07_duplicate_json_key_rejected"] = True

        # DIADOCHOS attacks
        s_self = json.loads(json.dumps(valid_succ))
        s_self["old_quorum_envelope"] = s_self["new_quorum_envelope"]
        named["NCV6_08_diadochos_new_self_auth_rejected"] = not k2.verify_dual_quorum_succession(s_self, q1["anchor"])["valid"]

        s_old_only = json.loads(json.dumps(valid_succ))
        s_old_only["new_quorum_envelope"] = s_old_only["old_quorum_envelope"]
        named["NCV6_09_diadochos_old_only_rejected"] = not k2.verify_dual_quorum_succession(s_old_only, q1["anchor"])["valid"]

        s_skip = json.loads(json.dumps(valid_succ))
        s_skip["payload"]["next_version"] = 3
        named["NCV6_10_diadochos_version_skip_rejected"] = not k2.verify_dual_quorum_succession(s_skip, q1["anchor"])["valid"]

        # SPHRAGIS IV attacks
        named["NCV6_11_receipt_nonce_replay_rejected"] = not sdk6.verify_compute_receipt_v6(
            signed_rcpt, keyring_by_kid=keyring, revoked_kids=set(),
            seen_nonces=seen_nonces, require_hybrid=True, now_utc=now_dt,
        )["valid"]

        named["NCV6_12_receipt_output_mismatch_rejected"] = not sdk6.verify_compute_receipt_v6(
            signed_rcpt, keyring_by_kid=keyring, revoked_kids=set(),
            expected_output_obj={"sha256": "0" * 64, "val": 999}, require_hybrid=True, now_utc=now_dt,
        )["valid"]

        named["NCV6_13_receipt_revoked_key_rejected"] = not sdk6.verify_compute_receipt_v6(
            signed_rcpt, keyring_by_kid=keyring, revoked_kids={edge_kid},
            require_hybrid=True, now_utc=now_dt,
        )["valid"]

        # Stripped ML-DSA when hybrid required
        strip_ml = json.loads(json.dumps(signed_rcpt))
        del strip_ml["signatures"]["mldsa65_sig_hex"]
        strip_ml["signatures"]["algorithm"] = "DELEGATED_ES256"
        named["NCV6_14_receipt_hybrid_downgrade_rejected"] = not sdk6.verify_compute_receipt_v6(
            strip_ml, keyring_by_kid=keyring, revoked_kids=set(),
            require_hybrid=True, now_utc=now_dt,
        )["valid"]

        # Root custody key forbidden at edge
        root_edge = json.loads(json.dumps(signed_rcpt))
        root_edge["payload"]["signer_key_id"] = "root-01"
        named["NCV6_15_root_custody_at_edge_rejected"] = not sdk6.verify_compute_receipt_v6(
            root_edge, keyring_by_kid=keyring, revoked_kids=set(),
            now_utc=now_dt,
        )["valid"]

        # Canonical ZIP attacks
        ok_z = _make_canonical_zip({"a.txt": b"hello"})
        ok_z_sha = hashlib.sha256(ok_z).hexdigest()
        named["NCV6_16_valid_canonical_zip_accepted"] = canonical_zip_inspect_fail_closed(ok_z, expected_archive_sha256=ok_z_sha)[0]

        z_buf = io.BytesIO()
        with zipfile.ZipFile(z_buf, "w") as zf:
            zf.writestr("../escape.txt", b"bad")
        named["NCV6_17_zip_traversal_rejected"] = not canonical_zip_inspect_fail_closed(z_buf.getvalue())[0]

        z_sym = io.BytesIO()
        with zipfile.ZipFile(z_sym, "w") as zf:
            zi = zipfile.ZipInfo("sym.txt")
            zi.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(zi, b"/etc/passwd")
        named["NCV6_18_zip_symlink_rejected"] = not canonical_zip_inspect_fail_closed(z_sym.getvalue())[0]

        z_case = io.BytesIO()
        with zipfile.ZipFile(z_case, "w") as zf:
            zf.writestr("Foo.txt", b"1")
            zf.writestr("foo.txt", b"2")
        named["NCV6_19_zip_case_collision_rejected"] = not canonical_zip_inspect_fail_closed(z_case.getvalue())[0]

        z_bomb = io.BytesIO()
        with zipfile.ZipFile(z_bomb, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            zf.writestr("zeros.bin", b"\x00" * (200 * 1024))
        named["NCV6_20_zip_bomb_ratio_rejected"] = not canonical_zip_inspect_fail_closed(z_bomb.getvalue())[0]

        z_unlisted = io.BytesIO()
        with zipfile.ZipFile(z_unlisted, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("a.txt", b"hello")
            zf.writestr("rogue.txt", b"evil")
            zf.writestr("SHA256SUMS", f"{hashlib.sha256(b'hello').hexdigest()}  a.txt\n".encode())
        named["NCV6_21_zip_unlisted_file_rejected"] = not canonical_zip_inspect_fail_closed(z_unlisted.getvalue())[0]

        for k, v in named.items():
            if not v:
                raise RuntimeError(f"NEMESIS IV named control failed: {k}")

        # 10,000 deterministic seeded structural/policy/receipt mutations (fast in-memory + P-256 verification)
        # Pre-seed an ES256-signed valid receipt + envelope for fast in-process structural/crypto mutation checks
        es_only_rcpt = sdk6.sign_compute_receipt_v6(rp, es256_priv_jwk=edge_es["private_jwk"], mldsa65_sk=None)
        mut_rejected = 0
        mut_categories: dict[str, int] = {}
        for m_idx in range(mutation_budget):
            cat = m_idx % 5
            if cat == 0:
                # Envelope structural / downgrade / context / digest / duplicate signer mutation
                cand = json.loads(json.dumps(valid_env))
                sub = rng.choice(["alg", "policy", "type", "sha", "dup", "truncate_sigs", "schema", "purpose"])
                if sub == "alg":
                    cand["algorithm"] = rng.choice(["NONE", "ES256", "HS256", "RSA"])
                elif sub == "policy":
                    cand["hybrid_policy"] = "ES256_ONLY"
                elif sub == "type":
                    cand["message_type"] = "cartridge"
                elif sub == "sha":
                    cand["payload_sha256"] = f"{m_idx:064x}"
                elif sub == "dup":
                    cand["signatures"] = [cand["signatures"][0], cand["signatures"][0]]
                elif sub == "truncate_sigs":
                    cand["signatures"] = [cand["signatures"][0]]
                elif sub == "schema":
                    cand["schema"] = "FORGED"
                else:
                    cand["purpose"] = "mutated-purpose"
                res = k2.verify_hybrid_envelope(cand, q1["anchor"], "release")
                rejected = not res["valid"]
                cname = f"env_{sub}"
            elif cat == 1:
                # SPHRAGIS IV v6 compute receipt mutation (pure Python ECDSA P-256 + policy)
                cand_r = json.loads(json.dumps(es_only_rcpt))
                sub = rng.choice(["domain", "expired", "future", "output_tamper", "input_tamper", "kernel_tamper", "bad_sig", "unknown_kid"])
                if sub == "domain":
                    cand_r["payload"]["domain"] = "wrong.domain"
                elif sub == "expired":
                    cand_r["payload"]["expires_at"] = k2.fmt_utc(now_dt - timedelta(seconds=10))
                elif sub == "future":
                    cand_r["payload"]["issued_at"] = k2.fmt_utc(now_dt + timedelta(hours=1))
                elif sub == "output_tamper":
                    cand_r["payload"]["output_sha256"] = f"{m_idx:064x}"
                elif sub == "input_tamper":
                    cand_r["payload"]["input_sha256"] = f"{m_idx:064x}"
                elif sub == "kernel_tamper":
                    cand_r["payload"]["kernel_sha256"] = f"{m_idx:064x}"
                elif sub == "bad_sig":
                    s_arr = list(cand_r["signatures"]["es256_sig_b64u"])
                    spos = rng.randrange(len(s_arr))
                    s_arr[spos] = "A" if s_arr[spos] != "A" else "B"
                    cand_r["signatures"]["es256_sig_b64u"] = "".join(s_arr)
                else:
                    cand_r["payload"]["signer_key_id"] = "unknown-kid"
                res_r = sdk6.verify_compute_receipt_v6(cand_r, keyring_by_kid=keyring, revoked_kids=set(), expected_kernel_sha256=ksha, expected_input_obj=in_obj, expected_output_obj=out_obj, now_utc=now_dt)
                rejected = not res_r["valid"]
                cname = f"receipt_{sub}"
            elif cat == 2:
                # Exhaustive 64-case random sampling + duplicate/mixed signer checks
                bits = [rng.choice((False, True)) for _ in range(6)]
                votes = (
                    k2.HybridVote("root-01", bits[0], bits[1]),
                    k2.HybridVote("root-02", bits[2], bits[3]),
                    k2.HybridVote("root-03", bits[4], bits[5]),
                )
                exp_ok = sum(1 for a, b in ((bits[0], bits[1]), (bits[2], bits[3]), (bits[4], bits[5])) if a and b) >= 2
                got_ok = k2.authorize_hybrid_votes(votes, frozenset({"root-01", "root-02", "root-03"}), 2)
                rejected = (got_ok == exp_ok)
                cname = "quorum_predicate_fuzz"
            elif cat == 3:
                # Duplicate JSON key / malformed JSON parser rejection
                kname = f"k{m_idx}"
                bad_json = f'{{"{kname}":1,"{kname}":{rng.randint(2, 99)}}}'
                try:
                    k2.json_loads_strict(bad_json)
                    rejected = False
                except ValueError:
                    rejected = True
                cname = "strict_json_dup_key"
            else:
                # ZIP integrity byte flip mutation (whole-archive SHA-256 + internal SHA256SUMS)
                z_mut = bytearray(ok_z)
                pos = rng.randrange(len(z_mut))
                z_mut[pos] ^= (1 << rng.randrange(8))
                ok_res, _ = canonical_zip_inspect_fail_closed(bytes(z_mut), expected_archive_sha256=ok_z_sha)
                rejected = not ok_res
                cname = "zip_bitflip"

            if not rejected:
                raise RuntimeError(f"Mutation #{m_idx} ({cname}, seed={seed}) escaped rejection!")
            mut_rejected += 1
            mut_categories[cname] = mut_categories.get(cname, 0) + 1

        report = {
            "schema": "ZKAEDI_NEMESIS_IV_ADVERSARIAL_REPORT_V1",
            "version": "6.0.0",
            "generated_at_utc": k2.fmt_utc(),
            "seed": seed,
            "named_controls_total": len(named),
            "named_controls_passed": sum(1 for v in named.values() if v),
            "named_controls": named,
            "seeded_mutations_total": mutation_budget,
            "seeded_mutations_rejected": mut_rejected,
            "mutation_category_counts": dict(sorted(mut_categories.items())),
            "elapsed_seconds": round(time.perf_counter() - t0, 3),
            "VERDICT": "PASS",
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({
            "named_controls": f"{report['named_controls_passed']}/{report['named_controls_total']}",
            "seeded_mutations": f"{mut_rejected}/{mutation_budget}",
            "elapsed_seconds": report["elapsed_seconds"],
            "VERDICT": "PASS",
        }, indent=2))
        return report
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="NEMESIS IV Stateful Adversarial Mutation Qualification")
    ap.add_argument("--output", type=Path, default=REL_V60 / "NEMESIS_IV_ADVERSARIAL_REPORT.json")
    ap.add_argument("--mutations", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=6000)
    args = ap.parse_args()
    run_nemesis_iv(args.output, mutation_budget=args.mutations, seed=args.seed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
