# One machine timer interrupt from simple_system's timer at 0x00030000.  Spike
# has no such timer, so a pair from this program is never a pass.
#include "common.inc"
  .section .vectors, "ax"
  .option norvc
vec:
  .rept 7
  j .
  .endr
  j irq_handler          # slot 7: machine timer interrupt
  .rept 24
  j .
  .endr

  .section .text.start, "ax"
  .option norvc
  .globl _start
_start:
  la     t0, vec
  ori    t0, t0, 1
  csrw   mtvec, t0
  li     s2, 0
  li     t0, 0x30000
  sw     zero, 12(t0)    # mtimecmph = 0
  li     t1, 40
  sw     t1, 8(t0)       # mtimecmp = 40
  li     t1, 0x80
  csrs   mie, t1
  csrsi  mstatus, 8
1:
  beqz   s2, 1b
  HALT

irq_handler:
  li     t0, 0x30000
  li     t1, -1
  sw     t1, 12(t0)      # mtimecmph = max: clears the timer interrupt
  li     s2, 1
  mret
