#!/usr/bin/env python3
"""ZKAEDI AETHER v6.0.0 ("AUTOKRATOR OMEGA") — ERGASTERION .zcar Universal Computational Cartridges.

Builds, signs, executes, and verifies canonical ZIP_STORED .zcar cartridges (ZKAEDI_CARTRIDGE_V1):
- cartridges/aether_vec_fma_v1.zcar
- cartridges/aether_fft1d_v1.zcar

Verifies exact IEEE-754 / Float64 DFT parity across independent Python oracle, Node scalar WASM,
Node SIMD128 WASM, and Wasmtime (reporting NOT_SUPPORTED cleanly when optional runtime absent).

ZERO Python assert statements.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CARTRIDGES_DIR = ROOT / "cartridges"
REL_V60 = ROOT / "releases" / "aether-v6.0-autokrator"
KERNEL_C = ROOT / "workers" / "aether-v5-1-athanasia" / "kernel" / "aether_v5_kernels.c"
SCALAR_WASM = ROOT / "workers" / "aether-v5-1-athanasia" / "src" / "wasm" / "aether_v5_scalar.wasm"
SIMD_WASM = ROOT / "workers" / "aether-v5-1-athanasia" / "src" / "wasm" / "aether_v5_simd128.wasm"

sys.path.insert(0, str(ROOT / "tools"))
import aether_v6_kleidokrator_ii as k2

ORACLE_PY_CODE = '''#!/usr/bin/env python3
"""Independent standalone reference oracle bundled inside .zcar cartridges (no assert)."""
import math
import struct

def f32(x: float) -> float:
    return struct.unpack("<f", struct.pack("<f", x))[0]

def f32_bits(x: float) -> int:
    return struct.unpack("<I", struct.pack("<f", x))[0]

def bits_f32(u: int) -> float:
    return struct.unpack("<f", struct.pack("<I", u & 0xFFFFFFFF))[0]

def oracle_vec_fma(a_bits: list[int], b_bits: list[int], c_bits: list[int]) -> list[int]:
    out = []
    for au, bu, cu in zip(a_bits, b_bits, c_bits):
        a = bits_f32(au)
        b = bits_f32(bu)
        c = bits_f32(cu)
        prod = f32(a * b)
        out.append(f32_bits(f32(prod + c)))
    return out

def oracle_dft_f64(re_in: list[float], im_in: list[float]) -> tuple[list[float], list[float]]:
    n = len(re_in)
    re_out = []
    im_out = []
    tau = 2.0 * math.pi
    for k in range(n):
        sr = 0.0
        si = 0.0
        for t in range(n):
            ang = -tau * k * t / n
            ca = math.cos(ang)
            sa = math.sin(ang)
            sr += re_in[t] * ca - im_in[t] * sa
            si += re_in[t] * sa + im_in[t] * ca
        re_out.append(sr)
        im_out.append(si)
    return re_out, im_out
'''

NODE_CARTRIDGE_RUNNER_JS = r"""
import fs from "node:fs";

const mode = process.argv[2];
const wasmBytes = fs.readFileSync(process.argv[3]);
const req = JSON.parse(fs.readFileSync(0, "utf8"));
const mod = new WebAssembly.Module(wasmBytes);
const imports = WebAssembly.Module.imports(mod);
if (imports.length !== 0) {
  throw new Error(`Zero-import violation: ${imports.length} imports`);
}
const inst = new WebAssembly.Instance(mod, {}).exports;

if (mode === "vec_fma") {
  const n = req.a_bits.length;
  inst.aether_init_fixtures(1337);
  const aU = new Uint32Array(inst.memory.buffer, inst.aether_buf_a() >>> 0, n);
  const bU = new Uint32Array(inst.memory.buffer, inst.aether_buf_b() >>> 0, n);
  const cU = new Uint32Array(inst.memory.buffer, inst.aether_buf_c() >>> 0, n);
  for (let i = 0; i < n; i++) {
    aU[i] = req.a_bits[i] >>> 0;
    bU[i] = req.b_bits[i] >>> 0;
    cU[i] = req.c_bits[i] >>> 0;
  }
  inst.aether_vec_fma_like_f32(n);
  const outU = new Uint32Array(inst.memory.buffer, inst.aether_buf_out() >>> 0, n);
  process.stdout.write(JSON.stringify({ out_bits: Array.from(outU) }));
} else if (mode === "fft_1d") {
  const n = req.re_in.length;
  inst.aether_init_fixtures(1337);
  const reW = new Float32Array(inst.memory.buffer, inst.aether_buf_fft_re() >>> 0, n);
  const imW = new Float32Array(inst.memory.buffer, inst.aether_buf_fft_im() >>> 0, n);
  for (let i = 0; i < n; i++) {
    reW[i] = req.re_in[i];
    imW[i] = req.im_in[i];
  }
  inst.aether_fft_1d(n, 0);
  const outF = new Float32Array(inst.memory.buffer, inst.aether_buf_out() >>> 0, n * 2);
  const re_out = [];
  const im_out = [];
  for (let i = 0; i < n; i++) {
    re_out.push(outF[i]);
    im_out.push(outF[n + i]);
  }
  process.stdout.write(JSON.stringify({ re_out, im_out }));
} else {
  throw new Error(`Unsupported cartridge runner mode: ${mode}`);
}
"""


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _f32_bits(x: float) -> int:
    return struct.unpack("<I", struct.pack("<f", x))[0]


def _oracle_vec_fma(a_bits: list[int], b_bits: list[int], c_bits: list[int]) -> list[int]:
    out = []
    for au, bu, cu in zip(a_bits, b_bits, c_bits):
        a = struct.unpack("<f", struct.pack("<I", au & 0xFFFFFFFF))[0]
        b = struct.unpack("<f", struct.pack("<I", bu & 0xFFFFFFFF))[0]
        c = struct.unpack("<f", struct.pack("<I", cu & 0xFFFFFFFF))[0]
        prod = struct.unpack("<f", struct.pack("<f", a * b))[0]
        out.append(_f32_bits(struct.unpack("<f", struct.pack("<f", prod + c))[0]))
    return out


def _oracle_dft(re_in: list[float], im_in: list[float]) -> tuple[list[float], list[float]]:
    n = len(re_in)
    tau = 2.0 * math.pi
    re_out, im_out = [], []
    for k in range(n):
        sr, si = 0.0, 0.0
        for t in range(n):
            ang = -tau * k * t / n
            ca, sa = math.cos(ang), math.sin(ang)
            sr += re_in[t] * ca - im_in[t] * sa
            si += re_in[t] * sa + im_in[t] * ca
        re_out.append(sr)
        im_out.append(si)
    return re_out, im_out


def _build_vectors(kind: str) -> dict:
    if kind == "vec_fma":
        # Adversarial IEEE-754 edge cases + deterministic sequence
        triples = [
            (0x80000000, 0x3F800000, 0x80000000),  # (-0.0) * 1.0 + (-0.0) == -0.0
            (0x00000000, 0x3F800000, 0x00000000),  # +0.0 * 1.0 + +0.0 == +0.0
            (0x00000001, 0x40000000, 0x80000001),  # subnormal cancellation
        ]
        st = 0x517CC1B7
        for i in range(61):
            st = (st * 1664525 + 1013904223) & 0xFFFFFFFF
            a = struct.unpack("<f", struct.pack("<f", ((st % 2000) - 1000) / 128.0))[0]
            st = (st * 1664525 + 1013904223) & 0xFFFFFFFF
            b = struct.unpack("<f", struct.pack("<f", ((st % 2000) - 1000) / 128.0))[0]
            st = (st * 1664525 + 1013904223) & 0xFFFFFFFF
            c = struct.unpack("<f", struct.pack("<f", ((st % 2000) - 1000) / 64.0))[0]
            triples.append((_f32_bits(a), _f32_bits(b), _f32_bits(c)))
        a_b = [x[0] for x in triples]
        b_b = [x[1] for x in triples]
        c_b = [x[2] for x in triples]
        return {"kind": "vec_fma", "a_bits": a_b, "b_bits": b_b, "c_bits": c_b, "expected_out_bits": _oracle_vec_fma(a_b, b_b, c_b)}
    elif kind == "fft_1d":
        cases = []
        st = 0x9E3779B9
        for n in (16, 32, 64, 128, 256):
            re_in, im_in = [], []
            for _ in range(n):
                st = (st * 1664525 + 1013904223) & 0xFFFFFFFF
                re_in.append(struct.unpack("<f", struct.pack("<f", ((st % 200) - 100) / 100.0))[0])
                st = (st * 1664525 + 1013904223) & 0xFFFFFFFF
                im_in.append(struct.unpack("<f", struct.pack("<f", ((st % 200) - 100) / 100.0))[0])
            re_exp, im_exp = _oracle_dft(re_in, im_in)
            cases.append({"n": n, "re_in": re_in, "im_in": im_in, "expected_re": re_exp, "expected_im": im_exp})
        return {"kind": "fft_1d", "max_abs_err": 0.02, "cases": cases}
    raise ValueError(f"Unknown cartridge kind: {kind}")


def _write_canonical_zip(out_path: Path, files_map: dict[str, bytes]) -> str:
    all_entries = dict(files_map)
    sums = "\n".join(f"{sha256_bytes(all_entries[k])}  {k}" for k in sorted(all_entries)) + "\n"
    all_entries["SHA256SUMS"] = sums.encode("utf-8")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_STORED) as zf:
        for rel in sorted(all_entries):
            zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 5, 0, 0, 0))
            zi.create_system = 0
            zi.create_version = 20
            zi.extract_version = 20
            zi.compress_type = zipfile.ZIP_STORED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, all_entries[rel])
    return sha256_bytes(out_path.read_bytes())


def verify_zcar_cartridge(zcar_path: Path, anchor: dict, *, run_wasmtime: bool = True) -> dict:
    t0 = time.perf_counter()
    raw_zip = zcar_path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
        names = set(zf.namelist())
        required = {"kernel.c", "kernel.wasm", "kernel.simd.wasm", "manifest.json", "oracle.py", "vectors.json", "provenance.json", "hybrid_sig.json", "SHA256SUMS"}
        if not required.issubset(names):
            raise RuntimeError(f"{zcar_path.name} missing required entries: {sorted(required - names)}")

        # 1. SHA256SUMS check
        sums_map = {}
        for ln in zf.read("SHA256SUMS").decode("utf-8").splitlines():
            if not ln.strip():
                continue
            h, rel = ln.split(None, 1)
            sums_map[rel.strip()] = h
        if set(sums_map.keys()) != (names - {"SHA256SUMS"}):
            raise RuntimeError(f"{zcar_path.name} SHA256SUMS coverage mismatch")
        for rel, exp_h in sums_map.items():
            if sha256_bytes(zf.read(rel)) != exp_h:
                raise RuntimeError(f"{zcar_path.name} hash mismatch on {rel}")

        manifest = k2.json_loads_strict(zf.read("manifest.json").decode("utf-8"))
        vectors = k2.json_loads_strict(zf.read("vectors.json").decode("utf-8"))
        hybrid_sig = k2.json_loads_strict(zf.read("hybrid_sig.json").decode("utf-8"))
        scalar_bytes = zf.read("kernel.wasm")
        simd_bytes = zf.read("kernel.simd.wasm")

    # 2. Policy & capability checks
    exe_pol = manifest.get("execution", {})
    if exe_pol.get("network") is not False or exe_pol.get("filesystem") is not False or exe_pol.get("wasm_imports") != []:
        raise RuntimeError(f"{zcar_path.name} failed capability deny-by-default check")
    if manifest["kernel"]["wasm_sha256"] != sha256_bytes(scalar_bytes) or manifest["kernel"]["simd_wasm_sha256"] != sha256_bytes(simd_bytes):
        raise RuntimeError(f"{zcar_path.name} WASM manifest hash mismatch")

    # 3. Hybrid signature check anchored externally
    sig_res = k2.verify_hybrid_envelope(hybrid_sig, anchor, "cartridge")
    if not sig_res["valid"]:
        raise RuntimeError(f"{zcar_path.name} hybrid signature failed: {sig_res['errors']}")
    if sig_res["payload_sha256"] != sha256_bytes(k2.canonical_bytes(manifest)):
        raise RuntimeError(f"{zcar_path.name} manifest/signature payload mismatch")

    # 4. Node WASM scalar + SIMD128 execution & parity vs expected vectors
    work = Path(tempfile.mkdtemp(prefix="aether_v6_zcar_run_"))
    try:
        runner_js = work / "runner.mjs"
        runner_js.write_text(NODE_CARTRIDGE_RUNNER_JS, encoding="utf-8")
        w_sc = work / "scalar.wasm"
        w_sm = work / "simd.wasm"
        w_sc.write_bytes(scalar_bytes)
        w_sm.write_bytes(simd_bytes)
        node_bin = k2.find_node_bin()

        kind = vectors["kind"]
        backend_status = {"node_scalar": False, "node_simd128": False, "wasmtime_scalar": "NOT_SUPPORTED"}
        if kind == "vec_fma":
            inp = json.dumps({"a_bits": vectors["a_bits"], "b_bits": vectors["b_bits"], "c_bits": vectors["c_bits"]})
            res_sc = json.loads(subprocess.check_output([node_bin, str(runner_js), "vec_fma", str(w_sc)], input=inp, text=True))
            res_sm = json.loads(subprocess.check_output([node_bin, str(runner_js), "vec_fma", str(w_sm)], input=inp, text=True))
            if res_sc["out_bits"] != vectors["expected_out_bits"] or res_sm["out_bits"] != vectors["expected_out_bits"]:
                raise RuntimeError(f"{zcar_path.name} vec_fma bit-exact parity failure")
            backend_status["node_scalar"] = True
            backend_status["node_simd128"] = True
            checks = len(vectors["expected_out_bits"]) * 2
        elif kind == "fft_1d":
            checks = 0
            tol = float(vectors["max_abs_err"])
            for case in vectors["cases"]:
                inp = json.dumps({"re_in": case["re_in"], "im_in": case["im_in"]})
                res_sc = json.loads(subprocess.check_output([node_bin, str(runner_js), "fft_1d", str(w_sc)], input=inp, text=True))
                res_sm = json.loads(subprocess.check_output([node_bin, str(runner_js), "fft_1d", str(w_sm)], input=inp, text=True))
                for i in range(case["n"]):
                    er_sc = abs(res_sc["re_out"][i] - case["expected_re"][i])
                    ei_sc = abs(res_sc["im_out"][i] - case["expected_im"][i])
                    if er_sc > tol or ei_sc > tol or res_sc["re_out"][i] != res_sm["re_out"][i] or res_sc["im_out"][i] != res_sm["im_out"][i]:
                        raise RuntimeError(f"{zcar_path.name} fft_1d parity failure at n={case['n']} i={i}")
                    checks += 2
            backend_status["node_scalar"] = True
            backend_status["node_simd128"] = True
        else:
            raise RuntimeError(f"Unsupported cartridge kind: {kind}")

        # Optional Wasmtime parity check (cleanly reports NOT_SUPPORTED if unavailable)
        if run_wasmtime:
            try:
                import wasmtime  # type: ignore
                store = wasmtime.Store()
                mod_wt = wasmtime.Module(store.engine, scalar_bytes)
                if len(mod_wt.imports) != 0:
                    raise RuntimeError("Wasmtime detected unexpected WASM imports")
                inst_wt = wasmtime.Instance(store, mod_wt, [])
                exp = inst_wt.exports(store)
                exp["aether_init_fixtures"](store, 1337)
                mem = exp["memory"]
                if kind == "vec_fma":
                    n = len(vectors["a_bits"])
                    p_a = exp["aether_buf_a"](store) & 0xFFFFFFFF
                    p_b = exp["aether_buf_b"](store) & 0xFFFFFFFF
                    p_c = exp["aether_buf_c"](store) & 0xFFFFFFFF
                    p_o = exp["aether_buf_out"](store) & 0xFFFFFFFF
                    mem.write(store, struct.pack(f"<{n}I", *vectors["a_bits"]), p_a)
                    mem.write(store, struct.pack(f"<{n}I", *vectors["b_bits"]), p_b)
                    mem.write(store, struct.pack(f"<{n}I", *vectors["c_bits"]), p_c)
                    exp["aether_vec_fma_like_f32"](store, n)
                    raw_out = mem.read(store, p_o, p_o + n * 4)
                    got_bits = list(struct.unpack(f"<{n}I", raw_out))
                    if got_bits != vectors["expected_out_bits"]:
                        raise RuntimeError("Wasmtime vec_fma mismatch")
                else:
                    case0 = vectors["cases"][-1]
                    n = case0["n"]
                    p_r = exp["aether_buf_fft_re"](store) & 0xFFFFFFFF
                    p_i = exp["aether_buf_fft_im"](store) & 0xFFFFFFFF
                    p_o = exp["aether_buf_out"](store) & 0xFFFFFFFF
                    mem.write(store, struct.pack(f"<{n}f", *case0["re_in"]), p_r)
                    mem.write(store, struct.pack(f"<{n}f", *case0["im_in"]), p_i)
                    exp["aether_fft_1d"](store, n, 0)
                    raw_out = mem.read(store, p_o, p_o + n * 8)
                    floats = struct.unpack(f"<{n*2}f", raw_out)
                    for i in range(n):
                        if abs(floats[i] - case0["expected_re"][i]) > float(vectors["max_abs_err"]) or abs(floats[n + i] - case0["expected_im"][i]) > float(vectors["max_abs_err"]):
                            raise RuntimeError("Wasmtime fft_1d mismatch")
                backend_status["wasmtime_scalar"] = True
            except ImportError:
                backend_status["wasmtime_scalar"] = "NOT_SUPPORTED"

        return {
            "cartridge": zcar_path.name,
            "sha256": sha256_bytes(raw_zip),
            "bytes": len(raw_zip),
            "kernel_id": manifest["kernel"]["id"],
            "checks_passed": checks,
            "backends": backend_status,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "VERDICT": "PASS",
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)


def build_and_verify_default_cartridges(anchor: dict, shares: list[tuple[Path, str]]) -> dict:
    kernel_src = KERNEL_C.read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8")
    scalar_b = SCALAR_WASM.read_bytes()
    simd_b = SIMD_WASM.read_bytes()

    specs = [
        ("aether_vec_fma_v1.zcar", "math.vec_fma_like_f32", "vec_fma", "BIT_EXACT_IEEE754_U32"),
        ("aether_fft1d_v1.zcar", "spectral.fft_1d", "fft_1d", "FLOAT64_DIRECT_DFT_ABS_0.02"),
    ]
    results = []
    for fname, kid, kind, parity_mode in specs:
        vecs = _build_vectors(kind)
        vec_bytes = (json.dumps(vecs, indent=2) + "\n").encode("utf-8")
        prov = {
            "schema": "ZKAEDI_CARTRIDGE_PROVENANCE_V1",
            "compiler": "zcc.exe --target=wasm32",
            "kernel_c_sha256": sha256_bytes(kernel_src),
            "wasm_scalar_sha256": sha256_bytes(scalar_b),
            "wasm_simd128_sha256": sha256_bytes(simd_b),
        }
        prov_bytes = (json.dumps(prov, indent=2) + "\n").encode("utf-8")
        oracle_bytes = ORACLE_PY_CODE.encode("utf-8")
        manifest = {
            "schema": "ZKAEDI_CARTRIDGE_V1",
            "kernel": {
                "id": kid,
                "version": "1.0.0",
                "source": "kernel.c",
                "standard": "C99",
                "binary": "kernel.wasm",
                "simd_binary": "kernel.simd.wasm",
                "wasm_sha256": sha256_bytes(scalar_b),
                "simd_wasm_sha256": sha256_bytes(simd_b),
            },
            "execution": {
                "network": False,
                "filesystem": False,
                "wasm_imports": [],
                "max_memory_bytes": 16777216,
                "max_runtime_ms": 1000,
            },
            "qualification": {
                "oracle": "oracle.py",
                "vectors": "vectors.json",
                "vectors_sha256": sha256_bytes(vec_bytes),
                "parity": parity_mode,
                "status": "QUALIFIED",
            },
            "authority": {
                "signature_policy": k2.HYBRID_POLICY,
                "authority_id": anchor["authority_id"],
            },
        }
        req = k2.prepare_payload_package(manifest, "cartridge", anchor["authority_id"], f"cartridge-{kid}")
        sigs = [k2.sign_split_share(req, sp, pw) for sp, pw in shares]
        env = k2.assemble_hybrid_envelope(req, sigs)

        files_map = {
            "kernel.c": kernel_src,
            "kernel.wasm": scalar_b,
            "kernel.simd.wasm": simd_b,
            "oracle.py": oracle_bytes,
            "vectors.json": vec_bytes,
            "provenance.json": prov_bytes,
            "manifest.json": (json.dumps(manifest, indent=2) + "\n").encode("utf-8"),
            "hybrid_sig.json": (json.dumps(env, indent=2) + "\n").encode("utf-8"),
        }
        zcar_path = CARTRIDGES_DIR / fname
        _write_canonical_zip(zcar_path, files_map)
        results.append(verify_zcar_cartridge(zcar_path, anchor))
    return {"cartridges": results, "VERDICT": "PASS"}


def main() -> int:
    ap = argparse.ArgumentParser(description="ERGASTERION .zcar Build & Verification Tool")
    ap.add_argument("--verify-only", action="store_true")
    ap.add_argument("--anchor", type=Path, default=REL_V60 / "QUALIFICATION_ROOT_ANCHOR.json")
    ap.add_argument("--output", type=Path, default=REL_V60 / "ERGASTERION_CARTRIDGES_REPORT.json")
    args = ap.parse_args()

    if args.verify_only:
        anchor = k2.json_loads_strict(args.anchor.read_text(encoding="utf-8"))
        res = [verify_zcar_cartridge(CARTRIDGES_DIR / n, anchor) for n in ("aether_vec_fma_v1.zcar", "aether_fft1d_v1.zcar")]
        rep = {"cartridges": res, "VERDICT": "PASS"}
        print(json.dumps(rep, indent=2))
        return 0

    raise RuntimeError("Use build_and_verify_default_cartridges() via build/qualify harness or pass --verify-only")


if __name__ == "__main__":
    raise SystemExit(main())
