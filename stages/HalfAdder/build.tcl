# Source-only board build. Invoke from a fresh Vivado process.
set root [file dirname [file normalize [info script]]]
set out [file join $root "build_[clock format [clock seconds] -format %Y%m%d_%H%M%S]"]
if {[file exists $out]} {error "Build directory already exists"}
file mkdir $out
cd $out
read_verilog -sv [file join $root rtl half_adder.sv]
read_xdc [file join $root constraints basys3.xdc]
synth_design -top half_adder -part xc7a35tcpg236-1
opt_design
place_design
route_design
report_io -file pins.rpt
write_bitstream half_adder.bit
exit
