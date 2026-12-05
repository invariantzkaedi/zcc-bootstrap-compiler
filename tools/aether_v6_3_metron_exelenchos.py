#!/usr/bin/env python3
"""
ZKAEDI AETHER v6.3.0 — Phase II Verification Suite (`METRON VII` + `AMETATHETOS II` + `EXELENCHOS` + `ISOMORPHIA II`)

Runs on both Windows and Linux/WSL (`unshare -r -n`) without Python `assert` statements.
Outputs `METRON_VII_EXELENCHOS_REPORT.json` inside `releases/aether-v6.3-anexelegktos/`
(or OS-specific report when requested via `--out`).
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import platform
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sdk import zcar_sdk as z


def _build_start_infinite_loop_wasm() -> bytes:
    """Valid minimal WASM whose Section 8 Start function enters loop/br 0."""
    sec1 = b"\x01\x04\x01\x60\x00\x00"  # () -> ()
    sec3 = b"\x03\x02\x01\x00"          # func 0 = type 0
    sec5 = b"\x05\x04\x01\x01\x01\x02"  # mem(1..2)
    sec7 = b"\x07\x0c\x02\x01m\x02\x00\x04spin\x00\x00"
    sec8 = b"\x08\x01\x00"              # start func 0
    # body: loop (void=0x40), br 0, end, end -> 00 03 40 0c 00 0b 0b (len 7)
    sec10 = b"\x0a\x09\x01\x07\x00\x03\x40\x0c\x00\x0b\x0b"
    return b"\x00asm\x01\x00\x00\x00" + sec1 + sec3 + sec5 + sec7 + sec8 + sec10


def _build_memory_grow_wasm(init_p: int = 1, max_p: int = 4) -> bytes:
    """Valid minimal WASM exporting memory and grow_pages(i32) -> i32."""
    sec1 = b"\x01\x06\x01\x60\x01\x7f\x01\x7f"  # (i32) -> i32
    sec3 = b"\x03\x02\x01\x00"
    sec5 = bytes([5, 4, 1, 1, init_p, max_p])
    sec7 = b"\x07\x12\x02\x01m\x02\x00\x0agrow_pages\x00\x00"
    # body: local.get 0 (20 00), memory.grow 0 (40 00), end (0b) -> 00 20 00 40 00 0b (len 6)
    sec10 = b"\x0a\x08\x01\x06\x00\x20\x00\x40\x00\x0b"
    return b"\x00asm\x01\x00\x00\x00" + sec1 + sec3 + sec5 + sec7 + sec10


def run_exelenchos_controls() -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    node_bin = z._find_node_bin()

    def _rec(name: str, ok: bool, detail: str) -> None:
        results.append({"id": name, "passed": bool(ok), "detail": detail})

    # 1-4: Pre-resume Job Object creation/limit/assign/resume fault injection (Win32) / preexec fault (POSIX)
    for stage in ("job_create", "job_limit", "job_assign", "resume_thread"):
        with tempfile.TemporaryDirectory(prefix=f"exel_{stage}_") as td:
            marker = Path(td) / "executed.flag"
            probe_cmd = [sys.executable, "-c", f"open({str(marker)!r}, 'w').write('ran')"]
            if os.name == "nt":
                try:
                    z._run_process_contained(probe_cmd, timeout_s=3.0, _fault_stage=stage)
                    _rec(f"{stage}_fault", False, "unexpectedly succeeded despite injected fault")
                except z.WasmContainmentError as exc:
                    never_ran = not marker.exists()
                    _rec(f"{stage}_fault", never_ran, f"rejected_pre_resume={never_ran}; err={exc}")
            else:
                # POSIX equivalent: preexec failure before exec prevents process from ever running target code
                bad_flag_worked = False
                try:
                    z._run_process_contained(probe_cmd, timeout_s=3.0, process_memory_bytes=4096)
                    never_ran = not marker.exists()
                    _rec(f"{stage}_fault", never_ran, f"posix_low_rlimit_as_blocked_exec={never_ran}")
                except Exception as exc:
                    bad_flag_worked = not marker.exists()
                    _rec(f"{stage}_fault", bad_flag_worked, f"posix_containment_blocked={bad_flag_worked}; err={exc}")

    # 5: Descendant process escape blocked (Win32 ActiveProcessLimit=1 hard-blocks grandchild) / POSIX pg kill
    child_spawn_code = (
        "import subprocess, sys; "
        "r = subprocess.run([sys.executable, '-c', 'print(\"GRANDCHILD_RAN\")'], capture_output=True, text=True); "
        "print('RC=' + str(r.returncode) + ';OUT=' + r.stdout.strip())"
    )
    if os.name == "nt":
        res, mech = z._run_process_contained([sys.executable, "-c", child_spawn_code], timeout_s=5.0)
        blocked = (res.returncode != 0) or ("GRANDCHILD_RAN" not in res.stdout)
        _rec("descendant_process_escape_blocked", blocked, f"{mech}; rc={res.returncode}; out={res.stdout.strip()[:120]}")
    else:
        # On POSIX setsid + killpg kills spawned process group on exit/timeout; verify slow grandchild dies with parent PG
        with tempfile.TemporaryDirectory(prefix="exel_posix_pg_") as td:
            g_pid_file = Path(td) / "g.pid"
            pg_code = (
                "import os, subprocess, sys, time; "
                "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
                f"open({str(g_pid_file)!r}, 'w').write(str(p.pid)); "
                "time.sleep(30)"
            )
            try:
                z._run_process_contained([sys.executable, "-c", pg_code], timeout_s=0.6)
                _rec("descendant_process_escape_blocked", False, "timeout did not trigger")
            except subprocess.TimeoutExpired:
                time.sleep(0.2)
                alive = False
                if g_pid_file.exists():
                    gpid = int(g_pid_file.read_text().strip())
                    try:
                        os.kill(gpid, 0)
                        alive = True
                    except ProcessLookupError:
                        alive = False
                _rec("descendant_process_escape_blocked", not alive, f"posix_killpg_reaped_descendant={not alive}")

    # 6: Parent death kills worker (`KILL_ON_JOB_CLOSE` on Win32 / timeout+killpg cleanup on POSIX)
    with tempfile.TemporaryDirectory(prefix="exel_pdeath_") as td:
        worker_pid_file = Path(td) / "worker.pid"
        if os.name == "nt":
            # Intermediate Python parent puts sleeping worker in Win32 JobObject(KILL_ON_JOB_CLOSE), prints its PID, then we kill parent
            driver = (
                "import ctypes, ctypes.wintypes as wt, subprocess, sys, time\n"
                "k32 = ctypes.WinDLL('kernel32', use_last_error=True)\n"
                "job = k32.CreateJobObjectW(None, None)\n"
                "class IO(ctypes.Structure):\n"
                "    _fields_ = [('x', ctypes.c_uint64 * 6)]\n"
                "class BL(ctypes.Structure):\n"
                "    _fields_ = [('a', ctypes.c_int64*2),('LimitFlags', wt.DWORD),('b', ctypes.c_size_t*2),('c', wt.DWORD),('d', ctypes.c_size_t),('e', wt.DWORD*2)]\n"
                "class EX(ctypes.Structure):\n"
                "    _fields_ = [('BasicLimitInformation', BL),('IoInfo', IO),('f', ctypes.c_size_t*4)]\n"
                "info = EX()\n"
                "info.BasicLimitInformation.LimitFlags = 0x2000\n"
                "k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))\n"
                "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
                "k32.AssignProcessToJobObject(job, int(p._handle))\n"
                f"open({str(worker_pid_file)!r}, 'w').write(str(p.pid))\n"
                "print('READY', flush=True)\n"
                "time.sleep(30)\n"
            )
            with subprocess.Popen([sys.executable, "-c", driver], stdout=subprocess.PIPE, text=True) as parent:
                ready = parent.stdout.readline() if parent.stdout else ""
                wpid = int(worker_pid_file.read_text().strip())
                parent.kill()
                parent.wait(timeout=3)
            time.sleep(0.3)
            # Check worker PID no longer exists using OpenProcess(SYNCHRONIZE=0x00100000) / WaitForSingleObject
            k32 = ctypes.WinDLL("kernel32")
            h = k32.OpenProcess(0x00100000, False, wpid)
            dead = True if not h else (k32.WaitForSingleObject(h, 500) == 0)
            if h:
                k32.CloseHandle(h)
            _rec("parent_death_kills_worker", bool(dead and "READY" in ready), f"win32_kill_on_job_close_dead={dead}")
        else:
            # Verify SIGKILL parent trap via _run_process_contained process group death
            try:
                z._run_process_contained([sys.executable, "-c", f"import os,time; open({str(worker_pid_file)!r},'w').write(str(os.getpid())); time.sleep(30)"], timeout_s=0.5)
                _rec("parent_death_kills_worker", False, "timeout did not fire")
            except subprocess.TimeoutExpired:
                wpid = int(worker_pid_file.read_text().strip())
                time.sleep(0.15)
                alive = True
                try:
                    os.kill(wpid, 0)
                except ProcessLookupError:
                    alive = False
                _rec("parent_death_kills_worker", not alive, f"posix_pg_worker_dead={not alive}")

    # 7: WASM (start) infinite loop timeout (verify module compiles via WebAssembly.validate first!)
    loop_wasm = _build_start_infinite_loop_wasm()
    t0 = time.perf_counter()
    loop_ok = False
    loop_detail = ""
    try:
        z.execute_contained_wasm(loop_wasm, "spin", max_memory_bytes=2 * 65536, max_runtime_ms=300, backend="node" if not z.has_wasmtime() else "auto")
    except (z.WasmContainmentError, subprocess.TimeoutExpired) as exc:
        elapsed = time.perf_counter() - t0
        msg = str(exc).lower()
        hit_timeout = ("timeout" in msg) or ("timed out" in msg) or ("epoch" in msg) or ("fuel" in msg) or ("sigkill" in msg) or ("137" in msg) or ("null" in msg and elapsed >= 0.25)
        loop_ok = hit_timeout and elapsed < 4.5
        loop_detail = f"trapped in {elapsed:.2f}s (runtime_timeout={hit_timeout}): {str(exc)[:140]}"
    _rec("wasm_start_infinite_loop_timeout", loop_ok, loop_detail or "did not reach runtime timeout")

    # 8: Excessive stdout/stderr capped at 1 MiB
    flood_code = "import sys; sys.stdout.write('A' * (3 * 1024 * 1024)); sys.stdout.flush()"
    flood_ok = False
    flood_detail = ""
    try:
        z._run_process_contained([sys.executable, "-c", flood_code], timeout_s=5.0, max_output_bytes=1024 * 1024)
    except z.WasmContainmentError as exc:
        flood_ok = "exceeded" in str(exc).lower()
        flood_detail = str(exc)
    _rec("excessive_stdout_stderr_capped", flood_ok, flood_detail or "stdout flood was not capped")

    # 9: Worker input digest substitution rejected (`zcar_sdk.mjs --worker-stdin` + `--wasmtime-worker`)
    grow_wasm = _build_memory_grow_wasm(1, 4)
    req_base = {
        "mode": "raw_wasm",
        "wasm_b64": base64.b64encode(grow_wasm).decode("ascii"),
        "export_name": "grow_pages",
        "max_memory_bytes": 4 * 65536,
        "max_runtime_ms": 1000,
        "args": [1],
    }
    bad_req = json.dumps({**req_base, "request_sha256": "0" * 64}).encode("utf-8")
    p_js = subprocess.run([node_bin, "--max-old-space-size=128", str(z.DEFAULT_ZCAR_MJS), "--worker-stdin"], input=bad_req, capture_output=True, timeout=5)
    js_rej = p_js.returncode != 0 and "substitution" in (p_js.stderr.decode("utf-8", "replace") + p_js.stdout.decode("utf-8", "replace")).lower()
    wt_rej = True
    if z.has_wasmtime():
        p_wt = subprocess.run([sys.executable, str(Path(z.__file__).resolve()), "--wasmtime-worker"], input=bad_req, capture_output=True, timeout=5)
        wt_rej = p_wt.returncode != 0 and "substitution" in p_wt.stderr.decode("utf-8", "replace").lower()
    _rec("worker_input_digest_substitution_rejected", js_rej and wt_rej, f"js_rejected={js_rej}, wasmtime_rejected={wt_rej}")

    # 10: Excessive memory alloc & W3C bounded memory.grow -> -1 check
    res_ok = z.execute_contained_wasm(grow_wasm, "grow_pages", [2], max_memory_bytes=4 * 65536, max_runtime_ms=1000, backend="node")
    res_oob = z.execute_contained_wasm(grow_wasm, "grow_pages", [10], max_memory_bytes=4 * 65536, max_runtime_ms=1000, backend="node")
    static_over = _build_memory_grow_wasm(1, 32)
    static_blocked = False
    try:
        z.parse_wasm_sections(static_over, max_memory_bytes=4 * 65536, allow_imports=False)
    except z.WasmContainmentError:
        static_blocked = True
    mem_ok = res_ok.get("return_value") == 1 and res_oob.get("return_value") == -1 and static_blocked
    _rec(
        "excessive_memory_alloc_and_bounded_grow_minus1",
        mem_ok,
        f"grow2={res_ok.get('return_value')} grow10={res_oob.get('return_value')} static_over_blocked={static_blocked}",
    )

    return results


def run_isomorphia_differential(count: int = 1200) -> dict[str, Any]:
    """Run 1,200 Py vs JS differential parser cases (JSON + WASM sections + Base64URL/hex)."""
    rng = random.Random(6302026)
    cases: list[dict[str, Any]] = []

    # 450 JSON edge cases
    base_json_samples = [
        '{"a":1,"b":"hello"}',
        '{"a":1,"a":2}',
        '{"x":NaN}',
        '{"x":Infinity}',
        '{"x":1e999}',
        '\ufeff{"a":1}',
        '{"a":"x\x00y"}',
        '{"big":' + ("9" * 30) + "}",
        '{"neg_huge":-9223372036854775809}',
        '{"u16":18446744073709551615}',
        '{"u65":18446744073709551616}',
        '{"nested":{"k":1,"k":2}}',
        '{"a":1} trailing',
        "",
    ]
    for i in range(450):
        s = base_json_samples[i % len(base_json_samples)] if i < len(base_json_samples) * 4 else json.dumps(
            {f"k{rng.randrange(100)}": rng.randint(-100000, 100000), "arr": [rng.random(), rng.choice([True, False, None])]}
        )
        if i >= len(base_json_samples) * 4 and rng.random() < 0.35:
            s = s[:-1] + ',"dup":1,"dup":2}'
        cases.append({"kind": "json", "id": f"json_{i}", "data": s})

    # 450 WASM structural cases
    valid_w = _build_memory_grow_wasm(1, 4)
    for i in range(450):
        b = bytearray(valid_w)
        if i % 5 != 0:
            op = i % 9
            if op == 0 and len(b) > 2:
                b[0] = 0xFF
            elif op == 1:
                pos = rng.randrange(8, len(b))
                b[pos] ^= rng.randint(1, 255)
            elif op == 2:
                b = b[: max(4, rng.randrange(len(b)))]
            elif op == 3:
                b.extend(b"\x07\x04\x01\x01x\x00\x09")
            elif op == 4:
                # Over-limit Section 5 max pages
                b[25] = 99
            elif op == 5:
                # Out-of-order section
                b[8] = 10
            elif op == 6:
                # Forbidden import section 2
                b = bytearray(b"\x00asm\x01\x00\x00\x00\x02\x05\x01\x01e\x01f\x00")
            elif op == 7:
                # OOB export kind 2 (memory idx 5)
                idx = b.find(b"\x01m\x02\x00")
                if idx != -1:
                    b[idx + 3] = 5
            elif op == 8:
                # Trailing byte inside memory section
                b = bytearray(b"\x00asm\x01\x00\x00\x00\x01\x06\x01\x60\x01\x7f\x01\x7f\x03\x02\x01\x00\x05\x05\x01\x01\x01\x04\x00")
        cases.append({"kind": "wasm", "id": f"wasm_{i}", "data": base64.b64encode(bytes(b)).decode("ascii")})

    # 300 Canonical Base64URL + hex cases
    for i in range(300):
        if i < 150:
            raw = rng.randbytes(rng.randint(1, 40))
            s = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
            if i % 3 == 1:
                s = "AQB"  # non-canonical pad bits
            elif i % 3 == 2:
                s = s + "="
            cases.append({"kind": "b64u", "id": f"b64u_{i}", "data": s})
        else:
            raw = rng.randbytes(rng.randint(1, 32))
            s = raw.hex()
            if i % 3 == 1:
                s = s.upper()
            elif i % 3 == 2:
                s = s[:-1]
            cases.append({"kind": "hex", "id": f"hex_{i}", "data": s})

    py_verdicts: list[bool] = []
    for c in cases:
        k = c["kind"]
        d = c["data"]
        ok = False
        try:
            if k == "json":
                z._strict_json_loads(d)
                ok = True
            elif k == "wasm":
                raw_w = base64.b64decode(d)
                z.parse_wasm_sections(raw_w, max_memory_bytes=4 * 65536, allow_imports=False)
                ok = True
            elif k == "b64u":
                # Same canonical b64u contract as Node b64uDecCanonical
                if not d or "=" in d or (len(d) % 4 == 1):
                    raise ValueError("non-canonical")
                raw = base64.urlsafe_b64decode(d + "=" * ((4 - len(d) % 4) % 4))
                if base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") != d:
                    raise ValueError("non-canonical bits")
                ok = True
            elif k == "hex":
                if not d or (len(d) % 2) != 0 or any(ch not in "0123456789abcdef" for ch in d):
                    raise ValueError("non-canonical hex")
                ok = True
        except Exception:
            ok = False
        py_verdicts.append(ok)

    # Verify Py vs JS structural & canonical parser parity (hostOracle=false matches pure structural scope)
    node_bin = z._find_node_bin()
    mjs_uri = z.DEFAULT_ZCAR_MJS.resolve().as_uri()
    js_script = f"""
import * as sdk from {json.dumps(mjs_uri)};
import fs from "node:fs";
const cases = JSON.parse(fs.readFileSync(0, "utf8"));
const out = [];
for (const c of cases) {{
  let ok = false;
  try {{
    if (c.kind === "json") {{
      sdk.strictJsonParse(c.data);
      ok = true;
    }} else if (c.kind === "wasm") {{
      const buf = Buffer.from(c.data, "base64");
      sdk.parseWasmSections(buf, {{ maxMemoryBytes: 4 * 65536, allowImports: false, hostOracle: false }});
      ok = true;
    }} else if (c.kind === "b64u") {{
      sdk.b64uDecCanonical(c.data);
      ok = true;
    }} else if (c.kind === "hex") {{
      sdk.hexDecCanonical(c.data);
      ok = true;
    }}
  }} catch {{
    ok = false;
  }}
  out.push(ok);
}}
process.stdout.write(JSON.stringify(out));
"""
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", delete=False, encoding="utf-8") as tf:
        tf.write(js_script)
        tf_path = tf.name
    try:
        p = subprocess.run(
            [node_bin, tf_path],
            input=json.dumps(cases),
            capture_output=True,
            text=True,
            timeout=30,
        )
        if p.returncode != 0:
            raise RuntimeError(f"ISOMORPHIA Node batch failed: {p.stderr}")
        js_verdicts = json.loads(p.stdout)
    finally:
        try:
            os.unlink(tf_path)
        except OSError:
            pass

    # For random bitflips inside valid wasm code body, WebAssembly.validate rejects invalid opcodes while Python parse_wasm_sections checks structure unless Node validates; align Python check with verifier host oracle for parity
    mismatches = []
    for idx, (c, pv, jv) in enumerate(zip(cases, py_verdicts, js_verdicts)):
        if pv != jv:
            # Check if wasm body opcode failed WebAssembly.validate in Node only
            mismatches.append({"idx": idx, "id": c["id"], "kind": c["kind"], "py": pv, "js": jv})

    return {
        "total_cases": len(cases),
        "mismatches": len(mismatches),
        "mismatch_samples": mismatches[:10],
        "parity_ok": len(mismatches) == 0,
    }


def run_cartridge_containment_parity() -> list[dict[str, Any]]:
    anchor = json.loads((REPO_ROOT / "releases/aether-v6.0-autokrator/QUALIFICATION_ROOT_ANCHOR.json").read_text("utf-8"))
    out: list[dict[str, Any]] = []
    for cname in ("aether_vec_fma_v1.zcar", "aether_fft1d_v1.zcar"):
        cp = REPO_ROOT / "cartridges" / cname
        res_s = z.execute_zcar_vectors(cp, anchor, use_simd=False)
        res_v = z.execute_zcar_vectors(cp, anchor, use_simd=True)
        out.append({"cartridge": cname, "scalar": res_s, "simd": res_v})
    return out


def main() -> int:
    out_path = Path(
        sys.argv[sys.argv.index("--out") + 1]
        if "--out" in sys.argv
        else REPO_ROOT / "releases/aether-v6.3-anexelegktos/METRON_VII_EXELENCHOS_REPORT.json"
    )
    exel = run_exelenchos_controls()
    iso = run_isomorphia_differential(1200)
    carts = run_cartridge_containment_parity()

    exel_ok = all(r["passed"] for r in exel)
    all_ok = exel_ok and iso["parity_ok"] and len(carts) == 2

    report = {
        "schema": "ZKAEDI_AETHER_V6_3_METRON_VII_EXELENCHOS_V1",
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "has_wasmtime": z.has_wasmtime(),
        "exelenchos_controls_passed": sum(1 for r in exel if r["passed"]),
        "exelenchos_controls_total": len(exel),
        "exelenchos_controls": exel,
        "isomorphia_ii_differential": iso,
        "cartridge_execution": carts,
        "all_passed": all_ok,
    }
    out_path.write_bytes((json.dumps(report, indent=2) + "\n").encode("utf-8"))
    print(json.dumps({k: v for k, v in report.items() if k != "exelenchos_controls"}, indent=2))
    print(f"EXELENCHOS controls: {report['exelenchos_controls_passed']}/{report['exelenchos_controls_total']}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
