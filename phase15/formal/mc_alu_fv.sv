// Formal harness: mc_alu equals an independent golden model for every input.
// Combinational, so a short k-induction proves it for all inputs.
module mc_alu_fv (
    input logic        clk,
    input logic [3:0]  op,
    input logic [31:0] a,
    input logic [31:0] b
);
  logic [31:0] y, g;
  mc_alu dut (.op_i(op), .a_i(a), .b_i(b), .y_o(y));
  always_comb begin
    case (op)
      4'd0: g = a + b;
      4'd1: g = a - b;
      4'd2: g = a & b;
      4'd3: g = a | b;
      4'd4: g = a ^ b;
      4'd5: g = (a < b) ? 32'd1 : 32'd0;
      4'd6: g = a << b[4:0];
      4'd7: g = a >> b[4:0];
      default: g = 32'd0;
    endcase
  end
  always @(posedge clk) assert (y == g);
endmodule
