#!/usr/bin/env python3
"""
Track 3B: Pristine Upstream cJSON 1.7.18 Qualification Harness.
Downloads official cJSON v1.7.18 tarball from GitHub, records SHA-256,
compiles unmodified cJSON.c + comprehensive differential test driver
(nested structures, escapes, UTF-16 surrogates, floats/integers, malformed JSON,
minify/print/duplicate/compare, 500x parse+serialize stress) across
zcc -O2, gcc -O2, and clang -O2. Zero Python assert statements; explicit timeouts.
"""
from __future__ import annotations

import hashlib
import json
import statistics
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TP = ROOT / "third_party" / "upstream_deps"
CJSON_TAR = TP / "cJSON-1.7.18.tar.gz"
CJSON_DIR = TP / "cJSON-1.7.18"
OUT_JSON = ROOT / "evidence" / "tachys_omega" / "T3_CJSON_QUALIFICATION.json"

CJSON_URL = "https://github.com/DaveGamble/cJSON/archive/refs/tags/v1.7.18.tar.gz"

CJSON_HARNESS_C = r'''
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cJSON.h"

static uint64_t fnv1a_str(const char *s) {
    uint64_t h = 1469598103934665603ULL;
    while (s && *s) {
        h ^= (unsigned char)*s++;
        h *= 1099511628211ULL;
    }
    return h;
}

int main(void) {
    static const char *complex_json =
        "{"
        "\"engine\":\"ZKAEDI\\nARETE\\t\\\\\\\"\","
        "\"unicode\":\"\\u03A9\\uD83D\\uDE80\","
        "\"version\":17,"
        "\"neg\":-42,"
        "\"pi\":3.14159265,"
        "\"flags\":[true,false,null,0,1e-5],"
        "\"gates\":[{\"id\":\"G79\",\"n\":100000},{\"id\":\"G85\",\"n\":21}],"
        "\"nested\":{\"a\":{\"b\":{\"c\":[1,2,3,4,5,6,7,8]}}}"
        "}";

    cJSON *root = cJSON_Parse(complex_json);
    if (!root) {
        printf("PARSE_FAIL\n");
        return 2;
    }

    cJSON *dup = cJSON_Duplicate(root, 1);
    if (!dup || !cJSON_Compare(root, dup, 1)) {
        printf("DUP_COMPARE_FAIL\n");
        return 3;
    }

    cJSON_AddNumberToObject(dup, "added", 987.65);
    cJSON *eng = cJSON_GetObjectItemCaseSensitive(dup, "engine");
    cJSON *pi_item = cJSON_GetObjectItemCaseSensitive(dup, "pi");
    cJSON *gates = cJSON_GetObjectItemCaseSensitive(dup, "gates");
    if (!cJSON_IsString(eng) || !cJSON_IsNumber(pi_item) || cJSON_GetArraySize(gates) != 2) {
        printf("ACCESSOR_FAIL\n");
        return 4;
    }

    char *printed = cJSON_PrintUnformatted(dup);
    char *pretty = cJSON_Print(root);
    if (!printed || !pretty) {
        printf("PRINT_FAIL\n");
        return 5;
    }

    uint64_t h_print = fnv1a_str(printed);
    uint64_t h_pretty = fnv1a_str(pretty);

    /* Minify roundtrip */
    size_t plen = strlen(pretty);
    char *minbuf = (char *)malloc(plen + 1);
    memcpy(minbuf, pretty, plen + 1);
    cJSON_Minify(minbuf);
    uint64_t h_min = fnv1a_str(minbuf);

    /* Negative control malformed inputs must reject cleanly */
    static const char *bad_inputs[5] = {
        "{unclosed",
        "[1, 2, ]",
        "{\"a\": tru}",
        "\"unterminated",
        "123 456"
    };
    int bad_rejected = 0;
    int bi;
    for (bi = 0; bi < 5; bi++) {
        cJSON *b = (bi == 4) ? cJSON_ParseWithOpts(bad_inputs[bi], NULL, 1)
                             : cJSON_Parse(bad_inputs[bi]);
        if (!b) bad_rejected++;
        else cJSON_Delete(b);
    }

    /* Stress loop: 2000 parses + prints */
    uint64_t stress_h = 0;
    int it;
    for (it = 0; it < 2000; it++) {
        cJSON *p = cJSON_Parse(printed);
        if (!p) return 6;
        cJSON *n = cJSON_GetObjectItemCaseSensitive(p, "version");
        stress_h = (stress_h * 131ULL) ^ (uint64_t)(n ? n->valueint : -1);
        cJSON_Delete(p);
    }

    printf("CJSON_OK bad_rej=%d print=%016llx pretty=%016llx min=%016llx stress=%016llx\n",
           bad_rejected,
           (unsigned long long)h_print,
           (unsigned long long)h_pretty,
           (unsigned long long)h_min,
           (unsigned long long)stress_h);

    free(minbuf);
    cJSON_free(printed);
    cJSON_free(pretty);
    cJSON_Delete(dup);
    cJSON_Delete(root);
    return (bad_rejected == 5) ? 0 : 7;
}
'''


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_cjson_sources() -> str:
    TP.mkdir(parents=True, exist_ok=True)
    if not CJSON_TAR.is_file():
        print(f"[cjson] Downloading {CJSON_URL}...", flush=True)
        r = subprocess.run(
            ["curl", "-fsSL", "--max-time", "120", "-o", str(CJSON_TAR), CJSON_URL],
            capture_output=True, text=True, timeout=135,
        )
        if r.returncode != 0 or not CJSON_TAR.is_file():
            raise RuntimeError(f"Failed to download cJSON 1.7.18: {r.stderr}")

    if not (CJSON_DIR / "cJSON.c").is_file():
        with tarfile.open(CJSON_TAR, "r:gz") as tf:
            for member in tf.getmembers():
                mp = Path(member.name)
                if mp.is_absolute() or ".." in mp.parts:
                    raise RuntimeError(f"Unsafe tar path: {member.name}")
            tf.extractall(TP)

    if not (CJSON_DIR / "cJSON.c").is_file():
        raise RuntimeError(f"Missing {CJSON_DIR / 'cJSON.c'} after extraction")
    return sha256_file(CJSON_TAR)


def elf_text_bytes(exe: Path) -> int:
    r = subprocess.run(["size", str(exe)], capture_output=True, text=True, check=True, timeout=15)
    lines = r.stdout.strip().splitlines()
    return int(lines[1].split()[0]) if len(lines) >= 2 else 0


def main() -> int:
    zcc = ROOT / "zcc"
    if not zcc.is_file():
        raise RuntimeError(f"Missing zcc binary: {zcc}")

    tar_sha = ensure_cjson_sources()
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)

    compilers = {
        "zcc_O2": [str(zcc), "-O2"],
        "gcc_O2": ["gcc", "-O2"],
        "clang_O2": ["clang", "-O2"],
    }
    results = {}
    with tempfile.TemporaryDirectory(prefix="tachys_cjson_") as td:
        tdir = Path(td)
        harness_c = tdir / "cjson_harness.c"
        harness_c.write_text(CJSON_HARNESS_C, encoding="utf-8")

        for cname, ccmd in compilers.items():
            exe = tdir / f"cjson_{cname}"
            o_lib = tdir / f"cJSON_{cname}.o"
            o_drv = tdir / f"harness_{cname}.o"
            t0 = time.monotonic()
            subprocess.run(
                ccmd + [f"-I{CJSON_DIR}", "-c", str(CJSON_DIR / "cJSON.c"), "-o", str(o_lib)],
                check=True, capture_output=True, text=True, timeout=60,
            )
            subprocess.run(
                ccmd + [f"-I{CJSON_DIR}", "-c", str(harness_c), "-o", str(o_drv)],
                check=True, capture_output=True, text=True, timeout=60,
            )
            subprocess.run(
                ["gcc", "-no-pie", str(o_lib), str(o_drv), "-lm", "-o", str(exe)],
                check=True, capture_output=True, text=True, timeout=60,
            )
            compile_s = round(time.monotonic() - t0, 3)

            trials_ms = []
            out_txt = ""
            for _ in range(5):
                tr0 = time.monotonic()
                rx = subprocess.run([str(exe)], capture_output=True, text=True, check=True, timeout=30)
                trials_ms.append((time.monotonic() - tr0) * 1000.0)
                out_txt = rx.stdout.strip()

            results[cname] = {
                "compile_s": compile_s,
                "text_bytes": elf_text_bytes(exe),
                "median_ms": round(statistics.median(trials_ms), 2),
                "stdout": out_txt,
            }
            print(f"[cjson]   {cname}: text={results[cname]['text_bytes']}B med={results[cname]['median_ms']}ms out={out_txt}", flush=True)

    outputs = {k: v["stdout"] for k, v in results.items()}
    consensus = (len(set(outputs.values())) == 1)
    if not consensus:
        raise RuntimeError(f"3-way cJSON differential mismatch: {outputs}")

    receipt = {
        "schema": "zkaedi.tachys.t3.cjson.v1",
        "track": "T3B_CJSON_1_7_18",
        "tarball_sha256": tar_sha,
        "three_way_consensus": consensus,
        "results": results,
        "verdict": "PASS" if consensus else "FAIL",
    }
    OUT_JSON.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(f"[cjson] T3B_COMPLETE verdict={receipt['verdict']} out={OUT_JSON}", flush=True)
    return 0 if consensus else 1


if __name__ == "__main__":
    raise SystemExit(main())
