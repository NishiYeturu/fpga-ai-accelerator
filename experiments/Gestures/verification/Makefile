# Run from the project root with make -C verification. Use BAUD=-DREAL_BAUD
# to test the exact 100 MHz / 1 Mbaud timing instead of the shorter default.
IVERILOG ?= iverilog
VVP ?= vvp
BAUD ?=

.PHONY: test
test:
	@set -eu; \
	d=$$(mktemp -d "$${TMPDIR:-/tmp}/gesture-XXXXXXXX"); \
	echo "Test directory $$d"; \
	"$(IVERILOG)" -g2012 $(BAUD) -s tb -o "$$d/tb.vvp" ../rtl/*.sv tb.sv; \
	"$(VVP)" -N "$$d/tb.vvp" >"$$d/log" || { cat "$$d/log"; exit 1; }; \
	cat "$$d/log"; \
	grep -q '^PASS GESTURES' "$$d/log"
