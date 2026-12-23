"""cocotb tests for the Day 15 minicore ALU (phase15/rtl/mc_alu.sv).

The reference model is Python, written separately from the RTL and from the
SystemVerilog golden in sim/tb_mc_alu.sv.  File name starts with ``cocotb_`` so
pytest does not collect it.
"""
import random

import cocotb
from cocotb.triggers import Timer

MASK = 0xFFFFFFFF
CORNERS = (0, 1, 2, 0x1F, 0x20, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFE, 0xFFFFFFFF)


def reference(op: int, a: int, b: int) -> int:
    sh = b & 31
    return {0: (a + b) & MASK, 1: (a - b) & MASK, 2: a & b, 3: a | b, 4: a ^ b, 5: int(a < b),
            6: (a << sh) & MASK, 7: a >> sh}.get(op, 0)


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
        await _check(dut, rng.randrange(16), rng.getrandbits(32), rng.getrandbits(32), fails)
    _report(dut, "random_vectors", n, fails)


@cocotb.test()
async def corner_vectors(dut):
    fails: list = []
    n = 0
    for op in range(16):
        for a in CORNERS:
            for b in CORNERS:
                await _check(dut, op, a, b, fails)
                n += 1
    _report(dut, "corner_vectors", n, fails)
