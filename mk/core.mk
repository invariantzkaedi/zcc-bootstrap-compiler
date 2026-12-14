# ZKAEDI OIKODOME - mk/core.mk


all: zcc zcc-opt zcc-verify
	@if [ -n "$(OUT)" ]; then \
		mkdir -p $(OUT); \
		cp -f zcc $(OUT)/zcc; \
		cp -f zcc-opt $(OUT)/zcc-opt; \
		cp -f zcc-verify $(OUT)/zcc-verify; \
	fi

zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc &: part1.c sync_bridge.py
	$(ZCC_PYTHON) sync_bridge.py part1.c zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc

zcc.c: $(PARTS) zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	cat $(PARTS) > zcc.c

zcc-abi-verifier: src/tools/zcc_abi_verifier.c zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	$(CC) $(CFLAGS) -O2 -o zcc-abi-verifier src/tools/zcc_abi_verifier.c $(LDFLAGS)

verify-lexicon:
	@echo "=== Checking Workspace Lexicons ==="
	@if [ ! -f docs/lexicon/actionable-lexicon.md ] || \
	    [ ! -f docs/lexicon/influence-lexicon.md ] || \
	    [ ! -f docs/lexicon/jsonl-cheat-guide.md ] || \
	    [ ! -f .github/copilot-instructions.md ]; then \
	  echo "ERROR: Workspace lexicon or session instructions are missing!"; \
	  exit 1; \
	fi

verify-templates:
	python3 scripts/zcc_template_recognizer.py

codegen-strict: src/codegen.c $(CORE_HEADERS)
	$(CC) $(CODEGEN_STRICT_CFLAGS) -fsyntax-only src/codegen.c

verify-docs: verify-lexicon verify-templates

zcc: zcc.c zcc_beltistos_opt.c $(PASSES) $(CORE_HEADERS)
	# Tripwire: reject hand-edited zcc.c — parts are the source of truth.
	@if [ -n "$$ZCC_MUTATION_SANDBOX" ] || [ -f .mutation_sandbox ]; then \
	  echo "[TRIPWIRE-AUDIT-NOTICE] MUTATION SANDBOX BYPASS ACTIVE (Source parity tripwire bypassed)"; \
	fi
	@if [ -z "$$ZCC_MUTATION_SANDBOX" ] && [ ! -f .mutation_sandbox ]; then \
	  mkdir -p $(ZCC_TMP_DIR); \
	  chk="$(ZCC_TMP_DIR)/.zcc_parts_check.$$$$.tmp"; \
	  cat $(PARTS) > "$$chk"; \
	  if ! diff -q "$$chk" zcc.c > /dev/null 2>&1; then \
	    rm -f "$$chk"; \
	    echo "ERROR: zcc.c does not match cat($(PARTS)). Edit the parts, not zcc.c."; \
	    echo "       To suppress (mutation sandbox): export ZCC_MUTATION_SANDBOX=1"; \
	    exit 1; \
	  fi; \
	  rm -f "$$chk"; \
	fi
	$(CC) $(CFLAGS) -Dmain=zcc_main -o zcc.tmp.$$$$ zcc.c $(PASSES) $(LDFLAGS) && \
	  { if [ "$(NO_STRIP)" != "1" ]; then strip $(STRIP_FLAGS) zcc.tmp.$$$$; fi; } && \
	  mv -f zcc.tmp.$$$$ zcc

zcc_fast: zcc.c zcc_beltistos_opt.c $(PASSES) $(CORE_HEADERS)
	$(CC) $(FAST_CFLAGS) -Dmain=zcc_main -o zcc_fast.tmp.$$$$ zcc.c $(PASSES) $(LDFLAGS) && \
	  { if [ "$(NO_STRIP)" != "1" ]; then strip $(STRIP_FLAGS) zcc_fast.tmp.$$$$; fi; } && \
	  mv -f zcc_fast.tmp.$$$$ zcc_fast
readme:
	@echo "=== ZCC Documentation Status ==="
	@echo "  README.md:          $$(wc -l < README.md) lines, $$(wc -c < README.md) bytes"
	@echo "  README_EXTENDED.md: $$(wc -l < README_EXTENDED.md) lines, $$(wc -c < README_EXTENDED.md) bytes"
	@echo "  XMM_VALIDATION.md:  $$(wc -l < docs/XMM_VALIDATION.md) lines"
	@echo "  Interactive Suite:  README_INTERACTIVE.html"
	@test -f README.md && echo "[OK] All core documentation artifacts verified."

asan: zcc.c $(PASSES)
	$(CC) -fsanitize=address -O0 -g -Dmain=zcc_main -o zcc_asan zcc.c $(PASSES) $(LDFLAGS)
	@echo "ASan build ready. Run: ./zcc_asan zcc.c -o /dev/null"

clean:
	rm -f -- zcc zcc-parallel zcc_fast zcc2 zcc2_fast zcc3 zcc3_fast zcc_asan zcc.c zcc_pp.c *.s *.o
	rm -f -- tools/zcc_topology_auditor tools/zcc_zxr_verify tools/zcc_replay_pack
	rm -rf .compat_out .compat_logs scratch/replay/ scratch/extracted_replay/ scratch/kernel.zrp $(ZCC_TMP_DIR) $(ZCC_OBJ_DIR)

ZCC_OBJ_DIR ?= build/obj
ZCC_OBJS := $(patsubst %.c,$(ZCC_OBJ_DIR)/%.o,zcc.c $(PASSES))
ZCC_DEPS := $(ZCC_OBJS:.o=.d)

$(ZCC_OBJ_DIR)/zcc.o: zcc.c $(CORE_HEADERS)
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -Dmain=zcc_main -MMD -MP -MT $@ -MF $(@:.o=.d).tmp -c $< -o $@.tmp && \
	  mv -f $(@:.o=.d).tmp $(@:.o=.d) && mv -f $@.tmp $@

$(ZCC_OBJ_DIR)/%.o: %.c $(CORE_HEADERS)
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -Dmain=zcc_main -MMD -MP -MT $@ -MF $(@:.o=.d).tmp -c $< -o $@.tmp && \
	  mv -f $(@:.o=.d).tmp $(@:.o=.d) && mv -f $@.tmp $@

zcc-parallel: $(ZCC_OBJS)
	$(CC) $(CFLAGS) -o $@.tmp.$$$$ $(ZCC_OBJS) $(LDFLAGS) && \
	  { if [ "$(NO_STRIP)" != "1" ]; then strip $(STRIP_FLAGS) $@.tmp.$$$$; fi; } && \
	  mv -f $@.tmp.$$$$ $@

.PHONY: clean-parallel
clean-parallel:
	rm -rf $(ZCC_OBJ_DIR) zcc-parallel zcc-parallel.tmp.*

-include $(ZCC_DEPS)

zcc-opt: $(OPT_SRCS) $(CORE_HEADERS)
	$(CC) $(CFLAGS) -DZCC_HAS_IR_PARSER -Iinclude -I. -o zcc-opt.tmp.$$$$ $(OPT_SRCS) $(LDFLAGS) && mv -f zcc-opt.tmp.$$$$ zcc-opt

zcc-verify: $(VERIFY_SRCS) $(CORE_HEADERS)
	$(CC) $(CFLAGS) -DZCC_HAS_IR_PARSER -Iinclude -I. -o zcc-verify.tmp.$$$$ $(VERIFY_SRCS) $(LDFLAGS) && mv -f zcc-verify.tmp.$$$$ zcc-verify

ghost: zcc_ghost.so

zcc_ghost.so: zcc_mesh_warden_shim.c zcc_voxel_shrinkwrap.c zcc_mesh_warden_shim.h zcc_voxel_shrinkwrap.h
	gcc -O2 -shared -fPIC -o zcc_ghost.so zcc_mesh_warden_shim.c zcc_voxel_shrinkwrap.c

PREFIX ?= /usr/local
DESTDIR ?=
BINDIR ?= $(PREFIX)/bin
INCLUDEDIR ?= $(PREFIX)/include/zcc
.PHONY: install uninstall

install: all
	install -d $(DESTDIR)$(BINDIR) $(DESTDIR)$(INCLUDEDIR)
	install -m 755 zcc $(DESTDIR)$(BINDIR)/zcc
	install -m 755 zcc-opt $(DESTDIR)$(BINDIR)/zcc-opt
	install -m 755 zcc-verify $(DESTDIR)$(BINDIR)/zcc-verify
	install -m 644 include/*.h $(DESTDIR)$(INCLUDEDIR)/

uninstall:
	rm -f $(DESTDIR)$(BINDIR)/zcc $(DESTDIR)$(BINDIR)/zcc-opt $(DESTDIR)$(BINDIR)/zcc-verify
	rm -rf $(DESTDIR)$(INCLUDEDIR)
