`timescale 1ns/1ps

// Basys 3 manual MAC. Use the 100 MHz oscillator as the only clock.
// Set the switches before pressing center and leave them steady through the press.
module basys3_mac #(
    parameter integer DEBOUNCE_CYCLES = 1_000_000  // 10 ms at 100 MHz
) (
    input  logic        clk,
    input  logic [15:0] sw,
    input  logic        btnC,
    input  logic        btnU,
    input  logic        btnD,
    output logic [15:0] led
);

    // 1. The switches and buttons can change at any time. Each pin goes
    // through two flip-flops. Only the second stage drives the rest of the design.
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [18:0] meta = '0;
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [18:0] synced = '0;
    always_ff @(posedge clk) begin
        meta   <= {btnD, btnU, btnC, sw};
        synced <= meta;
    end

    // 2. Filter contact bounce on both press and release.
    logic center, clear, show_high;
    button_filter #(.STABLE_CYCLES(DEBOUNCE_CYCLES)) filter_c
        (.clk(clk), .sample(synced[16]), .level(center));
    button_filter #(.STABLE_CYCLES(DEBOUNCE_CYCLES)) filter_u
        (.clk(clk), .sample(synced[17]), .level(clear));
    button_filter #(.STABLE_CYCLES(DEBOUNCE_CYCLES)) filter_d
        (.clk(clk), .sample(synced[18]), .level(show_high));

    // 3. Generate one clock enable when the debounced center level rises.
    // Track center even while clearing so a held button cannot re-trigger.
    logic previous_center = 1'b0;
    logic startup = 1'b1;
    logic step;
    always_ff @(posedge clk) begin
        previous_center <= center;
        startup <= 1'b0;
    end
    assign step = center && !previous_center;

    // 4. Convert each 8-bit switch slice to a signed two's-complement number.
    logic signed [7:0] a, b;
    logic signed [31:0] sum;
    assign a = $signed(synced[7:0]);
    assign b = $signed(synced[15:8]);

    mac core (
        .clk(clk), .rst(startup || clear), .enable(step),
        .a(a), .b(b), .sum(sum)
    );

    // 5. Show one half of the stored sum. Changing the view never adds a product.
    assign led = show_high ? sum[31:16] : sum[15:0];
endmodule
