"""Check the signed 32-bit sum in each PE after every edge."""
from random import Random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge


def partial_sums(a, b, steps):
    # The first product reaches PE(i,j) on accepted step 1 + i + j.
    result = []
    for i in range(2):
        for j in range(2):
            terms = min(2, max(0, steps - i - j))
            result.append(sum(a[i][k] * b[k][j] for k in range(terms)))
    return tuple(result)


@cocotb.test()
async def signed_matrix_products(dut):
    names = ("a0", "a1", "b0", "b1")
    outputs = (dut.c00, dut.c01, dut.c10, dut.c11)
    dut.rst.value = 1
    dut.advance.value = 0
    for name in names:
        getattr(dut, name).value = 0
        getattr(dut, name + "_valid").value = 0
    Clock(dut.clk, 10, unit="ns").start(start_high=False)

    async def tick(inputs, expected, *, advance=1, reset=0):
        await FallingEdge(dut.clk)
        dut.rst.value = reset
        dut.advance.value = advance
        for name, data in zip(names, inputs):
            # None is a bubble. Use nonzero junk to catch missing valid checks.
            getattr(dut, name).value = 99 if data is None else data
            getattr(dut, name + "_valid").value = int(data is not None)
        await RisingEdge(dut.clk)
        await ReadOnly()
        got = tuple(port.value.to_signed() for port in outputs)
        assert got == expected, (
            f"inputs={inputs}, advance={advance}, reset={reset}, "
            f"got {got}, expected {expected}"
        )

    rng = Random(2026)
    zero = (0, 0, 0, 0)
    junk = (11, -12, 13, -14)

    async def run(a, b, directed=None):
        await tick(junk, zero, advance=0, reset=1)
        # A moves right, B moves down. Start row 1 and column 1 one step late.
        stream = [
            (a[0][0], None,    b[0][0], None),
            (a[0][1], a[1][0], b[1][0], b[0][1]),
            (None,    a[1][1], None,    b[1][1]),
            (None,    None,    None,    None),
        ]
        previous = zero
        for step, inputs in enumerate(stream, 1):
            stalls = 1 if directed else rng.randrange(3)
            for _ in range(stalls):
                await tick(junk, previous, advance=0)
            expected = partial_sums(a, b, step)
            if directed:
                assert expected == directed[step - 1]
            await tick(inputs, expected)
            previous = expected
        await tick((None,) * 4, previous)

    await run([[2, 4], [6, 8]], [[1, 3], [5, 7]], [
        (2, 0, 0, 0), (22, 6, 6, 0), (22, 34, 46, 18), (22, 34, 46, 74)
    ])
    # Reset wins even with valid data on a stalled edge mid-computation.
    await tick(junk, zero, reset=1)
    await tick((5, None, -3, None), (-15, 0, 0, 0))
    await tick(junk, zero, advance=0, reset=1)
    await tick((None, 1, None, 1), zero)
    await run([[-128, -128], [127, 0]], [[-128, 127], [-128, -128]])
    for _ in range(128):
        a = [[rng.randint(-128, 127) for _ in range(2)] for _ in range(2)]
        b = [[rng.randint(-128, 127) for _ in range(2)] for _ in range(2)]
        await run(a, b)
