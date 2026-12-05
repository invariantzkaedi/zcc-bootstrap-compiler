# Migration Guide: v6.2.0 (AKEPHALOS OMEGA) -> v6.3.0 (ANEXELEGKTOS OMEGA)

1. Verify bundles with `releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_INDEPENDENT_VERIFIER.py` and external `QUALIFICATION_ROOT_ANCHOR.json`.
2. Worker invocations via `sdk/zcar_sdk.py` and `sdk/zcar_sdk.mjs` automatically use `--worker-stdin` / `--wasmtime-worker` with `request_sha256` binding and Win32 pre-resume Job Object / POSIX `setsid`/`killpg` containment.
3. All v3.0–v6.2.0 releases and branches remain untouched and preserved on disk.
