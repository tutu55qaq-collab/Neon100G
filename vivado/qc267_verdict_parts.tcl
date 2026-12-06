if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 2
set leaves {neon_qc267_bch_pick32 neon_qc267_hard_slice32 neon_qc267_syndrome neon_qc_outer_probe}
set leaf_files {neon_qc267_bch_pick32 neon_qc267_hard_slice32 qc267_syndrome qc_outer_probe}
set top neon_qc267_verdict
if {[lindex $argv 0] ne "resume"} {
foreach top $leaves source $leaf_files {
    create_project -in_memory -part $part
    read_verilog -sv rtl/$source.sv
    if {[string match "*syndrome" $top] || [string match "*probe" $top]} {read_xdc vivado/internal-clock.xdc}
    synth_design -top $top -part $part -mode out_of_context -max_dsp 0
    report_utilization -file $top.rpt
    write_edif -force $top.edf
    write_checkpoint -force $top.dcp
    close_project
}
set top neon_qc267_verdict
create_project -in_memory -part $part
read_verilog -sv {rtl/qc267_control.sv rtl/verdict_stubs.sv rtl/terminal_verdict_parts.sv}
read_xdc vivado/internal-clock.xdc
synth_design -top $top -part $part -mode out_of_context -flatten_hierarchy none -max_dsp 0
set black [get_cells -hier -filter {IS_BLACKBOX}]
if {[llength $black]!=356} {error "Expected 96 BCH selectors, 256 QC selectors, three BCH probes and one QC syndrome"}
set listing [open verdict-instances.txt w]
foreach cell $black {puts $listing "[get_property NAME $cell] [get_property REF_NAME $cell]"}
close $listing
write_edif -force verdict-shell.edf
write_checkpoint -force verdict-shell.dcp
close_project
}
# Vivado 2019.1 locates the EDIF top by its file basename.
file copy -force verdict-shell.edf $top.edf
if {[catch {
    create_project -in_memory -part $part
    read_edif $top.edf
    foreach leaf $leaves {read_edif $leaf.edf}
    link_design -top $top -part $part -mode out_of_context
} reason]} {
    puts "EDIF linking returned $reason; resolving the saved native shell by instance"
    catch {close_project}
    open_checkpoint verdict-shell.dcp
}
if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX}]]} {
    # Some releases keep EDIF black boxes in a separate reference library.
    # Resolve those instances with the exact same synthesized leaf DCPs.
    foreach cell [get_cells -hier -filter {IS_BLACKBOX}] {
        set ref [get_property REF_NAME $cell]
        if {[lsearch -exact $leaves $ref]<0} {error "Unexpected verdict cell $ref"}
        read_checkpoint -cell $cell $ref.dcp
    }
}
if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX}]]} {error "Unresolved terminal verdict"}
read_xdc vivado/internal-clock.xdc
report_utilization -file $top.rpt
report_utilization -hierarchical -hierarchical_depth 2 -file verdict-hierarchy.rpt
write_checkpoint -force $top.dcp
