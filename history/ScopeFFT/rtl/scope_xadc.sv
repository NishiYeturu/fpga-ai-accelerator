`timescale 1ns/1ps
// Dedicated single-channel continuous VAUX6. See AMD UG480, chapters 3-5.
// J3/K3 are the XA1_P/XA1_N pair. No external attenuation is built in.
// Nominal unipolar differential range 0 to 1 V. Not a protected probe.
module scope_xadc (
    input logic clk, rst, vauxp6, vauxn6,
    output logic [11:0] sample,
    output logic valid
);
    wire [15:0] data;
    wire eoc, drdy;
    // Single channel 0x16, no signal averaging, standard acquisition.
    // ADC A enabled, ADC B powered down, DCLK/5 -> 20 MHz ADCCLK.
    // 4 acquisition + 22 conversion cycles gives one sample per 130 clocks.
    XADC #(
        .INIT_40(16'h0016), .INIT_41(16'h3F2E), .INIT_42(16'h0520),
        .SIM_DEVICE("7SERIES")
    ) adc (
        .DCLK(clk), .RESET(rst), .DADDR(7'h16), .DEN(eoc),
        .DWE(1'b0), .DI(16'h0000), .DO(data), .DRDY(drdy), .EOC(eoc),
        .VAUXP({9'd0, vauxp6, 6'd0}), .VAUXN({9'd0, vauxn6, 6'd0}),
        .VP(1'b0), .VN(1'b0), .CONVST(1'b0), .CONVSTCLK(1'b0),
        .ALM(), .BUSY(), .CHANNEL(), .EOS(), .JTAGBUSY(), .JTAGLOCKED(),
        .JTAGMODIFIED(), .MUXADDR(), .OT()
    );
    always_ff @(posedge clk) begin
        valid <= drdy && !rst;
        if (drdy) sample <= data[15:4];
    end
endmodule
