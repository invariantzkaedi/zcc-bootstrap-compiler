# ZKAEDI Solo-Developer Release Policy (`AUTONOMIA Ω`)

**Status:** Active for `>= v6.4.0` engineering branches (non-retroactive)  
**Author:** Solo developer (`invariantzkaedi`)  
**Governing Verification Rules:** `ZCC-EF-0`, `ZCC-EF-7` (`1.0.0`)

---

## 1. Purpose

ZKAEDI Systems is developed by a solo independent engineer rather than an enterprise organization with separate security, QA, and release departments. This policy replaces ambiguous organizational language with a **7-level release classification** so any developer, auditor, or user can verify at a glance exactly what has — and has not — been established for any commit, branch, or archive.

**Core Non-Confusion Invariant:**
> **Hosted GitHub Actions CI (`ubuntu`, `windows`, `macos`) corroborates multi-OS build and test reproducibility (`Level 4`). It MUST NEVER be represented or inferred as `Level 5 — Independently Reproduced` (which requires another human on non-author hardware) or `Level 6 — Third-Party Audited`.**

---

## 2. The Seven Release Classifications

| Level | Classification | Evidence Tier | Mandatory Criteria | Explicitly Prohibited Claims |
| :---: | :--- | :---: | :--- | :--- |
| **1** | **Experimental** | `E0` | Feature development or exploratory code on a topic branch; may have failing/incomplete tests. | Never claim stability, safety, or reproducibility. |
| **2** | **Locally Verified** | `E1` | Targeted local compiler/SDK/unit tests executed cleanly under `-O -B` on the author's workstation; observed outputs recorded. | Never claim cross-platform parity or release readiness. |
| **3** | **Solo-Qualified Reproducible** | `E2` | Self-hosting Stage 2/Stage 3 parity (`cmp`), offline clean-room reconstruction (`unshare -r -n`), canonical archive `SHA256SUMS` (`100%` entry coverage), hybrid signed manifest (`ECDSA P-256` + `ML-DSA-65`), zero AST `assert`s in verifiers, explicit `APORIA` limitations inventory. | Never claim external corroboration or third-party validation. |
| **4** | **Hosted-CI Corroborated** | `E2` | All Level 3 checks **plus** clean hosted GitHub Actions CI across Ubuntu, Windows, and macOS ARM64 (`0` warnings/annotations) AND verified GitHub SLSA Build Provenance (`gh attestation verify`) bound to the byte-identical rebuilt archive. | **NEVER** claim `Level 5` (independent human reproduction) or `Level 6` (security audit). |
| **5** | **Independently Reproduced** | `E3` | All Level 4 checks **plus** at least one external non-author operator executes cold-start reproduction on a clean 4th machine without author credentials/workstation access and submits a detached signed receipt validated against a non-author public key (`exomartyria_omega_verify_receipt.py`). | Never self-issue the external operator keypair or fabricate a G19 receipt. |
| **6** | **Third-Party Audited** | `E3` | Scoped written review report from an independent security researcher or audit firm covering threat model, parser/runtime boundaries, and cryptography, with documented disposition of all findings. | Never treat community issue comments or CI green checkmarks as an audit. |
| **7** | **Production Authorized** | `E3` / `Solo-Owner` | Either full Level 5+6 enterprise release ceremony **or** explicit Solo-Owner Authorization under Section 3 below (for `>= v6.4.0` only). | Frozen `v6.3.0` cannot use solo-owner authorization retroactively (see Section 4). |

---

## 3. Prospective Solo-Owner Production Authorization Policy (`>= v6.4.0`)

For releases starting with **`v6.4.0`** (outside the frozen `v6.3.0` preregistered gate contract), the solo owner may grant **Solo-Owner Production Authorization** for computational tooling and SDKs **only when ALL of the following hold**:

1. **Level 4 Complete:** Every gate of `Level 4 — Hosted-CI Corroborated` (`3/3` OS CI matrix + SLSA Build Provenance + byte-identical archive reconstruction) passes cleanly.
2. **Hardware-Backed or Isolated Signing Custody:** The release signature is produced via a hardware-backed token / YubiKey / HSM or dedicated offline signing key **separate** from daily workstation qualification roots (`QUALIFICATION_ROOT_ANCHOR.json`).
3. **Zero Known Silent Fail-Open Defects:** All open bugs and platform containment distinctions (e.g. `APORIA`) are published explicitly in the release manifest and `RELEASE_NOTES`.
4. **Honest Machine-Readable Labeling:** The release manifest explicitly sets:
   ```json
   "authorization_mode": "SOLO_OWNER_AUTHORIZED_NOT_THIRD_PARTY_AUDITED",
   "independent_reproduction_status": "PENDING_OR_ATTACHED_RECEIPT",
   "third_party_security_audit": "NONE"
   ```
5. **Immutable Tag/Release Hygiene:** Release artifacts are published on GitHub Releases with immutable release protection enabled (`immutable: true`) and SLSA provenance attached.

Under this policy, `G19` (**Independent Human Reproduction**) remains tracked transparently as `PENDING` or `PASS` (if externally submitted) without blocking solo engineering progress on computational utility.

---

## 4. Strict Non-Retroactivity Lock for Frozen AETHER v6.3.0 (`6db99161...`)

This policy does **not** alter, relax, or retroactively reclassify **ZKAEDI AETHER v6.3.0 (`ANEXELEGKTOS Ω`)**:

- Frozen commit **`6db9916180dd9b3f565112c5622ca599a622ba28`** (`aether/v6.3.0-anexelegktos`) remains locked under its preregistered thresholds (`releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_PREREGISTERED_THRESHOLDS.json`).
- Currently achieved status: **`Level 4 — Hosted-CI Corroborated`** (`G01–G18 = PASS`).
- **`G19` (`Level 5`):** Remains strictly **`NOT_EXECUTED_AWAITING_THIRD_PARTY`** until a genuine non-author third-party reproduction receipt passes verification.
- **`G20` (Frozen Production Promotion):** Remains strictly **`BLOCKED_WITHHELD_RELEASE_AUTHORIZATION`**.
