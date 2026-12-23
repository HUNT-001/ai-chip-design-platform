// Day 15 minicore: combinational ALU.
module mc_alu (
    input  logic [3:0]  op_i,
    input  logic [31:0] a_i,
    input  logic [31:0] b_i,
    output logic [31:0] y_o
);
  always_comb begin
    case (op_i)
      `MC_OP_ADD:  y_o = a_i + b_i;
      `MC_OP_SUB:  y_o = a_i - b_i;
      `MC_OP_AND:  y_o = a_i & b_i;
      `MC_OP_OR:   y_o = a_i | b_i;
      `MC_OP_XOR:  y_o = a_i ^ b_i;
      `MC_OP_SLTU: y_o = {31'b0, (a_i < b_i)};
      `MC_OP_SLL:  y_o = a_i << b_i[4:0];
      `MC_OP_SRL:  y_o = a_i >> b_i[4:0];
      default:     y_o = 32'b0;
    endcase
  end
endmodule
