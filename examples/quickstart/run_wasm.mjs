#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";

const wasmPath = process.argv[2] || path.resolve("/tmp/vec_dot_wasm.wasm");
const bytes = fs.readFileSync(wasmPath);
if (!WebAssembly.validate(bytes)) {
  throw new Error(`Invalid WASM binary: ${wasmPath}`);
}

const { instance } = await WebAssembly.instantiate(bytes, {});
const dot5 = instance.exports.dot_i32(5);
const fma5 = instance.exports.fma_sum(5);
// dot_i32(5) = 1*2 + 2*3 + 3*4 + 4*5 + 5*6 = 70
// fma_sum(5) = sum_{i=1..5}(3i + 7) = 45 + 35 = 80
if (dot5 !== 70 || fma5 !== 80) {
  throw new Error(`Unexpected WASM outputs: dot_i32(5)=${dot5}, fma_sum(5)=${fma5}`);
}

console.log(
  JSON.stringify(
    {
      status: "PASS",
      wasm_path: path.basename(wasmPath),
      wasm_bytes: bytes.length,
      dot_i32_5: dot5,
      fma_sum_5: fma5,
    },
    null,
    2
  )
);
