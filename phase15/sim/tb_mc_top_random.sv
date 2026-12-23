// Integration random test for mc_top: random legal programs pushed with random
// gaps, against a sequential model; every register is compared on the debug
// port after each program. Written for Icarus as well as Verilator.
`ifndef NPROG
`define NPROG 40
`endif
`ifndef PLEN
`define PLEN 24
`endif
module tb_mc_top_random;
  reg clk = 0, rst_n = 0, cmd_valid = 0;
  wire cmd_ready, done, err, busy;
  reg [27:0] cmd = 0;
  reg [2:0] dbg_addr = 0;
  wire [31:0] dbg_data;
  reg [31:0] model [0:7];
  integer fails = 0, n = 0, p, i, r, gap;
  reg [3:0] op; reg [2:0] rd, r1, r2; reg [14:0] imm; reg [31:0] v;

  mc_top dut (.clk_i(clk), .rst_ni(rst_n), .cmd_valid_i(cmd_valid), .cmd_ready_o(cmd_ready), .cmd_i(cmd),
              .dbg_addr_i(dbg_addr), .dbg_data_o(dbg_data), .done_o(done), .err_o(err), .busy_o(busy));
  always #5 clk = ~clk;

  function [31:0] alu(input [3:0] o, input [31:0] x, input [31:0] z);
    case (o)
      4'd0: alu = x + z; 4'd1: alu = x - z; 4'd2: alu = x & z; 4'd3: alu = x | z; 4'd4: alu = x ^ z;
      4'd5: alu = (x < z) ? 32'd1 : 32'd0; 4'd6: alu = x << z[4:0]; 4'd7: alu = x >> z[4:0];
      default: alu = 32'd0;
    endcase
  endfunction

  initial begin
    for (p = 0; p < `NPROG; p = p + 1) begin
      rst_n = 0; repeat (2) @(negedge clk); rst_n = 1; repeat (3) @(negedge clk);
      for (r = 0; r < 8; r = r + 1) model[r] = 0;
      for (i = 0; i < `PLEN; i = i + 1) begin
        op = $urandom % 9; rd = $urandom; r1 = $urandom; r2 = $urandom; imm = $urandom;
        if (i < 4) op = 4'd8;
        @(negedge clk);
        while (!cmd_ready) @(negedge clk);
        cmd = {op, rd, r1, r2, imm}; cmd_valid = 1;
        @(negedge clk); cmd_valid = 0;
        v = (op == 4'd8) ? {17'b0, imm} : alu(op, model[r1], model[r2]);
        if (rd != 0) model[rd] = v;
        gap = $urandom % 3;
        repeat (gap) @(negedge clk);
      end
      repeat (24) @(negedge clk);
      for (r = 0; r < 8; r = r + 1) begin
        dbg_addr = r; #1; n = n + 1;
        if (dbg_data !== model[r]) begin
          fails = fails + 1;
          if (fails <= 5) $display("MISMATCH prog=%0d r%0d got=%08x want=%08x", p, r, dbg_data, model[r]);
        end
      end
      n = n + 1;
      if (err !== 1'b0) begin fails = fails + 1; $display("MISMATCH err raised on a legal program"); end
    end
    if (fails == 0) $display("SIM_RESULT PASS n=%0d fails=0", n);
    else            $display("SIM_RESULT FAIL n=%0d fails=%0d", n, fails);
    $finish;
  end
endmodule
