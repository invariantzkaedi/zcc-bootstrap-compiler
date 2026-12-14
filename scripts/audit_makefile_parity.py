#!/usr/bin/env python3
"""
ZKAEDI OIKODOME OMEGA — Modular Makefile Parity & TR-01..TR-15 Structural Auditor.
Zero Python assert statements (`python3 -O -B` safe).
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys


def parse_make_db(repo_dir: pathlib.Path) -> tuple[str | None, set[str], set[str], str]:
    r = subprocess.run(
        ["make", "-qp", "-n"],
        cwd=str(repo_dir),
        env={**os.environ, "LC_ALL": "C"},
        capture_output=True,
        text=True,
        errors="replace",
        timeout=60,
    )
    db = r.stdout
    default_goal = None
    for ln in db.splitlines():
        if ln.startswith(".DEFAULT_GOAL := "):
            default_goal = ln.split(":=", 1)[1].strip()
            break

    idx = db.find("\n# Files\n")
    files_sec = db[idx:] if idx != -1 else db
    if "\n# VPATH Search Paths" in files_sec:
        files_sec = files_sec[: files_sec.find("\n# VPATH Search Paths")]

    explicit: set[str] = set()
    phony: set[str] = set()
    lines = files_sec.splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("# Not a target:"):
            i += 2
            continue
        if ln and not ln.startswith("#") and not ln.startswith("\t") and ":" in ln and "=" not in ln.split(":", 1)[0]:
            lhs, rhs = ln.split(":", 1)
            tname = lhs.strip()
            if tname == ".PHONY":
                for tok in rhs.strip().split():
                    phony.add(tok)
            else:
                for tok in tname.split():
                    if not tok.startswith(".") and "%" not in tok:
                        explicit.add(tok)
        i += 1
    return default_goal, explicit, phony, r.stderr.strip()


def run_structural_checks(repo_dir: pathlib.Path, mod_phony: set[str] | None = None) -> dict[str, bool]:
    mk_files = [repo_dir / "Makefile", *sorted((repo_dir / "mk").glob("*.mk"))]
    combined = "\n".join(p.read_text(encoding="utf-8") for p in mk_files if p.exists())
    core_txt = (repo_dir / "mk" / "core.mk").read_text(encoding="utf-8") if (repo_dir / "mk" / "core.mk").exists() else combined
    env_txt = (repo_dir / "mk" / "environment.mk").read_text(encoding="utf-8") if (repo_dir / "mk" / "environment.mk").exists() else combined
    qual_txt = (repo_dir / "mk" / "qualification.mk").read_text(encoding="utf-8") if (repo_dir / "mk" / "qualification.mk").exists() else combined
    rel_txt = (repo_dir / "mk" / "release.mk").read_text(encoding="utf-8") if (repo_dir / "mk" / "release.mk").exists() else combined
    work_txt = (repo_dir / "mk" / "workloads.mk").read_text(encoding="utf-8") if (repo_dir / "mk" / "workloads.mk").exists() else combined
    quantum_txt = (repo_dir / "mk" / "quantum.mk").read_text(encoding="utf-8") if (repo_dir / "mk" / "quantum.mk").exists() else combined
    log_bh_txt = (repo_dir / "scripts" / "log_bootstrap_hash.sh").read_text(encoding="utf-8")
    if mod_phony is None:
        _, _, mod_phony, _ = parse_make_db(repo_dir)

    checks = {
        "has_10_mk_modules": len(list((repo_dir / "mk").glob("*.mk"))) == 10,
        "tr01_no_bare_tee_masking_qopt": "EXIT:$$rc" in quantum_txt and "exit $$rc" in quantum_txt,
        "tr02_argon4_requires_zcc2_fail_closed": "BLOCKED: missing mandatory Stage 2 candidate" in qual_txt and "exit 2" in qual_txt and re.search(r"^verify-argon4:.*\bzcc2\b", qual_txt, re.MULTILINE) is not None,
        "tr03_release_verify_serialized_clean": re.search(r"^release-clean-verify:\s*$", rel_txt, re.MULTILINE) is not None and "$(MAKE) clean" in rel_txt and "$(MAKE) release-verify" in rel_txt,
        "tr04_release_sign_requires_key": "ZCC_RELEASE_SIGN_KEY" in rel_txt and "--sign-key" in rel_txt and "sign_release_artifacts.py" in rel_txt,
        "tr05_no_dash_w_flag": re.search(r"(?:^|\s)-w(?:\s|$)", env_txt + "\n" + core_txt) is None and "check-warnings:" in qual_txt,
        "tr06_zcc_tmpdir_defined": "ZCC_TMPDIR ?=" in env_txt and "ZCC_TMP_DIR ?=" in env_txt,
        "tr07_no_runtime_zcc_guard": "[ ! -x ./zcc ]" not in combined,
        "tr08_bootstrap_v2_script": "BOOTSTRAP_BASELINES_V2.json" in log_bh_txt and "Preserves legacy BOOTSTRAP_BASELINES.tsv untouched" in log_bh_txt,
        "tr09_zcc_headers_prereq": "CORE_HEADERS =" in env_txt and "$(CORE_HEADERS)" in core_txt,
        "tr10_real_bins_not_phony": all(tok not in mod_phony for tok in ("zcc-opt", "zcc-verify", "avxzkd", "libavxzkd.a")),
        "tr11_no_hardcoded_mnt_h": "/mnt/h" not in combined,
        "tr12_preflights_defined": "fortify-pack-preflight:" in qual_txt and "BLOCKED [CAPABILITY]:" in qual_txt,
        "tr13_zcc_decoupled_from_lexicon": re.search(r"^zcc:.*verify-lexicon", core_txt, re.MULTILINE) is None and "verify-docs: verify-lexicon" in core_txt,
        "tr14_doom_honest_banner": "runtime gameplay NOT_EXECUTED" in work_txt,
        "tr15_grouped_bridge_target": "zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc &:" in core_txt,
    }
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit modular Makefile parity vs baseline inventory.")
    parser.add_argument("--repo", default=".", help="Repository root containing Makefile and mk/*.mk")
    parser.add_argument("--baseline", required=True, help="Path to baseline_target_inventory.json")
    parser.add_argument("--out", default="", help="Optional output path for TARGET_COMPATIBILITY_MATRIX.json")
    args = parser.parse_args()

    repo_dir = pathlib.Path(args.repo).resolve()
    baseline = json.loads(pathlib.Path(args.baseline).resolve().read_text(encoding="utf-8"))
    base_explicit = set(baseline["explicitTargets"])
    base_phony = set(baseline["phonyTargets"])

    default_goal, mod_explicit, mod_phony, qp_stderr = parse_make_db(repo_dir)
    missing_explicit = sorted(base_explicit - mod_explicit)
    added_explicit = sorted(mod_explicit - base_explicit)
    intentional_phony_removed = {"zcc-opt", "zcc-verify", "avxzkd", "libavxzkd.a"}
    missing_phony_unintended = sorted((base_phony - intentional_phony_removed) - mod_phony)
    structural = run_structural_checks(repo_dir, mod_phony)

    passed = (
        len(missing_explicit) == 0
        and len(missing_phony_unintended) == 0
        and default_goal == baseline.get("defaultGoal", "all")
        and qp_stderr == ""
        and all(structural.values())
    )

    matrix = {
        "schemaVersion": "zkaedi-oikodome-target-compatibility-matrix/1.0",
        "baselineDefaultGoal": baseline.get("defaultGoal"),
        "modularDefaultGoal": default_goal,
        "makeQpStderr": qp_stderr,
        "baselineExplicitTargetCount": len(base_explicit),
        "modularExplicitTargetCount": len(mod_explicit),
        "preservedBaselineTargetCount": len(base_explicit & mod_explicit),
        "missingBaselineTargets": missing_explicit,
        "addedTargets": added_explicit,
        "intentionalPhonyRemovalsTR10": sorted(base_phony & intentional_phony_removed),
        "missingPhonyTargetsUnintended": missing_phony_unintended,
        "structuralInvariants": structural,
        "parityPassed": passed,
    }

    if args.out:
        out_p = pathlib.Path(args.out).resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(matrix, indent=2) + "\n", encoding="utf-8", newline="\n")

    print(
        f"PARITY_AUDIT passed={passed} preserved={len(base_explicit & mod_explicit)}/{len(base_explicit)} "
        f"missing={len(missing_explicit)} added={len(added_explicit)} qp_stderr={qp_stderr!r}"
    )
    if not passed:
        print("FAILED_CHECKS:", json.dumps(matrix, indent=2))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
