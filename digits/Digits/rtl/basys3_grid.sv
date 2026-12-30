`timescale 1ns/1ps

// Basys 3. UART at 1,000,000 baud on the same 100 MHz clock as the array.
module basys3_grid #(
    parameter integer CLKS_PER_BIT = 100,
    // Retain the previous inter-byte timeout of 8.88832 ms at 100 MHz.
    parameter integer GAP_CYCLES = 888832
) (
    input  logic clk, btnU, btnD, rx,
    output wire tx,
    output wire [15:0] led
);
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [1:0] rx_pipe = 2'b11;
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [1:0] rst_pipe = 2'b11;
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [1:0] row_pipe = 0;
    always_ff @(posedge clk) begin
        rx_pipe  <= {rx_pipe[0], rx};
        rst_pipe <= {rst_pipe[0], btnU};
        row_pipe <= {row_pipe[0], btnD};
    end
    wire rst = rst_pipe[1];
    wire [7:0] rx_data, tx_data;
    wire rx_valid, tx_valid, tx_ready;
    uart_rx #(.CLKS_PER_BIT(CLKS_PER_BIT)) receiver (
        .clk(clk), .rst(rst), .rx_sync(rx_pipe[1]),
        .data(rx_data), .valid(rx_valid)
    );
    uart_tx #(.CLKS_PER_BIT(CLKS_PER_BIT)) sender (
        .clk(clk), .rst(rst), .data(tx_data), .valid(tx_valid),
        .ready(tx_ready), .tx(tx)
    );

    wire [15:0] top_led, bottom_led;
    grid_controller #(.GAP_CYCLES(GAP_CYCLES)) control (
        .clk(clk), .rst(rst), .rx_data(rx_data), .rx_valid(rx_valid),
        .tx_data(tx_data), .tx_valid(tx_valid), .tx_ready(tx_ready),
        .top_led(top_led), .bottom_led(bottom_led)
    );
    assign led = row_pipe[1] ? bottom_led : top_led;
endmodule

