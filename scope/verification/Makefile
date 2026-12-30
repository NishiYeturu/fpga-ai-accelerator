# Linux/WSL with Python >=3.10 and Icarus Verilog. No board required.
PYTHON ?= python3
IVERILOG ?= iverilog
VVP ?= vvp
.PHONY: test
test:
	@set -eu; \
	src=$$(pwd); scratch=$$(mktemp -d "$${TMPDIR:-/tmp}/scope-XXXXXXXX"); \
	echo "Simulation directory $$scratch"; \
	cp ../weights.mem ../biases.mem ../fault_weights.mem ../fault_biases.mem "$$scratch/"; \
	cd "$$scratch"; \
	"$(PYTHON)" -B "$$src/vectors.py"; \
	"$(IVERILOG)" -g2012 $(BAUD) -s tb -o scope.vvp \
	    "$$src/../rtl/basys3_scope.sv" "$$src/../rtl/digit_engine.sv" \
	    "$$src/../rtl/grid4.sv" "$$src/../rtl/pe.sv" "$$src/../rtl/mac.sv" \
	    "$$src/../rtl/uart_rx.sv" "$$src/../rtl/uart_tx.sv" "$$src/tb.sv"; \
	"$(VVP)" -N scope.vvp >run.log || { cat run.log; exit 1; }; \
	cat run.log; grep -q '^PASS SCOPE' run.log
