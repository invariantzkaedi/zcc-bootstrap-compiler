#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";

const wasmPath = process.argv[2] || path.resolve("/tmp/zmath_blas1.wasm");
const bytes = fs.readFileSync(wasmPath);
if (!WebAssembly.validate(bytes)) {
  throw new Error(`Invalid WASM binary: ${wasmPath}`);
}

const { instance } = await WebAssembly.instantiate(bytes, {});
const ex = instance.exports;
const mem = ex.memory;

const n = 4;
const ptrX = ex.zmath_buf_x();
const ptrY = ex.zmath_buf_y();
const viewX = new Float64Array(mem.buffer, ptrX, n);
const viewY = new Float64Array(mem.buffer, ptrY, n);

// x = [1, 2, 3, 4], y = [10, 20, 30, 40]
viewX.set([1.0, 2.0, 3.0, 4.0]);
viewY.set([10.0, 20.0, 30.0, 40.0]);

const l2sq = ex.zmath_l2_sq_f64(n); // 1 + 4 + 9 + 16 = 30.0
const dotBefore = ex.zmath_dot_f64(n); // 10 + 40 + 90 + 160 = 300.0
const rc = ex.zmath_axpy_f64(n, 2.5); // y = 2.5*x + y = [12.5, 25.0, 37.5, 50.0]
const dotAfter = ex.zmath_dot_f64(n); // 12.5 + 50 + 112.5 + 200 = 375.0

if (rc !== n || l2sq !== 30.0 || dotBefore !== 300.0 || dotAfter !== 375.0) {
  throw new Error(
    `BLAS-1 mismatch: rc=${rc} l2sq=${l2sq} dotBefore=${dotBefore} dotAfter=${dotAfter}`
  );
}

console.log(
  JSON.stringify(
    {
      ZMATH_BLAS1_PREVIEW: "PASS",
      wasm_bytes: bytes.length,
      n,
      l2_sq_f64: l2sq,
      dot_before: dotBefore,
      dot_after_axpy: dotAfter,
    },
    null,
    2
  )
);
