if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set top [lindex $argv 0]
if {$top ni {neon_llr_rate_fifo neon_bch256_locator}} {error "Unknown WP2 unit $top"}
set_param general.maxThreads 2
create_project -in_memory -part $part
read_verilog -sv [glob rtl/*.sv]
read_xdc vivado/group.xdc
synth_design -top $top -part $part -mode out_of_context
opt_design
create_pblock rate_slr3
resize_pblock [get_pblocks rate_slr3] -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
add_cells_to_pblock [get_pblocks rate_slr3] [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
set_property IS_SOFT 0 [get_pblocks rate_slr3]
set_clock_uncertainty -hold 0.050 [get_clocks compute]
place_design
phys_opt_design
route_design
phys_opt_design -hold_fix
set_clock_uncertainty -hold 0.000 [get_clocks compute]
write_checkpoint -force unit.dcp
report_timing_summary -max_paths 5 -file timing.rpt
report_utilization -file utilization.rpt
report_route_status -file route.rpt
report_drc -file drc.rpt
set regs [all_registers -clock [get_clocks compute]]
set out [open internal-paths.txt w]
foreach {kind name} {max setup min hold} {
    set path [get_timing_paths -from $regs -to $regs -delay_type $kind -max_paths 1 -nworst 1]
    puts $out "${name}_slack_ns [get_property SLACK $path]"
    puts $out "${name}_from [get_property STARTPOINT_PIN $path]"
    puts $out "${name}_to [get_property ENDPOINT_PIN $path]"
}
close $out
