# Run in a fresh Vivado process. Optional argument sets the output parent.
set root [file dirname [file normalize [info script]]]
set parent $root
if {$argc > 0} {set parent [file normalize [lindex $argv 0]]}
set out [file join $parent "build_[clock format [clock seconds] -format %Y%m%d_%H%M%S]"]
if {[file exists $out]} {error "Output path already exists"}
file mkdir $out
set_param general.maxThreads 3
cd $out
foreach {name words} {weights.mem 608 biases.mem 44 fault_weights.mem 608 fault_biases.mem 44} {
    file copy [file join $root $name] $out
    set fp [open $name r]
    set data [read $fp]
    close $fp
    if {[llength $data] != $words} {error "Check word count in $name"}
}
read_verilog -sv [glob [file join $root rtl *.sv]]
read_xdc [file join $root constraints basys3_scope.xdc]
synth_design -top basys3_scope -part xc7a35tcpg236-1
foreach p [get_ports] {
    if {[get_property PACKAGE_PIN $p] eq ""} {error "No pin assigned on $p"}
    if {[get_property IOSTANDARD $p] ne "LVCMOS33"} {error "Check voltage on $p"}
}
if {[llength [get_ports]] != 23} {error "Board ports mismatch"}
if {[llength [get_cells -hierarchical -filter {REF_NAME == DSP48E1}]] < 16} {error "Check the mesh"}
if {[llength [get_cells -hierarchical -filter {REF_NAME == XADC}]] != 1} {error "Missing XADC"}
if {[llength [get_cells -hierarchical -filter {REF_NAME == RAMB36E1}]] < 2} {error "Check both neural network ROMs"}
if {[llength [get_cells -hierarchical -filter {REF_NAME == RAMB18E1}]] < 1} {error "Check capture BRAM"}
write_checkpoint post_synth.dcp
opt_design
place_design
route_design
report_timing_summary -file timing.rpt
report_route_status -file routes.rpt
report_utilization -file utilization.rpt
report_drc -file drc.rpt
report_io -file pins.rpt
foreach kind {max min} {
    set path [get_timing_paths -delay_type $kind -max_paths 1]
    if {[llength $path] == 0 || [get_property SLACK $path] < 0} {error "Review $kind timing"}
}
write_checkpoint routed.dcp
write_bitstream basys3_ai.bit
puts "Saved build in $out"
exit
