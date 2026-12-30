# From this directory, run make with cocotb 2.x and Icarus Verilog.
SIM ?= icarus
TOPLEVEL_LANG = verilog
COCOTB_TOPLEVEL = basys3_grid
COCOTB_TEST_MODULES = test_basys3_grid
VERILOG_SOURCES = $(sort $(wildcard $(abspath ../rtl)/*.sv))

# Match the 1 Mbaud bitstream. Use make CLKS_PER_BIT=16 for a shorter test.
export CLKS_PER_BIT := 100
COMPILE_ARGS += -P$(COCOTB_TOPLEVEL).CLKS_PER_BIT=$(CLKS_PER_BIT)
export GAP_CYCLES := 888832
COMPILE_ARGS += -P$(COCOTB_TOPLEVEL).GAP_CYCLES=$(GAP_CYCLES)
include $(shell cocotb-config --makefiles)/Makefile.sim

