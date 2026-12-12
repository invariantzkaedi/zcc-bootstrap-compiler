#!/usr/bin/env python3
"""
ZKAEDI TELEIOSIS R8 SPHRAGIS — Complete Computational Artifact & Reproducible Toolchain Runner
Zero ast.Assert invariant: safe under `python -O -B`.
Runs on native Linux/CI OR via Windows->WSL2 cleanroom transport:
  - Enforces 204/204 CANDIDATE_MANIFEST.json inputs + generated zcc.c (05b8d897...).
  - Runs 90/90 C tests (-std=c11 -O2 -Wall -Wextra -Werror), 29/29 layout, 14/14 ZXR + tamper, probes, MCU KATs.
  - Executes 2-workspace (wsA_alpha, wsB_bravo_longer_name) 3-stage R6 deterministic bootstrap.
  - Retains ALL complete computational artifacts in --out-dir:
      wsA_zcc2, wsA_zcc3, wsB_zcc2, wsB_zcc3 (all 4 linked ELF executables, cmp 0 diffs)
      zcc2.s, zcc3.s (12.90 MB compiler assembly)
      TOOLCHAIN_INVENTORY.json (dpkg-query -W pinned packages + compiler/as/ld/ldd/readelf)
      TEST_LOGS.txt, R8_QUALIFICATION_RECEIPT.json, SHA256SUMS
      ZCC_TELEIOSIS_R8_COMPUTATIONAL_ARTIFACTS.tar.gz (deterministic sorted mtime=0 gzip -n computational archive)
      Note: TOOLCHAIN_INVENTORY.json, TEST_LOGS.txt, R8_QUALIFICATION_RECEIPT.json are kept separate (R8-04).
"""

import ast
import base64
import hashlib
import importlib.metadata
import json
import os
import pathlib
import platform
import shutil
import subprocess
import sys
import tempfile
import zlib

THIS_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = THIS_DIR.parent.parent
QUAL_DIR = REPO_ROOT / "qualification" / "polyaletheia_teleiosis"
sys.path.insert(0, str(QUAL_DIR))
import DIKASTES_CANDIDATE_VERIFIER as dcv  # noqa: E402

STAGE_TIMEOUTS = dcv.STAGE_TIMEOUTS_SEC


def _dpkg_query(pkgs: list) -> dict:
    out = {}
    if not shutil.which("dpkg-query"):
        return out
    for pkg in pkgs:
        p = subprocess.run(
            ["dpkg-query", "-W", "-f=${Package}=${Version}\\n", pkg],
            capture_output=True, text=True, timeout=15
        )
        if p.returncode == 0 and p.stdout.strip():
            out[pkg] = p.stdout.strip().split("=", 1)[1]
    return out


def execute_r8_linux_worker(pkg: dict, out_dir: pathlib.Path | None = None) -> dict:
    try:
        import jsonschema
    except Exception as exc:
        return {"verdict": "FAIL", "stage": "preflight_missing_jsonschema", "error": str(exc)}

    for tool in ("gcc", "readelf", "cmp", "tar", "gzip", "sha256sum"):
        if not shutil.which(tool):
            return {"verdict": "FAIL", "stage": f"preflight_missing_{tool}"}

    os_rel = pathlib.Path("/etc/os-release").read_text(encoding="utf-8", errors="replace") if pathlib.Path("/etc/os-release").is_file() else ""
    toolchain_inv = {
        "os_release_pretty": next((l.split("=", 1)[1].strip('"') for l in os_rel.splitlines() if l.startswith("PRETTY_NAME=")), ""),
        "uname": " ".join(platform.uname()),
        "gcc": subprocess.run(["gcc", "--version"], capture_output=True, text=True, timeout=15).stdout.splitlines()[0],
        "as": subprocess.run(["as", "--version"], capture_output=True, text=True, timeout=15).stdout.splitlines()[0],
        "ld": subprocess.run(["ld", "--version"], capture_output=True, text=True, timeout=15).stdout.splitlines()[0],
        "ldd": subprocess.run(["ldd", "--version"], capture_output=True, text=True, timeout=15).stdout.splitlines()[0],
        "python": platform.python_version(),
        "jsonschema": importlib.metadata.version("jsonschema"),
        "environment_pinning_class": "RECORDED_DYNAMIC_APT_INVENTORY_NOT_IMMUTABLE_CONTAINER",
        "dpkg_packages": _dpkg_query(["gcc", "gcc-13", "gcc-15", "binutils", "libc6", "libc6-dev", "python3", "python3-jsonschema", "coreutils"]),
    }

    man = pkg["manifest"]
    parts = man["parts_order"]
    passes = man["passes_order"]
    core_flags = man["core_build_flags"]

    created_dirs = []
    cleanup_report = {}
    logs = []
    retained_b64 = {}
    artifacts_dir = out_dir if out_dir is not None else pathlib.Path(tempfile.mkdtemp(prefix="r8_art_"))
    artifacts_dir_created_temp = (out_dir is None)
    if artifacts_dir_created_temp:
        created_dirs.append(artifacts_dir)
    else:
        artifacts_dir.mkdir(parents=True, exist_ok=True)

    def stage_dir(prefix: str) -> pathlib.Path:
        d = pathlib.Path(tempfile.mkdtemp(prefix=prefix))
        created_dirs.append(d)
        for rel, b64 in pkg["files"].items():
            dst = d / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(base64.b64decode(b64))
        for rel, exp in man["candidate_inputs"].items():
            fp = d / rel
            if not fp.is_file() or dcv.sha256_file(fp) != exp:
                raise RuntimeError(f"Input SHA-256 mismatch: {rel}")
        zcc_bytes = b"".join((d / p).read_bytes() for p in parts)
        (d / "zcc.c").write_bytes(zcc_bytes)
        if hashlib.sha256(zcc_bytes).hexdigest() != man["generated_zcc_c_sha256"]:
            raise RuntimeError("Generated zcc.c SHA-256 mismatch")
        return d

    try:
        ws_a = stage_dir("r8_wsA_alpha_")
        qsub = "qualification/polyaletheia_teleiosis"

        # 1. 29/29 layout comparison
        sub_pre = (ws_a / "src/zcc_oracle_substrate.c").read_text().split("/* ORACLE GATE AND VERDICT INTERFACES")[0]
        p1_pre = (ws_a / "part1.c").read_text().split("typedef struct TargetBackend {")[0]
        metrics_29 = [
            ("Compiler_sizeof", "sizeof(Compiler)"),
            ("Compiler_strings", "offsetof(Compiler, strings)"),
            ("Compiler_num_strings", "offsetof(Compiler, num_strings)"),
            ("Compiler_structs", "offsetof(Compiler, structs)"),
            ("Compiler_num_structs", "offsetof(Compiler, num_structs)"),
            ("Compiler_globals", "offsetof(Compiler, globals)"),
            ("Compiler_num_globals", "offsetof(Compiler, num_globals)"),
            ("Compiler_out", "offsetof(Compiler, out)"),
            ("Compiler_errors", "offsetof(Compiler, errors)"),
            ("Compiler_abi_scratch_offset", "offsetof(Compiler, abi_scratch_offset)"),
            ("Compiler_sret_offset", "offsetof(Compiler, sret_offset)"),
            ("Compiler_safe_div", "offsetof(Compiler, safe_div)"),
            ("Node_sizeof", "sizeof(Node)"),
            ("Node_kind", "offsetof(Node, kind)"),
            ("Node_line", "offsetof(Node, line)"),
            ("Node_type", "offsetof(Node, type)"),
            ("Node_func_type", "offsetof(Node, func_type)"),
            ("Node_func_params", "offsetof(Node, func_params)"),
            ("Node_num_params", "offsetof(Node, num_params)"),
            ("Node_stack_size", "offsetof(Node, stack_size)"),
            ("Node_next", "offsetof(Node, next)"),
            ("Node_func_def_name", "offsetof(Node, func_def_name)"),
            ("Type_sizeof", "sizeof(Type)"),
            ("Type_size", "offsetof(Type, size)"),
            ("Type_align", "offsetof(Type, align)"),
            ("Type_fields", "offsetof(Type, fields)"),
            ("Type_is_complete", "offsetof(Type, is_complete)"),
            ("StructField_sizeof", "sizeof(StructField)"),
            ("StructField_offset", "offsetof(StructField, offset)"),
        ]
        p_stmts = " ".join(f'printf("{k}=%zu,", (size_t)({expr}));' for k, expr in metrics_29)
        ltail = "\n#include <stddef.h>\nint main(void) { " + p_stmts + " return 0; }\n"
        (ws_a / "src/chk_sub.c").write_text(sub_pre + ltail)
        (ws_a / "chk_p1.c").write_text(p1_pre + "\nint is_pointer(Type *t){(void)t;return 0;} long long type_size(Type *t){(void)t;return 0;}" + ltail)
        subprocess.run(["gcc", "-w", "-I", str(ws_a), "-I", str(ws_a / "src"), str(ws_a / "src/chk_sub.c"), "-o", str(ws_a / "chk_sub")], check=True, timeout=STAGE_TIMEOUTS["layout"])
        subprocess.run(["gcc", "-w", "-I", str(ws_a), str(ws_a / "chk_p1.c"), "-o", str(ws_a / "chk_p1")], check=True, timeout=STAGE_TIMEOUTS["layout"])
        s_out = subprocess.run([str(ws_a / "chk_sub")], capture_output=True, text=True, check=True, timeout=STAGE_TIMEOUTS["layout"]).stdout.strip()
        p_out = subprocess.run([str(ws_a / "chk_p1")], capture_output=True, text=True, check=True, timeout=STAGE_TIMEOUTS["layout"]).stdout.strip()
        s_items = [t for t in s_out.split(",") if t]
        p_items = [t for t in p_out.split(",") if t]
        layout_mismatches = {}
        for si, pi in zip(s_items, p_items):
            sk, sv = si.split("=", 1)
            _, pv = pi.split("=", 1)
            if sv != pv:
                layout_mismatches[sk] = {"sub": sv, "p1": pv}
        layout_ok = (len(s_items) == 29 and len(layout_mismatches) == 0)
        logs.append(f"=== LAYOUT_29 exact={layout_ok} ===\n{s_out}\n")

        # 2. 90/90 C unit suites
        subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-I", str(ws_a), "-I", str(ws_a / "src"), "-c", str(ws_a / "src/zcc_oracle_substrate.c"), "-o", str(ws_a / "sub.o")], check=True, timeout=STAGE_TIMEOUTS["unit_compile"])
        unit_summaries = {}
        unit_all_ok = True
        for uname, ufile, uexp in [
            ("aparabatos", f"{qsub}/test_aparabatos_substrate.c", "SUMMARY pass=43 fail=0"),
            ("exomartyria", f"{qsub}/test_exomartyria_substrate.c", "SUMMARY pass=19 fail=0"),
            ("teleiosis", f"{qsub}/test_teleiosis_substrate.c", "SUMMARY pass=28 fail=0"),
        ]:
            exe = ws_a / f"u_{uname}"
            subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-I", str(ws_a), "-I", str(ws_a / "src"), str(ws_a / ufile), str(ws_a / "sub.o"), "-o", str(exe)], check=True, timeout=STAGE_TIMEOUTS["unit_compile"])
            urp = subprocess.run([str(exe)], capture_output=True, text=True, check=True, timeout=STAGE_TIMEOUTS["unit_run"])
            sline = [l for l in urp.stdout.splitlines() if l.startswith("SUMMARY ")]
            unit_summaries[uname] = sline
            logs.append(f"=== UNIT_{uname.upper()} ===\n{urp.stdout}\n")
            if not sline or sline[0] != uexp:
                unit_all_ok = False

        # 3. 14/14 ZXR schema parity + tamper
        zdir = ws_a / "zpar"
        zdir.mkdir()
        (zdir / "src.c").write_text("int f(int a){return a;}\n")
        subprocess.run([str(ws_a / "u_exomartyria"), "--emit-valid-zxr", str(zdir / "src.c"), str(zdir / "ok.zxr")], check=True, capture_output=True, timeout=STAGE_TIMEOUTS["zxr"])
        ok_raw = (zdir / "ok.zxr").read_text()
        schema = json.loads((ws_a / f"{qsub}/ZXR_V2_JSON_SCHEMA.json").read_text())
        val = jsonschema.Draft202012Validator(schema)

        def eval_zxr(cid, expected, mutator):
            p = zdir / f"{cid}.zxr"
            if isinstance(mutator, str):
                p.write_text(mutator)
                try:
                    val.validate(json.loads(mutator))
                    py_ok = True
                except Exception:
                    py_ok = False
            else:
                doc = json.loads(ok_raw)
                mutator(doc)
                p.write_text(json.dumps(doc))
                try:
                    val.validate(doc)
                    py_ok = True
                except Exception:
                    py_ok = False
            c_ok = (subprocess.run([str(ws_a / "u_exomartyria"), "--check-zxr", str(p)], capture_output=True, timeout=STAGE_TIMEOUTS["zxr"]).returncode == 0)
            return {"id": cid, "expected": expected, "native_c": c_ok, "jsonschema_2020_12": py_ok, "agreed": (c_ok == py_ok == expected)}

        zxr_cases = [
            eval_zxr("01_valid_baseline", True, lambda d: None),
            eval_zxr("02_wrong_version", False, lambda d: d.__setitem__("zxr_version", "1.0.0")),
            eval_zxr("03_epoch_zero", False, lambda d: d.__setitem__("deterministic_epoch", 0)),
            eval_zxr("04_evidence_complete_string", False, lambda d: d.__setitem__("evidence_complete", "true")),
            eval_zxr("05_evidence_complete_false", False, lambda d: d.__setitem__("evidence_complete", False)),
            eval_zxr("06_spoofed_top_authority", False, lambda d: d.__setitem__("proof_authority", "external_lean_verified_proof")),
            eval_zxr("07_spoofed_proof_authority", False, lambda d: d["proofs"][0].__setitem__("authority", "external_proof")),
            eval_zxr("08_events_dropped_1", False, lambda d: d.__setitem__("events_dropped", 1)),
            eval_zxr("09_proofs_dropped_1", False, lambda d: d.__setitem__("proofs_dropped", 1)),
            eval_zxr("10_oom_error_1", False, lambda d: d.__setitem__("oom_error", 1)),
            eval_zxr("11_missing_source_identity", False, lambda d: d.pop("source_identity", None)),
            eval_zxr("12_bad_sha256_hex", False, lambda d: d["source_identity"].__setitem__("sha256", "not_hex")),
            eval_zxr("13_bad_pipeline_hash_fmt", False, lambda d: d["fingerprint"].__setitem__("pass_pipeline_hash", "12345")),
            eval_zxr("14_malformed_trailing_garbage", False, ok_raw + "\nTRAILING_GARBAGE"),
        ]
        (zdir / "src.c").write_text("int f(int a){return a+1;}\n")
        zxr_tamper_rejected = (subprocess.run([str(ws_a / "u_exomartyria"), "--check-zxr", str(zdir / "01_valid_baseline.zxr")], capture_output=True, timeout=STAGE_TIMEOUTS["zxr"]).returncode != 0)
        zxr_ok = (len(zxr_cases) == 14 and all(c["agreed"] for c in zxr_cases) and zxr_tamper_rejected)
        logs.append(f"=== ZXR_14 all_agreed={zxr_ok} tamper_rejected={zxr_tamper_rejected} ===\n")

        # 4. 2-workspace R6 deterministic bootstrap retaining ALL 4 ELFs + assembly files
        def build_r6(ws: pathlib.Path, label: str, run_probes: bool):
            pm = f"{ws}=/build"
            repro_c = [f"-ffile-prefix-map={pm}", f"-fdebug-prefix-map={pm}", f"-Wa,--debug-prefix-map={pm}"]
            obj_dir = ws / "obj_passes"
            obj_dir.mkdir(exist_ok=True)
            pass_objs = []
            for idx, ps in enumerate(passes):
                obj = obj_dir / f"pass_{idx:03d}.o"
                subprocess.run(["gcc"] + core_flags + repro_c + ["-c", ps, "-o", str(obj)], cwd=str(ws), check=True, capture_output=True, timeout=STAGE_TIMEOUTS["compile_c"])
                pass_objs.append(str(obj.relative_to(ws)))

            subprocess.run(["gcc"] + core_flags + repro_c + ["-c", "zcc.c", "-o", "zcc0.o"], cwd=str(ws), check=True, capture_output=True, timeout=STAGE_TIMEOUTS["compile_c"])
            subprocess.run(["gcc", "-no-pie", "-Wl,--build-id=sha1", "zcc0.o"] + pass_objs + ["-o", "zcc0", "-lm", "-ldl"], cwd=str(ws), check=True, capture_output=True, timeout=STAGE_TIMEOUTS["compile_c"])

            probe_info = {}
            if run_probes:
                empty_sts, rep_cnts = {}, {}
                for fkind in ["abi", "layout", "stack"]:
                    pe = subprocess.run(["./zcc0", "-S", f"{qsub}/probe_empty.c", f"--oracle-{fkind}"], cwd=str(ws), capture_output=True, text=True, check=True, timeout=STAGE_TIMEOUTS["zxr"])
                    pr = subprocess.run(["./zcc0", "-S", f"{qsub}/probe_representative.c", f"--oracle-{fkind}"], cwd=str(ws), capture_output=True, text=True, check=True, timeout=STAGE_TIMEOUTS["zxr"])
                    je = json.JSONDecoder().raw_decode(pe.stdout[pe.stdout.find("{"):])[0]
                    jr = json.JSONDecoder().raw_decode(pr.stdout[pr.stdout.find("{"):])[0]
                    empty_sts[fkind] = je.get("status")
                    rep_cnts[fkind] = jr.get("observation_count")
                probe_info = {"empty_statuses": empty_sts, "rep_counts": rep_cnts}

            for prev_bin, asm_out, elf_out in [("zcc0", "zcc1.s", "zcc1"), ("zcc1", "zcc2.s", "zcc2"), ("zcc2", "zcc3.s", "zcc3")]:
                subprocess.run([f"./{prev_bin}", "-DZCC_REAL_TELEMETRY", "-Dmain=zcc_main", "-Iinclude", "-I.", "zcc.c", "-S", "-o", asm_out], cwd=str(ws), check=True, capture_output=True, timeout=STAGE_TIMEOUTS["bootstrap_step"])
                subprocess.run(["gcc", "-no-pie", f"-Wa,--debug-prefix-map={pm}", "-c", asm_out, "-o", "stage.o"], cwd=str(ws), check=True, capture_output=True, timeout=STAGE_TIMEOUTS["bootstrap_step"])
                subprocess.run(["gcc", "-no-pie", "-Wl,--build-id=sha1", "stage.o"] + pass_objs + ["-o", elf_out, "-lm", "-ldl"], cwd=str(ws), check=True, capture_output=True, timeout=STAGE_TIMEOUTS["bootstrap_step"])

            # Retain complete ELF binaries & assembly outputs
            shutil.copy2(ws / "zcc2", artifacts_dir / f"{label}_zcc2")
            shutil.copy2(ws / "zcc3", artifacts_dir / f"{label}_zcc3")
            if label == "wsA":
                shutil.copy2(ws / "zcc2.s", artifacts_dir / "zcc2.s")
                shutil.copy2(ws / "zcc3.s", artifacts_dir / "zcc3.s")

            bid = subprocess.run(["readelf", "-n", "zcc2"], cwd=str(ws), capture_output=True, text=True, check=True, timeout=15).stdout
            dbg = subprocess.run(["readelf", "-p", ".debug_str", "zcc2"], cwd=str(ws), capture_output=True, text=True, check=True, timeout=15).stdout
            return {
                "zcc2_s_bytes": (ws / "zcc2.s").stat().st_size,
                "zcc2_s_sha256": dcv.sha256_file(ws / "zcc2.s"),
                "zcc3_s_sha256": dcv.sha256_file(ws / "zcc3.s"),
                "zcc2_elf_bytes": (ws / "zcc2").stat().st_size,
                "zcc2_elf_sha256": dcv.sha256_file(ws / "zcc2"),
                "zcc3_elf_sha256": dcv.sha256_file(ws / "zcc3"),
                "build_id_note": [l.strip() for l in bid.splitlines() if "Build ID" in l],
                "debug_str_lines": [l.strip() for l in dbg.splitlines() if l.strip()],
                "probes": probe_info,
            }

        ws_b = stage_dir("r8_wsB_bravo_longer_name_")
        boot_a = build_r6(ws_a, "wsA", run_probes=True)
        boot_b = build_r6(ws_b, "wsB", run_probes=False)

        cmp_asm = subprocess.run(["cmp", "zcc2.s", "zcc3.s"], cwd=str(artifacts_dir), timeout=15).returncode
        cmp_elfs = [
            subprocess.run(["cmp", "wsA_zcc2", "wsA_zcc3"], cwd=str(artifacts_dir), timeout=15).returncode,
            subprocess.run(["cmp", "wsB_zcc2", "wsB_zcc3"], cwd=str(artifacts_dir), timeout=15).returncode,
            subprocess.run(["cmp", "wsA_zcc2", "wsB_zcc2"], cwd=str(artifacts_dir), timeout=15).returncode,
        ]
        four_way_elf_ok = (
            all(rc == 0 for rc in cmp_elfs)
            and boot_a["zcc2_elf_sha256"] == boot_a["zcc3_elf_sha256"] == boot_b["zcc2_elf_sha256"] == boot_b["zcc3_elf_sha256"]
        )
        cross_asm_ok = (cmp_asm == 0 and boot_a["zcc2_s_sha256"] == boot_b["zcc2_s_sha256"])
        logs.append(f"=== CROSS_WORKSPACE cmp_asm={cmp_asm} cmp_elfs={cmp_elfs} four_way={four_way_elf_ok} ===\n")

        # Write retained metadata + deterministic tarball in artifacts_dir
        (artifacts_dir / "TOOLCHAIN_INVENTORY.json").write_text(json.dumps(toolchain_inv, indent=2) + "\n", encoding="utf-8")
        (artifacts_dir / "TEST_LOGS.txt").write_text("".join(logs), encoding="utf-8")

        canary = b"ZKAEDI_AKERAIOTES_MCU_CANARY_V1"
        fa, fb = 0, 1
        for _ in range(30):
            fa, fb = fb, fa + fb
        mcu_ok = (zlib.crc32(canary) & 0xFFFFFFFF == 0x4FF80127 and dcv.fnv1a64_py(canary) == 0x9C56587F37A18C19 and fa == 832040)

        deterministic_comp_names = [
            "wsA_zcc2",
            "wsA_zcc3",
            "wsB_zcc2",
            "wsB_zcc3",
            "zcc2.s",
            "zcc3.s",
        ]
        metadata_names = [
            "R8_QUALIFICATION_RECEIPT.json",
            "TEST_LOGS.txt",
            "TOOLCHAIN_INVENTORY.json",
        ]

        receipt = {
            "schema": "polyaletheia.teleiosis.r8_qualification_receipt.v1",
            "governing_rule_version": "1.0.0",
            "baseline_commit": man["baseline_commit_sha"],
            "source_staging_mode": pkg["staging_mode"],
            "candidate_inputs_enforced": len(man["candidate_inputs"]),
            "toolchain": toolchain_inv,
            "computational_archive_members": deterministic_comp_names,
            "variable_metadata_files": metadata_names,
            "layout_29_exact": layout_ok,
            "unit_suites": unit_summaries,
            "zxr_14_all_agreed": zxr_ok,
            "zxr_source_tamper_rejected": zxr_tamper_rejected,
            "probes": boot_a["probes"],
            "mcu_host_kats_ok": mcu_ok,
            "bootstrap_ws_A": {k: v for k, v in boot_a.items() if k != "probes"},
            "bootstrap_ws_B": {k: v for k, v in boot_b.items() if k != "probes"},
            "cross_workspace_asm_identity": cross_asm_ok,
            "four_way_exact_elf_identity": four_way_elf_ok,
        }
        (artifacts_dir / "R8_QUALIFICATION_RECEIPT.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

        # Build deterministic sorted tarball of ONLY deterministic computational artifacts (R8-04) BEFORE SHA256SUMS
        tar_path = artifacts_dir / "ZCC_TELEIOSIS_R8_COMPUTATIONAL_ARTIFACTS.tar"
        tgz_path = artifacts_dir / "ZCC_TELEIOSIS_R8_COMPUTATIONAL_ARTIFACTS.tar.gz"
        subprocess.run(
            ["tar", "--sort=name", "--mtime=UTC 1970-01-01", "--owner=0", "--group=0", "--numeric-owner",
             "-cf", str(tar_path)] + deterministic_comp_names,
            cwd=str(artifacts_dir), check=True, timeout=60
        )
        with tar_path.open("rb") as tf, tgz_path.open("wb") as gz_out:
            subprocess.run(["gzip", "-n", "-c"], stdin=tf, stdout=gz_out, check=True, timeout=60)
        tar_path.unlink()

        all_art_names = sorted(deterministic_comp_names + metadata_names + ["ZCC_TELEIOSIS_R8_COMPUTATIONAL_ARTIFACTS.tar.gz"])
        art_manifest = {name: {"sha256": dcv.sha256_file(artifacts_dir / name), "bytes": (artifacts_dir / name).stat().st_size} for name in all_art_names}
        (artifacts_dir / "SHA256SUMS").write_text(
            "\n".join(f"{art_manifest[n]['sha256']}  {n}" for n in all_art_names) + "\n",
            encoding="utf-8"
        )

        # If running in temp WSL bridge (out_dir was None), return lightweight manifests + optional export
        if pkg.get("return_artifacts_b64"):
            for fn in all_art_names + ["SHA256SUMS"]:
                retained_b64[fn] = base64.b64encode((artifacts_dir / fn).read_bytes()).decode("ascii")
    finally:
        cleanup_errs = []
        for d in created_dirs:
            try:
                if d.exists():
                    shutil.rmtree(d)
                cleanup_report[str(d)] = not d.exists()
                if d.exists():
                    cleanup_errs.append(str(d))
            except Exception as exc:
                cleanup_report[str(d)] = f"ERROR: {exc}"
                cleanup_errs.append(str(d))

    cleanup_verified = (len(created_dirs) >= 2 and all(v is True for v in cleanup_report.values()) and len(cleanup_errs) == 0)
    verdict = "PASS" if (layout_ok and unit_all_ok and zxr_ok and cross_asm_ok and four_way_elf_ok and cleanup_verified) else "FAIL"
    return {
        "verdict": verdict,
        "receipt": receipt,
        "artifact_manifest": art_manifest,
        "cleanup_verified": cleanup_verified,
        "cleanup_report": cleanup_report,
        "retained_b64": retained_b64,
    }


def main() -> int:
    out_dir = None
    if "--out-dir" in sys.argv:
        idx = sys.argv.index("--out-dir")
        if idx + 1 >= len(sys.argv):
            print("Missing --out-dir value", file=sys.stderr)
            return 1
        out_dir = pathlib.Path(sys.argv[idx + 1]).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)

    man = json.loads((QUAL_DIR / "CANDIDATE_MANIFEST.json").read_text(encoding="utf-8"))
    staging_mode, raw_files, errs = dcv.collect_candidate_files(REPO_ROOT, man)
    if errs:
        print(json.dumps({"verdict": "FAIL", "errors": errs}, indent=2))
        return 1

    pkg = {
        "manifest": man,
        "staging_mode": staging_mode,
        "files": {rel: base64.b64encode(raw).decode("ascii") for rel, raw in raw_files.items()},
        "return_artifacts_b64": (platform.system() == "Windows" and out_dir is not None),
    }

    if platform.system() == "Windows":
        # Bridge cleanly into WSL without /mnt/h access
        self_src = THIS_DIR.joinpath("run_r8_sphragis_qualification.py").read_text(encoding="utf-8")
        dcv_src = QUAL_DIR.joinpath("DIKASTES_CANDIDATE_VERIFIER.py").read_text(encoding="utf-8")
        marker = chr(10) + "def " + "main() -> int:"
        dcv_head = dcv_src.split(marker)[0]
        self_head = self_src.split("import DIKASTES_CANDIDATE_VERIFIER as dcv")[1].split(marker)[0]
        bridge = (
            "import types, sys, json, hashlib, base64, importlib.metadata, pathlib, platform, shutil, subprocess, tempfile, zlib\n"
            + "dcv = types.ModuleType('DIKASTES_CANDIDATE_VERIFIER')\n"
            + f"exec({repr(dcv_head)}, dcv.__dict__)\n"
            + "STAGE_TIMEOUTS = dcv.STAGE_TIMEOUTS_SEC\n"
            + self_head
            + "\nres = execute_r8_linux_worker(json.loads(sys.stdin.read()), None)\n"
            + "print(json.dumps(res))\n"
            + "sys.exit(0 if res.get('verdict') == 'PASS' else 1)\n"
        )
        drv_b64 = base64.b64encode(bridge.encode("utf-8")).decode("ascii")
        boot = "import base64, sys; exec(compile(base64.b64decode(sys.stdin.readline()), '<r8_worker>', 'exec'))"
        proc = subprocess.run(
            ["wsl", "python3", "-c", boot],
            input=drv_b64 + "\n" + json.dumps(pkg), text=True, capture_output=True, timeout=420
        )
        if proc.returncode != 0:
            print(json.dumps({"verdict": "FAIL", "stdout": proc.stdout[:1500], "stderr": proc.stderr[:1500]}, indent=2))
            return 1
        res = json.loads(proc.stdout)
        if out_dir is not None and res.get("retained_b64"):
            for fn, b64 in res["retained_b64"].items():
                (out_dir / fn).write_bytes(base64.b64decode(b64))
        res.pop("retained_b64", None)
    else:
        res = execute_r8_linux_worker(pkg, out_dir=out_dir)
        res.pop("retained_b64", None)

    print(json.dumps(res, indent=2))
    return 0 if res.get("verdict") == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
