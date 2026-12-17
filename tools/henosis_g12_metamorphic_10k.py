#!/home/ZKAEDI/.venv/bin/python
"""
HENOSIS OMEGA — Gate G12: 10,000 Compiler Metamorphic Equivalence Tests
Tests 8 semantics-preserving relation families across 10,000 deterministic C99
program pairs (orig vs transformed), checking zcc -O2(orig) == zcc -O2(trans)
== zcc -O0(orig) == gcc -O2(orig) == gcc -O2(trans), plus negative controls.
Zero Python assert statements (-O -B safe). Progress heartbeats <= 20s.
"""
from __future__ import annotations

import concurrent.futures
import datetime
import hashlib
import json
import os
import random
import subprocess
import tempfile
import time
from pathlib import Path

WT = Path("/mnt/d/zcc-henosis-wt")
ZCC = WT / "zcc"
EV_DIR = WT / "evidence" / "henosis_omega"

FAMILIES = [
    "dead_opaque_branch",
    "var_renaming_perm",
    "algebraic_bitwise_id",
    "loop_for_to_goto",
    "if_else_inversion",
    "noinline_helper_outline",
    "opt_level_o0_vs_o2_vs_os",
    "commuted_ternary_guard",
]


def make_pair(fid: int, rng: random.Random) -> tuple[str, str, str, int, int]:
    fam = FAMILIES[fid % len(FAMILIES)]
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
    else:
        orig = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ int64_t t = ((a ^ b) & 1) ? (a + {c1}) : (b - {c2}); return (uint64_t)(t ^ {c3}); }}"
        trans = f"__attribute__((noinline)) uint64_t m_fn_{fid}(int64_t a, int64_t b) {{ int64_t t = !((a ^ b) & 1) ? (b - {c2}) : (a + {c1}); return (uint64_t)(t ^ {c3}); }}"
    return fam, orig, trans, p0, p1


def run_meta_batch(args: tuple[int, list[tuple[int, str, str, str, int, int]], str]) -> dict:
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

    s_orig = td / f"m_{bid}_o.c"
    s_tran = td / f"m_{bid}_t.c"
    s_orig.write_text(build_src(False), encoding="utf-8")
    s_tran.write_text(build_src(True), encoding="utf-8")

    outs = {}
    bins = []
    try:
        # GCC oracle on orig + trans
        for tag, cf in (("gcc_o", s_orig), ("gcc_t", s_tran)):
            ob = td / f"m_{bid}_{tag}"
            bins.append(ob)
            subprocess.run(["gcc", "-O2", "-w", str(cf), "-o", str(ob)], check=True, capture_output=True, timeout=60)
            outs[tag] = subprocess.run([str(ob)], capture_output=True, text=True, check=True, timeout=20).stdout.strip()

        # ZCC -O2 on orig + trans, plus -O0 and -Os on orig
        for tag, cf, opt in (("zcc_O2_o", s_orig, "-O2"), ("zcc_O2_t", s_tran, "-O2"), ("zcc_O0_o", s_orig, "-O0"), ("zcc_Os_o", s_orig, "-Os")):
            obj = td / f"m_{bid}_{tag}.o"
            ob = td / f"m_{bid}_{tag}"
            bins.extend([obj, ob])
            rz = subprocess.run([str(ZCC), opt, "-c", str(cf), "-o", str(obj)], capture_output=True, text=True, timeout=60)
            if rz.returncode != 0:
                return {"batch": bid, "count": len(items), "pass": False, "err": rz.stderr[-400:]}
            subprocess.run(["gcc", "-no-pie", str(obj), "-o", str(ob)], check=True, capture_output=True, timeout=60)
            outs[tag] = subprocess.run([str(ob)], capture_output=True, text=True, check=True, timeout=20).stdout.strip()

        ok = (len(set(outs.values())) == 1)
        return {"batch": bid, "count": len(items), "pass": ok, "outs": outs if not ok else {}}
    except Exception as e:
        return {"batch": bid, "count": len(items), "pass": False, "err": str(e)[:300]}
    finally:
        for p in [s_orig, s_tran, *bins]:
            if p.exists():
                p.unlink()


def main() -> int:
    t0 = time.monotonic()
    EV_DIR.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20261218)
    total_cases = 10000
    batch_sz = 100
    n_batches = total_cases // batch_sz

    batches = []
    fid = 0
    for bid in range(n_batches):
        items = []
        for _ in range(batch_sz):
            fam, orig, trans, p0, p1 = make_pair(fid, rng)
            items.append((fid, fam, orig, trans, p0, p1))
            fid += 1
        batches.append((bid, items))

    workers = min(8, os.cpu_count() or 4)
    passed = 0
    failed = 0
    with tempfile.TemporaryDirectory(prefix="henosis_g12_") as td_str:
        print(f"[G12] Executing {total_cases} metamorphic equivalence tests across {n_batches} batches...", flush=True)
        last_hb = time.monotonic()
        done = 0
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(run_meta_batch, (bid, items, td_str)) for bid, items in batches]
            for fut in concurrent.futures.as_completed(futs):
                rec = fut.result()
                done += 1
                if rec["pass"]:
                    passed += rec["count"]
                else:
                    failed += rec["count"]
                now = time.monotonic()
                if now - last_hb >= 15.0 or done == n_batches:
                    print(f"  [G12] batches {done}/{n_batches} pass={passed}/{total_cases} fail={failed}", flush=True)
                    last_hb = now

        # Negative control: semantics-breaking mutation must diverge
        nc_d = Path(td_str) / "nc"
        nc_d.mkdir(parents=True, exist_ok=True)
        c1 = nc_d / "a.c"
        c2 = nc_d / "b.c"
        c1.write_text("#include <stdio.h>\nint main(void){ int x=7; printf(\"%d\\n\", x*3); return 0; }\n")
        c2.write_text("#include <stdio.h>\nint main(void){ int x=7; printf(\"%d\\n\", x*3+1); return 0; }\n")
        subprocess.run([str(ZCC), "-O2", str(c1), "-o", str(nc_d / "a")], check=True, capture_output=True)
        subprocess.run([str(ZCC), "-O2", str(c2), "-o", str(nc_d / "b")], check=True, capture_output=True)
        oa = subprocess.run([str(nc_d / "a")], capture_output=True, text=True, check=True).stdout.strip()
        ob = subprocess.run([str(nc_d / "b")], capture_output=True, text=True, check=True).stdout.strip()
        nc_ok = (oa != ob)

    doc = {
        "gate": "G12_METAMORPHIC_10K",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": hashlib.sha256(ZCC.read_bytes()).hexdigest(),
        "relation_families": FAMILIES,
        "negative_control_mutation_detected": nc_ok,
        "total": total_cases,
        "passed": passed,
        "failed": failed,
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if (failed == 0 and nc_ok) else "FAIL",
    }
    (EV_DIR / "G12_METAMORPHIC_10K.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{'PASS' if doc['verdict']=='PASS' else 'FAIL'}] G12: {passed}/{total_cases} in {doc['elapsed_s']}s", flush=True)
    return 0 if doc["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
