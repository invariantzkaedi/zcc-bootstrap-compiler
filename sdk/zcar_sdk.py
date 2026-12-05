#!/usr/bin/env python3
r"""
ZKAEDI Cartridge SDK (ZKAEDI_CARTRIDGE_V1 / .zcar) — Python Reference Implementation (AKEPHALOS V6.2).
Lockstep parity (`ISOMORPHIA`) with `sdk/zcar_sdk.mjs`:
  - Strict finite JSON (`AKRIBEIA V`: rejects duplicate keys, NaN/Inf, float overflow 1e999, oversized ints, BOM/NUL)
  - Complete WebAssembly section ordering, trailing-byte checks, zero-import & bounded Section 5 maximum (`METRON VI`)
  - Exact export ABI signature validation (`ERGASTERION III`)
  - Canonical ZIP_STORED verification (`ATHANASIA V`: sorted names, fixed timestamp, OS-agnostic `\`, duplicate SHA256SUMS)
  - OS process resource containment: Win32 Job Objects on Windows, setrlimit on POSIX
  - Wasmtime fuel/epoch/memory caps when available, fail-closed Node isolated fallback otherwise
Zero Python assert statements per ZCC-EF-0.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import hashlib
import io
import json
import math
import os
import re
import shutil
import stat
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
CANONICAL_DT = (2026, 12, 5, 0, 0, 0)
DEFAULT_PROC_MEM_LIMIT_BYTES = 512 * 1024 * 1024  # OS process containment limit (distinct from WASM linear mem)

_INT64_MIN = -(1 << 63)
_UINT64_MAX = (1 << 64) - 1
_WASM_ORDER_RANK = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8, 9: 9, 12: 10, 10: 11, 11: 12}
_WASM_VALTYPES = {0x7F: "i32", 0x7E: "i64", 0x7D: "f32", 0x7C: "f64", 0x7B: "v128", 0x70: "funcref", 0x6F: "externref"}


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
    memories: tuple[tuple[int, int], ...]
    exports: dict[str, tuple[int, int]]
    export_abis: dict[str, tuple[int, tuple[tuple[str, ...], tuple[str, ...]] | None]]
    section_ids: tuple[int, ...]


def _sha256_hex(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _strict_json_loads(text: str) -> Any:
    if not isinstance(text, str):
        raise ZcarContainerError("JSON input must be text")
    if "\x00" in text:
        raise ZcarContainerError("NUL byte rejected in JSON input")
    if text.startswith("\ufeff"):
        raise ZcarContainerError("UTF-8 BOM rejected in JSON input")

    def _reject_dup(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for k, v in pairs:
            if k in obj:
                raise ZcarContainerError(f"Duplicate JSON key rejected: {k}")
            obj[k] = v
        return obj

    def _reject_const(token: str) -> Any:
        raise ZcarContainerError(f"Non-standard JSON constant rejected: {token}")

    def _parse_float(raw: str) -> float:
        val = float(raw)
        if not math.isfinite(val):
            raise ZcarContainerError(f"Non-finite float overflow rejected: {raw}")
        return val

    def _parse_int(raw: str) -> int:
        if len(raw) > 24:
            raise ZcarContainerError("Oversized JSON integer rejected")
        val = int(raw, 10)
        if val < _INT64_MIN or val > _UINT64_MAX:
            raise ZcarContainerError("JSON integer outside 64-bit bounds")
        return val

    return json.loads(
        text,
        object_pairs_hook=_reject_dup,
        parse_constant=_reject_const,
        parse_float=_parse_float,
        parse_int=_parse_int,
    )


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
    required_export_abis: dict[str, tuple[int, tuple[tuple[str, ...], tuple[str, ...]] | None]] | None = None,
) -> WasmInspection:
    if len(wasm_bytes) < 8 or wasm_bytes[:4] != b"\x00asm" or wasm_bytes[4:8] != b"\x01\x00\x00\x00":
        raise WasmContainmentError("Invalid WASM magic or version")
    if not isinstance(max_memory_bytes, int) or isinstance(max_memory_bytes, bool) or max_memory_bytes <= 0 or max_memory_bytes > MAX_WASM_MEMORY_CAP or (max_memory_bytes % WASM_PAGE_SIZE) != 0:
        raise WasmContainmentError(f"Invalid max_memory_bytes budget: {max_memory_bytes}")
    max_allowed_pages = max_memory_bytes // WASM_PAGE_SIZE

    pos = 8
    section_ids: list[int] = []
    seen_noncustom: set[int] = set()
    prev_rank = 0
    types: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
    func_type_indices: list[int] = []
    memories: list[tuple[int, int]] = []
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
            rank = _WASM_ORDER_RANK[sec_id]
            if rank <= prev_rank:
                raise WasmContainmentError(f"Out-of-order WASM section {sec_id}")
            prev_rank = rank
        section_ids.append(sec_id)
        sec = wasm_bytes[payload_start:payload_end]

        if sec_id == 2:
            if len(sec) == 0:
                raise WasmContainmentError("Empty WASM import section payload rejected")
            if not allow_imports:
                raise WasmContainmentError("Forbidden WASM import section rejected")
        elif sec_id == 1:
            if len(sec) == 0:
                raise WasmContainmentError("Empty WASM type section")
            cnt, p = _read_uleb128(sec, 0)
            for _ in range(cnt):
                if p >= len(sec) or sec[p] != 0x60:
                    raise WasmContainmentError("Invalid WASM functype tag")
                p += 1
                np, p = _read_uleb128(sec, p)
                if p + np > len(sec):
                    raise WasmContainmentError("Truncated WASM param types")
                params = []
                for b in sec[p : p + np]:
                    if b not in _WASM_VALTYPES:
                        raise WasmContainmentError(f"Unsupported WASM param valtype: 0x{b:02x}")
                    params.append(_WASM_VALTYPES[b])
                p += np
                nr, p = _read_uleb128(sec, p)
                if p + nr > len(sec):
                    raise WasmContainmentError("Truncated WASM result types")
                results = []
                for b in sec[p : p + nr]:
                    if b not in _WASM_VALTYPES:
                        raise WasmContainmentError(f"Unsupported WASM result valtype: 0x{b:02x}")
                    results.append(_WASM_VALTYPES[b])
                p += nr
                types.append((tuple(params), tuple(results)))
            if p != len(sec):
                raise WasmContainmentError("Trailing unparsed bytes in WASM Type section")
        elif sec_id == 3:
            if len(sec) == 0:
                raise WasmContainmentError("Empty WASM function section")
            cnt, p = _read_uleb128(sec, 0)
            for _ in range(cnt):
                tidx, p = _read_uleb128(sec, p)
                if tidx >= len(types):
                    raise WasmContainmentError(f"Function type index out of range: {tidx}")
                func_type_indices.append(tidx)
            if p != len(sec):
                raise WasmContainmentError("Trailing unparsed bytes in WASM Function section")
        elif sec_id == 5:
            if len(sec) == 0:
                raise WasmContainmentError("Empty WASM memory section")
            cnt, p = _read_uleb128(sec, 0)
            if cnt != 1:
                raise WasmContainmentError(f"WASM must declare exactly 1 memory, got {cnt}")
            fl, p = _read_uleb128(sec, p)
            if fl not in (0, 1) or (fl & 1) == 0:
                raise WasmContainmentError("WASM memory MUST declare an explicit maximum bound (METRON VI)")
            init_pages, p = _read_uleb128(sec, p)
            max_pages, p = _read_uleb128(sec, p)
            if p != len(sec):
                raise WasmContainmentError("Trailing unparsed bytes in WASM Memory section")
            if max_pages < init_pages:
                raise WasmContainmentError("WASM memory maximum < initial pages")
            if init_pages > max_allowed_pages or max_pages > max_allowed_pages:
                raise WasmContainmentError(
                    f"WASM memory ({init_pages}..{max_pages} pages) exceeds budget ({max_allowed_pages} pages)"
                )
            memories.append((init_pages, max_pages))
        elif sec_id == 7:
            if len(sec) == 0:
                raise WasmContainmentError("Empty WASM export section")
            cnt, p = _read_uleb128(sec, 0)
            for _ in range(cnt):
                ename, p = _read_name(sec, p)
                if p >= len(sec):
                    raise WasmContainmentError("Truncated WASM export descriptor")
                ekind = sec[p]
                eidx, p = _read_uleb128(sec, p + 1)
                if ename in exports:
                    raise WasmContainmentError(f"Duplicate WASM export: {ename}")
                if ekind == 0 and eidx >= len(func_type_indices):
                    raise WasmContainmentError(f"Exported function index out of bounds: {ename}")
                exports[ename] = (ekind, eidx)
            if p != len(sec):
                raise WasmContainmentError("Trailing unparsed bytes in WASM Export section")

        pos = payload_end

    if not memories:
        raise WasmContainmentError("WASM module missing Section 5 Memory")

    export_abis: dict[str, tuple[int, tuple[tuple[str, ...], tuple[str, ...]] | None]] = {}
    for nm, (ekind, eidx) in exports.items():
        if ekind == 0:
            export_abis[nm] = (ekind, types[func_type_indices[eidx]])
        else:
            export_abis[nm] = (ekind, None)

    for req in required_exports:
        if req not in exports:
            raise WasmContainmentError(f"Missing required WASM export: {req}")

    if required_export_abis:
        for req_name, (exp_kind, exp_sig) in required_export_abis.items():
            if req_name not in exports:
                raise WasmContainmentError(f"Missing required WASM export: {req_name}")
            actual_kind, actual_sig = export_abis[req_name]
            if actual_kind != exp_kind:
                raise WasmContainmentError(f"WASM export {req_name} kind mismatch: {actual_kind} != {exp_kind}")
            if exp_kind == 0 and exp_sig is not None and actual_sig != exp_sig:
                raise WasmContainmentError(f"WASM export {req_name} ABI signature mismatch: {actual_sig} != {exp_sig}")

    return WasmInspection(
        imports=(),
        memories=tuple(memories),
        exports=exports,
        export_abis=export_abis,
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


def load_zcar_container(zcar_path: Path, *, enforce_canonical_meta: bool = True) -> dict[str, Any]:
    if not zcar_path.is_file():
        raise ZcarContainerError(f"Cartridge not found: {zcar_path}")
    raw_zip = zcar_path.read_bytes()
    if len(raw_zip) > MAX_ZCAR_UNPACKED_BYTES:
        raise ZcarContainerError("Cartridge exceeds max container size")
    entries: dict[str, bytes] = {}
    seen_lower: set[str] = set()
    ordered_names: list[str] = []
    total_size = 0

    try:
        with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
            if zf.comment:
                raise ZcarContainerError("Non-empty ZIP comment rejected")
            infos = zf.infolist()
            if len(infos) == 0 or len(infos) > MAX_ZCAR_ENTRIES:
                raise ZcarContainerError(f"Out-of-range .zcar entry count: {len(infos)}")
            for zi in infos:
                _validate_zip_entry_name(zi.filename)
                if zi.filename in entries:
                    raise ZcarContainerError(f"Duplicate .zcar entry rejected: {zi.filename}")
                low = zi.filename.lower()
                if low in seen_lower:
                    raise ZcarContainerError(f"Case-collision .zcar entry rejected: {zi.filename}")
                seen_lower.add(low)
                if zi.compress_type != zipfile.ZIP_STORED:
                    raise ZcarContainerError(f"Non-ZIP_STORED entry rejected: {zi.filename}")
                if enforce_canonical_meta:
                    if zi.date_time != CANONICAL_DT:
                        raise ZcarContainerError(f"Non-canonical timestamp on {zi.filename}: {zi.date_time}")
                    if zi.create_system != 0:
                        raise ZcarContainerError(f"Non-canonical create_system on {zi.filename}: {zi.create_system}")
                if ((zi.external_attr >> 16) & 0o170000) == stat.S_IFLNK:
                    raise ZcarContainerError(f"Symlink entry rejected in .zcar: {zi.filename}")
                if zi.file_size < 0 or total_size + zi.file_size > MAX_ZCAR_UNPACKED_BYTES:
                    raise ZcarContainerError("Unpacked .zcar exceeds byte limit")
                data = zf.read(zi.filename)
                if len(data) != zi.file_size:
                    raise ZcarContainerError(f"Size mismatch for .zcar entry: {zi.filename}")
                entries[zi.filename] = data
                ordered_names.append(zi.filename)
                total_size += len(data)
            if enforce_canonical_meta and ordered_names != sorted(ordered_names):
                raise ZcarContainerError("Unsorted ZIP entry order rejected in .zcar")
    except ZcarContainerError:
        raise
    except zipfile.BadZipFile as exc:
        raise ZcarContainerError(f"Corrupt .zcar archive: {zcar_path}") from exc

    missing = REQUIRED_ZCAR_ENTRIES - set(entries.keys())
    extra = set(entries.keys()) - REQUIRED_ZCAR_ENTRIES
    if missing or extra:
        raise ZcarContainerError(f"Unexpected .zcar entries: missing={sorted(missing)}, extra={sorted(extra)}")

    sums_lines = entries["SHA256SUMS"].decode("utf-8").splitlines()
    sums_map: dict[str, str] = {}
    for ln in sums_lines:
        if not ln.strip():
            continue
        m = re.match(r"^([0-9a-f]{64})  (.+)$", ln)
        if not m:
            raise ZcarContainerError(f"Malformed SHA256SUMS line: {ln!r}")
        digest, rel = m.group(1), m.group(2).strip()
        if rel in sums_map:
            raise ZcarContainerError(f"Duplicate SHA256SUMS entry: {rel}")
        sums_map[rel] = digest

    expected_covered = set(entries.keys()) - {"SHA256SUMS"}
    if set(sums_map.keys()) != expected_covered:
        raise ZcarContainerError("SHA256SUMS coverage mismatch in .zcar")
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

    req_abis: dict[str, tuple[int, tuple[tuple[str, ...], tuple[str, ...]] | None]] = {
        "memory": (2, None),
        "aether_init_fixtures": (0, (("i32",), ("i32",))),
        "aether_buf_out": (0, ((), ("i32",))),
    }
    if kernel.get("id") == "math.vec_fma_like_f32":
        req_abis.update({
            "aether_buf_a": (0, ((), ("i32",))),
            "aether_buf_b": (0, ((), ("i32",))),
            "aether_buf_c": (0, ((), ("i32",))),
            "aether_vec_fma_like_f32": (0, (("i32",), ("i32",))),
        })
    elif kernel.get("id") == "spectral.fft_1d":
        req_abis.update({
            "aether_buf_fft_re": (0, ((), ("i32",))),
            "aether_buf_fft_im": (0, ((), ("i32",))),
            "aether_fft_1d": (0, (("i32", "i32"), ("i32",))),
        })

    scalar_insp = parse_wasm_sections(scalar_wasm, max_memory_bytes=max_mem, allow_imports=False, required_export_abis=req_abis)
    simd_insp = parse_wasm_sections(simd_wasm, max_memory_bytes=max_mem, allow_imports=False, required_export_abis=req_abis)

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


def _run_process_contained(
    cmd: list[str],
    *,
    timeout_s: float,
    process_memory_bytes: int = DEFAULT_PROC_MEM_LIMIT_BYTES,
    cpu_seconds: int = 10,
) -> tuple[subprocess.CompletedProcess[str], str]:
    """
    Executes child process under OS-level resource containment:
      - Windows: Win32 Job Object (`JOB_OBJECT_LIMIT_PROCESS_MEMORY` + `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`)
      - POSIX/Linux: `resource.setrlimit(RLIMIT_CPU)` and `resource.setrlimit(RLIMIT_AS)`
    """
    if os.name == "nt":
        class _IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64), ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64), ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64), ("OtherTransferCount", ctypes.c_uint64),
            ]

        class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wt.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wt.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wt.DWORD), ("SchedulingClass", wt.DWORD),
            ]

        class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION), ("IoInfo", _IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        k32 = ctypes.windll.kernel32
        job = k32.CreateJobObjectW(None, None)
        if not job:
            raise WasmContainmentError("Failed to create Win32 Job Object")
        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = 0x2000 | 0x0100  # KILL_ON_JOB_CLOSE | PROCESS_MEMORY
        info.ProcessMemoryLimit = int(process_memory_bytes)
        if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            err = k32.GetLastError()
            k32.CloseHandle(job)
            raise WasmContainmentError(f"SetInformationJobObject failed: {err}")

        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            k32.AssignProcessToJobObject(job, int(proc._handle))
            stdout, stderr = proc.communicate(timeout=timeout_s)
            return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr), f"win32_job_object_mem_{process_memory_bytes}"
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise
        finally:
            k32.CloseHandle(job)
    else:
        import resource

        def _preexec() -> None:
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
            if os.uname().sysname.lower() == "linux" and process_memory_bytes > 0:
                resource.setrlimit(resource.RLIMIT_AS, (process_memory_bytes, process_memory_bytes))

        proc_res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            preexec_fn=_preexec,
        )
        mech = f"posix_rlimit_cpu_{cpu_seconds}s"
        if os.uname().sysname.lower() == "linux":
            mech += f"_as_{process_memory_bytes}"
        return proc_res, mech


def execute_contained_wasm(
    wasm_bytes: bytes,
    export_name: str,
    args: list[int] | None = None,
    *,
    max_memory_bytes: int = 16 * 1024 * 1024,
    max_runtime_ms: int = 1000,
    fuel_limit: int = 2_000_000,
    process_memory_bytes: int = DEFAULT_PROC_MEM_LIMIT_BYTES,
    backend: str = "auto",
) -> dict[str, Any]:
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
                raise WasmContainmentError(f"Linear memory cap exceeded: {mem_bytes} > {max_memory_bytes}")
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
        res, os_mech = _run_process_contained(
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
            timeout_s=max(2.0, (max_runtime_ms / 1000.0) + 2.0),
            process_memory_bytes=process_memory_bytes,
        )
        if res.returncode != 0:
            raise WasmContainmentError(
                f"Node containment trap ({os_mech}, exit {res.returncode}): {res.stderr.strip() or res.stdout.strip()}"
            )
        out = _strict_json_loads(res.stdout)
        out["os_process_containment"] = os_mech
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
            if mem.data_len(store) > max_mem:
                raise WasmContainmentError("Linear memory exceeded budget")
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
            if mem.data_len(store) > max_mem:
                raise WasmContainmentError("Linear memory exceeded budget")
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
        res, _ = _run_process_contained(
            [
                node_bin,
                str(DEFAULT_ZCAR_MJS),
                "--verify-and-run-vectors",
                str(zcar_path),
                str(z_anchor),
                "simd" if use_simd else "scalar",
            ],
            timeout_s=max(5.0, (max_ms / 1000.0) * 5.0 + 5.0),
        )
        if res.returncode != 0:
            raise WasmContainmentError(
                f"Node .zcar execution failed ({res.returncode}): {res.stderr.strip() or res.stdout.strip()}"
            )
        return _strict_json_loads(res.stdout)
    finally:
        shutil.rmtree(work, ignore_errors=True)
