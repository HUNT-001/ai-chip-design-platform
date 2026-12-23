// Day 13 fixture: a testbench that reports a failing check.
module tb_fail;
  initial begin
    $display("MISMATCH op=0 a=00000001 b=00000001 y=00000003 g=00000002");
    $display("SIM_RESULT FAIL n=1 fails=1");
    $finish;
  end
endmodule
