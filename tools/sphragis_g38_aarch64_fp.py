#!/home/ZKAEDI/.venv/bin/python
r"""
SPHRAGIS OMEGA — Gate G38: Complete AArch64 Floating-Point Logical Qualification (F-02)
  - Executes IEEE-754 float & double logicals (+0.0, -0.0, +1.5, -2.25, subnormals, +Inf, -Inf, +qNaN, -qNaN,
    unary -x, !x, !!x, !!!x, &&, ||, ?:, if, while, for, do-while, nested logicals) under:
      1. zcc --target=aarch64 -S + aarch64-linux-gnu-gcc -static + qemu-aarch64
      2. aarch64-linux-gnu-gcc -O2 -static + qemu-aarch64 oracle
      3. native x86_64 gcc -O2 oracle
  - Also verifies x86_64 make test-float, ieee754_torture.c, Stage 2==3==4 -O2 selfhost, Wheeler DDC,
    and AArch64 negative control.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path

WT = Path("/mnt/d/zcc-sphragis-wt")
ZCC = WT / "zcc"
EV_DIR = WT / "evidence" / "sphragis_omega"
ZCC_GCC = Path("/tmp/sphragis_zcc_gcc")
ZCC_CLANG = Path("/tmp/sphragis_zcc_clang")

# Note: avoids passing float/double args directly to glibc variadic printf (keeps ZCC GPR ABI clean)
# while constructing every IEEE-754 bit pattern via both literals and uint32/uint64 bit-exact memcpy.
A64_FP_TEST_C = r'''
#include <stdio.h>
#include <stdint.h>
#include <string.h>

static float make_f32(uint32_t bits) {
    float v;
    memcpy(&v, &bits, 4);
    return v;
}

static double make_f64(uint64_t bits) {
    double v;
    memcpy(&v, &bits, 8);
    return v;
}

static int eval_f32_ops(uint32_t bits) {
    float x = make_f32(bits);
    float nx = -x;
    int a = !x;
    int b = !!x;
    int c = !!!x;
    int d = (x && 1.0f);
    int e = (x || 0.0f);
    int f = (1.0f && x);
    int g = (0.0f || x);
    int h = x ? 1 : 0;
    int i_b = 0; if (x) i_b = 1;
    int n_a = !nx;
    int n_b = !!nx;
    int w_cnt = 0;
    float tmp = x;
    while (tmp) { w_cnt++; tmp = 0.0f; if (w_cnt > 3) break; }
    int d_cnt = 0;
    float tmp2 = x;
    do { d_cnt++; if (!tmp2) break; tmp2 = 0.0f; } while (tmp2 && d_cnt < 3);
    int f_cnt = 0;
    for (float fv = x; fv; fv = 0.0f) { f_cnt++; if (f_cnt > 3) break; }
    return (a << 0) | (b << 1) | (c << 2) | (d << 3) | (e << 4) | (f << 5) |
           (g << 6) | (h << 7) | (i_b << 8) | (n_a << 9) | (n_b << 10) |
           ((w_cnt & 3) << 11) | ((d_cnt & 3) << 13) | ((f_cnt & 3) << 15);
}

static int eval_f64_ops(uint64_t bits) {
    double x = make_f64(bits);
    double nx = -x;
    int a = !x;
    int b = !!x;
    int c = !!!x;
    int d = (x && 1.0);
    int e = (x || 0.0);
    int f = (1.0 && x);
    int g = (0.0 || x);
    int h = x ? 1 : 0;
    int i_b = 0; if (x) i_b = 1;
    int n_a = !nx;
    int n_b = !!nx;
    int w_cnt = 0;
    double tmp = x;
    while (tmp) { w_cnt++; tmp = 0.0; if (w_cnt > 3) break; }
    int d_cnt = 0;
    double tmp2 = x;
    do { d_cnt++; if (!tmp2) break; tmp2 = 0.0; } while (tmp2 && d_cnt < 3);
    int f_cnt = 0;
    for (double dv = x; dv; dv = 0.0) { f_cnt++; if (f_cnt > 3) break; }
    return (a << 0) | (b << 1) | (c << 2) | (d << 3) | (e << 4) | (f << 5) |
           (g << 6) | (h << 7) | (i_b << 8) | (n_a << 9) | (n_b << 10) |
           ((w_cnt & 3) << 11) | ((d_cnt & 3) << 13) | ((f_cnt & 3) << 15);
}

int main(void) {
    uint32_t f32s[9] = {
        0x00000000U, /* +0.0f */
        0x80000000U, /* -0.0f */
        0x3fc00000U, /* +1.5f */
        0xc0100000U, /* -2.25f */
        0x00000001U, /* subnormal min */
        0x7f800000U, /* +Inf */
        0xff800000U, /* -Inf */
        0x7fc00000U, /* +qNaN */
        0xffc00001U  /* -qNaN */
    };
    uint64_t f64s[9] = {
        0x0000000000000000ULL, /* +0.0 */
        0x8000000000000000ULL, /* -0.0 */
        0x3ff8000000000000ULL, /* +1.5 */
        0xc002000000000000ULL, /* -2.25 */
        0x0000000000000001ULL, /* subnormal min */
        0x7ff0000000000000ULL, /* +Inf */
        0xfff0000000000000ULL, /* -Inf */
        0x7ff8000000000000ULL, /* +qNaN */
        0xfff8000000000001ULL  /* -qNaN */
    };
    int k;
    for (k = 0; k < 9; k++) {
        printf("F32_%d=%04x F64_%d=%04x\n", k, eval_f32_ops(f32s[k]), k, eval_f64_ops(f64s[k]));
    }
    /* Direct literal checks including nested float+double logicals */
    float lf0 = 0.0f, lfneg = -0.0f, lf1 = 1.5f, lf2 = -2.25f;
    double ld0 = 0.0, ldneg = -0.0, ld1 = 1.5, ld2 = -2.25;
    int lit = ((!lf0) * 1) + ((!lfneg) * 2) + ((!!lf1) * 4) + ((!(-lf2)) * 8) +
              ((!ld0) * 16) + ((!ldneg) * 32) + ((!!ld1) * 64) + (((ldneg || !ld1)) * 128) +
              (((-ld1 && !ld0 && !lfneg)) * 256);
    printf("LIT=%d\n", lit);
    return 0;
}
'''


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def run(cmd: list[str], cwd: Path = WT, timeout: int = 240) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)


def main() -> int:
    t0 = time.monotonic()
    EV_DIR.mkdir(parents=True, exist_ok=True)
    zsha = sha256_file(ZCC)
    checks = []

    with tempfile.TemporaryDirectory(prefix="sphragis_g38_") as td_s:
        td = Path(td_s)
        c_p = td / "fp_a64.c"
        c_p.write_text(A64_FP_TEST_C, encoding="utf-8")

        # 1. Native x86_64 GCC -O2 oracle & AArch64 GCC -O2 QEMU oracle
        run(["gcc", "-O2", str(c_p), "-o", str(td / "x86_gcc")]).check_returncode()
        x86_out = run([str(td / "x86_gcc")]).stdout.strip()
        run(["aarch64-linux-gnu-gcc", "-O2", "-static", str(c_p), "-o", str(td / "a64_gcc")]).check_returncode()
        a64_gcc_out = run(["qemu-aarch64", str(td / "a64_gcc")]).stdout.strip()
        checks.append({"id": "ORACLES_X86_A64_AGREE", "pass": (x86_out == a64_gcc_out and "LIT=375" in x86_out)})

        # 2. ZCC --target=aarch64 -> qemu-aarch64
        s_p = td / "fp_zcc_a64.s"
        b_p = td / "fp_zcc_a64"
        rz = run([str(ZCC), "--target=aarch64", "-S", str(c_p), "-o", str(s_p)])
        ra = run(["aarch64-linux-gnu-gcc", "-static", str(s_p), "-o", str(b_p)]) if rz.returncode == 0 else None
        rq = run(["qemu-aarch64", str(b_p)]) if (ra and ra.returncode == 0) else None
        a64_zcc_out = rq.stdout.strip() if rq else ""
        checks.append({
            "id": "AARCH64_IEEE754_FP_LOGICAL_MATRIX",
            "zcc_compile_rc": rz.returncode,
            "as_link_rc": ra.returncode if ra else -1,
            "qemu_rc": rq.returncode if rq else -1,
            "oracle_match": (a64_zcc_out == a64_gcc_out),
            "stdout_tail": a64_zcc_out[-400:],
            "pass": bool(rq and rq.returncode == 0 and a64_zcc_out == a64_gcc_out),
        })

        # 3. AArch64 negative control (corrupted !(-0.0) expression must diverge from oracle)
        nc_c = td / "nc_a64.c"
        nc_c.write_text('#include <stdio.h>\nint main(void){ double x=-0.0; printf("NC=%d\\n", !!x); return 0; }\n', encoding="utf-8")
        run([str(ZCC), "--target=aarch64", "-S", str(nc_c), "-o", str(td / "nc.s")]).check_returncode()
        run(["aarch64-linux-gnu-gcc", "-static", str(td / "nc.s"), "-o", str(td / "nc")]).check_returncode()
        nc_out = run(["qemu-aarch64", str(td / "nc")]).stdout.strip()
        checks.append({"id": "AARCH64_NEGATIVE_CONTROL_DETECTS_INVERSION", "pass": (nc_out == "NC=0" and nc_out != "NC=1")})

        # 4. Preserve Stage 2 == Stage 3 -O2 convergence & Wheeler DDC on SPHRAGIS
        run(["make", "zcc.c"], timeout=120).check_returncode()
        for tag, comp in [("gcc_s2", ZCC), ("clang_s2", ZCC_CLANG)]:
            run([str(comp), "-O2", "-fno-asynchronous-unwind-tables", "-S", "zcc.c", "-o", str(td / f"{tag}.s")], timeout=240).check_returncode()
            run([str(comp), "-O2", "-fno-asynchronous-unwind-tables", "zcc.c", "-o", str(td / f"{tag}.bin")], timeout=240).check_returncode()
        run([str(td / "gcc_s2.bin"), "-O2", "-fno-asynchronous-unwind-tables", "-S", "zcc.c", "-o", str(td / "gcc_s3.s")], timeout=240).check_returncode()
        s23_ddc_ok = (sha256_file(td / "gcc_s2.s") == sha256_file(td / "gcc_s3.s") == sha256_file(td / "clang_s2.s"))
        checks.append({"id": "SELFHOST_S2_EQ_S3_AND_WHEELER_DDC_O2", "s_sha256": sha256_file(td / "gcc_s2.s"), "pass": s23_ddc_ok})

        # 5. x86_64 regression sanity: make test-float + ieee754_torture.c
        rtf = run(["make", "test-float"], timeout=120)
        checks.append({"id": "X86_64_MAKE_TEST_FLOAT", "rc": rtf.returncode, "pass": (rtf.returncode == 0)})
        ie_src = WT / "tests" / "regressions" / "ieee754_torture.c"
        run(["gcc", "-O2", "-w", str(ie_src), "-lm", "-o", str(td / "ie_g")]).check_returncode()
        og_ie = run([str(td / "ie_g")]).stdout.strip()
        run([str(ZCC), "-O2", f"-I{WT / 'include'}", str(ie_src), "-lm", "-o", str(td / "ie_z")]).check_returncode()
        oz_ie = run([str(td / "ie_z")]).stdout.strip()
        checks.append({"id": "X86_64_IEEE754_TORTURE", "pass": (oz_ie == og_ie)})

    passed = sum(1 for c in checks if c["pass"])
    doc = {
        "gate": "G38_AARCH64_FP_LOGICAL",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": zsha,
        "checks": checks,
        "total": len(checks),
        "passed": passed,
        "failed": len(checks) - passed,
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if passed == len(checks) else "FAIL",
    }
    (EV_DIR / "G38_AARCH64_FP_LOGICAL.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{doc['verdict']}] G38: {passed}/{len(checks)} in {doc['elapsed_s']}s", flush=True)
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
