# External Operator Reproduction Kit (AXIOKRATOR OMEGA v6.1.0)

This self-contained protocol enables an independent third-party operator on a clean Ubuntu 24.04+, Windows 11, or macOS Apple Silicon machine to verify and reconstruct **ZKAEDI AETHER v6.1.0 (AXIOKRATOR OMEGA)** without trusting build logs or local caches.

## Prerequisites
- `git`, `python3` (3.12+), `node` (v24+), and on Linux `gcc`, `clang`, `make`, `wabt`, and `unshare`.
- Optional pinned Wasmtime wheels via `pip install --require-hashes --only-binary=:all: -r releases/aether-v6.1-axiokrator/requirements-wasmtime-multiplatform-lock.txt`.

## Step 1 — Clone Verified Revision
```bash
git clone https://github.com/invariantzkaedi/zcc-bootstrap-compiler.git
cd zcc-bootstrap-compiler
git checkout aether/v6.1.0-axiokrator
```

## Step 2 — Reconstruct Byte-Identical Canonical Bundle
```bash
python3 -O -B tools/aether_v6_1_seal_and_zip.py --rebuild-only-zip /tmp/aether_v61_rebuilt.zip
sha256sum /tmp/aether_v61_rebuilt.zip
```
Compare `/tmp/aether_v61_rebuilt.zip` SHA-256 directly against `releases/ZKAEDI_AETHER_V6_1_AXIOKRATOR.zip.sha256` and verify GitHub build provenance:
```bash
gh attestation verify /tmp/aether_v61_rebuilt.zip \
  --repo invariantzkaedi/zcc-bootstrap-compiler \
  --signer-workflow invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/aether_v6_1_reusable_build.yml
```

## Step 3 — Run Zero-Shared-Code Verifier + Containment & KAT Suites
```bash
python3 -O -B releases/aether-v6.1-axiokrator/AXIOKRATOR_INDEPENDENT_VERIFIER.py \
  --zip /tmp/aether_v61_rebuilt.zip \
  --hybrid-sig releases/ZKAEDI_AETHER_V6_1_AXIOKRATOR.zip.hybrid_sig.json \
  --trust-anchor releases/aether-v6.1-axiokrator/QUALIFICATION_ROOT_ANCHOR.json \
  --self-test --strict
python3 -O -B tools/aether_v6_1_ergasterion_metron.py
python3 -O -B tools/aether_v6_1_mnemosyne_v.py
python3 -O -B tools/aether_v6_1_nemesis_v.py
```

## Step 4 — Offline Clean-Room Compiler & WASM Rebuild (Linux)
```bash
unshare -r -n python3 -O -B tools/aether_v6_1_autogenesis_iv.py --verify-network-denied
bash scripts/log_bootstrap_hash.sh --check
```
