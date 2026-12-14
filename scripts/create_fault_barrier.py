#!/usr/bin/env python3
"""
Create synthetic EVM fault-injection bytecode containing explicit barrier opcodes
(`REVERT` = 0xFD, `INVALID` = 0xFE) for `make swarm-prove-fault-injection`.

This acts as the mandatory negative control verifying that `zcc --prove ... no-revert`
does NOT blindly return `HOLD` when revert/invalid barrier instructions are present.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "tests" / "evm" / "fault_injection_barrier.bin"

# PUSH1 0x00, PUSH1 0x00, REVERT, INVALID
FAULT_BARRIER_BYTECODE = bytes([0x60, 0x00, 0x60, 0x00, 0xFD, 0xFE])


def main() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_bytes(FAULT_BARRIER_BYTECODE)
    print(f"Wrote {len(FAULT_BARRIER_BYTECODE)} bytes to {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
