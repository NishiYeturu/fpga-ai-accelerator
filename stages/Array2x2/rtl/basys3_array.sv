`timescale 1ns/1ps

// Basys 3 board controls. clk is the only clock in this design.
module basys3_array #(
    parameter integer DEBOUNCE_CYCLES = 1_000_000
) (
    input logic clk, btnC, btnU, btnR, btnL, btnD,
    input logic [15:0] sw,
    output logic [15:0] led
);
    // Settle the multibit switches before pressing Load. Buttons are active high.
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [20:0] meta = '0;
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [20:0] synced = '0;
    always_ff @(posedge clk) begin
        meta   <= {btnD, btnL, btnR, btnU, btnC, sw};
        synced <= meta;
    end

    wire center, up, right, left, down;
    button_filter #(.STABLE_CYCLES(DEBOUNCE_CYCLES)) filter_center
        (.clk(clk), .sample(synced[16]), .level(center));
    button_filter #(.STABLE_CYCLES(DEBOUNCE_CYCLES)) filter_up
        (.clk(clk), .sample(synced[17]), .level(up));
    button_filter #(.STABLE_CYCLES(DEBOUNCE_CYCLES)) filter_right
        (.clk(clk), .sample(synced[18]), .level(right));
    button_filter #(.STABLE_CYCLES(DEBOUNCE_CYCLES)) filter_left
        (.clk(clk), .sample(synced[19]), .level(left));
    button_filter #(.STABLE_CYCLES(DEBOUNCE_CYCLES)) filter_down
        (.clk(clk), .sample(synced[20]), .level(down));

    logic center_q = 0, right_q = 0, left_q = 0;
    logic startup = 1;
    always_ff @(posedge clk) begin
        center_q <= center;
        right_q <= right;
        left_q <= left;
        startup <= 0;
    end

    wire signed [31:0] c00, c01, c10, c11;
    matrix_sequencer control (
        .clk(clk), .rst(startup || up),
        .step(center && !center_q),
        .run(right && !right_q),
        .load(left && !left_q),
        .word_in(synced[15:0]),
        .c00(c00), .c01(c01), .c10(c10), .c11(c11)
    );

    // Echo the switch word during load. For results each LED bank is one byte.
    // The mesh exposes 32-bit sums. The display shows only the low byte of each.
    always_comb begin
        if (left && !up)
            led = synced[15:0];
        else if (down)
            led = {c10[7:0], c11[7:0]};
        else
            led = {c00[7:0], c01[7:0]};
    end
endmodule
