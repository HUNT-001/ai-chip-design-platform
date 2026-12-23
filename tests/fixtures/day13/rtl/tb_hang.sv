// Day 13 fixture: never finishes.
module tb_hang;
  initial begin
    forever #1;
  end
endmodule
