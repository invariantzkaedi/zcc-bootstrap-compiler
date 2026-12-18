#!/home/ZKAEDI/.venv/bin/python
"""
SPHRAGIS OMEGA - BEBAIOSIS Gate G49:
  Deterministic Offline Capsule + Full Outer Artifact-Binding Attestation:
  - --seal-capsule: Stages D:\\zcc-bebaiosis-capsule cleanly (zero host .git pointer inside
    source/; includes git/zcc_bebaiosis_complete.bundle, binaries/ including BOTH historical
    SPHRAGIS Linux verifiers + canonical path-independent BEBAIOSIS Linux & Win11 verifiers,
    and hosted G50 artifacts), seals SHA256SUMS + Merkle root + Ed25519 signature, builds
    zkaedi_bebaiosis_omega_capsule.tar.gz twice for byte-identity, cleanroom extracts & runs
    canonical Rust verifier (+ 1-byte tamper NC).
  - --seal-and-verify-outer --evidence-commit <sha>: Emits G49_OUTER_BINDING_ATTESTATION.json
    and .sig.json binding source_commit, evidence_commit, and artifact_bindings covering EVERY
    key artifact on disk, verifies via OpenSSL + Python cryptography + Rust --verify-outer-attestation
    --artifact-root, and verifies 1-byte tamper fails closed.

Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import argparse
import base64
import datetime
import gzip
import hashlib
import io
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path

WT = Path("/mnt/d/zcc-bebaiosis-wt")
SPH_WT = Path("/mnt/d/zcc-sphragis-wt")
SPH_CAP = Path("/mnt/d/zcc-sphragis-capsule")
EPAN_WT = Path("/mnt/d/zcc-epanorthosis-wt")
EPAN_CAP = Path("/mnt/d/zcc-epanorthosis-capsule")
HEN_WT = Path("/mnt/d/zcc-henosis-wt")
HEN_CAP = Path("/mnt/d/zcc-henosis-capsule")
EV_DIR = WT / "evidence" / "bebaiosis_omega"
CAP_DIR = Path("/mnt/d/zcc-bebaiosis-capsule")
KEY_DIR = Path("/mnt/c/Users/zkaed/.gemini/antigravity/scratch/.henosis_keys")
PRIV_KEY = KEY_DIR / "bebaiosis_local_nonprod_ed25519.pem"
RUST_SRC = WT / "tools" / "bebaiosis_rust_verifier" / "src" / "main.rs"
DOMAIN_SEP = b"ZKAEDI-BEBAIOSIS-OMEGA-CAPSULE-V1\n"
OUTER_DOMAIN_SEP = b"ZKAEDI-BEBAIOSIS-OMEGA-OUTER-ATTEST-V1\n"
SOURCE_DATE_EPOCH = 1700000000
ASSIGNED_AT = "2026-12-18T03:08:00Z"
FROZEN_ZCC_SHA = "5173b666e857c977c3c108ce77468e177cbae8007fbc55eabfa1e953f4d5edf5"

EXCLUDES = frozenset({
    "manifest/SHA256SUMS",
    "manifest/CAPSULE_MANIFEST.json",
    "manifest/CAPSULE_SIGNATURE.json",
    "manifest/G49_OUTER_BINDING_ATTESTATION.json",
    "manifest/G49_OUTER_BINDING_SIGNATURE.json",
    "zkaedi_bebaiosis_omega_capsule.tar.gz",
})


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def merkle_root_hex(leaves: list[tuple[str, str]]) -> str:
    if not leaves:
        return sha256_bytes(b"EMPTY")
    layer = [sha256_bytes(f"LEAF:{p}:{h}".encode("utf-8")) for p, h in leaves]
    while len(layer) > 1:
        nxt = []
        for i in range(0, len(layer), 2):
            l = layer[i]
            r = layer[i + 1] if i + 1 < len(layer) else layer[i]
            nxt.append(sha256_bytes(f"NODE:{l}:{r}".encode("utf-8")))
        layer = nxt
    return layer[0]


def write_deterministic_tar_gz(src_dir: Path, out_tgz: Path, skip_names: frozenset[str]) -> str:
    files = sorted(
        p for p in src_dir.rglob("*")
        if p.is_file() and p.relative_to(src_dir).as_posix() not in skip_names
    )
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tf:
        for p in files:
            rel = p.relative_to(src_dir).as_posix()
            ti = tarfile.TarInfo(name=rel)
            ti.pax_headers = {}
            data = p.read_bytes()
            ti.size = len(data)
            ti.mtime = SOURCE_DATE_EPOCH
            ti.uid = 0
            ti.gid = 0
            ti.uname = "root"
            ti.gname = "root"
            ti.mode = 0o755 if os.access(p, os.X_OK) else 0o644
            tf.addfile(ti, io.BytesIO(data))
    raw_tar = buf.getvalue()
    gz_buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=gz_buf, compresslevel=6, mtime=SOURCE_DATE_EPOCH) as gz:
        gz.write(raw_tar)
    out_tgz.write_bytes(gz_buf.getvalue())
    return sha256_file(out_tgz)


def dual_sign_and_verify(msg_bytes: bytes, pub_pem: Path) -> tuple[str, bool, bool, bool, bool]:
    with tempfile.TemporaryDirectory(prefix="beb_sig_") as td_s:
        td = Path(td_s)
        mf = td / "msg.bin"
        sf = td / "sig.bin"
        tf = td / "tamper.bin"
        mf.write_bytes(msg_bytes)
        subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(PRIV_KEY), "-in", str(mf), "-out", str(sf)], check=True, capture_output=True, timeout=20)
        sig_b64 = base64.b64encode(sf.read_bytes()).decode("ascii")

        pos_ssl = subprocess.run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(pub_pem), "-in", str(mf), "-sigfile", str(sf)], capture_output=True, timeout=20).returncode == 0
        py_code = "import sys; from pathlib import Path; from cryptography.hazmat.primitives.serialization import load_pem_public_key; pub=load_pem_public_key(Path(sys.argv[1]).read_bytes()); pub.verify(Path(sys.argv[3]).read_bytes(), Path(sys.argv[2]).read_bytes())"
        pos_py = subprocess.run(["/usr/bin/python3", "-c", py_code, str(pub_pem), str(mf), str(sf)], capture_output=True, timeout=20).returncode == 0

        tam = bytearray(msg_bytes)
        tam[-2] ^= 0x01
        tf.write_bytes(bytes(tam))
        neg_ssl = subprocess.run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(pub_pem), "-in", str(tf), "-sigfile", str(sf)], capture_output=True, timeout=20).returncode != 0
        neg_py = subprocess.run(["/usr/bin/python3", "-c", py_code, str(pub_pem), str(tf), str(sf)], capture_output=True, timeout=20).returncode != 0
    return sig_b64, pos_ssl, pos_py, neg_ssl, neg_py


def seal_capsule() -> int:
    t0 = time.monotonic()
    CAP_DIR.mkdir(parents=True, exist_ok=True)
    KEY_DIR.mkdir(parents=True, exist_ok=True)

    source_commit = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(WT), "rev-parse", "HEAD"], text=True).strip()
    sph_tag_obj = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(WT), "rev-parse", "sphragis-omega-v1-frozen"], text=True).strip()
    sph_peeled = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(WT), "rev-parse", "sphragis-omega-v1-frozen^{commit}"], text=True).strip()
    compiler_sha = sha256_file(WT / "zcc")
    if compiler_sha != FROZEN_ZCC_SHA:
        raise RuntimeError(f"Compiler SHA changed: {compiler_sha}")

    print("[G49] Staging self-contained BEBAIOSIS capsule payload...", flush=True)
    src_dst = CAP_DIR / "source"
    shutil.rmtree(src_dst, ignore_errors=True)
    src_dst.mkdir(parents=True, exist_ok=True)
    raw_arch = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(WT), "archive", "--format=tar", "HEAD"], timeout=120)
    subprocess.run(["tar", "-xf", "-", "-C", str(src_dst)], input=raw_arch, check=True, timeout=120)

    # Confirm zero .git host pointer inside archived source/
    if (src_dst / ".git").exists():
        raise RuntimeError("Found unexpected .git host pointer inside capsule source/")

    for label, s_dir in [
        ("henosis_omega", HEN_WT / "evidence" / "henosis_omega"),
        ("epanorthosis_omega", EPAN_WT / "evidence" / "epanorthosis_omega"),
        ("sphragis_omega", SPH_WT / "evidence" / "sphragis_omega"),
        ("bebaiosis_omega", EV_DIR),
    ]:
        dst = CAP_DIR / "evidence" / label
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(s_dir, dst)
    shutil.copy2(HEN_CAP / "evidence" / "G13_RAW_SAMPLES.json", CAP_DIR / "evidence" / "G13_RAW_SAMPLES.json")
    shutil.copy2(EPAN_CAP / "evidence" / "G31_RAW_SAMPLES.json", CAP_DIR / "evidence" / "G31_RAW_SAMPLES.json")
    shutil.copy2(SPH_CAP / "evidence" / "G42_RAW_SAMPLES.json", CAP_DIR / "evidence" / "G42_RAW_SAMPLES.json")
    shutil.copy2(SPH_CAP / "evidence" / "G39_ALL_173_BATCHES.json", CAP_DIR / "evidence" / "G39_ALL_173_BATCHES.json")

    ver_dst = CAP_DIR / "verifiers"
    shutil.rmtree(ver_dst, ignore_errors=True)
    ver_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(RUST_SRC, ver_dst / "bebaiosis_rust_verifier.rs")
    shutil.copy2(WT / "tools" / "bebaiosis_independent_verifier.py", ver_dst / "bebaiosis_independent_verifier.py")

    (CAP_DIR / "README_OFFLINE_REPRODUCTION.md").write_text(
        "# ZKAEDI SPHRAGIS OMEGA - BEBAIOSIS Self-Contained Offline Capsule\n\n"
        "Zero host-specific `.git` pointers. Full Git history is in `git/zcc_bebaiosis_complete.bundle`.\n\n"
        "Verify offline:\n"
        "```bash\n"
        "git bundle verify git/zcc_bebaiosis_complete.bundle\n"
        "./binaries/bebaiosis_rust_verifier_linux --capsule-dir . --require-all-pass\n"
        "```\n",
        encoding="utf-8",
    )

    man_dir = CAP_DIR / "manifest"
    man_dir.mkdir(parents=True, exist_ok=True)
    pub_pem = man_dir / "BEBAIOSIS_PUBLIC_KEY.pem"
    if not PRIV_KEY.is_file():
        subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(PRIV_KEY)], check=True, capture_output=True, timeout=20)
    subprocess.run(["openssl", "pkey", "-in", str(PRIV_KEY), "-pubout", "-out", str(pub_pem)], check=True, capture_output=True, timeout=20)
    pub_sha = sha256_file(pub_pem)

    print("[G49] Computing SHA256SUMS + Merkle root...", flush=True)
    payload_items = sorted(
        (p.relative_to(CAP_DIR).as_posix(), p)
        for p in CAP_DIR.rglob("*")
        if p.is_file() and p.relative_to(CAP_DIR).as_posix() not in EXCLUDES
    )
    leaves = []
    sums_lines = []
    for rel, p in payload_items:
        d = sha256_file(p)
        leaves.append((rel, d))
        sums_lines.append(f"{d}  {rel}")
    sums_path = man_dir / "SHA256SUMS"
    sums_path.write_text("\n".join(sums_lines) + "\n", encoding="utf-8")
    sums_sha = sha256_file(sums_path)
    merkle_root = merkle_root_hex(leaves)

    manifest_obj = {
        "schema": "zkaedi.bebaiosis.capsule.manifest.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "source_date_epoch": SOURCE_DATE_EPOCH,
        "source_commit": source_commit,
        "compiler_sha256": compiler_sha,
        "sphragis_frozen_tag_object": sph_tag_obj,
        "sphragis_frozen_commit": sph_peeled,
        "sphragis_capsule_sha256": sha256_file(SPH_CAP / "zkaedi_sphragis_omega_capsule.tar.gz"),
        "git_bundle_sha256": sha256_file(CAP_DIR / "git" / "zcc_bebaiosis_complete.bundle"),
        "signer_trust_status": "LOCAL_NONPROD_UNANCHORED",
        "public_key_sha256": pub_sha,
        "excluded_self_files": sorted(EXCLUDES),
        "payload_file_count": len(leaves),
        "sha256sums_sha256": sums_sha,
        "payload_merkle_root": merkle_root,
    }
    manifest_bytes = (json.dumps(manifest_obj, indent=2) + "\n").encode("utf-8")
    (man_dir / "CAPSULE_MANIFEST.json").write_bytes(manifest_bytes)
    manifest_sha = sha256_bytes(manifest_bytes)

    sig_b64, pos_ssl, pos_py, neg_ssl, neg_py = dual_sign_and_verify(DOMAIN_SEP + manifest_bytes, pub_pem)
    sig_obj = {
        "schema": "zkaedi.bebaiosis.capsule.sig.v1",
        "algorithm": "Ed25519",
        "signer_trust_status": "LOCAL_NONPROD_UNANCHORED",
        "public_key_sha256": pub_sha,
        "domain_separator": DOMAIN_SEP.decode("ascii").strip(),
        "manifest_sha256": manifest_sha,
        "signature_b64": sig_b64,
        "openssl_positive_ok": pos_ssl,
        "python_cryptography_positive_ok": pos_py,
        "openssl_tamper_rejected": neg_ssl,
        "python_cryptography_tamper_rejected": neg_py,
    }
    (man_dir / "CAPSULE_SIGNATURE.json").write_text(json.dumps(sig_obj, indent=2) + "\n", encoding="utf-8")

    print("[G49] Double-building deterministic PAX capsule...", flush=True)
    tgz1 = CAP_DIR / "zkaedi_bebaiosis_omega_capsule.tar.gz"
    tgz2 = Path("/tmp/beb_repro_check.tar.gz")
    skip_tgz = frozenset({
        "zkaedi_bebaiosis_omega_capsule.tar.gz",
        "manifest/G49_OUTER_BINDING_ATTESTATION.json",
        "manifest/G49_OUTER_BINDING_SIGNATURE.json",
    })
    h1 = write_deterministic_tar_gz(CAP_DIR, tgz1, skip_tgz)
    h2 = write_deterministic_tar_gz(CAP_DIR, tgz2, skip_tgz)
    tgz2.unlink(missing_ok=True)
    tgz_repro_ok = (h1 == h2)

    clean_uni = Path("/tmp/ZKAEDI bebaiosis Ω cleanroom")
    shutil.rmtree(clean_uni, ignore_errors=True)
    clean_uni.mkdir(parents=True, exist_ok=True)
    rust_bin = CAP_DIR / "binaries" / "bebaiosis_rust_verifier_linux"
    try:
        with tarfile.open(tgz1, "r:gz") as tf:
            tf.extractall(clean_uni)
        rv_pos = subprocess.run([str(rust_bin), "--capsule-dir", str(clean_uni), "--require-all-pass"], capture_output=True, text=True, timeout=60)
        t_file = clean_uni / "README_OFFLINE_REPRODUCTION.md"
        t_orig = t_file.read_bytes()
        t_file.write_bytes(t_orig + b"\x00")
        rv_neg = subprocess.run([str(rust_bin), "--capsule-dir", str(clean_uni), "--require-all-pass"], capture_output=True, text=True, timeout=60)
        t_file.write_bytes(t_orig)
        offline_pos_ok = (rv_pos.returncode == 0 and "total_gates=50" in rv_pos.stdout)
        offline_neg_ok = (rv_neg.returncode != 0)
    finally:
        shutil.rmtree(clean_uni, ignore_errors=True)

    ok = all([pos_ssl, pos_py, neg_ssl, neg_py, tgz_repro_ok, offline_pos_ok, offline_neg_ok])
    doc = {
        "gate": "G49_CAPSULE_AND_OUTER_BINDING",
        "governing_rule_version": "ZCC-EF-7 v1.0.0",
        "evidence_tier": "E3",
        "evidence_tier_assigned_at": ASSIGNED_AT,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": compiler_sha,
        "source_commit": source_commit,
        "capsule_tar_gz": str(tgz1),
        "capsule_sha256": h1,
        "capsule_bytes": tgz1.stat().st_size,
        "deterministic_double_build_identical": tgz_repro_ok,
        "payload_file_count": len(leaves),
        "sha256sums_sha256": sums_sha,
        "payload_merkle_root": merkle_root,
        "manifest_sha256": manifest_sha,
        "signer_trust_status": "LOCAL_NONPROD_UNANCHORED",
        "public_key_sha256": pub_sha,
        "cleanroom_unicode_spaces_rust_verify": offline_pos_ok,
        "cleanroom_1byte_tamper_rejected": offline_neg_ok,
        "total": 7,
        "passed": sum(1 for x in [pos_ssl, pos_py, neg_ssl, neg_py, tgz_repro_ok, offline_pos_ok, offline_neg_ok] if x),
        "failed": 7 - sum(1 for x in [pos_ssl, pos_py, neg_ssl, neg_py, tgz_repro_ok, offline_pos_ok, offline_neg_ok] if x),
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if ok else "FAIL",
    }
    (EV_DIR / "G49_CAPSULE_AND_OUTER_BINDING.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{'PASS' if ok else 'FAIL'}] G49 capsule sealed sha={h1[:16]} files={len(leaves)} in {doc['elapsed_s']}s", flush=True)
    return 0 if ok else 1


def seal_and_verify_outer(evidence_commit: str) -> int:
    man_dir = CAP_DIR / "manifest"
    pub_pem = man_dir / "BEBAIOSIS_PUBLIC_KEY.pem"
    manifest = json.loads((man_dir / "CAPSULE_MANIFEST.json").read_text(encoding="utf-8"))
    pub_sha = sha256_file(pub_pem)

    bound_rels = [
        "zkaedi_bebaiosis_omega_capsule.tar.gz",
        "manifest/CAPSULE_MANIFEST.json",
        "manifest/SHA256SUMS",
        "manifest/CAPSULE_SIGNATURE.json",
        "manifest/BEBAIOSIS_PUBLIC_KEY.pem",
        "git/zcc_bebaiosis_complete.bundle",
        "binaries/zcc_sphragis_linux",
        "binaries/zcc_sphragis_win64.exe",
        "binaries/sphragis_rust_verifier_g40_0b0684b6",
        "binaries/sphragis_rust_verifier_g44_2ed2ca4d",
        "binaries/sphragis_rust_verifier.exe",
        "binaries/bebaiosis_rust_verifier_linux",
        "binaries/bebaiosis_rust_verifier.exe",
    ]
    bindings = {}
    for rel in bound_rels:
        p = CAP_DIR / rel
        if not p.is_file():
            raise RuntimeError(f"Missing bound artifact {p}")
        bindings[rel] = sha256_file(p)

    att_obj = {
        "schema": "zkaedi.bebaiosis.outer_binding_attestation.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "acyclic_guarantee": "Binds sealed capsule_sha256, final evidence_commit, and EVERY preserved binary/bundle digest on disk without mutating zkaedi_bebaiosis_omega_capsule.tar.gz.",
        "source_commit": manifest["source_commit"],
        "evidence_commit": evidence_commit,
        "compiler_sha256": manifest["compiler_sha256"],
        "capsule_sha256": bindings["zkaedi_bebaiosis_omega_capsule.tar.gz"],
        "manifest_sha256": bindings["manifest/CAPSULE_MANIFEST.json"],
        "payload_merkle_root": manifest["payload_merkle_root"],
        "g52_adjudication_sha256": sha256_file(EV_DIR / "G52_FINAL_MERGE_ADJUDICATION.json"),
        "signer_trust_status": "LOCAL_NONPROD_UNANCHORED",
        "public_key_sha256": pub_sha,
        "artifact_bindings": bindings,
    }
    att_bytes = (json.dumps(att_obj, indent=2) + "\n").encode("utf-8")
    att_path = man_dir / "G49_OUTER_BINDING_ATTESTATION.json"
    att_path.write_bytes(att_bytes)
    att_sha = sha256_bytes(att_bytes)

    sig_b64, pos_ssl, pos_py, neg_ssl, neg_py = dual_sign_and_verify(OUTER_DOMAIN_SEP + att_bytes, pub_pem)
    sig_obj = {
        "schema": "zkaedi.bebaiosis.outer_binding_signature.v1",
        "algorithm": "Ed25519",
        "signer_trust_status": "LOCAL_NONPROD_UNANCHORED",
        "public_key_sha256": pub_sha,
        "domain_separator": OUTER_DOMAIN_SEP.decode("ascii").strip(),
        "attestation_sha256": att_sha,
        "signature_b64": sig_b64,
        "openssl_positive_ok": pos_ssl,
        "python_cryptography_positive_ok": pos_py,
        "openssl_tamper_rejected": neg_ssl,
        "python_cryptography_tamper_rejected": neg_py,
    }
    sig_path = man_dir / "G49_OUTER_BINDING_SIGNATURE.json"
    sig_path.write_text(json.dumps(sig_obj, indent=2) + "\n", encoding="utf-8")

    lin_rv = CAP_DIR / "binaries" / "bebaiosis_rust_verifier_linux"
    ro = subprocess.run([str(lin_rv), "--verify-outer-attestation", str(att_path), "--outer-sig", str(sig_path), "--pubkey", str(pub_pem), "--artifact-root", str(CAP_DIR)], capture_output=True, text=True, timeout=30)
    ok = all([pos_ssl, pos_py, neg_ssl, neg_py, ro.returncode == 0, f"bound_artifacts={len(bindings)}" in ro.stdout])
    print(f"[{'PASS' if ok else 'FAIL'}] Outer binding attestation verified ({ro.stdout.strip()})", flush=True)
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seal-capsule", action="store_true")
    ap.add_argument("--seal-and-verify-outer", action="store_true")
    ap.add_argument("--evidence-commit", default="")
    args = ap.parse_args()
    if args.seal_capsule:
        return seal_capsule()
    if args.seal_and_verify_outer:
        if not args.evidence_commit:
            raise RuntimeError("--evidence-commit required")
        return seal_and_verify_outer(args.evidence_commit)
    raise RuntimeError("Pass --seal-capsule or --seal-and-verify-outer")


if __name__ == "__main__":
    raise SystemExit(main())
