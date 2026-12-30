"""Check both UART wires and the LED readout at the board's full clock rate."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer

CLOCK_NS = 10
BIT_NS = 868 * CLOCK_NS  # 100 MHz / 115200 baud, rounded to whole clocks


async def send(dut, byte, stop=1):
    # 8N1 sends one low start bit, data least significant bit first, then stop.
    data = [(byte >> bit) & 1 for bit in range(8)]
    for value in [0, *data, stop]:
        dut.rx.value = value
        await Timer(BIT_NS, unit="ns")
    dut.rx.value = 1


async def check_echoes(dut, payload):
    # Start listening before sending. TX can echo while RX gets the next byte.
    for expected in payload:
        await FallingEdge(dut.tx)
        await Timer(BIT_NS // 2, unit="ns")
        assert dut.tx.value == 0, "Start bit ended early"
        actual = 0
        for bit in range(8):
            await Timer(BIT_NS, unit="ns")  # sample the middle of each bit
            actual |= int(dut.tx.value) << bit
        await Timer(BIT_NS, unit="ns")
        assert dut.tx.value == 1, "Missing TX stop bit"
        assert actual == expected, f"Sent {expected:02X}, got {actual:02X}"


@cocotb.test(timeout_time=1500, timeout_unit="us")
async def test_uart(dut):
    dut.rx.value = 1
    dut.btnU.value = 1
    Clock(dut.clk, CLOCK_NS, unit="ns").start(start_high=False)
    await ClockCycles(dut.clk, 10)
    await FallingEdge(dut.clk)
    dut.btnU.value = 0
    await Timer(103, unit="ns")  # RX changes between clock edges
    assert dut.tx.value == 1 and int(dut.led.value) == 0

    payload = [0x00, 0xFF, 0xA5, 0x42]
    listener = cocotb.start_soon(check_echoes(dut, payload))
    for count, byte in enumerate(payload, start=1):
        await send(dut, byte)  # no extra idle bits between frames
        assert int(dut.led.value) == (count << 8) | byte, f"LEDs after byte {count}"
    await listener
    await Timer(BIT_NS, unit="ns")

    # A low stop bit invalidates the frame. No extra echo or LED update.
    await send(dut, 0x96, stop=0)
    for _ in range(24):
        await Timer(BIT_NS // 2, unit="ns")
        assert dut.tx.value == 1, "Unexpected echo of a malformed frame"
    assert int(dut.led.value) == 0x0442

    # The next good frame should still be received normally.
    listener = cocotb.start_soon(check_echoes(dut, [0x81]))
    await send(dut, 0x81)
    await listener
    assert int(dut.led.value) == 0x0581
