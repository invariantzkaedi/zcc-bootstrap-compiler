#!/usr/bin/env python3
"""G76: Independent Reproduction of Both Signed BELTISTOS OMEGA Capsules (499b7a385).
Zero Python assert statements; explicit timeouts; safe under python3 -O -B.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import json
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BELT_CLOSURE_DIR = Path("/mnt/d/zcc-beltistos-wt/evidence/beltistos_omega_closure")
EVIDENCE_ZIP = BELT_CLOSURE_DIR / "beltistos_omega_499b7a385_evidence.zip"
MIN_SRC_TAR = BELT_CLOSURE_DIR / "beltistos_499b7a385_minimal_src.tar.gz"
BINARIES_TAR = BELT_CLOSURE_DIR / "beltistos_499b7a385_binaries.tar.gz"
OUT_JSON = ROOT / "evidence" / "arete_omega" / "G76_CAPSULE_REPRODUCTION.json"
OUTER_DOMAIN_SEPARATOR = "ZKAEDI-BELTISTOS-OUTER-CLOSURE-V1"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd: list[str], cwd: Path | None = None, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=timeout)


def log(msg: str) -> None:
    print(f"[G76] {msg}", flush=True)


def main() -> int:
    for req in (EVIDENCE_ZIP, MIN_SRC_TAR, BINARIES_TAR):
        if not req.is_file():
            raise RuntimeError(f"Missing BELTISTOS closure deliverable: {req}")

    src_sha = sha256_file(MIN_SRC_TAR)
    bin_sha = sha256_file(BINARIES_TAR)
    zip_sha = sha256_file(EVIDENCE_ZIP)

    with tempfile.TemporaryDirectory(prefix="zcc_arete_g76_") as td_str:
        td = Path(td_str)

        # 1. Verify evidence ZIP CRC + Ed25519 outer signature + capsule digest bindings
        log("Verifying BELTISTOS evidence ZIP and Ed25519 outer signature...")
        ev_extract = td / "ev_zip"
        with zipfile.ZipFile(EVIDENCE_ZIP, "r") as zf:
            bad_crc = zf.testzip()
            if bad_crc is not None:
                raise RuntimeError(f"ZIP CRC error on member: {bad_crc}")
            zf.extractall(ev_extract)

        man_p = ev_extract / "OUTER_CLOSURE_MANIFEST.json"
        sig_p = ev_extract / "OUTER_CLOSURE_SIGNATURE.json"
        pub_p = ev_extract / "qualification_signing_pub.pem"
        man_d = json.loads(man_p.read_text(encoding="utf-8"))
        sig_d = json.loads(sig_p.read_text(encoding="utf-8"))
        canon = json.dumps(man_d, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        msg_f = td / "outer_msg.bin"
        sig_f = td / "outer_sig.bin"
        msg_f.write_bytes(OUTER_DOMAIN_SEPARATOR.encode("utf-8") + b"\n" + canon)
        sig_f.write_bytes(base64.b64decode(sig_d["signature_b64"]))
        rv_sig = run_cmd(
            ["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(pub_p), "-in", str(msg_f), "-sigfile", str(sig_f)],
            timeout=20,
        )
        sig_valid = (
            rv_sig.returncode == 0
            and sig_d.get("domain_separator") == OUTER_DOMAIN_SEPARATOR
            and sig_d.get("manifest_sha256") == sha256_file(man_p)
            and sig_d.get("manifest_canonical_sha256") == hashlib.sha256(canon).hexdigest()
        )
        bound_map = {e["path"]: e["sha256"] for e in man_d.get("bound_artifacts", []) if e.get("scope") == "closure"}
        capsules_bound_ok = (
            bound_map.get(MIN_SRC_TAR.name) == src_sha
            and bound_map.get(BINARIES_TAR.name) == bin_sha
        )
        if not sig_valid or not capsules_bound_ok:
            raise RuntimeError(f"Outer signature or capsule binding check failed: sig={sig_valid} bound={capsules_bound_ok}")

        # 2. Extract minimal_src capsule into /tmp, clean build strict, verify -O1 & -O2 fixed points + C99 probe
        log("Extracting minimal_src capsule and running clean strict build + self-host probes...")
        src_ext = td / "src_ext"
        with tarfile.open(MIN_SRC_TAR, "r:gz") as tf:
            for m in tf.getmembers():
                if m.name.startswith("/") or ".." in Path(m.name).parts:
                    raise RuntimeError(f"Unsafe path in minimal_src tar: {m.name}")
            tf.extractall(src_ext)
        src_root = src_ext / "zcc-beltistos-src"
        rb = run_cmd(
            ["make", "-j8", "codegen-strict", "all", "STRICT_WARNINGS=1", "LDFLAGS=-lm -Wl,-s -Wl,--build-id=none"],
            cwd=src_root, timeout=240,
        )
        if rb.returncode != 0:
            raise RuntimeError(f"minimal_src build failed: {rb.stdout[-400:]}\n{rb.stderr[-400:]}")

        r_sh1 = run_cmd(["make", "zcc2", "zcc3"], cwd=src_root, timeout=180)
        if r_sh1.returncode != 0:
            raise RuntimeError(f"minimal_src O1 self-host failed: {r_sh1.stderr[-400:]}")
        o1_asm_eq = sha256_file(src_root / "zcc2.s") == sha256_file(src_root / "zcc3.s")
        o1_bin_eq = sha256_file(src_root / "zcc2") == sha256_file(src_root / "zcc3")

        run_cmd(["./zcc", "-O2", "-S", "zcc.c", "-o", "z2o2.s"], cwd=src_root, timeout=90)
        run_cmd(["./zcc", "-O2", "zcc.c", "-o", "z2o2"], cwd=src_root, timeout=90)
        run_cmd(["strip", "--strip-all", "z2o2"], cwd=src_root, timeout=30)
        run_cmd(["./z2o2", "-O2", "-S", "zcc.c", "-o", "z3o2.s"], cwd=src_root, timeout=90)
        run_cmd(["./z2o2", "-O2", "zcc.c", "-o", "z3o2"], cwd=src_root, timeout=90)
        run_cmd(["strip", "--strip-all", "z3o2"], cwd=src_root, timeout=30)
        o2_asm_eq = sha256_file(src_root / "z2o2.s") == sha256_file(src_root / "z3o2.s")
        o2_bin_eq = sha256_file(src_root / "z2o2") == sha256_file(src_root / "z3o2")

        probe_c = td / "probe.c"
        probe_c.write_text('#include <stdio.h>\nint fib(int n){return n<2?n:fib(n-1)+fib(n-2);}\nint main(void){printf("G76_SRC=%d\\n",fib(14));return 0;}\n', encoding="utf-8")
        run_cmd([str(src_root / "zcc"), "-O2", "-c", str(probe_c), "-o", str(td / "probe_s.o")], cwd=td, timeout=30)
        run_cmd(["gcc", "-no-pie", str(td / "probe_s.o"), "-o", str(td / "probe_s")], cwd=td, timeout=30)
        r_probe_s = run_cmd([str(td / "probe_s")], cwd=td, timeout=20)
        src_probe_ok = (r_probe_s.returncode == 0 and r_probe_s.stdout.strip() == "G76_SRC=377")

        # 3. Extract binaries capsule, verify all 21 artifact hashes vs g73_pinned_receipt.json, execute live probes
        log("Extracting binaries capsule and verifying 21 hashes + live execution...")
        bin_ext = td / "bin_ext"
        with tarfile.open(BINARIES_TAR, "r:gz") as tf:
            for m in tf.getmembers():
                if m.name.startswith("/") or ".." in Path(m.name).parts:
                    raise RuntimeError(f"Unsafe path in binaries tar: {m.name}")
            tf.extractall(bin_ext)
        b_dir = bin_ext / "beltistos_binaries"
        pin_rec = json.loads((b_dir / "g73_pinned_receipt.json").read_text(encoding="utf-8"))
        art_checks = {}
        all_21_match = True
        for name, info in pin_rec["artifacts"].items():
            fp = b_dir / name
            got = sha256_file(fp) if fp.is_file() else ""
            ok = (got == info["sha256"] and fp.stat().st_size == info["size"])
            if not ok:
                all_21_match = False
            art_checks[name] = {"match": ok, "sha256": got}

        live_probes = {}
        for bin_name in ("zcc", "zcc2", "zcc2_o2"):
            bp = b_dir / bin_name
            obj = td / f"probe_{bin_name}.o"
            exe = td / f"probe_{bin_name}"
            rc_c = run_cmd([str(bp), "-O2", "-c", str(probe_c), "-o", str(obj)], cwd=td, timeout=30)
            rc_l = run_cmd(["gcc", "-no-pie", str(obj), "-o", str(exe)], cwd=td, timeout=30)
            rc_r = run_cmd([str(exe)], cwd=td, timeout=20)
            live_probes[bin_name] = (rc_c.returncode == 0 and rc_l.returncode == 0 and rc_r.returncode == 0 and rc_r.stdout.strip() == "G76_SRC=377")

        ir_ok_file = td / "ok.ir"
        ir_ok_file.write_text("func @f() -> i32 {\nbb0:\n  %x = const i32 42\n  ret i32 %x\n}\n", encoding="utf-8")
        r_ver = run_cmd([str(b_dir / "zcc-verify"), str(ir_ok_file)], cwd=td, timeout=20)
        r_opt = run_cmd([str(b_dir / "zcc-opt"), str(ir_ok_file), "-o", str(td / "opt.ir")], cwd=td, timeout=20)
        live_probes["zcc-verify"] = (r_ver.returncode == 0)
        live_probes["zcc-opt"] = (r_opt.returncode == 0 and (td / "opt.ir").is_file())

    all_ok = (
        sig_valid
        and capsules_bound_ok
        and o1_asm_eq and o1_bin_eq and o2_asm_eq and o2_bin_eq
        and src_probe_ok
        and all_21_match
        and all(live_probes.values())
    )
    report = {
        "schema": "zkaedi.arete.g76_capsule_reproduction.v1",
        "gate": "G76",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "beltistos_commit": man_d.get("qualified_commit"),
        "evidence_zip_sha256": zip_sha,
        "minimal_src_sha256": src_sha,
        "binaries_tar_sha256": bin_sha,
        "outer_ed25519_valid": sig_valid,
        "capsules_bound_to_manifest": capsules_bound_ok,
        "minimal_src_reproduction": {
            "strict_build_ok": True,
            "O1_asm_fixed_point": o1_asm_eq,
            "O1_bin_fixed_point": o1_bin_eq,
            "O2_asm_fixed_point": o2_asm_eq,
            "O2_bin_fixed_point": o2_bin_eq,
            "c99_probe_ok": src_probe_ok,
        },
        "binaries_reproduction": {
            "all_21_artifacts_sha256_match": all_21_match,
            "artifact_count": len(art_checks),
            "live_execution_probes": live_probes,
        },
        "verdict": "PASS" if all_ok else "FAIL",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    log(f"G76_COMPLETE verdict={report['verdict']}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
