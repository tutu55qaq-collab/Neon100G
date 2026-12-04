if {[version -short] ne "2019.1"} {error "Vivado 2019.1 required"}
set_param general.maxThreads 2
read_verilog -sv rtl/complex_mul.sv
synth_design -top neon_complex_mul -part xcvu13p-flga2577-2-i -mode out_of_context -flatten_hierarchy rebuilt
set dsp_count [llength [get_cells -hier -filter {REF_NAME == DSP48E2}]]
puts "NEON_COMPLEX_DSP $dsp_count"
if {$dsp_count != 3} {error "Three distinct real product DSPs required"}
