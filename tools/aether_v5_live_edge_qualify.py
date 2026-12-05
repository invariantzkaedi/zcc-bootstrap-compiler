#!/usr/bin/env python3
"""ZKAEDI AETHER v5.0 — Live Cloudflare Edge End-to-End Qualification with Externally Pinned SPHRAGIS II Trust Root (Zero assert)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "releases" / "aether-v5.0-athanasia"
sys.path.insert(0, str(ROOT / "sdk"))

import aether_v5_client as sdk


def _http_json(method: str, url: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, dict, dict]:
    hdrs = {"content-type": "application/json", "user-agent": "zkaedi-aether-v5-live-qualifier/5.0"}
    if headers:
        hdrs.update(headers)
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30.0) as r:
            return r.status, dict(r.headers), json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers), json.loads(err.read().decode("utf-8"))


def fail_if(cond: bool, msg: str) -> None:
    if cond:
        raise RuntimeError(f"LIVE_EDGE_FAIL: {msg}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="https://zkaedi-aether-v5-athanasia.zkaedi.workers.dev")
    ap.add_argument("--trust-root", type=Path, default=RELEASE_DIR / "AETHER_V5_TRUST_ROOT.json")
    ap.add_argument("--output", type=Path, default=RELEASE_DIR / "AETHER_V5_LIVE_EDGE_REPORT.json")
    ap.add_argument("--challenge-seed", type=int, default=1337)
    ap.add_argument("--save-fixtures-dir", type=Path, default=None)
    args = ap.parse_args()

    challenge_seed = max(1, int(args.challenge_seed) & 0x7FFFFFFF)

    base_url = args.url.rstrip("/")
    trust_root = json.loads(args.trust_root.read_text(encoding="utf-8"))
    auth = json.loads((RELEASE_DIR / "AUTHENTICATED_BUILD_MANIFEST.json").read_text(encoding="utf-8"))

    fail_if(not trust_root.get("active_key_id"), "Pinned trust_root missing active_key_id (refusing TOFU)")
    client = sdk.AetherV5Client(base_url, trust_root=trust_root, allow_insecure_tofu=False, timeout=30.0)

    # 1. Health, Capabilities, OpenAPI 3.1
    st_h, hdr_h, health = _http_json("GET", f"{base_url}/v1/health")
    fail_if(st_h != 200 or not health.get("ok"), f"/v1/health HTTP {st_h}")
    fail_if(health.get("trust_mode") != "pinned_es256", f"Expected pinned_es256, got {health.get('trust_mode')}")
    fail_if(health.get("key_id") != trust_root["active_key_id"], f"Live key_id {health.get('key_id')} != pinned {trust_root['active_key_id']}")
    bf = health.get("build_fingerprints", {})
    fail_if(bf.get("deployment_manifest_sha256") != trust_root["deployment_manifest_sha256"], "Live inner manifest mismatch")
    fail_if(bf.get("wasm_scalar_sha256") != trust_root["wasm_scalar_sha256"], "Live scalar WASM hash mismatch")
    fail_if(bf.get("wasm_simd128_sha256") != trust_root["wasm_simd128_sha256"], "Live SIMD128 WASM hash mismatch")

    st_c, _, cap = _http_json("GET", f"{base_url}/v1/capabilities")
    fail_if(st_c != 200 or cap.get("promoted_kernels_count") != 17, "/v1/capabilities kernel count mismatch")

    st_o, _, oa = _http_json("GET", f"{base_url}/openapi.json")
    fail_if(st_o != 200 or oa.get("openapi") != "3.1.0", "/openapi.json mismatch")

    # 2. Live Cloudflare Edge 17-kernel (34-run) parity (matching manifest's micro_iterations=25000)
    st_q, _, qual = _http_json("GET", f"{base_url}/qualify?micro_iterations=25000")
    fail_if(st_q != 200 or qual.get("parity_matches") != 17 or not qual.get("all_parity_match"), f"Live /qualify failed: HTTP {st_q} {qual.get('parity_matches')}/17")
    expected_table = auth["parity_table"]
    for kname, exp in expected_table.items():
        comp = qual["comparison"].get(kname, {})
        fail_if(comp.get("scalar_sha256") != exp["canonical_sha256"], f"Live edge scalar mismatch on {kname}")
        fail_if(comp.get("simd128_sha256") != exp["canonical_sha256"], f"Live edge simd128 mismatch on {kname}")

    # 3. Live single kernel + METRON II bytes_hex + DAG + CHRONOS III replay (verified with pinned trust_root ONLY)
    ex_fma = client.execute("vec_fma_like_f32", {"n": 256, "seed": challenge_seed}, verify=True)
    ex_sha = client.execute("sha256_bytes", {"bytes_hex": "ab" * 4096}, verify=True)
    fail_if(ex_sha["resource_accounting"]["op_count"] != 58240, "Live sha256_bytes bytes_hex op_count mismatch")

    tpl = json.loads(json.dumps(client.dag_templates()["templates"]["wave-to-fft-spectral"]))
    tpl["stages"][0]["params"]["seed"] = challenge_seed
    dag_bundle = client.execute_dag(tpl, verify=True)
    replay = client.replay_dag(dag_bundle, verify=True)
    fail_if(not replay.get("replay_match"), "Live CHRONOS III replay mismatch")

    if args.save_fixtures_dir is not None:
        args.save_fixtures_dir.mkdir(parents=True, exist_ok=True)
        (args.save_fixtures_dir / "LIVE_PRODUCTION_SINGLE_RECEIPT.json").write_text(
            json.dumps(ex_fma, indent=2) + "\n", encoding="utf-8"
        )
        (args.save_fixtures_dir / "LIVE_PRODUCTION_DAG_BUNDLE.json").write_text(
            json.dumps(dag_bundle, indent=2) + "\n", encoding="utf-8"
        )

    # 4. METRON II live negative controls (post-binding 422 & gemm_i8 OOB 400)
    st_422, _, body_422 = _http_json("POST", f"{base_url}/v1/dag", {
        "budget": {"max_ops": 6000, "max_working_set_bytes": 65536, "max_wasm_linear_memory_bytes": 262144},
        "stages": [
            {"id": "fma", "kernel": "vec_fma_like_f32", "params": {"n": 1024}},
            {"id": "hash", "kernel": "sha256_bytes", "depends_on": ["fma"], "input_from": {"stage": "fma", "field": "out_bytes_hex"}, "params": {"n": 1}},
        ],
    })
    fail_if(st_422 != 422 or body_422.get("phase") != "post_binding_metron_ii_gate", f"Live post-binding gate returned HTTP {st_422}")

    st_400, _, _ = _http_json("POST", f"{base_url}/v1/execute", {"kernel": "gemm_i8", "params": {"n": 64}})
    fail_if(st_400 != 400, f"Live gemm_i8 OOB returned HTTP {st_400}")

    # 5. Standalone Receipt CLI + Node SDK offline verification on LIVE edge receipts
    cli_path = ROOT / "tools" / "aether_verify_receipt.py"
    with tempfile.TemporaryDirectory(prefix="aether_v5_live_cli_") as td:
        tdir = Path(td)
        tr_p = tdir / "trust_root.json"
        single_p = tdir / "live_single.json"
        dag_p = tdir / "live_dag.json"
        bad_p = tdir / "live_tampered.json"

        tr_p.write_text(json.dumps(trust_root), encoding="utf-8")
        single_p.write_text(json.dumps(ex_fma), encoding="utf-8")
        dag_p.write_text(json.dumps(dag_bundle), encoding="utf-8")

        tampered = json.loads(json.dumps(dag_bundle))
        h = tampered["root_receipt"]["final_output_sha256"]
        tampered["root_receipt"]["final_output_sha256"] = ("0" if h[0] != "0" else "1") + h[1:]
        bad_p.write_text(json.dumps(tampered), encoding="utf-8")

        p1 = subprocess.run([sys.executable, "-O", "-B", "-W", "error::ResourceWarning", str(cli_path), "--receipt", str(single_p), "--trust-root", str(tr_p)], capture_output=True, text=True)
        fail_if(p1.returncode != 0, f"Receipt CLI rejected live single receipt: {p1.stdout} {p1.stderr}")
        p2 = subprocess.run([sys.executable, "-O", "-B", "-W", "error::ResourceWarning", str(cli_path), "--receipt", str(dag_p), "--trust-root", str(tr_p)], capture_output=True, text=True)
        fail_if(p2.returncode != 0, f"Receipt CLI rejected live DAG bundle: {p2.stdout} {p2.stderr}")
        p3 = subprocess.run([sys.executable, "-O", "-B", "-W", "error::ResourceWarning", str(cli_path), "--receipt", str(bad_p), "--trust-root", str(tr_p)], capture_output=True, text=True)
        fail_if(p3.returncode == 0, "Receipt CLI failed open on tampered live DAG bundle")

    node_code = (
        "import { verifyDagOffline } from './sdk/aether_v5_client.mjs';"
        "const d = JSON.parse(process.argv[1]);"
        "const r = await verifyDagOffline(d.bundle, d.tr);"
        "if (!r.valid) { console.error(r); process.exit(1); }"
    )
    subprocess.check_call(["node", "--input-type=module", "-e", node_code, json.dumps({"bundle": dag_bundle, "tr": trust_root})], cwd=ROOT)

    report = {
        "version": "5.0.0",
        "live_url": base_url,
        "qualified_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "evidence_class": "OBSERVED",
        "challenge_seed": challenge_seed,
        "cf_colo": health.get("cf_colo"),
        "cf_ray": hdr_h.get("cf-ray") or hdr_h.get("CF-RAY"),
        "trust_mode": health.get("trust_mode"),
        "active_key_id": health.get("key_id"),
        "live_edge_kernels_matched": 17,
        "live_edge_runs_verified": 34,
        "live_dag_verified_py_cli_and_node": True,
        "live_chronos_iii_replay_match": replay["replay_match"],
        "live_post_binding_dag_422_phase": body_422.get("phase"),
        "live_tampered_dag_rejected_by_cli": True,
        "VERDICT": "PASS",
    }
    if args.output.exists():
        try:
            prev = json.loads(args.output.read_text(encoding="utf-8"))
            if "live_chrome_ui_audit" in prev:
                report["live_chrome_ui_audit"] = prev["live_chrome_ui_audit"]
        except Exception:
            pass
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
