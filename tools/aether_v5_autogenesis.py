#!/usr/bin/env python3
"""ZKAEDI AETHER v5.0 ("ATHANASIA OMEGA") — AUTOGENESIS + DIVERGENCE (DDC) + DIAPHANEIA Qualification."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKER_DIR = ROOT / "workers" / "aether-v5-athanasia"
SRC_DIR = WORKER_DIR / "src"
RELEASE_DIR = ROOT / "releases" / "aether-v5.0-athanasia"
V3_RELEASE_DIR = ROOT / "releases" / "aether-v3.0-apotheosis"
V4_RELEASE_DIR = ROOT / "releases" / "aether-v4.0-pantodynamis"

V3_MANIFEST_SHA256 = "4989c0e31d3a9bda9d69981fb58b9b4e66d48c68819cd8100652b8ba21325b86"
V4_MANIFEST_SHA256 = "ca63aa09c324388da254a8057fc8b0a5196971cca775820cb17484568b254cbd"

PROTECTED_BASELINES = {
    "part0_pp.c": "5bfb912ae7ab5c875513e0bafe375efd3a4064f02991b249fa9a6346de7924ac",
    "part1.c": "47f2cefc28a65d94fd1f539a007462f95d9b3cbf89e422336c83e53cca06f800",
    "part2.c": "7a06464bd10584eb3c6aa4bc5e7b9880f6fce8166cac4f0702e9226e52fa3dc7",
    "part3.c": "3fc41e5c1d4af40b185b877262272aff1081e2bf4a6301595567bcc65fdd74c1",
    "part4.c": "3f20b400953ecb1e97d35aed0caac31b28dcb2366afbcd2b89942ba525d08eeb",
    "part5.c": "f77b73eb74a7b45b03bd819e5815095a143567ce7cca4308f7f3d1d909a9a9c5",
    "part6_wasm.c": "13b7db5f3aa384f43d78b699c3b3e7c21c13088e1225f1db4bd6963de62c6092",
    "src/wasm_emit.c": "e8f94b80d9c8a0b5211ae689c03c5e9a46b760002da405d772d22dc0326f9236",
    "BOOTSTRAP_BASELINES.tsv": "01eb459fd12b66fbd12e4879993677ef3453a4b46e6137325143293c1250575d",
}

INNER_FILES = [
    "wasm/aether_v5_scalar.wasm",
    "wasm/aether_v5_simd128.wasm",
    "genomes_v5.js",
    "aegis_v5.js",
    "kernel_runner_v5.js",
    "dag_engine_v5.js",
    "athanasia_html.js",
    "index.js",
]

OUTER_EXTRA_FILES = [
    "src/wasm_assets.js",
    "wrangler.toml",
]


def fail_if(cond: bool, msg: str) -> None:
    if cond:
        raise RuntimeError(f"AUTOGENESIS_FAIL: {msg}")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_json(obj: object) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def verify_protected_and_frozen_releases() -> dict:
    log("Checking 9/9 protected compiler baseline hashes...")
    prot = {}
    for rel, exp in PROTECTED_BASELINES.items():
        act = sha256_file(ROOT / rel)
        fail_if(act != exp, f"Protected compiler drift: {rel}")
        prot[rel] = act

    frozen_counts = {}
    for label, d in (("v3.0", V3_RELEASE_DIR), ("v4.0", V4_RELEASE_DIR)):
        sums = d / "SHA256SUMS"
        fail_if(not sums.exists(), f"Missing frozen {label} SHA256SUMS")
        n = 0
        for raw in sums.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line:
                continue
            exp_h, rel = line.split(None, 1)
            fp = d / rel.strip().lstrip("*")
            fail_if(not fp.exists() or sha256_file(fp) != exp_h, f"Frozen {label} drift on {rel}")
            n += 1
        frozen_counts[label] = n
    return {"protected_hashes": prot, "frozen_releases_verified": frozen_counts}


def compute_compiler_closure() -> dict:
    mk = (ROOT / "Makefile").read_text(encoding="utf-8")
    parts = re.search(r"^PARTS\s*=\s*(.+)$", mk, re.M).group(1).split()
    passes = re.search(r"^PASSES\s*=\s*(.+)$", mk, re.M).group(1).split()
    inc_re = re.compile(r'^\s*#\s*include\s*"([^"]+)"', re.M)

    visited: set[str] = set()
    root_resolved = ROOT.resolve()
    queue = list(parts) + list(passes) + ["sync_bridge.py"]
    while queue:
        raw_rel = queue.pop(0)
        p = (ROOT / raw_rel).resolve()
        if not p.is_file():
            continue
        rel = p.relative_to(root_resolved).as_posix()
        if rel in visited:
            continue
        visited.add(rel)
        if p.suffix in (".c", ".h", ".inc"):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for m in inc_re.finditer(txt):
                inc = m.group(1)
                for cand in (p.parent / inc, ROOT / inc, ROOT / "include" / inc, ROOT / "src" / inc):
                    rc = cand.resolve()
                    if rc.is_file():
                        cp = rc.relative_to(root_resolved).as_posix()
                        if cp not in visited:
                            queue.append(cp)
                        break

    file_hashes = {rel: sha256_file(ROOT / rel) for rel in sorted(visited)}
    closure_sha = hashlib.sha256(canonical_json(file_hashes).encode("utf-8")).hexdigest()
    return {
        "file_count": len(file_hashes),
        "parts": parts,
        "passes": passes,
        "closure_sha256": closure_sha,
        "files": file_hashes,
    }


def run_linux_autogenesis_and_ddc(closure: dict) -> dict:
    """Clean-room rebuild ZCC with BOTH GCC and Clang inside WSL /tmp, converge stage2==stage3, regenerate WASMs, and run native drivers."""
    log(f"Running clean-room AUTOGENESIS + Diverse Double Compilation (GCC + Clang) over {closure['file_count']} compiler files...")
    win_scalar_sha = sha256_file(SRC_DIR / "wasm" / "aether_v5_scalar.wasm")
    win_simd_sha = sha256_file(SRC_DIR / "wasm" / "aether_v5_simd128.wasm")

    py_script = r"""
import hashlib, json, pathlib, shutil, subprocess, sys

root = pathlib.Path.cwd()
cfg = json.loads(sys.stdin.read())
work = pathlib.Path("/tmp/aether_v5_autogenesis_run")
if work.exists():
    shutil.rmtree(work)
work.mkdir(parents=True, exist_ok=True)
try:
    for rel in cfg["files"]:
        dst = work / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, dst)

    (work / "kernel").mkdir(exist_ok=True)
    shutil.copy2(root / "workers/aether-v5-athanasia/kernel/aether_v5_kernels.c", work / "kernel/aether_v5_kernels.c")
    shutil.copy2(root / "workers/aether-v5-athanasia/kernel/aether_v5_native_driver.c", work / "kernel/aether_v5_native_driver.c")

    subprocess.check_call(["python3", "sync_bridge.py", "part1.c", "zcc_ast_bridge_constants.h", "zcc_ast_bridge_asserts.inc"], cwd=work, stdout=subprocess.DEVNULL)
    with (work / "zcc.c").open("wb") as outf:
        for pf in cfg["parts"]:
            outf.write((work / pf).read_bytes())

    cflags = ["-O0", "-w", "-fno-asynchronous-unwind-tables", "-g0", "-DZCC_REAL_TELEMETRY", "-Iinclude", "-I.", "-Dmain=zcc_main"]
    subprocess.check_call(["gcc"] + cflags + ["-o", "zcc_gcc", "zcc.c"] + cfg["passes"] + ["-lm"], cwd=work, stderr=subprocess.DEVNULL)
    subprocess.check_call(["clang"] + cflags + ["-o", "zcc_clang", "zcc.c"] + cfg["passes"] + ["-lm"], cwd=work, stderr=subprocess.DEVNULL)

    # DDC assembly equivalence: zcc_gcc vs zcc_clang compiling zcc.c -> .s
    subprocess.check_call(["./zcc_gcc", "-S", "zcc.c", "-o", "s2_gcc.s"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.check_call(["./zcc_clang", "-S", "zcc.c", "-o", "s2_clang.s"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # Full stage-2 -> stage-3 self-host convergence from zcc_gcc (and stage-2 from clang!)
    subprocess.check_call(["./zcc_gcc", "zcc.c", "-o", "zcc2"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.check_call(["./zcc_gcc", "-S", "zcc.c", "-o", "zcc2.s"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.check_call(["./zcc2", "-S", "zcc.c", "-o", "zcc3.s"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.check_call(["./zcc2", "zcc.c", "-o", "zcc3"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    sha = lambda p: hashlib.sha256((work / p).read_bytes()).hexdigest()
    h_ddc_gcc = sha("s2_gcc.s")
    h_ddc_clang = sha("s2_clang.s")
    h_zcc2_s = sha("zcc2.s")
    h_zcc3_s = sha("zcc3.s")
    if not (h_ddc_gcc == h_ddc_clang == h_zcc2_s == h_zcc3_s):
        raise RuntimeError(f"Selfhost/DDC assembly mismatch: gcc={h_ddc_gcc} clang={h_ddc_clang} zcc2={h_zcc2_s} zcc3={h_zcc3_s}")

    # Regenerate scalar + simd128 WASM binaries from BOTH zcc2 (selfhosted) and zcc_clang
    for tag, cc_bin in (("selfhost_zcc2", "./zcc2"), ("clang_zcc", "./zcc_clang")):
        subprocess.check_call([cc_bin, "--target=wasm32", "--wasm-max-pages=16", "-DAETHER_WASM=1", "-DAETHER_USE_SIMD128=0", "kernel/aether_v5_kernels.c", "-o", f"{tag}_scalar.wasm"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.check_call([cc_bin, "--target=wasm32", "-msimd128", "--wasm-max-pages=16", "-DAETHER_WASM=1", "-DAETHER_USE_SIMD128=1", "kernel/aether_v5_kernels.c", "-o", f"{tag}_simd128.wasm"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.check_call(["/home/ZKAEDI/.local/wabt/usr/bin/wasm-validate", f"{tag}_scalar.wasm"], cwd=work)
        subprocess.check_call(["/home/ZKAEDI/.local/wabt/usr/bin/wasm-validate", f"{tag}_simd128.wasm"], cwd=work)

    # Native 17-kernel reference runs across ZCC2 native, GCC -O2, and Clang -O2
    args = ["--iterations", "150", "--fast-iterations", "1500", "--hamil-iterations", "300", "--micro-iterations", "25000", "--warmup", "10", "--seed", "1337"]
    subprocess.check_call(["./zcc2", "-S", "kernel/aether_v5_native_driver.c", "-o", "drv_zcc2.s"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.check_call(["gcc", "-O0", "-no-pie", "drv_zcc2.s", "-lm", "-o", "drv_zcc2"], cwd=work)
    subprocess.check_call(["gcc", "-O2", "-ffp-contract=off", "-std=c99", "kernel/aether_v5_native_driver.c", "-lm", "-o", "drv_gcc"], cwd=work)
    subprocess.check_call(["clang", "-O2", "-ffp-contract=off", "-std=c99", "kernel/aether_v5_native_driver.c", "-lm", "-o", "drv_clang"], cwd=work)

    res_zcc = json.loads(subprocess.check_output(["./drv_zcc2"] + args, cwd=work, text=True))
    res_gcc = json.loads(subprocess.check_output(["./drv_gcc"] + args, cwd=work, text=True))
    res_clang = json.loads(subprocess.check_output(["./drv_clang"] + args, cwd=work, text=True))

    print(json.dumps({
        "ddc_assembly_sha256": h_ddc_gcc,
        "selfhost_stage2_stage3_identical": True,
        "ddc_gcc_clang_identical": True,
        "wasm_hashes": {
            "selfhost_zcc2_scalar": sha("selfhost_zcc2_scalar.wasm"),
            "selfhost_zcc2_simd128": sha("selfhost_zcc2_simd128.wasm"),
            "clang_zcc_scalar": sha("clang_zcc_scalar.wasm"),
            "clang_zcc_simd128": sha("clang_zcc_simd128.wasm"),
        },
        "native_runs": {"zcc2": res_zcc, "gcc": res_gcc, "clang": res_clang},
    }))
finally:
    if work.exists():
        shutil.rmtree(work)
"""
    payload = json.dumps({"parts": closure["parts"], "passes": closure["passes"], "files": list(closure["files"].keys())})
    p = subprocess.run(
        ["wsl", "/home/ZKAEDI/.venv/bin/python", "-O", "-B", "-c", py_script],
        cwd=ROOT,
        input=payload,
        text=True,
        capture_output=True,
    )
    fail_if(p.returncode != 0, f"WSL clean-room autogenesis failed: {p.stdout}\n{p.stderr}")
    res = json.loads(p.stdout)

    wh = res["wasm_hashes"]
    fail_if(
        len({win_scalar_sha, wh["selfhost_zcc2_scalar"], wh["clang_zcc_scalar"]}) != 1,
        f"Scalar WASM reconstruction mismatch: win={win_scalar_sha} vs {wh}",
    )
    fail_if(
        len({win_simd_sha, wh["selfhost_zcc2_simd128"], wh["clang_zcc_simd128"]}) != 1,
        f"SIMD128 WASM reconstruction mismatch: win={win_simd_sha} vs {wh}",
    )
    log(f"AUTOGENESIS PASS: GCC+Clang DDC + Stage2/Stage3 selfhost ({res['ddc_assembly_sha256'][:16]}...) + 3-way WASM byte-identical!")
    return res


def find_wrangler_cmd() -> list[str]:
    win_cmd = ROOT / "workers" / "zcc-redirect" / "node_modules" / ".bin" / "wrangler.cmd"
    if win_cmd.exists():
        return [str(win_cmd)]
    w = shutil.which("wrangler")
    if w:
        return [w]
    return ["npx", "wrangler"]


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def write_wasm_assets(inner_manifest: dict, kairos_policy: dict) -> None:
    sc_raw = (SRC_DIR / "wasm" / "aether_v5_scalar.wasm").read_bytes()
    sm_raw = (SRC_DIR / "wasm" / "aether_v5_simd128.wasm").read_bytes()
    sc_gz = gzip.compress(sc_raw, mtime=0)
    sm_gz = gzip.compress(sm_raw, mtime=0)

    provenance = {
        "version": "5.0.0",
        "codename": "ATHANASIA-OMEGA",
        "compiler": "ZCC-v5.0.0-ATHANASIA",
        "compiler_commit": "775f5dadb",
        "v3_predecessor_manifest_sha256": V3_MANIFEST_SHA256,
        "predecessor_manifest_sha256": V4_MANIFEST_SHA256,
        "deployment_manifest_sha256": inner_manifest["deployment_manifest_sha256"],
        "outer_deployment_manifest_sha256": "authenticated-via-outer-manifest",
        "wasm_scalar_sha256": inner_manifest["wasm_scalar_sha256"],
        "wasm_simd128_sha256": inner_manifest["wasm_simd128_sha256"],
        "module_sha256s": inner_manifest["modules"],
    }
    wasm_meta = {
        "scalar_bytes": len(sc_raw),
        "simd128_bytes": len(sm_raw),
        "scalar_gz_bytes": len(sc_gz),
        "simd128_gz_bytes": len(sm_gz),
        "memory_pages": 4,
        "wasm_linear_memory_bytes": 262144,
        "external_imports": 0,
    }
    content = (
        "// Auto-generated by tools/aether_v5_autogenesis.py\n"
        f"export const SCALAR_GZ_B64 = {json.dumps(base64.b64encode(sc_gz).decode('ascii'))};\n"
        f"export const SIMD_GZ_B64 = {json.dumps(base64.b64encode(sm_gz).decode('ascii'))};\n"
        f"export const BUILD_PROVENANCE = {json.dumps(provenance, indent=2)};\n"
        f"export const WASM_META = {json.dumps(wasm_meta, indent=2)};\n"
        f"export const KAIROS_POLICY = {json.dumps(kairos_policy, indent=2)};\n"
    )
    (SRC_DIR / "wasm_assets.js").write_text(content, encoding="utf-8")


def run_workerd_qualify() -> dict:
    cmd_base = find_wrangler_cmd()
    port = find_free_port()
    log(f"Launching local workerd on 127.0.0.1:{port}...")
    proc = subprocess.Popen(
        cmd_base + ["dev", "--config", str(WORKER_DIR / "wrangler.toml"), "--ip", "127.0.0.1", "--port", str(port), "--local", "--show-interactive-dev-session=false"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        ready = False
        for _ in range(90):
            try:
                with urllib.request.urlopen(f"{base_url}/health", timeout=2.0) as r:
                    if r.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(0.5)
        fail_if(not ready, "workerd failed to become healthy within 45s")
        with urllib.request.urlopen(f"{base_url}/qualify?iterations=150&fast_iterations=1500&hamil_iterations=300&micro_iterations=25000", timeout=30.0) as r:
            qd = json.loads(r.read().decode("utf-8"))
        fail_if(not qd.get("all_parity_match"), "workerd scalar/simd128 parity failed")
        return qd
    finally:
        if proc.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
            else:
                proc.terminate()
            proc.wait(timeout=5)
        if proc.stdout is not None:
            proc.stdout.close()


def main() -> int:
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    baseline = verify_protected_and_frozen_releases()
    closure = compute_compiler_closure()
    auto_res = run_linux_autogenesis_and_ddc(closure)

    inner_modules = {rel: sha256_file(SRC_DIR / rel) for rel in INNER_FILES}
    inner_manifest = {
        "version": "5.0.0",
        "v3_predecessor_manifest_sha256": V3_MANIFEST_SHA256,
        "predecessor_manifest_sha256": V4_MANIFEST_SHA256,
        "wasm_scalar_sha256": inner_modules["wasm/aether_v5_scalar.wasm"],
        "wasm_simd128_sha256": inner_modules["wasm/aether_v5_simd128.wasm"],
        "modules": inner_modules,
    }
    inner_manifest["deployment_manifest_sha256"] = hashlib.sha256(canonical_json(inner_manifest).encode("utf-8")).hexdigest()

    write_wasm_assets(inner_manifest, {})
    workerd_qual = run_workerd_qualify()
    kairos = {}
    for k, c in workerd_qual["comparison"].items():
        ratio = float(c["scalar_wall_ms"]) / float(c["simd128_wall_ms"]) if float(c["simd128_wall_ms"]) > 0 else 1.0
        kairos[k] = {
            "recommended_mode": "simd128" if ratio >= 1.05 else "scalar",
            "workerd_scalar_ms": round(float(c["scalar_wall_ms"]), 4),
            "workerd_simd128_ms": round(float(c["simd128_wall_ms"]), 4),
            "measured_simd_ratio": round(ratio, 3),
        }
    write_wasm_assets(inner_manifest, kairos)

    # Now compute DIAPHANEIA Complete Outer Deployment Manifest (ALL 10 files including wasm_assets.js + wrangler.toml!)
    outer_files = {f"src/{rel}": sha256_file(SRC_DIR / rel) for rel in INNER_FILES}
    for rel in OUTER_EXTRA_FILES:
        outer_files[rel] = sha256_file(WORKER_DIR / rel)
    outer_obj = {
        "version": "5.0.0",
        "inner_manifest_sha256": inner_manifest["deployment_manifest_sha256"],
        "predecessor_v4_manifest_sha256": V4_MANIFEST_SHA256,
        "predecessor_v3_manifest_sha256": V3_MANIFEST_SHA256,
        "deployable_files": outer_files,
    }
    outer_sha = hashlib.sha256(canonical_json(outer_obj).encode("utf-8")).hexdigest()
    outer_obj["outer_deployment_manifest_sha256"] = outer_sha

    args = ["--iterations", "150", "--fast-iterations", "1500", "--hamil-iterations", "300", "--micro-iterations", "25000", "--warmup", "10", "--seed", "1337"]
    node_res = json.loads(subprocess.check_output(["node", "workers/aether-v5-athanasia/bench_node.mjs"] + args, cwd=ROOT, text=True))
    browser_res = json.loads(subprocess.check_output(["node", "workers/aether-v5-athanasia/bench_browser.mjs"] + args, cwd=ROOT, text=True))

    # Compare all 9 lanes across all 17 kernels
    zcc_k = auto_res["native_runs"]["zcc2"]["kernels"]
    gcc_k = auto_res["native_runs"]["gcc"]["kernels"]
    clang_k = auto_res["native_runs"]["clang"]["kernels"]
    ns_k = node_res["scalar"]["kernels"]
    nv_k = node_res["simd128"]["kernels"]
    bs_k = browser_res["scalar"]["kernels"]
    bv_k = browser_res["simd128"]["kernels"]
    ws_k = workerd_qual["scalar"]["kernels"]
    wv_k = workerd_qual["simd128"]["kernels"]

    parity_table = {}
    for k in zcc_k:
        lanes = {
            "zcc2_native": zcc_k[k]["sha256"],
            "gcc_ref": gcc_k[k]["sha256"],
            "clang_ref": clang_k[k]["sha256"],
            "node_scalar": ns_k[k]["sha256"],
            "node_simd128": nv_k[k]["sha256"],
            "browser_scalar": bs_k[k]["sha256"],
            "browser_simd128": bv_k[k]["sha256"],
            "workerd_scalar": ws_k[k]["sha256"],
            "workerd_simd128": wv_k[k]["sha256"],
        }
        fail_if(len(set(lanes.values())) != 1, f"9-lane parity mismatch on {k}: {lanes}")
        parity_table[k] = {"canonical_sha256": zcc_k[k]["sha256"], "all_9_lanes_match": True, "kairos": kairos[k]}

    auth_manifest = {
        "version": "5.0.0",
        "codename": "ATHANASIA-OMEGA",
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "baseline_integrity": baseline,
        "compiler_source_closure": {
            "file_count": closure["file_count"],
            "closure_sha256": closure["closure_sha256"],
            "parts": closure["parts"],
            "passes": closure["passes"],
            "files": closure["files"],
        },
        "inner_bundle_manifest": inner_manifest,
        "outer_deployment_manifest": outer_obj,
        "kairos_policy": kairos,
        "parity_table": parity_table,
    }
    (RELEASE_DIR / "AUTHENTICATED_BUILD_MANIFEST.json").write_text(json.dumps(auth_manifest, indent=2), encoding="utf-8")

    auto_report = {
        "version": "5.0.0",
        "generated_at_utc": auth_manifest["generated_at_utc"],
        "evidence_class": "OBSERVED",
        "compiler_source_files": closure["file_count"],
        "compiler_closure_sha256": closure["closure_sha256"],
        "ddc_assembly_sha256": auto_res["ddc_assembly_sha256"],
        "ddc_gcc_clang_identical": auto_res["ddc_gcc_clang_identical"],
        "selfhost_stage2_stage3_identical": auto_res["selfhost_stage2_stage3_identical"],
        "wasm_reconstruction_3way_identical": {
            "scalar_sha256": inner_manifest["wasm_scalar_sha256"],
            "simd128_sha256": inner_manifest["wasm_simd128_sha256"],
            "sources": ["win64_zcc_exe", "linux_selfhost_zcc2_via_gcc", "linux_zcc_via_clang"],
        },
        "native_9_lane_parity": {"kernels": len(parity_table), "matches": len(parity_table), "all_9_lanes_match": True},
        "outer_deployment_manifest_sha256": outer_sha,
    }
    (RELEASE_DIR / "AUTOGENESIS_REPRODUCTION_REPORT.json").write_text(json.dumps(auto_report, indent=2), encoding="utf-8")
    log(f"COMPLETE: 17/17 kernels 9-way bit-identical! inner={inner_manifest['deployment_manifest_sha256'][:12]} outer={outer_sha[:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
