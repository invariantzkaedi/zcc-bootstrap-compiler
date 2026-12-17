#!/usr/bin/env python3
"""
ZKAEDI DYNAMIS OMEGA — Formal Z3 SMT Verification + Negative Controls:
  Positive (expected UNSAT):
    D_Z3_01: 64-bit pointer row-base reassociation: (ptr + inv) + j == ptr + (inv + j)
    D_Z3_02: signed 32-bit no-overflow pointer reassociation: ptr + sext(inv + j) == (ptr + sext(inv)) + sext(j)
    D_Z3_03: dead upper cltq before 32-bit shll: (zext32(sext32(x)) << k) == (zext32(x) << k) (32-bit zero-extended result)
    D_Z3_04: movq %r10, %rax ; cmpl %r11d, %eax == cmpl %r11d, %r10d (flags ZF/SF/OF/CF identical)
  Negative Controls (expected SAT):
    D_Z3_NC01: 32-bit unsigned wrap: zext(inv32 + j32) != zext(inv32) + zext(j32)
    D_Z3_NC02: if %rax IS live-out directly after cltq, omitting cltq diverges from signed 64-bit value
    D_Z3_NC03: caller-saved register clobber across call diverges
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import subprocess
import time
from pathlib import Path

ROOT = Path("/mnt/d/zcc-dynamis-wt")
SMT_DIR = ROOT / "evidence" / "dynamis_omega" / "smt2"
OUT_JSON = ROOT / "evidence" / "dynamis_omega" / "DYNAMIS_Z3_PROOFS.json"
Z3_BIN = "/usr/bin/z3"

OBLIGATIONS = [
    {
        "id": "D_Z3_01_ptr_row_reassoc_u64",
        "kind": "positive",
        "expected": "unsat",
        "desc": "64-bit index pointer reassociation: ptr + 8*(inv + j) == (ptr + 8*inv) + 8*j",
        "smt2": """(set-logic QF_BV)
(declare-const ptr (_ BitVec 64))
(declare-const inv (_ BitVec 64))
(declare-const j (_ BitVec 64))
(define-fun esz () (_ BitVec 64) #x0000000000000008)
(define-fun lhs () (_ BitVec 64) (bvadd ptr (bvmul esz (bvadd inv j))))
(define-fun rhs () (_ BitVec 64) (bvadd (bvadd ptr (bvmul esz inv)) (bvmul esz j)))
(assert (distinct lhs rhs))
(check-sat)
""",
    },
    {
        "id": "D_Z3_02_ptr_row_reassoc_s32_no_ovf",
        "kind": "positive",
        "expected": "unsat",
        "desc": "Signed 32-bit no-overflow pointer reassociation: ptr + 8*sext(inv + j) == (ptr + 8*sext(inv)) + 8*sext(j)",
        "smt2": """(set-logic QF_BV)
(declare-const ptr (_ BitVec 64))
(declare-const inv (_ BitVec 32))
(declare-const j (_ BitVec 32))
(define-fun esz () (_ BitVec 64) #x0000000000000008)
(define-fun inv64 () (_ BitVec 64) ((_ sign_extend 32) inv))
(define-fun j64 () (_ BitVec 64) ((_ sign_extend 32) j))
(define-fun sum64 () (_ BitVec 64) (bvadd inv64 j64))
(assert (bvsle #xffffffff80000000 sum64))
(assert (bvsle sum64 #x000000007fffffff))
(define-fun lhs () (_ BitVec 64) (bvadd ptr (bvmul esz ((_ sign_extend 32) (bvadd inv j)))))
(define-fun rhs () (_ BitVec 64) (bvadd (bvadd ptr (bvmul esz inv64)) (bvmul esz j64)))
(assert (distinct lhs rhs))
(check-sat)
""",
    },
    {
        "id": "D_Z3_03_cltq_before_shll32",
        "kind": "positive",
        "expected": "unsat",
        "desc": "shll $k, %eax produces identical 64-bit zero-extended %rax with or without preceding cltq",
        "smt2": """(set-logic QF_BV)
(declare-const eax0 (_ BitVec 32))
(declare-const k32 (_ BitVec 32))
(assert (bvult k32 #x00000020))
(define-fun rax_after_cltq () (_ BitVec 64) ((_ sign_extend 32) eax0))
(define-fun eax_with_cltq () (_ BitVec 32) (bvshl ((_ extract 31 0) rax_after_cltq) k32))
(define-fun eax_no_cltq () (_ BitVec 32) (bvshl eax0 k32))
(define-fun rax_final_1 () (_ BitVec 64) ((_ zero_extend 32) eax_with_cltq))
(define-fun rax_final_2 () (_ BitVec 64) ((_ zero_extend 32) eax_no_cltq))
(assert (distinct rax_final_1 rax_final_2))
(check-sat)
""",
    },
    {
        "id": "D_Z3_04_movq_cmpl_fold",
        "kind": "positive",
        "expected": "unsat",
        "desc": "movq %r10, %rax ; cmpl %r11d, %eax sets identical ZF/SF/OF/CF as cmpl %r11d, %r10d",
        "smt2": """(set-logic QF_BV)
(declare-const r10 (_ BitVec 64))
(declare-const r11d (_ BitVec 32))
(define-fun rax1 () (_ BitVec 64) r10)
(define-fun eax1 () (_ BitVec 32) ((_ extract 31 0) rax1))
(define-fun r10d () (_ BitVec 32) ((_ extract 31 0) r10))
(assert (or (distinct (bvsub eax1 r11d) (bvsub r10d r11d))
            (distinct (bvslt eax1 r11d) (bvslt r10d r11d))
            (distinct (bvult eax1 r11d) (bvult r10d r11d))))
(check-sat)
""",
    },
    {
        "id": "D_Z3_NC01_u32_wrap_counterexample",
        "kind": "negative_control",
        "expected": "sat",
        "desc": "Negative control: 32-bit unsigned index wrap breaks pointer reassociation (SAT)",
        "smt2": """(set-logic QF_BV)
(declare-const ptr (_ BitVec 64))
(declare-const inv (_ BitVec 32))
(declare-const j (_ BitVec 32))
(define-fun esz () (_ BitVec 64) #x0000000000000008)
(define-fun inv64 () (_ BitVec 64) ((_ zero_extend 32) inv))
(define-fun j64 () (_ BitVec 64) ((_ zero_extend 32) j))
(define-fun lhs () (_ BitVec 64) (bvadd ptr (bvmul esz ((_ zero_extend 32) (bvadd inv j)))))
(define-fun rhs () (_ BitVec 64) (bvadd (bvadd ptr (bvmul esz inv64)) (bvmul esz j64)))
(assert (distinct lhs rhs))
(check-sat)
""",
    },
    {
        "id": "D_Z3_NC02_cltq_needed_for_64b_add",
        "kind": "negative_control",
        "expected": "sat",
        "desc": "Negative control: omitting cltq before 64-bit use (addq $1, %rax) diverges on negative int32 (SAT)",
        "smt2": """(set-logic QF_BV)
(declare-const x32 (_ BitVec 32))
(define-fun rax_with_cltq () (_ BitVec 64) (bvadd ((_ sign_extend 32) x32) #x0000000000000001))
(define-fun rax_no_cltq () (_ BitVec 64) (bvadd ((_ zero_extend 32) x32) #x0000000000000001))
(assert (distinct rax_with_cltq rax_no_cltq))
(check-sat)
""",
    },
    {
        "id": "D_Z3_NC03_caller_saved_across_call",
        "kind": "negative_control",
        "expected": "sat",
        "desc": "Negative control: allocating live-across-call variable into caller-saved %r8 allows clobber (SAT)",
        "smt2": """(set-logic QF_BV)
(declare-const v_before (_ BitVec 64))
(declare-const r8_clobbered_by_callee (_ BitVec 64))
(assert (distinct v_before r8_clobbered_by_callee))
(check-sat)
""",
    },
]


def main() -> int:
    t0 = time.time()
    SMT_DIR.mkdir(parents=True, exist_ok=True)
    ver = subprocess.check_output([Z3_BIN, "--version"], text=True, timeout=15).strip()
    results = []
    passed = 0
    for ob in OBLIGATIONS:
        sf = SMT_DIR / f"{ob['id']}.smt2"
        sf.write_text(ob["smt2"], encoding="utf-8")
        p = subprocess.run([Z3_BIN, str(sf)], text=True, capture_output=True, timeout=20)
        if p.returncode != 0:
            raise RuntimeError(f"z3 failed for {ob['id']}: {p.stderr}")
        got = p.stdout.strip().splitlines()[0].strip() if p.stdout.strip() else "error"
        ok = (got == ob["expected"])
        if ok:
            passed += 1
        results.append({
            "id": ob["id"],
            "relpath": str(sf.relative_to(ROOT)),
            "smt2_sha256": hashlib.sha256(sf.read_bytes()).hexdigest(),
            "kind": ob["kind"],
            "expected": ob["expected"],
            "observed": got,
            "ok": ok,
            "desc": ob["desc"],
        })
        print(f"  {ob['id']:35s} [{ob['kind']:16s}] -> {got:6s} (expected {ob['expected']}) {'PASS' if ok else 'FAIL'}", flush=True)

    doc = {
        "gate": "DYNAMIS_Z3_PROOFS",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "z3_version": ver,
        "total": len(OBLIGATIONS),
        "passed": passed,
        "results": results,
        "elapsed_s": round(time.time() - t0, 3),
        "verdict": "PASS" if passed == len(OBLIGATIONS) else "FAIL",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(doc, indent=2) + "\n")
    return 0 if passed == len(OBLIGATIONS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
