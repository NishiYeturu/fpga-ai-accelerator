`timescale 1ns/1ps

// Basys 3, 100 MHz. 100,000,000 / 115,200 rounds to 868 clocks per bit.
module basys3_uart #(
    parameter integer CLKS_PER_BIT = 868
) (
    input  logic clk, btnU, rx,
    output wire tx,
    output wire [15:0] led
);
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [1:0] rx_pipe = 2'b11;
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [1:0] rst_pipe = 2'b11;
    always_ff @(posedge clk) begin
        rx_pipe <= {rx_pipe[0], rx};
        rst_pipe <= {rst_pipe[0], btnU};
    end
    wire rst = rst_pipe[1];
    wire [7:0] incoming;
    wire received, tx_ready;
    uart_rx #(.CLKS_PER_BIT(CLKS_PER_BIT)) receiver (
        .clk(clk), .rst(rst), .rx_sync(rx_pipe[1]),
        .data(incoming), .valid(received)
    );

    // One waiting byte in addition to the byte currently being transmitted.
    // This absorbs small clock differences during the short demo burst.
    logic [7:0] last_byte, count;
    logic pending;
    always_ff @(posedge clk) begin
        if (rst) begin
            last_byte <= 0;
            count <= 0;
            pending <= 0;
        end else if (received) begin
            last_byte <= incoming;
            count <= count + 1'b1;
            pending <= 1;
        end else if (tx_ready) pending <= 0;
    end
    uart_tx #(.CLKS_PER_BIT(CLKS_PER_BIT)) sender (
        .clk(clk), .rst(rst), .data(last_byte), .valid(pending),
        .ready(tx_ready), .tx(tx)
    );
    assign led = {count, last_byte};
endmodule
