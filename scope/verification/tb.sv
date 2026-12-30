`timescale 1ns/1ps
// Digital testbench. Do not compile rtl/scope_xadc.sv alongside this stub.
// A deterministic ramp makes skipped, duplicated and reordered samples visible.
module scope_xadc(
    input wire clk, rst, vauxp6, vauxn6,
    output reg [11:0] sample, output reg valid
);
    reg [7:0] ticks;
    always @(posedge clk) begin
        if (rst) begin
            ticks <= 0;
            valid <= 0;
            sample <= 0;
        end else begin
            valid <= ticks == 129;
            if (ticks == 129) begin
                sample <= sample + 1'b1;
                ticks <= 0;
            end else ticks <= ticks + 1'b1;
        end
    end
endmodule

module tb;
`ifdef REAL_BAUD
    localparam integer CLKS = 100, GAP = 888832;
`else
    localparam integer CLKS = 12, GAP = 600;
`endif
    logic clk = 0, btnU = 1, btnD = 0, rx = 1, quiet = 0;
    wire tx;
    wire [15:0] led;
    reg [11:0] period [0:255];
    reg [7:0] x [0:255];
    reg [31:0] scores [0:39];
    reg [11:0] fault_codes [0:14335];
    reg [7:0] fault_x [0:1791];
    reg [31:0] fault_scores [0:279];
    integer i;
    always #5 clk = ~clk;

    basys3_scope #(.CLKS_PER_BIT(CLKS), .GAP_CYCLES(GAP)) dut
        (.clk(clk), .btnU(btnU), .btnD(btnD), .rx(rx), .tx(tx), .led(led),
         .vauxp6(1'b0), .vauxn6(1'b0));

    always @(negedge clk)
        if (quiet && tx !== 1) $fatal(1, "Unexpected UART response");

    task automatic reset_board;
        begin
            btnU = 1;
            repeat (16) @(negedge clk);
            btnU = 0;
            repeat (16) @(negedge clk);
            if (tx !== 1 || led !== 0) $fatal(1, "Reset failed");
        end
    endtask

    task automatic send_byte(input logic [7:0] data);
        logic [9:0] frame;
        integer j;
        begin
            frame = {1'b1, data, 1'b0};
            for (j=0; j<10; j=j+1) begin
                rx = frame[j];
                repeat (CLKS) @(negedge clk);
            end
        end
    endtask

    task automatic recv_byte(output logic [7:0] data, input integer limit);
        integer timeout, j;
        begin
            timeout = limit;
            while (tx !== 0 && timeout > 0) begin
                @(negedge clk);
                timeout = timeout - 1;
            end
            repeat (CLKS/2) @(negedge clk);
            if (!timeout || tx !== 0) $fatal(1, "No valid start bit");
            for (j=0; j<8; j=j+1) begin
                repeat (CLKS) @(negedge clk);
                data[j] = tx;
            end
            repeat (CLKS) @(negedge clk);
            if (tx !== 1 || ^data === 1'bx) $fatal(1, "Stop bit or unknown data");
        end
    endtask

    task automatic capture(input integer source, input integer divider, input integer corrupt);
        logic [7:0] b, lo, checksum;
        integer n, code, prev, stride;
        begin
            quiet = 1;
            send_byte(8'hC5);
            send_byte(source[7:0]);
            send_byte(divider[7:0]);
            checksum = 8'hC5 ^ source[7:0] ^ divider[7:0];
            send_byte(checksum ^ corrupt[7:0]);
            if (corrupt || source > 4 || divider > 4) begin
                repeat (70000) @(negedge clk);
            end else begin
                quiet = 0;
                stride = 1 << (divider*2);
                recv_byte(b, 130*512*stride + 4096);
                if (b !== 8'h5C) $fatal(1, "Capture header mismatch");
                checksum = b;
                recv_byte(b, 2048);
                if (b !== source[7:0]) $fatal(1,"Source mismatch");
                checksum = checksum ^ b;
                recv_byte(b, 2048);
                if (b !== divider[7:0]) $fatal(1,"Divider mismatch");
                checksum = checksum ^ b;
                for (n=0; n<512; n=n+1) begin
                    recv_byte(lo, 2048);
                    recv_byte(b, 2048);
                    checksum = checksum ^ lo ^ b;
                    code = {b,lo};
                    if (code > 4095) $fatal(1,"Out-of-range sample");
                    if (source == 0) begin
                        if (n && code !== ((prev + stride) & 4095))
                            $fatal(1,"Sample %0d, expected stride %0d, got %0d -> %0d", n, stride, prev, code);
                    end else if (code !== {20'd0, period[(source-1)*64+n%64]})
                        $fatal(1,"Source %0d sample %0d mismatch, got %0d",source,n,code);
                    prev = code;
                end
                recv_byte(b, 2048);
                if (b !== checksum) $fatal(1,"Capture checksum mismatch");
                $display("PASS capture source %0d divider %0d",source,divider);
                quiet = 1;
                repeat (CLKS*12) @(negedge clk);
            end
            quiet = 0;
        end
    endtask

    // For periodic and pulse sources, edge_at is the absolute trigger index
    // from the stimulus definition, or -1 for a timeout. RX uses a 0x55 probe.
    task automatic trigger(input integer source, input integer falling,
                           input integer precode, input integer level,
                           input integer edge_at);
        logic [7:0] header [0:7];
        logic [7:0] b, lo, checksum;
        integer n, pre, t, expected;
        begin
            quiet = 1;
            pre = 128*(precode+1);
            header[0] = 8'hC6;
            header[1] = source[7:0];
            header[2] = 0;
            header[3] = falling[7:0];
            header[4] = precode[7:0];
            header[5] = level[7:0];
            header[6] = level[15:8];
            header[7] = edge_at >= 0;
            checksum = 0;
            for (n=0; n<7; n=n+1) begin
                send_byte(header[n]);
                checksum = checksum ^ header[n];
            end
            send_byte(checksum);
            if (source == 6 && edge_at >= 0) begin
                repeat (5) send_byte(8'hFF);
                send_byte(8'h55);
            end
            quiet = 0;
            header[0] = 8'h5D;
            checksum = 0;
            for (n=0; n<8; n=n+1) begin
                recv_byte(b, n==0 ? 190000 : 2048);
                if (b !== header[n]) $fatal(1, "C6 header byte %0d mismatch",n);
                checksum = checksum ^ b;
            end
            for (n=0; n<512; n=n+1) begin
                recv_byte(lo,2048);
                recv_byte(b,2048);
                checksum = checksum ^ lo ^ b;
                t = n + (edge_at < 0 ? 512 : edge_at-pre);
                if (source == 6) begin
                    // Relative to the probe's falling start edge. Shift by
                    // four complete frames so the remainder is nonnegative.
                    t = n-pre;
                    if (edge_at < 0 || t >= 100) expected = 4095;
                    else if (t < 0) expected = (t+400)%100 < 10 ? 0 : 4095;
                    else expected = (t/10)%2 == 0 ? 0 : 4095;
                end else if (source == 5) begin
                    expected = t >= 700 && t <= 711 ? 3072 : 1024;
                end else expected = period[(source-1)*64+t%64];
                if ({b,lo} !== expected[15:0]) $fatal(1, "C6 source %0d sample %0d mismatch",source,n);
            end
            recv_byte(b,2048);
            if (b !== checksum) $fatal(1,"C6 checksum mismatch");
            $display("PASS C6 source %0d falling %0d pre %0d hit %0d",source,falling,pre,header[7]);
            quiet = 1;
            repeat (CLKS*12) @(negedge clk);
            quiet = 0;
        end
    endtask

    task automatic replay(input integer row, input integer corrupt);
        logic [7:0] b, lo, checksum, source, variation;
        integer n;
        begin
            quiet = 1;
            source = row/4;
            variation = row%4;
            checksum = 8'hC7 ^ source ^ variation;
            send_byte(8'hC7);
            send_byte(source);
            send_byte(variation);
            send_byte(checksum ^ corrupt[7:0]);
            if (corrupt) begin
                repeat (270000) @(negedge clk);
            end else begin
                quiet = 0;
                recv_byte(b, 270000);
                if (b !== 8'h5E) $fatal(1,"C7 header mismatch");
                checksum = b;
                recv_byte(b,2048);
                if (b !== source) $fatal(1,"C7 source mismatch");
                checksum = checksum ^ b;
                recv_byte(b,2048);
                if (b !== variation) $fatal(1,"C7 variation mismatch");
                checksum = checksum ^ b;
                for (n=0; n<512; n=n+1) begin
                    recv_byte(lo,2048);
                    recv_byte(b,2048);
                    checksum = checksum ^ lo ^ b;
                    if ({b,lo} !== {4'b0,fault_codes[512*row+n]})
                        $fatal(1,"C7 row %0d sample %0d mismatch",row,n);
                end
                recv_byte(b,2048);
                if (b !== checksum) $fatal(1,"C7 checksum mismatch");
                $display("PASS C7 row %0d all 512 samples",row);
                quiet = 1;
                repeat (CLKS*12) @(negedge clk);
            end
            quiet = 0;
        end
    endtask

    task automatic classify(input integer row, input integer corrupt, input bit fault);
        logic [7:0] b, checksum, winner;
        logic [31:0] score;
        integer n,k;
        begin
            quiet = 1;
            checksum = fault ? 8'hE2 : 8'hE1;
            winner = fault ? (row/4)%6 : row;
            send_byte(checksum);
            for (n=0; n<64; n=n+1) begin
                b = (corrupt == 2 && n == 63) ? 8'd17 :
                    (fault ? fault_x[row*64+n] : x[row*64+n]);
                checksum = checksum ^ b;
                send_byte(b);
            end
            send_byte(checksum ^ (corrupt == 1 ? 8'h01 : 8'h00));
            if (corrupt) begin
                repeat (4096) @(negedge clk);
            end else begin
                quiet = 0;
                recv_byte(b, 4096);
                if (b !== (fault ? 8'h62 : 8'h61)) $fatal(1,"Classifier header mismatch");
                checksum = b;
                recv_byte(b, 2048);
                if (b !== 8'h78) $fatal(1,"Cycle count mismatch");
                checksum = checksum ^ b;
                recv_byte(b, 2048);
                if (b !== 8'h06) $fatal(1,"Cycle count mismatch");
                checksum = checksum ^ b;
                recv_byte(b, 2048);
                if (b !== winner) $fatal(1,"Class mismatch");
                checksum = checksum ^ b;
                for (n=0; n<10; n=n+1) begin
                    for (k=0; k<4; k=k+1) begin
                        recv_byte(b,2048);
                        checksum = checksum ^ b;
                        score[8*k+:8] = b;
                    end
                    if (score !== (fault ? fault_scores[10*row+n] : scores[10*row+n]))
                        $fatal(1, "Score %0d mismatch", n);
                end
                recv_byte(b,2048);
                if (b !== checksum) $fatal(1,"Classifier checksum mismatch");
                if (led !== (16'h8000 | (16'd1 << winner))) $fatal(1,"Class LED mismatch");
                btnD = 1;
                repeat (10) @(negedge clk);
                if (led !== 16'd1656) $fatal(1, "Cycle LED mismatch");
                btnD = 0;
                $display("PASS fault bank %0d class %0d and 10 scores", fault, winner);
                quiet = 1;
                repeat (CLKS*12) @(negedge clk);
            end
            quiet = 0;
        end
    endtask

    initial begin
        $readmemh("period.mem",period);
        $readmemh("x.mem",x);
        $readmemh("scores.mem",scores);
        $readmemh("fault_codes.mem",fault_codes);
        $readmemh("fault_x.mem",fault_x);
        $readmemh("fault_scores.mem",fault_scores);
        reset_board();
        quiet = 1;
        send_byte(8'hC5);
        send_byte(8'h02);
        repeat (GAP+2*CLKS) @(negedge clk);
        capture(1,0,1);
        capture(5,0,0);
        capture(1,5,0);
        classify(0,1,0);
        classify(0,2,0);
        classify(0,1,1);
        classify(0,2,1);
        replay(0,1);
        trigger(1,0,0,2048,128);
        trigger(1,1,1,2048,288);
        trigger(5,0,0,3072,700);
        trigger(5,1,2,1024,712);
        trigger(5,0,1,3500,-1);
        if (CLKS == 100) begin
            trigger(6,1,1,2048,504);
            trigger(6,1,0,2048,-1);
        end
        for (i=0; i<4; i=i+1) begin
            capture(i+1,0,0);
            classify(i,0,0);
        end
        for (i=0; i<28; i=i+1) begin
            replay(i,0);
            classify(i,0,1);
        end
        classify(1,0,0);
        capture(0,0,0);
        capture(0,1,0);
        send_byte(8'hC5);
        send_byte(8'h03);
        reset_board();
        classify(2,0,0);
        $display("PASS SCOPE digital paths, synthetic ADC, neural scores, UART");
        $finish;
    end
endmodule
