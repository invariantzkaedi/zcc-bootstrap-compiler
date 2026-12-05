// ZKAEDI AETHER v5.0 — Input-Normalized Zero-Import 17-Kernel WASM32+SIMD128 Runner

import { GENOMES_V5, normalizeKernelParams } from "./genomes_v5.js";
import { bytesToHex, hexToBytes, sha256HexBytes } from "./aegis_v5.js";

export const VALID_KERNELS_V5 = new Set(GENOMES_V5.map((g) => g.kernel));

export function u32ToLeBytes(v) {
  const b = new Uint8Array(4);
  const u = v >>> 0;
  b[0] = u & 0xff;
  b[1] = (u >>> 8) & 0xff;
  b[2] = (u >>> 16) & 0xff;
  b[3] = (u >>> 24) & 0xff;
  return b;
}

export function percentileSorted(sorted, p) {
  if (!sorted.length) return 0;
  return sorted[Math.min(sorted.length - 1, Math.floor((sorted.length - 1) * p))];
}

export async function instantiateWasmZeroImport(mod) {
  const imports = WebAssembly.Module.imports(mod);
  if (imports.length !== 0) {
    throw new Error(`Security violation: expected 0 WASM imports, got ${imports.length}`);
  }
  const instance = await WebAssembly.instantiate(mod, {});
  return { instance, exports: instance.exports, exportNames: Object.keys(instance.exports) };
}

export function runBenchLoop(nBatches, batchIters, warmup, stepFn) {
  let scalarVal = 0, sink = 0;
  for (let i = 0; i < warmup; i++) sink ^= stepFn(i);
  const samples = [];
  const t0 = performance.now();
  for (let b = 0; b < nBatches; b++) {
    const bt0 = performance.now();
    for (let i = 0; i < batchIters; i++) {
      scalarVal = stepFn(b * batchIters + i);
      sink ^= scalarVal;
    }
    samples.push(performance.now() - bt0);
  }
  return { scalarVal, sink, wallMs: performance.now() - t0, samples };
}

export function runBenchKernelV5(exp, kname, params, iterations, warmup, seed = 1337) {
  const mem = exp.memory;
  const nBatches = 25;
  const batchIters = Math.max(1, Math.floor(iterations / nBatches));
  const actualIters = batchIters * nBatches;
  const p = params || {};

  if (kname === "vec_fma_like_f32") {
    const n = p.n ?? 1024;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_vec_fma_like_f32(n) | 0);
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, n * 4).slice() };
  }
  if (kname === "dot_i16_s") {
    const n = p.n ?? 1024;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_dot_i16_s(n) | 0);
    return { ...r, actualIters, batchIters, outBytes: u32ToLeBytes(r.scalarVal) };
  }
  if (kname === "fnv1a_hash32") {
    const n = p.n ?? 1024;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_fnv1a_hash32(n) >>> 0);
    return { ...r, actualIters, batchIters, outBytes: u32ToLeBytes(r.scalarVal) };
  }
  if (kname === "mandelbrot_tile") {
    const w = p.width ?? 32, h = p.height ?? 32, mi = p.max_iter ?? 64;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_mandelbrot_tile(w, h, mi) | 0);
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_mandel() >>> 0, w * h * 4).slice() };
  }
  if (kname === "hamiltonian_step") {
    const n = p.n ?? 256, s = p.steps ?? 32;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_hamiltonian_step(n, s) | 0);
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, n * 4).slice() };
  }
  if (kname === "anima_micro_step") {
    let acc = (p.seed ?? seed) >>> 0, sink = 0;
    for (let i = 0; i < warmup; i++) acc = exp.aether_anima_micro_step(acc, i >>> 0) >>> 0;
    sink ^= acc;
    acc = (p.seed ?? seed) >>> 0;
    const samples = [];
    const t0 = performance.now();
    for (let b = 0; b < nBatches; b++) {
      const bt0 = performance.now();
      for (let i = 0; i < batchIters; i++) acc = exp.aether_anima_micro_step(acc, (b * batchIters + i) >>> 0) >>> 0;
      samples.push(performance.now() - bt0);
    }
    return { scalarVal: acc >>> 0, sink: (sink ^ acc) >>> 0, wallMs: performance.now() - t0, samples, actualIters, batchIters, outBytes: u32ToLeBytes(acc) };
  }
  if (kname === "sha256_bytes") {
    const n = p.n ?? 1024;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_sha256_bytes(n) | 0);
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_sha256() >>> 0, 32).slice() };
  }
  if (kname === "julia_tile") {
    const w = p.width ?? 32, h = p.height ?? 32, mi = p.max_iter ?? 64;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_julia_tile(w, h, mi) | 0);
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_mandel() >>> 0, w * h * 4).slice() };
  }
  if (kname === "wave_1d_step") {
    const n = p.n ?? 256, s = p.steps ?? 32;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_wave_1d_step(n, s) | 0);
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, n * 4).slice() };
  }
  if (kname === "nbody_2d_step") {
    const n = p.n ?? 16, s = p.steps ?? 16;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_nbody_2d_step(n, s) | 0);
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, n * 16).slice() };
  }
  if (kname === "voronoi_field") {
    const w = p.width ?? 32, h = p.height ?? 32, sites = p.sites ?? 12, sd = p.seed ?? seed;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_voronoi_field(w, h, sites, sd) | 0);
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_mandel() >>> 0, w * h * 4).slice() };
  }
  if (kname === "fft_1d") {
    const n = p.n ?? 64, inv = p.inverse ?? 0;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => { exp.aether_fft_preset(n, 0); return exp.aether_fft_1d(n, inv) | 0; });
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, n * 8).slice() };
  }
  if (kname === "matmul_tiled_f32") {
    const n = p.n ?? 16;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_matmul_tiled_f32(n) | 0);
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_mat_c() >>> 0, n * n * 4).slice() };
  }
  if (kname === "gemm_i8") {
    const n = p.n ?? 16;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_gemm_i8(n) | 0);
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_i32_c() >>> 0, n * n * 4).slice() };
  }
  if (kname === "interval_poly_f32") {
    const n = p.n ?? 128, deg = p.degree ?? 4;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_interval_poly_f32(n, deg) | 0);
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, n * 8).slice() };
  }
  if (kname === "quat_julia_tile") {
    const w = p.width ?? 32, h = p.height ?? 32, mi = p.max_iter ?? 48;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_quat_julia_tile(w, h, mi) | 0);
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_mandel() >>> 0, w * h * 4).slice() };
  }
  if (kname === "monte_carlo_sim") {
    const paths = p.paths ?? 256, sd = p.seed ?? seed;
    const r = runBenchLoop(nBatches, batchIters, warmup, () => exp.aether_monte_carlo_sim(paths, sd) | 0);
    return { ...r, actualIters, batchIters, outBytes: new Uint8Array(mem.buffer, exp.aether_buf_mc_out() >>> 0, 8 * 4).slice() };
  }
  throw new Error(`Unsupported kernel in benchmark suite: ${kname}`);
}

export async function runQualifySuiteV5(exp, cfg = {}) {
  const seed = cfg.seed ?? 1337;
  const iterations = cfg.iterations ?? 60;
  const fastIterations = cfg.fastIterations ?? 500;
  const hamilIterations = cfg.hamilIterations ?? 125;
  const microIterations = cfg.microIterations ?? 10000;
  const warmup = cfg.warmup ?? 10;

  exp.aether_init_fixtures(seed | 0);
  const specs = [
    ["vec_fma_like_f32", { n: 1024 }, fastIterations],
    ["dot_i16_s", { n: 1024 }, fastIterations],
    ["fnv1a_hash32", { n: 1024 }, fastIterations],
    ["mandelbrot_tile", { width: 32, height: 32, max_iter: 64 }, iterations],
    ["hamiltonian_step", { n: 256, steps: 32 }, hamilIterations],
    ["anima_micro_step", { seed }, microIterations],
    ["sha256_bytes", { n: 1024 }, hamilIterations],
    ["julia_tile", { width: 32, height: 32, max_iter: 64 }, iterations],
    ["wave_1d_step", { n: 256, steps: 32 }, hamilIterations],
    ["nbody_2d_step", { n: 16, steps: 16 }, hamilIterations],
    ["voronoi_field", { width: 32, height: 32, sites: 12, seed }, iterations],
    ["fft_1d", { n: 64, inverse: 0 }, hamilIterations],
    ["matmul_tiled_f32", { n: 16 }, hamilIterations],
    ["gemm_i8", { n: 16 }, hamilIterations],
    ["interval_poly_f32", { n: 128, degree: 4 }, hamilIterations],
    ["quat_julia_tile", { width: 32, height: 32, max_iter: 48 }, iterations],
    ["monte_carlo_sim", { paths: 256, seed }, iterations],
  ];

  const kernels = {};
  let sink = 0;
  for (const [kname, params, iters] of specs) {
    const r = runBenchKernelV5(exp, kname, params, iters, warmup, seed);
    const digest = await sha256HexBytes(r.outBytes);
    const sorted = [...r.samples].sort((a, b) => a - b);
    sink ^= r.sink;
    kernels[kname] = {
      sha256: digest,
      scalar_val: r.scalarVal >>> 0,
      iterations: r.actualIters,
      wall_ms_total: r.wallMs,
      p50_ms_per_call: percentileSorted(sorted, 0.5) / r.batchIters,
      p95_ms_per_call: percentileSorted(sorted, 0.95) / r.batchIters,
      p99_ms_per_call: percentileSorted(sorted, 0.99) / r.batchIters,
      calls_per_sec: r.wallMs > 0 ? r.actualIters / (r.wallMs / 1000.0) : 0,
    };
  }
  return {
    simd_compiled: exp.aether_simd_compiled() | 0,
    wasm_memory_bytes: exp.memory.buffer.byteLength,
    wasm_memory_pages: Math.floor(exp.memory.buffer.byteLength / 65536),
    sink: sink >>> 0,
    kernels,
  };
}

export async function executeNormalizedAlgorithmV5(exp, kernel, normParams) {
  const np = normParams || normalizeKernelParams(kernel, {});
  const seed = np.seed;

  if (kernel === "vec_fma_like_f32") {
    if (np.custom) {
      new Float32Array(exp.memory.buffer, exp.aether_buf_a() >>> 0, np.n).set(np.a);
      new Float32Array(exp.memory.buffer, exp.aether_buf_b() >>> 0, np.n).set(np.b);
      new Float32Array(exp.memory.buffer, exp.aether_buf_c() >>> 0, np.n).set(np.c);
      exp.aether_vec_fma_like_f32(np.n);
      const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_out() >>> 0, np.n * 4).slice();
      const floats = Array.from(new Float32Array(outBytes.buffer));
      return { outBytes, result: { n: np.n, out: floats, floats }, pipeFloats: floats };
    }
    exp.aether_init_fixtures(seed);
    exp.aether_vec_fma_like_f32(np.n);
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_out() >>> 0, np.n * 4).slice();
    const floats = Array.from(new Float32Array(outBytes.buffer));
    return { outBytes, result: { n: np.n, seed, out: floats.slice(0, 64), floats: floats.slice(0, 64) }, pipeFloats: floats };
  }

  if (kernel === "dot_i16_s") {
    exp.aether_init_fixtures(seed);
    const dotVal = exp.aether_dot_i16_s(np.n) | 0;
    return { outBytes: u32ToLeBytes(dotVal), result: { n: np.n, seed, dot_i32: dotVal } };
  }

  if (kernel === "fnv1a_hash32") {
    exp.aether_init_fixtures(seed);
    if (np.input_kind === "bytes_hex") {
      new Uint8Array(exp.memory.buffer, exp.aether_buf_hash() >>> 0, np.byte_len).set(hexToBytes(np.bytes_hex));
    } else if (np.input_kind === "text") {
      new Uint8Array(exp.memory.buffer, exp.aether_buf_hash() >>> 0, np.byte_len).set(new TextEncoder().encode(np.text));
    }
    const h = exp.aether_fnv1a_hash32(np.byte_len) >>> 0;
    return { outBytes: u32ToLeBytes(h), result: { byte_len: np.byte_len, fnv1a_u32: h, fnv1a_hex: h.toString(16).padStart(8, "0") } };
  }

  if (kernel === "sha256_bytes") {
    exp.aether_init_fixtures(seed);
    if (np.input_kind === "bytes_hex") {
      new Uint8Array(exp.memory.buffer, exp.aether_buf_hash() >>> 0, np.byte_len).set(hexToBytes(np.bytes_hex));
    } else if (np.input_kind === "text") {
      new Uint8Array(exp.memory.buffer, exp.aether_buf_hash() >>> 0, np.byte_len).set(new TextEncoder().encode(np.text));
    }
    exp.aether_sha256_bytes(np.byte_len);
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_sha256() >>> 0, 32).slice();
    return { outBytes, result: { byte_len: np.byte_len, sha256: bytesToHex(outBytes) } };
  }

  if (kernel === "mandelbrot_tile") {
    exp.aether_init_fixtures(seed);
    const sum = np.viewport
      ? (exp.aether_mandelbrot_viewport(np.width, np.height, np.max_iter, np.xmin, np.xmax, np.ymin, np.ymax) | 0)
      : (exp.aether_mandelbrot_tile(np.width, np.height, np.max_iter) | 0);
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_mandel() >>> 0, np.width * np.height * 4).slice();
    return { outBytes, result: { width: np.width, height: np.height, max_iter: np.max_iter, iter_sum: sum, preview: Array.from(new Int32Array(outBytes.buffer)).slice(0, 64) } };
  }

  if (kernel === "julia_tile") {
    exp.aether_init_fixtures(seed);
    const sum = np.viewport
      ? (exp.aether_julia_viewport(np.width, np.height, np.max_iter, np.c_re, np.c_im, np.xmin, np.xmax, np.ymin, np.ymax) | 0)
      : (exp.aether_julia_tile(np.width, np.height, np.max_iter) | 0);
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_mandel() >>> 0, np.width * np.height * 4).slice();
    return { outBytes, result: { width: np.width, height: np.height, max_iter: np.max_iter, iter_sum: sum, preview: Array.from(new Int32Array(outBytes.buffer)).slice(0, 64) } };
  }

  if (kernel === "quat_julia_tile") {
    exp.aether_init_fixtures(seed);
    const sum = np.viewport
      ? (exp.aether_quat_julia_4d(np.width, np.height, np.max_iter, np.cx, np.cy, np.cz, np.cw, np.zslice) | 0)
      : (exp.aether_quat_julia_tile(np.width, np.height, np.max_iter) | 0);
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_mandel() >>> 0, np.width * np.height * 4).slice();
    return { outBytes, result: { width: np.width, height: np.height, max_iter: np.max_iter, iter_sum: sum, preview: Array.from(new Int32Array(outBytes.buffer)).slice(0, 64) } };
  }

  if (kernel === "hamiltonian_step") {
    exp.aether_init_fixtures(seed);
    exp.aether_hamiltonian_step(np.n, np.steps);
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_out() >>> 0, np.n * 4).slice();
    const floats = Array.from(new Float32Array(outBytes.buffer));
    return { outBytes, result: { n: np.n, steps: np.steps, preview: floats.slice(0, 32) }, pipeFloats: floats };
  }

  if (kernel === "anima_micro_step") {
    let acc = seed >>> 0;
    for (let i = 0; i < np.steps; i++) acc = exp.aether_anima_micro_step(acc, i >>> 0) >>> 0;
    return { outBytes: u32ToLeBytes(acc), result: { seed, steps: np.steps, final_state_u32: acc, final_state_hex: acc.toString(16).padStart(8, "0") } };
  }

  if (kernel === "wave_1d_step") {
    exp.aether_init_fixtures(seed);
    exp.aether_wave_1d_step(np.n, np.steps);
    const energy = exp.aether_wave_energy_x1000(np.n) | 0;
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_out() >>> 0, np.n * 4).slice();
    const floats = Array.from(new Float32Array(outBytes.buffer));
    return { outBytes, result: { n: np.n, steps: np.steps, energy_x1000: energy, preview: floats.slice(0, 32) }, pipeFloats: floats };
  }

  if (kernel === "nbody_2d_step") {
    exp.aether_init_fixtures(seed);
    exp.aether_nbody_2d_step(np.n, np.steps);
    const energy = exp.aether_nbody_energy_x1000(np.n) | 0;
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_out() >>> 0, np.n * 16).slice();
    const floats = Array.from(new Float32Array(outBytes.buffer));
    return { outBytes, result: { n: np.n, steps: np.steps, energy_x1000: energy, preview: floats.slice(0, 16) }, pipeFloats: floats };
  }

  if (kernel === "voronoi_field") {
    exp.aether_init_fixtures(seed);
    const csum = exp.aether_voronoi_field(np.width, np.height, np.sites, seed) | 0;
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_mandel() >>> 0, np.width * np.height * 4).slice();
    return { outBytes, result: { width: np.width, height: np.height, sites: np.sites, seed, checksum: csum >>> 0, preview: Array.from(new Int32Array(outBytes.buffer)).slice(0, 64) } };
  }

  if (kernel === "fft_1d") {
    exp.aether_init_fixtures(seed);
    if (np.custom) {
      new Float32Array(exp.memory.buffer, exp.aether_buf_fft_re() >>> 0, np.n).set(np.re);
      new Float32Array(exp.memory.buffer, exp.aether_buf_fft_im() >>> 0, np.n).set(np.im);
    } else {
      exp.aether_fft_preset(np.n, np.preset);
    }
    exp.aether_fft_1d(np.n, np.inverse);
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_out() >>> 0, np.n * 8).slice();
    const planar = Array.from(new Float32Array(outBytes.buffer));
    const reOut = [], imOut = [], mags = [];
    for (let i = 0; i < np.n; i++) {
      const r = planar[i], im = planar[np.n + i];
      reOut.push(r);
      imOut.push(im);
      mags.push(Math.hypot(r, im));
    }
    return { outBytes, result: { n: np.n, inverse: np.inverse, re_preview: reOut.slice(0, 16), im_preview: imOut.slice(0, 16), magnitudes: mags.slice(0, 32) }, pipeFloats: mags };
  }

  if (kernel === "matmul_tiled_f32") {
    exp.aether_init_fixtures(seed);
    exp.aether_matmul_tiled_f32(np.n);
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_mat_c() >>> 0, np.n * np.n * 4).slice();
    const floats = Array.from(new Float32Array(outBytes.buffer));
    return { outBytes, result: { n: np.n, elements: np.n * np.n, preview: floats.slice(0, 16) }, pipeFloats: floats };
  }

  if (kernel === "gemm_i8") {
    exp.aether_init_fixtures(seed);
    const trace = exp.aether_gemm_i8(np.n) | 0;
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_i32_c() >>> 0, np.n * np.n * 4).slice();
    return { outBytes, result: { n: np.n, elements: np.n * np.n, sum_preview: trace, preview: Array.from(new Int32Array(outBytes.buffer)).slice(0, 16) } };
  }

  if (kernel === "interval_poly_f32") {
    exp.aether_init_fixtures(seed);
    if (np.custom) {
      const loArr = new Float32Array(np.n), hiArr = new Float32Array(np.n);
      for (let i = 0; i < np.n; i++) {
        loArr[i] = np.values[i] - np.radius;
        hiArr[i] = np.values[i] + np.radius;
      }
      new Float32Array(exp.memory.buffer, exp.aether_buf_iv_in_lo() >>> 0, np.n).set(loArr);
      new Float32Array(exp.memory.buffer, exp.aether_buf_iv_in_hi() >>> 0, np.n).set(hiArr);
    }
    exp.aether_interval_poly_f32(np.n, np.degree);
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_out() >>> 0, np.n * 8).slice();
    const planar = Array.from(new Float32Array(outBytes.buffer));
    let maxWidth = 0;
    const intervals = [];
    for (let i = 0; i < Math.min(16, np.n); i++) {
      const lo = planar[i], hi = planar[np.n + i];
      if (hi - lo > maxWidth) maxWidth = hi - lo;
      intervals.push([lo, hi]);
    }
    return { outBytes, result: { n: np.n, degree: np.degree, max_interval_width_preview: maxWidth, intervals_preview: intervals } };
  }

  if (kernel === "monte_carlo_sim") {
    exp.aether_init_fixtures(seed);
    exp.aether_monte_carlo_sim(np.paths, seed);
    const outBytes = new Uint8Array(exp.memory.buffer, exp.aether_buf_mc_out() >>> 0, 32).slice();
    const f = Array.from(new Float32Array(outBytes.buffer));
    return { outBytes, result: { paths: np.paths, seed, pi_estimate: f[0], mean: f[1], variance: f[2], abs_pi_error: f[3], out_f32: f } };
  }

  throw new Error(`Unsupported kernel: ${kernel}`);
}
