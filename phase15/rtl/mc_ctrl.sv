// Day 15 minicore: command controller.
// Command: {op[27:24], rd[23:21], rs1[20:18], rs2[17:15], imm[14:0]}.
// IDLE takes a command; ALU ops go EXEC -> WB; LDI goes straight to WB;
// an op above LDI is illegal: ERR holds err_o high and stops taking commands
// until reset.
module mc_ctrl (
    input  logic        clk_i,
    input  logic        rst_ni,
    input  logic        cmd_valid_i,
    output logic        cmd_ready_o,
    input  logic [27:0] cmd_i,
    output logic [3:0]  alu_op_o,
    output logic [31:0] alu_a_o,
    output logic [31:0] alu_b_o,
    input  logic [31:0] alu_y_i,
    output logic [2:0]  rf_raddr_a_o,
    output logic [2:0]  rf_raddr_b_o,
    input  logic [31:0] rf_rdata_a_i,
    input  logic [31:0] rf_rdata_b_i,
    output logic        rf_we_o,
    output logic [2:0]  rf_waddr_o,
    output logic [31:0] rf_wdata_o,
    output logic        done_o,
    output logic        err_o,
    output logic        busy_o
);
  typedef enum logic [1:0] {IDLE = 2'd0, EXEC = 2'd1, WB = 2'd2, ERR = 2'd3} state_t;
  state_t state_q, state_d;
  logic [27:0] cmd_q;
  logic [31:0] res_q;

  wire [3:0] op  = cmd_q[27:24];
  wire [2:0] rd  = cmd_q[23:21];

  assign cmd_ready_o  = (state_q == IDLE);
  assign busy_o       = (state_q != IDLE);
  assign err_o        = (state_q == ERR);
  assign rf_raddr_a_o = cmd_q[20:18];
  assign rf_raddr_b_o = cmd_q[17:15];
  assign alu_op_o     = op;
  assign alu_a_o      = rf_rdata_a_i;
  assign alu_b_o      = rf_rdata_b_i;
  assign rf_we_o      = (state_q == WB);
  assign rf_waddr_o   = rd;
  assign rf_wdata_o   = (op == `MC_OP_LDI) ? {17'b0, cmd_q[14:0]} : res_q;
  assign done_o       = (state_q == WB);

  always_comb begin
    state_d = state_q;
    unique case (state_q)
      IDLE: if (cmd_valid_i) begin
              if (cmd_i[27:24] > `MC_OP_LDI)       state_d = ERR;
              else if (cmd_i[27:24] == `MC_OP_LDI) state_d = WB;
              else                                 state_d = EXEC;
            end
      EXEC: state_d = WB;
      WB:   state_d = IDLE;
      ERR:  state_d = ERR;
      default: state_d = IDLE;
    endcase
  end

  always_ff @(posedge clk_i) begin
    if (!rst_ni) begin
      state_q <= IDLE;
      cmd_q   <= '0;
      res_q   <= '0;
    end else begin
      state_q <= state_d;
      if (state_q == IDLE && cmd_valid_i) cmd_q <= cmd_i;
      if (state_q == EXEC) res_q <= alu_y_i;
    end
  end
endmodule
