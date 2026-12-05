# ZKAEDI AETHER v5.1.0 ("ATHANASIA II") — Migration Guide (v5.0.1 -> v5.1.0)

## Summary of Architectural Changes
1. **External Root Anchor Mandatory:** Verifiers and SDKs no longer accept self-authenticated trust roots embedded inside a release bundle. Consumers must pass `EXTERNAL_ROOT_ANCHOR.json` out-of-band (`--trust-anchor` and optional `--expected-anchor-sha256`).
2. **Offline 2-of-3 Hybrid Root Custody (`KLEIDOKRATOR` + `AIONOKRATOR`):** All trust-root governance artifacts (`DELEGATION_CERT.json`, `CHRONOS_REVOCATION_LIST.json`, `DIADOCHOS_SUCCESSION_MANIFEST.json`, `BUILD_MANIFEST_HYBRID_SIG.json`, and release `.hybrid_sig.json`) require **both** ES256 P-256 and FIPS 204 ML-DSA-65 signatures from at least 2 of 3 offline roots.
3. **Delegated Edge Key (`SPHRAGIS III` + `CHRONOS III`):** The live Cloudflare Worker (`https://zkaedi-aether-v5-1-athanasia.zkaedi.workers.dev`) holds only a delegated operational ES256 secret (`key_id: fe4093d0fabaccc66b2673a0ff2fd94e`) bounded by `not_before_utc`/`expires_at_utc` and an authenticated CRL (`GET /v1/revocations`).
4. **SDK Upgrade:** Switch from `sdk/aether_v5_client.{py,mjs}` (`AetherV5Client`) to `sdk/aether_v5_1_client.{py,mjs}` (`AetherV51Client`) supplying `external_anchor` and monotonic `min_trust_root_version >= 2`, `min_crl_version >= 1`.
