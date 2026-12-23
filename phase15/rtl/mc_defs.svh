// Shared encodings for the Day 15 minicore fixture. Listed first in every
// compile, so the macros are defined for the files that follow.
`ifndef MC_DEFS_SVH
`define MC_DEFS_SVH
`define MC_OP_ADD  4'd0
`define MC_OP_SUB  4'd1
`define MC_OP_AND  4'd2
`define MC_OP_OR   4'd3
`define MC_OP_XOR  4'd4
`define MC_OP_SLTU 4'd5
`define MC_OP_SLL  4'd6
`define MC_OP_SRL  4'd7
`define MC_OP_LDI  4'd8
`endif
