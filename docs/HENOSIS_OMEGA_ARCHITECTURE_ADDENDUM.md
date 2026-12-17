# ZCC — HENOSIS Ω Architecture Review Addendum & Normative Corrections

**Document ID:** `HENOSIS-ARCH-ADDENDUM-v1.0`  
**Status:** NORMATIVE (Mandatory corrections governing M0–M5)  
**Governing Rules:** `ZCC-EF-0`, `ZCC-EF-7 v1.0.0`, Read-Before-Touch (`AGENTS.md`)

This addendum formally integrates all 10 mandatory corrections from the Architecture Review prior to any post-M0 (`ARCHĒ Ω` through `SYNTHESIS Ω`) implementation.

---

## 1. Mandatory Corrections Registry

| # | Finding | Normative Correction & Specification Requirement | Target Milestone |
|---|---|---|---|
| 1 | **Circular proof-envelope dependency** | Specify the exact acyclic commitment domain: `manifest/SHA256SUMS` covers 100% of payload artifacts and excludes `SHA256SUMS`, `CAPSULE_MANIFEST.json`, `CAPSULE_SIGNATURE.json`, and the outer `.tar.gz`. For `.zcc.proof` (`ZPRF` v1), the header `proof_root` commits strictly to `TLV 0x01..0x05` (excluding `TLV 0x06 SIGNATURE` and self-referential header fields), and `SIGNATURE` signs `domain_sep \|\| canonical_header_without_sig \|\| proof_root`. | M0 (`G16`), M4 (`TEKMĒRION Ω`) |
| 2 | **Cross-ISA DDC vs reproducibility** | Distinguish **Cross-ISA Reproducibility** (`native_x86(src) == wasi_wasm(src)` using two targets of the same compiler lineage) from **Genuine Wheeler Diverse Double-Compilation (DDC)** (compiling the compiler source with two independently trusted compilers, e.g. `GCC 15` and `Clang 21`, and proving the resulting Stage 2 binaries produce identical outputs / fixed-point `Stage 2 == Stage 3`). Both must be reported separately. | M0 (`G07`), M1 (`ARCHĒ Ω`) |
| 3 | **Executable integrity** | Authenticate ALL execution-relevant content, not merely `.text` and `.rodata`: ELF (`PT_LOAD` segments, `.init`, `.fini`, `.plt`, `.got`, `.data`, `.bss` zero-size/flags, entry point `e_entry`, `PT_INTERP`, dynamic relocations), PE32+ (COFF/Optional header entry/subsystem/imagebase, IAT/relocs, all non-discardable sections), WASM (all standard sections `1..12`, excluding only custom `"zcc.proof"`). | M4 (`TEKMĒRION Ω`) |
| 4 | **ZIR semantics** | Define explicit operational semantics before codegen migration: signed integer overflow / UB rules (wrapping vs poison), pointer provenance & out-of-bounds behavior, alignment guarantees, integer/float conversions & IEEE-754 rounding/NaN/signed-zero rules, atomic memory orderings, and explicit target `DataLayout` strings (`PTR32`/`PTR64`, endianness, struct alignment). Backed by a standalone executable reference interpreter (`zir_interp`) in M2. | M2 (`LOGOS Ω`) |
| 5 | **Memory SSA** | Model memory explicitly with versioned `MemToken` SSA values, `MemPhi` merge nodes at CFG joins, and explicit `MemDef` / `MemUse` edges on loads, stores, calls, and fences — rather than attaching passive metadata tags to loads/stores. | M2 (`LOGOS Ω`) |
| 6 | **Constant-time certification** | Validate final emitted machine code (x86-64 / WASM / etc.) in addition to `ZIR` under an explicit leakage model (`CT-PC-MEM-VARLAT`: no secret-dependent conditional branches/jumps, no secret-dependent memory addresses, no variable-latency instructions such as `div`/`idiv` or variable shifts where target microarchitecture is non-CT, plus register-spill secrecy tracking). | M5 (`SYNTHESIS Ω`) |
| 7 | **WASM sandboxing** | Specify and adversarially test the exact execution runtime (`wasmtime` / `V8`), zero-`env.*` or explicit capability import allowlist, linear memory hard cap (`mem_kb`), deterministic fuel/instruction-budget enforcement, stack overflow handling, and fail-closed trap recovery back to host C callers. | M5 (`SYNTHESIS Ω`) |
| 8 | **Seed mutation testing** | Separate **cryptographic integrity controls** (any 1-byte tamper in payload/manifest/signature MUST fail `SHA256SUMS`/Merkle/Ed25519 verification) from **semantic DDC divergence controls** (injecting a deliberate compiler semantic delta or non-equivalent Stage-1 behavior MUST fail DDC equivalence). Never expect arbitrary 1-byte payload flips in cold data to change semantic compiler output. | M1 (`ARCHĒ Ω`), M0 (`G14`/`G16`) |
| 9 | **Seed binary size** | Unify units strictly to binary mebibytes/kibibytes: hard ceiling `<= 1,048,576 B` (`1 MiB` / `1024 KiB`); design target `<= 768,000 B` (`750 KiB`) explicitly labeled **UNMEASURED PROJECTION** until `M1` builds and measures `zcc_seed.wasm` directly. | M1 (`ARCHĒ Ω`) |
| 10 | **Zero runtime overhead** | Do NOT assume zero runtime overhead. Directly measure and report artifact size delta, OS loader mapping behavior, process startup latency (`ms`), and peak RSS (`KiB`) with and without `.zcc.proof` across ELF, PE32+, and WASM. | M4 (`TEKMĒRION Ω`) |

---

## 2. Revised Execution Roadmap (M0–M5)

- **M0 — HENOSIS Ω:** Branch convergence, immutable predecessor preservation, AETHER trust reconciliation (zero optimizer edits), strict diagnostics, S2/S3/S4 + Wheeler DDC bootstrap, 7-backend qualification, full historical replay, 100k differential, 5k ABI, 10k metamorphic, DYNAMIS statistical reproduction, independent Rust+Python reconciliation, Win/Linux cleanroom, authenticated capsule (`G01`–`G16`).
- **M1 — ARCHĒ Ω:** Minimal WASI bootstrap (`zcc_seed.wasm <= 1,048,576 B`), deterministic reproduction, and independent Wheeler DDC qualification.
- **M2 — LOGOS Ω:** Formal ZIR specification (`MemToken`/`MemPhi`, `DataLayout`, UB/FP/atomics), reference interpreter, canonical codec, and independent semantic verifier.
- **M3 — POLYMORPHIA Ω:** Migrate x86-64 and WASM32 first through `ZIR`, then expand the qualified pipeline to Win64, AArch64, RV64, PTX, and SPIR-V.
- **M4 — TEKMĒRION Ω:** Acyclic authenticated proof envelopes (`.zcc.proof`), full execution-relevant binary hashing, measured loader/RSS/startup overhead, and translation-validation replay.
- **M5 — SYNTHESIS Ω:** Single-source heterogeneous C (`[[zcc::gpu]]`, `[[zcc::sandbox]]`, `[[zcc::constant_time]]`), fuel/memory-enforced WASM sandboxing, and machine-level constant-time verification.
