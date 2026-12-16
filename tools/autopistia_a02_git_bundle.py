#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI ELENCHOS IV / AUTOPISTIA OMEGA — Gate A02:
Produces a self-contained relocatable Git bundle covering all 10 predecessor branches,
runs `git bundle verify`, performs a fresh offline clone into /tmp/autopistia_bundle_clone,
verifies every predecessor commit & tree object SHA against A01, and checks key source blobs.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV_AU = ROOT / "evidence" / "autopistia_omega"
CAPSULE_DIR = Path("/mnt/d/zcc-autopistia-capsule")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            c = f.read(65536)
            if not c:
                break
            h.update(c)
    return h.hexdigest()


def verify_bundle_offline(bundle_p: Path, a01: dict, workspace_root: Path | None = None) -> dict:
    """Verify bundle integrity + fresh offline clone resolution of all 10 commits & tree SHAs."""
    bv = subprocess.run(
        ["git", "bundle", "verify", str(bundle_p)],
        capture_output=True, text=True, timeout=60,
    )
    bundle_verify_ok = (bv.returncode == 0)
    if not bundle_verify_ok:
        raise RuntimeError(f"git bundle verify failed:\n{bv.stdout}\n{bv.stderr}")

    clone_dir = Path("/tmp/autopistia_bundle_clone")
    if clone_dir.exists():
        shutil.rmtree(clone_dir)

    cloned_preds = {}
    blob_checks = {}
    try:
        subprocess.run(
            ["git", "clone", "--no-hardlinks", str(bundle_p), str(clone_dir)],
            capture_output=True, text=True, check=True, timeout=180,
        )
        # Fetch all refs/heads/* explicitly into local refs just to be certain every branch head is reachable
        subprocess.run(
            ["git", "-C", str(clone_dir), "fetch", "origin", "refs/heads/*:refs/heads/*"],
            capture_output=True, text=True, check=True, timeout=120,
        )
        for name, meta in a01["predecessors"].items():
            csha = meta["actual_commit"]
            exp_tree = meta["tree_sha1"]
            ctype = subprocess.check_output(
                ["git", "-C", str(clone_dir), "cat-file", "-t", csha], text=True, timeout=20
            ).strip()
            obs_tree = subprocess.check_output(
                ["git", "-C", str(clone_dir), "rev-parse", f"{csha}^{{tree}}"], text=True, timeout=20
            ).strip()
            ok = (ctype == "commit" and obs_tree == exp_tree)
            if not ok:
                raise RuntimeError(f"Bundle clone mismatch on {name}: type={ctype} tree={obs_tree} != {exp_tree}")
            cloned_preds[name] = {
                "commit": csha,
                "expected_tree": exp_tree,
                "cloned_tree": obs_tree,
                "object_type": ctype,
                "match": ok,
            }

        # Verify key frozen blobs in SYNOCHE HEAD (d51450310...)
        synoche_sha = a01["predecessors"]["synoche_omega"]["actual_commit"]
        for rel in ("part0_pp.c", "src/codegen.c", "tools/synoche_independent_verifier.py"):
            bsha = subprocess.check_output(
                ["git", "-C", str(clone_dir), "rev-parse", f"{synoche_sha}:{rel}"], text=True, timeout=20
            ).strip()
            ws_match = True
            if workspace_root is not None and (workspace_root / rel).is_file():
                ws_bsha = subprocess.check_output(
                    ["git", "-c", "safe.directory=*", "-C", str(workspace_root), "rev-parse", f"{synoche_sha}:{rel}"],
                    text=True, timeout=20,
                ).strip()
                ws_match = (bsha == ws_bsha)
            blob_checks[rel] = {"blob_sha1": bsha, "workspace_match": ws_match}
            if not ws_match:
                raise RuntimeError(f"Blob mismatch on {rel}: {bsha}")
    finally:
        if clone_dir.exists():
            shutil.rmtree(clone_dir, ignore_errors=True)

    return {
        "bundle_verify_ok": bundle_verify_ok,
        "bundle_sha256": sha256_file(bundle_p),
        "bundle_bytes": bundle_p.stat().st_size,
        "cloned_predecessors_verified": len(cloned_preds),
        "predecessor_tree_parity": cloned_preds,
        "synoche_key_blobs": blob_checks,
        "pass": (bundle_verify_ok and len(cloned_preds) == 10 and all(v["match"] for v in cloned_preds.values())),
    }


def main() -> int:
    print("[AUTOPISTIA A02] Creating complete 10-predecessor Git bundle...", flush=True)
    a01 = json.loads((EV_AU / "A01_PREDECESSORS_AND_INVENTORY.json").read_text(encoding="utf-8"))
    bundle_dir = CAPSULE_DIR / "git_bundle"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    bundle_p = bundle_dir / "zkaedi_lineage_10preds.bundle"

    branch_refs = [f"refs/heads/{meta['branch']}" for meta in a01["predecessors"].values()]
    subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", str(ROOT), "bundle", "create", str(bundle_p)] + branch_refs,
        check=True, capture_output=True, text=True, timeout=180,
    )
    print(f"[AUTOPISTIA A02] Bundle created ({bundle_p.stat().st_size} B). Running offline clone verification...", flush=True)
    v_res = verify_bundle_offline(bundle_p, a01, workspace_root=ROOT)

    out = {
        "schema": "zkaedi.autopistia.a02_git_provenance.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bundle_relpath": "git_bundle/zkaedi_lineage_10preds.bundle",
        "bundled_refs": branch_refs,
        "assurance_classes": ["LIVE_EXECUTED"],
        **v_res,
    }
    (EV_AU / "A02_GIT_PROVENANCE_BUNDLE.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"[AUTOPISTIA A02] Done: preds={out['cloned_predecessors_verified']}/10 | size={out['bundle_bytes']} B | pass={out['pass']}", flush=True)
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
