#!/usr/bin/env python3
"""G43 AUTARKEIA ABSOLUTE Regression Tests for ZCC Self-Compilation Fixes.

Zero `assert` statements so behavior is identical under `python -O -B`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _resolve_zcc_binary() -> Path | None:
    env_bin = os.environ.get("ZCC_BIN", "").strip()
    if env_bin:
        p = Path(env_bin)
        if p.is_file():
            return p
    local_bin = REPO_ROOT / "zcc"
    if local_bin.is_file():
        return local_bin
    return None


class TestAutarkeiaCompilerFixes(unittest.TestCase):
    def setUp(self) -> None:
        if sys.platform == "win32":
            self.skipTest("Linux ELF64 ZCC binary tests run in Linux/WSL environment")
        self.zcc = _resolve_zcc_binary()
        if self.zcc is None:
            self.skipTest("No built Linux ZCC binary found (set ZCC_BIN or build ./zcc)")
        if shutil.which("gcc") is None:
            self.skipTest("gcc assembler/linker required")

    def test_01_large_struct_offset_gt_2gib_movabsq(self) -> None:
        src = """
#include <stdio.h>
struct BigInner {
    char pad[1024 * 1024 * 700];
};
struct HugeModule {
    struct BigInner arr[4];
    int tail_val;
};
struct HugeModule g_mod;
long long check_ptr(struct HugeModule *m) {
    m->tail_val = 77;
    return (long long)sizeof(*m);
}
int main(void) {
    printf("SIZE=%lld TAIL=%d\\n", check_ptr(&g_mod), g_mod.tail_val);
    return (sizeof(struct HugeModule) > 2147483647LL && g_mod.tail_val == 77) ? 0 : 1;
}
"""
        with tempfile.TemporaryDirectory(prefix="autarkeia_bigstruct_") as td:
            tdp = Path(td)
            c_file = tdp / "big.c"
            s_file = tdp / "big.s"
            o_file = tdp / "big.o"
            c_file.write_text(src, encoding="utf-8")
            subprocess.run([str(self.zcc), "-S", str(c_file), "-o", str(s_file)], check=True, timeout=30)
            asm_text = s_file.read_text(encoding="utf-8")
            self.assertIn("movabsq", asm_text)
            subprocess.run(["gcc", "-O0", "-no-pie", "-c", str(s_file), "-o", str(o_file)], check=True, timeout=30)
            self.assertTrue(o_file.is_file())

    def test_02_unistd_getpid_prototype(self) -> None:
        src = """
#include <unistd.h>
int main(void) {
    int p = getpid();
    return (p > 0) ? 0 : 1;
}
"""
        with tempfile.TemporaryDirectory(prefix="autarkeia_getpid_") as td:
            tdp = Path(td)
            c_file = tdp / "pid.c"
            s_file = tdp / "pid.s"
            out_bin = tdp / "pid_bin"
            c_file.write_text(src, encoding="utf-8")
            subprocess.run([str(self.zcc), "-S", str(c_file), "-o", str(s_file)], check=True, timeout=30)
            asm_text = s_file.read_text(encoding="utf-8")
            self.assertIn("getpid", asm_text)
            subprocess.run(["gcc", "-O0", "-no-pie", str(s_file), "-o", str(out_bin)], check=True, timeout=30)
            res = subprocess.run([str(out_bin)], check=False, timeout=15)
            self.assertEqual(res.returncode, 0)

    def test_03_weak_symbol_attribute_override(self) -> None:
        tu_weak = """
__attribute__((weak)) int g_weak_counter = 10;
__attribute__((weak)) int weak_hook(int x) {
    return x + 1;
}
int call_weak_hook(int x) {
    return weak_hook(x) + g_weak_counter;
}
"""
        tu_strong = """
extern int g_weak_counter;
int g_weak_counter = 100;
int call_weak_hook(int x);
int weak_hook(int x) {
    return x * 3;
}
int main(void) {
    int v = call_weak_hook(7);
    return (v == 121) ? 0 : 1;
}
"""
        with tempfile.TemporaryDirectory(prefix="autarkeia_weak_") as td:
            tdp = Path(td)
            c1, s1, o1 = tdp / "w1.c", tdp / "w1.s", tdp / "w1.o"
            c2, s2, o2 = tdp / "w2.c", tdp / "w2.s", tdp / "w2.o"
            bin_p = tdp / "weak_bin"
            c1.write_text(tu_weak, encoding="utf-8")
            c2.write_text(tu_strong, encoding="utf-8")
            subprocess.run([str(self.zcc), "-S", str(c1), "-o", str(s1)], check=True, timeout=30)
            subprocess.run([str(self.zcc), "-S", str(c2), "-o", str(s2)], check=True, timeout=30)
            s1_text = s1.read_text(encoding="utf-8")
            self.assertIn(".weak weak_hook", s1_text)
            self.assertIn(".weak g_weak_counter", s1_text)
            subprocess.run(["gcc", "-O0", "-no-pie", "-c", str(s1), "-o", str(o1)], check=True, timeout=30)
            subprocess.run(["gcc", "-O0", "-no-pie", "-c", str(s2), "-o", str(o2)], check=True, timeout=30)
            subprocess.run(["gcc", "-O0", "-no-pie", "-o", str(bin_p), str(o1), str(o2)], check=True, timeout=30)
            res = subprocess.run([str(bin_p)], check=False, timeout=15)
            self.assertEqual(res.returncode, 0)

    def test_04_local_array_partial_zero_init(self) -> None:
        src = """
void dirty_stack(void) {
    volatile unsigned char trash[2560];
    for (int i = 0; i < 2560; i++) {
        trash[i] = 0xA5;
    }
}

int check_small_array(void) {
    int small[16] = {7};
    if (small[0] != 7) return 1;
    for (int i = 1; i < 16; i++) {
        if (small[i] != 0) return 2;
    }
    return 0;
}

int check_large_array(void) {
    int large[512] = {42};
    char bytes[301] = {5};
    if (large[0] != 42) return 3;
    for (int i = 1; i < 512; i++) {
        if (large[i] != 0) return 4;
    }
    if (bytes[0] != 5) return 5;
    for (int i = 1; i < 301; i++) {
        if (bytes[i] != 0) return 6;
    }
    return 0;
}

int main(void) {
    dirty_stack();
    int r1 = check_small_array();
    if (r1 != 0) return r1;
    dirty_stack();
    int r2 = check_large_array();
    return r2;
}
"""
        with tempfile.TemporaryDirectory(prefix="autarkeia_arrzero_") as td:
            tdp = Path(td)
            c_file = tdp / "arrz.c"
            bin_p = tdp / "arrz_bin"
            c_file.write_text(src, encoding="utf-8")
            subprocess.run([str(self.zcc), str(c_file), "-o", str(bin_p)], check=True, timeout=30)
            res = subprocess.run([str(bin_p)], check=False, timeout=15)
            self.assertEqual(res.returncode, 0)

    def test_05_nested_aggregate_layout_and_offsets(self) -> None:
        src = """
struct InnerA {
    char tag;
    int vals[3];
    long long tail;
};
struct MiddleB {
    struct InnerA pair[2];
    unsigned short flags;
};
struct OuterC {
    struct MiddleB mid;
    int checksum;
};
int main(void) {
    struct OuterC obj = {0};
    obj.mid.pair[0].tag = 5;
    obj.mid.pair[1].vals[2] = 42;
    obj.mid.pair[1].tail = 1000LL;
    obj.mid.flags = 9;
    obj.checksum = obj.mid.pair[0].tag + obj.mid.pair[1].vals[2] + (int)obj.mid.pair[1].tail + obj.mid.flags;
    if (sizeof(struct OuterC) < sizeof(struct MiddleB) + sizeof(int)) return 1;
    return (obj.checksum == 1056) ? 0 : 2;
}
"""
        with tempfile.TemporaryDirectory(prefix="logos_nested_") as td:
            tdp = Path(td)
            c_file = tdp / "nested.c"
            s_file = tdp / "nested.s"
            bin_p = tdp / "nested_bin"
            c_file.write_text(src, encoding="utf-8")
            subprocess.run([str(self.zcc), "-S", str(c_file), "-o", str(s_file)], check=True, timeout=30)
            subprocess.run(["gcc", "-O0", "-no-pie", str(s_file), "-o", str(bin_p)], check=True, timeout=30)
            res = subprocess.run([str(bin_p)], check=False, timeout=15)
            self.assertEqual(res.returncode, 0)

    def test_06_wasm32_target_size_constraints(self) -> None:
        src = """
struct WasmRec {
    int a;
    long long b;
    char buf[16];
};
int check_wasm_sizes(void) {
    struct WasmRec r;
    r.a = 12;
    r.b = 30;
    return (sizeof(void*) == 4 && sizeof(r) >= 28) ? (r.a + (int)r.b) : -1;
}
"""
        with tempfile.TemporaryDirectory(prefix="logos_wasm32_") as td:
            tdp = Path(td)
            c_file = tdp / "wasm_sz.c"
            wasm_file = tdp / "wasm_sz.wasm"
            c_file.write_text(src, encoding="utf-8")
            subprocess.run([str(self.zcc), "--target=wasm32", str(c_file), "-o", str(wasm_file)], check=True, timeout=30)
            raw = wasm_file.read_bytes()
            self.assertEqual(raw[:8], b"\x00asm\x01\x00\x00\x00")
            node_bin = shutil.which("node") or (
                "/home/ZKAEDI/.local/bin/node" if Path("/home/ZKAEDI/.local/bin/node").is_file() else None
            )
            if node_bin:
                js = (
                    "const fs=require('fs');"
                    "const b=fs.readFileSync(process.argv[1]);"
                    "WebAssembly.instantiate(b,{}).then(m=>{"
                    "const v=m.instance.exports.check_wasm_sizes();"
                    "if(v!==42){process.exit(2);}"
                    "}).catch(e=>{console.error(e);process.exit(3);});"
                )
                nres = subprocess.run([node_bin, "-e", js, str(wasm_file)], check=False, timeout=15)
                self.assertEqual(nres.returncode, 0)

    def test_07_weak_symbol_default_when_unoverridden(self) -> None:
        tu_weak = """
__attribute__((weak)) int g_weak_def = 55;
__attribute__((weak)) int weak_fn(int x) {
    return x + 5;
}
"""
        tu_caller = """
extern int g_weak_def;
int weak_fn(int x);
int main(void) {
    return (weak_fn(10) + g_weak_def == 70) ? 0 : 1;
}
"""
        with tempfile.TemporaryDirectory(prefix="logos_weakdef_") as td:
            tdp = Path(td)
            c1, s1, o1 = tdp / "wd1.c", tdp / "wd1.s", tdp / "wd1.o"
            c2, s2, o2 = tdp / "wd2.c", tdp / "wd2.s", tdp / "wd2.o"
            bin_p = tdp / "weakdef_bin"
            c1.write_text(tu_weak, encoding="utf-8")
            c2.write_text(tu_caller, encoding="utf-8")
            subprocess.run([str(self.zcc), "-S", str(c1), "-o", str(s1)], check=True, timeout=30)
            subprocess.run([str(self.zcc), "-S", str(c2), "-o", str(s2)], check=True, timeout=30)
            subprocess.run(["gcc", "-O0", "-no-pie", "-c", str(s1), "-o", str(o1)], check=True, timeout=30)
            subprocess.run(["gcc", "-O0", "-no-pie", "-c", str(s2), "-o", str(o2)], check=True, timeout=30)
            subprocess.run(["gcc", "-O0", "-no-pie", "-o", str(bin_p), str(o1), str(o2)], check=True, timeout=30)
            res = subprocess.run([str(bin_p)], check=False, timeout=15)
            self.assertEqual(res.returncode, 0)

    def test_08_partial_local_array_nested_2d_and_struct_array(self) -> None:
        src = """
struct Cell {
    int a;
    long long b;
};
void dirty_stack2(void) {
    volatile unsigned char trash[3072];
    for (int i = 0; i < 3072; i++) trash[i] = 0x5A;
}
int check_nested_arrs(void) {
    int mat[4][8] = { {11, 22}, {33} };
    struct Cell cells[10] = { {7, 8} };
    if (mat[0][0] != 11 || mat[0][1] != 22 || mat[1][0] != 33) return 1;
    for (int r = 0; r < 4; r++) {
        for (int c = 0; c < 8; c++) {
            if ((r == 0 && (c == 0 || c == 1)) || (r == 1 && c == 0)) continue;
            if (mat[r][c] != 0) return 2;
        }
    }
    if (cells[0].a != 7 || cells[0].b != 8) return 3;
    for (int i = 1; i < 10; i++) {
        if (cells[i].a != 0 || cells[i].b != 0) return 4;
    }
    return 0;
}
int main(void) {
    dirty_stack2();
    return check_nested_arrs();
}
"""
        with tempfile.TemporaryDirectory(prefix="logos_nestarr_") as td:
            tdp = Path(td)
            c_file = tdp / "na.c"
            s_file = tdp / "na.s"
            bin_p = tdp / "na_bin"
            c_file.write_text(src, encoding="utf-8")
            subprocess.run([str(self.zcc), "-S", str(c_file), "-o", str(s_file)], check=True, timeout=30)
            subprocess.run(["gcc", "-O0", "-no-pie", str(s_file), "-o", str(bin_p)], check=True, timeout=30)
            res = subprocess.run([str(bin_p)], check=False, timeout=15)
            self.assertEqual(res.returncode, 0)

    def test_09_posix_getpid_matches_child_pid(self) -> None:
        src = """
#include <stdio.h>
#include <unistd.h>
int main(void) {
    printf("%d\\n", getpid());
    return 0;
}
"""
        with tempfile.TemporaryDirectory(prefix="logos_pidmatch_") as td:
            tdp = Path(td)
            c_file = tdp / "pidm.c"
            s_file = tdp / "pidm.s"
            bin_p = tdp / "pidm_bin"
            c_file.write_text(src, encoding="utf-8")
            subprocess.run([str(self.zcc), "-S", str(c_file), "-o", str(s_file)], check=True, timeout=30)
            subprocess.run(["gcc", "-O0", "-no-pie", str(s_file), "-o", str(bin_p)], check=True, timeout=30)
            proc = subprocess.Popen([str(bin_p)], stdout=subprocess.PIPE, text=True)
            out, _ = proc.communicate(timeout=15)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(int(out.strip()), proc.pid)


if __name__ == "__main__":
    unittest.main()
