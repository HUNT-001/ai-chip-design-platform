// Day 13 fixture: the simulation aborts before it reports a verdict.
module tb_fatal;
  initial begin
    $fatal(1, "fixture abort");
  end
endmodule
