`timescale 1ns/1ps

// Basys 3: one accepted button press advances both PEs together.
module basys3_pe_row #(
    parameter integer DEBOUNCE_CYCLES = 1_000_000  // 10 ms at 100 MHz
) (
    input  logic clk, btnC, btnU, btnR, btnD,
    input  logic [15:0] sw,
    output logic [15:0] led
);
    // Asynchronous inputs. Let the switches settle before each press.
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [19:0] meta = '0;
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [19:0] synced = '0;
    always_ff @(posedge clk) begin
        meta   <= {btnD, btnR, btnU, btnC, sw};
        synced <= meta;
    end

    logic center, clear, right, view_a;
    button_filter #(.STABLE_CYCLES(DEBOUNCE_CYCLES)) center_filter
        (.clk(clk), .sample(synced[16]), .level(center));
    button_filter #(.STABLE_CYCLES(DEBOUNCE_CYCLES)) clear_filter
        (.clk(clk), .sample(synced[17]), .level(clear));
    button_filter #(.STABLE_CYCLES(DEBOUNCE_CYCLES)) right_filter
        (.clk(clk), .sample(synced[18]), .level(right));
    button_filter #(.STABLE_CYCLES(DEBOUNCE_CYCLES)) display_filter
        (.clk(clk), .sample(synced[19]), .level(view_a));

    logic center_q = 1'b0;
    logic right_q = 1'b0;
    logic startup = 1'b1;
    always_ff @(posedge clk) begin
        center_q <= center;
        right_q  <= right;
        startup  <= 1'b0;
    end

    // Each rising edge is a one-cycle enable. Right wins on a tie.
    wire push = center && !center_q;
    wire drain = right && !right_q;
    wire signed [7:0] a  = $signed(synced[7:0]);
    // There are only 16 switches. Sign-extend two 4-bit weights to 8 bits.
    wire signed [7:0] b0 = {{4{synced[15]}}, synced[15:12]};
    wire signed [7:0] b1 = {{4{synced[11]}}, synced[11:8]};

    wire signed [31:0] sum0, sum1;
    wire signed [7:0] left_a, right_a;
    pe_row row (
        .clk(clk), .rst(startup || clear), .advance(push || drain),
        .in_valid(push && !drain), .a(a), .b0(b0), .b1(b1),
        .sum0(sum0), .sum1(sum1), .left_a(left_a), .right_a(right_a)
    );

    // Left 8 LEDs correspond to PE0. Right 8 LEDs correspond to PE1.
    // The down button shows the two forwarding registers. Each sum view
    // displays only bits 7:0. Keep the training examples small.
    assign led = view_a ? {left_a, right_a} : {sum0[7:0], sum1[7:0]};
endmodule
