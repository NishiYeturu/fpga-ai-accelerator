# Run make here with cocotb 2.x and Icarus Verilog.
SIM ?= icarus
TOPLEVEL_LANG = verilog
COCOTB_TOPLEVEL = basys3_link
COCOTB_TEST_MODULES = test_basys3_link
VERILOG_SOURCES = $(sort $(wildcard $(abspath ../rtl)/*.sv))

# Keep the board clock at 100 MHz. Speed up both UART endpoints in simulation.
export CLKS_PER_BIT := 16
COMPILE_ARGS += -P$(COCOTB_TOPLEVEL).CLKS_PER_BIT=$(CLKS_PER_BIT)
include $(shell cocotb-config --makefiles)/Makefile.sim
