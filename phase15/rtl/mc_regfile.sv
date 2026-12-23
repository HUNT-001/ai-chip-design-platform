// Day 15 minicore: 8 x 32 register file, synchronous write, combinational read,
// synchronous reset clears every register. Register 0 reads as zero.
module mc_regfile (
    input  logic        clk_i,
    input  logic        rst_ni,
    input  logic        we_i,
    input  logic [2:0]  waddr_i,
    input  logic [31:0] wdata_i,
    input  logic [2:0]  raddr_a_i,
    input  logic [2:0]  raddr_b_i,
    input  logic [2:0]  raddr_c_i,
    output logic [31:0] rdata_a_o,
    output logic [31:0] rdata_b_o,
    output logic [31:0] rdata_c_o
);
  logic [31:0] regs [0:7];

  always_ff @(posedge clk_i) begin
    if (!rst_ni) begin
      for (int i = 0; i < 8; i++) regs[i] <= 32'b0;
    end else if (we_i && waddr_i != 3'd0) begin
      regs[waddr_i] <= wdata_i;
    end
  end

  assign rdata_a_o = (raddr_a_i == 3'd0) ? 32'b0 : regs[raddr_a_i];
  assign rdata_b_o = (raddr_b_i == 3'd0) ? 32'b0 : regs[raddr_b_i];
  assign rdata_c_o = (raddr_c_i == 3'd0) ? 32'b0 : regs[raddr_c_i];
endmodule
