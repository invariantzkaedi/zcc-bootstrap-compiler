# External Operator Cold-Start Reproduction Kit (ANEXELEGKTOS OMEGA v6.3.0)

**Security Rule:** Pin your checkout to the **exact commit SHA** bound inside the signed detached `releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.post_ci_receipt.json` (and verify its `.hybrid_sig.json` + SLSA provenance first). Never rely on an unauthenticated movable branch name.

## Prerequisites
- `git`, `python3` (3.12+), `node` (**>= 24.8.0** or POSIX OpenSSL `>= 3.5.0`), `gh` CLI; on Linux `gcc`, `clang`, `make`, `wabt`, `z3`, `unshare`.
- Pinned Wasmtime wheels: `pip install --require-hashes --only-binary=:all: -r releases/aether-v6.3-anexelegktos/requirements-wasmtime-multiplatform-lock.txt`.

## Step 1 — Pin Exact Verified Commit from Post-CI Receipt
```bash
git clone https://github.com/invariantzkaedi/zcc-bootstrap-compiler.git
cd zcc-bootstrap-compiler
git checkout <EXACT_COMMIT_SHA_FROM_POST_CI_RECEIPT>
```

## Step 2 — Rebuild Canonical ZIP & Verify Build Provenance Attestation
```bash
python3 -O -B tools/aether_v6_3_seal_and_zip.py --rebuild-only-zip /tmp/aether_v63_rebuilt.zip
sha256sum /tmp/aether_v63_rebuilt.zip
gh attestation verify /tmp/aether_v63_rebuilt.zip \
  --repo invariantzkaedi/zcc-bootstrap-compiler \
  --signer-workflow invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/aether_v6_3_reusable_build.yml
```

## Step 3 — Run Standalone Verifier, Containment, Z3 Proofs & 1M Generative Suite
```bash
python3 -O -B releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_INDEPENDENT_VERIFIER.py \
  --zip /tmp/aether_v63_rebuilt.zip \
  --hybrid-sig releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.hybrid_sig.json \
  --trust-anchor releases/aether-v6.3-anexelegktos/QUALIFICATION_ROOT_ANCHOR.json \
  --self-test --strict
python3 -O -B tools/aether_v6_3_metron_exelenchos.py
unshare -r -n python3 -O -B tools/aether_v6_3_apodeixis_vii.py
python3 -O -B tools/aether_v6_3_nemesis_polymorphia.py
unshare -r -n python3 -O -B tools/aether_v6_3_anastasis_vi.py --verify-network-denied
```
