#!/usr/bin/env python3
"""G28 DIORTHOSIS: Phase-Aware Governance Contract for Activated SPHRAGIS Workflows.

Pure stdlib Python (zero external dependencies like PyYAML) so it runs identically
under Windows stdlib Python 3.12 and WSL2 Python 3.14 (`std` and `-O -B`).
"""
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def validate_active_sphragis_workflow(text: str, filename: str) -> list[str]:
    """Validate an activated `.github/workflows/sphragis-*.yml` against Model B guardrails."""
    errs: list[str] = []
    lines = text.splitlines()

    # 1. Top-level permissions: {}
    if not any(ln.strip() == "permissions: {}" and not ln.startswith((" ", "\t")) for ln in lines):
        errs.append(f"{filename}:missing_top_level_empty_permissions")

    # 2. Extract top-level `on:` block up to `permissions:` or `jobs:`
    in_on = False
    on_lines: list[str] = []
    for ln in lines:
        stripped = ln.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not ln.startswith((" ", "\t")):
            if stripped == "on:":
                in_on = True
                continue
            elif in_on:
                break
        elif in_on:
            on_lines.append(stripped)

    on_blob = "\n".join(on_lines)
    if "workflow_dispatch:" not in on_blob:
        errs.append(f"{filename}:missing_workflow_dispatch_trigger")
    for forbidden_trig in ("pull_request:", "pull_request_target:", "push:", "schedule:"):
        if re.search(rf"^{re.escape(forbidden_trig)}", on_blob, re.M):
            errs.append(f"{filename}:forbidden_trigger:{forbidden_trig}")

    # 3. Protected environment binding
    if not any(ln.strip() == "environment: sphragis-release-attestation" for ln in lines):
        errs.append(f"{filename}:missing_protected_environment_sphragis_release_attestation")

    # 4. Full 40-char commit SHA pinning on every third-party `uses:`
    for idx, ln in enumerate(lines, start=1):
        m = re.match(r"^\s*(?:-\s*)?uses:\s*([^\s#]+)", ln)
        if m:
            ref = m.group(1)
            if not re.search(r"@[0-9a-f]{40}$", ref):
                errs.append(f"{filename}:unpinned_action_line_{idx}:{ref}")

    # 5. Measurement-only governance marker
    if "measurement_only" not in text:
        errs.append(f"{filename}:missing_measurement_only_mode")

    return errs


class TestSphragisPostActivationContract(unittest.TestCase):
    def test_01_all_active_sphragis_workflows_satisfy_model_b_contract(self):
        wf_dir = REPO_ROOT / ".github" / "workflows"
        sph_files = sorted(p for p in wf_dir.glob("sphragis-*.yml") if p.is_file())
        self.assertGreaterEqual(len(sph_files), 1, "Expected at least one activated sphragis-*.yml workflow")
        for wf in sph_files:
            errs = validate_active_sphragis_workflow(wf.read_text(encoding="utf-8"), wf.name)
            self.assertEqual(errs, [], f"Contract violations in {wf.name}: {errs}")

    def test_02_negative_controls_reject_unsafe_workflow_mutations(self):
        valid = """
name: Synthetic Valid
on:
  workflow_dispatch:
    inputs:
      qualification_mode:
        default: "measurement_only"
permissions: {}
jobs:
  j1:
    environment: sphragis-release-attestation
    steps:
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683
"""
        self.assertEqual(validate_active_sphragis_workflow(valid, "valid.yml"), [])

        neg_cases = [
            ("pr_trigger", valid.replace("  workflow_dispatch:", "  pull_request:\n  workflow_dispatch:"), "forbidden_trigger:pull_request:"),
            ("push_trigger", valid.replace("  workflow_dispatch:", "  push:\n  workflow_dispatch:"), "forbidden_trigger:push:"),
            ("unpinned_action", valid.replace("11bd71901bbe5b1630ceea73d27597364c9af683", "v4.2.2"), "unpinned_action_line_"),
            ("missing_empty_perms", valid.replace("permissions: {}", "permissions: write-all"), "missing_top_level_empty_permissions"),
            ("missing_protected_env", valid.replace("environment: sphragis-release-attestation", "environment: prod-open"), "missing_protected_environment"),
        ]
        for label, mutated_yaml, expected_err in neg_cases:
            errs = validate_active_sphragis_workflow(mutated_yaml, f"{label}.yml")
            self.assertTrue(any(expected_err in e for e in errs), f"{label} expected {expected_err}, got {errs}")


if __name__ == "__main__":
    unittest.main()
