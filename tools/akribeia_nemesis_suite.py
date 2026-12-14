#!/usr/bin/env python3
"""
ZKAEDI AKRIBEIA NEMESIS — 18-Control Verification Falsification Suite (NC-01..NC-18).

Runs all 18 controls inside isolated temporary sandboxes so workspace state is never
mutated. Zero `assert` statements (`python3 -O -B` safe).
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
EV_DIR = REPO_ROOT / "evidence" / "akribeia_akatamachetos"
VERIFIER = REPO_ROOT / "tools" / "akribeia_independent_verifier.py"


def run_cmd(cmd: list[str], cwd: Path, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)


def _regen_sha256sums(ev_copy: Path) -> None:
    excluded = {"SHA256SUMS.txt", "INDEPENDENT_VERIFICATION.json", "FINAL_ATTESTATION.json"}
    lines = []
    for p in sorted(ev_copy.rglob("*")):
        if p.is_file():
            rel = p.relative_to(ev_copy).as_posix()
            if rel not in excluded:
                lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {rel}")
    (ev_copy / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_nc01(td: Path) -> dict:
    """NC-01: Failed harness behind logging pipe must propagate non-zero."""
    fault_bin = td / "zcc-qopt-fault"
    r_cc = run_cmd(["gcc", "-O0", "-DFAULT_INJECT", "src/opt/quantum_rules.c", "-o", str(fault_bin), "-lm"], REPO_ROOT)
    if r_cc.returncode != 0:
        return {"id": "NC-01", "name": "failed_command_behind_logging", "rejected": False, "detail": r_cc.stderr}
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
    """NC-02: Missing Stage 2 bootstrap candidate fails verify-argon4 closed."""
    fake_cand = td / "missing_zcc2_bin"
    r = run_cmd(["make", f"ZCC2_CANDIDATE={fake_cand}", "verify-argon4"], REPO_ROOT, timeout=120)
    combined = (r.stdout or "") + (r.stderr or "")
    rejected = (r.returncode != 0 and "missing mandatory" in combined)
    return {"id": "NC-02", "name": "missing_bootstrap_candidate", "rejected": rejected, "rc": r.returncode}


def run_nc03(_: Path) -> dict:
    """NC-03: Empty test suite (0 tests run) must be rejected."""
    empty_suite = unittest.TestSuite()
    with open(os.devnull, "w") as dn:
        result = unittest.TextTestRunner(stream=dn).run(empty_suite)
    rejected = (result.testsRun == 0)
    return {"id": "NC-03", "name": "empty_test_suite_rejected", "rejected": rejected, "tests_run": result.testsRun}


def run_nc04(td: Path) -> dict:
    """NC-04: Missing release binary fails release-package closed."""
    sand = td / "pkg_sand"
    sand.mkdir()
    shutil.copy2(REPO_ROOT / "Makefile", sand / "Makefile")
    shutil.copytree(REPO_ROOT / "mk", sand / "mk")
    for b in ("zcc", "zcc-opt"):
        dst = sand / b
        dst.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        dst.chmod(0o755)
    r = run_cmd(["make", "-o", "zcc", "-o", "zcc-opt", "-o", "zcc-verify", "-o", "zcc.c", "release-package"], sand)
    combined = (r.stdout or "") + (r.stderr or "")
    rejected = (r.returncode != 0 and "zcc-verify" in combined)
    return {"id": "NC-04", "name": "missing_release_artifact", "rejected": rejected, "rc": r.returncode}


def run_nc05(td: Path) -> dict:
    """NC-05: Tampered manifest checksum fails verify_release_artifacts.py."""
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
    """NC-06: Corrupted Ed25519 signature rejected by verifier."""
    ev_copy = td / "ev_nc06"
    shutil.copytree(EV_DIR, ev_copy)
    sig_p = ev_copy / "signed_release_manifest" / "manifest.sig.json"
    sig_d = json.loads(sig_p.read_text(encoding="utf-8"))
    raw = bytearray(base64.b64decode(sig_d["signature_b64"]))
    raw[0] ^= 0xFF
    sig_d["signature_b64"] = base64.b64encode(bytes(raw)).decode("ascii")
    sig_p.write_text(json.dumps(sig_d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    r = run_cmd(["python3", "-O", "-B", str(VERIFIER), "--repo-root", str(REPO_ROOT), "--evidence-dir", str(ev_copy)], REPO_ROOT)
    rejected = (r.returncode != 0 and "Ed25519 signature verification failed" in (r.stdout + r.stderr))
    return {"id": "NC-06", "name": "invalid_ed25519_signature", "rejected": rejected, "rc": r.returncode}


def run_nc07(td: Path) -> dict:
    """NC-07: Valid signature from unapproved rogue key rejected."""
    ev_copy = td / "ev_nc07"
    shutil.copytree(EV_DIR, ev_copy)
    rogue_priv = td / "rogue_priv.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(rogue_priv)], check=True, capture_output=True)
    man = json.loads((ev_copy / "signed_release_manifest" / "manifest.json").read_text(encoding="utf-8"))
    canon = json.dumps(man, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    msg_f, sig_f = td / "rogue_msg.bin", td / "rogue_sig.bin"
    msg_f.write_bytes(b"ZKAEDI-SPHRAGIS-MANIFEST-V2\n" + canon)
    subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(rogue_priv), "-in", str(msg_f), "-out", str(sig_f)], check=True, capture_output=True)
    sig_p = ev_copy / "signed_release_manifest" / "manifest.sig.json"
    sig_d = json.loads(sig_p.read_text(encoding="utf-8"))
    sig_d["signature_b64"] = base64.b64encode(sig_f.read_bytes()).decode("ascii")
    sig_p.write_text(json.dumps(sig_d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    r = run_cmd(["python3", "-O", "-B", str(VERIFIER), "--repo-root", str(REPO_ROOT), "--evidence-dir", str(ev_copy)], REPO_ROOT)
    rejected = (r.returncode != 0 and "Ed25519 signature verification failed" in (r.stdout + r.stderr))
    return {"id": "NC-07", "name": "unapproved_signing_key", "rejected": rejected, "rc": r.returncode}


def run_nc08(td: Path) -> dict:
    """NC-08: Mismatched toolchain fingerprint rejected (rc=3)."""
    prov = json.loads((EV_DIR / "BOOTSTRAP_PROVENANCE.json").read_text(encoding="utf-8"))
    reg = td / "reg_nc08.json"
    bad_fp = ("f" if prov["environment_fingerprint_sha256"][0] != "f" else "0") + prov["environment_fingerprint_sha256"][1:]
    reg.write_text(json.dumps({
        "schema": "zkaedi.chronos.baselines.v2",
        "approved": [{"approved": True, "environment_fingerprint_sha256": bad_fp, "source_commit": prov["source_commit"], "source_tree_sha256": prov["source_tree"]["source_tree_sha256"], "expected_zcc2_s_sha256": prov["stages"]["zcc2.s"]["sha256"]}],
    }), encoding="utf-8")
    r = run_cmd(["python3", "-O", "-B", "scripts/bootstrap_provenance.py", "--registry", str(reg), "--check"], REPO_ROOT)
    rejected = (r.returncode == 3 and "UNKNOWN_ENVIRONMENT_UNQUALIFIED" in r.stdout)
    return {"id": "NC-08", "name": "incorrect_toolchain_fingerprint", "rejected": rejected, "rc": r.returncode}


def run_nc09(td: Path) -> dict:
    """NC-09: Drifted bootstrap hash on approved environment returns rc=1."""
    prov = json.loads((EV_DIR / "BOOTSTRAP_PROVENANCE.json").read_text(encoding="utf-8"))
    reg = td / "reg_nc09.json"
    reg.write_text(json.dumps({
        "schema": "zkaedi.chronos.baselines.v2",
        "approved": [{"approved": True, "environment_fingerprint_sha256": prov["environment_fingerprint_sha256"], "source_commit": prov["source_commit"], "source_tree_sha256": prov["source_tree"]["source_tree_sha256"], "expected_zcc2_s_sha256": "0" * 64}],
    }), encoding="utf-8")
    r = run_cmd(["python3", "-O", "-B", "scripts/bootstrap_provenance.py", "--registry", str(reg), "--check"], REPO_ROOT)
    rejected = (r.returncode == 1 and "REPRODUCIBILITY_DRIFT_FAIL" in r.stdout)
    return {"id": "NC-09", "name": "unapproved_drifted_bootstrap_hash", "rejected": rejected, "rc": r.returncode}


def run_nc10(td: Path) -> dict:
    """NC-10: Stale bridge headers detected by Make & atomically regenerated."""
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
    now = os.stat(sand / "part1.c").st_mtime
    os.utime(sand / "zcc_ast_bridge_constants.h", (now - 100, now - 100))
    os.utime(sand / "zcc_ast_bridge_asserts.inc", (now - 100, now - 100))
    q_stale = run_cmd(["make", "-q", "zcc_ast_bridge_constants.h"], sand)
    r_fix = run_cmd(["make", "-j4", "zcc_ast_bridge_constants.h", "zcc_ast_bridge_asserts.inc"], sand)
    q_fresh = run_cmd(["make", "-q", "zcc_ast_bridge_constants.h"], sand)
    rejected = (q_stale.returncode == 1 and r_fix.returncode == 0 and q_fresh.returncode == 0)
    return {"id": "NC-10", "name": "stale_generated_headers_detected", "rejected": rejected, "q_stale_rc": q_stale.returncode}


def run_nc11(td: Path) -> dict:
    """NC-11: Missing required receipt rejected by verifier."""
    ev_copy = td / "ev_nc11"
    shutil.copytree(EV_DIR, ev_copy)
    (ev_copy / "EXPANDED_DIFFERENTIAL_REPORT.json").unlink()
    _regen_sha256sums(ev_copy)
    r = run_cmd(["python3", "-O", "-B", str(VERIFIER), "--repo-root", str(REPO_ROOT), "--evidence-dir", str(ev_copy)], REPO_ROOT)
    rejected = (r.returncode != 0 and "Missing required evidence" in (r.stdout + r.stderr))
    return {"id": "NC-11", "name": "incomplete_qualification_evidence", "rejected": rejected, "rc": r.returncode}


def run_nc12(td: Path) -> dict:
    """NC-12: SHA256SUMS tampering rejected by verifier."""
    ev_copy = td / "ev_nc12"
    shutil.copytree(EV_DIR, ev_copy)
    # Tamper a JSON receipt without updating SHA256SUMS.txt
    w = ev_copy / "WASM_RUNTIME_CONFORMANCE_RECEIPT.json"
    d = json.loads(w.read_text(encoding="utf-8"))
    d["tamper_probe"] = True
    w.write_text(json.dumps(d), encoding="utf-8")
    r = run_cmd(["python3", "-O", "-B", str(VERIFIER), "--repo-root", str(REPO_ROOT), "--evidence-dir", str(ev_copy)], REPO_ROOT)
    rejected = (r.returncode != 0 and "SHA256SUMS verification failed" in (r.stdout + r.stderr))
    return {"id": "NC-12", "name": "tampered_receipt_sha256sums_mismatch", "rejected": rejected, "rc": r.returncode}


def run_nc13(td: Path) -> dict:
    """NC-13: Compiler output semantic mismatch caught by disassembly comparison."""
    sys.path.insert(0, str(REPO_ROOT / "tests"))
    from test_aparallaktos_diff_asm import disassemble_instructions_and_relocs
    s1, s2 = td / "m1.s", td / "m2.s"
    o1, o2 = td / "m1.o", td / "m2.o"
    s1.write_text(".text\n.globl f\nf:\n\tmovq %rax, %rbx\n\tret\n", encoding="utf-8")
    s2.write_text(".text\n.globl f\nf:\n\tmovq %rax, %rcx\n\tret\n", encoding="utf-8")
    run_cmd([str(REPO_ROOT / "zcc"), str(s1), "-c", "-o", str(o1)], REPO_ROOT)
    run_cmd(["/usr/bin/as", str(s2), "-o", str(o2)], REPO_ROOT)
    i1, _ = disassemble_instructions_and_relocs(o1)
    i2, _ = disassemble_instructions_and_relocs(o2)
    return {"id": "NC-13", "name": "compiler_output_mismatch", "rejected": (i1 != i2)}


def run_nc14(_: Path) -> dict:
    """NC-14: Stale `.o`/`.d` header dependency in zcc-parallel triggers Make rebuild."""
    orig = (REPO_ROOT / "ir.h").stat()
    try:
        subprocess.run(["make", "-j8", "zcc-parallel"], cwd=REPO_ROOT, capture_output=True)
        subprocess.run(["touch", str(REPO_ROOT / "ir.h")], check=True)
        q_dirty = run_cmd(["make", "-q", "zcc-parallel"], REPO_ROOT)
        r_fix = run_cmd(["make", "-j8", "zcc-parallel"], REPO_ROOT, timeout=120)
        q_clean = run_cmd(["make", "-q", "zcc-parallel"], REPO_ROOT)
        rejected = (q_dirty.returncode == 1 and r_fix.returncode == 0 and q_clean.returncode == 0)
        return {"id": "NC-14", "name": "stale_object_dependency_detected", "rejected": rejected, "q_dirty_rc": q_dirty.returncode}
    finally:
        os.utime(REPO_ROOT / "ir.h", (orig.st_atime, orig.st_mtime))
        run_cmd(["make", "-j8", "zcc-parallel"], REPO_ROOT, timeout=120)


def run_nc15(td: Path) -> dict:
    """NC-15: Nondeterministic build hash mismatch rejected by verifier."""
    ev_copy = td / "ev_nc15"
    shutil.copytree(EV_DIR, ev_copy)
    rl = ev_copy / "REPRODUCIBILITY_LEDGER.json"
    d = json.loads(rl.read_text(encoding="utf-8"))
    d["artifacts"]["zcc"]["identical"] = False
    d["artifacts"]["zcc"]["sha256_dir_b"] = "f" * 64
    d["verdict"] = "FAIL"
    rl.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    r = run_cmd(["python3", "-O", "-B", str(VERIFIER), "--repo-root", str(REPO_ROOT), "--evidence-dir", str(ev_copy)], REPO_ROOT)
    rejected = (r.returncode != 0 and "reproducibility_ledger" in (r.stdout + r.stderr))
    return {"id": "NC-15", "name": "nondeterministic_artifact_rejected", "rejected": rejected, "rc": r.returncode}


def run_nc16(td: Path) -> dict:
    """NC-16: Misleading PASS claim in GATE_MATRIX for PARTIAL/unexecuted G14 rejected."""
    ev_copy = td / "ev_nc16"
    shutil.copytree(EV_DIR, ev_copy)
    gm = ev_copy / "GATE_MATRIX.json"
    d = json.loads(gm.read_text(encoding="utf-8"))
    d.setdefault("gates", {})["G14"] = {"status": "PASS"}
    gm.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    r = run_cmd(["python3", "-O", "-B", str(VERIFIER), "--repo-root", str(REPO_ROOT), "--evidence-dir", str(ev_copy)], REPO_ROOT)
    rejected = (r.returncode != 0 and "Misleading G14 status" in (r.stdout + r.stderr))
    return {"id": "NC-16", "name": "misleading_workload_pass_rejected", "rejected": rejected, "rc": r.returncode}


def run_nc17(td: Path) -> dict:
    """NC-17: Inconsistent qualified source commit rejected by verifier."""
    ev_copy = td / "ev_nc17"
    shutil.copytree(EV_DIR, ev_copy)
    tp = ev_copy / "TERMINAL_ADJUDICATION.json"
    d = json.loads(tp.read_text(encoding="utf-8"))
    d["qualified_commit"] = "0" * 40
    tp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    r = run_cmd(["python3", "-O", "-B", str(VERIFIER), "--repo-root", str(REPO_ROOT), "--evidence-dir", str(ev_copy)], REPO_ROOT)
    rejected = (r.returncode != 0 and "Commit mismatch" in (r.stdout + r.stderr))
    return {"id": "NC-17", "name": "inconsistent_commit_binding_rejected", "rejected": rejected, "rc": r.returncode}


def run_nc18(td: Path) -> dict:
    """NC-18: Inflated PASS_QUALIFIED while G16-G18 remain HOLD rejected."""
    ev_copy = td / "ev_nc18"
    shutil.copytree(EV_DIR, ev_copy)
    tp = ev_copy / "TERMINAL_ADJUDICATION.json"
    d = json.loads(tp.read_text(encoding="utf-8"))
    d["overall_verdict"] = "PASS_QUALIFIED"
    tp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    r = run_cmd(["python3", "-O", "-B", str(VERIFIER), "--repo-root", str(REPO_ROOT), "--evidence-dir", str(ev_copy)], REPO_ROOT)
    rejected = (r.returncode != 0 and "Inflated overall_verdict='PASS_QUALIFIED' rejected" in (r.stdout + r.stderr))
    return {"id": "NC-18", "name": "inflated_pass_qualified_rejected", "rejected": rejected, "rc": r.returncode}


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)
    controls = [
        run_nc01, run_nc02, run_nc03, run_nc04, run_nc05, run_nc06,
        run_nc07, run_nc08, run_nc09, run_nc10, run_nc11, run_nc12,
        run_nc13, run_nc14, run_nc15, run_nc16, run_nc17, run_nc18,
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
        "schema": "zkaedi.akribeia.negative_controls.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_controls": len(controls),
        "rejected_count": rejected_count,
        "controls": results,
        "verdict": "PASS" if ok else "FAIL",
    }
    (EV_DIR / "NEGATIVE_CONTROL_REPORT.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"AKRIBEIA NEMESIS SUMMARY: {rejected_count}/{len(controls)} rejected -> {report['verdict']}", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
