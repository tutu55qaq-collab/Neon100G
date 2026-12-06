if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 2
foreach variant {original compact} {
    create_project -in_memory -part $part
    read_verilog -sv {rtl/qc267_min_merge.sv rtl/qc267_rank_trees.sv}
    read_xdc vivado/internal-clock.xdc
    synth_design -top neon_qc267_rank_$variant -part $part -mode out_of_context -max_dsp 0
    report_utilization -file $variant.rpt
    if {[lindex $argv 0] eq "route"} {
        create_pblock rank_slr3
        resize_pblock [get_pblocks rank_slr3] -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
        add_cells_to_pblock [get_pblocks rank_slr3] [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
        set_property IS_SOFT 0 [get_pblocks rank_slr3]
        opt_design
        place_design
        phys_opt_design
        route_design
        report_utilization -file $variant-routed.rpt
        report_route_status -file $variant-route.rpt
        set regs [all_registers -clock [get_clocks compute]]
        set f [open $variant-internal.txt w]
        foreach {kind name} {max setup min hold} {
            set path [get_timing_paths -from $regs -to $regs -delay_type $kind -max_paths 1]
            puts $f "$name [get_property SLACK $path]"
        }
        close $f
    }
    close_project
}
