if {[version -short] ne "2019.1"} {error "Requires Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 2
set hierarchical [expr {[lindex $argv 0] in {strict-hierarchical link-hierarchical link-sixbit}}]
set link_banks [expr {[lindex $argv 0] in {link-hierarchical link-sixbit}}]
set sixbit [expr {[lindex $argv 0] eq "link-sixbit"}]
set rx_extra {}
set narrow_extra {}
set wide_extra {}
if {[llength $argv]>=5} {
    lassign [lrange $argv 1 4] period priority balance scatter
    set rx_extra [list HELPER_PERIOD=$period OLDEST_HELPER=$priority BALANCE_WORK=$balance]
    set narrow_extra [list OLDEST_READY=$priority]
    if {$scatter} {
        lappend rx_extra SCATTER_HELPER=1
        lappend narrow_extra SCATTER_CHANNEL=1
    }
    set decision_mode [lindex $argv 5]
    if {$decision_mode in {1 2}} {
        lappend rx_extra FOLD_HELPER=$decision_mode
        lappend narrow_extra FOLD_HARD=$decision_mode
    }
    set main_mode [lindex $argv 6]
    if {$main_mode in {1 3}} {
        lappend rx_extra FOLD_MAIN=$main_mode
        lappend wide_extra FOLD_HARD=$main_mode
    }
    if {[lindex $argv 7] eq "1"} {lappend rx_extra MAIN_QUEUE=1}
    if {[lindex $argv 8] in {1 2}} {
        lappend rx_extra PREFETCH_MAIN=[lindex $argv 8]
        lappend wide_extra PREFETCH_FIRST=[lindex $argv 8]
    }
    if {[lindex $argv 8] eq "2"} {
        lappend wide_extra SELECTED_CARRY=1
        lappend narrow_extra SELECTED_CARRY=1
    }
}
proc read_sources {exclude} {
    foreach f [glob rtl/*.sv] {
        if {[lsearch -exact $exclude [file tail $f]]<0} {read_verilog -sv $f}
    }
    read_xdc vivado/group.xdc
}
proc fill_lanes {number} {
    set leaves [get_property NAME [get_cells -hier -filter {IS_BLACKBOX == 1}]]
    if {[llength $leaves]!=$number} {error "Expected $number check instances, found [llength $leaves]"}
    foreach name $leaves {
        set cell [get_cells -hier -filter [format {NAME == "%s"} $name]]
        if {[get_property IS_BLACKBOX $cell]} {read_checkpoint -cell $name lane.dcp}
    }
    if {[llength [get_cells -quiet -hier -filter {IS_BLACKBOX == 1}]]} {error "Unresolved check instances"}
}
proc save_dcp {name} {
    set tmp [file rootname $name].writing.dcp
    write_checkpoint -force $tmp
    file rename -force $tmp $name
}
proc check_column_channel {{wide 0}} {
    global part
    create_project -in_memory -part $part
    if {$wide>=2} {
        set top neon_qc_channel_prefetch
        read_verilog -sv rtl/qc_channel_prefetch.sv
    } elseif {$wide} {
        set top neon_qc_wide_channel_cut
        read_verilog -sv [list rtl/qc_link_update.sv vivado/qc_wide_channel_cut.sv]
    } else {
        set top neon_qc_column_channel_cut
        read_verilog -sv [list rtl/qc_matrix_bank.sv vivado/qc_column_channel_cut.sv]
    }
    read_xdc vivado/group.xdc
    set options {}
    if {$wide==3} {set options [list -generic EARLY_ISSUE=1]}
    synth_design -top $top -part $part -mode out_of_context {*}$options
    opt_design
    report_utilization -file channel-cut-utilization.rpt
    report_utilization -hierarchical -hierarchical_depth 3 -file channel-cut-hierarchy.rpt
    save_dcp channel-cut.dcp
    set halves [llength [get_cells -quiet -hier -filter {REF_NAME == RAMB18E2}]]
    set tiles [llength [get_cells -quiet -hier -filter {REF_NAME == RAMB36E2}]]
    if {2*$tiles+$halves>2*672} {
        create_pblock channel_slr3
        set region [get_pblocks channel_slr3]
        resize_pblock $region -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
        add_cells_to_pblock $region [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
        set_property IS_SOFT 0 $region
        report_utilization -pblocks $region -file channel-cut-demand.rpt
        place_design
    }
    close_project
    set checked [open channel-cut-clear.flag w];puts $checked clear;close $checked
}
if {[lindex $argv 0] eq "interface-shell"} {
    create_project -in_memory -part $part
    read_sources {qc_matrix_engine.sv}
    synth_design -top neon_qc_full_receiver -part $part -mode out_of_context \
        -generic {OUTER_EARLY=1 LINK_BANKS=1 POSTERIOR_CAP=31 COMPACT=1} -flatten_hierarchy none
    if {[llength [get_cells -hier -filter {IS_BLACKBOX == 1}]]!=2} {error "Missing interface partition"}
    report_utilization -file utilization.rpt
    report_utilization -hierarchical -hierarchical_depth 2 -file hierarchy.rpt
    save_dcp interface.dcp
    exit 0
}
if {$hierarchical} {
    if {!$link_banks && [llength $rx_extra] && ![file exists channel-cut-clear.flag]} {check_column_channel}
    if {$sixbit && [llength $rx_extra] && ![file exists channel-cut-clear.flag]} {
        if {[lindex $argv 8] in {1 2}} {check_column_channel [expr {1+[lindex $argv 8]}]} elseif {[lindex $argv 4] eq "1"} {check_column_channel 1}
    }
    set config [list OUTER_EARLY=1 LINK_BANKS=$link_banks];if {$sixbit} {lappend config POSTERIOR_CAP=31 COMPACT=1}
    if {![file exists lane.dcp]} {
    create_project -in_memory -part $part
    read_verilog -sv rtl/qc_min_sum_lane.sv
    read_xdc vivado/group.xdc
    set lane_args {}
    if {$sixbit} {
        set lane_config [list POSTERIOR_CAP=31]
        set source [open rtl/qc_link_update.sv r];set link_source [read $source];close $source
        if {[string first {.CAP_EDGES(29'h00000fff)} $link_source]>=0} {lappend lane_config CAP_EDGES=4095}
        if {[lindex $argv 8] eq "2"} {lappend lane_config EXPLICIT_CARRY=3}
        set lane_args [list -generic $lane_config]
    }
    synth_design -top neon_qc_min_sum_lane -part $part -mode out_of_context {*}$lane_args
    report_utilization -file lane-utilization.rpt
    save_dcp lane.dcp
    close_project
    }
    if {![file exists shell.dcp]} {
    create_project -in_memory -part $part
    read_sources {qc_min_sum_lane.sv qc_matrix_engine.sv}
    synth_design -top neon_qc_full_receiver -part $part -mode out_of_context -generic [concat $config $rx_extra] -flatten_hierarchy none
    report_utilization -file shell-utilization.rpt
    if {[llength [get_cells -hier -filter {IS_BLACKBOX == 1}]]!=2} {error "Missing word engine partition"}
    save_dcp shell.dcp
    close_project
    }
    # Each word engine is fully linked before its parent is opened. This
    # reduces native synthesis peak memory while retaining the real 272 lanes.
    foreach {name lanes contexts} [list narrow 16 4 wide 256 [expr {$sixbit?16:32}]] {
        if {[file exists ${name}-linked.dcp]} {continue}
        create_project -in_memory -part $part
        read_sources {qc_min_sum_lane.sv qc_engine_shell.sv}
        set word_config [concat $config [list L=$lanes C=$contexts]]
        if {$name eq "narrow"} {set word_config [concat $word_config $narrow_extra]}
        if {$name eq "wide"} {set word_config [concat $word_config $wide_extra]}
        synth_design -top neon_qc_matrix_engine -part $part -mode out_of_context \
            -generic $word_config -flatten_hierarchy none
        report_utilization -file ${name}-shell.rpt
        fill_lanes $lanes
        report_utilization -file ${name}-linked.rpt
        save_dcp ${name}-linked.dcp
        close_project
    }
    open_checkpoint shell.dcp
    foreach name {narrow wide} {read_checkpoint -cell $name ${name}-linked.dcp}
    set unresolved [get_cells -quiet -hier -filter {IS_BLACKBOX == 1}]
    if {[llength $unresolved]} {error "Unresolved cells in complete QC+BCH netlist: $unresolved"}
} else {
    create_project -in_memory -part $part
    read_verilog -sv [glob rtl/*.sv]
    read_xdc vivado/group.xdc
    synth_design -top neon_qc_full_receiver -part $part -mode out_of_context -flatten_hierarchy rebuilt
}
report_utilization -file synth-utilization.rpt
report_utilization -hierarchical -hierarchical_depth 3 -file synth-hierarchy.rpt
write_checkpoint -force synth.dcp
opt_design
create_pblock wp2_slr3
resize_pblock [get_pblocks wp2_slr3] -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
add_cells_to_pblock [get_pblocks wp2_slr3] [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
set_property IS_SOFT 0 [get_pblocks wp2_slr3]
set_clock_uncertainty -hold 0.050 [get_clocks compute]
report_utilization -pblocks [get_pblocks wp2_slr3] -file pblock-demand.rpt
place_design
phys_opt_design
route_design
phys_opt_design -hold_fix
set_clock_uncertainty -hold 0.000 [get_clocks compute]
write_checkpoint -force unit.dcp
report_utilization -file utilization.rpt
report_route_status -file route.rpt
report_timing_summary -file timing.rpt
report_drc -file drc.rpt
set regs [all_registers -clock [get_clocks compute]]
set f [open internal-paths.txt w]
foreach {kind label} {max setup min hold} {
    set path [get_timing_paths -from $regs -to $regs -delay_type $kind -max_paths 1]
    puts $f "${label}_slack_ns [get_property SLACK $path]"
    puts $f "${label}_from [get_property STARTPOINT_PIN $path]"
    puts $f "${label}_to [get_property ENDPOINT_PIN $path]"
}
close $f
