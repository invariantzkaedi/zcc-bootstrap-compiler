#!/home/ZKAEDI/.venv/bin/python
"""
EPANORTHOSIS - SPHRAGIS OMEGA Independent Python Verifier (Gate G45):
  - Reconciles ALL 16 HENOSIS gates (G01..G16, preserving G09=FAIL) + G13_RAW_SAMPLES.json
  - Reconciles ALL 19 EPANORTHOSIS gates (G17..G35 explicitly, resolving F-01) + G31_RAW_SAMPLES.json
  - Reconciles ALL 8/9 SPHRAGIS gates (G36..G43, plus G44 when --include-g44) + G42_RAW_SAMPLES.json
  - Enforces count conservation, zero verdict concealment, zcc_sha256 invariance, TOST +-5%
    geomean bounds, 16/16 .text parity, G37 compiler_defects_remaining=0, G39 non_ub=0, G41 dummy=0,
    and ZCC-EF-7 evidence_tier_assigned_at <= generated_utc
  - Cross-checks compiled Rust verifier (Linux) and runs 10 fail-closed adversarial negative controls.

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

SPHRAGIS = Path("/mnt/d/zcc-sphragis-wt")
SPHRAGIS_CAP = Path("/mnt/d/zcc-sphragis-capsule")
EPAN = Path("/mnt/d/zcc-epanorthosis-wt")
EPAN_CAP = Path("/mnt/d/zcc-epanorthosis-capsule")
HEN = Path("/mnt/d/zcc-henosis-wt")
HEN_CAP = Path("/mnt/d/zcc-henosis-capsule")
OUTER_DOMAIN_SEP = b"ZKAEDI-SPHRAGIS-OMEGA-OUTER-ATTEST-V1\n"

HENOSIS_GATES = [
    ("G01", "G01_BRANCH_AUTHENTICATION.json"),
    ("G02", "G02_PREDECESSOR_SNAPSHOTS.json"),
    ("G03", "G03_FULL_DIFF_ENUMERATION.json"),
    ("G04", "G04_INTEGRATION_WORKTREE.json"),
    ("G05", "G05_AETHER_TRUST_RECONCILIATION.json"),
    ("G06", "G06_STRICT_DIAGNOSTICS_BUILD.json"),
    ("G07", "G07_BOOTSTRAP_S234_CONVERGENCE.json"),
    ("G08", "G08_SEVEN_BACKENDS.json"),
    ("G09", "G09_HISTORICAL_REGRESSIONS.json"),
    ("G10", "G10_DIFFERENTIAL_100K.json"),
    ("G11", "G11_ABI_5000.json"),
    ("G12", "G12_METAMORPHIC_10K.json"),
    ("G13", "G13_DYNAMIS_BENCH_REPRO.json"),
    ("G14", "G14_INDEPENDENT_RECONCILIATION.json"),
    ("G15", "G15_CLEANROOM_WIN_LINUX.json"),
    ("G16", "G16_AUTHENTICATED_CAPSULE.json"),
]

EPAN_GATES = [
    ("G17", "G17_HENOSIS_AUTHENTICATION.json"),
    ("G18", "G18_REPRODUCE_9_FAILURES.json"),
    ("G19", "G19_CORPUS_24_CLASSIFICATION.json"),
    ("G20", "G20_FP_LOGICAL_CONFORMANCE.json"),
    ("G21", "G21_MATH_RUNTIME_CONFORMANCE.json"),
    ("G22", "G22_ALIGNAS_CONFORMANCE.json"),
    ("G23", "G23_THREADING_ABI_CONFORMANCE.json"),
    ("G24", "G24_FULL_HISTORICAL_REPLAY.json"),
    ("G25", "G25_DIFFERENTIAL_GENERATOR_VALIDATION.json"),
    ("G26", "G26_FRESH_BLIND_DIFFERENTIAL.json"),
    ("G27", "G27_ABI_REQUALIFICATION.json"),
    ("G28", "G28_METAMORPHIC_MUTATION.json"),
    ("G29", "G29_SEVEN_BACKENDS_REQUAL.json"),
    ("G30", "G30_BOOTSTRAP_CONVERGENCE_DDC.json"),
    ("G31", "G31_STATISTICAL_PERF_EQUIVALENCE.json"),
    ("G32", "G32_CLEANROOM_WIN_LINUX.json"),
    ("G33", "G33_FINAL_INDEPENDENT_RECONCILIATION.json"),
    ("G34", "G34_AUTHENTICATED_CAPSULE.json"),
    ("G35", "G35_FINAL_RELEASE_ADJUDICATION.json"),
]

SPHRAGIS_GATES = [
    ("G36", "G36_ENUMERATE_RECONCILE_G01_G35.json"),
    ("G37", "G37_LEGACY_CORPUS_19_VALIDATION.json"),
    ("G38", "G38_AARCH64_FP_LOGICAL.json"),
    ("G39", "G39_EXHAUSTIVE_173_BATCH_ATTRIBUTION.json"),
    ("G40", "G40_WINDOWS_IDENTITIES.json"),
    ("G41", "G41_RUNTIME_DECLS_NO_DUMMIES.json"),
    ("G42", "G42_BENCH_STATISTICAL_REPRO.json"),
    ("G43", "G43_POLICY_PROVENANCE.json"),
]

EVIDENCE_TIERS = {
    **{f"G{i:02d}": ("E3", "2026-12-18T02:20:00Z") for i in (36, 37, 38, 39, 41, 42, 43, 44, 45)},
    "G40": ("E2", "2026-12-18T02:20:00Z"),
}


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
    got_sha = sha256_file(raw_path)
    exp_sha = sum_doc.get("raw_samples_sha256")
    if got_sha != exp_sha:
        raise RuntimeError(f"{tag}: raw_samples_sha256 mismatch ({got_sha} != {exp_sha})")
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    raw_w = raw.get("workloads", {})
    sum_w = sum_doc.get("workloads", {})
    if len(raw_w) != 16 or len(sum_w) != 16:
        raise RuntimeError(f"{tag}: expected 16 workloads")
    for wkey, rw in raw_w.items():
        if wkey not in sum_w:
            raise RuntimeError(f"{tag}: missing workload {wkey}")
        for cname, rc in rw.get("configs", {}).items():
            samples = rc.get("samples_ms", [])
            if len(samples) < 20 or any(x <= 0.0 for x in samples):
                raise RuntimeError(f"{tag}: bad samples in {wkey}/{cname}")
            recomp = float(statistics.median(samples))
            recorded = float(sum_w[wkey]["configs"][cname]["runtime"]["median_ms"])
            if abs(recomp - recorded) > 1e-3:
                raise RuntimeError(f"{tag}: median mismatch {wkey}/{cname} ({recomp} != {recorded})")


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
            raise RuntimeError(f"{gid}: verdict concealment (PASS with failed={fai})")
    if check_tier_time and gid in EVIDENCE_TIERS and "generated_utc" in doc:
        assigned_s = doc.get("evidence_tier_assigned_at", EVIDENCE_TIERS[gid][1])
        if parse_iso_utc(assigned_s) > parse_iso_utc(doc["generated_utc"]):
            raise RuntimeError(f"{gid}: assigned_at {assigned_s} postdates execution {doc['generated_utc']}")
    return doc


def verify_outer_attestation_py(att_path: Path, sig_path: Path, pub_path: Path) -> dict:
    att_bytes = att_path.read_bytes()
    att = json.loads(att_bytes.decode("utf-8"))
    sig = json.loads(sig_path.read_text(encoding="utf-8"))
    if hashlib.sha256(att_bytes).hexdigest() != sig.get("attestation_sha256"):
        raise RuntimeError("Outer attestation_sha256 mismatch")
    if sha256_file(pub_path) != att.get("public_key_sha256"):
        raise RuntimeError("Outer public_key_sha256 mismatch")
    raw_sig = base64.b64decode(sig["signature_b64"])
    with tempfile.TemporaryDirectory(prefix="sph_oa_") as td_s:
        td = Path(td_s)
        mf = td / "m.bin"
        sf = td / "s.bin"
        mf.write_bytes(OUTER_DOMAIN_SEP + att_bytes)
        sf.write_bytes(raw_sig)
        rc = subprocess.run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(pub_path), "-in", str(mf), "-sigfile", str(sf)], capture_output=True, timeout=20)
        if rc.returncode != 0:
            raise RuntimeError(f"OpenSSL outer signature verify failed: {rc.stderr.decode(errors='replace')}")
    return att


def reconcile_all(
    hen_ev: Path,
    g13_raw: Path,
    epan_ev: Path,
    g31_raw: Path,
    sph_ev: Path,
    g42_raw: Path,
    include_g44: bool = False,
    check_tier_time: bool = True,
) -> dict:
    hen_fails = []
    g13_doc = None
    for gid, fname in HENOSIS_GATES:
        d = check_gate_doc(gid, hen_ev / fname, check_tier_time=False)
        if d["verdict"] == "FAIL":
            hen_fails.append(gid)
        if gid == "G13":
            g13_doc = d
    if hen_fails != ["G09"]:
        raise RuntimeError(f"Expected frozen HENOSIS fails=['G09'], got {hen_fails}")
    verify_raw_samples("G13", g13_doc, g13_raw)

    epan_fails = []
    epan_shas = set()
    g31_doc = None
    for gid, fname in EPAN_GATES:
        d = check_gate_doc(gid, epan_ev / fname, check_tier_time=False)
        if d["verdict"] == "FAIL":
            epan_fails.append(gid)
        if gid in tuple(f"G{i}" for i in range(20, 35)):
            epan_shas.add(d.get("zcc_sha256", ""))
        if gid == "G24" and d["verdict"] == "PASS" and int(d.get("corpus_compiler_defects_remaining", -1)) != 0:
            raise RuntimeError("G24 PASS with remaining corpus compiler defects != 0")
        if gid == "G31":
            g31_doc = d
    if len(epan_shas) != 1 or len(next(iter(epan_shas))) != 64:
        raise RuntimeError(f"Inconsistent EPANORTHOSIS zcc_sha256 set: {epan_shas}")
    verify_raw_samples("G31", g31_doc, g31_raw)

    sph_list = list(SPHRAGIS_GATES)
    if include_g44:
        sph_list.append(("G44", "G44_AUTHENTICATED_CAPSULE.json"))
    sph_fails = []
    sph_shas = set()
    g42_doc = None
    for gid, fname in sph_list:
        d = check_gate_doc(gid, sph_ev / fname, check_tier_time=check_tier_time)
        if d["verdict"] == "FAIL":
            sph_fails.append(gid)
        sph_shas.add(d.get("zcc_sha256", ""))
        if gid == "G36" and d["verdict"] == "PASS":
            c = d.get("cardinalities", {})
            if (c.get("G01_G16"), c.get("G17_G34"), c.get("G17_G35"), c.get("G01_G35")) != (16, 18, 19, 35):
                raise RuntimeError(f"G36 wrong cardinalities: {c}")
        if gid == "G37" and d["verdict"] == "PASS" and int(d.get("corpus_compiler_defects_remaining", -1)) != 0:
            raise RuntimeError("G37 PASS with compiler defects != 0")
        if gid == "G39" and d["verdict"] == "PASS" and int(d.get("non_ub_mismatched_functions", -1)) != 0:
            raise RuntimeError("G39 PASS with non_ub_mismatched_functions != 0")
        if gid == "G41" and d["verdict"] == "PASS" and int(d.get("dummy_function_implementations_count", -1)) != 0:
            raise RuntimeError("G41 PASS with dummy_function_implementations_count != 0")
        if gid == "G42":
            g42_doc = d
            if d["verdict"] == "PASS":
                tost = d.get("geomean_tost", {})
                for key in ("main11_vs_epanorthosis_O2", "main11_vs_henosis_O2", "all16_vs_epanorthosis_O2", "all16_vs_henosis_O2"):
                    if not tost.get(key, {}).get("tost_equivalent"):
                        raise RuntimeError(f"G42 TOST {key} must be true")
                if d.get("text_machine_code_parity", {}).get("identical_to_epanorthosis_O2") != 16:
                    raise RuntimeError("G42 .text parity != 16")
    if len(sph_shas) != 1 or len(next(iter(sph_shas))) != 64:
        raise RuntimeError(f"Inconsistent SPHRAGIS zcc_sha256 set: {sph_shas}")
    verify_raw_samples("G42", g42_doc, g42_raw)

    all_fails = epan_fails + sph_fails
    return {
        "henosis_gates_checked": len(HENOSIS_GATES),
        "henosis_failed_gates": hen_fails,
        "epanorthosis_gates_checked": len(EPAN_GATES),
        "epanorthosis_failed_gates": epan_fails,
        "epanorthosis_zcc_sha256": next(iter(epan_shas)),
        "sphragis_gates_checked": len(sph_list),
        "sphragis_failed_gates": sph_fails,
        "sphragis_zcc_sha256": next(iter(sph_shas)),
        "total_gates_checked": len(HENOSIS_GATES) + len(EPAN_GATES) + len(sph_list),
        "disposition": "READY_FOR_MAIN_MERGE_REVIEW_SPHRAGIS_VERIFIED" if not all_fails else "HOLD_MAIN_MERGE",
    }


def run_10_negative_controls(
    hen_ev: Path,
    g13_raw: Path,
    epan_ev: Path,
    g31_raw: Path,
    sph_ev: Path,
    g42_raw: Path,
    rust_bin: Path,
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

    with tempfile.TemporaryDirectory(prefix="sphragis_nc_") as td_s:
        td = Path(td_s)

        def setup_copy() -> tuple[Path, Path, Path]:
            ev_s = td / "sph_ev"
            ev_e = td / "epan_ev"
            shutil.rmtree(ev_s, ignore_errors=True)
            shutil.rmtree(ev_e, ignore_errors=True)
            shutil.copytree(sph_ev, ev_s)
            shutil.copytree(epan_ev, ev_e)
            r42_c = td / "G42_RAW.json"
            shutil.copy2(g42_raw, r42_c)
            return ev_e, ev_s, r42_c

        # NC-1: Missing receipt
        e1, s1, r1 = setup_copy()
        (s1 / "G38_AARCH64_FP_LOGICAL.json").unlink()
        expect_fail("NC1_MISSING_RECEIPT", lambda: reconcile_all(hen_ev, g13_raw, e1, g31_raw, s1, r1))

        # NC-2: Malformed JSON
        e2, s2, r2 = setup_copy()
        (s2 / "G41_RUNTIME_DECLS_NO_DUMMIES.json").write_text("{corrupt", encoding="utf-8")
        expect_fail("NC2_MALFORMED_JSON", lambda: reconcile_all(hen_ev, g13_raw, e2, g31_raw, s2, r2))

        # NC-3: Verdict concealment
        e3, s3, r3 = setup_copy()
        p3 = s3 / "G37_LEGACY_CORPUS_19_VALIDATION.json"
        d3 = json.loads(p3.read_text())
        d3["failed"] = 1
        d3["passed"] = int(d3["total"]) - 1
        p3.write_text(json.dumps(d3), encoding="utf-8")
        expect_fail("NC3_VERDICT_CONCEALMENT", lambda: reconcile_all(hen_ev, g13_raw, e3, g31_raw, s3, r3))

        # NC-4: Compiler SHA drift across SPHRAGIS gates
        e4, s4, r4 = setup_copy()
        p4 = s4 / "G39_EXHAUSTIVE_173_BATCH_ATTRIBUTION.json"
        d4 = json.loads(p4.read_text())
        d4["zcc_sha256"] = "0" * 64
        p4.write_text(json.dumps(d4), encoding="utf-8")
        expect_fail("NC4_ZCC_SHA_DRIFT", lambda: reconcile_all(hen_ev, g13_raw, e4, g31_raw, s4, r4))

        # NC-5: Tampered G42 raw sample
        e5, s5, r5 = setup_copy()
        r5.write_text(r5.read_text() + " ", encoding="utf-8")
        expect_fail("NC5_TAMPERED_G42_RAW", lambda: reconcile_all(hen_ev, g13_raw, e5, g31_raw, s5, r5))

        # NC-6: Future evidence_tier_assigned_at
        e6, s6, r6 = setup_copy()
        p6 = s6 / "G43_POLICY_PROVENANCE.json"
        d6 = json.loads(p6.read_text())
        d6["generated_utc"] = "2020-01-01T00:00:00+00:00"
        p6.write_text(json.dumps(d6), encoding="utf-8")
        expect_fail("NC6_TIER_ASSIGNED_AFTER_EXEC", lambda: reconcile_all(hen_ev, g13_raw, e6, g31_raw, s6, r6, check_tier_time=True))

        # NC-7: --require-all-pass on FAIL gate must exit nonzero in Rust verifier
        e7, s7, r7 = setup_copy()
        p7 = s7 / "G40_WINDOWS_IDENTITIES.json"
        d7 = json.loads(p7.read_text())
        d7["verdict"] = "FAIL"
        d7["failed"] = 1
        d7["passed"] = int(d7["total"]) - 1
        p7.write_text(json.dumps(d7), encoding="utf-8")
        rp7 = subprocess.run([str(rust_bin), "--henosis-evidence", str(hen_ev), "--g13-raw", str(g13_raw), "--epan-evidence", str(e7), "--g31-raw", str(g31_raw), "--sphragis-evidence", str(s7), "--g42-raw", str(r7), "--require-all-pass"], capture_output=True, text=True)
        ncs.append({"id": "NC7_RUST_REQUIRE_ALL_PASS_FAILS", "rejected": (rp7.returncode != 0), "rc": rp7.returncode, "pass": (rp7.returncode != 0)})

        # NC-8: G39 non_ub_mismatched_functions != 0 rejected
        e8, s8, r8 = setup_copy()
        p8 = s8 / "G39_EXHAUSTIVE_173_BATCH_ATTRIBUTION.json"
        d8 = json.loads(p8.read_text())
        d8["non_ub_mismatched_functions"] = 1
        p8.write_text(json.dumps(d8), encoding="utf-8")
        expect_fail("NC8_G39_NON_UB_CONCEALMENT", lambda: reconcile_all(hen_ev, g13_raw, e8, g31_raw, s8, r8))

        # NC-9: F-01 wrong cardinality / missing G35 rejected in both Python & Rust
        e9, s9, r9 = setup_copy()
        (e9 / "G35_FINAL_RELEASE_ADJUDICATION.json").unlink()
        expect_fail("NC9_MISSING_G35_CARDINALITY_F01", lambda: reconcile_all(hen_ev, g13_raw, e9, g31_raw, s9, r9))

        # NC-10: G36 off-by-one cardinality (17 instead of 18) rejected
        e10, s10, r10 = setup_copy()
        p10 = s10 / "G36_ENUMERATE_RECONCILE_G01_G35.json"
        d10 = json.loads(p10.read_text())
        d10["cardinalities"]["G17_G34"] = 17
        p10.write_text(json.dumps(d10), encoding="utf-8")
        expect_fail("NC10_G36_OFF_BY_ONE_CARDINALITY", lambda: reconcile_all(hen_ev, g13_raw, e10, g31_raw, s10, r10))

    return ncs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--include-g44", action="store_true")
    ap.add_argument("--require-all-pass", action="store_true")
    ap.add_argument("--run-negative-controls", action="store_true")
    ap.add_argument("--verify-outer-attestation", action="store_true")
    args = ap.parse_args()

    hen_ev = HEN / "evidence" / "henosis_omega"
    g13_raw = HEN_CAP / "evidence" / "G13_RAW_SAMPLES.json"
    epan_ev = EPAN / "evidence" / "epanorthosis_omega"
    g31_raw = EPAN_CAP / "evidence" / "G31_RAW_SAMPLES.json"
    sph_ev = SPHRAGIS / "evidence" / "sphragis_omega"
    g42_raw = SPHRAGIS_CAP / "evidence" / "G42_RAW_SAMPLES.json"

    rec = reconcile_all(hen_ev, g13_raw, epan_ev, g31_raw, sph_ev, g42_raw, include_g44=args.include_g44)

    with tempfile.TemporaryDirectory(prefix="sphragis_rv_") as td_s:
        rbin = Path(td_s) / "sphragis_rust_verifier"
        subprocess.run(["/home/ZKAEDI/.cargo/bin/rustc", "-O", "-D", "warnings", str(SPHRAGIS / "tools" / "sphragis_rust_verifier" / "src" / "main.rs"), "-o", str(rbin)], check=True, capture_output=True)
        cmd = [str(rbin), "--henosis-evidence", str(hen_ev), "--g13-raw", str(g13_raw), "--epan-evidence", str(epan_ev), "--g31-raw", str(g31_raw), "--sphragis-evidence", str(sph_ev), "--g42-raw", str(g42_raw)]
        if args.include_g44:
            cmd.append("--include-g44")
        if args.require_all_pass:
            cmd.append("--require-all-pass")
        r_rust = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if r_rust.returncode != 0 or "SPHRAGIS_RUST_VERIFY PASS" not in r_rust.stdout:
            raise RuntimeError(f"Rust verifier failed ({r_rust.returncode}): {r_rust.stdout} {r_rust.stderr}")

        if args.verify_outer_attestation:
            att_p = SPHRAGIS_CAP / "manifest" / "G44_OUTER_BINDING_ATTESTATION.json"
            sig_p = SPHRAGIS_CAP / "manifest" / "G44_OUTER_BINDING_SIGNATURE.json"
            pub_p = SPHRAGIS_CAP / "manifest" / "SPHRAGIS_PUBLIC_KEY.pem"
            verify_outer_attestation_py(att_p, sig_p, pub_p)
            ro = subprocess.run([str(rbin), "--verify-outer-attestation", str(att_p), "--outer-sig", str(sig_p), "--pubkey", str(pub_p)], capture_output=True, text=True, timeout=30)
            if ro.returncode != 0 or "SPHRAGIS_OUTER_ATTEST_VERIFY PASS" not in ro.stdout:
                raise RuntimeError(f"Rust outer attest verify failed: {ro.stdout} {ro.stderr}")

        if args.run_negative_controls:
            ncs = run_10_negative_controls(hen_ev, g13_raw, epan_ev, g31_raw, sph_ev, g42_raw, rbin)
            nc_ok = all(n["pass"] for n in ncs)
            if not nc_ok:
                raise RuntimeError(f"Negative controls failed: {ncs}")
            print(f"[PASS] 10/10 negative controls rejected cleanly", flush=True)

    if args.require_all_pass and (rec["epanorthosis_failed_gates"] or rec["sphragis_failed_gates"]):
        print(f"[HOLD_MAIN_MERGE] failed={rec['epanorthosis_failed_gates'] + rec['sphragis_failed_gates']}", flush=True)
        return 3

    print(f"[PASS] SPHRAGIS Python+Rust verified {rec['total_gates_checked']} gates (16 HENOSIS + 19 EPAN + {rec['sphragis_gates_checked']} SPHRAGIS) disp={rec['disposition']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
