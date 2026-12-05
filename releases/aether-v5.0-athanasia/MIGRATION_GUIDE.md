# ZKAEDI AETHER v4.0 -> v5.0 ("ATHANASIA Ω") Migration Guide

1. **SDK Trust Root Breaking Change (Security Hardening):**
   - **v4.0:** `AetherV4Client(url).execute(...)` auto-fetched `/v1/trust-root` if `trust_root` was omitted.
   - **v5.0 (`SPHRAGIS II`):** `AetherV5Client(url).execute(...)` raises `SPHRAGIS II Security Error` unless you pass `trust_root=json.load(open("..."))` explicitly (or `allow_insecure_tofu=True` / `allowInsecureTofu: true` strictly for local dev).
2. **Resource Budget Fields (`METRON II`):**
   - v5.0 replaces ambiguous `memory_bytes` with explicit `working_set_bytes` (`max_working_set_bytes`, default `131072`) and `wasm_linear_memory_bytes` (`max_wasm_linear_memory_bytes`, default `262144`).
   - Passing legacy `max_memory_bytes < 262144` now fails closed with `HTTP 422` because every WASM instance allocates 4 pages (`262,144` bytes).
   - DAG templates & custom budgets apply cumulatively across stages *after* upstream piping (`input_from`), so oversized piped `bytes_hex` triggers `HTTP 422` (`phase: "post_binding_metron_ii_gate"`).
3. **Bounds Tightening (`LOGISTIKON` `gemm_i8`):**
   - `gemm_i8` max matrix dimension `n` is now strictly enforced at `32` in JS validation (`n` in `4..32` divisible by 4) matching the `AETHER_MAT_CAP = 1024` (`32 x 32`) C99 kernel guard.
4. **CHRONOS III DAG Replay:**
   - `/v1/dag` responses include `spec`, enabling `POST /v1/dag/replay` (`client.replay_dag(bundle)`) to bypass cache (`cache: false`), re-execute every stage cleanly, and verify bit-identical `final_output_sha256` across all stages.
5. **Backward Lineage:**
   - Frozen `v3.0` (`releases/aether-v3.0-apotheosis/`) and `v4.0` (`releases/aether-v4.0-pantodynamis/`) remain untouched and verified.
