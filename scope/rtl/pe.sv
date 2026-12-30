`timescale 1ns/1ps

// Each PE keeps its own running sum and forwards operands by one step.
// Data and validity travel together. On a stall, all state is retained.
module pe (
    input  logic clk, rst, advance,
    input  logic signed [7:0] a_in, b_in,
    input  logic a_valid_in, b_valid_in,
    output logic signed [7:0] a_out, b_out,
    output logic a_valid_out, b_valid_out,
    output wire signed [31:0] sum
);
    wire fire = advance && a_valid_in && b_valid_in;
    mac compute (
        .clk(clk), .rst(rst), .enable(fire),
        .a(a_in), .b(b_in), .sum(sum)
    );

    always_ff @(posedge clk) begin
        if (rst) begin
            a_out       <= '0;
            b_out       <= '0;
            a_valid_out <= 1'b0;
            b_valid_out <= 1'b0;
        end else if (advance) begin
            a_out       <= a_in;
            b_out       <= b_in;
            a_valid_out <= a_valid_in;
            b_valid_out <= b_valid_in;
        end
    end
endmodule
