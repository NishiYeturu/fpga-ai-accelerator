# Start in a fresh Vivado process. No hardware target is opened.
set root [file dirname [file normalize [info script]]]
set out [file join $root "build_[clock format [clock seconds] -format %Y%m%d_%H%M%S]"]
if {[file exists $out]} {error "Output directory already exists: $out"}
file mkdir $out
set_param general.maxThreads 2
read_verilog -sv [glob [file join $root rtl *.sv]]
read_xdc [file join $root constraints basys3_grid.xdc]
synth_design -top basys3_grid -part xc7a35tcpg236-1
opt_design
place_design
route_design
report_utilization -file [file join $out utilization.rpt]
report_route_status -file [file join $out routing.rpt]
report_timing_summary -file [file join $out timing.rpt]
foreach kind {max min} {
    set worst [get_timing_paths -delay_type $kind -max_paths 1]
    if {[llength $worst] == 0 || [get_property SLACK $worst] < 0} {
        error "Review the timing report before generating a bitstream."
    }
}
write_bitstream [file join $out basys3_grid_1m.bit]
puts "Saved build in $out"

