#!/usr/bin/env python3
"""
H13 — Fail-Closed Independent Verifier for ZKAEDI HYPERTACHYS OMEGA.
Zero Python assert statements (-O -B safe). Explicit if-not-raise on every invariant.
"""
from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import tarfile
import tempfile
from pathlib import Path

DOMAIN_SEP = "ZKAEDI-HYPERTACHYS-OUTER-CLOSURE-V1"


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(f"VERIFICATION_FAILED: {msg}")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_closure(closure_dir: Path) -> dict:
    require(closure_dir.is_dir(), f"Closure dir missing: {closure_dir}")

    sums_p = closure_dir / "SHA256SUMS.txt"
    man_p = closure_dir / "CLOSURE_MANIFEST.json"
    sig_p = closure_dir / "CLOSURE_SIGNATURE.json"
    pub_p = closure_dir / "closure_signing_pub.pem"
    gate_p = closure_dir / "GATE_MATRIX.json"
    term_p = closure_dir / "TERMINAL_ADJUDICATION.json"
    for p in (sums_p, man_p, sig_p, pub_p, gate_p, term_p):
        require(p.is_file(), f"Missing required closure artifact: {p.name}")

    # 1. Parse SHA256SUMS.txt and verify 100% member coverage (non-circular exclusion)
    non_circular = {
        "SHA256SUMS.txt",
        "CLOSURE_MANIFEST.json",
        "CLOSURE_SIGNATURE.json",
        "INDEPENDENT_VERIFICATION.json",
        "FINAL_ATTESTATION.json",
    }
    recorded_sums: dict[str, str] = {}
    for line in sums_p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split("  ", 1)
        require(len(parts) == 2, f"Malformed SHA256SUMS line: {line!r}")
        digest, rel = parts
        require(len(digest) == 64, f"Bad sha256 length for {rel}")
        require(rel not in recorded_sums, f"Duplicate SHA256SUMS path: {rel}")
        recorded_sums[rel] = digest

    disk_files = sorted(
        p.relative_to(closure_dir).as_posix()
        for p in closure_dir.rglob("*")
        if p.is_file() and not p.is_symlink()
    )
    expected_summed = [rel for rel in disk_files if rel not in non_circular]
    require(
        sorted(recorded_sums.keys()) == sorted(expected_summed),
        f"100% SHA256SUMS coverage violation: recorded={len(recorded_sums)} disk={len(expected_summed)}",
    )
    for rel, exp_dig in recorded_sums.items():
        actual_dig = sha256_file(closure_dir / rel)
        require(actual_dig == exp_dig, f"SHA-256 mismatch for {rel}: {actual_dig} != {exp_dig}")

    # 2. Verify Ed25519 signature over canonical CLOSURE_MANIFEST.json with domain separator
    man_d = json.loads(man_p.read_text(encoding="utf-8"))
    sig_d = json.loads(sig_p.read_text(encoding="utf-8"))
    require(sig_d.get("domain_separator") == DOMAIN_SEP, "Wrong signature domain separator")
    require(sig_d.get("non_production_key") is True, "Signature must declare non_production_key=True")
    require(sig_d.get("manifest_sha256") == sha256_file(man_p), "manifest_sha256 mismatch")

    canon = json.dumps(man_d, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    canon_sha = hashlib.sha256(canon).hexdigest()
    require(sig_d.get("manifest_canonical_sha256") == canon_sha, "manifest_canonical_sha256 mismatch")

    with tempfile.TemporaryDirectory(prefix="zcc_h13_ver_") as td:
        tdp = Path(td)
        mf = tdp / "msg.bin"
        sf = tdp / "sig.bin"
        mf.write_bytes(DOMAIN_SEP.encode("utf-8") + b"\n" + canon)
        sf.write_bytes(base64.b64decode(sig_d["signature_b64"]))
        vr = subprocess.run(
            ["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(pub_p), "-in", str(mf), "-sigfile", str(sf)],
            capture_output=True, text=True, timeout=15,
        )
        require(vr.returncode == 0, f"Ed25519 signature verification failed: {vr.stderr}")

    # 3. Verify bound manifest digests match disk
    bound = {e["path"]: e for e in man_d.get("bound_artifacts", [])}
    require(len(bound) == len(recorded_sums) + 1, "Manifest bound_artifacts count mismatch vs SHA256SUMS + sums file")
    for rel, info in bound.items():
        fp = closure_dir / rel
        require(fp.is_file(), f"Missing bound artifact: {rel}")
        require(sha256_file(fp) == info["sha256"], f"Manifest bound digest mismatch for {rel}")

    # 4. Verify tar.gz capsules open cleanly and match manifest digests
    for cap_key in ("src_capsule", "bin_capsule", "evidence_capsule"):
        cap = man_d.get(cap_key)
        require(isinstance(cap, dict), f"Missing {cap_key}")
        cp = closure_dir / cap["filename"]
        require(cp.is_file(), f"Missing capsule {cap['filename']}")
        require(sha256_file(cp) == cap["sha256"], f"Capsule sha256 mismatch for {cap_key}")
        with tarfile.open(cp, "r:gz") as tf:
            members = [m for m in tf.getmembers() if m.isfile()]
            require(len(members) == cap["members"], f"Capsule member count mismatch for {cap_key}")

    # 5. Verify GATE_MATRIX and TERMINAL_ADJUDICATION invariants
    gm = json.loads(gate_p.read_text(encoding="utf-8"))
    ta = json.loads(term_p.read_text(encoding="utf-8"))
    gates = gm.get("gates", {})
    for hid in [f"H{i:02d}" for i in range(1, 14)]:
        require(hid in gates, f"Missing gate {hid} in GATE_MATRIX.json")
        if hid != "H13":
            require(gates[hid].get("status") == "PASS", f"Gate {hid} status is not PASS: {gates[hid].get('status')}")
    require(gates.get("G86", {}).get("status") == "PENDING_EXTERNAL_THIRD_PARTY_REPRODUCTION", "G86 must remain PENDING_EXTERNAL_THIRD_PARTY_REPRODUCTION")
    require(ta.get("verdict") == "HOLD_EXTERNAL_AUTHORIZATION", "Terminal verdict must be HOLD_EXTERNAL_AUTHORIZATION")
    require(ta.get("production_release_authorized") is False, "production_release_authorized must be False")

    return {
        "schema": "zkaedi.hypertachys.independent_verification.v1",
        "sha256sums_verified": len(recorded_sums),
        "manifest_bound_verified": len(bound),
        "ed25519_domain_separator": DOMAIN_SEP,
        "ed25519_verified": True,
        "capsules_verified": 3,
        "gates_verified_h01_to_h12": 12,
        "g86_preserved_pending": True,
        "hold_external_authorization": True,
        "verdict": "PASS",
    }


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    cdir = root / "evidence" / "hypertachys_omega_closure"
    res = verify_closure(cdir)
    out_p = cdir / "INDEPENDENT_VERIFICATION.json"
    out_p.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"H13_INDEPENDENT_VERIFIER_PASS sums={res['sha256sums_verified']} bound={res['manifest_bound_verified']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
