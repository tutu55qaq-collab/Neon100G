if {[version -short] ne "2019.1"} {error "Vivado 2019.1 required"}
open_hw
connect_hw_server -url [lindex $argv 0]
set targets [get_hw_targets -quiet]
puts "NEON_TARGETS [llength $targets]"
foreach target $targets {
    current_hw_target $target
    open_hw_target $target
    foreach device [get_hw_devices -quiet] {
        puts "NEON_DEVICE [get_property PART $device]"
    }
    close_hw_target $target
}
disconnect_hw_server
close_hw
