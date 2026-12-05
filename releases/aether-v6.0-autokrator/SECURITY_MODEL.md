# ZKAEDI AETHER v6.0.0 (AUTOKRATOR OMEGA) Security Model

1. **Hybrid Quorum Rule:** `Q(m) = sum_{i=1..3} 1[ES256(i, m) AND ML-DSA-65(i, m)] >= 2`. Single-algorithm split across different identities (`root-01` ES256 + `root-02` ML-DSA-65) counts as 0 valid hybrid votes.
2. **Domain Separation:** 7 explicit message types (`release`, `delegation`, `revocation`, `succession`, `receipt`, `cartridge`, `build_manifest`) include `protocol_version`, `authority_id`, `purpose`, and `payload_sha256`.
3. **DIADOCHOS III Succession:** Root rotation enforces `Q_old >= 2 AND Q_new >= 2 AND v_new == v_old + 1` with canonical predecessor/successor anchor hashes.
4. **CHRONOS IV Durable Anti-Rollback:** Transactional fsync state rejects version regression, equal-version digest equivocation, expired CRLs, clock regression, and silent reset on missing/corrupt state.
5. **SPHRAGIS IV Compute Receipts & MNEMOSYNE IV Cache:** Execution receipts bind `kernel_sha256`, `input_sha256`, `output_sha256`, `request_nonce`, `manifest_sha256`, and `execution_policy_sha256`. A signature attests signer authorization; only `evidence_type = "INDEPENDENTLY_VERIFIED_COMPUTATION"` pairs with independent oracle verification.
6. **Physical & External Boundaries:** Qualification builds use `QUALIFICATION_ROOT_ANCHOR.json` outside production v5.1 root custody; physical multi-device HSM separation and immutable release publication remain explicitly gated.
