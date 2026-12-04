create_clock -name compute -period 3.200 [get_ports clk]
set_input_delay -clock compute 0.000 [get_ports -filter {DIRECTION == IN && NAME != clk}]
set_output_delay -clock compute 0.000 [get_ports -filter {DIRECTION == OUT}]
