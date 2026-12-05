#!/usr/bin/env python3
"""ZKAEDI AETHER v6.0.0 ("AUTOKRATOR OMEGA") — CHRONOS IV Durable Anti-Rollback State & Crash Recovery.

Implements ChronosTrustStateStore:
- Transactional write-temp -> flush -> fsync -> os.replace
- SHA-256 integrity envelope over canonical persisted trust state
- Monotonic trust_root_version & crl_version enforcement
- Equal-version digest consistency enforcement (rejects equivocation)
- CRL expiration / clock-skew fail-closed enforcement
- Explicit fail-closed recovery on missing or corrupted state (never silent reset)
- Automated qualification harness: 10,000 stateful transitions + 1,000 crash/recovery trials

ZERO Python assert statements.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REL_V60 = ROOT / "releases" / "aether-v6.0-autokrator"

STATE_SCHEMA_V6 = "ZKAEDI_CHRONOS_IV_TRUST_STATE"


class ChronosStateError(RuntimeError):
    """Typed fail-closed anti-rollback or state integrity error."""


def canonical_bytes(obj: object) -> bytes:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode("utf-8")


def sha256_hex(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def parse_utc(s: str) -> datetime:
    if not isinstance(s, str) or not s.strip():
        raise ChronosStateError("Timestamp must be a non-empty ISO-8601 UTC string")
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ChronosStateError(f"Timestamp missing timezone offset: {s}")
    return dt.astimezone(timezone.utc)


def fmt_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class ChronosTrustStateStore:
    """Durable transactional anti-rollback store with equal-version digest consistency."""

    def __init__(self, state_path: Path) -> None:
        self.state_path = Path(state_path)
        self._lock = threading.Lock()

    def initialize(
        self,
        *,
        trust_root_version: int,
        trust_root_digest: str,
        crl_version: int,
        crl_digest: str,
        crl_expires_at: str,
        now_utc: datetime | None = None,
    ) -> dict:
        if trust_root_version < 1 or crl_version < 1:
            raise ChronosStateError("Versions must be >= 1")
        now = now_utc or datetime.now(timezone.utc)
        if parse_utc(crl_expires_at) <= now:
            raise ChronosStateError("Cannot initialize with already-expired CRL")
        with self._lock:
            if self.state_path.exists():
                raise ChronosStateError("Refusing to overwrite existing trust state via initialize()")
            body = {
                "schema": STATE_SCHEMA_V6,
                "trust_root_version": int(trust_root_version),
                "trust_root_digest": str(trust_root_digest),
                "crl_version": int(crl_version),
                "crl_digest": str(crl_digest),
                "crl_expires_at": str(crl_expires_at),
                "last_verified_utc": fmt_utc(now),
                "transition_count": 1,
            }
            self._write_atomic_locked(body)
            return body

    def load_verified(self, *, allow_missing: bool = False) -> dict | None:
        with self._lock:
            if not self.state_path.exists():
                if allow_missing:
                    return None
                raise ChronosStateError("MISSING_TRUST_STATE: fail-closed recovery required (no silent reset)")
            return self._read_and_verify_locked()

    def _read_and_verify_locked(self) -> dict:
        try:
            raw = self.state_path.read_text(encoding="utf-8")
            wrapper = json.loads(raw)
        except Exception as exc:
            raise ChronosStateError(f"CORRUPTED_TRUST_STATE_PARSE: {exc}") from exc
        if not isinstance(wrapper, dict) or wrapper.get("schema") != "ZKAEDI_CHRONOS_IV_ENVELOPE":
            raise ChronosStateError("CORRUPTED_TRUST_STATE_SCHEMA")
        body = wrapper.get("state")
        exp_sha = wrapper.get("state_sha256")
        if not isinstance(body, dict) or not isinstance(exp_sha, str):
            raise ChronosStateError("CORRUPTED_TRUST_STATE_FIELDS")
        act_sha = sha256_hex(canonical_bytes(body))
        if act_sha != exp_sha:
            raise ChronosStateError(f"CORRUPTED_TRUST_STATE_DIGEST: {act_sha} != {exp_sha}")
        if body.get("schema") != STATE_SCHEMA_V6:
            raise ChronosStateError("CORRUPTED_TRUST_STATE_INNER_SCHEMA")
        if int(body.get("trust_root_version", 0)) < 1 or int(body.get("crl_version", 0)) < 1:
            raise ChronosStateError("CORRUPTED_TRUST_STATE_VERSION")
        return body

    def _write_atomic_locked(self, body: dict) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        env = {
            "schema": "ZKAEDI_CHRONOS_IV_ENVELOPE",
            "state_sha256": sha256_hex(canonical_bytes(body)),
            "state": body,
        }
        payload = json.dumps(env, separators=(",", ":"), sort_keys=True) + "\n"
        tmp_path = self.state_path.with_name(f".{self.state_path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
        try:
            with tmp_path.open("w", encoding="utf-8", newline="\n") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self.state_path)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    def apply_transition(
        self,
        *,
        trust_root_version: int,
        trust_root_digest: str,
        crl_version: int,
        crl_digest: str,
        crl_expires_at: str,
        now_utc: datetime | None = None,
        max_clock_backward_seconds: int = 30,
    ) -> dict:
        now = now_utc or datetime.now(timezone.utc)
        tr_ver = int(trust_root_version)
        cr_ver = int(crl_version)
        tr_dig = str(trust_root_digest)
        cr_dig = str(crl_digest)
        if parse_utc(crl_expires_at) <= now:
            raise ChronosStateError(f"EXPIRED_CRL_REJECTED: crl_expires_at={crl_expires_at} <= now={fmt_utc(now)}")

        with self._lock:
            cur = self._read_and_verify_locked()
            cur_tr_ver = int(cur["trust_root_version"])
            cur_cr_ver = int(cur["crl_version"])
            cur_time = parse_utc(cur["last_verified_utc"])
            if now + timedelta(seconds=max_clock_backward_seconds) < cur_time:
                raise ChronosStateError(f"CLOCK_ROLLBACK_REJECTED: now={fmt_utc(now)} < persisted={cur['last_verified_utc']}")

            if tr_ver < cur_tr_ver:
                raise ChronosStateError(f"TRUST_ROOT_ROLLBACK_REJECTED: {tr_ver} < {cur_tr_ver}")
            if tr_ver == cur_tr_ver and tr_dig != cur["trust_root_digest"]:
                raise ChronosStateError("EQUAL_TRUST_ROOT_VERSION_DIGEST_EQUIVOCATION_REJECTED")
            if cr_ver < cur_cr_ver:
                raise ChronosStateError(f"CRL_ROLLBACK_REJECTED: {cr_ver} < {cur_cr_ver}")
            if cr_ver == cur_cr_ver and cr_dig != cur["crl_digest"]:
                raise ChronosStateError("EQUAL_CRL_VERSION_DIGEST_EQUIVOCATION_REJECTED")

            nxt = {
                "schema": STATE_SCHEMA_V6,
                "trust_root_version": tr_ver,
                "trust_root_digest": tr_dig,
                "crl_version": cr_ver,
                "crl_digest": cr_dig,
                "crl_expires_at": str(crl_expires_at),
                "last_verified_utc": fmt_utc(max(now, cur_time)),
                "transition_count": int(cur["transition_count"]) + 1,
            }
            self._write_atomic_locked(nxt)
            return nxt

    def recover_from_backup(self, backup_state_path: Path, *, expected_min_tr_version: int = 1, expected_min_crl_version: int = 1) -> dict:
        """Explicit authenticated recovery path when primary state file is missing or corrupted."""
        bak = ChronosTrustStateStore(backup_state_path)
        rec = bak.load_verified(allow_missing=False)
        if rec is None:
            raise ChronosStateError("Backup unavailable")
        if int(rec["trust_root_version"]) < expected_min_tr_version or int(rec["crl_version"]) < expected_min_crl_version:
            raise ChronosStateError("Recovery backup older than caller's known minimum epoch (rollback via recovery blocked)")
        with self._lock:
            self._write_atomic_locked(rec)
            return rec


def run_chronos_qualification(out_path: Path, *, transitions: int = 10000, crash_trials: int = 1000) -> dict:
    t0 = time.perf_counter()
    work = Path(tempfile.mkdtemp(prefix="aether_v6_chronos_"))
    try:
        state_file = work / "chronos_state.json"
        backup_file = work / "chronos_backup.json"
        base_time = datetime(2026, 12, 5, 9, 0, 0, tzinfo=timezone.utc)
        exp_future = fmt_utc(base_time + timedelta(days=30))

        # 1. 10,000 stateful transitions across simulated restarts (fresh ChronosTrustStateStore instance checks)
        store = ChronosTrustStateStore(state_file)
        dig0 = sha256_hex(b"tr-1")
        crl0 = sha256_hex(b"crl-1")
        store.initialize(trust_root_version=1, trust_root_digest=dig0, crl_version=1, crl_digest=crl0, crl_expires_at=exp_future, now_utc=base_time)

        cur_tr, cur_tr_dig = 1, dig0
        cur_cr, cur_cr_dig = 1, crl0
        for step in range(1, transitions + 1):
            if step % 250 == 0:
                cur_tr += 1
                cur_tr_dig = sha256_hex(f"tr-{cur_tr}".encode())
            cur_cr += 1
            cur_cr_dig = sha256_hex(f"crl-{cur_cr}".encode())
            # Periodically instantiate a fresh store handle to model process restart
            if step % 1000 == 0:
                store = ChronosTrustStateStore(state_file)
            store.apply_transition(
                trust_root_version=cur_tr,
                trust_root_digest=cur_tr_dig,
                crl_version=cur_cr,
                crl_digest=cur_cr_dig,
                crl_expires_at=exp_future,
                now_utc=base_time + timedelta(seconds=step),
            )
        reopened = ChronosTrustStateStore(state_file).load_verified()
        if reopened is None or reopened["crl_version"] != cur_cr or reopened["trust_root_version"] != cur_tr:
            raise RuntimeError("CHRONOS stateful transition final state mismatch")

        # 2. Negative controls: rollback, equal-version equivocation, expired CRL, clock rollback, corrupted/missing state
        neg = {}
        try:
            store.apply_transition(trust_root_version=cur_tr - 1, trust_root_digest=dig0, crl_version=cur_cr + 1, crl_digest=cur_cr_dig, crl_expires_at=exp_future, now_utc=base_time + timedelta(seconds=transitions + 5))
            neg["tr_rollback_rejected"] = False
        except ChronosStateError:
            neg["tr_rollback_rejected"] = True

        try:
            store.apply_transition(trust_root_version=cur_tr, trust_root_digest=sha256_hex(b"equivocate"), crl_version=cur_cr + 1, crl_digest=sha256_hex(b"crl-new"), crl_expires_at=exp_future, now_utc=base_time + timedelta(seconds=transitions + 5))
            neg["equal_tr_equivocation_rejected"] = False
        except ChronosStateError:
            neg["equal_tr_equivocation_rejected"] = True

        try:
            store.apply_transition(trust_root_version=cur_tr, trust_root_digest=cur_tr_dig, crl_version=cur_cr - 1, crl_digest=crl0, crl_expires_at=exp_future, now_utc=base_time + timedelta(seconds=transitions + 5))
            neg["crl_rollback_rejected"] = False
        except ChronosStateError:
            neg["crl_rollback_rejected"] = True

        try:
            store.apply_transition(trust_root_version=cur_tr, trust_root_digest=cur_tr_dig, crl_version=cur_cr, crl_digest=sha256_hex(b"crl-equiv"), crl_expires_at=exp_future, now_utc=base_time + timedelta(seconds=transitions + 5))
            neg["equal_crl_equivocation_rejected"] = False
        except ChronosStateError:
            neg["equal_crl_equivocation_rejected"] = True

        try:
            store.apply_transition(trust_root_version=cur_tr, trust_root_digest=cur_tr_dig, crl_version=cur_cr + 1, crl_digest=sha256_hex(b"crl-exp"), crl_expires_at=fmt_utc(base_time), now_utc=base_time + timedelta(seconds=transitions + 5))
            neg["expired_crl_rejected"] = False
        except ChronosStateError:
            neg["expired_crl_rejected"] = True

        try:
            store.apply_transition(trust_root_version=cur_tr, trust_root_digest=cur_tr_dig, crl_version=cur_cr + 1, crl_digest=sha256_hex(b"crl-clk"), crl_expires_at=exp_future, now_utc=base_time - timedelta(hours=1))
            neg["clock_rollback_rejected"] = False
        except ChronosStateError:
            neg["clock_rollback_rejected"] = True

        shutil.copy2(state_file, backup_file)
        state_file.write_text("{corrupt_json", encoding="utf-8")
        try:
            ChronosTrustStateStore(state_file).load_verified()
            neg["corrupt_state_rejected"] = False
        except ChronosStateError:
            neg["corrupt_state_rejected"] = True

        state_file.unlink()
        try:
            ChronosTrustStateStore(state_file).load_verified()
            neg["missing_state_no_silent_reset"] = False
        except ChronosStateError:
            neg["missing_state_no_silent_reset"] = True

        # Recovery from authenticated backup succeeds and rejects stale backup
        ChronosTrustStateStore(state_file).recover_from_backup(backup_file, expected_min_tr_version=cur_tr, expected_min_crl_version=cur_cr)
        try:
            ChronosTrustStateStore(state_file).recover_from_backup(backup_file, expected_min_tr_version=cur_tr + 99)
            neg["stale_recovery_backup_rejected"] = False
        except ChronosStateError:
            neg["stale_recovery_backup_rejected"] = True

        for k, v in neg.items():
            if not v:
                raise RuntimeError(f"CHRONOS negative control failed: {k}")

        # 3. 1,000 crash/recovery & concurrency trials
        crash_store = ChronosTrustStateStore(work / "crash_state.json")
        crash_bak = work / "crash_backup.json"
        crash_store.initialize(trust_root_version=1, trust_root_digest=dig0, crl_version=1, crl_digest=crl0, crl_expires_at=exp_future, now_utc=base_time)
        shutil.copy2(work / "crash_state.json", crash_bak)
        crash_passed = 0
        c_cr = 1
        for i in range(crash_trials):
            mode = i % 4
            if mode == 0:
                # Truncated partial temp file left behind before clean transition
                orphan = (work / ".crash_state.json.tmp.99999")
                orphan.write_text('{"partial":', encoding="utf-8")
                c_cr += 1
                crash_store.apply_transition(trust_root_version=1, trust_root_digest=dig0, crl_version=c_cr, crl_digest=sha256_hex(f"cc-{c_cr}".encode()), crl_expires_at=exp_future, now_utc=base_time + timedelta(seconds=i + 1))
                shutil.copy2(work / "crash_state.json", crash_bak)
                orphan.unlink(missing_ok=True)
            elif mode == 1:
                # Bit corruption + fail-closed detection + recovery
                (work / "crash_state.json").write_bytes(b"\x00\xffcorrupt")
                rejected = False
                try:
                    crash_store.load_verified()
                except ChronosStateError:
                    rejected = True
                if not rejected:
                    raise RuntimeError("Crash trial corruption not rejected")
                crash_store.recover_from_backup(crash_bak, expected_min_tr_version=1, expected_min_crl_version=c_cr)
            elif mode == 2:
                # State file deletion + fail-closed detection + recovery
                (work / "crash_state.json").unlink()
                rejected = False
                try:
                    crash_store.load_verified()
                except ChronosStateError:
                    rejected = True
                if not rejected:
                    raise RuntimeError("Crash trial deletion not rejected")
                crash_store.recover_from_backup(crash_bak, expected_min_tr_version=1, expected_min_crl_version=c_cr)
            else:
                # Concurrent 4-thread race reading/advancing state safely without corruption
                def _worker(offset: int) -> None:
                    v = c_cr + offset
                    try:
                        crash_store.apply_transition(trust_root_version=1, trust_root_digest=dig0, crl_version=v, crl_digest=sha256_hex(f"race-{v}".encode()), crl_expires_at=exp_future, now_utc=base_time + timedelta(seconds=i + 1))
                    except ChronosStateError:
                        pass

                with ThreadPoolExecutor(max_workers=4) as ex:
                    list(ex.map(_worker, (1, 2, 3, 4)))
                st = crash_store.load_verified()
                if st is None or st["crl_version"] < c_cr:
                    raise RuntimeError("Concurrent thread corruption or rollback")
                c_cr = int(st["crl_version"])
                shutil.copy2(work / "crash_state.json", crash_bak)
            crash_passed += 1

        report = {
            "schema": "ZKAEDI_CHRONOS_IV_ROLLBACK_REPORT_V1",
            "version": "6.0.0",
            "generated_at_utc": fmt_utc(datetime.now(timezone.utc)),
            "stateful_transitions_verified": transitions,
            "final_trust_root_version": cur_tr,
            "final_crl_version": cur_cr,
            "negative_controls": neg,
            "crash_recovery_trials": crash_trials,
            "crash_recovery_passed": crash_passed,
            "elapsed_seconds": round(time.perf_counter() - t0, 3),
            "VERDICT": "PASS",
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        return report
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="CHRONOS IV Durable Anti-Rollback State Qualification")
    ap.add_argument("--output", type=Path, default=REL_V60 / "CHRONOS_ROLLBACK_REPORT.json")
    ap.add_argument("--transitions", type=int, default=10000)
    ap.add_argument("--crash-trials", type=int, default=1000)
    args = ap.parse_args()
    run_chronos_qualification(args.output, transitions=args.transitions, crash_trials=args.crash_trials)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
