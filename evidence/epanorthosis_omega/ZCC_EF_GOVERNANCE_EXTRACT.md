# ZCC Engineering Governance Extract — ZCC-EF-0 & ZCC-EF-7 (v1.0.0)

*Embedded in `evidence/epanorthosis_omega/` to satisfy `AF-007` so external auditors can independently verify every evidence tier, provenance label, negative control, and disposition.*

## 1. ZCC-EF-0 — Independent Verification Authority

- **Foundational Invariant:** No component may certify its own correctness using evidence or verdicts that it can fabricate, modify, replace, or control without independent verification.
- **Core Enforcement Rules:**
  1. Separate evidence production from verification authority (`Rust` offline verifier + independent `Python` verifier outside the compiler binary).
  2. Never trust success strings (`PASS`, `VERIFIED`) or exit code `0` alone; verify generated artifacts, raw samples, digests, and execution behavior directly.
  3. Fail closed by default (`UNKNOWN`, missing receipt, skipped test, stale artifact, hash mismatch, or verifier exception -> nonzero exit code).
  4. Require positive controls and adversarial negative controls (gate/verifier must reject tampered/invalid inputs).
  5. Maintain independent evidence lineage linking source revision, compiler binary SHA-256, inputs, outputs, and verifier version.

## 2. ZCC-EF-7 (v1.0.0) — Evidence-Calibrated Verification, Bounded Closure & Reopening Authority

### §1 — Evidence Classification & Provenance
Every material proposition carries an explicit provenance class:
- **OBSERVED:** Directly inspected source, artifacts, or execution by the reporting agent.
- **REPORTED:** Evidence supplied by an external system or another agent, not independently reproduced.
- **INFERRED:** Conclusion derived from evidence, not directly observed.
- **UNVERIFIED:** Lacks sufficient supporting evidence.
- **PROPOSED:** Planned experiment or remediation.

### §2 — Correctness Oracles & Decisive Experiments
- Normative specifications govern conformance claims; compiler consensus (`gcc`/`clang`/`zcc`) does not override undefined behavior, which must be excluded via UBSan / safe semantics.

### §3 — Meta-Verification & Non-Vacuous Gates
- Every executable acceptance gate documents its proposition, PASS/FAIL/INCONCLUSIVE/NOT_RUN conditions, known-good control, and known-bad negative control(s).

### §5 — Evidence Tiers
- **E1 (Executed Test / Scoped Defect Closure):** Identified inputs, procedure, expected/observed outcomes, explicit provenance.
- **E2 (Engineering Milestone Closure):** E1 plus predeclared acceptance contract, inspectable harness, exit codes/outputs, revision + toolchain identity, artifact hashes, exclusions/limitations, Verification Architect adjudication.
- **E3 (Independent Release / External Compatibility Certification):** E2 plus independent reproduction/verification, authenticated artifact identity, traceable provenance, retained machine-readable results, positive + negative controls, release policy enforcement (`evidence_tier_assigned_at` predates test execution).

### §9 — Verdict Contract
**Claim -> Evidence Class -> Evidence Tier -> Evidence -> Scope -> Limitations -> Verdict**
Permitted test verdicts: `PASS`, `FAIL`, `INCONCLUSIVE`, `NOT RUN`.

---

## 3. Assigned Gate Tiers (`EPANORTHŌSIS Ω`, `G17`–`G35`)

| Gate | Target Capability | Tier | Assigned Timestamp |
| :--- | :--- | :--- | :--- |
| `G17` | Authenticate & preserve frozen `HENOSIS Ω` | `E3` | `2026-12-17T03:30:00Z` |
| `G18` | Reproduce all 9 inherited failing groups | `E3` | `2026-12-17T03:30:00Z` |
| `G19` | Exhaustively classify 24 legacy corpus failures | `E2` | `2026-12-17T03:30:00Z` |
| `G20` | Floating-point logical & truthiness conformance | `E3` | `2026-12-17T03:45:00Z` |
| `G21` | Mathematical runtime & `ieee754_torture` conformance | `E3` | `2026-12-17T03:45:00Z` |
| `G22` | `_Alignas` constraint conformance (pos + neg) | `E3` | `2026-12-17T03:45:00Z` |
| `G23` | Threading type & cross-TU ABI reconciliation | `E3` | `2026-12-17T03:45:00Z` |
| `G24` | Full historical regression & corpus replay | `E3` | `2026-12-17T03:45:00Z` |
| `G25` | Differential generator validation (10k signed 100% UBSan + attr) | `E3` | `2026-12-17T11:55:00Z` |
| `G26` | Fresh blind holdout differential (50k mixed functions) | `E3` | `2026-12-17T11:55:00Z` |
| `G27` | Cross-TU System V AMD64 ABI qualification (5.5k+ cases) | `E3` | `2026-12-17T11:55:00Z` |
| `G28` | Metamorphic (10k pairs, 10 families) & mutation testing | `E3` | `2026-12-17T11:55:00Z` |
| `G29` | Seven-backend requalification on canonical compiler | `E3` | `2026-12-17T11:55:00Z` |
| `G30` | Strict Clang/GCC 0-warning, 5-mode S2/3/4, Wheeler DDC | `E3` | `2026-12-17T11:55:00Z` |
| `G31` | Statistical TOST (`+-5%`) equivalence on 16 DYNAMIS workloads | `E3` | `2026-12-17T11:55:00Z` |
| `G32` | Linux & Windows cleanroom qualification (explicit OS policy) | `E2` | `2026-12-17T11:55:00Z` |
| `G33` | Final independent Rust + Python reconciliation + 8 NCs | `E3` | `2026-12-17T11:55:00Z` |
| `G34` | Authenticated successor capsule & tamper verification | `E3` | `2026-12-17T11:55:00Z` |
| `G35` | Final release adjudication & binding manifest | `E3` | `2026-12-17T11:55:00Z` |
