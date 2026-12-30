`timescale 1ns / 1ps
// Standalone reference for the Basys 3 demo. Use only one multiplier module.
module multiplier (
    input  logic signed [7:0]  a,
    input  logic signed [7:0]  b,
    output logic signed [15:0] product
);
    // Both operands are signed. Keep all 16 bits of the result.
    assign product = a * b;
endmodule
