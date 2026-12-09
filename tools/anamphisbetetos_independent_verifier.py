#!/usr/bin/env python3
"""tools/anamphisbetetos_independent_verifier.py — Independent ANAMPHISBETETOS OMEGA Verifier.

Independently verifies (without importing seal generators or test harnesses):
  1. Strict zero-null schema compliance on ANAMPHISBETETOS_EVIDENCE_SEAL.json
     and ANAMPHISBETETOS_DELIVERY_MANIFEST.json (NC22).
  2. Detached OpenSSL Ed25519 signature verification (NC24).
  3. 100% SHA-256 & byte-count verification of all artifact_hashes,
     deliverables/predecessor_bundle_v1/MANIFEST.json, and frozen include/zmath_cr.h.
  4. Exact delivery executable hash binding across Delivery Manifest, G27 DDC Receipt,
     Evidence Seal, and BOOTSTRAP_BASELINES_SHA256.tsv (NC23).
  5. Honest external holds (G31=NOT_EXECUTED_SINGLE_HOST, G32=EXTERNAL_ANCHOR_HELD)
     and zero private keys tracked/present inside repo.
  6. Optional --verify-build: runs deliverables/anamphisbetetos/reproduce_delivery_binary.sh
     inside the cleanroom tree and proves freshly rebuilt stripped Stage 2/3 ELF
     matches ANAMPHISBETETOS_DELIVERY_MANIFEST.json byte-for-byte.

Zero ast.Assert statements (-O -B safe).
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FROZEN_ZMATH_SHA256 = "2891d0d305eb64c4e0e6e2170999d9713815ca4ed3ada5fb3632569b7963e20e"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def find_null_paths(obj, prefix: str = "") -> list[str]:
    found = []
    if obj is None:
        found.append(prefix or "<root>")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            sub = f"{prefix}.{k}" if prefix else str(k)
            found.extend(find_null_paths(v, sub))
    elif isinstance(obj, list):
        for idx, v in enumerate(obj):
            sub = f"{prefix}[{idx}]"
            found.extend(find_null_paths(v, sub))
    return found


def verify_openssl_ed25519(seal_path: Path, sig_path: Path, pub_path: Path) -> tuple[bool, str]:
    if not (seal_path.exists() and sig_path.exists() and pub_path.exists()):
        return False, "SIG_VERIFY_FAIL_REJECT: missing seal, sig, or pubkey file"
    r = subprocess.run(
        [
            "openssl", "pkeyutl", "-verify",
            "-pubin", "-inkey", str(pub_path),
            "-sigfile", str(sig_path),
            "-rawin", "-in", str(seal_path),
        ],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0 or "Signature Verified Successfully" not in (r.stdout + r.stderr):
        return False, f"SIG_VERIFY_FAIL_REJECT: {(r.stdout + r.stderr).strip()}"
    return True, "Signature Verified Successfully"


def verify_delivery_binding(manifest: dict, g27_receipt: dict, seal: dict, tsv_last_row: list[str]) -> tuple[bool, str]:
    m_elf = manifest.get("delivery_executable", {}).get("sha256", "")
    g27_elf = g27_receipt.get("lane_2_exact_delivery_ddc_g27", {}).get("delivery_elf_sha256", "")
    s_elf = seal.get("delivery_target", {}).get("delivery_elf_sha256", "")
    tsv_s2 = tsv_last_row[4].strip() if len(tsv_last_row) > 5 else ""
    tsv_s3 = tsv_last_row[5].strip() if len(tsv_last_row) > 5 else ""
    if not m_elf or len({m_elf, g27_elf, s_elf, tsv_s2, tsv_s3}) != 1:
        return False, (
            f"DELIVERY_BIN_MISMATCH_REJECT: manifest={m_elf} g27={g27_elf} "
            f"seal={s_elf} tsv=({tsv_s2}, {tsv_s3})"
        )
    return True, m_elf


def scan_no_private_keys(root: Path) -> list[str]:
    leaks = []
    markers = (b"-----BEGIN PRIVATE KEY-----", b"-----BEGIN ENCRYPTED PRIVATE KEY-----", b"-----BEGIN EC PRIVATE KEY-----")
    candidates = []
    rg = subprocess.run(["git", "ls-files"], cwd=str(root), capture_output=True, text=True)
    if rg.returncode == 0:
        for rel in rg.stdout.splitlines():
            p = root / rel
            if p.suffix in (".pem", ".key", ".p8", ".der", ".sig", ".json") or rel.startswith("deliverables/") or "ANAMPHISBETETOS" in rel:
                candidates.append(p)
        deliv = root / "deliverables"
        if deliv.exists():
            for p in deliv.rglob("*"):
                if p.is_file() and p not in candidates:
                    candidates.append(p)
        for p in root.glob("ANAMPHISBETETOS*"):
            if p.is_file() and p not in candidates:
                candidates.append(p)
    else:
        for dp, dns, fns in os.walk(root):
            for skip in (".git", "build", "evidence", "logs"):
                if skip in dns:
                    dns.remove(skip)
            for fn in fns:
                p = Path(dp) / fn
                if p.suffix in (".pem", ".key", ".p8", ".der", ".sig", ".json"):
                    candidates.append(p)
    for p in candidates:
        try:
            data = p.read_bytes()
            if any(mk in data for mk in markers):
                leaks.append(str(p.relative_to(root)))
        except OSError:
            pass
    return leaks


def verify_repository(repo_root: Path, verify_build: bool = False) -> tuple[bool, dict]:
    seal_p = repo_root / "ANAMPHISBETETOS_EVIDENCE_SEAL.json"
    manifest_p = repo_root / "ANAMPHISBETETOS_DELIVERY_MANIFEST.json"
    sig_p = repo_root / "deliverables/anamphisbetetos/ANAMPHISBETETOS_EVIDENCE_SEAL.json.sig"
    pub_p = repo_root / "deliverables/anamphisbetetos/ANAMPHISBETETOS_LOCAL_PUBKEY.pem"
    g27_p = repo_root / "ANAMPHISBETETOS_G27_G28_THREE_LANE_RECEIPT.json"
    tsv_p = repo_root / "BOOTSTRAP_BASELINES_SHA256.tsv"
    pred_p = repo_root / "deliverables/predecessor_bundle_v1/MANIFEST.json"
    zmath_p = repo_root / "include/zmath_cr.h"
    repro_sh = repo_root / "deliverables/anamphisbetetos/reproduce_delivery_binary.sh"

    reasons = []
    for req in (seal_p, manifest_p, sig_p, pub_p, g27_p, tsv_p, pred_p, zmath_p, repro_sh):
        if not req.exists():
            reasons.append(f"MISSING_REQUIRED_FILE:{req.relative_to(repo_root)}")
    if reasons:
        return False, {"verdict": "FAIL", "reasons": reasons}

    seal = json.loads(seal_p.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
    g27 = json.loads(g27_p.read_text(encoding="utf-8"))
    pred = json.loads(pred_p.read_text(encoding="utf-8"))

    # 1. Zero-null schema check (NC22)
    null_seal = find_null_paths(seal, "seal")
    null_manifest = find_null_paths(manifest, "manifest")
    if null_seal or null_manifest:
        reasons.append(f"SEAL_SCHEMA_NULL_REJECT: {null_seal + null_manifest}")

    # 2. Detached Ed25519 signature check (NC24)
    sig_ok, sig_msg = verify_openssl_ed25519(seal_p, sig_p, pub_p)
    if not sig_ok:
        reasons.append(sig_msg)

    # 3. Frozen include/zmath_cr.h check
    actual_zmath = sha256_file(zmath_p)
    if actual_zmath != FROZEN_ZMATH_SHA256:
        reasons.append(f"ZMATH_CR_H_MODIFIED:{actual_zmath}")

    # 4. Predecessor bundle verification
    pred_checked = 0
    for fname, item in pred.get("files", {}).items():
        rel_p = f"deliverables/predecessor_bundle_v1/{fname}"
        fp = repo_root / rel_p
        if not fp.exists() or sha256_file(fp) != item["sha256"] or fp.stat().st_size != item["bytes"]:
            reasons.append(f"PREDECESSOR_BUNDLE_TAMPER_REJECT:{rel_p}")
        pred_checked += 1

    # 5. All artifact_hashes recomputed against disk bytes
    art_checked = 0
    for rel, decl in seal.get("artifact_hashes", {}).items():
        ap = repo_root / rel
        if not ap.exists():
            reasons.append(f"ARTIFACT_MISSING:{rel}")
            continue
        if ap.stat().st_size != decl.get("bytes") or sha256_file(ap) != decl.get("sha256"):
            reasons.append(f"ARTIFACT_HASH_MISMATCH:{rel}")
        art_checked += 1

    # 6. Delivery executable binding (NC23)
    tsv_lines = [ln for ln in tsv_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    tsv_last = tsv_lines[-1].split("\t") if len(tsv_lines) >= 2 else []
    bind_ok, bind_detail = verify_delivery_binding(manifest, g27, seal, tsv_last)
    if not bind_ok:
        reasons.append(bind_detail)

    # 7. Honest external holds & gate verdicts
    gates = seal.get("gates", {})
    if gates.get("G31_GEOGRAPHIA") != "NOT_EXECUTED_SINGLE_HOST":
        reasons.append(f"INVALID_G31_HOLD:{gates.get('G31_GEOGRAPHIA')}")
    if gates.get("G32_SPHRAGIS_EXTERNA") != "EXTERNAL_ANCHOR_HELD":
        reasons.append(f"INVALID_G32_HOLD:{gates.get('G32_SPHRAGIS_EXTERNA')}")
    if seal.get("terminal_verdict") != "ANAMPHISBETETOS_LOCAL_PASS — EXTERNAL_RELEASE_HOLD":
        reasons.append(f"INVALID_TERMINAL_VERDICT:{seal.get('terminal_verdict')}")

    # 8. Private key leak scan
    key_leaks = scan_no_private_keys(repo_root)
    if key_leaks:
        reasons.append(f"PRIVATE_KEY_LEAK:{key_leaks}")

    # 9. Optional live cleanroom build reproduction via standalone delivery script
    build_info = {"executed": False}
    if verify_build and not reasons:
        with tempfile.TemporaryDirectory(prefix="zcc_indep_build_") as bdir:
            env = {
                "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "LC_ALL": "C",
                "LANG": "C",
                "TZ": "UTC",
                "ZCC_REPRO_OUT_DIR": bdir,
            }
            rb = subprocess.run(["bash", str(repro_sh)], cwd=str(repo_root), env=env, capture_output=True, text=True)
            build_info = {
                "executed": True,
                "returncode": rb.returncode,
                "stdout_tail": rb.stdout.strip().splitlines()[-8:],
            }
            if rb.returncode != 0 or "DELIVERY_REPRO_PASS" not in rb.stdout:
                reasons.append(f"DELIVERY_BIN_MISMATCH_REJECT: repro build failed rc={rb.returncode}: {rb.stderr[-400:]}")
            else:
                repro_elf = Path(bdir) / "zcc2.delivery"
                if not repro_elf.exists() or sha256_file(repro_elf) != manifest["delivery_executable"]["sha256"]:
                    reasons.append("DELIVERY_BIN_MISMATCH_REJECT: rebuilt stripped ELF hash differs from manifest")
                else:
                    build_info["reproduced_elf_sha256"] = sha256_file(repro_elf)

    passed = len(reasons) == 0
    return passed, {
        "verifier": "tools/anamphisbetetos_independent_verifier.py",
        "verdict": "PASS" if passed else "FAIL",
        "signature_verified": sig_ok,
        "null_fields_found": len(null_seal) + len(null_manifest),
        "artifacts_verified": art_checked,
        "predecessor_files_verified": pred_checked,
        "zmath_cr_h_preserved": actual_zmath == FROZEN_ZMATH_SHA256,
        "delivery_elf_sha256": bind_detail if bind_ok else None,
        "external_holds_honest": (gates.get("G31_GEOGRAPHIA") == "NOT_EXECUTED_SINGLE_HOST" and gates.get("G32_SPHRAGIS_EXTERNA") == "EXTERNAL_ANCHOR_HELD"),
        "build_reproduction": build_info,
        "reasons": reasons,
    }


def run_nc(nc_id: int) -> tuple[bool, dict]:
    with tempfile.TemporaryDirectory(prefix=f"zcc_ver_nc{nc_id}_") as tmp:
        td = Path(tmp)
        if nc_id == 22:
            # NC22: SEAL_SCHEMA_NULL_REJECT
            sample = {"gates": {"G17": {"coremath_pinned_commit": None}}}
            nulls = find_null_paths(sample, "seal")
            rej = len(nulls) > 0
            return rej, {
                "control": "NC22_SEAL_SCHEMA_NULL_REJECT",
                "rejected": rej,
                "reason_code": "SEAL_SCHEMA_NULL_REJECT" if rej else "FAIL_OPEN",
                "detail": f"Detected null schema path: {nulls}",
            }
        if nc_id == 23:
            # NC23: DELIVERY_BIN_MISMATCH_REJECT
            m = {"delivery_executable": {"sha256": "0" * 64}}
            g = {"lane_2_exact_delivery_ddc_g27": {"delivery_elf_sha256": "1" * 64}}
            s = {"delivery_target": {"delivery_elf_sha256": "1" * 64}}
            row = ["a", "b", "c", "d", "1" * 64, "1" * 64]
            ok, detail = verify_delivery_binding(m, g, s, row)
            rej = (not ok) and ("DELIVERY_BIN_MISMATCH_REJECT" in detail)
            return rej, {
                "control": "NC23_DELIVERY_BIN_MISMATCH_REJECT",
                "rejected": rej,
                "reason_code": "DELIVERY_BIN_MISMATCH_REJECT" if rej else "FAIL_OPEN",
                "detail": detail,
            }
        if nc_id == 24:
            # NC24: SIG_VERIFY_FAIL_REJECT using ephemeral OpenSSL Ed25519 key + 1-byte tampered sig
            priv = td / "priv.pem"
            pub = td / "pub.pem"
            seal_f = td / "seal.json"
            sig_f = td / "seal.json.sig"
            seal_f.write_bytes(b'{"verdict":"PASS"}\n')
            subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(priv)], check=True, capture_output=True)
            subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)], check=True, capture_output=True)
            subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", str(priv), "-rawin", "-in", str(seal_f), "-out", str(sig_f)], check=True, capture_output=True)
            ok_good, _ = verify_openssl_ed25519(seal_f, sig_f, pub)
            sig_bytes = bytearray(sig_f.read_bytes())
            sig_bytes[0] ^= 0xFF
            sig_f.write_bytes(bytes(sig_bytes))
            ok_bad, detail = verify_openssl_ed25519(seal_f, sig_f, pub)
            rej = ok_good and (not ok_bad) and ("SIG_VERIFY_FAIL_REJECT" in detail)
            return rej, {
                "control": "NC24_SIG_VERIFY_FAIL_REJECT",
                "rejected": rej,
                "reason_code": "SIG_VERIFY_FAIL_REJECT" if rej else "FAIL_OPEN",
                "detail": detail,
            }
    return False, {"control": f"NC{nc_id}", "rejected": False, "reason_code": "UNKNOWN_NC"}


def main() -> int:
    ap = argparse.ArgumentParser(description="Independent ANAMPHISBETETOS OMEGA Verifier")
    ap.add_argument("--verify-build", action="store_true", help="Rebuild delivery executable via canonical script and verify SHA-256 binding")
    ap.add_argument("--nc", type=int, default=0, help="Run NC22..NC24 (exits 1 when rejected)")
    args = ap.parse_args()

    if args.nc in (22, 23, 24):
        rej, info = run_nc(args.nc)
        print(json.dumps(info, indent=2))
        return 1 if rej else 0

    ok, report = verify_repository(REPO_ROOT, verify_build=args.verify_build)
    print(json.dumps(report, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
