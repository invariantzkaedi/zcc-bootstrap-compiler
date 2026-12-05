#!/usr/bin/env python3
"""ZKAEDI AETHER v5.0 — Standalone Zero-Dependency ES256 + Merkle Receipt Verifier CLI (Zero assert)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sdk"))

import aether_v5_client as sdk


def verify_receipt_file(
    receipt_path: Path,
    trust_root_path: Path,
    *,
    require_pinned_manifest: bool = True,
) -> dict:
    payload = json.loads(receipt_path.read_text(encoding="utf-8"))
    trust_root = json.loads(trust_root_path.read_text(encoding="utf-8"))

    if isinstance(payload, dict) and "root_receipt" in payload and "stage_receipts" in payload:
        kind = "dag_bundle"
        res = sdk.verify_dag_offline(payload, trust_root, require_pinned_manifest=require_pinned_manifest)
    else:
        kind = "single_receipt"
        rec = payload.get("receipt") if isinstance(payload, dict) and "receipt" in payload else payload
        res = sdk.verify_receipt_offline(rec, trust_root, require_pinned_manifest=require_pinned_manifest)

    return {
        "verifier": "aether_verify_receipt.py",
        "kind": kind,
        "valid": bool(res.get("valid")),
        "errors": res.get("errors", []),
        "details": res,
        "VERDICT": "PASS" if res.get("valid") else "FAIL",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Offline SPHRAGIS II ES256 + Merkle Receipt Verifier")
    ap.add_argument("--receipt", type=Path, required=True, help="Path to receipt JSON or full DAG bundle JSON")
    ap.add_argument("--trust-root", type=Path, required=True, help="Path to external pinned SPHRAGIS II trust root JSON")
    ap.add_argument("--no-manifest-pin", action="store_true", help="Disable manifest pin checking (diagnostics only)")
    args = ap.parse_args()

    out = verify_receipt_file(
        args.receipt,
        args.trust_root,
        require_pinned_manifest=not args.no_manifest_pin,
    )
    print(json.dumps(out, indent=2), flush=True)
    return 0 if out["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
