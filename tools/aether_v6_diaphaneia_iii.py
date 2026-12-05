#!/usr/bin/env python3
"""ZKAEDI AETHER v6.0.0 ("AUTOKRATOR OMEGA") — DIAPHANEIA III Transparency Bundle & Witness Scope.

Constructs a deterministic RFC-6962-style binary Merkle inclusion proof binding the frozen v5.1.0
external anchor, v5.1.0 SLSA/Rekor witness reference, and v6.0.0 capability/threshold artifacts.
Explicitly marks independent non-GitHub third-party log witnessing as BLOCKED_EXTERNAL_OPERATOR.
ZERO Python assert statements.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REL_V60 = ROOT / "releases" / "aether-v6.0-autokrator"
REL_V51 = ROOT / "releases" / "aether-v5.1-athanasia"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def merkle_tree_and_proofs(leaves: list[tuple[str, str]]) -> tuple[str, list[dict]]:
    if not leaves:
        raise ValueError("Cannot build Merkle tree from empty leaves")
    leaf_nodes = [hashlib.sha256(b"\x00" + bytes.fromhex(h)).hexdigest() for _, h in leaves]
    levels: list[list[str]] = [leaf_nodes]
    cur = leaf_nodes
    while len(cur) > 1:
        nxt = []
        for i in range(0, len(cur), 2):
            left = cur[i]
            right = cur[i + 1] if i + 1 < len(cur) else left
            nxt.append(hashlib.sha256(b"\x01" + bytes.fromhex(left) + bytes.fromhex(right)).hexdigest())
        levels.append(nxt)
        cur = nxt

    root = levels[-1][0]
    proofs = []
    for idx, (label, raw_sha) in enumerate(leaves):
        audit_path = []
        pos = idx
        for lvl in levels[:-1]:
            sib_idx = pos ^ 1
            if sib_idx >= len(lvl):
                sib_idx = pos
            audit_path.append({
                "side": "right" if (pos % 2 == 0) else "left",
                "hash": lvl[sib_idx],
            })
            pos //= 2
        proofs.append({
            "index": idx,
            "label": label,
            "entry_sha256": raw_sha,
            "leaf_hash": leaf_nodes[idx],
            "audit_path": audit_path,
        })
    return root, proofs


def verify_merkle_inclusion(leaf_sha: str, proof_entry: dict, expected_root: str) -> bool:
    h = hashlib.sha256(b"\x00" + bytes.fromhex(leaf_sha)).hexdigest()
    if h != proof_entry.get("leaf_hash"):
        return False
    for step in proof_entry.get("audit_path", []):
        sib = step["hash"]
        if step["side"] == "right":
            h = hashlib.sha256(b"\x01" + bytes.fromhex(h) + bytes.fromhex(sib)).hexdigest()
        else:
            h = hashlib.sha256(b"\x01" + bytes.fromhex(sib) + bytes.fromhex(h)).hexdigest()
    return h == expected_root


def build_transparency_report(out_path: Path) -> dict:
    candidates = [
        ("v5.1.0/EXTERNAL_ROOT_ANCHOR.json", REL_V51 / "EXTERNAL_ROOT_ANCHOR.json"),
        ("v5.1.0/TRUST_ROOT_FINGERPRINT_V5_1.txt", REL_V51 / "TRUST_ROOT_FINGERPRINT_V5_1.txt"),
        ("v6.0.0/AUTOKRATOR_CAPABILITY_REGISTRY.json", REL_V60 / "AUTOKRATOR_CAPABILITY_REGISTRY.json"),
        ("v6.0.0/AUTOKRATOR_PREREGISTERED_THRESHOLDS.json", REL_V60 / "AUTOKRATOR_PREREGISTERED_THRESHOLDS.json"),
        ("v6.0.0/EXOMARTYRIA_SLSA_REQUIREMENTS_MATRIX.json", REL_V60 / "EXOMARTYRIA_SLSA_REQUIREMENTS_MATRIX.json"),
        ("v6.0.0/KLEIDOKRATOR_CUSTODY_REPORT.json", REL_V60 / "KLEIDOKRATOR_CUSTODY_REPORT.json"),
        ("v6.0.0/DIADOCHOS_SUCCESSION_REPORT.json", REL_V60 / "DIADOCHOS_SUCCESSION_REPORT.json"),
        ("v6.0.0/CHRONOS_ROLLBACK_REPORT.json", REL_V60 / "CHRONOS_ROLLBACK_REPORT.json"),
    ]
    leaves = []
    for label, fp in candidates:
        if not fp.is_file():
            raise RuntimeError(f"DIAPHANEIA_III missing leaf: {fp}")
        leaves.append((label, sha256_file(fp)))

    root, proofs = merkle_tree_and_proofs(leaves)
    for (_, raw_h), pf in zip(leaves, proofs):
        if not verify_merkle_inclusion(raw_h, pf, root):
            raise RuntimeError(f"Merkle inclusion verification failed for {pf['label']}")

    # Negative control: 1-bit tamper on leaf must fail inclusion
    bad_leaf = ("0" if leaves[0][1][0] != "0" else "1") + leaves[0][1][1:]
    if verify_merkle_inclusion(bad_leaf, proofs[0], root):
        raise RuntimeError("Tampered leaf unexpectedly passed Merkle inclusion proof!")

    report = {
        "schema": "ZKAEDI_DIAPHANEIA_III_TRANSPARENCY_V1",
        "version": "6.0.0",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "merkle_root_sha256": root,
        "leaf_count": len(leaves),
        "inclusion_proofs": proofs,
        "tamper_negative_control_rejected": True,
        "witness_channels": {
            "sigstore_rekor_v51_baseline": {
                "status": "OBSERVED_IN_V51_ATTESTATION",
                "log_uri": "https://rekor.sigstore.dev",
            },
            "github_ci_attestation_v60": {
                "status": "PENDING_CI_RUN",
                "workflow": ".github/workflows/aether_v6_0_reusable_build.yml",
            },
            "independent_third_party_non_github_witness": {
                "status": "BLOCKED_EXTERNAL_OPERATOR",
                "detail": "External operator-controlled mirror/DNSSEC/transparency witness requires external publication authorization.",
            },
        },
        "VERDICT": "PASS",
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"merkle_root_sha256": root, "leaf_count": len(leaves), "tamper_rejected": True, "VERDICT": "PASS"}, indent=2))
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="DIAPHANEIA III Transparency Log & Merkle Inclusion Builder")
    ap.add_argument("--output", type=Path, default=REL_V60 / "DIAPHANEIA_TRANSPARENCY_REPORT.json")
    args = ap.parse_args()
    build_transparency_report(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
