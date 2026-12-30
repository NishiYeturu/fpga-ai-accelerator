`timescale 1ns/1ps
// Each row of the output-stationary mesh processes one 64-element vector.
// The 11 output tiles have four columns each. Tiles 0..7 compute the
// hidden layer, tiles 8..10 compute logits (two padded columns in tile 10).
module digit_engine (
    input  logic clk, rst, wr,
    input  logic [7:0] wr_addr, wr_data,
    input  logic start, fault_model,
    output logic done,
    output logic [15:0] cycles,
    output logic [15:0] predictions,
    output wire [1279:0] scores
);
    typedef enum logic [3:0] {IDLE, CLEAR, STREAM, PICK, ADD_BIAS,
                             LIMIT, MULTIPLY, WRITE_HIDDEN, FINISH} state_t;
    state_t state;
    logic [3:0] tile, slot;
    logic [6:0] phase;
    wire layer2 = tile >= 8;
    wire [6:0] depth = layer2 ? 7'd32 : 7'd64;
    wire [1:0] row_id = slot[3:2];
    wire [5:0] neuron = {tile, slot[1:0]};
    wire [3:0] digit_id = neuron[3:0];
    wire issue = (state == STREAM) && (phase < depth);
    wire clear = rst || state == CLEAR;
    wire [511:0] sums;

    // Four bytes at one K position per clock. One read port for all lanes.
    (* rom_style = "block" *) logic [31:0] weights [0:607];
    (* rom_style = "distributed" *) logic signed [15:0] biases [0:43];
    (* rom_style = "block" *) logic [31:0] fault_weights [0:607];
    (* rom_style = "distributed" *) logic signed [15:0] fault_biases [0:43];
    initial begin
        $readmemh("weights.mem", weights);
        $readmemh("biases.mem", biases);
        $readmemh("fault_weights.mem", fault_weights);
        $readmemh("fault_biases.mem", fault_biases);
    end
    wire [9:0] addr = layer2 ? {3'b100, tile[1:0], phase[4:0]}
                            : {tile, phase[5:0]};
    // Select one frozen parameter bank per transaction. Both networks reuse
    // the same 16 MACs and quantizer and have the same inference latency.
    logic use_fault;
    logic [31:0] wave_q, fault_q;
    always_ff @(posedge clk) begin
        if (start) use_fault <= fault_model;
        if (issue && !use_fault) wave_q <= weights[addr];
        if (issue && use_fault) fault_q <= fault_weights[addr];
    end
    wire [31:0] wq = use_fault ? fault_q : wave_q;

    // Each input lane is a separate small RAM. The synchronous reads align
    // with the weight ROM. Delay lane p by p more clocks for the mesh.
    logic [12:0] numerator;
    logic [24:0] scaled;
    wire [31:0] a, b;
    wire [3:0] valid;
    for (genvar p=0; p<4; p++) begin : lane
        (* ram_style = "distributed" *) logic [7:0] pixels [0:63];
        (* ram_style = "distributed" *) logic [7:0] hidden [0:31];
        logic [7:0] xq;
        always_ff @(posedge clk) begin
            if (wr && wr_addr[7:6] == p) pixels[wr_addr[5:0]] <= wr_data;
            if (state == WRITE_HIDDEN && row_id == p)
                hidden[neuron[4:0]] <= {1'b0, scaled[23:17]};
            if (issue)
                xq <= layer2 ? hidden[phase[4:0]] : pixels[phase[5:0]];
        end
        logic qvalid;
        always_ff @(posedge clk) begin
            if (clear) qvalid <= 0;
            else qvalid <= issue;
        end
        wire [16:0] delay_line [0:p];
        assign delay_line[0] = {qvalid, wq[8*p +: 8], xq};
        for (genvar j=0; j<p; j++) begin : skew
            logic [16:0] stage;
            always_ff @(posedge clk)
                if (clear) stage <= 0;
                else stage <= delay_line[j];
            assign delay_line[j+1] = stage;
        end
        assign {valid[p], b[8*p +: 8], a[8*p +: 8]} = delay_line[p];
    end
    grid4 mesh (.clk(clk), .rst(clear), .advance(state == STREAM),
                .a_in(a), .b_in(b), .valid_in(valid), .sums(sums));

    logic signed [31:0] product_sum, affine;
    logic signed [15:0] bias;
    logic signed [31:0] best [0:3];
    logic signed [31:0] logits [0:39];
    for (genvar t=0; t<40; t++) begin : export_score
        assign scores[t*32 +: 32] = logits[t];
    end
    // Split selection, bias addition and activation into separate cycles.
    // For a nonnegative preactivation z the desired value is
    // min(127, (z+23)/47). Saturation starts at z = 127*47-23 = 5946.
    always_ff @(posedge clk) begin
        if (rst) begin
            state <= IDLE;
            tile <= 0;
            slot <= 0;
            phase <= 0;
            done <= 0;
            cycles <= 0;
            predictions <= 0;
        end else begin
            done <= 0;
            if (state != IDLE) cycles <= cycles + 1'b1;
            case (state)
                IDLE: if (start) begin
                    cycles <= 0;
                    tile <= 0;
                    state <= CLEAR;
                end
                CLEAR: begin
                    phase <= 0;
                    slot <= 0;
                    state <= STREAM;
                end
                STREAM: begin
                    // One ROM cycle, K operands, six hops to the last PE.
                    if (phase == depth + 7'd6) state <= PICK;
                    else phase <= phase + 1'b1;
                end
                PICK: begin
                    product_sum <= sums[32*slot +: 32];
                    bias <= use_fault ? fault_biases[neuron] : biases[neuron];
                    state <= ADD_BIAS;
                end
                ADD_BIAS: begin
                    affine <= product_sum + {{16{bias[15]}},bias};
                    state <= LIMIT;
                end
                LIMIT: begin
                    if (!layer2) begin
                        if (affine < 0) numerator <= 0;
                        else if (affine >= 32'sd5946) numerator <= 13'd5969;
                        else numerator <= affine[12:0] + 13'd23;
                        state <= MULTIPLY;
                    end else begin
                        if (digit_id < 10) begin
                            logits[10*row_id + digit_id] <= affine;
                            // Return all ten scores but keep the four padded
                            // fault outputs out of the six-class argmax.
                            // Class zero seeds the signed comparison. Ties
                            // keep the first class.
                            if (digit_id == 0 || ((!use_fault || digit_id < 6)
                                    && affine > best[row_id])) begin
                                best[row_id] <= affine;
                                predictions[4*row_id +: 4] <= digit_id;
                            end
                        end
                        state <= FINISH;
                    end
                end
                MULTIPLY: begin
                    // Exact floor(n/47) for all n in [0,5969].
                    scaled <= numerator * 12'd2789;
                    state <= WRITE_HIDDEN;
                end
                WRITE_HIDDEN: state <= FINISH;
                FINISH: begin
                    if (slot != 15) begin
                        slot <= slot + 1'b1;
                        state <= PICK;
                    end else if (tile != 10) begin
                        tile <= tile + 1'b1;
                        state <= CLEAR;
                    end else begin
                        done <= 1;
                        state <= IDLE;
                    end
                end
                default: state <= IDLE;
            endcase
        end
    end
endmodule
