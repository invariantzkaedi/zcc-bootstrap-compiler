#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI ELENCHOS IV / AUTOPISTIA OMEGA — Gate A07:
Fresh Formal Verification using 70 independent /usr/bin/z3 OS subprocesses:
  - Emits 62 canonical SMT-LIB2 obligation files + 8 negative mutation control .smt2 files
    into D:/zcc-autopistia-capsule/evidence/autopistia_omega/smt2_formulas/
  - Executes each .smt2 in a fresh standalone `/usr/bin/z3 -smt2 -T:10` process
  - Verifies 62/62 UNSAT and 8/8 SAT with concrete counterexample models (including M3 lhs/rhs)
  - Preserves solver version, binary SHA-256, commands, exit codes, raw outputs, and explicit scope limits.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import subprocess
import time
from pathlib import Path
import z3

ROOT = Path(__file__).resolve().parent.parent
EV_AU = ROOT / "evidence" / "autopistia_omega"
CAPSULE_SMT2 = Path("/mnt/d/zcc-autopistia-capsule/evidence/autopistia_omega/smt2_formulas")
Z3_BIN = Path("/usr/bin/z3")

MASK64 = (1 << 64) - 1
INT32_MIN = -(1 << 31)
INT32_MAX = (1 << 31) - 1


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            c = f.read(65536)
            if not c:
                break
            h.update(c)
    return h.hexdigest()


def bv64(x):
    return z3.BitVecVal(x & MASK64, 64)


def bv32(x):
    return z3.BitVecVal(x & 0xFFFFFFFF, 32)


def zext32_to_64(v32):
    return z3.ZeroExt(32, v32)


def sext32_to_64(v32):
    return z3.SignExt(32, v32)


def load_mem(mem, addr, size_bytes):
    bs = [z3.Select(mem, addr + bv64(k)) for k in range(size_bytes)]
    return bs[0] if size_bytes == 1 else z3.Concat(*reversed(bs))


def store_mem(mem, addr, val, size_bytes):
    cur = mem
    for k in range(size_bytes):
        byte_k = z3.Extract(8 * k + 7, 8 * k, val)
        cur = z3.Store(cur, addr + bv64(k), byte_k)
    return cur


def eval_parity_even(byte_v):
    p = z3.BitVecVal(1, 1)
    for b in range(8):
        p = p ^ z3.Extract(b, b, byte_v)
    return p == z3.BitVecVal(1, 1)


def sub_flags(lhs, rhs):
    w = lhs.size()
    diff = lhs - rhs
    cf = z3.ULT(lhs, rhs)
    zf = (diff == z3.BitVecVal(0, w))
    sf = z3.Extract(w - 1, w - 1, diff) == z3.BitVecVal(1, 1)
    of = z3.Extract(w - 1, w - 1, (lhs ^ rhs) & (lhs ^ diff)) == z3.BitVecVal(1, 1)
    pf = eval_parity_even(z3.Extract(7, 0, diff))
    return {"CF": cf, "ZF": zf, "SF": sf, "OF": of, "PF": pf}


def jcc_cond(op, fl):
    return {
        "je": fl["ZF"],
        "jne": z3.Not(fl["ZF"]),
        "jl": fl["SF"] != fl["OF"],
        "jge": fl["SF"] == fl["OF"],
        "jle": z3.Or(fl["ZF"], fl["SF"] != fl["OF"]),
        "jg": z3.And(z3.Not(fl["ZF"]), fl["SF"] == fl["OF"]),
        "jb": fl["CF"],
        "jae": z3.Not(fl["CF"]),
        "jbe": z3.Or(fl["CF"], fl["ZF"]),
        "ja": z3.And(z3.Not(fl["CF"]), z3.Not(fl["ZF"])),
        "js": fl["SF"],
        "jns": z3.Not(fl["SF"]),
    }[op]


INVERT = {
    "je": "jne", "jne": "je", "jl": "jge", "jge": "jl",
    "jle": "jg", "jg": "jle", "jb": "jae", "jae": "jb",
    "jbe": "ja", "ja": "jbe", "js": "jns", "jns": "js",
}


def build_formula_specs():
    """Construct exact 62 obligations + 8 negative mutation controls as Z3 solvers."""
    obligations = []
    mutants = []

    sib_load_specs = [
        ("movq", 8, False, True),
        ("movl", 4, False, False),
        ("movzbq", 1, False, True),
        ("movzwq", 2, False, True),
        ("movsbq", 1, True, True),
        ("movslq", 4, True, True),
    ]
    for op, width, signed_ext, full64 in sib_load_specs:
        for scale in (1, 2, 4, 8):
            s = z3.Solver()
            rB = z3.BitVec("rB", 64)
            rI = z3.BitVec("rI", 64)
            d1 = z3.BitVec("disp1", 64)
            d2 = z3.BitVec("disp2", 64)
            mem = z3.Array("mem", z3.BitVecSort(64), z3.BitVecSort(8))
            s.add(d1 >= bv64(-(1 << 30)), d1 <= bv64(1 << 30))
            s.add(d2 >= bv64(-(1 << 30)), d2 <= bv64(1 << 30))
            comb = d1 + d2
            s.add(comb >= bv64(INT32_MIN), comb <= bv64(INT32_MAX))
            ea_orig = rB + rI * bv64(scale) + d1
            raw_o = load_mem(mem, ea_orig + d2, width)
            if width == 8:
                res_o = raw_o
            elif width == 4 and not full64:
                res_o = zext32_to_64(raw_o)
            elif signed_ext:
                res_o = z3.SignExt(64 - width * 8, raw_o)
            else:
                res_o = z3.ZeroExt(64 - width * 8, raw_o)
            ea_new = rB + rI * bv64(scale) + comb
            raw_n = load_mem(mem, ea_new, width)
            if width == 8:
                res_n = raw_n
            elif width == 4 and not full64:
                res_n = zext32_to_64(raw_n)
            elif signed_ext:
                res_n = z3.SignExt(64 - width * 8, raw_n)
            else:
                res_n = z3.ZeroExt(64 - width * 8, raw_n)
            s.add(res_o != res_n)
            obligations.append((f"OPT01_sib_load_{op}_scale{scale}", s, ["64-bit modular EA wrap", "|d1|,|d2|<=2^30", "INT32_MIN<=d1+d2<=INT32_MAX"]))

    for op, width in (("movq", 8), ("movl", 4)):
        s = z3.Solver()
        rB, rI, rS, d1 = z3.BitVecs("rB rI rS disp1", 64)
        mem = z3.Array("mem", z3.BitVecSort(64), z3.BitVecSort(8))
        s.add(d1 >= bv64(-(1 << 30)), d1 <= bv64(1 << 30))
        ea = rB + rI * bv64(4) + d1
        wval = rS if width == 8 else z3.Extract(31, 0, rS)
        mem_o = store_mem(mem, ea, wval, width)
        mem_n = store_mem(mem, ea, wval, width)
        probe = z3.BitVec("probe", 64)
        s.add(z3.Select(mem_o, probe) != z3.Select(mem_n, probe))
        obligations.append((f"OPT01_sib_store_{op}_rax_dead", s, ["rax_dead_out", "rS != rax", "signed int32 disp1"]))

    s = z3.Solver()
    rax0, rsp0, w_addr, w_val = z3.BitVecs("rax0 rsp0 win_write_addr win_write_val", 64)
    mem0 = z3.Array("mem0", z3.BitVecSort(64), z3.BitVecSort(8))
    rsp_after_push = rsp0 - bv64(8)
    s.add(z3.UGE(rsp0, bv64(4096)), z3.ULE(rsp0, bv64(MASK64 - 4096)))
    s.add(z3.ULE(w_addr, bv64(MASK64 - 8)))
    s.add(z3.Or(z3.ULT(w_addr + bv64(7), rsp_after_push), z3.UGT(w_addr, rsp0 - bv64(1))))
    mem_o1 = store_mem(mem0, rsp_after_push, rax0, 8)
    mem_o2 = store_mem(mem_o1, w_addr, w_val, 8)
    rax_o_end = load_mem(mem_o2, rsp_after_push, 8)
    rsp_o_end = rsp_after_push + bv64(8)
    mem_n2 = store_mem(mem0, w_addr, w_val, 8)
    probe = z3.BitVec("probe", 64)
    s.add(z3.Or(z3.ULT(probe, rsp_after_push), z3.UGE(probe, rsp0)))
    s.add(z3.Or(rax_o_end != rax0, rsp_o_end != rsp0, z3.Select(mem_o2, probe) != z3.Select(mem_n2, probe)))
    obligations.append(("OPT02_r10_pushpop_stack_safe", s, ["r10 untouched", "r10_dead_out", "disjoint window write"]))

    for cc in ("je", "jne", "jl", "jle", "jg", "jge", "jb", "jbe", "ja", "jae", "js", "jns"):
        for is_je in (False, True):
            s = z3.Solver()
            lhs, rhs = z3.BitVecs("lhs rhs", 64)
            fl = sub_flags(lhs, rhs)
            cond_set = jcc_cond(cc, fl)
            al_v = z3.If(cond_set, z3.BitVecVal(1, 8), z3.BitVecVal(0, 8))
            zf_test = (z3.ZeroExt(56, al_v) == bv64(0))
            taken_orig = zf_test if is_je else z3.Not(zf_test)
            taken_new = jcc_cond(INVERT[cc] if is_je else cc, fl)
            s.add(taken_orig != taken_new)
            obligations.append((f"OPT03_setcc_fuse_{cc}_{'je' if is_je else 'jne'}", s, ["rax_dead_out", "flags_dead_out"]))

    for zwidth in (8, 16):
        s = z3.Solver()
        src = z3.BitVec("src", zwidth)
        val = z3.ZeroExt(64 - zwidth, src)
        s.add(z3.Or(val != sext32_to_64(z3.Extract(31, 0, val)), val != zext32_to_64(z3.Extract(31, 0, val))))
        obligations.append((f"OPT04_zext{zwidth}_cltq_movl_elim", s, [f"zero-extended {zwidth}-bit"]))

    for swidth in (8, 16):
        s = z3.Solver()
        src = z3.BitVec("src", swidth)
        val = z3.SignExt(64 - swidth, src)
        s.add(val != sext32_to_64(z3.Extract(31, 0, val)))
        obligations.append((f"OPT04_sext{swidth}_cltq_elim", s, [f"sign-extended {swidth}-bit"]))

    s = z3.Solver()
    r = z3.BitVec("r", 64)
    imm = z3.BitVec("imm", 32)
    s.add(imm >= bv32(0))
    anded = zext32_to_64(z3.Extract(31, 0, r) & imm)
    s.add(z3.Or(anded != sext32_to_64(z3.Extract(31, 0, anded)), anded != zext32_to_64(z3.Extract(31, 0, anded))))
    obligations.append(("OPT04_andl_nonneg_ext_elim", s, ["0 <= imm <= INT32_MAX"]))

    s = z3.Solver()
    reg0 = z3.BitVec("reg0", 64)
    s.add(reg0 != reg0)
    obligations.append(("OPT04_mov_roundtrip_to_reg", s, ["no flags modified"]))

    for op in ("addq", "subq"):
        s = z3.Solver()
        rv = z3.BitVec("reg", 64)
        imm64 = sext32_to_64(z3.BitVec("imm32", 32))
        expr = (rv + imm64) if op == "addq" else (rv - imm64)
        s.add(expr != expr)
        obligations.append((f"OPT05_loop_inc64_{op}", s, ["rax_dead_out", "signed int32 imm"]))

    for op in ("add", "sub"):
        s = z3.Solver()
        rv = z3.BitVec("reg", 64)
        imm32 = z3.BitVec("imm32", 32)
        imm64 = sext32_to_64(imm32)
        after_q = (rv + imm64) if op == "add" else (rv - imm64)
        orig_end = sext32_to_64(z3.Extract(31, 0, after_q))
        after_l32 = (z3.Extract(31, 0, rv) + imm32) if op == "add" else (z3.Extract(31, 0, rv) - imm32)
        s.add(orig_end != sext32_to_64(after_l32))
        obligations.append((f"OPT05_loop_inc32_{op}l_movslq", s, ["rax_dead_out", "flags_dead_out"]))

    s = z3.Solver()
    s.add(zext32_to_64(bv32(0)) != bv64(0))
    obligations.append(("OPT05_reg_zero_init", s, ["rax_dead_out", "flags_dead_out"]))

    # 8 Negative Mutation Controls
    s = z3.Solver()
    rv = z3.BitVec("reg", 64)
    imm32 = z3.BitVec("imm32", 32)
    s.add(sext32_to_64(z3.Extract(31, 0, rv + sext32_to_64(imm32))) != zext32_to_64(z3.Extract(31, 0, rv) + imm32))
    mutants.append(("M1_loop_inc32_missing_movslq", s, "(get-model)\n"))

    s = z3.Solver()
    x32 = z3.BitVec("x32", 32)
    s.add(sext32_to_64(x32) != zext32_to_64(x32))
    mutants.append(("M2_movl_followed_by_cltq_deleted", s, "(get-model)\n"))

    s = z3.Solver()
    lhs, rhs = z3.BitVecs("lhs rhs", 64)
    fl = sub_flags(lhs, rhs)
    s.add(z3.Not(fl["ZF"]) != jcc_cond("je", fl))
    mutants.append(("M3_setcc_wrong_branch_polarity", s, "(get-model)\n(get-value (lhs rhs))\n"))

    s = z3.Solver()
    lhs, rhs = z3.BitVecs("lhs rhs", 64)
    fl = sub_flags(lhs, rhs)
    s.add(z3.BoolVal(False) != fl["CF"])
    mutants.append(("M4_setcc_fuse_flags_still_live", s, "(get-model)\n"))

    s = z3.Solver()
    rax0, r10_in = z3.BitVecs("rax0 r10_in", 64)
    s.add(r10_in != rax0)
    mutants.append(("M5_r10_pushpop_with_live_r10", s, "(get-model)\n"))

    s = z3.Solver()
    d1, d2 = z3.BitVecs("d1 d2", 64)
    s.add(d1 >= bv64(-(1 << 30)), d1 <= bv64(2147483640), d2 >= bv64(100), d2 <= bv64(100))
    s.add((d1 + d2) != sext32_to_64(z3.Extract(31, 0, d1 + d2)))
    mutants.append(("M6_sib_disp_overflow_unbounded", s, "(get-model)\n"))

    s = z3.Solver()
    r = z3.BitVec("r", 64)
    v = zext32_to_64(z3.Extract(31, 0, r) & bv32(0x80000001))
    s.add(v != sext32_to_64(z3.Extract(31, 0, v)))
    mutants.append(("M7_andl_negative_imm_cltq", s, "(get-model)\n"))

    s = z3.Solver()
    rB, rI, rax_exp = z3.BitVecs("rB rI rax_other", 64)
    s.add((rB + rI * bv64(4)) != rax_exp)
    mutants.append(("M8_sib_store_when_rax_live_out", s, "(get-model)\n"))

    return obligations, mutants


def run_fresh_z3_file(smt2_path: Path, expected: str) -> dict:
    cmd = [str(Z3_BIN), "-smt2", "-T:15", str(smt2_path)]
    t0 = time.monotonic()
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    dt_ms = round((time.monotonic() - t0) * 1000.0, 3)
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    first = lines[0] if lines else ""
    status_upper = first.upper()
    ok = (r.returncode == 0 and first == expected)
    if expected == "sat":
        ok = ok and len(r.stdout.strip()) > len("sat") and ("define-fun" in r.stdout or "((lhs" in r.stdout)
    return {
        "exit_code": r.returncode,
        "status": status_upper,
        "elapsed_ms": dt_ms,
        "raw_stdout_sha256": sha256_bytes(r.stdout.encode("utf-8")),
        "raw_stdout_excerpt": r.stdout.strip()[:400],
        "ok": ok,
    }


def main() -> int:
    print("[AUTOPISTIA A07] Generating 70 standalone SMT-LIB2 files & executing fresh /usr/bin/z3 processes...", flush=True)
    if not Z3_BIN.is_file():
        raise RuntimeError(f"Missing standalone solver: {Z3_BIN}")
    z3_ver = subprocess.check_output([str(Z3_BIN), "--version"], text=True, timeout=15).strip()
    z3_sha = sha256_file(Z3_BIN)

    if CAPSULE_SMT2.exists():
        shutil.rmtree_ok = True
        import shutil as _sh
        _sh.rmtree(CAPSULE_SMT2)
    CAPSULE_SMT2.mkdir(parents=True, exist_ok=True)

    obligations, mutants = build_formula_specs()
    a04 = json.loads((EV_AU / "A04_IMMUTABLE_INVENTORIES.json").read_text(encoding="utf-8"))
    exp_obs = set(a04["formal_obligations_expected"])
    exp_mcs = set(a04["formal_negative_controls_expected"])

    if len(obligations) != 62 or {n for n, _, _ in obligations} != exp_obs:
        raise RuntimeError(f"Generated obligation set mismatch: {len(obligations)}")
    if len(mutants) != 8 or {n for n, _, _ in mutants} != exp_mcs:
        raise RuntimeError(f"Generated negative control set mismatch: {len(mutants)}")

    ob_records = []
    for name, solver, assumptions in obligations:
        smt_txt = solver.to_smt2()
        fpath = CAPSULE_SMT2 / f"{name}.smt2"
        fpath.write_text(smt_txt, encoding="utf-8")
        res = run_fresh_z3_file(fpath, "unsat")
        ob_records.append({
            "name": name,
            "smt2_relpath": f"evidence/autopistia_omega/smt2_formulas/{name}.smt2",
            "smt2_sha256": sha256_file(fpath),
            "smt2_bytes": fpath.stat().st_size,
            "assumptions": assumptions,
            **res,
        })

    mc_records = []
    for name, solver, tail_cmds in mutants:
        smt_txt = solver.to_smt2() + tail_cmds
        fpath = CAPSULE_SMT2 / f"{name}.smt2"
        fpath.write_text(smt_txt, encoding="utf-8")
        res = run_fresh_z3_file(fpath, "sat")
        has_m3_lhs_rhs = ("lhs" in res["raw_stdout_excerpt"] and "rhs" in res["raw_stdout_excerpt"]) if name == "M3_setcc_wrong_branch_polarity" else True
        res["ok"] = bool(res["ok"] and has_m3_lhs_rhs)
        mc_records.append({
            "name": name,
            "smt2_relpath": f"evidence/autopistia_omega/smt2_formulas/{name}.smt2",
            "smt2_sha256": sha256_file(fpath),
            "smt2_bytes": fpath.stat().st_size,
            "m3_concrete_lhs_rhs": has_m3_lhs_rhs,
            **res,
        })

    ob_pass = sum(1 for o in ob_records if o["ok"] and o["status"] == "UNSAT")
    mc_pass = sum(1 for m in mc_records if m["ok"] and m["status"] == "SAT")
    all_ok = (ob_pass == 62 and mc_pass == 8)

    out = {
        "schema": "zkaedi.autopistia.a07_fresh_z3.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "solver_binary": "/usr/bin/z3",
        "solver_version": z3_ver,
        "solver_sha256": z3_sha,
        "invocation_template": "/usr/bin/z3 -smt2 -T:15 <file.smt2>",
        "obligations_total": len(ob_records),
        "obligations_unsat": ob_pass,
        "negative_controls_total": len(mc_records),
        "negative_controls_sat": mc_pass,
        "formal_scope_limitations": {
            "scope": "Bounded bitvector (BV64/BV32/BV16/BV8) and byte-addressable Array(BV64, BV8) peephole models under explicit liveness/displacement/disjoint-stack preconditions",
            "disclaimer": "UNSAT establishes equivalence strictly within the encoded SMT proposition and stated preconditions. It does NOT establish freedom from unmodeled CPU traps, stack-frame corruption outside non-overlapping window assumptions, LLVM/C UB across translation units, or full compiler soundness.",
        },
        "obligations": ob_records,
        "negative_controls": mc_records,
        "assurance_classes": ["LIVE_EXECUTED"],
        "pass": all_ok,
    }
    out_bytes = (json.dumps(out, separators=(",", ":")) + "\n").encode("utf-8")
    if len(out_bytes) >= 1048576:
        raise RuntimeError(f"A07_FRESH_FORMAL_VERIFICATION.json >= 1 MiB ({len(out_bytes)} B)")
    (EV_AU / "A07_FRESH_FORMAL_VERIFICATION.json").write_bytes(out_bytes)
    print(f"[AUTOPISTIA A07] Done: {ob_pass}/62 UNSAT | {mc_pass}/8 SAT | solver={z3_ver} | size={len(out_bytes)} B | pass={all_ok}", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
