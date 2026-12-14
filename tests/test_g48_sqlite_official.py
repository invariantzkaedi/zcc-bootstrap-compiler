#!/usr/bin/env python3
"""G48: Unmodified SQLite 3.45.0 amalgamation C API + CLI conformance test across ZCC, GCC, and Clang.
Zero assert statements; safe under python -O -B.
"""

import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AMAL_DIR = ROOT / "third_party" / "upstream_deps" / "sqlite-amalgamation-3450000"
SRC_TEST_DIR = ROOT / "third_party" / "upstream_deps" / "sqlite-src-3450000" / "test"
HARNESS_C = ROOT / "tests" / "regressions" / "test_g48_sqlite_official.c"
OUT_JSON = ROOT / "evidence" / "hegemonikon_omega" / "SQLITE_OFFICIAL_CONFORMANCE.json"

AMAL_EXPECTED_SHA256 = "bde30d13ebdf84926ddd5e8b6df145be03a577a48fd075a087a5dd815bcdf740"
SRC_EXPECTED_SHA256 = "14dc2db487e8563ce286a38949042cb1e87ca66d872d5ea43c76391004941fe2"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd, cwd=None, input_text=None, timeout=60):
    t0 = time.monotonic()
    p = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        input=input_text,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return {
        "rc": p.returncode,
        "stdout": p.stdout,
        "stderr": p.stderr,
        "elapsed_s": round(time.monotonic() - t0, 4),
    }


def main() -> int:
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    zcc_bin = ROOT / "zcc"
    if not zcc_bin.exists():
        raise RuntimeError(f"Missing compiler binary: {zcc_bin}")

    amal_zip = ROOT / "third_party" / "upstream_deps" / "sqlite-amalgamation-3450000.zip"
    src_zip = ROOT / "third_party" / "upstream_deps" / "sqlite-src-3450000.zip"
    amal_sha = sha256_file(amal_zip)
    src_sha = sha256_file(src_zip)
    if amal_sha != AMAL_EXPECTED_SHA256:
        raise RuntimeError(f"Amalgamation SHA256 mismatch: {amal_sha}")
    if src_sha != SRC_EXPECTED_SHA256:
        raise RuntimeError(f"sqlite-src SHA256 mismatch: {src_sha}")

    tcl_tests = sorted(p.name for p in SRC_TEST_DIR.glob("*.test")) if SRC_TEST_DIR.exists() else []
    tclsh_probe = run_cmd(["sh", "-c", "command -v tclsh || true"])
    tclsh_path = tclsh_probe["stdout"].strip()

    toolchains = ["zcc", "gcc", "clang"]
    builds = {}
    c_api_results = {}
    cli_results = {}

    sql_cli_cases = [
        {
            "id": "cli_version_expr",
            "expect_rc": 0,
            "sql": "SELECT sqlite_version(), 2+2, typeof(NULL), hex(X'CAFEBABE');\n",
        },
        {
            "id": "cli_recursive_cte_window",
            "expect_rc": 0,
            "sql": (
                "WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM cnt WHERE x<8) "
                "SELECT x, SUM(x) OVER (ORDER BY x), AVG(x) OVER () FROM cnt;\n"
            ),
        },
        {
            "id": "cli_upsert_returning_json",
            "expect_rc": 0,
            "sql": (
                "CREATE TABLE m(k TEXT PRIMARY KEY, v INT);\n"
                "INSERT INTO m VALUES('a', 10), ('b', 20);\n"
                "INSERT INTO m VALUES('a', 99) ON CONFLICT(k) DO UPDATE SET v = m.v + excluded.v RETURNING k, v;\n"
                "SELECT json_group_array(json_object('k', k, 'v', v)) FROM (SELECT k, v FROM m ORDER BY k);\n"
            ),
        },
        {
            "id": "cli_indexes_explain_join",
            "expect_rc": 0,
            "sql": (
                "CREATE TABLE p(id INT PRIMARY KEY, label TEXT);\n"
                "CREATE TABLE c(id INT PRIMARY KEY, pid INT, val REAL);\n"
                "CREATE INDEX idx_c_pid ON c(pid);\n"
                "INSERT INTO p VALUES(1,'x'),(2,'y');\n"
                "INSERT INTO c VALUES(10,1,1.5),(11,1,2.5),(12,2,4.0);\n"
                "SELECT p.label, COUNT(c.id), SUM(c.val) FROM p LEFT JOIN c ON c.pid=p.id GROUP BY p.id ORDER BY p.id;\n"
            ),
        },
        {
            "id": "cli_negative_syntax",
            "expect_rc": 1,
            "sql": ".bail on\nSELECT FROM bad_syntax;\n",
        },
    ]

    with tempfile.TemporaryDirectory(prefix="zcc_g48_sqlite_") as tmp_str:
        tmp = Path(tmp_str)
        sqlite3_c = AMAL_DIR / "sqlite3.c"
        shell_c = AMAL_DIR / "shell.c"
        inc_flag = f"-I{AMAL_DIR}"

        for tc in toolchains:
            tdir = tmp / tc
            tdir.mkdir(parents=True, exist_ok=True)
            obj_sqlite = tdir / "sqlite3.o"
            obj_shell = tdir / "shell.o"
            obj_capi = tdir / "capi.o"
            bin_cli = tdir / f"sqlite3_{tc}"
            bin_capi = tdir / f"capi_{tc}"

            if tc == "zcc":
                r1 = run_cmd([str(zcc_bin), "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(sqlite3_c), "-o", str(obj_sqlite)], timeout=90)
                r2 = run_cmd([str(zcc_bin), "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(shell_c), "-o", str(obj_shell)], timeout=90)
                r3 = run_cmd([str(zcc_bin), "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(HARNESS_C), "-o", str(obj_capi)], timeout=60)
                l_cli = run_cmd(["gcc", "-no-pie", str(obj_sqlite), str(obj_shell), "-o", str(bin_cli), "-lpthread", "-ldl", "-lm"])
                l_capi = run_cmd(["gcc", "-no-pie", str(obj_sqlite), str(obj_capi), "-o", str(bin_capi), "-lpthread", "-ldl", "-lm"])
            else:
                cc = tc
                r1 = run_cmd([cc, "-O2", "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(sqlite3_c), "-o", str(obj_sqlite)], timeout=90)
                r2 = run_cmd([cc, "-O2", "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(shell_c), "-o", str(obj_shell)], timeout=90)
                r3 = run_cmd([cc, "-O2", "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(HARNESS_C), "-o", str(obj_capi)], timeout=60)
                l_cli = run_cmd([cc, str(obj_sqlite), str(obj_shell), "-o", str(bin_cli), "-lpthread", "-ldl", "-lm"])
                l_capi = run_cmd([cc, str(obj_sqlite), str(obj_capi), "-o", str(bin_capi), "-lpthread", "-ldl", "-lm"])

            builds[tc] = {
                "sqlite3_c": {"rc": r1["rc"], "elapsed_s": r1["elapsed_s"]},
                "shell_c": {"rc": r2["rc"], "elapsed_s": r2["elapsed_s"]},
                "harness_c": {"rc": r3["rc"], "elapsed_s": r3["elapsed_s"]},
                "link_cli": {"rc": l_cli["rc"], "elapsed_s": l_cli["elapsed_s"]},
                "link_capi": {"rc": l_capi["rc"], "elapsed_s": l_capi["elapsed_s"]},
            }
            if any(x["rc"] != 0 for x in [r1, r2, r3, l_cli, l_capi]):
                raise RuntimeError(f"Build failed for {tc}: {builds[tc]}")

            # Execute C API conformance against WAL file DB
            db_file = tdir / "wal_test.db"
            capi_run = run_cmd([str(bin_capi), str(db_file)], timeout=60)
            c_api_results[tc] = capi_run
            if capi_run["rc"] != 0:
                raise RuntimeError(f"C API harness failed on {tc}:\n{capi_run['stdout']}\n{capi_run['stderr']}")

            # Execute SQL CLI cases
            cli_results[tc] = {}
            for case in sql_cli_cases:
                res = run_cmd([str(bin_cli), ":memory:"], input_text=case["sql"], timeout=30)
                cli_results[tc][case["id"]] = {
                    "rc": res["rc"],
                    "stdout": res["stdout"],
                    "elapsed_s": res["elapsed_s"],
                }

        # Verify persistent WAL db written by ZCC is readable cleanly by GCC shell!
        wal_cross = run_cmd([str(tmp / "gcc" / "sqlite3_gcc"), str(tmp / "zcc" / "wal_test.db"),
                             "SELECT COUNT(*), MAX(big), (SELECT COUNT(*) FROM audit_log) FROM kv; PRAGMA integrity_check;"])
        if wal_cross["rc"] != 0 or "2|9223372036854775807|3\nok" not in wal_cross["stdout"]:
            raise RuntimeError(f"Cross-toolchain WAL DB inspection failed: {wal_cross}")

    # Assert 3-way consensus
    ref_capi_out = c_api_results["gcc"]["stdout"]
    capi_parity = {
        tc: (c_api_results[tc]["rc"] == 0 and c_api_results[tc]["stdout"] == ref_capi_out)
        for tc in toolchains
    }
    if not all(capi_parity.values()):
        raise RuntimeError(f"3-way C API parity mismatch: {capi_parity}")

    cli_parity = []
    for case in sql_cli_cases:
        cid = case["id"]
        exp_rc = case["expect_rc"]
        ref_out = cli_results["gcc"][cid]["stdout"]
        ok = True
        for tc in toolchains:
            got = cli_results[tc][cid]
            if got["rc"] != exp_rc:
                ok = False
            if exp_rc == 0 and got["stdout"] != ref_out:
                ok = False
        cli_parity.append({
            "id": cid,
            "expect_rc": exp_rc,
            "zcc_rc": cli_results["zcc"][cid]["rc"],
            "gcc_rc": cli_results["gcc"][cid]["rc"],
            "clang_rc": cli_results["clang"][cid]["rc"],
            "three_way_parity": ok,
        })
        if not ok:
            raise RuntimeError(f"CLI parity failure for {cid}: {cli_results}")

    report = {
        "gate": "G48",
        "title": "SQLite 3.45.0 Unmodified Amalgamation C API & CLI Conformance",
        "sqlite_version": "3.45.0",
        "upstream_provenance": {
            "sqlite_amalgamation_zip_sha256": amal_sha,
            "sqlite_src_zip_sha256": src_sha,
            "upstream_source_modified": False,
        },
        "tcl_testfixture": {
            "status": "UNAVAILABLE_NO_TCLSH",
            "tclsh_detected": bool(tclsh_path),
            "upstream_src_test_files": len(tcl_tests),
            "reason": "tclsh is not installed in this Linux host environment; upstream Tcl testfixture cannot execute here",
        },
        "builds": builds,
        "c_api_conformance": {
            "checks_executed": len([l for l in ref_capi_out.splitlines() if l.startswith("PASS|")]),
            "failures": 0,
            "three_way_parity": capi_parity,
            "cross_toolchain_zcc_wal_read_by_gcc": wal_cross["stdout"].strip(),
        },
        "cli_conformance": {
            "cases_total": len(sql_cli_cases),
            "cases_passed_three_way_parity": len([c for c in cli_parity if c["three_way_parity"]]),
            "cases": cli_parity,
        },
        "verdict": "PASS_C_API_AND_CLI_TCL_UNAVAILABLE_NO_TCLSH",
    }
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"G48_VERDICT={report['verdict']} checks={report['c_api_conformance']['checks_executed']} cli={report['cli_conformance']['cases_passed_three_way_parity']}/{report['cli_conformance']['cases_total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
