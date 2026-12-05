#!/usr/bin/env python3
"""ZKAEDI AETHER v5.1.0 ("ATHANASIA II") — METRON III Benchmarks vs Frozen v5.0.1 Baseline."""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REL_V51 = ROOT / "releases" / "aether-v5.1-athanasia"
REL_V501 = ROOT / "releases" / "aether-v5.0-athanasia"
sys.path.insert(0, str(ROOT / "tools"))

import aether_v5_1_kleidokrator as kmod


def _pct(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((len(s) - 1) * q))))
    return round(s[idx], 3)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=REL_V51 / "METRON_III_BENCHMARK_REPORT.json")
    args = ap.parse_args()

    anchor = kmod.json_loads_strict((REL_V51 / "EXTERNAL_ROOT_ANCHOR.json").read_text(encoding="utf-8"))
    del_cert = kmod.json_loads_strict((REL_V51 / "DELEGATION_CERT.json").read_text(encoding="utf-8"))
    crl_env = kmod.json_loads_strict((REL_V51 / "CHRONOS_REVOCATION_LIST.json").read_text(encoding="utf-8"))

    # Benchmark ES256 single receipt verify + 2-of-3 hybrid (ES256 + ZCC-WASM ML-DSA-65) verify
    single = json.loads((REL_V51 / "LIVE_PRODUCTION_SINGLE_RECEIPT.json").read_text(encoding="utf-8"))
    tr = json.loads((REL_V51 / "AETHER_V5_1_TRUST_ROOT.json").read_text(encoding="utf-8"))
    r_obj = single["receipt"]
    r_unsigned = {k: v for k, v in r_obj.items() if k not in ("signature_b64u", "signature_hex", "receipt_sha256")}
    pub_jwk = next(k["jwk"] for k in tr["trusted_keys"] if k["key_id"] == r_obj["key_id"])
    r_msg = kmod.canonical_bytes(r_unsigned)
    r_sig = bytes.fromhex(r_obj["signature_hex"])

    es_samples = []
    for _ in range(10):
        t0 = time.perf_counter()
        if not kmod.verify_es256_jwk_signature(pub_jwk, r_msg, r_sig):
            raise RuntimeError("ES256 verify failed in benchmark")
        es_samples.append((time.perf_counter() - t0) * 1000.0)

    hyb_samples = []
    for _ in range(5):
        t0 = time.perf_counter()
        res = kmod.verify_hybrid_quorum(del_cert, anchor, kmod.CTX_DELEGATION, cross_check_openssl=False)
        if not res["valid"]:
            raise RuntimeError(f"Hybrid verify failed in benchmark: {res}")
        hyb_samples.append((time.perf_counter() - t0) * 1000.0)

    # Worker live latency samples (5 execute calls)
    worker_samples = []
    for i in range(5):
        req = urllib.request.Request(
            "https://zkaedi-aether-v5-1-athanasia.zkaedi.workers.dev/v1/execute",
            data=json.dumps({"kernel": "vec_fma_like_f32", "params": {"n": 256, "seed": 5101 + i}, "cache": False}).encode("utf-8"),
            headers={"content-type": "application/json", "user-agent": "zkaedi-metron-iii-bench/5.1.0"},
        )
        t0 = time.perf_counter()
        with urllib.request.urlopen(req, timeout=20) as resp:
            _ = json.loads(resp.read().decode("utf-8"))
        worker_samples.append((time.perf_counter() - t0) * 1000.0)

    v501_receipt = json.loads((ROOT / "releases/ZKAEDI_AETHER_V5_ATHANASIA_AUTOGENESIS.zip.receipt.json").read_text(encoding="utf-8"))

    report = {
        "schema": "ZKAEDI_AETHER_V5_1_METRON_III_BENCHMARK",
        "version": "5.1.0",
        "baseline_comparison": {
            "v5_0_1_archive_bytes": v501_receipt["archive_bytes"],
            "v5_0_1_entry_count": v501_receipt["entry_count"],
            "v5_0_1_wasm_scalar_bytes": 17599,
            "v5_0_1_wasm_simd128_bytes": 20394,
            "v5_1_0_mldsa65_wasm_bytes": (ROOT / "tools/crypto/zcc_mldsa65_edge_suite_zcc.wasm").stat().st_size,
        },
        "verification_latency_ms": {
            "es256_stdlib_verify_p50_ms": _pct(es_samples, 0.5),
            "es256_stdlib_verify_p95_ms": _pct(es_samples, 0.95),
            "hybrid_2of3_es256_plus_mldsa65_zcc_wasm_p50_ms": _pct(hyb_samples, 0.5),
            "hybrid_2of3_es256_plus_mldsa65_zcc_wasm_p95_ms": _pct(hyb_samples, 0.95),
        },
        "live_worker_execute_latency_ms": {
            "endpoint": "https://zkaedi-aether-v5-1-athanasia.zkaedi.workers.dev/v1/execute",
            "samples": len(worker_samples),
            "p50_ms": _pct(worker_samples, 0.5),
            "p95_ms": _pct(worker_samples, 0.95),
        },
        "signed_artifact_sizes_bytes": {
            "EXTERNAL_ROOT_ANCHOR.json": (REL_V51 / "EXTERNAL_ROOT_ANCHOR.json").stat().st_size,
            "DELEGATION_CERT.json": (REL_V51 / "DELEGATION_CERT.json").stat().st_size,
            "CHRONOS_REVOCATION_LIST.json": crl_env and (REL_V51 / "CHRONOS_REVOCATION_LIST.json").stat().st_size,
        },
        "VERDICT": "PASS",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
