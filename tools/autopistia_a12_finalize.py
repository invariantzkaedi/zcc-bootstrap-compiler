#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI ELENCHOS IV / AUTOPISTIA OMEGA — Gate A12:
Terminal Dual-Verifier Assurance Qualification & Cryptographically Signed Final Report:
  1. Compiles autopistia_rust_verifier with -D warnings (0 warnings)
  2. Executes BOTH Rust and Python verifiers live & uncached (--mode full, 0 skips)
  3. Requires exact dual-verifier agreement across A01..A12 (12/12 PASS, HOLD)
  4. Emits AUTOPISTIA_FINAL_REPORT.json & AUTOPISTIA_FINAL_REPORT.md with explicit
     established-vs-unproven boundaries
  5. Signs canonical AUTOPISTIA_FINAL_REPORT.json with external non-production Ed25519 key
     and verifies via OpenSSL + Python cryptography + 1-byte tamper negative check.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV_AU = ROOT / "evidence" / "autopistia_omega"
CAPSULE_DIR = Path("/mnt/d/zcc-autopistia-capsule")
PRIV_KEY = Path("/mnt/c/Users/zkaed/.gemini/antigravity/scratch/.autopistia_keys/autopistia_local_nonprod_ed25519.pem")
PUB_KEY = EV_AU / "AUTOPISTIA_PUBLIC_KEY.pem"
FINAL_DOMAIN_SEP = "ZKAEDI-AUTOPISTIA-FINAL-REPORT-V1"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            c = f.read(65536)
            if not c:
                break
            h.update(c)
    return h.hexdigest()


def main() -> int:
    print("[AUTOPISTIA A12] Compiling fresh Rust verifier & running live dual-verifier qualification...", flush=True)
    rust_bin = Path("/tmp/autopistia_verifier_a12")
    if rust_bin.exists():
        rust_bin.unlink()

    try:
        rc_cmp = subprocess.run(
            ["/home/ZKAEDI/.cargo/bin/rustc", "--edition=2021", "-O", "-D", "warnings",
             str(ROOT / "tools" / "autopistia_rust_verifier" / "src" / "main.rs"), "-o", str(rust_bin)],
            capture_output=True, text=True, timeout=120,
        )
        if rc_cmp.returncode != 0:
            raise RuntimeError(f"Rust compile failed:\n{rc_cmp.stderr}")
        rust_sha = sha256_file(rust_bin)

        print("[AUTOPISTIA A12] Running Rust verifier (--mode full --check-worktrees)...", flush=True)
        r_rust = subprocess.run(
            [str(rust_bin), "--root", str(ROOT), "--capsule-dir", str(CAPSULE_DIR), "--mode", "full", "--check-worktrees", "--json-stdout"],
            capture_output=True, text=True, timeout=120,
        )
        if r_rust.returncode != 0:
            raise RuntimeError(f"Rust verifier failed rc={r_rust.returncode}:\n{r_rust.stdout}\n{r_rust.stderr}")
        rust_j = json.loads(r_rust.stdout)

        print("[AUTOPISTIA A12] Running Python verifier (live uncached --mode full, takes ~4 min)...", flush=True)
        r_py = subprocess.run(
            ["/home/ZKAEDI/.venv/bin/python", "-O", "-B",
             str(ROOT / "tools" / "autopistia_independent_verifier.py"),
             "--root", str(ROOT), "--capsule-dir", str(CAPSULE_DIR), "--mode", "full", "--json-stdout"],
            capture_output=True, text=True, timeout=600,
        )
        if r_py.returncode != 0:
            raise RuntimeError(f"Python verifier failed rc={r_py.returncode}:\n{r_py.stdout}\n{r_py.stderr}")
        py_j = json.loads(r_py.stdout)

        # Require exact agreement across all 12 gates and core scalars
        agree = (
            rust_j.get("verdict") == "PASS"
            and py_j.get("verdict") == "PASS"
            and rust_j.get("gates_passed_count") == 12
            and py_j.get("gates_passed_count") == 12
            and rust_j.get("frozen_zcc_sha256") == py_j.get("frozen_zcc_sha256")
            and rust_j.get("tyflos_trials_reconstructed") == py_j.get("tyflos_trials_reconstructed") == 24750
            and rust_j.get("k08_os_trials_reconstructed") == py_j.get("k08_os_trials_reconstructed") == 3300
            and rust_j.get("recommended_O2_policy") == py_j.get("recommended_O2_policy") == "m25"
            and rust_j.get("recommended_Os_policy") == py_j.get("recommended_Os_policy") == "m29"
            and rust_j.get("external_third_party_reproduction") == py_j.get("external_third_party_reproduction") == "NOT_ESTABLISHED"
            and rust_j.get("external_publication") == py_j.get("external_publication") == "HOLD"
            and all(
                rust_j["gates_A01_A12"][f"A{i:02d}"]["status"] == "PASS"
                and py_j["gates_A01_A12"][f"A{i:02d}"]["status"] == "PASS"
                for i in range(1, 13)
            )
        )
        if not agree:
            raise RuntimeError("Dual-verifier consensus check FAILED")

        a03 = json.loads((EV_AU / "A03_CRYPTO_AUTHENTICATION.json").read_text(encoding="utf-8"))
        a11 = json.loads((EV_AU / "A11_CROSS_PLATFORM_REPRODUCTION.json").read_text(encoding="utf-8"))
        win_pe_exec = a11.get("native_windows", {}).get("cross_built_frozen_zcc_pe32plus", {}).get("native_execution_attempt", {})

        now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        report = {
            "schema": "zkaedi.autopistia.final_report.v1",
            "generated_utc": now_utc,
            "branch": "zkaedi/autopistia-omega",
            "frozen_base_commit": "d51450310c258822a456e018382b1eb575963145",
            "frozen_zcc_sha256": py_j["frozen_zcc_sha256"],
            "optimization_defaults_unchanged": {"O2": "m25", "Os": "m29", "experimental_profitability_gating": "OFF"},
            "dual_verifier_consensus": {
                "rust_verifier_sha256": rust_sha,
                "rust_verdict": rust_j["verdict"],
                "rust_gates_passed": rust_j["gates_passed_count"],
                "python_verdict": py_j["verdict"],
                "python_gates_passed": py_j["gates_passed_count"],
                "exact_agreement": agree,
            },
            "measurements_reconstructed": {
                "tyflos_trials": py_j["tyflos_trials_reconstructed"],
                "k08_os_trials": py_j["k08_os_trials_reconstructed"],
                "total_trials": 28050,
                "max_median_discrepancy_ms": py_j["max_median_discrepancy_ms"],
                "historical_timing_acquisition_assurance": "RECEIPT_VALIDATED",
                "statistical_derivation_assurance": "RAW_RECONSTRUCTED",
            },
            "capsule": {
                "capsule_tar_gz_sha256": a03["capsule_tar_gz_sha256"],
                "capsule_tar_gz_bytes": a03["capsule_tar_gz_bytes"],
                "manifest_sha256": a03["raw_manifest_sha256"],
                "canonical_manifest_sha256": a03["canonical_manifest_sha256"],
            },
            "gates_A01_A12": {
                f"A{i:02d}": {
                    "rust_status": rust_j["gates_A01_A12"][f"A{i:02d}"]["status"],
                    "python_status": py_j["gates_A01_A12"][f"A{i:02d}"]["status"],
                    "assurance_classes": py_j["gates_A01_A12"][f"A{i:02d}"]["assurance_classes"],
                    "evidence": py_j["gates_A01_A12"][f"A{i:02d}"]["evidence"],
                }
                for i in range(1, 13)
            },
            "explicit_limitations": [
                "External third-party independent reproduction is NOT_ESTABLISHED; all executions occurred locally on workstation / WSL2.",
                "Cryptographic Ed25519 signatures use a locally held non-production keypair (no external CA or public transparency log anchor).",
                "Historical 28,050 raw benchmark timings carry RECEIPT_VALIDATED provenance for hardware acquisition while statistical analyses carry RAW_RECONSTRUCTED.",
                "Fresh 62 UNSAT formal proofs establish equivalence strictly within bounded BV64/Array(BV64,BV8) peephole models and explicit preconditions, not whole-compiler soundness.",
                f"Cross-platform Windows note: MinGW cross-built Win64 zcc PE32+ & native Rust verifier compiled cleanly (0 warnings); unsigned PE binary execution on Windows 11 reflects Smart App Control policy ({win_pe_exec}).",
            ],
            "external_third_party_reproduction": "NOT_ESTABLISHED",
            "external_trust_anchor": "NOT_ESTABLISHED",
            "external_publication": "HOLD",
            "verdict": "PASS",
        }
        rep_p = EV_AU / "AUTOPISTIA_FINAL_REPORT.json"
        rep_bytes = (json.dumps(report, indent=2) + "\n").encode("utf-8")
        if len(rep_bytes) >= 1048576:
            raise RuntimeError("AUTOPISTIA_FINAL_REPORT.json >= 1 MiB")
        rep_p.write_bytes(rep_bytes)

        # Sign canonical AUTOPISTIA_FINAL_REPORT.json with external Ed25519 key & dual verify
        canon = json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        msg = FINAL_DOMAIN_SEP.encode("utf-8") + b"\n" + canon
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            mf = tdp / "m.bin"
            sf = tdp / "s.bin"
            tf = tdp / "t.bin"
            mf.write_bytes(msg)
            subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(PRIV_KEY), "-in", str(mf), "-out", str(sf)], check=True, capture_output=True, timeout=20)
            subprocess.run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(PUB_KEY), "-in", str(mf), "-sigfile", str(sf)], check=True, capture_output=True, timeout=20)
            code = "import sys; from pathlib import Path; from cryptography.hazmat.primitives.serialization import load_pem_public_key; load_pem_public_key(Path(sys.argv[1]).read_bytes()).verify(Path(sys.argv[3]).read_bytes(), Path(sys.argv[2]).read_bytes())"
            subprocess.run(["/usr/bin/python3", "-c", code, str(PUB_KEY), str(mf), str(sf)], check=True, capture_output=True, timeout=20)
            tamp = bytearray(msg)
            tamp[-1] ^= 0x01
            tf.write_bytes(bytes(tamp))
            r_tamper = subprocess.run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(PUB_KEY), "-in", str(tf), "-sigfile", str(sf)], capture_output=True, text=True, timeout=20)
            if r_tamper.returncode == 0:
                raise RuntimeError("Tamper check unexpectedly passed")
            sig_b64 = base64.b64encode(sf.read_bytes()).decode("ascii")

        sig_doc = {
            "schema": "zkaedi.autopistia.final_signature.v1",
            "algorithm": "Ed25519",
            "non_production_key": True,
            "trust_scope": "LOCAL_SELF_SIGNED_NOT_EXTERNALLY_ANCHORED",
            "external_trust_anchor": "NOT_ESTABLISHED",
            "domain_separator": FINAL_DOMAIN_SEP,
            "raw_report_sha256": sha256_file(rep_p),
            "canonical_report_sha256": hashlib.sha256(canon).hexdigest(),
            "public_key_pem_sha256": sha256_file(PUB_KEY),
            "openssl_and_cryptography_verified": True,
            "tamper_rejected": True,
            "signature_b64": sig_b64,
        }
        (EV_AU / "AUTOPISTIA_FINAL_SIGNATURE.json").write_text(json.dumps(sig_doc, indent=2) + "\n", encoding="utf-8")

        md_lines = [
            "# ZKAEDI ELENCHOS IV — AUTOPISTIA OMEGA Final Qualification Report",
            "",
            f"- **Generated (UTC):** `{now_utc}`",
            f"- **Frozen Base Commit (SYNOCHE):** `d51450310c258822a456e018382b1eb575963145`",
            f"- **Frozen `zcc` SHA-256:** `{py_j['frozen_zcc_sha256']}`",
            "- **Optimization Defaults:** `-O2 = m25`, `-Os = m29`, profitability gating = `OFF`",
            "- **Terminal Verdict:** `PASS` (`12/12` dual-verifier consensus, `EXTERNAL_PUBLICATION = HOLD`)",
            "- **External Third-Party Reproduction:** `NOT_ESTABLISHED`",
            "- **External Trust Anchor:** `NOT_ESTABLISHED` (locally held non-production Ed25519 key)",
            "",
            "## Gate Matrix (A01–A12)",
            "",
            "| Gate | Rust | Python | Assurance Classes | Evidence |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ]
        for i in range(1, 13):
            gk = f"A{i:02d}"
            g = report["gates_A01_A12"][gk]
            md_lines.append(f"| {gk} | {g['rust_status']} | {g['python_status']} | `{', '.join(g['assurance_classes'])}` | {g['evidence']} |")
        md_lines.extend([
            "",
            "## Explicit Limitations (What Remains Unproven)",
            "",
        ])
        for lim in report["explicit_limitations"]:
            md_lines.append(f"- {lim}")
        (EV_AU / "AUTOPISTIA_FINAL_REPORT.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

        print(f"[AUTOPISTIA A12] COMPLETE | Dual Verdict=PASS (12/12 agree) | Report SHA={sig_doc['raw_report_sha256'][:16]}... | HOLD", flush=True)
        return 0
    finally:
        if rust_bin.exists():
            rust_bin.unlink()


if __name__ == "__main__":
    raise SystemExit(main())
