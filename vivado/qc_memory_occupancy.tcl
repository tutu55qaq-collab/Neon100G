if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 1
create_project -in_memory -part $part
read_verilog -sv rtl/occupancy.sv
read_xdc vivado/internal-clock.xdc
synth_design -top neon_qc_memory_occupancy -part $part -mode out_of_context -flatten_hierarchy none
set names [lsort [get_property NAME [get_cells -hier -filter {IS_BLACKBOX == 1}]]]
if {$names ne {channel posterior}} {error "Expected both physical storage partitions: $names"}
foreach name $names {read_checkpoint -cell $name ${name}.dcp}
if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX == 1}]]} {error "Unresolved physical memory partition"}
opt_design
create_pblock memory_slr3
set region [get_pblocks memory_slr3]
resize_pblock $region -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
add_cells_to_pblock $region [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
set_property IS_SOFT 0 $region
report_utilization -file optimized-utilization.rpt
report_utilization -hierarchical -hierarchical_depth 2 -file hierarchy.rpt
report_utilization -pblocks $region -file demand.rpt
write_checkpoint -force memory.dcp
place_design
report_utilization -file placed-utilization.rpt
