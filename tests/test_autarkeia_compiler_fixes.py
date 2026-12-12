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


if __name__ == "__main__":
    unittest.main()
