# Source-only board build. Invoke from a fresh Vivado process.
set root [file dirname [file normalize [info script]]]
set out [file join $root "build_[clock format [clock seconds] -format %Y%m%d_%H%M%S]"]
if {[file exists $out]} {error "Build directory already exists"}
file mkdir $out
cd $out
set_param general.maxThreads 2
read_verilog -sv $root/source/multiplier.sv
read_xdc $root/source/basys3_multiplier.xdc
synth_design -top multiplier -part xc7a35tcpg236-1
if {[llength [get_ports]] != 32} { error "expected 32 I/O" }
foreach port [get_ports] {
    if {[get_property PACKAGE_PIN $port] eq ""} {error "pin missing: $port"}
    if {[get_property IOSTANDARD $port] ne "LVCMOS33"} {error "IO standard: $port"}
}
opt_design
place_design
route_design
report_io -file pin_report.rpt
report_utilization -file utilization.rpt
report_route_status -file route.rpt
write_bitstream ./multiplier.bit
puts "PASS: routed multiplier and wrote test bitstream"
exit
