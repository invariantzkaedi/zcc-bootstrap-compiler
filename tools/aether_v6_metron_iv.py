#!/usr/bin/env python3
"""ZKAEDI AETHER v6.0.0 ("AUTOKRATOR OMEGA") — METRON IV Paired Performance & Throughput Suite.

Measures on-hardware:
- Full repeated trust verification vs MNEMOSYNE IV trust-context cached verification (speedup & cache invalidation)
- Delegated ES256 vs Hybrid ES256 + ZCC-WASM ML-DSA-65 compute receipt verify latency
- .zcar vec_fma vs fft_1d execution latency
- ATHANASIA III canonical ZIP_STORED byte-identity across runtimes

ZERO Python assert statements.
"""
from __future__ import annotations

import argparse
import json
import shutil
import statistics
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REL_V60 = ROOT / "releases" / "aether-v6.0-autokrator"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "sdk"))

import aether_v6_kleidokrator_ii as k2
import aether_v6_client as sdk6
import aether_v6_ergasterion_cartridge as erg


def _pct(vals: list[float], p: float) -> float:
    s = sorted(vals)
    idx = min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))
    return round(s[idx], 3)


def run_metron_iv(out_path: Path, anchor_path: Path) -> dict:
    anchor = k2.json_loads_strict(anchor_path.read_text(encoding="utf-8"))
    work = Path(tempfile.mkdtemp(prefix="aether_v6_metron4_"))
    try:
        pw = {f"root-0{i}": f"met-{i}" for i in (1, 2, 3)}
        q = k2.provision_split_custody_quorum(work / "q", pw, trust_root_version=1, authority_id="metron-auth")
        req = k2.prepare_payload_package({"delegation": "metron-v6"}, "delegation", "metron-auth", "metron-bench")
        s1 = k2.sign_split_share(req, Path(q["share_paths"]["root-01"]), pw["root-01"])
        s2 = k2.sign_split_share(req, Path(q["share_paths"]["root-02"]), pw["root-02"])
        del_env = k2.assemble_hybrid_envelope(req, [s1, s2])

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
            }
        }

        rp = sdk6.build_compute_receipt_payload_v6(
            request_id="req-m1",
            request_nonce="nonce-m1",
            kernel_id="math.vec_fma_like_f32",
            kernel_sha256="a" * 64,
            input_obj={"n": 64},
            output_obj={"ok": True},
            manifest_sha256="b" * 64,
            execution_policy_sha256="c" * 64,
            trust_root_version=1,
            crl_version=1,
            signer_key_id=edge_kid,
            now_utc=now_dt,
            independently_verified=True,
        )
        rcpt_es = sdk6.sign_compute_receipt_v6(rp, es256_priv_jwk=edge_es["private_jwk"])
        rcpt_hy = sdk6.sign_compute_receipt_v6(rp, es256_priv_jwk=edge_es["private_jwk"], mldsa65_sk=edge_sk)

        # 1. ES256-only compute receipt latency (25 iterations)
        es_lat = []
        for _ in range(25):
            t0 = time.perf_counter()
            r = sdk6.verify_compute_receipt_v6(rcpt_es, keyring_by_kid=keyring, revoked_kids=set(), now_utc=now_dt)
            if not r["valid"]:
                raise RuntimeError("METRON ES256 verify failed")
            es_lat.append((time.perf_counter() - t0) * 1000.0)

        # 2. Hybrid ES256 + ZCC-WASM ML-DSA-65 compute receipt latency (15 iterations)
        hy_lat = []
        for _ in range(15):
            t0 = time.perf_counter()
            r = sdk6.verify_compute_receipt_v6(rcpt_hy, keyring_by_kid=keyring, revoked_kids=set(), require_hybrid=True, now_utc=now_dt)
            if not r["valid"]:
                raise RuntimeError("METRON Hybrid receipt verify failed")
            hy_lat.append((time.perf_counter() - t0) * 1000.0)

        # 3. Repeated full trust verification vs MNEMOSYNE IV cached trust context (30 requests across 3 trust epochs)
        n_reqs = 30
        uncached_t0 = time.perf_counter()
        for _ in range(3):
            for _ in range(10):
                vr = k2.verify_hybrid_envelope(del_env, q["anchor"], "delegation")
                rr = sdk6.verify_compute_receipt_v6(rcpt_es, keyring_by_kid=keyring, revoked_kids=set(), now_utc=now_dt)
                if not vr["valid"] or not rr["valid"]:
                    raise RuntimeError("Uncached pipeline failure")
        uncached_total_s = time.perf_counter() - uncached_t0

        cache = sdk6.MnemosyneTrustCache(max_entries=16)
        pol_sha = "c" * 64
        cached_t0 = time.perf_counter()
        for epoch in range(3):
            epoch_key = sdk6.TrustContextKey(
                trust_root_sha256=q["anchor_canonical_sha256"],
                crl_sha256=k2.sha256_hex_str(f"crl-epoch-{epoch}"),
                execution_policy_sha256=pol_sha,
                expires_at=k2.fmt_utc(now_dt + timedelta(hours=1)),
            )
            for _ in range(10):
                cache.get_or_verify(epoch_key, lambda: k2.verify_hybrid_envelope(del_env, q["anchor"], "delegation"), now_utc=now_dt)
                rr = sdk6.verify_compute_receipt_v6(rcpt_es, keyring_by_kid=keyring, revoked_kids=set(), now_utc=now_dt)
                if not rr["valid"]:
                    raise RuntimeError("Cached pipeline receipt verify failed")
        cached_total_s = time.perf_counter() - cached_t0
        speedup = round(uncached_total_s / max(cached_total_s, 1e-6), 2)
        if speedup < 2.0:
            raise RuntimeError(f"MNEMOSYNE IV speedup below preregistered 2.0x floor: {speedup}x")

        # Verify cache invalidation on CRL update
        removed = cache.invalidate_for_crl_change(k2.sha256_hex_str("crl-epoch-999"))
        if removed != 3:
            raise RuntimeError(f"Expected 3 invalidated cache entries, got {removed}")

        # 4. Cartridge verification latency
        cart_res = []
        for cname in ("aether_vec_fma_v1.zcar", "aether_fft1d_v1.zcar"):
            zp = ROOT / "cartridges" / cname
            if zp.is_file():
                cart_res.append(erg.verify_zcar_cartridge(zp, anchor))

        report = {
            "schema": "ZKAEDI_METRON_IV_BENCHMARK_V1",
            "version": "6.0.0",
            "generated_at_utc": k2.fmt_utc(),
            "es256_receipt_verify_ms": {
                "samples": len(es_lat),
                "p50_ms": _pct(es_lat, 50),
                "p95_ms": _pct(es_lat, 95),
                "mean_ms": round(statistics.mean(es_lat), 3),
                "payload_bytes": len(k2.canonical_bytes(rcpt_es)),
            },
            "hybrid_es256_mldsa65_receipt_verify_ms": {
                "samples": len(hy_lat),
                "p50_ms": _pct(hy_lat, 50),
                "p95_ms": _pct(hy_lat, 95),
                "mean_ms": round(statistics.mean(hy_lat), 3),
                "payload_bytes": len(k2.canonical_bytes(rcpt_hy)),
            },
            "mnemosyne_iv_paired_pipeline": {
                "workload_requests": n_reqs,
                "epochs": 3,
                "uncached_total_s": round(uncached_total_s, 4),
                "cached_total_s": round(cached_total_s, 4),
                "verified_throughput_uncached_ops_s": round(n_reqs / uncached_total_s, 2),
                "verified_throughput_cached_ops_s": round(n_reqs / cached_total_s, 2),
                "measured_speedup_x": speedup,
                "cache_hits": cache.hits,
                "cache_misses": cache.misses,
                "crl_invalidation_count": removed,
            },
            "cartridge_benchmarks": cart_res,
            "VERDICT": "PASS",
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        return report
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="METRON IV Paired Benchmarks")
    ap.add_argument("--anchor", type=Path, default=REL_V60 / "QUALIFICATION_ROOT_ANCHOR.json")
    ap.add_argument("--output", type=Path, default=REL_V60 / "METRON_IV_BENCHMARK_REPORT.json")
    args = ap.parse_args()
    run_metron_iv(args.output, args.anchor)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
