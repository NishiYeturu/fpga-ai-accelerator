"""Exercise the board controls with the four-sample simulation debounce."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge


@cocotb.test()
async def manual_and_automatic(dut):
    dut.sw.value = 0
    for key in "UCLRD":
        getattr(dut, "btn" + key).value = 0
    Clock(dut.clk, 10, unit="ns").start(start_high=False)

    async def drive(key, expected, *, word=0, cycles=20):
        await FallingEdge(dut.clk)
        dut.sw.value = word
        for letter in "UCLRD":
            getattr(dut, "btn" + letter).value = int(letter == key)
        for _ in range(cycles):
            await RisingEdge(dut.clk)
        await ReadOnly()
        if expected is not None:
            got = int(dut.led.value)
            assert got == expected, (
                f"button={key!r}, switches={word:04X}, "
                f"LEDs={got:04X}, expected {expected:04X}"
            )

    async def rows(top, bottom):
        # Releasing down must bring back the top row without advancing.
        await drive("", top)
        await drive("D", bottom)
        await drive("", top)

    await drive("U", 0)
    await drive("", 0)
    await drive("C", 0, cycles=3)  # too short to count
    await drive("", 0)
    for top, bottom in [(0x0200, 0), (0x1606, 0x0600),
                        (0x1622, 0x2E12), (0x1622, 0x2E4A)]:
        await drive("C", top, cycles=50)  # long hold still means one step
        await rows(top, bottom)
    await drive("C", 0x1622)  # completed sums stay put
    await rows(0x1622, 0x2E4A)

    # Restart a partial calculation. Right must clear the old partial sums.
    await drive("U", 0)
    await drive("", 0)
    await drive("C", 0x0200)
    await drive("", 0x0200)
    await drive("R", 0x1622)
    await rows(0x1622, 0x2E4A)

    # A = [[-2, 3], [4, -5]], B = [[6, -7], [-8, 9]].
    await drive("U", 0)
    for word in (0xFE03, 0x04FB, 0x06F9, 0xF809):
        await drive("", 0, word=word)
        await drive("L", None, word=word)
        await drive("", 0, word=word)
    # Results [[-36, 41], [64, -73]], showing the low eight bits of each.
    await drive("R", 0xDC29)
    await rows(0xDC29, 0x40B7)
    await drive("U", 0)
    await drive("", 0)
    await drive("R", 0x1622)
    await rows(0x1622, 0x2E4A)
