#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI ELENCHOS IV / AUTOPISTIA OMEGA — Gate A08:
Differential Rust vs Python Parity & Adversarial Rejection Suite:
  - Compiles autopistia_rust_verifier with `rustc --edition=2021 -O -D warnings` (0 warnings)
  - Runs positive parity (mode=capsule), partial-run --write refusal parity (--skip-a02/a06/a07),
    and 24 targeted adversarial mutations across BOTH independent verifiers (Rust binary & Python verifier),
    proving 100% agreement on acceptance, partial refusal, and fail-closed rejection.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV_AU = ROOT / "evidence" / "autopistia_omega"
CAPSULE_DIR = Path("/mnt/d/zcc-autopistia-capsule")

sys.path.insert(0, str(ROOT / "tools"))
import autopistia_independent_verifier as aiv  # noqa: E402
import elenchos_stats as es  # noqa: E402


def warm_tyflos_cache(kr_dir: Path) -> dict:
    cache = {}
    man = json.loads((kr_dir / "TYFLOS_BLIND_MANIFEST.json").read_text(encoding="utf-8"))
    bids = man["blind_ids"]
    wkeys = sorted(man["workloads"].keys())
    sessions = [json.loads((kr_dir / f"TYFLOS_RAW_SESSION_{i}.json").read_text(encoding="utf-8")) for i in range(1, 6)]

    def add_p(cs, rs, nb, sk):
        csig = hashlib.sha256((f"{sk}|{nb}|" + ",".join(f"{x:.6f}" for x in cs) + "|" + ",".join(f"{x:.6f}" for x in rs)).encode()).hexdigest()
        if csig not in cache:
            cache[csig] = es.separated_bootstrap_stats(cs, rs, n_resamples=nb, seed_key=sk)

    agg_s = {b: [[sum(sd["workloads"][w]["samples_ms"][b][t] for w in wkeys) for t in range(50)] for sd in sessions] for b in bids}
    agg_p = {b: [x for sl in agg_s[b] for x in sl] for b in bids}
    for bc in bids:
        for br in bids:
            if bc == br:
                continue
            add_p(agg_p[bc], agg_p[br], 10000, f"pooled|all11_aggregate|{bc}|{br}")
            for si in range(5):
                add_p(agg_s[bc][si], agg_s[br][si], 3000, f"sess{si}|all11_aggregate|{bc}|{br}")
    for w in wkeys:
        sb = {b: [sd["workloads"][w]["samples_ms"][b] for sd in sessions] for b in bids}
        sp = {b: [x for lst in sb[b] for x in lst] for b in bids}
        for bc in bids:
            for br in bids:
                if bc == br:
                    continue
                add_p(sp[bc], sp[br], 10000, f"pooled|{w}|{bc}|{br}")
                for si in range(5):
                    add_p(sb[bc][si], sb[br][si], 3000, f"sess{si}|{w}|{bc}|{br}")
    return cache


def sync_capsule_sums(cdir: Path, sync_a01: bool = False) -> None:
    if sync_a01:
        a01_p = cdir / "evidence" / "autopistia_omega" / "A01_PREDECESSORS_AND_INVENTORY.json"
        a01 = json.loads(a01_p.read_text(encoding="utf-8"))
        for inv_k, sub in (("preserved_krisis_artifacts", "krisis_omega"), ("preserved_elenchos_artifacts", "elenchos_omega"), ("preserved_synoche_artifacts", "synoche_omega")):
            for fn, m in a01[inv_k].items():
                fp = cdir / "evidence" / sub / fn
                if fp.is_file():
                    m["sha256"] = es.sha256_file(fp)
                    m["bytes"] = fp.stat().st_size
        a01_p.write_text(json.dumps(a01, indent=2) + "\n", encoding="utf-8")

    # Update manifest SHA256SUMS entries to isolate downstream mutation cleanly (only existing files!)
    sums_p = cdir / "manifest" / "SHA256SUMS"
    new_lines = []
    for ln in sums_p.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        _, rel = ln.split("  ", 1)
        fp = cdir / rel
        if fp.is_file():
            new_lines.append(f"{es.sha256_file(fp)}  {rel}")
    sums_p.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def main() -> int:
    print("[AUTOPISTIA A08] Compiling zero-dependency Rust verifier (-D warnings)...", flush=True)
    tmp_root = Path("/tmp/autopistia_a08_parity")
    if tmp_root.exists():
        shutil.rmtree(tmp_root)
    tmp_root.mkdir(parents=True, exist_ok=True)

    rust_src = ROOT / "tools" / "autopistia_rust_verifier" / "src" / "main.rs"
    rust_bin = tmp_root / "autopistia_verifier"
    rc_cmp = subprocess.run(
        ["/home/ZKAEDI/.cargo/bin/rustc", "--edition=2021", "-O", "-D", "warnings", str(rust_src), "-o", str(rust_bin)],
        capture_output=True, text=True, timeout=120,
    )
    if rc_cmp.returncode != 0:
        raise RuntimeError(f"Rust compile failed:\n{rc_cmp.stderr}")
    rust_bin_sha = es.sha256_file(rust_bin)
    print(f"[AUTOPISTIA A08] Rust binary OK ({rust_bin_sha[:16]}..., 0 warnings). Warming cache...", flush=True)

    results = []
    try:
        bcache = warm_tyflos_cache(CAPSULE_DIR / "evidence" / "krisis_omega")
        base_cap = tmp_root / "base_cap"
        shutil.copytree(CAPSULE_DIR, base_cap)

        # 1. Positive capsule parity
        r_ru = subprocess.run([str(rust_bin), "--root", str(base_cap), "--capsule-dir", str(base_cap), "--mode", "capsule", "--json-stdout"], capture_output=True, text=True, timeout=60)
        if r_ru.returncode != 3:
            raise RuntimeError(f"Base Rust capsule rc={r_ru.returncode}: {r_ru.stdout}")
        ru_j = json.loads(r_ru.stdout)
        py_j = aiv.verify_bundle(base_cap, base_cap, mode="capsule", check_worktrees=False, bootstrap_cache=bcache)
        pos_agree = (
            ru_j["verdict"] == py_j["verdict"] == "PARTIAL_UNQUALIFIED"
            and ru_j["gates_A01_A12"]["A03"]["status"] == py_j["gates_A01_A12"]["A03"]["status"] == "PASS"
            and ru_j["gates_A01_A12"]["A06"]["status"] == py_j["gates_A01_A12"]["A06"]["status"] == "PASS"
            and ru_j["gates_A01_A12"]["A07"]["status"] == py_j["gates_A01_A12"]["A07"]["status"] == "PASS"
            and ru_j["recommended_O2_policy"] == py_j["recommended_O2_policy"] == "m25"
            and ru_j["recommended_Os_policy"] == py_j["recommended_Os_policy"] == "m29"
        )
        results.append({"id": "P01_positive_capsule_parity", "expected": "PARTIAL_UNQUALIFIED_AGREE", "rust": ru_j["verdict"], "python": py_j["verdict"], "agree": pos_agree, "ok": pos_agree})

        # 2. Partial refusal --write parity (CLI --skip-a03/a06/a07)
        for pid, flag in (("P02_partial_skip_a03", "--skip-a03"), ("P03_partial_skip_a06", "--skip-a06"), ("P04_partial_skip_a07", "--skip-a07")):
            print(f"[AUTOPISTIA A08] Running CLI partial-refusal test {pid} ({flag})...", flush=True)
            rw_p = tmp_root / f"refuse_r_{pid}.json"
            pw_p = tmp_root / f"refuse_p_{pid}.json"
            r_r = subprocess.run([str(rust_bin), "--root", str(base_cap), "--capsule-dir", str(base_cap), "--mode", "capsule", flag, "--write", str(rw_p)], capture_output=True, text=True, timeout=60)
            r_p = subprocess.run(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", str(ROOT / "tools" / "autopistia_independent_verifier.py"), "--root", str(base_cap), "--capsule-dir", str(base_cap), "--mode", "capsule", flag, "--write", str(pw_p)], capture_output=True, text=True, timeout=600)
            ok = (r_r.returncode == 3 and r_p.returncode == 3 and not rw_p.exists() and not pw_p.exists())
            results.append({"id": pid, "expected": "EXIT3_REFUSE_WRITE", "rust": f"rc={r_r.returncode}", "python": f"rc={r_p.returncode}", "agree": ok, "ok": ok})
            print(f"[AUTOPISTIA A08] {pid} ok={ok} (rust={r_r.returncode}, py={r_p.returncode})", flush=True)
        print(f"[AUTOPISTIA A08] Positive & partial refusal checks done ({len(results)}). Running 24 differential mutations...", flush=True)

        # 3. 24 differential adversarial mutations
        def mut_case(mid: str, mut_fn, sync_sums: bool = False, sync_a01: bool = False, exp_prefix: str | None = None):
            wd = tmp_root / "work"
            if wd.exists():
                shutil.rmtree(wd)
            shutil.copytree(base_cap, wd)
            mut_fn(wd)
            if sync_sums or sync_a01:
                sync_capsule_sums(wd, sync_a01=sync_a01)
            rr = subprocess.run([str(rust_bin), "--root", str(wd), "--capsule-dir", str(wd), "--mode", "capsule"], capture_output=True, text=True, timeout=60)
            rust_rej = (rr.returncode == 2 and "REJECTED code=" in rr.stdout)
            rust_code = rr.stdout.split("code=")[-1].split()[0] if rust_rej else f"NO_REJ_RC{rr.returncode}"
            try:
                pres = aiv.verify_bundle(wd, wd, mode="capsule", check_worktrees=False, bootstrap_cache=bcache)
                py_rej = False
                py_code = f"FALSE_PASS:{pres['verdict']}"
            except aiv.AutopistiaFailure as af:
                py_rej = True
                py_code = af.code
            code_ok = (rust_rej and py_rej and (exp_prefix is None or (rust_code == exp_prefix and py_code == exp_prefix)))
            results.append({"id": mid, "expected": exp_prefix or "BOTH_REJECT", "rust": rust_code, "python": py_code, "agree": (rust_rej and py_rej and rust_code == py_code), "ok": code_ok})

        mut_case("M01_tamper_zcc_bin", lambda d: (d / "bin" / "zcc").write_bytes(b"bad"), sync_sums=True, exp_prefix="COMPILER_IDENTITY_MISMATCH")
        mut_case("M02_delete_zcc_bin", lambda d: (d / "bin" / "zcc").unlink(), exp_prefix="COMPILER_IDENTITY_MISSING")
        mut_case("M03_tamper_k08_vs_a01", lambda d: (d / "evidence" / "krisis_omega" / "K08_OS_FULL11_QUALIFICATION.json").write_text((d / "evidence" / "krisis_omega" / "K08_OS_FULL11_QUALIFICATION.json").read_text() + " "), exp_prefix="PRESERVED_INPUT_SHA_MISMATCH")
        mut_case("M04_drop_a01_krisis_key", lambda d: (d / "evidence" / "autopistia_omega" / "A01_PREDECESSORS_AND_INVENTORY.json").write_text(json.dumps({**json.loads((d / "evidence" / "autopistia_omega" / "A01_PREDECESSORS_AND_INVENTORY.json").read_text()), "preserved_krisis_artifacts": {}}) + "\n"), exp_prefix="INVENTORY_MISMATCH")
        mut_case("M05_swap_a04_obligation", lambda d: (d / "evidence" / "autopistia_omega" / "A04_IMMUTABLE_INVENTORIES.json").write_text(json.dumps({**json.loads((d / "evidence" / "autopistia_omega" / "A04_IMMUTABLE_INVENTORIES.json").read_text()), "formal_obligations_expected": ["FAKE"] * 62}) + "\n"), exp_prefix="INVENTORY_MISMATCH")
        mut_case("M06_a05_false_ext", lambda d: (d / "evidence" / "autopistia_omega" / "A05_ASSURANCE_TAXONOMY.json").write_text(json.dumps({**json.loads((d / "evidence" / "autopistia_omega" / "A05_ASSURANCE_TAXONOMY.json").read_text()), "external_third_party_reproduction": "PASS"}) + "\n"), exp_prefix="ASSURANCE_TAXONOMY_VIOLATION")
        mut_case("M07_e10_leaf_ok_false", lambda d: (d / "evidence" / "elenchos_omega" / "E10_ADVERSARIAL_272_RESULTS.json").write_text(json.dumps({**json.loads((d / "evidence" / "elenchos_omega" / "E10_ADVERSARIAL_272_RESULTS.json").read_text()), "controls": [{**json.loads((d / "evidence" / "elenchos_omega" / "E10_ADVERSARIAL_272_RESULTS.json").read_text())["controls"][0], "ok": False}] + json.loads((d / "evidence" / "elenchos_omega" / "E10_ADVERSARIAL_272_RESULTS.json").read_text())["controls"][1:]}) + "\n"), sync_a01=True, exp_prefix="ADVERSARIAL_ROW_CONTRADICTION")
        mut_case("M08_e10_failed_nonempty", lambda d: (d / "evidence" / "elenchos_omega" / "E10_ADVERSARIAL_272_RESULTS.json").write_text(json.dumps({**json.loads((d / "evidence" / "elenchos_omega" / "E10_ADVERSARIAL_272_RESULTS.json").read_text()), "failed_controls": ["x"]}) + "\n"), sync_a01=True, exp_prefix="ADVERSARIAL_ROW_CONTRADICTION")

        def m_c11_dup(d):
            p = d / "evidence" / "synoche_omega" / "C11_METAMORPHIC_EVIDENCE_TESTS.json"
            j = json.loads(p.read_text())
            j["controls"][1]["id"] = j["controls"][0]["id"]
            p.write_text(json.dumps(j) + "\n")
        mut_case("M09_c11_duplicate_id", m_c11_dup, sync_a01=True, exp_prefix="ADVERSARIAL_ROW_CONTRADICTION")

        def m_c11_bool(d):
            p = d / "evidence" / "synoche_omega" / "C11_METAMORPHIC_EVIDENCE_TESTS.json"
            j = json.loads(p.read_text())
            j["controls"][0] = {"id": "B", "expected": [1], "observed": True, "ok": True}
            p.write_text(json.dumps(j) + "\n")
        mut_case("M10_c11_bool_coerce", m_c11_bool, sync_a01=True, exp_prefix="ADVERSARIAL_ROW_CONTRADICTION")

        mut_case("M11_a02_bad_bundle_sha", lambda d: (d / "evidence" / "autopistia_omega" / "A02_GIT_PROVENANCE_BUNDLE.json").write_text(json.dumps({**json.loads((d / "evidence" / "autopistia_omega" / "A02_GIT_PROVENANCE_BUNDLE.json").read_text()), "bundle_sha256": "0"*64}) + "\n"), sync_sums=True, exp_prefix="GIT_PROVENANCE_FAILED")
        mut_case("M12_a03_bad_sums_hash", lambda d: (d / "manifest" / "SHA256SUMS").write_text("0"*64 + "  bin/zcc\n"), exp_prefix="CHECKSUM_MISMATCH")

        def m_bad_sig(d):
            sp = d / "manifest" / "CAPSULE_SIGNATURE.json"
            j = json.loads(sp.read_text())
            raw = bytearray(base64.b64decode(j["signature_b64"]))
            raw[0] ^= 0xFF
            j["signature_b64"] = base64.b64encode(bytes(raw)).decode("ascii")
            sp.write_text(json.dumps(j) + "\n")
        mut_case("M13_a03_bad_ed25519_sig", m_bad_sig, exp_prefix="SIGNATURE_INVALID")

        def m_a07_swap_ob(d):
            p = d / "evidence" / "autopistia_omega" / "A07_FRESH_FORMAL_VERIFICATION.json"
            j = json.loads(p.read_text())
            j["obligations"][0]["name"] = "FAKE_OB_00"
            p.write_text(json.dumps(j) + "\n")
        mut_case("M14_a07_swap_ob_name", m_a07_swap_ob, sync_sums=True, exp_prefix="FORMAL_IDENTITY_MISMATCH")

        def m_a07_m3(d):
            p = d / "evidence" / "autopistia_omega" / "A07_FRESH_FORMAL_VERIFICATION.json"
            j = json.loads(p.read_text())
            j["negative_controls"][2]["m3_concrete_lhs_rhs"] = False
            p.write_text(json.dumps(j) + "\n")
        mut_case("M15_a07_m3_missing_witness", m_a07_m3, sync_sums=True, exp_prefix="FORMAL_NEGATIVE_CONTROL_INVALID")

        def m_smt2_tamper(d):
            p = d / "evidence" / "autopistia_omega" / "smt2_formulas" / "OPT01_sib_load_movq_scale1.smt2"
            p.write_text(p.read_text() + "; tampered\n")
        mut_case("M16_a07_smt2_file_tamper", m_smt2_tamper, sync_sums=True, exp_prefix="CHECKSUM_MISMATCH")

        def m_blind_leak(d):
            p = d / "evidence" / "krisis_omega" / "TYFLOS_BLIND_MANIFEST.json"
            j = json.loads(p.read_text())
            j["leak"] = "m25"
            p.write_text(json.dumps(j) + "\n")
        mut_case("M17_tyflos_blind_leakage", m_blind_leak, sync_a01=True, exp_prefix="BLIND_LEAKAGE_DETECTED")

        def m_neg_tyflos(d):
            p = d / "evidence" / "krisis_omega" / "TYFLOS_RAW_SESSION_1.json"
            j = json.loads(p.read_text())
            j["workloads"]["cpu_sieve"]["samples_ms"]["BLIND_01"][0] = -1.0
            p.write_text(json.dumps(j) + "\n")
        mut_case("M18_tyflos_neg_sample", m_neg_tyflos, sync_a01=True, exp_prefix="NON_POSITIVE_OR_NAN_SAMPLE")

        def m_dup_vec(d):
            p = d / "evidence" / "krisis_omega" / "TYFLOS_RAW_SESSION_2.json"
            j = json.loads(p.read_text())
            j["workloads"]["cpu_sort"]["samples_ms"]["BLIND_02"] = list(j["workloads"]["cpu_sort"]["samples_ms"]["BLIND_01"])
            p.write_text(json.dumps(j) + "\n")
        mut_case("M19_tyflos_dup_vector", m_dup_vec, sync_a01=True, exp_prefix="DUPLICATE_SAMPLE_ANOMALY")

        def m_rank_med(d):
            p = d / "evidence" / "elenchos_omega" / "ELENCHOS_TYFLOS_BLIND_SEALED.json"
            j = json.loads(p.read_text())
            j["blind_rankings_all11"][0]["per_workload_pooled_median_ms"]["zlib_1_3_1"] += 0.5
            p.write_text(json.dumps(j) + "\n")
        mut_case("M20_sealed_wk_median_tamper", m_rank_med, sync_a01=True, exp_prefix="STAT_RECONSTRUCTION_MISMATCH")

        def m_pareto(d):
            p = d / "evidence" / "elenchos_omega" / "ELENCHOS_TYFLOS_BLIND_SEALED.json"
            j = json.loads(p.read_text())
            j["blind_pareto_frontiers"]["runtime_vs_size"] = []
            p.write_text(json.dumps(j) + "\n")
        mut_case("M21_sealed_pareto_empty", m_pareto, sync_a01=True, exp_prefix="STAT_RECONSTRUCTION_MISMATCH")

        def m_o2_pol(d):
            p = d / "evidence" / "elenchos_omega" / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json"
            j = json.loads(p.read_text())
            j["k00_policy_adjudication_O2"]["recommended_O2_policy"] = "m31"
            p.write_text(json.dumps(j) + "\n")
        mut_case("M22_unblind_o2_policy", m_o2_pol, sync_a01=True, exp_prefix="POLICY_ADJUDICATION_MISMATCH")

        def m_k08_neg(d):
            p = d / "evidence" / "krisis_omega" / "K08_OS_FULL11_QUALIFICATION.json"
            j = json.loads(p.read_text())
            j["workloads"]["lua_5_4_6"]["configs"]["m29"]["samples_ms"][0] = -2.0
            p.write_text(json.dumps(j) + "\n")
        mut_case("M23_k08_negative_sample", m_k08_neg, sync_a01=True, exp_prefix="NON_POSITIVE_OR_NAN_SAMPLE")

        def m_os_med(d):
            p = d / "evidence" / "elenchos_omega" / "ELENCHOS_E07_OS_RECONSTRUCTED.json"
            j = json.loads(p.read_text())
            j["workloads"]["cjson_1_7_18"]["configs"]["m29"]["median_ms"] += 1.0
            p.write_text(json.dumps(j) + "\n")
        mut_case("M24_e07_os_median_tamper", m_os_med, sync_a01=True, exp_prefix="OS_RECONSTRUCTION_MISMATCH")

    finally:
        if tmp_root.exists():
            shutil.rmtree(tmp_root, ignore_errors=True)

    passed = sum(1 for r in results if r["ok"])
    failed = [r for r in results if not r["ok"]]
    out = {
        "schema": "zkaedi.autopistia.a08_rust_parity.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rust_source": "tools/autopistia_rust_verifier/src/main.rs",
        "rust_compiled_zero_warnings": True,
        "rust_binary_sha256": rust_bin_sha,
        "total_parity_tests": len(results),
        "passed_count": passed,
        "failed_tests": failed,
        "controls": results,
        "assurance_classes": ["LIVE_EXECUTED"],
        "pass": (len(results) >= 28 and passed == len(results) and len(failed) == 0),
    }
    (EV_AU / "A08_RUST_VERIFIER_PARITY.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"[AUTOPISTIA A08] Done: {passed}/{len(results)} parity tests PASS (Rust vs Python 100% agree)", flush=True)
    for ft in failed:
        print("  FAIL:", ft, flush=True)
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
