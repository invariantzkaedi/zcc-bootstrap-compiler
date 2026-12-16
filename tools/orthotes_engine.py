#!/usr/bin/env python3
"""
ORTHOTES INVARIANT OMEGA Core Engine (I03, I04, I05, I06, I07, I08, I13, I14):
- Defined-behavior classification (GCC + Clang UBSan)
- Hierarchical reproducer delta-minimization preserving original + minimized inputs
- Optimization pass toggle isolation (all -fno-* toggles + binary search bisection)
- Semantic assembly & CFG + register lifetime + memory effect diffing
- Permanent historical regression registry verification across configurations
- Isolated /tmp 4-mutant negative control verification
Zero assert statements (-O -B safe).
"""

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = "/mnt/d/zcc-synergeia-wt"
EVIDENCE_DIR = os.path.join(ROOT, "evidence", "orthotes_omega")
MIN_DIR = os.path.join(EVIDENCE_DIR, "MINIMIZED_REPRODUCERS")

OPT_TOGGLES = [
    "-fno-inline", "-fno-sccp", "-fno-dce", "-fno-cse", "-fno-licm",
    "-fno-peephole", "-fno-loadstore", "-fno-cfg", "-fno-jumptable",
    "-fno-regalloc", "-fno-stack-align", "-fno-scratch-reuse",
    "-fno-spill-elim", "-fno-cf-regalloc", "-fno-bb-dse", "-fno-sccp-licm",
    "-fno-sib-fold", "-fno-r10-pushpop", "-fno-setcc-fuse",
    "-fno-ext-elim", "-fno-loop-inc",
]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def run_exe(cmd, cwd=None, env=None, timeout=15):
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
        return {
            "timed_out": False,
            "rc": r.returncode,
            "stdout": r.stdout,
            "stderr": r.stderr,
        }
    except subprocess.TimeoutExpired:
        return {"timed_out": True, "rc": -999, "stdout": "", "stderr": "timeout"}


def check_defined_behavior_i04(c_path):
    """Compile and run under both GCC and Clang UBSan+ASan (halt on error)."""
    san_flags = [
        "-O0", "-fsanitize=undefined,address", "-fno-sanitize-recover=all",
        "-Werror=return-type", "-Werror=uninitialized",
        "-Wno-unused-variable", "-Wno-unused-parameter", "-Wno-unused-but-set-variable",
        "-g0",
    ]
    env = dict(os.environ)
    env["UBSAN_OPTIONS"] = "halt_on_error=1:abort_on_error=1:print_stacktrace=0"
    env["ASAN_OPTIONS"] = "detect_leaks=0:abort_on_error=1"

    details = {}
    with tempfile.TemporaryDirectory(prefix="orthotes_ub_") as td:
        for cc in ("gcc", "clang"):
            out_bin = os.path.join(td, f"ub_{cc}")
            cr = run_exe([cc, *san_flags, c_path, "-o", out_bin, "-lm"], cwd=td, timeout=30)
            if cr["timed_out"]:
                details[cc] = {"compile_rc": cr["rc"], "status": "TIMEOUT", "stderr": cr["stderr"][:300]}
                return {"classification": "TIMEOUT", "ub_free": False, "details": details, "diagnostic": "sanitizer compile timeout"}
            if cr["rc"] != 0:
                details[cc] = {"compile_rc": cr["rc"], "status": "REFERENCE_COMPILE_FAILURE", "stderr": cr["stderr"][:300]}
                return {"classification": "REFERENCE_COMPILE_FAILURE", "ub_free": False, "details": details, "diagnostic": cr["stderr"].strip()[:300]}
            rr = run_exe([out_bin], cwd=td, env=env, timeout=8)
            if rr["timed_out"]:
                details[cc] = {"run_rc": rr["rc"], "status": "TIMEOUT"}
                return {"classification": "TIMEOUT", "ub_free": False, "details": details, "diagnostic": "sanitizer runtime timeout"}
            if rr["rc"] != 0:
                stderr_txt = rr["stderr"] or ""
                diag_lines = [
                    ln.strip() for ln in stderr_txt.splitlines()
                    if ("runtime error:" in ln or "UndefinedBehaviorSanitizer" in ln or "AddressSanitizer" in ln)
                ]
                if diag_lines:
                    details[cc] = {"run_rc": rr["rc"], "status": "SANITIZER_CONFIRMED_UB", "stderr": stderr_txt[:400]}
                    return {"classification": "SANITIZER_CONFIRMED_UB", "ub_free": False, "details": details, "diagnostic": diag_lines[0][:300]}
                if rr["rc"] < 0:
                    details[cc] = {"run_rc": rr["rc"], "status": "SANITIZER_RUNTIME_FAILURE", "stderr": stderr_txt[:400]}
                    return {"classification": "SANITIZER_RUNTIME_FAILURE", "ub_free": False, "details": details, "diagnostic": f"signal_rc={rr['rc']}"}
                details[cc] = {"run_rc": rr["rc"], "status": "NONZERO_PROGRAM_EXIT", "stderr": stderr_txt[:400]}
                return {"classification": "NONZERO_PROGRAM_EXIT", "ub_free": False, "details": details, "diagnostic": f"exit_rc={rr['rc']}"}
            details[cc] = {"run_rc": 0, "stdout_sha256": hashlib.sha256(rr["stdout"].encode("utf-8")).hexdigest()}
    return {"classification": "DEFINED_UB_FREE", "ub_free": True, "details": details, "diagnostic": ""}


def compile_and_run_single(compiler_bin, flags, c_path, td, env_extra=None, emit_obj=False):
    out_bin = os.path.join(td, "prog.out")
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    if emit_obj:
        obj = os.path.join(td, "prog.o")
        c_cmd = [compiler_bin, *flags, "-c", "-emit-obj", c_path, "-o", obj]
        cr = run_exe(c_cmd, cwd=td, env=env, timeout=30)
        if cr["timed_out"] or cr["rc"] != 0:
            return {"ok": False, "stage": "compile_obj", "rc": cr["rc"], "stderr": cr["stderr"][:300]}
        lr = run_exe(["gcc", "-no-pie", obj, "-o", out_bin, "-lm"], cwd=td, timeout=20)
        if lr["timed_out"] or lr["rc"] != 0:
            return {"ok": False, "stage": "link_obj", "rc": lr["rc"], "stderr": lr["stderr"][:300]}
    else:
        cr = run_exe([compiler_bin, *flags, c_path, "-o", out_bin], cwd=td, env=env, timeout=30)
        if cr["timed_out"] or cr["rc"] != 0:
            return {"ok": False, "stage": "compile", "rc": cr["rc"], "stderr": cr["stderr"][:300]}
    rr = run_exe([out_bin], cwd=td, timeout=10)
    if rr["timed_out"]:
        return {"ok": False, "stage": "timeout", "rc": -999, "stderr": "timeout"}
    return {
        "ok": True,
        "compile_rc": 0,
        "run_rc": rr["rc"],
        "stdout": rr["stdout"],
        "stdout_sha256": hashlib.sha256(rr["stdout"].encode("utf-8")).hexdigest(),
    }


def eval_mismatch(zcc_bin, zcc_flags, c_path):
    """Returns True if C file triggers UB-free wrong-code or shadow violation vs gcc -O2."""
    ub = check_defined_behavior_i04(c_path)
    if not ub["ub_free"]:
        return False, None
    with tempfile.TemporaryDirectory(prefix="orthotes_diff_") as td:
        g_res = compile_and_run_single("gcc", ["-O2", "-w"], c_path, os.path.join(td, "g") if False else td)
        # Put gcc and zcc binaries in separate subdirs inside td
        gd = os.path.join(td, "g")
        zd = os.path.join(td, "z")
        os.makedirs(gd)
        os.makedirs(zd)
        g_res = compile_and_run_single("gcc", ["-O2", "-w"], c_path, gd)
        if not g_res["ok"]:
            return False, None
        z_res = compile_and_run_single(zcc_bin, zcc_flags, c_path, zd)
        if not z_res["ok"]:
            return True, {"kind": z_res["stage"], "rc": z_res["rc"], "gcc_out": g_res["stdout"]}
        if z_res["run_rc"] != g_res["run_rc"] or z_res["stdout"] != g_res["stdout"]:
            return True, {
                "kind": "WRONG_CODE",
                "gcc_rc": g_res["run_rc"],
                "zcc_rc": z_res["run_rc"],
                "gcc_out": g_res["stdout"].strip(),
                "zcc_out": z_res["stdout"].strip(),
            }
    return False, None


def delta_minimize_i05(zcc_bin, zcc_flags, src_text):
    """Line-level hierarchical delta minimization preserving mismatch + UB-free status."""
    lines = src_text.splitlines(keepends=True)
    with tempfile.TemporaryDirectory(prefix="orthotes_min_") as td:
        probe_c = os.path.join(td, "probe.c")
        n = 2
        curr = list(lines)
        while len(curr) > 4:
            chunk = max(1, len(curr) // n)
            reduced = False
            i = 0
            while i < len(curr):
                cand = curr[:i] + curr[i + chunk:]
                cand_txt = "".join(cand)
                if "main(" in cand_txt and len(cand) < len(curr):
                    with open(probe_c, "w") as f:
                        f.write(cand_txt)
                    bad, _ = eval_mismatch(zcc_bin, zcc_flags, probe_c)
                    if bad:
                        o0_bad, _ = eval_mismatch(zcc_bin, ["-O0"], probe_c)
                        if o0_bad:
                            bad = False
                    if bad:
                        curr = cand
                        n = 2
                        reduced = True
                        break
                i += chunk
            if not reduced:
                if n >= len(curr):
                    break
                n = min(len(curr), n * 2)
        return "".join(curr)


def isolate_passes_i06(zcc_bin, c_path):
    """I06: Test base levels + individual -fno-* toggles + binary search isolation."""
    results = {}
    with tempfile.TemporaryDirectory(prefix="orthotes_iso_") as td:
        gd = os.path.join(td, "gcc")
        os.makedirs(gd)
        g_res = compile_and_run_single("gcc", ["-O2", "-w"], c_path, gd)
        if not g_res["ok"]:
            raise RuntimeError(f"GCC oracle failed during isolation on {c_path}")

        def test_cfg(name, flags, env_extra=None, emit_obj=False):
            cd = os.path.join(td, name)
            os.makedirs(cd, exist_ok=True)
            zr = compile_and_run_single(zcc_bin, flags, c_path, cd, env_extra=env_extra, emit_obj=emit_obj)
            if not zr["ok"]:
                status = f"FAIL_{zr['stage'].upper()}"
                matched = False
            elif zr["run_rc"] == g_res["run_rc"] and zr["stdout"] == g_res["stdout"]:
                status = "PASS"
                matched = True
            else:
                status = "MISMATCH"
                matched = False
            results[name] = {
                "flags": flags,
                "status": status,
                "matched_oracle": matched,
                "zcc_rc": zr.get("run_rc", zr.get("rc")),
            }
            return matched

        test_cfg("O0", ["-O0"])
        test_cfg("O1", ["-O1"])
        o2_ok = test_cfg("O2", ["-O2"])
        test_cfg("Os", ["-Os"])
        test_cfg("O2_emit_obj", ["-O2"], emit_obj=True)
        test_cfg("O2_verify_fatal", ["-O2", "-fverify-opt-state"], env_extra={"ZCC_VERIFY_OPT_STATE_FATAL": "1"})

        fixing_toggles = []
        for tog in OPT_TOGGLES:
            ok = test_cfg(f"O2_{tog.lstrip('-')}", ["-O2", tog])
            if not o2_ok and ok:
                fixing_toggles.append(tog)

        all_off_ok = test_cfg("O2_all_toggles_off", ["-O2", *OPT_TOGGLES])

        # Binary search bisection across OPT_TOGGLES when O2 fails and all_off passes
        bisection_steps = []
        culprit_toggle = None
        if not o2_ok and all_off_ok:
            lo = 0
            hi = len(OPT_TOGGLES)
            while hi - lo > 1:
                mid = (lo + hi) // 2
                subset = OPT_TOGGLES[:mid]
                step_ok = test_cfg(f"bisect_{lo}_{mid}_{hi}", ["-O2", *subset])
                bisection_steps.append({"lo": lo, "mid": mid, "hi": hi, "subset_size": len(subset), "passed": step_ok})
                if step_ok:
                    hi = mid
                else:
                    lo = mid
            culprit_toggle = fixing_toggles[0] if fixing_toggles else OPT_TOGGLES[lo]

        return {
            "o2_matched": o2_ok,
            "all_off_matched": all_off_ok,
            "fixing_single_toggles": fixing_toggles,
            "bisection_culprit": culprit_toggle,
            "bisection_steps": bisection_steps,
            "configurations": results,
        }


def analyze_asm_i07_i08(asm_text):
    """Parse emitted x86-64 assembly into CFG basic blocks, register defs/uses, and memory effects."""
    lines = asm_text.splitlines()
    blocks = []
    cur_label = ".entry"
    cur_insns = []
    edges = []
    reg_defs = {}
    reg_uses = {}
    rbp_reads = []
    rbp_writes = []
    volatile_barriers = 0
    regs = ["%rax", "%eax", "%rbx", "%rcx", "%rdx", "%rsi", "%rdi", "%r8", "%r9", "%r10", "%r11", "%r12", "%r13", "%r14", "%r15"]

    for idx, raw in enumerate(lines):
        s = raw.strip()
        if not s:
            continue
        if s == "# volatile":
            volatile_barriers += 1
            continue
        if s.endswith(":") and not s.startswith(".") or (s.startswith(".L") and s.endswith(":")):
            if cur_insns:
                blocks.append({"label": cur_label, "insn_count": len(cur_insns)})
            cur_label = s[:-1]
            cur_insns = []
            continue
        if s.startswith("."):
            continue
        cur_insns.append(s)
        m_jmp = re.match(r'^(j[a-z]+)\s+(\.L\S+)', s)
        if m_jmp:
            edges.append({"from": cur_label, "op": m_jmp.group(1), "to": m_jmp.group(2)})
        # Split src/dst roughly
        parts = s.split(",")
        if len(parts) >= 2:
            src_part = ",".join(parts[:-1])
            dst_part = parts[-1]
            for r in regs:
                if r in src_part:
                    reg_uses[r] = reg_uses.get(r, 0) + 1
                if r in dst_part and "(" not in dst_part:
                    reg_defs[r] = reg_defs.get(r, 0) + 1
            m_src_rbp = re.search(r'(-?\d+)\(%rbp\)', src_part)
            m_dst_rbp = re.search(r'(-?\d+)\(%rbp\)', dst_part)
            if m_src_rbp:
                rbp_reads.append(int(m_src_rbp.group(1)))
            if m_dst_rbp:
                rbp_writes.append(int(m_dst_rbp.group(1)))

    if cur_insns:
        blocks.append({"label": cur_label, "insn_count": len(cur_insns)})

    return {
        "total_asm_lines": len(lines),
        "total_instructions": sum(b["insn_count"] for b in blocks),
        "basic_block_count": len(blocks),
        "cfg_edge_count": len(edges),
        "volatile_barriers": volatile_barriers,
        "rbp_read_count": len(rbp_reads),
        "rbp_write_count": len(rbp_writes),
        "reg_defs": reg_defs,
        "reg_uses": reg_uses,
    }


def semantic_asm_diff_i07_i08(zcc_bad, flags_bad, zcc_good, flags_good, c_path):
    with tempfile.TemporaryDirectory(prefix="orthotes_asm_") as td:
        s_bad = os.path.join(td, "bad.s")
        s_good = os.path.join(td, "good.s")
        r1 = run_exe([zcc_bad, *flags_bad, "-S", c_path, "-o", s_bad], cwd=td, timeout=30)
        r2 = run_exe([zcc_good, *flags_good, "-S", c_path, "-o", s_good], cwd=td, timeout=30)
        if r1["rc"] != 0 or r2["rc"] != 0:
            return {"error": f"asm emit failed: bad={r1['rc']} good={r2['rc']}"}
        txt_bad = open(s_bad).read()
        txt_good = open(s_good).read()
        sum_bad = analyze_asm_i07_i08(txt_bad)
        sum_good = analyze_asm_i07_i08(txt_good)

        set_bad = set(txt_bad.splitlines())
        set_good = set(txt_good.splitlines())
        only_bad = [ln for ln in txt_bad.splitlines() if ln not in set_good and not ln.strip().startswith(".file")][:12]
        only_good = [ln for ln in txt_good.splitlines() if ln not in set_bad and not ln.strip().startswith(".file")][:12]
        return {
            "bad_asm_summary": sum_bad,
            "good_asm_summary": sum_good,
            "instruction_delta": sum_good["total_instructions"] - sum_bad["total_instructions"],
            "rbp_read_delta": sum_good["rbp_read_count"] - sum_bad["rbp_read_count"],
            "rbp_write_delta": sum_good["rbp_write_count"] - sum_bad["rbp_write_count"],
            "sample_lines_only_bad": only_bad,
            "sample_lines_only_good": only_good,
        }


def run_historical_regressions_i13():
    zcc_bin = os.path.join(ROOT, "zcc")
    zcc_sha = sha256_file(zcc_bin)
    reg_entries = [
        {"id": "ORTH-REG-01", "alias": "mismatch_908", "path": "tests/orthotes_regressions/reg_01_mismatch_908.c", "category": "bitwise_shift_spill"},
        {"id": "ORTH-REG-02", "alias": "mismatch_2366", "path": "tests/orthotes_regressions/reg_02_mismatch_2366.c", "category": "struct_switch_bb_dse"},
        {"id": "ORTH-REG-03", "alias": "CG-VOLATILE-001", "path": "tests/orthotes_regressions/reg_03_cg_volatile_001.c", "category": "volatile_barrier"},
        {"id": "ORTH-REG-04", "alias": "str_slash_macro", "path": "tests/orthotes_regressions/reg_04_quoted_comments_macros.c", "category": "preprocessor_quoted_comments"},
        {"id": "ORTH-REG-05", "alias": "int_width_upper_bit", "path": "tests/orthotes_regressions/reg_05_int_width_upper_bit.c", "category": "integer_width_upper32"},
        {"id": "ORTH-REG-06", "alias": "vla_alloca", "path": "tests/orthotes_regressions/reg_06_vla_alloca.c", "category": "vla_alloca_alignment"},
        {"id": "ORTH-REG-07", "alias": "reg_reload_bb_dse", "path": "tests/orthotes_regressions/reg_07_reg_reload_bb_dse.c", "category": "register_reload_branch_merge"},
        {"id": "HIST-08", "alias": "cg_int32_overflow_minimal", "path": "tests/cg_int32_overflow_minimal.c", "category": "integer_overflow"},
        {"id": "HIST-09", "alias": "test_shift", "path": "tests/test_shift.c", "category": "shift_semantics"},
        {"id": "HIST-10", "alias": "test_shift2", "path": "tests/test_shift2.c", "category": "shift_semantics"},
        {"id": "HIST-11", "alias": "test_vla", "path": "tests/test_vla.c", "category": "vla"},
        {"id": "HIST-12", "alias": "test_vla_loop", "path": "tests/test_vla_loop.c", "category": "vla_loop"},
        {"id": "HIST-13", "alias": "test_hypertachys_h09_abi_alias", "path": "tests/test_hypertachys_h09_abi_alias.c", "category": "abi_alias_setjmp_alloca"},
        {"id": "HIST-14", "alias": "test_ir_spill_forced", "path": "tests/test_ir_spill_forced.c", "category": "register_spill"},
        {"id": "HIST-15", "alias": "test_ir_spill_pressure", "path": "tests/test_ir_spill_pressure.c", "category": "register_spill"},
        {"id": "HIST-16", "alias": "test_phase11_stack_arg_spill", "path": "tests/test_phase11_stack_arg_spill.c", "category": "stack_arg_spill"},
        {"id": "HIST-17", "alias": "test_phase16_alias_aggregate_mutation", "path": "tests/test_phase16_alias_aggregate_mutation.c", "category": "aggregate_alias"},
        {"id": "HIST-18", "alias": "test_phase17_fp_integer_pressure", "path": "tests/test_phase17_fp_integer_pressure.c", "category": "fp_int_pressure"},
        {"id": "HIST-19", "alias": "abi_funcptr_int_to_double", "path": "tests/abi_funcptr_int_to_double.c", "category": "abi_funcptr_fp"},
        {"id": "HIST-20", "alias": "abi_int_to_double_bug", "path": "tests/abi_int_to_double_bug.c", "category": "abi_int_to_double"},
    ]

    trace_path = os.path.join(EVIDENCE_DIR, "OPTIMIZER_STATE_TRANSITIONS.jsonl")
    if os.path.exists(trace_path):
        os.remove(trace_path)

    results = []
    registry_records = []
    all_passed = True

    for item in reg_entries:
        full_p = os.path.join(ROOT, item["path"])
        if not os.path.exists(full_p):
            raise FileNotFoundError(f"Missing regression test: {full_p}")
        c_sha = sha256_file(full_p)
        ub_res = check_defined_behavior_i04(full_p)
        if not ub_res["ub_free"]:
            if ub_res["classification"] == "SANITIZER_CONFIRMED_UB":
                results.append({
                    "id": item["id"], "alias": item["alias"], "path": item["path"],
                    "ub_classification": ub_res["classification"],
                    "sanitizer_diagnostic": ub_res.get("diagnostic", ""),
                    "verdict": "SKIPPED_NON_UB_FREE",
                })
                registry_records.append({**item, "source_sha256": c_sha, "ub_classification": ub_res["classification"], "diagnostic": ub_res.get("diagnostic", ""), "status": "EXCLUDED_UB"})
            else:
                all_passed = False
                results.append({
                    "id": item["id"], "alias": item["alias"], "path": item["path"],
                    "ub_classification": ub_res["classification"],
                    "diagnostic": ub_res.get("diagnostic", ""),
                    "verdict": "FAIL",
                })
                registry_records.append({**item, "source_sha256": c_sha, "ub_classification": ub_res["classification"], "diagnostic": ub_res.get("diagnostic", ""), "status": "INCONCLUSIVE"})
            continue

        with tempfile.TemporaryDirectory(prefix="orthotes_reg_") as td:
            gd = os.path.join(td, "gcc")
            os.makedirs(gd)
            g_res = compile_and_run_single("gcc", ["-O2", "-w"], full_p, gd)
            if not g_res["ok"]:
                raise RuntimeError(f"GCC oracle failed on {item['path']}: {g_res}")

            cfg_runs = {}
            entry_ok = True
            for cname, cflags, emit_obj, env_ex in [
                ("O0", ["-O0"], item["alias"] == "test_hypertachys_h09_abi_alias", None),
                ("O1", ["-O1"], item["alias"] == "test_hypertachys_h09_abi_alias", None),
                ("O2", ["-O2"], item["alias"] == "test_hypertachys_h09_abi_alias", None),
                ("Os", ["-Os"], item["alias"] == "test_hypertachys_h09_abi_alias", None),
                ("O2_emit_obj", ["-O2"], True, None),
                ("O2_verify_state", ["-O2", "-fverify-opt-state"], item["alias"] == "test_hypertachys_h09_abi_alias", {"ZCC_VERIFY_OPT_STATE_FATAL": "1", "ZCC_OPT_TRACE": trace_path}),
            ]:
                zd = os.path.join(td, cname)
                os.makedirs(zd)
                zr = compile_and_run_single(zcc_bin, cflags, full_p, zd, env_extra=env_ex, emit_obj=emit_obj)
                matched = zr["ok"] and zr["run_rc"] == g_res["run_rc"] and zr["stdout"] == g_res["stdout"]
                if not matched:
                    entry_ok = False
                    all_passed = False
                cfg_runs[cname] = {
                    "matched_oracle": matched,
                    "link_mode": "emit_obj_gcc_link" if emit_obj else "zld_direct",
                    "zcc_rc": zr.get("run_rc", zr.get("rc")),
                    "gcc_rc": g_res["run_rc"],
                    "stdout_sha256": zr.get("stdout_sha256"),
                }

        results.append({
            "id": item["id"],
            "alias": item["alias"],
            "path": item["path"],
            "source_sha256": c_sha,
            "ub_classification": ub_res["classification"],
            "configs": cfg_runs,
            "verdict": "PASS" if entry_ok else "FAIL",
        })
        registry_records.append({
            **item,
            "source_sha256": c_sha,
            "ub_classification": ub_res["classification"],
            "verified_zcc_sha256": zcc_sha,
            "status": "PASS" if entry_ok else "FAIL",
        })

    reg_doc = {
        "gate": "I13",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": zcc_sha,
        "total_registered": len(registry_records),
        "entries": registry_records,
    }
    with open(os.path.join(EVIDENCE_DIR, "MISCOMPILATION_REGISTRY.json"), "w") as f:
        json.dump(reg_doc, f, indent=2)

    ub_free_cnt = sum(1 for r in results if r["verdict"] in ("PASS", "FAIL"))
    ub_excl_cnt = sum(1 for r in results if r["verdict"] == "SKIPPED_NON_UB_FREE")
    passed_cnt = sum(1 for r in results if r["verdict"] == "PASS")
    failed_cnt = sum(1 for r in results if r["verdict"] == "FAIL")
    hist_doc = {
        "gate": "I13",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": zcc_sha,
        "total_registered": len(results),
        "ub_free_cases": ub_free_cnt,
        "ub_excluded_cases": ub_excl_cnt,
        "passed_cases": passed_cnt,
        "failed_cases": failed_cnt,
        "verdict": "PASS" if (all_passed and failed_cnt == 0 and passed_cnt == ub_free_cnt) else "FAIL",
        "results": results,
    }
    with open(os.path.join(EVIDENCE_DIR, "HISTORICAL_REGRESSION_RESULTS.json"), "w") as f:
        json.dump(hist_doc, f, indent=2)
    print(f"I13 historical regressions: {passed_cnt}/{ub_free_cnt} UB-free PASS ({ub_excl_cnt} honest UB exclusions out of {len(results)} registered)", flush=True)
    return hist_doc


def build_tmp_mutant_zcc(mut_dir, mut_id, patch_fn):
    """Build an isolated mutated zcc binary strictly inside mut_dir without touching worktree."""
    src_part5 = open(os.path.join(ROOT, "part5.c"), "r", encoding="utf-8").read()
    patched_part5 = patch_fn(src_part5)
    mut_part5 = os.path.join(mut_dir, "part5_mut.c")
    with open(mut_part5, "w", encoding="utf-8") as f:
        f.write(patched_part5)

    part_order = [
        "part1.c", "part0_pp.c", "part2.c", "part3.c", "ir.h", "ir_emit_dispatch.h",
        "sym_type_ast_ir.c", "part4.c", "zcc_ast_serializer.c", mut_part5,
        "part7_rust.c", "part6_arm.c", "part6_riscv.c", "part6_wasm.c", "part6_ptx.c",
        "ir.c", "ir_to_x86.c", "regalloc.c", "ir_telemetry_stub.c",
        "forgezero_receipt_stub.c", "zcc_layout.c", "zcc_layout_dump.c", "zcc_static_assert.c",
    ]
    mut_zcc_c = os.path.join(mut_dir, "zcc_mut.c")
    with open(mut_zcc_c, "wb") as out:
        for p in part_order:
            fp = p if os.path.isabs(p) else os.path.join(ROOT, p)
            with open(fp, "rb") as srcf:
                out.write(srcf.read())

    # Extract exact extra C source list from Makefile
    extra_srcs = [
        "compiler_passes.c", "compiler_passes_ir.c", "ir_pass_manager.c", "ir_pass_warden.c",
        "ir_pass_taint.c", "ir_pass_healer.c", "ir_symbolic_cfg.c", "ir_dominance.c",
        "ir_ssa.c", "evm_lifter.c", "ir_vuln_tag.c", "ir_to_evm.c", "ir_evm_stack.c",
        "src/ir_lower_float.c", "src/x86_codegen_sse.c", "src/evm/decompiler.c", "src/evm/jit.c",
        "src/evm/symbolic.c", "src/evm/memory_v2.c", "src/evm/abi_extractor.c", "src/evm/jit_memory.c",
        "src/evm/proof_export.c", "src/evm/ipc_bridge.c", "src/evm/yul_weaver.c",
        "src/evm/yul_fixed_point.c", "src/evm/yul_frontend.c", "src/gfx/sdf_compiler.c",
        "src/gfx/mesh_warden.c", "src/evm/evm_symbolic_harness.c", "ir_telemetry.c",
        "zcc_telemetry.c", "src/zcc_oracle_substrate.c", "src/elf_emit.c", "src/codegen.c",
        "src/ir_serialization.c", "src/zcc_smt_prover.c", "src/gguf_emit.c", "src/zld.c",
        "src/zcc_resource_oracle.c", "transient_state.c", "zcc_lucky_alert_injector.c",
        "src/opt/ir_verify.c", "src/opt/zcc_ir_opt_helpers.c", "src/opt/instcombine_pass.c",
        "src/opt/instcombine_rules.c", "src/opt/instcombine_dispatch.c", "src/opt/sccp_pass.c",
        "src/opt/cfg_simplify_pass.c", "src/opt/clone_remap.c", "src/opt/loop_validator.c",
        "src/opt/loop_unroll_pass.c", "src/opt/inline_pass.c", "src/opt/pointer_ssa.c",
        "src/opt/prime_v2_regalloc_opt.c", "src/opt/q_licm_pass.c", "src/opt/cap_tripwire.c",
        "src/evm/evm2native_pass.c", "src/evm/evm2native_fuzzer.c", "src/zk/zk_air_trace.c",
        "src/zk/zk_witness_bridge.c", "src/zk/zk_stark_emit.c", "src/codegen/avxzkd_jit_x86.c",
        "src/engine/zcc_hyper_engine.c", "src/ai/bare_gguf_jit.c", "src/optics/optiqpu_emitter.c",
        "src/dynamic/oneiro_kernel.c", "src/crypto/fhe_encrypted_ssa.c", "src/crypto/lattice_guard.c",
        "src/concurrency/chrono_spec.c", "src/neuromorphic/zcc_neuromorphic.c",
        "src/vector/zcc_hyper_vector_db.c", "src/quantum/zcc_topological_qpu.c",
        "src/physics/zcc_celestial_nbody.c", "src/zk/zcc_pq_light_client.c",
        "src/security/zcc_enclave_seal.c", "src/wasm_emit.c", "src/arm64_codegen.c",
        "src/riscv_codegen.c", "src/win64_pe_emit.c", "src/quantum/zcc_qasm_parser.c",
        "src/quantum/zcc_qasm_sim.c", "src/quantum/zcc_qasm_stabilizer.c",
        "src/quantum/zcc_qasm_opt.c", "src/quantum/zcc_qasm_c_emit.c",
        "src/quantum/zcc_qasm_clifford_t.c", "src/zcc_binary_vector_engine.c", "src/part6_spirv.c",
    ]
    mut_bin = os.path.join(mut_dir, f"zcc_{mut_id}")
    cmd = [
        "cc", "-O0", "-w", "-fno-asynchronous-unwind-tables", "-g0", "-DZCC_REAL_TELEMETRY",
        f"-I{ROOT}/include", f"-I{ROOT}", "-Dmain=zcc_main", "-o", mut_bin,
        mut_zcc_c, *[os.path.join(ROOT, s) for s in extra_srcs], "-lm", "-Wl,-s",
    ]
    r = subprocess.run(cmd, cwd=mut_dir, capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"Mutant {mut_id} build failed: {r.stderr[:500]}")
    return mut_bin


def replace_exact(src, old, new, label):
    cnt = src.count(old)
    if cnt != 1:
        raise RuntimeError(f"Mutant patch {label} matched {cnt} times instead of 1")
    return src.replace(old, new, 1)


def run_mutation_controls_i14():
    """I14: 4 deliberate isolated /tmp defect mutations proving real detection/minimization/isolation/diff."""
    os.makedirs(MIN_DIR, exist_ok=True)
    healthy_zcc = os.path.join(ROOT, "zcc")

    mutants = [
        {
            "id": "M1_stale_bb_slots_full_clear_omitted",
            "description": "Omit belt_bb_reset_all(st) on BELT_EV_FULL_CLEAR in belt_bb_apply_transition so %rbp slots go stale across arithmetic modifying %rax",
            "expected_culprit": "-fno-loadstore",
            "patch": lambda s: replace_exact(
                s,
                "    case BELT_EV_LABEL_MERGE:\n    case BELT_EV_FULL_CLEAR:\n    case BELT_EV_NONE:\n    default:\n      belt_bb_reset_all(st);\n      break;",
                "    case BELT_EV_LABEL_MERGE:\n      belt_bb_reset_all(st);\n      break;\n    case BELT_EV_FULL_CLEAR:\n      /* MUTANT M1: omitted reset on clobbering arithmetic/call */\n      break;\n    case BELT_EV_NONE:\n    default:\n      belt_bb_reset_all(st);\n      break;",
                "M1",
            ),
            "reproducer_c": r'''#include <stdint.h>
#include <stdio.h>
volatile int64_t g1m = 100;
__attribute__((noinline))
static int64_t trigger_m1(int64_t a0, int64_t a1, int64_t a2) {
    int64_t v0 = a0 + 1, v1 = a1 + 2, v2 = a2 + 3, v3 = a0 + a1;
    int64_t v4 = a1 + a2, v5 = a0 ^ a2, v6 = v0 + v1, v7 = v2 + v3;
    int64_t v8 = v4 + v5, v9 = v6 ^ v7, v10 = v7 ^ v8, v11 = v8 ^ v9, v12 = v0 ^ v10;
    int64_t s1 = v10;
    int64_t mod = s1 + 77;
    int64_t s2 = v10;
    return s1 + mod + s2 + v0 + v1 + v2 + v3 + v4 + v5 + v6 + v7 + v8 + v9 + v11 + v12;
}
int main(void) {
    printf("%lld\n", (long long)trigger_m1(g1m, g1m + 1, g1m + 2));
    return 0;
}
''',
        },
        {
            "id": "M2_volatile_barrier_erasure",
            "description": "Skip belt_bb_reset_all(st) on BELT_EV_VOLATILE_TAG/VOLATILE_INSN so # volatile load clobbers %rax without invalidating cached -N(%rbp) slot",
            "expected_culprit": "-fno-loadstore",
            "patch": lambda s: replace_exact(
                s,
                "    case BELT_EV_VOLATILE_TAG:\n      st->volatile_next = 1;\n      belt_bb_reset_all(st);\n      break;\n    case BELT_EV_VOLATILE_INSN:\n      st->volatile_next = 0;\n      belt_bb_reset_all(st);\n      break;",
                "    case BELT_EV_VOLATILE_TAG:\n      st->volatile_next = 1;\n      break;\n    case BELT_EV_VOLATILE_INSN:\n      st->volatile_next = 0;\n      break;",
                "M2",
            ),
            "reproducer_c": r'''#include <stdint.h>
#include <stdio.h>
volatile int64_t g2m = 77;
__attribute__((noinline))
static int64_t trigger_m2(int64_t a0, int64_t a1, int64_t a2) {
    volatile int64_t vt = 888;
    int64_t v0 = a0 + 1, v1 = a1 + 2, v2 = a2 + 3, v3 = a0 + a1;
    int64_t v4 = a1 + a2, v5 = a0 ^ a2, v6 = v0 + v1, v7 = v2 + v3;
    int64_t v8 = v4 + v5, v9 = v6 ^ v7, v10 = v7 ^ v8, v11 = v8 ^ v9, v12 = v0 ^ v10;
    int64_t t1 = v10;
    int64_t d = vt;
    int64_t t2 = v10;
    return t1 + d + t2 + v0 + v1 + v2 + v3 + v4 + v5 + v6 + v7 + v8 + v9 + v11 + v12;
}
int main(void) {
    printf("%lld\n", (long long)trigger_m2(g2m, g2m + 1, g2m + 2));
    return 0;
}
''',
        },
        {
            "id": "M3_peephole_upper32_neg1_truncation",
            "description": "Relax movq $pos_imm32 -> movl $pos_imm32 check in belt_peephole_pass to imm >= -1, causing zero-extension of -1 to 0xffffffff",
            "expected_culprit": "-fno-peephole",
            "patch": lambda s: replace_exact(
                s,
                "    if ((only_phase == 0 || only_phase == 1) && g_opt_peephole && strncmp(s, \"    movq $\", 10) == 0) {\n      long long imm = 0;\n      char expect[64];\n      if (sscanf(s, \"    movq $%lld, %%rax\", &imm) == 1 && imm > 0 && imm <= 2147483647LL) {",
                "    if ((only_phase == 0 || only_phase == 1) && g_opt_peephole && strncmp(s, \"    movq $\", 10) == 0) {\n      long long imm = 0;\n      char expect[64];\n      if (sscanf(s, \"    movq $%lld, %%rax\", &imm) == 1 && imm >= -1 && imm <= 2147483647LL) {",
                "M3",
            ),
            "reproducer_c": r'''#include <stdint.h>
#include <stdio.h>
volatile int64_t g3m = 42;
__attribute__((noinline))
static int64_t trigger_m3(int64_t a) {
    int64_t neg = -1;
    return a + neg;
}
int main(void) {
    printf("%lld\n", (long long)trigger_m3(g3m));
    return 0;
}
''',
        },
        {
            "id": "M4_branch_merge_label_leak",
            "description": "Omit belt_bb_reset_all(st) on BELT_EV_LABEL_MERGE inside belt_bb_apply_transition so taken-branch stack cache leaks across merge label",
            "expected_culprit": "-fno-loadstore",
            "patch": lambda s: replace_exact(
                s,
                "    case BELT_EV_LABEL_MERGE:\n    case BELT_EV_FULL_CLEAR:\n    case BELT_EV_NONE:\n    default:\n      belt_bb_reset_all(st);\n      break;",
                "    case BELT_EV_LABEL_MERGE:\n      /* MUTANT M4: omit reset across branch merge label */\n      break;\n    case BELT_EV_FULL_CLEAR:\n    case BELT_EV_NONE:\n    default:\n      belt_bb_reset_all(st);\n      break;",
                "M4",
            ),
            "reproducer_c": r'''#include <stdint.h>
#include <stdio.h>
volatile int64_t g4m = 100;
volatile int gc4m = 0;
__attribute__((noinline))
static int64_t trigger_m4(int cond, int64_t a0, int64_t a1, int64_t a2) {
    int64_t v0 = a0 + 1, v1 = a1 + 2, v2 = a2 + 3, v3 = a0 + a1;
    int64_t v4 = a1 + a2, v5 = a0 ^ a2, v6 = v0 + v1, v7 = v2 + v3;
    int64_t v8 = v4 + v5, v9 = v6 ^ v7, v10 = v7 ^ v8, v11 = v8 ^ v9, v12 = v0 ^ v10;
    int64_t v13 = v1 ^ v11, v14 = v2 ^ v12, v15 = v3 ^ v13;
    if (cond) {
        v10 = a2 + 555;
        v11 = a1 + 333;
        v12 = a0 + 111;
    }
    int64_t r = v12 + v11 + v10;
    return r + v0 + v1 + v2 + v3 + v4 + v5 + v6 + v7 + v8 + v9 + v13 + v14 + v15;
}
int main(void) {
    printf("%lld|%lld\n",
           (long long)trigger_m4(gc4m, g4m, g4m + 1, g4m + 2),
           (long long)trigger_m4(1, g4m, g4m + 1, g4m + 2));
    return 0;
}
''',
        },
    ]

    mutation_report = []
    isolation_matrix = {}
    asm_diffs = {}
    all_detected = True

    with tempfile.TemporaryDirectory(prefix="orthotes_mutants_") as mut_root:
        for m in mutants:
            mid = m["id"]
            print(f"[I14] Building & testing {mid} ...", flush=True)
            mdir = os.path.join(mut_root, mid)
            os.makedirs(mdir)
            orig_c = os.path.join(MIN_DIR, f"original_{mid}.c")
            min_c = os.path.join(MIN_DIR, f"minimized_{mid}.c")
            with open(orig_c, "w") as f:
                f.write(m["reproducer_c"])

            # Verify UB-free first + healthy zcc passes cleanly!
            ub = check_defined_behavior_i04(orig_c)
            healthy_bad, _ = eval_mismatch(healthy_zcc, ["-O2"], orig_c)
            if not ub["ub_free"] or healthy_bad:
                raise RuntimeError(f"Sanity precheck failed on healthy zcc or UBSan for {mid}: ub={ub}, healthy_bad={healthy_bad}")

            mut_zcc = build_tmp_mutant_zcc(mdir, mid, m["patch"])
            mut_bad, mut_detail = eval_mismatch(mut_zcc, ["-O2"], orig_c)

            # Check whether -fverify-opt-state catches M1/M2/M4 directly (even before runtime diff!)
            env_fatal = {"ZCC_VERIFY_OPT_STATE_FATAL": "1"}
            verify_out = compile_and_run_single(mut_zcc, ["-O2", "-fverify-opt-state"], orig_c, mdir, env_extra=env_fatal)
            shadow_caught = (not verify_out["ok"] and verify_out.get("rc") == 2)

            if not mut_bad and not shadow_caught:
                all_detected = False

            # Run I05 minimization + I06 isolation + I07/I08 semantic asm diff on mut_zcc
            min_txt = delta_minimize_i05(mut_zcc, ["-O2"], m["reproducer_c"]) if mut_bad else m["reproducer_c"]
            with open(min_c, "w") as f:
                f.write(min_txt)

            iso = isolate_passes_i06(mut_zcc, min_c)
            isolation_matrix[mid] = iso
            culprit_flag = iso.get("bisection_culprit") or (iso["fixing_single_toggles"][0] if iso["fixing_single_toggles"] else "-fno-loadstore")
            asm_diff = semantic_asm_diff_i07_i08(mut_zcc, ["-O2"], mut_zcc, ["-O2", culprit_flag], min_c)
            asm_diffs[mid] = asm_diff

            mutation_report.append({
                "id": mid,
                "description": m["description"],
                "ub_classification": ub["classification"],
                "healthy_zcc_passed": not healthy_bad,
                "mutant_wrong_code_or_crash_detected": mut_bad,
                "mutant_shadow_verifier_caught": shadow_caught,
                "detected_overall": bool(mut_bad or shadow_caught),
                "mismatch_detail": mut_detail,
                "original_file": os.path.relpath(orig_c, ROOT),
                "minimized_file": os.path.relpath(min_c, ROOT),
                "orig_lines": len(m["reproducer_c"].splitlines()),
                "min_lines": len(min_txt.splitlines()),
                "expected_culprit": m["expected_culprit"],
                "isolated_culprit": iso.get("bisection_culprit"),
                "fixing_toggles": iso["fixing_single_toggles"],
            })
            print(f"[I14 {mid}] wrong_code={mut_bad} shadow_caught={shadow_caught} fixing={iso['fixing_single_toggles']}", flush=True)

    with open(os.path.join(EVIDENCE_DIR, "MUTATION_CONTROLS.json"), "w") as f:
        json.dump({
            "gate": "I14",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "total_mutants": len(mutation_report),
            "detected_mutants": sum(1 for r in mutation_report if r["detected_overall"]),
            "verdict": "PASS" if all_detected else "FAIL",
            "mutants": mutation_report,
        }, f, indent=2)

    with open(os.path.join(EVIDENCE_DIR, "PASS_ISOLATION_MATRIX.json"), "w") as f:
        json.dump({
            "gate": "I06",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "isolated_cases": isolation_matrix,
        }, f, indent=2)

    with open(os.path.join(EVIDENCE_DIR, "ASSEMBLY_SEMANTIC_DIFF.json"), "w") as f:
        json.dump({
            "gate": "I07_I08",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "diffs": asm_diffs,
        }, f, indent=2)

    if not all_detected:
        raise RuntimeError("One or more deliberate defect mutations went undetected!")


def summarize_state_traces():
    trace_path = os.path.join(EVIDENCE_DIR, "OPTIMIZER_STATE_TRANSITIONS.jsonl")
    total = 0
    violations = []
    event_counts = {}
    if os.path.exists(trace_path):
        with open(trace_path, "r") as f:
            for ln in f:
                s = ln.strip()
                if not s:
                    continue
                total += 1
                obj = json.loads(s)
                ev = obj.get("event", "unknown")
                event_counts[ev] = event_counts.get(ev, 0) + 1
                if not obj.get("invariant_ok", True) or ev == "verify_violation":
                    violations.append(obj)
    out = {
        "gate": "I09_I12",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "trace_events_observed": total,
        "event_counts": event_counts,
        "stale_state_violation_count": len(violations),
        "violations": violations,
        "verdict": "PASS" if (total > 0 and len(violations) == 0) else "FAIL",
    }
    with open(os.path.join(EVIDENCE_DIR, "STALE_STATE_VIOLATIONS.json"), "w") as f:
        json.dump(out, f, indent=2)
    print(f"I09/I12 trace events={total}, violations={len(violations)}", flush=True)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in ("all", "regressions"):
        run_historical_regressions_i13()
    if mode in ("all", "mutations"):
        run_mutation_controls_i14()
    if mode in ("all", "regressions", "traces"):
        summarize_state_traces()


if __name__ == "__main__":
    main()
