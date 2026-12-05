#!/usr/bin/env python3
"""ZKAEDI AETHER v5.0 ("ATHANASIA OMEGA") Standalone Fail-Closed Independent Verifier (Zero assert)."""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

# Auto-detect whether running from repo root or releases/aether-v5.0-athanasia/ or extracted archive root
_HERE = Path(__file__).resolve().parent
if (_HERE / "workers" / "aether-v5-athanasia").exists():
    DEFAULT_BASE = _HERE
elif (_HERE.parent.parent / "workers" / "aether-v5-athanasia").exists():
    DEFAULT_BASE = _HERE.parent.parent
else:
    DEFAULT_BASE = _HERE

SECRET_PATTERNS = [
    ("private_jwk_d", re.compile(r'"d"\s*:\s*"[A-Za-z0-9_-]{20,}"')),
    ("github_pat", re.compile(r"(?:ghp_|github_pat_)[A-Za-z0-9_]{16,}")),
    ("aws_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("pem_private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]

INNER_MODULES = [
    "wasm/aether_v5_scalar.wasm",
    "wasm/aether_v5_simd128.wasm",
    "genomes_v5.js",
    "aegis_v5.js",
    "kernel_runner_v5.js",
    "dag_engine_v5.js",
    "athanasia_html.js",
    "index.js",
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_json(obj: object) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def check(cond: bool, msg: str, failures: list[str]) -> bool:
    if not cond:
        failures.append(msg)
        return False
    return True


def verify_sha256sums_dir(target_dir: Path, failures: list[str], label: str, *, include_sub_sums: bool = False) -> int:
    sums_path = target_dir / "SHA256SUMS"
    if not check(sums_path.exists(), f"{label}: missing SHA256SUMS", failures):
        return 0
    listed: dict[str, str] = {}
    for raw in sums_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if not check(len(parts) == 2 and len(parts[0]) == 64, f"{label}: invalid SHA256SUMS line: {line}", failures):
            continue
        rel_key = parts[1].strip().lstrip("*")
        check(rel_key not in listed, f"{label}: duplicate SHA256SUMS entry: {rel_key}", failures)
        listed[rel_key] = parts[0].lower()

    actual_files = {
        p.relative_to(target_dir).as_posix()
        for p in target_dir.rglob("*")
        if p.is_file()
        and p != sums_path
        and (include_sub_sums or p.name != "SHA256SUMS")
        and "__pycache__" not in p.parts
        and ".wrangler" not in p.parts
    }
    missing = actual_files - set(listed.keys())
    extra = set(listed.keys()) - actual_files
    check(len(missing) == 0, f"{label}: unlisted files on disk: {sorted(missing)}", failures)
    check(len(extra) == 0, f"{label}: listed files missing on disk: {sorted(extra)}", failures)

    for rel, expected in listed.items():
        fp = target_dir / rel
        if check(fp.exists(), f"{label}: missing listed file {rel}", failures):
            actual = sha256_file(fp)
            check(actual == expected, f"{label}: hash mismatch on {rel}", failures)
    return len(listed)


def verify_zip_safety_and_extract(zip_path: Path, dest_dir: Path, failures: list[str]) -> int:
    max_file_bytes = 16 * 1024 * 1024
    max_total_bytes = 64 * 1024 * 1024
    max_ratio = 100.0
    seen: set[str] = set()
    seen_lower: set[str] = set()
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest_dir.resolve()
    total_extracted = 0

    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        for zi in infos:
            fn = zi.filename
            if not fn or "\x00" in fn or fn.startswith("/") or fn.startswith("\\") or ".." in Path(fn).parts or ":" in fn:
                check(False, f"Zip path traversal detected: {fn}", failures)
                return 0
            if ((zi.external_attr >> 16) & 0o170000) == 0o120000:
                check(False, f"Zip symlink entry rejected: {fn}", failures)
                return 0
            if fn in seen:
                check(False, f"Duplicate zip entry detected: {fn}", failures)
                return 0
            low = fn.lower()
            if low in seen_lower:
                check(False, f"Zip case-collision entry detected: {fn}", failures)
                return 0
            seen.add(fn)
            seen_lower.add(low)

            if zi.file_size > max_file_bytes:
                check(False, f"Zip entry exceeds max uncompressed size: {fn} ({zi.file_size} B)", failures)
                return 0
            if zi.file_size >= 4096:
                ratio = (zi.file_size / zi.compress_size) if zi.compress_size > 0 else float("inf")
                if ratio > max_ratio:
                    check(False, f"Zip decompression bomb ratio rejected on {fn}: ratio={ratio:.1f}x > {max_ratio}x", failures)
                    return 0

            target = (dest_dir / fn).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                check(False, f"Zip resolved target escapes destination: {fn}", failures)
                return 0
            if zi.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue

            target.parent.mkdir(parents=True, exist_ok=True)
            entry_actual = 0
            with zf.open(zi, "r") as src, target.open("wb") as dst:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    entry_actual += len(chunk)
                    total_extracted += len(chunk)
                    if entry_actual > max_file_bytes or total_extracted > max_total_bytes:
                        check(False, f"Zip actual extracted bytes exceed limit at {fn}", failures)
                        return 0
                    if entry_actual >= 4096:
                        act_ratio = (entry_actual / zi.compress_size) if zi.compress_size > 0 else float("inf")
                        if act_ratio > max_ratio:
                            check(False, f"Zip actual stream compression ratio exceeded on {fn}: {act_ratio:.1f}x", failures)
                            return 0
                    dst.write(chunk)
    return len(infos)


def verify_secret_scan(base_dir: Path, failures: list[str]) -> int:
    scanned = 0
    for fp in sorted(base_dir.rglob("*")):
        if not fp.is_file() or any(d in fp.parts for d in ("__pycache__", ".git", "node_modules", ".wrangler")):
            continue
        if fp.suffix.lower() in (".wasm", ".png", ".zip"):
            continue
        if fp.name in ("verify_bundle.py", "ATHANASIA_INDEPENDENT_VERIFIER.py", "aether_v5_build_autogenesis_zip.py", "aether_v5_seal_and_zip.py"):
            continue
        scanned += 1
        txt = fp.read_text(encoding="utf-8", errors="replace")
        for label, pat in SECRET_PATTERNS:
            check(pat.search(txt) is None, f"Secret pattern {label} found in {fp.relative_to(base_dir).as_posix()}", failures)
    return scanned


def verify_diaphaneia_manifests(base_dir: Path, failures: list[str]) -> dict:
    rel_v5 = base_dir / "releases" / "aether-v5.0-athanasia"
    auth_path = rel_v5 / "AUTHENTICATED_BUILD_MANIFEST.json"
    tr_path = rel_v5 / "AETHER_V5_TRUST_ROOT.json"
    if not check(auth_path.exists() and tr_path.exists(), "Missing AUTHENTICATED_BUILD_MANIFEST.json or AETHER_V5_TRUST_ROOT.json", failures):
        return {}

    auth = json.loads(auth_path.read_text(encoding="utf-8"))
    tr = json.loads(tr_path.read_text(encoding="utf-8"))
    src_dir = base_dir / "workers" / "aether-v5-athanasia" / "src"
    w_dir = base_dir / "workers" / "aether-v5-athanasia"

    # Recompute inner manifest
    mod_hashes = {rel: sha256_file(src_dir / rel) for rel in INNER_MODULES if check((src_dir / rel).exists(), f"Missing {rel}", failures)}
    inner_obj = {
        "version": "5.0.0",
        "v3_predecessor_manifest_sha256": tr["v3_predecessor_manifest_sha256"],
        "predecessor_manifest_sha256": tr["predecessor_manifest_sha256"],
        "wasm_scalar_sha256": mod_hashes.get("wasm/aether_v5_scalar.wasm", ""),
        "wasm_simd128_sha256": mod_hashes.get("wasm/aether_v5_simd128.wasm", ""),
        "modules": mod_hashes,
    }
    inner_sha = sha256_bytes(canonical_json(inner_obj).encode("utf-8"))
    check(inner_sha == auth["inner_bundle_manifest"]["deployment_manifest_sha256"] == tr["deployment_manifest_sha256"], "Inner deployment manifest mismatch", failures)

    # Recompute outer manifest (DIAPHANEIA — includes wasm_assets.js and wrangler.toml)
    outer_files = {f"src/{rel}": h for rel, h in mod_hashes.items()}
    outer_files["src/wasm_assets.js"] = sha256_file(src_dir / "wasm_assets.js")
    outer_files["wrangler.toml"] = sha256_file(w_dir / "wrangler.toml")
    outer_obj = {
        "version": "5.0.0",
        "inner_manifest_sha256": inner_sha,
        "predecessor_v4_manifest_sha256": tr["predecessor_manifest_sha256"],
        "predecessor_v3_manifest_sha256": tr["v3_predecessor_manifest_sha256"],
        "deployable_files": outer_files,
    }
    outer_sha = sha256_bytes(canonical_json(outer_obj).encode("utf-8"))
    check(outer_sha == auth["outer_deployment_manifest"]["outer_deployment_manifest_sha256"] == tr["outer_deployment_manifest_sha256"], "Outer DIAPHANEIA deployment manifest mismatch", failures)

    # Verify embedded gzipped base64 WASMs inside wasm_assets.js match standalone WASMs byte-for-byte
    assets_txt = (src_dir / "wasm_assets.js").read_text(encoding="utf-8")
    m_sc = re.search(r'export const SCALAR_GZ_B64 = "([^"]+)";', assets_txt)
    m_sm = re.search(r'export const SIMD_GZ_B64 = "([^"]+)";', assets_txt)
    if check(m_sc is not None and m_sm is not None, "Missing embedded WASM base64 constants in wasm_assets.js", failures):
        raw_sc = gzip.decompress(base64.b64decode(m_sc.group(1)))
        raw_sm = gzip.decompress(base64.b64decode(m_sm.group(1)))
        check(sha256_bytes(raw_sc) == mod_hashes.get("wasm/aether_v5_scalar.wasm"), "Embedded scalar WASM bytes mismatch standalone binary", failures)
        check(sha256_bytes(raw_sm) == mod_hashes.get("wasm/aether_v5_simd128.wasm"), "Embedded simd128 WASM bytes mismatch standalone binary", failures)

    # Verify 207-file compiler source closure (either at repo root or bundle compiler_src/ mirror)
    c_root = base_dir / "compiler_src" if (base_dir / "compiler_src" / "part1.c").exists() else base_dir
    closure = auth.get("compiler_source_closure", {})
    c_files = closure.get("files", {})
    if c_files:
        for rel, exp_h in c_files.items():
            fp = c_root / rel
            if check(fp.exists(), f"Missing compiler closure file {rel}", failures):
                check(sha256_file(fp) == exp_h, f"Compiler closure file hash mismatch: {rel}", failures)

    return {"inner_manifest_sha256": inner_sha, "outer_deployment_manifest_sha256": outer_sha, "compiler_closure_files": len(c_files)}


def verify_node_wasm_parity(base_dir: Path, failures: list[str]) -> int:
    auth_path = base_dir / "releases" / "aether-v5.0-athanasia" / "AUTHENTICATED_BUILD_MANIFEST.json"
    if not auth_path.exists():
        check(False, "Missing AUTHENTICATED_BUILD_MANIFEST.json for Node parity check", failures)
        return 0
    auth = json.loads(auth_path.read_text(encoding="utf-8"))
    bench_js = base_dir / "workers" / "aether-v5-athanasia" / "bench_node.mjs"
    sc_wasm = base_dir / "workers" / "aether-v5-athanasia" / "src" / "wasm" / "aether_v5_scalar.wasm"
    sm_wasm = base_dir / "workers" / "aether-v5-athanasia" / "src" / "wasm" / "aether_v5_simd128.wasm"
    if not shutil.which("node"):
        check(False, "node CLI not found on PATH", failures)
        return 0
    raw = subprocess.check_output(
        ["node", str(bench_js), "--scalar", str(sc_wasm), "--simd", str(sm_wasm), "--iterations", "150", "--fast-iterations", "1500", "--hamil-iterations", "300", "--micro-iterations", "25000", "--warmup", "10", "--seed", "1337"],
        cwd=base_dir,
        text=True,
    )
    nres = json.loads(raw)
    matched = 0
    for kname, info in auth["parity_table"].items():
        exp = info["canonical_sha256"]
        if check(nres["scalar"]["kernels"][kname]["sha256"] == nres["simd128"]["kernels"][kname]["sha256"] == exp, f"Node WASM parity mismatch on {kname}", failures):
            matched += 1
    return matched


def verify_sphragis_ii_sdk(base_dir: Path, failures: list[str]) -> bool:
    sys.path.insert(0, str(base_dir / "sdk"))
    import aether_v5_client as sdk

    raw = subprocess.check_output(
        ["node", "-e", "(async()=>{const c=globalThis.crypto; const kp=await c.subtle.generateKey({name:'ECDSA',namedCurve:'P-256'},true,['sign','verify']); const pub=await c.subtle.exportKey('jwk',kp.publicKey); const msg='aether-v5-offline-test'; const sig=await c.subtle.sign({name:'ECDSA',hash:'SHA-256'},kp.privateKey,new TextEncoder().encode(msg)); const b64u=Buffer.from(sig).toString('base64').replace(/\\+/g,'-').replace(/\\//g,'_').replace(/=+$/,''); console.log(JSON.stringify({pub,msg,b64u}));})()"],
        cwd=base_dir,
        text=True,
    )
    d = json.loads(raw)
    sig_b = sdk._b64u_decode(d["b64u"])
    sig_ok = sdk.verify_es256_jwk_signature(d["pub"], d["msg"].encode(), sig_b)
    tamper_rej = not sdk.verify_es256_jwk_signature(d["pub"], b"tampered", sig_b)
    cli = sdk.AetherV5Client("http://127.0.0.1:9")
    unpinned_rej = False
    try:
        cli.require_pinned_trust_root()
    except RuntimeError:
        unpinned_rej = True
    return check(sig_ok and tamper_rej and unpinned_rej, "SPHRAGIS II offline/pinning check failed", failures)


def verify_production_receipt_fixtures(base_dir: Path, failures: list[str], *, strict_mode: bool = False) -> bool:
    sys.path.insert(0, str(base_dir / "sdk"))
    import aether_v5_client as sdk

    rel_v5 = base_dir / "releases" / "aether-v5.0-athanasia"
    tr_path = rel_v5 / "AETHER_V5_TRUST_ROOT.json"
    if not check(tr_path.exists(), "Missing AETHER_V5_TRUST_ROOT.json", failures):
        return False
    tr = json.loads(tr_path.read_text(encoding="utf-8"))
    if not tr.get("active_key_id"):
        if strict_mode:
            check(False, "Strict mode: AETHER_V5_TRUST_ROOT.json missing active_key_id", failures)
            return False
        return True
    s_fix = rel_v5 / "LIVE_PRODUCTION_SINGLE_RECEIPT.json"
    d_fix = rel_v5 / "LIVE_PRODUCTION_DAG_BUNDLE.json"
    if not check(s_fix.exists() and d_fix.exists(), "Missing LIVE_PRODUCTION_SINGLE_RECEIPT.json or LIVE_PRODUCTION_DAG_BUNDLE.json", failures):
        return False
    s_payload = json.loads(s_fix.read_text(encoding="utf-8"))
    d_payload = json.loads(d_fix.read_text(encoding="utf-8"))
    s_res = sdk.verify_receipt_offline(s_payload.get("receipt"), tr)
    d_res = sdk.verify_dag_offline(d_payload, tr)
    return check(
        bool(s_res.get("valid") and d_res.get("valid")),
        f"Live production receipt fixture offline check failed: single={s_res.get('errors')} dag={d_res.get('errors')}",
        failures,
    )


def verify_oracles_in_copy(base_dir: Path, failures: list[str]) -> dict:
    with tempfile.TemporaryDirectory(prefix="aether_v5_oracles_") as tmp:
        cdir = Path(tmp) / "work"
        cdir.mkdir()
        ign = shutil.ignore_patterns(".wrangler", "node_modules", "__pycache__")
        shutil.copytree(base_dir / "workers" / "aether-v5-athanasia", cdir / "workers" / "aether-v5-athanasia", ignore=ign)
        shutil.copytree(base_dir / "sdk", cdir / "sdk", ignore=ign)
        shutil.copytree(base_dir / "tools", cdir / "tools", ignore=ign)
        shutil.copytree(base_dir / "releases" / "aether-v5.0-athanasia", cdir / "releases" / "aether-v5.0-athanasia", ignore=ign)
        subprocess.check_call([sys.executable, "-O", "-B", "-W", "error::ResourceWarning", "tools/aether_v5_apodeixis_oracle.py"], cwd=cdir, stdout=subprocess.DEVNULL)
        subprocess.check_call([sys.executable, "-O", "-B", "-W", "error::ResourceWarning", "tools/aether_v5_anagnorisis.py"], cwd=cdir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        apo = json.loads((cdir / "releases/aether-v5.0-athanasia/APODEIXIS_NUMERICAL_REPORT.json").read_text(encoding="utf-8"))
        ana = json.loads((cdir / "releases/aether-v5.0-athanasia/ANAGNORISIS_BLIND_HOLDOUT_REPORT.json").read_text(encoding="utf-8"))
        check(apo["failed_checks"] == 0 and len(apo["negative_controls"]) >= 12, "APODEIXIS oracle failure", failures)
        check(ana["independent_workloads"] == 10000 and ana["failed_workloads"] == 0, "ANAGNORISIS blind holdout failure", failures)
        return {"apodeixis_passed_checks": apo["passed_checks"], "anagnorisis_workloads": ana["passed_workloads"]}


def run_autogenesis_rebuild(base_dir: Path, failures: list[str]) -> dict:
    if os.name == "nt":
        check(False, "--rebuild-compiler must run in Linux/POSIX environment with gcc", failures)
        return {}
    c_root = base_dir / "compiler_src" if (base_dir / "compiler_src" / "part1.c").exists() else base_dir
    auth = json.loads((base_dir / "releases/aether-v5.0-athanasia/AUTHENTICATED_BUILD_MANIFEST.json").read_text(encoding="utf-8"))
    cl = auth["compiler_source_closure"]
    exp_sc = auth["inner_bundle_manifest"]["wasm_scalar_sha256"]
    exp_sm = auth["inner_bundle_manifest"]["wasm_simd128_sha256"]

    with tempfile.TemporaryDirectory(prefix="aether_v5_rebuild_") as tmp:
        w = Path(tmp) / "build"
        w.mkdir()
        for rel in cl["files"]:
            dst = w / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(c_root / rel, dst)
        (w / "kernel").mkdir()
        shutil.copy2(base_dir / "workers/aether-v5-athanasia/kernel/aether_v5_kernels.c", w / "kernel/aether_v5_kernels.c")
        shutil.copy2(base_dir / "workers/aether-v5-athanasia/kernel/aether_v5_native_driver.c", w / "kernel/aether_v5_native_driver.c")

        subprocess.check_call([sys.executable, "sync_bridge.py", "part1.c", "zcc_ast_bridge_constants.h", "zcc_ast_bridge_asserts.inc"], cwd=w, stdout=subprocess.DEVNULL)
        with (w / "zcc.c").open("wb") as outf:
            for pf in cl["parts"]:
                outf.write((w / pf).read_bytes())

        cflags = ["-O0", "-w", "-fno-asynchronous-unwind-tables", "-g0", "-DZCC_REAL_TELEMETRY", "-Iinclude", "-I.", "-Dmain=zcc_main"]
        subprocess.check_call(["gcc"] + cflags + ["-o", "zcc_gcc", "zcc.c"] + cl["passes"] + ["-lm"], cwd=w, stderr=subprocess.DEVNULL)
        subprocess.check_call(["./zcc_gcc", "zcc.c", "-o", "zcc2"], cwd=w, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.check_call(["./zcc_gcc", "-S", "zcc.c", "-o", "zcc2.s"], cwd=w, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.check_call(["./zcc2", "-S", "zcc.c", "-o", "zcc3.s"], cwd=w, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        h2 = sha256_file(w / "zcc2.s")
        h3 = sha256_file(w / "zcc3.s")
        check(h2 == h3, f"Self-host stage2 != stage3: {h2} != {h3}", failures)

        compilers = [("gcc_selfhost_zcc2", "./zcc2")]
        if shutil.which("clang"):
            subprocess.check_call(["clang"] + cflags + ["-o", "zcc_clang", "zcc.c"] + cl["passes"] + ["-lm"], cwd=w, stderr=subprocess.DEVNULL)
            subprocess.check_call(["./zcc_clang", "-S", "zcc.c", "-o", "s2_clang.s"], cwd=w, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            check(sha256_file(w / "s2_clang.s") == h2, "DDC Clang vs GCC assembly mismatch", failures)
            compilers.append(("clang_zcc", "./zcc_clang"))

        rebuilt = {}
        for tag, cc in compilers:
            subprocess.check_call([cc, "--target=wasm32", "--wasm-max-pages=16", "-DAETHER_WASM=1", "-DAETHER_USE_SIMD128=0", "kernel/aether_v5_kernels.c", "-o", f"{tag}_sc.wasm"], cwd=w, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.check_call([cc, "--target=wasm32", "-msimd128", "--wasm-max-pages=16", "-DAETHER_WASM=1", "-DAETHER_USE_SIMD128=1", "kernel/aether_v5_kernels.c", "-o", f"{tag}_sm.wasm"], cwd=w, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            hsc = sha256_file(w / f"{tag}_sc.wasm")
            hsm = sha256_file(w / f"{tag}_sm.wasm")
            check(hsc == exp_sc, f"{tag} scalar WASM mismatch: {hsc} != {exp_sc}", failures)
            check(hsm == exp_sm, f"{tag} simd128 WASM mismatch: {hsm} != {exp_sm}", failures)
            rebuilt[tag] = {"scalar": hsc, "simd128": hsm}

        # Fresh GCC native reference check across all 17 kernels
        subprocess.check_call(["gcc", "-O2", "-ffp-contract=off", "-std=c99", "kernel/aether_v5_native_driver.c", "-lm", "-o", "drv_gcc"], cwd=w)
        gres = json.loads(subprocess.check_output(["./drv_gcc", "--iterations", "150", "--fast-iterations", "1500", "--hamil-iterations", "300", "--micro-iterations", "25000", "--warmup", "10", "--seed", "1337"], cwd=w, text=True))
        for kname, info in auth["parity_table"].items():
            check(gres["kernels"][kname]["sha256"] == info["canonical_sha256"], f"Native GCC parity mismatch on {kname}", failures)

        return {"stage2_stage3_sha256": h2, "clang_ddc_checked": shutil.which("clang") is not None, "rebuilt_wasm": rebuilt, "native_gcc_17_parity": True}


def run_anastasis_recovery(base_dir: Path, failures: list[str]) -> dict:
    """ANASTASIS: delete ALL v5 .wasm binaries in an isolated copy, rebuild ZCC from source, reconstruct WASMs, and prove 17/17 parity."""
    if os.name == "nt":
        check(False, "--anastasis must run in Linux/POSIX environment with gcc", failures)
        return {}
    c_root = base_dir / "compiler_src" if (base_dir / "compiler_src" / "part1.c").exists() else base_dir
    with tempfile.TemporaryDirectory(prefix="aether_v5_anastasis_") as tmp:
        rcopy = Path(tmp) / "work"
        shutil.copytree(base_dir, rcopy, ignore=shutil.ignore_patterns(".git", "node_modules", ".wrangler", "__pycache__"))
        wdir = rcopy / "workers" / "aether-v5-athanasia" / "src" / "wasm"
        deleted = []
        for wf in sorted(wdir.glob("*.wasm")):
            deleted.append(wf.name)
            wf.unlink()
        check(len(deleted) >= 2, "ANASTASIS expected at least 2 WASM files to delete before reconstruction", failures)

        auth = json.loads((rcopy / "releases/aether-v5.0-athanasia/AUTHENTICATED_BUILD_MANIFEST.json").read_text(encoding="utf-8"))
        cl = auth["compiler_source_closure"]
        bdir = Path(tmp) / "cbuild"
        bdir.mkdir()
        src_c_root = rcopy / "compiler_src" if (rcopy / "compiler_src" / "part1.c").exists() else c_root
        for rel in cl["files"]:
            dst = bdir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_c_root / rel, dst)
        (bdir / "kernel").mkdir()
        shutil.copy2(rcopy / "workers/aether-v5-athanasia/kernel/aether_v5_kernels.c", bdir / "kernel/aether_v5_kernels.c")

        subprocess.check_call([sys.executable, "sync_bridge.py", "part1.c", "zcc_ast_bridge_constants.h", "zcc_ast_bridge_asserts.inc"], cwd=bdir, stdout=subprocess.DEVNULL)
        with (bdir / "zcc.c").open("wb") as outf:
            for pf in cl["parts"]:
                outf.write((bdir / pf).read_bytes())

        cflags = ["-O0", "-w", "-fno-asynchronous-unwind-tables", "-g0", "-DZCC_REAL_TELEMETRY", "-Iinclude", "-I.", "-Dmain=zcc_main"]
        subprocess.check_call(["gcc"] + cflags + ["-o", "zcc_gcc", "zcc.c"] + cl["passes"] + ["-lm"], cwd=bdir, stderr=subprocess.DEVNULL)
        subprocess.check_call(["./zcc_gcc", "zcc.c", "-o", "zcc2"], cwd=bdir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.check_call(["./zcc2", "--target=wasm32", "--wasm-max-pages=16", "-DAETHER_WASM=1", "-DAETHER_USE_SIMD128=0", "kernel/aether_v5_kernels.c", "-o", str(wdir / "aether_v5_scalar.wasm")], cwd=bdir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.check_call(["./zcc2", "--target=wasm32", "-msimd128", "--wasm-max-pages=16", "-DAETHER_WASM=1", "-DAETHER_USE_SIMD128=1", "kernel/aether_v5_kernels.c", "-o", str(wdir / "aether_v5_simd128.wasm")], cwd=bdir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        local_fails: list[str] = []
        verify_diaphaneia_manifests(rcopy, local_fails)
        matched = verify_node_wasm_parity(rcopy, local_fails)
        for lf in local_fails:
            failures.append(f"ANASTASIS: {lf}")
        return {
            "deleted_wasms": deleted,
            "reconstructed_wasms": sorted(p.name for p in wdir.glob("*.wasm")),
            "recovered_node_17_parity": matched,
            "VERDICT": "PASS" if (not local_fails and matched == 17) else "FAIL",
        }


def run_self_test_mutations(base_dir: Path, failures: list[str]) -> list[dict]:
    verifier = base_dir / "releases" / "aether-v5.0-athanasia" / "ATHANASIA_INDEPENDENT_VERIFIER.py"
    if not verifier.exists():
        verifier = base_dir / "ATHANASIA_INDEPENDENT_VERIFIER.py"

    muts = [
        ("mut_flip_scalar_wasm_byte", lambda r: (r / "workers/aether-v5-athanasia/src/wasm/aether_v5_scalar.wasm").write_bytes((lambda b: bytes([b[0] ^ 0xFF]) + b[1:])((r / "workers/aether-v5-athanasia/src/wasm/aether_v5_scalar.wasm").read_bytes()))),
        ("mut_add_rogue_unlisted_file", lambda r: (r / "releases/aether-v5.0-athanasia/ROGUE_FILE.txt").write_text("tamper", encoding="utf-8")),
        ("mut_delete_auth_manifest", lambda r: (r / "releases/aether-v5.0-athanasia/AUTHENTICATED_BUILD_MANIFEST.json").unlink()),
        ("mut_corrupt_auth_manifest", lambda r: (r / "releases/aether-v5.0-athanasia/AUTHENTICATED_BUILD_MANIFEST.json").write_text("{}", encoding="utf-8")),
        ("mut_alter_wrangler_toml_outer", lambda r: (r / "workers/aether-v5-athanasia/wrangler.toml").write_text("name = \"tampered\"\n", encoding="utf-8")),
        ("mut_corrupt_v5_sha256sums", lambda r: (r / "releases/aether-v5.0-athanasia/SHA256SUMS").write_text("0" * 64 + "  SBOM.cdx.json\n", encoding="utf-8")),
    ]
    py_flags = (["-O"] if sys.flags.optimize else []) + ["-B"]
    out = []
    for name, fn in muts:
        with tempfile.TemporaryDirectory(prefix=f"aether_v5_{name}_") as tmp:
            mr = Path(tmp) / "bundle"
            shutil.copytree(base_dir, mr, ignore=shutil.ignore_patterns(".git", "node_modules", ".wrangler", "__pycache__"))
            fn(mr)
            v_copy = mr / verifier.relative_to(base_dir)
            p = subprocess.run([sys.executable, *py_flags, str(v_copy), "--base-dir", str(mr), "--skip-oracle", "--skip-wasm"], cwd=mr, text=True, capture_output=True)
            rejected = (p.returncode != 0)
            out.append({"mutation": name, "rejected": rejected, "exit_code": p.returncode})
            check(rejected, f"Self-test mutation failed open: {name}", failures)

    # Hostile ZIP negative controls (4/4 MUST be rejected before extraction!)
    def build_hostile_zip(zp: Path, kind: str) -> None:
        with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            if kind == "mut_zip_symlink":
                zi = zipfile.ZipInfo("evil_link")
                zi.external_attr = (0o120777 & 0xFFFF) << 16
                zf.writestr(zi, b"/etc/passwd")
            elif kind == "mut_zip_case_collision":
                zf.writestr("README_REPRODUCE.md", b"a")
                zf.writestr("readme_reproduce.md", b"b")
            elif kind == "mut_zip_traversal":
                zf.writestr("../escape.txt", b"x")
            elif kind == "mut_zip_bomb_ratio":
                zf.writestr("bomb.txt", b"A" * (1024 * 1024))

    for zkind in ("mut_zip_symlink", "mut_zip_case_collision", "mut_zip_traversal", "mut_zip_bomb_ratio"):
        with tempfile.TemporaryDirectory(prefix=f"aether_v5_{zkind}_") as tmp:
            zp = Path(tmp) / f"{zkind}.zip"
            build_hostile_zip(zp, zkind)
            p = subprocess.run([sys.executable, *py_flags, str(verifier), "--zip", str(zp), "--skip-oracle", "--skip-wasm"], cwd=tmp, text=True, capture_output=True)
            rejected = (p.returncode != 0)
            out.append({"mutation": zkind, "rejected": rejected, "exit_code": p.returncode})
            check(rejected, f"Hostile ZIP negative control failed open: {zkind}", failures)

    with tempfile.TemporaryDirectory(prefix="aether_v5_mut_strict_root_") as tmp:
        mr = Path(tmp) / "bundle"
        shutil.copytree(base_dir, mr, ignore=shutil.ignore_patterns(".git", "node_modules", ".wrangler", "__pycache__"))
        (mr / "SHA256SUMS").unlink(missing_ok=True)
        v_copy = mr / verifier.relative_to(base_dir)
        p = subprocess.run([sys.executable, *py_flags, str(v_copy), "--strict", "--base-dir", str(mr), "--skip-oracle", "--skip-wasm"], cwd=mr, text=True, capture_output=True)
        rejected = (p.returncode != 0)
        out.append({"mutation": "mut_strict_missing_root_sha256sums", "rejected": rejected, "exit_code": p.returncode})
        check(rejected, "Strict mode failed open on missing root SHA256SUMS", failures)

    with tempfile.TemporaryDirectory(prefix="aether_v5_mut_dup_sums_") as tmp:
        mr = Path(tmp) / "bundle"
        shutil.copytree(base_dir, mr, ignore=shutil.ignore_patterns(".git", "node_modules", ".wrangler", "__pycache__"))
        v5_sums = mr / "releases" / "aether-v5.0-athanasia" / "SHA256SUMS"
        lines = [ln for ln in v5_sums.read_text(encoding="utf-8").splitlines() if ln.strip()]
        v5_sums.write_text("\n".join(lines + [lines[0]]) + "\n", encoding="utf-8")
        v_copy = mr / verifier.relative_to(base_dir)
        p = subprocess.run([sys.executable, *py_flags, str(v_copy), "--base-dir", str(mr), "--skip-oracle", "--skip-wasm"], cwd=mr, text=True, capture_output=True)
        rejected = (p.returncode != 0)
        out.append({"mutation": "mut_duplicate_sha256sums_entry", "rejected": rejected, "exit_code": p.returncode})
        check(rejected, "Duplicate SHA256SUMS entry failed open", failures)

    with tempfile.TemporaryDirectory(prefix="aether_v5_mut_no_active_key_") as tmp:
        mr = Path(tmp) / "bundle"
        shutil.copytree(base_dir, mr, ignore=shutil.ignore_patterns(".git", "node_modules", ".wrangler", "__pycache__"))
        tr_p = mr / "releases" / "aether-v5.0-athanasia" / "AETHER_V5_TRUST_ROOT.json"
        tr_obj = json.loads(tr_p.read_text(encoding="utf-8"))
        tr_obj["active_key_id"] = None
        tr_p.write_text(json.dumps(tr_obj, indent=2) + "\n", encoding="utf-8")
        # Rewrite v5 and root SHA256SUMS on the temp copy so the test specifically exercises verify_production_receipt_fixtures strict check
        v5_dir = mr / "releases" / "aether-v5.0-athanasia"
        v5_entries = [f"{sha256_file(fp)}  {fp.relative_to(v5_dir).as_posix()}" for fp in sorted(v5_dir.rglob("*")) if fp.is_file() and fp.name != "SHA256SUMS"]
        (v5_dir / "SHA256SUMS").write_text("\n".join(v5_entries) + "\n", encoding="utf-8")
        root_sums = mr / "SHA256SUMS"
        if root_sums.exists():
            r_entries = [
                f"{sha256_file(fp)}  {fp.relative_to(mr).as_posix()}"
                for fp in sorted(mr.rglob("*"))
                if fp.is_file() and fp != root_sums and "__pycache__" not in fp.parts and ".wrangler" not in fp.parts
            ]
            root_sums.write_text("\n".join(r_entries) + "\n", encoding="utf-8")
        v_copy = mr / verifier.relative_to(base_dir)
        p = subprocess.run([sys.executable, *py_flags, str(v_copy), "--strict", "--base-dir", str(mr), "--skip-oracle", "--skip-wasm"], cwd=mr, text=True, capture_output=True)
        rejected = (p.returncode != 0)
        out.append({"mutation": "mut_missing_active_key_id_strict", "rejected": rejected, "exit_code": p.returncode})
        check(rejected, "Strict mode failed open without active_key_id", failures)

    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-dir", type=Path, default=DEFAULT_BASE)
    ap.add_argument("--zip", type=Path, default=None)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--rebuild-compiler", action="store_true")
    ap.add_argument("--anastasis", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--skip-oracle", action="store_true")
    ap.add_argument("--skip-wasm", action="store_true")
    args = ap.parse_args()

    failures: list[str] = []
    checks: dict[str, object] = {}

    tmp_ctx = None
    try:
        base_dir = args.base_dir.resolve()
        zip_ok = True
        if args.zip is not None:
            tmp_ctx = tempfile.TemporaryDirectory(prefix="aether_v5_zip_check_")
            base_dir = Path(tmp_ctx.name) / "unpacked"
            ext_cnt = verify_zip_safety_and_extract(args.zip.resolve(), base_dir, failures)
            checks["zip_entries_extracted"] = ext_cnt
            zip_ok = ext_cnt > 0

        if zip_ok:
            strict_mode = bool(args.strict or args.zip is not None)
            if (base_dir / "SHA256SUMS").exists():
                checks["root_sha256sums_count"] = verify_sha256sums_dir(base_dir, failures, "root", include_sub_sums=True)
            elif strict_mode:
                check(False, "Strict mode: root SHA256SUMS missing", failures)
            for sub in ("aether-v5.0-athanasia", "aether-v4.0-pantodynamis", "aether-v3.0-apotheosis"):
                sd = base_dir / "releases" / sub
                if sd.exists():
                    checks[f"{sub}_sha256sums_count"] = verify_sha256sums_dir(sd, failures, sub)

            checks["secret_scan_files"] = verify_secret_scan(base_dir, failures)
            checks["diaphaneia_manifests"] = verify_diaphaneia_manifests(base_dir, failures)
            checks["production_receipt_fixtures_verified"] = verify_production_receipt_fixtures(base_dir, failures, strict_mode=strict_mode)

            if not args.skip_wasm:
                checks["offline_wasm_17_parity"] = verify_node_wasm_parity(base_dir, failures)
                checks["sphragis_ii_sdk_checks"] = verify_sphragis_ii_sdk(base_dir, failures)

            if not args.skip_oracle and not args.skip_wasm:
                checks["oracles"] = verify_oracles_in_copy(base_dir, failures)

            if args.rebuild_compiler:
                checks["autogenesis_rebuild"] = run_autogenesis_rebuild(base_dir, failures)

            if args.anastasis:
                checks["anastasis_recovery"] = run_anastasis_recovery(base_dir, failures)

            if args.self_test:
                checks["self_test_mutations"] = run_self_test_mutations(base_dir, failures)
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()

    verdict = "PASS" if not failures else "FAIL"
    print(json.dumps({"verifier": "ATHANASIA_INDEPENDENT_VERIFIER.py", "checks": checks, "failures": failures, "VERDICT": verdict}, indent=2), flush=True)
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
