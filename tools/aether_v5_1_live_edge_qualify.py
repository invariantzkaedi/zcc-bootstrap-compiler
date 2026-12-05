#!/usr/bin/env python3
"""ZKAEDI AETHER v5.1.0 ("ATHANASIA II") — Live Edge Qualification against SPHRAGIS III & External Anchor."""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "releases" / "aether-v5.1-athanasia"
sys.path.insert(0, str(ROOT / "sdk"))
sys.path.insert(0, str(ROOT / "tools"))

import aether_v5_1_client as sdk
import aether_v5_1_kleidokrator as kmod


def _http_json(method: str, url: str, body: dict | None = None) -> tuple[int, dict, dict]:
    hdrs = {"content-type": "application/json", "user-agent": "zkaedi-aether-v51-live-qualifier/5.1.0"}
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30.0) as r:
            return r.status, dict(r.headers), json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers), json.loads(err.read().decode("utf-8"))


def fail_if(cond: bool, msg: str) -> None:
    if cond:
        raise RuntimeError(f"LIVE_EDGE_V51_FAIL: {msg}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="https://zkaedi-aether-v5-1-athanasia.zkaedi.workers.dev")
    ap.add_argument("--anchor", type=Path, default=RELEASE_DIR / "EXTERNAL_ROOT_ANCHOR.json")
    ap.add_argument("--trust-root", type=Path, default=RELEASE_DIR / "AETHER_V5_1_TRUST_ROOT.json")
    ap.add_argument("--output", type=Path, default=RELEASE_DIR / "AETHER_V5_1_LIVE_EDGE_REPORT.json")
    ap.add_argument("--challenge-seed", type=int, default=5100)
    args = ap.parse_args()

    challenge_seed = max(1, int(args.challenge_seed) & 0x7FFFFFFF)
    base_url = args.url.rstrip("/")
    anchor = kmod.json_loads_strict(args.anchor.read_text(encoding="utf-8"))
    pinned_tr = kmod.json_loads_strict(args.trust_root.read_text(encoding="utf-8"))

    # Verify pinned trust root + live trust root against EXTERNAL_ROOT_ANCHOR
    trv = sdk.verify_trust_root_against_anchor(pinned_tr, anchor, min_trust_root_version=2, min_crl_version=1)
    fail_if(not trv["valid"], f"Pinned trust_root anchor verification failed: {trv['errors']}")

    st_h, _, health = _http_json("GET", f"{base_url}/v1/health")
    fail_if(st_h != 200 or not health.get("ok"), f"/v1/health HTTP {st_h}")
    fail_if(health.get("trust_mode") != "delegated_pinned_es256", f"Expected delegated_pinned_es256, got {health.get('trust_mode')}")
    fail_if(health.get("key_id") != pinned_tr["active_key_id"], f"Live key_id mismatch: {health.get('key_id')} != {pinned_tr['active_key_id']}")

    st_tr, _, live_tr = _http_json("GET", f"{base_url}/v1/trust-root")
    fail_if(st_tr != 200, f"/v1/trust-root HTTP {st_tr}")
    live_trv = sdk.verify_trust_root_against_anchor(live_tr, anchor, min_trust_root_version=2, min_crl_version=1)
    fail_if(not live_trv["valid"], f"Live trust_root failed anchor check: {live_trv['errors']}")

    st_rev, _, rev = _http_json("GET", f"{base_url}/v1/revocations")
    fail_if(st_rev != 200 or not rev.get("crl_envelope"), "/v1/revocations failed")
    crl_ver = kmod.verify_hybrid_quorum(rev["crl_envelope"], anchor, kmod.CTX_CRL)
    fail_if(not crl_ver["valid"], f"Live CRL hybrid verification failed: {crl_ver['errors']}")

    client = sdk.AetherV51Client(base_url, trust_root=pinned_tr, external_anchor=anchor, min_trust_root_version=2, min_crl_version=1)

    st_q, _, qual = _http_json("GET", f"{base_url}/qualify?seed={challenge_seed}&micro_iterations=25000")
    fail_if(st_q != 200 or qual.get("parity_matches") != 17 or not qual.get("all_parity_match"), f"Live /qualify parity failed: {st_q}")

    ex_fma = client.execute("vec_fma_like_f32", {"n": 256, "seed": challenge_seed}, verify=True)
    tpl = json.loads(json.dumps(client.dag_templates()["templates"]["wave-to-fft-spectral"]))
    tpl["stages"][0]["params"]["seed"] = challenge_seed
    dag_bundle = client.execute_dag(tpl, verify=True)
    replay = client.replay_dag(dag_bundle, verify=True)
    fail_if(not replay.get("replay_match"), "Live CHRONOS III replay mismatch")

    # METRON budget enforcement check (HTTP 422)
    st_b, _, over = _http_json("POST", f"{base_url}/v1/execute", {"kernel": "vec_fma_like_f32", "params": {"n": 256}, "budget": {"max_ops": 10}})
    fail_if(st_b != 422, f"Expected HTTP 422 on tight METRON budget, got {st_b}: {over}")

    report = {
        "schema": "ZKAEDI_AETHER_V5_1_LIVE_EDGE_REPORT",
        "version": "5.1.0",
        "live_url": base_url,
        "cf_colo": health.get("cf_colo"),
        "challenge_seed": challenge_seed,
        "active_delegated_key_id": health.get("key_id"),
        "trust_mode": health.get("trust_mode"),
        "trust_root_version": live_tr.get("trust_root_version"),
        "crl_version": rev.get("crl_version"),
        "anchor_verification": live_trv,
        "crl_hybrid_verification": crl_ver,
        "qualify_parity_matches": qual.get("parity_matches"),
        "single_receipt_sha256": ex_fma["receipt"]["receipt_sha256"],
        "dag_merkle_root": dag_bundle["root_receipt"]["merkle_root"],
        "chronos_replay_match": replay.get("replay_match"),
        "metron_budget_422_enforced": True,
        "VERDICT": "PASS",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
