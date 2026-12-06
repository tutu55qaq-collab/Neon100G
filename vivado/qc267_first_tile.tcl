if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
create_project -in_memory -part $part
set_param general.maxThreads 2
read_verilog -sv {rtl/qc267_control.sv rtl/qc267_tile_ingress.sv rtl/qc267_first_use.sv}
if {[file exists rtl/qc267_phase_ingress.sv]} {read_verilog -sv rtl/qc267_phase_ingress.sv}
read_xdc vivado/internal-clock.xdc
synth_design -top neon_qc267_first_use -part $part -mode out_of_context -max_dsp 0
report_utilization -file utilization.rpt
report_utilization -hierarchical -hierarchical_depth 4 -file hierarchy.rpt
write_checkpoint -force first-use.dcp
