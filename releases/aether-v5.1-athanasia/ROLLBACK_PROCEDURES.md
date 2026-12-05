# ZKAEDI AETHER v5.1.0 ("ATHANASIA II") — Incident Response & Rollback Procedures

## 1. Compromised Delegated Edge Signing Key
1. Identify the compromised `key_id` from telemetry or Cloudflare secret audit.
2. Offline on operator workstation (using 2-of-3 encrypted root custody in `C:\Users\zkaed\.zkaedi_kleidokrator_v51\`):
   - Mint a fresh delegated ES256 keypair (`delegated-edge-02`).
   - Increment `trust_root_version` and `crl_version` monotonically.
   - Add the compromised `key_id` to `revoked_key_ids` and sign a new `CHRONOS_REVOCATION_LIST.json` (`CTX_CRL`) and `DELEGATION_CERT.json` (`CTX_DELEGATION`) with 2-of-3 offline hybrid quorum.
3. Update `AETHER_SIGNING_KEY_JWK` and `AETHER_KEY_RING_JSON` on Cloudflare Worker `zkaedi-aether-v5-1-athanasia` via `wrangler secret put`, redeploy `sphragis_artifacts.js`, and bump `min_trust_root_version` / `min_crl_version` in clients so stale CRL/keyring rollback fails closed.

## 2. Compromised 1-of-3 Offline Root Key Share
1. Remaining 2 healthy root shares (`quorum_threshold = 2`) retain authority to sign a new `EXTERNAL_ROOT_ANCHOR.json` (`v5.2.0`) marking the compromised share `status: "REVOKED"` and introducing a fresh replacement root share.
2. Publish the updated anchor out-of-band; older releases remain frozen and immutable on GitHub under `v5.0.1-athanasia` and `v5.1.0-athanasia`.

## 3. Infrastructure Service Rollback
- **v5.0.1 Worker Preserved:** `https://zkaedi-aether-v5-athanasia.zkaedi.workers.dev` (`workers/aether-v5-athanasia/`) remains completely independent and untouched.
- **Git Branches:** `main` and `apeiron/v11-anexartesia` remain at `775f5dadba9368d3ec293d732738311666b96792`.
- **Immutable Releases:** Published GitHub releases under repository immutability (`v5.1.0-athanasia`) cannot have assets replaced silently; remediation always ships a higher-versioned release (`v5.1.1+`) with an updated `DIADOCHOS` succession link.
