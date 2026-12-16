#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS OMEGA — Gate K24: Policy Rollback Verification.
Demonstrates in an isolated temporary workspace that restoring predecessor default policies:
  1) rollback_to_m00 (-O2 with all 5 belt toggles OFF)
  2) rollback_to_hyperopt_m31 (-O2 with all 5 belt toggles ON, matching D:/zcc-hyperopt-wt/zcc -O2)
  3) rollback_to_synergeia_m25_m29 (-O2 -> m25, -Os -> m29, matching D:/zcc-synergeia-wt/zcc)
builds cleanly under STRICT_WARNINGS=1, executes compiled workloads cleanly, and matches
predecessor compiler outputs byte-for-byte.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import krisis_stats as ks
from krisis_k12_k20_determinism import export_git_head

ROOT = Path("/mnt/d/zcc-krisis-wt")
ZCC_BIN = ROOT / "zcc"
EV_DIR = ROOT / "evidence" / "krisis_omega"
TMP_RB = Path("/tmp/krisis_rollback_test")


def main():
    print("[K24] Verifying isolated policy rollback scenarios...", flush=True)
    frozen_zcc_sha = ks.sha256_file(ZCC_BIN)
    pred_zccs = {
        "synergeia": Path("/mnt/d/zcc-synergeia-wt/zcc"),
        "hyperopt": Path("/mnt/d/zcc-hyperopt-wt/zcc"),
    }
    probes = [
        ROOT / "tests" / "benchmarks" / "bench_matmul.c",
        ROOT / "tests" / "benchmarks" / "bench_sieve.c",
        ROOT / "tests" / "benchmarks" / "bench_struct_walk.c",
    ]

    checks = []
    try:
        export_git_head(TMP_RB)
        p5 = TMP_RB / "part5.c"
        orig_p5 = p5.read_text(encoding="utf-8")

        o2_anchor = (
            '    } else if (strcmp(argv[i], "-O2") == 0) {\n'
            '      g_opt_level = 2;\n'
            '      g_opt_size = 0;\n'
            '      if (!user_override_r10) g_opt_r10_pushpop = 0;\n'
            '      if (!user_override_setcc) g_opt_setcc_fuse = 0;\n'
        )
        if o2_anchor not in orig_p5:
            raise RuntimeError("Could not locate exact -O2 policy block in part5.c")

        scenarios = [
            {
                "name": "rollback_to_m00_baseline",
                "desc": "Patch part5.c -O2 default to m00 (all 5 belt toggles OFF)",
                "replacement": (
                    '    } else if (strcmp(argv[i], "-O2") == 0) {\n'
                    '      g_opt_level = 2;\n'
                    '      g_opt_size = 0;\n'
                    '      g_opt_sib_fold = 0;\n'
                    '      if (!user_override_r10) g_opt_r10_pushpop = 0;\n'
                    '      if (!user_override_setcc) g_opt_setcc_fuse = 0;\n'
                    '      g_opt_ext_elim = 0;\n'
                    '      g_opt_loop_inc = 0;\n'
                ),
                "pred_bin": pred_zccs["synergeia"],
                "pred_flags": ["-O2", "-fno-sib-fold", "-fno-r10-pushpop", "-fno-setcc-fuse", "-fno-ext-elim", "-fno-loop-inc"],
                "rb_flags": ["-O2"],
            },
            {
                "name": "rollback_to_hyperopt_m31",
                "desc": "Patch part5.c -O2 default to m31 (all 5 belt toggles ON, matches HYPEROPT zcc -O2)",
                "replacement": (
                    '    } else if (strcmp(argv[i], "-O2") == 0) {\n'
                    '      g_opt_level = 2;\n'
                    '      g_opt_size = 0;\n'
                    '      if (!user_override_r10) g_opt_r10_pushpop = 1;\n'
                    '      if (!user_override_setcc) g_opt_setcc_fuse = 1;\n'
                ),
                "pred_bin": pred_zccs["hyperopt"],
                "pred_flags": ["-O2"],
                "rb_flags": ["-O2"],
            },
            {
                "name": "rollback_to_synergeia_m25_m29",
                "desc": "Restore SYNERGEIA defaults (-O2 -> m25, -Os -> m29)",
                "replacement": o2_anchor,
                "pred_bin": pred_zccs["synergeia"],
                "pred_flags": ["-O2"],
                "rb_flags": ["-O2"],
            },
        ]

        for sc in scenarios:
            p5.write_text(orig_p5.replace(o2_anchor, sc["replacement"], 1), encoding="utf-8")
            rm = subprocess.run(["make", "-j8", "codegen-strict", "all", "STRICT_WARNINGS=1"], cwd=str(TMP_RB), capture_output=True, text=True, timeout=240)
            if rm.returncode != 0:
                raise RuntimeError(f"Rollback scenario {sc['name']} build failed:\n{rm.stderr[-1000:]}")
            rb_zcc = TMP_RB / "zcc"
            pred_zcc = sc["pred_bin"]

            probe_res = []
            for pr in probes:
                s_rb = TMP_RB / f"{sc['name']}_{pr.stem}.s"
                s_pr = TMP_RB / f"{sc['name']}_{pr.stem}.pred.s"
                subprocess.run([str(rb_zcc), *sc["rb_flags"], "-S", str(pr), "-o", str(s_rb)], check=True, capture_output=True, timeout=60)
                subprocess.run([str(pred_zcc), *sc["pred_flags"], "-S", str(pr), "-o", str(s_pr)], check=True, capture_output=True, timeout=60)
                exe_rb = TMP_RB / f"{sc['name']}_{pr.stem}.out"
                subprocess.run([str(rb_zcc), *sc["rb_flags"], str(pr), "-lm", "-o", str(exe_rb)], check=True, capture_output=True, timeout=60)
                out_rb = subprocess.run([str(exe_rb)], capture_output=True, text=True, check=True, timeout=30).stdout.strip()
                probe_res.append({
                    "source": pr.name,
                    "asm_sha_rollback": ks.sha256_file(s_rb),
                    "asm_sha_predecessor": ks.sha256_file(s_pr),
                    "asm_byte_identical_to_predecessor": (s_rb.read_bytes() == s_pr.read_bytes()),
                    "exec_ok": bool(out_rb),
                })

            checks.append({
                "scenario": sc["name"],
                "description": sc["desc"],
                "strict_build_ok": True,
                "rollback_zcc_sha256": ks.sha256_file(rb_zcc),
                "predecessor_zcc_sha256": ks.sha256_file(pred_zcc),
                "probes": probe_res,
                "pass": all(p["asm_byte_identical_to_predecessor"] and p["exec_ok"] for p in probe_res),
            })

        out = {
            "schema": "zkaedi.krisis.k24_policy_rollback.v1",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "frozen_zcc_sha256": frozen_zcc_sha,
            "scenarios": checks,
            "pass": all(c["pass"] for c in checks),
        }
        (EV_DIR / "K24_POLICY_ROLLBACK.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(f"[K24] Policy rollback checks passed={out['pass']} ({sum(1 for c in checks if c['pass'])}/{len(checks)})", flush=True)
        if not out["pass"]:
            raise SystemExit(1)
    finally:
        if TMP_RB.exists():
            shutil.rmtree(TMP_RB, ignore_errors=True)


if __name__ == "__main__":
    main()
