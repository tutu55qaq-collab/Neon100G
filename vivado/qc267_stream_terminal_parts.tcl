if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 2
proc begin_ooc {part top sources flatten} {
    create_project -in_memory -part $part
    read_verilog -sv $sources
    read_xdc vivado/internal-clock.xdc
    synth_design -top $top -part $part -mode out_of_context -flatten_hierarchy $flatten -max_dsp 0
}
proc save_resolved {top} {
    if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX}]]} {error "Unresolved cells under $top"}
    report_utilization -file $top.rpt
    write_checkpoint -force $top.partial.dcp
    file rename -force $top.partial.dcp $top.dcp
    close_project
}
set f [open bch-parts.txt r]
set groups [split [string trim [read $f]] "\n"]
close $f
foreach g $groups {
    if {[file exists $g.dcp]} {continue}
    begin_ooc $part $g [list rtl/qc267_tile_ingress.sv rtl/$g.sv] rebuilt
    save_resolved $g
}
set banks neon_qc267_bch_banks
if {![file exists $banks.dcp]} {
    begin_ooc $part $banks {rtl/qc267_bch_column_stubs.sv rtl/qc267_bch_shell.sv} none
    if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX}]]!=[llength $groups]} {error "Missing physical columns"}
    foreach g $groups {
        regexp {_([0-9]+)$} $g -> n
        read_checkpoint -cell part$n $g.dcp
    }
    save_resolved $banks
}
set parity neon_qc267_stream_checks
if {![file exists $parity.dcp]} {
    begin_ooc $part $parity {rtl/qc267_tile_ingress.sv rtl/qc267_stream_checks.sv} rebuilt
    save_resolved $parity
}
set top neon_qc267_final_signs
begin_ooc $part $top {rtl/qc267_control.sv rtl/qc267_stream_stop.sv rtl/qc_outer_probe.sv rtl/qc267_stream_bch.sv rtl/qc267_stream_stubs.sv rtl/qc267_final_signs.sv} none
if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX}]]!=2} {error "Missing physical parity or BCH words"}
read_checkpoint -cell gather $banks.dcp
read_checkpoint -cell parity $parity.dcp
report_utilization -hierarchical -hierarchical_depth 3 -file stream-terminal-hierarchy.rpt
save_resolved $top
