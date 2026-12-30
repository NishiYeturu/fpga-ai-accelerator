"""Basys 3 MAC board test. The Icarus Makefile sets DEBOUNCE_CYCLES to four."""
from random import Random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge


@cocotb.test()
async def test_buttons_and_signed_mac(dut):
    dut.btnC.value = 0
    dut.btnU.value = 0
    dut.btnD.value = 0
    dut.sw.value = 0
    Clock(dut.clk, 10, unit="ns").start(start_high=False)

    async def drive(a=0, b=0, *, center=0, up=0, down=0, cycles=10, want=None):
        # Update away from the sampling edge. Check after all clocked updates.
        await FallingEdge(dut.clk)
        dut.sw.value = ((b & 255) << 8) | (a & 255)
        dut.btnC.value = center
        dut.btnU.value = up
        dut.btnD.value = down
        for _ in range(cycles):
            await RisingEdge(dut.clk)
        await ReadOnly()
        if want is not None:
            got = int(dut.led.value)
            assert got == (want & 0xFFFF), (
                f"a={a}, b={b}, C={center}, U={up}, D={down}, "
                f"LEDs 0x{got:04X}, expected 0x{want & 0xFFFF:04X}"
            )

    await drive(want=0)
    # Contact chatter before a press. None of the high runs reaches four.
    for c, length in [(1, 2), (0, 1), (1, 3), (0, 5)]:
        await drive(3, 4, center=c, cycles=length, want=0)

    await drive(3, 4, center=1, cycles=60, want=12)
    # Short release, then a long hold with a different product. No extra add.
    await drive(3, 4, cycles=2, want=12)
    await drive(9, 9, center=1, cycles=40, want=12)
    await drive(3, 4, want=12)
    await drive(3, 4, center=1, want=24)
    await drive(want=24)

    # Simultaneous reset and press. A held center cannot retrigger on release of up.
    await drive(3, 4, center=1, up=1, want=0)
    await drive(3, 4, center=1, want=0)
    await drive(want=0)
    await drive(-128, 1, center=1, want=-128)
    await drive(down=1, want=0xFFFF)
    await drive(want=0xFF80)
    await drive(up=1, want=0)
    await drive(want=0)

    # Four 16384s carry into bit 16. The low half alone looks like zero.
    for i in range(1, 5):
        await drive(-128, -128, center=1, want=i * 16384)
        await drive(want=i * 16384)
    await drive(down=1, want=1)
    await drive(want=0)

    rng = Random(2026)
    expected = 65536
    for _ in range(128):
        a, b = rng.randint(-128, 127), rng.randint(-128, 127)
        expected = (expected + a * b) & 0xFFFFFFFF
        await drive(a, b, center=1, cycles=rng.randint(10, 32), want=expected)
        await drive(down=1, want=expected >> 16)
        await drive(want=expected)
    dut._log.info("Button, signed arithmetic, carry and 128 random MAC checks passed")
