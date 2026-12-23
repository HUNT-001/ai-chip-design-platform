// Integration smoke test for mc_top: a short fixed program through the FIFO,
// controller, ALU and register file, read back on the debug port; then an
// illegal command must raise err and stop further writes.
module tb_mc_top_smoke;
  logic clk = 0, rst_n = 0, cmd_valid = 0, cmd_ready, done, err, busy;
  logic [27:0] cmd = 0;
  logic [2:0] dbg_addr = 0;
  logic [31:0] dbg_data;
  int fails = 0, n = 0;

  mc_top dut (.clk_i(clk), .rst_ni(rst_n), .cmd_valid_i(cmd_valid), .cmd_ready_o(cmd_ready), .cmd_i(cmd),
              .dbg_addr_i(dbg_addr), .dbg_data_o(dbg_data), .done_o(done), .err_o(err), .busy_o(busy));
  always #5 clk = ~clk;

  function automatic logic [27:0] c(input int op, input int rd, input int r1, input int r2, input int imm);
    c = {op[3:0], rd[2:0], r1[2:0], r2[2:0], imm[14:0]};
  endfunction

  task automatic push(input logic [27:0] x);
    @(negedge clk);
    while (!cmd_ready) @(negedge clk);
    cmd = x; cmd_valid = 1;
    @(negedge clk); cmd_valid = 0;
  endtask

  task automatic expect_reg(input int r, input logic [31:0] want);
    dbg_addr = r[2:0]; #1; n++;
    if (dbg_data !== want) begin
      fails++;
      if (fails <= 5) $display("MISMATCH r%0d got=%08x want=%08x", r, dbg_data, want);
    end
  endtask

  initial begin
    repeat (3) @(negedge clk); rst_n = 1; repeat (3) @(negedge clk);
    push(c(8, 1, 0, 0, 5));        // r1 = 5
    push(c(8, 2, 0, 0, 7));        // r2 = 7
    push(c(0, 3, 1, 2, 0));        // r3 = r1 + r2 = 12
    push(c(1, 4, 2, 1, 0));        // r4 = r2 - r1 = 2
    push(c(1, 5, 1, 2, 0));        // r5 = r1 - r2 = -2
    push(c(6, 6, 2, 1, 0));        // r6 = r2 << r1 = 224
    push(c(5, 7, 1, 2, 0));        // r7 = r1 < r2 = 1
    push(c(0, 0, 1, 2, 0));        // r0 stays 0
    repeat (40) @(negedge clk);
    expect_reg(0, 0); expect_reg(1, 5); expect_reg(2, 7); expect_reg(3, 12);
    expect_reg(4, 2); expect_reg(5, 32'hfffffffe); expect_reg(6, 224); expect_reg(7, 1);
    n++; if (err !== 0) begin fails++; $display("MISMATCH err before illegal op"); end
    push(c(13, 1, 0, 0, 0));       // illegal
    push(c(8, 1, 0, 0, 99));       // must not execute
    repeat (20) @(negedge clk);
    n++; if (err !== 1) begin fails++; $display("MISMATCH err not raised"); end
    expect_reg(1, 5);
    if (fails == 0) $display("SIM_RESULT PASS n=%0d fails=0", n);
    else            $display("SIM_RESULT FAIL n=%0d fails=%0d", n, fails);
    $finish;
  end
endmodule
