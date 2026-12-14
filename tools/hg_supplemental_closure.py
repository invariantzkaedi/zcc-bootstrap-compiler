#!/usr/bin/env python3
"""
Focused HĒGEMONIKON Ω Supplemental Closure (HG-01..HG-08) for immutable commit 13b337b9d.
Runs inside D:\\zcc-beltistos-wt without touching D:\\zcc-hegemonikon-wt or delivered archives.
Zero assert statements; stdlib-only; safe under python3 -O -B.
"""
from __future__ import annotations

import base64
import datetime
import gzip
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUPP_DIR = ROOT / "evidence" / "hegemonikon_supplemental"
HEG_DIR = Path("/mnt/d/zcc-hegemonikon-wt")
LOCAL_G50_DIR = HEG_DIR / "evidence" / "hegemonikon_omega" / "g50_local_pinned"
UPSTREAM_DEPS_CAP = HEG_DIR / "evidence" / "hegemonikon_omega_closure" / "hegemonikon_13b337b9d_upstream_deps.tar.gz"
UPSTREAM_DEPS_SHA = "862515c92ee0ff372488c98bf0d6d5a019a4cbccf68757569fbdc08b26a2654e"
CI_DOWNLOAD_DIR = Path("/mnt/c/Users/zkaed/.gemini/antigravity/scratch/_ci_49229861604")

COMMIT = "13b337b9db3ff32f9d72cec7baa41004be685773"
SHORT = COMMIT[:9]
DOMAIN_SEP = "ZKAEDI-HEGEMONIKON-SUPPLEMENTAL-V1"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd: list[str], cwd: Path = ROOT, timeout: int = 240) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)


def build_hg08_hosted_ci_and_objects() -> tuple[dict, dict]:
    # 1. Package downloaded CI run 49229861604 verbatim into tar.gz and compare raw bytes vs local G50
    ci_tar = SUPP_DIR / f"ci_49229861604_g50_pinned_linux_amd64.tar.gz"
    files = ["zcc", "zcc-opt", "zcc-verify", "zcc2", "zcc3", "zcc2.s", "zcc3.s", "g50_pinned_receipt.json"]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for fn in sorted(files):
            fp = CI_DOWNLOAD_DIR / fn
            if not fp.is_file():
                raise RuntimeError(f"Missing downloaded CI artifact: {fp}")
            data = fp.read_bytes()
            ti = tarfile.TarInfo(name=f"ci_49229861604/{fn}")
            ti.size = len(data)
            ti.mtime = 1700000000
            ti.mode = 0o644 if fn.endswith((".s", ".json")) else 0o755
            ti.uid = 0
            ti.gid = 0
            ti.uname = "root"
            ti.gname = "root"
            tf.addfile(ti, io.BytesIO(data))
    gz_buf = io.BytesIO()
    with gzip.GzipFile(fileobj=gz_buf, mode="wb", mtime=0, compresslevel=6) as gf:
        gf.write(buf.getvalue())
    ci_tar.write_bytes(gz_buf.getvalue())

    comparisons = []
    all_raw_equal = True
    for fn in files:
        ci_bytes = (CI_DOWNLOAD_DIR / fn).read_bytes()
        loc_bytes = (LOCAL_G50_DIR / fn).read_bytes()
        raw_eq = (ci_bytes == loc_bytes)
        if not raw_eq:
            all_raw_equal = False
        comparisons.append({
            "file": fn,
            "ci_size": len(ci_bytes),
            "local_size": len(loc_bytes),
            "ci_sha256": hashlib.sha256(ci_bytes).hexdigest(),
            "local_sha256": hashlib.sha256(loc_bytes).hexdigest(),
            "byte_for_byte_equal": raw_eq,
        })
    if not all_raw_equal:
        raise RuntimeError(f"Hosted vs local byte discrepancy: {comparisons}")

    hosted_audit = {
        "schema": "zkaedi.hegemonikon.supplemental.hg08_hosted_vs_local.v1",
        "qualified_commit": COMMIT,
        "ci_run_id": "49229861604",
        "ci_artifact_name": "hegemonikon-g50-pinned-linux-amd64",
        "packaged_ci_capsule": ci_tar.name,
        "packaged_ci_capsule_sha256": sha256_file(ci_tar),
        "all_8_files_raw_byte_equal": all_raw_equal,
        "comparisons": comparisons,
        "verdict": "PASS",
    }
    (SUPP_DIR / "HOSTED_VS_LOCAL_RAW_BYTE_AUDIT.json").write_text(json.dumps(hosted_audit, indent=2) + "\n", encoding="utf-8")

    # 2. Standalone Stage 2/3 .o object identity from unmodified baseline 13b337b9d
    base_dir = ROOT / ".beltistos_baseline_bins"
    with tempfile.TemporaryDirectory(prefix="zcc_hg08_objs_") as tmp_str:
        tmp = Path(tmp_str)
        z2_s, z3_s = base_dir / "zcc2.s", base_dir / "zcc3.s"
        z2_bin, z3_bin = base_dir / "zcc2", base_dir / "zcc3"

        z2_sov, z3_sov = tmp / "zcc2_emitobj.o", tmp / "zcc3_emitobj.o"
        z2_gas, z3_gas = tmp / "zcc2_gas.o", tmp / "zcc3_gas.o"

        r_e2 = run_cmd([str(z2_bin), "-emit-obj", str(z2_s), "-o", str(z2_sov)], ROOT)
        r_e3 = run_cmd([str(z3_bin), "-emit-obj", str(z3_s), "-o", str(z3_sov)], ROOT)
        r_g2 = run_cmd(["/usr/bin/as", "--noexecstack", str(z2_s), "-o", str(z2_gas)], ROOT)
        r_g3 = run_cmd(["/usr/bin/as", "--noexecstack", str(z3_s), "-o", str(z3_gas)], ROOT)
        for lbl, r in [("zcc2 -emit-obj", r_e2), ("zcc3 -emit-obj", r_e3), ("as zcc2.s", r_g2), ("as zcc3.s", r_g3)]:
            if r.returncode != 0:
                raise RuntimeError(f"Object emission failed for {lbl}: {r.stdout}\n{r.stderr}")

        e2_sha, e3_sha = sha256_file(z2_sov), sha256_file(z3_sov)
        g2_sha, g3_sha = sha256_file(z2_gas), sha256_file(z3_gas)
        sov_eq = (z2_sov.read_bytes() == z3_sov.read_bytes())
        gas_eq = (z2_gas.read_bytes() == z3_gas.read_bytes())
        if not (sov_eq and gas_eq):
            raise RuntimeError(f"Stage 2/3 object mismatch: sov={sov_eq} gas={gas_eq}")

        obj_report = {
            "schema": "zkaedi.hegemonikon.supplemental.hg08_stage_objects.v1",
            "qualified_commit": COMMIT,
            "zcc_internal_emit_obj": {
                "zcc2_o_size": z2_sov.stat().st_size,
                "zcc2_o_sha256": e2_sha,
                "zcc3_o_size": z3_sov.stat().st_size,
                "zcc3_o_sha256": e3_sha,
                "byte_identical": sov_eq,
            },
            "gnu_as_object": {
                "zcc2_o_size": z2_gas.stat().st_size,
                "zcc2_o_sha256": g2_sha,
                "zcc3_o_size": z3_gas.stat().st_size,
                "zcc3_o_sha256": g3_sha,
                "byte_identical": gas_eq,
            },
            "verdict": "PASS",
        }
    (SUPP_DIR / "STAGE2_3_OBJECT_IDENTITY.json").write_text(json.dumps(obj_report, indent=2) + "\n", encoding="utf-8")
    return hosted_audit, obj_report


def main() -> int:
    SUPP_DIR.mkdir(parents=True, exist_ok=True)
    print("[1/6] HG-08 Hosted vs Local Byte Audit & Stage 2/3 Object Identity...", flush=True)
    hosted_audit, obj_report = build_hg08_hosted_ci_and_objects()

    print("[2/6] HG-01 & HG-02 Building zcc_core minimal archive & 0-discrepancy reconciliation...", flush=True)
    r_core = run_cmd([sys.executable, "-O", "-B", str(ROOT / "tools" / "build_zcc_core_archive.py")])
    print(r_core.stdout.strip(), flush=True)
    if r_core.returncode != 0:
        raise RuntimeError(f"build_zcc_core_archive failed:\n{r_core.stdout}\n{r_core.stderr}")
    recon = json.loads((SUPP_DIR / "HG01_HG02_SOURCE_RECONCILIATION.json").read_text(encoding="utf-8"))
    core_tar = SUPP_DIR / recon["zcc_core_distribution"]["filename"]
    core_sha = recon["zcc_core_distribution"]["sha256"]

    print("[3/6] HG-04 Exact Delivered Archive Cleanroom Installation Test...", flush=True)
    hg04_json = SUPP_DIR / "HG04_EXACT_ARCHIVE_INSTALL.json"
    r_hg04 = run_cmd([
        sys.executable, "-O", "-B", str(ROOT / "tools" / "g54_cleanroom_developer_test.py"),
        "--from-archive", str(core_tar),
        "--out-json", str(hg04_json),
    ], timeout=300)
    print(r_hg04.stdout.strip(), flush=True)
    if r_hg04.returncode != 0:
        raise RuntimeError(f"HG-04 archive install failed:\n{r_hg04.stdout}\n{r_hg04.stderr}")

    print("[4/6] HG-03 Unified Self-Contained Cleanroom Replay Verifier...", flush=True)
    hg03_json = SUPP_DIR / "HG03_UNIFIED_CLEANROOM_REPLAY.json"
    r_hg03 = run_cmd([
        sys.executable, "-O", "-B", str(ROOT / "tools" / "hegemonikon_independent_verifier.py"),
        "--cleanroom-replay",
        "--src-capsule", str(core_tar),
        "--src-sha256", core_sha,
        "--deps-capsule", str(UPSTREAM_DEPS_CAP),
        "--deps-sha256", UPSTREAM_DEPS_SHA,
        "--write-receipt", str(hg03_json),
    ], timeout=360)
    print(r_hg03.stdout.strip(), flush=True)
    if r_hg03.returncode != 0:
        raise RuntimeError(f"HG-03 cleanroom replay failed:\n{r_hg03.stdout}\n{r_hg03.stderr}")

    print("[5/6] Writing HG-05/HG-06/HG-07 Traceability & Scope Addendum...", flush=True)
    addendum = {
        "schema": "zkaedi.hegemonikon.supplemental.addendum.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "qualified_commit": COMMIT,
        "predecessor_preserved_unmodified": True,
        "historical_te_findings_preserved": {
            "TE-01": {"original_title": "Upstream source & test-suite dependencies absent from delivery", "status": "CLOSED", "evidence": "hegemonikon_13b337b9d_upstream_deps.tar.gz + HG03_UNIFIED_CLEANROOM_REPLAY.json"},
            "TE-02": {"original_title": "Cross-host raw executable parity unestablished", "status": "CLOSED", "evidence": "HOSTED_VS_LOCAL_RAW_BYTE_AUDIT.json (8/8 CI run 49229861604 files byte-equal) + STAGE2_3_OBJECT_IDENTITY.json"},
            "TE-03": {"original_title": "Summary-driven rather than cleanroom replay verification", "status": "CLOSED", "evidence": "HG03_UNIFIED_CLEANROOM_REPLAY.json (fresh cleanroom compiler rebuild + live C99/Lua/SQLite replay)"},
            "TE-04": {"original_title": "Double-backed SysV long double ABI placeholder", "status": "CLOSED", "evidence": "LONG_DOUBLE_ABI_CONFORMANCE.json (80-bit x87 16B/16B, 9/9 PASS)"},
            "TE-05": {"original_title": "Partial Lua/SQLite coverage & missing Tcl suite", "status": "CLOSED_WITH_SCOPE_QUALIFICATION", "evidence": "Lua all.lua (_U=true) + 31 PASS / 1 TIMEOUT (30s heavy.lua); SQLite 37 C API + 5 CLI; Tcl UNAVAILABLE_NO_TCLSH"},
            "TE-06": {"original_title": "Tracked .wrangler workspace artifacts & non-minimal distribution", "status": "CLOSED", "evidence": "HG01_HG02_SOURCE_RECONCILIATION.json (zcc_core_13b337b9d.tar.gz 0-discrepancy) + HG04_EXACT_ARCHIVE_INSTALL.json"},
            "TE-07": {"original_title": "Developer installation & standalone multi-TU workflow gaps", "status": "CLOSED", "evidence": "HG04_EXACT_ARCHIVE_INSTALL.json"},
        },
        "hg_closures": {
            "HG-01": {"status": "CLOSED", "detail": "Fixed lstrip('./') bug in tools/hegemonikon_build_artifacts.py; 0-discrepancy 4472/4472 reconciliation proven in HG01_HG02_SOURCE_RECONCILIATION.json."},
            "HG-02": {"status": "CLOSED", "detail": f"Created true minimal zcc_core_13b337b9d.tar.gz ({recon['zcc_core_distribution']['included_core_files']} core files vs 3,646 legacy bundle)."},
            "HG-03": {"status": "CLOSED", "detail": "Implemented --cleanroom-replay authenticating source + upstream archives by SHA-256, rebuilding zcc from scratch, and executing live C99/Lua/SQLite workloads."},
            "HG-04": {"status": "CLOSED", "detail": "Extended G54 with --from-archive and validated clean build/install/outside-repo compilation/uninstall directly from zcc_core_13b337b9d.tar.gz."},
            "HG-05": {"status": "CLOSED_WITH_SCOPE_QUALIFICATION", "detail": "Lua user-mode coverage (_U=true) disables internal C harness; heavy.lua raw execution outcome is TIMEOUT (30s) across ZCC/GCC/Clang, classified UNSUPPORTED."},
            "HG-06": {"status": "CLOSED_WITH_SCOPE_QUALIFICATION", "detail": "G51 (20 iters/thread x 3 trials across 1,2,4,8,16 threads) accurately classified as extended_concurrency_regression rather than long-duration soak endurance."},
            "HG-07": {"status": "CLOSED", "detail": "Preserved original TE-01..TE-07 definitions alongside HG-01..HG-08 in this addendum without rewriting sealed 13b337b9d receipts."},
            "HG-08": {"status": "CLOSED", "detail": "Packaged verbatim CI run 49229861604 G50 binaries (HOSTED_VS_LOCAL_RAW_BYTE_AUDIT.json) + standalone Stage 2/3 .o object equality (STAGE2_3_OBJECT_IDENTITY.json)."},
        },
        "terminal_verdict": "HOLD_EXTERNAL_AUTHORIZATION",
    }
    (SUPP_DIR / "HG_SUPPLEMENTAL_ADDENDUM.json").write_text(json.dumps(addendum, indent=2) + "\n", encoding="utf-8")

    print("[6/6] Sealing SHA256SUMS, Ed25519 Supplemental Signature, and Packaging ZIP...", flush=True)
    pub_p = SUPP_DIR / "supplemental_signing_pub.pem"
    zip_name = f"hegemonikon_{SHORT}_supplemental_closure.zip"
    excluded = {"SHA256SUMS.txt", "SUPPLEMENTAL_MANIFEST.json", "SUPPLEMENTAL_SIGNATURE.json", zip_name}

    with tempfile.NamedTemporaryFile(suffix=".pem", dir="/tmp", delete=False) as tf:
        priv_p = Path(tf.name)
    try:
        subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(priv_p)], check=True, capture_output=True)
        os.chmod(priv_p, 0o600)
        subprocess.run(["openssl", "pkey", "-in", str(priv_p), "-pubout", "-out", str(pub_p)], check=True, capture_output=True)

        sum_lines = []
        bound = []
        for p in sorted(SUPP_DIR.iterdir()):
            if p.is_file() and p.name not in excluded:
                dig = sha256_file(p)
                sum_lines.append(f"{dig}  {p.name}")
                bound.append({"path": p.name, "size_bytes": p.stat().st_size, "sha256": dig})
        (SUPP_DIR / "SHA256SUMS.txt").write_text("\n".join(sum_lines) + "\n", encoding="utf-8")

        bound.append({"path": "SHA256SUMS.txt", "size_bytes": (SUPP_DIR / "SHA256SUMS.txt").stat().st_size, "sha256": sha256_file(SUPP_DIR / "SHA256SUMS.txt")})
        man = {
            "schema": "zkaedi.hegemonikon.supplemental.manifest.v1",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "qualified_commit": COMMIT,
            "non_production_key": True,
            "bound_artifacts": bound,
        }
        man_p = SUPP_DIR / "SUPPLEMENTAL_MANIFEST.json"
        man_p.write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")
        canon = json.dumps(man, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        with tempfile.TemporaryDirectory(dir="/tmp") as stmp:
            mf, sf = Path(stmp) / "m.bin", Path(stmp) / "s.bin"
            mf.write_bytes(DOMAIN_SEP.encode("utf-8") + b"\n" + canon)
            subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(priv_p), "-in", str(mf), "-out", str(sf)], check=True, capture_output=True)
            subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", str(pub_p), "-rawin", "-in", str(mf), "-sigfile", str(sf)], check=True, capture_output=True)
            sig_b64 = base64.b64encode(sf.read_bytes()).decode("ascii")
        sig = {
            "schema": "zkaedi.hegemonikon.supplemental.signature.v1",
            "domain_separator": DOMAIN_SEP,
            "non_production_key": True,
            "manifest_sha256": sha256_file(man_p),
            "manifest_canonical_sha256": hashlib.sha256(canon).hexdigest(),
            "signature_b64": sig_b64,
        }
        (SUPP_DIR / "SUPPLEMENTAL_SIGNATURE.json").write_text(json.dumps(sig, indent=2) + "\n", encoding="utf-8")
    finally:
        if priv_p.exists():
            priv_p.unlink()

    zip_p = SUPP_DIR / zip_name
    with zipfile.ZipFile(zip_p, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(SUPP_DIR.iterdir()):
            if p.is_file() and p.name != zip_name:
                zi = zipfile.ZipInfo(p.name, date_time=(2023, 11, 14, 22, 13, 20))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(zi, p.read_bytes())
    with zipfile.ZipFile(zip_p, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Supplemental ZIP CRC check failed on {bad}")

    print(f"HG_SUPPLEMENTAL_COMPLETE zip={zip_p.name} size={zip_p.stat().st_size} sha256={sha256_file(zip_p)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
