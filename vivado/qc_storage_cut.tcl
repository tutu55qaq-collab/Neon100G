if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 1
create_project -in_memory -part $part
read_verilog -sv [glob rtl/*.sv]
read_xdc vivado/group.xdc
set mode [lindex $argv 0]
set top [expr {$mode in {word8 word8-strided} ? "neon_qc_batch_word" : "neon_qc_storage_cut"}]
set options {}
if {$mode eq "word8-strided"} {set options [list -generic STRIDED=1]}
synth_design -top $top -part $part -mode out_of_context {*}$options
report_utilization -file utilization.rpt
report_utilization -hierarchical -hierarchical_depth 2 -file hierarchy.rpt
write_checkpoint -force storage.dcp
