#!/usr/bin/env python3
"""
EXOMARTYRIA IV — Detached Hybrid-Signed Post-CI Qualification Receipt for AETHER v6.0.0.
Zero-assert fail-closed implementation per ZCC-EF-0 / ZCC-EF-7 / ZCC-EF-8.
Preserves releases/ZKAEDI_AETHER_V6_0_AUTOKRATOR.zip bit-identical on disk.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import aether_v6_kleidokrator_ii as k2  # noqa: E402

EXPECTED_COMMIT = "1178b9252c7a4e626ca8d8da9fba2a3c1ecd7fe5"
EXPECTED_BRANCH = "aether/v6.0.0-autokrator"
EXPECTED_ARCHIVE_SHA256 = "f4e9348e24273b12bb51b6612261e248ab1223b930f8f38c8f2f650e459841c8"
EXPECTED_ARCHIVE_BYTES = 6335250
EXPECTED_RUN_ID = "47503339322"
EXPECTED_SIGNER_WORKFLOW = "invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/aether_v6_0_reusable_build.yml"
QUAL_CUSTODY_DIR = Path(r"C:\Users\zkaed\.zkaedi_kleidokrator_v6_qual")

EXPECTED_JOBS = {
    145622036393,
    145622036602,
    145622036643,
}
EXPECTED_ARTIFACTS = {
    "aether-v6-0-ci-linux-offline": {
        "id": 15925711505,
        "size_in_bytes": 1289882,
        "digest": "sha256:d126e0329af5d8b146620a8aeb7a1cc9a873737de534f1e87486fdfca8bcb291",
    },
    "aether-v6-0-ci-windows": {
        "id": 15925337346,
        "size_in_bytes": 4178,
        "digest": "sha256:a9898510284e787d5c1c5cfb133da43bac2eac7bd8b18f93082065bf469b4c75",
    },
    "aether-v6-0-ci-macos-arm64": {
        "id": 15925172822,
        "size_in_bytes": 3674,
        "digest": "sha256:2f88968a407157509cf04e1645bb429cc89fed0ebc2b9fee192f02ae7bce8a80",
    },
}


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


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def unseal_qual_passphrase(dpapi_path: Path) -> str:
    require(os.name == "nt", "DPAPI passphrase unsealing requires Windows")
    require(dpapi_path.is_file(), f"Missing DPAPI passphrase file: {dpapi_path}")
    raw = dpapi_path.read_bytes()
    buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    in_blob = _DATA_BLOB(len(raw), buf)
    out_blob = _DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)
    )
    require(bool(ok), "CryptUnprotectData failed on qual_pass.dpapi")
    try:
        dec = ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)
    return dec.decode("utf-8").strip()


def run_cmd(cmd: list[str]) -> str:
    res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        raise RuntimeError(
            f"Command failed ({res.returncode}): {' '.join(cmd)}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return res.stdout


def main() -> int:
    zip_path = ROOT / "releases" / "ZKAEDI_AETHER_V6_0_AUTOKRATOR.zip"
    anchor_path = ROOT / "releases" / "aether-v6.0-autokrator" / "QUALIFICATION_ROOT_ANCHOR.json"
    verdict_path = ROOT / "releases" / "aether-v6.0-autokrator" / "AUTOKRATOR_GATE_VERDICT.json"
    receipt_out = ROOT / "releases" / "ZKAEDI_AETHER_V6_0_AUTOKRATOR.zip.post_ci_receipt.json"
    sig_out = ROOT / "releases" / "ZKAEDI_AETHER_V6_0_AUTOKRATOR.zip.post_ci_receipt.json.hybrid_sig.json"

    require(zip_path.is_file(), f"Missing archive: {zip_path}")
    require(anchor_path.is_file(), f"Missing anchor: {anchor_path}")
    require(verdict_path.is_file(), f"Missing verdict: {verdict_path}")

    actual_bytes = zip_path.stat().st_size
    actual_sha = sha256_file(zip_path)
    require(actual_bytes == EXPECTED_ARCHIVE_BYTES, f"Archive bytes mismatch: {actual_bytes}")
    require(actual_sha == EXPECTED_ARCHIVE_SHA256, f"Archive sha256 mismatch: {actual_sha}")

    print("[EXOMARTYRIA IV] Querying GitHub CI Run #47503339322...", flush=True)
    run_raw = run_cmd([
        "gh", "run", "view", EXPECTED_RUN_ID,
        "--repo", "invariantzkaedi/zcc-bootstrap-compiler",
        "--json", "databaseId,headBranch,headSha,status,conclusion,url,workflowName,createdAt,updatedAt,jobs",
    ])
    run_info = k2.json_loads_strict(run_raw)
    require(str(run_info.get("databaseId")) == EXPECTED_RUN_ID, "Unexpected run ID")
    require(run_info.get("headSha") == EXPECTED_COMMIT, f"headSha mismatch: {run_info.get('headSha')}")
    require(run_info.get("headBranch") == EXPECTED_BRANCH, f"headBranch mismatch: {run_info.get('headBranch')}")
    require(run_info.get("conclusion") == "success", f"Run conclusion not success: {run_info.get('conclusion')}")

    jobs_out = []
    seen_job_ids = set()
    for j in run_info.get("jobs", []):
        jid = int(j["databaseId"])
        seen_job_ids.add(jid)
        require(j.get("conclusion") == "success", f"Job {jid} not success: {j.get('conclusion')}")
        jobs_out.append({
            "job_id": jid,
            "name": j["name"],
            "status": j["status"],
            "conclusion": j["conclusion"],
            "url": j["url"],
        })
    require(seen_job_ids == EXPECTED_JOBS, f"Job IDs mismatch: {seen_job_ids}")

    print("[EXOMARTYRIA IV] Querying CI artifacts for Run #47503339322...", flush=True)
    art_raw = run_cmd([
        "gh", "api",
        f"repos/invariantzkaedi/zcc-bootstrap-compiler/actions/runs/{EXPECTED_RUN_ID}/artifacts",
    ])
    art_json = k2.json_loads_strict(art_raw)
    arts_out = []
    seen_art_names = set()
    for a in art_json.get("artifacts", []):
        name = a["name"]
        if name not in EXPECTED_ARTIFACTS:
            continue
        exp = EXPECTED_ARTIFACTS[name]
        require(int(a["id"]) == exp["id"], f"Artifact ID mismatch for {name}: {a['id']}")
        require(int(a["size_in_bytes"]) == exp["size_in_bytes"], f"Artifact size mismatch for {name}")
        require(a.get("digest") == exp["digest"], f"Artifact digest mismatch for {name}: {a.get('digest')}")
        seen_art_names.add(name)
        arts_out.append({
            "artifact_id": int(a["id"]),
            "name": name,
            "size_in_bytes": int(a["size_in_bytes"]),
            "digest": a["digest"],
            "expired": bool(a.get("expired", False)),
        })
    require(seen_art_names == set(EXPECTED_ARTIFACTS.keys()), f"Missing artifacts: {seen_art_names}")

    print("[EXOMARTYRIA IV] Verifying SLSA build provenance attestation via gh CLI...", flush=True)
    att_raw = run_cmd([
        "gh", "attestation", "verify", str(zip_path),
        "--repo", "invariantzkaedi/zcc-bootstrap-compiler",
        "--signer-workflow", EXPECTED_SIGNER_WORKFLOW,
        "--format", "json",
    ])
    att_list = k2.json_loads_strict(att_raw)
    require(isinstance(att_list, list) and len(att_list) >= 1, "No matching SLSA attestation returned")
    att_entry = att_list[0]
    tlog_entries = att_entry.get("verificationResult", {}).get("verifiedTimestamps", [])

    pre_verdict = k2.json_loads_strict(verdict_path.read_text(encoding="utf-8"))
    gates_in = pre_verdict["gates"]
    gates_final = {}
    passed_count = 0
    for gid in sorted(gates_in.keys()):
        g = dict(gates_in[gid])
        if gid in ("G14", "G15"):
            g["status"] = "PASS"
            g["evidence_class"] = "OBSERVED"
            g["reconciled_by"] = "EXOMARTYRIA_IV_POST_CI_RECEIPT"
        if g["status"] == "PASS":
            passed_count += 1
        gates_final[gid] = g

    require(passed_count == 18, f"Expected 18/20 PASS gates, got {passed_count}")
    require(gates_final["G17"]["status"] == "BLOCKED_EXTERNAL_HARDWARE", "G17 must stay BLOCKED_EXTERNAL_HARDWARE")
    require(gates_final["G20"]["status"] == "BLOCKED_WITHHELD_RELEASE_AUTHORIZATION", "G20 must stay BLOCKED_WITHHELD_RELEASE_AUTHORIZATION")

    receipt_payload = {
        "schema": "ZKAEDI_AETHER_V6_POST_CI_RECEIPT_V1",
        "authority": "EXOMARTYRIA_IV",
        "version": "6.0.0",
        "codename": "AUTOKRATOR-OMEGA",
        "authority_label": "QUALIFICATION_QUORUM_NOT_PRODUCTION_ROOT",
        "supersedes_pending_fields_in": "releases/aether-v6.0-autokrator/AUTOKRATOR_GATE_VERDICT.json",
        "immutable_archive_preserved": True,
        "commit_sha": EXPECTED_COMMIT,
        "branch": EXPECTED_BRANCH,
        "archive_name": zip_path.name,
        "archive_bytes": actual_bytes,
        "archive_sha256": actual_sha,
        "ci_run": {
            "run_id": EXPECTED_RUN_ID,
            "workflow_name": run_info["workflowName"],
            "url": run_info["url"],
            "status": run_info["status"],
            "conclusion": run_info["conclusion"],
            "created_at": run_info.get("createdAt"),
            "updated_at": run_info.get("updatedAt"),
            "jobs": sorted(jobs_out, key=lambda x: x["job_id"]),
            "artifacts": sorted(arts_out, key=lambda x: x["artifact_id"]),
        },
        "slsa_provenance": {
            "verified": True,
            "signer_workflow": EXPECTED_SIGNER_WORKFLOW,
            "attestation_count": len(att_list),
            "verified_timestamps": tlog_entries,
        },
        "gates_passed": passed_count,
        "gates_total": len(gates_final),
        "gates_final_state": gates_final,
        "remaining_blockers": [
            "G17: Physical multi-device 2-of-3 root custody & HSM ceremony -> BLOCKED_EXTERNAL_HARDWARE",
            "G20: Immutable v6.0 publication authorization -> BLOCKED_WITHHELD_RELEASE_AUTHORIZATION",
        ],
        "engineering_verdict": "PASS",
        "promotion_verdict": "RELEASE_BLOCKED",
    }

    receipt_bytes = (json.dumps(receipt_payload, indent=2) + "\n").encode("utf-8")
    receipt_out.write_bytes(receipt_bytes)

    passphrase = unseal_qual_passphrase(QUAL_CUSTODY_DIR / "qual_pass.dpapi")
    anchor = k2.json_loads_strict(anchor_path.read_text(encoding="utf-8"))
    req = k2.prepare_payload_package(
        receipt_payload,
        message_type="receipt",
        authority_id="zkaedi-aether-v6-qual-quorum",
        purpose="EXOMARTYRIA IV detached post-CI qualification receipt for ZKAEDI AETHER v6.0.0",
    )
    share1 = QUAL_CUSTODY_DIR / "share_1_root-01" / "root-01.enc.json"
    share2 = QUAL_CUSTODY_DIR / "share_2_root-02" / "root-02.enc.json"
    sig1 = k2.sign_split_share(req, share1, passphrase)
    sig2 = k2.sign_split_share(req, share2, passphrase)
    envelope = k2.assemble_hybrid_envelope(req, [sig1, sig2])

    # Fail-closed self-verification of the freshly signed detached envelope
    verify_res = k2.verify_hybrid_envelope(
        envelope,
        anchor,
        expected_message_type="receipt",
        expected_authority_id="zkaedi-aether-v6-qual-quorum",
        cross_check_openssl=True,
    )
    require(bool(verify_res.get("valid", False)), f"Detached receipt verification failed: {verify_res}")

    sig_out.write_bytes((json.dumps(envelope, indent=2) + "\n").encode("utf-8"))

    # Confirm frozen v6.0.0 zip was untouched byte-for-byte
    post_sha = sha256_file(zip_path)
    require(post_sha == EXPECTED_ARCHIVE_SHA256, "v6.0.0 archive hash mutated unexpectedly!")

    print(
        json.dumps(
            {
                "exomartyria_iv": "PASS",
                "receipt_path": str(receipt_out.relative_to(ROOT)),
                "sig_path": str(sig_out.relative_to(ROOT)),
                "receipt_sha256": sha256_file(receipt_out),
                "archive_sha256_preserved": post_sha,
                "gates_passed": f"{passed_count}/{len(gates_final)}",
                "signers_verified": verify_res.get("verified_roots", []),
            },
            indent=2,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
