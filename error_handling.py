from __future__ import annotations

import enum
import logging
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path
import omnicatch

logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')
logger = logging.getLogger("bonus_error_handler")

_OMNI_HDR_RE = re.compile(
    r"\A# OMNICATCH run_verified\r?\n# CMD: [^\n]*\r?\n# T0: [^\n]*\r?\n\r?\n"
)
_OMNI_FTR_RE = re.compile(
    r"\r?\n# EXIT:-?\d+\s+DURATION:[0-9.]+s\s+TIMED_OUT:(?:True|False)\r?\n?\Z"
)


def _strip_omnicatch_envelope(raw_log: str) -> str:
    """Separate omnicatch run_verified header/footer metadata from child output."""
    text = raw_log
    if text.startswith("# OMNICATCH run_verified"):
        text = _OMNI_HDR_RE.sub("", text, count=1)
        text = _OMNI_FTR_RE.sub("", text, count=1)
    return text

class ErrorTier(enum.Enum):
    WARNING = 1
    COMPILER_REJECT = 2
    RUNTIME_FAULT = 3
    CRITICAL_BREACH = 4

import threading


def run_bounded_subprocess(cmd: list[str], timeout_sec: int = 5, max_stdout_bytes: int = 65536, max_stderr_bytes: int = 65536) -> tuple[int, str, str]:
    """
    Delegates to omnicatch.run_verified to execute the subprocess under evidence-discipline.
    """
    with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as log_f:
        log_path = log_f.name

    try:
        res = omnicatch.run_verified(cmd, timeout=timeout_sec, log=log_path)

        # Read the captured log and enforce raw + payload containment checks
        raw_log = Path(log_path).read_text(encoding="utf-8", errors="replace")
        size = Path(log_path).stat().st_size
        envelope_budget = 4096
        if size > (max_stdout_bytes + max_stderr_bytes + envelope_budget):
            logger.error(f"PROCESS OUTPUT LIMIT EXCEEDED: size={size}")
            return -3, "", "output_limit_exceeded"

        if res.timed_out:
            logger.error(f"PROCESS TIMEOUT EXCEEDED: {cmd}")
            return -1, "", "TIMEOUT_EXCEEDED"

        output = _strip_omnicatch_envelope(raw_log)
        if len(output.encode("utf-8", errors="replace")) > (max_stdout_bytes + max_stderr_bytes):
            logger.error("PROCESS PAYLOAD LIMIT EXCEEDED")
            return -3, "", "output_limit_exceeded"

        return res.exit_code, output, ("" if res.exit_code == 0 else output)

    except Exception as e:
        logger.error(f"SUBPROCESS FAULT: {e!s}")
        return -2, "", str(e)
    finally:
        try:
            os.unlink(log_path)
        except OSError:
            pass


@omnicatch.finite(check_args=False)
def validate_energy_output(stdout: str) -> float | None:
    """
    Treats mathematical results as hostile. Ensures the returned energy is finite and bounded.
    """
    try:
        lines = stdout.split("\n")
        energy_val = None
        for line in lines:
            if "ENERGY=" in line:
                val_str = line.split("ENERGY=")[1].strip()
                if val_str.lower() == "nan":
                    logger.error("NON-FINITE ENERGY DETECTED (NaN string). FAILING CLOSED.")
                    return None
                energy_val = float(val_str)
                break
            elif "ENERGY:" in line:
                val_str = line.split("ENERGY:")[1].strip()
                if val_str.lower() == "nan":
                    logger.error("NON-FINITE ENERGY DETECTED (NaN string). FAILING CLOSED.")
                    return None
                energy_val = float(val_str)
                break
                
        if energy_val is None:
            logger.error("NO ENERGY METRIC RETURNED. FAILING CLOSED.")
            return None
            
        if math.isnan(energy_val) or math.isinf(energy_val):
            logger.error("NON-FINITE ENERGY DETECTED. FAILING CLOSED.")
            return None
            
        return energy_val
    except ValueError:
        logger.error("MALFORMED ENERGY OUTPUT. FAILING CLOSED.")
        return None
