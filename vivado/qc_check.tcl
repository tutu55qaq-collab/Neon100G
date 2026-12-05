if {[version -short] ne "2019.1"} {error "Vivado 2019.1 required"}
set lanes [lindex $argv 0]
set physical [lindex $argv 1]
set six_bit [expr {[lindex $argv 2] eq "sixbit"}]
set shared [expr {[lindex $argv 3] eq "shared"}]
set carry [expr {[lindex $argv 3] eq "selected" ? 3 : [lindex $argv 3] eq "magnitude" ? 2 : [lindex $argv 3] eq "carry"}]
if {$lanes ni {1 8} || $physical ni {synth ooc}} {error "Unknown check array target"}
set_param general.maxThreads 2
set device xcvu13p-flga2577-2-i
create_project -in_memory -part $device
read_verilog -sv [glob rtl/*.sv]
read_xdc vivado/group.xdc
synth_design -top neon_qc_check_array -part $device -mode out_of_context -generic [list LANES=$lanes SIX_BIT=$six_bit SHARED_SIGNED=$shared EXPLICIT_CARRY=$carry]
if {$physical eq "synth"} {
    report_utilization -file utilization.rpt
    report_utilization -hierarchical -hierarchical_depth 3 -file hierarchy.rpt
    write_checkpoint -force unit.dcp
} else {
    opt_design
    create_pblock qc_slr3
    resize_pblock [get_pblocks qc_slr3] -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
    add_cells_to_pblock [get_pblocks qc_slr3] [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
    set_property IS_SOFT 0 [get_pblocks qc_slr3]
    set_clock_uncertainty -hold 0.050 [get_clocks compute]
    place_design
    phys_opt_design
    route_design
    phys_opt_design -hold_fix
    set_clock_uncertainty -hold 0.000 [get_clocks compute]
    write_checkpoint -force unit.dcp
    report_utilization -file utilization.rpt
    report_utilization -hierarchical -hierarchical_depth 3 -file hierarchy.rpt
    report_timing_summary -file timing.rpt
    report_route_status -file route.rpt
    report_drc -file drc.rpt
    set regs [all_registers -clock [get_clocks compute]]
    set fd [open internal.txt w]
    foreach {kind label} {max setup min hold} {
        set path [get_timing_paths -from $regs -to $regs -delay_type $kind -max_paths 1]
        puts $fd "$label [get_property SLACK $path] [get_property STARTPOINT_PIN $path] [get_property ENDPOINT_PIN $path]"
    }
    close $fd
}
