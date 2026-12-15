#!/usr/bin/env python3
"""H10 — Upstream Workloads + G72 Translation Validation runner."""
from __future__ import annotations

import json
import subprocess
import tempfile
import time
from pathlib import Path

LUA_CONFORMANCE_SCRIPT = r'''
local function fib(n)
    if n < 2 then return n end
    return fib(n - 1) + fib(n - 2)
end
local t = {}
for i = 1, 200 do
    t[i] = (i * 17 + fib(i % 14)) % 65536
end
local sum = 0
for k, v in ipairs(t) do
    sum = (sum * 131 + v) % 4294967296
end
local co = coroutine.create(function(x)
    for i = 1, 5 do
        coroutine.yield(x + i * i)
    end
    return 999
end)
local csum = 0
while true do
    local ok, val = coroutine.resume(co, 10)
    if not ok then break end
    csum = csum * 17 + val
    if coroutine.status(co) == "dead" then break end
end
local ok, err = pcall(function() error("boom") end)
print(string.format("LUA_OK:%d:%d:%s:%d", sum, csum, tostring(ok), string.find(err, "boom") or -1))
'''


def run_lua_conformance(root: Path) -> dict:
    lua_src_dir = root / "third_party" / "upstream_deps" / "lua-5.4.6" / "src"
    c_files = sorted(
        p for p in lua_src_dir.glob("*.c")
        if p.name not in ("luac.c",)
    )
    if not c_files:
        raise FileNotFoundError(f"Lua sources not found under {lua_src_dir}")

    zcc = root / "zcc"
    with tempfile.TemporaryDirectory(prefix="zcc_h10_lua_") as td:
        tdp = Path(td)
        # Compile with GCC -O2
        gcc_bin = tdp / "lua_gcc"
        subprocess.run(
            ["gcc", "-O2", "-w", "-DLUA_USE_POSIX", f"-I{lua_src_dir}", *[str(p) for p in c_files], "-o", str(gcc_bin), "-lm", "-ldl"],
            check=True, timeout=120,
        )
        # Compile with ZCC -O2 (-c + gcc -no-pie)
        z_objs = []
        for cf in c_files:
            obj = tdp / f"{cf.stem}.o"
            subprocess.run(
                [str(zcc), "-O2", "-DLUA_USE_POSIX", "-c", f"-I{lua_src_dir}", "-o", str(obj), str(cf)],
                check=True, timeout=60,
            )
            z_objs.append(str(obj))
        zcc_bin = tdp / "lua_zcc"
        subprocess.run(
            ["gcc", "-no-pie", *z_objs, "-o", str(zcc_bin), "-lm", "-ldl"],
            check=True, timeout=60,
        )
        scr = tdp / "conf.lua"
        scr.write_text(LUA_CONFORMANCE_SCRIPT, encoding="utf-8")
        out_g = subprocess.run([str(gcc_bin), str(scr)], capture_output=True, text=True, check=True, timeout=30).stdout.strip()
        out_z = subprocess.run([str(zcc_bin), str(scr)], capture_output=True, text=True, check=True, timeout=30).stdout.strip()
        if out_g != out_z or not out_z.startswith("LUA_OK:"):
            raise RuntimeError(f"Lua conformance mismatch: gcc={out_g!r} vs zcc={out_z!r}")
        return {
            "files_compiled": len(c_files),
            "gcc_output": out_g,
            "zcc_output": out_z,
            "verdict": "PASS",
        }


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    suites = [
        ("g72_translation_validation", ["tools/beltistos_translation_validation.py"], "evidence/beltistos_g72_tv.json"),
        ("quickjs", ["tools/arete_g77_quickjs.py"], None),
        ("sqlite", ["tools/arete_g78_sqlite_expanded.py"], None),
        ("zlib", ["tools/tachys_t3_zlib.py"], None),
        ("cjson", ["tools/tachys_t3_cjson.py"], None),
    ]
    t0 = time.time()
    records = {}
    all_pass = True

    for name, cmd_tail, _ in suites:
        print(f"[H10] Running {name} ({cmd_tail[0]})...", flush=True)
        st = time.time()
        res = subprocess.run(
            ["/usr/bin/python3", "-O", "-B", *cmd_tail],
            cwd=str(root), capture_output=True, text=True, timeout=300,
        )
        ok = (res.returncode == 0)
        if not ok:
            all_pass = False
        tail = "\n".join(res.stdout.strip().splitlines()[-8:])
        err_tail = "\n".join(res.stderr.strip().splitlines()[-8:])
        records[name] = {
            "script": cmd_tail[0],
            "returncode": res.returncode,
            "elapsed_s": round(time.time() - st, 2),
            "stdout_tail": tail,
            "stderr_tail": err_tail,
            "verdict": "PASS" if ok else "FAIL",
        }
        print(f"[H10] {name}: verdict={'PASS' if ok else 'FAIL'} ({time.time() - st:.1f}s)", flush=True)

    print("[H10] Running Lua 5.4.6 conformance...", flush=True)
    try:
        lua_rec = run_lua_conformance(root)
    except Exception as exc:
        lua_rec = {"verdict": "FAIL", "error": str(exc)}
        all_pass = False
    records["lua_conformance"] = lua_rec
    print(f"[H10] lua_conformance: {lua_rec.get('verdict')}", flush=True)

    out_doc = {
        "gate": "H10",
        "elapsed_s": round(time.time() - t0, 2),
        "suites": records,
        "verdict": "PASS" if all_pass else "FAIL",
    }
    out_p = root / "evidence" / "hypertachys_omega" / "H10_UPSTREAM_WORKLOADS.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(out_doc, indent=2) + "\n", encoding="utf-8")
    print(f"H10_DONE verdict={out_doc['verdict']}", flush=True)
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
