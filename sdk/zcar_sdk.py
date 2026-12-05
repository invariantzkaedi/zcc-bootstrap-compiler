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

import base64
import ctypes
import hashlib
import io
import json
import math
import os
import re
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

if os.name == "nt":
    import ctypes.wintypes as wt
    import msvcrt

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
DEFAULT_PROC_MEM_LIMIT_BYTES = 512 * 1024 * 1024  # Win32 private commit limit / POSIX explicit limit
POSIX_DEFAULT_RLIMIT_DATA_BYTES = 2 * 1024 * 1024 * 1024  # POSIX Linux RLIMIT_DATA (allows Node 24 512MiB CodeRange + runtime)
POSIX_DEFAULT_RLIMIT_AS_BYTES = 64 * 1024 * 1024 * 1024  # POSIX virtual address space cap (allows Node 24/V8 13.x + Wasm guard cages)
MAX_WORKER_OUTPUT_BYTES = 1024 * 1024  # 1 MiB stdout/stderr cap per METRON VII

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
            if pos - offset > 1 and b == 0:
                raise WasmContainmentError("Overlong non-canonical ULEB128 encoding")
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


def _skip_wasm_init_expr(sec: bytes, p: int) -> int:
    if p >= len(sec):
        raise WasmContainmentError("Truncated WASM init_expr")
    op = sec[p]
    p += 1
    if op in (0x41, 0x42):
        cnt = 0
        while True:
            if p >= len(sec):
                raise WasmContainmentError("Truncated const init_expr")
            b = sec[p]
            p += 1
            cnt += 1
            if (b & 0x80) == 0:
                break
            if cnt > 10:
                raise WasmContainmentError("Overlong signed LEB128 in init_expr")
    elif op == 0x43:
        p += 4
    elif op == 0x44:
        p += 8
    elif op == 0x23:
        _, p = _read_uleb128(sec, p)
    elif op in (0xD0, 0xD2):
        _, p = _read_uleb128(sec, p)
    else:
        raise WasmContainmentError(f"Unsupported WASM init_expr opcode: 0x{op:02x}")
    if p >= len(sec) or sec[p] != 0x0B:
        raise WasmContainmentError("WASM init_expr missing 0x0b terminator")
    return p + 1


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
    num_tables = 0
    memories: list[tuple[int, int]] = []
    num_globals = 0
    exports: dict[str, tuple[int, int]] = {}
    code_bodies: int | None = None
    data_count_declared: int | None = None
    data_segments: int | None = None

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

        if sec_id == 0:
            _, p = _read_name(sec, 0)
            if p > len(sec):
                raise WasmContainmentError("Custom section name overruns bounds")
        elif sec_id == 2:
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
        elif sec_id == 4:
            if len(sec) == 0:
                raise WasmContainmentError("Empty WASM table section")
            cnt, p = _read_uleb128(sec, 0)
            for _ in range(cnt):
                if p >= len(sec) or sec[p] not in (0x70, 0x6F):
                    raise WasmContainmentError("Invalid WASM table reftype")
                p += 1
                fl, p = _read_uleb128(sec, p)
                if fl not in (0, 1):
                    raise WasmContainmentError("Invalid WASM table limits flag")
                lo, p = _read_uleb128(sec, p)
                if fl == 1:
                    hi, p = _read_uleb128(sec, p)
                    if lo > hi:
                        raise WasmContainmentError("WASM table limits min > max")
            if p != len(sec):
                raise WasmContainmentError("Trailing unparsed bytes in WASM Table section")
            num_tables = cnt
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
        elif sec_id == 6:
            if len(sec) == 0:
                raise WasmContainmentError("Empty WASM global section")
            cnt, p = _read_uleb128(sec, 0)
            for _ in range(cnt):
                if p + 2 > len(sec) or sec[p] not in _WASM_VALTYPES or sec[p + 1] not in (0, 1):
                    raise WasmContainmentError("Invalid WASM global header")
                p = _skip_wasm_init_expr(sec, p + 2)
            if p != len(sec):
                raise WasmContainmentError("Trailing unparsed bytes in WASM Global section")
            num_globals = cnt
        elif sec_id == 7:
            if len(sec) == 0:
                raise WasmContainmentError("Empty WASM export section")
            cnt, p = _read_uleb128(sec, 0)
            for _ in range(cnt):
                ename, p = _read_name(sec, p)
                if not ename:
                    raise WasmContainmentError("Empty WASM export name rejected")
                if p >= len(sec):
                    raise WasmContainmentError("Truncated WASM export descriptor")
                ekind = sec[p]
                eidx, p = _read_uleb128(sec, p + 1)
                if ename in exports:
                    raise WasmContainmentError(f"Duplicate WASM export: {ename}")
                if ekind == 0:
                    if eidx >= len(func_type_indices):
                        raise WasmContainmentError(f"Exported function index out of bounds: {ename}")
                elif ekind == 1:
                    if eidx >= num_tables:
                        raise WasmContainmentError(f"Exported table index out of bounds: {ename}")
                elif ekind == 2:
                    if eidx >= len(memories):
                        raise WasmContainmentError(f"Exported memory index out of bounds: {ename}")
                elif ekind == 3:
                    if eidx >= num_globals:
                        raise WasmContainmentError(f"Exported global index out of bounds: {ename}")
                else:
                    raise WasmContainmentError(f"Unknown WASM export kind {ekind} for {ename}")
                exports[ename] = (ekind, eidx)
            if p != len(sec):
                raise WasmContainmentError("Trailing unparsed bytes in WASM Export section")
        elif sec_id == 8:
            sidx, p = _read_uleb128(sec, 0)
            if p != len(sec):
                raise WasmContainmentError("Trailing unparsed bytes in WASM Start section")
            if sidx >= len(func_type_indices):
                raise WasmContainmentError(f"Start function index out of bounds: {sidx}")
        elif sec_id == 12:
            dcnt, p = _read_uleb128(sec, 0)
            if p != len(sec):
                raise WasmContainmentError("Trailing unparsed bytes in WASM DataCount section")
            data_count_declared = dcnt
        elif sec_id == 10:
            code_bodies, p = _read_uleb128(sec, 0)
            if code_bodies != len(func_type_indices):
                raise WasmContainmentError("WASM code body count != function count")
            for _ in range(code_bodies):
                blen, p = _read_uleb128(sec, p)
                if blen == 0 or p + blen > len(sec) or sec[p + blen - 1] != 0x0B:
                    raise WasmContainmentError("Invalid or unterminated WASM code body")
                p += blen
            if p != len(sec):
                raise WasmContainmentError("Trailing unparsed bytes in WASM Code section")
        elif sec_id == 11:
            data_segments, p = _read_uleb128(sec, 0)
            for _ in range(data_segments):
                mode, p = _read_uleb128(sec, p)
                if mode == 0:
                    p = _skip_wasm_init_expr(sec, p)
                elif mode == 1:
                    pass
                elif mode == 2:
                    memidx, p = _read_uleb128(sec, p)
                    if memidx >= len(memories):
                        raise WasmContainmentError("WASM data segment memory index OOB")
                    p = _skip_wasm_init_expr(sec, p)
                else:
                    raise WasmContainmentError(f"Invalid WASM data mode: {mode}")
                dlen, p = _read_uleb128(sec, p)
                if p + dlen > len(sec):
                    raise WasmContainmentError("Truncated WASM data payload")
                p += dlen
            if p != len(sec):
                raise WasmContainmentError("Trailing unparsed bytes in WASM Data section")

        pos = payload_end

    if not memories:
        raise WasmContainmentError("WASM module missing Section 5 Memory")
    if func_type_indices and (code_bodies is None or code_bodies != len(func_type_indices)):
        raise WasmContainmentError("WASM missing matching Code section")
    if data_count_declared is not None and data_segments is not None and data_count_declared != data_segments:
        raise WasmContainmentError("WASM DataCount != Data segment count")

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


def _bounded_pipe_reader(stream: Any, chunks: list[bytes], limit: int, over_evt: threading.Event, on_exceed: Any) -> None:
    total = 0
    while True:
        chunk = stream.read(8192)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            chunks.append(chunk[: max(0, limit - (total - len(chunk)))])
            over_evt.set()
            on_exceed()
            break
        chunks.append(chunk)


def _run_process_contained(
    cmd: list[str],
    *,
    timeout_s: float,
    process_memory_bytes: int = DEFAULT_PROC_MEM_LIMIT_BYTES,
    cpu_seconds: int = 10,
    input_bytes: bytes | None = None,
    max_output_bytes: int = MAX_WORKER_OUTPUT_BYTES,
    _fault_stage: str | None = None,
) -> tuple[subprocess.CompletedProcess[str], str]:
    """
    Executes child process under strict pre-execution OS containment (METRON VII):
      - Windows: CreateProcessW(CREATE_SUSPENDED) -> CreateJobObjectW ->
        SetInformationJobObject(KILL_ON_JOB_CLOSE | PROCESS_MEMORY | ACTIVE_PROCESS=1)
        -> AssignProcessToJobObject (fail-closed) -> ResumeThread -> 1 MiB stream caps.
      - POSIX/Linux: start_new_session (setsid) + setrlimit(CPU, AS[Linux], FSIZE)
        + os.killpg(-pid, SIGKILL) on exit/timeout/oversize + 1 MiB stream caps.
    """
    if os.name == "nt":
        class _SECURITY_ATTRIBUTES(ctypes.Structure):
            _fields_ = [
                ("nLength", wt.DWORD),
                ("lpSecurityDescriptor", wt.LPVOID),
                ("bInheritHandle", wt.BOOL),
            ]

        class _STARTUPINFOW(ctypes.Structure):
            _fields_ = [
                ("cb", wt.DWORD),
                ("lpReserved", wt.LPWSTR),
                ("lpDesktop", wt.LPWSTR),
                ("lpTitle", wt.LPWSTR),
                ("dwX", wt.DWORD),
                ("dwY", wt.DWORD),
                ("dwXSize", wt.DWORD),
                ("dwYSize", wt.DWORD),
                ("dwXCountChars", wt.DWORD),
                ("dwYCountChars", wt.DWORD),
                ("dwFillAttribute", wt.DWORD),
                ("dwFlags", wt.DWORD),
                ("wShowWindow", wt.WORD),
                ("cbReserved2", wt.WORD),
                ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
                ("hStdInput", wt.HANDLE),
                ("hStdOutput", wt.HANDLE),
                ("hStdError", wt.HANDLE),
            ]

        class _PROCESS_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("hProcess", wt.HANDLE),
                ("hThread", wt.HANDLE),
                ("dwProcessId", wt.DWORD),
                ("dwThreadId", wt.DWORD),
            ]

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

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreatePipe.argtypes = [ctypes.POINTER(wt.HANDLE), ctypes.POINTER(wt.HANDLE), ctypes.POINTER(_SECURITY_ATTRIBUTES), wt.DWORD]
        k32.CreatePipe.restype = wt.BOOL
        k32.SetHandleInformation.argtypes = [wt.HANDLE, wt.DWORD, wt.DWORD]
        k32.SetHandleInformation.restype = wt.BOOL
        k32.CreateProcessW.argtypes = [
            wt.LPCWSTR, wt.LPWSTR, wt.LPVOID, wt.LPVOID, wt.BOOL, wt.DWORD, wt.LPVOID, wt.LPCWSTR,
            ctypes.POINTER(_STARTUPINFOW), ctypes.POINTER(_PROCESS_INFORMATION),
        ]
        k32.CreateProcessW.restype = wt.BOOL
        k32.CreateJobObjectW.argtypes = [wt.LPVOID, wt.LPCWSTR]
        k32.CreateJobObjectW.restype = wt.HANDLE
        k32.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, wt.LPVOID, wt.DWORD]
        k32.SetInformationJobObject.restype = wt.BOOL
        k32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
        k32.AssignProcessToJobObject.restype = wt.BOOL
        k32.ResumeThread.argtypes = [wt.HANDLE]
        k32.ResumeThread.restype = wt.DWORD
        k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
        k32.WaitForSingleObject.restype = wt.DWORD
        k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
        k32.GetExitCodeProcess.restype = wt.BOOL
        k32.TerminateJobObject.argtypes = [wt.HANDLE, wt.UINT]
        k32.TerminateJobObject.restype = wt.BOOL
        k32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
        k32.TerminateProcess.restype = wt.BOOL
        k32.ReadFile.argtypes = [wt.HANDLE, wt.LPVOID, wt.DWORD, ctypes.POINTER(wt.DWORD), wt.LPVOID]
        k32.ReadFile.restype = wt.BOOL
        k32.WriteFile.argtypes = [wt.HANDLE, wt.LPCVOID, wt.DWORD, ctypes.POINTER(wt.DWORD), wt.LPVOID]
        k32.WriteFile.restype = wt.BOOL
        k32.CloseHandle.argtypes = [wt.HANDLE]
        k32.CloseHandle.restype = wt.BOOL

        sa = _SECURITY_ATTRIBUTES(ctypes.sizeof(_SECURITY_ATTRIBUTES), None, True)
        stdin_r, stdin_w = wt.HANDLE(), wt.HANDLE()
        stdout_r, stdout_w = wt.HANDLE(), wt.HANDLE()
        stderr_r, stderr_w = wt.HANDLE(), wt.HANDLE()
        handles_to_close: list[wt.HANDLE] = []

        def _mk_pipe(r_h: wt.HANDLE, w_h: wt.HANDLE, keep_parent_read: bool) -> None:
            if not k32.CreatePipe(ctypes.byref(r_h), ctypes.byref(w_h), ctypes.byref(sa), 0):
                raise WasmContainmentError(f"CreatePipe failed: {ctypes.get_last_error()}")
            handles_to_close.extend([r_h, w_h])
            parent_h = r_h if keep_parent_read else w_h
            if not k32.SetHandleInformation(parent_h, 0x00000001, 0):  # clear HANDLE_FLAG_INHERIT
                raise WasmContainmentError(f"SetHandleInformation failed: {ctypes.get_last_error()}")

        job = wt.HANDLE()
        pi = _PROCESS_INFORMATION()
        try:
            _mk_pipe(stdin_r, stdin_w, False)
            _mk_pipe(stdout_r, stdout_w, True)
            _mk_pipe(stderr_r, stderr_w, True)

            si = _STARTUPINFOW()
            si.cb = ctypes.sizeof(_STARTUPINFOW)
            si.dwFlags = 0x00000100 | 0x00000001  # STARTF_USESTDHANDLES | STARTF_USESHOWWINDOW
            si.wShowWindow = 0
            si.hStdInput = stdin_r
            si.hStdOutput = stdout_w
            si.hStdError = stderr_w

            cmdline = subprocess.list2cmdline(cmd)
            cmd_buf = ctypes.create_unicode_buffer(cmdline)
            create_flags = 0x00000004 | 0x08000000  # CREATE_SUSPENDED | CREATE_NO_WINDOW
            ok = k32.CreateProcessW(None, cmd_buf, None, None, True, create_flags, None, None, ctypes.byref(si), ctypes.byref(pi))
            if not ok:
                raise WasmContainmentError(f"CreateProcessW(CREATE_SUSPENDED) failed: {ctypes.get_last_error()}")

            # Parent must close child pipe ends immediately so EOF detection works
            for child_h in (stdin_r, stdout_w, stderr_w):
                k32.CloseHandle(child_h)
                if child_h in handles_to_close:
                    handles_to_close.remove(child_h)

            if _fault_stage == "job_create":
                raise WasmContainmentError("Injected fault: CreateJobObjectW failed (process never resumed)")
            job = k32.CreateJobObjectW(None, None)
            if not job:
                raise WasmContainmentError(f"CreateJobObjectW failed: {ctypes.get_last_error()}")

            if _fault_stage == "job_limit":
                raise WasmContainmentError("Injected fault: SetInformationJobObject failed (process never resumed)")
            info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            # KILL_ON_JOB_CLOSE (0x2000) | PROCESS_MEMORY (0x0100) | ACTIVE_PROCESS (0x0008)
            info.BasicLimitInformation.LimitFlags = 0x2000 | 0x0100 | 0x0008
            info.BasicLimitInformation.ActiveProcessLimit = 1
            info.ProcessMemoryLimit = int(process_memory_bytes)
            if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
                raise WasmContainmentError(f"SetInformationJobObject failed: {ctypes.get_last_error()}")

            if _fault_stage == "job_assign" or not k32.AssignProcessToJobObject(job, pi.hProcess):
                raise WasmContainmentError("AssignProcessToJobObject failed before ResumeThread (fail-closed)")

            if _fault_stage == "resume_thread":
                raise WasmContainmentError("Injected fault: ResumeThread failed (process aborted before execution)")
            prev_suspend = k32.ResumeThread(pi.hThread)
            if prev_suspend == 0xFFFFFFFF:
                raise WasmContainmentError(f"ResumeThread failed: {ctypes.get_last_error()}")

            over_evt = threading.Event()
            kill_lock = threading.Lock()

            def _kill_job() -> None:
                with kill_lock:
                    if job:
                        k32.TerminateJobObject(job, 1)

            def _write_stdin() -> None:
                try:
                    data = input_bytes or b""
                    off = 0
                    while off < len(data):
                        chunk = data[off : off + 65536]
                        written = wt.DWORD(0)
                        if not k32.WriteFile(stdin_w, chunk, len(chunk), ctypes.byref(written), None) or written.value == 0:
                            break
                        off += written.value
                finally:
                    if stdin_w in handles_to_close:
                        handles_to_close.remove(stdin_w)
                        k32.CloseHandle(stdin_w)

            out_chunks: list[bytes] = []
            err_chunks: list[bytes] = []

            def _read_win_pipe(pipe_h: wt.HANDLE, dest: list[bytes]) -> None:
                buf = ctypes.create_string_buffer(8192)
                total = 0
                nread = wt.DWORD(0)
                while True:
                    ok_r = k32.ReadFile(pipe_h, buf, 8192, ctypes.byref(nread), None)
                    n = nread.value
                    if not ok_r or n == 0:
                        break
                    total += n
                    if total > max_output_bytes:
                        keep = max(0, max_output_bytes - (total - n))
                        if keep > 0:
                            dest.append(buf.raw[:keep])
                        over_evt.set()
                        _kill_job()
                        break
                    dest.append(buf.raw[:n])

            t_in = threading.Thread(target=_write_stdin, daemon=True)
            t_out = threading.Thread(target=_read_win_pipe, args=(stdout_r, out_chunks), daemon=True)
            t_err = threading.Thread(target=_read_win_pipe, args=(stderr_r, err_chunks), daemon=True)
            t_in.start()
            t_out.start()
            t_err.start()

            wait_ms = max(1, int(timeout_s * 1000))
            wres = k32.WaitForSingleObject(pi.hProcess, wait_ms)
            if wres == 0x00000102:  # WAIT_TIMEOUT
                _kill_job()
                t_out.join(timeout=1.0)
                t_err.join(timeout=1.0)
                raise subprocess.TimeoutExpired(cmd, timeout_s)

            t_in.join(timeout=1.0)
            t_out.join(timeout=2.0)
            t_err.join(timeout=2.0)

            if over_evt.is_set():
                raise WasmContainmentError(f"Contained child output exceeded {max_output_bytes} byte cap")

            ec = wt.DWORD(1)
            k32.GetExitCodeProcess(pi.hProcess, ctypes.byref(ec))
            stdout_txt = b"".join(out_chunks).decode("utf-8", "replace")
            stderr_txt = b"".join(err_chunks).decode("utf-8", "replace")
            return subprocess.CompletedProcess(cmd, int(ec.value), stdout_txt, stderr_txt), f"win32_suspended_job_mem_{process_memory_bytes}"
        finally:
            if pi.hProcess:
                k32.TerminateProcess(pi.hProcess, 1)
            if job:
                k32.TerminateJobObject(job, 1)
                k32.CloseHandle(job)
            if pi.hThread:
                k32.CloseHandle(pi.hThread)
            if pi.hProcess:
                k32.CloseHandle(pi.hProcess)
            for h in handles_to_close:
                k32.CloseHandle(h)
    else:
        import resource

        def _preexec() -> None:
            if _fault_stage is not None:
                raise WasmContainmentError(f"Injected POSIX pre-exec containment fault ({_fault_stage}); child never exec'd")
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
            resource.setrlimit(resource.RLIMIT_FSIZE, (16 * 1024 * 1024, 16 * 1024 * 1024))
            if os.uname().sysname.lower() == "linux" and process_memory_bytes > 0:
                data_cap = (
                    process_memory_bytes
                    if process_memory_bytes < 256 * 1024 * 1024
                    else max(process_memory_bytes, POSIX_DEFAULT_RLIMIT_DATA_BYTES)
                )
                va_cap = (
                    process_memory_bytes
                    if process_memory_bytes < 256 * 1024 * 1024
                    else max(process_memory_bytes, POSIX_DEFAULT_RLIMIT_AS_BYTES)
                )
                resource.setrlimit(resource.RLIMIT_DATA, (data_cap, data_cap))
                resource.setrlimit(resource.RLIMIT_AS, (va_cap, va_cap))

        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
                preexec_fn=_preexec,
            )
        except WasmContainmentError:
            raise
        except subprocess.SubprocessError as exc:
            raise WasmContainmentError(f"POSIX pre-exec containment failure: {exc}") from exc
        over_evt = threading.Event()

        def _kill_pg() -> None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

        out_chunks: list[bytes] = []
        err_chunks: list[bytes] = []

        def _write_posix_in() -> None:
            try:
                if proc.stdin is not None:
                    if input_bytes:
                        proc.stdin.write(input_bytes)
                    proc.stdin.close()
            except OSError:
                pass

        t_in = threading.Thread(target=_write_posix_in, daemon=True)
        t_out = threading.Thread(target=_bounded_pipe_reader, args=(proc.stdout, out_chunks, max_output_bytes, over_evt, _kill_pg), daemon=True)
        t_err = threading.Thread(target=_bounded_pipe_reader, args=(proc.stderr, err_chunks, max_output_bytes, over_evt, _kill_pg), daemon=True)
        t_in.start()
        t_out.start()
        t_err.start()
        try:
            rc = proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            _kill_pg()
            t_out.join(timeout=1.0)
            t_err.join(timeout=1.0)
            raise
        finally:
            if proc.poll() is None:
                _kill_pg()
            t_in.join(timeout=0.5)
            t_out.join(timeout=1.0)
            t_err.join(timeout=1.0)
            for s in (proc.stdin, proc.stdout, proc.stderr):
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        pass

        if over_evt.is_set():
            raise WasmContainmentError(f"Contained child output exceeded {max_output_bytes} byte cap")
        mech = f"posix_setsid_rlimit_cpu_{cpu_seconds}s"
        if os.uname().sysname.lower() == "linux":
            data_cap = (
                process_memory_bytes
                if process_memory_bytes < 256 * 1024 * 1024
                else max(process_memory_bytes, POSIX_DEFAULT_RLIMIT_DATA_BYTES)
            )
            va_cap = (
                process_memory_bytes
                if process_memory_bytes < 256 * 1024 * 1024
                else max(process_memory_bytes, POSIX_DEFAULT_RLIMIT_AS_BYTES)
            )
            mech += f"_data_{data_cap}_as_{va_cap}"
        return subprocess.CompletedProcess(
            cmd,
            rc,
            b"".join(out_chunks).decode("utf-8", "replace"),
            b"".join(err_chunks).decode("utf-8", "replace"),
        ), mech


def _run_wasmtime_worker_request(req: dict[str, Any]) -> dict[str, Any]:
    """Execute authenticated WASM/ZCAR workload inside isolated Wasmtime worker process."""
    import wasmtime

    expected_sha = req.get("request_sha256")
    check_obj = {k: v for k, v in req.items() if k != "request_sha256"}
    canon_req = json.dumps(check_obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if _sha256_hex(canon_req) != expected_sha:
        raise WasmContainmentError("Wasmtime worker request_sha256 substitution/tamper rejected")

    mode = req.get("mode")
    if mode == "raw_wasm":
        wasm_bytes = base64.b64decode(req["wasm_b64"])
        export_name = str(req["export_name"])
        max_mem = int(req["max_memory_bytes"])
        max_ms = int(req["max_runtime_ms"])
        fuel_limit = int(req.get("fuel_limit", 2_000_000))
        call_args = list(req.get("args", []))
        insp = parse_wasm_sections(wasm_bytes, max_memory_bytes=max_mem, allow_imports=False, required_exports=(export_name,))

        cfg = wasmtime.Config()
        cfg.consume_fuel = True
        cfg.epoch_interruption = True
        engine = wasmtime.Engine(cfg)
        store = wasmtime.Store(engine)
        store.set_fuel(fuel_limit)
        store.set_limits(memory_size=max_mem)
        store.set_epoch_deadline(1)
        stop_evt = threading.Event()

        def _watchdog() -> None:
            if not stop_evt.wait(max_ms / 1000.0):
                engine.increment_epoch()

        timer = threading.Thread(target=_watchdog, daemon=True)
        timer.start()
        try:
            mod = wasmtime.Module(engine, wasm_bytes)
            inst = wasmtime.Instance(store, mod, [])
            fn = inst.exports(store).get(export_name)
            if fn is None:
                raise WasmContainmentError(f"Missing export: {export_name}")
            ret = fn(store, *call_args)
            mem_exp = inst.exports(store).get("memory")
            mem_bytes = mem_exp.data_len(store) if mem_exp is not None else 0
            if mem_bytes > max_mem:
                raise WasmContainmentError(f"Linear memory cap exceeded: {mem_bytes} > {max_mem}")
            return {
                "backend": "wasmtime_contained",
                "return_value": ret,
                "fuel_remaining": store.get_fuel(),
                "memory_bytes": mem_bytes,
                "sections": list(insp.section_ids),
            }
        except Exception as exc:
            raise WasmContainmentError(f"Wasmtime containment trap: {exc}") from exc
        finally:
            stop_evt.set()
            timer.join(timeout=0.2)

    if mode == "zcar_vectors":
        # Parent already authenticated .zcar hybrid signatures; contained worker never spawns grandchild processes
        wasm_bytes = base64.b64decode(req["wasm_b64"])
        vectors = req["vectors"]
        max_mem = int(req["max_memory_bytes"])
        parse_wasm_sections(wasm_bytes, max_memory_bytes=max_mem, allow_imports=False)
        kind = vectors["kind"]

        cfg = wasmtime.Config()
        cfg.consume_fuel = True
        engine = wasmtime.Engine(cfg)
        mod = wasmtime.Module(engine, wasm_bytes)

        if kind == "vec_fma":
            a_bits, b_bits, c_bits = vectors["a_bits"], vectors["b_bits"], vectors["c_bits"]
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
            got = list(struct.unpack(f"<{n}I", raw_out))
            if got != vectors["expected_out_bits"]:
                raise WasmContainmentError("Wasmtime vec_fma parity mismatch")
            return {"backend": "wasmtime_contained_scalar", "kind": kind, "checks": len(got), "verdict": "PASS"}

        if kind == "fft_1d":
            checks = 0
            tol = float(vectors["max_abs_err"])
            for case in vectors["cases"]:
                store = wasmtime.Store(engine)
                store.set_fuel(20_000_000)
                store.set_limits(memory_size=max_mem)
                inst = wasmtime.Instance(store, mod, [])
                ex = inst.exports(store)
                mem = ex["memory"]
                ex["aether_init_fixtures"](store, 1337)
                n = len(case["re_in"])
                pr, pi_ptr, po = ex["aether_buf_fft_re"](store), ex["aether_buf_fft_im"](store), ex["aether_buf_out"](store)
                mem.write(store, struct.pack(f"<{n}f", *case["re_in"]), pr)
                mem.write(store, struct.pack(f"<{n}f", *case["im_in"]), pi_ptr)
                ex["aether_fft_1d"](store, n, 0)
                if mem.data_len(store) > max_mem:
                    raise WasmContainmentError("Linear memory exceeded budget")
                raw_out = mem.read(store, po, po + n * 8)
                floats = struct.unpack(f"<{n * 2}f", raw_out)
                for i in range(case["n"]):
                    if abs(floats[i] - case["expected_re"][i]) > tol or abs(floats[n + i] - case["expected_im"][i]) > tol:
                        raise WasmContainmentError(f"Wasmtime fft_1d N={case['n']} error > {tol}")
                    checks += 1
            return {"backend": "wasmtime_contained_scalar", "kind": kind, "checks": checks, "verdict": "PASS"}
        raise ZcarError(f"Unsupported kernel kind: {kind}")
    raise WasmContainmentError(f"Unknown wasmtime worker mode: {mode!r}")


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
    isolate_subprocess: bool = True,
) -> dict[str, Any]:
    insp = parse_wasm_sections(
        wasm_bytes,
        max_memory_bytes=max_memory_bytes,
        allow_imports=False,
        required_exports=(export_name,),
    )
    call_args = args or []
    use_wt = (backend == "wasmtime") or (backend == "auto" and has_wasmtime())

    if use_wt and isolate_subprocess:
        req_base = {
            "mode": "raw_wasm",
            "wasm_b64": base64.b64encode(wasm_bytes).decode("ascii"),
            "export_name": export_name,
            "max_memory_bytes": max_memory_bytes,
            "max_runtime_ms": max_runtime_ms,
            "fuel_limit": fuel_limit,
            "args": call_args,
        }
        canon_req = json.dumps(req_base, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        req_payload = json.dumps({**req_base, "request_sha256": _sha256_hex(canon_req)}).encode("utf-8")
        t0 = time.perf_counter()
        res, os_mech = _run_process_contained(
            [sys.executable, str(Path(__file__).resolve()), "--wasmtime-worker"],
            timeout_s=max(2.0, (max_runtime_ms / 1000.0) + 2.0),
            process_memory_bytes=process_memory_bytes,
            input_bytes=req_payload,
        )
        if res.returncode != 0:
            raise WasmContainmentError(
                f"Wasmtime contained worker trap ({os_mech}, exit {res.returncode}): {res.stderr.strip() or res.stdout.strip()}"
            )
        out = _strict_json_loads(res.stdout)
        out["sections"] = insp.section_ids
        out["os_process_containment"] = os_mech
        out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        return out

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
    req_base = {
        "mode": "raw_wasm",
        "wasm_b64": base64.b64encode(wasm_bytes).decode("ascii"),
        "export_name": export_name,
        "max_memory_bytes": max_memory_bytes,
        "max_runtime_ms": max_runtime_ms,
        "args": call_args,
    }
    canon_req = json.dumps(req_base, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    req_payload = json.dumps({**req_base, "request_sha256": _sha256_hex(canon_req)}).encode("utf-8")
    t0 = time.perf_counter()
    res, os_mech = _run_process_contained(
        [node_bin, "--max-old-space-size=128", str(DEFAULT_ZCAR_MJS), "--worker-stdin"],
        timeout_s=max(2.0, (max_runtime_ms / 1000.0) + 2.0),
        process_memory_bytes=process_memory_bytes,
        input_bytes=req_payload,
    )
    if res.returncode != 0:
        raise WasmContainmentError(
            f"Node containment trap ({os_mech}, exit {res.returncode}): {res.stderr.strip() or res.stdout.strip()}"
        )
    out = _strict_json_loads(res.stdout)
    out["sections"] = insp.section_ids
    out["os_process_containment"] = os_mech
    out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    return out


def execute_zcar_vectors(
    zcar_path: Path,
    external_anchor: dict[str, Any],
    *,
    use_simd: bool = False,
) -> dict[str, Any]:
    verified = verify_zcar_bundle(zcar_path, external_anchor)
    manifest = verified["manifest"]
    exe = manifest["execution"]
    max_ms = int(exe["max_runtime_ms"])

    if has_wasmtime() and not use_simd:
        req_base = {
            "mode": "zcar_vectors",
            "wasm_b64": base64.b64encode(verified["entries"]["kernel.wasm"]).decode("ascii"),
            "vectors": verified["vectors"],
            "max_memory_bytes": int(exe["max_memory_bytes"]),
        }
        canon_req = json.dumps(req_base, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        req_payload = json.dumps({**req_base, "request_sha256": _sha256_hex(canon_req)}).encode("utf-8")
        res, os_mech = _run_process_contained(
            [sys.executable, str(Path(__file__).resolve()), "--wasmtime-worker"],
            timeout_s=max(5.0, (max_ms / 1000.0) * 5.0 + 5.0),
            input_bytes=req_payload,
        )
        if res.returncode != 0:
            raise WasmContainmentError(
                f"Wasmtime .zcar execution failed ({os_mech}, exit {res.returncode}): {res.stderr.strip() or res.stdout.strip()}"
            )
        out = _strict_json_loads(res.stdout)
        out["os_process_containment"] = os_mech
        return out

    node_bin = _find_node_bin()
    if node_bin is None:
        raise WasmContainmentError("Node.js binary not found for .zcar execution")
    req_base = {
        "mode": "zcar_vectors",
        "zcar_b64": base64.b64encode(zcar_path.read_bytes()).decode("ascii"),
        "anchor": external_anchor,
        "variant": "simd" if use_simd else "scalar",
    }
    canon_req = json.dumps(req_base, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    req_payload = json.dumps({**req_base, "request_sha256": _sha256_hex(canon_req)}).encode("utf-8")
    res, os_mech = _run_process_contained(
        [node_bin, "--max-old-space-size=128", str(DEFAULT_ZCAR_MJS), "--worker-stdin"],
        timeout_s=max(5.0, (max_ms / 1000.0) * 5.0 + 5.0),
        input_bytes=req_payload,
    )
    if res.returncode != 0:
        raise WasmContainmentError(
            f"Node .zcar execution failed ({os_mech}, exit {res.returncode}): {res.stderr.strip() or res.stdout.strip()}"
        )
    out = _strict_json_loads(res.stdout)
    out["os_process_containment"] = os_mech
    return out


if __name__ == "__main__" and "--wasmtime-worker" in sys.argv:
    try:
        raw_in = sys.stdin.buffer.read(32 * 1024 * 1024 + 1)
        if len(raw_in) > 32 * 1024 * 1024:
            raise WasmContainmentError("Worker stdin payload exceeded 32 MiB")
        req_obj = _strict_json_loads(raw_in.decode("utf-8"))
        out_obj = _run_wasmtime_worker_request(req_obj)
        sys.stdout.write(json.dumps(out_obj))
    except Exception as exc:
        sys.stderr.write(f"Wasmtime worker error: {exc}\n")
        raise SystemExit(1)
