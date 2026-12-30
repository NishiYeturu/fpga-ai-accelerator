`timescale 1ns / 1ps
module check_mul;
    logic signed [7:0] a,b;
    wire signed [15:0] product;
    multiplier dut(.a(a),.b(b),.product(product));
    integer left, right, count, expected;
    initial begin
        count = 0;
        for (left = -128; left <= 127; left=left+1)
            for (right = -128; right <= 127; right=right+1) begin
                a = left;
                b = right;
                expected = left * right;
                #1;
                if (product !== expected[15:0]) $fatal(1,"Mismatch %d %d %d %d",left,right,expected,product);
                count = count + 1;
            end
        $display("PASS: %0d input pairs matched",count);
        $finish;
    end
endmodule
