#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS OMEGA / TYFLOS — Strictly Blind Multi-Session Runner (K06, K07, K15, K17, K19).
Reads ONLY TYFLOS_BLIND_MANIFEST.json. Never opens TYFLOS_UNBLIND_KEY.sealed.json.
Executes 5 independent sessions x 11 workloads x 50 trials x 9 blind IDs (= 24,750 measured runs).
Captures wall_ms + child wait4 rusage + per-session environmental telemetry + trial orders.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import krisis_stats as ks

ROOT = Path("/mnt/d/zcc-krisis-wt")
EV_DIR = ROOT / "evidence" / "krisis_omega"


def run_one_child(cmd: list[str], cwd: str, stdin_txt: str | None) -> tuple[str, float, dict]:
    t0 = time.perf_counter()
    p = subprocess.Popen(
        cmd, cwd=cwd,
        stdin=subprocess.PIPE if stdin_txt is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if stdin_txt is not None and p.stdin is not None:
        try:
            p.stdin.write(stdin_txt)
        finally:
            p.stdin.close()
    _, status, ru = os.wait4(p.pid, 0)
    dt = (time.perf_counter() - t0) * 1000.0
    out = p.stdout.read() if p.stdout else ""
    err = p.stderr.read() if p.stderr else ""
    if p.stdout:
        p.stdout.close()
    if p.stderr:
        p.stderr.close()
    rc = os.waitstatus_to_exitcode(status)
    if rc != 0:
        raise RuntimeError(f"Execution failed rc={rc}: {cmd}\n{err}")
    return out.strip(), dt, {
        "utime_ms": round(ru.ru_utime * 1000.0, 4),
        "stime_ms": round(ru.ru_stime * 1000.0, 4),
        "nvcsw": int(ru.ru_nvcsw),
        "nivcsw": int(ru.ru_nivcsw),
        "maxrss_kb": int(ru.ru_maxrss),
    }


def main():
    mpath = EV_DIR / "TYFLOS_BLIND_MANIFEST.json"
    manifest_bytes = mpath.read_bytes()
    manifest_sha = ks.sha256_bytes(manifest_bytes)
    manifest = json.loads(manifest_bytes.decode("utf-8"))

    # Verify sealed constitution & executable hashes
    seal = json.loads((EV_DIR / "K00_CONSTITUTION_SEAL.json").read_text(encoding="utf-8"))
    if ks.sha256_file(EV_DIR / "K00_POLICY_CONSTITUTION.json") != seal["constitution_sha256"]:
        raise RuntimeError("Constitution seal tampered!")
    if manifest["frozen_zcc_sha256"] != seal["frozen_zcc_sha256"]:
        raise RuntimeError("Manifest frozen_zcc_sha256 mismatch!")

    blind_ids = manifest["blind_ids"]
    workloads = manifest["workloads"]
    sessions = 5
    trials = 50
    warmups = 3
    base_seed = 20261217

    for sidx in range(1, sessions + 1):
        out_p = EV_DIR / f"TYFLOS_RAW_SESSION_{sidx}.json"
        if out_p.is_file():
            existing = json.loads(out_p.read_text(encoding="utf-8"))
            if existing.get("blind_manifest_sha256") == manifest_sha and existing.get("complete") is True:
                print(f"[TYFLOS RUN] Session {sidx}/5 already checkpointed cleanly; skipping.", flush=True)
                continue

        if sidx > 1:
            print(f"[TYFLOS RUN] Cooldown 3.0s before Session {sidx}/5...", flush=True)
            time.sleep(3.0)

        tel_before = ks.collect_env_telemetry()
        sess_rng = random.Random(base_seed + sidx * 7919)
        w_records = {}
        print(f"[TYFLOS RUN] === Starting Blind Session {sidx}/{sessions} ({len(workloads)} workloads x {trials} trials x {len(blind_ids)} blind IDs) ===", flush=True)

        w_list = list(workloads.keys())
        # Randomize workload execution order across sessions to mitigate session order bias
        sess_rng.shuffle(w_list)

        for wi, wkey in enumerate(w_list, 1):
            wdata = workloads[wkey]
            exp_out = wdata["expected_stdout"]
            entries = wdata["entries"]

            # Authenticate binary SHA-256 of executables on disk before running
            for bid in blind_ids:
                exe_p = Path(entries[bid]["exe"])
                if not exe_p.is_file() or ks.sha256_file(exe_p) != entries[bid]["exe_sha256"]:
                    raise RuntimeError(f"Executable tampered or missing for {wkey}/{bid}")

            # Warmups
            for _ in range(warmups):
                for bid in blind_ids:
                    e = entries[bid]
                    out, _, _ = run_one_child(e["cmd"], e["cwd"], e["stdin"])
                    if out != exp_out:
                        raise RuntimeError(f"Warmup output mismatch in session {sidx} {wkey}/{bid}")

            samples = {bid: [] for bid in blind_ids}
            rusage_agg = {bid: {"utime_ms": 0.0, "stime_ms": 0.0, "nvcsw": 0, "nivcsw": 0, "maxrss_kb": 0} for bid in blind_ids}
            trial_orders = []
            order = list(blind_ids)

            for t in range(trials):
                sess_rng.shuffle(order)
                trial_orders.append(list(order))
                for bid in order:
                    e = entries[bid]
                    out, dt, ru = run_one_child(e["cmd"], e["cwd"], e["stdin"])
                    if out != exp_out:
                        raise RuntimeError(f"Output mismatch in session {sidx} {wkey}/{bid} trial {t}: {out!r} != {exp_out!r}")
                    samples[bid].append(dt)
                    rusage_agg[bid]["utime_ms"] += ru["utime_ms"]
                    rusage_agg[bid]["stime_ms"] += ru["stime_ms"]
                    rusage_agg[bid]["nvcsw"] += ru["nvcsw"]
                    rusage_agg[bid]["nivcsw"] += ru["nivcsw"]
                    rusage_agg[bid]["maxrss_kb"] = max(rusage_agg[bid]["maxrss_kb"], ru["maxrss_kb"])

            for bid in blind_ids:
                rusage_agg[bid]["utime_ms"] = round(rusage_agg[bid]["utime_ms"], 3)
                rusage_agg[bid]["stime_ms"] = round(rusage_agg[bid]["stime_ms"], 3)

            w_records[wkey] = {
                "samples_ms": samples,
                "trial_orders": trial_orders,
                "rusage": rusage_agg,
                "valid": True,
            }
            print(f"  [Session {sidx}/5] {wi}/11 {wkey} complete (50x{len(blind_ids)} trials).", flush=True)

        tel_after = ks.collect_env_telemetry()
        sess_payload = {
            "schema": "zkaedi.krisis.tyflos_raw_session.v1",
            "session_index": sidx,
            "blind_manifest_sha256": manifest_sha,
            "constitution_sha256": seal["constitution_sha256"],
            "frozen_zcc_sha256": seal["frozen_zcc_sha256"],
            "trials_per_blind_id": trials,
            "warmups": warmups,
            "workload_execution_order": w_list,
            "telemetry_before": tel_before,
            "telemetry_after": tel_after,
            "workloads": w_records,
            "complete": True,
        }
        tmp_p = out_p.with_suffix(".tmp")
        tmp_p.write_text(json.dumps(sess_payload), encoding="utf-8")
        tmp_p.replace(out_p)
        print(f"[TYFLOS RUN] Saved Session {sidx}/5 atomically -> {out_p.name}", flush=True)


if __name__ == "__main__":
    main()
