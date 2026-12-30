`timescale 1ns/1ps
// Run vectors.py in the simulator working directory before running this top.
// Default: core, then UART. +CORE_ONLY and +UART_ONLY run just one suite.
// +CYCLES=<decimal> pins the expected latency, including in UART-only mode.
// Define CORE_SIM to compile without the board, GATE_SIM for a board netlist.
// +SMOKE tests only one D1 in the UART suite.
module tb;
    logic clk = 0;
    always #5 clk = ~clk;
    logic [7:0] pixels [0:368*64-1];
    logic signed [31:0] golden [0:368*10-1];
    logic [3:0] guesses [0:367];
    integer latency;

`ifndef GATE_SIM
    logic rst = 1, wr = 0, start = 0;
    logic [7:0] wr_addr = 0, wr_data = 0;
    wire done;
    wire [15:0] cycles, predictions;
    wire [1279:0] scores;
    digit_engine core (.clk(clk), .rst(rst), .wr(wr), .wr_addr(wr_addr),
        .wr_data(wr_data), .start(start), .done(done), .cycles(cycles),
        .predictions(predictions), .scores(scores));

    // Drive and sample on falling edges, clear of the DUT's rising edges.
    task automatic launch(input integer base);
        integer j;
        begin
            wr = 1;
            for (j = 0; j < 256; j = j+1) begin
                wr_addr = j;
                wr_data = pixels[64*base+j];
                @(negedge clk);
            end
            wr = 0;
            start = 1;
            @(negedge clk);
            start = 0;
        end
    endtask

    task automatic test_core;
        integer base, j, elapsed;
        logic signed [31:0] got;
        begin
            rst = 0;
            launch(360);
            repeat (10) @(negedge clk);
            rst = 1;  // Abort a job and require a clean restart.
            repeat (3) @(negedge clk);
            if (done !== 0) $fatal(1, "FAIL CORE reset");
            rst = 0;
            for (base = 0; base < 368; base = base+4) begin
                launch(base);
                elapsed = 0;
                while (done !== 1 && elapsed < 65535) begin
                    @(negedge clk);
                    elapsed = elapsed+1;
                end
                if (done !== 1 || elapsed == 0)
                    $fatal(1, "FAIL CORE completion base=%0d", base);
                if (!latency) latency = elapsed;
                if (cycles !== elapsed[15:0] || elapsed != latency)
                    $fatal(1, "FAIL CORE base=%0d elapsed=%0d cycles=%0d expected=%0d",
                        base, elapsed, cycles, latency);
                for (j = 0; j < 40; j = j+1) begin
                    got = scores[32*j +: 32];
                    if (^got === 1'bx || got !== golden[10*base+j])
                        $fatal(1, "FAIL CORE image=%0d digit=%0d got=%0d expected=%0d",
                            base+j/10, j%10, got, golden[10*base+j]);
                end
                for (j = 0; j < 4; j = j+1)
                    if (predictions[4*j +: 4] !== guesses[base+j])
                        $fatal(1, "FAIL CORE image=%0d got=%0d expected=%0d",
                            base+j, predictions[4*j +: 4], guesses[base+j]);
                @(negedge clk);
                if (done !== 0) $fatal(1, "FAIL CORE done wider than 1 cycle");
            end
            $display("PASS CORE heldout=360 directed=8 batches=92 cycles=%0d", latency);
        end
    endtask
`endif

    logic btnU = 1, btnD = 0, rx = 1;
    wire tx;
    wire [15:0] led;
    logic silence = 0;
    always @(negedge clk)
        if (silence && tx !== 1) $fatal(1, "FAIL UART unexpected transmission");

`ifdef CORE_SIM
    localparam integer BIT_CLKS = 12, GAP = 600;
`else
`ifdef GATE_SIM
    localparam integer BIT_CLKS = 100, GAP = 888832;
    basys3_digits board
`else
    localparam integer BIT_CLKS = 12, GAP = 600;
    basys3_digits #(.CLKS_PER_BIT(BIT_CLKS), .GAP_CYCLES(GAP)) board
`endif
        (.clk(clk), .btnU(btnU), .btnD(btnD), .rx(rx), .tx(tx), .led(led));
`endif

    task automatic send_byte(input logic [7:0] data);
        integer j;
        logic [9:0] frame;
        begin
            frame = {1'b1, data, 1'b0};
            for (j = 0; j < 10; j = j+1) begin
                rx = frame[j];
                repeat (BIT_CLKS) @(negedge clk);
            end
        end
    endtask

    task automatic read_byte(output logic [7:0] data);
        integer j, timeout;
        begin
            timeout = 70000;
            while (tx !== 0 && timeout > 0) begin
                @(negedge clk);
                timeout = timeout-1;
            end
            if (!timeout) $fatal(1, "FAIL UART reply timeout");
            repeat (BIT_CLKS/2) @(negedge clk);
            if (tx !== 0) $fatal(1, "FAIL UART start bit");
            for (j = 0; j < 8; j = j+1) begin
                repeat (BIT_CLKS) @(negedge clk);
                data[j] = tx;
            end
            repeat (BIT_CLKS) @(negedge clk);
            if (tx !== 1 || ^data === 1'bx) $fatal(1, "FAIL UART data or stop bit");
        end
    endtask

    // Corruption 1 flips the checksum, 2 sends an illegal pixel with valid XOR.
    task automatic request(input logic [7:0] header, input integer base, corruption);
        logic [7:0] data, check;
        integer j;
        begin
            send_byte(header);
            check = header;
            for (j = 0; j < 64*header[3:0]; j = j+1) begin
                data = pixels[64*base+j];
                if (corruption == 2 && j == 63) data = 17;
                send_byte(data);
                check = check ^ data;
            end
            if (corruption == 1) check = check ^ 8'h01;
            send_byte(check);
            if (corruption != 0) begin
                repeat ((latency ? latency : 65535) + 1000) @(negedge clk);
                if (led[15] !== 0) $fatal(1, "FAIL UART invalid frame accepted");
            end
        end
    endtask

    task automatic transaction(input logic [7:0] header, input integer base);
        integer n, j, k, measured;
        logic [7:0] data, check, lo, hi;
        logic signed [31:0] got;
        logic [9:0] one_hot;
        begin
            n = header[3:0];
            request(header, base, 0);
            silence = 0;
            read_byte(data);
            if (data !== {header[7:4] == 4'he ? 4'h6 : 4'h7, header[3:0]})
                $fatal(1, "FAIL UART request=%h reply=%h", header, data);
            read_byte(lo);
            read_byte(hi);
            measured = {hi, lo};
            if (!latency) latency = measured;
            if (!measured || measured != latency)
                $fatal(1, "FAIL UART cycles=%0d expected=%0d", measured, latency);
            check = data ^ lo ^ hi;
            for (j = 0; j < n; j = j+1) begin
                read_byte(data);
                check = check ^ data;
                if (data !== {4'b0, guesses[base+j]})
                    $fatal(1, "FAIL UART image=%0d guess=%0d expected=%0d",
                        base+j, data, guesses[base+j]);
            end
            if (header[7:4] == 4'he)
                for (j = 0; j < n*10; j = j+1) begin
                    for (k = 0; k < 4; k = k+1) begin
                        read_byte(data);
                        check = check ^ data;
                        got[8*k +: 8] = data;
                    end
                    if (got !== golden[10*base+j])
                        $fatal(1, "FAIL UART image=%0d digit=%0d got=%0d expected=%0d",
                            base+j/10, j%10, got, golden[10*base+j]);
                end
            read_byte(data);
            if (data !== check) $fatal(1, "FAIL UART XOR got=%h expected=%h", data, check);
            silence = 1;
            repeat (2*BIT_CLKS) @(negedge clk);
            one_hot = 10'b1 << guesses[base];
            if (led[15] !== 1 || led[9:0] !== one_hot)
                $fatal(1, "FAIL UART digit LEDs=%h", led);
            btnD = 1;
            repeat (12) @(negedge clk);
            if (led !== latency[15:0]) $fatal(1, "FAIL UART cycles LEDs=%h", led);
            btnD = 0;
            repeat (12) @(negedge clk);
            if (led[9:0] !== one_hot) $fatal(1, "FAIL UART digit not restored");
            $display("PASS FRAME request=%h images=%0d cycles=%0d", header, n, latency);
        end
    endtask

    initial begin
        $readmemh("pixels.mem", pixels);
        $readmemh("scores.mem", golden);
        $readmemh("predictions.mem", guesses);
        if (!$value$plusargs("CYCLES=%d", latency)) latency = 0;
        repeat (40) @(negedge clk); // Also clears global startup in gate simulation.
`ifndef GATE_SIM
`ifdef CORE_SIM
        test_core();
        $finish;
`else
        if (!$test$plusargs("UART_ONLY")) test_core();
        if ($test$plusargs("CORE_ONLY")) $finish;
`endif
`endif
        btnU = 0;
        repeat (40) @(negedge clk);
        silence = 1;
        if (!$test$plusargs("SMOKE")) begin
            request(8'hd1, 0, 1);
            request(8'he1, 0, 2);
            send_byte(8'hd4);
            send_byte(8'h04);
            repeat (GAP + 20) @(negedge clk);
        end
        transaction(8'hd1, 0);
        if (!$test$plusargs("SMOKE")) begin
            transaction(8'he4, 8);
            transaction(8'he1, 2);
            transaction(8'hd4, 360);
            btnU = 1;
            repeat (20) @(negedge clk);
            if (led[15] !== 0) $fatal(1, "FAIL UART reset");
            $display("PASS UART frames=4 bad_xor=1 bad_pixel=1 timeout_recovery=1");
        end
        $display("PASS ALL");
        $finish;
    end
endmodule
