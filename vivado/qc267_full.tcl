if {[version -short] ne "2019.1"} {error "Expected Vivado 2019.1"}
set part xcvu13p-flga2577-2-i
set_param general.maxThreads 2
set mode [lindex $argv 0]
set split [expr {[lindex $argv 1] eq "split"}]
set tops {neon_qc267_first_use neon_qc267_final_signs neon_qc267_retirement neon_qc_parallel_payload}
set cells {input_banks terminal ordered backend}
set natural [file exists rtl/qc267_hard_terminal.sv]
set core_only [file exists rtl/qc267_quad_stop.sv]
if {$natural} {
    set tops {neon_qc267_first_use neon_qc267_ingress_pairs neon_qc267_hard_terminal neon_qc267_probe_link neon_qc267_natural_payload}
    set cells {input_banks aligner terminal sixth_boundary backend}
    if {$core_only} {lset tops 3 neon_qc267_local_probe}
}
proc list_file {name} {
    set f [open $name r]
    set data [split [string trim [read $f]] "\n"]
    close $f
    return $data
}
proc start_project {part} {create_project -in_memory -part $part}
if {$mode eq "unplace_backend"} {
    open_checkpoint routed-backend.dcp
    if {[llength [get_ports -quiet natural_bits*]]!=512 || [llength [get_ports -quiet payload*]]!=512 ||
        [llength [get_ports -quiet {decision crc_ok seq_ok fec_ok out_last}]]!=5} {
        error "Wrong routed BCH interface"
    }
    route_design -unroute
    place_design -unplace
    foreach inherited [get_pblocks -quiet *] {delete_pblocks $inherited}
    set fixed [get_cells -quiet -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND && LOC != ""}]
    if {[llength $fixed]} {error "Physical sites remain on the logical BCH checkpoint"}
    report_utilization -file neon_qc267_natural_payload.rpt
    write_checkpoint -force neon_qc267_natural_payload.dcp
    exit
}
if {$mode eq "one"} {
    set selected [lindex $argv 1]
    if {$selected ni $tops} {error "Unknown receiver partition $selected"}
    set tops [list $selected]
}
if {$mode in {one parts}} {
    foreach top $tops {
        if {[file exists $top.dcp]} {continue}
        start_project $part
        read_verilog -sv [list_file $top.sources]
        read_xdc vivado/internal-clock.xdc
        set args [list -top $top -part $part -mode out_of_context -max_dsp 0]
        if {$top eq "neon_qc_parallel_payload"} {lappend args -generic LOCAL_SHORT=1}
        synth_design {*}$args
        report_utilization -file $top.rpt
        write_checkpoint -force $top.partial.dcp
        file rename -force $top.partial.dcp $top.dcp
        close_project
    }
    if {$mode eq "one"} {exit}
    start_project $part
    read_verilog -sv [list_file receiver.sources]
    read_xdc vivado/internal-clock.xdc
    synth_design -top neon_qc267_receiver -part $part -mode out_of_context -flatten_hierarchy none -max_dsp 0
    set count [llength [get_cells -quiet -hier -filter {IS_BLACKBOX}]]
    if {$count!=1+[llength $tops]} {error "Receiver partition count differs from the production instances: $count"}
    write_checkpoint -force receiver-shell.dcp
    exit
}
if {$mode ne "link"} {error "Specify parts or link"}
open_checkpoint receiver-shell.dcp
read_checkpoint -cell core frozen-inner.dcp
foreach top $tops cell $cells {read_checkpoint -cell $cell $top.dcp}
set unresolved [get_cells -quiet -hier -filter {IS_BLACKBOX}]
if {[llength $unresolved]} {error "Unresolved receiver cells $unresolved"}
report_utilization -file linked-utilization.rpt
report_utilization -hierarchical -hierarchical_depth 3 -file linked-hierarchy.rpt
write_checkpoint -force linked-receiver.dcp
opt_design
report_utilization -file optimized-utilization.rpt
report_utilization -hierarchical -hierarchical_depth 3 -file hierarchy.rpt
proc demand {report label} {
    set f [open $report r];set txt [read $f];close $f
    set pattern [format {(?m)^\|\s*%s[ *]*\|\s*([0-9.,]+)} $label]
    if {![regexp $pattern $txt -> v]} {error "Missing resource count for $label"}
    return [string map {, ""} $v]
}
set report optimized-utilization.rpt
set core_lut [demand $report {CLB LUTs}]
set core_uram [demand $report URAM]
set core_bram [demand $report {Block RAM Tile}]
set core_limit [expr {$split ? 255000 : 275000}]
if {$core_only && !$split} {error "The sign-export production design requires SLR2 and SLR3"}
if {$core_only} {
    # Place every primitive exactly once, including shell flops and
    # glue. Collect pre-place demand on the actual assigned sets.
    foreach inherited [get_pblocks -quiet *] {delete_pblocks $inherited}
    set region [create_pblock qc267_slr3]
    set adjacent [create_pblock qc267_slr2]
    resize_pblock $region -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
    resize_pblock $adjacent -add {CLOCKREGION_X0Y8:CLOCKREGION_X7Y11}
    set core_expr {NAME =~ core/* || NAME =~ controller/* || NAME =~ sign_tx_reg* || NAME =~ ctl_tx_reg* || NAME =~ return_rx_reg* || NAME =~ input_rx_reg* || NAME =~ core_reset*}
    set atoms [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
    set right [filter $atoms $core_expr]
    set left [filter $atoms "!($core_expr)"]
    if {![llength $left] || ![llength $right] || [llength $atoms]!=[llength $left]+[llength $right]} {
        error "Incomplete or overlapping SLR assignment"
    }
    foreach prefix {core/ controller/ sign_tx_reg ctl_tx_reg return_rx_reg input_rx_reg} {
        if {![llength [filter $right "NAME =~ ${prefix}*"]]} {error "Missing SLR3 boundary $prefix"}
    }
    foreach prefix {input_banks/ aligner/ terminal/ sixth_boundary/ backend/ sign_rx_reg ctl_rx_reg return_tx_reg input_tx_reg} {
        if {![llength [filter $left "NAME =~ ${prefix}*"]]} {error "Missing SLR2 boundary $prefix"}
    }
    add_cells_to_pblock $region $right
    add_cells_to_pblock $adjacent $left
    set_property IS_SOFT 0 [list $region $adjacent]
    # On UltraScale+ a directly connected launch/capture FF pair can use
    # Laguna TX_REG -> RX_REG. Let placement choose a legal site near its loads.
    set sll_expr {REF_NAME =~ FD* && (NAME =~ sign_tx_reg* || NAME =~ sign_rx_reg* || NAME =~ input_tx_reg* || NAME =~ input_rx_reg* || NAME =~ ctl_tx_reg* || NAME =~ ctl_rx_reg* || NAME =~ return_tx_reg* || NAME =~ return_rx_reg*)}
    set slr_endpoints [filter $atoms $sll_expr]
    set_property USER_SLL_REG TRUE $slr_endpoints
    set f [open sll-registers.txt w]
    puts $f "requested [llength $slr_endpoints]"
    close $f
    report_utilization -pblocks $adjacent -file slr2-pblock-demand.rpt
    report_utilization -pblocks $region -file slr3-pblock-demand.rpt
    set core_lut [demand slr3-pblock-demand.rpt {CLB LUTs}]
    set core_bram [demand slr3-pblock-demand.rpt {Block RAM Tile}]
    set core_uram [demand slr3-pblock-demand.rpt URAM]
    set core_limit 265000
} elseif {$split} {
    set boundary [get_cells -quiet {input_banks backend aligner}]
    if {[llength $boundary]!=3} {error "Incomplete SLR2 boundary roots: $boundary"}
    if {$natural} {
        set boundary [concat $boundary [get_cells -quiet {hard_rx sixth_boundary}]]
    }
    report_utilization -cells $boundary -file boundary-demand.rpt
    set core_lut [expr {$core_lut-[demand boundary-demand.rpt {CLB LUTs}]}]
    set core_uram [expr {$core_uram-[demand boundary-demand.rpt URAM]}]
    set core_bram [expr {$core_bram-[demand boundary-demand.rpt {Block RAM Tile}]}]
}
set boundary_over 0
if {$core_only} {
    # Approximately 150k is a planning allowance. Measure placed LUT packing
    # before judging it. The four planned FDE groups use 134180 LUT at the
    # measured per-group count.
    set boundary_over [expr {[demand slr2-pblock-demand.rpt {CLB LUTs}]>362880-134180 ||
        [demand slr2-pblock-demand.rpt URAM]>320 || [demand slr2-pblock-demand.rpt {Block RAM Tile}]>545}]
}
if {$core_lut>$core_limit || $core_uram>292 || $core_bram>600 || [demand $report DSPs]>0 || $boundary_over} {
    set status "refit_required"
} else {
    # The inner DCP can carry its standalone constraint into the new cell.
    # Replace it with the receiver-level physical assignment.
    if {!$core_only} {
    foreach inherited [get_pblocks -quiet *] {delete_pblocks $inherited}
    create_pblock qc267_slr3
    set region [get_pblocks qc267_slr3]
    resize_pblock $region -add {CLOCKREGION_X0Y12:CLOCKREGION_X7Y15}
    set atoms [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND}]
    if {$split} {
        create_pblock qc267_slr2
        set adjacent [get_pblocks qc267_slr2]
        resize_pblock $adjacent -add {CLOCKREGION_X0Y8:CLOCKREGION_X7Y11}
        set left_expr {NAME =~ input_banks/* || NAME =~ backend/* || NAME =~ aligner/*}
        if {$natural} {
            append left_expr { || NAME =~ hard_rx/* || NAME =~ input_tx_reg* || (NAME =~ sixth_boundary/* && NAME !~ sixth_boundary/tx_reg* && NAME !~ sixth_boundary/return_rx_reg* && NAME !~ sixth_boundary/result_reg*)}
        }
        set left [filter $atoms $left_expr]
        set right [filter $atoms "!($left_expr)"]
        if {![llength $left] || ![llength $right] || [llength $atoms]!=[llength $left]+[llength $right]} {
            error "Incomplete or overlapping physical assignment"
        }
        add_cells_to_pblock $adjacent $left
        add_cells_to_pblock $region $right
        set_property IS_SOFT 0 $adjacent
        report_utilization -pblocks $adjacent -file slr2-pblock-demand.rpt
        report_utilization -pblocks $region -file slr3-pblock-demand.rpt
    } else {add_cells_to_pblock $region $atoms}
    set_property IS_SOFT 0 $region
    }
    report_utilization -pblocks $region -file pblock-demand.rpt
    if {$core_only} {set_clock_uncertainty -setup 0.150 [get_clocks compute]}
    set_clock_uncertainty -hold 0.050 [get_clocks compute]
    place_design
    phys_opt_design
    route_design
    phys_opt_design -hold_fix
    set_clock_uncertainty -hold 0.000 [get_clocks compute]
    if {$core_only} {set_clock_uncertainty -setup 0.000 [get_clocks compute]}
    write_checkpoint -force routed-receiver.dcp
    report_utilization -file utilization.rpt
    report_timing_summary -max_paths 10 -file timing.rpt
    report_route_status -file route.rpt
    report_drc -file drc.rpt
    set regs [all_registers -clock [get_clocks compute]]
    set f [open internal-paths.txt w]
    foreach {kind name} {max setup min hold} {
        set path [get_timing_paths -from $regs -to $regs -delay_type $kind -max_paths 1]
        puts $f "$name [get_property SLACK $path]"
        report_timing -of_objects $path -file internal-$name.rpt
    }
    close $f
    if {$core_only} {
        set f [open sll-registers.txt a]
        foreach prefix {sign_tx sign_rx input_tx input_rx ctl_tx ctl_rx return_tx return_rx} {
            set ff [get_cells -quiet -hier -filter "REF_NAME =~ FD* && NAME =~ ${prefix}_reg*"]
            set laguna [filter $ff {LOC =~ LAGUNA_*}]
            puts $f "$prefix [llength $ff] [llength $laguna]"
        }
        close $f
        # Use physical sites after routing so timing includes replicated
        # registers, distributed memories and both directed SLL paths.
        foreach n {2 3} {
            set sites [get_sites -of_objects [get_slrs SLR$n]]
            set sequential($n) [get_cells -quiet -of_objects $sites -filter {IS_SEQUENTIAL == 1}]
            if {![llength $sequential($n)]} {error "No placed sequential endpoints in SLR$n"}
        }
        set f [open slr-paths.txt w]
        foreach from {2 3} {
            foreach to {2 3} {
                foreach {kind name} {max setup min hold} {
                    set path [get_timing_paths -from $sequential($from) -to $sequential($to) -delay_type $kind -max_paths 1]
                    if {[llength $path]!=1} {error "No measured SLR$from to SLR$to $name path"}
                    puts $f "slr${from}_to_slr${to}_$name [get_property SLACK $path]"
                    report_timing -of_objects $path -file slr${from}-slr${to}-$name.rpt
                }
            }
        }
        close $f
    }
    set status routed
}
set f [open decision.txt w]
puts $f $status
close $f
