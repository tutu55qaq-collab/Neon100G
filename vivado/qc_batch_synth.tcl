if {[version -short] ne "2019.1"} {error "Requires Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 2
create_project -in_memory -part $part
read_verilog -sv [list rtl/qc_min_sum_lane.sv rtl/qc_wide_post.sv rtl/qc_batch_partition.sv rtl/qc_batch_update.sv]
if {[file exists rtl/qc_state38.sv]} {read_verilog -sv rtl/qc_state38.sv}
read_xdc vivado/group.xdc
set config [list WORDS=33]
if {[lindex $argv 0] eq "strided"} {lappend config STRIDED=1}
if {[lindex $argv 1] eq "1"} {lappend config STATE38=1}
synth_design -top neon_qc_batch_update -part $part -mode out_of_context -generic $config -flatten_hierarchy none
report_utilization -file bank-shell.rpt
set words [get_property NAME [get_cells -hier -filter {IS_BLACKBOX == 1}]]
if {[llength $words] != 33} {error "Expected 33 complete word data paths, got [llength $words]"}
foreach name $words {
    set cell [get_cells -hier -filter [format {NAME == "%s"} $name]]
    if {[get_property IS_BLACKBOX $cell]} {read_checkpoint -cell $name word.dcp}
}
if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX == 1}]]} {error "Unconnected submodule in batch engine"}
report_utilization -file linked-utilization.rpt
report_utilization -hierarchical -hierarchical_depth 2 -file linked-hierarchy.rpt
write_checkpoint -force linked.dcp
opt_design
create_pblock batch_slr3
resize_pblock [get_pblocks batch_slr3] -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
add_cells_to_pblock [get_pblocks batch_slr3] [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
set_property IS_SOFT 0 [get_pblocks batch_slr3]
report_utilization -file optimized-utilization.rpt
report_utilization -pblocks [get_pblocks batch_slr3] -file pblock-demand.rpt
if {[lindex $argv 2] eq "1"} {
    set fd [open optimized-utilization.rpt r];set report [read $fd];close $fd
    if {![regexp -line {^\|\s*CLB LUTs\*?\s*\|\s*([0-9,]+)} $report _ used]} {error "Missing optimized LUT usage"}
    set used [string map {, {}} $used]
    if {$used>265000} {
        set fd [open resource-gate.txt w]
        puts $fd "optimized_compute_luts $used";puts $fd "full_wp2_limit 265000";puts $fd "placement_started 0"
        close $fd;exit 0
    }
}
set_clock_uncertainty -hold 0.050 [get_clocks compute]
place_design
phys_opt_design
route_design
phys_opt_design -hold_fix
set_clock_uncertainty -hold 0.000 [get_clocks compute]
write_checkpoint -force unit.dcp
report_utilization -file utilization.rpt
report_route_status -file route.rpt
report_timing_summary -file timing.rpt
