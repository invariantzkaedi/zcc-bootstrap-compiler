#!/usr/bin/env python3
"""Portable zero-assert integration suite for ZKAEDI AETHER v5.0 (METRON II, SPHRAGIS II, DIAPHANEIA, CHRONOS III)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKER_DIR = ROOT / "workers" / "aether-v5-athanasia"
RELEASE_DIR = ROOT / "releases" / "aether-v5.0-athanasia"
sys.path.insert(0, str(ROOT / "sdk"))

import aether_v5_client as sdk


def _find_wrangler_cmd() -> list[str]:
    win_cmd = ROOT / "workers" / "zcc-redirect" / "node_modules" / ".bin" / "wrangler.cmd"
    if os.name == "nt" and win_cmd.exists():
        return [str(win_cmd)]
    w = shutil.which("wrangler")
    if w:
        return [w]
    return ["npx", "wrangler"]


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _http_raw(method: str, url: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, dict, dict]:
    hdrs = {"content-type": "application/json", "user-agent": "aether-v5-test/5.0"}
    if headers:
        hdrs.update(headers)
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20.0) as r:
            return r.status, dict(r.headers), json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers), json.loads(err.read().decode("utf-8"))


class TestAetherV5Athanasia(unittest.TestCase):
    proc = None
    base_url = None
    dev_trust_root = None
    client = None
    metron_evidence: list[dict] = []

    @classmethod
    def setUpClass(cls) -> None:
        port = _find_free_port()
        cls.base_url = f"http://127.0.0.1:{port}"
        cmd = _find_wrangler_cmd() + [
            "dev", "--config", str(WORKER_DIR / "wrangler.toml"),
            "--ip", "127.0.0.1", "--port", str(port), "--local",
            "--show-interactive-dev-session=false",
        ]
        cls.proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        deadline = time.time() + 45.0
        ready = False
        while time.time() < deadline:
            try:
                st, _, data = _http_raw("GET", f"{cls.base_url}/health")
                if st == 200 and data.get("ok"):
                    ready = True
                    break
            except Exception:
                time.sleep(0.5)
        if not ready:
            cls.tearDownClass()
            raise RuntimeError("Local wrangler dev failed to start within 45s")
        # Fetch ephemeral dev trust root explicitly (strict client requires trust_root passed explicitly!)
        cls.dev_trust_root = sdk.AetherV5Client(cls.base_url, allow_insecure_tofu=True).require_pinned_trust_root()
        cls.client = sdk.AetherV5Client(cls.base_url, trust_root=cls.dev_trust_root)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.proc is not None and cls.proc.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(cls.proc.pid)], capture_output=True)
            else:
                cls.proc.terminate()
            cls.proc.wait(timeout=5)
        if cls.proc is not None and cls.proc.stdout is not None:
            cls.proc.stdout.close()

        # Persist METRON II resource qualification evidence
        if cls.metron_evidence:
            RELEASE_DIR.mkdir(parents=True, exist_ok=True)
            (RELEASE_DIR / "METRON_RESOURCE_QUALIFICATION.json").write_text(
                json.dumps({"version": "5.0.0", "evidence_class": "OBSERVED", "checks": cls.metron_evidence}, indent=2),
                encoding="utf-8",
            )

    def test_01_sphragis_ii_mandatory_external_trust_root(self) -> None:
        # Strict default client WITHOUT external trust_root MUST fail closed
        strict_default = sdk.AetherV5Client(self.base_url)
        with self.assertRaises(RuntimeError) as ctx:
            strict_default.execute("vec_fma_like_f32", {"n": 64})
        self.assertIn("SPHRAGIS II Security Error", str(ctx.exception))

        # Retired predecessor key (v3.0) marked retired_predecessor in trusted_keys MUST be rejected
        bad_tr = json.loads(json.dumps(self.dev_trust_root))
        for tk in bad_tr["trusted_keys"]:
            if tk["key_id"] == self.dev_trust_root["active_key_id"]:
                tk["status"] = "retired_predecessor"
        res_raw = self.client.execute("vec_fma_like_f32", {"n": 64}, verify=True)
        self.assertFalse(sdk.verify_receipt_offline(res_raw["receipt"], bad_tr)["valid"])

    def test_02_metron_ii_exact_bytes_hex_and_linear_memory_accounting(self) -> None:
        # 1. Verify sha256_bytes scales ops & working_set when given explicit 4,096-byte bytes_hex!
        r_small = self.client.execute("sha256_bytes", {"n": 1024}, verify=True)
        hex_4096 = "ab" * 4096
        r_large = self.client.execute("sha256_bytes", {"bytes_hex": hex_4096}, verify=True)
        ops_small = r_small["resource_accounting"]["op_count"]
        ops_large = r_large["resource_accounting"]["op_count"]
        self.assertGreater(ops_large, ops_small * 3)
        self.assertEqual(r_small["resource_accounting"]["wasm_linear_memory_bytes"], 262144)
        self.assertLess(r_large["resource_accounting"]["working_set_bytes"], 16384)
        self.__class__.metron_evidence.append({
            "check": "sha256_bytes_hex_scaling",
            "ops_1024B": ops_small,
            "ops_4096B_hex": ops_large,
            "wasm_linear_memory_bytes": r_large["resource_accounting"]["wasm_linear_memory_bytes"],
            "working_set_4096B": r_large["resource_accounting"]["working_set_bytes"],
        })

        # 2. Requesting max_wasm_linear_memory_bytes < 262144 MUST fail closed with 422!
        st_lin, _, body_lin = _http_raw("POST", f"{self.base_url}/v1/execute", {
            "kernel": "fft_1d", "params": {"n": 64},
            "budget": {"max_ops": 500000, "max_working_set_bytes": 65536, "max_wasm_linear_memory_bytes": 65536},
        })
        self.assertEqual(st_lin, 422)
        self.assertIn("linear memory exceeded", body_lin["error"])
        self.__class__.metron_evidence.append({"check": "linear_memory_cap_enforced_422", "status": st_lin, "error": body_lin["error"]})

        # 3. Post-binding cumulative DAG budget trap: stage 1 fits max_ops=4500, stage 2 receives 4096 B bytes_hex from stage 1!
        # Wait: stage 1 vec_fma n=1024 = 2048 ops; pre-stage dummy sha256_bytes default n=1024 = 15232 ops -> wait!
        # Make stage 2 explicitly params={"n": 1} (pre-estimate = 1 block = 896 ops; total pre = 2944 ops <= 6000!)
        # After stage 1 binds out_bytes_hex (4096 B -> 65 SHA blocks -> 58,240 ops), cumulative ops = 60,288 > 6,000 -> MUST 422 BEFORE stage 2!
        st_dag, _, body_dag = _http_raw("POST", f"{self.base_url}/v1/dag", {
            "budget": {"max_ops": 6000, "max_working_set_bytes": 65536, "max_wasm_linear_memory_bytes": 262144},
            "stages": [
                {"id": "fma", "kernel": "vec_fma_like_f32", "params": {"n": 1024}},
                {"id": "hash", "kernel": "sha256_bytes", "depends_on": ["fma"], "input_from": {"stage": "fma", "field": "out_bytes_hex"}, "params": {"n": 1}},
            ],
        })
        self.assertEqual(st_dag, 422)
        self.assertEqual(body_dag.get("phase"), "post_binding_metron_ii_gate")
        self.assertEqual(body_dag.get("failed_at_stage"), "hash")
        self.__class__.metron_evidence.append({"check": "post_binding_dag_budget_trap_422", "status": st_dag, "failed_at_stage": body_dag.get("failed_at_stage"), "phase": body_dag.get("phase")})

        # 4. OOB gemm_i8 n=64 rejected cleanly with 400
        st_oob, _, _ = _http_raw("POST", f"{self.base_url}/v1/execute", {"kernel": "gemm_i8", "params": {"n": 64}})
        self.assertEqual(st_oob, 400)

    def test_03_all_17_kernels_and_chronos_iii_dag_replay(self) -> None:
        genomes = self.client.genomes()["promoted"]
        self.assertEqual(len(genomes), 17)
        for g in genomes:
            r = self.client.execute(g["kernel"], g["default_params"], verify=True)
            self.assertTrue(r["offline_verified"]["valid"])

        tpls = self.client.dag_templates()["templates"]
        bundle = self.client.execute_dag(tpls["wave-to-fft-spectral"], verify=True)
        self.assertTrue(bundle["offline_verified"]["valid"])

        replay = self.client.replay_dag(bundle, verify=True)
        self.assertTrue(replay["replay_match"])

        # Verify with JS SDK too
        node_code = (
            "import { verifyDagOffline } from './sdk/aether_v5_client.mjs';"
            "const d = JSON.parse(process.argv[1]);"
            "const r = await verifyDagOffline(d.bundle, d.tr);"
            "if (!r.valid) { console.error(r); process.exit(1); }"
        )
        subprocess.check_call(["node", "--input-type=module", "-e", node_code, json.dumps({"bundle": bundle, "tr": self.dev_trust_root})], cwd=ROOT)

    def test_04_rate_limit_and_cycle_rejection(self) -> None:
        st_cyc, _, body_cyc = _http_raw("POST", f"{self.base_url}/v1/dag", {
            "stages": [
                {"id": "a", "kernel": "vec_fma_like_f32", "depends_on": ["b"], "params": {"n": 16}},
                {"id": "b", "kernel": "fnv1a_hash32", "depends_on": ["a"], "params": {"n": 16}},
            ]
        })
        self.assertEqual(st_cyc, 400)
        self.assertIn("Cycle", body_cyc["error"])

        statuses = []
        for _ in range(4):
            sc, _, _ = _http_raw("POST", f"{self.base_url}/v1/execute", {"kernel": "anima_micro_step", "params": {"steps": 4}}, headers={"x-aether-rate-bucket-limit": "3"})
            statuses.append(sc)
        self.assertEqual(statuses[:3], [200, 200, 200])
        self.assertEqual(statuses[3], 429)

    def test_05_capabilities_health_openapi_and_receipt_cli(self) -> None:
        st_cap, _, cap = _http_raw("GET", f"{self.base_url}/v1/capabilities")
        self.assertEqual(st_cap, 200)
        self.assertEqual(cap["promoted_kernels_count"], 17)
        self.assertEqual(cap["trust_scheme"], "SPHRAGIS-II-ECDSA-P256-PINNED")
        self.assertEqual(cap["build_fingerprints"]["wasm_scalar_sha256"], self.dev_trust_root["wasm_scalar_sha256"])
        self.assertEqual(cap["build_fingerprints"]["wasm_simd128_sha256"], self.dev_trust_root["wasm_simd128_sha256"])

        st_hlth, _, hlth = _http_raw("GET", f"{self.base_url}/v1/health")
        self.assertEqual(st_hlth, 200)
        self.assertTrue(hlth["ok"])
        self.assertEqual(hlth["build_fingerprints"]["deployment_manifest_sha256"], self.dev_trust_root["deployment_manifest_sha256"])

        st_oa, _, oa = _http_raw("GET", f"{self.base_url}/openapi.json")
        self.assertEqual(st_oa, 200)
        self.assertEqual(oa["openapi"], "3.1.0")
        self.assertIn("/v1/capabilities", oa["paths"])

        # Exercise standalone receipt verifier CLI across valid single, valid DAG, tampered & retired-key cases
        res_single = self.client.execute("vec_fma_like_f32", {"n": 64}, verify=True)
        tpls = self.client.dag_templates()["templates"]
        bundle = self.client.execute_dag(tpls["fma-to-hash-attest"], verify=True)
        cli_path = ROOT / "tools" / "aether_verify_receipt.py"

        with tempfile.TemporaryDirectory(prefix="aether_v5_cli_") as td:
            tdir = Path(td)
            tr_p = tdir / "tr.json"
            s_p = tdir / "single.json"
            d_p = tdir / "dag.json"
            bad_p = tdir / "tampered.json"
            ret_tr_p = tdir / "retired_tr.json"

            tr_p.write_text(json.dumps(self.dev_trust_root), encoding="utf-8")
            s_p.write_text(json.dumps(res_single), encoding="utf-8")
            d_p.write_text(json.dumps(bundle), encoding="utf-8")

            tampered = json.loads(json.dumps(res_single))
            tampered["receipt"]["output_sha256"] = ("0" if tampered["receipt"]["output_sha256"][0] != "0" else "1") + tampered["receipt"]["output_sha256"][1:]
            bad_p.write_text(json.dumps(tampered), encoding="utf-8")

            retired_tr = json.loads(json.dumps(self.dev_trust_root))
            for tk in retired_tr["trusted_keys"]:
                if tk["key_id"] == self.dev_trust_root["active_key_id"]:
                    tk["status"] = "retired_predecessor"
            ret_tr_p.write_text(json.dumps(retired_tr), encoding="utf-8")

            p1 = subprocess.run([sys.executable, "-O", "-B", "-W", "error::ResourceWarning", str(cli_path), "--receipt", str(s_p), "--trust-root", str(tr_p)], capture_output=True, text=True)
            self.assertEqual(p1.returncode, 0, p1.stdout + p1.stderr)
            p2 = subprocess.run([sys.executable, "-O", "-B", "-W", "error::ResourceWarning", str(cli_path), "--receipt", str(d_p), "--trust-root", str(tr_p)], capture_output=True, text=True)
            self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
            p3 = subprocess.run([sys.executable, "-O", "-B", "-W", "error::ResourceWarning", str(cli_path), "--receipt", str(bad_p), "--trust-root", str(tr_p)], capture_output=True, text=True)
            self.assertEqual(p3.returncode, 1)
            p4 = subprocess.run([sys.executable, "-O", "-B", "-W", "error::ResourceWarning", str(cli_path), "--receipt", str(s_p), "--trust-root", str(ret_tr_p)], capture_output=True, text=True)
            self.assertEqual(p4.returncode, 1)


if __name__ == "__main__":
    unittest.main()
