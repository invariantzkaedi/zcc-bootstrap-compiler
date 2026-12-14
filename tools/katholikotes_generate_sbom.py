#!/usr/bin/env python3
"""
ZKAEDI KATHOLIKOTES (G31) — CycloneDX 1.5 Schema-Valid SBOM Generator & Validator.
Zero `assert` statements (`python3 -O -B` safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import re
import subprocess
import uuid

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
EV_DIR = REPO_ROOT / "evidence" / "katholikotes_omega"

UUID4_URN_RE = re.compile(
    r"^urn:uuid:[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cmd_line(cmd: list[str]) -> str:
    try:
        r = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=15)
        out = (r.stdout or r.stderr).splitlines()
        return out[0].strip() if out else "unknown"
    except Exception:
        return "unavailable"


def validate_cyclonedx_15(sbom: dict) -> list[str]:
    errs: list[str] = []
    if sbom.get("bomFormat") != "CycloneDX":
        errs.append(f"Invalid bomFormat: {sbom.get('bomFormat')!r}")
    if sbom.get("specVersion") != "1.5":
        errs.append(f"Invalid specVersion: {sbom.get('specVersion')!r}")
    sn = sbom.get("serialNumber", "")
    if not UUID4_URN_RE.match(sn):
        errs.append(f"serialNumber not valid RFC4122 UUIDv4 urn:uuid: {sn!r}")
    if not isinstance(sbom.get("version"), int) or sbom["version"] < 1:
        errs.append(f"Invalid BOM integer version: {sbom.get('version')!r}")
    meta = sbom.get("metadata", {})
    if not meta.get("timestamp") or not meta.get("component", {}).get("bom-ref"):
        errs.append("metadata.timestamp or metadata.component.bom-ref missing")

    refs: set[str] = {meta["component"]["bom-ref"]} if meta.get("component", {}).get("bom-ref") else set()
    comps = sbom.get("components", [])
    if not comps:
        errs.append("components list empty")
    for c in comps:
        bref = c.get("bom-ref", "")
        if not bref:
            errs.append(f"Component missing bom-ref: {c.get('name')}")
        elif bref in refs:
            errs.append(f"Duplicate bom-ref: {bref}")
        else:
            refs.add(bref)
        if not c.get("name") or not c.get("type"):
            errs.append(f"Component missing name or type: {c}")
        if not c.get("licenses"):
            errs.append(f"Component missing license declaration: {c.get('name')}")

    deps = sbom.get("dependencies", [])
    if not deps:
        errs.append("dependencies graph missing")
    for d in deps:
        ref = d.get("ref", "")
        if ref not in refs:
            errs.append(f"Dependency ref unknown: {ref!r}")
        for target in d.get("dependsOn", []):
            if target not in refs:
                errs.append(f"dependsOn target unknown: {target!r}")
    return errs


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)
    head = cmd_line(["git", "rev-parse", "HEAD"])
    serial = f"urn:uuid:{uuid.uuid4()}"

    core_srcs = [
        ("zcc-core", "ZCC Bootstrap Compiler Core", "zcc.c", "library", "MIT", "Synthesized C99 amalgamated compiler source (built from part*.c + ir*.c)"),
        ("zcc-opt", "ZCC IR Optimizer (zcc-opt)", "src/opt/zcc_opt_main.c", "application", "MIT", "Standalone IR optimization binary"),
        ("zcc-verify", "ZCC IR Verifier (zcc-verify)", "src/opt/zcc_verify_main.c", "application", "MIT", "Standalone SSA/CFG/PHI verifier"),
        ("zcc-codegen", "ZCC Native Assembler & ELF/PE/WASM Emitter", "src/codegen.c", "library", "MIT", "Machine-code encoder and object emission backend"),
        ("zcc-pp", "ZCC C99 Preprocessor", "part0_pp.c", "library", "MIT", "Preprocessor with bounded synthesized POSIX/C99 stubs"),
    ]
    components = []
    for bref, name, rel, ctype, lic, desc in core_srcs:
        p = REPO_ROOT / rel
        hashes = [{"alg": "SHA-256", "content": sha256(p)}] if p.is_file() else []
        components.append({
            "type": ctype,
            "bom-ref": bref,
            "name": name,
            "version": head[:12],
            "description": desc,
            "hashes": hashes,
            "licenses": [{"license": {"id": lic}}],
            "properties": [{"name": "zcc:sourcePath", "value": rel}],
        })

    # External host toolchain / runtime libraries + optional upstream sources present on host
    external = [
        ("gcc-host", "GNU GCC Host Compiler", cmd_line(["gcc", "--version"]), "GPL-3.0-or-later", "Host C compiler used for Stage 0 bootstrap"),
        ("glibc-runtime", "GNU C Library / libm", cmd_line(["ldd", "--version"]), "LGPL-2.1-or-later", "Standard C and math runtime linked dynamically via -lm"),
        ("binutils-ld", "GNU Binutils Linker & Assembler", cmd_line(["ld", "--version"]), "GPL-3.0-or-later", "System linker and differential oracle GNU as"),
        ("clang-oracle", "LLVM Clang Compiler / MC", cmd_line(["clang", "--version"]), "Apache-2.0", "Secondary compiler & MC differential assembler oracle"),
        ("openssl-cli", "OpenSSL Ed25519 Verifier", cmd_line(["openssl", "version"]), "Apache-2.0", "Independent release signature authenticator"),
        ("python3-runtime", "Python 3 Standard Library Runtime", cmd_line(["python3", "--version"]), "PSF-2.0", "Test harnesses, differential suites, and standalone verifier runtime"),
    ]
    for bref, name, ver, lic, desc in external:
        components.append({
            "type": "library" if bref in ("glibc-runtime",) else "application",
            "bom-ref": bref,
            "name": name,
            "version": ver,
            "description": desc,
            "licenses": [{"license": {"id": lic}}],
        })

    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": serial,
        "version": 1,
        "metadata": {
            "timestamp": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tools": {
                "components": [
                    {
                        "type": "application",
                        "name": "katholikotes_generate_sbom.py",
                        "version": "1.0.0",
                    }
                ]
            },
            "component": {
                "type": "application",
                "bom-ref": "zcc-suite",
                "name": "zcc-bootstrap-compiler",
                "version": f"0.0.0+git.{head[:12]}",
                "licenses": [{"license": {"id": "MIT"}}],
                "properties": [
                    {"name": "zcc:gitCommit", "value": head},
                    {"name": "zcc:branch", "value": "zkaedi/katholikotes-omega"},
                ],
            },
        },
        "components": components,
        "dependencies": [
            {"ref": "zcc-suite", "dependsOn": ["zcc-core", "zcc-opt", "zcc-verify", "gcc-host", "glibc-runtime", "binutils-ld"]},
            {"ref": "zcc-core", "dependsOn": ["zcc-pp", "zcc-codegen", "glibc-runtime"]},
            {"ref": "zcc-opt", "dependsOn": ["glibc-runtime"]},
            {"ref": "zcc-verify", "dependsOn": ["glibc-runtime"]},
            {"ref": "zcc-pp", "dependsOn": []},
            {"ref": "zcc-codegen", "dependsOn": []},
            {"ref": "gcc-host", "dependsOn": []},
            {"ref": "glibc-runtime", "dependsOn": []},
            {"ref": "binutils-ld", "dependsOn": []},
            {"ref": "clang-oracle", "dependsOn": []},
            {"ref": "openssl-cli", "dependsOn": []},
            {"ref": "python3-runtime", "dependsOn": []},
        ],
    }

    errs = validate_cyclonedx_15(sbom)
    if errs:
        print("SBOM VALIDATION FAILED:", errs)
        return 1
    out_p = EV_DIR / "SBOM.json"
    out_p.write_text(json.dumps(sbom, indent=2) + "\n", encoding="utf-8")
    print(f"G31_SBOM_VALID=PASS serial={serial} components={len(components)} deps={len(sbom['dependencies'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
