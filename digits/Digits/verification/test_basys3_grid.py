"""Drive the board pins and verify complete 4x4 and 8x8 UART transactions."""

import os
import random
import struct
from functools import reduce
from operator import xor

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer

CLOCK_NS = 10
BIT_NS = int(os.environ.get("CLKS_PER_BIT", "100")) * CLOCK_NS
GAP_NS = int(os.environ.get("GAP_CYCLES", "888832")) * CLOCK_NS


def request(a, b):
    payload = bytes(x & 255 for row in a + b for x in row)
    return bytes([0xA0 + len(a)]) + payload + bytes([reduce(xor, payload)])


def reference(a, b):
    # Compute full dot products independently of the FPGA's tiling.
    return [[sum(x * y for x, y in zip(row, col)) for col in zip(*b)] for row in a]


def decode(packet, n):
    assert packet[0] == 0x50 + n, f"Unexpected header {packet[0]:02X}"
    assert reduce(xor, packet[1:-1]) == packet[-1], "Bad reply checksum"
    # Each 4x4 quadrant is row-major internally. Restore full row order.
    values = iter(struct.unpack(f"<{n*n}i", packet[1:-1]))
    result = [[0] * n for _ in range(n)]
    for top in range(0, n, 4):
        for left in range(0, n, 4):
            for i in range(top, top + 4):
                for j in range(left, left + 4):
                    result[i][j] = next(values)
    return result


async def send(dut, packet):
    for byte in packet:
        bits = [(byte >> i) & 1 for i in range(8)]
        for level in [0, *bits, 1]:
            dut.rx.value = level
            await Timer(BIT_NS, unit="ns")


async def receive(dut, n):
    packet = bytearray()
    for _ in range(2 + 4 * n * n):
        await FallingEdge(dut.tx)
        await Timer(BIT_NS // 2, unit="ns")
        assert dut.tx.value == 0, "Short start bit"
        byte = 0
        for i in range(8):
            await Timer(BIT_NS, unit="ns")
            byte |= int(dut.tx.value) << i
        await Timer(BIT_NS, unit="ns")
        assert dut.tx.value == 1, "Missing stop bit"
        packet.append(byte)
    return decode(packet, n)


async def quiet(dut, bits):
    for _ in range(2 * bits):
        await Timer(BIT_NS // 2, unit="ns")
        assert dut.tx.value == 1, "Unexpected UART transmission"


async def check(dut, a, b):
    expected = reference(a, b)
    listener = cocotb.start_soon(receive(dut, len(a)))
    await send(dut, request(a, b))
    actual = await listener
    assert actual == expected, f"Got {actual}, expected {expected}"
    for row in (0, 1):
        dut.btnD.value = row
        await quiet(dut, 3)
        left, right = expected[row][:2]
        leds = ((left & 255) << 8) | (right & 255)
        assert int(dut.led.value) == leds, f"LED row {row} expected {leds:04X}"
    dut.btnD.value = 0
    await Timer(3, unit="ns")


async def reject(dut, packet, idle_bits):
    listener = cocotb.start_soon(quiet(dut, len(packet) * 10 + idle_bits))
    await send(dut, packet)
    await listener


@cocotb.test(timeout_time=30000 * BIT_NS + GAP_NS, timeout_unit="ns")
async def test_matrix_grid(dut):
    dut.rx.value = 1
    dut.btnU.value = 1
    dut.btnD.value = 0
    Clock(dut.clk, CLOCK_NS, unit="ns").start(start_high=False)
    await Timer(10 * CLOCK_NS, unit="ns")
    dut.btnU.value = 0
    await Timer(10 * CLOCK_NS + 3, unit="ns")
    assert dut.tx.value == 1 and int(dut.led.value) == 0

    a = [[2, 4, 1, 2], [6, 8, 3, 4], [1, 0, -1, 2], [0, 1, 2, -1]]
    b = [[1, 3, 2, -1], [5, 7, 0, 1], [2, 0, 1, 0], [0, 2, 0, 1]]
    await check(dut, a, b)

    rng = random.Random(15)
    x, y = ([[rng.randint(-128, 127) for _ in range(8)] for _ in range(8)]
            for _ in range(2))
    await check(dut, x, y)

    # Reject a checksum error, then accept the next frame without a reset.
    damaged = bytearray(request(b, a))
    damaged[-1] ^= 1
    await reject(dut, damaged, 100)
    await check(dut, b, a)

    # The inter-byte timeout stays fixed in board clocks as baud changes.
    await reject(dut, request(x, y)[:19], GAP_NS // BIT_NS + 20)
    await check(dut, [[-128] * 4] * 4, [[-128] * 4] * 4)  # +65536
    await check(dut, [[-128] * 8] * 8, [[127] * 8] * 8)   # -130048

    # Header bytes A4, A8, 54, 58 must also work as ordinary payload data.
    x[0][:4] = [-92, -88, 84, 88]
    identity = [[int(i == j) for j in range(8)] for i in range(8)]
    await check(dut, x, identity)

