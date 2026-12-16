#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI ELENCHOS III / SYNOCHE OMEGA — Gate C15:
Independent Cleanroom Reproduction:
  1. Exports tracked HEAD + working tools/ & evidence/ (excluding SYNOCHE_FINAL_VERIFICATION.json and C15)
     into an isolated /tmp/synoche_cleanroom directory.
  2. Builds zcc from scratch with STRICT_WARNINGS=1 (0 warnings) and verifies exact SHA-256 == FROZEN_ZCC_SHA256.
  3. Executes 3-stage self-hosting convergence (zcc -> zcc2 -> zcc3, byte-identical .s and .o).
  4. Runs synoche_independent_verifier.py (--no-cleanroom) inside cleanroom with PYTHONHASHSEED=1 and 98765,
     verifying all 18 executed gates PASS, exit_code=3 / verdict=PARTIAL_UNQUALIFIED, and identical canonical digest.
  5. Verifies --no-cleanroom --write refuses to emit SYNOCHE_FINAL_VERIFICATION.json (exit 3).
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path("/mnt/d/zcc-synoche-wt")
EV_SY = ROOT / "evidence" / "synoche_omega"

sys.path.insert(0, str(ROOT / "tools"))
import elenchos_stats as es  # noqa: E402
import synoche_independent_verifier as siv  # noqa: E402


def norm_elf_sha(bin_path: Path, tmp_dir: Path) -> str:
    stripped = tmp_dir / f"{bin_path.name}.stripped"
    shutil.copy2(bin_path, stripped)
    subprocess.run(["objcopy", "--strip-debug", "--remove-section=.note.gnu.build-id", str(stripped)], check=True, capture_output=True, timeout=30)
    return es.sha256_file(stripped)


def main() -> int:
    print("[SYNOCHE C15] Starting independent /tmp/synoche_cleanroom reproduction...", flush=True)
    clean_dir = Path("/tmp/synoche_cleanroom")
    if clean_dir.exists():
        shutil.rmtree(clean_dir)
    clean_dir.mkdir(parents=True, exist_ok=True)

    try:
        # 1. Clean export via git archive HEAD + copy current tools & pre-cleanroom evidence
        r_arch = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(ROOT), "archive", "HEAD"], capture_output=True, check=True, timeout=60)
        tar_p = clean_dir.parent / "synoche_cleanroom_head.tar"
        tar_p.write_bytes(r_arch.stdout)
        try:
            subprocess.run(["tar", "-xf", str(tar_p), "-C", str(clean_dir)], check=True, capture_output=True, timeout=60)
        finally:
            if tar_p.is_file():
                tar_p.unlink()

        for rel_dir in ("tools", "evidence/krisis_omega", "evidence/elenchos_omega", "evidence/synoche_omega"):
            sp = ROOT / rel_dir
            dp = clean_dir / rel_dir
            if dp.exists():
                shutil.rmtree(dp)
            shutil.copytree(sp, dp)
        for omit_fn in ("C15_CLEANROOM_REPRODUCTION.json", "SYNOCHE_FINAL_VERIFICATION.json"):
            op = clean_dir / "evidence" / "synoche_omega" / omit_fn
            if op.exists():
                op.unlink()

        # 2. Strict build from source (zcc) with zero warnings
        print("[SYNOCHE C15] Building zcc from scratch (STRICT_WARNINGS=1)...", flush=True)
        mk = subprocess.run(
            ["make", "STRICT_WARNINGS=1", "zcc"],
            cwd=str(clean_dir), capture_output=True, text=True, timeout=300,
        )
        if mk.returncode != 0:
            raise RuntimeError(f"Cleanroom build failed:\n{mk.stderr[-1500:]}")
        warning_lines = [ln for ln in (mk.stdout + "\n" + mk.stderr).splitlines() if "warning:" in ln.lower()]
        strict_warnings = len(warning_lines)
        clean_zcc = clean_dir / "zcc"
        clean_zcc_sha = es.sha256_file(clean_zcc)
        clean_norm_sha = norm_elf_sha(clean_zcc, clean_dir)
        if clean_zcc_sha != siv.IMMUTABLE_FROZEN_ZCC_SHA256:
            raise RuntimeError(f"Cleanroom zcc SHA {clean_zcc_sha} != {siv.IMMUTABLE_FROZEN_ZCC_SHA256}")
        print(f"[SYNOCHE C15] Cleanroom build SHA={clean_zcc_sha[:16]}... warnings={strict_warnings}", flush=True)

        # 3. 3-stage self-hosting convergence (zcc -> zcc2 -> zcc3)
        print("[SYNOCHE C15] Running 3-stage selfhost convergence in cleanroom...", flush=True)
        subprocess.run(["make", "zcc.c"], cwd=str(clean_dir), capture_output=True, check=True, timeout=120)
        subprocess.run(["./zcc", "-O2", "zcc.c", "-o", "zcc2"], cwd=str(clean_dir), capture_output=True, check=True, timeout=240)
        subprocess.run(["./zcc", "-O2", "-S", "zcc.c", "-o", "zcc2.s"], cwd=str(clean_dir), capture_output=True, check=True, timeout=240)
        subprocess.run(["./zcc2", "-O2", "-S", "zcc.c", "-o", "zcc3.s"], cwd=str(clean_dir), capture_output=True, check=True, timeout=240)
        subprocess.run(["./zcc", "-O2", "-c", "zcc.c", "-o", "zcc2.o"], cwd=str(clean_dir), capture_output=True, check=True, timeout=240)
        subprocess.run(["./zcc2", "-O2", "-c", "zcc.c", "-o", "zcc3.o"], cwd=str(clean_dir), capture_output=True, check=True, timeout=240)
        s2 = es.sha256_file(clean_dir / "zcc2.s")
        s3 = es.sha256_file(clean_dir / "zcc3.s")
        o2 = es.sha256_file(clean_dir / "zcc2.o")
        o3 = es.sha256_file(clean_dir / "zcc3.o")
        s_ident = (s2 == s3)
        o_ident = (o2 == o3)
        print(f"[SYNOCHE C15] Stage2==Stage3 .s={s_ident} ({s2[:16]}...) .o={o_ident} ({o2[:16]}...)", flush=True)

        # 4. Run live uncached cleanroom verifier under PYTHONHASHSEED=1 and PYTHONHASHSEED=98765
        base_cmd = [
            "/home/ZKAEDI/.venv/bin/python", "-O", "-B",
            str(clean_dir / "tools" / "synoche_independent_verifier.py"),
            "--evidence-dir", str(clean_dir / "evidence" / "synoche_omega"),
            "--elenchos-ev-dir", str(clean_dir / "evidence" / "elenchos_omega"),
            "--krisis-ev-dir", str(clean_dir / "evidence" / "krisis_omega"),
            "--root-dir", str(clean_dir),
            "--zcc-bin", str(clean_zcc),
            "--no-cleanroom", "--json-stdout",
        ]
        print("[SYNOCHE C15] Running live cleanroom verifier (PYTHONHASHSEED=1)...", flush=True)
        r1 = subprocess.run(base_cmd, env={**os.environ, "PYTHONHASHSEED": "1"}, capture_output=True, text=True, timeout=600)
        print(f"[SYNOCHE C15] Seed=1 rc={r1.returncode}. Running (PYTHONHASHSEED=98765)...", flush=True)
        if r1.returncode != 3:
            raise RuntimeError(f"Cleanroom Seed=1 unexpected rc={r1.returncode}: out={r1.stdout} err={r1.stderr}")
        r2 = subprocess.run(base_cmd, env={**os.environ, "PYTHONHASHSEED": "98765"}, capture_output=True, text=True, timeout=600)
        print(f"[SYNOCHE C15] Seed=98765 rc={r2.returncode}. Testing --no-cleanroom --write refusal...", flush=True)
        if r2.returncode != 3:
            raise RuntimeError(f"Cleanroom Seed=98765 unexpected rc={r2.returncode}: out={r2.stdout} err={r2.stderr}")

        d1 = json.loads(r1.stdout)
        d2 = json.loads(r2.stdout)
        dig1 = siv.canonical_digest(d1)
        dig2 = siv.canonical_digest(d2)

        gates1 = d1.get("gates_C01_C20", {})
        non_clean_gates = [f"C{i:02d}" for i in range(1, 20) if i != 15]
        all_18_pass = all(gates1.get(k, {}).get("status") == "PASS" for k in non_clean_gates)
        skip_ok = (gates1.get("C15", {}).get("status") == "SKIPPED_PARTIAL_RUN" and gates1.get("C20", {}).get("status") == "SKIPPED_PARTIAL_RUN")

        # 5. Test --no-cleanroom --write refuses to write
        r_wr = subprocess.run(
            base_cmd[:-1] + ["--write"],
            env={**os.environ, "PYTHONHASHSEED": "1"}, capture_output=True, text=True, timeout=600,
        )
        refused_fv = not (clean_dir / "evidence" / "synoche_omega" / "SYNOCHE_FINAL_VERIFICATION.json").exists()
        partial_write_refused = (r_wr.returncode == 3 and "REFUSED_PARTIAL_WRITE" in r_wr.stdout and refused_fv)

        overall_pass = bool(
            strict_warnings == 0
            and clean_zcc_sha == siv.IMMUTABLE_FROZEN_ZCC_SHA256
            and s_ident
            and o_ident
            and r1.returncode == 3
            and r2.returncode == 3
            and d1.get("verdict") == "PARTIAL_UNQUALIFIED"
            and d2.get("verdict") == "PARTIAL_UNQUALIFIED"
            and dig1 == dig2
            and all_18_pass
            and skip_ok
            and partial_write_refused
        )
        out = {
            "schema": "zkaedi.synoche.c15_cleanroom_reproduction.v1",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "cleanroom_dir": str(clean_dir),
            "cleanroom_strict_warnings": strict_warnings,
            "cleanroom_zcc_sha256": clean_zcc_sha,
            "cleanroom_normalized_zcc_sha256": clean_norm_sha,
            "stage2_3_s_sha": s2,
            "stage2_3_s_identical": s_ident,
            "stage2_3_o_sha": o2,
            "stage2_3_o_or_elf_identical": o_ident,
            "partial_exit_code": r1.returncode,
            "partial_verdict": d1.get("verdict"),
            "cleanroom_gates_passed_count": d1.get("gates_passed_count"),
            "all_18_cleanroom_gates_pass": all_18_pass and skip_ok,
            "seed1_canonical_sha256": dig1,
            "seed98765_canonical_sha256": dig2,
            "cross_seed_canonical_identical": (dig1 == dig2),
            "partial_write_refused": partial_write_refused,
            "max_recalculated_median_discrepancy_ms": d1.get("max_recalculated_median_discrepancy_ms"),
            "pass": overall_pass,
        }
        (EV_SY / "C15_CLEANROOM_REPRODUCTION.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(f"[SYNOCHE C15] Done: pass={overall_pass} | 18_gates={all_18_pass} | cross_seed={dig1==dig2} | write_refused={partial_write_refused}", flush=True)
        return 0 if overall_pass else 1
    finally:
        if clean_dir.exists():
            shutil.rmtree(clean_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
