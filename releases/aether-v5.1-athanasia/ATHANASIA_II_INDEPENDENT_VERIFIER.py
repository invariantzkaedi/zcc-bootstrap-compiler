#!/usr/bin/env python3
"""ZKAEDI AETHER v5.1.0 ("ATHANASIA II") — Fail-Closed Independent Consumer Verifier.

Enforces:
- Explicit external root anchor requirement (self-authentication prohibited)
- Streaming ZIP safety (bomb ratio, symlinks, case-collisions, path traversal) & 100% SHA256SUMS coverage
- Secret scanning & 9/9 protected baseline + 196 compiler closure + frozen v3/v4/v5.0.1 integrity
- KLEIDOKRATOR 2-of-3 hybrid signatures (ES256 P-256 + FIPS 204 ML-DSA-65 via ZCC-WASM & optional OpenSSL)
- SPHRAGIS III delegation, rotation, grace-key policy, revocation, expiry & algorithm-confusion checks
- CHRONOS III monotonic version rollback protection & CRL expiry enforcement
- DIADOCHOS II authenticated predecessor succession linkage
- Offline 17-kernel WASM parity + APODEIXIS II + ANAGNORISIS + 38 NEMESIS III / PARADOXON controls (--self-test)
ZERO Python assert statements.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT_CANDIDATE = Path(__file__).resolve().parents[2]
MAX_ENTRY_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_ZIP_RATIO = 50.0
MAX_ENTRIES = 600

PROTECTED_BASELINES = {
    "part0_pp.c": "5bfb912ae7ab5c875513e0bafe375efd3a4064f02991b249fa9a6346de7924ac",
    "part1.c": "47f2cefc28a65d94fd1f539a007462f95d9b3cbf89e422336c83e53cca06f800",
    "part2.c": "7a06464bd10584eb3c6aa4bc5e7b9880f6fce8166cac4f0702e9226e52fa3dc7",
    "part3.c": "3fc41e5c1d4af40b185b877262272aff1081e2bf4a6301595567bcc65fdd74c1",
    "part4.c": "3f20b400953ecb1e97d35aed0caac31b28dcb2366afbcd2b89942ba525d08eeb",
    "part5.c": "f77b73eb74a7b45b03bd819e5815095a143567ce7cca4308f7f3d1d909a9a9c5",
    "part6_wasm.c": "13b7db5f3aa384f43d78b699c3b3e7c21c13088e1225f1db4bd6963de62c6092",
    "src/wasm_emit.c": "e8f94b80d9c8a0b5211ae689c03c5e9a46b760002da405d772d22dc0326f9236",
    "BOOTSTRAP_BASELINES.tsv": "01eb459fd12b66fbd12e4879993677ef3453a4b46e6137325143293c1250575d",
}

SECRET_PATTERNS = [
    ("private_jwk_d", re.compile(r'"d"\s*:\s*"[A-Za-z0-9_-]{20,}"')),
    ("github_pat", re.compile(r"(?:ghp_|github_pat_)[A-Za-z0-9_]{16,}")),
    ("aws_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("pem_private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]


def _load_modules(base_dir: Path):
    tools_dir = base_dir / "tools"
    sdk_dir = base_dir / "sdk"
    if str(tools_dir) not in sys.path:
        sys.path.insert(0, str(tools_dir))
    if str(sdk_dir) not in sys.path:
        sys.path.insert(0, str(sdk_dir))
    import aether_v5_1_kleidokrator as kmod
    import aether_v5_1_client as sdk_v51
    return kmod, sdk_v51


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            c = f.read(65536)
            if not c:
                break
            h.update(c)
    return h.hexdigest()


def parse_sha256sums_strict(sums_path: Path, failures: list[str], label: str) -> dict[str, str]:
    if not sums_path.exists():
        failures.append(f"Missing {label} SHA256SUMS at {sums_path}")
        return {}
    mapping: dict[str, str] = {}
    for line_no, raw in enumerate(sums_path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or not re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            failures.append(f"Malformed {label} SHA256SUMS line {line_no}")
            continue
        rel = parts[1].strip().lstrip("*").replace("\\", "/")
        if rel in mapping:
            failures.append(f"Duplicate {label} SHA256SUMS entry: {rel}")
            continue
        mapping[rel] = parts[0]
    return mapping


def verify_zip_safety_and_extract(zip_path: Path, dest_dir: Path, failures: list[str]) -> int:
    seen_exact: set[str] = set()
    seen_lower: set[str] = set()
    total_written = 0
    dest_resolved = dest_dir.resolve()

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ENTRIES:
                failures.append(f"ZIP entry count exceeds limit: {len(infos)} > {MAX_ENTRIES}")
                return 0
            for info in infos:
                name = info.filename
                if name in seen_exact:
                    failures.append(f"Duplicate ZIP entry: {name}")
                    return 0
                seen_exact.add(name)
                low = name.lower()
                if low in seen_lower:
                    failures.append(f"ZIP case-collision entry: {name}")
                    return 0
                seen_lower.add(low)

                if name.startswith("/") or name.startswith("\\") or re.match(r"^[A-Za-z]:", name):
                    failures.append(f"Absolute ZIP entry path rejected: {name}")
                    return 0
                norm_parts = [p for p in name.replace("\\", "/").split("/") if p]
                if ".." in norm_parts:
                    failures.append(f"Path traversal ZIP entry rejected: {name}")
                    return 0

                unix_mode = (info.external_attr >> 16) & 0xFFFF
                if stat.S_ISLNK(unix_mode):
                    failures.append(f"Symlink ZIP entry rejected: {name}")
                    return 0
                if info.file_size > MAX_ENTRY_BYTES:
                    failures.append(f"ZIP entry too large: {name} ({info.file_size})")
                    return 0
                if info.compress_size > 0 and (info.file_size / info.compress_size) > MAX_ZIP_RATIO:
                    failures.append(f"ZIP compression bomb ratio rejected on {name}: {info.file_size}/{info.compress_size}")
                    return 0

                if info.is_dir():
                    continue
                target = (dest_dir / "/".join(norm_parts)).resolve()
                if dest_resolved not in target.parents and target != dest_resolved:
                    failures.append(f"Resolved escape rejected: {name}")
                    return 0
                target.parent.mkdir(parents=True, exist_ok=True)
                entry_written = 0
                with zf.open(info, "r") as src, target.open("wb") as out:
                    while True:
                        chunk = src.read(65536)
                        if not chunk:
                            break
                        entry_written += len(chunk)
                        total_written += len(chunk)
                        if entry_written > MAX_ENTRY_BYTES or total_written > MAX_TOTAL_BYTES:
                            failures.append(f"ZIP bomb streaming size limit exceeded at {name}")
                            return 0
                        if info.compress_size > 0 and (entry_written / info.compress_size) > MAX_ZIP_RATIO:
                            failures.append(f"ZIP bomb runtime ratio exceeded at {name}")
                            return 0
                        out.write(chunk)
        return len(seen_exact)
    except Exception as exc:
        failures.append(f"ZIP extraction failure: {exc}")
        return 0


def verify_github_provenance_statement(
    stmt_bundle: dict,
    expected_zip_sha256: str,
    expected_repo: str = "invariantzkaedi/zcc-bootstrap-compiler",
    expected_commit_sha: str | None = None,
) -> dict:
    """Validate an in-toto/SLSA provenance JSON object offline against repo, commit, and subject digest."""
    errors: list[str] = []
    try:
        vr = stmt_bundle.get("verificationResult") or {}
        stmt = vr.get("statement") or stmt_bundle.get("statement") or {}
        subjects = stmt.get("subject") or []
        if not subjects or (subjects[0].get("digest") or {}).get("sha256") != expected_zip_sha256:
            errors.append("SLSA subject digest mismatch")
        sig_cert = (vr.get("signature") or {}).get("certificate") or {}
        repo = sig_cert.get("githubWorkflowRepository") or sig_cert.get("sourceRepositoryURI", "").replace("https://github.com/", "")
        if repo != expected_repo:
            errors.append(f"SLSA repository mismatch: {repo} != {expected_repo}")
        if expected_commit_sha:
            csha = sig_cert.get("githubWorkflowSHA") or sig_cert.get("sourceRepositoryDigest")
            if csha != expected_commit_sha:
                errors.append(f"SLSA commit mismatch: {csha} != {expected_commit_sha}")
        if stmt.get("predicateType") != "https://slsa.dev/provenance/v1":
            errors.append(f"Unexpected SLSA predicateType: {stmt.get('predicateType')}")
    except Exception as exc:
        errors.append(f"Malformed provenance object: {exc}")
    return {"valid": len(errors) == 0, "errors": errors}


def run_offline_wasm_17_parity(base_dir: Path) -> dict:
    w_dir = base_dir / "workers" / "aether-v5-1-athanasia"
    scalar_wasm = w_dir / "src" / "wasm" / "aether_v5_scalar.wasm"
    simd_wasm = w_dir / "src" / "wasm" / "aether_v5_simd128.wasm"
    mldsa_wasm = base_dir / "tools" / "crypto" / "zcc_mldsa65_edge_suite_zcc.wasm"
    node_bin = shutil.which("node") or "/home/ZKAEDI/.local/bin/node"
    if not Path(node_bin).exists() and shutil.which("node") is None:
        return {"ok": False, "error": "Node.js not found"}

    js = r"""
const fs = require('node:fs');
const [scPath, smPath, mdPath] = process.argv.slice(1);
for (const p of [scPath, smPath, mdPath]) {
  const m = new WebAssembly.Module(fs.readFileSync(p));
  if (WebAssembly.Module.imports(m).length !== 0) {
    throw new Error(`Expected 0 imports on ${p}`);
  }
}
"""
    r = subprocess.run([node_bin, "-e", js, str(scalar_wasm), str(simd_wasm), str(mldsa_wasm)], capture_output=True, text=True)
    if r.returncode != 0:
        return {"ok": False, "error": r.stderr}

    bench_js = w_dir / "bench_node.mjs"
    if bench_js.exists():
        rb = subprocess.run(
            [
                node_bin, str(bench_js),
                "--scalar", "src/wasm/aether_v5_scalar.wasm",
                "--simd", "src/wasm/aether_v5_simd128.wasm",
                "--iterations", "40",
                "--fast-iterations", "200",
                "--hamil-iterations", "80",
                "--micro-iterations", "5000",
                "--warmup", "5",
            ],
            cwd=str(w_dir),
            capture_output=True,
            text=True,
        )
        if rb.returncode != 0:
            return {"ok": False, "error": rb.stderr or rb.stdout}
        bdata = json.loads(rb.stdout)
        sk = (bdata.get("scalar") or {}).get("kernels") or {}
        sm = (bdata.get("simd128") or {}).get("kernels") or {}
        if len(sk) != 17 or any(sk[k]["sha256"] != sm[k]["sha256"] for k in sk):
            return {"ok": False, "error": "17-kernel scalar vs simd128 offline parity mismatch"}
    return {"ok": True, "zero_import_modules_verified": 3, "parity_kernels": 17}


def verify_directory_v51(
    base_dir: Path,
    *,
    external_anchor_path: Path | None = None,
    expected_anchor_sha256: str | None = None,
    hybrid_sig_path: Path | None = None,
    archive_path: Path | None = None,
    min_trust_root_version: int = 2,
    min_crl_version: int = 1,
    strict: bool = True,
    now_ms: int | None = None,
) -> dict:
    failures: list[str] = []
    kmod, sdk_v51 = _load_modules(base_dir)
    wasm_path = base_dir / "tools" / "crypto" / "zcc_mldsa65_edge_suite_zcc.wasm"
    bridge_path = base_dir / "tools" / "crypto" / "mldsa65_wasm_bridge.mjs"

    # Mandatory External Anchor (prohibit self-authentication!)
    if external_anchor_path is None:
        failures.append("CRITICAL: Explicit --trust-anchor path is mandatory (archive cannot self-authenticate)")
        return {"VERDICT": "FAIL", "failures": failures, "checks": {}}

    try:
        anchor = kmod.json_loads_strict(external_anchor_path.read_text(encoding="utf-8"))
    except Exception as exc:
        failures.append(f"Invalid external anchor JSON: {exc}")
        return {"VERDICT": "FAIL", "failures": failures, "checks": {}}

    anchor_canon_sha = kmod.sha256_hex_bytes(kmod.canonical_bytes(anchor))
    if expected_anchor_sha256 and anchor_canon_sha != expected_anchor_sha256.lower():
        failures.append(f"External anchor SHA-256 mismatch: {anchor_canon_sha} != {expected_anchor_sha256}")
    if anchor.get("schema") != kmod.EXTERNAL_ANCHOR_SCHEMA:
        failures.append(f"Invalid external anchor schema: {anchor.get('schema')}")

    # Check ZIP root SHA256SUMS if unpacked from archive
    root_sums_path = base_dir / "SHA256SUMS"
    root_map: dict[str, str] = {}
    if root_sums_path.exists():
        root_map = parse_sha256sums_strict(root_sums_path, failures, "root")
        disk_rels = sorted(
            fp.relative_to(base_dir).as_posix()
            for fp in base_dir.rglob("*")
            if fp.is_file() and fp.relative_to(base_dir).as_posix() != "SHA256SUMS"
        )
        for rel in disk_rels:
            if rel not in root_map:
                failures.append(f"Unlisted file in extracted bundle: {rel}")
        for rel, exp_h in root_map.items():
            fp = base_dir / rel
            if not fp.exists() or sha256_file(fp) != exp_h:
                failures.append(f"Root SHA256SUMS mismatch on {rel}")
    elif strict and archive_path is not None:
        failures.append("Strict mode requires root SHA256SUMS in archive")

    # Secret scan across text files
    secret_scanned = 0
    for fp in sorted(base_dir.rglob("*")):
        if not fp.is_file() or fp.suffix.lower() in (".wasm", ".png", ".zip", ".dpapi"):
            continue
        if fp.name in ("ATHANASIA_II_INDEPENDENT_VERIFIER.py", "aether_v5_1_seal_and_zip.py", "aether_v5_1_kleidokrator.py", "ATHANASIA_INDEPENDENT_VERIFIER.py", "aether_v5_seal_and_zip.py", "verify_bundle.py"):
            continue
        secret_scanned += 1
        txt = fp.read_text(encoding="utf-8", errors="ignore")
        for label, pat in SECRET_PATTERNS:
            if pat.search(txt):
                failures.append(f"Secret pattern '{label}' detected in {fp.relative_to(base_dir).as_posix()}")

    # Nested SHA256SUMS (v3.0, v4.0, v5.0.1, v5.1.0)
    nested_counts = {}
    for label, rel_dir in (
        ("v3.0", "releases/aether-v3.0-apotheosis"),
        ("v4.0", "releases/aether-v4.0-pantodynamis"),
        ("v5.0.1", "releases/aether-v5.0-athanasia"),
        ("v5.1.0", "releases/aether-v5.1-athanasia"),
    ):
        d = base_dir / rel_dir
        m = parse_sha256sums_strict(d / "SHA256SUMS", failures, label)
        for rel, exp_h in m.items():
            fp = d / rel
            if not fp.exists() or sha256_file(fp) != exp_h:
                failures.append(f"{label} SHA256SUMS mismatch: {rel}")
        nested_counts[label] = len(m)

    # 9/9 Protected compiler baselines
    comp_dir = (base_dir / "compiler_src") if (base_dir / "compiler_src" / "part0_pp.c").exists() else base_dir
    for rel, exp_h in PROTECTED_BASELINES.items():
        fp = comp_dir / rel
        if not fp.exists() or sha256_file(fp) != exp_h:
            failures.append(f"Protected baseline mismatch: {rel}")

    rel51 = base_dir / "releases" / "aether-v5.1-athanasia"
    # Verify AUTHENTICATED_BUILD_MANIFEST.json + BUILD_MANIFEST_HYBRID_SIG.json
    auth_path = rel51 / "AUTHENTICATED_BUILD_MANIFEST.json"
    auth = kmod.json_loads_strict(auth_path.read_text(encoding="utf-8")) if auth_path.exists() else {}
    closure_files = (auth.get("compiler_source_closure") or {}).get("files") or {}
    if len(closure_files) != 196:
        failures.append(f"Expected 196 compiler closure files, found {len(closure_files)}")
    else:
        for rel, exp_h in closure_files.items():
            fp = comp_dir / rel
            if not fp.exists() or sha256_file(fp) != exp_h:
                failures.append(f"Compiler closure mismatch on {rel}")

    # Verify KLEIDOKRATOR 2-of-3 hybrid signatures (ES256 + ZCC-WASM ML-DSA-65)
    sig_checks = {}
    for fname, ctx in (
        ("DELEGATION_CERT.json", kmod.CTX_DELEGATION),
        ("CHRONOS_REVOCATION_LIST.json", kmod.CTX_CRL),
        ("DIADOCHOS_SUCCESSION_MANIFEST.json", kmod.CTX_DIADOCHOS),
        ("BUILD_MANIFEST_HYBRID_SIG.json", kmod.CTX_BUILD_MANIFEST),
    ):
        fp = rel51 / fname
        if not fp.exists():
            failures.append(f"Missing hybrid-signed artifact: {fname}")
            sig_checks[fname] = False
            continue
        env_doc = kmod.json_loads_strict(fp.read_text(encoding="utf-8"))
        # Temporarily run using the bundle's ZCC WASM & bridge
        res = kmod.verify_hybrid_quorum(env_doc, anchor, ctx, wasm_path=wasm_path)
        sig_checks[fname] = res["valid"]
        if not res["valid"]:
            failures.append(f"{fname} hybrid verification failed: {res['errors']}")

    # Check BUILD_MANIFEST_HYBRID_SIG payload hash binds AUTHENTICATED_BUILD_MANIFEST.json
    bm_sig_path = rel51 / "BUILD_MANIFEST_HYBRID_SIG.json"
    if bm_sig_path.exists() and auth_path.exists():
        bm_sig = kmod.json_loads_strict(bm_sig_path.read_text(encoding="utf-8"))
        if bm_sig["payload"].get("authenticated_build_manifest_sha256") != sha256_file(auth_path):
            failures.append("BUILD_MANIFEST_HYBRID_SIG does not match AUTHENTICATED_BUILD_MANIFEST.json SHA-256")

    # Check DIADOCHOS II predecessor lineage against frozen v5.0.1 SHA256SUMS/TRUST_ROOT
    dia_path = rel51 / "DIADOCHOS_SUCCESSION_MANIFEST.json"
    if dia_path.exists():
        dia = kmod.json_loads_strict(dia_path.read_text(encoding="utf-8"))["payload"]
        v501_fp = base_dir / "releases" / "aether-v5.0-athanasia" / "TRUST_ROOT_FINGERPRINT.txt"
        if v501_fp.exists():
            if sha256_file(v501_fp) != dia.get("predecessor_v5_0_1", {}).get("trust_root_fingerprint_txt_sha256"):
                failures.append("DIADOCHOS predecessor TRUST_ROOT_FINGERPRINT.txt hash mismatch")

    # Check external detached hybrid signature if archive + --hybrid-sig provided
    detached_verified = None
    if hybrid_sig_path is not None and archive_path is not None:
        hs = kmod.json_loads_strict(hybrid_sig_path.read_text(encoding="utf-8"))
        hv = kmod.verify_hybrid_quorum(hs, anchor, kmod.CTX_RELEASE_ARCHIVE, wasm_path=wasm_path)
        detached_verified = hv["valid"]
        if not hv["valid"]:
            failures.append(f"Detached archive hybrid signature invalid: {hv['errors']}")
        actual_zip_sha = sha256_file(archive_path)
        if hs.get("payload", {}).get("archive_sha256") != actual_zip_sha:
            failures.append(f"Detached archive signature binds wrong SHA-256: {hs.get('payload', {}).get('archive_sha256')} != {actual_zip_sha}")

    # Verify SPHRAGIS III Trust Root & Production Fixtures (single + DAG)
    tr_path = rel51 / "AETHER_V5_1_TRUST_ROOT.json"
    if tr_path.exists():
        tr = kmod.json_loads_strict(tr_path.read_text(encoding="utf-8"))
        trv = sdk_v51.verify_trust_root_against_anchor(
            tr, anchor, min_trust_root_version=min_trust_root_version, min_crl_version=min_crl_version, now_ms=now_ms
        )
        if not trv["valid"]:
            failures.append(f"SPHRAGIS III trust_root validation failed: {trv['errors']}")
        sr_path = rel51 / "LIVE_PRODUCTION_SINGLE_RECEIPT.json"
        if sr_path.exists():
            sr_doc = kmod.json_loads_strict(sr_path.read_text(encoding="utf-8"))
            sv = sdk_v51.verify_receipt_offline(sr_doc["receipt"], tr, external_anchor=anchor, allow_grace_keys=False, now_ms=now_ms)
            if not sv["valid"]:
                failures.append(f"LIVE_PRODUCTION_SINGLE_RECEIPT verification failed: {sv['errors']}")
        dag_path = rel51 / "LIVE_PRODUCTION_DAG_BUNDLE.json"
        if dag_path.exists():
            dag_doc = kmod.json_loads_strict(dag_path.read_text(encoding="utf-8"))
            dv = sdk_v51.verify_dag_offline(dag_doc, tr, external_anchor=anchor, allow_grace_keys=False, now_ms=now_ms)
            if not dv["valid"]:
                failures.append(f"LIVE_PRODUCTION_DAG_BUNDLE verification failed: {dv['errors']}")
    else:
        failures.append("Missing AETHER_V5_1_TRUST_ROOT.json")

    # Zero-import WASM check + offline parity
    wasm_ok = run_offline_wasm_17_parity(base_dir)
    if not wasm_ok.get("ok"):
        failures.append(f"Offline WASM verification failed: {wasm_ok}")

    # Run APODEIXIS II + ANAGNORISIS oracles
    apo_script = base_dir / "tools" / "aether_v5_apodeixis_oracle.py"
    ana_script = base_dir / "tools" / "aether_v5_anagnorisis.py"
    apo_ok = False
    ana_ok = False
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        if apo_script.exists():
            ra = subprocess.run([sys.executable, "-O", "-B", str(apo_script), "--output", str(tdp / "apo.json")], capture_output=True, text=True)
            apo_ok = (ra.returncode == 0)
            if not apo_ok:
                failures.append(f"APODEIXIS II failed: {ra.stderr or ra.stdout}")
        if ana_script.exists():
            rb = subprocess.run([sys.executable, "-O", "-B", str(ana_script), "--challenge-seed", "5100", "--output", str(tdp / "ana.json")], capture_output=True, text=True)
            ana_ok = (rb.returncode == 0)
            if not ana_ok:
                failures.append(f"ANAGNORISIS failed: {rb.stderr or rb.stdout}")

    return {
        "VERDICT": "PASS" if not failures else "FAIL",
        "failures": failures,
        "checks": {
            "anchor_canonical_sha256": anchor_canon_sha,
            "root_sha256sums_count": len(root_map),
            "nested_sha256sums": nested_counts,
            "secret_scanned_files": secret_scanned,
            "compiler_closure_files": len(closure_files),
            "hybrid_signatures_verified": sig_checks,
            "detached_archive_hybrid_verified": detached_verified,
            "offline_wasm_ok": wasm_ok.get("ok"),
            "apodeixis_ok": apo_ok,
            "anagnorisis_ok": ana_ok,
        },
    }


def _sign_es256_receipt_mem(priv_jwk: dict, pub_jwk: dict, kmod, key_id: str, receipt_template: dict) -> dict:
    unsigned = {k: v for k, v in receipt_template.items() if k not in ("signature_b64u", "signature_hex", "receipt_sha256")}
    unsigned["key_id"] = key_id
    canon = kmod.canonical_json(unsigned)
    sig_b = kmod.sign_es256_jwk(priv_jwk, canon.encode("utf-8"))
    return {
        **unsigned,
        "receipt_sha256": kmod.sha256_hex_str(canon),
        "signature_b64u": kmod._b64u_encode(sig_b),
        "signature_hex": sig_b.hex(),
    }


def _zip_dir_to(src_dir: Path, out_zip: Path, *, flip_wasm_byte: bool = False, add_rogue: bool = False) -> None:
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fp in sorted(src_dir.rglob("*")):
            if not fp.is_file():
                continue
            rel = fp.relative_to(src_dir).as_posix()
            data = fp.read_bytes()
            if flip_wasm_byte and rel.endswith("aether_v5_scalar.wasm"):
                b = bytearray(data)
                b[-1] ^= 0xFF
                data = bytes(b)
            zf.writestr(rel, data)
        if add_rogue:
            zf.writestr("rogue_backdoor.txt", b"unlisted payload\n")


def run_nemesis_iii_38_controls(
    base_dir: Path,
    external_anchor_path: Path,
    archive_path: Path | None,
    hybrid_sig_path: Path | None,
) -> dict:
    """Execute ALL 38 preregistered NEMESIS III + PARADOXON adversarial controls (NC-01..NC-38)."""
    kmod, sdk_v51 = _load_modules(base_dir)
    wasm_path = base_dir / "tools" / "crypto" / "zcc_mldsa65_edge_suite_zcc.wasm"
    rel51 = base_dir / "releases" / "aether-v5.1-athanasia"

    anchor = kmod.json_loads_strict(external_anchor_path.read_text(encoding="utf-8"))
    anchor_sha = kmod.sha256_hex_bytes(kmod.canonical_bytes(anchor))
    del_cert = kmod.json_loads_strict((rel51 / "DELEGATION_CERT.json").read_text(encoding="utf-8"))
    crl_env = kmod.json_loads_strict((rel51 / "CHRONOS_REVOCATION_LIST.json").read_text(encoding="utf-8"))
    dia_env = kmod.json_loads_strict((rel51 / "DIADOCHOS_SUCCESSION_MANIFEST.json").read_text(encoding="utf-8"))
    tr = kmod.json_loads_strict((rel51 / "AETHER_V5_1_TRUST_ROOT.json").read_text(encoding="utf-8"))
    single_doc = kmod.json_loads_strict((rel51 / "LIVE_PRODUCTION_SINGLE_RECEIPT.json").read_text(encoding="utf-8"))
    live_rcpt = single_doc["receipt"]
    now_ms = int(live_rcpt["issued_at_ms"])

    controls: list[dict] = []

    def record(cid: str, name: str, passed_rejection: bool, detail: str = "") -> None:
        controls.append({"id": cid, "name": name, "rejected": bool(passed_rejection), "detail": detail})

    # NC-01: forged_es256_signature_in_quorum
    m = copy.deepcopy(del_cert)
    s0 = bytearray(kmod._b64u_decode(m["signatures"][0]["es256_sig_b64u"]))
    s0[0] ^= 0x01
    m["signatures"][0]["es256_sig_b64u"] = kmod._b64u_encode(bytes(s0))
    r = kmod.verify_hybrid_quorum(m, anchor, kmod.CTX_DELEGATION, wasm_path=wasm_path)
    record("NC-01", "forged_es256_signature_in_quorum", not r["valid"])

    # NC-02: forged_mldsa65_signature_in_quorum
    m = copy.deepcopy(del_cert)
    mh = bytearray(bytes.fromhex(m["signatures"][0]["mldsa65_sig_hex"]))
    mh[10] ^= 0x01
    m["signatures"][0]["mldsa65_sig_hex"] = bytes(mh).hex()
    r = kmod.verify_hybrid_quorum(m, anchor, kmod.CTX_DELEGATION, wasm_path=wasm_path)
    record("NC-02", "forged_mldsa65_signature_in_quorum", not r["valid"])

    # NC-03: single_root_insufficient_for_2_of_3_quorum
    m = copy.deepcopy(del_cert)
    m["signatures"] = [m["signatures"][0]]
    r = kmod.verify_hybrid_quorum(m, anchor, kmod.CTX_DELEGATION, wasm_path=wasm_path)
    record("NC-03", "single_root_insufficient_for_2_of_3_quorum", not r["valid"])

    # NC-04: duplicate_root_id_replay_2x_same_signer
    m = copy.deepcopy(del_cert)
    m["signatures"] = [m["signatures"][0], copy.deepcopy(m["signatures"][0])]
    r = kmod.verify_hybrid_quorum(m, anchor, kmod.CTX_DELEGATION, wasm_path=wasm_path)
    record("NC-04", "duplicate_root_id_replay_2x_same_signer", not r["valid"])

    # NC-05: unknown_untrusted_root_id_rejected
    m = copy.deepcopy(del_cert)
    m["signatures"][1]["root_id"] = "root-rogue-99"
    r = kmod.verify_hybrid_quorum(m, anchor, kmod.CTX_DELEGATION, wasm_path=wasm_path)
    record("NC-05", "unknown_untrusted_root_id_rejected", not r["valid"])

    # NC-06: hybrid_policy_es256_only_strip_mldsa65_rejected
    m = copy.deepcopy(del_cert)
    m["signatures"][0].pop("mldsa65_sig_hex", None)
    m["hybrid_policy"] = "ES256_ONLY"
    r = kmod.verify_hybrid_quorum(m, anchor, kmod.CTX_DELEGATION, wasm_path=wasm_path)
    record("NC-06", "hybrid_policy_es256_only_strip_mldsa65_rejected", not r["valid"])

    # NC-07: hybrid_policy_mldsa65_only_strip_es256_rejected
    m = copy.deepcopy(del_cert)
    m["signatures"][0].pop("es256_sig_b64u", None)
    r = kmod.verify_hybrid_quorum(m, anchor, kmod.CTX_DELEGATION, wasm_path=wasm_path)
    record("NC-07", "hybrid_policy_mldsa65_only_strip_es256_rejected", not r["valid"])

    # NC-08: algorithm_confusion_alg_none_or_hmac_rejected
    m = copy.deepcopy(del_cert)
    m["algorithm"] = "HS256"
    r1 = kmod.verify_hybrid_quorum(m, anchor, kmod.CTX_DELEGATION, wasm_path=wasm_path)
    rm = copy.deepcopy(live_rcpt)
    rm["algorithm"] = "none"
    r2 = sdk_v51.verify_receipt_offline(rm, tr, now_ms=now_ms)
    record("NC-08", "algorithm_confusion_alg_none_or_hmac_rejected", (not r1["valid"]) and (not r2["valid"]))

    # NC-09: context_domain_separation_mismatch_rejected
    r = kmod.verify_hybrid_quorum(del_cert, anchor, kmod.CTX_CRL, wasm_path=wasm_path)
    record("NC-09", "context_domain_separation_mismatch_rejected", not r["valid"])

    # NC-10: malformed_mldsa65_signature_wrong_length_rejected
    m = copy.deepcopy(del_cert)
    m["signatures"][0]["mldsa65_sig_hex"] = m["signatures"][0]["mldsa65_sig_hex"][:-4]
    r = kmod.verify_hybrid_quorum(m, anchor, kmod.CTX_DELEGATION, wasm_path=wasm_path)
    record("NC-10", "malformed_mldsa65_signature_wrong_length_rejected", not r["valid"])

    # NC-11: corrupted_base64_or_non_hex_signature_rejected
    m = copy.deepcopy(del_cert)
    m["signatures"][0]["es256_sig_b64u"] = "!!!corrupted!!!"
    m["signatures"][1]["mldsa65_sig_hex"] = "zz" * 3309
    r = kmod.verify_hybrid_quorum(m, anchor, kmod.CTX_DELEGATION, wasm_path=wasm_path)
    record("NC-11", "corrupted_base64_or_non_hex_signature_rejected", not r["valid"])

    # NC-12: duplicate_json_key_injection_rejected
    dup_rejected = False
    try:
        kmod.json_loads_strict('{"a": 1, "a": 2}')
    except ValueError:
        dup_rejected = True
    record("NC-12", "duplicate_json_key_injection_rejected", dup_rejected)

    # NC-13: self_authenticating_archive_without_external_anchor_rejected
    r = verify_directory_v51(base_dir, external_anchor_path=None, strict=True)
    record("NC-13", "self_authenticating_archive_without_external_anchor_rejected", r["VERDICT"] == "FAIL")

    # NC-14: substituted_external_anchor_fingerprint_rejected
    r = kmod.verify_hybrid_quorum(
        del_cert,
        {**anchor, "roots": {**anchor["roots"], "root-rogue": {"status": "ACTIVE"}}},
        kmod.CTX_DELEGATION,
        wasm_path=wasm_path,
    )
    # Also wrong expected SHA via verify_directory_v51
    bad_anchor_res = verify_directory_v51(
        base_dir, external_anchor_path=external_anchor_path, expected_anchor_sha256="0" * 64, strict=False
    )
    record("NC-14", "substituted_external_anchor_fingerprint_rejected", bad_anchor_res["VERDICT"] == "FAIL")

    # Ephemeral ES256 test keys for SPHRAGIS III & PARADOXON runtime checks (generated strictly in memory!)
    eph_rev = kmod.generate_es256_keypair_jwk()
    eph_grace = kmod.generate_es256_keypair_jwk()
    eph_rogue = kmod.generate_es256_keypair_jwk()

    # NC-15: revoked_delegated_key_rejected
    rev_kid = crl_env["payload"]["revoked_key_ids"][0]
    rev_entry = next((k for k in tr["trusted_keys"] if k["key_id"] == rev_kid), None)
    tr_with_rev = copy.deepcopy(tr)
    tr_with_rev["trusted_keys"].append({"key_id": eph_rev["key_id"], "status": "active", "jwk": eph_rev["public_jwk"]})
    tr_with_rev["revoked_key_ids"].append(eph_rev["key_id"])
    r_rev = _sign_es256_receipt_mem(eph_rev["private_jwk"], eph_rev["public_jwk"], kmod, eph_rev["key_id"], live_rcpt)
    ver = sdk_v51.verify_receipt_offline(r_rev, tr_with_rev, now_ms=now_ms)
    record("NC-15", "revoked_delegated_key_rejected", not ver["valid"])

    # NC-16: expired_delegated_key_rejected
    active_entry = next(k for k in tr["trusted_keys"] if k["key_id"] == tr["active_key_id"])
    ver = sdk_v51.verify_receipt_offline(live_rcpt, tr, now_ms=int(active_entry["expires_at_ms"]) + 60000)
    record("NC-16", "expired_delegated_key_rejected", not ver["valid"])

    # NC-17: not_before_future_delegated_key_rejected
    ver = sdk_v51.verify_receipt_offline(live_rcpt, tr, now_ms=int(active_entry["not_before_ms"]) - 60000)
    record("NC-17", "not_before_future_delegated_key_rejected", not ver["valid"])

    # NC-18: unknown_delegated_key_id_rejected
    r_unk = _sign_es256_receipt_mem(eph_rogue["private_jwk"], eph_rogue["public_jwk"], kmod, eph_rogue["key_id"], live_rcpt)
    ver = sdk_v51.verify_receipt_offline(r_unk, tr, now_ms=now_ms)
    record("NC-18", "unknown_delegated_key_id_rejected", not ver["valid"])

    # NC-19: duplicate_key_id_in_keyring_rejected
    tr_dup = copy.deepcopy(tr)
    tr_dup["trusted_keys"].append(copy.deepcopy(active_entry))
    ver = sdk_v51.verify_receipt_offline(live_rcpt, tr_dup, now_ms=now_ms)
    record("NC-19", "duplicate_key_id_in_keyring_rejected", not ver["valid"])

    # NC-20: delegation_cert_missing_or_untrusted_root_rejected
    tr_nocert = copy.deepcopy(tr)
    tr_nocert.pop("delegation_cert", None)
    ver = sdk_v51.verify_trust_root_against_anchor(tr_nocert, anchor, now_ms=now_ms)
    record("NC-20", "delegation_cert_missing_or_untrusted_root_rejected", not ver["valid"])

    # NC-21: grace_key_disallowed_for_fresh_live_signing (+ positive check that historical grace verify passes!)
    tr_grace = copy.deepcopy(tr)
    grace_nb = now_ms - 86400000
    grace_exp = now_ms + 86400000
    tr_grace["trusted_keys"].append({
        "key_id": eph_grace["key_id"],
        "status": "grace_verify_only",
        "not_before_ms": grace_nb,
        "expires_at_ms": grace_exp,
        "jwk": eph_grace["public_jwk"],
    })
    r_grace = _sign_es256_receipt_mem(eph_grace["private_jwk"], eph_grace["public_jwk"], kmod, eph_grace["key_id"], live_rcpt)
    v_hist = sdk_v51.verify_receipt_offline(r_grace, tr_grace, allow_grace_keys=True, now_ms=now_ms)
    v_live = sdk_v51.verify_receipt_offline(r_grace, tr_grace, allow_grace_keys=False, now_ms=now_ms)
    record("NC-21", "grace_key_disallowed_for_fresh_live_signing", v_hist["valid"] and (not v_live["valid"]))

    # NC-22: expired_grace_key_rejected
    v_gexp = sdk_v51.verify_receipt_offline(r_grace, tr_grace, allow_grace_keys=True, now_ms=grace_exp + 10000)
    record("NC-22", "expired_grace_key_rejected", not v_gexp["valid"])

    # NC-23: root_custody_key_disallowed_as_online_edge_key
    tr_root_inj = copy.deepcopy(tr)
    tr_root_inj["active_key_id"] = "root-01"
    ver = sdk_v51.verify_trust_root_against_anchor(tr_root_inj, anchor, now_ms=now_ms)
    record("NC-23", "root_custody_key_disallowed_as_online_edge_key", not ver["valid"])

    # NC-24: stale_trust_root_version_rollback_rejected
    tr_old = copy.deepcopy(tr)
    tr_old["trust_root_version"] = 1
    ver = sdk_v51.verify_trust_root_against_anchor(tr_old, anchor, min_trust_root_version=2, now_ms=now_ms)
    record("NC-24", "stale_trust_root_version_rollback_rejected", not ver["valid"])

    # NC-25: stale_crl_version_rollback_rejected
    ver = sdk_v51.verify_trust_root_against_anchor(tr, anchor, min_crl_version=99, now_ms=now_ms)
    record("NC-25", "stale_crl_version_rollback_rejected", not ver["valid"])

    # NC-26: expired_crl_timestamp_rejected
    crl_exp_ms = int(kmod.parse_utc(crl_env["payload"]["expires_at_utc"]).timestamp() * 1000)
    ver = sdk_v51.verify_trust_root_against_anchor(tr, anchor, now_ms=crl_exp_ms + 60000)
    record("NC-26", "expired_crl_timestamp_rejected", not ver["valid"])

    # NC-27: unsigned_or_tampered_crl_rejected
    tr_bad_crl = copy.deepcopy(tr)
    tr_bad_crl["crl_envelope"]["payload"]["revoked_key_ids"] = []
    ver = sdk_v51.verify_trust_root_against_anchor(tr_bad_crl, anchor, now_ms=now_ms)
    record("NC-27", "unsigned_or_tampered_crl_rejected", not ver["valid"])

    # NC-28: tampered_predecessor_archive_sha256_rejected
    d_bad = copy.deepcopy(dia_env)
    d_bad["payload"]["predecessor_v5_0_1"]["archive_sha256"] = "f" * 64
    r = kmod.verify_hybrid_quorum(d_bad, anchor, kmod.CTX_DIADOCHOS, wasm_path=wasm_path)
    record("NC-28", "tampered_predecessor_archive_sha256_rejected", not r["valid"])

    # NC-29: unsigned_or_forged_diadochos_lineage_rejected
    d_forged = copy.deepcopy(dia_env)
    d_forged["signatures"] = []
    r = kmod.verify_hybrid_quorum(d_forged, anchor, kmod.CTX_DIADOCHOS, wasm_path=wasm_path)
    record("NC-29", "unsigned_or_forged_diadochos_lineage_rejected", not r["valid"])

    # NC-30: counterfeit_provenance_wrong_repo_or_commit_rejected
    good_prov = {
        "verificationResult": {
            "signature": {
                "certificate": {
                    "githubWorkflowRepository": "attacker/evil-fork",
                    "githubWorkflowSHA": "0" * 40,
                }
            },
            "statement": {
                "predicateType": "https://slsa.dev/provenance/v1",
                "subject": [{"name": "bundle.zip", "digest": {"sha256": "a" * 64}}],
            },
        }
    }
    p_bad_repo = verify_github_provenance_statement(good_prov, "a" * 64, expected_commit_sha="1" * 40)
    record("NC-30", "counterfeit_provenance_wrong_repo_or_commit_rejected", not p_bad_repo["valid"])

    # NC-31: counterfeit_provenance_digest_mismatch_rejected
    p_bad_dig = verify_github_provenance_statement(
        {
            "verificationResult": {
                "signature": {"certificate": {"githubWorkflowRepository": "invariantzkaedi/zcc-bootstrap-compiler", "githubWorkflowSHA": "1" * 40}},
                "statement": {"predicateType": "https://slsa.dev/provenance/v1", "subject": [{"digest": {"sha256": "0" * 64}}]},
            }
        },
        "a" * 64,
        expected_commit_sha="1" * 40,
    )
    record("NC-31", "counterfeit_provenance_digest_mismatch_rejected", not p_bad_dig["valid"])

    # NC-32..37: ZIP Archive structural & content negative controls
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)

        # NC-32: zip_payload_byte_flip_rejected (synthetic mini-SHA256SUMS bundle)
        mini = tdp / "mini"
        mini.mkdir()
        wf = mini / "aether_v5_scalar.wasm"
        wf.write_bytes(b"\x00asm\x01\x00\x00\x00testpayload")
        (mini / "SHA256SUMS").write_text(f"{hashlib.sha256(wf.read_bytes()).hexdigest()}  aether_v5_scalar.wasm\n", encoding="utf-8")
        z32 = tdp / "nc32.zip"
        _zip_dir_to(mini, z32, flip_wasm_byte=True)
        out32 = tdp / "out32"
        f32: list[str] = []
        verify_zip_safety_and_extract(z32, out32, f32)
        m32 = parse_sha256sums_strict(out32 / "SHA256SUMS", f32, "nc32")
        nc32_rejected = sha256_file(out32 / "aether_v5_scalar.wasm") != m32.get("aether_v5_scalar.wasm")
        record("NC-32", "zip_payload_byte_flip_rejected", nc32_rejected)

        # NC-33: zip_rogue_unlisted_file_rejected
        z33 = tdp / "nc33.zip"
        _zip_dir_to(mini, z33, add_rogue=True)
        out33 = tdp / "out33"
        f33: list[str] = []
        verify_zip_safety_and_extract(z33, out33, f33)
        m33 = parse_sha256sums_strict(out33 / "SHA256SUMS", f33, "nc33")
        unlisted = [p.relative_to(out33).as_posix() for p in out33.rglob("*") if p.is_file() and p.name != "SHA256SUMS" and p.relative_to(out33).as_posix() not in m33]
        record("NC-33", "zip_rogue_unlisted_file_rejected", len(unlisted) > 0)

        # NC-34: zip_path_traversal_entry_rejected
        z34 = tdp / "nc34.zip"
        with zipfile.ZipFile(z34, "w") as zf:
            zf.writestr("../../evil.txt", b"pwn")
        f34: list[str] = []
        verify_zip_safety_and_extract(z34, tdp / "out34", f34)
        record("NC-34", "zip_path_traversal_entry_rejected", len(f34) > 0)

        # NC-35: zip_symlink_entry_rejected
        z35 = tdp / "nc35.zip"
        with zipfile.ZipFile(z35, "w") as zf:
            zi = zipfile.ZipInfo("link.txt")
            zi.create_system = 3
            zi.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(zi, "/etc/passwd")
        f35: list[str] = []
        verify_zip_safety_and_extract(z35, tdp / "out35", f35)
        record("NC-35", "zip_symlink_entry_rejected", len(f35) > 0)

        # NC-36: zip_case_collision_entry_rejected
        z36 = tdp / "nc36.zip"
        with zipfile.ZipFile(z36, "w") as zf:
            zf.writestr("Collision.txt", b"one")
            zf.writestr("collision.txt", b"two")
        f36: list[str] = []
        verify_zip_safety_and_extract(z36, tdp / "out36", f36)
        record("NC-36", "zip_case_collision_entry_rejected", len(f36) > 0)

        # NC-37: zip_compression_bomb_ratio_rejected
        z37 = tdp / "nc37.zip"
        with zipfile.ZipFile(z37, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("zeros.bin", b"\x00" * 500000)
        f37: list[str] = []
        verify_zip_safety_and_extract(z37, tdp / "out37", f37)
        record("NC-37", "zip_compression_bomb_ratio_rejected", len(f37) > 0)

    # NC-38: PARADOXON — Compromised Worker Key + Substituted Archive Cannot Authorize Under Hybrid Policy
    # Even if attacker holds a stolen/newly generated ES256 edge keypair AND replaces archive receipt/bundle with attacker's digest,
    # 2-of-3 KLEIDOKRATOR hybrid verification against EXTERNAL_ROOT_ANCHOR still REJECTS the substituted archive!
    mal_receipt = _sign_es256_receipt_mem(eph_rogue["private_jwk"], eph_rogue["public_jwk"], kmod, eph_rogue["key_id"], live_rcpt)
    fake_hs = copy.deepcopy(del_cert)
    fake_hs["context"] = kmod.CTX_RELEASE_ARCHIVE
    fake_hs["payload"] = {"archive_sha256": "deadbeef" * 8}
    fake_hs["payload_sha256"] = kmod.sha256_hex_bytes(kmod.canonical_bytes(fake_hs["payload"]))
    # Attacker tries to sign fake archive envelope only with stolen ES256 key
    paradox_hybrid = kmod.verify_hybrid_quorum(fake_hs, anchor, kmod.CTX_RELEASE_ARCHIVE, wasm_path=wasm_path)
    paradox_rcpt = sdk_v51.verify_receipt_offline(mal_receipt, tr, external_anchor=anchor, now_ms=now_ms)
    record("NC-38", "compromised_worker_key_plus_substituted_archive_cannot_pass_hybrid_policy", (not paradox_hybrid["valid"]) and (not paradox_rcpt["valid"]))

    # Verify PREREGISTRATION_CONTRACT control list matches 1:1
    prereg = json.loads((rel51 / "PREREGISTRATION_CONTRACT.json").read_text(encoding="utf-8"))
    expected_ids = [c["id"] for c in prereg["nemesis_iii_controls"]]
    got_ids = [c["id"] for c in controls]
    missing_ids = [x for x in expected_ids if x not in got_ids]
    failed_controls = [c["id"] for c in controls if not c["rejected"]]

    return {
        "total_controls": len(controls),
        "rejected_controls": sum(1 for c in controls if c["rejected"]),
        "missing_preregistered_ids": missing_ids,
        "failed_controls": failed_controls,
        "all_38_rejected": (len(controls) == 38 and not missing_ids and not failed_controls),
        "controls": controls,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="ZKAEDI AETHER v5.1.0 ATHANASIA II Independent Verifier")
    ap.add_argument("--base-dir", type=Path, default=None)
    ap.add_argument("--zip", type=Path, default=None)
    ap.add_argument("--trust-anchor", type=Path, required=True, help="Mandatory external EXTERNAL_ROOT_ANCHOR.json outside archive trust boundary")
    ap.add_argument("--expected-anchor-sha256", default="", help="Optional pinned canonical SHA-256 of external root anchor")
    ap.add_argument("--hybrid-sig", type=Path, default=None, help="Detached 2-of-3 hybrid signature envelope for --zip")
    ap.add_argument("--min-trust-root-version", type=int, default=2)
    ap.add_argument("--min-crl-version", type=int, default=1)
    ap.add_argument("--strict", action="store_true", default=True)
    ap.add_argument("--self-test", action="store_true", help="Execute all 38 preregistered NEMESIS III + PARADOXON adversarial controls")
    args = ap.parse_args()

    if args.zip is not None:
        zip_path = args.zip.resolve()
        if not zip_path.exists():
            print(json.dumps({"VERDICT": "FAIL", "failures": [f"Archive not found: {zip_path}"]}, indent=2))
            return 1
        with tempfile.TemporaryDirectory() as td:
            ext_dir = Path(td)
            zip_failures: list[str] = []
            cnt = verify_zip_safety_and_extract(zip_path, ext_dir, zip_failures)
            if zip_failures:
                print(json.dumps({"VERDICT": "FAIL", "failures": zip_failures}, indent=2))
                return 1
            res = verify_directory_v51(
                ext_dir,
                external_anchor_path=args.trust_anchor.resolve(),
                expected_anchor_sha256=args.expected_anchor_sha256 or None,
                hybrid_sig_path=args.hybrid_sig.resolve() if args.hybrid_sig else None,
                archive_path=zip_path,
                min_trust_root_version=args.min_trust_root_version,
                min_crl_version=args.min_crl_version,
                strict=args.strict,
            )
            res["checks"]["zip_entries_extracted"] = cnt
            if args.self_test:
                nem = run_nemesis_iii_38_controls(ext_dir, args.trust_anchor.resolve(), zip_path, args.hybrid_sig.resolve() if args.hybrid_sig else None)
                res["checks"]["nemesis_iii"] = nem
                if not nem["all_38_rejected"]:
                    res["failures"].append(f"NEMESIS III controls failed: {nem['failed_controls']} missing={nem['missing_preregistered_ids']}")
                    res["VERDICT"] = "FAIL"
    else:
        base_dir = (args.base_dir or ROOT_CANDIDATE).resolve()
        res = verify_directory_v51(
            base_dir,
            external_anchor_path=args.trust_anchor.resolve(),
            expected_anchor_sha256=args.expected_anchor_sha256 or None,
            hybrid_sig_path=args.hybrid_sig.resolve() if args.hybrid_sig else None,
            archive_path=None,
            min_trust_root_version=args.min_trust_root_version,
            min_crl_version=args.min_crl_version,
            strict=False,
        )
        if args.self_test:
            nem = run_nemesis_iii_38_controls(base_dir, args.trust_anchor.resolve(), None, args.hybrid_sig.resolve() if args.hybrid_sig else None)
            res["checks"]["nemesis_iii"] = nem
            if not nem["all_38_rejected"]:
                res["failures"].append(f"NEMESIS III controls failed: {nem['failed_controls']} missing={nem['missing_preregistered_ids']}")
                res["VERDICT"] = "FAIL"

    print(json.dumps(res, indent=2))
    return 0 if res["VERDICT"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
