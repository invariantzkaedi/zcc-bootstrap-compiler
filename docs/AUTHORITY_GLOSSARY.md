# Authority Glossary — Industry Terminology Mapping

ZKAEDI uses classical Greek engineering names for subsystems and verification stages. This table maps every term used in `README.md`, `releases/`, and `tools/` to standard software engineering terminology and its repository location.

| ZKAEDI Term | Industry-Standard Equivalent | Primary Location(s) |
| :--- | :--- | :--- |
| **ZCC** | Multi-target self-hosting C99 compiler & WASM32/PE32+/x86-64/RV64/ARM64 emitter | `part0_pp.c`–`part7_rust.c`, `src/`, `Makefile` |
| **AETHER** | Deterministic cartridge execution & verifiable release qualification ecosystem | `releases/aether-v6.3-anexelegktos/`, `tools/aether_v6_3_*` |
| **AETHER ANEXELEGKTOS Ω** | v6.3.0 non-regression, bounded formal + generative qualification milestone | `releases/aether-v6.3-anexelegktos/` |
| **ZCAR (`.zcar`)** | Content-addressed, signature-bound WebAssembly execution bundle (`ZIP_STORED`) | `docs/ZCAR_SPEC_V1.md`, `sdk/zcar_sdk.py`, `sdk/zcar_sdk.mjs` |
| **ANASTASIS VI** | Offline, network-isolated (`unshare -r -n`) compiler bootstrap & Diverse Double-Compiling (DDC) | `tools/aether_v6_3_anastasis_vi.py` |
| **SPHRAGIS VI** | Hybrid post-quantum (`ECDSA P-256` + `ML-DSA-65`) quorum signature verification with decoded-key deduplication | `sdk/zcar_sdk.py`, `sdk/zcar_sdk.mjs` |
| **ERGASTERION IV** | Cryptographic manifest binding & canonical digest validation (`sha256` over sorted UTF-8 JSON) | `releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_INDEPENDENT_VERIFIER.py` |
| **METRON VII** | Pre-resume OS process resource containment (Win32 Job Objects / POSIX `setsid` + `setrlimit`) | `sdk/zcar_sdk.py`, `tools/aether_v6_3_metron_exelenchos.py` |
| **AMETATHETOS II** | Worker request integrity binding (`request_sha256` over stdin JSON payload) | `sdk/zcar_sdk.py`, `sdk/zcar_sdk.mjs` |
| **EXELENCHOS** | Fail-closed containment fault-injection & escape-prevention negative controls (`10/10`) | `tools/aether_v6_3_metron_exelenchos.py` |
| **ISOMORPHIA II** | Cross-language parser & ABI differential parity between Python and Node.js SDKs (`1,200/1,200`) | `tools/aether_v6_3_metron_exelenchos.py` |
| **APODEIXIS VII** | Bounded Z3 SMT-LIB v2 formal safety obligations (`8/8` UNSAT + `8/8` SAT + differential bridge) | `tools/aether_v6_3_apodeixis_vii.py`, `releases/aether-v6.3-anexelegktos/smt/` |
| **NEMESIS VIII & POLYMORPHIA Ω** | 1,000,000-input structure-aware coverage-guided adversarial fuzzer | `tools/aether_v6_3_nemesis_polymorphia.py` |
| **DIAKRISIS** | Reject-all verifier falsification guard using 2,000 valid positive controls | `tools/aether_v6_3_nemesis_polymorphia.py` |
| **ANTIPARÁDEIGMA** | Delta-debugging counterexample minimizer for failing adversarial mutations | `tools/aether_v6_3_nemesis_polymorphia.py` |
| **APORIA VI / VII** | Explicit registry of unproved assumptions, OS containment differences, and open discrepancies | `releases/aether-v6.3-anexelegktos/APORIA_VI_UNPROVED_OBLIGATIONS.json`, `releases/exomartyria-omega-g19/APORIA_VII_DISCREPANCY_LOG.json` |
| **ALETHEIA** | Independent verification gate audit & zero-assert compliance invariant (`ZCC-EF-0`) | `AGENTS.md`, `releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_INDEPENDENT_VERIFIER.py` |
| **EXOMARTYRIA Ω** | Independent non-author third-party reproduction challenge & detached receipt validator (`G19`) | `releases/exomartyria-omega-g19/EXOMARTYRIA_OMEGA_OPERATOR_KIT.md` |
| **PROPYLAIA Ω** | Developer onboarding documentation, downloadable examples, and fresh-clone quickstart suite | `README.md`, `examples/quickstart/` |
| **DIAPHANEIA Ω** | Public self-contained evidence dashboard & deterministic archive reproducibility | `docs/diaphaneia_evidence_dashboard.html` |
| **AUTONOMIA Ω** | Transparent solo-developer release taxonomy distinguishing CI runs from third-party audits | `SOLO_RELEASE_POLICY.md` |
| **TARTAROS VII** | Planned Linux cgroup v2 (`memory.max`, `pids.max`, `cpu.max`) isolation upgrade for `v6.4.0` | `docs/AETHER_V6_4_ROADMAP.md` |
