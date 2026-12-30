`timescale 1ns/1ps

// Basys 3. UART at 115200 baud on the same 100 MHz clock as the array.
module basys3_link #(
    parameter integer CLKS_PER_BIT = 868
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

    wire load, run, done;
    wire [15:0] row_word;
    wire signed [31:0] c00, c01, c10, c11;
    matrix_link #(.GAP_CYCLES(1024 * CLKS_PER_BIT)) link_control (
        .clk(clk), .rst(rst),
        .rx_data(rx_data), .rx_valid(rx_valid),
        .tx_data(tx_data), .tx_valid(tx_valid), .tx_ready(tx_ready),
        .load(load), .run(run), .row_word(row_word), .done(done),
        .c00(c00), .c01(c01), .c10(c10), .c11(c11)
    );
    matrix_sequencer engine (
        .clk(clk), .rst(rst), .step(1'b0), .run(run), .load(load),
        .word_in(row_word), .done(done),
        .c00(c00), .c01(c01), .c10(c10), .c11(c11)
    );

    // Python receives all 32 bits of every result. Each LED bank shows eight.
    assign led = row_pipe[1] ? {c10[7:0], c11[7:0]} : {c00[7:0], c01[7:0]};
endmodule
