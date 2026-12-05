# Quickstart Examples (`examples/quickstart/`)

Runnable, downloadable examples demonstrating ZCC compilation and authenticated WebAssembly cartridge execution in under five minutes.

## Files

1. **[hello_c99.c](hello_c99.c)** — Native C99 quickstart compiling with `./zcc` (`ZCC_HELLO_OK sum=55 fma=30.00`).
2. **[vec_dot_wasm.c](vec_dot_wasm.c)** — Freestanding C99 kernel compiled with `./zcc --target=wasm32 -O2` to a zero-import WebAssembly module exporting `dot_i32` and `fma_sum`.
3. **[run_wasm.mjs](run_wasm.mjs)** — Node.js runner instantiating the ZCC-compiled WASM binary with `{}` empty imports and checking exact integer outputs (`70` and `80`).
4. **[sdk_python_demo.py](sdk_python_demo.py)** — Python SDK example verifying hybrid (`ES256` + `ML-DSA-65`) quorum signatures and executing all reference test vectors for shipped `.zcar` cartridges under OS process containment.
5. **[sdk_node_demo.mjs](sdk_node_demo.mjs)** — Node.js ESM SDK example verifying `.zcar` containers cleanly in JS and running a contained single-call probe.
6. **[bench_quickstart.py](bench_quickstart.py)** — Reproducible wall-clock benchmark measuring SDK verification/execution latency, verifier time, and (on Linux/WSL with `make` + `gcc`) `zcc` build & first-compilation speed.

## Run on Linux / WSL2

```bash
make zcc
./zcc examples/quickstart/hello_c99.c -lm -o /tmp/hello_c99 && /tmp/hello_c99
./zcc --target=wasm32 -O2 examples/quickstart/vec_dot_wasm.c -o /tmp/vec_dot_wasm.wasm && node examples/quickstart/run_wasm.mjs /tmp/vec_dot_wasm.wasm
python3 -O -B examples/quickstart/sdk_python_demo.py
node examples/quickstart/sdk_node_demo.mjs
python3 -O -B examples/quickstart/bench_quickstart.py
```

## Run Cross-Platform SDK Examples (Windows / macOS / Linux)

```bash
python3 -O -B examples/quickstart/sdk_python_demo.py
node examples/quickstart/sdk_node_demo.mjs
python3 -O -B examples/quickstart/bench_quickstart.py
```
