#!/usr/bin/env python3
"""
ZKAEDI SPHRAGIS OMEGA IV (EPIPHANEIA) — Host-Side Independent Execution Evidence Collector.

Runs strictly outside monitored workloads to record actual exit codes, host monotonic
durations, bounded streaming stdout/stderr hashes (`MT-04`), execution origin context
(`MT-01`, `MT-05`), and payload file digests (`zkaedi.sphragis.execution_receipt.v1`).
Never touches private signing keys.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

EXECUTION_RECEIPT_SCHEMA_V1 = "zkaedi.sphragis.execution_receipt.v1"
COLLECTOR_BOUNDARY = "host_independent_of_monitored_workload"
COLLECTOR_VERSION = "1.1.0"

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


def _drain_stream_bounded(pipe: Any, max_capture_bytes: int, sink: dict[str, Any]) -> None:
    hasher = hashlib.sha256()
    captured = bytearray()
    total = 0
    truncated = False
    try:
        while True:
            chunk = pipe.read(4096)
            if not chunk:
                break
            total += len(chunk)
            hasher.update(chunk)
            if len(captured) < max_capture_bytes:
                rem = max_capture_bytes - len(captured)
                captured.extend(chunk[:rem])
                if len(chunk) > rem:
                    truncated = True
            else:
                truncated = True
    finally:
        try:
            pipe.close()
        except OSError:
            pass
    sink["total_bytes"] = total
    sink["truncated"] = truncated
    sink["sha256"] = f"sha256:{hasher.hexdigest()}"


def run_monitored_step(
    step_id: str,
    command: list[str],
    cwd: Path | str | None = None,
    timeout_sec: float = 60.0,
    env: dict[str, str] | None = None,
    max_stream_bytes: int = MAX_STREAM_CAPTURE_BYTES,
) -> dict[str, Any]:
    if not isinstance(step_id, str) or not step_id.strip():
        raise ValueError(f"Invalid step_id: {step_id!r}")
    if not isinstance(command, list) or not command or not all(isinstance(x, str) for x in command):
        raise ValueError("command must be a non-empty list of strings")
    if isinstance(timeout_sec, bool) or not math.isfinite(timeout_sec) or timeout_sec <= 0.0:
        raise ValueError(f"timeout_sec must be finite > 0: {timeout_sec!r}")
    if type(max_stream_bytes) is not int or max_stream_bytes <= 0:
        raise ValueError(f"max_stream_bytes must be positive int: {max_stream_bytes!r}")

    started_utc = _utc_now_iso()
    t0 = time.monotonic()
    proc = subprocess.Popen(
        command,
        cwd=str(cwd) if cwd is not None else None,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    out_sink: dict[str, Any] = {"total_bytes": 0, "truncated": False, "sha256": f"sha256:{hashlib.sha256(b'').hexdigest()}"}
    err_sink: dict[str, Any] = {"total_bytes": 0, "truncated": False, "sha256": f"sha256:{hashlib.sha256(b'').hexdigest()}"}
    t_out = threading.Thread(target=_drain_stream_bounded, args=(proc.stdout, max_stream_bytes, out_sink), daemon=True)
    t_err = threading.Thread(target=_drain_stream_bounded, args=(proc.stderr, max_stream_bytes, err_sink), daemon=True)
    t_out.start()
    t_err.start()

    timed_out = False
    try:
        rc = proc.wait(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        timed_out = True
        proc.kill()
        rc = proc.wait()
    t_out.join(timeout=5.0)
    t_err.join(timeout=5.0)

    elapsed = round(max(time.monotonic() - t0, 1e-6), 6)
    finished_utc = _utc_now_iso()
    return {
        "id": step_id,
        "status": "timeout" if timed_out else ("ok" if rc == 0 else "failed"),
        "exit_code": -1 if timed_out else int(rc),
        "observed_wall_time_s": elapsed,
        "started_utc": started_utc,
        "finished_utc": finished_utc,
        "stdout_sha256": out_sink["sha256"],
        "stderr_sha256": err_sink["sha256"],
        "stdout_total_bytes": out_sink["total_bytes"],
        "stderr_total_bytes": err_sink["total_bytes"],
        "stdout_truncated": out_sink["truncated"],
        "stderr_truncated": err_sink["truncated"],
    }


def reconcile_chimera_correctness(
    report_path: Path,
    expected_observations: list[str] | None = None,
    max_runtime_seconds: float = 10.0,
) -> dict[str, Any]:
    doc = json.loads(report_path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError("chimera_run_report.json must be object")
    if doc.get("status") != "ok":
        raise ValueError(f"chimera status must be 'ok', got {doc.get('status')!r}")
    if "baseline_checksum" in doc and type(doc["baseline_checksum"]) is not int:
        raise ValueError(f"baseline_checksum must be strict int: {doc['baseline_checksum']!r}")
    if "generations_requested" in doc and "generations_completed" in doc:
        if doc["generations_completed"] != doc["generations_requested"]:
            raise ValueError(
                f"generations_completed={doc['generations_completed']} != generations_requested={doc['generations_requested']}"
            )
    obs = doc.get("observations")
    if isinstance(obs, list):
        ids = [o.get("id") for o in obs if isinstance(o, dict)]
        if expected_observations is not None and set(ids) != set(expected_observations):
            raise ValueError(f"observations mismatch: expected {expected_observations}, got {ids}")
        for o in obs:
            wt = o.get("wall_time_s")
            if isinstance(wt, bool) or not isinstance(wt, (int, float)) or wt <= 0 or wt > max_runtime_seconds:
                raise ValueError(f"Timing out of budget: {o}")
    return {
        "status": doc.get("status"),
        "baseline_checksum": doc.get("baseline_checksum"),
        "generations_completed": doc.get("generations_completed"),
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
    execution_origin: str = "local_fixture",
    execution_context: dict[str, Any] | None = None,
) -> Path:
    if execution_origin not in ("local_fixture", "github_hosted_runner"):
        raise ValueError(f"Invalid execution_origin: {execution_origin!r}")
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
    ctx = {"execution_origin": execution_origin}
    if execution_context:
        ctx.update(execution_context)
        ctx["execution_origin"] = execution_origin

    receipt: dict[str, Any] = {
        "schema": EXECUTION_RECEIPT_SCHEMA_V1,
        "collector_boundary": COLLECTOR_BOUNDARY,
        "collector_version": COLLECTOR_VERSION,
        "collected_at_utc": _utc_now_iso(),
        "policy_hash": norm_policy,
        "execution_context": ctx,
        "executed_workflows": executed_workflows,
        "observed_artifacts": sorted(observed_artifacts, key=lambda x: x["path"]),
    }
    if workload_contract_id is not None:
        receipt["workload_contract_id"] = workload_contract_id

    out_path = bundle_dir.resolve() / "workflow_execution_receipt.json"
    out_path.write_bytes((json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ZKAEDI SPHRAGIS Host-Side Evidence Collector")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run-step", help="Execute and measure one monitored workflow step")
    p_run.add_argument("--id", required=True)
    p_run.add_argument("--out", required=True)
    p_run.add_argument("--timeout", type=float, default=60.0)
    p_run.add_argument("--max-stream-bytes", type=int, default=MAX_STREAM_CAPTURE_BYTES)
    p_run.add_argument("command", nargs=argparse.REMAINDER)

    p_fin = sub.add_parser("finalize-receipt", help="Collect payload digests and write workflow_execution_receipt.json")
    p_fin.add_argument("--bundle-dir", required=True)
    p_fin.add_argument("--steps", nargs="+", required=True)
    p_fin.add_argument("--policy-hash", required=True)
    p_fin.add_argument("--workload-contract", default=None)
    p_fin.add_argument("--execution-origin", default="local_fixture", choices=("local_fixture", "github_hosted_runner"))
    p_fin.add_argument("--repository", default=None)
    p_fin.add_argument("--commit", default=None)
    p_fin.add_argument("--workflow-ref", default=None)
    p_fin.add_argument("--run-id", default=None)
    p_fin.add_argument("--run-attempt", default=None)

    args = parser.parse_args(argv)
    if args.cmd == "run-step":
        cmd = list(args.command)
        if cmd and cmd[0] == "--":
            cmd = cmd[1:]
        step = run_monitored_step(
            args.id, cmd, timeout_sec=args.timeout, max_stream_bytes=args.max_stream_bytes
        )
        Path(args.out).write_text(json.dumps(step, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return 0 if step["exit_code"] == 0 else 1

    steps = [json.loads(Path(sp).read_text(encoding="utf-8")) for sp in args.steps]
    bdir = Path(args.bundle_dir)
    obs = collect_observed_artifacts(bdir)
    ctx = {
        k: v
        for k, v in (
            ("repository", args.repository),
            ("source_commit", args.commit),
            ("workflow_ref", args.workflow_ref),
            ("run_id", args.run_id),
            ("run_attempt", args.run_attempt),
        )
        if v is not None
    }
    write_execution_receipt(
        bundle_dir=bdir,
        executed_workflows=steps,
        observed_artifacts=obs,
        policy_hash=args.policy_hash,
        workload_contract_id=args.workload_contract,
        execution_origin=args.execution_origin,
        execution_context=ctx,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
