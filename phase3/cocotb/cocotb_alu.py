"""cocotb tests for the Phase-3 ALU (phase3/rtl/alu.sv).

The reference model below is written in Python, separately from the RTL and
from the SystemVerilog golden in sim/tb_alu.sv.  Two tests:

* ``random_vectors``  random op/a/b, seeded from cocotb's RANDOM_SEED
* ``corner_vectors``  every op against a fixed list of corner operands.  The
  list includes 0xDEADBEEF because the injected defect is known (alu.sv's
  INJECT_BUG); it is a fixture for the campaign, not a discovery.

File name starts with ``cocotb_`` so pytest does not collect it.
"""
import random

import cocotb
from cocotb.triggers import Timer

MASK = 0xFFFFFFFF
CORNERS = (0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFE, 0xFFFFFFFF, 0x0000FFFF, 0xDEADBEEF)


def _signed(x: int) -> int:
    return x - (1 << 32) if x & 0x80000000 else x


def reference(op: int, a: int, b: int) -> int:
    if op == 0:
        return (a + b) & MASK
    if op == 1:
        return (a - b) & MASK
    if op == 2:
        return a & b
    if op == 3:
        return a | b
    if op == 4:
        return a ^ b
    if op == 5:
        return int(_signed(a) < _signed(b))
    if op == 6:
        return int(a < b)
    return a


async def _check(dut, op: int, a: int, b: int, fails: list) -> None:
    dut.op_i.value = op
    dut.a_i.value = a
    dut.b_i.value = b
    await Timer(1, units="ns")
    got = int(dut.y_o.value)
    want = reference(op, a, b)
    if got != want:
        fails.append((op, a, b, got, want))


def _report(dut, name: str, n: int, fails: list) -> None:
    for op, a, b, got, want in fails[:5]:
        dut._log.error("MISMATCH %s op=%d a=%08x b=%08x got=%08x want=%08x", name, op, a, b, got, want)
    dut._log.info("RESULT %s n=%d fails=%d", name, n, len(fails))
    assert not fails, f"{len(fails)} of {n} vectors mismatched; first {fails[0]}"


@cocotb.test()
async def random_vectors(dut):
    rng = random.Random(cocotb.RANDOM_SEED)
    n = int(cocotb.plusargs.get("NVEC", 2000))
    fails: list = []
    for _ in range(n):
        await _check(dut, rng.randrange(8), rng.getrandbits(32), rng.getrandbits(32), fails)
    _report(dut, "random_vectors", n, fails)


@cocotb.test()
async def corner_vectors(dut):
    fails: list = []
    n = 0
    for op in range(8):
        for a in CORNERS:
            for b in CORNERS:
                await _check(dut, op, a, b, fails)
                n += 1
    _report(dut, "corner_vectors", n, fails)
