# ZKAEDI AETHER v5.0 ("ATHANASIA Ω") — Security Model (`SPHRAGIS II`, `METRON II`, `DIAPHANEIA`)

## 1. Cryptographic Trust Boundaries (`SPHRAGIS II`)
- **Mandatory External Trust Root:** Both Python (`sdk/aether_v5_client.py`) and JavaScript (`sdk/aether_v5_client.mjs`) clients **fail closed by default** whenever `verify=True` and no external `trust_root` is provided (`SPHRAGIS II Security Error`).
- **Explicit Dev-Only TOFU:** Trust-On-First-Use (`GET /v1/trust-root`) is strictly opt-in via `allow_insecure_tofu=True` (Python) or `allowInsecureTofu: true` (JS) and must never be enabled for production verification.
- **Active-Status Key Pinning & Revocation:** Verification rejects:
  - Keys in `revoked_key_ids`,
  - Keys absent from `trusted_keys`,
  - Expired keys (`now_ms > expires_at_ms`),
  - Substituted or retired predecessor keys whose `status != "active"` (e.g., `retired_predecessor` v3.0 keys cannot sign v5.0 receipts).
- **DIADOCHOS Release Lineage:** Receipts and `AETHER_V5_TRUST_ROOT.json` bind `v3.0 -> v4.0 -> v5.0` predecessor manifest hashes alongside `deployment_manifest_sha256` and `outer_deployment_manifest_sha256`.

## 2. Deterministic Resource Enforcement (`METRON II`)
- **Input Normalization Before Costing:** Every kernel validates and normalizes all inputs first (`normalizeKernelParams`). `sha256_bytes` and `fnv1a_hash32` extract exact decoded length (`bytes_hex.length / 2` or UTF-8 length) so payloads like 4,096-byte `bytes_hex` cannot masquerade as smaller defaults.
- **Distinct Memory Classes:** Resource accounting separates:
  - `op_count` / `total_post_bind_ops`: deterministic integer operation counts (never estimated from wall-clock milliseconds),
  - `working_set_bytes`: kernel working buffers,
  - `wasm_linear_memory_bytes`: fixed `262,144 B` (`4` WASM pages of 64 KiB) per instantiated module,
  - `host_overhead_bytes`: fixed runtime framing budget (`16,384 B`),
  - `cached_memory_bytes`: tracked accurately inside `MNEMOSYNE v5`.
- **Two-Phase DAG Budget Gate:** Budgets (`max_ops`, `max_working_set_bytes`, `max_wasm_linear_memory_bytes`, legacy `max_memory_bytes`) are enforced BEFORE stage 1 **and** re-evaluated after `bindStageParamsV5` cumulatively BEFORE every stage executes (`HTTP 422` `post_binding_metron_ii_gate`).

## 3. Complete Deployment Authentication (`DIAPHANEIA`)
- **Inner Core Manifest:** Covers the 8 Worker source & WASM binaries (stored inside `wasm_assets.js` without circularity).
- **Outer Complete Manifest:** `AUTHENTICATED_BUILD_MANIFEST.json` authenticates all 10 deployable Worker files *including* `src/wasm_assets.js` and `wrangler.toml`. Embedded base64 WASMs are additionally cross-checked byte-for-byte against standalone `.wasm` artifacts.

## 4. Archive & Supply Chain Controls (`ATHANASIA`)
- `ATHANASIA_INDEPENDENT_VERIFIER.py` rejects path traversal (`..`, absolute paths), duplicate zip entries, unlisted files, missing files, hash mismatches, and private key patterns (`"d"`, `ghp_`, `github_pat_`, `AKIA`, PEM private keys).
