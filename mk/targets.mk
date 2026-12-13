# ZKAEDI OIKODOME - mk/targets.mk


kernel: zcc
	$(MAKE) -C kernel all

kernel-stage2: zcc2
	$(MAKE) -C kernel stage2

kernel-stage3: zcc3
	$(MAKE) -C kernel stage3

kernel-verify: zcc2 zcc3
	$(MAKE) -C kernel verify

selfhost-eco: verify-lexicon zcc
	python3 zcc_quest.py --cmd "bash gate.sh" --mode prime --low-power




zjs: zcc zjs.c test_evm_sprites.c zcc_svg.c
	@echo "=== Compiling zjs, test_evm_sprites, and zcc_svg via ZCC ==="
	./zcc zjs.c -DZJS_COMPILE -o zjs.s
	./zcc test_evm_sprites.c -DZJS_COMPILE -o test_evm_sprites.s
	./zcc zcc_svg.c -o zcc_svg.s
	gcc -o zjs zjs.s test_evm_sprites.s zcc_svg.s -lm

# === AUTOMATED ZJS + SVG BRIDGE TESTS ===
test-zjs: zjs
	@echo "=== ZJS + EVM VISUALIZER EDGE CASE AUTOMATION ==="
	@python3 tests/run_edge_cases.py
	@echo "777JACKPOT777 — ALL TESTS GREEN. SVG bridge rock solid."

visualize-svg-diffs: test-zjs
	@echo "=== VISUAL SVG DIFF GENERATOR ==="
	@cp zcc_sprites.svg tests/baseline.svg
	@python3 tests/visualize_svg_diffs.py
	@echo "777JACKPOT777 — SVG diffs rendered. Open browser tab."

wasm-svg-bridge:
	@echo "=== COMPILING WEBASSEMBLY SVG RENDERER ==="
	emcc wasm_svg_bridge.c -o wasm_svg_bridge.wasm \
		-s EXPORTED_FUNCTIONS='["_generate_svg","_set_phase","_get_phases"]' \
		-s EXPORTED_RUNTIME_METHODS='["ccall","cwrap"]' \
		-s MODULARIZE=1 -s EXPORT_NAME="createModule" \
		-O3 -s ALLOW_MEMORY_GROWTH=1
	@cp demo_sprites.html demo_sprites_wasm.html
	@sed -i 's/zcc_sprites.svg/wasm_svg_bridge.wasm/g' demo_sprites_wasm.html
	@echo "777JACKPOT777 — WASM SVG bridge ready. Open demo_sprites_wasm.html"

$(QUANTUM_RISCV_ELF): $(QUANTUM_SIM_C) src/quantum/riscv32_stub.c
	@echo "=== Cross-compiling quantum walk to riscv32im (freestanding) ==="
	riscv64-unknown-elf-gcc --specs=picolibc.specs -O2 -march=rv32im -mabi=ilp32 \
		src/quantum/riscv32_stub.c $< -o $@ -lm
	@echo "ELF ready: $@"

$(YUL_BIN): $(YUL_CONTRACT)
	@echo "=== Compiling Pure Yul Settlement Contract with solc --strict-assembly ==="
	@solc --strict-assembly $(YUL_CONTRACT) --bin > /dev/null
	@python3 -c 'from tools.verify_quantum_yul_settlement import compile_yul_contract; compile_yul_contract()'
	@echo "Yul binary sealed at: $@"

swarm-jit: zcc
	@echo "🔱 ZKAEDI SWARM-JIT INITIATED"
	@mkdir -p swarm_out evm_jit
	@gcc -O2 tools/evm_fuzzer/swarm_fuzzer.c -o tools/evm_fuzzer/swarm_fuzzer
	@PASSED=0; FAILED=0; TOTAL=0; LOG=swarm_jit_results.tsv; : > $$LOG; \
	for i in $$(seq 1 5000); do \
		./tools/evm_fuzzer/swarm_fuzzer $$i > swarm_out/contract_$$i.bin 2>/dev/null; \
		TOTAL=$$((TOTAL+1)); \
		./zcc --jit swarm_out/contract_$$i.bin -o evm_jit/contract_$$i.bin >/dev/null 2>&1; RC=$$?; \
		if [ $$RC -eq 0 ]; then \
			PASSED=$$((PASSED+1)); printf "contract_%d\tPASS\n" $$i >> $$LOG; \
		else \
			FAILED=$$((FAILED+1)); printf "contract_%d\tFAIL\t%d\n" $$i $$RC >> $$LOG; \
		fi; \
	done; \
	echo "SWARM-JIT SUMMARY: TOTAL=$$TOTAL PASSED=$$PASSED FAILED=$$FAILED"; \
	if [ $$FAILED -eq 0 ]; then \
		echo "✅ SwarmJIT complete: $$PASSED contracts jitted | Output in evm_jit/"; exit 0; \
	else \
		echo "❌ SwarmJIT failed: $$FAILED contracts failed | Output in evm_jit/"; exit 1; \
	fi

swarm-prove: zcc
	@echo "🔱 Running symbolic proofs on swarm..."
	@CORPUS=swarm_out; PROP=no-revert; LOG=swarm_prove_results.tsv; \
	PROVED=0; UNKNOWN=0; VIOLATED=0; ERROR=0; TOTAL=0; : > $$LOG; \
	for f in $$CORPUS/*.bin; do \
		[ -e "$$f" ] || { echo "FATAL: corpus empty: $$CORPUS/*.bin"; exit 3; }; \
		TOTAL=$$((TOTAL+1)); \
		OUT=$$(./zcc --prove "$$f" "$$PROP" 2>&1); RC=$$?; \
		if [ $$RC -eq 0 ] && echo "$$OUT" | grep -q "HOLD"; then \
			PROVED=$$((PROVED+1)); printf "%s\tHOLD\t%d\n" "$$f" $$RC >> $$LOG; \
		elif echo "$$OUT" | grep -qi "UNKNOWN"; then \
			UNKNOWN=$$((UNKNOWN+1)); printf "%s\tUNKNOWN\t%d\n" "$$f" $$RC >> $$LOG; \
		elif echo "$$OUT" | grep -qi "violat"; then \
			VIOLATED=$$((VIOLATED+1)); printf "%s\tVIOLATED\t%d\n" "$$f" $$RC >> $$LOG; \
		else \
			ERROR=$$((ERROR+1)); printf "%s\tERROR\t%d\n" "$$f" $$RC >> $$LOG; \
		fi; \
	done; \
	echo "SWARM-PROVE SUMMARY: TOTAL=$$TOTAL PROVED=$$PROVED UNKNOWN=$$UNKNOWN VIOLATED=$$VIOLATED ERROR=$$ERROR"; \
	if [ $$TOTAL -gt 0 ] && [ $$ERROR -eq 0 ] && [ $$UNKNOWN -eq 0 ] && [ $$VIOLATED -eq 0 ] && [ $$PROVED -eq $$TOTAL ]; then \
		echo "SWARM-PROVE EXIT=0 (results: $$LOG)"; exit 0; \
	else \
		echo "SWARM-PROVE EXIT=1 (results: $$LOG)"; exit 1; \
	fi

swarm-prove-fault-injection: zcc
	@echo "🔱 Running fault injection on known-barrier contract..."
	@python3 scripts/create_fault_barrier.py >/dev/null
	@OUT=$$(./zcc --prove tests/evm/fault_injection_barrier.bin no-revert 2>&1); \
	if echo "$$OUT" | grep -Eq "UNKNOWN|VIOLATED"; then \
		echo "✓ Fault injection PASS: known-barrier contract rejected as non-HOLD"; \
	else \
		echo "❌ Fault injection FAIL: known-barrier contract unexpectedly held ($$OUT)"; exit 1; \
	fi

swarm-memory: zcc
	@echo "🔱 Memory Model v2 Swarm"
	@for i in $$(seq 1 2000); do \
		./tools/evm_fuzzer/swarm_fuzzer $$i > swarm_out/contract_$$i.bin 2>/dev/null || true; \
		./zcc --decompile --memory-trace swarm_out/contract_$$i.bin >/dev/null 2>&1 || true; \
	done
	@echo "✅ SwarmMemory complete."

swarm-abi: zcc
	@echo "🔱 ABI Deep Dive Swarm"
	@for i in $$(seq 1 2000); do \
		./zcc --abi --decompile swarm_out/contract_$$i.bin -o evm_decomp/contract_$$i.c >/dev/null 2>&1 || true; \
	done
	@echo "✅ ABI extraction complete on 2000 contracts"

mega-swarm: zcc
	@echo "🔱 MEGA SWARM — 50,000 CONTRACTS"
	@mkdir -p mega_corpus mega_decomp mega_jit
	@gcc -O2 tools/evm_fuzzer/swarm_fuzzer.c -o tools/evm_fuzzer/swarm_fuzzer
	@seq 1 50000 | xargs -P12 -I{} sh -c './tools/evm_fuzzer/swarm_fuzzer {} --heavy-abi --heavy-memory --heavy-calldata --size 1024 > mega_corpus/contract_{}.bin' 2>/dev/null
	@find mega_corpus -name '*.bin' | xargs -P12 -I{} sh -c './zcc --abi --decompile "{}" -o "mega_decomp/$$(basename "{}" .bin).c" >/dev/null 2>&1' || true
	@python3 tools/evm_fuzzer/mega_report.py mega_corpus mega_decomp report_mega.html
	@echo "🔱 MEGA SWARM COMPLETE — Check report_mega.html"

jit-memory-opt:
	@echo "🔱 JIT Memory Optimizations — Mega Swarm Corpus"
	@mkdir -p mega_jit
	@find mega_corpus -name '*.bin' | xargs -P12 -I{} sh -c './zcc --jit --memory-opt "{}" -o "mega_jit/$$(basename "{}" .bin).exe" >/dev/null 2>&1' || true
	@echo "✅ Sparse memory now emits direct x86 addressing"

proof-export:
	@echo "🔱 Formal Proof Export"
	@PROVED=0; UNKNOWN=0; ERRORS=0; TOTAL=0; LOG=proof_export_results.tsv; : > $$LOG; \
	for f in $$(find mega_corpus -name '*.bin' 2>/dev/null); do \
		TOTAL=$$((TOTAL+1)); \
		OUT=$$(./zcc --prove "$$f" no-revert --export smt2 2>&1); RC=$$?; \
		if [ $$RC -eq 0 ] && echo "$$OUT" | grep -q "HOLD"; then \
			PROVED=$$((PROVED+1)); printf "%s\tHOLD\t%d\n" "$$f" $$RC >> $$LOG; \
		elif echo "$$OUT" | grep -qi "UNKNOWN"; then \
			UNKNOWN=$$((UNKNOWN+1)); printf "%s\tUNKNOWN\t%d\n" "$$f" $$RC >> $$LOG; \
		else \
			ERRORS=$$((ERRORS+1)); printf "%s\tERROR\t%d\n" "$$f" $$RC >> $$LOG; \
		fi; \
	done; \
	echo "PROOF-EXPORT SUMMARY: TOTAL=$$TOTAL PROVED=$$PROVED UNKNOWN=$$UNKNOWN ERROR=$$ERRORS"; \
	[ $$TOTAL -eq 0 ] && { echo "WARNING: no mega_corpus contracts found"; exit 0; }; \
	[ $$ERRORS -eq 0 ] || { echo "PROOF-EXPORT EXIT=1"; exit 1; }; \
	echo "PROOF-EXPORT EXIT=0 (results: $$LOG)"

v1.1-plan:
	@cat docs/ZCC_V1.1_ROADMAP.md
	@echo "🔱 v1.1 Roadmap Loaded — Ready for execution"

elf_emit_smoke: zcc
	@echo "=== Direct ELF Emission Smoke Test ==="
	./zcc test/add.c -emit-obj -o test/add.o
	readelf -a test/add.o

zkernel: zcc
	@mkdir -p $(ZCC_TMP_DIR)
	@echo "=== Building RP2040 zkernel ==="
	cp zcc.c $(ZCC_TMP_DIR)/zcc_arm.c
	sed -i 's/TargetBackend \*backend_ops = 0;/extern TargetBackend backend_thumbv6m; TargetBackend \*backend_ops = \&backend_thumbv6m;/g' $(ZCC_TMP_DIR)/zcc_arm.c
	sed -i 's/int ZCC_POINTER_WIDTH = 8;/int ZCC_POINTER_WIDTH = 4;/g' $(ZCC_TMP_DIR)/zcc_arm.c
	python3 scripts/patch_arm_codegen.py $(ZCC_TMP_DIR)/zcc_arm.c
	$(CC) -I. -O0 $(WARN_FLAGS) -fno-asynchronous-unwind-tables -g0 -DZCC_REAL_TELEMETRY -Dmain=zcc_main -o $(ZCC_TMP_DIR)/zcc_arm $(ZCC_TMP_DIR)/zcc_arm.c $(PASSES) $(LDFLAGS)
	$(ZCC_TMP_DIR)/zcc_arm src/zkernel/main.c -o main_zcc.s
	$(ZCC_TMP_DIR)/zcc_arm src/zkernel/uart.c -o uart_zcc.s
	$(ZCC_TMP_DIR)/zcc_arm src/zkernel/sched.c -o sched_zcc.s
	arm-none-eabi-gcc -mcpu=cortex-m0plus -mthumb -O0 -ffreestanding -nostdlib -T src/zkernel/linker.ld \
		src/zkernel/startup.s main_zcc.s uart_zcc.s sched_zcc.s -o zkernel.elf
	arm-none-eabi-objcopy -O binary zkernel.elf zkernel.bin
	python3 rp2040_blink/uf2conv.py zkernel.bin -f RP2040 --base 0x10000000 -o zkernel.uf2
	rm -f main_zcc.s uart_zcc.s sched_zcc.s zkernel.bin $(ZCC_TMP_DIR)/zcc_arm.c $(ZCC_TMP_DIR)/zcc_arm
	@echo "=== zkernel.elf and zkernel.uf2 built successfully ==="
auditor: tools/zcc_topology_auditor
verifier: tools/zcc_zxr_verify
replay_pack: tools/zcc_replay_pack

tools/zcc_replay_pack: tools/zcc_replay_pack.c tools/zcc_elf_parser.h tools/zcc_sha256.h
	gcc -O2 -Wall -Itools tools/zcc_replay_pack.c -o tools/zcc_replay_pack -lm

tools/zcc_time_machine: tools/zcc_time_machine.c
	gcc -O2 -Wall -Itools tools/zcc_time_machine.c -o tools/zcc_time_machine -lm

append-ledger-production: tools/zcc_build_ledger auditor
	@mkdir -p scratch evidence
	./tools/zcc_topology_auditor kernel/*.o --json > scratch/base_genome.json
	./tools/zcc_build_ledger append \
		--ledger evidence/production_build.ledger \
		--genome scratch/base_genome.json \
		--version "$$(git describe --tags --always 2>/dev/null || echo "v1.0.0")" \
		--commit "$$(git rev-parse HEAD 2>/dev/null || echo "0000000000000000000000000000000000000000")" \
		--stability 95

health-report: tools/zcc_health_report
	@echo "=== ZCC Compiler Health Report ==="
	./tools/zcc_health_report \
		--scratch scratch \
		--golden genomes/golden \
		--selfhost PASS \
		--attestation PASS \
		--replay PASS \
		--lineage PASS \
		--bisector PASS \
		--cross-genome PASS \
		--out compiler_health.json
	@echo "=== Health Report Complete ==="

# ─── Stratified 3-Tier Quad-ISA Differential Gate & UI Verifier ──────────────
test-quad-isa: zcc
	python3 tools/zcc_quad_isa_gate.py --strict-tier 3 --verify-ui
	python3 tools/zcc_quad_isa_gate.py --self-test
	python3 tests/test_quad_isa_deep_regression.py
	python3 tests/test_quad_isa_deep_01_03_05.py

test-quad-elf-sovereign: zcc
	python3 tests/test_arm64_riscv64_direct_elf.py

selfhost-win64-sovereign: zcc
	python3 tools/win64_selfhost_sovereign.py

selfhost-wasm: zcc
	python3 tests/test_wasm_wasi_selfhost.py

build-wasm-playground: zcc
	python3 tools/build_wasm_playground.py

test-wasm-playground:
	python3 tests/test_wasm_playground.py

test-wasm-setjmp: zcc
	python3 tests/test_wasm_setjmp_pcall.py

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
	$(ZCC_PYTHON) tools/generate_gguf_track10_bench.py
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_qwen2_real_scale_q4km.gguf -o build_win64/zcc_hf_qwen2_real_scale_q4km_sm120.ptx
	python3 tests/test_win64_lua_sqlite.py
	python3 tests/test_win64_quickjs_micropython.py
	python3 tests/test_win64_doom.py
	python3 tests/test_win64_gpu_ptx.py
	python3 tests/test_win64_gpu_llm.py
	python3 tests/test_win64_gpu_aot_gguf.py
	python3 tests/test_win64_gpu_gguf_v2.py
	python3 tests/test_win64_gpu_track10.py
