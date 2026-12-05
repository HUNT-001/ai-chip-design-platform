// RVFI event recorder, bound into ibex_core from outside: no Ibex RTL is edited.
//
// It writes rvfi_events.jsonl in the run directory, one JSON object per event.
// It applies no field rule; rvfi_to_commitlog.py turns the events into the
// canonical commit log.
//
//   {"ev":"csr", ...}     the value a CSR holds after an explicit CSR write
//   {"ev":"retire", ...}  one RVFI record (rvfi_valid)
//   {"ev":"save", ...}    cs_registers saving mcause/mepc/mtval for a trap or
//                         an interrupt, at the save strobe itself
//
// rvfi_intr and rvfi_pc_wdata are deliberately not connected: upstream removed
// the exception marking from rvfi_intr (f1cea015).
module ava_rvfi_tracer (
  input logic                 clk_i,
  input logic                 rst_ni,

  input logic                 rvfi_valid,
  input logic [31:0]          rvfi_insn,
  input logic                 rvfi_trap,
  input logic [1:0]           rvfi_mode,
  input logic [4:0]           rvfi_rd_addr,
  input logic [31:0]          rvfi_rd_wdata,
  input logic [31:0]          rvfi_pc_rdata,
  input logic [31:0]          rvfi_mem_addr,
  input logic [3:0]           rvfi_mem_wmask,
  input logic [31:0]          rvfi_mem_wdata,

  // from ibex_cs_registers
  input logic                 csr_we,
  input logic [11:0]          csr_addr,
  input logic                 save_cause,
  input logic                 mepc_en,
  input logic                 debug_mode,
  input logic [31:0]          mepc_d,
  input ibex_pkg::exc_cause_t mcause_d,
  input logic [31:0]          mtval_d,
  input ibex_pkg::priv_lvl_e  priv_q,
  input logic [31:0]          mtvec_q,
  input logic [31:0]          mepc_q,
  input ibex_pkg::exc_cause_t mcause_q,
  input logic [31:0]          mtval_q,
  input logic [31:0]          mscratch_q,
  input ibex_pkg::irqs_t      mie_q,
  input logic                 mstatus_mie,
  input logic                 mstatus_mpie,
  input ibex_pkg::priv_lvl_e  mstatus_mpp,
  input logic                 mstatus_mprv,
  input logic                 mstatus_tw
);
  import ibex_pkg::*;

  integer      fd;
  logic        written_q;     // a CSR write happened on the previous edge
  logic [11:0] written_addr_q;

  // The same packing as ibex_cs_registers' CSR_MCAUSE read.
  function automatic logic [31:0] pack_cause(exc_cause_t c);
    return {c.irq_ext | c.irq_int, c.irq_int ? {26{1'b1}} : 26'b0, c.lower_cause[4:0]};
  endfunction

  // What a read of `addr` returns, for the CSRs this recorder knows.  Any other
  // address is written as null, which the assembler refuses.
  function automatic string committed(logic [11:0] addr);
    logic [31:0] v;
    v = '0;
    case (addr)
      12'h300: begin
        v[CSR_MSTATUS_MIE_BIT]                              = mstatus_mie;
        v[CSR_MSTATUS_MPIE_BIT]                             = mstatus_mpie;
        v[CSR_MSTATUS_MPP_BIT_HIGH:CSR_MSTATUS_MPP_BIT_LOW] = mstatus_mpp;
        v[CSR_MSTATUS_MPRV_BIT]                             = mstatus_mprv;
        v[CSR_MSTATUS_TW_BIT]                               = mstatus_tw;
      end
      12'h304: begin
        v[CSR_MSIX_BIT]                       = mie_q.irq_software;
        v[CSR_MTIX_BIT]                       = mie_q.irq_timer;
        v[CSR_MEIX_BIT]                       = mie_q.irq_external;
        v[CSR_MFIX_BIT_HIGH:CSR_MFIX_BIT_LOW] = mie_q.irq_fast;
      end
      12'h305: v = mtvec_q;
      12'h340: v = mscratch_q;
      12'h341: v = mepc_q;
      12'h342: v = pack_cause(mcause_q);
      12'h343: v = mtval_q;
      default: return "null";
    endcase
    return $sformatf("\"0x%08x\"", v);
  endfunction

  initial fd = $fopen("rvfi_events.jsonl", "w");

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      written_q      <= 1'b0;
      written_addr_q <= '0;
    end else begin
      // The order of these three matters: a CSR write is seen one edge before
      // its instruction's RVFI record, and its value is in the register now.
      if (written_q)
        $fdisplay(fd, "{\"ev\":\"csr\",\"addr\":\"0x%03x\",\"value\":%s}",
                  written_addr_q, committed(written_addr_q));
      if (rvfi_valid) begin
        $fwrite(fd, "{\"ev\":\"retire\",\"pc\":\"0x%08x\",\"insn\":\"0x%08x\",\"trap\":%0d,",
                rvfi_pc_rdata, rvfi_insn, rvfi_trap);
        $fwrite(fd, "\"mode\":%0d,\"rd_addr\":%0d,\"rd_wdata\":\"0x%08x\",",
                rvfi_mode, rvfi_rd_addr, rvfi_rd_wdata);
        $fwrite(fd, "\"mem_addr\":\"0x%08x\",\"mem_wmask\":%0d,\"mem_wdata\":\"0x%08x\"}\n",
                rvfi_mem_addr, rvfi_mem_wmask, rvfi_mem_wdata);
      end
      // Debug entry saves depc, not mepc/mcause: mepc_en is low for it.
      if (save_cause && mepc_en && !debug_mode) begin
        $fwrite(fd, "{\"ev\":\"save\",\"cause\":\"0x%08x\",\"epc\":\"0x%08x\",",
                pack_cause(mcause_d), mepc_d);
        $fwrite(fd, "\"tval\":\"0x%08x\",\"mtvec\":\"0x%08x\",\"mode\":%0d}\n",
                mtval_d, mtvec_q, priv_q);
      end
      written_q      <= csr_we;
      written_addr_q <= csr_addr;
    end
  end

  final $fclose(fd);
endmodule

bind ibex_core ava_rvfi_tracer u_ava_rvfi_tracer (
  .clk_i, .rst_ni,
  .rvfi_valid, .rvfi_insn, .rvfi_trap, .rvfi_mode,
  .rvfi_rd_addr, .rvfi_rd_wdata, .rvfi_pc_rdata,
  .rvfi_mem_addr, .rvfi_mem_wmask, .rvfi_mem_wdata,
  .csr_we       (cs_registers_i.csr_we_int),
  .csr_addr     (cs_registers_i.csr_addr),
  .save_cause   (cs_registers_i.csr_save_cause_i),
  .mepc_en      (cs_registers_i.mepc_en),
  .debug_mode   (cs_registers_i.debug_mode_i),
  .mepc_d       (cs_registers_i.mepc_d),
  .mcause_d     (cs_registers_i.mcause_d),
  .mtval_d      (cs_registers_i.mtval_d),
  .priv_q       (cs_registers_i.priv_lvl_q),
  .mtvec_q      (cs_registers_i.mtvec_q),
  .mepc_q       (cs_registers_i.mepc_q),
  .mcause_q     (cs_registers_i.mcause_q),
  .mtval_q      (cs_registers_i.mtval_q),
  .mscratch_q   (cs_registers_i.mscratch_q),
  .mie_q        (cs_registers_i.mie_q),
  .mstatus_mie  (cs_registers_i.mstatus_q.mie),
  .mstatus_mpie (cs_registers_i.mstatus_q.mpie),
  .mstatus_mpp  (cs_registers_i.mstatus_q.mpp),
  .mstatus_mprv (cs_registers_i.mstatus_q.mprv),
  .mstatus_tw   (cs_registers_i.mstatus_q.tw)
);
