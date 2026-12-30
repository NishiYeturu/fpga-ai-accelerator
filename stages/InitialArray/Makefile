SIM ?= icarus
DUT ?= systolic_array
TOPLEVEL_LANG = verilog
COCOTB_TOPLEVEL = $(DUT)
COCOTB_TEST_MODULES = test_$(DUT)
VERILOG_SOURCES = $(abspath ../Array2x2/rtl/mac.sv ../Array2x2/rtl/pe.sv systolic_array.sv)
include $(shell cocotb-config --makefiles)/Makefile.sim
