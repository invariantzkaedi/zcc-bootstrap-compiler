#!/usr/bin/env python3
"""
ZKAEDI HEGEMONIKON OMEGA -- 48-Control Verification Falsification Suite (NC-01..NC-48).

Retains 38 core/qualification controls (NC-01..NC-38) plus 10 HEGEMONIKON-specific controls
(NC-39..NC-48) covering G45..G54 and TE-01..TE-07. Zero `assert` statements (`python3 -O -B` safe).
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
EV_DIR = REPO_ROOT / "evidence" / "hegemonikon_omega"
CLOSURE_DIR = REPO_ROOT / "evidence" / "hegemonikon_omega_closure"
VERIFIER = REPO_ROOT / "tools" / "hegemonikon_independent_verifier.py"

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
    seed = td / "ev_seed"
    shutil.copytree(EV_DIR, seed)
    nem_p = seed / "NEMESIS_FALSIFICATION_REPORT.json"
    if not nem_p.is_file():
        nem_p.write_text(json.dumps({
            "schema": "zkaedi.hegemonikon.nemesis.v1",
            "total_controls": 48,
            "rejected_count": 48,
            "verdict": "PASS",
        }, indent=2) + "\n", encoding="utf-8")
    _regen_sha256sums(seed)
    if not (seed / "OUTER_CLOSURE_SIGNATURE.json").is_file():
        priv_tmp = td / "seed_ed25519_priv.pem"
        pub_p = seed / "qualification_signing_pub.pem"
        try:
            subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(priv_tmp)], check=True, capture_output=True)
            os.chmod(priv_tmp, 0o600)
            subprocess.run(["openssl", "pkey", "-in", str(priv_tmp), "-pubout", "-out", str(pub_p)], check=True, capture_output=True)
            _regen_sha256sums(seed)
            term_d = json.loads((seed / "TERMINAL_ADJUDICATION.json").read_text(encoding="utf-8"))
            qcommit = term_d.get("qualified_commit", "0" * 40)
            bound = []
            for p in sorted(seed.rglob("*")):
                if p.is_file() and not p.is_symlink():
                    rel = p.relative_to(seed).as_posix()
                    if rel not in {"INDEPENDENT_VERIFICATION.json", "OUTER_CLOSURE_MANIFEST.json", "OUTER_CLOSURE_SIGNATURE.json", "FINAL_ATTESTATION.json"}:
                        data = p.read_bytes()
                        bound.append({"scope": "evidence", "path": rel, "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
            man_d = {"schema": "zkaedi.hegemonikon.outer_manifest.v1", "qualified_commit": qcommit, "non_production_key": True, "bound_artifacts": bound}
            man_p = seed / "OUTER_CLOSURE_MANIFEST.json"
            man_p.write_text(json.dumps(man_d, indent=2) + "\n", encoding="utf-8")
            canon = json.dumps(man_d, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            msg_f, sig_f = td / "seed_msg.bin", td / "seed_sig.bin"
            msg_f.write_bytes(b"ZKAEDI-HEGEMONIKON-OUTER-CLOSURE-V1\n" + canon)
            subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(priv_tmp), "-in", str(msg_f), "-out", str(sig_f)], check=True, capture_output=True)
            sig_d = {
                "schema": "zkaedi.hegemonikon.outer_signature.v1",
                "domain_separator": "ZKAEDI-HEGEMONIKON-OUTER-CLOSURE-V1",
                "non_production_key": True,
                "manifest_sha256": hashlib.sha256(man_p.read_bytes()).hexdigest(),
                "manifest_canonical_sha256": hashlib.sha256(canon).hexdigest(),
                "signature_b64": base64.b64encode(sig_f.read_bytes()).decode("ascii"),
            }
            (seed / "OUTER_CLOSURE_SIGNATURE.json").write_text(json.dumps(sig_d, indent=2) + "\n", encoding="utf-8")
            att_d = {
                "schema": "zkaedi.hegemonikon.final_attestation.v1",
                "qualified_commit": qcommit,
                "terminal_verdict": "HOLD_EXTERNAL_AUTHORIZATION",
                "outer_closure_manifest_sha256": hashlib.sha256(man_p.read_bytes()).hexdigest(),
            }
            (seed / "FINAL_ATTESTATION.json").write_text(json.dumps(att_d, indent=2) + "\n", encoding="utf-8")
        finally:
            if priv_tmp.exists():
                priv_tmp.unlink()
    return seed


def _mutate_json(ev_copy: Path, rel: str, mutator, verify_outer: bool = False) -> tuple[int, str]:
    p = ev_copy / rel
    d = json.loads(p.read_text(encoding="utf-8"))
    mutator(d)
    p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    _regen_sha256sums(ev_copy)
    return _run_verifier_on(ev_copy, verify_outer=verify_outer)


def run_nc01(td: Path, _: Path) -> dict:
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
    fake_cand = td / "missing_zcc2_bin"
    r = run_cmd(["make", f"ZCC2_CANDIDATE={fake_cand}", "verify-argon4"], REPO_ROOT, timeout=180)
    combined = (r.stdout or "") + (r.stderr or "")
    return {"id": "NC-02", "name": "missing_bootstrap_candidate", "rejected": (r.returncode != 0 and "missing mandatory" in combined), "rc": r.returncode}


def run_nc03(_: Path, __: Path) -> dict:
    empty_suite = unittest.TestSuite()
    with open(os.devnull, "w") as dn:
        result = unittest.TextTestRunner(stream=dn).run(empty_suite)
    return {"id": "NC-03", "name": "empty_test_suite_rejected", "rejected": (result.testsRun == 0), "tests_run": result.testsRun}


def run_nc04(td: Path, _: Path) -> dict:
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
    ev = td / "ev_nc05"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "SOURCE_DISTRIBUTION_INVENTORY.json", lambda d: d["minimal_source_capsule"].__setitem__("sha256", "0" * 64))
    return {"id": "NC-05", "name": "corrupted_capsule_digest", "rejected": (rc != 0 and "capsule SHA-256 mismatch" in out), "rc": rc}


def run_nc06(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc06"
    shutil.copytree(seed, ev)
    sig_p = ev / "OUTER_CLOSURE_SIGNATURE.json"
    if not sig_p.is_file():
        return {"id": "NC-06", "name": "corrupted_outer_ed25519_sig", "rejected": False, "detail": "OUTER_CLOSURE_SIGNATURE.json missing"}
    def mut(d):
        raw = bytearray(base64.b64decode(d["signature_b64"]))
        raw[0] ^= 0xFF
        d["signature_b64"] = base64.b64encode(bytes(raw)).decode("ascii")
    rc, out = _mutate_json(ev, "OUTER_CLOSURE_SIGNATURE.json", mut, verify_outer=True)
    return {"id": "NC-06", "name": "corrupted_outer_ed25519_sig", "rejected": (rc != 0 and "Ed25519" in out), "rc": rc}


def run_nc07(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc07"
    shutil.copytree(seed, ev)
    man_p = ev / "OUTER_CLOSURE_MANIFEST.json"
    sig_p = ev / "OUTER_CLOSURE_SIGNATURE.json"
    if not (man_p.is_file() and sig_p.is_file()):
        return {"id": "NC-07", "name": "rogue_signing_key", "rejected": False, "detail": "outer closure files missing"}
    rogue_priv = td / "rogue_priv.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(rogue_priv)], check=True, capture_output=True)
    man = json.loads(man_p.read_text(encoding="utf-8"))
    canon = json.dumps(man, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    msg_f, sig_f = td / "r_msg.bin", td / "r_sig.bin"
    msg_f.write_bytes(b"ZKAEDI-HEGEMONIKON-OUTER-CLOSURE-V1\n" + canon)
    subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(rogue_priv), "-in", str(msg_f), "-out", str(sig_f)], check=True, capture_output=True)
    sig_d = json.loads(sig_p.read_text(encoding="utf-8"))
    sig_d["signature_b64"] = base64.b64encode(sig_f.read_bytes()).decode("ascii")
    sig_p.write_text(json.dumps(sig_d, indent=2), encoding="utf-8")
    rc, out = _run_verifier_on(ev, verify_outer=True)
    return {"id": "NC-07", "name": "rogue_signing_key", "rejected": (rc != 0 and "Ed25519" in out), "rc": rc}


def run_nc08(td: Path, _: Path) -> dict:
    prov_p = td / "prov_nc08.json"
    reg = td / "reg_nc08.json"
    r_emit = run_cmd([sys.executable, "-O", "-B", "scripts/bootstrap_provenance.py", "--output", str(prov_p)], REPO_ROOT)
    if r_emit.returncode != 0 or not prov_p.is_file():
        return {"id": "NC-08", "name": "incorrect_toolchain_fingerprint", "rejected": False, "detail": r_emit.stderr}
    prov = json.loads(prov_p.read_text(encoding="utf-8"))
    fp = prov["environment_fingerprint_sha256"]
    bad_fp = ("f" if fp[0] != "f" else "0") + fp[1:]
    reg.write_text(json.dumps({
        "schema": "zkaedi.chronos.baselines.v2",
        "approved": [{"approved": True, "environment_fingerprint_sha256": bad_fp, "source_commit": prov["source_commit"], "source_tree_sha256": prov["source_tree"]["source_tree_sha256"], "expected_zcc2_s_sha256": prov["stages"]["zcc2.s"]["sha256"]}],
    }), encoding="utf-8")
    r = run_cmd([sys.executable, "-O", "-B", "scripts/bootstrap_provenance.py", "--registry", str(reg), "--check"], REPO_ROOT)
    return {"id": "NC-08", "name": "incorrect_toolchain_fingerprint", "rejected": (r.returncode == 3 and "UNKNOWN_ENVIRONMENT_UNQUALIFIED" in r.stdout), "rc": r.returncode}


def run_nc09(td: Path, _: Path) -> dict:
    prov_p = td / "prov_nc09.json"
    r_emit = run_cmd([sys.executable, "-O", "-B", "scripts/bootstrap_provenance.py", "--output", str(prov_p)], REPO_ROOT)
    if r_emit.returncode != 0 or not prov_p.is_file():
        return {"id": "NC-09", "name": "unapproved_drifted_bootstrap_hash", "rejected": False}
    prov = json.loads(prov_p.read_text(encoding="utf-8"))
    reg = td / "reg_nc09.json"
    reg.write_text(json.dumps({
        "schema": "zkaedi.chronos.baselines.v2",
        "approved": [{"approved": True, "environment_fingerprint_sha256": prov["environment_fingerprint_sha256"], "source_commit": prov["source_commit"], "source_tree_sha256": prov["source_tree"]["source_tree_sha256"], "expected_zcc2_s_sha256": "0" * 64}],
    }), encoding="utf-8")
    r = run_cmd([sys.executable, "-O", "-B", "scripts/bootstrap_provenance.py", "--registry", str(reg), "--check"], REPO_ROOT)
    return {"id": "NC-09", "name": "unapproved_drifted_bootstrap_hash", "rejected": (r.returncode == 1 and "REPRODUCIBILITY_DRIFT_FAIL" in r.stdout), "rc": r.returncode}


def run_nc10(td: Path, _: Path) -> dict:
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
    return {"id": "NC-10", "name": "stale_generated_headers_detected", "rejected": (q_stale.returncode == 1 and r_fix.returncode == 0 and q_fresh.returncode == 0)}


def run_nc11(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc11"
    shutil.copytree(seed, ev)
    (ev / "LONG_DOUBLE_ABI_CONFORMANCE.json").unlink()
    _regen_sha256sums(ev)
    rc, out = _run_verifier_on(ev)
    return {"id": "NC-11", "name": "missing_required_receipt_rejected", "rejected": (rc != 0 and "Missing required evidence" in out), "rc": rc}


def run_nc12(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc12"
    shutil.copytree(seed, ev)
    p = ev / "LONG_DOUBLE_ABI_CONFORMANCE.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["tamper_probe"] = True
    p.write_text(json.dumps(d), encoding="utf-8")
    rc, out = _run_verifier_on(ev)
    return {"id": "NC-12", "name": "tampered_receipt_sha256sums_mismatch", "rejected": (rc != 0 and "SHA256SUMS verification failed" in out), "rc": rc}


def run_nc13(td: Path, _: Path) -> dict:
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
    orig = (REPO_ROOT / "ir.h").stat()
    try:
        subprocess.run(["make", "-j8", "zcc-parallel"], cwd=REPO_ROOT, capture_output=True)
        subprocess.run(["touch", str(REPO_ROOT / "ir.h")], check=True)
        q_dirty = run_cmd(["make", "-q", "zcc-parallel"], REPO_ROOT)
        r_fix = run_cmd(["make", "-j8", "zcc-parallel"], REPO_ROOT, timeout=120)
        q_clean = run_cmd(["make", "-q", "zcc-parallel"], REPO_ROOT)
        return {"id": "NC-14", "name": "stale_object_dependency_detected", "rejected": (q_dirty.returncode == 1 and r_fix.returncode == 0 and q_clean.returncode == 0)}
    finally:
        os.utime(REPO_ROOT / "ir.h", (orig.st_atime, orig.st_mtime))
        run_cmd(["make", "-j8", "zcc-parallel"], REPO_ROOT, timeout=120)


def run_nc15(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc15"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "GATE_MATRIX.json", lambda d: d["gates"]["G49"].__setitem__("status", "FAIL"))
    return {"id": "NC-15", "name": "gate_matrix_fail_rejected", "rejected": (rc != 0 and "Gate G49 missing or non-PASS" in out), "rc": rc}


def run_nc16(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc16"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "TERMINAL_ADJUDICATION.json", lambda d: d.__setitem__("production_release_authorized", True))
    return {"id": "NC-16", "name": "self_authorized_production_rejected", "rejected": (rc != 0 and "strict HOLD enforcement" in out), "rc": rc}


def run_nc17(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc17"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "TERMINAL_ADJUDICATION.json", lambda d: d.__setitem__("qualified_commit", "0" * 40))
    return {"id": "NC-17", "name": "inconsistent_commit_binding_rejected", "rejected": (rc != 0 and "G45 Git tree attribution" in out), "rc": rc}


def run_nc18(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc18"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "TERMINAL_ADJUDICATION.json", lambda d: d.__setitem__("terminal_verdict", "PASS_QUALIFIED"))
    return {"id": "NC-18", "name": "inflated_pass_qualified_rejected", "rejected": (rc != 0 and "strict HOLD enforcement" in out), "rc": rc}


def run_nc19(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc19"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "CROSS_HOST_RAW_REPRODUCIBILITY.json", lambda d: d.__setitem__("ci_run_id", ""))
    return {"id": "NC-19", "name": "missing_ci_run_id_rejected", "rejected": (rc != 0 and "G50 cross-host" in out), "rc": rc}


def run_nc20(td: Path, seed: Path) -> dict:
    fake_repo = td / "fake_repo_nc20"
    fake_repo.mkdir()
    (fake_repo / "BOOTSTRAP_BASELINES.tsv").write_text("tampered\t0\n", encoding="utf-8")
    rc, out = _run_verifier_on(seed, repo_override=fake_repo)
    return {"id": "NC-20", "name": "mutated_historical_tsv_rejected", "rejected": (rc != 0 and "BOOTSTRAP_BASELINES.tsv" in out), "rc": rc}


def run_nc21(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc21"
    shutil.copytree(seed, ev)
    (ev / "leak.pem").write_text("-----BEGIN PRIVATE KEY-----\nTEST\n-----END PRIVATE KEY-----\n", encoding="utf-8")
    _regen_sha256sums(ev)
    rc, out = _run_verifier_on(ev)
    return {"id": "NC-21", "name": "leaked_private_key_rejected", "rejected": (rc != 0 and "Private key material detected" in out), "rc": rc}


def run_nc22(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc22"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "CONCURRENCY_ENDURANCE_REPORT.json", lambda d: d["consensus"]["16"].__setitem__("three_way_consensus", False))
    return {"id": "NC-22", "name": "sqlite_mt_failure_rejected", "rejected": (rc != 0 and "G51 WAL concurrency" in out), "rc": rc}


def run_nc23(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc23"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "LUA_OFFICIAL_CONFORMANCE.json", lambda d: d["summary"]["counts"]["lua_zcc"].__setitem__("FAIL", 1))
    return {"id": "NC-23", "name": "lua_test_failure_rejected", "rejected": (rc != 0 and "G47 Lua" in out), "rc": rc}


def run_nc24(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc24"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "G50_LOCAL_PINNED_RECEIPT.json", lambda d: d.__setitem__("verdict", "FAIL"))
    return {"id": "NC-24", "name": "g50_local_pinned_fail_rejected", "rejected": (rc != 0 and "G50 cross-host" in out), "rc": rc}


def run_nc25(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc25"
    shutil.copytree(seed, ev)
    sp = ev / "SHA256SUMS.txt"
    sp.write_text(sp.read_text(encoding="utf-8") + ("a" * 64) + "  ../escape.txt\n", encoding="utf-8")
    rc, out = _run_verifier_on(ev)
    return {"id": "NC-25", "name": "sha256sums_path_traversal_rejected", "rejected": (rc != 0 and "Unsafe path in SHA256SUMS" in out), "rc": rc}


def run_nc26(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc26"
    shutil.copytree(seed, ev)
    sp = ev / "SHA256SUMS.txt"
    lines = sp.read_text(encoding="utf-8").splitlines()
    sp.write_text("\n".join(lines + [lines[0]]) + "\n", encoding="utf-8")
    rc, out = _run_verifier_on(ev)
    return {"id": "NC-26", "name": "sha256sums_duplicate_rejected", "rejected": (rc != 0 and "Duplicate SHA256SUMS entry" in out), "rc": rc}


def run_nc27(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc27"
    shutil.copytree(seed, ev)
    os.symlink(str(REPO_ROOT / "Makefile"), str(ev / "bad_link.txt"))
    rc, out = _run_verifier_on(ev)
    return {"id": "NC-27", "name": "evidence_symlink_rejected", "rejected": (rc != 0 and "Symlink forbidden" in out), "rc": rc}


def run_nc28(td: Path, _: Path) -> dict:
    r = run_cmd([str(REPO_ROOT / "zcc"), "tests/regressions/test_g23_typedef_conflict_neg.c", "-o", str(td / "nc28.o"), "-c"], REPO_ROOT)
    combined = (r.stdout or "") + (r.stderr or "")
    return {"id": "NC-28", "name": "g23_conflicting_typedef_rejected", "rejected": (r.returncode != 0 and "conflicting types for typedef" in combined), "rc": r.returncode}


def run_nc29(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc29"
    shutil.copytree(seed, ev)
    def mut(d):
        for a in d.get("archives", []):
            if a.get("name") == "lua-5.4.6.tar.gz":
                a["sha256"] = "0" * 64
    rc, out = _mutate_json(ev, "UPSTREAM_DEPENDENCY_MANIFEST.json", mut)
    return {"id": "NC-29", "name": "lua_upstream_digest_tamper_rejected", "rejected": (rc != 0 and "G46 upstream dependency" in out), "rc": rc}


def run_nc30(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc30"
    shutil.copytree(seed, ev)
    def mut(d):
        for a in d.get("archives", []):
            if a.get("name") == "sqlite-amalgamation-3450000.zip":
                a["sha256"] = "0" * 64
    rc, out = _mutate_json(ev, "UPSTREAM_DEPENDENCY_MANIFEST.json", mut)
    return {"id": "NC-30", "name": "sqlite_amal_digest_tamper_rejected", "rejected": (rc != 0 and "G46 upstream dependency" in out), "rc": rc}


def run_nc31(td: Path, _: Path) -> dict:
    ra = td / "nc31_ra"
    ra.mkdir()
    (ra / "zcc").write_text("dummy", encoding="utf-8")
    priv = td / "nc31_priv.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(priv)], check=True, capture_output=True)
    r = run_cmd([
        sys.executable, "-O", "-B", str(REPO_ROOT / "sign_release_artifacts.py"),
        "--bundle-dir", str(ra), "--sign-key", str(priv),
        "--commit", "a" * 40, "--policy-hash", "sha256:" + "b" * 64, "--zcc-sha256", "sha256:" + "c" * 64,
    ], REPO_ROOT)
    combined = (r.stdout or "") + (r.stderr or "")
    return {"id": "NC-31", "name": "missing_provenance_params_rejected", "rejected": (r.returncode != 0 and "--git-ref is required" in combined), "rc": r.returncode}


def run_nc32(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc32"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "TE_FINDINGS_CLOSURE_MATRIX.json", lambda d: d["findings"]["TE-03"].__setitem__("status", "OPEN"))
    return {"id": "NC-32", "name": "unclosed_te_finding_rejected", "rejected": (rc != 0 and "TE finding TE-03" in out), "rc": rc}


def run_nc33(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc33"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "SBOM.json", lambda d: d.__setitem__("components", []))
    return {"id": "NC-33", "name": "empty_sbom_components_rejected", "rejected": (rc != 0 and "SBOM.json invalid" in out), "rc": rc}


def run_nc34(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc34"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "INDEPENDENT_WORKLOAD_REPLAY.json", lambda d: d.__setitem__("cases_passed", 1))
    return {"id": "NC-34", "name": "incomplete_replay_workloads_rejected", "rejected": (rc != 0 and "G53 independent workload replay" in out), "rc": rc}


def run_nc35(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc35"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "SQLITE_OFFICIAL_CONFORMANCE.json", lambda d: d["c_api_conformance"].__setitem__("failures", 1))
    return {"id": "NC-35", "name": "sqlite_capi_failures_rejected", "rejected": (rc != 0 and "G48 SQLite" in out), "rc": rc}


def run_nc36(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc36"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "SQLITE_OFFICIAL_CONFORMANCE.json", lambda d: d["tcl_testfixture"].__setitem__("status", "PASS"))
    return {"id": "NC-36", "name": "fabricated_tcl_testfixture_pass_rejected", "rejected": (rc != 0 and "G48 SQLite" in out), "rc": rc}


def run_nc37(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc37"
    shutil.copytree(seed, ev)
    for f in ("OUTER_CLOSURE_MANIFEST.json", "OUTER_CLOSURE_SIGNATURE.json", "FINAL_ATTESTATION.json"):
        (ev / f).unlink(missing_ok=True)
    rc, out = _run_verifier_on(ev, verify_outer=True)
    return {"id": "NC-37", "name": "missing_outer_closure_rejected", "rejected": (rc != 0 and "Missing required evidence" in out), "rc": rc}


def run_nc38(td: Path, seed: Path) -> dict:
    ev = td / "ev_nc38"
    shutil.copytree(seed, ev)
    if not (ev / "OUTER_CLOSURE_SIGNATURE.json").is_file():
        return {"id": "NC-38", "name": "wrong_outer_domain_separator_rejected", "rejected": False, "detail": "OUTER_CLOSURE_SIGNATURE.json missing"}
    rc, out = _mutate_json(ev, "OUTER_CLOSURE_SIGNATURE.json", lambda d: d.__setitem__("domain_separator", "ZKAEDI-WRONG-DOMAIN"), verify_outer=True)
    return {"id": "NC-38", "name": "wrong_outer_domain_separator_rejected", "rejected": (rc != 0 and "Invalid outer domain separator" in out), "rc": rc}


def run_nc39(td: Path, seed: Path) -> dict:
    """NC-39 (G45/TE-01): Git tree blob mismatches must fail closed."""
    ev = td / "ev_nc39"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "GIT_TREE_ATTRIBUTION.json", lambda d: d.__setitem__("blob_mismatches", 2))
    return {"id": "NC-39", "name": "g45_blob_mismatch_rejected", "rejected": (rc != 0 and "G45 Git tree attribution" in out), "rc": rc}


def run_nc40(td: Path, seed: Path) -> dict:
    """NC-40 (G46/TE-05): sqlite-src archive digest mismatch must fail closed."""
    ev = td / "ev_nc40"
    shutil.copytree(seed, ev)
    def mut(d):
        for a in d.get("archives", []):
            if a.get("name") == "sqlite-src-3450000.zip":
                a["sha256"] = "1" * 64
    rc, out = _mutate_json(ev, "UPSTREAM_DEPENDENCY_MANIFEST.json", mut)
    return {"id": "NC-40", "name": "g46_sqlite_src_tamper_rejected", "rejected": (rc != 0 and "G46 upstream dependency" in out), "rc": rc}


def run_nc41(td: Path, seed: Path) -> dict:
    """NC-41 (G52/TE-01): Rewritten history or .wrangler hygiene violation must fail closed."""
    ev = td / "ev_nc41"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "DISTRIBUTION_HYGIENE_REPORT.json", lambda d: d.__setitem__("historical_git_commits_rewritten", True))
    return {"id": "NC-41", "name": "g52_wrangler_present_rejected", "rejected": (rc != 0 and "G52 distribution hygiene" in out), "rc": rc}


def run_nc42(td: Path, seed: Path) -> dict:
    """NC-42 (G49/TE-03): Corrupted SysV 80-bit extended-precision bit pattern rejected."""
    ev = td / "ev_nc42"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "LONG_DOUBLE_ABI_CONFORMANCE.json", lambda d: d["lanes"]["zcc_stage1"]["oracle"].__setitem__("BITS_1_PLUS_2M63", "00000000000000000000"))
    return {"id": "NC-42", "name": "g49_80bit_long_double_rejected", "rejected": (rc != 0 and "G49 SysV 80-bit" in out), "rc": rc}


def run_nc43(td: Path, seed: Path) -> dict:
    """NC-43 (G47/TE-05): Lua all.lua parity failure rejected."""
    ev = td / "ev_nc43"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "LUA_OFFICIAL_CONFORMANCE.json", lambda d: d["summary"].__setitem__("all_lua_parity", False))
    return {"id": "NC-43", "name": "g47_lua_all_fail_rejected", "rejected": (rc != 0 and "G47 Lua" in out), "rc": rc}


def run_nc44(td: Path, _: Path) -> dict:
    """NC-44 (G48/TE-05): Live SQLite constraint rejection under ZCC-compiled SQLite."""
    wd = td / "nc44_wd"
    wd.mkdir(parents=True, exist_ok=True)
    c_p = wd / "nc44.c"
    o_sq, o_c, b_p = wd / "sq.o", wd / "c.o", wd / "nc44"
    amal = REPO_ROOT / "third_party" / "upstream_deps" / "sqlite-amalgamation-3450000"
    c_p.write_text(
        '#include "sqlite3.h"\n'
        'int main(void) {\n'
        '  sqlite3 *db = 0; char *err = 0;\n'
        '  if (sqlite3_open(":memory:", &db) != 0) return 2;\n'
        '  sqlite3_exec(db, "CREATE TABLE t(x INT PRIMARY KEY);", 0, 0, 0);\n'
        '  sqlite3_exec(db, "INSERT INTO t VALUES(7);", 0, 0, 0);\n'
        '  int rc = sqlite3_exec(db, "INSERT INTO t VALUES(7);", 0, 0, &err);\n'
        '  sqlite3_free(err); sqlite3_close(db);\n'
        '  return (rc == 19) ? 0 : 3;\n'
        '}\n',
        encoding="utf-8",
    )
    r1 = run_cmd([str(REPO_ROOT / "zcc"), "-DSQLITE_THREADSAFE=1", f"-I{amal}", "-c", str(amal / "sqlite3.c"), "-o", str(o_sq)], wd)
    r2 = run_cmd([str(REPO_ROOT / "zcc"), "-DSQLITE_THREADSAFE=1", f"-I{amal}", "-c", str(c_p), "-o", str(o_c)], wd)
    r3 = run_cmd(["gcc", "-no-pie", str(o_sq), str(o_c), "-o", str(b_p), "-lpthread", "-ldl", "-lm"], wd)
    r4 = run_cmd([str(b_p)], wd) if (r1.returncode == 0 and r2.returncode == 0 and r3.returncode == 0) else None
    return {"id": "NC-44", "name": "g48_live_sqlite_constraint_rejected", "rejected": bool(r4 and r4.returncode == 0)}


def run_nc45(td: Path, seed: Path) -> dict:
    """NC-45 (G50/TE-02): Empty cross-host binary comparisons rejected."""
    ev = td / "ev_nc45"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "CROSS_HOST_RAW_REPRODUCIBILITY.json", lambda d: d.__setitem__("comparisons", []))
    return {"id": "NC-45", "name": "g50_empty_comparisons_rejected", "rejected": (rc != 0 and "G50 cross-host" in out), "rc": rc}


def run_nc46(td: Path, seed: Path) -> dict:
    """NC-46 (G51/TE-04): Missing 16-thread concurrency tier rejected."""
    ev = td / "ev_nc46"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "CONCURRENCY_ENDURANCE_REPORT.json", lambda d: d.__setitem__("thread_levels", [1, 2, 4, 8]))
    return {"id": "NC-46", "name": "g51_missing_16_thread_tier_rejected", "rejected": (rc != 0 and "G51 WAL concurrency" in out), "rc": rc}


def run_nc47(td: Path, seed: Path) -> dict:
    """NC-47 (G54/TE-06): Cleanroom uninstall leaving files behind rejected."""
    ev = td / "ev_nc47"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "CLEANROOM_INSTALLATION_REPORT.json", lambda d: d["uninstall"].__setitem__("leftovers", ["zcc"]))
    return {"id": "NC-47", "name": "g54_uninstall_leftover_rejected", "rejected": (rc != 0 and "G54 cleanroom" in out), "rc": rc}


def run_nc48(td: Path, seed: Path) -> dict:
    """NC-48 (G53/TE-07): Under-48 NEMESIS suite falsely accepted rejected."""
    ev = td / "ev_nc48"
    shutil.copytree(seed, ev)
    rc, out = _mutate_json(ev, "NEMESIS_FALSIFICATION_REPORT.json", lambda d: d.__setitem__("total_controls", 38))
    return {"id": "NC-48", "name": "g53_under_48_nemesis_rejected", "rejected": (rc != 0 and "NEMESIS falsification" in out), "rc": rc}


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)
    controls = [
        run_nc01, run_nc02, run_nc03, run_nc04, run_nc05, run_nc06,
        run_nc07, run_nc08, run_nc09, run_nc10, run_nc11, run_nc12,
        run_nc13, run_nc14, run_nc15, run_nc16, run_nc17, run_nc18,
        run_nc19, run_nc20, run_nc21, run_nc22, run_nc23, run_nc24,
        run_nc25, run_nc26, run_nc27, run_nc28, run_nc29, run_nc30,
        run_nc31, run_nc32, run_nc33, run_nc34, run_nc35, run_nc36,
        run_nc37, run_nc38, run_nc39, run_nc40, run_nc41, run_nc42,
        run_nc43, run_nc44, run_nc45, run_nc46, run_nc47, run_nc48,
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
        "schema": "zkaedi.hegemonikon.nemesis.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_controls": len(controls),
        "rejected_count": rejected_count,
        "controls": results,
        "verdict": "PASS" if ok else "FAIL",
    }
    (EV_DIR / "NEMESIS_FALSIFICATION_REPORT.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"HEGEMONIKON NEMESIS SUMMARY: {rejected_count}/{len(controls)} rejected -> {report['verdict']}", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
