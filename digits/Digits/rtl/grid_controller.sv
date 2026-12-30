`timescale 1ns/1ps

// One complete product per UART request. Keep input matrices on the board.
// A4 / A8, row-major A and B, payload XOR. Reply 54 / 58, tiles, payload XOR.
module grid_controller #(
    parameter integer GAP_CYCLES = 888832
) (
    input logic clk, rst,
    input logic [7:0] rx_data,
    input logic rx_valid, tx_ready,
    output logic [7:0] tx_data,
    output wire tx_valid,
    output logic [15:0] top_led, bottom_led
);
    typedef enum logic [3:0] {
        HEADER, RECEIVE, CHECK, PREPARE, COMPUTE, SNAPSHOT,
        TX_HEADER, TX_PAYLOAD, TX_CHECK
    } state_t;
    state_t state;
    logic wide;
    logic [1:0] tile;
    logic [3:0] phase;
    logic [6:0] byte_index;
    logic [7:0] checksum;
    logic [$clog2(GAP_CYCLES)-1:0] gap;
    wire collecting = state == RECEIVE || state == CHECK;
    (* SHREG_EXTRACT = "NO" *) logic [1023:0] operands;
    (* SHREG_EXTRACT = "NO" *) logic [511:0] reply;

    wire [31:0] a, b;
    wire [3:0] valid;
    wire [511:0] sums;
    grid_feeder feeder (
        .clk(clk), .wide(wide), .tile(tile), .phase(phase),
        .operands(operands), .a(a), .b(b), .valid(valid)
    );
    grid4 mesh (
        .clk(clk), .rst(rst || state == PREPARE), .advance(state == COMPUTE),
        .a_in(a), .b_in(b), .valid_in(valid), .sums(sums)
    );

    assign tx_valid = state == TX_HEADER || state == TX_PAYLOAD || state == TX_CHECK;
    always_comb begin
        case (state)
            TX_HEADER:  tx_data = wide ? 8'h58 : 8'h54;
            TX_PAYLOAD: tx_data = reply[7:0];
            default:    tx_data = checksum;
        endcase
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            state <= HEADER;
            wide <= 0;
            tile <= 0;
            phase <= 0;
            byte_index <= 0;
            gap <= 0;
            checksum <= 0;
            operands <= 0;
            reply <= 0;
            top_led <= 0;
            bottom_led <= 0;
        end else begin
            if (rx_valid || !collecting) gap <= 0;
            else gap <= gap + 1'b1;
            if (collecting && !rx_valid && gap == GAP_CYCLES - 1) begin
                state <= HEADER;
            end else case (state)
                HEADER: if (rx_valid && (rx_data == 8'hA4 || rx_data == 8'hA8)) begin
                    wide <= rx_data == 8'hA8;
                    checksum <= 0;
                    byte_index <= 0;
                    state <= RECEIVE;
                end
                RECEIVE: if (rx_valid) begin
                    operands <= {rx_data, operands[1023:8]};
                    checksum <= checksum ^ rx_data;
                    if (byte_index == (wide ? 127 : 31)) state <= CHECK;
                    else byte_index <= byte_index + 1'b1;
                end
                CHECK: if (rx_valid) begin
                    phase <= 0;
                    tile <= 0;
                    checksum <= 0;
                    if (rx_data == checksum) state <= PREPARE;
                    else state <= HEADER;
                end
                PREPARE: begin
                    // Clear the 16 running sums and register phase zero together.
                    phase <= 1;
                    state <= COMPUTE;
                end
                COMPUTE: begin
                    // Consume the previously registered wave. Bottom right
                    // receives its last term after K + 3 + 3 advances.
                    if (phase == (wide ? 14 : 10)) begin
                        phase <= 0;
                        state <= SNAPSHOT;
                    end else phase <= phase + 1'b1;
                end
                SNAPSHOT: begin
                    reply <= sums;
                    byte_index <= 0;
                    if (tile == 0) begin
                        top_led <= {sums[7:0], sums[39:32]};
                        bottom_led <= {sums[135:128], sums[167:160]};
                        state <= TX_HEADER;
                    end else state <= TX_PAYLOAD;
                end
                TX_HEADER: if (tx_ready) state <= TX_PAYLOAD;
                TX_PAYLOAD: if (tx_ready) begin
                    // Each tile contains 16 signed little-endian 32-bit words.
                    checksum <= checksum ^ reply[7:0];
                    reply <= {8'b0, reply[511:8]};
                    if (byte_index != 63) byte_index <= byte_index + 1'b1;
                    else if (wide && tile != 3) begin
                        // Compute the next tile while TX shifts the final byte.
                        tile <= tile + 1'b1;
                        state <= PREPARE;
                    end else state <= TX_CHECK;
                end
                TX_CHECK: if (tx_ready) state <= HEADER;
                default: state <= HEADER;
            endcase
        end
    end
endmodule
