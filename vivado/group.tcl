if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set top [lindex $argv 0]
set mixed [expr {$top in {neon_td7_hard_group neon_fde12_group neon_fde14_group}}]
if {!$mixed && $top ni {neon_td7_group neon_fde32_group}} {error "Unknown group $top"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 3
create_project -in_memory -part $part
read_verilog -sv [glob rtl/*.sv]
read_xdc group.xdc
synth_design -top $top -part $part -mode out_of_context -flatten_hierarchy rebuilt
opt_design
if {$mixed} {set_clock_uncertainty -hold 0.050 [get_clocks compute]}
create_pblock group_slr3
resize_pblock [get_pblocks group_slr3] -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
set logic [get_cells -quiet -hier -filter {IS_PRIMITIVE && (REF_NAME =~ FD* || REF_NAME =~ DSP* || REF_NAME =~ LUT* || REF_NAME =~ SRL* || REF_NAME =~ CARRY* || REF_NAME =~ MUXF*)}]
if {![llength $logic]} {error "Empty compute group"}
add_cells_to_pblock [get_pblocks group_slr3] $logic
set_property IS_SOFT 0 [get_pblocks group_slr3]
place_design
phys_opt_design
route_design
if {$mixed} {
    phys_opt_design -hold_fix
    # Restore the original interface specification for the comparable routed checkpoint.
    set_clock_uncertainty -hold 0.000 [get_clocks compute]
}
write_checkpoint -force group_routed.dcp
report_timing_summary -max_paths 5 -file timing.rpt
report_utilization -file utilization.rpt
report_route_status -file route.rpt
report_drc -file drc.rpt
puts "NEON_ROUTED $top"
