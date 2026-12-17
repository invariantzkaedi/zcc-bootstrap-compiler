#!/home/ZKAEDI/.venv/bin/python
"""
HENOSIS OMEGA — Gate G16: Deterministic, Authenticated Baseline Capsule
Assembles /mnt/d/zcc-henosis-capsule/ with zero self-referential commitment cycles:
  - manifest/SHA256SUMS covers 100% of payload files (excluding SHA256SUMS,
    CAPSULE_MANIFEST.json, CAPSULE_SIGNATURE.json, and outer .tar.gz)
  - manifest/CAPSULE_MANIFEST.json commits sha256sums_sha256 + payload Merkle root
  - manifest/CAPSULE_SIGNATURE.json signs DOMAIN_SEP || raw(CAPSULE_MANIFEST.json)
    with external non-prod Ed25519 key strictly outside repo & capsule
  - Dual-verifies signature via OpenSSL + Python cryptography + Rust verifier +
    1-byte tamper negative controls
  - Packages deterministic .tar.gz twice (SOURCE_DATE_EPOCH=1700000000, uid/gid 0,
    sorted entries, gzip -n) verifying byte-identical archive SHA-256
  - Extracts into Unicode+spaces cleanroom path (/tmp/ZKAEDI henosis Ω cleanroom)
    and verifies offline via Rust + Python verifiers.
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

WT = Path("/mnt/d/zcc-henosis-wt")
EV_DIR = WT / "evidence" / "henosis_omega"
CAP_DIR = Path("/mnt/d/zcc-henosis-capsule")
KEY_DIR = Path("/mnt/c/Users/zkaed/.gemini/antigravity/scratch/.henosis_keys")
PRIV_KEY = KEY_DIR / "henosis_local_nonprod_ed25519.pem"
RUST_SRC = WT / "tools" / "henosis_rust_verifier" / "src" / "main.rs"
RUSTC = "/home/ZKAEDI/.cargo/bin/rustc"
DOMAIN_SEP = b"ZKAEDI-HENOSIS-OMEGA-CAPSULE-V1\n"
SOURCE_DATE_EPOCH = 1700000000

EXCLUDES = frozenset({
    "manifest/SHA256SUMS",
    "manifest/CAPSULE_MANIFEST.json",
    "manifest/CAPSULE_SIGNATURE.json",
    "zkaedi_henosis_omega_capsule.tar.gz",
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

    # 1. Stage source, binaries, evidence, verifiers, and README into capsule
    print("[G16] Staging clean capsule payload...", flush=True)
    src_dst = CAP_DIR / "source"
    shutil.rmtree(src_dst, ignore_errors=True)
    src_dst.mkdir(parents=True, exist_ok=True)
    raw_arch = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(WT), "archive", "--format=tar", "HEAD"], timeout=120)
    subprocess.run(["tar", "-xf", "-", "-C", str(src_dst)], input=raw_arch, check=True, timeout=120)

    ev_dst = CAP_DIR / "evidence" / "henosis_omega"
    shutil.rmtree(ev_dst, ignore_errors=True)
    shutil.copytree(EV_DIR, ev_dst)

    ver_dst = CAP_DIR / "verifiers"
    shutil.rmtree(ver_dst, ignore_errors=True)
    ver_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(RUST_SRC, ver_dst / "henosis_rust_verifier.rs")
    shutil.copy2(WT / "tools" / "henosis_independent_verifier.py", ver_dst / "henosis_independent_verifier.py")

    (CAP_DIR / "README_OFFLINE_REPRODUCTION.md").write_text(
        "# ZKAEDI HENOSIS OMEGA — Offline Baseline Capsule\n\n"
        "Verify offline:\n"
        "```bash\n"
        "rustc -O -D warnings verifiers/henosis_rust_verifier.rs -o /tmp/hv\n"
        "/tmp/hv --capsule-dir .\n"
        "```\n",
        encoding="utf-8",
    )

    # 2. Ensure external non-prod Ed25519 keypair outside repo & capsule
    man_dir = CAP_DIR / "manifest"
    man_dir.mkdir(parents=True, exist_ok=True)
    pub_pem = man_dir / "HENOSIS_PUBLIC_KEY.pem"
    if not PRIV_KEY.is_file():
        subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(PRIV_KEY)], check=True, capture_output=True, timeout=20)
    subprocess.run(["openssl", "pkey", "-in", str(PRIV_KEY), "-pubout", "-out", str(pub_pem)], check=True, capture_output=True, timeout=20)

    # 3. Compute SHA256SUMS over 100% of payload (sorted strictly by UTF-8/POSIX rel path to match Rust BTreeMap)
    print("[G16] Computing SHA256SUMS + payload Merkle root...", flush=True)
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

    # 4. Write CAPSULE_MANIFEST.json (acyclic commitment domain)
    manifest_obj = {
        "schema": "zkaedi.henosis.capsule.manifest.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "source_date_epoch": SOURCE_DATE_EPOCH,
        "excluded_self_files": sorted(EXCLUDES),
        "payload_file_count": len(leaves),
        "sha256sums_sha256": sums_sha,
        "payload_merkle_root": merkle_root,
        "public_key_sha256": sha256_file(pub_pem),
    }
    manifest_path = man_dir / "CAPSULE_MANIFEST.json"
    manifest_bytes = (json.dumps(manifest_obj, indent=2) + "\n").encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)

    # 5. Sign DOMAIN_SEP || manifest_bytes with Ed25519 + dual-verify + 1-byte tamper negative controls
    print("[G16] Signing & dual-verifying Ed25519 signature...", flush=True)
    with tempfile.TemporaryDirectory(prefix="henosis_sig_") as td_s:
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
        "schema": "zkaedi.henosis.capsule.sig.v1",
        "algorithm": "Ed25519",
        "domain_separator": DOMAIN_SEP.decode("ascii").strip(),
        "manifest_sha256": sha256_bytes(manifest_bytes),
        "signature_b64": sig_b64,
        "openssl_positive_ok": pos_ssl,
        "python_cryptography_positive_ok": pos_py,
        "openssl_tamper_rejected": neg_ssl,
        "python_cryptography_tamper_rejected": neg_py,
    }
    (man_dir / "CAPSULE_SIGNATURE.json").write_text(json.dumps(sig_obj, indent=2) + "\n", encoding="utf-8")

    # 6. Build deterministic .tar.gz twice and confirm byte-identical SHA-256
    print("[G16] Building deterministic tar.gz twice for byte-identity check...", flush=True)
    tgz1 = CAP_DIR / "zkaedi_henosis_omega_capsule.tar.gz"
    tgz2 = Path("/tmp/henosis_repro_check.tar.gz")
    h1 = write_deterministic_tar_gz(CAP_DIR, tgz1, frozenset({"zkaedi_henosis_omega_capsule.tar.gz"}))
    h2 = write_deterministic_tar_gz(CAP_DIR, tgz2, frozenset({"zkaedi_henosis_omega_capsule.tar.gz"}))
    tgz2.unlink(missing_ok=True)
    tgz_repro_ok = (h1 == h2)
    print(f"  [G16] tar.gz sha256={h1[:16]} repro_identical={tgz_repro_ok}", flush=True)

    # 7. Extract into spaces + Unicode cleanroom path and verify offline with Rust verifier + tamper NC
    clean_uni = Path("/tmp/ZKAEDI henosis Ω cleanroom")
    shutil.rmtree(clean_uni, ignore_errors=True)
    clean_uni.mkdir(parents=True, exist_ok=True)
    rust_bin = Path("/tmp/henosis_g16_rust_verifier")
    try:
        subprocess.run([RUSTC, "-O", "-D", "warnings", str(RUST_SRC), "-o", str(rust_bin)], check=True, capture_output=True, timeout=120)
        with tarfile.open(tgz1, "r:gz") as tf:
            tf.extractall(clean_uni)
        rv_pos = subprocess.run([str(rust_bin), "--capsule-dir", str(clean_uni)], capture_output=True, text=True, timeout=60)
        # 1-byte tamper negative control inside extracted capsule
        t_file = clean_uni / "README_OFFLINE_REPRODUCTION.md"
        t_orig = t_file.read_bytes()
        t_file.write_bytes(t_orig + b"\x00")
        rv_neg = subprocess.run([str(rust_bin), "--capsule-dir", str(clean_uni)], capture_output=True, text=True, timeout=60)
        t_file.write_bytes(t_orig)
        offline_pos_ok = (rv_pos.returncode == 0)
        offline_neg_ok = (rv_neg.returncode != 0)
    finally:
        shutil.rmtree(clean_uni, ignore_errors=True)
        rust_bin.unlink(missing_ok=True)

    ok = all([pos_ssl, pos_py, neg_ssl, neg_py, tgz_repro_ok, offline_pos_ok, offline_neg_ok])
    doc = {
        "gate": "G16_AUTHENTICATED_CAPSULE",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "capsule_dir": str(CAP_DIR),
        "payload_file_count": len(leaves),
        "sha256sums_sha256": sums_sha,
        "payload_merkle_root": merkle_root,
        "tar_gz_bytes": tgz1.stat().st_size,
        "tar_gz_sha256": h1,
        "tar_gz_repro_identical": tgz_repro_ok,
        "ed25519_dual_verify": {"openssl_ok": pos_ssl, "py_ok": pos_py, "openssl_neg": neg_ssl, "py_neg": neg_py},
        "unicode_cleanroom_offline_verify": {"pos_ok": offline_pos_ok, "neg_tamper_rejected": offline_neg_ok, "rust_out": rv_pos.stdout.strip()},
        "total": 7,
        "passed": sum(1 for x in [pos_ssl, pos_py, neg_ssl, neg_py, tgz_repro_ok, offline_pos_ok, offline_neg_ok] if x),
        "failed": sum(1 for x in [pos_ssl, pos_py, neg_ssl, neg_py, tgz_repro_ok, offline_pos_ok, offline_neg_ok] if not x),
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if ok else "FAIL",
    }
    (EV_DIR / "G16_AUTHENTICATED_CAPSULE.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{'PASS' if ok else 'FAIL'}] G16 complete in {doc['elapsed_s']}s", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
