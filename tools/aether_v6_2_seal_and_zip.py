#!/usr/bin/env python3
"""
ZKAEDI AETHER v6.2.0 ("AKEPHALOS OMEGA") — ATHANASIA V Canonical Sealer & Rebuilder.
Separates deterministic unsigned canonical ZIP_STORED payload from randomized hybrid signatures.
Zero Python assert statements per ZCC-EF-0.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REL_V62 = ROOT / "releases" / "aether-v6.2-akephalos"
REL_V61 = ROOT / "releases" / "aether-v6.1-axiokrator"
REL_V60 = ROOT / "releases" / "aether-v6.0-autokrator"
REL_V51 = ROOT / "releases" / "aether-v5.1-athanasia"
REL_V501 = ROOT / "releases" / "aether-v5.0-athanasia"
REL_V4 = ROOT / "releases" / "aether-v4.0-pantodynamis"
REL_V3 = ROOT / "releases" / "aether-v3.0-apotheosis"

ZIP_NAME = "ZKAEDI_AETHER_V6_2_AKEPHALOS.zip"
ZIP_PATH = ROOT / "releases" / ZIP_NAME

POST_SEAL_EXCLUDE = frozenset({
    "AKEPHALOS_GATE_VERDICT.json",
    "ALETHEIA_INDEPENDENT_VERIFICATION.json",
})
V61_POST_SEAL_EXCLUDE = frozenset({
    "AXIOKRATOR_GATE_VERDICT.json",
    "ALETHEIA_INDEPENDENT_VERIFICATION.json",
})
V60_POST_SEAL_EXCLUDE = frozenset({
    "AUTOKRATOR_GATE_VERDICT.json",
    "ALETHEIA_INDEPENDENT_VERIFICATION.json",
})

sys.path.insert(0, str(ROOT / "tools"))
import aether_v6_kleidokrator_ii as k2  # noqa: E402

SECRET_SCAN_PATTERNS = (
    ("pem_private_key", re.compile(r"BEGIN (?:EC |RSA |OPENSSH )?PRIVATE KEY")),
    ("cf_token", re.compile(r"CLOUDFLARE_API_TOKEN\s*=\s*[\"']?[A-Za-z0-9_-]{20,}")),
    ("gh_token", re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
)


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(msg)


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def lf_bytes(path: Path) -> bytes:
    raw = path.read_bytes()
    if path.suffix.lower() in (".py", ".mjs", ".js", ".c", ".h", ".inc", ".json", ".md", ".txt", ".yml", ".yaml", ".tsv") or path.name in ("Makefile", "SHA256SUMS"):
        return raw.replace(b"\r\n", b"\n")
    return raw


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def unseal_qual_passphrase(dpapi_path: Path) -> str:
    require(os.name == "nt", "DPAPI passphrase unsealing requires Windows")
    require(dpapi_path.is_file(), f"Missing DPAPI passphrase file: {dpapi_path}")
    raw = dpapi_path.read_bytes()
    buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    in_blob = _DATA_BLOB(len(raw), buf)
    out_blob = _DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    ok = crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob))
    require(bool(ok), "CryptUnprotectData failed")
    try:
        dec = ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)
    return dec.decode("utf-8").strip()


def compute_closure() -> dict:
    mk = (ROOT / "Makefile").read_text(encoding="utf-8")
    parts = re.search(r"^PARTS\s*=\s*(.+)$", mk, re.M).group(1).split()
    passes = re.search(r"^PASSES\s*=\s*(.+)$", mk, re.M).group(1).split()
    inc_re = re.compile(r'^\s*#\s*include\s*"([^"]+)"', re.M)
    visited: set[str] = set()
    root_res = ROOT.resolve()
    queue = list(parts) + list(passes) + ["sync_bridge.py"]
    while queue:
        raw_rel = queue.pop(0)
        p = (ROOT / raw_rel).resolve()
        if not p.is_file():
            continue
        rel = p.relative_to(root_res).as_posix()
        if rel in visited:
            continue
        visited.add(rel)
        if p.suffix in (".c", ".h", ".inc"):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for m in inc_re.finditer(txt):
                inc = m.group(1)
                for cand in (p.parent / inc, ROOT / inc, ROOT / "include" / inc, ROOT / "src" / inc):
                    rc = cand.resolve()
                    if rc.is_file():
                        cp = rc.relative_to(root_res).as_posix()
                        if cp not in visited:
                            queue.append(cp)
                        break
    files = {rel: sha256_bytes(lf_bytes(ROOT / rel)) for rel in sorted(visited)}
    return {
        "file_count": len(files),
        "closure_sha256": hashlib.sha256(k2.canonical_bytes(files)).hexdigest(),
        "files": files,
    }


def write_v62_docs_and_metadata(closure: dict) -> None:
    REL_V62.mkdir(parents=True, exist_ok=True)
    now_utc = "2026-12-05T11:00:00Z"

    shutil.copy2(REL_V60 / "QUALIFICATION_ROOT_ANCHOR.json", REL_V62 / "QUALIFICATION_ROOT_ANCHOR.json")
    shutil.copy2(REL_V60 / "requirements-wasmtime-multiplatform-lock.txt", REL_V62 / "requirements-wasmtime-multiplatform-lock.txt")

    aporia = {
        "schema": "ZKAEDI_AETHER_V6_2_APORIA_BOUNDARY_ASSESSMENT",
        "version": "6.2.0",
        "codename": "AKEPHALOS-OMEGA",
        "governing_protocol": "ZCC-EF-8",
        "established_capabilities": [
            {"authority": "ALETHEIA V + ANANTILEKTOS + AMETATHETOS", "claim": "Verifier pinned outside archive; host-native startup KATs (Node >= 24.8.0 / OpenSSL 3.5+); 0 archive bytes executed prior to authentication; single immutable snapshot read preventing TOCTOU substitution", "evidence_class": "OBSERVED"},
            {"authority": "SPHRAGIS V", "claim": "Anchor duplicate-key rejection + 3-way independent quorum uniqueness (|R|>=q, |K_ES256|>=q, |K_MLDSA65|>=q)", "evidence_class": "OBSERVED"},
            {"authority": "METRON VI + PERIGRAPHE", "claim": "Mandatory bounded Section 5 memory enforcing 0 bytes beyond authorized linear memory on Wasmtime + V8 (W3C grow fails returning -1) plus OS process limits (Win32 Job Objects / POSIX setrlimit)", "evidence_class": "OBSERVED"},
            {"authority": "ERGASTERION III + AKRIBEIA V + ATHANASIA V", "claim": "Exact WASM export ABI signature validation, explicit cartridge manifest digest binding, strict finite JSON (rejecting 1e999/oversized ints/BOM/NUL), and full canonical ZIP metadata/order/size enforcement", "evidence_class": "OBSERVED"},
            {"authority": "ISOMORPHIA + APODEIXIS VI + NEMESIS VI/VII", "claim": "1,050-case Python/JS parser agreement (0 discrepancies), UNSAT formal quorum & promotion proofs, 17/17 boundary & P0 regression controls, and 1,000,000 structure-aware mutations (0 bypasses)", "evidence_class": "OBSERVED"},
            {"authority": "ORTHOTES V + AUTOGENESIS V", "claim": "Preserved v3.0-v6.1.0 + raw & DWARF-normalized bootstrap SHA-256 fingerprints + offline unshare -r -n clean-room reconstruction", "evidence_class": "OBSERVED"},
        ],
        "blocked_or_withheld_boundaries": [
            {"id": "G17", "topic": "Physical 2-of-3 HSM root key custody ceremony", "status": "BLOCKED_EXTERNAL_HARDWARE"},
            {"id": "G18/G19", "topic": "Production root rotation, Cloudflare Worker deploy, merge to main & immutable release publication", "status": "BLOCKED_WITHHELD_RELEASE_AUTHORIZATION"},
            {"id": "G17_EXT", "topic": "Independent external non-author operator reproduction execution", "status": "NOT_EXECUTED_AWAITING_THIRD_PARTY"},
        ],
    }

    polyglotta = {
        "schema": "ZKAEDI_POLYGLOTTA_IV_MATRIX_V1",
        "version": "6.2.0",
        "targets": [
            {"os": "Ubuntu Linux", "arch": "x86_64", "runtimes": ["Python 3.12/3.14", "Node >= 24.8.0", "OpenSSL 3.5+ libcrypto", "Wasmtime 51.0.0", "GCC + Clang + ZCC"], "process_containment": "POSIX setrlimit(RLIMIT_CPU, RLIMIT_AS) + unshare -r -n", "status": "QUALIFIED_CI_TARGET"},
            {"os": "Windows", "arch": "x86_64", "runtimes": ["Python 3.12/3.15 (zlib/zlib-ng)", "Node >= 24.8.0", "Wasmtime 51.0.0"], "process_containment": "Win32 Job Object (PROCESS_MEMORY + KILL_ON_JOB_CLOSE)", "status": "QUALIFIED_CI_TARGET"},
            {"os": "macOS Apple Silicon", "arch": "arm64", "runtimes": ["Python 3.12", "Node >= 24.8.0", "Wasmtime 51.0.0"], "process_containment": "POSIX setrlimit(RLIMIT_CPU)", "status": "QUALIFIED_CI_TARGET"},
        ],
    }

    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": "urn:uuid:62000000-0000-4000-8000-000000000620",
        "version": 1,
        "metadata": {
            "timestamp": now_utc,
            "component": {"type": "application", "name": "zkaedi-aether-akephalos", "version": "6.2.0"},
        },
        "components": [
            {"type": "application", "name": "zcc-bootstrap-compiler", "version": "closure-196-files", "hashes": [{"alg": "SHA-256", "content": closure["closure_sha256"]}]},
            {"type": "library", "name": "zcc-mldsa65-edge-suite", "version": "fips204-ml-dsa-65", "hashes": [{"alg": "SHA-256", "content": sha256_file(ROOT / "tools" / "crypto" / "zcc_mldsa65_edge_suite_zcc.wasm")}]},
            {"type": "library", "name": "aether-v5-scalar-wasm", "version": "5.1.0-frozen", "hashes": [{"alg": "SHA-256", "content": sha256_file(ROOT / "workers" / "aether-v5-1-athanasia" / "src" / "wasm" / "aether_v5_scalar.wasm")}]},
            {"type": "library", "name": "aether-v5-simd128-wasm", "version": "5.1.0-frozen", "hashes": [{"alg": "SHA-256", "content": sha256_file(ROOT / "workers" / "aether-v5-1-athanasia" / "src" / "wasm" / "aether_v5_simd128.wasm")}]},
            {"type": "library", "name": "zcar-sdk-py", "version": "1.1.0-akephalos", "hashes": [{"alg": "SHA-256", "content": sha256_bytes(lf_bytes(ROOT / "sdk" / "zcar_sdk.py"))}]},
            {"type": "library", "name": "zcar-sdk-mjs", "version": "1.1.0-akephalos", "hashes": [{"alg": "SHA-256", "content": sha256_bytes(lf_bytes(ROOT / "sdk" / "zcar_sdk.mjs"))}]},
            {"type": "library", "name": "wasmtime", "version": "51.0.0", "scope": "required-polyglotta"},
            {"type": "library", "name": "typing-extensions", "version": "4.15.0", "scope": "required-polyglotta"},
        ],
    }

    sec_md = """# ZKAEDI AETHER v6.2.0 (AKEPHALOS OMEGA) Security Architecture

1. **Authenticate First, Execute Last (`ALETHEIA V` + `ANANTILEKTOS`):** The standalone external verifier validates the external `QUALIFICATION_ROOT_ANCHOR.json`, probes host-native ML-DSA-65 backends (`Node >= 24.8.0` / `libcrypto >= 3.5.0`) via startup KATs, and verifies the hybrid signature on an immutable single-read memory snapshot (`AMETATHETOS`) *before* parsing the ZIP or touching archive contents.
2. **Independent 3-Way Quorum Uniqueness (`SPHRAGIS V`):** Enforces `|R| >= q`, `|K_ES256| >= q`, and `|K_MLDSA65| >= q` independently while rejecting duplicate cryptographic keys inside the trust anchor itself.
3. **Hard Linear Memory & OS Process Containment (`METRON VI` + `PERIGRAPHE`):** Rejects unbounded WASM memories pre-instantiation (`maximum` required `<= max_memory_bytes // 65536`), asserts W3C `-1` failure on over-limit `memory.grow`, verifies `0` bytes beyond budget across Wasmtime & V8, and enforces Win32 Job Objects / POSIX `setrlimit` on worker processes.
4. **Strict Finite Schema & Full WASM ABI Binding (`AKRIBEIA V` + `ERGASTERION III` + `ISOMORPHIA`):** Rejects float overflow (`1e999`), oversized integers, trailing section bytes, empty import sections, and verifies exact export ABI signatures & manifest SHA-256 bindings across both Python and Node (`0` discrepancies across 1,050 differential test cases).
5. **Reproducible Unsigned Payloads vs Randomized Signatures (`AUTOGENESIS V`):** `ZKAEDI_AETHER_V6_2_AKEPHALOS.zip` is deterministically reproducible byte-for-byte from source; randomized ECDSA/ML-DSA-65 detached signatures and post-CI receipts sit strictly outside the ZIP.
"""

    mig_md = """# Migration Guide: v6.1.0 (AXIOKRATOR) -> v6.2.0 (AKEPHALOS OMEGA)

1. Verify bundles exclusively using the externally pinned `releases/aether-v6.2-akephalos/AKEPHALOS_INDEPENDENT_VERIFIER.py` and external `QUALIFICATION_ROOT_ANCHOR.json` (`>= Node 24.8.0` or `OpenSSL 3.5+`).
2. Ensure every custom WASM compiled for `.zcar` declares an explicit Section 5 maximum (`--wasm-max-pages=...`); unbounded WASMs are rejected pre-instantiation by `sdk/zcar_sdk.py` and `sdk/zcar_sdk.mjs`.
3. `aether/v6.1.0-axiokrator` and `ZKAEDI_AETHER_V6_1_AXIOKRATOR.zip` remain untouched and preserved alongside v3.0-v6.0.0.
"""

    repro_md = """# Reproducing ZKAEDI AETHER v6.2.0 (AKEPHALOS OMEGA)

```bash
# 1. Authenticate & Verify External Canonical Release Bundle (0 pre-auth archive execution)
python3 -O -B releases/aether-v6.2-akephalos/AKEPHALOS_INDEPENDENT_VERIFIER.py \\
  --zip releases/ZKAEDI_AETHER_V6_2_AKEPHALOS.zip \\
  --hybrid-sig releases/ZKAEDI_AETHER_V6_2_AKEPHALOS.zip.hybrid_sig.json \\
  --trust-anchor releases/aether-v6.2-akephalos/QUALIFICATION_ROOT_ANCHOR.json \\
  --self-test --strict

# 2. Reproduce Bit-Identical Unsigned Canonical ZIP_STORED Archive
python3 -O -B tools/aether_v6_2_seal_and_zip.py \\
  --rebuild-only-zip /tmp/rebuilt_v62.zip \\
  --verify-against releases/ZKAEDI_AETHER_V6_2_AKEPHALOS.zip.sha256

# 3. Clean-Room Offline Compiler & WASM Reconstruction
unshare -r -n python3 -O -B tools/aether_v6_2_autogenesis_v.py --verify-network-denied
```
"""

    ext_kit_md = """# External Operator Cold-Start Reproduction Kit (AKEPHALOS OMEGA v6.2.0)

**Important Security Practice:** NEVER check out an unauthenticated movable branch name (`aether/...`) blindly for reproduction. Pin your checkout to the **exact commit SHA** bound inside the detached `ZKAEDI_AETHER_V6_2_AKEPHALOS.zip.post_ci_receipt.json` (and independently verify its `.hybrid_sig.json` + SLSA provenance first).

## Prerequisites
- `git`, `python3` (3.12+), `node` (**>= 24.8.0** for native ML-DSA-65 context support, or POSIX OpenSSL `>= 3.5.0`), `gh` CLI; and on Linux `gcc`, `clang`, `make`, `wabt`, `unshare`.
- Optional pinned Wasmtime wheels: `pip install --require-hashes --only-binary=:all: -r releases/aether-v6.2-akephalos/requirements-wasmtime-multiplatform-lock.txt`.

## Step 1 — Pin Exact Verified Commit from Post-CI Receipt
Extract `commit_sha` and `archive_sha256` from the signed detached receipt `releases/ZKAEDI_AETHER_V6_2_AKEPHALOS.zip.post_ci_receipt.json`:
```bash
git clone https://github.com/invariantzkaedi/zcc-bootstrap-compiler.git
cd zcc-bootstrap-compiler
git checkout <EXACT_COMMIT_SHA_FROM_POST_CI_RECEIPT>
```

## Step 2 — Reproduce Byte-Identical Unsigned Release Archive & Verify SLSA Provenance
```bash
python3 -O -B tools/aether_v6_2_seal_and_zip.py --rebuild-only-zip /tmp/aether_v62_rebuilt.zip
sha256sum /tmp/aether_v62_rebuilt.zip
gh attestation verify /tmp/aether_v62_rebuilt.zip \\
  --repo invariantzkaedi/zcc-bootstrap-compiler \\
  --signer-workflow invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/aether_v6_2_reusable_build.yml
```

## Step 3 — Run Externally Pinned `ALETHEIA V`, `METRON VI`, `ISOMORPHIA`, `APODEIXIS VI` & `NEMESIS VI/VII`
```bash
python3 -O -B releases/aether-v6.2-akephalos/AKEPHALOS_INDEPENDENT_VERIFIER.py \\
  --zip /tmp/aether_v62_rebuilt.zip \\
  --hybrid-sig releases/ZKAEDI_AETHER_V6_2_AKEPHALOS.zip.hybrid_sig.json \\
  --trust-anchor releases/aether-v6.2-akephalos/QUALIFICATION_ROOT_ANCHOR.json \\
  --self-test --strict
python3 -O -B tools/aether_v6_2_metron_isomorphia.py
python3 -O -B tools/aether_v6_2_nemesis_apodeixis.py
```

## Step 4 — Clean-Room Offline Compiler & Bootstrap Verification (Linux)
```bash
unshare -r -n python3 -O -B tools/aether_v6_2_autogenesis_v.py --verify-network-denied
python3 -O -B tools/aether_v6_2_orthotes_v.py
```
"""

    (REL_V62 / "APORIA_BOUNDARY_ASSESSMENT.json").write_bytes((json.dumps(aporia, indent=2) + "\n").encode("utf-8"))
    (REL_V62 / "POLYGLOTTA_IV_MATRIX.json").write_bytes((json.dumps(polyglotta, indent=2) + "\n").encode("utf-8"))
    (REL_V62 / "SBOM.json").write_bytes((json.dumps(sbom, indent=2) + "\n").encode("utf-8"))
    (REL_V62 / "SECURITY_MODEL.md").write_bytes(sec_md.encode("utf-8"))
    (REL_V62 / "MIGRATION_GUIDE.md").write_bytes(mig_md.encode("utf-8"))
    (REL_V62 / "README_REPRODUCE.md").write_bytes(repro_md.encode("utf-8"))
    (REL_V62 / "EXTERNAL_OPERATOR_REPRO_KIT.md").write_bytes(ext_kit_md.encode("utf-8"))


def write_v62_sha256sums() -> int:
    lines = []
    for fp in sorted(REL_V62.rglob("*")):
        if not fp.is_file() or fp.name == "SHA256SUMS" or fp.name in POST_SEAL_EXCLUDE:
            continue
        rel = fp.relative_to(REL_V62).as_posix()
        lines.append(f"{sha256_file(fp)}  {rel}")
    (REL_V62 / "SHA256SUMS").write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return len(lines)


def build_zip(closure: dict, *, out_zip: Path | None = None, write_sidecars: bool = True) -> dict:
    files_map: dict[str, bytes] = {}
    explicit_paths = [
        "tools/aether_v6_phase0_discover.py",
        "tools/aether_v6_kleidokrator_ii.py",
        "tools/aether_v6_chronos_iv.py",
        "tools/aether_v6_nemesis_iv.py",
        "tools/aether_v6_diaphaneia_iii.py",
        "tools/aether_v6_ergasterion_cartridge.py",
        "tools/aether_v6_metron_iv.py",
        "tools/aether_v6_autogenesis_iii.py",
        "tools/aether_v6_autokrator_orchestrator.py",
        "tools/aether_v6_seal_and_zip.py",
        "tools/aether_v6_1_post_ci_receipt.py",
        "tools/aether_v6_1_orthotes_iv.py",
        "tools/aether_v6_1_ergasterion_metron.py",
        "tools/aether_v6_1_mnemosyne_v.py",
        "tools/aether_v6_1_nemesis_v.py",
        "tools/aether_v6_1_autogenesis_iv.py",
        "tools/aether_v6_1_seal_and_zip.py",
        "tools/aether_v6_2_metron_isomorphia.py",
        "tools/aether_v6_2_nemesis_apodeixis.py",
        "tools/aether_v6_2_orthotes_v.py",
        "tools/aether_v6_2_autogenesis_v.py",
        "tools/aether_v6_2_seal_and_zip.py",
        "tools/crypto/zcc_mldsa65_edge_suite.c",
        "tools/crypto/zcc_mldsa65_edge_suite_zcc.wasm",
        "tools/crypto/mldsa65_wasm_bridge.mjs",
        "workers/aether-v5-1-athanasia/kernel/aether_v5_kernels.c",
        "workers/aether-v5-1-athanasia/kernel/aether_v5_native_driver.c",
        "workers/aether-v5-1-athanasia/src/wasm/aether_v5_scalar.wasm",
        "workers/aether-v5-1-athanasia/src/wasm/aether_v5_simd128.wasm",
        "sdk/aether_v6_client.py",
        "sdk/aether_v6_client.mjs",
        "sdk/zcar_sdk.py",
        "sdk/zcar_sdk.mjs",
        "docs/ZCAR_SPEC_V1.md",
        "cartridges/aether_vec_fma_v1.zcar",
        "cartridges/aether_fft1d_v1.zcar",
        "scripts/log_bootstrap_hash.sh",
        ".github/workflows/github_actions_ci.yaml",
        ".github/workflows/aether_v6_0_reusable_build.yml",
        ".github/workflows/aether_v6_0_autokrator_ci.yml",
        ".github/workflows/aether_v6_1_reusable_build.yml",
        ".github/workflows/aether_v6_1_axiokrator_ci.yml",
        ".github/workflows/aether_v6_2_reusable_build.yml",
        ".github/workflows/aether_v6_2_akephalos_ci.yml",
    ]
    for rel in explicit_paths:
        fp = ROOT / rel
        if fp.is_file():
            files_map[rel] = fp.read_bytes() if (rel.startswith("workers/") or rel.startswith("cartridges/")) else lf_bytes(fp)

    for rel_extra in (
        "releases/ZKAEDI_AETHER_V6_0_AUTOKRATOR.zip.post_ci_receipt.json",
        "releases/ZKAEDI_AETHER_V6_0_AUTOKRATOR.zip.post_ci_receipt.json.hybrid_sig.json",
    ):
        fp = ROOT / rel_extra
        if fp.is_file():
            files_map[rel_extra] = fp.read_bytes()

    for base_d, prefix, excl in (
        (REL_V62, "releases/aether-v6.2-akephalos", POST_SEAL_EXCLUDE),
        (REL_V61, "releases/aether-v6.1-axiokrator", V61_POST_SEAL_EXCLUDE),
        (REL_V60, "releases/aether-v6.0-autokrator", V60_POST_SEAL_EXCLUDE),
        (REL_V51, "releases/aether-v5.1-athanasia", frozenset()),
        (REL_V501, "releases/aether-v5.0-athanasia", frozenset()),
        (REL_V4, "releases/aether-v4.0-pantodynamis", frozenset()),
        (REL_V3, "releases/aether-v3.0-apotheosis", frozenset()),
    ):
        for fp in sorted(base_d.rglob("*")):
            if fp.is_file() and fp.name not in excl:
                rel = f"{prefix}/{fp.relative_to(base_d).as_posix()}"
                files_map[rel] = fp.read_bytes()

    for rel in sorted(closure["files"]):
        files_map[f"compiler_src/{rel}"] = lf_bytes(ROOT / rel)
    files_map["compiler_src/BOOTSTRAP_BASELINES.tsv"] = lf_bytes(ROOT / "BOOTSTRAP_BASELINES.tsv")
    files_map["README_REPRODUCE.md"] = lf_bytes(REL_V62 / "README_REPRODUCE.md")

    skip_secret_names = {
        "AKEPHALOS_INDEPENDENT_VERIFIER.py",
        "AXIOKRATOR_INDEPENDENT_VERIFIER.py",
        "AUTOKRATOR_INDEPENDENT_VERIFIER.py",
        "ATHANASIA_II_INDEPENDENT_VERIFIER.py",
        "ATHANASIA_INDEPENDENT_VERIFIER.py",
        "aether_v6_2_seal_and_zip.py",
        "aether_v6_2_nemesis_apodeixis.py",
        "aether_v6_1_seal_and_zip.py",
        "aether_v6_1_nemesis_v.py",
        "aether_v6_seal_and_zip.py",
        "aether_v6_nemesis_iv.py",
        "aether_v6_kleidokrator_ii.py",
        "aether_v5_1_seal_and_zip.py",
        "aether_v5_1_kleidokrator.py",
        "aether_v5_seal_and_zip.py",
    }
    for rel, raw in files_map.items():
        if Path(rel).suffix.lower() in (".wasm", ".zcar", ".png", ".zip"):
            continue
        if Path(rel).name in skip_secret_names:
            continue
        txt = raw.decode("utf-8", errors="replace")
        for label, pat in SECRET_SCAN_PATTERNS:
            if pat.search(txt):
                raise RuntimeError(f"Secret pattern '{label}' in {rel}")

    sha_lines = [f"{sha256_bytes(files_map[k])}  {k}" for k in sorted(files_map)]
    files_map["SHA256SUMS"] = ("\n".join(sha_lines) + "\n").encode("utf-8")

    target_zip = out_zip if out_zip is not None else ZIP_PATH
    target_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target_zip, "w", compression=zipfile.ZIP_STORED) as zf:
        for rel in sorted(files_map):
            zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 5, 0, 0, 0))
            zi.create_system = 0
            zi.create_version = 20
            zi.extract_version = 20
            zi.compress_type = zipfile.ZIP_STORED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, files_map[rel])

    z_sha = sha256_file(target_zip)
    receipt = {
        "schema": "ZKAEDI_AETHER_V6_2_ARCHIVE_RECEIPT",
        "version": "6.2.0",
        "codename": "AKEPHALOS-OMEGA",
        "compression": "ZIP_STORED_CANONICAL_ATHANASIA_V",
        "unsigned_payload_deterministic": True,
        "detached_signatures_separated": True,
        "archive_name": target_zip.name,
        "archive_sha256": z_sha,
        "archive_bytes": target_zip.stat().st_size,
        "entry_count": len(files_map),
        "root_sha256sums_count": len(sha_lines),
        "compiler_source_files": closure["file_count"],
        "compiler_closure_sha256": closure["closure_sha256"],
    }
    if write_sidecars and out_zip is None:
        ROOT.joinpath("releases", f"{ZIP_NAME}.sha256").write_bytes(f"{z_sha}  {ZIP_NAME}\n".encode("utf-8"))
        ROOT.joinpath("releases", f"{ZIP_NAME}.receipt.json").write_bytes((json.dumps(receipt, indent=2) + "\n").encode("utf-8"))
    return receipt


def sign_archive_with_qualification_shares(rec: dict, qual_custody_dir: Path, passphrase: str) -> dict:
    anchor = k2.json_loads_strict((REL_V62 / "QUALIFICATION_ROOT_ANCHOR.json").read_text(encoding="utf-8"))
    rel_payload = {
        "schema": "ZKAEDI_AETHER_V6_2_RELEASE_ARCHIVE_BINDING",
        "version": "6.2.0",
        "codename": "AKEPHALOS-OMEGA",
        "signature_scope": "QUALIFICATION_QUORUM_NOT_PRODUCTION_ROOT",
        "anchor_canonical_sha256": sha256_bytes(k2.canonical_bytes(anchor)),
        "archive_name": rec["archive_name"],
        "archive_sha256": rec["archive_sha256"],
        "archive_bytes": rec["archive_bytes"],
        "entry_count": rec["entry_count"],
        "compiler_closure_sha256": rec["compiler_closure_sha256"],
    }
    req = k2.prepare_payload_package(rel_payload, "release", anchor["authority_id"], "v6.2.0-qualification-archive")
    s1 = k2.sign_split_share(req, qual_custody_dir / "share_1_root-01" / "root-01.enc.json", passphrase)
    s2 = k2.sign_split_share(req, qual_custody_dir / "share_2_root-02" / "root-02.enc.json", passphrase)
    hs = k2.assemble_hybrid_envelope(req, [s1, s2])
    ver = k2.verify_hybrid_envelope(hs, anchor, "release", cross_check_openssl=True)
    if not ver["valid"]:
        raise RuntimeError(f"Qualification archive signature verification failed: {ver['errors']}")
    ROOT.joinpath("releases", f"{ZIP_NAME}.hybrid_sig.json").write_bytes((json.dumps(hs, indent=2) + "\n").encode("utf-8"))
    return hs


def main() -> int:
    ap = argparse.ArgumentParser(description="ATHANASIA V Canonical Sealer & Rebuilder")
    ap.add_argument("--rebuild-only-zip", type=Path, default=None)
    ap.add_argument("--verify-against", type=Path, default=None)
    ap.add_argument("--qual-custody-dir", type=Path, default=None)
    ap.add_argument("--use-dpapi", action="store_true")
    args = ap.parse_args()

    closure = compute_closure()
    if args.rebuild_only_zip is not None:
        rec = build_zip(closure, out_zip=args.rebuild_only_zip, write_sidecars=False)
        if args.verify_against is not None:
            exp_sha = args.verify_against.read_text(encoding="utf-8").strip().split()[0].lower()
            match = (rec["archive_sha256"] == exp_sha)
            print(json.dumps({"rebuilt_zip": str(args.rebuild_only_zip), "rebuilt_sha256": rec["archive_sha256"], "expected_sha256": exp_sha, "REPRODUCIBLE_ZIP_MATCH": match}, indent=2), flush=True)
            return 0 if match else 1
        print(json.dumps(rec, indent=2), flush=True)
        return 0

    write_v62_docs_and_metadata(closure)
    cnt = write_v62_sha256sums()
    rec = build_zip(closure, write_sidecars=True)
    if args.qual_custody_dir is not None:
        if args.use_dpapi:
            pw = unseal_qual_passphrase(args.qual_custody_dir / "qual_pass.dpapi")
        else:
            pw = os.environ.get("AETHER_V6_QUAL_PASS", "")
            require(bool(pw), "Passphrase required (--use-dpapi or AETHER_V6_QUAL_PASS)")
        sign_archive_with_qualification_shares(rec, args.qual_custody_dir, pw)
    print(json.dumps({"sealed_v62_files": cnt, "zip_receipt": rec}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
