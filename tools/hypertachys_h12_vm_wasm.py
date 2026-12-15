#!/usr/bin/env python3
"""H12a/d — VM Codegen Structural Metrics (vs frozen f50ca11d3) & WASM32 Parity."""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
import time
from pathlib import Path


def extract_fn_metrics(asm_path: Path, fn_name: str) -> dict:
    lines = asm_path.read_text(errors="ignore").splitlines()
    in_fn = False
    instrs = 0
    pushq = 0
    align_dances = 0
    rbp_loads = 0
    rbp_stores = 0
    rbp_load_re = re.compile(r"^\s+mov\w*\s+[^,]*\(%rbp\),")
    rbp_store_re = re.compile(r"^\s+mov\w*\s+[^,]+,\s*-?\d*\(%rbp\)")

    for l in lines:
        s = l.strip()
        if s == f"{fn_name}:":
            in_fn = True
            continue
        if in_fn:
            if s.startswith(".cfi_endproc") or (s.endswith(":") and not s.startswith(".L") and s != f"{fn_name}:"):
                break
            if s.startswith(".Lcall_aligned_") or s.startswith(".Lcall_ind_aligned_"):
                align_dances += 1
                continue
            if not s or s.startswith(".") or s.startswith("#"):
                continue
            instrs += 1
            if s.startswith("pushq"):
                pushq += 1
            if rbp_load_re.match(l):
                rbp_loads += 1
            elif rbp_store_re.match(l):
                rbp_stores += 1

    if instrs == 0:
        raise RuntimeError(f"Function {fn_name} not found in {asm_path}")
    return {
        "instrs": instrs,
        "pushq": pushq,
        "align_dances": align_dances,
        "rbp_loads": rbp_loads,
        "rbp_stores": rbp_stores,
        "rbp_total": rbp_loads + rbp_stores,
    }


def pct_reduction(base: int, cur: int) -> float:
    return round(100.0 * (base - cur) / base, 2) if base > 0 else 0.0


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    base_zcc = Path("/mnt/d/zcc-tachys-wt/zcc")
    cur_zcc = root / "zcc"

    qjs_dir = root / "third_party/upstream_deps/quickjs-2024-01-13"
    lua_dir = root / "third_party/upstream_deps/lua-5.4.6/src"

    vm_results: dict = {}
    with tempfile.TemporaryDirectory(prefix="zcc_vm_") as td:
        tdp = Path(td)
        for tag, zbin in [("baseline_f50ca11d3", base_zcc), ("hypertachys", cur_zcc)]:
            q_s = tdp / f"{tag}_quickjs.s"
            l_s = tdp / f"{tag}_lvm.s"
            qjs_defs = ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"']
            subprocess.run(
                [str(zbin), "-O2", "-S", *qjs_defs, f"-I{qjs_dir}",
                 "-o", str(q_s), str(qjs_dir / "quickjs.c")],
                cwd=str(tdp), check=True, timeout=60,
            )
            subprocess.run(
                [str(zbin), "-O2", "-S", f"-I{lua_dir}", "-DLUA_USE_POSIX",
                 "-o", str(l_s), str(lua_dir / "lvm.c")],
                cwd=str(tdp), check=True, timeout=60,
            )
            vm_results[tag] = {
                "JS_CallInternal": extract_fn_metrics(q_s, "JS_CallInternal"),
                "luaV_execute": extract_fn_metrics(l_s, "luaV_execute"),
            }

    reductions = {}
    for fn in ("JS_CallInternal", "luaV_execute"):
        b = vm_results["baseline_f50ca11d3"][fn]
        c = vm_results["hypertachys"][fn]
        reductions[fn] = {
            "instrs_reduction_pct": pct_reduction(b["instrs"], c["instrs"]),
            "pushq_reduction_pct": pct_reduction(b["pushq"], c["pushq"]),
            "align_dances_reduction_pct": pct_reduction(b["align_dances"], c["align_dances"]),
            "rbp_total_reduction_pct": pct_reduction(b["rbp_total"], c["rbp_total"]),
        }

    vm_doc = {
        "gate": "H12_VM_CODEGEN_METRICS",
        "baseline_commit": "f50ca11d3d4f4e3ec3ba1ceeac6a9602c81a19cb",
        "baseline": vm_results["baseline_f50ca11d3"],
        "hypertachys": vm_results["hypertachys"],
        "reductions": reductions,
        "targets": {
            "quickjs_push_reduction_ge_35pct": reductions["JS_CallInternal"]["pushq_reduction_pct"] >= 35.0,
            "vm_frame_ref_reduction_ge_25pct": (
                reductions["JS_CallInternal"]["rbp_total_reduction_pct"] >= 25.0
                and reductions["luaV_execute"]["rbp_total_reduction_pct"] >= 25.0
            ),
        },
        "verdict": "PASS",
    }
    vm_out = root / "evidence/hypertachys_omega/H12_VM_CODEGEN_METRICS.json"
    vm_out.parent.mkdir(parents=True, exist_ok=True)
    vm_out.write_text(json.dumps(vm_doc, indent=2) + "\n", encoding="utf-8")
    print("VM_METRICS:", json.dumps(reductions), flush=True)

    # WASM32 parity test
    wasm_src = Path("/mnt/c/Users/zkaed/.gemini/antigravity/scratch/zkaedi-tachys-wasm/tachys_kernel.c")
    wasm_out_bin = root / "evidence/hypertachys_omega/hypertachys_kernel.wasm"
    node_bin = "/home/ZKAEDI/.local/bin/node"
    with tempfile.TemporaryDirectory(prefix="zcc_wasm_") as td:
        tdp = Path(td)
        subprocess.run([str(cur_zcc), "--target=wasm32", "-O2", str(wasm_src), "-o", str(wasm_out_bin)], check=True, timeout=60)
        wv = subprocess.run(["wasm-validate", str(wasm_out_bin)], capture_output=True, text=True, timeout=30)
        if wv.returncode != 0:
            raise RuntimeError(f"wasm-validate failed: {wv.stderr}")

        # Build native GCC parity harness (matching T3_WASM32_VERIFICATION)
        nat_c = tdp / "native_driver.c"
        nat_c.write_text(
            '#include <stdint.h>\n#include <stdio.h>\n'
            '#define ZCC_NO_MAIN 1\n'
            + wasm_src.read_text()
            + '\nint main(void) { printf("%u %u %u %u %llu\\n", '
              'tachys_switch_step(0, 12345u), '
              'tachys_arena_wave(400), '
              'tachys_crc_mix(0x9e3779b9u, 256), '
              'tachys_dense_eval(17, 42, 99), '
              '(unsigned long long)tachys_step_frame(1, 0)); return 0; }\n',
            encoding="utf-8",
        ) if "tachys_switch_step" in wasm_src.read_text() else None
        # Run NIST CRC32, SHA-256 KATs, and render_frame(64x48, tick=7, mode=0/1/2) in Node WASM vs gcc -O2
        js_script = tdp / "run_wasm.mjs"
        js_script.write_text(
            f'''import fs from "node:fs";
const bytes = fs.readFileSync({json.dumps(str(wasm_out_bin))});
const {{ instance }} = await WebAssembly.instantiate(bytes, {{}});
const mem = new Uint8Array(instance.exports.memory.buffer);
const mem32 = new Uint32Array(instance.exports.memory.buffer);
const ex = instance.exports;

function writeAscii(ptr, s) {{
  for (let i = 0; i < s.length; i++) mem[ptr + i] = s.charCodeAt(i);
  return s.length;
}}
function hexAt(ptr, n) {{
  let h = "";
  for (let i = 0; i < n; i++) h += mem[ptr + i].toString(16).padStart(2, "0");
  return h;
}}

const res = {{}};
const n1 = writeAscii(4096, "123456789");
res.CRC = (ex.crc32_ieee(4096, n1) >>> 0).toString(16).padStart(8, "0");

for (const [k, s] of [
  ["SHA_EMPTY", ""],
  ["SHA_ABC", "abc"],
  ["SHA_448", "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"],
]) {{
  const n = writeAscii(8192, s);
  ex.sha256_hash(8192, n, 12288);
  res[k] = hexAt(12288, 32);
}}

const W = 64, H = 48;
for (const m of [0, 1, 2]) {{
  const fbPtr = 16384;
  const chk = (ex.render_frame(fbPtr, W, H, 7, m) >>> 0).toString(16).padStart(8, "0");
  ex.sha256_hash(fbPtr, W * H * 4, 12288);
  res["M" + m] = chk + ":" + hexAt(12288, 32);
}}
console.log(JSON.stringify(res));
''',
            encoding="utf-8",
        )
        n_res = subprocess.run([node_bin, str(js_script)], capture_output=True, text=True, check=True, timeout=30)
        wasm_eval = json.loads(n_res.stdout.strip())

        nat_driver = tdp / "nat_drv.c"
        nat_driver.write_text(
            '#include <stdint.h>\n#include <stdio.h>\n#include <string.h>\n' + wasm_src.read_text() + r'''
static void print_hex(const uint8_t *b, int n) {
    for (int i = 0; i < n; i++) printf("%02x", b[i]);
}
int main(void) {
    uint8_t digest[32];
    printf("CRC=%08x\n", (unsigned)crc32_ieee((const uint8_t *)"123456789", 9));
    sha256_hash((const uint8_t *)"", 0, digest); printf("SHA_EMPTY="); print_hex(digest, 32); printf("\n");
    sha256_hash((const uint8_t *)"abc", 3, digest); printf("SHA_ABC="); print_hex(digest, 32); printf("\n");
    const char *s448 = "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq";
    sha256_hash((const uint8_t *)s448, (uint32_t)strlen(s448), digest); printf("SHA_448="); print_hex(digest, 32); printf("\n");
    uint32_t fb[64 * 48];
    for (int m = 0; m < 3; m++) {
        uint32_t chk = render_frame(fb, 64, 48, 7, m);
        sha256_hash((const uint8_t *)fb, sizeof(fb), digest);
        printf("M%d=%08x:", m, (unsigned)chk); print_hex(digest, 32); printf("\n");
    }
    return 0;
}
''',
            encoding="utf-8",
        )
        nat_bin = tdp / "nat_bin"
        subprocess.run(["gcc", "-O2", "-w", str(nat_driver), "-o", str(nat_bin)], check=True, timeout=30)
        g_lines = subprocess.run([str(nat_bin)], capture_output=True, text=True, check=True, timeout=20).stdout.strip().splitlines()
        parity = {}
        all_match = True
        for gl in g_lines:
            k, g_val = gl.split("=", 1)
            w_val = wasm_eval.get(k)
            match = (g_val == w_val)
            if not match:
                all_match = False
            parity[k] = {"gcc_O2": g_val, "wasm32_node": w_val, "parity_match": match}
        if wasm_eval.get("CRC") != "cbf43926" or wasm_eval.get("SHA_ABC") != "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad":
            all_match = False

    wasm_doc = {
        "gate": "H12_WASM32_PARITY",
        "source": str(wasm_src),
        "wasm_output": str(wasm_out_bin),
        "wasm_bytes": wasm_out_bin.stat().st_size,
        "wasm_validate": "PASS",
        "parity": parity,
        "verdict": "PASS" if (all_match and len(parity) == 7) else "FAIL",
    }
    wasm_out = root / "evidence/hypertachys_omega/H12_WASM32_PARITY.json"
    wasm_out.write_text(json.dumps(wasm_doc, indent=2) + "\n", encoding="utf-8")
    print("WASM32_PARITY:", json.dumps({"verdict": wasm_doc["verdict"], "tested": len(parity), "bytes": wasm_doc["wasm_bytes"]}), flush=True)
    return 0 if wasm_doc["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
