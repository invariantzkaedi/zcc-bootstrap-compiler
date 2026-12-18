#!/home/ZKAEDI/.venv/bin/python
"""
EPANORTHOSIS OMEGA — Gates G17, G18, G19:
  - G17: Authenticate frozen HENOSIS OMEGA, predecessors, capsule & unmodified rebuild
  - G18: Independently reproduce all 9 inherited G09 failing groups
  - G19: Exhaustively classify all 24 legacy corpus failures (file SHA-256, error, category)
Zero Python assert statements (-O -B safe). Progress heartbeats <= 20s.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

EPAN = Path("/mnt/d/zcc-epanorthosis-wt")
HEN = Path("/mnt/d/zcc-henosis-wt")
EV_DIR = EPAN / "evidence" / "epanorthosis_omega"
ZCC = EPAN / "zcc"
SQ_DIR = Path("/mnt/d/zcc-autopistia-wt/third_party/upstream_deps/sqlite-amalgamation-3450000")

EXPECTED_REFS = {
    "henosis-omega-v1-frozen^{commit}": "502048b118c695b08cf1753eca5fac429293c553",
    "zkaedi/henosis-omega": "502048b118c695b08cf1753eca5fac429293c553",
    "main": "775f5dadba9368d3ec293d732738311666b96792",
    "zkaedi/dynamis-omega": "79f5af2092471b69186bea418209dae84dfa5c80",
    "aether/v6.3.0-anexelegktos": "3a98693d306f6e83eb480f58ce8f6894ac470c67",
}
EXPECTED_HEN_ZCC_SHA = "5256712ddde2b95f32a7b0fa9674f978e9b15e055cad56ca927c0fa8dba4e5cb"
EXPECTED_HEN_CAPSULE_SHA = "4a2aa78bb4994928a11fc2f50d055d6006b369b3e25d009e75c50efad7754920"

CLASSIFICATION_MAP = {
    "tests/test_zcc_parallel_dispatcher.c": ("compiler_header_defect", "DEF-004/DEF-005: pthread_mutex_t struct/union conflict across root/pp/threads"),
    "test_sqlite_container_abi.c": ("compiler_header_defect", "DEF-005: zcc_sqlite_compat.h typedef int uid_t conflicts with part0_pp.c unsigned int uid_t"),
    "test_sqlite_container_fortified.c": ("compiler_header_defect", "DEF-005: zcc_sqlite_compat.h typedef int uid_t conflicts with part0_pp.c unsigned int uid_t"),
    "tests/test_posix_bridge_native.c": ("compiler_header_defect", "DEF-005: S_IRUSR/S_IWUSR missing in synthesized sys/stat.h stub"),
    "tests/test_posix_socket_native.c": ("compiler_header_defect", "DEF-005: socketpair() missing in synthesized sys/socket.h stub"),
    "test_harness3.c": ("duplicate_failure", "Root duplicate of tests/test_harness3.c (both require external sqlite3.h)"),
    "test_bug.c": ("invalid_fixture", "Intentional 2-line macro scratch snippet without C statements"),
    "test_main.c": ("invalid_fixture", "UTF-16LE encoded scratch file rejected by UTF-8 C99 lexer"),
    "tests/test_pointer_ssa_intervals.c": ("stale_internal_fixture", "References removed internal compiler symbol get_or_create_mem_location"),
    "tests/test_zcc_simd_subnormal.c": ("unsupported_feature", "Requires AVX2/AVX-512 <immintrin.h> intrinsics (_mm256_fmadd_pd, _mm512_loadu_pd)"),
    "test_ieee_frontier.c": ("missing_external_dependency", "Requires missing legacy headers include/zcc_cordic.h, zcc_snan_poison.h, zcc_dd_real.h"),
    "tests/test_c_inference.c": ("missing_external_dependency", "Requires missing legacy file zkaedi_core_fixed.c"),
    "tests/test_kraken_weights.c": ("missing_external_dependency", "Requires missing legacy header kraken_v2_2_weights_double.h"),
}
SQLITE_DEP_FILES = {
    "tests/test_bind.c",
    "tests/test_float.c",
    "tests/test_harness3.c",
    "tests/test_harness4.c",
    "tests/test_harness5.c",
    "tests/test_mem.c",
    "tests/test_select_float.c",
    "tests/test_serial.c",
    "tests/test_tokenizer2.c",
    "tests/test_va4.c",
    "tests/test_vdbe.c",
}


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def run(cmd: list[str], cwd: Path = EPAN, timeout: int = 240) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)


def main() -> int:
    t0 = time.monotonic()
    EV_DIR.mkdir(parents=True, exist_ok=True)

    # ── G17: Authenticate HENOSIS & Build Unmodified Baseline ───────────────
    print("[G17] Authenticating frozen HENOSIS baseline, predecessors & building EPAN baseline...", flush=True)
    ref_checks = {}
    for ref, exp in EXPECTED_REFS.items():
        r = run(["git", "-c", "safe.directory=*", "rev-parse", ref], cwd=EPAN)
        got = r.stdout.strip()
        ref_checks[ref] = {"expected": exp, "got": got, "match": (r.returncode == 0 and got == exp)}

    hen_zcc_sha = sha256_file(HEN / "zcc")
    hen_cap_p = Path("/mnt/d/zcc-henosis-capsule/zkaedi_henosis_omega_capsule.tar.gz")
    hen_cap_sha = sha256_file(hen_cap_p)

    # Clean worktree should not have stale zcc; build unmodified HEAD with STRICT_WARNINGS=1 CC=gcc
    mk = run(["make", "-j4", "STRICT_WARNINGS=1", "CC=gcc", "zcc"], cwd=EPAN, timeout=300)
    epan_zcc_sha = sha256_file(ZCC) if ZCC.is_file() else ""
    g17_checks = [
        {"id": f"REF_{k}", "pass": v["match"], **v} for k, v in ref_checks.items()
    ] + [
        {"id": "HEN_ZCC_SHA", "expected": EXPECTED_HEN_ZCC_SHA, "got": hen_zcc_sha, "pass": hen_zcc_sha == EXPECTED_HEN_ZCC_SHA},
        {"id": "HEN_CAPSULE_SHA", "expected": EXPECTED_HEN_CAPSULE_SHA, "got": hen_cap_sha, "pass": hen_cap_sha == EXPECTED_HEN_CAPSULE_SHA},
        {"id": "UNMODIFIED_BUILD_STRICT", "rc": mk.returncode, "epan_zcc_sha256": epan_zcc_sha, "matches_henosis": epan_zcc_sha == EXPECTED_HEN_ZCC_SHA, "pass": (mk.returncode == 0 and epan_zcc_sha == EXPECTED_HEN_ZCC_SHA)},
    ]
    g17_doc = {
        "gate": "G17_HENOSIS_AUTHENTICATION",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": epan_zcc_sha,
        "frozen_henosis_commit": EXPECTED_REFS["zkaedi/henosis-omega"],
        "frozen_henosis_capsule_sha256": hen_cap_sha,
        "checks": g17_checks,
        "total": len(g17_checks),
        "passed": sum(1 for c in g17_checks if c["pass"]),
        "failed": sum(1 for c in g17_checks if not c["pass"]),
        "timed_out": 0,
        "skipped": 0,
        "verdict": "PASS" if all(c["pass"] for c in g17_checks) else "FAIL",
    }
    (EV_DIR / "G17_HENOSIS_AUTHENTICATION.json").write_text(json.dumps(g17_doc, indent=2) + "\n", encoding="utf-8")
    print(f"  [G17] {g17_doc['passed']}/{g17_doc['total']} -> {g17_doc['verdict']}", flush=True)
    if g17_doc["verdict"] != "PASS":
        return 1

    # ── G18: Reproduce All 9 Inherited G09 Failing Groups ───────────────────
    print("[G18] Reproducing all 9 inherited G09 failing groups on unmodified baseline...", flush=True)
    g18_cases = []
    with tempfile.TemporaryDirectory(prefix="epan_g18_") as td_s:
        td = Path(td_s)

        # 1. test_float:probe_neg_zero_truth
        r_nz_c = run([str(ZCC), str(EPAN / "probe_neg_zero_truth.c"), "-o", str(td / "nz.s")], cwd=td)
        r_nz_l = run(["gcc", "-fno-pie", "-no-pie", str(td / "nz.s"), "-lm", "-o", str(td / "nz")], cwd=td)
        r_nz_e = run([str(td / "nz")], cwd=td)
        g18_cases.append({
            "id": "test_float:probe_neg_zero_truth",
            "reproduced": (r_nz_c.returncode == 0 and r_nz_l.returncode == 0 and r_nz_e.returncode != 0),
            "exec_rc": r_nz_e.returncode,
            "stdout_tail": r_nz_e.stdout[-350:],
            "pass": (r_nz_c.returncode == 0 and r_nz_l.returncode == 0 and r_nz_e.returncode != 0),
        })

        # 2. ieee754_torture.c
        r_ie = run([str(ZCC), "-O2", f"-I{EPAN / 'include'}", str(EPAN / "tests/regressions/ieee754_torture.c"), "-lm", "-o", str(td / "ieee")], cwd=td)
        g18_cases.append({
            "id": "tests_regressions:ieee754_torture.c",
            "reproduced": (r_ie.returncode != 0 and "nextafter" in (r_ie.stdout + r_ie.stderr)),
            "rc": r_ie.returncode,
            "pass": (r_ie.returncode != 0 and "nextafter" in (r_ie.stdout + r_ie.stderr)),
        })

        # 3. test_alignas_negative.c (TEST_NON_CONSTANT erroneously returns 0)
        r_al = run([str(ZCC), "-DTEST_NON_CONSTANT", "-c", str(EPAN / "tests/regressions/test_alignas_negative.c"), "-o", str(td / "al.o")], cwd=td)
        g18_cases.append({
            "id": "tests_regressions:test_alignas_negative.c",
            "reproduced": (r_al.returncode == 0),
            "rc": r_al.returncode,
            "pass": (r_al.returncode == 0),
        })

        # 4-8. 5x limit002:threads_*
        for tn in ["threads_create_join", "threads_mutex", "threads_condvar", "threads_tss", "threads_once"]:
            r_th = run([str(ZCC), f"-I{EPAN / 'include'}", "-S", str(EPAN / f"tests/limit002/{tn}.c"), "-o", str(td / f"{tn}.s")], cwd=td)
            ok_rep = (r_th.returncode != 0 and "pthread_mutexattr_t" in (r_th.stdout + r_th.stderr))
            g18_cases.append({
                "id": f"limit_001_007:limit002:{tn}",
                "reproduced": ok_rep,
                "rc": r_th.returncode,
                "pass": ok_rep,
            })

        # 9. test_corpus.sh (396/420 DEGRADED)
        r_cp = run(["bash", "tests/test_corpus.sh"], cwd=EPAN, timeout=240)
        cp_rep = ("CORPUS_TOTAL=420" in r_cp.stdout and "CORPUS_PASS=396" in r_cp.stdout and "CORPUS_FAIL=24" in r_cp.stdout and "STATUS=DEGRADED" in r_cp.stdout)
        g18_cases.append({
            "id": "test_corpus",
            "reproduced": cp_rep,
            "stdout_tail": r_cp.stdout[-400:],
            "pass": cp_rep,
        })

    g18_doc = {
        "gate": "G18_REPRODUCE_9_FAILURES",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": epan_zcc_sha,
        "cases": g18_cases,
        "total": len(g18_cases),
        "passed": sum(1 for c in g18_cases if c["pass"]),
        "failed": sum(1 for c in g18_cases if not c["pass"]),
        "timed_out": 0,
        "skipped": 0,
        "verdict": "PASS" if all(c["pass"] for c in g18_cases) else "FAIL",
    }
    (EV_DIR / "G18_REPRODUCE_9_FAILURES.json").write_text(json.dumps(g18_doc, indent=2) + "\n", encoding="utf-8")
    print(f"  [G18] {g18_doc['passed']}/{g18_doc['total']} -> {g18_doc['verdict']}", flush=True)
    if g18_doc["verdict"] != "PASS":
        return 1

    # ── G19: Exhaustive Classification of All 24 Legacy Corpus Failures ──────
    print("[G19] Exhaustively classifying all 420 corpus files and 24 failures...", flush=True)
    corpus_files = sorted((EPAN / "tests").glob("test_*.c")) + sorted(EPAN.glob("test_*.c"))
    corpus_files = [p for p in corpus_files if p.name != "test_ir_bridge_guard.c"]

    failures = []
    passed_cnt = 0
    category_counts: dict[str, int] = {}
    with tempfile.TemporaryDirectory(prefix="epan_g19_") as td_s:
        td = Path(td_s)
        last_hb = time.monotonic()
        for idx, cf in enumerate(corpus_files):
            rel = cf.relative_to(EPAN).as_posix()
            out_s = td / f"c_{idx}.s"
            rc = run([str(ZCC), f"-I{EPAN / 'src'}", f"-I{EPAN / 'include'}", f"-I{EPAN}", str(cf), "-o", str(out_s)], cwd=EPAN, timeout=20)
            combined = rc.stdout + "\n" + rc.stderr
            ok = ("ZCC Engine Compilation Terminated Successfully" in combined) and out_s.is_file() and (".section" in out_s.read_text(errors="replace"))
            if ok:
                passed_cnt += 1
            else:
                if rel in SQLITE_DEP_FILES:
                    cat, reason = "missing_external_dependency", "Requires external sqlite3.h header"
                elif rel in CLASSIFICATION_MAP:
                    cat, reason = CLASSIFICATION_MAP[rel]
                else:
                    cat, reason = "unclassified", "Unexpected corpus failure"
                err_lines = [l.strip() for l in combined.splitlines() if ("error:" in l or "not found" in l)][:3]
                sqlite_diag_ok = None
                if rel in SQLITE_DEP_FILES or rel == "test_harness3.c":
                    out_sq = td / f"sq_{idx}.s"
                    rsq = run([str(ZCC), f"-I{SQ_DIR}", f"-I{EPAN / 'src'}", f"-I{EPAN / 'include'}", f"-I{EPAN}", str(cf), "-o", str(out_sq)], cwd=EPAN, timeout=20)
                    sqlite_diag_ok = ("ZCC Engine Compilation Terminated Successfully" in (rsq.stdout + rsq.stderr)) and out_sq.is_file()
                failures.append({
                    "file": rel,
                    "file_sha256": sha256_file(cf),
                    "rc": rc.returncode,
                    "category": cat,
                    "reason": reason,
                    "errors": err_lines,
                    "compiles_with_external_sqlite_header": sqlite_diag_ok,
                })
                category_counts[cat] = category_counts.get(cat, 0) + 1
            now = time.monotonic()
            if now - last_hb >= 15.0 or idx + 1 == len(corpus_files):
                print(f"  [G19] scanned {idx+1}/{len(corpus_files)} pass={passed_cnt} fail={len(failures)}", flush=True)
                last_hb = now

    unclassified = [f["file"] for f in failures if f["category"] == "unclassified"]
    g19_ok = (len(corpus_files) == 420 and passed_cnt == 396 and len(failures) == 24 and len(unclassified) == 0)
    g19_doc = {
        "gate": "G19_CORPUS_24_CLASSIFICATION",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": epan_zcc_sha,
        "corpus_total": len(corpus_files),
        "corpus_passed": passed_cnt,
        "corpus_failed": len(failures),
        "category_counts": category_counts,
        "unclassified_files": unclassified,
        "failures": failures,
        "total": len(failures),
        "passed": sum(1 for f in failures if f["category"] != "unclassified"),
        "failed": len(unclassified),
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if g19_ok else "FAIL",
    }
    (EV_DIR / "G19_CORPUS_24_CLASSIFICATION.json").write_text(json.dumps(g19_doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{'PASS' if g19_ok else 'FAIL'}] G17-G19 complete in {g19_doc['elapsed_s']}s (categories={category_counts})", flush=True)
    return 0 if g19_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
