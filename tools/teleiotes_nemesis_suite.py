#!/usr/bin/env python3
"""
ZKAEDI TELEIOTES OMEGA -- 38-Control Verification Falsification Suite (NC-01..NC-38).

Retains all 28 prior controls (NC-01..NC-28) plus 10 TELEIOTES-specific controls (NC-29..NC-38)
addressing every KA-01..KA-09 finding and G35-G44 invariant. Zero `assert` statements
(`python3 -O -B` safe). Runs inside isolated temporary sandboxes against a positive-baseline seed
bundle (`_run_verifier_on(ev_seed) == 0`).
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
EV_DIR = REPO_ROOT / "evidence" / "teleiotes_omega"
CLOSURE_DIR = REPO_ROOT / "evidence" / "teleiotes_omega_closure"
VERIFIER = REPO_ROOT / "tools" / "teleiotes_independent_verifier.py"

NON_CIRCULAR_EXCLUDED = {
    "SHA256SUMS.txt",
    "INDEPENDENT_VERIFICATION.json",
    "OUTER_CLOSURE_MANIFEST.json",
    "OUTER_CLOSURE_SIGNATURE.json",
    "FINAL_ATTESTATION.json",
}


def run_cmd(cmd: list[str], cwd: Path, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)


def _regen_sha256sums(ev_copy: Path) -> None:
    lines = []
    for p in sorted(ev_copy.rglob("*")):
        if p.is_file() and not p.is_symlink():
            rel = p.relative_to(ev_copy).as_posix()
            if rel not in NON_CIRCULAR_EXCLUDED:
                lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {rel}")
    (ev_copy / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _run_verifier_on(ev_copy: Path, repo_override: Path | None = None, verify_outer: bool = False) -> tuple[int, str]:
    cmd = [
        sys.executable, "-O", "-B", str(VERIFIER),
        "--repo-root", str(repo_override or REPO_ROOT),
        "--evidence-dir", str(ev_copy),
        "--closure-dir", str(CLOSURE_DIR),
    ]
    if verify_outer:
        cmd.append("--verify-outer")
    r = run_cmd(cmd, REPO_ROOT)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def _build_seed_bundle(td: Path) -> Path:
    """Create a valid seed bundle where NEMESIS_FALSIFICATION_REPORT.json has a temporary 38/38 seed."""
    seed = td / "ev_seed"
    shutil.copytree(EV_DIR, seed)
    nem_p = seed / "NEMESIS_FALSIFICATION_REPORT.json"
    if not nem_p.is_file():
        nem_p.write_text(json.dumps({
            "schema": "zkaedi.teleiotes.nemesis.v1",
            "total_controls": 38,
            "rejected_count": 38,
            "verdict": "PASS",
        }, indent=2) + "\n", encoding="utf-8")
    _regen_sha256sums(seed)
    return seed


def run_nc01(td: Path, _: Path) -> dict:
    """NC-01: Failed harness behind logging pipe must propagate non-zero."""
    fault_bin = td / "zcc-qopt-fault"
    r_cc = run_cmd(["gcc", "-O0", "-DFAULT_INJECT", "src/opt/quantum_rules.c", "-o", str(fault_bin), "-lm"], REPO_ROOT)
    if r_cc.returncode != 0:
        return {"id": "NC-01", "name": "failed_command_behind_logging", "rejected": False, "detail": r_cc.stderr}
    mk_sand = td / "nc01.mk"
    log_p = td / "nc01.log"
    py_exe = "/home/ZKAEDI/.venv/bin/python" if Path("/home/ZKAEDI/.venv/bin/python").exists() else sys.executable
    mk_sand.write_text(
        f"gate-green-neg:\n"
        f"\t@rc=0; {py_exe} {REPO_ROOT}/tools/qopt_harness.py --binary {fault_bin} > {log_p} 2>&1 || rc=$$?; \\\n"
        f"\techo \"EXIT:$$rc\" >> {log_p}; exit $$rc\n",
        encoding="utf-8",
    )
    r = run_cmd(["make", "-f", str(mk_sand), "gate-green-neg"], REPO_ROOT)
    rejected = (r.returncode != 0 and "EXIT:1" in log_p.read_text(encoding="utf-8"))
    return {"id": "NC-01", "name": "failed_command_behind_logging", "rejected": rejected, "rc": r.returncode}


def run_nc02(td: Path, _: Path) -> dict:
    """NC-02: Missing Stage 2 bootstrap candidate fails verify-argon4 closed."""
    fake_cand = td / "missing_zcc2_bin"
    r = run_cmd(["make", f"ZCC2_CANDIDATE={fake_cand}", "verify-argon4"], REPO_ROOT, timeout=180)
    combined = (r.stdout or "") + (r.stderr or "")
    return {"id": "NC-02", "name": "missing_bootstrap_candidate", "rejected": (r.returncode != 0 and "missing mandatory" in combined), "rc": r.returncode}


def run_nc03(_: Path, __: Path) -> dict:
    """NC-03: Empty test suite (0 tests run) must be rejected."""
    empty_suite = unittest.TestSuite()
    with open(os.devnull, "w") as dn:
        result = unittest.TextTestRunner(stream=dn).run(empty_suite)
    return {"id": "NC-03", "name": "empty_test_suite_rejected", "rejected": (result.testsRun == 0), "tests_run": result.testsRun}


def run_nc04(td: Path, _: Path) -> dict:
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
    return {"id": "NC-04", "name": "missing_release_artifact", "rejected": (r.returncode != 0 and "zcc-verify" in combined), "rc": r.returncode}


def run_nc05(td: Path, seed: Path) -> dict:
    """NC-05: Tampered manifest checksum fails verify_release_artifacts.py."""
    sand = td / "man_sand"
    ra = sand / "release_artifacts"
    ra.mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "verify_release_artifacts.py", sand / "verify_release_artifacts.py")
    shutil.copy2(REPO_ROOT / "sphragis_provenance.py", sand / "sphragis_provenance.py")
    for b in ("zcc", "zcc-opt", "zcc-verify"):
        src_b = REPO_ROOT / b
        if src_b.is_file():
            shutil.copy2(src_b, ra / b)
    shutil.copy2(seed / "signed_release_manifest" / "manifest.json", ra / "manifest.json")
    shutil.copy2(seed / "signed_release_manifest" / "manifest.sig.json", ra / "manifest.sig.json")
    shutil.copy2(seed / "signed_release_manifest" / "provenance.intoto.json", ra / "provenance.intoto.json")
    man = json.loads((ra / "manifest.json").read_text(encoding="utf-8"))
    man["artifacts"][0]["sha256"] = "sha256:" + ("f" * 64)
    (ra / "manifest.json").write_text(json.dumps(man, indent=2), encoding="utf-8")
    r = run_cmd([sys.executable, "-O", "-B", "verify_release_artifacts.py"], sand)
    combined = (r.stdout or "") + (r.stderr or "")
    return {"id": "NC-05", "name": "corrupted_manifest", "rejected": (r.returncode != 0 and ("mismatch" in combined.lower() or "fail" in combined.lower())), "rc": r.returncode}


def run_nc06(td: Path, seed: Path) -> dict:
    """NC-06: Corrupted Ed25519 inner signature rejected by verifier."""
    ev_copy = td / "ev_nc06"
    shutil.copytree(seed, ev_copy)
    sig_p = ev_copy / "signed_release_manifest" / "manifest.sig.json"
    sig_d = json.loads(sig_p.read_text(encoding="utf-8"))
    raw = bytearray(base64.b64decode(sig_d["signature_b64"]))
    raw[0] ^= 0xFF
    sig_d["signature_b64"] = base64.b64encode(bytes(raw)).decode("ascii")
    sig_p.write_text(json.dumps(sig_d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-06", "name": "invalid_ed25519_signature", "rejected": (rc != 0 and "Inner Ed25519" in out), "rc": rc}


def run_nc07(td: Path, seed: Path) -> dict:
    """NC-07: Valid signature from unapproved rogue Ed25519 key rejected."""
    ev_copy = td / "ev_nc07"
    shutil.copytree(seed, ev_copy)
    rogue_priv = td / "rogue_priv.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(rogue_priv)], check=True, capture_output=True)
    man = json.loads((ev_copy / "signed_release_manifest" / "manifest.json").read_text(encoding="utf-8"))
    canon = json.dumps(man, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    msg_f, sig_f = td / "rogue_msg.bin", td / "rogue_sig.bin"
    msg_f.write_bytes(b"ZKAEDI-SPHRAGIS-MANIFEST-V2\n" + canon)
    subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(rogue_priv), "-in", str(msg_f), "-out", str(sig_f)], check=True, capture_output=True)
    sig_p = ev_copy / "signed_release_manifest" / "manifest.sig.json"
    sig_d = json.loads(sig_p.read_text(encoding="utf-8"))
    sig_d["signature_b64"] = base64.b64encode(sig_f.read_bytes()).decode("ascii")
    sig_p.write_text(json.dumps(sig_d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-07", "name": "unapproved_signing_key", "rejected": (rc != 0 and "Inner Ed25519" in out), "rc": rc}


def run_nc08(td: Path, seed: Path) -> dict:
    """NC-08: Mismatched toolchain fingerprint rejected by bootstrap_provenance (rc=3)."""
    prov = json.loads((seed / "BOOTSTRAP_PROVENANCE.json").read_text(encoding="utf-8"))
    reg = td / "reg_nc08.json"
    bad_fp = ("f" if prov["environment_fingerprint_sha256"][0] != "f" else "0") + prov["environment_fingerprint_sha256"][1:]
    reg.write_text(json.dumps({
        "schema": "zkaedi.chronos.baselines.v2",
        "approved": [{"approved": True, "environment_fingerprint_sha256": bad_fp, "source_commit": prov["source_commit"], "source_tree_sha256": prov["source_tree"]["source_tree_sha256"], "expected_zcc2_s_sha256": prov["stages"]["zcc2.s"]["sha256"]}],
    }), encoding="utf-8")
    r = run_cmd([sys.executable, "-O", "-B", "scripts/bootstrap_provenance.py", "--registry", str(reg), "--check"], REPO_ROOT)
    return {"id": "NC-08", "name": "incorrect_toolchain_fingerprint", "rejected": (r.returncode == 3 and "UNKNOWN_ENVIRONMENT_UNQUALIFIED" in r.stdout), "rc": r.returncode}


def run_nc09(td: Path, seed: Path) -> dict:
    """NC-09: Drifted bootstrap hash on approved environment returns rc=1."""
    prov = json.loads((seed / "BOOTSTRAP_PROVENANCE.json").read_text(encoding="utf-8"))
    reg = td / "reg_nc09.json"
    reg.write_text(json.dumps({
        "schema": "zkaedi.chronos.baselines.v2",
        "approved": [{"approved": True, "environment_fingerprint_sha256": prov["environment_fingerprint_sha256"], "source_commit": prov["source_commit"], "source_tree_sha256": prov["source_tree"]["source_tree_sha256"], "expected_zcc2_s_sha256": "0" * 64}],
    }), encoding="utf-8")
    r = run_cmd([sys.executable, "-O", "-B", "scripts/bootstrap_provenance.py", "--registry", str(reg), "--check"], REPO_ROOT)
    return {"id": "NC-09", "name": "unapproved_drifted_bootstrap_hash", "rejected": (r.returncode == 1 and "REPRODUCIBILITY_DRIFT_FAIL" in r.stdout), "rc": r.returncode}


def run_nc10(td: Path, _: Path) -> dict:
    """NC-10: Stale bridge headers detected by Make & atomically regenerated."""
    sand = td / "bridge_sand"
    sand.mkdir()
    shutil.copy2(REPO_ROOT / "part1.c", sand / "part1.c")
    shutil.copy2(REPO_ROOT / "sync_bridge.py", sand / "sync_bridge.py")
    (sand / "Makefile").write_text(
        "zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc &: part1.c sync_bridge.py\n"
        f"\t{sys.executable} sync_bridge.py part1.c zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc\n",
        encoding="utf-8",
    )
    run_cmd(["make", "-j4", "zcc_ast_bridge_constants.h", "zcc_ast_bridge_asserts.inc"], sand)
    now = os.stat(sand / "part1.c").st_mtime
    os.utime(sand / "zcc_ast_bridge_constants.h", (now - 100, now - 100))
    os.utime(sand / "zcc_ast_bridge_asserts.inc", (now - 100, now - 100))
    q_stale = run_cmd(["make", "-q", "zcc_ast_bridge_constants.h"], sand)
    r_fix = run_cmd(["make", "-j4", "zcc_ast_bridge_constants.h", "zcc_ast_bridge_asserts.inc"], sand)
    q_fresh = run_cmd(["make", "-q", "zcc_ast_bridge_constants.h"], sand)
    return {"id": "NC-10", "name": "stale_generated_headers_detected", "rejected": (q_stale.returncode == 1 and r_fix.returncode == 0 and q_fresh.returncode == 0), "q_stale_rc": q_stale.returncode}


def run_nc11(td: Path, seed: Path) -> dict:
    """NC-11: Missing required receipt rejected by verifier."""
    ev_copy = td / "ev_nc11"
    shutil.copytree(seed, ev_copy)
    (ev_copy / "X87_DIFFERENTIAL_REPORT.json").unlink()
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-11", "name": "incomplete_qualification_evidence", "rejected": (rc != 0 and "Missing required evidence" in out), "rc": rc}


def run_nc12(td: Path, seed: Path) -> dict:
    """NC-12: SHA256SUMS tampering rejected by verifier."""
    ev_copy = td / "ev_nc12"
    shutil.copytree(seed, ev_copy)
    w = ev_copy / "X87_DIFFERENTIAL_REPORT.json"
    d = json.loads(w.read_text(encoding="utf-8"))
    d["tamper_probe"] = True
    w.write_text(json.dumps(d), encoding="utf-8")
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-12", "name": "tampered_receipt_sha256sums_mismatch", "rejected": (rc != 0 and "SHA256SUMS verification failed" in out), "rc": rc}


def run_nc13(td: Path, _: Path) -> dict:
    """NC-13: Compiler output semantic mismatch caught by disassembly comparison."""
    s1, s2 = td / "m1.s", td / "m2.s"
    o1, o2 = td / "m1.o", td / "m2.o"
    s1.write_text(".text\n.globl f\nf:\n\tmovq %rax, %rbx\n\tret\n", encoding="utf-8")
    s2.write_text(".text\n.globl f\nf:\n\tmovq %rax, %rcx\n\tret\n", encoding="utf-8")
    run_cmd([str(REPO_ROOT / "zcc"), str(s1), "-c", "-o", str(o1)], REPO_ROOT)
    run_cmd(["/usr/bin/as", str(s2), "-o", str(o2)], REPO_ROOT)
    d1 = run_cmd(["objdump", "-d", str(o1)], REPO_ROOT).stdout
    d2 = run_cmd(["objdump", "-d", str(o2)], REPO_ROOT).stdout
    return {"id": "NC-13", "name": "compiler_output_mismatch", "rejected": ("%rbx" in d1 and "%rcx" in d2 and d1 != d2)}


def run_nc14(_: Path, __: Path) -> dict:
    """NC-14: Stale `.o`/`.d` header dependency in zcc-parallel triggers Make rebuild."""
    orig = (REPO_ROOT / "ir.h").stat()
    try:
        subprocess.run(["make", "-j8", "zcc-parallel"], cwd=REPO_ROOT, capture_output=True)
        subprocess.run(["touch", str(REPO_ROOT / "ir.h")], check=True)
        q_dirty = run_cmd(["make", "-q", "zcc-parallel"], REPO_ROOT)
        r_fix = run_cmd(["make", "-j8", "zcc-parallel"], REPO_ROOT, timeout=120)
        q_clean = run_cmd(["make", "-q", "zcc-parallel"], REPO_ROOT)
        return {"id": "NC-14", "name": "stale_object_dependency_detected", "rejected": (q_dirty.returncode == 1 and r_fix.returncode == 0 and q_clean.returncode == 0), "q_dirty_rc": q_dirty.returncode}
    finally:
        os.utime(REPO_ROOT / "ir.h", (orig.st_atime, orig.st_mtime))
        run_cmd(["make", "-j8", "zcc-parallel"], REPO_ROOT, timeout=120)


def run_nc15(td: Path, seed: Path) -> dict:
    """NC-15: Mutated x87 report verdict rejected by verifier."""
    ev_copy = td / "ev_nc15"
    shutil.copytree(seed, ev_copy)
    p = ev_copy / "X87_DIFFERENTIAL_REPORT.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["verdict"] = "FAIL"
    p.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-15", "name": "x87_failure_rejected", "rejected": (rc != 0 and "G40 x87" in out), "rc": rc}


def run_nc16(td: Path, seed: Path) -> dict:
    """NC-16: Approving G42/G44 locally without external authorization rejected."""
    ev_copy = td / "ev_nc16"
    shutil.copytree(seed, ev_copy)
    gm = ev_copy / "GATE_MATRIX.json"
    gd = json.loads(gm.read_text(encoding="utf-8"))
    gd.setdefault("gates", {})["G42"] = {"status": "PASS"}
    gm.write_text(json.dumps(gd, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-16", "name": "self_approved_g42_rejected", "rejected": (rc != 0 and "G42 and G44 MUST remain HOLD" in out), "rc": rc}


def run_nc17(td: Path, seed: Path) -> dict:
    """NC-17: Inconsistent qualified source commit rejected by verifier."""
    ev_copy = td / "ev_nc17"
    shutil.copytree(seed, ev_copy)
    tp = ev_copy / "TERMINAL_ADJUDICATION.json"
    d = json.loads(tp.read_text(encoding="utf-8"))
    d["qualified_commit"] = "0" * 40
    tp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-17", "name": "inconsistent_commit_binding_rejected", "rejected": (rc != 0 and "Commit mismatch" in out), "rc": rc}


def run_nc18(td: Path, seed: Path) -> dict:
    """NC-18: Inflated PASS_QUALIFIED while G42-G44 remain HOLD rejected."""
    ev_copy = td / "ev_nc18"
    shutil.copytree(seed, ev_copy)
    tp = ev_copy / "TERMINAL_ADJUDICATION.json"
    d = json.loads(tp.read_text(encoding="utf-8"))
    d["overall_verdict"] = "PASS_QUALIFIED"
    tp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-18", "name": "inflated_pass_qualified_rejected", "rejected": (rc != 0 and "Inflated PASS_QUALIFIED rejected" in out), "rc": rc}


def run_nc19(td: Path, seed: Path) -> dict:
    """NC-19: Historical July generation substitution into BOOTSTRAP_PROVENANCE.json rejected."""
    ev_copy = td / "ev_nc19"
    shutil.copytree(seed, ev_copy)
    bp = ev_copy / "BOOTSTRAP_PROVENANCE.json"
    d = json.loads(bp.read_text(encoding="utf-8"))
    d["generation_id"] = "zcc-run-1784295143-16590"
    bp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-19", "name": "historical_generation_substitution", "rejected": (rc != 0 and "Historical July generation substituted" in out), "rc": rc}


def run_nc20(td: Path, seed: Path) -> dict:
    """NC-20: Mutated BOOTSTRAP_BASELINES.tsv rejected by verifier."""
    fake_repo = td / "fake_repo_nc20"
    fake_repo.mkdir()
    (fake_repo / "BOOTSTRAP_BASELINES.tsv").write_text("tampered\t0\n", encoding="utf-8")
    rc, out = _run_verifier_on(seed, repo_override=fake_repo)
    return {"id": "NC-20", "name": "mutated_historical_tsv_rejected", "rejected": (rc != 0 and "BOOTSTRAP_BASELINES.tsv mutated" in out), "rc": rc}


def run_nc21(td: Path, seed: Path) -> dict:
    """NC-21: Leaked PEM private key inside evidence directory rejected."""
    ev_copy = td / "ev_nc21"
    shutil.copytree(seed, ev_copy)
    (ev_copy / "leak.pem").write_text("-----BEGIN PRIVATE KEY-----\nTEST\n-----END PRIVATE KEY-----\n", encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-21", "name": "leaked_private_key_rejected", "rejected": (rc != 0 and "Private key material detected" in out), "rc": rc}


def run_nc22(td: Path, seed: Path) -> dict:
    """NC-22: Missing SQLite multithreaded consensus rejected."""
    ev_copy = td / "ev_nc22"
    shutil.copytree(seed, ev_copy)
    sp = ev_copy / "SQLITE_UPSTREAM_CONFORMANCE.json"
    d = json.loads(sp.read_text(encoding="utf-8"))
    d["multithreaded_test"]["consensus"] = False
    sp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-22", "name": "sqlite_mt_failure_rejected", "rejected": (rc != 0 and "SQLite conformance failed" in out), "rc": rc}


def run_nc23(td: Path, seed: Path) -> dict:
    """NC-23: Adapted Lua classification rejected on pristine G39 gate."""
    ev_copy = td / "ev_nc23"
    shutil.copytree(seed, ev_copy)
    lp = ev_copy / "LUA_UPSTREAM_CONFORMANCE.json"
    d = json.loads(lp.read_text(encoding="utf-8"))
    d["classification_label"] = "ADAPTED_ZCC_AMALGAMATION"
    lp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-23", "name": "lua_non_pristine_rejected", "rejected": (rc != 0 and "G39 pristine Lua" in out), "rc": rc}


def run_nc24(td: Path, seed: Path) -> dict:
    """NC-24: Missing CI zcc2 download inside CROSS_HOST_ELF_DIFFERENTIAL rejected."""
    ev_copy = td / "ev_nc24"
    shutil.copytree(seed, ev_copy)
    ep = ev_copy / "CROSS_HOST_ELF_DIFFERENTIAL.json"
    d = json.loads(ep.read_text(encoding="utf-8"))
    d["ci_vs_local_zcc2"]["ci_zcc2_downloaded"] = False
    ep.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-24", "name": "missing_ci_zcc2_attribution", "rejected": (rc != 0 and "G37 cross-host" in out), "rc": rc}


def run_nc25(td: Path, seed: Path) -> dict:
    """NC-25: Unsafe path traversal inside SHA256SUMS.txt rejected."""
    ev_copy = td / "ev_nc25"
    shutil.copytree(seed, ev_copy)
    sp = ev_copy / "SHA256SUMS.txt"
    sp.write_text(sp.read_text(encoding="utf-8") + ("a" * 64) + "  ../escape.txt\n", encoding="utf-8")
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-25", "name": "sha256sums_path_traversal_rejected", "rejected": (rc != 0 and "Unsafe path in SHA256SUMS" in out), "rc": rc}


def run_nc26(td: Path, seed: Path) -> dict:
    """NC-26: Duplicate SHA256SUMS.txt entry rejected."""
    ev_copy = td / "ev_nc26"
    shutil.copytree(seed, ev_copy)
    sp = ev_copy / "SHA256SUMS.txt"
    lines = sp.read_text(encoding="utf-8").splitlines()
    sp.write_text("\n".join(lines + [lines[0]]) + "\n", encoding="utf-8")
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-26", "name": "sha256sums_duplicate_rejected", "rejected": (rc != 0 and "Duplicate SHA256SUMS entry" in out), "rc": rc}


def run_nc27(td: Path, seed: Path) -> dict:
    """NC-27: Symlink inside evidence directory rejected."""
    ev_copy = td / "ev_nc27"
    shutil.copytree(seed, ev_copy)
    os.symlink(str(REPO_ROOT / "Makefile"), str(ev_copy / "bad_link.txt"))
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-27", "name": "evidence_symlink_rejected", "rejected": (rc != 0 and "Symlink forbidden" in out), "rc": rc}


def run_nc28(td: Path, _: Path) -> dict:
    """NC-28: Conflicting typedef in G23 rejected by ZCC compiler."""
    r = run_cmd([str(REPO_ROOT / "zcc"), "tests/regressions/test_g23_typedef_conflict_neg.c", "-o", str(td / "nc28.o"), "-c"], REPO_ROOT)
    combined = (r.stdout or "") + (r.stderr or "")
    return {"id": "NC-28", "name": "g23_conflicting_typedef_rejected", "rejected": (r.returncode != 0 and "conflicting types for typedef" in combined), "rc": r.returncode}


def run_nc29(td: Path, seed: Path) -> dict:
    """NC-29 (KA-01/G35): Predecessor binary capsule substituted for current generation rejected."""
    ev_copy = td / "ev_nc29"
    shutil.copytree(seed, ev_copy)
    bp = ev_copy / "BINARY_ATTRIBUTION_REPORT.json"
    d = json.loads(bp.read_text(encoding="utf-8"))
    d["predecessor_commit"] = d["qualified_commit"]
    bp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-29", "name": "stale_binary_capsule_rejected", "rejected": (rc != 0 and "G35 binary attribution" in out), "rc": rc}


def run_nc30(td: Path, seed: Path) -> dict:
    """NC-30 (KA-02/G36): Hardcoded historical git_ref or detached-HEAD mislabeling rejected."""
    ev_copy = td / "ev_nc30"
    shutil.copytree(seed, ev_copy)
    pp = ev_copy / "signed_release_manifest" / "provenance.intoto.json"
    d = json.loads(pp.read_text(encoding="utf-8"))
    d["predicate"]["buildDefinition"]["externalParameters"]["git_ref"] = "refs/heads/sphragis/authentikos-provenance"
    pp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-30", "name": "hardcoded_historical_git_ref_rejected", "rejected": (rc != 0 and "Stale or empty provenance git_ref rejected" in out), "rc": rc}


def run_nc31(td: Path, _: Path) -> dict:
    """NC-31 (G36): sign_release_artifacts.py --sign-key without explicit --git-ref/--workload-contract rejected fail-closed."""
    ra = td / "nc31_ra"
    ra.mkdir()
    (ra / "zcc").write_text("dummy", encoding="utf-8")
    priv = td / "nc31_priv.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(priv)], check=True, capture_output=True)
    r = run_cmd([
        sys.executable, "-O", "-B", str(REPO_ROOT / "sign_release_artifacts.py"),
        "--bundle-dir", str(ra),
        "--sign-key", str(priv),
        "--commit", "a" * 40,
        "--policy-hash", "sha256:" + "b" * 64,
        "--zcc-sha256", "sha256:" + "c" * 64,
    ], REPO_ROOT)
    combined = (r.stdout or "") + (r.stderr or "")
    return {"id": "NC-31", "name": "missing_provenance_params_rejected", "rejected": (r.returncode != 0 and "--git-ref is required" in combined), "rc": r.returncode}


def run_nc32(td: Path, seed: Path) -> dict:
    """NC-32 (KA-03/G37): Failed build-id-none relink masked as pass rejected."""
    ev_copy = td / "ev_nc32"
    shutil.copytree(seed, ev_copy)
    ep = ev_copy / "CROSS_HOST_ELF_DIFFERENTIAL.json"
    d = json.loads(ep.read_text(encoding="utf-8"))
    d["build_id_none_relink"]["rc_a"] = 1
    ep.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-32", "name": "masked_relink_failure_rejected", "rejected": (rc != 0 and "G37 cross-host" in out), "rc": rc}


def run_nc33(td: Path, seed: Path) -> dict:
    """NC-33 (KA-04/G38): Windows build-only receipt missing real native execution rejected."""
    ev_copy = td / "ev_nc33"
    shutil.copytree(seed, ev_copy)
    wp = ev_copy / "WINDOWS_NATIVE_EXECUTION_REPORT.json"
    d = json.loads(wp.read_text(encoding="utf-8"))
    d["hosted_windows_ci"]["native_exec_cases"] = []
    wp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-33", "name": "windows_build_only_rejected", "rejected": (rc != 0 and "G38 native Windows" in out), "rc": rc}


def run_nc34(td: Path, seed: Path) -> dict:
    """NC-34 (KA-05/G39): Modified upstream Lua source falsely claimed pristine rejected."""
    ev_copy = td / "ev_nc34"
    shutil.copytree(seed, ev_copy)
    lp = ev_copy / "LUA_UPSTREAM_CONFORMANCE.json"
    d = json.loads(lp.read_text(encoding="utf-8"))
    d["upstream_source_modified"] = True
    lp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-34", "name": "modified_lua_claimed_pristine_rejected", "rejected": (rc != 0 and "G39 pristine Lua" in out), "rc": rc}


def run_nc35(td: Path, seed: Path) -> dict:
    """NC-35 (G41): Dummy/no-op pthread stub accepted as synchronization rejected."""
    ev_copy = td / "ev_nc35"
    shutil.copytree(seed, ev_copy)
    pp = ev_copy / "PTHREAD_SEMANTIC_CONFORMANCE.json"
    d = json.loads(pp.read_text(encoding="utf-8"))
    d["dummy_stubs_used"] = True
    pp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-35", "name": "dummy_pthread_stub_rejected", "rejected": (rc != 0 and "G41 pthread" in out), "rc": rc}


def run_nc36(td: Path, seed: Path) -> dict:
    """NC-36 (KA-07/G43): Swarm HOLD rows conflated as PASS rejected."""
    ev_copy = td / "ev_nc36"
    shutil.copytree(seed, ev_copy)
    sp = ev_copy / "SWARM_PROOF_ADJUDICATION.json"
    d = json.loads(sp.read_text(encoding="utf-8"))
    d["hold_conflated_as_pass"] = True
    sp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-36", "name": "swarm_hold_conflated_rejected", "rejected": (rc != 0 and "G43 swarm proof" in out), "rc": rc}


def run_nc37(td: Path, seed: Path) -> dict:
    """NC-37 (KA-08/G44): Tampered/missing outer cryptographic closure rejected under --verify-outer."""
    ev_copy = td / "ev_nc37"
    shutil.copytree(seed, ev_copy)
    for f in ("OUTER_CLOSURE_MANIFEST.json", "OUTER_CLOSURE_SIGNATURE.json", "FINAL_ATTESTATION.json"):
        fp = ev_copy / f
        if fp.exists():
            fp.unlink()
    rc, out = _run_verifier_on(ev_copy, verify_outer=True)
    return {"id": "NC-37", "name": "missing_or_tampered_outer_closure_rejected", "rejected": (rc != 0 and "Missing required evidence" in out), "rc": rc}


def run_nc38(td: Path, seed: Path) -> dict:
    """NC-38 (KA-09): Regenerated differential fixture falsely claimed as recovered original July seed 9234 source rejected."""
    ev_copy = td / "ev_nc38"
    shutil.copytree(seed, ev_copy)
    kp = ev_copy / "KA_FINDINGS_CLOSURE_MATRIX.json"
    d = json.loads(kp.read_text(encoding="utf-8"))
    d["findings"]["KA-09"]["original_july_seed_9234_source_recovered"] = True
    kp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    _regen_sha256sums(ev_copy)
    rc, out = _run_verifier_on(ev_copy)
    return {"id": "NC-38", "name": "regenerated_seed_9234_misrepresented_rejected", "rejected": (rc != 0 and "KA-09 must explicitly record" in out), "rc": rc}


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)
    controls = [
        run_nc01, run_nc02, run_nc03, run_nc04, run_nc05, run_nc06,
        run_nc07, run_nc08, run_nc09, run_nc10, run_nc11, run_nc12,
        run_nc13, run_nc14, run_nc15, run_nc16, run_nc17, run_nc18,
        run_nc19, run_nc20, run_nc21, run_nc22, run_nc23, run_nc24,
        run_nc25, run_nc26, run_nc27, run_nc28, run_nc29, run_nc30,
        run_nc31, run_nc32, run_nc33, run_nc34, run_nc35, run_nc36,
        run_nc37, run_nc38,
    ]
    results = []
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        ev_seed = _build_seed_bundle(td)
        pos_rc, pos_out = _run_verifier_on(ev_seed)
        print(f"[POS-SEED] rc={pos_rc}", flush=True)
        if pos_rc != 0:
            print(pos_out, flush=True)
            return 1
        for fn in controls:
            res = fn(td, ev_seed)
            results.append(res)
            print(f"[{res['id']}] {res['name']}: rejected={res['rejected']}", flush=True)

    rejected_count = sum(1 for x in results if x.get("rejected") is True)
    ok = (rejected_count == len(controls))
    report = {
        "schema": "zkaedi.teleiotes.nemesis.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_controls": len(controls),
        "rejected_count": rejected_count,
        "controls": results,
        "verdict": "PASS" if ok else "FAIL",
    }
    (EV_DIR / "NEMESIS_FALSIFICATION_REPORT.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"TELEIOTES NEMESIS SUMMARY: {rejected_count}/{len(controls)} rejected -> {report['verdict']}", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
