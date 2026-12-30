`timescale 1ns/1ps
// Basys 3, 100 MHz, 1 Mbaud UART. Each command finishes with a byte XOR.
// C5 | source | rate | xor -> 5C | source | rate | 512 uint16 LE | xor
// C6 | source | rate | falling | precode | level LE16 | xor ->
// 5D | source | rate | falling | precode | level LE16 | hit | 512 uint16 LE | xor
// C7 | case | variation | xor -> 5E | case | variation | 512 uint16 LE | xor
// E1 | 64 samples in [0,16] | xor -> 61 | cycles LE16 | label | 10 LE32 scores | xor
// E2 | 64 features in [0,16] | xor -> 62 | cycles LE16 | label | 10 LE32 scores | xor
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
    logic capturing, triggered_mode, replay, fault_model, invalid;
    logic falling;
    logic [1:0] precode;
    logic [11:0] level;
    logic [7:0] count, rx_xor, tx_xor;
    logic [$clog2(GAP_CYCLES+1)-1:0] gap;
    logic [2:0] source, rate;
    wire [11:0] adc_sample;
    wire adc_valid;
    scope_xadc frontend (.clk(clk), .rst(rst), .vauxp6(vauxp6),
                         .vauxn6(vauxn6), .sample(adc_sample), .valid(adc_valid));

    // E1 and E2 use the same mesh. The selected model gets only 64 data
    // values. No C7 metadata or replay controls go into the classifier.
    wire [15:0] predictions, cycles;
    wire [1279:0] scores;
    wire done;
    wire wr = (state == DATA_IN && !capturing && rx_valid) || state == PAD;
    digit_engine engine (
        .clk(clk), .rst(rst), .wr(wr), .wr_addr(count), .fault_model(fault_model),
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
    // Absolute retained-sample number keeps counting when BRAM wraps.
    // n=1023 is the last eligible edge. At most 383 more samples follow it.
    logic [10:0] sample_idx;
    wire [8:0] write_idx = sample_idx[8:0];
    logic [8:0] read_idx;
    wire [5:0] phase = write_idx[5:0];
    wire [5:0] tri_phase = phase[5] ? (6'd0 - phase) : phase;
    // For C7, source holds the case number, and rate holds the variation.
    // Each 512-sample record spans eight complete cycles. The affected cycle
    // is numbered from zero. The noise state advances only after sampling.
    logic [9:0] noise_state;
    wire affected = write_idx[8:6] == 3'd2 + {1'b0,rate[1:0]};
    wire [11:0] wave = sine(phase);
    wire [11:0] square = phase[5] ? 12'd848 : 12'd3248;
    // Register the disturbance generator before the capture mux. Its inputs
    // settle for hundreds of system clocks between successive C7 samples.
    logic [11:0] replay_sample;
    always_ff @(posedge clk) begin
        case (source)
            3'd1: replay_sample <= (affected && phase >= 40 && phase <= 42)
                                   ? 12'd4040 : wave;
            3'd2: replay_sample <= affected ? 12'd848 : square;
            3'd3: replay_sample <= wave + {2'b0,noise_state} - 12'd512;
            3'd4: replay_sample <= (wave < 1348) ? 12'd1348 :
                                   (wave > 2748) ? 12'd2748 : wave;
            3'd5: replay_sample <= affected ? ((phase >= 10 && phase <= 41)
                                   ? 12'd3248 : 12'd848) : square;
            3'd6: replay_sample <= square;
            default: replay_sample <= wave;
        endcase
    end
    logic [11:0] sample;
    always_comb begin
        if (replay) sample = replay_sample;
        else case (source)
            3'd1: sample = wave;
            3'd2: sample = square;
            3'd3: sample = 12'd848 + tri_phase * 12'd75;
            3'd4: sample = 12'd848 + phase * 12'd38;
            // One isolated pulse on the second pass through the buffer.
            3'd5: sample = (sample_idx >= 700 && sample_idx <= 711) ? 12'd3072 : 12'd1024;
            // UART logic levels, represented as codes, not analog voltages.
            3'd6: sample = {12{rx_pipe[1]}};
            default: sample = adc_sample;
        endcase
    end

    // Codes 0..4 keep ADC samples spaced 1,4,16,64,256 ticks apart.
    // There is no analog anti-alias filter or digital averaging here.
    logic [7:0] demo_count, dec_count, dec_limit;
    logic [25:0] watchdog;
    always_comb begin
        if (replay) dec_limit = 8'd3;  // C7 always runs at 100 MHz / 520.
        else case (rate)
            3'd0: dec_limit = 8'd0;
            3'd1: dec_limit = 8'd3;
            3'd2: dec_limit = 8'd15;
            3'd3: dec_limit = 8'd63;
            default: dec_limit = 8'd255;
        endcase
    end
    // UART mode always samples the synchronized RX pin at 10 MS/s.
    wire logic_rx = !replay && source == 6;
    wire sample_tick = demo_count == (logic_rx ? 8'd9 : 8'd129);
    wire tick = (!replay && source == 0) ? adc_valid : sample_tick;
    wire take = state == ACQUIRE && tick && (logic_rx || dec_count == dec_limit);
    wire [8:0] pre = {precode + 2'd1, 7'd0};
    // Register each retained value before edge detection. This separates
    // waveform generation from the comparator and capture-control paths.
    // The fastest input has ten clocks between consecutive retained values.
    logic pending;
    logic [11:0] retained, previous;
    logic hit;
    logic [8:0] post_left;
    // Ignore the five 0xFF preamble start bits. The test byte starts near
    // sample 504 for the normal back-to-back 1 Mbaud request.
    wire armed = logic_rx ? (sample_idx >= 450) : (sample_idx >= {2'd0,pre});
    wire crossing = falling ? (previous > level && retained <= level)
                            : (previous < level && retained >= level);
    wire fire = triggered_mode && !hit && armed && crossing;
    wire finish = !triggered_mode ? sample_idx == 511 :
                  hit ? post_left == 1 : (sample_idx == 1023 && !fire);
    (* ram_style = "block" *) logic [11:0] buffer_ram [0:511];
    logic [11:0] read_q;
    always_ff @(posedge clk) begin
        if (take) retained <= sample;
        if (pending) buffer_ram[write_idx] <= retained;
        if (state == RETURN_WAVE) read_q <= buffer_ram[read_idx];
    end

    logic [10:0] out_idx;
    logic [351:0] nn_shift;
    wire [10:0] last_byte = triggered_mode ? 11'd1032 : 11'd1027;
    wire high_byte = out_idx[0] == triggered_mode;
    wire past_header = out_idx >= (triggered_mode ? 11'd8 : 11'd3);
    assign tx_valid = state == RETURN_WAVE || state == RETURN_NN;
    always_comb begin
        if (state == RETURN_WAVE) begin
            if (out_idx == last_byte) tx_data = tx_xor;
            else if (past_header) tx_data = high_byte ? {4'd0, read_q[11:8]} : read_q[7:0];
            else begin
                case (out_idx[2:0])
                    0: tx_data = replay ? 8'h5E : triggered_mode ? 8'h5D : 8'h5C;
                    1: tx_data = {5'd0, source};
                    2: tx_data = {5'd0, rate};
                    3: tx_data = {7'd0, falling};
                    4: tx_data = {6'd0, precode};
                    5: tx_data = level[7:0];
                    6: tx_data = {4'd0, level[11:8]};
                    default: tx_data = {7'd0, hit};
                endcase
            end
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
            triggered_mode <= 0;
            replay <= 0;
            fault_model <= 0;
            noise_state <= 0;
            pending <= 0;
            falling <= 0;
            precode <= 0;
            level <= 0;
            hit <= 0;
            post_left <= 0;
            previous <= 0;
            invalid <= 0;
            source <= 0;
            rate <= 0;
            last_cycles <= 0;
            last_label <= 0;
            has_result <= 0;
            out_idx <= 0;
            read_idx <= 0;
            sample_idx <= 0;
            demo_count <= 0;
            dec_count <= 0;
            watchdog <= 0;
        end else begin
            pending <= take;
            // A missing payload or checksum byte cannot block later captures.
            if ((state == DATA_IN || state == CHECK) && !rx_valid) begin
                if (gap == GAP_CYCLES-1) begin
                    gap <= 0;
                    state <= HEADER;
                end else gap <= gap + 1'b1;
            end else gap <= 0;

            case (state)
                HEADER: if (rx_valid && (rx_data == 8'hC5 || rx_data == 8'hC6 ||
                                        rx_data == 8'hC7 || rx_data == 8'hE1 || rx_data == 8'hE2)) begin
                    capturing <= rx_data == 8'hC5 || rx_data == 8'hC6 || rx_data == 8'hC7;
                    triggered_mode <= rx_data == 8'hC6;
                    replay <= rx_data == 8'hC7;
                    fault_model <= rx_data == 8'hE2;
                    invalid <= 0;
                    rx_xor <= rx_data;
                    count <= 0;
                    state <= DATA_IN;
                end
                DATA_IN: if (rx_valid) begin
                    count <= count + 1'b1;
                    rx_xor <= rx_xor ^ rx_data;
                    if (capturing) begin
                        case (count)
                            0: begin
                                source <= rx_data[2:0];
                                if (rx_data > ((triggered_mode || replay) ? 6 : 4)) invalid <= 1;
                            end
                            1: begin
                                rate <= rx_data[2:0];
                                if (rx_data > (replay ? 3 : 4)) invalid <= 1;
                                if (!triggered_mode) state <= CHECK;
                            end
                            2: begin
                                falling <= rx_data[0];
                                if (rx_data > 1) invalid <= 1;
                            end
                            3: begin
                                precode <= rx_data[1:0];
                                if (rx_data > 2) invalid <= 1;
                            end
                            4: level[7:0] <= rx_data;
                            5: begin
                                level[11:8] <= rx_data[3:0];
                                if (rx_data > 15) invalid <= 1;
                                state <= CHECK;
                            end
                            default: state <= HEADER;
                        endcase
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
                        sample_idx <= 0;
                        noise_state <= 10'h2D3 ^ {8'd0,rate[1:0]};
                        hit <= 0;
                        post_left <= 0;
                        previous <= 0;
                        watchdog <= 0;
                        state <= ACQUIRE;
                    end else state <= PAD;
                end
                ACQUIRE: begin
                    // Abort a missing XADC stream after 671 ms at 100 MHz.
                    // Slowest legal capture is 1,407 * 256 * 130 clocks.
                    watchdog <= watchdog + 1'b1;
                    if (&watchdog) state <= HEADER;
                    demo_count <= sample_tick ? 0 : demo_count + 1'b1;
                    if (tick) dec_count <= take ? 8'd0 : dec_count + 1'b1;
                    if (take && replay)
                        noise_state <= {noise_state[8:0],noise_state[9]^noise_state[6]};
                    if (pending) begin
                        sample_idx <= sample_idx + 1'b1;
                        previous <= retained;
                        if (fire) begin
                            hit <= 1;
                            post_left <= 9'd511 - pre;
                        end else if (hit) post_left <= post_left - 1'b1;
                        if (finish) begin
                            state <= RETURN_WAVE;
                            // The oldest retained word follows the newest
                            // in the ring, even after multiple wraps.
                            read_idx <= write_idx + 1'b1;
                            out_idx <= 0;
                            tx_xor <= 0;
                        end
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
                    nn_shift <= {scores[319:0], 4'd0, predictions[3:0], cycles,
                                 (fault_model ? 8'h62 : 8'h61)};
                    tx_xor <= 0;
                    out_idx <= 0;
                    state <= RETURN_NN;
                end
                RETURN_WAVE: if (tx_ready) begin
                    if (out_idx == last_byte) state <= HEADER;
                    else begin
                        tx_xor <= tx_xor ^ tx_data;
                        out_idx <= out_idx + 1'b1;
                        // BRAM has a synchronous read. Each UART byte leaves
                        // at least one clock after advancing the read pointer.
                        if (past_header && high_byte) read_idx <= read_idx + 1'b1;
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
