# Run make from this folder with Icarus Verilog and cocotb 2.x available.
SIM ?= icarus
TOPLEVEL_LANG = verilog
COCOTB_TOPLEVEL = basys3_uart
COCOTB_TEST_MODULES = test_basys3_uart
VERILOG_SOURCES = $(sort $(wildcard $(abspath ../rtl)/*.sv))
include $(shell cocotb-config --makefiles)/Makefile.sim
