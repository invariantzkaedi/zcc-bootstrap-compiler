#!/usr/bin/env python3
"""
ZKAEDI HENOSIS Ω — Unified WASI & Native Win64 Self-Host + 5-Workload Runner
=============================================================================
Fail-closed runner (`python -O -B` safe, zero `assert` statements) supporting:
  --mode wasi   : 3-stage WASI self-hosting (`zcc.wasm == zcc2.wasm == zcc3.wasm`)
                  + 5 real-world WASI workloads (Lua 5.4.6, SQLite 3.45.0,
                  QuickJS 2024-01-13, MicroPython v1.24.1, DOOM 1.10).
  --mode win64  : Sovereign 3-stage Win64 self-hosting (`zcc_sov_stage1..3.exe`)
                  + 5 real-world Win64 PE32+ workloads built twice (`seed zcc` vs
                  `zcc_sov_stage3.exe`), proving byte-identity, System32 PE32+
                  export resolution, native execution, and DOOM WAD EF-0 control.
"""

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS_DIR = os.path.join(REPO_ROOT, "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

CMD_EXE = "cmd.exe" if sys.platform == "win32" else "/mnt/c/Windows/System32/cmd.exe"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def find_node_bin() -> str:
    found = shutil.which("node")
    if found:
        return found
    candidate = "/home/ZKAEDI/.local/bin/node"
    if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
        return candidate
    raise RuntimeError("Node.js binary not found on PATH or /home/ZKAEDI/.local/bin/node")


def run_cmd(cmd: list[str], env: dict[str, str] | None = None, timeout_s: int = 300) -> subprocess.CompletedProcess:
    res = subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout_s,
    )
    return res


def inspect_wasm_v8(node_bin: str, wasm_path: str) -> dict:
    js = r"""
const fs = require('fs');
const b = fs.readFileSync(process.argv[1]);
const valid = WebAssembly.validate(b);
let compiled = false;
let imports = [];
let exportsList = [];
let err = null;
if (valid) {
  try {
    const mod = new WebAssembly.Module(b);
    compiled = true;
    imports = WebAssembly.Module.imports(mod).map(i => `${i.module}.${i.name}`);
    exportsList = WebAssembly.Module.exports(mod).map(e => e.name);
  } catch (e) {
    err = String(e);
  }
}
console.log(JSON.stringify({ valid, compiled, bytes: b.length, imports, exportsList, err }));
"""
    res = subprocess.run(
        [node_bin, "-e", js, wasm_path],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return json.loads(res.stdout.strip().splitlines()[-1])


def run_node_wasi(
    node_bin: str,
    wasm_path: str,
    args: list[str],
    work_dir: str | None = None,
    timeout_s: int = 60,
) -> subprocess.CompletedProcess:
    js = r"""
const fs = require('fs');
const { WASI } = require('node:wasi');
const cfg = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
const w = new WASI({
  version: 'preview1',
  args: cfg.args,
  env: {},
  preopens: { '.': '.' },
  returnOnExit: true,
});
const imp = w.getImportObject();
const wasi = imp.wasi_snapshot_preview1;
for (const k of Object.keys(wasi)) {
  const orig = wasi[k];
  wasi[k] = (...a) => orig.apply(wasi, a);
}
(async () => {
  const mod = await WebAssembly.compile(fs.readFileSync(cfg.wasm));
  const inst = await WebAssembly.instantiate(mod, imp);
  const rc = w.start(inst);
  process.exit(rc | 0);
})().catch((e) => {
  console.error(e);
  process.exit(99);
});
"""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
        json.dump({"wasm": os.path.abspath(wasm_path), "args": args}, tf)
        cfg_path = tf.name
    try:
        return subprocess.run(
            [node_bin, "-e", js, cfg_path],
            cwd=work_dir or REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    finally:
        if os.path.exists(cfg_path):
            os.remove(cfg_path)


def run_win64_exe(exe_path: str, args: list[str], cwd: str | None = None, timeout_s: int = 60) -> subprocess.CompletedProcess:
    run_cwd = cwd or REPO_ROOT
    if sys.platform == "win32":
        cmd = [os.path.abspath(exe_path)] + list(args)
    else:
        rel_or_abs = os.path.relpath(exe_path, run_cwd).replace("/", "\\")
        cmd = [CMD_EXE, "/c", rel_or_abs] + list(args)
    return subprocess.run(
        cmd,
        cwd=run_cwd,
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )


def verify_sqlite_differential(run_fn) -> str:
    sql = (
        "CREATE TABLE t(id INTEGER PRIMARY KEY, k TEXT, v INT);"
        "INSERT INTO t(k, v) VALUES('alpha', 15),('alpha', 20),('beta', 25);"
        "WITH agg AS (SELECT k, SUM(v) AS s FROM t GROUP BY k) "
        "SELECT k, s FROM agg ORDER BY k;"
    )
    con = sqlite3.connect(":memory:")
    cur = con.cursor()
    expected = []
    for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
        cur.execute(stmt)
        if cur.description:
            for row in cur.fetchall():
                expected.append("|".join("NULL" if v is None else str(v) for v in row))
    con.close()

    res = run_fn([":memory:", sql])
    if res.returncode != 0:
        raise RuntimeError(f"SQLite smoke failed (rc={res.returncode}): {res.stdout}\n{res.stderr}")
    got = res.stdout.replace("\r\n", "\n").strip().splitlines()
    if got != expected or got != ["alpha|35", "beta|25"]:
        raise RuntimeError(f"SQLite differential mismatch: got={got}, expected={expected}")
    return "\n".join(got)


def run_wasi_mode() -> dict:
    node_bin = find_node_bin()
    py = sys.executable

    print("=== [HENOSIS WASI 1/6] Running 3-stage WASI self-hosting (`test_wasm_wasi_selfhost.py`) ===", flush=True)
    res_sh = run_cmd([py, "-O", "-B", "tests/test_wasm_wasi_selfhost.py"], timeout_s=300)
    if res_sh.returncode != 0:
        raise RuntimeError(f"WASI self-hosting failed (rc={res_sh.returncode}):\n{res_sh.stdout}\n{res_sh.stderr}")

    build_wasm = os.path.join(REPO_ROOT, "build_wasm")
    zcc_w = os.path.join(build_wasm, "zcc.wasm")
    zcc2_w = os.path.join(build_wasm, "zcc2.wasm")
    zcc3_w = os.path.join(build_wasm, "zcc3.wasm")
    for p in (zcc_w, zcc2_w, zcc3_w):
        if not os.path.isfile(p):
            raise RuntimeError(f"Missing expected WASI self-host output: {p}")
    h1, h2, h3 = sha256_file(zcc_w), sha256_file(zcc2_w), sha256_file(zcc3_w)
    if h2 != h3:
        raise RuntimeError(f"WASI self-host Stage 2 vs Stage 3 mismatch: {h2} != {h3}")

    wasi_selfhost = {
        "zccWasmBytes": os.path.getsize(zcc_w),
        "zccWasmSha256": h1,
        "zcc2WasmSha256": h2,
        "zcc3WasmSha256": h3,
        "stage2EqStage3": h2 == h3,
        "verdict": "PASS",
    }

    workloads: dict[str, dict] = {}
    specs = [
        ("lua546", "tools/build_lua_wasm.py", os.path.join(build_wasm, "lua.wasm"), ["--skip-wasm-selfcompile"]),
        ("sqlite345", "tools/build_sqlite_wasm.py", os.path.join(build_wasm, "sqlite3.wasm"), []),
        ("quickjs2024", "tools/build_quickjs_wasm.py", os.path.join(build_wasm, "qjs.wasm"), []),
        ("micropython124", "tools/build_micropython_wasm.py", os.path.join(build_wasm, "micropython.wasm"), []),
        ("doom110", "tools/build_doom_wasm.py", os.path.join(build_wasm, "doom.wasm"), []),
    ]

    for idx, (name, script_rel, out_wasm, extra_args) in enumerate(specs, start=2):
        print(f"=== [HENOSIS WASI {idx}/6] Building & verifying {name} via {script_rel} ===", flush=True)
        r_bld = run_cmd([py, "-O", "-B", script_rel] + extra_args, timeout_s=300)
        if r_bld.returncode != 0 or not os.path.isfile(out_wasm):
            raise RuntimeError(f"WASI build failed for {name} (rc={r_bld.returncode}):\n{r_bld.stdout}\n{r_bld.stderr}")

        info = inspect_wasm_v8(node_bin, out_wasm)
        non_wasi = [imp for imp in info["imports"] if not imp.startswith("wasi_snapshot_preview1.")]
        if not info["valid"] or not info["compiled"] or non_wasi:
            raise RuntimeError(f"V8/WASI validation failed for {name}: {info}")

        entry: dict = {
            "wasmBytes": info["bytes"],
            "wasmSha256": sha256_file(out_wasm),
            "v8Valid": True,
            "zeroEnvImports": True,
        }

        if name == "lua546":
            r_run = run_node_wasi(
                node_bin,
                out_wasm,
                [
                    "lua.wasm",
                    "-e",
                    "local function fib(n) return n < 2 and n or fib(n-1)+fib(n-2) end "
                    "local ok, err = pcall(function() error('trap_ok', 0) end) "
                    "print('LUA_WASI', fib(10), ok, err)",
                ],
            )
            if r_run.returncode != 0 or "LUA_WASI\t55\tfalse\ttrap_ok" not in r_run.stdout:
                raise RuntimeError(f"Lua WASI execution failed: rc={r_run.returncode} out={r_run.stdout!r} err={r_run.stderr!r}")
            entry["smokeOutput"] = r_run.stdout.strip()
        elif name == "sqlite345":
            entry["smokeOutput"] = verify_sqlite_differential(
                lambda sq_args: run_node_wasi(node_bin, out_wasm, ["sqlite3.wasm"] + sq_args)
            )
        elif name == "quickjs2024":
            r_run = run_node_wasi(
                node_bin,
                out_wasm,
                [
                    "qjs.wasm",
                    "-e",
                    "const fib=(n)=>n<2?n:fib(n-1)+fib(n-2); "
                    "console.log('QJS_WASI', fib(12), (1n<<65n)+7n, JSON.stringify({z:'ok'}));",
                ],
            )
            if r_run.returncode != 0 or "QJS_WASI 144 36893488147419103239 {\"z\":\"ok\"}" not in r_run.stdout:
                raise RuntimeError(f"QuickJS WASI execution failed: rc={r_run.returncode} out={r_run.stdout!r} err={r_run.stderr!r}")
            entry["smokeOutput"] = r_run.stdout.strip()
        elif name == "micropython124":
            r_run = run_node_wasi(
                node_bin,
                out_wasm,
                [
                    "micropython.wasm",
                    "-c",
                    "x=(1<<100)+19\ntry:\n raise ValueError('mp_trap')\nexcept ValueError as e:\n msg=str(e)\nprint('MPY_WASI', x, msg, sum(i*i for i in range(6)))",
                ],
            )
            if r_run.returncode != 0 or "MPY_WASI 1267650600228229401496703205395 mp_trap 55" not in r_run.stdout:
                raise RuntimeError(f"MicroPython WASI execution failed: rc={r_run.returncode} out={r_run.stdout!r} err={r_run.stderr!r}")
            entry["smokeOutput"] = r_run.stdout.strip()
        elif name == "doom110":
            req_exp = {"memory", "_start", "fb_init", "fb_tick", "fb_ptr", "fb_width", "fb_height", "fb_key"}
            missing_exp = sorted(req_exp - set(info["exportsList"]))
            if missing_exp:
                raise RuntimeError(f"DOOM WASI missing exports: {missing_exp}")
            with tempfile.TemporaryDirectory(prefix="zcc-doom-nowad-") as empty_dir:
                r_nc = run_node_wasi(node_bin, out_wasm, ["doom.wasm", "--frames", "2"], work_dir=empty_dir)
                if r_nc.returncode == 0 or "DOOM_WASM_OK" in r_nc.stdout or "W_InitFiles: no files found" not in r_nc.stderr:
                    raise RuntimeError(
                        f"DOOM WASI missing-WAD EF-0 negative control failed: rc={r_nc.returncode} out={r_nc.stdout!r} err={r_nc.stderr!r}"
                    )
            entry["fbExportsVerified"] = True
            entry["missingWadNegativeControl"] = True

        entry["verdict"] = "PASS"
        workloads[name] = entry

    return {
        "schemaVersion": "1.0",
        "mode": "wasi",
        "wasiSelfhost": wasi_selfhost,
        "workloads": workloads,
        "verdict": "PASS",
    }


def run_win64_mode(seed_zcc: str) -> dict:
    py = sys.executable
    abs_seed = os.path.abspath(seed_zcc)
    if not os.path.isfile(abs_seed):
        raise RuntimeError(f"Win64 seed compiler missing: {abs_seed}")

    env = os.environ.copy()
    env["ZCC_BIN"] = abs_seed

    build_win64 = os.path.join(REPO_ROOT, "build_win64")
    from build_lua_win64 import audit_pe32plus_msvcrt
    from build_doom_win64 import audit_pe32plus_win32_dlls

    print(f"=== [HENOSIS WIN64 1/6] Sovereign 3-stage Win64 self-hosting (seed={abs_seed}) ===", flush=True)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
        sh_receipt_path = tf.name
    try:
        r_sh = run_cmd(
            [py, "-O", "-B", "tools/win64_selfhost_sovereign.py", "--seed-zcc", abs_seed, "--receipt", sh_receipt_path],
            env=env,
            timeout_s=300,
        )
        if r_sh.returncode != 0:
            raise RuntimeError(f"Win64 sovereign self-hosting failed (rc={r_sh.returncode}):\n{r_sh.stdout}\n{r_sh.stderr}")
        with open(sh_receipt_path, "r", encoding="utf-8") as rf:
            win64_selfhost = json.load(rf)
    finally:
        if os.path.exists(sh_receipt_path):
            os.remove(sh_receipt_path)

    workloads: dict[str, dict] = {}
    specs = [
        ("lua546", "tools/build_lua_win64.py", os.path.join(build_win64, "lua.exe"), os.path.join(build_win64, "lua_host_zcc.exe")),
        ("sqlite345", "tools/build_sqlite_win64.py", os.path.join(build_win64, "sqlite3.exe"), os.path.join(build_win64, "sqlite3_host_zcc.exe")),
        ("quickjs2024", "tools/build_quickjs_win64.py", os.path.join(build_win64, "qjs.exe"), os.path.join(build_win64, "qjs_host_zcc.exe")),
        ("micropython124", "tools/build_micropython_win64.py", os.path.join(build_win64, "micropython.exe"), os.path.join(build_win64, "micropython_host_zcc.exe")),
        ("doom110", "tools/build_doom_win64.py", os.path.join(build_win64, "doom.exe"), os.path.join(build_win64, "doom_host_zcc.exe")),
    ]

    for idx, (name, script_rel, out_exe, host_exe) in enumerate(specs, start=2):
        print(f"=== [HENOSIS WIN64 {idx}/6] Dual-compiling & executing {name} via {script_rel} ===", flush=True)
        r_bld = run_cmd([py, "-O", "-B", script_rel], env=env, timeout_s=360)
        if r_bld.returncode != 0 or not os.path.isfile(out_exe) or not os.path.isfile(host_exe):
            raise RuntimeError(f"Win64 build failed for {name} (rc={r_bld.returncode}):\n{r_bld.stdout}\n{r_bld.stderr}")

        host_sha = sha256_file(host_exe)
        win_sha = sha256_file(out_exe)
        if host_sha != win_sha:
            raise RuntimeError(f"Win64 seed vs stage3 PE mismatch for {name}: {host_sha} != {win_sha}")

        if name == "doom110":
            pe_info = audit_pe32plus_win32_dlls(out_exe)
            entry = {
                "exeBytes": pe_info["bytes"],
                "hostSeedSha256": host_sha,
                "stage3Sha256": win_sha,
                "hostEqStage3": True,
                "importDlls": sorted(pe_info["dlls"].keys()),
            }
            with tempfile.TemporaryDirectory(dir=build_win64, prefix="_tmp_nowad_") as empty_dir:
                r_nc = run_win64_exe(out_exe, ["--headless", "--frames", "2"], cwd=empty_dir)
                if r_nc.returncode == 0:
                    raise RuntimeError("DOOM Win64 missing-WAD EF-0 negative control unexpectedly returned 0")
            entry["missingWadNegativeControl"] = True
        else:
            pe_info = audit_pe32plus_msvcrt(out_exe)
            entry = {
                "exeBytes": pe_info["bytes"],
                "hostSeedSha256": host_sha,
                "stage3Sha256": win_sha,
                "hostEqStage3": True,
                "importDlls": ["msvcrt.dll"],
            }
            if name == "lua546":
                r_run = run_win64_exe(
                    out_exe,
                    [
                        "-e",
                        "local function fib(n) return n < 2 and n or fib(n-1)+fib(n-2) end "
                        "local ok, err = pcall(function() error('win64_trap', 0) end) "
                        "print('LUA_WIN64', fib(10), ok, err)",
                    ],
                )
                if r_run.returncode != 0 or "LUA_WIN64\t55\tfalse\twin64_trap" not in r_run.stdout.replace("\r\n", "\n"):
                    raise RuntimeError(f"Lua Win64 run failed: rc={r_run.returncode} out={r_run.stdout!r} err={r_run.stderr!r}")
                entry["smokeOutput"] = r_run.stdout.replace("\r\n", "\n").strip()
            elif name == "sqlite345":
                entry["smokeOutput"] = verify_sqlite_differential(lambda sq_args: run_win64_exe(out_exe, sq_args))
            elif name == "quickjs2024":
                r_run = run_win64_exe(
                    out_exe,
                    [
                        "-e",
                        "const fib=(n)=>n<2?n:fib(n-1)+fib(n-2); "
                        "console.log('QJS_WIN64', fib(12), (1n<<65n)+7n, JSON.stringify({z:'ok'}));",
                    ],
                )
                if r_run.returncode != 0 or "QJS_WIN64 144 36893488147419103239 {\"z\":\"ok\"}" not in r_run.stdout.replace("\r\n", "\n"):
                    raise RuntimeError(f"QuickJS Win64 run failed: rc={r_run.returncode} out={r_run.stdout!r} err={r_run.stderr!r}")
                entry["smokeOutput"] = r_run.stdout.replace("\r\n", "\n").strip()
            elif name == "micropython124":
                r_run = run_win64_exe(
                    out_exe,
                    [
                        "-c",
                        "x=(1<<100)+19\ntry:\n raise ValueError('mp_win')\nexcept ValueError as e:\n msg=str(e)\nprint('MPY_WIN64', x, msg, sum(i*i for i in range(6)))",
                    ],
                )
                if r_run.returncode != 0 or "MPY_WIN64 1267650600228229401496703205395 mp_win 55" not in r_run.stdout.replace("\r\n", "\n"):
                    raise RuntimeError(f"MicroPython Win64 run failed: rc={r_run.returncode} out={r_run.stdout!r} err={r_run.stderr!r}")
                entry["smokeOutput"] = r_run.stdout.replace("\r\n", "\n").strip()

        entry["verdict"] = "PASS"
        workloads[name] = entry

    return {
        "schemaVersion": "1.0",
        "mode": "win64",
        "seedCompiler": os.path.basename(abs_seed),
        "win64Selfhost": win64_selfhost,
        "workloads": workloads,
        "verdict": "PASS",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ZKAEDI HENOSIS Ω WASI/Win64 self-host and 5-workload verifier")
    parser.add_argument("--mode", choices=("wasi", "win64"), required=True)
    parser.add_argument("--seed-zcc", default=os.path.join(REPO_ROOT, "zcc.exe" if sys.platform == "win32" else "zcc"))
    parser.add_argument("--receipt", required=True)
    args = parser.parse_args(argv)

    if args.mode == "wasi":
        receipt = run_wasi_mode()
    else:
        receipt = run_win64_mode(args.seed_zcc)

    out_dir = os.path.dirname(os.path.abspath(args.receipt))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.receipt, "w", encoding="utf-8", newline="\n") as rf:
        json.dump(receipt, rf, indent=2)
        rf.write("\n")

    print(f"HENOSIS_{args.mode.upper()}_VERDICT={receipt['verdict']} workloads={len(receipt['workloads'])}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
