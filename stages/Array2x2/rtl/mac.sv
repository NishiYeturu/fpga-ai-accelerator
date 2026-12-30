`timescale 1ns/1ps

// Reference core for this standalone Vivado project.
// 8-bit signed operands, full 16-bit product, 32-bit signed running sum.
(* use_dsp = "yes" *)
module mac (
    input  logic               clk,
    input  logic               rst,
    input  logic               enable,
    input  logic signed  [7:0] a,
    input  logic signed  [7:0] b,
    output logic signed [31:0] sum
);
    logic signed [15:0] product;
    logic signed [31:0] extended_product;

    assign product = a * b;
    assign extended_product = {{16{product[15]}}, product};

    // Synchronous reset has priority. With enable low, retain the old sum.
    always_ff @(posedge clk) begin
        if (rst)
            sum <= '0;
        else if (enable)
            sum <= sum + extended_product;
    end
endmodule
