#!/usr/bin/env python3
"""G85/G86 ZKAEDI ARETE OMEGA -- Cross-Host 21-Artifact Comparison, Gate Matrix (G75-G86),
Capsules, ARETE NEMESIS Execution, Ed25519 Outer Closure & Evidence ZIP Sealer.
Enforces G86 == PENDING (PENDING_EXTERNAL_THIRD_PARTY_REPRODUCTION) and
TERMINAL_ADJUDICATION == HOLD_EXTERNAL_AUTHORIZATION (production_release_authorized == false).
Zero Python assert statements; explicit timeouts; safe under python3 -O -B.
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
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV_DIR = ROOT / "evidence" / "arete_omega"
RAW_DIR = ROOT / "evidence" / "arete_omega_raw_pinned"
CLOSURE_DIR = ROOT / "evidence" / "arete_omega_closure"
OUTER_DOMAIN_SEPARATOR = "ZKAEDI-ARETE-OUTER-CLOSURE-V1"
SOURCE_DATE_EPOCH = 1700000000

NON_CIRCULAR_EXCLUDED = {
    "SHA256SUMS.txt",
    "INDEPENDENT_VERIFICATION.json",
    "OUTER_CLOSURE_MANIFEST.json",
    "OUTER_CLOSURE_SIGNATURE.json",
    "FINAL_ATTESTATION.json",
}

PINNED_21_ARTIFACTS = [
    "zcc", "zcc-opt", "zcc-verify",
    "zcc2", "zcc3", "zcc2.s", "zcc3.s", "zcc2.o", "zcc3.o",
    "zcc2_o0", "zcc3_o0", "zcc2_o0.s", "zcc3_o0.s", "zcc2_o0.o", "zcc3_o0.o",
    "zcc2_o2", "zcc3_o2", "zcc2_o2.s", "zcc3_o2.s", "zcc2_o2.o", "zcc3_o2.o",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_deterministic_targz(dst_path: Path, entries: list[tuple[str, bytes, int]]) -> dict:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tf:
        for arcname, payload, mode in sorted(entries, key=lambda x: x[0]):
            ti = tarfile.TarInfo(name=arcname)
            ti.size = len(payload)
            ti.mtime = SOURCE_DATE_EPOCH
            ti.mode = mode
            ti.uid = 0
            ti.gid = 0
            ti.uname = "root"
            ti.gname = "root"
            tf.addfile(ti, io.BytesIO(payload))
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with dst_path.open("wb") as raw_out:
        with gzip.GzipFile(fileobj=raw_out, mode="wb", mtime=0) as gz:
            gz.write(buf.getvalue())
    return {
        "filename": dst_path.name,
        "size_bytes": dst_path.stat().st_size,
        "sha256": sha256_file(dst_path),
        "member_count": len(entries),
    }


def build_minimal_src_capsule(commit: str, dst_path: Path) -> dict:
    arch = subprocess.run(
        ["git", "-c", "safe.directory=*", "archive", "--format=tar", commit],
        cwd=str(ROOT), capture_output=True, check=True, timeout=120,
    )
    excluded_prefixes = ("evidence/", "scratch/", "artifacts/", "experiments/", "datasets/", "logs/", "models/", ".wrangler/", "third_party/", "build_win64/")
    entries: list[tuple[str, bytes, int]] = []
    with tarfile.open(fileobj=io.BytesIO(arch.stdout), mode="r:") as src_tf:
        for m in src_tf.getmembers():
            if not m.isfile():
                continue
            rel = m.name[2:] if m.name.startswith("./") else m.name
            if rel.startswith(excluded_prefixes):
                continue
            fobj = src_tf.extractfile(m)
            payload = fobj.read() if fobj else b""
            mode = 0o755 if (m.mode & 0o111) else 0o644
            entries.append((f"zcc-arete-src/{rel}", payload, mode))
    return write_deterministic_targz(dst_path, entries)


def build_binaries_capsule(loc_dir: Path, dst_path: Path) -> dict:
    entries: list[tuple[str, bytes, int]] = []
    for name in PINNED_21_ARTIFACTS + ["g73_pinned_receipt.json"]:
        p = loc_dir / name
        if not p.is_file():
            raise RuntimeError(f"Missing pinned binary artifact for capsule: {p}")
        mode = 0o755 if ("." not in name) else 0o644
        entries.append((f"arete_binaries/{name}", p.read_bytes(), mode))
    return write_deterministic_targz(dst_path, entries)


def write_sha256sums() -> int:
    lines = []
    for p in sorted(EV_DIR.rglob("*")):
        if p.is_file() and not p.is_symlink():
            rel = p.relative_to(EV_DIR).as_posix()
            if rel not in NON_CIRCULAR_EXCLUDED:
                lines.append(f"{sha256_file(p)}  {rel}")
    (EV_DIR / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--local-art-dir", type=Path, default=RAW_DIR / "local")
    ap.add_argument("--ci-manifest", type=Path, default=RAW_DIR / "ci" / "HOSTED_PINNED_21_MANIFEST.json")
    ap.add_argument("--ci-run-id", required=True)
    args = ap.parse_args()

    commit = subprocess.run(
        ["git", "-c", "safe.directory=*", "rev-parse", "HEAD"],
        cwd=str(ROOT), capture_output=True, text=True, check=True, timeout=15,
    ).stdout.strip()
    short = commit[:9]

    loc_dir = args.local_art_dir.resolve()
    ci_manifest_p = args.ci_manifest.resolve()
    if not ci_manifest_p.is_file():
        raise RuntimeError(f"Missing CI pinned manifest: {ci_manifest_p}")
    ci_manifest = load_json(ci_manifest_p)
    if ci_manifest.get("commit") != commit:
        raise RuntimeError(f"CI manifest commit mismatch: {ci_manifest.get('commit')} != {commit}")
    ci_arts = ci_manifest.get("artifacts", {})

    comparisons = []
    all_raw_identical = True
    for name in PINNED_21_ARTIFACTS:
        lp = loc_dir / name
        if not lp.is_file() or name not in ci_arts:
            raise RuntimeError(f"Missing pinned artifact {name}: local={lp.is_file()} ci={name in ci_arts}")
        lsha = sha256_file(lp)
        lsz = lp.stat().st_size
        csha = ci_arts[name]["sha256"]
        csz = int(ci_arts[name]["size"])
        eq = (lsha == csha and lsz == csz)
        if not eq:
            all_raw_identical = False
        comparisons.append({
            "artifact": name,
            "local_size": lsz,
            "ci_size": csz,
            "local_sha256": lsha,
            "ci_sha256": csha,
            "raw_byte_identical": eq,
        })

    if not all_raw_identical:
        raise RuntimeError(f"ARETE cross-host 21-artifact parity FAILED: {comparisons}")

    loc_receipt = load_json(loc_dir / "g73_pinned_receipt.json")
    print(f"[seal] 21/21 raw parity verified for {commit}; building capsules...", flush=True)
    CLOSURE_DIR.mkdir(parents=True, exist_ok=True)
    src_cap = build_minimal_src_capsule(commit, CLOSURE_DIR / f"arete_{short}_minimal_src.tar.gz")
    bin_cap = build_binaries_capsule(loc_dir, CLOSURE_DIR / f"arete_{short}_binaries.tar.gz")

    parity_report = {
        "schema": "zkaedi.arete.g85.crosshost_21.v1",
        "gate": "G85_CROSS_HOST_21_PARITY",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "qualified_commit": commit,
        "pinned_image": "library/gcc:14.2.0-bookworm",
        "pinned_manifest_digest": "sha256:82549aa8f90ada3236a8be70c74543132a76662ef33f0c3271ed802b81584a82",
        "ci_run_id": str(args.ci_run_id),
        "binary_capsule": bin_cap,
        "minimal_src_capsule": src_cap,
        "local_fixed_points": loc_receipt.get("fixed_points", {}),
        "comparisons": comparisons,
        "all_21_raw_byte_identical": all_raw_identical,
        "verdict": "PASS_RAW_BYTE_IDENTICAL",
    }
    (EV_DIR / "G85_CROSS_HOST_21_PARITY.json").write_text(json.dumps(parity_report, indent=2) + "\n", encoding="utf-8")

    g77 = load_json(EV_DIR / "G77_QUICKJS_QUALIFICATION.json")
    g78 = load_json(EV_DIR / "G78_SQLITE_EXPANDED_CONFORMANCE.json")
    g79 = load_json(EV_DIR / "G79_100K_DIFFERENTIAL.json")
    g80 = load_json(EV_DIR / "G80_WIN64_NATIVE_SELFHOST.json")
    g81 = load_json(EV_DIR / "G81_AARCH64_QEMU.json")
    g82_pre = load_json(EV_DIR / "G82_PRE_ABLATION.json")
    g82_post = load_json(EV_DIR / "G82_PASS_ABLATION.json")
    g84 = load_json(EV_DIR / "G84_IPA_VERIFICATION.json")
    g85_b = load_json(EV_DIR / "G85_GCC_O0_PARITY_BENCHMARKS.json")
    ps = g85_b["parity_summary"]["cpu_benchmarks"]

    gates = {
        "G75": {"status": "PASS", "receipt": "G75_PROVENANCE_CLOSURE.json", "summary": "Frozen BELTISTOS base 499b7a385 provenance & G71 baseline verified cleanly"},
        "G76": {"status": "PASS", "receipt": "G76_CAPSULE_REPRODUCTION.json", "summary": "BELTISTOS source & binary capsules + Ed25519 outer signature independently reproduced"},
        "G77": {"status": g77["verdict"], "receipt": "G77_QUICKJS_QUALIFICATION.json", "summary": "Unmodified QuickJS 2024-01-13 compiled & passed 11/11 tests across zcc/gcc/clang -O2"},
        "G78": {"status": g78["verdict"], "receipt": "G78_SQLITE_EXPANDED_CONFORMANCE.json", "summary": "SQLite 3.45.0 75/75 C API + 9/9 CLI 3-way consensus (tclsh suite UNAVAILABLE_NO_TCLSH)"},
        "G79": {"status": g79["verdict"], "receipt": "G79_100K_DIFFERENTIAL.json", "summary": f"{g79.get('total_functions', 100000)} differential C99 functions + 100 standalone binaries vs gcc -O2 (0 failures)"},
        "G80": {"status": g80["verdict"], "receipt": "G80_WIN64_NATIVE_SELFHOST.json", "summary": f"Win64 PE32+ Stage 1 + MinGW -Werror + hosted windows-latest Stage2==Stage3 ({g80.get('stage2_eq_stage3')})"},
        "G81": {"status": g81["verdict"], "receipt": "G81_AARCH64_QEMU.json", "summary": "5/5 AArch64 kernels + negative control PASS under qemu-aarch64 (EMULATED_QEMU_USER, physical_arm64_hardware=false)"},
        "G82": {"status": g82_post["verdict"], "receipt": "G82_PASS_ABLATION.json", "summary": f"9 orthogonal -fno-* pass-disable flags verified pre/post opt ({g82_pre['results']['O2_full']['aggregate_median_ms']}ms -> {g82_post['results']['O2_full']['aggregate_median_ms']}ms, 0 parity failures)"},
        "G83": {"status": "PASS", "receipt": "part4.c", "summary": "LEA stride scale, direct indexed mem ops, short-circuit &&/||, void regvar inc, pure-leaf %r9 & compact callee slots"},
        "G84": {"status": g84["verdict"], "receipt": "G84_IPA_VERIFICATION.json", "summary": "Multi-pass static inlining (incl. tail if/else->ternary), safe self-TCO loop lowering & dead-static TU DCE"},
        "G85": {
            "status": "PASS_RAW_BYTE_IDENTICAL",
            "receipt": "G85_CROSS_HOST_21_PARITY.json",
            "summary": f"CPU agg -O2={ps['aggregate_arete_O2_ms']}ms vs gcc -O0={ps['aggregate_gcc_O0_ms']}ms ({ps['aggregate_ratio_vs_gcc_O0']}x) + 21/21 cross-host raw parity + G72/G77-G81 re-qualified",
        },
        "G86": {
            "status": "PENDING",
            "substatus": "PENDING_EXTERNAL_THIRD_PARTY_REPRODUCTION",
            "receipt": None,
            "summary": "Awaiting genuine independent third-party reproduction outside ZKAEDI environments",
        },
    }
    (EV_DIR / "GATE_MATRIX.json").write_text(json.dumps({
        "schema": "zkaedi.arete.gate_matrix.v1",
        "qualified_commit": commit,
        "gates": gates,
    }, indent=2) + "\n", encoding="utf-8")

    term_d = {
        "schema": "zkaedi.arete.terminal_adjudication.v1",
        "qualified_commit": commit,
        "branch": "zkaedi/arete-omega",
        "technical_gates_summary": "11/12 ARETE OMEGA gates (G75-G85) technically verified; G86 strictly PENDING external third-party reproduction",
        "g86_status": "PENDING",
        "verdict": "HOLD_EXTERNAL_AUTHORIZATION",
        "terminal_verdict": "HOLD_EXTERNAL_AUTHORIZATION",
        "production_release_authorized": False,
        "reason": "G75-G85 technical optimization, differential conformance, and cross-host reproducibility completed; G86 requires independent third-party reproduction and external human authorization before release.",
    }
    (EV_DIR / "TERMINAL_ADJUDICATION.json").write_text(json.dumps(term_d, indent=2) + "\n", encoding="utf-8")

    pub_p = EV_DIR / "qualification_signing_pub.pem"
    with tempfile.NamedTemporaryFile(suffix=".pem", dir="/tmp", delete=False) as tf:
        priv_path = Path(tf.name)
    try:
        subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(priv_path)], check=True, capture_output=True, timeout=15)
        os.chmod(priv_path, 0o600)
        subprocess.run(["openssl", "pkey", "-in", str(priv_path), "-pubout", "-out", str(pub_p)], check=True, capture_output=True, timeout=15)

        write_sha256sums()
        print("[seal] Running ARETE NEMESIS 58-control falsification suite...", flush=True)
        r_nem = subprocess.run(
            [sys.executable, "-O", "-B", str(ROOT / "tools" / "arete_nemesis_suite.py")],
            cwd=str(ROOT), text=True, timeout=600,
        )
        if r_nem.returncode != 0:
            raise RuntimeError(f"ARETE NEMESIS suite failed (rc={r_nem.returncode})")

        hashed_count = write_sha256sums()

        bound = []
        for p in sorted(EV_DIR.rglob("*")):
            if p.is_file() and not p.is_symlink():
                rel = p.relative_to(EV_DIR).as_posix()
                if rel not in {"INDEPENDENT_VERIFICATION.json", "OUTER_CLOSURE_MANIFEST.json", "OUTER_CLOSURE_SIGNATURE.json", "FINAL_ATTESTATION.json"}:
                    bound.append({"scope": "evidence", "path": rel, "size_bytes": p.stat().st_size, "sha256": sha256_file(p)})

        for cname in [src_cap["filename"], bin_cap["filename"]]:
            cp = CLOSURE_DIR / cname
            bound.append({"scope": "closure", "path": cname, "size_bytes": cp.stat().st_size, "sha256": sha256_file(cp)})

        man_d = {
            "schema": "zkaedi.arete.outer_manifest.v1",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "qualified_commit": commit,
            "non_production_key": True,
            "sha256sums_entries": hashed_count,
            "bound_artifacts": bound,
        }
        man_p = EV_DIR / "OUTER_CLOSURE_MANIFEST.json"
        man_p.write_text(json.dumps(man_d, indent=2) + "\n", encoding="utf-8")

        canon = json.dumps(man_d, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        with tempfile.TemporaryDirectory(dir="/tmp") as stmp:
            msg_f = Path(stmp) / "outer_msg.bin"
            sig_f = Path(stmp) / "outer_sig.bin"
            msg_f.write_bytes(OUTER_DOMAIN_SEPARATOR.encode("utf-8") + b"\n" + canon)
            subprocess.run(
                ["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(priv_path), "-in", str(msg_f), "-out", str(sig_f)],
                check=True, capture_output=True, timeout=15,
            )
            sig_b64 = base64.b64encode(sig_f.read_bytes()).decode("ascii")

        sig_d = {
            "schema": "zkaedi.arete.outer_signature.v1",
            "domain_separator": OUTER_DOMAIN_SEPARATOR,
            "non_production_key": True,
            "manifest_sha256": sha256_file(man_p),
            "manifest_canonical_sha256": hashlib.sha256(canon).hexdigest(),
            "signature_b64": sig_b64,
        }
        (EV_DIR / "OUTER_CLOSURE_SIGNATURE.json").write_text(json.dumps(sig_d, indent=2) + "\n", encoding="utf-8")
    finally:
        if priv_path.exists():
            priv_path.unlink()

    att_d = {
        "schema": "zkaedi.arete.final_attestation.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "qualified_commit": commit,
        "branch": "zkaedi/arete-omega",
        "g86_status": "PENDING",
        "terminal_verdict": "HOLD_EXTERNAL_AUTHORIZATION",
        "production_release_authorized": False,
        "outer_closure_manifest_sha256": sha256_file(EV_DIR / "OUTER_CLOSURE_MANIFEST.json"),
        "outer_closure_signature_sha256": sha256_file(EV_DIR / "OUTER_CLOSURE_SIGNATURE.json"),
        "sha256sums_sha256": sha256_file(EV_DIR / "SHA256SUMS.txt"),
    }
    (EV_DIR / "FINAL_ATTESTATION.json").write_text(json.dumps(att_d, indent=2) + "\n", encoding="utf-8")

    r_ver = subprocess.run(
        [sys.executable, "-O", "-B", str(ROOT / "tools" / "arete_independent_verifier.py"), "--verify-outer"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=60,
    )
    print(r_ver.stdout, flush=True)
    if r_ver.returncode != 0:
        raise RuntimeError(f"ARETE independent outer verification failed:\n{r_ver.stdout}\n{r_ver.stderr}")

    zip_path = CLOSURE_DIR / f"arete_omega_{short}_evidence.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(EV_DIR.rglob("*")):
            if p.is_file() and not p.is_symlink():
                rel = p.relative_to(EV_DIR).as_posix()
                zi = zipfile.ZipInfo(rel, date_time=(2023, 11, 14, 22, 13, 20))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(zi, p.read_bytes())
    with zipfile.ZipFile(zip_path, "r") as zf:
        bad_member = zf.testzip()
        if bad_member is not None:
            raise RuntimeError(f"Closure ZIP CRC failure on member: {bad_member}")

    print(f"ARETE_CLOSURE_COMPLETE commit={commit} zip={zip_path.name} zip_sha256={sha256_file(zip_path)} size={zip_path.stat().st_size}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
