`timescale 1ns/1ps

// The sender accepts a byte on a rising edge when both valid and ready are 1.
module uart_tx #(
    parameter integer CLKS_PER_BIT = 868
) (
    input logic clk, rst,
    input logic [7:0] data,
    input logic valid,
    output wire ready, tx
);
    logic [9:0] frame;
    logic [3:0] remaining;
    logic [$clog2(CLKS_PER_BIT)-1:0] timer;
    assign tx = frame[0];
    // A new start bit may immediately follow the last clock of a stop bit.
    assign ready = (remaining == 0) || (remaining == 1 && timer == 0);

    always_ff @(posedge clk) begin
        if (rst) begin
            frame <= '1;
            remaining <= 0;
            timer <= 0;
        end else if (valid && ready) begin
            frame <= {1'b1, data, 1'b0};
            remaining <= 10;
            timer <= CLKS_PER_BIT - 1;
        end else if (remaining != 0) begin
            if (timer != 0) timer <= timer - 1'b1;
            else begin
                frame <= {1'b1, frame[9:1]};
                remaining <= remaining - 1'b1;
                timer <= CLKS_PER_BIT - 1;
            end
        end
    end
endmodule
