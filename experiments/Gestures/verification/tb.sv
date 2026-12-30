`timescale 1ns/1ps
// Self-checking pin-level test. No files, camera or serial device are needed.
// Define REAL_BAUD to use the production parameters at 100 MHz.
module tb;
`ifdef REAL_BAUD
    localparam integer CLKS = 100, GAP = 888832;
`else
    localparam integer CLKS = 12, GAP = 600;
`endif
    logic clk = 0, btnU = 1, btnD = 0, rx = 1, quiet = 0;
    wire tx;
    wire [15:0] led;
    logic [7:0] pixels [0:255];
    integer trial, i;
    always #5 clk = ~clk;
    basys3_gestures #(.CLKS_PER_BIT(CLKS), .GAP_CYCLES(GAP)) dut
        (.clk(clk), .btnU(btnU), .btnD(btnD), .rx(rx), .tx(tx), .led(led));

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

    task automatic recv_byte(output logic [7:0] data);
        integer timeout, j;
        begin
            timeout = 4096;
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

    // Corruption 1 flips the checksum. Corruption 2 sets an out-of-range
    // pixel in the last position while keeping the checksum correct.
    task automatic check(input integer corruption);
        logic [7:0] x, datum;
        logic [7:0] reply [0:14];
        logic [15:0] previous;
        integer ref_dist [0:2];
        integer delta, winner, p, k, got;
        begin
            previous = led;
            winner = 0;
            // Independent software formula, no dot products or Gram matrix.
            for (p=0; p<3; p=p+1) begin
                ref_dist[p] = 0;
                for (k=0; k<64; k=k+1) begin
                    delta = pixels[k];
                    delta = delta - pixels[64*(p+1)+k];
                    ref_dist[p] = ref_dist[p] + delta*delta;
                end
                if (ref_dist[p] < ref_dist[winner]) winner = p;
            end
            quiet = 1;
            x = 8'hB3;
            send_byte(x);
            for (k=0; k<256; k=k+1) begin
                datum = (corruption == 2 && k == 255) ? 8'h80 : pixels[k];
                send_byte(datum);
                x = x ^ datum;
            end
            send_byte(x ^ (corruption == 1 ? 8'h01 : 8'h00));
            if (corruption != 0) begin
                repeat (4096) @(negedge clk);
                if (led !== previous) $fatal(1, "Malformed frame changed LEDs");
            end else begin
                quiet = 0;
                x = 0;
                for (k=0; k<15; k=k+1) begin
                    recv_byte(datum);
                    reply[k] = datum;
                    x = x ^ datum;
                end
                if (x !== 0 || reply[0] !== 8'h53 || reply[1] !== winner[7:0])
                    $fatal(1, "Reply header, checksum or class mismatch");
                for (p=0; p<3; p=p+1) begin
                    k = 2 + 4*p;
                    got = {reply[k+3],reply[k+2],reply[k+1],reply[k]};
                    if (got !== ref_dist[p])
                        $fatal(1,"Prototype %0d distance %0d expected %0d",p,got,ref_dist[p]);
                end
                if (led !== (16'h8000 | (16'h1 << winner)))
                    $fatal(1,"Wrong class LEDs %h",led);
                quiet = 1;
                repeat (CLKS*12) @(negedge clk);
            end
            quiet = 0;
        end
    endtask

    initial begin
        reset_board();
        // Stray bytes, timeout in the middle of a frame, then a clean request.
        quiet = 1;
        send_byte(8'h5A);
        send_byte(8'hB3);
        send_byte(8'h05);
        repeat (GAP + CLKS*2) @(negedge clk);
        for (i=0; i<256; i=i+1) pixels[i] = 0;
        check(0); // Three-way tie.
        // Full-scale squared distance, and a last-component-only difference.
        for (i=0; i<64; i=i+1) begin
            pixels[i] = 127;
            pixels[i+64] = 0;
            pixels[i+128] = 127;
            pixels[i+192] = 127;
        end
        check(0); // Fist beats V on a tie.
        pixels[191] = 126;
        check(0); // V wins by one.
        check(1);
        check(2);
        check(0);
        send_byte(8'hB3);
        send_byte(8'h06);
        reset_board();
        for (trial=0; trial<12; trial=trial+1) begin
            for (i=0; i<256; i=i+1) pixels[i] = $urandom_range(127,0);
            if (trial < 3)
                for (i=0; i<64; i=i+1) pixels[i+64*(trial+1)] = pixels[i];
            check(0);
        end
        $display("PASS GESTURES 16 classifications, 48 distances, ties, reset, timeout, malformed packets, LEDs");
        $finish;
    end
endmodule
