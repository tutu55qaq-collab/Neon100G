if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 1
proc synth_part {part top sources} {
    if {[file exists $top.dcp]} {return}
    create_project -in_memory -part $part
    read_verilog -sv $sources
    read_xdc vivado/internal-clock.xdc
    synth_design -top $top -part $part -mode out_of_context -max_dsp 0
    report_utilization -file $top.rpt
    write_checkpoint -force $top.partial.dcp
    file rename -force $top.partial.dcp $top.dcp
    close_project
}
synth_part $part neon_qc267_verdict {rtl/qc267_control.sv rtl/qc267_syndrome.sv rtl/qc_outer_probe.sv rtl/terminal_verdict.sv}
set f [open terminal-parts.txt r]
set groups [split [string trim [read $f]] "\n"]
close $f
foreach group $groups {synth_part $part $group [list rtl/qc267_sign_column.sv rtl/$group.sv]}
create_project -in_memory -part $part
read_verilog -sv {rtl/terminal_stubs.sv rtl/terminal_parent.sv}
read_xdc vivado/internal-clock.xdc
synth_design -top neon_qc267_final_signs -part $part -mode out_of_context -flatten_hierarchy none -max_dsp 0
if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX}]]!=33} {error "Missing frozen terminal units"}
read_checkpoint -cell checks neon_qc267_verdict.dcp
for {set i 0} {$i<32} {incr i} {read_checkpoint -cell part[expr {8*$i}] [lindex $groups $i].dcp}
if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX}]]} {error "Unresolved terminal cells"}
report_utilization -file neon_qc267_final_signs.rpt
report_utilization -hierarchical -hierarchical_depth 2 -file terminal-hierarchy.rpt
write_checkpoint -force neon_qc267_final_signs.dcp
