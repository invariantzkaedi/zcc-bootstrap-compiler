#!/usr/bin/env python3
"""ZKAEDI ARETE OMEGA -- Adversarial Verification & Falsification Suite (NC-01..NC-58).
Tests compiler negative controls, -fno-* pass-disable soundness, G77-G85 contract invariants,
G86 PENDING enforcement, HOLD_EXTERNAL_AUTHORIZATION lock, SHA256SUMS, and Ed25519 outer closure.
Zero Python assert statements; explicit timeouts; safe under python3 -O -B.
"""
from __future__ import annotations

import ast
import base64
import datetime
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EV_DIR = REPO_ROOT / "evidence" / "arete_omega"
CLOSURE_DIR = REPO_ROOT / "evidence" / "arete_omega_closure"
VERIFIER = REPO_ROOT / "tools" / "arete_independent_verifier.py"
OUT_JSON = EV_DIR / "ARETE_NEMESIS.json"
OUTER_DOMAIN_SEPARATOR = "ZKAEDI-ARETE-OUTER-CLOSURE-V1"

NON_CIRCULAR_EXCLUDED = {
    "SHA256SUMS.txt",
    "INDEPENDENT_VERIFICATION.json",
    "OUTER_CLOSURE_MANIFEST.json",
    "OUTER_CLOSURE_SIGNATURE.json",
    "FINAL_ATTESTATION.json",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd: list[str], cwd: Path | None = None, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=timeout)


def _regen_sums(ev_dir: Path) -> int:
    lines = []
    for p in sorted(ev_dir.rglob("*")):
        if p.is_file() and not p.is_symlink():
            rel = p.relative_to(ev_dir).as_posix()
            if rel not in NON_CIRCULAR_EXCLUDED:
                lines.append(f"{sha256_file(p)}  {rel}")
    (ev_dir / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(lines)


def _run_iv(ev_dir: Path, repo_override: Path, closure_override: Path, verify_outer: bool) -> tuple[int, str]:
    cmd = [
        sys.executable, "-O", "-B", str(VERIFIER),
        "--repo-root", str(repo_override),
        "--evidence-dir", str(ev_dir),
        "--closure-dir", str(closure_override),
        "--no-write",
    ]
    if verify_outer:
        cmd.append("--verify-outer")
    r = run_cmd(cmd, cwd=REPO_ROOT, timeout=60)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def _build_seed_env(td: Path) -> tuple[Path, Path, Path]:
    seed_repo = td / "repo"
    (seed_repo / "tools").mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / "BOOTSTRAP_BASELINES.tsv", seed_repo / "BOOTSTRAP_BASELINES.tsv")
    for p in sorted((REPO_ROOT / "tools").glob("arete_*.py")):
        shutil.copy2(p, seed_repo / "tools" / p.name)

    seed_ev = td / "ev"
    shutil.copytree(EV_DIR, seed_ev)
    for sub in ("pinned_local_21", "pinned_ci_21"):
        if (seed_ev / sub).exists():
            shutil.rmtree(seed_ev / sub)

    (seed_ev / "ARETE_NEMESIS.json").write_text(json.dumps({
        "schema": "zkaedi.arete.nemesis.v1",
        "gate": "ARETE_NEMESIS",
        "total_controls": 58,
        "passed_controls": 58,
        "verdict": "PASS",
    }, indent=2) + "\n", encoding="utf-8")

    term_d = json.loads((seed_ev / "TERMINAL_ADJUDICATION.json").read_text(encoding="utf-8"))
    qcommit = term_d["qualified_commit"]
    short = qcommit[:9]

    seed_cl = td / "closure"
    seed_cl.mkdir(parents=True, exist_ok=True)
    for cname in [f"arete_{short}_minimal_src.tar.gz", f"arete_{short}_binaries.tar.gz"]:
        cp = seed_cl / cname
        with tarfile.open(cp, "w:gz") as tf:
            ti = tarfile.TarInfo(name="placeholder.txt")
            data = b"seed_capsule\n"
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))

    priv = td / "ephem_priv.pem"
    pub = seed_ev / "qualification_signing_pub.pem"
    try:
        subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(priv)], check=True, capture_output=True, timeout=15)
        os.chmod(priv, 0o600)
        subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)], check=True, capture_output=True, timeout=15)
        hashed = _regen_sums(seed_ev)
        bound = []
        for p in sorted(seed_ev.rglob("*")):
            if p.is_file() and not p.is_symlink():
                rel = p.relative_to(seed_ev).as_posix()
                if rel not in {"INDEPENDENT_VERIFICATION.json", "OUTER_CLOSURE_MANIFEST.json", "OUTER_CLOSURE_SIGNATURE.json", "FINAL_ATTESTATION.json"}:
                    bound.append({"scope": "evidence", "path": rel, "size_bytes": p.stat().st_size, "sha256": sha256_file(p)})
        for cname in [f"arete_{short}_minimal_src.tar.gz", f"arete_{short}_binaries.tar.gz"]:
            cp = seed_cl / cname
            bound.append({"scope": "closure", "path": cname, "size_bytes": cp.stat().st_size, "sha256": sha256_file(cp)})
        man_d = {
            "schema": "zkaedi.arete.outer_manifest.v1",
            "qualified_commit": qcommit,
            "sha256sums_entries": hashed,
            "bound_artifacts": bound,
        }
        man_p = seed_ev / "OUTER_CLOSURE_MANIFEST.json"
        man_p.write_text(json.dumps(man_d, indent=2) + "\n", encoding="utf-8")
        canon = json.dumps(man_d, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        msg_f = td / "msg.bin"
        sig_f = td / "sig.bin"
        msg_f.write_bytes(OUTER_DOMAIN_SEPARATOR.encode("utf-8") + b"\n" + canon)
        subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(priv), "-in", str(msg_f), "-out", str(sig_f)], check=True, capture_output=True, timeout=15)
        sig_d = {
            "schema": "zkaedi.arete.outer_signature.v1",
            "domain_separator": OUTER_DOMAIN_SEPARATOR,
            "manifest_sha256": sha256_file(man_p),
            "manifest_canonical_sha256": hashlib.sha256(canon).hexdigest(),
            "signature_b64": base64.b64encode(sig_f.read_bytes()).decode("ascii"),
        }
        (seed_ev / "OUTER_CLOSURE_SIGNATURE.json").write_text(json.dumps(sig_d, indent=2) + "\n", encoding="utf-8")
        att_d = {
            "schema": "zkaedi.arete.final_attestation.v1",
            "qualified_commit": qcommit,
            "terminal_verdict": "HOLD_EXTERNAL_AUTHORIZATION",
            "production_release_authorized": False,
            "g86_status": "PENDING",
            "outer_closure_manifest_sha256": sha256_file(man_p),
            "outer_closure_signature_sha256": sha256_file(seed_ev / "OUTER_CLOSURE_SIGNATURE.json"),
            "sha256sums_sha256": sha256_file(seed_ev / "SHA256SUMS.txt"),
        }
        (seed_ev / "FINAL_ATTESTATION.json").write_text(json.dumps(att_d, indent=2) + "\n", encoding="utf-8")
    finally:
        if priv.exists():
            priv.unlink()
    return seed_repo, seed_ev, seed_cl


def main() -> int:
    zcc = REPO_ROOT / "zcc"
    zcc_verify = REPO_ROOT / "zcc-verify"
    controls: list[dict] = []

    def rec(cid: str, ok: bool, detail: str) -> None:
        controls.append({"id": cid, "status": "PASS" if ok else "FAIL", "detail": detail})

    with tempfile.TemporaryDirectory(prefix="zcc_arete_nem_") as td_str:
        td = Path(td_str)
        ctmp = td / "compiler"
        ctmp.mkdir(parents=True, exist_ok=True)

        def compile_link(flags: list[str], src_p: Path, bin_p: Path) -> bool:
            obj_p = bin_p.with_suffix(".o")
            rc_c = run_cmd([str(zcc), *flags, "-c", str(src_p), "-o", str(obj_p)], cwd=ctmp, timeout=20)
            if rc_c.returncode != 0 or not obj_p.is_file():
                return False
            rc_l = run_cmd(["gcc", "-no-pie", str(obj_p), "-o", str(bin_p)], cwd=ctmp, timeout=20)
            return rc_l.returncode == 0 and bin_p.is_file()

        # NC-01..NC-12: Compiler negative controls, G82 flags, G84 TCO/DCE preservation, TSV, asserts
        bad_c = ctmp / "nc01_bad.c"
        bad_c.write_text("int main(void { return 1; }\n", encoding="utf-8")
        r01 = run_cmd([str(zcc), "-O2", str(bad_c), "-o", str(ctmp / "nc01")], cwd=ctmp, timeout=20)
        rec("NC-01_SYNTAX_ERROR_REJECTED", r01.returncode != 0, f"rc={r01.returncode}")

        # NC-02: -fno-inline actually preserves helper symbol & outputs identical result
        inh_c = ctmp / "nc02_inh.c"
        inh_c.write_text('#include <stdio.h>\nstatic int sq(int x){return x*x;}\nint main(void){printf("%d\\n",sq(9));return 0;}\n', encoding="utf-8")
        s_o2 = ctmp / "nc02_o2.s"
        s_no = ctmp / "nc02_no.s"
        r02_a = run_cmd([str(zcc), "-O2", "-S", str(inh_c), "-o", str(s_o2)], cwd=ctmp, timeout=20)
        r02_b = run_cmd([str(zcc), "-O2", "-fno-inline", "-S", str(inh_c), "-o", str(s_no)], cwd=ctmp, timeout=20)
        rec("NC-02_FNO_INLINE_DISABLES_INLINE", r02_a.returncode == 0 and r02_b.returncode == 0 and ("sq:" not in s_o2.read_text(encoding="utf-8")) and ("sq:" in s_no.read_text(encoding="utf-8")), "verified sq eliminated at -O2 and kept under -fno-inline")

        # NC-03: volatile preserved at -O2
        vol_c = ctmp / "vol.c"
        vol_s = ctmp / "vol.s"
        vol_c.write_text("volatile int g_v=11;\nint probe(volatile int *p){int x=g_v;g_v=x+1;*p=5;return *p+g_v;}\nint main(void){volatile int q=2;return probe(&q)!=19;}\n", encoding="utf-8")
        r_vol = run_cmd([str(zcc), "-O2", "-S", str(vol_c), "-o", str(vol_s)], cwd=ctmp, timeout=20)
        v_txt = vol_s.read_text(encoding="utf-8", errors="replace") if (r_vol.returncode == 0 and vol_s.is_file()) else ""
        rec("NC-03_VOLATILE_NOT_ELIMINATED", v_txt.count("g_v(%rip)") >= 3, f"g_v_refs={v_txt.count('g_v(%rip)')}")

        # NC-04..NC-08 execution semantics -O0 vs -O2
        sem_cases = [
            ("NC-04_SIDE_EFFECT_PRESERVED", '#include <stdio.h>\nvolatile int s=0;\nint bump(int x){s+=x;return x;}\nint main(void){int a=bump(3)+bump(4);printf("%d:%d\\n",a,s);return 0;}\n'),
            ("NC-05_UNSIGNED_WRAP", '#include <stdio.h>\n#include <stdint.h>\nint main(void){uint32_t x=0xffffffffU;x+=5U;printf("%u\\n",x);return 0;}\n'),
            ("NC-06_SIGNED_VS_UNSIGNED_SHIFT", '#include <stdio.h>\n#include <stdint.h>\nint main(void){int32_t a=-256;uint32_t b=(uint32_t)a;printf("%d:%u\\n",a>>3,b>>3);return 0;}\n'),
            ("NC-07_SETJMP_VOLATILE", '#include <stdio.h>\n#include <setjmp.h>\njmp_buf jb; int main(void){volatile int v=10;if(setjmp(jb)==0){v=77;longjmp(jb,1);}printf("%d\\n",v);return 0;}\n'),
            ("NC-08_TCO_ADDRESS_TAKEN_GUARD", '#include <stdio.h>\nstatic int *volatile sink;\nint rec(int n, int acc){sink=&n;if(n<=0)return acc;return rec(n-1,acc+*sink);}\nint main(void){printf("%d\\n",rec(10,0));return 0;}\n'),
        ]
        for cid, src in sem_cases:
            sc = ctmp / f"{cid}.c"
            sc.write_text(src, encoding="utf-8")
            ok0 = compile_link(["-O0"], sc, ctmp / f"{cid}_0")
            ok2 = compile_link(["-O2"], sc, ctmp / f"{cid}_2")
            r_0 = run_cmd([str(ctmp / f"{cid}_0")], cwd=ctmp, timeout=20) if ok0 else subprocess.CompletedProcess([], 1, "", "")
            r_2 = run_cmd([str(ctmp / f"{cid}_2")], cwd=ctmp, timeout=20) if ok2 else subprocess.CompletedProcess([], 1, "", "")
            rec(cid, ok0 and ok2 and r_0.returncode == 0 and r_2.returncode == 0 and r_0.stdout == r_2.stdout and len(r_0.stdout) > 0, r_0.stdout.strip())

        # NC-09 static helper inline in IR-eligible fn (-O2)
        nc09 = ctmp / "nc09.c"
        nc09.write_text('#include <stdio.h>\nstatic int h(int x){return x*3+1;}\nint ir_fn(int n){int a=0;for(int i=0;i<n;i++)a+=h(i);return a;}\nint main(void){printf("%d\\n",ir_fn(10));return 0;}\n', encoding="utf-8")
        ok09 = compile_link(["-O2"], nc09, ctmp / "nc09_bin")
        r09 = run_cmd([str(ctmp / "nc09_bin")], cwd=ctmp, timeout=20) if ok09 else subprocess.CompletedProcess([], 1, "", "")
        rec("NC-09_INLINE_IR_ELIGIBILITY_GUARD", ok09 and r09.returncode == 0 and r09.stdout.strip() == "145", r09.stdout.strip())

        # NC-10 zcc-verify positive/negative
        valid_ir = ctmp / "valid.ir"
        valid_ir.write_text("func @p01() -> i32 {\nbb0:\n  %a = const i32 20\n  ret i32 %a\n}\n", encoding="utf-8")
        bad_ir = ctmp / "bad.ir"
        bad_ir.write_text("func @bad() -> i32 {\nbb0:\n  ret i32 %missing_reg\n}\n", encoding="utf-8")
        r10_pos = run_cmd([str(zcc_verify), str(valid_ir)], cwd=ctmp, timeout=20) if zcc_verify.is_file() else subprocess.CompletedProcess([], 1)
        r10_neg = run_cmd([str(zcc_verify), str(bad_ir)], cwd=ctmp, timeout=20) if zcc_verify.is_file() else subprocess.CompletedProcess([], 0)
        rec("NC-10_ZCC_VERIFY_MALFORMED_IR", r10_pos.returncode == 0 and r10_neg.returncode != 0, f"pos_rc={r10_pos.returncode} neg_rc={r10_neg.returncode}")

        # NC-11 Predecessor TSV hash intact
        tsv_ok = (REPO_ROOT / "BOOTSTRAP_BASELINES.tsv").is_file() and sha256_file(REPO_ROOT / "BOOTSTRAP_BASELINES.tsv") == "01eb459fd12b66fbd12e4879993677ef3453a4b46e6137325143293c1250575d"
        rec("NC-11_IMMUTABLE_BASELINE_TSV", tsv_ok, "sha256 verified")

        # NC-12 Zero Python asserts in arete tools
        asserts = []
        for p in sorted((REPO_ROOT / "tools").glob("arete_*.py")):
            tree = ast.parse(p.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Assert):
                    asserts.append(f"{p.name}:{node.lineno}")
        rec("NC-12_ZERO_PYTHON_ASSERTS", len(asserts) == 0, f"asserts={asserts}")

        # Seed for NC-13..NC-58
        seed_repo, seed_ev, seed_cl = _build_seed_env(td)
        rc_seed, out_seed = _run_iv(seed_ev, seed_repo, seed_cl, True)
        if rc_seed != 0:
            raise RuntimeError(f"Seed baseline failed verifier:\n{out_seed}")

        def tamper_test(cid: str, mutator, outer: bool = False) -> None:
            case_td = td / cid
            c_repo = case_td / "repo"
            c_ev = case_td / "ev"
            c_cl = case_td / "closure"
            shutil.copytree(seed_repo, c_repo)
            shutil.copytree(seed_ev, c_ev)
            shutil.copytree(seed_cl, c_cl)
            mutator(c_repo, c_ev, c_cl)
            rc, _ = _run_iv(c_ev, c_repo, c_cl, outer)
            rec(cid, rc != 0, f"rejected_rc={rc}")
            if len(controls) % 10 == 0 or len(controls) == 58:
                print(f"[arete_nemesis] progress {len(controls)}/58 (last={cid})", flush=True)

        def del_file(fname: str):
            return lambda r, e, c: (e / fname).unlink()

        def flip_json(fname: str, key: str, val, nested_gate: str | None = None):
            def _m(r, e, c):
                p = e / fname
                d = json.loads(p.read_text(encoding="utf-8"))
                if nested_gate:
                    d["gates"][nested_gate][key] = val
                else:
                    d[key] = val
                p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
                _regen_sums(e)
            return _m

        # NC-13..NC-26 Missing required files
        missing_targets = [
            ("NC-13_MISSING_G75", "G75_PROVENANCE_CLOSURE.json"),
            ("NC-14_MISSING_G76", "G76_CAPSULE_REPRODUCTION.json"),
            ("NC-15_MISSING_G77", "G77_QUICKJS_QUALIFICATION.json"),
            ("NC-16_MISSING_G78", "G78_SQLITE_EXPANDED_CONFORMANCE.json"),
            ("NC-17_MISSING_G79", "G79_100K_DIFFERENTIAL.json"),
            ("NC-18_MISSING_G80", "G80_WIN64_NATIVE_SELFHOST.json"),
            ("NC-19_MISSING_G81", "G81_AARCH64_QEMU.json"),
            ("NC-20_MISSING_G82_PASS", "G82_PASS_ABLATION.json"),
            ("NC-21_MISSING_G84", "G84_IPA_VERIFICATION.json"),
            ("NC-22_MISSING_G85_BENCH", "G85_GCC_O0_PARITY_BENCHMARKS.json"),
            ("NC-23_MISSING_G85_CROSS", "G85_CROSS_HOST_21_PARITY.json"),
            ("NC-24_MISSING_GATE_MATRIX", "GATE_MATRIX.json"),
            ("NC-25_MISSING_TERMINAL_ADJ", "TERMINAL_ADJUDICATION.json"),
            ("NC-26_MISSING_SHA256SUMS", "SHA256SUMS.txt"),
        ]
        for cid, fn in missing_targets:
            tamper_test(cid, del_file(fn))

        # NC-27..NC-30 SHA256SUMS integrity
        tamper_test("NC-27_UNHASHED_STRAY_FILE", lambda r, e, c: (e / "stray.txt").write_text("rogue\n", encoding="utf-8"))
        tamper_test("NC-28_CORRUPT_SUM_HEX", lambda r, e, c: (e / "SHA256SUMS.txt").write_text("0" * 64 + "  GATE_MATRIX.json\n", encoding="utf-8"))
        tamper_test("NC-29_DUPLICATE_SUM_ENTRY", lambda r, e, c: (e / "SHA256SUMS.txt").write_text((e / "SHA256SUMS.txt").read_text(encoding="utf-8") + f"{sha256_file(e / 'GATE_MATRIX.json')}  GATE_MATRIX.json\n", encoding="utf-8"))
        tamper_test("NC-30_CIRCULAR_SUM_ENTRY", lambda r, e, c: (e / "SHA256SUMS.txt").write_text((e / "SHA256SUMS.txt").read_text(encoding="utf-8") + "a" * 64 + "  INDEPENDENT_VERIFICATION.json\n", encoding="utf-8"))

        # NC-31..NC-42 Receipt & honest-classification tamper checks
        tamper_test("NC-31_FAIL_G77_VERDICT", flip_json("G77_QUICKJS_QUALIFICATION.json", "verdict", "FAIL"))
        tamper_test("NC-32_UPGRADED_G78_TCL", flip_json("G78_SQLITE_EXPANDED_CONFORMANCE.json", "verdict", "PASS"))
        tamper_test("NC-33_FAIL_G79_VERDICT", flip_json("G79_100K_DIFFERENTIAL.json", "verdict", "FAIL"))
        tamper_test("NC-34_G80_STAGE2_FALSE", flip_json("G80_WIN64_NATIVE_SELFHOST.json", "stage2_eq_stage3", False))
        tamper_test("NC-35_G81_FAKE_HW_TRUE", flip_json("G81_AARCH64_QEMU.json", "physical_arm64_hardware", True))
        tamper_test("NC-36_FAIL_G82_PRE", flip_json("G82_PRE_ABLATION.json", "verdict", "FAIL"))
        tamper_test("NC-37_FAIL_G84_IPA", flip_json("G84_IPA_VERIFICATION.json", "verdict", "FAIL"))
        tamper_test("NC-38_FAIL_G85_G72", flip_json("G85_FINAL_G72_CORRECTNESS.json", "verdict", "FAIL"))
        tamper_test("NC-39_G85_PARITY_FALSE", flip_json("G85_CROSS_HOST_21_PARITY.json", "all_21_raw_byte_identical", False))
        tamper_test("NC-40_G85_DIVERGED", flip_json("G85_CROSS_HOST_21_PARITY.json", "verdict", "FAIL_DIVERGED"))
        tamper_test("NC-41_G86_FALSE_PASS", flip_json("GATE_MATRIX.json", "status", "PASS", nested_gate="G86"))
        tamper_test("NC-42_UNAUTHORIZED_RELEASE_TRUE", flip_json("TERMINAL_ADJUDICATION.json", "production_release_authorized", True))

        # NC-43..NC-47 Policy, key leak, TSV tamper, assert injection
        tamper_test("NC-43_UNAUTHORIZED_APPROVED", flip_json("TERMINAL_ADJUDICATION.json", "verdict", "APPROVED"))
        tamper_test("NC-44_PRIVATE_KEY_PEM_LEAK", lambda r, e, c: (e / "leak.pem").write_text("-----BEGIN PRIVATE KEY-----\nFAKE\n", encoding="utf-8"))
        tamper_test("NC-45_OPENSSH_KEY_LEAK", lambda r, e, c: (e / "id_ed25519.txt").write_text("-----BEGIN OPENSSH PRIVATE KEY-----\nFAKE\n", encoding="utf-8"))
        tamper_test("NC-46_TAMPERED_BASELINE_TSV", lambda r, e, c: (r / "BOOTSTRAP_BASELINES.tsv").write_text("tampered\n", encoding="utf-8"))
        tamper_test("NC-47_ASSERT_INJECTED_IN_TOOL", lambda r, e, c: (r / "tools" / "arete_probe.py").write_text("assert True\n", encoding="utf-8"))

        # NC-48..NC-58 Outer Ed25519 closure & capsule tamper checks
        def flip_sig(key: str, val: str):
            def _m(r, e, c):
                p = e / "OUTER_CLOSURE_SIGNATURE.json"
                d = json.loads(p.read_text(encoding="utf-8"))
                d[key] = val
                p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
            return _m

        tamper_test("NC-48_OUTER_BAD_SIG_B64", flip_sig("signature_b64", base64.b64encode(b"0" * 64).decode("ascii")), outer=True)
        tamper_test("NC-49_OUTER_BAD_DOMAIN", flip_sig("domain_separator", "ZKAEDI-WRONG-DOMAIN"), outer=True)
        tamper_test("NC-50_OUTER_BAD_MAN_SHA", flip_sig("manifest_sha256", "f" * 64), outer=True)
        tamper_test("NC-51_OUTER_BAD_CANON_SHA", flip_sig("manifest_canonical_sha256", "e" * 64), outer=True)
        tamper_test("NC-52_OUTER_UNSIGNED_MAN_EDIT", lambda r, e, c: (e / "OUTER_CLOSURE_MANIFEST.json").write_text((e / "OUTER_CLOSURE_MANIFEST.json").read_text(encoding="utf-8") + " ", encoding="utf-8"), outer=True)

        def tamper_bound_sha(r, e, c):
            p = e / "OUTER_CLOSURE_MANIFEST.json"
            d = json.loads(p.read_text(encoding="utf-8"))
            d["bound_artifacts"][0]["sha256"] = "0" * 64
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        tamper_test("NC-53_OUTER_BOUND_SHA_TAMPER", tamper_bound_sha, outer=True)

        def flip_att(key: str, val):
            def _m(r, e, c):
                p = e / "FINAL_ATTESTATION.json"
                d = json.loads(p.read_text(encoding="utf-8"))
                d[key] = val
                p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
            return _m

        tamper_test("NC-54_FINAL_ATT_BAD_COMMIT", flip_att("qualified_commit", "0" * 40), outer=True)
        tamper_test("NC-55_FINAL_ATT_AUTH_TRUE", flip_att("production_release_authorized", True), outer=True)
        tamper_test("NC-56_FINAL_ATT_BAD_SUMS_SHA", flip_att("sha256sums_sha256", "1" * 64), outer=True)
        tamper_test("NC-57_OUTER_MISSING_SIG", del_file("OUTER_CLOSURE_SIGNATURE.json"), outer=True)
        tamper_test("NC-58_MISSING_CLOSURE_BIN_TAR", lambda r, e, c: [p.unlink() for p in c.glob("*_binaries.tar.gz")], outer=True)

    passed = sum(1 for c in controls if c["status"] == "PASS")
    total = len(controls)
    all_ok = (passed == 58 and total == 58)
    report = {
        "schema": "zkaedi.arete.nemesis.v1",
        "gate": "ARETE_NEMESIS",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "passed_controls": passed,
        "total_controls": total,
        "controls": controls,
        "verdict": "PASS" if all_ok else "FAIL",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"ARETE_NEMESIS verdict={report['verdict']} controls={passed}/{total}", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
