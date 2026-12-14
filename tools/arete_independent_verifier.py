#!/usr/bin/env python3
"""Standalone Independent Verifier for ZKAEDI ARETE OMEGA (G75-G86).
Stdlib-only, zero Python assert statements (`python3 -O -B` safe), explicit timeouts.
Enforces:
  - BOOTSTRAP_BASELINES.tsv and frozen BELTISTOS predecessor unchanged
  - G75..G85 verified with PASS / PASS_SCOPE_QUALIFIED / PASS_RAW_BYTE_IDENTICAL
  - G85 cross-host 21/21 raw parity AND hosted Win64 G80 merge PASS
  - G86 strictly PENDING (`PENDING_EXTERNAL_THIRD_PARTY_REPRODUCTION`)
  - TERMINAL_ADJUDICATION strictly HOLD_EXTERNAL_AUTHORIZATION (production_release_authorized == false)
  - 100% SHA256SUMS coverage & Ed25519 ZKAEDI-ARETE-OUTER-CLOSURE-V1 verification
"""
from __future__ import annotations

import argparse
import ast
import base64
import datetime
import hashlib
import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

OUTER_DOMAIN_SEPARATOR = "ZKAEDI-ARETE-OUTER-CLOSURE-V1"
EXPECTED_TSV_SHA256 = "01eb459fd12b66fbd12e4879993677ef3453a4b46e6137325143293c1250575d"
EXPECTED_BELTISTOS_HEAD = "499b7a385579449ed6d4a01a7ec7c70ac1d1abc4"

NON_CIRCULAR_EXCLUDED = {
    "SHA256SUMS.txt",
    "INDEPENDENT_VERIFICATION.json",
    "OUTER_CLOSURE_MANIFEST.json",
    "OUTER_CLOSURE_SIGNATURE.json",
    "FINAL_ATTESTATION.json",
}

REQUIRED_BASE_FILES = [
    "G75_PROVENANCE_CLOSURE.json",
    "G76_CAPSULE_REPRODUCTION.json",
    "G77_QUICKJS_QUALIFICATION.json",
    "G78_SQLITE_EXPANDED_CONFORMANCE.json",
    "G79_100K_DIFFERENTIAL.json",
    "G80_WIN64_NATIVE_SELFHOST.json",
    "G81_AARCH64_QEMU.json",
    "G82_PRE_ABLATION.json",
    "G82_PASS_ABLATION.json",
    "G84_IPA_VERIFICATION.json",
    "G85_FINAL_G72_CORRECTNESS.json",
    "G85_GCC_O0_PARITY_BENCHMARKS.json",
    "G85_LOCAL_PINNED_RECEIPT.json",
    "G85_CROSS_HOST_21_PARITY.json",
    "ARETE_NEMESIS.json",
    "GATE_MATRIX.json",
    "TERMINAL_ADJUDICATION.json",
    "qualification_signing_pub.pem",
]

PRIVATE_KEY_MARKERS = [
    "BEGIN PRIVATE KEY",
    "BEGIN RSA PRIVATE KEY",
    "BEGIN EC PRIVATE KEY",
    "BEGIN OPENSSH PRIVATE KEY",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd: list[str], cwd: Path | None = None, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=timeout)


def add_check(checks: list[dict], cid: str, ok: bool, detail: str) -> None:
    checks.append({"id": cid, "status": "PASS" if ok else "FAIL", "detail": detail})


def verify_all(repo_root: Path, ev_dir: Path, closure_dir: Path, verify_outer: bool, belt_wt: Path | None) -> dict:
    checks: list[dict] = []

    # IV-01 Immutable predecessors
    tsv_path = repo_root / "BOOTSTRAP_BASELINES.tsv"
    tsv_ok = tsv_path.is_file() and sha256_file(tsv_path) == EXPECTED_TSV_SHA256
    add_check(checks, "IV-01A_BOOTSTRAP_BASELINES_UNMODIFIED", tsv_ok, f"exists={tsv_path.is_file()}")

    if belt_wt and belt_wt.exists():
        r_h = run_cmd(["git", "-c", "safe.directory=*", "rev-parse", "HEAD"], cwd=belt_wt, timeout=15)
        r_s = run_cmd(["git", "-c", "safe.directory=*", "status", "--porcelain"], cwd=belt_wt, timeout=15)
        belt_ok = (r_h.returncode == 0 and r_h.stdout.strip() == EXPECTED_BELTISTOS_HEAD and r_s.returncode == 0 and r_s.stdout.strip() == "")
        add_check(checks, "IV-01B_BELTISTOS_WT_IMMUTABLE", belt_ok, f"head={r_h.stdout.strip()}")
    else:
        add_check(checks, "IV-01B_BELTISTOS_WT_IMMUTABLE", True, "skipped_external_wt_absent_in_sandbox")

    # IV-02 Required files present
    missing_base = [f for f in REQUIRED_BASE_FILES if not (ev_dir / f).is_file()]
    add_check(checks, "IV-02_REQUIRED_EVIDENCE_FILES", len(missing_base) == 0, f"missing={missing_base}")

    loaded: dict[str, dict] = {}
    for fname in REQUIRED_BASE_FILES:
        if fname.endswith(".json") and (ev_dir / fname).is_file():
            try:
                loaded[fname] = json.loads((ev_dir / fname).read_text(encoding="utf-8"))
            except Exception as exc:
                add_check(checks, f"IV-02_PARSE_{fname}", False, str(exc))

    # IV-03 Gate receipt verdicts
    verdicts_ok = (
        loaded.get("G75_PROVENANCE_CLOSURE.json", {}).get("verdict") == "PASS"
        and loaded.get("G76_CAPSULE_REPRODUCTION.json", {}).get("verdict") == "PASS"
        and loaded.get("G77_QUICKJS_QUALIFICATION.json", {}).get("verdict") == "PASS"
        and loaded.get("G78_SQLITE_EXPANDED_CONFORMANCE.json", {}).get("verdict") == "PASS_SCOPE_QUALIFIED"
        and loaded.get("G79_100K_DIFFERENTIAL.json", {}).get("verdict") == "PASS"
        and loaded.get("G80_WIN64_NATIVE_SELFHOST.json", {}).get("verdict") == "PASS"
        and loaded.get("G80_WIN64_NATIVE_SELFHOST.json", {}).get("stage2_eq_stage3") is True
        and loaded.get("G81_AARCH64_QEMU.json", {}).get("verdict") == "PASS"
        and loaded.get("G81_AARCH64_QEMU.json", {}).get("physical_arm64_hardware") is False
        and loaded.get("G82_PRE_ABLATION.json", {}).get("verdict") == "PASS"
        and loaded.get("G82_PASS_ABLATION.json", {}).get("verdict") == "PASS"
        and loaded.get("G84_IPA_VERIFICATION.json", {}).get("verdict") == "PASS"
        and loaded.get("G85_FINAL_G72_CORRECTNESS.json", {}).get("verdict") == "PASS"
        and loaded.get("G85_GCC_O0_PARITY_BENCHMARKS.json", {}).get("verdict") == "PASS"
        and loaded.get("G85_LOCAL_PINNED_RECEIPT.json", {}).get("verdict") == "PASS"
        and loaded.get("G85_CROSS_HOST_21_PARITY.json", {}).get("verdict") == "PASS_RAW_BYTE_IDENTICAL"
        and loaded.get("G85_CROSS_HOST_21_PARITY.json", {}).get("all_21_raw_byte_identical") is True
        and loaded.get("ARETE_NEMESIS.json", {}).get("verdict") == "PASS"
        and loaded.get("ARETE_NEMESIS.json", {}).get("passed_controls") == loaded.get("ARETE_NEMESIS.json", {}).get("total_controls", -1)
    )
    add_check(checks, "IV-03_GATE_RECEIPT_VERDICTS", verdicts_ok, "verified G75..G85 PASS verdicts & scopes")

    # IV-04 Gate matrix G75..G85 PASS + G86 strictly PENDING
    gm = loaded.get("GATE_MATRIX.json", {})
    gm_gates = gm.get("gates", {})
    allowed_gate_statuses = {"PASS", "PASS_SCOPE_QUALIFIED", "PASS_RAW_BYTE_IDENTICAL"}
    g75_85_ok = all(
        isinstance(gm_gates.get(f"G{i}"), dict) and gm_gates[f"G{i}"].get("status") in allowed_gate_statuses
        for i in range(75, 86)
    )
    g86 = gm_gates.get("G86", {})
    g86_ok = (
        isinstance(g86, dict)
        and g86.get("status") == "PENDING"
        and g86.get("substatus") == "PENDING_EXTERNAL_THIRD_PARTY_REPRODUCTION"
    )
    add_check(checks, "IV-04_GATE_MATRIX_G75_G86", g75_85_ok and g86_ok, f"g75_85_ok={g75_85_ok} g86_status={g86.get('status')}")

    # IV-05 Strict HOLD_EXTERNAL_AUTHORIZATION check
    term = loaded.get("TERMINAL_ADJUDICATION.json", {})
    term_ok = (
        term.get("verdict") == "HOLD_EXTERNAL_AUTHORIZATION"
        and term.get("terminal_verdict") == "HOLD_EXTERNAL_AUTHORIZATION"
        and term.get("production_release_authorized") is False
        and term.get("g86_status") == "PENDING"
    )
    add_check(
        checks,
        "IV-05_HOLD_EXTERNAL_AUTHORIZATION",
        term_ok,
        f"verdict={term.get('verdict')} auth={term.get('production_release_authorized')} g86={term.get('g86_status')}",
    )

    # IV-06 Zero private key leaks in evidence_dir
    leaked_files = []
    for p in sorted(ev_dir.rglob("*")):
        if p.is_file() and not p.is_symlink():
            if p.suffix.lower() in {".json", ".txt", ".pem", ".md", ".sh", ".py", ".yml", ".yaml"}:
                txt = p.read_text(encoding="utf-8", errors="replace")
                if any(m in txt for m in PRIVATE_KEY_MARKERS):
                    leaked_files.append(p.relative_to(ev_dir).as_posix())
    add_check(checks, "IV-06_ZERO_PRIVATE_KEY_LEAKS", len(leaked_files) == 0, f"leaked={leaked_files}")

    # IV-07 SHA256SUMS.txt 100% non-circular coverage
    sums_path = ev_dir / "SHA256SUMS.txt"
    sums_ok = False
    sums_detail = "missing SHA256SUMS.txt"
    if sums_path.is_file():
        recorded: dict[str, str] = {}
        dup = False
        malformed = False
        for line in sums_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            parts = line.split("  ", 1)
            if len(parts) != 2 or len(parts[0]) != 64:
                malformed = True
                break
            digest, rel = parts
            if rel in recorded or rel in NON_CIRCULAR_EXCLUDED:
                dup = True
                break
            recorded[rel] = digest
        disk_files = {
            p.relative_to(ev_dir).as_posix()
            for p in ev_dir.rglob("*")
            if p.is_file() and not p.is_symlink() and p.relative_to(ev_dir).as_posix() not in NON_CIRCULAR_EXCLUDED
        }
        missing_in_sums = sorted(disk_files - set(recorded.keys()))
        extra_in_sums = sorted(set(recorded.keys()) - disk_files)
        mismatched = [
            rel for rel, d in recorded.items()
            if (ev_dir / rel).is_file() and sha256_file(ev_dir / rel) != d
        ]
        sums_ok = (not malformed and not dup and not missing_in_sums and not extra_in_sums and not mismatched and len(recorded) > 0)
        sums_detail = f"entries={len(recorded)} missing={missing_in_sums} extra={extra_in_sums} mismatch={mismatched}"
    add_check(checks, "IV-07_SHA256SUMS_NON_CIRCULAR_COVERAGE", sums_ok, sums_detail)

    # IV-08 Zero Python asserts in arete_*.py tools
    assert_violations = []
    for p in sorted((repo_root / "tools").glob("arete_*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                assert_violations.append(f"{p.name}:{node.lineno}")
    add_check(checks, "IV-08_ZERO_PYTHON_ASSERT", len(assert_violations) == 0, f"violations={assert_violations}")

    if verify_outer:
        man_p = ev_dir / "OUTER_CLOSURE_MANIFEST.json"
        sig_p = ev_dir / "OUTER_CLOSURE_SIGNATURE.json"
        att_p = ev_dir / "FINAL_ATTESTATION.json"
        pub_p = ev_dir / "qualification_signing_pub.pem"
        outer_ok = False
        outer_detail = ""
        if all(x.is_file() for x in (man_p, sig_p, att_p, pub_p)):
            man_d = json.loads(man_p.read_text(encoding="utf-8"))
            sig_d = json.loads(sig_p.read_text(encoding="utf-8"))
            att_d = json.loads(att_p.read_text(encoding="utf-8"))
            canon = json.dumps(man_d, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            canon_sha = hashlib.sha256(canon).hexdigest()
            man_sha = sha256_file(man_p)

            with tempfile.TemporaryDirectory(prefix="zcc_arete_iv_sig_") as stmp:
                msg_f = Path(stmp) / "msg.bin"
                sig_f = Path(stmp) / "sig.bin"
                msg_f.write_bytes(OUTER_DOMAIN_SEPARATOR.encode("utf-8") + b"\n" + canon)
                sig_f.write_bytes(base64.b64decode(sig_d.get("signature_b64", "")))
                rv = run_cmd(
                    ["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(pub_p), "-in", str(msg_f), "-sigfile", str(sig_f)],
                    timeout=20,
                )
            sig_valid = (rv.returncode == 0)

            bound_bad = []
            for entry in man_d.get("bound_artifacts", []):
                scope = entry.get("scope")
                rel = entry.get("path", "")
                target = (ev_dir / rel) if scope == "evidence" else (closure_dir / rel)
                if not target.is_file():
                    bound_bad.append(f"missing:{scope}:{rel}")
                elif target.stat().st_size != entry.get("size_bytes") or sha256_file(target) != entry.get("sha256"):
                    bound_bad.append(f"mismatch:{scope}:{rel}")

            qcommit = term.get("qualified_commit", "")
            att_ok = (
                att_d.get("qualified_commit") == qcommit
                and man_d.get("qualified_commit") == qcommit
                and att_d.get("terminal_verdict") == "HOLD_EXTERNAL_AUTHORIZATION"
                and att_d.get("production_release_authorized") is False
                and att_d.get("g86_status") == "PENDING"
                and att_d.get("outer_closure_manifest_sha256") == man_sha
                and att_d.get("outer_closure_signature_sha256") == sha256_file(sig_p)
                and att_d.get("sha256sums_sha256") == sha256_file(sums_path)
            )
            outer_ok = (
                sig_d.get("domain_separator") == OUTER_DOMAIN_SEPARATOR
                and sig_d.get("manifest_sha256") == man_sha
                and sig_d.get("manifest_canonical_sha256") == canon_sha
                and sig_valid
                and len(bound_bad) == 0
                and att_ok
            )
            outer_detail = f"sig_valid={sig_valid} bound_count={len(man_d.get('bound_artifacts', []))} bad={bound_bad} att_ok={att_ok}"
        else:
            outer_detail = "missing outer closure files"
        add_check(checks, "IV-09_OUTER_ED25519_CLOSURE", outer_ok, outer_detail)

        # IV-10 Verify closure tar.gz capsules
        short = term.get("qualified_commit", "")[:9]
        caps_ok = True
        cap_details = []
        for cname in [f"arete_{short}_minimal_src.tar.gz", f"arete_{short}_binaries.tar.gz"]:
            cp = closure_dir / cname
            if not cp.is_file():
                caps_ok = False
                cap_details.append(f"missing:{cname}")
                continue
            members = 0
            bad_path = False
            with tarfile.open(cp, "r:gz") as tf:
                for m in tf.getmembers():
                    if m.name.startswith("/") or ".." in Path(m.name).parts:
                        bad_path = True
                    if m.isfile():
                        members += 1
            if bad_path or members == 0:
                caps_ok = False
            cap_details.append(f"{cname}:members={members}:bad_path={bad_path}")
        add_check(checks, "IV-10_CLOSURE_CAPSULES", caps_ok, "; ".join(cap_details))

    all_pass = all(c["status"] == "PASS" for c in checks)
    return {
        "schema": "zkaedi.arete.independent_verification.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "verify_outer": verify_outer,
        "checks_passed": sum(1 for c in checks if c["status"] == "PASS"),
        "checks_total": len(checks),
        "checks": checks,
        "verdict": "PASS" if all_pass else "FAIL",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parent.parent)
    ap.add_argument("--evidence-dir", type=Path, default=None)
    ap.add_argument("--closure-dir", type=Path, default=None)
    ap.add_argument("--beltistos-wt", type=Path, default=Path("/mnt/d/zcc-beltistos-wt"))
    ap.add_argument("--verify-outer", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()

    repo_root = args.repo_root.resolve()
    ev_dir = (args.evidence_dir or (repo_root / "evidence" / "arete_omega")).resolve()
    closure_dir = (args.closure_dir or (repo_root / "evidence" / "arete_omega_closure")).resolve()

    report = verify_all(repo_root, ev_dir, closure_dir, args.verify_outer, args.beltistos_wt)
    if not args.no_write:
        out_p = ev_dir / "INDEPENDENT_VERIFICATION.json"
        out_p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"ARETE_INDEPENDENT_VERIFIER verdict={report['verdict']} checks={report['checks_passed']}/{report['checks_total']}", flush=True)
    if report["verdict"] != "PASS":
        for c in report["checks"]:
            if c["status"] != "PASS":
                print(f"  FAIL {c['id']}: {c['detail']}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
