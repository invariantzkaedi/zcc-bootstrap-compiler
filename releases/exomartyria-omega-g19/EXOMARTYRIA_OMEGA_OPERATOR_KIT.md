# EXOMARTYRIA Ω — External Operator Cold-Start Reproduction Kit (ZKAEDI AETHER v6.3.0 ANEXELEGKTOS Ω)

**Classification:** Detached Independent Qualification Handoff (`G19`)  
**Governing Rules:** `ZCC-EF-0`, `ZCC-EF-7` (`1.0.0`)  
**Required Evidence Tier for G19 Closure:** `E3` (Genuine Non-Author Third-Party Cold-Start Reproduction)

> [!IMPORTANT]
> **Security & Verify-Before-Execute Invariant:** Never trust an unauthenticated movable branch name, and never execute supplied repository scripts before verifying the pinned commit hash (`6db9916180dd9b3f565112c5622ca599a622ba28`), expected SHA-256 digests, standalone verifier hash, detached hybrid cryptographic signatures, and hosted SLSA build provenance attestation.
>
> **Note on Canonical Archive Storage:** The `7,209,927`-byte `ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip` binary is **not** committed directly inside Git commit `6db9916180dd9b3f565112c5622ca599a622ba28`; instead, Git stores the complete sealed inputs, `SHA256SUMS`, `.sha256`, `.hybrid_sig.json`, and deterministic ZIP builder (`tools/aether_v6_3_seal_and_zip.py --rebuild-only-zip`), allowing any stranger to reconstruct the exact byte-identical archive offline and verify it against the posted SLSA attestation and detached signatures.

---

## 1. Pinned Immutable Target Artifacts

| Artifact / Property | Exact Pinned Value (Frozen v6.3.0) |
| :--- | :--- |
| Authoritative Repository | `https://github.com/invariantzkaedi/zcc-bootstrap-compiler.git` |
| Pinned Frozen Commit SHA | `6db9916180dd9b3f565112c5622ca599a622ba28` (branch `aether/v6.3.0-anexelegktos`) |
| Detached Handoff Kit Branch | `exomartyria/v6.3.0-repro-challenge` (carries `post_ci_receipt.json` & `releases/exomartyria-omega-g19/`) |
| Reconstructed Canonical ZIP | `ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip` (`7,209,927` bytes, `413` entries, `412` root `SHA256SUMS`) |
| Canonical ZIP SHA-256 | `51bb863e49fea0ddc70195659588b9432733262f754138abc840f74788d4b5ba` |
| Canonical ZIP Hybrid Signature | `releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.hybrid_sig.json` (`15,044` B, SHA-256 `b1981022fc5b9c9a0c14cec20ad0d72e663c5698dcfed1395fe1c664d6a9119a`) |
| Post-CI Qualification Receipt | `releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.post_ci_receipt.json` (`3,519` B, SHA-256 `d1191533a25936905f3fdf876b2b4e159ecea38180380d5ae9bda9c8cdc33000`) |
| Post-CI Receipt Hybrid Signature | `releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.post_ci_receipt.json.hybrid_sig.json` (`18,221` B, SHA-256 `d1bd591eeb2bd2e14b4df7764876901b356ebf4a3b1ca9dab39aadc1cda979a7`) |
| Standalone Verifier | `releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_INDEPENDENT_VERIFIER.py` (`80,417` B, SHA-256 `c7103e76f04967abc0bf5cdde0e1f593a62569e2bab39f06cbdb0cce60bf632a`) |
| Qualification Root Anchor (NOT Production Root) | `releases/aether-v6.3-anexelegktos/QUALIFICATION_ROOT_ANCHOR.json` (`13,670` B, SHA-256 `d63b36027d2a70a28a463171ef642d36a956408b5f49751257de39ce84186709`) |
| Compiler Source Closure (`196` files) | `750b05b43cb0623e2eca0e7e13d45e5d50196e445df5f9766a77ed8a69adc1db` |
| Stage 2 / Stage 3 & GCC/Clang DDC Raw Assembly SHA-256 | `5489e5e852178cda3826295260fae0bb36b94c07eb80f229333284a30e52fee2` |
| Gate 2 Bidirectional Inter-Op Output | `100:2.5:9:28` |
| Hosted CI Run — `ZKAEDI AETHER v6.3.0 ANEXELEGKTOS OMEGA CI` | Run `47517898829`: `windows-verification` (`145667443813`, artifact `15931544176` `sha256:682350f1ddb02efea81456a6f72a0ebcfd0a7fd9854334b2c367aa53f681d0a2`), `offline-anastasis-ubuntu` (`145667443936`, artifact `15931549501` `sha256:10cd89afa0568ecd2ad160c240d560b993c601230fbbe110f944caff42c304e8`), `macos-arm64-polyglotta` (`145667444019`, artifact `15932085379` `sha256:14dc445869f11203280298ceb296e18ba0005ee3504c2dbb200d7c23503db10d`) |
| Hosted CI Run — `zkaedi-compiler-ci` | Run `47517898859`: `validate` (`145667443860`), `bootstrap-hash` (`145667444050`), `swarm-verify` (`145667444076`) |
| SLSA Build Provenance Signer Workflow | `invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/aether_v6_3_reusable_build.yml` (Rekor `2026-12-05T04:08:56-08:00`) |

---

## 2. Clean-Room Fourth Environment Prerequisites

Provision a fresh external environment (clean Linux `x86_64` VM, container, or bare-metal host) **without** access to the author's workstation, DPAPI vaults, or private keys:

- **Core tools:** `git`, `python3 >= 3.12`, `node >= 24.8.0` (required for native ML-DSA-65 verification), `gh` CLI (authenticated or anonymous network access to GitHub/Rekor for provenance step only)
- **Native compiler & formal verification stack (Linux):** `gcc`, `clang`, `make`, `wabt` (`wasm-validate`), `z3` (expect `4.13.x`; see `APORIA-VII-001`), `util-linux` (`unshare`)
- **Hash-pinned Python runtime dependencies:**
  ```bash
  python3 -m pip install --require-hashes --only-binary=:all: \
    -r releases/aether-v6.3-anexelegktos/requirements-wasmtime-multiplatform-lock.txt
  ```

---

## 3. Verify-Before-Execute 10-Step G19 Qualification Procedure

Execute steps 1 through 10 in order on a clean clone.

### Step 1 (`step_01_pin_commit`) — Pin Exact Frozen Commit
```bash
git clone https://github.com/invariantzkaedi/zcc-bootstrap-compiler.git aether-v63-repro
cd aether-v63-repro
git checkout --detach 6db9916180dd9b3f565112c5622ca599a622ba28
test "$(git rev-parse HEAD)" = "6db9916180dd9b3f565112c5622ca599a622ba28"

# Optional: fetch detached post-CI receipt + EXOMARTYRIA G19 kit into /tmp without mutating frozen tree
git show origin/exomartyria/v6.3.0-repro-challenge:releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.post_ci_receipt.json \
  > /tmp/post_ci_receipt.json
git archive origin/exomartyria/v6.3.0-repro-challenge releases/exomartyria-omega-g19 \
  | tar -x -C /tmp
```

### Step 2 (`step_02_verify_zip_digest`) — Verify Pre-Execution Digests & Verifier Source
Verify static digests of the tracked frozen files and fetched detached receipt via host OS `sha256sum` BEFORE running supplied code:
```bash
cat releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.sha256
sha256sum \
  releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.hybrid_sig.json \
  releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_INDEPENDENT_VERIFIER.py \
  releases/aether-v6.3-anexelegktos/QUALIFICATION_ROOT_ANCHOR.json \
  /tmp/post_ci_receipt.json
```
Confirm exact equality against Section 1 (`b1981022...`, `c7103e76...`, `d63b3602...`, `d1191533...`), and confirm `releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.sha256` states `51bb863e49fea0ddc70195659588b9432733262f754138abc840f74788d4b5ba  ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip`.

### Step 3 (`step_03_provision_fourth_env`) — Provision & Fingerprint 4th Independent Environment
```bash
uname -a
python3 --version
node --version
gcc --version | head -n 1
clang --version | head -n 1
z3 --version
python3 -m pip install --require-hashes --only-binary=:all: \
  -r releases/aether-v6.3-anexelegktos/requirements-wasmtime-multiplatform-lock.txt
```

### Step 4 (`step_04_authenticate_archive_413`) — Rebuild Canonical ZIP & Authenticate 413 Entries
Reconstruct the canonical `ZIP_STORED` archive from tracked Git sources and confirm byte-for-byte identity against the expected SHA-256:
```bash
python3 -O -B tools/aether_v6_3_seal_and_zip.py \
  --rebuild-only-zip /tmp/aether_v63_rebuilt.zip \
  --verify-against releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.sha256
test "$(sha256sum /tmp/aether_v63_rebuilt.zip | awk '{print $1}')" = "51bb863e49fea0ddc70195659588b9432733262f754138abc840f74788d4b5ba"
python3 -O -B -c "import zipfile; z=zipfile.ZipFile('/tmp/aether_v63_rebuilt.zip'); print('entries:', len(z.infolist()), 'badzip:', z.testzip())"
```
Expected: `entries: 413 badzip: None`.

### Step 5 (`step_05_verify_sigs_and_provenance`) — Verify Detached Signatures & SLSA Build Provenance
Verify the GitHub SLSA Build Provenance attestation + Sigstore Rekor log against your independently rebuilt ZIP, then verify the `2-of-3` hybrid (`ES256` + `ML-DSA-65`) quorum signatures:
```bash
gh attestation verify /tmp/aether_v63_rebuilt.zip \
  --repo invariantzkaedi/zcc-bootstrap-compiler \
  --signer-workflow invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/aether_v6_3_reusable_build.yml

python3 -O -B releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_INDEPENDENT_VERIFIER.py \
  --zip /tmp/aether_v63_rebuilt.zip \
  --hybrid-sig releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.hybrid_sig.json \
  --trust-anchor releases/aether-v6.3-anexelegktos/QUALIFICATION_ROOT_ANCHOR.json \
  --strict
```

### Step 6 (`step_06_offline_compiler_reconstruct`) — Offline Compiler Reconstruction
Run offline reconstruction inside a network-isolated user+network namespace (`unshare -r -n`) verifying network denial probes fail closed:
```bash
unshare -r -n python3 -O -B tools/aether_v6_3_anastasis_vi.py --verify-network-denied \
  --output /tmp/operator_anastasis6.json
```
Confirm `network_isolation_enforced: true`, `8/8` protected `.c` baselines intact, `196` closure files (`750b05b4...`), `7/7` prior `SHA256SUMS` (`v3.0..v6.2.0`), and `3` byte-identical `.wasm` outputs.

### Step 7 (`step_07_stage2_stage3_identity`) — Stage 2 / Stage 3 Self-Host & Inter-Op Identity
Inspect your freshly generated `/tmp/operator_anastasis6.json`:
```bash
python3 -O -B -c "import json; r=json.load(open('/tmp/operator_anastasis6.json')); print(r['reconstruction'])"
```
Expected: `selfhost_stage2_stage3_identical: True`, `ddc_gcc_clang_identical: True`, `ddc_raw_assembly_sha256 == "5489e5e852178cda3826295260fae0bb36b94c07eb80f229333284a30e52fee2"`, and `gate2_bidirectional_interop == "100:2.5:9:28"`.

### Step 8 (`step_08_standalone_formal_diff_adv`) — Standalone, Formal SMT, Differential & Adversarial Controls
Run the verification battery under `python3 -O -B`:
```bash
python3 -O -B releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_INDEPENDENT_VERIFIER.py \
  --zip /tmp/aether_v63_rebuilt.zip \
  --hybrid-sig releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.hybrid_sig.json \
  --trust-anchor releases/aether-v6.3-anexelegktos/QUALIFICATION_ROOT_ANCHOR.json \
  --self-test --strict

unshare -r -n python3 -O -B tools/aether_v6_3_apodeixis_vii.py --output /tmp/operator_apodeixis7.json
python3 -O -B tools/aether_v6_3_metron_exelenchos.py --out /tmp/operator_metron7.json
python3 -O -B tools/aether_v6_3_nemesis_polymorphia.py --output /tmp/operator_nemesis8.json
```
Expected: `27/27` archive/self-test controls `PASS`; `8/8` UNSAT + `8/8` SAT + `8/8` bridge; `10/10` EXELENCHOS + `1,200/1,200` Py/JS differential + `560` cartridge checks; `1,000,000` NEMESIS inputs with `0` false accepts, `2,000/2,000` DIAKRISIS positive controls, `10,000/10,000` holdout, `8/8` minimizer.

### Step 9 (`step_09_record_aporia_vii`) — Record Discrepancies Without Mutating Candidate
Confirm zero modifications to the frozen checkout (`git status --porcelain` is empty). Append any observed discrepancies, platform variances, or failures to `/tmp/releases/exomartyria-omega-g19/APORIA_VII_DISCREPANCY_LOG.json` under `external_operator_discrepancies`.

### Step 10 (`step_10_signed_receipt`) — Generate Independent Operator Keypair, Sign & Validate Receipt
On your clean external workstation (NOT the author's host):
```bash
# 1. Generate your independent Ed25519 keypair (or P-256 prime256v1 for ES256)
openssl genpkey -algorithm ED25519 -out /tmp/operator_ed25519.priv.pem
openssl pkey -in /tmp/operator_ed25519.priv.pem -pubout -out /tmp/operator_ed25519.pub.pem

# 2. Construct /tmp/g19_receipt.json matching /tmp/releases/exomartyria-omega-g19/EXOMARTYRIA_OMEGA_RECEIPT_SCHEMA.json

# 3. Sign canonical payload with domain prefix ZKAEDI-EXOMARTYRIA-OMEGA-G19-V1\n
python3 -O -B /tmp/releases/exomartyria-omega-g19/exomartyria_omega_verify_receipt.py --sign-helper \
  --receipt /tmp/g19_receipt.json \
  --operator-privkey /tmp/operator_ed25519.priv.pem \
  --algorithm ED25519 \
  --out-sig /tmp/g19_receipt.sig.json

# 4. Validate receipt against your independent public key and verify non-author separation
python3 -O -B /tmp/releases/exomartyria-omega-g19/exomartyria_omega_verify_receipt.py \
  --receipt /tmp/g19_receipt.json \
  --sig /tmp/g19_receipt.sig.json \
  --operator-pubkey /tmp/operator_ed25519.pub.pem \
  --author-anchor releases/aether-v6.3-anexelegktos/QUALIFICATION_ROOT_ANCHOR.json
```

---

## 4. Failure Classifications & Verdict Policy

| Verdict / Fault State | Meaning & Transition Rule |
| :--- | :--- |
| `NOT_EXECUTED_AWAITING_THIRD_PARTY` | Default author-side state prior to genuine external execution. `G19` **must remain** in this state on all author hosts. |
| `PASS` | Permitted ONLY when an independent operator completes Steps `1..10`, records `blocking_discrepancy_count == 0`, signs with a non-author public key, and passes `exomartyria_omega_verify_receipt.py`. |
| `DISCREPANCY_RECORDED` | Reproduction executed, but one or more divergences were logged in `APORIA_VII_DISCREPANCY_LOG.json`. `G19` does NOT promote to `PASS` if `blocking_discrepancy_count > 0`. |
| `FAIL` | Hard verification failure (`ERR_TARGET_MISMATCH`, `ERR_SIGNATURE_INVALID`, `ERR_SELF_CERTIFICATION_AUTHOR_KEY`, `ERR_CHECKLIST_INCOMPLETE`, `ERR_SCHEMA_VIOLATION`, `ERR_POLICY_PROMOTION_FORBIDDEN`, `ERR_TIMELINE_INVALID`, `ERR_BLOCKING_DISCREPANCIES`). |
| `INCONCLUSIVE` | Missing prerequisite tool or aborted external run before complete evidence could be gathered; names the exact missing evidence. |
| `BLOCKED_WITHHELD_RELEASE_AUTHORIZATION` | Mandatory permanent state for `G20` until separate physical HSM ceremony + explicit human promotion authorization. |
