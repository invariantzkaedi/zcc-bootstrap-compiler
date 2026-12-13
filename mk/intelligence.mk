# ZKAEDI OIKODOME - mk/intelligence.mk


blackwell-tensor-verify:
	python3 tests/test_nvptx_tensor_core.py || python tests/test_nvptx_tensor_core.py

observatory-ws-verify:
	python3 tests/test_ast_ws_bridge.py || python tests/test_ast_ws_bridge.py

test-hyper-vector-db: src/vector/zcc_hyper_vector_db.c tests/test_zcc_hyper_vector_db.c src/vector/zcc_hyper_vector_db.h
	@mkdir -p $(ZCC_TMP_DIR)
	$(CC) -O3 -I. src/vector/zcc_hyper_vector_db.c tests/test_zcc_hyper_vector_db.c -o $(ZCC_TMP_DIR)/test_hyper_vector_db -lm
	$(ZCC_TMP_DIR)/test_hyper_vector_db

test-binary-vector-engine: src/zcc_binary_vector_engine.c tests/test_zcc_binary_vector_engine.c include/zcc_binary_vector_engine.h
	@mkdir -p $(ZCC_TMP_DIR)
	$(CC) -O3 -I. -Iinclude src/zcc_binary_vector_engine.c tests/test_zcc_binary_vector_engine.c -o $(ZCC_TMP_DIR)/test_binary_vector_engine -lm
	$(ZCC_TMP_DIR)/test_binary_vector_engine

test-ai-tensor-ir: src/quantum/zcc_ai_tensor_ir.c tests/test_zcc_ai_tensor_ir.c include/zcc_ai_tensor_ir.h
	@mkdir -p $(ZCC_TMP_DIR)
	$(CC) -O3 -mavx2 -mfma -mf16c -Iinclude -I. src/quantum/zcc_ai_tensor_ir.c tests/test_zcc_ai_tensor_ir.c -o $(ZCC_TMP_DIR)/test_ai_tensor_ir -lm
	$(ZCC_TMP_DIR)/test_ai_tensor_ir

test-mixed-precision-quant: src/quantum/zcc_ai_tensor_ir.c src/quantum/zcc_mixed_precision_quant.c tests/test_zcc_mixed_precision_quant.c include/zcc_mixed_precision_quant.h include/zcc_ai_tensor_ir.h
	@mkdir -p $(ZCC_TMP_DIR)
	$(CC) -O3 -mavx2 -mfma -mf16c -Iinclude -I. src/quantum/zcc_ai_tensor_ir.c src/quantum/zcc_mixed_precision_quant.c tests/test_zcc_mixed_precision_quant.c -o $(ZCC_TMP_DIR)/test_mixed_precision_quant -lm
	$(ZCC_TMP_DIR)/test_mixed_precision_quant

test-speculative-dma-ring: src/quantum/zcc_speculative_dma_ring.c tests/test_zcc_speculative_dma_ring.c include/zcc_speculative_dma_ring.h
	@mkdir -p $(ZCC_TMP_DIR)
	$(CC) -O3 -mavx2 -mfma -Iinclude -I. src/quantum/zcc_speculative_dma_ring.c tests/test_zcc_speculative_dma_ring.c -o $(ZCC_TMP_DIR)/test_speculative_dma_ring -lm
	$(ZCC_TMP_DIR)/test_speculative_dma_ring

test-flash-attention-avx2: src/quantum/zcc_flash_attention_avx2.c tests/test_zcc_flash_attention_avx2.c include/zcc_flash_attention_avx2.h
	@mkdir -p $(ZCC_TMP_DIR)
	$(CC) -O3 -mavx2 -mfma -Iinclude -I. src/quantum/zcc_flash_attention_avx2.c tests/test_zcc_flash_attention_avx2.c -o $(ZCC_TMP_DIR)/test_flash_attention_avx2 -lm
	$(ZCC_TMP_DIR)/test_flash_attention_avx2
prompt-guard-verify: zcc
	@echo "=== Verifying Prompt Guard v4 ==="
	@cd zcc_prompt_guard_v4 && ./tests/verify_all.sh
	@echo "=== Compiling Prompt Guard v4 via ZCC ==="
	./zcc -c zcc_prompt_guard_v4/runtime/zcc_prompt_guard_v4.c -o zcc_prompt_guard_v4/runtime/guard_v4.s
	gcc -no-pie zcc_prompt_guard_v4/runtime/guard_v4.s -o zcc_prompt_guard_v4/runtime/guard_v4
	./zcc_prompt_guard_v4/runtime/guard_v4 --fingerprint
	@echo "Prompt Guard v4 applied and verified successfully."

# ─── ONEIROGENESIS v2: A Compiler That Dreams ────────────────────
dream-regalloc: zcc2
	@echo "=== ZCC ONEIROGENESIS v3 [REGALLOC GENETIC SWEEP] ==="
	python3 zcc_oneirogenesis.py --sweep-regalloc --cycles 105 --islands 4

dream: zcc2
	@echo "=== ZCC ONEIROGENESIS v2 — The Compiler Dreams ==="
	python3 zcc_oneirogenesis.py --cycles 50

dream-sweep: zcc2
	@echo "=== ZCC ONEIROGENESIS v2 [SWEEP — apply all patterns] ==="
	python3 zcc_oneirogenesis.py --sweep --cycles 5 --mutations 1

dream-islands: zcc2
	@echo "=== ZCC ONEIROGENESIS v2 [ISLAND MODEL — 3 lineages] ==="
	python3 zcc_oneirogenesis.py --islands 3 --cycles 60 --mutations 4

dream-aggressive: zcc2
	@echo "=== ZCC ONEIROGENESIS v2 [AGGRESSIVE] ==="
	python3 zcc_oneirogenesis.py --cycles 200 --aggressive --islands 3 --sweep

dream-dry: zcc2
	@echo "=== ZCC ONEIROGENESIS v2 [DRY RUN] ==="
	python3 zcc_oneirogenesis.py --dry-run --cycles 10 --sweep

dream-visualize: zcc2
	@echo "=== ZCC ONEIROGENESIS v2 [GOD'S EYE TELEMETRY] ==="
	python3 zcc_oneirogenesis.py --cycles 100 --visualize --islands 2

dream-auto: zcc2
	@echo "=== ZCC ONEIROGENESIS v3 [AUTO-APPLY & VERIFY] ==="
	python3 zcc_oneirogenesis.py --cycles 50 --sweep --deterministic --auto-apply

dream-reset:
	@echo "=== Resetting dream state ==="
	python3 zcc_oneirogenesis.py --reset

zcc_calibration_corpus: tools/zcc_topology_auditor tools/zcc_impact_attribution tools/zcc_runtime_probe.o zcc
	@echo "=== Running Calibration Corpus Experiment (D-30) ==="
	python3 tools/zcc_calibrate.py

verify-calibration: 
	@echo "=== Verifying Prediction Calibration Gate ==="
	@cat scratch/forecast_accuracy.json
	@grep -q '"status": "CALIBRATED"' scratch/forecast_accuracy.json || (echo "CALIBRATION FAILED: F1 score too low"; exit 1)
	@echo "=== verify-calibration: COMPLETE ==="

build-gpu-win64: zcc
	python3 tools/build_gpu_win64.py

test-win64-gpu-ptx: zcc
	python3 tests/test_win64_gpu_ptx.py

build-gpu-llm-win64: zcc
	python3 tools/build_gpu_llm_win64.py

test-win64-gpu-llm: zcc
	python3 tests/test_win64_gpu_llm.py

test-win64-gpu-aot-gguf: zcc
	python3 tests/test_win64_gpu_aot_gguf.py

build-gpu-gguf-v2-win64: zcc
	python3 tools/generate_gguf_v2_fixtures.py
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_qwen2_20l_q4km.gguf -o build_win64/zcc_hf_qwen2_20l_q4km_sm120.ptx
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_llama_spm_q4_0.gguf -o build_win64/zcc_hf_llama_spm_q4_0_sm120.ptx
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_llama_bf16.gguf -o build_win64/zcc_hf_llama_bf16_sm120.ptx
	python3 tools/compile_gguf_exe.py --model build_win64/zcc_tiny_llama_f16.gguf --embed-weights -o build_win64/zcc_tiny_llama_standalone.exe

test-win64-gpu-gguf-v2: zcc
	python3 tests/test_win64_gpu_gguf_v2.py

build-gpu-track10-win64: zcc
	$(ZCC_PYTHON) tools/generate_gguf_track10_bench.py
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_qwen2_real_scale_q4km.gguf -o build_win64/zcc_hf_qwen2_real_scale_q4km_sm120.ptx

test-win64-gpu-track10: zcc
	python3 tests/test_win64_gpu_track10.py

build-gpu-real-qwen2-win64: zcc
	@for m in zkaedi-prime-dpo-q4_k_m.gguf zkaedi-trinity-dpo-f16.gguf zcc-mini-v7-q4_k_m.gguf; do \
	  if [ ! -f "$(ZCC_MODEL_DIR)/$$m" ]; then echo "UNSUPPORTED: missing model $(ZCC_MODEL_DIR)/$$m" >&2; exit 3; fi; \
	done
	./zcc --target=ptx --gpu-arch=sm_120 --model $(ZCC_MODEL_DIR)/zkaedi-prime-dpo-q4_k_m.gguf -o build_win64/zkaedi_prime_1_5b_sm120.ptx
	./zcc --target=ptx --gpu-arch=sm_120 --model $(ZCC_MODEL_DIR)/zkaedi-trinity-dpo-f16.gguf -o build_win64/zkaedi_trinity_1_5b_f16_sm120.ptx
	./zcc --target=ptx --gpu-arch=sm_120 --model $(ZCC_MODEL_DIR)/zcc-mini-v7-q4_k_m.gguf -o build_win64/zcc_mini_7b_sm120.ptx

test-win64-gpu-real-qwen2: zcc
	$(ZCC_PYTHON) tests/test_win64_gpu_real_qwen2.py -v

test-win64-gpu-track12-spec: zcc
	$(ZCC_PYTHON) tests/test_win64_gpu_track12_spec.py -v

build-gpu-llm-dll-win64: zcc
	python3 tools/build_gpu_llm_dll_win64.py

test-win64-gpu-track17: zcc build-gpu-llm-dll-win64
	$(ZCC_PYTHON) tests/test_win64_gpu_track17_overlay_dll.py -v

build-gpu-llm-server-win64: zcc
	python3 tools/build_gpu_llm_server_win64.py

test-win64-gpu-track18: zcc build-gpu-llm-server-win64
	$(ZCC_PYTHON) tests/test_win64_gpu_track18_openai_server.py -v

build-gpu-lora-win64: zcc
	python3 tools/build_gpu_lora_win64.py

test-win64-gpu-track19: zcc build-gpu-lora-win64
	$(ZCC_PYTHON) tests/test_win64_gpu_track19_lora.py -v

build-gpu-lora-studio-win64: zcc
	python3 tools/build_gpu_lora_studio_win64.py

test-win64-gpu-track20: zcc build-gpu-lora-studio-win64
	$(ZCC_PYTHON) tests/test_win64_gpu_track20_lora_studio.py -v

build-gpu-qllm-win64: zcc
	python3 tools/build_gpu_qllm_win64.py

test-win64-gpu-qllm: zcc build-gpu-qllm-win64
	$(ZCC_PYTHON) tests/test_win64_gpu_qllm.py -v

test-win64-gpu-qllm-v2: zcc build-gpu-qllm-win64
	$(ZCC_PYTHON) tests/test_win64_gpu_qllm_v2.py -v

test-win64-gpu-qllm-v3: zcc build-gpu-qllm-win64
	$(ZCC_PYTHON) tests/test_win64_gpu_qllm_v3.py -v

test-win64-gpu-qllm-v4: zcc build-gpu-qllm-win64
	$(ZCC_PYTHON) tests/test_win64_gpu_qllm_v4.py -v
