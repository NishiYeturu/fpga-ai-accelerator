`timescale 1ns/1ps

// One output stays in each PE. Each advance moves A right and B down.
// The caller supplies skewed input streams and marks live lanes with valid.
module systolic_array (
    input  logic clk, rst, advance,
    input  logic signed [7:0] a0, a1, b0, b1,
    input  logic a0_valid, a1_valid, b0_valid, b1_valid,
    output wire signed [31:0] c00, c01, c10, c11
);
    wire signed [7:0] a00_01, a10_11, b00_10, b01_11;
    wire a00_01_valid, a10_11_valid, b00_10_valid, b01_11_valid;

    pe u00 (
        .clk(clk), .rst(rst), .advance(advance),
        .a_in(a0), .b_in(b0),
        .a_valid_in(a0_valid), .b_valid_in(b0_valid),
        .a_out(a00_01), .b_out(b00_10),
        .a_valid_out(a00_01_valid), .b_valid_out(b00_10_valid),
        .sum(c00)
    );
    pe u01 (
        .clk(clk), .rst(rst), .advance(advance),
        .a_in(a00_01), .b_in(b1),
        .a_valid_in(a00_01_valid), .b_valid_in(b1_valid),
        .a_out(), .b_out(b01_11),
        .a_valid_out(), .b_valid_out(b01_11_valid),
        .sum(c01)
    );
    pe u10 (
        .clk(clk), .rst(rst), .advance(advance),
        .a_in(a1), .b_in(b00_10),
        .a_valid_in(a1_valid), .b_valid_in(b00_10_valid),
        .a_out(a10_11), .b_out(),
        .a_valid_out(a10_11_valid), .b_valid_out(),
        .sum(c10)
    );
    pe u11 (
        .clk(clk), .rst(rst), .advance(advance),
        .a_in(a10_11), .b_in(b01_11),
        .a_valid_in(a10_11_valid), .b_valid_in(b01_11_valid),
        .a_out(), .b_out(), .a_valid_out(), .b_valid_out(),
        .sum(c11)
    );
endmodule
