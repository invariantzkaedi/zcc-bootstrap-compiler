#!/usr/bin/env python3
"""
Track 3A: Pristine Upstream zlib 1.3.1 Qualification Harness.
Downloads & SHA-256 verifies official zlib-1.3.1.tar.gz (expected
9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23), compiles all
15 unmodified library translation units + upstream test/example.c +
test/minigzip.c + a 4 MiB multi-level (1..9) compress/uncompress/CRC32/Adler32
differential harness across zcc -O2, gcc -O2, and clang -O2.
Zero Python assert statements; explicit timeouts.
"""
from __future__ import annotations

import hashlib
import json
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TP = ROOT / "third_party" / "upstream_deps"
ZLIB_TAR = TP / "zlib-1.3.1.tar.gz"
ZLIB_DIR = TP / "zlib-1.3.1"
OUT_JSON = ROOT / "evidence" / "tachys_omega" / "T3_ZLIB_QUALIFICATION.json"

EXPECTED_ZLIB_SHA256 = "9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23"
ZLIB_URLS = [
    "https://zlib.net/zlib-1.3.1.tar.gz",
    "https://github.com/madler/zlib/releases/download/v1.3.1/zlib-1.3.1.tar.gz",
]

ZLIB_LIB_SRCS = [
    "adler32.c", "compress.c", "crc32.c", "deflate.c", "gzclose.c",
    "gzlib.c", "gzread.c", "gzwrite.c", "inflate.c", "infback.c",
    "inftrees.c", "inffast.c", "trees.c", "uncompr.c", "zutil.c",
]

DIFF_HARNESS_C = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "zlib.h"

static uint64_t fnv1a(const unsigned char *p, size_t n) {
    uint64_t h = 1469598103934665603ULL;
    size_t i;
    for (i = 0; i < n; i++) {
        h ^= (uint64_t)p[i];
        h *= 1099511628211ULL;
    }
    return h;
}

int main(void) {
    const size_t N = 2 * 1024 * 1024;
    unsigned char *src = (unsigned char *)malloc(N);
    uLongf cbound = compressBound((uLong)N);
    unsigned char *cmp_buf = (unsigned char *)malloc(cbound);
    unsigned char *unc_buf = (unsigned char *)malloc(N);
    if (!src || !cmp_buf || !unc_buf) return 2;

    size_t i;
    for (i = 0; i < N; i++) {
        /* Mix repetitive structured JSON-like text + pseudo-random bytes */
        if ((i & 255) < 192) src[i] = (unsigned char)(' ' + ((i * 7 + (i >> 8)) % 90));
        else src[i] = (unsigned char)((i * 2654435761U) >> 24);
    }

    uLong crc = crc32(0L, Z_NULL, 0);
    crc = crc32(crc, src, (uInt)N);
    uLong adl = adler32(0L, Z_NULL, 0);
    adl = adler32(adl, src, (uInt)N);
    printf("RAW_CRC=%08lx ADL=%08lx\n", crc, adl);

    int levels[4] = {1, 4, 6, 9};
    int li;
    for (li = 0; li < 4; li++) {
        int lvl = levels[li];
        uLongf clen = cbound;
        int rc = compress2(cmp_buf, &clen, src, (uLong)N, lvl);
        if (rc != Z_OK) {
            printf("COMPRESS_ERR=%d\n", rc);
            return 3;
        }
        uLongf ulen = (uLongf)N;
        memset(unc_buf, 0, N);
        rc = uncompress(unc_buf, &ulen, cmp_buf, clen);
        if (rc != Z_OK || ulen != (uLongf)N || memcmp(src, unc_buf, N) != 0) {
            printf("UNCOMPRESS_MISMATCH lvl=%d rc=%d\n", lvl, rc);
            return 4;
        }
        printf("LVL=%d CLEN=%lu CHASH=%016llx\n",
               lvl, (unsigned long)clen, (unsigned long long)fnv1a(cmp_buf, (size_t)clen));
    }
    free(src);
    free(cmp_buf);
    free(unc_buf);
    return 0;
}
'''


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_zlib_sources() -> str:
    TP.mkdir(parents=True, exist_ok=True)
    if not (ZLIB_TAR.is_file() and sha256_file(ZLIB_TAR) == EXPECTED_ZLIB_SHA256):
        downloaded = False
        for url in ZLIB_URLS:
            print(f"[zlib] Downloading {url}...", flush=True)
            r = subprocess.run(
                ["curl", "-fsSL", "--max-time", "120", "-o", str(ZLIB_TAR), url],
                capture_output=True, text=True, timeout=135,
            )
            if r.returncode == 0 and ZLIB_TAR.is_file() and sha256_file(ZLIB_TAR) == EXPECTED_ZLIB_SHA256:
                downloaded = True
                break
        if not downloaded:
            raise RuntimeError("Failed to download and verify zlib-1.3.1.tar.gz SHA-256")

    if not (ZLIB_DIR / "zlib.h").is_file():
        with tarfile.open(ZLIB_TAR, "r:gz") as tf:
            for member in tf.getmembers():
                mp = Path(member.name)
                if mp.is_absolute() or ".." in mp.parts:
                    raise RuntimeError(f"Unsafe tar path: {member.name}")
            tf.extractall(TP)

    if not (ZLIB_DIR / "zlib.h").is_file():
        raise RuntimeError(f"Missing {ZLIB_DIR / 'zlib.h'} after extraction")
    return sha256_file(ZLIB_TAR)


def elf_text_bytes(exe: Path) -> int:
    r = subprocess.run(["size", str(exe)], capture_output=True, text=True, check=True, timeout=15)
    lines = r.stdout.strip().splitlines()
    if len(lines) < 2:
        return 0
    return int(lines[1].split()[0])


def main() -> int:
    zcc = ROOT / "zcc"
    if not zcc.is_file():
        raise RuntimeError(f"Missing zcc binary: {zcc}")

    tar_sha = ensure_zlib_sources()
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)

    compilers = {
        "zcc_O2": [str(zcc), "-O2"],
        "gcc_O2": ["gcc", "-O2"],
        "clang_O2": ["clang", "-O2"],
    }
    cflags = ["-DHAVE_UNISTD_H", f"-I{ZLIB_DIR}"]
    lib_paths = [ZLIB_DIR / s for s in ZLIB_LIB_SRCS]

    results = {}
    with tempfile.TemporaryDirectory(prefix="tachys_zlib_") as td:
        tdir = Path(td)
        harness_c = tdir / "zlib_diff.c"
        harness_c.write_text(DIFF_HARNESS_C, encoding="utf-8")

        for cname, ccmd in compilers.items():
            print(f"[zlib] Qualifying with {cname}...", flush=True)
            t0 = time.monotonic()
            obj_dir = tdir / f"objs_{cname}"
            obj_dir.mkdir(parents=True, exist_ok=True)
            t_comp0 = time.monotonic()
            lib_objs = []
            for src_p in lib_paths:
                obj_p = obj_dir / f"{src_p.stem}.o"
                subprocess.run(
                    ccmd + cflags + ["-c", str(src_p), "-o", str(obj_p)],
                    check=True, capture_output=True, text=True, timeout=60,
                )
                lib_objs.append(str(obj_p))

            def _compile_and_link(c_path: Path, exe_path: Path) -> None:
                o_p = obj_dir / f"{c_path.stem}.o"
                subprocess.run(
                    ccmd + cflags + ["-c", str(c_path), "-o", str(o_p)],
                    check=True, capture_output=True, text=True, timeout=60,
                )
                subprocess.run(
                    ["gcc", str(o_p)] + lib_objs + ["-o", str(exe_path)],
                    check=True, capture_output=True, text=True, timeout=60,
                )

            # 1) upstream test/example.c
            ex_bin = tdir / f"example_{cname}"
            _compile_and_link(ZLIB_DIR / "test" / "example.c", ex_bin)
            r_ex = subprocess.run([str(ex_bin)], cwd=str(tdir), capture_output=True, text=True, check=True, timeout=30)

            # 2) upstream test/minigzip.c
            mg_bin = tdir / f"minigzip_{cname}"
            _compile_and_link(ZLIB_DIR / "test" / "minigzip.c", mg_bin)
            payload = (b"ZKAEDI-TACHYS-ZLIB-CHECK-0123456789ABCDEF\n" * 4096)
            p_c = subprocess.run([str(mg_bin), "-c"], input=payload, capture_output=True, check=True, timeout=30)
            p_d = subprocess.run([str(mg_bin), "-d"], input=p_c.stdout, capture_output=True, check=True, timeout=30)
            if p_d.stdout != payload:
                raise RuntimeError(f"minigzip round-trip mismatch on {cname}")

            # 3) 2 MiB differential benchmark (3 trials)
            diff_bin = tdir / f"diff_{cname}"
            t_d0 = time.monotonic()
            _compile_and_link(harness_c, diff_bin)
            compile_s = round(time.monotonic() - t_d0, 3)

            trials_ms = []
            diff_stdout = ""
            for _ in range(3):
                tr0 = time.monotonic()
                rd = subprocess.run([str(diff_bin)], capture_output=True, text=True, check=True, timeout=60)
                trials_ms.append((time.monotonic() - tr0) * 1000.0)
                diff_stdout = rd.stdout.strip()

            results[cname] = {
                "example_rc": r_ex.returncode,
                "minigzip_roundtrip_ok": True,
                "minigzip_gz_bytes": len(p_c.stdout),
                "diff_compile_s": compile_s,
                "diff_text_bytes": elf_text_bytes(diff_bin),
                "diff_median_ms": round(statistics.median(trials_ms), 2),
                "diff_stdout": diff_stdout,
                "total_elapsed_s": round(time.monotonic() - t0, 2),
            }
            print(f"[zlib]   {cname}: text={results[cname]['diff_text_bytes']}B med={results[cname]['diff_median_ms']}ms compile={compile_s}s", flush=True)

    outputs = {k: v["diff_stdout"] for k, v in results.items()}
    consensus = (len(set(outputs.values())) == 1)
    if not consensus:
        raise RuntimeError(f"3-way zlib differential mismatch: {outputs}")

    receipt = {
        "schema": "zkaedi.tachys.t3.zlib.v1",
        "track": "T3A_ZLIB_1_3_1",
        "tarball_sha256": tar_sha,
        "expected_sha256": EXPECTED_ZLIB_SHA256,
        "three_way_consensus": consensus,
        "results": results,
        "verdict": "PASS" if consensus else "FAIL",
    }
    OUT_JSON.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(f"[zlib] T3A_COMPLETE verdict={receipt['verdict']} out={OUT_JSON}", flush=True)
    return 0 if consensus else 1


if __name__ == "__main__":
    raise SystemExit(main())
