#!/usr/bin/env node
/**
 * ZCC Akribeia Omega — Cross-ISA WASM32 vs Host Native Differential Harness (AK-04)
 *
 * Compiles `tests/wasm32_differential_suite.c` with BOTH:
 *   1. `zcc --target=wasm32` -> freestanding `.wasm` (executed via WebAssembly.instantiate with `{}`)
 *   2. native host C compiler (`cc`/`gcc`/`clang -O2 -DHOST_NATIVE_DRIVER`)
 * and verifies bit-exact i32/u32 + linear-memory outputs across 96 vectors (12 functions x 8).
 */
import { execFileSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "..");
const srcPath = path.join(repoRoot, "tests", "wasm32_differential_suite.c");

function parseArgs(argv) {
  const out = { zcc: "./zcc", cc: process.env.CC || "cc", out: null, saveWasm: null };
  for (let i = 2; i < argv.length; i += 1) {
    if (argv[i] === "--zcc" && i + 1 < argv.length) {
      out.zcc = argv[++i];
    } else if (argv[i] === "--cc" && i + 1 < argv.length) {
      out.cc = argv[++i];
    } else if (argv[i] === "--out" && i + 1 < argv.length) {
      out.out = argv[++i];
    } else if (argv[i] === "--save-wasm" && i + 1 < argv.length) {
      out.saveWasm = argv[++i];
    } else {
      throw new Error(`Unknown or incomplete flag: ${argv[i]}`);
    }
  }
  return out;
}

function runCmd(bin, args, cwd) {
  return execFileSync(bin, args, { cwd, encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
}

const args = parseArgs(process.argv);
const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "zcc-wasm-diff-"));

try {
  const wasmPath = path.join(tmpDir, "suite.wasm");
  const nativeBin = path.join(tmpDir, process.platform === "win32" ? "native_driver.exe" : "native_driver");

  runCmd(args.zcc, ["--target=wasm32", srcPath, "-o", wasmPath], repoRoot);
  runCmd(args.cc, ["-O2", "-Wall", "-Wextra", "-Werror", "-DHOST_NATIVE_DRIVER", srcPath, "-o", nativeBin], repoRoot);

  const nativeOut = runCmd(nativeBin, [], repoRoot);
  const nativeRecords = nativeOut
    .trim()
    .split(/\r?\n/)
    .map((line) => JSON.parse(line));

  const wasmBytes = fs.readFileSync(wasmPath);
  const wasmSha256 = crypto.createHash("sha256").update(wasmBytes).digest("hex");
  const { instance } = await WebAssembly.instantiate(wasmBytes, {});
  const ex = instance.exports;
  const mem = ex.memory;

  const addV = [
    [0, 0, 0], [1, 2, 3], [-5, 7, -2], [100, -50, 4],
    [1234, 5678, -3], [-999, -999, 17], [32767, 1, 2], [-1024, 256, 8],
  ];
  const sdivV = [
    [10, 0], [100, 7], [-100, 7], [100, -7],
    [-100, -7], [0, 5], [2147483647, -1], [-2147483648, -1],
  ];
  const udivV = [
    [42, 0], [0xFFFFFFFF, 3], [0x80000001, 5], [1000000, 97],
    [0, 1], [0xDEADBEEF, 0x100], [0x7FFFFFFF, 0x7FFFFFFF], [123456789, 1111],
  ];
  const bitV = [
    [0, 0], [1, 1], [0x80000001, 3], [0xFFFFFFFF, 16],
    [0x12345678, 7], [0xA5A5A5A5, 31], [0x00FF00FF, 32], [0xCAFEBABE, 13],
  ];
  const popV = [0, 1, 0xFFFFFFFF, 0x80000000, 0x55555555, 0x12345678, 0x0F0F0F0F, 7];
  const brV = [
    [-5, 10], [200, 10], [50, 50], [-100, -100],
    [0, 1], [1000, -5], [-50, -10], [7, 7],
  ];
  const colV = [-3, 0, 1, 2, 6, 9, 27, 97];
  const fibV = [-1, 0, 1, 2, 5, 10, 18, 25];
  const gcdV = [
    [0, 0], [0, 15], [48, 18], [-84, 30],
    [1071, 462], [97, 89], [-144, -60], [1000000, 250],
  ];
  const memInputs = [
    [1, 2, 3, 4, 5],
    [-10, 20, -30, 40],
    [0],
    [100, -200, 300, -400, 500, -600],
    [7, 7, 7, 7, 7, 7, 7, 7],
    [12345, -6789, 111, 222, 333],
    [-1, -2, -3],
    [10, 20, 30, 40, 50, 60, 70],
  ];

  const wasmRecords = [];
  const pushRes = (fn, id, val, unsigned = false, outArr = null) => {
    const rec = { fn, id, result: unsigned ? (val >>> 0) : (val | 0) };
    if (outArr !== null) rec.out = outArr;
    wasmRecords.push(rec);
  };

  for (let i = 0; i < 8; i += 1) pushRes("add_sub_mul", i, ex.add_sub_mul(...addV[i]));
  for (let i = 0; i < 8; i += 1) pushRes("safe_sdiv_srem", i, ex.safe_sdiv_srem(...sdivV[i]));
  for (let i = 0; i < 8; i += 1) pushRes("safe_udiv_umod", i, ex.safe_udiv_umod(...udivV[i]), true);
  for (let i = 0; i < 8; i += 1) pushRes("bitwise_mix", i, ex.bitwise_mix(...bitV[i]), true);
  for (let i = 0; i < 8; i += 1) pushRes("popcount_loop", i, ex.popcount_loop(popV[i]));
  for (let i = 0; i < 8; i += 1) pushRes("branch_cascade", i, ex.branch_cascade(...brV[i]));
  for (let i = 0; i < 8; i += 1) pushRes("dispatch_switch", i, ex.dispatch_switch(i, 42 - i * 9, -11 + i * 5));
  for (let i = 0; i < 8; i += 1) pushRes("collatz_steps", i, ex.collatz_steps(colV[i]));
  for (let i = 0; i < 8; i += 1) pushRes("fib_rec", i, ex.fib_rec(fibV[i]));
  for (let i = 0; i < 8; i += 1) pushRes("gcd_rec", i, ex.gcd_rec(...gcdV[i]));

  // Safe WASM linear memory base offset >= 1024
  const BASE_PTR = 2048;
  for (let i = 0; i < 8; i += 1) {
    const arr = memInputs[i];
    const view = new Int32Array(mem.buffer, BASE_PTR, arr.length);
    for (let k = 0; k < arr.length; k += 1) view[k] = arr[k];
    const sum = ex.mem_weighted_sum(BASE_PTR, arr.length);
    pushRes("mem_weighted_sum", i, sum, false, Array.from(new Int32Array(mem.buffer, BASE_PTR, arr.length)));

    for (let k = 0; k < arr.length; k += 1) view[k] = arr[k];
    const cksum = ex.mem_reverse_xor_checksum(BASE_PTR, arr.length);
    pushRes("mem_reverse_xor_checksum", i, cksum, false, Array.from(new Int32Array(mem.buffer, BASE_PTR, arr.length)));
  }

  const mismatchList = [];
  if (nativeRecords.length !== wasmRecords.length) {
    mismatchList.push(`Vector count mismatch: native=${nativeRecords.length} wasm=${wasmRecords.length}`);
  }
  const n = Math.min(nativeRecords.length, wasmRecords.length);
  const coveredFns = new Set();
  for (let i = 0; i < n; i += 1) {
    const nr = nativeRecords[i];
    const wr = wasmRecords[i];
    coveredFns.add(nr.fn);
    if (nr.fn !== wr.fn || nr.id !== wr.id || nr.result !== wr.result) {
      mismatchList.push(`Mismatch at ${nr.fn}[${nr.id}]: native=${nr.result} wasm=${wr.result}`);
    } else if (nr.out) {
      const a = JSON.stringify(nr.out);
      const b = JSON.stringify(wr.out);
      if (a !== b) {
        mismatchList.push(`Memory mismatch at ${nr.fn}[${nr.id}]: native=${a} wasm=${b}`);
      }
    }
  }

  const report = {
    schemaVersion: "2.0",
    platform: `${process.platform}-${process.arch}`,
    functionsCovered: coveredFns.size,
    vectorsEvaluated: n,
    mismatches: mismatchList.length,
    mismatchDetails: mismatchList.slice(0, 20),
    wasmBytes: wasmBytes.length,
    wasmSha256,
    passed: mismatchList.length === 0 && n >= 80 && coveredFns.size === 12,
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
  if (!report.passed) {
    process.exitCode = 1;
  }
} finally {
  fs.rmSync(tmpDir, { recursive: true, force: true });
}
