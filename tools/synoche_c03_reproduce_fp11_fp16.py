#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI ELENCHOS III / SYNOCHE OMEGA — Gate C03:
Reproduces all 6 newly identified ELENCHOS II false-pass conditions (FP11..FP16)
against the UNMODIFIED /mnt/d/zcc-elenchos-wt/tools/elenchos_independent_verifier.py
using isolated /tmp/synoche_fp_repro copies (never mutating D:/zcc-elenchos-wt).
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
import sys
from pathlib import Path

ELENCHOS_ROOT = Path("/mnt/d/zcc-elenchos-wt")
SYNOCHE_ROOT = Path("/mnt/d/zcc-synoche-wt")
EV_SYNOCHE = SYNOCHE_ROOT / "evidence" / "synoche_omega"

sys.path.insert(0, str(ELENCHOS_ROOT / "tools"))
import elenchos_independent_verifier as eiv  # noqa: E402
import elenchos_stats as es  # noqa: E402


def warm_bootstrap_cache(krisis_dir: Path) -> dict:
    """Pre-warm exact cache keys for unmutated TYFLOS raw sessions so in-process FP checks run fast."""
    cache = {}
    manifest = json.loads((krisis_dir / "TYFLOS_BLIND_MANIFEST.json").read_text(encoding="utf-8"))
    blind_ids = manifest["blind_ids"]
    wkeys = sorted(manifest["workloads"].keys())
    raw_sessions = [json.loads((krisis_dir / f"TYFLOS_RAW_SESSION_{i}.json").read_text(encoding="utf-8")) for i in range(1, 6)]

    def add_pair(cand_s, ref_s, n_boot, skey):
        csig = hashlib.sha256((f"{skey}|{n_boot}|" + ",".join(f"{x:.6f}" for x in cand_s) + "|" + ",".join(f"{x:.6f}" for x in ref_s)).encode()).hexdigest()
        if csig not in cache:
            cache[csig] = es.separated_bootstrap_stats(cand_s, ref_s, n_resamples=n_boot, seed_key=skey)

    agg_by_sess = {
        bid: [[sum(s["workloads"][w]["samples_ms"][bid][t] for w in wkeys) for t in range(50)] for s in raw_sessions]
        for bid in blind_ids
    }
    agg_pooled = {bid: [x for sl in agg_by_sess[bid] for x in sl] for bid in blind_ids}
    for bc in blind_ids:
        for br in blind_ids:
            if bc == br:
                continue
            add_pair(agg_pooled[bc], agg_pooled[br], 10000, f"pooled|all11_aggregate|{bc}|{br}")
            for si in range(5):
                add_pair(agg_by_sess[bc][si], agg_by_sess[br][si], 3000, f"sess{si}|all11_aggregate|{bc}|{br}")

    for w in wkeys:
        s_by_s = {b: [s["workloads"][w]["samples_ms"][b] for s in raw_sessions] for b in blind_ids}
        s_pool = {b: [x for lst in s_by_s[b] for x in lst] for b in blind_ids}
        for bc in blind_ids:
            for br in blind_ids:
                if bc == br:
                    continue
                add_pair(s_pool[bc], s_pool[br], 10000, f"pooled|{w}|{bc}|{br}")
                for si in range(5):
                    add_pair(s_by_s[bc][si], s_by_s[br][si], 3000, f"sess{si}|{w}|{bc}|{br}")
    return cache


def reseal_blind(ev_dir: Path, sealed_obj: dict) -> None:
    p = ev_dir / "ELENCHOS_TYFLOS_BLIND_SEALED.json"
    raw = (json.dumps(sealed_obj, separators=(",", ":")) + "\n").encode("utf-8")
    p.write_bytes(raw)
    sha = es.sha256_bytes(raw)
    sp = ev_dir / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256"
    srec = json.loads(sp.read_text(encoding="utf-8"))
    srec["blind_analysis_sha256"] = sha
    srec["size_bytes"] = len(raw)
    sp.write_text(json.dumps(srec, indent=2) + "\n", encoding="utf-8")
    up = ev_dir / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json"
    unb = json.loads(up.read_text(encoding="utf-8"))
    unb["blind_analysis_sha256_verified"] = sha
    up.write_text(json.dumps(unb, indent=2) + "\n", encoding="utf-8")


def fresh_case(tmp_base: Path, name: str, base_ev: Path, base_kr: Path) -> tuple[Path, Path]:
    cd = tmp_base / name
    if cd.exists():
        shutil.rmtree(cd)
    ev = cd / "elenchos_omega"
    kr = cd / "krisis_omega"
    shutil.copytree(base_ev, ev)
    shutil.copytree(base_kr, kr)
    return ev, kr


def main() -> int:
    print("[SYNOCHE C03] Reproducing FP11..FP16 against UNMODIFIED ELENCHOS II verifier...", flush=True)
    EV_SYNOCHE.mkdir(parents=True, exist_ok=True)
    tmp_base = Path("/tmp/synoche_fp_repro")
    if tmp_base.exists():
        shutil.rmtree(tmp_base)
    tmp_base.mkdir(parents=True, exist_ok=True)

    base_ev = ELENCHOS_ROOT / "evidence" / "elenchos_omega"
    base_kr = ELENCHOS_ROOT / "evidence" / "krisis_omega"
    zcc_bin = ELENCHOS_ROOT / "zcc"

    reproductions = []
    try:
        print("[SYNOCHE C03] Warming unmutated TYFLOS bootstrap cache...", flush=True)
        bcache = warm_bootstrap_cache(base_kr)
        print(f"[SYNOCHE C03] Cache ready ({len(bcache)} entries). Running FP11..FP16...", flush=True)

        # FP11: Missing/empty/truncated artifact inventory in E01 passes silently
        ev, kr = fresh_case(tmp_base, "fp11", base_ev, base_kr)
        e01_p = ev / "E01_BASE_AND_PRESERVED_INPUTS.json"
        e01 = json.loads(e01_p.read_text(encoding="utf-8"))
        orig_count = len(e01["preserved_krisis_artifacts"])
        e01["preserved_krisis_artifacts"] = {}
        e01_p.write_text(json.dumps(e01, indent=2) + "\n", encoding="utf-8")
        res11 = eiv.verify_bundle(ev, kr, zcc_bin, ELENCHOS_ROOT, check_preds=True, check_e10=True, bootstrap_cache=bcache)
        reproductions.append({
            "id": "FP11",
            "title": "Empty/truncated artifact inventory accepted silently",
            "mutation": f"Cleared E01.preserved_krisis_artifacts ({orig_count} -> 0 keys)",
            "unmodified_verifier_verdict": res11.get("verdict"),
            "reproduced": (res11.get("verdict") == "PASS"),
        })
        print(f"  FP11 verdict={res11.get('verdict')} reproduced={reproductions[-1]['reproduced']}", flush=True)

        # FP12: Swapped formal Z3 obligation & negative control identities + stripped M3 unconditional keys
        ev, kr = fresh_case(tmp_base, "fp12", base_ev, base_kr)
        e08_p = ev / "E08_APODEIXIS_Z3.json"
        e08 = json.loads(e08_p.read_text(encoding="utf-8"))
        for idx, ob in enumerate(e08["obligations"]):
            ob["name"] = f"SPOOFED_OBLIGATION_{idx:02d}"
        for idx, mc in enumerate(e08["negative_mutation_controls"]):
            mc["name"] = f"SPOOFED_NEG_CTRL_{idx+1}"
            mc["unconditional_contradiction"] = False
            mc["counterexample"] = {"dummy": "0x1"}
        e08_p.write_text(json.dumps(e08, indent=2) + "\n", encoding="utf-8")
        res12 = eiv.verify_bundle(ev, kr, zcc_bin, ELENCHOS_ROOT, check_preds=True, check_e10=True, bootstrap_cache=bcache)
        reproductions.append({
            "id": "FP12",
            "title": "Spoofed Z3 obligation/negative-control names & stripped M3 unconditional witness accepted",
            "mutation": "Renamed all 62 obligations -> SPOOFED_OBLIGATION_*, all 8 controls -> SPOOFED_NEG_CTRL_*, cleared M3 unconditional_contradiction & lhs/rhs",
            "unmodified_verifier_verdict": res12.get("verdict"),
            "reproduced": (res12.get("verdict") == "PASS"),
        })
        print(f"  FP12 verdict={res12.get('verdict')} reproduced={reproductions[-1]['reproduced']}", flush=True)

        # FP13: Non-strict executable authentication via CLI (--zcc-bin /nonexistent & empty --zcc-bin "")
        cli_ev, cli_kr = fresh_case(tmp_base, "fp13", base_ev, base_kr)
        proc13a = subprocess.run(
            [
                "/home/ZKAEDI/.venv/bin/python", "-O", "-B",
                str(ELENCHOS_ROOT / "tools" / "elenchos_independent_verifier.py"),
                "--evidence-dir", str(cli_ev),
                "--krisis-ev-dir", str(cli_kr),
                "--root-dir", str(ELENCHOS_ROOT),
                "--zcc-bin", "/tmp/does_not_exist_zcc_binary",
            ],
            capture_output=True, text=True, timeout=300,
        )
        proc13b = subprocess.run(
            [
                "/home/ZKAEDI/.venv/bin/python", "-O", "-B",
                str(ELENCHOS_ROOT / "tools" / "elenchos_independent_verifier.py"),
                "--evidence-dir", str(cli_ev),
                "--krisis-ev-dir", str(cli_kr),
                "--root-dir", str(ELENCHOS_ROOT),
                "--zcc-bin", "",
            ],
            capture_output=True, text=True, timeout=300,
        )
        reproductions.append({
            "id": "FP13",
            "title": "Missing/empty --zcc-bin silently skips compiler executable authentication",
            "mutation": "CLI --zcc-bin /tmp/does_not_exist_zcc_binary and --zcc-bin ''",
            "rc_missing_path": proc13a.returncode,
            "stdout_missing_path": proc13a.stdout.strip(),
            "rc_empty_arg": proc13b.returncode,
            "stdout_empty_arg": proc13b.stdout.strip(),
            "reproduced": (proc13a.returncode == 0 and proc13b.returncode == 0 and "PASS" in proc13a.stdout and "PASS" in proc13b.stdout),
        })
        print(f"  FP13 rc=({proc13a.returncode},{proc13b.returncode}) reproduced={reproductions[-1]['reproduced']}", flush=True)

        # FP14: Contradictory leaf rows & duplicate IDs inside E10_ADVERSARIAL_272_RESULTS.json
        ev, kr = fresh_case(tmp_base, "fp14", base_ev, base_kr)
        e10_p = ev / "E10_ADVERSARIAL_272_RESULTS.json"
        e10 = json.loads(e10_p.read_text(encoding="utf-8"))
        e10["controls"][0] = {"id": "DUP_CTRL", "expected": ["X"], "observed": "FALSE_PASS", "ok": False}
        e10["controls"][1]["id"] = "DUP_CTRL"
        e10_p.write_text(json.dumps(e10, indent=2) + "\n", encoding="utf-8")
        res14 = eiv.verify_bundle(ev, kr, zcc_bin, ELENCHOS_ROOT, check_preds=True, check_e10=True, bootstrap_cache=bcache)
        reproductions.append({
            "id": "FP14",
            "title": "Contradictory leaf rows (ok=False, duplicate id) ignored when E10 summary claims pass=True",
            "mutation": "Mutated E10.controls[0]={ok:False,observed:FALSE_PASS,id:DUP_CTRL} & controls[1].id=DUP_CTRL",
            "unmodified_verifier_verdict": res14.get("verdict"),
            "reproduced": (res14.get("verdict") == "PASS"),
        })
        print(f"  FP14 verdict={res14.get('verdict')} reproduced={reproductions[-1]['reproduced']}", flush=True)

        # FP15: Unverified CI bounds/Pareto/aa_clone_audit/unblinded leaves/E07 -Os bootstrap & Holm
        ev, kr = fresh_case(tmp_base, "fp15", base_ev, base_kr)
        sealed = json.loads((ev / "ELENCHOS_TYFLOS_BLIND_SEALED.json").read_text(encoding="utf-8"))
        sealed["pairwise_all11_aggregate"][0]["pooled"]["paired_median_diff"]["ci95_low_ms"] = -9999.0
        sealed["pairwise_all11_aggregate"][0]["pooled"]["paired_median_diff"]["ci_excludes_zero"] = False
        sealed["blind_pareto_frontiers"] = {"runtime_vs_size": [], "geomean_vs_size": []}
        reseal_blind(ev, sealed)
        unb_p = ev / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json"
        unb = json.loads(unb_p.read_text(encoding="utf-8"))
        unb["aa_clone_audit"] = []
        unb["finalists_vs_m25"]["m31"]["aggregate_verdict"]["verdict"] = "FASTER_CONFIRMED"
        unb["revealed_pareto_frontiers"] = {"runtime_vs_size": [], "geomean_vs_size": []}
        unb_p.write_text(json.dumps(unb, indent=2) + "\n", encoding="utf-8")
        e07_p = ev / "ELENCHOS_E07_OS_RECONSTRUCTED.json"
        e07 = json.loads(e07_p.read_text(encoding="utf-8"))
        e07["aggregate_all11"]["m29"]["vs_m00"]["stat"]["paired_median_diff"]["ci95_low_ms"] = -9999.0
        e07["aggregate_all11"]["m29"]["vs_m00"]["p_holm_paired"] = 0.0
        e07["aggregate_all11"]["m29"]["vs_m00"]["classification"]["verdict"] = "FASTER_CONFIRMED"
        e07_p.write_text(json.dumps(e07, indent=2) + "\n", encoding="utf-8")
        res15 = eiv.verify_bundle(ev, kr, zcc_bin, ELENCHOS_ROOT, check_preds=True, check_e10=True, bootstrap_cache=bcache)
        reproductions.append({
            "id": "FP15",
            "title": "Tampered CI bounds, Pareto frontiers, emptied aa_clone_audit, contradicting unblinded finalists & tampered -Os E07 stats all pass",
            "mutation": "Tampered sealed ci95_low_ms/ci_excludes_zero, emptied blind/revealed Pareto & aa_clone_audit, contradicted finalists_vs_m25[m31], tampered E07 m29 CIs/p_holm/verdict",
            "unmodified_verifier_verdict": res15.get("verdict"),
            "reproduced": (res15.get("verdict") == "PASS"),
        })
        print(f"  FP15 verdict={res15.get('verdict')} reproduced={reproductions[-1]['reproduced']}", flush=True)

        # FP16: Partial-verification (--no-predecessors --no-e10 --write) returns PASS with SKIPPED gates!
        ev, kr = fresh_case(tmp_base, "fp16", base_ev, base_kr)
        proc16 = subprocess.run(
            [
                "/home/ZKAEDI/.venv/bin/python", "-O", "-B",
                str(ELENCHOS_ROOT / "tools" / "elenchos_independent_verifier.py"),
                "--evidence-dir", str(ev),
                "--krisis-ev-dir", str(kr),
                "--root-dir", str(ELENCHOS_ROOT),
                "--zcc-bin", str(zcc_bin),
                "--no-predecessors", "--no-e10", "--write",
            ],
            capture_output=True, text=True, timeout=300,
        )
        written16 = json.loads((ev / "ELENCHOS_FINAL_VERIFICATION.json").read_text(encoding="utf-8"))
        skipped_gates = {k: v for k, v in written16["gate_matrix_E01_E20"].items() if "SKIPPED" in str(v)}
        reproductions.append({
            "id": "FP16",
            "title": "Partial verification (--no-predecessors --no-e10 --write) returns exit 0 and writes verdict=PASS despite SKIPPED gates",
            "rc": proc16.returncode,
            "written_verdict": written16.get("verdict"),
            "skipped_gates": skipped_gates,
            "reproduced": (proc16.returncode == 0 and written16.get("verdict") == "PASS" and len(skipped_gates) == 3),
        })
        print(f"  FP16 rc={proc16.returncode} verdict={written16.get('verdict')} skipped={len(skipped_gates)} reproduced={reproductions[-1]['reproduced']}", flush=True)
    finally:
        if tmp_base.exists():
            shutil.rmtree(tmp_base, ignore_errors=True)

    repro_cnt = sum(1 for r in reproductions if r["reproduced"])
    out = {
        "schema": "zkaedi.synoche.c03_fp11_fp16_reproductions.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "target_verifier": "/mnt/d/zcc-elenchos-wt/tools/elenchos_independent_verifier.py",
        "total_fp": 6,
        "reproduced_count": repro_cnt,
        "conditions": reproductions,
        "pass": (repro_cnt == 6),
    }
    out_p = EV_SYNOCHE / "C03_FP11_FP16_REPRODUCTIONS.json"
    out_p.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"[SYNOCHE C03] Done: reproduced={repro_cnt}/6 pass={out['pass']}", flush=True)
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
