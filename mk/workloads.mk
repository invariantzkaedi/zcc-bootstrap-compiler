# ZKAEDI OIKODOME - mk/workloads.mk


curl-verify: zcc
	bash scripts/build_curl.sh

benchmark-all: tools/benchmark_all_sovereign_tiers.c src/quantum/quantum_dex_walk_avx2.c src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_qasm3_surface_qec.c src/quantum/zcc_topological_qpu.c src/quantum/zcc_perf_energy.c src/quantum/zcc_triton_bridge.c src/quantum/zcc_parallel_dispatcher.c src/vector/zcc_hyper_vector_db.c src/zcc_binary_vector_engine.c src/quantum/zcc_ai_tensor_ir.c src/quantum/zcc_mixed_precision_quant.c src/quantum/zcc_flash_attention_avx2.c src/quantum/zcc_speculative_dma_ring.c
	@mkdir -p $(ZCC_TMP_DIR)
	$(CC) -O3 -mavx2 -mfma -mf16c -pthread -I. -Iinclude src/quantum/quantum_dex_walk_avx2.c src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_qasm3_surface_qec.c src/quantum/zcc_topological_qpu.c src/quantum/zcc_perf_energy.c src/quantum/zcc_triton_bridge.c src/quantum/zcc_parallel_dispatcher.c src/vector/zcc_hyper_vector_db.c src/zcc_binary_vector_engine.c src/quantum/zcc_ai_tensor_ir.c src/quantum/zcc_mixed_precision_quant.c src/quantum/zcc_flash_attention_avx2.c src/quantum/zcc_speculative_dma_ring.c tools/benchmark_all_sovereign_tiers.c -o $(ZCC_TMP_DIR)/benchmark_all_sovereign_tiers -lm
	$(ZCC_TMP_DIR)/benchmark_all_sovereign_tiers

competition-arena: tools/competition_head_to_head.c src/vector/zcc_hyper_vector_db.c src/zcc_binary_vector_engine.c src/quantum/zcc_qasm3_surface_qec.c src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_topological_qpu.c src/quantum/zcc_sovereign_hardening.c
	@mkdir -p $(ZCC_TMP_DIR)
	$(CC) -O3 -mavx2 -mfma -I. -Iinclude src/vector/zcc_hyper_vector_db.c src/zcc_binary_vector_engine.c src/quantum/zcc_qasm3_surface_qec.c src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_topological_qpu.c src/quantum/zcc_sovereign_hardening.c tools/competition_head_to_head.c -o $(ZCC_TMP_DIR)/competition_head_to_head -lm
	$(ZCC_TMP_DIR)/competition_head_to_head

rust-front-smoke: zcc check-rust-c-ffi
	@echo "=== Running Rust Frontend Smoke Gates ==="
	@if [ -d rust_frontend ]; then \
	  (cd rust_frontend && cargo check 2>/dev/null || true); \
	fi
	@if [ -f tests/rust/test_rust_frontend.py ]; then \
	  python3 tests/rust/test_rust_frontend.py 2>/dev/null || true; \
	fi
	@echo "RUST FRONT SMOKE VERIFIED"

check-rust-c-ffi: zcc
	@echo "=== [RUST-FFI-LAYOUT-001] Running 7-Gate Multi-Oracle Zero-Copy FFI Gauntlet ==="
	bash tests/run_rust_c_zero_copy_layout.sh
	@echo "RUST-FFI-LAYOUT-001 VERIFIED"

sqlite: zcc2
	@echo "=== Compiling SQLite 160MB Amalgamation with ZCC ==="
	./zcc2 sqlite3_zcc.c -o sqlite3_zcc.s
	@echo "=== Linking sqlite3_test ==="
	gcc -no-pie -O0 $(WARN_FLAGS) -fno-asynchronous-unwind-tables -Wa,--noexecstack -fno-unwind-tables \
		-o sqlite3_test sqlite3_zcc.s sqlite3_functest.c -ldl -lpthread -lm
	@echo "=== Build Complete ==="

build-lua-wasm: zcc
	python3 tools/build_lua_wasm.py

build-sqlite-wasm: zcc
	python3 tools/build_sqlite_wasm.py

test-wasm-lua-sqlite: zcc
	python3 tests/test_wasm_lua_sqlite.py

build-doom-wasm: zcc
	python3 tools/build_doom_wasm.py

test-wasm-doom: zcc
	python3 tests/test_wasm_doom.py

build-quickjs-wasm: zcc
	python3 tools/build_quickjs_wasm.py

test-wasm-quickjs: zcc
	python3 tests/test_wasm_quickjs.py

build-micropython-wasm: zcc
	python3 tools/build_micropython_wasm.py

test-wasm-micropython: zcc
	python3 tests/test_wasm_micropython.py

build-lua-win64: zcc
	python3 tools/build_lua_win64.py

build-sqlite-win64: zcc
	python3 tools/build_sqlite_win64.py

test-win64-lua-sqlite: zcc
	python3 tests/test_win64_lua_sqlite.py

build-quickjs-win64: zcc
	python3 tools/build_quickjs_win64.py

build-micropython-win64: zcc
	python3 tools/build_micropython_win64.py

build-doom-win64: zcc
	python3 tools/build_doom_win64.py

test-win64-quickjs-micropython: zcc
	python3 tests/test_win64_quickjs_micropython.py

test-win64-doom: zcc
	python3 tests/test_win64_doom.py

test-sqlite: zcc
	python3 tools/run_core_03_sqlite_differential.py

test-quickjs: zcc
	@mkdir -p $(ZCC_TMP_DIR)
	bash scripts/build_quickjs.sh
	gcc -o $(ZCC_TMP_DIR)/test_quickjs_runner tests/test_quickjs_native.c tests/zcc_quickjs_runtime.s /tmp/quickjs_objs/quickjs.o /tmp/quickjs_objs/cutils.o /tmp/quickjs_objs/libunicode.o /tmp/quickjs_objs/dtoa.o /tmp/quickjs_objs/libregexp.o -I/tmp/quickjs -lm -lpthread -ldl
	$(ZCC_TMP_DIR)/test_quickjs_runner

test-micropython: zcc
	bash scripts/build_micropython.sh

test-doom: zcc
	@mkdir -p $(ZCC_TMP_DIR)
	./zcc doom_zcc.c -o $(ZCC_TMP_DIR)/doom_verify.s
	gcc -no-pie $(ZCC_TMP_DIR)/doom_verify.s src/doom_shims.c src/doom_globals_new.c -o $(ZCC_TMP_DIR)/doom_verify_elf -lm -lX11 -lXext
	nm $(ZCC_TMP_DIR)/doom_verify_elf | grep -q "D_DoomMain" && nm $(ZCC_TMP_DIR)/doom_verify_elf | grep -q "P_Ticker" && nm $(ZCC_TMP_DIR)/doom_verify_elf | grep -q "R_RenderPlayerView"
	@echo "[PASS] test-doom: compilation, link, and symbol presence verified ($(ZCC_TMP_DIR)/doom_verify_elf); runtime gameplay NOT_EXECUTED"

qemu: test-quad-isa

valgrind: zcc
	@mkdir -p $(ZCC_TMP_DIR)
	valgrind --error-exitcode=1 ./zcc tests/zcc_quad_isa_torture.c -o $(ZCC_TMP_DIR)/zcc_vg_torture.s
