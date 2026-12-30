"""Check full 32-bit partial sums and registered data after every edge."""
from random import Random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge


@cocotb.test()
async def row_pipeline(dut):
    dut.rst.value = 1
    dut.in_valid.value = 0
    dut.advance.value = 0
    dut.a.value = dut.b0.value = dut.b1.value = 0
    Clock(dut.clk, 10, unit="ns").start(start_high=False)
    s0, s1 = 0, 0
    pending = None
    forwarded = 0

    async def tick(a=0, b0=0, b1=0, valid=1, advance=1, rst=0):
        nonlocal s0, s1, pending, forwarded
        await FallingEdge(dut.clk)
        dut.a.value, dut.b0.value, dut.b1.value = a, b0, b1
        dut.rst.value = rst
        dut.in_valid.value = valid
        dut.advance.value = advance
        if rst:
            s0 = s1 = forwarded = 0
            pending = None
        elif advance:
            forwarded = 0
            if pending is not None:
                forwarded, delayed_b1 = pending
                s1 += forwarded * delayed_b1
            pending = (a, b1) if valid else None
            if valid:
                s0 += a * b0
        await RisingEdge(dut.clk)
        await ReadOnly()
        expected = (s0, s1, pending[0] if pending else 0, forwarded)
        actual = tuple(port.value.to_signed() for port in
                       (dut.sum0, dut.sum1, dut.left_a, dut.right_a))
        assert actual == expected, f"sum0,sum1,A0,A1: {actual} != {expected}"
        return actual

    await tick(rst=1, advance=0)
    assert await tick(2, 1, 3) == (2, 0, 2, 0)
    assert await tick(-5, 99, 55, advance=0) == (2, 0, 2, 0)
    assert await tick(4, 5, 7) == (22, 6, 4, 2)
    assert await tick(123, -8, -8, valid=0) == (22, 34, 0, 4)
    assert await tick(valid=0) == (22, 34, 0, 0)
    await tick(rst=1)
    await tick(6, 1, 3)
    await tick(8, 5, 7)
    assert await tick(valid=0) == (46, 74, 0, 8)

    # No board switch limit here. Check full signed INT8 products and bit 16.
    await tick(rst=1)
    for _ in range(4):
        await tick(-128, -128, 127)
    assert await tick(valid=0) == (65536, -65024, 0, -128)
    rng = Random(2026)
    for _ in range(1000):
        await tick(*(rng.randint(-128, 127) for _ in range(3)),
                   valid=int(rng.random() < 0.75),
                   advance=int(rng.random() < 0.8),
                   rst=int(rng.random() < 0.03))
    await tick(valid=0)
    dut._log.info("Two row results, signed limits and 1000 random cycles passed")
