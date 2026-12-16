#!/usr/bin/env python3
"""I01/I02: Compiler identity, source provenance, and configuration matrix inventory."""

import datetime
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys

ROOT = "/mnt/d/zcc-synergeia-wt"
EVIDENCE_DIR = os.path.join(ROOT, "evidence", "orthotes_omega")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd, cwd=ROOT):
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=15)
        out = (r.stdout or "").strip() or (r.stderr or "").strip()
        return {"rc": r.returncode, "output": out.splitlines()[0] if out else ""}
    except Exception as exc:
        return {"rc": -1, "output": str(exc)}


def main():
    os.makedirs(EVIDENCE_DIR, exist_ok=True)

    predecessors = []
    expected_preds = [
        ("beltistos", "/mnt/d/zcc-beltistos-wt", "499b7a385579449ed6d4a01a7ec7c70ac1d1abc4"),
        ("arete", "/mnt/d/zcc-arete-wt", "aac7575b6dbdf5f020b4009ca355435885422c2c"),
        ("tachys", "/mnt/d/zcc-tachys-wt", "f50ca11d3d4f4e3ec3ba1ceeac6a9602c81a19cb"),
        ("hypertachys", "/mnt/d/zcc-hypertachys-wt", "b9cccce27ee20a1121a42f9d8ecae23b2fb151a7"),
    ]
    for name, wpath, exp_sha in expected_preds:
        head = run_cmd(["git", "-C", wpath, "rev-parse", "HEAD"])["output"]
        st = subprocess.run(["git", "-C", wpath, "status", "--short"], capture_output=True, text=True, timeout=15).stdout.strip()
        zcc_path = os.path.join(wpath, "zcc")
        zcc_sha = sha256_file(zcc_path) if os.path.exists(zcc_path) else None
        if head != exp_sha or st != "":
            raise RuntimeError(f"Predecessor immutability check failed for {name}: head={head} status={st!r}")
        predecessors.append({
            "name": name,
            "worktree": wpath,
            "expected_commit": exp_sha,
            "observed_commit": head,
            "clean": (st == ""),
            "zcc_sha256": zcc_sha,
        })

    head = run_cmd(["git", "-C", ROOT, "rev-parse", "HEAD"])["output"]
    branch = run_cmd(["git", "-C", ROOT, "rev-parse", "--abbrev-ref", "HEAD"])["output"]
    bins = {}
    for b in ["zcc", "zcc-opt", "zcc-verify"]:
        p = os.path.join(ROOT, b)
        bins[b] = {
            "path": p,
            "exists": os.path.exists(p),
            "size_bytes": os.path.getsize(p) if os.path.exists(p) else 0,
            "sha256": sha256_file(p) if os.path.exists(p) else None,
        }

    key_sources = [
        "part0_pp.c", "part1.c", "part2.c", "part3.c", "part4.c", "part5.c",
        "part6_arm.c", "part6_riscv.c", "part6_wasm.c", "part6_ptx.c",
        "part7_rust.c", "src/codegen.c", "src/arm64_codegen.c",
        "src/riscv_codegen.c", "src/wasm_emit.c", "src/win64_pe_emit.c",
    ]
    source_hashes = {}
    for rel in key_sources:
        p = os.path.join(ROOT, rel)
        if os.path.exists(p):
            source_hashes[rel] = sha256_file(p)

    toolchain = {}
    for tool, ver_args in [
        ("gcc", ["--version"]),
        ("clang", ["--version"]),
        ("x86_64-w64-mingw32-gcc", ["--version"]),
        ("aarch64-linux-gnu-gcc", ["--version"]),
        ("qemu-aarch64", ["--version"]),
        ("riscv64-linux-gnu-gcc", ["--version"]),
        ("qemu-riscv64", ["--version"]),
        ("wasm-validate", ["--version"]),
        ("openssl", ["version"]),
        ("as", ["--version"]),
        ("ld", ["--version"]),
    ]:
        resolved = shutil.which(tool)
        if tool == "node" and not resolved and os.path.exists("/home/ZKAEDI/.local/bin/node"):
            resolved = "/home/ZKAEDI/.local/bin/node"
        info = {"available": bool(resolved), "path": resolved, "version": None}
        if resolved:
            info["version"] = run_cmd([resolved] + ver_args)["output"]
        toolchain[tool] = info

    node_path = shutil.which("node") or ("/home/ZKAEDI/.local/bin/node" if os.path.exists("/home/ZKAEDI/.local/bin/node") else None)
    toolchain["node"] = {
        "available": bool(node_path),
        "path": node_path,
        "version": run_cmd([node_path, "--version"])["output"] if node_path else None,
    }

    identity = {
        "mission": "ZKAEDI ORTHOTES INVARIANT OMEGA",
        "gate": "I01",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "anchor_commit": "b9cccce27ee20a1121a42f9d8ecae23b2fb151a7",
        "worktree": ROOT,
        "branch": branch,
        "head_commit": head,
        "host": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python_version": platform.python_version(),
        },
        "predecessors": predecessors,
        "compiler_binaries": bins,
        "key_source_sha256": source_hashes,
        "host_toolchain": toolchain,
    }
    id_path = os.path.join(EVIDENCE_DIR, "COMPILER_IDENTITY.json")
    with open(id_path, "w") as f:
        json.dump(identity, f, indent=2)

    opt_toggles = [
        "-fno-inline", "-fno-sccp", "-fno-dce", "-fno-cse", "-fno-licm",
        "-fno-peephole", "-fno-loadstore", "-fno-cfg", "-fno-jumptable",
        "-fno-regalloc", "-fno-stack-align", "-fno-scratch-reuse",
        "-fno-spill-elim", "-fno-cf-regalloc", "-fno-bb-dse", "-fno-sccp-licm",
    ]
    configurations = [
        {"id": "zcc_O0", "flags": ["-O0"], "execution_supported": True, "lane": "native_linux_x86_64"},
        {"id": "zcc_O1", "flags": ["-O1"], "execution_supported": True, "lane": "native_linux_x86_64"},
        {"id": "zcc_O2", "flags": ["-O2"], "execution_supported": True, "lane": "native_linux_x86_64"},
        {"id": "zcc_Os", "flags": ["-Os"], "execution_supported": True, "lane": "native_linux_x86_64"},
        {"id": "zcc_O2_verify_opt_state", "flags": ["-O2", "-fverify-opt-state"], "execution_supported": True, "lane": "native_linux_x86_64"},
        {"id": "zcc_O2_emit_obj", "flags": ["-O2", "-c", "-emit-obj"], "execution_supported": True, "lane": "native_linux_x86_64_object"},
        {"id": "zcc_O2_zld", "flags": ["-O2", "-zld"], "execution_supported": True, "lane": "native_linux_x86_64_zld"},
        {"id": "zcc_wasm32", "flags": ["--target=wasm32"], "execution_supported": bool(node_path), "lane": "wasm32_node"},
        {"id": "zcc_aarch64", "flags": ["-O2", "--target=aarch64"], "execution_supported": bool(toolchain["qemu-aarch64"]["available"] and toolchain["aarch64-linux-gnu-gcc"]["available"]), "lane": "emulated_qemu_aarch64"},
        {"id": "zcc_win64", "flags": ["-O2", "-mabi=win64"], "execution_supported": False, "lane": "static_cross_build_no_native_exec"},
        {"id": "zcc_riscv64", "flags": ["--target=riscv64"], "execution_supported": False, "lane": "asm_emission_only_toolchain_absent"},
    ]
    for tog in opt_toggles:
        configurations.append({
            "id": f"zcc_O2_{tog.lstrip('-')}",
            "flags": ["-O2", tog],
            "execution_supported": True,
            "lane": "native_linux_x86_64_ablation",
        })

    cfg_matrix = {
        "gate": "I02",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": bins["zcc"]["sha256"],
        "reference_oracles": {
            "gcc": {"available": toolchain["gcc"]["available"], "flags": ["-O0", "-O2", "-fsanitize=undefined -fno-sanitize-recover=all"]},
            "clang": {"available": toolchain["clang"]["available"], "flags": ["-O0", "-O2", "-fsanitize=undefined -fno-sanitize-recover=all"]},
        },
        "supported_toggles": opt_toggles + ["-fverify-opt-state"],
        "configurations": configurations,
        "total_configurations": len(configurations),
    }
    cfg_path = os.path.join(EVIDENCE_DIR, "CONFIGURATION_MATRIX.json")
    with open(cfg_path, "w") as f:
        json.dump(cfg_matrix, f, indent=2)

    print(f"I01/I02 wrote {id_path} and {cfg_path} (zcc={bins['zcc']['sha256'][:16]}, configs={len(configurations)})")


if __name__ == "__main__":
    main()
