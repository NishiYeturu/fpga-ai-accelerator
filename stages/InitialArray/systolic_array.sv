`timescale 1ns/1ps

// One 2x2 output tile. The source supplies already-skewed rows of A
// and columns of B. Every PE samples the same clock, reset and advance.
module systolic_array (
    input  logic clk,
    input  logic rst,
    input  logic advance,

    input  logic signed [7:0] a0, a1,  // left edge, top to bottom
    input  logic signed [7:0] b0, b1,  // top edge, left to right
    input  logic a0_valid, a1_valid,
    input  logic b0_valid, b1_valid,

    output wire signed [31:0] c00, c01, c10, c11
);
    // Link names are source_dest. Registers already live in pe.sv.
    // A travels right. B travels down. Each link has a matching valid.
    wire signed [7:0] a00_01, a10_11;
    wire signed [7:0] b00_10, b01_11;
    wire a00_01_valid, a10_11_valid;
    wire b00_10_valid, b01_11_valid;

    // Top left: both operands enter directly from the array boundary.
    pe u00 (
        .clk(clk), .rst(rst), .advance(advance),
        .a_in(a0), .a_valid_in(a0_valid),
        .b_in(b0), .b_valid_in(b0_valid),
        .a_out(a00_01), .a_valid_out(a00_01_valid),
        .b_out(b00_10), .b_valid_out(b00_10_valid),
        .sum(c00)
    );

    // Top right: A from the left neighbor, B from the top boundary.
    // Empty output connections mean there is no PE farther right.
    pe u01 (
        .clk(clk), .rst(rst), .advance(advance),
        .a_in(a00_01), .a_valid_in(a00_01_valid),
        .b_in(b1), .b_valid_in(b1_valid),
        .a_out(), .a_valid_out(),
        .b_out(b01_11), .b_valid_out(b01_11_valid),
        .sum(c01)
    );

    // Bottom left: A from the left boundary, B from the PE above.
    pe u10 (
        .clk(clk), .rst(rst), .advance(advance),
        .a_in(a1), .a_valid_in(a1_valid),
        .b_in(b00_10), .b_valid_in(b00_10_valid),
        .a_out(a10_11), .a_valid_out(a10_11_valid),
        .b_out(), .b_valid_out(),
        .sum(c10)
    );

    // Bottom right: both operands arrive on internal links.
    pe u11 (
        .clk(clk), .rst(rst), .advance(advance),
        .a_in(a10_11), .a_valid_in(a10_11_valid),
        .b_in(b01_11), .b_valid_in(b01_11_valid),
        .a_out(), .a_valid_out(),
        .b_out(), .b_valid_out(),
        .sum(c11)
    );
endmodule
