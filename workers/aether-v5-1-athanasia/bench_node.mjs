import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { performance } from "node:perf_hooks";

function parseArgs(argv) {
  const out = {
    scalar: "workers/aether-v5-athanasia/src/wasm/aether_v5_scalar.wasm",
    simd: "workers/aether-v5-athanasia/src/wasm/aether_v5_simd128.wasm",
    iterations: 1000,
    fastIterations: 20000,
    hamilIterations: 2000,
    microIterations: 500000,
    warmup: 100,
    seed: 1337,
  };
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--scalar" && i + 1 < argv.length) out.scalar = argv[++i];
    else if (a === "--simd" && i + 1 < argv.length) out.simd = argv[++i];
    else if (a === "--iterations" && i + 1 < argv.length) out.iterations = Number(argv[++i]);
    else if (a === "--fast-iterations" && i + 1 < argv.length) out.fastIterations = Number(argv[++i]);
    else if (a === "--hamil-iterations" && i + 1 < argv.length) out.hamilIterations = Number(argv[++i]);
    else if (a === "--micro-iterations" && i + 1 < argv.length) out.microIterations = Number(argv[++i]);
    else if (a === "--warmup" && i + 1 < argv.length) out.warmup = Number(argv[++i]);
    else if (a === "--seed" && i + 1 < argv.length) out.seed = Number(argv[++i]);
  }
  return out;
}

function sha256Hex(bytes) {
  return crypto.createHash("sha256").update(bytes).digest("hex");
}

function u32ToLeBytes(v) {
  const b = new Uint8Array(4);
  const u = v >>> 0;
  b[0] = u & 0xff;
  b[1] = (u >>> 8) & 0xff;
  b[2] = (u >>> 16) & 0xff;
  b[3] = (u >>> 24) & 0xff;
  return b;
}

function percentileSorted(sorted, p) {
  if (!sorted.length) return 0;
  const idx = Math.min(sorted.length - 1, Math.floor((sorted.length - 1) * p));
  return sorted[idx];
}

function runKernel(exp, kname, iters, warmup, seed) {
  const mem = exp.memory;
  const nBatches = 25;
  const batchIters = Math.max(1, Math.floor(iters / nBatches));
  const actualIters = batchIters * nBatches;
  const samples = [];
  let scalarVal = 0;
  let sink = 0;
  let outBytes = null;

  const execOnce = (idx) => {
    if (kname === "vec_fma_like_f32") return exp.aether_vec_fma_like_f32(1024) | 0;
    if (kname === "dot_i16_s") return exp.aether_dot_i16_s(1024) | 0;
    if (kname === "fnv1a_hash32") return exp.aether_fnv1a_hash32(1024) >>> 0;
    if (kname === "mandelbrot_tile") return exp.aether_mandelbrot_tile(32, 32, 64) | 0;
    if (kname === "hamiltonian_step") return exp.aether_hamiltonian_step(256, 32) | 0;
    if (kname === "anima_micro_step") {
      scalarVal = exp.aether_anima_micro_step(scalarVal >>> 0, idx >>> 0) >>> 0;
      return scalarVal;
    }
    if (kname === "sha256_bytes") return exp.aether_sha256_bytes(1024) | 0;
    if (kname === "julia_tile") return exp.aether_julia_tile(32, 32, 64) | 0;
    if (kname === "wave_1d_step") return exp.aether_wave_1d_step(256, 32) | 0;
    if (kname === "nbody_2d_step") return exp.aether_nbody_2d_step(16, 16) | 0;
    if (kname === "voronoi_field") return exp.aether_voronoi_field(32, 32, 12, seed | 0) | 0;
    if (kname === "fft_1d") {
      exp.aether_fft_preset(64, 0);
      return exp.aether_fft_1d(64, 0) | 0;
    }
    if (kname === "matmul_tiled_f32") return exp.aether_matmul_tiled_f32(16) | 0;
    if (kname === "gemm_i8") return exp.aether_gemm_i8(16) | 0;
    if (kname === "interval_poly_f32") return exp.aether_interval_poly_f32(128, 4) | 0;
    if (kname === "quat_julia_tile") return exp.aether_quat_julia_tile(32, 32, 48) | 0;
    if (kname === "monte_carlo_sim") return exp.aether_monte_carlo_sim(256, seed | 0) | 0;
    throw new Error(`Unknown kernel: ${kname}`);
  };

  if (kname === "anima_micro_step") {
    scalarVal = seed >>> 0;
    for (let i = 0; i < warmup; i++) execOnce(i);
    sink ^= scalarVal;
    scalarVal = seed >>> 0;
  } else {
    for (let i = 0; i < warmup; i++) sink ^= execOnce(i);
  }

  const cpu0 = process.cpuUsage();
  const w0 = performance.now();
  for (let b = 0; b < nBatches; b++) {
    const bw0 = performance.now();
    for (let i = 0; i < batchIters; i++) {
      scalarVal = execOnce(b * batchIters + i);
      sink ^= scalarVal;
    }
    samples.push(performance.now() - bw0);
  }
  const wallMs = performance.now() - w0;
  const cpuDelta = process.cpuUsage(cpu0);
  const cpuMs = (cpuDelta.user + cpuDelta.system) / 1000.0;

  if (kname === "vec_fma_like_f32") {
    outBytes = new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, 1024 * 4).slice();
  } else if (kname === "mandelbrot_tile" || kname === "julia_tile" || kname === "voronoi_field" || kname === "quat_julia_tile") {
    outBytes = new Uint8Array(mem.buffer, exp.aether_buf_mandel() >>> 0, 1024 * 4).slice();
  } else if (kname === "hamiltonian_step" || kname === "wave_1d_step" || kname === "interval_poly_f32") {
    outBytes = new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, 256 * 4).slice();
  } else if (kname === "fft_1d") {
    outBytes = new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, 128 * 4).slice();
  } else if (kname === "nbody_2d_step") {
    outBytes = new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, 64 * 4).slice();
  } else if (kname === "matmul_tiled_f32") {
    outBytes = new Uint8Array(mem.buffer, exp.aether_buf_mat_c() >>> 0, 256 * 4).slice();
  } else if (kname === "gemm_i8") {
    outBytes = new Uint8Array(mem.buffer, exp.aether_buf_i32_c() >>> 0, 256 * 4).slice();
  } else if (kname === "monte_carlo_sim") {
    outBytes = new Uint8Array(mem.buffer, exp.aether_buf_mc_out() >>> 0, 8 * 4).slice();
  } else if (kname === "sha256_bytes") {
    outBytes = new Uint8Array(mem.buffer, exp.aether_buf_sha256() >>> 0, 32).slice();
  } else {
    outBytes = u32ToLeBytes(scalarVal);
  }

  const sorted = [...samples].sort((a, b) => a - b);
  return {
    sha256: sha256Hex(outBytes),
    scalar_val: scalarVal >>> 0,
    iterations: actualIters,
    cpu_ms_total: cpuMs,
    wall_ms_total: wallMs,
    p50_ms_per_call: percentileSorted(sorted, 0.5) / batchIters,
    p95_ms_per_call: percentileSorted(sorted, 0.95) / batchIters,
    p99_ms_per_call: percentileSorted(sorted, 0.99) / batchIters,
    calls_per_sec: wallMs > 0 ? actualIters / (wallMs / 1000.0) : 0,
    sink: sink >>> 0,
  };
}

async function benchWasmFile(wasmPath, args) {
  const abs = path.resolve(wasmPath);
  const bytes = fs.readFileSync(abs);
  if (!WebAssembly.validate(bytes)) {
    throw new Error(`WebAssembly.validate failed: ${abs}`);
  }
  const mod = await WebAssembly.compile(bytes);
  const imports = WebAssembly.Module.imports(mod);
  if (imports.length !== 0) {
    throw new Error(`Expected 0 imports in ${abs}, got ${imports.length}`);
  }
  const inst = await WebAssembly.instantiate(mod, {});
  const exp = inst.exports;
  exp.aether_init_fixtures(args.seed | 0);

  const specs = [
    ["vec_fma_like_f32", args.fastIterations],
    ["dot_i16_s", args.fastIterations],
    ["fnv1a_hash32", args.fastIterations],
    ["mandelbrot_tile", args.iterations],
    ["hamiltonian_step", args.hamilIterations],
    ["anima_micro_step", args.microIterations],
    ["sha256_bytes", args.hamilIterations],
    ["julia_tile", args.iterations],
    ["wave_1d_step", args.hamilIterations],
    ["nbody_2d_step", args.hamilIterations],
    ["voronoi_field", args.iterations],
    ["fft_1d", args.hamilIterations],
    ["matmul_tiled_f32", args.hamilIterations],
    ["gemm_i8", args.hamilIterations],
    ["interval_poly_f32", args.hamilIterations],
    ["quat_julia_tile", args.iterations],
    ["monte_carlo_sim", args.iterations],
  ];

  const kernels = {};
  let sink = 0;
  for (const [kname, iters] of specs) {
    const r = runKernel(exp, kname, iters, args.warmup, args.seed);
    sink ^= r.sink;
    delete r.sink;
    kernels[kname] = r;
  }

  return {
    wasm_bytes: bytes.length,
    simd_compiled: exp.aether_simd_compiled() | 0,
    wasm_memory_bytes: exp.memory.buffer.byteLength,
    wasm_memory_pages: Math.floor(exp.memory.buffer.byteLength / 65536),
    sink: sink >>> 0,
    kernels,
  };
}

async function main() {
  const args = parseArgs(process.argv);
  const scalar = await benchWasmFile(args.scalar, args);
  const simd128 = await benchWasmFile(args.simd, args);
  const mem = process.memoryUsage();
  console.log(
    JSON.stringify({
      runtime: `nodejs-${process.version}`,
      seed: args.seed,
      process_rss_bytes: mem.rss,
      heap_used_bytes: mem.heapUsed,
      scalar,
      simd128,
    })
  );
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
