"""Send two small matrices as raw bytes and verify a byte-for-byte echo."""

import argparse
import sys

# A = [[2, 4], [6, 8]], B = [[1, 3], [5, 7]]. The UART demo only echoes.
PAYLOAD = bytes([2, 4, 6, 8, 1, 3, 5, 7])


def verify(exchange):
    print("Sent     ", PAYLOAD.hex(" ").upper())
    reply = exchange(PAYLOAD)
    print("Received ", reply.hex(" ").upper() if reply else "(no reply)")
    if reply != PAYLOAD:
        print("FAIL - Check that basys3_uart.bit is loaded, release Up and retry.")
        return 1
    print("PASS - all 8 bytes matched.")
    print("After a fresh reset, expect LD11, LD2, LD1 and LD0.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="choose a detected port, e.g. COM3")
    parser.add_argument("--list", action="store_true", help="only show candidate ports")
    args = parser.parse_args()
    if sys.platform != "win32":
        print("Please run this test in Windows, where the USB device is connected.")
        return 2
    from windows_uart import board_ports, transfer
    try:
        ports = board_ports()
        print("FTDI channel B ports:", ", ".join(ports) or "none")
        if args.list:
            return 0
        chosen = args.port.upper() if args.port else (ports[0] if len(ports) == 1 else None)
        if chosen not in ports:
            print("Check the board connection. For multiple boards select one with --port COM3.")
            return 2
        print("Using", chosen, "at 115200 baud, 8N1.")
        return verify(lambda payload: transfer(chosen, payload, len(payload)))
    except OSError as exc:
        print("Could not use the serial port.", exc)
        print("Close any serial monitor using it, then try again.")
        return 2


if __name__ == "__main__":
    sys.exit(main())
