# From this directory, run make with cocotb 2.x and Icarus Verilog.
SIM ?= icarus
TOPLEVEL_LANG = verilog
COCOTB_TOPLEVEL = basys3_grid
COCOTB_TEST_MODULES = test_basys3_grid
VERILOG_SOURCES = $(sort $(wildcard $(abspath ../rtl)/*.sv))

# Keep the 100 MHz clock and speed up both serial endpoints for simulation.
export CLKS_PER_BIT := 16
COMPILE_ARGS += -P$(COCOTB_TOPLEVEL).CLKS_PER_BIT=$(CLKS_PER_BIT)
include $(shell cocotb-config --makefiles)/Makefile.sim
