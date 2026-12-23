// Self-checking testbench for mc_rst_sync: the output drops as soon as the
// asynchronous reset asserts, and rises on the second rising clock edge after
// it is released (never on the first).
module tb_mc_rst_sync;
  logic clk = 0, rst_n = 1, out_n;
  int fails = 0, n = 0;
  mc_rst_sync dut (.clk_i(clk), .rst_async_ni(rst_n), .rst_sync_no(out_n));
  always #5 clk = ~clk;

  task automatic expect_eq(input logic got, input logic want, input string what);
    n++;
    if (got !== want) begin
      fails++;
      if (fails <= 5) $display("MISMATCH %s got=%0b want=%0b", what, got, want);
    end
  endtask

  initial begin
    for (int k = 0; k < 20; k++) begin
      #(3 + ($urandom() % 4));
      rst_n = 0; #1;
      expect_eq(out_n, 0, "asserts asynchronously");
      repeat (2) @(posedge clk);
      #1 expect_eq(out_n, 0, "held while reset is low");
      @(negedge clk); rst_n = 1;
      @(posedge clk); #1 expect_eq(out_n, 0, "still low after one edge");
      @(posedge clk); #1 expect_eq(out_n, 1, "released after two edges");
      repeat ($urandom() % 3) @(posedge clk);
      #1 expect_eq(out_n, 1, "stays released");
    end
    if (fails == 0) $display("SIM_RESULT PASS n=%0d fails=0", n);
    else            $display("SIM_RESULT FAIL n=%0d fails=%0d", n, fails);
    $finish;
  end
endmodule
