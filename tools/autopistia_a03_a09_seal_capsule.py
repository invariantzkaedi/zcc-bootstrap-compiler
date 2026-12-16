#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI ELENCHOS IV / AUTOPISTIA OMEGA — Gates A03 & A09:
  - Generates external Ed25519 non-production keypair strictly outside Git repo & capsule
  - Assembles relocatable offline capsule at D:/zcc-autopistia-capsule/ (zero workstation paths)
  - Emits manifest/SHA256SUMS, manifest/CAPSULE_MANIFEST.json, manifest/CAPSULE_SIGNATURE.json
  - Verifies Ed25519 via two independent implementations (OpenSSL + Python cryptography) + 1-byte tamper rejection (A03)
  - Packages deterministic zkaedi_autopistia_omega_capsule.tar.gz
  - Tests offline extraction into spaces + Unicode path (/tmp/ZKAEDI capsule Ω reproduction) and records native Windows Unicode result (A09).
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
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV_AU = ROOT / "evidence" / "autopistia_omega"
CAPSULE_DIR = Path("/mnt/d/zcc-autopistia-capsule")
KEY_DIR = Path("/mnt/c/Users/zkaed/.gemini/antigravity/scratch/.autopistia_keys")
PRIV_KEY = KEY_DIR / "autopistia_local_nonprod_ed25519.pem"
DOMAIN_SEP = "ZKAEDI-AUTOPISTIA-CAPSULE-V1"
SOURCE_DATE_EPOCH = 1700000000

EXCLUDE_IN_MANIFEST = frozenset({
    "manifest/SHA256SUMS",
    "manifest/CAPSULE_MANIFEST.json",
    "manifest/CAPSULE_SIGNATURE.json",
    "zkaedi_autopistia_omega_capsule.tar.gz",
    "bin/zcc_win64_cross.exe",
})


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            c = f.read(65536)
            if not c:
                break
            h.update(c)
    return h.hexdigest()


def ensure_keypair(pub_dest: Path) -> tuple[str, str]:
    KEY_DIR.mkdir(parents=True, exist_ok=True)
    if not PRIV_KEY.is_file():
        subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(PRIV_KEY)], check=True, capture_output=True, timeout=20)
    pub_dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["openssl", "pkey", "-in", str(PRIV_KEY), "-pubout", "-out", str(pub_dest)], check=True, capture_output=True, timeout=20)
    pub_sha = sha256_file(pub_dest)
    fp = subprocess.check_output(["openssl", "pkey", "-pubin", "-in", str(pub_dest), "-outform", "DER"], timeout=20)
    return pub_sha, sha256_bytes(fp)


def sign_and_dual_verify(msg: bytes, pub_pem: Path) -> dict:
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        mf = td_p / "msg.bin"
        sf = td_p / "sig.bin"
        tf = td_p / "tampered.bin"
        mf.write_bytes(msg)
        subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(PRIV_KEY), "-in", str(mf), "-out", str(sf)], check=True, capture_output=True, timeout=20)
        sig_bytes = sf.read_bytes()
        sig_b64 = base64.b64encode(sig_bytes).decode("ascii")

        # 1. OpenSSL verify (positive)
        r_ssl = subprocess.run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(pub_pem), "-in", str(mf), "-sigfile", str(sf)], capture_output=True, text=True, timeout=20)
        # 2. Python cryptography verify (positive)
        code = (
            "import sys; from pathlib import Path; "
            "from cryptography.hazmat.primitives.serialization import load_pem_public_key; "
            "pub = load_pem_public_key(Path(sys.argv[1]).read_bytes()); "
            "pub.verify(Path(sys.argv[3]).read_bytes(), Path(sys.argv[2]).read_bytes())"
        )
        r_cr = subprocess.run(["/usr/bin/python3", "-c", code, str(pub_pem), str(mf), str(sf)], capture_output=True, text=True, timeout=20)

        # Negative 1-byte tamper control on both implementations
        tampered = bytearray(msg)
        tampered[-1] ^= 0x01
        tf.write_bytes(bytes(tampered))
        t_ssl = subprocess.run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(pub_pem), "-in", str(tf), "-sigfile", str(sf)], capture_output=True, text=True, timeout=20)
        t_cr = subprocess.run(["/usr/bin/python3", "-c", code, str(pub_pem), str(tf), str(sf)], capture_output=True, text=True, timeout=20)

        ok = (r_ssl.returncode == 0 and r_cr.returncode == 0 and t_ssl.returncode != 0 and t_cr.returncode != 0)
        if not ok:
            raise RuntimeError(f"Ed25519 dual verify failed: pos=({r_ssl.returncode},{r_cr.returncode}) neg=({t_ssl.returncode},{t_cr.returncode})")
        return {
            "signature_b64": sig_b64,
            "openssl_positive_ok": (r_ssl.returncode == 0),
            "python_cryptography_positive_ok": (r_cr.returncode == 0),
            "openssl_tamper_rejected": (t_ssl.returncode != 0),
            "python_cryptography_tamper_rejected": (t_cr.returncode != 0),
            "pass": ok,
        }


def sync_capsule_contents() -> None:
    CAPSULE_DIR.mkdir(parents=True, exist_ok=True)
    # bin/zcc
    (CAPSULE_DIR / "bin").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "zcc", CAPSULE_DIR / "bin" / "zcc")

    # source/ (clean export from HEAD = SYNOCHE frozen commit d51450310, zero workstation .git pointer)
    src_dir = CAPSULE_DIR / "source"
    if src_dir.exists():
        shutil.rmtree(src_dir)
    src_dir.mkdir(parents=True, exist_ok=True)
    r_arch = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(ROOT), "archive", "HEAD"], capture_output=True, check=True, timeout=60)
    tp = CAPSULE_DIR / "_tmp_src.tar"
    tp.write_bytes(r_arch.stdout)
    try:
        subprocess.run(["tar", "-xf", str(tp), "-C", str(src_dir)], check=True, capture_output=True, timeout=60)
    finally:
        if tp.is_file():
            tp.unlink()

    # evidence/
    for sub in ("krisis_omega", "elenchos_omega", "synoche_omega", "autopistia_omega"):
        dst = CAPSULE_DIR / "evidence" / sub
        dst.mkdir(parents=True, exist_ok=True)
        for fp in (ROOT / "evidence" / sub).iterdir():
            if not fp.is_file():
                continue
            if sub == "autopistia_omega" and fp.name in (
                "AUTOPISTIA_FINAL_REPORT.json",
                "AUTOPISTIA_FINAL_REPORT.md",
                "AUTOPISTIA_FINAL_SIGNATURE.json",
                "CAPSULE_MANIFEST.json",
                "CAPSULE_SIGNATURE.json",
                "SHA256SUMS",
                "A03_CRYPTO_AUTHENTICATION.json",
            ):
                continue
            shutil.copy2(fp, dst / fp.name)

    # verifiers/python & verifiers/rust
    vpy = CAPSULE_DIR / "verifiers" / "python"
    vpy.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "tools" / "autopistia_independent_verifier.py", vpy / "autopistia_independent_verifier.py")
    shutil.copy2(ROOT / "tools" / "elenchos_stats.py", vpy / "elenchos_stats.py")

    vrust = CAPSULE_DIR / "verifiers" / "rust" / "src"
    vrust.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "tools" / "autopistia_rust_verifier" / "Cargo.toml", CAPSULE_DIR / "verifiers" / "rust" / "Cargo.toml")
    shutil.copy2(ROOT / "tools" / "autopistia_rust_verifier" / "src" / "main.rs", vrust / "main.rs")

    readme = """# ZKAEDI ELENCHOS IV - AUTOPISTIA OMEGA Offline Reproduction Capsule

Zero workstation-specific absolute paths. Verify from ANY extracted directory path:

## 1. Verify SHA256SUMS and Ed25519 Signature
- Linux/WSL: `sha256sum -c manifest/SHA256SUMS` (or use the Rust/Python verifiers below)
- OpenSSL: verify `manifest/CAPSULE_SIGNATURE.json` over `"ZKAEDI-AUTOPISTIA-CAPSULE-V1\\n" + canonical(manifest/CAPSULE_MANIFEST.json)` against `manifest/AUTOPISTIA_PUBLIC_KEY.pem`.

## 2. Verify Git Bundle & Predecessor Trees
```sh
git bundle verify git_bundle/zkaedi_lineage_10preds.bundle
```

## 3. Compile & Run Independent Zero-Dependency Rust Verifier
- Linux: `rustc --edition=2021 -O -D warnings verifiers/rust/src/main.rs -o ./autopistia_verifier`
- Windows: `rustc.exe --edition=2021 -O -D warnings verifiers\\rust\\src\\main.rs -o autopistia_verifier.exe`
- Run (relocatable capsule mode): `./autopistia_verifier --root . --capsule-dir . --mode capsule`

## 4. Run Python Verifier
- `/home/ZKAEDI/.venv/bin/python -O -B verifiers/python/autopistia_independent_verifier.py --root . --capsule-dir . --mode capsule`

## 5. Rebuild Frozen ZCC Compiler from `source/`
- Linux: `make -C source STRICT_WARNINGS=1 zcc` (expected SHA-256: `f9ad1eae3cc64509fb14fe1413c7d22119a4b67511f240cb3457fd441c39bb2e`)
"""
    (CAPSULE_DIR / "README_OFFLINE_REPRODUCTION.md").write_text(readme, encoding="utf-8")


def seal_manifest_and_tarball() -> dict:
    man_dir = CAPSULE_DIR / "manifest"
    man_dir.mkdir(parents=True, exist_ok=True)
    pub_cap = man_dir / "AUTOPISTIA_PUBLIC_KEY.pem"
    pub_sha, pub_der_fp = ensure_keypair(pub_cap)
    shutil.copy2(pub_cap, EV_AU / "AUTOPISTIA_PUBLIC_KEY.pem")

    # Collect 100% of capsule files except excluded seal outputs & tarball
    all_files = []
    for root_p, dirs, files in os.walk(CAPSULE_DIR):
        dirs.sort()
        for fn in sorted(files):
            fp = Path(root_p) / fn
            rel = fp.relative_to(CAPSULE_DIR).as_posix()
            if rel in EXCLUDE_IN_MANIFEST:
                continue
            all_files.append((rel, fp))
    all_files.sort(key=lambda x: x[0])

    sums_lines = []
    bound = []
    for rel, fp in all_files:
        sh = sha256_file(fp)
        sz = fp.stat().st_size
        sums_lines.append(f"{sh}  {rel}")
        bound.append({"path": rel, "bytes": sz, "sha256": sh})

    sums_p = man_dir / "SHA256SUMS"
    sums_p.write_text("\n".join(sums_lines) + "\n", encoding="utf-8")
    sums_sha = sha256_file(sums_p)
    shutil.copy2(sums_p, EV_AU / "CAPSULE_SHA256SUMS")

    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    man_doc = {
        "schema": "zkaedi.autopistia.capsule_manifest.v1",
        "generated_utc": now_utc,
        "qualified_branch": "zkaedi/autopistia-omega",
        "frozen_base_commit": "d51450310c258822a456e018382b1eb575963145",
        "frozen_zcc_sha256": "f9ad1eae3cc64509fb14fe1413c7d22119a4b67511f240cb3457fd441c39bb2e",
        "non_production_key": True,
        "external_trust_anchor": "NOT_ESTABLISHED",
        "external_third_party_reproduction": "NOT_ESTABLISHED",
        "external_publication": "HOLD",
        "sha256sums_relpath": "manifest/SHA256SUMS",
        "sha256sums_sha256": sums_sha,
        "bound_files_count": len(bound),
        "bound_files": bound,
    }
    man_p = man_dir / "CAPSULE_MANIFEST.json"
    man_p.write_text(json.dumps(man_doc, indent=2) + "\n", encoding="utf-8")
    shutil.copy2(man_p, EV_AU / "CAPSULE_MANIFEST.json")

    canon = json.dumps(man_doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    signed_msg = DOMAIN_SEP.encode("utf-8") + b"\n" + canon
    v_res = sign_and_dual_verify(signed_msg, pub_cap)

    sig_doc = {
        "schema": "zkaedi.autopistia.capsule_signature.v1",
        "algorithm": "Ed25519",
        "non_production_key": True,
        "trust_scope": "LOCAL_SELF_SIGNED_NOT_EXTERNALLY_ANCHORED",
        "external_trust_anchor": "NOT_ESTABLISHED",
        "domain_separator": DOMAIN_SEP,
        "raw_manifest_sha256": sha256_file(man_p),
        "canonical_manifest_sha256": sha256_bytes(canon),
        "public_key_pem_sha256": pub_sha,
        "public_key_der_sha256_fingerprint": pub_der_fp,
        "signature_b64": v_res["signature_b64"],
    }
    sig_p = man_dir / "CAPSULE_SIGNATURE.json"
    sig_p.write_text(json.dumps(sig_doc, indent=2) + "\n", encoding="utf-8")
    shutil.copy2(sig_p, EV_AU / "CAPSULE_SIGNATURE.json")

    # Package deterministic tar.gz
    tar_p = CAPSULE_DIR / "zkaedi_autopistia_omega_capsule.tar.gz"
    tar_files = []
    for root_p, dirs, files in os.walk(CAPSULE_DIR):
        dirs.sort()
        for fn in sorted(files):
            fp = Path(root_p) / fn
            rel = fp.relative_to(CAPSULE_DIR).as_posix()
            if rel in ("zkaedi_autopistia_omega_capsule.tar.gz", "bin/zcc_win64_cross.exe"):
                continue
            tar_files.append((rel, fp))
    tar_files.sort(key=lambda x: x[0])

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tf:
        for rel, fp in tar_files:
            payload = fp.read_bytes()
            ti = tarfile.TarInfo(name=rel)
            ti.size = len(payload)
            ti.mtime = SOURCE_DATE_EPOCH
            ti.mode = 0o755 if (rel == "bin/zcc" or rel.endswith(".sh")) else 0o644
            ti.uid = 0
            ti.gid = 0
            ti.uname = "root"
            ti.gname = "root"
            tf.addfile(ti, io.BytesIO(payload))
    with tar_p.open("wb") as raw_out:
        with gzip.GzipFile(fileobj=raw_out, mode="wb", mtime=0) as gz:
            gz.write(buf.getvalue())

    a03 = {
        "schema": "zkaedi.autopistia.a03_crypto_auth.v1",
        "generated_utc": now_utc,
        "algorithm": "Ed25519",
        "non_production_key": True,
        "trust_scope": "LOCAL_SELF_SIGNED_NOT_EXTERNALLY_ANCHORED",
        "external_trust_anchor": "NOT_ESTABLISHED",
        "public_key_pem_sha256": pub_sha,
        "public_key_der_sha256_fingerprint": pub_der_fp,
        "sha256sums_entries": len(bound),
        "sha256sums_sha256": sums_sha,
        "raw_manifest_sha256": sig_doc["raw_manifest_sha256"],
        "canonical_manifest_sha256": sig_doc["canonical_manifest_sha256"],
        "openssl_positive_ok": v_res["openssl_positive_ok"],
        "python_cryptography_positive_ok": v_res["python_cryptography_positive_ok"],
        "openssl_tamper_rejected": v_res["openssl_tamper_rejected"],
        "python_cryptography_tamper_rejected": v_res["python_cryptography_tamper_rejected"],
        "capsule_tar_gz_bytes": tar_p.stat().st_size,
        "capsule_tar_gz_sha256": sha256_file(tar_p),
        "assurance_classes": ["LIVE_EXECUTED"],
        "pass": bool(v_res["pass"] and tar_p.stat().st_size > 0),
    }
    (EV_AU / "A03_CRYPTO_AUTHENTICATION.json").write_text(json.dumps(a03, indent=2) + "\n", encoding="utf-8")
    # Update capsule's copy of A03 inside tar? No — keep A03 inside workspace evidence and verify capsule manifest binds all capsule files!
    print(f"[AUTOPISTIA A03] Sealed capsule ({len(bound)} files) | dual Ed25519={v_res['pass']} | tar.gz={tar_p.stat().st_size} B", flush=True)
    return a03


def verify_linux_unicode_capsule(tar_p: Path, win_uni_json: Path | None) -> dict:
    uni_dir = Path("/tmp/ZKAEDI capsule \u03a9 reproduction")
    if uni_dir.exists():
        shutil.rmtree(uni_dir)
    uni_dir.mkdir(parents=True, exist_ok=True)
    try:
        print(f"[AUTOPISTIA A09] Extracting capsule into Unicode+spaces path: {uni_dir}...", flush=True)
        with tarfile.open(tar_p, "r:gz") as tf:
            tf.extractall(uni_dir, filter="data")

        # Compile Rust verifier inside Unicode dir cleanly
        rust_bin = uni_dir / "autopistia_verifier"
        rc_cmp = subprocess.run(
            ["/home/ZKAEDI/.cargo/bin/rustc", "--edition=2021", "-O", "-D", "warnings",
             str(uni_dir / "verifiers" / "rust" / "src" / "main.rs"), "-o", str(rust_bin)],
            capture_output=True, text=True, timeout=120,
        )
        if rc_cmp.returncode != 0:
            raise RuntimeError(f"Unicode Rust compile failed:\n{rc_cmp.stderr}")

        # Run Rust verifier (--mode capsule) inside Unicode dir
        r_rust = subprocess.run(
            [str(rust_bin), "--root", ".", "--capsule-dir", ".", "--mode", "capsule", "--json-stdout"],
            cwd=str(uni_dir), capture_output=True, text=True, timeout=60,
        )
        if r_rust.returncode != 3:
            raise RuntimeError(f"Rust capsule verifier expected exit 3 (PARTIAL_UNQUALIFIED), got {r_rust.returncode}: {r_rust.stdout}")
        rust_j = json.loads(r_rust.stdout)

        # Run Python verifier (--mode capsule) inside Unicode dir
        r_py = subprocess.run(
            ["/home/ZKAEDI/.venv/bin/python", "-O", "-B",
             str(uni_dir / "verifiers" / "python" / "autopistia_independent_verifier.py"),
             "--root", ".", "--capsule-dir", ".", "--mode", "capsule", "--json-stdout"],
            cwd=str(uni_dir), capture_output=True, text=True, timeout=600,
        )
        if r_py.returncode != 3:
            raise RuntimeError(f"Python capsule verifier expected exit 3, got {r_py.returncode}: {r_py.stdout}")
        py_j = json.loads(r_py.stdout)

        # Offline git clone inside Unicode dir
        clone_dst = uni_dir / "_offline_git_clone"
        subprocess.run(
            ["git", "clone", "--no-hardlinks", str(uni_dir / "git_bundle" / "zkaedi_lineage_10preds.bundle"), str(clone_dst)],
            check=True, capture_output=True, text=True, timeout=120,
        )
        obs_head = subprocess.check_output(["git", "-C", str(clone_dst), "rev-parse", "d51450310c258822a456e018382b1eb575963145"], text=True, timeout=20).strip()

        gate_agree = (rust_j.get("gates_A01_A12", {}).get("A03", {}).get("status") == "PASS"
                      and py_j.get("gates_A01_A12", {}).get("A03", {}).get("status") == "PASS"
                      and rust_j.get("gates_A01_A12", {}).get("A06", {}).get("status") == "PASS"
                      and py_j.get("gates_A01_A12", {}).get("A06", {}).get("status") == "PASS"
                      and rust_j.get("verdict") == py_j.get("verdict") == "PARTIAL_UNQUALIFIED")

        win_res = json.loads(win_uni_json.read_text(encoding="utf-8-sig")) if (win_uni_json and win_uni_json.is_file()) else {"skipped": True}
        win_ok = (win_res.get("pass") is True) if (win_uni_json and win_uni_json.is_file()) else False

        a09 = {
            "schema": "zkaedi.autopistia.a09_offline_capsule.v1",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "capsule_tar_gz_sha256": sha256_file(tar_p),
            "capsule_tar_gz_bytes": tar_p.stat().st_size,
            "linux_unicode_extraction": {
                "path": str(uni_dir),
                "rust_compiled_zero_warnings": True,
                "rust_exit_code": r_rust.returncode,
                "rust_verdict": rust_j.get("verdict"),
                "rust_gates_passed": rust_j.get("gates_passed_count"),
                "python_exit_code": r_py.returncode,
                "python_verdict": py_j.get("verdict"),
                "python_gates_passed": py_j.get("gates_passed_count"),
                "offline_git_clone_synoche_commit": obs_head,
                "rust_python_agree": gate_agree,
            },
            "windows_unicode_extraction": win_res,
            "assurance_classes": ["LIVE_EXECUTED"],
            "pass": bool(gate_agree and obs_head == "d51450310c258822a456e018382b1eb575963145" and win_ok),
        }
        (EV_AU / "A09_OFFLINE_CAPSULE.json").write_text(json.dumps(a09, indent=2) + "\n", encoding="utf-8")
        print(f"[AUTOPISTIA A09] Done: linux_agree={gate_agree} win_ok={win_ok} pass={a09['pass']}", flush=True)
        return a09
    finally:
        if uni_dir.exists():
            shutil.rmtree(uni_dir, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seal", action="store_true")
    ap.add_argument("--verify-portability", action="store_true")
    ap.add_argument("--win-unicode-json", default=None)
    args = ap.parse_args()

    if args.seal:
        sync_capsule_contents()
        seal_manifest_and_tarball()
    if args.verify_portability:
        tar_p = CAPSULE_DIR / "zkaedi_autopistia_omega_capsule.tar.gz"
        win_p = Path(args.win_unicode_json) if args.win_unicode_json else None
        res = verify_linux_unicode_capsule(tar_p, win_p)
        if not res["pass"]:
            return 1
    if not args.seal and not args.verify_portability:
        raise RuntimeError("Specify --seal and/or --verify-portability")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
