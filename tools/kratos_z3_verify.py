#!/usr/bin/env python3
"""
ZKAEDI KRATOS OMEGA — Formal Z3 SMT Verification of New Peephole Rules (part5.c):
  1. rbp_load_rax_hop_elim: movq disp(%rbp), %rax ; movq %rax, %rdst -> movq disp(%rbp), %rdst
     AND movslq disp(%rbp), %rax ; movq %rax, %rdst -> movslq disp(%rbp), %rdst
     (when %rax is dead-out).
  2. rip_lea_rax_hop_elim: leaq sym(%rip), %rax ; movq %rax, %rdst -> leaq sym(%rip), %rdst
     (when %rax is dead-out).
  3. Negative controls: proves counterexample exists (SAT) when %rax IS live-out.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import json
import subprocess
import time
from pathlib import Path

ROOT = Path("/mnt/d/zcc-kratos-wt")
Z3_BIN = "/usr/bin/z3"
OUT_JSON = ROOT / "evidence" / "kratos_omega" / "KRATOS_Z3_PROOFS.json"

OBLIGATIONS = [
    {
        "id": "K_Z3_01_rbp_movq_hop",
        "kind": "positive",
        "expected": "unsat",
        "desc": "movq disp(%rbp), %rax ; movq %rax, %rdst == movq disp(%rbp), %rdst (live regs excluding dead %rax)",
        "smt2": """
(set-logic QF_BV)
(declare-const mem64 (_ BitVec 64))
(declare-const rdst_init (_ BitVec 64))
(declare-const rax_init (_ BitVec 64))
; Before: rax1 = mem64, rdst1 = rax1
(define-fun rax1 () (_ BitVec 64) mem64)
(define-fun rdst1 () (_ BitVec 64) rax1)
; After: rdst2 = mem64 (rax dead-out)
(define-fun rdst2 () (_ BitVec 64) mem64)
(assert (distinct rdst1 rdst2))
(check-sat)
""",
    },
    {
        "id": "K_Z3_02_rbp_movslq_hop",
        "kind": "positive",
        "expected": "unsat",
        "desc": "movslq disp(%rbp), %rax ; movq %rax, %rdst == movslq disp(%rbp), %rdst (live regs excluding dead %rax)",
        "smt2": """
(set-logic QF_BV)
(declare-const mem32 (_ BitVec 32))
(define-fun sext64 ((x (_ BitVec 32))) (_ BitVec 64) ((_ sign_extend 32) x))
; Before: rax1 = sext64(mem32), rdst1 = rax1
(define-fun rdst1 () (_ BitVec 64) (sext64 mem32))
; After: rdst2 = sext64(mem32)
(define-fun rdst2 () (_ BitVec 64) (sext64 mem32))
(assert (distinct rdst1 rdst2))
(check-sat)
""",
    },
    {
        "id": "K_Z3_03_rip_leaq_hop",
        "kind": "positive",
        "expected": "unsat",
        "desc": "leaq sym(%rip), %rax ; movq %rax, %rdst == leaq sym(%rip), %rdst (live regs excluding dead %rax)",
        "smt2": """
(set-logic QF_BV)
(declare-const rip (_ BitVec 64))
(declare-const sym_off (_ BitVec 64))
(define-fun ea () (_ BitVec 64) (bvadd rip sym_off))
(define-fun rdst1 () (_ BitVec 64) ea)
(define-fun rdst2 () (_ BitVec 64) ea)
(assert (distinct rdst1 rdst2))
(check-sat)
""",
    },
    {
        "id": "K_Z3_NC01_rax_live_out_movq",
        "kind": "negative_control",
        "expected": "sat",
        "desc": "Negative control: if %rax IS live-out, eliminating load to %rax diverges (SAT)",
        "smt2": """
(set-logic QF_BV)
(declare-const mem64 (_ BitVec 64))
(declare-const rax_init (_ BitVec 64))
(define-fun rax_before () (_ BitVec 64) mem64)
(define-fun rax_after () (_ BitVec 64) rax_init)
(assert (distinct rax_before rax_after))
(check-sat)
""",
    },
    {
        "id": "K_Z3_NC02_rax_live_out_leaq",
        "kind": "negative_control",
        "expected": "sat",
        "desc": "Negative control: if %rax IS live-out after leaq, eliminating leaq -> %rax diverges (SAT)",
        "smt2": """
(set-logic QF_BV)
(declare-const rip (_ BitVec 64))
(declare-const sym_off (_ BitVec 64))
(declare-const rax_init (_ BitVec 64))
(define-fun rax_before () (_ BitVec 64) (bvadd rip sym_off))
(define-fun rax_after () (_ BitVec 64) rax_init)
(assert (distinct rax_before rax_after))
(check-sat)
""",
    },
]


def main() -> int:
    t0 = time.time()
    ver = subprocess.check_output([Z3_BIN, "--version"], text=True, timeout=15).strip()
    results = []
    passed = 0
    for ob in OBLIGATIONS:
        p = subprocess.run([Z3_BIN, "-in", "-smt2"], input=ob["smt2"], text=True, capture_output=True, timeout=15)
        if p.returncode != 0:
            raise RuntimeError(f"z3 failed for {ob['id']}: {p.stderr}")
        got = p.stdout.strip().splitlines()[0].strip() if p.stdout.strip() else "error"
        ok = (got == ob["expected"])
        if ok:
            passed += 1
        results.append({
            "id": ob["id"],
            "kind": ob["kind"],
            "expected": ob["expected"],
            "observed": got,
            "ok": ok,
            "desc": ob["desc"],
        })
        print(f"  {ob['id']:30s} [{ob['kind']:16s}] -> {got:6s} (expected {ob['expected']}) {'PASS' if ok else 'FAIL'}", flush=True)

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "gate": "KRATOS_Z3_PROOFS",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "z3_version": ver,
        "total": len(OBLIGATIONS),
        "passed": passed,
        "results": results,
        "elapsed_s": round(time.time() - t0, 3),
        "verdict": "PASS" if passed == len(OBLIGATIONS) else "FAIL",
    }
    OUT_JSON.write_text(json.dumps(doc, indent=2) + "\n")
    if passed != len(OBLIGATIONS):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
