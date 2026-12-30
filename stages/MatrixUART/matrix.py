"""Multiply two 2x2 matrices on the Basys 3 and check every result in Python."""

import argparse
import random
import struct
import sys


def checksum(payload):
    value = 0
    for byte in payload:
        value ^= byte
    return value


def request(a, b):
    # Each matrix is a flat list in row order. Lowercase b means signed byte.
    payload = struct.pack("8b", *a, *b)
    return b"\xA5" + payload + bytes([checksum(payload)])


def unpack_reply(sent, reply):
    if reply == sent:
        raise ValueError("The board echoed the request. Program basys3_link.bit in Vivado.")
    if not reply:
        raise ValueError("No reply. Check basys3_link.bit, release Up and try again.")
    if len(reply) != 18:
        raise ValueError(f"Expected 18 reply bytes, received {len(reply)}. Tap Up and retry.")
    if reply[0] != 0x5A:
        raise ValueError(f"Expected header 5A, received {reply[0]:02X}. Check the bitstream.")
    payload = reply[1:-1]
    if checksum(payload) != reply[-1]:
        raise ValueError("Reply checksum failed. Check the USB connection and retry.")
    # Four little-endian, signed 32-bit sums. These retain all the bits.
    return struct.unpack("<4i", payload)


def multiply(a, b):
    # Ordinary row-by-column multiplication using Python integers.
    return (a[0]*b[0] + a[1]*b[2], a[0]*b[1] + a[1]*b[3],
            a[2]*b[0] + a[3]*b[2], a[2]*b[1] + a[3]*b[3])


def demo_cases():
    a = [2, 4, 6, 8]
    yield "Identity", a, [1, 0, 0, 1]
    yield "Wide sum", [-128]*4, [-128]*4
    yield "Signed", [-2, 4, 6, -8], [1, -3, -5, 7]
    rng = random.Random(14)
    for i in range(8):
        values = [rng.randint(-128, 127) for _ in range(8)]
        yield f"Random {i + 1}", values[:4], values[4:]
    # Leave the familiar result on the LEDs.
    yield "Original", a, [1, 3, 5, 7]


def show(m):
    return f"[[{m[0]}, {m[1]}], [{m[2]}, {m[3]}]]"


def run(cases, exchange):
    count = 0
    for name, a, b in cases:
        expected = multiply(a, b)
        sent = request(a, b)
        actual = unpack_reply(sent, exchange(sent))
        if actual != expected:
            print(f"FAIL - {name}   A = {show(a)}   B = {show(b)}")
            print(f"Python = {show(expected)}   FPGA = {show(actual)}")
            return 1
        print(f"{name:10} FPGA = {show(actual)}")
        count += 1
    if count == 1:
        print("PASS - FPGA result matched Python.")
    else:
        print(f"PASS - all {count} matrix products matched Python.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__,
        epilog="Example: run_matrix.cmd 2 4 6 8 1 3 5 7")
    parser.add_argument("values", type=int, nargs="*", metavar="N",
                        help="A00 A01 A10 A11 B00 B01 B10 B11, or omit for demo")
    parser.add_argument("--port", help="choose a detected port, e.g. COM3")
    parser.add_argument("--list", action="store_true", help="show ports without opening one")
    args = parser.parse_args()
    values = args.values
    if values and (len(values) != 8 or any(n < -128 or n > 127 for n in values)):
        parser.error("Enter exactly 8 integers from -128 through 127.")
    if sys.platform != "win32":
        parser.error("Use Windows to reach the board's USB serial port.")

    from windows_uart import board_ports, transfer
    try:
        ports = board_ports()
        print("FTDI channel B ports:", ", ".join(ports) or "none")
        if args.list:
            return 0
        port = args.port.upper() if args.port else (ports[0] if len(ports) == 1 else None)
        if port not in ports:
            print("Check the USB connection. If several ports appear, choose one with --port COM3.")
            return 2
        print(f"Using {port} at 115200 baud, 8N1.")
        cases = [("Custom", values[:4], values[4:])] if values else demo_cases()
        return run(cases, lambda sent: transfer(port, sent, 18))
    except ValueError as exc:
        print("FAIL -", exc)
        return 1
    except OSError as exc:
        print("Serial port error.", exc)
        print("Close any serial monitor using this port and retry.")
        return 2


if __name__ == "__main__":
    sys.exit(main())
