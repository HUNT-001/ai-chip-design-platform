// Day 15 minicore top: reset synchronizer, command FIFO, controller, ALU and
// register file. A debug port reads any register.
module mc_top (
    input  logic        clk_i,
    input  logic        rst_ni,
    input  logic        cmd_valid_i,
    output logic        cmd_ready_o,
    input  logic [27:0] cmd_i,
    input  logic [2:0]  dbg_addr_i,
    output logic [31:0] dbg_data_o,
    output logic        done_o,
    output logic        err_o,
    output logic        busy_o
);
  logic rst_n;
  logic        f_valid, f_ready;
  logic [27:0] f_data;
  logic [2:0]  f_count;
  logic [3:0]  alu_op;
  logic [31:0] alu_a, alu_b, alu_y;
  logic [2:0]  ra, rb, wa;
  logic [31:0] rda, rdb, wd;
  logic        we;

  mc_rst_sync u_rst (.clk_i(clk_i), .rst_async_ni(rst_ni), .rst_sync_no(rst_n));

  mc_fifo #(.WIDTH(28), .DEPTH(4)) u_fifo (
      .clk_i(clk_i), .rst_ni(rst_n), .in_valid_i(cmd_valid_i), .in_ready_o(cmd_ready_o), .in_data_i(cmd_i),
      .out_valid_o(f_valid), .out_ready_i(f_ready), .out_data_o(f_data), .count_o(f_count));

  mc_ctrl u_ctrl (
      .clk_i(clk_i), .rst_ni(rst_n), .cmd_valid_i(f_valid), .cmd_ready_o(f_ready), .cmd_i(f_data),
      .alu_op_o(alu_op), .alu_a_o(alu_a), .alu_b_o(alu_b), .alu_y_i(alu_y),
      .rf_raddr_a_o(ra), .rf_raddr_b_o(rb), .rf_rdata_a_i(rda), .rf_rdata_b_i(rdb),
      .rf_we_o(we), .rf_waddr_o(wa), .rf_wdata_o(wd), .done_o(done_o), .err_o(err_o), .busy_o(busy_o));

  mc_alu u_alu (.op_i(alu_op), .a_i(alu_a), .b_i(alu_b), .y_o(alu_y));

  mc_regfile u_rf (
      .clk_i(clk_i), .rst_ni(rst_n), .we_i(we), .waddr_i(wa), .wdata_i(wd),
      .raddr_a_i(ra), .raddr_b_i(rb), .raddr_c_i(dbg_addr_i),
      .rdata_a_o(rda), .rdata_b_o(rdb), .rdata_c_o(dbg_data_o));
endmodule
