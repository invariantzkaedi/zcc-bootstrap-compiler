#!/home/ZKAEDI/.venv/bin/python
"""
EPANORTHOSIS - SPHRAGIS OMEGA - Gate G44 (F-06 / AF-006):
  - Stages deterministic offline closure capsule D:\\zcc-sphragis-capsule
  - Uses external Ed25519 key in C:\\Users\\zkaed\\.gemini\\antigravity\\scratch\\.henosis_keys\\
    with explicit signer_trust_status = LOCAL_NONPROD_UNANCHORED
  - Builds SHA256SUMS + Merkle root + CAPSULE_MANIFEST.json + CAPSULE_SIGNATURE.json
  - Builds deterministic PAX tar.gz twice and verifies byte-for-byte identity
  - Cleanroom extracts into Unicode+spaces directory and verifies with compiled Rust verifier + 1-byte tamper
  - Also provides --seal-outer-attestation --evidence-commit <sha> to sign acyclic outer
    G44_OUTER_BINDING_ATTESTATION.json binding source_commit, evidence_commit, compiler_sha256,
    capsule_sha256, verifier SHAs, and trust status without mutating the capsule tar.gz.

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

WT = Path("/mnt/d/zcc-sphragis-wt")
HEN_WT = Path("/mnt/d/zcc-henosis-wt")
HEN_CAP = Path("/mnt/d/zcc-henosis-capsule")
EPAN_WT = Path("/mnt/d/zcc-epanorthosis-wt")
EPAN_CAP = Path("/mnt/d/zcc-epanorthosis-capsule")
EV_DIR = WT / "evidence" / "sphragis_omega"
CAP_DIR = Path("/mnt/d/zcc-sphragis-capsule")
KEY_DIR = Path("/mnt/c/Users/zkaed/.gemini/antigravity/scratch/.henosis_keys")
PRIV_KEY = KEY_DIR / "sphragis_local_nonprod_ed25519.pem"
RUST_SRC = WT / "tools" / "sphragis_rust_verifier" / "src" / "main.rs"
RUSTC = "/home/ZKAEDI/.cargo/bin/rustc"
DOMAIN_SEP = b"ZKAEDI-SPHRAGIS-OMEGA-CAPSULE-V1\n"
OUTER_DOMAIN_SEP = b"ZKAEDI-SPHRAGIS-OMEGA-OUTER-ATTEST-V1\n"
SOURCE_DATE_EPOCH = 1700000000
ASSIGNED_AT_SPHRAGIS = "2026-12-18T02:20:00Z"

EXCLUDES = frozenset({
    "manifest/SHA256SUMS",
    "manifest/CAPSULE_MANIFEST.json",
    "manifest/CAPSULE_SIGNATURE.json",
    "manifest/G44_OUTER_BINDING_ATTESTATION.json",
    "manifest/G44_OUTER_BINDING_SIGNATURE.json",
    "zkaedi_sphragis_omega_capsule.tar.gz",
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
    with tempfile.TemporaryDirectory(prefix="sphragis_sig_") as td_s:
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
    hen_commit = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(HEN_WT), "rev-parse", "HEAD"], text=True).strip()
    epan_commit = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(EPAN_WT), "rev-parse", "HEAD"], text=True).strip()
    compiler_sha = sha256_file(WT / "zcc")
    hen_cap_sha = sha256_file(HEN_CAP / "zkaedi_henosis_omega_capsule.tar.gz")
    epan_cap_sha = sha256_file(EPAN_CAP / "zkaedi_epanorthosis_omega_capsule.tar.gz")

    print("[G44] Staging SPHRAGIS OMEGA capsule payload...", flush=True)
    src_dst = CAP_DIR / "source"
    shutil.rmtree(src_dst, ignore_errors=True)
    src_dst.mkdir(parents=True, exist_ok=True)
    raw_arch = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(WT), "archive", "--format=tar", "HEAD"], timeout=120)
    subprocess.run(["tar", "-xf", "-", "-C", str(src_dst)], input=raw_arch, check=True, timeout=120)

    for label, s_dir in [
        ("henosis_omega", HEN_WT / "evidence" / "henosis_omega"),
        ("epanorthosis_omega", EPAN_WT / "evidence" / "epanorthosis_omega"),
        ("sphragis_omega", EV_DIR),
    ]:
        dst = CAP_DIR / "evidence" / label
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(s_dir, dst)
    shutil.copy2(HEN_CAP / "evidence" / "G13_RAW_SAMPLES.json", CAP_DIR / "evidence" / "G13_RAW_SAMPLES.json")
    shutil.copy2(EPAN_CAP / "evidence" / "G31_RAW_SAMPLES.json", CAP_DIR / "evidence" / "G31_RAW_SAMPLES.json")

    ver_dst = CAP_DIR / "verifiers"
    shutil.rmtree(ver_dst, ignore_errors=True)
    ver_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(RUST_SRC, ver_dst / "sphragis_rust_verifier.rs")
    shutil.copy2(WT / "tools" / "sphragis_independent_verifier.py", ver_dst / "sphragis_independent_verifier.py")

    (CAP_DIR / "README_OFFLINE_REPRODUCTION.md").write_text(
        "# ZKAEDI EPANORTHOSIS - SPHRAGIS OMEGA Offline Capsule\n\n"
        "Verify offline:\n"
        "```bash\n"
        "rustc -O -D warnings verifiers/sphragis_rust_verifier.rs -o /tmp/sv\n"
        "/tmp/sv --capsule-dir . --require-all-pass\n"
        "```\n",
        encoding="utf-8",
    )

    man_dir = CAP_DIR / "manifest"
    man_dir.mkdir(parents=True, exist_ok=True)
    pub_pem = man_dir / "SPHRAGIS_PUBLIC_KEY.pem"
    if not PRIV_KEY.is_file():
        subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(PRIV_KEY)], check=True, capture_output=True, timeout=20)
    subprocess.run(["openssl", "pkey", "-in", str(PRIV_KEY), "-pubout", "-out", str(pub_pem)], check=True, capture_output=True, timeout=20)
    pub_sha = sha256_file(pub_pem)

    print("[G44] Computing SHA256SUMS + POSIX Merkle root...", flush=True)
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
        "schema": "zkaedi.sphragis.capsule.manifest.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "source_date_epoch": SOURCE_DATE_EPOCH,
        "source_commit": source_commit,
        "compiler_sha256": compiler_sha,
        "henosis_frozen_commit": hen_commit,
        "henosis_capsule_sha256": hen_cap_sha,
        "epanorthosis_frozen_commit": epan_commit,
        "epanorthosis_capsule_sha256": epan_cap_sha,
        "rust_verifier_src_sha256": sha256_file(RUST_SRC),
        "python_verifier_sha256": sha256_file(WT / "tools" / "sphragis_independent_verifier.py"),
        "signer_trust_status": "LOCAL_NONPROD_UNANCHORED",
        "public_key_sha256": pub_sha,
        "excluded_self_files": sorted(EXCLUDES),
        "payload_file_count": len(leaves),
        "sha256sums_sha256": sums_sha,
        "payload_merkle_root": merkle_root,
    }
    manifest_path = man_dir / "CAPSULE_MANIFEST.json"
    manifest_bytes = (json.dumps(manifest_obj, indent=2) + "\n").encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)
    manifest_sha = sha256_bytes(manifest_bytes)

    print("[G44] Signing & dual-verifying Ed25519 manifest signature...", flush=True)
    sig_b64, pos_ssl, pos_py, neg_ssl, neg_py = dual_sign_and_verify(DOMAIN_SEP + manifest_bytes, pub_pem)
    sig_obj = {
        "schema": "zkaedi.sphragis.capsule.sig.v1",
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

    print("[G44] Building deterministic tar.gz twice for byte-identity...", flush=True)
    tgz1 = CAP_DIR / "zkaedi_sphragis_omega_capsule.tar.gz"
    tgz2 = Path("/tmp/sphragis_repro_check.tar.gz")
    skip_tgz = frozenset({"zkaedi_sphragis_omega_capsule.tar.gz", "manifest/G44_OUTER_BINDING_ATTESTATION.json", "manifest/G44_OUTER_BINDING_SIGNATURE.json"})
    h1 = write_deterministic_tar_gz(CAP_DIR, tgz1, skip_tgz)
    h2 = write_deterministic_tar_gz(CAP_DIR, tgz2, skip_tgz)
    tgz2.unlink(missing_ok=True)
    tgz_repro_ok = (h1 == h2)

    clean_uni = Path("/tmp/ZKAEDI sphragis Ω cleanroom")
    shutil.rmtree(clean_uni, ignore_errors=True)
    clean_uni.mkdir(parents=True, exist_ok=True)
    rust_bin = Path("/tmp/sphragis_g44_rust_verifier")
    try:
        subprocess.run([RUSTC, "-O", "-D", "warnings", str(RUST_SRC), "-o", str(rust_bin)], check=True, capture_output=True, timeout=120)
        with tarfile.open(tgz1, "r:gz") as tf:
            tf.extractall(clean_uni)
        rv_pos = subprocess.run([str(rust_bin), "--capsule-dir", str(clean_uni), "--require-all-pass"], capture_output=True, text=True, timeout=60)
        t_file = clean_uni / "README_OFFLINE_REPRODUCTION.md"
        t_orig = t_file.read_bytes()
        t_file.write_bytes(t_orig + b"\x00")
        rv_neg = subprocess.run([str(rust_bin), "--capsule-dir", str(clean_uni), "--require-all-pass"], capture_output=True, text=True, timeout=60)
        t_file.write_bytes(t_orig)
        offline_pos_ok = (rv_pos.returncode == 0 and "total_gates=43" in rv_pos.stdout)
        offline_neg_ok = (rv_neg.returncode != 0)
    finally:
        shutil.rmtree(clean_uni, ignore_errors=True)
        rust_bin.unlink(missing_ok=True)

    ok = all([pos_ssl, pos_py, neg_ssl, neg_py, tgz_repro_ok, offline_pos_ok, offline_neg_ok])
    doc = {
        "gate": "G44_AUTHENTICATED_CAPSULE",
        "governing_rule_version": "ZCC-EF-7 v1.0.0",
        "evidence_tier": "E3",
        "evidence_tier_assigned_at": ASSIGNED_AT_SPHRAGIS,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": compiler_sha,
        "source_commit": source_commit,
        "henosis_frozen_commit": hen_commit,
        "henosis_capsule_sha256": hen_cap_sha,
        "epanorthosis_frozen_commit": epan_commit,
        "epanorthosis_capsule_sha256": epan_cap_sha,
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
        "openssl_positive_ok": pos_ssl,
        "python_cryptography_positive_ok": pos_py,
        "openssl_tamper_rejected": neg_ssl,
        "python_cryptography_tamper_rejected": neg_py,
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
    (EV_DIR / "G44_AUTHENTICATED_CAPSULE.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{'PASS' if ok else 'FAIL'}] G44 complete sha={h1[:16]} files={len(leaves)} in {doc['elapsed_s']}s", flush=True)
    return 0 if ok else 1


def seal_outer_attestation(evidence_commit: str) -> int:
    man_dir = CAP_DIR / "manifest"
    pub_pem = man_dir / "SPHRAGIS_PUBLIC_KEY.pem"
    manifest = json.loads((man_dir / "CAPSULE_MANIFEST.json").read_text(encoding="utf-8"))
    tgz = CAP_DIR / "zkaedi_sphragis_omega_capsule.tar.gz"
    g45_p = EV_DIR / "G45_FINAL_RELEASE_ADJUDICATION.json"
    lin_rv = Path("/tmp/sphragis_g45_linux_rust_verifier")
    subprocess.run([RUSTC, "-O", "-D", "warnings", str(RUST_SRC), "-o", str(lin_rv)], check=True, capture_output=True, timeout=120)
    win_rv = CAP_DIR / "binaries" / "sphragis_rust_verifier.exe"
    pub_sha = sha256_file(pub_pem)

    att_obj = {
        "schema": "zkaedi.sphragis.outer_binding_attestation.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "acyclic_guarantee": "Binds sealed capsule_sha256 + final evidence_commit without mutating the capsule tar.gz or its Merkle root.",
        "source_commit": manifest["source_commit"],
        "evidence_commit": evidence_commit,
        "compiler_sha256": manifest["compiler_sha256"],
        "capsule_tar_gz": str(tgz),
        "capsule_sha256": sha256_file(tgz),
        "manifest_sha256": sha256_file(man_dir / "CAPSULE_MANIFEST.json"),
        "payload_merkle_root": manifest["payload_merkle_root"],
        "g45_adjudication_sha256": sha256_file(g45_p),
        "linux_rust_verifier_sha256": sha256_file(lin_rv),
        "win11_rust_verifier_sha256": sha256_file(win_rv) if win_rv.is_file() else "",
        "signer_trust_status": "LOCAL_NONPROD_UNANCHORED",
        "public_key_sha256": pub_sha,
    }
    att_bytes = (json.dumps(att_obj, indent=2) + "\n").encode("utf-8")
    att_path = man_dir / "G44_OUTER_BINDING_ATTESTATION.json"
    att_path.write_bytes(att_bytes)
    att_sha = sha256_bytes(att_bytes)

    sig_b64, pos_ssl, pos_py, neg_ssl, neg_py = dual_sign_and_verify(OUTER_DOMAIN_SEP + att_bytes, pub_pem)
    sig_obj = {
        "schema": "zkaedi.sphragis.outer_binding_signature.v1",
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
    sig_path = man_dir / "G44_OUTER_BINDING_SIGNATURE.json"
    sig_path.write_text(json.dumps(sig_obj, indent=2) + "\n", encoding="utf-8")

    # Also verify cleanly via Rust verifier --verify-outer-attestation
    rv = subprocess.run([str(lin_rv), "--verify-outer-attestation", str(att_path), "--outer-sig", str(sig_path), "--pubkey", str(pub_pem)], capture_output=True, text=True, timeout=30)
    lin_rv.unlink(missing_ok=True)
    ok = all([pos_ssl, pos_py, neg_ssl, neg_py, rv.returncode == 0, "SPHRAGIS_OUTER_ATTEST_VERIFY PASS" in rv.stdout])
    print(f"[{'PASS' if ok else 'FAIL'}] Outer binding attestation sealed (att_sha={att_sha[:16]} ev_commit={evidence_commit[:10]})", flush=True)
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seal-outer-attestation", action="store_true")
    ap.add_argument("--evidence-commit", default="")
    args = ap.parse_args()
    if args.seal_outer_attestation:
        if not args.evidence_commit:
            raise RuntimeError("--evidence-commit required with --seal-outer-attestation")
        return seal_outer_attestation(args.evidence_commit)
    return seal_capsule()


if __name__ == "__main__":
    raise SystemExit(main())
