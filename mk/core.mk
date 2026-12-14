# ZKAEDI OIKODOME OMEGA — mk/core.mk

zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc &: part1.c sync_bridge.py
	python3 sync_bridge.py part1.c zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc

zcc.c: $(PARTS) $(ZCC_HEADERS) zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	cat $(PARTS) > zcc.c

zcc-abi-verifier: src/tools/zcc_abi_verifier.c $(ZCC_HEADERS) zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	$(CC) $(CFLAGS) -O2 -o zcc-abi-verifier src/tools/zcc_abi_verifier.c $(LDFLAGS)

zcc: zcc.c $(PASSES) $(ZCC_HEADERS) zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	# Tripwire: reject hand-edited zcc.c — parts are the source of truth.
	# Bypass with: ZCC_MUTATION_SANDBOX=1 make zcc  (Oneirogenesis daemon)
	# or:          touch .mutation_sandbox && make zcc
	@if [ -n "$$ZCC_MUTATION_SANDBOX" ] || [ -f .mutation_sandbox ]; then \
	  echo "[TRIPWIRE-AUDIT-NOTICE] MUTATION SANDBOX BYPASS ACTIVE (Source parity tripwire bypassed)"; \
	fi
	@if [ -z "$$ZCC_MUTATION_SANDBOX" ] && [ ! -f .mutation_sandbox ]; then \
	  cat $(PARTS) > .zcc_parts_check.tmp; \
	  if ! diff -q .zcc_parts_check.tmp zcc.c > /dev/null 2>&1; then \
	    rm -f .zcc_parts_check.tmp; \
	    echo "ERROR: zcc.c does not match cat($(PARTS)). Edit the parts, not zcc.c."; \
	    echo "       To suppress (mutation sandbox): export ZCC_MUTATION_SANDBOX=1"; \
	    exit 1; \
	  fi; \
	  rm -f .zcc_parts_check.tmp; \
	fi
	$(CC) $(CFLAGS) -Dmain=zcc_main -o zcc zcc.c $(PASSES) $(LDFLAGS) $(ZCC_EXTRA_LDFLAGS)
	@if [ "$(NO_STRIP)" != "1" ]; then if [ -f zcc.exe ]; then strip $(STRIP_FLAGS) zcc.exe; else strip $(STRIP_FLAGS) zcc; fi; fi

zcc_fast: zcc.c $(PASSES) $(ZCC_HEADERS) zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	$(CC) $(FAST_CFLAGS) -Dmain=zcc_main -o zcc_fast zcc.c $(PASSES) $(LDFLAGS) $(ZCC_EXTRA_LDFLAGS)
	@if [ "$(NO_STRIP)" != "1" ]; then if [ -f zcc_fast.exe ]; then strip $(STRIP_FLAGS) zcc_fast.exe; else strip $(STRIP_FLAGS) zcc_fast; fi; fi

asan: zcc.c $(PASSES)
	$(CC) -fsanitize=address -O0 -g -Dmain=zcc_main -o zcc_asan zcc.c $(PASSES) $(LDFLAGS)
	@echo "ASan build ready. Run: ./zcc_asan zcc.c -o /dev/null"

clean:
	rm -f -- zcc zcc_fast zcc2 zcc2_fast zcc3 zcc3_fast zcc_asan zcc.c zcc_pp.c *.s *.o
	rm -f -- tools/zcc_topology_auditor tools/zcc_zxr_verify tools/zcc_replay_pack
	rm -rf .compat_out .compat_logs scratch/replay/ scratch/extracted_replay/ scratch/kernel.zrp
	rm -f -- zcc-opt zcc-verify zcc-abi-verifier zcc-qopt zcc-qopt-fault zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	rm -rf -- "$(ZCC_TMPDIR)"

OPT_SRCS = src/opt/zcc_opt_main.c src/opt/ir_parser.c src/opt/ir_verify.c src/opt/zcc_ir_opt_helpers.c src/opt/instcombine_pass.c src/opt/instcombine_rules.c src/opt/instcombine_dispatch.c src/opt/sccp_pass.c src/opt/cfg_simplify_pass.c src/opt/clone_remap.c src/opt/loop_validator.c src/opt/loop_unroll_pass.c src/opt/inline_pass.c src/opt/q_licm_pass.c src/opt/cap_tripwire.c

zcc-opt: $(OPT_SRCS) $(ZCC_HEADERS)
	$(CC) $(CFLAGS) -Iinclude -I. -o zcc-opt $(OPT_SRCS) $(LDFLAGS)

VERIFY_SRCS = src/opt/zcc_verify_main.c src/opt/ir_parser.c src/opt/ir_verify.c

zcc-verify: $(VERIFY_SRCS) $(ZCC_HEADERS)
	$(CC) $(CFLAGS) -Iinclude -I. -o zcc-verify $(VERIFY_SRCS) $(LDFLAGS)

ghost: zcc_ghost.so

zcc_ghost.so: zcc_mesh_warden_shim.c zcc_voxel_shrinkwrap.c zcc_mesh_warden_shim.h zcc_voxel_shrinkwrap.h
	gcc -O2 -shared -fPIC -o zcc_ghost.so zcc_mesh_warden_shim.c zcc_voxel_shrinkwrap.c
