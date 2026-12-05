# ZKAEDI AETHER v6.4.0 Development Roadmap (`aether/v6.4.0-dev`)

**Focus:** Computational utility, SDK developer ergonomics, and stronger execution containment — **without** expanding redundant verification gates unless a concrete failure or capability requires them.  
**Frozen Boundary:** `aether/v6.3.0-anexelegktos` (`6db9916180dd9b3f565112c5622ca599a622ba28`) remains permanently untouched; v6.4.0 operates prospectively under [`SOLO_RELEASE_POLICY.md`](../SOLO_RELEASE_POLICY.md).

---

## Workstream 1 — ZKAEDI Computational Standard Library (`zmath`)

Shift primary effort from gate proliferation to broadly reusable numerical primitives compiled cleanly by `ZCC` to both x86-64 ELF and zero-import WASM32:

- **BLAS-1 / BLAS-2 Kernels:** Deterministic `axpy`, `dot`, `nrm2`, `gemv`, and blocked `gemm` over `f64`/`f32`/`i32` slices (`examples/v6_4_preview/zmath_blas1.c` starter kernel).
- **Reproducible Floating-Point Discipline:** Explicit IEEE-754 contraction rules and cross-engine parity harnesses (`Native ZCC` vs `WASM32` vs `GCC/Python` reference vectors).
- **Sparse Linear Algebra:** Compact Compressed Sparse Row (CSR) `spmv` and iterative Krylov/CG building blocks.

---

## Workstream 2 — SDK Usability & Package Distribution

Make `sdk/zcar_sdk.py` and `sdk/zcar_sdk.mjs` effortless for strangers to install and use outside a repository checkout:

- Standard Python packaging (`pyproject.toml`) exposing `zcar` CLI (`zcar verify`, `zcar run`, `zcar bench`).
- Standard npm package metadata (`package.json`) with Node `>= 24.8.0` TypeScript declarations for `zcar_sdk.mjs`.
- Built-in `--output-format json` benchmarking and deterministic artifact inspection.

---

## Workstream 3 — Stronger Linux Containment (`TARTAROS VII`)

Close the OS containment asymmetry documented in `APORIA-04`, `APORIA-05`, and `APORIA-VII-002`:

- Opt-in rootless Linux **cgroup v2** containment (`memory.max`, `pids.max`, `cpu.max`) in `sdk/zcar_sdk.py` when systemd `--user` slice delegation is available (`systemd-run --user --scope`).
- Enforce hard physical RSS memory ceilings and pre-fork PID limits (`pids.max = 1`) matching Windows Win32 Job Object (`512 MiB` commit, `ActiveProcessLimit = 1`) semantics.
