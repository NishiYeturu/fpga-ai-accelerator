# Standalone cocotb 2.x test for Icarus, from the verification folder.
SIM ?= icarus
TOPLEVEL_LANG = verilog
COCOTB_TOPLEVEL = basys3_mac
COCOTB_TEST_MODULES = test_basys3_mac
VERILOG_SOURCES = $(abspath ../rtl/mac.sv) $(abspath ../rtl/button_filter.sv) $(abspath ../rtl/basys3_mac.sv)
# Four stable cycles keep the test short. Vivado uses the 1,000,000-cycle default.
COMPILE_ARGS += -Pbasys3_mac.DEBOUNCE_CYCLES=4
include $(shell cocotb-config --makefiles)/Makefile.sim
