# Troubleshooting Guide

Common setup issues across Linux, WSL2, Windows, and macOS ARM64, along with verified fixes.

---

## 1. Node.js Version Error on ML-DSA-65 Verification

**Symptom:** `ANEXELEGKTOS_INDEPENDENT_VERIFIER.py` reports `UNSUPPORTED_NODE_VERSION` or skips Node ML-DSA-65 verification.  
**Cause:** Native ML-DSA-65 `context` support in Node.js `crypto` requires **Node >= 24.8.0** (Ubuntu APT default Node packages are often older, e.g. Node 18/20/22).  
**Fix:**
- Install Node 24 LTS (`>= 24.8.0`, e.g. via `nvm` or official NodeSource / GitHub `actions/setup-node` `node-version: "24"`).
- Note: On Linux with OpenSSL `>= 3.5.0`, `ANEXELEGKTOS_INDEPENDENT_VERIFIER.py` verifies ML-DSA-65 via `libcrypto` (`KAT_VERIFIED`) even if `node` is older, though Node `>= 24.8.0` is recommended for full JS SDK + KAT parity.

---

## 2. Ubuntu 24.04 AppArmor Blocks `unshare -r -n`

**Symptom:** Running `unshare -r -n true` fails with `unshare: write failed /proc/self/uid_map: Operation not permitted` on Ubuntu 24.04+.  
**Cause:** Ubuntu 24.04 enables `kernel.apparmor_restrict_unprivileged_userns=1` by default.  
**Fix:**
- Inside CI or hardened hosts where userns creation is restricted, check `sudo -n unshare -n true` or configure an AppArmor profile for unprivileged user namespaces on local developer machines (never disable security profiles blindly on shared hosts).
- To test SDK/compiler examples without network-namespace isolation, run `examples/quickstart/sdk_python_demo.py`, `examples/quickstart/sdk_node_demo.mjs`, and `make zcc` directly.

---

## 3. Windows: `zcc` Compilation vs SDK Verification

**Symptom:** `Makefile` uses POSIX commands (`cat`, `gcc`, `-lm`) designed for Linux or WSL2/MSYS2 toolchains.  
**Cause:** `zcc` bootstraps cleanly via GCC/Clang on Linux or WSL2 (`make zcc`). Native Windows supports full `.zcar` SDK cryptographic verification, Win32 Job Object containment (`512 MiB` commit, `ActiveProcessLimit=1`), Wasmtime/Node execution, and standalone release verification directly without WSL2.  
**Fix:**
- **Windows native:** Run `python -O -B examples/quickstart/sdk_python_demo.py`, `node examples/quickstart/sdk_node_demo.mjs`, and `ANEXELEGKTOS_INDEPENDENT_VERIFIER.py --self-test --strict`.
- **C99 / WASM32 compilation on Windows:** Run `make zcc` inside WSL2 Ubuntu (or an MSYS2/GCC environment).

---

## 4. Installing Wasmtime Offline / Strictly

**Symptom:** `pip install wasmtime` pulls an unpinned or unexpected version, or `sdk_python_demo.py` falls back to `node_isolated`.  
**Fix:** Install from the exact SHA-256 lockfile shipped in the release directory:
```bash
python3 -m pip install --require-hashes --only-binary=:all: \
  -r releases/aether-v6.3-anexelegktos/requirements-wasmtime-multiplatform-lock.txt
```
This covers Linux `x86_64`, Windows `AMD64`, and macOS `arm64`.

---

## 5. Always Run Verifiers with `-O -B`

**Invariant (`ZCC-EF-0`):** Python's `-O` flag strips `assert` statements. ZKAEDI verifiers contain zero AST `assert` nodes so `-O -B` cannot bypass checks:
```bash
python3 -O -B releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_INDEPENDENT_VERIFIER.py --self-test --strict
python3 -O -B releases/exomartyria-omega-g19/exomartyria_omega_verify_receipt.py --self-test
```

---

## 6. Documented Cross-Platform Distinctions (`APORIA VII`)

- **Z3 Version in v6.3.0 Docs (`APORIA-VII-001`):** `releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_PREREGISTERED_THRESHOLDS.json` text mentions `z3 (5.4.1)` while `APODEIXIS_VII_SMT_PROOFS.json` ran `Z3 version 4.13.3 - 64 bit`. Both Ubuntu APT `z3` (`4.8+` / `4.13.x`) satisfy all 16 `.smt2` files.
- **Process Containment Asymmetry (`APORIA-VII-002`):** Windows enforces hard `512 MiB` commit + `ActiveProcessLimit=1` via Win32 Job Objects before `ResumeThread`. Linux/macOS unprivileged workers use `setsid()`, `setrlimit(RLIMIT_CPU, RLIMIT_DATA=2GiB, RLIMIT_AS=64GiB)` virtual cages (required for Node 24/V8 13.x `CodeRange`), and `killpg` cleanup; rootless cgroup v2 (`TARTAROS VII`) is tracked on branch `aether/v6.4.0-dev`.
