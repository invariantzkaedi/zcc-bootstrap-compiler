#!/usr/bin/env python3
"""ZKAEDI AETHER v5.1.0 ("ATHANASIA II") — Deterministic Release Sealer, SBOM & Hybrid Quorum Signer.

ZERO Python assert statements.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKER_DIR = ROOT / "workers" / "aether-v5-1-athanasia"
REL_V51 = ROOT / "releases" / "aether-v5.1-athanasia"
REL_V501 = ROOT / "releases" / "aether-v5.0-athanasia"
REL_V4 = ROOT / "releases" / "aether-v4.0-pantodynamis"
REL_V3 = ROOT / "releases" / "aether-v3.0-apotheosis"
ZIP_NAME = "ZKAEDI_AETHER_V5_1_ATHANASIA_II.zip"
ZIP_PATH = ROOT / "releases" / ZIP_NAME

sys.path.insert(0, str(ROOT / "tools"))
import aether_v5_1_kleidokrator as kmod
import aether_v5_1_autogenesis_offline as autogen_mod

PROTECTED_BASELINES = autogen_mod.PROTECTED_BASELINES

SECRET_SCAN_PATTERNS = [
    ("private_jwk_d", re.compile(r'"d"\s*:\s*"[A-Za-z0-9_-]{20,}"')),
    ("github_pat", re.compile(r"(?:ghp_|github_pat_)[A-Za-z0-9_]{16,}")),
    ("aws_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("pem_private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]

VERIFY_WRAPPER_PY = r'''#!/usr/bin/env python3
"""Root verification wrapper delegating to releases/aether-v5.1-athanasia/ATHANASIA_II_INDEPENDENT_VERIFIER.py."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERIFIER = ROOT / "releases" / "aether-v5.1-athanasia" / "ATHANASIA_II_INDEPENDENT_VERIFIER.py"
cmd = [sys.executable, "-O", "-B", "-W", "error::ResourceWarning", str(VERIFIER), "--base-dir", str(ROOT)] + sys.argv[1:]
raise SystemExit(subprocess.call(cmd, cwd=ROOT))
'''


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            c = f.read(65536)
            if not c:
                break
            h.update(c)
    return h.hexdigest()


def load_custody_roots(custody_dir: Path, passphrase: str) -> list[dict]:
    roots = []
    for rid in ("root-01", "root-02"):
        enc_path = custody_dir / f"{rid}.enc.json"
        if not enc_path.exists():
            raise FileNotFoundError(f"Offline root share missing: {enc_path}")
        raw = kmod.decrypt_secret_blob(json.loads(enc_path.read_text(encoding="utf-8")), passphrase)
        roots.append(json.loads(raw.decode("utf-8")))
    return roots


def build_authenticated_manifest() -> dict:
    baselines = autogen_mod.verify_protected_and_frozen_baselines(ROOT)
    closure = autogen_mod.compute_compiler_closure(ROOT)

    src_dir = WORKER_DIR / "src"
    inner_files = [
        "wasm/aether_v5_scalar.wasm",
        "wasm/aether_v5_simd128.wasm",
        "genomes_v5.js",
        "aegis_v5.js",
        "kernel_runner_v5.js",
        "dag_engine_v5.js",
        "athanasia_html.js",
        "index.js",
    ]
    mod_hashes = {rel: sha256_file(src_dir / rel) for rel in inner_files}
    inner_sha = kmod.sha256_hex_str(kmod.canonical_json({
        "version": "5.1.0",
        "codename": "ATHANASIA-II",
        "compiler_commit": "a1a2585f9",
        "files": mod_hashes,
    }))
    outer_files = {
        "src/wasm_assets.js": sha256_file(src_dir / "wasm_assets.js"),
        "src/sphragis_artifacts.js": sha256_file(src_dir / "sphragis_artifacts.js"),
        "wrangler.toml": sha256_file(WORKER_DIR / "wrangler.toml"),
    }
    outer_sha = kmod.sha256_hex_str(kmod.canonical_json({
        "inner_manifest_sha256": inner_sha,
        "outer_files": outer_files,
    }))

    auto_rep = json.loads((REL_V51 / "AUTOGENESIS_II_OFFLINE_REPORT.json").read_text(encoding="utf-8"))
    edge_rep = json.loads((REL_V51 / "AETHER_V5_1_LIVE_EDGE_REPORT.json").read_text(encoding="utf-8"))
    metron_rep = json.loads((REL_V51 / "METRON_III_BENCHMARK_REPORT.json").read_text(encoding="utf-8"))
    ale_rep = json.loads((REL_V51 / "ALETHEIA_ASSERTION_AUDIT.json").read_text(encoding="utf-8"))
    if auto_rep.get("VERDICT") != "PASS" or edge_rep.get("VERDICT") != "PASS" or metron_rep.get("VERDICT") != "PASS" or ale_rep.get("VERDICT") != "PASS":
        raise RuntimeError("Cannot seal release: one or more pre-seal qualification reports did not PASS")

    auth_existing = REL_V51 / "AUTHENTICATED_BUILD_MANIFEST.json"
    gen_at = "2026-12-05T08:30:00Z"
    if auth_existing.exists():
        prev = json.loads(auth_existing.read_text(encoding="utf-8"))
        gen_at = prev.get("generated_at_utc", gen_at)

    auth = {
        "version": "5.1.0",
        "codename": "ATHANASIA-II",
        "generated_at_utc": gen_at,
        "baseline_integrity": baselines,
        "compiler_source_closure": {
            "file_count": closure["file_count"],
            "closure_sha256": closure["closure_sha256"],
            "parts": closure["parts"],
            "passes": closure["passes"],
            "files": closure["files"],
        },
        "inner_bundle_manifest": {
            "version": "5.1.0",
            "codename": "ATHANASIA-II",
            "deployment_manifest_sha256": inner_sha,
            "v3_predecessor_manifest_sha256": "4989c0e31d3a9bda9d69981fb58b9b4e66d48c68819cd8100652b8ba21325b86",
            "predecessor_manifest_sha256": "ca63aa09c324388da254a8057fc8b0a5196971cca775820cb17484568b254cbd",
            "v501_predecessor_manifest_sha256": "8471e8a48b7d32a117c3b2a8cca85c72f11f1c4bb631096e477774e42da6e52e",
            "wasm_scalar_sha256": mod_hashes["wasm/aether_v5_scalar.wasm"],
            "wasm_simd128_sha256": mod_hashes["wasm/aether_v5_simd128.wasm"],
            "mldsa65_wasm_sha256": sha256_file(ROOT / "tools" / "crypto" / "zcc_mldsa65_edge_suite_zcc.wasm"),
            "module_sha256s": mod_hashes,
        },
        "outer_deployment_manifest": {
            "outer_deployment_manifest_sha256": outer_sha,
            "files": outer_files,
        },
        "qualification_summaries": {
            "autogenesis_ii_ddc_sha256": auto_rep["reconstruction"]["ddc_assembly_sha256"],
            "network_isolation_enforced": auto_rep["network_isolation"]["network_isolation_enforced"],
            "live_edge_parity": edge_rep["qualify_parity_matches"],
            "aletheia_total_asserts": ale_rep["total_assert_nodes"],
        },
    }
    auth_existing.write_text(json.dumps(auth, indent=2) + "\n", encoding="utf-8")
    return auth


def write_sbom_and_fingerprint(auth: dict) -> None:
    sbom_targets = [
        ("aether-v5-1-scalar-wasm", "application", "workers/aether-v5-1-athanasia/src/wasm/aether_v5_scalar.wasm"),
        ("aether-v5-1-simd128-wasm", "application", "workers/aether-v5-1-athanasia/src/wasm/aether_v5_simd128.wasm"),
        ("zcc-mldsa65-edge-suite-wasm", "application", "tools/crypto/zcc_mldsa65_edge_suite_zcc.wasm"),
        ("aether-v5-1-worker-index", "library", "workers/aether-v5-1-athanasia/src/index.js"),
        ("aether-v5-1-aegis-sphragis-iii", "library", "workers/aether-v5-1-athanasia/src/aegis_v5.js"),
        ("aether-v5-1-sphragis-artifacts", "library", "workers/aether-v5-1-athanasia/src/sphragis_artifacts.js"),
        ("aether-v5-1-sdk-py", "library", "sdk/aether_v5_1_client.py"),
        ("aether-v5-1-sdk-mjs", "library", "sdk/aether_v5_1_client.mjs"),
        ("aether-v5-1-kleidokrator", "library", "tools/aether_v5_1_kleidokrator.py"),
    ]
    components = [
        {
            "type": ct,
            "name": nm,
            "version": "5.1.0",
            "hashes": [{"alg": "SHA-256", "content": sha256_file(ROOT / rel)}],
            "properties": [{"name": "path", "value": rel}],
        }
        for nm, ct, rel in sbom_targets
    ]
    components.append({
        "type": "application",
        "name": "zcc-bootstrap-compiler-closure",
        "version": "5.1.0-ATHANASIA-II",
        "hashes": [{"alg": "SHA-256", "content": auth["compiler_source_closure"]["closure_sha256"]}],
        "properties": [{"name": "file_count", "value": str(auth["compiler_source_closure"]["file_count"])}],
    })
    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": "urn:uuid:51005100-5100-4000-9000-athanasia0510",
        "version": 1,
        "metadata": {
            "timestamp": auth["generated_at_utc"],
            "component": {"type": "application", "name": "zkaedi-aether-v5-1-athanasia", "version": "5.1.0"},
        },
        "components": components,
        "dependencies": [],
    }
    (REL_V51 / "SBOM.cdx.json").write_text(json.dumps(sbom, indent=2) + "\n", encoding="utf-8")

    anchor = kmod.json_loads_strict((REL_V51 / "EXTERNAL_ROOT_ANCHOR.json").read_text(encoding="utf-8"))
    tr_data = kmod.json_loads_strict((REL_V51 / "AETHER_V5_1_TRUST_ROOT.json").read_text(encoding="utf-8"))
    anchor_canon = kmod.sha256_hex_bytes(kmod.canonical_bytes(anchor))
    anchor_file = sha256_file(REL_V51 / "EXTERNAL_ROOT_ANCHOR.json")
    tr_sha = sha256_file(REL_V51 / "AETHER_V5_1_TRUST_ROOT.json")

    fp_txt = "\n".join([
        "# ZKAEDI AETHER v5.1.0 (ATHANASIA II) — Out-of-Band External Root Anchor & Provenance Fingerprint",
        "version=5.1.0",
        "codename=ATHANASIA-II",
        "live_url=https://zkaedi-aether-v5-1-athanasia.zkaedi.workers.dev",
        f"external_root_anchor_canonical_sha256={anchor_canon}",
        f"external_root_anchor_file_sha256={anchor_file}",
        f"active_delegated_key_id={tr_data.get('active_key_id')}",
        f"trust_root_version={tr_data.get('trust_root_version')}",
        f"crl_version={tr_data.get('crl_version')}",
        f"trust_root_file_sha256={tr_sha}",
        f"inner_manifest_sha256={auth['inner_bundle_manifest']['deployment_manifest_sha256']}",
        f"outer_deployment_manifest_sha256={auth['outer_deployment_manifest']['outer_deployment_manifest_sha256']}",
        f"wasm_scalar_sha256={auth['inner_bundle_manifest']['wasm_scalar_sha256']}",
        f"wasm_simd128_sha256={auth['inner_bundle_manifest']['wasm_simd128_sha256']}",
        f"mldsa65_wasm_sha256={auth['inner_bundle_manifest']['mldsa65_wasm_sha256']}",
        f"predecessor_v501_archive_sha256=70b9b0a4265d630936a2de20a9eb6b872df1b390d2c3d1c026450d271b3df27f",
        "note=Verify external_root_anchor_canonical_sha256 out-of-band before trusting any release archive or live endpoint.",
    ]) + "\n"
    (REL_V51 / "TRUST_ROOT_FINGERPRINT_V5_1.txt").write_text(fp_txt, encoding="utf-8")


def write_v51_sha256sums() -> int:
    entries = []
    for fp in sorted(REL_V51.rglob("*")):
        if fp.is_file() and fp.name != "SHA256SUMS":
            entries.append(f"{sha256_file(fp)}  {fp.relative_to(REL_V51).as_posix()}")
    (REL_V51 / "SHA256SUMS").write_text("\n".join(entries) + "\n", encoding="utf-8")
    return len(entries)


def build_zip(auth: dict, *, out_zip: Path | None = None, write_sidecars: bool = True) -> dict:
    for rel, exp in PROTECTED_BASELINES.items():
        if sha256_file(ROOT / rel) != exp:
            raise RuntimeError(f"Protected compiler baseline drifted: {rel}")

    files_map: dict[str, bytes] = {}
    worker_and_tools = [
        "workers/aether-v5-1-athanasia/wrangler.toml",
        "workers/aether-v5-1-athanasia/bench_node.mjs",
        "workers/aether-v5-1-athanasia/bench_browser.mjs",
        "workers/aether-v5-1-athanasia/browser_qualify.html",
        "workers/aether-v5-1-athanasia/kernel/aether_v5_kernels.c",
        "workers/aether-v5-1-athanasia/kernel/aether_v5_native_driver.c",
        "workers/aether-v5-1-athanasia/src/index.js",
        "workers/aether-v5-1-athanasia/src/genomes_v5.js",
        "workers/aether-v5-1-athanasia/src/aegis_v5.js",
        "workers/aether-v5-1-athanasia/src/kernel_runner_v5.js",
        "workers/aether-v5-1-athanasia/src/dag_engine_v5.js",
        "workers/aether-v5-1-athanasia/src/athanasia_html.js",
        "workers/aether-v5-1-athanasia/src/wasm_assets.js",
        "workers/aether-v5-1-athanasia/src/sphragis_artifacts.js",
        "workers/aether-v5-1-athanasia/src/wasm/aether_v5_scalar.wasm",
        "workers/aether-v5-1-athanasia/src/wasm/aether_v5_simd128.wasm",
        "sdk/aether_v5_1_client.mjs",
        "sdk/aether_v5_1_client.py",
        "tools/crypto/zcc_mldsa65_edge_suite.c",
        "tools/crypto/zcc_mldsa65_edge_suite_zcc.wasm",
        "tools/crypto/mldsa65_wasm_bridge.mjs",
        "tools/aether_v5_1_kleidokrator.py",
        "tools/aether_v5_1_autogenesis_offline.py",
        "tools/aether_v5_1_live_edge_qualify.py",
        "tools/aether_v5_1_metron_bench.py",
        "tools/aether_v5_1_aletheia_audit.py",
        "tools/aether_v5_1_seal_and_zip.py",
        "tools/aether_v5_1_verify_release.py",
        "tools/aether_v5_apodeixis_oracle.py",
        "tools/aether_v5_anagnorisis.py",
        "requirements-wasmtime-lock.txt",
        ".github/workflows/aether_v5_1_reusable_build.yml",
        ".github/workflows/aether_v5_1_athanasia_ii_ci.yml",
    ]
    for rel in worker_and_tools:
        fp = ROOT / rel
        if fp.exists():
            files_map[rel] = fp.read_bytes()

    # Include v5.0 reference WASMs & SDKs used directly by unmodified APODEIXIS II / ANAGNORISIS oracles when extracted standalone
    for compat_rel in (
        "workers/aether-v5-athanasia/src/wasm/aether_v5_scalar.wasm",
        "workers/aether-v5-athanasia/src/wasm/aether_v5_simd128.wasm",
        "sdk/aether_v5_client.mjs",
        "sdk/aether_v5_client.py",
    ):
        fp = ROOT / compat_rel
        if fp.exists():
            files_map[compat_rel] = fp.read_bytes()

    for t_rel in ("tickets/ZKAEDI-AETHER-V5-1-ATHANASIA-II-GATE-EVIDENCE.md",):
        fp = ROOT / t_rel
        if fp.exists():
            files_map[t_rel] = fp.read_bytes()

    for base_d, prefix in (
        (REL_V51, "releases/aether-v5.1-athanasia"),
        (REL_V501, "releases/aether-v5.0-athanasia"),
        (REL_V4, "releases/aether-v4.0-pantodynamis"),
        (REL_V3, "releases/aether-v3.0-apotheosis"),
    ):
        for fp in sorted(base_d.rglob("*")):
            if fp.is_file():
                rel = f"{prefix}/{fp.relative_to(base_d).as_posix()}"
                files_map[rel] = fp.read_bytes()

    for rel in sorted(auth["compiler_source_closure"]["files"]):
        files_map[f"compiler_src/{rel}"] = (ROOT / rel).read_bytes()
    files_map["compiler_src/BOOTSTRAP_BASELINES.tsv"] = (ROOT / "BOOTSTRAP_BASELINES.tsv").read_bytes()

    files_map["verify_bundle.py"] = VERIFY_WRAPPER_PY.strip().encode("utf-8") + b"\n"
    if (REL_V51 / "README_REPRODUCE.md").exists():
        files_map["README_REPRODUCE.md"] = (REL_V51 / "README_REPRODUCE.md").read_bytes()

    for rel, raw in files_map.items():
        if Path(rel).suffix.lower() in (".wasm", ".png", ".zip"):
            continue
        if Path(rel).name in ("ATHANASIA_II_INDEPENDENT_VERIFIER.py", "aether_v5_1_seal_and_zip.py", "aether_v5_1_kleidokrator.py", "ATHANASIA_INDEPENDENT_VERIFIER.py", "aether_v5_seal_and_zip.py", "verify_bundle.py"):
            continue
        txt = raw.decode("utf-8", errors="replace")
        for label, pat in SECRET_SCAN_PATTERNS:
            if pat.search(txt):
                raise RuntimeError(f"Secret leak pattern '{label}' detected in {rel}")

    sha_lines = [f"{sha256_bytes(files_map[k])}  {k}" for k in sorted(files_map)]
    files_map["SHA256SUMS"] = ("\n".join(sha_lines) + "\n").encode("utf-8")

    target_zip = out_zip if out_zip is not None else ZIP_PATH
    target_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in sorted(files_map):
            zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 5, 0, 0, 0))
            zi.create_system = 0
            zi.create_version = 20
            zi.extract_version = 20
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, files_map[rel])

    z_sha = sha256_file(target_zip)
    z_size = target_zip.stat().st_size
    receipt = {
        "archive_name": target_zip.name,
        "archive_sha256": z_sha,
        "archive_bytes": z_size,
        "entry_count": len(files_map),
        "root_sha256sums_count": len(sha_lines),
        "compiler_source_files": auth["compiler_source_closure"]["file_count"],
        "inner_manifest_sha256": auth["inner_bundle_manifest"]["deployment_manifest_sha256"],
        "outer_deployment_manifest_sha256": auth["outer_deployment_manifest"]["outer_deployment_manifest_sha256"],
        "generated_at_utc": auth["generated_at_utc"],
    }
    if write_sidecars and out_zip is None:
        ROOT.joinpath("releases", f"{ZIP_NAME}.sha256").write_text(f"{z_sha}  {ZIP_NAME}\n", encoding="utf-8")
        ROOT.joinpath("releases", f"{ZIP_NAME}.receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main() -> int:
    ap = argparse.ArgumentParser(description="ZKAEDI AETHER v5.1.0 Deterministic Sealer & Hybrid Signer")
    ap.add_argument("--rebuild-only-zip", type=Path, default=None)
    ap.add_argument("--verify-against", type=Path, default=None)
    ap.add_argument("--sign-custody", action="store_true", help="Sign BUILD_MANIFEST_HYBRID_SIG and detached ZIP hybrid_sig using offline custody")
    ap.add_argument("--custody-dir", type=Path, default=Path(r"C:\Users\zkaed\.zkaedi_kleidokrator_v51"))
    args = ap.parse_args()

    if args.rebuild_only_zip is not None:
        auth = json.loads((REL_V51 / "AUTHENTICATED_BUILD_MANIFEST.json").read_text(encoding="utf-8"))
        rec = build_zip(auth, out_zip=args.rebuild_only_zip, write_sidecars=False)
        if args.verify_against is not None:
            tp = args.verify_against.resolve()
            if tp.suffix.lower() == ".sha256":
                tokens = tp.read_text(encoding="utf-8").strip().split()
                if not tokens or len(tokens[0]) != 64:
                    raise ValueError(f"Invalid .sha256: {tp}")
                exp_sha = tokens[0].lower()
            else:
                exp_sha = sha256_file(tp)
            match = (rec["archive_sha256"] == exp_sha)
            print(json.dumps({"rebuilt_zip": str(args.rebuild_only_zip), "rebuilt_sha256": rec["archive_sha256"], "expected_sha256": exp_sha, "REPRODUCIBLE_ZIP_MATCH": match}, indent=2))
            return 0 if match else 1
        print(json.dumps({"rebuilt_zip": str(args.rebuild_only_zip), "zip_receipt": rec}, indent=2))
        return 0

    auth = build_authenticated_manifest()
    write_sbom_and_fingerprint(auth)

    if args.sign_custody:
        passphrase = os.environ.get("AETHER_CUSTODY_PASS", "")
        if not passphrase:
            raise RuntimeError("AETHER_CUSTODY_PASS env var required with --sign-custody")
        anchor = kmod.json_loads_strict((REL_V51 / "EXTERNAL_ROOT_ANCHOR.json").read_text(encoding="utf-8"))
        anchor_canon = kmod.sha256_hex_bytes(kmod.canonical_bytes(anchor))
        quorum_roots = load_custody_roots(args.custody_dir, passphrase)

        bm_payload = {
            "schema": "ZKAEDI_AETHER_V51_BUILD_MANIFEST_BINDING",
            "version": "5.1.0",
            "external_root_anchor_canonical_sha256": anchor_canon,
            "authenticated_build_manifest_sha256": sha256_file(REL_V51 / "AUTHENTICATED_BUILD_MANIFEST.json"),
            "inner_manifest_sha256": auth["inner_bundle_manifest"]["deployment_manifest_sha256"],
            "outer_deployment_manifest_sha256": auth["outer_deployment_manifest"]["outer_deployment_manifest_sha256"],
            "compiler_closure_sha256": auth["compiler_source_closure"]["closure_sha256"],
        }
        bm_sig = kmod.sign_hybrid_quorum(bm_payload, kmod.CTX_BUILD_MANIFEST, quorum_roots)
        ver_bm = kmod.verify_hybrid_quorum(bm_sig, anchor, kmod.CTX_BUILD_MANIFEST)
        if not ver_bm["valid"]:
            raise RuntimeError(f"BUILD_MANIFEST_HYBRID_SIG verify failed: {ver_bm}")
        (REL_V51 / "BUILD_MANIFEST_HYBRID_SIG.json").write_text(json.dumps(bm_sig, indent=2) + "\n", encoding="utf-8")

    # Compute SHA256SUMS INSIDE REL_V51 AFTER BUILD_MANIFEST_HYBRID_SIG.json & SBOM & TRUST_ROOT_FINGERPRINT are written!
    # Keep deterministic mtime-free write so subsequent seals match identically unless payload changed.
    v51_cnt = write_v51_sha256sums()
    rec = build_zip(auth, write_sidecars=True)

    if args.sign_custody:
        rel_payload = {
            "schema": "ZKAEDI_AETHER_V51_RELEASE_ARCHIVE_BINDING",
            "version": "5.1.0",
            "codename": "ATHANASIA-II",
            "external_root_anchor_canonical_sha256": kmod.sha256_hex_bytes(kmod.canonical_bytes(anchor)),
            "archive_name": rec["archive_name"],
            "archive_sha256": rec["archive_sha256"],
            "archive_bytes": rec["archive_bytes"],
            "entry_count": rec["entry_count"],
            "root_sha256sums_count": rec["root_sha256sums_count"],
            "inner_manifest_sha256": rec["inner_manifest_sha256"],
            "outer_deployment_manifest_sha256": rec["outer_deployment_manifest_sha256"],
        }
        hs = kmod.sign_hybrid_quorum(rel_payload, kmod.CTX_RELEASE_ARCHIVE, quorum_roots)
        ver_hs = kmod.verify_hybrid_quorum(hs, anchor, kmod.CTX_RELEASE_ARCHIVE)
        if not ver_hs["valid"]:
            raise RuntimeError(f"Detached archive hybrid_sig verify failed: {ver_hs}")
        ROOT.joinpath("releases", f"{ZIP_NAME}.hybrid_sig.json").write_text(json.dumps(hs, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({"sealed_v51_files": v51_cnt, "zip_receipt": rec}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
