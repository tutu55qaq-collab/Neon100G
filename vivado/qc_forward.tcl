if {[version -short] ne "2019.1"} {error "Vivado 2019.1 required"}
set part xcvu13p-flga2577-2-i
set threads 2
if {[llength $argv]>2} {set threads [lindex $argv 2]}
if {$threads ni {1 2}} {error "Use one or two synthesis threads"}
set_param general.maxThreads $threads
create_project -in_memory -part $part
read_verilog -sv [glob rtl/*.sv]
read_xdc vivado/group.xdc
set post [lindex $argv 0]
set messages [lindex $argv 1]
if {$post ni {0 1 2} || $messages ni {1 2}} {error "Invalid QC SRAM mapping"}
synth_design -part $part -top neon_qc_forward_fixed -mode out_of_context -generic POST_MEM=$post -generic MSG_MEM=$messages
report_utilization -file utilization.rpt
report_utilization -hierarchical -hierarchical_depth 3 -file hierarchy.rpt
write_checkpoint -force unit.dcp
