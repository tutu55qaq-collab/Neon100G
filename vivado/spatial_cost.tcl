if {[version -short] ne "2019.1"} {error "Vivado 2019.1 required"}
set weak [lindex $argv 0]
set bounded [lindex $argv 1]
set ranked [lindex $argv 2]
set histogram [lindex $argv 3]
set top [lindex $argv 4]
if {$weak ni {3 5 6}} {error "Unsupported Chase schedule"}
if {$bounded ni {0 1}} {error "Unknown feedback mapping"}
if {$ranked ni {0 1}} {error "Unknown candidate mapping"}
if {$histogram ni {0 1} || $top ni {neon_spatial_chase neon_weak_histogram}} {error "Unknown reliability selector"}
set_param general.maxThreads [expr {$ranked ? 1 : 2}]
create_project -in_memory -part xcvu13p-flga2577-2-i
read_verilog -sv [glob rtl/*.sv]
read_xdc vivado/group.xdc
if {$top eq "neon_weak_histogram"} {
    synth_design -top $top -part xcvu13p-flga2577-2-i -mode out_of_context
} else {
    synth_design -top $top -part xcvu13p-flga2577-2-i -mode out_of_context -generic [list WEAK=$weak BOUNDED_VOTE=$bounded RANKED=$ranked HISTOGRAM=$histogram]
}
report_utilization -file spatial-util.rpt
report_utilization -hierarchical -hierarchical_depth 2 -file spatial-hierarchy.rpt
write_checkpoint -force spatial-synth.dcp
