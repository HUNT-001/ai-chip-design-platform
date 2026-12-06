# Synchronous traps and mret: ecall and an illegal instruction, each handled by
# skipping the instruction.  mtvec is the 256-byte-aligned vector table with
# mode 1, which is the only form Ibex holds.
#include "common.inc"
  .section .vectors, "ax"
  .option norvc
vec:
  j handler              # slot 0: every synchronous exception
  .rept 31
  j .
  .endr

  .section .text.start, "ax"
  .option norvc
  .globl _start
_start:
  la     t0, vec
  ori    t0, t0, 1
  csrw   mtvec, t0
  li     a0, 0x12345678
  csrw   mscratch, a0
  csrr   a1, mscratch
  ecall
  csrrw  x0, cycle, x0   # write to a read-only CSR: illegal instruction
  HALT

handler:
  csrr   t3, mcause
  csrr   t4, mepc
  addi   t4, t4, 4
  csrw   mepc, t4
  mret
