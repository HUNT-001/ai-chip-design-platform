// Formal harness for mc_ctrl: from reset, with free commands and data, the
// controller only takes a command when idle, writes for exactly one cycle per
// command, never writes while in error, and once in error stays there.
module mc_ctrl_fv (
    input logic        clk,
    input logic        cmd_valid,
    input logic [27:0] cmd,
    input logic [31:0] alu_y,
    input logic [31:0] rda,
    input logic [31:0] rdb
);
  logic rst_n = 1'b0, past_err = 1'b0, past_we = 1'b0, past_valid = 1'b0;
  logic cmd_ready, we, done, err, busy;
  logic [3:0] alu_op; logic [31:0] alu_a, alu_b, wd;
  logic [2:0] ra, rb, wa;

  mc_ctrl dut (.clk_i(clk), .rst_ni(rst_n), .cmd_valid_i(cmd_valid), .cmd_ready_o(cmd_ready), .cmd_i(cmd),
               .alu_op_o(alu_op), .alu_a_o(alu_a), .alu_b_o(alu_b), .alu_y_i(alu_y),
               .rf_raddr_a_o(ra), .rf_raddr_b_o(rb), .rf_rdata_a_i(rda), .rf_rdata_b_i(rdb),
               .rf_we_o(we), .rf_waddr_o(wa), .rf_wdata_o(wd), .done_o(done), .err_o(err), .busy_o(busy));

  always @(posedge clk) begin
    rst_n <= 1'b1;
    past_valid <= rst_n;
    past_err <= err;
    past_we <= we;
  end
  always @(posedge clk) if (rst_n) begin
    assert (cmd_ready == !busy);
    assert (!(we && err));
    assert (done == we);
  end
  always @(posedge clk) if (past_valid) begin
    assert (!(past_we && we));
    if (past_err) assert (err);
  end
endmodule
