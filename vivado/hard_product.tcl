if {[version -short] ne "2019.1"} {error "Vivado 2019.1 required"}
read_verilog -sv rtl/dsp_complex.sv
synth_design -top neon_dsp_cmul -part xcvu13p-flga2577-2-i -mode out_of_context
set dsps [get_cells -hier -filter {REF_NAME == DSP48E2}]
set luts [get_cells -quiet -hier -filter {REF_NAME =~ LUT*}]
set ffs [get_cells -quiet -hier -filter {REF_NAME =~ FD*}]
foreach d $dsps {
    puts "NEON_DSP_CONFIG [get_property AMULTSEL $d] [get_property ADREG $d] [get_property MREG $d] [get_property PREG $d] [get_property CREG $d]"
}
puts "NEON_HARD_PRODUCT [llength $dsps] [llength $luts] [llength $ffs]"
report_utilization -file product.rpt
