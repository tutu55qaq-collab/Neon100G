if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 2
create_project -in_memory -part $part
read_verilog -sv rtl/qc267_natural_bch.sv
read_xdc vivado/internal-clock.xdc
synth_design -top neon_qc267_natural_bch -part $part -mode out_of_context -max_dsp 0
report_utilization -file synthesized.rpt
create_pblock bch_slr2
set region [get_pblocks bch_slr2]
resize_pblock $region -add {CLOCKREGION_X0Y8:CLOCKREGION_X7Y11}
add_cells_to_pblock $region [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
set_property IS_SOFT 0 $region
set_clock_uncertainty -setup 0.150 [get_clocks compute]
set_clock_uncertainty -hold 0.050 [get_clocks compute]
opt_design
place_design
phys_opt_design
route_design
phys_opt_design -hold_fix
set_clock_uncertainty -setup 0.000 [get_clocks compute]
set_clock_uncertainty -hold 0.000 [get_clocks compute]
report_utilization -file utilization.rpt
report_route_status -file route.rpt
report_drc -file drc.rpt
report_timing_summary -max_paths 5 -file timing.rpt
set regs [all_registers -clock [get_clocks compute]]
set f [open internal-paths.txt w]
foreach {kind tag} {max setup min hold} {
    set path [get_timing_paths -from $regs -to $regs -delay_type $kind -max_paths 1]
    puts $f "$tag [get_property SLACK $path]"
    report_timing -of_objects $path -file internal-$tag.rpt
}
close $f
write_checkpoint -force natural.dcp
