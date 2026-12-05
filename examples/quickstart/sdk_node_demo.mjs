#!/usr/bin/env node
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  loadZcarBundle,
  verifyZcarManifestAndPolicy,
  executeContainedWasm,
} from "../../sdk/zcar_sdk.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "..", "..");
const anchorPath = path.join(
  repoRoot,
  "releases",
  "aether-v6.3-anexelegktos",
  "QUALIFICATION_ROOT_ANCHOR.json"
);
const anchor = JSON.parse(fs.readFileSync(anchorPath, "utf8"));

const report = [];
for (const name of ["aether_vec_fma_v1.zcar", "aether_fft1d_v1.zcar"]) {
  const zcarPath = path.join(repoRoot, "cartridges", name);
  const bundle = loadZcarBundle(zcarPath);
  const ok = verifyZcarManifestAndPolicy(bundle, anchor);
  if (!ok) {
    throw new Error(`Policy check returned falsy for ${name}`);
  }

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "zcar_demo_"));
  const tmpWasm = path.join(tmpDir, "kernel.wasm");
  try {
    fs.writeFileSync(tmpWasm, bundle.entries["kernel.wasm"]);
    const probe = executeContainedWasm(tmpWasm, "aether_init_fixtures", {
      maxMemoryBytes: bundle.manifest.execution.max_memory_bytes,
      maxRuntimeMs: bundle.manifest.execution.max_runtime_ms,
      args: [1337],
    });

    report.push({
      cartridge: name,
      kernel_id: bundle.manifest.kernel.id,
      quorum_signers: bundle.hybridSig.signatures.map((s) => s.root_id),
      contained_probe: probe,
    });
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

console.log(JSON.stringify({ SDK_NODE_DEMO: "PASS", cartridges: report }, null, 2));
