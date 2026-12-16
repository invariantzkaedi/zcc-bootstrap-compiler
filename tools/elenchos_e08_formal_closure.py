#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS II / ELENCHOS OMEGA — Gates E08 & E15:
Re-executes APODEIXIS Z3 formal verification and strictly enforces exact array and unique-name
cardinality (62 unique UNSAT obligations, 8 unique SAT negative controls with non-empty concrete
witnesses), plus validates K09/K11/K21 formal closure records.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path("/mnt/d/zcc-elenchos-wt")
KRISIS_EV = ROOT / "evidence" / "krisis_omega"
EV_DIR = ROOT / "evidence" / "elenchos_omega"


def verify_z3_cardinality(z3_json: dict) -> dict:
    obs = z3_json.get("obligations", [])
    mcs = z3_json.get("negative_mutation_controls", [])
    ob_names = [o.get("name", "") for o in obs]
    mc_names = [m.get("name", "") for m in mcs]

    ob_unsat = sum(1 for o in obs if o.get("status") == "UNSAT" and o.get("verified_within_scope") is True)
    mc_sat_with_witness = sum(
        1 for m in mcs
        if m.get("status") == "SAT" and isinstance(m.get("counterexample"), dict) and len(m["counterexample"]) > 0
    )
    m3_list = [m for m in mcs if m.get("name") == "M3_setcc_wrong_branch_polarity"]
    m3_ok = bool(m3_list and len(m3_list[0].get("counterexample", {})) >= 2 and m3_list[0].get("unconditional_contradiction") is True)

    ob_sum = z3_json.get("obligations_summary", {})
    mc_sum = z3_json.get("negative_controls_summary", {})

    exact_ok = (
        z3_json.get("verdict") == "PASS"
        and len(obs) == 62
        and len(set(ob_names)) == 62
        and ob_unsat == 62
        and ob_sum.get("total") == 62 and ob_sum.get("UNSAT") == 62 and ob_sum.get("SAT") == 0 and ob_sum.get("UNKNOWN") == 0 and ob_sum.get("TIMEOUT") == 0
        and len(mcs) == 8
        and len(set(mc_names)) == 8
        and mc_sat_with_witness == 8
        and mc_sum.get("total") == 8 and mc_sum.get("SAT") == 8 and mc_sum.get("nonempty_witnesses") == 8
        and m3_ok
    )
    return {
        "obligations_count": len(obs),
        "unique_obligations_count": len(set(ob_names)),
        "obligations_unsat_count": ob_unsat,
        "negative_controls_count": len(mcs),
        "unique_negative_controls_count": len(set(mc_names)),
        "negative_controls_sat_nonempty_witness_count": mc_sat_with_witness,
        "m3_concrete_witness_and_unconditional_flag": m3_ok,
        "pass": exact_ok,
    }


def main():
    print("[E08] Executing APODEIXIS Z3 formal verifier & enforcing exact cardinality...", flush=True)
    subprocess.run(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", str(ROOT / "tools" / "apodeixis_z3_verify.py")], check=True, timeout=180)
    z3_path = EV_DIR / "E08_APODEIXIS_Z3.json"
    z3_json = json.loads(z3_path.read_text(encoding="utf-8"))
    z3_audit = verify_z3_cardinality(z3_json)

    k09_21 = json.loads((KRISIS_EV / "K09_K10_K11_K21_FORMAL_VALIDATION.json").read_text(encoding="utf-8"))
    k09 = k09_21.get("k09_precondition_validation", {})
    k11 = k09_21.get("k11_fingerprint_vs_asm", {})
    k21 = k09_21.get("k21_translation_validation", {})

    k09_ok = bool(k09.get("pass") and len(k09.get("guards", [])) == 6 and all(g.get("source_present") for g in k09.get("guards", [])))
    k11_ok = bool(
        k11.get("pass")
        and len(k11.get("records", [])) >= 20
        and all(r.get("byte_identical_s_report_on_off") and r.get("byte_identical_o_report_on_off") and r.get("functions_reported_applied_but_zero_asm_diff") == 0 for r in k11.get("records", []))
    )
    k21_ok = bool(
        k21.get("pass")
        and len(k21.get("unmapped_rules", ["x"])) == 0
        and len(k21.get("concrete_trace_validations", [])) >= 20
        and all(c.get("z3_unsat_verified") for c in k21.get("concrete_trace_validations", []))
    )

    out = {
        "schema": "zkaedi.elenchos.e08_formal_cardinality_closure.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "z3_cardinality_audit": z3_audit,
        "k09_preconditions_ok": k09_ok,
        "k11_fingerprint_parity_ok": k11_ok,
        "k21_translation_validation_ok": k21_ok,
        "pass": bool(z3_audit["pass"] and k09_ok and k11_ok and k21_ok),
    }
    (EV_DIR / "E08_FORMAL_CARDINALITY_CLOSURE.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"[E08] Z3 62+8 cardinality={z3_audit['pass']} | K09={k09_ok} | K11={k11_ok} | K21={k21_ok} | PASS={out['pass']}", flush=True)
    if not out["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
