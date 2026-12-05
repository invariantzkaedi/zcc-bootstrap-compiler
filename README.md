# ZKAEDI Systems (`ZCC` + `AETHER`)

**Independent Computational Infrastructure: Self-Hosting C99 Compiler, Reproducible WebAssembly Runtime, and Cryptographically Authenticated Execution**

| Status Dimension | Current State | Evidence Link |
| :--- | :--- | :--- |
| **Maintenance Model** | Solo independent developer (`invariantzkaedi`) | [Solo Release Policy](SOLO_RELEASE_POLICY.md) |
| **Frozen Release Classification** | **Level 4 — Hosted-CI Corroborated** (`v6.3.0`, `18/20` gates `PASS`, `6/6` hosted CI jobs) | [Evidence Dashboard](docs/diaphaneia_evidence_dashboard.html) |
| **Independent Human Reproduction (`G19`)** | **`NOT_EXECUTED_AWAITING_THIRD_PARTY`** (Public challenge open) | [GitHub Reproduction Issue #6](https://github.com/invariantzkaedi/zcc-bootstrap-compiler/issues/6) |
| **Third-Party Security Audit** | `NONE` | [Solo Release Policy](SOLO_RELEASE_POLICY.md) |
| **Frozen v6.3.0 Production Release (`G20`)** | **`BLOCKED_WITHHELD_RELEASE_AUTHORIZATION`** (No production deployment) | [Post-CI Receipt](releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.post_ci_receipt.json) |

---

## 1. What ZKAEDI Does (In 60 Seconds)

**ZCC** is a self-hosting C compiler (x86-64 System V AMD64, Win64 PE32+, WebAssembly WASM32, plus experimental RISC-V / ARM64 / SPIR-V backends) that bootstraps cleanly from source using GCC or Clang (`Stage 2 == Stage 3` byte-identical x86-64 assembly).

**AETHER** is its verifiable execution layer. It packages C99/WASM32 compute kernels into content-addressed, uncompressed `.zcar` bundles signed with hybrid classical + post-quantum signatures (`ECDSA P-256` + `ML-DSA-65`) and runs them inside strict zero-import WASM sandboxes (`Wasmtime` or `Node.js`) bounded by OS process containment (`Win32 Job Objects` on Windows; `setsid` + `setrlimit` on Linux/macOS).

*(New to ZKAEDI's classical Greek subsystem names? See the plain-English [Authority Glossary](docs/AUTHORITY_GLOSSARY.md).)*

---

## 2. Three-Command Quickstart

### Option A — Compile C99 Native & WASM32 with ZCC (Linux / WSL2 / macOS x86-64 toolchain with GCC)

```bash
git clone --branch propylaia/public-engineering-launch --single-branch https://github.com/invariantzkaedi/zcc-bootstrap-compiler.git && cd zcc-bootstrap-compiler
make zcc
./zcc examples/quickstart/hello_c99.c -lm -o /tmp/hello_c99 && /tmp/hello_c99 && ./zcc --target=wasm32 -O2 examples/quickstart/vec_dot_wasm.c -o /tmp/vec_dot.wasm && node examples/quickstart/run_wasm.mjs /tmp/vec_dot.wasm
```

Expected output:
```text
ZCC_HELLO_OK sum=55 fma=30.00
{ "status": "PASS", "wasm_path": "vec_dot.wasm", "wasm_bytes": 398, "dot_i32_5": 70, "fma_sum_5": 80 }
```

### Option B — Verify & Run Signed `.zcar` Cartridges (Windows / Linux / macOS ARM64)

```bash
git clone --branch propylaia/public-engineering-launch --single-branch https://github.com/invariantzkaedi/zcc-bootstrap-compiler.git && cd zcc-bootstrap-compiler
python3 -m pip install --require-hashes --only-binary=:all: -r releases/aether-v6.3-anexelegktos/requirements-wasmtime-multiplatform-lock.txt
python3 -O -B examples/quickstart/sdk_python_demo.py && node examples/quickstart/sdk_node_demo.mjs
```

Expected output confirms `9/9` SHA-256 entries, `2-of-3` hybrid `ES256` + `ML-DSA-65` quorum verification, and `64` (`math.vec_fma_like_f32`) + `496` (`spectral.fft_1d`) vector parity checks `PASS`.

---

## 3. Architecture

```mermaid
flowchart LR
    SRC["C99 Kernel Source (.c)"] --> ZCC["ZCC Self-Hosting Compiler (part0..5, src/wasm_emit.c)"]
    ZCC --> ELF["x86-64 Native Binary / Assembly (Stage 2 == Stage 3)"]
    ZCC --> WASM["Freestanding WASM32 (zero imports)"]
    WASM --> ZCAR[".zcar Content-Addressed Bundle (ZIP_STORED + SHA256SUMS + P-256/ML-DSA-65)"]
    ZCAR --> VER["Standalone & SDK Verifiers (zero AST asserts, Py/JS parity)"]
    VER --> EXEC["Contained Execution (Wasmtime / Node + Win32 JobObject / POSIX rlimit)"]
```

```text
C99 Source ──▶ ZCC Compiler ──┬──▶ Native x86-64 ELF (Stage 2 == Stage 3 DDC)
                              └──▶ Zero-Import WASM32 ──▶ Signed .zcar Bundle ──▶ Contained Runtime
```

---

## 4. Platform Compatibility Matrix

| Platform | C99 & WASM32 Compilation (`make zcc`) | Python SDK (`sdk/zcar_sdk.py`) | Node.js SDK (`sdk/zcar_sdk.mjs`) | Contained Execution Mechanism |
| :--- | :---: | :---: | :---: | :--- |
| **Ubuntu Linux `x86_64`** | Supported (`gcc`/`clang`) | Supported (`Python 3.12+`) | Supported (`Node >= 24.8.0`) | `POSIX setsid + setrlimit(DATA=2GiB, AS=64GiB) + killpg` |
| **WSL2 Ubuntu (`x86_64`)** | Supported (`gcc`/`clang`) | Supported (`Python 3.12+`) | Supported (`Node >= 24.8.0`) | `POSIX setsid + setrlimit(DATA=2GiB, AS=64GiB) + killpg` |
| **Windows 11 (`AMD64`)** | Use WSL2 (POSIX `Makefile`) | Supported (`Python 3.12+`) | Supported (`Node >= 24.8.0`) | `Win32 JobObject (512 MiB commit, ActiveProcessLimit=1)` |
| **macOS Apple Silicon (`arm64`)** | Native ARM64 backend partial; SDK supported | Supported (`Python 3.12+`) | Supported (`Node >= 24.8.0`) | `POSIX setsid + setrlimit(CPU, FSIZE) + killpg` |

See [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) for Ubuntu 24.04 AppArmor `unshare`, Node `>= 24.8.0`, and hash-locked Wasmtime setup details.

---

## 5. Downloadable Examples & Measured Benchmarks

All quickstart programs live in [`examples/quickstart/`](examples/quickstart/README.md):

- [`hello_c99.c`](examples/quickstart/hello_c99.c) — Native C99 quickstart (`make zcc && ./zcc ...`)
- [`vec_dot_wasm.c`](examples/quickstart/vec_dot_wasm.c) + [`run_wasm.mjs`](examples/quickstart/run_wasm.mjs) — Freestanding C99 -> WASM32 compilation (`398` bytes) and execution
- [`sdk_python_demo.py`](examples/quickstart/sdk_python_demo.py) — Python `.zcar` hybrid verification + `560` vector parity checks
- [`sdk_node_demo.mjs`](examples/quickstart/sdk_node_demo.mjs) — Node.js ESM `.zcar` signature verification + contained execution
- [`bench_quickstart.py`](examples/quickstart/bench_quickstart.py) — Reproducible wall-clock benchmark harness

**Reproduce these measurements yourself:**
```bash
python3 -O -B examples/quickstart/bench_quickstart.py
```

Measured wall-clock results recorded on the development workstation (`2026-12-05`):

| Workload | Windows 11 (`AMD64`, Python 3.12.10) | WSL2 Ubuntu (`x86_64`, Python 3.14.4) |
| :--- | :---: | :---: |
| Build `zcc` from source (`make zcc`) | `N/A` (POSIX `Makefile`) | `27,707.47 ms` (`27.71 s`) |
| Compile & run [`hello_c99.c`](examples/quickstart/hello_c99.c) | `N/A` | `299.23 ms` (`ZCC_HELLO_OK sum=55 fma=30.00`) |
| Compile [`vec_dot_wasm.c`](examples/quickstart/vec_dot_wasm.c) (`--target=wasm32 -O2`) | `N/A` | `84.93 ms` (`398` bytes) |
| Verify `.zcar` hybrid bundle (`aether_vec_fma_v1.zcar`) | `83.17 ms` | `133.88 ms` |
| Contained execute `vec_fma` (`64` checks) | `162.03 ms` | `532.28 ms` |
| Contained execute `fft_1d` (`496` checks) | `182.77 ms` | `303.42 ms` |
| Standalone Verifier `--self-test --strict` (`27` controls) | `346.46 ms` | `581.89 ms` |

---

## 6. Evidence, Known Limitations & Independent Reproduction Challenge

- **Evidence Dashboard:** Open [`docs/diaphaneia_evidence_dashboard.html`](docs/diaphaneia_evidence_dashboard.html) (offline single-file UI linking hosted CI runs, bootstrap hashes, Z3 proofs, fuzzing metrics, and unproved boundaries).
- **Solo Governance Policy:** [`SOLO_RELEASE_POLICY.md`](SOLO_RELEASE_POLICY.md) defines the 7 release maturity levels and prevents conflating GitHub Actions CI with independent human reproduction or third-party audits.
- **Public Reproduction Challenge (`G19`):** We invite external developers to test the frozen `v6.3.0` candidate (`6db9916180dd9b3f565112c5622ca599a622ba28`) on clean non-author machines via [`EXOMARTYRIA_OMEGA_OPERATOR_KIT.md`](releases/exomartyria-omega-g19/EXOMARTYRIA_OMEGA_OPERATOR_KIT.md) and post passes, failures, or counterexamples on **[GitHub Issue #6](https://github.com/invariantzkaedi/zcc-bootstrap-compiler/issues/6)**.
- **Known Limitations:** [`APORIA_VI_UNPROVED_OBLIGATIONS.json`](releases/aether-v6.3-anexelegktos/APORIA_VI_UNPROVED_OBLIGATIONS.json) and [`APORIA_VII_DISCREPANCY_LOG.json`](releases/exomartyria-omega-g19/APORIA_VII_DISCREPANCY_LOG.json) document partial C99/ARM64 coverage, Z3 bounded proof scope, JIT runtime assumptions, and Windows JobObject vs Linux RLIMIT containment differences.

*(Deep internal specifications remain available in `docs/` including [`ZCAR_SPEC_V1.md`](docs/ZCAR_SPEC_V1.md) and [`XMM_VALIDATION.md`](docs/XMM_VALIDATION.md).)*
