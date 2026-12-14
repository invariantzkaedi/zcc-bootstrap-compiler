#!/usr/bin/env bash
set -euo pipefail

export SOURCE_DATE_EPOCH=1700000000
export TZ=UTC
export LC_ALL=C
export LANG=C
export PATH=/usr/local/bin:/usr/bin:/bin

SRC_DIR="/work/zcc-src"
OUT_DIR="/work/g73_out"

cd "$SRC_DIR"
mkdir -p "$OUT_DIR"

rm -f zcc zcc-opt zcc-verify zcc2 zcc3 zcc2.s zcc3.s zcc2.o zcc3.o \
      zcc2_o0 zcc3_o0 zcc2_o0.s zcc3_o0.s zcc2_o0.o zcc3_o0.o \
      zcc2_o2 zcc3_o2 zcc2_o2.s zcc3_o2.s zcc2_o2.o zcc3_o2.o zcc.c

NPROC="$(nproc 2>/dev/null || echo 4)"
make -j"$NPROC" codegen-strict all STRICT_WARNINGS=1 LDFLAGS='-lm -Wl,-s -Wl,--build-id=none'

# Default (-O1) Stage 2 / Stage 3 fixed point
make zcc2 zcc3
./zcc2 -emit-obj zcc2.s -o zcc2.o
./zcc3 -emit-obj zcc3.s -o zcc3.o
cmp zcc2.s zcc3.s
cmp zcc2.o zcc3.o
cmp zcc2 zcc3

# -O0 Stage 2 / Stage 3 fixed point
./zcc -O0 -S zcc.c -o zcc2_o0.s
./zcc -O0 zcc.c -o zcc2_o0
strip --strip-all zcc2_o0
./zcc2_o0 -O0 -S zcc.c -o zcc3_o0.s
./zcc2_o0 -O0 zcc.c -o zcc3_o0
strip --strip-all zcc3_o0
./zcc2_o0 -emit-obj zcc2_o0.s -o zcc2_o0.o
./zcc3_o0 -emit-obj zcc3_o0.s -o zcc3_o0.o
cmp zcc2_o0.s zcc3_o0.s
cmp zcc2_o0.o zcc3_o0.o
cmp zcc2_o0 zcc3_o0

# -O2 Stage 2 / Stage 3 fixed point
./zcc -O2 -S zcc.c -o zcc2_o2.s
./zcc -O2 zcc.c -o zcc2_o2
strip --strip-all zcc2_o2
./zcc2_o2 -O2 -S zcc.c -o zcc3_o2.s
./zcc2_o2 -O2 zcc.c -o zcc3_o2
strip --strip-all zcc3_o2
./zcc2_o2 -emit-obj zcc2_o2.s -o zcc2_o2.o
./zcc3_o2 -emit-obj zcc3_o2.s -o zcc3_o2.o
cmp zcc2_o2.s zcc3_o2.s
cmp zcc2_o2.o zcc3_o2.o
cmp zcc2_o2 zcc3_o2

ARTIFACTS=(
  zcc zcc-opt zcc-verify
  zcc2 zcc3 zcc2.s zcc3.s zcc2.o zcc3.o
  zcc2_o0 zcc3_o0 zcc2_o0.s zcc3_o0.s zcc2_o0.o zcc3_o0.o
  zcc2_o2 zcc3_o2 zcc2_o2.s zcc3_o2.s zcc2_o2.o zcc3_o2.o
)

for f in "${ARTIFACTS[@]}"; do
  cp -f "$f" "$OUT_DIR/$f"
done

python3 -O -B - <<'PY'
import hashlib, json, platform, subprocess
from pathlib import Path

out_dir = Path("/work/g73_out")
names = [
    "zcc", "zcc-opt", "zcc-verify",
    "zcc2", "zcc3", "zcc2.s", "zcc3.s", "zcc2.o", "zcc3.o",
    "zcc2_o0", "zcc3_o0", "zcc2_o0.s", "zcc3_o0.s", "zcc2_o0.o", "zcc3_o0.o",
    "zcc2_o2", "zcc3_o2", "zcc2_o2.s", "zcc3_o2.s", "zcc2_o2.o", "zcc3_o2.o",
]
artifacts = {}
for name in names:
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
    "schema": "zkaedi.beltistos.g73.pinned_build.v1",
    "source_date_epoch": 1700000000,
    "machine": platform.machine(),
    "os_pretty": os_pretty,
    "gcc_version": first_line(["gcc", "--version"]),
    "ld_version": first_line(["ld", "--version"]),
    "as_version": first_line(["as", "--version"]),
    "ldd_version": first_line(["ldd", "--version"]),
    "fixed_points": {
        "default_O1": {
            "asm": artifacts["zcc2.s"]["sha256"] == artifacts["zcc3.s"]["sha256"],
            "obj": artifacts["zcc2.o"]["sha256"] == artifacts["zcc3.o"]["sha256"],
            "bin": artifacts["zcc2"]["sha256"] == artifacts["zcc3"]["sha256"],
        },
        "O0": {
            "asm": artifacts["zcc2_o0.s"]["sha256"] == artifacts["zcc3_o0.s"]["sha256"],
            "obj": artifacts["zcc2_o0.o"]["sha256"] == artifacts["zcc3_o0.o"]["sha256"],
            "bin": artifacts["zcc2_o0"]["sha256"] == artifacts["zcc3_o0"]["sha256"],
        },
        "O2": {
            "asm": artifacts["zcc2_o2.s"]["sha256"] == artifacts["zcc3_o2.s"]["sha256"],
            "obj": artifacts["zcc2_o2.o"]["sha256"] == artifacts["zcc3_o2.o"]["sha256"],
            "bin": artifacts["zcc2_o2"]["sha256"] == artifacts["zcc3_o2"]["sha256"],
        },
    },
    "artifacts": artifacts,
}
(out_dir / "g73_pinned_receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
print(
    "G73_INSIDE_OK",
    "O1:", receipt["fixed_points"]["default_O1"]["bin"],
    "O0:", receipt["fixed_points"]["O0"]["bin"],
    "O2:", receipt["fixed_points"]["O2"]["bin"],
    "zcc2=", artifacts["zcc2"]["sha256"],
    "zcc2_o2=", artifacts["zcc2_o2"]["sha256"],
)
PY
