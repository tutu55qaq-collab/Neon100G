if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 2
foreach variant {original compact} {
    create_project -in_memory -part $part
    read_verilog -sv {rtl/qc267_min_merge.sv rtl/qc267_rank_trees.sv}
    read_xdc vivado/internal-clock.xdc
    synth_design -top neon_qc267_rank_$variant -part $part -mode out_of_context -max_dsp 0
    report_utilization -file $variant.rpt
    close_project
}
