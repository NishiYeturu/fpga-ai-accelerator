"""Exercise the LED view, timing, bounce rejection and one-step pulses."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge


@cocotb.test()
async def buttons(dut):
    dut.sw.value = 0
    dut.btnC.value = dut.btnU.value = dut.btnR.value = dut.btnD.value = 0
    Clock(dut.clk, 10, unit="ns").start(start_high=False)

    async def drive(word, keys, want, cycles=12):
        await FallingEdge(dut.clk)
        dut.sw.value = word
        for letter in "CURD":
            getattr(dut, "btn" + letter).value = int(letter in keys)
        for _ in range(cycles):
            await RisingEdge(dut.clk)
        await ReadOnly()
        actual = int(dut.led.value)
        assert actual == want, f"{keys!r}, SW={word:04X}: {actual:04X} != {want:04X}"

    await drive(0, "", 0)
    await drive(0x1302, "C", 0, 3)
    await drive(0x1302, "", 0)
    await drive(0x1302, "C", 0x0200)
    await drive(0xFFFF, "C", 0x0200, 40)
    await drive(0x5704, "", 0x0200)
    await drive(0x5704, "C", 0x1606)
    await drive(0x5704, "D", 0x0402)
    await drive(0x5704, "", 0x1606)
    await drive(0x5704, "R", 0x1622)
    await drive(0, "D", 0x0004)
    await drive(0, "", 0x1622)
    await drive(0, "R", 0x1622)
    await drive(0x1234, "CU", 0)
    await drive(0x1234, "C", 0)
    await drive(0, "", 0)
    # A = -2, B0 = -3, B1 = +4. The right byte ends at -8.
    await drive(0xD4FE, "C", 0x0600)
    await drive(0, "", 0x0600)
    await drive(0, "R", 0x06F8)
