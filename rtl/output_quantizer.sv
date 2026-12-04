module neon_output_quantizer #(parameter IW=26, SHIFT=0, OW=16) (
    input wire signed [IW-1:0] value,
    output wire signed [OW-1:0] quantized
);
    localparam signed [IW-1:0] MAX_OUT=(1<<(OW-1))-1, MIN_OUT=-(1<<(OW-1));
    wire signed [IW-1:0] scaled=value >>> SHIFT;
    assign quantized = scaled>MAX_OUT ? MAX_OUT[OW-1:0] :
                       scaled<MIN_OUT ? MIN_OUT[OW-1:0] : scaled[OW-1:0];
endmodule
