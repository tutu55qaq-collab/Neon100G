if {[version -short] ne "2019.1"} {error "Requires Vivado 2019.1"}
set_param general.maxThreads 2
open_checkpoint partition.dcp
if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX == 1}]]} {error "Partition still has black boxes"}
opt_design
create_pblock qc_partition_slr3
set region [get_pblocks qc_partition_slr3]
resize_pblock $region -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
add_cells_to_pblock $region [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
set_property IS_SOFT 0 $region
report_utilization -file optimized-utilization.rpt
report_utilization -hierarchical -hierarchical_depth 3 -file optimized-hierarchy.rpt
report_utilization -pblocks $region -file pblock-demand.rpt
set_clock_uncertainty -hold 0.050 [get_clocks compute]
place_design
phys_opt_design
route_design
phys_opt_design -hold_fix
set_clock_uncertainty -hold 0 [get_clocks compute]
report_route_status -file route.rpt
report_timing_summary -file timing.rpt
report_utilization -file utilization.rpt
write_checkpoint -force unit.dcp
