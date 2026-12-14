#!/usr/bin/env python3
"""
ZKAEDI HEGEMONIKON OMEGA (G45-G54) -- Standalone Independent Qualification Verifier (G53).

Strictly stdlib-only: never imports repo producer/adjudication modules, zero `assert` statements
(`python3 -O -B` safe). Supports:
- Full independent verification of G45..G54 evidence receipts, SHA256SUMS.txt (100% non-circular
  coverage), zero private key leaks, TE-01..TE-07 closures, and strict HOLD_EXTERNAL_AUTHORIZATION.
- `--replay-workloads` (+ `--write-receipt <path>`): independently compiles and executes genuine
  C99, 80-bit x87 SysV `long double`, unmodified Lua 5.4.6, and unmodified SQLite 3.45.0 WAL
  workloads directly using the local compiler/tarballs, checking exact oracle parity.
- `--verify-outer`: verifies OUTER_CLOSURE_MANIFEST.json, OUTER_CLOSURE_SIGNATURE.json
  (`ZKAEDI-HEGEMONIKON-OUTER-CLOSURE-V1` Ed25519 via OpenSSL), FINAL_ATTESTATION.json, and all
  three delivery capsules (minimal_src, upstream_deps, binaries).
"""
from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path

OUTER_DOMAIN_SEPARATOR = "ZKAEDI-HEGEMONIKON-OUTER-CLOSURE-V1"
EXPECTED_LUA_SRC_SHA256 = "7d5ea1b9cb6aa0b59ca3dde1c6adcb57ef83a1ba8e5432c0ecd06bf439b3ad88"
EXPECTED_LUA_TESTS_SHA256 = "63ed5f5bcfd15dfd2f72e04c2f8c10585bb8de9e558df62b335cb9e5c1a4ef34"
EXPECTED_SQLITE_AMAL_SHA256 = "bde30d13ebdf84926ddd5e8b6df145be03a577a48fd075a087a5dd815bcdf740"
EXPECTED_SQLITE_SRC_SHA256 = "14dc2db487e8563ce286a38949042cb1e87ca66d872d5ea43c76391004941fe2"
EXPECTED_TSV_SHA256 = "01eb459fd12b66fbd12e4879993677ef3453a4b46e6137325143293c1250575d"

NON_CIRCULAR_EXCLUDED = {
    "SHA256SUMS.txt",
    "INDEPENDENT_VERIFICATION.json",
    "OUTER_CLOSURE_MANIFEST.json",
    "OUTER_CLOSURE_SIGNATURE.json",
    "FINAL_ATTESTATION.json",
}

REQUIRED_BASE_FILES = [
    "DISTRIBUTION_HYGIENE_REPORT.json",
    "GIT_TREE_ATTRIBUTION.json",
    "SOURCE_DISTRIBUTION_INVENTORY.json",
    "UPSTREAM_DEPENDENCY_MANIFEST.json",
    "LONG_DOUBLE_ABI_CONFORMANCE.json",
    "LUA_OFFICIAL_CONFORMANCE.json",
    "SQLITE_OFFICIAL_CONFORMANCE.json",
    "CONCURRENCY_ENDURANCE_REPORT.json",
    "CLEANROOM_INSTALLATION_REPORT.json",
    "G50_LOCAL_PINNED_RECEIPT.json",
    "CROSS_HOST_RAW_REPRODUCIBILITY.json",
    "INDEPENDENT_WORKLOAD_REPLAY.json",
    "NEMESIS_FALSIFICATION_REPORT.json",
    "TE_FINDINGS_CLOSURE_MATRIX.json",
    "GATE_MATRIX.json",
    "TERMINAL_ADJUDICATION.json",
    "SBOM.json",
    "qualification_signing_pub.pem",
]

REQUIRED_OUTER_FILES = [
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
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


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


def _run_three_workloads(zcc_bin: Path, lua_src: Path, amal: Path, tmp: Path, timeout: int = 120) -> list[dict]:
    cases = []

    # Case 1: Independent C99 + 80-bit x87 SysV long double oracle
    ld_c = tmp / "ld_replay.c"
    ld_c.write_text(
        "#include <stdio.h>\n"
        "#include <stdalign.h>\n"
        "long double sum_mix(long double a, long double b) { return (a * 3.0L + b) / 7.0L; }\n"
        "int main(void) {\n"
        "  long double r = sum_mix(1.0L / 3.0L, 1.0L / 5.0L);\n"
        "  unsigned char *p = (unsigned char *)&r;\n"
        "  printf(\"SZ=%zu AL=%zu HEX=\", sizeof(long double), alignof(long double));\n"
        "  for (int i = 0; i < 10; i++) printf(\"%02x\", p[i]);\n"
        "  printf(\"\\nVAL=%.18Lf\\n\", r);\n"
        "  return 0;\n"
        "}\n",
        encoding="utf-8",
    )
    z_obj = tmp / "ld_zcc.o"
    z_bin = tmp / "ld_zcc"
    g_bin = tmp / "ld_gcc"
    r_zc = subprocess.run([str(zcc_bin), "-c", str(ld_c), "-o", str(z_obj)], cwd=str(tmp), capture_output=True, text=True, timeout=60)
    r_zl = subprocess.run(["gcc", "-no-pie", str(z_obj), "-o", str(z_bin), "-lm"], cwd=str(tmp), capture_output=True, text=True, timeout=60) if r_zc.returncode == 0 else r_zc
    r_gc = subprocess.run(["gcc", "-O2", str(ld_c), "-o", str(g_bin)], cwd=str(tmp), capture_output=True, text=True, timeout=60)
    if r_zc.returncode != 0 or r_zl.returncode != 0 or r_gc.returncode != 0:
        raise RuntimeError(f"Replay compile failed: zcc={r_zc.returncode} zl={r_zl.returncode} gcc={r_gc.returncode}")
    rz = subprocess.run([str(z_bin)], capture_output=True, text=True, timeout=30)
    rg = subprocess.run([str(g_bin)], capture_output=True, text=True, timeout=30)
    ld_ok = (rz.returncode == 0 and rg.returncode == 0 and rz.stdout == rg.stdout and "SZ=16 AL=16" in rz.stdout)
    cases.append({
        "id": "replay_c99_x87_long_double_80bit",
        "pass": ld_ok,
        "zcc_stdout": rz.stdout.strip(),
        "gcc_stdout": rg.stdout.strip(),
    })

    # Case 2: Unmodified Lua 5.4.6 arithmetic + coroutine + 64-bit integer replay
    lua_c_files = sorted(p for p in lua_src.glob("*.c") if p.name != "luac.c")
    if len(lua_c_files) != 33:
        raise RuntimeError(f"Expected 33 Lua runtime .c files (excluding luac.c), got {len(lua_c_files)}")
    lua_objs = []
    lua_obj_dir = tmp / "lua_objs"
    lua_obj_dir.mkdir(parents=True, exist_ok=True)
    for cf in lua_c_files:
        ob = lua_obj_dir / (cf.stem + ".o")
        rc_obj = subprocess.run([str(zcc_bin), "-DLUA_USE_POSIX", f"-I{lua_src}", "-c", str(cf), "-o", str(ob)],
                                cwd=str(tmp), capture_output=True, text=True, timeout=60)
        if rc_obj.returncode != 0:
            raise RuntimeError(f"Lua compile failed on {cf.name}: {rc_obj.stdout[-300:]} {rc_obj.stderr[-300:]}")
        lua_objs.append(str(ob))
    lua_bin = tmp / "lua_replay"
    rc_ll = subprocess.run(["gcc", "-no-pie", *lua_objs, "-o", str(lua_bin), "-lm", "-ldl"],
                           cwd=str(tmp), capture_output=True, text=True, timeout=60)
    if rc_ll.returncode != 0:
        raise RuntimeError(f"Lua link failed: {rc_ll.stderr}")
    lua_script = (
        "local co = coroutine.create(function(a) for i=1,5 do a = a + i; coroutine.yield(a) end return a end)\n"
        "local outs = {}\n"
        "for i=1,5 do local ok, v = coroutine.resume(co, i == 1 and 100 or nil); table.insert(outs, v) end\n"
        "print(math.maxinteger // 10, string.format('%d:%d', outs[1], outs[5]))\n"
    )
    rl = subprocess.run([str(lua_bin), "-e", lua_script], capture_output=True, text=True, timeout=30)
    want_lua = f"{(2**63 - 1) // 10}\t101:115"
    lua_ok = (rl.returncode == 0 and rl.stdout.strip() == want_lua)
    cases.append({
        "id": "replay_lua_5_4_6_coroutines_int64",
        "pass": lua_ok,
        "stdout": rl.stdout.strip(),
        "expected": want_lua,
    })

    # Case 3: Unmodified SQLite 3.45.0 WAL + recursive CTE + trigger replay
    sq_o = tmp / "sqlite3.o"
    sh_o = tmp / "shell.o"
    sq_bin = tmp / "sqlite3_replay"
    for src_name, dst_o in [("sqlite3.c", sq_o), ("shell.c", sh_o)]:
        rc_s = subprocess.run([str(zcc_bin), "-DSQLITE_THREADSAFE=1", f"-I{amal}", "-c", str(amal / src_name), "-o", str(dst_o)],
                              cwd=str(tmp), capture_output=True, text=True, timeout=timeout)
        if rc_s.returncode != 0:
            raise RuntimeError(f"SQLite compile failed on {src_name}: rc={rc_s.returncode} {rc_s.stdout[-300:]} {rc_s.stderr[-300:]}")
    rc_sl = subprocess.run(["gcc", "-no-pie", str(sq_o), str(sh_o), "-o", str(sq_bin), "-lpthread", "-ldl", "-lm"],
                           cwd=str(tmp), capture_output=True, text=True, timeout=60)
    if rc_sl.returncode != 0:
        raise RuntimeError(f"SQLite link failed: {rc_sl.stderr}")
    db_f = tmp / "replay.db"
    sql_in = (
        "PRAGMA journal_mode=WAL;\n"
        "CREATE TABLE t(x INT);\n"
        "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r WHERE n<10) INSERT INTO t SELECT n*n FROM r;\n"
        "SELECT sqlite_version(), COUNT(*), SUM(x) FROM t;\n"
    )
    rsq = subprocess.run([str(sq_bin), str(db_f)], input=sql_in, capture_output=True, text=True, timeout=30)
    sq_ok = (rsq.returncode == 0 and "3.45.0|10|385" in rsq.stdout)
    cases.append({
        "id": "replay_sqlite_3_45_0_wal_cte",
        "pass": sq_ok,
        "stdout": rsq.stdout.strip(),
        "expected_substring": "3.45.0|10|385",
    })
    return cases


def replay_independent_workloads(repo_root: Path, timeout: int = 120) -> dict:
    """G53: Re-execute real ZCC workloads from scratch against independent oracles."""
    zcc = repo_root / "zcc"
    if not zcc.is_file():
        return {"verdict": "FAIL", "error": f"Compiler binary missing: {zcc}"}

    t0 = time.monotonic()
    lua_src = repo_root / "third_party" / "upstream_deps" / "lua-5.4.6" / "src"
    amal = repo_root / "third_party" / "upstream_deps" / "sqlite-amalgamation-3450000"
    try:
        with tempfile.TemporaryDirectory(prefix="zcc_g53_replay_") as tmp_str:
            cases = _run_three_workloads(zcc, lua_src, amal, Path(tmp_str), timeout=timeout)
    except Exception as exc:
        return {"verdict": "FAIL", "error": str(exc)}

    all_pass = all(c["pass"] for c in cases)
    return {
        "schema": "zkaedi.hegemonikon.independent_replay.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_s": round(time.monotonic() - t0, 3),
        "cases_total": len(cases),
        "cases_passed": sum(1 for c in cases if c["pass"]),
        "cases": cases,
        "verdict": "PASS" if all_pass else "FAIL",
    }


def cleanroom_replay_from_capsules(src_cap: Path, src_sha: str, deps_cap: Path, deps_sha: str, timeout: int = 240) -> dict:
    """HG-03: Authenticate both capsules, extract fresh source + deps, build zcc from scratch, and replay live workloads."""
    t0 = time.monotonic()
    got_src_sha = sha256_file(src_cap)
    got_deps_sha = sha256_file(deps_cap)
    if got_src_sha != src_sha:
        return {"verdict": "FAIL", "error": f"Source capsule SHA-256 mismatch: {got_src_sha} != {src_sha}"}
    if got_deps_sha != deps_sha:
        return {"verdict": "FAIL", "error": f"Upstream deps capsule SHA-256 mismatch: {got_deps_sha} != {deps_sha}"}

    with tempfile.TemporaryDirectory(prefix="zcc_hg03_cleanroom_") as tmp_str:
        tmp = Path(tmp_str)
        src_dir = tmp / "clean_src"
        deps_dir = tmp / "deps"
        work_dir = tmp / "work"
        src_dir.mkdir(parents=True, exist_ok=True)
        deps_dir.mkdir(parents=True, exist_ok=True)
        work_dir.mkdir(parents=True, exist_ok=True)

        src_files = 0
        with tarfile.open(src_cap, "r:gz") as tf:
            for m in tf.getmembers():
                if not m.isfile():
                    continue
                rel = m.name[2:] if m.name.startswith("./") else m.name
                out_p = src_dir / rel
                out_p.parent.mkdir(parents=True, exist_ok=True)
                fobj = tf.extractfile(m)
                out_p.write_bytes(fobj.read() if fobj else b"")
                os.chmod(out_p, 0o755 if (m.mode & 0o111) else 0o644)
                src_files += 1

        with tarfile.open(deps_cap, "r:gz") as tf:
            for m in tf.getmembers():
                if not m.isfile():
                    continue
                rel = m.name[2:] if m.name.startswith("./") else m.name
                out_p = deps_dir / rel
                out_p.parent.mkdir(parents=True, exist_ok=True)
                fobj = tf.extractfile(m)
                out_p.write_bytes(fobj.read() if fobj else b"")

        lua_tgz = deps_dir / "upstream_deps" / "lua-5.4.6.tar.gz"
        sq_zip = deps_dir / "upstream_deps" / "sqlite-amalgamation-3450000.zip"
        if sha256_file(lua_tgz) != EXPECTED_LUA_SRC_SHA256:
            return {"verdict": "FAIL", "error": "Extracted nested lua-5.4.6.tar.gz SHA-256 mismatch"}
        if sha256_file(sq_zip) != EXPECTED_SQLITE_AMAL_SHA256:
            return {"verdict": "FAIL", "error": "Extracted nested sqlite-amalgamation-3450000.zip SHA-256 mismatch"}

        up_ext = deps_dir / "extracted"
        up_ext.mkdir(parents=True, exist_ok=True)
        with tarfile.open(lua_tgz, "r:gz") as ltf:
            ltf.extractall(up_ext)
        with zipfile.ZipFile(sq_zip, "r") as szf:
            szf.extractall(up_ext)

        r_build = subprocess.run(
            ["make", "-j8", "codegen-strict", "all", "STRICT_WARNINGS=1"],
            cwd=str(src_dir), capture_output=True, text=True, timeout=timeout,
        )
        if r_build.returncode != 0:
            return {"verdict": "FAIL", "error": f"Cleanroom zcc build failed: {r_build.stderr}"}

        zcc_fresh = src_dir / "zcc"
        zcc_sha = sha256_file(zcc_fresh)
        lua_src = up_ext / "lua-5.4.6" / "src"
        amal = up_ext / "sqlite-amalgamation-3450000"
        cases = _run_three_workloads(zcc_fresh, lua_src, amal, work_dir, timeout=120)

    all_pass = all(c["pass"] for c in cases)
    return {
        "schema": "zkaedi.hegemonikon.hg03.unified_cleanroom_replay.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_capsule": src_cap.name,
        "source_capsule_sha256": got_src_sha,
        "source_files_extracted": src_files,
        "deps_capsule": deps_cap.name,
        "deps_capsule_sha256": got_deps_sha,
        "fresh_zcc_sha256": zcc_sha,
        "elapsed_s": round(time.monotonic() - t0, 3),
        "cases_total": len(cases),
        "cases_passed": sum(1 for c in cases if c["pass"]),
        "cases": cases,
        "verdict": "PASS" if all_pass else "FAIL",
    }


def verify_capsules(repo_root: Path, closure_dir: Path, inv: dict, dep: dict, rep_bin: dict) -> list[str]:
    failures: list[str] = []
    src_cap_name = inv.get("minimal_source_capsule", {}).get("filename", "")
    dep_cap_name = dep.get("upstream_capsule", {}).get("filename", "")
    bin_cap_name = rep_bin.get("binary_capsule_filename", "")

    for label, name, exp_sha in [
        ("minimal_src", src_cap_name, inv.get("minimal_source_capsule", {}).get("sha256", "")),
        ("upstream_deps", dep_cap_name, dep.get("upstream_capsule", {}).get("sha256", "")),
        ("binaries", bin_cap_name, rep_bin.get("binary_capsule_sha256", "")),
    ]:
        if not name or not exp_sha:
            failures.append(f"Missing {label} capsule metadata")
            continue
        p = closure_dir / name
        if not p.is_file():
            failures.append(f"Missing {label} capsule on disk: {p}")
            continue
        if sha256_file(p) != exp_sha:
            failures.append(f"{label} capsule SHA-256 mismatch")

    if src_cap_name and (closure_dir / src_cap_name).is_file():
        with tarfile.open(closure_dir / src_cap_name, "r:gz") as tf:
            bad = [n for n in tf.getnames() if ".wrangler" in n or n.startswith("evidence/") or "/evidence/" in n or "/third_party/" in n]
            if bad:
                failures.append(f"Minimal source capsule contains excluded artifacts: {bad[:5]}")

    if bin_cap_name and (closure_dir / bin_cap_name).is_file():
        with tarfile.open(closure_dir / bin_cap_name, "r:gz") as tf:
            names = set(tf.getnames())
            req = {"zcc", "zcc-opt", "zcc-verify", "zcc2", "zcc3", "zcc2.s", "zcc3.s"}
            miss = sorted(req - names)
            if miss:
                failures.append(f"Binary capsule missing required members: {miss}")
    return failures


def verify_outer_closure(ev_dir: Path, closure_dir: Path, expected_commit: str) -> tuple[bool, dict]:
    man_p = ev_dir / "OUTER_CLOSURE_MANIFEST.json"
    sig_p = ev_dir / "OUTER_CLOSURE_SIGNATURE.json"
    att_p = ev_dir / "FINAL_ATTESTATION.json"
    pub_p = ev_dir / "qualification_signing_pub.pem"
    for req in (man_p, sig_p, att_p, pub_p):
        if not req.is_file():
            return False, {"error": f"Missing outer closure artifact: {req}"}

    man = load_json(man_p)
    sig = load_json(sig_p)
    att = load_json(att_p)

    if man.get("qualified_commit") != expected_commit:
        return False, {"error": f"Outer manifest commit mismatch: {man.get('qualified_commit')} != {expected_commit}"}
    if sig.get("domain_separator") != OUTER_DOMAIN_SEPARATOR:
        return False, {"error": f"Invalid outer domain separator: {sig.get('domain_separator')!r}"}
    if sig.get("non_production_key") is not True or man.get("non_production_key") is not True:
        return False, {"error": "Outer closure key must be explicitly marked non_production_key=true"}

    checked = 0
    for entry in man.get("bound_artifacts", []):
        rel = entry.get("path", "")
        scope = entry.get("scope", "evidence")
        exp_sha = entry.get("sha256", "")
        exp_sz = entry.get("size_bytes")
        target = (closure_dir if scope == "closure" else ev_dir) / rel
        if not target.is_file():
            return False, {"error": f"Outer bound artifact missing: {scope}:{rel}"}
        if sha256_file(target) != exp_sha or (exp_sz is not None and target.stat().st_size != exp_sz):
            return False, {"error": f"Outer bound artifact digest/size mismatch: {rel}"}
        checked += 1

    canon = json.dumps(man, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if sig.get("manifest_sha256") != sha256_file(man_p):
        return False, {"error": "Outer signature manifest_sha256 mismatch"}
    if sig.get("manifest_canonical_sha256") != hashlib.sha256(canon).hexdigest():
        return False, {"error": "Outer signature manifest_canonical_sha256 mismatch"}

    msg = OUTER_DOMAIN_SEPARATOR.encode("utf-8") + b"\n" + canon
    ok, backend, err = openssl_verify_ed25519(pub_p, msg, sig.get("signature_b64", ""))
    if not ok:
        return False, {"error": f"Outer Ed25519 signature verification failed: {err}"}

    if att.get("qualified_commit") != expected_commit or att.get("terminal_verdict") != "HOLD_EXTERNAL_AUTHORIZATION":
        return False, {"error": "FINAL_ATTESTATION.json commit or terminal_verdict invalid"}
    if att.get("outer_closure_manifest_sha256") != sha256_file(man_p):
        return False, {"error": "FINAL_ATTESTATION outer_closure_manifest_sha256 mismatch"}

    return True, {"verified": True, "backend": backend, "bound_artifacts_checked": checked}


def main() -> int:
    repo_default = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description="ZKAEDI HEGEMONIKON OMEGA Standalone Independent Verifier")
    ap.add_argument("--repo-root", type=Path, default=repo_default)
    ap.add_argument("--evidence-dir", type=Path, default=None)
    ap.add_argument("--closure-dir", type=Path, default=None)
    ap.add_argument("--replay-workloads", action="store_true")
    ap.add_argument("--cleanroom-replay", action="store_true")
    ap.add_argument("--src-capsule", type=Path, default=None)
    ap.add_argument("--src-sha256", default="")
    ap.add_argument("--deps-capsule", type=Path, default=None)
    ap.add_argument("--deps-sha256", default="")
    ap.add_argument("--write-receipt", type=Path, default=None)
    ap.add_argument("--verify-outer", action="store_true")
    args = ap.parse_args()

    repo_root = args.repo_root.resolve()
    ev_dir = (args.evidence_dir or (repo_root / "evidence" / "hegemonikon_omega")).resolve()
    closure_dir = (args.closure_dir or (repo_root / "evidence" / "hegemonikon_omega_closure")).resolve()

    if args.cleanroom_replay:
        if not (args.src_capsule and args.src_sha256 and args.deps_capsule and args.deps_sha256):
            raise RuntimeError("--cleanroom-replay requires --src-capsule, --src-sha256, --deps-capsule, --deps-sha256")
        rep = cleanroom_replay_from_capsules(args.src_capsule.resolve(), args.src_sha256, args.deps_capsule.resolve(), args.deps_sha256)
        if args.write_receipt:
            args.write_receipt.parent.mkdir(parents=True, exist_ok=True)
            args.write_receipt.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
        print(f"CLEANROOM_REPLAY_VERDICT={rep['verdict']} cases={rep.get('cases_passed')}/{rep.get('cases_total')}", flush=True)
        return 0 if rep["verdict"] == "PASS" else 1

    if args.replay_workloads:
        rep = replay_independent_workloads(repo_root)
        if args.write_receipt:
            args.write_receipt.parent.mkdir(parents=True, exist_ok=True)
            args.write_receipt.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
        print(f"REPLAY_VERDICT={rep['verdict']} cases={rep.get('cases_passed')}/{rep.get('cases_total')}", flush=True)
        return 0 if rep["verdict"] == "PASS" else 1

    failures: list[str] = []

    req_files = list(REQUIRED_BASE_FILES)
    if args.verify_outer:
        req_files.extend(REQUIRED_OUTER_FILES)
    for rel in req_files:
        if not (ev_dir / rel).is_file():
            failures.append(f"Missing required evidence file: {rel}")

    if failures:
        print(json.dumps({"verdict": "FAIL", "failures": failures}, indent=2))
        return 1

    # 1. Check SHA256SUMS.txt 100% coverage
    sums_ok, sums_info = verify_sha256sums(ev_dir)
    if not sums_ok:
        failures.append(f"SHA256SUMS verification failed: {sums_info}")

    # 2. Private key leak scan across evidence and closure dirs
    key_hits = scan_for_private_keys([ev_dir, closure_dir])
    if key_hits:
        failures.append(f"Private key material detected: {key_hits}")

    # 3. Predecessor BOOTSTRAP_BASELINES.tsv untouched check (if file exists inside repo)
    tsv_p = repo_root / "BOOTSTRAP_BASELINES.tsv"
    if tsv_p.is_file() and sha256_file(tsv_p) != EXPECTED_TSV_SHA256:
        failures.append("BOOTSTRAP_BASELINES.tsv immutable predecessor hash mismatch")

    # 4. Load receipts
    hyg = load_json(ev_dir / "DISTRIBUTION_HYGIENE_REPORT.json")
    git_attr = load_json(ev_dir / "GIT_TREE_ATTRIBUTION.json")
    src_inv = load_json(ev_dir / "SOURCE_DISTRIBUTION_INVENTORY.json")
    dep = load_json(ev_dir / "UPSTREAM_DEPENDENCY_MANIFEST.json")
    ld_r = load_json(ev_dir / "LONG_DOUBLE_ABI_CONFORMANCE.json")
    lua_r = load_json(ev_dir / "LUA_OFFICIAL_CONFORMANCE.json")
    sql_r = load_json(ev_dir / "SQLITE_OFFICIAL_CONFORMANCE.json")
    conc_r = load_json(ev_dir / "CONCURRENCY_ENDURANCE_REPORT.json")
    clean_r = load_json(ev_dir / "CLEANROOM_INSTALLATION_REPORT.json")
    g50_r = load_json(ev_dir / "G50_LOCAL_PINNED_RECEIPT.json")
    cross_r = load_json(ev_dir / "CROSS_HOST_RAW_REPRODUCIBILITY.json")
    rep_r = load_json(ev_dir / "INDEPENDENT_WORKLOAD_REPLAY.json")
    nem_r = load_json(ev_dir / "NEMESIS_FALSIFICATION_REPORT.json")
    te_r = load_json(ev_dir / "TE_FINDINGS_CLOSURE_MATRIX.json")
    gate_r = load_json(ev_dir / "GATE_MATRIX.json")
    term_r = load_json(ev_dir / "TERMINAL_ADJUDICATION.json")
    sbom_r = load_json(ev_dir / "SBOM.json")

    qualified_commit = term_r.get("qualified_commit", "")
    if not qualified_commit or not re.fullmatch(r"[0-9a-f]{40}", qualified_commit):
        failures.append(f"Invalid qualified_commit: {qualified_commit!r}")

    # G52 hygiene
    if (
        hyg.get("verdict") != "PASS"
        or len(hyg.get("removed_from_successor_index", [])) != 5
        or hyg.get("historical_git_commits_rewritten") is not False
        or (repo_root / ".wrangler").exists()
    ):
        failures.append("G52 distribution hygiene failed or .wrangler remains present")

    # G45 Git tree attribution
    if (
        git_attr.get("verdict") != "PASS"
        or git_attr.get("commit_sha") != qualified_commit
        or not git_attr.get("tree_sha")
        or git_attr.get("blob_mismatches", -1) != 0
        or git_attr.get("tracked_blob_verified_count", 0) <= 0
    ):
        failures.append("G45 Git tree attribution incomplete or mismatched")

    # G46 Upstream dependency provenance
    dep_map = {d["name"]: d["sha256"] for d in dep.get("archives", []) if isinstance(d, dict) and "name" in d}
    if (
        dep.get("verdict") != "PASS"
        or dep_map.get("lua-5.4.6.tar.gz") != EXPECTED_LUA_SRC_SHA256
        or dep_map.get("lua-5.4.6-tests.tar.gz") != EXPECTED_LUA_TESTS_SHA256
        or dep_map.get("sqlite-amalgamation-3450000.zip") != EXPECTED_SQLITE_AMAL_SHA256
        or dep_map.get("sqlite-src-3450000.zip") != EXPECTED_SQLITE_SRC_SHA256
    ):
        failures.append("G46 upstream dependency SHA-256 verification failed")

    # G49 Extended-precision long double ABI
    ld_lanes = ld_r.get("lanes", {})
    if (
        ld_r.get("verdict") != "PASS"
        or ld_r.get("checks_passed") != 9
        or ld_r.get("checks_total") != 9
        or ld_lanes.get("zcc_stage1", {}).get("oracle", {}).get("BITS_1_PLUS_2M63") != "0100000000000080ff3f"
        or ld_lanes.get("zcc_stage1_inmem_c", {}).get("status") != "PASS"
        or ld_lanes.get("zcc_stage2", {}).get("status") != "PASS"
    ):
        failures.append("G49 SysV 80-bit long double ABI conformance failed")

    # G47 Lua official regression suite
    lua_sum = lua_r.get("summary", {})
    if (
        lua_r.get("verdict") != "PASS"
        or lua_sum.get("all_lua_parity") is not True
        or lua_sum.get("per_file_parity") is not True
        or lua_sum.get("counts", {}).get("lua_zcc", {}).get("FAIL", -1) != 0
        or lua_r.get("all_lua_suite", {}).get("lua_zcc", {}).get("status") != "PASS"
    ):
        failures.append("G47 Lua 5.4.6 official conformance failed")

    # G48 SQLite official conformance (must classify Tcl as UNAVAILABLE_NO_TCLSH)
    if (
        sql_r.get("verdict") != "PASS_C_API_AND_CLI_TCL_UNAVAILABLE_NO_TCLSH"
        or sql_r.get("tcl_testfixture", {}).get("status") != "UNAVAILABLE_NO_TCLSH"
        or sql_r.get("c_api_conformance", {}).get("failures", -1) != 0
    ):
        failures.append("G48 SQLite conformance invalid or misrepresented Tcl availability")

    # G51 Concurrency across 1,2,4,8,16 threads
    req_levels = [1, 2, 4, 8, 16]
    if (
        conc_r.get("verdict") != "PASS"
        or conc_r.get("thread_levels") != req_levels
        or not all(conc_r.get("consensus", {}).get(str(n), {}).get("three_way_consensus") for n in req_levels)
    ):
        failures.append("G51 WAL concurrency endurance failed or missing thread levels")

    # G54 Cleanroom install/uninstall
    if (
        clean_r.get("verdict") != "PASS"
        or clean_r.get("preclean_isolation_ok") is not True
        or clean_r.get("uninstall", {}).get("leftovers") != []
        or clean_r.get("external_workspace_tests", {}).get("outside_repo_cwd") is not True
    ):
        failures.append("G54 cleanroom developer installation or uninstall failed")

    # G50 Pinned cross-host raw reproducibility
    if (
        g50_r.get("verdict") != "PASS"
        or cross_r.get("verdict") not in {"PASS", "PASS_RAW_BYTE_IDENTICAL", "PASS_ATTRIBUTED"}
        or not cross_r.get("comparisons")
        or not cross_r.get("ci_run_id")
    ):
        failures.append("G50 cross-host pinned raw reproducibility incomplete or failed")

    # G53 Independent replay
    if rep_r.get("verdict") != "PASS" or rep_r.get("cases_passed", 0) < 3 or rep_r.get("cases_passed") != rep_r.get("cases_total"):
        failures.append("G53 independent workload replay failed or incomplete")

    # NEMESIS 48/48
    if nem_r.get("verdict") != "PASS" or nem_r.get("total_controls", 0) < 48 or nem_r.get("rejected_count") != nem_r.get("total_controls"):
        failures.append("NEMESIS falsification suite incomplete (<48 controls or non-PASS)")

    # TE-01..TE-07 closures
    te_map = te_r.get("findings", {})
    for idx in range(1, 8):
        k = f"TE-0{idx}"
        if k not in te_map or te_map[k].get("status") not in {"CLOSED", "CLOSED_WITH_SCOPE_QUALIFICATION"}:
            failures.append(f"TE finding {k} missing or unclosed")

    # GATE_MATRIX G45..G54
    gm = gate_r.get("gates", {})
    for g in range(45, 55):
        gk = f"G{g}"
        if gk not in gm or not gm[gk].get("status", "").startswith("PASS"):
            failures.append(f"Gate {gk} missing or non-PASS in GATE_MATRIX.json")

    # SBOM check
    if sbom_r.get("bomFormat") != "CycloneDX" or len(sbom_r.get("components", [])) == 0:
        failures.append("SBOM.json invalid CycloneDX format or empty components")

    # Strict HOLD enforcement
    tv = term_r.get("terminal_verdict", "")
    if tv != "HOLD_EXTERNAL_AUTHORIZATION" or term_r.get("production_release_authorized") is not False:
        failures.append(f"Terminal adjudication violated strict HOLD enforcement: verdict={tv!r}")

    # Capsules
    failures.extend(verify_capsules(repo_root, closure_dir, src_inv, dep, cross_r))

    # Optional outer closure check
    outer_info = {}
    if args.verify_outer:
        ok_out, outer_info = verify_outer_closure(ev_dir, closure_dir, qualified_commit)
        if not ok_out:
            failures.append(f"Outer closure verification failed: {outer_info.get('error')}")

    verdict = "PASS_HOLD_ENFORCED" if not failures else "FAIL"
    out = {
        "schema": "zkaedi.hegemonikon.independent_verification.v1",
        "verified_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "qualified_commit": qualified_commit,
        "sha256sums": sums_info,
        "outer_closure": outer_info if args.verify_outer else {"checked": False},
        "failures": failures,
        "verdict": verdict,
    }
    print(json.dumps(out, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
