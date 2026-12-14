#!/usr/bin/env python3
"""
G57: ZKAEDI BELTISTOS OMEGA — Compiler Pass-Level & Assembly Pattern Profiler.
Measures ZCC Phase 1..6 telemetry/timings and assembly bloat patterns across zcc.c, sqlite3.c, Lua, and benchmarks.
Zero assert statements; stdlib-only; safe under python3 -O -B.
"""
from __future__ import annotations

import datetime
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_JSON = ROOT / "evidence" / "beltistos_omega" / "G57_COMPILER_PROFILE.json"


def profile_asm_text(asm_text: str) -> dict:
    lines = asm_text.splitlines()
    instr_lines = [l.strip() for l in lines if l.startswith("    ") and not l.strip().startswith(".")]
    n_inst = len(instr_lines)
    counts = {
        "total_instructions": n_inst,
        "pushq": 0,
        "popq": 0,
        "cltq": 0,
        "movq_rsp_r11_align_checks": 0,
        "call_aligned_labels": 0,
        "setcc_movzbl_sequences": 0,
        "xor_rax_before_call": 0,
        "rsp_add_sub_8": 0,
        "frame_subq_max_bytes": 0,
        "redundant_reg_roundtrip": 0,
    }
    for i, l in enumerate(lines):
        s = l.strip()
        if s.startswith("pushq "):
            counts["pushq"] += 1
        elif s.startswith("popq "):
            counts["popq"] += 1
        elif s == "cltq":
            counts["cltq"] += 1
        elif s == "movq %rsp, %r11":
            counts["movq_rsp_r11_align_checks"] += 1
        elif s.startswith(".Lcall_aligned_"):
            counts["call_aligned_labels"] += 1
        elif s == "xorl %eax, %eax":
            counts["xor_rax_before_call"] += 1
        elif s in {"subq $8, %rsp", "addq $8, %rsp"}:
            counts["rsp_add_sub_8"] += 1

        m_sub = re.match(r"^subq \$(\d+), %rsp$", s)
        if m_sub:
            val = int(m_sub.group(1))
            if val > counts["frame_subq_max_bytes"]:
                counts["frame_subq_max_bytes"] = val

        if s.startswith("set") and i + 2 < len(lines):
            n1 = lines[i + 1].strip()
            n2 = lines[i + 2].strip()
            if n1.startswith("movzbl %al, %eax") and n2.startswith("testl %eax, %eax"):
                counts["setcc_movzbl_sequences"] += 1

        if s.startswith("movq %rax, %") and i + 1 < len(lines):
            parts = s.split()
            if len(parts) == 3:
                dst = parts[2]
                if lines[i + 1].strip() == f"movq {dst}, %rax":
                    counts["redundant_reg_roundtrip"] += 1

    return counts


def parse_phase_timings(zcc_bin: Path, cfile: Path, extra_flags: list[str], tmp: Path, run_cwd: Path | None = None) -> tuple[dict, str]:
    sfile = tmp / f"{cfile.stem}.s"
    t0 = time.perf_counter()
    p = subprocess.run(
        [str(zcc_bin), *extra_flags, "--telemetry", "-S", str(cfile), "-o", str(sfile)],
        cwd=str(run_cwd or tmp), capture_output=True, text=True, timeout=120,
    )
    wall_s = time.perf_counter() - t0
    if p.returncode != 0:
        raise RuntimeError(f"zcc -S failed on {cfile}: {p.stdout}\n{p.stderr}")

    phases_us = {}
    for line in p.stdout.splitlines():
        if line.strip().startswith("{") and '"phase"' in line:
            try:
                obj = json.loads(line)
                ph = obj.get("phase")
                if ph is not None and "duration_us" in obj:
                    phases_us[str(ph)] = obj["duration_us"]
            except Exception:
                pass
    asm_txt = sfile.read_text(encoding="utf-8", errors="replace")
    return {"wall_s": round(wall_s, 4), "telemetry_phases_us": phases_us, "stdout_lines": len(p.stdout.splitlines())}, asm_txt


def main() -> int:
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    zcc_base = ROOT / ".beltistos_baseline_bins" / "zcc"
    if not zcc_base.is_file():
        zcc_base = ROOT / "zcc"

    up_lua = ROOT / "third_party" / "upstream_deps" / "lua-5.4.6" / "src"
    up_sq = ROOT / "third_party" / "upstream_deps" / "sqlite-amalgamation-3450000"

    targets = [
        ("zcc.c", ROOT / "zcc.c", []),
        ("sqlite3.c", up_sq / "sqlite3.c", ["-DSQLITE_THREADSAFE=1", f"-I{up_sq}"]),
        ("lua_lvm.c", up_lua / "lvm.c", ["-DLUA_USE_POSIX", f"-I{up_lua}"]),
        ("bench_matmul", ROOT / "tests" / "benchmarks" / "bench_matmul.c", []),
        ("bench_crypto_hash", ROOT / "tests" / "benchmarks" / "bench_crypto_hash.c", []),
        ("bench_sort", ROOT / "tests" / "benchmarks" / "bench_sort.c", []),
        ("bench_struct_walk", ROOT / "tests" / "benchmarks" / "bench_struct_walk.c", []),
        ("bench_calls_fib", ROOT / "tests" / "benchmarks" / "bench_calls_fib.c", []),
    ]

    profiles = {}
    with tempfile.TemporaryDirectory(prefix="zcc_g57_prof_") as tmp_str:
        tmp = Path(tmp_str)
        for name, path, flags in targets:
            timing, asm_txt = parse_phase_timings(zcc_base, path, flags, tmp, run_cwd=(ROOT if name == "zcc.c" else tmp))
            census = profile_asm_text(asm_txt)
            profiles[name] = {"timing": timing, "asm_census": census}
            print(
                f"[G57] {name:18s} wall={timing['wall_s']:6.3f}s inst={census['total_instructions']:7d} "
                f"push={census['pushq']:6d} call_align={census['call_aligned_labels']:5d} "
                f"setcc_seq={census['setcc_movzbl_sequences']:5d} cltq={census['cltq']:6d}",
                flush=True,
            )

        pp_phase_split = {}
        for name, path, flags in [
            ("lua_lvm.c", up_lua / "lvm.c", ["-DLUA_USE_POSIX", f"-I{up_lua}"]),
            ("lua_lparser.c", up_lua / "lparser.c", ["-DLUA_USE_POSIX", f"-I{up_lua}"]),
        ]:
            t0 = time.perf_counter()
            p_pp = subprocess.run([str(zcc_base), *flags, "--pp-only", str(path)], cwd=str(tmp), capture_output=True, text=True, timeout=120)
            pp_s = time.perf_counter() - t0
            if p_pp.returncode != 0:
                raise RuntimeError(f"zcc --pp-only failed on {path}: {p_pp.stderr}")
            sfile = tmp / f"{path.stem}.split.s"
            t0 = time.perf_counter()
            p_s = subprocess.run([str(zcc_base), *flags, "-S", str(path), "-o", str(sfile)], cwd=str(tmp), capture_output=True, text=True, timeout=120)
            full_s = time.perf_counter() - t0
            if p_s.returncode != 0:
                raise RuntimeError(f"zcc -S failed on {path}: {p_s.stderr}")
            pp_phase_split[name] = {
                "pp_only_s": round(pp_s, 4),
                "compile_to_asm_s": round(full_s, 4),
                "pp_fraction": round(pp_s / max(full_s, 1e-6), 4),
                "root_cause": "Linear macro table scan in pp_find_macro (PP_MAX_MACROS=8192) + eager 128*malloc(256) per function-like macro call in pp_expand_ident",
            }
            print(f"[G57 pp_split] {name:14s} pp_only={pp_s:.4f}s full_s={full_s:.4f}s frac={pp_s/max(full_s,1e-6):.4f}", flush=True)

    report = {
        "schema": "zkaedi.beltistos.g57_compiler_profile.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "base_commit": "13b337b9db3ff32f9d72cec7baa41004be685773",
        "profiles": profiles,
        "pp_phase_split": pp_phase_split,
        "verdict": "PASS",
    }
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("G57_PROFILE_SAVED=PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
