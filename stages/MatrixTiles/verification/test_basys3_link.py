"""Exercise the whole UART-to-matrix path through the board's external pins."""

import os
import random
import struct

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer

CLOCK_NS = 10
BIT_NS = int(os.environ.get("CLKS_PER_BIT", "16")) * CLOCK_NS


def checksum(payload):
    result = 0
    for byte in payload:
        result ^= byte
    return result


def request(a, b):
    payload = struct.pack("8b", *a, *b)
    return bytes([0xA5]) + payload + bytes([checksum(payload)])


def reference(a, b):
    # Each result is one row of A dotted with one column of B.
    return tuple(
        sum(a[2 * i + k] * b[2 * k + j] for k in range(2))
        for i in range(2)
        for j in range(2)
    )


async def send(dut, packet):
    for byte in packet:
        data = [(byte >> bit) & 1 for bit in range(8)]
        for level in [0, *data, 1]:  # start, least significant bit first, stop
            dut.rx.value = level
            await Timer(BIT_NS, unit="ns")


async def receive(dut):
    packet = bytearray()
    for _ in range(18):
        await FallingEdge(dut.tx)
        await Timer(BIT_NS // 2, unit="ns")
        assert dut.tx.value == 0, "Short TX start bit"
        value = 0
        for bit in range(8):
            await Timer(BIT_NS, unit="ns")
            value |= int(dut.tx.value) << bit
        await Timer(BIT_NS, unit="ns")
        assert dut.tx.value == 1, "Missing TX stop bit"
        packet.append(value)
    assert packet[0] == 0x5A, f"Bad reply header {packet.hex()}"
    assert packet[-1] == checksum(packet[1:17]), f"Bad reply checksum {packet.hex()}"
    return struct.unpack("<4i", packet[1:17])


async def quiet(dut, bit_times):
    # Sample twice per bit to catch an unexpected start bit.
    for _ in range(2 * bit_times):
        await Timer(BIT_NS // 2, unit="ns")
        assert dut.tx.value == 1, "Unexpected UART transmission"


async def check(dut, a, b):
    expected = reference(a, b)
    listener = cocotb.start_soon(receive(dut))
    await send(dut, request(a, b))
    actual = await listener
    assert actual == expected, f"{a} x {b} gave {actual}, expected {expected}"
    for row in (0, 1):
        dut.btnD.value = row
        await quiet(dut, 2)
        left, right = expected[2 * row:2 * row + 2]
        leds = ((left & 255) << 8) | (right & 255)
        assert int(dut.led.value) == leds, f"LED row {row} expected {leds:04X}"
    dut.btnD.value = 0
    await Timer(3, unit="ns")  # drive the next packet between clock edges


async def rejected(dut, packet, idle_bits):
    monitor = cocotb.start_soon(quiet(dut, 10 * len(packet) + idle_bits))
    await send(dut, packet)
    await monitor


@cocotb.test(timeout_time=2500, timeout_unit="us")
async def test_matrix_link(dut):
    dut.btnU.value = 1
    dut.btnD.value = 0
    dut.rx.value = 1
    Clock(dut.clk, CLOCK_NS, unit="ns").start(start_high=False)
    await Timer(10 * CLOCK_NS, unit="ns")
    dut.btnU.value = 0
    await Timer(10 * CLOCK_NS + 3, unit="ns")
    assert dut.tx.value == 1 and int(dut.led.value) == 0

    a, b = (2, 4, 6, 8), (1, 3, 5, 7)
    assert reference(a, b) == (22, 34, 46, 74)
    await check(dut, a, b)
    await check(dut, a, (1, 0, 0, 1))
    await check(dut, (-128,) * 4, (-128,) * 4)  # 32768 needs more than signed INT16
    await check(dut, (-128,) * 4, (127,) * 4)
    await check(dut, (-91, 90, -1, 0), (127, -128, -91, 3))  # A5 and 5A as data

    # A bad checksum may not produce a result. Retry without resetting.
    corrupt = bytearray(request(a, b))
    corrupt[-1] ^= 1
    await rejected(dut, corrupt, 200)
    await check(dut, b, a)

    # After the 1024-bit idle timeout the next packet must start cleanly.
    await rejected(dut, request(a, b)[:5], 1040)
    await check(dut, a, b)

    rng = random.Random(14)
    for _ in range(16):
        values = [rng.randint(-128, 127) for _ in range(8)]
        await check(dut, values[:4], values[4:])
