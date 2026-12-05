if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
open_checkpoint group_routed.dcp
report_utilization -hierarchical -hierarchical_depth 8 -file fft-hierarchy.rpt
