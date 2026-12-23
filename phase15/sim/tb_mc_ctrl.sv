// Self-checking testbench for mc_ctrl alone: the testbench models the ALU and
// the register file, sends random legal commands, then an illegal one, and
// checks writes, done pulses, the ERR state and recovery by reset.
`ifndef NVEC
`define NVEC 2000
`endif
module tb_mc_ctrl;
  logic clk = 0, rst_n = 0, cmd_valid = 0, cmd_ready;
  logic [27:0] cmd = 0;
  logic [3:0] alu_op; logic [31:0] alu_a, alu_b, alu_y;
  logic [2:0] ra, rb, wa; logic [31:0] rda, rdb, wd;
  logic we, done, err, busy;
  logic [31:0] rf [0:7];
  logic [31:0] model [0:7];
  int fails = 0, n = 0;

  mc_ctrl dut (.clk_i(clk), .rst_ni(rst_n), .cmd_valid_i(cmd_valid), .cmd_ready_o(cmd_ready), .cmd_i(cmd),
               .alu_op_o(alu_op), .alu_a_o(alu_a), .alu_b_o(alu_b), .alu_y_i(alu_y),
               .rf_raddr_a_o(ra), .rf_raddr_b_o(rb), .rf_rdata_a_i(rda), .rf_rdata_b_i(rdb),
               .rf_we_o(we), .rf_waddr_o(wa), .rf_wdata_o(wd), .done_o(done), .err_o(err), .busy_o(busy));

  always #5 clk = ~clk;

  function automatic logic [31:0] alu(input logic [3:0] o, input logic [31:0] x, input logic [31:0] z);
    case (o)
      4'd0: alu = x + z; 4'd1: alu = x - z; 4'd2: alu = x & z; 4'd3: alu = x | z; 4'd4: alu = x ^ z;
      4'd5: alu = (x < z) ? 32'd1 : 32'd0; 4'd6: alu = x << z[4:0]; 4'd7: alu = x >> z[4:0];
      default: alu = 32'd0;
    endcase
  endfunction

  assign alu_y = alu(alu_op, alu_a, alu_b);
  assign rda = (ra == 0) ? 32'd0 : rf[ra];
  assign rdb = (rb == 0) ? 32'd0 : rf[rb];
  always_ff @(posedge clk) if (we && wa != 0) rf[wa] <= wd;

  task automatic expect_eq(input logic [31:0] got, input logic [31:0] want, input string what);
    n++;
    if (got !== want) begin
      fails++;
      if (fails <= 5) $display("MISMATCH %s got=%08x want=%08x", what, got, want);
    end
  endtask

  task automatic send(input logic [27:0] c, output int cycles);
    @(negedge clk);
    expect_eq(cmd_ready, 1, "ready in IDLE");
    cmd = c; cmd_valid = 1;
    @(negedge clk); cmd_valid = 0;
    cycles = 0;
    while (!done && cycles < 8) begin @(negedge clk); cycles++; end
  endtask

  initial begin
    int cyc;
    logic [3:0] op; logic [2:0] rd, r1, r2; logic [14:0] imm;
    for (int i = 0; i < 8; i++) begin rf[i] = 0; model[i] = 0; end
    @(negedge clk); @(negedge clk); rst_n = 1;
    for (int i = 0; i < `NVEC; i++) begin
      op = 4'($urandom() % 9); rd = 3'($urandom()); r1 = 3'($urandom()); r2 = 3'($urandom());
      imm = 15'($urandom());
      send({op, rd, r1, r2, imm}, cyc);
      expect_eq(done, 1, "done pulse");
      expect_eq(we, 1, "write in WB");
      expect_eq(wa, rd, "write address");
      if (op == 4'd8) model[rd] = (rd == 0) ? 32'd0 : {17'b0, imm};
      else model[rd] = (rd == 0) ? 32'd0 : alu(op, model[r1], model[r2]);
      expect_eq(wd, (op == 4'd8) ? {17'b0, imm} : alu(op, model[r1] , model[r2]) , "write data");
      if (rd == 0) model[0] = 0;
      @(negedge clk);
      expect_eq(busy, 0, "idle after WB");
      for (int r = 1; r < 8; r++) expect_eq(rf[r], model[r], "register state");
    end
    // illegal op: ERR, sticky, not ready
    @(negedge clk); cmd = {4'd12, 3'd1, 3'd0, 3'd0, 15'd0}; cmd_valid = 1;
    @(negedge clk); cmd_valid = 0;
    repeat (3) begin
      @(negedge clk);
      expect_eq(err, 1, "err sticky");
      expect_eq(cmd_ready, 0, "not ready in ERR");
      expect_eq(we, 0, "no write in ERR");
    end
    rst_n = 0; @(negedge clk); rst_n = 1; @(negedge clk);
    expect_eq(err, 0, "reset clears ERR");
    expect_eq(cmd_ready, 1, "ready after reset");
    if (fails == 0) $display("SIM_RESULT PASS n=%0d fails=0", n);
    else            $display("SIM_RESULT FAIL n=%0d fails=%0d", n, fails);
    $finish;
  end
endmodule
