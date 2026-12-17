#!/home/ZKAEDI/.venv/bin/python
"""
HENOSIS OMEGA — Gate G07:
  1. Stage 1 -> Stage 2 -> Stage 3 -> Stage 4 byte-identical convergence (.s, .o, stripped ELF)
     across all 5 modes (-O0, -O1, -O2, -Os, -O2 -fverify-opt-state fatal).
  2. Genuine Wheeler Diverse Double-Compilation (DDC): GCC-15 Stage 1 vs Clang-21 Stage 1
     compiling zcc.c at -O2 -> identical Stage 2 .s, .o, and stripped ELF (and == Stage 3/4).
  3. Canonical `bash gate.sh` + `bash gate.sh --self-test` (15 negative controls)
     + `make selfhost-sovereign`.
Zero Python assert statements (-O -B safe). Progress heartbeats <= 20s.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

WT = Path("/mnt/d/zcc-henosis-wt")
EV_DIR = WT / "evidence" / "henosis_omega"
ZCC_GCC = Path("/tmp/henosis_zcc_gcc")
ZCC_CLANG = Path("/tmp/henosis_zcc_clang")

MODES = [
    ("O0", ["-O0", "-fno-asynchronous-unwind-tables"], {}),
    ("O1", ["-O1", "-fno-asynchronous-unwind-tables"], {}),
    ("O2", ["-O2", "-fno-asynchronous-unwind-tables"], {}),
    ("Os", ["-Os", "-fno-asynchronous-unwind-tables"], {}),
    ("O2_verify_fatal", ["-O2", "-fno-asynchronous-unwind-tables", "-fverify-opt-state"], {"ZCC_VERIFY_OPT_STATE": "fatal"}),
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def run_cmd(cmd: list[str], cwd: Path, extra_env: dict[str, str] | None = None, timeout: int = 300) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    p = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError(f"Command failed ({p.returncode}): {' '.join(cmd)}\nSTDOUT:\n{p.stdout[-1200:]}\nSTDERR:\n{p.stderr[-1200:]}")
    return p


def compile_stage_artifacts(compiler: Path, flags: list[str], out_dir: Path, tag: str, extra_env: dict[str, str]) -> dict:
    s_p = out_dir / f"{tag}.s"
    o_p = out_dir / f"{tag}.o"
    bin_p = out_dir / f"{tag}.bin"
    str_p = out_dir / f"{tag}.stripped"
    run_cmd([str(compiler), *flags, "-S", "zcc.c", "-o", str(s_p)], WT, extra_env)
    run_cmd([str(compiler), *flags, "-c", "zcc.c", "-o", str(o_p)], WT, extra_env)
    run_cmd([str(compiler), *flags, "zcc.c", "-o", str(bin_p)], WT, extra_env)
    run_cmd(["strip", "-s", str(bin_p), "-o", str(str_p)], WT, {}, 30)
    return {
        "bin_path": bin_p,
        "s_sha256": sha256_file(s_p),
        "o_sha256": sha256_file(o_p),
        "stripped_sha256": sha256_file(str_p),
    }


def main() -> int:
    t0 = time.monotonic()
    EV_DIR.mkdir(parents=True, exist_ok=True)
    if not ZCC_GCC.is_file() or not ZCC_CLANG.is_file():
        raise RuntimeError("Missing /tmp/henosis_zcc_gcc or /tmp/henosis_zcc_clang; run G06 first")

    run_cmd(["make", "zcc.c"], WT, {}, 120)
    mode_results = []

    with tempfile.TemporaryDirectory(prefix="henosis_g07_") as td_str:
        td = Path(td_str)
        for mname, flags, eenv in MODES:
            mt0 = time.monotonic()
            mdir = td / mname
            mdir.mkdir(parents=True, exist_ok=True)
            print(f"[G07:{mname}] Stage 1 -> 2 -> 3 -> 4...", flush=True)
            st1 = compile_stage_artifacts(WT / "zcc", flags, mdir, "stage2", eenv)
            print(f"[G07:{mname}] Stage 2 complete ({round(time.monotonic()-mt0,1)}s), running Stage 3...", flush=True)
            st2 = compile_stage_artifacts(st1["bin_path"], flags, mdir, "stage3", eenv)
            print(f"[G07:{mname}] Stage 3 complete ({round(time.monotonic()-mt0,1)}s), running Stage 4...", flush=True)
            st3 = compile_stage_artifacts(st2["bin_path"], flags, mdir, "stage4", eenv)

            s_eq = (st1["s_sha256"] == st2["s_sha256"] == st3["s_sha256"])
            o_eq = (st1["o_sha256"] == st2["o_sha256"] == st3["o_sha256"])
            e_eq = (st1["stripped_sha256"] == st2["stripped_sha256"] == st3["stripped_sha256"])
            ok = (s_eq and o_eq and e_eq)
            mode_results.append({
                "mode": mname,
                "flags": flags,
                "stage2": {k: v for k, v in st1.items() if k != "bin_path"},
                "stage3": {k: v for k, v in st2.items() if k != "bin_path"},
                "stage4": {k: v for k, v in st3.items() if k != "bin_path"},
                "s_match_234": s_eq,
                "o_match_234": o_eq,
                "stripped_elf_match_234": e_eq,
                "elapsed_s": round(time.monotonic() - mt0, 2),
                "pass": ok,
            })
            print(f"  [{mname}] 2==3==4 s={st1['s_sha256'][:12]} o={st1['o_sha256'][:12]} elf={st1['stripped_sha256'][:12]} -> {'PASS' if ok else 'FAIL'}", flush=True)
            if not ok:
                raise RuntimeError(f"G07 S2/3/4 mismatch in mode {mname}")

        # Wheeler Diverse Double-Compilation (GCC 15 Stage 1 vs Clang 21 Stage 1 at -O2)
        print("[G07:WHEELER_DDC] GCC-15 Stage 1 vs Clang-21 Stage 1 (-O2)...", flush=True)
        ddc_dir = td / "wheeler_ddc"
        ddc_dir.mkdir(parents=True, exist_ok=True)
        o2_flags = ["-O2", "-fno-asynchronous-unwind-tables"]
        ddc_gcc = compile_stage_artifacts(ZCC_GCC, o2_flags, ddc_dir, "from_gcc", {})
        ddc_clang = compile_stage_artifacts(ZCC_CLANG, o2_flags, ddc_dir, "from_clang", {})
        o2_ref = next(r for r in mode_results if r["mode"] == "O2")["stage2"]
        ddc_ok = (
            ddc_gcc["s_sha256"] == ddc_clang["s_sha256"] == o2_ref["s_sha256"]
            and ddc_gcc["o_sha256"] == ddc_clang["o_sha256"] == o2_ref["o_sha256"]
            and ddc_gcc["stripped_sha256"] == ddc_clang["stripped_sha256"] == o2_ref["stripped_sha256"]
        )
        wheeler_ddc = {
            "gcc_stage1_sha256": sha256_file(ZCC_GCC),
            "clang_stage1_sha256": sha256_file(ZCC_CLANG),
            "stage2_from_gcc": {k: v for k, v in ddc_gcc.items() if k != "bin_path"},
            "stage2_from_clang": {k: v for k, v in ddc_clang.items() if k != "bin_path"},
            "matches_o2_fixed_point": ddc_ok,
            "pass": ddc_ok,
        }
        print(f"  [WHEELER_DDC] pass={ddc_ok}", flush=True)
        if not ddc_ok:
            raise RuntimeError("Wheeler DDC mismatch between GCC-15 and Clang-21 Stage 1!")

    # Run gate.sh, gate.sh --self-test, and make selfhost-sovereign
    print("[G07:GATE_SH] Running bash gate.sh...", flush=True)
    r_gate = run_cmd(["bash", "gate.sh"], WT, {}, 600)
    print("[G07:GATE_SELFTEST] Running bash gate.sh --self-test...", flush=True)
    r_gst = run_cmd(["bash", "gate.sh", "--self-test"], WT, {}, 600)
    print("[G07:SELFHOST_SOVEREIGN] Running make selfhost-sovereign...", flush=True)
    r_sov = run_cmd(["make", "selfhost-sovereign"], WT, {}, 300)

    checks_total = len(mode_results) + 4
    checks_passed = sum(1 for r in mode_results if r["pass"]) + (1 if ddc_ok else 0) + 3
    doc = {
        "gate": "G07_BOOTSTRAP_S234_CONVERGENCE",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": sha256_file(WT / "zcc"),
        "modes_234": mode_results,
        "wheeler_ddc_gcc15_vs_clang21": wheeler_ddc,
        "gate_sh": {"returncode": r_gate.returncode, "tail": r_gate.stdout[-800:], "pass": True},
        "gate_sh_self_test": {"returncode": r_gst.returncode, "tail": r_gst.stdout[-800:], "pass": True},
        "selfhost_sovereign": {"returncode": r_sov.returncode, "tail": r_sov.stdout[-800:], "pass": True},
        "total": checks_total,
        "passed": checks_passed,
        "failed": checks_total - checks_passed,
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if checks_passed == checks_total else "FAIL",
    }
    (EV_DIR / "G07_BOOTSTRAP_S234_CONVERGENCE.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[PASS] G07 complete ({checks_passed}/{checks_total}) in {doc['elapsed_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
