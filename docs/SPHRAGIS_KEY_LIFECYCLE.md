# ZKAEDI SPHRAGIS Ω I — Ed25519 Key Lifecycle & Offline Verification Policy (`G06`)

**Status:** Policy & Non-Production Qualification Standard (Zero Production Keys Provisioned)

---

## 1. Key Format & Canonical Key Identity

- **Algorithm:** Ed25519 (`RFC 8032`, deterministic PureEdDSA over Curve25519).
- **Private Key Format:** PKCS#8 PEM (`-----BEGIN PRIVATE KEY-----`), generated via `PyCA cryptography` or `OpenSSL >= 3.0` (`openssl genpkey -algorithm Ed25519`), `chmod 0600` (`go-rwx`).
- **Public Key Format:** SubjectPublicKeyInfo (SPKI) X.509 PEM (`-----BEGIN PUBLIC KEY-----`).
- **Canonical Key Identifier:**
  `key_id = "ed25519:sha256:" + sha256(spki_der_bytes).hexdigest()`
  The independent verifier recomputes `key_id` directly from the trusted SPKI DER bytes inside external `trust_roots.json` and rejects any entry whose `key_id` does not match its `public_key_pem`.

---

## 2. Custody & Forbidden Storage Boundaries (`AK-07`)

1. Private keys **MUST NEVER** be committed to Git, stored inside working trees, embedded inside container images, passed via environment logs, or placed inside `release_artifacts/` or sealed evidence bundles.
2. On POSIX hosts, external private key files MUST satisfy restrictive file permissions (`mode & 0o077 == 0`, e.g., `chmod 0600`) and zero symlink components along the key path. Temporary private keys written for OpenSSL invocation are created atomically with `0o600` (`O_CREAT | O_EXCL`) and overwritten with zeros prior to unlinking.
3. Independent verification reads all bundle inputs as a bounded single-pass immutable snapshot and rejects `--json-out` paths resolving inside `--bundle-dir` so verification never mutates its own inputs.
4. During local qualification (`SPHRAGIS Ω I` / `Ω II`), **non-production ephemeral keys only** (`key_class = "non_production"`, authenticated inside signed `manifest.json`) are generated in OS temporary storage outside the repository and deleted immediately after signing and fixture creation.
5. Producer scripts (`sign_release_artifacts.py` / `sphragis_provenance.py`) enforce fail-closed path and PEM guards rejecting private keys inside the repository or bundle directory and scanning bundle payloads to reject accidental `BEGIN * PRIVATE KEY` inclusion.

---

## 3. Lifecycle States, Rotation & Revocation

Each entry in `trust_roots.json` (`schema: "zkaedi.sphragis.trust-roots.v1"`) declares:
- `key_id`, `public_key_pem`, `status` (`"active"` | `"rotated"` | `"revoked"`)
- `not_before_utc`, `not_after_utc` (explicit ISO-8601 UTC validity window)
- `revoked_at_utc` (required if `status == "revoked"`)
- `allowed_repositories` (explicit repository allowlist, e.g. `["invariantzkaedi/zcc-bootstrap-compiler"]`)
- `non_production_allowed` (boolean; production verifiers MUST omit `--allow-non-production-keys`)

### 3.1 Planned Rotation
1. Generate a new keypair `K_new` outside all repositories/bundles and add `K_new` to consumers' external `trust_roots.json` with `status: "active"` and an overlapping `[not_before_utc, not_after_utc]` window before retiring `K_old`.
2. Switch the signing authority to `K_new`.
3. Demote `K_old` in `trust_roots.json` from `"active"` to `"rotated"` (retaining `K_old`'s public key and closed historical `[not_before_utc, not_after_utc]` window).
4. Historical bundles signed by `K_old` whose asserted `signed_at_utc` falls inside `[K_old.not_before_utc, K_old.not_after_utc]` remain verifiable if no compromise occurred (subject to the offline trusted-time limitation in Section 5). New signatures (`signed_at_utc > K_old.not_after_utc`) or `active` verification past `reference_time_utc > not_after_utc` fail closed.

### 3.2 Emergency Revocation & Recovery
1. Immediately transition `K_compromised` in `trust_roots.json` to `status: "revoked"` with `revoked_at_utc` and `revocation_reason`.
2. Any artifact signed by a `"revoked"` key **fails verification unconditionally** (`KEY_REVOKED`) in strict independent verification, even if its signature mathematics still validate.
3. Re-generate `K_replacement`, re-run clean CI qualification from an audited commit, re-sign fresh outputs, and distribute updated `trust_roots.json` out-of-band.

---

## 4. Historical Artifact Verification (`G07`)

- **AION v1 Checksum Manifests (2026-12 pre-SPHRAGIS baseline, e.g., Sandbox `#245`):** Carry `version: 1` SHA-256 manifests without Ed25519 signatures or SLSA provenance. They remain inspectable ONLY with explicit `--allow-legacy-unauthenticated`, producing `CONTENT_INTEGRITY_ONLY_LEGACY_UNAUTHENTICATED` (`cryptographic_authentication: "UNAUTHENTICATED_LEGACY"`). They MUST NEVER be back-dated or retroactively signed as originating from a key minted later.

---

## 5. Trusted-Time Assumptions & Offline Limitations

- In **pure offline verification** (no RFC 3161 trusted timestamp authority or append-only transparency log such as Sigstore Rekor), `signed_at_utc` inside `manifest.json` / `manifest.sig.json` is **signer-asserted metadata**, not independently time-attested.
- Therefore:
  1. An active-key check also validates `reference_time_utc` (verification host UTC time or explicit `--reference-time-utc`) is within `[not_before_utc, not_after_utc]` when verifying active keys, and rejects future-dated signatures (`signed_at_utc > reference_time_utc + 300s`).
  2. When verifying a `rotated` key offline, validity inside `[not_before_utc, not_after_utc]` assumes `K_old` was retired normally without key compromise; compromise back-dating can only be fully ruled out once an external timestamping / Rekor transparency log is paired in future hosted operations.
  3. Every independent verifier report explicitly emits a `trusted_time_limitation` notice stating this offline assumption.
