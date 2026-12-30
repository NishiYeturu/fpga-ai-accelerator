`timescale 1ns/1ps

// Select four rows of A and four columns of B for one output tile.
// The next input to lane p at time t uses inner index t-p.
module grid_feeder (
    input  logic clk, wide,
    input  logic [1:0] tile,
    input  logic [3:0] phase,
    input  logic [1023:0] operands,
    output logic [31:0] a, b,
    output logic [3:0] valid
);
    // Each received byte enters the high end of the buffer. With 4x4
    // inputs only the top 32 bytes are live. With 8x8 all 128 are live.
    for (genvar p = 0; p < 4; p++) begin : lanes
        wire [63:0] a8, b8;
        wire [31:0] a4, b4;
        for (genvar k = 0; k < 8; k++) begin : long_vector
            localparam integer AI = 8*(8*p+k);
            localparam integer BI = 8*(64+8*k+p);
            assign a8[8*k +: 8] = tile[1] ? operands[AI+256 +: 8] : operands[AI +: 8];
            assign b8[8*k +: 8] = tile[0] ? operands[BI+32 +: 8] : operands[BI +: 8];
        end
        for (genvar k = 0; k < 4; k++) begin : short_vector
            assign a4[8*k +: 8] = operands[768+8*(4*p+k) +: 8];
            assign b4[8*k +: 8] = operands[896+8*(4*k+p) +: 8];
        end
        wire [3:0] offset = phase - p;
        // Register selections before the multipliers. Wrapped offsets are
        // ignored via valid while this lane is waiting or has finished.
        always_ff @(posedge clk) begin
            a[8*p +: 8] <= wide ? a8[8*offset[2:0] +: 8] : a4[8*offset[1:0] +: 8];
            b[8*p +: 8] <= wide ? b8[8*offset[2:0] +: 8] : b4[8*offset[1:0] +: 8];
            valid[p] <= offset < (wide ? 4'd8 : 4'd4);
        end
    end
endmodule
