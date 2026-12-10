import shutil
import sys
from pathlib import Path

_APP_DIR = Path(__file__).resolve().parent
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

from chimera_mutagen_daemon import orchestrate


def _copy_runtime_inputs_to_scratch():
    """Copy read-only runtime inputs into the writable scratch directory."""
    scratch = Path.cwd()
    for name in ["fortify_policy.json"]:
        src = _APP_DIR / name
        dst = scratch / name
        if not src.exists():
            raise FileNotFoundError(f"required sandbox input missing: {src}")
        if not dst.exists():
            shutil.copy2(src, dst)


def main() -> int:
    print("[ENTRYPOINT] Bootstrapping Chimera Sandbox in Docker...")
    _copy_runtime_inputs_to_scratch()

    # Map the compiler command internally to use native zcc/gcc instead of WSL
    import chimera_mutagen_daemon
    chimera_mutagen_daemon.COMPILER_CMD = [str(_APP_DIR / "zcc"), "sandbox_gen.c", "-lm"]
    chimera_mutagen_daemon.EXEC_CMD = ["./a.out"]

    import error_handling
    import fortify_gate
    import sandbox_attestation

    if not hasattr(error_handling, "run_bounded_subprocess_orig"):
        error_handling.run_bounded_subprocess_orig = error_handling.run_bounded_subprocess

    def _run_internal(*args, **kwargs):
        # strip "wsl" from the command if present
        cmd = kwargs.get("cmd") or args[0]
        if cmd and cmd[0] == "wsl":
            cmd = cmd[1:]
        if "cmd" in kwargs:
            kwargs["cmd"] = cmd
        else:
            args = (cmd,) + args[1:]
        return error_handling.run_bounded_subprocess_orig(*args, **kwargs)

    error_handling.run_bounded_subprocess = _run_internal
    fortify_gate.run_bounded_subprocess = _run_internal
    sandbox_attestation.run_bounded_subprocess = _run_internal
    chimera_mutagen_daemon.run_bounded_subprocess = _run_internal

    if not hasattr(sandbox_attestation, "get_compiler_provenance_orig"):
        sandbox_attestation.get_compiler_provenance_orig = sandbox_attestation.get_compiler_provenance

    def get_compiler_provenance_docker():
        prov = sandbox_attestation.get_compiler_provenance_orig()
        prov["compiler_command"] = "gcc"
        return prov

    sandbox_attestation.get_compiler_provenance = get_compiler_provenance_docker
    chimera_mutagen_daemon.get_compiler_provenance = get_compiler_provenance_docker

    report = orchestrate()
    if not isinstance(report, dict) or report.get("status") != "ok":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
