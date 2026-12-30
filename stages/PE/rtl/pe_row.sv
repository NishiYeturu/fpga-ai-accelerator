`timescale 1ns/1ps

// Multiply one row of A by two columns of B. On each valid step the inputs
// are A[k], B[k,0], B[k,1]. One extra invalid step finishes the second sum.
module pe_row (
    input  logic clk, rst, advance, in_valid,
    input  logic signed [7:0] a, b0, b1,
    output wire signed [31:0] sum0, sum1,
    output wire signed [7:0] left_a, right_a
);
    wire signed [7:0] a01, a_exit;
    wire valid01, valid_exit;
    logic signed [7:0] b1_delayed;
    logic b1_valid;

    // A takes one accepted step to reach the right PE. Delay the matching
    // B[k,1] by exactly the same step. A stall freezes both paths.
    always_ff @(posedge clk) begin
        if (rst) begin
            b1_delayed <= '0;
            b1_valid   <= 1'b0;
        end else if (advance) begin
            b1_delayed <= b1;
            b1_valid   <= in_valid;
        end
    end

    pe left (
        .clk(clk), .rst(rst), .advance(advance),
        .a_in(a), .b_in(b0), .a_valid_in(in_valid), .b_valid_in(in_valid),
        .a_out(a01), .a_valid_out(valid01), .b_out(), .b_valid_out(),
        .sum(sum0)
    );
    pe right (
        .clk(clk), .rst(rst), .advance(advance),
        .a_in(a01), .b_in(b1_delayed),
        .a_valid_in(valid01), .b_valid_in(b1_valid),
        .a_out(a_exit), .a_valid_out(valid_exit), .b_out(), .b_valid_out(),
        .sum(sum1)
    );

    // Mask invalid data in the button-controlled forwarding view.
    assign left_a  = valid01    ? a01    : '0;
    assign right_a = valid_exit ? a_exit : '0;
endmodule
