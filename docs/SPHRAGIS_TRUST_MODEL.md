# ZKAEDI SPHRAGIS Ω I — Trust Model & Build Provenance Specification

**Status:** Local Qualification Architecture (Hosted Signing & SLSA Certification Not Activated)  
**Frozen AION Baseline:** `9129ab54d6007c62cb624096894db2468a5f7e7b` (`AION_METRON_MAIN_OPERATIONALLY_QUALIFIED`)

---

## 1. G01 — Trust Actors, Credential Boundaries & Fail-Closed Guarantees

SPHRAGIS separates operational execution, cryptographic authentication, and independent verification into four distinct roles so that compromise of an untrusted compilation workload cannot forge evidence authority:

| Actor | Responsibility | Privilege / Credential Boundary | Cannot Do |
| :--- | :--- | :--- | :--- |
| **Workload Runner (Untrusted Container)** | Executes `zcc` + `voxel_graveyard` (`ci_smoke` / `extended`) inside hardened container (`--network=none --read-only --cap-drop=ALL --security-opt no-new-privileges --pids-limit=128 --memory=512m --cpus=1 --tmpfs /tmp:rw,nosuid,size=64m`). | **Zero** signing keys, **zero** GitHub tokens, **zero** network egress. Writes unsigned JSON payloads only into mounted scratch. | Cannot sign manifests, access host credentials, or alter `fortify_policy.json`. |
| **Trusted Producer / Signing Authority** | Collects immutable payload hashes + `zcc_container.sha256` + host/container metadata, emits `provenance.intoto.json`, hashes `manifest.json` (`version: 2`), and signs canonical digest with Ed25519 key held **outside** the repository, container, and artifact bundle. | Holds temporary access to an authorized Ed25519 private key in a privileged signing boundary (or KMS / hardware token / OIDC identity in future hosted mode). | Never embeds private keys inside Git or bundles; never asserts its own public key inside the bundle as a trust anchor. |
| **Independent Verifier (`tools/sphragis_independent_verify.py`)** | Zero-producer-import standalone CLI tool. Accepts bundle directory, **externally supplied** `trust_roots.json`, and caller-expected provenance context (`--expected-repo`, `--expected-commit`, `--expected-workload-contract`, `--expected-zcc-sha256`). | Read-only access to bundle + external operator-managed `trust_roots.json`. Fails closed on any ambiguity. | Cannot trust public keys embedded in `manifest.json` or `manifest.sig.json`; never imports producer code (`sign_release_artifacts.py`, `sphragis_provenance.py`). |
| **Artifact Consumer / Reviewer** | Pins trusted public keys (`key_id`, `allowed_repositories`, lifecycle validity) independently of the artifact source before evaluating terminal verdicts. | Controls `trust_roots.json` and expected CI commit/repo/binary context. | Never equates `CONTENT_INTEGRITY_PASS` or `AUTHENTICATED_PROVENANCE_PASS` with compiler soundness or bit-for-bit reproducible builds. |

### 1.1 External Trust Anchor Invariant
- A public key or trust policy stored inside `release_artifacts/` (`manifest.json`, `manifest.sig.json`, `trust_roots.json`, or `.pem`/`.pub` files) **MUST NOT** establish signing authority.
- The independent verifier enforces that `--trust-roots` resolves outside `--bundle-dir` and rejects any manifest or signature envelope that embeds `public_key` / `public_key_pem` claims.

---

## 2. G02 — Authenticated Manifest v2 Contract & Metadata Semantics (`AK-03`, `AK-06`)

- **Layer I (Content Integrity — Preserved):**
  - `manifest.json` (`version: 2`, strict integer) records sorted `artifacts` (`path`, `sha256`) covering every file in `release_artifacts/` except `manifest.json` and `manifest.sig.json`.
  - `provenance.intoto.json` IS included in `artifacts` and covered by `bundle_hash = "sha256:" + sha256(json.dumps(artifacts, sort_keys=True))`.
  - `excluded_from_bundle_hash` MUST equal `["release_artifacts/manifest.json", "release_artifacts/manifest.sig.json"]`.
  - Symlinks (including intermediate directory components), `..` traversal, backslashes, duplicate artifact entries, unlisted files, and any `BEGIN * PRIVATE KEY` PEM headers inside bundles are rejected fail-closed (`AK-07`).
- **Layer II (Cryptographic Authentication & Metadata Semantics):**
  - **Signed / Authenticated Authorization Fields (inside `manifest.json`):** `version`, `schema`, `bundle_hash`, `signing_algorithm`, `key_id`, `key_class` (`"non_production"` | `"production"`), `non_production_key` (strict `bool`), `signed_at_utc`, `provenance_path`, `provenance_sha256`, `excluded_from_bundle_hash`, `artifacts`.
  - **Externally Anchored Trust-Root Fields (inside external `trust_roots.json`):** `key_id`, `public_key_pem`, `status`, `not_before_utc`, `not_after_utc`, `allowed_repositories`, `non_production_allowed` / `key_class`, and optional `revoked_at_utc`/`revocation_reason`. Verifier enforces consistency between external trust-root `key_class` and signed `manifest.json` `key_class`.
  - **Informational Unauthenticated Transport Fields (inside `manifest.sig.json["informational"]`):** `manifest_path`, `crypto_backend`, `crypto_version`. Recorded by the verifier as informational metadata only; MUST NEVER control authorization decisions.
  - **Strict Validation Contract (`AK-06`):** Reject duplicate JSON object keys, `NaN`/`Infinity`, missing/boolean `version`, unexpected top-level keys, control JSON > `1 MiB`, artifact > `64 MiB`, and bundle file counts > `256`.
  - Uses standard cryptographic implementations only (`PyCA cryptography` Ed25519 and/or OpenSSL `pkeyutl -sign/-verify -rawin`); zero custom cryptographic primitives.
- **Layer III (Legacy Compatibility — G07):**
  - Historical AION v1 manifests (`version: 1`, unkeyed SHA-256 only) are rejected by default under strict verification (`REJECTED_LEGACY_UNAUTHENTICATED`).
  - With explicit `--allow-legacy-unauthenticated`, the verifier checks v1 content integrity and emits `CONTENT_INTEGRITY_ONLY_LEGACY_UNAUTHENTICATED` (`cryptographic_authentication: "UNAUTHENTICATED_LEGACY"`, `build_provenance: "UNAUTHENTICATED_LEGACY"`), never certifying legacy bundles as authenticated.

---

## 3. G03 — Build Provenance (`in-toto` v1 / SLSA v1.0) & Evidence Reconciliation (`AK-04`, `AK-05`)

- **Three-Way Evidence Separation:** The independent verifier separates `caller_expected_context` (`--expected-repo`, `--expected-commit`, `--expected-workload-contract`, `--expected-zcc-sha256`, `--expected-observations`, `--expected-workflows`), `signed_provenance_assertions` (`provenance.intoto.json`), and `observed_execution_evidence` (manifested bundle payloads).
- **`--provenance-mode operational` (Default Strict Mode):** Requires all four observed execution files inside `manifest["artifacts"]`:
  1. `chimera_run_report.json`: `status == "ok"`, `sandbox_mode is True`, matching `workload_contract_id` & `policy_hash`, positive finite per-execution `wall_time_s <= max_runtime_seconds` (`F02`), and explicit non-duplicate `observations`/`observation_ids` matching expected observations (`F04`, never count-only).
  2. `sandbox_attestation.json`: `status == "ok"`, `sandbox_mode is True`, `network_probe_performed is True`, `network_reachable is False`, `secrets_detected is False`, `local_network_override_used is False`, `policy_hash` match, and `compiler_provenance.compiler_sha256` reconciled directly against `provenance.intoto.json`'s `reference_compiler` (`gcc`).
  3. `zcc_container.sha256`: parsed strictly (`<64-hex>  <path>`) and reconciled directly against BOTH `provenance.intoto.json`'s `executing_compiler` (`zcc`) AND `--expected-zcc-sha256`, while proving `zcc_sha256 != gcc_sha256` (`AK-05` + `F03`).
  4. `workflow_execution_receipt.json`: `executed_workflows` records with `status == "ok"`, zero duplicates, and exact set equality against BOTH `--expected-workflows` and `provenance.intoto.json` `expected_workflows` (`AK-04` + `F04`).
- **`--provenance-mode generic`:** Permits bundles containing generic subjects without the four operational execution files, while explicitly setting `mandatory_gates["observed_operational_evidence_f02_f04"] = "NOT_APPLICABLE_GENERIC_MODE"` and `operational_qualification_claimed = False`.

### 3.1 Provenance Statement Schema (`provenance.intoto.json`)
Provenance uses the standard `https://in-toto.io/Statement/v1` envelope with `predicateType: "https://slsa.dev/provenance/v1"`:
1. **`subject`**: Sorted list of `{ "name": ..., "digest": { "sha256": "<64-hex>" } }` covering all non-provenance artifacts in the bundle.
2. **`predicate.buildDefinition.externalParameters`**:
   - `repository` (e.g. `invariantzkaedi/zcc-bootstrap-compiler`)
   - `source_commit` (40-hex Git SHA)
   - `git_ref`
   - `workload_profile` (`ci_smoke` | `extended`) and `workload_contract_id` (`voxel-graveyard-ci-smoke-4pass-v1` | `voxel-graveyard-extended-7pass-v1`)
   - `evidence_classification`
   - `policy_hash` (`sha256:...` for `fortify_policy.json`) and `max_runtime_seconds` (`10.0`)
   - `expected_observations` and `expected_workflows` (complete expected identity sets per AION Finding `F04`, never count-only)
3. **`predicate.buildDefinition.resolvedDependencies`** (Closing AION Finding `F03`):
   - **Executing Compiler (`role: "executing_compiler"`):** `name: "zcc"`, `path` (e.g. `/app/zcc`), `digest.sha256` from `zcc_container.sha256` (distinct from host `gcc`).
   - **Reference Compiler (`role: "reference_compiler"`):** `name: "gcc"`, `path`, `version`, `digest.sha256` from `sandbox_attestation.json` (verifier enforces `executing_compiler.sha256 != reference_compiler.sha256`).
   - **Runtime Policy (`role: "runtime_policy"`):** `fortify_policy.json` digest.
4. **Raw Timing Verification (Closing AION Finding `F02`):**
   - Verifier independently recomputes `0 < wall_time_s <= max_runtime_seconds` from raw timing records in `chimera_run_report.json` rather than trusting `within_10s_policy_budget` booleans.

### 3.2 Evaluation of GitHub Artifact Attestations & Privilege Separation
- **Recommended Hosted Architecture (Not Activated in SPHRAGIS Ω I):**
  1. **Job 1 (`sandbox-pilot` — Unprivileged Execution):** Retains `permissions: contents: read, actions: read`, builds/runs hardened offline container (`--network=none --read-only`), produces immutable JSON artifacts + `zcc_container.sha256`, and uploads raw unsigned outputs as a workflow artifact.
  2. **Job 2 (`attest-and-sign` — Isolated Signing Gate, `needs: sandbox-pilot`):** Checks out nothing untrusted (or runs strictly without generated binaries), downloads Job 1 outputs, runs Ed25519 manifest signing (via external KMS/OIDC or repository-scoped signing secret) AND/OR `actions/attest-build-provenance` (`id-token: write`, `attestations: write`) emitting Sigstore Fulcio/Rekor OIDC-bound SLSA provenance verifiable with `gh attestation verify`.
- **Why Signing Must Stay Outside Job 1 Containers:** Placing signing keys or `id-token: write` inside an execution environment that runs compiled C workloads violates least privilege and invites credential exfiltration if container isolation ever fails.
- **Explicit Scope Boundaries:**
  - `SPHRAGIS Ω I` validates local offline Ed25519 signing + `in-toto`/SLSA v1.0 provenance structure using non-production keys.
  - **Not claimed in SPHRAGIS Ω I:** SLSA Build Level certification, hosted OIDC/Sigstore verification execution, compiler correctness proof, or bit-for-bit reproducibility (reserved for `ISOMORPHIA`).
