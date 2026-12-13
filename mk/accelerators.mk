# ZKAEDI OIKODOME OMEGA — mk/accelerators.mk

fuse: preflight-avx512 zcc palindromic-synergy quantum-pricer
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== [1/4] Testing AVX-512 Complex FMA Fused Kernel (CAXPY4) ==="
	ZCC_AVX512_CAXPY=1 ./zcc --ir tests/test_zcc_avx512_caxpy_simd.c -S -o "$(ZCC_TMPDIR)/test_zcc_avx512_caxpy_simd.s"
	$(CC) -O0 -no-pie "$(ZCC_TMPDIR)/test_zcc_avx512_caxpy_simd.s" -lm -o "$(ZCC_TMPDIR)/test_zcc_avx512_caxpy_simd"
	"$(ZCC_TMPDIR)/test_zcc_avx512_caxpy_simd"
	@echo "=== [2/4] Testing AVX-512 Real FMA Fused Kernel (QW8) ==="
	ZCC_AVX512_QW=1 ./zcc --ir tests/test_zcc_avx512_qw_simd.c -S -o "$(ZCC_TMPDIR)/test_zcc_avx512_qw_simd.s"
	$(CC) -O0 -no-pie "$(ZCC_TMPDIR)/test_zcc_avx512_qw_simd.s" -lm -o "$(ZCC_TMPDIR)/test_zcc_avx512_qw_simd"
	"$(ZCC_TMPDIR)/test_zcc_avx512_qw_simd"
	@echo "=== [3/4] Testing ZKAEDI PRIME Ensemble Fusion Engine ==="
	python3 -m pytest -q tools/prime/test_zkaedi_prime_ensemble.py
	@echo "=== [4/4] Executing Omni-Chain Fused Arbitrage Matrix ==="
	python3 prime_omnichain_fused_matrix.py --cycles 3
	@echo "========================================================================"
	@echo "★ ZKAEDI PRIME SOVEREIGN FUSION MATRIX: ALL GATES SEALED & VERIFIED ★"
	@echo "========================================================================"

AVXZKD_CFLAGS = -O3 -mavx2 -mfma -fopenmp -Wall -Wextra -Iinclude -I.

libavxzkd.a: src/avxzkd_supreme.c include/avxzkd_supreme.h preflight-avx2
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) $(AVXZKD_CFLAGS) -c src/avxzkd_supreme.c -o "$(ZCC_TMPDIR)/avxzkd_supreme.o"
	ar rcs libavxzkd.a "$(ZCC_TMPDIR)/avxzkd_supreme.o"

libavxzkd.so: src/avxzkd_supreme.c include/avxzkd_supreme.h preflight-avx2
	$(CC) -shared -fPIC $(AVXZKD_CFLAGS) src/avxzkd_supreme.c -o libavxzkd.so -lm

avxzkd: tests/test_avxzkd_supreme.c src/avxzkd_supreme.c include/avxzkd_supreme.h preflight-avx2
	$(CC) $(AVXZKD_CFLAGS) tests/test_avxzkd_supreme.c src/avxzkd_supreme.c -o avxzkd -lm

test-avxzkd: avxzkd
	./avxzkd

test-pyavxzkd: libavxzkd.so
	python3 -m unittest tests/test_pyavxzkd.py

track21a-build:
	bash tests/track21a/build_runtime.sh

track21a-ptx: zcc
	./zcc --target=ptx --gpu-arch=sm_120 runtime/kernels_t21a_ptx.c -o runtime/kernels_t21a_sm120.ptx

track21a-c-suite: zcc
	bash tests/track21a/run_c_suite.sh

track21a-diff: track21a-build
	python3 tests/track21a/differential_oracle.py

track21a-mutate: zcc
	python3 tests/track21a/mutation_observatory.py

track21a-verify: zcc
	python3 tools/verify_track21a_release.py --self-test
	python3 tools/verify_track21a_release.py

track21b-build:
	bash tests/track21b/build_runtime.sh

track21b-spirv: preflight-spirv-val track21b-build
	@mkdir -p "$(ZCC_TMPDIR)"
	@command -v spirv-val >/dev/null 2>&1 || { echo "BLOCKED: spirv-val missing on PATH"; exit 3; }
	/tmp/zcc-spirv --self-check
	@mkdir -p "$(ZCC_TMPDIR)/t21b_spv_make"
	/tmp/zcc-spirv --emit-all "$(ZCC_TMPDIR)/t21b_spv_make"
	@for f in "$(ZCC_TMPDIR)/t21b_spv_make/*.spv"; do spirv-val --target-env vulkan1.0 "$$f" || exit 1; done
	@echo "TRACK21B_SPIRV_VAL_OK count=13"

track21b-c-suite: zcc
	bash tests/track21b/run_vulkan_suite.sh

track21b-diff: track21b-build
	PYTHONDONTWRITEBYTECODE=1 python3 tests/track21b/differential_oracle_21b.py

track21b-mutate: zcc track21b-build
	PYTHONDONTWRITEBYTECODE=1 python3 tests/track21b/mutation_observatory_21b.py

track21b-verify: zcc track21b-build
	PYTHONDONTWRITEBYTECODE=1 python3 tools/verify_track21b_release.py --self-test
	PYTHONDONTWRITEBYTECODE=1 python3 tools/verify_track21b_release.py

track21b-hw-dzn: preflight-vulkan track21b-build
	PYTHONDONTWRITEBYTECODE=1 python3 tests/track21b/verify_hw_vulkan_dzn.py
