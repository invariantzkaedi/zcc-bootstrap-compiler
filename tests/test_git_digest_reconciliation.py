#!/usr/bin/env python3
"""tests/test_git_digest_reconciliation.py — G15 Dual-Format Git Object Digest Reconciliation & NC01."""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREDECESSOR_BUNDLE_DIR = os.path.join(REPO_ROOT, "deliverables", "predecessor_bundle_v1")

EXPECTED_COMMITS = [
    ("Commit A", "357e36021d3e66c013330958054dad41ce949ea6", "9417bfede4c5752b61cf00908127b307302f7a61",
     "ddb45c3617ae69bf3fda00e9e90a16de999eeb2062bb5c2d45b87d64994bcad4",
     "c76629f0627a8e4f31508a4d3e3bfd8080775dd2e554cf8bb599b2b5a164acc9"),
    ("Commit B", "90973b911f08e879edae221f7b55b79abca99b7f", "eccc038eae3a7a7ea0a157bc16499a12b92eed53",
     "03d524d5eef1de1637afccd668b88ef75b4c065cb6007ae8bc1afd731d0ffd17",
     "4e55bbbb561a483a57d0063e473e42a2c66cc586055ae08db5ba0f36c55757da"),
    ("Commit C", "1e156c27418e005c937fa68c7f6bbf0795594305", "da887394b1da33933651b61962e12a78fb20db74",
     "e60e65b23cdef5d3f2f7b96913f6367d41a570013af712264c6f76a64d5c12fa",
     "8b17462db5f669a9d4d411fdb5777feb58c6a54b87e216a2d5125d95f310a8e8"),
    ("Commit D", "bb28fbd63a0771140b68ef32173182f125a88815", "b25c1ace5943b1f9850c0a5fa18ea03acba63ff7",
     "af579b844a27992c7afd073115414db1bf00f419632813a1b0836ecd20f02c47",
     "2c6610a85a6f9c66ee83a9a0f71648380ef19e7fb0d2d7b323545ee1ac2a81a4"),
    ("Commit E", "d5449ef229ab167a699436b98ffc50ded35e43ae", "9aa85f6a26c47f2ffa6476d4f06cf7fd395423f9",
     "ecb7777c0fe766af0b9d986f618704da9f4a952153e9c71eddeef017666fc9ef",
     "a6d72a2405cd933c10d81a567fc1abda3cbe08fed73bfdc4094c452bc573b10c"),
    ("Commit F", "0ffe3fd9dc4e19c76d0a499beb6998fba775f1bd", "ba9f5a473cbca09091d6529d2cb2812bdc394e0a",
     "50419b44c268ab279d6b33ae3eb3445ed710945b64d6464acd24560e45b4582e",
     "b6af449ce3d3360495db617438a5193fab678358cd8156db1fd527d026801a4a"),
]

PREDECESSOR_ARCHIVES = {
    "experiments/pantomath_omega_iv/g02_dynamis_ssa_part5.patch": "fda8b52d861ed4a99c4702f1b5cfc22fd0ec51d53d89541d849d7ae869da28c1",
    "experiments/pantomath_omega_iv/release/PANTOMATH_OMEGA_IV_RELEASE.tar.gz": "25a5bf64103164fbeb1154f66ecc100b821a5d200c6a0004dc8f24ee6551f8be",
    "experiments/physikos_omega_iii/release/PHYSIKOS_OMEGA_III_RELEASE.tar.gz": "69dacf18daee15e5fb25a179688f7d4550ccde3b7fa26e1b2f154962ecc5089c",
    "experiments/hyperphysis_infinity/release/hyperphysis_infinity_v2.tar.gz": "8c89c4d971a6f408d7aadefc8cd6b311c86249ff1b464aeff2deb0e812467b59",
}


def compute_git_commit_digests(oid):
    tree = subprocess.check_output(["git", "rev-parse", f"{oid}^{{tree}}"], cwd=REPO_ROOT, text=True).strip()
    raw = subprocess.check_output(["git", "cat-file", "commit", oid], cwd=REPO_ROOT)
    body_sha = hashlib.sha256(raw).hexdigest()
    hdr = b"commit %d\x00" % len(raw) + raw
    framed_sha = hashlib.sha256(hdr).hexdigest()
    return tree, body_sha, framed_sha, len(raw)


def verify_digest_contract(oid, expected_digest, mode):
    _, body_sha, framed_sha, _ = compute_git_commit_digests(oid)
    actual = body_sha if mode == "body_only" else framed_sha
    other = framed_sha if mode == "body_only" else body_sha
    if actual != expected_digest:
        if expected_digest == other:
            return False, "DIGEST_FORMAT_MISMATCH"
        return False, "DIGEST_VALUE_MISMATCH"
    return True, "OK"


def sha256_file(rel):
    p = os.path.join(REPO_ROOT, rel)
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def verify_predecessor_bundle(bundle_dir, check_workspace_mirrors=True):
    manifest_p = os.path.join(bundle_dir, "MANIFEST.json")
    if not os.path.exists(manifest_p):
        return False, {"reason_code": "PREDECESSOR_BUNDLE_TAMPER_REJECT", "detail": f"Missing {manifest_p}"}
    with open(manifest_p, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    files_meta = manifest.get("files", {})
    if len(files_meta) != len(PREDECESSOR_ARCHIVES):
        return False, {"reason_code": "PREDECESSOR_BUNDLE_TAMPER_REJECT", "detail": "Manifest archive count mismatch"}
    verified = {}
    for fname, meta in files_meta.items():
        fpath = os.path.join(bundle_dir, fname)
        src_rel = meta.get("source_provenance", "")
        if not os.path.exists(fpath):
            return False, {"reason_code": "PREDECESSOR_BUNDLE_TAMPER_REJECT", "detail": f"Missing bundled archive: {fname}"}
        got_bytes = os.path.getsize(fpath)
        got_sha = sha256_file(fpath)
        exp_sha = PREDECESSOR_ARCHIVES.get(src_rel, meta.get("sha256"))
        if got_bytes != meta.get("bytes") or got_sha != meta.get("sha256") or got_sha != exp_sha:
            return False, {
                "reason_code": "PREDECESSOR_BUNDLE_TAMPER_REJECT",
                "detail": f"Checksum mismatch on bundled archive {fname}: {got_sha} != {exp_sha}",
            }
        ws_path = os.path.join(REPO_ROOT, src_rel)
        if check_workspace_mirrors and src_rel and os.path.exists(ws_path):
            ws_sha = sha256_file(ws_path)
            if ws_sha != exp_sha:
                return False, {
                    "reason_code": "PREDECESSOR_BUNDLE_TAMPER_REJECT",
                    "detail": f"Workspace archive mirror {src_rel} mismatch: {ws_sha} != {exp_sha}",
                }
        verified[src_rel or fname] = got_sha
    return True, {"reason_code": "PASS", "verified": verified, "manifest_sha256": sha256_file(manifest_p)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nc", type=int, default=0, help="Run negative control (1 = NC01 digest format, 2 = NC11 bundle tamper)")
    ap.add_argument("--write-receipt", action="store_true", help="Optionally write standalone receipt without mutating historical APODIXIS_G15 receipt")
    args = ap.parse_args()

    if args.nc == 1:
        ok, code = verify_digest_contract(EXPECTED_COMMITS[0][1], EXPECTED_COMMITS[0][3], "with_git_hdr")
        print(f"NC01_WRONG_GIT_DIGEST_FORMAT ok={ok} reason={code}")
        return 1 if (not ok and code == "DIGEST_FORMAT_MISMATCH") else 0

    if args.nc == 2:
        with tempfile.TemporaryDirectory(prefix="nc11_pred_") as tmp:
            t_bundle = os.path.join(tmp, "predecessor_bundle_v1")
            shutil.copytree(PREDECESSOR_BUNDLE_DIR, t_bundle)
            target = os.path.join(t_bundle, "g02_dynamis_ssa_part5.patch")
            with open(target, "r+b") as f:
                b = bytearray(f.read())
                b[0] ^= 0x01
                f.seek(0)
                f.write(bytes(b))
            ok, info = verify_predecessor_bundle(t_bundle, check_workspace_mirrors=False)
            rejected = (not ok) and info.get("reason_code") == "PREDECESSOR_BUNDLE_TAMPER_REJECT"
            print(json.dumps({
                "control": "NC11_PREDECESSOR_BUNDLE_TAMPER",
                "rejected": rejected,
                "reason_code": info.get("reason_code"),
                "detail": info.get("detail"),
            }, indent=2))
            return 1 if rejected else 0

    reconciled = []
    for label, oid, exp_tree, exp_body, exp_framed in EXPECTED_COMMITS:
        tree, body_sha, framed_sha, raw_len = compute_git_commit_digests(oid)
        if tree != exp_tree or body_sha != exp_body or framed_sha != exp_framed:
            raise RuntimeError(f"Commit {label} ({oid}) digest mismatch: tree={tree} body={body_sha} framed={framed_sha}")
        reconciled.append({
            "label": label,
            "oid": oid,
            "tree": tree,
            "raw_payload_bytes": raw_len,
            "sha256_body_only": body_sha,
            "sha256_with_git_hdr": framed_sha,
        })

    ok_bundle, bundle_info = verify_predecessor_bundle(PREDECESSOR_BUNDLE_DIR, check_workspace_mirrors=True)
    if not ok_bundle:
        raise RuntimeError(f"{bundle_info.get('reason_code')}: {bundle_info.get('detail')}")
    arch_results = bundle_info["verified"]

    nc_ok, nc_code = verify_digest_contract(EXPECTED_COMMITS[0][1], EXPECTED_COMMITS[0][3], "with_git_hdr")
    nc_ok2, nc_code2 = verify_digest_contract(EXPECTED_COMMITS[1][1], EXPECTED_COMMITS[1][4], "body_only")
    if nc_ok or nc_code != "DIGEST_FORMAT_MISMATCH" or nc_ok2 or nc_code2 != "DIGEST_FORMAT_MISMATCH":
        raise RuntimeError(f"NC01 failed to reject cross-format digest: {(nc_ok, nc_code, nc_ok2, nc_code2)}")

    receipt = {
        "gate": "G15+G26_OFFLINE",
        "title": "Dual-Format Git Commit Object Digest & Offline Predecessor Bundle Reconciliation",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bundle_manifest_sha256": bundle_info["manifest_sha256"],
        "commits_reconciled": reconciled,
        "predecessor_archives_verified": arch_results,
        "negative_control": {
            "control": "NC01_WRONG_GIT_DIGEST_FORMAT",
            "rejected": True,
            "reason_code": nc_code,
            "reverse_reason_code": nc_code2,
        },
        "verdict": "PASS",
    }
    if args.write_receipt:
        out_p = os.path.join(REPO_ROOT, "ANAMPHISBETETOS_G26_G15_OFFLINE_RECEIPT.json")
        with open(out_p, "w", encoding="utf-8") as f:
            json.dump(receipt, f, indent=2)
            f.write("\n")

    print(json.dumps({
        "gate": "G15",
        "verdict": "PASS",
        "commits_reconciled": len(reconciled),
        "archives_verified": len(arch_results),
        "bundle_manifest_sha256": bundle_info["manifest_sha256"],
        "nc01_reason": nc_code,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
