"""Time the 4x4 Basys 3 array with one round trip per matrix product."""

import argparse
import csv
from datetime import datetime
from pathlib import Path
import random
from statistics import median
import struct
import sys
from time import perf_counter


# Step 15 used the same input matrices with the 2x2 bitstream. Each baseline
# is a single host measurement from that run, in milliseconds.
BASELINE = {4: (8, 126.6), 8: (64, 1023.5)}
TRIALS = 5


def checksum(payload):
    result = 0
    for byte in payload:
        result ^= byte
    return result


def request(a, b):
    """Send A, then B, each as signed bytes in row order."""
    n = len(a)
    if n not in (4, 8) or len(b) != n or any(
            len(row) != n for matrix in (a, b) for row in matrix):
        raise ValueError("Use two 4x4 matrices or two 8x8 matrices.")
    values = [x for matrix in (a, b) for row in matrix for x in row]
    try:
        payload = struct.pack(f"{2*n*n}b", *values)
    except struct.error as exc:
        raise ValueError("Use signed integers from -128 through 127.") from exc
    return bytes([0xA0 + n]) + payload + bytes([checksum(payload)])


def unpack_reply(sent, reply):
    """Reassemble 4x4 output tiles into a signed 32-bit result matrix."""
    n = sent[0] - 0xA0
    if reply == sent:
        raise ValueError("The board echoed the request. Load basys3_grid.bit.")
    if not reply:
        raise ValueError("No reply. Load basys3_grid.bit, then tap and release Up.")
    if reply[0] != 0x50 + n:
        raise ValueError(f"Unexpected header {reply[0]:02X}. Check basys3_grid.bit.")
    if len(reply) != 4*n*n + 2:
        raise ValueError(f"Expected {4*n*n + 2} bytes, received {len(reply)}. Tap Up and retry.")
    payload = reply[1:-1]
    if checksum(payload) != reply[-1]:
        raise ValueError("Reply checksum failed. Check the USB cable and retry.")

    # For 8x8, the tiles arrive top left, top right, bottom left, bottom right.
    # Each tile contains four rows of four little-endian signed integers.
    tile_rows = struct.iter_unpack("<4i", payload)
    result = [[0] * n for _ in range(n)]
    for r in range(0, n, 4):
        for c in range(0, n, 4):
            for i in range(4):
                result[r + i][c:c + 4] = next(tile_rows)
    return result


def reference(a, b):
    """Use full-length integer dot products outside the timed region."""
    columns = list(zip(*b))
    return [[sum(x*y for x, y in zip(row, col)) for col in columns] for row in a]


def demo_cases():
    # Exactly the same operands and random seed as the Step 15 host.
    a = [[2, 4, 1, 2], [6, 8, 3, 4], [1, 0, -1, 2], [0, 1, 2, -1]]
    b = [[1, 3, 2, -1], [5, 7, 0, 1], [2, 0, 1, 0], [0, 2, 0, 1]]
    yield a, b
    rng = random.Random(15)
    yield tuple([[rng.randint(-128, 127) for _ in range(8)] for _ in range(8)]
                for _ in range(2))


def sanity_cases():
    # Mixed signs and distinct entries expose row or column swaps.
    a = [[-2, 4, 1, -3], [0, -7, 8, 9], [1, 2, 5, -1], [6, -8, 0, 1]]
    b = [[1, -3, 5, 2], [4, 7, 0, -1], [3, -8, 6, -3], [-1, 0, 7, 9]]
    yield a, b
    # Each output alternates between +131072 and -130048 across a row.
    yield [[-128] * 8 for _ in range(8)], [[-128, 127] * 4 for _ in range(8)]
    yield ([[8*r + c - 32 for c in range(8)] for r in range(8)],
           [[int(r == c) for c in range(8)] for r in range(8)])


def measure(a, b, expected, exchange):
    """Return one elapsed time in ms. Check the numerical answer afterwards."""
    n = len(a)
    start = perf_counter()
    sent = request(a, b)
    reply = exchange(sent, 4*n*n + 2)
    result = unpack_reply(sent, reply)
    elapsed_ms = (perf_counter() - start) * 1000
    for i in range(n):
        for j in range(n):
            if result[i][j] != expected[i][j]:
                raise ValueError(f"{n}x{n} C[{i},{j}] returned {result[i][j]}, "
                                 f"Python expected {expected[i][j]}.")
    return elapsed_ms


def run(exchange):
    """Check all 15 products and return two rows for the results file."""
    for a, b in sanity_cases():
        measure(a, b, reference(a, b), exchange)
    print("PASS - signed, wide-sum and identity checks.")
    print("Each size uses one warm-up and five timed products.")
    print("Times include USB and host work. The comparison uses one old run.")
    rows = []
    for a, b in demo_cases():
        n = len(a)
        expected = reference(a, b)
        measure(a, b, expected, exchange)  # warm-up
        samples = [measure(a, b, expected, exchange) for _ in range(TRIALS)]
        typical = median(samples)
        old_calls, baseline = BASELINE[n]
        ratio = baseline / typical
        print(f"PASS - {n}x{n} matched Python. {old_calls} requests reduced to 1 per product.")
        print(f"  Step 15 {baseline:.1f} ms | New median {typical:.3f} ms | Speedup {ratio:.2f}x")
        row = {
            "size": f"{n}x{n}",
            "old_requests_per_product": old_calls,
            "new_requests_per_product": 1,
            "old_single_run_ms": baseline,
            "new_median_ms": round(typical, 6),
            "speedup_vs_old_single_run": round(ratio, 6),
        }
        row.update({f"trial_{i}_ms": round(t, 6) for i, t in enumerate(samples, 1)})
        rows.append(row)
    print("PASS - all 15 matrix products matched Python.")
    return rows


def save_results(rows):
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = Path(__file__).resolve().with_name(f"grid4_{stamp}.csv")
    with path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="show ports without opening one")
    parser.add_argument("--port", help="choose a detected COM port, e.g. COM3")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Run the hardware benchmark on Windows.")
    from windows_uart import board_ports, session
    try:
        ports = board_ports()
        print("FTDI channel B ports:", ", ".join(ports) or "none")
        if args.list:
            return 0
        chosen = args.port.upper() if args.port else (ports[0] if len(ports) == 1 else None)
        if chosen not in ports:
            raise ValueError("Check the cable. For several boards select a port with --port COM3.")
        print(f"Using {chosen} at 115200 baud, 8N1.", flush=True)
        with session(chosen) as exchange:
            rows = run(exchange)
    except ValueError as exc:
        print("FAIL -", exc)
        return 1
    except OSError as exc:
        print("Serial port error.", exc)
        print("Close any serial monitor and try again.")
        return 2
    try:
        print("Saved", save_results(rows))
    except OSError as exc:
        print("The tests passed, but the CSV could not be saved.", exc)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
