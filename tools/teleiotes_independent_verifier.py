#!/usr/bin/env python3
"""
ZKAEDI TELEIOTES OMEGA (G35-G44) -- Standalone Independent Qualification Verifier.

Strictly stdlib-only: never imports repo producer/adjudication modules, zero `assert` statements
(`python3 -O -B` safe). Verifies:
- 100% SHA256SUMS.txt coverage & zero private key leaks
- Ed25519 manifest signature via external OpenSSL (`ZKAEDI-SPHRAGIS-MANIFEST-V2`)
- G36 truthful provenance (no stale hardcoded refs/contracts, explicit DETACHED_HEAD classification)
- G35 current-generation binary & source capsule attribution
- G37 cross-host CI vs local ELF differential + build-id-disabled relink (`rc == 0`)
- G38 strict Win64 build + real native PE32+ execution parity
- G39 pristine Lua 5.4.6 (SHA-256 verified, 33/33 compiled unmodified, 3-way consensus)
- G40 x87 differential + writable ELF `.data`/`.rela.data`
- G41 real POSIX pthread conformance + zero-flag thread-safe pristine SQLite
- G43 exact swarm proof adjudication (PASS/HOLD/FAIL/ERROR/NOT_EXECUTED never conflated)
- KA-01..KA-09 closure including honest missing July seed 9234 source distinction
- G42/G44 strict HOLD enforcement & optional `--verify-outer` Ed25519 outer closure verification
- Optional `--cleanroom-repro` full cleanroom rebuild & fixed-point comparison
"""
from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

EXPECTED_TSV_SHA256 = "01eb459fd12b66fbd12e4879993677ef3453a4b46e6137325143293c1250575d"
EXPECTED_LUA_TGZ_SHA256 = "7d5ea1b9cb6aa0b59ca3dde1c6adcb57ef83a1ba8e5432c0ecd06bf439b3ad88"
INNER_DOMAIN_SEPARATOR = "ZKAEDI-SPHRAGIS-MANIFEST-V2"
OUTER_DOMAIN_SEPARATOR = "ZKAEDI-TELEIOTES-OUTER-CLOSURE-V1"
NON_CIRCULAR_EXCLUDED = {
    "SHA256SUMS.txt",
    "INDEPENDENT_VERIFICATION.json",
    "OUTER_CLOSURE_MANIFEST.json",
    "OUTER_CLOSURE_SIGNATURE.json",
    "FINAL_ATTESTATION.json",
}

REQUIRED_BASE_FILES = [
    "KA_FINDINGS_CLOSURE_MATRIX.json",
    "GATE_MATRIX.json",
    "WINDOWS_NATIVE_EXECUTION_REPORT.json",
    "PTHREAD_SEMANTIC_CONFORMANCE.json",
    "X87_DIFFERENTIAL_REPORT.json",
    "LUA_UPSTREAM_CONFORMANCE.json",
    "SQLITE_UPSTREAM_CONFORMANCE.json",
    "CROSS_HOST_ELF_DIFFERENTIAL.json",
    "SWARM_PROOF_ADJUDICATION.json",
    "BINARY_ATTRIBUTION_REPORT.json",
    "NEMESIS_FALSIFICATION_REPORT.json",
    "TERMINAL_ADJUDICATION.json",
    "HOSTED_CI_RECEIPT.json",
    "BOOTSTRAP_PROVENANCE.json",
    "QUALIFICATION_REPORT.md",
    "REPRODUCTION_INSTRUCTIONS.md",
    "qualification_signing_pub.pem",
    "signed_release_manifest/manifest.json",
    "signed_release_manifest/manifest.sig.json",
    "signed_release_manifest/provenance.intoto.json",
]

REQUIRED_OUTER_FILES = [
    "INDEPENDENT_VERIFICATION.json",
    "OUTER_CLOSURE_MANIFEST.json",
    "OUTER_CLOSURE_SIGNATURE.json",
    "FINAL_ATTESTATION.json",
]

PERMITTED_TERMINAL_VERDICTS = {
    "HOLD_EXTERNAL_AUTHORIZATION",
    "HOLD_INDEPENDENT_VERIFICATION",
    "HOLD_REPRODUCIBILITY",
    "HOLD_CORRECTNESS",
    "FAIL_QUALIFICATION",
    "PASS_QUALIFIED",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_sha256sums(ev_dir: Path) -> tuple[bool, dict]:
    sums_path = ev_dir / "SHA256SUMS.txt"
    if not sums_path.is_file():
        return False, {"error": "Missing SHA256SUMS.txt"}

    recorded: dict[str, str] = {}
    errors: list[str] = []
    for raw_line in sums_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", line)
        if not m:
            errors.append(f"Malformed SHA256SUMS line: {line}")
            continue
        digest, rel = m.group(1).lower(), m.group(2).replace("\\", "/")
        if rel.startswith("/") or ".." in Path(rel).parts:
            errors.append(f"Unsafe path in SHA256SUMS: {rel}")
            continue
        if rel in recorded:
            errors.append(f"Duplicate SHA256SUMS entry: {rel}")
        recorded[rel] = digest

    on_disk: set[str] = set()
    for p in sorted(ev_dir.rglob("*")):
        if p.is_symlink():
            errors.append(f"Symlink forbidden in evidence dir: {p}")
            continue
        if p.is_file():
            rel = p.relative_to(ev_dir).as_posix()
            if rel not in NON_CIRCULAR_EXCLUDED:
                on_disk.add(rel)

    missing_from_sums = sorted(on_disk - set(recorded.keys()))
    missing_from_disk = sorted(set(recorded.keys()) - on_disk)
    mismatches = []
    for rel, exp in recorded.items():
        if rel in on_disk:
            got = sha256_file(ev_dir / rel)
            if got != exp:
                mismatches.append({"path": rel, "expected": exp, "actual": got})

    ok = (not errors and not missing_from_sums and not missing_from_disk and not mismatches)
    return ok, {
        "files_hashed": len(recorded),
        "missing_from_sums": missing_from_sums,
        "missing_from_disk": missing_from_disk,
        "mismatches": mismatches,
        "parse_errors": errors,
    }


def scan_for_private_keys(paths: list[Path]) -> list[str]:
    hits = []
    priv_re = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
    for root in paths:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if p.is_file() and p.stat().st_size <= 2_000_000:
                try:
                    data = p.read_bytes()
                except OSError:
                    continue
                if priv_re.search(data):
                    hits.append(str(p))
    return hits


def openssl_verify_ed25519(pub_path: Path, message: bytes, sig_b64: str) -> tuple[bool, str, str]:
    ossl = shutil.which("openssl")
    if not ossl:
        return False, "", "openssl binary not found on PATH"
    try:
        sig_raw = base64.b64decode(sig_b64, validate=True)
    except Exception as exc:
        return False, ossl, f"Invalid base64 signature: {exc}"
    if len(sig_raw) != 64:
        return False, ossl, f"Invalid Ed25519 signature length: {len(sig_raw)}"
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        msg_f = td_p / "msg.bin"
        sig_f = td_p / "sig.bin"
        msg_f.write_bytes(message)
        sig_f.write_bytes(sig_raw)
        r = subprocess.run(
            [ossl, "pkeyutl", "-verify", "-pubin", "-inkey", str(pub_path),
             "-rawin", "-in", str(msg_f), "-sigfile", str(sig_f)],
            capture_output=True, text=True, timeout=15
        )
        if r.returncode != 0:
            return False, ossl, (r.stderr or r.stdout or "verify failed").strip()
        return True, ossl, "OK"


def verify_inner_manifest(ev_dir: Path, expected_commit: str) -> tuple[bool, dict]:
    pub_path = ev_dir / "qualification_signing_pub.pem"
    srm = ev_dir / "signed_release_manifest"
    man_path = srm / "manifest.json"
    sig_path = srm / "manifest.sig.json"
    prov_path = srm / "provenance.intoto.json"
    for req in (pub_path, man_path, sig_path, prov_path):
        if not req.is_file():
            return False, {"error": f"Missing signed manifest file: {req}"}

    manifest = json.loads(man_path.read_text(encoding="utf-8"))
    sig_env = json.loads(sig_path.read_text(encoding="utf-8"))
    prov = json.loads(prov_path.read_text(encoding="utf-8"))

    artifacts = manifest.get("artifacts", [])
    expected_bundle_hash = "sha256:" + hashlib.sha256(
        json.dumps(artifacts, sort_keys=True).encode("utf-8")
    ).hexdigest()
    if manifest.get("bundle_hash") != expected_bundle_hash:
        return False, {"error": "Inner bundle_hash mismatch"}
    if sig_env.get("manifest_sha256") != "sha256:" + sha256_file(man_path):
        return False, {"error": "Inner manifest_sha256 mismatch"}

    ext_p = prov.get("predicate", {}).get("buildDefinition", {}).get("externalParameters", {})
    git_ref = ext_p.get("git_ref", "")
    contract = ext_p.get("workload_contract_id", "")
    src_commit = ext_p.get("source_commit", "")
    git_ref_state = ext_p.get("git_ref_state", "")

    if not git_ref or git_ref == "refs/heads/sphragis/authentikos-provenance":
        return False, {"error": f"Stale or empty provenance git_ref rejected: {git_ref!r}"}
    if not contract or contract == "voxel-graveyard-ci-smoke-4pass-v1":
        return False, {"error": f"Stale or empty provenance workload_contract_id rejected: {contract!r}"}
    if expected_commit and src_commit != expected_commit:
        return False, {"error": f"Provenance source_commit mismatch: {src_commit} != {expected_commit}"}
    expected_state = "DETACHED_HEAD" if git_ref == "DETACHED_HEAD" else "BRANCH_OR_TAG"
    if git_ref_state != expected_state:
        return False, {"error": f"Invalid git_ref_state {git_ref_state!r} for git_ref {git_ref!r}"}

    canon = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    signing_msg = INNER_DOMAIN_SEPARATOR.encode("utf-8") + b"\n" + canon
    sig_ok, backend, err = openssl_verify_ed25519(pub_path, signing_msg, sig_env.get("signature_b64", ""))
    return sig_ok, {
        "verified": sig_ok,
        "backend": backend,
        "key_id": manifest.get("key_id"),
        "non_production_key": manifest.get("non_production_key"),
        "git_ref": git_ref,
        "git_ref_state": git_ref_state,
        "workload_contract_id": contract,
        "source_commit": src_commit,
        "error": err if not sig_ok else "",
    }


def verify_outer_closure(ev_dir: Path, closure_dir: Path, expected_commit: str) -> tuple[bool, dict]:
    man_p = ev_dir / "OUTER_CLOSURE_MANIFEST.json"
    sig_p = ev_dir / "OUTER_CLOSURE_SIGNATURE.json"
    att_p = ev_dir / "FINAL_ATTESTATION.json"
    pub_p = ev_dir / "qualification_signing_pub.pem"
    for req in (man_p, sig_p, att_p, pub_p):
        if not req.is_file():
            return False, {"error": f"Missing outer closure artifact: {req}"}

    man = json.loads(man_p.read_text(encoding="utf-8"))
    sig = json.loads(sig_p.read_text(encoding="utf-8"))
    att = json.loads(att_p.read_text(encoding="utf-8"))

    if man.get("qualified_commit") != expected_commit:
        return False, {"error": f"Outer manifest commit mismatch: {man.get('qualified_commit')} != {expected_commit}"}
    if sig.get("domain_separator") != OUTER_DOMAIN_SEPARATOR:
        return False, {"error": f"Invalid outer domain separator: {sig.get('domain_separator')!r}"}
    if sig.get("non_production_key") is not True or man.get("non_production_key") is not True:
        return False, {"error": "Outer closure must classify ephemeral test key as non_production_key=true"}

    # Verify every file digest bound in OUTER_CLOSURE_MANIFEST.json
    file_checks = []
    for entry in man.get("bound_artifacts", []):
        rel = entry.get("path", "")
        scope = entry.get("scope", "evidence")
        exp_sha = entry.get("sha256", "")
        exp_size = entry.get("size_bytes")
        base_dir = closure_dir if scope == "closure" else ev_dir
        target = base_dir / rel
        if not target.is_file():
            return False, {"error": f"Outer bound artifact missing: {scope}:{rel}"}
        got_sha = sha256_file(target)
        got_size = target.stat().st_size
        if got_sha != exp_sha or (exp_size is not None and got_size != exp_size):
            return False, {"error": f"Outer bound artifact mismatch on {rel}: got sha={got_sha} size={got_size}"}
        file_checks.append(rel)

    canon = json.dumps(man, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    msg = OUTER_DOMAIN_SEPARATOR.encode("utf-8") + b"\n" + canon
    if sig.get("manifest_sha256") != sha256_file(man_p):
        return False, {"error": "Outer signature manifest_sha256 mismatch"}
    if sig.get("manifest_canonical_sha256") != hashlib.sha256(canon).hexdigest():
        return False, {"error": "Outer signature manifest_canonical_sha256 mismatch"}

    ok, backend, err = openssl_verify_ed25519(pub_p, msg, sig.get("signature_b64", ""))
    if not ok:
        return False, {"error": f"Outer Ed25519 signature verification failed: {err}"}

    if att.get("outer_manifest_sha256") != sha256_file(man_p):
        return False, {"error": "FINAL_ATTESTATION outer_manifest_sha256 mismatch"}
    if att.get("outer_signature_sha256") != sha256_file(sig_p):
        return False, {"error": "FINAL_ATTESTATION outer_signature_sha256 mismatch"}
    if att.get("overall_verdict") != "HOLD_EXTERNAL_AUTHORIZATION":
        return False, {"error": f"FINAL_ATTESTATION verdict unexpected: {att.get('overall_verdict')!r}"}

    return True, {
        "verified": True,
        "backend": backend,
        "key_id": sig.get("key_id"),
        "domain_separator": OUTER_DOMAIN_SEPARATOR,
        "bound_artifacts_checked": len(file_checks),
    }


def run_cleanroom_repro(repo_root: Path, src_tarball: Path, ref_hashes: dict) -> dict:
    if not src_tarball.is_file():
        return {"status": "FAIL", "error": f"Missing source tarball: {src_tarball}"}
    cr_dir = Path("/tmp/zcc_teleiotes_cleanroom")
    if cr_dir.exists():
        shutil.rmtree(cr_dir, ignore_errors=True)
    cr_dir.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(src_tarball, "r:gz") as tf:
            tf.extractall(cr_dir)
        r_mk = subprocess.run(
            ["make", "-j8", "codegen-strict", "all", "STRICT_WARNINGS=1"],
            cwd=str(cr_dir), capture_output=True, text=True, timeout=240
        )
        r_sh = subprocess.run(
            ["make", "zcc2", "zcc3"],
            cwd=str(cr_dir), capture_output=True, text=True, timeout=240
        )
        sh_s_eq = (
            (cr_dir / "zcc2.s").is_file()
            and (cr_dir / "zcc3.s").is_file()
            and sha256_file(cr_dir / "zcc2.s") == sha256_file(cr_dir / "zcc3.s")
        )
        sh_b_eq = (
            (cr_dir / "zcc2").is_file()
            and (cr_dir / "zcc3").is_file()
            and sha256_file(cr_dir / "zcc2") == sha256_file(cr_dir / "zcc3")
        )
        got = {
            name: (sha256_file(cr_dir / name) if (cr_dir / name).is_file() else None)
            for name in ("zcc", "zcc-opt", "zcc-verify", "zcc2", "zcc3", "zcc2.s", "zcc3.s")
        }
        matches = {
            name: (got[name] == ref_hashes.get(name, {}).get("sha256"))
            for name in ("zcc", "zcc-opt", "zcc-verify", "zcc2.s", "zcc3.s")
            if ref_hashes.get(name, {}).get("sha256")
        }
        ok = (
            r_mk.returncode == 0
            and r_sh.returncode == 0
            and sh_s_eq
            and sh_b_eq
            and all(matches.values())
        )
        return {
            "status": "PASS" if ok else "FAIL",
            "source_tarball": str(src_tarball),
            "source_tarball_sha256": sha256_file(src_tarball),
            "build_rc": r_mk.returncode,
            "selfhost_rc": r_sh.returncode,
            "zcc2s_eq_zcc3s": sh_s_eq,
            "zcc2_eq_zcc3": sh_b_eq,
            "artifact_sha256s": got,
            "matches_attribution_report": matches,
        }
    finally:
        shutil.rmtree(cr_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="ZKAEDI TELEIOTES OMEGA Standalone Independent Verifier")
    ap.add_argument("--repo-root", default=".", help="Worktree root")
    ap.add_argument("--evidence-dir", default="evidence/teleiotes_omega", help="Evidence directory")
    ap.add_argument("--closure-dir", default="evidence/teleiotes_omega_closure", help="Sibling closure capsules directory")
    ap.add_argument("--verify-outer", action="store_true", help="Also verify OUTER_CLOSURE_MANIFEST/SIGNATURE and FINAL_ATTESTATION")
    ap.add_argument("--cleanroom-repro", action="store_true", help="Extract source tarball in /tmp and verify cleanroom build + fixed point")
    ap.add_argument("--write-receipt", default="", help="Optional path to write INDEPENDENT_VERIFICATION.json")
    args = ap.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    ev_dir = Path(args.evidence_dir)
    if not ev_dir.is_absolute():
        ev_dir = repo_root / ev_dir
    ev_dir = ev_dir.resolve()
    closure_dir = Path(args.closure_dir)
    if not closure_dir.is_absolute():
        closure_dir = repo_root / closure_dir
    closure_dir = closure_dir.resolve()

    failures: list[str] = []

    req_list = list(REQUIRED_BASE_FILES)
    if args.verify_outer:
        req_list += REQUIRED_OUTER_FILES
    missing_req = [r for r in req_list if not (ev_dir / r).is_file()]
    if missing_req:
        failures.append(f"Missing required evidence files: {missing_req}")

    sums_ok, sums_detail = verify_sha256sums(ev_dir)
    if not sums_ok:
        failures.append(f"SHA256SUMS verification failed: {sums_detail}")

    leaked = scan_for_private_keys([ev_dir, closure_dir, repo_root / "release_artifacts"])
    if leaked:
        failures.append(f"Private key material detected: {leaked}")

    tsv_path = repo_root / "BOOTSTRAP_BASELINES.tsv"
    tsv_sha = sha256_file(tsv_path) if tsv_path.is_file() else ""
    tsv_ok = (tsv_sha == EXPECTED_TSV_SHA256)
    if not tsv_ok:
        failures.append(f"BOOTSTRAP_BASELINES.tsv mutated! actual={tsv_sha}")

    def lj(name: str) -> dict:
        p = ev_dir / name
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}

    ka_r = lj("KA_FINDINGS_CLOSURE_MATRIX.json")
    gate_r = lj("GATE_MATRIX.json")
    win_r = lj("WINDOWS_NATIVE_EXECUTION_REPORT.json")
    pth_r = lj("PTHREAD_SEMANTIC_CONFORMANCE.json")
    x87_r = lj("X87_DIFFERENTIAL_REPORT.json")
    lua_r = lj("LUA_UPSTREAM_CONFORMANCE.json")
    sql_r = lj("SQLITE_UPSTREAM_CONFORMANCE.json")
    elf_r = lj("CROSS_HOST_ELF_DIFFERENTIAL.json")
    swm_r = lj("SWARM_PROOF_ADJUDICATION.json")
    bin_r = lj("BINARY_ATTRIBUTION_REPORT.json")
    nem_r = lj("NEMESIS_FALSIFICATION_REPORT.json")
    term_r = lj("TERMINAL_ADJUDICATION.json")
    ci_r = lj("HOSTED_CI_RECEIPT.json")
    boot_r = lj("BOOTSTRAP_PROVENANCE.json")

    q_commit = term_r.get("qualified_commit", "")
    if not q_commit or len(q_commit) != 40:
        failures.append(f"Missing/invalid qualified_commit: {q_commit!r}")

    sig_ok, sig_detail = verify_inner_manifest(ev_dir, q_commit)
    if not sig_ok:
        failures.append(f"Inner Ed25519 manifest/provenance verification failed: {sig_detail}")

    # G35 current-generation binary attribution (never predecessor July/Katholikotes)
    if "1784295143" in str(boot_r.get("generation_id", "")) or str(boot_r.get("generated_utc", "")).startswith("2026-07"):
        failures.append("Historical July generation substituted into BOOTSTRAP_PROVENANCE.json")
    bin_artifacts = bin_r.get("artifacts", {})
    req_bin_names = ("zcc", "zcc-opt", "zcc-verify", "zcc2", "zcc3", "zcc2.s", "zcc3.s", "zcc2.o", "zcc3.o", "zcc2.norm", "zcc3.norm")
    if (
        bin_r.get("verdict") != "PASS"
        or bin_r.get("qualified_commit") != q_commit
        or bin_r.get("predecessor_commit") == q_commit
        or any(not bin_artifacts.get(k, {}).get("sha256") for k in req_bin_names)
    ):
        failures.append("G35 binary attribution incomplete or points to predecessor generation")

    cap_rel = bin_r.get("binary_capsule_filename", "")
    src_rel = bin_r.get("source_capsule_filename", "")
    cap_path = closure_dir / cap_rel if cap_rel else Path("")
    src_path = closure_dir / src_rel if src_rel else Path("")
    if not cap_rel or not cap_path.is_file():
        failures.append(f"G35 current-generation binary capsule missing: {cap_path}")
    elif sha256_file(cap_path) != bin_r.get("binary_capsule_sha256"):
        failures.append("G35 binary capsule SHA-256 mismatch")
    else:
        with tarfile.open(cap_path, "r:gz") as tf:
            names = set(tf.getnames())
            missing_caps = [k for k in req_bin_names if k not in names]
            if missing_caps:
                failures.append(f"G35 binary capsule missing members: {missing_caps}")

    if not src_rel or not src_path.is_file():
        failures.append(f"G35 source capsule missing: {src_path}")
    elif sha256_file(src_path) != bin_r.get("source_capsule_sha256"):
        failures.append("G35 source capsule SHA-256 mismatch")

    # G37 Cross-host ELF differential + build-id-disabled relink
    relink = elf_r.get("build_id_none_relink", {})
    ci_comp = elf_r.get("ci_vs_local_zcc2", {})
    if (
        elf_r.get("verdict") != "PASS"
        or relink.get("rc_a") != 0
        or relink.get("rc_b") != 0
        or not relink.get("relink_bytes_equal")
        or not ci_comp.get("ci_zcc2_downloaded")
        or not ci_comp.get("section_comparison")
    ):
        failures.append("G37 cross-host ELF differential or build-id-none relink incomplete/failed")

    # G38 Windows native execution
    if (
        win_r.get("verdict") != "PASS"
        or win_r.get("strict_cross_build", {}).get("zcc_exe_rc") != 0
        or win_r.get("hosted_windows_ci", {}).get("zcc") != "PASS_STRICT_WARNINGS_1"
        or win_r.get("hosted_windows_ci", {}).get("zcc_native_execution") != "PASS"
        or not win_r.get("hosted_windows_ci", {}).get("native_exec_cases")
    ):
        failures.append("G38 native Windows strict build or real execution missing/failed")

    # G39 Pristine Lua 5.4.6
    if (
        lua_r.get("verdict") != "PASS"
        or lua_r.get("classification_label") != "PRISTINE_UNMODIFIED_UPSTREAM"
        or lua_r.get("upstream_source_modified") is not False
        or lua_r.get("tarball_sha256_actual") != EXPECTED_LUA_TGZ_SHA256
        or lua_r.get("c_files_compiled") != 33
        or lua_r.get("zcc_compile_pass_count") != 33
        or lua_r.get("all_3way_consensus") is not True
    ):
        failures.append("G39 pristine Lua 5.4.6 qualification invalid or modified")

    # G40 x87
    if x87_r.get("verdict") != "PASS":
        failures.append("G40 x87 differential report verdict != PASS")

    # G41 pthread + SQLite
    if (
        pth_r.get("verdict") != "PASS"
        or pth_r.get("dummy_stubs_used") is not False
        or not pth_r.get("all_3way_consensus")
    ):
        failures.append("G41 pthread semantic conformance failed or uses dummy stubs")
    if (
        sql_r.get("verdict") != "PASS"
        or sql_r.get("classification_label") != "PRISTINE_UNMODIFIED_UPSTREAM"
        or sql_r.get("zero_flag_build") is not True
        or not sql_r.get("multithreaded_test", {}).get("consensus")
    ):
        failures.append("G41 zero-flag thread-safe SQLite conformance failed")

    # G43 Swarm proof adjudication
    sw_counts = swm_r.get("counts", {})
    req_sw_keys = ("PASS", "HOLD", "FAIL", "ERROR", "NOT_EXECUTED")
    if (
        swm_r.get("verdict") != "PASS"
        or any(k not in sw_counts or not isinstance(sw_counts[k], int) for k in req_sw_keys)
        or sum(sw_counts[k] for k in req_sw_keys) != swm_r.get("total_rows", -1)
        or swm_r.get("total_rows", 0) <= 0
        or swm_r.get("hold_conflated_as_pass") is not False
    ):
        failures.append("G43 swarm proof adjudication missing explicit PASS/HOLD/FAIL/ERROR/NOT_EXECUTED counts or conflated HOLD")

    # KA-01..KA-09 findings closure + honest KA-09 missing historical seed 9234 source
    ka_map = ka_r.get("findings", {})
    if any(f"KA-0{i}" not in ka_map for i in range(1, 10)):
        failures.append("KA_FINDINGS_CLOSURE_MATRIX missing KA-01..KA-09 entries")
    ka09 = ka_map.get("KA-09", {})
    if ka09.get("original_july_seed_9234_source_recovered") is not False or not ka09.get("regenerated_fixtures_distinct_from_original"):
        failures.append("KA-09 must explicitly record that original July seed 9234 source was not recovered and distinguish regenerated fixtures")

    # Negative controls & commit alignment
    if (
        nem_r.get("verdict") != "PASS"
        or nem_r.get("total_controls", 0) < 38
        or nem_r.get("rejected_count") != nem_r.get("total_controls")
    ):
        failures.append(f"NEMESIS suite incomplete: {nem_r.get('rejected_count')}/{nem_r.get('total_controls')}")

    if boot_r.get("source_commit") != q_commit or ci_r.get("qualified_commit") != q_commit:
        failures.append("Commit mismatch across TERMINAL_ADJUDICATION / BOOTSTRAP_PROVENANCE / HOSTED_CI_RECEIPT")

    gates_map = gate_r.get("gates", {})
    if gates_map.get("G42", {}).get("status") != "HOLD" or gates_map.get("G44", {}).get("status") != "HOLD":
        failures.append("G42 and G44 MUST remain HOLD without independent human signoff and production key ceremony")

    claimed_verdict = term_r.get("overall_verdict", "")
    if claimed_verdict not in PERMITTED_TERMINAL_VERDICTS:
        failures.append(f"Invalid overall_verdict: {claimed_verdict!r}")
    if claimed_verdict == "PASS_QUALIFIED":
        failures.append("Inflated PASS_QUALIFIED rejected while G42/G44 remain HOLD")

    outer_detail = {"verified": "NOT_REQUESTED"}
    if args.verify_outer:
        o_ok, outer_detail = verify_outer_closure(ev_dir, closure_dir, q_commit)
        if not o_ok:
            failures.append(f"Outer closure verification failed: {outer_detail}")

    cr_res = {"status": "NOT_EXECUTED"}
    if args.cleanroom_repro:
        cr_res = run_cleanroom_repro(repo_root, src_path, bin_artifacts)
        if cr_res.get("status") != "PASS":
            failures.append(f"Cleanroom reproduction failed: {cr_res}")

    verdict = "PASS_EVIDENCE_INTEGRITY_HOLD_EXTERNAL_AUTHORIZATION" if not failures else "FAIL_QUALIFICATION"
    receipt = {
        "schema": "zkaedi.teleiotes.independent_verification.v1",
        "verified_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "runtime": f"Python {sys.version.split()[0]} on {sys.platform}",
        "qualified_commit": q_commit,
        "sha256sums": sums_detail,
        "leaked_private_keys": leaked,
        "historical_tsv_preserved": {"sha256": tsv_sha, "unchanged": tsv_ok},
        "inner_ed25519_verification": sig_detail,
        "outer_closure_verification": outer_detail,
        "cleanroom_reproduction": cr_res,
        "claimed_overall_verdict": claimed_verdict,
        "failures": failures,
        "verdict": verdict,
    }

    if args.write_receipt:
        wp = Path(args.write_receipt)
        if not wp.is_absolute():
            wp = repo_root / wp
        wp.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    print(f"TELEIOTES_VERIFIER_VERDICT={verdict} failures={len(failures)} hashed={sums_detail.get('files_hashed', 0)}", flush=True)
    for fl in failures:
        print("  FAIL:", fl, flush=True)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
