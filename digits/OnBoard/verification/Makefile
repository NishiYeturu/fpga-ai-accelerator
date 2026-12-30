# Linux / WSL with Python 3, GNU Make and Icarus Verilog installed.
# From OnBoard, run "make -C verification". Each invocation gets a fresh
# scratch directory under TMPDIR (default /tmp), including logs and ROMs.
PYTHON ?= python3
IVERILOG ?= iverilog
VVP ?= vvp

.PHONY: test
test:
	@set -eu; \
	src=$$(pwd); \
	scratch=$$(mktemp -d "$${TMPDIR:-/tmp}/digits-XXXXXXXX"); \
	echo "Simulation directory: $$scratch"; \
	cp ../weights.mem ../biases.mem "$$scratch/"; \
	cd "$$scratch"; \
	"$(PYTHON)" -B -s -E "$$src/vectors.py"; \
	"$(IVERILOG)" -g2012 -s tb -o digits.vvp "$$src"/../rtl/*.sv "$$src/tb.sv"; \
	"$(VVP)" -N digits.vvp +CYCLES=1656 >run.log || { cat run.log; exit 1; }; \
	cat run.log; \
	grep -q '^PASS CORE' run.log; \
	grep -q '^PASS UART' run.log; \
	grep -q '^PASS ALL' run.log
