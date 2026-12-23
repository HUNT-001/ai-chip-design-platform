// Self-checking testbench for mc_regfile: reset clears, random writes and
// three-port reads against a model, register 0 reads zero, a mid-run reset
// clears everything again.
`ifndef NVEC
`define NVEC 4000
`endif
module tb_mc_regfile;
  logic clk = 0, rst_n = 0, we = 0;
  logic [2:0] wa = 0, ra = 0, rb = 0, rc = 0;
  logic [31:0] wd = 0, da, db, dc;
  logic [31:0] model [0:7];
  int fails = 0, n = 0;

  mc_regfile dut (.clk_i(clk), .rst_ni(rst_n), .we_i(we), .waddr_i(wa), .wdata_i(wd),
                  .raddr_a_i(ra), .raddr_b_i(rb), .raddr_c_i(rc),
                  .rdata_a_o(da), .rdata_b_o(db), .rdata_c_o(dc));

  always #5 clk = ~clk;

  task automatic expect_eq(input logic [31:0] got, input logic [31:0] want, input string what);
    n++;
    if (got !== want) begin
      fails++;
      if (fails <= 5) $display("MISMATCH %s got=%08x want=%08x", what, got, want);
    end
  endtask

  task automatic check_all();
    for (int r = 0; r < 8; r++) begin
      ra = r[2:0]; rb = r[2:0]; rc = r[2:0]; #1;
      expect_eq(da, (r == 0) ? 32'd0 : model[r], "port a");
      expect_eq(db, (r == 0) ? 32'd0 : model[r], "port b");
      expect_eq(dc, (r == 0) ? 32'd0 : model[r], "port c");
    end
  endtask

  initial begin
    for (int r = 0; r < 8; r++) model[r] = 0;
    @(negedge clk); @(negedge clk); rst_n = 1;
    check_all();
    for (int i = 0; i < `NVEC; i++) begin
      @(negedge clk);
      we = $urandom() % 2; wa = 3'($urandom()); wd = $urandom();
      ra = 3'($urandom()); rb = 3'($urandom()); rc = 3'($urandom());
      #1;
      expect_eq(da, (ra == 0) ? 32'd0 : model[ra], "read a");
      expect_eq(db, (rb == 0) ? 32'd0 : model[rb], "read b");
      expect_eq(dc, (rc == 0) ? 32'd0 : model[rc], "read c");
      @(posedge clk); #1;
      if (we && wa != 0) model[wa] = wd;
      we = 0;
    end
    check_all();
    @(negedge clk); rst_n = 0; @(negedge clk); rst_n = 1;
    for (int r = 0; r < 8; r++) model[r] = 0;
    check_all();
    if (fails == 0) $display("SIM_RESULT PASS n=%0d fails=0", n);
    else            $display("SIM_RESULT FAIL n=%0d fails=%0d", n, fails);
    $finish;
  end
endmodule
