# ZKAEDI Cartridge Format Specification (`ZKAEDI_CARTRIDGE_V1` / `.zcar`)

**Version:** 1.0 (`v6.1.0 AXIOKRATOR OMEGA`)  
**Status:** Public Specification (`ERGASTERION II` / `METRON V`)  
**MIME / Extension:** `.zcar` (`application/vnd.zkaedi.cartridge+zip`)

---

## 1. Overview

A `.zcar` file is a self-contained, content-addressed, hybrid-signed WebAssembly computational bundle targeting reproducible scientific computing kernels under strict capability deny-by-default containment.

## 2. Outer Container Invariants (`ATHANASIA` Canonical `ZIP_STORED`)

Every valid `.zcar` MUST satisfy:

1. Valid ZIP container (`PK\x03\x04`), **uncompressed** (`ZIP_STORED`, compression method `0`) with canonical header ordering (lexicographically sorted POSIX paths), fixed UTC timestamp (`2026-12-05 00:00:00`), `create_system = 0`, `external_attr = 0o644 << 16`.
2. Zero duplicate entry names.
3. Zero path traversal (`..`), backslash separators, absolute paths, drive prefixes, NUL bytes, or symlinks (`(external_attr >> 16) & 0o170000 == 0o120000`).
4. Bounded total entry count (`<= 64`) and bounded unpacked payload (`<= 64 MiB`).

## 3. Required Entry Layout

| Entry Path | Purpose | Covered by `SHA256SUMS` |
| --- | --- | --- |
| `kernel.c` | Deterministic C99 source compiled by ZCC | Yes |
| `kernel.wasm` | Freestanding scalar WASM32 binary (`0` host imports) | Yes |
| `kernel.simd.wasm` | Freestanding SIMD128 WASM32 binary (`0` host imports) | Yes |
| `manifest.json` | Canonical JSON descriptor (`ZKAEDI_CARTRIDGE_V1`) | Yes |
| `oracle.py` | Standalone zero-dependency reference numerical oracle | Yes |
| `vectors.json` | Deterministic reference input/output test vectors | Yes |
| `provenance.json` | Compiler / artifact lineage hashes | Yes |
| `hybrid_sig.json` | `ZKAEDI_HYBRID_ENVELOPE_V6` signing `manifest.json` (`message_type="cartridge"`) | Yes |
| `SHA256SUMS` | Hex SHA-256 + two spaces + path + LF covering 100% of sibling entries | Root manifest |

Any uncovered file, missing required file, extra unindexed file, or SHA-256 mismatch MUST cause fail-closed rejection.

## 4. `manifest.json` Schema (`ZKAEDI_CARTRIDGE_V1`)

Required top-level objects:

- `schema`: MUST equal `"ZKAEDI_CARTRIDGE_V1"`.
- `kernel`:
  - `id`: non-empty string (e.g., `"math.vec_fma_like_f32"`, `"spectral.fft_1d"`).
  - `version`: semver string.
  - `wasm_sha256`: lowercase hex SHA-256 of `kernel.wasm`.
  - `simd_wasm_sha256`: lowercase hex SHA-256 of `kernel.simd.wasm`.
- `execution` (**Capability Deny-by-Default Policy**):
  - `network`: MUST be JSON `false`.
  - `filesystem`: MUST be JSON `false`.
  - `wasm_imports`: MUST be `[]` (zero host imports permitted).
  - `max_memory_bytes`: positive integer (`1 <= max_memory_bytes <= 67108864`), multiple of 64 KiB (`65536`).
  - `max_runtime_ms`: positive integer (`1 <= max_runtime_ms <= 60000`).
- `qualification`:
  - `vectors_sha256`: matches exact SHA-256 of `vectors.json`.
  - `status`: `"QUALIFIED"`.
- `authority`:
  - `signature_policy`: MUST equal `"REQUIRE_BOTH_ES256_AND_MLDSA65"`.
  - `authority_id`: matches external trust anchor `authority_id`.

## 5. Cryptographic Envelope Verification (`hybrid_sig.json`)

1. External root trust anchor (`QUALIFICATION_ROOT_ANCHOR.json` or production root anchor) MUST be supplied out-of-band by the verifier.
2. `hybrid_sig.json` MUST satisfy `2-of-3` (or declared quorum `Q`) hybrid signatures where every counting signer proves **both** ECDSA P-256 (`ES256`) **and** FIPS 204 `ML-DSA-65` over the domain-separated payload digest with `message_type == "cartridge"`.
3. `hybrid_sig.payload_sha256` MUST equal SHA-256 of canonical JSON serialization of `manifest.json`.
4. `hybrid_sig` signer/authority IDs MUST NOT be revoked against any active `MNEMOSYNE V` CRL or stale epoch.

## 6. Raw WASM Binary Section Inspection (`ERGASTERION II`)

Before instantiation in any runtime (`Wasmtime`, `Node.js`, browser `WebAssembly`), SDKs MUST parse the raw WASM binary (`\x00asm\x01\x00\x00\x00`) sequentially using LEB128 bounds checking:

1. Reject invalid magic/version, truncated section lengths, trailing unparsed junk, or duplicate/out-of-order standard sections (`> 12`).
2. **Import Section (`id == 2`)**: MUST either be absent or contain `0` entries. Any import rejects the cartridge pre-instantiation.
3. **Memory Section (`id == 5`)**: Initial pages `init * 65536 <= execution.max_memory_bytes`. If maximum pages are declared, `max * 65536 <= execution.max_memory_bytes`.
4. **Export Section (`id == 7`)**: MUST export `"memory"` and required kernel ABI symbols.

## 7. Runtime Resource Containment (`METRON V`)

Runtimes executing `.zcar` modules MUST enforce:

- **Empty host import object**: `{}` (Wasmtime empty linker / Node `new WebAssembly.Instance(mod, {})`).
- **Fuel / instruction budget + wall-clock deadline (`max_runtime_ms`)**: Infinite loops (`loop { br 0 }`) MUST trap deterministically rather than hang.
- **Memory ceiling (`max_memory_bytes`)**: `memory.grow(...)` exceeding `max_memory_bytes` MUST trap or fail allocation and trigger containment rejection before returning untrusted outputs.

## 8. Kernel Linear-Memory ABI

Exported C99 symbols (`aether_v5_kernels.c` ABI):

- `memory`: WASM linear memory
- `aether_init_fixtures(i32 seed)`
- Vector FMA (`math.vec_fma_like_f32`): `aether_buf_a() -> i32`, `aether_buf_b() -> i32`, `aether_buf_c() -> i32`, `aether_buf_out() -> i32`, `aether_vec_fma_like_f32(i32 n)` (`out[i] = f32(f32(a[i] * b[i]) + c[i])` bit-exact IEEE-754 binary32)
- 1D FFT (`spectral.fft_1d`): `aether_buf_fft_re() -> i32`, `aether_buf_fft_im() -> i32`, `aether_buf_out() -> i32`, `aether_fft_1d(i32 n, i32 inverse)` (planar `out[0..n-1]` real, `out[n..2n-1]` imag)

## 9. Reference SDKs

- Python: `sdk/zcar_sdk.py`
- Node.js (ESM): `sdk/zcar_sdk.mjs`
