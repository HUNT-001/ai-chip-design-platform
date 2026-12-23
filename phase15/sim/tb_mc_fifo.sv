// Self-checking testbench for mc_fifo (DEPTH 4): random valid/ready on both
// sides against a queue model; checks ordering, ready/valid flags and count.
`ifndef NVEC
`define NVEC 8000
`endif
module tb_mc_fifo;
  logic clk = 0, rst_n = 0;
  logic in_valid = 0, in_ready, out_valid, out_ready = 0;
  logic [27:0] in_data = 0, out_data;
  logic [2:0] count;
  logic [27:0] q [$];
  int fails = 0, n = 0;
  bit do_push, do_pop;

  mc_fifo #(.WIDTH(28), .DEPTH(4)) dut (
      .clk_i(clk), .rst_ni(rst_n), .in_valid_i(in_valid), .in_ready_o(in_ready), .in_data_i(in_data),
      .out_valid_o(out_valid), .out_ready_i(out_ready), .out_data_o(out_data), .count_o(count));

  always #5 clk = ~clk;

  task automatic expect_eq(input int got, input int want, input string what);
    n++;
    if (got != want) begin
      fails++;
      if (fails <= 5) $display("MISMATCH %s got=%0d want=%0d", what, got, want);
    end
  endtask

  initial begin
    @(negedge clk); @(negedge clk); rst_n = 1;
    for (int i = 0; i < `NVEC; i++) begin
      @(negedge clk);
      in_valid = ($urandom() % 3) != 0; in_data = 28'($urandom());
      out_ready = ($urandom() % 3) != 0;
      #1;
      expect_eq(count, q.size(), "count");
      expect_eq(in_ready, q.size() < 4, "in_ready");
      expect_eq(out_valid, q.size() > 0, "out_valid");
      if (out_valid && q.size() > 0) expect_eq(out_data, q[0], "out_data order");
      do_pop = out_valid && out_ready && q.size() > 0;
      do_push = in_valid && q.size() < 4;
      @(posedge clk); #1;
      if (do_pop) void'(q.pop_front());
      if (do_push) q.push_back(in_data);
    end
    if (fails == 0) $display("SIM_RESULT PASS n=%0d fails=0", n);
    else            $display("SIM_RESULT FAIL n=%0d fails=%0d", n, fails);
    $finish;
  end
endmodule
