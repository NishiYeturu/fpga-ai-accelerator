`timescale 1ns/1ps

// One start bit, eight data bits (bit 0 first), no parity, one stop bit.
// rx_sync has already passed through the two flip-flops in the board wrapper.
module uart_rx #(
    parameter integer CLKS_PER_BIT = 868
) (
    input  logic clk, rst, rx_sync,
    output logic [7:0] data,
    output logic valid
);
    localparam integer HALF = CLKS_PER_BIT / 2;
    typedef enum logic [2:0] {IDLE, START, PAYLOAD, STOP, RECOVER} state_t;
    state_t state;
    logic [$clog2(CLKS_PER_BIT)-1:0] timer;
    logic [2:0] bit_index;
    logic [7:0] bits;

    always_ff @(posedge clk) begin
        valid <= 0;
        if (rst) begin
            state <= IDLE;
            timer <= 0;
            bit_index <= 0;
            data <= 0;
            bits <= 0;
        end else begin
            case (state)
                IDLE: if (!rx_sync) begin
                    timer <= HALF - 1;
                    state <= START;
                end
                START: if (timer != 0) timer <= timer - 1'b1;
                       else if (rx_sync) state <= IDLE; // short glitch
                       else begin
                           timer <= CLKS_PER_BIT - 1;
                           bit_index <= 0;
                           state <= PAYLOAD;
                       end
                PAYLOAD: if (timer != 0) timer <= timer - 1'b1;
                         else begin
                             bits[bit_index] <= rx_sync;
                             timer <= CLKS_PER_BIT - 1;
                             if (bit_index == 7) state <= STOP;
                             else bit_index <= bit_index + 1'b1;
                         end
                STOP: if (timer != 0) timer <= timer - 1'b1;
                      else if (rx_sync) begin
                          data <= bits;
                          valid <= 1;
                          state <= IDLE;
                      end else state <= RECOVER;
                // Discard a frame with a bad stop bit. Wait for idle high.
                RECOVER: if (rx_sync) state <= IDLE;
                default: state <= IDLE;
            endcase
        end
    end
endmodule
