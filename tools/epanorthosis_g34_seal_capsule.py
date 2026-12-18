#!/home/ZKAEDI/.venv/bin/python
"""
EPANORTHOSIS OMEGA — Gate G34: Authenticated Deterministic Successor Capsule (AF-005 / AF-006)
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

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

WT = Path("/mnt/d/zcc-epanorthosis-wt")
HEN_WT = Path("/mnt/d/zcc-henosis-wt")
HEN_CAP = Path("/mnt/d/zcc-henosis-capsule")
EV_DIR = WT / "evidence" / "epanorthosis_omega"
CAP_DIR = Path("/mnt/d/zcc-epanorthosis-capsule")
KEY_DIR = Path("/mnt/c/Users/zkaed/.gemini/antigravity/scratch/.henosis_keys")
PRIV_KEY = KEY_DIR / "epanorthosis_local_nonprod_ed25519.pem"
RUST_SRC = WT / "tools" / "epanorthosis_rust_verifier" / "src" / "main.rs"
RUSTC = "/home/ZKAEDI/.cargo/bin/rustc"
DOMAIN_SEP = b"ZKAEDI-EPANORTHOSIS-OMEGA-CAPSULE-V1\n"
SOURCE_DATE_EPOCH = 1700000000

EXCLUDES = frozenset({
    "manifest/SHA256SUMS",
    "manifest/CAPSULE_MANIFEST.json",
    "manifest/CAPSULE_SIGNATURE.json",
    "zkaedi_epanorthosis_omega_capsule.tar.gz",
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


def main() -> int:
    t0 = time.monotonic()
    CAP_DIR.mkdir(parents=True, exist_ok=True)
    KEY_DIR.mkdir(parents=True, exist_ok=True)

    source_commit = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(WT), "rev-parse", "HEAD"], text=True).strip()
    hen_commit = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(HEN_WT), "rev-parse", "HEAD"], text=True).strip()
    compiler_sha = sha256_file(WT / "zcc")
    hen_cap_sha = sha256_file(HEN_CAP / "zkaedi_henosis_omega_capsule.tar.gz")

    print("[G34] Staging successor capsule payload...", flush=True)
    src_dst = CAP_DIR / "source"
    shutil.rmtree(src_dst, ignore_errors=True)
    src_dst.mkdir(parents=True, exist_ok=True)
    raw_arch = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(WT), "archive", "--format=tar", "HEAD"], timeout=120)
    subprocess.run(["tar", "-xf", "-", "-C", str(src_dst)], input=raw_arch, check=True, timeout=120)

    # Copy both HENOSIS historical receipts/raw AND EPANORTHOSIS receipts (keeping existing G31_RAW_SAMPLES.json)
    ev_hen_dst = CAP_DIR / "evidence" / "henosis_omega"
    shutil.rmtree(ev_hen_dst, ignore_errors=True)
    shutil.copytree(HEN_WT / "evidence" / "henosis_omega", ev_hen_dst)
    shutil.copy2(HEN_CAP / "evidence" / "G13_RAW_SAMPLES.json", CAP_DIR / "evidence" / "G13_RAW_SAMPLES.json")

    ev_ep_dst = CAP_DIR / "evidence" / "epanorthosis_omega"
    shutil.rmtree(ev_ep_dst, ignore_errors=True)
    shutil.copytree(EV_DIR, ev_ep_dst)

    ver_dst = CAP_DIR / "verifiers"
    shutil.rmtree(ver_dst, ignore_errors=True)
    ver_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(RUST_SRC, ver_dst / "epanorthosis_rust_verifier.rs")
    shutil.copy2(WT / "tools" / "epanorthosis_independent_verifier.py", ver_dst / "epanorthosis_independent_verifier.py")

    (CAP_DIR / "README_OFFLINE_REPRODUCTION.md").write_text(
        "# ZKAEDI HENOSIS II — EPANORTHOSIS OMEGA Offline Capsule\n\n"
        "Verify offline:\n"
        "```bash\n"
        "rustc -O -D warnings verifiers/epanorthosis_rust_verifier.rs -o /tmp/ev\n"
        "/tmp/ev --capsule-dir . --require-all-pass\n"
        "```\n",
        encoding="utf-8",
    )

    man_dir = CAP_DIR / "manifest"
    man_dir.mkdir(parents=True, exist_ok=True)
    pub_pem = man_dir / "EPANORTHOSIS_PUBLIC_KEY.pem"
    if not PRIV_KEY.is_file():
        subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(PRIV_KEY)], check=True, capture_output=True, timeout=20)
    subprocess.run(["openssl", "pkey", "-in", str(PRIV_KEY), "-pubout", "-out", str(pub_pem)], check=True, capture_output=True, timeout=20)
    pub_sha = sha256_file(pub_pem)

    print("[G34] Computing SHA256SUMS + POSIX Merkle root...", flush=True)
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
        "schema": "zkaedi.epanorthosis.capsule.manifest.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "source_date_epoch": SOURCE_DATE_EPOCH,
        "source_commit": source_commit,
        "compiler_sha256": compiler_sha,
        "henosis_frozen_commit": hen_commit,
        "henosis_capsule_sha256": hen_cap_sha,
        "rust_verifier_src_sha256": sha256_file(RUST_SRC),
        "python_verifier_sha256": sha256_file(WT / "tools" / "epanorthosis_independent_verifier.py"),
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

    print("[G34] Signing & dual-verifying Ed25519 signature...", flush=True)
    with tempfile.TemporaryDirectory(prefix="epan_sig_") as td_s:
        td = Path(td_s)
        mf = td / "msg.bin"
        sf = td / "sig.bin"
        tf = td / "tamper.bin"
        msg = DOMAIN_SEP + manifest_bytes
        mf.write_bytes(msg)
        subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(PRIV_KEY), "-in", str(mf), "-out", str(sf)], check=True, capture_output=True, timeout=20)
        sig_b64 = base64.b64encode(sf.read_bytes()).decode("ascii")

        pos_ssl = subprocess.run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(pub_pem), "-in", str(mf), "-sigfile", str(sf)], capture_output=True, timeout=20).returncode == 0
        py_code = "import sys; from pathlib import Path; from cryptography.hazmat.primitives.serialization import load_pem_public_key; pub=load_pem_public_key(Path(sys.argv[1]).read_bytes()); pub.verify(Path(sys.argv[3]).read_bytes(), Path(sys.argv[2]).read_bytes())"
        pos_py = subprocess.run(["/usr/bin/python3", "-c", py_code, str(pub_pem), str(mf), str(sf)], capture_output=True, timeout=20).returncode == 0

        tam = bytearray(msg)
        tam[-2] ^= 0x01
        tf.write_bytes(bytes(tam))
        neg_ssl = subprocess.run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(pub_pem), "-in", str(tf), "-sigfile", str(sf)], capture_output=True, timeout=20).returncode != 0
        neg_py = subprocess.run(["/usr/bin/python3", "-c", py_code, str(pub_pem), str(tf), str(sf)], capture_output=True, timeout=20).returncode != 0

    sig_obj = {
        "schema": "zkaedi.epanorthosis.capsule.sig.v1",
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

    print("[G34] Building deterministic tar.gz twice for byte-identity...", flush=True)
    tgz1 = CAP_DIR / "zkaedi_epanorthosis_omega_capsule.tar.gz"
    tgz2 = Path("/tmp/epan_repro_check.tar.gz")
    h1 = write_deterministic_tar_gz(CAP_DIR, tgz1, frozenset({"zkaedi_epanorthosis_omega_capsule.tar.gz"}))
    h2 = write_deterministic_tar_gz(CAP_DIR, tgz2, frozenset({"zkaedi_epanorthosis_omega_capsule.tar.gz"}))
    tgz2.unlink(missing_ok=True)
    tgz_repro_ok = (h1 == h2)

    clean_uni = Path("/tmp/ZKAEDI epanorthosis Ω cleanroom")
    shutil.rmtree(clean_uni, ignore_errors=True)
    clean_uni.mkdir(parents=True, exist_ok=True)
    rust_bin = Path("/tmp/epan_g34_rust_verifier")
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
        offline_pos_ok = (rv_pos.returncode == 0)
        offline_neg_ok = (rv_neg.returncode != 0)
    finally:
        shutil.rmtree(clean_uni, ignore_errors=True)
        rust_bin.unlink(missing_ok=True)

    ok = all([pos_ssl, pos_py, neg_ssl, neg_py, tgz_repro_ok, offline_pos_ok, offline_neg_ok])
    doc = {
        "gate": "G34_AUTHENTICATED_CAPSULE",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": compiler_sha,
        "source_commit": source_commit,
        "henosis_frozen_commit": hen_commit,
        "henosis_capsule_sha256": hen_cap_sha,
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
    (EV_DIR / "G34_AUTHENTICATED_CAPSULE.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{'PASS' if ok else 'FAIL'}] G34 complete sha={h1[:16]} files={len(leaves)} in {doc['elapsed_s']}s", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
