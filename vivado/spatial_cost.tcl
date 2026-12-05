if {[version -short] ne "2019.1"} {error "Vivado 2019.1 required"}
set weak [lindex $argv 0]
if {$weak ni {3 5 6}} {error "Unsupported Chase schedule"}
set_param general.maxThreads 2
create_project -in_memory -part xcvu13p-flga2577-2-i
read_verilog -sv [glob rtl/*.sv]
read_xdc vivado/group.xdc
synth_design -top neon_spatial_chase -part xcvu13p-flga2577-2-i -mode out_of_context -generic WEAK=$weak
report_utilization -file spatial-util.rpt
report_utilization -hierarchical -hierarchical_depth 2 -file spatial-hierarchy.rpt
write_checkpoint -force spatial-synth.dcp
