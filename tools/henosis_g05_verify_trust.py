#!/home/ZKAEDI/.venv/bin/python
"""
HENOSIS OMEGA — Gate G05:
Reconcile AETHER trust changes individually (zero optimizer edits) and verify
all positive & negative controls, plus exclude 90973b911 (zcc_dynamis_ssa_peephole).
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

WT = Path("/mnt/d/zcc-henosis-wt")
EV_DIR = WT / "evidence" / "henosis_omega"
ZCC = WT / "zcc"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def run_zcc(args: list[str], env_extra: dict[str, str] | None = None, cwd: Path = WT) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    return subprocess.run([str(ZCC), *args], cwd=str(cwd), env=env, capture_output=True, text=True, timeout=60)


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)
    print("[G05] Rebuilding zcc with reconciled AETHER trust hunks...", flush=True)
    mk = subprocess.run(["make", "-j4", "STRICT_WARNINGS=1", "zcc"], cwd=str(WT), capture_output=True, text=True, timeout=300)
    if mk.returncode != 0:
        raise RuntimeError(f"make STRICT_WARNINGS=1 zcc failed:\n{mk.stderr}")

    checks = []
    with tempfile.TemporaryDirectory(prefix="henosis_g05_") as td_str:
        td = Path(td_str)
        hello_c = td / "hello.c"
        hello_c.write_text('#include <stdio.h>\nint main(void){ puts("G05_OK"); return 0; }\n', encoding="utf-8")

        # 0. Sovereign default path uses zero external host compiler (passes under DENY)
        r_sov = run_zcc([str(hello_c), "-o", str(td / "h_sov")], {"ZCC_HOST_COMPILER_POLICY": "DENY"})
        sov_run = subprocess.run([str(td / "h_sov")], capture_output=True, text=True, timeout=20) if r_sov.returncode == 0 else None
        ok0 = (r_sov.returncode == 0 and sov_run is not None and sov_run.stdout.strip() == "G05_OK")
        checks.append({"id": "POS_SOVEREIGN_ZERO_HOST_CC", "pass": ok0, "rc": r_sov.returncode})

        # 1. ZCC_HOST_COMPILER_POLICY=DENY (Phase 6 via -lm) -> exit 77
        r_deny = run_zcc([str(hello_c), "-lm", "-o", str(td / "h_deny")], {"ZCC_HOST_COMPILER_POLICY": "DENY"})
        ok1 = (r_deny.returncode == 77 and "[ZCC-ANANKE] DENY" in r_deny.stderr)
        checks.append({"id": "NC_HOST_POLICY_DENY", "pass": ok1, "rc": r_deny.returncode, "expected_rc": 77})

        # 2. ZCC_HOST_COMPILER_POLICY=AUDIT (Phase 6 via -lm) -> logs AUDIT and succeeds
        r_audit = run_zcc([str(hello_c), "-lm", "-o", str(td / "h_audit")], {"ZCC_HOST_COMPILER_POLICY": "AUDIT"})
        ok2 = (r_audit.returncode == 0 and "[ZCC-ANANKE] AUDIT" in r_audit.stderr)
        checks.append({"id": "POS_HOST_POLICY_AUDIT", "pass": ok2, "rc": r_audit.returncode})

        # 3. ZCC_HOST_CC=/bin/sh (Phase 6 via -lm) -> exit 78
        r_hcc = run_zcc([str(hello_c), "-lm", "-o", str(td / "h_badcc")], {"ZCC_HOST_CC": "/bin/sh"})
        ok3 = (r_hcc.returncode == 78 and "[ZCC-HOST-CC-REJECT]" in r_hcc.stderr)
        checks.append({"id": "NC_HOST_CC_REJECT", "pass": ok3, "rc": r_hcc.returncode, "expected_rc": 78})

        # 4. ZCC_HOST_LINKER_FLAGS=-Wl,--bad (Phase 6 via -lm) -> exit 79
        r_hld = run_zcc([str(hello_c), "-lm", "-o", str(td / "h_badld")], {"ZCC_HOST_LINKER_FLAGS": "-Wl,--bad"})
        ok4 = (r_hld.returncode == 79 and "[ZCC-HOST-LD-REJECT]" in r_hld.stderr)
        checks.append({"id": "NC_HOST_LD_REJECT", "pass": ok4, "rc": r_hld.returncode, "expected_rc": 79})

        # 5. Clang Phase 6 binding (via -lm)
        r_clang = run_zcc([str(hello_c), "-lm", "-o", str(td / "h_clang")], {"ZCC_HOST_CC": "clang"})
        out_clang = subprocess.run([str(td / "h_clang")], capture_output=True, text=True, timeout=20) if r_clang.returncode == 0 else None
        ok5 = (r_clang.returncode == 0 and out_clang is not None and out_clang.stdout.strip() == "G05_OK")
        checks.append({"id": "POS_HOST_CC_CLANG_IAS", "pass": ok5, "rc": r_clang.returncode})

        # 6. ZCC_DEBUG_PREFIX_MAP + single .file 1 emission
        r_pmap = run_zcc(["-S", str(hello_c), "-o", str(td / "h_pmap.s")], {"ZCC_DEBUG_PREFIX_MAP": f"{td}=./mapped"})
        asm_txt = (td / "h_pmap.s").read_text(encoding="utf-8") if (td / "h_pmap.s").is_file() else ""
        file1_count = sum(1 for ln in asm_txt.splitlines() if '.file 1 "' in ln)
        ok6 = (r_pmap.returncode == 0 and '.file 1 "./mapped/hello.c"' in asm_txt and file1_count == 1)
        checks.append({"id": "POS_DEBUG_PREFIX_MAP_SINGLE_FILE1", "pass": ok6, "file1_count": file1_count})

        # 7. signbit(-0.0) == 1 && signbit(+0.0) == 0
        sb_c = td / "signbit_test.c"
        sb_c.write_text(
            "#include <math.h>\n#include <stdio.h>\n"
            "int main(void){ volatile double nz = -0.0, pz = 0.0; "
            "int a = signbit(nz) ? 1 : 0; int b = signbit(pz) ? 1 : 0; "
            "printf(\"%d,%d\\n\", a, b); return (a==1 && b==0) ? 0 : 1; }\n",
            encoding="utf-8",
        )
        r_sb = run_zcc([str(sb_c), "-o", str(td / "sb_bin")])
        sb_run = subprocess.run([str(td / "sb_bin")], capture_output=True, text=True, timeout=20) if r_sb.returncode == 0 else None
        ok7 = (r_sb.returncode == 0 and sb_run is not None and sb_run.returncode == 0 and sb_run.stdout.strip() == "1,0")
        checks.append({"id": "POS_SIGNBIT_NEG_ZERO", "pass": ok7, "stdout": sb_run.stdout.strip() if sb_run else ""})

        # 8. >2 GiB WASM aggregate rejection
        big_c = td / "big_wasm.c"
        big_c.write_text("struct Big { char a[1200000000]; char b[1200000000]; }; struct Big g_big;\nint main(void){ return g_big.a[0]; }\n", encoding="utf-8")
        r_big = run_zcc(["--target=wasm32", str(big_c), "-o", str(td / "big.wasm")])
        ok8 = (r_big.returncode != 0 and "exceeds 32-bit WASM linear memory limit" in r_big.stderr)
        checks.append({"id": "NC_WASM_GT_2GIB_REJECT", "pass": ok8, "rc": r_big.returncode})

    # Verify optimizer files untouched in git diff
    diff_stat = subprocess.check_output(
        ["git", "-c", "safe.directory=*", "-C", str(WT), "diff", "--name-only"],
        text=True, timeout=30,
    ).splitlines()
    forbidden_opt = {"compiler_passes.c", "src/codegen.c", "src/x86_codegen_sse.c", "zcc_beltistos_opt.c"}
    touched_forbidden = sorted(set(diff_stat) & forbidden_opt)
    ok9 = (len(touched_forbidden) == 0)
    checks.append({"id": "INV_NO_OPTIMIZER_FILES_EDITED", "pass": ok9, "touched_files": diff_stat, "forbidden_touched": touched_forbidden})

    passed = sum(1 for c in checks if c["pass"])
    failed = len(checks) - passed
    doc = {
        "gate": "G05_AETHER_TRUST_RECONCILIATION",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": sha256_file(ZCC),
        "reconciled_hunks": [
            {"file": "part5.c", "source_commit": "e91454a66", "item": "ZCC_HOST_COMPILER_POLICY DENY/AUDIT guard"},
            {"file": "part5.c", "source_commit": "d7e20f88a", "item": "ZCC_HOST_CC & ZCC_HOST_LINKER_FLAGS allowlists + clang -w"},
            {"file": "part4.c", "source_commit": "d7e20f88a", "item": "ZCC_DEBUG_PREFIX_MAP & single .file 1 LLVM IAS guard"},
            {"file": "gate.sh", "source_commit": "1e156c274", "item": "CLEAN_ENV ZCC_DEBUG_PREFIX_MAP canonicalization"},
            {"file": "part6_wasm.c", "source_commit": "e91454a66", "item": "Fail-closed >2 GiB struct/global WASM32 rejection"},
            {"file": "part0_pp.c", "source_commit": "e91454a66", "item": "Signed-zero aware signbit(x) macro"},
            {"file": ".gitattributes", "source_commit": "e91454a66..1178b9252", "item": "LF/binary preservation for .wasm/.mjs/.tsv/.inc/releases"},
            {"file": ".github/workflows/github_actions_ci.yaml", "source_commit": "b6c8fc5c9", "item": "SHA-pinned checkout & upload-artifact actions (AKEPHALOS)"},
        ],
        "already_present_in_dynamis": [
            {"file": "part1.c", "item": "long long offset/size in StructField and Type"},
            {"file": "part0_pp.c", "item": "getpid, sysconf, __builtin___clear_cache"},
        ],
        "explicitly_excluded": [
            {"source_commit": "90973b911", "file": "src/x86_codegen_sse.c", "reason": "Optimizer peephole change prohibited during HENOSIS baseline convergence"},
        ],
        "checks": checks,
        "total": len(checks),
        "passed": passed,
        "failed": failed,
        "timed_out": 0,
        "skipped": 0,
        "verdict": "PASS" if failed == 0 else "FAIL",
    }
    (EV_DIR / "G05_AETHER_TRUST_RECONCILIATION.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    for c in checks:
        print(f"  [{'PASS' if c['pass'] else 'FAIL'}] {c['id']}: {c}", flush=True)
    if failed != 0:
        raise RuntimeError(f"G05 failed {failed} checks")
    print(f"[PASS] G05 complete ({passed}/{len(checks)})", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
