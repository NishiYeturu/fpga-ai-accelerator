"""Two tests for the four-PE array. Run with make DUT=systolic_array."""
import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, ReadOnly


def read_sums(dut):
    # Row-major order: top row first, then bottom row.
    return tuple(port.value.to_signed() for port in
                 (dut.c00, dut.c01, dut.c10, dut.c11))


def drive_lanes(dut, lanes):
    # None means a bubble. The integer 0 is a valid operand.
    for name, value in zip(("a0", "a1", "b0", "b1"), lanes):
        getattr(dut, name).value = 0 if value is None else int(value)
        getattr(dut, name + "_valid").value = int(value is not None)


async def start_array(dut):
    dut.rst.value = 1
    dut.advance.value = 0
    drive_lanes(dut, (None, None, None, None))
    clock = Clock(dut.clk, 10, unit="ns")
    clock.start(start_high=False)
    await RisingEdge(dut.clk)
    await ReadOnly()
    assert read_sums(dut) == (0, 0, 0, 0), "Reset failed"


async def step(dut, lanes, expected, label, advance=1):
    # Present operands half a clock period before the active edge.
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    dut.advance.value = advance
    drive_lanes(dut, lanes)
    await RisingEdge(dut.clk)
    await ReadOnly()
    actual = read_sums(dut)
    dut._log.info(f"{label}  inputs={lanes}  sums={actual}")
    assert actual == expected, f"{label}: expected {expected}, got {actual}"
    return actual


def check_numpy(a, b, actual):
    # Widen before multiplying so the reference can hold INT32 results.
    reference = np.array(a, dtype=np.int32) @ np.array(b, dtype=np.int32)
    np.testing.assert_array_equal(np.array(actual).reshape(2, 2), reference)


@cocotb.test()
async def test_four_edges(dut):
    await start_array(dut)
    a = [[2, 4], [6, 8]]
    b = [[1, 3], [5, 7]]

    #          a0    a1    b0    b1       c00 c01 c10 c11
    trace = [
        ((     2, None,    1, None),    ( 2,  0,  0,  0)),
        ((     4,    6,    5,    3),    (22,  6,  6,  0)),
        ((  None,    8, None,    7),    (22, 34, 46, 18)),
        ((  None, None, None, None),    (22, 34, 46, 74)),
    ]
    # Keep advance high on edge 4. PE11 still has 8 and 7 to consume.
    for edge, (lanes, expected) in enumerate(trace, start=1):
        actual = await step(dut, lanes, expected, f"Edge {edge}")
    check_numpy(a, b, actual)


@cocotb.test()
async def test_signed_stall(dut):
    await start_array(dut)
    a = [[-128, -128], [0, 3]]
    b = [[-128, 2], [-128, -5]]

    await step(dut, (-128, None, -128, None), (16384, 0, 0, 0), "Edge 1")
    await step(dut, (-128, 0, -128, 2), (32768, -256, 0, 0), "Edge 2")
    # Deliberately change all inputs during a stall. No PE may consume
    # them. The next two steps also check the data that was in flight.
    await step(dut, (9, 8, 7, 6), (32768, -256, 0, 0), "Stall", advance=0)
    await step(dut, (None, 3, None, -5), (32768, 384, -384, 0), "Resume")
    actual = await step(dut, (None, None, None, None),
                        (32768, 384, -384, -15), "Drain")
    check_numpy(a, b, actual)
