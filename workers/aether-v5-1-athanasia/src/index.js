// ZKAEDI AETHER v5.0 ("ATHANASIA OMEGA") — Verifiable Scientific Compute Worker
import scalarWasmModule from "./wasm/aether_v5_scalar.wasm";
import simdWasmModule from "./wasm/aether_v5_simd128.wasm";
import { ATHANASIA_HTML } from "./athanasia_html.js";
import { SCALAR_GZ_B64, SIMD_GZ_B64, BUILD_PROVENANCE, WASM_META, KAIROS_POLICY } from "./wasm_assets.js";
import {
  GENOMES_V5,
  getGenomeV5,
  listGenomesV5,
  normalizeKernelParams,
  estimateKernelResourcesV5,
  WASM_LINEAR_MEMORY_BYTES,
  HOST_OVERHEAD_BYTES,
} from "./genomes_v5.js";
import {
  canonicalJson,
  bytesToHex,
  sha256HexBytes,
  sha256HexString,
  getSigningContextV5,
  getTrustRootPayloadV5,
  getRevocationsPayloadV5,
  signReceiptV5,
  verifyReceiptV5,
  enforceAuthRateAndBudgetV5,
  computeCacheKeyV5,
  mnemosyneLookupV5,
  mnemosyneStoreV5,
  recordExecutionTelemetryV5,
  getTelemetrySnapshotV5,
} from "./aegis_v5.js";
import {
  VALID_KERNELS_V5,
  instantiateWasmZeroImport,
  runBenchKernelV5,
  runQualifySuiteV5,
  executeNormalizedAlgorithmV5,
  percentileSorted,
} from "./kernel_runner_v5.js";
import { DAG_TEMPLATES_V5, executeDagV5, verifyDagBundleV5 } from "./dag_engine_v5.js";

const SECURITY_HEADERS = {
  "access-control-allow-origin": "*",
  "access-control-allow-methods": "GET, POST, OPTIONS",
  "access-control-allow-headers": "content-type, x-aether-key, authorization, x-aether-rate-bucket-limit",
  "x-content-type-options": "nosniff",
  "x-frame-options": "DENY",
  "referrer-policy": "no-referrer",
};

let _cachedScalarRaw = null;
let _cachedSimdRaw = null;

async function gunzipB64(b64) {
  if (!b64) return new Uint8Array(0);
  const bin = atob(b64);
  const gz = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) gz[i] = bin.charCodeAt(i);
  return new Uint8Array(await new Response(new Blob([gz]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
}

function jsonResponse(payload, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { ...SECURITY_HEADERS, "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...extraHeaders },
  });
}

async function parseJsonBody(request) {
  let body;
  try { body = await request.json(); } catch { return { error: jsonResponse({ error: "Invalid JSON body" }, 400) }; }
  if (!body || typeof body !== "object" || Array.isArray(body)) return { error: jsonResponse({ error: "JSON object required" }, 400) };
  return { body };
}

function buildDeploymentMetaV5(env) {
  return {
    version: env.AETHER_VERSION || "5.1.0",
    codename: env.AETHER_CODENAME || "ATHANASIA-II",
    compiler_version: env.AETHER_COMPILER_VERSION || BUILD_PROVENANCE.compiler,
    compiler_commit: env.AETHER_COMPILER_COMMIT || BUILD_PROVENANCE.compiler_commit,
    deployment_manifest_sha256: BUILD_PROVENANCE.deployment_manifest_sha256,
    outer_deployment_manifest_sha256: BUILD_PROVENANCE.outer_deployment_manifest_sha256,
    v3_predecessor_manifest_sha256: env.AETHER_V3_PREDECESSOR_MANIFEST_SHA256 || BUILD_PROVENANCE.v3_predecessor_manifest_sha256,
    predecessor_manifest_sha256: env.AETHER_PREDECESSOR_MANIFEST_SHA256 || BUILD_PROVENANCE.predecessor_manifest_sha256,
    v501_predecessor_manifest_sha256: env.AETHER_V501_PREDECESSOR_MANIFEST_SHA256 || BUILD_PROVENANCE.v501_predecessor_manifest_sha256 || "",
    wasm_scalar_sha256: BUILD_PROVENANCE.wasm_scalar_sha256,
    wasm_simd128_sha256: BUILD_PROVENANCE.wasm_simd128_sha256,
  };
}

async function handleProgrammableExecuteV5(request, env, signingCtx, kernelOrAlg, rawParams, opts = {}) {
  const genome = getGenomeV5(kernelOrAlg);
  if (!genome || genome.status !== "promoted") {
    return jsonResponse({ error: `Unknown or unpromoted kernel: ${kernelOrAlg}` }, 400);
  }
  const kernel = genome.kernel;
  let normParams;
  try {
    normParams = normalizeKernelParams(kernel, rawParams || {});
  } catch (e) {
    return jsonResponse({ error: e.message || "Invalid kernel parameters" }, 400);
  }

  const est = estimateKernelResourcesV5(kernel, normParams, 1);
  const gate = await enforceAuthRateAndBudgetV5(request, env, est, opts.budget || null);
  if (!gate.ok) {
    const hdrs = gate.retry_after_sec ? { "retry-after": String(gate.retry_after_sec) } : {};
    return jsonResponse({ error: gate.error, budget_check: gate.budget_check || null }, gate.status, hdrs);
  }

  const meta = buildDeploymentMetaV5(env);
  const reqMode = opts.mode || "auto";
  const kairosChoice = KAIROS_POLICY?.[kernel]?.recommended_mode === "simd128" ? "simd128" : "scalar";
  const chosenMode = reqMode === "auto" ? kairosChoice : reqMode;
  if (chosenMode !== "scalar" && chosenMode !== "simd128") {
    return jsonResponse({ error: `Invalid mode '${chosenMode}'` }, 400);
  }

  const mod = chosenMode === "simd128" ? simdWasmModule : scalarWasmModule;
  const wasmSha = chosenMode === "simd128" ? meta.wasm_simd128_sha256 : meta.wasm_scalar_sha256;
  const useCache = opts.cache !== false;

  const inputSha256 = await sha256HexString(canonicalJson({ kernel, mode: chosenMode, params: normParams }));
  const cacheKey = await computeCacheKeyV5({
    kernel,
    mode: chosenMode,
    params: normParams,
    wasm_module_sha256: wasmSha,
    deployment_manifest_sha256: meta.deployment_manifest_sha256,
  });

  const cached = useCache ? mnemosyneLookupV5(cacheKey) : null;
  let result, outputSha256, execMs, cacheStatus;

  if (cached) {
    result = cached.result;
    outputSha256 = cached.output_sha256;
    execMs = 0;
    cacheStatus = "HIT";
  } else {
    const t0 = performance.now();
    const inst = await instantiateWasmZeroImport(mod);
    const execRes = await executeNormalizedAlgorithmV5(inst.exports, kernel, normParams);
    execMs = performance.now() - t0;
    result = execRes.result;
    outputSha256 = await sha256HexBytes(execRes.outBytes);
    cacheStatus = "MISS";
    if (useCache) {
      mnemosyneStoreV5(cacheKey, { out_hex: bytesToHex(execRes.outBytes), output_sha256: outputSha256, result, ops: est.total_ops, pipeFloats: execRes.pipeFloats || null });
    }
  }

  recordExecutionTelemetryV5({ isDag: false });
  const cf = request.cf || {};
  const receipt = await signReceiptV5(signingCtx, {
    receipt_type: "single",
    kernel,
    genome_id: genome.id,
    execution_mode: chosenMode,
    kairos_recommended: kairosChoice,
    cache_status: cacheStatus,
    cache_key: cacheKey,
    cf_colo: cf.colo || "local-workerd",
    compiler_version: meta.compiler_version,
    compiler_commit: meta.compiler_commit,
    wasm_module_sha256: wasmSha,
    deployment_manifest_sha256: meta.deployment_manifest_sha256,
    outer_deployment_manifest_sha256: meta.outer_deployment_manifest_sha256,
    predecessor_manifest_sha256: meta.predecessor_manifest_sha256,
    input_sha256: inputSha256,
    output_sha256: outputSha256,
    op_count: est.total_ops,
    working_set_bytes: est.working_set_bytes,
    wasm_linear_memory_bytes: WASM_LINEAR_MEMORY_BYTES,
    host_overhead_bytes: HOST_OVERHEAD_BYTES,
    exec_ms: Number(execMs.toFixed(4)),
    auth_principal: gate.auth,
  });

  return jsonResponse({
    version: "5.0.0",
    kernel,
    genome_id: genome.id,
    mode: chosenMode,
    kairos_recommended: kairosChoice,
    cache_status: cacheStatus,
    exec_ms: Number(execMs.toFixed(4)),
    resource_accounting: {
      op_count: est.total_ops,
      working_set_bytes: est.working_set_bytes,
      wasm_linear_memory_bytes: WASM_LINEAR_MEMORY_BYTES,
      host_overhead_bytes: HOST_OVERHEAD_BYTES,
    },
    output_sha256: outputSha256,
    result,
    receipt,
    telemetry: getTelemetrySnapshotV5(),
  });
}

const DOMAIN_ROUTES = {
  "/v1/signal/fft": "fft_1d",
  "/v1/linalg/matmul": "matmul_tiled_f32",
  "/v1/ml/gemm-i8": "gemm_i8",
  "/v1/verify/interval": "interval_poly_f32",
  "/v1/fractal/tesseract": "quat_julia_tile",
  "/v1/stats/montecarlo": "monte_carlo_sim",
  "/v1/vec/fma": "vec_fma_like_f32",
  "/v1/fractal/mandelbrot": "mandelbrot_tile",
  "/v1/fractal/julia": "julia_tile",
  "/v1/physics/hamiltonian": "hamiltonian_step",
  "/v1/physics/wave1d": "wave_1d_step",
  "/v1/physics/nbody2d": "nbody_2d_step",
  "/v1/geometry/voronoi": "voronoi_field",
};

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: SECURITY_HEADERS });

    const url = new URL(request.url);
    const path = url.pathname;
    const cf = request.cf || {};
    const meta = buildDeploymentMetaV5(env);

    if (request.method === "GET" && path === "/favicon.ico") {
      return new Response(null, { status: 204, headers: SECURITY_HEADERS });
    }

    let signingCtx;
    try { signingCtx = await getSigningContextV5(env); }
    catch (e) { return jsonResponse({ error: `Signing context error: ${e.message}` }, 500); }

    if (request.method === "GET" && path === "/") {
      const trustRoot = await getTrustRootPayloadV5(env, meta);
      const html = ATHANASIA_HTML.replace("__AETHER_V5_BOOT_META__", JSON.stringify({ meta, trust_root: trustRoot, kairos: KAIROS_POLICY, templates: DAG_TEMPLATES_V5, genomes: GENOMES_V5 }));
      return new Response(html, {
        status: 200,
        headers: {
          ...SECURITY_HEADERS,
          "content-type": "text/html; charset=utf-8",
          "content-security-policy": "default-src 'self'; script-src 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
        },
      });
    }

    if (request.method === "GET" && (path === "/health" || path === "/v1/health")) {
      return jsonResponse({
        ok: true,
        service: "zkaedi-aether-v5-1-athanasia",
        version: meta.version,
        codename: meta.codename,
        promoted_genomes: GENOMES_V5.length,
        cf_colo: cf.colo || "local-workerd",
        country: cf.country || "LOCAL",
        key_id: signingCtx.keyId,
        trust_mode: signingCtx.trustMode,
        trust_root_version: signingCtx.ring.trust_root_version,
        crl_version: signingCtx.ring.crl_version,
        delegated_key_role: "delegated_edge_compute",
        build_fingerprints: {
          compiler_version: meta.compiler_version,
          compiler_commit: meta.compiler_commit,
          deployment_manifest_sha256: meta.deployment_manifest_sha256,
          outer_deployment_manifest_sha256: meta.outer_deployment_manifest_sha256,
          predecessor_manifest_sha256: meta.predecessor_manifest_sha256,
          v3_predecessor_manifest_sha256: meta.v3_predecessor_manifest_sha256,
          v501_predecessor_manifest_sha256: meta.v501_predecessor_manifest_sha256,
          wasm_scalar_sha256: meta.wasm_scalar_sha256,
          wasm_simd128_sha256: meta.wasm_simd128_sha256,
        },
        provenance: BUILD_PROVENANCE,
        wasm_meta: WASM_META,
        telemetry: getTelemetrySnapshotV5(),
      });
    }

    if (request.method === "GET" && path === "/v1/capabilities") {
      return jsonResponse({
        ok: true,
        service: "zkaedi-aether-v5-1-athanasia",
        version: meta.version,
        codename: meta.codename,
        promoted_kernels_count: GENOMES_V5.length,
        promoted_kernels: GENOMES_V5.map((g) => g.kernel),
        execution_modes: ["auto", "scalar", "simd128"],
        trust_scheme: "SPHRAGIS-III-DELEGATED-ES256+KLEIDOKRATOR-2OF3-HYBRID",
        resource_governance: "METRON-III-POST-BINDING",
        replay_engine: "CHRONOS-III",
        wasm_linear_memory_bytes: WASM_LINEAR_MEMORY_BYTES,
        memory_pages: WASM_META.memory_pages,
        external_imports: WASM_META.external_imports,
        genealogy: {
          v3_manifest_sha256: meta.v3_predecessor_manifest_sha256,
          v4_manifest_sha256: meta.predecessor_manifest_sha256,
          v501_manifest_sha256: meta.v501_predecessor_manifest_sha256,
          v5_inner_manifest_sha256: meta.deployment_manifest_sha256,
          v5_outer_manifest_sha256: meta.outer_deployment_manifest_sha256,
        },
        build_fingerprints: {
          compiler_version: meta.compiler_version,
          compiler_commit: meta.compiler_commit,
          wasm_scalar_sha256: meta.wasm_scalar_sha256,
          wasm_simd128_sha256: meta.wasm_simd128_sha256,
          wasm_scalar_bytes: WASM_META.scalar_bytes,
          wasm_simd128_bytes: WASM_META.simd128_bytes,
        },
        dag_templates: Object.keys(DAG_TEMPLATES_V5),
        routes: [
          "GET /",
          "GET /health",
          "GET /v1/health",
          "GET /v1/capabilities",
          "GET /openapi.json",
          "GET /v1/trust-root",
          "GET /v1/revocations",
          "GET /v1/keys",
          "GET /v1/telemetry",
          "GET /v1/genomes",
          "GET /v1/genomes/{id}",
          "GET /v1/dag/templates",
          "GET /qualify",
          "POST /compute",
          "POST /v1/execute",
          "POST /v1/hash",
          "POST /v1/dag",
          "POST /v1/dag/replay",
          "POST /v1/dag/verify",
          "POST /v1/receipts/verify",
          ...Object.keys(DOMAIN_ROUTES).map((r) => `POST ${r}`),
        ],
      });
    }

    if (request.method === "GET" && path === "/openapi.json") {
      return jsonResponse({
        openapi: "3.1.0",
        info: {
          title: "ZKAEDI AETHER v5.1.0 (ATHANASIA II) API",
          version: "5.1.0",
          description: "Sovereign verifiable WASM32 + SIMD128 scientific compute API governed by KLEIDOKRATOR, SPHRAGIS III, CHRONOS III, DIADOCHOS II, METRON III, and AIONOKRATOR ML-DSA-65.",
        },
        paths: {
          "/health": { get: { summary: "Service health & build fingerprints", responses: { "200": { description: "Healthy" } } } },
          "/v1/health": { get: { summary: "Versioned health & build fingerprints", responses: { "200": { description: "Healthy" } } } },
          "/v1/capabilities": { get: { summary: "Machine-readable capabilities, kernels & provenance", responses: { "200": { description: "Capabilities JSON" } } } },
          "/openapi.json": { get: { summary: "OpenAPI 3.1.0 specification", responses: { "200": { description: "OpenAPI document" } } } },
          "/v1/trust-root": { get: { summary: "SPHRAGIS III multi-key trust root, delegation cert & CRL", responses: { "200": { description: "Trust root" } } } },
          "/v1/revocations": { get: { summary: "CHRONOS III signed certificate revocation list", responses: { "200": { description: "CRL payload" } } } },
          "/v1/genomes": { get: { summary: "List 17 promoted compute kernels", responses: { "200": { description: "Kernel registry" } } } },
          "/v1/execute": { post: { summary: "Execute a single kernel with METRON budget & delegated ES256 receipt", responses: { "200": { description: "Verified result" }, "400": { description: "Invalid input" }, "422": { description: "Budget exceeded" }, "429": { description: "Rate limited" } } } },
          "/v1/dag": { post: { summary: "Execute multi-stage DAG with post-binding budget & Merkle receipt chain", responses: { "200": { description: "DAG bundle" }, "400": { description: "Invalid/cyclic DAG" }, "422": { description: "Post-binding budget exceeded" } } } },
          "/v1/dag/replay": { post: { summary: "CHRONOS III deterministic replay verification", responses: { "200": { description: "Exact deterministic replay match" }, "409": { description: "Replay mismatch" } } } },
          "/v1/dag/verify": { post: { summary: "Verify a DAG bundle & Merkle proofs", responses: { "200": { description: "Valid" }, "400": { description: "Invalid" } } } },
          "/v1/receipts/verify": { post: { summary: "Verify a single ES256 receipt against SPHRAGIS III keyring", responses: { "200": { description: "Valid" }, "400": { description: "Invalid" } } } },
          "/qualify": { get: { summary: "Live workerd scalar vs SIMD128 17-kernel parity suite", responses: { "200": { description: "Parity report" } } } },
        },
      });
    }

    if (request.method === "GET" && (path === "/v1/trust-root" || path === "/v1/keys")) {
      return jsonResponse(await getTrustRootPayloadV5(env, meta));
    }

    if (request.method === "GET" && path === "/v1/revocations") {
      return jsonResponse(await getRevocationsPayloadV5(env));
    }

    if (request.method === "GET" && path === "/v1/telemetry") {
      return jsonResponse({ version: "5.0.0", cf_colo: cf.colo || "local-workerd", telemetry: getTelemetrySnapshotV5(), kairos_policy: KAIROS_POLICY, provenance: meta });
    }

    if (request.method === "GET" && path === "/v1/genomes") {
      return jsonResponse(listGenomesV5(url.searchParams.get("include_deferred") === "1" || url.searchParams.get("all") === "1"));
    }

    if (request.method === "GET" && path.startsWith("/v1/genomes/")) {
      const g = getGenomeV5(decodeURIComponent(path.slice("/v1/genomes/".length)));
      return g ? jsonResponse(g) : jsonResponse({ error: "Genome not found" }, 404);
    }

    if (request.method === "GET" && path === "/v1/dag/templates") {
      return jsonResponse({ templates: DAG_TEMPLATES_V5 });
    }

    if (request.method === "GET" && path === "/wasm/aether_v5_scalar.wasm") {
      if (!_cachedScalarRaw) _cachedScalarRaw = await gunzipB64(SCALAR_GZ_B64);
      return new Response(_cachedScalarRaw, { status: 200, headers: { ...SECURITY_HEADERS, "content-type": "application/wasm", "cache-control": "public, max-age=3600" } });
    }

    if (request.method === "GET" && path === "/wasm/aether_v5_simd128.wasm") {
      if (!_cachedSimdRaw) _cachedSimdRaw = await gunzipB64(SIMD_GZ_B64);
      return new Response(_cachedSimdRaw, { status: 200, headers: { ...SECURITY_HEADERS, "content-type": "application/wasm", "cache-control": "public, max-age=3600" } });
    }

    if (request.method === "GET" && path === "/qualify") {
      const cfg = {
        seed: Number(url.searchParams.get("seed") ?? 1337),
        iterations: Math.min(200, Math.max(10, Number(url.searchParams.get("iterations") ?? 60))),
        fastIterations: Math.min(2000, Math.max(25, Number(url.searchParams.get("fast_iterations") ?? 500))),
        hamilIterations: Math.min(400, Math.max(15, Number(url.searchParams.get("hamil_iterations") ?? 125))),
        microIterations: Math.min(50000, Math.max(100, Number(url.searchParams.get("micro_iterations") ?? 10000))),
        warmup: 10,
      };
      const scalar = await runQualifySuiteV5((await instantiateWasmZeroImport(scalarWasmModule)).exports, cfg);
      const simd128 = await runQualifySuiteV5((await instantiateWasmZeroImport(simdWasmModule)).exports, cfg);
      let parityMatches = 0;
      const comparison = {};
      for (const k of VALID_KERNELS_V5) {
        const sc = scalar.kernels[k], sm = simd128.kernels[k], eq = Boolean(sc && sm && sc.sha256 === sm.sha256);
        if (eq) parityMatches += 1;
        comparison[k] = {
          sha256_match: eq,
          scalar_sha256: sc?.sha256,
          simd128_sha256: sm?.sha256,
          scalar_wall_ms: sc?.wall_ms_total,
          simd128_wall_ms: sm?.wall_ms_total,
          speedup_simd_over_scalar: sm?.wall_ms_total > 0 ? Number((sc.wall_ms_total / sm.wall_ms_total).toFixed(3)) : 1,
        };
      }
      return jsonResponse({ version: "5.0.0", cf_colo: cf.colo || "local-workerd", total_kernels: VALID_KERNELS_V5.size, parity_matches: parityMatches, all_parity_match: parityMatches === VALID_KERNELS_V5.size, scalar, simd128, comparison });
    }

    if (request.method === "POST" && path === "/compute") {
      const parsed = await parseJsonBody(request);
      if (parsed.error) return parsed.error;
      const b = parsed.body, kernel = b.kernel || "vec_fma_like_f32", mode = b.mode || "simd128";
      if (!VALID_KERNELS_V5.has(kernel)) return jsonResponse({ error: `Unknown kernel: ${kernel}` }, 400);
      if (mode !== "scalar" && mode !== "simd128") return jsonResponse({ error: `Invalid mode: ${mode}` }, 400);
      const iterations = Math.min(100000, Math.max(1, Number(b.iterations ?? 100))), warmup = Math.min(100, Math.max(0, Number(b.warmup ?? 10))), seed = Number(b.seed ?? 1337);
      let normP;
      try { normP = normalizeKernelParams(kernel, b.params || {}); } catch (e) { return jsonResponse({ error: e.message }, 400); }
      const est = estimateKernelResourcesV5(kernel, normP, iterations);
      const gate = await enforceAuthRateAndBudgetV5(request, env, est, b.budget || null);
      if (!gate.ok) return jsonResponse({ error: gate.error, budget_check: gate.budget_check || null }, gate.status, gate.retry_after_sec ? { "retry-after": String(gate.retry_after_sec) } : {});
      const inst = await instantiateWasmZeroImport(mode === "simd128" ? simdWasmModule : scalarWasmModule);
      inst.exports.aether_init_fixtures(seed | 0);
      const r = runBenchKernelV5(inst.exports, kernel, normP, iterations, warmup, seed);
      const outSha = await sha256HexBytes(r.outBytes);
      const sorted = [...r.samples].sort((x, y) => x - y);
      recordExecutionTelemetryV5({ isDag: false });
      const receipt = await signReceiptV5(signingCtx, {
        receipt_type: "batch_benchmark",
        kernel,
        execution_mode: mode,
        iterations: r.actualIters,
        compiler_version: meta.compiler_version,
        compiler_commit: meta.compiler_commit,
        wasm_module_sha256: mode === "simd128" ? meta.wasm_simd128_sha256 : meta.wasm_scalar_sha256,
        deployment_manifest_sha256: meta.deployment_manifest_sha256,
        outer_deployment_manifest_sha256: meta.outer_deployment_manifest_sha256,
        input_sha256: await sha256HexString(canonicalJson({ kernel, mode, params: normP, seed, iterations })),
        output_sha256: outSha,
        op_count: est.total_ops,
        working_set_bytes: est.working_set_bytes,
        wasm_linear_memory_bytes: WASM_LINEAR_MEMORY_BYTES,
      });
      return jsonResponse({ version: "5.0.0", kernel, mode, iterations: r.actualIters, wall_ms_total: r.wallMs, p50_ms_per_call: percentileSorted(sorted, 0.5) / r.batchIters, calls_per_sec: r.wallMs > 0 ? r.actualIters / (r.wallMs / 1000.0) : 0, scalar_val: r.scalarVal >>> 0, sha256: outSha, receipt });
    }

    if (request.method === "POST" && path === "/v1/execute") {
      const parsed = await parseJsonBody(request);
      if (parsed.error) return parsed.error;
      const b = parsed.body;
      return handleProgrammableExecuteV5(request, env, signingCtx, b.kernel || b.algorithm || b.genome, b.params || b, { mode: b.mode, cache: b.cache, budget: b.budget });
    }

    if (request.method === "POST" && DOMAIN_ROUTES[path]) {
      const parsed = await parseJsonBody(request);
      if (parsed.error) return parsed.error;
      const b = parsed.body;
      return handleProgrammableExecuteV5(request, env, signingCtx, DOMAIN_ROUTES[path], b.params || b, { mode: b.mode, cache: b.cache, budget: b.budget });
    }

    if (request.method === "POST" && path === "/v1/hash") {
      const parsed = await parseJsonBody(request);
      if (parsed.error) return parsed.error;
      const b = parsed.body;
      return handleProgrammableExecuteV5(request, env, signingCtx, b.algorithm === "fnv1a" ? "fnv1a_hash32" : "sha256_bytes", b.params || b, { mode: b.mode, cache: b.cache, budget: b.budget });
    }

    if (request.method === "POST" && path === "/v1/dag") {
      const parsed = await parseJsonBody(request);
      if (parsed.error) return parsed.error;
      const res = await executeDagV5({ request, env, spec: parsed.body, signingCtx, kairosPolicy: KAIROS_POLICY, wasmMeta: meta, modules: { scalar: scalarWasmModule, simd: simdWasmModule } });
      return jsonResponse(res.body, res.status, res.retryAfter ? { "retry-after": String(res.retryAfter) } : {});
    }

    if (request.method === "POST" && path === "/v1/dag/replay") {
      const parsed = await parseJsonBody(request);
      if (parsed.error) return parsed.error;
      const bundle = parsed.body;
      if (!bundle?.spec) return jsonResponse({ error: "CHRONOS III replay requires bundle.spec" }, 400);
      const replayed = await executeDagV5({ request, env, spec: { ...bundle.spec, cache: false }, signingCtx, kairosPolicy: KAIROS_POLICY, wasmMeta: meta, modules: { scalar: scalarWasmModule, simd: simdWasmModule } });
      if (!replayed.ok) return jsonResponse(replayed.body, replayed.status);
      const exactMatch =
        replayed.body.root_receipt.final_output_sha256 === bundle.root_receipt?.final_output_sha256 &&
        replayed.body.stages.every((s, idx) => s.output_sha256 === bundle.stages?.[idx]?.output_sha256);
      return jsonResponse({ version: "5.0.0", replay_match: exactMatch, original_final_output_sha256: bundle.root_receipt?.final_output_sha256, replayed_final_output_sha256: replayed.body.root_receipt.final_output_sha256, replayed_bundle: replayed.body }, exactMatch ? 200 : 409);
    }

    if (request.method === "POST" && path === "/v1/dag/verify") {
      const parsed = await parseJsonBody(request);
      if (parsed.error) return parsed.error;
      const v = await verifyDagBundleV5(parsed.body, await getTrustRootPayloadV5(env, meta), { deployment_manifest_sha256: meta.deployment_manifest_sha256, outer_deployment_manifest_sha256: meta.outer_deployment_manifest_sha256 });
      return jsonResponse(v, v.valid ? 200 : 400);
    }

    if (request.method === "POST" && path === "/v1/receipts/verify") {
      const parsed = await parseJsonBody(request);
      if (parsed.error) return parsed.error;
      const v = await verifyReceiptV5(parsed.body.receipt || parsed.body, await getTrustRootPayloadV5(env, meta), {});
      return jsonResponse(v, v.valid ? 200 : 400);
    }

    return jsonResponse({ error: `Not found: ${request.method} ${path}` }, 404);
  },
};
