if {[version -short] ne "2019.1"} {error "Requires Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 2
if {![file exists cluster.dcp]} {
    create_project -in_memory -part $part
    read_verilog -sv [list rtl/qc_min_sum_lane.sv rtl/qc_state38.sv rtl/qc_fixed_compute.sv]
    read_xdc vivado/group.xdc
    synth_design -top neon_qc_fixed_check8 -part $part -mode out_of_context
    report_utilization -file cluster-utilization.rpt
    write_checkpoint -force cluster.dcp
    close_project
}
if {[lindex $argv 0] eq "cluster"} {exit 0}
create_project -in_memory -part $part
read_verilog -sv [list rtl/qc_fixed_state.sv rtl/qc_fixed_partition.sv]
read_xdc vivado/internal-clock.xdc
synth_design -top neon_qc_fixed_compute -part $part -mode out_of_context -flatten_hierarchy none
report_utilization -file shell-utilization.rpt
set clusters [get_property NAME [get_cells -hier -filter {IS_BLACKBOX == 1}]]
if {[llength $clusters]!=34} {error "Expected 34 arithmetic clusters"}
foreach name $clusters {
    set cell [get_cells -hier -filter [format {NAME == "%s"} $name]]
    if {[get_property IS_BLACKBOX $cell]} {read_checkpoint -cell $name cluster.dcp}
}
if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX == 1}]]} {error "Unresolved arithmetic cluster"}
report_utilization -file linked-utilization.rpt
opt_design
report_utilization -file optimized-utilization.rpt
create_pblock fixed_slr3
set region [get_pblocks fixed_slr3]
resize_pblock $region -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
add_cells_to_pblock $region [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
set_property IS_SOFT 0 $region
report_utilization -pblocks $region -file demand.rpt
set_clock_uncertainty -hold 0.050 [get_clocks compute]
place_design
phys_opt_design
route_design
phys_opt_design -hold_fix
set_clock_uncertainty -hold 0 [get_clocks compute]
write_checkpoint -force unit.dcp
report_utilization -file utilization.rpt
report_timing_summary -file timing.rpt
report_route_status -file route.rpt
report_drc -file drc.rpt
set regs [all_registers -clock [get_clocks compute]]
set f [open internal-paths.txt w]
foreach {type name} {max setup min hold} {
    set path [get_timing_paths -from $regs -to $regs -delay_type $type -max_paths 1 -nworst 1]
    puts $f "${name}_slack_ns [get_property SLACK $path]"
    puts $f "${name}_from [get_property STARTPOINT_PIN $path]"
    puts $f "${name}_to [get_property ENDPOINT_PIN $path]"
}
close $f
