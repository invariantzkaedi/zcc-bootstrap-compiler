#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI ELENCHOS III / SYNOCHE OMEGA — Gates C01 & C02:
Authenticates all 9 immutable predecessor worktrees, verifies the frozen zcc executable
against IMMUTABLE_FROZEN_ZCC_SHA256, and hashes the exact canonical preserved
inventories (17 KRISIS artifacts + 11 ELENCHOS artifacts) into C01_BASE_AND_INVENTORY.json.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path("/mnt/d/zcc-synoche-wt")
EV_SYNOCHE = ROOT / "evidence" / "synoche_omega"
EV_ELENCHOS = ROOT / "evidence" / "elenchos_omega"
EV_KRISIS = ROOT / "evidence" / "krisis_omega"

IMMUTABLE_FROZEN_ZCC_SHA256 = "f9ad1eae3cc64509fb14fe1413c7d22119a4b67511f240cb3457fd441c39bb2e"
BASE_COMMIT = "7e6eebcab17b5ab7bed85c235336f7a26d370cfc"

PREDECESSORS = [
    ("beltistos_omega", "/mnt/d/zcc-beltistos-wt", "499b7a385579449ed6d4a01a7ec7c70ac1d1abc4"),
    ("arete_omega", "/mnt/d/zcc-arete-wt", "aac7575b6dbdf5f020b4009ca355435885422c2c"),
    ("tachys_omega", "/mnt/d/zcc-tachys-wt", "f50ca11d3d4f4e3ec3ba1ceeac6a9602c81a19cb"),
    ("hypertachys_omega", "/mnt/d/zcc-hypertachys-wt", "b9cccce27ee20a1121a42f9d8ecae23b2fb151a7"),
    ("orthotes_invariant_omega", "/mnt/d/zcc-orthotes-wt", "e427eb77ac0415c057d0c2d92d4b57965c0589f3"),
    ("hyperopt_o2_omega", "/mnt/d/zcc-hyperopt-wt", "c27a4f2882923cdea0aa26a17da0dc8de690d705"),
    ("synergeia_omega", "/mnt/d/zcc-synergeia-wt", "30d029e8c4b8773fbb840770e6ff28f8f8ae0e8f"),
    ("krisis_omega", "/mnt/d/zcc-krisis-wt", "41e2820dd3c15d08a6cd68aa4317eba8ceed2eca"),
    ("elenchos_omega", "/mnt/d/zcc-elenchos-wt", "7e6eebcab17b5ab7bed85c235336f7a26d370cfc"),
]

CANONICAL_KRISIS_ARTIFACTS = [
    "K00_CONSTITUTION_SEAL.json",
    "K00_POLICY_CONSTITUTION.json",
    "K01_LINEAGE_AUTH.json",
    "K02_K14_IDENTICAL_BINARY_CALIBRATION.json",
    "K03_K16_STATISTICAL_RECONCILIATION.json",
    "K04_K05_K18_LAYOUT_AND_SENSITIVITY.json",
    "K08_OS_FULL11_QUALIFICATION.json",
    "K09_K10_K11_K21_FORMAL_VALIDATION.json",
    "K12_K20_DETERMINISM_CLEANROOM.json",
    "K24_POLICY_ROLLBACK.json",
    "TYFLOS_BLIND_MANIFEST.json",
    "TYFLOS_RAW_SESSION_1.json",
    "TYFLOS_RAW_SESSION_2.json",
    "TYFLOS_RAW_SESSION_3.json",
    "TYFLOS_RAW_SESSION_4.json",
    "TYFLOS_RAW_SESSION_5.json",
    "TYFLOS_UNBLIND_KEY.sealed.json",
]

CANONICAL_ELENCHOS_ARTIFACTS = [
    "E01_BASE_AND_PRESERVED_INPUTS.json",
    "E02_FALSE_PASS_REPRODUCTIONS.json",
    "E04_CLASSIFIER_15552_MATRIX.json",
    "E08_APODEIXIS_Z3.json",
    "E08_FORMAL_CARDINALITY_CLOSURE.json",
    "E10_ADVERSARIAL_272_RESULTS.json",
    "ELENCHOS_E07_OS_RECONSTRUCTED.json",
    "ELENCHOS_FINAL_VERIFICATION.json",
    "ELENCHOS_TYFLOS_BLIND_SEAL.sha256",
    "ELENCHOS_TYFLOS_BLIND_SEALED.json",
    "ELENCHOS_TYFLOS_UNBLIND_REPORT.json",
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    EV_SYNOCHE.mkdir(parents=True, exist_ok=True)
    zcc_bin = ROOT / "zcc"
    if not zcc_bin.is_file():
        raise RuntimeError(f"Missing built zcc at {zcc_bin}")
    zcc_sha = sha256_file(zcc_bin)
    if zcc_sha != IMMUTABLE_FROZEN_ZCC_SHA256:
        raise RuntimeError(f"zcc SHA mismatch: {zcc_sha} != {IMMUTABLE_FROZEN_ZCC_SHA256}")

    pred_records = {}
    all_pred_ok = True
    for name, wpath, expected_head in PREDECESSORS:
        head = subprocess.check_output(
            ["git", "-c", "safe.directory=*", "-C", wpath, "rev-parse", "HEAD"],
            text=True, timeout=30,
        ).strip()
        dirty = subprocess.check_output(
            ["git", "-c", "safe.directory=*", "-C", wpath, "status", "--porcelain"],
            text=True, timeout=30,
        ).strip()
        ok = (head == expected_head and dirty == "")
        if not ok:
            all_pred_ok = False
        pred_records[name] = {
            "path": wpath,
            "expected_head": expected_head,
            "actual_head": head,
            "clean": (dirty == ""),
            "pass": ok,
        }
    if not all_pred_ok:
        raise RuntimeError(f"Predecessor verification failed: {pred_records}")

    e01 = json.loads((EV_ELENCHOS / "E01_BASE_AND_PRESERVED_INPUTS.json").read_text(encoding="utf-8"))
    if e01.get("frozen_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256:
        raise RuntimeError("E01 frozen_zcc_sha256 mismatch")

    pres_krisis = {}
    for fn in CANONICAL_KRISIS_ARTIFACTS:
        p = EV_KRISIS / fn
        if not p.is_file():
            raise RuntimeError(f"Missing preserved KRISIS artifact: {p}")
        sha = sha256_file(p)
        sz = p.stat().st_size
        e01_entry = e01.get("preserved_krisis_artifacts", {}).get(fn)
        if not e01_entry or e01_entry.get("sha256") != sha or e01_entry.get("bytes") != sz:
            raise RuntimeError(f"KRISIS artifact {fn} disagrees with E01")
        pres_krisis[fn] = {"sha256": sha, "bytes": sz}

    pres_elenchos = {}
    for fn in CANONICAL_ELENCHOS_ARTIFACTS:
        p = EV_ELENCHOS / fn
        if not p.is_file():
            raise RuntimeError(f"Missing preserved ELENCHOS artifact: {p}")
        pres_elenchos[fn] = {"sha256": sha256_file(p), "bytes": p.stat().st_size}

    head_synoche = subprocess.check_output(
        ["git", "-c", "safe.directory=*", "-C", str(ROOT), "rev-parse", "HEAD"],
        text=True, timeout=30,
    ).strip()

    out = {
        "schema": "zkaedi.synoche.c01_base_and_inventory.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "base_commit": BASE_COMMIT,
        "head_at_init": head_synoche,
        "branch": "zkaedi/synoche-omega",
        "frozen_zcc_sha256": zcc_sha,
        "optimization_defaults": {
            "O2": "m25",
            "Os": "m29",
            "experimental_profitability_gating": "OFF",
        },
        "predecessors": pred_records,
        "preserved_krisis_count": len(pres_krisis),
        "preserved_krisis_artifacts": pres_krisis,
        "preserved_elenchos_count": len(pres_elenchos),
        "preserved_elenchos_artifacts": pres_elenchos,
        "pass": True,
    }
    out_p = EV_SYNOCHE / "C01_BASE_AND_INVENTORY.json"
    out_p.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"[SYNOCHE C01] OK | preds=9/9 | krisis={len(pres_krisis)} | elenchos={len(pres_elenchos)} | zcc={zcc_sha[:16]}...", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
