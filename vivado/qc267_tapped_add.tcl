if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 2
foreach variant {original tapped} {
    create_project -in_memory -part $part
    read_verilog -sv {rtl/qc_min_sum_lane.sv rtl/qc267_tapped_add.sv rtl/qc267_adders.sv}
    read_xdc vivado/internal-clock.xdc
    synth_design -part $part -mode out_of_context -top neon_qc267_adders_$variant
    create_pblock scope
    resize_pblock [get_pblocks scope] -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
    add_cells_to_pblock [get_pblocks scope] [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
    set_property IS_SOFT 0 [get_pblocks scope]
    opt_design
    place_design
    route_design
    report_utilization -file $variant.rpt
    report_route_status -file $variant-route.rpt
    report_drc -file $variant-drc.rpt
    set regs [all_registers -clock [get_clocks compute]]
    set f [open $variant-internal.txt w]
    foreach {kind name} {max setup min hold} {
        set path [get_timing_paths -from $regs -to $regs -delay_type $kind -max_paths 1]
        puts $f "$name [get_property SLACK $path]"
    }
    close $f
    close_project
}
