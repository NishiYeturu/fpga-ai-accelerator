set_param general.maxThreads 2
if {$argc != 1} {error "Supply the path of post_synth.dcp"}
if {[file exists dsp.rpt] || [file exists cells.txt]} {error "Use a fresh directory"}
open_checkpoint [lindex $argv 0]
set fp [open cells.txt w]
foreach cell [get_cells -hierarchical -filter {IS_PRIMITIVE == 1}] {
    set type [get_property REF_NAME $cell]
    set cfg "-"
    if {[string match LUT* $type] || [string match FD* $type] || [string match SRL* $type]} { set cfg [get_property INIT $cell] }
    if {$type == "DSP48E1" || [string match RAM* $type]} {report_property $cell -file ./dsp.rpt -append}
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
exit
