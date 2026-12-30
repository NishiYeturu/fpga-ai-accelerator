`timescale 1ns/1ps

// Four rows are stored as {left signed byte, right signed byte}.
// Pulses step, run, and load are synchronous, each exactly one cycle.
module matrix_sequencer (
    input  logic clk, rst, step, run, load,
    input  logic [15:0] word_in,
    output wire signed [31:0] c00, c01, c10, c11,
    output wire done
);
    logic [15:0] a_top, a_bottom, b_top, b_bottom;
    logic [1:0] load_index;
    logic [2:0] phase;
    logic busy;
    // Phase 4 begins after the bottom-right PE stores its final sum.
    assign done = (phase == 3'd4);

    // Reset, then load, then run, then step in order of priority.
    wire write_row = load && !busy;
    wire start = run && !busy && !write_row;
    wire clear_mesh = rst || write_row || start;
    wire advance = !clear_mesh && (phase < 3'd4) && (busy || step);

    always_ff @(posedge clk) begin
        if (rst) begin
            a_top    <= {8'd2, 8'd4};
            a_bottom <= {8'd6, 8'd8};
            b_top    <= {8'd1, 8'd3};
            b_bottom <= {8'd5, 8'd7};
            load_index <= 0;
            phase <= 0;
            busy <= 0;
        end else if (write_row) begin
            case (load_index)
                2'd0: a_top    <= word_in;
                2'd1: a_bottom <= word_in;
                2'd2: b_top    <= word_in;
                2'd3: b_bottom <= word_in;
            endcase
            load_index <= load_index + 2'd1;
            phase <= 0;
        end else if (start) begin
            // The start edge clears the accumulators. The next four edges run.
            load_index <= 0;
            phase <= 0;
            busy <= 1;
        end else if (advance) begin
            phase <= phase + 3'd1;
            load_index <= 0;
            if (phase == 3'd3)
                busy <= 0;
        end
    end

    logic signed [7:0] a0, a1, b0, b1;
    logic first_pair_valid, second_pair_valid;

    // Feed row 1 of A and column 1 of B one step later.
    // In phase 3 every external input is invalid, but the mesh still advances.
    always_comb begin
        a0 = '0;
        a1 = '0;
        b0 = '0;
        b1 = '0;
        first_pair_valid = 0;
        second_pair_valid = 0;
        case (phase)
            3'd0: begin
                a0 = a_top[15:8];
                b0 = b_top[15:8];
                first_pair_valid = 1;
            end
            3'd1: begin
                a0 = a_top[7:0];
                a1 = a_bottom[15:8];
                b0 = b_bottom[15:8];
                b1 = b_top[7:0];
                first_pair_valid = 1;
                second_pair_valid = 1;
            end
            3'd2: begin
                a1 = a_bottom[7:0];
                b1 = b_bottom[7:0];
                second_pair_valid = 1;
            end
            default: begin end
        endcase
    end

    systolic_array mesh (
        .clk(clk), .rst(clear_mesh), .advance(advance),
        .a0(a0), .a1(a1), .b0(b0), .b1(b1),
        .a0_valid(first_pair_valid), .b0_valid(first_pair_valid),
        .a1_valid(second_pair_valid), .b1_valid(second_pair_valid),
        .c00(c00), .c01(c01), .c10(c10), .c11(c11)
    );
endmodule
