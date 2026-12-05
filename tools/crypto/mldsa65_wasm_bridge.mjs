#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DEFAULT_WASM = path.join(__dirname, "zcc_mldsa65_edge_suite_zcc.wasm");

function parseArgs(argv) {
  let wasmPath = DEFAULT_WASM;
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === "--wasm" && argv[i + 1]) {
      wasmPath = argv[++i];
    }
  }
  return { wasmPath };
}

const { wasmPath } = parseArgs(process.argv.slice(2));
const wasmBytes = fs.readFileSync(wasmPath);
const mod = new WebAssembly.Module(wasmBytes);
if (WebAssembly.Module.imports(mod).length !== 0) {
  throw new Error(`Expected zero-import ML-DSA-65 WASM, found ${WebAssembly.Module.imports(mod).length} imports`);
}
const inst = new WebAssembly.Instance(mod, {}).exports;
const msgCap = inst.zcc_wasm_msg_cap();

function hexToView(mem, ptr, expectedLen, hex, exact = true) {
  if (typeof hex !== "string" || hex.length % 2 !== 0 || !/^[0-9a-fA-F]*$/.test(hex)) {
    throw new Error("Invalid hex payload");
  }
  const raw = Buffer.from(hex, "hex");
  if (exact && raw.length !== expectedLen) {
    throw new Error(`Expected ${expectedLen} bytes, got ${raw.length}`);
  }
  if (!exact && raw.length > expectedLen) {
    throw new Error(`Payload exceeds capacity ${expectedLen}: ${raw.length}`);
  }
  mem.set(raw, ptr);
  return raw.length;
}

const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of rl) {
  const t = line.trim();
  if (!t) continue;
  const req = JSON.parse(t);
  const mem = new Uint8Array(inst.memory.buffer);
  if (req.op === "sign") {
    hexToView(mem, inst.zcc_wasm_sk_ptr(), 4032, req.sk, true);
    hexToView(mem, inst.zcc_wasm_rnd_ptr(), 32, req.rnd, true);
    const mLen = hexToView(mem, inst.zcc_wasm_msg_ptr(), msgCap, req.msg || "", false);
    const cLen = hexToView(mem, inst.zcc_wasm_ctx_ptr(), 255, req.ctx || "", false);
    const rc = inst.zcc_wasm_sign_ctx(mLen, cLen);
    const sigPtr = inst.zcc_wasm_sig_ptr();
    const sig = rc === 0 ? Buffer.from(mem.subarray(sigPtr, sigPtr + 3309)).toString("hex") : "";
    const skPtr = inst.zcc_wasm_sk_ptr();
    const zeroized = mem.subarray(skPtr, skPtr + 4032).every((b) => b === 0);
    if (!zeroized) {
      mem.fill(0, skPtr, skPtr + 4032);
    }
    process.stdout.write(JSON.stringify({ rc, sig, zeroized }) + "\n");
  } else if (req.op === "verify") {
    try {
      hexToView(mem, inst.zcc_wasm_pk_ptr(), 1952, req.pk, true);
      hexToView(mem, inst.zcc_wasm_sig_ptr(), 3309, req.sig, true);
      const mLen = hexToView(mem, inst.zcc_wasm_msg_ptr(), msgCap, req.msg || "", false);
      const cLen = hexToView(mem, inst.zcc_wasm_ctx_ptr(), 255, req.ctx || "", false);
      const rc = inst.zcc_wasm_verify_ctx(mLen, cLen);
      process.stdout.write(JSON.stringify({ rc, valid: rc === 0 }) + "\n");
    } catch (e) {
      process.stdout.write(JSON.stringify({ rc: -1, valid: false, error: e.message }) + "\n");
    }
  } else {
    throw new Error(`Unsupported op: ${req.op}`);
  }
}
