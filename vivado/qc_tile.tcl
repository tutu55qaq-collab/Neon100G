if {[version -short] ne "2019.1"} {error "Vivado 2019.1 required"}
set memory [lindex $argv 0]
set carry [lindex $argv 1]
if {$memory ni {0 1 2} || $carry ni {0 1}} {error "Invalid QC tile mapping"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 2
create_project -in_memory -part $part
read_verilog -sv [glob rtl/*.sv]
read_xdc vivado/group.xdc
synth_design -part $part -top neon_qc_local_tile -mode out_of_context -generic MEMORY=$memory -generic EXPLICIT_CARRY=$carry
report_utilization -file utilization.rpt
report_utilization -hierarchical -hierarchical_depth 3 -file hierarchy.rpt
write_checkpoint -force unit.dcp
