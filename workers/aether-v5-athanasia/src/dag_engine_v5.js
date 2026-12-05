// ZKAEDI AETHER v5.0 — PANTODYNAMIS DAG Engine with METRON II Post-Binding Budgets & CHRONOS III Replay

import { getGenomeV5, normalizeKernelParams, estimateKernelResourcesV5, WASM_LINEAR_MEMORY_BYTES, HOST_OVERHEAD_BYTES } from "./genomes_v5.js";
import {
  canonicalJson,
  bytesToHex,
  hexToBytes,
  sha256HexBytes,
  sha256HexString,
  signReceiptV5,
  verifyReceiptV5,
  buildMerkleTree,
  verifyMerkleProof,
  checkResourceBudgetV5,
  enforceAuthRateAndBudgetV5,
  computeCacheKeyV5,
  mnemosyneLookupV5,
  mnemosyneStoreV5,
  recordExecutionTelemetryV5,
} from "./aegis_v5.js";
import { instantiateWasmZeroImport, executeNormalizedAlgorithmV5 } from "./kernel_runner_v5.js";

export const DAG_TEMPLATES_V5 = {
  "wave-to-fft-spectral": {
    template_id: "wave-to-fft-spectral",
    description: "1D FDTD Wave Simulation -> Radix-2 FFT Spectral Analyzer -> FIPS 180-4 SHA-256 Attestation",
    fusion_policy: "verified_only",
    budget: { max_ops: 500000, max_working_set_bytes: 65536, max_wasm_linear_memory_bytes: 262144, max_stages: 6 },
    stages: [
      { id: "wave", kernel: "wave_1d_step", mode: "auto", params: { n: 64, steps: 24, seed: 1337 } },
      { id: "spectrum", kernel: "fft_1d", mode: "auto", depends_on: ["wave"], input_from: { stage: "wave", field: "floats_to_re" }, params: { n: 64, inverse: 0 } },
      { id: "attest", kernel: "sha256_bytes", mode: "auto", depends_on: ["spectrum"], input_from: { stage: "spectrum", field: "out_bytes_hex" }, params: {} },
    ],
  },
  "fma-to-hash-attest": {
    template_id: "fma-to-hash-attest",
    description: "Vector FMA -> FNV-1a Hash -> SHA-256 Root Digest",
    fusion_policy: "verified_only",
    budget: { max_ops: 500000, max_working_set_bytes: 65536, max_wasm_linear_memory_bytes: 262144, max_stages: 6 },
    stages: [
      { id: "fma", kernel: "vec_fma_like_f32", mode: "auto", params: { n: 256, seed: 1337 } },
      { id: "fnv", kernel: "fnv1a_hash32", mode: "auto", depends_on: ["fma"], input_from: { stage: "fma", field: "out_bytes_hex" }, params: {} },
      { id: "sha", kernel: "sha256_bytes", mode: "auto", depends_on: ["fma", "fnv"], input_from: { stage: "fma", field: "out_bytes_hex" }, params: {} },
    ],
  },
  "fractal-to-interval-audit": {
    template_id: "fractal-to-interval-audit",
    description: "Mandelbrot Tile + Tiled MatMul -> Interval Polynomial Enclosure -> SHA-256 Attestation",
    fusion_policy: "verified_only",
    budget: { max_ops: 2000000, max_working_set_bytes: 65536, max_wasm_linear_memory_bytes: 262144, max_stages: 6 },
    stages: [
      { id: "mandel", kernel: "mandelbrot_tile", mode: "auto", params: { width: 32, height: 32, max_iter: 48, seed: 1337 } },
      { id: "matmul", kernel: "matmul_tiled_f32", mode: "auto", params: { n: 16, seed: 1337 } },
      { id: "interval", kernel: "interval_poly_f32", mode: "auto", depends_on: ["matmul"], input_from: { stage: "matmul", field: "floats_to_interval" }, params: { n: 64, degree: 4 } },
      { id: "seal", kernel: "sha256_bytes", mode: "auto", depends_on: ["mandel", "interval"], input_from: { stage: "interval", field: "out_bytes_hex" }, params: {} },
    ],
  },
};

export function parseAndSortDagV5(spec) {
  if (!spec || typeof spec !== "object" || Array.isArray(spec)) {
    return { ok: false, status: 400, error: "DAG specification object required" };
  }
  const stages = spec.stages;
  if (!Array.isArray(stages) || stages.length === 0 || stages.length > 12) {
    return { ok: false, status: 400, error: "stages must be a non-empty array of 1..12 stages" };
  }

  const maxStages = spec.budget?.max_stages !== undefined ? Number(spec.budget.max_stages) : 12;
  if (!Number.isInteger(maxStages) || maxStages < 1) return { ok: false, status: 400, error: "Invalid budget.max_stages" };
  if (stages.length > maxStages) return { ok: false, status: 422, error: `Stage count ${stages.length} > budget.max_stages ${maxStages}` };

  const byId = new Map();
  for (const st of stages) {
    if (!st || typeof st !== "object" || typeof st.id !== "string" || !/^[a-zA-Z0-9_-]{1,32}$/.test(st.id)) {
      return { ok: false, status: 400, error: "Every stage needs valid id (1..32 alphanumeric/_/- chars)" };
    }
    if (byId.has(st.id)) return { ok: false, status: 400, error: `Duplicate stage id: ${st.id}` };
    const g = getGenomeV5(st.kernel || st.algorithm);
    if (!g || g.status !== "promoted") {
      return { ok: false, status: 400, error: `Unknown or unpromoted kernel on stage ${st.id}: ${st.kernel || st.algorithm}` };
    }
    byId.set(st.id, { ...st, resolvedKernel: g.kernel });
  }

  const inDegree = new Map();
  const adj = new Map();
  for (const id of byId.keys()) {
    inDegree.set(id, 0);
    adj.set(id, []);
  }
  for (const [id, st] of byId.entries()) {
    const deps = Array.isArray(st.depends_on) ? [...st.depends_on] : [];
    if (st.input_from?.stage && !deps.includes(st.input_from.stage)) deps.push(st.input_from.stage);
    st.resolvedDeps = deps;
    for (const d of deps) {
      if (!byId.has(d)) return { ok: false, status: 400, error: `Stage ${id} depends_on unknown stage '${d}'` };
      if (d === id) return { ok: false, status: 400, error: `Self-cycle detected on stage '${id}'` };
      adj.get(d).push(id);
      inDegree.set(id, inDegree.get(id) + 1);
    }
  }

  const queue = [];
  for (const [id, deg] of inDegree.entries()) if (deg === 0) queue.push(id);
  const order = [];
  while (queue.length > 0) {
    queue.sort();
    const cur = queue.shift();
    order.push(byId.get(cur));
    for (const nxt of adj.get(cur)) {
      const nd = inDegree.get(nxt) - 1;
      inDegree.set(nxt, nd);
      if (nd === 0) queue.push(nxt);
    }
  }
  if (order.length !== stages.length) {
    return { ok: false, status: 400, error: "Cycle detected in DAG stages (Kahn topological sort failed)" };
  }

  let preTotalOps = 0, prePeakWork = 0;
  for (const st of order) {
    try {
      const np = normalizeKernelParams(st.resolvedKernel, st.params || {});
      const est = estimateKernelResourcesV5(st.resolvedKernel, np, 1);
      st.preEstimated = est;
      preTotalOps += est.total_ops;
      if (est.working_set_bytes > prePeakWork) prePeakWork = est.working_set_bytes;
    } catch (e) {
      return { ok: false, status: 400, error: `Stage ${st.id} invalid params: ${e.message}` };
    }
  }

  const fusionPolicy = spec.fusion_policy || "verified_only";
  if (!["none", "verified_only"].includes(fusionPolicy)) {
    return { ok: false, status: 400, error: "fusion_policy must be 'none' or 'verified_only'" };
  }

  return {
    ok: true,
    order,
    pre_total_ops: preTotalOps,
    pre_peak_working_set_bytes: prePeakWork,
    wasm_linear_memory_bytes: WASM_LINEAR_MEMORY_BYTES,
    host_overhead_bytes: HOST_OVERHEAD_BYTES,
    fusion_policy: fusionPolicy,
  };
}

function bindStageParamsV5(stage, completedOutputs) {
  const baseParams = { ...(stage.params || {}) };
  if (!stage.input_from) return baseParams;
  const src = completedOutputs.get(stage.input_from.stage);
  if (!src) throw new Error(`Missing upstream output for stage ${stage.input_from.stage}`);

  const field = stage.input_from.field || "out_bytes_hex";
  if (field === "out_bytes_hex") {
    baseParams.bytes_hex = bytesToHex(src.outBytes).slice(0, 8192);
  } else if (field === "output_sha256") {
    baseParams.text = src.outputSha256;
  } else if (field === "floats_to_re") {
    const floats = src.pipeFloats || [];
    const n = baseParams.n || Math.min(256, floats.length);
    const pow2 = [8, 16, 32, 64, 128, 256].find((v) => v <= n) || 8;
    baseParams.n = pow2;
    baseParams.re = floats.slice(0, pow2);
  } else if (field === "floats_to_interval") {
    const floats = src.pipeFloats || [];
    const n = Math.min(baseParams.n || floats.length, floats.length);
    baseParams.n = n;
    baseParams.values = floats.slice(0, n);
  } else {
    throw new Error(`Unsupported input_from field '${field}'`);
  }
  return baseParams;
}

export async function executeDagV5({ request, env, spec, signingCtx, kairosPolicy, wasmMeta, modules }) {
  const parsed = parseAndSortDagV5(spec);
  if (!parsed.ok) return { ok: false, status: parsed.status, body: { error: parsed.error } };

  // Pre-flight gate BEFORE stage 1
  const preGate = await enforceAuthRateAndBudgetV5(
    request,
    env,
    {
      total_ops: parsed.pre_total_ops,
      working_set_bytes: parsed.pre_peak_working_set_bytes,
      wasm_linear_memory_bytes: WASM_LINEAR_MEMORY_BYTES,
      host_overhead_bytes: HOST_OVERHEAD_BYTES,
    },
    spec.budget || null
  );
  if (!preGate.ok) {
    return {
      ok: false,
      status: preGate.status,
      retryAfter: preGate.retry_after_sec,
      body: { error: preGate.error, failed_before_stage: 0, budget_check: preGate.budget_check || null },
    };
  }

  const useCache = spec.cache !== false;
  const completedOutputs = new Map();
  const stageReports = [];
  const stageReceipts = [];
  let prevReceiptSha = null;
  let cumulativeOps = 0;
  let executedOps = 0;
  let avoidedOps = 0;
  let peakWorkingSet = 0;

  const tGraph0 = performance.now();
  for (let sIdx = 0; sIdx < parsed.order.length; sIdx++) {
    const st = parsed.order[sIdx];
    const kernel = st.resolvedKernel;
    const reqMode = st.mode || "auto";
    const kairosChoice = kairosPolicy?.[kernel]?.recommended_mode === "simd128" ? "simd128" : "scalar";
    const chosenMode = reqMode === "auto" ? kairosChoice : reqMode;
    if (chosenMode !== "scalar" && chosenMode !== "simd128") {
      return { ok: false, status: 400, body: { error: `Invalid mode '${chosenMode}' on stage ${st.id}` } };
    }

    // METRON II CRITICAL FIX: Bind stage params, re-normalize, and re-check CUMULATIVE budget BEFORE executing WASM!
    let boundParams, normParams, stageEst;
    try {
      boundParams = bindStageParamsV5(st, completedOutputs);
      normParams = normalizeKernelParams(kernel, boundParams);
      stageEst = estimateKernelResourcesV5(kernel, normParams, 1);
    } catch (e) {
      return { ok: false, status: 400, body: { error: `Stage ${st.id} binding/param error: ${e.message}` } };
    }

    const projectedCumulativeOps = cumulativeOps + stageEst.total_ops;
    const projectedPeakWork = Math.max(peakWorkingSet, stageEst.working_set_bytes);
    const postBindCheck = checkResourceBudgetV5(
      {
        total_ops: projectedCumulativeOps,
        working_set_bytes: projectedPeakWork,
        wasm_linear_memory_bytes: WASM_LINEAR_MEMORY_BYTES,
        host_overhead_bytes: HOST_OVERHEAD_BYTES,
      },
      spec.budget || null,
      env
    );
    if (!postBindCheck.ok) {
      return {
        ok: false,
        status: postBindCheck.status,
        body: {
          error: postBindCheck.error,
          failed_at_stage: st.id,
          stage_index: sIdx,
          phase: "post_binding_metron_ii_gate",
          budget_check: postBindCheck.budget_check,
        },
      };
    }

    cumulativeOps = projectedCumulativeOps;
    peakWorkingSet = projectedPeakWork;

    const wasmSha = chosenMode === "simd128"
      ? (wasmMeta.wasm_simd128_sha256 || wasmMeta.simd128_sha256)
      : (wasmMeta.wasm_scalar_sha256 || wasmMeta.scalar_sha256);
    const inputSha256 = await sha256HexString(canonicalJson({ kernel, mode: chosenMode, params: normParams }));
    const cacheKey = await computeCacheKeyV5({
      kernel,
      mode: chosenMode,
      params: normParams,
      wasm_module_sha256: wasmSha,
      deployment_manifest_sha256: wasmMeta.deployment_manifest_sha256,
    });

    const cached = useCache ? mnemosyneLookupV5(cacheKey) : null;
    let execMs = 0, outBytes, outputSha256, result, pipeFloats;

    if (cached) {
      outBytes = hexToBytes(cached.out_hex);
      outputSha256 = cached.output_sha256;
      result = cached.result;
      pipeFloats = cached.pipeFloats || null;
      avoidedOps += stageEst.total_ops;
    } else {
      const t0 = performance.now();
      const mod = chosenMode === "simd128" ? modules.simd : modules.scalar;
      const inst = await instantiateWasmZeroImport(mod);
      const execRes = await executeNormalizedAlgorithmV5(inst.exports, kernel, normParams);
      execMs = performance.now() - t0;
      outBytes = execRes.outBytes;
      outputSha256 = await sha256HexBytes(outBytes);
      result = execRes.result;
      pipeFloats = execRes.pipeFloats || null;
      executedOps += stageEst.total_ops;

      if (useCache) {
        mnemosyneStoreV5(cacheKey, {
          out_hex: bytesToHex(outBytes),
          output_sha256: outputSha256,
          result,
          pipeFloats,
          ops: stageEst.total_ops,
        });
      }
    }

    const receipt = await signReceiptV5(signingCtx, {
      receipt_type: "dag_stage",
      stage_id: st.id,
      kernel,
      execution_mode: chosenMode,
      kairos_recommended: kairosChoice,
      cache_status: cached ? "HIT" : "MISS",
      cache_key: cacheKey,
      depends_on: st.resolvedDeps,
      compiler_version: wasmMeta.compiler_version,
      compiler_commit: wasmMeta.compiler_commit,
      wasm_module_sha256: wasmSha,
      deployment_manifest_sha256: wasmMeta.deployment_manifest_sha256,
      outer_deployment_manifest_sha256: wasmMeta.outer_deployment_manifest_sha256,
      predecessor_manifest_sha256: wasmMeta.predecessor_manifest_sha256,
      predecessor_receipt_sha256: prevReceiptSha,
      input_sha256: inputSha256,
      output_sha256: outputSha256,
      op_count: stageEst.total_ops,
      working_set_bytes: stageEst.working_set_bytes,
      wasm_linear_memory_bytes: WASM_LINEAR_MEMORY_BYTES,
      exec_ms: Number(execMs.toFixed(4)),
    });

    prevReceiptSha = receipt.receipt_sha256;
    completedOutputs.set(st.id, { outBytes, outputSha256, result, pipeFloats });
    stageReceipts.push(receipt);
    stageReports.push({
      id: st.id,
      kernel,
      mode: chosenMode,
      cache_status: cached ? "HIT" : "MISS",
      depends_on: st.resolvedDeps,
      op_count: stageEst.total_ops,
      working_set_bytes: stageEst.working_set_bytes,
      wasm_linear_memory_bytes: WASM_LINEAR_MEMORY_BYTES,
      exec_ms: Number(execMs.toFixed(4)),
      input_sha256: inputSha256,
      output_sha256: outputSha256,
      receipt_sha256: receipt.receipt_sha256,
      result,
    });
  }

  const totalGraphMs = performance.now() - tGraph0;
  const merkle = await buildMerkleTree(stageReceipts.map((r) => r.receipt_sha256));
  const finalStage = stageReports[stageReports.length - 1];

  const rootReceipt = await signReceiptV5(signingCtx, {
    receipt_type: "dag_root",
    stage_count: stageReceipts.length,
    topological_order: parsed.order.map((s) => s.id),
    merkle_root: merkle.merkle_root,
    merkle_leaf_hashes: merkle.leaf_hashes,
    fusion_policy: parsed.fusion_policy,
    fusion_mode: "isolated_verified",
    compiler_version: wasmMeta.compiler_version,
    compiler_commit: wasmMeta.compiler_commit,
    deployment_manifest_sha256: wasmMeta.deployment_manifest_sha256,
    outer_deployment_manifest_sha256: wasmMeta.outer_deployment_manifest_sha256,
    predecessor_manifest_sha256: wasmMeta.predecessor_manifest_sha256,
    final_stage_id: finalStage.id,
    final_output_sha256: finalStage.output_sha256,
    total_post_bind_ops: cumulativeOps,
    executed_ops: executedOps,
    avoided_ops: avoidedOps,
    peak_working_set_bytes: peakWorkingSet,
    wasm_linear_memory_bytes: WASM_LINEAR_MEMORY_BYTES,
    wall_ms: Number(totalGraphMs.toFixed(4)),
  });

  recordExecutionTelemetryV5({ isDag: true });

  return {
    ok: true,
    status: 200,
    body: {
      version: "5.0.0",
      status: "VERIFIED_DAG_EXECUTION",
      spec,
      topological_order: parsed.order.map((s) => s.id),
      fusion_policy: parsed.fusion_policy,
      fusion_mode: "isolated_verified",
      budget: preGate.budget,
      resource_accounting: {
        total_post_bind_ops: cumulativeOps,
        executed_ops: executedOps,
        avoided_ops: avoidedOps,
        peak_working_set_bytes: peakWorkingSet,
        wasm_linear_memory_bytes: WASM_LINEAR_MEMORY_BYTES,
        host_overhead_bytes: HOST_OVERHEAD_BYTES,
        wall_ms: Number(totalGraphMs.toFixed(4)),
      },
      stages: stageReports,
      merkle: { root: merkle.merkle_root, leaf_hashes: merkle.leaf_hashes, proofs: merkle.proofs },
      stage_receipts: stageReceipts,
      root_receipt: rootReceipt,
    },
  };
}

export async function verifyDagBundleV5(bundle, trustRoot, expectedBindings = {}) {
  const errors = [];
  if (!bundle || typeof bundle !== "object") return { valid: false, errors: ["DAG bundle required"] };
  const { root_receipt, stage_receipts, merkle } = bundle;
  const rootCheck = await verifyReceiptV5(root_receipt, trustRoot, expectedBindings);
  if (!rootCheck.valid) errors.push(...rootCheck.errors.map((e) => `root_receipt: ${e}`));
  if (!Array.isArray(stage_receipts) || stage_receipts.length === 0) {
    errors.push("stage_receipts non-empty array required");
    return { valid: false, errors };
  }

  let prevSha = null;
  const verifiedStages = [];
  for (let i = 0; i < stage_receipts.length; i++) {
    const sr = stage_receipts[i];
    const check = await verifyReceiptV5(sr, trustRoot, expectedBindings);
    if (!check.valid) errors.push(...check.errors.map((e) => `stage[${i}] (${sr?.stage_id}): ${e}`));
    if ((sr.predecessor_receipt_sha256 || null) !== prevSha) {
      errors.push(`stage[${i}] (${sr?.stage_id}): predecessor chain mismatch`);
    }
    prevSha = check.computed_receipt_sha256;
    const proof = merkle?.proofs?.[i];
    const proofOk = proof ? await verifyMerkleProof(proof, root_receipt?.merkle_root) : false;
    if (!proofOk || proof?.receipt_sha256 !== check.computed_receipt_sha256) {
      errors.push(`stage[${i}] (${sr?.stage_id}): Merkle proof invalid`);
    }
    verifiedStages.push({ stage_id: sr.stage_id, valid: check.valid && proofOk, receipt_sha256: check.computed_receipt_sha256 });
  }

  const expectedTree = await buildMerkleTree(stage_receipts.map((s) => s.receipt_sha256));
  if (expectedTree.merkle_root !== root_receipt?.merkle_root) errors.push("Recomputed Merkle root mismatch");

  return { valid: errors.length === 0, root_receipt_valid: rootCheck.valid, merkle_root: root_receipt?.merkle_root, stage_count: stage_receipts.length, stages: verifiedStages, errors };
}
