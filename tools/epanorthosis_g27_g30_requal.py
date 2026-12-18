#!/home/ZKAEDI/.venv/bin/python
"""
EPANORTHOSIS OMEGA — Gates G27, G28, G29, G30:
  - G27: Cross-platform / System V AMD64 ABI Requalification (5,500 cross-TU cases + threading ABI + NC)
  - G28: Metamorphic & Mutation Testing (10,000 pairs across 10 families incl. FP logical identities + 2 NCs)
  - G29: Seven-Backend Requalification on EPANORTHOSIS zcc
  - G30: Strict Builds (GCC 15 & Clang 21 0 warnings), 5-mode Stage 2==3==4, Wheeler DDC, gate.sh & selfhost-sovereign
Zero Python assert statements (-O -B safe). Progress heartbeats <= 20s.
"""
from __future__ import annotations

import concurrent.futures
import datetime
import hashlib
import json
import os
import random
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

EPAN = Path("/mnt/d/zcc-epanorthosis-wt")
ZCC = EPAN / "zcc"
EV_DIR = EPAN / "evidence" / "epanorthosis_omega"
ZCC_GCC = Path("/tmp/epan_zcc_gcc")
ZCC_CLANG = Path("/tmp/epan_zcc_clang")

import sys
sys.path.insert(0, str(EPAN / "tools"))
import henosis_g11_abi_5000 as g11_mod

NODE_BIN = shutil.which("node") or "/home/ZKAEDI/.local/bin/node"
WASMTIME_BIN = shutil.which("wasmtime") or "/home/ZKAEDI/.wasmtime/bin/wasmtime"
CMD_EXE = "/mnt/c/Windows/System32/cmd.exe"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


# ===========================================================================
# G27: 5,500 Cross-TU ABI + Threading ABI
# ===========================================================================
def run_abi_pair_epan(args: tuple[int, int, int, str, str, str]) -> dict:
    bid, n_cases, seed, caller_cc, callee_cc, td_str = args
    td = Path(td_str) / f"abi_{bid}_{caller_cc}_{callee_cc}"
    td.mkdir(parents=True, exist_ok=True)
    h_s, c_s, m_s = g11_mod.gen_abi_batch(bid, n_cases, random.Random(seed))
    (td / "abi_b.h").write_text(h_s, encoding="utf-8")
    (td / "callee.c").write_text(c_s, encoding="utf-8")
    (td / "caller.c").write_text(m_s, encoding="utf-8")

    def comp(cc: str, src: str, obj: str):
        if cc == "zcc":
            return subprocess.run([str(ZCC), "-O2", "-c", src, "-o", obj], cwd=str(td), capture_output=True, text=True, timeout=60)
        return subprocess.run([cc, "-O2", "-w", "-c", src, "-o", obj], cwd=str(td), capture_output=True, text=True, timeout=60)

    try:
        rg1 = comp("gcc", "callee.c", "g_cal.o")
        rg2 = comp("gcc", "caller.c", "g_mas.o")
        if rg1.returncode != 0 or rg2.returncode != 0:
            return {"batch": bid, "count": n_cases, "pass": False, "err": "gcc compile fail"}
        subprocess.run(["gcc", "-no-pie", "g_cal.o", "g_mas.o", "-o", "g_bin"], cwd=str(td), check=True, capture_output=True, timeout=30)
        og = subprocess.run([str(td / "g_bin")], capture_output=True, text=True, check=True, timeout=20).stdout.strip()

        rc1 = comp(callee_cc, "callee.c", "c_cal.o")
        rc2 = comp(caller_cc, "caller.c", "c_mas.o")
        if rc1.returncode != 0 or rc2.returncode != 0:
            return {"batch": bid, "count": n_cases, "pass": False, "err": (rc1.stderr + rc2.stderr)[-400:]}
        subprocess.run(["gcc", "-no-pie", "c_cal.o", "c_mas.o", "-o", "c_bin"], cwd=str(td), check=True, capture_output=True, timeout=30)
        oc = subprocess.run([str(td / "c_bin")], capture_output=True, text=True, check=True, timeout=20).stdout.strip()
        return {"batch": bid, "count": n_cases, "pair": f"{caller_cc}->{callee_cc}", "pass": (og == oc)}
    except Exception as e:
        return {"batch": bid, "count": n_cases, "pass": False, "err": str(e)[:300]}


def run_g27(zsha: str) -> dict:
    t0 = time.monotonic()
    print("[G27:1/3] Running tools/test_cross_tu_abi_interop.py, tests/test_abi.c & cross-TU pthread ABI...", flush=True)
    r_ctu = subprocess.run(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", "tools/test_cross_tu_abi_interop.py", "./zcc"], cwd=str(EPAN), capture_output=True, text=True, timeout=120)

    with tempfile.TemporaryDirectory(prefix="epan_g27_") as td_s:
        td = Path(td_s)
        r_ta_c = subprocess.run([str(ZCC), "-O2", "tests/test_abi.c", "-o", str(td / "test_abi")], cwd=str(EPAN), capture_output=True, text=True, timeout=60)
        r_ta_e = subprocess.run([str(td / "test_abi")], capture_output=True, text=True, timeout=20) if r_ta_c.returncode == 0 else None

        # Cross-TU pthread_mutexattr_t + pthread_mutex_t ABI parity
        (td / "pth_lib.c").write_text(
            "#include <pthread.h>\n"
            "#include <stddef.h>\n"
            "int init_rec(pthread_mutex_t *m, pthread_mutexattr_t *a) {\n"
            "    if (pthread_mutexattr_init(a) != 0) return -1;\n"
            "    if (pthread_mutexattr_settype(a, PTHREAD_MUTEX_RECURSIVE) != 0) return -2;\n"
            "    return pthread_mutex_init(m, a);\n"
            "}\n",
            encoding="utf-8",
        )
        (td / "pth_main.c").write_text(
            "#include <pthread.h>\n"
            "#include <stdio.h>\n"
            "int init_rec(pthread_mutex_t *m, pthread_mutexattr_t *a);\n"
            "int main(void) {\n"
            "    pthread_mutex_t m; pthread_mutexattr_t a;\n"
            "    if (init_rec(&m, &a) != 0) return 1;\n"
            "    pthread_mutex_lock(&m); pthread_mutex_lock(&m);\n"
            "    pthread_mutex_unlock(&m); pthread_mutex_unlock(&m);\n"
            "    pthread_mutex_destroy(&m); pthread_mutexattr_destroy(&a);\n"
            '    puts("PTH_CROSS_OK"); return 0;\n'
            "}\n",
            encoding="utf-8",
        )
        pth_both_ok = True
        for tag, lib_cc, main_cc in [("zcc_to_gcc", ZCC, "gcc"), ("gcc_to_zcc", "gcc", ZCC)]:
            rl = subprocess.run([str(lib_cc), f"-I{EPAN / 'include'}", "-O2", "-c", str(td / "pth_lib.c"), "-o", str(td / f"l_{tag}.o")], cwd=str(td), capture_output=True, text=True)
            rm = subprocess.run([str(main_cc), f"-I{EPAN / 'include'}", "-O2", "-c", str(td / "pth_main.c"), "-o", str(td / f"m_{tag}.o")], cwd=str(td), capture_output=True, text=True)
            rlnk = subprocess.run(["gcc", "-no-pie", str(td / f"l_{tag}.o"), str(td / f"m_{tag}.o"), "-lpthread", "-o", str(td / f"p_{tag}")], cwd=str(td), capture_output=True, text=True) if (rl.returncode == 0 and rm.returncode == 0) else None
            rex = subprocess.run([str(td / f"p_{tag}")], capture_output=True, text=True) if (rlnk and rlnk.returncode == 0) else None
            if not (rex and rex.returncode == 0 and "PTH_CROSS_OK" in rex.stdout):
                pth_both_ok = False

        # 5,500 cross-TU SysV AMD64 ABI checks
        tasks = []
        for i in range(50):
            tasks.append((i, 50, 10000 + i, "gcc", "zcc", td_s))
            tasks.append((100 + i, 50, 20000 + i, "zcc", "gcc", td_s))
        for i in range(5):
            tasks.append((200 + i, 50, 30000 + i, "clang", "zcc", td_s))
            tasks.append((300 + i, 50, 40000 + i, "zcc", "clang", td_s))

        print(f"[G27:2/3] Executing {sum(t[1] for t in tasks)} cross-TU SysV AMD64 ABI cases...", flush=True)
        workers = min(8, os.cpu_count() or 4)
        passed = 0
        failed = 0
        done = 0
        last_hb = time.monotonic()
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:
            for rec in ex.map(run_abi_pair_epan, tasks):
                done += 1
                if rec["pass"]:
                    passed += rec["count"]
                else:
                    failed += rec["count"]
                now = time.monotonic()
                if now - last_hb >= 15.0 or done == len(tasks):
                    print(f"  [G27] batches {done}/{len(tasks)} pass={passed} fail={failed}", flush=True)
                    last_hb = now

        # Negative control
        nc_dir = td / "nc_abi"
        nc_dir.mkdir(parents=True, exist_ok=True)
        (nc_dir / "c_good.c").write_text("typedef struct{long a; double d;} M; M f(void);\nint main(void){ M m=f(); return (m.a==42 && m.d==2.5)?0:1; }\n")
        (nc_dir / "s_bad.s").write_text(".globl f\nf:\n movq $42, %rax\n xorpd %xmm0, %xmm0\n ret\n")
        subprocess.run([str(ZCC), "-c", "c_good.c", "-o", "c_good.o"], cwd=str(nc_dir), check=True, capture_output=True)
        subprocess.run(["gcc", "-no-pie", "c_good.o", "s_bad.s", "-o", "nc_bin"], cwd=str(nc_dir), check=True, capture_output=True)
        nc_ok = (subprocess.run([str(nc_dir / "nc_bin")], capture_output=True, timeout=15).returncode != 0)

    total = passed + failed
    ok = (failed == 0 and total >= 5500 and r_ctu.returncode == 0 and bool(r_ta_e and r_ta_e.returncode == 0) and pth_both_ok and nc_ok)
    doc = {
        "gate": "G27_ABI_REQUALIFICATION",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": zsha,
        "cross_tu_interop_script_pass": (r_ctu.returncode == 0),
        "test_abi_c_pass": bool(r_ta_e and r_ta_e.returncode == 0),
        "cross_tu_pthread_abi_both_dirs_pass": pth_both_ok,
        "negative_control_abi_mismatch_detected": nc_ok,
        "total": total,
        "passed": passed,
        "failed": failed,
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if ok else "FAIL",
    }
    (EV_DIR / "G27_ABI_REQUALIFICATION.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{doc['verdict']}] G27: {passed}/{total} in {doc['elapsed_s']}s", flush=True)
    return doc


# ===========================================================================
# G28: 10,000 Metamorphic + FP Logical Equivalence + 2 Mutation NCs
# ===========================================================================
FAMILIES_G28 = [
    "dead_opaque_branch",
    "var_renaming_perm",
    "algebraic_bitwise_id",
    "loop_for_to_goto",
    "if_else_inversion",
    "noinline_helper_outline",
    "opt_level_o0_vs_o2_vs_os",
    "commuted_ternary_guard",
    "fp_double_bang_nonzero",
    "fp_demorgan_logical",
]


def make_g28_pair(fid: int, rng: random.Random) -> tuple[str, str, str, int, int]:
    fam = FAMILIES_G28[fid % len(FAMILIES_G28)]
    c1 = rng.randint(3, 61)
    c2 = rng.randint(1, 31)
    c3 = rng.randint(5, 127)
    p0 = rng.randint(-5000, 5000)
    p1 = rng.randint(-5000, 5000)

    if fam == "dead_opaque_branch":
        orig = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ int64_t x = a * {c1} + b; int64_t y = (x ^ {c3}) + {c2}; return (uint64_t)(x + y); }}"
        trans = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ int64_t x = a * {c1} + b; int64_t y = (x ^ {c3}) + {c2}; uint64_t u = (uint64_t)a; if (((u * (u + 1ULL)) & 1ULL) != 0ULL) {{ x ^= 0x12345678LL; y += 999LL; }} return (uint64_t)(x + y); }}"
    elif fam == "var_renaming_perm":
        orig = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ int64_t v1 = a + {c1}; int64_t v2 = b ^ {c2}; int64_t v3 = v1 * {c3} - v2; return (uint64_t)(v3 ^ (v1 + v2)); }}"
        trans = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t p_x, int64_t p_y) {{ int64_t z_b = p_y ^ {c2}; int64_t z_a = p_x + {c1}; int64_t z_c = z_a * {c3} - z_b; return (uint64_t)((z_b + z_a) ^ z_c); }}"
    elif fam == "algebraic_bitwise_id":
        orig = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ uint64_t u = (uint64_t)a; uint64_t v = (uint64_t)b; uint64_t r = (u + v) ^ {c3}ULL; return r * {c1}ULL; }}"
        trans = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ uint64_t u = (uint64_t)a; uint64_t v = (uint64_t)b; uint64_t s = (u ^ v) + 2ULL * (u & v); uint64_t r = ((s & ~{c3}ULL) | (~s & {c3}ULL)); return r * {c1}ULL; }}"
    elif fam == "loop_for_to_goto":
        orig = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ uint64_t s = (uint64_t)(a ^ b); for (int i = 0; i < 6; i++) {{ s = (s * 33ULL) + (uint64_t)(i + {c1}); }} return s; }}"
        trans = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ uint64_t s = (uint64_t)(a ^ b); int i = 0; lbl_s_{fid}: if (i >= 6) goto lbl_e_{fid}; s = (s * 33ULL) + (uint64_t)(i + {c1}); i++; goto lbl_s_{fid}; lbl_e_{fid}: return s; }}"
    elif fam == "if_else_inversion":
        orig = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ int64_t r = 0; if ((a & 7) < 4) {{ r = a * {c1} + {c2}; }} else {{ r = b * {c2} - {c3}; }} return (uint64_t)r; }}"
        trans = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ int64_t r = 0; if (!((a & 7) < 4)) {{ r = b * {c2} - {c3}; }} else {{ r = a * {c1} + {c2}; }} return (uint64_t)r; }}"
    elif fam == "noinline_helper_outline":
        orig = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ int64_t t = (a ^ {c1}) + (b * {c2}); return (uint64_t)(t * {c3} + (a & 255)); }}"
        trans = f"__attribute__((noinline)) static int64_t m_sub_{fid}(int64_t x, int64_t y) {{ return (x ^ {c1}) + (y * {c2}); }}\n__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ int64_t t = m_sub_{fid}(a, b); return (uint64_t)(t * {c3} + (a & 255)); }}"
    elif fam == "opt_level_o0_vs_o2_vs_os":
        orig = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ uint64_t acc = {c3}ULL; for (int i=0;i<4;i++) acc ^= (uint64_t)((a + i*{c1}) * (b - i*{c2})); return acc; }}"
        trans = orig
    elif fam == "commuted_ternary_guard":
        orig = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ int64_t t = ((a ^ b) & 1) ? (a + {c1}) : (b - {c2}); return (uint64_t)(t ^ {c3}); }}"
        trans = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ int64_t t = !((a ^ b) & 1) ? (b - {c2}) : (a + {c1}); return (uint64_t)(t ^ {c3}); }}"
    elif fam == "fp_double_bang_nonzero":
        orig = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ double x = ((a & 3) == 0) ? -0.0 : (double)((a & 7) - 3); float f = ((b & 3) == 0) ? -0.0f : (float)((b & 7) - 3); int t = (!!x) * 3 + (!f) * 7; return (uint64_t)(t + {c1}); }}"
        trans = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ double x = ((a & 3) == 0) ? -0.0 : (double)((a & 7) - 3); float f = ((b & 3) == 0) ? -0.0f : (float)((b & 7) - 3); int t = (x != 0.0) * 3 + (f == 0.0f) * 7; return (uint64_t)(t + {c1}); }}"
    else:
        orig = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ double x = ((a & 3) == 0) ? -0.0 : 1.5; double y = ((b & 3) == 0) ? +0.0 : -2.25; int r = (!(x && y)) ? {c2} : {c3}; return (uint64_t)r; }}"
        trans = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ double x = ((a & 3) == 0) ? -0.0 : 1.5; double y = ((b & 3) == 0) ? +0.0 : -2.25; int r = (!x || !y) ? {c2} : {c3}; return (uint64_t)r; }}"
    return fam, orig, trans, p0, p1


def run_g28_batch(args: tuple[int, list[tuple[int, str, str, str, int, int]], str]) -> dict:
    bid, items, td_str = args
    td = Path(td_str)
    hdr = "#include <stdint.h>\n#include <stdio.h>\n"

    def build_src(use_trans: bool) -> str:
        fns = [tr if use_trans else or_ for _, _, or_, tr, _, _ in items]
        drv = ["int main(void) {", "    uint64_t acc = 0x517cc1b727220a95ULL;"]
        for fid, _, _, _, p0, p1 in items:
            drv.append(f"    acc = (acc * 1315423911ULL) ^ m_fn_{fid}({p0}LL, {p1}LL);")
        drv.append('    printf("%016llx\\n", (unsigned long long)acc);\n    return 0;\n}')
        return hdr + "\n".join(fns) + "\n" + "\n".join(drv) + "\n"

    s_orig = td / f"m28_{bid}_o.c"
    s_tran = td / f"m28_{bid}_t.c"
    s_orig.write_text(build_src(False), encoding="utf-8")
    s_tran.write_text(build_src(True), encoding="utf-8")
    outs = {}
    bins = []
    try:
        for tag, cf in (("gcc_o", s_orig), ("gcc_t", s_tran)):
            ob = td / f"m28_{bid}_{tag}"
            bins.append(ob)
            subprocess.run(["gcc", "-O2", "-w", str(cf), "-o", str(ob)], check=True, capture_output=True, timeout=60)
            outs[tag] = subprocess.run([str(ob)], capture_output=True, text=True, check=True, timeout=20).stdout.strip()
        for tag, cf, opt in (("zcc_O2_o", s_orig, "-O2"), ("zcc_O2_t", s_tran, "-O2"), ("zcc_O0_o", s_orig, "-O0"), ("zcc_Os_o", s_orig, "-Os")):
            obj = td / f"m28_{bid}_{tag}.o"
            ob = td / f"m28_{bid}_{tag}"
            bins.extend([obj, ob])
            rz = subprocess.run([str(ZCC), opt, "-c", str(cf), "-o", str(obj)], capture_output=True, text=True, timeout=60)
            if rz.returncode != 0:
                return {"batch": bid, "count": len(items), "pass": False, "err": rz.stderr[-400:]}
            subprocess.run(["gcc", "-no-pie", str(obj), "-o", str(ob)], check=True, capture_output=True, timeout=60)
            outs[tag] = subprocess.run([str(ob)], capture_output=True, text=True, check=True, timeout=20).stdout.strip()
        ok = (len(set(outs.values())) == 1)
        return {"batch": bid, "count": len(items), "pass": ok}
    finally:
        for p in [s_orig, s_tran, *bins]:
            if p.exists():
                p.unlink()


def run_g28(zsha: str) -> dict:
    t0 = time.monotonic()
    rng = random.Random(20261228)
    total_cases = 10000
    batch_sz = 100
    n_batches = total_cases // batch_sz
    batches = []
    fid = 0
    for bid in range(n_batches):
        items = []
        for _ in range(batch_sz):
            fam, orig, trans, p0, p1 = make_g28_pair(fid, rng)
            items.append((fid, fam, orig, trans, p0, p1))
            fid += 1
        batches.append((bid, items))

    workers = min(8, os.cpu_count() or 4)
    passed = 0
    failed = 0
    with tempfile.TemporaryDirectory(prefix="epan_g28_") as td_s:
        td = Path(td_s)
        print(f"[G28] Executing {total_cases} metamorphic pairs across {len(FAMILIES_G28)} families...", flush=True)
        last_hb = time.monotonic()
        done = 0
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:
            for rec in ex.map(run_g28_batch, [(bid, items, td_s) for bid, items in batches]):
                done += 1
                if rec["pass"]:
                    passed += rec["count"]
                else:
                    failed += rec["count"]
                now = time.monotonic()
                if now - last_hb >= 15.0 or done == n_batches:
                    print(f"  [G28] batches {done}/{n_batches} pass={passed}/{total_cases} fail={failed}", flush=True)
                    last_hb = now

        # 2 Mutation negative controls (integer mutation + FP truthiness mutation)
        nc_d = td / "nc28"
        nc_d.mkdir(parents=True, exist_ok=True)
        (nc_d / "a.c").write_text('#include <stdio.h>\nint main(void){ double x=-0.0; printf("%d\\n", !x); return 0; }\n')
        (nc_d / "b.c").write_text('#include <stdio.h>\nint main(void){ double x=-0.0; printf("%d\\n", !!x); return 0; }\n')
        (nc_d / "c.c").write_text('#include <stdio.h>\nint main(void){ int x=7; printf("%d\\n", x*3); return 0; }\n')
        (nc_d / "d.c").write_text('#include <stdio.h>\nint main(void){ int x=7; printf("%d\\n", x*3+1); return 0; }\n')
        for nm in ("a", "b", "c", "d"):
            subprocess.run([str(ZCC), "-O2", str(nc_d / f"{nm}.c"), "-o", str(nc_d / nm)], check=True, capture_output=True)
        nc1_ok = (subprocess.run([str(nc_d / "a")], capture_output=True, text=True).stdout != subprocess.run([str(nc_d / "b")], capture_output=True, text=True).stdout)
        nc2_ok = (subprocess.run([str(nc_d / "c")], capture_output=True, text=True).stdout != subprocess.run([str(nc_d / "d")], capture_output=True, text=True).stdout)

    doc = {
        "gate": "G28_METAMORPHIC_MUTATION",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": zsha,
        "relation_families": FAMILIES_G28,
        "negative_controls": {"fp_logical_mutation_detected": nc1_ok, "int_mutation_detected": nc2_ok},
        "total": total_cases,
        "passed": passed,
        "failed": failed,
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if (failed == 0 and nc1_ok and nc2_ok) else "FAIL",
    }
    (EV_DIR / "G28_METAMORPHIC_MUTATION.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{doc['verdict']}] G28: {passed}/{total_cases} in {doc['elapsed_s']}s", flush=True)
    return doc


# ===========================================================================
# G29: Seven-Backend Requalification
# ===========================================================================
COMMON_C_G29 = r'''#include <stdio.h>
#include <stdint.h>

static int64_t step_mix(int64_t a, int64_t b) {
    int64_t acc = (a * 131LL) ^ (b * 17LL + 99LL);
    for (int i = 0; i < 6; i++) {
        acc = (acc * 33LL) + ((a + i) ^ (b - i));
    }
    return acc;
}

int main(void) {
    int64_t sum = 0;
    for (int i = 1; i <= 8; i++) {
        sum ^= step_mix((int64_t)i * 11LL, (int64_t)i * 29LL - 5LL);
    }
    printf("ZCC_B7=%lld\n", (long long)sum);
    return 0;
}
'''

PTX_KERNEL_C_G29 = r'''
__attribute__((global))
void saxpy_epanorthosis(const float *x, float *y, float a, int n, int tid) {
    if (tid < n) {
        y[tid] = a * x[tid] + y[tid];
    }
}
'''


def _run29(cmd: list[str], cwd: Path = EPAN, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)


def run_g29(zsha: str) -> dict:
    t0 = time.monotonic()
    print("[G29] Requalifying all 7 backends on EPANORTHOSIS zcc...", flush=True)
    backends = {}
    with tempfile.TemporaryDirectory(prefix="epan_g29_") as td_s:
        td = Path(td_s)
        src_c = td / "probe.c"
        src_c.write_text(COMMON_C_G29, encoding="utf-8")
        gcc_bin = td / "probe_gcc"
        _run29(["gcc", "-O2", str(src_c), "-o", str(gcc_bin)]).check_returncode()
        oracle_out = _run29([str(gcc_bin)]).stdout.strip()

        # 1. x86-64 System V Linux
        x86_ok = True
        x86_modes = {}
        for opt in ("-O0", "-O2", "-Os"):
            ob = td / f"probe_x86_{opt.strip('-')}"
            r = _run29([str(ZCC), opt, str(src_c), "-o", str(ob)])
            ro = _run29([str(ob)]) if r.returncode == 0 else None
            ok_m = (r.returncode == 0 and ro is not None and ro.returncode == 0 and ro.stdout.strip() == oracle_out)
            x86_modes[opt] = {"rc": r.returncode, "pass": ok_m}
            if not ok_m:
                x86_ok = False
        obj_p = td / "probe.o"
        zld_p = td / "probe_zld"
        rc_c = _run29([str(ZCC), "-O2", "-c", str(src_c), "-o", str(obj_p)])
        rc_l = _run29([str(ZCC), "-zld", str(obj_p), "-o", str(zld_p)]) if rc_c.returncode == 0 else None
        ro_l = _run29([str(zld_p)]) if (rc_l and rc_l.returncode == 0) else None
        zld_ok = (rc_c.returncode == 0 and rc_l is not None and rc_l.returncode == 0 and ro_l is not None and ro_l.stdout.strip() == oracle_out)
        if not zld_ok:
            x86_ok = False
        backends["x86_64_sysv"] = {"execution_environment": "native_linux_x86_64", "modes": x86_modes, "zld_direct_pass": zld_ok, "pass": x86_ok}

        # 2. Win64 PE32+ (isolated in EPAN/.zcc_tmp, never touching frozen HENOSIS worktree)
        win_exe = td / "probe_win64.exe"
        rw64 = _run29([str(ZCC), "-mabi=ms", "-O2", str(src_c), "-o", str(win_exe)])
        pe_magic_ok = False
        win_rc = -1
        win_stdout = ""
        if rw64.returncode == 0 and win_exe.is_file():
            raw_pe = win_exe.read_bytes()
            pe_magic_ok = (raw_pe[:2] == b"MZ" and b"PE\x00\x00" in raw_pe[:512])
            win_tmp_dir = EPAN / ".zcc_tmp"
            win_tmp_dir.mkdir(parents=True, exist_ok=True)
            win_copy = win_tmp_dir / "g29_probe_win64.exe"
            shutil.copy2(win_exe, win_copy)
            try:
                r_win = _run29([CMD_EXE, "/c", r"D:\zcc-epanorthosis-wt\.zcc_tmp\g29_probe_win64.exe"], timeout=30)
                win_rc = r_win.returncode
                win_stdout = r_win.stdout.strip()
            finally:
                if win_copy.is_file():
                    win_copy.unlink()
        w64_ok = (rw64.returncode == 0 and pe_magic_ok and win_rc == 0 and win_stdout == oracle_out)
        backends["win64_pe32plus"] = {"execution_environment": "native_windows11_x86_64", "pe_magic_ok": pe_magic_ok, "win_exec_rc": win_rc, "oracle_match": (win_stdout == oracle_out), "pass": w64_ok}

        # 3. WASM32-WASI
        wasi_rt_txt = (EPAN / "src" / "wasm_wasi_rt.c").read_text(encoding="utf-8", errors="replace")
        common_no_inc = "\n".join(ln for ln in COMMON_C_G29.splitlines() if not ln.strip().startswith("#include"))
        wasi_bundle_c = td / "probe_wasi_bundle.c"
        wasi_bundle_c.write_text(wasi_rt_txt + "\n" + common_no_inc + "\n", encoding="utf-8")
        w_out = td / "probe.wasm"
        rwasm = _run29([str(ZCC), "--target=wasm32", "-Iinclude", "-Isrc", "-I.", str(wasi_bundle_c), "-o", str(w_out)])
        wval = _run29(["wasm-validate", str(w_out)]) if (rwasm.returncode == 0 and w_out.is_file()) else None
        wt_run = _run29([WASMTIME_BIN, str(w_out)]) if (rwasm.returncode == 0 and w_out.is_file()) else None
        node_js = "const fs=require('fs'),{WASI}=require('node:wasi');const w=new WASI({version:'preview1',args:['probe.wasm']});(async()=>{const m=await WebAssembly.compile(fs.readFileSync(process.argv[1]));const i=await WebAssembly.instantiate(m,w.getImportObject());w.start(i);})();"
        nd_run = _run29([NODE_BIN, "-e", node_js, str(w_out)]) if (rwasm.returncode == 0 and w_out.is_file()) else None
        rbun = _run29(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", "tools/build_wasm_bundle.py"], timeout=300)
        zcc_wasm_p = EPAN / "build_wasm" / "zcc.wasm"
        zcc_wasm_bytes = zcc_wasm_p.stat().st_size if zcc_wasm_p.is_file() else None
        zcc_wasm_sha = sha256_file(zcc_wasm_p) if zcc_wasm_p.is_file() else None
        r_wtest = _run29(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", "tests/test_wasm_wasi.py"], timeout=180)
        r_wself = _run29(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", "tests/test_wasm_wasi_selfhost.py"], timeout=300)
        wasm_ok = (rwasm.returncode == 0 and wval is not None and wval.returncode == 0 and wt_run is not None and wt_run.stdout.strip() == oracle_out and nd_run is not None and nd_run.stdout.strip() == oracle_out and rbun.returncode == 0 and r_wtest.returncode == 0 and r_wself.returncode == 0)
        backends["wasm32_wasi"] = {"execution_environments": ["node_wasi", "wasmtime_wasi"], "wasm_validate_ok": bool(wval and wval.returncode == 0), "measured_zcc_wasm_bytes": zcc_wasm_bytes, "measured_zcc_wasm_sha256": zcc_wasm_sha, "wasi_selfhost_rc": r_wself.returncode, "pass": wasm_ok}
        shutil.rmtree(EPAN / "build_wasm", ignore_errors=True)

        # 4. AArch64 (QEMU)
        arm_bin = td / "probe_arm64"
        r_arm = _run29([str(ZCC), "--target=aarch64", str(src_c), "-o", str(arm_bin)])
        q_arm = _run29(["qemu-aarch64", str(arm_bin)]) if (r_arm.returncode == 0 and arm_bin.is_file()) else None
        arm_s = td / "probe_arm64.s"
        arm_gcc_bin = td / "probe_arm64_gcc"
        r_arms = _run29([str(ZCC), "--target=aarch64", "-S", str(src_c), "-o", str(arm_s)])
        r_armg = _run29(["aarch64-linux-gnu-gcc", "-static", str(arm_s), "-o", str(arm_gcc_bin)]) if r_arms.returncode == 0 else None
        q_armg = _run29(["qemu-aarch64", str(arm_gcc_bin)]) if (r_armg and r_armg.returncode == 0) else None
        arm_direct_ok = (r_arm.returncode == 0 and q_arm is not None and q_arm.returncode == 0 and q_arm.stdout.strip() == oracle_out)
        arm_gnu_ok = (r_arms.returncode == 0 and r_armg is not None and r_armg.returncode == 0 and q_armg is not None and q_armg.stdout.strip() == oracle_out)
        backends["aarch64"] = {"execution_environment": "qemu_aarch64_emulated", "direct_elf_pass": arm_direct_ok, "gnu_cross_pass": arm_gnu_ok, "pass": (arm_direct_ok or arm_gnu_ok)}

        # 5. RISC-V 64 (freestanding ELF + quad suite)
        rv_free_c = td / "rv_free.c"
        rv_free_c.write_text("int fib(int n){ return (n <= 1) ? n : fib(n - 1) + fib(n - 2); }\nint main(void){ int x = fib(10); return (x + 17) & 0xFF; }\n", encoding="utf-8")
        rv_gcc_bin = td / "rv_gcc"
        _run29(["gcc", "-O2", str(rv_free_c), "-o", str(rv_gcc_bin)]).check_returncode()
        rv_oracle_rc = _run29([str(rv_gcc_bin)]).returncode
        rv_bin = td / "probe_rv64"
        r_rv = _run29([str(ZCC), "--target=riscv64", str(rv_free_c), "-o", str(rv_bin)])
        q_rv = _run29(["qemu-riscv64", str(rv_bin)]) if (r_rv.returncode == 0 and rv_bin.is_file()) else None
        r_quad = _run29(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", "tests/test_arm64_riscv64_direct_elf.py"], timeout=120)
        rv_ok = (r_rv.returncode == 0 and q_rv is not None and q_rv.returncode == rv_oracle_rc and r_quad.returncode == 0)
        backends["riscv64"] = {"execution_environment": "qemu_riscv64_emulated", "oracle_exit_code": rv_oracle_rc, "qemu_exit_code": q_rv.returncode if q_rv else -1, "quad_suite_rc": r_quad.returncode, "pass": rv_ok}

        # 6. NVIDIA Blackwell PTX sm_120 (RTX 5070)
        ptx_c = td / "saxpy.c"
        ptx_c.write_text(PTX_KERNEL_C_G29, encoding="utf-8")
        ptx_out = td / "saxpy.ptx"
        r_ptx = _run29([str(ZCC), "--target=ptx", "--ptx-arch=sm_120", str(ptx_c), "-o", str(ptx_out)])
        ptx_txt = ptx_out.read_text(encoding="utf-8") if ptx_out.is_file() else ""
        ptx_hdr_ok = (r_ptx.returncode == 0 and ".target sm_120" in ptx_txt and ".entry saxpy_epanorthosis" in ptx_txt)
        t21a_dir = Path("/tmp/epan_g29_t21a")
        shutil.rmtree(t21a_dir, ignore_errors=True)
        t21a_dir.mkdir(parents=True, exist_ok=True)
        r_t21a_b = _run29(["bash", "tests/track21a/build_runtime.sh", str(t21a_dir), str(t21a_dir / "libzcc_compute.so")], timeout=120)
        r_t21a_c = _run29(["gcc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-Iinclude", "tests/track21a/test_track21a_compute.c", str(t21a_dir / "libzcc_compute.so"), f"-Wl,-rpath,{t21a_dir}", "-o", str(t21a_dir / "test_t21a"), "-lm", "-ldl"], timeout=120)
        r_t21a_run = _run29([str(t21a_dir / "test_t21a")], timeout=120) if r_t21a_c.returncode == 0 else None
        smi = _run29(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"], timeout=15)
        ptx_ok = (ptx_hdr_ok and r_t21a_b.returncode == 0 and r_t21a_c.returncode == 0 and r_t21a_run is not None and r_t21a_run.returncode == 0)
        backends["ptx_sm120"] = {"execution_environment": f"nvidia_wsl2_libcuda ({smi.stdout.strip()})", "ptx_header_ok": ptx_hdr_ok, "track21a_run_rc": r_t21a_run.returncode if r_t21a_run else -1, "pass": ptx_ok}

        # 7. Vulkan SPIR-V 1.0 (spirv-val + llvmpipe + Win64 Vulkan)
        t21b_dir = Path("/tmp/epan_g29_t21b")
        shutil.rmtree(t21b_dir, ignore_errors=True)
        t21b_dir.mkdir(parents=True, exist_ok=True)
        spv_dir = t21b_dir / "spv"
        spv_dir.mkdir(parents=True, exist_ok=True)
        r_t21b_b = _run29(["bash", "tests/track21b/build_runtime.sh", str(t21b_dir), str(t21b_dir / "libzcc_compute_v2.so"), str(t21b_dir / "zcc-spirv")], timeout=120)
        r_spv_all = _run29([str(t21b_dir / "zcc-spirv"), "--emit-all", str(spv_dir)], timeout=60) if r_t21b_b.returncode == 0 else None
        spv_files = sorted(spv_dir.glob("*.spv")) if (r_spv_all and r_spv_all.returncode == 0) else []
        spv_val_ok = (len(spv_files) == 13 and all(_run29(["spirv-val", "--target-env", "vulkan1.0", str(sf)], timeout=30).returncode == 0 for sf in spv_files))
        r_t21b_c = _run29(["gcc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-Iinclude", "tests/track21b/test_track21b_vulkan.c", str(t21b_dir / "libzcc_compute_v2.so"), f"-Wl,-rpath,{t21b_dir}", "-o", str(t21b_dir / "test_t21b"), "-lm", "-ldl"], timeout=120)
        r_t21b_run = _run29([str(t21b_dir / "test_t21b")], timeout=120) if r_t21b_c.returncode == 0 else None
        _run29(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", "tests/track21b/verify_hw_vulkan_dzn.py", "--win64-native-live-check", str(t21b_dir / "hw_vulkan.json")], timeout=180)
        hw_v = json.loads((t21b_dir / "hw_vulkan.json").read_text()) if (t21b_dir / "hw_vulkan.json").is_file() else {}
        spv_ok = (r_t21b_b.returncode == 0 and spv_val_ok and r_t21b_c.returncode == 0 and r_t21b_run is not None and r_t21b_run.returncode == 0)
        backends["vulkan_spirv_1_0"] = {"execution_environments": ["vulkan_wsl2_llvmpipe", "native_win64_vulkan_if_present"], "spirv_kernels_validated": len(spv_files), "spirv_val_1_0_ok": spv_val_ok, "track21b_llvmpipe_rc": r_t21b_run.returncode if r_t21b_run else -1, "hw_vulkan_verdict": hw_v.get("verdict"), "pass": spv_ok}

    total = len(backends)
    passed = sum(1 for v in backends.values() if v["pass"])
    raw = {
        "gate": "G29_SEVEN_BACKENDS_REQUAL",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": zsha,
        "oracle_stdout": oracle_out,
        "backends": backends,
        "excluded_backend_limitations": {"aarch64": "Integer/struct/loop ABI qualified; IEEE-754 float logical ops remain excluded per G20."},
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if passed == total else "FAIL",
    }
    (EV_DIR / "G29_SEVEN_BACKENDS_REQUAL.json").write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    print(f"[{raw['verdict']}] G29: {passed}/{total} backends in {raw['elapsed_s']}s", flush=True)
    return raw


# ===========================================================================
# G30: Strict Builds, 5-Mode Stage 2==3==4, Wheeler DDC, gate.sh & Sovereign
# ===========================================================================
MODES = [
    ("O0", ["-O0", "-fno-asynchronous-unwind-tables"], {}),
    ("O1", ["-O1", "-fno-asynchronous-unwind-tables"], {}),
    ("O2", ["-O2", "-fno-asynchronous-unwind-tables"], {}),
    ("Os", ["-Os", "-fno-asynchronous-unwind-tables"], {}),
    ("O2_verify_fatal", ["-O2", "-fno-asynchronous-unwind-tables", "-fverify-opt-state"], {"ZCC_VERIFY_OPT_STATE": "fatal"}),
]


def compile_stage_artifacts(compiler: Path, flags: list[str], out_dir: Path, tag: str, extra_env: dict[str, str]) -> dict:
    env = os.environ.copy()
    env.update(extra_env)
    s_p = out_dir / f"{tag}.s"
    o_p = out_dir / f"{tag}.o"
    bin_p = out_dir / f"{tag}.bin"
    str_p = out_dir / f"{tag}.stripped"
    for cmd in [
        [str(compiler), *flags, "-S", "zcc.c", "-o", str(s_p)],
        [str(compiler), *flags, "-c", "zcc.c", "-o", str(o_p)],
        [str(compiler), *flags, "zcc.c", "-o", str(bin_p)],
        ["strip", "-s", str(bin_p), "-o", str(str_p)],
    ]:
        p = subprocess.run(cmd, cwd=str(EPAN), env=env, capture_output=True, text=True, timeout=300)
        if p.returncode != 0:
            raise RuntimeError(f"G30 stage cmd failed ({p.returncode}): {' '.join(cmd)}\n{p.stderr[-800:]}")
    return {"bin_path": bin_p, "s_sha256": sha256_file(s_p), "o_sha256": sha256_file(o_p), "stripped_sha256": sha256_file(str_p)}


def run_g30(zsha: str) -> dict:
    t0 = time.monotonic()
    print("[G30] Auditing GCC-15 & Clang-21 strict logs, 5-mode Stage 2/3/4, Wheeler DDC & gate.sh...", flush=True)
    gcc_log = Path("/tmp/epan_gcc_build.log").read_text(errors="replace")
    clang_log = Path("/tmp/epan_clang_build.log").read_text(errors="replace")
    gcc_warns = [ln for ln in gcc_log.splitlines() if ": warning:" in ln]
    clang_warns = [ln for ln in clang_log.splitlines() if ": warning:" in ln]
    strict_ok = (len(gcc_warns) == 0 and len(clang_warns) == 0 and ZCC_GCC.is_file() and ZCC_CLANG.is_file())

    subprocess.run(["make", "zcc.c"], cwd=str(EPAN), check=True, capture_output=True, timeout=120)
    mode_results = []
    with tempfile.TemporaryDirectory(prefix="epan_g30_") as td_s:
        td = Path(td_s)
        for mname, flags, eenv in MODES:
            mt0 = time.monotonic()
            mdir = td / mname
            mdir.mkdir(parents=True, exist_ok=True)
            print(f"  [G30:{mname}] Stage 1 -> 2 -> 3 -> 4...", flush=True)
            st1 = compile_stage_artifacts(ZCC, flags, mdir, "stage2", eenv)
            st2 = compile_stage_artifacts(st1["bin_path"], flags, mdir, "stage3", eenv)
            st3 = compile_stage_artifacts(st2["bin_path"], flags, mdir, "stage4", eenv)
            s_eq = (st1["s_sha256"] == st2["s_sha256"] == st3["s_sha256"])
            o_eq = (st1["o_sha256"] == st2["o_sha256"] == st3["o_sha256"])
            e_eq = (st1["stripped_sha256"] == st2["stripped_sha256"] == st3["stripped_sha256"])
            ok_m = (s_eq and o_eq and e_eq)
            mode_results.append({
                "mode": mname,
                "s_match_234": s_eq,
                "o_match_234": o_eq,
                "stripped_elf_match_234": e_eq,
                "stage2": {k: v for k, v in st1.items() if k != "bin_path"},
                "elapsed_s": round(time.monotonic() - mt0, 2),
                "pass": ok_m,
            })
            print(f"    [{mname}] 2==3==4 s={st1['s_sha256'][:12]} elf={st1['stripped_sha256'][:12]} -> {'PASS' if ok_m else 'FAIL'}", flush=True)

        print("  [G30:WHEELER_DDC] GCC-15 vs Clang-21 Stage 1 at -O2...", flush=True)
        ddc_dir = td / "wheeler_ddc"
        ddc_dir.mkdir(parents=True, exist_ok=True)
        o2_flags = ["-O2", "-fno-asynchronous-unwind-tables"]
        ddc_g = compile_stage_artifacts(ZCC_GCC, o2_flags, ddc_dir, "from_gcc", {})
        ddc_c = compile_stage_artifacts(ZCC_CLANG, o2_flags, ddc_dir, "from_clang", {})
        o2_ref = next(r for r in mode_results if r["mode"] == "O2")["stage2"]
        ddc_ok = (ddc_g["s_sha256"] == ddc_c["s_sha256"] == o2_ref["s_sha256"] and ddc_g["stripped_sha256"] == ddc_c["stripped_sha256"] == o2_ref["stripped_sha256"])

    print("  [G30] Running bash gate.sh, bash gate.sh --self-test & make selfhost-sovereign...", flush=True)
    rg = subprocess.run(["bash", "gate.sh"], cwd=str(EPAN), capture_output=True, text=True, timeout=600)
    rgs = subprocess.run(["bash", "gate.sh", "--self-test"], cwd=str(EPAN), capture_output=True, text=True, timeout=600)
    rsov = subprocess.run(["make", "selfhost-sovereign"], cwd=str(EPAN), capture_output=True, text=True, timeout=300)

    checks_ok = (strict_ok and all(m["pass"] for m in mode_results) and ddc_ok and rg.returncode == 0 and rgs.returncode == 0 and rsov.returncode == 0)
    total = len(mode_results) + 5
    passed = sum(1 for m in mode_results if m["pass"]) + sum(1 for b in (strict_ok, ddc_ok, rg.returncode == 0, rgs.returncode == 0, rsov.returncode == 0) if b)
    doc = {
        "gate": "G30_BOOTSTRAP_CONVERGENCE_DDC",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": zsha,
        "strict_warnings_0": {"gcc15_warning_count": len(gcc_warns), "clang21_warning_count": len(clang_warns), "pass": strict_ok},
        "modes_234": mode_results,
        "wheeler_ddc_gcc15_vs_clang21": {
            "gcc_stage1_sha256": sha256_file(ZCC_GCC),
            "clang_stage1_sha256": sha256_file(ZCC_CLANG),
            "stage2_s_sha256": ddc_g["s_sha256"],
            "stage2_stripped_sha256": ddc_g["stripped_sha256"],
            "matches_o2_fixed_point": ddc_ok,
            "pass": ddc_ok,
        },
        "gate_sh_rc": rg.returncode,
        "gate_sh_self_test_rc": rgs.returncode,
        "selfhost_sovereign_rc": rsov.returncode,
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if checks_ok else "FAIL",
    }
    (EV_DIR / "G30_BOOTSTRAP_CONVERGENCE_DDC.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{doc['verdict']}] G30: {passed}/{total} in {doc['elapsed_s']}s", flush=True)
    return doc


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)
    zsha = sha256_file(ZCC)
    r27 = run_g27(zsha)
    r28 = run_g28(zsha)
    r29 = run_g29(zsha)
    r30 = run_g30(zsha)
    all_ok = all(r["verdict"] == "PASS" for r in (r27, r28, r29, r30))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
