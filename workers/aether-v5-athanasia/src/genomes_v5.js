// ZKAEDI AETHER v5.0 ("ATHANASIA OMEGA") — Genomes + METRON II Input-Normalized Deterministic Resource Accounting

export const WASM_LINEAR_MEMORY_BYTES = 262144; // 4 x 64 KiB fixed zero-import WASM pages
export const HOST_OVERHEAD_BYTES = 16384;

export const GENOMES_V5 = [
  { id: "PHOTON_FMA", generation: 1, status: "promoted", algorithm: "fma", kernel: "vec_fma_like_f32", endpoint: "/v1/vec/fma", domain: "vector_linalg", description: "IEEE-754 float32 fused multiply-add (a*b + c).", default_params: { n: 1024, seed: 1337 }, supports_simd128: true, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "VECTOR_DOT", generation: 1, status: "promoted", algorithm: "dot_i16", kernel: "dot_i16_s", endpoint: "/v1/execute", domain: "vector_linalg", description: "Saturating 16-bit integer dot product using i32x4.dot_i16x8_s.", default_params: { n: 1024, seed: 1337 }, supports_simd128: true, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "KRONOS_FNV", generation: 1, status: "promoted", algorithm: "fnv1a", kernel: "fnv1a_hash32", endpoint: "/v1/hash", domain: "cryptography_hash", description: "32-bit FNV-1a streaming hash.", default_params: { n: 1024, seed: 1337 }, supports_simd128: false, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "CHRYSOPOEIA", generation: 2, status: "promoted", algorithm: "mandelbrot", kernel: "mandelbrot_tile", endpoint: "/v1/fractal/mandelbrot", domain: "fractal_geometry", description: "Period-2 bulb & cardioid pruned Mandelbrot tile generator.", default_params: { width: 32, height: 32, max_iter: 64, seed: 1337 }, supports_simd128: true, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "HAMILTON_SOLVER", generation: 2, status: "promoted", algorithm: "hamiltonian", kernel: "hamiltonian_step", endpoint: "/v1/physics/hamiltonian", domain: "physics_simulation", description: "Coupled discrete Hamiltonian field oscillator step integrator.", default_params: { n: 256, steps: 32, seed: 1337 }, supports_simd128: true, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "ANIMA_CHRONO", generation: 1, status: "promoted", algorithm: "anima", kernel: "anima_micro_step", endpoint: "/v1/execute", domain: "prng_state", description: "Bitwise deterministic xorshift-mix transition kernel.", default_params: { seed: 1337, steps: 256 }, supports_simd128: false, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "AEGIS_SHA256", generation: 1, status: "promoted", algorithm: "sha256", kernel: "sha256_bytes", endpoint: "/v1/hash", domain: "cryptography_hash", description: "FIPS 180-4 SHA-256 freestanding C99 kernel.", default_params: { n: 1024, seed: 1337 }, supports_simd128: false, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "JULIA_MORPH", generation: 3, status: "promoted", algorithm: "julia", kernel: "julia_tile", endpoint: "/v1/fractal/julia", domain: "fractal_geometry", description: "Complex quadratic Julia set viewport evaluator.", default_params: { width: 32, height: 32, max_iter: 64, seed: 1337 }, supports_simd128: false, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "KYMA_WAVE", generation: 3, status: "promoted", algorithm: "wave1d", kernel: "wave_1d_step", endpoint: "/v1/physics/wave1d", domain: "physics_simulation", description: "1D FDTD acoustic wave equation solver.", default_params: { n: 256, steps: 32, seed: 1337 }, supports_simd128: false, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "GRAVITAS_VERLET", generation: 3, status: "promoted", algorithm: "nbody2d", kernel: "nbody_2d_step", endpoint: "/v1/physics/nbody2d", domain: "physics_simulation", description: "Symplectic Velocity-Verlet 2D N-Body solver.", default_params: { n: 16, steps: 16, seed: 1337 }, supports_simd128: false, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "TESSELLA_VORONOI", generation: 3, status: "promoted", algorithm: "voronoi", kernel: "voronoi_field", endpoint: "/v1/geometry/voronoi", domain: "computational_geometry", description: "Deterministic 2D Voronoi partition lattice.", default_params: { width: 32, height: 32, sites: 12, seed: 1337 }, supports_simd128: false, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "FOURIER", generation: 4, status: "promoted", algorithm: "fft", kernel: "fft_1d", endpoint: "/v1/signal/fft", domain: "signal_processing", description: "Radix-2 Cooley-Tukey 1D complex FFT/IFFT.", default_params: { n: 64, inverse: 0, preset: 0, seed: 1337 }, supports_simd128: false, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "TENSORIS", generation: 4, status: "promoted", algorithm: "matmul", kernel: "matmul_tiled_f32", endpoint: "/v1/linalg/matmul", domain: "vector_linalg", description: "4x4 cache-tiled IEEE-754 float32 square matrix multiplication.", default_params: { n: 16, seed: 1337 }, supports_simd128: true, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "LOGISTIKON", generation: 4, status: "promoted", algorithm: "gemm_i8", kernel: "gemm_i8", endpoint: "/v1/ml/gemm-i8", domain: "quantized_ml", description: "Quantized int8 -> int32 matrix multiplication.", default_params: { n: 16, seed: 1337 }, supports_simd128: true, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "APODEIXIS", generation: 4, status: "promoted", algorithm: "interval", kernel: "interval_poly_f32", endpoint: "/v1/verify/interval", domain: "formal_numerical", description: "Outward-rounded IEEE-754 interval Horner polynomial enclosure.", default_params: { n: 128, degree: 4, seed: 1337 }, supports_simd128: false, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "TESSERACT", generation: 4, status: "promoted", algorithm: "quat_julia", kernel: "quat_julia_tile", endpoint: "/v1/fractal/tesseract", domain: "fractal_geometry", description: "4D Hamiltonian quaternion Julia slice evaluator.", default_params: { width: 32, height: 32, max_iter: 48, seed: 1337 }, supports_simd128: false, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
  { id: "STOCHASIS", generation: 4, status: "promoted", algorithm: "montecarlo", kernel: "monte_carlo_sim", endpoint: "/v1/stats/montecarlo", domain: "stochastic_simulation", description: "Deterministic xorshift32 Monte Carlo pi & variance estimator.", default_params: { paths: 256, seed: 1337 }, supports_simd128: false, evidence_tier: "E2_LOCAL_PARITY_VERIFIED" },
];

export const DEFERRED_GENOMES_V5 = [
  { id: "KALMAN_1D", kernel: "kalman_filter_1d", status: "deferred", reason: "Scheduled post-v5.0; requires covariance positive-definite adversarial oracle" },
  { id: "KD_TREE_2D", kernel: "kdtree_nn_2d", status: "deferred", reason: "Scheduled post-v5.0; requires dynamic scratch arena verification" },
  { id: "RAYCAST_DDA", kernel: "dda_raycast_grid", status: "deferred", reason: "Scheduled post-v5.0; corner-grazing tie-break audit pending" },
  { id: "CHOLESKY_F32", kernel: "cholesky_spd_f32", status: "deferred", reason: "Scheduled post-v5.0; ill-conditioned fallback contract pending" },
  { id: "BLAKE3_CHUNK", kernel: "blake3_single_chunk", status: "deferred", reason: "Scheduled post-v5.0; RFC test vector expansion pending" },
  { id: "SOFTMAX_I8", kernel: "softmax_q7", status: "deferred", reason: "Scheduled post-v5.0; LUT monotonicity oracle pending" },
  { id: "PERLIN_2D", kernel: "perlin_noise_2d", status: "deferred", reason: "Scheduled post-v5.0; gradient lattice cross-arch rounding check pending" },
  { id: "AES_CTR_128", kernel: "aes128_ctr_block", status: "deferred", reason: "Scheduled post-v5.0; masked constant-time T-table audit pending" },
  { id: "CONVOLUTION_2D", kernel: "conv2d_3x3_f32", status: "deferred", reason: "Scheduled post-v5.0; padded boundary invariant suite pending" },
];

export const QUARANTINE_POLICY = {
  rule: "fail_closed",
  required_gates: [
    "zero_wasm_imports",
    "wabt_wasm_validate",
    "autogenesis_3way_wasm_parity",
    "metron_ii_normalized_budget",
    "apodeixis_ii_oracle_pass",
    "anagnorisis_blind_holdout_pass",
  ],
  quarantined_genomes: [],
};

export function getGenomeV5(idOrAlg) {
  if (!idOrAlg) return null;
  const q = String(idOrAlg).toLowerCase();
  return (
    GENOMES_V5.find(
      (g) => g.id.toLowerCase() === q || g.algorithm.toLowerCase() === q || g.kernel.toLowerCase() === q
    ) || null
  );
}

export function listGenomesV5(includeDeferred = false) {
  return {
    promoted_count: GENOMES_V5.length,
    deferred_count: DEFERRED_GENOMES_V5.length,
    quarantined_count: QUARANTINE_POLICY.quarantined_genomes.length,
    quarantine_policy: QUARANTINE_POLICY,
    promoted: GENOMES_V5,
    ...(includeDeferred ? { deferred: DEFERRED_GENOMES_V5 } : {}),
  };
}

const _te = new TextEncoder();

/** METRON II Step 1: Normalize and validate parameters BEFORE cost estimation or WASM execution. */
export function normalizeKernelParams(kernel, rawParams = {}) {
  if (rawParams !== undefined && rawParams !== null && (typeof rawParams !== "object" || Array.isArray(rawParams))) {
    throw new Error("params must be an object");
  }
  const p = rawParams || {};
  const seed = p.seed === undefined ? 1337 : Number(p.seed);
  if (!Number.isInteger(seed)) throw new Error("Invalid integer seed");

  if (kernel === "vec_fma_like_f32") {
    if (Array.isArray(p.a) && Array.isArray(p.b) && Array.isArray(p.c)) {
      const n = p.a.length;
      if (n < 1 || n > 1024 || p.b.length !== n || p.c.length !== n) {
        throw new Error("Vectors a, b, c must have equal length in 1..1024");
      }
      for (let i = 0; i < n; i++) {
        if (!Number.isFinite(p.a[i]) || !Number.isFinite(p.b[i]) || !Number.isFinite(p.c[i])) {
          throw new Error("All vector elements must be finite");
        }
      }
      return { custom: true, n, a: p.a.map(Number), b: p.b.map(Number), c: p.c.map(Number), seed };
    }
    const n = Number(p.n ?? 256);
    if (!Number.isInteger(n) || n < 1 || n > 1024) throw new Error("Invalid n in 1..1024 for vec_fma_like_f32");
    return { custom: false, n, seed };
  }

  if (kernel === "dot_i16_s") {
    const n = Number(p.n ?? 1024);
    if (!Number.isInteger(n) || n < 8 || n > 4096 || (n & 7) !== 0) {
      throw new Error("Invalid n for dot_i16_s (multiple of 8 in 8..4096)");
    }
    return { n, seed };
  }

  if (kernel === "fnv1a_hash32" || kernel === "sha256_bytes") {
    const minLen = kernel === "sha256_bytes" ? 0 : 1;
    if (typeof p.bytes_hex === "string") {
      if (p.bytes_hex.length % 2 !== 0 || !/^[0-9a-fA-F]*$/.test(p.bytes_hex)) {
        throw new Error("Invalid bytes_hex encoding");
      }
      const byteLen = p.bytes_hex.length / 2;
      if (byteLen < minLen || byteLen > 4096) {
        throw new Error(`bytes_hex decoded length ${byteLen} out of bounds [${minLen}..4096]`);
      }
      return { input_kind: "bytes_hex", byte_len: byteLen, bytes_hex: p.bytes_hex.toLowerCase(), seed };
    }
    if (typeof p.text === "string") {
      const enc = _te.encode(p.text);
      if (enc.length < minLen || enc.length > 4096) {
        throw new Error(`text UTF-8 length ${enc.length} out of bounds [${minLen}..4096]`);
      }
      return { input_kind: "text", byte_len: enc.length, text: p.text, seed };
    }
    const n = Number(p.n ?? 1024);
    if (!Number.isInteger(n) || n < minLen || n > 4096) {
      throw new Error(`Invalid n in ${minLen}..4096 for ${kernel}`);
    }
    return { input_kind: "fixture", byte_len: n, n, seed };
  }

  if (kernel === "mandelbrot_tile" || kernel === "julia_tile") {
    const w = Number(p.width ?? 32), h = Number(p.height ?? 32), mi = Number(p.max_iter ?? 64);
    if (!Number.isInteger(w) || !Number.isInteger(h) || !Number.isInteger(mi) || w < 1 || h < 1 || w * h > 4096 || mi < 1 || mi > 256) {
      throw new Error(`Invalid dimensions for ${kernel}`);
    }
    const out = { width: w, height: h, max_iter: mi, seed };
    if (kernel === "mandelbrot_tile" && (p.xmin !== undefined || p.xmax !== undefined || p.ymin !== undefined || p.ymax !== undefined)) {
      const xmin = Number(p.xmin ?? -2.0), xmax = Number(p.xmax ?? 1.0), ymin = Number(p.ymin ?? -1.2), ymax = Number(p.ymax ?? 1.2);
      if (![xmin, xmax, ymin, ymax].every(Number.isFinite) || xmax <= xmin || ymax <= ymin) throw new Error("Invalid viewport bounds");
      return { ...out, viewport: true, xmin, xmax, ymin, ymax };
    }
    if (kernel === "julia_tile" && (p.c_re !== undefined || p.xmin !== undefined)) {
      const c_re = Number(p.c_re ?? -0.74543), c_im = Number(p.c_im ?? 0.11301);
      const xmin = Number(p.xmin ?? -1.6), xmax = Number(p.xmax ?? 1.6), ymin = Number(p.ymin ?? -1.6), ymax = Number(p.ymax ?? 1.6);
      if (![c_re, c_im, xmin, xmax, ymin, ymax].every(Number.isFinite) || xmax <= xmin || ymax <= ymin) throw new Error("Invalid julia bounds");
      return { ...out, viewport: true, c_re, c_im, xmin, xmax, ymin, ymax };
    }
    return out;
  }

  if (kernel === "quat_julia_tile") {
    const w = Number(p.width ?? 32), h = Number(p.height ?? 32), mi = Number(p.max_iter ?? 48);
    if (!Number.isInteger(w) || !Number.isInteger(h) || !Number.isInteger(mi) || w < 1 || h < 1 || w * h > 4096 || mi < 1 || mi > 128) {
      throw new Error("Invalid dimensions for quat_julia_tile");
    }
    if (p.cx !== undefined || p.zslice !== undefined) {
      const cx = Number(p.cx ?? -0.2), cy = Number(p.cy ?? 0.6), cz = Number(p.cz ?? 0.2), cw = Number(p.cw ?? -0.2), zslice = Number(p.zslice ?? 0.0);
      if (![cx, cy, cz, cw, zslice].every(Number.isFinite)) throw new Error("Invalid quaternion slice parameters");
      return { width: w, height: h, max_iter: mi, viewport: true, cx, cy, cz, cw, zslice, seed };
    }
    return { width: w, height: h, max_iter: mi, seed };
  }

  if (kernel === "hamiltonian_step") {
    const n = Number(p.n ?? 256), steps = Number(p.steps ?? 32);
    if (!Number.isInteger(n) || !Number.isInteger(steps) || n < 1 || n > 1024 || steps < 1 || steps > 256) {
      throw new Error("Invalid hamiltonian_step args");
    }
    return { n, steps, seed };
  }

  if (kernel === "anima_micro_step") {
    const steps = Number(p.steps ?? 256);
    if (!Number.isInteger(steps) || steps < 1 || steps > 100000) throw new Error("Invalid steps in 1..100000");
    return { seed, steps };
  }

  if (kernel === "wave_1d_step") {
    const n = Number(p.n ?? 256), steps = Number(p.steps ?? 32);
    if (!Number.isInteger(n) || !Number.isInteger(steps) || n < 8 || n > 1024 || steps < 1 || steps > 128) {
      throw new Error("Invalid wave_1d_step args");
    }
    return { n, steps, seed };
  }

  if (kernel === "nbody_2d_step") {
    const n = Number(p.n ?? 16), steps = Number(p.steps ?? 16);
    if (!Number.isInteger(n) || !Number.isInteger(steps) || n < 2 || n > 64 || steps < 1 || steps > 64) {
      throw new Error("Invalid nbody_2d_step args");
    }
    return { n, steps, seed };
  }

  if (kernel === "voronoi_field") {
    const w = Number(p.width ?? 32), h = Number(p.height ?? 32), sites = Number(p.sites ?? 12);
    if (!Number.isInteger(w) || !Number.isInteger(h) || !Number.isInteger(sites) || w < 1 || h < 1 || w * h > 4096 || sites < 2 || sites > 32) {
      throw new Error("Invalid voronoi_field args");
    }
    return { width: w, height: h, sites, seed };
  }

  if (kernel === "fft_1d") {
    const inverse = Number(p.inverse ?? 0) ? 1 : 0;
    const preset = Number(p.preset ?? 0);
    const n = Array.isArray(p.re) ? p.re.length : Number(p.n ?? 64);
    if (!Number.isInteger(n) || n < 8 || n > 256 || (n & (n - 1)) !== 0) {
      throw new Error("fft_1d requires power-of-2 n in 8..256");
    }
    if (Array.isArray(p.re)) {
      const re = [], im = [];
      for (let i = 0; i < n; i++) {
        if (!Number.isFinite(p.re[i])) throw new Error("Non-finite value in fft_1d re");
        re.push(Number(p.re[i]));
        im.push(Array.isArray(p.im) && Number.isFinite(p.im[i]) ? Number(p.im[i]) : 0.0);
      }
      return { custom: true, n, inverse, re, im, seed };
    }
    return { custom: false, n, inverse, preset, seed };
  }

  if (kernel === "matmul_tiled_f32") {
    const n = Number(p.n ?? 16);
    if (!Number.isInteger(n) || n < 4 || n > 32 || (n & 3) !== 0) throw new Error("matmul_tiled_f32 requires n in 4..32 divisible by 4");
    return { n, seed };
  }

  if (kernel === "gemm_i8") {
    const n = Number(p.n ?? 16);
    if (!Number.isInteger(n) || n < 4 || n > 32 || (n & 3) !== 0) throw new Error("gemm_i8 requires n in 4..32 divisible by 4");
    return { n, seed };
  }

  if (kernel === "interval_poly_f32") {
    const n = Number(p.n ?? 128), degree = Number(p.degree ?? 4);
    if (!Number.isInteger(n) || !Number.isInteger(degree) || n < 1 || n > 256 || degree < 1 || degree > 6) {
      throw new Error("interval_poly_f32 requires n in 1..256 and degree in 1..6");
    }
    if (Array.isArray(p.values)) {
      if (p.values.length < n) throw new Error("interval_poly_f32 values length < n");
      const radius = Math.abs(Number(p.radius ?? 1e-4));
      if (!Number.isFinite(radius)) throw new Error("Invalid interval radius");
      const vals = p.values.slice(0, n).map(Number);
      if (vals.some((v) => !Number.isFinite(v))) throw new Error("Non-finite value in interval_poly_f32 values");
      return { custom: true, n, degree, radius, values: vals, seed };
    }
    return { custom: false, n, degree, seed };
  }

  if (kernel === "monte_carlo_sim") {
    const paths = Number(p.paths ?? 256);
    if (!Number.isInteger(paths) || paths < 16 || paths > 16384) throw new Error("Invalid paths in 16..16384");
    return { paths, seed };
  }

  throw new Error(`Unsupported kernel: ${kernel}`);
}

/** METRON II Step 2: Deterministic op & memory accounting from normalized params. */
export function estimateKernelResourcesV5(kernel, normParams, iterations = 1) {
  const iters = Math.max(1, Number(iterations) || 1);
  const np = normParams || {};
  let unitOps = 256;
  let workingSetBytes = 1024;

  if (kernel === "vec_fma_like_f32") {
    const n = np.n;
    unitOps = n * 2;
    workingSetBytes = n * 16;
  } else if (kernel === "dot_i16_s") {
    unitOps = np.n * 2;
    workingSetBytes = np.n * 4 + 4;
  } else if (kernel === "fnv1a_hash32") {
    const bl = np.byte_len;
    unitOps = Math.max(16, bl * 3);
    workingSetBytes = Math.max(64, bl + 4);
  } else if (kernel === "sha256_bytes") {
    const bl = np.byte_len;
    const blocks = Math.max(1, Math.ceil((bl + 9) / 64));
    unitOps = blocks * 64 * 14;
    workingSetBytes = Math.max(64, bl + 32 + 256);
  } else if (kernel === "mandelbrot_tile" || kernel === "julia_tile") {
    unitOps = np.width * np.height * np.max_iter;
    workingSetBytes = np.width * np.height * 4;
  } else if (kernel === "quat_julia_tile") {
    unitOps = np.width * np.height * np.max_iter * 4;
    workingSetBytes = np.width * np.height * 4;
  } else if (kernel === "hamiltonian_step" || kernel === "wave_1d_step") {
    unitOps = np.n * np.steps * 6;
    workingSetBytes = np.n * 16;
  } else if (kernel === "nbody_2d_step") {
    unitOps = np.n * np.n * np.steps * 8;
    workingSetBytes = np.n * 24;
  } else if (kernel === "voronoi_field") {
    unitOps = np.width * np.height * np.sites * 3;
    workingSetBytes = np.width * np.height * 4 + np.sites * 8;
  } else if (kernel === "anima_micro_step") {
    unitOps = 12 * np.steps;
    workingSetBytes = 64;
  } else if (kernel === "fft_1d") {
    const log2n = Math.max(1, Math.ceil(Math.log2(Math.max(2, np.n))));
    unitOps = np.n * log2n * 10;
    workingSetBytes = np.n * 16;
  } else if (kernel === "matmul_tiled_f32") {
    unitOps = np.n * np.n * np.n * 2;
    workingSetBytes = np.n * np.n * 12;
  } else if (kernel === "gemm_i8") {
    unitOps = np.n * np.n * np.n * 2;
    workingSetBytes = np.n * np.n * 6;
  } else if (kernel === "interval_poly_f32") {
    unitOps = np.n * np.degree * 10;
    workingSetBytes = np.n * 16 + 64;
  } else if (kernel === "monte_carlo_sim") {
    unitOps = np.paths * 12;
    workingSetBytes = 64;
  }

  return {
    unit_ops: Math.max(1, Math.floor(unitOps)),
    total_ops: Math.max(1, Math.floor(unitOps * iters)),
    working_set_bytes: Math.max(64, Math.floor(workingSetBytes)),
    wasm_linear_memory_bytes: WASM_LINEAR_MEMORY_BYTES,
    host_overhead_bytes: HOST_OVERHEAD_BYTES,
  };
}
