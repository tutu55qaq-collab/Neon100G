if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 1
set parts [lindex $argv 0]
for {set i 0} {$i<$parts} {incr i} {
    if {[file exists segment$i.dcp]} {continue}
    create_project -in_memory -part $part
    read_verilog -sv rtl/segment$i.sv
    read_xdc vivado/internal-clock.xdc
    synth_design -top neon_phase_segment_$i -part $part -mode out_of_context
    report_utilization -file segment$i.rpt
    write_checkpoint -force segment$i.writing.dcp
    file rename -force segment$i.writing.dcp segment$i.dcp
    close_project
}
create_project -in_memory -part $part
read_verilog -sv rtl/phase_shell.sv
read_xdc vivado/internal-clock.xdc
synth_design -top neon_phase_combined -part $part -mode out_of_context -flatten_hierarchy none
if {[llength [get_cells -hier -filter {IS_BLACKBOX == 1}]]!=$parts} {error "Unexpected number of physical segments"}
for {set i 0} {$i<$parts} {incr i} {read_checkpoint -cell block$i segment$i.dcp}
if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX == 1}]]} {error "Incomplete combined storage netlist"}
report_utilization -file linked.rpt
opt_design
report_utilization -file utilization.rpt
report_utilization -hierarchical -hierarchical_depth 2 -file hierarchy.rpt
write_checkpoint -force storage.dcp
