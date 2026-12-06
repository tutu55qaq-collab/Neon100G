if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 1
set f [open parts.txt r]
set modules [split [string trim [read $f]] "\n"]
close $f
set rams [lsearch -all -inline $modules cyclic_memory_*]
set checks [lsearch -all -inline $modules cyclic_compute_*]
set f [open memory-count.txt r]
set expected_memory_parts [string trim [read $f]]
close $f
if {$expected_memory_parts<=0 || [llength $rams]!=$expected_memory_parts || [llength $checks]!=30} {error "Expected the complete 267-lane decomposition"}
set deps {rtl/qc_recycling_ram.sv rtl/qc_recycling_address.sv rtl/qc_recycling_checks.sv rtl/qc_min_sum_lane.sv rtl/qc_state38.sv}
if {[file exists rtl/qc267_joint_orbit.sv]} {lappend deps rtl/qc267_joint_orbit.sv}
if {[file exists rtl/qc267_min_merge.sv]} {lappend deps rtl/qc267_min_merge.sv}
if {[file exists rtl/qc_recycling_wide_ram.sv]} {lappend deps rtl/qc_recycling_wide_ram.sv}
if {[file exists rtl/qc_recycling_pair_ram.sv]} {
    lappend deps rtl/qc_recycling_pair_ram.sv
    set ranks {}
    foreach m $rams {
        set f [open rtl/$m.sv r]
        set pairs [regexp -all {neon_qc_recycling_pair_ram #} [read $f]]
        close $f
        lappend ranks [list $pairs $m]
    }
    set rams {}
    foreach entry [lsort -integer -decreasing -index 0 $ranks] {lappend rams [lindex $entry 1]}
}
set sample [lindex $argv 0]
set checkpoint_only [expr {$sample eq "--checkpoint-only"}]
if {$checkpoint_only} {set sample {}}
if {$sample ne {}} {
    if {$sample ni $modules} {error "Unknown physical partition $sample"}
    set rams [list $sample]
    set checks {}
}
foreach ram $rams check $checks {
    foreach m [list $ram $check] {
        if {$m eq "" || [file exists $m.dcp]} {continue}
        create_project -in_memory -part $part
        read_verilog -sv $deps
        read_verilog -sv rtl/$m.sv
        read_xdc vivado/internal-clock.xdc
        synth_design -part $part -mode out_of_context -top $m
        report_utilization -file $m.rpt
        write_checkpoint -force $m.writing.dcp
        file rename -force $m.writing.dcp $m.dcp
        close_project
    }
}
if {$sample ne {}} {exit}
create_project -in_memory -part $part
read_verilog -sv $deps
read_verilog -sv {rtl/cyclic_stubs.sv rtl/cyclic_shell.sv}
read_xdc vivado/internal-clock.xdc
synth_design -top neon_qc_recycling_inner -part $part -mode out_of_context -flatten_hierarchy none
if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX == 1}]]!=[llength $modules]} {error "Missing a physical partition before linking"}
foreach m $modules {read_checkpoint -cell part_$m $m.dcp}
if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX == 1}]]} {error "Incomplete inner decoder"}
report_utilization -file linked.rpt
opt_design
report_utilization -file optimized-utilization.rpt
report_utilization -hierarchical -hierarchical_depth 2 -file hierarchy.rpt
create_pblock inner_slr3
set region [get_pblocks inner_slr3]
resize_pblock $region -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
add_cells_to_pblock $region [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
set_property IS_SOFT 0 $region
write_checkpoint -force inner.dcp
if {$checkpoint_only} {exit}
set f [open optimized-utilization.rpt r]
set report [read $f]
close $f
if {![regexp {\| CLB LUTs[ *]*\|[ ]*([0-9,]+)} $report -> luts]} {error "Missing actual optimized LUT utilization"}
set luts [string map {, ""} $luts]
set bram [expr {[llength [get_cells -quiet -hier -filter {REF_NAME == RAMB36E2}]]+0.5*[llength [get_cells -quiet -hier -filter {REF_NAME == RAMB18E2}]]}]
set uram [llength [get_cells -quiet -hier -filter {REF_NAME =~ URAM288*}]]
set dsp [llength [get_cells -quiet -hier -filter {REF_NAME =~ DSP48*}]]
if {$luts>265000 || $bram>560 || $uram>280 || $dsp!=0} {
    set decision "inner alone exceeds complete receiver limit: LUT=$luts BRAM36=$bram URAM=$uram DSP=$dsp"
} else {
    set_clock_uncertainty -hold 0.050 [get_clocks compute]
    place_design
    phys_opt_design
    route_design
    phys_opt_design -hold_fix
    set_clock_uncertainty -hold 0.000 [get_clocks compute]
    write_checkpoint -force unit.dcp
    report_utilization -file utilization.rpt
    report_timing_summary -max_paths 5 -file timing.rpt
    report_route_status -file route.rpt
    report_drc -file drc.rpt
    set regs [all_registers -clock [get_clocks compute]]
    set f [open internal-paths.txt w]
    foreach {kind name} {max setup min hold} {
        set p [get_timing_paths -from $regs -to $regs -delay_type $kind -max_paths 1]
        puts $f "${name}_slack_ns [get_property SLACK $p]"
    }
    close $f
    set decision "routed"
}
set f [open decision.txt w]
puts $f $decision
close $f
