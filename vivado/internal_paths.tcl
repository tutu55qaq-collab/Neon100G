if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
open_checkpoint group_routed.dcp
set clk [get_clocks compute]
set regs [all_registers -clock $clk]
if {![llength $regs]} {error "No sequential compute endpoints"}
set out [open internal-paths.txt w]
puts $out "design [get_property NAME [current_design]]"
puts $out "clock_period_ns [get_property PERIOD $clk]"
foreach {kind name} {max setup min hold} {
    set path [get_timing_paths -quiet -from $regs -to $regs -delay_type $kind -max_paths 1 -nworst 1]
    if {[llength $path] != 1} {error "Missing internal $name path"}
    puts $out "${name}_slack_ns [get_property SLACK $path]"
    puts $out "${name}_from [get_property STARTPOINT_PIN $path]"
    puts $out "${name}_to [get_property ENDPOINT_PIN $path]"
}
foreach region [get_slrs] {
    set name [get_property NAME $region]
    set caps {}
    foreach {pattern multiplier} {SLICE_* 8 DSP48E2_* 1 URAM288_* 1 RAMB36_* 1} {
        set count [llength [get_sites -of_objects $region -filter "NAME =~ $pattern"]]
        if {$count == 0} {error "No sites of type $pattern in $name"}
        lappend caps [expr {$count*$multiplier}]
    }
    puts $out "capacity_${name}_lut_dsp_uram_bram [join $caps { }]"
}
close $out
report_utilization -hierarchical -hierarchical_depth 2 -file hierarchy.rpt
