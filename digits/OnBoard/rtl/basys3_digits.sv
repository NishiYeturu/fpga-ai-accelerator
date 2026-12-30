`timescale 1ns/1ps
// Single-clock Basys 3 interface. Stop and wait for the reply to each frame.
module basys3_digits #(
    parameter integer CLKS_PER_BIT = 100,
    parameter integer GAP_CYCLES = 888832
) (
    input logic clk, btnU, btnD, rx,
    output wire tx,
    output wire [15:0] led
);
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [1:0] rx_pipe = 2'b11;
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [1:0] rst_pipe = 2'b11;
    (* ASYNC_REG = "TRUE", SHREG_EXTRACT = "NO" *) logic [1:0] view_pipe = 0;
    always_ff @(posedge clk) begin
        rx_pipe   <= {rx_pipe[0], rx};
        rst_pipe  <= {rst_pipe[0], btnU};
        view_pipe <= {view_pipe[0], btnD};
    end
    wire rst = rst_pipe[1];
    wire [7:0] rx_data, tx_data;
    wire rx_valid, tx_valid, tx_ready;
    uart_rx #(.CLKS_PER_BIT(CLKS_PER_BIT)) receiver (
        .clk(clk), .rst(rst), .rx_sync(rx_pipe[1]), .data(rx_data), .valid(rx_valid));
    uart_tx #(.CLKS_PER_BIT(CLKS_PER_BIT)) sender (
        .clk(clk), .rst(rst), .data(tx_data), .valid(tx_valid), .ready(tx_ready), .tx(tx));

    typedef enum logic [2:0] {HEADER, PIXELS, CHECK, PAD, LAUNCH, COMPUTE, SEND} state_t;
    state_t state;
    logic four, detailed, invalid;
    logic [7:0] count, rx_xor, tx_xor;
    logic [$clog2(GAP_CYCLES+1)-1:0] gap;
    logic [1335:0] buffer_out;
    wire [15:0] predictions, cycles;
    wire [1279:0] scores;
    wire done;
    wire wr = (state == PIXELS && rx_valid) || state == PAD;
    wire [7:0] wr_data = state == PAD ? 8'd0 : rx_data;
    digit_engine engine (
        .clk(clk), .rst(rst), .wr(wr), .wr_addr(count), .wr_data(wr_data),
        .start(state == LAUNCH), .done(done), .cycles(cycles),
        .predictions(predictions), .scores(scores));

    // Show the first result, including digit zero, as one LED out of ten.
    // Hold Down to display elapsed core clocks as a binary number.
    logic [15:0] last_cycles;
    logic [9:0] last_digit;
    logic has_result;
    assign led = view_pipe[1] ? last_cycles : {has_result, 5'd0, last_digit};
    assign tx_valid = state == SEND;
    assign tx_data = count == 0 ? tx_xor : buffer_out[7:0];
    wire [7:0] reply_header = {detailed ? 4'h6 : 4'h7, four ? 4'h4 : 4'h1};
    wire [31:0] labels = {4'd0,predictions[15:12],4'd0,predictions[11:8],
                          4'd0,predictions[7:4],4'd0,predictions[3:0]};

    always_ff @(posedge clk) begin
        if (rst) begin
            state <= HEADER;
            count <= 0;
            gap <= 0;
            rx_xor <= 0;
            tx_xor <= 0;
            invalid <= 0;
            four <= 0;
            detailed <= 0;
            last_digit <= 0;
            last_cycles <= 0;
            has_result <= 0;
        end else begin
            if ((state == PIXELS || state == CHECK) && !rx_valid) begin
                if (gap == GAP_CYCLES-1) begin
                    gap <= 0;
                    state <= HEADER;
                end else gap <= gap + 1'b1;
            end else gap <= 0;
            case (state)
                HEADER: if (rx_valid && (rx_data == 8'hD1 || rx_data == 8'hD4 ||
                                         rx_data == 8'hE1 || rx_data == 8'hE4)) begin
                    four <= rx_data[2];
                    detailed <= (rx_data[7:4] == 4'hE);
                    rx_xor <= rx_data;
                    count <= 0;
                    invalid <= 0;
                    state <= PIXELS;
                end
                PIXELS: if (rx_valid) begin
                    if (rx_data > 16) invalid <= 1;
                    rx_xor <= rx_xor ^ rx_data;
                    if (count == (four ? 8'd255 : 8'd63)) state <= CHECK;
                    count <= count + 1'b1;
                end
                CHECK: if (rx_valid) begin
                    if (invalid || rx_data != rx_xor) state <= HEADER;
                    else state <= four ? LAUNCH : PAD;
                end
                PAD: begin
                    if (count == 255) state <= LAUNCH;
                    count <= count + 1'b1;
                end
                LAUNCH: state <= COMPUTE;
                COMPUTE: if (done) begin
                    last_digit <= 10'b1 << predictions[3:0];
                    last_cycles <= cycles;
                    has_result <= 1;
                    tx_xor <= 0;
                    // LSB first. Compact mode stops after the predicted digits.
                    if (four) begin
                        buffer_out <= {scores, labels, cycles, reply_header};
                        count <= detailed ? 8'd167 : 8'd7;
                    end else begin
                        buffer_out <= {984'd0, scores[319:0], labels[7:0], cycles, reply_header};
                        count <= detailed ? 8'd44 : 8'd4;
                    end
                    state <= SEND;
                end
                SEND: if (tx_ready) begin
                    if (count == 0) state <= HEADER;
                    else begin
                        tx_xor <= tx_xor ^ buffer_out[7:0];
                        buffer_out <= {8'd0,buffer_out[1335:8]};
                        count <= count - 1'b1;
                    end
                end
                default: state <= HEADER;
            endcase
        end
    end
endmodule
