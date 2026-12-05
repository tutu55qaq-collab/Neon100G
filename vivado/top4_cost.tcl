if {[version -short] ne "2019.1"} {error "Vivado 2019.1 required"}
set width [lindex $argv 0]
if {$width ni {0 4 5 6}} {error "Unsupported number of weak coordinates"}
set_param general.maxThreads 1
set device xcvu13p-flga2577-2-i
create_project -in_memory -part $device
read_verilog -sv [glob rtl/*.sv]
read_xdc vivado/group.xdc
if {$width==0} {
    synth_design -top neon_tpc_hard_component -part $device -mode out_of_context
} else {
    synth_design -top neon_top4_component -part $device -mode out_of_context -generic WEAK=$width
}
report_utilization -file util.rpt
report_utilization -hierarchical -hierarchical_depth 3 -file hierarchy.rpt
write_checkpoint -force synth.dcp
