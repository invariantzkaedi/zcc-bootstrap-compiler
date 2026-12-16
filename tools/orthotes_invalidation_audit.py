#!/usr/bin/env python3
"""I11: Static audit of every early return, continue, and rewrite path in part4.c and part5.c optimization loops."""

import datetime
import json
import os
import re

ROOT = "/mnt/d/zcc-synergeia-wt"
EVIDENCE_DIR = os.path.join(ROOT, "evidence", "orthotes_omega")


def extract_function_lines(path, func_sig):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    start = None
    for idx, ln in enumerate(lines):
        if func_sig in ln:
            start = idx
            break
    if start is None:
        raise RuntimeError(f"Function signature not found in {path}: {func_sig}")
    depth = 0
    opened = False
    out = []
    for idx in range(start, len(lines)):
        ln = lines[idx]
        depth += ln.count("{") - ln.count("}")
        if ln.count("{") > 0:
            opened = True
        out.append((idx + 1, ln.rstrip("\n")))
        if opened and depth <= 0:
            break
    return out


def audit_single_exit_bb_pass(fn_lines):
    continues = []
    post_class_bypasses = []
    returns = []
    has_central_transition = False
    has_shadow_compare = False
    last_transition_idx = -1
    depth = 0
    in_outer_loop = False
    after_classification_start = False

    for i, (lineno, text) in enumerate(fn_lines):
        if "for (int i = 0; i < n; i++)" in text:
            in_outer_loop = True
        if "BeltStateEventKind ev = BELT_EV_FULL_CLEAR;" in text:
            after_classification_start = True
        if "belt_bb_apply_transition(" in text:
            has_central_transition = True
            last_transition_idx = i
        if "belt_verify_compare(" in text:
            has_shadow_compare = True
        if re.search(r'\bcontinue\s*;', text):
            entry = {"line": lineno, "text": text.strip(), "brace_depth": depth}
            continues.append(entry)
            if in_outer_loop and after_classification_start and depth == 2:
                post_class_bypasses.append(entry)
        if re.search(r'\breturn\b', text) and i < len(fn_lines) - 3:
            if lineno != fn_lines[1][0]:
                returns.append({"line": lineno, "text": text.strip()})
        depth += text.count("{") - text.count("}")

    return {
        "function": "belt_bb_loadstore_pass",
        "total_lines": len(fn_lines),
        "single_exit_loop_enforced": len(post_class_bypasses) == 0,
        "central_transition_called": has_central_transition,
        "shadow_compare_called": has_shadow_compare,
        "post_classification_outer_bypasses": post_class_bypasses,
        "harmless_pre_or_inner_continues": continues,
        "early_returns": returns,
        "last_transition_offset_from_end": len(fn_lines) - 1 - last_transition_idx if last_transition_idx >= 0 else None,
        "status": "PASS" if (len(post_class_bypasses) == 0 and has_central_transition and has_shadow_compare) else "FAIL",
    }


def audit_stateless_peephole_pass(fn_lines):
    touches_bb_slots = []
    touches_have_slot = []
    continues = 0
    rewrites = 0
    for lineno, text in fn_lines:
        if "bb_slots" in text:
            touches_bb_slots.append({"line": lineno, "text": text.strip()})
        if "have_slot" in text:
            touches_have_slot.append({"line": lineno, "text": text.strip()})
        if re.search(r'\bcontinue\s*;', text):
            continues += 1
        if "elim++" in text:
            rewrites += 1
    return {
        "function": "belt_peephole_pass",
        "total_lines": len(fn_lines),
        "decoupled_stateless": (len(touches_bb_slots) == 0 and len(touches_have_slot) == 0),
        "bb_slots_references": touches_bb_slots,
        "have_slot_references": touches_have_slot,
        "continue_sites": continues,
        "rewrite_sites": rewrites,
        "status": "PASS" if (len(touches_bb_slots) == 0 and len(touches_have_slot) == 0) else "FAIL",
    }


def audit_legacy_and_cfg_paths(part5_path):
    belt_cfg_lines = extract_function_lines(part5_path, "static int beltistos_peephole_and_cfg(")
    cfg_passes = [ln for ln in belt_cfg_lines if "belt_peephole_pass" in ln[1] or "belt_bb_loadstore_pass" in ln[1]]
    volatile_guards = [ln for ln in belt_cfg_lines if "volatile" in ln[1].lower()]

    # Also check belt_slots_clear / belt_bb_reset_all sites across part5.c
    with open(part5_path, "r", encoding="utf-8", errors="replace") as f:
        p5_all = f.readlines()
    bb_reset_sites = []
    for idx, text in enumerate(p5_all, 1):
        if "belt_slots_clear(" in text or "belt_bb_reset_all(" in text or "belt_bb_apply_transition(" in text:
            bb_reset_sites.append({"line": idx, "text": text.strip()})

    # Check optimization globals in part4.c for stale state across functions
    p4_path = os.path.join(ROOT, "part4.c")
    with open(p4_path, "r", encoding="utf-8", errors="replace") as f:
        p4_all = f.readlines()
    p4_func_resets = []
    for idx, text in enumerate(p4_all, 1):
        if "g_func_" in text and "= 0;" in text:
            p4_func_resets.append({"line": idx, "text": text.strip()})

    return {
        "beltistos_peephole_and_cfg": {
            "total_lines": len(belt_cfg_lines),
            "decoupled_pass_calls": [{"line": l, "text": t.strip()} for l, t in cfg_passes],
            "volatile_guard_sites": len(volatile_guards),
        },
        "centralized_invalidation_sites_part5": bb_reset_sites,
        "per_function_flag_resets_part4": p4_func_resets,
    }


def main():
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    p5_path = os.path.join(ROOT, "part5.c")

    peep_fn = extract_function_lines(p5_path, "static int belt_peephole_pass(")
    bb_fn = extract_function_lines(p5_path, "static int belt_bb_loadstore_pass(")
    apply_fn = extract_function_lines(p5_path, "static void belt_bb_apply_transition(")

    peep_audit = audit_stateless_peephole_pass(peep_fn)
    bb_audit = audit_single_exit_bb_pass(bb_fn)
    misc_audit = audit_legacy_and_cfg_paths(p5_path)

    # Enumerate handled BeltStateEventKind cases in belt_bb_apply_transition
    handled_cases = []
    for lineno, text in apply_fn:
        m = re.search(r'case\s+(BELT_EV_[A-Z0-9_]+)\s*:', text)
        if m:
            handled_cases.append({"event": m.group(1), "line": lineno})
    has_default = any("default:" in t for _, t in apply_fn)

    all_ok = (peep_audit["status"] == "PASS" and bb_audit["status"] == "PASS" and has_default and len(handled_cases) >= 14)
    report = {
        "gate": "I10_I11",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "verdict": "PASS" if all_ok else "FAIL",
        "stateless_peephole_audit": peep_audit,
        "single_exit_bb_pass_audit": bb_audit,
        "centralized_transition_dispatcher": {
            "function": "belt_bb_apply_transition",
            "handled_event_count": len(handled_cases),
            "handled_events": handled_cases,
            "has_fail_safe_default": has_default,
        },
        "additional_invalidation_paths": misc_audit,
    }
    out_path = os.path.join(EVIDENCE_DIR, "INVALIDATION_COVERAGE.json")
    with open(out_path, "w") as f:
        json.dump(report, f, indent=2)
    print(f"I11 verdict={report['verdict']} -> {out_path}")
    if not all_ok:
        raise RuntimeError("Invalidation coverage audit failed!")


if __name__ == "__main__":
    main()
