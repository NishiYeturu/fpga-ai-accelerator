# Run from verification/ in your WSL cocotb 2.x environment.
#   make                    -- full 32-bit sums inside the array
#   make DUT=basys3_array   -- board buttons, switches and LED display
SIM ?= icarus
DUT ?= systolic_array
TOPLEVEL_LANG = verilog
COCOTB_TOPLEVEL = $(DUT)
COCOTB_TEST_MODULES = test_$(DUT)
SIM_BUILD = sim_build/$(DUT)
VERILOG_SOURCES = $(sort $(wildcard $(abspath ../rtl)/*.sv))
ifeq ($(DUT),basys3_array)
# Shorten the debounce window only for simulation.
COMPILE_ARGS += -Pbasys3_array.DEBOUNCE_CYCLES=4
endif
include $(shell cocotb-config --makefiles)/Makefile.sim
