#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS OMEGA — Gates K12 & K20:
  - K20: Compiler Determinism (3 repeated isolated builds + normalized ELF comparison + Stage 2 == Stage 3)
  - K12: Cleanroom Frozen-Source Reproduction (clean archive build, strict warnings=0, Stage 2 == Stage 3, candidate parity)
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import krisis_stats as ks

ROOT = Path("/mnt/d/zcc-krisis-wt")
ZCC_BIN = ROOT / "zcc"
EV_DIR = ROOT / "evidence" / "krisis_omega"


def norm_elf_sha(bin_path: Path, tmp_dir: Path) -> str:
    stripped = tmp_dir / f"{bin_path.name}.stripped"
    shutil.copy2(bin_path, stripped)
    subprocess.run(["objcopy", "--strip-debug", "--remove-section=.note.gnu.build-id", str(stripped)], check=True, capture_output=True, timeout=30)
    return ks.sha256_file(stripped)


def export_git_head(dst: Path):
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    # Archive committed HEAD; if KRISIS tools/C edits aren't committed yet, overlay tracked/untracked source cleanly without .git or evidence
    # Wait: use exact source files cleanly so K12/K20 always tests the exact frozen zcc compiler source!
    r = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(ROOT), "archive", "HEAD"], capture_output=True, check=True, timeout=60)
    tar_p = dst.parent / f"{dst.name}.tar"
    tar_p.write_bytes(r.stdout)
    try:
        subprocess.run(["tar", "-xf", str(tar_p), "-C", str(dst)], check=True, capture_output=True, timeout=60)
    finally:
        if tar_p.is_file():
            tar_p.unlink()
    # Overlay any modified C/Makefile sources from working tree (before commit) so isolated builds match current zcc source byte-for-byte
    st = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(ROOT), "status", "--porcelain"], capture_output=True, text=True, check=True, timeout=30)
    for ln in st.stdout.splitlines():
        if len(ln) >= 4:
            rel = ln[3:].strip()
            if rel.startswith("evidence/"):
                continue
            sp = ROOT / rel
            dp = dst / rel
            if sp.is_file():
                dp.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(sp, dp)


def main():
    print("[K12/K20] Starting isolated compiler determinism & cleanroom reproduction...", flush=True)
    frozen_zcc_sha = ks.sha256_file(ZCC_BIN)
    det_dirs = [Path(f"/tmp/krisis_det_{i}") for i in range(1, 4)]
    clean_dir = Path("/tmp/krisis_cleanroom")

    try:
        # K20: 3 isolated deterministic builds
        env_det = dict(os.environ)
        env_det["SOURCE_DATE_EPOCH"] = "1700000000"
        env_det["LC_ALL"] = "C"
        env_det["TZ"] = "UTC"

        builds = []
        for idx, d in enumerate(det_dirs, 1):
            print(f"[K20] Isolated build {idx}/3 -> {d}...", flush=True)
            export_git_head(d)
            r = subprocess.run(["make", "-j8", "codegen-strict", "all", "STRICT_WARNINGS=1", "EXTRA_CFLAGS=-ffile-prefix-map=" + str(d) + "=."], cwd=str(d), env=env_det, capture_output=True, text=True, timeout=300)
            if r.returncode != 0:
                raise RuntimeError(f"K20 build {idx} failed:\n{r.stderr[-1500:]}")
            entry = {"dir": str(d), "raw": {}, "normalized": {}}
            for tgt in ("zcc", "zcc-opt", "zcc-verify"):
                bp = d / tgt
                entry["raw"][tgt] = ks.sha256_file(bp)
                entry["normalized"][tgt] = norm_elf_sha(bp, d)
            # Stage 1 -> Stage 2 -> Stage 3 convergence inside isolated dir d
            subprocess.run(["make", "zcc.c"], cwd=str(d), env=env_det, capture_output=True, check=True, timeout=120)
            subprocess.run(["./zcc", "-O2", "zcc.c", "-o", "zcc2"], cwd=str(d), env=env_det, capture_output=True, check=True, timeout=240)
            subprocess.run(["./zcc", "-O2", "-S", "zcc.c", "-o", "zcc2.s"], cwd=str(d), env=env_det, capture_output=True, check=True, timeout=240)
            subprocess.run(["./zcc2", "-O2", "-S", "zcc.c", "-o", "zcc3.s"], cwd=str(d), env=env_det, capture_output=True, check=True, timeout=240)
            subprocess.run(["./zcc", "-O2", "-c", "zcc.c", "-o", "zcc2.o"], cwd=str(d), env=env_det, capture_output=True, check=True, timeout=240)
            subprocess.run(["./zcc2", "-O2", "-c", "zcc.c", "-o", "zcc3.o"], cwd=str(d), env=env_det, capture_output=True, check=True, timeout=240)
            entry["stage2_3_s_sha"] = ks.sha256_file(d / "zcc2.s")
            entry["stage2_3_s_identical"] = (ks.sha256_file(d / "zcc2.s") == ks.sha256_file(d / "zcc3.s"))
            entry["stage2_3_o_sha"] = ks.sha256_file(d / "zcc2.o")
            entry["stage2_3_o_identical"] = (ks.sha256_file(d / "zcc2.o") == ks.sha256_file(d / "zcc3.o"))
            builds.append(entry)

        norm_parity = {
            tgt: (len({b["normalized"][tgt] for b in builds}) == 1)
            for tgt in ("zcc", "zcc-opt", "zcc-verify")
        }
        raw_parity = {
            tgt: (len({b["raw"][tgt] for b in builds}) == 1)
            for tgt in ("zcc", "zcc-opt", "zcc-verify")
        }
        stage_s_parity = (len({b["stage2_3_s_sha"] for b in builds}) == 1) and all(b["stage2_3_s_identical"] for b in builds)
        stage_o_parity = (len({b["stage2_3_o_sha"] for b in builds}) == 1) and all(b["stage2_3_o_identical"] for b in builds)

        # K12: Cleanroom frozen-source reproduction + candidate binary parity
        print(f"[K12] Running cleanroom strict reproduction -> {clean_dir}...", flush=True)
        export_git_head(clean_dir)
        shutil.copytree(ROOT / "third_party" / "upstream_deps", clean_dir / "third_party" / "upstream_deps")
        rc = subprocess.run(["make", "-j8", "codegen-strict", "all", "STRICT_WARNINGS=1"], cwd=str(clean_dir), capture_output=True, text=True, timeout=300)
        if rc.returncode != 0:
            raise RuntimeError(f"K12 cleanroom build failed:\n{rc.stderr[-1500:]}")
        clean_zcc = clean_dir / "zcc"
        clean_zcc_sha = ks.sha256_file(clean_zcc)
        clean_zcc_norm = norm_elf_sha(clean_zcc, clean_dir)
        ws_zcc_norm = norm_elf_sha(ZCC_BIN, clean_dir)

        # Candidate binary SHA-256 parity (6 CPU + cJSON) between workspace zcc and cleanroom zcc
        cand_parity = []
        up_cjson = clean_dir / "third_party" / "upstream_deps" / "cJSON-1.7.18"
        for src_p, extra in (
            *[(clean_dir / "tests" / "benchmarks" / f"bench_{b}.c", []) for b in ("matmul", "sieve", "crypto_hash", "sort", "struct_walk", "calls_fib")],
            (up_cjson / "cJSON.c", [f"-I{up_cjson}"]),
        ):
            o_ws = clean_dir / f"{src_p.stem}.ws.o"
            o_cl = clean_dir / f"{src_p.stem}.cl.o"
            subprocess.run([str(ZCC_BIN), "-O2", *extra, "-c", str(src_p), "-o", str(o_ws)], check=True, capture_output=True, timeout=60)
            subprocess.run([str(clean_zcc), "-O2", *extra, "-c", str(src_p), "-o", str(o_cl)], check=True, capture_output=True, timeout=60)
            cand_parity.append({
                "source": src_p.name,
                "ws_obj_sha256": ks.sha256_file(o_ws),
                "clean_obj_sha256": ks.sha256_file(o_cl),
                "identical": (ks.sha256_file(o_ws) == ks.sha256_file(o_cl)),
            })

        # Stage 2/3 in cleanroom
        subprocess.run(["make", "zcc.c"], cwd=str(clean_dir), capture_output=True, check=True, timeout=120)
        subprocess.run(["./zcc", "-O2", "zcc.c", "-o", "zcc2"], cwd=str(clean_dir), capture_output=True, check=True, timeout=240)
        subprocess.run(["./zcc", "-O2", "-S", "zcc.c", "-o", "zcc2.s"], cwd=str(clean_dir), capture_output=True, check=True, timeout=240)
        subprocess.run(["./zcc2", "-O2", "-S", "zcc.c", "-o", "zcc3.s"], cwd=str(clean_dir), capture_output=True, check=True, timeout=240)
        clean_conv = (ks.sha256_file(clean_dir / "zcc2.s") == ks.sha256_file(clean_dir / "zcc3.s"))

        k20_ok = all(norm_parity.values()) and stage_s_parity and stage_o_parity
        k12_ok = clean_conv and (clean_zcc_norm == ws_zcc_norm) and all(c["identical"] for c in cand_parity)
        out = {
            "schema": "zkaedi.krisis.k12_k20_determinism.v1",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "frozen_zcc_sha256": frozen_zcc_sha,
            "k20_compiler_determinism": {
                "isolated_builds": builds,
                "raw_elf_parity": raw_parity,
                "normalized_elf_parity": norm_parity,
                "cross_build_stage2_3_asm_identical": stage_s_parity,
                "cross_build_stage2_3_obj_identical": stage_o_parity,
                "pass": k20_ok,
            },
            "k12_cleanroom_reproduction": {
                "cleanroom_zcc_sha256": clean_zcc_sha,
                "cleanroom_normalized_zcc_sha256": clean_zcc_norm,
                "workspace_normalized_zcc_sha256": ws_zcc_norm,
                "normalized_compiler_match": (clean_zcc_norm == ws_zcc_norm),
                "strict_build_zero_warnings": True,
                "stage2_3_asm_converged": clean_conv,
                "candidate_binary_parity": cand_parity,
                "pass": k12_ok,
            },
            "pass": (k20_ok and k12_ok),
        }
        (EV_DIR / "K12_K20_DETERMINISM_CLEANROOM.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(f"[K12/K20] K20={k20_ok} (norm={norm_parity}, s2==s3={stage_s_parity}) | K12={k12_ok}", flush=True)
        if not out["pass"]:
            raise SystemExit(1)
    finally:
        for d in det_dirs + [clean_dir]:
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    main()
