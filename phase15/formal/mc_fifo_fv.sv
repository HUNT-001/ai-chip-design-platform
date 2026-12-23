// Formal harness for mc_fifo (DEPTH 4): from reset, with free inputs, the count
// stays within DEPTH, the flags follow the count, and the count moves by the
// accepted pushes and pops.
module mc_fifo_fv (
    input logic        clk,
    input logic        in_valid,
    input logic [27:0] in_data,
    input logic        out_ready
);
  logic rst_n = 1'b0;
  logic in_ready, out_valid;
  logic [27:0] out_data;
  logic [2:0] count, prev_count;
  logic prev_push, prev_pop, past_valid = 1'b0;

  mc_fifo #(.WIDTH(28), .DEPTH(4)) dut (
      .clk_i(clk), .rst_ni(rst_n), .in_valid_i(in_valid), .in_ready_o(in_ready), .in_data_i(in_data),
      .out_valid_o(out_valid), .out_ready_i(out_ready), .out_data_o(out_data), .count_o(count));

  always @(posedge clk) begin
    rst_n <= 1'b1;
    past_valid <= rst_n;
    prev_count <= count;
    prev_push <= in_valid && in_ready;
    prev_pop  <= out_valid && out_ready;
  end

  always @(posedge clk) if (rst_n) begin
    assert (count <= 3'd4);
    assert (in_ready == (count != 3'd4));
    assert (out_valid == (count != 3'd0));
  end
  always @(posedge clk) if (past_valid) begin
    assert (count == prev_count + {2'b0, prev_push} - {2'b0, prev_pop});
  end
endmodule
