if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 2
create_project -in_memory -part $part
read_verilog -sv {rtl/qc267_tile_ingress.sv rtl/qc267_stream_checks.sv}
read_xdc vivado/internal-clock.xdc
synth_design -top neon_qc267_stream_checks -part $part -mode out_of_context -max_dsp 0
report_utilization -file utilization.rpt
write_checkpoint -force stream.dcp
