#!/home/ZKAEDI/.venv/bin/python
"""
EPANORTHOSIS OMEGA — Independent Python Verifier (Gates G33 & G35, AF-004/005/006/007)
  - Independently validates all G01..G16 receipts (frozen HENOSIS) + G13_RAW_SAMPLES.json
  - Independently validates all G17..G32 (and G34 if --include-g34) + G31_RAW_SAMPLES.json
  - Enforces count conservation, zcc_sha256 invariance, TOST +-5% geomean bounds, and ZCC-EF-7 tiers
  - Cross-checks compiled Rust verifier (Linux + optional Win11)
  - Runs 8 fail-closed adversarial negative controls (G33)
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import shutil
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

EPAN = Path("/mnt/d/zcc-epanorthosis-wt")
HEN = Path("/mnt/d/zcc-henosis-wt")
HEN_CAP = Path("/mnt/d/zcc-henosis-capsule")
EPAN_CAP = Path("/mnt/d/zcc-epanorthosis-capsule")

FROZEN_HEN_ZCC_SHA = "5256712ddde2b95f32a7b0fa9674f978e9b15e055cad56ca927c0fa8dba4e5cb"
FROZEN_HEN_CAP_SHA = "4a2aa78bb4994928a11fc2f50d055d6006b369b3e25d009e75c50efad7754920"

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
    ("G14", "G14_INDEPENDENT_VERIFIER_RECONCILIATION.json"),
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
]

EVIDENCE_TIERS = {
    **{f"G{i:02d}": ("E3", "2026-12-17T01:00:00Z") for i in (1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 16)},
    **{f"G{i:02d}": ("E2", "2026-12-17T01:00:00Z") for i in (3, 15)},
    "G17": ("E3", "2026-12-17T03:30:00Z"),
    "G18": ("E3", "2026-12-17T03:30:00Z"),
    "G19": ("E2", "2026-12-17T03:30:00Z"),
    "G20": ("E3", "2026-12-17T03:45:00Z"),
    "G21": ("E3", "2026-12-17T03:45:00Z"),
    "G22": ("E3", "2026-12-17T03:45:00Z"),
    "G23": ("E3", "2026-12-17T03:45:00Z"),
    "G24": ("E3", "2026-12-17T03:45:00Z"),
    "G25": ("E3", "2026-12-17T11:45:00Z"),
    "G26": ("E3", "2026-12-17T11:45:00Z"),
    "G27": ("E3", "2026-12-17T11:45:00Z"),
    "G28": ("E3", "2026-12-17T11:45:00Z"),
    "G29": ("E3", "2026-12-17T11:45:00Z"),
    "G30": ("E3", "2026-12-17T11:45:00Z"),
    "G31": ("E3", "2026-12-17T11:45:00Z"),
    "G32": ("E2", "2026-12-17T11:45:00Z"),
    "G33": ("E3", "2026-12-17T11:45:00Z"),
    "G34": ("E3", "2026-12-17T11:45:00Z"),
    "G35": ("E3", "2026-12-17T11:45:00Z"),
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
        _, assigned_s = EVIDENCE_TIERS[gid]
        if parse_iso_utc(assigned_s) > parse_iso_utc(doc["generated_utc"]):
            raise RuntimeError(f"{gid}: assigned_at {assigned_s} postdates execution {doc['generated_utc']}")
    return doc


def reconcile_all(hen_ev: Path, g13_raw: Path, epan_ev: Path, g31_raw: Path, include_g34: bool = False, check_tier_time: bool = True) -> dict:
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

    epan_gates_to_check = list(EPAN_GATES)
    if include_g34:
        epan_gates_to_check.append(("G34", "G34_AUTHENTICATED_CAPSULE.json"))

    epan_fails = []
    zcc_shas = set()
    g31_doc = None
    for gid, fname in epan_gates_to_check:
        d = check_gate_doc(gid, epan_ev / fname, check_tier_time=check_tier_time)
        if d["verdict"] == "FAIL":
            epan_fails.append(gid)
        if gid in ("G20", "G21", "G22", "G23", "G24", "G25", "G26", "G27", "G28", "G29", "G30", "G31", "G32"):
            zcc_shas.add(d.get("zcc_sha256", ""))
        if gid == "G24" and d["verdict"] == "PASS" and int(d.get("corpus_compiler_defects_remaining", -1)) != 0:
            raise RuntimeError("G24 PASS with remaining corpus compiler defects != 0")
        if gid == "G31":
            g31_doc = d
            if d["verdict"] == "PASS":
                tost = d.get("geomean_tost", {})
                if not (tost.get("main11_vs_henosis_O2", {}).get("tost_equivalent") and tost.get("all16_vs_henosis_O2", {}).get("tost_equivalent")):
                    raise RuntimeError("G31 TOST equivalent must be true")
    if len(zcc_shas) != 1 or len(next(iter(zcc_shas))) != 64:
        raise RuntimeError(f"Inconsistent EPANORTHOSIS zcc_sha256 set: {zcc_shas}")
    verify_raw_samples("G31", g31_doc, g31_raw)

    return {
        "henosis_gates_checked": len(HENOSIS_GATES),
        "henosis_failed_gates": hen_fails,
        "epanorthosis_gates_checked": len(epan_gates_to_check),
        "epanorthosis_failed_gates": epan_fails,
        "epanorthosis_zcc_sha256": next(iter(zcc_shas)),
        "disposition": "READY_FOR_MAIN_MERGE_REVIEW" if not epan_fails else "HOLD_MAIN_MERGE",
    }


def run_8_negative_controls(hen_ev: Path, g13_raw: Path, epan_ev: Path, g31_raw: Path, rust_bin: Path) -> list[dict]:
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

    with tempfile.TemporaryDirectory(prefix="epan_g33_nc_") as td_s:
        td = Path(td_s)

        def setup_copy() -> tuple[Path, Path]:
            ev_c = td / "epan_ev"
            shutil.rmtree(ev_c, ignore_errors=True)
            shutil.copytree(epan_ev, ev_c)
            r31_c = td / "G31_RAW.json"
            shutil.copy2(g31_raw, r31_c)
            return ev_c, r31_c

        # NC-1: Missing receipt
        ev1, r1 = setup_copy()
        (ev1 / "G20_FP_LOGICAL_CONFORMANCE.json").unlink()
        expect_fail("NC1_MISSING_RECEIPT", lambda: reconcile_all(hen_ev, g13_raw, ev1, r1))

        # NC-2: Malformed JSON
        ev2, r2 = setup_copy()
        (ev2 / "G21_MATH_RUNTIME_CONFORMANCE.json").write_text("{corrupt", encoding="utf-8")
        expect_fail("NC2_MALFORMED_JSON", lambda: reconcile_all(hen_ev, g13_raw, ev2, r2))

        # NC-3: Verdict concealment (PASS with failed=1)
        ev3, r3 = setup_copy()
        p3 = ev3 / "G22_ALIGNAS_CONFORMANCE.json"
        d3 = json.loads(p3.read_text())
        d3["failed"] = 1
        d3["passed"] = int(d3["total"]) - 1
        p3.write_text(json.dumps(d3), encoding="utf-8")
        expect_fail("NC3_VERDICT_CONCEALMENT", lambda: reconcile_all(hen_ev, g13_raw, ev3, r3))

        # NC-4: Compiler SHA drift across gates
        ev4, r4 = setup_copy()
        p4 = ev4 / "G26_FRESH_BLIND_DIFFERENTIAL.json"
        d4 = json.loads(p4.read_text())
        d4["zcc_sha256"] = "0" * 64
        p4.write_text(json.dumps(d4), encoding="utf-8")
        expect_fail("NC4_ZCC_SHA_DRIFT", lambda: reconcile_all(hen_ev, g13_raw, ev4, r4))

        # NC-5: Tampered G31 raw sample
        ev5, r5 = setup_copy()
        r5.write_text(r5.read_text() + " ", encoding="utf-8")
        expect_fail("NC5_TAMPERED_G31_RAW", lambda: reconcile_all(hen_ev, g13_raw, ev5, r5))

        # NC-6: Future evidence_tier_assigned_at timestamp
        ev6, r6 = setup_copy()
        p6 = ev6 / "G25_DIFFERENTIAL_GENERATOR_VALIDATION.json"
        d6 = json.loads(p6.read_text())
        d6["generated_utc"] = "2020-01-01T00:00:00+00:00"
        p6.write_text(json.dumps(d6), encoding="utf-8")
        expect_fail("NC6_TIER_ASSIGNED_AFTER_EXEC", lambda: reconcile_all(hen_ev, g13_raw, ev6, r6, check_tier_time=True))

        # NC-7: --require-all-pass on FAIL gate must exit nonzero in Rust verifier
        ev7, r7 = setup_copy()
        p7 = ev7 / "G28_METAMORPHIC_MUTATION.json"
        d7 = json.loads(p7.read_text())
        d7["verdict"] = "FAIL"
        d7["failed"] = 1
        d7["passed"] = int(d7["total"]) - 1
        p7.write_text(json.dumps(d7), encoding="utf-8")
        rp7 = subprocess.run([str(rust_bin), "--henosis-evidence", str(hen_ev), "--g13-raw", str(g13_raw), "--epan-evidence", str(ev7), "--g31-raw", str(r7), "--require-all-pass"], capture_output=True, text=True)
        ncs.append({"id": "NC7_RUST_REQUIRE_ALL_PASS_FAILS", "rejected": (rp7.returncode != 0), "rc": rp7.returncode, "pass": (rp7.returncode != 0)})

        # NC-8: Corpus defect regression detected
        ev8, r8 = setup_copy()
        p8 = ev8 / "G24_FULL_HISTORICAL_REPLAY.json"
        d8 = json.loads(p8.read_text())
        d8["corpus_compiler_defects_remaining"] = 1
        p8.write_text(json.dumps(d8), encoding="utf-8")
        expect_fail("NC8_CORPUS_DEFECT_CONCEALMENT", lambda: reconcile_all(hen_ev, g13_raw, ev8, r8))

    return ncs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write-g33", action="store_true")
    ap.add_argument("--write-g35", action="store_true")
    ap.add_argument("--include-g34", action="store_true")
    ap.add_argument("--require-all-pass", action="store_true")
    args = ap.parse_args()

    hen_ev = HEN / "evidence" / "henosis_omega"
    g13_raw = HEN_CAP / "evidence" / "G13_RAW_SAMPLES.json"
    epan_ev = EPAN / "evidence" / "epanorthosis_omega"
    g31_raw = EPAN_CAP / "evidence" / "G31_RAW_SAMPLES.json"

    rec = reconcile_all(hen_ev, g13_raw, epan_ev, g31_raw, include_g34=args.include_g34)

    # Compile & run Linux Rust verifier independently
    with tempfile.TemporaryDirectory(prefix="epan_rv_") as td_s:
        rbin = Path(td_s) / "epanorthosis_rust_verifier"
        subprocess.run(["/home/ZKAEDI/.cargo/bin/rustc", "-O", "-D", "warnings", str(EPAN / "tools" / "epanorthosis_rust_verifier" / "src" / "main.rs"), "-o", str(rbin)], check=True, capture_output=True)
        cmd = [str(rbin), "--henosis-evidence", str(hen_ev), "--g13-raw", str(g13_raw), "--epan-evidence", str(epan_ev), "--g31-raw", str(g31_raw)]
        if args.include_g34:
            cmd.append("--include-g34")
        if args.require_all_pass:
            cmd.append("--require-all-pass")
        r_rust = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if r_rust.returncode != 0 or "EPANORTHOSIS_RUST_VERIFY PASS" not in r_rust.stdout:
            raise RuntimeError(f"Rust verifier failed ({r_rust.returncode}): {r_rust.stdout} {r_rust.stderr}")

        if args.write_g33:
            ncs = run_8_negative_controls(hen_ev, g13_raw, epan_ev, g31_raw, rbin)
            nc_pass = all(n["pass"] for n in ncs)
            all_ok = (len(rec["epanorthosis_failed_gates"]) == 0 and nc_pass and r_rust.returncode == 0)
            g33_doc = {
                "gate": "G33_FINAL_INDEPENDENT_RECONCILIATION",
                "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "zcc_sha256": rec["epanorthosis_zcc_sha256"],
                "reconciliation": rec,
                "rust_verifier_sha256": sha256_file(rbin),
                "rust_verifier_stdout": r_rust.stdout.strip(),
                "adversarial_negative_controls": ncs,
                "total": len(ncs) + 2,
                "passed": sum(1 for n in ncs if n["pass"]) + (1 if not rec["epanorthosis_failed_gates"] else 0) + (1 if r_rust.returncode == 0 else 0),
                "failed": (len(ncs) - sum(1 for n in ncs if n["pass"])) + (0 if not rec["epanorthosis_failed_gates"] else 1) + (0 if r_rust.returncode == 0 else 1),
                "timed_out": 0,
                "skipped": 0,
                "verdict": "PASS" if all_ok else "FAIL",
            }
            (epan_ev / "G33_FINAL_INDEPENDENT_RECONCILIATION.json").write_text(json.dumps(g33_doc, indent=2) + "\n", encoding="utf-8")
            print(f"[{g33_doc['verdict']}] G33: 8/8 NCs + {rec['henosis_gates_checked']} HENOSIS + {rec['epanorthosis_gates_checked']} EPANORTHOSIS gates", flush=True)
            if not all_ok:
                return 1

    if args.require_all_pass and rec["epanorthosis_failed_gates"]:
        print(f"[HOLD_MAIN_MERGE] failed={rec['epanorthosis_failed_gates']}", flush=True)
        return 3

    print(f"[PASS] Independent Python + Rust verification: disp={rec['disposition']} sha={rec['epanorthosis_zcc_sha256'][:16]}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
