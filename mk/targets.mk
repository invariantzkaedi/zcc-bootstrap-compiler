# ZKAEDI OIKODOME OMEGA — mk/targets.mk

kernel: zcc
	$(MAKE) -C kernel all

kernel-stage2: zcc2
	$(MAKE) -C kernel stage2

kernel-stage3: zcc3
	$(MAKE) -C kernel stage3

kernel-verify: zcc2 zcc3
	$(MAKE) -C kernel verify

curl-verify: zcc
	bash scripts/build_curl.sh

pico-hil-verify:
	python3 tools/pico_hil_gate.py || python tools/pico_hil_gate.py

wots-zk-verify:
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude -I. tests/test_wots_babybear_standalone.c src/crypto/wots_plus.c src/zk/zk_babybear_micro.c -o "$(ZCC_TMPDIR)/test_wots_babybear" -lm
	"$(ZCC_TMPDIR)/test_wots_babybear"

zjs: zcc zjs.c test_evm_sprites.c zcc_svg.c
	@echo "=== Compiling zjs, test_evm_sprites, and zcc_svg via ZCC ==="
	./zcc zjs.c -DZJS_COMPILE -o zjs.s
	./zcc test_evm_sprites.c -DZJS_COMPILE -o test_evm_sprites.s
	./zcc zcc_svg.c -o zcc_svg.s
	gcc -o zjs zjs.s test_evm_sprites.s zcc_svg.s -lm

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

elf_emit_smoke: zcc
	@echo "=== Direct ELF Emission Smoke Test ==="
	./zcc test/add.c -emit-obj -o test/add.o
	readelf -a test/add.o

zkernel: zcc
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== Building RP2040 zkernel ==="
	cp zcc.c "$(ZCC_TMPDIR)/zcc_arm.c"
	sed -i 's/TargetBackend \*backend_ops = 0;/extern TargetBackend backend_thumbv6m; TargetBackend \*backend_ops = \&backend_thumbv6m;/g' "$(ZCC_TMPDIR)/zcc_arm.c"
	sed -i 's/int ZCC_POINTER_WIDTH = 8;/int ZCC_POINTER_WIDTH = 4;/g' "$(ZCC_TMPDIR)/zcc_arm.c"
	python3 scripts/patch_arm_codegen.py "$(ZCC_TMPDIR)/zcc_arm.c"
	$(CC) -I. -O0 $(WARN_FLAGS) -fno-asynchronous-unwind-tables -g0 -DZCC_REAL_TELEMETRY -Dmain=zcc_main -o "$(ZCC_TMPDIR)/zcc_arm" "$(ZCC_TMPDIR)/zcc_arm.c" $(PASSES) $(LDFLAGS)
	"$(ZCC_TMPDIR)/zcc_arm" src/zkernel/main.c -o main_zcc.s
	"$(ZCC_TMPDIR)/zcc_arm" src/zkernel/uart.c -o uart_zcc.s
	"$(ZCC_TMPDIR)/zcc_arm" src/zkernel/sched.c -o sched_zcc.s
	arm-none-eabi-gcc -mcpu=cortex-m0plus -mthumb -O0 -ffreestanding -nostdlib -T src/zkernel/linker.ld \
		src/zkernel/startup.s main_zcc.s uart_zcc.s sched_zcc.s -o zkernel.elf
	arm-none-eabi-objcopy -O binary zkernel.elf zkernel.bin
	python3 rp2040_blink/uf2conv.py zkernel.bin -f RP2040 --base 0x10000000 -o zkernel.uf2
	rm -f main_zcc.s uart_zcc.s sched_zcc.s zkernel.bin "$(ZCC_TMPDIR)/zcc_arm.c" "$(ZCC_TMPDIR)/zcc_arm"
	@echo "=== zkernel.elf and zkernel.uf2 built successfully ==="

test-quad-isa: zcc
	python3 tools/zcc_quad_isa_gate.py --strict-tier 3 --verify-ui
	python3 tools/zcc_quad_isa_gate.py --self-test
	python3 tests/test_quad_isa_deep_regression.py
	python3 tests/test_quad_isa_deep_01_03_05.py

test-quad-elf-sovereign: zcc
	python3 tests/test_arm64_riscv64_direct_elf.py

test-wasm-setjmp: zcc
	python3 tests/test_wasm_setjmp_pcall.py

qemu: test-quad-isa
