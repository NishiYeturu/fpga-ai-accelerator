`timescale 1ns/1ps
// Basys 3, 100 MHz, 1 Mbaud UART. Each command finishes with a byte XOR.
// C5 | source | rate | xor -> 5C | source | rate | 512 uint16 LE | xor
// E1 | 64 samples in [0,16] | xor -> 61 | cycles LE16 | label | 10 LE32 scores | xor
// The host waits for each complete response before starting the next command.
module basys3_scope #(
    parameter integer CLKS_PER_BIT = 100,
    parameter integer GAP_CYCLES = 888832
)(
    input logic clk, btnU, btnD, rx, vauxp6, vauxn6,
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
    wire [7:0] rx_data;
    wire rx_valid, tx_ready, tx_valid;
    logic [7:0] tx_data;
    uart_rx #(.CLKS_PER_BIT(CLKS_PER_BIT)) receiver (
        .clk(clk), .rst(rst), .rx_sync(rx_pipe[1]), .data(rx_data), .valid(rx_valid));
    uart_tx #(.CLKS_PER_BIT(CLKS_PER_BIT)) sender (
        .clk(clk), .rst(rst), .data(tx_data), .valid(tx_valid), .ready(tx_ready), .tx(tx));

    typedef enum logic [3:0] {HEADER, DATA_IN, CHECK, ACQUIRE, PAD, LAUNCH,
                              COMPUTE, RETURN_WAVE, RETURN_NN} state_t;
    state_t state;
    logic capturing, invalid;
    logic [7:0] count, rx_xor, tx_xor;
    logic [$clog2(GAP_CYCLES+1)-1:0] gap;
    logic [2:0] source, rate;
    wire [11:0] adc_sample;
    wire adc_valid;
    scope_xadc frontend (.clk(clk), .rst(rst), .vauxp6(vauxp6),
                         .vauxn6(vauxn6), .sample(adc_sample), .valid(adc_valid));

    // Reuse the digit project's mesh with the new waveform ROM. One row is
    // active per inference. The other three input rows are padded with zeros.
    wire [15:0] predictions, cycles;
    wire [1279:0] scores;
    wire done;
    wire wr = (state == DATA_IN && !capturing && rx_valid) || state == PAD;
    digit_engine engine (
        .clk(clk), .rst(rst), .wr(wr), .wr_addr(count),
        .wr_data(state == PAD ? 8'd0 : rx_data), .start(state == LAUNCH),
        .done(done), .cycles(cycles), .predictions(predictions), .scores(scores));
    logic [15:0] last_cycles;
    logic [9:0] last_label;
    logic has_result;
    assign led = view_pipe[1] ? last_cycles : {has_result, 5'd0, last_label};

    // Digital test waveforms, each 64 retained samples per cycle. The
    // incoming XADC pin pair is bypassed for these four sources.
    function automatic [11:0] sine(input logic [5:0] k);
        // round(2048 + 1200 sin(2 pi k / 64))
        case (k)
            6'd0: sine = 12'd2048;
            6'd1: sine = 12'd2166;
            6'd2: sine = 12'd2282;
            6'd3: sine = 12'd2396;
            6'd4: sine = 12'd2507;
            6'd5: sine = 12'd2614;
            6'd6: sine = 12'd2715;
            6'd7: sine = 12'd2809;
            6'd8: sine = 12'd2897;
            6'd9: sine = 12'd2976;
            6'd10: sine = 12'd3046;
            6'd11: sine = 12'd3106;
            6'd12: sine = 12'd3157;
            6'd13: sine = 12'd3196;
            6'd14: sine = 12'd3225;
            6'd15: sine = 12'd3242;
            6'd16: sine = 12'd3248;
            6'd17: sine = 12'd3242;
            6'd18: sine = 12'd3225;
            6'd19: sine = 12'd3196;
            6'd20: sine = 12'd3157;
            6'd21: sine = 12'd3106;
            6'd22: sine = 12'd3046;
            6'd23: sine = 12'd2976;
            6'd24: sine = 12'd2897;
            6'd25: sine = 12'd2809;
            6'd26: sine = 12'd2715;
            6'd27: sine = 12'd2614;
            6'd28: sine = 12'd2507;
            6'd29: sine = 12'd2396;
            6'd30: sine = 12'd2282;
            6'd31: sine = 12'd2166;
            6'd32: sine = 12'd2048;
            6'd33: sine = 12'd1930;
            6'd34: sine = 12'd1814;
            6'd35: sine = 12'd1700;
            6'd36: sine = 12'd1589;
            6'd37: sine = 12'd1482;
            6'd38: sine = 12'd1381;
            6'd39: sine = 12'd1287;
            6'd40: sine = 12'd1199;
            6'd41: sine = 12'd1120;
            6'd42: sine = 12'd1050;
            6'd43: sine = 12'd990;
            6'd44: sine = 12'd939;
            6'd45: sine = 12'd900;
            6'd46: sine = 12'd871;
            6'd47: sine = 12'd854;
            6'd48: sine = 12'd848;
            6'd49: sine = 12'd854;
            6'd50: sine = 12'd871;
            6'd51: sine = 12'd900;
            6'd52: sine = 12'd939;
            6'd53: sine = 12'd990;
            6'd54: sine = 12'd1050;
            6'd55: sine = 12'd1120;
            6'd56: sine = 12'd1199;
            6'd57: sine = 12'd1287;
            6'd58: sine = 12'd1381;
            6'd59: sine = 12'd1482;
            6'd60: sine = 12'd1589;
            6'd61: sine = 12'd1700;
            6'd62: sine = 12'd1814;
            6'd63: sine = 12'd1930;
        endcase
    endfunction
    logic [8:0] write_idx, read_idx;
    wire [5:0] phase = write_idx[5:0];
    wire [5:0] tri_phase = phase[5] ? (6'd0 - phase) : phase;
    logic [11:0] sample;
    always_comb begin
        case (source)
            3'd1: sample = sine(phase);
            3'd2: sample = phase[5] ? 12'd848 : 12'd3248;
            3'd3: sample = 12'd848 + tri_phase * 12'd75;
            3'd4: sample = 12'd848 + phase * 12'd38;
            default: sample = adc_sample;
        endcase
    end

    // Codes 0..4 keep ADC samples spaced 1,4,16,64,256 ticks apart.
    // There is no analog anti-alias filter or digital averaging here.
    logic [7:0] demo_count, dec_count, dec_limit;
    logic [24:0] watchdog;
    always_comb begin
        case (rate)
            3'd0: dec_limit = 8'd0;
            3'd1: dec_limit = 8'd3;
            3'd2: dec_limit = 8'd15;
            3'd3: dec_limit = 8'd63;
            default: dec_limit = 8'd255;
        endcase
    end
    wire tick = (source == 0) ? adc_valid : (demo_count == 129);
    wire take = state == ACQUIRE && tick && dec_count == dec_limit;
    (* ram_style = "block" *) logic [11:0] buffer_ram [0:511];
    logic [11:0] read_q;
    always_ff @(posedge clk) begin
        if (take) buffer_ram[write_idx] <= sample;
        if (state == RETURN_WAVE) read_q <= buffer_ram[read_idx];
    end

    logic [10:0] out_idx;
    logic [351:0] nn_shift;
    assign tx_valid = state == RETURN_WAVE || state == RETURN_NN;
    always_comb begin
        if (state == RETURN_WAVE) begin
            case (out_idx)
                0: tx_data = 8'h5C;
                1: tx_data = {5'd0, source};
                2: tx_data = {5'd0, rate};
                1027: tx_data = tx_xor;
                // Low byte of sample 0 has index 3, high byte index 4.
                default: tx_data = out_idx[0] ? read_q[7:0] : {4'd0, read_q[11:8]};
            endcase
        end else tx_data = (out_idx == 44) ? tx_xor : nn_shift[7:0];
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            state <= HEADER;
            count <= 0;
            gap <= 0;
            rx_xor <= 0;
            tx_xor <= 0;
            capturing <= 0;
            invalid <= 0;
            source <= 0;
            rate <= 0;
            last_cycles <= 0;
            last_label <= 0;
            has_result <= 0;
            out_idx <= 0;
            read_idx <= 0;
            write_idx <= 0;
            demo_count <= 0;
            dec_count <= 0;
            watchdog <= 0;
        end else begin
            // A missing payload or checksum byte cannot block later captures.
            if ((state == DATA_IN || state == CHECK) && !rx_valid) begin
                if (gap == GAP_CYCLES-1) begin
                    gap <= 0;
                    state <= HEADER;
                end else gap <= gap + 1'b1;
            end else gap <= 0;

            case (state)
                HEADER: if (rx_valid && (rx_data == 8'hC5 || rx_data == 8'hE1)) begin
                    capturing <= rx_data == 8'hC5;
                    invalid <= 0;
                    rx_xor <= rx_data;
                    count <= 0;
                    state <= DATA_IN;
                end
                DATA_IN: if (rx_valid) begin
                    count <= count + 1'b1;
                    rx_xor <= rx_xor ^ rx_data;
                    if (capturing) begin
                        if (rx_data > 4) invalid <= 1;
                        if (count == 0) source <= rx_data[2:0];
                        else begin
                            rate <= rx_data[2:0];
                            state <= CHECK;
                        end
                    end else begin
                        if (rx_data > 16) invalid <= 1;
                        if (count == 63) state <= CHECK;
                    end
                end
                CHECK: if (rx_valid) begin
                    if (invalid || rx_data != rx_xor) state <= HEADER;
                    else if (capturing) begin
                        demo_count <= 0;
                        dec_count <= 0;
                        write_idx <= 0;
                        watchdog <= 0;
                        state <= ACQUIRE;
                    end else state <= PAD;
                end
                ACQUIRE: begin
                    // Abort a missing XADC stream after 335 ms at 100 MHz.
                    // Slowest valid capture takes 170.4 ms.
                    watchdog <= watchdog + 1'b1;
                    if (&watchdog) state <= HEADER;
                    demo_count <= (demo_count == 129) ? 0 : demo_count + 1'b1;
                    if (tick) begin
                        if (take) begin
                            write_idx <= write_idx + 1'b1;
                            dec_count <= 0;
                            if (write_idx == 511) begin
                                state <= RETURN_WAVE;
                                read_idx <= 0;
                                out_idx <= 0;
                                tx_xor <= 0;
                            end
                        end else dec_count <= dec_count + 1'b1;
                    end
                end
                PAD: begin
                    if (count == 255) state <= LAUNCH;
                    count <= count + 1'b1;
                end
                LAUNCH: state <= COMPUTE;
                COMPUTE: if (done) begin
                    last_cycles <= cycles;
                    last_label <= 10'b1 << predictions[3:0];
                    has_result <= 1;
                    nn_shift <= {scores[319:0], 4'd0, predictions[3:0], cycles, 8'h61};
                    tx_xor <= 0;
                    out_idx <= 0;
                    state <= RETURN_NN;
                end
                RETURN_WAVE: if (tx_ready) begin
                    if (out_idx == 1027) state <= HEADER;
                    else begin
                        tx_xor <= tx_xor ^ tx_data;
                        out_idx <= out_idx + 1'b1;
                        // BRAM has a synchronous read. Each UART byte leaves
                        // at least one clock after advancing the read pointer.
                        if (out_idx >= 4 && !out_idx[0]) read_idx <= read_idx + 1'b1;
                    end
                end
                RETURN_NN: if (tx_ready) begin
                    if (out_idx == 44) state <= HEADER;
                    else begin
                        tx_xor <= tx_xor ^ tx_data;
                        out_idx <= out_idx + 1'b1;
                        nn_shift <= {8'h00, nn_shift[351:8]};
                    end
                end
                default: state <= HEADER;
            endcase
        end
    end
endmodule
