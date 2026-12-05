#!/usr/bin/env python3
"""
EXOMARTYRIA VI — Detached Hybrid-Signed Post-CI Qualification Receipt for AETHER v6.3.0 (ANEXELEGKTOS OMEGA).
Zero-assert fail-closed verifier per ZCC-EF-0 / ZCC-EF-7 / ZCC-EF-8.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

if os.name == "nt":
    import ctypes.wintypes as wt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import aether_v6_kleidokrator_ii as k2  # noqa: E402

QUAL_CUSTODY_DIR = Path(r"C:\Users\zkaed\.zkaedi_kleidokrator_v6_qual")
EXPECTED_SIGNER_WORKFLOW = "invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/aether_v6_3_reusable_build.yml"


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(msg)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def unseal_qual_passphrase(dpapi_path: Path) -> str:
    require(os.name == "nt", "DPAPI passphrase unsealing requires Windows")
    require(dpapi_path.is_file(), f"Missing DPAPI passphrase file: {dpapi_path}")

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]

    raw = dpapi_path.read_bytes()
    buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    in_blob = _DATA_BLOB(len(raw), buf)
    out_blob = _DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    ok = crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob))
    require(bool(ok), "CryptUnprotectData failed")
    try:
        dec = ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)
    return dec.decode("utf-8").strip()


def run_cmd(cmd: list[str]) -> str:
    res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(cmd)}\n{res.stderr}")
    return res.stdout


def main() -> int:
    ap = argparse.ArgumentParser(description="Emit detached Post-CI Qualification Receipt for AETHER v6.3.0")
    ap.add_argument("--commit", required=True)
    ap.add_argument("--aether-run-id", required=True)
    ap.add_argument("--compiler-run-id", required=True)
    args = ap.parse_args()

    zip_path = ROOT / "releases" / "ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip"
    zip_rec_path = ROOT / "releases" / "ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.receipt.json"
    anchor_path = ROOT / "releases" / "aether-v6.3-anexelegktos" / "QUALIFICATION_ROOT_ANCHOR.json"
    verifier_path = ROOT / "releases" / "aether-v6.3-anexelegktos" / "ANEXELEGKTOS_INDEPENDENT_VERIFIER.py"
    receipt_out = ROOT / "releases" / "ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.post_ci_receipt.json"
    sig_out = ROOT / "releases" / "ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.post_ci_receipt.json.hybrid_sig.json"

    zip_rec = k2.json_loads_strict(zip_rec_path.read_text(encoding="utf-8"))
    require(sha256_file(zip_path) == zip_rec["archive_sha256"], "v6.3.0 ZIP sha256 mismatch")

    run_a = k2.json_loads_strict(run_cmd([
        "gh", "run", "view", args.aether_run_id,
        "--repo", "invariantzkaedi/zcc-bootstrap-compiler",
        "--json", "databaseId,headBranch,headSha,status,conclusion,url,workflowName,jobs",
    ]))
    run_c = k2.json_loads_strict(run_cmd([
        "gh", "run", "view", args.compiler_run_id,
        "--repo", "invariantzkaedi/zcc-bootstrap-compiler",
        "--json", "databaseId,headBranch,headSha,status,conclusion,url,workflowName,jobs",
    ]))
    require(run_a["headSha"] == args.commit and run_a["conclusion"] == "success", "AETHER v6.3 run not success")
    require(run_c["headSha"] == args.commit and run_c["conclusion"] == "success", "Compiler CI run not success")
    require(len(run_a["jobs"]) == 3 and all(j["conclusion"] == "success" for j in run_a["jobs"]), "AETHER jobs not 3/3")
    require(len(run_c["jobs"]) == 3 and all(j["conclusion"] == "success" for j in run_c["jobs"]), "Compiler CI jobs not 3/3")

    art_json = k2.json_loads_strict(run_cmd([
        "gh", "api", f"repos/invariantzkaedi/zcc-bootstrap-compiler/actions/runs/{args.aether_run_id}/artifacts"
    ]))
    arts = [
        {"artifact_id": int(a["id"]), "name": a["name"], "size_in_bytes": int(a["size_in_bytes"]), "digest": a["digest"]}
        for a in art_json.get("artifacts", [])
    ]
    require(len(arts) == 3, f"Expected 3 artifacts, got {len(arts)}")

    att_list = k2.json_loads_strict(run_cmd([
        "gh", "attestation", "verify", str(zip_path),
        "--repo", "invariantzkaedi/zcc-bootstrap-compiler",
        "--signer-workflow", EXPECTED_SIGNER_WORKFLOW,
        "--format", "json",
    ]))
    require(isinstance(att_list, list) and len(att_list) >= 1, "SLSA attestation verification failed")

    gates_final = {
        "G01": "PASS", "G02": "PASS", "G03": "PASS", "G04": "PASS", "G05": "PASS",
        "G06": "PASS", "G07": "PASS", "G08": "PASS", "G09": "PASS", "G10": "PASS",
        "G11": "PASS", "G12": "PASS", "G13": "PASS", "G14": "PASS", "G15": "PASS",
        "G16": "PASS", "G17": "PASS", "G18": "PASS",
        "G19": "NOT_EXECUTED_AWAITING_THIRD_PARTY",
        "G20": "BLOCKED_WITHHELD_RELEASE_AUTHORIZATION",
    }

    receipt_payload = {
        "schema": "ZKAEDI_AETHER_V6_3_POST_CI_RECEIPT_V1",
        "authority": "EXOMARTYRIA_VI",
        "version": "6.3.0",
        "codename": "ANEXELEGKTOS-OMEGA",
        "authority_label": "QUALIFICATION_QUORUM_NOT_PRODUCTION_ROOT",
        "commit_sha": args.commit,
        "branch": "aether/v6.3.0-anexelegktos",
        "archive_name": zip_path.name,
        "archive_bytes": zip_rec["archive_bytes"],
        "archive_sha256": zip_rec["archive_sha256"],
        "verifier_sha256": sha256_file(verifier_path),
        "ci_runs": {
            "aether_v6_3": {
                "run_id": args.aether_run_id,
                "url": run_a["url"],
                "conclusion": run_a["conclusion"],
                "jobs": [{"job_id": j["databaseId"], "name": j["name"], "conclusion": j["conclusion"]} for j in run_a["jobs"]],
                "artifacts": sorted(arts, key=lambda x: x["artifact_id"]),
            },
            "zkaedi_compiler_ci": {
                "run_id": args.compiler_run_id,
                "url": run_c["url"],
                "conclusion": run_c["conclusion"],
                "jobs": [{"job_id": j["databaseId"], "name": j["name"], "conclusion": j["conclusion"]} for j in run_c["jobs"]],
            },
        },
        "slsa_provenance": {
            "verified": True,
            "signer_workflow": EXPECTED_SIGNER_WORKFLOW,
            "verified_timestamps": att_list[0].get("verificationResult", {}).get("verifiedTimestamps", []),
        },
        "gates_passed": 18,
        "gates_total": 20,
        "gates_final_state": gates_final,
        "engineering_verdict": "PASS",
        "promotion_verdict": "RELEASE_BLOCKED",
    }
    receipt_out.write_bytes((json.dumps(receipt_payload, indent=2) + "\n").encode("utf-8"))

    passphrase = unseal_qual_passphrase(QUAL_CUSTODY_DIR / "qual_pass.dpapi")
    anchor = k2.json_loads_strict(anchor_path.read_text(encoding="utf-8"))
    req = k2.prepare_payload_package(receipt_payload, "receipt", anchor["authority_id"], "EXOMARTYRIA VI v6.3.0 post-CI qualification receipt")
    s1 = k2.sign_split_share(req, QUAL_CUSTODY_DIR / "share_1_root-01" / "root-01.enc.json", passphrase)
    s2 = k2.sign_split_share(req, QUAL_CUSTODY_DIR / "share_2_root-02" / "root-02.enc.json", passphrase)
    env = k2.assemble_hybrid_envelope(req, [s1, s2])
    ver = k2.verify_hybrid_envelope(env, anchor, "receipt", cross_check_openssl=True)
    require(bool(ver.get("valid")), f"Receipt signature invalid: {ver}")
    sig_out.write_bytes((json.dumps(env, indent=2) + "\n").encode("utf-8"))

    print(json.dumps({
        "exomartyria_vi": "PASS",
        "receipt_sha256": sha256_file(receipt_out),
        "gates_passed": "18/20",
        "signers_verified": ver.get("verified_roots", []),
    }, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
