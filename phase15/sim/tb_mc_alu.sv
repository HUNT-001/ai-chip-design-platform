// Self-checking testbench for mc_alu: random and corner vectors against an
// independent golden function. Prints one SIM_RESULT line.
`ifndef NVEC
`define NVEC 20000
`endif
module tb_mc_alu;
  logic [3:0]  op;
  logic [31:0] a, b, y, g;
  int fails = 0, n = 0;
  int unsigned corners [8] = '{32'h0, 32'h1, 32'h7fffffff, 32'h80000000, 32'hffffffff, 32'h0000001f,
                               32'h00000020, 32'hdeadbeef};

  mc_alu dut (.op_i(op), .a_i(a), .b_i(b), .y_o(y));

  function automatic logic [31:0] golden(input logic [3:0] o, input logic [31:0] x, input logic [31:0] z);
    case (o)
      4'd0: golden = x + z;
      4'd1: golden = x - z;
      4'd2: golden = x & z;
      4'd3: golden = x | z;
      4'd4: golden = x ^ z;
      4'd5: golden = (x < z) ? 32'd1 : 32'd0;
      4'd6: golden = x << z[4:0];
      4'd7: golden = x >> z[4:0];
      default: golden = 32'd0;
    endcase
  endfunction

  task automatic check();
    #1;
    g = golden(op, a, b);
    n++;
    if (y !== g) begin
      fails++;
      if (fails <= 5) $display("MISMATCH op=%0d a=%08x b=%08x y=%08x g=%08x", op, a, b, y, g);
    end
  endtask

  initial begin
    for (int o = 0; o < 16; o++)
      for (int i = 0; i < 8; i++)
        for (int j = 0; j < 8; j++) begin
          op = o[3:0]; a = corners[i]; b = corners[j]; check();
        end
    for (int i = 0; i < `NVEC; i++) begin
      op = 4'($urandom() % 16); a = $urandom(); b = $urandom(); check();
    end
    if (fails == 0) $display("SIM_RESULT PASS n=%0d fails=0", n);
    else            $display("SIM_RESULT FAIL n=%0d fails=%0d", n, fails);
    $finish;
  end
endmodule
