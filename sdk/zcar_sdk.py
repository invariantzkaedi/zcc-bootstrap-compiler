#!/usr/bin/env python3
"""
ZKAEDI Cartridge SDK (ZKAEDI_CARTRIDGE_V1 / .zcar) — Python Reference Implementation.
Provides standalone raw WASM binary section validation, strict ZIP_STORED verification,
optional hybrid quorum signature validation, and hard fuel/memory/timeout containment.
Zero Python assert statements per ZCC-EF-0.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SDK_DIR = Path(__file__).resolve().parent
REPO_ROOT = SDK_DIR.parent
DEFAULT_ZCAR_MJS = SDK_DIR / "zcar_sdk.mjs"
DEFAULT_TOOLS_DIR = REPO_ROOT / "tools"

REQUIRED_ZCAR_ENTRIES = frozenset({
    "kernel.c",
    "kernel.wasm",
    "kernel.simd.wasm",
    "manifest.json",
    "oracle.py",
    "vectors.json",
    "provenance.json",
    "hybrid_sig.json",
    "SHA256SUMS",
})

MAX_ZCAR_ENTRIES = 64
MAX_ZCAR_UNPACKED_BYTES = 64 * 1024 * 1024
MAX_WASM_MEMORY_CAP = 64 * 1024 * 1024
WASM_PAGE_SIZE = 65536


class ZcarError(RuntimeError):
    """Base fail-closed .zcar SDK exception."""


class ZcarContainerError(ZcarError):
    """Raised on malformed, uncompressed-violating, path-unsafe, or incomplete .zcar bundle."""


class ZcarSignatureError(ZcarError):
    """Raised on hybrid signature or capability policy violation."""


class WasmContainmentError(ZcarError):
    """Raised when a WASM module violates static section rules or traps on resource limits."""


@dataclass(frozen=True)
class WasmInspection:
    imports: tuple[tuple[str, str, int], ...]
    memories: tuple[tuple[int, int | None], ...]
    exports: dict[str, tuple[int, int]]
    section_ids: tuple[int, ...]


def _sha256_hex(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _strict_json_loads(text: str) -> Any:
    def _reject_dup(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for k, v in pairs:
            if k in obj:
                raise ZcarContainerError(f"Duplicate JSON key rejected: {k}")
            obj[k] = v
        return obj

    def _reject_const(token: str) -> Any:
        raise ZcarContainerError(f"Non-standard JSON constant rejected: {token}")

    return json.loads(text, object_pairs_hook=_reject_dup, parse_constant=_reject_const)


def _read_uleb128(buf: bytes, offset: int, max_bits: int = 32) -> tuple[int, int]:
    result = 0
    shift = 0
    pos = offset
    while pos < len(buf):
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if (b & 0x80) == 0:
            if result >= (1 << max_bits):
                raise WasmContainmentError("ULEB128 integer overflow")
            return result, pos
        shift += 7
        if shift > max_bits + 7:
            raise WasmContainmentError("Overlong ULEB128 encoding")
    raise WasmContainmentError("Truncated ULEB128 encoding")


def _read_name(buf: bytes, offset: int) -> tuple[str, int]:
    length, pos = _read_uleb128(buf, offset)
    end = pos + length
    if end > len(buf):
        raise WasmContainmentError("Truncated WASM UTF-8 name")
    try:
        name = buf[pos:end].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise WasmContainmentError("Invalid UTF-8 export/import name in WASM") from exc
    return name, end


def parse_wasm_sections(
    wasm_bytes: bytes,
    *,
    max_memory_bytes: int = 16 * 1024 * 1024,
    allow_imports: bool = False,
    required_exports: tuple[str, ...] = (),
) -> WasmInspection:
    if len(wasm_bytes) < 8 or wasm_bytes[:4] != b"\x00asm" or wasm_bytes[4:8] != b"\x01\x00\x00\x00":
        raise WasmContainmentError("Invalid WASM magic or version")

    pos = 8
    section_ids: list[int] = []
    seen_noncustom: set[int] = set()
    imports: list[tuple[str, str, int]] = []
    memories: list[tuple[int, int | None]] = []
    exports: dict[str, tuple[int, int]] = {}

    while pos < len(wasm_bytes):
        sec_id = wasm_bytes[pos]
        if sec_id > 12:
            raise WasmContainmentError(f"Unknown WASM section id: {sec_id}")
        sec_len, payload_start = _read_uleb128(wasm_bytes, pos + 1)
        payload_end = payload_start + sec_len
        if payload_end > len(wasm_bytes):
            raise WasmContainmentError(f"Truncated WASM section {sec_id}")
        if sec_id != 0:
            if sec_id in seen_noncustom:
                raise WasmContainmentError(f"Duplicate non-custom WASM section {sec_id}")
            seen_noncustom.add(sec_id)
        section_ids.append(sec_id)
        sec = wasm_bytes[payload_start:payload_end]

        if sec_id == 2:
            cnt, p = _read_uleb128(sec, 0)
            for _ in range(cnt):
                mod_name, p = _read_name(sec, p)
                fld_name, p = _read_name(sec, p)
                if p >= len(sec):
                    raise WasmContainmentError("Truncated WASM import descriptor")
                kind = sec[p]
                p += 1
                if kind == 0:
                    _, p = _read_uleb128(sec, p)
                elif kind == 1:
                    if p + 1 > len(sec):
                        raise WasmContainmentError("Truncated WASM table import")
                    p += 1
                    fl, p = _read_uleb128(sec, p)
                    _, p = _read_uleb128(sec, p)
                    if fl & 1:
                        _, p = _read_uleb128(sec, p)
                elif kind == 2:
                    fl, p = _read_uleb128(sec, p)
                    _, p = _read_uleb128(sec, p)
                    if fl & 1:
                        _, p = _read_uleb128(sec, p)
                elif kind == 3:
                    if p + 2 > len(sec):
                        raise WasmContainmentError("Truncated WASM global import")
                    p += 2
                else:
                    raise WasmContainmentError(f"Unsupported WASM import kind: {kind}")
                imports.append((mod_name, fld_name, kind))
        elif sec_id == 5:
            cnt, p = _read_uleb128(sec, 0)
            for _ in range(cnt):
                fl, p = _read_uleb128(sec, p)
                init_pages, p = _read_uleb128(sec, p)
                max_pages: int | None = None
                if fl & 1:
                    max_pages, p = _read_uleb128(sec, p)
                    if max_pages < init_pages:
                        raise WasmContainmentError("WASM memory maximum < initial pages")
                memories.append((init_pages, max_pages))
        elif sec_id == 7:
            cnt, p = _read_uleb128(sec, 0)
            for _ in range(cnt):
                ename, p = _read_name(sec, p)
                if p >= len(sec):
                    raise WasmContainmentError("Truncated WASM export descriptor")
                ekind = sec[p]
                eidx, p = _read_uleb128(sec, p + 1)
                if ename in exports:
                    raise WasmContainmentError(f"Duplicate WASM export: {ename}")
                exports[ename] = (ekind, eidx)

        pos = payload_end

    if imports and not allow_imports:
        first = imports[0]
        raise WasmContainmentError(f"Forbidden WASM host import rejected: {first[0]}.{first[1]}")

    if max_memory_bytes <= 0 or max_memory_bytes > MAX_WASM_MEMORY_CAP:
        raise WasmContainmentError(f"Invalid max_memory_bytes budget: {max_memory_bytes}")
    max_allowed_pages = max_memory_bytes // WASM_PAGE_SIZE
    for init_pages, max_pages in memories:
        if init_pages > max_allowed_pages:
            raise WasmContainmentError(
                f"WASM initial memory pages ({init_pages}) exceed budget ({max_allowed_pages} pages)"
            )
        if max_pages is not None and max_pages > max_allowed_pages:
            raise WasmContainmentError(
                f"WASM max memory pages ({max_pages}) exceed budget ({max_allowed_pages} pages)"
            )

    for req in required_exports:
        if req not in exports:
            raise WasmContainmentError(f"Missing required WASM export: {req}")

    return WasmInspection(
        imports=tuple(imports),
        memories=tuple(memories),
        exports=exports,
        section_ids=tuple(section_ids),
    )


def _validate_zip_entry_name(name: str) -> None:
    if not name or "\x00" in name or "\\" in name or name.startswith("/"):
        raise ZcarContainerError(f"Unsafe .zcar entry name: {name!r}")
    if ":" in name:
        raise ZcarContainerError(f"Drive-prefixed .zcar entry rejected: {name!r}")
    parts = name.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ZcarContainerError(f"Path traversal in .zcar entry rejected: {name!r}")


def load_zcar_container(zcar_path: Path) -> dict[str, Any]:
    if not zcar_path.is_file():
        raise ZcarContainerError(f"Cartridge not found: {zcar_path}")
    raw_zip = zcar_path.read_bytes()
    entries: dict[str, bytes] = {}
    total_size = 0

    try:
        with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZCAR_ENTRIES:
                raise ZcarContainerError(f"Too many .zcar entries: {len(infos)}")
            for zi in infos:
                _validate_zip_entry_name(zi.filename)
                if zi.filename in entries:
                    raise ZcarContainerError(f"Duplicate .zcar entry rejected: {zi.filename}")
                if zi.compress_type != zipfile.ZIP_STORED:
                    raise ZcarContainerError(f"Non-ZIP_STORED entry rejected: {zi.filename}")
                if ((zi.external_attr >> 16) & 0o170000) == 0o120000:
                    raise ZcarContainerError(f"Symlink entry rejected in .zcar: {zi.filename}")
                if zi.file_size < 0 or total_size + zi.file_size > MAX_ZCAR_UNPACKED_BYTES:
                    raise ZcarContainerError("Unpacked .zcar exceeds byte limit")
                data = zf.read(zi.filename)
                if len(data) != zi.file_size:
                    raise ZcarContainerError(f"Size mismatch for .zcar entry: {zi.filename}")
                entries[zi.filename] = data
                total_size += len(data)
    except zipfile.BadZipFile as exc:
        raise ZcarContainerError(f"Corrupt .zcar archive: {zcar_path}") from exc

    missing = REQUIRED_ZCAR_ENTRIES - set(entries.keys())
    if missing:
        raise ZcarContainerError(f"Missing required .zcar entries: {sorted(missing)}")

    # Verify SHA256SUMS covers 100% of sibling entries
    sums_lines = entries["SHA256SUMS"].decode("utf-8").splitlines()
    sums_map: dict[str, str] = {}
    for ln in sums_lines:
        if not ln.strip():
            continue
        parts = ln.split(None, 1)
        if len(parts) != 2:
            raise ZcarContainerError(f"Malformed SHA256SUMS line: {ln!r}")
        digest, rel = parts[0].strip(), parts[1].strip()
        if rel in sums_map:
            raise ZcarContainerError(f"Duplicate SHA256SUMS entry: {rel}")
        sums_map[rel] = digest

    expected_covered = set(entries.keys()) - {"SHA256SUMS"}
    if set(sums_map.keys()) != expected_covered:
        raise ZcarContainerError(
            f"SHA256SUMS coverage mismatch: extra={sorted(set(sums_map) - expected_covered)}, missing={sorted(expected_covered - set(sums_map))}"
        )
    for rel, exp_h in sums_map.items():
        if _sha256_hex(entries[rel]) != exp_h:
            raise ZcarContainerError(f"SHA256SUMS mismatch on {rel}")

    manifest = _strict_json_loads(entries["manifest.json"].decode("utf-8"))
    vectors = _strict_json_loads(entries["vectors.json"].decode("utf-8"))
    hybrid_sig = _strict_json_loads(entries["hybrid_sig.json"].decode("utf-8"))
    provenance = _strict_json_loads(entries["provenance.json"].decode("utf-8"))

    return {
        "zip_sha256": _sha256_hex(raw_zip),
        "zip_bytes": len(raw_zip),
        "entries": entries,
        "manifest": manifest,
        "vectors": vectors,
        "hybrid_sig": hybrid_sig,
        "provenance": provenance,
    }


def _find_node_bin() -> str | None:
    for cand in (
        shutil.which("node"),
        "/home/ZKAEDI/.local/bin/node",
        r"C:\Program Files\nodejs\node.exe",
    ):
        if cand and Path(cand).is_file():
            return str(cand)
    return None


def verify_zcar_bundle(
    zcar_path: Path,
    external_anchor: dict[str, Any],
    *,
    cross_check_openssl: bool = False,
) -> dict[str, Any]:
    bundle = load_zcar_container(zcar_path)
    manifest = bundle["manifest"]
    entries = bundle["entries"]

    if manifest.get("schema") != "ZKAEDI_CARTRIDGE_V1":
        raise ZcarSignatureError(f"Unsupported manifest schema: {manifest.get('schema')}")

    exe = manifest.get("execution", {})
    if exe.get("network") is not False or exe.get("filesystem") is not False or exe.get("wasm_imports") != []:
        raise ZcarSignatureError("Deny-by-default capability policy violated in manifest.execution")

    max_mem = exe.get("max_memory_bytes")
    max_ms = exe.get("max_runtime_ms")
    if not isinstance(max_mem, int) or isinstance(max_mem, bool) or max_mem <= 0 or (max_mem % WASM_PAGE_SIZE) != 0:
        raise ZcarSignatureError(f"Invalid max_memory_bytes policy: {max_mem!r}")
    if not isinstance(max_ms, int) or isinstance(max_ms, bool) or max_ms <= 0 or max_ms > 60000:
        raise ZcarSignatureError(f"Invalid max_runtime_ms policy: {max_ms!r}")

    kernel = manifest.get("kernel", {})
    scalar_wasm = entries["kernel.wasm"]
    simd_wasm = entries["kernel.simd.wasm"]
    if kernel.get("wasm_sha256") != _sha256_hex(scalar_wasm):
        raise ZcarContainerError("manifest kernel.wasm_sha256 mismatch")
    if kernel.get("simd_wasm_sha256") != _sha256_hex(simd_wasm):
        raise ZcarContainerError("manifest kernel.simd_wasm_sha256 mismatch")

    qual = manifest.get("qualification", {})
    if qual.get("vectors_sha256") != _sha256_hex(entries["vectors.json"]):
        raise ZcarContainerError("manifest vectors_sha256 mismatch")

    # Verify external hybrid signature
    import sys
    if str(DEFAULT_TOOLS_DIR) not in sys.path:
        sys.path.insert(0, str(DEFAULT_TOOLS_DIR))
    import aether_v6_kleidokrator_ii as k2

    sig_res = k2.verify_hybrid_envelope(
        bundle["hybrid_sig"],
        external_anchor,
        expected_message_type="cartridge",
        cross_check_openssl=cross_check_openssl,
    )
    if not sig_res.get("valid"):
        raise ZcarSignatureError(f"Hybrid signature verification failed: {sig_res.get('errors')}")
    if sig_res.get("payload_sha256") != _sha256_hex(k2.canonical_bytes(manifest)):
        raise ZcarSignatureError("Hybrid signature payload_sha256 != canonical manifest.json")

    req_exports = ("memory", "aether_init_fixtures", "aether_buf_out")
    scalar_insp = parse_wasm_sections(scalar_wasm, max_memory_bytes=max_mem, allow_imports=False, required_exports=req_exports)
    simd_insp = parse_wasm_sections(simd_wasm, max_memory_bytes=max_mem, allow_imports=False, required_exports=req_exports)

    return {
        **bundle,
        "sig_result": sig_res,
        "scalar_inspection": scalar_insp,
        "simd_inspection": simd_insp,
    }


def has_wasmtime() -> bool:
    try:
        import wasmtime  # noqa: F401
        return True
    except ImportError:
        return False


def execute_contained_wasm(
    wasm_bytes: bytes,
    export_name: str,
    args: list[int] | None = None,
    *,
    max_memory_bytes: int = 16 * 1024 * 1024,
    max_runtime_ms: int = 1000,
    fuel_limit: int = 2_000_000,
    backend: str = "auto",
) -> dict[str, Any]:
    """
    Execute a zero-arg/int-arg exported WASM function under hard containment:
    - Raw WASM section parser rejects host imports & over-limit memory pre-instantiation.
    - Wasmtime enforces fuel exhaustion, epoch deadline, empty imports, and memory cap.
    - Node subprocess isolation enforces empty imports `{}` + hard wall-clock deadline + memory ceiling.
    """
    insp = parse_wasm_sections(
        wasm_bytes,
        max_memory_bytes=max_memory_bytes,
        allow_imports=False,
        required_exports=(export_name,),
    )
    call_args = args or []
    use_wt = (backend == "wasmtime") or (backend == "auto" and has_wasmtime())

    if use_wt:
        import wasmtime

        cfg = wasmtime.Config()
        cfg.consume_fuel = True
        cfg.epoch_interruption = True
        engine = wasmtime.Engine(cfg)
        store = wasmtime.Store(engine)
        store.set_fuel(fuel_limit)
        store.set_limits(memory_size=max_memory_bytes)
        store.set_epoch_deadline(1)

        stop_evt = threading.Event()

        def _watchdog() -> None:
            if not stop_evt.wait(max_runtime_ms / 1000.0):
                engine.increment_epoch()

        timer = threading.Thread(target=_watchdog, daemon=True)
        timer.start()
        t0 = time.perf_counter()
        try:
            mod = wasmtime.Module(engine, wasm_bytes)
            inst = wasmtime.Instance(store, mod, [])
            fn = inst.exports(store).get(export_name)
            if fn is None:
                raise WasmContainmentError(f"Missing export: {export_name}")
            ret = fn(store, *call_args)
            mem_exp = inst.exports(store).get("memory")
            mem_bytes = mem_exp.data_len(store) if mem_exp is not None else 0
            if mem_bytes > max_memory_bytes:
                raise WasmContainmentError(f"Memory cap exceeded: {mem_bytes} > {max_memory_bytes}")
            return {
                "backend": "wasmtime",
                "return_value": ret,
                "fuel_remaining": store.get_fuel(),
                "memory_bytes": mem_bytes,
                "sections": insp.section_ids,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }
        except WasmContainmentError:
            raise
        except Exception as exc:
            raise WasmContainmentError(f"Wasmtime containment trap: {exc}") from exc
        finally:
            stop_evt.set()
            timer.join(timeout=0.2)

    node_bin = _find_node_bin()
    if node_bin is None:
        raise WasmContainmentError("Neither wasmtime nor Node.js runtime available")
    work = Path(tempfile.mkdtemp(prefix="zcar_py_node_"))
    try:
        wpath = work / "mod.wasm"
        wpath.write_bytes(wasm_bytes)
        t0 = time.perf_counter()
        res = subprocess.run(
            [
                node_bin,
                str(DEFAULT_ZCAR_MJS),
                "--raw-wasm",
                str(wpath),
                export_name,
                str(max_memory_bytes),
                str(max_runtime_ms),
                json.dumps(call_args),
            ],
            capture_output=True,
            text=True,
            timeout=max(1.0, (max_runtime_ms / 1000.0) + 2.0),
        )
        if res.returncode != 0:
            raise WasmContainmentError(
                f"Node containment trap (exit {res.returncode}): {res.stderr.strip() or res.stdout.strip()}"
            )
        out = _strict_json_loads(res.stdout)
        out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        return out
    except subprocess.TimeoutExpired as exc:
        raise WasmContainmentError(f"Node hard timeout trap after {max_runtime_ms}ms") from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)


def execute_zcar_vectors(
    zcar_path: Path,
    external_anchor: dict[str, Any],
    *,
    use_simd: bool = False,
) -> dict[str, Any]:
    verified = verify_zcar_bundle(zcar_path, external_anchor)
    manifest = verified["manifest"]
    vectors = verified["vectors"]
    entries = verified["entries"]
    exe = manifest["execution"]
    max_mem = int(exe["max_memory_bytes"])
    max_ms = int(exe["max_runtime_ms"])
    wasm_bytes = entries["kernel.simd.wasm" if use_simd else "kernel.wasm"]
    kind = vectors["kind"]

    if has_wasmtime() and not use_simd:
        import wasmtime

        cfg = wasmtime.Config()
        cfg.consume_fuel = True
        engine = wasmtime.Engine(cfg)
        mod = wasmtime.Module(engine, wasm_bytes)

        def _wt_call_vec_fma(a_bits: list[int], b_bits: list[int], c_bits: list[int]) -> list[int]:
            store = wasmtime.Store(engine)
            store.set_fuel(2_000_000)
            store.set_limits(memory_size=max_mem)
            inst = wasmtime.Instance(store, mod, [])
            ex = inst.exports(store)
            mem = ex["memory"]
            ex["aether_init_fixtures"](store, 1337)
            n = len(a_bits)
            pa, pb, pc, po = ex["aether_buf_a"](store), ex["aether_buf_b"](store), ex["aether_buf_c"](store), ex["aether_buf_out"](store)
            mem.write(store, struct.pack(f"<{n}I", *a_bits), pa)
            mem.write(store, struct.pack(f"<{n}I", *b_bits), pb)
            mem.write(store, struct.pack(f"<{n}I", *c_bits), pc)
            ex["aether_vec_fma_like_f32"](store, n)
            raw_out = mem.read(store, po, po + n * 4)
            return list(struct.unpack(f"<{n}I", raw_out))

        def _wt_call_fft(re_in: list[float], im_in: list[float]) -> tuple[list[float], list[float]]:
            store = wasmtime.Store(engine)
            store.set_fuel(20_000_000)
            store.set_limits(memory_size=max_mem)
            inst = wasmtime.Instance(store, mod, [])
            ex = inst.exports(store)
            mem = ex["memory"]
            ex["aether_init_fixtures"](store, 1337)
            n = len(re_in)
            pr, pi, po = ex["aether_buf_fft_re"](store), ex["aether_buf_fft_im"](store), ex["aether_buf_out"](store)
            mem.write(store, struct.pack(f"<{n}f", *re_in), pr)
            mem.write(store, struct.pack(f"<{n}f", *im_in), pi)
            ex["aether_fft_1d"](store, n, 0)
            raw_out = mem.read(store, po, po + n * 8)
            floats = struct.unpack(f"<{n * 2}f", raw_out)
            return list(floats[:n]), list(floats[n:])

        if kind == "vec_fma":
            got = _wt_call_vec_fma(vectors["a_bits"], vectors["b_bits"], vectors["c_bits"])
            if got != vectors["expected_out_bits"]:
                raise WasmContainmentError("Wasmtime vec_fma parity mismatch")
            return {"backend": "wasmtime_scalar", "kind": kind, "checks": len(got), "verdict": "PASS"}
        if kind == "fft_1d":
            checks = 0
            tol = float(vectors["max_abs_err"])
            for case in vectors["cases"]:
                got_re, got_im = _wt_call_fft(case["re_in"], case["im_in"])
                for i in range(case["n"]):
                    if abs(got_re[i] - case["expected_re"][i]) > tol or abs(got_im[i] - case["expected_im"][i]) > tol:
                        raise WasmContainmentError(f"Wasmtime fft_1d N={case['n']} error > {tol}")
                    checks += 1
            return {"backend": "wasmtime_scalar", "kind": kind, "checks": checks, "verdict": "PASS"}
        raise ZcarError(f"Unsupported kernel kind: {kind}")

    node_bin = _find_node_bin()
    if node_bin is None:
        raise WasmContainmentError("Node.js binary not found for .zcar execution")
    work = Path(tempfile.mkdtemp(prefix="zcar_py_exec_"))
    try:
        z_anchor = work / "anchor.json"
        z_anchor.write_text(json.dumps(external_anchor), encoding="utf-8")
        res = subprocess.run(
            [
                node_bin,
                str(DEFAULT_ZCAR_MJS),
                "--verify-and-run-vectors",
                str(zcar_path),
                str(z_anchor),
                "simd" if use_simd else "scalar",
            ],
            capture_output=True,
            text=True,
            timeout=max(5.0, (max_ms / 1000.0) * 5.0 + 5.0),
        )
        if res.returncode != 0:
            raise WasmContainmentError(
                f"Node .zcar execution failed ({res.returncode}): {res.stderr.strip() or res.stdout.strip()}"
            )
        return _strict_json_loads(res.stdout)
    finally:
        shutil.rmtree(work, ignore_errors=True)
