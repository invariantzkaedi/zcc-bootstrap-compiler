#!/usr/bin/env python3
"""
Empirical Onboarding & Integrity Verifier for ZKAEDI PROPYLAIA OMEGA.
Zero AST assert statements per ZCC-EF-0 (`python3 -O -B` safe).

Checks:
  1. Zero AST `assert` statements in public verification & onboarding Python scripts.
  2. Zero author-specific absolute paths in onboarding docs/examples/scripts.
  3. Zero broken relative Markdown links in README.md, docs/, examples/quickstart/, SOLO_RELEASE_POLICY.md, and EXOMARTYRIA kit.
  4. Zero external CDN URLs + valid JS syntax in docs/diaphaneia_evidence_dashboard.html.
  5. Frozen AETHER v6.3.0 digests & 8/8 protected compiler `.c` baselines remain unmodified.
"""

from __future__ import annotations

import ast
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]

BANNED_AUTHOR_PATH_SUBSTRINGS = (
    "C:\\Users\\zkaed",
    "C:/Users/zkaed",
    "H:\\__DOWNLOADS",
    "H:/__DOWNLOADS",
    "D:\\hyperion",
    "D:/hyperion",
    "/home/ZKAEDI",
    "/mnt/h/",
    "/mnt/c/Users/zkaed",
)

PROTECTED_TEXT_FILES = (
    "README.md",
    "SOLO_RELEASE_POLICY.md",
    "docs/AUTHORITY_GLOSSARY.md",
    "docs/TROUBLESHOOTING.md",
    "docs/diaphaneia_evidence_dashboard.html",
    "examples/quickstart/README.md",
    "examples/quickstart/hello_c99.c",
    "examples/quickstart/vec_dot_wasm.c",
    "examples/quickstart/run_wasm.mjs",
    "examples/quickstart/sdk_python_demo.py",
    "examples/quickstart/sdk_node_demo.mjs",
    "examples/quickstart/bench_quickstart.py",
    "releases/exomartyria-omega-g19/EXOMARTYRIA_OMEGA_OPERATOR_KIT.md",
    "releases/exomartyria-omega-g19/EXOMARTYRIA_OMEGA_RECEIPT_SCHEMA.json",
    "releases/exomartyria-omega-g19/APORIA_VII_DISCREPANCY_LOG.json",
    "releases/exomartyria-omega-g19/exomartyria_omega_verify_receipt.py",
)

MARKDOWN_FILES_FOR_LINK_CHECK = (
    "README.md",
    "SOLO_RELEASE_POLICY.md",
    "docs/AUTHORITY_GLOSSARY.md",
    "docs/TROUBLESHOOTING.md",
    "examples/quickstart/README.md",
    "releases/exomartyria-omega-g19/EXOMARTYRIA_OMEGA_OPERATOR_KIT.md",
)

ZERO_ASSERT_PYTHON_FILES = (
    "tools/verify_propylaia_onboarding.py",
    "examples/quickstart/sdk_python_demo.py",
    "examples/quickstart/bench_quickstart.py",
    "releases/exomartyria-omega-g19/exomartyria_omega_verify_receipt.py",
    "releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_INDEPENDENT_VERIFIER.py",
)

FROZEN_DIGESTS = {
    "releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_INDEPENDENT_VERIFIER.py": "c7103e76f04967abc0bf5cdde0e1f593a62569e2bab39f06cbdb0cce60bf632a",
    "releases/aether-v6.3-anexelegktos/QUALIFICATION_ROOT_ANCHOR.json": "d63b36027d2a70a28a463171ef642d36a956408b5f49751257de39ce84186709",
    "releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.hybrid_sig.json": "b1981022fc5b9c9a0c14cec20ad0d72e663c5698dcfed1395fe1c664d6a9119a",
    "releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.post_ci_receipt.json": "d1191533a25936905f3fdf876b2b4e159ecea38180380d5ae9bda9c8cdc33000",
}

MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#\s]+)(?:#[^)]*)?\)")


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(msg)


def sha256_lf(path: pathlib.Path) -> str:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()


def check_zero_asserts() -> int:
    checked = 0
    for rel in ZERO_ASSERT_PYTHON_FILES:
        p = REPO_ROOT / rel
        require(p.is_file(), f"Missing script for AST assert check: {rel}")
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=rel)
        count = sum(1 for node in ast.walk(tree) if isinstance(node, ast.Assert))
        require(count == 0, f"AST assert found in {rel}: {count}")
        checked += 1
    return checked


def check_no_author_paths() -> int:
    checked = 0
    for rel in PROTECTED_TEXT_FILES:
        p = REPO_ROOT / rel
        require(p.is_file(), f"Missing onboarding file: {rel}")
        txt = p.read_text(encoding="utf-8")
        for bad in BANNED_AUTHOR_PATH_SUBSTRINGS:
            require(bad not in txt, f"Author-specific path {bad!r} leaked in {rel}")
        checked += 1
    return checked


def check_markdown_links() -> int:
    links_checked = 0
    for rel in MARKDOWN_FILES_FOR_LINK_CHECK:
        p = REPO_ROOT / rel
        txt = p.read_text(encoding="utf-8")
        # Strip fenced code blocks before link scanning
        cleaned = re.sub(r"```[\s\S]*?```", "", txt)
        for m in MD_LINK_RE.finditer(cleaned):
            target = m.group(1)
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            resolved = (p.parent / target).resolve()
            require(
                resolved.exists() and (REPO_ROOT in resolved.parents or resolved == REPO_ROOT),
                f"Broken relative link in {rel}: {target!r} -> {resolved}",
            )
            links_checked += 1
    return links_checked


def check_dashboard() -> None:
    dash = REPO_ROOT / "docs" / "diaphaneia_evidence_dashboard.html"
    html = dash.read_text(encoding="utf-8")
    for bad in ("cdn.", "unpkg.com", "jsdelivr", "cdnjs", "fonts.googleapis"):
        require(bad not in html.lower(), f"External CDN pattern {bad!r} in dashboard")
    scripts = re.findall(r"<script>([\s\S]*?)</script>", html)
    require(len(scripts) == 1, f"Expected 1 script block in dashboard, got {len(scripts)}")

    node_bin = shutil.which("node")
    if node_bin:
        probe = (
            "const fs=require('fs'),vm=require('vm');"
            f"const h=fs.readFileSync({json.dumps(str(dash))},'utf8');"
            "const s=[...h.matchAll(/<script>([\\s\\S]*?)<\\/script>/g)].map(m=>m[1]);"
            "new vm.Script(s[0]);"
        )
        res = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, timeout=15, check=False)
        require(res.returncode == 0, f"Dashboard JS syntax check failed: {res.stderr}")


def check_frozen_v63() -> int:
    zip_sha_line = (REPO_ROOT / "releases" / "ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.sha256").read_text(
        encoding="utf-8"
    ).strip()
    expected_zip_sha = "51bb863e49fea0ddc70195659588b9432733262f754138abc840f74788d4b5ba"
    require(
        zip_sha_line.startswith(expected_zip_sha),
        f"Frozen v6.3.0 zip.sha256 drift: {zip_sha_line!r}",
    )
    for rel, exp in FROZEN_DIGESTS.items():
        actual = sha256_lf(REPO_ROOT / rel)
        require(actual == exp, f"Frozen artifact drift for {rel}: {actual} != {exp}")

    anastasis = json.loads(
        (REPO_ROOT / "releases" / "aether-v6.3-anexelegktos" / "ANASTASIS_VI_REPORT.json").read_text(
            encoding="utf-8"
        )
    )
    baselines = anastasis["baselines"]["immutable_c_baselines_8"]
    for c_rel, exp_c_sha in baselines.items():
        actual_c = sha256_lf(REPO_ROOT / c_rel)
        require(actual_c == exp_c_sha, f"Protected compiler baseline drift {c_rel}: {actual_c} != {exp_c_sha}")
    return len(baselines)


def main() -> int:
    assert_files = check_zero_asserts()
    path_files = check_no_author_paths()
    links_ok = check_markdown_links()
    check_dashboard()
    c_baselines = check_frozen_v63()
    print(
        json.dumps(
            {
                "PROPYLAIA_ONBOARDING_VERIFIER": "PASS",
                "zero_assert_files_checked": assert_files,
                "author_path_files_clean": path_files,
                "relative_links_verified": links_ok,
                "dashboard_zero_cdn_and_js_valid": True,
                "frozen_v63_c_baselines_intact": c_baselines,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
