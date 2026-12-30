# From verification/ in the original WSL cocotb environment:
#   make                        -- full 32-bit PE sums
#   make DUT=basys3_pe_row      -- manual switches, buttons and LEDs
SIM ?= icarus
DUT ?= pe_row
TOPLEVEL_LANG = verilog
COCOTB_TOPLEVEL = $(DUT)
COCOTB_TEST_MODULES = test_$(DUT)
SIM_BUILD = sim_build/$(DUT)
VERILOG_SOURCES = $(sort $(wildcard $(abspath ../rtl)/*.sv))
ifeq ($(DUT),basys3_pe_row)
COMPILE_ARGS += -Pbasys3_pe_row.DEBOUNCE_CYCLES=4
endif
include $(shell cocotb-config --makefiles)/Makefile.sim
