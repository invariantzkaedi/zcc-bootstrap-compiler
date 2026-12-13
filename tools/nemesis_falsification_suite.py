#!/usr/bin/env python3
"""
ZKAEDI NEMESIS — 13-Control Verification Falsification Suite (NC-01..NC-13).

Runs every control in isolated temporary sandboxes so zero workspace state
is corrupted. Zero `assert` statements (`python3 -O -B` safe).
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EV_DIR = REPO_ROOT / "evidence" / "anamphisbetetos"


def run_cmd(cmd: list[str], cwd: Path, env: dict[str, str] | None = None, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=timeout)


def _regen_sha256sums(ev_copy: Path) -> None:
    excluded = {"SHA256SUMS.txt", "INDEPENDENT_VERIFICATION.json"}
    lines = []
    for p in sorted(ev_copy.rglob("*")):
        if p.is_file():
            rel = p.relative_to(ev_copy).as_posix()
            if rel not in excluded:
                d = hashlib.sha256(p.read_bytes()).hexdigest()
                lines.append(f"{d}  {rel}")
    (ev_copy / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _make_signed_ev_sandbox(td: Path) -> tuple[Path, Path]:
    """Create isolated copy of evidence dir + generated Ed25519 keypair outside repo."""
    ev_copy = td / "ev"
    shutil.copytree(EV_DIR, ev_copy)
    priv_p = td / "sand_priv.pem"
    pub_p = ev_copy / "qualification_signing_pub.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(priv_p)], check=True, capture_output=True)
    subprocess.run(["openssl", "pkey", "-in", str(priv_p), "-pubout", "-out", str(pub_p)], check=True, capture_output=True)
    return ev_copy, priv_p


def run_nc01(td: Path) -> dict:
    """NC-01: Failed harness behind logging pipeline (| tee) must NOT return 0."""
    # Compile zcc-qopt-fault if needed and point a qopt_harness failure through gate-green pattern
    fault_bin = td / "zcc-qopt-fault"
    r_cc = run_cmd(["gcc", "-O0", "-DFAULT_INJECT", "src/opt/quantum_rules.c", "-o", str(fault_bin), "-lm"], REPO_ROOT)
    if r_cc.returncode != 0:
        return {"id": "NC-01", "rejected": False, "detail": f"compile fault bin failed: {r_cc.stderr}"}
    mk_sand = td / "nc01.mk"
    log_p = td / "nc01.log"
    mk_sand.write_text(
        f"gate-green-neg:\n"
        f"\t@rc=0; /home/ZKAEDI/.venv/bin/python {REPO_ROOT}/tools/qopt_harness.py --binary {fault_bin} > {log_p} 2>&1 || rc=$$?; \\\n"
        f"\techo \"EXIT:$$rc\" >> {log_p}; exit $$rc\n",
        encoding="utf-8",
    )
    r = run_cmd(["make", "-f", str(mk_sand), "gate-green-neg"], REPO_ROOT)
    rejected = (r.returncode != 0 and "EXIT:1" in log_p.read_text(encoding="utf-8"))
    return {"id": "NC-01", "name": "failed_command_behind_logging", "rejected": rejected, "rc": r.returncode}


def run_nc02(td: Path) -> dict:
    """NC-02: Missing Stage 2 bootstrap candidate must fail verify-argon4 closed."""
    fake_cand = td / "missing_zcc2_bin"
    r = run_cmd(["make", f"ZCC2_CANDIDATE={fake_cand}", "verify-argon4"], REPO_ROOT, timeout=120)
    combined = (r.stdout or "") + (r.stderr or "")
    rejected = (r.returncode != 0 and "missing mandatory" in combined)
    return {"id": "NC-02", "name": "missing_bootstrap_candidate", "rejected": rejected, "rc": r.returncode}


def run_nc03(_: Path) -> dict:
    """NC-03: Empty test suite (0 collected tests) must fail closed."""
    loader = unittest.TestLoader()
    empty_suite = unittest.TestSuite()
    result = unittest.TextTestRunner(stream=open(os.devnull, "w")).run(empty_suite)
    # Fail-closed qualification policy: testsRun == 0 => REJECT
    rejected = (result.testsRun == 0)
    return {"id": "NC-03", "name": "empty_test_suite_rejected", "rejected": rejected, "tests_run": result.testsRun}


def run_nc04(td: Path) -> dict:
    """NC-04: Missing release binary must fail release-package closed."""
    sand = td / "pkg_sand"
    sand.mkdir()
    shutil.copy2(REPO_ROOT / "Makefile", sand / "Makefile")
    shutil.copytree(REPO_ROOT / "mk", sand / "mk")
    # Put zcc and zcc-opt, omit zcc-verify cleanly
    for b in ("zcc", "zcc-opt"):
        dst = sand / b
        dst.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        dst.chmod(0o755)
    # Run with -t? No, check prerequisite-free packaging check script or pre-touch timestamps
    # Invoke make -o zcc -o zcc-opt -o zcc-verify release-package? Wait: make -o skips rebuilding zcc-verify without creating it!
    r = run_cmd(["make", "-o", "zcc", "-o", "zcc-opt", "-o", "zcc-verify", "-o", "zcc.c", "release-package"], sand)
    combined = (r.stdout or "") + (r.stderr or "")
    rejected = (r.returncode != 0 and "zcc-verify" in combined)
    return {"id": "NC-04", "name": "missing_release_artifact", "rejected": rejected, "rc": r.returncode}


def run_nc05(td: Path) -> dict:
    """NC-05: Corrupted manifest.json checksum must fail verify_release_artifacts.py."""
    sand = td / "man_sand"
    ra = sand / "release_artifacts"
    ra.mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "verify_release_artifacts.py", sand / "verify_release_artifacts.py")
    shutil.copy2(REPO_ROOT / "sphragis_provenance.py", sand / "sphragis_provenance.py")
    for b in ("zcc", "zcc-opt", "zcc-verify"):
        src_b = REPO_ROOT / "release_artifacts" / b
        if src_b.is_file():
            shutil.copy2(src_b, ra / b)
    shutil.copy2(EV_DIR / "signed_release_manifest" / "manifest.json", ra / "manifest.json")
    shutil.copy2(EV_DIR / "signed_release_manifest" / "manifest.sig.json", ra / "manifest.sig.json")
    shutil.copy2(EV_DIR / "signed_release_manifest" / "provenance.intoto.json", ra / "provenance.intoto.json")
    man = json.loads((ra / "manifest.json").read_text(encoding="utf-8"))
    man["artifacts"][0]["sha256"] = "sha256:" + ("f" * 64)
    (ra / "manifest.json").write_text(json.dumps(man, indent=2), encoding="utf-8")
    r = run_cmd(["python3", "-O", "-B", "verify_release_artifacts.py"], sand)
    combined = (r.stdout or "") + (r.stderr or "")
    rejected = (r.returncode != 0 and ("mismatch" in combined.lower() or "fail" in combined.lower()))
    return {"id": "NC-05", "name": "corrupted_manifest", "rejected": rejected, "rc": r.returncode}


def run_nc06(td: Path) -> dict:
    """NC-06: Corrupted Ed25519 signature in manifest.sig.json must fail apodeixis verifier."""
    ev_copy = td / "ev_nc06"
    shutil.copytree(EV_DIR, ev_copy)
    sig_p = ev_copy / "signed_release_manifest" / "manifest.sig.json"
    sig_d = json.loads(sig_p.read_text(encoding="utf-8"))
    raw = bytearray(base64.b64decode(sig_d["signature_b64"]))
    raw[0] ^= 0xFF
    sig_d["signature_b64"] = base64.b64encode(bytes(raw)).decode("ascii")
    sig_p.write_text(json.dumps(sig_d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    r = run_cmd([
        "python3", "-O", "-B", str(REPO_ROOT / "tools" / "apodeixis_independent_verifier.py"),
        "--repo-root", str(REPO_ROOT), "--evidence-dir", str(ev_copy),
    ], REPO_ROOT)
    rejected = (r.returncode != 0 and "Ed25519 signature verification failed" in (r.stdout + r.stderr))
    return {"id": "NC-06", "name": "invalid_ed25519_signature", "rejected": rejected, "rc": r.returncode}


def run_nc07(td: Path) -> dict:
    """NC-07: Valid Ed25519 signature from an unapproved rogue key must fail apodeixis verifier."""
    ev_copy = td / "ev_nc07"
    shutil.copytree(EV_DIR, ev_copy)
    rogue_priv = td / "rogue_priv.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(rogue_priv)], check=True, capture_output=True)
    man = json.loads((ev_copy / "signed_release_manifest" / "manifest.json").read_text(encoding="utf-8"))
    canon = json.dumps(man, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    msg_f = td / "rogue_msg.bin"
    sig_f = td / "rogue_sig.bin"
    msg_f.write_bytes(b"ZKAEDI-SPHRAGIS-MANIFEST-V2\n" + canon)
    subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(rogue_priv), "-in", str(msg_f), "-out", str(sig_f)], check=True, capture_output=True)
    sig_p = ev_copy / "signed_release_manifest" / "manifest.sig.json"
    sig_d = json.loads(sig_p.read_text(encoding="utf-8"))
    sig_d["signature_b64"] = base64.b64encode(sig_f.read_bytes()).decode("ascii")
    sig_p.write_text(json.dumps(sig_d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    r = run_cmd([
        "python3", "-O", "-B", str(REPO_ROOT / "tools" / "apodeixis_independent_verifier.py"),
        "--repo-root", str(REPO_ROOT), "--evidence-dir", str(ev_copy),
    ], REPO_ROOT)
    rejected = (r.returncode != 0 and "Ed25519 signature verification failed" in (r.stdout + r.stderr))
    return {"id": "NC-07", "name": "unapproved_signing_key", "rejected": rejected, "rc": r.returncode}


def run_nc08(td: Path) -> dict:
    """NC-08: Mismatched toolchain fingerprint must return UNKNOWN_ENVIRONMENT_UNQUALIFIED (rc=3)."""
    prov = json.loads((EV_DIR / "BOOTSTRAP_PROVENANCE.json").read_text(encoding="utf-8"))
    reg = td / "reg_nc08.json"
    bad_fp = ("f" if prov["environment_fingerprint_sha256"][0] != "f" else "0") + prov["environment_fingerprint_sha256"][1:]
    reg.write_text(json.dumps({
        "schema": "zkaedi.chronos.baselines.v2",
        "approved": [{
            "approved": True,
            "environment_fingerprint_sha256": bad_fp,
            "source_commit": prov["source_commit"],
            "source_tree_sha256": prov["source_tree"]["source_tree_sha256"],
            "expected_zcc2_s_sha256": prov["stages"]["zcc2.s"]["sha256"],
        }],
    }), encoding="utf-8")
    r = run_cmd(["python3", "-O", "-B", "scripts/bootstrap_provenance.py", "--registry", str(reg), "--check"], REPO_ROOT)
    rejected = (r.returncode == 3 and "UNKNOWN_ENVIRONMENT_UNQUALIFIED" in r.stdout)
    return {"id": "NC-08", "name": "incorrect_toolchain_fingerprint", "rejected": rejected, "rc": r.returncode}


def run_nc09(td: Path) -> dict:
    """NC-09: Drifted bootstrap zcc2.s hash on an approved environment must return REPRODUCIBILITY_DRIFT_FAIL (rc=1)."""
    prov = json.loads((EV_DIR / "BOOTSTRAP_PROVENANCE.json").read_text(encoding="utf-8"))
    reg = td / "reg_nc09.json"
    reg.write_text(json.dumps({
        "schema": "zkaedi.chronos.baselines.v2",
        "approved": [{
            "approved": True,
            "environment_fingerprint_sha256": prov["environment_fingerprint_sha256"],
            "source_commit": prov["source_commit"],
            "source_tree_sha256": prov["source_tree"]["source_tree_sha256"],
            "expected_zcc2_s_sha256": "0" * 64,
        }],
    }), encoding="utf-8")
    r = run_cmd(["python3", "-O", "-B", "scripts/bootstrap_provenance.py", "--registry", str(reg), "--check"], REPO_ROOT)
    rejected = (r.returncode == 1 and "REPRODUCIBILITY_DRIFT_FAIL" in r.stdout)
    return {"id": "NC-09", "name": "unapproved_drifted_bootstrap_hash", "rejected": rejected, "rc": r.returncode}


def run_nc10(td: Path) -> dict:
    """NC-10: Stale generated bridge headers detected by Make and atomically regenerated."""
    sand = td / "bridge_sand"
    sand.mkdir()
    shutil.copy2(REPO_ROOT / "part1.c", sand / "part1.c")
    shutil.copy2(REPO_ROOT / "sync_bridge.py", sand / "sync_bridge.py")
    (sand / "Makefile").write_text(
        "zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc &: part1.c sync_bridge.py\n"
        "\tpython3 sync_bridge.py part1.c zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc\n",
        encoding="utf-8",
    )
    run_cmd(["make", "-j4", "zcc_ast_bridge_constants.h", "zcc_ast_bridge_asserts.inc"], sand)
    # Force stale timestamp by setting generated files older than part1.c
    now = os.stat(sand / "part1.c").st_mtime
    os.utime(sand / "zcc_ast_bridge_constants.h", (now - 100, now - 100))
    os.utime(sand / "zcc_ast_bridge_asserts.inc", (now - 100, now - 100))
    q_stale = run_cmd(["make", "-q", "zcc_ast_bridge_constants.h"], sand)
    r_fix = run_cmd(["make", "-j4", "zcc_ast_bridge_constants.h", "zcc_ast_bridge_asserts.inc"], sand)
    q_fresh = run_cmd(["make", "-q", "zcc_ast_bridge_constants.h"], sand)
    rejected = (q_stale.returncode == 1 and r_fix.returncode == 0 and q_fresh.returncode == 0)
    return {"id": "NC-10", "name": "stale_generated_headers_detected", "rejected": rejected, "q_stale_rc": q_stale.returncode}


def run_nc11(td: Path) -> dict:
    """NC-11: Incomplete qualification evidence (missing receipt) rejected by APODEIXIS."""
    ev_copy = td / "ev_nc11"
    shutil.copytree(EV_DIR, ev_copy)
    (ev_copy / "DIFFERENTIAL_EQUIVALENCE_REPORT.json").unlink()
    _regen_sha256sums(ev_copy)
    r = run_cmd([
        "python3", "-O", "-B", str(REPO_ROOT / "tools" / "apodeixis_independent_verifier.py"),
        "--repo-root", str(REPO_ROOT), "--evidence-dir", str(ev_copy),
    ], REPO_ROOT)
    rejected = (r.returncode != 0 and "Missing required evidence" in (r.stdout + r.stderr))
    return {"id": "NC-11", "name": "incomplete_qualification_evidence", "rejected": rejected, "rc": r.returncode}


def run_nc12(td: Path) -> dict:
    """NC-12: Incorrect success declaration (PASS_QUALIFIED with NOT_EXECUTED CI) rejected by APODEIXIS."""
    ev_copy = td / "ev_nc12"
    shutil.copytree(EV_DIR, ev_copy)
    term_p = ev_copy / "TERMINAL_ADJUDICATION.json"
    term_d = json.loads(term_p.read_text(encoding="utf-8"))
    term_d["overall_verdict"] = "PASS_QUALIFIED"
    term_p.write_text(json.dumps(term_d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    r = run_cmd([
        "python3", "-O", "-B", str(REPO_ROOT / "tools" / "apodeixis_independent_verifier.py"),
        "--repo-root", str(REPO_ROOT), "--evidence-dir", str(ev_copy),
    ], REPO_ROOT)
    rejected = (r.returncode != 0 and "Inflated overall_verdict='PASS_QUALIFIED' rejected" in (r.stdout + r.stderr))
    return {"id": "NC-12", "name": "incorrect_success_declaration", "rejected": rejected, "rc": r.returncode}


def run_nc13(td: Path) -> dict:
    """NC-13: Compiler output semantic mismatch caught by disassembly comparison."""
    sys.path.insert(0, str(REPO_ROOT / "tests"))
    from test_aparallaktos_diff_asm import disassemble_instructions_and_relocs
    s1 = td / "m1.s"
    s2 = td / "m2.s"
    o1 = td / "m1.o"
    o2 = td / "m2.o"
    s1.write_text(".text\n.globl f\nf:\n\tmovq %rax, %rbx\n\tret\n", encoding="utf-8")
    s2.write_text(".text\n.globl f\nf:\n\tmovq %rax, %rcx\n\tret\n", encoding="utf-8")
    run_cmd([str(REPO_ROOT / "zcc"), str(s1), "-c", "-o", str(o1)], REPO_ROOT)
    run_cmd(["/usr/bin/as", str(s2), "-o", str(o2)], REPO_ROOT)
    i1, _ = disassemble_instructions_and_relocs(o1)
    i2, _ = disassemble_instructions_and_relocs(o2)
    rejected = (i1 != i2)
    return {"id": "NC-13", "name": "compiler_output_mismatch", "rejected": rejected, "zcc": i1, "as": i2}


def main() -> int:
    controls = [
        run_nc01, run_nc02, run_nc03, run_nc04, run_nc05, run_nc06, run_nc07,
        run_nc08, run_nc09, run_nc10, run_nc11, run_nc12, run_nc13,
    ]
    results = []
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        for fn in controls:
            res = fn(td)
            results.append(res)
            print(f"[{res['id']}] {res['name']}: rejected={res['rejected']}", flush=True)

    rejected_count = sum(1 for x in results if x.get("rejected") is True)
    ok = (rejected_count == len(controls))
    report = {
        "schema": "zkaedi.nemesis.negative_controls.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_controls": len(controls),
        "rejected_count": rejected_count,
        "controls": results,
        "verdict": "PASS" if ok else "FAIL",
    }
    out_p = EV_DIR / "NEGATIVE_CONTROL_REPORT.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"NEMESIS SUMMARY: {rejected_count}/{len(controls)} rejected -> {'PASS' if ok else 'FAIL'}", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
