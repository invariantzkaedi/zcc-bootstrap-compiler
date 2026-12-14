#!/usr/bin/env node
/**
 * ZCC Isodynamia Omega Phase III — G45: 10,000-Case Defined-Behavior Differential Suite
 *
 * Compiles `tests/g45_defined_behavior_corpus.c`:
 *   1. With `zcc --target=wasm32` -> freestanding `.wasm` (10,000 evaluations vs native C reference)
 *   2. Optionally (`--native-zcc-mode sysv|ms`) with `zcc` / `zcc -mabi=ms` -> native x86-64 ELF/PE
 *      linked against the native C caller (10,000 evaluations vs native C reference)
 */
import { execFileSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "..");
const srcPath = path.join(repoRoot, "tests", "g45_defined_behavior_corpus.c");

function parseArgs(argv) {
  const out = {
    zcc: "./zcc",
    cc: process.env.CC || "cc",
    out: null,
    saveWasm: null,
    nativeZccMode: "none",
  };
  for (let i = 2; i < argv.length; i += 1) {
    if (argv[i] === "--zcc" && i + 1 < argv.length) {
      out.zcc = argv[++i];
    } else if (argv[i] === "--cc" && i + 1 < argv.length) {
      out.cc = argv[++i];
    } else if (argv[i] === "--out" && i + 1 < argv.length) {
      out.out = argv[++i];
    } else if (argv[i] === "--save-wasm" && i + 1 < argv.length) {
      out.saveWasm = argv[++i];
    } else if (argv[i] === "--native-zcc-mode" && i + 1 < argv.length) {
      out.nativeZccMode = argv[++i];
    } else {
      throw new Error(`Unknown or incomplete argument: ${argv[i]}`);
    }
  }
  if (!["none", "sysv", "ms"].includes(out.nativeZccMode)) {
    throw new Error(`Invalid --native-zcc-mode: ${out.nativeZccMode}`);
  }
  return out;
}

function runCmd(bin, args, cwd) {
  return execFileSync(bin, args, {
    cwd,
    encoding: "utf8",
    maxBuffer: 16 * 1024 * 1024,
    stdio: ["ignore", "pipe", "pipe"],
  });
}

function parseLines(raw) {
  return raw
    .trim()
    .split(/\r?\n/)
    .filter((ln) => ln.length > 0);
}

const args = parseArgs(process.argv);
const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "zcc-g45-10k-"));

try {
  const wasmPath = path.join(tmpDir, "g45_10k.wasm");
  const refBin = path.join(tmpDir, process.platform === "win32" ? "ref_driver.exe" : "ref_driver");

  runCmd(args.zcc, ["--target=wasm32", srcPath, "-o", wasmPath], repoRoot);
  runCmd(args.cc, ["-O2", "-Wall", "-Wextra", "-Werror", "-DHOST_G45_DRIVER", srcPath, "-o", refBin], repoRoot);

  const refRaw = runCmd(refBin, [], repoRoot);
  const refLines = parseLines(refRaw);

  const wasmBytes = fs.readFileSync(wasmPath);
  const wasmSha256 = crypto.createHash("sha256").update(wasmBytes).digest("hex");
  const { instance } = await WebAssembly.instantiate(wasmBytes, {});
  const ex = instance.exports;
  const mem = ex.memory;

  let rngState = 0x9e3779b9 >>> 0;
  function nextU32() {
    let x = rngState >>> 0;
    x = (x ^ (x << 13)) >>> 0;
    x = (x ^ (x >>> 17)) >>> 0;
    x = (x ^ (x << 5)) >>> 0;
    rngState = x >>> 0;
    return x >>> 0;
  }

  const N = 500;
  const BASE_PTR = 4096;
  const wasmLines = [];
  const pushU = (fn, idx, val) => wasmLines.push(`${fn}:${idx}=${val >>> 0}`);
  const pushS = (fn, idx, val) => wasmLines.push(`${fn}:${idx}=${val | 0}`);

  for (let i = 0; i < N; i += 1) {
    const a = nextU32(), b = nextU32(), c = nextU32();
    pushU("wrap_poly", i, ex.g45_wrap_poly(a, b, c));
  }
  for (let i = 0; i < N; i += 1) {
    let a = nextU32() | 0;
    let b = nextU32() | 0;
    if (i === 0) {
      a = 10;
      b = 0;
    } else if (i === 1) {
      a = -2147483648;
      b = -1;
    }
    pushS("safe_sdiv_srem", i, ex.g45_safe_sdiv_srem(a, b));
  }
  for (let i = 0; i < N; i += 1) {
    const a = nextU32();
    const rawB = nextU32();
    const b = i === 0 ? 0 : rawB;
    pushU("safe_udiv_umod", i, ex.g45_safe_udiv_umod(a, b));
  }
  for (let i = 0; i < N; i += 1) {
    const x = nextU32(), s = nextU32();
    pushU("bit_rot_mix", i, ex.g45_bit_rot_mix(x, s));
  }
  for (let i = 0; i < N; i += 1) {
    const rawX = nextU32();
    const x = i === 0 ? 0 : i === 1 ? 0xffffffff : rawX;
    pushS("popcount32", i, ex.g45_popcount32(x));
  }
  for (let i = 0; i < N; i += 1) {
    const rawX = nextU32();
    const x = i === 0 ? 0 : i === 1 ? 1 : rawX;
    pushS("clz32", i, ex.g45_clz32(x));
  }
  for (let i = 0; i < N; i += 1) {
    const a = nextU32() | 0, b = nextU32() | 0, c = nextU32() | 0;
    pushS("branch_ladder", i, ex.g45_branch_ladder(a, b, c));
  }
  for (let i = 0; i < N; i += 1) {
    const op = nextU32() | 0, a = nextU32() | 0, b = nextU32() | 0;
    pushS("switch_alu", i, ex.g45_switch_alu(op, a, b));
  }
  for (let i = 0; i < N; i += 1) {
    const n = nextU32() | 0;
    pushS("collatz_bounded", i, ex.g45_collatz_bounded(n));
  }
  for (let i = 0; i < N; i += 1) {
    const a = nextU32() | 0, b = nextU32() | 0;
    pushS("gcd_euclid", i, ex.g45_gcd_euclid(a, b));
  }
  for (let i = 0; i < N; i += 1) {
    const n = nextU32() | 0;
    pushU("fib_iter", i, ex.g45_fib_iter(n));
  }
  for (let i = 0; i < N; i += 1) {
    const n = nextU32() | 0;
    pushS("fib_rec", i, ex.g45_fib_rec(n));
  }
  for (let i = 0; i < N; i += 1) {
    const seed = nextU32(), steps = nextU32() | 0;
    pushU("xorshift32_n", i, ex.g45_xorshift32_n(seed, steps));
  }
  for (let i = 0; i < N; i += 1) {
    const a = nextU32(), b = nextU32();
    pushU("fnv1a_32_mix", i, ex.g45_fnv1a_32_mix(a, b));
  }
  for (let i = 0; i < N; i += 1) {
    const x = nextU32();
    pushU("crc32_word", i, ex.g45_crc32_word(x));
  }
  for (let i = 0; i < N; i += 1) {
    const r = nextU32() | 0, c = nextU32() | 0;
    pushU("nested_grid", i, ex.g45_nested_grid(r, c));
  }
  for (let i = 0; i < N; i += 1) {
    const rawX = nextU32();
    const x = i === 0 ? 0 : i === 1 ? 0xffffffff : rawX;
    pushU("isqrt_u32", i, ex.g45_isqrt_u32(x));
  }
  for (let i = 0; i < N; i += 1) {
    const len = ((nextU32() & 15) + 1) | 0;
    const view = new Int32Array(mem.buffer, BASE_PTR, len);
    for (let k = 0; k < len; k += 1) {
      view[k] = ((nextU32() & 0xffff) - 32768) | 0;
    }
    pushS("mem_prefix_sum", i, ex.g45_mem_prefix_sum(BASE_PTR, len));
  }
  for (let i = 0; i < N; i += 1) {
    const len = ((nextU32() & 15) + 1) | 0;
    const view = new Int32Array(mem.buffer, BASE_PTR, len);
    for (let k = 0; k < len; k += 1) {
      view[k] = nextU32() | 0;
    }
    pushS("mem_insert_sort", i, ex.g45_mem_insert_sort(BASE_PTR, len));
  }
  for (let i = 0; i < N; i += 1) {
    const len = ((nextU32() & 15) + 1) | 0;
    const arr = new Int32Array(len);
    const view = new Int32Array(mem.buffer, BASE_PTR, len);
    for (let k = 0; k < len; k += 1) {
      const v = nextU32() | 0;
      arr[k] = v;
      view[k] = v;
    }
    const rawKey = nextU32() | 0;
    const key = (i & 1) === 0 ? arr[i % len] : rawKey;
    pushS("mem_bsearch_fold", i, ex.g45_mem_bsearch_fold(BASE_PTR, len, key));
  }

  const mismatchDetails = [];
  if (refLines.length !== wasmLines.length) {
    mismatchDetails.push(`line count mismatch: ref=${refLines.length} wasm=${wasmLines.length}`);
  }
  const total = Math.min(refLines.length, wasmLines.length);
  for (let i = 0; i < total; i += 1) {
    if (refLines[i] !== wasmLines[i]) {
      mismatchDetails.push(`case ${i}: ref=${refLines[i]} wasm=${wasmLines[i]}`);
      if (mismatchDetails.length >= 20) break;
    }
  }
  const resultsSha256 = crypto
    .createHash("sha256")
    .update(wasmLines.join("\n") + "\n", "utf8")
    .digest("hex");

  let nativeZccCasesEvaluated = 0;
  let nativeZccMismatches = 0;
  let nativeZccResultsSha256 = null;
  if (args.nativeZccMode !== "none") {
    const zccAsm = path.join(tmpDir, "g45_zcc.s");
    const zccBin = path.join(tmpDir, process.platform === "win32" ? "g45_zcc.exe" : "g45_zcc");
    const zccFlags = args.nativeZccMode === "ms" ? ["-mabi=ms", srcPath, "-o", zccAsm] : [srcPath, "-o", zccAsm];
    runCmd(args.zcc, zccFlags, repoRoot);

    const linkArgs = [];
    if (process.platform === "linux") linkArgs.push("-no-pie");
    linkArgs.push("-O2", "-Wall", "-Wextra", "-Werror", "-DHOST_G45_NATIVE_CALLER", srcPath, zccAsm, "-o", zccBin);
    runCmd(args.cc, linkArgs, repoRoot);

    const zccRaw = runCmd(zccBin, [], repoRoot);
    const zccLines = parseLines(zccRaw);
    nativeZccCasesEvaluated = zccLines.length;
    if (zccLines.length !== refLines.length) {
      nativeZccMismatches += 1;
      mismatchDetails.push(`native zcc count mismatch: ref=${refLines.length} zcc=${zccLines.length}`);
    }
    const nz = Math.min(refLines.length, zccLines.length);
    for (let i = 0; i < nz; i += 1) {
      if (refLines[i] !== zccLines[i]) {
        nativeZccMismatches += 1;
        if (mismatchDetails.length < 20) {
          mismatchDetails.push(`native zcc case ${i}: ref=${refLines[i]} zcc=${zccLines[i]}`);
        }
      }
    }
    nativeZccResultsSha256 = crypto
      .createHash("sha256")
      .update(zccLines.join("\n") + "\n", "utf8")
      .digest("hex");
  }

  const nativeRequiredOk =
    args.nativeZccMode === "none"
      ? true
      : nativeZccCasesEvaluated === 10000 &&
        nativeZccMismatches === 0 &&
        nativeZccResultsSha256 === resultsSha256;

  const passed =
    refLines.length === 10000 &&
    wasmLines.length === 10000 &&
    mismatchDetails.length === 0 &&
    nativeRequiredOk;

  const report = {
    schemaVersion: "2.3",
    platform: `${process.platform}-${process.arch}`,
    functionsCovered: 20,
    vectorsPerFunction: 500,
    casesEvaluated: total,
    mismatches: mismatchDetails.length,
    resultsSha256,
    wasmBytes: wasmBytes.length,
    wasmSha256,
    nativeZccMode: args.nativeZccMode,
    nativeZccCasesEvaluated,
    nativeZccMismatches,
    nativeZccResultsSha256,
    mismatchDetails: mismatchDetails.slice(0, 20),
    passed,
  };

  if (args.saveWasm) {
    fs.mkdirSync(path.dirname(args.saveWasm), { recursive: true });
    fs.writeFileSync(args.saveWasm, wasmBytes);
  }
  if (args.out) {
    fs.mkdirSync(path.dirname(args.out), { recursive: true });
    fs.writeFileSync(args.out, JSON.stringify(report, null, 2) + "\n", "utf8");
  }
  process.stdout.write(JSON.stringify(report, null, 2) + "\n");
  if (!passed) {
    process.exitCode = 1;
  }
} finally {
  fs.rmSync(tmpDir, { recursive: true, force: true });
}
