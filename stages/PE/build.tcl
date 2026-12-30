# Source-only board build. Invoke from a fresh Vivado process.
set root [file dirname [file normalize [info script]]]
set out [file join $root "build_[clock format [clock seconds] -format %Y%m%d_%H%M%S]"]
if {[file exists $out]} {error "Build directory already exists"}
file mkdir $out
cd $out
# Run in the extracted project folder via Vivado in batch mode.
# No JTAG device is opened or modified.
set_param general.maxThreads 2
read_verilog -sv [glob [file join $root rtl *.sv]]
read_xdc $root/constraints/basys3_pe_row.xdc
synth_design -top basys3_pe_row -part xc7a35tcpg236-1
if {[llength [get_ports]] != 37} {error "Incorrect number of board ports"}
foreach p [get_ports] {
    if {[get_property PACKAGE_PIN $p] eq ""} {error "Missing pin $p"}
    if {[get_property IOSTANDARD $p] ne "LVCMOS33"} {error "Check I/O voltage for $p"}
}
set regs [get_cells -hierarchical -filter {ASYNC_REG == TRUE}]
puts "Synchronizer registers: [llength $regs]"
write_verilog -mode funcsim ./test_netlist.v
if {[catch {
set fp [open ./cells.txt w]
foreach cell [get_cells -hierarchical -filter {IS_PRIMITIVE == 1}] {
    set type [get_property REF_NAME $cell]
    set cfg "-"
    if {[string match LUT* $type] || [string match FD* $type]} { set cfg [get_property INIT $cell] }
    if {$type == "DSP48E1"} {report_property $cell -file ./dsp.rpt -append}
    set row [list $type $cfg [get_property NAME $cell]]
    foreach pin [get_pins -of_objects $cell] {
        set net [get_nets -quiet -segments -top_net_of_hierarchical_group -of_objects $pin]
        if {![llength $net]} {continue}
        set s [get_property NAME [lindex $net 0]]
        lappend row "[get_property REF_PIN_NAME $pin]=$s"
    }
    puts $fp [join $row " "]
}
close $fp
} why]} {puts "Unable to export debug graph: $why"}
opt_design
place_design
route_design
report_io -file ./pins.rpt
report_utilization -file ./util.rpt
report_timing_summary -file ./timing.rpt
report_route_status -file ./routes.rpt
write_bitstream ./basys3_pe_row.bit
exit

