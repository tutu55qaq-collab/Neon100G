if {[version -short] ne "2019.1"} {error "Vivado 2019.1 required"}
set_param general.maxThreads 1
open_checkpoint first-use.dcp
report_utilization -hierarchical -hierarchical_depth 3 -file first-use-hierarchy.rpt
set ff [get_cells -quiet -hier -filter {REF_NAME =~ FD*}]
set total [llength $ff]
array set columns {}
array set other {}
foreach cell [get_property NAME $ff] {
    if {[regexp {(^|/)col([0-9]+)_reg(\[|$|__)} $cell _ prefix col]} {
        incr columns($col)
    } else {
        set path [file dirname $cell]
        incr other($path)
    }
}
set f [open first-use-ff.txt w]
puts $f "total $total"
set captured 0
foreach col [lsort -integer [array names columns]] {
    puts $f "column $col $columns($col)"
    incr captured $columns($col)
}
puts $f "column_total $captured"
foreach p [lsort [array names other]] {puts $f "other $p $other($p)"}
close $f
close_design
open_checkpoint column-ring.dcp
set rams [get_cells -hier -filter {REF_NAME =~ URAM288*}]
if {[llength $rams]!=28} {error "Expected all 28 physical ingress banks"}
set f [open ring-uram.txt w]
foreach ram $rams {
    set values {}
    foreach p [lsort [list_property $ram]] {
        if {[regexp {(^|\.)(OREG|IREG|REG_CAS|EN_ECC)(_|$)} $p]} {
            lappend values "$p=[get_property $p $ram]"
        }
    }
    puts $f "[get_property NAME $ram] [get_property LOC $ram] $values"
}
close $f
set reg [all_registers -clock [get_clocks compute]]
report_timing -delay_type max -from $reg -to $reg -max_paths 5 -path_type full_clock_expanded -input_pins -nets -file ring-internal-setup.rpt
report_timing -delay_type min -from $reg -to $reg -max_paths 2 -path_type full_clock_expanded -input_pins -nets -file ring-internal-hold.rpt
