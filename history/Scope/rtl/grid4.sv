`timescale 1ns/1ps

// Output-stationary 4x4 mesh. One signed 32-bit sum per PE.
// The least significant byte of each input bus goes to lane zero.
module grid4 (
    input  logic clk, rst, advance,
    input  logic [31:0] a_in, b_in,
    input  logic [3:0] valid_in,
    output wire [511:0] sums
);
    wire signed [7:0] east [0:3][0:4];
    wire signed [7:0] south [0:4][0:3];
    wire east_valid [0:3][0:4];
    wire south_valid [0:4][0:3];

    for (genvar lane = 0; lane < 4; lane++) begin : boundary
        assign east[lane][0] = a_in[8*lane +: 8];
        assign east_valid[lane][0] = valid_in[lane];
        assign south[0][lane] = b_in[8*lane +: 8];
        assign south_valid[0][lane] = valid_in[lane];
    end

    for (genvar row = 0; row < 4; row++) begin : rows
        for (genvar col = 0; col < 4; col++) begin : cols
            pe cell_pe (
                .clk(clk), .rst(rst), .advance(advance),
                .a_in(east[row][col]), .b_in(south[row][col]),
                .a_valid_in(east_valid[row][col]), .b_valid_in(south_valid[row][col]),
                .a_out(east[row][col+1]), .b_out(south[row+1][col]),
                .a_valid_out(east_valid[row][col+1]), .b_valid_out(south_valid[row+1][col]),
                .sum(sums[32*(4*row+col) +: 32])
            );
        end
    end
endmodule
