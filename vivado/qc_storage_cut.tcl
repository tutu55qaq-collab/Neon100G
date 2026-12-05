if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 1
create_project -in_memory -part $part
read_verilog -sv [glob rtl/*.sv]
read_xdc vivado/group.xdc
set mode [lindex $argv 0]
set top [expr {$mode in {word8 word8-strided} ? "neon_qc_batch_word" : "neon_qc_storage_cut"}]
if {$mode eq "scatter16"} {set top neon_qc_channel_scatter}
if {$mode eq "scan-syndrome16"} {set top neon_qc_scan_syndrome16}
if {$mode eq "final-hard256"} {set top neon_qc_hard_snapshot256}
if {$mode eq "phase-fabric"} {set top neon_qc_phase_fabric}
if {$mode eq "phase-endpoints"} {set top neon_qc_phase_endpoints}
if {$mode in {wide-prefetch wide-prefetch-ahead}} {set top neon_qc_channel_prefetch}
set options {}
if {$mode eq "wide-prefetch-ahead"} {set options [list -generic EARLY_ISSUE=1]}
if {$mode in {scatter16-helper scatter16-helper-folded scatter16-helper-scanned}} {
    set top neon_qc_matrix_engine
    set config {L=16 C=4 LINK_BANKS=1 OUTER_EARLY=1 POSTERIOR_CAP=31 COMPACT=1 SCATTER_CHANNEL=1}
    if {$mode eq "scatter16-helper-folded"} {lappend config FOLD_HARD=1}
    if {$mode eq "scatter16-helper-scanned"} {lappend config FOLD_HARD=2}
    set options [list -generic $config]
}
if {$mode eq "word8-strided"} {set options [list -generic STRIDED=1]}
synth_design -top $top -part $part -mode out_of_context {*}$options
report_utilization -file utilization.rpt
report_utilization -hierarchical -hierarchical_depth 2 -file hierarchy.rpt
write_checkpoint -force storage.dcp
