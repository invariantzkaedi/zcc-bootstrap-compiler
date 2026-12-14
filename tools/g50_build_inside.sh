#!/usr/bin/env bash
set -euo pipefail

export SOURCE_DATE_EPOCH=1700000000
export TZ=UTC
export LC_ALL=C
export LANG=C
export PATH=/usr/local/bin:/usr/bin:/bin

SRC_DIR="/work/zcc-src"
OUT_DIR="/work/g50_out"

cd "$SRC_DIR"
mkdir -p "$OUT_DIR"

rm -f zcc zcc-opt zcc-verify zcc2 zcc3 zcc2.s zcc3.s zcc.c

NPROC="$(nproc 2>/dev/null || echo 4)"
make -j"$NPROC" codegen-strict all STRICT_WARNINGS=1 LDFLAGS='-lm -Wl,-s -Wl,--build-id=none'
make zcc2 zcc3
cmp zcc2.s zcc3.s
cmp zcc2 zcc3

for f in zcc zcc-opt zcc-verify zcc2 zcc3 zcc2.s zcc3.s; do
  cp -f "$f" "$OUT_DIR/$f"
done

python3 - <<'PY'
import hashlib, json, platform, subprocess
from pathlib import Path

out_dir = Path("/work/g50_out")
artifacts = {}
for name in ["zcc", "zcc-opt", "zcc-verify", "zcc2", "zcc3", "zcc2.s", "zcc3.s"]:
    p = out_dir / name
    data = p.read_bytes()
    artifacts[name] = {
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }

def first_line(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return (r.stdout or r.stderr).splitlines()[0].strip() if (r.stdout or r.stderr) else ""
    except Exception as exc:
        return f"error: {exc}"

os_pretty = ""
os_rel = Path("/etc/os-release")
if os_rel.is_file():
    for line in os_rel.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("PRETTY_NAME="):
            os_pretty = line.split("=", 1)[1].strip().strip('"')

receipt = {
    "schema": "zkaedi.hegemonikon.g50.pinned_build.v1",
    "source_date_epoch": 1700000000,
    "machine": platform.machine(),
    "os_pretty": os_pretty,
    "gcc_version": first_line(["gcc", "--version"]),
    "ld_version": first_line(["ld", "--version"]),
    "as_version": first_line(["as", "--version"]),
    "ldd_version": first_line(["ldd", "--version"]),
    "stage2_3_asm_identical": artifacts["zcc2.s"]["sha256"] == artifacts["zcc3.s"]["sha256"],
    "stage2_3_bin_identical": artifacts["zcc2"]["sha256"] == artifacts["zcc3"]["sha256"],
    "artifacts": artifacts,
}
(out_dir / "g50_pinned_receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
print("G50_INSIDE_OK zcc2==zcc3:", receipt["stage2_3_bin_identical"], "zcc2=", artifacts["zcc2"]["sha256"])
PY
