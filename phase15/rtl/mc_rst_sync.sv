// Day 15 minicore: reset synchronizer. Asserts asynchronously, releases
// synchronously after two clock edges.
module mc_rst_sync (
    input  logic clk_i,
    input  logic rst_async_ni,
    output logic rst_sync_no
);
  logic [1:0] sync_q;
  always_ff @(posedge clk_i or negedge rst_async_ni) begin
    if (!rst_async_ni) sync_q <= 2'b00;
    else               sync_q <= {sync_q[0], 1'b1};
  end
  assign rst_sync_no = sync_q[1];
endmodule
