#!/home/ZKAEDI/.venv/bin/python
"""
SPHRAGIS OMEGA - BEBAIOSIS Independent Python Verifier (Gate G52):
  - Reconciles ALL 16 HENOSIS gates (G01..G16, preserving G09=FAIL) + G13_RAW_SAMPLES.json
  - Reconciles ALL 19 EPANORTHOSIS gates (G17..G35) + G31_RAW_SAMPLES.json
  - Reconciles ALL 10 SPHRAGIS gates (G36..G45) + G42_RAW_SAMPLES.json
  - Reconciles ALL 5/6 BEBAIOSIS gates (G46, G47, G48, G50, G51, + G49 if --include-g49)
  - Enforces count conservation, zero compiler C/H changes, frozen zcc SHA-256 invariance,
    and ZCC-EF-7 evidence_tier_assigned_at <= generated_utc
  - Cross-checks canonical Linux Rust verifier bebaiosis_rust_verifier_linux
  - Verifies G49 outer attestation + ALL bound artifact SHA-256s if --verify-outer-attestation
  - Executes 12 adversarial negative controls (including NC11 outer artifact tamper & NC12 Git bundle tamper)

Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import json
import shutil
import statistics
import subprocess
import tempfile
from pathlib import Path

BEB = Path("/mnt/d/zcc-bebaiosis-wt")
BEB_CAP = Path("/mnt/d/zcc-bebaiosis-capsule")
SPH = Path("/mnt/d/zcc-sphragis-wt")
SPH_CAP = Path("/mnt/d/zcc-sphragis-capsule")
EPAN = Path("/mnt/d/zcc-epanorthosis-wt")
EPAN_CAP = Path("/mnt/d/zcc-epanorthosis-capsule")
HEN = Path("/mnt/d/zcc-henosis-wt")
HEN_CAP = Path("/mnt/d/zcc-henosis-capsule")
FROZEN_ZCC_SHA = "5173b666e857c977c3c108ce77468e177cbae8007fbc55eabfa1e953f4d5edf5"
OUTER_DOMAIN_SEP = b"ZKAEDI-BEBAIOSIS-OMEGA-OUTER-ATTEST-V1\n"

HENOSIS_GATES = [
    ("G01", "G01_BRANCH_AUTHENTICATION.json"), ("G02", "G02_PREDECESSOR_SNAPSHOTS.json"),
    ("G03", "G03_FULL_DIFF_ENUMERATION.json"), ("G04", "G04_INTEGRATION_WORKTREE.json"),
    ("G05", "G05_AETHER_TRUST_RECONCILIATION.json"), ("G06", "G06_STRICT_DIAGNOSTICS_BUILD.json"),
    ("G07", "G07_BOOTSTRAP_S234_CONVERGENCE.json"), ("G08", "G08_SEVEN_BACKENDS.json"),
    ("G09", "G09_HISTORICAL_REGRESSIONS.json"), ("G10", "G10_DIFFERENTIAL_100K.json"),
    ("G11", "G11_ABI_5000.json"), ("G12", "G12_METAMORPHIC_10K.json"),
    ("G13", "G13_DYNAMIS_BENCH_REPRO.json"), ("G14", "G14_INDEPENDENT_RECONCILIATION.json"),
    ("G15", "G15_CLEANROOM_WIN_LINUX.json"), ("G16", "G16_AUTHENTICATED_CAPSULE.json"),
]
EPAN_GATES = [
    ("G17", "G17_HENOSIS_AUTHENTICATION.json"), ("G18", "G18_REPRODUCE_9_FAILURES.json"),
    ("G19", "G19_CORPUS_24_CLASSIFICATION.json"), ("G20", "G20_FP_LOGICAL_CONFORMANCE.json"),
    ("G21", "G21_MATH_RUNTIME_CONFORMANCE.json"), ("G22", "G22_ALIGNAS_CONFORMANCE.json"),
    ("G23", "G23_THREADING_ABI_CONFORMANCE.json"), ("G24", "G24_FULL_HISTORICAL_REPLAY.json"),
    ("G25", "G25_DIFFERENTIAL_GENERATOR_VALIDATION.json"), ("G26", "G26_FRESH_BLIND_DIFFERENTIAL.json"),
    ("G27", "G27_ABI_REQUALIFICATION.json"), ("G28", "G28_METAMORPHIC_MUTATION.json"),
    ("G29", "G29_SEVEN_BACKENDS_REQUAL.json"), ("G30", "G30_BOOTSTRAP_CONVERGENCE_DDC.json"),
    ("G31", "G31_STATISTICAL_PERF_EQUIVALENCE.json"), ("G32", "G32_CLEANROOM_WIN_LINUX.json"),
    ("G33", "G33_FINAL_INDEPENDENT_RECONCILIATION.json"), ("G34", "G34_AUTHENTICATED_CAPSULE.json"),
    ("G35", "G35_FINAL_RELEASE_ADJUDICATION.json"),
]
SPHRAGIS_GATES = [
    ("G36", "G36_ENUMERATE_RECONCILE_G01_G35.json"), ("G37", "G37_LEGACY_CORPUS_19_VALIDATION.json"),
    ("G38", "G38_AARCH64_FP_LOGICAL.json"), ("G39", "G39_EXHAUSTIVE_173_BATCH_ATTRIBUTION.json"),
    ("G40", "G40_WINDOWS_IDENTITIES.json"), ("G41", "G41_RUNTIME_DECLS_NO_DUMMIES.json"),
    ("G42", "G42_BENCH_STATISTICAL_REPRO.json"), ("G43", "G43_POLICY_PROVENANCE.json"),
    ("G44", "G44_AUTHENTICATED_CAPSULE.json"), ("G45", "G45_FINAL_RELEASE_ADJUDICATION.json"),
]
BEBAIOSIS_GATES = [
    ("G46", "G46_LINUX_VERIFIER_RECONCILIATION.json"),
    ("G47", "G47_WIN11_NATIVE_EXECUTION.json"),
    ("G48", "G48_STANDALONE_GIT_PROVENANCE.json"),
    ("G50", "G50_HOSTED_LINUX_WINDOWS_QUAL.json"),
    ("G51", "G51_SIGNER_TRUST_CLASSIFICATION.json"),
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def parse_iso_utc(ts: str) -> datetime.datetime:
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt


def verify_raw_samples(tag: str, sum_doc: dict, raw_path: Path) -> None:
    if not raw_path.is_file():
        raise RuntimeError(f"{tag}: missing raw sample file {raw_path}")
    if sha256_file(raw_path) != sum_doc.get("raw_samples_sha256"):
        raise RuntimeError(f"{tag}: raw_samples_sha256 mismatch")
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    raw_w = raw.get("workloads", {})
    sum_w = sum_doc.get("workloads", {})
    if len(raw_w) != 16 or len(sum_w) != 16:
        raise RuntimeError(f"{tag}: expected 16 workloads")
    for wkey, rw in raw_w.items():
        for cname, rc in rw.get("configs", {}).items():
            samples = rc.get("samples_ms", [])
            if len(samples) < 20 or any(x <= 0.0 for x in samples):
                raise RuntimeError(f"{tag}: bad samples in {wkey}/{cname}")
            recomp = float(statistics.median(samples))
            recorded = float(sum_w[wkey]["configs"][cname]["runtime"]["median_ms"])
            if abs(recomp - recorded) > 1e-3:
                raise RuntimeError(f"{tag}: median mismatch {wkey}/{cname}")


def check_gate_doc(gid: str, p: Path, check_tier_time: bool = False) -> dict:
    if not p.is_file():
        raise RuntimeError(f"{gid}: missing {p}")
    doc = json.loads(p.read_text(encoding="utf-8"))
    v = doc.get("verdict")
    if v not in ("PASS", "FAIL"):
        raise RuntimeError(f"{gid}: invalid verdict '{v}'")
    if all(k in doc for k in ("total", "passed", "failed")):
        tot = int(doc["total"])
        pas = int(doc["passed"])
        fai = int(doc["failed"])
        to = int(doc.get("timed_out", 0))
        sk = int(doc.get("skipped", 0))
        if tot <= 0 or pas < 0 or fai < 0 or to < 0 or sk < 0 or (pas + fai + to + sk != tot):
            raise RuntimeError(f"{gid}: count conservation violated")
        if v == "PASS" and (fai != 0 or to != 0 or sk != 0 or pas != tot):
            raise RuntimeError(f"{gid}: verdict concealment")
    if check_tier_time and "evidence_tier_assigned_at" in doc and "generated_utc" in doc:
        if parse_iso_utc(doc["evidence_tier_assigned_at"]) > parse_iso_utc(doc["generated_utc"]):
            raise RuntimeError(f"{gid}: assigned_at postdates generated_utc")
    return doc


def verify_outer_attestation_py(att_path: Path, sig_path: Path, pub_path: Path, artifact_root: Path) -> dict:
    att_bytes = att_path.read_bytes()
    att = json.loads(att_bytes.decode("utf-8"))
    sig = json.loads(sig_path.read_text(encoding="utf-8"))
    if hashlib.sha256(att_bytes).hexdigest() != sig.get("attestation_sha256"):
        raise RuntimeError("Outer attestation_sha256 mismatch")
    if sha256_file(pub_path) != att.get("public_key_sha256"):
        raise RuntimeError("Outer public_key_sha256 mismatch")
    raw_sig = base64.b64decode(sig["signature_b64"])
    with tempfile.TemporaryDirectory(prefix="beb_oa_") as td_s:
        td = Path(td_s)
        mf = td / "m.bin"
        sf = td / "s.bin"
        mf.write_bytes(OUTER_DOMAIN_SEP + att_bytes)
        sf.write_bytes(raw_sig)
        if subprocess.run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(pub_path), "-in", str(mf), "-sigfile", str(sf)], capture_output=True, timeout=20).returncode != 0:
            raise RuntimeError("OpenSSL outer signature verify failed")
    bindings = att.get("artifact_bindings", {})
    if len(bindings) < 8:
        raise RuntimeError("Missing/incomplete artifact_bindings in outer attestation")
    for rel, exp_sha in bindings.items():
        tp = artifact_root / rel
        if not tp.is_file() or sha256_file(tp) != exp_sha:
            raise RuntimeError(f"Bound artifact mismatch or missing: {rel}")
    return att


def reconcile_all(
    hen_ev: Path, g13_raw: Path,
    epan_ev: Path, g31_raw: Path,
    sph_ev: Path, g42_raw: Path,
    beb_ev: Path,
    include_g49: bool = False,
) -> dict:
    hen_fails = []
    g13_doc = None
    for gid, fname in HENOSIS_GATES:
        d = check_gate_doc(gid, hen_ev / fname)
        if d["verdict"] == "FAIL":
            hen_fails.append(gid)
        if gid == "G13":
            g13_doc = d
    if hen_fails != ["G09"]:
        raise RuntimeError(f"Expected HENOSIS fails=['G09'], got {hen_fails}")
    verify_raw_samples("G13", g13_doc, g13_raw)

    epan_fails = []
    g31_doc = None
    for gid, fname in EPAN_GATES:
        d = check_gate_doc(gid, epan_ev / fname)
        if d["verdict"] == "FAIL":
            epan_fails.append(gid)
        if gid == "G31":
            g31_doc = d
    verify_raw_samples("G31", g31_doc, g31_raw)

    sph_fails = []
    g42_doc = None
    for gid, fname in SPHRAGIS_GATES:
        d = check_gate_doc(gid, sph_ev / fname)
        if d["verdict"] == "FAIL":
            sph_fails.append(gid)
        z = d.get("compiler_sha256") if gid == "G45" else d.get("zcc_sha256")
        if z != FROZEN_ZCC_SHA:
            raise RuntimeError(f"{gid}: zcc_sha256 drift {z}")
        if gid == "G42":
            g42_doc = d
    verify_raw_samples("G42", g42_doc, g42_raw)

    beb_list = list(BEBAIOSIS_GATES)
    if include_g49:
        beb_list.append(("G49", "G49_CAPSULE_AND_OUTER_BINDING.json"))
    beb_fails = []
    for gid, fname in beb_list:
        d = check_gate_doc(gid, beb_ev / fname, check_tier_time=True)
        if d["verdict"] == "FAIL":
            beb_fails.append(gid)
        if d.get("zcc_sha256") != FROZEN_ZCC_SHA:
            raise RuntimeError(f"{gid}: compiler zcc_sha256 modified")
        if gid == "G48" and d["verdict"] == "PASS" and not d.get("compiler_c_h_diff_empty"):
            raise RuntimeError("G48 compiler_c_h_diff_empty=false")
        if gid == "G51" and d["verdict"] == "PASS" and d.get("signer_trust_status") != "LOCAL_NONPROD_UNANCHORED":
            raise RuntimeError("G51 invalid signer_trust_status")

    all_fails = epan_fails + sph_fails + beb_fails
    return {
        "henosis_gates_checked": len(HENOSIS_GATES),
        "henosis_failed_gates": hen_fails,
        "epanorthosis_gates_checked": len(EPAN_GATES),
        "epanorthosis_failed_gates": epan_fails,
        "sphragis_gates_checked": len(SPHRAGIS_GATES),
        "sphragis_failed_gates": sph_fails,
        "bebaiosis_gates_checked": len(beb_list),
        "bebaiosis_failed_gates": beb_fails,
        "total_gates_checked": len(HENOSIS_GATES) + len(EPAN_GATES) + len(SPHRAGIS_GATES) + len(beb_list),
        "zcc_sha256": FROZEN_ZCC_SHA,
        "disposition": "READY_FOR_MAIN_MERGE_REVIEW_BEBAIOSIS_VERIFIED" if not all_fails else "HOLD_MAIN_MERGE",
    }


def run_12_negative_controls(
    hen_ev: Path, g13_raw: Path,
    epan_ev: Path, g31_raw: Path,
    sph_ev: Path, g42_raw: Path,
    beb_ev: Path, rust_bin: Path,
) -> list[dict]:
    ncs = []

    def expect_fail(nc_id: str, fn) -> None:
        rejected = False
        detail = ""
        try:
            fn()
        except Exception as exc:
            rejected = True
            detail = str(exc)[:180]
        ncs.append({"id": nc_id, "rejected": rejected, "detail": detail, "pass": rejected})

    with tempfile.TemporaryDirectory(prefix="beb_nc_") as td_s:
        td = Path(td_s)

        def cp_all():
            b_c = td / "beb_ev"
            s_c = td / "sph_ev"
            r42_c = td / "G42_RAW.json"
            shutil.rmtree(b_c, ignore_errors=True)
            shutil.rmtree(s_c, ignore_errors=True)
            shutil.copytree(beb_ev, b_c)
            shutil.copytree(sph_ev, s_c)
            shutil.copy2(g42_raw, r42_c)
            return s_c, b_c, r42_c

        # NC1..NC10
        s1, b1, r1 = cp_all(); (b1 / "G46_LINUX_VERIFIER_RECONCILIATION.json").unlink()
        expect_fail("NC1_MISSING_RECEIPT", lambda: reconcile_all(hen_ev, g13_raw, epan_ev, g31_raw, s1, r1, b1))

        s2, b2, r2 = cp_all(); (b2 / "G47_WIN11_NATIVE_EXECUTION.json").write_text("{corrupt", encoding="utf-8")
        expect_fail("NC2_MALFORMED_JSON", lambda: reconcile_all(hen_ev, g13_raw, epan_ev, g31_raw, s2, r2, b2))

        s3, b3, r3 = cp_all(); p3 = b3 / "G48_STANDALONE_GIT_PROVENANCE.json"; d3 = json.loads(p3.read_text()); d3["failed"] = 1; d3["passed"] = int(d3["total"]) - 1; p3.write_text(json.dumps(d3))
        expect_fail("NC3_VERDICT_CONCEALMENT", lambda: reconcile_all(hen_ev, g13_raw, epan_ev, g31_raw, s3, r3, b3))

        s4, b4, r4 = cp_all(); p4 = b4 / "G50_HOSTED_LINUX_WINDOWS_QUAL.json"; d4 = json.loads(p4.read_text()); d4["zcc_sha256"] = "0" * 64; p4.write_text(json.dumps(d4))
        expect_fail("NC4_ZCC_SHA_DRIFT", lambda: reconcile_all(hen_ev, g13_raw, epan_ev, g31_raw, s4, r4, b4))

        s5, b5, r5 = cp_all(); r5.write_text(r5.read_text() + " ")
        expect_fail("NC5_TAMPERED_G42_RAW", lambda: reconcile_all(hen_ev, g13_raw, epan_ev, g31_raw, s5, r5, b5))

        s6, b6, r6 = cp_all(); p6 = b6 / "G51_SIGNER_TRUST_CLASSIFICATION.json"; d6 = json.loads(p6.read_text()); d6["generated_utc"] = "2020-01-01T00:00:00+00:00"; p6.write_text(json.dumps(d6))
        expect_fail("NC6_TIER_ASSIGNED_AFTER_EXEC", lambda: reconcile_all(hen_ev, g13_raw, epan_ev, g31_raw, s6, r6, b6))

        s7, b7, r7 = cp_all(); p7 = b7 / "G46_LINUX_VERIFIER_RECONCILIATION.json"; d7 = json.loads(p7.read_text()); d7["verdict"] = "FAIL"; d7["failed"] = 1; d7["passed"] = int(d7["total"]) - 1; p7.write_text(json.dumps(d7))
        rp7 = subprocess.run([str(rust_bin), "--henosis-evidence", str(hen_ev), "--g13-raw", str(g13_raw), "--epan-evidence", str(epan_ev), "--g31-raw", str(g31_raw), "--sphragis-evidence", str(s7), "--g42-raw", str(r7), "--bebaiosis-evidence", str(b7), "--require-all-pass"], capture_output=True, text=True)
        ncs.append({"id": "NC7_RUST_REQUIRE_ALL_PASS_FAILS", "rejected": (rp7.returncode != 0), "rc": rp7.returncode, "pass": (rp7.returncode != 0)})

        s8, b8, r8 = cp_all(); p8 = b8 / "G48_STANDALONE_GIT_PROVENANCE.json"; d8 = json.loads(p8.read_text()); d8["compiler_c_h_diff_empty"] = False; p8.write_text(json.dumps(d8))
        expect_fail("NC8_G48_COMPILER_C_H_DIFF_CONCEALMENT", lambda: reconcile_all(hen_ev, g13_raw, epan_ev, g31_raw, s8, r8, b8))

        s9, b9, r9 = cp_all(); (s9 / "G45_FINAL_RELEASE_ADJUDICATION.json").unlink()
        expect_fail("NC9_MISSING_SPHRAGIS_G45", lambda: reconcile_all(hen_ev, g13_raw, epan_ev, g31_raw, s9, r9, b9))

        s10, b10, r10 = cp_all(); p10 = b10 / "G51_SIGNER_TRUST_CLASSIFICATION.json"; d10 = json.loads(p10.read_text()); d10["signer_trust_status"] = "EXTERNAL_CA_VERIFIED"; p10.write_text(json.dumps(d10))
        expect_fail("NC10_FALSE_EXTERNAL_PKI_CLAIM", lambda: reconcile_all(hen_ev, g13_raw, epan_ev, g31_raw, s10, r10, b10))

        # NC11: Outer artifact_bindings mutation rejected by Rust --verify-outer-attestation
        fake_att = td / "fake_att.json"
        fake_att.write_text(json.dumps({"artifact_bindings": {"binaries/bebaiosis_rust_verifier_linux": "0" * 64}, "public_key_sha256": "0" * 64, "signer_trust_status": "LOCAL_NONPROD_UNANCHORED"}))
        fake_sig = td / "fake_sig.json"
        fake_sig.write_text(json.dumps({"attestation_sha256": "1" * 64, "signature_b64": "AAAA"}))
        rp11 = subprocess.run([str(rust_bin), "--verify-outer-attestation", str(fake_att), "--outer-sig", str(fake_sig), "--pubkey", str(SPH_CAP / "manifest" / "SPHRAGIS_PUBLIC_KEY.pem"), "--artifact-root", str(BEB_CAP)], capture_output=True, text=True)
        ncs.append({"id": "NC11_RUST_OUTER_BINDING_TAMPER_REJECTED", "rejected": (rp11.returncode != 0), "rc": rp11.returncode, "pass": (rp11.returncode != 0)})

        # NC12: good bundle verifies & 1-byte tampered Git bundle fails git clone --mirror (packfile SHA-1 check)
        eb_nc = td / "nc12_bare"
        subprocess.run(["git", "-c", "safe.directory=*", "init", "--bare", str(eb_nc)], cwd=str(td), check=True, capture_output=True)
        bad_b = td / "bad.bundle"
        raw_b = bytearray((BEB_CAP / "git" / "zcc_bebaiosis_complete.bundle").read_bytes())
        raw_b[-8] ^= 0xFF
        bad_b.write_bytes(bytes(raw_b))
        rc12_good = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(eb_nc), "bundle", "verify", str(BEB_CAP / "git" / "zcc_bebaiosis_complete.bundle")], cwd=str(td), capture_output=True, text=True).returncode
        rc12 = subprocess.run(["git", "-c", "safe.directory=*", "clone", "--mirror", str(bad_b), str(td / "bad_clone_nc")], cwd=str(td), capture_output=True, text=True).returncode
        ncs.append({"id": "NC12_GIT_BUNDLE_1_BYTE_TAMPER_REJECTED", "rejected": (rc12_good == 0 and rc12 != 0), "rc_good": rc12_good, "rc_bad": rc12, "pass": (rc12_good == 0 and rc12 != 0)})

    return ncs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--include-g49", action="store_true")
    ap.add_argument("--require-all-pass", action="store_true")
    ap.add_argument("--run-negative-controls", action="store_true")
    ap.add_argument("--verify-outer-attestation", action="store_true")
    args = ap.parse_args()

    hen_ev = HEN / "evidence" / "henosis_omega"
    g13_raw = HEN_CAP / "evidence" / "G13_RAW_SAMPLES.json"
    epan_ev = EPAN / "evidence" / "epanorthosis_omega"
    g31_raw = EPAN_CAP / "evidence" / "G31_RAW_SAMPLES.json"
    sph_ev = SPH / "evidence" / "sphragis_omega"
    g42_raw = SPH_CAP / "evidence" / "G42_RAW_SAMPLES.json"
    beb_ev = BEB / "evidence" / "bebaiosis_omega"

    rec = reconcile_all(hen_ev, g13_raw, epan_ev, g31_raw, sph_ev, g42_raw, beb_ev, include_g49=args.include_g49)

    rbin = BEB_CAP / "binaries" / "bebaiosis_rust_verifier_linux"
    if not rbin.is_file():
        raise RuntimeError(f"Missing canonical Linux Rust verifier {rbin}")

    cmd = [str(rbin), "--henosis-evidence", str(hen_ev), "--g13-raw", str(g13_raw), "--epan-evidence", str(epan_ev), "--g31-raw", str(g31_raw), "--sphragis-evidence", str(sph_ev), "--g42-raw", str(g42_raw), "--bebaiosis-evidence", str(beb_ev)]
    if args.include_g49:
        cmd.append("--include-g49")
    if args.require_all_pass:
        cmd.append("--require-all-pass")
    r_rust = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if r_rust.returncode != 0 or "BEBAIOSIS_RUST_VERIFY PASS" not in r_rust.stdout:
        raise RuntimeError(f"Canonical Linux Rust verifier failed ({r_rust.returncode}): {r_rust.stdout} {r_rust.stderr}")

    if args.verify_outer_attestation:
        att_p = BEB_CAP / "manifest" / "G49_OUTER_BINDING_ATTESTATION.json"
        sig_p = BEB_CAP / "manifest" / "G49_OUTER_BINDING_SIGNATURE.json"
        pub_p = BEB_CAP / "manifest" / "BEBAIOSIS_PUBLIC_KEY.pem"
        verify_outer_attestation_py(att_p, sig_p, pub_p, BEB_CAP)
        ro = subprocess.run([str(rbin), "--verify-outer-attestation", str(att_p), "--outer-sig", str(sig_p), "--pubkey", str(pub_p), "--artifact-root", str(BEB_CAP)], capture_output=True, text=True, timeout=30)
        if ro.returncode != 0 or "BEBAIOSIS_OUTER_ATTEST_VERIFY PASS" not in ro.stdout:
            raise RuntimeError(f"Rust outer verify failed: {ro.stdout} {ro.stderr}")
        print(f"[PASS] Outer attestation verified: {ro.stdout.strip()}", flush=True)

    if args.run_negative_controls:
        ncs = run_12_negative_controls(hen_ev, g13_raw, epan_ev, g31_raw, sph_ev, g42_raw, beb_ev, rbin)
        if not all(n["pass"] for n in ncs):
            raise RuntimeError(f"Negative controls failed: {ncs}")
        print("[PASS] 12/12 adversarial negative controls rejected cleanly", flush=True)

    if args.require_all_pass and (rec["epanorthosis_failed_gates"] or rec["sphragis_failed_gates"] or rec["bebaiosis_failed_gates"]):
        return 3

    print(f"[PASS] BEBAIOSIS Python+Rust verified {rec['total_gates_checked']} gates (16 HENOSIS + 19 EPAN + 10 SPHRAGIS + {rec['bebaiosis_gates_checked']} BEBAIOSIS) disp={rec['disposition']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
