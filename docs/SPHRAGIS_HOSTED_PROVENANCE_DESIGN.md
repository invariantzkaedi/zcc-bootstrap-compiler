# ZKAEDI SPHRAGIS Ω III (MARTYRIA) — Hosted Provenance & Attestation Design (`G05`)

**Status:** Reviewed Architecture Proposal — **HOSTED SIGNING NOT ACTIVATED**  
**Precondition for Activation:** Explicit repository-owner authorization to modify `.github/workflows/sandbox-pilot.yml` and provision production/OIDC trust anchors.

---

## 1. Privilege-Separated Two-Job Hosted Architecture

Hosted qualification separates untrusted compiled workload execution from signing and OIDC attestation permissions at the GitHub Actions job boundary:

```text
Job 1: sandbox-pilot-exec                     Job 2: sphragis-attest-and-sign (needs: sandbox-pilot-exec)
permissions:                                  permissions:
  contents: read                                contents: read
  actions: read                                 id-token: write       # GitHub OIDC -> Sigstore Fulcio
                                                attestations: write   # actions/attest-build-provenance
- Builds /app/zcc in hardened container
- Runs --network=none --read-only container   - NEVER executes generated C code or zcc payloads
- Host collector (`sphragis_evidence_collector`)
  observes steps, timing & artifact hashes    - Downloads Job 1 raw artifact bundle
- Uploads unsigned bundle (zero secrets)      - Emits SLSA v1.0 GitHub Artifact Attestation
                                              - Signs `manifest.json` v2 with Ed25519 KMS/HSM key (external secret)
```

### 1.1 Hard Isolation Invariants
1. **Job 1 (`sandbox-pilot-exec`) keeps zero credentials:** `id-token`, `attestations`, signing secrets, and Git write tokens MUST NOT exist in Job 1. Container flags (`--network=none --read-only --cap-drop=ALL --security-opt no-new-privileges --pids-limit=128 --memory=512m --cpus=1 --tmpfs /tmp:rw,nosuid,size=64m`) and the `10s` `fortify_policy.json` limit remain strictly unchanged.
2. **Host-Side Collector Boundary:** `sphragis_evidence_collector.py` runs outside the container on the GitHub-hosted runner, recording exit codes, wall-clock duration (`time.monotonic()`), stdout/stderr SHA-256 digests, and payload byte digests into `workflow_execution_receipt.json` (`zkaedi.sphragis.execution_receipt.v1`).
3. **Job 2 (`sphragis-attest-and-sign`) handles trust credentials only:** Runs under an approved protected GitHub Environment (where applicable), consumes immutable Job 1 outputs by digest, generates `provenance.intoto.json`, runs `actions/attest-build-provenance` (pinned by full 40-char commit SHA), and signs `manifest.json` (`key_class: "production"`, `non_production_key: false`) without executing compiled test binaries.

---

## 2. Trusted Workflow Identity & Pinning Rules

- **Allowed Source Repo:** `invariantzkaedi/zcc-bootstrap-compiler`
- **Trusted Signer Workflow Ref:** `invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/sandbox-pilot.yml@refs/heads/main` (or exact release tag ref)
- **OIDC Issuer:** `https://token.actions.githubusercontent.com`
- **SLSA Subject Binding:** Every artifact inside `release_artifacts/` (including `chimera_run_report.json`, `sandbox_attestation.json`, `zcc_container.sha256`, and `workflow_execution_receipt.json`) is passed by SHA-256 digest to `actions/attest-build-provenance` (`predicateType: https://slsa.dev/provenance/v1`), ensuring independent consumers verify BOTH Sigstore Rekor/OIDC provenance AND offline Ed25519 manifest integrity.

---

## 3. Independent Consumer Verification Procedure (Post-Activation)

Once hosted attestation is authorized and executed, an independent consumer verifies a downloaded release bundle using external trust policy (`acceptance_policy.json` in `hosted_operational` mode + `trust_roots.json`) in two explicit stages:

1. **Hosted GitHub / Sigstore Attestation:**
   ```bash
   gh attestation verify release_artifacts/provenance.intoto.json \
     --repo invariantzkaedi/zcc-bootstrap-compiler \
     --signer-workflow invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/sandbox-pilot.yml
   ```
2. **SPHRAGIS Standalone Independent Verifier:**
   ```bash
   python3 tools/sphragis_independent_verify.py \
     --bundle-dir release_artifacts \
     --trust-roots external/trust_roots.json \
     --acceptance-policy external/acceptance_policy.json
   ```

Until both steps succeed against an authorized hosted run, local offline verification MUST report `hosted_attestation: "NOT_EXECUTED_LOCAL_ONLY"` (and fail closed if `--acceptance-policy` specifies `mode: "hosted_operational"` or `require_hosted_attestation: true`).
