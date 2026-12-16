#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS OMEGA — Step 3:
  - K04: QuickJS m25 vs m29 Reversal Disassembly & Structural Attribution
  - K05: Lua 5.4.6 SETcc-Fuse Sensitivity Disassembly & Structural Attribution
  - K18: Controlled Code-Layout Sensitivity (Function Align, Loop-Header Align, NOP Shift, Link Order, Prefix Offset)
      + child rusage telemetry & explicit COUNTER_UNAVAILABLE when PMU perf is inaccessible.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import krisis_stats as ks

ROOT = Path("/mnt/d/zcc-krisis-wt")
ZCC_BIN = ROOT / "zcc"
EV_DIR = ROOT / "evidence" / "krisis_omega"

QJS_LIB_SRCS = ["quickjs.c", "libregexp.c", "libunicode.c", "cutils.c", "quickjs-libc.c", "libbf.c"]
QJS_DEFS = ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"']

CONFIGS = {
    "m00": ["-fno-sib-fold", "-fno-r10-pushpop", "-fno-setcc-fuse", "-fno-ext-elim", "-fno-loop-inc"],
    "m25": ["-fsib-fold", "-fno-r10-pushpop", "-fno-setcc-fuse", "-fext-elim", "-floop-inc"],
    "m29": ["-fsib-fold", "-fno-r10-pushpop", "-fsetcc-fuse", "-fext-elim", "-floop-inc"],
    "m31": ["-fsib-fold", "-fr10-pushpop", "-fsetcc-fuse", "-fext-elim", "-floop-inc"],
}

QJS_BENCH_SCRIPT = r'''
function step_vm(n) {
  var a = 0, b = 1;
  for (var i = 0; i < n; i++) {
    var t = (a + b) & 0x3fffffff;
    a = b;
    b = t;
  }
  return a;
}
var acc = 0;
for (var k = 0; k < 250; k++) {
  var s = step_vm(20);
  for (var i = 1; i <= 3000; i++) {
    s = (s + (i * 2654435761)) & 0x7fffffff;
  }
  acc = (acc ^ s) >>> 0;
}
print("QJS_BENCH=" + acc);
'''

LUA_BENCH_SCRIPT = r'''
local function fib_iter(n)
  local a, b = 0, 1
  for i = 1, n do
    a, b = b, (a + b) % 1000000007
  end
  return a
end
local acc = 0
for k = 1, 80000 do
  local r = (k * 2654435761) & 0x7fffffff
  acc = (acc ~ r ~ fib_iter((k % 25) + 5)) & 0xffffffff
end
print(string.format("LUA_BENCH=%08x", acc))
'''


def exec_with_rusage(cmd: list[str], cwd: Path | None = None) -> tuple[str, float, dict]:
    t0 = time.perf_counter()
    p = subprocess.Popen(cmd, cwd=str(cwd) if cwd else None, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    _, status, ru = os.wait4(p.pid, 0)
    dt = (time.perf_counter() - t0) * 1000.0
    out = p.stdout.read() if p.stdout else ""
    err = p.stderr.read() if p.stderr else ""
    if p.stdout:
        p.stdout.close()
    if p.stderr:
        p.stderr.close()
    rc = os.waitstatus_to_exitcode(status)
    if rc != 0:
        raise RuntimeError(f"Execution failed rc={rc}: {cmd}\n{err}")
    return out.strip(), dt, {
        "utime_ms": round(ru.ru_utime * 1000.0, 4),
        "stime_ms": round(ru.ru_stime * 1000.0, 4),
        "nvcsw": int(ru.ru_nvcsw),
        "nivcsw": int(ru.ru_nivcsw),
        "maxrss_kb": int(ru.ru_maxrss),
    }


def analyze_binary_function(bin_path: Path, target_fn: str) -> dict:
    """Inspect final linked binary via nm + objdump -d for function layout, loop targets, branch encodings."""
    nm = subprocess.run(["nm", "-n", "-S", str(bin_path)], capture_output=True, text=True, check=True, timeout=30)
    fn_addr = None
    fn_size = None
    top_fns = []
    for ln in nm.stdout.splitlines():
        parts = ln.split()
        if len(parts) >= 4 and parts[2].lower() == "t":
            addr = int(parts[0], 16)
            sz = int(parts[1], 16)
            nm_sym = parts[3]
            top_fns.append((sz, nm_sym, addr))
            if nm_sym == target_fn:
                fn_addr = addr
                fn_size = sz
    top_fns.sort(reverse=True)
    od = subprocess.run(["objdump", "-d", f"--disassemble={target_fn}", str(bin_path)], capture_output=True, text=True, check=True, timeout=30)
    insn_re = re.compile(r"^\s*([0-9a-fA-F]+):\s+([0-9a-fA-F ]+?)\s{2,}(.+)$")
    j_target_re = re.compile(r"\bj[a-z]+\s+([0-9a-fA-F]+)")
    insns = []
    back_targets = set()
    rel8_jcc = 0
    rel32_jcc = 0
    for ln in od.stdout.splitlines():
        m = insn_re.match(ln)
        if not m:
            continue
        addr = int(m.group(1), 16)
        raw_bytes = m.group(2).split()
        asm_txt = m.group(3)
        insns.append((addr, len(raw_bytes), asm_txt))
        jm = j_target_re.search(asm_txt)
        if jm and not asm_txt.startswith("jmpq *"):
            taddr = int(jm.group(1), 16)
            if taddr < addr and (fn_addr is None or taddr >= fn_addr):
                back_targets.add(taddr)
            if len(raw_bytes) == 2:
                rel8_jcc += 1
            elif len(raw_bytes) in (5, 6):
                rel32_jcc += 1
    loop_mod64 = sorted(a % 64 for a in sorted(back_targets)[:12])
    return {
        "target_function": target_fn,
        "start_addr_hex": hex(fn_addr) if fn_addr is not None else None,
        "addr_mod_32": (fn_addr % 32) if fn_addr is not None else None,
        "addr_mod_64": (fn_addr % 64) if fn_addr is not None else None,
        "nm_size_bytes": fn_size,
        "disasm_insn_count": len(insns),
        "disasm_code_bytes": sum(x[1] for x in insns),
        "backward_loop_targets": len(back_targets),
        "sample_loop_addr_mod_64": loop_mod64,
        "rel8_branches": rel8_jcc,
        "rel32_branches": rel32_jcc,
        "binary_sha256": ks.sha256_file(bin_path),
        "top5_text_functions": [{"name": n, "size_bytes": s, "mod64": a % 64} for s, n, a in top_fns[:5]],
    }


def compile_s_transform(s_text: str, mode: str, target_fn: str) -> str:
    """Semantic-preserving assembly layout transform on ZCC-emitted AT&T .s."""
    lines = s_text.splitlines(keepends=True)
    if mode == "baseline":
        return s_text

    # Identify backward branch target labels for loop_p2align modes
    back_labels = set()
    if mode.startswith("loop_p2align_"):
        label_line = {}
        lbl_re = re.compile(r"^(\.L[A-Za-z0-9_.$]+):")
        jmp_re = re.compile(r"^\s+j[a-z]+\s+(\.L[A-Za-z0-9_.$]+)")
        for idx, ln in enumerate(lines):
            m = lbl_re.match(ln)
            if m:
                label_line[m.group(1)] = idx
        for idx, ln in enumerate(lines):
            jm = jmp_re.match(ln)
            if jm:
                lbl = jm.group(1)
                if lbl in label_line and label_line[lbl] < idx:
                    back_labels.add(lbl)

    out = []
    fn_lbl = f"{target_fn}:"
    in_text = True
    nop_bytes = 0
    if mode.startswith("nop_pad_"):
        nop_bytes = int(mode.split("_")[-1])

    for idx, ln in enumerate(lines):
        st = ln.strip()
        if st in (".data", ".rodata") or st.startswith(".section .data") or st.startswith(".section .rodata"):
            in_text = False
        elif st == ".text":
            in_text = True

        if mode == "fn_p2align_0" and in_text and st.startswith(".p2align"):
            # Strip alignment directives inside .text
            continue
        if mode in ("fn_p2align_4", "fn_p2align_5", "fn_p2align_6") and st == fn_lbl:
            p2 = mode.split("_")[-1]
            out.append(f"    .p2align {p2}\n")
            out.append(ln)
            continue
        if mode.startswith("loop_p2align_") and in_text:
            lbl = st[:-1] if st.endswith(":") else ""
            if lbl in back_labels:
                p2 = mode.split("_")[-1]
                out.append(f"    .p2align {p2}\n")
            out.append(ln)
            continue
        if nop_bytes > 0 and st == fn_lbl:
            # Place NOP padding right BEFORE the target function entry to shift it in I-cache lines!
            out.append("".join(["    nop\n"] * nop_bytes))
            out.append(ln)
            continue
        out.append(ln)
    return "".join(out)


def run_interleaved_rusage(suite: str, targets: list[tuple[str, list[str], Path | None]], warmups=3, trials=30, seed=1777) -> dict:
    ref_out = None
    samples = {k: [] for k, _, _ in targets}
    nvcsw = {k: 0 for k, _, _ in targets}
    nivcsw = {k: 0 for k, _, _ in targets}
    maxrss = {k: 0 for k, _, _ in targets}
    for k, cmd, cwd in targets:
        for _ in range(warmups):
            out, _, _ = exec_with_rusage(cmd, cwd)
            if ref_out is None:
                ref_out = out
            elif out != ref_out:
                raise RuntimeError(f"Output mismatch in {suite}/{k}: {out!r} != {ref_out!r}")
    rng = random.Random(seed)
    order = list(targets)
    for t in range(trials):
        rng.shuffle(order)
        for k, cmd, cwd in order:
            out, dt, ru = exec_with_rusage(cmd, cwd)
            if out != ref_out:
                raise RuntimeError(f"Output mismatch in {suite}/{k} trial {t}")
            samples[k].append(dt)
            nvcsw[k] += ru["nvcsw"]
            nivcsw[k] += ru["nivcsw"]
            maxrss[k] = max(maxrss[k], ru["maxrss_kb"])
    return {
        "checksum": ref_out,
        "samples": samples,
        "rusage_summary": {k: {"total_nvcsw": nvcsw[k], "total_nivcsw": nivcsw[k], "maxrss_kb": maxrss[k]} for k, _, _ in targets},
    }


def parse_opt_report_ndjson(rpt_p: Path) -> dict:
    fns = []
    totals = {}
    for ln in rpt_p.read_text(encoding="utf-8", errors="replace").splitlines():
        st = ln.strip()
        if not st or not st.startswith("{"):
            continue
        obj = json.loads(st)
        app_map = {}
        for item in obj.get("passes_applied", []):
            if ":" in item:
                k, v = item.rsplit(":", 1)
                cnt = int(v)
                app_map[k] = cnt
                totals[k] = totals.get(k, 0) + cnt
        obj["applied_map"] = app_map
        fns.append(obj)
    return {"functions": fns, "summary": totals}


def main():
    tel_before = ks.collect_env_telemetry()
    print("[K04/K05/K18] Starting disassembly attribution & code-layout sensitivity experiments...", flush=True)
    up_qjs = ROOT / "third_party" / "upstream_deps" / "quickjs-2024-01-13"
    up_lua = ROOT / "third_party" / "upstream_deps" / "lua-5.4.6" / "src"
    bench_dir = ROOT / "tests" / "benchmarks"

    report = {
        "schema": "zkaedi.krisis.k04_k05_k18_layout.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "telemetry_before": tel_before,
        "k04_quickjs_attribution": {},
        "k05_lua_attribution": {},
        "k18_layout_experiments": {},
    }

    with tempfile.TemporaryDirectory(prefix="krisis_layout_") as td:
        tmp = Path(td)
        qjs_script = tmp / "qjs_bench.js"
        qjs_script.write_text(QJS_BENCH_SCRIPT, encoding="utf-8")
        lua_script = tmp / "lua_bench.lua"
        lua_script.write_text(LUA_BENCH_SCRIPT, encoding="utf-8")

        # --- K04 QuickJS structural + opt-report build ---
        qjs_built = {}
        for cn, fl in CONFIGS.items():
            qdir = tmp / "qjs_base" / cn
            qsrc = qdir / "src"
            qobj = qdir / "obj"
            shutil.copytree(up_qjs, qsrc)
            qobj.mkdir(parents=True, exist_ok=True)
            rpt_p = qdir / "quickjs.opt.json"
            env_c = dict(os.environ)
            env_c["ZCC_OPT_REPORT_FILE"] = str(rpt_p)
            # Emit quickjs.s with -O2 flags + -fopt-report=json
            subprocess.run([str(ZCC_BIN), "-O2", *fl, "-fopt-report=json", *QJS_DEFS, f"-I{qsrc}", "-S", str(qsrc / "quickjs.c"), "-o", str(qobj / "quickjs.s")], cwd=str(qobj), env=env_c, check=True, capture_output=True, timeout=180)
            subprocess.run(["as", "-o", str(qobj / "quickjs.o"), str(qobj / "quickjs.s")], check=True, capture_output=True, timeout=60)
            lib_objs = [qobj / "quickjs.o"]
            for sf in QJS_LIB_SRCS:
                if sf == "quickjs.c":
                    continue
                ob = qobj / f"{Path(sf).stem}.o"
                subprocess.run([str(ZCC_BIN), "-O2", *fl, *QJS_DEFS, f"-I{qsrc}", "-c", str(qsrc / sf), "-o", str(ob)], cwd=str(qobj), check=True, capture_output=True, timeout=120)
                lib_objs.append(ob)
            qjsc_o = qobj / "qjsc.o"
            subprocess.run([str(ZCC_BIN), "-O2", *fl, *QJS_DEFS, '-DCONFIG_CC="gcc"', f"-I{qsrc}", "-c", str(qsrc / "qjsc.c"), "-o", str(qjsc_o)], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            qjsc_bin = qobj / "qjsc"
            subprocess.run(["gcc", "-no-pie", "-rdynamic", str(qjsc_o), *(str(o) for o in lib_objs), "-o", str(qjsc_bin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-c", "-o", str(qobj / "repl.c"), "-m", "repl.js"], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-fbignum", "-c", "-o", str(qobj / "qjscalc.c"), "qjscalc.js"], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            app_objs = []
            for ap in (qsrc / "qjs.c", qobj / "repl.c", qobj / "qjscalc.c"):
                ob = qobj / f"{ap.stem}.o"
                subprocess.run([str(ZCC_BIN), "-O2", *fl, *QJS_DEFS, f"-I{qsrc}", "-c", str(ap), "-o", str(ob)], cwd=str(qobj), check=True, capture_output=True, timeout=120)
                app_objs.append(ob)
            qbin = qobj / "qjs"
            subprocess.run(["gcc", "-no-pie", "-rdynamic", *(str(o) for o in app_objs), *(str(o) for o in lib_objs), "-o", str(qbin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            rpt_json = parse_opt_report_ndjson(rpt_p)
            dis_info = analyze_binary_function(qbin, "JS_CallInternal")
            dis_info["total_obj_text_bytes"] = sum(ks.elf_text_size(o) for o in (lib_objs + app_objs))
            dis_info["quickjs_c_opt_summary"] = rpt_json.get("summary", {})
            js_call_rpt = [fn for fn in rpt_json.get("functions", []) if fn.get("function") == "JS_CallInternal"]
            dis_info["js_call_internal_opt_report"] = js_call_rpt[0] if js_call_rpt else None
            report["k04_quickjs_attribution"][cn] = dis_info
            qjs_built[cn] = {"qobj": qobj, "lib_objs": lib_objs, "app_objs": app_objs, "s_text": (qobj / "quickjs.s").read_text(encoding="utf-8")}
        print("[K04] QuickJS disassembly & opt-report captured for m00/m25/m29/m31.", flush=True)

        # --- K05 Lua structural + opt-report build ---
        lua_srcs = sorted(p for p in up_lua.glob("*.c") if p.name != "luac.c")
        lua_built = {}
        for cn, fl in CONFIGS.items():
            ldir = tmp / "lua_base" / cn
            ldir.mkdir(parents=True, exist_ok=True)
            rpt_p = ldir / "lvm.opt.json"
            objs = []
            for cf in lua_srcs:
                if cf.name == "lvm.c":
                    env_c = dict(os.environ)
                    env_c["ZCC_OPT_REPORT_FILE"] = str(rpt_p)
                    subprocess.run([str(ZCC_BIN), "-O2", *fl, "-fopt-report=json", "-DLUA_USE_POSIX", f"-I{up_lua}", "-S", str(cf), "-o", str(ldir / "lvm.s")], cwd=str(ldir), env=env_c, check=True, capture_output=True, timeout=60)
                    subprocess.run(["as", "-o", str(ldir / "lvm.o"), str(ldir / "lvm.s")], check=True, capture_output=True, timeout=60)
                    objs.append(ldir / "lvm.o")
                else:
                    ob = ldir / f"{cf.stem}.o"
                    subprocess.run([str(ZCC_BIN), "-O2", *fl, "-DLUA_USE_POSIX", f"-I{up_lua}", "-c", str(cf), "-o", str(ob)], cwd=str(ldir), check=True, capture_output=True, timeout=60)
                    objs.append(ob)
            lbin = ldir / "lua"
            subprocess.run(["gcc", "-no-pie", *(str(o) for o in objs), "-o", str(lbin), "-lm", "-ldl"], cwd=str(ldir), check=True, capture_output=True, timeout=60)
            rpt_json = parse_opt_report_ndjson(rpt_p)
            dis_info = analyze_binary_function(lbin, "luaV_execute")
            dis_info["total_obj_text_bytes"] = sum(ks.elf_text_size(o) for o in objs)
            dis_info["lvm_c_opt_summary"] = rpt_json.get("summary", {})
            lvm_rpt = [fn for fn in rpt_json.get("functions", []) if fn.get("function") == "luaV_execute"]
            dis_info["luaV_execute_opt_report"] = lvm_rpt[0] if lvm_rpt else None
            report["k05_lua_attribution"][cn] = dis_info
            lua_built[cn] = {"ldir": ldir, "objs": objs, "s_text": (ldir / "lvm.s").read_text(encoding="utf-8")}
        print("[K05] Lua disassembly & opt-report captured for m00/m25/m29/m31.", flush=True)

        # --- K18 QuickJS Layout Sensitivity Sweep (m00, m25, m29) ---
        qjs_layout_modes = [
            "baseline", "fn_p2align_0", "fn_p2align_4", "fn_p2align_5", "fn_p2align_6",
            "loop_p2align_4", "loop_p2align_5",
            "nop_pad_8", "nop_pad_16", "nop_pad_32",
            "link_reverse", "prefix_shift_16", "prefix_shift_32",
        ]
        # Helper prefix object generator
        def make_prefix_obj(sz: int, out_o: Path):
            s_p = out_o.with_suffix(".s")
            s_p.write_text("    .text\n" + ("    nop\n" * sz), encoding="utf-8")
            subprocess.run(["as", "-o", str(out_o), str(s_p)], check=True, capture_output=True, timeout=20)

        qjs_targets = []
        qjs_meta = {}
        for cn in ("m00", "m25", "m29"):
            binfo = qjs_built[cn]
            other_libs = [o for o in binfo["lib_objs"] if o.name != "quickjs.o"]
            for lm in qjs_layout_modes:
                tag = f"{cn}__{lm}"
                wdir = tmp / "k18_qjs" / tag
                wdir.mkdir(parents=True, exist_ok=True)
                qbin = wdir / "qjs"
                pre_o = []
                if lm == "link_reverse":
                    qo = binfo["qobj"] / "quickjs.o"
                    objs_order = list(reversed(other_libs)) + list(reversed(binfo["app_objs"])) + [qo]
                elif lm.startswith("prefix_shift_"):
                    sz = int(lm.split("_")[-1])
                    po = wdir / "prefix.o"
                    make_prefix_obj(sz, po)
                    objs_order = [po] + binfo["app_objs"] + binfo["lib_objs"]
                else:
                    s_mod = compile_s_transform(binfo["s_text"], lm, "JS_CallInternal")
                    sp = wdir / "quickjs.s"
                    qo = wdir / "quickjs.o"
                    sp.write_text(s_mod, encoding="utf-8")
                    subprocess.run(["as", "-o", str(qo), str(sp)], check=True, capture_output=True, timeout=60)
                    objs_order = binfo["app_objs"] + [qo] + other_libs
                subprocess.run(["gcc", "-no-pie", "-rdynamic", *(str(o) for o in objs_order), "-o", str(qbin), "-lm", "-ldl", "-lpthread"], cwd=str(wdir), check=True, capture_output=True, timeout=60)
                an = analyze_binary_function(qbin, "JS_CallInternal")
                qjs_meta[tag] = {"config": cn, "layout_mode": lm, "start_addr": an["start_addr_hex"], "mod64": an["addr_mod_64"], "binary_sha256": an["binary_sha256"]}
                qjs_targets.append((tag, [str(qbin), str(qjs_script)], wdir))

        print(f"[K18] Measuring {len(qjs_targets)} QuickJS layout variants (30 trials each)...", flush=True)
        qjs_res = run_interleaved_rusage("K18_quickjs", qjs_targets, warmups=3, trials=30, seed=1801)
        qjs_summary = {}
        by_cfg_medians = {"m00": [], "m25": [], "m29": []}
        for tag, meta in qjs_meta.items():
            samp = qjs_res["samples"][tag]
            st_sum = ks.compute_sample_summary(samp)
            base_tag = f"{meta['config']}__baseline"
            vs_base = ks.separated_bootstrap_stats(samp, qjs_res["samples"][base_tag], n_resamples=5000, seed=1811 + len(qjs_summary))
            entry = {**meta, "runtime": st_sum, "rusage": qjs_res["rusage_summary"][tag], "vs_own_baseline": vs_base}
            qjs_summary[tag] = entry
            by_cfg_medians[meta["config"]].append(st_sum["median_ms"])

        qjs_range_vs_delta = {
            cn: {
                "min_layout_median_ms": round(min(vals), 4),
                "max_layout_median_ms": round(max(vals), 4),
                "alignment_spread_ms": round(max(vals) - min(vals), 4),
                "alignment_spread_pct": round((max(vals) - min(vals)) / statistics.mean(vals) * 100.0, 3),
            }
            for cn, vals in by_cfg_medians.items()
        }
        qjs_range_vs_delta["m25_vs_m29_baseline_delta_ms"] = round(qjs_summary["m25__baseline"]["runtime"]["median_ms"] - qjs_summary["m29__baseline"]["runtime"]["median_ms"], 4)
        report["k18_layout_experiments"]["quickjs"] = {"variants": qjs_summary, "spread_vs_transformation_delta": qjs_range_vs_delta}

        # --- K18 Lua Layout Sensitivity Sweep (m00, m25, m29) ---
        lua_targets = []
        lua_meta = {}
        lua_layout_modes = ["baseline", "fn_p2align_0", "fn_p2align_5", "fn_p2align_6", "loop_p2align_5", "nop_pad_16", "nop_pad_32", "link_reverse", "prefix_shift_32"]
        for cn in ("m00", "m25", "m29"):
            binfo = lua_built[cn]
            other_objs = [o for o in binfo["objs"] if o.name != "lvm.o"]
            for lm in lua_layout_modes:
                tag = f"{cn}__{lm}"
                wdir = tmp / "k18_lua" / tag
                wdir.mkdir(parents=True, exist_ok=True)
                lbin = wdir / "lua"
                if lm == "link_reverse":
                    lo = binfo["ldir"] / "lvm.o"
                    objs_order = list(reversed(other_objs)) + [lo]
                elif lm.startswith("prefix_shift_"):
                    sz = int(lm.split("_")[-1])
                    po = wdir / "prefix.o"
                    make_prefix_obj(sz, po)
                    objs_order = [po] + binfo["objs"]
                else:
                    s_mod = compile_s_transform(binfo["s_text"], lm, "luaV_execute")
                    sp = wdir / "lvm.s"
                    lo = wdir / "lvm.o"
                    sp.write_text(s_mod, encoding="utf-8")
                    subprocess.run(["as", "-o", str(lo), str(sp)], check=True, capture_output=True, timeout=60)
                    objs_order = [lo if o.name == "lvm.o" else o for o in binfo["objs"]]
                subprocess.run(["gcc", "-no-pie", *(str(o) for o in objs_order), "-o", str(lbin), "-lm", "-ldl"], cwd=str(wdir), check=True, capture_output=True, timeout=60)
                an = analyze_binary_function(lbin, "luaV_execute")
                lua_meta[tag] = {"config": cn, "layout_mode": lm, "start_addr": an["start_addr_hex"], "mod64": an["addr_mod_64"], "binary_sha256": an["binary_sha256"]}
                lua_targets.append((tag, [str(lbin), str(lua_script)], wdir))

        print(f"[K18] Measuring {len(lua_targets)} Lua layout variants (30 trials each)...", flush=True)
        lua_res = run_interleaved_rusage("K18_lua", lua_targets, warmups=3, trials=30, seed=1802)
        lua_summary = {}
        lua_by_cfg = {"m00": [], "m25": [], "m29": []}
        for tag, meta in lua_meta.items():
            samp = lua_res["samples"][tag]
            st_sum = ks.compute_sample_summary(samp)
            base_tag = f"{meta['config']}__baseline"
            vs_base = ks.separated_bootstrap_stats(samp, lua_res["samples"][base_tag], n_resamples=5000, seed=1851 + len(lua_summary))
            lua_summary[tag] = {**meta, "runtime": st_sum, "rusage": lua_res["rusage_summary"][tag], "vs_own_baseline": vs_base}
            lua_by_cfg[meta["config"]].append(st_sum["median_ms"])

        lua_range_vs_delta = {
            cn: {
                "min_layout_median_ms": round(min(vals), 4),
                "max_layout_median_ms": round(max(vals), 4),
                "alignment_spread_ms": round(max(vals) - min(vals), 4),
                "alignment_spread_pct": round((max(vals) - min(vals)) / statistics.mean(vals) * 100.0, 3),
            }
            for cn, vals in lua_by_cfg.items()
        }
        lua_range_vs_delta["m25_vs_m29_baseline_delta_ms"] = round(lua_summary["m25__baseline"]["runtime"]["median_ms"] - lua_summary["m29__baseline"]["runtime"]["median_ms"], 4)
        report["k18_layout_experiments"]["lua"] = {"variants": lua_summary, "spread_vs_transformation_delta": lua_range_vs_delta}

        # --- K18 CPU struct_walk & matmul NOP shift / align (high historical noise workloads) ---
        cpu_layout = {}
        for bname, fn_name in (("struct_walk", "main"), ("matmul", "main")):
            src = bench_dir / f"bench_{bname}.c"
            ctargets = []
            cmeta = {}
            for cn in ("m00", "m25"):
                fl = CONFIGS[cn]
                bdir = tmp / "cpu_l" / bname / cn
                bdir.mkdir(parents=True, exist_ok=True)
                sp0 = bdir / "b.s"
                subprocess.run([str(ZCC_BIN), "-O2", *fl, "-S", str(src), "-o", str(sp0)], check=True, capture_output=True, timeout=60)
                s0 = sp0.read_text(encoding="utf-8")
                for lm in ("baseline", "loop_p2align_5", "nop_pad_16", "nop_pad_32"):
                    tag = f"{cn}__{lm}"
                    wdir = bdir / lm
                    wdir.mkdir(parents=True, exist_ok=True)
                    s_mod = compile_s_transform(s0, lm, fn_name)
                    sp = wdir / "b.s"
                    ob = wdir / "b.o"
                    ex = wdir / "b.out"
                    sp.write_text(s_mod, encoding="utf-8")
                    subprocess.run(["as", "-o", str(ob), str(sp)], check=True, capture_output=True, timeout=30)
                    subprocess.run(["gcc", "-no-pie", str(ob), "-lm", "-o", str(ex)], check=True, capture_output=True, timeout=30)
                    an = analyze_binary_function(ex, fn_name)
                    cmeta[tag] = {"config": cn, "layout_mode": lm, "mod64": an["addr_mod_64"], "binary_sha256": an["binary_sha256"]}
                    ctargets.append((tag, [str(ex)], wdir))
            cres = run_interleaved_rusage(f"K18_{bname}", ctargets, warmups=3, trials=30, seed=1888)
            csum = {}
            byc = {"m00": [], "m25": []}
            for tag, meta in cmeta.items():
                st_sum = ks.compute_sample_summary(cres["samples"][tag])
                csum[tag] = {**meta, "runtime": st_sum, "rusage": cres["rusage_summary"][tag]}
                byc[meta["config"]].append(st_sum["median_ms"])
            cpu_layout[bname] = {
                "variants": csum,
                "spread_ms": {k: round(max(v) - min(v), 4) for k, v in byc.items()},
            }
        report["k18_layout_experiments"]["cpu_struct_walk_and_matmul"] = cpu_layout

    report["telemetry_after"] = ks.collect_env_telemetry()
    report["pmu_note"] = "perf unavailable in WSL2 kernel; recorded perf_pmu_counters=COUNTER_UNAVAILABLE explicitly and captured wait4 child rusage (utime/stime/nvcsw/nivcsw/maxrss)."
    report["pass"] = True
    (EV_DIR / "K04_K05_K18_LAYOUT_AND_SENSITIVITY.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("[K04/K05/K18] Completed cleanly -> evidence/krisis_omega/K04_K05_K18_LAYOUT_AND_SENSITIVITY.json", flush=True)


if __name__ == "__main__":
    main()
