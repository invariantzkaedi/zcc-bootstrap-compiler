#!/usr/bin/env python3
"""
ZKAEDI SPHRAGIS OMEGA III (MARTYRIA) — Independent Host-Side Execution Evidence Collector (G04).

Runs strictly outside the monitored workload (host/orchestrator boundary) to observe
actual command exits, host monotonic wall-clock durations, and payload file SHA-256 digests.
Produces `workflow_execution_receipt.json` (`zkaedi.sphragis.execution_receipt.v1`) without
holding or accessing private signing keys.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

EXECUTION_RECEIPT_SCHEMA_V1 = "zkaedi.sphragis.execution_receipt.v1"
COLLECTOR_BOUNDARY = "host_independent_of_monitored_workload"
COLLECTOR_VERSION = "1.0.0"

MAX_BUNDLE_FILES = 256
MAX_ARTIFACT_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BUNDLE_BYTES = 128 * 1024 * 1024
MAX_DIR_DEPTH = 8
MAX_STREAM_CAPTURE_BYTES = 16 * 1024 * 1024

PRIVATE_KEY_HEADER_RE = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
CONTROL_EXCLUDED_NAMES = {
    "manifest.json",
    "manifest.sig.json",
    "provenance.intoto.json",
    "workflow_execution_receipt.json",
}


def _utc_now_iso() -> str:
    return (
        datetime.datetime.now(datetime.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _normalize_sha256_prefixed(digest: str, label: str = "digest") -> str:
    if not isinstance(digest, str):
        raise ValueError(f"{label} must be a string")
    raw = digest.strip().lower()
    if raw.startswith("sha256:"):
        raw = raw[7:]
    if len(raw) != 64 or any(c not in "0123456789abcdef" for c in raw):
        raise ValueError(f"Invalid SHA-256 {label}: {digest!r}")
    return f"sha256:{raw}"


def _has_symlink_component(path: Path) -> bool:
    cur = path.absolute()
    for node in (cur, *cur.parents):
        try:
            if node.is_symlink():
                return True
        except OSError:
            return True
    return False


def run_monitored_step(
    step_id: str,
    command: list[str],
    cwd: Path | str | None = None,
    timeout_sec: float = 60.0,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    if not isinstance(step_id, str) or not step_id.strip():
        raise ValueError(f"Invalid step_id: {step_id!r}")
    if not isinstance(command, list) or not command or not all(isinstance(x, str) for x in command):
        raise ValueError("command must be a non-empty list of strings")
    if isinstance(timeout_sec, bool) or not math.isfinite(timeout_sec) or timeout_sec <= 0.0:
        raise ValueError(f"timeout_sec must be finite > 0: {timeout_sec!r}")

    started_utc = _utc_now_iso()
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            command,
            cwd=str(cwd) if cwd is not None else None,
            env=env,
            capture_output=True,
            timeout=timeout_sec,
        )
        elapsed = round(max(time.monotonic() - t0, 1e-6), 6)
        finished_utc = _utc_now_iso()
        out_b = proc.stdout[:MAX_STREAM_CAPTURE_BYTES]
        err_b = proc.stderr[:MAX_STREAM_CAPTURE_BYTES]
        return {
            "id": step_id,
            "status": "ok" if proc.returncode == 0 else "failed",
            "exit_code": int(proc.returncode),
            "observed_wall_time_s": elapsed,
            "started_utc": started_utc,
            "finished_utc": finished_utc,
            "stdout_sha256": f"sha256:{hashlib.sha256(out_b).hexdigest()}",
            "stderr_sha256": f"sha256:{hashlib.sha256(err_b).hexdigest()}",
        }
    except subprocess.TimeoutExpired as exc:
        elapsed = round(max(time.monotonic() - t0, 1e-6), 6)
        finished_utc = _utc_now_iso()
        out_b = (exc.stdout or b"")[:MAX_STREAM_CAPTURE_BYTES]
        err_b = (exc.stderr or b"")[:MAX_STREAM_CAPTURE_BYTES]
        return {
            "id": step_id,
            "status": "timeout",
            "exit_code": -1,
            "observed_wall_time_s": elapsed,
            "started_utc": started_utc,
            "finished_utc": finished_utc,
            "stdout_sha256": f"sha256:{hashlib.sha256(out_b).hexdigest()}",
            "stderr_sha256": f"sha256:{hashlib.sha256(err_b).hexdigest()}",
        }


def collect_observed_artifacts(
    bundle_dir: Path,
    max_files: int = MAX_BUNDLE_FILES,
    max_file_bytes: int = MAX_ARTIFACT_FILE_BYTES,
    max_total_bytes: int = MAX_TOTAL_BUNDLE_BYTES,
    max_dir_depth: int = MAX_DIR_DEPTH,
) -> list[dict[str, Any]]:
    if _has_symlink_component(bundle_dir) or not bundle_dir.exists() or not bundle_dir.is_dir():
        raise FileNotFoundError(f"Invalid or symlink bundle_dir: {bundle_dir}")

    root = bundle_dir.resolve()
    stack: list[tuple[Path, int]] = [(root, 0)]
    observed: list[dict[str, Any]] = []
    file_count = 0
    total_bytes = 0

    while stack:
        cur, depth = stack.pop()
        if depth > max_dir_depth:
            raise ValueError(f"Directory traversal depth exceeds max_dir_depth={max_dir_depth}")
        for entry in sorted(cur.iterdir(), key=lambda p: p.name):
            if entry.is_symlink():
                raise ValueError(f"Symlink forbidden inside bundle: {entry}")
            if entry.is_dir():
                if depth + 1 > max_dir_depth:
                    raise ValueError(f"Directory depth exceeds max_dir_depth={max_dir_depth}: {entry}")
                stack.append((entry, depth + 1))
                continue
            if not entry.is_file():
                raise ValueError(f"Non-regular file forbidden inside bundle: {entry}")
            file_count += 1
            if file_count > max_files:
                raise ValueError(f"Bundle file count exceeds max_files={max_files}")
            sz = entry.stat().st_size
            if sz > max_file_bytes:
                raise ValueError(f"Artifact exceeds max_file_bytes={max_file_bytes}: {entry}")
            total_bytes += sz
            if total_bytes > max_total_bytes:
                raise ValueError(f"Aggregate bundle size exceeds max_total_bytes={max_total_bytes}")
            raw = entry.read_bytes()
            if PRIVATE_KEY_HEADER_RE.search(raw):
                raise ValueError(f"Private key PEM header forbidden inside bundle: {entry}")
            if entry.name in CONTROL_EXCLUDED_NAMES:
                continue
            rel_posix = entry.relative_to(root).as_posix()
            observed.append(
                {
                    "path": f"{bundle_dir.name}/{rel_posix}",
                    "sha256": f"sha256:{hashlib.sha256(raw).hexdigest()}",
                    "bytes": len(raw),
                }
            )

    observed.sort(key=lambda x: x["path"])
    return observed


def write_execution_receipt(
    bundle_dir: Path,
    executed_workflows: list[dict[str, Any]],
    observed_artifacts: list[dict[str, Any]],
    policy_hash: str,
    workload_contract_id: str | None = None,
) -> Path:
    if not isinstance(executed_workflows, list) or not executed_workflows:
        raise ValueError("executed_workflows must be a non-empty list")
    if not isinstance(observed_artifacts, list) or not observed_artifacts:
        raise ValueError("observed_artifacts must be a non-empty list")

    seen_ids: set[str] = set()
    for idx, step in enumerate(executed_workflows):
        if not isinstance(step, dict):
            raise ValueError(f"executed_workflows[{idx}] must be dict")
        sid = step.get("id")
        if not isinstance(sid, str) or not sid:
            raise ValueError(f"executed_workflows[{idx}] missing id")
        if sid in seen_ids:
            raise ValueError(f"Duplicate executed workflow id: {sid!r}")
        seen_ids.add(sid)
        if step.get("status") != "ok" or step.get("exit_code") != 0:
            raise ValueError(
                f"Refusing passing execution receipt for unsuccessful step {sid!r}: "
                f"status={step.get('status')!r}, exit_code={step.get('exit_code')!r}"
            )
        wt = step.get("observed_wall_time_s")
        if isinstance(wt, bool) or not isinstance(wt, (int, float)) or not math.isfinite(wt) or wt <= 0.0:
            raise ValueError(f"Invalid observed_wall_time_s for {sid!r}: {wt!r}")

    norm_policy = _normalize_sha256_prefixed(policy_hash, "policy_hash")
    receipt: dict[str, Any] = {
        "schema": EXECUTION_RECEIPT_SCHEMA_V1,
        "collector_boundary": COLLECTOR_BOUNDARY,
        "collector_version": COLLECTOR_VERSION,
        "collected_at_utc": _utc_now_iso(),
        "policy_hash": norm_policy,
        "executed_workflows": executed_workflows,
        "observed_artifacts": sorted(observed_artifacts, key=lambda x: x["path"]),
    }
    if workload_contract_id is not None:
        receipt["workload_contract_id"] = workload_contract_id

    out_path = bundle_dir.resolve() / "workflow_execution_receipt.json"
    out_path.write_bytes((json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return out_path
