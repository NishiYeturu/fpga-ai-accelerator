`timescale 1ns/1ps

// Input is already synchronized to clk by the board wrapper.
// Accept a new button level after STABLE_CYCLES consecutive differing samples.
module button_filter #(
    parameter integer STABLE_CYCLES = 1_000_000
) (
    input  logic clk,
    input  logic sample,
    output logic level = 1'b0
);
    localparam integer WIDTH = STABLE_CYCLES > 1 ? $clog2(STABLE_CYCLES) : 1;
    localparam logic [WIDTH-1:0] LAST = STABLE_CYCLES - 1;
    logic [WIDTH-1:0] count = '0;

    always_ff @(posedge clk) begin
        if (sample == level) begin
            count <= '0;
        end else if (count == LAST) begin
            level <= sample;
            count <= '0;
        end else begin
            count <= count + 1'b1;
        end
    end
endmodule
