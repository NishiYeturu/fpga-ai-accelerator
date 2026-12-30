`timescale 1ns/1ps
// Nearest prototype classifier for four 8x8 masks: query, palm, fist, V.
// The host sends B3, 256 unsigned values (0..127), XOR of all prior bytes.
// We reply with 53, class index, three uint32 LE distances and their frame XOR.
module basys3_gestures #(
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

    typedef enum logic [3:0] {HEADER, PAYLOAD, CHECK, CLEAR, STREAM, NORMS,
                              SUBTRACT, COMPARE, PACK, SEND} state_t;
    state_t state;
    logic [7:0] count, rx_xor, tx_xor;
    logic [$clog2(GAP_CYCLES+1)-1:0] gap;
    logic [6:0] phase;
    logic invalid;
    logic [111:0] buffer_out;
    assign tx_valid = state == SEND;
    assign tx_data = count == 0 ? tx_xor : buffer_out[7:0];

    // Let M contain the query and three templates, one vector per row.
    // Feeding the same four lanes to both edges produces G = M * M^T.
    wire issue = state == STREAM && phase < 64;
    wire clear = rst || state == CLEAR;
    wire [31:0] operand;
    wire [3:0] valid;
    wire [511:0] sums;
    for (genvar p=0; p<4; p++) begin : lane
        (* ram_style = "distributed" *) logic [6:0] pixels [0:63];
        logic [6:0] data_q;
        logic valid_q;
        always_ff @(posedge clk) begin
            if (state == PAYLOAD && rx_valid && count[7:6] == p)
                pixels[count[5:0]] <= rx_data[6:0];
            if (issue) data_q <= pixels[phase[5:0]];
            valid_q <= clear ? 1'b0 : issue;
        end
        // Delay row p and column p by p clocks so each PE sees matching k.
        wire [7:0] delay_line [0:p];
        assign delay_line[0] = {valid_q, data_q};
        for (genvar j=0; j<p; j++) begin : skew
            logic [7:0] stage;
            always_ff @(posedge clk)
                if (clear) stage <= 0;
                else stage <= delay_line[j];
            assign delay_line[j+1] = stage;
        end
        assign valid[p] = delay_line[p][7];
        assign operand[8*p +: 8] = {1'b0,delay_line[p][6:0]};
    end
    grid4 mesh (.clk(clk), .rst(clear), .advance(state == STREAM),
                .a_in(operand), .b_in(operand), .valid_in(valid), .sums(sums));

    // d(x,t)^2 = G[0,0] + G[t,t] - 2*G[0,t].
    // Each dot product is bounded by 64*127*127 = 1,032,256.
    logic [31:0] norm_sum [0:2];
    logic [31:0] twice_dot [0:2];
    logic [31:0] dist_sq [0:2];
    for (genvar k=0; k<3; k++) begin : distances
        always_ff @(posedge clk) begin
            if (state == NORMS) begin
                norm_sum[k] <= sums[31:0] + sums[32*(5*(k+1)) +: 32];
                twice_dot[k] <= sums[32*(k+1) +: 32] << 1;
            end
            if (state == SUBTRACT) dist_sq[k] <= norm_sum[k] - twice_dot[k];
        end
    end

    // Default LEDs show the raw winner and whether any valid result exists.
    // Holding Down shows nonzero entries in the Gram matrix (bit 4*r+c).
    logic [1:0] winner;
    logic [2:0] last_class;
    logic has_result;
    logic [15:0] nonzero;
    assign led = view_pipe[1] ? nonzero : {has_result, 12'd0, last_class};
    always_ff @(posedge clk) begin
        if (rst) begin
            state <= HEADER;
            count <= 0;
            rx_xor <= 0;
            tx_xor <= 0;
            gap <= 0;
            phase <= 0;
            invalid <= 0;
            last_class <= 0;
            has_result <= 0;
            nonzero <= 0;
        end else begin
            if ((state == PAYLOAD || state == CHECK) && !rx_valid) begin
                if (gap == GAP_CYCLES-1) begin
                    gap <= 0;
                    state <= HEADER;
                end else gap <= gap + 1'b1;
            end else gap <= 0;
            case (state)
                HEADER: if (rx_valid && rx_data == 8'hB3) begin
                    count <= 0;
                    rx_xor <= rx_data;
                    invalid <= 0;
                    state <= PAYLOAD;
                end
                PAYLOAD: if (rx_valid) begin
                    invalid <= invalid || rx_data[7];
                    rx_xor <= rx_xor ^ rx_data;
                    if (count == 255) state <= CHECK;
                    count <= count + 1'b1;
                end
                CHECK: if (rx_valid) begin
                    if (invalid || rx_data != rx_xor) state <= HEADER;
                    else state <= CLEAR;
                end
                CLEAR: begin
                    phase <= 0;
                    state <= STREAM;
                end
                STREAM: begin
                    // One read cycle, 64 inputs and six hops to the final PE.
                    if (phase == 70) state <= NORMS;
                    else phase <= phase + 1'b1;
                end
                NORMS: state <= SUBTRACT;
                SUBTRACT: state <= COMPARE;
                COMPARE: begin
                    if (dist_sq[0] <= dist_sq[1] && dist_sq[0] <= dist_sq[2])
                        winner <= 0;
                    else if (dist_sq[1] <= dist_sq[2]) winner <= 1;
                    else winner <= 2;
                    state <= PACK;
                end
                PACK: begin
                    for (int idx=0; idx<16; idx++)
                        nonzero[idx] <= |sums[32*idx +: 32];
                    has_result <= 1;
                    last_class <= 3'b001 << winner;
                    buffer_out <= {dist_sq[2],dist_sq[1],dist_sq[0],6'b0,winner,8'h53};
                    count <= 14;
                    tx_xor <= 0;
                    state <= SEND;
                end
                SEND: if (tx_ready) begin
                    if (count == 0) state <= HEADER;
                    else begin
                        tx_xor <= tx_xor ^ buffer_out[7:0];
                        buffer_out <= {8'd0,buffer_out[111:8]};
                        count <= count - 1'b1;
                    end
                end
                default: state <= HEADER;
            endcase
        end
    end
endmodule
