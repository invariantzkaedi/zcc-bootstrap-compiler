# ZKAEDI SPHRAGIS Ω IV (EPIPHANEIA) — Hosted Provenance & Authority-Separated Qualification Design (`G06` Reconciled)

**Status:** Qualified Pre-Activation Architecture & `HOSTED_OIDC_ONLY` Design — **HOSTED SIGNING NOT ACTIVATED**  
**Selected Signing Mode:** `HOSTED_OIDC_ONLY` (ephemeral GitHub Sigstore OIDC certificates only; zero permanent repository Ed25519 private keys provisioned)  
**Precondition for Activation:** Explicit repository-owner authorization to provision the protected `sphragis-release-attestation` environment, pin an immutable `TRUSTED_VERIFIER_SHA` in Job III, and activate a `.github/workflows/` file.

---

## 1. Authority-Separated Three-Job Hosted Architecture

Hosted qualification separates untrusted workload execution, Sigstore OIDC attestation authority, and final independent acceptance across three isolated GitHub Actions jobs (`M-07`, `MT-01`..`MT-07`, `EP-01`..`EP-05`):

```text
Job I: execution-and-collection         Job II: authentication-authority            Job III: independent-acceptance
permissions:                            needs: [execution-and-collection]           needs: [execution-and-collection,
  contents: read                        environment: sphragis-release-attestation           authentication-authority]
                                        permissions:                                permissions:
- persist-credentials: false              contents: read                              contents: read
- Builds & inspects `chimera-sandbox`     id-token: write                           run:
  (`zcc_container.sha256` from `/app/zcc`)attestations: write                       - Checks out immutable pinned commit
- Runs hardened `--network=none`                                                      `TRUSTED_VERIFIER_SHA` (no mutable ref)
  container mounting `/app/scratch:rw`  - NEVER executes untrusted C code           - Downloads `sphragis-attested-bundle`
  (`voxel-graveyard-ci-smoke-4pass-v1`) - Generates `provenance.intoto.json` &        - Emits external `acceptance_policy.json`
- Runs Stage B `sandbox_attestation.py`   `HOSTED_OIDC_ONLY` `manifest.json`        - Calls `sphragis_independent_verify.py`
- Host collector records timings +        (`key_id: "oidc:sigstore"`)                 with `--verify-hosted-attestations-live`
  `execution_origin=github_hosted_runner` - Enumerates EVERY artifact PLUS              AND `--allow-hosted-oidc-only`
- Uploads unsigned bundle                 `release_artifacts/manifest.json` in      - Directly runs `gh attestation verify`
  (`if-no-files-found: error`)            `subjects.sha256` (`EP-02`)                 over every artifact AND `manifest.json`
                                        - Emits SLSA v1.0 attestation               - Enforces `HOSTED_OPERATIONAL_AUTHENTICATED`
```

### 1.1 Hard Isolation, Contract & Trust Invariants (`EP-01`..`EP-05`)
1. **Job I (`execution-and-collection`) holds zero credentials (`G06.5`):** `id-token`, `attestations`, signing secrets, and Git write tokens MUST NOT exist in Job I. Hardened container flags (`--network=none --read-only --cap-drop=ALL --security-opt no-new-privileges --pids-limit=128 --memory=512m --cpus=1 --tmpfs /tmp:rw,nosuid,size=64m`), the `10s` `fortify_policy.json` runtime allowance, and exact `sandbox-pilot.yml` mounts (`/app/zcc`, `-v "$PWD/release_artifacts:/app/scratch:rw"`, `"voxel-graveyard-ci-smoke-4pass-v1"`) remain strictly unchanged (`EP-04`).
2. **Host-Side Collector Boundary (`sphragis_evidence_collector.py` v1.1.0):** Executes outside the container on the runner via `run-step` and `finalize-receipt`, hashing full streams with bounded `16 MiB` memory buffers (`MT-04`) and recording `execution_context.execution_origin="github_hosted_runner"` (`MT-01`/`MT-05`).
3. **Commit-Pinned Action References (`M-03`, Verified Live on GitHub):**
   - `actions/checkout@v4.2.2` -> `11bd71901bbe5b1630ceea73d27597364c9af683`
   - `actions/setup-python@v5.6.0` -> `a26af69be951a213d495a4c3e4e4022e16d87065`
   - `actions/upload-artifact@v4.6.2` -> `ea165f8d65b6e75b540449e92b4886f43607fa02` (`if-no-files-found: error`, `M-06`)
   - `actions/download-artifact@v4.2.1` -> `95815c38cf2ff2164869cbab79da8d1f422bc89e`
   - `actions/attest-build-provenance@v2.2.3` -> `c074443f1aee8d4aeeae555aebba3282517141b2`
4. **`HOSTED_OIDC_ONLY` & Complete Authoritative Manifest Binding (`EP-02`, Decision G06):** Permanent repository Ed25519 keys are NOT provisioned. Job II runs `sphragis_provenance.generate_hosted_oidc_only_bundle(...)` (`signing_algorithm: "HOSTED_OIDC_ONLY"`, `key_id: "oidc:sigstore"`, `key_class: "hosted_oidc"`), then builds `subjects.sha256` over **every** manifested artifact **plus `release_artifacts/manifest.json` itself**, ensuring the authoritative manifest cannot be substituted after signing.
5. **Direct Cryptographic Verification in Job III (`EP-01`, `EP-03`, `EP-05`):** Job III checks out an immutable pinned commit SHA (`TRUSTED_VERIFIER_SHA`), constructs an external `acceptance_policy.json` (outside `release_artifacts/`) binding `repository`, `source_commit`, `expected_workflow_ref`, `policy_hash`, `executing_zcc_sha256`, `workload_contract_id`, `expected_observations`, and `expected_workflows`, and executes `sphragis_independent_verify.py --verify-hosted-attestations-live --allow-hosted-oidc-only`. Inside the verifier itself (`ZCC-EF-0`, zero repo imports), every manifested subject plus `manifest.json` is verified directly via `gh attestation verify --format json` requiring exact repository URI equality (`https://github.com/<owner>/<repo>`), exact source commit SHA, exact signer workflow ref, GitHub OIDC issuer, and SLSA v1.0 predicate type.
6. **Strict Synthetic-vs-Genuine Verdict Separation (`EP-01`, `EP-05`):** Passing an unauthenticated `--hosted-attestation-receipt` fails closed (`EP01_UNAUTHENTICATED_HOSTED_RECEIPT_REJECTED`) unless `--allow-synthetic-hosted-receipt-fixture` is supplied explicitly for offline testing. Even with that flag, the verifier emits `SYNTHETIC_FIXTURE_PASS_NOT_HOSTED_AUTHENTICATED` / `SYNTHETIC_HOSTED_FIXTURE_ACCEPTED_NOT_AUTHENTICATED` with `hosted_cryptographic_verification: "NOT_EXECUTED_SYNTHETIC_FIXTURE"` — **never** `AUTHENTICATED_PROVENANCE_PASS` or `HOSTED_OPERATIONAL_AUTHENTICATED`.

---

## 2. Independent Consumer Verification Procedure (Post-Activation)

After owner authorization, protected environment provisioning, and an authorized hosted workflow run:

```bash
python3 tools/sphragis_independent_verify.py \
  --bundle-dir release_artifacts \
  --acceptance-policy external/acceptance_policy.json \
  --verify-hosted-attestations-live \
  --allow-hosted-oidc-only \
  --sigstore-bundle external/sigstore.bundle \
  --provenance-mode operational
```

Only live `gh attestation verify` verification covering every manifested artifact **and** `release_artifacts/manifest.json` yields:
- `overall_verdict`: `"AUTHENTICATED_PROVENANCE_PASS"`
- `qualification_verdict`: `"HOSTED_OPERATIONAL_AUTHENTICATED"`
- `hosted_verification_source`: `"direct_gh_sigstore_verify"`
- `hosted_cryptographic_verification`: `"PASS"`
