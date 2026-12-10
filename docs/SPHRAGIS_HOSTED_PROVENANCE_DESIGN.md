# ZKAEDI SPHRAGIS Ω IV (EPIPHANEIA) — Hosted Provenance & Authority-Separated Qualification Design

**Status:** Qualified Architecture & Non-Activated Workflow Preview — **HOSTED SIGNING NOT ACTIVATED**  
**Precondition for Activation:** Explicit repository-owner authorization to provision the `sphragis-release-attestation` protected environment, install or approve a `.github/workflows/` activation commit, and optionally provision KMS/environment Ed25519 signing keys.

---

## 1. Authority-Separated Three-Job Hosted Architecture

Hosted qualification separates untrusted workload execution, Sigstore/Ed25519 signing authority, and final independent acceptance across three isolated GitHub Actions jobs (`M-07`, `MT-01`..`MT-07`):

```text
Job I: execution-and-collection         Job II: authentication-authority            Job III: independent-acceptance
permissions:                            needs: [execution-and-collection]           needs: [execution-and-collection,
  contents: read                        environment: sphragis-release-attestation           authentication-authority]
                                        permissions:                                permissions:
- persist-credentials: false              contents: read                              contents: read
- Builds /app/zcc in hardened Docker      id-token: write                           attestations: read
- Runs --network=none --read-only         attestations: write
- Host `sphragis_evidence_collector.py` - NEVER executes untrusted C code           - Checks out TRUSTED verifier/policy
  records wall-clock + SHA-256 via      - Downloads Job I `release_artifacts`         revision (pinned main/release SHA,
  `run-step` & `finalize-receipt`       - Enumerates EVERY manifested file as         never unreviewed PR head)
- Sets `execution_origin`:                SLSA subject-digest input                 - Runs `gh attestation verify --format json`
  `"github_hosted_runner"`              - Runs `actions/attest-build-provenance`      over EVERY manifested subject via
- Uploads unsigned bundle                 (`predicateType: slsa.dev/provenance/v1`)   `sphragis_hosted_attestation_adapter.py`
  (`if-no-files-found: error`)          - Optional dual Ed25519 KMS/env signing     - Runs `sphragis_independent_verify.py`
                                          or `HOSTED_OIDC_ONLY` mode                  with `--hosted-attestation-receipt`
                                        - Uploads attested bundle                   - Requires `HOSTED_OPERATIONAL_AUTHENTICATED`
```

### 1.1 Hard Isolation & Supply-Chain Invariants
1. **Job I (`execution-and-collection`) holds zero trust credentials:** `id-token`, `attestations`, signing secrets, and Git write tokens MUST NOT exist in Job I. Container flags (`--network=none --read-only --cap-drop=ALL --security-opt no-new-privileges --pids-limit=128 --memory=512m --cpus=1 --tmpfs /tmp:rw,nosuid,size=64m`), `CHIMERA_WORKLOAD_PROFILE=ci_smoke`, and the `10s` `fortify_policy.json` limit remain strictly unchanged.
2. **Host-Side Collector (`sphragis_evidence_collector.py` v1.1.0):** Runs outside the container on the GitHub-hosted runner via `run-step` and `finalize-receipt`, streaming bounded pipes (`16 MiB` default per stream while hashing the full byte stream, resolving `MT-04`), recording `execution_context` (`execution_origin="github_hosted_runner"`, runner/workflow metadata, `MT-01`), and producing `workflow_execution_receipt.json` (`zkaedi.sphragis.execution_receipt.v1`).
3. **Commit-Pinned Action References (`M-03`, Verified Live on GitHub):**
   - `actions/checkout@v4.2.2` -> `11bd71901bbe5b1630ceea73d27597364c9af683`
   - `actions/upload-artifact@v4.6.2` -> `ea165f8d65b6e75b540449e92b4886f43607fa02` (`if-no-files-found: error`, `M-06`)
   - `actions/download-artifact@v4.2.1` -> `95815c38cf2ff2164869cbab79da8d1f422bc89e`
   - `actions/attest-build-provenance@v2.2.3` -> `c074443f1aee8d4aeeae555aebba3282517141b2`
4. **Protected Environment Gate:** Job II targets `sphragis-release-attestation`. Live repository inspection confirms only an unprotected `copilot` environment currently exists on `invariantzkaedi/zcc-bootstrap-compiler`; provisioning `sphragis-release-attestation` (with required reviewers and branch/tag policy) is a mandatory pre-activation gate.
5. **Dual Mode or `HOSTED_OIDC_ONLY` Signing (`M-04`):** When a production Ed25519 key is provisioned inside the protected environment, Job II produces BOTH GitHub Sigstore OIDC SLSA v1.0 provenance AND an Ed25519 signature over `manifest.json`. When permanent repository Ed25519 keys are intentionally omitted, Job II operates in `HOSTED_OIDC_ONLY` mode (`--allow-hosted-oidc-only`), binding every manifested artifact to ephemeral Sigstore OIDC certificates without relying on long-lived static signing secrets.
6. **Trusted Verifier & Policy Pinning (`M-07`, `MT-06`):** Job III checks out the verifier (`tools/sphragis_independent_verify.py`), adapter (`tools/sphragis_hosted_attestation_adapter.py`), and external trust/acceptance policy from a trusted pinned revision (`main` or protected release ref) rather than unreviewed PR code, and records `verifier_self_sha256`, `acceptance_policy_sha256`, `trust_roots_sha256`, and `hosted_attestation_receipt_sha256` in verdict schema `v4`.

---

## 2. Trusted Workflow Identity & Complete Subject Binding

- **Allowed Source Repo:** `invariantzkaedi/zcc-bootstrap-compiler`
- **Trusted Signer Workflow Ref:** `invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/sandbox-pilot.yml@refs/heads/main` (or exact release tag ref)
- **OIDC Issuer:** `https://token.actions.githubusercontent.com`
- **Predicate Type:** `https://slsa.dev/provenance/v1`
- **Complete Bundle Subject Coverage (`M-05`):** Every artifact listed in `manifest.json` (`chimera_run_report.json`, `sandbox_attestation.json`, `zcc_container.sha256`, `workflow_execution_receipt.json`, `provenance.intoto.json`, etc.) MUST be passed by SHA-256 digest to `actions/attest-build-provenance` and independently checked in `sphragis_hosted_attestation_adapter.py`. Missing attestation coverage on any manifested artifact fails verification (`M05_INCOMPLETE_HOSTED_ATTESTATION_SUBJECTS`).
- **Execution Origin Enforcement (`MT-05`):** Under `hosted_operational` mode, `workflow_execution_receipt.json` MUST carry `execution_context.execution_origin == "github_hosted_runner"`; synthetic `"local_fixture"` bundles are strictly rejected (`MT05_LOCAL_FIXTURE_CANNOT_SATISFY_HOSTED_POLICY`).

---

## 3. Independent Consumer Verification Procedure (Post-Activation)

An independent consumer verifying a downloaded hosted bundle uses two structured stages (no synthetic bypasses):

1. **Verify Hosted GitHub / Sigstore Attestations Across Every Manifested Subject (`M-02`, `MT-02`):**
   ```bash
   python3 tools/sphragis_hosted_attestation_adapter.py \
     --bundle-dir release_artifacts \
     --repo invariantzkaedi/zcc-bootstrap-compiler \
     --commit <EXACT_COMMIT_SHA> \
     --signer-workflow invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/sandbox-pilot.yml \
     --out release_artifacts/hosted_attestation_receipt.json
   ```
2. **Execute SPHRAGIS Standalone Independent Verifier (`v4` schema):**
   ```bash
   python3 tools/sphragis_independent_verify.py \
     --bundle-dir release_artifacts \
     --trust-roots external/trust_roots.json \
     --acceptance-policy external/acceptance_policy.json \
     --hosted-attestation-receipt release_artifacts/hosted_attestation_receipt.json \
     --allow-hosted-oidc-only
   ```
   *(Omit `--allow-hosted-oidc-only` when enforcing mandatory dual Ed25519 KMS/production signatures alongside GitHub OIDC SLSA provenance.)*

Until an authorized hosted workflow executes on GitHub-hosted runners and emits verifiable Sigstore OIDC attestations, offline local verification remains bounded to `LOCAL_OPERATIONAL_AUTHENTICATED` (or `NOT_EXECUTED_LOCAL_ONLY` for hosted provenance) and fails closed if `hosted_operational` policy is enforced without an authentic hosted execution receipt and full-subject `gh attestation verify` receipt.
