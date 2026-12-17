#!/home/ZKAEDI/.venv/bin/python
"""
HENOSIS OMEGA — Gate G14: Independent Reconciliation & Rust/Python Verifier Parity
  - Compiles zero-dependency Rust verifier with `rustc -D warnings`
  - Independently reconciles G01..G13 receipts + G13_RAW_SAMPLES.json via BOTH
    Python and Rust verifiers
  - Executes 6 adversarial negative controls on BOTH Rust and Python verifiers and
    verifies 100% parity (both accept valid baseline, both reject all 6 mutations).
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

WT = Path("/mnt/d/zcc-henosis-wt")
EV_DIR = WT / "evidence" / "henosis_omega"
CAP_EV = Path("/mnt/d/zcc-henosis-capsule/evidence")
G13_RAW = CAP_EV / "G13_RAW_SAMPLES.json"
RUST_SRC = WT / "tools" / "henosis_rust_verifier" / "src" / "main.rs"
RUSTC = "/home/ZKAEDI/.cargo/bin/rustc"

REQUIRED_GATES = [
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


def verify_python(ev_dir: Path, raw_path: Path, require_all_pass: bool = False) -> tuple[bool, str, list[str]]:
    try:
        zcc_sha_ref = None
        g13_doc = None
        failed_gates: list[str] = []
        for idx, (gid, fname) in enumerate(REQUIRED_GATES):
            p = ev_dir / fname
            if not p.is_file():
                return False, f"missing {fname}", failed_gates
            j = json.loads(p.read_text(encoding="utf-8"))
            verdict = j.get("verdict")
            if verdict not in ("PASS", "FAIL"):
                return False, f"{gid} invalid verdict={verdict}", failed_gates
            tot = int(j["total"])
            pas = int(j["passed"])
            fai = int(j["failed"])
            to = int(j["timed_out"])
            sk = int(j["skipped"])
            if tot <= 0 or pas < 0 or fai < 0 or to < 0 or sk < 0 or (pas + fai + to + sk != tot):
                return False, f"{gid} count conservation invariant failed", failed_gates
            if verdict == "PASS" and (fai != 0 or to != 0 or sk != 0 or pas != tot):
                return False, f"{gid} verdict concealment detected", failed_gates
            if verdict == "FAIL" and fai == 0 and to == 0 and sk == 0:
                return False, f"{gid} inconsistent FAIL verdict", failed_gates
            if verdict == "FAIL":
                failed_gates.append(gid)
            if idx >= 4:
                if gid == "G06":
                    zs = j["canonical_zcc_sha256"]
                elif gid == "G13":
                    zs = j["zcc_henosis_sha256"]
                else:
                    zs = j["zcc_sha256"]
                if len(zs) != 64:
                    return False, f"{gid} invalid sha256", failed_gates
                if zcc_sha_ref is None:
                    zcc_sha_ref = zs
                elif zs != zcc_sha_ref:
                    return False, f"{gid} zcc_sha256 drift", failed_gates
            if gid == "G13":
                g13_doc = j

        if sha256_file(raw_path) != g13_doc["raw_samples_sha256"]:
            return False, "G13 raw_samples_sha256 mismatch", failed_gates
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        if len(raw["workloads"]) != 16 or len(g13_doc["workloads"]) != 16:
            return False, "G13 workload count != 16", failed_gates
        for wk, rw in raw["workloads"].items():
            sw = g13_doc["workloads"][wk]
            for cn, rc in rw["configs"].items():
                samps = rc["samples_ms"]
                if len(samps) < 20 or any(x <= 0 for x in samps):
                    return False, f"{wk}/{cn} invalid samples", failed_gates
                med = statistics.median(samps)
                s_med = sw["configs"][cn]["runtime"]["median_ms"]
                if abs(med - s_med) > 1e-3:
                    return False, f"{wk}/{cn} median mismatch {med} vs {s_med}", failed_gates
        if require_all_pass and failed_gates:
            return False, f"HOLD_MAIN_MERGE failed_gates={failed_gates}", failed_gates
        disp = "HOLD_MAIN_MERGE" if failed_gates else "READY_FOR_MAIN_MERGE"
        return True, f"PASS gates=13 zcc_sha256={zcc_sha_ref} merge_disposition={disp} failed_gates={failed_gates}", failed_gates
    except Exception as e:
        return False, str(e), []


def run_rust(rust_bin: Path, ev_dir: Path, raw_path: Path, require_all_pass: bool = False) -> tuple[bool, int, str]:
    cmd = [str(rust_bin), "--evidence-dir", str(ev_dir), "--g13-raw", str(raw_path)]
    if require_all_pass:
        cmd.append("--require-all-pass")
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    return (r.returncode == 0), r.returncode, (r.stdout + "\n" + r.stderr).strip()


def parse_rust_failed_gates(rs_msg: str) -> list[str]:
    marker = "failed_gates=["
    idx = rs_msg.find(marker)
    if idx < 0:
        return []
    end = rs_msg.find("]", idx)
    if end < 0:
        return []
    inner = rs_msg[idx + len(marker):end].strip()
    return [x for x in inner.split(",") if x]


def main() -> int:
    t0 = time.monotonic()
    EV_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="henosis_g14_") as td_str:
        td = Path(td_str)
        rust_bin = td / "henosis_rust_verifier"
        print("[G14] Compiling zero-dep Rust verifier with rustc -D warnings...", flush=True)
        rc = subprocess.run([RUSTC, "-O", "-D", "warnings", str(RUST_SRC), "-o", str(rust_bin)], capture_output=True, text=True, timeout=120)
        if rc.returncode != 0:
            raise RuntimeError(f"Rust verifier build failed:\n{rc.stderr}")

        # Positive reconciliation (truthful receipt & mathematical consistency)
        py_ok, py_msg, py_failed = verify_python(EV_DIR, G13_RAW, require_all_pass=False)
        rs_ok, rs_rc, rs_msg = run_rust(rust_bin, EV_DIR, G13_RAW, require_all_pass=False)
        rs_failed = parse_rust_failed_gates(rs_msg)
        pos_parity = (py_ok and rs_ok and py_failed == rs_failed)
        disp = "HOLD_MAIN_MERGE" if py_failed else "READY_FOR_MAIN_MERGE"
        print(f"  [G14:POS] python={py_ok} rust={rs_ok}(rc={rs_rc}) failed_gates={py_failed} disp={disp} | {rs_msg}", flush=True)

        # 7 Adversarial Negative Controls
        controls = []
        base_ev = td / "base_ev"
        shutil.copytree(EV_DIR, base_ev)
        base_raw = td / "G13_RAW_SAMPLES.json"
        shutil.copy2(G13_RAW, base_raw)

        def test_nc(nc_id: str, mut_fn, req_all_pass: bool = False) -> None:
            cev = td / f"nc_{nc_id}_ev"
            shutil.copytree(base_ev, cev)
            craw = td / f"nc_{nc_id}_raw.json"
            shutil.copy2(base_raw, craw)
            mut_fn(cev, craw)
            pok, _pmsg, _pf = verify_python(cev, craw, require_all_pass=req_all_pass)
            rok, rrc, rmsg = run_rust(rust_bin, cev, craw, require_all_pass=req_all_pass)
            ok = (not pok) and (not rok)
            controls.append({
                "id": nc_id,
                "python_rejected": not pok,
                "rust_rejected": not rok,
                "rust_rc": rrc,
                "parity": (pok == rok),
                "pass": ok,
                "rust_msg": rmsg[:200],
            })
            print(f"  [G14:NC:{nc_id}] py_rej={not pok} rust_rej={not rok}(rc={rrc}) -> {'PASS' if ok else 'FAIL'}", flush=True)

        def nc_missing(cev: Path, _craw: Path) -> None:
            (cev / "G09_HISTORICAL_REGRESSIONS.json").unlink()

        def nc_count_tamper(cev: Path, _craw: Path) -> None:
            p = cev / "G10_DIFFERENTIAL_100K.json"
            d = json.loads(p.read_text())
            d["failed"] = 1
            p.write_text(json.dumps(d))

        def nc_verdict_conceal(cev: Path, _craw: Path) -> None:
            p = cev / "G10_DIFFERENTIAL_100K.json"
            d = json.loads(p.read_text())
            d["failed"] = 1
            d["passed"] = d["total"] - 1
            p.write_text(json.dumps(d))

        def nc_zcc_sha_drift(cev: Path, _craw: Path) -> None:
            p = cev / "G08_SEVEN_BACKENDS.json"
            d = json.loads(p.read_text())
            d["zcc_sha256"] = "0" * 64
            p.write_text(json.dumps(d))

        def nc_g13_raw_tamper(_cev: Path, craw: Path) -> None:
            d = json.loads(craw.read_text())
            wk = sorted(d["workloads"].keys())[0]
            d["workloads"][wk]["configs"]["henosis_O2"]["samples_ms"][0] += 50.0
            craw.write_text(json.dumps(d))

        def nc_g13_median_tamper(cev: Path, _craw: Path) -> None:
            p = cev / "G13_DYNAMIS_BENCH_REPRO.json"
            d = json.loads(p.read_text())
            wk = sorted(d["workloads"].keys())[0]
            d["workloads"][wk]["configs"]["henosis_O2"]["runtime"]["median_ms"] += 5.0
            p.write_text(json.dumps(d))

        def nc_release_blocks_fail(cev: Path, _craw: Path) -> None:
            p = cev / "G05_AETHER_TRUST_RECONCILIATION.json"
            d = json.loads(p.read_text())
            d["verdict"] = "FAIL"
            d["failed"] = 1
            d["passed"] = d["total"] - 1
            p.write_text(json.dumps(d))

        test_nc("NC1_MISSING_GATE", nc_missing)
        test_nc("NC2_COUNT_EQUATION_TAMPER", nc_count_tamper)
        test_nc("NC3_VERDICT_CONCEALMENT", nc_verdict_conceal)
        test_nc("NC4_ZCC_SHA_DRIFT", nc_zcc_sha_drift)
        test_nc("NC5_G13_RAW_TAMPER", nc_g13_raw_tamper)
        test_nc("NC6_G13_MEDIAN_MISMATCH", nc_g13_median_tamper)
        test_nc("NC7_RELEASE_GATE_BLOCKS_FAILING_MERGE", nc_release_blocks_fail, req_all_pass=True)

    total = 1 + len(controls)
    passed = (1 if pos_parity else 0) + sum(1 for c in controls if c["pass"])
    failed = total - passed
    doc = {
        "gate": "G14_INDEPENDENT_RECONCILIATION",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": sha256_file(WT / "zcc"),
        "rust_verifier_src_sha256": sha256_file(RUST_SRC),
        "failed_gates": py_failed,
        "release_merge_disposition": disp,
        "positive": {
            "python_pass": py_ok,
            "rust_pass": rs_ok,
            "parity": pos_parity,
            "python_msg": py_msg,
            "rust_msg": rs_msg,
        },
        "negative_controls": controls,
        "total": total,
        "passed": passed,
        "failed": failed,
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if failed == 0 else "FAIL",
    }
    (EV_DIR / "G14_INDEPENDENT_RECONCILIATION.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{'PASS' if failed==0 else 'FAIL'}] G14 complete ({passed}/{total})", flush=True)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
