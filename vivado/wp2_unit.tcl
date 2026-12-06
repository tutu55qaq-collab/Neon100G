if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set top [lindex $argv 0]
if {$top ni {neon_llr_rate_fifo neon_bch256_locator neon_bch256_chase_pair neon_chase_component neon_product_decoder neon_product_rx neon_soft_store neon_syndrome_span neon_syndrome_span_pipe neon_fec_frame_check neon_fec_payload neon_fec_paired_payload neon_fec_receiver neon_fec_paired_receiver neon_qc_payload_receiver neon_qc_burst_receiver neon_qc_parallel_payload neon_qc_link_fixed neon_qc_fixed_state neon_qc_channel_prefetch neon_qc_recycling_control neon_qc_cyclic_front neon_qc_column_channel neon_qc_channel_reader}} {error "Unknown WP2 unit $top"}
set_param general.maxThreads [expr {$top in {neon_product_rx neon_syndrome_span_pipe neon_fec_frame_check neon_fec_payload neon_fec_paired_payload neon_fec_receiver neon_fec_paired_receiver} ? 1 : 2}]
create_project -in_memory -part $part
read_verilog -sv [glob rtl/*.sv]
read_xdc vivado/group.xdc
if {$top eq "neon_product_decoder"} {
    set taper [lindex $argv 1]
    if {$taper ni {0 1}} {error "Expected product search selection"}
    synth_design -top $top -part $part -mode out_of_context -generic TAPERED=$taper
} elseif {$top eq "neon_syndrome_span_pipe"} {
    set local_verify [lindex $argv 1]
    if {$local_verify ni {0 1}} {error "Expected local column verification selection"}
    synth_design -top $top -part $part -mode out_of_context -generic LOCAL_VERIFY=$local_verify
} elseif {$top eq "neon_qc_column_channel" && [llength $argv]>1} {
    set variant [lindex $argv 1]
    if {$variant ni {local elastic credit clustered}} {error "Unknown 28-bank pipeline $variant"}
    synth_design -top $top -part $part -mode out_of_context -generic LOCAL_PIPE=[dict get {local 1 elastic 2 credit 3 clustered 4} $variant]
} elseif {$top eq "neon_qc_channel_prefetch" && [llength $argv]>1} {
    synth_design -top $top -part $part -mode out_of_context -generic EARLY_ISSUE=[lindex $argv 1]
} elseif {$top eq "neon_qc_fixed_state" && [llength $argv]>1} {
    set reg_mode [lindex $argv 1]
    if {$reg_mode ni {0 1}} {error "Expected local input/output register selection"}
    synth_design -top $top -part $part -mode out_of_context -generic LOCAL_REGS=$reg_mode
} elseif {$top eq "neon_qc_parallel_payload" && [llength $argv]>1} {
    if {[lindex $argv 1] ne "1"} {error "Expected localized outer BCH parity"}
    synth_design -top $top -part $part -mode out_of_context -generic LOCAL_SHORT=1
} elseif {$top eq "neon_qc_burst_receiver" && [llength $argv]>1} {
    set revision [lindex $argv 1]
    if {$revision ni {1 2 3 4}} {error "Unknown QC input pipeline"}
    set banked [expr {$revision>=2}]
    set records [expr {$revision>=3}]
    set hard [expr {$revision==4}]
    synth_design -top $top -part $part -mode out_of_context -generic REGISTER_CHECK=1 -generic PIPE_BANKS=$banked -generic REGISTER_RECORDS=$records -generic REGISTER_HARD=$hard
} else {
    synth_design -top $top -part $part -mode out_of_context
}
if {$top eq "neon_fec_paired_receiver"} {set_param general.maxThreads 4}
opt_design
create_pblock rate_slr3
resize_pblock [get_pblocks rate_slr3] -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
add_cells_to_pblock [get_pblocks rate_slr3] [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
set_property IS_SOFT 0 [get_pblocks rate_slr3]
set_clock_uncertainty -hold 0.050 [get_clocks compute]
set ring_margin [expr {$top eq "neon_qc_column_channel" && [lindex $argv 2] eq "margin"}]
if {$ring_margin} {set_clock_uncertainty -setup 0.220 [get_clocks compute]}
place_design
phys_opt_design
route_design
if {$ring_margin} {phys_opt_design -directive AggressiveExplore}
phys_opt_design -hold_fix
if {$ring_margin} {set_clock_uncertainty -setup 0.000 [get_clocks compute]}
set_clock_uncertainty -hold 0.000 [get_clocks compute]
write_checkpoint -force unit.dcp
report_timing_summary -max_paths 5 -file timing.rpt
report_utilization -file utilization.rpt
report_route_status -file route.rpt
report_drc -file drc.rpt
set regs [all_registers -clock [get_clocks compute]]
if {$top in {neon_fec_paired_payload neon_fec_paired_receiver neon_qc_payload_receiver neon_qc_burst_receiver neon_qc_parallel_payload neon_qc_link_fixed}} {
    report_utilization -hierarchical -hierarchical_depth 3 -file hierarchy.rpt
    report_timing -from $regs -to $regs -delay_type max -max_paths 3 -file internal-setup.rpt
    report_timing -from $regs -to $regs -delay_type min -max_paths 3 -file internal-hold.rpt
}
set out [open internal-paths.txt w]
foreach {kind name} {max setup min hold} {
    set path [get_timing_paths -from $regs -to $regs -delay_type $kind -max_paths 1 -nworst 1]
    puts $out "${name}_slack_ns [get_property SLACK $path]"
    puts $out "${name}_from [get_property STARTPOINT_PIN $path]"
    puts $out "${name}_to [get_property ENDPOINT_PIN $path]"
}
if {$top eq "neon_soft_store"} {
    set memories [get_cells -hier -filter {REF_NAME =~ RAMB36* || REF_NAME =~ URAM*}]
    set fabric [get_cells -hier -filter {REF_NAME =~ FD*}]
    foreach {src dst domain} [list $memories $fabric memory_to_ff $fabric $memories ff_to_memory] {
        foreach {kind name} {max setup min hold} {
            set p [get_timing_paths -from $src -to $dst -delay_type $kind -max_paths 1 -nworst 1]
            if {[llength $p]!=1} {error "No $domain $name path in routed memory boundary"}
            puts $out "${domain}_${name}_ns [get_property SLACK $p]"
            puts $out "${domain}_${name}_start [get_property STARTPOINT_PIN $p]"
            puts $out "${domain}_${name}_end [get_property ENDPOINT_PIN $p]"
        }
    }
}
close $out
if {$top eq "neon_qc_column_channel" && [llength $argv]>1} {
    set physical [get_cells -hier -filter {REF_NAME =~ URAM288*}]
    if {[llength $physical]!=28} {error "Expected 28 routed ingress UltraRAMs"}
    set f [open uram-registers.txt w]
    foreach ram $physical {
        set a [get_property OREG_A $ram]
        set b [get_property OREG_B $ram]
        puts $f "[get_property NAME $ram] [get_property LOC $ram] $a $b"
        if {$a ne "TRUE" || $b ne "TRUE"} {error "Missing physical OREG on $ram"}
    }
    close $f
    report_timing -from $regs -to $regs -delay_type max -max_paths 5 -input_pins -file internal-setup.rpt
}
