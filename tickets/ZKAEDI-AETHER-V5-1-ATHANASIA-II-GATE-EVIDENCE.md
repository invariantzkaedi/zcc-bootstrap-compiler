# ZKAEDI AETHER v5.1.0 ("ATHANASIA II") — Pre-Qualification & Authority Evidence Ticket

- **Rule Governing Verification:** ZCC-EF-0 & ZCC-EF-7 (`1.0.0`, target Evidence Tier: `E3`)
- **Isolated Branch:** `aether/v5.1.0-athanasia-ii`
- **Preserved Branches:** `main` and `apeiron/v11-anexartesia` frozen at `775f5dadba9368d3ec293d732738311666b96792`
- **Predecessor Release (`DIADOCHOS II`):** `v5.0.1-athanasia` (Commit `a1a2585f94d88eb33c212ca8562fe55d316f7449`, Archive SHA-256 `70b9b0a4265d630936a2de20a9eb6b872df1b390d2c3d1c026450d271b3df27f`)

## Authority Checklist
| Authority | Requirement | Status |
| :--- | :--- | :--- |
| **KLEIDOKRATOR** | Offline 2-of-3 root quorum outside repo (`C:\Users\zkaed\.zkaedi_kleidokrator_v51\`) | Verified |
| **AIONOKRATOR** | Deterministic ZCC-compiled WASM32 FIPS 204 ML-DSA-65 + ES256 hybrid policy | Verified |
| **SPHRAGIS III** | Delegated edge key (`fe4093d0fabaccc66b2673a0ff2fd94e`), grace support & CRL enforcement | Verified Live |
| **CHRONOS III** | Monotonic `trust_root_version` / `crl_version` rollback protection + CRL expiry | Verified |
| **DIADOCHOS II** | Hybrid-signed succession binding `v5.0.1-athanasia` to `v5.1.0` | Verified |
| **AUTOGENESIS II** | Network-denied (`unshare -r -n`) ZCC rebuild + scalar/SIMD128/ML-DSA-65 WASM parity | Verified Offline |
| **NEMESIS III + PARADOXON** | 38 preregistered adversarial controls (`NC-01..NC-38`) | Verifying via `--self-test` |
| **EXOMARTYRIA II + DIAPHANEIA III** | Node 24-native isolated reusable CI + Sigstore attestation | Pending Hosted CI |
| **ATHANASIA II** | Draft-first immutable GitHub release (`immutable: true`) | Pending Hosted CI |
