#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -lt 1 ]; then
  echo "Usage: check_hw_cap.sh <avx2|avx512f|gpu> [..]" >&2
  exit 2
fi

for cap in "$@"; do
  case "$cap" in
    avx2)
      if ! grep -qsw 'avx2' /proc/cpuinfo 2>/dev/null; then
        echo "UNSUPPORTED: host CPU does not advertise AVX2" >&2
        exit 3
      fi
      ;;
    avx512f)
      if ! grep -qsw 'avx512f' /proc/cpuinfo 2>/dev/null; then
        echo "UNSUPPORTED: host CPU does not advertise AVX-512F" >&2
        exit 3
      fi
      ;;
    gpu)
      if ! command -v nvidia-smi >/dev/null 2>&1 || ! nvidia-smi -L >/dev/null 2>&1; then
        echo "UNSUPPORTED: NVIDIA GPU / nvidia-smi unavailable" >&2
        exit 3
      fi
      ;;
    *)
      echo "UNSUPPORTED: unknown capability '$cap'" >&2
      exit 2
      ;;
  esac
done
echo "HW_CAP_OK: $*"
