// Day 13 fixture: a syntax error (missing semicolon).
module tb_syntax;
  initial begin
    $display("x")
    $finish;
  end
endmodule
