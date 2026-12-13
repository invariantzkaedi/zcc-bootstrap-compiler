# ZKAEDI OIKODOME OMEGA — mk/workloads.mk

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

build-wasm-playground: zcc
	python3 tools/build_wasm_playground.py

test-wasm-playground:
	python3 tests/test_wasm_playground.py

build-doom-wasm: zcc
	python3 tools/build_doom_wasm.py

build-quickjs-wasm: zcc
	python3 tools/build_quickjs_wasm.py

build-micropython-wasm: zcc
	python3 tools/build_micropython_wasm.py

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

test-win64-sovereign-suite: zcc
	python3 tools/win64_selfhost_sovereign.py
	python3 tools/build_lua_win64.py
	python3 tools/build_sqlite_win64.py
	python3 tools/build_quickjs_win64.py
	python3 tools/build_micropython_win64.py
	python3 tools/build_doom_win64.py
	python3 tools/build_gpu_win64.py
	python3 tools/build_gpu_llm_win64.py
	python3 tools/generate_gguf_v2_fixtures.py
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_qwen2_20l_q4km.gguf -o build_win64/zcc_hf_qwen2_20l_q4km_sm120.ptx
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_llama_spm_q4_0.gguf -o build_win64/zcc_hf_llama_spm_q4_0_sm120.ptx
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_llama_bf16.gguf -o build_win64/zcc_hf_llama_bf16_sm120.ptx
	python3 tools/compile_gguf_exe.py --model build_win64/zcc_tiny_llama_f16.gguf --embed-weights -o build_win64/zcc_tiny_llama_standalone.exe
	$(PYTHON) tools/generate_gguf_track10_bench.py
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_qwen2_real_scale_q4km.gguf -o build_win64/zcc_hf_qwen2_real_scale_q4km_sm120.ptx
	python3 tests/test_win64_lua_sqlite.py
	python3 tests/test_win64_quickjs_micropython.py
	python3 tests/test_win64_doom.py
	python3 tests/test_win64_gpu_ptx.py
	python3 tests/test_win64_gpu_llm.py
	python3 tests/test_win64_gpu_aot_gguf.py
	python3 tests/test_win64_gpu_gguf_v2.py
	python3 tests/test_win64_gpu_track10.py

test-sqlite: zcc
	python3 tools/run_core_03_sqlite_differential.py

test-quickjs: zcc
	@mkdir -p "$(ZCC_TMPDIR)"
	bash scripts/build_quickjs.sh
	gcc -o "$(ZCC_TMPDIR)/test_quickjs_runner" tests/test_quickjs_native.c tests/zcc_quickjs_runtime.s /tmp/quickjs_objs/quickjs.o /tmp/quickjs_objs/cutils.o /tmp/quickjs_objs/libunicode.o /tmp/quickjs_objs/dtoa.o /tmp/quickjs_objs/libregexp.o -I/tmp/quickjs -lm -lpthread -ldl
	"$(ZCC_TMPDIR)/test_quickjs_runner"

test-micropython: zcc
	bash scripts/build_micropython.sh

test-doom: zcc preflight-x11
	@mkdir -p "$(ZCC_TMPDIR)"
	./zcc doom_zcc.c -o "$(ZCC_TMPDIR)/doom_verify.s"
	gcc -no-pie "$(ZCC_TMPDIR)/doom_verify.s" src/doom_shims.c src/doom_globals_new.c -o "$(ZCC_TMPDIR)/doom_verify_elf" -lm -lX11 -lXext
	nm "$(ZCC_TMPDIR)/doom_verify_elf" | grep -q "D_DoomMain" && nm "$(ZCC_TMPDIR)/doom_verify_elf" | grep -q "P_Ticker" && nm "$(ZCC_TMPDIR)/doom_verify_elf" | grep -q "R_RenderPlayerView"
	@echo "[PASS] test-doom: compile+link+symbol verification passed ($(ZCC_TMPDIR)/doom_verify_elf); headless gameplay execution NOT performed"
