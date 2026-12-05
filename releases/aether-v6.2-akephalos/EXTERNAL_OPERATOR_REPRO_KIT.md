# External Operator Cold-Start Reproduction Kit (AKEPHALOS OMEGA v6.2.0)

**Important Security Practice:** NEVER check out an unauthenticated movable branch name (`aether/...`) blindly for reproduction. Pin your checkout to the **exact commit SHA** bound inside the detached `ZKAEDI_AETHER_V6_2_AKEPHALOS.zip.post_ci_receipt.json` (and independently verify its `.hybrid_sig.json` + SLSA provenance first).

## Prerequisites
- `git`, `python3` (3.12+), `node` (**>= 24.8.0** for native ML-DSA-65 context support, or POSIX OpenSSL `>= 3.5.0`), `gh` CLI; and on Linux `gcc`, `clang`, `make`, `wabt`, `unshare`.
- Optional pinned Wasmtime wheels: `pip install --require-hashes --only-binary=:all: -r releases/aether-v6.2-akephalos/requirements-wasmtime-multiplatform-lock.txt`.

## Step 1 — Pin Exact Verified Commit from Post-CI Receipt
Extract `commit_sha` and `archive_sha256` from the signed detached receipt `releases/ZKAEDI_AETHER_V6_2_AKEPHALOS.zip.post_ci_receipt.json`:
```bash
git clone https://github.com/invariantzkaedi/zcc-bootstrap-compiler.git
cd zcc-bootstrap-compiler
git checkout <EXACT_COMMIT_SHA_FROM_POST_CI_RECEIPT>
```

## Step 2 — Reproduce Byte-Identical Unsigned Release Archive & Verify SLSA Provenance
```bash
python3 -O -B tools/aether_v6_2_seal_and_zip.py --rebuild-only-zip /tmp/aether_v62_rebuilt.zip
sha256sum /tmp/aether_v62_rebuilt.zip
gh attestation verify /tmp/aether_v62_rebuilt.zip \
  --repo invariantzkaedi/zcc-bootstrap-compiler \
  --signer-workflow invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/aether_v6_2_reusable_build.yml
```

## Step 3 — Run Externally Pinned `ALETHEIA V`, `METRON VI`, `ISOMORPHIA`, `APODEIXIS VI` & `NEMESIS VI/VII`
```bash
python3 -O -B releases/aether-v6.2-akephalos/AKEPHALOS_INDEPENDENT_VERIFIER.py \
  --zip /tmp/aether_v62_rebuilt.zip \
  --hybrid-sig releases/ZKAEDI_AETHER_V6_2_AKEPHALOS.zip.hybrid_sig.json \
  --trust-anchor releases/aether-v6.2-akephalos/QUALIFICATION_ROOT_ANCHOR.json \
  --self-test --strict
python3 -O -B tools/aether_v6_2_metron_isomorphia.py
python3 -O -B tools/aether_v6_2_nemesis_apodeixis.py
```

## Step 4 — Clean-Room Offline Compiler & Bootstrap Verification (Linux)
```bash
unshare -r -n python3 -O -B tools/aether_v6_2_autogenesis_v.py --verify-network-denied
python3 -O -B tools/aether_v6_2_orthotes_v.py
```
