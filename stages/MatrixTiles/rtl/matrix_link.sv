`timescale 1ns/1ps

// One request at a time. Send A5, 8 input bytes, then their XOR.
// Return 5A, 16 result bytes, then their XOR. Both matrices use row order.
module matrix_link #(
    parameter integer GAP_CYCLES = 888832
) (
    input  logic clk, rst,
    input  logic [7:0] rx_data,
    input  logic rx_valid,
    output logic [7:0] tx_data,
    output wire tx_valid,
    input  logic tx_ready,
    output wire load, run,
    output wire [15:0] row_word,
    input  logic done,
    input  logic signed [31:0] c00, c01, c10, c11
);
    typedef enum logic [3:0] {
        WAIT_HEADER, RECEIVE, CHECK_REQUEST, LOAD_ROWS, START_ARRAY,
        WAIT_RESULT, SEND_HEADER, SEND_RESULTS, SEND_CHECK
    } state_t;
    state_t state;
    logic [63:0] request;
    logic [127:0] response;
    logic [7:0] check_byte;
    logic [3:0] index;
    logic [$clog2(GAP_CYCLES)-1:0] gap;
    wire collecting = state == RECEIVE || state == CHECK_REQUEST;

    // These four load strobes and one run strobe replace the five button presses.
    assign load = state == LOAD_ROWS;
    assign run = state == START_ARRAY;
    assign row_word = request[63:48];
    assign tx_valid = state == SEND_HEADER || state == SEND_RESULTS || state == SEND_CHECK;
    always_comb begin
        case (state)
            SEND_HEADER:  tx_data = 8'h5A;
            SEND_RESULTS: tx_data = response[7:0];
            default:      tx_data = check_byte;
        endcase
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            state <= WAIT_HEADER;
            request <= 0;
            response <= 0;
            check_byte <= 0;
            index <= 0;
            gap <= 0;
        end else begin
            if (!collecting || rx_valid) gap <= 0;
            else gap <= gap + 1'b1;

            // A truncated packet times out without changing the previous result.
            if (collecting && !rx_valid && gap == GAP_CYCLES - 1) begin
                state <= WAIT_HEADER;
            end else case (state)
                WAIT_HEADER: if (rx_valid && rx_data == 8'hA5) begin
                    check_byte <= 0;
                    index <= 0;
                    state <= RECEIVE;
                end
                RECEIVE: if (rx_valid) begin
                    // Shift the first byte toward the high end of the register.
                    request <= {request[55:0], rx_data};
                    check_byte <= check_byte ^ rx_data;
                    if (index == 7) state <= CHECK_REQUEST;
                    else index <= index + 1'b1;
                end
                CHECK_REQUEST: if (rx_valid) begin
                    index <= 0;
                    if (rx_data == check_byte) state <= LOAD_ROWS;
                    else state <= WAIT_HEADER;
                end
                LOAD_ROWS: begin
                    request <= {request[47:0], 16'b0};
                    if (index == 3) state <= START_ARRAY;
                    else index <= index + 1'b1;
                end
                START_ARRAY: state <= WAIT_RESULT;
                WAIT_RESULT: if (done) begin
                    // Low byte of c00 comes out first. Preserve the sign bits.
                    response <= {c11, c10, c01, c00};
                    index <= 0;
                    check_byte <= 0;
                    state <= SEND_HEADER;
                end
                // Advance only when the serializer accepts the current byte.
                SEND_HEADER: if (tx_ready) state <= SEND_RESULTS;
                SEND_RESULTS: if (tx_ready) begin
                    check_byte <= check_byte ^ response[7:0];
                    response <= {8'b0, response[127:8]};
                    if (index == 15) state <= SEND_CHECK;
                    else index <= index + 1'b1;
                end
                SEND_CHECK: if (tx_ready) state <= WAIT_HEADER;
                default: state <= WAIT_HEADER;
            endcase
        end
    end
endmodule
